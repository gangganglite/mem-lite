"""离线验证已保存的行为，并在有参考仓库的环境里重跑两次。"""

import json
import os
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from comparison import compare as cmp
from comparison import record
from comparison.scenarios import EXPECTED_ERRORS, FACT, STEPS, A, B, C
from comparison.scenarios import ORIGINAL as FIRST_ID

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "comparison/baseline.json"
ORIGINAL = SOURCE.read_bytes()
BASELINE = cmp.parse(ORIGINAL)
CASES = BASELINE["cases"]


@pytest.fixture(autouse=True)
def guard_baseline():
    yield
    assert SOURCE.read_bytes() == ORIGINAL


@pytest.fixture
def snapshot():
    return deepcopy(BASELINE)


def test_snapshot_contract():
    print("仅检查快照")
    assert BASELINE["version"] == "2.2.1"
    assert BASELINE["commit"] == "01e71093f862b7a76d83384433f7be3a955da06e"
    assert len(CASES) == 27
    assert [(k, v["method"]) for k, v in CASES.items()] == [(key, method) for key, method, _ in STEPS]
    assert {v["method"] for v in CASES.values()} == {
        "add",
        "get",
        "get_all",
        "search",
        "update",
        "delete",
        "delete_all",
        "history",
    }


def check_behavior(cases):
    """从输入与操作语义推导预期，不把快照当作它自己的答案。"""

    def results(key):
        return cases[key]["output"]["results"]

    def added(key, text):
        (row,) = results(key)
        assert row["event"] == "ADD" and row["memory"] == text
        assert row["id"]
        return row["id"]

    # 01–04：拒绝与正常跳过可由返回形式区分。
    for name, kind in EXPECTED_ERRORS.items():
        error = cases[name]["error"]
        assert error["type"] == kind and error["message"]
    assert results("system") == []

    # 05–11：跨用户、跨会话与不可信元数据。
    first = added("add_a", A)
    second = added("add_b", B)
    third = added("add_c", C)
    before = cases["get_a"]["output"]
    assert (before["id"], before["memory"], before["user_id"], before["run_id"]) == (first, A, "u1", "r1")
    assert "agent_id" not in before and before["metadata"] == {"category": "饮品"}
    assert results("empty_u2") == results("other_run") == []
    assert sorted((r["id"], r["user_id"]) for r in results("list_u1")) == sorted([(first, "u1"), (second, "u1")])

    # 12–16：单位向量与 [1,0] 的点积就是第一维。
    for user, mid, score in [("u1", first, 0.8), ("u2", third, 1.0)]:
        (hit,) = results("top_" + user)
        assert (hit["user_id"], hit["id"]) == (user, mid)
        assert hit["score"] == pytest.approx(score, abs=1e-6)
        assert hit["score_details"]["semantic_score"] == pytest.approx(score, abs=1e-6)
    assert [r["id"] for r in results("rank_u1")] == [first, second]
    assert [r["score"] for r in results("rank_u1")] == pytest.approx([0.8, 0.0], abs=1e-6)
    (equal,) = results("threshold_equal")
    assert equal["id"] == third and equal["score"] == 1.0
    assert results("top_zero") == []

    # 17–25：即使正文相同，操作目标也必须由原始 ID 确定。
    duplicate = added("duplicate", A)
    after = cases["after_update"]["output"]
    for key in ["id", "user_id", "run_id", "created_at"]:
        assert after[key] == before[key]
    assert after["memory"] == B and after["updated_at"] != before["updated_at"]
    assert cases["after_delete"]["output"] is None
    history = cases["history"]["output"]
    assert len({r["id"] for r in history}) == 3
    assert all(r["memory_id"] == first for r in history)
    assert [(r["event"], r["old_memory"], r["new_memory"], r["is_deleted"]) for r in history] == [
        ("ADD", None, A, False),
        ("UPDATE", A, B, False),
        ("DELETE", B, None, True),
    ]
    assert results("empty_u1") == []
    (remaining,) = results("retained_u2")
    assert (remaining["user_id"], remaining["id"]) == ("u2", third)

    # 26–27：文本相同的已召回事实只新增一次。
    inferred = added("infer", FACT)
    assert len({first, second, third, duplicate, inferred}) == 5
    assert results("infer_again") == []

    # 仅成功直写、更正、有效搜索和抽取上下文查询触发单条嵌入。
    vectors = history_count = messages = embed = 0
    for step, (name, method, template) in enumerate(STEPS, 1):
        expected_input = {k: first if v is FIRST_ID else v for k, v in template.items()}
        assert cases[name]["input"] == expected_input, name
        if step in (5, 9, 10, 17, 26):
            vectors += 1
            history_count += 1
        if step == 18:
            history_count += 1
        if step in (20, 23):
            removed = 1 if step == 20 else 2
            vectors -= removed
            history_count += removed
        if step > 4 and method in ("add", "search", "update"):
            embed += 1
        if step in (26, 27):
            messages += 1
        assert cases[name]["state"] == {
            "vectors": vectors,
            "history": history_count,
            "messages": messages,
            "embed": embed,
            "embed_batch": messages,
            "llm": messages,
        }, name


