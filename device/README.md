# edge_volly

基于 ESP32-S3 + ESP-IDF v5.5 的语音智能交互设备。设备侧负责本地语音唤醒、音频采集编码上传、接收云端 TTS 解码播放、多轮对话状态管理，以及通过 MCP 协议执行远端 AI 下发的设备控制指令。

## 功能概览

| 能力 | 状态 | 说明 |
|------|------|------|
| 本地语音唤醒 | 已完成 | ESP-SR MultiNet mn5q8_cn，支持自定义唤醒词（默认"你好老登"） |
| 本地命令词 | 已完成 | "停一下" → 结束会话并回到待命 |
| 音频上行 | 已完成 | 麦克风 PCM → Opus 编码 → WebSocket 二进制帧 → 云端 |
| 音频下行 | 已完成 | 云端 Opus 帧 → 解码 → I2S 扬声器播放，支持 EOS sentinel 机制 |
| 多轮对话 | 已完成 | TTS 播完自动恢复 listening，60s 会话超时 |
| MCP 工具调用 | 已完成 | servo.set_angle / servo.register_motion / servo.play_motion / speaker.play_beep / display.show_status 等 |
| BOOT 按钮 | 已完成 | GPIO 0 按键 toggle：按一下唤醒，再按一下停止 |
| Wi-Fi 配网 | 已完成 | SoftAP 网页配网，支持多网络保存和自动切换 |
| WebSocket 会话 | 已完成 | TLS/WSS，自动重连，hello 握手，二进制帧快速路径 |
| OLED 显示 | 降级运行 | 硬件异常时自动 disable，不影响主流程 |
| 舵机控制 | 已完成 | 双舵机 PWM 控制，启动归中，支持命名动作编排与触发播放 |

## 硬件平台

- **MCU**: ESP32-S3（双核 240MHz，OCT PSRAM 80MHz）
- **Flash**: 16MB QIO
- **麦克风**: INMP441（I2S0，16kHz/16-bit/mono）
- **功放**: MAX98357A（I2S1，16kHz/16-bit/mono）
- **显示**: SSD1306 OLED 128x32（I2C）
- **舵机**: 2 × PWM（LEDC）
- **用户按键**: BOOT（GPIO 0）

### 引脚分配

| 外设 | 引脚 | GPIO |
|------|------|------|
| 麦克风 BCLK/WS/DIN | I2S0 | 4 / 5 / 6 |
| 功放 BCLK/LRC/DOUT | I2S1 | 15 / 16 / 7 |
| OLED SCL/SDA | I2C | 40 / 41 |
| 舵机 1/2 | LEDC PWM | 17 / 18 |
| BOOT 按键 | GPIO | 0 |

详细引脚规划见 `main/pinout.h`。

## 代码结构

