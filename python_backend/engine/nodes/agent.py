"""agent.py — Core LLM reasoning node with real-time token streaming and <thought> filtering."""

import asyncio
import json
from typing import Any

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig
from engine.state import AgentState
from engine.utils import (
    get_async_openai_client,
    build_model_contents,
    convert_tools_to_openai_specs,
    calculate_token_savings,
    _strip_thoughts,
)
from engine.pruner import default_pruner
from tools import ALL_TOOLS


class StreamingThoughtFilter:
    """Streams clean tokens while suppressing <thought>...</thought> / <thinking>...</thinking> blocks."""

    def __init__(self, queue: asyncio.Queue | None):
        self.queue = queue
        self.buf = ""
        self.inside_thought = False
        self.suppress_all = False

    def mark_tool_call(self) -> None:
        self.suppress_all = True

    async def feed(self, text: str) -> None:
        if self.suppress_all or not text:
            return
        self.buf += text
        while self.buf:
            low = self.buf.lower()
            if self.inside_thought:
                for close_tag in ("</thought>", "</thinking>"):
                    idx = low.find(close_tag)
                    if idx != -1:
                        self.buf = self.buf[idx + len(close_tag):]
                        self.inside_thought = False
                        break
                else:
                    # Keep only enough tail to catch a split closing tag
                    self.buf = self.buf[-16:]
                    return
            else:
                tag_pos = -1
                for open_tag in ("<thought>", "<thinking>"):
                    idx = low.find(open_tag)
                    if idx != -1 and (tag_pos == -1 or idx < tag_pos):
                        tag_pos = idx
                if tag_pos != -1:
                    if tag_pos > 0 and self.queue:
                        await self.queue.put(("token", self.buf[:tag_pos]))
                    self.buf = self.buf[tag_pos:]
                    self.inside_thought = True
                else:
                    # Hold trailing partial '<...' tag until next chunk
                    last_lt = self.buf.rfind("<")
                    if last_lt != -1 and len(self.buf) - last_lt < 12:
                        emit, self.buf = self.buf[:last_lt], self.buf[last_lt:]
                    else:
                        emit, self.buf = self.buf, ""
                    if emit and self.queue:
                        await self.queue.put(("token", emit))
                    return

    async def flush(self) -> None:
        if not self.suppress_all and not self.inside_thought and self.buf and self.queue:
            await self.queue.put(("token", self.buf))
        self.buf = ""


async def agent_node(state: AgentState, config: RunnableConfig = None) -> dict[str, Any]:
    """Prunes context, streams LLM response tokens, and collects OpenAI-format tool calls."""
    cfg = (config or {}).get("configurable", {})
    queue: asyncio.Queue | None = cfg.get("queue")
    stop_event = cfg.get("stop_event")

    messages = state["messages"]
    attached = state.get("attached_files", {})
    client, model = get_async_openai_client()

    # 1. Non-destructive JIT context pruning
    pruned = default_pruner.prune_context(messages)
    raw_tok, pruned_tok, savings = calculate_token_savings(messages, pruned)
    if queue and savings > 0:
        await queue.put(("token_savings", (raw_tok, pruned_tok, savings)))

    contents = build_model_contents(pruned, attached)
    tool_specs = convert_tools_to_openai_specs(ALL_TOOLS)

    if stop_event and stop_event.is_set():
        return {"messages": [AIMessage(content="[Generation cancelled by user]")], "iteration": state.get("iteration", 0) + 1}

    if queue:
        await queue.put(("status", "Thinking…"))

    try:
        stream = await client.chat.completions.create(
            model=model,
            messages=contents,
            tools=tool_specs or None,
            stream=True,
        )
    except Exception as exc:
        if "tools" in str(exc).lower() or "unsupported" in str(exc).lower():
            try:
                stream = await client.chat.completions.create(model=model, messages=contents, stream=True)
            except Exception as inner:
                err = f"[API Error]: {inner}"
                if queue:
                    await queue.put(("error", err))
                return {"messages": [AIMessage(content=err)], "iteration": state.get("iteration", 0) + 1}
        else:
            err = f"[API Error]: {exc}"
            if queue:
                await queue.put(("error", err))
            return {"messages": [AIMessage(content=err)], "iteration": state.get("iteration", 0) + 1}

    content_chunks: list[str] = []
    tool_chunks: dict[int, dict[str, Any]] = {}
    thought_filter = StreamingThoughtFilter(queue)

    try:
        async for chunk in stream:
            if stop_event and stop_event.is_set():
                try:
                    await stream.close()
                except Exception:
                    pass
                break
            choice = chunk.choices[0] if chunk.choices else None
            if not choice:
                continue
            delta = choice.delta
            if delta.tool_calls:
                thought_filter.mark_tool_call()
                for tc in delta.tool_calls:
                    entry = tool_chunks.setdefault(tc.index, {"id": tc.id or f"call_{tc.index}", "name": [], "args": []})
                    if tc.id:
                        entry["id"] = tc.id
                    if tc.function and tc.function.name:
                        entry["name"].append(tc.function.name)
                    if tc.function and tc.function.arguments:
                        entry["args"].append(tc.function.arguments)
            if delta.content:
                content_chunks.append(delta.content)
                await thought_filter.feed(delta.content)
    except Exception as exc:
        if queue:
            await queue.put(("error", f"[Streaming Error]: {exc}"))

    parsed_tool_calls: list[dict[str, Any]] = []
    for idx in sorted(tool_chunks):
        raw = tool_chunks[idx]
        raw_args = "".join(raw["args"]).strip()
        try:
            args = json.loads(raw_args) if raw_args else {}
        except Exception:
            args = {}
        parsed_tool_calls.append({
            "name": "".join(raw["name"]),
            "args": args if isinstance(args, dict) else {},
            "id": raw["id"],
        })

    if not parsed_tool_calls:
        await thought_filter.flush()

    ai_msg = AIMessage(content=_strip_thoughts("".join(content_chunks)), tool_calls=parsed_tool_calls)
    return {"messages": [ai_msg], "iteration": state.get("iteration", 0) + 1}
