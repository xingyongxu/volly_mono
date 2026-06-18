# Volly Cloud

智能语音硬件的云端中间层，负责把设备侧的音频、文本和 MCP 工具能力接到 ASR、LLM、TTS 与设备管理体系。

当前主链路：

`设备音频 -> /ws -> ASR -> LLM -> TTS -> Opus 音频回放`

当设备声明支持 MCP 时，链路会扩展为：

`设备工具发现 -> LLM function calling -> tools/call -> 设备执行 -> LLM 续接回复`

## 当前架构

```mermaid
flowchart LR
    subgraph Device["IoT Device"]
        MIC[Mic / Opus Upload]
        SPK[Speaker / Opus Playback]
        TOOL[MCP Tools]
    end

    subgraph Cloud["Volly Cloud"]
        OTA["/ota"]
        WS["/ws"]
        VAD[Server VAD]
        ASR[ASR]
        LLM[LLM Router]
        MCP[MCP Bridge]
        TTS[TTS]
        DB[(SQLite)]
    end

    subgraph Data["Tenant-aware Data"]
        TENANTS[tenants]
        DEVICES[devices]
        ROUTES[device_llm_routes]
        MOTIONS[motions]
        CONVS[conversations]
        MSGS[conversation_messages]
        USERS[app_users]
    end

    subgraph Upstream["Providers"]
        VOLC[Volcengine]
        MOCK[Mock]
    end

    Device --> OTA
    Device --> WS
    WS --> VAD --> ASR --> LLM --> TTS --> WS
    LLM --> MCP --> TOOL
    Cloud --> DB
    DB --> TENANTS
    DB --> DEVICES
    DB --> ROUTES
    DB --> MOTIONS
    DB --> CONVS
    DB --> MSGS
    DB --> USERS
    Cloud --> VOLC
    Cloud --> MOCK
```

## 这版和旧文档的差异

- 设备配置、App 用户、动作编排、对话记忆都已经以 SQLite 为主存储，不再以 `devices/*.json` 或旧 `history` 表作为运行时主数据源。
- 启动时会自动执行 `migrations/*.sql`，并在空库场景下从 `devices/*.json`、`config/app_users.json` 做一次性导入。
- 记忆模型已经从单表 `history` 切到 `conversations + conversation_messages`。
- motion 已经是独立资源，支持绑定多个设备，并能通过 MCP 自动同步到在线设备。
- 增加了 `/v1/app/*` API 和 `FORCE_MOCK_LLM` 联调模式。

## 快速开始

### 1. 安装依赖

```bash
cp .env.example .env
pip install -r requirements.txt
```

系统依赖：

- `libopus`
- 建议 Python `3.12+`

macOS:

```bash
brew install opus
```

### 2. 配置环境变量

最常用的变量：

```bash
HOST=0.0.0.0
PORT=8000
DEBUG=true

DB_PATH=data/memory.db
MIGRATIONS_DIR=migrations

LLM_TIMEOUT=8
TTS_TIMEOUT=5
ASR_TIMEOUT=5
FORCE_MOCK_LLM=false

DEFAULT_TENANT_ID=tenant_default
DEFAULT_TENANT_NAME=默认租户
DEFAULT_TENANT_SLUG=default
```

如果要打真实火山服务，还需要补齐：

- `VOLC_LLM_API_KEY`
- `VOLC_LLM_MODEL`
- `VOLC_TTS_APP_ID`
- `VOLC_TTS_ACCESS_TOKEN`
- `VOLC_ASR_APP_ID`
- `VOLC_ASR_ACCESS_TOKEN`

### 3. 启动服务

```bash
python main.py
```

或：

```bash
uvicorn main:app --reload --port 8000
```

启动阶段会自动执行：

1. 创建 `schema_migrations`
2. 顺序执行 `migrations/*.sql`
3. bootstrap 默认租户
4. 空库时导入 `config/app_users.json`
5. 空库时导入 `devices/*.json`
6. 迁移旧 `motions` / `history` 数据

### 4. 纯本地联调

如果外部 LLM 无法访问，先开启：

```bash
FORCE_MOCK_LLM=true
```

这会强制 `LLMRouter` 返回 `mock` provider，便于继续验证：

- `/ws` 会话链路
- MCP tool call
- motion 下发
- TTS / ASR 之外的编排逻辑

## 数据模型

当前核心表如下：

