"""On-demand local inference stack (resource-saving design, doc: README 本地模式).

COLD  : nothing loaded — only the Gateway process (~150MB).
HOT   : sherpa-onnx ASR + TTS loaded in-process; `ollama serve` running;
        LLM weights loaded on first request and auto-unloaded via keep_alive.
Idle  : after LOCAL_IDLE_TIMEOUT seconds without activity -> unload ASR/TTS,
        unload LLM (keep_alive=0), stop the ollama server IF we started it.

Prewarm happens on device session start, so the first question rarely pays
the model-load cost. All blocking sherpa-onnx calls run in a thread executor.
"""
from __future__ import annotations

import asyncio
import gc
import json
import logging
import shutil
import subprocess
import time
from math import gcd

import numpy as np

from .config import Config

log = logging.getLogger(__name__)


def resample_to_24k(samples: np.ndarray, sr: int) -> bytes:
    """float32 [-1,1] samples -> 24kHz mono int16 PCM bytes.

    Prefer scipy polyphase (anti-aliased); fall back to numpy linear
    interpolation when scipy is unavailable/broken (PoC acceptable).
    Empty/invalid input returns b"" (TTS may yield nothing for pure punctuation).
    """
    if len(samples) == 0 or sr <= 0:
        return b""
    if sr != 24000:
        g = gcd(24000, int(sr))
        up, down = 24000 // g, int(sr) // g
        try:
            from scipy.signal import resample_poly
            samples = resample_poly(samples, up, down)
        except Exception:
            n_out = int(round(len(samples) * up / down))
            x_old = np.linspace(0.0, 1.0, len(samples), endpoint=False)
            x_new = np.linspace(0.0, 1.0, n_out, endpoint=False)
            samples = np.interp(x_new, x_old, samples).astype(np.float32)
    return (np.clip(samples, -1.0, 1.0) * 32767).astype(np.int16).tobytes()


