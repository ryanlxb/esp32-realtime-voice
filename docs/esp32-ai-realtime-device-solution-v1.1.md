# ESP32 实时 AI 语音/视频对话设备 —— 可行性论证与端到端技术方案

> **已归档（历史版本）**：本文已被 `docs/esp32-ai-realtime-device-solution-v1.2.1.md` 取代，仅作历史参考；当前硬件路线见 `docs/hardware-procurement.md`。
>
> **版本：v1.1（合并修订版）** ｜ 编制日期：2026-12-13 ｜ 适用对象：个人开发者 / 小团队
> 本版在 v1.0 独立调研基础上，合并外部 GPT 调研中经二次验证的增量，并修正了双方费用估算中的低估项（修订记录见附录 B）。
> **时效性声明**：API 价格、模型版本、并发与 session 限制均于 2026-12-13 对照官方文档核实，实际以官网 / 控制台为准；标注"外部调研引用"的硬件参考价与服务器配置下单 / 部署前请复核；延迟与内存预算为工程设计值（非厂商 SLA），验收以实测为准。

---

## 0. 可行性结论（先行）

| 目标 | 结论 | 边界条件 |
|---|---|---|
| **实时语音对话（App"打电话"级）** | **可行，可达 App 级**。ESP32-S3（8MB PSRAM）+ 国内端到端 Realtime API：首响 P50 ≤1.0s（调优后）、打断 ≤300ms、全双工、离线唤醒 | 良好 WiFi（上行 ≥1Mbps）；AEC 参考信号（优先选带 codec 回采的官方音频板）；**VAD 尾静音需调优**（Qwen 官方示例默认 800–900ms，不调优达不到 1s 目标） |
| **视频对话（加分项）** | **有条件可行**。国内 Realtime API 的"视频"本质是 **≤2FPS 抽帧视觉理解**（豆包硬上限 2FPS、Qwen 建议 1 张/秒、GLM 按帧上传），非 30fps 视频流。S3 + OV5640 可满足豆包官方推荐档（720p JPEG q75 @2FPS，上行 ≈1.8Mbps），达到"豆包 App 视频通话"同级体验 | 30fps 双向视频电话 / 数字人形象**不做**（升级路径：RK3566/RK3588 Linux SBC 或 Android）；P4 的 H.264 硬编（1080p@30，无硬解）当前无 API 承接，价值在摄像头/大屏/多麦/本地 UI |
| **成本（30 分钟/天）** | 硬件一次性 ¥80–650（DIY 至官方板）；API 月成本：**豆包语音 ¥180 封顶（可预测）；Qwen 语音 ¥60–220（轮次敏感，须实测校准）**；视频豆包 ¥0.4/分钟封顶、Qwen 依赖帧策略；服务器 ¥0–100/月 | v1.0 与外部调研的 Qwen 估算（¥45 / ¥15.9 每月）均低估了历史上下文重复计费，本版已修正，见 §3.4 |
| **模型决策** | **双轨 A/B，不预设首选**：Qwen3.8-Omni-Flash-Realtime 与豆包 Seed-Realtime-1.0 同语料同网络压测（延迟三点打点 + response.done usage 真实账单），按 §3.5 决策规则定主备；适配层两家都留 | 第 1 周可零成本验证：PC 端压测 + xiaozhi 官方固件接 xiaozhi.me（个人免费 Qwen 实时） |
| **工程落地** | **4–12 周达验收**。固件复用 xiaozhi-esp32（MIT，34.5k stars，138 板型/171 变体，**要求 ESP-IDF v6.0.1+**）；中继复用 xiaozhi-server 需**自研 Realtime 适配器（约 1–2 周）+ 安全加固**（其 README 明确警示勿直接用于生产） | 详见 §6.5、§7 |

**一句话决策**：首板买 **ESP32-S3-Korvo-2**（官方参考价 ¥329，双麦 + codec，AEC 最稳）或 BOX-3（¥349，带屏带壳）；第 1 周 PC 端 A/B 压测豆包与 Qwen 定主备；固件 fork xiaozhi，中继自建并持有全部密钥；视频默认关闭、按需开启，优先走豆包 720p@2FPS 档位。

---

## 1. 芯片能力对比与可行性边界

### 1.1 芯片选型对比

| 维度 | ESP32（经典） | **ESP32-S3（主力）** | ESP32-S31（2026 新品，观察） | ESP32-P4（高端视频/屏） |
|---|---|---|---|---|
| CPU | 双核 LX6 @240MHz | 双核 LX7 @240MHz（向量指令） | 双核 RISC-V @320MHz（单核 128-bit SIMD） | 双核 RISC-V @400MHz + LP 核 40MHz |
| 片内 SRAM | 520KB | 512KB | 512KB | 768KB + 8KB TCM |
| PSRAM | WROVER 4/8MB（Quad） | **8MB Octal（N16R8：16MB Flash + 8MB PSRAM）** | 16MB DDR @250MHz（N16R16V 模组参考价 $6.2） | 16/32MB（Hex） |
| 无线 | WiFi4 + BT/BLE4.2 | WiFi4 + BLE5（仅 2.4G） | **WiFi6 + BT5.4（LE Audio/LC3）+ BT Classic + 802.15.4 + 千兆以太网 MAC** | **无内置无线**，需 C5/C6 协处理器（SDIO） |
| 摄像头 | 无专用接口 | DVP 8/16-bit（OV2640/OV5640） | DVP 8–16-bit + **硬件 JPEG codec** | MIPI-CSI（ISP）/并口，最高 1080p |
| 视频编码 | 无 | **无硬件 JPEG/H.264 编码**；JPEG 由摄像头传感器直接输出 | 硬件 JPEG | **H.264 硬编 1080p@30fps（无硬解）** + PPA/2D-DMA |
| 显示 | 无专用接口 | SPI/i80/RGB LCD | RGB/I8080 + PPA | MIPI-DSI 1080p + 并口 |
| 音频 | I2S×2 | I2S×2（PDM/TDM） | 双 I2S + BT 音频硬件同步 | I2S（TDM/PDM），多麦友好 |
| 安全 | 基础 | Secure Boot / Flash 加密 | **TEE + PUF + TRNG + Flash/PSRAM 加密** | Secure Boot / 加密 |
| xiaozhi 支持 | 支持（受限） | **支持，板型生态最全** | 支持（需 IDF 6.1） | 支持 Rev1/Rev3（ESP-SR 2.4.7） |
| 定位 | 仅复用旧板 | **语音 MVP 与抽帧视频最优性价比** | 下一代单芯片甜点，生态较新 | 大屏/高质量摄像头/多麦本地交互；AI 视频帧率受 API 限制，算力冗余 |

