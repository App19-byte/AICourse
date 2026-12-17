"""Shared retrieval, filtering, preview, and export orchestration."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from football_monitor.config import AppConfig
from football_monitor.filters import MatchFilters, briefing, filter_matches
from football_monitor.models import Match
from football_monitor.reports import render_text_report


def make_filters(
    config: AppConfig,
    *,
    team: str | None = None,
    status: str | None = None,
    today_only: bool | None = None,
    timezone_name: str | None = None,
    match_date: str | None = None,
) -> MatchFilters:
    """Build a filter set using request values or validated config defaults."""
    return MatchFilters(
        team=config.team_filter if team is None else team,
        status=config.status_filter if status is None else status,
        today_only=config.today_only if today_only is None else today_only,
        timezone=config.timezone if timezone_name is None else timezone_name,
        match_date=match_date,
    )


def build_snapshot(
    config: AppConfig,
    matches: list[Match],
    missing_fields: dict[str, int],
    fetched_at: datetime,
    filters: MatchFilters,
    *,
    league: str | None = None,
) -> dict[str, Any]:
    """Apply requested filters and construct one consistent UI/report snapshot."""
    selected, counts, explanations = filter_matches(matches, filters)
    output_config = replace(
        config,
        league=league or config.league,
        team_filter=filters.team,
        status_filter=filters.status,
        today_only=filters.today_only,
        timezone=filters.timezone,
    )
    warnings = [
        f"{field.replace('_', ' ')} unavailable for {count} match(es)"
        for field, count in missing_fields.items()
        if count
    ]
    age = max(0, int((datetime.now(UTC) - fetched_at).total_seconds()))
    return {
        "league": output_config.league,
        "source_url": (
            "https://site.api.espn.com/apis/site/v2/sports/soccer/"
            f"{output_config.league}/scoreboard"
        ),
        "fetched_at": fetched_at.isoformat(),
        "age_seconds": age,
        "cache_label": "Live response",
        "request_success": True,
        "missing_fields": missing_fields,
        "warnings": warnings,
        "scope_note": (
            "ESPN's scoreboard is a limited window, not a full-season archive. "
            "A selected date queries ESPN's date parameter."
        ),
        "counts": counts,
        "total_count": len(matches),
        "filtered_count": len(selected),
        "matches": [match.to_dict(filters.timezone) for match in selected],
        "exclusions": explanations[:100],
        "exclusions_truncated": len(explanations) > 100,
        "briefing": briefing(selected),
        "preview": render_text_report(selected, output_config, generated_at=fetched_at),
        "_selected": selected,
        "_filters": filters,
        "_fetched_at": fetched_at,
        "_all_matches": matches,
        "_missing_fields": missing_fields,
    }
