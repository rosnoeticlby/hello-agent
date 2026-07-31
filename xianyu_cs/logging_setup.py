"""日志配置：滚动文件 + 控制台双输出，异常写入 crash.log。"""
from __future__ import annotations

import logging
import sys
import traceback
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .config import PROJECT_ROOT

LOG_DIR = PROJECT_ROOT / "logs"


def setup_logging(name: str = "xianyu_cs", level: int = logging.INFO) -> logging.Logger:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(level)

    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler = RotatingFileHandler(
        LOG_DIR / "xianyu.log", maxBytes=10 * 1024 * 1024, backupCount=7, encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    logger.addHandler(file_handler)

    console = logging.StreamHandler()
    console.setFormatter(fmt)
    logger.addHandler(console)
    return logger


def install_crash_hook(logger: logging.Logger) -> None:
    """全局异常钩子：未捕获异常写入 crash.log，避免静默退出。"""

    def _hook(exc_type, exc_value, tb):
        try:
            crash_file = LOG_DIR / "crash.log"
            crash_file.parent.mkdir(parents=True, exist_ok=True)
            with open(crash_file, "a", encoding="utf-8") as fh:
                fh.write(f"\n===== {datetime.now()} =====\n")
                fh.write("".join(traceback.format_exception(exc_type, exc_value, tb)))
        except Exception:
            pass
        if exc_type is not KeyboardInterrupt:
            logger.critical("未捕获异常", exc_info=(exc_type, exc_value, tb))

    sys.excepthook = _hook
