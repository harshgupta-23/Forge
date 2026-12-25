"""utils.py — Model clients, Gemma-safe message formatting, token estimation, and history summarisation."""

import os
import re
from typing import Any
from urllib.parse import urlparse

from langchain_core.messages import HumanMessage, AIMessage, ToolMessage, BaseMessage
from openai import OpenAI, AsyncOpenAI

_THOUGHT_RE = re.compile(r"<thought>.*?</thought>|<thinking>.*?</thinking>", re.DOTALL | re.IGNORECASE)


def _strip_thoughts(text: str) -> str:
    return _THOUGHT_RE.sub("", text).strip() if text else ""


SYSTEM_PROMPT = """You are an autonomous local-PC assistant with Python execution, workspace file access, web search, and document search.

For simple factual questions, answer directly. Only call tools when the task requires running code, searching, or reading/writing files.

Available tools:
- run_local_python_script(script_code: str): Runs a Python script in a sandboxed subprocess.
- read_file(file_path: str): Reads a file inside the workspace or an attached file.
- write_file(file_path: str, content: str): Writes a file inside the workspace.
- list_directory(directory_path: str): Lists files in a workspace directory.
- web_search(query: str, max_results: int): DuckDuckGo web search.
- semantic_search(query: str, top_k: int): Hybrid vector + keyword search over attached files.

Rules:
- Scripts must be complete with all imports and use absolute paths.
- When documents or code files are attached, prefer semantic_search over reading entire large files.
- State what was produced and where it was saved when done.
"""


def _resolve_config() -> tuple[str, str, str]:
    try:
        from server.dependencies import get_active_config
        cfg = get_active_config()
    except Exception:
        cfg = {}

    def _get(key: str, default: str = "") -> str:
        return (cfg.get(key) or os.environ.get(key, default)).strip()

    base_url = _get("API_BASE", "https://generativelanguage.googleapis.com/v1beta/openai/")
    api_key = _get("API_KEY", "")
    model = _get("MODEL", "gemma-4-26b-a4b-it")

    if not api_key:
        raise RuntimeError("API_KEY is missing. Open Settings in the UI to add your API key.")
    if not base_url.endswith("/"):
        base_url += "/"
    return base_url, api_key, model


_SYNC_CLIENT_CACHE: dict[tuple[str, str], OpenAI] = {}
_ASYNC_CLIENT_CACHE: dict[tuple[str, str], AsyncOpenAI] = {}


def clear_client_caches() -> None:
    _SYNC_CLIENT_CACHE.clear()
    _ASYNC_CLIENT_CACHE.clear()


def _extra_headers(base_url: str) -> dict[str, str]:
    if "openrouter.ai" in (urlparse(base_url).netloc or ""):
        return {"HTTP-Referer": "http://localhost:8765", "X-Title": "Forge Agent"}
    return {}


def get_openai_client() -> tuple[OpenAI, str]:
    base_url, api_key, model = _resolve_config()
    key = (base_url, api_key)
    if key not in _SYNC_CLIENT_CACHE:
        _SYNC_CLIENT_CACHE[key] = OpenAI(base_url=base_url, api_key=api_key, default_headers=_extra_headers(base_url))
    return _SYNC_CLIENT_CACHE[key], model


def get_async_openai_client() -> tuple[AsyncOpenAI, str]:
    base_url, api_key, model = _resolve_config()
    key = (base_url, api_key)
    if key not in _ASYNC_CLIENT_CACHE:
        _ASYNC_CLIENT_CACHE[key] = AsyncOpenAI(base_url=base_url, api_key=api_key, default_headers=_extra_headers(base_url))
    return _ASYNC_CLIENT_CACHE[key], model


