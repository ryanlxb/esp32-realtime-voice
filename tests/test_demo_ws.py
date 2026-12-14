"""Web demo PCM-bridge E2E (runs where the local stack is installed)."""
import asyncio
import json
from pathlib import Path

import pytest
from aiohttp import web, WSMsgType
import aiohttp

from gateway.config import Config
from gateway.server import create_app
from test_local_e2e import _local_available

FIX = Path(__file__).resolve().parent / "fixtures"
pytestmark = pytest.mark.skipif(not _local_available(),
                                reason="local models/ollama/sherpa-onnx not installed")


@pytest.fixture
async def demo_gateway(tmp_path):
    cfg = Config(provider="local", log_dir=tmp_path / "logs", data_dir=tmp_path / "data",
                 auto_activate=True, local_idle_timeout=30)
    app = create_app(cfg)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    cfg.public_url = f"ws://127.0.0.1:{port}"
    yield cfg, port, app
    await runner.cleanup()


async def test_demo_page_and_ws(demo_gateway):
    cfg, port, app = demo_gateway
    import wave
    with wave.open(str(FIX / "question_16k.wav"), "rb") as w:
        pcm = w.readframes(w.getnframes())
    async with aiohttp.ClientSession() as s:
        async with s.get(f"http://127.0.0.1:{port}/demo") as r:
            assert r.status == 200
            assert "本地语音" in await r.text()
        async with s.ws_connect(f"http://127.0.0.1:{port}/demo/ws") as ws:
            # stream question + trailing silence in 100ms PCM chunks
            async def uplink():
                for i in range(0, len(pcm), 3200):
                    await ws.send_bytes(pcm[i : i + 3200])
                    await asyncio.sleep(0.01)
                for _ in range(10):
                    await ws.send_bytes(b"\x00" * 3200)
                    await asyncio.sleep(0.01)
            up = asyncio.create_task(uplink())
            audio = bytearray()
            result = {}

            async def collect():
                async for msg in ws:
                    if msg.type == WSMsgType.BINARY:
                        audio.extend(msg.data)
                    elif msg.type == WSMsgType.TEXT:
                        m = json.loads(msg.data)
                        if m.get("type") == "tts_stop":
                            result["latency"] = m.get("latency_ms")
                            return

            try:
                await asyncio.wait_for(collect(), timeout=120)
            except asyncio.TimeoutError:
                pass
            up.cancel()
            assert "latency" in result, "no tts_stop received"
            assert len(audio) > 24000 * 2 * 0.5, "expected >0.5s of reply audio"
            assert result["latency"] is not None and result["latency"] < 30000
            print("DEMO WS latency_ms:", result["latency"],
                  "audio_s:", round(len(audio) / 48000, 2))
