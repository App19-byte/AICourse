"""Tests for the local event-ingestion endpoint."""

from __future__ import annotations

import json
import threading
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from afterglow.config import load_config
from afterglow.logging_config import configure_logging
from afterglow.server import create_server


@pytest.fixture
def local_server(tmp_path: Path):
    """Run a local test server with logs isolated in a temporary directory."""
    config_file = tmp_path / "config" / "config.json"
    config_file.parent.mkdir(parents=True, exist_ok=True)
    config_file.write_text("{}", encoding="utf-8")
    config = load_config(config_file, environ={})
    config = replace(
        config,
        logging=replace(
            config.logging,
            console_enabled=False,
            file=tmp_path / "logs" / "application.log",
        ),
        server=replace(config.server, port=0),
    )
    logger = configure_logging(config)
    server = create_server(config, logger)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    address, port = server.server_address[:2]
    try:
        yield f"http://{address}:{port}", config.logging.file, logger
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
        for handler in logger.handlers[:]:
            handler.close()
            logger.removeHandler(handler)


def browser_event() -> dict[str, object]:
    """Return a synthetic valid browser log event."""
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "level": "INFO",
        "module": "afterglow",
        "operation": "load-catalog",
        "outcome": "success",
        "durationMs": 25,
        "errorCategory": None,
        "correlationId": "test-correlation-1",
    }


def post_event(base_url: str, event: dict[str, object], origin: str | None = None):
    """POST one test event and return the HTTP response."""
    headers = {"Content-Type": "application/json"}
    if origin is not None:
        headers["Origin"] = origin
    request = Request(
        f"{base_url}/api/logs",
        data=json.dumps(event).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    return urlopen(request, timeout=3)


def test_valid_browser_event_is_accepted_and_logged(local_server) -> None:
    """A valid event receives 202 and its safe fields reach the log file."""
    base_url, log_file, _ = local_server
    with post_event(base_url, browser_event(), base_url) as response:
        assert response.status == 202
        assert json.loads(response.read()) == {"accepted": True}

    record = json.loads(log_file.read_text(encoding="utf-8").splitlines()[-1])
    assert record["operation"] == "load-catalog"
    assert record["correlationId"] == "test-correlation-1"
    assert record["severity"] == "INFO"


def test_invalid_payload_is_rejected_without_logging_its_contents(local_server) -> None:
    """Unexpected fields cannot inject search text or arbitrary payloads into logs."""
    base_url, log_file, _ = local_server
    event = browser_event()
    event["searchTerm"] = "PRIVATE-SEARCH-VALUE"

    with pytest.raises(HTTPError) as error:
        post_event(base_url, event)

    assert error.value.code == 400
    assert "PRIVATE-SEARCH-VALUE" not in log_file.read_text(encoding="utf-8")


def test_cross_origin_event_is_rejected(local_server) -> None:
    """The endpoint rejects browser posts from non-local origins."""
    base_url, _, _ = local_server
    with pytest.raises(HTTPError) as error:
        post_event(base_url, browser_event(), "https://example.com")

    assert error.value.code == 403


def test_log_write_failure_returns_service_unavailable(local_server, monkeypatch) -> None:
    """The endpoint does not claim success when disk writes fail."""
    base_url, _, logger = local_server
    file_handler = next(handler for handler in logger.handlers if hasattr(handler, "handleError"))

    def fail_emit(record) -> None:
        try:
            raise PermissionError("synthetic disk failure")
        except PermissionError:
            file_handler.handleError(record)

    monkeypatch.setattr(file_handler, "emit", fail_emit)
    with pytest.raises(HTTPError) as error:
        post_event(base_url, browser_event())

    assert error.value.code == 503
