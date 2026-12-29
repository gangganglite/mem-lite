from pathlib import Path

import pytest

from comparison import basic, persistent
from comparison import compare as cmp

pytest.importorskip(
    "qdrant_client", reason="请使用 uv run --extra storage pytest 运行持久化用例", exc_type=ModuleNotFoundError
)


def test_persistent_prefix(tmp_path):
    baseline = cmp.parse((Path(__file__).parents[1] / "comparison/baseline.json").read_bytes())
    observed = persistent.collect_prefix(tmp_path)
    basic.compare_prefix(baseline, observed)
    assert observed["duplicate"]["state"] == {"vectors": 4, "history": 4, "embed": 11}
    for step in ("get_a", "rank_u1", "top_u1", "duplicate"):
        from copy import deepcopy

        bad = deepcopy(observed)
        if step == "get_a":
            bad[step]["input"]["memory_id"] = "bad"
        elif step == "rank_u1":
            bad[step]["output"]["results"].reverse()
        elif step == "top_u1":
            bad[step]["output"]["results"][0]["score"] += 2e-6
        else:
            del bad[step]
        with pytest.raises((cmp.Difference, cmp.Incomplete)):
            basic.compare_prefix(baseline, bad)


def test_persistent_examples(tmp_path):
    result = persistent.examples(tmp_path)
    for expected in (basic.local_examples(), basic.reference_examples()):
        for key, value in expected.items():
            if key in ("scaled", "rank"):
                assert [n for n, _ in result[key]] == [n for n, _ in value] == [4, 2, 1]
                assert [s for _, s in result[key]] == pytest.approx([s for _, s in value], abs=1e-6)
            else:
                assert result[key] == value


def test_reopen_failure_reference():
    for backend in ("local", "reference"):
        stages = persistent.run_restarts(backend)
        failed, retry, verify = stages
        assert failed["error"] == "IntegrityError"
        assert retry["before"] == failed["after"] and verify["before"] == retry["after"] == verify["after"]
        (old,) = failed["after"]["items"]
        new = retry["receipt"]
        assert new != old["id"]
        assert {r["id"] for r in verify["after"]["items"]} == {old["id"], new}
        assert verify["after"]["events"] == [new]
        assert [len(s["hits"]) for s in stages] == [1, 2, 2]
        assert [s["calls"] for s in stages] == [2, 2, 1]
        print(backend, old, new, verify["after"]["events"])
