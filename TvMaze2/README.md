# Afterglow

Afterglow is a responsive TV discovery app powered by the public TVMaze API. Search by show title, browse the catalog, filter by genre and rating, sort results, and keep a local watchlist.

## Run locally

The Python server is required for browser diagnostics to be written to disk. From the `TvMaze2` directory, create an isolated environment, install development tools, and start the app:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe .\run.py
```

Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/). The server binds to loopback only. Stop it with **Ctrl+C**. Runtime code uses only the Python standard library; the optional development install provides pytest and Ruff. Internet access is required for TVMaze data and posters.

## Project layout

- `index.html`, `styles.css`, and `app.js` implement the user interface and discovery behavior.
- `config/config.json` contains runtime and logging settings; `src/afterglow/config.py` and `config.js` load and validate them.
- `src/afterglow/logging_config.py` configures structured console and rotating-file logging.
- `src/afterglow/server.py` serves the site and accepts validated, same-origin browser log events.
- `logger.js` sends privacy-safe diagnostics to the local logging endpoint and, when enabled, the browser console.
- `run.py` starts the local server; `tests/` contains Python and browser-based checks.

## Features

- Live title search with keyboard form submission and a short input debounce.
- Catalog browsing with additional pages loaded only when requested.
- Genre and minimum-rating filters, popular genre shortcuts, and featured/rating/alphabetical sorting.
- Local favorites watchlist with cross-tab refresh and a saved-only view.
- Show detail dialog with summary, rating, genres, status, network/platform, and a safe link to TVMaze.
- Theme switcher, responsive layouts, reduced-motion support, keyboard navigation, and screen-reader status announcements.
- Structured logs for external requests, including UTC timestamp, severity, operation, outcome, duration, correlation ID, and sanitized error category.

## Configuration

The Python server loads and validates [`config/config.json`](./config/config.json) before starting. The browser also reads this file for API, timeout, storage, theme, and logging settings. Invalid values stop server startup with a clear error; missing optional values use safe defaults.

| Setting | Type | Default | Effect |
| --- | --- | --- | --- |
| `application.name` | string | `Afterglow` | Application name. |
| `application.environment` | string | `development` | Deployment label for operators. |
| `application.debug` | boolean | `false` | Debug flag; verbose debugging is not enabled. |
| `logging.level` | string | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL`; filters console and file records. |
| `logging.console_enabled` | boolean | `true` | Enables server console logging. |
| `logging.file` | relative `.log` path | `logs/application.log` | File destination, resolved inside the project directory. |
| `logging.file_enabled` | boolean | `true` | Enables Python rotating-file logging. |
| `logging.max_bytes` | positive integer | `10485760` | Rotation threshold (10 MiB). |
| `logging.backup_count` | nonnegative integer | `5` | Number of rotated files retained. |
| `server.host` | loopback IPv4 | `127.0.0.1` | Bind address; non-loopback hosts are rejected. |
| `server.port` | integer, 1–65535 | `8000` | Local server port. |
| `settings.api_base_url` | HTTPS URL | `https://api.tvmaze.com` | TVMaze API origin; other hosts and paths are rejected. |
| `settings.request_timeout_seconds` | integer, 1–60 | `12` | Timeout for each TVMaze request. |
| `settings.favorites_storage_key` | string | `afterglow-saved-shows-v1` | Browser storage key for favorites. |
| `settings.theme_storage_key` | string | `afterglow-theme-v1` | Browser storage key for the theme. |
| `settings.default_theme` | `dark` or `light` | `dark` | Theme used when no saved preference exists. |

Precedence is environment variables > JSON configuration > built-in defaults. Supported overrides are `AFTERGLOW_PORT`, `AFTERGLOW_LOG_LEVEL`, `AFTERGLOW_LOG_FILE`, `AFTERGLOW_LOG_MAX_BYTES`, and `AFTERGLOW_LOG_BACKUP_COUNT`. See [`.env.example`](./.env.example) for safe sample values. The server host remains loopback-only.

## Logging

The Python standard-library logger creates `logs/application.log` when the server starts. It uses `RotatingFileHandler` with the configured severity, size, and retention. Entries are JSON lines with a UTC timestamp, severity, module, operation, outcome, duration, correlation ID, and sanitized error category.

`logger.js` sends allowlisted browser diagnostics to the same-origin `/api/logs` endpoint. The server validates event shape and size, rejects cross-origin posts, and does not persist raw payloads, search terms, show titles, full URLs, or credentials. Browser-console logging is separately controlled by `logging.console_enabled`. If the log directory cannot be created or written, startup stops with an explicit error rather than silently omitting the log file.

## Data and privacy

The page calls TVMaze's public API directly from the browser. Favorites and theme preference are stored in this browser's `localStorage`; they are not sent to TVMaze and do not sync across devices. Search terms are sent to TVMaze for searching, but are not sent to the local logging service. Logs contain operational metadata only.

TVMaze determines show descriptions, genres, ratings, images, and availability. Catalog filters apply to catalog pages already loaded; select **Explore more shows** to expand the available catalog before filtering further.

## Error behavior and troubleshooting

Network timeouts, API errors, malformed responses, browser storage failures, and configuration errors are shown with a safe next step. Diagnostics use `VALIDATION_ERROR`, `AUTHORIZATION_ERROR`, `NOT_FOUND`, `TIMEOUT`, `DEPENDENCY_ERROR`, and `UNEXPECTED_ERROR`.

- If configuration fails, confirm `config/config.json` is valid and values meet their documented ranges.
- If logging setup fails, check that the project directory is writable and `logging.file` is a relative `.log` path inside it.
- If file logging is unavailable, confirm the app was started with `python .\run.py`, not `python -m http.server`.
- If the default port is busy, set `AFTERGLOW_PORT` to another available port and open that port in the browser.
- If shows do not load, verify internet access to TVMaze and use the on-page retry control.
- If favorites or theme changes do not persist, check browser privacy settings for `localStorage`.
- To inspect diagnostics, open `logs/application.log` or the server console.

## Testing and quality checks

Run Python tests and quality checks from the `TvMaze2` directory:

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .
```

The browser configuration/logger checks are available at [http://127.0.0.1:8000/tests/config.test.html](http://127.0.0.1:8000/tests/config.test.html) while the server is running.

## Attribution

Show information, images, and ratings are provided by [TVMaze](https://www.tvmaze.com). See [TVMaze's terms of use](https://www.tvmaze.com/terms-of-use).
