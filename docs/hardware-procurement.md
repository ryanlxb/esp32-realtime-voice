# 硬件选型与采购（2026-12-14 确认）

> 本文记录 2026-12-14 与用户确认的硬件路线、采购清单和比价结果。
> **取代** `docs/esp32-ai-realtime-device-solution-v1.2.1.md` §6.1 的"首板 BOX-3"建议和早期 handover 记录中的"购板 BOX-3"下一步；2026-12-14 进一步改为面包板套件（见 §10）。
> 硬件价格、库存、销量都是 2026-12-14 的页面数据，下单前要复核。

## 0. 结论

> 2026-12-14 更新：原 99 元一体板因不支持收货，已作废；改为**面包板套件**（已下单 **¥78.5**，待到货；商家文档已核对：官方 `bread-compact-wifi` 接线，N16R8/MAX98357A/INMP441/OLED 128×32）。见 §10。

| 项 | 决定 |
|---|---|
| 路线 | **ESP32-S3 面包板套件**（官方 `bread-compact-wifi` 路线）作为 MVP 真机；原一体板作废 |
| 芯片 | **ESP32-S3**（不是 S31）；模组 **N16R8**（16MB Flash / 8MB PSRAM） |
| 固件板型 | **`bread-compact-wifi`**（0.91" 128×32 OLED）；卖家固件指向 `api.tenclass.net`，需自建固件改 OTA URL |
| 摄像头 | 语音场景不做；**该套件无 FPC 摄像头座，不能直接接**；视频需求留到产品阶段换 CAM 板 |
| AEC | 无 codec 回采；用 ESP-SR 软件参考 AEC（`AEC_MODE_FD_LOW_COST`），见 `docs/aec-full-duplex-poc.md` |
| 外壳、多模式按键 | 产品阶段再做 |

## 1. 为什么是 S3 而不是 S31

| | ESP32-S3 | ESP32-S31 |
|---|---|---|
| CPU | 双核 Xtensa LX7 240MHz | 双核 RISC-V 320MHz，一个核带 SIMD |
| 无线 | WiFi 2.4G + BLE 5 | WiFi 6 (2.4G) + 802.15.4 + 经典蓝牙 + BLE 5.4 (LE Audio) |
| 内存 | 512KB SRAM，模组 8MB PSRAM | 512KB SRAM，模组 16MB PSRAM |
| 小智板型 | 16 个乐鑫板型 + 7 个面包板变体，含 `bread-compact-wifi` | 3 个：Korvo-1、Function-CoreBoard-1、Maza AI |
| 板子形态 | 有裸开发板 + 官方面包板教程 | 只有带 codec 的整板 |
| 构建要求 | IDF 6.0.1+（建议 release/v6.1） | IDF release/v6.1，`idf.py --preview set-target esp32s31` |
| 成熟度 | 主力，资料多 | Korvo-1 板型 `config.json` 标了 `preview: true` |

选 S3 的理由：

1. 成本和形态：S3 有官方面包板教程和对应板型，主控几十块；S31 在小智里没有面包板方案，Korvo-1 样品参考价 $59。
2. S31 的强项用不上：WiFi 6（语音流只要 1Mbps）、16MB PSRAM（8MB 足够）、大屏、摄像头、以太网。
3. AEC 没有改善：S31 两个乐鑫板型同样没有播放参考通道（见 §3）。
4. S31 是 preview 目标，踩坑时能搜到的资料少。

什么时候再看 S31：小智固件支持了蓝牙音箱输出；要做大屏或摄像头产品；需要 WiFi 6 或有线网。

