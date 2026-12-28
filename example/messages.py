"""批量直写带角色的消息。运行 python -m example.messages"""

from example.vectors import embed
from mem_lite import Memory


def main():
    memory = Memory(embed=embed)
    messages = [
        {"role": "system", "content": "你是点单助手。"},
        {"role": "user", "content": "喝咖啡不加糖"},
        {"role": "assistant"},  # 缺少正文，跳过
        {"role": "assistant", "name": "小助理", "content": "记好了，下次点无糖拿铁。"},
    ]

    # 直写会保存助手回复。仅需用户原话时，应在调用前筛选消息。
    receipts = memory.add(messages, user_id="u1", infer=False)["results"]
    print(f"输入 {len(messages)} 条，保存 {len(receipts)} 条")
    for row in receipts:
        print(row["event"], row["role"], row["actor_id"] or "未署名", row["memory"])
    assert [row["role"] for row in receipts] == ["user", "assistant"]
    assert receipts[1]["actor_id"] == "小助理"


if __name__ == "__main__":
    main()
