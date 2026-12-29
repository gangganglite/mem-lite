from datetime import datetime
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest

from comparison.basic import MIXED, FixedEmbed
from comparison.scenarios import U1, A, B
from mem_lite import Memory, ValidationError


def test_direct():
    embed = FixedEmbed()
    m = Memory(embed=embed)
    meta = {"custom": {"a": [1]}, "user_id": "u2", "agent_id": "unexpected", "id": "bad", "role": "system"}
    (first,) = m.add(A, **U1, metadata=meta, infer=False)["results"]
    (second,) = m.add({"role": "user", "content": A}, **U1, infer=False)["results"]
    assert first == {"id": first["id"], "memory": A, "role": "user", "actor_id": None, "event": "ADD"}
    assert first["id"] != second["id"]
    meta["custom"]["a"].append(2)
    for receipt, event in zip([first, second], m._store.events, strict=True):
        mid = receipt["id"]
        assert UUID(mid).version == 4
        item = m.get(mid)
        assert item["hash"] == "51f9bf1486ccf730e57f2f833e09328c"
        assert item["created_at"] == item["updated_at"] == event.created_at == event.updated_at
        assert datetime.fromisoformat(item["created_at"]).utcoffset().total_seconds() == 0
        assert item["score"] is None and "vector" not in item and item["user_id"] == "u1"
        assert item["id"] == event.memory_id == mid
        assert event.old_memory is None and event.new_memory == item["memory"] == A
        assert event.event == "ADD" and event.role == item["role"] == "user"
        assert Memory(embed=embed).get(mid) is None
    result = m.get(first["id"])
    assert result["metadata"] == {"custom": {"a": [1]}} and "agent_id" not in result
    result["metadata"]["custom"]["a"].clear()
    assert m.get(first["id"])["metadata"]["custom"]["a"] == [1]
    assert m.get(second["id"])["metadata"] is None
    assert m.get(str(uuid4())) is None
    assert embed.calls == [(A, "add")] * 2


def test_messages():
    embed = FixedEmbed()
    m = Memory(embed=embed)
    assert m.add([MIXED[0], MIXED[2], {"content": A}, {"role": "user", "content": None}], **U1, infer=False) == {
        "results": []
    }
    user, assistant = m.add(MIXED, **U1, infer=False)["results"]
    assert user["memory"] == A and user["actor_id"] is None
    assert assistant["memory"] == B and assistant["role"] == "assistant"
    assert m.get(assistant["id"])["actor_id"] == m._store.events[1].actor_id == "小助理"
    assert embed.calls == [(A, "add"), (B, "add")]


@pytest.mark.parametrize("vector", [[], [0, 0], [float("nan")], [float("inf")], [1], ["1", 0], [True, 1], None])
def test_partial_failure(vector):
    embed = Mock(side_effect=[[1, 0], vector])
    m = Memory(embed=embed)
    with pytest.raises(ValueError, match="vector"):
        m.add([MIXED[1], MIXED[3]], **U1, infer=False)
    assert len(m._store.records) == len(m._store.events) == 1
    assert m.get(m._store.events[0].memory_id)["memory"] == A
    assert embed.call_count == 2


def test_embedding_error():
    m = Memory(embed=FixedEmbed())
    with pytest.raises(ValueError, match="实验向量"):
        m.add("未知", **U1, infer=False)
    assert not m._store.events and m._store.dimension is None


def test_invalid_write():
    embed = FixedEmbed()
    m = Memory(embed=embed)
    for identity in ["", " ", "a b"]:
        with pytest.raises(ValueError, match="user_id"):
            m.add(A, user_id=identity, infer=False)
    with pytest.raises(ValidationError):
        m.add(A, metadata=U1, infer=False)
    for options in ({}, {"infer": True}):
        with pytest.raises(NotImplementedError, match="infer=False"):
            m.add(A, **U1, **options)
    assert not m._store.events and not embed.calls


def test_list_scopes():
    from comparison.basic import OWNERS, SCOPES

    embed = FixedEmbed()
    m = Memory(embed=embed)
    ids = {k: m.add(k, **owner, infer=False)["results"][0]["id"] for k, owner in OWNERS.items()}
    for scope, expected in SCOPES:
        rows = m.get_all(filters=scope)["results"]
        assert len(rows) == len(expected)
        assert {r["id"] for r in rows} == {ids[k] for k in expected}
        assert all("score" not in r for r in rows)
    assert len(embed.calls) == len(m._store.events) == 8


def test_list_limits_and_copies():
    embed = FixedEmbed()
    m = Memory(embed=embed)
    for i in range(21):
        m.add(A, user_id=123, metadata={"extra": [i]}, infer=False)
    assert m.get_all(filters={"agent_id": "a1"}) == {"results": []}
    rows = m.get_all(filters={"user_id": " 123 "})["results"]
    assert len(rows) == len({r["id"] for r in rows}) == 20
    rows[0]["metadata"]["extra"].clear()
    assert m.get(rows[0]["id"])["metadata"]["extra"]
    assert len(m.get_all(filters={"user_id": 123}, top_k=1)["results"]) == 1
    assert len(embed.calls) == len(m._store.events) == 21


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"user_id": "u1"},
        *[
            {"filters": f}
            for f in ({}, {"user_id": None}, {"run_id": " a b "}, {"agent_id": ""}, {**U1, "category": "饮品"})
        ],
        *[{"filters": U1, "top_k": k} for k in [0, -1, 1.5, True]],
    ],
)
def test_list_invalid(params):
    embed = FixedEmbed()
    m = Memory(embed=embed)
    with pytest.raises(ValueError):
        m.get_all(**params)
    assert not embed.calls and not m._store.records and not m._store.events


def test_distinct_event_ids():
    m = Memory(embed=FixedEmbed())
    for _ in range(2):
        m.add(A, **U1, infer=False)
    assert len({UUID(value) for event in m._store.events for value in (event.id, event.memory_id)}) == 4
