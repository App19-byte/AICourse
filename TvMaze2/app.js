"use strict";

import { loadConfiguration } from "./config.js?v=1";
import { configureLogging, createCorrelationId, logEvent } from "./logger.js?v=1";

let appConfig;

const elements = {
  appStatus: document.getElementById("app-status"),
  catalogCount: document.getElementById("catalog-count"),
  dialog: document.getElementById("show-dialog"),
  dialogChannel: document.getElementById("dialog-channel"),
  dialogClose: document.getElementById("dialog-close"),
  dialogGenres: document.getElementById("dialog-genres"),
  dialogMeta: document.getElementById("dialog-meta"),
  dialogPoster: document.getElementById("dialog-poster"),
  dialogPosterPlaceholder: document.getElementById("dialog-poster-placeholder"),
  dialogRating: document.getElementById("dialog-rating"),
  dialogSave: document.getElementById("dialog-save"),
  dialogSummary: document.getElementById("dialog-summary"),
  dialogTitle: document.getElementById("dialog-title"),
  dialogTvmazeLink: document.getElementById("dialog-tvmaze-link"),
  catalogTeaser: document.getElementById("catalog-teaser"),
  emptyCopy: document.getElementById("empty-copy"),
  emptyReset: document.getElementById("empty-reset"),
  emptyState: document.getElementById("empty-state"),
  emptyTitle: document.getElementById("empty-title"),
  favoritesOnly: document.getElementById("favorites-only"),
  favoriteCount: document.getElementById("favorite-count"),
  genreChips: document.getElementById("genre-chips"),
  genreCount: document.getElementById("genre-count"),
  genreFilter: document.getElementById("genre-filter"),
  loadMore: document.getElementById("load-more"),
  ratingFilter: document.getElementById("rating-filter"),
  resetFilters: document.getElementById("reset-filters"),
  resultSummary: document.getElementById("result-summary"),
  retryButton: document.getElementById("retry-button"),
  savedFilterCount: document.getElementById("saved-filter-count"),
  searchClear: document.getElementById("search-clear"),
  searchForm: document.getElementById("search-form"),
  searchInput: document.getElementById("search-input"),
  showGrid: document.getElementById("show-grid"),
  sortFilter: document.getElementById("sort-filter"),
  statusMessage: document.getElementById("status-message"),
  themeToggle: document.getElementById("theme-toggle"),
  watchlistJump: document.getElementById("watchlist-jump")
};

const state = {
  catalog: [],
  currentSearchResults: null,
  favorites: [],
  favoritesOnly: false,
  hasMoreCatalog: true,
  initialLoadFailed: false,
  loadingCatalog: false,
  loadingMore: false,
  nextCatalogPage: 0,
  selectedShow: null,
  searching: false,
  searchSequence: 0,
  theme: "dark"
};

class UserFacingError extends Error {
  constructor(message, category, status = 0) {
    super(message);
    this.name = "UserFacingError";
    this.category = category;
    this.status = status;
  }
}

function setStatus(message = "", kind = "", canRetry = false) {
  elements.appStatus.hidden = !message;
  elements.appStatus.dataset.kind = kind;
  elements.statusMessage.textContent = message;
  elements.retryButton.hidden = !canRetry;
}

