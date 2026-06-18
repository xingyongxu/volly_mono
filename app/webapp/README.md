# 灵动芯界 WebApp 开发文档

补充阅读：

- 仓库级本地启动清单：`../LOCAL_DEV_CHECKLIST.md`
- 仓库级协作说明：`../agent.md`

## 项目定位

`webapp` 是面向桌面浏览器的管理后台，主要服务开发、测试和运营人员。

当前主要能力：

- 管理员/普通用户登录
- 设备列表与详情查看
- 管理员编辑设备配置、分配 owner、重置 token
- motions 列表、编辑、删除、同步
- 账号信息查看
- 后端不可用时自动回退到 Mock 数据

相比 `miniapp`，`webapp` 更适合在电脑上做细粒度配置和批量操作。

## 技术栈

- `Vite 5`
- `React 18`
- `TypeScript`
- 原生 `fetch`
- 纯 CSS

## 目录结构

```text
webapp/
├── public/
│   └── brand-mark.svg       # 浏览器标题 icon
├── src/
│   ├── data/                # Mock 数据
│   ├── services/            # API / request / storage
│   ├── types/               # 类型定义
│   ├── App.tsx              # 主页面与核心交互
│   ├── App.css              # 页面样式
│   ├── index.css            # 全局基础样式
│   └── main.tsx             # React 挂载入口
├── index.html               # HTML 模板
├── vite.config.ts           # Vite 配置
└── package.json             # 脚本与依赖
```

## 架构说明

### 1. 入口层

- `src/main.tsx`
  - 挂载 React 根组件
- `src/App.tsx`
  - 管理整个后台页面
  - 当前采用单页多 Tab 切换方式
  - 统一处理登录、设备、motions、账号页

### 2. 服务层

`src/services/` 负责与后端通信和本地会话管理：

- `request.ts`
  - 统一封装 `fetch`
  - 自动拼接接口前缀
  - 自动带上 `Authorization`
  - 统一处理 `401`
- `appApi.ts`
  - 面向页面层暴露业务 API
  - 同时封装 Mock 回退逻辑
- `storage.ts`
  - 管理 access token 和 profile 的浏览器存储

### 3. 类型层

`src/types/app.ts` 定义设备、动作、账号等业务模型。

这里是页面层和服务层共享的数据契约。

### 4. Mock 回退机制

`src/data/mockApp.ts` 提供：

- 演示账号
- 设备列表与设备详情
- motion 列表
- owner 更新和配置更新的本地模拟

作用：

- 后端未启动时，页面仍可开发和演示
- 保证前后端可并行推进

### 5. 页面组织方式

当前没有引入额外路由，页面统一由 `App.tsx` 管理：

- `overview`
- `devices`
- `motions`
- `account`

这种设计适合当前体量，后续如继续扩展，可考虑引入 `react-router` 拆分页面。

## 接口配置

接口基地址位于：

- `src/services/request.ts`

默认逻辑：

```ts
const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL as string | undefined) || '/v1/app';
```

说明：

- 本地开发默认走同域名 `/v1/app`
- 若要指定远程环境，可通过环境变量覆盖

例如：

```bash
VITE_API_BASE_URL=https://api.example.com/v1/app npm run dev
```

## 子路径部署

`webapp` 当前按 `/web/` 子路径部署，见：

- `vite.config.ts`

配置如下：

```ts
base: '/web/'
```

这意味着生产构建出的资源路径会自动带上：

- `/web/assets/...`

适合在同一台 ECS 上与后端共用一个域名，并通过 Nginx 挂到：

- `https://your-domain/web/`

## 开发环境要求

- Node.js `20.x` 推荐
- npm `10.x` 推荐

## 安装依赖

```bash
cd /Users/bytedance/playground/volly/volly_app/webapp
npm install
```

## 常用脚本

```bash
npm run dev
npm run build
npm run preview
npm run lint
```

说明：

- `dev`：启动本地开发服务
- `build`：生成生产构建结果
- `preview`：预览生产构建结果
- `lint`：执行 ESLint

## 本地开发

### 启动开发服务

```bash
npm run dev
```

通常会启动在：

```text
http://localhost:5173/
```

### 与后端联调

建议同时启动云端服务：

```bash
cd /Users/bytedance/playground/volly/volly_app/cloud
docker-compose up -d --build
```

然后确认这些接口可访问：

- `/v1/app/auth/login`
- `/v1/app/auth/me`
- `/v1/app/devices`
- `/v1/app/devices/{id}`
- `/v1/app/motions`

## 编译

### 生产构建

```bash
npm run build
```

构建产物输出到：

- `dist/`

典型产物包含：

- `dist/index.html`
- `dist/assets/*.js`
- `dist/assets/*.css`

### 本地预览生产包

```bash
npm run preview
```

## 部署

### 推荐部署方式

当前推荐把 `webapp` 构建产物部署到同域名的 `/web/` 子路径。

例如：

- 页面入口：`https://api.example.com/web/`
- 后端接口：`https://api.example.com/v1/app/...`
- WebSocket：`wss://api.example.com/ws`

### 部署步骤

1. 构建生产包

```bash
npm run build
```

2. 上传 `dist` 目录内容到服务器

例如：

- `/var/www/volly/webapp/`

3. Nginx 配置 `/web/` 静态资源

典型配置：

```nginx
location = /web {
    return 301 /web/;
}

location /web/ {
    alias /var/www/volly/webapp/;
    index index.html;
    try_files $uri $uri/ /web/index.html;
}
```

4. 保留后端接口代理

例如：

- `/v1/`
- `/ws`
- `/ota`
- `/health`

### 构建后检查点

- 页面可打开 `https://your-domain/web/`
- 刷新子页面不返回 `404`
- 静态资源路径以 `/web/assets/` 开头
- 登录后接口请求走 `/v1/app/*`

## 权限与设备编辑

当前页面会根据后端返回的 `accessible_actions` 控制能力显示：

- `update_config`
- `update_owner`
- `rotate_token`
- `view_motions`

现阶段真实后端行为仍以云端接口为准。若后端未开放某项能力，前端即使有表单也应以接口权限判断为准。

## 常见问题

### 1. 页面显示 Mock 数据

通常说明前端没成功请求到后端，优先检查：

- `cloud` 是否启动
- `/v1/app` 是否可访问
- token 是否已过期

### 2. 部署后静态资源 404

优先检查：

- `vite.config.ts` 是否仍为 `base: '/web/'`
- Nginx 是否把 `/web/` 正确映射到构建目录
- 是否访问的是 `/web/` 而不是 `/`

### 3. 刷新页面后进入 404

说明 Nginx 没有配置 SPA 回退，确认包含：

```nginx
try_files $uri $uri/ /web/index.html;
```

### 4. 设备详情页白屏

当前前端已经对 device detail 的嵌套配置做了兜底，但如果仍异常，优先检查后端返回的数据结构是否完整，尤其是：

- `llm_config`
- `tts_config`
- `asr_config`
- `memory_config`
- `content_filter`
