# ESP32 实时 AI 语音/视频对话设备 —— 可行性论证与端到端技术方案

> **版本：v1.2.1（开发执行基线）** ｜ 编制日期：2026-12-13 ｜ 适用对象：个人开发者 / 小团队
> 本版合并第二轮外部复审（GPT）意见，全部关键论断已对照一手来源取证：xiaozhi `docs/ota.md`、`docs/websocket.md`（raw 原文）、百炼官方文档本地镜像（realtime 指南 / client-events / server-events / rate-limit）。修订记录见附录 B，待实测清单见附录 C。
> **基线性质**：架构与路线冻结；**设备↔Gateway 通信接口按本版 §4.1–4.3 实现并经 P2 实测后方可冻结**；性能与费用数字为规划目标/估算，经 P0–P4 实测门槛后冻结为验收承诺。
> **时效性声明**：API 价格、模型版本、并发与会话限制于 2026-12-13 核实，以官网/控制台为准；硬件参考价为电商/官方样品区间，下单前复核；延迟与内存预算为工程设计值（非厂商 SLA）。
>
> **2026-12-14 硬件路线更新（重要）**：首板不再买 BOX-3/Korvo-2，改为 **99 元 ESP32-S3 N16R8 半成品套件**（自定义载板 + MAX98357/INMP441 未焊 + 0.91" OLED + 600mAh 电池）。采购、BOM、到货步骤见 `docs/hardware-procurement.md` §9。本文 §0 “一句话决策”和 §6.1 的 BOX-3/Korvo-2 建议仅作历史参考，已被取代。
> **2026-12-14 实施状态**：P2 与 P2-L 已完成（23 项测试；mini 实测热态首响 ~1.5s、冷启动 ~3.2s、本地打断 ~0ms）；P3 硬件已下单待收货；P0 云端 A/B 待 Key；P4 视频暂缓（当前套件无摄像头 FPC 座）。

---

## 0. 可行性结论（先行）

| 目标 | 结论 | 边界条件 |
|---|---|---|
| **实时语音对话** | **技术路线成立**。ESP32-S3（8MB PSRAM）+ 国内端到端 Realtime API，在良好 WiFi 与正确 AEC 参考配置下，**有望实现接近手机 App 的实时语音交互体验**。P50 ≤1.0s、P95 ≤1.8s、本地打断 P95 ≤50ms 为**优化目标而非已验证结论** | 语音稳定上行 ≥1Mbps；AEC 参考信号（硬件回采或软件 PCM 参考）；VAD 需调优；**全双工依赖固件 realtime 音频路径 + AEC 参考，必须真机验证（§4.3，附录 C-10）**；Gateway 转码链路计入延迟预算（§5.2） |
| **视频能力** | **AI 摄像头视觉交互**：≤2FPS 抽帧 + 语音联合理解物品/环境/场景。**不等价于 25–30FPS 传统视频电话，不以此宣传** | 视频稳定上行 ≥3Mbps（工程验收线）；**Qwen 图像须在本轮 speech_stopped 前发送、compact 须首段音频前配置且不可改** → 视觉开启以"物理按键预开"为主流程（§4.7）；S3 采集/缓存/Base64/上行联合压测（C-7） |
| **成本（30 分钟/天基准）** | 硬件一次性 **¥99（2026-12-14 实际采购的半成品套件）**；原估算 DIY ¥96–320 / 官方板 ¥329–399；**豆包语音 900 分钟/月基准预计 ¥180（按量线性，无封顶）**；**Qwen 语音规划区间 ≈¥30–160/月（会话长度与轮次敏感，长会话稳态偏保守）**；服务器 ¥0–100/月 | 全部以 `response.done.usage` 分项实测 + 控制台对账为准（§3.4）；**图像 token 无文档化 usage 分项字段，按规则估算 + 账单对账（§4.9）** |
| **模型决策** | **双轨 A/B，不预设首选**：Qwen3.8-Omni-Flash-Realtime 与豆包 Seed-Realtime-1.0 同条件压测（首响/打断/四臂 VAD + usage 账单）定主备 | 第 1 周零成本：PC 端压测 + xiaozhi 官方固件接 xiaozhi.me |
| **工程落地** | 六阶段路线（§7）。**买板前先完成"PC 模拟 xiaozhi 设备 + 自建 Gateway + Realtime API"最小闭环**（含 OTA 引导、Opus↔PCM 双向转码、双工路径、打断、usage 五项验证）；固件复用 xiaozhi（ESP-IDF v6.0.1+）；Gateway 必须实现 **XiaoZhi 兼容层（OTA/Activation HTTP 引导 + WS hello + 二进制音频协议）** | 适配器 1–2 周为单模型 PoC 工期；xiaozhi-server 勿直接生产（README 警示） |

**一句话决策**：先在 PC 上把"xiaozhi 协议 → Gateway → Realtime"闭环跑通再买板；~~首板 BOX-3（配置直接存在）或 Korvo-2（下单前核对 V3.1 ↔ 固件 V3.0 配置）~~ **（2026-12-14 已改为 99 元 ESP32-S3 N16R8 半成品套件，见 `docs/hardware-procurement.md` §9）**；Gateway 按 §4 实现兼容层与双向转码；视频默认关闭、物理按键预开；所有费用以 usage 实测冻结。

---

## 1. 芯片能力对比与可行性边界

### 1.1 芯片选型对比

| 维度 | ESP32（经典） | **ESP32-S3（主力）** | ESP32-S31（2026 新品，观察） | ESP32-P4（高端视频/屏） |
|---|---|---|---|---|
| CPU | 双核 LX6 @240MHz | 双核 LX7 @240MHz（向量指令） | 双核 RISC-V @320MHz（单核 128-bit SIMD） | 双核 RISC-V @400MHz + LP 核 40MHz |
| 片内 SRAM | 520KB | 512KB | 512KB | 768KB + 8KB TCM |
| PSRAM | WROVER 4/8MB（Quad） | **8MB Octal（N16R8）** | 16MB DDR @250MHz（N16R16V 模组参考 $6.2） | 16/32MB（Hex） |
| 无线 | WiFi4 + BT/BLE4.2 | WiFi4 + BLE5（仅 2.4G） | WiFi6 + BT5.4（LE Audio/LC3）+ Classic + 802.15.4 + 千兆以太网 MAC | **无内置无线**，需 C5/C6 协处理器 |
| 摄像头 | 无专用接口 | DVP 8/16-bit（OV2640/OV5640） | DVP + **硬件 JPEG codec** | MIPI-CSI（ISP）/并口，最高 1080p |
| 视频编码 | 无 | **无硬件 JPEG/H.264**；JPEG 由传感器输出 | 硬件 JPEG | **H.264 硬编 1080p@30（无硬解）** + PPA/2D-DMA |
| 显示 | 无专用接口 | SPI/i80/RGB LCD | RGB/I8080 + PPA | MIPI-DSI 1080p |
| 音频 | I2S×2 | I2S×2（PDM/TDM） | 双 I2S + BT 音频硬件同步 | I2S（TDM/PDM） |
| 安全 | 基础 | Secure Boot / Flash 加密 | TEE + PUF + TRNG + Flash/PSRAM 加密 | Secure Boot / 加密 |
| xiaozhi 支持 | 支持（受限） | **板型生态最全** | 支持（IDF 6.1；`esp32-s31-korvo-1` 等配置已核实） | 支持 Rev1/Rev3（`esp32-p4-function-ev-board` 配置已核实） |
| 定位 | 仅复用旧板 | **语音 MVP 与抽帧视频最优性价比** | 下一代甜点，生态较新 | 大屏/多麦/本地 UI；AI 视频帧率受 API 限制 |

> 芯片规格不能替代板级验证：板卡版本 ↔ 固件配置 ↔ 外设匹配以 xiaozhi 板型目录与实机为准（§6.1、C-3）。

### 1.2 可达 / 受限 / 不做场景

