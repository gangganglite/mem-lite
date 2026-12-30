"""v0.1.0 固定输入。主环境和参考环境共用，不依赖任一 SDK。"""

import os
import subprocess
from copy import deepcopy
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from comparison import compare as cmp
from comparison import record
from comparison.scenarios import NAMES, QUERY, STEPS, VECTORS, A, B, exercise_steps

MIXED = [
    {"role": "system", "content": "系统指令"},
    {"role": "user", "content": A},
    {"role": "assistant"},
    {"role": "assistant", "content": B, "name": "小助理"},
]
OWNERS = {
    f"{u}{a}{r}": {"user_id": f"u{u}", "agent_id": f"a{a}", "run_id": f"r{r}"} for u, a, r in product("12", repeat=3)
}
# 预期成员手工列出，避免复用待测规则。
SCOPES = [
    ({"user_id": "u1"}, {"111", "112", "121", "122"}),
    ({"agent_id": "a1"}, {"111", "112", "211", "212"}),
    ({"run_id": "r1"}, {"111", "121", "211", "221"}),
    ({"user_id": "u1", "agent_id": "a1"}, {"111", "112"}),
    ({"user_id": "u1", "run_id": "r1"}, {"111", "121"}),
    ({"agent_id": "a1", "run_id": "r1"}, {"111", "211"}),
    (OWNERS["111"], {"111"}),
]
RANK = {"第一条": [0.6, 0.8], "第二条": [0.8, 0.6], "第三条": [0.0, 1.0], "第四条": [1.0, 0.0]}
SCALED = {**RANK, "第二条": [8.0, 6.0]}
CAPACITY = [f"等分{i}" for i in range(21)]
SAMPLES = {**VECTORS, **RANK, **{key: [1.0, 0.0] for key in [*OWNERS, *CAPACITY]}}


class FixedEmbed:
    def __init__(self, samples=None):
        self.samples = SAMPLES if samples is None else samples
        self.calls = []

    def __call__(self, text, action):
        self.calls.append((text, action))
        if text not in self.samples:
            raise ValueError(f"未配置实验向量 {text!r}")
        return self.samples[text].copy()


BASIC_NAMES = NAMES[:17]
LOCAL_FIELDS = ("vectors", "history", "embed")


def collect_prefix(*, management=False):
    """只采集本地能实际观测的存量和调用。"""
    from mem_lite import Memory

    embed = FixedEmbed()
    memory = Memory(embed=embed)

    def observe():
        return {"vectors": len(memory._store.records), "history": len(memory._store.events), "embed": len(embed.calls)}

    if any(observe().values()):
        raise cmp.Incomplete("本地初始状态不为空")
    return exercise_steps(memory, observe, lambda *args: None, STEPS[: 25 if management else 17])


def compare_prefix(baseline, actual, *, management=False):
    """先验证完整来源，在副本上对齐前 17 或 25 步。"""
    cmp.check_snapshot(baseline)
    if tuple(baseline["cases"]) != NAMES:
        raise cmp.Incomplete("原始场景顺序不符")
    names = NAMES[:25] if management else BASIC_NAMES
    cmp.check_cases(actual, names, LOCAL_FIELDS)
    expected = deepcopy({key: baseline["cases"][key] for key in names})
    observed = deepcopy(actual)
    for key in names:
        state = expected[key]["state"]
        if any(state[k] for k in ("messages", "embed_batch", "llm")):
            raise cmp.Incomplete(f"{key} 超出直写对照范围")
        expected[key]["state"] = {k: state[k] for k in LOCAL_FIELDS}
        if key in names[:3]:
            for side in (expected, observed):
                if "error" in side[key] and not side[key]["error"].pop("message").strip():
                    raise cmp.Incomplete(f"{key} 缺少错误提示")
    cmp.compare_cases(expected, observed, names)


def run_examples(memory, vectors):
    """两侧执行相同公开调用。按各自新增回执，把随机 ID 映射回原输入。"""
    result = {}
    mixed = memory.add(deepcopy(MIXED), user_id="mixed", infer=False)["results"]
    result["mixed"] = []
    for receipt in mixed:
        item = memory.get(receipt["id"])
        if item["memory"] != receipt["memory"] or item["user_id"] != "mixed" or receipt["event"] != "ADD":
            raise cmp.Incomplete("混合消息回执与存储不符")
        result["mixed"].append([[A, B].index(item["memory"]), item["role"], item.get("actor_id")])

    def write(text, scope):
        (row,) = memory.add(text, **scope, infer=False)["results"]
        return row["id"]

    ids = {write(key, owner): key for key, owner in OWNERS.items()}
    for i, (scope, _) in enumerate(SCOPES):
        for op, rows in (("list", memory.get_all(filters=scope)), ("search", memory.search(QUERY, filters=scope))):
            members = []
            for row in rows["results"]:
                label = ids[row["id"]]
                if row["memory"] != label or any(row.get(k) != v for k, v in OWNERS[label].items()):
                    raise cmp.Incomplete(f"{label} 归属或内容不符")
                members.append(label)
            result[f"{op}{i}"] = sorted(members)

    for case, points in (("rank", RANK), ("scaled", SCALED)):
        vectors.update(points)
        scope = {"user_id": case}
        ids = {write(text, scope): n for n, text in enumerate(points, 1)}
        hits = memory.search(QUERY, filters=scope, threshold=0.0, top_k=3)["results"]
        result[case] = [[ids[row["id"]], row["score"]] for row in hits]

    scope = {"user_id": "capacity"}
    valid = {write(text, scope) for text in CAPACITY}
    result["capacity"] = []
    for options in ({}, {"top_k": 1}):
        for rows in (memory.get_all(filters=scope, **options), memory.search(QUERY, filters=scope, **options)):
            returned = [row["id"] for row in rows["results"]]
            if len(set(returned)) != len(returned) or not set(returned) <= valid:
                raise cmp.Incomplete("容量实验返回了范围外或重复的编号")
            result["capacity"].append(len(returned))
    return result


def local_examples():
    from mem_lite import Memory

    vectors = SAMPLES.copy()
    return run_examples(Memory(embed=FixedEmbed(vectors)), vectors)


def reference_examples():
    record.verify_checkout()
    directory = Path(__file__).resolve().parent
    cmd = [str(directory / ".venv/bin/python"), "-I", "-B", str(directory / "record.py"), "--basic"]
    try:
        with TemporaryDirectory(prefix="mem-lite-basic-") as folder:
            env = {key: os.environ[key] for key in ("PATH", "LANG", "LC_ALL", "SYSTEMROOT") if key in os.environ}
            env.update(HOME=folder, TMPDIR=folder, MEMLITE_TMP=folder, PYTHONUTF8="1")
            proc = subprocess.run(cmd, check=False, env=env, capture_output=True, timeout=90)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise cmp.Incomplete(f"共享样例未完成，{exc}") from exc
    if proc.returncode:
        raise cmp.Incomplete(proc.stderr.decode(errors="replace")[-1200:])
    data = cmp.decode(proc.stdout)
    if not isinstance(data, dict) or data.get("commit") != cmp.REVISION or data.get("version") != cmp.VERSION:
        raise cmp.Incomplete("共享样例来源不符")
    examples = data.get("examples")
    keys = {"mixed", "rank", "scaled", "capacity"} | {
        f"{op}{i}" for i in range(len(SCOPES)) for op in ("list", "search")
    }
    if (
        not isinstance(examples, dict)
        or examples.keys() != keys
        or not all(isinstance(v, list) and v for v in examples.values())
    ):
        raise cmp.Incomplete("共享样例缺少结果")
    return examples
