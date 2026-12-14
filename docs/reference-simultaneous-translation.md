# 【参考归档】实时语音翻译 / 同传调研

> **⚠️ 非本次目标场景。** 本项目（ESP32 AI 语音设备）当前目标为**通用聊天/问答/陪聊（含小朋友陪聊）**。
> 本文档仅作为未来参考归档（例如后续为公司同事做同传工具时启用）。
> 云端信息核实日期：2026-12-13（百炼官方文档本地镜像 + 火山引擎计费页）；开源信息基于公开资料，版本/许可以仓库为准。

---

## 1. 结论速览

- Realtime 技术**适用翻译场景**，且已有**专用同传 Realtime 模型**（不是通用对话模型兼职）。
- 两种场景要区分：
  - **对话式翻译**（你说一句它译一句，跨语言聊天）→ 通用 Omni Realtime + 提示词即可（qwen3.8-omni-flash-realtime 支持 60+ 语言输入）。
  - **连续同传**（会议/导游/视频，字幕+译音持续播报）→ 专用 LiveTranslate 类模型。
- 可独立部署的开源小模型**存在**，但部署位置是**本地服务器（PC/Mac mini/迷你主机+GPU）**，不是 ESP32（端侧只能跑唤醒词/VAD/AEC）。

## 2. 云端专用同传 API（已核实）

| 方案 | 能力 | 计费（2026-12-13） |
|---|---|---|
| **Qwen3.5/3.8-LiveTranslate-Flash-Realtime**（百炼） | 60 种语言互译（29 种音频+文本输出、31 种仅文本）；**同传时延低至 2.3s**；语义单元预测解决跨语言语序（"无损同传"）；**声音复刻**：用说话人本人音色播报译文（实时复刻/预复刻固定音色）；可结合画面消歧；WS/WebRTC/AOQ 协议；16k PCM 入（或 Opus）/ 24k PCM 出，默认音色 Tina；`session.translation.language` 配目标语种，3.8 源语种自动识别 | 音频入 ¥40/M、视觉入 ¥3.3/M、文本出 ¥100/M、音频出 ¥160/M token |
| qwen3-livetranslate-flash（百炼，非 realtime 会话形态） | 18 种语言互译，视觉上下文辅助，文本+语音输出 | 音频入 ¥10/M、音频出 ¥40/M token（更便宜） |
| **豆包语音同传大模型**（火山引擎语音产品线） | 语音同传 | 输入 ¥80/M、输出文本 ¥80/M、输出音频 ¥300/M token |
| GLM-Realtime（智谱） | 官方推荐场景含"实时翻译/陪同翻译" | 音频 ¥0.18/分钟起（Flash） |

文档入口：
- https://docs.bailian.console.aliyun.com/zh/model-studio/qwen3-5-livetranslate-flash-realtime
- 火山引擎语音技术控制台（语音同传大模型）

**对本项目的复用价值**：LiveTranslate 与 Omni Realtime 协议同族（WS/AOQ、16k 入 24k 出），
现有 Gateway 加一个 `livetranslate` 适配器即可支持"翻译模式"，设备端架构零改动。

## 3. 可独立部署的开源模型

### 3.1 端到端开源语音对话（S2S）

| 模型 | 规模 | 特点 | 许可 |
|---|---|---|---|
| LLaMA-Omni2 | **0.5B/1.5B**/3B/7B/14B | 最小流式 S2S，基于 Qwen2.5 | Apache-2.0 |
| Qwen2.5-Omni-3B/7B | 3B/7B | thinker-talker 流式语音 | Apache-2.0 |
| Qwen3-Omni-30B-A3B-Instruct | MoE 30B（激活 3B） | 质量更高，4bit 约需 17–20GB 内存 | Apache-2.0 |
| Step-Audio 2 mini | 8B | 端到端语音对话+副语言 | Apache-2.0 |
| MiniCPM-o 2.6 | 8B | 全模态流式，llama.cpp/端侧生态好 | 以仓库为准 |
| GLM-4-Voice / Kimi-Audio | 9B/7B | 端到端语音 | 各自许可，商用需核对 |
| Moshi（Kyutai） | 7B | 真全双工（英/法），Mimi codec | CC-BY-4.0 |
| Freeze-Omni / Megrez-3B-Omni / VITA-1.5 | 3–7B | 低延迟 S2S / 全模态 | 以仓库为准 |

