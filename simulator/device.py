"""PC simulator of a xiaozhi-esp32 device (doc v1.2.1 §5.5 / §7 P2 milestone).

Speaks the real device protocol: OTA bootstrap -> activation -> WS hello ->
listen start -> Opus binary uplink (16k/60ms) -> receives tts/binary downlink,
decodes Opus 24k and emulates playback with a jitter buffer + playback cursor.
Supports barge-in (local stop first, then abort) and continuous capture during
playback (realtime mode) so the full-duplex path can be verified without hardware.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
import wave
from pathlib import Path

import aiohttp

from gateway.opus_codec import OpusDecoder, OpusEncoder
from gateway.ws_protocol import TYPE_OPUS, device_hello, pack_binary, unpack_binary

log = logging.getLogger(__name__)

SILENCE_60MS = b"\x00" * (16000 * 2 * 60 // 1000)


def read_wav(path: Path, expect_rate: int) -> bytes:
    with wave.open(str(path), "rb") as w:
        assert w.getnchannels() == 1 and w.getsampwidth() == 2, f"{path} must be mono 16-bit"
        assert w.getframerate() == expect_rate, f"{path} must be {expect_rate}Hz"
        return w.readframes(w.getnframes())


def write_wav(path: Path, pcm: bytes, rate: int = 24000) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)


class SimDevice:
    def __init__(self, base_url: str, input_wav: Path, output_wav: Path, *,
                 mode: str = "realtime", barge_in_at: float | None = None,
                 barge_input_wav: Path | None = None, fast: bool = False,
                 expected_responses: int = 1, timeout: float = 30.0,
                 client_id: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.input_pcm = read_wav(Path(input_wav), 16000)
        self.barge_pcm = read_wav(Path(barge_input_wav), 16000) if barge_input_wav else None
        self.output_wav = Path(output_wav)
        self.mode = mode
        self.barge_in_at = barge_in_at
        self.fast = fast
        self.expected_responses = expected_responses
        if barge_in_at is not None and barge_input_wav is not None:
            self.expected_responses = max(self.expected_responses, 2)
        self.timeout = timeout
        self.client_id = client_id or uuid.uuid4().hex
        self.device_id = f"sim-{uuid.uuid4().hex[:12]}"

        self.binary_version = 1
        self._session_id = ""
        self._enc = OpusEncoder(16000, application="voip", bitrate=24000)
        self._dec = OpusDecoder(24000)
        self._seg_queue: asyncio.Queue = asyncio.Queue()
        self._finished = asyncio.Event()
        self._speaking = False
        self._playback_start: float | None = None
        self._barged = False
        self._barged_during_playback = False
        self._cancel_stop_counted = False
        self._segments: list[bytearray] = []
        self._played: list[int] = []
        self._complete: list[bool] = []
        self._responses_done = 0
        self._t_input_end: float | None = None
        self._t_first_audio: float | None = None
        self._uplink_frames = 0
        self._downlink_frames = 0
        self.stats: dict = {}

    # ---------- bootstrap ----------

    async def _ota(self, http: aiohttp.ClientSession) -> dict:
        body = {
            "version": 2,
            "application": {"version": "sim-0.1.0", "elf_sha256": "0" * 64},
            "board": {"type": "pc-simulator", "name": "PC Simulator"},
            "device_id": self.device_id,
            "mac_address": self.device_id,
            "uuid": self.client_id,
            "chip_model_name": "simulator",
            "flash_size": 16777216,
            "minimum_free_heap_size": 80000,
            "ota": {"label": "ota_0"},
            "partition_table": [],
        }
        async with http.post(f"{self.base_url}/xiaozhi/ota/",
                             headers={"Client-Id": self.client_id,
                                      "Device-Id": self.device_id},
                             json=body) as r:
            r.raise_for_status()
            return await r.json()

    async def _activate(self, http: aiohttp.ClientSession, challenge: str) -> None:
        async with http.post(f"{self.base_url}/xiaozhi/ota/activate",
                             headers={"Client-Id": self.client_id},
                             json={"challenge": challenge}) as r:
            if r.status != 200:
                raise RuntimeError(f"activation failed: {r.status}")

    # ---------- main ----------

    async def run(self) -> dict:
        async with aiohttp.ClientSession() as http:
            ota = await self._ota(http)
            if "activation" in ota:
                act = ota["activation"]
                log.info("activation code: %s (challenge binding)", act.get("code"))
                await self._activate(http, act["challenge"])
                ota = await self._ota(http)
            ws_cfg = ota["websocket"]
            self.binary_version = int(ws_cfg.get("version", 1))
            headers = {
                "Authorization": f"Bearer {ws_cfg['token']}",
                "Protocol-Version": "1",
                "Device-Id": self.device_id,
                "Client-Id": self.client_id,
            }
            async with http.ws_connect(ws_cfg["url"], headers=headers,
                                       heartbeat=20.0) as ws:
                await ws.send_json(device_hello(frame_duration=60, aec=True))
                msg = await asyncio.wait_for(ws.receive(), timeout=10.0)
                hello = json.loads(msg.data)
                assert hello.get("type") == "hello", f"expected server hello, got {hello}"
                self._session_id = hello.get("session_id", "")
                await ws.send_json({"type": "listen", "state": "start",
                                    "mode": self.mode, "session_id": self._session_id})
                self._seg_queue.put_nowait(self.input_pcm)
                tasks = [
                    asyncio.create_task(self._uplink(ws)),
                    asyncio.create_task(self._downlink(ws)),
                    asyncio.create_task(self._playback_ticker()),
                ]
                if self.barge_in_at is not None and self.barge_pcm:
                    tasks.append(asyncio.create_task(self._barge_watch(ws)))
                try:
                    await asyncio.wait_for(self._finished.wait(), timeout=self.timeout)
                except asyncio.TimeoutError:
                    log.warning("simulator timeout; responses_done=%s", self._responses_done)
                for t in tasks:
                    t.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)

        # finalize: completed (or barge-truncated) segments play in full;
        # an in-flight segment only plays up to the cursor
        out = bytearray()
        for seg, played, complete in zip(self._segments, self._played, self._complete):
            out.extend(seg if complete else seg[:played])
        write_wav(self.output_wav, bytes(out))
        self.stats = {
            "responses_done": self._responses_done,
            "uplink_frames": self._uplink_frames,
            "downlink_frames": self._downlink_frames,
            "first_response_latency": (round(self._t_first_audio - self._t_input_end, 4)
                                       if self._t_first_audio and self._t_input_end else None),
            "local_stop_latency": self.stats.get("local_stop_latency"),
            "output_seconds": round(len(out) / 2 / 24000, 3),
            "barged": self._barged,
        }
        return self.stats

    # ---------- uplink ----------

    async def _stream_pcm(self, ws, pcm: bytes) -> None:
        frame_bytes = 16000 * 2 * 60 // 1000
        delay = 0.002 if self.fast else 0.06
        for i in range(0, len(pcm), frame_bytes):
            chunk = pcm[i : i + frame_bytes]
            if len(chunk) < frame_bytes:
                chunk += b"\x00" * (frame_bytes - len(chunk))
            packet = self._enc.encode(chunk, 60)
            await ws.send_bytes(pack_binary(self.binary_version, packet))
            self._uplink_frames += 1
            await asyncio.sleep(delay)

    async def _uplink(self, ws) -> None:
        first = True
        while not self._finished.is_set():
            try:
                pcm = self._seg_queue.get_nowait()
            except asyncio.QueueEmpty:
                pcm = SILENCE_60MS  # realtime mode: mic stays open during playback
            await self._stream_pcm(ws, pcm)
            if pcm is not SILENCE_60MS:
                if first:
                    self._t_input_end = time.monotonic()
                    first = False
                await self._stream_pcm(ws, SILENCE_60MS * 14)  # ~0.84s trailing silence

    # ---------- downlink ----------

    async def _downlink(self, ws) -> None:
        async for msg in ws:
            if msg.type == aiohttp.WSMsgType.TEXT:
                m = json.loads(msg.data)
                t = m.get("type")
                if t == "tts":
                    state = m.get("state")
                    if state == "start":
                        self._speaking = True
                        self._playback_start = time.monotonic()
                        self._segments.append(bytearray())
                        self._played.append(0)
                        self._complete.append(False)
                    elif state == "stop":
                        was_speaking = self._speaking
                        self._speaking = False
                        if was_speaking and self._complete:
                            self._complete[-1] = True
                        count = was_speaking
                        if (not was_speaking and self._barged_during_playback
                                and not self._cancel_stop_counted):
                            self._cancel_stop_counted = True
                            count = True
                        if count:
                            self._responses_done += 1
                            if self._responses_done >= self.expected_responses:
                                # let playback drain the buffer (download may lead playback)
                                for _ in range(1500):
                                    if (self._segments and
                                            self._played[-1] >= len(self._segments[-1])):
                                        break
                                    await asyncio.sleep(0.01)
                                self._finished.set()
                    elif state == "sentence_start":
                        log.info("subtitle: %s", m.get("text", ""))
                elif t == "stt":
                    log.info("stt: %s", m.get("text", ""))
            elif msg.type == aiohttp.WSMsgType.BINARY:
                mtype, payload, _ts = unpack_binary(self.binary_version, msg.data)
                if mtype != TYPE_OPUS:
                    continue
                self._downlink_frames += 1
                if not self._speaking:
                    continue  # device drops audio frames while listening
                pcm = self._dec.decode(payload)
                if self._t_first_audio is None:
                    self._t_first_audio = time.monotonic()
                if self._segments:
                    self._segments[-1].extend(pcm)
            elif msg.type in (aiohttp.WSMsgType.ERROR, aiohttp.WSMsgType.CLOSED):
                break

    async def _playback_ticker(self) -> None:
        """Emulate real-time playback cursor (fast mode = 8x)."""
        speed = 8.0 if self.fast else 1.0
        tick = 0.02
        while not self._finished.is_set():
            if self._segments:
                idx = len(self._segments) - 1
                self._played[idx] = min(len(self._segments[idx]),
                                        self._played[idx] + int(24000 * 2 * tick * speed))
            await asyncio.sleep(tick)

    # ---------- barge-in ----------

    def _local_stop(self) -> None:
        """Local-first stop: truncate unplayed audio immediately (no cloud wait)."""
        if self._segments:
            idx = len(self._segments) - 1
            self._segments[idx] = self._segments[idx][: self._played[idx]]
            self._complete[idx] = True  # truncated segment is final
        self._speaking = False

    async def _barge_watch(self, ws) -> None:
        while not self._finished.is_set():
            if (self._playback_start and not self._barged
                    and time.monotonic() - self._playback_start >= self.barge_in_at):
                self._barged = True
                self._barged_during_playback = self._speaking
                t0 = time.monotonic()
                self._local_stop()
                self.stats["local_stop_latency"] = round(time.monotonic() - t0, 6)
                await ws.send_json({"type": "abort", "reason": "barge_in",
                                    "session_id": self._session_id})
                self.expected_responses = max(self.expected_responses, 2)
                self._seg_queue.put_nowait(self.barge_pcm)
                log.info("barge-in: local stop + abort sent")
            await asyncio.sleep(0.01)