### 1.2 可达 / 受限 / 不做场景

| 场景 | 判定 | 说明 |
|---|---|---|
| 全双工语音 + 自然打断（良好 WiFi） | ✅ App 级 | S3 足够：Opus/PCM + ESP-SR AFE（AEC/NS/VAD/AGC）+ WSS |
| 首响 P50 ≤1s | ✅ 调优后可达 | 需把 VAD 尾静音从默认 800–900ms 调到 500–600ms 或用 semantic_vad（§5） |
| 720p@2FPS 抽帧视频理解 | ✅ S3 可达 | 恰好满足豆包官方推荐档；上行 ≈1.8–2.5Mbps，S3 WiFi 实测上行通常 5–15Mbps |
| 弱网（上行 <1Mbps）语音 | ⚠️ 降级可达 | Opus 低码率 + 扩大抖动缓冲 + 必要时半双工；视频先降帧/停传 |
| 30fps 双向视频电话 / 实时数字人 | ❌ 不做 | 无国内 Realtime API 承接；如需升级 → RK3566/RK3588 Linux SBC 或 Android 承担媒体栈，ESP32 退为外设控制 |
| 电池供电 + 摄像头常开 | ❌ 不建议 | 功耗高；视频按需开启（§2.2），USB 常供电 |
| 设备端 LLM/ASR/TTS 大模型推理、自研大模型 | ❌ 不做 | 算力/内存差数量级；端侧只做唤醒词/命令词/VAD/AEC |

---

## 2. 需求拆解与功能边界

### 2.1 MVP（必须实现）

1. **离线唤醒词**：ESP-SR WakeNet，可自定义（xiaozhi 资产生成器）；或物理通话键直接起会话。
2. **全双工语音**：16kHz 音频流式上行、边收边播；服务端 VAD 断句（Qwen 推荐 semantic_vad）。
3. **自然打断**：本地 VAD ≤50ms duck/静音 + `response.cancel` + **收到 `response.canceled` 立即清空播放缓冲**（豆包协议硬性要求）。
4. **AEC**：参考信号来自播放链路（codec 回采或软件参考）；杜绝自激与"自己打断自己"。
5. **配网与鉴权**：SoftAP/BluFi；设备 token 激活绑定、可吊销；全链路 TLS。
6. **断线重连**：心跳 15–30s，指数退避 ≤3s，会话 id 接续。
7. **物理静音键**：静音时发协议保活事件（豆包 `input_audio_mute.commit` / 恢复 `input_audio_unmute.commit`），防服务端超时。
8. **OTA**：HTTPS + 签名 + 双分区回滚。

### 2.2 进阶

- **视频按需开启（默认策略）**：平时摄像头关闭；用户说"看看我手上这个"/按键触发 → 开启 720p JPEG ≤2FPS（豆包）或 480p+compact 1FPS（Qwen）；视觉问答结束即停传。帧间差异检测动态降帧（静止 0.5–1FPS，运动回 2FPS）；弱网先保音频。
- **表情屏**：LVGL 9 + SPI LCD（xiaozhi 内置 emoji 表情体系）。
- **模型增强按需开启**：FC / MCP 设备控制、联网搜索（豆包 Custom 版比 Global 快约 350ms）、热词、方言、唱歌、音色复刻。
- **中继能力**：多供应商切换、**usage 计量看板 + 日/月限额告警**、延迟打点、**会话定期摘要重建**（控成本 + 绕上下文上限）、说话人识别（3D-Speaker）。
- **Realtime 与 Agent 业务分离**：Realtime 模型负责听懂与自然应答；任务执行经 FC/MCP 交给服务端 Agent，**工具授权与业务调用全部放服务端**。

### 2.3 明确不做

30fps 视频流上行；设备端大模型推理/自研模型；S3 上完整 WebRTC 栈；电池常开摄像头；多设备 Mesh；云端长期密钥写入量产固件。

---

## 3. 国内模型选型与订阅建议

### 3.1 路线对比：端到端 Realtime vs 级联

| 维度 | 端到端 Realtime（主路径） | 级联 ASR+LLM+TTS（兜底） |
|---|---|---|
| 首响 | ≈0.7–1.5s（调优后） | ≈1.2–2.5s |
| 打断/全双工 | 服务端托管，设备只需清缓冲 | 需自建客户端 VAD + 取消 TTS + 中止 LLM 流 |
| 拟人度 | 高（保留语气/情绪/副语言） | 中（文本中转丢失副语言） |
| 成本 | ¥0.07–0.65/分钟量级 | ≈¥0.02–0.04/分钟 |
| 可控性 | 音色/人设受平台约束 | 每环节可换供应商、可定制 |

### 3.2 端到端方案对比（2026-12-13 核实）

