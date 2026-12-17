"""Load and validate Afterglow's local application configuration."""

from __future__ import annotations

import ipaddress
import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Any
from urllib.parse import urlsplit

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = PROJECT_ROOT / "config" / "config.json"
LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}

DEFAULTS: dict[str, dict[str, Any]] = {
    "application": {"name": "Afterglow", "environment": "development", "debug": False},
    "logging": {
        "level": "INFO",
        "file": "logs/application.log",
        "console_enabled": True,
        "file_enabled": True,
        "max_bytes": 10_485_760,
        "backup_count": 5,
    },
    "server": {"host": "127.0.0.1", "port": 8000},
    "settings": {
        "api_base_url": "https://api.tvmaze.com",
        "request_timeout_seconds": 12,
        "favorites_storage_key": "afterglow-saved-shows-v1",
        "theme_storage_key": "afterglow-theme-v1",
        "default_theme": "dark",
    },
}


class ConfigurationError(ValueError):
    """Raised when configuration is missing or does not meet the schema."""


@dataclass(frozen=True)
class LoggingSettings:
    """Validated logging options."""

    level: str
    file: Path
    console_enabled: bool
    file_enabled: bool
    max_bytes: int
    backup_count: int


@dataclass(frozen=True)
class ServerSettings:
    """Validated local web-server options."""

    host: str
    port: int


@dataclass(frozen=True)
class AppSettings:
    """Validated settings shared by the browser app and local server."""

    api_base_url: str
    request_timeout_seconds: int
    favorites_storage_key: str
    theme_storage_key: str
    default_theme: str


@dataclass(frozen=True)
class AppConfig:
    """Complete validated application configuration."""

    root_dir: Path
    name: str
    environment: str
    debug: bool
    logging: LoggingSettings
    server: ServerSettings
    settings: AppSettings


def _read_section(raw: dict[str, Any], name: str) -> dict[str, Any]:
    """Return one configuration section, rejecting invalid section types."""
    section = raw.get(name, {})
    if not isinstance(section, dict):
        raise ConfigurationError(f'Configuration section "{name}" must be an object.')
    return {**DEFAULTS[name], **section}


def _require_string(value: Any, key: str) -> str:
    """Validate a non-empty string configuration value."""
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError(f'Configuration value "{key}" must be a non-empty string.')
    return value.strip()


def _require_boolean(value: Any, key: str) -> bool:
    """Validate a boolean configuration value."""
    if not isinstance(value, bool):
        raise ConfigurationError(f'Configuration value "{key}" must be a boolean.')
    return value


def _require_integer(value: Any, key: str, minimum: int, maximum: int | None = None) -> int:
    """Validate an integer configuration value and its allowed range."""
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ConfigurationError(
            f'Configuration value "{key}" must be an integer of at least {minimum}.'
        )
    if maximum is not None and value > maximum:
        raise ConfigurationError(f'Configuration value "{key}" must be no greater than {maximum}.')
    return value


def _environment_integer(
    environment: Mapping[str, str], key: str, default: int, minimum: int, maximum: int | None = None
) -> int:
    """Read an integer override from the environment, with clear errors."""
    value = environment.get(key)
    if value is None:
        return default
    try:
        parsed = int(value)
    except ValueError as error:
        raise ConfigurationError(f"Environment variable {key} must contain an integer.") from error
    return _require_integer(parsed, key, minimum, maximum)


def _resolve_log_file(value: str, root_dir: Path) -> Path:
    """Resolve a relative log path and prevent it escaping the project folder."""
    relative_path = Path(value)
    windows_path = PureWindowsPath(value)
    if (
        relative_path.is_absolute()
        or windows_path.is_absolute()
        or ".." in relative_path.parts
        or ".." in windows_path.parts
        or relative_path.suffix.lower() != ".log"
    ):
        raise ConfigurationError(
            'Configuration value "logging.file" must be a relative path inside the project.'
        )

    root = root_dir.resolve()
    resolved = (root / relative_path).resolve()
    try:
        resolved.relative_to(root)
    except ValueError as error:
        raise ConfigurationError(
            'Configuration value "logging.file" must stay inside the project folder.'
        ) from error
    return resolved


