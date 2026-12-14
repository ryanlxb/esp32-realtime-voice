"""Device session orchestrator (doc v1.2.1 §4.2/§4.3/§4.4).

- Four-dimension state machine: Session / Capture / Playback / Model.
- Uplink: device Opus(16k) -> decode -> PCM16k -> reframe to provider chunk size
  -> paced sender (Doubao: strict 20ms real-time pacing, no burst catch-up).
- Downlink: provider PCM24k -> Opus encode (20/40/60ms) -> xiaozhi binary frames.
  tts start is sent BEFORE any audio (device drops binary frames in listening state).
- Barge-in: device abort -> local flush first, provider cancel is asynchronous.
- Usage: normalized usage events -> UsageMeter (per-modality cost / per-minute).
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid

from aiohttp import web

from .config import Config
from .events import (AudioDelta, CancelAck, ProviderError, ResponseFinished,
                     ResponseStarted, SpeechStarted, SpeechStopped, Transcript,
                     VendorSession)
from .opus_codec import OpusDecoder, OpusEncoder, Reframer
from .usage import DoubaoUsageTracker, UsageMeter, is_paid_provider
from .ws_protocol import pack_binary, stt_msg, tts_msg

log = logging.getLogger(__name__)

_CLOSE = object()


class DeviceSession:
    def __init__(self, ws: web.WebSocketResponse, cfg: Config, session_id: str,
                 meter: UsageMeter, provider_factory):
        self.ws = ws
        self.cfg = cfg
        self.device_session_id = session_id
        self.gateway_session_id = uuid.uuid4().hex
        self.vendor_session_id: str | None = None

        # four-dimension state (doc §4.3)
        self.session_state = "CONNECTING"   # IDLE/CONNECTING/ACTIVE/RECONNECTING
        self.capture = "STOPPED"            # STOPPED/CAPTURING/MUTED
        self.playback = "STOPPED"           # STOPPED/BUFFERING/PLAYING/FLUSHING
        self.model = "IDLE"                 # THINKING/RESPONDING/CANCELED

        self._up_decoder = OpusDecoder(16000)
        self._down_encoder = OpusEncoder(24000, application="audio", bitrate=32000)
        self._down_chunk_bytes = 24000 * 2 * cfg.downlink_frame_ms // 1000
        self._down_reframer = Reframer(self._down_chunk_bytes)
        self._up_reframer: Reframer | None = None

        self._up_queue: asyncio.Queue = asyncio.Queue()
        self._down_queue: asyncio.Queue = asyncio.Queue()
        self._ev_queue: asyncio.Queue = asyncio.Queue()
        self._ws_lock = asyncio.Lock()
        self._tasks: list[asyncio.Task] = []
        self._closed = False
        self._speaking = False

        self.provider = None
        self._provider_factory = provider_factory
        self._meter = meter

        self._doubao_usage = DoubaoUsageTracker(
            meter, self.gateway_session_id, cfg.doubao_video_max_gap_s)
        self._budget_blocked = False
        self._t_last_uplink: float | None = None
        self._t_resp_trigger_uplink: float | None = None
        self._t_first_downlink: float | None = None

        self.stats = {
            "device_session_id": self.device_session_id,
            "gateway_session_id": self.gateway_session_id,
            "uplink_frames": 0,
            "downlink_frames": 0,
            "uplink_frames_during_playback": 0,
            "decode_errors": 0,
            "responses": 0,
            "barge_ins": 0,
            "first_response_latency": None,
        }

    # ---------- lifecycle ----------

    async def start(self) -> None:
        self.provider = self._provider_factory(self.cfg, self._ev_queue.put_nowait)
        await self.provider.connect()
        if self.provider.name == "doubao":
            self._doubao_usage.start()
        self._up_reframer = Reframer(self.provider.uplink_frame_bytes)
        self._tasks = [
            asyncio.create_task(self._uplink_sender()),
            asyncio.create_task(self._downlink_sender()),
            asyncio.create_task(self._event_worker()),
        ]
        self.session_state = "ACTIVE"

    async def close(self) -> None:
        if self._closed:
            return
        if self.provider and self.provider.name == "doubao":
            self._doubao_usage.finish()
        self._closed = True
        self.session_state = "IDLE"
        self._up_queue.put_nowait(_CLOSE)
        self._down_queue.put_nowait(_CLOSE)
        self._ev_queue.put_nowait(_CLOSE)
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        if self.provider:
            try:
                await self.provider.close()
            except Exception as e:
                log.warning("provider close error: %s", e)

    # ---------- device -> gateway ----------

    async def on_binary(self, payload: bytes, timestamp_ms: int = 0) -> None:
        try:
            pcm = self._up_decoder.decode(payload)
        except Exception as e:
            self.stats["decode_errors"] += 1
            log.warning("uplink opus decode error: %s", e)
            return
        self.stats["uplink_frames"] += 1
        if self.playback == "PLAYING":
            self.stats["uplink_frames_during_playback"] += 1
        self._t_last_uplink = time.monotonic()
        for chunk in self._up_reframer.push(pcm):
            self._up_queue.put_nowait(chunk)

    async def on_text(self, msg: dict) -> None:
        t = msg.get("type")
        if t == "listen":
            state = msg.get("state")
            if state == "start":
                self.capture = "CAPTURING"
                log.info("listen start mode=%s", msg.get("mode"))
                if self.provider:
                    await self.provider.set_mute(False)
            elif state == "stop":
                self.capture = "STOPPED"
                if self.provider:
                    await self.provider.set_mute(True)
            elif state == "detect":
                log.info("wake word detected: %s", msg.get("text"))
        elif t == "abort":
            await self.barge_in(msg.get("reason", "device_abort"))
        elif t == "mcp":
            log.info("mcp message (stub): %s", str(msg)[:200])
        else:
            log.debug("unhandled device message: %s", t)

    async def send_image(self, jpeg: bytes) -> None:
        if self.provider:
            await self.provider.send_image(jpeg)
            if self.provider.name == "doubao":
                self._doubao_usage.on_image()

    # ---------- barge-in (local-first) ----------

    async def barge_in(self, reason: str) -> None:
        self.stats["barge_ins"] += 1
        self.playback = "FLUSHING"
        self._drain_down_queue()
        self._down_reframer.flush()
        await self._send_json(tts_msg("stop", session_id=self.device_session_id))
        self._speaking = False
        self.playback = "STOPPED"
        self.model = "CANCELED"
        log.info("barge-in (%s): flushed downlink, cancelling provider response", reason)
        if self.provider:
            await self.provider.cancel_response()
        self.model = "IDLE"

    def _drain_down_queue(self) -> None:
        while True:
            try:
                self._down_queue.get_nowait()
            except asyncio.QueueEmpty:
                break

    # ---------- provider events (ordered worker) ----------

    async def _event_worker(self) -> None:
        while True:
            ev = await self._ev_queue.get()
            if ev is _CLOSE:
                break
            try:
                await self._handle_event(ev)
            except Exception as e:
                log.exception("event handling error: %s", e)

    async def _handle_event(self, ev) -> None:
        if isinstance(ev, VendorSession):
            self.vendor_session_id = ev.vendor_session_id
        elif isinstance(ev, ResponseStarted):
            if (self.cfg.budget_enforce and self.provider
                    and is_paid_provider(self.provider.name)
                    and (self._budget_blocked or self._meter.budget_exceeded())):
                self._budget_blocked = True
                log.warning("daily budget exceeded — blocking provider response")
                if self.provider:
                    await self.provider.cancel_response()
                await self._send_json(tts_msg("stop", session_id=self.device_session_id))
                self._speaking = False
                self.playback = "STOPPED"
                self.model = "IDLE"
                return
            self.model = "RESPONDING"
            self.playback = "BUFFERING"
            self._t_resp_trigger_uplink = self._t_last_uplink
            self.stats["responses"] += 1
            await self._send_json(tts_msg("start", session_id=self.device_session_id))
            self._speaking = True
            self.playback = "PLAYING"
        elif isinstance(ev, AudioDelta):
            if self._closed or not self._speaking:
                return
            if self._t_first_downlink is None:
                self._t_first_downlink = time.monotonic()
                if self._t_resp_trigger_uplink:
                    self.stats["first_response_latency"] = round(
                        self._t_first_downlink - self._t_resp_trigger_uplink, 4)
            for chunk in self._down_reframer.push(ev.pcm):
                packet = self._down_encoder.encode(chunk, self.cfg.downlink_frame_ms)
                self._down_queue.put_nowait(("audio", packet))
        elif isinstance(ev, ResponseFinished):
            if self.provider and self.provider.name == "doubao":
                cost = self._doubao_usage.settle("response")
            else:
                usage = dict(ev.usage)
                cost = self._meter.record(self.provider.name if self.provider else "?",
                                          self.gateway_session_id, usage)
            log.info("response finished, cost≈%.4f CNY (daily %.4f)", cost, self._meter.daily_total)
            if (self.cfg.budget_enforce and self.provider
                    and is_paid_provider(self.provider.name)
                    and self._meter.budget_exceeded()):
                self._budget_blocked = True
            self._down_queue.put_nowait(("finish", None))
        elif isinstance(ev, CancelAck):
            self._drain_down_queue()
            self._down_reframer.flush()
            if self.provider and self.provider.name == "doubao":
                self._doubao_usage.settle("cancel")
            elif ev.usage:
                self._meter.record(self.provider.name if self.provider else "?",
                                   self.gateway_session_id, ev.usage, kind="cancel")
            await self._send_json(tts_msg("stop", session_id=self.device_session_id))
            self._speaking = False
            self.playback = "STOPPED"
            self.model = "IDLE"
        elif isinstance(ev, Transcript):
            await self._send_json(stt_msg(ev.text, session_id=self.device_session_id))
        elif isinstance(ev, (SpeechStarted, SpeechStopped)):
            log.debug("provider VAD: %s", type(ev).__name__)
        elif isinstance(ev, ProviderError):
            log.error("provider error: %s", ev.message)
            if self._speaking:
                await self._send_json(tts_msg("stop", session_id=self.device_session_id))
                self._speaking = False
                self.playback = "STOPPED"

    # ---------- senders ----------

    async def _uplink_sender(self) -> None:
        deadline: float | None = None
        frame_s = (self.provider.uplink_frame_ms / 1000.0) if self.provider else 0.1
        while True:
            chunk = await self._up_queue.get()
            if chunk is _CLOSE:
                break
            if self.provider and self.provider.strict_pacing:
                now = time.monotonic()
                if deadline is None or now - deadline > 0.2:
                    deadline = now  # never burst-catch-up (Doubao rejects off-pace audio)
                wait = deadline - now
                if wait > 0:
                    await asyncio.sleep(wait)
                deadline += frame_s
            try:
                await self.provider.send_audio(chunk)
            except Exception as e:
                log.error("provider send_audio failed: %s", e)

    async def _downlink_sender(self) -> None:
        while True:
            item = await self._down_queue.get()
            if item is _CLOSE:
                break
            kind, payload = item
            if kind == "audio":
                data = pack_binary(self.cfg.binary_version, payload,
                                   timestamp_ms=int(time.monotonic() * 1000))
                await self._send_bytes(data)
                self.stats["downlink_frames"] += 1
            elif kind == "finish":
                await self._send_json(tts_msg("stop", session_id=self.device_session_id))
                self._speaking = False
                self.playback = "STOPPED"
                self.model = "IDLE"

    async def _send_json(self, obj: dict) -> None:
        if self._closed or self.ws.closed:
            return
        async with self._ws_lock:
            await self.ws.send_json(obj)

    async def _send_bytes(self, data: bytes) -> None:
        if self._closed or self.ws.closed:
            return
        async with self._ws_lock:
            await self.ws.send_bytes(data)
