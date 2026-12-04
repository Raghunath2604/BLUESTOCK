"""Structured rotating file logger for Bluestock ingestion, training, and UI operations."""

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path


def get_logger(name: str, log_path: str | Path | None = None) -> logging.Logger:
    """Return a configured logger honoring BLUESTOCK_LOG_LEVEL and BLUESTOCK_LOG_PATH."""
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    level_name = os.getenv("BLUESTOCK_LOG_LEVEL", "INFO").strip().upper()
    level = getattr(logging, level_name, logging.INFO)
    logger.setLevel(level if isinstance(level, int) else logging.INFO)

    resolved_path = log_path or os.getenv("BLUESTOCK_LOG_PATH") or "logs/bluestock.log"
    path = Path(resolved_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    file_handler = RotatingFileHandler(path, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    file_handler.setFormatter(fmt)
    logger.addHandler(file_handler)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(fmt)
    logger.addHandler(stream_handler)
    logger.propagate = False
    return logger
