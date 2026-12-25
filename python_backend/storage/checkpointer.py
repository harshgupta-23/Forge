"""checkpointer.py — Local SQLite LangGraph checkpointer lifecycle manager."""

import asyncio
import pathlib
from contextlib import AsyncExitStack
from threading import Thread
from typing import Any

from server.dependencies import AGENT_HOME

SQLITE_DB_PATH = AGENT_HOME / "forge_checkpoints.db"

# Ensure aiosqlite worker threads are daemon threads so app shutdown never hangs.
try:
    import aiosqlite.core

    if not getattr(aiosqlite.core, "_FORGE_PATCHED", False):
        def _safe_worker_thread(tx):
            while True:
                future, fn = tx.get()
                try:
                    result = fn()
                    if future and not future.get_loop().is_closed():
                        future.get_loop().call_soon_threadsafe(aiosqlite.core.set_result, future, result)
                    if result is aiosqlite.core._STOP_RUNNING_SENTINEL:
                        break
                except BaseException as exc:
                    if future and not future.get_loop().is_closed():
                        future.get_loop().call_soon_threadsafe(aiosqlite.core.set_exception, future, exc)
                    if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                        raise

        _orig_init = aiosqlite.core.Connection.__init__

        def _daemon_init(self, *args, **kwargs):
            _orig_init(self, *args, **kwargs)
            if hasattr(self, "_tx"):
                self._thread = Thread(target=_safe_worker_thread, args=(self._tx,), daemon=True)

        def _safe_stop(self):
            self._running = False

            def _close_and_stop():
                if self._connection is not None:
                    try:
                        self._connection.close()
                    except Exception:
                        pass
                    self._connection = None
                return aiosqlite.core._STOP_RUNNING_SENTINEL

            future = None
            try:
                loop = asyncio.get_running_loop()
                if loop and not loop.is_closed():
                    future = loop.create_future()
            except RuntimeError:
                pass
            self._tx.put_nowait((future, _close_and_stop))
            return future

        aiosqlite.core.Connection.__init__ = _daemon_init
        aiosqlite.core.Connection.stop = _safe_stop
        aiosqlite.core._FORGE_PATCHED = True
except Exception:
    pass


class CheckpointManager:
    """Manages the local AsyncSqliteSaver lifecycle via AsyncExitStack."""

    def __init__(self, db_path: pathlib.Path | None = None):
        self.db_path = db_path
        self.exit_stack = AsyncExitStack()
        self.saver: Any = None
        self.backend_type = "sqlite"

    async def initialize(self) -> Any:
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

        target = str(self.db_path or SQLITE_DB_PATH)
        try:
            self.saver = await self.exit_stack.enter_async_context(AsyncSqliteSaver.from_conn_string(target))
            await self.saver.setup()
            await self.saver.conn.execute("PRAGMA journal_mode=WAL;")
            await self.saver.conn.execute("PRAGMA busy_timeout=5000;")
            self.backend_type = "sqlite"
            print(f"[checkpointer] SQLite checkpointer ready at {target}")
        except Exception as exc:
            print(f"[checkpointer] File SQLite failed ({exc}); using :memory:")
            self.saver = await self.exit_stack.enter_async_context(AsyncSqliteSaver.from_conn_string(":memory:"))
            await self.saver.setup()
            self.backend_type = "sqlite_memory"
        return self.saver

    async def close(self) -> None:
        await self.exit_stack.aclose()
        conn = getattr(self.saver, "conn", None)
        if conn and getattr(conn, "_connection", None):
            try:
                conn._connection.close()
            except Exception:
                pass
            conn._running = False
            conn._connection = None
        self.saver = None


checkpoint_manager = CheckpointManager()


def get_checkpointer():
    return checkpoint_manager.saver