| 方案 | 协议 / 音频 | 视频 | 打断 / VAD | 上下文 / 会话限制 | 并发 | 计费 | 定位 |
|---|---|---|---|---|---|---|---|
| **豆包 Doubao-Seed-Realtime-1.0**（火山） | WSS `openspeech.bytedance.com/api/v3/realtime`，`X-Api-Key`，model=`1.3.0.0`；JSON 文本帧 + Base64；入 PCM16k/speech_opus（**20ms/640B 严格实时节奏**），出 pcm_s16le/ogg_opus @24k | **≤2FPS 硬上限**（超帧网关丢弃、**不按帧计费**）；官方推荐 720p q75、单帧 ≤100KB；`input_image_buffer.append` 与音频同 WS 并行 | 全双工 Seeduplex 3.0 底座；`response.cancel`；状态机仅认 response.created/canceled/done，**勿用 ASR 事件驱动播放** | instructions+历史+FC 合计 **64K tokens**；`session.id` 接续历史 | **默认 5**（可购叠加包） | **语音 ¥0.2/分钟；视频 ¥0.4/分钟（含语音）**；>0.5fps 按通话时长计视频费，≤0.5fps 每帧折算 2 秒；资源包 100 分钟 ¥19.6、5 万分钟 ¥0.192/分钟；**视频按 1:2 抵扣资源包** | **体验/视频/预算可预测首选** |
| **Qwen3.8-Omni-Flash-Realtime**（百炼） | **WS / WebRTC / AOQ 三协议**；ESP32 用 WSS：`wss://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime?model=…`，Bearer Key；入 PCM16k（1/2/4 声道），出 PCM24k | 图像 JPG，建议 480p/720p（≤1080p）、**1 张/秒**；`input_image_buffer.append`（**之前必须至少发过一次音频 append**），随音频 commit 提交；compact 聚合 token 降至 1/4 | **semantic_vad / semantic_vad_ec**（3.8 专属，过滤附和声；_ec 更易打断）；server_vad 示例 silence 800–900ms 可调 | **单会话 ≤120 分钟**（到期断连）；上下文保留上限：**音频 100 轮/600 秒、视频 50 轮/240 秒**（超限自动丢更早历史）；输入 token 上限 196608 自动截断 | QPM 60、**WS 并发 100** | 音频入 **¥6/M**（7 token/秒）、音频出 **¥12/M**（12.5 token/秒）、文本出 ¥4.5/M、文本/图片/视频入 ¥1.5/M（32×32px=1 token，4–1280/图）；**历史全模态逐轮重复计费** | **成本/生态备选**（低轮次场景显著便宜；高轮次趋近豆包，见 §3.4） |
| **GLM-Realtime-Flash / Air**（智谱） | WSS `open.bigmodel.cn/api/paas/v4/realtime`，JWT/API Key；入 pcm/wav 16k/24k 单声道 16bit（≤50QPS，建议 100ms/帧），出 pcm24k | `chat_mode=video_passive/video`，`append_video_frame` base64 JPG；video 模式 commit 前须 ≥1 帧 | server_vad（打断全托管）/ client_vad | 语音 8K（约 20 轮）/视频 32K；**通话记忆 2 分钟** | V0=5 | **Flash：音频 ¥0.18/分钟、视频 ¥1.2/分钟；Air：¥0.3 / ¥2.1** | 第三备选（短会话陪伴）；视频单价高 |
| **StepAudio 3 Realtime**（阶跃） | WS Realtime；内置 ASR/VAD/上下文 | 语音为主 | **全双工 + 附和识别 + 话权协调**、边想边说、自适应推理 | 见官网速率限制页 | 见官网 | **¥0.65/会话分钟**（双方说话均计时，不足 1 秒按 1 秒；2026-11-23 起计费） | 体验备选（预算充足追求极致全双工） |
| 豆包旧版 O2.0/SC2.0 | 同族 WS；12K 上下文 | 无 | 支持 | — | — | token：音频入 ¥80/M、出 ¥300/M、缓存入 ¥5/M | 官方已收敛至 Seed 系列，新设计不用 |
| MiniMax / 讯飞 | 本次未核实到公开 Realtime API 细节，以官网为准 | — | — | — | — | — | 讯飞可作级联备选（实时转写+星火+超拟人 TTS） |

> Qwen WebRTC（UDP 音频、内置 AEC/NS、仅 VAD 划轮次）面向浏览器；AOQ（媒体/事件分轨、弱网优化）SDK 覆盖 iOS/Android/桌面/Linux，**无 ESP32**。故 ESP32 仍统一 WSS。

### 3.3 级联兜底组件价格（百炼，2026-12-13 核实）

| 环节 | 模型 | 价格 |
|---|---|---|
| 实时 ASR | paraformer-realtime-v2 | ¥0.00024/秒（fun-asr-realtime / qwen3-asr-flash-realtime ¥0.00033/秒） |
| LLM | qwen-flash-character（示例） | 入 ¥0.25/M、出 ¥1.5/M tokens |
| TTS | cosyvoice-v3.5-flash | ¥0.8/万字符（v3-flash ¥1、v2 ¥2、v3.5-plus ¥1.5） |
| 豆包侧对照 | 流式 ASR 2.0 / TTS 3.0 | ¥1/小时 / ¥1.5/万字符（1 汉字=2 字符） |

**xiaozhi-server 现成配置（README 核实）**：入门全免费 = FunASR(本地) + glm-4-flash + EdgeTTS；流式配置 = 讯飞流式 ASR + qwen-flash + 火山流式 TTS。两者均为级联链路，**不等价于端到端全双工**，仅作零成本体验与故障兜底。

### 3.4 月成本模型（v1.1 修正版）

**统一假设**：每天 30 分钟有效对话 = 900 分钟/月；每分钟用户说约 25s、AI 说约 35s；视频场景每天 10 分钟。

**豆包（按分钟，可预测）**：

| 场景 | 月成本 |
|---|---|
| 纯语音 900 分钟 | **¥180 封顶** |
| 语音 600 + 视频 300 分钟 | ¥240 |
| 全视频 900 分钟 | ¥360 |

**Qwen（按 token，轮次敏感）**——官方规则：*每轮生成时，上下文内全部历史（含 AI 输出音频、图片、文本）重新计为输入 token*。上下文音频上限 600s ≈ 4200 token，加系统/转写文本约 1000–2500 token：

| 说话节奏 / 会话形态 | 每响应输入（稳态） | 折算 | 月成本 |
|---|---|---|---|
| 2 轮/分钟（长句慢聊） | ≈5500 token | ≈¥0.07/分钟 | **≈¥60–70** |
| 4–6 轮/分钟（自然闲聊） | ≈6000–6700 token | ≈¥0.15–0.24/分钟 | **≈¥130–220** |
| 短会话 ≤5 分钟（上下文未触顶） | ≈1800–2500 token | ≈¥0.07–0.10/分钟 | ≈¥60–90 |
| 中继每 10 分钟文本摘要重建会话 | 上下文音频清零重来 | 可压至 ≈¥0.05–0.09/分钟 | ≈¥45–80（牺牲逐字音频上下文） |

> **修正说明**：v1.0 的 ¥45/月（假设平均上下文仅 60s 音频）与外部调研的 ¥15.9/月（疑似漏算 AI 输出音频的历史重复计费）均偏乐观。**Qwen 并非无条件比豆包便宜：高频多轮场景两者趋同，豆包 ¥180 封顶反而更可预测。** 最终必须以真实对话样本的 `response.done.usage` 账单校准。

**视频成本对比（关键差异）**：

| 方案 | 规则 | 连续视频 300 分钟/月 |
|---|---|---|
| 豆包视频 | ¥0.4/分钟封顶，**帧不单独计费** | **¥120，可预测** |
| Qwen 720p@1FPS 常开 | 帧 ≈900 token（compact ≈225）；视频上下文上限 240s → 触顶后每响应输入含至多 ≈5.4 万图像 token（compact），仅图像历史 ≈¥0.08/响应 | ≈¥0.3–0.45+/分钟 → **¥90–135+，可能反超豆包** |
| Qwen 480p + compact + 按需开启 | 帧 ≈300 token（compact ≈75）；视觉会话短、占空比低 | ≈¥0.05–0.15/分钟均摊 → **¥15–45，最省但需策略** |