def test_snapshot_behavior(snapshot):
    check_behavior(snapshot["cases"])


def failure_context(log, reason):
    events = list(cmp.progress_events(log))
    done = 0
    for step, name, phase in events:
        if phase == "done":
            done = step
    if not events:
        return f"启动或初始化，{reason}"
    current = events[-1]
    where = f"步骤 {current[0]:02} {current[1]}" if current[2] == "start" else "步骤结束后或清理"
    return f"{where}，最后完成 {done:02}，{reason}"


def run_round(*, parent=None, command=None, timeout=90):
    if command is None:
        record.verify_checkout()
        command = [str(ROOT / "comparison/.venv/bin/python"), "-I", "-B", str(ROOT / "comparison/record.py")]
    try:
        with TemporaryDirectory(prefix="mem-lite-round-", dir=parent) as folder:
            env = {key: os.environ[key] for key in ("PATH", "LANG", "LC_ALL", "SYSTEMROOT") if key in os.environ}
            env.update(MEMLITE_TMP=folder, TMPDIR=folder, HOME=folder, PYTHONUTF8="1")
            # run 在超时后终止并等待子进程，退出 with 后清理整轮目录。
            try:
                proc = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, check=False, timeout=timeout)
            except subprocess.TimeoutExpired as exc:
                raise cmp.Incomplete(failure_context((exc.stderr or b"").decode(errors="replace"), "超时")) from exc
            log = proc.stderr.decode(errors="replace")
            if proc.returncode:
                message = log.strip().splitlines()[-1] if log.strip() else f"进程退出 {proc.returncode}"
                raise cmp.Incomplete(failure_context(log, message))
            snapshot = cmp.parse(proc.stdout)
            cmp.check_progress(log)
            return snapshot
    except OSError as exc:
        raise cmp.Incomplete(f"进程启动或目录清理失败，{exc}") from exc


def verify_replay():
    rounds = []
    for i in (1, 2):
        try:
            rounds.append(run_round())
        except (cmp.Incomplete, OSError, subprocess.SubprocessError) as exc:
            raise cmp.Incomplete(f"未完成，第 {i} 轮，{exc}") from exc
    return cmp.verify_rounds(BASELINE, *rounds)


def test_reference_replay():
    print(verify_replay())


def test_reference_replay_isolation(monkeypatch, tmp_path):
    monkeypatch.setenv("MEM0_DIR", str(tmp_path / "unrelated"))
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    monkeypatch.setenv("MEM0_TELEMETRY", "true")
    (tmp_path / "mem0.py").write_text("raise RuntimeError('错误模块')")
    for _ in range(2):
        actual = run_round(parent=tmp_path)
        steps = actual["cases"]
        assert list(steps) == list(CASES)
        assert steps["get_a"]["input"]["memory_id"] == steps["add_a"]["output"]["results"][0]["id"]
        assert list(tmp_path.iterdir()) == [tmp_path / "mem0.py"]


