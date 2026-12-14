# 云端模型与计费结论（2026-12-14 确认）

> 本文记录 2026-12-14 调研百炼（阿里云 Model Studio）得出的模型类别、计费、免费额度和 Token Plan 结论，以及 Gateway 的定位。
> 价格和规则以 2026-12-14 官方文档为准，链接附在每节末尾；费用估算是按文档公式算的，不是实测。
>
> **当前状态（2026-12-14）**：百炼/火山语音 Key 均未申请；主线先用 ¥78.5 面包板套件 + mini 本地模式验证真机，云端 A/B（P0）待 Key。硬件见 `docs/hardware-procurement.md` §10。

## 1. Gateway 的角色（为什么设备不直连云端）

ESP32 只是"耳朵和嘴"：麦克风、喇叭、WiFi、按键，跑不了大模型。Gateway（或官方 xiaozhi-server）是设备和云端大模型之间的中间层，做四件事：

1. **协议转换**：设备说小智协议（OTA 握手、hello、Opus 二进制帧、tts start/stop、abort）；云端 Realtime API 说自己的协议（WebSocket 事件 + PCM）。本仓库 `gateway/session.py`、`opus_codec.py`、`ws_protocol.py` 负责转码和翻译。
2. **保管 API Key**：固件可被读出，Key 烧进固件等于任何拿到设备的人都能盗刷。设备只认 Gateway，Key 只存在 mini 上。
3. **管会话和规矩**：人设、记忆、儿童内容护栏、用量计量和日预算熔断（`usage.py` 的 `DAILY_BUDGET_CNY`）。
4. **换模型不动固件**：`PROVIDER=local/doubao/qwen` 切换即可。

技术上也可能自己写固件直连云端 WebSocket，但代价是 Key 泄露、换模型要重刷固件、上面那些能力全要在设备上重做。

## 2. 百炼的语音相关模型

| 类型 | 代表模型 | 做什么 | 计费 |
|---|---|---|---|
| 端到端实时语音 | `qwen3.8-omni-flash-realtime`（Gateway 默认） | 音频进，音频 + 文字出 | 输入音频 6、输出音频 12、文本 1.5 / 4.5 元/百万 Token |
| 实时语音对话 | `qwen-audio-3.1-realtime-flash` | 同上，不带图像/视频 | 同上 |
| 实时语音对话 | `qwen-audio-3.1-realtime-plus` | 同上 | 5 / 40 / 40 / 150 元/百万 Token |
| 专用 ASR | `qwen3-asr-flash-realtime` | 听写 | 0.00033 元/秒 |
| 专用 TTS | `qwen3-tts-flash-realtime`、CosyVoice | 朗读 | 1 元/万字符 |
| 文本模型 | `qwen3.8-flash` | 文字进文字出 | 0.8 / 2.7 元/百万 Token |

说明：

- 价格表里"输出文本"和"输出音频"是同一句话的两种形态：音频给喇叭，文字是同一句话的文本，给字幕、日志、屏幕用。
- `qwen3.8-omni-flash-realtime` 两者分别计费（音频 12 + 文本 4.5）；Qwen3.5-Omni-Realtime 系列只收音频的钱。
- 本项目用音频 + 文字都要。`gateway/providers/qwen.py` 已设 `"modalities": ["text", "audio"]`。

**端到端相对"ASR + 文本模型 + TTS"三段拼接的优势**：听得懂语气、情绪、笑声和停顿，回答也带感情；一条链路延迟低，适合打断；架构简单。**代价**：贵，长会话成本累积快；内容安全不好在中间插审核。三段拼接约 ¥0.03–0.05/分钟且不随会话变长而上涨，但语气平、延迟高。

