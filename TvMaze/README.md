# Whats on

Whats on is a lightweight, cinema-inspired TV-show finder built with HTML, CSS, and JavaScript. It uses the public [TVMaze API](https://www.tvmaze.com/api) to find shows, browse highly rated series, and display show details in a compact side panel.

## Project files

- [`index.html`](./index.html) contains the page structure.
- [`styles.css`](./styles.css) contains the theme and responsive layout.
- [`app.js`](./app.js) contains search, favourites, and show-detail behavior.
- [`config.json`](./config.json) contains the API, filter, and display settings.
- [`run_checks.py`](./run_checks.py) runs the checklist and writes Python standard-library logs.

## Features

- **Top-rated running shows:** A horizontal strip displays the configured number of highest-rated shows matching the configured running status.
- **Cinema-inspired polish:** Spotlight gradients, poster hover effects, gold focus states, and motion that respects reduced-motion preferences.
- **Title search:** Search for a show and select a result to open its details without losing the results list.
- **Independent filters:** Filter by genre, minimum rating, or both. With no title entered, choosing either filter starts a catalog browse automatically.
- **Paged filters:** Filter-only browsing displays matches from the configured TVMaze catalog page, then loads each next page when the user selects **More results**.
- **Personalized rating results:** When favourites are saved, rating-filter results prioritize shows sharing their genres, then sort by rating.
- **Show details:** View TVMaze rating, series status, channel or streaming platform, summary, main cast, and next episode when one is listed.
- **Recommendations:** Discover up to four shows selected by shared genres and TVMaze rating.
- **Favourites:** Save or remove a show directly from a search result or from its details panel. Open saved shows again from the collection.
- **Responsive layout:** Your collection is a vertical panel at the top left below the Whats on header, beside the search area on desktop. On smaller screens, it stacks above search.

## Configuration

Edit [`config.json`](./config.json) to change the TVMaze API root, catalog page, minimum delay between catalog-page requests, running status used for the top-rated list, favourite storage key, result limits, genre choices, and minimum-rating choices. The app loads and validates this file when it starts; configuration errors are shown in the search status.

## Data and limitations

- Filter-only browsing loads catalog pages on demand starting at the configured catalog page (page 0 by default). The top-rated list and recommendations use that same page.
- A show must have a numeric TVMaze rating to appear in the top-rated list or meet a minimum-rating filter.
- “Currently airing” means TVMaze marks the show's status as `Running`.
- TVMaze's public API does not provide review text. The app links to TVMaze rather than inventing or mislabeling reviews.
- Favourites are stored in the current browser with `localStorage`. They are not associated with an account and do not sync across browsers or devices.
- The app requires an internet connection to load TVMaze data. API or network errors are shown in the interface.

## Run locally

No package installation or build step is required. From this directory, start Python's built-in web server:

```powershell
python -m http.server 8000
```

Then open [http://localhost:8000](http://localhost:8000) in a browser.

## Run checklist checks

Use [`CHECKLIST.md`](./CHECKLIST.md) as the reference for which checks to run and their pass criteria.

From the workspace root, run:

```powershell
python .\TvMaze\run_checks.py
```

The runner searches TVMaze for `Breaking Bad` with a minimum rating of 8 by default and uses logging level 20 (`INFO`). Override these with `--search-term`, `--rating-threshold`, or `--logging-level`. Logs are written as `.log` files under `TvMaze/logs/`, include configuration, filtering, output, and external-connection events for TVMaze and the optional Power Automate flow, and retain only the two newest reports. The Power Automate check is marked blocked unless `TVMAZE_POWER_AUTOMATE_URL` is set in the local environment to an HTTP-trigger URL; the URL/token is not written to logs or source control. Browser-only interactions such as opening details and changing favourites are not captured by this checklist logger.

## Attribution

Show information and ratings are provided by [TVMaze](https://www.tvmaze.com). See [TVMaze's terms of use](https://www.tvmaze.com/terms-of-use).
