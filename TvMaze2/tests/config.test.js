import { loadConfiguration, validateConfiguration } from "../config.js?v=1";
import { configureLogging, logEvent } from "../logger.js?v=1";

const status = document.getElementById("test-status");
const results = document.getElementById("test-results");
let passed = 0;
let failed = 0;

function assert(condition, message) {
  if (!condition) throw new Error(message);
}

async function check(name, test) {
  const item = document.createElement("li");
  try {
    await test();
    passed += 1;
    item.textContent = `PASS — ${name}`;
  } catch (error) {
    failed += 1;
    item.textContent = `FAIL — ${name}: ${error.message}`;
  }
  results.append(item);
}

function rejectsConfiguration(input) {
  let rejected = false;
  try {
    validateConfiguration(input);
  } catch {
    rejected = true;
  }
  return rejected;
}

await check("loads the real configuration file", async () => {
  const configuration = await loadConfiguration();
  assert(configuration.application.name === "Afterglow", "application name was not loaded");
  assert(configuration.settings.api_base_url === "https://api.tvmaze.com", "API URL was not loaded");
});

await check("applies safe defaults when optional settings are absent", () => {
  const configuration = validateConfiguration({});
  assert(configuration.logging.level === "INFO", "default log level was not applied");
  assert(configuration.settings.request_timeout_seconds === 12, "default timeout was not applied");
});

await check("rejects unsupported log levels", () => {
  assert(rejectsConfiguration({ logging: { level: "TRACE" } }), "TRACE should be rejected");
});

await check("rejects out-of-range timeouts", () => {
  assert(rejectsConfiguration({ settings: { request_timeout_seconds: 0 } }), "zero timeout should be rejected");
});

await check("rejects invalid rotation settings", () => {
  assert(rejectsConfiguration({ logging: { max_bytes: 0 } }), "zero rotation size should be rejected");
  assert(rejectsConfiguration({ logging: { backup_count: -1 } }), "negative backup count should be rejected");
});

await check("rejects API hosts outside TVMaze", () => {
  assert(
    rejectsConfiguration({ settings: { api_base_url: "https://example.com" } }),
    "external API host should be rejected"
  );
});

await check("accepts server-managed file logging", () => {
  const configuration = validateConfiguration({ logging: { file_enabled: true } });
  assert(configuration.logging.file_enabled, "file logging should be enabled for the local server");
});

await check("filters structured console events by configured severity", () => {
  const originalInfo = console.info;
  const originalWarn = console.warn;
  const captured = [];
  try {
    console.info = (...args) => captured.push(["info", ...args]);
    console.warn = (...args) => captured.push(["warning", ...args]);
    configureLogging({ level: "WARNING", console_enabled: true });
    logEvent("test-info", "success");
    logEvent("test-warning", "warning", 5, "VALIDATION_ERROR");
    assert(captured.length === 1, "INFO should be filtered while WARNING is retained");
    assert(captured[0][2].operation === "test-warning", "operation should be structured");
    assert(captured[0][2].errorCategory === "VALIDATION_ERROR", "error category should be structured");
  } finally {
    console.info = originalInfo;
    console.warn = originalWarn;
  }
});

await check("sends structured events to the local logging service", async () => {
  const originalFetch = globalThis.fetch;
  const requests = [];
  try {
    configureLogging({ level: "INFO", console_enabled: false, file_enabled: true });
    globalThis.fetch = async (url, options) => {
      requests.push({ url, options });
      return { ok: true, status: 202 };
    };
    logEvent("test-log-write", "started", 12, null, "test-correlation");
    await new Promise(resolve => setTimeout(resolve, 0));
    assert(requests.length === 1, "one log event should be sent");
    assert(requests[0].url === "/api/logs", "events should use the local log endpoint");
    const event = JSON.parse(requests[0].options.body);
    assert(event.operation === "test-log-write", "operation should be included");
    assert(event.correlationId === "test-correlation", "correlation ID should be included");
    assert(event.level === "DEBUG", "server should apply its own environment-overridden level");
  } finally {
    globalThis.fetch = originalFetch;
  }
});

await check("raises a notification when file logging fails", async () => {
  const originalFetch = globalThis.fetch;
  const originalError = console.error;
  let notified = false;
  const onFailure = () => {
    notified = true;
  };
  try {
    configureLogging({ level: "INFO", console_enabled: false, file_enabled: true });
    globalThis.fetch = async () => ({ ok: false, status: 503 });
    console.error = () => {};
    window.addEventListener("afterglow-log-delivery-failed", onFailure);
    logEvent("test-log-failure", "error", 0, "DEPENDENCY_ERROR", "test-correlation");
    await new Promise(resolve => setTimeout(resolve, 0));
    assert(notified, "log delivery failures should be surfaced to the app");
  } finally {
    window.removeEventListener("afterglow-log-delivery-failed", onFailure);
    globalThis.fetch = originalFetch;
    console.error = originalError;
  }
});

status.textContent = `${passed} passed, ${failed} failed.`;
status.dataset.result = failed === 0 ? "passed" : "failed";
window.__AFTERGLOW_CONFIG_TESTS__ = { passed, failed };
