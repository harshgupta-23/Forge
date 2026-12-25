"""ws.py — WebSocket endpoint for streaming agent execution, branching tree state, and session CRUD."""

import asyncio
import json
import os
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from langchain_core.messages import HumanMessage
from pydantic import TypeAdapter

from server.schemas.events import InboundEvent
from server.dependencies import (
    SESSION_DIR,
    load_config,
    save_config,
    apply_config_to_env,
    set_active_config,
    serialize_message,
)
from engine.utils import count_tokens, estimate_tokens, summarise_history
from engine.graph import get_compiled_graph, stream_graph_execution
from storage import metadata_store, checkpoints_to_tree_data, session_manager
from storage.tree_adapter import extract_turn_messages

ws_router = APIRouter()
inbound_adapter = TypeAdapter(InboundEvent)

active_sockets: set[WebSocket] = set()
shutdown_task: asyncio.Task | None = None
server_instance = None


def set_server_instance(srv) -> None:
    global server_instance
    server_instance = srv


def _new_session_id() -> str:
    return f"sess_{datetime.now(timezone.utc).strftime('%Y-%m-%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"


async def _send(ws: WebSocket, event_type: str, **payload: Any) -> None:
    await ws.send_text(json.dumps({"type": event_type, **payload}))


async def _delayed_shutdown(delay_seconds: int = 5) -> None:
    await asyncio.sleep(delay_seconds)
    if active_sockets:
        return
    print(f"[server] No clients connected for {delay_seconds}s. Shutting down...")
    if server_instance:
        server_instance.should_exit = True
    else:
        os._exit(0)


class ActiveSession:
    def __init__(self, thread_id: str | None = None):
        self.thread_id = thread_id or _new_session_id()
        self.attached_files: dict[str, str] = {}
        self.stop_event: threading.Event | None = None
        self.generation_task: asyncio.Task | None = None

    def reset(self, new_thread_id: str) -> None:
        if self.stop_event:
            self.stop_event.set()
        if self.generation_task and not self.generation_task.done():
            self.generation_task.cancel()
        self.generation_task = None
        self.stop_event = None
        self.attached_files = {}
        self.thread_id = new_thread_id


async def _push_state_and_tree(ws: WebSocket, thread_id: str) -> None:
    """Queries checkpointer snapshots and sends chat_history + tree_data to the client."""
    graph = get_compiled_graph()
    snapshots = [s async for s in graph.aget_state_history({"configurable": {"thread_id": thread_id}})]
    labels = await metadata_store.get_labels(thread_id)
    active_cid = session_manager.get_active_checkpoint(thread_id)

    tree = checkpoints_to_tree_data(thread_id, snapshots, active_cid, labels, allow_root_active=True)
    effective_active = tree["active_node_id"]
    session_manager.set_active_checkpoint(thread_id, effective_active)

    active_msgs = []
    if effective_active != "node_root":
        for s in snapshots:
            if s.config.get("configurable", {}).get("checkpoint_id") == effective_active:
                active_msgs = s.values.get("messages", [])
                break

    serialized = [m for msg in active_msgs if (m := serialize_message(msg)) is not None]
    await _send(ws, "chat_history", messages=serialized, active_node_id=effective_active)
    await _send(ws, "tree_data", session_id=thread_id, root_id=tree["root_id"], active_node_id=effective_active, nodes=tree["nodes"])


