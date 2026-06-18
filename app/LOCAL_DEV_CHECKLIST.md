# 本地开发操作清单

这份清单面向刚接手项目的开发人员，目标是用最短路径跑起：

- 云端后端 `cloud`
- 网页后台 `webapp`
- 小程序前端 `miniapp`

建议按下面顺序执行，不要跳步。

## 0. 环境准备

先确认本机具备：

- Node.js `20.x` 推荐
- npm `10.x` 推荐
- Python `3.12+` 推荐
- Docker / Docker Compose
- 微信开发者工具

macOS 如需本地运行语音相关能力，建议先安装：

```bash
brew install opus
```

## 1. 拉取代码后先看目录

项目根目录：

```bash
cd /Users/bytedance/playground/volly/volly_app
ls
```

你主要会用到：

- `cloud/`：后端服务
- `webapp/`：桌面网页后台
- `miniapp/`：微信小程序

## 2. 启动云端后端

### 方式 A：Docker 启动，推荐

```bash
cd /Users/bytedance/playground/volly/volly_app/cloud
cp .env.example .env
docker-compose up -d --build
```

检查服务状态：

```bash
docker-compose ps
docker-compose logs -f
```

验证接口：

```bash
curl http://127.0.0.1:8000/health
```

如果返回 `{"status":"ok", ...}`，说明后端正常。

### 方式 B：本地 Python 启动

```bash
cd /Users/bytedance/playground/volly/volly_app/cloud
cp .env.example .env
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

或：

```bash
uvicorn main:app --reload --port 8000
```

如果只是纯前端联调，建议先在 `.env` 里打开：

```bash
FORCE_MOCK_LLM=true
```

## 3. 启动网页后台 `webapp`

安装依赖：

```bash
cd /Users/bytedance/playground/volly/volly_app/webapp
npm install
```

启动本地开发服务：

```bash
npm run dev
```

常见访问地址：

```text
http://localhost:5173/
```

如果要联调本地后端，默认会请求：

```text
/v1/app
```

如需指定远端接口：

```bash
VITE_API_BASE_URL=https://api.example.com/v1/app npm run dev
```

生产构建：

```bash
npm run build
```

本地预览生产包：

```bash
npm run preview
```

## 4. 启动小程序 `miniapp`

安装依赖：

```bash
cd /Users/bytedance/playground/volly/volly_app/miniapp
npm install --legacy-peer-deps
```

### 方式 A：微信小程序 watch 构建

```bash
npm run dev:weapp
```

然后：

1. 打开微信开发者工具
2. 导入项目目录 `miniapp/`
3. 等待编译完成

### 方式 B：H5 预览

```bash
npm run dev:h5
```

常见访问地址：

```text
http://localhost:10086/
```

如果 macOS 遇到 `~/.taro4.0` 权限问题，使用：

```bash
mkdir -p .tmp-home
HOME=$(pwd)/.tmp-home npm run dev:h5
```

如果普通安装失败，优先重试：

```bash
rm -rf node_modules package-lock.json
npm install --legacy-peer-deps
```

## 5. 最短联调顺序

推荐新同学第一次启动时直接照这个顺序：

1. 启动 `cloud`

```bash
cd /Users/bytedance/playground/volly/volly_app/cloud
cp .env.example .env
docker-compose up -d --build
curl http://127.0.0.1:8000/health
```

2. 启动 `webapp`

```bash
cd /Users/bytedance/playground/volly/volly_app/webapp
npm install
npm run dev
```

3. 启动 `miniapp`

```bash
cd /Users/bytedance/playground/volly/volly_app/miniapp
npm install --legacy-peer-deps
npm run dev:weapp
```

## 6. 首次联调建议检查项

先验证这些能力：

- `cloud` 健康检查是否正常
- `webapp` 登录页是否能打开
- `miniapp` 登录页是否能打开
- 管理员是否能看到设备列表
- motions 列表是否能正常拉取
- 无后端时是否能回退到 Mock 数据

## 7. 常用命令速查

### 后端

```bash
cd /Users/bytedance/playground/volly/volly_app/cloud
docker-compose up -d --build
docker-compose logs -f
curl http://127.0.0.1:8000/health
```

### 网页端

```bash
cd /Users/bytedance/playground/volly/volly_app/webapp
npm install
npm run dev
npm run build
npm run preview
```

### 小程序

```bash
cd /Users/bytedance/playground/volly/volly_app/miniapp
npm install --legacy-peer-deps
npm run dev:weapp
npm run build:weapp
npm run dev:h5
```

## 8. 推荐阅读顺序

如果已经跑起来，下一步建议看：

- `cloud/README.md`
- `webapp/README.md`
- `miniapp/README.md`
- `agent.md`
