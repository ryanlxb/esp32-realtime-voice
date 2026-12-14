# ESP32 实时 AI 语音/视频对话设备 —— 可行性论证与端到端技术方案

> **已归档（历史版本）**：本文已被 `docs/esp32-ai-realtime-device-solution-v1.2.1.md` 取代，仅作历史参考；当前硬件路线见 `docs/hardware-procurement.md`。
>
> **版本：v1.2（开发执行基线）** ｜ 编制日期：2026-12-13 ｜ 适用对象：个人开发者 / 小团队
> 本版合并外部复审（GPT）意见并经逐条取证裁定：采纳其抓出的协议/算术/措辞错误与工程收紧建议；对两处与已核实证据不符的意见做了改写（Qwen WS 并发来源标注、Qwen 取消语义待实测）。修订记录见附录 B，待实测清单见附录 C。
> **基线性质**：架构与路线冻结为开发执行基线；**性能与费用数字均为规划目标/估算，须经 P0–P4 实测门槛后方可冻结为验收承诺**。
> **时效性声明**：API 价格、模型版本、并发与会话限制均于 2026-12-13 对照官方文档/控制台元数据核实，实际以官网/控制台为准；标注"外部调研引用"的硬件参考价下单前复核；延迟与内存预算为工程设计值（非厂商 SLA）。

---

## 0. 可行性结论（先行）

| 目标 | 结论 | 边界条件 |
|---|---|---|
| **实时语音对话** | **技术路线成立**。ESP32-S3（8MB PSRAM）+ 国内端到端 Realtime API，在良好 WiFi 与正确 AEC 硬件配置下，**有望实现接近手机 App 的实时语音交互体验**。P50 ≤1.0s、P95 ≤1.8s、打断 ≤300ms 为**优化目标而非已验证结论**，最终以真机实测为准 | 语音场景稳定上行 ≥1Mbps；AEC 参考信号（优先带 codec 回采的官方音频板）；VAD 需调优（Qwen server_vad 官方示例默认 800–900ms，不调优达不到 1s 目标；semantic_vad 为语义判停，无固定阈值） |
| **视频能力** | **实现"AI 摄像头视觉交互"**：≤2FPS 抽帧 + 语音联合理解用户展示的物品/环境/场景（豆包硬上限 2FPS、Qwen 建议 1 张/秒、GLM 按帧上传）。**不等价于 25–30FPS 传统视频电话，不以此宣传** | S3 + OV5640 可满足豆包官方推荐档（720p JPEG q75 @2FPS）；**视频场景稳定上行 ≥3Mbps（工程验收线，含余量）**；摄像头/图像缓存/Base64/WiFi 上行需联合压测（附录 C）；30fps 双向视频电话/数字人不做（升级路径：RK3566/RK3588 Linux SBC 或 Android） |
| **成本（30 分钟/天基准）** | 硬件一次性 ¥80–650；**豆包语音 900 分钟/月基准预计 ¥180（按量线性，无绝对封顶）**；**Qwen 语音按分模态公式核算的规划区间 ≈¥55–160/月（轮次敏感）**；视频豆包 ¥0.4/分钟（混合会话计费待专项实测）、Qwen 依赖帧策略；服务器 ¥0–100/月 | 所有历史估算（含 v1.0 ¥45、v1.1 ¥60–220、外部 ¥15.9）均让位于 `response.done.usage` 分模态实测账单（§3.4） |
| **模型决策** | **双轨 A/B，不预设首选**：Qwen3.8-Omni-Flash-Realtime 与豆包 Seed-Realtime-1.0 同语料同网络压测（首响/打断/四臂 VAD 对比 + usage 分项账单），按 §3.5 规则定主备；适配层两家都留 | 第 1 周零成本验证：PC 端压测 + xiaozhi 官方固件接 xiaozhi.me（个人免费 Qwen 实时） |
| **工程落地** | **六阶段路线（§7）**：PC A/B → 官方固件基线 → 轻量 Realtime Gateway（单模型 PoC）→ ESP32 真机 → 按需视频 → Agent/产品化。固件复用 xiaozhi-esp32（MIT，**要求 ESP-IDF v6.0.1+**）；**先做薄 Gateway，后集成完整 xiaozhi-server**；适配器 1–2 周为 **PoC 工期**（单模型/单设备，不含生产加固/多模型路由/视频生产链路） | xiaozhi-server README 明确警示勿直接用于生产，安全加固计入工期 |

**一句话决策**：首板选 **ESP32-S3-BOX-3**（xiaozhi 配置直接存在，¥349 参考）或 **Korvo-2**（**下单前必须核对 V3.1 硬件与固件 V3.0 配置的兼容性**，见 §6.1）；第 1 周 PC 端 A/B 压测定主备；先建轻量 Gateway 并在 PC 端跑通协议闭环，再接真机；视频默认关闭、按需开启，定位为视觉理解。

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
| xiaozhi 支持 | 支持（受限） | **支持，板型生态最全** | 支持（需 IDF 6.1；`esp32-s31-korvo-1`/`esp32-s31-function-coreboard-1` 配置已核实存在） | 支持 Rev1/Rev3（ESP-SR 2.4.7；`esp32-p4-function-ev-board` 配置已核实存在） |
| 定位 | 仅复用旧板 | **语音 MVP 与抽帧视频最优性价比** | 下一代单芯片甜点，生态较新 | 大屏/高质量摄像头/多麦本地交互；AI 视频帧率受 API 限制，算力冗余 |

> 芯片规格不能替代板级验证：具体板卡版本 ↔ 固件配置 ↔ 外设（codec/AEC 参考/摄像头）的匹配以 xiaozhi 板型目录与实机为准（§6.1、附录 C）。

### 1.2 可达 / 受限 / 不做场景

| 场景 | 判定 | 说明 |
|---|---|---|
| 全双工语音 + 自然打断（良好 WiFi） | ✅ 目标可达（待实测） | S3 足以承担采集/AEC/Opus/WSS/播放；体验取决于模型首包、VAD、RTT、缓冲调度、声学结构、抖动恢复 |
| 首响 P50 ≤1s | ⚠️ 调优目标 | 需 VAD 调优 + 链路实测（§5）；不是已验证结论 |
| 720p@2FPS 抽帧视觉理解 | ✅ 工程可行（待联合压测） | 满足豆包官方推荐档；总上行 ≈1.8–2.5Mbps，验收要求稳定 ≥3Mbps；采集/缓存/Base64/上行需一起验证 |
| 弱网（上行 <1Mbps）语音 | ⚠️ 降级可达 | Opus 低码率 + 扩大抖动缓冲 + 半双工/按键说话兜底；视频先降帧再降分辨率，极弱网停图保语音 |
| 30fps 双向视频电话 / 实时数字人 | ❌ 不做 | 无国内 Realtime API 承接；升级路径 → Linux SBC/Android 承担媒体栈 |
| 电池供电 + 摄像头常开 | ❌ 不建议 | 功耗高；视频按需开启，USB 常供电 |
| 设备端 LLM/ASR/TTS 大模型推理、自研大模型 | ❌ 不做 | 算力/内存差数量级；端侧只做唤醒词/命令词/VAD/AEC |

---

## 2. 需求拆解与功能边界

### 2.1 MVP（必须实现）

