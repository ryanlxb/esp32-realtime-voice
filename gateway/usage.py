"""Usage metering (doc v1.2.1 §3.4 / §4.9).

Qwen: per-modality formula
    Cost = (6*A_in + 1.5*T_in + 1.5*V_in + 12*A_out + 4.5*T_out) / 1e6  [CNY]
Doubao: per-minute (voice 0.2, video 0.4 incl. voice); session timers feed usage.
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


class UsageMeter:
    def __init__(self, log_dir: Path, daily_budget_cny: float = 10.0):
        self._file = Path(log_dir) / "usage.jsonl"
        self._file.parent.mkdir(parents=True, exist_ok=True)
        self._budget = daily_budget_cny
        self._day = date.today()
        self.daily_total = 0.0
        self.records: list[dict] = []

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
