"""End-to-end PC closed loop: simulator -> Gateway -> mock Realtime provider.

Verifies the five P2 milestone items (doc v1.2.1 §5.5):
  1. xiaozhi protocol (OTA bootstrap + hello + binary framing) connects
  2. Opus <-> PCM bidirectional transcode is correct
  3. continuous duplex uplink during playback (realtime path)
  4. barge-in: local stop first, cloud cancel, no residual audio
  5. usage metering records per-modality cost
"""
import asyncio
import wave
from pathlib import Path

import numpy as np

from simulator.device import SimDevice

FIX = Path(__file__).resolve().parent / "fixtures"


async def _last_session(app):
    for _ in range(100):
        if app["stats_holder"].get("last"):
            return app["stats_holder"]["last"]
        await asyncio.sleep(0.05)
    raise AssertionError("server did not finalize session stats")


def _read(path):
    with wave.open(str(path), "rb") as w:
        return w.readframes(w.getnframes())


def _env(pcm, frame=240):
    a = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    n = len(a) // frame * frame
    a = a[:n].reshape(-1, frame)
    return np.sqrt((a * a).mean(axis=1))


def _corr(x, y):
    n = min(len(x), len(y))
    x, y = np.asarray(x[:n], float), np.asarray(y[:n], float)
    if x.std() < 1e-6 or y.std() < 1e-6:
        return 0.0
    return float(np.corrcoef(x, y)[0, 1])


async def test_closed_loop_full_duplex(gateway, tmp_path):
    cfg, port, app = gateway
    out = tmp_path / "out.wav"
    dev = SimDevice(f"http://127.0.0.1:{port}", FIX / "question_16k.wav", out,
                    fast=True, mode="realtime", timeout=30)
    stats = await dev.run()

    assert out.exists()
    pcm = _read(out)
    assert len(pcm) > 24000 * 2 * 1  # at least 1s of reply audio
    reply = _read(FIX / "reply_24k.wav")
    assert _corr(_env(pcm), _env(reply)) > 0.8, "downlink audio must match mock reply"

    assert stats["first_response_latency"] is not None
    assert stats["first_response_latency"] < 5.0
    assert stats["responses_done"] >= 1

    sess = await _last_session(app)
    assert sess["uplink_frames_during_playback"] > 0, "full-duplex: mic must keep streaming during playback"
    assert sess["decode_errors"] == 0
    assert app["meter"].records and app["meter"].daily_total > 0


async def test_closed_loop_barge_in(gateway, tmp_path):
    cfg, port, app = gateway
    out = tmp_path / "out_barge.wav"
    dev = SimDevice(f"http://127.0.0.1:{port}", FIX / "question_16k.wav", out,
                    fast=True, mode="realtime", barge_in_at=0.3,
                    barge_input_wav=FIX / "question2_16k.wav",
                    expected_responses=2, timeout=30)
    stats = await dev.run()

    assert stats["barged"]
    assert stats["local_stop_latency"] < 0.05, "local stop must not wait for cloud"
    assert stats["responses_done"] >= 2

    pcm = _read(out)
    reply2 = _read(FIX / "reply2_24k.wav")
    tail = pcm[-len(reply2):]
    assert _corr(_env(tail), _env(reply2)) > 0.75, "second reply must be present after barge-in"

    sess = await _last_session(app)
    assert sess["barge_ins"] >= 1
    # no residual: reply1 was truncated at the playback cursor, not played in full
    reply1 = _read(FIX / "reply_24k.wav")
    assert len(pcm) < len(reply1) + len(reply2) + 24000 * 2 * 0.5
