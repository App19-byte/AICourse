// Load settings first so the UI and API requests share one configuration source.
const searchMessage = document.getElementById("search-message");

/** Load and validate the settings shared by the search and show-detail features. */
async function loadAppConfig() {
  const response = await fetch("./config.json");
  if (!response.ok) {
    throw new Error(`Could not load config.json (${response.status}).`);
  }

  const config = await response.json();
  const positiveInteger = value => Number.isInteger(value) && value > 0;
  const valid =
    config &&
    typeof config === "object" &&
    !Array.isArray(config) &&
    typeof config.apiRoot === "string" &&
    config.apiRoot.trim() &&
    Number.isInteger(config.catalogPage) &&
    config.catalogPage >= 0 &&
    Number.isInteger(config.catalogPageDelayMs) &&
    config.catalogPageDelayMs >= 500 &&
    typeof config.runningStatus === "string" &&
    config.runningStatus.trim() &&
    typeof config.favoritesStorageKey === "string" &&
    config.favoritesStorageKey.trim() &&
    positiveInteger(config.topRatedLimit) &&
    positiveInteger(config.recommendationLimit) &&
    positiveInteger(config.castLimit) &&
    positiveInteger(config.showOptionGenreLimit) &&
    config.filters &&
    Array.isArray(config.filters.genres) &&
    config.filters.genres.every(genre => typeof genre === "string" && genre.trim()) &&
    Array.isArray(config.filters.minimumRatings) &&
    config.filters.minimumRatings.every(rating =>
      Number.isFinite(rating) && rating >= 0 && rating <= 10
    );
  if (!valid) {
    throw new Error("config.json contains invalid app settings.");
  }

  const apiUrl = new URL(config.apiRoot);
  if (!["http:", "https:"].includes(apiUrl.protocol)) {
    throw new Error("config.json apiRoot must use HTTP or HTTPS.");
  }
  config.apiRoot = config.apiRoot.replace(/\/+$/, "");
  return config;
}

let APP_CONFIG;
try {
  APP_CONFIG = await loadAppConfig();
} catch (error) {
  searchMessage.textContent = `App configuration could not be loaded. ${error.message}`;
  searchMessage.dataset.kind = "error";
  console.error("Could not initialize the TVMaze app configuration.", error);
  throw error;
}

// Cache the page controls and state used by the event handlers below.
const API_ROOT = APP_CONFIG.apiRoot;
const searchForm = document.getElementById("search-form");
const searchInput = document.getElementById("search-input");
const searchButton = document.getElementById("search-button");
const searchResults = document.getElementById("search-results");
const genreFilter = document.getElementById("genre-filter");
const ratingFilter = document.getElementById("rating-filter");
const showDetails = document.getElementById("show-details");
const closeDetailsButton = document.getElementById("close-details");
const favoriteToggle = document.getElementById("favorite-toggle");
const favoriteCount = document.getElementById("favorites-count");
const favoriteEmpty = document.getElementById("favorites-empty");
const favoriteList = document.getElementById("favorites-list");
const favoriteFeedback = document.getElementById("favorites-feedback");
const topRatedList = document.getElementById("top-rated-list");
const showCast = document.getElementById("show-cast");
document.getElementById("running-status-label").textContent =
  APP_CONFIG.runningStatus.toLowerCase();
const FAVORITES_KEY = APP_CONFIG.favoritesStorageKey;
const TOP_RATED_LIMIT = APP_CONFIG.topRatedLimit;
let activeSelection = 0;
let showCatalogRequest;
let nextCatalogPage = APP_CONFIG.catalogPage;
let loadedCatalogPageCount = 0;
let selectedShow = null;
let favorites = [];
let currentSearchMatches = [];
let currentSearchMode = "title";
let favoriteStorageError = "";
let hasMoreCatalogPages = false;
let catalogBrowseStarted = false;
let catalogPageLoading = false;

// TVMAZE API ERROR HANDLING: network, HTTP status, and JSON parsing failures.
/** Preserve HTTP status codes so pagination can recognize the catalog's end. */
class ApiHttpError extends Error {
  constructor(status, statusText) {
    super(`TVMaze API request failed (${status}${statusText ? ` ${statusText}` : ""}).`);
    this.name = "ApiHttpError";
    this.status = status;
  }
}

