"""Offline mock Realtime provider for the PC closed loop (no API keys needed).

Energy-based VAD on uplink PCM16k: after >= vad_silence_ms of silence following
speech, streams a canned 24kHz reply as AudioDelta events and reports usage
computed with the Qwen token rates (7/s input, 12.5/s output) so the metering
path is exercised end to end. Supports cancel (barge-in) with partial usage.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
import wave

import numpy as np

from ..events import (AudioDelta, CancelAck, ResponseFinished, ResponseStarted,
                      SpeechStarted, SpeechStopped, VendorSession)
from ..opus_codec import pcm_rms
from .base import RealtimeProvider

log = logging.getLogger(__name__)


def _load_wav_pcm(path) -> bytes | None:
    try:
        with wave.open(str(path), "rb") as w:
            assert w.getnchannels() == 1 and w.getsampwidth() == 2 and w.getframerate() == 24000, \
                f"{path} must be 24kHz mono 16-bit"
            return w.readframes(w.getnframes())
    except Exception as e:
        log.warning("mock reply fixture %s unavailable (%s); using synthesized tone", path, e)
        return None


def _tone_reply(seconds: float = 3.0, freq: float = 440.0) -> bytes:
    t = np.arange(int(24000 * seconds)) / 24000.0
    env = np.minimum(1.0, t * 4) * np.minimum(1.0, (seconds - t) * 4)
    a = (0.3 * env * np.sin(2 * np.pi * freq * t) * 32767).astype(np.int16)
    return a.tobytes()


class MockProvider(RealtimeProvider):
    name = "mock"
    uplink_frame_ms = 100
    uplink_frame_bytes = 3200
    strict_pacing = False

    def __init__(self, cfg, emit):
        super().__init__(cfg, emit)
        self._replies = [
            _load_wav_pcm(cfg.mock_reply_wav) or _tone_reply(3.0, 440.0),
            _load_wav_pcm(cfg.mock_reply2_wav) or _tone_reply(3.0, 660.0),
        ]
        self._reply_idx = 0
        self._in_speech = False
        self._silence_samples = 0
        self._input_audio_seconds = 0.0
        self._respond_task: asyncio.Task | None = None
        self._cancelled = False
        self._current_rid = ""

    async def connect(self) -> None:
        self._emit(VendorSession(f"mock-{uuid.uuid4().hex[:8]}"))

    async def send_audio(self, pcm16k: bytes) -> None:
        n = len(pcm16k) // 2
        if n == 0:
            return
        self._input_audio_seconds += n / 16000.0
        if pcm_rms(pcm16k) > self.cfg.mock_vad_energy:
            if not self._in_speech:
                self._in_speech = True
                self._emit(SpeechStarted())
            self._silence_samples = 0
        elif self._in_speech:
            self._silence_samples += n
            if self._silence_samples >= 16000 * self.cfg.mock_vad_silence_ms / 1000:
                self._in_speech = False
                self._silence_samples = 0
                self._emit(SpeechStopped())
                self._trigger_response()

    def _trigger_response(self) -> None:
        self._cancelled = False
        self._current_rid = f"mock-resp-{self._reply_idx}"
        self._respond_task = asyncio.create_task(self._respond(self._current_rid))

    async def _respond(self, rid: str) -> None:
        reply = self._replies[self._reply_idx % len(self._replies)]
        self._reply_idx += 1
        self._emit(ResponseStarted(rid))
        chunk = 24000 * 2 // 10  # 100ms of 24kHz PCM
        sent_bytes = 0
        try:
            for i in range(0, len(reply), chunk):
                if self._cancelled:
                    break
                piece = reply[i : i + chunk]
                sent_bytes += len(piece)
                self._emit(AudioDelta(piece))
                await asyncio.sleep(self.cfg.mock_stream_delay)
        except asyncio.CancelledError:
            self._cancelled = True
        out_seconds = sent_bytes / 2 / 24000.0
        usage = {
            "input_audio_tokens": int(self._input_audio_seconds * 7),
            "input_text_tokens": 400,
            "output_audio_tokens": int(out_seconds * 12.5),
            "output_text_tokens": int(out_seconds * 4),
        }
        self._input_audio_seconds = 0.0
        if self._cancelled:
            self._emit(CancelAck(usage, rid))
        else:
            self._emit(ResponseFinished(usage, rid))

    async def cancel_response(self) -> None:
        self._cancelled = True
        t = self._respond_task
        if t and not t.done():
            t.cancel()
        else:
            self._emit(CancelAck({}, self._current_rid))

    async def close(self) -> None:
        if self._respond_task and not self._respond_task.done():
            self._respond_task.cancel()
            try:
                await self._respond_task
            except (asyncio.CancelledError, Exception):
                pass
