from unittest.mock import Mock

import pytest

from comparison.basic import CAPACITY, OWNERS, RANK, SCALED, SCOPES, FixedEmbed
from comparison.scenarios import QUERY, U1, A
from mem_lite import Memory


def test_search_scopes():
    embed = FixedEmbed()
    m = Memory(embed=embed)
    ids = {k: m.add(k, **owner, infer=False)["results"][0]["id"] for k, owner in OWNERS.items()}
    for scope, expected in SCOPES:
        rows = m.search(QUERY, filters=scope)["results"]
        assert len(rows) == len(expected)
        assert {r["id"] for r in rows} == {ids[k] for k in expected}
    assert len(m._store.records) == len(m._store.events) == 8
    assert embed.calls[8:] == [(QUERY, "search")] * 7


@pytest.mark.parametrize("vectors", [RANK, SCALED])
def test_top_three(vectors):
    m = Memory(embed=lambda text, action: vectors[text] if action == "add" else [1, 0])
    for name in vectors:
        m.add(name, **U1, infer=False)
    rows = m.search(QUERY, filters=U1, threshold=0, top_k=3)["results"]
    assert [r["memory"] for r in rows] == ["第四条", "第二条", "第一条"]
    assert [r["score"] for r in rows] == pytest.approx([1, 0.8, 0.6], abs=1e-6)
    assert all("score_details" not in r for r in rows)


def test_limit_ties():
    m = Memory(embed=FixedEmbed())
    for name in CAPACITY:
        m.add(name, **U1, infer=False)
    for opts, n in [({}, 20), ({"top_k": 1}, 1)]:
        rows = m.search(QUERY, filters=U1, **opts)["results"]
        assert len(rows) == len({r["id"] for r in rows}) == n
        assert all(r["score"] == 1 and r["memory"] in CAPACITY for r in rows)


def test_query_and_copies():
    vector = [8, 6]
    embed = Mock(side_effect=[[1], vector, [1, 0], [1, 0], [-1, 0], [0, 1]])
    m = Memory(embed=embed)
    assert m.search(QUERY, filters=U1)["results"] == []
    assert m._store.dimension is None
    mid = m.add(A, **U1, metadata={"nested": [1]}, infer=False)["results"][0]["id"]
    vector.clear()
    assert not m.search(QUERY, filters=U1, threshold=0.8000001)["results"]
    (row,) = m.search(" " + QUERY + " ", filters=U1, threshold=0.8)["results"]
    embed.assert_called_with(QUERY, "search")
    assert row["id"] == mid and row["score"] == pytest.approx(0.8)
    row["metadata"]["nested"].clear()
    assert m.get(mid)["metadata"] == {"nested": [1]} and m.get(mid)["score"] is None
    assert not m.search(QUERY, filters=U1, threshold=0)["results"]
    assert m.search(QUERY, filters=U1)["results"][0]["score"] == pytest.approx(0.6)


@pytest.mark.parametrize(
    "params",
    [{"query": q, "filters": U1} for q in (" ", None, 42)]
    + [{"query": QUERY, "filters": U1, "top_k": k} for k in (-1, True, 0.5)]
    + [{"query": QUERY, "filters": U1, "threshold": t} for t in (1.1, -0.1, "0", None, float("nan"), float("inf"))]
    + [{"query": QUERY, "filters": f} for f in (None, {}, {"user_id": None}, {"user_id": "a b"}, {**U1, "x": 1})]
    + [dict(query=QUERY, **U1)],
)
def test_bad_query(params):
    embed = FixedEmbed()
    m = Memory(embed=embed)
    with pytest.raises(ValueError):
        m.search(**params)
    assert not embed.calls and not m._store.records and not m._store.events


@pytest.mark.parametrize("bad", [[], [0, 0], [float("nan"), 0], [1]])
def test_bad_query_vector(bad):
    m = Memory(embed=Mock(side_effect=[[1, 0], bad]))
    m.add(A, **U1, infer=False)
    with pytest.raises(ValueError, match="vector"):
        m.search(QUERY, filters=U1)
    assert len(m._store.records) == len(m._store.events) == 1


@pytest.mark.parametrize(
    ("stored", "query", "threshold"),
    [
        ([0.6, 0.8], [1, 0], 0.6),
        ([1, 1], [2, 2], 1.0),
        ([1e308, 1e308], [1e308, 1e308], 1.0),
        ([5e-324, 5e-324], [1, 0], 0.7),
    ],
)
def test_inclusive_boundary(stored, query, threshold):
    m = Memory(embed=Mock(side_effect=[stored, query]))
    m.add(A, **U1, infer=False)
    hits = m.search(QUERY, filters=U1, threshold=threshold)["results"]
    assert len(hits) == 1
    assert hits[0]["score"] == pytest.approx(threshold if threshold != 0.7 else 2**-0.5)


def test_score_at_and_above_one(monkeypatch):
    from mem_lite.models import SearchHit

    m = Memory(embed=FixedEmbed())
    m.add(A, **U1, infer=False)
    record = m._store.records[0]
    monkeypatch.setattr(m._store, "candidates", lambda *args: [SearchHit(record, x) for x in (1.0000001, 1, 0.9999999)])
    hits = m.search(QUERY, filters=U1, threshold=1, explain=True)["results"]
    assert [row["score"] for row in hits] == [1, 1]
    details = hits[0]["score_details"]
    assert details["raw_score"] == details["semantic_score"] == 1.0000001
    assert details["final_score"] == 1
