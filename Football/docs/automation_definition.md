# Automation Definition Worksheet

## Purpose

Football Match Monitor retrieves a limited scoreboard window from ESPN, applies user-configured match rules, and produces a text report. Football Match Intelligence Studio presents the same data and rules in a local browser application.

## Inputs

| Input | Source | Validation |
|---|---|---|
| League | `config.json` or browser selector | ESPN soccer-code pattern `aaa.N`; actual availability is confirmed by the upstream request. |
| Team filter | `config.json` or search control | String up to 100 characters in the web interface; exact normalized team name, empty means all. |
| Status filter | Config or status selector | `all`, `completed`, or `scheduled`. |
| Today-only and timezone | Config or form controls | Boolean and valid IANA timezone. |
| Optional match date | Browser date control | Real ISO `YYYY-MM-DD`; passed to ESPN as `dates=YYYYMMDD`. |
| Output file | `config.json` | Non-empty relative path contained within the project folder. |
| ESPN response | Fixed HTTPS scoreboard host | JSON object with an `events` array and identifiable home/away competitors. Missing optional fields are counted and surfaced. |

## Processing

1. Load and validate `config.json`; reject missing required settings, malformed JSON, unsafe paths, unknown timezones, and invalid values before making an API request.
2. Configure standard Python logging with UTC timestamps and a rotating file handler when enabled.
3. Request ESPN's fixed scoreboard URL using `requests`, configured timeout, and bounded retries for transient network/HTTP failures.
4. Validate the response and parse each event, using `homeAway` rather than competitor ordering. Preserve score absence as unavailable.
5. Apply exact team, status, today-in-timezone, and optional date rules with AND semantics. Build stage counts and exclusion reasons from the same filter outcome.
6. Render a factual report/briefing, freshness and missing-field metadata, then either atomically write the configured CLI report or return a download from Flask.
7. Cache web responses for the configured TTL to make the visible list and report exports refer to the same scoreboard response.

The web competition selector separately loads ESPN's public soccer league index via `/api/leagues`; catalogue links are parsed as identifiers only, and the browser never fetches ESPN directly. A league listed in the index may not currently return a scoreboard.

## Outputs

- `football_report.txt`: readable CLI report, only after a successful live response.
- `automation.log`: rotating runtime log of startup, league, API outcome, counts, report result, errors, and shutdown.
- Web page at `http://127.0.0.1:5000`: mission controls, match timeline, Rule Lab, Data Trust, briefing, report preview, and downloads.
- Browser exports: TXT, CSV, and JSON, generated from the same filtered response. Browser requests do not choose filesystem paths.
- `test_results.txt`: executed automated/lint/live-check outcomes and evidence.

## Business rules

- **BR-01 — Team:** case-insensitive exact team-name matching; empty selects all.
- **BR-02 — Completed:** only ESPN completion/final states qualify; cancelled or postponed events do not.
- **BR-03 — Scheduled:** only pre-game/scheduled events qualify; live, final, cancelled, and postponed events do not.
- **BR-04 — Today:** compare kickoff date with the current date in the configured timezone.
- **BR-05 — Combined:** all enabled filters are ANDed; zero matches is a successful, explicit empty report.
- **BR-06 — Scores:** report scores only when ESPN provides both values; never infer zero.
- **BR-07 — Configuration:** business filters and runtime settings are controlled via JSON, not code edits.

## Scope and safeguards

The ESPN scoreboard is a limited response, not a full-season results database. The web server binds to localhost, fetches ESPN only server-side, exposes no local paths, requires same-origin `Origin` for report POSTs, validates parameters, and uses a fixed upstream hostname. No synthetic fixtures are mixed into live data or evidence.
