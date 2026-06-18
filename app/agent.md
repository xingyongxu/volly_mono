# agent.md

## 目标

这份文档面向接手本仓库的开发人员和自动化 agent，帮助快速理解项目结构、入口位置、开发顺序和修改约定。

仓库当前主要包含三类应用：

- `cloud/`：云端 API、WebSocket、OTA、设备/动作管理
- `webapp/`：桌面网页后台
- `miniapp/`：微信小程序管理端

## 仓库结构

```text
volly_app/
├── cloud/                   # FastAPI 云端服务
├── webapp/                  # Vite + React 网页后台
├── miniapp/                 # Taro + React 小程序
└── agent.md                 # 本文档
```

## 各子项目职责

### `cloud/`

作用：

- 提供 `/v1/app/*` 应用侧接口
- 提供 `/ws` 设备 WebSocket 通道
- 提供 `/ota` 设备接入与升级入口
- 管理设备、motions、用户、对话和租户数据

关键文件：

- `cloud/main.py`：服务入口
- `cloud/routes/app_api.py`：应用侧 API
- `cloud/services/device_store.py`：设备数据访问
- `cloud/services/motion_store.py`：动作数据访问
- `cloud/services/app_auth.py`：应用侧鉴权
- `cloud/migrations/`：数据库迁移

### `webapp/`

作用：

- 面向桌面浏览器的配置后台
- 适合更细粒度的设备配置和动作管理
- 默认部署到同域名 `/web/` 子路径

关键文件：

- `webapp/src/App.tsx`：主界面与核心交互
- `webapp/src/services/request.ts`：请求封装
- `webapp/src/services/appApi.ts`：业务 API
- `webapp/src/data/mockApp.ts`：Mock 数据
- `webapp/vite.config.ts`：Vite 配置，当前 `base` 为 `/web/`

### `miniapp/`

作用：

- 面向微信小程序的移动端管理入口
- 功能与 `webapp` 对齐，但更适合移动端操作

关键文件：

- `miniapp/src/app.ts`：应用入口
- `miniapp/src/app.config.ts`：页面与 tabBar 配置
- `miniapp/src/services/request.ts`：请求封装
- `miniapp/src/store/auth.ts`：鉴权状态
- `miniapp/src/data/mockApp.ts`：Mock 数据

## 默认联调关系

### 后端接口

`webapp` 和 `miniapp` 都默认联调 `cloud` 暴露的 `/v1/app/*`。

其中：

- `webapp` 默认基于同域名相对路径 `/v1/app`
- `miniapp` 当前默认写死为 `http://127.0.0.1:8000/v1/app`

### 设备链路

设备侧主要走：

- `/ws`
- `/ota`

这部分由 `cloud` 提供，不经过 `webapp` 或 `miniapp`。

## 推荐启动顺序

本地联调建议按这个顺序：

1. 启动 `cloud`
2. 启动 `webapp`
3. 启动 `miniapp`

详细命令见：

- `LOCAL_DEV_CHECKLIST.md`

## 修改代码时的约定

### 1. 先确认改动落在哪一层

常见判断方式：

- 改接口、权限、数据结构：优先看 `cloud/`
- 改桌面端展示和配置体验：优先看 `webapp/`
- 改小程序交互和移动端流程：优先看 `miniapp/`

### 2. 前后端联动时优先保持契约稳定

如果修改 `cloud` 返回结构，记得同步检查：

- `webapp/src/types/app.ts`
- `miniapp/src/types/app.ts`
- 对应的 Mock 数据

否则前端很容易因为字段缺失出现白屏或行为异常。

### 3. 设备详情类接口要注意兼容旧数据

设备相关返回里常见嵌套字段：

- `llm_config`
- `tts_config`
- `asr_config`
- `memory_config`
- `content_filter`

后端若返回不完整，前端要么兜底，要么同步修正数据契约。

### 4. 文档应随架构变化一起更新

改动影响开发流程或部署方式时，至少同步检查：

- `cloud/README.md`
- `webapp/README.md`
- `miniapp/README.md`
- `LOCAL_DEV_CHECKLIST.md`

## 部署约定

### `webapp`

当前设计为部署到：

- `https://your-domain/web/`

并与后端共享同一域名：

- `https://your-domain/v1/app/...`
- `wss://your-domain/ws`

### `miniapp`

正式发布时需：

- 构建 `weapp`
- 在微信开发者工具中上传
- 配置合法 HTTPS request 域名

### `cloud`

推荐通过：

- `docker-compose up -d --build`

对外暴露：

- `/health`
- `/v1/app/*`
- `/ws`
- `/ota`

## 常见工作流

### 新增一个前端页面

1. 明确属于 `webapp` 还是 `miniapp`
2. 补充 `types`
3. 补充 `services`
4. 接入真实接口或 Mock
5. 自测编译
6. 更新 README 或清单文档

### 调整一个后端接口

1. 修改 `cloud/routes/*` 或 `services/*`
2. 检查 `migrations` 和数据模型是否受影响
3. 更新前端 `types`
4. 更新前端请求与 Mock 数据
5. 至少验证 `webapp` 和 `miniapp` 中对应页面

### 处理“前端白屏”

优先排查：

1. 后端返回结构是否符合预期
2. 前端是否直接读取了可选嵌套字段
3. Mock 数据与真实数据是否已偏离

## 给后续 agent 的建议

- 在修改前先看对应子项目 `README.md`
- 涉及命令执行时优先参考 `LOCAL_DEV_CHECKLIST.md`
- 遇到前后端联动问题时，先对齐数据契约，再决定修前端还是修后端
- 生成新页面或新接口后，尽量把入口、命令和部署影响记录到文档里
