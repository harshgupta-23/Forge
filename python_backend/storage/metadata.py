"""metadata.py — Sidecar SQLite tables for node labels and session summaries."""

import asyncio
from datetime import datetime, timezone
from typing import Optional

import aiosqlite
import storage.checkpointer as checkpointer
from storage.db import db_execute, db_execute_batch


class MetadataStore:
    """Stores mutable node labels and session summaries alongside immutable LangGraph checkpoints."""

    def __init__(self):
        self._conn: Optional[aiosqlite.Connection] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self.sqlite_path = None

    async def _get_conn(self) -> aiosqlite.Connection:
        loop = asyncio.get_running_loop()
        if self._conn is not None and (self._loop is None or self._loop.is_closed() or self._loop != loop):
            try:
                self._conn.stop()
            except Exception:
                pass
            self._conn = None
            self._loop = None

        if self._conn is None:
            path = self.sqlite_path or checkpointer.SQLITE_DB_PATH
            self._conn = await aiosqlite.connect(str(path))
            self._loop = loop
        return self._conn

    async def close(self) -> None:
        if self._conn is not None:
            try:
                if self._loop and not self._loop.is_closed():
                    await self._conn.close()
                else:
                    self._conn.stop()
            except Exception:
                pass
            self._conn = None
            self._loop = None

    async def setup(self) -> None:
        ddl = [
            """CREATE TABLE IF NOT EXISTS forge_checkpoint_metadata (
                thread_id TEXT NOT NULL,
                checkpoint_id TEXT PRIMARY KEY,
                label TEXT,
                created_at TEXT
            );""",
            """CREATE TABLE IF NOT EXISTS forge_session_summaries (
                thread_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                node_count INTEGER DEFAULT 0,
                preview TEXT DEFAULT '',
                label TEXT
            );""",
        ]
        await db_execute_batch(ddl, sqlite_conn=await self._get_conn())

    async def set_label(self, thread_id: str, checkpoint_id: str, label: Optional[str]) -> None:
        now = datetime.now(timezone.utc).isoformat()
        await db_execute(
            """INSERT INTO forge_checkpoint_metadata (thread_id, checkpoint_id, label, created_at)
               VALUES (?, ?, ?, ?)
               ON CONFLICT (checkpoint_id) DO UPDATE SET label = EXCLUDED.label;""",
            (thread_id, checkpoint_id, label, now),
            sqlite_conn=await self._get_conn(),
        )

    async def get_labels(self, thread_id: str) -> dict[str, str]:
        path = self.sqlite_path or checkpointer.SQLITE_DB_PATH
        if not path.exists() and self._conn is None:
            return {}
        rows = await db_execute(
            "SELECT checkpoint_id, label FROM forge_checkpoint_metadata WHERE thread_id = ?;",
            (thread_id,),
            fetch=True,
            sqlite_conn=await self._get_conn(),
        )
        return {r[0]: r[1] for r in rows if r[1]}


metadata_store = MetadataStore()