```
main/
├── main.cc                 程序入口：初始化驱动、组装依赖、启动 Application
├── pinout.h                GPIO 引脚集中定义
│
├── app/                    应用编排层
│   ├── application.h/cc    核心状态机、事件分发、会话生命周期管理
│   ├── device_services.h/cc 硬件服务抽象接口 + Legacy 适配器
│   └── device_state.h      设备状态枚举
│
├── audio/                  音频子系统（最大模块）
│   ├── mic.h/cc            I2S 麦克风驱动（C 接口）
│   ├── speaker.h/cc        I2S 功放驱动（C 接口）
│   ├── audio_uplink_pipeline.h/cc    上行：mic → PCM queue → Opus 编码 → Protocol
│   ├── audio_downlink_pipeline.h/cc  下行：Opus queue → 解码 → speaker_write
│   ├── opus_audio_encoder.h/cc       Opus 编码器封装
│   ├── opus_audio_decoder.h/cc       Opus 解码器封装（esp_audio_simple_dec）
│   ├── wake_service.h/cc   本地唤醒 + 命令词检测（ESP-SR MultiNet）
│   ├── wake_config.h/cc    唤醒词 NVS 配置读写
│   ├── wake_word_catalog.h  候选唤醒词列表（固件内置）
│   └── wav_asset_registry.h/cc  WAV 资源注册表
│
├── board/                  板级初始化（NVS、事件循环、网络栈）
├── certs/                  TLS CA 证书（嵌入固件）
├── control/                MCP 服务端（JSON-RPC 2.0 工具注册与分发）
├── display/                SSD1306 OLED 驱动
├── network/                网络生命周期抽象
├── protocol/               协议层（Protocol 抽象 + WebSocket 实现 + Null 占位）
├── servo/                  舵机 PWM 驱动
├── wifi/                   SoftAP 网页配网 + 凭证加密存储
└── assets/                 嵌入资源（wake_reply.wav、多语言 OGG 等）

storage/                    SPIFFS 分区内容
└── srmodels.bin            ESP-SR 语音识别模型

tools/
├── build_srmodels.py       从 esp-sr 组件构建 srmodels.bin
└── generate_dev_tls.sh     生成开发环境 TLS 证书

docs/                       设计文档（8 篇）
```

## 系统架构

```
┌─────────────────────────────────────────────────────────────┐
│                      Application (状态机)                     │
│  事件队列 ← 网络状态 / 协议状态 / 云端 JSON / 唤醒 / 按键     │
│  ├── StartListeningSession  →  上行开始推流                   │
│  ├── PauseStreaming          →  云端 VAD 停止                 │
│  ├── ResumeListening         →  TTS 播完恢复听（多轮）        │
│  └── EndSession              →  全部停止回 idle               │
├────────────────────┬────────────────────┬────────────────────┤
│   Audio Uplink     │   Audio Downlink   │   MCP / Control    │
│  mic → PCM queue   │  Opus queue → dec  │  tool_executor     │
│  → Opus encoder    │  → speaker_write   │  servo / beep /    │
│  → WS binary       │  → speaker_flush   │  display           │
├────────────────────┴────────────────────┴────────────────────┤
│                    Protocol (WebSocket)                       │
│  TLS/WSS · hello 握手 · 文本 JSON · 二进制 Opus 帧            │
│  自动重连 · 分片消息重组 · 快速路径（binary 不入协议队列）      │
├─────────────────────────────────────────────────────────────┤
│   Wake Service (ESP-SR)   │   Network (Wi-Fi SoftAP)        │
│  MultiNet mn5q8_cn        │   配网 / 多网络 / 自动切换       │
│  唤醒词 + 命令词           │   凭证 NVS 加密存储             │
├───────────────────────────┴─────────────────────────────────┤
│                    Hardware Drivers                           │
│  I2S0 mic · I2S1 speaker · I2C OLED · LEDC servo · GPIO     │
└─────────────────────────────────────────────────────────────┘
```

## FreeRTOS 任务模型

| 任务名 | 优先级 | 栈大小 | 核心职责 |
|--------|--------|--------|----------|
| `audio_output` | IDLE+6 | 4096 | **最高优先级**。唯一的 I2S 写入者，消费下行 PCM cmd_queue 写扬声器 |
| `esp_websocket` | IDLE+5 | 6144 | ESP WebSocket 客户端内部 task（框架默认） |
| `mic_capture` | IDLE+4 | 4096 | 从 I2S0 连续采集 PCM，投递到上行 pcm_queue |
| `control_dispatch` | IDLE+3 | 6144 | 应用事件总入口，状态机推进，低频控制事件串行处理 |
| `protocol_session` | IDLE+3 | 6144 | WebSocket 收发、握手、重连 |
| `audio_encoder` | IDLE+3 | 16384 | 从上行 pcm_queue 出队 → Opus 编码 → Protocol 发送 |
| `wake_service` | IDLE+3 | 12288 | 上行 PCM 喂给 MultiNet，检测唤醒词/命令词 |
| `audio_decoder` | IDLE+2 | 12288 | 下行 opus_queue 出队 → 解码 → WritePcm 推入下行 cmd_queue |
| `tool_executor` | IDLE+2 | 4096 | MCP 工具调用执行（servo / beep / display） |
| `display_output` | IDLE+1 | 4096 | OLED 状态文本刷新 |

