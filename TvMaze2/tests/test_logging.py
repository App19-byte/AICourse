"""Tests for structured rotating-file logging."""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from pathlib import Path

import pytest

from afterglow.config import load_config
from afterglow.logging_config import (
    LoggingSetupError,
    configure_logging,
    log_client_event,
    log_operation,
)


def logger_config(tmp_path: Path, **logging_overrides: object):
    """Create test configuration with file logging isolated to a temporary directory."""
    config_file = tmp_path / "config" / "config.json"
    config_file.parent.mkdir(parents=True, exist_ok=True)
    config_file.write_text("{}", encoding="utf-8")
    config = load_config(config_file, environ={})
    return replace(
        config,
        logging=replace(
            config.logging,
            console_enabled=False,
            file=tmp_path / "logs" / "application.log",
            **logging_overrides,
        ),
    )


def close_logger(logger: logging.Logger) -> None:
    """Flush and close handlers between tests."""
    for handler in logger.handlers[:]:
        handler.close()
        logger.removeHandler(handler)


def test_configure_logging_creates_json_log_file(tmp_path: Path) -> None:
    """Initialization creates the configured file and writes structured UTC records."""
    config = logger_config(tmp_path)
    logger = configure_logging(config)
    try:
        log_operation(logger, "test-start", "success", message="test started")
        for handler in logger.handlers:
            handler.flush()

        log_path = config.logging.file
        assert log_path.exists()
        record = json.loads(log_path.read_text(encoding="utf-8").splitlines()[0])
        assert record["severity"] == "INFO"
        assert record["module"] == "afterglow.server"
        assert record["operation"] == "test-start"
        assert record["outcome"] == "success"
        assert record["timestamp"].endswith("Z")
    finally:
        close_logger(logger)


def test_browser_events_are_written_without_raw_payloads(tmp_path: Path) -> None:
    """Only allowlisted event fields are persisted to the application log."""
    config = logger_config(tmp_path)
    logger = configure_logging(config)
    try:
        log_client_event(
            logger,
            {
                "level": "WARNING",
                "module": "afterglow",
                "operation": "search-shows",
                "outcome": "warning",
                "durationMs": 15,
                "errorCategory": "TIMEOUT",
                "correlationId": "corr-123",
            },
        )
        for handler in logger.handlers:
            handler.flush()

        record = json.loads(config.logging.file.read_text(encoding="utf-8"))
        assert record["operation"] == "search-shows"
        assert record["errorCategory"] == "TIMEOUT"
        assert record["correlationId"] == "corr-123"
        assert "search term" not in config.logging.file.read_text(encoding="utf-8")
    finally:
        close_logger(logger)


def test_rotating_handler_retains_configured_backups(tmp_path: Path) -> None:
    """Large records trigger bounded rotation using the configured retention."""
    config = logger_config(tmp_path, max_bytes=300, backup_count=2)
    logger = configure_logging(config)
    try:
        for index in range(8):
            log_operation(logger, f"rotation-{index}", "success", message="x" * 200)
        for handler in logger.handlers:
            handler.flush()

        assert config.logging.file.exists()
        assert config.logging.file.with_name("application.log.1").exists()
        assert config.logging.file.with_name("application.log.2").exists()
        assert not config.logging.file.with_name("application.log.3").exists()
    finally:
        close_logger(logger)


def test_exception_records_include_details(tmp_path: Path) -> None:
    """Unexpected errors can be traced through the configured logger."""
    config = logger_config(tmp_path)
    logger = configure_logging(config)
    try:
        try:
            raise RuntimeError("synthetic failure")
        except RuntimeError:
            logger.exception(
                "Unexpected test failure.",
                extra={
                    "app_module": "afterglow.test",
                    "operation": "exception-test",
                    "outcome": "error",
                    "error_category": "UNEXPECTED_ERROR",
                    "correlation_id": None,
                    "duration_ms": None,
                },
            )
        for handler in logger.handlers:
            handler.flush()

        record = json.loads(config.logging.file.read_text(encoding="utf-8"))
        assert "RuntimeError: synthetic failure" in record["exception"]
        assert record["errorCategory"] == "UNEXPECTED_ERROR"
    finally:
        close_logger(logger)


def test_log_file_permission_errors_are_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Filesystem permission failures stop setup with an actionable error."""
    config = logger_config(tmp_path)

    def deny_file_access(*args: object, **kwargs: object) -> None:
        raise PermissionError("synthetic permission failure")

    monkeypatch.setattr("afterglow.logging_config.StrictRotatingFileHandler", deny_file_access)
    with pytest.raises(LoggingSetupError, match="Could not create or open"):
        configure_logging(config)