/** Fetch TVMaze JSON and distinguish network, HTTP, and response-format errors. */
async function fetchJson(url) {
  let response;
  try {
    response = await fetch(url);
  } catch (error) {
    const details = error instanceof Error ? error.message : "Unknown network error.";
    throw new Error(`Could not reach the TVMaze API. ${details}`);
  }

  if (!response.ok) {
    throw new ApiHttpError(response.status, response.statusText);
  }

  try {
    return await response.json();
  } catch (error) {
    const details = error instanceof Error ? error.message : "Unknown response error.";
    throw new Error(`TVMaze returned an unreadable JSON response. ${details}`);
  }
}

/** Create a text-only element so API values are never treated as markup. */
function createElement(tagName, className = "", text = "") {
  const element = document.createElement(tagName);
  if (className) element.className = className;
  if (text) element.textContent = text;
  return element;
}

/** Populate user-selectable filters from the external app configuration. */
function populateFilters() {
  genreFilter.append(...APP_CONFIG.filters.genres.map(genre => {
    const option = createElement("option", "", genre);
    option.value = genre;
    return option;
  }));
  ratingFilter.append(...APP_CONFIG.filters.minimumRatings.map(rating => {
    const option = createElement("option", "", `${rating}+`);
    option.value = String(rating);
    return option;
  }));
}

/** Update the live search status and its visual state. */
function setSearchMessage(message, kind = "") {
  searchMessage.textContent = message;
  searchMessage.dataset.kind = kind;
}

/** Normalize optional TVMaze genres and saved-show data to a list. */
function getShowGenres(show) {
  return Array.isArray(show.genres) ? show.genres : [];
}

/** Check whether a show is already in the local favourites collection. */
function isFavorite(showId) {
  return favorites.some(favorite => favorite.id === showId);
}

/** Count how many of a show’s genres overlap with a supplied genre set. */
function countGenreOverlap(show, genres) {
  return getShowGenres(show).filter(genre => genres.has(genre)).length;
}

/** Keep a result save button’s label and accessibility state in sync. */
function updateSearchFavoriteButton(button, show) {
  const saved = isFavorite(show.id);
  button.textContent = saved ? "♥ Saved" : "♡ Save";
  button.setAttribute("aria-pressed", String(saved));
  button.setAttribute(
    "aria-label",
    `${saved ? "Remove" : "Add"} ${show.name} ${saved ? "from" : "to"} favourites`
  );
}

/** Turn an optional TVMaze summary into readable, safe plain text. */
function plainSummary(summary) {
  return new DOMParser().parseFromString(summary || "", "text/html")
    .body.textContent.trim();
}

/** Build a reusable selectable result for searches and recommendations. */
function createShowOption(show, className) {
  const button = createElement("button", `show-option ${className}`);
  button.type = "button";
  button.setAttribute("aria-label", `Select ${show.name}`);

  const artwork = createElement("span", "show-option__art", "TV");
  if (show.image?.medium) {
    const image = createElement("img");
    image.src = show.image.medium;
    image.alt = "";
    image.loading = "lazy";
    artwork.replaceChildren(image);
  }

  const details = createElement("span", "show-option__details");
  const name = createElement("span", "show-option__name", show.name);
  const year = show.premiered ? show.premiered.slice(0, 4) : "Year unknown";
  const genres = getShowGenres(show)
    .slice(0, APP_CONFIG.showOptionGenreLimit)
    .join(" · ") || "Genre not listed";
  const meta = createElement("span", "show-option__meta", `${year} · ${genres}`);
  details.append(name, meta);
  button.append(artwork, details, createElement("span", "show-option__arrow", "›"));
  button.addEventListener("click", () => selectShow(show));
  return button;
}

/** Build a search result with separate controls to open or save the show. */
function createSearchResult(show) {
  const item = createElement("div", "search-result-item");
  const selectButton = createShowOption(show, "search-result");
  const favoriteButton = createElement("button", "search-favorite");
  favoriteButton.type = "button";
  updateSearchFavoriteButton(favoriteButton, show);
  favoriteButton.addEventListener("click", () => {
    toggleFavorite(show);
    updateSearchFavoriteButton(favoriteButton, show);
  });
  item.append(selectButton, favoriteButton);
  return item;
}

