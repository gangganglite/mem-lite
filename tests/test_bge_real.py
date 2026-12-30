"""显式选择 real_model 时必须使用真实权重。"""

import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing

import pytest


@pytest.mark.real_model
def test_real_rewrite(tmp_path):
    def run(action):
        return json.loads(
            subprocess.check_output(
                [sys.executable, "-m", "example.semantic", action, str(tmp_path), os.environ["MEM_LITE_BGE_DIR"]]
            )
        )

    def events():
        with closing(sqlite3.connect((tmp_path / "history.sqlite").as_uri() + "?mode=ro", uri=True)) as conn:
            return conn.execute("SELECT * FROM history ORDER BY rowid").fetchall()

    added = run("write")
    before = events()
    result = run("query")
    print(added, result)
    assert len(before) == 3 and events() == before
    assert [row["actual"] for row in result["answers"]] == [added["ids"][0], added["ids"][2]]
    assert result["hits"] == 2


@pytest.mark.real_model
def test_real_update(tmp_path):
    from mem_lite import BgeSmallZh, Memory

    encoder = BgeSmallZh(os.environ["MEM_LITE_BGE_DIR"])
    original, updated = "喝咖啡不加糖", "通勤坐地铁"
    scope = {"user_id": "u1"}
    with Memory(path=tmp_path, embed=encoder) as m:
        mid = m.add(original, **scope, infer=False)["results"][0]["id"]
        m.add("周末喜欢徒步", **scope, infer=False)
        m.update(mid, text=updated)
    with Memory(path=tmp_path, embed=encoder) as m:
        hit = m.search("平时怎么去上班？", filters=scope, top_k=1)["results"][0]
        print("更正后重开", hit["memory"], hit["score"])
        assert hit["id"] == mid and hit["memory"] == updated
        assert [e["new_memory"] for e in m.history(mid)] == [original, updated]
        point = m._store.client.retrieve("memories", ids=[mid], with_vectors=True)[0]
        assert point.vector == pytest.approx(encoder(updated, "add"), abs=1e-6)
