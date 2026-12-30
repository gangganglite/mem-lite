"""两种后端的公共协议与实例内实现。"""

from collections.abc import Iterable, Iterator, Sequence
from heapq import nlargest
from itertools import islice
from typing import Protocol

from .models import HistoryEvent, MemoryRecord, Scope, SearchHit, StoredItem
from .scoring import cosine


class Store(Protocol):
    def check_metadata(self, extra: dict) -> None: ...
    @property
    def dimension(self) -> int | None: ...
    def append(self, record: MemoryRecord, event: HistoryEvent) -> None: ...
    def replace(self, record: MemoryRecord, event: HistoryEvent) -> None: ...
    def remove(self, memory_id: str, event: HistoryEvent) -> None: ...
    def read_history(self, memory_id: str) -> list[HistoryEvent]: ...
    def get(self, memory_id: str) -> StoredItem | None: ...
    def list(self, scope: Scope, limit: int) -> Sequence[StoredItem]: ...
    def candidates(self, scope: Scope, vector: tuple[float, ...], limit: int) -> Iterable[SearchHit]: ...
    def close(self) -> None: ...


class InMemoryStore:
    def check_metadata(self, extra: dict) -> None:
        pass

    def __init__(self):
        self.records: list[MemoryRecord] = []
        self.events: list[HistoryEvent] = []

        self.dimension: int | None = None

    def append(self, record: MemoryRecord, event: HistoryEvent):
        self.records.append(record)
        self.dimension = len(record.vector)
        self.events.append(event)

    def _index(self, memory_id: str) -> int:
        for index, record in enumerate(self.records):
            if record.id == memory_id:
                return index
        raise ValueError(f"记忆 {memory_id} 不存在")

    def replace(self, record: MemoryRecord, event: HistoryEvent) -> None:
        self.records[self._index(record.id)] = record
        self.events.append(event)

    def remove(self, memory_id: str, event: HistoryEvent) -> None:
        del self.records[self._index(memory_id)]
        self.events.append(event)

    def get(self, memory_id: str) -> MemoryRecord | None:
        return next((r for r in self.records if r.id == memory_id), None)

    def read_history(self, memory_id: str) -> list[HistoryEvent]:
        # 与 SQLite DATETIME 的秒精度一致，同秒保留插入顺序。
        events = (event for event in self.events if event.memory_id == memory_id)
        return sorted(events, key=lambda e: (e.created_at, e.updated_at[:19]))

    def _matching(self, scope: Scope):
        return (r for r in self.records if scope.matches(r.scope))

    def list(self, scope: Scope, limit: int) -> list[MemoryRecord]:
        return list(islice(self._matching(scope), min(limit, len(self.records))))

    def candidates(self, scope: Scope, vector: tuple[float, ...], limit: int) -> Iterator[SearchHit]:
        # 内存版扫描全部匹配记录。若提前按插入顺序截断，会遗漏后写入的高分项。
        hits = (SearchHit(record, cosine(record.vector, vector)) for record in self._matching(scope))
        yield from nlargest(limit, hits, key=lambda hit: hit.score)

    def close(self) -> None:
        self.records.clear()
        self.events.clear()
        self.dimension = None
