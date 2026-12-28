from pathlib import Path

import pytest

from comparison import compare as cmp
from comparison.basic import FixedEmbed
from mem_lite import Memory, ValidationError

BASE = cmp.parse((Path(__file__).parents[1] / "comparison/baseline.json").read_text())
CASES = BASE["cases"]


def test_write_examples():
    m = Memory(embed=FixedEmbed())
    with pytest.raises(ValidationError):
        m.add(**CASES["missing_scope"]["input"])
    assert m.add(**CASES["system"]["input"]) == CASES["system"]["output"]
    (a,) = m.add(**CASES["add_a"]["input"])["results"]
    item = m.get(a["id"])
    assert item == {
        **CASES["get_a"]["output"],
        "id": a["id"],
        "created_at": item["created_at"],
        "updated_at": item["created_at"],
    }
    (b,) = m.add(**CASES["duplicate"]["input"])["results"]
    assert a["id"] != b["id"] and a["memory"] == b["memory"]


def test_list_example():
    embed = FixedEmbed()
    m = Memory(embed=embed)
    for key in ["add_c", "add_a", "add_b"]:
        m.add(**CASES[key]["input"])
    params = CASES["list_u1"]["input"]
    rows = m.get_all(**params)["results"]
    assert {r["memory"] for r in rows} == {r["memory"] for r in CASES["list_u1"]["output"]["results"]}
    assert {r["user_id"] for r in rows} == {"u1"}
    assert {r["run_id"] for r in rows} == {"r1"}
    assert all("score" not in r and "agent_id" not in r for r in rows)
    assert [r["metadata"] for r in rows if r["metadata"]] == [{"category": "饮品"}]
    assert len(m.get_all(**params, top_k=1)["results"]) == 1
    assert m.get_all(filters={"agent_id": "ignored"})["results"] == []
    assert len(embed.calls) == len(m._store.events) == 3


def test_search_examples():
    embed = FixedEmbed()
    m = Memory(embed=embed)
    for key in ("top_level_id", "blank_query"):
        with pytest.raises(ValueError):
            m.search(**CASES[key]["input"])
    assert not embed.calls
    (first,) = m.add(**CASES["add_a"]["input"])["results"]
    for key in ("empty_u2", "other_run"):
        assert m.search(**CASES[key]["input"]) == {"results": []}
    assert len(embed.calls) == 3
    m.add(**CASES["add_b"]["input"])
    (third,) = m.add(**CASES["add_c"]["input"])["results"]
    for key, added, score in [("top_u1", first, 0.8), ("top_u2", third, 1.0)]:
        (hit,) = m.search(**CASES[key]["input"])["results"]
        assert hit["id"] == added["id"] and hit["score"] == pytest.approx(score)
        assert hit["score_details"] == pytest.approx(CASES[key]["output"]["results"][0]["score_details"], abs=1e-6)
    rows = m.search(**CASES["rank_u1"]["input"])["results"]
    assert [r["score"] for r in rows] == pytest.approx([0.8, 0])
    assert m.search(**CASES["threshold_equal"]["input"])["results"][0]["id"] == third["id"]
    before = len(embed.calls)
    assert m.search(**CASES["top_zero"]["input"]) == {"results": []}
    assert len(embed.calls) == before + 1


def test_prefix():
    from comparison.basic import collect_prefix, compare_prefix

    data = collect_prefix()
    compare_prefix(BASE, data)
    assert len(data) == 17
    assert data["duplicate"]["state"] == {"vectors": 4, "history": 4, "embed": 11}
    assert data["top_zero"]["state"]["embed"] - data["threshold_equal"]["state"]["embed"] == 1
    data["list_u1"]["output"]["results"].reverse()
    data["top_u2"]["output"]["results"][0]["score"] = 0.999999
    data["blank_query"]["error"]["message"] = "其他明确提示"
    compare_prefix(BASE, data)
    data["blank_query"]["error"]["message"] = ""
    with pytest.raises(cmp.Incomplete):
        compare_prefix(BASE, data)


@pytest.mark.parametrize("step", [2, 6, 11, 12, 14, 17])
def test_first_difference(step):
    from comparison.basic import collect_prefix, compare_prefix

    data = collect_prefix()
    if step == 2:
        data["top_level_id"]["error"]["type"] = "TypeError"
    if step == 6:
        data["get_a"]["input"]["memory_id"] = "wrong"
    if step == 11:
        data["list_u1"]["output"]["results"][0]["updated_at"] = "2038-01-01T00:00:00+00:00"
    if step == 12:
        data["top_u1"]["output"]["results"][0]["score"] += 0.000002
    if step == 14:
        data["rank_u1"]["output"]["results"].reverse()
    data["duplicate"]["state"]["history"] -= 1
    with pytest.raises(cmp.Difference) as error:
        compare_prefix(BASE, data)
    assert error.value.step == step


def test_incomplete():
    from comparison.basic import collect_prefix, compare_prefix

    data = collect_prefix()
    truncated = {**BASE, "cases": dict(list(CASES.items())[:17])}
    with pytest.raises(cmp.Incomplete):
        cmp.compare(BASE, truncated)
    with pytest.raises(cmp.Incomplete):
        compare_prefix(truncated, data)
    with pytest.raises(cmp.Incomplete):
        compare_prefix({**BASE, "version": "0"}, data)
    data["missing_scope"] = data.pop("missing_scope")
    with pytest.raises(cmp.Difference, match="顺序"):
        compare_prefix(BASE, data)
    del data["duplicate"]
    with pytest.raises(cmp.Incomplete):
        compare_prefix(BASE, data)
