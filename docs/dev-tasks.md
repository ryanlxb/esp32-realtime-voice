# 开发任务分解（对应方案 v1.2.1）

> **目标场景（已确认）**：通用聊天/问答/陪聊（含小朋友陪聊）。同传非本次目标（见 reference-simultaneous-translation.md）。
> **部署目标**：用户自有 **Mac mini M4 16GB** 承载 Gateway（服务器 ¥0）；语音主路径默认云端 Realtime；本地级联（SenseVoice + qwen2.5:3b-instruct + melo-TTS）为正式备选实验项。
> **硬件（2026-12-14 更新）**：原 99 元一体板不支持收货，改为**面包板套件（已下单 ¥78.5，待到货）**（DevKitC N16R8 + MAX98357A + INMP441 + OLED 128×32 + 面包板/杜邦线）；
> 板型已确认 **`bread-compact-wifi`**；卖家固件指向 `api.tenclass.net`，需自建固件改 OTA URL。采购与接线见 `docs/hardware-procurement.md` §10。

状态：✅ 已完成（含测试） / 🔶 代码就绪待联调 / 🟡 进行中 / ⬜ 未开始

## 当前状态（2026-12-14）

- P2 轻量 Gateway + PC 闭环：✅ 完成（55 项测试；MBP 53 passed + 2 skipped，mini 需重跑）。
- P2-L mini 本地模式：✅ 完成并实测（热态首响 ~1.5s、冷启动 ~3.2s、本地打断 ~0ms）。
- P3 真机：🟡 面包板套件已下单（¥78.5），待到货；板型已确认 `bread-compact-wifi`，到货后接线/刷机/配网。
- P0 云端 A/B：⏸ 待百炼/火山语音 Key（用户要求提醒）。
- P4 视频：⏸ 暂缓；当前套件无摄像头 FPC 座，需换 CAM 板。
- P5 产品化：⬜ 未开始。

## 2026-12-14 P0 修复（已完成）

- ✅ Doubao 区间计费：每次 settle 只记增量，Session 结束幂等结算；视频按实际图片间隔计费。
- ✅ Doubao 视频活动区间：settle 关闭区间；停止发图后重复 settle 不再多算视频（新增 3 项测试）。
- ✅ 日预算硬熔断：付费 provider 新会话返回 402；重启从 `usage.jsonl` 恢复当天累计；local/mock 不受影响。
- ✅ Activation challenge：非空、一次性、600s 过期；过期自动轮换；补空/过期/重放测试。
- ✅ `listen.stop` 发送 `set_mute(True)`（Doubao 静音保活）。
- ✅ Qwen 取消按 `response_id` 关联 + 10s 超时，避免下一轮响应被误判为取消。
- ✅ AEC 与 XiaoZhi 音频链路的集成点补到 `docs/aec-full-duplex-poc.md` §3.1。

## 2026-12-14 P1 修复（已完成）

- ✅ 正常结束 PCM 尾帧 flush（不足一帧补零，`finish` 前入队）。
- ✅ 上行/下行音频队列有界（`AUDIO_UP_QUEUE_MAX` / `AUDIO_DOWN_QUEUE_MAX`，溢出丢最旧，控制事件优先）。
- ✅ 每轮首响 TTFB（Gateway 侧 last-uplink → first-delta；保留 session 首次指标；最近 100 轮）。
- ✅ Session 恢复（`session_store.py`：gateway ID + transcript 摘要，重连注入；vendor session 不恢复）。
- ✅ Provider 运行时故障切换（`PROVIDER_FALLBACK`；`ProviderError` 触发；vendor session 不恢复）。
- ⬜ 完整三层 Session 持久化/摘要重建、多并发原子预算、生产安全加固仍待后续。

## P2-L 本地部署（Mac mini M4 16GB，当前优先；云端 P0 后置）

