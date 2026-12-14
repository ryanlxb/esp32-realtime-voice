# 硬件到货测试流程（2026-12-14）

> 适用：ESP32-S3 N16R8 面包板套件（DevKitC-1 + MAX98357A + INMP441 + 128×32 OLED + 面包板/杜邦线），已下单 ¥78.5。
> 目标：从开箱到真机语音闭环，再到 AEC/全双工 POC。
> 原则：**先硬件、再固件、再网络、再语音、最后 AEC**；每一步有明确通过标准和失败排查。
> 相关：`docs/hardware-procurement.md` §10、`docs/aec-full-duplex-poc.md`、方案 v1.2.1 §7。

## 0. 到货前准备

- 确认 mini 在线：`curl http://<mini-LAN-IP>:8000/healthz`；launchd `com.xiaozhi.gateway` 运行中。
- macOS 工具：`python -m pip install "esptool>=5,<6"`；ESP-IDF 6.1（建议 release/v6.1）；libopus（Gateway 测试用）。
- 确认路由器 **2.4GHz** SSID/密码；关闭 AP 隔离/访客隔离；mini 做 DHCP 保留。
- 准备 **Type-C 数据线**（能传数据，不是只充电）、5V/2A 电源、万用表（可选）、镊子。
- 保存卖家 ZIP 的接线图/烧录 PDF/WiFi PDF/`merged-binary.bin`；**不要运行 Windows `.exe`**，用 `esptool`。
- 目标 OTA 地址：`http://<mini-LAN-IP>:8000/xiaozhi/ota/`。

## 1. 开箱与 BOM 核对

| 物料 | 期望 | 实际 | 结果 |
|---|---|---|---|
| 主控 | ESP32-S3-DevKitC-1 **N16R8**，44 针，排针已焊 | | |
| 功放 | **MAX98357A** 紫板，排针已焊 | | |
| 麦克风 | **INMP441**，排针焊接状态确认 | | |
| 屏幕 | 0.91" **128×32** SSD1306，I2C 4 针，已焊 | | |
| 喇叭 | 8Ω 3W，2P 端子 | | |
| 面包板 | 400 孔 ×2 | | |
| 杜邦线 | 140 条，14 种 | | |
| 按键 | 6×5×5 轻触开关 ×10 | | |
| 数据线 | Type-C 数据线（清单未写，确认） | | |

- 检查模块有无物理损坏、排针是否焊歪。
- INMP441 若未焊排针：焊 6 个脚，注意方向（见 §2）。
- DevKitC 的 sRGB 灯开关可能未焊；不影响主功能，OLED 可看状态。

**通过**：物料齐全、无损坏、N16R8/MAX98357A/OLED 128×32 确认。
**失败**：缺件/型号不对 → 联系卖家。

## 2. 接线（按商家 44 引脚教程）

| 模块 | 引脚 | 接开发板 |
|---|---|---|
| INMP441 | VDD / GND / WS / SCK / SD / L/R | 3V3 / GND / GPIO4 / GPIO5 / GPIO6 / GND |
| MAX98357A | VIN / GND / DIN / BCLK / LRC | 3V3（商家图）/ GND / GPIO7 / GPIO15 / GPIO16 |
| OLED | VCC / GND / SDA / SCL | 3V3 / GND / GPIO41 / GPIO42 |
| 音量键 | + / − | GPIO40 / GPIO39，另一端 GND |
| BOOT | 对话/唤醒/重置 WiFi | GPIO0（板载） |

- **INMP441 方向**：按商家 PDF 的“传感器朝上/朝下”对应接线图；接反会无声/噪声。
- 功放 VIN：商家图接 **3.3V**，官方 XiaoZhi 面包板教程常用 **5V**。先核实模块输入规格，以官方接线/模块规格为准；**不要用降低供电电压当 AEC 方案**——它只降低最大功率，不消除回声。音量用数字音量/功放增益控制。
- 接线前断电；3V3/GND 各用独立面包板排；麦克风和喇叭距离 **≥3cm**，喇叭不正对麦克风。
- 用万用表检查 3V3-GND 不短路，再上电。

**通过**：上电后 OLED 亮、无发热/异味。
**失败**：不亮/发热 → 立即断电，检查电源短路和模块方向。

## 3. 硬件冒烟测试（先不刷我们的固件）

1. USB-C 接 **UART 口**（Type-C 朝下时右侧；左侧是 USB 口）。
2. 读 Flash：
   ```bash
   python -m esptool --chip esp32s3 --port /dev/cu.usbmodemXXXX flash_id
   ```
   记录 chip/flash 大小。
