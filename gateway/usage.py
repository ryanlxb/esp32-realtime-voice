"""Usage metering (doc v1.2.1 §3.4 / §4.9).

Qwen: per-modality formula
    Cost = (6*A_in + 1.5*T_in + 1.5*V_in + 12*A_out + 4.5*T_out) / 1e6  [CNY]
Doubao: per-minute (voice 0.2, video 0.4 incl. voice). Billing is interval-based:
each settle() records only the time since the previous settle, so repeated
ResponseFinished events cannot re-bill the whole session. Video seconds are
accumulated from actual image-send intervals (capped by
DOUBAO_VIDEO_MAX_GAP_S) and billed separately from voice-only seconds.
Image tokens: no documented usage sub-field for omni-realtime -> estimated by
32x32px rule upstream and reconciled against console bills (C-12). Never
double-count image tokens already included in other input tokens.
"""
from __future__ import annotations

import json
import time
from datetime import date
from pathlib import Path

QWEN_PRICE_PER_M = {
    "audio_in": 6.0,
    "text_in": 1.5,
    "image_in": 1.5,
    "audio_out": 12.0,
    "text_out": 4.5,
}
DOUBAO_VOICE_CNY_PER_MIN = 0.2
DOUBAO_VIDEO_CNY_PER_MIN = 0.4
DOUBAO_VIDEO_MAX_GAP_S = 2.0
PAID_PROVIDERS = frozenset({"doubao", "qwen"})


def is_paid_provider(name: str) -> bool:
    """Only cloud providers are subject to the daily budget fuse."""
    return name in PAID_PROVIDERS


def qwen_cost(usage: dict) -> float:
    p = QWEN_PRICE_PER_M
    return (
        p["audio_in"] * usage.get("input_audio_tokens", 0)
        + p["text_in"] * usage.get("input_text_tokens", 0)
        + p["image_in"] * usage.get("input_image_tokens_est", 0)
        + p["audio_out"] * usage.get("output_audio_tokens", 0)
        + p["text_out"] * usage.get("output_text_tokens", 0)
    ) / 1e6


def doubao_cost(usage: dict) -> float:
    voice_s = usage.get("voice_seconds", 0.0)
    video_s = usage.get("video_seconds", 0.0)
    return (voice_s * DOUBAO_VOICE_CNY_PER_MIN + video_s * DOUBAO_VIDEO_CNY_PER_MIN) / 60.0


class DoubaoUsageTracker:
    """Interval-based Doubao billing.

    The vendor bills per minute. A ResponseFinished event is not a billing
    boundary by itself: recording ``now - session_start`` on every response
    double-counts the whole call. This tracker records only the interval since
    the previous settle, so the sum of intervals equals the session duration.

    Video is billed at a different rate. We do not assume a fixed FPS; instead
    ``on_image()`` accumulates the actual time between image sends, capped at
    ``video_max_gap_s`` so an idle gap is not mistaken for video. At settlement
    the video tail (last image -> settle time) is included once, then the video
    interval is closed; repeated settles without a new image do not invent
    additional video seconds.
    """

    def __init__(self, meter: "UsageMeter", session_id: str,
                 video_max_gap_s: float = DOUBAO_VIDEO_MAX_GAP_S):
        self._meter = meter
        self._session_id = session_id
        self._video_max_gap_s = video_max_gap_s
        self._started = False
        self._closed = False
        self._last_settle: float | None = None
        self._video_pending = 0.0
        self._last_image: float | None = None
        self._video_active = False

    def start(self, now: float | None = None) -> None:
        if self._started:
            return
        now = time.monotonic() if now is None else now
        self._started = True
        self._last_settle = now

    def on_image(self, now: float | None = None) -> None:
        if self._closed:
            return
        now = time.monotonic() if now is None else now
        if not self._started:
            self.start(now)
        if not self._video_active:
            # A new image after a settle starts a new video interval. The gap
            # between the previous settle and this image is not video.
            self._video_active = True
            self._last_image = now
            return
        if self._last_image is not None:
            delta = now - self._last_image
            if delta > 0:
                self._video_pending += min(delta, self._video_max_gap_s)
        self._last_image = now

    def settle(self, kind: str = "response", now: float | None = None) -> float:
        """Record the interval since the previous settle. Safe to call often."""
        if self._closed or not self._started or self._last_settle is None:
            return 0.0
        now = time.monotonic() if now is None else now
        elapsed = max(0.0, now - self._last_settle)
        if elapsed <= 0.0:
            return 0.0

        # Count the video tail up to the settlement boundary, then close the
        # interval. A later settle without a new image must not invent another
        # tail.
        if self._video_active and self._last_image is not None:
            tail = now - self._last_image
            if tail > 0:
                self._video_pending += min(tail, self._video_max_gap_s)
            # Close the video interval. A later settle without a new image must
            # not invent another tail (the previous code did exactly that).
            self._video_active = False
            self._last_image = None

        video = min(self._video_pending, elapsed)
        voice = elapsed - video
        self._last_settle = now
        self._video_pending = 0.0
        return self._meter.record(
            "doubao",
            self._session_id,
            {"voice_seconds": voice, "video_seconds": video},
            kind=kind,
        )

    def finish(self, now: float | None = None) -> float:
        """Final settlement; idempotent."""
        if self._closed:
            return 0.0
        cost = self.settle(kind="session_end", now=now)
        self._closed = True
        return cost


class UsageMeter:
    def __init__(self, log_dir: Path, daily_budget_cny: float = 10.0):
        self._file = Path(log_dir) / "usage.jsonl"
        self._file.parent.mkdir(parents=True, exist_ok=True)
        self._budget = daily_budget_cny
        self._day = date.today()
        self.daily_total = 0.0
        self.records: list[dict] = []
        self._restore_today()

    def _restore_today(self) -> None:
        """Recover today's spend after a Gateway restart (JSONL is append-only)."""
        if not self._file.exists():
            return
        try:
            with self._file.open(encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                        ts = rec.get("ts")
                        if not isinstance(ts, (int, float)):
                            continue
                        if date.fromtimestamp(ts) != self._day:
                            continue
                        self.daily_total += float(rec.get("cost_cny", 0.0))
                    except (TypeError, ValueError, OverflowError, OSError,
                            json.JSONDecodeError):
                        continue
        except OSError:
            return

    def _roll_day(self) -> None:
        if date.today() != self._day:
            self._day = date.today()
            self.daily_total = 0.0

    def record(self, provider: str, session_id: str, usage: dict,
               kind: str = "response") -> float:
        self._roll_day()
        if provider == "doubao":
            cost = doubao_cost(usage)
        else:  # qwen / mock (mock exercises the qwen formula)
            cost = qwen_cost(usage)
        rec = {
            "ts": time.time(),
            "provider": provider,
            "session_id": session_id,
            "kind": kind,
            "usage": usage,
            "cost_cny": round(cost, 6),
            "daily_total_cny": round(self.daily_total + cost, 6),
        }
        self.daily_total += cost
        self.records.append(rec)
        with self._file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return cost

    def budget_exceeded(self) -> bool:
        self._roll_day()
        return self.daily_total >= self._budget
