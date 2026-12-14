import asyncio

from gateway.config import Config
from gateway.events import AudioDelta, ResponseFinished, ResponseStarted
from gateway.session import DeviceSession
from gateway.usage import UsageMeter


class _WS:
    closed = False

    async def send_json(self, obj):
        pass

    async def send_bytes(self, data):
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


def _session(tmp_path, **kwargs):
    cfg = Config(provider="mock", log_dir=tmp_path / "logs",
                 data_dir=tmp_path / "data", downlink_frame_ms=20, **kwargs)
    meter = UsageMeter(cfg.log_dir, cfg.daily_budget_cny)
    sess = DeviceSession(_WS(), cfg, "s1", meter, lambda c, e: _Provider())
    sess.provider = _Provider()
    return sess


def _drain(q):
    items = []
    while True:
        try:
            items.append(q.get_nowait())
        except asyncio.QueueEmpty:
            return items


async def test_normal_finish_flushes_tail(tmp_path):
    sess = _session(tmp_path)
    await sess._handle_event(ResponseStarted())
    # 1000 bytes = one full 960-byte frame + a 40-byte tail.
    await sess._handle_event(AudioDelta(pcm=b"\x00" * 1000))
    await sess._handle_event(ResponseFinished())

    items = _drain(sess._down_queue)
    kinds = [it[0] for it in items]
    assert kinds.count("audio") == 2  # full frame + padded tail
    assert kinds[-1] == "finish"


async def test_down_queue_bounded_drops_oldest(tmp_path):
    sess = _session(tmp_path, audio_down_queue_max=2)
    assert sess._down_queue.maxsize == 2
    for _ in range(3):
        sess._put_down_audio(b"x")
    assert sess._down_queue.qsize() == 2


async def test_finish_control_survives_full_down_queue(tmp_path):
    sess = _session(tmp_path, audio_down_queue_max=2)
    sess._put_down_audio(b"a")
    sess._put_down_audio(b"b")
    sess._put_down_control(("finish", None))

    items = _drain(sess._down_queue)
    assert len(items) == 2
    assert items[-1] == ("finish", None)


def test_up_queue_bounded(tmp_path):
    sess = _session(tmp_path, audio_up_queue_max=2)
    assert sess._up_queue.maxsize == 2
    for i in range(3):
        sess._put_drop_oldest(sess._up_queue, i, "uplink")
    assert sess._up_queue.qsize() == 2


async def test_per_response_ttfb_recorded(tmp_path):
    sess = _session(tmp_path)
    for _ in range(2):
        await sess._handle_event(ResponseStarted())
        await sess._handle_event(AudioDelta(pcm=b"\x00" * 960))

    assert len(sess.stats["response_latencies"]) == 2
    assert sess.stats["last_response_latency"] is not None
    assert sess.stats["last_response_id"]