来源：[模型价格](https://help.aliyun.com/zh/model-studio/model-pricing)、[Realtime 计费](https://help.aliyun.com/zh/model-studio/realtime)。

## 3. Token 怎么算，聊天要花多少

音频换算（Qwen3.8 / 3.5 Omni Realtime）：输入每秒 7 Token，输出每秒 12.5 Token。多轮对话时每一轮都把历史音频重新算作输入，会话越长越贵。

按"孩子说 4 秒、AI 答 6 秒"一轮估算：

| 会话 | Token | 费用 |
|---|---|---|
| 15 轮（约 2.5 分钟） | 约 9,300 | 约 ¥0.06 |
| 30 轮（约 5 分钟） | 约 34,000 | 约 ¥0.22 |

- 100 万 Token 大约够 2.5–4.5 小时有效聊天。
- 每天聊 30 分钟：免费额度能撑 1–2 个月，之后按量约 ¥20–40/月。
- 这是估算，真数看 `logs/usage.jsonl` 的分模态 token。长会话要靠定期摘要或截断上下文控成本。

和编程 harness 不是一个量级：harness 每轮把整个代码库上下文（几万到几十万 token）重新送进去，一次会话几百万 token；语音聊天每轮只有几十到几百 token。

## 4. 新人免费额度

- 首次开通百炼自动发放，有效期 90 天，仅华北2（北京）地域，需实名认证。
- 每个模型独立、通常 100 万 Token，不互通。
- 用完自动转按量付费。建议在控制台开启"免费额度用完即停"。

| 模型 | 免费额度 |
|---|---|
| `qwen3.8-omni-flash-realtime` | 100 万 Token |
| `qwen-audio-3.1-realtime-flash` / `plus` | 各 100 万 Token |
| `qwen3.5-omni-plus-realtime` | 100 万 Token |
| `qwen3.5-omni-flash-realtime` | 无 |
| `qwen3-asr-flash-realtime` | 36,000 秒（10 小时） |
| `qwen3-tts-flash-realtime` | 1 万字符 |

来源：[新人免费额度](https://help.aliyun.com/zh/model-studio/new-free-quota)。

## 5. Token Plan 和节省计划：现在不用买

**云端模式不需要买 Token Plan**，走按量付费：通用 API Key（`sk-` 开头）+ 账户余额，先扣免费额度，用完自动转按量，没有月费。

Token Plan 是另一套：

- 订阅制，Lite 39 / Essential 79 / Standard 139 / Pro 312 元/月，对应 20,000 / 45,000 / 80,000 / 200,000 Credits；新用户有限时价。
- 主要面向编程工具（Claude Code、Codex、Qwen Code 等）。
- 和免费额度、资源包、节省计划、账户余额相互独立，用专属 Key（`sk-sp-` 开头）。
- 个人版支持的实时语音对话模型只有 `qwen-audio-3.0-realtime-plus`，**不含** `qwen3.8-omni-flash-realtime`。
- 文档没有给语音模型的 Credits 折算表，单价无法直接比较，以控制台"用量分析"为准。

节省计划对聊天场景基本没有优惠：

- 大语言模型推理节省计划明确不含 qwen3.8-omni-flash-realtime 和 qwen3.5-omni-realtime 系列。
- 千问语音模型节省计划只覆盖 ASR/TTS，最高 8 折。
- AI 通用型节省计划 1000 元起，不适合这个量。

来源：[Token Plan 概览](https://help.aliyun.com/zh/model-studio/token-plan-overview)、[个人版](https://help.aliyun.com/zh/model-studio/token-plan-personal-overview)、[用量与额度](https://help.aliyun.com/zh/model-studio/token-plan-usage-quota)、[节省计划](https://help.aliyun.com/zh/model-studio/savings-plan-and-resource-package)。

## 6. 豆包

- 语音 0.2 元/分钟，视频 0.4 元/分钟（2026-12-13 核实，见 `gateway/usage.py`）。
- 需要火山引擎**语音技术**控制台的 Key（X-Api-Key，开通"端到端实时音视频通话"），不是方舟 LLM Key。
- 用户 2026-12-13 反馈：想要豆包默认音色（vv），觉得本地模型不如豆包聪明善聊。音色 ID `zh_female_vv_jupiter_bigtts` 来自文档，未在线验证。

## 7. 风险控制与待办

- 控制台开启"免费额度用完即停"，防止意外扣费。
- Gateway 侧 `DAILY_BUDGET_CNY=10` + `BUDGET_ENFORCE=true` 兜底：doubao/qwen 超预算时新设备会话返回 402，重启后从 `usage.jsonl` 恢复当天累计；local/mock 不受影响。
- 并发注意：当前是“检查后放行”，多个 Session 同时通过时可能略超预算；个人自用可接受，公网多用户前需原子预留/并发额度控制。
- 运行时故障切换：`PROVIDER_FALLBACK=qwen` 或 `local`；触发后 vendor session 新建，业务上下文靠 `session_store` 摘要恢复。
- **待办（用户 2026-12-13 要求提醒）**：申请百炼 API Key。开通即送 `qwen3.8-omni-flash-realtime` 的 100 万 Token，填进 mini 的 `.env`，`PROVIDER=qwen` 即可和本地模式同页 A/B。
- 豆包 Key 同样待申请。
- 儿童内容安全目前只有提示词级（`LOCAL_CHILD_MODE`），没有云端审核护栏。
