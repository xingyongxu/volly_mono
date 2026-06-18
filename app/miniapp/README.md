# 灵动芯界 MiniApp 开发文档

补充阅读：

- 仓库级本地启动清单：`../LOCAL_DEV_CHECKLIST.md`
- 仓库级协作说明：`../agent.md`

## 项目定位

`miniapp` 是面向微信小程序场景的管理端，基于 `Taro + React + TypeScript + Sass` 实现。

当前主要能力：

- 管理员登录与会话恢复
- 设备列表、设备详情、owner 分配
- motions 列表、编辑、删除、同步
- 账号信息展示
- 后端不可用时自动回退到 Mock 数据，便于前端联调

服务端接口统一来自云端项目的 `/v1/app/*` 路由。

## 技术栈

- `Taro 4.1.9`
- `React 18`
- `TypeScript`
- `Zustand`
- `Sass Modules`
- `Webpack 5`，由 Taro 构建链托管

## 目录结构

```text
miniapp/
├── config/                  # Taro 构建配置（dev/prod）
├── src/
│   ├── app.ts               # 应用入口，负责初始化鉴权状态
│   ├── app.config.ts        # 小程序页面与 tabBar 配置
│   ├── app.scss             # 全局样式入口
│   ├── components/          # 通用组件
│   ├── data/mockApp.ts      # Mock 数据与回退逻辑
│   ├── pages/               # 页面目录
│   ├── services/            # API 调用与本地存储封装
│   ├── store/               # Zustand 状态管理
│   ├── styles/              # 全局主题变量与兼容样式
│   ├── types/               # 业务类型定义
│   └── utils/               # 工具函数
├── project.config.json      # 微信开发者工具配置
└── package.json             # 脚本与依赖
```

## 架构说明

### 1. 应用入口

- `src/app.ts`
  - 启动时调用 `useAuthStore().hydrate()`
  - 从本地存储恢复 access token 和用户信息
  - 负责小程序生命周期日志

### 2. 页面层

主要页面在 `src/pages/`：

- `login/`：登录页
- `home/`：概览页
- `devices/`：设备列表
- `device-detail/`：设备详情
- `motions/`：动作列表
- `motion-editor/`：动作编辑
- `profile/`：账号信息

页面层负责：

- 组合 UI 组件
- 调用 `services/*`
- 根据当前用户角色控制可见能力

### 3. 组件层

通用组件位于 `src/components/`：

- `PageHeader`
- `SectionCard`
- `StatusTag`
- `EmptyState`

目标是减少页面重复结构，让视觉和交互保持一致。

### 4. 服务层

`src/services/` 负责所有与外部交互的逻辑：

- `request.ts`
  - 基于 `Taro.request` 封装统一请求
  - 自动附带 `Authorization`
  - 统一处理 `401`
- `auth.ts`
  - 登录、登出、获取当前用户
- `dashboard.ts`
  - 首页概览数据
- `devices.ts`
  - 设备列表、详情、owner 更新等
- `motions.ts`
  - motion 列表、保存、删除、同步
- `storage.ts`
  - token 与 profile 的本地持久化

### 5. 状态层

`src/store/auth.ts` 使用 `Zustand` 管理鉴权状态：

- `accessToken`
- `profile`
- `initialized`
- `hydrate()`
- `setSession()`
- `clearSession()`
- `refreshProfile()`

这里保持“轻状态”，业务页数据仍按页面自行拉取。

### 6. Mock 回退机制

`src/data/mockApp.ts` 提供一套本地假数据。

设计目的：

- 后端接口未启动时，前端仍可开发页面
- 登录、设备、motions 可进行基础联调
- 降低前后端并行开发的耦合

注意：

- Mock 只用于开发与演示
- 真正发布前应以服务端接口行为为准

## 接口配置

当前接口基地址定义在：

- `src/services/request.ts`

默认值是：

```ts
const API_BASE_URL = 'http://127.0.0.1:8000/v1/app';
```

这意味着：

- 本地联调时默认访问本机云端服务
- 真机、预发、正式环境发布前，必须改成实际可访问的 HTTPS 域名

例如：

```ts
const API_BASE_URL = 'https://api.example.com/v1/app';
```

## 开发环境要求

- Node.js `20.x` 推荐
- npm `10.x` 推荐
- 微信开发者工具

## 安装依赖

由于当前 Taro 依赖树对 npm peer dependency 较敏感，建议直接使用：

```bash
npm install --legacy-peer-deps
```

如果只是普通 `npm install`，可能出现依赖冲突。

## 常用脚本

```bash
npm run dev:weapp   # 微信小程序 watch 构建
npm run build:weapp # 微信小程序生产构建
npm run dev:h5      # H5 本地预览
npm run build:h5    # H5 生产构建
```

## 本地开发

### 方式一：微信小程序开发

1. 安装依赖

```bash
cd /Users/bytedance/playground/volly/volly_app/miniapp
npm install --legacy-peer-deps
```

2. 启动微信小程序 watch 构建

```bash
npm run dev:weapp
```

3. 打开微信开发者工具

4. 导入当前目录：

- `miniapp`

5. 在开发者工具中查看编译结果

### 方式二：H5 预览

1. 安装依赖

```bash
npm install --legacy-peer-deps
```

2. 启动 H5 本地服务

```bash
npm run dev:h5
```

3. 打开浏览器访问终端输出地址，通常是：

```text
http://localhost:10086/
```

### macOS 权限问题

某些 macOS 环境下，Taro 可能无法写入 `~/.taro4.0`，可改为使用项目内临时 `HOME`：

```bash
mkdir -p .tmp-home
HOME=$(pwd)/.tmp-home npm run dev:h5
```

## 编译与发布

### 微信小程序发布

1. 生产构建：

```bash
npm run build:weapp
```

2. 在微信开发者工具中打开项目

3. 检查以下内容：

- 登录流程
- 设备列表与详情
- motion 编辑与同步
- 不同角色的权限差异

4. 点击“上传”

5. 在微信公众平台提审并发布

### H5 构建

```bash
npm run build:h5
```

构建产物一般输出到：

- `dist/`

可用于临时网页预览，但它不是正式网页后台部署主方案。正式网页后台请优先使用 `webapp/`。

## 与后端联调

建议同时启动云端后端：

```bash
cd /Users/bytedance/playground/volly/volly_app/cloud
docker-compose up -d --build
```

联调重点检查：

- `/v1/app/auth/login`
- `/v1/app/auth/me`
- `/v1/app/devices`
- `/v1/app/devices/{id}`
- `/v1/app/motions`

## 部署建议

### 小程序正式环境

- 使用 HTTPS 域名
- 在微信公众平台配置合法 request 域名
- 避免继续使用 `127.0.0.1`

### H5 预览环境

- 仅用于辅助开发和验收
- 不建议替代正式网页端

## 常见问题

### 1. `npm install` 失败

优先尝试：

```bash
npm install --legacy-peer-deps
```

### 2. `taro: command not found`

通常是依赖未安装完整，重新执行：

```bash
rm -rf node_modules package-lock.json
npm install --legacy-peer-deps
```

### 3. H5 启动时报 `~/.taro4.0` 权限问题

使用项目内临时 HOME：

```bash
mkdir -p .tmp-home
HOME=$(pwd)/.tmp-home npm run dev:h5
```

### 4. 页面显示的是 Mock 数据

说明前端未成功请求后端，优先检查：

- `cloud` 服务是否已启动
- `src/services/request.ts` 的接口地址是否正确
- 本机网络或域名是否可访问
