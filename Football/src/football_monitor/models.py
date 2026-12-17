"""Typed match records shared by retrieval, filters, reports, and web routes."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class Match:
    """A scoreboard event without inferred scores or team assignments."""

    event_id: str
    home_team: str | None
    away_team: str | None
    home_score: str | None
    away_score: str | None
    status: str
    status_code: str
    completed: bool
    scheduled: bool
    kickoff: datetime | None
    venue: str | None = None

    def to_dict(self, timezone_name: str) -> dict[str, Any]:
        """Serialize a match and add its requested-local-time display fields."""
        result = asdict(self)
        result.pop("kickoff", None)
        if self.kickoff is None:
            result["kickoff_utc"] = None
            result["kickoff_local"] = None
            result["local_date"] = None
        else:
            from zoneinfo import ZoneInfo

            local = self.kickoff.astimezone(ZoneInfo(timezone_name))
            result["kickoff_utc"] = self.kickoff.isoformat()
            result["kickoff_local"] = local.strftime("%a %d %b, %H:%M %Z")
            result["local_date"] = local.date().isoformat()
        result["score_available"] = self.home_score is not None and self.away_score is not None
        return result
