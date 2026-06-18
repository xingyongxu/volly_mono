# 超级管理员与租户管理 TODO

本文档不是当前实现说明，而是面向未来的规划文档，用于描述 Volly Cloud 后续如何补齐“平台级超级管理员管理租户”的能力。

当前状态：

- 项目已经有 `tenants` 表，也已经有 `tenant_id` 维度的数据隔离。
- 当前用户角色只有租户内的 `admin` 和 `user`。
- 目前还没有平台级 `super_admin` 角色，也没有跨租户管理接口。

本文档目标：

- 统一未来的角色模型
- 明确超级管理员与租户管理员的职责边界
- 给出建议的数据结构和 API 草案
- 列出一个可拆解的后续实现 TODO 清单

## 1. 目标

未来希望支持一套共享服务、多租户隔离的 SaaS 管理模式：

- 超级管理员管理“租户本身”
- 租户管理员管理“租户内资源”
- 普通用户只管理自己被授权的资源

这里的核心原则是：

- 超级管理员不直接替代租户管理员的日常操作
- 超级管理员负责平台治理、租户生命周期和跨租户排障
- 租户管理员负责本租户内设备、用户、motions 和配置

## 2. 角色模型

建议把当前角色体系扩展为三层：

### `super_admin`

平台级角色，拥有跨租户权限。

主要职责：

- 创建租户
- 查看全部租户
- 修改租户状态
- 为租户指定管理员
- 跨租户只读排障
- 查看平台级统计与审计

### `admin`

租户级管理员。

主要职责：

- 管理本租户的设备
- 管理本租户的用户
- 管理本租户的 motions
- 管理本租户内的配置与资源分配

### `user`

租户内普通用户。

主要职责：

- 查看自己被授权的设备
- 进行受限操作
- 不拥有租户级配置管理权限

## 3. 职责边界

### 超级管理员负责

- 租户创建、冻结、恢复、归档
- 租户管理员指派
- 平台级配额策略
- 平台级 provider 可用性控制
- 跨租户审计、告警、排障入口
- 平台级账单或资源统计

### 租户管理员负责

- 设备接入与配置
- 用户与权限分配
- 动作编排管理
- 本租户内的设备 owner 分配
- 本租户的模型、提示词、内容过滤配置

### 普通用户负责

- 使用自己被授权的设备
- 查看与自己相关的数据
- 不直接修改租户级配置

## 4. 建议数据模型

当前已经存在：

- `tenants`
- `app_users`
- `devices`
- `motions`
- `conversations`

未来建议补充以下能力。

### 4.1 扩展 `app_users.role`

把角色从当前的：

- `admin`
- `user`

扩展为：

- `super_admin`
- `admin`
- `user`

注意：

- `super_admin` 是平台级角色
- `admin` 仍然是租户级角色

### 4.2 扩展 `tenants` 表

建议在 `tenants` 表中增加以下字段：

- `status`
- `is_active`
- `owner_user_id`
- `device_quota`
- `monthly_request_quota`
- `created_at`
- `updated_at`
- `suspended_at`
- `deleted_at`

建议状态枚举：

- `active`
- `suspended`
- `archived`

### 4.3 新增租户审计表

建议新增：

- `tenant_audit_logs`

建议字段：

- `audit_id`
- `tenant_id`
- `operator_user_id`
- `operator_role`
- `action`
- `target_type`
- `target_id`
- `before_json`
- `after_json`
- `created_at`

用途：

- 记录超级管理员和租户管理员的关键变更
- 支持以后排查“谁改了设备配置、谁冻结了租户”

### 4.4 新增平台级会话或权限扩展表

如果以后权限更复杂，可以考虑新增：

- `user_roles`
- `tenant_admin_bindings`
- `platform_permissions`

当前阶段不一定必须，先用 `app_users.role` 足够。

## 5. API 草案

建议把平台级接口独立成一个前缀，例如：

```text
/v1/platform/*
```

与租户内接口分开，避免混淆。

### 5.1 租户管理

建议接口：

- `GET /v1/platform/tenants`
- `POST /v1/platform/tenants`
- `GET /v1/platform/tenants/{tenant_id}`
- `PATCH /v1/platform/tenants/{tenant_id}`
- `POST /v1/platform/tenants/{tenant_id}/suspend`
- `POST /v1/platform/tenants/{tenant_id}/activate`
- `POST /v1/platform/tenants/{tenant_id}/archive`

建议功能：

- 列出租户
- 创建租户
- 查看租户详情
- 修改租户名称、slug、配额、状态
- 冻结 / 恢复 / 归档租户

### 5.2 租户管理员管理

