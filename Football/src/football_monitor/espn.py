"""ESPN scoreboard retrieval and defensive event parsing."""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

import requests

from football_monitor.config import RuntimeSettings, is_valid_league_code
from football_monitor.models import Match

LOGGER = logging.getLogger("football_monitor")
ESPN_SCOREBOARD_URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/scoreboard"
ESPN_LEAGUES_URL = "https://sports.core.api.espn.com/v2/sports/soccer/leagues"
TRANSIENT_HTTP_STATUS = {429, 500, 502, 503, 504}
LEAGUE_NAME_OVERRIDES = {
    "eng.1": "English Premier League",
    "eng.2": "English Championship",
    "eng.3": "English League One",
    "eng.4": "English League Two",
    "eng.fa": "English FA Cup",
    "eng.league_cup": "English League Cup",
    "esp.1": "Spanish La Liga",
    "esp.copa_del_rey": "Spanish Copa del Rey",
    "fra.1": "French Ligue 1",
    "ger.1": "German Bundesliga",
    "ita.1": "Italian Serie A",
    "ned.1": "Dutch Eredivisie",
    "sco.1": "Scottish Premiership",
    "usa.1": "US Major League Soccer",
    "usa.nwsl": "National Women's Soccer League",
    "uefa.champions": "UEFA Champions League",
    "uefa.europa": "UEFA Europa League",
    "uefa.europa.conf": "UEFA Conference League",
    "uefa.wchampions": "UEFA Women's Champions League",
    "fifa.world": "FIFA World Cup",
    "fifa.wwc": "FIFA Women's World Cup",
    "conmebol.libertadores": "Copa Libertadores",
    "concacaf.champions": "CONCACAF Champions Cup",
}
LEAGUE_REGION_NAMES = {
    "arg": "Argentina",
    "aus": "Australia",
    "aut": "Austria",
    "bel": "Belgium",
    "bra": "Brazil",
    "can": "Canada",
    "chn": "China",
    "col": "Colombia",
    "crc": "Costa Rica",
    "cro": "Croatia",
    "cze": "Czechia",
    "den": "Denmark",
    "egy": "Egypt",
    "eng": "England",
    "esp": "Spain",
    "fin": "Finland",
    "fra": "France",
    "ger": "Germany",
    "gre": "Greece",
    "hun": "Hungary",
    "irl": "Ireland",
    "isl": "Iceland",
    "ita": "Italy",
    "jpn": "Japan",
    "ksa": "Saudi Arabia",
    "mex": "Mexico",
    "ned": "Netherlands",
    "nor": "Norway",
    "par": "Paraguay",
    "per": "Peru",
    "pol": "Poland",
    "por": "Portugal",
    "qat": "Qatar",
    "rou": "Romania",
    "rsa": "South Africa",
    "sco": "Scotland",
    "srb": "Serbia",
    "swe": "Sweden",
    "swi": "Switzerland",
    "tha": "Thailand",
    "tur": "Turkey",
    "uae": "United Arab Emirates",
    "ukr": "Ukraine",
    "uru": "Uruguay",
    "usa": "United States",
    "wal": "Wales",
}
GLOBAL_ORGANIZATIONS = {
    "afc": "AFC",
    "caf": "CAF",
    "concacaf": "CONCACAF",
    "conmebol": "CONMEBOL",
    "fifa": "FIFA",
    "ofc": "OFC",
    "uefa": "UEFA",
}


class ESPNError(RuntimeError):
    """Raised when the scoreboard is unavailable or cannot be parsed safely."""


def _text(value: Any) -> str | None:
    """Return a trimmed string for an optional ESPN field."""
    return value.strip() if isinstance(value, str) and value.strip() else None


def _score(value: Any) -> str | None:
    """Preserve a supplied score as text without defaulting missing values to zero."""
    if isinstance(value, (str, int, float)) and not isinstance(value, bool):
        score = str(value).strip()
        if score and score.isdecimal():
            return score
    return None


