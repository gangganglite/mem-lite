"""可在不同 Memory 实例上重放的公开接口用例。"""

from copy import deepcopy

QUERY = "拿铁要加糖吗？"
A, B, C = "喝咖啡不加糖", "喜欢徒步", "喝咖啡加糖"
TURN, FACT = "我喜欢喝茶", "用户喜欢喝茶"
VECTORS = {
    QUERY: [1.0, 0.0],
    A: [0.8, 0.6],
    B: [0.0, 1.0],
    C: [1.0, 0.0],
    f"user: {TURN}\n": [0.6, 0.8],
    FACT: [0.6, 0.8],
}


# 步骤 05 返回的真实标识在执行时替换此占位符。
ORIGINAL = object()
U1, U2 = {"user_id": "u1"}, {"user_id": "u2"}
SCOPE = dict(U1, run_id="r1")
EXPECTED_ERRORS = {"missing_scope": "ValidationError", "top_level_id": "ValueError", "blank_query": "ValueError"}

STEPS = (
    ("missing_scope", "add", {"messages": A, "infer": False}),
    ("top_level_id", "search", dict(query=QUERY, **U1)),
    ("blank_query", "search", {"query": "  ", "filters": U1}),
    ("system", "add", dict(messages=[{"role": "system", "content": A}], infer=False, **SCOPE)),
    (
        "add_a",
        "add",
        dict(messages=A, infer=False, **SCOPE, metadata={"user_id": "u2", "agent_id": "ignored", "category": "饮品"}),
    ),
    ("get_a", "get", {"memory_id": ORIGINAL}),
    ("empty_u2", "search", {"query": QUERY, "filters": U2}),
    ("other_run", "search", {"query": QUERY, "filters": dict(U1, run_id="r2")}),
    ("add_b", "add", dict(messages=B, infer=False, **SCOPE)),
    ("add_c", "add", dict(messages=C, infer=False, **U2)),
    ("list_u1", "get_all", {"filters": U1}),
    ("top_u1", "search", {"query": QUERY, "filters": U1, "top_k": 1, "explain": True}),
    ("top_u2", "search", {"query": QUERY, "filters": U2, "top_k": 1, "explain": True}),
    ("rank_u1", "search", {"query": QUERY, "filters": U1, "threshold": 0.0, "top_k": 2}),
    ("threshold_equal", "search", {"query": QUERY, "filters": U2, "threshold": 1.0}),
    ("top_zero", "search", {"query": QUERY, "filters": U1, "top_k": 0}),
    ("duplicate", "add", dict(messages=A, infer=False, **SCOPE)),
    ("update", "update", {"memory_id": ORIGINAL, "text": B}),
    ("after_update", "get", {"memory_id": ORIGINAL}),
    ("delete", "delete", {"memory_id": ORIGINAL}),
    ("after_delete", "get", {"memory_id": ORIGINAL}),
    ("history", "history", {"memory_id": ORIGINAL}),
    ("delete_u1", "delete_all", U1),
    ("empty_u1", "get_all", {"filters": U1}),
    ("retained_u2", "get_all", {"filters": U2}),
    ("infer", "add", dict(messages=TURN, infer=True, **SCOPE)),
    ("infer_again", "add", dict(messages=TURN, infer=True, **SCOPE)),
)
NAMES = tuple(name for name, _, _ in STEPS)


def exercise(memory, observe, progress):
    """同轮复用原始 ID，独立保存入参、返回值和观测时刻的状态。"""
    return exercise_steps(memory, observe, progress, STEPS)


def exercise_steps(memory, observe, progress, steps):
    records = {}
    for step, (name, method, template) in enumerate(steps, 1):
        progress("start", step, name)
        params = deepcopy(template)
        if template.get("memory_id") is ORIGINAL:
            params["memory_id"] = records["add_a"]["output"]["results"][0]["id"]
        entry = {"method": method, "input": deepcopy(params)}
        try:
            result = getattr(memory, method)(**params)
        except Exception as exc:
            if name not in EXPECTED_ERRORS or type(exc).__name__ != EXPECTED_ERRORS[name]:
                raise
            entry["error"] = {"type": type(exc).__name__, "message": str(exc)}
        else:
            entry["output"] = deepcopy(result)
        entry["state"] = observe()
        records[name] = entry
        progress("done", step, name)
    return records
