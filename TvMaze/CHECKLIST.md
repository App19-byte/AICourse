# TVMaze check checklist

When asked to run the TVMaze checks, use [`run_checks.py`](./run_checks.py) and verify each item below. It uses Python's standard `logging` library. This file is the reference for which checks to run.

## Checks

| Check | Pass criteria |
|---|---|
| Configuration file exists | `config.json` exists, parses, and contains an API root. |
| API returned data | The configured TVMaze API responds with a non-empty list for the search term. |
| Results match the search term | At least one returned show name contains the search term, ignoring letter case. |
| Results meet the rating threshold | At least one matching result has a numeric rating greater than or equal to the threshold. |
| Output file is created | `check-output.json` is written with the run details and qualifying results. |
| Power Automate flow triggered | The HTTP-trigger flow accepts the results using the locally configured `TVMAZE_POWER_AUTOMATE_URL`. If the URL is not configured, report this check as `BLOCKED`, not passed. |

## Defaults and output

- Search term: `Breaking Bad`
- Minimum rating: `8` (valid range: 0–10)
- Logging level: `20` (`INFO`) by default. Override with `--logging-level` using standard levels `10` (DEBUG), `20` (INFO), `30` (WARNING), `40` (ERROR), or `50` (CRITICAL).
- Override search defaults with `--search-term` and `--rating-threshold` when running the script.
- Each run creates a `logs/check-log-YYYY-MM-DD_HH-mm-ss-fff.log` file containing the timestamp, inputs, and status/details for every check, then removes the oldest logs so only the two newest remain in `logs/`.
- The log records INFO check progress, WARNING states such as an unconfigured flow, ERROR external request failures, and CRITICAL configuration or output failures. External request logs include the service host, response status, and duration; the Power Automate URL/token is never logged.
- Do not commit the Power Automate trigger URL; configure it in the local `TVMAZE_POWER_AUTOMATE_URL` environment variable.

Run from the workspace root:

```powershell
python .\TvMaze\run_checks.py
```