/** Render one ranked running show with its TVMaze rating. */
function createTopRatedShow(show, rank) {
  const item = createElement("div", "top-rated-item");
  item.append(
    createElement("span", "top-rated-rank", `${rank}.`),
    createShowOption(show, "top-rated-show"),
    createElement("span", "top-rated-rating", show.rating.average.toFixed(1))
  );
  return item;
}

// Saved-show persistence and rendering.
/** Load saved shows and keep storage errors visible instead of ignoring them. */
function loadFavorites() {
  try {
    const saved = JSON.parse(localStorage.getItem(FAVORITES_KEY) || "[]");
    if (!Array.isArray(saved) || saved.some(show =>
      !show || !Number.isInteger(show.id) || typeof show.name !== "string"
    )) {
      throw new Error("Saved show data is invalid.");
    }
    return saved;
  } catch {
    favoriteStorageError = "Saved shows could not be loaded from this browser.";
    return [];
  }
}

/** Keep only the show details needed to restore a saved selection. */
function favoriteRecord(show) {
  return {
    id: show.id,
    name: show.name,
    url: show.url,
    image: show.image,
    genres: getShowGenres(show),
    status: show.status,
    premiered: show.premiered,
    type: show.type,
    network: show.network,
    webChannel: show.webChannel,
    rating: show.rating,
    summary: show.summary,
    _links: { nextepisode: show._links?.nextepisode }
  };
}

/** Update the save control to match whether the selected show is saved. */
function updateFavoriteToggle(show) {
  const saved = isFavorite(show.id);
  favoriteToggle.textContent = saved ? "♥ Saved" : "♡ Save show";
  favoriteToggle.setAttribute("aria-pressed", String(saved));
}

/** Render saved shows with controls to reopen or remove each one. */
function renderFavorites() {
  favoriteCount.textContent = `${favorites.length} saved`;
  favoriteEmpty.hidden = favorites.length > 0;
  favoriteList.hidden = favorites.length === 0;
  favoriteList.replaceChildren(...favorites.map(show => {
    const item = createElement("article", "favorite-item");
    const openButton = createShowOption(show, "favorite-option");
    const removeButton = createElement("button", "favorite-remove", "Remove");
    removeButton.type = "button";
    removeButton.setAttribute("aria-label", `Remove ${show.name} from favourites`);
    removeButton.addEventListener("click", () => removeFavorite(show.id));
    item.append(openButton, removeButton);
    return item;
  }));
  favoriteFeedback.textContent = favoriteStorageError;
  favoriteFeedback.hidden = !favoriteStorageError;
}

/** Persist a complete updated list and report browser-storage failures. */
function persistFavorites(updatedFavorites) {
  try {
    localStorage.setItem(FAVORITES_KEY, JSON.stringify(updatedFavorites));
    favorites = updatedFavorites;
    favoriteStorageError = "";
  } catch {
    favoriteStorageError = "Favourite changes could not be saved in this browser.";
  }
  renderFavorites();
  if (selectedShow) updateFavoriteToggle(selectedShow);
}

/** Add the selected show to favourites or remove it when already saved. */
function toggleFavorite(show) {
  const isSaved = favorites.some(favorite => favorite.id === show.id);
  const updatedFavorites = isSaved
    ? favorites.filter(favorite => favorite.id !== show.id)
    : [favoriteRecord(show), ...favorites];
  persistFavorites(updatedFavorites);
}

/** Remove a saved show from the browser’s local favourites list. */
function removeFavorite(showId) {
  persistFavorites(favorites.filter(show => show.id !== showId));
}

// Search, filtering, and result rendering.
/** Display matching TVMaze shows and let the user choose the exact series. */
function renderSearchResults(matches) {
  const scrollTop = searchResults.scrollTop;
  const results = matches.map(({ show }) => createSearchResult(show));
  if (currentSearchMode === "catalog" && catalogBrowseStarted && hasMoreCatalogPages) {
    const moreButton = createElement(
      "button",
      "load-more-results",
      catalogPageLoading
        ? `Loading page ${nextCatalogPage + 1}…`
        : currentSearchMatches.length
          ? "More results"
          : `Retry page ${nextCatalogPage + 1}`
    );
    moreButton.type = "button";
    moreButton.disabled = catalogPageLoading;
    moreButton.addEventListener("click", loadNextCatalogPage);
    results.push(moreButton);
  }
  searchResults.replaceChildren(...results);
  searchResults.scrollTop = scrollTop;
  searchResults.hidden = results.length === 0;
  searchInput.setAttribute("aria-expanded", String(results.length > 0));
}

