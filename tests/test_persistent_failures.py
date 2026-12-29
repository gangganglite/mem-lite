import subprocess
import sys
from unittest.mock import Mock

import pytest

from mem_lite import Memory

pytest.importorskip(
    "qdrant_client", reason="请使用 uv run --extra storage pytest 运行持久化用例", exc_type=ModuleNotFoundError
)


@pytest.mark.parametrize("disk", [False, True])
def test_close(tmp_path, disk):
    encoder = Mock()
    with Memory(path=tmp_path if disk else None, embed=encoder) as m:
        if disk:
            with pytest.raises(RuntimeError):
                Memory(path=tmp_path, embed=encoder)
    m.close()
    for method, args in ((m.get, ("id",)), (m.add, ("text",)), (m.search, ("q",)), (m.get_all, ())):
        with pytest.raises(RuntimeError):
            method(*args)
    encoder.close.assert_not_called()
    Memory(path=tmp_path, embed=encoder).close()


def test_dependency(tmp_path):
    with pytest.raises(ValueError):
        Memory(path="", embed=Mock())
    subprocess.run(
        [
            sys.executable,
            "-S",
            "-c",
            """
from mem_lite import Memory
Memory(embed=None).close()
try:
    Memory(path="unused",embed=None)
except ImportError as exc:
    assert "storage" in str(exc)
else:
    raise AssertionError("缺少 storage 却打开了目录")
""",
        ],
        check=True,
    )


def test_incompatible(tmp_path):
    from qdrant_client import QdrantClient, models

    path = str(tmp_path / "qdrant")
    client = QdrantClient(path=path)
    client.create_collection("memories", vectors_config=models.VectorParams(size=3, distance=models.Distance.DOT))
    client.close()
    with pytest.raises(ValueError):
        Memory(path=tmp_path, embed=Mock())
    client = QdrantClient(path=path)
    assert client.get_collection("memories").config.params.vectors.distance == models.Distance.DOT
    client.close()


def test_cleanup(tmp_path, monkeypatch):
    import sqlite3

    db = tmp_path / "history.sqlite"
    db.mkdir()
    with pytest.raises(sqlite3.OperationalError):
        Memory(path=tmp_path, embed=Mock())
    db.rmdir()
    m = Memory(path=tmp_path, embed=Mock())
    original = m._store.history.close

    def fail():
        original()
        raise OSError("close")

    monkeypatch.setattr(m._store.history, "close", fail)
    with pytest.raises(OSError, match="close"):
        m.close()
    Memory(path=tmp_path, embed=Mock()).close()


@pytest.mark.parametrize("case", ["add", "search", "add_dim", "search_dim", "before_point", "history", "batch"])
def test_failures(case, tmp_path, monkeypatch):
    import sqlite3

    from comparison.basic import FixedEmbed
    from comparison.persistent import FAILURE_COUNTS
    from comparison.scenarios import QUERY, U1, A, B, C
    from tests.test_persistent import history

    embed = FixedEmbed()
    with Memory(path=tmp_path, embed=embed) as m:
        keep = m.add(C, **U1, infer=False)["results"][0]["id"]
        original = m.get(keep)
        if case in ("add", "search", "batch"):
            embed.samples = {k: v for k, v in embed.samples.items() if k not in (B, QUERY)}
            error, pattern = ValueError, "实验向量"
        elif case.endswith("_dim"):
            embed.samples = {**embed.samples, B: [1], QUERY: [1]}
            error, pattern = ValueError, "2.*1"
        elif case == "before_point":
            monkeypatch.setattr(m._store.client, "upsert", Mock(side_effect=OSError("拒绝")))
            error, pattern = OSError, "拒绝"
        else:
            m._store.history.connection.execute(
                "CREATE TRIGGER reject BEFORE INSERT ON history BEGIN SELECT RAISE(ABORT,'拒绝'); END"
            )
            error, pattern = sqlite3.IntegrityError, "拒绝"
        with pytest.raises(error, match=pattern):
            if case.startswith("search"):
                m.search(QUERY, filters=U1)
            elif case == "batch":
                m.add([{"role": "user", "content": x} for x in (A, B, C)], **U1, infer=False)
            else:
                m.add(B, **U1, infer=False)
        assert len(embed.calls) == (3 if case == "batch" else 2)
        assert m.get(keep) == original
    with Memory(path=tmp_path, embed=FixedEmbed()) as m:
        rows = m.get_all(filters=U1)["results"]
        assert (len(rows) - 1, len(history(tmp_path)) - 1) == FAILURE_COUNTS.get(case, (0, 0))
        assert m.get(keep) == original and m.search(QUERY, filters=U1)["results"][0]["id"] == keep
        if case == "batch":
            assert {r["memory"] for r in rows} == {A, C}
        if case == "history":
            m._store.history.connection.execute("DROP TRIGGER reject")
            new = m.add(B, **U1, infer=False)["results"][0]["id"]
            assert {r["memory_id"] for r in history(tmp_path)} == {keep, new}
            assert len(m.get_all(filters=U1)["results"]) == 3