3. 看启动日志：
   ```bash
   python -m esptool --chip esp32s3 --port /dev/cu.usbmodemXXXX run
   # 或 idf.py -p /dev/cu.usbmodemXXXX monitor
   ```
   按 RST，检查：板型名、PSRAM 8MB、OLED 初始化、AFE 版本、mic/ref 数量、有无 panic。
4. 可选：烧卖家固件验证硬件（地址 0x0）：
   ```bash
   python -m esptool --chip esp32s3 --port /dev/cu.usbmodemXXXX write_flash 0x0 merged-binary.bin
   ```
   重启看 OLED 是否显示配网二维码/状态。

**通过**：启动无 panic；OLED 正常；日志显示 N16R8/8MB PSRAM。
**失败**：启动循环 → 换数据线/USB 口/供电；无 PSRAM → 模组不对；无 OLED → 查 SDA/SCL/地址 0x3C。

## 4. 刷自建固件（`bread-compact-wifi` + 我们的 OTA）

```bash
# 1. 拉固件（v2.6.0 或当前稳定版）
git clone --branch v2.6.0 https://github.com/78/xiaozhi-esp32.git
cd xiaozhi-esp32

# 2. 设置目标与板型
idf.py set-target esp32s3
idf.py menuconfig
#   - Board: bread-compact-wifi（128×32 OLED）
#   - Flash size: 16MB；PSRAM: enabled
#   - CONFIG_OTA_URL=http://<mini-LAN-IP>:8000/xiaozhi/ota/

# 3. 构建（二选一）
python scripts/build.py bread-compact-wifi --name bread-compact-wifi --language zh-CN
# 或 idf.py build
```

- **刷前擦除**（清掉卖家固件可能残留的 NVS `wifi.ota_url`）：
  ```bash
  python -m esptool --chip esp32s3 --port /dev/cu.usbmodemXXXX erase_flash
  ```
- 烧录：
  ```bash
  python -m esptool --chip esp32s3 --port /dev/cu.usbmodemXXXX write_flash 0x0 merged-binary.bin
  # 或 idf.py -p /dev/cu.usbmodemXXXX flash
  ```
- 看日志确认板型和 OTA URL：
  ```bash
  idf.py -p /dev/cu.usbmodemXXXX monitor
  ```

**通过**：日志显示 `bread-compact-wifi`、OTA 指向 mini、无旧 `api.tenclass.net`。
**失败**：仍连官方服务器 → `erase_flash` 后重刷；板型不对 → 检查 build target/board；不启动 → 检查 Flash 大小/分区表。

## 5. WiFi 配网

1. 设备进入配网模式：OLED 显示二维码，AP 名 `Xiaozhi-XXXXXX`。
2. 手机/电脑连该 AP；浏览器打开 `http://192.168.4.1`。
3. 选 **2.4GHz** WiFi，输入密码，Connect；显示 Done 后设备重启。
4. 验证：
   ```bash
   curl http://<mini-LAN-IP>:8000/healthz
   # Gateway 日志应出现 device session ... started / OTA 请求
   ```

**通过**：设备连上 mini 的 Gateway（不是 `api.tenclass.net`），OLED 显示在线。
**失败**：5GHz → 换 2.4G；WPA3-only → WPA2；AP 隔离 → 关闭；IP 不通 → DHCP 保留/防火墙 8000。

## 6. 语音闭环（本地模式，零 API 费用）

- mini 上 `PROVIDER=local`，launchd 运行中；模型已安装。
- 设备按 BOOT / 说“你好小智”，问一个简单问题。
- 检查：
  - 麦克风上行：Gateway 日志 `uplink_frames` 增长。
  - ASR/LLM/TTS：能听到回复；日志有响应记录。
  - 打断：播放时插话，本地停止应 ~0ms，Gateway 发送 cancel。
  - 用量：`logs/usage.jsonl` 全 0。
- 记录：热态首响、冷启动首响、本地停止时延、打断后二轮是否正常。

**通过**：能听清回复、无断流、打断正常（先接受半双工）。
**失败**：无麦克风 → 查 INMP441 方向/L-R/WS-SCK-SD；无声音 → 查功放 DIN/BCLK/LRC、VIN 3.3V/5V、喇叭；杂音 → 供电/地线/麦克风距离。

## 7. 云端 A/B（待 Key，可选）

- 申请百炼/火山语音 Key，填入 mini `.env`，重启 launchd。
- `PROVIDER=doubao` 或 `qwen`；`/providers` 确认出现云端选项。
- 同一组问题对比：首响、音色、打断、usage/账单。
- 验证预算：`DAILY_BUDGET_CNY` + `BUDGET_ENFORCE=true`；超限新会话应 402。

