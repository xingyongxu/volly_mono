"""日志配置 — RotatingFileHandler，防止撑爆 SD 卡"""

import os
import logging
from logging.handlers import RotatingFileHandler

from config import LOG_DIR, LOG_MAX_BYTES, LOG_BACKUP_COUNT, LOG_LEVEL

_logger: logging.Logger | None = None


def setup_logger() -> logging.Logger:
    global _logger
    if _logger is not None:
        return _logger

    os.makedirs(LOG_DIR, exist_ok=True)

    # 文件 handler — 轮转
    file_handler = RotatingFileHandler(
        os.path.join(LOG_DIR, "middleware.log"),
        maxBytes=LOG_MAX_BYTES,       # 10MB
        backupCount=LOG_BACKUP_COUNT,  # 3 个备份 → 最多 40MB
        encoding="utf-8",
    )
    file_handler.setFormatter(logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    ))

    # 控制台 handler
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    ))

    logger = logging.getLogger("cloud_brain")
    logger.setLevel(getattr(logging, LOG_LEVEL.upper(), logging.INFO))
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    _logger = logger
    return logger


def get_logger(name: str = "cloud_brain") -> logging.Logger:
    """获取子 logger，继承根 logger 配置"""
    return logging.getLogger(f"cloud_brain.{name}")