def load_config(
    config_path: Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> AppConfig:
    """Load JSON configuration, apply environment overrides, and validate values.

    Args:
        config_path: Optional path to a config file; defaults to the project config.
        environ: Optional environment mapping for tests and controlled callers.

    Returns:
        A validated immutable application configuration.

    Raises:
        ConfigurationError: If the file is missing, malformed, or invalid.
    """
    path = CONFIG_PATH if config_path is None else Path(config_path)
    root_dir = PROJECT_ROOT if config_path is None else path.resolve().parent.parent
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise ConfigurationError(f"Required configuration file is missing: {path}") from error
    except json.JSONDecodeError as error:
        raise ConfigurationError(f"Configuration file is not valid JSON: {path}") from error
    except OSError as error:
        raise ConfigurationError(f"Configuration file could not be read: {path}") from error
    if not isinstance(raw, dict):
        raise ConfigurationError("Configuration file must contain a JSON object.")

    environment = os.environ if environ is None else environ
    application = _read_section(raw, "application")
    logging = _read_section(raw, "logging")
    server = _read_section(raw, "server")
    settings = _read_section(raw, "settings")

    app_name = _require_string(application["name"], "application.name")
    app_environment = _require_string(application["environment"], "application.environment")
    debug = _require_boolean(application["debug"], "application.debug")

    configured_level = environment.get("AFTERGLOW_LOG_LEVEL", logging["level"])
    if not isinstance(configured_level, str):
        raise ConfigurationError("logging.level must be a supported severity name.")
    level = configured_level.upper()
    if level not in LOG_LEVELS:
        raise ConfigurationError(
            "AFTERGLOW_LOG_LEVEL and logging.level must be DEBUG, INFO, WARNING, ERROR, or CRITICAL."
        )
    log_file = _require_string(
        environment.get("AFTERGLOW_LOG_FILE", logging["file"]), "logging.file"
    )
    file_enabled = _require_boolean(logging["file_enabled"], "logging.file_enabled")
    console_enabled = _require_boolean(logging["console_enabled"], "logging.console_enabled")
    if not file_enabled and not console_enabled:
        raise ConfigurationError("Enable at least one logging destination.")
    max_bytes = _environment_integer(
        environment,
        "AFTERGLOW_LOG_MAX_BYTES",
        _require_integer(logging["max_bytes"], "logging.max_bytes", 1),
        1,
    )
    backup_count = _environment_integer(
        environment,
        "AFTERGLOW_LOG_BACKUP_COUNT",
        _require_integer(logging["backup_count"], "logging.backup_count", 0),
        0,
    )

    host = _require_string(server["host"], "server.host")
    try:
        host_address = ipaddress.ip_address(host)
    except ValueError as error:
        raise ConfigurationError(
            'Configuration value "server.host" must be a loopback IPv4 address.'
        ) from error
    if not host_address.is_loopback or host_address.version != 4:
        raise ConfigurationError(
            'Configuration value "server.host" must be a loopback IPv4 address.'
        )
    port = _environment_integer(
        environment,
        "AFTERGLOW_PORT",
        _require_integer(server["port"], "server.port", 1, 65_535),
        1,
        65_535,
    )

    api_base_url = _require_string(settings["api_base_url"], "settings.api_base_url")
    parsed_url = urlsplit(api_base_url)
    if (
        parsed_url.scheme != "https"
        or parsed_url.netloc != "api.tvmaze.com"
        or parsed_url.path not in ("", "/")
        or parsed_url.query
        or parsed_url.fragment
    ):
        raise ConfigurationError(
            'Configuration value "settings.api_base_url" must be https://api.tvmaze.com.'
        )
    request_timeout = _require_integer(
        settings["request_timeout_seconds"], "settings.request_timeout_seconds", 1, 60
    )
    favorites_key = _require_string(
        settings["favorites_storage_key"], "settings.favorites_storage_key"
    )
    theme_key = _require_string(settings["theme_storage_key"], "settings.theme_storage_key")
    default_theme = _require_string(settings["default_theme"], "settings.default_theme")
    if default_theme not in {"dark", "light"}:
        raise ConfigurationError(
            'Configuration value "settings.default_theme" must be "dark" or "light".'
        )

    return AppConfig(
        root_dir=root_dir.resolve(),
        name=app_name,
        environment=app_environment,
        debug=debug,
        logging=LoggingSettings(
            level=level,
            file=_resolve_log_file(log_file, root_dir),
            console_enabled=console_enabled,
            file_enabled=file_enabled,
            max_bytes=max_bytes,
            backup_count=backup_count,
        ),
        server=ServerSettings(host=host, port=port),
        settings=AppSettings(
            api_base_url=api_base_url,
            request_timeout_seconds=request_timeout,
            favorites_storage_key=favorites_key,
            theme_storage_key=theme_key,
            default_theme=default_theme,
        ),
    )
