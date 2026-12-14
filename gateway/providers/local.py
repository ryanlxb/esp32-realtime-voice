"""Local cascade provider: ASR(SenseVoice) -> LLM(Ollama qwen3) -> TTS(melo-vits).

Runs entirely on the Mac mini; zero API cost. On-demand model lifecycle is
handled by LocalStack (idle -> COLD). Sentence-level pipelining keeps first
audio latency low; barge-in cancels the pipeline mid-generation.

NOTE: this is the practical "local realtime" path (cascade). True end-to-end
local Omni (Qwen2.5-Omni-3B / MiniCPM-o) remains an experiment item — see
docs/reference-simultaneous-translation.md §3 and dev-tasks P5.
"""
from __future__ import annotations

import asyncio
import logging
import uuid

from ..events import (AudioDelta, CancelAck, ResponseFinished, ResponseStarted,
                      SpeechStarted, SpeechStopped, Transcript, VendorSession)
from ..local_stack import LocalStack
from ..opus_codec import pcm_rms
from .base import RealtimeProvider

log = logging.getLogger(__name__)

_STRONG_PUNCT = "。！？!?；;\n"
_WEAK_PUNCT = "，,、："
_CHILD_SUFFIX = (
    " 你面对的是小朋友：回答简短（1-3句）、口语化、温暖、有好奇心；"
    "拒绝任何不适合儿童的内容并温和地转移话题；不谈论恐怖、暴力、成人话题；"
    "不要使用 markdown 或列表格式，直接说自然的话。"
)


def split_first(buf: str, min_weak: int = 12) -> tuple[str | None, str]:
    """Cut the first speakable sentence/clause from a streaming buffer."""
    for i, ch in enumerate(buf):
        if ch in _STRONG_PUNCT:
            return buf[: i + 1], buf[i + 1 :]
        if ch in _WEAK_PUNCT and i + 1 >= min_weak:
            return buf[: i + 1], buf[i + 1 :]
    return None, buf


class LocalProvider(RealtimeProvider):
    name = "local"
    uplink_frame_ms = 100
    uplink_frame_bytes = 3200
    strict_pacing = False

    def __init__(self, cfg, emit, stack: LocalStack | None = None):
        super().__init__(cfg, emit)
        self.stack = stack or LocalStack(cfg)
        self._in_speech = False
        self._silence_samples = 0
        self._utt = bytearray()
        self._pipeline: asyncio.Task | None = None
        self._history: list[dict] = []
        self._cancelled = False

    async def connect(self) -> None:
        self._emit(VendorSession(f"local-{uuid.uuid4().hex[:8]}"))
        system = self.cfg.instructions + (_CHILD_SUFFIX if self.cfg.local_child_mode else "")
        self._history = [{"role": "system", "content": system}]
        await self.stack.ensure_hot()  # prewarm on session start

    async def send_audio(self, pcm16k: bytes) -> None:
        self.stack.touch()
        n = len(pcm16k) // 2
        if n == 0:
            return
        if pcm_rms(pcm16k) > self.cfg.local_vad_energy:
            if not self._in_speech:
                self._in_speech = True
                self._utt = bytearray()
                self._silence_samples = 0
                self._emit(SpeechStarted())
                if self._pipeline and not self._pipeline.done():
                    await self.cancel_response()  # barge-in during playback
            self._utt.extend(pcm16k)
            self._silence_samples = 0
        elif self._in_speech:
            self._utt.extend(pcm16k)
            self._silence_samples += n
            if self._silence_samples >= 16000 * self.cfg.local_vad_silence_ms / 1000:
                self._in_speech = False
                self._silence_samples = 0
                self._emit(SpeechStopped())
                utt = bytes(self._utt)
                self._utt = bytearray()
                self._cancelled = False
                self._pipeline = asyncio.create_task(self._respond(utt))

    async def _respond(self, utt: bytes) -> None:
        rid = uuid.uuid4().hex[:8]
        loop = asyncio.get_running_loop()
        full = ""
        try:
            text = await loop.run_in_executor(None, self.stack.transcribe, utt)
            if not text:
                return
            self._emit(Transcript(text, "user"))
            self._history.append({"role": "user", "content": text})
            self._emit(ResponseStarted(rid))
            self._history.append({"role": "assistant", "content": ""})
            buf = ""
            async for delta in self.stack.chat_stream(self._history):
                if self._cancelled:
                    break
                buf += delta
                full += delta
                while True:
                    sent, buf = split_first(buf)
                    if sent is None:
                        break
                    if not any(ch.isalnum() for ch in sent):
                        continue  # pure punctuation — nothing to speak
                    pcm = await loop.run_in_executor(None, self.stack.synthesize, sent)
                    if pcm:
                        self._emit(AudioDelta(pcm))
            if buf.strip() and not self._cancelled:
                pcm = await loop.run_in_executor(None, self.stack.synthesize, buf)
                if pcm:
                    self._emit(AudioDelta(pcm))
            self._history[-1]["content"] = full or "(被打断)"
            self._trim_history()
            usage = {"input_audio_tokens": 0, "input_text_tokens": 0,
                     "output_audio_tokens": 0, "output_text_tokens": 0,
                     "local": True, "asr_seconds": round(len(utt) / 2 / 16000, 2)}
            if self._cancelled:
                self._emit(CancelAck(usage, rid))
            else:
                self._emit(ResponseFinished(usage, rid))
        except asyncio.CancelledError:
            if self._history and self._history[-1]["role"] == "assistant":
                self._history[-1]["content"] = full or "(被打断)"
            self._emit(CancelAck({}, rid))
        except Exception as e:
            log.exception("local pipeline error")
            from ..events import ProviderError
            self._emit(ProviderError(f"local: {e}"))

    def _trim_history(self) -> None:
        if len(self._history) > 17:  # system + 16 messages
            self._history = self._history[:1] + self._history[-16:]

    async def cancel_response(self) -> None:
        self._cancelled = True
        t = self._pipeline
        if t and not t.done():
            t.cancel()
            try:
                await t
            except (asyncio.CancelledError, Exception):
                pass
        else:
            self._emit(CancelAck({}, ""))

    async def close(self) -> None:
        await self.cancel_response()
        # stack shutdown is idle-timer driven (shared across sessions)
