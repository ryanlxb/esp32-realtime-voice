import sys
from pathlib import Path

import pytest
from aiohttp import web

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gateway.config import Config  # noqa: E402
from gateway.server import create_app  # noqa: E402
from scripts import gen_fixtures  # noqa: E402

FIX = ROOT / "tests" / "fixtures"


@pytest.fixture(scope="session", autouse=True)
def fixtures():
    gen_fixtures.main()
    return FIX


@pytest.fixture
async def gateway(tmp_path):
    cfg = Config(provider="mock", log_dir=tmp_path / "logs", data_dir=tmp_path / "data",
                 mock_stream_delay=0.005, downlink_frame_ms=20, auto_activate=True)
    app = create_app(cfg)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    cfg.public_url = f"ws://127.0.0.1:{port}"
    yield cfg, port, app
    await runner.cleanup()
