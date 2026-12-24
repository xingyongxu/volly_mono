# volly_mono

`volly_mono` 是一个面向语音智能设备场景的 monorepo，当前包含前端管理端、云端服务与设备固件三大部分。

## 仓库结构

```text
volly_mono/
├── app/                      # 前端相关项目与协作文档
│   ├── webapp/               # Vite + React 桌面后台
│   ├── miniapp/              # Taro + React 小程序
│   ├── LOCAL_DEV_CHECKLIST.md
│   └── agent.md
├── server/                   # Python 云端服务与设备接入层
├── device/                   # ESP32-S3 + ESP-IDF 设备固件
├── .gitignore
├── LICENSE
├── README.md
└── agent.md
```

## 子项目说明

### `app/`

`app/` 目录承载管理端应用与前端侧文档：

- `webapp/`：桌面浏览器后台，适合设备配置、动作管理与运营使用
- `miniapp/`：微信小程序管理端，适合移动端操作
- `LOCAL_DEV_CHECKLIST.md`：前端侧本地启动与联调清单
- `agent.md`：前端目录下的协作说明

补充阅读：

- `app/webapp/README.md`
- `app/LOCAL_DEV_CHECKLIST.md`

### `device/`

`device/` 是设备固件工程，基于 `ESP32-S3` 与 `ESP-IDF v5.5`，覆盖：

- 本地唤醒与命令词
- 音频采集、编码、上传
- TTS 音频接收、解码、播放
- Wi-Fi 配网与 WebSocket 会话
- OLED、舵机等外设控制

补充阅读：

- `device/README.md`
- `device/docs/`

### `server/`

`server/` 是云端中间层，负责把设备、前端与上游 AI 服务连接起来，当前覆盖：

- `/ws` 设备实时语音会话
- `/ota` 设备接入配置下发
- `/v1/app/*` 后台与小程序接口
- ASR / LLM / TTS 编排
- SQLite、多租户、motions 与会话记忆

补充阅读：

- `server/README.md`
- `server/docs/`

## 技术栈

- `webapp`：`Vite` + `React` + `TypeScript`
- `miniapp`：`Taro` + `React` + `TypeScript`
- `server`：`Python` + `FastAPI` + `SQLite`
- `device`：`ESP-IDF` + `C/C++`

## 快速开始

### 1. 环境准备

建议先准备：

- Node.js `20.x`
- npm `10.x`
- 微信开发者工具
- Python `3.12+`
- ESP-IDF `5.5.x`
- 一块可用的 `ESP32-S3` 开发板

### 2. 启动 `server`

```bash
cd /Users/leo/workspace/volly_mono/server
cp .env.example .env
pip install -r requirements.txt
python main.py
```

也可以使用：

```bash
uvicorn main:app --reload --port 8000
```

### 3. 启动 `webapp`

```bash
cd /Users/leo/workspace/volly_mono/app/webapp
npm install
npm run dev
```

常用脚本：

```bash
npm run build
npm run lint
npm run preview
```

### 4. 启动 `miniapp`

```bash
cd /Users/leo/workspace/volly_mono/app/miniapp
npm install --legacy-peer-deps
npm run dev:weapp
```

如需 H5 预览：

```bash
npm run dev:h5
```

### 5. 构建设备固件

```bash
cd /Users/leo/workspace/volly_mono/device
source /path/to/esp-idf/export.sh
idf.py build
```

烧录与日志：

```bash
idf.py -p /dev/cu.usbmodemXXXX flash monitor
```

## 开发建议

- 前端联调前先确认 `server/` 是否已启动，避免直接落回 Mock 数据
- 前端改动优先查看对应子项目 README，避免只看仓库根目录文档
- `webapp` 与 `miniapp` 若联调接口，先确认数据结构与 `types` 是否一致
- 服务端改动优先查看 `server/README.md`、`server/docs/` 与 `migrations/`
- 设备侧改动前先阅读 `device/docs/` 中对应专题文档
- 修改影响开发流程、目录结构或命令时，同步更新相关 README

## 推荐阅读顺序

1. `README.md`
2. `agent.md`
3. `server/README.md`
4. `app/webapp/README.md`
5. `app/LOCAL_DEV_CHECKLIST.md`
6. `device/README.md`

## 许可证

本仓库代码采用 [GNU AGPL-3.0](LICENSE) 许可证。

- 可以自由使用、修改和分发，包括商业用途
- 对本仓库代码修改或二次开发后，分发或通过网络对外提供服务时，必须以 AGPL-3.0 公开完整对应的源码
- 第三方依赖与组件沿用各自的许可证

Copyright (c) 2026 xingyongxu