| 场景 | 判定 | 说明 |
|---|---|---|
| 全双工语音 + 自然打断（良好 WiFi） | ✅ 目标可达（**待真机验证固件 realtime 路径**） | 标准 tts start/stop 路径会停麦（半双工）；全双工需 realtime 模式 + AEC（§4.3） |
| 首响 P50 ≤1s | ⚠️ 紧目标 | 含 Gateway 转码预算 ≈0.9–1.6s（§5.2）；依赖 VAD 调优与模型首包实测，达不到如实修订 |
| 720p@2FPS 抽帧视觉理解 | ✅ 工程可行（待联合压测） | 总上行 ≈1.8–2.5Mbps，验收要求稳定 ≥3Mbps |
| 弱网（上行 <1Mbps）语音 | ⚠️ 降级可达 | Opus 低码率 + 扩大缓冲 + 半双工/按键说话兜底；视频先降帧再降分辨率，极弱网停图保语音 |
| 30fps 双向视频电话 / 实时数字人 | ❌ 不做 | 升级路径：RK3566/RK3588 Linux SBC 或 Android |
| 电池供电 + 摄像头常开 | ❌ 不建议 | 按需开启，USB 常供电 |
| 设备端大模型推理 / 自研模型 | ❌ 不做 | 端侧只做唤醒词/命令词/VAD/AEC |

---

## 2. 需求拆解与功能边界

### 2.1 MVP（必须实现）

1. **物理通话键**（首版优先）：起会话/结束/打断；**离线唤醒词可后置**（ESP-SR WakeNet）。
2. **全双工语音**：16kHz 流式上行、边收边播；**AI 播放期间麦克风持续采集上传**（realtime 路径，§4.3）；服务端 VAD 断句。
3. **自然打断**：本地 VAD 命中 → **≤50ms 本地停止/duck（不等云端确认）** → `response.cancel` → 取消确认即清缓冲；旧音频残留播放 = 0。
4. **AEC**：参考信号来自播放链路；杜绝自激与自打断。
5. **配网与鉴权**：SoftAP/BluFi；**OTA 引导 + 设备激活（§4.1）**；设备 token 可吊销；全链路 TLS。
6. **断线重连**：心跳 15–30s；首次快速重试 + 指数退避 + 随机抖动；**三层 Session ID 管理（§4.6）**。
7. **物理静音键**：静音保活事件（豆包 `input_audio_mute.commit`/`unmute`）。
8. **OTA 固件升级**：HTTPS + 签名 + 双分区回滚（经 OTA 引导接口下发 firmware URL）。

### 2.2 进阶

- **视频按需开启**：三种触发流程（物理视觉按键预开【推荐】/ 语音触发次轮补画 / AI 工具触发），见 §4.7；豆包 720p ≤2FPS 或 Qwen 480p+compact 1FPS 起步；帧间差异动态降帧；弱网先保音频。
- **表情屏**：LVGL 9 + SPI LCD。
- **模型增强**：FC/MCP、联网搜索（豆包 Custom 快约 350ms）、热词、方言、唱歌、音色复刻。
- **Gateway 能力**：多供应商切换、usage 计量看板 + 限额熔断、延迟打点、会话摘要重建、说话人识别。
- **Realtime 与 Agent 分离**：工具授权在服务端、异步不阻塞语音通道（§4.8）。

### 2.3 明确不做

30fps 视频流上行；设备端大模型推理/自研；S3 完整 WebRTC 栈；电池常开摄像头；多设备 Mesh；云端长期密钥入量产固件。

---

## 3. 国内模型选型与订阅建议

### 3.1 路线对比

| 维度 | 端到端 Realtime（主路径） | 级联 ASR+LLM+TTS（兜底） |
|---|---|---|
| 首响 | ≈0.9–1.6s（含转码，调优目标，待实测） | ≈1.2–2.5s |
| 打断/全双工 | 服务端托管 + 设备本地先停 | 需自建 VAD/取消/中止 |
| 拟人度 | 高（副语言保留） | 中 |
| 成本 | ¥0.03–0.65/分钟量级 | ≈¥0.022–0.025/分钟（§3.3） |
| 故障回退 | — | **降级为半双工/按键说话模式** |

### 3.2 端到端方案对比（2026-12-13 核实）

| 方案 | 协议 / 音频 | 视频 | 打断 / VAD | 上下文 / 会话限制 | 并发 / 限流 | 计费 | 定位 |
|---|---|---|---|---|---|---|---|
| **豆包 Doubao-Seed-Realtime-1.0** | WSS `openspeech.bytedance.com/api/v3/realtime`，`X-Api-Key`，model=`1.3.0.0`；JSON 文本帧 + Base64；入 PCM16k/speech_opus（**20ms/640B 严格实时 pacing**），出 pcm_s16le/ogg_opus @24k | ≤2FPS 硬上限（超帧丢弃、**不按帧计费**）；推荐 720p q75 ≤100KB/帧；`input_image_buffer.append` 与音频同 WS 并行，**会话中途可开关（计费切分待实测 C-2）** | Seeduplex 全双工底座；`response.cancel`；**canceled=打断确认（不含用量），done=自然结束携带用量**；状态机只认 created/canceled/done | instructions+历史+FC 合计 64K tokens；`session.id` 接续 | 默认并发 5（对应模型/账户配置，可购叠加包） | 语音 ¥0.2/分钟；视频 ¥0.4/分钟（含语音）；>0.5fps 视频时长=通话时长，≤0.5fps 每帧折算 2 秒；资源包 100 分钟 ¥19.6；视频 1:2 抵扣 | 体验/视频/预算可预测首选候选 |
| **Qwen3.8-Omni-Flash-Realtime** | WS/WebRTC/AOQ 三协议；ESP32 经 Gateway 用 WSS：`wss://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime?model=…`，Bearer；入 PCM16k（1/2/4 声道），出 PCM24k | JPG 480p/720p 建议（≤1080p）、1 张/秒；`input_image_buffer.append`（**须先发过音频**）；**VAD 模式本轮图像须在 `speech_stopped` 前发送**；**compact 须首段音频前配置、开始后不可改** | server_vad（示例 silence 800–900ms）/ semantic_vad / semantic_vad_ec（语义判停，无固定阈值）；**取消后响应语义官方未明示，P0 实测（C-1）** | 单会话 ≤120 分钟；上下文音频 100 轮/600s、视频 50 轮/240s（超限丢更早历史，≠每请求满 600s）；输入 196608 截断 | **建连 60 次/分钟**（控制台 count_limit 60/60s；官方限流文档以 RPM 口径、可能按秒级 RPS 执行；同连接多轮不重复计建连）；TPM 2M/分钟；**公开文档未单列并发连接数上限；控制台元数据 `ws_concurrency_limit=100`，适用范围待确认（C-4）** | 音频入 ¥6/M（7 token/s）、音频出 ¥12/M（12.5 token/s）、文本出 ¥4.5/M、文本/图片/视频入 ¥1.5/M（32×32px=1 token，4–1280/图）；历史全模态逐轮重复计费 | 成本/生态备选候选 |
| **GLM-Realtime-Flash / Air** | WSS `open.bigmodel.cn/api/paas/v4/realtime`；入 pcm/wav 16k/24k（≤50QPS，100ms/帧），出 pcm24k | `video_passive/video`，`append_video_frame` base64 JPG；video 模式 commit 前须 ≥1 帧 | server_vad / client_vad | 语音 8K（约 20 轮）/视频 32K；记忆 2 分钟 | V0=5 | Flash 音频 ¥0.18/分钟、视频 ¥1.2/分钟；Air ¥0.3/¥2.1 | 第三备选 |
| **StepAudio 3 Realtime** | WS；内置 ASR/VAD/上下文 | 语音为主 | 全双工 + 附和识别 + 话权协调、边想边说 | 见官网 | 见官网 | ¥0.65/会话分钟（双方计时，不足 1 秒按 1 秒） | 体验对照 |
| 豆包旧版 O2.0/SC2.0 | 同族 WS；12K | 无 | 支持 | — | — | 音频入 ¥80/M、出 ¥300/M、缓存入 ¥5/M | 已收敛，新设计不用 |
| MiniMax / 讯飞 | 未核实到公开 Realtime 细节，以官网为准 | — | — | — | — | — | 讯飞可作级联备选 |

