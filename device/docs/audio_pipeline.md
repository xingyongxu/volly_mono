# edge_volly 音频管道与会话生命周期

## 一、系统架构概览

系统包含两条独立的音频管道（上行与下行），由中央 `control_dispatch` 任务统一协调。唤醒服务持续运行，始终从 `mic_capture` 获取音频数据进行唤醒词检测。

```mermaid
graph TB
    subgraph 硬件层
        I2S_IN[I2S0 麦克风 INMP441]
        I2S_OUT[I2S1 扬声器 MAX98357A]
    end

    subgraph 上行管道
        MIC[mic_capture] -->|pcm_queue<br/>6帧| ENC[audio_encoder]
        MIC -->|wake_queue<br/>12 chunks| WAKE[wake_service]
        ENC -->|WebSocket binary| CLOUD[云端]
    end

    subgraph 下行管道
        CLOUD -->|WebSocket binary| FEED[FeedOpusFrame]
        FEED -->|opus_queue<br/>500帧| DEC[audio_decoder]
        DEC -->|cmd_queue<br/>64 cmds| SPK[audio_output]
    end

    I2S_IN --> MIC
    SPK --> I2S_OUT
```

## 二、模块职责

| 模块 | 职责 | 不负责 |
|------|------|--------|
| `mic_capture` | I2S 采集、分发给 wake_service 和 pcm_queue | 不决定会话生命周期 |
| `wake_service` | MultiNet 唤醒词检测，命中后通知 control_dispatch | 不做网络发送、不切状态 |
| `audio_encoder` | PCM → Opus 编码 → Protocol 发送 | 不决定何时 start/stop |
| `audio_decoder` | Opus → PCM 解码 → WritePcm 推入 cmd_queue | 不参与控制逻辑 |
| `audio_output` | 唯一 I2S 写入者，消费 cmd_queue | 不做业务决策 |
| `control_dispatch` | 接收 wake 事件，管理 start/stop/会话状态 | 不处理高频音频数据 |

## 三、上行管道

### 3.1 采集阶段 (mic_capture)

- 从 I2S0 连续读取 PCM 小块
- **始终**将采样喂入 wake_service（通过 wake_feed_callback → wake_queue），不受推流开关影响
- 仅当 `streaming_enabled_ && IsAudioChannelOpened()` 同时为 true 时，才将 PCM 帧累积并推入 pcm_queue
- 队列满时丢弃最旧帧，不阻塞采集

### 3.2 编码阶段 (audio_encoder)

- 从 pcm_queue 接收完整 PCM 帧
- Opus 编码后构建 AudioStreamPacket，通过 Protocol::SendAudio() 发送
- 推流未启用时静默丢弃

### 3.3 推流启停控制

推流由 `streaming_enabled_` 原子标志控制：

- **开启**：`control_dispatch` 调用 `SetStreamingEnabled(true)`，仅在进入 kListening 后
- **关闭**：收到服务端 VAD stop、超时、或会话结束时调用 `SetStreamingEnabled(false)`

```mermaid
graph LR
    I2S[I2S0 麦克风] -->|连续采集| MIC[mic_capture]
    MIC -->|始终| WQ[wake_queue → wake_service]
    MIC -->|仅推流时| PQ[pcm_queue]
    PQ --> ENC[audio_encoder]
    ENC -->|Opus 帧| WS[WebSocket binary → 云端]
```

### 3.4 音频参数

| 参数 | 值 |
|------|-----|
| 采样率 | 16000 Hz |
| 声道 | mono |
| 帧时长 | 60ms |
| 比特率 | AUTO（VBR，编码器自适应） |
| 应用模式 | AUDIO |

## 四、下行管道

### 4.1 数据接收 (协议回调)

- WebSocket binary frame 到达时触发 OnIncomingAudio 回调
- 将 opus 数据 malloc 复制后封装为 OpusPacket 入队 opus_queue
- 队列满时丢弃最旧帧

