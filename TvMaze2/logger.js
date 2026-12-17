const LEVEL_VALUES = {
  DEBUG: 10,
  INFO: 20,
  WARNING: 30,
  ERROR: 40,
  CRITICAL: 50
};

let loggingConfiguration = null;
let fileLoggingUnavailable = false;

export function configureLogging(configuration) {
  loggingConfiguration = configuration;
}

export function createCorrelationId() {
  if (globalThis.crypto && typeof globalThis.crypto.randomUUID === "function") {
    return globalThis.crypto.randomUUID();
  }
  return `ag-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

export function logEvent(operation, outcome, durationMs = 0, errorCategory = null, correlationId = createCorrelationId()) {
  if (!loggingConfiguration) return;

  const level = outcome === "started"
    ? "DEBUG"
    : outcome === "critical"
      ? "CRITICAL"
    : outcome === "error"
      ? "ERROR"
      : outcome === "warning"
        ? "WARNING"
        : "INFO";
  const entry = {
    timestamp: new Date().toISOString(),
    level,
    module: "afterglow",
    operation,
    outcome,
    durationMs: Math.round(durationMs),
    errorCategory,
    correlationId
  };

  const consoleEnabled = loggingConfiguration.console_enabled &&
    LEVEL_VALUES[level] >= LEVEL_VALUES[loggingConfiguration.level];
  if (consoleEnabled) {
    const method = level === "ERROR" || level === "CRITICAL"
      ? console.error
      : level === "WARNING"
        ? console.warn
        : console.info;
    method.call(console, "[Afterglow]", entry);
  }

  if (loggingConfiguration.file_enabled) {
    fetch("/api/logs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(entry),
      keepalive: true
    }).then(response => {
      if (!response.ok) throw new Error("Log service rejected the event.");
      fileLoggingUnavailable = false;
    }).catch(() => {
      if (fileLoggingUnavailable) return;
      fileLoggingUnavailable = true;
      console.error("[Afterglow] File logging is unavailable.", {
        level: "ERROR",
        operation: "deliver-log-event",
        errorCategory: "DEPENDENCY_ERROR"
      });
      window.dispatchEvent(new Event("afterglow-log-delivery-failed"));
    });
  }
}
