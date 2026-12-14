"""Daily budget fuse: paid providers must be rejected before a model session."""
import aiohttp
from aiohttp import web

from gateway.config import Config
from gateway.events import ResponseStarted
from gateway.server import create_app
from gateway.session import DeviceSession
from gateway.usage import UsageMeter


async def test_paid_session_rejected_when_budget_exceeded(tmp_path):
    cfg = Config(provider="doubao", doubao_api_key="dummy",
                 auto_activate=True, daily_budget_cny=0.01,
                 log_dir=tmp_path / "logs", data_dir=tmp_path / "data")
    app = create_app(cfg)
    # Seed today's spend above the budget; the meter must not need a restart.
    app["meter"].record("doubao", "seed", {"voice_seconds": 60, "video_seconds": 0})
    assert app["meter"].budget_exceeded()

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    cfg.public_url = f"ws://127.0.0.1:{port}"
    try:
        async with aiohttp.ClientSession() as s:
            base = f"http://127.0.0.1:{port}"
            async with s.post(f"{base}/xiaozhi/ota/",
                              headers={"Client-Id": "budget-test"},
                              json={"version": 2}) as r:
                assert r.status == 200
                d = await r.json()
            token = d["websocket"]["token"]
            # The WS route is a GET; the budget gate must return 402 before upgrade.
            async with s.get(f"{base}/xiaozhi/v1/",
                             headers={"Authorization": f"Bearer {token}"}) as r:
                assert r.status == 402
                assert "budget" in (await r.text()).lower()
    finally:
        await runner.cleanup()


class _FakeWS:
    closed = False

    async def send_json(self, obj):
        pass


class _FakeProvider:
    name = "doubao"

    def __init__(self):
        self.cancelled = 0
        self.mute_calls = []

    async def cancel_response(self):
        self.cancelled += 1

    async def set_mute(self, muted):
        self.mute_calls.append(muted)


async def test_mid_session_response_blocked_when_budget_exceeded(tmp_path):
    cfg = Config(provider="doubao", doubao_api_key="dummy", daily_budget_cny=0.01,
                 log_dir=tmp_path / "logs", data_dir=tmp_path / "data")
    meter = UsageMeter(cfg.log_dir, cfg.daily_budget_cny)
    meter.record("doubao", "seed", {"voice_seconds": 60, "video_seconds": 0})

    sess = DeviceSession(_FakeWS(), cfg, "s1", meter, lambda c, e: None)
    fake = _FakeProvider()
    sess.provider = fake

    await sess._handle_event(ResponseStarted())

    assert fake.cancelled == 1
    assert sess._budget_blocked
    assert sess.model == "IDLE"
    assert not sess._speaking


async def test_mid_session_local_not_blocked_by_cloud_budget(tmp_path):
    cfg = Config(provider="local", daily_budget_cny=0.01,
                 log_dir=tmp_path / "logs", data_dir=tmp_path / "data")
    meter = UsageMeter(cfg.log_dir, cfg.daily_budget_cny)
    meter.record("qwen", "seed", {"input_audio_tokens": 1_000_000})
    assert meter.budget_exceeded()

    sess = DeviceSession(_FakeWS(), cfg, "s1", meter, lambda c, e: None)
    fake = _FakeProvider()
    fake.name = "local"
    sess.provider = fake

    await sess._handle_event(ResponseStarted())

    assert fake.cancelled == 0
    assert not sess._budget_blocked
    assert sess.model == "RESPONDING"
    assert sess._speaking


async def test_listen_stop_sends_mute(tmp_path):
    cfg = Config(provider="doubao", doubao_api_key="dummy",
                 log_dir=tmp_path / "logs", data_dir=tmp_path / "data")
    meter = UsageMeter(cfg.log_dir, cfg.daily_budget_cny)
    sess = DeviceSession(_FakeWS(), cfg, "s1", meter, lambda c, e: None)
    fake = _FakeProvider()
    sess.provider = fake

    await sess.on_text({"type": "listen", "state": "start"})
    await sess.on_text({"type": "listen", "state": "stop"})

    assert fake.mute_calls == [False, True]
