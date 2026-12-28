"""当前记忆与新增事件仅在本实例内有效。"""

from collections.abc import Iterator
from itertools import islice

from .models import AddEvent, MemoryRecord, Scope, SearchHit
from .scoring import cosine


class InMemoryStore:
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