async function fetchJson(url, action) {
  const correlationId = createCorrelationId();
  const controller = new AbortController();
  const startedAt = performance.now();
  const timeoutId = setTimeout(
    () => controller.abort(),
    appConfig.settings.request_timeout_seconds * 1000
  );
  logEvent(action, "started", 0, null, correlationId);

  try {
    const response = await fetch(url, {
      headers: { Accept: "application/json" },
      signal: controller.signal
    });
    if (!response.ok) {
      const message = response.status === 404
        ? "TVMaze has no more pages in this catalog."
        : `TVMaze returned an error (${response.status}). Please try again.`;
      const category = response.status === 404 && action === "load-catalog"
        ? "NOT_FOUND"
        : "DEPENDENCY_ERROR";
      throw new UserFacingError(message, category, response.status);
    }

    let data;
    try {
      data = await response.json();
    } catch {
      throw new UserFacingError("TVMaze returned unreadable show data. Please try again.", "UNEXPECTED_ERROR");
    }

    logEvent(action, "success", performance.now() - startedAt, null, correlationId);
    return data;
  } catch (error) {
    if (error instanceof UserFacingError) {
      logEvent(
        action,
        error.category === "NOT_FOUND" ? "warning" : "error",
        performance.now() - startedAt,
        error.category,
        correlationId
      );
      throw error;
    }
    const category = error && error.name === "AbortError" ? "TIMEOUT" : "DEPENDENCY_ERROR";
    const message = category === "TIMEOUT"
      ? "TVMaze took too long to respond. Please try again."
      : "Could not connect to TVMaze. Check your connection and try again.";
    logEvent(action, "error", performance.now() - startedAt, category, correlationId);
    throw new UserFacingError(message, category);
  } finally {
    clearTimeout(timeoutId);
  }
}

function getRating(show) {
  const average = show && show.rating && show.rating.average;
  return typeof average === "number" && Number.isFinite(average) ? average : null;
}

function getShowGenres(show) {
  return Array.isArray(show.genres) ? show.genres.filter(genre => typeof genre === "string") : [];
}

function escapeText(value) {
  return typeof value === "string" ? value : "";
}

function safeImageUrl(value) {
  if (typeof value !== "string" || !value) return "";
  try {
    const url = new URL(value);
    return url.protocol === "https:" ? url.href : "";
  } catch {
    return "";
  }
}

function safeShowUrl(value) {
  if (typeof value !== "string") return "";
  try {
    const url = new URL(value);
    return url.protocol === "https:" && url.hostname === "www.tvmaze.com" ? url.href : "";
  } catch {
    return "";
  }
}

function plainSummary(summary) {
  if (typeof summary !== "string") return "";
  const parsed = new DOMParser().parseFromString(summary, "text/html");
  return (parsed.body.textContent || "").replace(/\s+/g, " ").trim();
}

function readFavorites() {
  let saved;
  try {
    saved = JSON.parse(localStorage.getItem(appConfig.settings.favorites_storage_key) || "[]");
  } catch {
    logEvent("load-watchlist", "error", 0, "DEPENDENCY_ERROR");
    showStorageNotice("Saved shows couldn't be read from browser storage. Check your browser settings.");
    return [];
  }
  if (!Array.isArray(saved) || saved.some(show =>
    !show || !Number.isInteger(show.id) || typeof show.name !== "string"
  )) {
    logEvent("load-watchlist", "warning", 0, "VALIDATION_ERROR");
    showStorageNotice("Saved-show data is invalid. The stored data was left unchanged.");
    return [];
  }
  return saved;
}

function showStorageNotice(message) {
  const notice = document.getElementById("storage-notice");
  if (notice) {
    notice.hidden = false;
    notice.textContent = message;
  }
}

function saveFavorites(nextFavorites) {
  try {
    localStorage.setItem(appConfig.settings.favorites_storage_key, JSON.stringify(nextFavorites));
    state.favorites = nextFavorites;
    const notice = document.getElementById("storage-notice");
    if (notice) notice.hidden = true;
    logEvent("save-watchlist", "success");
    return true;
  } catch {
    logEvent("save-watchlist", "error", 0, "DEPENDENCY_ERROR");
    showStorageNotice("Your browser couldn't save this change. Check its storage settings and try again.");
    return false;
  }
}

function isFavorite(showId) {
  return state.favorites.some(show => show.id === showId);
}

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
    summary: show.summary
  };
}

function updateCounts() {
  elements.favoriteCount.textContent = String(state.favorites.length);
  elements.savedFilterCount.textContent = String(state.favorites.length);
  elements.catalogCount.textContent = state.catalog.length.toLocaleString();
  elements.catalogTeaser.textContent = state.catalog.length
    ? `${state.catalog.length.toLocaleString()}+ stories to explore`
    : "Stories from every mood";
  const genres = new Set(state.catalog.flatMap(getShowGenres));
  elements.genreCount.textContent = genres.size.toLocaleString();
}

