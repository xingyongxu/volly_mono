# 舵机动作编排 — 云端联调指南

## 概述

设备端新增了舵机动作编排功能，支持**两阶段**协议：

1. **注册阶段**：云端下发关键帧序列并命名，设备本地存储
2. **触发阶段**：云端只需给出动作名称，设备本地按时间轴执行

这样做的好处是：动作执行不依赖网络延迟，一次注册可多次触发。

---

## 协议格式

所有调用走 MCP（Model Context Protocol）JSON-RPC 2.0 over WebSocket text frame。

### 1. `servo.register_motion` — 注册动作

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

#### 参数说明

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `name` | string | 是 | 动作唯一名称，同名覆盖 |
| `keyframes` | array | 是 | 关键帧数组 |
| `keyframes[].delay_ms` | integer | 否 | 距上一帧的等待时间（ms），默认 0 |
| `keyframes[].targets` | array | 是 | 本帧需要移动的舵机列表 |
| `keyframes[].targets[].servo` | integer | 是 | 舵机编号，**1** 或 **2** |
| `keyframes[].targets[].angle` | integer | 是 | 目标角度，0~180 |

#### 限制

- 最多存储 **20 个**命名动作
- 每个动作最多 **50 个**关键帧
- 超出限制返回错误

#### 成功响应

```json
{
  "jsonrpc": "2.0",
  "id": 20,
  "result": {
    "content": [{"type": "text", "text": "motion 'nod' registered with 4 keyframes"}],
    "isError": false
  }
}
```

---

### 2. `servo.play_motion` — 触发执行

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

#### 参数说明

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `name` | string | 是 | 要执行的动作名称（须已注册） |

#### 行为

- **非阻塞**：设备收到后立即返回成功，动作在后台异步执行
- 如果当前正在执行另一个动作，会先**停止旧动作**再执行新的
- 动作未注册时返回 error，并附带已注册的动作列表

#### 成功响应

```json
{
  "jsonrpc": "2.0",
  "id": 21,
  "result": {
    "content": [{"type": "text", "text": "playing motion 'nod'"}],
    "isError": false
  }
}
```

#### 未注册时的错误响应

```json
{
  "jsonrpc": "2.0",
  "id": 21,
  "error": {
    "message": "motion 'unknown' not found. available: [nod, wave, shake]"
  }
}
```

---

### 3. `servo.set_angle` — 单次控制（保持兼容）

原有接口不变：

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

---

## 推荐用法

### 初始化时注册常用动作

建议在 WebSocket 连接成功（收到 hello 响应）后，一次性下发所有需要的动作编排：

```python
# 伪代码示例
motions = [
    {
        "name": "nod",  # 点头
        "keyframes": [
            {"delay_ms": 0,   "targets": [{"servo": 1, "angle": 60}]},
            {"delay_ms": 250, "targets": [{"servo": 1, "angle": 120}]},
            {"delay_ms": 250, "targets": [{"servo": 1, "angle": 60}]},
            {"delay_ms": 250, "targets": [{"servo": 1, "angle": 90}]},
        ]
    },
    {
        "name": "shake",  # 摇头
        "keyframes": [
            {"delay_ms": 0,   "targets": [{"servo": 2, "angle": 45}]},
            {"delay_ms": 300, "targets": [{"servo": 2, "angle": 135}]},
            {"delay_ms": 300, "targets": [{"servo": 2, "angle": 45}]},
            {"delay_ms": 300, "targets": [{"servo": 2, "angle": 90}]},
        ]
    },
    {
        "name": "wave",  # 挥手（双舵机联动）
        "keyframes": [
            {"delay_ms": 0,   "targets": [{"servo": 1, "angle": 45}, {"servo": 2, "angle": 45}]},
            {"delay_ms": 400, "targets": [{"servo": 1, "angle": 135}, {"servo": 2, "angle": 135}]},
            {"delay_ms": 400, "targets": [{"servo": 1, "angle": 45}, {"servo": 2, "angle": 45}]},
            {"delay_ms": 400, "targets": [{"servo": 1, "angle": 90}, {"servo": 2, "angle": 90}]},
        ]
    },
]

for m in motions:
    send_tool_call("servo.register_motion", m)
```

### LLM 对话中触发

在 LLM system prompt 中声明可用动作，LLM 根据对话语义触发：

```
你控制着一个有表情动作的机器人。可用动作：
- nod: 点头（表示同意、理解）
- shake: 摇头（表示否定、不知道）
- wave: 挥手（打招呼、再见）

在合适的时机调用 servo.play_motion 来配合语音回复。
```

### 随时覆盖更新

同名 register 会覆盖旧定义，可以随时更新动作参数：

```json
{
  "name": "servo.register_motion",
  "arguments": {
    "name": "nod",
    "keyframes": [...]
  }
}
```

---

## 硬件说明

| 舵机编号 | GPIO | 物理位置（参考） |
|----------|------|-----------------|
| 1 | GPIO 17 | 垂直轴（点头/抬头） |
| 2 | GPIO 18 | 水平轴（左右摇头） |

- 角度范围：0° ~ 180°，90° 为中位
- PWM：50Hz，标准舵机脉宽 0.5ms~2.5ms
- 设备启动时两个舵机自动归中到 90°

---

## 注意事项

1. **动作注册是内存存储**，设备重启后需要重新注册
2. **不要在 TTS 播放的同时下发大量 register**，建议在连接初始化阶段完成注册
3. **delay_ms 精度**约 10ms（FreeRTOS tick 精度），极短延迟（<10ms）可能合并
4. **并发执行**：同一时刻只能执行一个动作，新触发会停止旧的
5. **servo.set_angle 和 servo.play_motion 可能冲突**：动作执行期间如果调用 set_angle，两者会同时写舵机。建议在动作播放时避免单独调用 set_angle
