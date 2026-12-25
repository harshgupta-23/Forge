"""session_manager.py — Active branch pointers, undo/rollback, and session CRUD backed by SQLite."""

from datetime import datetime, timezone
from typing import Any, Optional

import aiosqlite
from langchain_core.messages import HumanMessage
import storage.checkpointer as checkpointer
from storage.db import db_execute


class SessionManager:
    """Tracks active checkpoint per thread, handles subtree undo, and lists sessions."""

    def __init__(self):
        self.active_checkpoints: dict[str, str] = {}
        self.current_thread_id: Optional[str] = None

    def get_active_checkpoint(self, thread_id: str) -> Optional[str]:
        return self.active_checkpoints.get(thread_id)

    def set_active_checkpoint(self, thread_id: str, checkpoint_id: str) -> None:
        self.active_checkpoints[thread_id] = checkpoint_id
        self.current_thread_id = thread_id

    async def delete_checkpoints(self, thread_id: str, checkpoint_ids: set[str]) -> None:
        """Bulk-deletes checkpoints, writes, and metadata for a set of checkpoint IDs."""
        if not checkpoint_ids or not checkpointer.SQLITE_DB_PATH.exists():
            return
        cids = list(checkpoint_ids)
        placeholders = ",".join("?" for _ in cids)
        params = [thread_id] + cids
        async with aiosqlite.connect(str(checkpointer.SQLITE_DB_PATH)) as db:
            for table in ("checkpoints", "writes", "forge_checkpoint_metadata"):
                try:
                    await db.execute(
                        f"DELETE FROM {table} WHERE thread_id = ? AND checkpoint_id IN ({placeholders});",
                        params,
                    )
                except Exception:
                    pass
            await db.commit()

    async def undo(self, thread_id: str, graph: Any, target_node_id: Optional[str] = None) -> tuple[str, list]:
        """Removes the target/active turn node and all its descendants, rolling back to parent turn."""
        snapshots = [s async for s in graph.aget_state_history({"configurable": {"thread_id": thread_id}})]
        if not snapshots:
            self.set_active_checkpoint(thread_id, "node_root")
            return "node_root", []

        snapshot_map = {
            cid: s for s in snapshots
            if (cid := s.config.get("configurable", {}).get("checkpoint_id"))
        }
        turn_snapshots = [s for s in snapshots if not s.next]
        if not turn_snapshots:
            self.set_active_checkpoint(thread_id, "node_root")
            return "node_root", []

        target_id = target_node_id or self.get_active_checkpoint(thread_id)
        if not target_id or target_id == "node_root":
            target_id = turn_snapshots[0].config.get("configurable", {}).get("checkpoint_id")

        from storage.tree_adapter import checkpoints_to_tree_data
        from storage.metadata import metadata_store

        labels = await metadata_store.get_labels(thread_id)
        nodes = checkpoints_to_tree_data(thread_id, snapshots, target_id, labels).get("nodes", {})

        if target_id not in nodes or target_id == "node_root":
            target_id = next(
                (cid for s in turn_snapshots if (cid := s.config.get("configurable", {}).get("checkpoint_id")) in nodes),
                None,
            )
        if not target_id or target_id == "node_root":
            self.set_active_checkpoint(thread_id, "node_root")
            return "node_root", []

        parent_turn_id = nodes[target_id].get("parent_id") or "node_root"

        # Collect target turn + all descendant turn nodes
        turns_to_remove: set[str] = set()
        queue = [target_id]
        while queue:
            curr = queue.pop(0)
            turns_to_remove.add(curr)
            for child in nodes.get(curr, {}).get("children_ids", []):
                if child not in turns_to_remove:
                    queue.append(child)

        # Map raw checkpoint parent -> children so intermediate step checkpoints are also removed
        children_cids: dict[str, list[str]] = {}
        for s in snapshots:
            cid = s.config.get("configurable", {}).get("checkpoint_id")
            p_cid = s.parent_config.get("configurable", {}).get("checkpoint_id") if s.parent_config else None
            if cid and p_cid:
                children_cids.setdefault(p_cid, []).append(cid)

        cids_to_delete: set[str] = set()
        for t_id in turns_to_remove:
            curr_snap = snapshot_map.get(t_id)
            while curr_snap:
                c_id = curr_snap.config.get("configurable", {}).get("checkpoint_id")
                if not c_id or c_id == parent_turn_id or (c_id in nodes and c_id not in turns_to_remove):
                    break
                cids_to_delete.add(c_id)
                p_id = curr_snap.parent_config.get("configurable", {}).get("checkpoint_id") if curr_snap.parent_config else None
                if not p_id or p_id == parent_turn_id:
                    break
                curr_snap = snapshot_map.get(p_id)

        fwd_queue = list(cids_to_delete)
        while fwd_queue:
            for ch in children_cids.get(fwd_queue.pop(0), []):
                if ch not in cids_to_delete:
                    cids_to_delete.add(ch)
                    fwd_queue.append(ch)

        cids_to_delete.discard(parent_turn_id)
        cids_to_delete.discard("node_root")
        await self.delete_checkpoints(thread_id, cids_to_delete)

        curr_active = self.get_active_checkpoint(thread_id)
        new_active = parent_turn_id if (not curr_active or curr_active in turns_to_remove or curr_active not in snapshot_map) else curr_active
        self.set_active_checkpoint(thread_id, new_active)

        restored = snapshot_map[new_active].values.get("messages", []) if new_active != "node_root" and new_active in snapshot_map else []
        return new_active, restored

    async def record_turn(
        self,
        thread_id: str,
        preview: str = "",
        node_count: Optional[int] = None,
        label: Optional[str] = None,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        count = node_count if node_count is not None else 1
        sql = """INSERT INTO forge_session_summaries (thread_id, created_at, updated_at, node_count, preview, label)
                 VALUES (?, ?, ?, ?, ?, ?)
                 ON CONFLICT (thread_id) DO UPDATE SET
                     updated_at = EXCLUDED.updated_at,
                     node_count = CASE WHEN ? IS NOT NULL THEN ? ELSE forge_session_summaries.node_count + 1 END,
                     preview = CASE WHEN forge_session_summaries.preview <> '' THEN forge_session_summaries.preview ELSE EXCLUDED.preview END,
                     label = COALESCE(EXCLUDED.label, forge_session_summaries.label);"""
        try:
            await db_execute(sql, (thread_id, now, now, count, preview, label, node_count, count))
        except Exception as exc:
            print(f"[session_manager] Failed to record turn: {exc}")

    async def rename_session(self, thread_id: str, label: str) -> None:
        await db_execute("UPDATE forge_session_summaries SET label = ? WHERE thread_id = ?;", (label, thread_id))

    async def delete_session(self, thread_id: str) -> None:
        for table in ("checkpoints", "writes", "forge_checkpoint_metadata", "forge_session_summaries"):
            try:
                await db_execute(f"DELETE FROM {table} WHERE thread_id = ?;", (thread_id,))
            except Exception:
                pass
        self.active_checkpoints.pop(thread_id, None)

    async def sync_missing_summaries(self, graph: Any) -> None:
        """Backfills forge_session_summaries for any checkpoint threads missing a summary row."""
        if not graph:
            return
        try:
            rows = await db_execute(
                """SELECT DISTINCT c.thread_id FROM checkpoints c
                   LEFT JOIN forge_session_summaries s ON c.thread_id = s.thread_id
                   WHERE s.thread_id IS NULL OR s.preview IS NULL OR s.preview = '';""",
                fetch=True,
            )
            missing = {r[0] for r in rows if r[0]}
        except Exception:
            missing = set()

        for tid in missing:
            try:
                snapshots = [s async for s in graph.aget_state_history({"configurable": {"thread_id": tid}})]
                turns = [s for s in snapshots if not s.next]
                if not turns:
                    continue
                preview = next(
                    (str(m.content)[:60] for m in turns[-1].values.get("messages", []) if isinstance(m, HumanMessage)),
                    "",
                )
                await self.record_turn(tid, preview=preview, node_count=len(turns) + 1)
            except Exception:
                continue

    async def list_sessions(self) -> list[dict[str, Any]]:
        try:
            rows = await db_execute(
                "SELECT thread_id, created_at, node_count, preview, label FROM forge_session_summaries ORDER BY updated_at DESC;",
                fetch=True,
            )
            return [
                {"session_id": r[0], "created_at": str(r[1]), "node_count": r[2], "preview": r[3] or "", "label": r[4]}
                for r in rows
            ]
        except Exception as exc:
            print(f"[session_manager] Failed to list sessions: {exc}")
            return []


session_manager = SessionManager()