| 表名 | 作用 |
|---|---|
| `tenants` | 租户主表 |
| `app_users` | App / 小程序用户 |
| `devices` | 设备主配置与归属 |
| `device_llm_routes` | 按设备、按意图的 LLM 路由 |
| `motions` | 租户级动作资源 |
| `motion_device_bindings` | 动作与设备的多对多绑定 |
| `conversations` | 会话头信息 |
| `conversation_messages` | 对话消息明细 |
| `schema_migrations` | SQL migration 执行记录 |

补充说明：

- `devices/*.json` 现在是迁移种子，不是运行时主配置源。
- `config/app_users.json` 也是 bootstrap 数据，不是在线鉴权主存储。
- `DeviceStore` 从 `devices + device_llm_routes` 读取设备配置，并组装成 `DeviceConfig`。
- `MemoryManager` 按 `tenant_id + device_id` 维度维护当前活跃会话。

详细说明见 `docs/data_model_and_migrations.md`。

## 核心能力

### 设备接入

- `GET /ota` 和 `POST /ota` 都可用。
- 通过 `Device-Id` header、query 或 body 提交 `device_id`。
- 响应中返回 `/ws` 地址、设备 token、服务器时间和固件信息。

示例响应：

```json
{
  "websocket": {
    "url": "wss://your-domain/ws",
    "token": "device-token",
    "version": 1
  },
  "server_time": {
    "timestamp": 1710000000000,
    "timezone_offset": 480
  },
  "firmware": {
    "version": "1.0.0",
    "url": "",
    "force": 0
  }
}
```

### WebSocket 实时语音

- 路径固定为 `/ws`，没有 `/volly` 或 `/xiaozhi` 前缀。
- 设备建立连接后先发 `hello`。
- 如果 `features.mcp=true`，服务端会立即请求 `tools/list`。
- 设备上行音频支持裸 Opus，也兼容 OGG 容器识别。
- `listen.mode=auto` 时，服务端会尝试开启 VAD 并主动下发 `listen.stop`。

### LLM + MCP 编排

- `LLMRouter` 根据关键词路由到 `default`、`deep_conversation`、`knowledge_qa`。
- `FORCE_MOCK_LLM=true` 时会强制改走 `mock`。
- MCP 工具会被转为 OpenAI function calling 传给 LLM。
- `voice.stop` 被视为终止性工具，执行后不会再继续追加一轮 LLM 续答。
- 如果设备支持 `servo.register_motion`，服务端会在 `tools/list` 返回后自动把已绑定 motions 同步给设备。
- 如果设备支持 `servo.play_motion`，服务端会把可用动作注入 system prompt，供 LLM 选择调用。

### 流式 TTS

- LLM 回复采用“生产者-消费者”方式逐句下发。
- 首句超时策略默认 `1.8s`。
- 用户输入少于 `5` 个字时跳过过渡话术，避免“再见”之类短指令场景显得别扭。
- 下行音频为裸 Opus packets，设备可直接播放。

### 记忆与多租户

- 所有持久化对象都以 `tenant_id` 为隔离边界。
- `MemoryManager.add_turn()` / `get_history()` 已显式带 `tenant_id`。
- App 用户、设备、motions 和 conversation 都共享一套服务与基础设施，但数据在库内按租户隔离。

## API 总览

### 公开接口

| 路径 | 方法 | 说明 |
|---|---|---|
| `/health` | `GET` | 健康检查 |
| `/ota` | `GET` / `POST` | 设备获取接入配置 |
| `/ws` | `WebSocket` | 设备实时会话入口 |

### 设备与语音 API

| 路径 | 方法 | 说明 |
|---|---|---|
| `/v1/chat` | `POST` | 文本对话 |
| `/v1/chat/stream` | `POST` | SSE 流式文本对话 |
| `/v1/asr` | `POST` | 文件识别 |
| `/v1/tts` | `POST` | 文本转音频 |
| `/v1/device` | `GET` | 设备列表 |
| `/v1/device/{device_id}` | `GET` | 设备详情 |
| `/v1/device/{device_id}/rotate_token` | `POST` | 轮转设备 token |
| `/v1/device/{device_id}/history` | `DELETE` | 清空设备历史 |

### Motion 资源 API

保留了一组设备侧可用的 motion 资源接口：

