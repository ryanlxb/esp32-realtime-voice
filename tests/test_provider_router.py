import asyncio

from gateway.config import Config
from gateway.events import ProviderError
from gateway.providers.router import ProviderRouter


class _P:
    def __init__(self, name, fail=False, emit=None):
        self.name = name
        self.fail = fail
        self.emit = emit
        self.closed = False
        self.uplink_frame_bytes = 960
        self.uplink_frame_ms = 20
        self.strict_pacing = False

    async def connect(self):
        if self.fail:
            raise RuntimeError("connect failed")

    async def send_audio(self, pcm):
        pass

    async def send_image(self, jpeg):
        pass

    async def cancel_response(self):
        pass

    async def set_mute(self, muted):
        pass

    async def close(self):
        self.closed = True


def _cfg(tmp_path, fallback="qwen"):
    return Config(provider="doubao", provider_fallback=fallback,
                  doubao_api_key="dummy", qwen_api_key="dummy",
                  log_dir=tmp_path / "logs", data_dir=tmp_path / "data")


def _factory(made, fail_names):
    def f(cfg, emit):
        p = _P(cfg.provider, fail=cfg.provider in fail_names, emit=emit)
        made.append(p)
        return p
    return f


async def test_connect_falls_back(tmp_path):
    cfg = _cfg(tmp_path)
    made, switches = [], []
    r = ProviderRouter(cfg, lambda ev: None, _factory(made, {"doubao"}),
                       on_switch=lambda o, n: switches.append((o, n)))
    await r.connect()

    assert r.name == "qwen"
    assert [p.name for p in made] == ["doubao", "qwen"]
    assert switches == []  # connect-time fallback does not call on_switch


async def test_runtime_failover(tmp_path):
    cfg = _cfg(tmp_path)
    made, switches = [], []
    r = ProviderRouter(cfg, lambda ev: None, _factory(made, set()),
                       on_switch=lambda o, n: switches.append((o, n)))
    await r.connect()
    assert r.name == "doubao"

    r._emit(ProviderError("boom"))
    await asyncio.sleep(0.05)

    assert r.name == "qwen"
    assert switches == [("doubao", "qwen")]


async def test_no_fallback_keeps_primary(tmp_path):
    cfg = _cfg(tmp_path, fallback="")
    made = []
    r = ProviderRouter(cfg, lambda ev: None, _factory(made, set()))
    await r.connect()
    r._emit(ProviderError("boom"))
    await asyncio.sleep(0.02)

    assert r.name == "doubao"


async def test_router_close(tmp_path):
    cfg = _cfg(tmp_path)
    made = []
    r = ProviderRouter(cfg, lambda ev: None, _factory(made, set()))
    await r.connect()
    await r.close()

    assert r._active is None
    assert made[0].closed