### 设计原则

- **音频输出必须最高优先级**：`audio_output`（IDLE+6）必须高于 `esp_websocket`（IDLE+5）。当云端 burst 推送大量 Opus 帧时，WebSocket task 会持续运行；如果 `audio_output` 优先级更低，它会被饿死导致 I2S DMA 缓冲耗尽，产生断续噪音（嘟嘟声）
- **麦克风采集次高**：`mic_capture`（IDLE+4）确保 PCM 采集不因编码或网络 task 而丢样
- **控制面与数据面分离**：低频控制事件走 `control_dispatch`，高频音频帧走专用队列
- **队列通信 + 背压**：模块间通过 FreeRTOS queue 通信。`audio_decoder` → `audio_output` 的 PCM queue 使用阻塞入队（`portMAX_DELAY`），形成自然背压，避免 PCM 丢帧
- **sys_evt 只投递不处理**：Wi-Fi / WebSocket 回调只往应用队列投事件
- **修改优先级前请仔细评估**：尤其不要将 `audio_output` 降到 `esp_websocket` 以下，否则会复现 DMA 断粮问题

## 音频链路

### 上行（设备 → 云端）

```
INMP441 mic ──I2S0──→ mic_capture task
                          │
                    PCM queue (6 slots, 1920B/slot = 60ms)
                          │
                    audio_encoder task
                          │ Opus encode (60ms/frame)
                          │
                    Protocol::SendAudio()
                          │
                    WebSocket binary frame ──→ 云端
                          
同时：PCM 数据通过 wake_feed_callback 喂给 wake_service
```

### 下行（云端 → 设备）

```
云端 ──→ WebSocket binary frame
              │
              │ 快速路径（不经过 protocol 事件队列）
              │
        FeedOpusFrame() → Opus queue (500 slots)
              │
        audio_decoder task (IDLE+2)
              │ Opus decode → PCM (20ms/frame = 640B)
              │
        WritePcm() → cmd queue (64 slots, 阻塞背压)
              │
        audio_output task (IDLE+6, 最高优先级)
              │ speaker_write() ──I2S1──→ MAX98357A
              │
        EOS sentinel → EndStream() → speaker_flush() → StreamFinishedCallback
```

**EOS sentinel 机制**：云端发 `tts stop` 时不直接停止播放，而是往 Opus queue 塞一个哨兵包（`data=nullptr, len=UINT32_MAX`）。decoder task 播完所有正常帧后遇到 sentinel 才执行：
1. `speaker_flush()`（写 100ms 静音 + disable I2S channel）
2. 触发 `PlaybackFinishedCallback` → Application 恢复 listening

## 会话状态机

```
         唤醒词 / BOOT 按键
              │
    ┌─────────▼──────────┐
    │   kIdle / kWifi     │
    │   (等待唤醒)        │◄──────────────────┐
    └─────────┬──────────┘                    │
              │ PostWakeDetected              │ EndSession
              │                               │
    ┌─────────▼──────────┐                    │
    │   kListening        │                   │
    │   (推流中)          │                   │
    └─────┬─────┬────────┘                    │
          │     │                             │
    VAD   │     │ 超时/按键/"停一下"           │
    stop  │     └─────────────────────────────┘
          │
    ┌─────▼──────────────┐
    │   kSpeaking         │
    │   (TTS 播放中)      │
    └─────────┬──────────┘
              │ EOS sentinel consumed
              │ PlaybackFinished
              │
    ┌─────────▼──────────┐
    │   kListening        │  ← 多轮对话
    │   (等待用户继续说)   │
    └─────────┬──────────┘
              │ 60s 超时
              └──────────────────────────────→ kIdle
```

