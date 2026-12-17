"""Explainable, composable football match filtering rules."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from football_monitor.models import Match


@dataclass(frozen=True)
class MatchFilters:
    """Active BR-01 through BR-05 filter values."""

    team: str
    status: str
    today_only: bool
    timezone: str
    match_date: str | None = None


def _normalized_name(name: str) -> str:
    """Normalize spaces and case for exact team-name matching."""
    return " ".join(name.casefold().split())


def filter_matches(
    matches: list[Match],
    filters: MatchFilters,
    *,
    now: datetime | None = None,
) -> tuple[list[Match], dict[str, int], list[dict[str, object]]]:
    """Apply enabled rules as AND conditions and explain every exclusion.

    Args:
        matches: Unfiltered scoreboard records.
        filters: Validated user or config filters.
        now: Optional aware time for deterministic tests.

    Returns:
        Selected records, stage counts, and human-readable exclusion entries.
    """
    local_today = (now or datetime.now(UTC)).astimezone(ZoneInfo(filters.timezone)).date()
    wanted_team = _normalized_name(filters.team)
    explanations: list[dict[str, object]] = []
    team_matches: list[Match] = []
    status_matches: list[Match] = []
    today_matches: list[Match] = []
    selected: list[Match] = []

    for match in matches:
        team_ok = not wanted_team or wanted_team in {
            _normalized_name(match.home_team) if match.home_team else "",
            _normalized_name(match.away_team) if match.away_team else "",
        }
        if team_ok:
            team_matches.append(match)
        status_ok = (
            filters.status == "all"
            or (filters.status == "completed" and match.completed)
            or (filters.status == "scheduled" and match.scheduled)
        )
        if team_ok and status_ok:
            status_matches.append(match)
        kickoff_date = (
            match.kickoff.astimezone(ZoneInfo(filters.timezone)).date()
            if match.kickoff is not None
            else None
        )
        today_ok = not filters.today_only or kickoff_date == local_today
        if team_ok and status_ok and today_ok:
            today_matches.append(match)
        date_ok = filters.match_date is None or (
            kickoff_date is not None and kickoff_date.isoformat() == filters.match_date
        )
        if team_ok and status_ok and today_ok and date_ok:
            selected.append(match)

        reasons: list[str] = []
        if not team_ok:
            reasons.append(f"Does not include team {filters.team}")
        if not status_ok:
            reasons.append(
                "Match is not completed"
                if filters.status == "completed"
                else "Match is not scheduled"
            )
        if not today_ok:
            reasons.append("Kickoff is not today in the selected timezone")
        if not date_ok:
            reasons.append(f"Kickoff is not on {filters.match_date}")
        if reasons:
            explanations.append(
                {
                    "event_id": match.event_id,
                    "matchup": f"{match.home_team or 'Team unavailable'} vs "
                    f"{match.away_team or 'Team unavailable'}",
                    "reasons": reasons,
                }
            )

    counts = {
        "total": len(matches),
        "after_team": len(team_matches),
        "after_status": len(status_matches),
        "after_today": len(today_matches),
        "selected": len(selected),
        "excluded_team": sum(
            any(reason.startswith("Does not include team") for reason in item["reasons"])
            for item in explanations
        ),
        "excluded_status": sum(
            any(
                reason in {"Match is not completed", "Match is not scheduled"}
                for reason in item["reasons"]
            )
            for item in explanations
        ),
        "excluded_today": sum(
            "Kickoff is not today in the selected timezone" in item["reasons"]
            for item in explanations
        ),
        "excluded_date": sum(
            any(reason.startswith("Kickoff is not on") for reason in item["reasons"])
            for item in explanations
        ),
    }
    if filters.match_date:
        counts["after_date"] = len(selected)
    return selected, counts, explanations


def briefing(matches: list[Match]) -> dict[str, object]:
    """Build factual matchday counts and score-only highlights."""
    completed = [match for match in matches if match.completed]
    scheduled = [match for match in matches if match.scheduled]
    highlights = []
    for match in completed:
        if match.home_score is None or match.away_score is None:
            continue
        try:
            home_score, away_score = int(match.home_score), int(match.away_score)
        except ValueError:
            continue
        highlights.append(
            {
                "matchup": f"{match.home_team or 'Team unavailable'} {home_score}–"
                f"{away_score} {match.away_team or 'Team unavailable'}",
                "result": (
                    "Home win"
                    if home_score > away_score
                    else "Away win"
                    if away_score > home_score
                    else "Draw"
                ),
            }
        )
    return {
        "completed": len(completed),
        "scheduled": len(scheduled),
        "highlights": highlights,
        "sample_size": len(matches),
    }