**其他**：级联兜底 ≈¥20–40/月；中继服务器 ¥0–100/月（家用旧机 ¥0；轻量云 2C2G ≈¥40–60、2C4G ≈¥60–100，外部调研引用部署文档：最简全 API 2C2G / 全模块全 API 2C4G / 本地 FunASR 4C8G）；硬件一次性见 §6。

**费用控制机制（中继必做）**：从每次 `response.done.usage` 采集音频/文本/图像 token 与会话时长 → 按设备日/月统计 → 模型间成本对比 → 预算告警与熔断限额；百炼开启"免费额度用完即停"（新人通常 100 万 token/模型、90 天、仅实时推理；qwen3.5-omni-flash-realtime 在列，qwen3.8 以控制台为准）；豆包先购 100 分钟 ¥19.6 资源包验证，**用量实测稳定前不买大资源包**。

### 3.5 选型结论与订阅建议

- **双轨 A/B 定主备**（第 1 周 PC 端执行，方法见 §5.4）：同网络、同语料、同麦克风，分别跑 Qwen3.8 与豆包 Seed-Realtime，采集首响 P50/P95、打断成功率、拟人度主观分、**usage 真实账单**。
- **决策规则**：体验/拟人度/视频/预算可预测优先 → **豆包**；低轮次语音、成本敏感、百炼生态（FC+MCP+级联一站式）→ **Qwen**；两家适配器都保留，中继可随时切换。GLM-Flash 作第三备选（短会话陪伴），StepAudio3 作体验对照（预算充足时）。
- **订阅形态**：均为**按量后付费 + 预付费资源包**，无必须购买的月费订阅；个人实名即可开通；消费者 App 会员 ≠ API 额度。

---

## 4. 系统架构设计

### 4.1 协议与媒体格式

| 链路 | 协议 | 说明 |
|---|---|---|
| 设备 ↔ 中继 | **WSS**（xiaozhi WebSocket 协议，Opus 二进制帧）；弱网 IoT 可选 xiaozhi MQTT+UDP | 复用 xiaozhi 成熟实现 |
| 中继 ↔ 云端 | **WSS + JSON 文本帧 + Base64 音频** | 豆包/Qwen/GLM 一致范式；中继做 Opus↔PCM、16k↔24k、帧节奏适配 |
| 视频帧 | 与音频同一条 WS 的独立事件（JPEG Base64） | 豆包 `input_image_buffer.append`；Qwen 随音频 commit（**须先发过音频**）；GLM `append_video_frame` |
| 不选 WebRTC/AOQ（设备侧） | — | Qwen 虽提供 WebRTC/AOQ，但 AOQ SDK 无 ESP32、WebRTC 栈对 S3 过重；火山 RTC SDK 面向 Android/iOS/Linux |

**按供应商适配的帧节奏（中继踩坑点）**：

| 供应商 | 上行帧长 | 约束 |
|---|---|---|
| 豆包 | **20ms/640B，严格实时 pacing** | 过快过慢都触发服务端错误；**禁止积压补发**；静音须发保活事件 |
| Qwen | ≈100ms/3200B（官方示例） | 图像事件前须已有音频事件 |
| GLM | 建议 100ms/帧 | 音频发送 ≤50QPS |

**播放状态机**：只认 `response.created/canceled/done`（LISTENING/SPEAKING）；**收到 canceled 必须立即清空播放缓冲**；ASR 转写事件仅作字幕。下行统一请求 **pcm_s16le@24k**，免设备端 OGG 解封装，I2S 直出或重采样。

### 4.2 三种部署形态

| 形态 | 链路 | 优点 | 缺点 | 适用 |
|---|---|---|---|---|
| A 官方托管 | 设备 → xiaozhi.me → Qwen 实时 | 零服务器、个人免费、刷机即用 | 配额/功能受限、数据过第三方 | 第 1 周基线 |
| **B 自建中继（推荐）** | 设备 → 中继 → 厂商 Realtime | 密钥不落设备、计量限额、多厂商切换、协议隔离、延迟打点 | 需常开服务器 + 适配器开发 + 安全加固 | **目标形态** |
| C 设备直连 | 设备 → 厂商 WSS | 链路最短 | 云 Key 存设备（物理提取仍可泄露）、无计费护栏 | 个人单台自用 |

### 4.3 架构图（形态 B）

```mermaid
flowchart LR
  subgraph DEV["ESP32-S3 设备端（xiaozhi 固件 / ESP-IDF 6.1）"]
    MIC["I2S 麦克风（双麦优先）"] --> AFE["ESP-SR AFE：AEC/NS/VAD/AGC"]
    WAKE["WakeNet 离线唤醒词"] --> SM
    AFE --> ENC["Opus 编码 / PCM16k 分帧"]
    ENC --> WSC["WSS 客户端 + 设备 token"]
    CAM["OV5640 摄像头（默认关闭）"] -->|"语音/按键按需开启"| FS["帧调度：帧间差异检测 动态降帧 ≤2FPS"] --> WSC
    WSC --> JB["自适应抖动缓冲 60–120ms"]
    JB --> DEC["Opus 解码 / PCM24k"] --> SPK["I2S 功放 + 扬声器"]
    DEC -. "播放参考信号" .-> AFE
    SM["会话状态机 LISTENING/SPEAKING"] --> WSC
    KEY["静音/音量/通话键"] --> SM
    UI["LVGL 表情屏 / 状态灯"] --- SM
  end

  WSC <-->|"WSS：Opus 二进制帧 + 控制事件"| RELAY

  subgraph RELAY["自建中继（xiaozhi-server fork + Realtime 适配器，或轻量 Go/asyncio）"]
    AUTH["设备鉴权 / 会话管理 / 120分钟重建 / 历史摘要"] --> ADAPT["协议适配：Opus↔PCM/JSON、16k↔24k 重采样、按供应商 pacing"]
    ADAPT --> GUARD["usage 计量（response.done）/ 日月限额 / 告警熔断 / 并发队列 / 静音保活"]
    GUARD --> ROUTE["供应商路由与故障切换"]
    OBS["延迟三点打点 / 日志脱敏 / 看板"] --- ROUTE
    OTAS["OTA 与配置下发"] --- AUTH
    SEC["安全加固：TLS/鉴权/隔离/渗透自查（开源服务端勿直接生产）"] --- AUTH
  end

  ROUTE <-->|"WSS + X-Api-Key"| DB["豆包 Seed-Realtime-1.0 语音0.2/分钟 视频0.4/分钟"]
  ROUTE <-->|"WSS + Bearer Key"| QW["Qwen3.8-Omni-Flash-Realtime"]
  ROUTE <-->|"WSS + API Key"| GLM["GLM-Realtime-Flash（第三备选）"]
  ROUTE -.->|"Realtime 故障降级"| CAS["级联：paraformer-realtime-v2 → qwen-flash → cosyvoice-v3.5-flash"]
  ROUTE -.->|"FC / MCP（授权在服务端）"| AGENT["业务 Agent / 工具 / 数据源"]
  KEYS["API Key：环境变量 / KMS，永不入固件与仓库"] --> ROUTE
```

