"""Opus codec wrappers (libopus via opuslib) with macOS-friendly library discovery.

Uplink:   device Opus 16 kHz / 60 ms  -> Gateway decode -> PCM16k
Downlink: provider PCM 24 kHz         -> Gateway Opus encode (20/40/60 ms) -> device
The xiaozhi server hello may declare sample_rate=24000; the device resamples after
decode, so the Gateway does NOT resample the downlink (doc v1.2.1 §4.2).
"""
from __future__ import annotations

import ctypes.util
import glob
import os

_CANDIDATE_PATTERNS = (
    "/opt/homebrew/lib/libopus*.dylib",
    "/opt/homebrew/Cellar/opus/*/lib/libopus*.dylib",
    "/usr/local/lib/libopus*.dylib",
    "/opt/anaconda3/lib/libopus*.dylib",
    "/usr/lib/x86_64-linux-gnu/libopus.so*",
    "/usr/lib/aarch64-linux-gnu/libopus.so*",
    "/usr/lib/libopus.so*",
)


def _find_opus() -> str | None:
    for pat in _CANDIDATE_PATTERNS:
        for c in sorted(glob.glob(pat)):
            if os.path.exists(c):
                return c
    return ctypes.util.find_library("opus")


_LIBOPUS = _find_opus()
if not _LIBOPUS:
    raise RuntimeError(
        "libopus not found. Install it first: macOS `brew install opus`, "
        "Debian/Ubuntu `apt install libopus0`."
    )

_orig_find_library = ctypes.util.find_library


def _patched_find_library(name):
    if name == "opus":
        return _LIBOPUS
    return _orig_find_library(name)


ctypes.util.find_library = _patched_find_library

import opuslib  # noqa: E402

SAMPLE_RATE_UPLINK = 16000
SAMPLE_RATE_DOWNLINK = 24000


class OpusEncoder:
    def __init__(self, sample_rate: int, channels: int = 1,
                 application: str = "voip", bitrate: int = 24000):
        self.sample_rate = sample_rate
        self.channels = channels
        self._enc = opuslib.Encoder(sample_rate, channels, application)
        try:
            self._enc.bitrate = bitrate
        except Exception:
            # OPUS_SET_BITRATE goes through a varargs CTL; on some arm64
            # Python/libffi builds this fails with "invalid argument".
            # The library default bitrate is fine for speech — keep going.
            pass

    def encode(self, pcm: bytes, frame_ms: int) -> bytes:
        frame_size = self.sample_rate * frame_ms // 1000  # samples per channel
        expected = frame_size * self.channels * 2
        if len(pcm) != expected:
            raise ValueError(f"expected {expected} bytes for {frame_ms}ms, got {len(pcm)}")
        return self._enc.encode(pcm, frame_size)


class OpusDecoder:
    def __init__(self, sample_rate: int, channels: int = 1):
        self.sample_rate = sample_rate
        self.channels = channels
        self._dec = opuslib.Decoder(sample_rate, channels)
        self._capacity = sample_rate * 120 // 1000  # 120 ms max Opus packet

    def decode(self, packet: bytes) -> bytes:
        return self._dec.decode(packet, self._capacity)


def pcm_rms(pcm: bytes) -> float:
    import numpy as np
    if not pcm:
        return 0.0
    a = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    return float(np.sqrt(np.mean(a * a)))


class Reframer:
    """Accumulate PCM bytes and emit fixed-size chunks (e.g. 60ms Opus frames -> 20ms PCM)."""

    def __init__(self, chunk_bytes: int):
        self.chunk_bytes = chunk_bytes
        self._buf = bytearray()

    def push(self, pcm: bytes) -> list[bytes]:
        self._buf.extend(pcm)
        out = []
        while len(self._buf) >= self.chunk_bytes:
            out.append(bytes(self._buf[: self.chunk_bytes]))
            del self._buf[: self.chunk_bytes]
        return out

    def flush(self) -> bytes:
        out = bytes(self._buf)
        self._buf.clear()
        return out
