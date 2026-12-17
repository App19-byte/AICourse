"""Tests for Afterglow configuration loading and validation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from afterglow.config import ConfigurationError, load_config


def write_config(root: Path, content: dict[str, object] | None = None) -> Path:
    """Write a synthetic configuration file under a temporary project root."""
    config_path = root / "config" / "config.json"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(json.dumps(content or {}), encoding="utf-8")
    return config_path


def test_safe_defaults_are_applied(tmp_path: Path) -> None:
    """Missing optional values use safe application defaults."""
    config = load_config(write_config(tmp_path), environ={})

    assert config.name == "Afterglow"
    assert config.logging.level == "INFO"
    assert config.logging.file == tmp_path / "logs" / "application.log"
    assert config.logging.file_enabled is True
    assert config.server.host == "127.0.0.1"
    assert config.server.port == 8000


def test_environment_values_override_json_and_defaults(tmp_path: Path) -> None:
    """Supported environment variables take precedence over the JSON file."""
    config_path = write_config(tmp_path, {"logging": {"level": "WARNING"}})
    config = load_config(
        config_path,
        environ={
            "AFTERGLOW_LOG_LEVEL": "debug",
            "AFTERGLOW_LOG_FILE": "logs/override.log",
            "AFTERGLOW_LOG_MAX_BYTES": "2048",
            "AFTERGLOW_LOG_BACKUP_COUNT": "2",
            "AFTERGLOW_PORT": "8123",
        },
    )

    assert config.logging.level == "DEBUG"
    assert config.logging.file == tmp_path / "logs" / "override.log"
    assert config.logging.max_bytes == 2048
    assert config.logging.backup_count == 2
    assert config.server.port == 8123


@pytest.mark.parametrize(
    ("configuration", "environment"),
    [
        ({"logging": {"level": "TRACE"}}, {}),
        ({"logging": {"max_bytes": 0}}, {}),
        ({"logging": {"backup_count": -1}}, {}),
        ({"server": {"host": "0.0.0.0"}}, {}),
        ({"settings": {"request_timeout_seconds": 61}}, {}),
        ({}, {"AFTERGLOW_PORT": "not-a-port"}),
        ({}, {"AFTERGLOW_LOG_LEVEL": "TRACE"}),
    ],
)
def test_invalid_values_fail_clearly(
    tmp_path: Path,
    configuration: dict[str, object],
    environment: dict[str, str],
) -> None:
    """Invalid logging, server, and API settings are rejected."""
    with pytest.raises(ConfigurationError):
        load_config(write_config(tmp_path, configuration), environ=environment)


@pytest.mark.parametrize("log_path", ["../outside.log", "C:/outside.log", "logs/"])
def test_log_path_cannot_escape_or_name_a_directory(tmp_path: Path, log_path: str) -> None:
    """Log paths stay inside the project and identify a .log file."""
    config_path = write_config(tmp_path, {"logging": {"file": log_path}})

    with pytest.raises(ConfigurationError):
        load_config(config_path, environ={})


def test_missing_configuration_file_is_reported(tmp_path: Path) -> None:
    """A missing required configuration file raises a useful error."""
    with pytest.raises(ConfigurationError, match="missing"):
        load_config(tmp_path / "config" / "config.json", environ={})
