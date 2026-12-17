"""Business-rule and exact-filter behavior tests."""

from __future__ import annotations

from datetime import UTC, datetime

from football_monitor.filters import MatchFilters, filter_matches


def filters(**values):
    defaults = {
        "team": "",
        "status": "all",
        "today_only": False,
        "timezone": "Europe/London",
    }
    return MatchFilters(**(defaults | values))


def test_br01_exact_case_insensitive_team_filter(sample_matches):
    selected, counts, explanations = filter_matches(sample_matches, filters(team=" cElTiC "))
    assert [match.event_id for match in selected] == ["1", "2"]
    assert counts["after_team"] == 2
    assert any(
        "Does not include team" in reason for item in explanations for reason in item["reasons"]
    )


def test_nonexistent_team_returns_no_matches(sample_matches):
    selected, counts, explanations = filter_matches(sample_matches, filters(team="Celtic FC"))
    assert selected == []
    assert counts["selected"] == 0
    assert len(explanations) == len(sample_matches)


def test_br02_completed_excludes_postponed_and_scheduled(sample_matches):
    selected, counts, _ = filter_matches(sample_matches, filters(status="completed"))
    assert [match.event_id for match in selected] == ["1", "4"]
    assert counts["after_status"] == 2


def test_br03_scheduled_excludes_live_cancelled_and_final(sample_matches):
    selected, counts, _ = filter_matches(sample_matches, filters(status="scheduled"))
    assert [match.event_id for match in selected] == ["2"]
    assert counts["after_status"] == 1


def test_br04_local_today_date_boundary(sample_matches):
    now = datetime(2026, 12, 17, 0, 30, tzinfo=UTC)
    selected, counts, _ = filter_matches(
        sample_matches, filters(today_only=True, timezone="America/Los_Angeles"), now=now
    )
    assert selected == []
    assert counts["after_today"] == 0
    selected, _, _ = filter_matches(
        sample_matches, filters(today_only=True, timezone="Europe/London"), now=now
    )
    assert [match.event_id for match in selected] == ["1", "2", "3"]


def test_br05_filters_are_anded_and_stage_counts_are_cumulative(sample_matches):
    selected, counts, _ = filter_matches(
        sample_matches,
        filters(team="Celtic", status="scheduled", today_only=True),
        now=datetime(2026, 12, 17, 12, 0, tzinfo=UTC),
    )
    assert [match.event_id for match in selected] == ["2"]
    assert [
        counts[key] for key in ("total", "after_team", "after_status", "after_today", "selected")
    ] == [4, 2, 1, 1, 1]


def test_br06_missing_score_and_kickoff_do_not_become_zero_or_today(sample_matches):
    selected, _, _ = filter_matches(sample_matches, filters(team="Aberdeen"))
    assert selected[0].home_score is None
    assert selected[0].kickoff is not None
    no_kickoff, _, _ = filter_matches(
        sample_matches,
        filters(today_only=True),
        now=datetime(2026, 12, 17, 12, 0, tzinfo=UTC),
    )
    assert all(match.kickoff is not None for match in no_kickoff)


def test_empty_team_includes_all_and_date_filter_is_additional(sample_matches):
    selected, counts, _ = filter_matches(sample_matches, filters())
    assert len(selected) == 4
    dated, dated_counts, _ = filter_matches(sample_matches, filters(match_date="2026-12-17"))
    assert [match.event_id for match in dated] == ["1", "2", "3"]
    assert dated_counts["after_date"] == 3
