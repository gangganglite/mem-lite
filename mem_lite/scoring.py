"""向量校验和纯语义评分。"""

import math
from collections.abc import Iterable
from numbers import Real

from .models import SearchHit


def checked_vector(values, dimension: int | None) -> tuple[float, ...]:
    try:
        raw = tuple(values)
        if any(isinstance(x, bool) or not isinstance(x, Real) for x in raw):
            raise ValueError("vector 只能包含实数")
        vector = tuple(map(float, raw))
    except (TypeError, OverflowError) as exc:
        raise ValueError("vector 需要可表示的实数序列") from exc
    if not any(vector) or not all(map(math.isfinite, vector)):
        raise ValueError("vector 不能为空、全零或含非有限数")
    if dimension is not None and len(vector) != dimension:
        raise ValueError(f"vector 维度应为 {dimension}，实际为 {len(vector)}")
    return vector


def unit(vector: tuple[float, ...]) -> tuple[float, ...]:
    # 按 2 的整数次幂缩放，极端向量也可求长度，避免除以任意最大值引入额外舍入。
    _, exponent = math.frexp(max(map(abs, vector)))
    scaled = tuple(math.ldexp(x, -exponent) for x in vector)
    length = math.hypot(*scaled)
    return tuple(x / length for x in scaled)


def cosine(left: tuple[float, ...], right: tuple[float, ...]) -> float:
    """接收已校验的两个非零向量。"""
    a, b = unit(left), unit(right)
    if a == b:
        return 1.0  # 同向时避免单位向量点积舍入到 1 以下
    score = math.fsum(x * y for x, y in zip(a, b, strict=True))
    return max(-1.0, min(1.0, score))


def rank(hits: Iterable[SearchHit], threshold: float, top_k: int) -> list[SearchHit]:
    eligible = [hit for hit in hits if hit.score >= threshold]
    eligible.sort(key=lambda hit: min(hit.score, 1.0), reverse=True)
    return eligible[:top_k]


def score_details(score: float, threshold: float) -> dict:
    return {
        "semantic_score": score,
        "bm25_score": 0.0,
        "entity_boost": 0.0,
        "raw_score": score,
        "max_possible_score": 1.0,
        "final_score": min(score, 1.0),
        "threshold": threshold,
    }
