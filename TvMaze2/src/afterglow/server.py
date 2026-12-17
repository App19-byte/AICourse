"""Serve the Afterglow site and receive validated browser log events."""

from __future__ import annotations

import json
import logging
import math
import re
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from afterglow.config import AppConfig
from afterglow.logging_config import LoggingWriteError, log_client_event, log_operation

MAX_LOG_BODY_BYTES = 8_192
LOG_ENDPOINT = "/api/logs"
LOG_LEVELS = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}
OUTCOME_LEVELS = {
    "started": "DEBUG",
    "success": "INFO",
    "warning": "WARNING",
    "error": "ERROR",
    "critical": "CRITICAL",
}
ERROR_CATEGORIES = {
    None,
    "VALIDATION_ERROR",
    "AUTHORIZATION_ERROR",
    "NOT_FOUND",
    "TIMEOUT",
    "DEPENDENCY_ERROR",
    "UNEXPECTED_ERROR",
}
EVENT_KEYS = {
    "timestamp",
    "level",
    "module",
    "operation",
    "outcome",
    "durationMs",
    "errorCategory",
    "correlationId",
}
SAFE_NAME = re.compile(r"^[A-Za-z0-9._-]{1,80}$")


class LogEventError(ValueError):
    """Raised when a browser log event fails the accepted schema."""


def validate_log_event(value: Any) -> dict[str, Any]:
    """Validate the bounded, privacy-safe event shape accepted from browsers.

    Args:
        value: Parsed JSON value from the local request body.

    Returns:
        The validated event with only the expected fields.

    Raises:
        LogEventError: If a field is invalid or unexpected.
    """
    if not isinstance(value, dict) or set(value) != EVENT_KEYS:
        raise LogEventError("Log event has an unexpected shape.")

    timestamp = value["timestamp"]
    if not isinstance(timestamp, str):
        raise LogEventError("Log event timestamp is invalid.")
    try:
        parsed_timestamp = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError as error:
        raise LogEventError("Log event timestamp is invalid.") from error
    if parsed_timestamp.tzinfo is None:
        raise LogEventError("Log event timestamp must include a timezone.")

    level = value["level"]
    outcome = value["outcome"]
    if (
        not isinstance(level, str)
        or not isinstance(outcome, str)
        or level not in LOG_LEVELS
        or OUTCOME_LEVELS.get(outcome) != level
    ):
        raise LogEventError("Log event severity and outcome do not match.")

    module = value["module"]
    operation = value["operation"]
    correlation_id = value["correlationId"]
    if not isinstance(module, str) or not SAFE_NAME.fullmatch(module):
        raise LogEventError("Log event module is invalid.")
    if not isinstance(operation, str) or not SAFE_NAME.fullmatch(operation):
        raise LogEventError("Log event operation is invalid.")
    if not isinstance(correlation_id, str) or not SAFE_NAME.fullmatch(correlation_id):
        raise LogEventError("Log event correlation ID is invalid.")

    duration = value["durationMs"]
    if (
        isinstance(duration, bool)
        or not isinstance(duration, (int, float))
        or duration < 0
        or duration > 3_600_000
        or not math.isfinite(duration)
    ):
        raise LogEventError("Log event duration is invalid.")
    error_category = value["errorCategory"]
    if error_category is not None and (
        not isinstance(error_category, str) or error_category not in ERROR_CATEGORIES
    ):
        raise LogEventError("Log event error category is invalid.")
    return value


def _origin_is_local_and_same(origin: str | None, host_header: str | None) -> bool:
    """Reject browser log posts originating from a different site."""
    if origin is None:
        return True
    try:
        parsed = urlsplit(origin)
    except ValueError:
        return False
    return (
        parsed.scheme == "http"
        and parsed.hostname in {"127.0.0.1", "localhost"}
        and parsed.netloc == host_header
        and not parsed.username
        and not parsed.password
    )