1. **物理通话键**（首版优先）：按键起会话/结束/打断；**离线唤醒词可后置**（ESP-SR WakeNet，xiaozhi 资产生成器自定义），不阻塞首版。
2. **全双工语音**：16kHz 流式上行、边收边播；服务端 VAD 断句（Qwen 推荐 semantic_vad，四臂 A/B 定参）。
3. **自然打断**：本地 VAD ≤50ms duck/静音 + `response.cancel` + **收到取消确认立即清空播放缓冲**；用量与取消确认分离（§4.2 归一化事件层）。
4. **AEC**：参考信号来自播放链路（codec 回采或软件参考）；杜绝自激与"自己打断自己"。
5. **配网与鉴权**：SoftAP/BluFi；设备 token 激活绑定、可吊销；全链路 TLS。
6. **断线重连**：心跳 15–30s；**首次快速重试，其后指数退避 + 随机抖动**；会话 id 接续。
7. **物理静音键**：静音时发协议保活事件（豆包 `input_audio_mute.commit` / 恢复 `input_audio_unmute.commit`）。
8. **OTA**：HTTPS + 签名 + 双分区回滚。

### 2.2 进阶

- **视频按需开启（默认策略）**：平时摄像头关闭；语音触发（"看看我手上这个"）/按键开启 → 豆包 720p JPEG ≤2FPS 或 Qwen 480p+compact 1FPS 起步；视觉问答结束即停传；帧间差异动态降帧（静止 0.5–1FPS，运动回 2FPS）；弱网先保音频。**产品定位：AI 视觉交互，不宣传为视频电话。**
- **表情屏**：LVGL 9 + SPI LCD（xiaozhi emoji 表情体系）。
- **模型增强按需开启**：FC / MCP、联网搜索（豆包 Custom 版比 Global 快约 350ms）、热词、方言、唱歌、音色复刻。
- **Gateway 能力**：多供应商切换、usage 分模态计量看板 + 日/月限额告警熔断、延迟打点、会话定期摘要重建、说话人识别（3D-Speaker）。
- **Realtime 与 Agent 业务分离**：Realtime 负责听懂与自然应答；任务经 FC/MCP 交服务端 Agent，**授权与业务调用全部在服务端**，且不得阻塞实时语音通道（§4.7）。

### 2.3 明确不做

30fps 视频流上行；设备端大模型推理/自研模型；S3 上完整 WebRTC 栈；电池常开摄像头；多设备 Mesh；云端长期密钥写入量产固件。

---

## 3. 国内模型选型与订阅建议

### 3.1 路线对比：端到端 Realtime vs 级联

| 维度 | 端到端 Realtime（主路径） | 级联 ASR+LLM+TTS（兜底） |
|---|---|---|
| 首响 | ≈0.8–1.5s（调优后，待实测） | ≈1.2–2.5s |
| 打断/全双工 | 服务端托管，设备只需清缓冲 | 需自建客户端 VAD + 取消 TTS + 中止 LLM 流 |
| 拟人度 | 高（保留语气/情绪/副语言） | 中（文本中转丢失副语言） |
| 成本 | ¥0.06–0.65/分钟量级 | ≈¥0.02–0.03/分钟（测算依据见 §3.3） |
| 可控性 | 音色/人设受平台约束 | 每环节可换供应商、可定制 |
| 故障回退 | — | **降级为半双工/按键说话模式**（明确交互形态，不是无缝切换） |

### 3.2 端到端方案对比（2026-12-13 核实）

| 方案 | 协议 / 音频 | 视频 | 打断 / VAD | 上下文 / 会话限制 | 并发 | 计费 | 定位 |
|---|---|---|---|---|---|---|---|
| **豆包 Doubao-Seed-Realtime-1.0**（火山） | WSS `openspeech.bytedance.com/api/v3/realtime`，`X-Api-Key`，model=`1.3.0.0`；JSON 文本帧 + Base64；入 PCM16k/speech_opus（**20ms/640B 严格实时节奏**），出 pcm_s16le/ogg_opus @24k | **≤2FPS 硬上限**（超帧网关丢弃、**不按帧计费**）；官方推荐 720p q75、单帧 ≤100KB；`input_image_buffer.append` 与音频同 WS 并行 | 全双工 Seeduplex 3.0 底座；`response.cancel`；**`response.canceled`=打断确认（不含用量）；`response.done`=自然结束且携带用量**；状态机仅认 created/canceled/done，勿用 ASR 事件驱动播放 | instructions+历史+FC 合计 **64K tokens**；`session.id` 接续 | **默认 5**（对应具体模型/账户配置，可购叠加包扩容） | **语音 ¥0.2/分钟；视频 ¥0.4/分钟（含语音）**；>0.5fps 视频计费时长=通话时长，≤0.5fps 每帧折算 2 秒（官方示例已证明会话内分段计费）；资源包 100 分钟 ¥19.6、5 万分钟 ¥0.192/分钟；视频按 1:2 抵扣 | **体验/视频/预算可预测首选候选** |
| **Qwen3.8-Omni-Flash-Realtime**（百炼） | **WS / WebRTC / AOQ 三协议**；ESP32 用 WSS：`wss://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime?model=…`，Bearer Key；入 PCM16k（1/2/4 声道），出 PCM24k | 图像 JPG，建议 480p/720p（≤1080p）、**1 张/秒**；`input_image_buffer.append`（**之前必须至少发过一次音频 append**），随音频 commit；compact 聚合 token 降至 1/4 | server_vad（`silence_duration_ms` 示例 800–900 可调）/ **semantic_vad / semantic_vad_ec**（语义判停、过滤附和；_ec 更易打断；**无固定静音阈值**）；**取消后响应语义官方未明示**（status 枚举仅 completed/failed/in_progress/incomplete），P0 实测（附录 C） | **单会话 ≤120 分钟**（到期断连）；上下文保留上限：**音频 100 轮/600s、视频 50 轮/240s**（超限丢更早历史，**≠每请求必含满 600s**）；输入 196608 token 截断 | QPM 60、TPM 2M/分钟；**WS 并发 100（来源：控制台模型元数据 `ws_concurrency_limit`，帮助文档未单列；多设备部署前以控制台/工单确认）** | 音频入 **¥6/M**（7 token/s）、音频出 **¥12/M**（12.5 token/s）、文本出 ¥4.5/M、文本/图片/视频入 ¥1.5/M（32×32px=1 token，4–1280/图）；**历史全模态逐轮重复计费** | **成本/生态备选候选**（低轮次显著便宜；高轮次趋近豆包） |
| **GLM-Realtime-Flash / Air**（智谱） | WSS `open.bigmodel.cn/api/paas/v4/realtime`，JWT/API Key；入 pcm/wav 16k/24k 单声道 16bit（≤50QPS，建议 100ms/帧），出 pcm24k | `chat_mode=video_passive/video`，`append_video_frame` base64 JPG；video 模式 commit 前须 ≥1 帧 | server_vad（打断全托管）/ client_vad | 语音 8K（约 20 轮）/视频 32K；**通话记忆 2 分钟** | V0=5 | **Flash：音频 ¥0.18/分钟、视频 ¥1.2/分钟；Air：¥0.3 / ¥2.1** | 第三备选（短会话陪伴）；视频单价高 |
| **StepAudio 3 Realtime**（阶跃） | WS Realtime；内置 ASR/VAD/上下文 | 语音为主 | **全双工 + 附和识别 + 话权协调**、边想边说、自适应推理 | 见官网速率限制页 | 见官网 | **¥0.65/会话分钟**（双方说话均计时，不足 1 秒按 1 秒；2026-11-23 起计费） | 体验对照（预算充足时） |
| 豆包旧版 O2.0/SC2.0 | 同族 WS；12K 上下文 | 无 | 支持 | — | — | token：音频入 ¥80/M、出 ¥300/M、缓存入 ¥5/M | 官方已收敛至 Seed 系列，新设计不用 |
| MiniMax / 讯飞 | 本次未核实到公开 Realtime API 细节，以官网为准 | — | — | — | — | — | 讯飞可作级联备选（实时转写+星火+超拟人 TTS） |