| # | 任务 | 状态 |
|---|---|---|
| L.1 | mini 环境安装（venv/依赖/qwen2.5:3b-instruct/SenseVoice/melo-TTS，deploy/setup-mini.sh） | ✅ 完成（qwen3:4b 因思考泄漏弃用，换非思考指令模型） |
| L.2 | LocalStack 按需启停（会话预热、空闲卸载、ollama 生命周期） | ✅ 含单元测试 |
| L.3 | LocalProvider 级联（VAD 断句→ASR→LLM 流式→句子级 TTS→barge-in） | ✅ 含单元测试 |
| L.4 | mini 上本地 E2E（tests/test_local_e2e.py，自动 skipif） | ✅ 55 项（MBP 53 passed + 2 skipped；mini 本地 E2E 需重跑） |
| L.5 | launchd 常驻 + 局域网联调 | ✅ com.xiaozhi.gateway 已装载；MBP 经 LAN 访问 ws://<mini-LAN-IP>:8000 验证通过；真机已下单待收货 |
| L.6 | 实测首响/音质/儿童安全差距 → 与云端 P0 对比后定主备 | 🔶 本地已实测：冷启动首响 ~3.2s、热态 ~1.5s、本地打断停止 ~0ms、打断后二轮应答正常；云端对比待 Key |
| L.7 | 音色升级（CosyVoice2/Kokoro）与儿童内容过滤层 | ⬜ |

## P0 模型 A/B（云端，**用户确认后置**：待本地测试完再申请 Key）

| # | 任务 | 状态 | 备注 |
|---|---|---|---|
| 0.1 | Doubao Seed-Realtime 适配器（session.create/append/cancel/mute/事件映射） | 🔶 | 待 DOUBAO_API_KEY 实测；原始事件落盘 |
| 0.2 | Qwen Omni Realtime 适配器（session.update/append/图像/事件映射/usage 分项） | 🔶 | 待 QWEN_API_KEY 实测 |
| 0.3 | C-1：Qwen 取消后响应语义实测 → 写回适配器规格 | ⬜ | 用 qwen_events.jsonl 取证 |
| 0.4 | C-2：豆包混合会话计费专项（10min 语音→5min 视频→10min 语音→账单） | ⬜ | 视频链路 P4 就绪后执行 |
| 0.5 | 四臂 VAD A/B（server 800/500、semantic、semantic_ec）+ 截断率 | ⬜ | QWEN_VAD/QWEN_SILENCE_MS 可配 |
| 0.6 | 双模型同条件压测：首响 P50/P95、打断 ≥100 次、usage 账单 → 定主备 | ⬜ | 模拟器 stats + usage.jsonl |

## P1 官方基线 / 板型确认（并行，到货后）

| # | 任务 | 状态 | 备注 |
|---|---|---|---|
| 1.1 | 用卖家固件接官方 xiaozhi.me，记录基线体验（可选） | ⬜（待收货） | 先确认板子能正常跑，再重刷自建 Gateway |
| 1.2 | 核对商家 44 引脚接线/固件版本；板型已确认 `bread-compact-wifi` | ⬜（待收货） | **取代原 C-3（Korvo-2 V3.1↔V3.0 配置核对）**；无需自定义 board config |
| 1.3 | 到货核对 BOM（N16R8、OLED、电池、开关）与外观 | ⬜（待收货） | 见 `docs/hardware-procurement.md` §9 |

## P2 轻量 Gateway（第 2–4 周，PC 闭环）

| # | 任务 | 状态 |
|---|---|---|
| 2.1 | OTA/Activation 兼容层（POST /xiaozhi/ota/、/activate、Client-Id、token） | ✅ |
| 2.2 | WS hello + 二进制 v1/v2/v3 + tts/listen/abort 语义 | ✅ |
| 2.3 | 上行转码 Opus16k→PCM16k→20/100ms 拆帧 + 豆包严格 pacing | ✅（pacing 待真 Key 验证） |
| 2.4 | 下行转码 PCM24k→Opus24k→二进制；tts start 先行 | ✅ |
| 2.5 | 归一化事件层 + canceled/done 职责分离 | ✅ |
| 2.6 | 四维状态机 + 双工持续上行验证 | ✅（E2E 断言） |
| 2.7 | 打断：本地先停→flush→云端 cancel；残留=0 | ✅（E2E 断言） |
| 2.8 | Usage Meter 分模态计费 + 日预算 + JSONL | ✅ |
| 2.9 | PC 模拟器五项闭环（协议/转码/双工/打断/usage） | ✅（55 项测试通过） |
| 2.10 | 三层 Session ID 持久化 + 120 分钟重建 + 摘要重建 | 🔶 基础版：gateway ID + transcript 摘要恢复；`data/sessions.json` 本地、gitignored，生产需加密/保留/删除；完整重建待 P2 |
| 2.11 | 生产安全加固（鉴权/TLS/隔离/依赖扫描） | ⬜ |

