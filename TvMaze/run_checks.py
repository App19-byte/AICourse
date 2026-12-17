"""Run the TVMaze checklist and write detailed standard-library logs."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen


LOG_PREFIX = "check-log-"
LOG_LIMIT = 2
REQUEST_TIMEOUT_SECONDS = 30


def create_logger(log_path: Path, level: int) -> logging.Logger:
    logger = logging.getLogger("tvmaze.checks")
    logger.setLevel(level)
    logger.propagate = False
    for existing_handler in logger.handlers[:]:
        existing_handler.close()
        logger.removeHandler(existing_handler)

    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(formatter)
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    return logger


def close_logger(logger: logging.Logger) -> None:
    for handler in logger.handlers[:]:
        handler.close()
        logger.removeHandler(handler)


def prune_logs(log_directory: Path, logger: logging.Logger) -> None:
    log_files = sorted(
        log_directory.glob(f"{LOG_PREFIX}*.log"),
        key=lambda path: (path.stat().st_mtime, path.name),
        reverse=True,
    )
    for old_log in log_files[LOG_LIMIT:]:
        try:
            old_log.unlink()
            logger.info("Removed old check log: %s", old_log.name)
        except OSError as error:
            logger.error(
                "Could not remove old check log %s (%s).",
                old_log.name,
                type(error).__name__,
            )


def record_check(
    checks: list[dict[str, str]],
    logger: logging.Logger,
    name: str,
    status: str,
    details: str,
) -> None:
    checks.append({"name": name, "status": status, "details": details})
    level = {
        "PASS": logging.INFO,
        "BLOCKED": logging.WARNING,
        "FAIL": logging.ERROR,
    }[status]
    logger.log(level, "CHECK [%s] %s: %s", status, name, details)


def load_config(config_path: Path, logger: logging.Logger) -> dict[str, Any]:
    logger.info("Loading configuration from %s.", config_path.name)
    try:
        config = json.loads(config_path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        logger.critical("Configuration file is missing: %s.", config_path.name)
        raise
    except (OSError, json.JSONDecodeError) as error:
        logger.critical(
            "Could not read configuration file %s (%s).",
            config_path.name,
            type(error).__name__,
        )
        raise

    if not isinstance(config, dict):
        logger.critical("Configuration root must be a JSON object.")
        raise ValueError("Configuration root must be a JSON object.")

    api_root = config.get("apiRoot")
    if not isinstance(api_root, str) or not api_root.strip():
        logger.critical("Configuration is missing a valid apiRoot.")
        raise ValueError("Configuration is missing a valid apiRoot.")

    try:
        parsed_root = urlsplit(api_root)
    except ValueError:
        parsed_root = None
    if (
        parsed_root is None
        or parsed_root.scheme not in {"http", "https"}
        or not parsed_root.hostname
    ):
        logger.critical("Configured apiRoot is not a valid HTTP(S) URL.")
        raise ValueError("Configured apiRoot is not a valid HTTP(S) URL.")

    logger.info("Configuration loaded; API host=%s.", parsed_root.hostname)
    return config


def fetch_json(url: str, logger: logging.Logger, service: str) -> Any:
    host = urlsplit(url).hostname or "unknown"
    request = Request(url, headers={"User-Agent": "TVMaze-Checklist/1.0"})
    started_at = time.perf_counter()
    logger.info("External request started: service=%s host=%s.", service, host)
    try:
        with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            status_code = response.status
            response_body = response.read()
    except HTTPError as error:
        logger.error(
            "External request failed: service=%s host=%s HTTP status=%s.",
            service,
            host,
            error.code,
        )
        raise
    except URLError as error:
        logger.error(
            "External connection failed: service=%s host=%s reason_type=%s.",
            service,
            host,
            type(error.reason).__name__,
        )
        raise
    except (TimeoutError, OSError) as error:
        logger.error(
            "External connection failed: service=%s host=%s error_type=%s.",
            service,
            host,
            type(error).__name__,
        )
        raise

    duration_ms = (time.perf_counter() - started_at) * 1000
    logger.info(
        "External request completed: service=%s host=%s status=%s duration_ms=%.1f.",
        service,
        host,
        status_code,
        duration_ms,
    )
    try:
        return json.loads(response_body)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        logger.error(
            "External response was not valid JSON: service=%s host=%s error_type=%s.",
            service,
            host,
            type(error).__name__,
        )
        raise


def post_json(url: str, body: dict[str, Any], logger: logging.Logger) -> int:
    parsed_url = urlsplit(url)
    if parsed_url.scheme != "https" or not parsed_url.hostname:
        logger.error("Power Automate endpoint must be a valid HTTPS URL.")
        raise ValueError("Power Automate endpoint must be a valid HTTPS URL.")

    request = Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    host = parsed_url.hostname
    started_at = time.perf_counter()
    logger.info("External request started: service=Power Automate host=%s.", host)
    try:
        with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            status_code = response.status
    except HTTPError as error:
        logger.error(
            "Power Automate request failed: host=%s HTTP status=%s.",
            host,
            error.code,
        )
        raise
    except URLError as error:
        logger.error(
            "Power Automate connection failed: host=%s reason_type=%s.",
            host,
            type(error.reason).__name__,
        )
        raise
    except (TimeoutError, OSError) as error:
        logger.error(
            "Power Automate connection failed: host=%s error_type=%s.",
            host,
            type(error).__name__,
        )
        raise

    duration_ms = (time.perf_counter() - started_at) * 1000
    logger.info(
        "External request completed: service=Power Automate host=%s "
        "status=%s duration_ms=%.1f.",
        host,
        status_code,
        duration_ms,
    )
    return status_code


def run_checks(
    search_term: str,
    rating_threshold: float,
    config_path: Path,
    output_path: Path,
    logger: logging.Logger,
) -> tuple[list[dict[str, str]], int]:
    checks: list[dict[str, str]] = []
    config: dict[str, Any] | None = None

    try:
        config = load_config(config_path, logger)
        record_check(
            checks,
            logger,
            "Configuration file exists",
            "PASS",
            "config.json exists, parses, and contains a valid API root.",
        )
    except (FileNotFoundError, OSError, json.JSONDecodeError, ValueError) as error:
        record_check(
            checks,
            logger,
            "Configuration file exists",
            "FAIL",
            f"Configuration could not be loaded ({type(error).__name__}).",
        )

    api_results: list[Any] = []
    if config is not None:
        api_root = config["apiRoot"].rstrip("/")
        search_url = f"{api_root}/search/shows?q={quote(search_term, safe='')}"
        try:
            response_data = fetch_json(search_url, logger, "TVMaze")
            if not isinstance(response_data, list):
                raise ValueError("TVMaze returned data in an unexpected format.")
            api_results = response_data
            logger.info("TVMaze returned %d search records.", len(api_results))
        except (
            HTTPError,
            URLError,
            TimeoutError,
            OSError,
            json.JSONDecodeError,
            UnicodeDecodeError,
            ValueError,
        ) as error:
            logger.error("TVMaze search could not complete (%s).", type(error).__name__)

    record_check(
        checks,
        logger,
        "API returned data",
        "PASS" if api_results else "FAIL",
        (
            f"TVMaze returned {len(api_results)} search records."
            if api_results
            else "TVMaze returned no search records or the external request failed."
        ),
    )

    matching_shows = [
        item["show"]
        for item in api_results
        if isinstance(item, dict)
        and isinstance(item.get("show"), dict)
        and isinstance(item["show"].get("name"), str)
        and search_term.casefold() in item["show"]["name"].casefold()
    ]
    logger.info(
        "Search filtering completed: term=%r matching_results=%d.",
        search_term,
        len(matching_shows),
    )
    record_check(
        checks,
        logger,
        "Results match the search term",
        "PASS" if matching_shows else "FAIL",
        f"{len(matching_shows)} result names contain {search_term!r}.",
    )

    qualifying_shows = []
    for show in matching_shows:
        rating_data = show.get("rating")
        rating = (
            rating_data.get("average")
            if isinstance(rating_data, dict)
            else None
        )
        if (
            isinstance(rating, (int, float))
            and not isinstance(rating, bool)
            and rating >= rating_threshold
        ):
            qualifying_shows.append(show)

    logger.info(
        "Rating filter completed: threshold=%.1f qualifying_results=%d.",
        rating_threshold,
        len(qualifying_shows),
    )
    record_check(
        checks,
        logger,
        "Results meet the rating threshold",
        "PASS" if qualifying_shows else "FAIL",
        (
            f"{len(qualifying_shows)} matching results have a rating "
            f"of at least {rating_threshold:g}."
        ),
    )

    checked_at = datetime.now().astimezone().isoformat()
    output = {
        "checkedAt": checked_at,
        "searchTerm": search_term,
        "ratingThreshold": rating_threshold,
        "apiResultCount": len(api_results),
        "matchingResultCount": len(matching_shows),
        "qualifyingResultCount": len(qualifying_shows),
        "results": [
            {
                "id": show.get("id"),
                "name": show.get("name"),
                "rating": (
                    show.get("rating", {}).get("average")
                    if isinstance(show.get("rating"), dict)
                    else None
                ),
                "url": show.get("url"),
            }
            for show in qualifying_shows
        ],
    }
    try:
        output_path.write_text(
            json.dumps(output, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        logger.info("Results written to %s.", output_path.name)
        record_check(
            checks,
            logger,
            "Output file is created",
            "PASS",
            f"Created {output_path.name}.",
        )
    except OSError as error:
        logger.critical(
            "Could not write result file %s (%s).",
            output_path.name,
            type(error).__name__,
        )
        record_check(
            checks,
            logger,
            "Output file is created",
            "FAIL",
            f"Could not write {output_path.name} ({type(error).__name__}).",
        )

    flow_url = os.environ.get("TVMAZE_POWER_AUTOMATE_URL", "").strip()
    if not flow_url:
        logger.warning(
            "Power Automate was not triggered: TVMAZE_POWER_AUTOMATE_URL is not configured."
        )
        record_check(
            checks,
            logger,
            "Power Automate flow triggered",
            "BLOCKED",
            "TVMAZE_POWER_AUTOMATE_URL is not configured.",
        )
    else:
        try:
            post_json(
                flow_url,
                {
                    "checkedAt": checked_at,
                    "searchTerm": search_term,
                    "ratingThreshold": rating_threshold,
                    "checks": checks,
                    "outputFile": output_path.name,
                },
                logger,
            )
            record_check(
                checks,
                logger,
                "Power Automate flow triggered",
                "PASS",
                "The configured HTTP-trigger flow accepted the check results.",
            )
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as error:
            record_check(
                checks,
                logger,
                "Power Automate flow triggered",
                "FAIL",
                f"HTTP trigger request failed ({type(error).__name__}).",
            )

    failed_checks = sum(check["status"] == "FAIL" for check in checks)
    blocked_checks = sum(check["status"] == "BLOCKED" for check in checks)
    logger.info(
        "TVMaze checklist completed: checks=%d failed=%d blocked=%d.",
        len(checks),
        failed_checks,
        blocked_checks,
    )
    return checks, 1 if failed_checks else 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the TVMaze checklist.")
    parser.add_argument("--search-term", default="Breaking Bad")
    parser.add_argument("--rating-threshold", type=float, default=8)
    parser.add_argument(
        "--logging-level",
        type=int,
        choices=(10, 20, 30, 40, 50),
        default=logging.INFO,
    )
    args = parser.parse_args()
    if not 0 <= args.rating_threshold <= 10:
        parser.error("--rating-threshold must be between 0 and 10.")
    return args


def main() -> int:
    args = parse_args()
    script_directory = Path(__file__).resolve().parent
    run_at = datetime.now().astimezone()
    log_directory = script_directory / "logs"
    log_directory.mkdir(exist_ok=True)
    log_path = log_directory / (
        f"{LOG_PREFIX}{run_at.strftime('%Y-%m-%d_%H-%M-%S-%f')[:-3]}.log"
    )
    logger = create_logger(log_path, args.logging_level)
    logger.info(
        "TVMaze checklist started: search_term=%r rating_threshold=%s logging_level=%d.",
        args.search_term,
        args.rating_threshold,
        args.logging_level,
    )
    exit_code = 1
    try:
        checks, exit_code = run_checks(
            args.search_term,
            args.rating_threshold,
            script_directory / "config.json",
            script_directory / "check-output.json",
            logger,
        )
        for check in checks:
            print(f"[{check['status']}] {check['name']}: {check['details']}")
        print(f"Log created: {log_path}")
    finally:
        prune_logs(log_directory, logger)
        close_logger(logger)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