> Qwen WebRTC（UDP 音频、内置 AEC/NS、仅 VAD 划轮次）面向浏览器；AOQ（媒体/事件分轨、弱网优化）SDK 覆盖 iOS/Android/桌面/Linux，**无 ESP32**。故 ESP32 统一 WSS。

### 3.3 级联兜底组件价格与测算依据（百炼，2026-12-13 核实）

| 环节 | 模型 | 价格 | 每分钟对话测算（用户 25s + AI 35s） |
|---|---|---|---|
| 实时 ASR | paraformer-realtime-v2 | ¥0.00024/秒 | 25s × 0.00024 ≈ **¥0.006** |
| LLM | qwen-flash-character（示例） | 入 ¥0.25/M、出 ¥1.5/M | 入 ~8k token + 出 ~300 token ≈ **¥0.0025** |
| TTS | cosyvoice-v3.5-flash | ¥0.8/万字符 | AI ~175 字 × 0.8/万 ≈ **¥0.014** |
| 合计 | | | **≈¥0.022–0.025/分钟 → ¥20–23/月（900 分钟）** |

备选：fun-asr-realtime / qwen3-asr-flash-realtime ¥0.00033/秒；cosyvoice-v3-flash ¥1/万字符、v2 ¥2；豆包流式 ASR 2.0 ¥1/小时、TTS 3.0 ¥1.5/万字符（1 汉字=2 字符）。

**xiaozhi-server 现成配置（README 核实）**：入门全免费 = FunASR(本地) + glm-4-flash + EdgeTTS；流式配置 = 讯飞流式 ASR + qwen-flash + 火山流式 TTS。均为级联链路，**不等价于端到端全双工**，仅作零成本体验与故障兜底（兜底时明确降级为半双工/按键说话）。

### 3.4 月成本模型（v1.2 分模态核算版）

**统一假设**：每天 30 分钟有效对话 = 900 分钟/月；每分钟用户说约 25s、AI 说约 35s；视频场景每天 10 分钟。

#### 3.4.1 Qwen 费用公式（与官方单价逐项对应）

```
Cost(元) = ( 6×A_in + 1.5×T_in + 1.5×V_in + 12×A_out + 4.5×T_out ) / 1,000,000
```

- `A_in` 音频输入 token（7 token/秒）；`T_in` 文本输入 token；`V_in` 图片/视频输入 token（32×32px=1 token）
- `A_out` 音频输出 token（12.5 token/秒）；`T_out` 文本输出 token（qwen3.8 音频与对应文本分别计费）
- **每轮实际费用从 `response.done.usage` 取分项**：已核实含 `input_tokens_details{audio_tokens, text_tokens}`、`output_tokens_details{audio_tokens, text_tokens}`，可直接代入公式。

**规划敏感性表（含计算过程；仍为估算，P0 实测后冻结）**：
稳态长会话假设：上下文音频触顶 600s → `A_in`≈4200/响应；系统+历史文本 `T_in`≈1000–2500/响应；每分钟输出 `A_out`≈437.5、`T_out`≈140。
每响应输入成本 = (6×4200 + 1.5×1000~2500)/1e6 ≈ ¥0.0267–0.029；每分钟输出成本 = (12×437.5 + 4.5×140)/1e6 ≈ ¥0.0059。

| 说话节奏 | 输入/分钟 | 输出/分钟 | 合计/分钟 | 月成本（900 分钟） |
|---|---|---|---|---|
| 2 轮/分钟（长句慢聊） | ¥0.053–0.058 | ¥0.0059 | ≈¥0.06 | **≈¥55** |
| 4 轮/分钟（自然闲聊） | ¥0.107–0.116 | ¥0.0059 | ≈¥0.115 | **≈¥105** |
| 6 轮/分钟（高频插话） | ¥0.16–0.174 | ¥0.0059 | ≈¥0.17 | **≈¥155** |
| 短会话 ≤5 分钟（上下文未触顶） | 显著更低 | 同上 | ≈¥0.03–0.07 | ≈¥30–60 |
| 中继每 10–15 分钟文本摘要重建 | 上下文音频清零重来 | 同上 | 降幅**待实测** | 不作为预算承诺 |

> **估算修正史**：外部 ¥15.9/月漏算 AI 输出音频的历史重复计费（严重低估）；v1.1 ¥60–220 把文本输入按音频价 ¥6/M 计（偏保守/偏高）；v1.2 分模态后规划区间 **≈¥55–160/月**。**三个数字都不是账单，最终一律以 usage 分项实测为准。** 600s 是上下文保留上限，不代表每请求必含满 600s 音频。

#### 3.4.2 豆包费用（按分钟，可预测）

| 场景 | 月成本 | 性质 |
|---|---|---|
| 纯语音 900 分钟 | **基准预计 ¥180**（按量线性，无绝对封顶，超量继续计费） | 单价已核实 |
| 语音 600 + 视频 300 分钟 | ≈¥240 | **估算**：官方示例已证明会话内分段计费（60s 通话、每 4s 1 帧 → 30s 视频×0.4 + 30s 语音×0.2），但**同一会话中途开/关摄像头（>0.5fps）的时段切分需专项账单实测**（附录 C-2） |
| 全视频 900 分钟 | ≈¥360 | 单价已核实 |

#### 3.4.3 视频成本对比（关键差异）

| 方案 | 规则 | 连续视频 300 分钟/月 |
|---|---|---|
| 豆包视频 | ¥0.4/分钟，**帧不单独计费** | **¥120，可预测**（混合会话切分待实测） |
| Qwen 720p@1FPS 常开 | 帧 ≈900 token（compact ≈225）；视频上下文上限 240s → 触顶后每响应输入含至多 ≈5.4 万图像 token（compact），仅图像历史 ≈¥0.08/响应 | ≈¥0.3–0.45+/分钟 → ¥90–135+，**可能反超豆包**（估算） |
| Qwen 480p + compact + 按需开启 | 帧 ≈300 token（compact ≈75）；视觉会话短、占空比低 | ≈¥0.05–0.15/分钟均摊 → ¥15–45，最省但需策略（估算） |

#### 3.4.4 其他与费用控制

- 级联兜底 ≈¥20–23/月（§3.3 测算）；中继服务器 ¥0–100/月（家用旧机 ¥0；轻量云 2C2G ≈¥40–60、2C4G ≈¥60–100；外部调研引用部署文档：最简全 API 2C2G / 全模块全 API 2C4G / 本地 FunASR 4C8G）。
- **费用监控为 Gateway 一等能力**（§4.8）：usage 分项采集 → 设备/会话/模型/性能/费用多维统计 → 日月限额告警熔断；**业务费用（模型调用）与基础设施费用（服务器/网络/存储/监控）分列**。
- 百炼开启"免费额度用完即停"（新人通常 100 万 token/模型、90 天、仅实时推理；qwen3.5-omni-flash-realtime 在列，qwen3.8 以控制台为准）；豆包先购 100 分钟 ¥19.6 资源包验证，**用量实测稳定前不买大资源包**。
- 订阅形态：均为按量后付费 + 预付费资源包，无必须购买的月费订阅；个人实名可开通；消费者 App 会员 ≠ API 额度。

### 3.5 选型结论

- **双轨 A/B 定主备**（P0，PC 端执行，方法见 §5.5）：同网络、同语料、同麦克风，采集首响 P50/P95、打断成功率（≥100 次）、四臂 VAD 对比、拟人度主观分、**usage 分项账单**。
- **决策规则**：体验/拟人度/视频/预算可预测优先 → 豆包；低轮次语音、成本敏感、百炼生态（FC+MCP+级联一站式）→ Qwen；两家适配器都保留，Gateway 可随时切换。GLM-Flash 第三备选，StepAudio3 体验对照。