function updateGenreFilters() {
  const currentValue = elements.genreFilter.value;
  const pool = state.favoritesOnly
    ? state.favorites
    : state.currentSearchResults || state.catalog;
  const genres = [...new Set(pool.flatMap(getShowGenres))].sort((a, b) => a.localeCompare(b));
  elements.genreFilter.replaceChildren(new Option("All genres", ""));
  for (const genre of genres) {
    elements.genreFilter.add(new Option(genre, genre));
  }
  if (genres.includes(currentValue)) elements.genreFilter.value = currentValue;

  const counts = new Map();
  for (const show of state.catalog) {
    for (const genre of getShowGenres(show)) {
      counts.set(genre, (counts.get(genre) || 0) + 1);
    }
  }
  const popular = [...counts.entries()]
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .slice(0, 7)
    .map(([genre]) => genre);
  const chips = [""].concat(popular);
  elements.genreChips.replaceChildren(...chips.map(genre => {
    const button = document.createElement("button");
    button.className = "genre-chip";
    button.type = "button";
    button.textContent = genre || "For you";
    button.setAttribute("aria-pressed", String(elements.genreFilter.value === genre));
    button.addEventListener("click", () => {
      elements.genreFilter.value = genre;
      renderResults();
    });
    return button;
  }));
}

function setImage(element, placeholder, show, alt) {
  const imageUrl = safeImageUrl(show.image && (show.image.medium || show.image.original));
  if (!imageUrl) {
    placeholder.hidden = false;
    element.hidden = true;
    return;
  }
  element.src = imageUrl;
  element.alt = alt;
  element.loading = "lazy";
  element.referrerPolicy = "no-referrer";
  element.hidden = false;
  placeholder.hidden = true;
  element.onerror = () => {
    element.hidden = true;
    placeholder.hidden = false;
  };
}

function createCard(show, index) {
  const card = document.createElement("article");
  card.className = "show-card";
  card.style.animationDelay = `${Math.min(index * 28, 240)}ms`;

  const posterWrap = document.createElement("div");
  posterWrap.className = "poster-wrap";
  const posterButton = document.createElement("button");
  posterButton.className = "poster-open";
  posterButton.type = "button";
  posterButton.setAttribute("aria-label", `View details for ${escapeText(show.name)}`);
  const image = document.createElement("img");
  const placeholder = document.createElement("span");
  placeholder.className = "poster-placeholder";
  placeholder.textContent = "AG";
  posterButton.append(image, placeholder);
  setImage(image, placeholder, show, `Poster for ${escapeText(show.name)}`);
  posterButton.addEventListener("click", () => openShowDetails(show));

  const saveButton = document.createElement("button");
  saveButton.className = "save-button";
  saveButton.type = "button";
  saveButton.textContent = isFavorite(show.id) ? "♥" : "♡";
  saveButton.setAttribute("aria-pressed", String(isFavorite(show.id)));
  saveButton.setAttribute("aria-label", `${isFavorite(show.id) ? "Remove" : "Save"} ${escapeText(show.name)} ${isFavorite(show.id) ? "from" : "to"} watchlist`);
  saveButton.title = isFavorite(show.id) ? "Remove from watchlist" : "Save to watchlist";
  saveButton.addEventListener("click", () => toggleFavorite(show));

  const rating = document.createElement("span");
  rating.className = "card-rating";
  const score = getRating(show);
  rating.append(document.createElement("span"));
  rating.firstElementChild.textContent = "★";
  rating.append(document.createTextNode(score === null ? "NR" : score.toFixed(1)));
  posterWrap.append(posterButton, saveButton, rating);

  const copy = document.createElement("div");
  copy.className = "card-copy";
  const topline = document.createElement("div");
  topline.className = "card-topline";
  const status = document.createElement("span");
  status.className = "status-tag";
  status.textContent = escapeText(show.status || show.type || "Series");
  const year = document.createElement("span");
  year.textContent = show.premiered ? show.premiered.slice(0, 4) : "—";
  topline.append(status, year);

  const title = document.createElement("button");
  title.className = "show-title";
  title.type = "button";
  title.textContent = escapeText(show.name);
  title.title = escapeText(show.name);
  title.addEventListener("click", () => openShowDetails(show));

  const genreList = document.createElement("div");
  genreList.className = "card-genres";
  const genres = getShowGenres(show);
  for (const genre of genres.slice(0, 2)) {
    const tag = document.createElement("span");
    tag.className = "card-genre";
    tag.textContent = genre;
    genreList.append(tag);
  }
  if (genres.length > 2) {
    const more = document.createElement("span");
    more.className = "card-genre-more";
    more.textContent = `+${genres.length - 2}`;
    genreList.append(more);
  }
  copy.append(topline, title, genreList);
  card.append(posterWrap, copy);
  return card;
}

