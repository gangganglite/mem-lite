"""在单独进程采集 Mem0 快照。默认只输出到 stdout，不覆盖已审核的基线。"""

import json
import os
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from comparison.compare import INITIAL, PREFIX, REVISION, VERSION, Incomplete, check_snapshot, check_state, normalize
from comparison.scenarios import FACT, VECTORS, exercise

REFERENCE = Path(__file__).resolve().parents[2] / "mem0"


def verify_checkout(folder=REFERENCE):
    if not (folder / "mem0/memory/main.py").is_file():
        raise Incomplete(f"参考库缺失，{folder}")

    def git(*args):
        return subprocess.check_output(["git", "--no-optional-locks", "-C", folder, *args], text=True).strip()

    revision = git("rev-parse", "HEAD")
    if revision != REVISION:
        raise Incomplete(f"参考提交不符，实际 {revision}，预期 {REVISION}")
    changes = git("status", "--porcelain", "--untracked-files=all", "--", "mem0", "pyproject.toml")
    if changes:
        raise Incomplete(f"参考源码或配置有修改，{changes}")
    return revision


def verify_import(path, version):
    if Path(path).resolve() != REFERENCE / "mem0/memory/main.py" or version != VERSION:
        raise Incomplete(f"参考来源不符，实际 {path}，版本 {version}")


def progress(phase, step, name):
    event = {"phase": phase, "step": step, "name": name}
    print(PREFIX + json.dumps(event), file=sys.stderr, flush=True)


def block_network(event, args):
    if event == "socket.connect":
        raise Incomplete("离线采集禁止网络连接")


def observe(memory):
    client = memory.vector_store.client
    db = memory.db.connection
    return {
        "vectors": client.count(collection_name=memory.collection_name).count,
        "history": db.execute("SELECT COUNT(*) FROM history").fetchone()[0],
        "messages": db.execute("SELECT COUNT(*) FROM messages").fetchone()[0],
        "embed": memory.embedding_model.embed.call_count,
        "embed_batch": memory.embedding_model.embed_batch.call_count,
        "llm": memory.llm.generate_response.call_count,
    }


@contextmanager
def reference_memory(folder, vectors, *, restart_counts=None):
    # 在导入 SDK 之前隔离配置，避免读取已有记忆或写入个人目录。
    os.environ.update(MEM0_DIR=str(folder), MEM0_TELEMETRY="false", HOME=str(folder))
    import mem0
    from mem0.memory import main
    from mem0.vector_stores.qdrant import Qdrant

    verify_import(main.__file__, mem0.__version__)
    violations = []

    def vector(text, *args, **kwargs):
        if text not in vectors:
            violations.append(f"缺少实验输入 {text!r}")
            raise Incomplete(violations[-1])
        return vectors[text].copy()

    embedder = Mock(spec=["embed", "embed_batch"])
    embedder.embed.side_effect = vector
    embedder.embed_batch.side_effect = lambda texts, *args: [vector(t) for t in texts]
    llm = Mock(spec=["generate_response"])
    llm.generate_response.return_value = json.dumps({"memory": [{"text": FACT}]})
    config = {
        "history_db_path": str(folder / "history.sqlite"),
        "vector_store": {"provider": "qdrant", "config": {"path": str(folder / "vectors"), "embedding_model_dims": 2}},
    }
    with (
        patch.object(main.EmbedderFactory, "create", return_value=embedder),
        patch.object(main.LlmFactory, "create", return_value=llm),
        patch.object(Qdrant, "_get_bm25_encoder", return_value=None),
        patch.object(main, "lemmatize_for_bm25", side_effect=lambda text: text),
        patch.object(main, "extract_entities", return_value=[]),
        patch.object(main, "extract_entities_batch", side_effect=lambda texts: [[] for _ in texts]),
        mem0.Memory.from_config(config) as memory,
    ):
        try:
            initial = check_state(observe(memory), "初始")
            print(INITIAL + json.dumps(initial), file=sys.stderr, flush=True)
            if restart_counts is not None:
                expected = dict.fromkeys(initial, 0)
                expected.update(vectors=restart_counts[0], history=restart_counts[1])
                if initial != expected:
                    raise Incomplete(f"重启后计数异常 {initial}")
            elif any(initial.values()):
                raise Incomplete("初始状态不为空")

            def read_state():
                if violations:
                    raise Incomplete(violations[0])
                return check_state(observe(memory), "采集")

            yield memory, read_state
            if violations:
                raise Incomplete(violations[0])
        finally:
            try:
                memory.vector_store.client.close()
            except Exception as exc:
                raise Incomplete(f"清理 Qdrant 失败，{exc}") from exc


def collect(folder, revision):
    with reference_memory(folder, VECTORS) as (memory, read_state):
        records = exercise(memory, read_state, progress)
    snapshot = {"version": VERSION, "commit": revision, "cases": normalize(records)}
    check_snapshot(snapshot)
    return snapshot


def main():
    phase = "来源检查"
    try:
        revision = verify_checkout()
        attempted = False

        def guard(event, args):
            nonlocal attempted
            if event == "socket.connect":
                attempted = True
                block_network(event, args)

        sys.addaudithook(guard)
        phase = "初始化与采集"
        # 父进程指定临时根目录时，即使进程被强制终止，父进程也能清理。
        with TemporaryDirectory(prefix="mem-lite-", dir=os.getenv("MEMLITE_TMP")) as temp:
            if sys.argv[1:] == ["--management"]:
                from comparison.management import worker

                snapshot = {"version": VERSION, "commit": revision, "result": worker(reference_memory)}
            elif sys.argv[1:] == ["--persistent"]:
                from comparison.persistent import restart_worker

                snapshot = restart_worker(reference_memory)
                snapshot.update(version=VERSION, commit=revision)
            elif sys.argv[1:] == ["--basic"]:
                from comparison.basic import SAMPLES, run_examples

                vectors = SAMPLES.copy()
                with reference_memory(Path(temp), vectors) as (memory, observe_state):
                    examples = run_examples(memory, vectors)
                    state = observe_state()
                    if state["messages"] or state["llm"] or state["embed_batch"]:
                        raise Incomplete("直写出现意外副作用")
                snapshot = {"version": VERSION, "commit": revision, "examples": examples}
            else:
                snapshot = collect(Path(temp), revision)
            phase = "清理"
        if attempted:
            raise Incomplete("SDK 尝试网络连接")
        phase = "输出"
        print(json.dumps(snapshot, ensure_ascii=False, indent=2, allow_nan=False))
    except (RuntimeError, ValueError, OSError, ImportError, subprocess.SubprocessError) as exc:
        sys.exit(f"未完成，{phase}，{type(exc).__name__}，{exc}")


if __name__ == "__main__":
    main()
