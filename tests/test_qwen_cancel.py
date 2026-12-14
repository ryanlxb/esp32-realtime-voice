import time

from gateway.config import Config
from gateway.events import CancelAck, ResponseFinished
from gateway.providers.qwen import QwenProvider


def _provider(tmp_path):
    cfg = Config(provider="qwen", qwen_api_key="dummy",
                 log_dir=tmp_path / "logs", data_dir=tmp_path / "data")
    events = []
    return QwenProvider(cfg, events.append), events


async def test_qwen_cancel_is_scoped_to_response_id(tmp_path):
    p, events = _provider(tmp_path)
    await p._on_event({"type": "response.created", "response": {"id": "A"}})
    p._mark_cancel_requested()
    assert p._cancel_requested_id == "A"

    await p._on_event({"type": "response.done", "response": {"id": "A", "usage": {}}})
    assert isinstance(events[-1], CancelAck)

    # A later response must complete normally, not inherit the old cancel flag.
    await p._on_event({"type": "response.created", "response": {"id": "B"}})
    await p._on_event({"type": "response.done", "response": {"id": "B", "usage": {}}})
    assert isinstance(events[-1], ResponseFinished)
    assert not isinstance(events[-1], CancelAck)


async def test_qwen_stale_cancel_does_not_hijack_next_response(tmp_path):
    p, events = _provider(tmp_path)
    await p._on_event({"type": "response.created", "response": {"id": "A"}})
    p._mark_cancel_requested()
    p._cancel_requested_at = time.monotonic() - p.CANCEL_TIMEOUT_S - 1

    await p._on_event({"type": "response.done", "response": {"id": "B", "usage": {}}})
    assert isinstance(events[-1], ResponseFinished)
    assert p._cancel_requested_id is None