### 4.2 解码阶段 (audio_decoder)

- 从 opus_queue 接收 OpusPacket（portMAX_DELAY 永久等待）
- Opus 解码为 PCM，调用 speaker_output.WritePcm() 推入 cmd_queue
- 处理两种 sentinel：
  - **EOS sentinel** (kEosSentinel): 播完所有帧 → EndStream → 触发 PlaybackFinishedCallback
  - **Flush sentinel** (kFlushSentinel): 立即 AbortStream → 不触发回调

### 4.3 输出阶段 (audio_output)

- 系统最高优先级任务 (IDLE+6)
- 从 cmd_queue 接收 Command，统一调度所有音频输出：
  - `kPcmChunk`: 写入 I2S DMA 缓冲
  - `kEndStream`: flush 扬声器 → 触发 stream_finished 回调
  - `kAbortStream`: flush 扬声器 → 不触发回调
  - `kPlayBeep`: 生成 880Hz 正弦波 200ms
  - `kPlayWav`: 播放嵌入式 WAV 资源

## 五、唤醒检测 (wake_service)

### 5.1 工作机制

- mic_capture 始终将 PCM 采样喂入 wake_queue
- wake_service 从 wake_queue 接收 WakeChunk（160 samples）
- 累积到 MultiNet 所需的 chunk size 后调用 detect() 推理
- 检测到唤醒词后设 enabled=false（停止检测），通过回调通知 control_dispatch

### 5.2 唤醒流程

```mermaid
sequenceDiagram
    participant MIC as mic_capture
    participant WS as wake_service
    participant CD as control_dispatch
    participant P as protocol_session

    Note over MIC,WS: 常驻运行（Idle 状态）

    MIC->>WS: FeedPcm (每次 160 samples)
    WS->>WS: 累积 → detect() 推理
    WS->>CD: callback → PostWakeDetected("唤醒词")
    WS->>WS: enabled = false（停止检测避免重复触发）

    alt 音频通道已打开
        CD->>CD: StartListeningSession()
    else 音频通道未打开
        CD->>P: OpenAudioChannel()
        P-->>CD: HandleProtocolConnected()
        CD->>CD: StartListeningSession()
    end

    CD->>P: SendStartListening(auto)
    CD->>MIC: SetStreamingEnabled(true)
    Note over CD: 状态 → kListening
```

### 5.3 支持的命令

| 命令 ID | 类型 | 短语 | 动作 |
|---------|------|------|------|
| 1 | 唤醒词 | 可配置 | 触发 PostWakeDetected → 进入会话 |
| 2 | 本地停止 | "停一下" | 触发 local_command_callback → EndSession |

### 5.4 模型

- 使用 ESP-SR MultiNet 框架
- 模型文件从 SPIFFS `/storage/srmodels.bin` 加载
- 检测阈值 0.35

## 六、会话生命周期

### 6.1 DeviceState 状态机

```mermaid
stateDiagram-v2
    direction TB

    state 启动阶段 {
        direction LR
        [*] --> kBooting
        kBooting --> kProvisioning : SoftAP 配网
        kBooting --> kConnectingWifi : 已有配置
        kProvisioning --> kConnectingWifi : 收到凭据
        kConnectingWifi --> kWifiConnected : 成功
        kConnectingWifi --> kError : 失败
    }

    state 连接阶段 {
        direction LR
        kWifiConnected --> kConnectingServer : 唤醒触发
        kConnectingServer --> kIdle : 通道就绪
        kConnectingServer --> kError2 : 打开失败
        kIdle --> kConnectingServer : 唤醒(通道未开)
    }

    state 会话阶段 {
        direction LR
        kIdle2 --> kListening : 唤醒(通道就绪)
        kListening --> kSpeaking : tts.start
        kSpeaking --> kListening : PlaybackFinished(多轮)
        kSpeaking --> kIdle2 : EndSession
        kListening --> kIdle2 : EndSession
    }

    启动阶段 --> 连接阶段
    连接阶段 --> 会话阶段
    会话阶段 --> kWifiConnected : 服务端断连
```