@ws_router.websocket("/")
@ws_router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    global shutdown_task
    await websocket.accept()
    set_active_config(load_config())

    session = ActiveSession()
    active_sockets.add(websocket)
    if shutdown_task and not shutdown_task.done():
        shutdown_task.cancel()

    async def _run_turn(delta: dict[str, Any], t_id: str, c_id: str | None):
        queue: asyncio.Queue = asyncio.Queue()
        pruned_savings = 0
        graph_task = asyncio.create_task(
            stream_graph_execution(delta, queue, thread_id=t_id, checkpoint_id=c_id, stop_event=session.stop_event)
        )
        try:
            while True:
                ev, payload = await queue.get()
                if ev == "__end__":
                    await _send(websocket, "done")
                    break
                elif ev == "token_savings" and isinstance(payload, tuple) and len(payload) == 3:
                    pruned_savings = payload[2]
                elif ev == "token":
                    await _send(websocket, "token", content=str(payload))
                elif ev == "tool_start":
                    await _send(websocket, "tool_start", content=str(payload))
                elif ev == "tool_done":
                    if isinstance(payload, tuple) and len(payload) == 2:
                        await _send(websocket, "tool_done", content=str(payload[0]), tokens=payload[1])
                    else:
                        await _send(websocket, "tool_done", content=str(payload))
                elif ev == "status":
                    await _send(websocket, "status", content=str(payload))
                elif ev == "error":
                    await _send(websocket, "error", content=str(payload))
                elif ev in ("done", "cancelled"):
                    graph = get_compiled_graph()
                    snapshots = [s async for s in graph.aget_state_history({"configurable": {"thread_id": t_id}})]
                    if snapshots:
                        latest_cid = snapshots[0].config.get("configurable", {}).get("checkpoint_id")
                        if latest_cid:
                            session_manager.set_active_checkpoint(t_id, latest_cid)

                        active_msgs = snapshots[0].values.get("messages", [])
                        total_ctx = count_tokens(active_msgs)

                        if c_id == "node_root":
                            parent_msgs = []
                        elif c_id:
                            p_snap = next((s for s in snapshots if s.config.get("configurable", {}).get("checkpoint_id") == c_id), None)
                            parent_msgs = p_snap.values.get("messages", []) if p_snap else []
                        else:
                            p_snap = next((s for s in snapshots[1:] if not s.next), None)
                            parent_msgs = p_snap.values.get("messages", []) if p_snap else []

                        u_msg, a_msg, t_calls, t_results, _ = extract_turn_messages(active_msgs, parent_msgs)
                        u_tok = u_msg["tokens"] if u_msg else 0
                        t_tok = sum(estimate_tokens(tc.get("name", "")) + estimate_tokens(str(tc.get("args", ""))) for tc in t_calls) + sum(r["tokens"] for r in t_results)
                        a_tok = a_msg["tokens"] if a_msg else 0
                        turn_tok = u_tok + t_tok + a_tok

                        await _send(
                            websocket,
                            "token_count",
                            content=total_ctx,
                            breakdown={
                                "user": u_tok,
                                "tools": t_tok,
                                "agent": a_tok,
                                "turn_total": turn_tok,
                                "context_total": total_ctx,
                                "pruned_savings": pruned_savings,
                            },
                        )

                        preview = (u_msg.get("content", "") if u_msg else "")[:60]
                        node_count = len([s for s in snapshots if not s.next]) + 1
                        await session_manager.record_turn(t_id, preview, node_count=node_count)

                    if ev == "cancelled":
                        await _send(websocket, "status", content="Generation stopped by user.")
                    await _push_state_and_tree(websocket, t_id)
        except Exception as exc:
            await _send(websocket, "error", content=str(exc))
            await _send(websocket, "done")
        finally:
            if not graph_task.done():
                graph_task.cancel()

    try:
        while True:
            raw_text = await websocket.receive_text()
            try:
                event = inbound_adapter.validate_json(raw_text)
            except Exception as exc:
                await _send(websocket, "error", content=f"Invalid event frame: {exc}")
                continue

            ev = event.type

            if ev == "get_config":
                await _send(websocket, "config", data=load_config())
                await _push_state_and_tree(websocket, session.thread_id)

            elif ev == "save_config":
                set_active_config(event.data)
                save_config(event.data)
                apply_config_to_env(event.data)
                await _send(websocket, "status", content="Configuration saved and applied.")

            elif ev == "save_session":
                full_path = SESSION_DIR / f"session_{session.thread_id}.txt"
                try:
                    full_path.write_text(event.content or "", encoding="utf-8")
                    await _send(websocket, "status", content=f"Session saved → {full_path}")
                except Exception as exc:
                    await _send(websocket, "error", content=f"Could not save session: {exc}")

            elif ev == "list_sessions":
                await _send(websocket, "session_list", sessions=await session_manager.list_sessions())

            elif ev == "load_session":
                target_id = (event.data or {}).get("session_id") if isinstance(event.data, dict) else event.content
                if not target_id:
                    await _send(websocket, "error", content="No session_id specified.")
                else:
                    session.reset(target_id)
                    await _send(websocket, "status", content=f"Resumed session ({target_id}).")
                    await _push_state_and_tree(websocket, target_id)

            elif ev == "rename_session":
                await session_manager.rename_session(event.data.session_id, event.data.label)
                await _send(websocket, "session_list", sessions=await session_manager.list_sessions())
                await _send(websocket, "status", content=f"Session renamed to '{event.data.label}'")

            elif ev == "delete_session":
                target_id = event.data.session_id
                await session_manager.delete_session(target_id)
                try:
                    from rag.vector_store import get_vector_store
                    await get_vector_store().delete_session_chunks(target_id)
                except Exception:
                    pass
                if session.thread_id == target_id:
                    session.reset(_new_session_id())
                    session_manager.set_active_checkpoint(session.thread_id, "node_root")
                    await _push_state_and_tree(websocket, session.thread_id)
                await _send(websocket, "session_list", sessions=await session_manager.list_sessions())
                await _send(websocket, "status", content="Session deleted.")

            elif ev == "shutdown":
                if server_instance:
                    server_instance.should_exit = True
                else:
                    os._exit(0)

            elif ev == "attach_file":
                if event.name and event.path:
                    session.attached_files[event.name] = event.path

                    async def _progress(step: str, pct: int, msg: str, count: int):
                        await _send(websocket, "indexing_progress", filename=event.name, step=step, progress_pct=pct, chunks_count=count, message=msg)

                    try:
                        from rag.ingestion import ingest_file
                        res = await ingest_file(file_path=event.path, session_id=session.thread_id, progress_callback=_progress)
                        await _send(websocket, "status", content=f"File attached & indexed ({res['chunks_count']} chunks): {event.name}")
                    except Exception as exc:
                        await _send(websocket, "indexing_progress", filename=event.name, step="error", progress_pct=0, chunks_count=0, message=f"Indexing notice: {exc}")
                        await _send(websocket, "status", content=f"File attached: {event.name}")

            elif ev == "clear":
                session.reset(_new_session_id())
                session_manager.set_active_checkpoint(session.thread_id, "node_root")
                await _send(websocket, "status", content="Started a new session.")
                await _push_state_and_tree(websocket, session.thread_id)

            elif ev == "undo":
                target_id = (
                    event.node_id
                    or (event.data.get("node_id") if isinstance(event.data, dict) else event.data)
                    or event.content
                )
                parent_cid, _ = await session_manager.undo(session.thread_id, get_compiled_graph(), target_node_id=target_id)
                msg = "Undone: turn & side branch removed." if parent_cid != "node_root" else "Undone: moved to conversation root."
                await _send(websocket, "status", content=msg)
                await _push_state_and_tree(websocket, session.thread_id)

            elif ev == "stop_generation":
                if session.stop_event and not session.stop_event.is_set():
                    session.stop_event.set()
                    await _send(websocket, "status", content="Stopping generation…")
                else:
                    await _send(websocket, "status", content="Nothing to stop.")

            elif ev == "summarise":
                graph = get_compiled_graph()
                snapshots = [s async for s in graph.aget_state_history({"configurable": {"thread_id": session.thread_id}})]
                turns = [s for s in snapshots if not s.next]
                if len(turns) <= 2:
                    await _send(websocket, "status", content="Conversation path too short to summarise.")
                else:
                    active_cid = session_manager.get_active_checkpoint(session.thread_id)
                    active_snap = next((s for s in turns if s.config.get("configurable", {}).get("checkpoint_id") == active_cid), turns[0])
                    active_msgs = active_snap.values.get("messages", [])
                    before = count_tokens(active_msgs)
                    compressed = await summarise_history(active_msgs, session.attached_files)
                    after = count_tokens(compressed)
                    summary_text = str(compressed[1].content) if len(compressed) > 1 else ""
                    res = await graph.aupdate_state(
                        {"configurable": {"thread_id": session.thread_id, "checkpoint_id": active_cid}},
                        {"messages": compressed},
                    )
                    new_cid = res.get("configurable", {}).get("checkpoint_id")
                    if new_cid:
                        session_manager.set_active_checkpoint(session.thread_id, new_cid)
                        await metadata_store.set_label(session.thread_id, new_cid, f"Summary of {len(turns) - 2} turns")
                    await _send(websocket, "status", content=f"History compressed: {before:,} → {after:,} tokens.")
                    await _send(websocket, "summarised", content=summary_text or "Summary complete.")
                    await _push_state_and_tree(websocket, session.thread_id)

            elif ev == "set_active":
                target_cid = event.content or event.data
                if target_cid:
                    session_manager.set_active_checkpoint(session.thread_id, target_cid)
                    await _send(websocket, "status", content="Switched active node.")
                    await _push_state_and_tree(websocket, session.thread_id)

            elif ev == "set_label":
                if event.data.node_id:
                    await metadata_store.set_label(session.thread_id, event.data.node_id, event.data.label)
                    await _send(websocket, "status", content="Updated node label.")
                    await _push_state_and_tree(websocket, session.thread_id)

            elif ev == "user_message":
                user_text = event.content.strip()
                if not user_text:
                    continue
                if session.generation_task and not session.generation_task.done():
                    await _send(websocket, "status", content="Already generating — stop it first or wait.")
                    continue
                cfg = load_config()
                if not cfg.get("API_KEY"):
                    await _send(websocket, "error", content="API_KEY is not set. Open Settings and add your key.")
                    await _send(websocket, "done")
                    continue
                set_active_config(cfg)

                active_cid = session_manager.get_active_checkpoint(session.thread_id)
                delta = {
                    "messages": [HumanMessage(content=user_text)],
                    "attached_files": session.attached_files,
                    "iteration": 0,
                }
                session.stop_event = threading.Event()
                session.generation_task = asyncio.create_task(_run_turn(delta, session.thread_id, active_cid))

    except WebSocketDisconnect:
        pass
    finally:
        if session.generation_task and not session.generation_task.done():
            session.generation_task.cancel()
        active_sockets.discard(websocket)
        if not active_sockets:
            shutdown_task = asyncio.create_task(_delayed_shutdown(5))
