# -*- coding: utf-8 -*-
"""统一日志：进度/扫描过程 → stderr，最终结果/产物路径 → stdout。"""
from __future__ import annotations

import logging
import sys
from typing import Optional

_LOGGER_NAME = "wechat_resource_map"


def setup_logging(level: str = "INFO") -> logging.Logger:
    """初始化根 logger（幂等）。日志输出到 stderr。"""
    logger = logging.getLogger(_LOGGER_NAME)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stderr)
        formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%H:%M:%S")
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    logger.setLevel(level.upper())
    logger.propagate = False
    return logger


def get_logger(name: Optional[str] = None) -> logging.Logger:
    """获取子模块 logger（自动挂到 wechat_resource_map 命名空间下）。"""
    if name:
        return logging.getLogger(f"{_LOGGER_NAME}.{name}")
    return logging.getLogger(_LOGGER_NAME)