class LocalStack:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.state = "COLD"  # COLD | WARMING | HOT
        self._asr = None
        self._tts = None
        self._ollama_proc: subprocess.Popen | None = None
        self._owns_ollama = False
        self._http = None
        self._idle_handle: asyncio.TimerHandle | None = None
        self._lock = asyncio.Lock()
        self.last_activity = time.monotonic()

    # ---------- lifecycle ----------

    async def ensure_hot(self) -> None:
        async with self._lock:
            if self.state == "HOT":
                self.touch()
                return
            self.state = "WARMING"
            log.info("local stack warming up (loading ASR/TTS, starting ollama)…")
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, self._load_models)
            await self._ensure_ollama()
            self.state = "HOT"
            self.touch()
            log.info("local stack HOT")

    def touch(self) -> None:
        self.last_activity = time.monotonic()
        if self._idle_handle:
            self._idle_handle.cancel()
            self._idle_handle = None
        if self.state == "HOT":
            loop = asyncio.get_running_loop()
            self._idle_handle = loop.call_later(
                self.cfg.local_idle_timeout,
                lambda: asyncio.create_task(self.shutdown_idle()))

    async def shutdown_idle(self) -> None:
        async with self._lock:
            if self.state != "HOT":
                return
            if time.monotonic() - self.last_activity < self.cfg.local_idle_timeout - 1:
                return
            log.info("local stack idle %ss -> COLD (unloading models)", self.cfg.local_idle_timeout)
            await self._unload_llm()
            self._asr = None
            self._tts = None
            gc.collect()
            if self._owns_ollama and self._ollama_proc:
                self._ollama_proc.terminate()
                try:
                    await asyncio.get_running_loop().run_in_executor(
                        None, self._ollama_proc.wait, 5)
                except subprocess.TimeoutExpired:
                    self._ollama_proc.kill()
                self._ollama_proc = None
            self.state = "COLD"

    async def close(self) -> None:
        if self._idle_handle:
            self._idle_handle.cancel()
        if self.state == "HOT":
            await self._unload_llm()
        self._asr = None
        self._tts = None
        if self._owns_ollama and self._ollama_proc:
            self._ollama_proc.terminate()
            self._ollama_proc = None
        if self._http:
            await self._http.close()
            self._http = None
        self.state = "COLD"

    # ---------- models ----------

    def _load_models(self) -> None:
        import sherpa_onnx
        cfg = self.cfg
        if self._asr is None:
            if not cfg.local_asr_dir.exists():
                raise RuntimeError(f"ASR model dir missing: {cfg.local_asr_dir} (run deploy/setup-mini.sh)")
            self._asr = sherpa_onnx.OfflineRecognizer.from_sense_voice(
                model=str(cfg.local_asr_dir / "model.int8.onnx"),
                tokens=str(cfg.local_asr_dir / "tokens.txt"),
                use_itn=True, num_threads=4, language="auto", provider="cpu")
        if self._tts is None:
            if not cfg.local_tts_dir.exists():
                raise RuntimeError(f"TTS model dir missing: {cfg.local_tts_dir} (run deploy/setup-mini.sh)")
            d = str(cfg.local_tts_dir)
            tts_model = f"{d}/model.onnx"
            if not (cfg.local_tts_dir / "model.onnx").exists():
                tts_model = f"{d}/model.int8.onnx"
            self._tts = sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(
                model=sherpa_onnx.OfflineTtsModelConfig(
                    vits=sherpa_onnx.OfflineTtsVitsModelConfig(
                        model=tts_model,
                        lexicon=f"{d}/lexicon.txt",
                        tokens=f"{d}/tokens.txt",
                        dict_dir=f"{d}/dict",
                    ),
                    num_threads=4, provider="cpu"),
                rule_fsts=f"{d}/phone.fst,{d}/date.fst,{d}/number.fst",
                max_num_sentences=1))

    def transcribe(self, pcm16k: bytes) -> str:
        """Blocking. SenseVoice-Small offline ASR for one utterance."""
        stream = self._asr.create_stream()
        samples = np.frombuffer(pcm16k, dtype=np.int16).astype(np.float32) / 32768.0
        stream.accept_waveform(16000, samples)
        self._asr.decode_stream(stream)
        return stream.result.text.strip()

    def synthesize(self, text: str) -> bytes:
        """Blocking. Returns 24kHz mono int16 PCM (b"" if nothing speakable)."""
        audio = self._tts.generate(text, sid=self.cfg.local_tts_speaker, speed=1.0)
        if audio.sample_rate <= 0 or len(audio.samples) == 0:
            return b""
        return resample_to_24k(np.asarray(audio.samples, dtype=np.float32), audio.sample_rate)

    # ---------- ollama ----------

    async def _ensure_ollama(self) -> None:
        import aiohttp
        if self._http is None:
            self._http = aiohttp.ClientSession()
        if await self._ollama_alive():
            self._owns_ollama = False
            return
        binary = shutil.which(self.cfg.local_ollama_bin) or "/usr/local/bin/ollama"
        self._ollama_proc = subprocess.Popen(
            [binary, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True)
        self._owns_ollama = True
        for _ in range(60):
            if await self._ollama_alive():
                return
            await asyncio.sleep(0.5)
        raise RuntimeError("ollama serve did not become ready in 30s")

    async def _ollama_alive(self) -> bool:
        import aiohttp
        try:
            async with self._http.get("http://127.0.0.1:11434/api/tags",
                                      timeout=aiohttp.ClientTimeout(total=2)) as r:
                return r.status == 200
        except Exception:
            return False

    async def _unload_llm(self) -> None:
        import aiohttp
        try:
            async with self._http.post(
                    "http://127.0.0.1:11434/api/generate",
                    json={"model": self.cfg.local_llm_model, "keep_alive": 0},
                    timeout=aiohttp.ClientTimeout(total=10)) as r:
                await r.read()
        except Exception as e:
            log.debug("llm unload skipped: %s", e)

    async def chat_stream(self, messages: list[dict]):
        """Async generator of text deltas. Thinking disabled for low latency."""
        import aiohttp
        self.touch()
        payload = {
            "model": self.cfg.local_llm_model,
            "messages": messages,
            "stream": True,
            "think": False,
            "keep_alive": f"{self.cfg.local_idle_timeout}s",
            "options": {"num_predict": 80, "temperature": 0.7},
        }
        async with self._http.post("http://127.0.0.1:11434/api/chat", json=payload,
                                   timeout=aiohttp.ClientTimeout(total=120)) as r:
            if r.status != 200:
                body = await r.text()
                raise RuntimeError(f"ollama chat {r.status}: {body[:200]}")
            async for line in r.content:
                line = line.strip()
                if not line:
                    continue
                d = json.loads(line)
                piece = d.get("message", {}).get("content", "")
                if piece:
                    yield piece
                if d.get("done"):
                    break