---

## 4. 系统架构设计

### 4.1 协议与媒体格式

| 链路 | 协议 | 说明 |
|---|---|---|
| 设备 ↔ Gateway | **WSS**（xiaozhi WebSocket 协议，Opus 二进制帧）；弱网 IoT 可选 xiaozhi MQTT+UDP | 复用 xiaozhi 成熟实现 |
| Gateway ↔ 云端 | **WSS + JSON 文本帧 + Base64 音频** | 豆包/Qwen/GLM 一致范式；Gateway 做 Opus↔PCM、16k↔24k、帧节奏适配 |
| 视频帧 | 与音频同一条 WS 的独立事件（JPEG Base64） | 豆包 `input_image_buffer.append`；Qwen 随音频 commit（**须先发过音频**）；GLM `append_video_frame` |
| 不选 WebRTC/AOQ（设备侧） | — | AOQ SDK 无 ESP32、WebRTC 栈对 S3 过重；火山 RTC SDK 面向 Android/iOS/Linux |

**按供应商适配的帧节奏（踩坑点）**：

| 供应商 | 上行帧长 | 约束 |
|---|---|---|
| 豆包 | **20ms/640B，严格实时 pacing** | 过快过慢都触发服务端错误；**禁止积压补发**；静音须发保活事件 |
| Qwen | ≈100ms/3200B（官方示例） | 图像事件前须已有音频事件 |
| GLM | 建议 100ms/帧 | 音频发送 ≤50QPS |

**播放状态机**：只认响应生命周期事件（LISTENING/SPEAKING）；**收到取消确认必须立即清空播放缓冲**；ASR 转写事件仅作字幕。下行统一请求 **pcm_s16le@24k**，免设备端 OGG 解封装。

### 4.2 归一化事件层（v1.2 新增，P2 阶段必须完成）

**设备与 Gateway 内部不直接依赖厂商事件名**，由 Realtime Adapter 归一化：

```
厂商事件（豆包 / Qwen / GLM 语义各异）
        │
        ▼
  Realtime Adapter（每厂商一个）
        │
        ▼
  归一化内部事件
    ├── RESPONSE_STARTED      响应开始 → 设备置 SPEAKING
    ├── RESPONSE_CANCEL_ACK   取消确认 → 设备立即清空播放队列、置 LISTENING
    ├── RESPONSE_FINISHED     响应自然结束 → 设备置 LISTENING
    └── USAGE_REPORTED        用量上报（分模态 token/时长）→ 计量入账
        │
        ▼
  设备会话状态机 / Usage Meter
```

**已核实的厂商语义差异（适配器必须吸收）**：
- 豆包：`response.done` = 自然结束**且携带用量**；`response.canceled` = 打断信号/取消确认，**不含用量**。取消确认与用量采集**不得合并到同一事件**。
- Qwen：`response.cancel` 存在；取消后响应如何结束（是否经 `response.done`、status 取值、usage 是否返回部分用量）**官方文档未明示**（status 枚举仅 completed/failed/in_progress/incomplete）——**P0 实测后写入适配器规格，不得照抄 OpenAI 语义**（附录 C-1）。
- 用量入账一律以**最终携带 usage 的事件**为准；打断场景的部分用量语义按实测处理。

### 4.3 三种部署形态

| 形态 | 链路 | 优点 | 缺点 | 适用 |
|---|---|---|---|---|
| A 官方托管 | 设备 → xiaozhi.me → Qwen 实时 | 零服务器、个人免费、刷机即用 | 配额/功能受限、数据过第三方 | P1 基线验证 |
| **B 自建轻量 Gateway（推荐）** | 设备 → Gateway → 厂商 Realtime | 密钥不落设备、计量限额、多厂商切换、协议隔离、延迟打点 | 需常开服务器 + 适配器开发 + 安全加固 | **目标形态** |
| C 设备直连 | 设备 → 厂商 WSS | 链路最短 | 云 Key 存设备（物理提取仍可泄露）、无计费护栏 | 个人单台自用 |

### 4.4 架构图（形态 B：轻量 Gateway 先行）

```mermaid
flowchart LR
  subgraph DEV["ESP32-S3 设备端（xiaozhi 固件 / ESP-IDF 6.1）"]
    MIC["I2S 麦克风（双麦优先）"] --> AFE["ESP-SR AFE：AEC/NS/VAD/AGC"]
    WAKE["WakeNet 唤醒词（可后置）"] --> SM
    BTN["物理通话/静音/音量键（首版优先）"] --> SM
    AFE --> ENC["Opus 编码 / PCM16k 分帧"]
    ENC --> WSC["WSS 客户端 + 设备 token"]
    CAM["OV5640 摄像头（默认关闭）"] -->|"语音/按键按需开启"| FS["帧调度：帧间差异检测 动态降帧 ≤2FPS"] --> WSC
    WSC --> JB["自适应抖动缓冲 60–120ms"]
    JB --> DEC["Opus 解码 / PCM24k"] --> SPK["I2S 功放 + 扬声器"]
    DEC -. "播放参考信号" .-> AFE
    SM["会话状态机 LISTENING/SPEAKING（只认归一化事件）"] --> WSC
    UI["LVGL 表情屏 / 状态灯"] --- SM
  end

  WSC <-->|"WSS：xiaozhi 协议 Opus 二进制帧"| GW

  subgraph GW["轻量 Realtime Gateway（先行；成熟后再集成 xiaozhi-server 管理台/MCP/记忆模块）"]
    AUTH["Device Auth / Session Manager（120分钟重建 / 历史摘要）"] --> NORM["归一化事件层：STARTED / CANCEL_ACK / FINISHED / USAGE_REPORTED"]
    NORM --> ADAPT["Qwen Adapter ｜ Doubao Adapter（Opus↔PCM/JSON、16k↔24k、按供应商 pacing、静音保活）"]
    ADAPT --> ROUTE["供应商路由与故障切换（降级=半双工/按键说话）"]
    METER["Usage Meter：response.done.usage 分模态采集 / 日月限额 / 告警熔断"] --- NORM
    OBS["延迟三点打点 / 日志脱敏 / 看板"] --- ROUTE
    SEC["安全加固：TLS/鉴权/隔离/依赖扫描（开源服务端勿直接生产）"] --- AUTH
    OTAS["OTA 与配置下发"] --- AUTH
  end

  ROUTE <-->|"WSS + X-Api-Key"| DB["豆包 Seed-Realtime-1.0 语音0.2/分钟 视频0.4/分钟"]
  ROUTE <-->|"WSS + Bearer Key"| QW["Qwen3.8-Omni-Flash-Realtime"]
  ROUTE <-->|"WSS + API Key"| GLM["GLM-Realtime-Flash（第三备选）"]
  ROUTE -.->|"故障降级（半双工/按键说话）"| CAS["级联：paraformer-realtime-v2 → qwen-flash → cosyvoice-v3.5-flash"]
  ROUTE -.->|"FC / MCP（异步、超时、授权在服务端，不阻塞语音通道）"| AGENT["业务 Agent / 工具 / 数据源"]
  KEYS["API Key：环境变量 / KMS，永不入固件与仓库"] --> ROUTE
```

### 4.5 一轮对话 + 打断时序（v1.2 修正：取消确认与用量分离）

