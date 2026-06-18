# 数据模型与迁移说明

本文档描述当前 Volly Cloud 的 SQLite 数据结构、多租户边界，以及启动阶段 migration / bootstrap 的真实行为。

## 背景

项目早期把设备配置保存在 `devices/*.json`，记忆保存在单表 `history`。当前已经重构为：

- SQLite 作为主存储
- `migrations/*.sql` 管理建表与后续 schema 演进
- `tenant_id` 作为共享基础设施下的数据隔离键
- JSON 文件仅保留为 bootstrap / 迁移输入

## 启动流程

应用启动时，`main.py` 会先调用 `run_migrations()`。

执行顺序如下：

1. 确保 `schema_migrations` 表存在
2. 检查旧 `motions` 表结构，必要时先重命名为 legacy 表
3. 顺序执行 `migrations/*.sql`
4. 写入默认租户
5. 空库时从 `config/app_users.json` 导入 `app_users`
6. 空库时从 `devices/*.json` 导入 `devices + device_llm_routes`
7. 迁移 legacy `motions` 与 `motion_device_bindings`
8. 迁移 legacy `history` 到 `conversations + conversation_messages`

设计目标：

- 新环境可以一次性初始化完整库结构
- 老环境可以在不手工倒库的前提下平滑迁移
- 重复启动保持幂等

## Migration 文件

当前已有 migration：

| 文件 | 作用 |
|---|---|
| `0001_create_tenants.sql` | 租户主表 |
| `0002_create_app_users.sql` | App 用户表 |
| `0003_create_devices.sql` | 设备主表 |
| `0004_create_device_llm_routes.sql` | 设备级 LLM 路由 |
| `0005_create_motions.sql` | 动作资源表 |
| `0006_create_motion_device_bindings.sql` | 动作-设备绑定表 |
| `0007_create_conversations.sql` | 会话表 |
| `0008_create_conversation_messages.sql` | 消息表 |
| `0009_add_app_users_wechat_openid.sql` | App 用户补充字段 |

约定：

- 每次 schema 变更新增一个 `.sql` 文件
- 已执行过的文件会记录在 `schema_migrations`
- 不要修改已发布的旧 migration 内容，新增后续 migration 即可

## 核心表关系

### `tenants`

租户主表，所有业务数据的上游归属。

关键字段：

- `tenant_id`
- `tenant_name`
- `tenant_slug`

默认会自动创建一个：

- `tenant_default`

### `app_users`

App / Web / 小程序用户表。

关键字段：

- `user_id`
- `tenant_id`
- `username`
- `password_hash`
- `display_name`
- `role`
- `wechat_openid`
- `is_active`

说明：

- 当前 session 仍保存在 `AppAuthService.sessions` 内存中。
- 鉴权查的是数据库中的用户，不再查 `config/app_users.json`。

### `devices`

设备主配置表，是 `DeviceStore` 的真实数据源。

关键字段：

- `device_id`
- `tenant_id`
- `owner_user_id`
- `device_name`
- `device_token`
- `release_group`
- `system_prompt`
- `llm_provider`
- `llm_model`
- `llm_temperature`
- `llm_max_tokens`
- `tts_provider`
- `tts_voice_id`
- `tts_speed`
- `asr_provider`
- `asr_language`
- `memory_max_turns`
- `memory_persist_interval_sec`
- `content_filter_enabled`
- `content_filter_max_response_length`
- `content_filter_block_keywords_json`
- `is_active`

说明：

- 这里保存设备级默认配置。
- `release_group` 对应原配置里的 `group`，例如 `stable` / `beta` / `canary`。
- `owner_user_id` 为 App 用户维度的设备归属字段。

### `device_llm_routes`

按设备、按意图的 LLM 路由。

关键字段：

- `tenant_id`
- `device_id`
- `intent_name`
- `provider`
- `model`
- `temperature`
- `max_tokens`

说明：

- `DeviceStore` 会把它们组装回 `DeviceConfig.llm_routing`。
- 当前常见意图是 `default`、`deep_conversation`、`knowledge_qa`。

### `motions`

租户级动作资源。

关键字段：

- `tenant_id`
- `motion_id`
- `name`
- `description`
- `keyframes_json`
- `created_by_user_id`

说明：

- motion 已经不再从设备视角建模，而是云端独立资源。
- 一个 motion 可以绑定多个设备。

### `motion_device_bindings`

动作与设备的多对多绑定表。

关键字段：

- `tenant_id`
- `motion_id`
- `device_id`

说明：

