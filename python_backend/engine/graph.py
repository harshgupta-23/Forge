"""graph.py — LangGraph StateGraph (agent ⇄ tools / recovery) with checkpointed streaming."""

import asyncio
import threading
from typing import Any, Optional

from langchain_core.messages import BaseMessage
from langgraph.graph import StateGraph, END
from engine.state import AgentState
from engine.nodes.agent import agent_node
from engine.nodes.tools import tools_node
from engine.nodes.evaluator import should_continue, recovery_node


def build_graph(checkpointer: Optional[Any] = None):
    """Compiles the StateGraph: agent -> should_continue -> (tools | recovery | END)."""
    workflow = StateGraph(AgentState)
    workflow.add_node("agent", agent_node)
    workflow.add_node("tools", tools_node)
    workflow.add_node("recovery", recovery_node)

    workflow.set_entry_point("agent")
    workflow.add_conditional_edges(
        "agent",
        should_continue,
        {"tools": "tools", "recovery": "recovery", END: END},
    )
    workflow.add_edge("tools", "agent")
    workflow.add_edge("recovery", "agent")
    return workflow.compile(checkpointer=checkpointer)


compiled_graph = build_graph()


def set_compiled_graph(graph: Any) -> None:
    global compiled_graph
    compiled_graph = graph


def get_compiled_graph() -> Any:
    return compiled_graph


async def stream_graph_execution(
    delta_state: dict[str, Any],
    queue: asyncio.Queue,
    thread_id: Optional[str] = None,
    checkpoint_id: Optional[str] = None,
    stop_event: Optional[threading.Event] = None,
) -> list[BaseMessage]:
    """Executes one conversational turn on the compiled graph and emits completion events."""
    configurable: dict[str, Any] = {"queue": queue, "stop_event": stop_event}
    if thread_id:
        configurable["thread_id"] = thread_id
    if checkpoint_id:
        configurable["checkpoint_id"] = checkpoint_id

    try:
        final_state = await compiled_graph.ainvoke(delta_state, config={"configurable": configurable})
        final_messages = final_state.get("messages", [])
        await queue.put(("cancelled" if (stop_event and stop_event.is_set()) else "done", final_messages))
        return final_messages
    except Exception as exc:
        await queue.put(("error", f"[Graph Execution Error]: {exc}"))
        return []
    finally:
        await queue.put(("__end__", None))
