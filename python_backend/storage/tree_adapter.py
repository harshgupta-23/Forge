"""tree_adapter.py — Converts LangGraph checkpoint snapshots into the frontend tree graph format."""

from typing import Any, Optional
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage, BaseMessage
from server.dependencies import serialize_message
from engine.utils import estimate_tokens


def extract_turn_messages(
    current_msgs: list[BaseMessage],
    parent_msgs: list[BaseMessage],
) -> tuple[Optional[dict], Optional[dict], list[dict], list[dict], list[dict]]:
    """Extracts new messages added during a turn (user, agent, tool calls/results)."""
    parent_len = len(parent_msgs) if parent_msgs else 0
    delta_msgs = current_msgs[parent_len:] if len(current_msgs) >= parent_len else current_msgs

    user_msg = None
    agent_msg = None
    tool_calls: list[dict] = []
    tool_results: list[dict] = []
    inter_serialized: list[dict] = []

    for msg in delta_msgs:
        if isinstance(msg, HumanMessage) and not user_msg:
            content = str(msg.content)
            user_msg = {"role": "user", "content": content, "tokens": estimate_tokens(content)}
        elif isinstance(msg, AIMessage):
            if getattr(msg, "tool_calls", None):
                tool_calls.extend(msg.tool_calls)
            content = str(msg.content or "")
            agent_msg = {
                "role": "assistant",
                "content": content,
                "tool_calls": tool_calls,
                "tool_results": tool_results,
                "tokens": estimate_tokens(content),
            }
        elif isinstance(msg, ToolMessage):
            content = str(msg.content or "")
            tool_results.append({
                "name": getattr(msg, "name", "tool"),
                "content": content,
                "summary": content.split("\n", 1)[0][:80] if content else "",
                "tokens": estimate_tokens(content),
            })
            if agent_msg:
                agent_msg["tool_results"] = tool_results

        ser = serialize_message(msg)
        if ser:
            inter_serialized.append(ser)

    return user_msg, agent_msg, tool_calls, tool_results, inter_serialized


def checkpoints_to_tree_data(
    thread_id: str,
    snapshots: list[Any],
    active_checkpoint_id: Optional[str] = None,
    labels: Optional[dict[str, str]] = None,
    allow_root_active: bool = False,
) -> dict[str, Any]:
    """Aggregates completed LangGraph turns (snapshot.next == ()) into an adjacency tree."""
    labels = labels or {}
    snapshot_map = {
        cid: s for s in snapshots
        if (cid := s.config.get("configurable", {}).get("checkpoint_id"))
    }
    turn_snapshots = [s for s in reversed(snapshots) if not s.next and s.config.get("configurable", {}).get("checkpoint_id")]

    root_id = "node_root"
    nodes: dict[str, Any] = {
        root_id: {
            "id": root_id,
            "parent_id": None,
            "children_ids": [],
            "created_at": "",
            "type": "root",
            "user_message": None,
            "agent_message": None,
            "tool_calls": [],
            "tool_results": [],
            "label": None,
            "intermediate_messages": [],
            "tokens": {"user": 0, "tools": 0, "agent": 0, "total": 0},
        }
    }

    seen_turns: set[str] = set()
    for turn in turn_snapshots:
        turn_cid = turn.config["configurable"]["checkpoint_id"]

        # Walk parent chain until we hit the nearest ancestor turn boundary
        parent_turn_id = root_id
        curr = turn
        while curr:
            p_cid = curr.parent_config.get("configurable", {}).get("checkpoint_id") if curr.parent_config else None
            if not p_cid or p_cid not in snapshot_map:
                break
            if p_cid in seen_turns:
                parent_turn_id = p_cid
                break
            curr = snapshot_map[p_cid]

        curr_msgs = turn.values.get("messages", [])
        parent_msgs = snapshot_map[parent_turn_id].values.get("messages", []) if parent_turn_id in snapshot_map else []
        u_msg, a_msg, t_calls, t_results, inter_msgs = extract_turn_messages(curr_msgs, parent_msgs)

        u_tok = u_msg["tokens"] if u_msg else 0
        t_tok = sum(estimate_tokens(tc.get("name", "")) + estimate_tokens(str(tc.get("args", ""))) for tc in t_calls) + sum(r["tokens"] for r in t_results)
        a_tok = a_msg["tokens"] if a_msg else 0

        nodes[turn_cid] = {
            "id": turn_cid,
            "parent_id": parent_turn_id,
            "children_ids": [],
            "created_at": str(getattr(turn, "created_at", "")),
            "type": "turn",
            "user_message": u_msg,
            "agent_message": a_msg,
            "tool_calls": t_calls,
            "tool_results": t_results,
            "label": labels.get(turn_cid),
            "intermediate_messages": inter_msgs,
            "tokens": {"user": u_tok, "tools": t_tok, "agent": a_tok, "total": u_tok + t_tok + a_tok},
        }
        seen_turns.add(turn_cid)
        if turn_cid not in nodes[parent_turn_id]["children_ids"]:
            nodes[parent_turn_id]["children_ids"].append(turn_cid)

    effective_active = active_checkpoint_id
    if not effective_active or (not allow_root_active and effective_active == root_id) or effective_active not in nodes:
        effective_active = turn_snapshots[-1].config["configurable"]["checkpoint_id"] if turn_snapshots else root_id

    return {
        "type": "tree_data",
        "session_id": thread_id,
        "root_id": root_id,
        "active_node_id": effective_active,
        "nodes": nodes,
    }
