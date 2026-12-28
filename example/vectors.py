"""实验用二维向量。修改示例文本时，在这里补上对应向量。"""

VECTORS = {
    "喝咖啡不加糖": (0.8, 0.6),
    "喜欢徒步": (0.0, 1.0),
    "喝咖啡加糖": (1.0, 0.0),
    "拿铁要加糖吗？": (1.0, 0.0),
    "记好了，下次点无糖拿铁。": (0.6, 0.8),
}


def embed(text: str, action: str) -> tuple[float, float]:
    """写入和查询使用同一组已知向量，便于手算余弦相似度。"""
    if text not in VECTORS:
        raise ValueError(f"{action} 未找到 {text!r} 的示例向量，请先补充 VECTORS")
    return VECTORS[text]
