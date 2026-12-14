"""Provider adapter interface. Adapters emit normalized events (gateway.events)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Callable

from ..config import Config


class RealtimeProvider(ABC):
    name = "base"
    uplink_frame_ms = 100        # PCM chunk size sent to the vendor
    uplink_frame_bytes = 3200    # 16kHz * 2 bytes * 100ms
    strict_pacing = False        # Doubao requires strict real-time 20ms pacing

    def __init__(self, cfg: Config, emit: Callable[[object], None]):
        self.cfg = cfg
        self._emit = emit

    @abstractmethod
    async def connect(self) -> None: ...

    @abstractmethod
    async def send_audio(self, pcm16k: bytes) -> None: ...

    async def send_image(self, jpeg: bytes) -> None:
        raise NotImplementedError(f"{self.name} does not support image input yet")

    @abstractmethod
    async def cancel_response(self) -> None: ...

    async def set_mute(self, muted: bool) -> None:
        """Mic mute keepalive (Doubao input_audio_mute.commit / unmute)."""

    @abstractmethod
    async def close(self) -> None: ...