### 3.3 级联兜底价格与测算依据（百炼核实）

| 环节 | 模型 | 价格 | 每分钟测算（用户 25s + AI 35s） |
|---|---|---|---|
| ASR | paraformer-realtime-v2 | ¥0.00024/秒 | 25s ≈ ¥0.006 |
| LLM | qwen-flash-character（示例） | 入 ¥0.25/M、出 ¥1.5/M | 入 ~8k + 出 ~300 token ≈ ¥0.0025 |
| TTS | cosyvoice-v3.5-flash | ¥0.8/万字符 | ~175 字 ≈ ¥0.014 |
| 合计 | | | **≈¥0.022–0.025/分钟 → ¥20–23/月** |

xiaozhi-server 现成配置（README 核实）：入门全免费 = FunASR(本地)+glm-4-flash+EdgeTTS；流式 = 讯飞 ASR+qwen-flash+火山 TTS。均为级联，仅作体验与兜底（兜底=半双工/按键说话）。

### 3.4 月成本模型（分模态 + 假设显式化）

**统一假设**：每天 30 分钟 = 900 分钟/月；每分钟用户 25s + AI 35s；视频每天 10 分钟。

#### 3.4.1 Qwen 费用公式与假设推导

```
Cost(元) = ( 6×A_in + 1.5×T_in + 1.5×V_in + 12×A_out + 4.5×T_out ) / 1,000,000
```

| 变量 | 推导假设（规划值，P0 以 usage 实测替换） |
|---|---|
| `A_in` | 上下文音频秒数 × 7；**稳态上限 600s → 4200/响应**（长会话触顶后；短会话远低于此） |
| `T_in` | 系统提示词 ≈300–500 + 转写历史 ≈200 token/分钟 × 已进行分钟数（受 100 轮截断）→ 10–30 分钟会话约 1000–2500/响应 |
| `V_in` | 图像 32×32px=1 token（720p≈900、480p≈300；compact=1/4）× 上下文内帧数（视频上限 240s/50 轮） |
| `A_out` | 35s/分钟 × 12.5 ≈ 437.5/分钟 |
| `T_out` | 中文语速 4–5 字/秒 × 35s ≈ 140–175 字/分钟 ÷ ~1.25 字/token ≈ **110–140/分钟** |

**会话长度敏感性（4 轮/分钟，规划估算）**：

| 使用模式 | 上下文特征 | 折算/分钟 | 月成本 |
|---|---|---|---|
| 短会话 3–5 分钟/次 | 音频上下文均值 ~100–190s，未触顶 | ≈¥0.035 | **≈¥30–40** |
| 中等会话 10 分钟/次 | 末段触顶 600s | ≈¥0.064 | **≈¥55–65** |
| 长会话 30 分钟/次 | 大部分时间稳态 4200 token/响应 | ≈¥0.106 | **≈¥95–110** |
| 长会话 6 轮/分钟 | 稳态 + 高频 | ≈¥0.18 | **≈¥155–165** |
| 长会话 + 每 10–15 分钟摘要重建 | 上下文周期性清零 | 预计降至短–中区间 | **降幅待实测（C-8），不作预算承诺** |

> **口径说明**：v1.2 的 ¥55–160 偏重长会话稳态（保守上界）；本版补短会话下界，**整体规划区间 ≈¥30–160/月**。这不是"平均消费者确定账单"，最终一律以 `response.done.usage` 分项（`input_tokens_details{audio_tokens,text_tokens}`、`output_tokens_details`）代入公式 + 控制台对账冻结。历史估算修正史：外部 ¥15.9（漏算 AI 音频历史计费，严重低估）→ v1.1 ¥60–220（文本按音频价计，偏高）→ v1.2 ¥55–160（长会话偏保守）→ v1.2.1 ¥30–160（分会话长度）。

#### 3.4.2 豆包费用

| 场景 | 月成本 | 性质 |
|---|---|---|
| 纯语音 900 分钟 | **基准预计 ¥180**（按量线性，无封顶） | 单价已核实 |
| 语音 600 + 视频 300 | ≈¥240 | **估算**：官方示例已证明会话内分段计费；中途开/关摄像头（>0.5fps）切分待专项实测（C-2） |
| 全视频 900 | ≈¥360 | 单价已核实 |

#### 3.4.3 视频成本对比

| 方案 | 规则 | 连续视频 300 分钟/月 |
|---|---|---|
| 豆包视频 | ¥0.4/分钟，帧不单独计费 | ¥120，可预测（混合切分待实测） |
| Qwen 720p@1FPS 常开 | 视频上下文触顶后每响应含至多 ≈5.4 万图像 token（compact） | ≈¥90–135+，可能反超豆包（估算） |
| Qwen 480p+compact+按需 | 帧 ≈75 token（compact）、占空比低 | ≈¥15–45，最省但需策略（估算） |

#### 3.4.4 其他与费用控制

级联 ≈¥20–23/月；服务器 ¥0–100/月（2C2G ≈¥40–60、2C4G ≈¥60–100，外部引用部署文档）；费用监控为 Gateway 一等能力（§4.9），业务/基础设施费用分列；百炼"免费额度用完即停"（新人通常 100 万 token/模型、90 天）；豆包先购 100 分钟 ¥19.6 验证，实测稳定前不买大资源包；均为按量+资源包，无月费订阅；App 会员 ≠ API 额度。

### 3.5 选型结论

双轨 A/B（P0，§5.5）定主备：体验/视频/预算可预测 → 豆包；低轮次/短会话、成本敏感、百炼生态 → Qwen；两家适配器都留。GLM-Flash 第三备选，StepAudio3 体验对照。

---

## 4. 系统架构设计

### 4.1 设备 ↔ Gateway：XiaoZhi 协议兼容层（v1.2.1 新增，P0 级）

**xiaozhi 固件不是"开机直连 WS"**，标准引导流程（`docs/ota.md` 原文核实）：

```
ESP32 启动
  → POST {ota_url}/xiaozhi/ota/        （身份/固件版本/能力上报，请求布局 version=2）
  ← 连接配置：websocket.url / websocket.token / 音频封包 version / 可选 firmware URL / 可选 activation
  → 若返回 activation：设备播报/显示激活码 → 用户在控制台绑定 → POST …/activate（challenge）
      200=激活完成 → 重新 POST OTA 获取配置；202≠激活成功
  → WSS 连接 websocket.url（Authorization: Bearer <token>）
  → WS hello 握手 → 音频通道打开 → 交互
```

**Gateway 必须实现的兼容层模块**：

| 模块 | 要点（已核实） |
|---|---|
| OTA Configuration API | `POST /xiaozhi/ota/`；前缀可部署自定义（固件用 NVS 保存的 `wifi.ota_url`，否则 `CONFIG_OTA_URL`）；请求头 `Client-Id`（固件实例 UUID v4，必填）；上报运行固件/分区/能力；响应含 `websocket{url,token,version}`、可选 `firmware`、`activation`；配置存 NVS 重连复用 |
| Device Activation API | `POST /xiaozhi/ota/activate`；code 展示给用户绑定、challenge 进入激活路径；已绑定设备 normally 无 activation 对象；200 完成 / 202 非成功 |
| WS 握手鉴权 | 请求头 `Authorization: Bearer <token>`、`Protocol-Version`、`Device-Id`（MAC）、`Client-Id`（UUID，NVS 擦除/重刷会重置）；hello 超时默认 10s |
| 音频参数协商 | 设备 hello：`opus / 16000 / 1ch / frame_duration 60ms`（`OPUS_FRAME_DURATION_MS`）；**服务端 hello 可回 `opus / 24000 / 1ch / 60ms`**，设备解码后若与输出采样率不同会自行重采样 |
| 二进制封包版本 | v1=裸 Opus（默认）；v2=BinaryProtocol2（type/version/length+payload）；v3=BinaryProtocol3；由 OTA 响应 `websocket.version` 选择，Gateway 必须按协商版本封包 |
| 设备 token 管理 | 签发/绑定/吊销/轮换；与厂商 Key 严格隔离 |