def test_source_checks(tmp_path, monkeypatch):
    with pytest.raises(RuntimeError, match="缺失"):
        record.verify_checkout(tmp_path)
    (tmp_path / "mem0/memory").mkdir(parents=True)
    module = tmp_path / "mem0/memory/main.py"
    module.touch()
    for revision, status, reason in [("other", "", "提交"), (record.REVISION, " M mem0/memory/main.py", "修改")]:
        answers = iter([revision, status])
        monkeypatch.setattr(subprocess, "check_output", lambda *a, answers=answers, **kw: next(answers))
        with pytest.raises(RuntimeError, match=reason):
            record.verify_checkout(tmp_path)
    with pytest.raises(RuntimeError, match="来源"):
        record.verify_import(module, "2.2.1")


@pytest.mark.parametrize("mode", ["中断", "超时", "清理失败", "网络"])
def test_round_failure(mode, tmp_path):
    source = """
import sys, time
from comparison.record import block_network
for line in sys.argv[1].splitlines():
    print(line, file=sys.stderr, flush=True)
match sys.argv[2]:
    case "超时":
        time.sleep(30)
    case "网络":
        sys.addaudithook(block_network)
        sys.audit("socket.connect", None, None)
    case _:
        sys.exit(sys.argv[2])
"""
    log = []
    for i, name in enumerate(list(CASES)[:18], 1):
        for phase in ("start", "done") if i < 18 else ("start",):
            log.append(cmp.PREFIX + json.dumps({"step": i, "name": name, "phase": phase}))
    cmd = [sys.executable, "-c", source, "\n".join(log), mode]
    with pytest.raises(cmp.Incomplete) as error:
        run_round(parent=tmp_path, command=cmd, timeout=1 if mode == "超时" else 5)
    assert all(t in str(error.value) for t in ("18", "17", mode))
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("change", ["用户", "删除", "消息"])
def test_snapshot_counterexamples(snapshot, change):
    cases = snapshot["cases"]
    match change:
        case "用户":
            cases["get_a"]["output"]["user_id"] = "u2"
        case "删除":
            cases["history"]["output"][-1]["is_deleted"] = False
        case "消息":
            cases["infer_again"]["state"]["messages"] = 1
    with pytest.raises(AssertionError):
        check_behavior(cases)


def test_pairwise(snapshot):
    other = deepcopy(snapshot)
    for obj, delta in [(snapshot, 0.0000008), (other, -0.0000008)]:
        obj["cases"]["top_u1"]["output"]["results"][0]["score"] += delta
    with pytest.raises(cmp.Difference, match="第 1 轮.*第 2 轮.*12"):
        cmp.verify_rounds(BASELINE, snapshot, other)


def test_earliest(snapshot):
    other = deepcopy(snapshot)
    snapshot["cases"]["infer_again"]["state"]["messages"] = 0
    other["cases"]["get_a"]["output"]["user_id"] = "u2"
    with pytest.raises(cmp.Difference, match="06.*user_id.*u1.*u2"):
        cmp.verify_rounds(BASELINE, snapshot, other)
    del other["cases"]["update"]
    with pytest.raises(cmp.Incomplete, match="第 2 轮.*18"):
        cmp.verify_rounds(BASELINE, snapshot, other)


def test_second_failure(monkeypatch):
    attempts = iter([BASELINE, cmp.Incomplete("18 中断")])

    def run():
        value = next(attempts)
        if isinstance(value, Exception):
            raise value
        return value

    monkeypatch.setattr(sys.modules[__name__], "run_round", run)
    with pytest.raises(cmp.Incomplete, match="第 2 轮.*18"):
        verify_replay()


def test_round_cleanup_failure(monkeypatch, tmp_path):
    # 先实际删除目录，再模拟文件系统报告清理错误。
    original = TemporaryDirectory.cleanup

    def cleanup(directory):
        original(directory)
        raise OSError("清理模拟故障")

    monkeypatch.setattr(TemporaryDirectory, "cleanup", cleanup)
    with pytest.raises(cmp.Incomplete, match="清理模拟故障"):
        run_round(parent=tmp_path, command=[sys.executable, "-c", "pass"])
    assert not list(tmp_path.iterdir())


def test_missing_checkout_never_skips(monkeypatch, tmp_path):
    verify = record.verify_checkout
    monkeypatch.setattr(record, "verify_checkout", lambda: verify(tmp_path))
    with pytest.raises(cmp.Incomplete, match="未完成.*第 1 轮.*缺失"):
        verify_replay()