function renderSkeletons() {
  elements.showGrid.replaceChildren(...Array.from({ length: 8 }, () => {
    const card = document.createElement("div");
    card.className = "show-card skeleton-card";
    card.setAttribute("aria-hidden", "true");
    const poster = document.createElement("div");
    poster.className = "poster-wrap";
    const line = document.createElement("div");
    line.className = "skeleton-line";
    const shortLine = document.createElement("div");
    shortLine.className = "skeleton-line short";
    card.append(poster, line, shortLine);
    return card;
  }));
}

function renderResults() {
  const source = state.favoritesOnly
    ? state.favorites
    : state.currentSearchResults === null
      ? state.catalog
      : state.currentSearchResults;
  const genre = elements.genreFilter.value;
  const minRating = Number(elements.ratingFilter.value) || 0;
  const favoriteIds = new Set(state.favorites.map(show => show.id));
  let matches = source.filter(show => {
    const genreMatch = !genre || getShowGenres(show).includes(genre);
    const rating = getRating(show);
    const ratingMatch = !minRating || (rating !== null && rating >= minRating);
    const favoriteMatch = !state.favoritesOnly || favoriteIds.has(show.id);
    return genreMatch && ratingMatch && favoriteMatch;
  });

  if (elements.sortFilter.value === "rating") {
    matches = matches.slice().sort((a, b) => (getRating(b) || 0) - (getRating(a) || 0));
  } else if (elements.sortFilter.value === "alphabetical") {
    matches = matches.slice().sort((a, b) => a.name.localeCompare(b.name));
  }

  elements.showGrid.setAttribute("aria-busy", String(state.loadingCatalog && state.catalog.length === 0));
  if (state.searching) {
    renderSkeletons();
  } else if (state.loadingCatalog && state.catalog.length === 0 && state.currentSearchResults === null) {
    renderSkeletons();
  } else {
    elements.showGrid.replaceChildren(...matches.map(createCard));
  }
  elements.resultSummary.textContent = state.searching
    ? `Finding shows for “${elements.searchInput.value.trim()}”…`
    : state.favoritesOnly
      ? `${matches.length.toLocaleString()} saved ${matches.length === 1 ? "show" : "shows"}`
      : state.currentSearchResults === null
    ? `${matches.length.toLocaleString()} ${matches.length === 1 ? "show" : "shows"} to spark your curiosity`
    : `${matches.length.toLocaleString()} ${matches.length === 1 ? "match" : "matches"} for “${elements.searchInput.value.trim()}”`;
  elements.emptyState.hidden = matches.length > 0 || state.loadingCatalog || state.searching;
  elements.emptyTitle.textContent = state.favoritesOnly && state.favorites.length === 0
    ? "Your watchlist is a blank canvas"
    : "No shows in this orbit";
  elements.emptyCopy.textContent = state.favoritesOnly && state.favorites.length === 0
    ? "Save a show with the heart and it will be waiting here."
    : "Try adjusting your filters and see where you land.";
  elements.loadMore.hidden = state.favoritesOnly ||
    state.currentSearchResults !== null ||
    !state.hasMoreCatalog ||
    (state.loadingCatalog && state.catalog.length === 0);
  elements.loadMore.disabled = state.loadingMore;
  elements.loadMore.innerHTML = state.loadingMore
    ? "<span>Finding more shows…</span><span class=\"load-more-arrow\" aria-hidden=\"true\">…</span>"
    : "<span>Explore more shows</span><span class=\"load-more-arrow\" aria-hidden=\"true\">↓</span>";
  updateCounts();
  updateGenreFilters();
}

