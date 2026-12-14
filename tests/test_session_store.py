import time

from gateway.config import Config
from gateway.events import Transcript
from gateway.session import DeviceSession
from gateway.session_store import SessionStore
from gateway.usage import UsageMeter


class _WS:
    closed = False

    async def send_json(self, obj):
        pass


class _Provider:
    name = "mock"
    uplink_frame_bytes = 960
    uplink_frame_ms = 20
    strict_pacing = False

    async def connect(self):
        pass

    async def send_audio(self, pcm):
        pass

    async def send_image(self, jpeg):
        pass

    async def cancel_response(self):
        pass

    async def set_mute(self, muted):
        pass

    async def close(self):
        pass


def test_session_store_roundtrip(tmp_path):
    store = SessionStore(tmp_path / "sessions.json")
    store.save("dev1", "g1", ["user: hi", "assistant: hello"])

    rec = store.load("dev1")
    assert rec["gateway_session_id"] == "g1"
    assert "user: hi" in rec["transcript"]
    assert "user: hi" in store.resume_suffix(rec)


def test_session_store_expiry(tmp_path):
    store = SessionStore(tmp_path / "sessions.json", max_age_s=1)
    store.save("dev1", "g1", ["x"])
    rec = store.load("dev1")
    rec["updated_at"] = time.time() - 2
    store._save()

    assert store.load("dev1") is None


async def test_device_session_saves_transcript(tmp_path):
    cfg = Config(provider="mock", log_dir=tmp_path / "logs",
                 data_dir=tmp_path / "data")
    meter = UsageMeter(cfg.log_dir, cfg.daily_budget_cny)
    store = SessionStore(tmp_path / "sessions.json")
    sess = DeviceSession(_WS(), cfg, "conn1", meter, lambda c, e: _Provider(),
                         device_key="dev1", session_store=store,
                         gateway_session_id="g1")
    sess.provider = _Provider()

    await sess._handle_event(Transcript("你好", "user"))
    await sess.close()

    rec = store.load("dev1")
    assert rec["gateway_session_id"] == "g1"
    assert any("user: 你好" in line for line in rec["transcript"])