> 实现方式：**A（推荐）Gateway 实现兼容 API，固件核心通信逻辑零修改**；B（仅原型）改固件写死地址。P2 退出条件包含"未修改核心通信逻辑的固件经自建 Gateway 完成启动/配置/激活/WS 连接"。

### 4.2 音频数据链路：双向转码（v1.2.1 显式化，P0 级）

**v1.2 的"下行统一请求 pcm_s16le@24k"仅指 Gateway↔云端一段；设备段必须是 Opus 二进制帧。** 完整链路：

```
上行：麦克风 → AFE(AEC/NS/AGC) → Opus 编码 16kHz/60ms
      → xiaozhi 二进制帧(v1/v2/v3) → Gateway
      → Opus 解码 → PCM 16kHz 环形缓冲
      → 按供应商拆帧重排：豆包 20ms/640B 严格 pacing；Qwen/GLM ≈100ms 块
      → Base64 → JSON 事件 input_audio_buffer.append → 云端

下行：云端 audio.delta（Base64 PCM 24kHz）
      → Gateway Base64 解码 → PCM 24kHz 缓冲
      → Opus 编码 24kHz/60ms（服务端 hello 声明 24000，设备解码后自行重采样）
      → xiaozhi 二进制帧（按协商 version）→ 设备
      → Opus 解码 →（重采样）→ I2S 播放
```

**关键协议语义（`docs/websocket.md` 核实）**：
- 服务端先下发 `{"type":"tts","state":"start"}` 再推音频二进制帧；`sentence_start` 携带字幕文本；`state:"stop"` 结束。
- **设备处于 listening 状态时收到的二进制音频帧会被丢弃** → Gateway 必须先发 tts start 使设备进入 speaking 态再推音频。
- **标准路径：tts start → 设备停止麦克风上传（半双工）**；全双工必须走 realtime 路径（§4.3）。
- `{"type":"abort"}` 中止当前 TTS 播放/语音通道 → 用作打断的设备侧指令。
- 转码引入的延迟（60ms 帧积累、解码/编码、拆帧 pacing）**必须计入 §5.2 预算并实测**。

### 4.3 全双工路径与设备状态机（v1.2.1 新增，P0 级）

**问题**：xiaozhi 标准状态机 `Listening →(tts start)→ Speaking（停麦）→(tts stop)→ Listening` 是半双工。README 声明"AEC 参考 + 端到端 Realtime 支持全双工"，`listen.mode` 定义了 `realtime`，但**不能仅凭字段假定所有固件配置都持续采集**。

**要求**：
1. 确认固件 realtime 音频路径：AI 播放期间麦克风持续采集、AFE 持续 AEC、Opus 持续上行；Gateway 在 realtime 会话中不得以 tts start/stop 切断采集。
2. **P2/P3 专项测试**：Realtime 会话中 AI 播音 → 抓包确认上行 Opus 未中断 → 用户插话 → 本地 ≤50ms 停播 → Gateway cancel 云端 → 确认取消 → 新一轮。若播放期间上行被停，需修改固件实时模式/音频任务调度（计入工期）。
3. **设备状态四维解耦**（不再用单一 LISTENING/SPEAKING 描述所有任务）：

| 状态维度 | 状态 |
|---|---|
| Session | IDLE / CONNECTING / ACTIVE / RECONNECTING |
| Capture | STOPPED / CAPTURING / MUTED |
| Playback | STOPPED / BUFFERING / PLAYING / FLUSHING |
| Model | THINKING / RESPONDING / CANCELED |

全双工 = Capture=CAPTURING 与 Playback=PLAYING 可并存；打断 = Playback→FLUSHING（本地先行）+ Model→CANCELED（云端异步）。

### 4.4 归一化事件层（厂商语义差异吸收）

```
厂商事件 → Realtime Adapter → 归一化事件 → 设备状态机 / Usage Meter
  RESPONSE_STARTED / RESPONSE_CANCEL_ACK / RESPONSE_FINISHED / USAGE_REPORTED
```

- 豆包：`response.done` 携带用量；`response.canceled` 为打断确认**不含用量**；取消确认即 flush，用量以最终携带 usage 的事件为准。
- Qwen：取消后语义官方未明示（status 枚举 completed/failed/in_progress/incomplete），**P0 实测后写规格（C-1），不照抄 OpenAI 语义**。
- 设备侧打断不等云端：本地 VAD → 立即停播/abort → 云端 cancel 异步确认。

### 4.5 部署形态与架构图

| 形态 | 链路 | 适用 |
|---|---|---|
| A 官方托管 | 设备 → xiaozhi.me → Qwen 实时 | P1 零成本基线 |
| **B 自建 Gateway（推荐）** | 设备 → Gateway（兼容层+转码+计量）→ 厂商 Realtime | 目标形态 |
| C 设备直连 | 设备 → 厂商 WSS | 个人单台自用（Key 入 NVS 加密，明示物理提取风险） |

```mermaid
flowchart LR
  subgraph DEV["ESP32-S3（xiaozhi 固件 / IDF 6.1）"]
    MIC["I2S 麦克风"] --> AFE["ESP-SR AFE：AEC/NS/VAD/AGC"]
    AFE --> OPUSE["Opus 编码 16k/60ms"]
    OPUSE --> WSC["WSS 客户端（Bearer token / v1-v3 二进制封包）"]
    BTN["通话/静音/视觉按键"] --> FSM["四维状态机 Session/Capture/Playback/Model"]
    WAKE["WakeNet（可后置）"] --> FSM
    FSM --> WSC
    CAM["OV5640（默认关闭，按键预开）"] --> FS["帧调度 ≤2FPS 动态降帧"] --> WSC
    WSC --> OPUSD["Opus 解码 24k →（重采样）"] --> JB["自适应抖动缓冲 60–120ms"] --> SPK["I2S 功放+扬声器"]
    OPUSD -. "播放参考" .-> AFE
    UI["LVGL 表情屏"] --- FSM
  end

  WSC <-->|"xiaozhi WS：Opus 二进制 + JSON 控制"| GW

  subgraph GW["轻量 Realtime Gateway"]
    COMPAT["XiaoZhi 兼容层：POST /xiaozhi/ota/ + /activate + WS hello + token 管理 + firmware 下发"]
    AUTH["Device Auth / 三层 Session 管理 / 摘要重建"]
    TX["上行：Opus 解码 → PCM16k → 拆帧 20/100ms pacing → Base64 JSON"]
    RX["下行：PCM24k Base64 → Opus 编码 24k/60ms → 二进制封包（先 tts start）"]
    NORM["归一化事件：STARTED / CANCEL_ACK / FINISHED / USAGE_REPORTED"]
    METER["Usage Meter：usage 分项 + 图像估算对账 / 限额熔断"]
    ROUTE["供应商路由 / 故障降级（半双工/按键说话）"]
    COMPAT --> AUTH --> TX
    RX --> NORM --> METER
    TX --> ROUTE
    ROUTE --> RX
    SEC["安全加固 / 日志脱敏 / 延迟打点"] --- AUTH
  end

  ROUTE <-->|"WSS + X-Api-Key"| DB["豆包 Seed-Realtime-1.0"]
  ROUTE <-->|"WSS + Bearer"| QW["Qwen3.8-Omni-Flash-Realtime"]
  ROUTE <-->|"WSS"| GLM["GLM-Realtime-Flash"]
  ROUTE -.->|"降级"| CAS["级联 ASR→LLM→TTS"]
  ROUTE -.->|"FC/MCP 异步+授权"| AGENT["业务 Agent"]
  KEYS["厂商 Key：环境变量/KMS，不入固件"] --> ROUTE
```

