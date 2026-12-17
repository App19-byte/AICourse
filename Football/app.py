"""Local Flask server for Football Match Intelligence Studio."""

from __future__ import annotations

import io
import os
import re
import sys
import threading
import time
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from flask import Flask, jsonify, render_template, request, send_file

from football_monitor.config import AppConfig, is_valid_league_code, load_config
from football_monitor.espn import ESPNError, fetch_league_catalog, fetch_scoreboard
from football_monitor.logging_config import configure_logging
from football_monitor.reports import render_csv, render_json, render_text_report
from football_monitor.service import build_snapshot, make_filters


def _validated_filter_values(
    config: AppConfig, values: Mapping[str, object]
) -> tuple[str, str, bool, str, str | None, str]:
    """Validate query or JSON filters and return normalized values."""
    league = values.get("league", config.league)
    if not is_valid_league_code(league):
        raise ValueError("Choose a valid ESPN soccer league code.")
    team = values.get("team", config.team_filter)
    if not isinstance(team, str):
        raise ValueError("Team search must be a string.")
    if len(team) > 100:
        raise ValueError("Team search must be 100 characters or fewer.")
    status = values.get("status", config.status_filter)
    if not isinstance(status, str):
        raise ValueError("Status must be all, completed, or scheduled.")
    if status not in {"all", "completed", "scheduled"}:
        raise ValueError("Status must be all, completed, or scheduled.")
    today_value = values.get("today")
    if today_value is None:
        today_only = config.today_only
    elif today_value is True or today_value == "true":
        today_only = True
    elif today_value is False or today_value == "false":
        today_only = False
    else:
        raise ValueError("Today must be true or false.")
    timezone_name = values.get("timezone", config.timezone)
    if not isinstance(timezone_name, str):
        raise ValueError("Choose a valid IANA timezone.")
    try:
        ZoneInfo(timezone_name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("Choose a valid IANA timezone.") from exc
    requested_date = values.get("date") or None
    if requested_date is not None and not isinstance(requested_date, str):
        raise ValueError("Date must use YYYY-MM-DD format.")
    if requested_date and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", requested_date):
        raise ValueError("Date must use YYYY-MM-DD format.")
    if requested_date:
        try:
            datetime.strptime(requested_date, "%Y-%m-%d")
        except ValueError as exc:
            raise ValueError("Date must be a real calendar date.") from exc
    refresh = values.get("refresh", "0")
    if refresh not in {"0", "1"}:
        raise ValueError("Refresh must be 0 or 1.")
    return league, team, today_only, timezone_name, requested_date, status


def _query_filters(config: AppConfig) -> tuple[str, str, bool, str, str | None, str]:
    """Validate query parameters and return normalized filter values."""
    return _validated_filter_values(config, request.args)


def _public_snapshot(snapshot: dict[str, object]) -> dict[str, object]:
    """Remove internal match objects before returning data to the browser."""
    return {key: value for key, value in snapshot.items() if not key.startswith("_")}


def _safe_origin() -> bool:
    """Require a same-origin browser Origin header for report generation."""
    origin = request.headers.get("Origin")
    if not origin:
        return False
    parsed = urlsplit(origin)
    expected = urlsplit(request.host_url)
    return (
        parsed.scheme == expected.scheme
        and parsed.netloc.casefold() == expected.netloc.casefold()
        and parsed.path in {"", "/"}
    )


def create_app(config_path: Path | str | None = None) -> Flask:
    """Create the local application and its request-scoped scoreboard cache.

    Args:
        config_path: Optional config path, primarily for isolated tests.

    Returns:
        Configured Flask application.

    Raises:
        ConfigError: If the required config is invalid or missing.
        OSError: If configured logging cannot be initialized.
    """
    root = Path(__file__).resolve().parent
    config = load_config(config_path or root / "config.json")
    logger = configure_logging(config)
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config["MAX_CONTENT_LENGTH"] = 16_384
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0
    cache: dict[tuple[str, str | None], dict[str, object]] = {}
    cache_lock = threading.Lock()
    league_catalog_cache: dict[str, object] | None = None
    latest: dict[str, object] = {
        "success": None,
        "message": "No request yet",
        "fetched_at": None,
        "league": None,
    }

    def snapshot_for(
        league: str,
        team: str,
        status: str,
        today_only: bool,
        timezone_name: str,
        requested_date: str | None,
        refresh: bool,
    ) -> dict[str, object]:
        """Get cached or live scoreboard data and apply current filters."""
        key = (league, requested_date)
        now = time.monotonic()
        with cache_lock:
            cached = cache.get(key)
            if (
                cached
                and not refresh
                and config.settings.cache_ttl_seconds > 0
                and now - float(cached["cached_at"]) < config.settings.cache_ttl_seconds
            ):
                data = cached
                cache_label = "Cached response"
            else:
                data = None
                cache_label = "Live response"
        if data is None:
            try:
                matches, missing, fetched_at = fetch_scoreboard(
                    league, config.settings, requested_date
                )
            except ESPNError as exc:
                latest.update(success=False, message=str(exc), league=league)
                logger.error("api_outcome=failure league=%s category=DEPENDENCY_ERROR", league)
                raise
            data = {
                "matches": matches,
                "missing": missing,
                "fetched_at": fetched_at,
                "cached_at": now,
            }
            with cache_lock:
                cache[key] = data
            latest.update(
                success=True,
                message="ESPN scoreboard request succeeded",
                fetched_at=fetched_at.isoformat(),
                league=league,
            )
        filters = make_filters(
            config,
            team=team,
            status=status,
            today_only=today_only,
            timezone_name=timezone_name,
            match_date=requested_date,
        )
        snapshot = build_snapshot(
            config,
            data["matches"],  # type: ignore[arg-type]
            data["missing"],  # type: ignore[arg-type]
            data["fetched_at"],  # type: ignore[arg-type]
            filters,
            league=league,
        )
        snapshot["cache_label"] = cache_label
        return snapshot

    @app.get("/")
    def index():
        """Render the mission-control interface."""
        return render_template(
            "index.html",
            defaults={
                "league": config.league,
                "team": config.team_filter,
                "status": config.status_filter,
                "today_only": config.today_only,
                "timezone": config.timezone,
            },
        )

    @app.get("/api/config")
    def api_config():
        """Return safe filter defaults without filesystem or logging paths."""
        return jsonify(
            {
                "league": config.league,
                "team_filter": config.team_filter,
                "status_filter": config.status_filter,
                "today_only": config.today_only,
                "timezone": config.timezone,
                "supported_examples": ["sco.1", "eng.1", "fra.1", "ger.1"],
                "settings": {
                    "timeout_seconds": config.settings.timeout_seconds,
                    "max_retries": config.settings.max_retries,
                    "cache_ttl_seconds": config.settings.cache_ttl_seconds,
                },
            }
        )

    @app.get("/api/leagues")
    def api_leagues():
        """Return the cached ESPN soccer league catalogue to the browser."""
        nonlocal league_catalog_cache
        now = time.monotonic()
        with cache_lock:
            cached = league_catalog_cache
            if (
                cached
                and config.settings.cache_ttl_seconds > 0
                and now - float(cached["cached_at"]) < config.settings.cache_ttl_seconds
            ):
                return jsonify(
                    {
                        "leagues": cached["leagues"],
                        "count": len(cached["leagues"]),
                        "fetched_at": cached["fetched_at"],
                        "cache_label": "Cached catalogue",
                    }
                )
        try:
            leagues, fetched_at = fetch_league_catalog(config.settings)
        except ESPNError as exc:
            logger.error("api_outcome=failure operation=league_catalog")
            return jsonify({"error": str(exc)}), 502
        result = {
            "leagues": leagues,
            "fetched_at": fetched_at.isoformat(),
            "cached_at": now,
        }
        with cache_lock:
            league_catalog_cache = result
        return jsonify(
            {
                "leagues": leagues,
                "count": len(leagues),
                "fetched_at": fetched_at.isoformat(),
                "cache_label": "Live catalogue",
            }
        )

    @app.get("/api/health")
    def api_health():
        """Report local service status and the latest ESPN request outcome."""
        return jsonify(
            {
                "status": "ok",
                "source": "ESPN",
                "latest_request_success": latest["success"],
                "latest_request_message": latest["message"],
                "fetched_at": latest["fetched_at"],
                "league": latest["league"],
            }
        )

    @app.get("/api/matches")
    def api_matches():
        """Return filtered match data, trust metadata, and exact text preview."""
        try:
            league, team, today_only, timezone_name, requested_date, status = _query_filters(config)
            refresh = request.args.get("refresh", "0") == "1"
            snapshot = snapshot_for(
                league, team, status, today_only, timezone_name, requested_date, refresh
            )
            return jsonify(_public_snapshot(snapshot))
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except ESPNError as exc:
            return jsonify({"error": str(exc)}), 502

    @app.post("/api/report")
    def api_report():
        """Download a filtered report without writing to a client-selected path."""
        if not _safe_origin():
            return jsonify({"error": "Report requests must come from this same origin."}), 403
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or body.get("format") not in {"txt", "csv", "json"}:
            return jsonify({"error": "Choose a report format: txt, csv, or json."}), 400
        filters = body.get("filters", {})
        if not isinstance(filters, dict):
            return jsonify({"error": "Report filters must be a JSON object."}), 400
        query = {
            key: value
            for key, value in filters.items()
            if key in {"league", "team", "status", "today", "timezone", "date"}
        }
        try:
            league, team, today_only, timezone_name, requested_date, status = _query_filters_from(
                config, query
            )
            snapshot = snapshot_for(
                league, team, status, today_only, timezone_name, requested_date, False
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except ESPNError as exc:
            return jsonify({"error": str(exc)}), 502

        selected = snapshot["_selected"]
        if body["format"] == "txt":
            content = render_text_report(
                selected,  # type: ignore[arg-type]
                _report_config(config, league, team, status, today_only, timezone_name),
                generated_at=snapshot["_fetched_at"],  # type: ignore[arg-type]
            )
            mimetype = "text/plain; charset=utf-8"
        elif body["format"] == "csv":
            content = render_csv(selected, timezone_name)  # type: ignore[arg-type]
            mimetype = "text/csv; charset=utf-8"
        else:
            content = render_json(selected, timezone_name)  # type: ignore[arg-type]
            mimetype = "application/json"
        filename = f"football-matches-{league}.{body['format']}"
        return send_file(
            io.BytesIO(content.encode("utf-8")),
            mimetype=mimetype,
            as_attachment=True,
            download_name=filename,
        )

    def _query_filters_from(
        active_config: AppConfig, values: dict[str, object]
    ) -> tuple[str, str, bool, str, str | None, str]:
        """Validate report-body filter values using the same rules as GET."""
        return _validated_filter_values(active_config, values)

    def _report_config(
        active_config: AppConfig,
        league: str,
        team: str,
        status: str,
        today_only: bool,
        timezone_name: str,
    ) -> AppConfig:
        """Create report metadata from the exact selected request filters."""
        return AppConfig(
            league=league,
            team_filter=team,
            output_file=active_config.output_file,
            status_filter=status,
            today_only=today_only,
            timezone=timezone_name,
            logging=active_config.logging,
            settings=active_config.settings,
            project_root=active_config.project_root,
        )

    return app


app = create_app()


if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=int(os.environ.get("PORT", "5000")),
        debug=False,
    )
