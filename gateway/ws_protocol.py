"""xiaozhi WebSocket protocol helpers (docs/websocket.md, verified 2026-12-13).

Binary framing:
  v1: raw Opus payload
  v2: BinaryProtocol2 {uint16 version, uint16 type, uint32 reserved,
      uint32 timestamp_ms, uint32 payload_size, payload} (packed, network order)
  v3: BinaryProtocol3 {uint8 type, uint8 reserved, uint16 payload_size, payload}
type: 0 = OPUS, 1 = JSON.
"""
from __future__ import annotations

import struct

TYPE_OPUS = 0
TYPE_JSON = 1

_V2 = struct.Struct("!HHIII")  # version, type, reserved, timestamp_ms, payload_size
_V3 = struct.Struct("!BBH")    # type, reserved, payload_size


def pack_binary(version: int, payload: bytes, msg_type: int = TYPE_OPUS,
                timestamp_ms: int = 0) -> bytes:
    if version == 1:
        return payload
    if version == 2:
        return _V2.pack(2, msg_type, 0, timestamp_ms & 0xFFFFFFFF, len(payload)) + payload
    if version == 3:
        return _V3.pack(msg_type, 0, len(payload)) + payload
    raise ValueError(f"unsupported binary version {version}")


def unpack_binary(version: int, data: bytes) -> tuple[int, bytes, int]:
    """Return (msg_type, payload, timestamp_ms)."""
    if version == 1:
        return TYPE_OPUS, data, 0
    if version == 2:
        ver, mtype, _reserved, ts, size = _V2.unpack_from(data, 0)
        return mtype, data[_V2.size : _V2.size + size], ts
    if version == 3:
        mtype, _reserved, size = _V3.unpack_from(data, 0)
        return mtype, data[_V3.size : _V3.size + size], 0
    raise ValueError(f"unsupported binary version {version}")


def server_hello(session_id: str, sample_rate: int = 24000,
                 frame_duration: int = 60) -> dict:
    return {
        "type": "hello",
        "transport": "websocket",
        "session_id": session_id,
        "audio_params": {
            "format": "opus",
            "sample_rate": sample_rate,
            "channels": 1,
            "frame_duration": frame_duration,
        },
    }


def tts_msg(state: str, text: str | None = None, session_id: str | None = None) -> dict:
    m: dict = {"type": "tts", "state": state}
    if text is not None:
        m["text"] = text
    if session_id:
        m["session_id"] = session_id
    return m


def stt_msg(text: str, session_id: str | None = None) -> dict:
    m = {"type": "stt", "text": text}
    if session_id:
        m["session_id"] = session_id
    return m


def device_hello(frame_duration: int = 60, aec: bool = True, mcp: bool = False) -> dict:
    return {
        "type": "hello",
        "version": 1,
        "transport": "websocket",
        "features": {"mcp": mcp, "aec": aec},
        "audio_params": {
            "format": "opus",
            "sample_rate": 16000,
            "channels": 1,
            "frame_duration": frame_duration,
        },
    }
