# ESP32 AI 实时语音设备 —— 项目总览（2026-12-14 更新）

> 当前入口文档。方案基线：[`docs/esp32-ai-realtime-device-solution-v1.2.1.md`](docs/esp32-ai-realtime-device-solution-v1.2.1.md)；
> 硬件采购：[`docs/hardware-procurement.md`](docs/hardware-procurement.md)；云端选型：[`docs/cloud-model-selection.md`](docs/cloud-model-selection.md)；
> AEC/全双工 POC：[`docs/aec-full-duplex-poc.md`](docs/aec-full-duplex-poc.md)；任务状态：[`docs/dev-tasks.md`](docs/dev-tasks.md)。

## 1. 背景与目标

- **终局**：给小朋友用的语音陪伴**产品**（硬件 + 云端服务），体验对标手机 App，成本可控。
- **当前**：MVP，验证“ESP32-S3 + 自建 Gateway + 云端/本地模型”在真机上的可行性（首响、打断、稳定性、成本）。
- **目标场景**：通用语音聊天/问答、陪聊、**小朋友陪聊**。同传/翻译**非本次目标**，调研归档在
  [`docs/reference-simultaneous-translation.md`](docs/reference-simultaneous-translation.md)。
- **成本优先**：自有 **Mac mini M4 16GB** 承载 Gateway（服务器 ¥0）；设备端 ESP32-S3；最小成本做出来。
- **用户反馈（2026-12-13）**：本地响应速度可以；**声音没有感情**，想要豆包默认 `vv` 音色；觉得本地模型不如豆包聪明善聊 → 倾向云端豆包，本地级联作零费用兜底。

## 2. 当前阶段与进展（2026-12-14）

| 阶段 | 状态 | 说明 |
|---|---|---|
| **P2 轻量 Gateway + PC 闭环** | ✅ 完成 | OTA/激活/hello、Opus↔PCM 双向转码、双工、打断、usage；PC 模拟器闭环 |
| **P2-L 本地模式（mini）** | ✅ 完成 | SenseVoice + qwen2.5:3b-instruct + melo-vits；launchd 常驻；按需启停 |
| **P3 真机语音** | 🟡 硬件已下单 | 99 元 ESP32-S3 **N16R8** 半成品套件；待收货 → 焊接/刷机/配网/验证 |
| **P0 云端 A/B** | ⏸ 待 Key | 百炼/火山语音 Key 未申请（用户 2026-12-13 要求提醒） |
| **P4 视频视觉** | ⏸ 暂缓 | 当前 99 元板无摄像头 FPC 座；产品阶段换 CAM 板 |
| **P5 Agent/产品化** | ⬜ 未开始 | 外壳、多模式按键、内容安全、量产合规 |

**已验证（2026-12-13，mini）**：

- 测试：**36 项**（MBP `34 passed, 2 skipped`，本地 E2E 自动跳过；mini 本地 E2E 需重跑，上次 23/23）。
- 热态首响 **~1.5s**、冷启动 **~3.2s**（含 LLM 权重加载）、本地打断停止 **~0ms**、打断后二轮应答正常。
- 本地模式 usage 全 0（API 费用 ¥0）；空闲 180s 自动卸载 ASR/TTS/LLM。
- 局域网：MBP 经 `https://<mini-LAN-IP>:8443/healthz` 与 `/providers` 验证通过。

**未验证 / 待外部输入**：

- 豆包、千问适配器**从未用真实 Key 联调**；豆包音色 ID `zh_female_vv_jupiter_bigtts` 未在线验证。
- 真机未到货：AEC、弱网、重连、DMA/heap、realtime 路径持续采集（C-10）均待 P3。
- 99 元套件的**板型/引脚/固件版本**待卖家提供或到货后从启动日志确认。

## 3. 需求边界

### MVP 必须

- 语音问答/陪聊；**儿童模式**提示词；打断；用量计量与日预算熔断；仅局域网。
- 设备：ESP32-S3 + 麦克风 + 功放/喇叭 + 按键；WiFi **2.4GHz**。
- Gateway：xiaozhi 协议兼容、Opus↔PCM、provider 切换（local/doubao/qwen）、Key 保管。

### 进阶 / 产品阶段

- 云端音色与情感（豆包 `vv`）；记忆/摘要；外壳；多模式按键（单次提问 / 常聊天 / 视频）。
- 视频（P4）：**需换带 FPC 摄像头座的 CAM 板**，当前套件不支持直接加。

### 明确不做（当前）

- 同传/翻译；25–30fps 视频电话；设备端跑大模型；量产合规/商业化（P5 再评估）。

### 验收指标（v1.2.1 §7，**目标非承诺**）

