# 软件参考 AEC / 全双工 POC（2026-12-14）

> **目标**：在 ESP32-S3 N16R8 面包板套件（DevKitC-1 + INMP441 + MAX98357A）上，验证“AI 播放时用户可自然插话”。
> **结论先行**：该板没有 codec 回采，但 ESP-SR 的 AEC 接口接受 `mic` + `ref` 两路输入，`ref` 可以由固件复制**最终播放 PCM**提供（软件参考）。这是 POC 计划，不是已验证结论；官方数据只代表 AEC 模块本身。
>
> 相关：`docs/hardware-procurement.md` §3、方案 v1.2.1 §4.3/§6.3、C-10。

## 1. 先区分三种“双工”

| 类型 | 含义 | 当前判断 |
|---|---|---|
| 通信全双工 | 麦克风持续上行，同时接收下行音频 | ESP32-S3 I2S 支持；Gateway 已实现双工 |
| 声学全双工 | AI 播放时，麦克风仍能听清用户并去掉自己的回声 | **本 POC 的目标**；需要 AEC |
| 交互全双工 | 用户随时插话，AI 停止旧回答并转新问题 | 声学全双工 + 本地 VAD + 本地先停 + 云端 cancel |

## 2. 硬件与信号链

- 主控：ESP32-S3 N16R8（8MB PSRAM）
- 麦克风：INMP441（I2S RX）
- 功放：MAX98357A（I2S TX）
- 扬声器：腔体喇叭
- 功放供电：商家接线图用 3.3V；官方 XiaoZhi 教程常用 5V。先核实模块规格；不要用降低供电电压当 AEC 方案，音量用数字音量/功放增益控制。
- 无独立 Audio Codec，无硬件回采

```
AI PCM 24k ──▶ 重采样/音量 ──▶ I2S TX ──▶ MAX98357A ──▶ 喇叭
                    │
                    └──▶ Reference Ring Buffer ──▶ 重采样 16k ──▶ 时间对齐
                                                                      │
INMP441 ──▶ I2S RX ──▶ 16k PCM ──▶ ESP-SR AEC ◀──────────────────────┘
                                      │
                                      ▼
                                  NS ──▶ VAD ──▶ Opus ──▶ Gateway
                                      │
                                      └──▶ 本地打断控制（本地先停，云端异步 cancel）
```

## 3. 实现要点

1. **参考信号必须是最终播放 PCM**：不能直接拿云端原始 PCM；设备端如果做了重采样、音量、混音，要复制这些处理之后的播放数据。
2. **采样率统一**：ESP-SR AEC 目前只支持 **16kHz**；模型输出常见 24kHz，需要先重采样到 16kHz 再送 AEC。
3. **时间对齐**：播放缓冲、I2S DMA、重采样都会引入延迟；参考帧与麦克风帧必须按时间轴对齐。建议用带时间戳的 ring buffer，先测出实际播放延迟。
4. **AEC 配置**：从 `AEC_MODE_FD_LOW_COST` 开始，`filter_length=4`，`sample_rate=16000`，1 麦 + 1 参考；`nlp_level` 先 `NORMAL`，再试 `AGGR`。官方接口：
   - `aec_create_from_config(&config)`
   - `aec_get_chunksize(aec)`
   - `aec_process(aec, mic, ref, out)`（线性 + 非线性）
   - `aec_nlp_process(aec, out)`（FD 模式可选）
   - 缓冲区用 `int16_t`，建议 `heap_caps_aligned_alloc(16, ...)` 做 16 字节对齐。
5. **单麦可以**：官方 API 支持 `mic_num=1, ref_num=1`；双麦（`MMNR`）是后续改善方向，不是前置条件。
6. **播放期间持续采集**：不能因为 Playback 状态变成 PLAYING 就停 Capture；这正是方案 C-10 要真机验证的点。
7. **本地 VAD 放在 AEC 之后**：否则容易把 AI 自己的声音当成用户说话。
8. **本地先停**：检测到插话后先停本地播放，再发 abort/cancel；不要等云端确认。

## 3.1 与 XiaoZhi 音频链路的集成点（P0）

当前 `bread-compact-wifi` 使用 `AUDIO_I2S_METHOD_SIMPLEX`：I2S RX（INMP441）和 I2S TX（MAX98357A）是独立路径；这不等于只能半双工，但当前 AFE 的输入格式通常只有 **M（麦克风）**，没有 **R（播放参考）**。要把软件参考 AEC 真正接进 XiaoZhi，必须先定位并修改这些位置：

1. `main/boards/bread-compact-wifi/config.h`
   - 确认 `AUDIO_I2S_METHOD_SIMPLEX`、引脚、采样率。
2. `main/audio/audio_service.cc` / `audio_service.h`
   - 采集任务（I2S RX）和播放任务（I2S TX）的 PCM 数据流；在播放 PCM 写入 I2S 前复制参考。
