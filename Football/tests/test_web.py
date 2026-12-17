"""Flask endpoint, validation, same-origin, and export tests."""

from __future__ import annotations

from datetime import UTC, datetime

from football_monitor.models import Match


def scoreboard():
    """Return two real-shaped matches for route tests."""
    return [
        Match(
            "live-1",
            "Celtic",
            "Rangers",
            "2",
            "1",
            "Final",
            "STATUS_FINAL",
            True,
            False,
            datetime(2026, 12, 17, 19, 0, tzinfo=UTC),
        ),
        Match(
            "fixture-2",
            "Aberdeen",
            "Hearts",
            None,
            None,
            "Scheduled",
            "STATUS_SCHEDULED",
            False,
            True,
            datetime(2026, 12, 18, 19, 0, tzinfo=UTC),
        ),
    ]


def test_home_config_and_health_routes(test_app):
    app, client = test_app
    page = client.get("/")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert (
        'type="search" maxlength="100" placeholder="All teams" autocomplete="off" value=""' in html
    )
    assert 'name="status" value="all" checked' in html
    assert 'id="today-only" type="checkbox"' in html
    assert 'id="match-date" name="date" type="date">' in html
    config = client.get("/api/config").get_json()
    assert config["league"] == "sco.1"
    assert config["team_filter"] == "Celtic"
    assert "logging" not in config
    assert "project_root" not in str(config)
    assert client.get("/api/health").get_json()["status"] == "ok"


def test_league_catalog_route_returns_and_caches_all_available_codes(
    test_app, app_module, monkeypatch
):
    _, client = test_app
    calls = []

    def fake_catalog(settings):
        calls.append(settings.timeout_seconds)
        return [
            {"code": "eng.1", "name": "English Premier League"},
            {"code": "uefa.champions", "name": "UEFA Champions League"},
        ], datetime(2026, 12, 17, tzinfo=UTC)

    monkeypatch.setattr(app_module, "fetch_league_catalog", fake_catalog)
    first = client.get("/api/leagues")
    second = client.get("/api/leagues")
    assert first.status_code == 200
    assert first.get_json()["count"] == 2
    assert first.get_json()["cache_label"] == "Live catalogue"
    assert second.get_json()["cache_label"] == "Cached catalogue"
    assert len(calls) == 1


def test_league_catalog_failure_is_reported(test_app, app_module, monkeypatch):
    _, client = test_app
    monkeypatch.setattr(
        app_module,
        "fetch_league_catalog",
        lambda settings: (_ for _ in ()).throw(app_module.ESPNError("Catalogue unavailable.")),
    )
    response = client.get("/api/leagues")
    assert response.status_code == 502
    assert response.get_json()["error"] == "Catalogue unavailable."


def test_matches_route_filters_counts_trust_and_preview(test_app, app_module, monkeypatch):
    app, client = test_app
    monkeypatch.setattr(
        app_module,
        "fetch_scoreboard",
        lambda *args: (scoreboard(), {"score": 1}, datetime(2026, 12, 17, tzinfo=UTC)),
    )
    response = client.get(
        "/api/matches?league=eng.1&team=celtic&status=completed&today=false&timezone=Europe%2FLondon"
    )
    assert response.status_code == 200
    data = response.get_json()
    assert data["filtered_count"] == 1
    assert data["matches"][0]["home_team"] == "Celtic"
    assert data["counts"]["after_team"] == 1
    assert data["missing_fields"]["score"] == 1
    assert "Celtic" in data["preview"]
    assert data["cache_label"] == "Live response"
    assert (
        client.get(
            "/api/matches?refresh=0&league=eng.1&team=Celtic&status=completed"
            "&today=false&timezone=Europe%2FLondon"
        ).get_json()["cache_label"]
        == "Cached response"
    )


def test_empty_team_query_removes_configured_team_filter(test_app, app_module, monkeypatch):
    _, client = test_app
    monkeypatch.setattr(
        app_module,
        "fetch_scoreboard",
        lambda *args: (scoreboard(), {}, datetime(2026, 12, 17, tzinfo=UTC)),
    )
    response = client.get("/api/matches?team=")
    assert response.status_code == 200
    data = response.get_json()
    assert data["filtered_count"] == 2
    assert data["counts"]["after_team"] == 2
    assert "team=all" in data["preview"]


def test_invalid_query_and_upstream_failure_are_safe(test_app, app_module, monkeypatch):
    _, client = test_app
    assert client.get("/api/matches?status=live").status_code == 400
    assert client.get("/api/matches?date=not-a-date").status_code == 400
    monkeypatch.setattr(
        app_module,
        "fetch_scoreboard",
        lambda *args: (_ for _ in ()).throw(app_module.ESPNError("ESPN request timed out.")),
    )
    response = client.get("/api/matches?refresh=1")
    assert response.status_code == 502
    assert "timed out" in response.get_json()["error"]
    assert "Traceback" not in response.get_data(as_text=True)
    assert client.get("/api/health").get_json()["latest_request_success"] is False


def test_report_rejects_cross_origin_and_exports_filtered_data(test_app, app_module, monkeypatch):
    _, client = test_app
    monkeypatch.setattr(
        app_module,
        "fetch_scoreboard",
        lambda *args: (scoreboard(), {}, datetime(2026, 12, 17, tzinfo=UTC)),
    )
    body = {"format": "csv", "filters": {"team": "Celtic", "status": "all"}}
    denied = client.post("/api/report", json=body, headers={"Origin": "https://other.invalid"})
    assert denied.status_code == 403
    response = client.post(
        "/api/report",
        json=body,
        headers={"Origin": "http://localhost"},
        base_url="http://localhost",
    )
    assert response.status_code == 200
    assert response.mimetype == "text/csv"
    content = response.get_data(as_text=True)
    assert "Celtic" in content and "Aberdeen" not in content


def test_txt_download_matches_visible_preview(test_app, app_module, monkeypatch):
    _, client = test_app
    fetched_at = datetime(2026, 12, 17, tzinfo=UTC)
    monkeypatch.setattr(
        app_module,
        "fetch_scoreboard",
        lambda *args: (scoreboard(), {}, fetched_at),
    )
    query = "/api/matches?team=Celtic&status=all&today=false&timezone=Europe%2FLondon"
    preview = client.get(query).get_json()["preview"]
    response = client.post(
        "/api/report",
        json={
            "format": "txt",
            "filters": {
                "team": "Celtic",
                "status": "all",
                "today": False,
                "timezone": "Europe/London",
            },
        },
        headers={"Origin": "http://localhost"},
        base_url="http://localhost",
    )
    assert response.status_code == 200
    assert response.get_data(as_text=True) == preview


def test_report_rejects_invalid_format_and_bad_body(test_app):
    _, client = test_app
    headers = {"Origin": "http://localhost"}
    assert client.post("/api/report", json={"format": "exe"}, headers=headers).status_code == 400
    assert client.post("/api/report", data="not json", headers=headers).status_code == 400
    bad_filter = client.post(
        "/api/report",
        json={"format": "txt", "filters": {"team": ["Celtic"]}},
        headers=headers,
    )
    assert bad_filter.status_code == 400