- 首响 P50 ≤1.0s / P95 ≤1.8s；本地停播 P95 ≤50ms；云端取消确认 P95 ≤300ms。
- 打断成功率 ≥95%、残留 0；卡顿 <1%；语音上行 ≥1Mbps；8h+24h soak。

## 4. 架构设计

```
ESP32-S3 设备（xiaozhi 固件）        自建 Gateway（Mac mini M4）                 模型提供方
  OTA/激活 ──────────────────────▶  OTA/Activation 兼容层
  WS hello ──────────────────────▶  hello + 会话状态机
  Opus 16k/60ms 上行 ────────────▶  Opus 解码 → PCM16k → 拆帧/pacing ──▶  Doubao Seed-Realtime
  tts/binary 下行 ◀──────────────  Opus 24k 编码 ◀─ PCM24k delta ◀────  Qwen Omni Realtime
  abort（本地先停）──────────────▶  flush + cancel + 归一化事件            Local（SenseVoice+LLM+melo）
                                    Usage Meter（分模态 / 日预算）
```

- **设备只是“耳朵和嘴”**：麦克风、喇叭、WiFi、按键；不跑大模型、不存 API Key。
- **Gateway 四件事**：协议转换、Key 保管、会话/内容安全/用量、换模型不动固件。
- **设备↔Gateway 协议**：OTA 引导、WS hello、二进制 v1/v2/v3、tts start/stop、listen/abort。
- **本地模式**：会话建立预热，空闲 180s 卸载 ASR/TTS/LLM；句子级流水线降低首响。
- 详细设计见 v1.2.1 §4；云端计费与免费额度见 `cloud-model-selection.md`。

## 5. 选型结论

| 项 | 结论 | 依据 / 备注 |
|---|---|---|
| 芯片 | **ESP32-S3**（不是 S31） | 面包板/成品生态成熟；S31 仍是 preview，资料少 |
| 模组 | **N16R8**（16MB Flash / 8MB PSRAM） | 已确认；满足 xiaozhi 固件与后续资源 |
| 硬件 | **99 元半成品套件** | DevKitC-1 N16R8 + 自定义载板 + MAX98357/INMP441（未焊）+ 0.91" OLED + 600mAh 电池 |
| 固件 | **xiaozhi-esp32 v2.6.0** | 板型待确认（卖家载板）；OTA URL 指向 mini |
| Gateway | Python **aiohttp + opuslib** | 轻量 ~150MB；mini 7×24 常驻 |
| 部署 | **Mac mini M4 16GB + launchd** | 服务器 ¥0；仅局域网 |
| 语音模型 | **云端 Realtime 为主，本地级联兜底** | 豆包体验候选 / 千问成本候选；P0 A/B 待 Key |
| 视频 | **当前不做** | 99 元板无 FPC 座；P4 换 CAM 板 |

## 6. 已实现（P2 / P2-L）

| 模块 | 方案章节 | 状态 |
|---|---|---|
| OTA/Activation HTTP 引导（`POST /xiaozhi/ota/`、`/activate`、Client-Id、websocket.url/token/version） | §4.1 | ✅ 含测试 |
| WS hello 握手、二进制封包 v1/v2/v3、tts start/stop/sentence_start、listen/abort | §4.1/4.2 | ✅ 含测试 |
| 上行转码：Opus16k/60ms → PCM16k → 豆包 20ms pacing / Qwen 100ms 拆帧 | §4.2 | ✅（豆包 pacing 待真 Key 联调） |
| 下行转码：PCM24k → Opus 24k（20/40/60ms 可配）→ 二进制帧；tts start 先行 | §4.2 | ✅ 含测试 |
| 四维状态机（Session/Capture/Playback/Model）+ 播放期间持续上行统计 | §4.3 | ✅ 闭环测试断言双工 |
| 归一化事件层（STARTED/CANCEL_ACK/FINISHED/USAGE_REPORTED）；豆包 canceled≠usage | §4.4 | ✅ |
| 打断：设备本地先停 → abort → Gateway flush → 云端 cancel 异步 | §4.3/5.1 | ✅ 含测试（残留=0） |
| Usage Meter：Qwen 分模态公式 / 豆包区间计费；日预算硬熔断；JSONL 落盘 + 重启恢复 | §3.4/4.9 | ✅ 含测试（2026-12-14 修复） |
| Doubao / Qwen 真实协议适配器 + 原始事件 JSONL 日志（C-1/C-2 取证） | §3.2 | ✅ 代码就绪，**待 API Key 实测** |
| 本地级联（SenseVoice → qwen2.5:3b-instruct → melo-vits）+ 按需启停 | — | ✅ mini 实测 |
| PC 设备模拟器（OTA→激活→hello→Opus 上行→播放游标→barge-in） | §5.5/§7 P2 | ✅ 含 E2E 测试 |
| Web demo（HTTPS 8443 + 引擎切换器 local/doubao/qwen） | — | ✅ 局域网可用 |