3. `main/audio/codecs/no_audio_codec.cc`
   - `Read` / `Write` 是 Simplex 的入口；确认在哪里能拿到**最终播放 PCM**（重采样/音量之后）。
4. `main/audio/processors/afe_audio_processor.cc`
   - AFE 的 `afe_config_init` 输入格式目前可能是 `"M"`；需要改成 `"MR"`（1 麦 + 1 参考）或自定义 AEC 适配器。
   - 确认 `afe_feed` 的输入是通道交错格式；参考帧与麦克风帧时间对齐。
5. `main/application.cc` / `audio_service` 状态机
   - 播放期间不能停止采集（C-10）；`listen.stop` 只在真正停止输入/物理静音时发送。

两种可行接法：

- **A. AFE M+R**：把参考 PCM 作为第二通道与麦克风交错送入 AFE，配置 `"MR"`；改动集中在 AFE 输入格式和播放参考缓冲。
- **B. 自定义 AEC Adapter**：在 AFE 前直接调用 `aec_process(mic, ref, out)`，把 `out` 作为麦克风 PCM 送入现有 AFE/Opus；改动集中在音频处理器。

验收第一步不是“能跑”，而是：

- 串口打印 mic/ref/out 的帧数、采样率、时间戳；
- 用本地 WAV 回放，确认参考与麦克风对齐；
- 确认 AFE/Opus 实际消费的是 AEC 输出，而不是原始麦克风。

不能只写一个独立的 AEC Task，然后认为 XiaoZhi 原有采集自动使用了 AEC 输出；必须确认数据流真的经过 AEC。

## 4. 官方参考数据（仅 AEC 模块本身）

ESP-SR 官方文档给出的 `AEC_MODE_FD_LOW_COST` 参考值（16kHz、单通道、ESP32-S3 @240MHz）：

| 指标 | 数值 |
|---|---|
| 内部 RAM | 30.9 KB |
| PSRAM | 90.0 KB |
| 每 32ms 帧耗时 | 6.28 ms |
| CPU 占用 | 19.6% |

注意：这是 AEC 模块的测试数据，**不含 Wi-Fi、Opus、Realtime、LVGL、其他任务**；整机资源要重新测。

## 5. 测试矩阵与验收（工程目标，非厂商保证）

| 场景 | 验收目标 |
|---|---|
| AI 单独播放，用户不说话 | 10 分钟不误触发 VAD、不自我打断 |
| AI 播放，用户正常音量插话 | 能正确识别并打断 |
| AI 播放，用户低声插话 | 不被 AI 声音完全掩盖 |
| AI 播放，用户连续插话 100 次 | 成功率 ≥95% |
| 扬声器高音量 | 不啸叫、不持续自我打断 |
| 本地停止播放 | P95 ≤50ms |
| AEC 连续运行 | 无内存持续增长、无任务阻塞 |

对照实验：

- A：不启用 AEC。
- B：启用 `AEC_MODE_FD_LOW_COST` + 软件 Reference。
- C：在 B 上调整 NLP 等级、扬声器音量、参考信号延迟。

记录指标：AEC 前后 ERLE、近端语音清晰度/识别率、误触发/误打断次数、本地停止时延、CPU/RAM/heap。

> 不要只看 ERLE：过度抑制会损伤用户自己的声音，必须同时检查近端语音质量。

## 6. 失败后的退路

1. 先检查声学：麦克风与喇叭距离、开孔、腔体、音量上限；这些往往比算法更决定成败。
2. 再试双麦（`MMNR`）或更好的麦克风/腔体。
3. 仍不足 → 换带明确播放参考通道的 codec 板（如 Korvo-2/BOX-3），但**买之前核对固件板型/AEC 配置**；codec 本身不自动解决 AEC。
4. 不建议为此升级到 ESP32-P4；S3 的算力不是主要瓶颈。

## 7. 官方参考

- [ESP-SR AEC（中文）](https://docs.espressif.com/projects/esp-sr/zh_CN/latest/esp32s3/acoustic_echo_cancellation/README.html)
- [ESP-SR AFE（中文）](https://docs.espressif.com/projects/esp-sr/zh_CN/latest/esp32s3/audio_front_end/README.html)
- [ESP-IDF I2S（ESP32-S3）](https://docs.espressif.com/projects/esp-idf/en/latest/esp32s3/api-reference/peripherals/i2s.html)

## 8. 状态

> 到货总流程见 `docs/hardware-arrival-test-plan.md`；本节是 AEC 专项部分。

- ⬜ 待硬件到货后，在 xiaozhi 固件分支实现软件参考 AEC POC。
- ⬜ 先本地 WAV 回放测试，再接 Realtime Gateway。
- ⬜ 记录整机 CPU/RAM/heap 与测试矩阵结果。