```mermaid
sequenceDiagram
  participant U as 用户
  participant D as ESP32 设备
  participant R as Gateway（归一化事件层）
  participant C as 云端 Realtime API
  U->>D: 通话键/唤醒词，开始说话
  D->>R: Opus/PCM 帧持续上行（严格实时节奏）
  R->>C: input_audio_buffer.append（Base64，按供应商帧长适配）
  Note over C: VAD 判停（server_vad 尾静音 或 semantic_vad 语义判停）
  C-->>R: response.created
  R-->>D: RESPONSE_STARTED（置 SPEAKING）
  C-->>R: audio.delta 流式下行
  R-->>D: 下行音频帧（Opus / PCM24k）
  D->>U: 边收边播（预缓冲 40–100ms）
  alt 自然结束
    C-->>R: response.done（携带 usage）
    R-->>D: RESPONSE_FINISHED（置 LISTENING）
    R->>R: USAGE_REPORTED → 分项入账 / 限额检查
  else 用户插话（barge-in）
    U->>D: 插话
    D->>D: AFE VAD 命中，≤50ms duck/静音
    D->>R: 打断信号
    R->>C: response.cancel
    C-->>R: response.canceled（取消确认，不含用量）
    R-->>D: RESPONSE_CANCEL_ACK + flush
    D->>D: 立即清空播放缓冲，置 LISTENING
    Note over R,C: 用量以最终携带 usage 的事件为准；Qwen 取消后语义待 P0 实测（附录 C-1）
  end
```

### 4.6 会话、上下文与密钥管理

**各供应商会话限制与 Gateway 对策**：

| 供应商 | 限制（已核实） | 对策 |
|---|---|---|
| 豆包 | instructions+内部 SP+历史+FC 合计 64K tokens；`session.id` 接续 | 长会话摘要滚动；断线带 id 重连 |
| Qwen | **单会话 ≤120 分钟**（到期断连）；上下文音频 100 轮/600s、视频 50 轮/240s，超限自动丢更早历史；输入 196608 token 截断 | **120 分钟前主动重建**；每 10–15 分钟文本摘要重建（控成本，降幅待实测）；长期记忆存 Gateway 记忆模块 |
| GLM | 语音 8K（约 20 轮）/视频 32K；通话记忆 2 分钟 | 摘要滚动 + 记忆模块补长期记忆 |

**密钥安全**：① 厂商 Key 仅存 Gateway 环境变量/KMS；设备持**设备 token**（激活签发、绑定设备 ID、可吊销轮换）；② SoftAP/BluFi 配网下发 WiFi + Gateway 地址 + token，token 存 **NVS 加密分区**，启用 **Flash Encryption + Secure Boot v2**；③ 直连形态 C 仅限个人自用并明示物理提取风险；④ 任何密钥不得出现在源码/注释/测试数据/提交信息/日志；音频默认不落盘、文本日志脱敏；⑤ OTA：HTTPS + 签名 + 回滚。

### 4.7 Agent / MCP 调用生命周期（v1.2 新增）

Realtime 会话**不得被工具执行阻塞**。约束：

1. MCP/工具调用必须有**超时**；超时转为模型可理解的错误结果。
2. 长任务使用**异步任务 ID**：先语音告知"正在处理"，结果返回后自然接入对话。
3. 工具调用必须有**授权**（服务端校验，设备语音指令不构成授权）。
4. 工具执行失败必须**转译为模型可理解的错误结果**，不得静默挂起。
5. **高风险操作**（删除/支付/对外发送等）不得因语音指令直接执行，需二次确认通道。
6. 流程：用户语音 → Realtime 检测工具意图 → FC → Agent/MCP Gateway（异步+授权）→ 业务系统 → 结构化结果 → Realtime → 语音回答。

### 4.8 费用监控：Gateway 一等能力（v1.2 细化）

| 维度 | 统计内容 |
|---|---|
| 设备 | Device ID、用户、设备型号/固件版本 |
| 会话 | 会话时长、语音分钟数、视频分钟数、重建次数 |
| 模型 | Qwen / Doubao / 备用模型调用量对比 |
| 输入 | 音频 / 文本 / 图片视频 token 分项（usage.input_tokens_details） |
| 输出 | 音频 / 文本 token 分项（usage.output_tokens_details） |
| 性能 | 首响 P50/P95、取消确认时延、卡顿/欠载次数、重连次数 |
| 费用 | 每轮 / 每分钟 / 每日 / 每月；**业务费用（模型）与基础设施费用（服务器/网络/存储/监控）分列** |

告警与熔断：日/月预算阈值告警 → 超限熔断（拒绝新会话并语音提示）；与控制台账单定期对账。

### 4.9 中继实现选型与工期界定

| 选项 | 内容 | 工期 | 适用 |
|---|---|---|---|
| **轻量 Realtime Gateway（推荐先行）** | 复用 xiaozhi 设备协议；只做 Device Auth / Session Manager / Qwen Adapter / Doubao Adapter / Usage Meter；Go（推荐）或 Python asyncio；Docker 部署 | **单模型 PoC ≈1–2 周** | 最快打通主路径、排障面小 |
| fork xiaozhi-esp32-server + Realtime 适配器 | 复用管理台/MCP/声纹/记忆/OTA；README 无原生 Realtime 适配，桥接需自研 | 适配器 PoC 1–2 周 + 集成另计 | 需要完整管理功能时（P5 再评估） |

> **工期界定（必须写明）**：1–2 周 = **单模型、单设备、PoC**；**不含**生产安全加固、多模型路由、视频生产链路、完整后端。不得当作整个后端开发工期。
> **安全硬约束（README 原文核实）**："本项目功能未完善，且未通过网络安全测评，请勿在生产环境中使用。如果您在公网环境中部署学习本项目，请务必做好必要的防护。" → 鉴权/TLS/用户隔离/权限/依赖扫描/渗透自查必须自行加固并计入工期。

---

## 5. 延迟预算与流畅性优化

### 5.1 分阶段量化目标（优化目标，非已验证结论）

| 指标 | Gateway PoC / 真机初版门槛 | 打磨后验收目标 |
|---|---|---|
| 首响（用户说完 → 播出首帧） | P50 ≤1.2s，P95 ≤2.0s | **P50 ≤1.0s，P95 ≤1.8s** |
| 打断响应 / 成功率 | ≤400ms | **≤300ms，≥95%（≥100 次测试）** |
| 播放卡顿率 | <2% | **<1%**（10 分钟连续对话） |

### 5.2 首响链路定义与预算（v1.2 修正）

**采集与 AFE 与用户说话过程重叠，不计入"说完后"链路**（仅末帧处理/上行计入）。定义：

```
T首响 = T末帧上行 + T_VAD判停 + T_模型首包 + T_下行 + T_播放预缓冲 + T_起播
```

| 环节 | 预算 | 说明 |
|---|---|---|
| 末帧上行 | 15–50ms | 最后一帧到达云端 |
| **VAD 判停（主导项）** | server_vad 调优 500–600ms（官方示例默认 800–900ms）；**semantic_vad 由语义决定，无固定阈值，实测分布** | 调短须实测"截断正常停顿"误判率 |
| 模型首音频包 | 250–600ms | 端到端 S2S；避免长推理；人设/热词预置 |
| 下行 | 15–50ms | 同地域云 |
| 播放预缓冲 | 40–100ms | 自适应 60–120ms |
| 起播 | 10–30ms | 首包即播 |
| **合计（server_vad 调优后）** | **≈830–1430ms** | 不调优（800–900ms）≈1.03–1.73s；级联同口径 ≈1.2–2.5s |

> v1.1 的"0.66–1.49s"为算术错误（分项加总不符）且混入了与说话重叠的环节，本版废弃。P50 ≤1.0s 是**紧目标**：依赖 VAD 调优 + 模型首包实测，达不到则如实修订目标，不粉饰。

### 5.3 四臂 VAD A/B 测试矩阵（P0 执行）

| 方案 | 需要测试的指标 |
|---|---|
| server_vad 800ms（官方示例默认） | 首响延迟分布、截断率 |
| server_vad 500ms | 首响延迟分布、截断率 |
| semantic_vad | 首响延迟分布、漏判率、附和过滤效果 |
| semantic_vad_ec | 打断能力、连续对话自然度 |

