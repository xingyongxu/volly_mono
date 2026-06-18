# Edge Volly 设备协议

供设备端与云端联调用。当前实现基于单条 `WebSocket /ws` 长连接，文本消息使用 JSON，音频使用 WebSocket binary frame。

## 连接

```text
wss://your-domain/ws
```

设备身份来源：

- `Device-Id` header
- 或 `device_id` query 参数

可选鉴权：

- `Authorization: Bearer <device_token>`
- 或 `?token=<device_token>`

如果没有 `device_id`，服务端会关闭连接：

- `4400`: missing device id
- `4404`: invalid device
- `4403`: invalid token

## 握手流程

### 1. 设备发 `hello`

```json
{
  "type": "hello",
  "version": 3,
  "transport": "websocket",
  "audio_params": {
    "format": "opus",
    "sample_rate": 16000,
    "channels": 1,
    "frame_duration": 60
  },
  "features": {
    "mcp": true
  }
}
```

字段说明：

| 字段 | 说明 |
|---|---|
| `audio_params.format` | 推荐 `opus`，也可由服务端识别 OGG 容器音频 |
| `audio_params.sample_rate` | 设备上行采样率，常见为 `16000` |
| `audio_params.channels` | 通常为 `1` |
| `audio_params.frame_duration` | 当前设备侧常见为 `60` ms |
| `features.mcp` | 是否支持 MCP 工具发现与调用 |

### 2. 服务端回 `hello`

```json
{
  "type": "hello",
  "transport": "websocket",
  "session_id": "session-05afdfa7d389",
  "audio_params": {
    "sample_rate": 24000,
    "frame_duration": 60
  }
}
```

说明：

- `session_id` 由服务端生成，仅用于本次连接日志和跟踪。
- 这里的 `audio_params` 描述的是服务端下行 TTS 音频参数。

### 3. 如果设备声明 `features.mcp=true`

服务端会立即发起 `tools/list`：

```json
{
  "type": "mcp",
  "payload": {
    "jsonrpc": "2.0",
    "id": "mcp-tools-list-1",
    "method": "tools/list",
    "params": {}
  }
}
```

设备返回可用工具列表后，服务端会缓存工具元数据，用于后续：

- LLM function calling
- `servo.register_motion` 自动同步
- `servo.play_motion` 提示词注入

## 设备 -> 云端

### `listen.start`

```json
{
  "type": "listen",
  "state": "start",
  "mode": "auto"
}
```

`mode` 目前按代码只明确支持：

| mode | 说明 |
|---|---|
| `manual` | 设备自己发送 `listen.stop` |
| `auto` | 服务端尝试启用 VAD，并在检测到端点后主动下发 `listen.stop` |

### `listen.detect`

可选消息，用于携带本地检测出的展示文本：

```json
{
  "type": "listen",
  "state": "detect",
  "text": "你好老登"
}
```

说明：

- 当前云端仍然会接收并记录它。
- 该字段不会替代 ASR，只是附加上下文。

### `listen.stop`

```json
{
  "type": "listen",
  "state": "stop"
}
```

说明：

- 设备主动结束本轮音频上传。
- 如果服务端 VAD 已经先发送过 `listen.stop`，重复 stop 会被忽略。

### `abort`

```json
{
  "type": "abort",
  "reason": "wake_word_detected"
}
```

说明：

- 用于打断当前正在进行的播放或录音状态。
- 当前实现会重置本地会话状态，但不会回溯取消已经发出的上游请求。

### `mcp`

MCP 通过普通文本 JSON 消息承载，当前云端兼容三种包装方式。

方式 1：

```json
{
  "type": "mcp",
  "payload": {
    "jsonrpc": "2.0",
    "id": "x1",
    "result": {
      "tools": []
    }
  }
}
```

方式 2：

```json
{
  "type": "mcp",
  "data": "{\"jsonrpc\":\"2.0\",\"id\":\"x1\",\"result\":{\"tools\":[]}}"
}
```

方式 3：

```json
{
  "type": "mcp",
  "jsonrpc": "2.0",
  "id": "x1",
  "result": {
    "tools": []
  }
}
```

### 二进制音频帧

设备在 `listen.start` 之后发送 binary frame。

推荐格式：

- 裸 `Opus` packet
- `16kHz`
- `mono`
- 每帧一个 binary message

当前云端也会在 ASR 阶段识别：

- 裸 Opus
- OGG 容器

## 云端 -> 设备

### `stt`

ASR 结果：

```json
{
  "type": "stt",
  "text": "再见"
}
```

### `tts.start`

```json
{
  "type": "tts",
  "state": "start"
}
```

