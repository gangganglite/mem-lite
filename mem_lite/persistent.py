"""本地单进程持久化。集合是当前记忆的唯一读取来源。"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

from qdrant_client import QdrantClient, models

from .history import History
from .models import IDENTITIES, HistoryEvent, MemoryRecord, Scope, SearchHit, StoredItem
from .scoring import unit

COLLECTION = "memories"
SYSTEM_FIELDS = {*IDENTITIES, "data", "role", "actor_id", "hash", "created_at", "updated_at"}


def check_metadata(extra: dict) -> None:
    try:
        if json.loads(json.dumps(extra, allow_nan=False)) != extra:
            raise ValueError("转换后值不同")
    except (TypeError, ValueError, RecursionError, OverflowError) as exc:
        raise ValueError("metadata 需要可无损保存的 JSON 对象") from exc


def _point(record: MemoryRecord) -> models.PointStruct:
    payload = {
        **(record.metadata or {}),
        **record.scope.fields(),
        "data": record.text,
        "role": record.role,
        "hash": record.hash,
        "created_at": record.created_at,
        "updated_at": record.updated_at,
    }
    if record.actor_id:
        payload["actor_id"] = record.actor_id
    return models.PointStruct(id=record.id, vector=list(unit(record.vector)), payload=payload)


def _item(point: models.Record | models.ScoredPoint) -> StoredItem:
    data = point.payload
    return StoredItem(
        id=str(point.id),
        text=data["data"],
        role=data["role"],
        actor_id=data.get("actor_id"),
        scope=Scope.parse({k: data[k] for k in IDENTITIES if k in data}),
        hash=data["hash"],
        created_at=data["created_at"],
        updated_at=data["updated_at"],
        metadata={k: v for k, v in data.items() if k not in SYSTEM_FIELDS} or None,
    )


def _filters(scope: Scope) -> models.Filter:
    return models.Filter(
        must=[models.FieldCondition(key=k, match=models.MatchValue(value=v)) for k, v in scope.fields().items()]
    )


class PersistentStore:
    check_metadata = staticmethod(check_metadata)

    def __init__(self, path: Path):
        path.mkdir(parents=True, exist_ok=True)
        self.dimension: int | None = None
        self.client = QdrantClient(path=str(path / "qdrant"))
        try:
            if self.client.collection_exists(COLLECTION):
                params = self.client.get_collection(COLLECTION).config.params
                vectors = params.vectors
                if (
                    not isinstance(vectors, models.VectorParams)
                    or vectors.distance != models.Distance.COSINE
                    or vectors.multivector_config
                    or params.sparse_vectors
                ):
                    raise ValueError("memories 集合必须为单个未命名的余弦稠密向量")
                self.dimension = vectors.size
            self.history = History(path / "history.sqlite")
        except BaseException:
            self.client.close()
            raise

    def close(self) -> None:
        try:
            self.history.close()
        finally:
            self.client.close()

    def append(self, record: MemoryRecord, event: HistoryEvent) -> None:
        point = _point(record)
        if self.dimension is None:
            size = len(record.vector)
            self.client.create_collection(
                COLLECTION, vectors_config=models.VectorParams(size=size, distance=models.Distance.COSINE)
            )
            self.dimension = size
        self.client.upsert(COLLECTION, points=[point], wait=True)
        self.history.append(event)

    def replace(self, record: MemoryRecord, event: HistoryEvent) -> None:
        self.client.upsert(COLLECTION, points=[_point(record)], wait=True, update_mode=models.UpdateMode.UPDATE_ONLY)
        # UPDATE_ONLY 遇到缺失编号可以静默跳过。
        if self.get(record.id) is None:
            raise ValueError(f"记忆 {record.id} 不存在")
        self.history.append(event)

    def remove(self, memory_id: str, event: HistoryEvent) -> None:
        self.client.delete(COLLECTION, points_selector=models.PointIdsList(points=[memory_id]), wait=True)
        self.history.append(event)

    def read_history(self, memory_id: str) -> list[HistoryEvent]:
        return self.history.read_history(memory_id)

    def get(self, memory_id: str) -> StoredItem | None:
        if self.dimension is None:
            return None
        rows = self.client.retrieve(COLLECTION, ids=[memory_id], with_payload=True, with_vectors=False)
        return _item(rows[0]) if rows else None

    def list(self, scope: Scope, limit: int) -> list[StoredItem]:
        if self.dimension is None:
            return []
        rows, _ = self.client.scroll(COLLECTION, scroll_filter=_filters(scope), limit=limit, with_vectors=False)
        return [_item(row) for row in rows]

    def candidates(self, scope: Scope, vector: tuple[float, ...], limit: int) -> Iterator[SearchHit]:
        if self.dimension is None or not limit:
            return
        # 本地客户端的 score_threshold 会排除等分项，统一交给 rank 判断。
        response = self.client.query_points(
            COLLECTION,
            query=list(unit(vector)),
            query_filter=_filters(scope),
            limit=limit,
            with_payload=True,
            with_vectors=False,
        )
        for row in response.points:
            yield SearchHit(_item(row), row.score)