**不得为追求 1s 首响而造成用户正常停顿被提前截断**；以"首响 + 截断/漏判"联合最优定参。

### 5.4 优化清单

流式分块（按供应商 pacing）；自适应抖动缓冲（欠载短暂拉伸而非停播、丢弃过期音频）；Opus 上行 + FEC/DTX（豆包 speech_opus）；AEC 参考对齐 + 麦-喇叭物理隔离 ≥3cm；打断三段式（本地 duck ≤50ms → cancel → **取消确认即 flush**）；重连（心跳 15–30s、**首次快速重试 + 指数退避 + 随机抖动**、session.id 接续）；弱网降级链（视频降帧→降分辨率→停图保音频 → Opus 降码率 → 缓冲扩大 → 半双工/按键说话 → 语音提示）；首包加速（豆包搜索 Custom 版快约 350ms、关闭不必要深度推理）；会话定期摘要重建（解决 120 分钟上限/上下文截断/成本累积）。

### 5.5 实测方法（P0 双模型 A/B 即采用）

- **三点打点**：设备"VAD 语音结束 → 首次 I2S 写入"；Gateway"上行末包 → 下行首个 audio.delta"；云端事件时间戳（response.created → 首 delta）。各采 50 轮统计 P50/P95。
- **打断测试 ≥100 次**：固定语料定时插话；**分列统计"本地停止出声时延"与"云端取消确认时延"**。
- **账单校准**：每轮 `response.done.usage` 分项（音频/文本/图像 token、时长）代入 §3.4.1 公式 → 单位通话成本；这是主备决策与预算的最终依据。
- **同条件对照**：同网络/麦克风/问题集跑 Qwen 与豆包；记录自然度主观分、快速连说丢字、过早判停、AI 播音时插话误识别、短断网恢复、长谈泄漏。
- **长稳**：8h soak + **24h soak**；heap 追踪（含最大连续空闲块）。

---

## 6. 硬件与固件方案

### 6.1 板卡路线（先买一块；版本核对后再下单）

**已核实的 xiaozhi Espressif 板型配置目录**（`main/boards/espressif/`，2026-12-13 枚举）：
`esp32-s3-box-3`、`esp32-s3-box`、`esp32-s3-box-lite`、**`esp32-s3-korvo-2-v3.0`**（及 `-rndis` 变体）、`esp32-s3-lcd-ev-board(-2)`、`esp32-p4-function-ev-board`、`esp32-s31-korvo-1`、`esp32-s31-function-coreboard-1`、`esp-mosaico`、`esp-spot` 等。

| 路线 | 配置 | 参考价 | 说明 |
|---|---|---|---|
| ① **首板推荐：BOX-3** | 屏 + 麦 + 扬声器 + 外壳按键；官方板型文档含设备端 AEC 配置；**固件配置直接存在，无版本歧义** | ¥349（乐鑫样品参考价，外部调研引用，下单复核） | 开箱即用验证语音；摄像头非主配置 |
| ① 备选：Korvo-2 | 双麦阵列 + codec + 屏/摄像头接口 + TF，16MB Flash + 8MB PSRAM；扬声器另购 | ¥329（同上） | 音频参考设计最完整，适合研究全双工；**⚠️ 固件仅有 V3.0 配置，现行官方文档/在售为 V3.1** |
| ② DIY 极限预算 | ESP32-S3-DevKitC-1-N16R8 + INMP441 + MAX98357A + 4Ω3W 喇叭 | ¥80–140 | xiaozhi 官方面包板教程；AEC 需软件参考或加 ES8311 |
| ③ 视频/大屏（P4 阶段再买） | **ESP32-P4X-C5-Function-EV-Board**（32MB PSRAM、7" 触摸、MIPI 摄像头、麦/扬声器、C5 双频 WiFi6）；P4X-EYE | ¥399 起（官方参考价，外部调研引用） | **区分旧 C6 版（仅 2.4G）与 C5 版（双频）**；固件配置 `esp32-p4-function-ev-board` 存在，具体外设支持仍需核对 |
| ④ 观察项 | ESP32-S31-Korvo-1 / Function-CoreBoard-1（固件配置已核实存在）；S31 模组 N16R16V | 新品价格待询（模组参考 $6.2） | 硬件 JPEG + WiFi6 + 16MB PSRAM；需 IDF 6.1，生态较新 |

**Korvo-2 下单前核对清单（P0 项，附录 C-3）**：
- [ ] xiaozhi 固件是否已支持 V3.1（或 V3.0 配置在 V3.1 上实测可用）
- [ ] GPIO 与 Codec 初始化配置是否有版本差异
- [ ] AEC 参考信号从哪条链路回采
- [ ] 扬声器实际接在哪条输出链路（是否需另购/焊接）
- [ ] 摄像头接口与所购模块是否匹配
> 不能只凭型号名称默认兼容；**以最终买到的板卡版本为准**。若无法确认，改选 BOX-3。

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
| SDK | **ESP-IDF v6.0.1+（锁定 release/v6.1 分支）** | xiaozhi 硬性要求，**5.x 不再支持**；S31 需 6.1；换 SDK 后 fullclean 重编 |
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
| 内部 SRAM 512KB | WiFi/LWIP 60–90KB；TLS 40–60KB；I2S DMA 8–20KB；AFE 内部 ~50–150KB；RTOS+其他 ~50KB | **稳态空闲 ≥80KB**；同时记录**最大连续空闲块**与 **DMA 可用内存**（碎片化指标） |
| PSRAM 8MB | 音频环形 0.5–1MB；抖动缓冲 0.3–1MB；JPEG 双缓冲 200–400KB；LVGL ~300KB；Opus ~50KB；JSON/Base64 峰值 ~200KB | **峰值 ≤4MB** |

**分场景网络验收（工程条件，非厂商 SLA）**：

| 场景 | 建议网络条件 |
|---|---|
| 实时语音 | 稳定上行 ≥1Mbps |
| 720p@2FPS 视觉输入 | **稳定上行 ≥3Mbps（含余量**；理论负载 ≈1.8–2.5Mbps：100KB/帧×2FPS×8=1.6Mbps + Base64 膨胀 + 音频） |
| 弱网视频 | 先降 FPS，再降分辨率 |
| 极弱网 | 暂停图片上传，保障语音 |

带宽账：上行 PCM16k 32KB/s（Base64 ≈43–50KB/s）或 speech_opus 2–3KB/s；下行 PCM24k 48KB/s（Base64 ≈64KB/s）。

### 6.5 开源复用边界（哪些不动、哪些要写）

| 类别 | 内容 |
|---|---|
| **直接复用，不要动** | I2S 采集/播放、AFE、FreeRTOS 音频任务、Opus 编解码、WS/MQTT 协议栈、配网、屏幕/按键、OTA、设备通信协议（xiaozhi-esp32，MIT） |
| **复用后扩展** | MCP 基础能力 → 自己的 Agent/业务工具（授权在服务端、异步不阻塞）；表情/唤醒词资产 |
| **必须自研/验证** | **Realtime 适配器 + 归一化事件层**（xiaozhi-server 无原生 Realtime 适配；PoC 1–2 周，界定见 §4.9）；usage 计量看板；会话摘要重建；**安全加固** |
| 暂不纳入首版 | 手机 APP（配网网页/BluFi 已够用）、视频电话级媒体系统、唤醒词（可后置） |

