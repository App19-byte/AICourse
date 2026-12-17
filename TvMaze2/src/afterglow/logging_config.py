"""Configure structured console and rotating-file logging for Afterglow."""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from typing import Any

from afterglow.config import AppConfig

EVENT_LEVELS = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}


class LoggingSetupError(RuntimeError):
    """Raised when file or console logging cannot be initialized."""


class LoggingWriteError(OSError):
    """Raised when a configured log handler cannot persist a record."""


class StrictRotatingFileHandler(RotatingFileHandler):
    """Rotating handler that propagates write failures to its caller."""

    def handleError(self, record: logging.LogRecord) -> None:
        """Raise instead of silently accepting a failed file write.

        Args:
            record: The record whose write failed.

        Raises:
            LoggingWriteError: If the underlying file handler could not persist it.
        """
        del record
        error = sys.exc_info()[1]
        raise LoggingWriteError("The configured application log could not be written.") from error


class JsonFormatter(logging.Formatter):
    """Format records as one JSON object per line with a UTC timestamp."""

    def format(self, record: logging.LogRecord) -> str:
        """Serialize a record with operational fields and optional exception detail.

        Args:
            record: A standard logging record.

        Returns:
            A JSON-encoded line with UTC timestamp and operational metadata.
        """
        timestamp = datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(
            timespec="milliseconds"
        )
        payload: dict[str, Any] = {
            "timestamp": timestamp.replace("+00:00", "Z"),
            "severity": record.levelname,
            "module": getattr(record, "app_module", record.name),
            "operation": getattr(record, "operation", "application"),
            "outcome": getattr(record, "outcome", "info"),
            "errorCategory": getattr(record, "error_category", None),
            "correlationId": getattr(record, "correlation_id", None),
            "durationMs": getattr(record, "duration_ms", None),
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=True, separators=(",", ":"))


def configure_logging(config: AppConfig) -> logging.Logger:
    """Initialize the configured logger and create its rotating log file.

    Args:
        config: Validated application configuration.

    Returns:
        The shared ``afterglow`` logger.

    Raises:
        LoggingSetupError: If the configured log destination cannot be opened.
    """
    logger = logging.getLogger("afterglow")
    for existing_handler in logger.handlers[:]:
        logger.removeHandler(existing_handler)
        existing_handler.close()
    logger.setLevel(config.logging.level)
    logger.propagate = False
    formatter = JsonFormatter()

    if config.logging.console_enabled:
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)

    if config.logging.file_enabled:
        try:
            config.logging.file.parent.mkdir(parents=True, exist_ok=True)
            file_handler = StrictRotatingFileHandler(
                config.logging.file,
                maxBytes=config.logging.max_bytes,
                backupCount=config.logging.backup_count,
                encoding="utf-8",
            )
        except OSError as error:
            for handler in logger.handlers:
                handler.close()
            logger.handlers.clear()
            raise LoggingSetupError(
                f"Could not create or open the configured log file: {config.logging.file}"
            ) from error
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    return logger


def log_client_event(logger: logging.Logger, event: dict[str, Any]) -> None:
    """Write a previously validated browser event without its raw payload.

    Args:
        logger: The shared application logger.
        event: An allowlisted event returned by ``validate_log_event``.
    """
    logger.log(
        EVENT_LEVELS[event["level"]],
        "Browser application event",
        extra={
            "app_module": event["module"],
            "operation": event["operation"],
            "outcome": event["outcome"],
            "error_category": event["errorCategory"],
            "correlation_id": event["correlationId"],
            "duration_ms": event["durationMs"],
        },
    )


def log_operation(
    logger: logging.Logger,
    operation: str,
    outcome: str,
    *,
    level: int = logging.INFO,
    error_category: str | None = None,
    message: str | None = None,
) -> None:
    """Write a server-side operational record using the shared JSON format.

    Args:
        logger: The shared application logger.
        operation: A short, non-sensitive operation identifier.
        outcome: The operation result.
        level: Python logging severity, defaulting to INFO.
        error_category: Optional sanitized error category.
        message: Optional static, user-safe message.
    """
    logger.log(
        level,
        message or operation,
        extra={
            "app_module": "afterglow.server",
            "operation": operation,
            "outcome": outcome,
            "error_category": error_category,
            "correlation_id": None,
            "duration_ms": None,
        },
    )
