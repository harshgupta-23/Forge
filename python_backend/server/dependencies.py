"""dependencies.py — App paths, config persistence, per-request config ContextVar, and message serialization."""

import contextvars
import json
import os
import pathlib
import shutil
from typing import Any, Optional

from langchain_core.messages import HumanMessage, AIMessage, ToolMessage, BaseMessage

HOME = pathlib.Path.home()
BACKEND_DIR = pathlib.Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent


def _resolve_agent_home() -> pathlib.Path:
    target = HOME / ".forge"
    try:
        target.mkdir(parents=True, exist_ok=True)
        probe = target / ".write_test"
        probe.touch()
        probe.unlink(missing_ok=True)
        return target
    except OSError:
        fallback = pathlib.Path("/tmp/.forge")
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


AGENT_HOME = _resolve_agent_home()
CONFIG_PATH = AGENT_HOME / "config.json"
SESSION_DIR = AGENT_HOME / "agent_sessions"
SCRIPTS_DIR = AGENT_HOME / "agent_scripts"
AUDIT_LOG_DIR = AGENT_HOME / "agent_audit_logs"
UPLOAD_DIR = AGENT_HOME / "uploads"

for _d in (SESSION_DIR, SCRIPTS_DIR, AUDIT_LOG_DIR, UPLOAD_DIR):
    _d.mkdir(parents=True, exist_ok=True)

os.environ["AGENT_AUDIT_DIR"] = str(SCRIPTS_DIR)

_CONFIG_KEYS = ("API_KEY", "MODEL", "API_BASE", "AGENT_WORK_DIR", "THEME")


def load_config() -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        template = PROJECT_ROOT / "config.template.json"
        if template.exists():
            shutil.copy(template, CONFIG_PATH)
        else:
            save_config({
                "API_KEY": "",
                "MODEL": "gemma-4-26b-a4b-it",
                "API_BASE": "https://generativelanguage.googleapis.com/v1beta/openai/",
                "AGENT_WORK_DIR": str(AGENT_HOME / "agent_outputs"),
                "THEME": "dark",
            })
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_config(data: dict[str, Any]) -> None:
    CONFIG_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")


def apply_config_to_env(cfg: dict[str, Any]) -> None:
    for key in ("API_KEY", "MODEL", "API_BASE", "AGENT_WORK_DIR"):
        if key in cfg:
            os.environ[key] = str(cfg[key]).strip()
    try:
        from engine.utils import clear_client_caches
        clear_client_caches()
    except Exception:
        pass


apply_config_to_env(load_config())

_ACTIVE_CONFIG: contextvars.ContextVar[dict[str, str]] = contextvars.ContextVar("_ACTIVE_CONFIG")


def set_active_config(cfg: dict[str, Any]) -> None:
    _ACTIVE_CONFIG.set({k: str(v) for k, v in cfg.items()})


def get_active_config() -> dict[str, str]:
    try:
        return _ACTIVE_CONFIG.get()
    except LookupError:
        return {k: os.environ[k] for k in _CONFIG_KEYS if k in os.environ}


def serialize_message(msg: BaseMessage) -> Optional[dict[str, Any]]:
    from engine.utils import estimate_tokens

    if isinstance(msg, HumanMessage):
        content = str(msg.content)
        return {"type": "human", "content": content, "tokens": estimate_tokens(content)}
    if isinstance(msg, AIMessage):
        content = str(msg.content or "")
        toks = estimate_tokens(content)
        for tc in getattr(msg, "tool_calls", None) or []:
            toks += estimate_tokens(tc.get("name", "")) + estimate_tokens(str(tc.get("args", "")))
        return {"type": "ai", "content": content, "tokens": toks}
    if isinstance(msg, ToolMessage):
        content = str(msg.content or "")
        return {
            "type": "tool",
            "content": content,
            "name": getattr(msg, "name", "tool"),
            "tool_call_id": getattr(msg, "tool_call_id", "tool"),
            "tokens": estimate_tokens(content),
        }
    return None
