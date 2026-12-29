"""新增事件的独立事务。SQLite 回滚不涉及已经写入的 Point。"""

import sqlite3
from dataclasses import asdict
from pathlib import Path

from .models import AddEvent


class History:
    def __init__(self, path: Path):
        self.connection = sqlite3.connect(path)
        try:
            self.connection.execute("""
                CREATE TABLE IF NOT EXISTS history (
                    id TEXT PRIMARY KEY NOT NULL, memory_id TEXT NOT NULL,
                    old_memory TEXT, new_memory TEXT NOT NULL, event TEXT NOT NULL,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    is_deleted INTEGER NOT NULL, role TEXT NOT NULL, actor_id TEXT
                )
            """)
        except BaseException:
            self.close()
            raise

    def append(self, event: AddEvent) -> None:
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO history (id, memory_id, old_memory, new_memory, event,
                    created_at, updated_at, is_deleted, role, actor_id)
                VALUES (:id, :memory_id, :old_memory, :new_memory, :event,
                    :created_at, :updated_at, 0, :role, :actor_id)
            """,
                asdict(event),
            )

    def close(self) -> None:
        self.connection.close()
