"""历史事件单独提交。迁移时仅替换本项目旧版生成的表。"""

import sqlite3
from dataclasses import asdict
from pathlib import Path

from .models import HistoryEvent

_SCHEMA = """CREATE TABLE history (
    id TEXT PRIMARY KEY NOT NULL, memory_id TEXT NOT NULL,
    old_memory TEXT, new_memory TEXT, event TEXT NOT NULL,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    is_deleted INTEGER NOT NULL, role TEXT NOT NULL, actor_id TEXT
)"""
_LEGACY = _SCHEMA.replace("new_memory TEXT,", "new_memory TEXT NOT NULL,")
_COLUMNS = "rowid,id,memory_id,old_memory,new_memory,event,created_at,updated_at,is_deleted,role,actor_id"


def _ensure_schema(db: sqlite3.Connection) -> None:
    row = db.execute("SELECT sql FROM sqlite_schema WHERE type='table' AND name='history'").fetchone()
    if row is None:
        db.execute(_SCHEMA)
        return

    # 只认已发布的两种布局，避免迁移时丢失自定义约束。重命名会给表名加双引号。
    sql = row[0].replace('"history"', "history").split()
    if sql == _SCHEMA.split():
        return
    custom = db.execute(
        """SELECT 1 FROM sqlite_schema
           WHERE NOT (type='table' AND name='history') AND name NOT GLOB 'sqlite_*'"""
    ).fetchone()
    if sql != _LEGACY.split() or custom:
        raise ValueError("无法安全升级自定义 history 结构")

    # sqlite3 在第一条 DDL 前不会自动开始事务，必须显式开启。
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(_SCHEMA.replace("TABLE history", "TABLE history_next"))
        db.execute(f"INSERT INTO history_next ({_COLUMNS}) SELECT {_COLUMNS} FROM history ORDER BY rowid")
        old = f"SELECT {_COLUMNS} FROM history"
        new = f"SELECT {_COLUMNS} FROM history_next"
        if (
            db.execute("SELECT (SELECT count(*) FROM history) != (SELECT count(*) FROM history_next)").fetchone()[0]
            or db.execute(f"{old} EXCEPT {new} LIMIT 1").fetchone()
            or db.execute(f"{new} EXCEPT {old} LIMIT 1").fetchone()
        ):
            raise sqlite3.IntegrityError("历史表复制校验失败")
        db.execute("DROP TABLE history")
        db.execute("ALTER TABLE history_next RENAME TO history")
        columns = db.execute("PRAGMA table_info(history)").fetchall()
        if columns[3][1:4] != ("new_memory", "TEXT", 0) or db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise sqlite3.IntegrityError("历史表升级校验失败")


class History:
    def __init__(self, path: Path):
        self.connection = sqlite3.connect(path)
        try:
            _ensure_schema(self.connection)
        except BaseException:
            self.close()
            raise

    def append(self, event: HistoryEvent) -> None:
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO history (id, memory_id, old_memory, new_memory, event,
                    created_at, updated_at, is_deleted, role, actor_id)
                VALUES (:id, :memory_id, :old_memory, :new_memory, :event,
                    :created_at, :updated_at, :is_deleted, :role, :actor_id)
            """,
                asdict(event),
            )

    def read_history(self, memory_id: str) -> list[HistoryEvent]:
        cursor = self.connection.cursor()
        cursor.row_factory = sqlite3.Row
        rows = cursor.execute(
            """SELECT * FROM history WHERE memory_id = ?
               ORDER BY created_at, DATETIME(updated_at), rowid""",
            (memory_id,),
        )
        return [HistoryEvent(**dict(row, is_deleted=bool(row["is_deleted"]))) for row in rows]

    def close(self) -> None:
        self.connection.close()
