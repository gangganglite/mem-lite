"""原文写入与按编号读取。运行 python -m example.add_get"""

from pprint import pprint

from example.vectors import embed
from mem_lite import Memory


def main():
    memory = Memory(embed=embed)
    result = memory.add(
        "喝咖啡不加糖",
        user_id="u1",
        run_id="r1",
        metadata={"category": "饮品"},
        infer=False,
    )
    receipt = result["results"][0]
    print("写入回执")
    pprint(receipt, sort_dicts=False)

    # get 直接返回记录，没有 results 包装。展示前应核对记录归属。
    item = memory.get(receipt["id"])
    assert item is not None and item["user_id"] == "u1"
    print("按编号读回")
    pprint(item, sort_dicts=False)

    again = memory.add("喝咖啡不加糖", user_id="u1", run_id="r1", infer=False)
    second_id = again["results"][0]["id"]
    print("再次直写得到新编号", second_id != receipt["id"])
    assert second_id != receipt["id"]
    assert memory.get(second_id)["memory"] == item["memory"]


if __name__ == "__main__":
    main()