/** Return the loaded matches that pass the selected genre and rating filters. */
function getFilteredMatches() {
  const genre = genreFilter.value;
  const minimumRating = Number(ratingFilter.value) || 0;
  const collectionGenres = new Set(favorites.flatMap(getShowGenres));
  const prioritizeCollectionGenres =
    currentSearchMode === "catalog" && minimumRating > 0 && collectionGenres.size > 0;
  const filteredMatches = currentSearchMatches.filter(({ show }) => {
    const genreMatches = !genre || getShowGenres(show).includes(genre);
    const ratingMatches = !minimumRating ||
      (typeof show.rating?.average === "number" && show.rating.average >= minimumRating);
    return genreMatches && ratingMatches;
  });
  if (currentSearchMode === "catalog") {
    filteredMatches.sort((first, second) => {
      const ratingDifference =
        (second.show.rating?.average || 0) - (first.show.rating?.average || 0);
      if (!prioritizeCollectionGenres) return ratingDifference;
      return countGenreOverlap(second.show, collectionGenres) -
        countGenreOverlap(first.show, collectionGenres) || ratingDifference;
    });
  }
  return { filteredMatches, prioritizeCollectionGenres };
}

/** Filter the loaded title matches or catalog pages by genre and rating. */
function applySearchFilters() {
  const { filteredMatches, prioritizeCollectionGenres } = getFilteredMatches();
  renderSearchResults(filteredMatches);
  if (!currentSearchMatches.length) {
    if (currentSearchMode === "catalog") {
      setSearchMessage(hasMoreCatalogPages
        ? "No shows were returned from this catalog page. Try loading results again."
        : "No shows were returned from the TVMaze catalog.");
    }
    return;
  }
  if (!filteredMatches.length) {
    const source = currentSearchMode === "catalog"
      ? "the catalog pages loaded so far"
      : "the title search results";
    const more = currentSearchMode === "catalog" && hasMoreCatalogPages
      ? " Load more results to keep browsing."
      : currentSearchMode === "catalog"
        ? " No more catalog pages are available."
        : "";
    setSearchMessage(`No shows match those filters in ${source}.${more}`);
    return;
  }
  const message = currentSearchMode === "catalog"
    ? `Showing ${filteredMatches.length} matches from ${loadedCatalogPageCount} catalog page${loadedCatalogPageCount === 1 ? "" : "s"} loaded.${prioritizeCollectionGenres ? " Prioritized by genres in Your collection." : ""} ${hasMoreCatalogPages ? "Select a show or load more results." : "Select a show."}`
    : `Showing ${filteredMatches.length} of ${currentSearchMatches.length} matches. Choose a show.`;
  setSearchMessage(message);
}

/** Browse automatically when a filter is selected without a title query. */
function handleFilterChange() {
  const hasFilters = Boolean(genreFilter.value || ratingFilter.value);
  if (!searchInput.value.trim() && hasFilters &&
      (currentSearchMode !== "catalog" || !catalogBrowseStarted)) {
    searchForm.requestSubmit();
    return;
  }
  applySearchFilters();
}

/** Search titles or browse the TVMaze catalog using the selected filters. */
async function handleSearch(event) {
  event.preventDefault();
  const query = searchInput.value.trim();
  const hasFilters = Boolean(genreFilter.value || ratingFilter.value);
  if (!query && !hasFilters) {
    setSearchMessage("Enter a title or choose a genre or minimum rating.", "error");
    return;
  }

  searchButton.disabled = true;
  currentSearchMatches = [];
  currentSearchMode = query ? "title" : "catalog";
  catalogBrowseStarted = false;
  hasMoreCatalogPages = false;
  catalogPageLoading = false;
  nextCatalogPage = APP_CONFIG.catalogPage;
  loadedCatalogPageCount = 0;
  renderSearchResults([]);
  setSearchMessage(query
    ? `Searching TVMaze for “${query}”…`
    : `Loading TVMaze catalog page ${nextCatalogPage + 1}…`);
  try {
    if (!query) {
      hasMoreCatalogPages = true;
      await loadNextCatalogPage();
    } else {
      currentSearchMatches = await fetchJson(
        `${API_ROOT}/search/shows?q=${encodeURIComponent(query)}`
      );
      if (!currentSearchMatches.length) {
        setSearchMessage(`No TVMaze shows found for “${query}”.`, "error");
        return;
      }
      applySearchFilters();
    }
  } catch (error) {
    currentSearchMatches = [];
    setSearchMessage(error.message || "Could not search TVMaze. Try again.", "error");
  } finally {
    searchButton.disabled = false;
  }
}