**通过**：云端音色/体验符合预期；usage 与实际账单对得上；预算熔断生效。
**失败**：Key/模型/音色 ID 错误 → 看原始事件 JSONL；账单异常 → 先停云端，查 C-1/C-2。

## 8. AEC / 全双工 POC（P3 核心）

按 `docs/aec-full-duplex-poc.md` 实现：

- 参考信号：复制**最终播放 PCM**（重采样/音量之后）到 Reference Ring Buffer。
- 24k → 16k 重采样；与麦克风帧按时间戳对齐；32ms 帧、int16、16 字节对齐。
- ESP-SR `AEC_MODE_FD_LOW_COST`，`filter_length=4`，`NLP_NORMAL` 起步。
- 播放期间持续采集；AEC 后做 VAD；本地先停再发 cancel。

测试矩阵：

| 场景 | 通过标准 |
|---|---|
| AI 播放，用户不说话 10 分钟 | 不误触发 VAD、不自我打断 |
| AI 播放，正常音量插话 | 能识别并打断 |
| AI 播放，低声插话 | 不被 AI 声音完全掩盖 |
| 连续插话 100 次 | 成功率 ≥95% |
| 高音量播放 | 不啸叫、不持续自我打断 |
| 本地停止 | P95 ≤50ms |
| AEC 连续运行 | 无内存持续增长/任务阻塞 |

记录：ERLE、近端语音清晰度/识别率、误触发/误打断、CPU/RAM/heap。
对照：A 不开 AEC；B 开 FD_LOW_COST + 软件参考；C 调 NLP/音量/参考延迟。

**失败退路**：先调声学布局（麦克风/喇叭距离、开孔、音量）→ 双麦 → 带 codec 回采的板；不要为此升级 P4。

## 9. 稳定性 / 长稳

- 8h + 24h soak；监控 heap/PSRAM、最大连续块、DMA、WiFi 重连、Session 重建。
- 弱网：限速/加延迟，检查降级和恢复。
- 断网/重启：设备重连 ≤3s；Gateway 不崩；预算/用量不丢。

**通过**：无崩溃、heap 稳定、重连正常。
**失败**：内存泄漏/看门狗/WiFi → 收集串口 + Gateway 日志，定位后再跑。

## 10. 证据与记录

- 保存：串口日志、`logs/gateway.*.log`、`logs/usage.jsonl`、测试音频/视频、延迟统计、接线照片。
- 填写测试结果表：

| # | 测试 | 预期 | 实际 | 结果 | 备注 |
|---|---|---|---|---|---|
| 1 | BOM/接线 | 全部匹配 | | | |
| 2 | 启动 | 无 panic，OLED 亮 | | | |
| 3 | WiFi | 连上 mini Gateway | | | |
| 4 | 语音闭环 | 可听清、可打断 | | | |
| 5 | 本地首响 | 热态 ~1.5s / 冷启动 ~3.2s | | | |
| 6 | 云端 A/B | 待 Key | | | |
| 7 | AEC POC | 见 §8 | | | |
| 8 | 8h/24h soak | 无崩溃/泄漏 | | | |

- 把实际板型、固件版本、引脚、问题、AEC 结果更新到仓库并 push。

## 11. 失败排查速查

| 现象 | 先查 |
|---|---|
| 不上电 | 数据线/USB 口/UART 口/5V 2A |
| 启动循环 | `erase_flash` 重刷；Flash 大小/分区；BOOT/RST |
| 无 OLED | SDA/SCL=41/42；地址 0x3C；3.3V |
| 无麦克风 | INMP441 方向；L/R 接 GND；WS/SCK/SD=4/5/6 |
| 无声音 | DIN/BCLK/LRC=7/15/16；VIN 3.3V/5V；喇叭 8Ω |
| WiFi 失败 | 2.4G；WPA2；AP 隔离；192.168.4.1；iPhone 最大兼容性 |
| 连不上 Gateway | mini IP/8000 防火墙；`PUBLIC_URL`；OTA URL |
| 仍连官方服务器 | `erase_flash`；确认 `CONFIG_OTA_URL`；看启动日志 |
| 预算 402 | 正常熔断；调 `DAILY_BUDGET_CNY` 或次日重置 |

## 12. 到货当天 checklist

- [ ] BOM 核对完成
- [ ] 按 44 引脚接线，INMP441 方向正确
- [ ] `flash_id` / `monitor` 正常
- [ ] 卖家固件能启动（可选）
- [ ] `erase_flash` + 自建 `bread-compact-wifi` 烧录
- [ ] 2.4GHz 配网，连上 mini Gateway
- [ ] 本地语音闭环（听清、打断）
- [ ] 记录首响/打断/日志
- [ ] AEC POC 第一轮
- [ ] 证据归档 + 文档更新
