"""state.py — LangGraph AgentState definition."""

from typing import Annotated, Optional
from typing_extensions import TypedDict
from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    attached_files: dict[str, str]
    iteration: int
    warned_signatures: Optional[list[str]]