### 4.6 会话与三层 Session ID（v1.2.1 新增）

```
Device Session ID（设备↔Gateway，断线重连保持）
   └── Gateway Session ID（业务会话：摘要/记忆/计量归属）
         ├── Qwen Vendor Session（≤120 分钟；重连≠上下文自动恢复）
         └── Doubao Vendor Session（session.id 可接续，有效性以实测为准）
```

- 设备断网重连：恢复 Device Session；**Vendor Session 按需重建**——豆包尝试 `session.id` 接续，Qwen 新建会话 + 注入 Gateway 摘要/记忆；不得假定厂商上下文自动恢复。
- 各供应商限制对策：豆包 64K 合计 → 摘要滚动；Qwen 120 分钟 → 提前主动重建 + 每 10–15 分钟摘要重建（控成本）；GLM 8K/2 分钟 → 摘要 + 记忆模块。
- 密钥安全：厂商 Key 仅存 Gateway；设备 token 激活签发/可吊销；NVS 加密 + Flash Encryption + Secure Boot v2；密钥不入源码/日志/提交；音频默认不落盘。

### 4.7 视频开启流程与 Qwen 时序约束（v1.2.1 修正）

**已核实的 Qwen 硬约束**：`representation_compact="normal"` 须在**首段音频前**配置、开始输入后**不得修改**；VAD 模式下**本轮图像应在 `input_audio_buffer.speech_stopped` 前发送**（服务端检测到语音结束即自动提交音频+图片并触发响应）。

→ **"用户说完'看看这个'之后才开摄像头，画面进不了当轮响应"**。三种触发流程：

| 触发方式 | 流程 | 说明 |
|---|---|---|
| **物理视觉按键（推荐默认）** | 按键 → 摄像头预热开启 → 用户再提问 → 帧随本轮音频在 speech_stopped 前上行 | 避免多一轮交互；compact 在会话建立时（首段音频前）一次性配置 |
| 语音触发 | 识别视觉意图 → 开摄像头 → **提示用户继续说/下一轮补画** → 帧进入新一轮 | 明确告知"画面将在下一轮生效"，不假装当轮可见 |
| AI 工具触发 | FC 开摄像头（异步、授权）→ 帧入后续轮次 | 遵守 §4.8 不阻塞约束 |

豆包：视频帧为独立 ≤2FPS 流，会话中途可开关（**计费切分待 C-2 实测**）；720p q75 ≤100KB/帧；静止降帧 0.5–1FPS；弱网先停图保音频。

### 4.8 Agent / MCP 调用生命周期

超时必备；长任务异步任务 ID（先语音告知"正在处理"）；授权在服务端（语音指令不构成授权）；失败转译为模型可理解错误；高风险操作二次确认；**Realtime 会话不被工具执行阻塞**。

### 4.9 费用监控：Gateway 一等能力（v1.2.1 修正 usage 口径）

| 维度 | 统计内容 |
|---|---|
| 设备 | Device ID / 用户 / 型号 / 固件版本 |
| 会话 | 时长、语音/视频分钟、重建次数 |
| 模型 | 各供应商调用量对比 |
| 输入 | **音频/文本：取 usage.input_tokens_details 实际字段**；**图像/视频：无文档化分项字段，按 32×32 规则 × 帧数估算，与控制台账单对账；若已并入其他输入 token 不得重复累加** |
| 输出 | 音频/文本：usage.output_tokens_details |
| 性能 | 首响 P50/P95、本地停播时延、云端取消确认时延、欠载、重连 |
| 费用 | 每轮/分钟/日/月；**业务费用与基础设施费用分列** |

告警熔断：日/月阈值 → 告警 → 超限拒绝新会话并语音提示；定期对账。

### 4.10 Gateway 实现选型与工期界定

| 选项 | 内容 | 工期 |
|---|---|---|
| **轻量 Gateway（推荐先行）** | 兼容层（OTA/activate/hello/封包）+ 双向转码 + 归一化事件 + Session 管理 + Usage Meter；Go/Python asyncio；Docker | **单模型 PoC ≈1–2 周**（不含生产加固/多模型路由/视频生产链路） |
| fork xiaozhi-server + 适配器 | 复用管理台/MCP/声纹/记忆；README 无原生 Realtime 适配 | 适配器 PoC 1–2 周 + 集成另计（P5 评估） |

> **安全硬约束（README 原文）**："本项目功能未完善，且未通过网络安全测评，请勿在生产环境中使用。" 鉴权/TLS/隔离/权限/依赖扫描/渗透自查必须自行加固并计入工期。

---

## 5. 延迟预算与流畅性优化

### 5.1 分阶段目标（优化目标，非已验证结论）

| 指标 | PoC/真机初版门槛 | 打磨后验收 |
|---|---|---|
| 首响 | P50 ≤1.2s，P95 ≤2.0s | **P50 ≤1.0s，P95 ≤1.8s**（达不到如实修订） |
| **本地停止 AI 播放** | ≤100ms | **P95 ≤50ms（不等云端确认）** |
| **云端响应取消确认** | ≤500ms | **P95 ≤300ms** |
| 打断成功率 / 旧音频残留 | ≥90% / 0 | **≥95%（≥100 次）/ 0 次** |
| 播放卡顿率 | <2% | **<1%** |

### 5.2 首响链路定义与预算（v1.2.1 含 Gateway 转码）

采集/AFE 与说话重叠不计入；**xiaozhi 60ms Opus 帧积累与 Gateway 转码必须计入**：

```
T首响 = T末帧积累+上行 + T_Gateway上行转码 + T_VAD判停 + T_模型首包
        + T_下行 + T_Gateway下行转码封包 + T_播放预缓冲 + T_起播
```

| 环节 | 预算 | 说明 |
|---|---|---|
| 末帧积累 + 上行 | 60–110ms | 60ms Opus 帧周期（可改 `OPUS_FRAME_DURATION_MS` 缩小，代价码率/开销）+ 网络 15–50ms |
| Gateway 上行转码 | 5–70ms | Opus 解码 ~1–5ms + 豆包 20ms 拆帧等待 0–60ms + pacing；Qwen/GLM 100ms 块按到达转发 |
| **VAD 判停（主导项）** | server_vad 调优 500–600ms（默认示例 800–900）；semantic_vad 语义决定、实测分布 | 调短须测截断率 |
| 模型首音频包 | 250–600ms | 避免长推理；人设/热词预置 |
| 下行 | 15–50ms | 同地域云 |
| Gateway 下行转码封包 | 10–40ms | PCM24k → Opus 编码 60ms 帧 + 封包（首包可提前编码不等整帧） |
| 播放预缓冲 | 40–100ms | 自适应 60–120ms |
| 起播（解码+重采样+I2S） | 10–30ms | 首包即播 |
| **合计（调优后）** | **≈890–1600ms** | 不调 VAD ≈1.1–1.9s；**P50 ≤1.0s 为紧目标**，依赖 VAD 调优 + 首包实测 + 转码优化（如 20/40ms 帧、首包提前编码） |

> v1.2 的 ≈830–1430ms 未含 Gateway 转码与 60ms 帧积累，本版修正。所有数字以 §5.5 打点实测为准。

### 5.3 四臂 VAD A/B（P0）

| 方案 | 指标 |
|---|---|
| server_vad 800ms | 首响分布、截断率 |
| server_vad 500ms | 首响分布、截断率 |
| semantic_vad | 首响分布、漏判率、附和过滤 |
| semantic_vad_ec | 打断能力、连续对话自然度 |

不得为 1s 首响牺牲正常停顿；以"首响+截断/漏判"联合最优定参。

### 5.4 优化清单

