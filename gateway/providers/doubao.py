"""Doubao Seed-Realtime adapter (protocol verified 2026-12-13, live test pending keys).

WSS openspeech.bytedance.com/api/v3/realtime, header X-Api-Key, model=1.3.0.0.
Uplink PCM16k in STRICT 20ms/640B real-time pacing (gateway enforces).
Downlink pcm_s16le@24k requested. response.done carries usage; response.canceled
is the cancel ack (no usage). All raw events are logged to logs/doubao_events.jsonl
for C-1/C-2 verification.
"""
from __future__ import annotations

import base64
import json
import logging
import time

import aiohttp

from ..events import (AudioDelta, CancelAck, ProviderError, ResponseFinished,
                      ResponseStarted, Transcript, VendorSession)
from .base import RealtimeProvider

log = logging.getLogger(__name__)


class DoubaoProvider(RealtimeProvider):
    name = "doubao"
    uplink_frame_ms = 20
    uplink_frame_bytes = 640
    strict_pacing = True

    def __init__(self, cfg, emit):
        super().__init__(cfg, emit)
        self._http: aiohttp.ClientSession | None = None
        self._ws = None
        self._reader = None
        self._log_path = cfg.log_dir / "doubao_events.jsonl"
        self._image_seq = 0

    def _log_raw(self, direction: str, ev: dict) -> None:
        try:
            with self._log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": time.time(), "dir": direction, "ev": ev},
                                   ensure_ascii=False) + "\n")
        except Exception:
            pass

    async def connect(self) -> None:
        self._http = aiohttp.ClientSession()
        self._ws = await self._http.ws_connect(
            self.cfg.doubao_ws_url,
            headers={"X-Api-Key": self.cfg.doubao_api_key},
            heartbeat=20.0, max_msg_size=8 * 1024 * 1024)
        await self._send({
            "type": "session.create",
            "session": {
                "model": self.cfg.doubao_model,
                "instructions": self.cfg.instructions,
                "audio": {
                    "input": {"format": {"type": "pcm", "rate": 16000}},
                    "output": {"format": {"type": "pcm_s16le", "rate": 24000},
                               "voice": self.cfg.doubao_voice},
                },
            },
        })
        self._reader = __import__("asyncio").create_task(self._read_loop())

    async def _read_loop(self) -> None:
        import asyncio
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
            self._emit(ProviderError(f"doubao reader: {e}"))

    async def _on_event(self, ev: dict) -> None:
        t = ev.get("type", "")
        if t == "session.created":
            self._emit(VendorSession(ev.get("session", {}).get("id", "")))
        elif t == "response.created":
            self._emit(ResponseStarted(ev.get("response", {}).get("id", "")))
        elif t in ("response.audio.delta", "response.audio_delta"):
            b64 = ev.get("delta") or ev.get("audio") or ""
            if b64:
                self._emit(AudioDelta(base64.b64decode(b64)))
        elif t == "response.done":
            usage = ev.get("usage") or ev.get("response", {}).get("usage") or {}
            self._emit(ResponseFinished(usage, ev.get("response", {}).get("id", "")))
        elif t == "response.canceled":
            self._emit(CancelAck(ev.get("usage"), ev.get("response", {}).get("id", "")))
        elif t in ("response.audio_transcript.done", "response.text.done"):
            self._emit(Transcript(ev.get("text", ""), "assistant"))
        elif t == "conversation.item.input_audio_transcription.completed":
            self._emit(Transcript(ev.get("transcript", ""), "user"))
        elif t == "error":
            self._emit(ProviderError(json.dumps(ev, ensure_ascii=False)[:300]))

    async def _send(self, obj: dict) -> None:
        self._log_raw("up", obj)
        await self._ws.send_json(obj)

    async def send_audio(self, pcm16k: bytes) -> None:
        await self._send({"type": "input_audio_buffer.append",
                          "audio": base64.b64encode(pcm16k).decode()})

    async def send_image(self, jpeg: bytes) -> None:
        self._image_seq += 1
        await self._send({"type": "input_image_buffer.append",
                          "image": base64.b64encode(jpeg).decode(),
                          "frame_id": f"frame_{self._image_seq}"})

    async def cancel_response(self) -> None:
        await self._send({"type": "response.cancel"})

    async def set_mute(self, muted: bool) -> None:
        await self._send({"type": "input_audio_mute.commit" if muted
                          else "input_audio_unmute.commit"})

    async def close(self) -> None:
        import asyncio
        try:
            if self._ws and not self._ws.closed:
                await self._send({"type": "session.close"})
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
