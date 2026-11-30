"""Structured rotating file logger for Bluestock ingestion, training, and UI operations."""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path


def get_logger(name: str, log_path: str | Path = "logs/bluestock.log") -> logging.Logger:
    """Return a configured logger with a rotating file handler."""
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    path = Path(log_path)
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