按供应商 pacing；自适应抖动（欠载拉伸、丢过期音频）；Opus FEC/DTX；AEC 参考对齐 + 麦-喇叭隔离 ≥3cm；**打断本地先行（≤50ms）→ abort/flush → 云端 cancel 异步**；重连（首次快速 + 退避 + 抖动 + 三层 Session）；弱网降级链；首包加速（Custom 搜索、关深度推理、下行首包提前编码）；摘要重建；**转码优化（帧长 20/40ms 评估、零拷贝缓冲、核绑定）**。

### 5.5 实测方法

- **三点打点**：设备（VAD 结束→首次 I2S 写入）；Gateway（上行末包→下行首 delta；**另记转码入/出时间戳**）；云端事件时间戳。50 轮 P50/P95。
- **打断 ≥100 次**：分列本地停播时延 / 云端取消确认时延 / 成功率 / 旧音频残留（必须 0）。
- **usage 校准**：每轮分项代入公式；图像估算 vs 控制台对账。
- **双工路径验证**：AI 播音期间抓包确认上行未断（C-10）。
- **长稳**：8h + 24h soak；heap（含最大连续空闲块、DMA 可用内存）。
- **PC 模拟器五项验证（买板前，P2 里程碑）**：① xiaozhi 协议（OTA 引导+hello+封包）连通 Gateway；② Opus↔PCM 双向转码正确；③ Realtime 持续双工；④ 插话本地停播+云端取消正确；⑤ usage 分项与账单一致。**PC 闭环不能替代真机 AEC/DMA/播放缓冲测试。**

---

## 6. 硬件与固件方案

### 6.1 板卡路线（先买一块；版本核对后下单）

> 2026-12-14 更新：本节 BOX-3/Korvo-2 路线已被 99 元半成品套件取代，见 `docs/hardware-procurement.md` §9；以下内容保留为历史对比。

已核实 xiaozhi `main/boards/espressif/` 配置：`esp32-s3-box-3`、`esp32-s3-box(-lite)`、**`esp32-s3-korvo-2-v3.0`**（及 rndis）、`esp32-s3-lcd-ev-board(-2)`、`esp32-p4-function-ev-board`、`esp32-s31-korvo-1`、`esp32-s31-function-coreboard-1`、`esp-mosaico` 等。

| 路线 | 配置 | 参考价 | 说明 |
|---|---|---|---|
| ① **首板：BOX-3** | 屏+麦+扬声器+外壳按键；AEC 配置见官方板型文档；**固件配置直接存在** | ¥349（官方样品参考，外部引用，下单复核） | 无版本歧义，开箱验证 |
| ① 备选：Korvo-2 | 双麦+codec+屏/摄像头接口+TF，16+8MB；扬声器另购 | ¥329（同上） | **⚠️ 固件仅 V3.0 配置，在售 V3.1**，执行下方核对清单 |
| ② DIY | S3-DevKitC-1-N16R8 + INMP441 + MAX98357A + 喇叭 | 见 §6.2 分档 | xiaozhi 面包板教程 |
| ③ 视频/大屏（P4 阶段再买） | P4X-C5-Function-EV（32MB PSRAM、7" 触摸、MIPI、C5 双频 WiFi6）；P4X-EYE | ¥399 起（官方参考，外部引用） | 区分 C6 版（2.4G）/C5 版（双频）；外设支持核对 |
| ④ 观察 | S31-Korvo-1 / Function-CoreBoard-1（配置已核实）；模组 N16R16V | 待询（模组参考 $6.2） | IDF 6.1，生态较新 |

**Korvo-2 下单前核对清单（C-3）**：固件是否支持 V3.1（或 V3.0 配置实测可用）；GPIO/Codec 初始化差异；AEC 参考回采链路；扬声器输出链路（另购/焊接）；摄像头接口与模块匹配。无法确认 → 选 BOX-3。

### 6.2 DIY BOM 分档（v1.2.1 重算，逐项可复核）

基础项：主控 ¥50–80 + 功放/喇叭 ¥13–25 + 电源 ¥10–25 + 杂项 ¥15–30 = **¥88–160**。

| 档位 | 构成 | 合计 |
|---|---|---|
| **最小语音**（单麦，无 codec/屏/摄像头） | 基础 + INMP441×1（¥8–15） | **¥96–175** |
| **推荐语音**（双麦 + codec，AEC 更稳） | 基础 + 麦×2（¥16–30）+ ES8311（¥15–30） | **¥119–220** |
| **语音+视觉+屏** | 推荐语音 + OV5640（¥35–60）+ 1.85" ST7789（¥25–40） | **¥179–320** |

> v1.2 的"全配 ¥160–280 / 纯语音 ¥80–140"为加总错误（漏计麦克风数量/codec/电源/杂项），本版废弃。摄像头 JPEG 由传感器输出（S3 无硬件 JPEG 编码）；弱网备选 OV2640（VGA，¥15–25）。

### 6.3 固件技术栈

| 层 | 选型 |
|---|---|
| SDK | **ESP-IDF v6.0.1+，锁定 release/v6.1 的具体 commit**（5.x 不支持；S31 需 6.1） |
| 语音前端 | ESP-SR 2.4.x（WakeNet/MultiNet/AFE）；`CONFIG_USE_SERVER_AEC` 等编译配置与板型匹配；无 codec 回采时可用软件 PCM 参考（ESP-SR `AEC_MODE_FD_LOW_COST`），见 `docs/aec-full-duplex-poc.md` |
| 编解码 | libopus（xiaozhi 已集成）；`OPUS_FRAME_DURATION_MS` 默认 60ms（转码延迟优化时评估 20/40ms） |
| 传输 | esp_websocket_client + mbedTLS；cJSON（PSRAM 钩子）+ base64 |
| 音频 | I2S DMA 双缓冲；设备解码后按输出采样率重采样（协议已支持 24k 下行） |
| 摄像头 | esp32-camera（S3 DVP）/ esp_video（P4 MIPI）；默认关闭 |
| UI | LVGL 9 |
| 系统 | FreeRTOS 双核分工；音频任务不被网络阻塞；看门狗；heap 监控；NVS/Flash 加密 + Secure Boot v2；OTA 回滚 |

### 6.4 内存 / 带宽 / 网络验收

| 区域 | 目标 |
|---|---|
| 内部 SRAM | 稳态空闲 ≥80KB；**记录最大连续空闲块 + DMA 可用内存**（碎片化） |
| PSRAM 8MB | 峰值 ≤4MB（音频环形 0.5–1MB、抖动 0.3–1MB、JPEG 双缓冲 200–400KB、LVGL ~300KB、Opus ~50KB、JSON/Base64 峰值 ~200KB） |

| 场景 | 网络验收（工程条件，非厂商 SLA） |
|---|---|
| 实时语音 | 稳定上行 ≥1Mbps |
| 720p@2FPS 视觉 | **稳定上行 ≥3Mbps**（理论负载 ≈1.8–2.5Mbps 含 Base64 膨胀与音频） |
| 弱网视频 | 先降 FPS 再降分辨率 |
| 极弱网 | 停图保语音 |

### 6.5 开源复用边界与版本冻结

| 类别 | 内容 |
|---|---|
| 直接复用 | I2S/AFE/Opus/WS-MQTT/配网/屏幕按键/OTA/设备协议（xiaozhi-esp32，MIT） |
| 复用后扩展 | MCP → 自己的 Agent（服务端授权、异步）；表情/唤醒词资产 |
| 必须自研 | **XiaoZhi 兼容层 + 双向转码 + 归一化事件 + 三层 Session + Usage Meter**（PoC 1–2 周界定见 §4.10）；安全加固 |
| 首版不做 | 手机 APP、视频电话级媒体系统、唤醒词（可后置） |

**版本冻结清单（正式实施时记录入仓库/发布说明）**：xiaozhi Git commit SHA；ESP-IDF commit SHA（非仅分支名）；ESP-SR 组件版本；`dependencies.lock`；Board Revision；sdkconfig/编译配置；硬件 BOM 版本。

---

## 7. 实施路线图与验收标准

