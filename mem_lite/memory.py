"""同步基础记忆。调用方负责提供可信身份和向量函数。"""

import logging
from collections.abc import Callable, Iterable
from copy import deepcopy
from dataclasses import asdict
from itertools import islice
from pathlib import Path

from . import expiration
from .expiration import UNSET, normalize
from .models import IDENTITIES, HistoryEvent, MemoryRecord, Scope, StoredItem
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


def _changes(metadata, expiration_date):
    if metadata is not None and not isinstance(metadata, dict):
        raise ValueError("metadata 应为字典")
    extra = {k: v for k, v in (metadata or {}).items() if k not in RESERVED}
    value = extra.get("expiration_date", UNSET) if expiration_date is UNSET else expiration_date
    if value is not UNSET:
        extra["expiration_date"] = normalize(value)
    return deepcopy(extra)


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
    if row["metadata"] and "expiration_date" in row["metadata"]:
        row["expiration_date"] = row["metadata"].pop("expiration_date")
        row["metadata"] = row["metadata"] or None
    if record.actor_id:
        row["actor_id"] = record.actor_id
    return row


class Memory:
    """传入 path 启用持久化。embed(text, action) 接收 add、update 或 search。"""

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

    def add(
        self, messages, *, user_id=None, agent_id=None, run_id=None, metadata=None, expiration_date=None, infer=True
    ) -> dict:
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
        extra = _changes(metadata, expiration_date if expiration_date is not None else UNSET)

        self._store.check_metadata(extra)
        results = []
        for text, role, actor in _messages(messages):
            vector = checked_vector(self._embed(text, "add"), self._store.dimension)
            record = MemoryRecord.create(text, vector, scope, role, actor, extra)
            event = HistoryEvent.add(record)
            self._store.append(record, event)
            results.append({"id": record.id, "memory": text, "event": event.event, "role": role, "actor_id": actor})
        return {"results": results}

    def _existing(self, memory_id: str) -> StoredItem:
        old = self._store.get(memory_id)
        if old is None:
            raise ValueError(f"记忆 {memory_id} 不存在")
        return old

    def update(self, memory_id, text=None, metadata=None, expiration_date=UNSET, data=None) -> dict:
        """按原编号更正。省略期限会保留原值，显式传入 None 会取消期限。"""
        self._ensure_open()
        if data is not None:
            logging.getLogger(__name__).warning("data 参数已弃用，请使用 text")
            if text is None:
                text = data
        if text is None and metadata is None and expiration_date is UNSET:
            raise ValueError("请提供 text、metadata 或 expiration_date")
        if text is not None and not isinstance(text, str):
            raise ValueError("text 应为字符串")
        changes = _changes(metadata, expiration_date)
        self._store.check_metadata(changes)
        # 复现参考调用顺序。有新正文时即使编号不存在也先编码。
        if text is None:
            old = self._existing(memory_id)
            text = old.text
            vector = checked_vector(self._embed(text, "update"), self._store.dimension)
        else:
            vector = checked_vector(self._embed(text, "update"), self._store.dimension)
            old = self._existing(memory_id)
        extra = {**(old.metadata or {}), **changes}
        new = MemoryRecord.revise(old, text, vector, extra)
        self._store.replace(new, HistoryEvent.update(old, new))
        return {"message": "Memory updated successfully!"}

    def _delete(self, memory_id: str) -> None:
        old = self._existing(memory_id)
        self._store.remove(memory_id, HistoryEvent.delete(old))

    def delete(self, memory_id: str) -> dict:
        """移除当前值，历史仍保留原文。调用方负责校验编号归属。"""
        self._ensure_open()
        self._delete(memory_id)
        return {"message": "Memory deleted successfully!"}

    def delete_all(self, user_id=None, agent_id=None, run_id=None) -> dict:
        """移除同时满足指定身份的所有当前记录，含已过期项。"""
        self._ensure_open()
        ids = {"user_id": user_id, "agent_id": agent_id, "run_id": run_id}
        scope = Scope.parse({k: v for k, v in ids.items() if v is not None})
        seen = set()
        # 前一批移除后剩余项前移，继续读首批，不能递增偏移量。
        while batch := self._store.list(scope, 1000):
            key = frozenset(item.id for item in batch)
            if key in seen:
                logging.getLogger(__name__).warning("检测到重复批次，停止删除")
                break
            seen.add(key)
            for item in batch:
                self._delete(item.id)
        return {"message": "Memories deleted successfully!"}

    def history(self, memory_id: str) -> list[dict]:
        """按记忆编号返回事件，包含已删除记忆的历史原文。"""
        self._ensure_open()
        return [asdict(event) for event in self._store.read_history(memory_id)]

    def get(self, memory_id: str) -> dict | None:
        """按编号直接读取。向最终用户展示前，调用方须核对归属。"""
        self._ensure_open()
        record = self._store.get(memory_id)
        return dict(_item(record), score=None) if record else None

    def get_all(self, *, filters=None, top_k=20, show_expired=False, **kwargs) -> dict:
        """列出同时符合所有指定身份的记录。"""
        self._ensure_open()
        _check_limit(top_k, kwargs, allow_zero=False)
        scope = Scope.parse(filters)
        current = expiration.today()
        records = self._store.list(scope, top_k if show_expired else max(4 * top_k, 60))
        visible = (r for r in records if show_expired or not expiration.expired(r.metadata, current))
        return {"results": [_item(record) for record in islice(visible, min(top_k, len(records)))]}

    def search(
        self, query: str, *, filters=None, top_k=20, threshold=0.1, explain=False, show_expired=False, **kwargs
    ) -> dict:
        """在指定范围内按余弦相似度检索。threshold 包含边界值。"""
        self._ensure_open()
        _check_limit(top_k, kwargs, allow_zero=True)
        if type(threshold) not in (float, int) or not 0 <= threshold <= 1:
            raise ValueError("threshold 应为 0 到 1 之间的数")
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query 应为非空文本")
        scope = Scope.parse(filters)
        vector = checked_vector(self._embed(query.strip(), "search"), self._store.dimension)
        if not top_k:
            return {"results": []}
        current = expiration.today()
        hits = self._store.candidates(scope, vector, max(4 * top_k, 60))
        visible = (h for h in hits if show_expired or not expiration.expired(h.record.metadata, current))
        results = []
        for hit in rank(visible, threshold, top_k):
            row = dict(_item(hit.record), score=min(hit.score, 1.0))
            if explain:
                row["score_details"] = score_details(hit.score, threshold)
            results.append(row)
        return {"results": results}