### 4.4 一轮对话 + 打断时序

```mermaid
sequenceDiagram
  participant U as 用户
  participant D as ESP32 设备
  participant R as 中继
  participant C as 云端 Realtime API
  U->>D: 唤醒词/通话键，开始说话
  D->>R: Opus/PCM 帧持续上行（严格实时节奏）
  R->>C: input_audio_buffer.append（Base64，按供应商帧长适配）
  Note over C: VAD 判停（semantic_vad 或尾静音 500–900ms）
  C-->>R: response.created + audio.delta 流式下行
  R-->>D: 下行音频帧（Opus / PCM24k）
  D->>U: 边收边播（抖动缓冲预卷 60–120ms）
  U->>D: 插话（barge-in）
  D->>D: AFE VAD 命中，≤50ms duck/静音
  D->>R: 打断信号
  R->>C: response.cancel
  C-->>R: response.canceled（含 usage）
  R-->>D: flush 指令
  D->>D: 清空抖动缓冲，置 LISTENING
  R->>R: usage 入账 / 限额检查
  C-->>R: 新一轮 response.created
```

### 4.5 会话、上下文与密钥管理

**各供应商会话限制与中继对策**：

| 供应商 | 限制（已核实） | 中继对策 |
|---|---|---|
| 豆包 | instructions+内部 SP+历史+FC 合计 64K tokens；`session.id` 可接续 | 长会话摘要滚动；断线带 id 重连 |
| Qwen | **单会话 ≤120 分钟**（到期服务端断连）；上下文音频 100 轮/600s、视频 50 轮/240s，超限自动丢更早历史；输入 196608 token 截断 | **120 分钟前主动重建会话**；每 10–15 分钟文本摘要重建（控成本）；重要长期记忆存中继记忆模块，不依赖模型上下文 |
| GLM | 语音 8K（约 20 轮）/视频 32K；通话记忆 2 分钟 | 中继摘要滚动 + 记忆模块补长期记忆 |

**密钥安全**：① 厂商 Key 仅存中继环境变量/KMS；设备持**设备 token**（激活签发、绑定设备 ID、可吊销轮换）；② SoftAP/BluFi 配网下发 WiFi + 中继地址 + token，token 存 **NVS 加密分区**，启用 **Flash Encryption + Secure Boot v2**；③ 直连形态 C 仅限个人自用并明示物理提取风险；④ 任何密钥不得出现在源码/注释/测试数据/提交信息/日志；音频默认不落盘、文本日志脱敏；⑤ OTA：HTTPS + 签名 + 回滚。

### 4.6 中继实现选型

| 选项 | 内容 | 工期 | 适用 |
|---|---|---|---|
| **fork xiaozhi-esp32-server + Realtime 适配器** | 复用管理台/MCP/声纹/记忆/OTA；**README 无原生 Realtime 适配，需自研豆包/Qwen 桥接（协议转换、重采样、pacing、usage 采集）** | 适配器约 1–2 周 | 想要完整管理功能 |
| 轻量自研中继（Go 推荐 / Python asyncio） | 只做鉴权、转发、适配、计量；Docker 部署；Redis/PostgreSQL 按需后加 | 约 1 周 | 最快打通 Realtime 主路径 |

> **安全硬约束（README 原文核实）**："本项目功能未完善，且未通过网络安全测评，请勿在生产环境中使用。如果您在公网环境中部署学习本项目，请务必做好必要的防护。" → 无论哪个选项，**设备鉴权、TLS、用户隔离、权限控制、依赖漏洞扫描必须自行加固并计入工期**，不得把开源 Demo 直接暴露公网。

---

## 5. 延迟预算与流畅性优化

### 5.1 分阶段量化目标

| 指标 | P1（MVP 门槛） | P2（打磨后验收） |
|---|---|---|
| 首响（用户说完 → 播出首帧） | P50 ≤1.2s，P95 ≤2.0s | **P50 ≤1.0s，P95 ≤1.8s** |
| 打断响应 / 成功率 | ≤400ms | **≤300ms，≥95%** |
| 播放卡顿率 | <2% | **<1%**（10 分钟连续对话） |

### 5.2 延迟预算表（工程估算，非厂商承诺）

| 环节 | 预算 | 说明与优化 |
|---|---|---|
| 采集 + I2S DMA | 20–60ms | 20ms Opus 帧 / 100ms PCM 块；DMA 双缓冲 |
| 设备 AFE | 10–30ms | 核绑定，帧级处理 |
| 上行网络（单程） | 15–50ms | 同地域云；弱网 100ms+ 走降级链 |
| **VAD 判停（主导项）** | **默认 800–900ms（Qwen 官方示例）→ 调优 500–600ms** | Qwen 推荐 **semantic_vad**（语义判停、过滤附和）或 semantic_vad_ec（更易打断）；豆包尾静音可调 300–500ms；**调短须实测"截断正常停顿"误判率** |
| 模型首音频包 | 250–600ms | 端到端 S2S；避免长推理；人设/热词预置 |
| 下行网络（单程） | 15–50ms | 同上 |
| 抖动缓冲预卷 | 40–100ms | 自适应 60–120ms（按到达间隔方差） |
| 解码 + 起播 | 10–30ms | 首包即播 |
| **合计（调优后）** | **≈0.66–1.49s** | 不调 VAD 的 Qwen 默认路径 ≈0.9–1.9s；级联同口径 ≈1.2–2.5s |

### 5.3 优化清单

流式分块（按供应商 pacing）；自适应抖动缓冲（欠载短暂拉伸而非停播、丢弃过期音频）；Opus 上行 + FEC/DTX（豆包 speech_opus，弱网抗丢包）；AEC 参考对齐 + 麦-喇叭物理隔离 ≥3cm；打断三段式（本地 duck ≤50ms → cancel → flush）；重连（心跳 15–30s、退避 ≤3s、session.id 接续）；**弱网降级链**（视频降帧/停传 → Opus 降码率 → 缓冲扩大 → 半双工 → 语音提示）；首包加速（豆包搜索 Custom 版快约 350ms、关闭不必要深度推理）；**会话定期摘要重建**（同时解决 Qwen 120 分钟上限、上下文截断与成本累积）。

