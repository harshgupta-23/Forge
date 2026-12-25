"""pruner.py — Non-destructive JIT context pruner (error tombstoning, bulky truncation, low-relevance condensation)."""

import re
from langchain_core.messages import BaseMessage, HumanMessage, AIMessage, ToolMessage
from engine.utils import estimate_tokens

_STOPWORDS = {
    "the", "and", "for", "with", "this", "that", "from", "have",
    "what", "when", "where", "which", "will", "would", "could",
    "should", "been", "there", "their", "about", "into", "more",
}
_ERROR_INDICATORS = (
    "traceback (most recent call last)", "filenotfounderror", "modulenotfounderror",
    "syntaxerror", "permissionerror", "connection refused", "error: ",
    "exception:", "[tool error]", "command failed with exit code", "fatal error", "timed out after",
)


class DynamicContextPruner:
    """Compacts older turns prior to LLM calls while preserving the root prompt and recent turns verbatim."""

    def __init__(self, max_tool_output_tokens: int = 350, relevance_threshold: float = 0.12, preserve_recent_turns: int = 2):
        self.max_tool_output_tokens = max_tool_output_tokens
        self.relevance_threshold = relevance_threshold
        self.preserve_recent_turns = preserve_recent_turns

    def _keywords(self, text: str) -> set[str]:
        return {w for w in re.findall(r"\b[a-zA-Z0-9_\-\.]{3,}\b", text.lower()) if w not in _STOPWORDS}

    def _is_error_output(self, content: str) -> bool:
        low = content.lower()
        return any(ind in low for ind in _ERROR_INDICATORS)

    def _error_summary(self, content: str) -> str:
        lines = [ln.strip() for ln in content.strip().splitlines() if ln.strip()]
        meaningful = [ln for ln in lines if not ln.lower().startswith("traceback (most recent call last)")]
        if not meaningful:
            return "Execution error"
        last = meaningful[-1]
        if any(k in last for k in (":", "Error", "Exception", "failed", "exit")):
            return last[:100]
        return meaningful[0][:100]

    def prune_context(self, messages: list[BaseMessage]) -> list[BaseMessage]:
        if len(messages) <= 4:
            return list(messages)

        human_indices = [i for i, m in enumerate(messages) if isinstance(m, HumanMessage)]
        if not human_indices:
            return list(messages)

        root_idx = human_indices[0]
        recent_idx = human_indices[-min(self.preserve_recent_turns, len(human_indices))]
        query_kw = self._keywords(str(messages[human_indices[-1]].content or ""))

        pruned: list[BaseMessage] = []
        for idx, msg in enumerate(messages):
            # Invariants: keep root prompt and recent turns untouched
            if idx <= root_idx or idx >= recent_idx:
                pruned.append(msg)
                continue

            if isinstance(msg, ToolMessage):
                content = str(msg.content or "")
                t_name = getattr(msg, "name", "tool")
                t_id = getattr(msg, "tool_call_id", "")

                # 1. Tombstone resolved/historical tool errors
                if self._is_error_output(content):
                    summary = self._error_summary(content)
                    pruned.append(ToolMessage(
                        content=f"[Earlier tool error pruned: {summary}]",
                        name=t_name,
                        tool_call_id=t_id,
                    ))
                    continue

                # 2. Truncate bulky historical tool outputs
                toks = estimate_tokens(content)
                if toks > self.max_tool_output_tokens:
                    lines = content.splitlines()
                    if len(lines) > 10:
                        body = "\n".join(lines[:6]) + f"\n\n[... {len(lines) - 9} lines pruned ...]\n\n" + "\n".join(lines[-3:])
                    else:
                        body = content[:600] + f"\n[... ~{toks - 150} tokens truncated ...]"
                    pruned.append(ToolMessage(content=body, name=t_name, tool_call_id=t_id))
                    continue

            elif isinstance(msg, AIMessage):
                content = str(msg.content or "")
                if len(content) > 300 and query_kw:
                    msg_kw = self._keywords(content)
                    rel = len(query_kw & msg_kw) / max(1, len(query_kw))
                    if rel < self.relevance_threshold:
                        sentences = re.split(r"(?<=[.?!])\s+", content)
                        condensed = " ".join(sentences[:2]) if sentences else content[:150]
                        pruned.append(AIMessage(
                            content=f"{condensed} [Intermediate response condensed]",
                            tool_calls=getattr(msg, "tool_calls", None) or [],
                        ))
                        continue

            pruned.append(msg)
        return pruned


default_pruner = DynamicContextPruner()
