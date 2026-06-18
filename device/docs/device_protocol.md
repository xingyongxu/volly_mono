# 协议与 MCP 接口文档

> 目前所有通信基于 WSS WebSocket 连接，未来追加 HTTP 协议主要用于设备的鉴权与配置。

---

## 一、WebSocket 消息协议

### 1.1 设备 → 云端

#### `listen detect` — 唤醒词检测通知

设备本地检测到唤醒词后发送。

```json
{
  "session_id": "<uuid>",
  "type": "listen",
  "state": "detect",
  "text": "你好老登"
}
```

| 字段 | 说明 |
|------|------|
| `text` | 唤醒词的中文展示文本（如 `你好老登`、`你好小爱`） |

---

#### `listen start` — 开始上传音频

唤醒后设备开始推流前发送。

```json
{
  "session_id": "<uuid>",
  "type": "listen",
  "state": "start",
  "mode": "auto"
}
```

| mode 值 | 说明 |
|---------|------|
| `auto` | 设备自动停止（当前固定 10 秒超时） |
| `manual` | 需要服务端或用户手动停止 |
| `realtime` | 实时流模式 |

---

#### `listen stop` — 停止上传音频

设备停止推流时发送。

```json
{
  "session_id": "<uuid>",
  "type": "listen",
  "state": "stop"
}
```

---

#### `abort` — 中止当前语音播放

用户重新唤醒时打断正在播放的 TTS。

```json
{
  "session_id": "<uuid>",
  "type": "abort",
  "reason": "wake_word_detected"
}
```

---

#### 二进制帧 — Opus 音频数据

- **格式**：裸 Opus 帧（**不是** OGG 容器）
- **编码参数**：
  - 采样率：16000 Hz
  - 声道：mono
  - 帧时长：60ms
  - 比特率：AUTO（VBR，由编码器自适应）
  - 应用模式：AUDIO
- **传输方式**：WebSocket binary frame，每帧一个 binary message

> **重要**：云端 ASR 配置应使用 `format=opus`（裸 Opus），不是 `format=ogg`。

---

### 1.2 云端 → 设备

#### `stt` — 语音识别结果

```json
{
  "type": "stt",
  "text": "用户说的话"
}
```

#### `llm` — LLM 回复

```json
{
  "type": "llm",
  "text": "AI 回复内容"
}
```

#### `tts` — TTS 播放指令

```json
{
  "type": "tts",
  "state": "sentence_start",
  "text": "即将播放的句子"
}
```

#### `listen stop` — 服务端要求停止监听

```json
{
  "type": "listen",
  "state": "stop"
}
```

#### `system reboot` — 重启设备

```json
{
  "type": "system",
  "command": "reboot"
}
```

#### `alert` — 错误提示

```json
{
  "type": "alert",
  "message": "错误描述"
}
```

---

## 二、MCP 工具接口（JSON-RPC 2.0）

MCP 消息通过 WebSocket text frame 传输，包裹在以下格式中：

```json
{
  "session_id": "<session_id>",
  "type": "mcp",
  "payload": { <JSON-RPC 2.0 object> }
}
```

### 2.1 初始化

**请求：**
```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "initialize",
  "params": {}
}
```

**响应：**
```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "result": {
    "protocolVersion": "2024-11-05",
    "capabilities": { "tools": {} },
    "serverInfo": { "name": "edge_volly", "version": "0.1.0" }
  }
}
```

### 2.2 列出所有工具

**请求：**
```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "method": "tools/list",
  "params": {}
}
```

### 2.3 调用工具

**通用格式：**
```json
{
  "jsonrpc": "2.0",
  "id": <request_id>,
  "method": "tools/call",
  "params": {
    "name": "<tool_name>",
    "arguments": { ... }
  }
}
```

---

### 工具列表