async function loadCatalogPage(page) {
  if (state.loadingCatalog || state.loadingMore || !state.hasMoreCatalog) return;
  const isInitial = page === 0;
  state.loadingCatalog = isInitial;
  state.loadingMore = !isInitial;
  if (isInitial) {
    setStatus("Gathering a few good stories from TVMaze…");
    renderResults();
  } else {
    renderResults();
  }

  try {
    const data = await fetchJson(`${appConfig.settings.api_base_url}/shows?page=${page}`, "load-catalog");
    if (!Array.isArray(data)) {
      logEvent("load-catalog", "error", 0, "UNEXPECTED_ERROR");
      throw new UserFacingError("TVMaze returned show data in an unexpected format.", "UNEXPECTED_ERROR");
    }
    if (data.length === 0) {
      state.hasMoreCatalog = false;
      setStatus("You’ve reached the end of this catalog.", "success");
    } else {
      state.catalog.push(...data.filter(show => show && Number.isInteger(show.id) && typeof show.name === "string"));
      state.nextCatalogPage = page + 1;
      setStatus(isInitial ? "A fresh batch of stories, ready to explore." : "More stories are ready.", "success");
    }
    state.initialLoadFailed = false;
    logEvent("catalog-page", "success", 0);
  } catch (error) {
    if (error instanceof UserFacingError && error.status === 404 && !isInitial) {
      state.hasMoreCatalog = false;
      setStatus("You’ve reached the end of this catalog.", "success");
    } else {
      state.initialLoadFailed = isInitial;
      setStatus(error.message || "Could not load shows. Please try again.", "error", isInitial);
    }
  } finally {
    state.loadingCatalog = false;
    state.loadingMore = false;
    renderResults();
  }
}

async function loadMoreShows() {
  if (state.loadingMore || !state.hasMoreCatalog) return;
  await loadCatalogPage(state.nextCatalogPage);
}

async function searchShows(rawTerm) {
  const term = rawTerm.trim();
  const sequence = ++state.searchSequence;
  state.favoritesOnly = false;
  elements.favoritesOnly.setAttribute("aria-pressed", "false");
  if (!term) {
    state.searching = false;
    state.currentSearchResults = null;
    setStatus("");
    renderResults();
    return;
  }
  if (term.length > 100) {
    state.searching = false;
    setStatus("Keep your search to 100 characters or fewer.", "error");
    logEvent("search-shows", "error", 0, "VALIDATION_ERROR");
    return;
  }

  state.currentSearchResults = [];
  state.searching = true;
  elements.genreFilter.value = "";
  setStatus(`Looking for “${term}”…`);
  renderResults();
  try {
    const results = await fetchJson(
      `${appConfig.settings.api_base_url}/search/shows?q=${encodeURIComponent(term)}`,
      "search-shows"
    );
    if (sequence !== state.searchSequence) return;
    if (!Array.isArray(results)) {
      logEvent("search-shows", "error", 0, "UNEXPECTED_ERROR");
      throw new UserFacingError("TVMaze returned search results in an unexpected format.", "UNEXPECTED_ERROR");
    }
    state.currentSearchResults = results
      .map(result => result && result.show)
      .filter(show => show && Number.isInteger(show.id) && typeof show.name === "string");
    state.searching = false;
    setStatus(state.currentSearchResults.length ? "" : `No shows found for “${term}”. Try another title.`);
  } catch (error) {
    if (sequence !== state.searchSequence) return;
    state.searching = false;
    state.currentSearchResults = [];
    setStatus(error.message || "Could not search TVMaze. Check your connection and try again.", "error");
  }
  renderResults();
}