### 5.4 实测方法（P0 双模型 A/B 即采用）

- **三点打点**：设备"VAD 语音结束 → 首次 I2S 写入"；中继"上行末包 → 下行首个 audio.delta"；云端事件时间戳（response.created → 首 delta）。各采 50 轮统计 P50/P95。
- **打断测试**：固定语料在固定时刻插话 20 次，计停止时延与成功率。
- **账单校准**：采集每轮 `response.done.usage`（音频/文本/图像 token、时长），按官方单价折算单位通话成本——**这是模型主备决策与预算的最终依据**。
- **同条件对照**：同网络、同麦克风、同问题集跑 Qwen 与豆包；记录自然度主观分、快速连说是否丢字、是否过早判停、AI 播音时插话是否误识别、短断网能否恢复、长谈是否泄漏。

---

## 6. 硬件与固件方案

### 6.1 板卡路线（先买一块，不要同时买 S3 和 P4）

| 路线 | 配置 | 参考价 | 说明 |
|---|---|---|---|
| ① 官方音频板（**首板推荐**） | **ESP32-S3-Korvo-2**（双麦阵列 + codec + 屏/摄像头接口 + TF，16MB Flash + 8MB PSRAM；**扬声器另购**） | **¥329**（乐鑫样品参考价，外部调研引用，下单复核） | AEC/全双工最稳，研究音频链路首选 |
| ① 备选 | ESP32-S3-BOX-3（屏 + 麦 + 扬声器 + 外壳按键，官方板型文档含设备端 AEC 配置） | ¥349（同上） | 开箱即用验证语音；摄像头非主配置 |
| ② DIY 极限预算 | ESP32-S3-DevKitC-1-N16R8 + INMP441 + MAX98357A + 4Ω3W 喇叭 | ¥80–140 | xiaozhi 官方面包板教程；AEC 需软件参考或加 ES8311 |
| ③ 视频/大屏（确认需求后再买） | **ESP32-P4X-C5-Function-EV-Board**（32MB PSRAM、7" 触摸、MIPI 摄像头、麦/扬声器、**C5 双频 WiFi6**）；P4X-EYE | ¥399 起（官方参考价，外部调研引用） | **注意区分旧 C6 版（仅 2.4G）与 C5 版（双频）**；先核实 xiaozhi 对该板型外设的支持 |
| ④ 观察项 | ESP32-S31-Korvo-1（双麦 + LCD + 摄像头）/ Function-CoreBoard-1；S31 模组 N16R16V | 新品价格待询（模组参考 $6.2） | 硬件 JPEG + WiFi6 + 16MB PSRAM；需 IDF 6.1，生态较新 |

### 6.2 DIY 全配 BOM（语音 + 按需视频 + 表情屏）

| 物料 | 规格 | 数量 | 参考价 | 用途 |
|---|---|---|---|---|
| 主控 | ESP32-S3-DevKitC-1-N16R8 | 1 | ¥50–80 | **PSRAM 必须** |
| 麦克风 | INMP441（I2S）或 MSM261S4030H0（PDM） | 1–2 | ¥8–15/个 | 拾音（双麦更利于 AEC/降噪） |
| 功放 + 喇叭 | MAX98357A + 4Ω3W 腔体喇叭 | 1 套 | ¥13–25 | 播放；与麦克风物理隔离 |
| 摄像头 | OV5640（DVP，720p JPEG）；弱网备选 OV2640（VGA） | 1 | ¥35–60 | 按需抽帧（JPEG 由传感器输出，S3 无硬件 JPEG 编码） |
| 屏幕 | 1.85" ST7789 SPI（或 1.28" GC9A01 圆屏） | 1 | ¥25–40 | LVGL 表情/状态 |
| Codec（可选） | ES8311 模块（回采参考） | 1 | ¥15–30 | 硬件回声参考 |
| 电源 | 5V/2A USB；或 18650 + 充放电管理 | 1 | ¥10–25 | 视频场景建议 USB 常供电 |
| 杂项 | 面包板/线材/外壳/按键 | — | ¥15–30 | 静音/音量/通话键 |
| **合计** | | | **≈¥160–280** | 纯语音 ≈¥80–140 |

### 6.3 固件技术栈

| 层 | 选型 | 说明 |
|---|---|---|
| SDK | **ESP-IDF v6.0.1+（推荐 release/v6.1 分支）** | xiaozhi 硬性要求，**5.x 不再支持**；S31 需 6.1；换 SDK 后 fullclean 重编 |
| 语音前端 | ESP-SR 2.4.x（WakeNet / MultiNet / AFE：AEC+NS+VAD+AGC） | AEC 需播放参考；全双工效果与硬件 AEC 能力强相关 |
| 编解码 | libopus（组件注册表，xiaozhi 已集成） | 上行 16k；直连形态可纯 PCM 免解码 |
| 传输 | esp_websocket_client + mbedTLS；cJSON（**PSRAM 钩子**）+ base64 | JSON 文本帧 + Base64 膨胀 ~33%，解析峰值走 PSRAM |
| 音频驱动 | I2S DMA 双缓冲；24k 直出或重采样 | 播放参考同步喂 AFE |
| 摄像头 | esp32-camera（S3 DVP）/ esp_video（P4 MIPI） | JPEG 双缓冲入 PSRAM；默认关闭、按需开启 |
| UI | LVGL 9 | 表情/状态/配网 |
| 系统 | FreeRTOS 双核分工（核0：WiFi/WS/AFE；核1：编解码/I2S/摄像头）；**音频任务不被网络阻塞**（RingBuffer/Queue/优先级）；任务看门狗；heap 监控；NVS 加密 + Flash 加密 + Secure Boot v2；HTTPS OTA 回滚 | 长稳关键 |

### 6.4 内存与带宽预算（S3-N16R8）

| 区域 | 占用项 | 目标 |
|---|---|---|
| 内部 SRAM 512KB | WiFi/LWIP 60–90KB；TLS 40–60KB；I2S DMA 8–20KB；AFE 内部 ~50–150KB；RTOS+其他 ~50KB | **稳态空闲 ≥80KB**（低于告警降级） |
| PSRAM 8MB | 音频环形 0.5–1MB；抖动缓冲 0.3–1MB；JPEG 双缓冲 200–400KB；LVGL ~300KB；Opus ~50KB；JSON/Base64 峰值 ~200KB | **峰值 ≤4MB** |

