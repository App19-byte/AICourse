"""Shared deterministic helpers for the football monitor tests."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from football_monitor.models import Match


@pytest.fixture
def make_config(tmp_path):
    """Write a valid isolated config with caller-supplied overrides."""

    def factory(**overrides):
        data = {
            "league": "sco.1",
            "team_filter": "Celtic",
            "output_file": "football_report.txt",
            "status_filter": "all",
            "today_only": False,
            "timezone": "Europe/London",
            "logging": {
                "level": "INFO",
                "file": "automation.log",
                "console_enabled": False,
                "file_enabled": True,
                "max_bytes": 100000,
                "backup_count": 1,
            },
            "settings": {
                "timeout_seconds": 1,
                "max_retries": 0,
                "retry_backoff_seconds": 0,
                "cache_ttl_seconds": 300,
            },
        }
        for key, value in overrides.items():
            if key in {"logging", "settings"}:
                data[key].update(value)
            else:
                data[key] = value
        path = tmp_path / "config.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    return factory


@pytest.fixture
def sample_matches():
    """Return real-shaped records for deterministic rule tests."""
    kickoff = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
    return [
        Match(
            "1",
            "Celtic",
            "Rangers",
            "2",
            "1",
            "Final",
            "STATUS_FINAL",
            True,
            False,
            kickoff,
        ),
        Match(
            "2",
            "Aberdeen",
            "Celtic",
            None,
            None,
            "Scheduled",
            "STATUS_SCHEDULED",
            False,
            True,
            kickoff,
        ),
        Match(
            "3",
            "Dundee",
            "Hearts",
            None,
            None,
            "Postponed",
            "STATUS_POSTPONED",
            False,
            False,
            kickoff,
        ),
        Match(
            "4",
            "Hibernian",
            "Motherwell",
            "0",
            "0",
            "Final",
            "STATUS_FINAL",
            True,
            False,
            None,
        ),
    ]


@pytest.fixture
def app_module():
    """Import the web app module after dependencies are installed."""
    import app

    return app


@pytest.fixture
def test_app(app_module, make_config):
    """Create an isolated Flask app and client for each route test."""
    config_path = make_config()
    app = app_module.create_app(config_path)
    app.config.update(TESTING=True)
    return app, app.test_client()
