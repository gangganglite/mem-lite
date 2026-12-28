"""区分无匹配、未知编号和无效参数。运行 python -m example.errors"""

from uuid import uuid4

from example.vectors import embed
from mem_lite import Memory, ValidationError


def main():
    memory = Memory(embed=embed)
    print("未知编号", memory.get(str(uuid4())))
    print("范围内没有记忆", memory.search("拿铁要加糖吗？", filters={"user_id": "u1"}))

    try:
        memory.add("喜欢徒步", metadata={"user_id": "u1"}, infer=False)
    except ValidationError as exc:
        print("附加信息不能代替显式身份", exc)

    try:
        memory.add("喜欢徒步", user_id="u1")
    except NotImplementedError as exc:
        print("省略 infer 时默认请求自动抽取", exc)

    try:
        memory.search("拿铁要加糖吗？", user_id="u1")
    except ValueError as exc:
        print("查询身份应放进 filters", exc)

    assert memory.get_all(filters={"user_id": "u1"}) == {"results": []}


if __name__ == "__main__":
    main()
