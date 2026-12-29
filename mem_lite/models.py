"""单个 Memory 实例的领域数据。"""

import hashlib
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import uuid4

IDENTITIES = ("user_id", "agent_id", "run_id")


@dataclass(frozen=True)
class Scope:
    user_id: str | None = None
    agent_id: str | None = None
    run_id: str | None = None

    @classmethod
    def parse(cls, values: dict) -> "Scope":
        if not isinstance(values, dict) or not values:
            raise ValueError("需要指定 user_id、agent_id 或 run_id")
        ids = {}
        for key, value in values.items():
            if key not in IDENTITIES:
                raise ValueError(f"不支持的筛选条件 {key}")
            label = "" if value is None else str(value).strip()
            if not label or any(c.isspace() for c in label):
                raise ValueError(f"{key} 必须是非空且不含空白的标识")
            ids[key] = label
        return cls(**ids)

    def fields(self) -> dict[str, str]:
        return {key: value for key, value in vars(self).items() if value is not None}

    def matches(self, owner: "Scope") -> bool:
        return all(getattr(owner, k) == v for k, v in self.fields().items())


@dataclass(frozen=True)
class StoredItem:
    id: str
    text: str
    scope: Scope
    role: str
    actor_id: str | None
    metadata: dict | None
    hash: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class MemoryRecord(StoredItem):
    vector: tuple[float, ...]

    @classmethod
    def create(cls, text, vector, scope, role, actor_id, metadata):
        now = datetime.now(UTC).isoformat()
        return cls(
            id=str(uuid4()),
            text=text,
            vector=vector,
            scope=scope,
            role=role,
            actor_id=actor_id,
            metadata=deepcopy(metadata) or None,
            hash=hashlib.md5(text.encode(), usedforsecurity=False).hexdigest(),
            created_at=now,
            updated_at=now,
        )


@dataclass(frozen=True)
class AddEvent:
    memory_id: str
    new_memory: str
    created_at: str
    updated_at: str
    role: str
    actor_id: str | None
    id: str = field(default_factory=lambda: str(uuid4()))
    old_memory: None = None
    event: str = "ADD"

    @classmethod
    def from_record(cls, record: MemoryRecord):
        return cls(record.id, record.text, record.created_at, record.updated_at, record.role, record.actor_id)


@dataclass(frozen=True)
class SearchHit:
    record: StoredItem
    score: float
