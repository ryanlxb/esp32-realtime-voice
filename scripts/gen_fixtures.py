"""Generate WAV fixtures for the offline closed loop.

macOS: uses `say` + `afconvert` for real speech. Other platforms: synthesized
tone fallback (still exercises the full codec/protocol path).

Outputs (tests/fixtures/):
  question_16k.wav   question2_16k.wav   (16kHz mono, uplink)
  reply_24k.wav      reply2_24k.wav      (24kHz mono, mock provider downlink)
"""
from __future__ import annotations

import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np

FIX = Path(__file__).resolve().parent.parent / "tests" / "fixtures"

SPEECH = {
    "question_16k.wav": (16000, "Hello Xiao Zhi, what can you do?"),
    "question2_16k.wav": (16000, "Wait, tell me a joke instead."),
    "reply_24k.wav": (24000, "I am the mock realtime provider. I can answer questions "
                             "and demonstrate the full duplex audio pipeline end to end."),
    "reply2_24k.wav": (24000, "Here is a joke. Why did the developer go broke? "
                              "Because he used up all his cache."),
}

SPEECH_ZH = {
    "question_16k.wav": (16000, "小智小智，你会做什么呀？"),
    "question2_16k.wav": (16000, "等等，给我讲个笑话吧。"),
    "reply_24k.wav": (24000, "我是本地语音助手小智，可以回答你的问题，还能陪你聊天。"),
    "reply2_24k.wav": (24000, "给你讲个笑话：为什么数学书总是很忧伤？因为它有太多的问题。"),
}


def _zh_voice() -> str | None:
    try:
        out = subprocess.run(["say", "-v", "?"], capture_output=True, text=True,
                             timeout=15).stdout
        for line in out.splitlines():
            if "zh_CN" in line or "zh-CN" in line:
                return line.split()[0]
    except Exception:
        pass
    return None


def _tone(rate: int, seconds: float, freq: float) -> bytes:
    t = np.arange(int(rate * seconds)) / rate
    env = np.minimum(1.0, t * 4) * np.minimum(1.0, (seconds - t) * 4)
    a = (0.3 * env * np.sin(2 * np.pi * freq * t) * 32767).astype(np.int16)
    return a.tobytes()


def _write_wav(path: Path, pcm: bytes, rate: int) -> None:
    import wave
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)


def _wav_ok(path: Path) -> bool:
    """Guard against macOS 'say' voices that are listed but not downloaded
    (they silently produce empty audio)."""
    try:
        with wave.open(str(path), "rb") as w:
            a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
        return len(a) > 4800 and int(np.abs(a).max()) > 200
    except Exception:
        return False


def gen_one(name: str, rate: int, text: str, force: bool = False,
            voice: str | None = None) -> Path:
    out = FIX / name
    if out.exists() and not force:
        return out
    FIX.mkdir(parents=True, exist_ok=True)
    if shutil.which("say") and shutil.which("afconvert"):
        aiff = out.with_suffix(".aiff")
        cmd = ["say"]
        if voice:
            cmd += ["-v", voice]
        cmd += ["-o", str(aiff), text]
        subprocess.run(cmd, check=True)
        subprocess.run(["afconvert", "-f", "WAVE", "-d", f"LEI16@{rate}", "-c", "1",
                        str(aiff), str(out)], check=True)
        aiff.unlink(missing_ok=True)
        if _wav_ok(out):
            return out
        # voice produced silence -> fall back to default voice, English text
        print(f"voice {voice!r} produced silence; falling back to default voice")
        subprocess.run(["say", "-o", str(aiff), SPEECH[name][1]], check=True)
        subprocess.run(["afconvert", "-f", "WAVE", "-d", f"LEI16@{rate}", "-c", "1",
                        str(aiff), str(out)], check=True)
        aiff.unlink(missing_ok=True)
    else:
        freq = 440.0 if "question" in name else (520.0 if name == "reply_24k.wav" else 660.0)
        _write_wav(out, _tone(rate, 2.5 if "question" in name else 3.5, freq), rate)
    return out


def main(force: bool = False) -> None:
    voice = _zh_voice() if (shutil.which("say") and shutil.which("afconvert")) else None
    table = SPEECH_ZH if voice else SPEECH
    if voice:
        print(f"using Chinese voice: {voice}")
    for name, (rate, text) in table.items():
        p = gen_one(name, rate, text, force, voice=voice)
        print(f"fixture: {p}")


if __name__ == "__main__":
    import sys
    main(force="--force" in sys.argv)