// Selected-show metadata, cast, and episode details.
/** Render the selected show’s main details and rating. */
function renderShow(show) {
  selectedShow = show;
  updateFavoriteToggle(show);
  const poster = document.getElementById("show-poster");
  poster.replaceChildren();
  if (show.image?.original || show.image?.medium) {
    const image = createElement("img");
    image.src = show.image.original || show.image.medium;
    image.alt = `Poster for ${show.name}`;
    poster.append(image);
  } else {
    poster.textContent = "No poster";
  }

  const status = document.getElementById("show-status");
  status.textContent = show.status || "Status unknown";
  status.dataset.status = (show.status || "").toLowerCase();
  document.getElementById("show-name").textContent = show.name;

  const metadata = [show.premiered?.slice(0, 4), show.type]
    .filter(Boolean)
    .join(" · ");
  document.getElementById("show-meta").textContent = metadata;
  const channel = show.network?.name || show.webChannel?.name;
  document.getElementById("show-channel").textContent = channel || "Not listed";
  document.getElementById("channel-type").textContent = show.network
    ? "Broadcast network"
    : show.webChannel
      ? "Streaming platform"
      : "No channel listed by TVMaze";

  const genres = document.getElementById("show-genres");
  genres.replaceChildren(...getShowGenres(show).map(genre => createElement("span", "genre", genre)));
  document.getElementById("show-summary").textContent =
    plainSummary(show.summary) || "No show description is available.";

  const showLink = document.getElementById("show-link");
  showLink.href = show.url;
  document.getElementById("show-rating").textContent =
    show.rating?.average == null ? "Not rated" : `${show.rating.average} / 10`;
  document.getElementById("status-value").textContent = show.status || "Unknown";
  renderReviews(show);
}

/** Explain the TVMaze API’s review limitation and link to its show page. */
function renderReviews(show) {
  const message = createElement(
    "p",
    "",
    "TVMaze’s public API provides show ratings, but it does not provide review text. We won’t invent reviews."
  );
  const link = createElement("a", "", "Visit the TVMaze show page");
  link.href = show.url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  const container = document.getElementById("reviews-content");
  container.replaceChildren(message, link);
}

/** Create a cast item with an optional portrait and character name. */
function createCastMember({ person, character }) {
  const item = createElement("div", "cast-member");
  const avatar = createElement("div", "cast-avatar");
  if (person.image?.medium) {
    const image = createElement("img");
    image.src = person.image.medium;
    image.alt = "";
    image.loading = "lazy";
    avatar.append(image);
  } else {
    avatar.textContent = (person.name || "?")
      .split(/\s+/)
      .map(namePart => namePart[0])
      .slice(0, 2)
      .join("")
      .toUpperCase();
  }

  const copy = createElement("span", "cast-copy");
  copy.append(
    createElement("span", "cast-name", person.name || "Unknown actor"),
    createElement("span", "cast-character", character?.name || "Character not listed")
  );
  item.append(avatar, copy);
  return item;
}

/** Show the top-billed TVMaze cast or a clear loading/error state. */
function renderCast(cast, error = false, loading = false) {
  if (loading) {
    showCast.replaceChildren(createElement("p", "empty-note", "Loading cast…"));
  } else if (error) {
    showCast.replaceChildren(createElement("p", "empty-note", "Could not load cast details."));
  } else if (!cast.length) {
    showCast.replaceChildren(createElement("p", "empty-note", "No cast details are listed by TVMaze."));
  } else {
    showCast.replaceChildren(...cast.slice(0, APP_CONFIG.castLimit).map(createCastMember));
  }
}