### 7.1 六阶段计划

> 2026-12-14 状态：P2/P2-L 已完成；P3 硬件已下单待收货；P0 待 Key；P4 暂缓（需换 CAM 板）。

| 阶段 | 周期 | 核心任务 | 退出条件（实测门槛） |
|---|---|---|---|
| **P0 模型 A/B** | 第 1 周 | PC 端 Qwen/豆包同条件压测；四臂 VAD；usage 分项账单；Qwen 取消语义实测（C-1） | 真实首响 P50/P95、打断数据、分模态成本表；定主备 |
| **P1 官方基线** | 第 1–2 周（并行） | 刷官方固件接 xiaozhi.me；不写固件体验完整交互；确认板卡版本下单（C-3） | 基线体验记录；板卡版本核对完成 |
| **P2 轻量 Gateway** | 第 2–4 周 | 兼容层（OTA/activate/hello/封包）+ 双向转码 + 归一化事件 + Usage Meter；**里程碑：PC 模拟 xiaozhi 设备跑通完整闭环（§5.5 五项）** | **未修改核心通信逻辑的固件协议经自建 Gateway 完成启动/配置/激活/WS 连接**；单模型完整通话；打断与用量正确；双工路径确认 |
| **P3 真机语音** | 第 4–7 周 | 相同 Gateway 接 ESP32-S3；AEC/弱网/重连/静音保活；VAD 定参；转码延迟优化 | 首响 P50 ≤1.0s / P95 ≤1.8s；本地停播 P95 ≤50ms、云端确认 P95 ≤300ms、成功率 ≥95%（100 次）、残留 0；卡顿 <1%；8h+24h soak；重连 ≤3s |
| **P4 视频视觉** | 第 8–11 周 | 摄像头联合压测（C-7）；豆包 720p@2FPS / Qwen 480p+compact；按键预开流程；**混合计费专项（C-2）** | 视觉标准集 **≥100 样本**（光照/距离/运动/文字）≥90%；上行 ≤2.5Mbps 且 ≥3Mbps 验收线通过；丢帧 <5%；视频账单实测确认 |
| **P5 Agent/产品化** | 第 12 周起 | MCP 异步/授权/高危确认；安全加固；OTA；费用看板；评估集成 xiaozhi-server；合规评估 | 安全自查、长稳、费用对账、对外服务合规结论 |

### 7.2 验收指标总表

| 指标 | 目标 | 测法 |
|---|---|---|
| 首响 | P50 ≤1.0s，P95 ≤1.8s | 三点打点 + 转码时间戳，50 轮 |
| **本地停播** | **P95 ≤50ms** | 插话→扬声器停止（本地打点） |
| **云端取消确认** | **P95 ≤300ms** | cancel→取消确认事件 |
| 打断成功率 / 残留 | ≥95% / **0 次** | ≥100 次脚本插话 |
| 卡顿率 | <1% | 10 分钟欠载统计 |
| 双工连续性 | AI 播音期间上行 Opus 不中断 | 抓包（C-10） |
| 唤醒（若启用） | ≥95%@1m / ≥85%@3m；误唤醒 <1/24h | 标准集 + 24h 环境 |
| 长稳 | 8h+24h 无崩溃；heap 波动 <5%；空闲 ≥80KB；最大连续块/DMA 内存无持续恶化 | soak + trace |
| 重连/重建 | ≤3s 接续；120 分钟前主动重建无感；Vendor Session 重建不丢业务记忆 | 断网注入 + 长谈 |
| 网络分场景 | 语音 ≥1Mbps / 视频 ≥3Mbps | 限速对照 |
| 视频 | 720p@2FPS、丢帧 <5%、负载 ≤2.5Mbps | 抓包 + 联合压测 |
| 视觉理解 | **≥100 样本** ≥90% | 光照/距离/运动/文字覆盖 |
| 内存 | PSRAM 峰值 ≤4MB | heap 统计 |
| 费用 | usage 校准后预算 ±20%；图像估算与账单对账一致 | Gateway vs 控制台 |

---

## 8. 风险预估与对策

| 风险 | 影响 | 缓解 |
|---|---|---|
| **固件标准路径停麦（半双工）** | 全双工目标落空 | §4.3 realtime 路径专项验证前置到 P2；必要时改固件音频调度（计入工期）；四维状态机 |
| **Gateway 兼容层缺失/封包版本错配** | 真机连不上、无声 | §4.1 兼容层为 P2 必做；OTA/hello/v1-v3 封包逐项对照协议文档；PC 模拟器先行 |
| **双向转码延迟/错误** | 首响超标、杂音/变速 | §4.2 显式链路 + §5.2 预算 + 打点；24k 下行 Opus（设备重采样）；帧长优化 |
| 内部 SRAM 不足/碎片 | 崩溃断流 | R8 PSRAM 强制；PSRAM 钩子；空闲/最大连续块/DMA 内存监控；heap poison |
| WiFi 抖动/2.4G 拥塞 | 卡顿 | 自适应抖动；FEC/DTX；降级链；双频/以太网备选 |
| 回声啸叫/自打断 | 体验崩坏 | AEC 参考对齐（硬件回采或软件 PCM 参考）；ESP-SR `AEC_MODE_FD_LOW_COST`；物理隔离；音量上限；半双工兜底；首板 AEC 配置明确 |
| 硬件版本错配（Korvo V3.1↔V3.0 配置） | 买错板 | C-3 清单前置；无法确认选 BOX-3 |
| 厂商事件语义差异 | 残留播放/漏计费 | 归一化事件层；取消即 flush；用量以最终 usage 事件为准；Qwen 取消语义 C-1 实测 |
| **图像 usage 无分项字段** | 成本统计失真 | 音频/文本用实际字段；图像按规则估算 + 账单对账；不重复累加（§4.9） |
| 费用估算失真 | 预算失控 | 分模态公式 + 会话长度敏感性 + usage 实测；限额熔断；免费额度用完即停；混合计费 C-2 |
| Qwen 上下文/会话限制 | 失忆/断连/重复计费 | 摘要重建 + 记忆模块；120 分钟提前重建；视频短会话 |
| **Qwen 视频时序约束** | 画面进不了当轮 | compact 首段音频前配置；帧在 speech_stopped 前发送；按键预开/次轮补画（§4.7） |
| 并发限流（豆包 5；Qwen 建连 60/min，WS 100 口径待确认） | 呼叫失败 | 排队+忙音；多厂商切换；多设备前确认口径（C-4） |
| 上行 pacing 违规（豆包） | 报错断连 | 20ms 严格 pacing；禁积压补发；静音保活 |
| 开源服务端安全 | 被攻击/泄钥 | 加固计入工期；Key 只存 Gateway；token 可吊销；加密+Secure Boot；diff 审查；日志脱敏 |
| 工期误读（PoC≠完整后端） | 排期失控 | §4.10 界定写明 |
| 隐私合规 | 法律风险 | 指示灯+物理遮挡；默认关闭；唤醒本地化；音频不落盘；TLS；对外服务需生成式 AI/算法备案评估（P5）；未成年人保护 |
| 协议/模型变更、免费额度到期、S31/P4 生态新 | 失效/突然计费/兼容坑 | 适配层隔离；版本钉住+**commit 冻结（§6.5）**；额度告警；主力 S3 |

---

## 附录 A：关键官方资料（2026-12-13 核实）