### 6.2 NetworkState 状态机

```mermaid
stateDiagram-v2
    direction LR
    [*] --> kIdle
    kIdle --> kProvisioning : SoftAP 配网
    kIdle --> kConnecting : 连接已保存 AP
    kProvisioning --> kConnecting : 收到凭据
    kConnecting --> kConnected : 成功
    kConnecting --> kFailed : 失败
    kFailed --> kConnecting : 重试
```

### 6.3 状态说明

| DeviceState | 说明 |
|-------------|------|
| kBooting | 系统初始化，加载配置和硬件 |
| kProvisioning | SoftAP 配网中，等待用户配置 WiFi |
| kConnectingWifi | 正在连接 WiFi AP |
| kWifiConnected | WiFi 已连接，等待唤醒触发服务器连接 |
| kConnectingServer | 唤醒已触发，正在打开 WebSocket 音频通道 |
| kIdle | 音频通道就绪，待机等待唤醒 |
| kListening | 上行推流中，等待用户说话 |
| kSpeaking | 服务端 TTS 下行播放中 |
| kError | 异常状态（WiFi 失败/通道失败/需重启） |

### 6.4 正常多轮会话时序

```mermaid
sequenceDiagram
    participant WS as wake_service
    participant CD as control_dispatch
    participant UL as 上行管道
    participant P as protocol_session
    participant DL as 下行管道
    participant SPK as audio_output

    WS->>CD: PostWakeDetected("唤醒词")
    CD->>CD: 禁用 wake_service
    CD->>SPK: PlayWav(唤醒回复音)
    CD->>P: SendStartListening(auto)
    CD->>UL: SetStreamingEnabled(true)
    Note over CD: 状态 → kListening

    UL->>P: SendAudio(opus frames)
    P-->>CD: 收到 listen.stop (服务端 VAD)
    CD->>UL: SetStreamingEnabled(false)
    CD->>P: SendStopListening()
    Note over CD: session_alive 保持 true

    P-->>CD: 收到 tts.start
    CD->>DL: SetPlaybackEnabled(true)
    Note over CD: 状态 → kSpeaking

    P-->>DL: binary opus frames → opus_queue
    DL->>SPK: WritePcm (解码后 PCM)

    P-->>CD: 收到 tts.stop
    CD->>DL: EnqueueEndOfStream()
    DL->>SPK: EndStream (播完所有帧)
    SPK-->>CD: PlaybackFinished 回调

    CD->>P: SendStartListening(auto)
    CD->>UL: SetStreamingEnabled(true)
    Note over CD: 状态 → kListening (多轮继续)
```

### 6.5 voice.stop 结束会话时序

```mermaid
sequenceDiagram
    participant LLM as 云端 LLM
    participant P as protocol_session
    participant DL as 下行管道
    participant SPK as audio_output
    participant MCP as MCP voice.stop
    participant CD as control_dispatch

    LLM->>P: TTS 音频 (告别语 "拜拜")
    P->>DL: FeedOpusFrame
    DL->>SPK: WritePcm

    LLM->>P: MCP voice.stop tool_call
    P->>MCP: HandleMessage
    MCP->>CD: PostStopListening("tool stop")

    Note over CD: 检测到 IsPlaybackEnabled()=true
    CD->>CD: pending_stop_after_playback_ = true
    CD->>DL: EnqueueEndOfStream()
    Note over CD: 等待告别语播完

    DL->>SPK: 播完所有已排队帧
    SPK-->>CD: PlaybackFinished 回调
    CD->>CD: EndSession("tool stop")
    Note over CD: 状态 → kIdle, 重新启用唤醒
```

### 6.6 用户打断时序（播放中重新唤醒）