带宽账：上行 PCM16k 32KB/s（Base64 ≈43–50KB/s）或 speech_opus 2–3KB/s；下行 PCM24k 48KB/s（Base64 ≈64KB/s）；视频 720p q75 60–100KB/帧 ×2FPS ≈120–200KB/s（Base64 ≈1.3–2.2Mbps）；**总上行 ≈1.8–2.5Mbps**。

### 6.5 开源复用边界（哪些不动、哪些要写）

| 类别 | 内容 |
|---|---|
| **直接复用，不要动** | I2S 采集/播放、AFE（AEC/NS/AGC）、FreeRTOS 音频任务、Opus 编解码、WS/MQTT 协议栈、配网、屏幕/按键、OTA、设备通信协议（xiaozhi-esp32，MIT） |
| **复用后扩展** | MCP 基础能力 → 接自己的 Agent/业务工具（授权在服务端）；表情/唤醒词资产（在线生成器） |
| **必须自研/验证** | **国内 Realtime 模型适配器**（xiaozhi-server README 未列原生 Realtime 适配，固件虽支持 Realtime 模式，服务端桥接需代码级验证或新写，预算 1–2 周）；usage 计量看板；会话摘要重建；**安全加固**（README 警示勿直接生产） |
| 暂不纳入 V1 | 手机 APP（xiaozhi 已有配网网页/BluFi，APP 非必需）、视频电话级媒体系统 |

