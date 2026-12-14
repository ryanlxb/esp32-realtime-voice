"""Configuration from environment (.env supported). No secrets in source."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    p = ROOT / ".env"
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


def _bool(name: str, default: bool) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


@dataclass
class Config:
    host: str = "127.0.0.1"
    port: int = 8000
    tls_port: int = 8443          # HTTPS for browser demo (mic needs secure context)
    cert_dir: Path = ROOT / "certs"
    public_url: str = ""  # ws:// base returned in OTA response; derived if empty
    provider: str = "mock"  # mock | local | doubao | qwen
    provider_fallback: str = ""  # optional runtime failover provider (e.g. qwen/local)
    binary_version: int = 1
    downlink_frame_ms: int = 20
    auto_activate: bool = True
    instructions: str = "你是小智，一个运行在 ESP32 设备上的 AI 语音助手。回答简短、自然、口语化。"
    daily_budget_cny: float = 10.0
    budget_enforce: bool = True       # hard-fuse paid providers when daily budget is exceeded
    audio_up_queue_max: int = 50      # bounded uplink frames; oldest dropped on overflow
    audio_down_queue_max: int = 50    # bounded downlink frames; oldest audio dropped on overflow
    log_dir: Path = ROOT / "logs"
    data_dir: Path = ROOT / "data"

    # Doubao Seed-Realtime
    doubao_api_key: str = ""
    doubao_ws_url: str = "wss://openspeech.bytedance.com/api/v3/realtime"
    doubao_model: str = "1.3.0.0"
    doubao_voice: str = "zh_female_vv_jupiter_bigtts"
    doubao_video_max_gap_s: float = 2.0  # cap for video billing between image frames

    # Qwen Omni Realtime
    qwen_api_key: str = ""
    qwen_ws_url: str = "wss://dashscope.aliyuncs.com/api-ws/v1/realtime"
    qwen_model: str = "qwen3.8-omni-flash-realtime"
    qwen_vad: str = "server_vad"  # server_vad | semantic_vad | semantic_vad_ec
    qwen_silence_ms: int = 800
    qwen_voice: str = "Tina"

    # Mock provider
    mock_reply_wav: Path = ROOT / "tests" / "fixtures" / "reply_24k.wav"
    mock_reply2_wav: Path = ROOT / "tests" / "fixtures" / "reply2_24k.wav"
    mock_vad_silence_ms: int = 600
    mock_vad_energy: float = 300.0  # int16 RMS threshold
    mock_stream_delay: float = 0.1  # per 100ms chunk ≈ real-time pace (tests override)

    # Local cascade (Mac mini, on-demand start/stop)
    local_idle_timeout: int = 180       # seconds of inactivity -> unload everything
    local_llm_model: str = "qwen2.5:3b-instruct"  # non-thinking instruct: short natural replies
    local_ollama_bin: str = "ollama"
    local_asr_dir: Path = ROOT / "models" / "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17"
    local_tts_dir: Path = ROOT / "models" / "vits-melo-tts-zh_en"
    local_tts_speaker: int = 0
    local_vad_silence_ms: int = 600
    local_vad_energy: float = 300.0
    local_child_mode: bool = True       # child-safe companion system prompt suffix

    @classmethod
    def from_env(cls) -> "Config":
        _load_dotenv()
        e = os.environ
        return cls(
            host=e.get("GATEWAY_HOST", cls.host),
            port=int(e.get("GATEWAY_PORT", cls.port)),
            tls_port=int(e.get("GATEWAY_TLS_PORT", cls.tls_port)),
            public_url=e.get("PUBLIC_URL", ""),
            provider=e.get("PROVIDER", cls.provider),
            provider_fallback=e.get("PROVIDER_FALLBACK", cls.provider_fallback),
            binary_version=int(e.get("BINARY_VERSION", cls.binary_version)),
            downlink_frame_ms=int(e.get("DOWNLINK_FRAME_MS", cls.downlink_frame_ms)),
            auto_activate=_bool("AUTO_ACTIVATE", cls.auto_activate),
            instructions=e.get("INSTRUCTIONS", cls.instructions),
            daily_budget_cny=float(e.get("DAILY_BUDGET_CNY", cls.daily_budget_cny)),
            budget_enforce=_bool("BUDGET_ENFORCE", cls.budget_enforce),
            audio_up_queue_max=int(e.get("AUDIO_UP_QUEUE_MAX", cls.audio_up_queue_max)),
            audio_down_queue_max=int(e.get("AUDIO_DOWN_QUEUE_MAX", cls.audio_down_queue_max)),
            doubao_api_key=e.get("DOUBAO_API_KEY", ""),
            doubao_ws_url=e.get("DOUBAO_WS_URL", cls.doubao_ws_url),
            doubao_model=e.get("DOUBAO_MODEL", cls.doubao_model),
            doubao_voice=e.get("DOUBAO_VOICE", cls.doubao_voice),
            doubao_video_max_gap_s=float(e.get("DOUBAO_VIDEO_MAX_GAP_S", cls.doubao_video_max_gap_s)),
            qwen_api_key=e.get("QWEN_API_KEY", ""),
            qwen_ws_url=e.get("QWEN_WS_URL", cls.qwen_ws_url),
            qwen_model=e.get("QWEN_MODEL", cls.qwen_model),
            qwen_vad=e.get("QWEN_VAD", cls.qwen_vad),
            qwen_silence_ms=int(e.get("QWEN_SILENCE_MS", cls.qwen_silence_ms)),
            qwen_voice=e.get("QWEN_VOICE", cls.qwen_voice),
            mock_vad_silence_ms=int(e.get("MOCK_VAD_SILENCE_MS", cls.mock_vad_silence_ms)),
            mock_stream_delay=float(e.get("MOCK_STREAM_DELAY", cls.mock_stream_delay)),
            local_idle_timeout=int(e.get("LOCAL_IDLE_TIMEOUT", cls.local_idle_timeout)),
            local_llm_model=e.get("LOCAL_LLM_MODEL", cls.local_llm_model),
            local_ollama_bin=e.get("LOCAL_OLLAMA_BIN", cls.local_ollama_bin),
            local_vad_silence_ms=int(e.get("LOCAL_VAD_SILENCE_MS", cls.local_vad_silence_ms)),
            local_child_mode=_bool("LOCAL_CHILD_MODE", cls.local_child_mode),
        )

    @property
    def ws_public_url(self) -> str:
        base = self.public_url or f"ws://{self.host}:{self.port}"
        return base.rstrip("/")

    def validate(self) -> None:
        if self.provider == "doubao" and not self.doubao_api_key:
            raise SystemExit("PROVIDER=doubao requires DOUBAO_API_KEY in environment/.env")
        if self.provider == "qwen" and not self.qwen_api_key:
            raise SystemExit("PROVIDER=qwen requires QWEN_API_KEY in environment/.env")
        if self.binary_version not in (1, 2, 3):
            raise SystemExit("BINARY_VERSION must be 1, 2 or 3")
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.data_dir.mkdir(parents=True, exist_ok=True)
