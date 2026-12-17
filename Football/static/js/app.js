(() => {
  "use strict";

  const $ = (selector) => document.querySelector(selector);
  const form = $("#filters-form");
  const matchList = $("#match-list");
  const stateMessage = $("#match-state");
  const exportStatus = $("#export-status");
  let latestData = null;
  let matches = [];
  let isLoading = false;

  const storedTheme = localStorage.getItem("football-studio-theme");
  if (storedTheme === "light") document.documentElement.dataset.theme = "light";
  $("#theme-toggle").addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "light" ? "dark" : "light";
    if (next === "dark") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = next;
    localStorage.setItem("football-studio-theme", next);
  });

  function filtersFromForm() {
    return {
      league: $("#league").value,
      team: $("#team").value.trim(),
      status: document.querySelector('input[name="status"]:checked').value,
      today: $("#today-only").checked,
      timezone: $("#timezone").value,
      date: $("#match-date").value,
    };
  }

  function setLoading(loading, message = "Loading the scoreboard…") {
    isLoading = loading;
    stateMessage.textContent = message;
    stateMessage.className = loading ? "state-message visible" : "state-message";
    form.querySelector('button[type="submit"]').disabled = loading;
    form.querySelector('button[type="submit"]').setAttribute("aria-busy", String(loading));
  }

  function addText(parent, tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    node.textContent = text;
    parent.append(node);
    return node;
  }

  function setSelectValue(select, value, configuredLabel) {
    if (![...select.options].some((option) => option.value === value)) {
      const option = document.createElement("option");
      option.value = value;
      option.textContent = configuredLabel;
      select.append(option);
    }
    select.value = value;
  }

  async function loadLeagues() {
    const catalogueStatus = $("#league-catalogue-status");
    try {
      const response = await fetch("/api/leagues", { headers: { Accept: "application/json" } });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "League catalogue unavailable.");
      if (!Array.isArray(data.leagues) || !data.leagues.length) {
        throw new Error("ESPN returned an empty league catalogue.");
      }

      const select = $("#league");
      const selectedLeague = select.value;
      select.replaceChildren();
      for (const league of data.leagues) {
        if (typeof league.code !== "string" || typeof league.name !== "string") continue;
        const option = document.createElement("option");
        option.value = league.code;
        option.textContent = `${league.name} (${league.code})`;
        select.append(option);
      }
      setSelectValue(select, selectedLeague, `${selectedLeague} · configured`);
      catalogueStatus.textContent = `${data.count} leagues available · ${data.cache_label}`;
    } catch (error) {
      catalogueStatus.textContent = `${error.message} Using the configured league.`;
    }
  }

  function renderMatches(items) {
    matchList.replaceChildren();
    if (!items.length) {
      stateMessage.textContent = "No matches found for the selected filters.";
      stateMessage.className = "state-message visible";
      return;
    }
    stateMessage.className = "state-message";
    const direction = $("#sort-order").value === "ascending" ? 1 : -1;
    const sorted = [...items].sort((a, b) => direction * ((a.kickoff_utc || "").localeCompare(b.kickoff_utc || "")));
    let activeDate = null;
    for (const match of sorted) {
      const dateLabel = match.local_date || "Kickoff date unavailable";
      if (dateLabel !== activeDate) {
        activeDate = dateLabel;
        const group = document.createElement("li");
        group.className = "date-group";
        group.textContent = dateLabel;
        matchList.append(group);
      }
      const item = document.createElement("li");
      item.className = "match-item";
      const card = document.createElement("article");
      card.className = "match-card";
      const activeTeam = $("#team").value.trim().toLocaleLowerCase();
      if (activeTeam && [match.home_team, match.away_team].some((team) => team && team.toLocaleLowerCase() === activeTeam)) {
        card.classList.add("team-highlight");
      }
      const top = document.createElement("div");
      top.className = "card-top";
      addText(top, "span", "", match.kickoff_local || "Kickoff unavailable");
      const status = addText(top, "span", "status-pill", match.status || "Status unavailable");
      if (match.completed) status.classList.add("completed");
      card.append(top);
      const teams = document.createElement("div");
      teams.className = "teams";
      addText(teams, "span", "team-name", match.home_team || "Team unavailable");
      const score = addText(teams, "span", `score${match.score_available ? "" : " unavailable"}`,
        match.score_available ? `${match.home_score} – ${match.away_score}` : "Score unavailable");
      score.setAttribute("aria-label", match.score_available ? `Score ${match.home_score} to ${match.away_score}` : "Score unavailable");
      addText(teams, "span", "team-name away", match.away_team || "Team unavailable");
      card.append(teams);
      const detail = document.createElement("div");
      detail.className = "match-detail";
      addText(detail, "span", "", match.venue || "Venue not supplied");
      addText(detail, "span", "", match.status_code || "ESPN status code unavailable");
      card.append(detail);
      item.append(card);
      matchList.append(item);
    }
  }

  function renderRules(data) {
    const active = $("#active-rules");
    active.replaceChildren();
    const filterValues = filtersFromForm();
    const chips = [
      filterValues.team ? `Team: ${filterValues.team} (exact)` : "Team: all",
      `Status: ${filterValues.status}`,
      filterValues.today ? `Today · ${filterValues.timezone}` : "Today: off",
      filterValues.date ? `Date: ${filterValues.date}` : "Date: scoreboard window",
    ];
    for (const label of chips) addText(active, "span", "rule-chip", label);

    const counts = data.counts;
    const stages = [
      ["Retrieved", counts.total],
      ["After team rule", counts.after_team],
      ["After status rule", counts.after_status],
      ["After today rule", counts.after_today],
      ...(counts.after_date === undefined ? [] : [["After date rule", counts.after_date]]),
      ["Selected · AND result", counts.selected],
    ];
    const area = $("#rule-counts");
    area.replaceChildren();
    for (const [label, value] of stages) {
      const row = document.createElement("div");
      row.className = "rule-row";
      addText(row, "span", "", label);
      addText(row, "strong", "", String(value));
      const track = document.createElement("div");
      track.className = "rule-track";
      const fill = document.createElement("i");
      fill.style.width = `${counts.total ? Math.round((value / counts.total) * 100) : 0}%`;
      track.append(fill);
      row.append(track);
      area.append(row);
    }

    const exclusions = $("#exclusion-list");
    exclusions.replaceChildren();
    if (!data.exclusions.length) addText(exclusions, "li", "", "No matches were excluded.");
    for (const item of data.exclusions) {
      addText(exclusions, "li", "", `${item.matchup}: ${item.reasons.join("; ")}`);
    }
    if (data.exclusions_truncated) addText(exclusions, "li", "", "More exclusions omitted from this explanation.");
    $("#report-preview").textContent = data.preview;
    $("#preview-count").textContent = `${data.filtered_count} selected`;
  }

  function renderTrust(data) {
    $("#trust-source").textContent = `${data.league} · ${data.source_url}`;
    $("#trust-response").textContent = data.request_success ? data.cache_label : "Failed";
    $("#trust-fetched").textContent = data.fetched_at ? new Date(data.fetched_at).toLocaleString() : "—";
    $("#trust-age").textContent = data.age_seconds === undefined ? "—" : `${data.age_seconds}s`;
    const missing = Object.entries(data.missing_fields || {}).filter(([, count]) => count > 0);
    $("#trust-missing").textContent = missing.length ? missing.map(([name, count]) => `${name.replaceAll("_", " ")}: ${count}`).join(", ") : "None reported";
    const warning = $("#trust-warning");
    const warningText = (data.warnings || []).join(" · ");
    warning.textContent = warningText;
    warning.hidden = !warningText;
    $("#scope-note").textContent = data.scope_note;
    $("#cache-state").textContent = data.cache_label;
    $("#competition-label").textContent = `ESPN SCOREBOARD · ${data.league.toUpperCase()}`;
    $("#updated-at").textContent = `Updated ${new Date(data.fetched_at).toLocaleTimeString()}`;
  }

  function renderBriefing(briefing) {
    $("#completed-count").textContent = briefing.completed;
    $("#scheduled-count").textContent = briefing.scheduled;
    $("#briefing-sample").textContent = `Based on ${briefing.sample_size} selected match${briefing.sample_size === 1 ? "" : "es"}.`;
    const list = $("#highlights-list");
    list.replaceChildren();
    if (!briefing.highlights.length) addText(list, "li", "", "No completed scorelines available in this selection.");
    for (const highlight of briefing.highlights) addText(list, "li", "", `${highlight.matchup} · ${highlight.result}`);
  }

  async function loadMatches(forceRefresh = false) {
    if (isLoading) return;
    setLoading(true);
    const query = new URLSearchParams();
    const active = filtersFromForm();
    for (const [key, value] of Object.entries(active)) {
      if (key === "team") query.set(key, value);
      else if (value !== "" && value !== false) query.set(key, String(value));
      else if (key === "today") query.set(key, "false");
    }
    if (forceRefresh) query.set("refresh", "1");
    try {
      const response = await fetch(`/api/matches?${query}`, { headers: { Accept: "application/json" } });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Could not load the ESPN scoreboard.");
      latestData = data;
      matches = data.matches;
      $("#total-count").textContent = data.total_count;
      $("#filtered-count").textContent = data.filtered_count;
      $("#hero-count").textContent = data.filtered_count;
      $("#hero-date").textContent = new Date(data.fetched_at).toLocaleDateString(undefined, { weekday: "long", month: "short", day: "numeric" });
      renderTrust(data);
      renderRules(data);
      renderBriefing(data.briefing);
      renderMatches(matches);
      $("#health-label").textContent = "ESPN source connected";
      $(".live-indicator").classList.add("ok");
    } catch (error) {
      stateMessage.textContent = `${error.message} Use Refresh matches to try again.`;
      stateMessage.className = "state-message visible error";
      $("#trust-response").textContent = "Request failed";
      $("#health-label").textContent = "Scoreboard unavailable";
      $(".live-indicator").classList.remove("ok");
      $("#hero-date").textContent = "No current response";
    } finally {
      setLoading(false, "");
    }
  }

  async function exportReport(format) {
    if (!latestData) {
      exportStatus.textContent = "Load match data before exporting.";
      return;
    }
    exportStatus.textContent = `Preparing ${format.toUpperCase()}…`;
    try {
      const response = await fetch("/api/report", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/octet-stream" },
        body: JSON.stringify({ format, filters: filtersFromForm() }),
      });
      if (!response.ok) {
        const error = await response.json();
        throw new Error(error.error || "The report could not be generated.");
      }
      const blob = await response.blob();
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = `football-matches-${$("#league").value}.${format}`;
      document.body.append(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(link.href);
      exportStatus.textContent = `${format.toUpperCase()} download ready.`;
    } catch (error) {
      exportStatus.textContent = error.message;
    }
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    loadMatches(true);
  });
  $("#reset-filters").addEventListener("click", async () => {
    try {
      const response = await fetch("/api/config");
      const defaults = await response.json();
      setSelectValue($("#league"), defaults.league, `${defaults.league} · configured`);
      $("#team").value = defaults.team_filter;
      document.querySelector(`input[name="status"][value="${defaults.status_filter}"]`).checked = true;
      $("#today-only").checked = defaults.today_only;
      setSelectValue($("#timezone"), defaults.timezone, `${defaults.timezone} · configured`);
      $("#match-date").value = "";
      loadMatches(true);
    } catch {
      exportStatus.textContent = "Could not load the saved filter defaults.";
    }
  });
  $("#sort-order").addEventListener("change", () => renderMatches(matches));
  document.querySelectorAll("[data-export]").forEach((button) => {
    button.addEventListener("click", () => exportReport(button.dataset.export));
  });
  setSelectValue($("#league"), $("#league").dataset.default || "sco.1", "Configured league");
  setSelectValue($("#timezone"), $("#timezone").dataset.default || "Europe/London", "Configured timezone");
  loadLeagues();
  loadMatches();
})();
