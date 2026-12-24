# agent.md

## 目标

这份文档面向接手本仓库的开发人员和自动化 agent，用于快速理解当前 monorepo 的真实结构、入口位置、修改边界和协作约定。

## 当前真实结构

仓库当前实际包含三大部分：

- `app/`：前端管理端与前端侧文档
- `server/`：云端服务、设备接入与 AI 编排
- `device/`：ESP32-S3 设备固件

不要把历史文档里的 `cloud/` 直接当成当前事实。当前根目录真实存在的是 `server/`；写根级文档或执行全仓扫描时，应以磁盘上的真实结构为准。

```text
volly_mono/
├── app/
│   ├── miniapp/
│   ├── webapp/
│   ├── .gitignore
│   ├── LOCAL_DEV_CHECKLIST.md
│   └── agent.md
├── server/
│   ├── config/
│   ├── docs/
│   ├── migrations/
│   ├── routes/
│   ├── services/
│   └── README.md
├── device/
│   ├── docs/
│   ├── main/
│   ├── .gitignore
│   └── README.md
├── .gitignore
├── LICENSE
├── README.md
└── agent.md
```

## 各目录职责

### `app/`

适合处理：

- 桌面后台页面
- 小程序页面
- 前端请求封装
- 前端类型定义
- 本地联调文档

关键位置：

- `app/webapp/src/App.tsx`：桌面后台主界面
- `app/webapp/src/services/`：桌面后台请求层
- `app/webapp/src/types/app.ts`：桌面后台业务类型
- `app/miniapp/src/app.ts`：小程序入口
- `app/miniapp/src/services/`：小程序请求层
- `app/miniapp/src/types/app.ts`：小程序业务类型
- `app/LOCAL_DEV_CHECKLIST.md`：前端启动与联调清单

### `device/`

适合处理：

- 设备状态机
- 音频上下行
- WebSocket 协议交互
- MCP 工具调用
- 舵机、显示、配网等硬件能力

关键位置：

- `device/main/app/application.cc`：核心状态机
- `device/main/app/device_services.cc`：设备服务装配
- `device/docs/device_protocol.md`：协议说明
- `device/docs/audio_pipeline.md`：音频链路设计
- `device/README.md`：设备总体架构与构建说明

### `server/`

适合处理：

- 设备接入与 `/ota`
- WebSocket 会话与实时语音链路
- `/v1/app/*` 应用侧接口
- ASR / LLM / TTS provider 编排
- SQLite、多租户、motions 与会话记忆

关键位置：

- `server/main.py`：服务入口
- `server/routes/`：HTTP 与 WebSocket 路由
- `server/services/`：鉴权、存储、记忆、provider 编排
- `server/router/`：意图分类与 LLM 路由
- `server/migrations/`：数据库迁移
- `server/README.md`：服务架构与启动说明

## 修改前的判断方式

### 1. 先判断改动属于哪一层

- 改桌面端体验、管理后台页面、浏览器请求：优先看 `app/webapp/`
- 改微信小程序页面、移动端流程：优先看 `app/miniapp/`
- 改接口、鉴权、设备接入、会话编排、数据模型：优先看 `server/`
- 改设备状态、音频、协议、硬件控制：优先看 `device/`

### 2. 前端联动时优先检查数据契约

如果修改了前端使用的数据结构，至少同步检查：

- `app/webapp/src/types/app.ts`
- `app/miniapp/src/types/app.ts`
- 对应 `services/`
- 对应 Mock 数据

否则两个端很容易出现字段不一致、页面白屏或静默异常。

### 3. 服务端改动先确认接口与数据层

不要只改路由文件就结束，至少同步检查：

- `server/routes/`
- `server/services/`
- `server/models/`
- `server/migrations/`
- `server/tests/`

涉及 `/v1/app/*` 返回结构变更时，还要同步检查：

- `app/webapp/src/types/app.ts`
- `app/miniapp/src/types/app.ts`

### 4. 设备改动优先看设计文档

不要直接从零推断设备架构，先看：

- `device/README.md`
- `device/docs/device_protocol.md`
- `device/docs/task_scheduling.md`
- `device/docs/audio_pipeline.md`

涉及任务优先级、音频队列、播放时序时，避免凭感觉调整。

## 推荐工作流

### 新增一个前端功能

1. 明确落在 `webapp` 还是 `miniapp`
2. 补充或调整 `types`
3. 补充 `services`
4. 接入页面
5. 检查 Mock 数据是否需要同步
6. 运行对应构建或 lint
7. 更新相关 README

### 修改设备协议或行为

1. 阅读相关 `device/docs/*`
2. 明确影响的是协议、状态机还是驱动层
3. 小范围修改，避免同时重构多个链路
4. 检查日志与状态切换是否仍可追踪
5. 如影响接入方式，更新 `device/README.md` 或根文档

### 修改服务端接口或编排

1. 先确认改动落在 `routes`、`services`、`router` 还是 `providers`
2. 检查是否影响 SQLite 表结构或 bootstrap 数据
3. 如修改 `/v1/app/*` 返回结构，同步更新前端 `types` 和页面读取逻辑
4. 优先运行相关测试或最小链路验证
5. 如影响启动方式、环境变量或部署路径，更新 `server/README.md`

## 命令速查

### `webapp`

```bash
cd /Users/leo/workspace/volly_mono/app/webapp
npm install
npm run dev
npm run build
npm run lint
```

### `miniapp`

```bash
cd /Users/leo/workspace/volly_mono/app/miniapp
npm install --legacy-peer-deps
npm run dev:weapp
npm run build:weapp
npm run dev:h5
```

### `server`

```bash
cd /Users/leo/workspace/volly_mono/server
cp .env.example .env
pip install -r requirements.txt
python main.py
```

### `device`

```bash
cd /Users/leo/workspace/volly_mono/device
source /path/to/esp-idf/export.sh
idf.py build
idf.py -p /dev/cu.usbmodemXXXX flash monitor
```

## 文档维护约定

- 根目录文档只描述真实存在的仓库结构，不复制历史目录假设
- 子项目的命令、部署和架构细节优先写在各自目录的 README
- 当目录结构、启动方式或关键入口发生变化时，至少同步更新：
  - `README.md`
  - `agent.md`
  - 对应子项目 `README.md`

## 给后续 agent 的建议

- 先读根目录 `README.md`，再进入对应子项目
- 不要把历史文档里的 `cloud/` 直接当成当前事实，当前服务端目录是 `server/`
- 做跨端修改时，先对齐类型和接口契约，再处理页面表现
- 做服务端修改时，同时关注路由、服务层、迁移和测试，不要只改单点
- 做设备侧修改时，优先保守，避免无依据地调整任务优先级和音频队列参数
