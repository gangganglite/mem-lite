"""同步基础记忆。调用方负责提供可信身份和向量函数。"""

from collections.abc import Callable, Iterable
from copy import deepcopy
from pathlib import Path

from .models import IDENTITIES, AddEvent, MemoryRecord, Scope, StoredItem
from .scoring import checked_vector, rank, score_details
from .store import InMemoryStore, Store

RESERVED = {
    *IDENTITIES,
    "id",
    "role",
    "actor_id",
    "data",
    "memory",
    "vector",
    "hash",
    "score",
    "score_details",
    "created_at",
    "updated_at",
}


class ValidationError(ValueError):
    """写入时未指定归属。"""


def _messages(messages):
    if isinstance(messages, str):
        messages = [{"role": "user", "content": messages}]
    elif isinstance(messages, dict):
        messages = [messages]
    if not isinstance(messages, list):
        raise ValidationError("messages 应为文本、消息字典或消息列表")
    valid = []
    for msg in messages:
        if not isinstance(msg, dict) or msg.get("role") in (None, "system") or msg.get("content") is None:
            continue
        if not isinstance(msg["content"], str) or not isinstance(msg["role"], str):
            raise ValidationError("消息 role 和 content 必须是字符串")
        if msg.get("name") is not None and not isinstance(msg["name"], str):
            raise ValidationError("消息 name 必须是字符串")
        valid.append((msg["content"], msg["role"], msg.get("name") or None))
    return valid


def _check_limit(top_k, extra, *, allow_zero):
    if extra:
        raise ValueError(f"不支持顶层参数 {', '.join(extra)}，请使用 filters 指定范围")
    if type(top_k) is not int or top_k < (0 if allow_zero else 1):
        raise ValueError("top_k 必须是非负整数" if allow_zero else "top_k 必须是正整数")


def _item(record: StoredItem) -> dict:
    row = dict(
        id=record.id,
        memory=record.text,
        hash=record.hash,
        created_at=record.created_at,
        updated_at=record.updated_at,
        role=record.role,
        metadata=deepcopy(record.metadata),
        **record.scope.fields(),
    )
    if record.actor_id:
        row["actor_id"] = record.actor_id
    return row


class Memory:
    """传入 path 启用持久化。embed(text, action) 在写入和检索时分别收到 add 和 search。"""

    def __init__(self, *, embed: Callable[[str, str], Iterable[float]], path: str | Path | None = None):
        self._embed = embed
        self._closed = False
        self._store: Store
        if path is None:
            self._store = InMemoryStore()
        else:
            if not isinstance(path, (str, Path)) or not path:
                raise ValueError("path 应为非空路径")
            try:
                from .persistent import PersistentStore
            except ImportError as exc:
                raise ImportError("请安装 storage 可选依赖") from exc
            self._store = PersistentStore(Path(path))

    def _ensure_open(self):
        if self._closed:
            raise RuntimeError("Memory 已关闭")

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._store.close()

    def __enter__(self):
        self._ensure_open()
        return self

    def __exit__(self, exc_type, exc, traceback):
        try:
            self.close()
        except Exception as error:
            if exc is None:
                raise
            exc.add_note(f"关闭存储时发生错误 {error!r}")

    def add(self, messages, *, user_id=None, agent_id=None, run_id=None, metadata=None, infer=True) -> dict:
        """显式 infer=False 时逐条保存原文。向量生成中断时保留先前成功的记录。

        对每条消息进行处理，并通过store.append添加到向量库和消息变更的库中。
        """
        self._ensure_open()
        ids = {"user_id": user_id, "agent_id": agent_id, "run_id": run_id}
        if all(v is None for v in ids.values()):
            raise ValidationError("请至少指定 user_id、agent_id 或 run_id")
        scope = Scope.parse({k: v for k, v in ids.items() if v is not None})
        if infer is not False:
            raise NotImplementedError("暂不支持自动抽取，请使用 infer=False 直写")
        if metadata is not None and not isinstance(metadata, dict):
            raise ValueError("metadata 应为字典")
        extra = {k: v for k, v in (metadata or {}).items() if k not in RESERVED}

        self._store.check_metadata(extra)
        results = []
        for text, role, actor in _messages(messages):
            vector = checked_vector(self._embed(text, "add"), self._store.dimension)
            record = MemoryRecord.create(text, vector, scope, role, actor, extra)
            event = AddEvent.from_record(record)
            self._store.append(record, event)
            results.append({"id": record.id, "memory": text, "event": event.event, "role": role, "actor_id": actor})
        return {"results": results}

    def get(self, memory_id: str) -> dict | None:
        """按编号直接读取。向最终用户展示前，调用方须核对归属。"""
        self._ensure_open()
        record = self._store.get(memory_id)
        return dict(_item(record), score=None) if record else None

    def get_all(self, *, filters=None, top_k=20, **kwargs) -> dict:
        """列出同时符合所有指定身份的记录。"""
        self._ensure_open()
        _check_limit(top_k, kwargs, allow_zero=False)
        scope = Scope.parse(filters)
        return {"results": [_item(record) for record in self._store.list(scope, top_k)]}

    def search(self, query: str, *, filters=None, top_k=20, threshold=0.1, explain=False, **kwargs) -> dict:
        """在指定范围内按余弦相似度检索。threshold 包含边界值。"""
        self._ensure_open()
        _check_limit(top_k, kwargs, allow_zero=True)
        if type(threshold) not in (float, int) or not 0 <= threshold <= 1:
            raise ValueError("threshold 应为 0 到 1 之间的数")
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query 应为非空文本")
        scope = Scope.parse(filters)
        vector = checked_vector(self._embed(query.strip(), "search"), self._store.dimension)
        hits = self._store.candidates(scope, vector, top_k)
        results = []
        for hit in rank(hits, threshold, top_k):
            row = dict(_item(hit.record), score=min(hit.score, 1.0))
            if explain:
                row["score_details"] = score_details(hit.score, threshold)
            results.append(row)
        return {"results": results}
