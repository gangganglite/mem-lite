"""使用内存中的副本验证采集和比较契约。"""

import json
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import pytest

from comparison import compare as cmp
from comparison.scenarios import NAMES


@pytest.fixture
def sample():
    return json.loads((Path(__file__).parents[1] / "comparison/baseline.json").read_bytes())


def test_parse(sample):
    raw = json.dumps(sample)
    assert cmp.parse(raw)["cases"]["after_delete"]["output"] is None
    with pytest.raises(cmp.Incomplete, match="重复"):
        cmp.parse(raw.replace('"version":', '"version":"other","version":', 1))


@pytest.mark.parametrize("damage", ["missing", "both", "negative", "boolean", "null", "absent", "nonfinite"])
def test_corruption(sample, damage):
    cases = sample["cases"]
    match damage:
        case "missing":
            del cases["update"]
        case "both":
            cases["missing_scope"]["output"] = None
        case "negative":
            cases["system"]["state"]["llm"] = -1
        case "boolean":
            cases["system"]["state"]["llm"] = False
        case "null":
            cases["get_a"]["state"] = None
        case "absent":
            del cases["after_delete"]["output"]
        case "nonfinite":
            cases["top_u1"]["output"]["results"][0]["score"] = float("nan")
    with pytest.raises(cmp.Incomplete) as error:
        cmp.parse(json.dumps(sample))
    if damage == "missing":
        assert "18" in str(error.value) and "17" in str(error.value)


def test_progress(sample):
    log = [
        cmp.PREFIX + json.dumps({"phase": phase, "step": i, "name": name})
        for i, name in enumerate(NAMES, 1)
        for phase in ("start", "done")
    ]
    log.insert(0, cmp.INITIAL + json.dumps(sample["cases"]["system"]["state"]))
    cmp.check_progress("\n".join(log))
    with pytest.raises(cmp.Incomplete, match="初始"):
        cmp.check_progress("\n".join(log[1:]))
    with pytest.raises(cmp.Incomplete, match="27"):
        cmp.check_progress("\n".join(log[:-1]))
    log[1:5] = log[3:5] + log[1:3]
    with pytest.raises(cmp.Difference, match="01"):
        cmp.check_progress("\n".join(log))


def test_equivalent(sample):
    changed = deepcopy(sample)
    raw = json.dumps(changed)
    for i in range(1, 9):
        raw = raw.replace(f'"id{i}"', f'"uuid-{20 - i}"')
    for i in range(1, 6):
        raw = raw.replace(f'"t{i}"', f'"2026-11-0{i}T16:00:00+08:00"')
    changed = cmp.parse(raw)
    changed["cases"]["list_u1"]["output"]["results"].reverse()
    changed["cases"]["get_a"]["output"]["updated_at"] = "2026-11-01T08:00:00Z"
    cmp.compare(sample, changed)
    assert changed["cases"]["get_a"]["output"]["id"] == "uuid-19"


@pytest.mark.parametrize(
    ("case", "path"),
    [
        ("get_a", "output.user_id"),
        ("rank_u1", "output.results[0].id"),
        ("after_update", "output.updated_at"),
        ("history", "output[2].memory_id"),
        ("infer_again", "state.messages"),
        ("top_u1", "output.results[0].score_details.threshold"),
        ("duplicate", "output.results[0].id"),
        ("history", "output[1].id"),
        ("top_u1", "output.results[0].metadata.category"),
        ("top_u1", "input.top_k"),
    ],
)
def test_one_change(sample, case, path):
    changed = deepcopy(sample)
    entry = changed["cases"][case]
    if path == "output.user_id":
        entry["output"]["user_id"] = "u2"
    elif case == "rank_u1":
        entry["output"]["results"].reverse()
    elif case == "after_update":
        entry["output"]["updated_at"] = "t1"
    elif path.endswith("memory_id"):
        entry["output"][2]["memory_id"] = "id2"
    elif case == "infer_again":
        entry["state"]["messages"] -= 1
    elif path.endswith("threshold"):
        entry["output"]["results"][0]["score_details"]["threshold"] += 1e-8
    elif case == "duplicate":
        entry["output"]["results"][0]["id"] = "id1"
    elif case == "history":
        entry["output"][1]["id"] = "id5"
    elif path.endswith("category"):
        del entry["output"]["results"][0]["metadata"]["category"]
    else:
        entry["input"]["top_k"] = True
    with pytest.raises(cmp.Difference) as caught:
        cmp.compare(sample, changed)
    assert caught.value.step == NAMES.index(case) + 1
    assert path in str(caught.value)


@pytest.mark.parametrize("delta", [0.0000005, 0.000001, 0.000002])
def test_score_boundary(sample, delta):
    row = sample["cases"]["top_u1"]["output"]["results"][0]
    row["score"] = 0.8
    other = deepcopy(sample)
    other["cases"]["top_u1"]["output"]["results"][0]["score"] = float(Decimal("0.8") + Decimal(str(delta)))
    if delta > 1e-6:
        with pytest.raises(cmp.Difference, match="score"):
            cmp.compare(sample, other)
    else:
        cmp.compare(sample, other)


def test_order(sample):
    changed = deepcopy(sample)
    cases = changed["cases"]
    cases["update"] = cases.pop("update")
    with pytest.raises(cmp.Difference, match="18"):
        cmp.compare(sample, changed)


def test_timing(sample):
    changed = deepcopy(sample)
    changed["cases"]["after_update"]["output"]["updated_at"] = "t0"
    with pytest.raises(cmp.Difference, match="19"):
        cmp.compare(sample, changed)


def test_late_initial_state_is_not_evidence(sample):
    initial = cmp.INITIAL + json.dumps(sample["cases"]["system"]["state"])
    lines = [
        cmp.PREFIX + json.dumps({"phase": phase, "step": i, "name": name})
        for i, name in enumerate(NAMES, 1)
        for phase in ("start", "done")
    ]
    with pytest.raises(cmp.Incomplete, match="初始"):
        cmp.check_progress("\n".join([*lines, initial]))


def test_score_detail_only(sample):
    changed = deepcopy(sample)
    row = changed["cases"]["top_u1"]["output"]["results"][0]
    row["score_details"]["semantic_score"] += 0.0000005
    cmp.compare(sample, changed)
    row["score_details"]["semantic_score"] += 0.000002
    with pytest.raises(cmp.Difference, match="semantic_score"):
        cmp.compare(sample, changed)


def test_missing_and_null(sample):
    changed = deepcopy(sample)
    del changed["cases"]["get_a"]["output"]["score"]
    with pytest.raises(cmp.Difference, match="06.*score.*缺失"):
        cmp.compare(sample, changed)
