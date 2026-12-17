"""ESPN parsing, request, retry, and upstream failure tests."""

from __future__ import annotations

from datetime import UTC

import pytest
import requests

from football_monitor.config import load_config
from football_monitor.espn import (
    ESPNError,
    fetch_league_catalog,
    fetch_scoreboard,
    parse_scoreboard,
)


def payload():
    """Build a compact mocked ESPN response with competitors out of array order."""
    return {
        "events": [
            {
                "id": "42",
                "date": "2026-12-17T19:00:00Z",
                "status": {
                    "type": {
                        "name": "STATUS_FINAL",
                        "state": "post",
                        "completed": True,
                        "description": "Final",
                    }
                },
                "competitions": [
                    {
                        "competitors": [
                            {"homeAway": "away", "team": {"displayName": "Rangers"}, "score": "1"},
                            {"homeAway": "home", "team": {"displayName": "Celtic"}, "score": "2"},
                        ],
                        "venue": {"fullName": "Park"},
                    }
                ],
            }
        ]
    }


class Response:
    """Minimal requests-compatible test response."""

    def __init__(self, status_code=200, body=None):
        self.status_code = status_code
        self.body = body

    def json(self):
        if isinstance(self.body, Exception):
            raise self.body
        return self.body


def test_parse_uses_home_away_and_counts_missing_scores():
    matches, missing = parse_scoreboard(payload())
    assert (matches[0].home_team, matches[0].away_team) == ("Celtic", "Rangers")
    assert matches[0].home_score == "2"
    assert matches[0].completed
    assert missing["score"] == 0
    no_scores = payload()
    del no_scores["events"][0]["competitions"][0]["competitors"][0]["score"]
    del no_scores["events"][0]["competitions"][0]["competitors"][1]["score"]
    parsed, counts = parse_scoreboard(no_scores)
    assert parsed[0].home_score is None and parsed[0].away_score is None
    assert counts["score"] == 1


def test_scheduled_zero_placeholders_are_not_reported_as_a_score():
    fixture = payload()
    fixture["events"][0]["status"]["type"] = {
        "name": "STATUS_SCHEDULED",
        "state": "pre",
        "completed": False,
        "description": "Scheduled",
    }
    fixture["events"][0]["competitions"][0]["competitors"][0]["score"] = "0"
    fixture["events"][0]["competitions"][0]["competitors"][1]["score"] = "0"
    matches, missing = parse_scoreboard(fixture)
    assert matches[0].scheduled
    assert matches[0].home_score is None
    assert matches[0].away_score is None
    assert missing["score"] == 0


def test_unexpected_api_shapes_fail():
    for bad in ([], {}, {"events": [None]}, {"events": [{"competitions": []}]}):
        with pytest.raises(ESPNError):
            parse_scoreboard(bad)


def test_fetch_uses_fixed_https_endpoint_and_date(monkeypatch, make_config):
    calls = []

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        return Response(body=payload())

    monkeypatch.setattr("football_monitor.espn.requests.get", fake_get)
    config = load_config(make_config())
    matches, _, fetched_at = fetch_scoreboard("sco.1", config.settings, "2026-12-17")
    assert len(matches) == 1
    assert fetched_at.tzinfo == UTC
    assert calls[0][0] == "https://site.api.espn.com/apis/site/v2/sports/soccer/sco.1/scoreboard"
    assert calls[0][1]["params"] == {"dates": "20261217"}
    assert calls[0][1]["timeout"] == 1


def test_league_catalog_uses_fixed_host_and_validates_references(monkeypatch, make_config):
    calls = []

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        return Response(
            body={
                "count": 3,
                "items": [
                    {
                        "$ref": (
                            "http://sports.core.api.espn.com/v2/sports/soccer/leagues/eng.1?lang=en"
                        )
                    },
                    {
                        "$ref": (
                            "http://sports.core.api.espn.com/v2/sports/soccer/"
                            "leagues/uefa.champions?lang=en"
                        )
                    },
                    {"$ref": "https://evil.invalid/v2/leagues/secret.1"},
                ],
            }
        )

    monkeypatch.setattr("football_monitor.espn.requests.get", fake_get)
    config = load_config(make_config())
    leagues, _ = fetch_league_catalog(config.settings)
    assert {league["code"] for league in leagues} == {"eng.1", "uefa.champions"}
    assert next(league for league in leagues if league["code"] == "eng.1")["name"] == (
        "English Premier League"
    )
    assert calls[0][0] == "https://sports.core.api.espn.com/v2/sports/soccer/leagues"
    assert calls[0][1]["params"]["limit"] == "500"


def test_league_catalog_rejects_malformed_response(monkeypatch, make_config):
    monkeypatch.setattr(
        "football_monitor.espn.requests.get",
        lambda *args, **kwargs: Response(body={"items": "invalid"}),
    )
    config = load_config(make_config())
    with pytest.raises(ESPNError, match="catalogue structure"):
        fetch_league_catalog(config.settings)


def test_fetch_retries_transient_http_once(monkeypatch, make_config):
    attempts = iter([Response(503), Response(body={"events": []})])
    monkeypatch.setattr(
        "football_monitor.espn.requests.get", lambda *args, **kwargs: next(attempts)
    )
    monkeypatch.setattr("football_monitor.espn.time.sleep", lambda _: None)
    config = load_config(make_config(settings={"max_retries": 1}))
    matches, _, _ = fetch_scoreboard("eng.1", config.settings)
    assert matches == []


@pytest.mark.parametrize(
    "response",
    [Response(404), Response(200, ValueError("invalid json"))],
)
def test_fetch_http_and_json_failures_are_safe(monkeypatch, make_config, response):
    monkeypatch.setattr("football_monitor.espn.requests.get", lambda *args, **kwargs: response)
    config = load_config(make_config())
    with pytest.raises(ESPNError):
        fetch_scoreboard("sco.1", config.settings)


def test_fetch_timeout_retries_then_reports_safe_message(monkeypatch, make_config):
    def timeout(*args, **kwargs):
        raise requests.Timeout("private detail")

    monkeypatch.setattr("football_monitor.espn.requests.get", timeout)
    monkeypatch.setattr("football_monitor.espn.time.sleep", lambda _: None)
    config = load_config(make_config(settings={"max_retries": 1}))
    with pytest.raises(ESPNError, match="timed out") as error:
        fetch_scoreboard("sco.1", config.settings)
    assert "private detail" not in str(error.value)