生态：固件 [78/xiaozhi-esp32](https://github.com/78/xiaozhi-esp32)；服务端 [xinnan-tech/xiaozhi-esp32-server](https://github.com/xinnan-tech/xiaozhi-esp32-server)（Python，另有 Java/Go）；官方 xiaozhi.me 个人免费 Qwen 实时；参考项目 QwenLM/Qwen-Live-Harness（macOS 桌面端，借鉴实时交互设计，不可刷入 ESP32）。

---

## 7. 实施路线图与验收标准

### 7.1 阶段计划

| 阶段 | 周期 | 里程碑 | 门槛 / 测试 |
|---|---|---|---|
| **P0 双轨验证（先不买齐硬件）** | 第 1 周 | ① **PC 端 A/B 压测** Qwen3.8 与豆包 Seed-Realtime（同语料同网络，三点打点 + usage 账单）；② 刷 xiaozhi 官方固件接 xiaozhi.me 免费基线；③ 按 §3.5 决策规则定主备；④ 下单首板（Korvo-2 或 BOX-3） | 产出实测延迟表 + 单位通话成本表；主观体验对齐 App |
| **P1 语音 MVP** | 第 2–4 周 | 中继上线（fork xiaozhi-server + Realtime 适配器，或轻量 Go）；唤醒/semantic_vad/打断/AEC/静音保活/重连全通；安全加固基线 | **首响 P50 ≤1.2s、P95 ≤2.0s；打断 ≤400ms**；打断脚本 20 次 |
| **P2 体验打磨** | 第 5–8 周 | VAD 调优（500–600ms/semantic_vad + 截断率实测）、自适应抖动、Opus FEC、弱网降级链、120 分钟会话重建 + 摘要、OTA、表情屏、**usage 看板 + 限额告警**、8h 长稳 | **P50 ≤1.0s、P95 ≤1.8s；打断 ≤300ms ≥95%；卡顿 <1%；8h 无崩溃、heap 波动 <5%** |
| **P3 按需视频** | 第 9–12 周 | OV5640 720p@2FPS 接豆包视频模式（或 Qwen 480p+compact 1FPS）；语音/按键触发开启、帧间差异降帧、弱网保音频；可选 P4/S31 评估 | **视觉问答标准集 ≥90%；上行 ≤2.5Mbps；丢帧 <5%**；视频账单单独核算 |

### 7.2 验收指标总表

| 指标 | 目标 | 测法 |
|---|---|---|
| 首响延迟 | P2：P50 ≤1.0s，P95 ≤1.8s | 三点打点 50 轮 |
| 打断 | ≤300ms，成功率 ≥95% | 固定语料定时插话 20 次 |
| 卡顿率 | <1% | 10 分钟缓冲欠载统计 |
| 唤醒率 / 误唤醒 | ≥95%@1m 安静、≥85%@3m 噪声；误唤醒 <1 次/24h | 标准朗读集 + 24h 客厅环境 |
| 长稳 | 8h 无崩溃、heap 波动 <5%、内部空闲 ≥80KB | soak + heap trace |
| 重连 / 会话重建 | 断线重连 ≤3s 接续上下文；120 分钟前主动重建无感 | 断网注入 + 长谈计时 |
| 视频 | 720p@2FPS、丢帧 <5%、上行 ≤2.5Mbps | 抓包 + 网关帧计数 |
| 视觉理解 | 标准集 ≥90% | 20 题固定集（物体/文字/场景） |
| 内存 | PSRAM 峰值 ≤4MB | heap 统计 |
| 费用 | usage 校准后月账单在预算 ±20% | 中继计量 vs 控制台对账 |

---

## 8. 风险预估与对策

| 风险 | 影响 | 缓解 |
|---|---|---|
| 内部 SRAM 不足/碎片 | 崩溃、断流 | 强制 R8 PSRAM；cJSON/缓冲走 PSRAM；空闲 <80KB 告警降级；heap poison |
| WiFi 抖动/2.4G 拥塞 | 卡顿 | 自适应抖动 60–120ms；Opus FEC/DTX；弱网降级链；P4+C5 双频或以太网备选 |
| 回声啸叫/自打断 | 体验崩坏 | AEC 参考对齐；麦-喇叭隔离 ≥3cm + 隔腔；音量上限；失效时半双工兜底；**首板选带 codec 回采的官方音频板** |
| **费用估算失真（本版已修正双方低估）** | 预算失控 | **以 response.done.usage 实测校准后再定主备与资源包**；日/月限额 + 告警熔断；百炼"免费额度用完即停"；Qwen 高轮次场景成本趋近豆包，勿凭单价下结论 |
| Qwen 上下文/会话限制 | 长谈失忆、120 分钟断连、历史重复计费 | 中继摘要重建（10–15 分钟）+ 长期记忆模块；120 分钟前主动重建；视频上下文 240s/50 轮 → 按需短视觉会话 |
| API 并发限流（豆包默认 5、GLM V0=5） | 呼叫失败 | 个人足够；中继排队 + 忙音；多厂商切换；商用前购叠加包 |
| 视频带宽/成本 | 帧丢失、账单超支 | 720p q75 ≤100KB/帧；动态降帧；弱网先停视频；Qwen 视频用 480p+compact+按需；豆包视频 ¥0.4/分钟封顶更可预测 |
| 上行节奏违规（豆包） | 服务端报错断连 | 20ms 严格 pacing，禁积压补发；静音保活事件 |
| **开源服务端安全（README 明示勿生产）** | 公网被攻击、密钥泄露 | 安全加固计入工期：鉴权/TLS/用户隔离/权限/依赖扫描/渗透自查；密钥只存中继；设备 token 可吊销；NVS+Flash 加密+Secure Boot；提交前 diff 审查；日志脱敏 |
| 隐私合规 | 法律风险 | 摄像头指示灯 + 物理遮挡；**默认关闭、按需开启**；唤醒词本地化；音频默认不落盘；TLS；个人自用不构成对外提供生成式 AI 服务，**对外销售/运营需评估生成式 AI 与算法备案义务**；未成年人保护 |
| 厂商协议/模型变更 | 固件失效 | 中继适配层隔离；版本钉住（豆包 model=1.3.0.0）；旧版 O/SC 已停迭代 |
| 免费额度到期（90 天） | 突然计费 | 额度告警 + 用完即停；P1 起按量付费并设预算 |
| S31/P4 生态较新 | 兼容坑 | 主力 S3 成熟生态；S31/P4 作评估线；ESP-SR/AFE 支持矩阵以官方组件为准；IDF 锁 release/v6.1 |

---

## 附录 A：关键官方资料（2026-12-13 核实）

| 主题 | 链接 |
|---|---|
| 豆包 Seed-Realtime 协议 / 接入必读（720p@2FPS、并发、错误码） | https://docs.volcengine.com/docs/doubao-voice/seedrealtime?lang=zh ｜ https://docs.volcengine.com/docs/doubao-voice/access-must-read?lang=zh |
| 豆包 Seeduplex 全双工协议 / 火山语音计费 | https://docs.volcengine.com/docs/doubao-voice/end-to-end-real-time-voice-full-duplex-version?lang=zh ｜ https://www.volcengine.com/docs/6561/1359370 |
| 百炼 Qwen-Omni-Realtime 指南（Token 换算/会话限制/VAD/三协议） | https://docs.bailian.console.aliyun.com/zh/model-studio/realtime |
| 百炼新人免费额度 | https://help.aliyun.com/zh/model-studio/new-free-quota |
| 智谱 GLM-Realtime / 定价 | https://docs.bigmodel.cn/cn/guide/models/sound-and-video/glm-realtime ｜ https://docs.bigmodel.cn/cn/guide/start/pricing |
| 阶跃 StepAudio 3 Realtime / 定价 | https://platform.stepfun.com/docs/zh/guides/models/stepaudio-3-realtime ｜ https://platform.stepfun.com/docs/zh/guides/pricing/details |
| xiaozhi 固件 / 自建服务端（含安全警示与免费配置） | https://github.com/78/xiaozhi-esp32 ｜ https://github.com/xinnan-tech/xiaozhi-esp32-server |
| ESP32-P4 / S31 产品页 / ESP-SR / ESP-IDF | https://www.espressif.com/en/products/socs/esp32-p4 ｜ https://www.espressif.com/en/products/socs/esp32-s31 ｜ https://github.com/espressif/esp-sr ｜ https://github.com/espressif/esp-idf |

## 附录 B：v1.0 → v1.1 修订记录

| # | 修订 | 依据 |
|---|---|---|
| 1 | **Qwen 语音月成本 ¥45 → ¥60–220（轮次敏感）**；外部调研 ¥15.9 判定为低估（漏算 AI 输出音频历史重复计费）；新增敏感性表与"摘要重建"降本杠杆 | 官方"历史全模态逐轮累积计费"规则 + 上下文音频 600s 上限重算 |
| 2 | **Qwen 视频成本补全历史帧重复计费**：720p 常开可能反超豆包；给出 480p+compact+按需策略 | 视频上下文 240s/50 轮 + 32×32px/token 规则 |
| 3 | 模型决策由"预设首选豆包"改为**双轨 A/B + 决策规则**；P0 新增 **PC 端先行压测** | 吸收外部调研方法论 |
| 4 | 协议表修正：Qwen 支持 **WS/WebRTC/AOQ**（ESP32 仍 WSS）；删除"国内 Realtime 全是 WebSocket"绝对化表述 | 百炼官方文档核实 |
| 5 | 新增 **Qwen 会话 ≤120 分钟、上下文音频 100 轮/600s、视频 50 轮/240s**（外部调研误标为会话上限，已纠正）及中继重建对策 | 官方文档核实 |
| 6 | 新增 **semantic_vad / semantic_vad_ec**；VAD 预算标注默认 800–900ms 与调优目标的区别 | 官方 client-events / 用户指南示例 |
| 7 | 新增协议细节：**图像事件前须已有音频事件**；按供应商帧节奏适配表 | 官方 client-events 核实 |
| 8 | 视频策略改为**默认关闭、按需开启**；usage 采集明确以 **response.done** 为数据源 | 吸收外部调研（成本+隐私） |
| 9 | 板卡路线新增 **Korvo-2（¥329）/BOX-3（¥349）/P4 EV（¥399）官方样品参考价**（外部调研引用，下单复核）；P4 区分 C6/C5 版；澄清 S3 无硬件 JPEG 编码 | 乐鑫资料（引用）+ 本次产品页核实 |
| 10 | 中继章节升级为硬约束：**xiaozhi-server 无原生 Realtime 适配（适配器自研 1–2 周）+ README 安全警示（勿直接生产）**；新增免费/流式级联配置与服务器配置档 | README 原文核实 |
| 11 | 验收改为**两阶段门槛**（P1：1.2s/2.0s → P2：1.0s/1.8s）；新增 120 分钟重建无感指标 | 合并双方目标 |
| 12 | 保留 v1.0 独有增量：S31 芯片、IDF 6.0.1+ 硬要求、GLM/StepAudio 备选与价格、豆包并发 5/静音保活/状态机/720p 工程参数/资源包 1:2 抵扣 | 本次官方核实 |

> 所有价格与配额以官网/控制台实时信息为准；硬件参考价为电商/官方样品区间；延迟、内存、费用模型为工程设计值，须按 §5.4 与 §7 在当前固件与真实对话样本上实测校准后冻结。
