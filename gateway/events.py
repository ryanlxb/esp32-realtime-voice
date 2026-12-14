"""Normalized provider events (doc v1.2.1 §4.4).

Adapters translate vendor-specific events into these; the device session and
usage meter never depend on vendor event names.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class VendorSession:
    vendor_session_id: str


@dataclass
class ResponseStarted:
    response_id: str = ""


@dataclass
class AudioDelta:
    pcm: bytes
    sample_rate: int = 24000


@dataclass
class Transcript:
    text: str
    role: str = "assistant"  # assistant | user


@dataclass
class ResponseFinished:
    usage: dict = field(default_factory=dict)
    response_id: str = ""


@dataclass
class CancelAck:
    usage: dict | None = None
    response_id: str = ""


@dataclass
class SpeechStarted:
    pass


@dataclass
class SpeechStopped:
    pass


@dataclass
class ProviderError:
    message: str
