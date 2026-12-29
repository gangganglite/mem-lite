"""分别运行 write、reopen-add、verify，验证两次重启。"""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from example.vectors import VECTORS
from mem_lite import Memory


def run(stage: str, path: Path):
    # 核对文件由示例读取，Memory 自身只使用 path 下的两个存储。
    check = path.with_name(path.name + ".receipts.json")
    expected = [] if stage == "write" else json.loads(check.read_text(encoding="utf-8"))
    calls = []

    def embed(text, action):
        calls.append(action)
        return (0, 1) if text == "周末喜欢徒步" else VECTORS[text]

    owner = {"user_id": "u1", "agent_id": "order", "run_id": "r1"}
    scope = {"user_id": "u1"}
    with Memory(embed=embed, path=path) as m:
        before = m.get_all(filters=scope)["results"]
        assert {row["id"] for row in before} == {row["id"] for row in expected}
        assert [m.get(row["id"]) for row in expected] == expected
        assert not calls
        if stage != "write":
            hits = m.search("拿铁要加糖吗？", filters=scope)["results"]
            assert {row["id"] for row in hits} == {r["id"] for r in expected[:2]}
        texts = {"write": ["喝咖啡不加糖"] * 2, "reopen-add": ["周末喜欢徒步"], "verify": []}
        for text in texts[stage]:
            meta = {"category": "饮品"} if text == "喝咖啡不加糖" else None
            (row,) = m.add(text, **owner, metadata=meta, infer=False)["results"]
            expected.append(m.get(row["id"]))
        assert calls.count("add") == len(texts[stage])
    ids = [item["id"] for item in expected]
    with closing(sqlite3.connect((path / "history.sqlite").resolve().as_uri() + "?mode=ro", uri=True)) as db:
        events = db.execute("SELECT memory_id,new_memory,created_at FROM history ORDER BY rowid").fetchall()
    assert events == [(row["id"], row["memory"], row["created_at"]) for row in expected]
    if stage != "verify":
        check.write_text(json.dumps(expected, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"ids": ids, "events": events, "adds": calls.count("add")}, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["write", "reopen-add", "verify"])
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    run(args.stage, args.path)
