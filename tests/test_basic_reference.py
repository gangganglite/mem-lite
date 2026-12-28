"""以独立进程运行新增样例。结果中用写入回执解析逻辑编号。"""

import json
import subprocess

import pytest

from comparison import basic, record
from comparison.compare import Incomplete


def test_shared_cases():
    actual = basic.local_examples()
    reference = basic.reference_examples()
    for data in (actual, reference):
        assert data["mixed"] == [[0, "user", None], [1, "assistant", "小助理"]]
        for i, (_, expected) in enumerate(basic.SCOPES):
            for op in ("list", "search"):
                assert data[f"{op}{i}"] == sorted(expected)
        for case in ("rank", "scaled"):
            assert [n for n, score in data[case]] == [4, 2, 1]
            assert [score for n, score in data[case]] == pytest.approx([1, 0.8, 0.6], abs=1e-6)
        assert data["capacity"] == [20, 20, 1, 1]
    for key in ("rank", "scaled"):
        assert [s for _, s in actual[key]] == pytest.approx([s for _, s in reference[key]], abs=1e-6)
    print("共享样例通过", json.dumps(reference, ensure_ascii=False))


@pytest.mark.parametrize("returncode,payload", [(1, b"{}"), (0, b"{}"), (0, b'{"commit":"wrong"}')])
def test_invalid_reference(monkeypatch, returncode, payload):
    monkeypatch.setattr(record, "verify_checkout", lambda: record.REVISION)
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess([], returncode, payload, b"failed")
    )
    with pytest.raises(Incomplete):
        basic.reference_examples()


def test_wrong_source(monkeypatch):
    def stop():
        raise Incomplete("参考提交不符")

    monkeypatch.setattr(record, "verify_checkout", stop)
    with pytest.raises(Incomplete, match="提交不符"):
        basic.reference_examples()
