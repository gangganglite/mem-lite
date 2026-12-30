import hashlib
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from comparison.basic import FixedEmbed
from comparison.scenarios import QUERY, U1, A
from mem_lite import BgeSmallZh, Memory

pytest.importorskip(
    "qdrant_client", reason="请使用 uv run --extra storage pytest 运行持久化用例", exc_type=ModuleNotFoundError
)


def test_lazy_and_missing(monkeypatch, tmp_path):
    model = BgeSmallZh(tmp_path / "missing")
    with Memory(path=tmp_path, embed=FixedEmbed()) as m:
        row = m.add(A, **U1, infer=False)["results"][0]
    with Memory(path=tmp_path, embed=model) as m:
        assert m.get(row["id"])["memory"] == A
        assert len(m.get_all(filters=U1)["results"]) == 1
        with pytest.raises(RuntimeError, match="文件"):
            m.search(QUERY, filters=U1)
        with pytest.raises(RuntimeError, match="文件"):
            m.update(row["id"], metadata={"k": 1})
        assert m._store.history.connection.execute("SELECT COUNT(*) FROM history").fetchone() == (1,)
        assert m.get(row["id"])["memory"] == A


def test_local_model(tmp_path, monkeypatch):
    import numpy as np

    from mem_lite import embeddings

    file = tmp_path / "model"
    file.write_bytes(b"abc")
    monkeypatch.setattr(embeddings, "FILES", {"model": hashlib.sha256(b"abc").hexdigest()})
    encoder = BgeSmallZh(tmp_path)
    monkeypatch.setitem(sys.modules, "onnxruntime", None)
    with pytest.raises(ImportError, match="bge"):
        encoder(A, "add")
    tokenizer = Mock()
    tokenizer.encode.return_value = SimpleNamespace(ids=[1, 2], attention_mask=[1, 1], type_ids=[0, 0])
    session = Mock()
    session.get_inputs.return_value = [SimpleNamespace(name=n) for n in ("input_ids", "attention_mask")]
    output = np.zeros((1, 2, 512))
    output[0, 0, :2] = [3, 4]
    output[0, 1, 2] = 123
    session.run.return_value = [output]
    factory = Mock(return_value=session)
    monkeypatch.setitem(sys.modules, "onnxruntime", SimpleNamespace(InferenceSession=factory))
    monkeypatch.setitem(
        sys.modules, "tokenizers", SimpleNamespace(Tokenizer=SimpleNamespace(from_file=lambda _: tokenizer))
    )
    assert not factory.called
    text = A * 500
    with Memory(embed=encoder) as m:
        assert m.add(text, **U1, infer=False)["results"][0]["memory"] == text
    encoder(text, "update")
    assert tokenizer.encode.call_args.args == (text,)
    with pytest.raises(ValueError):
        encoder(text, "unknown")
    result = encoder(" q ", "search")
    assert result[:2] == pytest.approx([0.6, 0.8]) and not any(result[2:])
    assert tokenizer.encode.call_args_list[0].args == (text,)
    assert tokenizer.encode.call_args.args == ("为这个句子生成表示以用于检索相关文章：q",)
    tokenizer.enable_truncation.assert_called_once_with(max_length=512)
    assert set(session.run.call_args.args[1]) == {"input_ids", "attention_mask"}
    assert factory.call_count == 1
    for invalid in (np.zeros((1, 2, 512)), np.ones((1, 1, 3)), np.full((1, 2, 512), np.nan)):
        session.run.return_value = [invalid]
        with pytest.raises(RuntimeError):
            encoder("q", "search")
    session.run.side_effect = OSError("broken")
    with pytest.raises(RuntimeError) as exc:
        encoder(A, "add")
    assert isinstance(exc.value.__cause__, OSError)
    file.write_bytes(b"xyz")
    with pytest.raises(RuntimeError, match="校验"):
        BgeSmallZh(tmp_path)(A, "add")