来源：[ESP32-S3 产品页](https://www.espressif.com/en/products/socs/esp32-s3)、[ESP32-S31 产品页](https://www.espressif.com/en/products/socs/esp32-s31)、小智固件 v2.6.0 `main/boards/` 目录。

## 2. 采购清单

> 2026-12-14 追加：用户已改买面包板套件（见 §10）；以下面包板清单保留为**接线参考**。

照官方教程买，器件和固件引脚是配套的：[ESP32-S3 面包板教程](https://docs.xiaozhi.me/zh/hardware/breadboard-esp32-s3.html)（基于固件 v2.6.0）。

### 必买

| # | 物料 | 规格 | 数量 | 别买错 |
|---|---|---|---|---|
| 1 | 主控开发板 | ESP32-S3-DevKitC-1，模组 **ESP32-S3-WROOM-1 N16R8**（16MB Flash / 8MB PSRAM） | 1 | 认准 N16R8；44 针标准版或 42 针果云版都行；买已焊排针的 |
| 2 | 麦克风 | INMP441 I2S 数字麦克风模块 | 2（1 用 1 备） | 丝印 INMP441，6 针；别买模拟麦（如 MAX9814） |
| 3 | 功放 | MAX98357A I2S 数字功放模块 | 1 | **不要 MAX98357B**（A 用 I2S，B 用左对齐）；带喇叭接线端子 |
| 4 | 扬声器 | 8Ω 3W 无源腔体喇叭（带线） | 1 | 无源，不是有源音箱 |
| 5 | 面包板 | 400 孔，可拼 | 2 | — |
| 6 | 跳线 | 短跳线 + 杜邦线（公对母、公对公） | 1 套 | — |
| 7 | USB 线 | Type-C，**支持数据传输** | 1 | 只充电的线不能烧录 |
| 8 | 电源 | 5V USB 电源，≥2A | 1 | 播放时重启多半是供电不足 |

### 可选

| # | 物料 | 规格 | 数量 | 说明 |
|---|---|---|---|---|
| 9 | OLED 屏 | 0.91" 128×32，SSD1306，I2C（4 针），地址 0x3C | 1 | 0.96" 128×64 要换 `bread-compact-wifi-128x64` 固件 |
| 10 | 按键 | 轻触开关 | 2–3 | 音量加/减；板载 BOOT 键就能开始对话 |
| 11 | 排针 + 烙铁 | 2.54mm 排针；电烙铁 + 焊锡 | 1 套 | 模块没焊排针才需要，下单前问卖家 |
| 12 | 摄像头模块 | OV2640（DVP，24P），带 24P 转接板 | 1 | 通用实验用，不接入小智语音链路；见 §6 |

### 第一轮不要买

摄像头、彩屏、4G 模块、电池、耳机插座、ES8311 codec。

### 接线（v2.6.0 默认 Simplex 接法）

| 模块 | 引脚 | 接开发板 |
|---|---|---|
| INMP441 | VDD / GND / WS / SCK / SD / L/R | 3V3 / GND / GPIO4 / GPIO5 / GPIO6 / GND |
| MAX98357A | VIN / GND / DIN / BCLK / LRC | 5V / GND / GPIO7 / GPIO15 / GPIO16 |
| MAX98357A | SPK+ / SPK− | 喇叭两端（不接 GND） |
| OLED | VCC / GND / SDA / SCL | 3V3 / GND / GPIO41 / GPIO42 |
| 按键 | 音量加 / 音量减 | GPIO40 / GPIO39，另一端接 GND |

## 3. 已知限制

- **没有硬件 codec 回采，但可以做软件参考 AEC**。`bread-compact-wifi` 用 Simplex I2S + `NoAudioCodecSimplex`，没有 codec 回采；但 ESP-SR 的 AEC 接口接受 `mic` + `ref` 两路输入，`ref` 可以由固件复制**最终播放 PCM**提供（软件参考）。官方 `AEC_MODE_FD_LOW_COST`：16kHz、32ms 帧、1 麦 + 1 参考，模块本身约 30.9KB 内部 RAM + 90KB PSRAM、6.28ms/32ms 帧、19.6% CPU（仅 AEC 模块，不含 WiFi/Opus/整机）。**先做软件 AEC POC，效果不足再换带 codec 回采的板子**；不能把它当成“设备端 AEC 不可能”。POC 计划见 `docs/aec-full-duplex-poc.md`；C-10（播放期间持续采集）仍需真机验证。
- **家里的蓝牙音箱用不了**。S3 只有 BLE，没有经典蓝牙；小智固件也没有蓝牙音频输出。S31 硬件有经典蓝牙，但固件 v2.6.0 里没有蓝牙音频相关实现。
- **只支持 2.4GHz WiFi**。设备、MacBook、mini 要在同一网段。

## 4. MacBook 刷机与调试

macOS 是官方支持的开发环境。两种路径（[本地构建](https://docs.xiaozhi.me/zh/development/build-firmware.html)、[烧录](https://docs.xiaozhi.me/zh/firmware/flashing.html)）：

**A. 只烧现成固件**

```bash
python -m pip install "esptool>=5,<6"
python -m esptool --chip esp32s3 --port /dev/cu.usbmodemXXXX write-flash 0x0 merged-binary.bin
```

**B. 自己构建（本项目必须走这条）**

固件默认连官方服务器，要连本 Gateway 需把 OTA 地址改成 `http://<mini-LAN-IP>:8000/xiaozhi/ota/`。固件优先用 NVS 里的 `wifi.ota_url`，没有才用编译时的 `CONFIG_OTA_URL`，所以在 menuconfig 里改 `CONFIG_OTA_URL` 再构建。

```bash
# 1. 装 ESP-IDF（最低 6.0.1，建议 release/v6.1 分支）
git clone --branch release/v6.1 --recursive https://github.com/espressif/esp-idf.git
cd esp-idf && ./install.sh esp32s3 && . ./export.sh

# 2. 拉固件源码
git clone --branch v2.6.0 https://github.com/78/xiaozhi-esp32.git && cd xiaozhi-esp32

# 3. 构建面包板板型
python scripts/build.py bread-compact-wifi --name bread-compact-wifi --language zh-CN

# 4. 烧录 + 看日志（端口换成自己的）
idf.py -p /dev/cu.usbmodemXXXX flash monitor
```

- 调试方式：`idf.py monitor` 看串口日志（`Ctrl+]` 退出），改代码后重新 build + flash。
- 端口名：MacBook 上是 `/dev/cu.usbmodem*` 或 `/dev/cu.usbserial*`；看不到串口先换数据线或 USB 口。
- ESP-IDF 加工具链占几个 GB。

## 5. 采购渠道与比价

> 2026-12-14 追加：已按 §10 购买面包板套件；以下单件比价仅作**备选参考**。

### 渠道情况（2026-12-14 实测）

| 渠道 | 能否抓取 |
|---|---|
| 淘宝 | 搜索页能打开，商品列表不登录不渲染 |
| 拼多多 / 京东 / 1688 | 登录墙 |
| 立创商城 | 能查，但卖的是芯片和评估板（开发板 ¥235、INMP441 评估板 ¥153 起），不适合 |
| 乐鑫官网购买页 | 有官方淘宝/京东链接 |

开发板官方链接（对应 ESP32-S3-DevKitC-1-N16R8）：

- 淘宝：https://item.taobao.com/item.htm?id=653155344338
- 京东：https://ic-item.jd.com/10237568481463.html

### 比价结果（maishou skill，2026-12-14）

搜索结果首屏 20 条的价格区间和中位数。**这是 listing 的最低 SKU 价，不等于目标规格的价格。**

| 物料 | 拼多多（最低–最高 / 中位） | 淘宝/天猫（最低–最高 / 中位） |
|---|---|---|
| 开发板 | ¥22.5–49 / ¥29.0 | ¥5.7–28.7 / ¥13.0 |
| 麦克风 | ¥5.7–22.9 / ¥9.3 | ¥5.0–17.3 / ¥8.6 |
| 功放 | ¥4.9–17.1 / ¥10.0 | ¥5.5–19.0 / ¥17.5 |
| 喇叭 | ¥3.4–14.7 / ¥6.3 | ¥1.9–9.9 / ¥3.2 |
| 面包板 | ¥2.7–43 / ¥4.5 | ¥1.0–5.1 / ¥2.6 |
| 杜邦线 | ¥1.0–14 / ¥3.0 | ¥0.2–6.0 / ¥2.0 |
| OLED | ¥7.9–24.8 / ¥13.0 | ¥4.5–83.3 / ¥15.7 |
| 按键 | ¥1.3–3.0 / ¥2.0 | ¥0.7–5.2 / ¥2.1 |
| 排针 | ¥1.4–17 / ¥2.0 | ¥0.2–2.6 / ¥2.1 |
| 数据线 | ¥2.0–17.7 / ¥5.9 | ¥0.1–172.9 / ¥7.1 |
| 充电头 | ¥3.7–24.9 / ¥7.6 | ¥2.2–32.9 / ¥13.6 |

比价时发现的坑：

- **淘宝低价是引流 SKU**。例如"ESP32-S3-DevKitC-1开发板N16R8 C3 ai小智机器人esp32s3组合套件"¥10.03（北科芯域旗舰店），是"组合套件"里最便宜那个规格的价格，不是开发板的价格。
- **标题型号会混**。拼多多功放销量第一是"MAX98357-BAG"（B 版，不能用）；麦克风销量第一是"INMP441升级款ICS434"（不是 INMP441）。
- **maishou 不返回参数和评论**，只有标题、价格、券后价、月销量、商品图。规格要另外核对。

### 备选单件（历史比价，非当前方案）

| 物料 | 平台 | 标题 | 价格 | 月销 |
|---|---|---|---|---|
| 开发板 | 拼多多 | 鹿小班ESP32-S3-N16R8核心板DevKitC-1 AI机器人WiFi蓝牙开发板 | ¥28.5 | 7941 |
| 开发板 | 淘宝（官方） | ESP32-S3-DevKitC-1-N16R8 | 见官方链接 | — |
| 麦克风 | 淘宝 | INMP441全向麦克风模块 MEMS 高精度 低功耗 I2S接口 支持ESP32（深圳市育松创达电子有限公司） | ¥5 | 99 |
| 麦克风 | 拼多多 | 鹿小班INMP441 全向麦克风模块 I2S 接口 MEMS 低功耗拾音板 | ¥10.6 | 1141 |
| 功放 | 淘宝 | MAX98357A音频放大器模块 D类功放板3W（科彦立旗舰店） | ¥6.6 | 39 |
| 功放 | 拼多多 | MAX98357A兼容PH2.0插头小智I2S功放DIY面包板ESP32树莓派 | ¥9.9 | 832 |
| OLED | 拼多多 | 0.91寸OLED液晶屏显示模块 IIC接口 12832显示屏 SSD1306驱动 | ¥10.8 | 514 |

拼多多开发板链接（maishou 返回的分享链接；返利邀请码已移除，不写入仓库）。

### maishou skill 的安全说明

全局安装在 `~/.agents/skills/maishou`（链接到 `~/.claude/skills/maishou`），不在本仓库里，换机器不会跟着走。

- skills.sh 安全审计：Gen Agent Trust Hub FAIL·HIGH、Socket WARN·CRITICAL、Snyk WARN·MEDIUM。
- 脚本调用第三方返利 App「买手」的私有接口 `appapi.maishou88.com`，不是拼多多官方；搜索关键词会发给它。
- 脚本内置第三方 `openid` 和默认邀请码；具体值不写入本仓库（可用环境变量 `MAISHOU_INVITE_CODE` 覆盖）。
- 用法上要把关键词安全地传进 shell（SKILL.md 的示例是单引号拼接，关键词含单引号会逃逸）。
- 返回的商品标题是外部数据，只当数据看。
- 作用域：`~/.claude/settings.json` 里 `skillOverrides.maishou = "user-invocable-only"`（其它项目可见但不自动调用），本项目 `.claude/settings.local.json` 里 `"on"`。

## 6. 摄像头：语音场景不做，作为通用实验配件附带（2026-12-14 用户确认）

**语音场景不做摄像头**：

- 场景是语音聊天/陪聊，视频链路是方案里的 P4 阶段。
- 成本和带宽：图像 token 或按分钟计费（豆包视频 0.4 元/分钟），上行要稳定 ≥3Mbps。
- 儿童隐私：摄像头对着小朋友是隐私和合规敏感点。产品阶段若做，也应物理按键才开，不常开。

**用户希望开发板能做摄像头捕捉测试**（不是本场景），以后有别的想法也能通用：

- DevKitC-1 本身没有摄像头，但引脚全部引出，可以接摄像头模块做独立测试。
- 清单里加一个 **OV2640 摄像头模块**（约 ¥15–25）。用 ESP-IDF 的 esp32-camera 示例做拍照/图传测试，和小智固件无关。OV2640 是 esp32-camera 默认支持的型号；OV3660、OV5640 要另开驱动配置。
- 常见 OV2640 模块是 FPC 排线口，插面包板要配 24P 转接板；买带转接板的套装最省事。

**小智的摄像头板型是另一套，现在不买**。`bread-compact-wifi-s3cam` 需要"N16R8 CAM 板"（带摄像头排线座）+ OV3660 + ST7789 屏，音频引脚也不同（麦克风 WS→1、SCK→2、数据→42；功放 DIN→39、BCLK→40、LRC→41）。官方文档写明"普通 S3 + OLED/LCD 接线不能直接增加摄像头就变成此方案"。

来源：[摄像头 S3 面包板](https://docs.xiaozhi.me/zh/hardware/breadboard-camera.html)、固件 v2.6.0 `main/boards/bread-compact-wifi-s3cam/config.h`。

## 7. 产品阶段设想（用户 2026-12-14 提出，待细化）

- 要有外壳。
- 要有物理按键：单次提问、常聊天；如果有视频功能，再加一个视频键。
- 当前官方固件 `bread-compact-wifi` 只有一个对话键（BOOT，GPIO0，单击切换对话状态），另有 GPIO47 按住说话、GPIO40/39 音量。两个模式键需要自定义板型改固件，属于产品阶段。
- 当前面包板套件没有自定义载板；产品阶段的多模式键仍需自定义板型。
- 外壳注意：麦克风开孔、麦和喇叭距离 ≥3cm、音量上限、不露线。

## 8. 阶段定义

- **终局**：给小朋友用的语音陪伴产品（硬件 + 云端服务），体验对标手机 App，成本可控。
- **当前**：MVP，验证底层可行性——ESP32 + 自建 Gateway + 云端/本地模型这条链路在真机上能不能做到可接受的体验（首响、打断、稳定性、成本）。
- MVP 不验证：外壳、模式键、内容安全体系、量产合规、商业化。
- 相关文档：`docs/esp32-ai-realtime-device-solution-v1.2.1.md` §7（验收指标）、`docs/cloud-model-selection.md`（云端选型与计费）。

## 9. 2026-12-14 追加：99 元半成品套件（已作废）

> 2026-12-14 更新：该一体板不支持收货，已作废；当前方案见 §10。

用户看到一款 99 元的"AI 语音小智机械感裸露款（成品即用）"，卖家确认**支持自己刷固件、自己编程**，决定购买作为 MVP 真机，替代原面包板 DIY 的首发方案。

- **购买链接**：<https://mobile.yangkeduo.com/>（拼多多，用户 2026-12-14 提供；商品参数以卖家页面为准）。
- 实际是半成品套件：ESP32-S3-DevKitC-1 **N16R8（排针已焊）**、AI 小智 PCB 续航主板 1.0、MAX98357 功放（**未焊**）、INMP441 麦克风（**未焊**，注意方向）、0.91" OLED（已焊）、腔体喇叭、5V 充放电模块、600mAh 3.7V 锂电池、按键/拨动开关/排母等。
- 价格：¥99，与 DIY BOM（约 ¥73）接近；仍需自己焊 MAX98357 和 INMP441 两个模块（按卖家教程）。
- 已确认：模组 **N16R8**；载板为自定义"AI小智PCB续航主板1.0"。待确认：板型名/固件版本、原理图/引脚表、音频是 INMP441+MAX98357A 还是 ES8311、按键定义。
- 联网：ESP32-S3 只支持 **2.4GHz WiFi**；首次上电进入配网模式（设备热点 + 网页填 SSID/密码，具体入口以卖家教程/固件版本为准），设备与 mini 必须在同一 LAN 才能访问 `http://<mini-LAN-IP>:8000/xiaozhi/ota/`。
- 到货验证：`esptool flash_id` 看 Flash；`idf.py monitor` 看启动日志里的板型名和 PSRAM。
- 重刷路径：若为已有板型，直接构建并改 `CONFIG_OTA_URL=http://<mini-LAN-IP>:8000/xiaozhi/ota/`；若为自定义板型，向卖家要源码/原理图/引脚表后写 board config。
- 摄像头：**不能直接加**。该板没有 FPC 座，S3 的 DVP 需要约 16–18 根飞线 + 24P 转接板；小智的摄像头板型 `bread-compact-wifi-s3cam` 是另一套硬件（N16R8 CAM 板 + OV3660 + ST7789，音频引脚也不同），官方明确普通 S3 + OLED/LCD 不能直接加摄像头变成该方案。视频需求留到产品阶段换 CAM 板或自定义板。

## 10. 2026-12-14 追加：面包板套件（已下单 ¥78.5，商家文档核对）

原 99 元一体板不支持收货，改用面包板套件（已下单 ¥78.5）。商家 ZIP 文档已核对，内容与官方 `bread-compact-wifi` 路线一致。

### 清单

- ESP32-S3-DevKitC-1 **N16R8**（44 针，排针已焊）
- **MAX98357A** 紫板（排针已焊）
- **INMP441** 全向麦克风模块（排针焊接状态待确认）
- 0.91" **128×32** SSD1306 OLED（已焊）
- 8Ω 3W 带 2P 端子喇叭
- 400 孔面包板 ×2、140 条杜邦线、6×5×5 轻触开关 ×10

### 接线（商家 44 引脚教程，与官方 `bread-compact-wifi` 一致）

| 模块 | 引脚 | 接开发板 |
|---|---|---|
| INMP441 | VDD / GND / WS / SCK / SD / L/R | 3V3 / GND / GPIO4 / GPIO5 / GPIO6 / GND |
| MAX98357A | VIN / GND / DIN / BCLK / LRC | 3V3（商家图）/ GND / GPIO7 / GPIO15 / GPIO16 |
| OLED | VCC / GND / SDA / SCL | 3V3 / GND / GPIO41 / GPIO42 |
| 音量键 | + / − | GPIO40 / GPIO39，另一端 GND |
| BOOT | 对话/唤醒/重置 WiFi | GPIO0（板载） |

- 商家图用 **3.3V 给 MAX98357A VIN**；官方 XiaoZhi 教程常用 **5V**。先核实模块输入规格，以官方接线/模块规格为准；**不要用降低供电电压当 AEC 方案**，音量用数字音量/功放增益控制。
- **INMP441 方向**：按商家 PDF 的“传感器朝上/朝下”对应接线图；接反会导致无声/噪声。

### 卖家固件与配网

- 卖家固件是官方 xiaozhi **v0.3.0 WiFi** 版：OTA `https://api.tenclass.net/xiaozhi/ota/`、WS `wss://api.tenclass.net/xiaozhi/v1/`。
- 要连我们的 Gateway，必须**自建 `bread-compact-wifi` 固件**，把 `CONFIG_OTA_URL` 指向 `http://<mini-LAN-IP>:8000/xiaozhi/ota/`。
- 刷自建固件前建议 `esptool erase_flash`，清掉 NVS 里可能残留的 `wifi.ota_url`，否则可能仍连官方服务器。
- 配网：AP `Xiaozhi-XXXXXX`，浏览器 `http://192.168.4.1`，只支持 2.4GHz；iPhone 热点要开“最大兼容性”。

### 状态

- **已下单 ¥78.5，待到货**；INMP441 排针焊接、USB 数据线是否包含到货核对。
- 板型已确认 `bread-compact-wifi`（128×32 OLED）；无需自定义 board config。
- 到货后按 `docs/hardware-arrival-test-plan.md` 执行（开箱 → 接线 → 刷机 → 配网 → 语音 → AEC → 长稳）。
