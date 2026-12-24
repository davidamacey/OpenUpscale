"""Structured logging setup with file and console handlers."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

try:
    import colorlog

    _HAVE_COLORLOG = True
except ImportError:
    _HAVE_COLORLOG = False


def setup_logging(
    *,
    level: str = "INFO",
    log_file: Path | None = None,
    name: str = "upscaler",
) -> logging.Logger:
    """Configure and return the root logger for the upscaler.

    Args:
        level: Log level string (DEBUG, INFO, WARNING, ERROR).
        log_file: Optional path to write a log file alongside console output.
        name: Logger name (default "upscaler").

    Returns:
        Configured logger instance.
    """
    logger = logging.getLogger(name)
    logger.setLevel(level.upper())

    # Avoid adding duplicate handlers if called multiple times
    if logger.handlers:
        return logger

    fmt = "%(asctime)s [%(levelname)-8s] %(name)s: %(message)s"
    datefmt = "%Y-%m-%d %H:%M:%S"

    # Console handler
    if _HAVE_COLORLOG:
        color_fmt = (
            "%(asctime)s "
            "%(log_color)s[%(levelname)-8s]%(reset)s "
            "%(name)s: %(message)s"
        )
        console_handler = colorlog.StreamHandler(sys.stdout)
        console_handler.setFormatter(
            colorlog.ColoredFormatter(
                color_fmt,
                datefmt=datefmt,
                log_colors={
                    "DEBUG": "cyan",
                    "INFO": "green",
                    "WARNING": "yellow",
                    "ERROR": "red",
                    "CRITICAL": "bold_red",
                },
            )
        )
    else:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setFormatter(logging.Formatter(fmt, datefmt=datefmt))

    logger.addHandler(console_handler)

    # File handler
    if log_file is not None:
        log_file = Path(log_file)
        log_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setFormatter(logging.Formatter(fmt, datefmt=datefmt))
        logger.addHandler(file_handler)

    return logger


def get_logger(name: str) -> logging.Logger:
    """Get a child logger under the 'upscaler' namespace."""
    return logging.getLogger(f"upscaler.{name}")