### `tts.sentence_start`

服务端准备发送某一句 TTS 音频前，先发送对应文本：

```json
{
  "type": "tts",
  "state": "sentence_start",
  "text": "下次见，有事再叫老登。"
}
```

### TTS 二进制音频

紧跟在 `tts.start` / `tts.sentence_start` 之后的是一串 binary frame：

- 下行格式：裸 `Opus` packets
- 由设备侧直接解码播放

### `tts.stop`

```json
{
  "type": "tts",
  "state": "stop"
}
```

### 服务端主动 `listen.stop`

仅在服务端 VAD 触发时发送：

```json
{
  "type": "listen",
  "state": "stop",
  "source": "server_vad"
}
```

### `mcp`

服务端对设备的工具调用同样通过 `type=mcp` 发送，例如：

```json
{
  "type": "mcp",
  "payload": {
    "jsonrpc": "2.0",
    "id": "mcp-tools-call-3",
    "method": "tools/call",
    "params": {
      "name": "voice.stop",
      "arguments": {}
    }
  }
}
```

## MCP 约定

### `tools/list`

服务端发：

```json
{
  "jsonrpc": "2.0",
  "id": "mcp-tools-list-1",
  "method": "tools/list",
  "params": {}
}
```

设备回：

```json
{
  "jsonrpc": "2.0",
  "id": "mcp-tools-list-1",
  "result": {
    "tools": [
      {
        "name": "voice.stop",
        "description": "结束当前对话",
        "inputSchema": {
          "type": "object",
          "properties": {}
        }
      }
    ]
  }
}
```

### `tools/call`

服务端调用设备工具：

```json
{
  "jsonrpc": "2.0",
  "id": "mcp-tools-call-4",
  "method": "tools/call",
  "params": {
    "name": "servo.play_motion",
    "arguments": {
      "name": "wave"
    }
  }
}
```

设备回执：

```json
{
  "jsonrpc": "2.0",
  "id": "mcp-tools-call-4",
  "result": {
    "ok": true
  }
}
```

错误回执：

```json
{
  "jsonrpc": "2.0",
  "id": "mcp-tools-call-4",
  "error": {
    "code": -32000,
    "message": "tool execution failed"
  }
}
```

## 常见工具名

工具由设备上报，云端不强制固定全集，但当前联调和 Mock 场景中常见的是：

| 工具名 | 作用 |
|---|---|
| `voice.stop` | 结束对话 |
| `speaker.set_volume` | 调整音量 |
| `display.show_status` | 显示状态文本 |
| `servo.register_motion` | 注册动作编排到设备 |
| `servo.play_motion` | 播放已注册动作 |

说明：

- 只有设备在 `tools/list` 中声明过，云端才会把该工具暴露给 LLM。
- `voice.stop` 在云端被视为终止性工具，执行成功后不会再继续追加一轮 LLM 回复。

## 典型时序

### 基础语音对话

```text
设备                               云端
 | ---- hello --------------------> |
 | <--- hello --------------------- |
 | <--- mcp tools/list ------------ |  (若 features.mcp=true)
 | ---- mcp tools/list result ----> |
 | ---- listen.start -------------> |
 | ---- [binary opus] x N --------> |
 | <--- listen.stop --------------- |  (仅 auto + VAD 命中)
 | ---- listen.stop --------------> |  (manual 模式或设备最终确认)
 | <--- stt ----------------------- |
 | <--- tts.start ----------------- |
 | <--- tts.sentence_start -------- |
 | <--- [binary opus] x N --------- |
 | <--- tts.stop ------------------ |
```

### 工具调用链路

```text
设备工具列表 -> 云端缓存 tools -> 云端把 tools 转成 functions 给 LLM
-> LLM 返回 tool_calls -> 云端下发 tools/call
-> 设备回 result/error -> 云端决定是否续接 LLM
```

### Motion 自动同步

当设备声明了 `servo.register_motion` 时，服务端会在拿到 `tools/list` 结果后：

1. 查询该设备已绑定 motions
2. 逐个发送 `servo.register_motion`
3. 等待设备返回执行结果

## 注意事项

1. `/ws` 路径固定，不带额外前缀。
2. 服务端 VAD 仅在 `mode=auto` 且上行格式为 `opus` 时尝试启用。
3. VAD 依赖 `opuslib + libopus + webrtcvad`，缺失时会自动降级，不影响 `manual` 模式。
4. 云端目前没有单独的 `llm` 消息类型，文本回复都通过 `tts.sentence_start` + 音频流体现。
5. 当前尚未定义心跳、断线续传、resources、prompts 等更完整的 MCP / 长连接扩展协议。
