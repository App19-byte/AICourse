"""Load and validate the workshop's root-level JSON configuration."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

LEAGUE_CODE_PATTERN = re.compile(r"[a-z0-9_-]+(?:\.[a-z0-9_-]+)*")


class ConfigError(ValueError):
    """Raised when configuration is missing or invalid."""


@dataclass(frozen=True)
class LoggingSettings:
    """Validated standard-library logging options."""

    level: str
    file: str
    console_enabled: bool
    file_enabled: bool
    max_bytes: int
    backup_count: int


@dataclass(frozen=True)
class RuntimeSettings:
    """Validated network and in-memory cache options."""

    timeout_seconds: float
    max_retries: int
    retry_backoff_seconds: float
    cache_ttl_seconds: int


@dataclass(frozen=True)
class AppConfig:
    """Validated application configuration and its trusted project root."""

    league: str
    team_filter: str
    output_file: str
    status_filter: str
    today_only: bool
    timezone: str
    logging: LoggingSettings
    settings: RuntimeSettings
    project_root: Path

    @property
    def timezone_info(self) -> ZoneInfo:
        """Return the already-validated IANA timezone."""
        return ZoneInfo(self.timezone)


def _relative_output_path(value: Any, label: str) -> str:
    """Validate a project-relative output path without permitting traversal."""
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{label} must be a non-empty relative path.")
    candidate = Path(value)
    if candidate.is_absolute() or any(part == ".." for part in candidate.parts):
        raise ConfigError(f"{label} must stay inside the project folder.")
    return value


def is_valid_league_code(value: object) -> bool:
    """Return whether a league identifier is a single safe ESPN slug."""
    return (
        isinstance(value, str)
        and len(value) <= 80
        and LEAGUE_CODE_PATTERN.fullmatch(value) is not None
    )


def _positive_number(value: Any, label: str, *, allow_zero: bool = False) -> float:
    """Validate a finite positive numeric setting."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{label} must be a number.")
    if not math.isfinite(value) or (value < 0 if allow_zero else value <= 0):
        comparator = "zero or greater" if allow_zero else "greater than zero"
        raise ConfigError(f"{label} must be {comparator}.")
    return float(value)


def load_config(path: Path | str) -> AppConfig:
    """Load a JSON config file and validate all required settings.

    Args:
        path: Path to the root-level ``config.json``.

    Returns:
        A validated application configuration.

    Raises:
        ConfigError: If the file cannot be read or contains invalid values.
    """
    config_path = Path(path).resolve()
    if not config_path.is_file():
        raise ConfigError(
            f"Configuration file not found: {config_path.name}. Create config.json first."
        )
    try:
        raw = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError) as exc:
        raise ConfigError(
            "Could not read config.json. Check that it is readable UTF-8 JSON."
        ) from exc
    except json.JSONDecodeError as exc:
        raise ConfigError(
            f"config.json is malformed JSON at line {exc.lineno}, column {exc.colno}."
        ) from exc

    if not isinstance(raw, dict):
        raise ConfigError("config.json must contain a JSON object.")
    required = ("league", "team_filter", "output_file")
    missing = [key for key in required if key not in raw]
    if missing:
        raise ConfigError(f"config.json is missing required key(s): {', '.join(missing)}.")

    league = raw["league"]
    if not is_valid_league_code(league):
        raise ConfigError("league must be a valid ESPN soccer league code, such as sco.1.")
    team_filter = raw["team_filter"]
    if not isinstance(team_filter, str):
        raise ConfigError("team_filter must be a string; use an empty string for all teams.")
    status_filter = raw.get("status_filter", "all")
    if not isinstance(status_filter, str) or status_filter not in {
        "all",
        "completed",
        "scheduled",
    }:
        raise ConfigError("status_filter must be all, completed, or scheduled.")
    today_only = raw.get("today_only", False)
    if not isinstance(today_only, bool):
        raise ConfigError("today_only must be true or false.")
    timezone = raw.get("timezone", "Europe/London")
    if not isinstance(timezone, str):
        raise ConfigError("timezone must be a valid IANA timezone name.")
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ConfigError(f"Unknown IANA timezone: {timezone}.") from exc

    logging_raw = raw.get("logging", {})
    settings_raw = raw.get("settings", {})
    if not isinstance(logging_raw, dict) or not isinstance(settings_raw, dict):
        raise ConfigError("logging and settings must be JSON objects.")
    level = logging_raw.get("level", "INFO")
    if not isinstance(level, str) or level.upper() not in {
        "DEBUG",
        "INFO",
        "WARNING",
        "ERROR",
        "CRITICAL",
    }:
        raise ConfigError("logging.level must be DEBUG, INFO, WARNING, ERROR, or CRITICAL.")
    console_enabled = logging_raw.get("console_enabled", True)
    file_enabled = logging_raw.get("file_enabled", True)
    if not isinstance(console_enabled, bool) or not isinstance(file_enabled, bool):
        raise ConfigError("logging console_enabled and file_enabled values must be booleans.")
    max_bytes = logging_raw.get("max_bytes", 10_485_760)
    backup_count = logging_raw.get("backup_count", 5)
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes <= 0:
        raise ConfigError("logging.max_bytes must be a positive integer.")
    if isinstance(backup_count, bool) or not isinstance(backup_count, int) or backup_count < 0:
        raise ConfigError("logging.backup_count must be a non-negative integer.")

    timeout = _positive_number(settings_raw.get("timeout_seconds", 10), "settings.timeout_seconds")
    retries = settings_raw.get("max_retries", 2)
    if isinstance(retries, bool) or not isinstance(retries, int) or not 0 <= retries <= 5:
        raise ConfigError("settings.max_retries must be an integer from 0 to 5.")
    backoff = _positive_number(
        settings_raw.get("retry_backoff_seconds", 0.25),
        "settings.retry_backoff_seconds",
        allow_zero=True,
    )
    cache_ttl = settings_raw.get("cache_ttl_seconds", 300)
    if isinstance(cache_ttl, bool) or not isinstance(cache_ttl, int) or not 0 <= cache_ttl <= 3600:
        raise ConfigError("settings.cache_ttl_seconds must be an integer from 0 to 3600.")

    return AppConfig(
        league=league,
        team_filter=team_filter.strip(),
        output_file=_relative_output_path(raw["output_file"], "output_file"),
        status_filter=status_filter,
        today_only=today_only,
        timezone=timezone,
        logging=LoggingSettings(
            level=level.upper(),
            file=_relative_output_path(logging_raw.get("file", "automation.log"), "logging.file"),
            console_enabled=console_enabled,
            file_enabled=file_enabled,
            max_bytes=max_bytes,
            backup_count=backup_count,
        ),
        settings=RuntimeSettings(
            timeout_seconds=timeout,
            max_retries=retries,
            retry_backoff_seconds=backoff,
            cache_ttl_seconds=cache_ttl,
        ),
        project_root=config_path.parent,
    )


def safe_project_path(root: Path, relative_path: str) -> Path:
    """Resolve a validated relative path and reject symlinks escaping the project."""
    target = (root / relative_path).resolve()
    try:
        target.relative_to(root.resolve())
    except ValueError as exc:
        raise ConfigError("Output paths must stay inside the project folder.") from exc
    return target
