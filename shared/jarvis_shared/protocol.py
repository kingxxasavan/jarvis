"""Wire protocol between core and device agents (JSON text frames)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, TypeAdapter, ValidationError


class ProtocolError(ValueError):
    """Raised for undecodable frames. Never includes the raw input."""


class DeviceHello(BaseModel):
    type: Literal["device_hello"] = "device_hello"
    device_id: str
    role: Literal["pc", "lenovo"]
    key: str = Field(repr=False)  # the device key never shows in logs or reprs


class HelloAck(BaseModel):
    type: Literal["hello_ack"] = "hello_ack"
    ok: bool
    voice_active: bool


class Utterance(BaseModel):
    type: Literal["utterance"] = "utterance"
    device_id: str
    utterance_id: str
    text: str
    wake: bool
    ended_at: float


class ReplyChunk(BaseModel):
    type: Literal["reply_chunk"] = "reply_chunk"
    reply_id: str
    utterance_id: str
    text: str
    final: bool


class Interrupt(BaseModel):
    type: Literal["interrupt"] = "interrupt"
    device_id: str
    reply_id: str


class VoiceRole(BaseModel):
    type: Literal["voice_role"] = "voice_role"
    active: bool


class ToolRequest(BaseModel):
    type: Literal["tool_request"] = "tool_request"
    call_id: str
    name: str
    args: dict


class ToolResult(BaseModel):
    type: Literal["tool_result"] = "tool_result"
    call_id: str
    ok: bool
    result: Any = None
    error: str | None = None


class Notice(BaseModel):
    type: Literal["notice"] = "notice"
    text: str
    level: Literal["info", "warn", "error"]
    speak: bool


Message = Annotated[
    DeviceHello
    | HelloAck
    | Utterance
    | ReplyChunk
    | Interrupt
    | VoiceRole
    | ToolRequest
    | ToolResult
    | Notice,
    Field(discriminator="type"),
]

_ADAPTER: TypeAdapter[Message] = TypeAdapter(Message)


def parse(raw: str) -> Message:
    try:
        return _ADAPTER.validate_json(raw)
    except ValidationError as e:
        errors = e.errors(include_input=False, include_url=False, include_context=False)
        if any(err["type"] == "json_invalid" for err in errors):
            raise ProtocolError("bad JSON") from None
        if any(
            err["type"] in ("union_tag_invalid", "union_tag_not_found") for err in errors
        ):
            raise ProtocolError("unknown message type") from None
        fields = sorted({".".join(str(p) for p in err["loc"][1:]) or "<root>" for err in errors})
        raise ProtocolError("invalid fields: " + ", ".join(fields)) from None


def dump(msg: Message) -> str:
    return msg.model_dump_json()
