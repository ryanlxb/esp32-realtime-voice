from gateway.ws_protocol import (TYPE_JSON, TYPE_OPUS, device_hello, pack_binary,
                                 server_hello, tts_msg, unpack_binary)


def test_v1_raw():
    payload = b"opusdata"
    assert pack_binary(1, payload) == payload
    assert unpack_binary(1, payload) == (TYPE_OPUS, payload, 0)


def test_v2_roundtrip():
    payload = b"opusdata" * 10
    packed = pack_binary(2, payload, timestamp_ms=123456)
    assert len(packed) == 16 + len(payload)
    mtype, out, ts = unpack_binary(2, packed)
    assert (mtype, out, ts) == (TYPE_OPUS, payload, 123456)


def test_v3_roundtrip():
    payload = b"abc"
    packed = pack_binary(3, payload, msg_type=TYPE_JSON)
    assert len(packed) == 4 + len(payload)
    mtype, out, ts = unpack_binary(3, packed)
    assert (mtype, out) == (TYPE_JSON, payload)


def test_hello_and_tts():
    h = server_hello("sid", 24000, 60)
    assert h["type"] == "hello" and h["transport"] == "websocket"
    assert h["audio_params"]["sample_rate"] == 24000
    d = device_hello()
    assert d["audio_params"]["sample_rate"] == 16000
    assert d["audio_params"]["frame_duration"] == 60
    assert tts_msg("start")["state"] == "start"
    assert tts_msg("sentence_start", text="hi")["text"] == "hi"
