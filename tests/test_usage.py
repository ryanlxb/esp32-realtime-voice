from gateway.usage import UsageMeter, doubao_cost, qwen_cost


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
