"""本地 BGE 中文检索。构造时不加载权重，也不请求网络。"""

import hashlib
from pathlib import Path

from .scoring import checked_vector, unit

# Xenova/bge-small-zh-v1.5，未量化 ONNX 快照。
REVISION = "08d7186b7de51be7c12444137221ad96825593d6"
FILES = {
    "tokenizer.json": "48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26",
    "onnx/model.onnx": "69a0b846f4f116b5e6aabf9546ea6754d02264f3211a13a1bd69b31b8040749a",
}
INSTRUCTION = "为这个句子生成表示以用于检索相关文章："


class BgeSmallZh:
    def __init__(self, model_dir: str | Path):
        self.model_dir = Path(model_dir)
        self._session = None

    def _load(self):
        for name, expected in FILES.items():
            path = self.model_dir / name
            try:
                with path.open("rb") as file:
                    digest = hashlib.file_digest(file, "sha256").hexdigest()
            except OSError as exc:
                raise RuntimeError(f"无法读取模型文件 {path}") from exc
            if digest != expected:
                raise RuntimeError(f"模型文件校验失败 {path}")
        try:
            import onnxruntime
            from tokenizers import Tokenizer
        except ImportError as exc:
            raise ImportError("请安装 bge 可选依赖") from exc
        try:
            self._tokenizer = Tokenizer.from_file(str(self.model_dir / "tokenizer.json"))
            self._tokenizer.enable_truncation(max_length=512)
            self._session = onnxruntime.InferenceSession(
                str(self.model_dir / "onnx/model.onnx"), providers=["CPUExecutionProvider"]
            )
        except Exception as exc:
            raise RuntimeError("BGE 本地模型加载失败") from exc

    def __call__(self, text: str, action: str) -> tuple[float, ...]:
        if action == "search":
            text = INSTRUCTION + text.strip()
        elif action not in ("add", "update"):
            raise ValueError("action 仅支持 add、update 或 search")
        if self._session is None:
            self._load()
        import numpy as np

        try:
            tokens = self._tokenizer.encode(text)
            inputs = {
                "input_ids": tokens.ids,
                "attention_mask": tokens.attention_mask,
                "token_type_ids": tokens.type_ids,
            }
            feed = {x.name: np.array([inputs[x.name]], dtype=np.int64) for x in self._session.get_inputs()}
            hidden = self._session.run(None, feed)[0]
            if hidden.shape != (1, len(tokens.ids), 512):
                raise ValueError(f"意外的 BGE 输出形状 {hidden.shape}")
            return unit(checked_vector(hidden[0, 0, :], 512))
        except Exception as exc:
            raise RuntimeError("BGE 本地推理失败") from exc
