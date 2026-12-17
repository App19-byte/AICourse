"""Command-line entry point for Football Match Monitor."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from football_monitor.config import ConfigError, load_config
from football_monitor.espn import ESPNError, fetch_scoreboard
from football_monitor.filters import filter_matches
from football_monitor.logging_config import configure_logging
from football_monitor.reports import render_text_report, write_report_atomic
from football_monitor.service import make_filters


def main() -> int:
    """Run one configured scoreboard retrieval and write its report."""
    config_path = Path(__file__).resolve().parent / "config.json"
    logger: logging.Logger | None = None
    try:
        config = load_config(config_path)
        logger = configure_logging(config)
        logger.info("startup=complete league=%s", config.league)
        matches, _, fetched_at = fetch_scoreboard(config.league, config.settings)
        filters = make_filters(config)
        selected, counts, _ = filter_matches(matches, filters)
        logger.info(
            "matches_retrieved=%d matches_selected=%d",
            len(matches),
            counts["selected"],
        )
        report = render_text_report(selected, config, generated_at=fetched_at)
        write_report_atomic(config, report)
        logger.info("report_creation=success selected=%d", len(selected))
        logger.info("shutdown=complete")
        return 0
    except (ConfigError, ESPNError, OSError, ValueError) as exc:
        if logger is not None:
            logger.error("category=DEPENDENCY_ERROR outcome=failure reason=%s", exc)
            logger.info("shutdown=with_error")
        else:
            sys.stderr.write(f"Football Match Monitor: {exc}\n")
        return 1
    except Exception:
        if logger is not None:
            logger.exception("category=UNEXPECTED_ERROR outcome=failure")
            logger.info("shutdown=with_error")
        else:
            sys.stderr.write(
                "Football Match Monitor could not start; check config.json and permissions.\n"
            )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