function handleSearchInput() {
  elements.searchClear.hidden = !elements.searchInput.value;
  const sequence = ++state.searchSequence;
  if (elements.searchInput.value.trim()) {
    state.favoritesOnly = false;
    elements.favoritesOnly.setAttribute("aria-pressed", "false");
  }
  if (!elements.searchInput.value.trim()) {
    state.searching = false;
    state.currentSearchResults = null;
    setStatus("");
    renderResults();
    return;
  }
  setStatus("Search when you’re ready, or keep typing…");
  window.clearTimeout(handleSearchInput.timer);
  const term = elements.searchInput.value;
  handleSearchInput.timer = window.setTimeout(() => {
    if (sequence === state.searchSequence) searchShows(term);
  }, 420);
}

function toggleFavorite(show) {
  const nextFavorites = isFavorite(show.id)
    ? state.favorites.filter(saved => saved.id !== show.id)
    : [favoriteRecord(show), ...state.favorites];
  if (!saveFavorites(nextFavorites)) {
    setStatus("Your watchlist change couldn’t be saved. Check browser storage settings.", "error");
  } else {
    setStatus(isFavorite(show.id) ? "Saved to your watchlist." : "Removed from your watchlist.", "success");
  }
  renderResults();
  if (state.selectedShow && state.selectedShow.id === show.id) {
    updateDialogFavoriteButton();
  }
}

function updateDialogFavoriteButton() {
  if (!state.selectedShow) return;
  const saved = isFavorite(state.selectedShow.id);
  elements.dialogSave.textContent = saved ? "♥ Saved to watchlist" : "♡ Save to watchlist";
  elements.dialogSave.setAttribute("aria-pressed", String(saved));
}

function openShowDetails(show) {
  state.selectedShow = show;
  elements.dialogTitle.textContent = escapeText(show.name);
  const year = show.premiered ? show.premiered.slice(0, 4) : "Year unknown";
  elements.dialogMeta.textContent = [year, show.type, show.status].filter(Boolean).join(" · ");
  const rating = getRating(show);
  elements.dialogRating.textContent = rating === null ? "Not rated" : `★ ${rating.toFixed(1)} / 10`;
  elements.dialogGenres.replaceChildren(...getShowGenres(show).map(genre => {
    const tag = document.createElement("span");
    tag.className = "card-genre";
    tag.textContent = genre;
    return tag;
  }));
  elements.dialogSummary.textContent = plainSummary(show.summary) || "No description is available for this show.";
  const channel = (show.network && show.network.name) || (show.webChannel && show.webChannel.name);
  elements.dialogChannel.textContent = channel
    ? `Watch on ${channel}`
    : "Network information isn’t listed by TVMaze.";
  setImage(
    elements.dialogPoster,
    elements.dialogPosterPlaceholder,
    show,
    `Poster for ${escapeText(show.name)}`
  );
  const showUrl = safeShowUrl(show.url);
  elements.dialogTvmazeLink.href = showUrl || "https://www.tvmaze.com";
  elements.dialogTvmazeLink.hidden = !showUrl;
  updateDialogFavoriteButton();
  if (!elements.dialog.open) elements.dialog.showModal();
  logEvent("open-show-details", "success");
}

function resetFilters() {
  elements.genreFilter.value = "";
  elements.ratingFilter.value = "";
  elements.sortFilter.value = "featured";
  state.favoritesOnly = false;
  elements.favoritesOnly.setAttribute("aria-pressed", "false");
  renderResults();
  setStatus("Filters cleared.", "success");
}

function applyTheme(theme) {
  state.theme = theme;
  document.documentElement.dataset.theme = theme;
  const nextTheme = theme === "dark" ? "light" : "dark";
  elements.themeToggle.setAttribute("aria-label", `Switch to ${nextTheme} theme`);
  elements.themeToggle.title = `Switch to ${nextTheme} theme`;
}