def build_model_contents(messages: list[BaseMessage], attached_files: dict[str, str]) -> list[dict[str, Any]]:
    """
    Converts LangChain messages to OpenAI/Gemma role sequence.
    Enforces strict user/assistant alternation by mapping ToolMessages to user turns
    and merging consecutive same-role messages.
    """
    file_note = ""
    if attached_files:
        lines = ["[Attached files indexed in vector store (use semantic_search for targeted retrieval):]"]
        lines.extend(f"  {name} → {path}" for name, path in attached_files.items())
        file_note = "\n".join(lines) + "\n\n"

    sys_prompt = SYSTEM_PROMPT
    try:
        from server.dependencies import get_active_config
        work_dir = (get_active_config().get("AGENT_WORK_DIR") or os.environ.get("AGENT_WORK_DIR", "")).strip()
    except Exception:
        work_dir = os.environ.get("AGENT_WORK_DIR", "").strip()
    if work_dir:
        sys_prompt += f"\n\nDEFAULT OUTPUT DIRECTORY: {work_dir}\nSave all output files here unless told otherwise."

    raw: list[dict[str, Any]] = [{"role": "system", "content": sys_prompt}]
    first_user = True
    for msg in messages:
        if isinstance(msg, HumanMessage):
            text = (file_note + str(msg.content)) if first_user and file_note else str(msg.content)
            first_user = False
            raw.append({"role": "user", "content": text})
        elif isinstance(msg, AIMessage):
            raw.append({"role": "assistant", "content": str(msg.content or " ")})
        elif isinstance(msg, ToolMessage):
            name = getattr(msg, "name", "tool")
            raw.append({"role": "user", "content": f"[TOOL RESULT: {name}]\n{msg.content}"})

    # Merge consecutive same-role entries
    contents: list[dict[str, Any]] = []
    for entry in raw:
        if contents and contents[-1]["role"] == entry["role"]:
            sep = "\n\n" if entry["role"] == "user" else "\n"
            contents[-1]["content"] += sep + entry["content"]
        else:
            contents.append(dict(entry))

    # Guarantee sequence after system starts with a user turn
    non_sys = [m for m in contents if m["role"] != "system"]
    if non_sys and non_sys[0]["role"] == "assistant":
        sys_part = [m for m in contents if m["role"] == "system"]
        contents = sys_part + [{"role": "user", "content": "[start]"}] + non_sys
    return contents


def estimate_tokens(text: Any) -> int:
    # ponytail: ~4 chars/token heuristic replaces 119-line tokenizer module; swap in tiktoken if billing-exact counts needed
    if text is None:
        return 0
    s = str(text).strip()
    return max(1, len(s) // 4) if s else 0


def message_tokens(msg: BaseMessage) -> int:
    tokens = estimate_tokens(getattr(msg, "content", ""))
    for tc in getattr(msg, "tool_calls", None) or []:
        tokens += estimate_tokens(tc.get("name", "")) + estimate_tokens(str(tc.get("args", "")))
    return tokens


def count_tokens(messages: list[BaseMessage]) -> int:
    return estimate_tokens(SYSTEM_PROMPT) + sum(message_tokens(m) for m in messages)


def calculate_token_savings(raw_messages: list[BaseMessage], pruned_messages: list[BaseMessage]) -> tuple[int, int, int]:
    raw_tok = sum(message_tokens(m) for m in raw_messages)
    pruned_tok = sum(message_tokens(m) for m in pruned_messages)
    return raw_tok, pruned_tok, max(0, raw_tok - pruned_tok)


async def summarise_history(messages: list[BaseMessage], attached_files: dict[str, str]) -> list[BaseMessage]:
    """Compresses older turns into a brief summary while keeping the last 2 turns verbatim."""
    if len(messages) <= 4:
        return messages

    keep_tail = messages[-4:]
    lines = ["Summarise this conversation history concisely (tasks done, files touched, key outputs):\n"]
    for msg in messages[:-4]:
        if isinstance(msg, HumanMessage):
            lines.append(f"USER: {str(msg.content)[:500]}")
        elif isinstance(msg, AIMessage):
            lines.append(f"ASSISTANT: {str(msg.content)[:500]}")
        elif isinstance(msg, ToolMessage):
            lines.append(f"TOOL({getattr(msg, 'name', 'tool')}): {str(msg.content)[:300]}")

    client, model = get_async_openai_client()
    contents = build_model_contents([HumanMessage(content="\n".join(lines))], attached_files)
    try:
        res = await client.chat.completions.create(model=model, messages=contents)
        summary_text = _strip_thoughts(res.choices[0].message.content or "")
    except Exception as exc:
        summary_text = f"[Summary generation error: {exc}]"

    return [
        HumanMessage(content="[Previous session summary — treat as background context]"),
        AIMessage(content=summary_text),
    ] + list(keep_tail)


def convert_tools_to_openai_specs(tools: list) -> list[dict[str, Any]]:
    """Converts LangChain @tool functions into OpenAI function-calling schemas."""
    specs = []
    for t in tools:
        params: dict[str, Any] = {"type": "object", "properties": {}, "required": []}
        if hasattr(t, "args") and isinstance(t.args, dict):
            for arg_name, info in t.args.items():
                params["properties"][arg_name] = {
                    "type": info.get("type", "string"),
                    "description": info.get("description", ""),
                }
                if info.get("required", False):
                    params["required"].append(arg_name)
        elif hasattr(t, "get_input_schema"):
            try:
                params = t.get_input_schema().model_json_schema()
            except Exception:
                pass
        specs.append({
            "type": "function",
            "function": {"name": t.name, "description": (t.description or "").strip(), "parameters": params},
        })
    return specs
