import numpy as np

from gateway.opus_codec import OpusDecoder, OpusEncoder, Reframer


def _sine(rate, seconds, freq=440.0):
    t = np.arange(int(rate * seconds)) / rate
    # AM modulation so the RMS envelope has variance (pure tone = flat envelope)
    env = 0.25 + 0.75 * np.abs(np.sin(2 * np.pi * 3.0 * t))
    return (0.4 * env * np.sin(2 * np.pi * freq * t) * 32767).astype(np.int16).tobytes()


def _envelope(pcm, rate, frame_ms=10):
    a = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    n = rate * frame_ms // 1000
    a = a[: len(a) // n * n].reshape(-1, n)
    return np.sqrt((a * a).mean(axis=1))


def _corr(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    n = min(len(x), len(y))
    x, y = x[:n], y[:n]
    if x.std() < 1e-6 or y.std() < 1e-6:
        return 0.0
    return float(np.corrcoef(x, y)[0, 1])


def test_roundtrip_16k_60ms():
    pcm = _sine(16000, 0.6)
    enc = OpusEncoder(16000)
    dec = OpusDecoder(16000)
    out = bytearray()
    fb = 16000 * 2 * 60 // 1000
    for i in range(0, len(pcm), fb):
        out.extend(dec.decode(enc.encode(pcm[i : i + fb], 60)))
    assert len(out) == len(pcm)
    assert _corr(_envelope(pcm, 16000), _envelope(bytes(out), 16000)) > 0.9


def test_roundtrip_24k_20ms():
    pcm = _sine(24000, 0.4, 660.0)
    enc = OpusEncoder(24000, application="audio", bitrate=32000)
    dec = OpusDecoder(24000)
    out = bytearray()
    fb = 24000 * 2 * 20 // 1000
    for i in range(0, len(pcm), fb):
        out.extend(dec.decode(enc.encode(pcm[i : i + fb], 20)))
    assert len(out) == len(pcm)
    assert _corr(_envelope(pcm, 24000), _envelope(bytes(out), 24000)) > 0.9


def test_reframer_60ms_to_20ms():
    r = Reframer(640)  # 20ms @16k
    chunks = r.push(b"\x01\x02" * 960)  # one 60ms frame = 1920 bytes
    assert [len(c) for c in chunks] == [640, 640, 640]
    assert r.flush() == b""
    chunks = r.push(b"\x00" * 1000)
    assert [len(c) for c in chunks] == [640]
    assert len(r.flush()) == 360
