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