function loadTheme() {
  try {
    const savedTheme = localStorage.getItem(appConfig.settings.theme_storage_key);
    if (savedTheme === "light" || savedTheme === "dark") state.theme = savedTheme;
  } catch {
    logEvent("load-theme", "warning", 0, "DEPENDENCY_ERROR");
  }
  applyTheme(state.theme);
}

function attachEvents() {
  window.addEventListener("afterglow-log-delivery-failed", () => {
    setStatus(
      "Activity could not be written to logs/application.log. Check server access and disk permissions.",
      "error"
    );
  });
  elements.searchForm.addEventListener("submit", event => {
    event.preventDefault();
    window.clearTimeout(handleSearchInput.timer);
    searchShows(elements.searchInput.value);
  });
  elements.searchInput.addEventListener("input", handleSearchInput);
  elements.searchClear.addEventListener("click", () => {
    elements.searchInput.value = "";
    elements.searchInput.focus();
    handleSearchInput();
  });
  elements.genreFilter.addEventListener("change", renderResults);
  elements.ratingFilter.addEventListener("change", renderResults);
  elements.sortFilter.addEventListener("change", renderResults);
  elements.favoritesOnly.addEventListener("click", () => {
    state.favoritesOnly = !state.favoritesOnly;
    elements.favoritesOnly.setAttribute("aria-pressed", String(state.favoritesOnly));
    renderResults();
  });
  elements.resetFilters.addEventListener("click", resetFilters);
  elements.emptyReset.addEventListener("click", resetFilters);
  elements.watchlistJump.addEventListener("click", () => {
    state.favoritesOnly = true;
    elements.favoritesOnly.setAttribute("aria-pressed", "true");
    renderResults();
    document.getElementById("discover").scrollIntoView({ behavior: "smooth" });
    setStatus("Showing your saved shows.", "success");
  });
  elements.loadMore.addEventListener("click", loadMoreShows);
  elements.retryButton.addEventListener("click", () => loadCatalogPage(0));
  elements.dialogClose.addEventListener("click", () => elements.dialog.close());
  elements.dialog.addEventListener("click", event => {
    if (event.target === elements.dialog) elements.dialog.close();
  });
  elements.dialog.addEventListener("cancel", event => {
    event.preventDefault();
    elements.dialog.close();
  });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && elements.dialog.open) {
      elements.dialog.close();
    }
  });
  elements.dialogSave.addEventListener("click", () => {
    if (state.selectedShow) toggleFavorite(state.selectedShow);
  });
  elements.themeToggle.addEventListener("click", () => {
    const theme = state.theme === "dark" ? "light" : "dark";
    applyTheme(theme);
    try {
      localStorage.setItem(appConfig.settings.theme_storage_key, theme);
    } catch {
      logEvent("save-theme", "warning", 0, "DEPENDENCY_ERROR");
    }
  });
  window.addEventListener("storage", event => {
    if (event.key !== appConfig.settings.favorites_storage_key) return;
    state.favorites = readFavorites();
    updateCounts();
    renderResults();
    logEvent("sync-watchlist", "success");
  });
}

async function initialize() {
  try {
    appConfig = await loadConfiguration();
    configureLogging(appConfig.logging);
  } catch (error) {
    console.error("[Afterglow]", {
      timestamp: new Date().toISOString(),
      level: "ERROR",
      module: "afterglow.config",
      operation: "load-configuration",
      outcome: "error",
      errorCategory: error.category || "UNEXPECTED_ERROR"
    });
    setStatus(error.message || "Configuration could not be loaded. Check config/config.json and reload the page.", "error");
    elements.showGrid.setAttribute("aria-busy", "false");
    elements.resultSummary.textContent = "The app could not start.";
    return;
  }
  state.theme = appConfig.settings.default_theme;
  state.favorites = readFavorites();
  loadTheme();
  attachEvents();
  updateCounts();
  updateGenreFilters();
  renderSkeletons();
  loadCatalogPage(0);
}

initialize();