**尚未实现（后续阶段）**：真实厂商 Key 联调（P0）、真机 AEC/DMA/弱网（P3，待收货）、三层 Session 持久化与摘要重建、
生产安全加固、视频帧链路（P4，需换板）。

**2026-12-14 P0 修复**：Doubao 改为区间计费（不再每轮重复累计）、日预算硬熔断（付费 provider 新会话返回 402，
重启从 `usage.jsonl` 恢复当天累计）、Activation challenge 非空/一次性/过期；新增 13 项测试。
P1 的 PCM 尾帧、队列上限、`mute` 停止、每轮首响打点仍未修。

## 7. 快速开始

```bash
# 1. 依赖（macOS）
brew install opus                 # libopus（已装可跳过）
python3 -m pip install -r requirements.txt

# 2. 生成语音测试素材（macOS 用 say+afconvert；其他平台自动退化为音调）
python3 scripts/gen_fixtures.py

# 3. 离线闭环测试（36 项；MBP 上本地 E2E 自动 skip）
python3 -m pytest tests/ -q

# 4. 启动 Gateway（默认 mock 提供方，无需任何 Key）
python3 -m gateway

# 5. 另开终端：PC 模拟设备打一通“电话”（实时节奏）
python3 -m simulator --gateway http://127.0.0.1:8000 \
  --input tests/fixtures/question_16k.wav --out logs/demo_reply.wav

# 6. 打断演示：AI 播音 1.5s 后插话换问题
python3 -m simulator --gateway http://127.0.0.1:8000 \
  --input tests/fixtures/question_16k.wav --out logs/demo_barge.wav \
  --barge-in-at 1.5 --barge-input tests/fixtures/question2_16k.wav
```

输出 WAV 为 24kHz 单声道；模拟器结束打印首响延迟、本地停止时延、上下行帧数等；
Gateway 侧 `logs/usage.jsonl` 记录分模态用量与费用。

### 接入真实模型（P0 A/B，待 Key）

```bash
cp .env.example .env   # 填入 Key，切勿提交
PROVIDER=doubao DOUBAO_API_KEY=... python3 -m gateway
# 或
PROVIDER=qwen QWEN_API_KEY=... python3 -m gateway
```

- 原始厂商事件自动落盘 `logs/doubao_events.jsonl` / `logs/qwen_events.jsonl`，用于 C-1/C-2 取证。
- 豆包上行由 Gateway 强制 20ms 实时 pacing；Qwen 支持经典端点与新版业务空间域名。
- 预算：`DAILY_BUDGET_CNY=10` + `BUDGET_ENFORCE=true` 对 doubao/qwen 硬熔断；超限时新设备会话返回 402，
  重启后从 `usage.jsonl` 恢复当天累计。`DOUBAO_VIDEO_MAX_GAP_S=2.0` 控制视频计费间隔上限。

### 本地模式（Mac mini M4 16GB，API 零费用）

```bash
# mini 上一次性安装（幂等）：
bash deploy/setup-mini.sh

# 启动 Gateway（本地模式，局域网监听）：
# 把 192.168.1.10 换成 mini 的局域网 IP
PROVIDER=local GATEWAY_HOST=0.0.0.0 PUBLIC_URL=ws://192.168.1.10:8000 \
  .venv/bin/python -m gateway

# 开机常驻：
cp deploy/com.xiaozhi.gateway.plist ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/com.xiaozhi.gateway.plist
```

| 状态 | 触发 | 占用 |
|---|---|---|
| COLD（空闲） | 无活动超过 `LOCAL_IDLE_TIMEOUT`（默认 180s） | 仅 Gateway ~150MB；ASR/TTS/LLM 卸载 |
| HOT（通话中） | 设备会话建立即预热；音频活动持续续期 | +ASR ~0.3GB +TTS ~0.3GB +LLM ~2GB |

**诚实声明**：本地级联音色偏机械、聊天智商一般；儿童内容安全目前靠系统提示词（`LOCAL_CHILD_MODE`），
**无云端级审核护栏**。正式给小朋友用前需补过滤层或与云端方案对比（P0）。

## 8. 硬件：99 元 ESP32-S3 套件（2026-12-14 已下单）

- **购买链接**：<https://mobile.yangkeduo.com/>（拼多多，用户提供；参数以卖家页面为准）。
- **套件内容**：ESP32-S3-DevKitC-1 **N16R8（排针已焊）**、AI 小智 PCB 续航主板 1.0、**MAX98357 功放（未焊）**、
  **INMP441 麦克风（未焊，注意方向）**、0.91" OLED（已焊）、腔体喇叭、5V 充放电模块、600mAh 3.7V 锂电池、按键/拨动开关/排母等。
