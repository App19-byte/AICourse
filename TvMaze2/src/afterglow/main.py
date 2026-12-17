"""Start and manage the local Afterglow web application."""

from __future__ import annotations

import logging
import sys

from afterglow.config import ConfigurationError, load_config
from afterglow.logging_config import LoggingSetupError, configure_logging, log_operation
from afterglow.server import create_server


def main() -> None:
    """Load configuration, start logging, and serve the app on loopback.

    Raises:
        SystemExit: If configuration, logging, or server startup fails.
    """
    try:
        config = load_config()
    except ConfigurationError as error:
        sys.stderr.write(f"Configuration error: {error}\n")
        raise SystemExit(2) from error

    try:
        logger = configure_logging(config)
    except LoggingSetupError as error:
        sys.stderr.write(f"Logging setup error: {error}\n")
        raise SystemExit(3) from error

    try:
        server = create_server(config, logger)
    except OSError as error:
        log_operation(
            logger,
            "start-server",
            "error",
            level=logging.ERROR,
            error_category="DEPENDENCY_ERROR",
            message="Could not bind the local web server.",
        )
        sys.stderr.write(
            f"Could not start the local server on {config.server.host}:{config.server.port}. "
            "Check whether the port is already in use.\n"
        )
        raise SystemExit(4) from error

    address, port = server.server_address[:2]
    log_operation(
        logger,
        "start-server",
        "success",
        message=f"Afterglow is listening at http://{address}:{port}/",
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log_operation(logger, "stop-server", "success", message="Afterglow stopped by the user.")
    except Exception:
        logger.exception(
            "Unexpected local server failure.",
            extra={
                "app_module": "afterglow.server",
                "operation": "serve-forever",
                "outcome": "error",
                "error_category": "UNEXPECTED_ERROR",
                "correlation_id": None,
                "duration_ms": None,
            },
        )
        raise
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
