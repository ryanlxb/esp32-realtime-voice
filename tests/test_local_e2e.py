"""E2E local cascade test — runs only where models + ollama + sherpa-onnx exist
(the Mac mini). Skipped elsewhere. Exercises: simulator -> Gateway -> local
ASR/LLM/TTS -> Opus downlink, with on-demand stack warm-up.
"""
import asyncio
import shutil
import wave
from pathlib import Path

import pytest
from aiohttp import web

from gateway.config import Config
from gateway.server import create_app
from simulator.device import SimDevice

FIX = Path(__file__).resolve().parent / "fixtures"


def _local_available() -> bool:
    try:
        import sherpa_onnx  # noqa: F401
    except Exception:
        return False
    cfg = Config(provider="local")
    return (cfg.local_asr_dir.exists() and cfg.local_tts_dir.exists()
            and (shutil.which("ollama") or Path("/usr/local/bin/ollama").exists()))


pytestmark = pytest.mark.skipif(not _local_available(),
                                reason="local models/ollama/sherpa-onnx not installed")


@pytest.fixture
async def local_gateway(tmp_path):
    cfg = Config(provider="local", log_dir=tmp_path / "logs", data_dir=tmp_path / "data",
                 downlink_frame_ms=20, auto_activate=True, local_idle_timeout=30)
    app = create_app(cfg)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    cfg.public_url = f"ws://127.0.0.1:{port}"
    yield cfg, port, app
    await runner.cleanup()


async def test_local_closed_loop(local_gateway, tmp_path):
    cfg, port, app = local_gateway
    out = tmp_path / "local_out.wav"
    dev = SimDevice(f"http://127.0.0.1:{port}", FIX / "question_16k.wav", out,
                    fast=False, mode="realtime", timeout=120)
    stats = await dev.run()
    assert stats["responses_done"] >= 1
    with wave.open(str(out), "rb") as w:
        assert w.getnframes() > 24000 * 0.5  # at least 0.5s of spoken reply
    assert stats["first_response_latency"] is not None
    print("LOCAL E2E stats:", stats)
    sess = None
    for _ in range(100):
        sess = app["stats_holder"].get("last")
        if sess:
            break
        await asyncio.sleep(0.05)
    assert sess and sess["decode_errors"] == 0
    # usage recorded at zero API cost
    assert app["meter"].records
    assert app["meter"].daily_total == 0.0