- **注意**：不是全焊好；MAX98357 和 INMP441 需要按卖家教程焊到载板上（INMP441 别焊反）。
- **联网**：ESP32-S3 只支持 **2.4GHz WiFi**；首次上电进入配网模式（设备热点 + 网页填 SSID/密码，
  具体入口以卖家教程/固件版本为准）。设备与 mini 必须在同一 LAN，才能访问 `http://<mini-LAN-IP>:8000/xiaozhi/ota/`。
- **摄像头**：该板**无 FPC 摄像头座**，不能直接接；S3 的 DVP 需要约 16–18 根飞线 + 24P 转接板，
  且小智的 `bread-compact-wifi-s3cam` 是另一套硬件（CAM 板 + OV3660 + ST7789，音频引脚不同）。
  视频留到产品阶段换 CAM 板。
- **AEC/全双工**：无 codec 回采，但可用 ESP-SR **软件参考 AEC**（`AEC_MODE_FD_LOW_COST`，16kHz/32ms，
  1 麦 + 1 参考；模块约 30.9KB 内部 RAM + 90KB PSRAM、6.28ms/帧、19.6% CPU）。先做 POC，
  效果不足再换带 codec 回采的板。详见 [`docs/aec-full-duplex-poc.md`](docs/aec-full-duplex-poc.md)。
- **到货步骤**：
  1. `esptool flash_id` 看 Flash；`idf.py monitor` 看启动日志里的板型名和 PSRAM。
  2. 向卖家要**板型名/原理图/引脚表**（自定义载板必需）。
  3. 按实际板型构建 xiaozhi 固件，改 `CONFIG_OTA_URL=http://<mini-LAN-IP>:8000/xiaozhi/ota/`。
  4. 烧录 → 2.4GHz 配网 → 验证 OTA/WS → 进入 P3 真机验证。
- 采购细节、比价、备选面包板方案见 [`docs/hardware-procurement.md`](docs/hardware-procurement.md) §9。

## 9. 目录与文档地图

```
gateway/            # 轻量 Realtime Gateway（aiohttp + opuslib）
  ota.py            # §4.1 兼容层：OTA/激活/设备注册
  server.py         # WS 端点 + hello 握手
  session.py        # §4.2/4.3 转码编排 + 四维状态机 + 打断
  ws_protocol.py    # 二进制 v1/v2/v3 封包
  opus_codec.py     # libopus 封装 + 拆帧器
  events.py         # §4.4 归一化事件
  usage.py          # §4.9 分模态计费
  local_stack.py    # mini 本地推理按需启停
  demo.py           # web demo / 引擎切换 / PCM 桥接
  providers/        # mock / local / doubao / qwen
simulator/          # PC xiaozhi 设备模拟器（播放游标 + barge-in）
scripts/            # 测试素材生成
tests/              # 单元 + E2E 闭环（36 项）
deploy/             # setup-mini / fetch-models / gen-certs / launchd plist
docs/
  esp32-ai-realtime-device-solution-v1.2.1.md   # 方案基线（§6.1 硬件建议已被 2026-12-14 采购决定取代）
  hardware-procurement.md                       # 当前硬件路线、99 元套件、采购链接、到货步骤
  aec-full-duplex-poc.md                        # 软件参考 AEC / 全双工 POC 计划与测试矩阵
  cloud-model-selection.md                      # 百炼/豆包模型类别、计费、免费额度
  dev-tasks.md                                  # 任务分解与状态
  reference-simultaneous-translation.md         # 同传调研（归档，非当前目标）
  esp32-ai-realtime-device-solution-v1.1.md     # 历史版本（已被 v1.2.1 取代）
  esp32-ai-realtime-device-solution-v1.2.md     # 历史版本（已被 v1.2.1 取代）
```

## 10. 下一步

**已完成（2026-12-14）**：P0 代码修复——Doubao 区间计费、日预算硬熔断 + 重启恢复、Activation challenge 校验；36 项测试。

1. **收货/验货**：按 BOM 核对；按卖家教程焊 MAX98357 + INMP441。
2. **确认板型/引脚**：向卖家要原理图/引脚表；跑 `esptool flash_id` + `idf.py monitor`。
3. **刷机/配网**：按实际板型构建固件，`CONFIG_OTA_URL` 指向 mini；2.4GHz 配网；验证 OTA/WS。
4. **P3 真机验证**：先做软件参考 AEC POC（见 [`docs/aec-full-duplex-poc.md`](docs/aec-full-duplex-poc.md)），
   再验证弱网/重连/静音保活/VAD 定参；8h+24h soak；记录首响/打断/内存。
5. **P0 云端 A/B**：申请百炼/火山语音 Key，demo 页同页对比 local/doubao/qwen，定主备。
6. **P4 视频**：当前套件不做；产品阶段换 CAM 板再评估（成本、带宽、儿童隐私）。
