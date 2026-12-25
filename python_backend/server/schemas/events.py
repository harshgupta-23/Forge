"""events.py — Pydantic discriminated union validating inbound WebSocket frames."""

from typing import Annotated, Any, Literal, Optional, Union
from pydantic import BaseModel, Field


class BaseInboundEvent(BaseModel):
    model_config = {"extra": "ignore"}


class GetConfigEvent(BaseInboundEvent):
    type: Literal["get_config"]


class SaveConfigEvent(BaseInboundEvent):
    type: Literal["save_config"]
    data: dict[str, Any] = Field(default_factory=dict)


class UserMessageEvent(BaseInboundEvent):
    type: Literal["user_message"]
    content: str


class StopGenerationEvent(BaseInboundEvent):
    type: Literal["stop_generation"]


class SetActiveEvent(BaseInboundEvent):
    type: Literal["set_active"]
    content: Optional[str] = None
    data: Optional[str] = None


class SetLabelData(BaseModel):
    node_id: str
    label: Optional[str] = None


class SetLabelEvent(BaseInboundEvent):
    type: Literal["set_label"]
    data: SetLabelData


class UndoEvent(BaseInboundEvent):
    type: Literal["undo"]
    data: Optional[Union[dict[str, Any], str]] = None
    node_id: Optional[str] = None
    content: Optional[str] = None


class SummariseEvent(BaseInboundEvent):
    type: Literal["summarise"]


class ClearEvent(BaseInboundEvent):
    type: Literal["clear"]


class ListSessionsEvent(BaseInboundEvent):
    type: Literal["list_sessions"]


class LoadSessionEvent(BaseInboundEvent):
    type: Literal["load_session"]
    data: Optional[dict[str, Any]] = None
    content: Optional[str] = None


class SaveSessionEvent(BaseInboundEvent):
    type: Literal["save_session"]
    content: str = ""
    filename: Optional[str] = None


class SessionIdData(BaseModel):
    model_config = {"extra": "ignore"}
    session_id: str
    label: str = ""


class RenameSessionEvent(BaseInboundEvent):
    type: Literal["rename_session"]
    data: SessionIdData


class DeleteSessionEvent(BaseInboundEvent):
    type: Literal["delete_session"]
    data: SessionIdData


class AttachFileEvent(BaseInboundEvent):
    type: Literal["attach_file"]
    name: str
    path: str


class ShutdownEvent(BaseInboundEvent):
    type: Literal["shutdown"]


InboundEvent = Annotated[
    Union[
        GetConfigEvent,
        SaveConfigEvent,
        UserMessageEvent,
        StopGenerationEvent,
        SetActiveEvent,
        SetLabelEvent,
        UndoEvent,
        SummariseEvent,
        ClearEvent,
        ListSessionsEvent,
        LoadSessionEvent,
        SaveSessionEvent,
        RenameSessionEvent,
        DeleteSessionEvent,
        AttachFileEvent,
        ShutdownEvent,
    ],
    Field(discriminator="type"),
]