**状态标志**：
- `session_alive_`：整个会话是否活跃（从唤醒到 EndSession）
- `streaming_session_active_`：当前是否在向云端推流

## 云端协议

### WebSocket 消息

| 方向 | 类型 | 说明 |
|------|------|------|
| 设备→云 | `hello` | 握手，携带 device_id / session_id / capabilities |
| 设备→云 | `listen` (state=detect) | 唤醒词检测通知 |
| 设备→云 | `listen` (state=start) | 开始推流，mode=auto（云端 VAD） |
| 设备→云 | `listen` (state=stop) | 停止推流 |
| 设备→云 | `abort` | 中断当前回复 |
| 设备→云 | binary frame | Opus 编码音频帧 |
| 云→设备 | `hello` | 握手确认，含 session_id |
| 云→设备 | `stt` | 语音识别结果 |
| 云→设备 | `tts` (state=start/stop/sentence_start) | TTS 播放控制 |
| 云→设备 | `listen` (state=stop) | 云端 VAD 检测到用户说完 |
| 云→设备 | `mcp` | MCP 工具调用请求 |
| 云→设备 | binary frame | TTS Opus 编码音频帧 |

### MCP 工具

| 工具名 | 参数 | 说明 |
|--------|------|------|
| `servo.set_angle` | servo (1-2), angle (0-180) | 控制单个舵机角度 |
| `servo.register_motion` | name, keyframes[] | 注册命名动作编排（最多20组） |
| `servo.play_motion` | name | 触发播放已注册的命名动作 |
| `speaker.play_beep` | 无 | 播放本地提示音 |
| `speaker.play_wav_asset` | name | 播放内置 WAV 资源 |
| `display.show_status` | text (string) | OLED 显示文字 |
| `voice.wake_start` | text (可选) | 调试用：远程触发唤醒 |
| `voice.stop` | reason (可选) | 结束当前会话（等待 TTS 播完） |

详细协议文档见 `docs/device_protocol.md`。

## 已知问题与技术债务

### ~~P0 — I2S Speaker 多线程写入无互斥~~ ✅ 已修复

**已解决**：引入 `SpeakerOutput` 调度器（`audio/speaker_output.h`），所有音频输出（TTS PCM、beep、WAV）统一投递到单一 `audio_output` task 串行执行，消除了 I2S channel 并发写入竞争。

- TTS 流式播放：decoder task 调用 `WritePcm()` 非阻塞推 PCM chunk
- MCP beep / WAV：`PlayBeep()` / `PlayWav()` 阻塞等待 output task 执行完毕
- 冲突策略：beep/wav 排在 PCM 之后，不会打断 TTS；`AbortStream()` 可清空所有 PCM

### P1 — 云端 Opus 帧突发到达

**问题**：云端倾向于将整段 TTS 的所有 Opus 帧瞬间推下（数百帧/几百毫秒），而 decoder 是实时播放速度（~50帧/秒）。当前 queue 已扩到 500 应对大部分场景，但超长 TTS（>10 秒）仍可能溢出。

**缓解措施**：队列满时 drop-oldest，保证最新帧不丢。

**根本方案**：协调云端实现帧级别流控（pacing），按播放速率推送。

### P2 — OLED 硬件故障降级

**现状**：SSD1306 OLED 硬件损坏，I2C 通信失败。已做降级保护：`draw_bitmap` 失败后自动 disable 显示，后续不再尝试。不影响任何核心功能。

### P2 — MultiNet 识别率

**现状**：使用 mn5q8_cn（INT8 量化）模型，阈值 0.35。识别率偏低，需多次尝试才能命中。更大模型（mn6_cn / mn7_cn）因 PSRAM 不足无法加载。

