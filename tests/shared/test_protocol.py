import json

import pytest

from jarvis_shared.protocol import (
    DeviceHello,
    HelloAck,
    Interrupt,
    Notice,
    ProtocolError,
    ReplyChunk,
    ToolRequest,
    ToolResult,
    Utterance,
    VoiceRole,
    dump,
    parse,
)

SAMPLES = [
    DeviceHello(device_id="pc1", role="pc", key="k-123"),
    HelloAck(ok=True, voice_active=False),
    Utterance(device_id="pc1", utterance_id="u1", text="hello", wake=True, ended_at=12.5),
    ReplyChunk(reply_id="r1", utterance_id="u1", text="Right away.", final=True),
    Interrupt(device_id="pc1", reply_id="r1"),
    VoiceRole(active=True),
    ToolRequest(call_id="c1", name="open_app", args={"app": "notepad"}),
    ToolResult(call_id="c1", ok=False, result={"x": 1}, error="boom"),
    Notice(text="Ollama is down.", level="warn", speak=True),
]


@pytest.mark.parametrize("msg", SAMPLES, ids=lambda m: type(m).__name__)
def test_round_trip(msg):
    raw = dump(msg)
    assert "\n" not in raw and ", " not in raw
    assert parse(raw) == msg
    assert type(parse(raw)) is type(msg)


def test_type_values_snake_case():
    assert json.loads(dump(SAMPLES[0]))["type"] == "device_hello"
    assert json.loads(dump(SAMPLES[2]))["type"] == "utterance"


def test_unknown_type():
    with pytest.raises(ProtocolError):
        parse('{"type":"nope"}')


def test_not_json():
    with pytest.raises(ProtocolError):
        parse("not json")


def test_missing_field_does_not_leak_key():
    raw = json.dumps({"type": "device_hello", "key": "SECRET-KEY-VALUE", "role": "pc"})
    with pytest.raises(ProtocolError) as ei:
        parse(raw)
    text = str(ei.value)
    assert "SECRET-KEY-VALUE" not in text
    assert "device_id" in text


def test_invalid_role_does_not_leak_key():
    raw = json.dumps(
        {"type": "device_hello", "device_id": "d", "role": "toaster", "key": "SECRET-KEY-VALUE"}
    )
    with pytest.raises(ProtocolError) as ei:
        parse(raw)
    assert "SECRET-KEY-VALUE" not in str(ei.value)
    assert "toaster" not in str(ei.value)


def test_device_key_never_in_repr():
    hello = DeviceHello(device_id="pc", role="pc", key="super-secret-device-key")
    assert "super-secret-device-key" not in repr(hello)
    assert "super-secret-device-key" not in str(hello)
    assert parse(dump(hello)) == hello  # still sent on the wire
