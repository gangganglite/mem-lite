"""切换用户、最低分和名额，观察排名。运行 python -m example.search"""

from pprint import pprint

from example.vectors import embed
from mem_lite import Memory


def main():
    memory = Memory(embed=embed)
    memory.add("喝咖啡不加糖", user_id="u1", infer=False)
    memory.add("喜欢徒步", user_id="u1", infer=False)
    memory.add("喝咖啡加糖", user_id="u2", infer=False)

    query = "拿铁要加糖吗？"
    print("问题", query, "查询向量", embed(query, "search"))
    for user_id in ("u1", "u2"):
        # 乙的记录得分最高，但不能占用甲的唯一名额。
        result = memory.search(query, filters={"user_id": user_id}, top_k=1, explain=True)
        hit = result["results"][0]
        print(user_id, "第一名", hit["memory"], "得分", hit["score"])
        assert hit["user_id"] == user_id
        if user_id == "u1":
            pprint(hit["score_details"], sort_dicts=False)

    # 最低分为 0 时两条都合格，但名额只有一个。
    first = memory.search(query, filters={"user_id": "u1"}, top_k=1, threshold=0.0)
    print("甲的最低分 0.0，限一条", "→", [row["memory"] for row in first["results"]])

    # 放宽到两个名额后，只改变最低分。恰好等于阈值也可以入选。
    for threshold in (0.0, 0.1, 0.8, 0.9):
        rows = memory.search(query, filters={"user_id": "u1"}, top_k=2, threshold=threshold)["results"]
        print(f"甲的最低分 {threshold}", "→", [(row["memory"], row["score"]) for row in rows])


if __name__ == "__main__":
    main()
