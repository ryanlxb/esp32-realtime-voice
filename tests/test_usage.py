import json
import time

import pytest

from gateway.usage import (DoubaoUsageTracker, UsageMeter, doubao_cost,
                           is_paid_provider, qwen_cost)


def test_qwen_formula():
    usage = {"input_audio_tokens": 4200, "input_text_tokens": 1500,
             "output_audio_tokens": 437, "output_text_tokens": 140}
    expected = (6 * 4200 + 1.5 * 1500 + 12 * 437 + 4.5 * 140) / 1e6
    assert abs(qwen_cost(usage) - expected) < 1e-9


def test_qwen_image_estimated_not_double_counted():
    usage = {"input_audio_tokens": 0, "input_text_tokens": 100,
             "input_image_tokens_est": 900, "output_audio_tokens": 0,
             "output_text_tokens": 0}
    assert abs(qwen_cost(usage) - (1.5 * 1000) / 1e6) < 1e-9


def test_doubao_per_minute():
    assert abs(doubao_cost({"voice_seconds": 600, "video_seconds": 300}) - 4.0) < 1e-9
    assert abs(doubao_cost({"voice_seconds": 900 * 60, "video_seconds": 0}) - 180.0) < 1e-6


def test_meter_budget(tmp_path):
    m = UsageMeter(tmp_path, daily_budget_cny=0.01)
    assert not m.budget_exceeded()
    m.record("qwen", "s1", {"input_audio_tokens": 4200, "input_text_tokens": 1500,
                            "output_audio_tokens": 437, "output_text_tokens": 140})
    assert m.budget_exceeded()
    assert (tmp_path / "usage.jsonl").exists()


def test_is_paid_provider():
    assert is_paid_provider("doubao")
    assert is_paid_provider("qwen")
    assert not is_paid_provider("local")
    assert not is_paid_provider("mock")


def test_doubao_interval_billing_no_double_count(tmp_path):
    m = UsageMeter(tmp_path, daily_budget_cny=10)
    t = DoubaoUsageTracker(m, "s1")
    t.start(now=0.0)
    # Five responses at 2/4/6/8/10 minutes must total 10 minutes, not 30.
    t.settle(now=120.0)
    t.settle(now=240.0)
    t.settle(now=360.0)
    t.settle(now=480.0)
    t.finish(now=600.0)
    assert len(m.records) == 5
    assert sum(r["usage"]["voice_seconds"] for r in m.records) == pytest.approx(600.0)
    assert sum(r["usage"]["video_seconds"] for r in m.records) == 0.0
    assert m.daily_total == pytest.approx(600 * 0.2 / 60)


def test_doubao_finish_idempotent(tmp_path):
    m = UsageMeter(tmp_path, daily_budget_cny=10)
    t = DoubaoUsageTracker(m, "s1")
    t.start(now=0.0)
    t.finish(now=60.0)
    assert t.finish(now=120.0) == 0.0
    assert len(m.records) == 1
    assert m.records[0]["usage"]["voice_seconds"] == pytest.approx(60.0)


def test_doubao_settle_without_start_is_noop(tmp_path):
    m = UsageMeter(tmp_path, daily_budget_cny=10)
    t = DoubaoUsageTracker(m, "s1")
    assert t.settle(now=10.0) == 0.0
    assert m.records == []


def test_doubao_video_interval_separate(tmp_path):
    m = UsageMeter(tmp_path, daily_budget_cny=10)
    t = DoubaoUsageTracker(m, "s1")
    t.start(now=0.0)
    t.on_image(now=0.0)
    for i in range(1, 21):  # 2 fps for 10 seconds
        t.on_image(now=i * 0.5)
    t.settle(now=10.0)
    rec = m.records[-1]
    assert rec["usage"]["video_seconds"] == pytest.approx(10.0)
    assert rec["usage"]["voice_seconds"] == pytest.approx(0.0)
    assert m.daily_total == pytest.approx(10 * 0.4 / 60)


def test_doubao_video_gap_capped(tmp_path):
    m = UsageMeter(tmp_path, daily_budget_cny=10)
    t = DoubaoUsageTracker(m, "s1", video_max_gap_s=2.0)
    t.start(now=0.0)
    t.on_image(now=0.0)
    t.on_image(now=100.0)  # a 100s idle gap is not 100s of video
    t.settle(now=100.0)
    rec = m.records[-1]
    assert rec["usage"]["video_seconds"] == pytest.approx(2.0)
    assert rec["usage"]["voice_seconds"] == pytest.approx(98.0)


def test_doubao_video_no_repeat_billing_after_stop(tmp_path):
    m = UsageMeter(tmp_path, daily_budget_cny=10)
    t = DoubaoUsageTracker(m, "s1")
    t.start(now=0.0)
    t.on_image(now=0.0)
    t.settle(now=10.0)  # one tail, capped at 2s
    t.settle(now=20.0)  # no new image: must be voice only
    t.settle(now=30.0)  # still voice only
    t.finish(now=40.0)  # still voice only
    assert sum(r["usage"]["video_seconds"] for r in m.records) == pytest.approx(2.0)
    assert sum(r["usage"]["voice_seconds"] for r in m.records) == pytest.approx(38.0)


def test_doubao_video_stop_restart(tmp_path):
    m = UsageMeter(tmp_path, daily_budget_cny=10)
    t = DoubaoUsageTracker(m, "s1")
    t.start(now=0.0)
    t.on_image(now=0.0)
    t.on_image(now=1.0)
    t.on_image(now=2.0)
    t.settle(now=3.0)  # video 3
    t.settle(now=4.0)  # video 0
    t.on_image(now=10.0)  # new interval; the 4-10 gap is not video
    t.on_image(now=11.0)
    t.settle(now=12.0)  # video 2
    assert sum(r["usage"]["video_seconds"] for r in m.records) == pytest.approx(5.0)


def test_doubao_video_low_fps(tmp_path):
    m = UsageMeter(tmp_path, daily_budget_cny=10)
    t = DoubaoUsageTracker(m, "s1")
    t.start(now=0.0)
    t.on_image(now=0.0)
    t.on_image(now=2.0)  # 0.5 fps
    t.on_image(now=4.0)
    t.settle(now=5.0)
    rec = m.records[-1]
    assert rec["usage"]["video_seconds"] == pytest.approx(5.0)
    assert rec["usage"]["voice_seconds"] == pytest.approx(0.0)


def test_meter_restores_daily_total(tmp_path):
    m1 = UsageMeter(tmp_path, daily_budget_cny=10)
    m1.record("doubao", "s1", {"voice_seconds": 60, "video_seconds": 0})
    assert m1.daily_total == pytest.approx(0.2)

    m2 = UsageMeter(tmp_path, daily_budget_cny=10)
    assert m2.daily_total == pytest.approx(0.2)
    assert not m2.budget_exceeded()

    m3 = UsageMeter(tmp_path, daily_budget_cny=0.1)
    assert m3.budget_exceeded()


def test_meter_ignores_other_days(tmp_path):
    old = time.time() - 3 * 86400
    rec = {"ts": old, "provider": "doubao", "session_id": "old",
           "kind": "response", "usage": {"voice_seconds": 60, "video_seconds": 0},
           "cost_cny": 0.2, "daily_total_cny": 0.2}
    (tmp_path / "usage.jsonl").write_text(json.dumps(rec) + "\n", encoding="utf-8")

    m = UsageMeter(tmp_path, daily_budget_cny=0.1)
    assert m.daily_total == 0.0
    assert not m.budget_exceeded()
