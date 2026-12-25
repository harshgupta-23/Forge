"""db.py — Minimal async SQLite helper shared by metadata and session_manager."""

import aiosqlite
import storage.checkpointer as checkpointer


async def db_execute(sql: str, params=(), *, fetch: bool = False, db_path=None):
    target = str(db_path or checkpointer.SQLITE_DB_PATH)
    async with aiosqlite.connect(target) as db:
        await db.execute("PRAGMA busy_timeout=5000;")
        if fetch:
            async with db.execute(sql, params) as cur:
                return await cur.fetchall()
        await db.execute(sql, params)
        await db.commit()
        return None


async def db_execute_batch(statements: list[str], *, db_path=None):
    target = str(db_path or checkpointer.SQLITE_DB_PATH)
    async with aiosqlite.connect(target) as db:
        await db.execute("PRAGMA busy_timeout=5000;")
        for sql in statements:
            await db.execute(sql)
        await db.commit()
