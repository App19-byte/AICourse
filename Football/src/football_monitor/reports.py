"""Shared text and structured report renderers plus safe atomic file output."""

from __future__ import annotations

import csv
import io
import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from football_monitor.config import AppConfig, safe_project_path
from football_monitor.models import Match


def render_text_report(
    matches: list[Match],
    config: AppConfig,
    *,
    generated_at: datetime | None = None,
) -> str:
    """Render the canonical text report used by CLI and web preview."""
    timestamp = (generated_at or datetime.now(UTC)).astimezone(UTC)
    lines = [
        "Football Match Monitor",
        f"League: {config.league}",
        f"Generated (UTC): {timestamp.strftime('%Y-%m-%d %H:%M:%S UTC')}",
        f"Filters: team={config.team_filter or 'all'}, status={config.status_filter}, "
        f"today_only={str(config.today_only).lower()}, timezone={config.timezone}",
        f"Matches: {len(matches)}",
        "",
    ]
    if not matches:
        lines.append("No matches found for the selected filters.")
    for match in matches:
        home = match.home_team or "Team unavailable"
        away = match.away_team or "Team unavailable"
        score = (
            f"{match.home_score} - {match.away_score}"
            if match.home_score is not None and match.away_score is not None
            else "Score unavailable"
        )
        kickoff = (
            match.kickoff.astimezone(config.timezone_info).strftime("%Y-%m-%d %H:%M %Z")
            if match.kickoff
            else "Kickoff unavailable"
        )
        lines.append(f"{home}  {score}  {away}")
        lines.append(f"  Kickoff: {kickoff} | Status: {match.status}")
    return "\n".join(lines) + "\n"


def render_csv(matches: list[Match], timezone_name: str) -> str:
    """Render selected records as CSV with explicit blank missing values."""
    output = io.StringIO(newline="")
    columns = [
        "event_id",
        "home_team",
        "away_team",
        "home_score",
        "away_score",
        "score_available",
        "status",
        "kickoff_utc",
        "kickoff_local",
        "venue",
    ]
    writer = csv.DictWriter(output, fieldnames=columns)
    writer.writeheader()
    for match in matches:
        row = match.to_dict(timezone_name)
        writer.writerow(
            {column: "" if row.get(column) is None else row[column] for column in columns}
        )
    return output.getvalue()


def render_json(matches: list[Match], timezone_name: str) -> str:
    """Render selected records as UTF-8-friendly JSON."""
    return json.dumps(
        [match.to_dict(timezone_name) for match in matches],
        ensure_ascii=False,
        indent=2,
    )


def write_report_atomic(config: AppConfig, content: str) -> Path:
    """Atomically replace the configured report file within the project root.

    Args:
        config: Validated application config.
        content: Complete report text.

    Returns:
        Resolved report path, which is not exposed by the web API.

    Raises:
        OSError: If the report directory or file cannot be written.
    """
    destination = safe_project_path(config.project_root, config.output_file)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=destination.parent,
            prefix=".football-report-",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary.write(content)
            temporary.flush()
            os.fsync(temporary.fileno())
            temporary_path = Path(temporary.name)
        temporary_path.replace(destination)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()
    return destination


def export_filename(format_name: str, league: str) -> str:
    """Return a safe fixed-name export for the supported formats."""
    extension = {"txt": "txt", "csv": "csv", "json": "json"}[format_name]
    return f"football-matches-{league}.{extension}"