#### `servo.set_angle` — 控制舵机角度

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "servo.set_angle",
    "arguments": { "servo": 1, "angle": 90 }
  }
}
```

| 参数 | 类型 | 必填 | 范围 | 说明 |
|------|------|------|------|------|
| `servo` | integer | 是 | 1-2 | 舵机编号 |
| `angle` | integer | 是 | 0-180 | 目标角度 |

---

#### `servo.register_motion` — 注册命名动作编排

注册一组关键帧序列到设备本地（最多 20 组，每组最多 50 帧）。同名覆盖。

```json
{
  "jsonrpc": "2.0",
  "id": 20,
  "method": "tools/call",
  "params": {
    "name": "servo.register_motion",
    "arguments": {
      "name": "nod",
      "keyframes": [
        { "delay_ms": 0,   "targets": [{"servo": 1, "angle": 60}] },
        { "delay_ms": 300, "targets": [{"servo": 1, "angle": 120}] },
        { "delay_ms": 300, "targets": [{"servo": 1, "angle": 60}] },
        { "delay_ms": 300, "targets": [{"servo": 1, "angle": 90}] }
      ]
    }
  }
}
```

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `name` | string | 是 | 动作名称（唯一标识，同名覆盖） |
| `keyframes` | array | 是 | 关键帧数组 |
| `keyframes[].delay_ms` | integer | 否 | 距上一帧的延迟（ms），默认 0 |
| `keyframes[].targets` | array | 是 | 本帧需要移动的舵机列表 |
| `keyframes[].targets[].servo` | integer | 是 | 舵机编号 (1-2) |
| `keyframes[].targets[].angle` | integer | 是 | 目标角度 (0-180) |

**限制**：设备最多存储 20 个命名动作，每个动作最多 50 个关键帧。

---

#### `servo.play_motion` — 触发执行已注册动作

按名称触发一个之前注册的动作编排。设备本地按时间轴异步执行，不阻塞云端。

```json
{
  "jsonrpc": "2.0",
  "id": 21,
  "method": "tools/call",
  "params": {
    "name": "servo.play_motion",
    "arguments": { "name": "nod" }
  }
}
```

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `name` | string | 是 | 要执行的动作名称（须已注册） |

**行为**：
- 如果当前正在执行另一个动作，会先停止再执行新动作
- 动作未注册时返回 error，并附带当前已注册动作列表

---

#### `speaker.play_beep` — 播放提示音

```json
{
  "jsonrpc": "2.0",
  "id": 11,
  "method": "tools/call",
  "params": {
    "name": "speaker.play_beep",
    "arguments": {}
  }
}
```

无参数。

---

#### `speaker.play_wav_asset` — 播放内置 WAV 音频

```json
{
  "jsonrpc": "2.0",
  "id": 12,
  "method": "tools/call",
  "params": {
    "name": "speaker.play_wav_asset",
    "arguments": { "name": "wake_reply" }
  }
}
```

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `name` | string | 是 | 资源名称。当前可用：`wake_reply` |

---

#### `display.show_status` — 显示状态文本

```json
{
  "jsonrpc": "2.0",
  "id": 13,
  "method": "tools/call",
  "params": {
    "name": "display.show_status",
    "arguments": { "text": "Hello World" }
  }
}
```

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `text` | string | 是 | 要显示的文本（短文本） |

> 注：当前 OLED 硬件故障，display 已降级为空操作，但接口正常。

---

#### `voice.wake_start` — 触发唤醒（调试用）

模拟本地唤醒事件，跳过唤醒词检测直接进入 listening 状态。

```json
{
  "jsonrpc": "2.0",
  "id": 14,
  "method": "tools/call",
  "params": {
    "name": "voice.wake_start",
    "arguments": { "text": "你好老登" }
  }
}
```

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `text` | string | 否 | 唤醒词文本，默认为空 |

---

#### `voice.stop` — 停止会话

结束当前语音会话。如果 TTS 正在播放，会等待当前音频播放完毕后再结束会话（确保用户听到完整回复）。

```json
{
  "jsonrpc": "2.0",
  "id": 15,
  "method": "tools/call",
  "params": {
    "name": "voice.stop",
    "arguments": { "reason": "conversation ended" }
  }
}
```

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `reason` | string | 否 | 停止原因，默认 `tool stop` |

> **行为说明**：若 TTS 正在播放（`IsPlaybackEnabled()=true`），设备会先等待已排队的音频帧全部播完，再执行 session 结束。若当前无音频播放，则立即结束。

---

## 三、典型交互时序

```mermaid
sequenceDiagram
    participant D as 设备
    participant S as 云端

    D->>S: listen detect (唤醒词检测)
    D->>S: listen start (mode=auto)
    D->>S: [binary opus frames] (持续推送音频)

    S-->>D: stt (识别结果)
    S-->>D: listen stop (VAD 端点检测)

    D->>S: listen stop (确认停止上行)

    S-->>D: llm (AI 回复文本)
    S-->>D: tts sentence_start
    S-->>D: [binary opus frames] (TTS 音频下行)
    S-->>D: tts stop

    Note over D: 播完后 ResumeListening (多轮)
    D->>S: listen start (继续监听)
```

---

## 四、注意事项

1. **音频格式**：设备发送的是**裸 Opus 帧**，云端 ASR 应配置 `format=opus`，不是 `format=ogg`
2. **session_id**：每次 WebSocket 连接建立时由服务端在 hello 响应中下发，后续所有消息共享
3. **MCP 调用**：必须包裹在 `{"type":"mcp","payload":{...}}` 中通过 WebSocket text frame 发送
4. **多轮对话**：TTS 播放结束后设备会自动 `ResumeListening`，重新发送 `listen start`
5. **voice.stop 优雅停止**：TTS 播放中收到 `voice.stop` 时，设备会等当前音频播完再结束会话
