import json
import sqlite3
import subprocess
import sys
from uuid import uuid4

import pytest

from comparison.basic import MIXED, FixedEmbed
from comparison.persistent import RESTART_TEXTS
from comparison.scenarios import QUERY, U1, A
from mem_lite import Memory

pytest.importorskip(
    "qdrant_client", reason="请使用 uv run --extra storage pytest 运行持久化用例", exc_type=ModuleNotFoundError
)


def history(path):
    from contextlib import closing

    with closing(sqlite3.connect((path / "history.sqlite").as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(r) for r in conn.execute("SELECT * FROM history ORDER BY rowid")]


def test_restart(tmp_path):
    path = tmp_path / "fixed"
    previous = []
    for stage, n, adds in zip(("write", "reopen-add", "verify"), (2, 3, 3), (2, 1, 0), strict=True):
        result = json.loads(subprocess.check_output([sys.executable, "-m", "example.persistent", stage, str(path)]))
        assert result["adds"] == adds
        rows = history(path)
        assert rows[: len(previous)] == previous
        assert [r["new_memory"] for r in rows] == list(RESTART_TEXTS[:n])
        assert len({r[k] for r in rows for k in ("id", "memory_id")}) == 2 * n
        assert {r["memory_id"] for r in rows} == set(result["ids"])
        previous = rows
    with Memory(path=path, embed=FixedEmbed()) as m:
        for r in previous:
            item = m.get(r["memory_id"])
            assert item["memory"] == r["new_memory"]
            assert r["old_memory"] is None and r["is_deleted"] == 0 and r["event"] == "ADD"
            for k in ("created_at", "updated_at", "role", "actor_id"):
                assert item.get(k) == r[k]


def test_roundtrip(tmp_path):
    embed = FixedEmbed()
    with Memory(path=tmp_path, embed=embed) as m:
        assert m.get(str(uuid4())) is None
        assert not m.get_all(filters=U1)["results"]
        assert not m.search(QUERY, filters=U1)["results"] and m._store.dimension is None
        with pytest.raises(NotImplementedError):
            m.add(A, **U1)
        meta = {"user_id": "u2", "agent_id": "x", "tag": [{"k": True, "v": None}], "data": "bad"}
        rows = m.add(MIXED, **U1, metadata=meta, infer=False)["results"]
        user, bot = rows
        assert not user["actor_id"] and bot["actor_id"] == "小助理"
        expected = m.get(bot["id"])
        meta["tag"].clear()
        assert expected["metadata"] == {"tag": [{"k": True, "v": None}]}
        assert "vector" not in expected and "agent_id" not in expected
        assert expected["user_id"] == "u1"
    with Memory(path=str(tmp_path), embed=embed) as m:
        assert m.get(bot["id"]) == expected
        expected["metadata"].clear()
        assert m.get(bot["id"])["metadata"]["tag"]
        assert len(m.get_all(filters=U1)["results"]) == 2
        assert history(tmp_path)[1]["actor_id"] == "小助理"
    assert len(embed.calls) == 3


@pytest.mark.parametrize("value", [(1, 2), {1: "no"}, float("inf"), {1}])
def test_invalid_metadata(tmp_path, value):
    with Memory(path=tmp_path, embed=FixedEmbed()) as m:
        with pytest.raises(ValueError):
            m.add(A, **U1, metadata={"key": value}, infer=False)
        assert m._store.dimension is None and not history(tmp_path)


def test_seven_filters(tmp_path):
    from comparison.basic import CAPACITY, OWNERS, SCOPES

    with Memory(path=tmp_path, embed=FixedEmbed()) as m:
        ids = {key: m.add(key, **owner, infer=False)["results"][0]["id"] for key, owner in OWNERS.items()}

        def check(memory):
            for scope, keys in SCOPES:
                for method, args in ((memory.get_all, ()), (memory.search, (QUERY,))):
                    rows = method(*args, filters=scope)["results"]
                    assert len(rows) == len(keys)
                    assert {r["id"] for r in rows} == {ids[k] for k in keys}

        check(m)
    with Memory(path=tmp_path, embed=FixedEmbed()) as m:
        check(m)
        scope = {"user_id": "capacity"}
        for text in CAPACITY:
            m.add(text, **scope, infer=False)
        for rows in [m.search(QUERY, filters=scope), m.get_all(filters=scope)]:
            assert len({r["id"] for r in rows["results"]}) == len(rows["results"]) == 20


def test_foreign_candidates(tmp_path):
    from comparison.persistent import INTERFERENCE
    from comparison.scenarios import U2, B, C

    embed = FixedEmbed()
    with Memory(path=tmp_path, embed=embed) as m:
        for text, agent, run in [(A, "order", "r1"), (B, "travel", "r2")]:
            m.add(text, **U1, agent_id=agent, run_id=run, infer=False)
        m.add(C, **U2, infer=False)
        assert m.search(QUERY, filters=U2, threshold=1)["results"][0]["score"] == 1
        assert [r["memory"] for r in m.search(QUERY, filters=U1, threshold=0)["results"]] == [A, B]
        for text in INTERFERENCE:
            m.add(text, **U2, infer=False)
    with Memory(path=tmp_path, embed=embed) as m:
        (row,) = m.search(QUERY, filters=U1, top_k=1)["results"]
        assert row["memory"] == A and row["score"] == pytest.approx(0.8)
        for method, args in ((m.get_all, ()), (m.search, (QUERY,))):
            assert not method(*args, filters=dict(U1, run_id="r2", agent_id="order"))["results"]
            for invalid in [U1, {}, {"filters": {"other": "x"}}, {"filters": U1, "top_k": -1}]:
                with pytest.raises(ValueError):
                    method(*args, **invalid)
        with pytest.raises(ValueError):
            m.search(" ", filters=U1)
        with pytest.raises(ValueError):
            m.search(QUERY, filters=U1, threshold=2)
        n = len(embed.calls)
        assert not m.search(QUERY, filters=U1, top_k=0)["results"] and len(embed.calls) == n + 1
