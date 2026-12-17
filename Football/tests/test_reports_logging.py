"""Report output, export shape, and rotating logging tests."""

from __future__ import annotations

import csv
import io
import json
import logging
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler

from football_monitor.config import load_config
from football_monitor.logging_config import configure_logging
from football_monitor.reports import (
    render_csv,
    render_json,
    render_text_report,
    write_report_atomic,
)


def test_report_preserves_unknown_scores_and_writes_atomically(make_config, sample_matches):
    config = load_config(make_config())
    report = render_text_report(
        sample_matches[:2],
        config,
        generated_at=datetime(2026, 12, 17, tzinfo=UTC),
    )
    assert "2 - 1" in report
    assert "Score unavailable" in report
    path = write_report_atomic(config, report)
    assert path.read_text(encoding="utf-8") == report
    assert not list(path.parent.glob(".football-report-*.tmp"))


def test_csv_and_json_exports_preserve_missing_score(sample_matches):
    csv_report = render_csv(sample_matches[1:2], "Europe/London")
    row = next(csv.DictReader(io.StringIO(csv_report)))
    assert row["home_score"] == ""
    assert row["score_available"] == "False"
    json_report = json.loads(render_json(sample_matches[1:2], "Europe/London"))
    assert json_report[0]["home_score"] is None
    assert json_report[0]["score_available"] is False
    assert "kickoff" not in json_report[0]


def test_empty_selection_report_is_explicit(make_config):
    config = load_config(make_config())
    report = render_text_report([], config)
    assert "Matches: 0" in report
    assert "No matches found for the selected filters" in report


def test_logging_uses_rotating_file_and_records_utc_event(make_config):
    config = load_config(make_config(logging={"level": "INFO"}))
    logger = configure_logging(config)
    assert any(isinstance(handler, RotatingFileHandler) for handler in logger.handlers)
    logger.info("test_operation=report_creation")
    for handler in logger.handlers:
        handler.flush()
    content = (config.project_root / "automation.log").read_text(encoding="utf-8")
    assert "INFO football_monitor operation=test_operation=report_creation" in content
    assert content.endswith("\n")
    configure_logging(config)
    logging.getLogger("football_monitor").handlers.clear()