| 路径 | 方法 | 说明 |
|---|---|---|
| `/v1/motions` | `GET` / `POST` | 列表与创建 |
| `/v1/motions/{motion_id}` | `GET` / `PATCH` / `DELETE` | 单资源操作 |
| `/v1/motions/{motion_id}/bindings` | `POST` | 绑定多个设备 |
| `/v1/motions/{motion_id}/bindings/{device_id}` | `DELETE` | 解绑设备 |
| `/v1/motions/{motion_id}/sync` | `POST` | 向在线设备同步动作 |

### App / Mini App API

`/v1/app/*` 面向后台、小程序或 Web App：

| 路径 | 方法 | 说明 |
|---|---|---|
| `/v1/app/auth/login` | `POST` | 登录 |
| `/v1/app/auth/me` | `GET` | 当前用户 |
| `/v1/app/auth/logout` | `POST` | 登出 |
| `/v1/app/dashboard` | `GET` | 看板 |
| `/v1/app/users` | `GET` | 用户列表，仅 admin |
| `/v1/app/devices` | `GET` | 当前用户可见设备 |
| `/v1/app/devices/{device_id}` | `GET` | 设备详情 |
| `/v1/app/devices/{device_id}/owner` | `PATCH` | 变更 owner，仅 admin |
| `/v1/app/devices/{device_id}/rotate_token` | `POST` | 轮转 token，仅 admin |
| `/v1/app/motions` | `GET` / `POST` | 当前用户可见 motions / 创建 |
| `/v1/app/motions/{motion_id}` | `GET` / `PATCH` / `DELETE` | motion 管理 |
| `/v1/app/motions/{motion_id}/bindings` | `POST` | 批量绑定设备 |
| `/v1/app/motions/{motion_id}/bindings/{device_id}` | `DELETE` | 解绑设备 |
| `/v1/app/motions/{motion_id}/sync` | `POST` | 同步到在线设备 |

## 配置与种子数据

### `.env`

- 服务监听、日志、数据库路径、默认租户、超时参数都来自 `.env`。
- `.env.example` 已包含 `FORCE_MOCK_LLM=false` 示例。

### `devices/*.json`

当前用途：

- 空库初始化时的导入源
- 本地开发时快速生成测试设备
- 兼容历史配置文件

不再建议把它当作运行时主配置中心。

### `config/app_users.json`

当前用途：

- 空库初始化时的 app 用户种子
- 迁移早期环境用

运行中的鉴权以 `app_users` 表为准。

### `config/intent_keywords.yaml`

- 仍然是意图分类的外部配置文件。
- 调整关键词后无需改库结构。

## 测试

推荐先跑单元测试，再跑链路联调。

```bash
python -m unittest tests/test_db_migrations.py
python -m unittest tests/test_device_store_and_app_auth.py
python -m unittest tests/test_motion_store.py
python -m unittest tests/test_memory_manager.py
python -m unittest tests/test_mock_llm_mode.py
```

联调脚本：

```bash
python tests/test_ws_mcp_tools_list.py --server wss://your-domain/ws
python tests/test_ws_auto_mode.py --server wss://your-domain/ws
python tests/test_ws_device_flow.py --server wss://your-domain/ws
python tests/test_chat_3rounds.py --server wss://your-domain/ws --insecure
```

其中 `test_chat_3rounds.py` 会模拟设备对话多轮，并把返回音频保存为本地 `wav` 文件。

## 部署要点

### Nginx

线上 WebSocket 路径就是：

```text
wss://your-domain/ws
```

示例反向代理：

```nginx
location /ws {
    proxy_pass http://127.0.0.1:8000/ws;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto https;
    proxy_read_timeout 3600s;
    proxy_send_timeout 3600s;
}

location / {
    proxy_pass http://127.0.0.1:8000;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto https;
}
```

### systemd

```ini
[Service]
ExecStart=/opt/volly_cloud/venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000
WorkingDirectory=/opt/volly_cloud
EnvironmentFile=/opt/volly_cloud/.env
```

## 相关文档

- `docs/edge_volly_device_protocol.md`: 设备侧 WebSocket / MCP 协议
- `docs/data_model_and_migrations.md`: SQLite、多租户、migration 与 bootstrap 说明
- `docs/servo_motion_integration.md`: motion 设计背景与设备侧约束

## 当前限制

- SQLite 适合当前单实例或轻量部署，不适合直接水平扩容。
- WebSocket session 状态仍在内存里，断线不会恢复中间态。
- `/ws` 目前仍保留“无 token 也可连接”的联调宽松策略；如果带了 token，会校验是否匹配设备 token。
- 当前 motion 自动同步与 prompt 注入已经存在，但仍需继续梳理更多租户一致性细节。