/** Format episode air details using the browser’s local date and time. */
function formatEpisodeAirTime(episode) {
  if (episode.airstamp) {
    const date = new Date(episode.airstamp);
    if (!Number.isNaN(date.getTime())) {
      return new Intl.DateTimeFormat(undefined, {
        dateStyle: "medium",
        timeStyle: "short"
      }).format(date);
    }
  }
  if (episode.airdate) {
    const date = new Date(`${episode.airdate}T00:00:00`);
    const formattedDate = Number.isNaN(date.getTime())
      ? episode.airdate
      : new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(date);
    return episode.airtime ? `${formattedDate} · ${episode.airtime}` : formattedDate;
  }
  return "Date not announced";
}

/** Show the next episode when TVMaze has an upcoming episode link. */
function renderNextEpisode(episode, error, loading = false) {
  const title = document.getElementById("next-episode-title");
  const date = document.getElementById("next-episode-date");
  if (loading) {
    title.textContent = "Checking…";
    date.textContent = "Loading the TVMaze schedule.";
    return;
  }
  if (error) {
    title.textContent = "Unavailable";
    date.textContent = "Could not load the schedule. Try again later.";
    return;
  }
  if (!episode) {
    title.textContent = "Not scheduled";
    date.textContent = "TVMaze lists no upcoming episode.";
    return;
  }

  const episodeNumber = [episode.season && `S${episode.season}`, episode.number && `E${episode.number}`]
    .filter(Boolean)
    .join(" · ");
  title.textContent = episode.name || "Upcoming episode";
  date.textContent = [episodeNumber, formatEpisodeAirTime(episode)]
    .filter(Boolean)
    .join(" · ");
}

// Catalog data powers the on-air list, filters, and recommendations.
/** Fetch TVMaze’s first show-catalog page once for genre-based suggestions. */
function loadShowCatalog() {
  if (!showCatalogRequest) {
    showCatalogRequest = fetchJson(`${API_ROOT}/shows?page=${APP_CONFIG.catalogPage}`).catch(error => {
      showCatalogRequest = null;
      throw error;
    });
  }
  return showCatalogRequest;
}

/** Reuse the cached configured catalog page and fetch other pages as needed. */
function loadCatalogPage(page) {
  return page === APP_CONFIG.catalogPage
    ? loadShowCatalog()
    : fetchJson(`${API_ROOT}/shows?page=${page}`);
}

/** Load exactly one next catalog page when the user requests more results. */
async function loadNextCatalogPage() {
  if (!hasMoreCatalogPages || catalogPageLoading) return;

  catalogPageLoading = true;
  renderSearchResults(getFilteredMatches().filteredMatches);
  setSearchMessage(`Loading TVMaze catalog page ${nextCatalogPage + 1}…`);
  try {
    if (nextCatalogPage > APP_CONFIG.catalogPage) {
      await new Promise(resolve => setTimeout(resolve, APP_CONFIG.catalogPageDelayMs));
    }
    const shows = await loadCatalogPage(nextCatalogPage);
    if (!Array.isArray(shows)) {
      throw new Error(`TVMaze returned invalid catalog data for page ${nextCatalogPage}.`);
    }
    if (!shows.length) {
      hasMoreCatalogPages = false;
    } else {
      currentSearchMatches.push(...shows.map(show => ({ show })));
      nextCatalogPage += 1;
      loadedCatalogPageCount += 1;
    }
    catalogBrowseStarted = true;
    applySearchFilters();
  } catch (error) {
    if (error instanceof ApiHttpError && error.status === 404) {
      hasMoreCatalogPages = false;
      catalogBrowseStarted = true;
      applySearchFilters();
    } else {
      catalogBrowseStarted = true;
      renderSearchResults(getFilteredMatches().filteredMatches);
      setSearchMessage(error.message || "Could not load more TVMaze shows. Try again.", "error");
    }
  } finally {
    catalogPageLoading = false;
    renderSearchResults(getFilteredMatches().filteredMatches);
  }
}

/** Show the highest-rated running series from TVMaze’s catalog page. */
async function loadTopRatedShows() {
  try {
    const shows = await loadShowCatalog();
    const runningShows = shows
      .filter(show => show.status?.toLowerCase() === APP_CONFIG.runningStatus.toLowerCase() &&
        typeof show.rating?.average === "number")
      .sort((first, second) =>
        second.rating.average - first.rating.average ||
        first.name.localeCompare(second.name)
      )
      .slice(0, TOP_RATED_LIMIT);
    topRatedList.replaceChildren(
      ...runningShows.map((show, index) => createTopRatedShow(show, index + 1))
    );
    if (!runningShows.length) {
      topRatedList.replaceChildren(createElement("p", "empty-note", "No rated running shows were found."));
    }
  } catch (error) {
    topRatedList.replaceChildren(
      createElement("p", "empty-note", `Could not load current shows. ${error.message}`)
    );
  }
}

