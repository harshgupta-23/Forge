"""test_storage.py — SQLite checkpointer, tree branching, node_root switching, undo, and session CRUD."""

import asyncio
from langchain_core.messages import HumanMessage, AIMessage
from langgraph.graph import StateGraph, END

import storage.checkpointer as cp_mod
from storage.checkpointer import CheckpointManager
from storage.metadata import MetadataStore
from storage.session_manager import SessionManager
from storage.tree_adapter import checkpoints_to_tree_data
from engine.state import AgentState


def _build_echo_graph(checkpointer):
    async def echo_node(state: AgentState):
        last = state["messages"][-1].content
        return {"messages": [AIMessage(content=f"echo:{last}")], "iteration": state.get("iteration", 0) + 1}

    wf = StateGraph(AgentState)
    wf.add_node("agent", echo_node)
    wf.set_entry_point("agent")
    wf.add_edge("agent", END)
    return wf.compile(checkpointer=checkpointer)


def test_sqlite_checkpoint_branching_root_and_undo(tmp_db_path, monkeypatch):
    monkeypatch.setattr(cp_mod, "SQLITE_DB_PATH", tmp_db_path)

    async def _run():
        cm = CheckpointManager(db_path=tmp_db_path)
        meta = MetadataStore()
        meta.sqlite_path = tmp_db_path
        sm = SessionManager()

        saver = await cm.initialize()
        await meta.setup()
        graph = _build_echo_graph(saver)
        tid = "sess_test_branch"

        try:
            # Turn 1 from root
            await graph.ainvoke(
                {"messages": [HumanMessage(content="turn 1")], "attached_files": {}, "iteration": 0},
                config={"configurable": {"thread_id": tid}},
            )
            snaps1 = [s async for s in graph.aget_state_history({"configurable": {"thread_id": tid}})]
            turn1_cid = snaps1[0].config["configurable"]["checkpoint_id"]

            # Turn 2 on main branch
            await graph.ainvoke(
                {"messages": [HumanMessage(content="turn 2A")], "attached_files": {}, "iteration": 0},
                config={"configurable": {"thread_id": tid, "checkpoint_id": turn1_cid}},
            )
            # Fork Turn 2B from Turn 1
            await graph.ainvoke(
                {"messages": [HumanMessage(content="turn 2B")], "attached_files": {}, "iteration": 0},
                config={"configurable": {"thread_id": tid, "checkpoint_id": turn1_cid}},
            )
            # Fork fresh parallel branch directly from node_root
            await graph.ainvoke(
                {"messages": [HumanMessage(content="fresh root branch")], "attached_files": {}, "iteration": 0},
                config={"configurable": {"thread_id": tid, "checkpoint_id": "node_root"}},
            )

            snaps = [s async for s in graph.aget_state_history({"configurable": {"thread_id": tid}})]
            await meta.set_label(tid, turn1_cid, "First Turn")
            labels = await meta.get_labels(tid)
            assert labels[turn1_cid] == "First Turn"

            # Tree topology checks
            tree = checkpoints_to_tree_data(tid, snaps, active_checkpoint_id="node_root", labels=labels, allow_root_active=True)
            assert tree["active_node_id"] == "node_root"
            assert len(tree["nodes"]["node_root"]["children_ids"]) == 2
            assert len(tree["nodes"][turn1_cid]["children_ids"]) == 2

            # Undo side branch 2B -> leaves main branch 2A intact
            side_cid = tree["nodes"][turn1_cid]["children_ids"][1]
            new_active, _ = await sm.undo(tid, graph, target_node_id=side_cid)
            assert new_active == turn1_cid

            snaps_after = [s async for s in graph.aget_state_history({"configurable": {"thread_id": tid}})]
            tree_after = checkpoints_to_tree_data(tid, snaps_after, active_checkpoint_id=new_active, labels=labels)
            assert len(tree_after["nodes"][turn1_cid]["children_ids"]) == 1

            # Session CRUD (record, list, rename, delete)
            await sm.record_turn(tid, preview="turn 1", node_count=3)
            listed = await sm.list_sessions()
            assert any(s["session_id"] == tid and s["node_count"] == 3 for s in listed)

            await sm.rename_session(tid, "Renamed Session")
            listed2 = await sm.list_sessions()
            assert next(s for s in listed2 if s["session_id"] == tid)["label"] == "Renamed Session"

            await sm.delete_session(tid)
            assert all(s["session_id"] != tid for s in await sm.list_sessions())
        finally:
            await meta.close()
            await cm.close()

    asyncio.run(_run())
