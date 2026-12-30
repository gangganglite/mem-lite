"""持久化对照。可由主环境和独立参考进程分别导入。"""

from comparison.scenarios import A, C

RESTART_TEXTS = (A, A, "周末喜欢徒步")
INTERFERENCE = (C,) * 60
# 当前记忆、已提交历史的增量
FAILURE_COUNTS = {"before_point": (0, 0), "history": (1, 0), "retry": (2, 1), "batch": (1, 1)}


def identity(item):
    return {key: item[key] for key in ("id", "memory", "created_at", "updated_at")}


def collect_prefix(path, *, management=False):
    import sqlite3
    from contextlib import closing

    from comparison.basic import FixedEmbed
    from comparison.scenarios import STEPS, exercise_steps
    from mem_lite import Memory
    from mem_lite.persistent import COLLECTION

    embed = FixedEmbed()
    with (
        Memory(path=path, embed=embed) as memory,
        closing(sqlite3.connect((path / "history.sqlite").resolve().as_uri() + "?mode=ro", uri=True)) as db,
    ):
        client = memory._store.client

        def observe():
            count = client.count(COLLECTION, exact=True).count if client.collection_exists(COLLECTION) else 0
            return {
                "vectors": count,
                "history": db.execute("SELECT COUNT(*) FROM history").fetchone()[0],
                "embed": len(embed.calls),
            }

        if any(observe().values()):
            raise ValueError("对照初始状态必须为空")
        return exercise_steps(memory, observe, lambda *args: None, STEPS[: 25 if management else 17])


def examples(path):
    from comparison.basic import SAMPLES, FixedEmbed, run_examples
    from mem_lite import Memory

    vectors = SAMPLES.copy()
    with Memory(path=path, embed=FixedEmbed(vectors)) as m:
        return run_examples(m, vectors)


def _observe(memory, db):
    from comparison.scenarios import U1

    rows = memory.get_all(filters=U1)["results"]
    return {
        "items": sorted((identity(r) for r in rows), key=lambda row: row["id"]),
        "events": [r[0] for r in db.execute("SELECT memory_id FROM history ORDER BY rowid")],
    }


def _restart_step(memory, folder, stage, previous):
    """用独立连接制造一次真实 ADD 失败，核对下一进程打开时的原始编号。"""
    import sqlite3
    from contextlib import closing

    from comparison.compare import Incomplete
    from comparison.scenarios import QUERY, U1

    with closing(sqlite3.connect(folder / "history.sqlite", isolation_level=None)) as db:
        before = _observe(memory, db)
        if before != previous:
            raise Incomplete(f"{stage} 初态与上次退出不符")
        result = {"before": before}
        if stage == "fail":
            db.execute("""CREATE TRIGGER reject_add BEFORE INSERT ON history
                WHEN NEW.new_memory='喝咖啡不加糖' BEGIN SELECT RAISE(ABORT,'reject_add'); END""")
            try:
                memory.add(A, **U1, infer=False)
            except sqlite3.IntegrityError as exc:
                if str(exc) != "reject_add":
                    raise
                result["error"] = type(exc).__name__
            else:
                raise Incomplete("事件失败却报告成功")
        elif stage == "retry":
            db.execute("DROP TRIGGER reject_add")
            result["receipt"] = memory.add(A, **U1, infer=False)["results"][0]["id"]
        result["hits"] = sorted(r["id"] for r in memory.search(QUERY, filters=U1)["results"])
        result["after"] = _observe(memory, db)
        if result["hits"] != [r["id"] for r in result["after"]["items"]]:
            raise Incomplete("检索与列表中的原编号不一致")
        return result


def restart_worker(reference=None):
    import json
    import os
    import sys
    from pathlib import Path

    from comparison.compare import Incomplete
    from comparison.scenarios import VECTORS

    request = json.load(sys.stdin)
    folder = Path(os.environ["MEMLITE_TMP"]).resolve()
    if not folder.name.startswith("mem-lite-restart-") or not folder.is_dir():
        raise Incomplete("需要独立重启实验目录")
    stage = request["stage"]
    previous = request["previous"]
    counts = {"fail": (0, 0), "retry": (1, 0), "verify": (2, 1)}[stage]
    if (len(previous["items"]), len(previous["events"])) != counts:
        raise Incomplete("缺少上次退出的状态")
    if reference is not None:
        with reference(folder, VECTORS, restart_counts=counts) as (memory, observe):
            result = _restart_step(memory, folder, stage, previous)
            state = observe()
            if state["messages"] or state["embed_batch"] or state["llm"]:
                raise Incomplete("直写产生额外副作用")
            result["calls"] = state["embed"]
    else:
        from comparison.basic import FixedEmbed
        from mem_lite import Memory

        embed = FixedEmbed()
        with Memory(path=folder, embed=embed) as memory:
            result = _restart_step(memory, folder, stage, previous)
            result["calls"] = len(embed.calls)
    return result


def run_restarts(backend):
    import json
    import os
    import subprocess
    import sys
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from comparison import compare as cmp
    from comparison import record

    root = Path(__file__).resolve().parent
    if backend == "reference":
        record.verify_checkout()
        command = [str(root / ".venv/bin/python"), "-I", "-B", str(root / "record.py"), "--persistent"]
    else:
        command = [sys.executable, "-B", "-m", "comparison.persistent"]
    stages = []
    previous = {"items": [], "events": []}
    with TemporaryDirectory(prefix="mem-lite-restart-") as temp:
        env = {key: os.environ[key] for key in ("PATH", "LANG", "LC_ALL", "SYSTEMROOT") if key in os.environ}
        env.update(HOME=temp, TMPDIR=temp, MEMLITE_TMP=temp, PYTHONUTF8="1")
        for stage in ("fail", "retry", "verify"):
            proc = subprocess.run(
                command,
                check=False,
                input=json.dumps({"stage": stage, "previous": previous}),
                text=True,
                cwd=root.parent,
                env=env,
                capture_output=True,
                timeout=90,
            )
            if proc.returncode:
                raise cmp.Incomplete(f"{backend} {stage} {proc.stderr[-1500:]}")
            entry = cmp.decode(proc.stdout)
            if backend == "reference" and (entry["version"], entry["commit"]) != (cmp.VERSION, cmp.REVISION):
                raise cmp.Incomplete("参考来源不符")
            previous = entry["after"]
            stages.append(entry)
    return stages


def benchmark():
    """相同样本、问题和返回条数。只记录预热后一次 search 的耗时中位数。"""
    from statistics import median
    from tempfile import TemporaryDirectory
    from time import perf_counter_ns

    from comparison.basic import CAPACITY, FixedEmbed
    from comparison.scenarios import QUERY, U1
    from mem_lite import Memory

    results = {}
    with TemporaryDirectory(prefix="mem-lite-timing-") as directory:
        for name, path in (("memory", None), ("qdrant", directory)):
            with Memory(path=path, embed=FixedEmbed()) as memory:
                for text in CAPACITY:
                    memory.add(text, **U1, infer=False)
                memory.search(QUERY, filters=U1)
                samples = []
                for _ in range(30):
                    start = perf_counter_ns()
                    rows = memory.search(QUERY, filters=U1)["results"]
                    samples.append(perf_counter_ns() - start)
                    assert len(rows) == 20
                results[name] = median(samples) / 1e6
    return results


if __name__ == "__main__":
    import json

    print(json.dumps(restart_worker(), ensure_ascii=False))