生态：固件 [78/xiaozhi-esp32](https://github.com/78/xiaozhi-esp32)；服务端 [xinnan-tech/xiaozhi-esp32-server](https://github.com/xinnan-tech/xiaozhi-esp32-server)（Python，另有 Java/Go）；官方 xiaozhi.me 个人免费 Qwen 实时；参考 QwenLM/Qwen-Live-Harness（macOS 桌面端，借鉴交互设计，不可刷入 ESP32）。

---

## 7. 实施路线图与验收标准（v1.2 六阶段）

### 7.1 阶段计划

| 阶段 | 周期 | 核心任务 | 退出条件（实测门槛） |
|---|---|---|---|
| **P0 模型 A/B** | 第 1 周 | PC 端 Qwen3.8 / 豆包 Seed-Realtime 同条件压测；四臂 VAD 矩阵；usage 分项账单；Qwen 取消语义实测 | 产出真实首响 P50/P95、打断数据（≥100 次）、分模态成本表；定主备 |
| **P1 官方基线** | 第 1–2 周（与 P0 并行） | 刷 xiaozhi 官方固件接 xiaozhi.me；不写固件体验完整语音交互 | 基线体验记录（自然度/打断/延迟主观+客观）；确认板卡下单版本（§6.1 清单） |
| **P2 轻量 Gateway** | 第 2–4 周 | 单模型 PoC：Device Auth / Session / Adapter / 归一化事件层 / Usage Meter；**里程碑：PC 端模拟设备协议跑通"xiaozhi WS 协议 → Gateway → Realtime API → 流式音频返回"完整闭环** | 单模型完整通话；打断与用量统计正确（取消确认≠用量）；协议问题与硬件问题分离 |
| **P3 真机语音** | 第 4–7 周 | 相同 Gateway 接 ESP32-S3（BOX-3/Korvo-2 核对版）；AEC/弱网恢复/重连/静音保活；VAD 定参落地 | 连续通话达标：首响 P50 ≤1.0s / P95 ≤1.8s（调优后）、打断 ≤300ms ≥95%（100 次）、卡顿 <1%、8h+24h soak、重连 ≤3s |
| **P4 视频视觉** | 第 8–11 周 | 摄像头联合压测（采集/缓存/Base64/上行）；豆包 720p@2FPS 或 Qwen 480p+compact 1FPS；按需开启/动态降帧；**混合会话计费专项** | 视觉问答标准集 ≥90%；上行 ≤2.5Mbps 且网络 ≥3Mbps 验收线通过；丢帧 <5%；**视频账单（含中途开关摄像头）实测确认** |
| **P5 Agent/产品化** | 第 12 周起 | MCP 异步/授权/高危确认；安全加固；OTA；费用看板（业务/基础设施分列）；评估集成完整 xiaozhi-server；合规评估 | 安全自查通过、24h+ 长稳、费用对账一致、对外服务合规结论明确 |

### 7.2 验收指标总表

| 指标 | 目标 | 测法 |
|---|---|---|
| 首响延迟 | P3：P50 ≤1.0s，P95 ≤1.8s（达不到则如实修订） | 三点打点 50 轮 |
| 打断 | ≤300ms，成功率 ≥95%；**分列本地停止/云端确认** | 固定语料定时插话 **≥100 次** |
| 卡顿率 | <1% | 10 分钟缓冲欠载统计 |
| 唤醒率 / 误唤醒（若启用） | ≥95%@1m 安静、≥85%@3m 噪声；误唤醒 <1 次/24h | 标准朗读集 + 24h 客厅环境 |
| 长稳 | **8h + 24h soak** 无崩溃；heap 波动 <5%；内部空闲 ≥80KB；**最大连续空闲块/DMA 可用内存无持续恶化** | soak + heap trace |
| 重连 / 会话重建 | 断线重连 ≤3s 接续上下文；120 分钟前主动重建无感 | 断网注入 + 长谈计时 |
| 网络分场景 | 语音 ≥1Mbps；视频 ≥3Mbps 稳定上行 | 路由器限速对照测试 |
| 视频 | 720p@2FPS、丢帧 <5%、实际负载 ≤2.5Mbps | 抓包 + 网关帧计数 + 联合压测 |
| 视觉理解 | 标准集 ≥90% | 20 题固定集（物体/文字/场景） |
| 内存 | PSRAM 峰值 ≤4MB | heap 统计 |
| 费用 | **usage 分项实测校准后**月账单在预算 ±20%；混合会话计费经专项确认 | Gateway 计量 vs 控制台对账 |

---

## 8. 风险预估与对策

| 风险 | 影响 | 缓解 |
|---|---|---|
| 内部 SRAM 不足/碎片 | 崩溃、断流 | 强制 R8 PSRAM；cJSON/缓冲走 PSRAM；空闲 <80KB 告警降级；**监控最大连续空闲块 + DMA 可用内存**；heap poison |
| WiFi 抖动/2.4G 拥塞 | 卡顿 | 自适应抖动 60–120ms；Opus FEC/DTX；弱网降级链；P4+C5 双频或以太网备选 |
| 回声啸叫/自打断 | 体验崩坏 | AEC 参考对齐；麦-喇叭隔离 ≥3cm + 隔腔；音量上限；失效时半双工兜底；首板选 AEC 配置明确的板型 |
| **硬件版本错配（Korvo-2 V3.1 vs 固件 V3.0 配置）** | 买错板/外设不工作 | **下单前执行 §6.1 核对清单**；无法确认则选 BOX-3；以实机为准 |
| **厂商事件语义差异（取消/用量）** | 打断后旧音频外放、计费漏记 | **归一化事件层（§4.2）**；取消确认即 flush；用量以最终 usage 事件为准；Qwen 取消语义 P0 实测后写规格 |
| **费用估算失真** | 预算失控 | 分模态公式 + usage 实测校准后再定主备与资源包；日/月限额告警熔断；免费额度用完即停；**混合会话计费专项实测**；业务/基础设施费用分列 |
| Qwen 上下文/会话限制 | 长谈失忆、120 分钟断连、历史重复计费 | 摘要重建（10–15 分钟）+ 长期记忆模块；120 分钟前主动重建；视频上下文 240s/50 轮 → 按需短视觉会话 |
| API 并发限流（豆包默认 5、GLM V0=5；Qwen WS 100 为控制台元数据口径） | 呼叫失败 | 个人足够；排队 + 忙音；多厂商切换；**多设备部署前向控制台/工单确认并发口径** |
| 视频带宽/成本 | 帧丢失、账单超支 | 720p q75 ≤100KB/帧；动态降帧；弱网先停视频；Qwen 用 480p+compact+按需；豆包视频按分钟更可预测 |
| 上行节奏违规（豆包） | 服务端报错断连 | 20ms 严格 pacing，禁积压补发；静音保活事件 |
| **开源服务端安全（README 明示勿生产）** | 公网被攻击、密钥泄露 | 安全加固计入工期；密钥只存 Gateway；设备 token 可吊销；NVS+Flash 加密+Secure Boot；提交前 diff 审查；日志脱敏 |
| **工期误读（PoC ≠ 完整后端）** | 排期失控 | §4.9 工期界定写明：单模型/单设备/PoC，不含生产加固/多模型路由/视频生产链路 |
| 隐私合规 | 法律风险 | 摄像头指示灯 + 物理遮挡；默认关闭按需开启；唤醒词本地化；音频默认不落盘；TLS；个人自用不构成对外提供生成式 AI 服务，**对外销售/运营需评估生成式 AI 与算法备案义务（P5 复核）**；未成年人保护 |
| 厂商协议/模型变更 | 固件失效 | 适配层隔离；版本钉住（豆包 model=1.3.0.0）；旧版 O/SC 已停迭代 |
| 免费额度到期（90 天） | 突然计费 | 额度告警 + 用完即停；P2 起按量付费并设预算 |
| S31/P4 生态较新 | 兼容坑 | 主力 S3 成熟生态；S31/P4 作评估线；ESP-SR/AFE 支持矩阵以官方组件为准；IDF 锁 release/v6.1 |

---

## 附录 A：关键官方资料（2026-12-13 核实）

| 主题 | 链接 |
|---|---|
| 豆包 Seed-Realtime 协议 / 接入必读（720p@2FPS、并发、错误码、事件语义） | https://docs.volcengine.com/docs/doubao-voice/seedrealtime?lang=zh ｜ https://docs.volcengine.com/docs/doubao-voice/access-must-read?lang=zh |
| 豆包 Seeduplex 全双工协议 / 火山语音计费（含混合计费示例） | https://docs.volcengine.com/docs/doubao-voice/end-to-end-real-time-voice-full-duplex-version?lang=zh ｜ https://www.volcengine.com/docs/6561/1359370 |
| 百炼 Qwen-Omni-Realtime 指南（Token 换算/会话限制/VAD/三协议/usage 分项） | https://docs.bailian.console.aliyun.com/zh/model-studio/realtime |
| 百炼新人免费额度 | https://help.aliyun.com/zh/model-studio/new-free-quota |
| 智谱 GLM-Realtime / 定价 | https://docs.bigmodel.cn/cn/guide/models/sound-and-video/glm-realtime ｜ https://docs.bigmodel.cn/cn/guide/start/pricing |
| 阶跃 StepAudio 3 Realtime / 定价 | https://platform.stepfun.com/docs/zh/guides/models/stepaudio-3-realtime ｜ https://platform.stepfun.com/docs/zh/guides/pricing/details |
| xiaozhi 固件 / 板型目录 / 自建服务端（含安全警示与免费配置） | https://github.com/78/xiaozhi-esp32 ｜ https://github.com/78/xiaozhi-esp32/tree/main/main/boards/espressif ｜ https://github.com/xinnan-tech/xiaozhi-esp32-server |
| ESP32-P4 / S31 产品页 / ESP-SR / ESP-IDF | https://www.espressif.com/en/products/socs/esp32-p4 ｜ https://www.espressif.com/en/products/socs/esp32-s31 ｜ https://github.com/espressif/esp-sr ｜ https://github.com/espressif/esp-idf |

## 附录 B：v1.1 → v1.2 修订记录（对应复审 15 项检查表）

| # | 修订 | 裁定依据 |
|---|---|---|
| 1 | 摘要"App 级/视频通话同级"改为**工程目标 + 真实边界**（视觉交互≠视频电话；性能以真机实测为准） | 采纳复审 P0-1 |
| 2 | Qwen 费用改为**分模态公式**（6A_in+1.5T_in+1.5V_in+12A_out+4.5T_out）/1e6；敏感性表含计算过程；规划区间修正 ≈¥55–160/月；usage 分项字段已核实 | 采纳复审 P0-2；v1.1 文本按音频价计偏高，外部 ¥15.9 漏算历史音频偏低 |
| 3 | **豆包 `response.canceled`（取消确认，不含用量）与 `response.done`（携带用量）分离**；时序图重画 | 采纳复审 P0-3；官方事件表原文核实，v1.1 确有错误 |
| 4 | Qwen 取消后语义**标注为待实测**（官方 status 枚举无 cancelled），不照抄 OpenAI 语义 | **改写复审 P0-3 的 Qwen 部分**：百炼文档未明示 |
| 5 | "WS 并发 100"**保留并标注来源**（控制台模型元数据 ws_concurrency_limit，帮助文档未单列，多设备部署前确认） | **不采纳"删除"**：该字段经控制台元数据两次核实存在 |
| 6 | 延迟预算**修正算术错误**（v1.1 合计与分项不符）；重定义首响链路（剔除与说话重叠环节）；server_vad 与 semantic_vad 拆分，四臂 A/B 矩阵 | 采纳复审 P0-5 |
| 7 | **Korvo-2 版本核对清单**：固件仅 V3.0 配置（板型目录已枚举核实），在售 V3.1 需核对；无法确认改选 BOX-3 | 采纳复审 P0-7 并取证证实 |
| 8 | **网络验收分场景**：语音 ≥1Mbps、视频 ≥3Mbps（工程余量线，非厂商 SLA） | 采纳复审 P0-8 |
| 9 | 豆包"¥180 封顶"改为"**900 分钟基准预计 ¥180，按量线性无封顶**"；混合会话 ¥240 标为估算 + **专项账单测试**（官方示例已证明会话内分段计费，待验证的是中途开关摄像头情形） | 采纳复审 P0-6（其"完全未知"表述已按官方示例收窄） |
| 10 | 适配器 1–2 周明确为**单模型/单设备 PoC 工期**，不含生产加固/多模型路由/视频生产链路 | 采纳复审 P1 |
| 11 | 故障回退定义为**降级交互模式（半双工/按键说话）** | 采纳复审 P1 |
| 12 | **Agent/MCP 异步调用与权限控制**（超时/异步任务 ID/授权/不阻塞/错误转译/高危确认） | 采纳复审补充设计 1 |
| 13 | **费用看板六维统计 + 业务/基础设施费用分列**；usage 为 Gateway 一等能力 | 采纳复审补充设计 2 |
| 14 | 重连（首次快速+退避+抖动）、长稳（8h+24h）、内存（最大连续空闲块/DMA 可用）、打断（≥100 次分列统计）测试标准；唤醒词可后置；级联费用测算依据 | 采纳复审 P1 |
| 15 | 路线改为**六阶段**（PC A/B → 官方基线 → 轻量 Gateway[PC 协议闭环里程碑] → 真机 → 视频 → Agent/产品化）；**先薄 Gateway 后完整服务端**；生成式 AI 合规 P5 复核 | 采纳复审第五/六节排序建议 |

## 附录 C：待实测 / 待确认清单（阻塞项前置）

| # | 事项 | 阶段 | 方法 |
|---|---|---|---|
| C-1 | **Qwen 取消后响应语义**（response.done 是否返回、status 取值、部分 usage） | P0 | PC 端发 response.cancel 抓事件序列；写入适配器规格 |
| C-2 | **豆包同一会话中途开/关摄像头计费**（>0.5fps 时段切分） | P0/P4 | 专项：同 Session 10 分钟纯语音 → 5 分钟视频 1FPS → 10 分钟纯语音 → 查火山控制台账单 |
| C-3 | **Korvo-2 V3.1 ↔ 固件 V3.0 配置兼容**（GPIO/codec/AEC 回采/扬声器/摄像头） | 下单前 | §6.1 清单逐项核对；无法确认改选 BOX-3 |
| C-4 | Qwen WS 并发 100 的账户级口径 | 多设备部署前 | 控制台/工单确认 |
| C-5 | 真实首响/打断/usage 分项成本（双模型） | P0 | §5.5 三点打点 + ≥100 次打断 + 账单代入公式 |
| C-6 | semantic_vad / semantic_vad_ec 截断率与漏判率 | P0 | 四臂矩阵（§5.3） |
| C-7 | **S3 摄像头联合压测**：720p 采集 + JPEG 缓存 + Base64 + WiFi 上行并发下的音频链路稳定性 | P4 | 真机满载测试，音频卡顿率与丢帧率联测 |
| C-8 | 摘要重建的实际降本幅度与会话体验损失 | P2/P3 | 对照账单 + 主观评测 |
| C-9 | xiaozhi-server 集成工作量（若 P5 决定集成） | P5 | 代码级架构审查后重估 |

> 所有价格与配额以官网/控制台实时信息为准；硬件参考价为电商/官方样品区间；延迟、内存、费用模型为工程设计值，须按 §5.5 与 §7 在当前固件与真实对话样本上实测校准后冻结。