/** Rank catalog shows by shared genres, then by TVMaze rating. */
async function findRecommendations(show) {
  const showGenres = getShowGenres(show);
  if (!showGenres.length) return [];
  const catalog = await loadShowCatalog();
  const genres = new Set(showGenres);
  return catalog
    .filter(candidate => candidate.id !== show.id)
    .map(show => ({ show, overlap: countGenreOverlap(show, genres) }))
    .filter(candidate => candidate.overlap > 0)
    .sort((left, right) =>
      right.overlap - left.overlap ||
      (right.show.rating?.average || 0) - (left.show.rating?.average || 0)
    )
    .slice(0, APP_CONFIG.recommendationLimit)
    .map(candidate => candidate.show);
}

/** Render genre matches or a visible message when suggestions are unavailable. */
function renderRecommendations(shows, error, loading = false) {
  const container = document.getElementById("recommendations");
  if (loading) {
    container.replaceChildren(
      createElement("p", "empty-note", "Finding genre matches in the TVMaze catalog…")
    );
    return;
  }
  if (error) {
    container.replaceChildren(
      createElement("p", "empty-note", "Could not load recommendations. Try selecting the show again.")
    );
    return;
  }
  if (!shows.length) {
    container.replaceChildren(
      createElement("p", "empty-note", "No genre matches are available in the TVMaze catalog.")
    );
    return;
  }
  container.replaceChildren(
    ...shows.map(show => createShowOption(show, "recommendation"))
  );
}

/** Load optional episode and recommendation data without hiding show details. */
async function selectShow(show) {
  const selection = ++activeSelection;
  showDetails.hidden = false;
  document.body.classList.add("details-open");
  renderShow(show);
  document.getElementById("show-name").focus({ preventScroll: true });
  renderNextEpisode(null, false, true);
  renderCast([], false, true);
  renderRecommendations([], false, true);
  setSearchMessage(`Showing details for ${show.name}.`);

  const nextEpisodeUrl = show._links?.nextepisode?.href;
  const [episodeResult, recommendationResult, castResult] = await Promise.allSettled([
    nextEpisodeUrl ? fetchJson(nextEpisodeUrl) : Promise.resolve(null),
    findRecommendations(show),
    fetchJson(`${API_ROOT}/shows/${show.id}/cast`)
  ]);
  if (selection !== activeSelection) return;

  renderNextEpisode(
    episodeResult.status === "fulfilled" ? episodeResult.value : null,
    episodeResult.status === "rejected"
  );
  renderRecommendations(
    recommendationResult.status === "fulfilled" ? recommendationResult.value : [],
    recommendationResult.status === "rejected"
  );
  renderCast(
    castResult.status === "fulfilled" ? castResult.value : [],
    castResult.status === "rejected"
  );
}

/** Close the details drawer and return focus to the search field. */
function closeShowDetails() {
  showDetails.hidden = true;
  document.body.classList.remove("details-open");
  searchInput.focus({ preventScroll: true });
}

/** Close the result list when a user clicks outside the search area. */
function closeSearchResults(event) {
  if (!event.target.closest(".search-wrap") && !event.target.closest("#show-details")) {
    searchResults.hidden = true;
    searchInput.setAttribute("aria-expanded", "false");
  }
}

// Build config-driven controls before attaching their event handlers.
populateFilters();
searchForm.addEventListener("submit", handleSearch);
[genreFilter, ratingFilter].forEach(filter => {
  filter.addEventListener("change", handleFilterChange);
});
closeDetailsButton.addEventListener("click", closeShowDetails);
favoriteToggle.addEventListener("click", () => {
  if (selectedShow) toggleFavorite(selectedShow);
});
document.addEventListener("click", closeSearchResults);
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && !showDetails.hidden) closeShowDetails();
});
favorites = loadFavorites();
renderFavorites();
loadTopRatedShows();
