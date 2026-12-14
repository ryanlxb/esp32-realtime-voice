"""Qwen Omni Realtime adapter (protocol from official docs; live test pending keys).

WSS .../api-ws/v1/realtime?model=..., Authorization: Bearer DASHSCOPE_API_KEY.
Uplink PCM16k ~100ms chunks; downlink PCM24k via response.audio.delta.
response.done.usage has input/output_tokens_details{audio_tokens,text_tokens}.
Post-cancel semantics are NOT documented (status enum lacks 'cancelled') ->
raw events logged to logs/qwen_events.jsonl for C-1; CancelAck is emitted when
response.done arrives after a requested cancel (mapping to be confirmed by test).
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import time

import aiohttp

from ..events import (AudioDelta, CancelAck, ProviderError, ResponseFinished,
                      ResponseStarted, SpeechStarted, SpeechStopped, Transcript,
                      VendorSession)
from .base import RealtimeProvider

log = logging.getLogger(__name__)


class QwenProvider(RealtimeProvider):
    name = "qwen"
    uplink_frame_ms = 100
    uplink_frame_bytes = 3200
    strict_pacing = False
    CANCEL_TIMEOUT_S = 10.0

    def __init__(self, cfg, emit):
        super().__init__(cfg, emit)
        self._http: aiohttp.ClientSession | None = None
        self._ws = None
        self._reader = None
        self._current_response_id: str | None = None
        self._cancel_requested_id: str | None = None
        self._cancel_requested_at: float | None = None
        self._log_path = cfg.log_dir / "qwen_events.jsonl"

    def _log_raw(self, direction: str, ev: dict) -> None:
        try:
            with self._log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": time.time(), "dir": direction, "ev": ev},
                                   ensure_ascii=False) + "\n")
        except Exception:
            pass

    async def connect(self) -> None:
        self._http = aiohttp.ClientSession()
        url = self.cfg.qwen_ws_url
        url += ("&" if "?" in url else "?") + "model=" + self.cfg.qwen_model
        self._ws = await self._http.ws_connect(
            url, headers={"Authorization": f"Bearer {self.cfg.qwen_api_key}"},
            heartbeat=20.0, max_msg_size=8 * 1024 * 1024)
        turn_detection: dict = {"type": self.cfg.qwen_vad}
        if self.cfg.qwen_vad == "server_vad":
            turn_detection["silence_duration_ms"] = self.cfg.qwen_silence_ms
        await self._send({
            "type": "session.update",
            "session": {
                "modalities": ["text", "audio"],
                "instructions": self.cfg.instructions,
                "voice": self.cfg.qwen_voice,
                "input": {"format": {"type": "pcm", "sample_rate": 16000}},
                "output": {"format": {"type": "pcm", "sample_rate": 24000}},
                "turn_detection": turn_detection,
            },
        })
        self._reader = asyncio.create_task(self._read_loop())

    async def _read_loop(self) -> None:
        try:
            async for msg in self._ws:
                if msg.type == aiohttp.WSMsgType.TEXT:
                    ev = json.loads(msg.data)
                    self._log_raw("down", ev)
                    await self._on_event(ev)
                elif msg.type in (aiohttp.WSMsgType.ERROR, aiohttp.WSMsgType.CLOSED):
                    break
        except asyncio.CancelledError:
            raise
        except Exception as e:
            self._emit(ProviderError(f"qwen reader: {e}"))

    async def _on_event(self, ev: dict) -> None:
        t = ev.get("type", "")
        if t == "session.created":
            self._emit(VendorSession(ev.get("session", {}).get("id", "")))
        elif t == "response.created":
            rid = ev.get("response", {}).get("id", "")
            self._current_response_id = rid
            self._expire_stale_cancel()
            self._emit(ResponseStarted(rid))
        elif t == "response.audio.delta":
            b64 = ev.get("delta", "")
            if b64:
                self._emit(AudioDelta(base64.b64decode(b64)))
        elif t == "response.done":
            resp = ev.get("response", {})
            usage = self._map_usage(resp.get("usage", {}))
            rid = resp.get("id", "")
            self._expire_stale_cancel()
            if self._cancel_requested_id is not None and rid == self._cancel_requested_id:
                self._cancel_requested_id = None
                self._cancel_requested_at = None
                self._emit(CancelAck(usage, rid))  # C-1: confirm actual semantics live
            else:
                self._emit(ResponseFinished(usage, rid))
            if rid == self._current_response_id:
                self._current_response_id = None
        elif t == "input_audio_buffer.speech_started":
            self._emit(SpeechStarted())
        elif t == "input_audio_buffer.speech_stopped":
            self._emit(SpeechStopped())
        elif t == "response.audio_transcript.done":
            self._emit(Transcript(ev.get("transcript", ""), "assistant"))
        elif t == "conversation.item.input_audio_transcription.completed":
            self._emit(Transcript(ev.get("transcript", ""), "user"))
        elif t == "error":
            self._emit(ProviderError(json.dumps(ev, ensure_ascii=False)[:300]))

    @staticmethod
    def _map_usage(u: dict) -> dict:
        itd = u.get("input_tokens_details", {}) or {}
        otd = u.get("output_tokens_details", {}) or {}
        return {
            "input_audio_tokens": itd.get("audio_tokens", 0),
            "input_text_tokens": itd.get("text_tokens", 0),
            "output_audio_tokens": otd.get("audio_tokens", 0),
            "output_text_tokens": otd.get("text_tokens", 0),
            # image tokens: no documented sub-field; estimate upstream, reconcile (C-12)
            "vendor_total_tokens": u.get("total_tokens", 0),
        }

    def _expire_stale_cancel(self) -> None:
        if (self._cancel_requested_id is not None
                and self._cancel_requested_at is not None
                and time.monotonic() - self._cancel_requested_at > self.CANCEL_TIMEOUT_S):
            self._cancel_requested_id = None
            self._cancel_requested_at = None

    async def _send(self, obj: dict) -> None:
        self._log_raw("up", obj)
        await self._ws.send_json(obj)

    async def send_audio(self, pcm16k: bytes) -> None:
        await self._send({"type": "input_audio_buffer.append",
                          "audio": base64.b64encode(pcm16k).decode()})

    async def send_image(self, jpeg: bytes) -> None:
        # must follow at least one audio append; in VAD mode send before speech_stopped
        await self._send({"type": "input_image_buffer.append",
                          "image": base64.b64encode(jpeg).decode()})

    def _mark_cancel_requested(self) -> None:
        self._cancel_requested_id = self._current_response_id
        self._cancel_requested_at = time.monotonic()

    async def cancel_response(self) -> None:
        self._mark_cancel_requested()
        await self._send({"type": "response.cancel"})

    async def commit_and_respond(self) -> None:
        """Manual mode helper (tests / push-to-talk)."""
        await self._send({"type": "input_audio_buffer.commit"})
        await self._send({"type": "response.create"})

    async def close(self) -> None:
        try:
            if self._ws and not self._ws.closed:
                await self._ws.close()
        except Exception:
            pass
        if self._reader:
            self._reader.cancel()
            try:
                await self._reader
            except (asyncio.CancelledError, Exception):
                pass
        if self._http:
            await self._http.close()
