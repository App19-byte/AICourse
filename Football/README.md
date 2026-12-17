# Football Match Intelligence Studio

A localhost-only football command centre with a responsive HTML5/CSS/vanilla-JavaScript interface and a standalone Python CLI. Both entry points reuse the same validated configuration, ESPN client, match parser, filter engine, report renderer, and logging setup.

## Requirements and setup

- Python 3.11 or newer
- Internet access for the live ESPN scoreboard (no API key)

From this directory:

```powershell
python -m pip install -e .
python football_monitor.py
python app.py
```

Open <http://127.0.0.1:5000> after starting the web server. The server binds to localhost and has debug mode disabled. Set `PORT` to a different local port if needed, for example `$env:PORT = "5050"` before `python app.py`. Run tests with `python -m pytest`; optional quality checks are `ruff check .` and `ruff format --check .`.

On Windows, after dependencies are installed, double-click `open_football_studio.bat` to start the local server and open the app in your default external browser. The launcher uses port 5000. A minimized server window remains open; close it when finished to stop the server. If the app is already running on port 5000, the launcher reuses it. `templates/index.html` is a Flask/Jinja template and cannot provide live data when opened directly as a `file://` page; the launcher starts the required local backend for it.

## Configuration

The required root file is `config.json`. It is parsed and validated at startup; a missing or malformed file causes an actionable error, not a silent fallback. Relative report and log paths must remain inside this project folder.

| Key | Type | Default | Effect |
|---|---|---|---|
| `league` | ESPN league code | `sco.1` | Scoreboard competition, e.g. `sco.1`, `eng.1`, `fra.1`, `ger.1`; code shape is validated, but ESPN determines availability. |
| `team_filter` | string | `Celtic` | Case-insensitive exact home/away team name; empty string selects all teams. |
| `output_file` | relative path | `football_report.txt` | CLI report destination; traversal and absolute paths are rejected. |
| `status_filter` | `all`, `completed`, `scheduled` | `all` | Match-status rule. Postponed, cancelled, and live events are not completed or scheduled. |
| `today_only` | boolean | `false` | Restrict to kickoff dates that are today in `timezone`. |
| `timezone` | IANA timezone | `Europe/London` | Local kickoff display and today-rule timezone. |
| `logging.level` | logging level | `INFO` | One of `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`. |
| `logging.file` | relative path | `automation.log` | Rotating log file destination. |
| `logging.console_enabled` / `file_enabled` | booleans | `true` | Enable console/file logging. |
| `logging.max_bytes` | positive integer | `10485760` | Rotation threshold in bytes. |
| `logging.backup_count` | non-negative integer | `5` | Number of rotated files to retain. |
| `settings.timeout_seconds` | positive number | `10` | Per-request timeout. |
| `settings.max_retries` | integer, 0–5 | `2` | Retries after transient network failures and HTTP 429/5xx responses. |
| `settings.retry_backoff_seconds` | non-negative number | `0.25` | Exponential retry delay base. |
| `settings.cache_ttl_seconds` | integer, 0–3600 | `300` | Web scoreboard cache lifetime; zero disables cache reuse. |

No environment overrides or secrets are used, so an `.env.example` is intentionally omitted.

## How data flows

The app requests `https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/scoreboard` with Python's `requests` library. ESPN returns JSON with an `events` array. The parser reads event kickoff/status plus competition `competitors`, assigning home/away only from each competitor's `homeAway` field. Missing scores stay unavailable; they are never represented as zero.

`football_monitor.py` loads and validates the root JSON configuration, initializes rotating standard-library logging, retrieves and parses the scoreboard, applies the same filters as the web service, and writes the text report atomically. The Flask app serves the Jinja template and static assets; browser JavaScript talks only to local `/api/` endpoints. Report downloads are generated from the same cached scoreboard snapshot and filters and cannot write to client-selected paths. Mutating report requests require a matching `Origin` header.

The UI includes the Match Storyline Explorer, explainable Rule Lab with staged counts/exclusions, Data Trust panel, factual Matchday Briefing, and TXT/CSV/JSON Report Center. Search uses exact team matching; sorting and local preference for light/dark mode are handled in the browser. The scoreboard date control queries ESPN's date parameter. A limited scoreboard response is not a full-season archive.
The competition selector loads ESPN's available soccer league codes from its Core API league index (`/api/leagues`) and caches that catalogue for the configured TTL. This can include leagues without an active scoreboard; ESPN's scoreboard availability is confirmed only when selected. The league index currently advertises hundreds of competitions and may change independently of this app.

### API routes

- `GET /api/health` — local app status and most recent ESPN request outcome.
- `GET /api/config` — safe filter defaults and non-secret settings; no filesystem paths.
- `GET /api/leagues` — cached league catalogue from ESPN; only fixed-host ESPN catalogue references are accepted.
- `GET /api/matches` — validated league/team/status/today/timezone/date filters, matches, counts, trust data, report preview.
- `POST /api/report` — same-origin JSON request containing `format` (`txt`, `csv`, or `json`) and optional filter values; returns an attachment, never writes a selected path.

## Business rules

- **BR-01:** exact normalized team-name match (case-insensitive); empty means all.
- **BR-02:** completed includes ESPN final/completed states only; cancelled/postponed/abandoned/suspended are excluded.
- **BR-03:** scheduled includes pre-game/scheduled states only; live, completed, cancelled, and postponed are excluded.
- **BR-04:** today's match uses kickoff date in the selected configured IANA timezone.
- **BR-05:** team, status, today, and optional requested-date filters combine with AND; stage counts and exclusion reasons are shown.
- **BR-06:** scores are displayed/exported only when both scores are present.
- **BR-07:** league/filter/report/log/network settings are configurable in `config.json` without editing Python.

## Inputs and outputs

- Inputs: `config.json` for CLI defaults; browser filter controls for interactive use.
- Outputs: `football_report.txt` (successful CLI run), `automation.log` (runtime rotating log), and browser downloads in TXT, CSV, or JSON.
- Tests and evidence: `tests/` and `test_results.txt`.

## Limitations and troubleshooting

- ESPN's public endpoint is undocumented and can change, rate-limit, return incomplete data, or be unavailable. Retries are bounded; errors are presented without stack traces or response payloads.
- A syntactically valid ESPN league code may not be a supported competition. Such codes can return an HTTP/API failure.
- `today_only` and user dates use the match kickoff converted into the selected timezone. Events without kickoff cannot satisfy those date filters.
- Date grouping and sample summaries use only the matches in the returned scoreboard window.
- If setup fails, verify Python 3.11+, install dependencies using `python -m pip install -e .`, and check that `config.json` contains valid values.
- If the CLI cannot create the report or rotating log, check project-folder permissions and that `output_file` / `logging.file` are safe relative paths.
- If the UI cannot retrieve data, check network access to ESPN and inspect `automation.log`; use the Refresh button to retry.
- If the Windows launcher reports missing dependencies, install them once with `python -m pip install -e .`, then double-click the launcher again.

A more specific implementation prompt improves reliability by naming exact files, filter semantics, trust/error requirements, security boundaries, and measurable tests rather than leaving those decisions implicit.

## Scope status

Implemented: the complete Tier 1 browser experience, shared CLI/web data path, same-origin report downloads, configurable response cache, and score/status summary counts. Deferred: side-by-side team comparison, simultaneous multi-league fan-out, locally stored favourites, charts, printable briefing, `.ics` fixtures, scheduled auto-refresh, anomaly flags, and local reminders. These are intentionally omitted rather than presented as working controls; no demo fixtures are included.