def _kickoff(value: Any) -> datetime | None:
    """Parse ESPN's ISO kickoff timestamp into an aware UTC datetime."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


def _status_details(event: dict[str, Any]) -> tuple[str, str, bool, bool]:
    """Extract status text and conservative completed/scheduled classifications."""
    status = event.get("status")
    status = status if isinstance(status, dict) else {}
    status_type = status.get("type")
    status_type = status_type if isinstance(status_type, dict) else {}
    code = str(status_type.get("name") or status_type.get("id") or "").upper()
    state = str(status_type.get("state") or "").lower()
    label = _text(status_type.get("shortDetail")) or _text(status_type.get("description"))
    label = (
        label
        or _text(status.get("displayClock"))
        or _text(status.get("name"))
        or "Status unavailable"
    )
    combined = f"{code} {label}".casefold()
    excluded = any(term in combined for term in ("postpon", "cancel", "abandon", "suspend"))
    completed = not excluded and (
        status_type.get("completed") is True
        or state == "post"
        or any(
            term in code.casefold()
            for term in ("final", "full_time", "after_extra_time", "after_penalties")
        )
    )
    scheduled = not excluded and not completed and (state == "pre" or code == "STATUS_SCHEDULED")
    return label, code, completed, scheduled


def parse_scoreboard(payload: Any) -> tuple[list[Match], dict[str, int]]:
    """Validate an ESPN scoreboard and extract matches using homeAway labels.

    Args:
        payload: Decoded JSON response from ESPN.

    Returns:
        Extracted matches and counts of fields that ESPN omitted.

    Raises:
        ESPNError: If the response does not have a usable scoreboard structure.
    """
    if not isinstance(payload, dict) or not isinstance(payload.get("events"), list):
        raise ESPNError("ESPN returned an unexpected scoreboard structure.")

    matches: list[Match] = []
    missing = {"kickoff": 0, "home_team": 0, "away_team": 0, "score": 0, "status": 0}
    for event in payload["events"]:
        if not isinstance(event, dict):
            raise ESPNError("ESPN returned an invalid match event.")
        competitions = event.get("competitions")
        competition = competitions[0] if isinstance(competitions, list) and competitions else {}
        if not isinstance(competition, dict):
            raise ESPNError("ESPN returned an invalid competition record.")
        competitors = competition.get("competitors")
        if not isinstance(competitors, list):
            raise ESPNError("ESPN match event is missing competitor data.")
        home: dict[str, Any] | None = None
        away: dict[str, Any] | None = None
        for competitor in competitors:
            if not isinstance(competitor, dict):
                continue
            if competitor.get("homeAway") == "home":
                home = competitor
            elif competitor.get("homeAway") == "away":
                away = competitor
        if home is None or away is None:
            raise ESPNError("ESPN match event does not identify both home and away teams.")
        home_data = home.get("team") if isinstance(home.get("team"), dict) else {}
        away_data = away.get("team") if isinstance(away.get("team"), dict) else {}
        home_team = _text(home_data.get("displayName")) or _text(home_data.get("name"))
        away_team = _text(away_data.get("displayName")) or _text(away_data.get("name"))
        kickoff = _kickoff(event.get("date"))
        status, status_code, completed, scheduled = _status_details(event)
        # ESPN can populate scheduled fixtures with placeholder 0-0 values.
        home_score = None if scheduled else _score(home.get("score"))
        away_score = None if scheduled else _score(away.get("score"))
        missing["kickoff"] += kickoff is None
        missing["home_team"] += home_team is None
        missing["away_team"] += away_team is None
        if not scheduled:
            missing["score"] += home_score is None or away_score is None
        missing["status"] += status == "Status unavailable"
        venue_info = competition.get("venue")
        venue = _text(venue_info.get("fullName")) if isinstance(venue_info, dict) else None
        matches.append(
            Match(
                event_id=str(event.get("id") or f"event-{len(matches) + 1}"),
                home_team=home_team,
                away_team=away_team,
                home_score=home_score,
                away_score=away_score,
                status=status,
                status_code=status_code,
                completed=completed,
                scheduled=scheduled,
                kickoff=kickoff,
                venue=venue,
            )
        )
    return matches, missing


def _request_json(
    url: str,
    settings: RuntimeSettings,
    params: dict[str, str] | None = None,
) -> tuple[Any, datetime]:
    """Request JSON from a fixed ESPN URL with configured bounded retries."""
    attempts = settings.max_retries + 1
    for attempt in range(attempts):
        try:
            response = requests.get(url, params=params, timeout=settings.timeout_seconds)
        except requests.Timeout as exc:
            if attempt + 1 < attempts:
                LOGGER.warning("category=TIMEOUT retry=%s/%s", attempt + 1, settings.max_retries)
                time.sleep(settings.retry_backoff_seconds * (2**attempt))
                continue
            raise ESPNError("ESPN request timed out. Check your connection and try again.") from exc
        except requests.RequestException as exc:
            if attempt + 1 < attempts:
                LOGGER.warning(
                    "category=DEPENDENCY_ERROR retry=%s/%s",
                    attempt + 1,
                    settings.max_retries,
                )
                time.sleep(settings.retry_backoff_seconds * (2**attempt))
                continue
            raise ESPNError(
                "Could not connect to ESPN. Check your connection and try again."
            ) from exc

        if response.status_code in TRANSIENT_HTTP_STATUS and attempt + 1 < attempts:
            LOGGER.warning(
                "category=DEPENDENCY_ERROR http_status=%s retry=%s/%s",
                response.status_code,
                attempt + 1,
                settings.max_retries,
            )
            time.sleep(settings.retry_backoff_seconds * (2**attempt))
            continue
        if not 200 <= response.status_code < 300:
            raise ESPNError(f"ESPN returned HTTP {response.status_code}. Try again later.")
        try:
            return response.json(), datetime.now(UTC)
        except (ValueError, requests.JSONDecodeError) as exc:
            raise ESPNError("ESPN returned invalid JSON. Try again later.") from exc
    raise ESPNError("ESPN request could not be completed. Try again later.")


def _league_name(code: str) -> str:
    """Create a readable catalogue label, with known names for major leagues."""
    if code in LEAGUE_NAME_OVERRIDES:
        return LEAGUE_NAME_OVERRIDES[code]
    parts = code.split(".")
    prefix = parts[0]
    region = LEAGUE_REGION_NAMES.get(prefix) or GLOBAL_ORGANIZATIONS.get(prefix)
    remainder = " ".join(part.replace("_", " ").title() for part in parts[1:])
    if region and remainder:
        return f"{region} · {remainder}"
    if region:
        return region
    return " · ".join(part.replace("_", " ").title() for part in parts)


def fetch_league_catalog(
    settings: RuntimeSettings,
) -> tuple[list[dict[str, str]], datetime]:
    """Fetch ESPN's soccer league index without following its returned links.

    Args:
        settings: Validated timeout and retry settings.

    Returns:
        League codes and readable labels, plus the UTC retrieval timestamp.

    Raises:
        ESPNError: If ESPN's league index is unavailable or malformed.
    """
    payload, fetched_at = _request_json(
        ESPN_LEAGUES_URL,
        settings,
        params={"limit": "500", "lang": "en", "region": "us"},
    )
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise ESPNError("ESPN returned an unexpected league catalogue structure.")

    leagues: dict[str, dict[str, str]] = {}
    for item in payload["items"]:
        if not isinstance(item, dict) or not isinstance(item.get("$ref"), str):
            continue
        reference = urlsplit(item["$ref"])
        if reference.hostname != "sports.core.api.espn.com" or not reference.path.startswith(
            "/v2/sports/soccer/leagues/"
        ):
            continue
        code = reference.path.rsplit("/", 1)[-1]
        if is_valid_league_code(code):
            leagues[code] = {"code": code, "name": _league_name(code)}
    if not leagues:
        raise ESPNError("ESPN's league catalogue contained no usable league codes.")
    result = sorted(
        leagues.values(), key=lambda league: (league["name"].casefold(), league["code"])
    )
    LOGGER.info("api_outcome=success operation=league_catalog leagues=%d", len(result))
    return result, fetched_at


def fetch_scoreboard(
    league: str,
    settings: RuntimeSettings,
    requested_date: str | None = None,
) -> tuple[list[Match], dict[str, int], datetime]:
    """Fetch one fixed-host ESPN scoreboard with bounded transient retries.

    Args:
        league: Validated ESPN soccer league code.
        settings: Validated timeout and retry settings.
        requested_date: Optional ISO date, translated to ESPN's YYYYMMDD query.

    Returns:
        Parsed matches, missing-field counts, and the UTC fetch timestamp.

    Raises:
        ESPNError: If retrieval, HTTP validation, JSON decoding, or parsing fails.
    """
    url = ESPN_SCOREBOARD_URL.format(league=league)
    params = {"dates": requested_date.replace("-", "")} if requested_date else None
    payload, fetched_at = _request_json(url, settings, params)
    matches, missing = parse_scoreboard(payload)
    LOGGER.info("api_outcome=success league=%s retrieved=%d", league, len(matches))
    return matches, missing, fetched_at
