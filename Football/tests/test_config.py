"""Configuration validation tests."""

from __future__ import annotations

import json

import pytest

from football_monitor.config import ConfigError, load_config, safe_project_path


def test_root_config_has_required_workshop_defaults():
    config = load_config("config.json")
    assert (config.league, config.team_filter, config.output_file) == (
        "sco.1",
        "Celtic",
        "football_report.txt",
    )
    assert config.status_filter == "all"
    assert config.today_only is False
    assert config.timezone == "Europe/London"


@pytest.mark.parametrize("league", ["sco.1", "eng.1"])
def test_scottish_and_english_league_codes_load(make_config, league):
    assert load_config(make_config(league=league)).league == league


def test_missing_and_malformed_config_are_actionable(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "missing.json")
    malformed = tmp_path / "config.json"
    malformed.write_text("{", encoding="utf-8")
    with pytest.raises(ConfigError, match="malformed JSON"):
        load_config(malformed)


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"league": "INVALID"}, "league"),
        ({"status_filter": "live"}, "status_filter"),
        ({"status_filter": []}, "status_filter"),
        ({"today_only": "yes"}, "today_only"),
        ({"timezone": "Mars/Olympus"}, "timezone"),
        ({"output_file": "../outside.txt"}, "inside"),
        ({"settings": {"max_retries": 99}}, "max_retries"),
    ],
)
def test_invalid_settings_are_rejected(make_config, override, message):
    with pytest.raises(ConfigError, match=message):
        load_config(make_config(**override))


def test_required_key_and_non_object_errors(make_config, tmp_path):
    config_path = make_config()
    data = json.loads(config_path.read_text(encoding="utf-8"))
    del data["team_filter"]
    config_path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ConfigError, match="team_filter"):
        load_config(config_path)
    config_path.write_text("[]", encoding="utf-8")
    with pytest.raises(ConfigError, match="JSON object"):
        load_config(config_path)


def test_safe_path_rejects_symlink_escape(tmp_path):
    root = tmp_path / "project"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    link = root / "linked"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("Symlink creation is unavailable on this Windows account.")
    with pytest.raises(ConfigError, match="inside"):
        safe_project_path(root, "linked/report.txt")
