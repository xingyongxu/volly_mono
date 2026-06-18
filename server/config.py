# 会说话的硬件 — 云端大脑中间层服务
# Cloud Brain Middleware for Smart Voice Toy

import os
from dotenv import load_dotenv

load_dotenv()

# ===== 服务配置 =====
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8000"))
DEBUG = os.getenv("DEBUG", "false").lower() == "true"
VERSION = "1.0.0"

# ===== 数据库 =====
DB_PATH = os.getenv("DB_PATH", "data/memory.db")
MIGRATIONS_DIR = os.getenv("MIGRATIONS_DIR", "migrations")
DEFAULT_TENANT_ID = os.getenv("DEFAULT_TENANT_ID", "tenant_default")
DEFAULT_TENANT_NAME = os.getenv("DEFAULT_TENANT_NAME", "默认租户")
DEFAULT_TENANT_SLUG = os.getenv("DEFAULT_TENANT_SLUG", "default")
APP_USERS_PATH = os.getenv("APP_USERS_PATH", "config/app_users.json")
APP_SESSION_TTL_SEC = int(os.getenv("APP_SESSION_TTL_SEC", str(24 * 60 * 60)))

# ===== 日志 =====
LOG_DIR = os.getenv("LOG_DIR", "logs")
LOG_MAX_BYTES = int(os.getenv("LOG_MAX_BYTES", str(10 * 1024 * 1024)))  # 10MB
LOG_BACKUP_COUNT = int(os.getenv("LOG_BACKUP_COUNT", "3"))
LOG_LEVEL = os.getenv("LOG_LEVEL", "DEBUG" if DEBUG else "INFO")

# ===== 设备配置目录 =====
DEVICES_DIR = os.getenv("DEVICES_DIR", "devices")

# ===== 超时设置 (秒) =====
LLM_TIMEOUT = int(os.getenv("LLM_TIMEOUT", "8"))
TTS_TIMEOUT = int(os.getenv("TTS_TIMEOUT", "5"))
ASR_TIMEOUT = int(os.getenv("ASR_TIMEOUT", "5"))

# ===== 内容安全 =====
MAX_CHILD_TOKENS = int(os.getenv("MAX_CHILD_TOKENS", "150"))

# ===== Provider 配置路径 =====
PROVIDERS_CONFIG_PATH = os.getenv("PROVIDERS_CONFIG_PATH", "config/providers.yaml")
INTENT_KEYWORDS_PATH = os.getenv("INTENT_KEYWORDS_PATH", "config/intent_keywords.yaml")