建议接口：

- `GET /v1/platform/tenants/{tenant_id}/admins`
- `POST /v1/platform/tenants/{tenant_id}/admins`
- `DELETE /v1/platform/tenants/{tenant_id}/admins/{user_id}`

建议功能：

- 查看某租户管理员列表
- 指定租户管理员
- 解除管理员身份

### 5.3 跨租户只读排障

建议接口：

- `GET /v1/platform/tenants/{tenant_id}/devices`
- `GET /v1/platform/tenants/{tenant_id}/users`
- `GET /v1/platform/tenants/{tenant_id}/motions`
- `GET /v1/platform/tenants/{tenant_id}/conversations`

建议原则：

- 默认只读
- 写操作必须单独设计，并且留下审计记录

### 5.4 平台统计

建议接口：

- `GET /v1/platform/dashboard`
- `GET /v1/platform/stats/tenants`
- `GET /v1/platform/stats/devices`
- `GET /v1/platform/stats/requests`

建议指标：

- 租户总数
- 活跃租户数
- 设备总数
- 活跃设备数
- 最近 24h 请求量
- 按租户分布的资源占用

## 6. 权限规则建议

### `super_admin`

允许：

- 跨租户读
- 跨租户写租户元数据
- 为任意租户分配管理员
- 查看平台统计和审计

不建议默认允许：

- 无痕修改租户内业务数据
- 无审计地直接代替租户管理员操作设备配置

### `admin`

允许：

- 仅在本租户内读写
- 管理本租户设备与 motions
- 管理本租户普通用户

不允许：

- 创建或删除租户
- 查看其他租户数据
- 修改平台级策略

### `user`

允许：

- 查看自己有权限的设备
- 做有限的业务操作

不允许：

- 修改租户级配置
- 管理其他用户

## 7. 租户生命周期建议

### 创建租户

流程建议：

1. 超级管理员创建租户
2. 系统初始化租户元数据
3. 创建或指定一个租户管理员
4. 初始化租户默认配置
5. 开始允许该租户接入设备

### 冻结租户

冻结后建议行为：

- 禁止新增登录
- 禁止新设备接入
- 禁止写接口
- 保留只读查看与导出能力

### 归档租户

归档后建议行为：

- 默认不出现在活跃列表
- 不能继续写入
- 支持后续恢复

## 8. 与当前代码的衔接建议

当前系统已经按 `tenant_id` 做了大部分数据隔离，所以未来实现超级管理员时，可以沿着现有结构演进。

建议改造顺序：

1. 先扩展角色模型
2. 再补平台级租户管理 API
3. 再补租户状态控制
4. 最后补平台级审计和统计

### 当前需要特别注意的点

- 现在很多接口默认按照 `user.tenant_id` 过滤，这很好，但未来要区分“租户内 admin”与“平台 super_admin”。
- 超级管理员不应直接绕过所有鉴权逻辑，最好走单独的 platform 路由和显式权限判断。
- 关键写操作要保留审计能力，避免后续排障困难。

## 9. 实现 TODO 清单

### Phase 1: 角色与模型

- [ ] 在 `app_users.role` 中加入 `super_admin`
- [ ] 更新认证与权限判断逻辑
- [ ] 明确平台级用户和租户级用户的职责边界

### Phase 2: 租户元数据

- [ ] 为 `tenants` 增加 `status` / `is_active` / 配额字段
- [ ] 增加租户状态迁移 migration
- [ ] 设计租户冻结 / 恢复语义

### Phase 3: 平台级 API

- [ ] 新增 `/v1/platform/tenants`
- [ ] 新增租户管理员管理接口
- [ ] 新增平台统计接口
- [ ] 新增平台级只读排障接口

### Phase 4: 审计与治理

- [ ] 新增 `tenant_audit_logs`
- [ ] 关键操作写审计
- [ ] 增加平台级操作日志查询能力

### Phase 5: 前端与运营

- [ ] 增加平台管理台页面
- [ ] 增加租户列表与详情页
- [ ] 增加冻结/恢复/配额管理页面

## 10. 非目标

这份规划目前不打算立即覆盖：

- 复杂 RBAC 权限引擎
- 细粒度字段级权限系统
- 多层代理商/渠道商体系
- 跨地域多活租户调度

这些内容以后如果真的需要，再基于平台级租户管理继续扩展。

## 11. 一句话结论

未来建议采用：

- `super_admin` 管平台和租户
- `admin` 管租户内资源
- `user` 管自己被授权的资源

并通过单独的 `/v1/platform/*` 管理面，把“平台级超级管理员”与“租户内管理员”明确区分开。
