"""db.py — Minimal async SQLite helper shared by metadata and session_manager."""

import aiosqlite
import storage.checkpointer as checkpointer


async def db_execute(sql: str, params=(), *, fetch: bool = False, sqlite_conn=None):
    own = sqlite_conn is None
    db = sqlite_conn or await aiosqlite.connect(str(checkpointer.SQLITE_DB_PATH))
    try:
        if fetch:
            async with db.execute(sql, params) as cur:
                return await cur.fetchall()
        await db.execute(sql, params)
        await db.commit()
        return None
    finally:
        if own:
            await db.close()


async def db_execute_batch(statements: list[str], *, sqlite_conn=None):
    own = sqlite_conn is None
    db = sqlite_conn or await aiosqlite.connect(str(checkpointer.SQLITE_DB_PATH))
    try:
        for sql in statements:
            await db.execute(sql)
        await db.commit()
    finally:
        if own:
            await db.close()
