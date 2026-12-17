# TVMaze check log

- Run time: 2026-12-16 11:06:52 UTC
- Search term: `Breaking Bad`
- Minimum rating: `8`

| Check | Result | Details |
|---|---|---|
| Configuration file exists | PASS | `config.json` was found and parsed successfully. |
| API returned data | PASS | TVMaze returned 8 search records. |
| Results match the search term | PASS | 2 result names contain `Breaking Bad`. |
| Results meet the rating threshold | PASS | 1 matching result has a rating of at least 8: *Breaking Bad* (9.2). |
| Output file is created | PASS | Created `check-output.json` with the qualifying results. |
| Power Automate flow triggered | BLOCKED | No Power Automate flow definition or trigger endpoint is configured in this workspace, and no matching runnable flow is available. The flow was not triggered. |

The API response was checked at `https://api.tvmaze.com/search/shows?q=Breaking%20Bad`. See `check-output.json` for the qualifying result.