| 主题 | 链接 |
|---|---|
| **xiaozhi OTA 引导/激活协议** | https://github.com/78/xiaozhi-esp32/blob/main/docs/ota.md |
| **xiaozhi WebSocket 协议（hello/音频参数/二进制 v1-v3/listen 模式/tts 语义）** | https://github.com/78/xiaozhi-esp32/blob/main/docs/websocket.md |
| xiaozhi 板型目录 / 固件 / 自建服务端 | https://github.com/78/xiaozhi-esp32/tree/main/main/boards/espressif ｜ https://github.com/78/xiaozhi-esp32 ｜ https://github.com/xinnan-tech/xiaozhi-esp32-server |
| 豆包 Seed-Realtime / 接入必读 / Seeduplex / 计费 | https://docs.volcengine.com/docs/doubao-voice/seedrealtime?lang=zh ｜ https://docs.volcengine.com/docs/doubao-voice/access-must-read?lang=zh ｜ https://docs.volcengine.com/docs/doubao-voice/end-to-end-real-time-voice-full-duplex-version?lang=zh ｜ https://www.volcengine.com/docs/6561/1359370 |
| 百炼 Qwen-Omni-Realtime（Token/会话/VAD/compact/图像时序/usage） | https://docs.bailian.console.aliyun.com/zh/model-studio/realtime |
| 百炼限流 / 新人免费额度 | https://help.aliyun.com/zh/model-studio/rate-limit ｜ https://help.aliyun.com/zh/model-studio/new-free-quota |
| 智谱 GLM-Realtime / 定价 | https://docs.bigmodel.cn/cn/guide/models/sound-and-video/glm-realtime ｜ https://docs.bigmodel.cn/cn/guide/start/pricing |
| 阶跃 StepAudio 3 Realtime / 定价 | https://platform.stepfun.com/docs/zh/guides/models/stepaudio-3-realtime ｜ https://platform.stepfun.com/docs/zh/guides/pricing/details |
| ESP32-P4 / S31 / ESP-SR / ESP-IDF | https://www.espressif.com/en/products/socs/esp32-p4 ｜ https://www.espressif.com/en/products/socs/esp32-s31 ｜ https://github.com/espressif/esp-sr ｜ https://github.com/espressif/esp-idf |

## 附录 B：v1.2 → v1.2.1 修订记录（对应第二轮复审 12 项检查表）

| # | 修订 | 裁定依据 |
|---|---|---|
| 1 | **新增 §4.1 XiaoZhi 兼容层**：POST /xiaozhi/ota/ 与 /activate、Client-Id/Device-Id 头、websocket.url/token/version、激活 200/202 语义、NVS 复用；P2 退出条件加"未改固件核心通信逻辑完成引导" | 采纳 P0-1；docs/ota.md 原文核实 |
| 2 | **新增 §4.2 双向转码链路**：上行 Opus16k/60ms→解码→PCM16k→20/100ms 拆帧 pacing；下行 PCM24k→Opus 编码 24k/60ms→二进制封包；**服务端 hello 可声明 24000，设备解码后重采样（Gateway 下行无需重采样）**；tts start 先行、listening 态丢帧、abort 语义 | 采纳 P0-2；docs/websocket.md 核实。"架构矛盾"表述部分成立：v1.2 适配器已含 Opus↔PCM，但 pcm_s16le@24k 句未限定链路段、转码未显式化，本版修正 |
| 3 | **新增 §4.3 全双工路径验证 + 四维状态机**（Session/Capture/Playback/Model）；标准 tts start 停麦已核实；realtime 路径持续采集列为 P2/P3 专项（C-10） | 采纳 P0-3；websocket.md 状态机原文核实 |
| 4 | **§4.9 usage 口径修正**：音频/文本用实际字段；**图像/视频无文档化分项字段**（omni-realtime usage 示例仅 text/audio；video_tokens 仅见于 livetranslate/非实时文档）→ 规则估算 + 账单对账 + 防重复累加 | 采纳 P0-4；server-events.md 核实，v1.2 表述过度 |
| 5 | **§4.7 Qwen 视频时序**：compact 首段音频前配置且不可改；本轮图像须在 speech_stopped 前发送；三种触发流程（按键预开推荐/语音次轮补画/工具触发） | 采纳 P0-4 补充与 P1；realtime.md 原文核实 |
| 6 | **§3.2 并发口径**：建连 60 次/分钟（RPM 口径，可能秒级 RPS 执行，同连接多轮不重复计）；TPM 2M；公开文档未单列并发连接上限；ws_concurrency_limit=100 标注控制台元数据待确认 | 采纳 P1-1；rate-limit.md RPM 口径 + 控制台元数据核实 |
| 7 | **§3.4 费用假设显式化**：T_in/T_out 推导；会话长度敏感性表（短 ¥30–40 / 中 ¥55–65 / 长 ¥95–110 / 高频长 ¥155–165）；整体规划区间 ¥30–160；摘要重建降幅待实测 | 采纳 P1-2；v1.2 区间偏长会话稳态，补下界 |
| 8 | **§6.2 BOM 重算三档**：最小语音 ¥96–175 / 推荐语音 ¥119–220 / 全配 ¥179–320；v1.2 合计为加总错误，废弃 | 采纳 P1-3；逐项复核属实 |
| 9 | **§5.1/§7.2 打断指标拆分**：本地停播 P95 ≤50ms / 云端确认 P95 ≤300ms / 成功率 ≥95%（≥100 次）/ 残留 0；视觉样本 20→≥100（光照/距离/运动/文字） | 采纳 P1-4 |
| 10 | **§5.2 转码延迟预算**：60ms 帧积累 + Gateway 上下行转码计入，合计修正 ≈890–1600ms；P50 ≤1.0s 标注为紧目标 | 采纳 P1-5 |
| 11 | **§4.6 三层 Session ID**（Device/Gateway/Vendor）；重连≠厂商上下文自动恢复；豆包 id 接续 / Qwen 新建+摘要注入 | 采纳补充设计 2 |
| 12 | **§6.5 版本冻结清单**（双仓库 commit SHA、ESP-SR 版本、dependencies.lock、Board Revision、sdkconfig、BOM 版本）；§7 P2 里程碑=PC 模拟器五项验证（买板前）；视频按键预开默认 | 采纳补充设计 1/3 与第七节 |

## 附录 C：待实测 / 待确认清单

| # | 事项 | 阶段 | 方法 |
|---|---|---|---|
| C-1 | Qwen 取消后响应语义（done/status/部分 usage） | P0 | PC 发 response.cancel 抓事件序列，写适配器规格 |
| C-2 | 豆包同会话中途开/关摄像头计费（>0.5fps） | P0/P4 | 10 分钟语音→5 分钟视频 1FPS→10 分钟语音→控制台账单 |
| C-3 | ~~Korvo-2 V3.1 ↔ 固件 V3.0 配置（GPIO/codec/AEC 回采/扬声器/摄像头）~~ **已废弃** | ~~下单前~~ | 2026-12-14 改为 99 元套件；改为确认载板板型/引脚/固件版本（见 `docs/hardware-procurement.md` §9） |
| C-4 | Qwen ws_concurrency_limit=100 账户级口径 | 多设备前 | 控制台/工单 |
| C-5 | 真实首响/打断/usage 分项（双模型） | P0 | §5.5 |
| C-6 | semantic_vad/_ec 截断率与漏判率 | P0 | 四臂矩阵 |
| C-7 | S3 摄像头联合压测（采集+缓存+Base64+上行 vs 音频链路） | P4 | 真机满载，卡顿率/丢帧率联测 |
| C-8 | 摘要重建降本幅度与体验损失 | P2/P3 | 对照账单 + 主观评测 |
| C-9 | xiaozhi-server 集成工作量 | P5 | 代码级审查后重估 |
| C-10 | **固件 realtime 路径：AI 播音期间持续采集上传** | P2/P3 | 抓包确认上行不中断；否则改固件调度 |
| C-11 | **Gateway 兼容层与未修改固件的引导/激活/封包互通** | P2 | PC 模拟器 + 真机各跑一遍 OTA→activate→hello→音频 |
| C-12 | **图像 token 估算 vs 控制台账单对账** | P4 | 固定帧数/分辨率会话，比对 usage 与账单差额 |

> 所有价格与配额以官网/控制台实时信息为准；硬件参考价为电商/官方样品区间；延迟、内存、费用模型为工程设计值，须按 §5.5 与 §7 在当前固件与真实对话样本上实测校准后冻结。
