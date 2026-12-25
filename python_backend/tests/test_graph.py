"""test_graph.py — Inbound WS schemas, Gemma role alternation, graph loop, 2-strike recovery, pruning, HTTP routes."""

import asyncio
import base64
import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from langgraph.graph import END
from pydantic import TypeAdapter, ValidationError

from server.schemas.events import InboundEvent
from server.main import create_app
from engine.utils import build_model_contents, _strip_thoughts
from engine.graph import build_graph
from engine.nodes.agent import StreamingThoughtFilter
from engine.nodes.evaluator import should_continue, recovery_node
from engine.pruner import DynamicContextPruner


def test_inbound_event_validation():
    adapter = TypeAdapter(InboundEvent)
    assert adapter.validate_python({"type": "user_message", "content": "hi"}).content == "hi"
    assert adapter.validate_python({"type": "rename_session", "data": {"session_id": "s1", "label": "Demo"}}).data.label == "Demo"
    assert adapter.validate_python({"type": "delete_session", "data": {"session_id": "s1"}}).data.session_id == "s1"
    with pytest.raises(ValidationError):
        adapter.validate_python({"type": "nonexistent_event"})


def test_gemma_role_alternation_and_thought_stripping():
    msgs = [
        HumanMessage(content="Find logs"),
        AIMessage(content="Calling tools"),
        ToolMessage(content="log1", name="read_file", tool_call_id="c1"),
        ToolMessage(content="log2", name="read_file", tool_call_id="c2"),
        AIMessage(content="Done"),
    ]
    contents = build_model_contents(msgs, attached_files={"notes.txt": "/tmp/notes.txt"})
    roles = [m["role"] for m in contents]
    assert roles == ["system", "user", "assistant", "user", "assistant"]
    assert "log1" in contents[3]["content"] and "log2" in contents[3]["content"]
    assert _strip_thoughts("<thought>secret plan</thought>Hello!") == "Hello!"


def test_streaming_thought_filter():
    async def _run():
        q: asyncio.Queue = asyncio.Queue()
        flt = StreamingThoughtFilter(q)
        for chunk in ["<thou", "ght>internal ", "reasoning</thought>", "Final ", "answer"]:
            await flt.feed(chunk)
        await flt.flush()
        tokens = []
        while not q.empty():
            _, tok = q.get_nowait()
            tokens.append(tok)
        return "".join(tokens)

    assert asyncio.run(_run()) == "Final answer"


def test_graph_compiles_with_three_nodes():
    g = build_graph()
    assert set(g.nodes.keys()) >= {"agent", "tools", "recovery"}


def test_two_strike_loop_recovery():
    tc = {"id": "c2", "name": "read_file", "args": {"file_path": "/bad"}}
    msgs = [
        HumanMessage(content="read /bad"),
        AIMessage(content="", tool_calls=[{"id": "c1", "name": "read_file", "args": {"file_path": "/bad"}}]),
        ToolMessage(content="[Error]: Access Denied", name="read_file", tool_call_id="c1"),
        AIMessage(content="", tool_calls=[tc]),
    ]
    # Strike 1 -> routes to recovery
    state = {"messages": msgs, "attached_files": {}, "iteration": 2, "warned_signatures": []}
    assert should_continue(state) == "recovery"

    # recovery_node injects matching ToolMessage and records warned signature
    rec = asyncio.run(recovery_node(state))
    assert len(rec["messages"]) == 1
    assert isinstance(rec["messages"][0], ToolMessage)
    assert rec["messages"][0].tool_call_id == "c2"
    assert len(rec["warned_signatures"]) == 1

    # Strike 2 -> same failing call after warning -> halts at END
    state_strike2 = {**state, "warned_signatures": rec["warned_signatures"]}
    assert should_continue(state_strike2) == END


def test_dynamic_context_pruner_tombstones_and_truncates():
    pruner = DynamicContextPruner(max_tool_output_tokens=40, preserve_recent_turns=1)
    big_output = "\n".join(f"line {i}: payload data here" for i in range(40))
    msgs = [
        HumanMessage(content="Root goal"),
        AIMessage(content="Trying tool"),
        ToolMessage(content="Traceback (most recent call last):\nFileNotFoundError: nope.txt", name="read_file", tool_call_id="1"),
        ToolMessage(content=big_output, name="list_directory", tool_call_id="2"),
        HumanMessage(content="Latest turn"),
        AIMessage(content="Latest reply"),
    ]
    pruned = pruner.prune_context(msgs)
    assert pruned[0].content == "Root goal"
    assert pruned[-2].content == "Latest turn"
    assert "Earlier tool error pruned" in pruned[2].content
    assert "lines pruned" in pruned[3].content


def test_http_health_and_upload():
    app = create_app()
    with TestClient(app) as client:
        r = client.get("/health")
        assert r.status_code == 200 and r.json()["status"] == "ok"

        b64 = base64.b64encode(b"hello forge").decode()
        u = client.post("/api/upload", json={"name": "test_upload.txt", "content_base64": b64})
        assert u.status_code == 200
        assert u.json()["name"] == "test_upload.txt"