**可选优化**：
- 定制唤醒词音素选择（避免短词、选区分度高的词）
- 环境噪声预处理
- 升级到 PSRAM 更大的 ESP32-S3 模组

### P3 — 无单元测试

项目当前没有任何测试文件。建议后续为核心模块（协议解析、状态机、音频队列）补充测试。

## Flash 分区表

```
# Name,    Type, SubType,  Offset,   Size
nvs,       data, nvs,      0x9000,   24KB    WiFi 凭证 + 唤醒词配置
phy_init,  data, phy,      0xF000,   4KB     WiFi PHY 数据
factory,   app,  factory,  0x10000,  4MB     主固件
storage,   data, spiffs,   auto,     11MB    srmodels.bin（ESP-SR 模型）
```

## 开发环境

### 前置要求

- ESP-IDF v5.5.x
- macOS / Linux
- ESP32-S3 开发板（16MB Flash + OCT PSRAM）

### 编译

```bash
source /path/to/esp-idf/export.sh
cd /path/to/edge_volly
idf.py build
```

### 烧录 + 监控

```bash
# 查找串口
ls -l /dev/cu.*

# 一条命令完成编译 + 烧录 + 监视
idf.py -p /dev/cu.usbmodemXXXX flash monitor
```

退出监视器：`Ctrl + ]`

### 仅查看日志（不烧录）

```bash
idf.py -p /dev/cu.usbmodemXXXX monitor
```

### menuconfig 配置

```bash
idf.py menuconfig
```

**必须配置**：

| 配置项 | 说明 |
|--------|------|
| `CONFIG_EDGE_VOLLY_WEBSOCKET_URL` | WebSocket 服务地址（wss://...） |
| `CONFIG_EDGE_VOLLY_WEBSOCKET_TOKEN` | 鉴权 Token（自动补 Bearer 前缀） |

**可选配置**：

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| `CONFIG_EDGE_VOLLY_DEVICE_ID` | 自动生成 | 设备标识 |
| `CONFIG_EDGE_VOLLY_WEBSOCKET_PROTOCOL_VERSION` | 1 | 协议版本号 |
| `CONFIG_EDGE_VOLLY_WEBSOCKET_HELLO_TIMEOUT_MS` | 10000 | hello 握手超时 |
| `CONFIG_EDGE_VOLLY_WIFI_AP_SSID_PREFIX` | EdgeVolly | 配网热点名前缀 |
| `CONFIG_EDGE_VOLLY_WIFI_AP_PASSWORD` | — | 配网热点密码 |

## 启动流程

1. `board_system_init()` — NVS、事件循环、网络栈
2. 外设初始化 — display → speaker → mic → servo
3. 舵机归中 + 启动提示音
4. GPIO 0 BOOT 按钮中断注册（ISR + 200ms 消抖）
5. Wi-Fi 连接（已存凭证自动连 / 无凭证开 SoftAP 配网）
6. WebSocket 连接 + hello 握手
7. 唤醒服务初始化（加载 SPIFFS srmodels.bin → MultiNet）
8. 进入 idle 等待唤醒

## TLS 证书

开发环境使用自签 CA 证书。生成脚本：

```bash
bash tools/generate_dev_tls.sh
```

CA 证书嵌入固件：`main/certs/ca.crt`（通过 `EMBED_TXTFILES` 编译时嵌入，符号 `_binary_ca_crt_start`）。

## 相关文档

| 文档 | 内容 |
|------|------|
| `docs/device_protocol.md` | 完整设备协议与 MCP 接口定义 |
| `docs/audio_pipeline.md` | 音频管道、唤醒检测与会话生命周期 |
| `docs/task_scheduling.md` | FreeRTOS 任务调度与队列设计 |
| `docs/servo_motion_integration.md` | 舵机动作编排云端联调指南 |
| `docs/hardware_pinout.md` | 硬件引脚详细文档 |