## P3 真机语音（第 4–7 周；面包板套件已下单 ¥78.5，待到货）

> 到货后按 `docs/hardware-arrival-test-plan.md` 执行：开箱 → 接线 → 刷机 → 配网 → 语音闭环 → AEC POC → 长稳。

| # | 任务 | 状态 | 备注 |
|---|---|---|---|
| 3.0 | 面包板接线（按商家 44 引脚教程；INMP441 注意方向） | ⬜（待收货） | 排针/OLED 已焊；面包板+杜邦线 |
| 3.1 | 核对商家接线图/卖家固件版本；板型已确认 `bread-compact-wifi` | ⬜（待收货） | 与 P1-1.2 合并执行 |
| 3.1a | 构建 `bread-compact-wifi` 固件；刷前 `erase_flash` 清 NVS；`CONFIG_OTA_URL` 指向自建 Gateway | ⬜ | `http://<mini-LAN-IP>:8000/xiaozhi/ota/` |
| 3.1b | 2.4GHz WiFi 配网（设备热点 + 网页/卖家教程）；验证 OTA/WS | ⬜ | ESP32-S3 不支持 5GHz；设备与 mini 同 LAN |
| 3.2 | C-10：realtime 路径 AI 播音期间持续采集（抓包） | ⬜ | 当前硬件无 codec 回采；用软件 PCM 参考 AEC 验证持续采集 |
| 3.3a | 软件参考 AEC POC（ESP-SR `AEC_MODE_FD_LOW_COST`；16k/32ms；播放 PCM 参考；对齐/重采样） | ⬜（待收货） | 见 `docs/aec-full-duplex-poc.md` |
| 3.3b | AEC 测试矩阵（静音/正常/低声/高音量/连续 100 次插话；ERLE/近端损伤/CPU/RAM） | ⬜ | 验收门槛见 POC 文档 |
| 3.3 | 弱网/重连/静音保活真机验证；VAD 定参 | ⬜ | AEC POC 通过后继续 |
| 3.4 | 8h+24h soak、heap/最大连续块/DMA 内存监控 | ⬜ | |
| 3.5 | 版本冻结清单（commit SHA/lock/板卡版本） | ⬜ | 记录卖家固件版本与面包板套件 revision |

## P4 视频视觉（第 8–11 周；当前套件不支持）

> 当前面包板套件**无 FPC 摄像头座**，普通 S3 + OLED/LCD 不能直接加摄像头变成小智的
> `bread-compact-wifi-s3cam` 板型（那是另一套硬件：CAM 板 + OV3660 + ST7789，音频引脚不同）。
> P4 开始前需换 CAM 板或自定义板。

| # | 任务 | 状态 |
|---|---|---|
| 4.1 | 摄像头帧链路（按键预开/语音次轮补画/工具触发） | ⬜（需换板） |
| 4.2 | Qwen compact 首段音频前配置 + speech_stopped 前发帧 | ⬜（适配器接口已留 send_image） |
| 4.3 | C-7：S3 采集+缓存+Base64+上行联合压测 | ⬜（需换板） |
| 4.4 | C-12：图像 token 估算 vs 账单对账 | ⬜ |
| 4.5 | 视觉标准集 ≥100 样本 ≥90% | ⬜ |

## P5 Agent/产品化（第 12 周起）

MCP 异步/授权/高危确认、费用看板（业务/基础设施分列）、OTA 签名、合规评估、xiaozhi-server 集成评估。
产品阶段还需：外壳、多模式按键（单次提问/常聊天/视频）、儿童内容安全体系、量产合规。
