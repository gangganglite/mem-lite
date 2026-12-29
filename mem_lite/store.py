"""两种后端的公共协议与实例内实现。"""

from collections.abc import Iterable, Iterator, Sequence
from itertools import islice
from typing import Protocol

from .models import AddEvent, MemoryRecord, Scope, SearchHit, StoredItem
from .scoring import cosine


class Store(Protocol):
    def check_metadata(self, extra: dict) -> None: ...
    @property
    def dimension(self) -> int | None: ...
    def append(self, record: MemoryRecord, event: AddEvent) -> None: ...
    def get(self, memory_id: str) -> StoredItem | None: ...
    def list(self, scope: Scope, limit: int) -> Sequence[StoredItem]: ...
    def candidates(self, scope: Scope, vector: tuple[float, ...], limit: int) -> Iterable[SearchHit]: ...
    def close(self) -> None: ...


class InMemoryStore:
    def check_metadata(self, extra: dict) -> None:
        pass

    def __init__(self):
        self.records: list[MemoryRecord] = []
        self.events: list[AddEvent] = []

    @property
    def dimension(self) -> int | None:
        return len(self.records[0].vector) if self.records else None

    def append(self, record: MemoryRecord, event: AddEvent):
        self.records.append(record)
        self.events.append(event)

    def get(self, memory_id: str) -> MemoryRecord | None:
        return next((r for r in self.records if r.id == memory_id), None)

    def _matching(self, scope: Scope):
        return (r for r in self.records if scope.matches(r.scope))

    def list(self, scope: Scope, limit: int) -> list[MemoryRecord]:
        return list(islice(self._matching(scope), min(limit, len(self.records))))

    def candidates(self, scope: Scope, vector: tuple[float, ...], limit: int) -> Iterator[SearchHit]:
        # 内存版扫描全部匹配记录。若提前按插入顺序截断，会遗漏后写入的高分项。
        if limit:
            for record in self._matching(scope):
                yield SearchHit(record, cosine(record.vector, vector))

    def close(self) -> None:
        self.records.clear()
        self.events.clear()
