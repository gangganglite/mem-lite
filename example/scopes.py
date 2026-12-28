"""按用户、Agent 和会话列出记忆。运行 python -m example.scopes"""

from example.vectors import embed
from mem_lite import Memory


def main():
    memory = Memory(embed=embed)
    memory.add("喝咖啡不加糖", user_id="u1", agent_id="cafe", run_id="r1", infer=False)
    memory.add("喜欢徒步", user_id="u1", agent_id="travel", run_id="r2", infer=False)
    memory.add("喝咖啡加糖", user_id="u2", agent_id="cafe", run_id="r1", infer=False)

    # 多个条件必须同时匹配。共享 Agent 可能服务多位用户。
    for filters in (
        {"user_id": "u1"},
        {"user_id": "u1", "run_id": "r2"},
        {"user_id": "u1", "agent_id": "cafe"},
        {"user_id": "u2", "run_id": "r2"},
        {"agent_id": "cafe"},
    ):
        rows = memory.get_all(filters=filters)["results"]
        print(filters, "→", [(r["user_id"], r["memory"]) for r in rows])
        assert all(row[key] == value for row in rows for key, value in filters.items())


if __name__ == "__main__":
    main()
