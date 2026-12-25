"""metadata.py — Sidecar SQLite tables for node labels and session summaries."""

from datetime import datetime, timezone
from typing import Optional

import storage.checkpointer as checkpointer
from storage.db import db_execute, db_execute_batch


class MetadataStore:
    """Stores mutable node labels and session summaries alongside immutable LangGraph checkpoints."""

    def __init__(self):
        self.sqlite_path = None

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
        await db_execute_batch(ddl, db_path=self.sqlite_path)

    async def set_label(self, thread_id: str, checkpoint_id: str, label: Optional[str]) -> None:
        now = datetime.now(timezone.utc).isoformat()
        await db_execute(
            """INSERT INTO forge_checkpoint_metadata (thread_id, checkpoint_id, label, created_at)
               VALUES (?, ?, ?, ?)
               ON CONFLICT (checkpoint_id) DO UPDATE SET label = EXCLUDED.label;""",
            (thread_id, checkpoint_id, label, now),
            db_path=self.sqlite_path,
        )

    async def get_labels(self, thread_id: str) -> dict[str, str]:
        path = self.sqlite_path or checkpointer.SQLITE_DB_PATH
        if not path.exists():
            return {}
        rows = await db_execute(
            "SELECT checkpoint_id, label FROM forge_checkpoint_metadata WHERE thread_id = ?;",
            (thread_id,),
            fetch=True,
            db_path=self.sqlite_path,
        )
        return {r[0]: r[1] for r in rows if r[1]}


metadata_store = MetadataStore()