### 3.2 专用开源同传（S2ST）

- **Meta SeamlessStreaming / SeamlessM4T v2**（~2.3B）：流式语音到语音翻译，~1–2s 时延，约百种语言。
  **⚠️ CC-BY-NC 4.0 非商业许可**：个人自用可以；**给公司同事用的工具属于商用场景，不可用**（除非取得 Meta 商业授权）。
- StreamSpeech 等学术方案：研究用途，工程化成本高。

### 3.3 轻量级联（商用友好、最可控）

```
流式 ASR：Whisper-small(MIT) / SenseVoice-Small / FunASR-Paraformer（数百 MB，CPU 可跑）
   ↓
翻译 LLM：Qwen3-0.6B/1.7B/4B（Apache-2.0）
   ↓
流式 TTS：CosyVoice2-0.5B（Apache-2.0，支持音色克隆）/ Kokoro-82M / MeloTTS（CPU 实时）
```

- 全 Apache/MIT 系，**公司内商用无障碍**。
- 单张消费级 GPU 或纯 CPU（量化小模型）可跑；时延约 2–3s；打断/话轮需自建。
- 部署形态：sherpa-onnx / vLLM / llama.cpp / MLX 起 WebSocket 服务，Gateway 适配器指向本地端点即可。

## 4. 部署现实账（成本视角）

- **ESP32 跑不了**上述任何模型（0.5B 也需数百 MB；S3 仅 8MB PSRAM）。"本地部署"= 本地小服务器，设备仍走 WiFi 推流。
- 3B–8B 端到端模型 4bit 量化约需 3–6GB 显存/统一内存：二手 RTX 3060 12G（≈¥1500–2000）或 16GB+ Apple Silicon（MLX/llama.cpp）。
- 消费级硬件首响约 1–2s（端到端）/ 2–3s（级联）；云端专用同传标称 2.3s——**自部署的收益是隐私/离线/规模化零边际成本，不是延迟**。
- Mac mini（**M4 16GB，已确认**）可行性：
  - **Gateway/xiaozhi-server**：轻松承载（本项目轻量 Gateway 纯 Python，~100–200MB）。
  - **本地级联（ASR+小 LLM+TTS）**：可行。Qwen3-4B/8B-4bit（MLX/LM Studio）+ sherpa-onnx 流式 ASR + 轻量 TTS；首响估 1.2–2.2s（待实测）。
  - **本地端到端 Omni（MiniCPM-o int4 / Qwen2.5-Omni-3B）**：可实验，首响预计 1.5–3s，音质/拟人度低于云端 Realtime，**体验待实测，不作承诺**。
  - 内存账：系统 ~4–5GB + Gateway 0.2 + ASR 0.5 + LLM 4B-4bit ~3 + TTS ~1 ≈ 9GB，16GB 有余量；GPU wired 上限默认 ~10.7GB，模型总占用控制在 ~9GB 内；30B-A3B 级放不下。

## 5. 若未来启动"公司同传工具"

1. 商用合规：**避开 CC-BY-NC**（Seamless 系）；选 Apache 系级联或云端 API。
2. 最快路径：云端 LiveTranslate API（声音复刻是亮点）+ 本文 §2 计费做预算。
3. 数据敏感（会议内容不出内网）→ 本地级联（§3.3）部署在内网服务器，Gateway 架构直接复用。
4. 公司场景还需考虑：多路并发（会议室数）、字幕投屏、术语热词、录音合规告知。