```mermaid
sequenceDiagram
    participant WS as wake_service
    participant CD as control_dispatch
    participant DL as 下行管道
    participant P as protocol_session
    participant UL as 上行管道

    Note over DL: 正在播放 TTS

    WS->>CD: PostWakeDetected("唤醒词")
    CD->>P: SendAbortSpeaking(wake_word_detected)
    CD->>DL: StopAndDrain() (立即清空)
    CD->>CD: EndSession → 状态 kIdle

    CD->>CD: StartListeningSession
    CD->>P: SendStartListening(auto)
    CD->>UL: SetStreamingEnabled(true)
    Note over CD: 状态 → kListening (新会话)
```

## 七、停止监听

### 7.1 触发源

| 触发源 | 调用路径 |
|--------|----------|
| 服务端 VAD 端点检测 | 收到 `listen.state=="stop"` → `PauseStreaming()` |
| 本地推流超时 (30s) | `ProcessSessionTimers()` → `PauseStreaming()` |
| voice.stop MCP 调用 | `PostStopListening()` → `HandleStopListening()` |
| 用户唤醒打断 | `HandleWakeDetected()` → `EndSession()` |
| 本地 "停一下" 命令 | `local_command_callback` → `EndSession()` |
| 按钮按下 | `HandleButtonToggle()` → `EndSession()` |

### 7.2 PauseStreaming vs EndSession

| | PauseStreaming | EndSession |
|---|---|---|
| 停上行 | ✓ | ✓ |
| 清空下行 | ✗ | ✓ (StopAndDrain) |
| session_alive | 保持 true | 置 false |
| 重启唤醒 | ✗ | ✓ |
| 用途 | 单轮结束，等 TTS 回复 | 彻底结束会话 |

### 7.3 超时机制

| 超时 | 时长 | 触发动作 |
|------|------|----------|
| 单轮推流超时 | 30秒 (kListeningAutoStopMs) | PauseStreaming → 停止上行，等待服务端响应 |
| 整会话超时 | 600秒 (kContinueListenTimeoutMs) | EndSession → 彻底结束会话回到 Idle |

## 八、异常场景

| 场景 | 处理 |
|------|------|
| 唤醒后通道打开失败 | `wake_pending` 清除，回到 Idle，重新启用唤醒 |
| 推流中 WebSocket 断连 | `HandleProtocolDisconnected()` → EndSession，重连后等待新唤醒 |
| 多次快速唤醒 | 如果已在 Listening 且 streaming_active，忽略重复唤醒 |
| 播放中唤醒 | 先 EndSession(abort) 中断旧会话，再开启新会话 |

## 九、背压策略

| 场景 | 策略 |
|------|------|
| pcm_queue 满（编码慢于采集） | 丢弃最旧 PCM 帧，不阻塞 mic_capture |
| wake_queue 满（推理慢） | 丢弃最旧 chunk，唤醒检测精度略降但不影响上行 |
| opus_queue 满（下行帧堆积） | 丢弃最旧 Opus 帧，保持实时性 |
| cmd_queue 满（扬声器写入阻塞） | WritePcm 阻塞 decoder 任务（反压到 opus_queue 自然丢帧） |
| WebSocket 发送失败 | encoder 静默丢弃，不回压到采集 |

## 十、关键设计决策

1. **mic_capture 始终采集**：即使不在推流，麦克风也持续运行以保证唤醒检测不中断。

2. **多轮对话复用会话**：TTS 播完后不结束会话，而是调用 ResumeListening 重新开始监听，session_alive 在整个多轮对话期间保持 true。

3. **voice.stop 优雅停止**：当 TTS 正在播放时，voice.stop 不会立即切断音频，而是等待当前已排队的音频播放完毕后再结束会话。

4. **用户打断即时响应**：用户重新唤醒时使用 StopAndDrain 立即清空音频队列，确保打断的即时性。

5. **单 cmd_queue 统一输出**：所有音频输出（TTS PCM、提示音、WAV）都通过同一个 cmd_queue 串行执行，audio_output 是唯一的 I2S 写入者，避免竞争。