- `MotionStore.get_motions_for_device()` 会据此查出某设备可用动作。
- 设备在 `tools/list` 中声明 `servo.register_motion` 后，云端会自动同步这些绑定动作。

### `conversations`

会话头信息。

关键字段：

- `conversation_id`
- `tenant_id`
- `device_id`
- `source`
- `status`
- `started_at`
- `ended_at`

说明：

- 当前 `MemoryManager` 会按 `tenant_id + device_id` 找到最近一个 `status='active'` 的会话。
- 如果不存在，会自动新建会话。

### `conversation_messages`

会话消息明细。

关键字段：

- `message_id`
- `tenant_id`
- `conversation_id`
- `device_id`
- `role`
- `content`
- `turn_index`
- `intent_category`
- `created_at`

说明：

- 一轮对话会写入两条记录：`user` 与 `assistant`。
- `turn_index` 用于按轮聚合，不再依赖旧 `history` 的单表滑窗模型。

## 运行时服务如何使用这些表

### `DeviceStore`

职责：

- 从 `devices` 读取设备主配置
- 从 `device_llm_routes` 读取意图路由
- 组装成上层仍在使用的 `DeviceConfig`

典型查询：

- `get_device(device_id)`
- `get_device_by_token(token)`
- `list_device_configs(tenant_id=..., owner_user_id=...)`
- `set_owner(device_id, owner_user_id)`
- `update_token(device_id, new_token)`

这使上层代码不需要知道底层已经从 JSON 迁到 SQLite。

### `MemoryManager`

职责：

- 以 `tenant_id + device_id` 维度维护当前活跃会话
- 负责写入 `conversations + conversation_messages`
- 对同设备读写加 `asyncio.Lock`

典型接口：

- `add_turn(tenant_id, device_id, user_msg, assistant_msg, ...)`
- `get_history(tenant_id, device_id, max_turns=...)`
- `get_turn_count(tenant_id, device_id)`
- `clear_history(tenant_id, device_id)`

### `MotionStore`

职责：

- CRUD `motions`
- 维护 `motion_device_bindings`
- 查询某设备当前绑定的动作

典型接口：

- `create_motion(...)`
- `update_motion(...)`
- `bind_motion_to_devices(...)`
- `get_motions_for_device(device_id, tenant_id=...)`

### `AppAuthService`

职责：

- 从 `app_users` 做用户名密码认证
- 返回内存 session token
- 提供当前用户解析与 admin 权限校验

## JSON 文件现在还做什么

### `devices/*.json`

保留原因：

- 新环境首启时导入
- 本地开发快速造数据
- 老环境迁移过渡

不再建议：

- 把它当作线上运行时真源
- 修改 JSON 后期待服务自动热加载成正式配置

### `config/app_users.json`

保留原因：

- 新环境首启导入默认用户
- 兼容旧部署方式

运行中仍以数据库为准。

## 多租户边界

当前形态是：

- 一套服务
- 一套基础设施
- 一套 SQLite 文件
- 通过 `tenant_id` 做数据隔离

落地原则：

- 设备、用户、动作、对话都必须带 `tenant_id`
- 查询时优先显式传 `tenant_id`
- 只有默认租户 bootstrap 允许省略租户来源

已落地部分：

- `devices`
- `device_llm_routes`
- `app_users`
- `motions`
- `motion_device_bindings`
- `conversations`
- `conversation_messages`

## 老数据迁移策略

### 旧 `motions`

如果检测到旧表结构不带 `tenant_id`：

1. 先把旧 `motions` / `motion_device_bindings` 重命名为 legacy 表
2. 执行新的 tenant-aware 建表 migration
3. 把旧数据回填到默认租户

### 旧 `history`

迁移到：

- `conversations`
- `conversation_messages`

策略：

- 按 `device_id` 聚合出一个 legacy 会话
- 会话 id 形如 `legacy-<device_id>`
- 旧 `history` 行写入新的 message 明细表

## 运维建议

- 发布新版本前只新增 migration，不改已上线 migration 文件。
- 真机联调前先确认数据库里已有对应 `device_id` 和 `device_token`。
- 如果外部 LLM 不稳定，先设置 `FORCE_MOCK_LLM=true` 验证其他链路。
- 如果需要重新初始化测试环境，优先备份并删除测试库文件，而不是手改 migration 记录。

## 相关测试

建议重点参考：

- `tests/test_db_migrations.py`
- `tests/test_device_store_and_app_auth.py`
- `tests/test_motion_store.py`
- `tests/test_memory_manager.py`
- `tests/test_mock_llm_mode.py`