def create_request_handler(
    web_root: Path,
    logger: logging.Logger,
) -> type[SimpleHTTPRequestHandler]:
    """Build a static-file handler with a local-only log ingestion endpoint.

    Args:
        web_root: Directory containing the public static app.
        logger: Shared logger used for accepted and rejected log events.

    Returns:
        A request-handler class bound to the supplied directory and logger.
    """

    class AfterglowRequestHandler(SimpleHTTPRequestHandler):
        """Serve the public page and accept its local diagnostic events."""

        server_version = "AfterglowLocal/1.0"
        sys_version = ""

        def __init__(self, *args: Any, **kwargs: Any) -> None:
            """Initialize a handler rooted at the public app directory.

            Args:
                *args: HTTP request-handler positional arguments.
                **kwargs: HTTP request-handler keyword arguments.
            """
            super().__init__(*args, directory=str(web_root), **kwargs)

        def log_message(self, format: str, *args: Any) -> None:
            """Suppress request-line logs that may contain user-supplied values.

            Args:
                format: Base handler's format string.
                *args: Base handler's format values.
            """
            del format, args

        def translate_path(self, path: str) -> str:
            """Keep source, environment, and generated log files off the HTTP surface.

            Args:
                path: URL path requested by the client.

            Returns:
                A translated public path, or a guaranteed-missing path for private files.
            """
            translated = Path(super().translate_path(path))
            try:
                relative = translated.relative_to(web_root)
            except ValueError:
                return str(web_root / ".not-public")
            if any(
                part.startswith(".") or part in {"src", "logs", "__pycache__"}
                for part in relative.parts
            ) or translated.suffix in {".py", ".toml"}:
                return str(web_root / ".not-public")
            return str(translated)

        def do_POST(self) -> None:
            """Accept only bounded, validated JSON log events from the local page."""
            if self.path != LOG_ENDPOINT:
                self._send_json(404, {"error": "Not found."})
                return
            if not _origin_is_local_and_same(self.headers.get("Origin"), self.headers.get("Host")):
                if not self._record_rejection("AUTHORIZATION_ERROR"):
                    self._send_log_failure()
                    return
                self._send_json(403, {"error": "Log request origin is not allowed."})
                return

            content_type = self.headers.get_content_type()
            if content_type != "application/json":
                if not self._record_rejection("VALIDATION_ERROR"):
                    self._send_log_failure()
                    return
                self._send_json(415, {"error": "Content-Type must be application/json."})
                return
            try:
                content_length = int(self.headers.get("Content-Length", ""))
            except ValueError:
                content_length = 0
            if content_length <= 0 or content_length > MAX_LOG_BODY_BYTES:
                if not self._record_rejection("VALIDATION_ERROR"):
                    self._send_log_failure()
                    return
                self._send_json(413, {"error": "Log event body is missing or too large."})
                return

            try:
                event = validate_log_event(json.loads(self.rfile.read(content_length)))
            except (json.JSONDecodeError, UnicodeDecodeError, LogEventError):
                if not self._record_rejection("VALIDATION_ERROR"):
                    self._send_log_failure()
                    return
                self._send_json(400, {"error": "Log event is invalid."})
                return

            try:
                log_client_event(logger, event)
            except LoggingWriteError:
                self._send_log_failure()
                return
            self._send_json(202, {"accepted": True})

        def _record_rejection(self, error_category: str) -> bool:
            """Record a rejected request without hiding file-write failures."""
            try:
                log_operation(
                    logger,
                    "reject-log-event",
                    "warning",
                    level=logging.WARNING,
                    error_category=error_category,
                )
            except LoggingWriteError:
                return False
            return True

        def _send_log_failure(self) -> None:
            """Tell the browser that the server could not persist its log event."""
            self._send_json(
                503,
                {
                    "error": "The server could not write the log file. Check disk space and permissions."
                },
            )

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            """Send a small JSON response without caching or content sniffing.

            Args:
                status: HTTP status code.
                payload: Small response object safe to return to the client.
            """
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

    return AfterglowRequestHandler


def create_server(config: AppConfig, logger: logging.Logger) -> ThreadingHTTPServer:
    """Create a threaded local server for the static app and logging endpoint.

    Args:
        config: Validated server and path settings.
        logger: Shared application logger.

    Returns:
        A server bound to the configured loopback address and port.
    """
    handler = create_request_handler(config.root_dir, logger)
    server = ThreadingHTTPServer((config.server.host, config.server.port), handler)
    server.daemon_threads = True
    return server
