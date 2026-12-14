"""Unit tests for the local cascade path (no models/ollama required)."""
import asyncio

import numpy as np
import pytest

from gateway.config import Config
from gateway.events import (AudioDelta, CancelAck, ResponseFinished,
                            ResponseStarted, Transcript)
from gateway.local_stack import LocalStack, resample_to_24k
from gateway.providers.local import LocalProvider, split_first


def test_split_first():
    s, rest = split_first("你好呀！我是小智。")
    assert s == "你好呀！" and rest == "我是小智。"
    s, rest = split_first("今天天气不错，我们出去玩吧", min_weak=6)
    assert s == "今天天气不错，" and rest == "我们出去玩吧"
    s, rest = split_first("短句，")
    assert s is None  # weak punct below min length
    s, rest = split_first("没有标点")
    assert s is None and rest == "没有标点"


def test_resample_to_24k():
    x = np.sin(2 * np.pi * 440 * np.arange(4410) / 44100).astype(np.float32)
    out = resample_to_24k(x, 44100)
    assert abs(len(out) // 2 - 2400) <= 2  # 0.1s @24k
    out = resample_to_24k(x[:1600], 16000)
    assert abs(len(out) // 2 - 2400) <= 2
    same = resample_to_24k(x[:2400], 24000)
    assert len(same) == 4800


class FakeStack:
    """Stands in for LocalStack: instant models, canned LLM stream."""

    def __init__(self, slow=False):
        self.state = "HOT"
        self.touches = 0
        self.slow = slow

    async def ensure_hot(self):
        pass

    def touch(self):
        self.touches += 1

    def transcribe(self, pcm):
        return "你好"

    def synthesize(self, text):
        return b"\x00\x00" * 2400  # 0.1s of 24k silence

    async def chat_stream(self, messages):
        for piece in ["你好呀！", "我是小智。"]:
            if self.slow:
                await asyncio.sleep(0.3)
            yield piece


def _loud_chunk():
    return (np.ones(1600, dtype=np.int16) * 5000).tobytes()


def _silence_chunk():
    return b"\x00" * 3200


async def _feed_utterance(provider):
    for _ in range(5):
        await provider.send_audio(_loud_chunk())
    for _ in range(8):  # > 600ms silence @16k
        await provider.send_audio(_silence_chunk())


async def test_local_provider_pipeline():
    events = []
    cfg = Config(provider="local")
    p = LocalProvider(cfg, events.append, stack=FakeStack())
    await p.connect()
    await _feed_utterance(p)
    await asyncio.sleep(0.2)
    types = [type(e) for e in events]
    assert ResponseStarted in types
    assert types.count(AudioDelta) >= 2
    assert ResponseFinished in types
    assert any(isinstance(e, Transcript) and e.role == "user" for e in events)
    assert p._history[-1]["content"] == "你好呀！我是小智。"
    assert p._history[0]["role"] == "system" and "小朋友" in p._history[0]["content"]
    usage = next(e.usage for e in events if isinstance(e, ResponseFinished))
    assert usage.get("local") is True


async def test_local_provider_barge_in():
    events = []
    cfg = Config(provider="local")
    p = LocalProvider(cfg, events.append, stack=FakeStack(slow=True))
    await p.connect()
    await _feed_utterance(p)
    await asyncio.sleep(0.05)  # pipeline now streaming slowly
    await p.send_audio(_loud_chunk())  # user interrupts -> cancels pipeline
    await asyncio.sleep(0.1)
    assert any(isinstance(e, CancelAck) for e in events)
    # second utterance gets a fresh response
    for _ in range(8):
        await p.send_audio(_silence_chunk())
    await asyncio.sleep(1.0)
    finishes = [e for e in events if isinstance(e, ResponseFinished)]
    assert len(finishes) >= 1


async def test_stack_idle_shutdown(monkeypatch):
    cfg = Config(provider="local")
    cfg.local_idle_timeout = 0.2
    stack = LocalStack(cfg)
    monkeypatch.setattr(stack, "_load_models", lambda: None)

    async def _no_ollama():
        stack._owns_ollama = False

    monkeypatch.setattr(stack, "_ensure_ollama", _no_ollama)

    async def _no_unload():
        pass

    monkeypatch.setattr(stack, "_unload_llm", _no_unload)
    await stack.ensure_hot()
    assert stack.state == "HOT"
    await asyncio.sleep(0.1)
    stack.touch()
    await asyncio.sleep(0.15)
    assert stack.state == "HOT"  # touch reset the timer
    await asyncio.sleep(0.25)
    assert stack.state == "COLD"
