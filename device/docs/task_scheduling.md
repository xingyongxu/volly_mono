# edge_volly FreeRTOS 任务模型

## 任务总览

| 任务名 | 优先级 | 栈大小 | 创建位置 | 核心职责 |
|--------|--------|--------|----------|----------|
| `audio_output` | IDLE+6 | 4096 | `speaker_output.cc` | **最高优先级**。唯一的 I2S 写入者，从 cmd_queue 消费 PCM/Beep/Wav 命令写扬声器 |
| `mic_capture` | IDLE+2 | 12288 | `audio_uplink_pipeline.cc` | 从 I2S 麦克风连续采集 PCM，分发给唤醒检测(wake_queue)和编码(pcm_queue) |
| `audio_encoder` | IDLE+2 | 24576 | `audio_uplink_pipeline.cc` | 从 pcm_queue 出队 PCM 帧 → Opus 编码 → 通过 Protocol 发送到云端 |
| `audio_decoder` | IDLE+2 | 12288 | `audio_downlink_pipeline.cc` | 从 opus_queue 出队 → Opus 解码 → WritePcm 推入 cmd_queue |
| `wake_service` | IDLE+2 | 12288 | `wake_service.cc` | 从 wake_queue 接收 PCM，喂给 MultiNet 模型进行唤醒词/命令词检测 |
| `control_dispatch` | IDLE+2 | 6144 | `application.cc` | 应用事件总入口，状态机推进，会话生命周期管理 |
| `protocol_session` | IDLE+2 | 6144 | `websocket_protocol.cc` | WebSocket 事件处理、握手、心跳、重连、JSON/音频收发 |
| `tool_executor` | IDLE+1 | 6144 | `application.cc` | MCP 工具调用执行（servo / servo motion / beep / wav / display / voice） |
| `display_output` | IDLE+1 | 4096 | `application.cc` | OLED 状态文本刷新 |

## 队列连接关系

| 队列 | 深度 | 元素 | 生产者 | 消费者 |
|------|------|------|--------|--------|
| `opus_queue_` | 500 | OpusPacket | 协议层 OnIncomingAudio 回调 | `audio_decoder` |
| `cmd_queue_` | 64 | Command | `audio_decoder`(WritePcm)、PlayBeep、PlayWav | `audio_output` |
| `pcm_queue_` | 6 | PcmFrame | `mic_capture` | `audio_encoder` |
| `wake_queue_` | 12 | WakeChunk | `mic_capture`(via wake_feed_callback) | `wake_service` |
| `app_event_queue_` | 8 | AppEvent | 各回调线程(网络/协议/唤醒/按钮/播放完成) | `control_dispatch` |
| `protocol_queue_` | 32 | ProtocolEvent | WebSocket 事件回调 | `protocol_session` |
| `status_queue_` | 4 | StatusMessage | 任意任务(via UpdateState) | `display_output` |
| `tool_request_queue_` | 4 | ToolExecutionRequest | MCP 处理线程 | `tool_executor` |
| `tool_response_queue_` | 4 | ToolExecutionRequest | `tool_executor` | MCP 处理线程 |

## 数据流图

```mermaid
graph LR
    subgraph 上行管道
        MIC[mic_capture] -->|pcm_queue| ENC[audio_encoder]
        MIC -->|wake_queue| WAKE[wake_service]
        ENC -->|SendAudio| PROTO[protocol_session]
    end

    subgraph 下行管道
        PROTO -->|opus_queue| DEC[audio_decoder]
        DEC -->|cmd_queue| OUT[audio_output]
    end

    subgraph 控制面
        WAKE -->|app_event_queue| CTRL[control_dispatch]
        PROTO -->|app_event_queue| CTRL
        CTRL -->|tool_request_queue| TOOL[tool_executor]
        TOOL -->|tool_response_queue| CTRL
        CTRL -->|status_queue| DISP[display_output]
    end
```

## 设计原则

1. **音频输出最高优先级**：`audio_output`(IDLE+6) 必须高于所有其他任务。WebSocket 收到大量 Opus 帧时 decoder 会持续运行，如果 `audio_output` 优先级不够高会导致 I2S DMA 缓冲耗尽产生断续噪音。

2. **系统回调只投递不处理**：Wi-Fi、WebSocket 等系统回调线程不执行复杂业务，只将事件转为 AppEvent 投递到 `control_dispatch`。

3. **控制面单线程串行**：设备状态机、协议状态、会话生命周期统一在 `control_dispatch` 中处理，避免多线程竞争共享状态。

4. **数据面独立流水线**：上行(mic→encoder→protocol)和下行(protocol→decoder→speaker)各自独立，不经过控制线程。

5. **输出异步化**：屏幕和扬声器都通过队列消费，不在控制线程中直接执行 I/O。

## 背压策略

| 场景 | 策略 |
|------|------|
| pcm_queue 满（编码跟不上采集） | 丢弃最旧 PCM 帧，不阻塞 mic_capture |
| opus_queue 满（下行帧堆积） | 丢弃最旧 Opus 帧，保持实时性 |
| wake_queue 满（检测推理慢） | 丢弃最旧 chunk，不影响上行推流 |
| cmd_queue 满（扬声器写入阻塞） | WritePcm 阻塞 decoder 任务（反压到 opus_queue 自然丢帧） |
