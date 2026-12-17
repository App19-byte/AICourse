"""Centralized UTC console and rotating-file logging setup."""

from __future__ import annotations

import logging
import time
from logging.handlers import RotatingFileHandler

from football_monitor.config import AppConfig, safe_project_path


class UTCFormatter(logging.Formatter):
    """Format log timestamps in UTC regardless of the host's local timezone."""

    converter = time.gmtime


def configure_logging(config: AppConfig) -> logging.Logger:
    """Configure the application logger once using validated JSON settings.

    Args:
        config: Validated application settings.

    Returns:
        The shared ``football_monitor`` logger.

    Raises:
        OSError: If an enabled log destination cannot be created or written.
    """
    logger = logging.getLogger("football_monitor")
    logger.setLevel(getattr(logging, config.logging.level))
    logger.propagate = False
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()

    formatter = UTCFormatter(
        "%(asctime)sZ %(levelname)s %(name)s operation=%(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )
    if config.logging.console_enabled:
        console = logging.StreamHandler()
        console.setFormatter(formatter)
        logger.addHandler(console)
    if config.logging.file_enabled:
        log_path = safe_project_path(config.project_root, config.logging.file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            log_path,
            maxBytes=config.logging.max_bytes,
            backupCount=config.logging.backup_count,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    return logger
