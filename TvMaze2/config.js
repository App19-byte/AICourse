const DEFAULT_CONFIGURATION = {
  application: {
    name: "Afterglow",
    environment: "development",
    debug: false
  },
  logging: {
    level: "INFO",
    file: "logs/application.log",
    console_enabled: true,
    file_enabled: true,
    max_bytes: 10485760,
    backup_count: 5
  },
  settings: {
    api_base_url: "https://api.tvmaze.com",
    request_timeout_seconds: 12,
    favorites_storage_key: "afterglow-saved-shows-v1",
    theme_storage_key: "afterglow-theme-v1",
    default_theme: "dark"
  }
};

const LOG_LEVELS = new Set(["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]);
const CONFIG_URL = new URL("./config/config.json", import.meta.url);

export class ConfigurationError extends Error {
  constructor(message, category = "VALIDATION_ERROR") {
    super(message);
    this.name = "ConfigurationError";
    this.category = category;
  }
}

function readSection(configuration, sectionName) {
  const section = configuration[sectionName];
  if (section === undefined) return {};
  if (!section || typeof section !== "object" || Array.isArray(section)) {
    throw new ConfigurationError(`Configuration section "${sectionName}" must be an object.`);
  }
  return section;
}

function requireString(value, key) {
  if (typeof value !== "string" || value.trim() === "") {
    throw new ConfigurationError(`Configuration value "${key}" must be a non-empty string.`);
  }
}

export function validateConfiguration(input) {
  if (!input || typeof input !== "object" || Array.isArray(input)) {
    throw new ConfigurationError("Configuration must contain a JSON object.");
  }

  const configuration = {
    application: { ...DEFAULT_CONFIGURATION.application, ...readSection(input, "application") },
    logging: { ...DEFAULT_CONFIGURATION.logging, ...readSection(input, "logging") },
    settings: { ...DEFAULT_CONFIGURATION.settings, ...readSection(input, "settings") }
  };
  const { application, logging, settings } = configuration;

  requireString(application.name, "application.name");
  requireString(application.environment, "application.environment");
  if (typeof application.debug !== "boolean") {
    throw new ConfigurationError('Configuration value "application.debug" must be a boolean.');
  }

  if (typeof logging.level !== "string" || !LOG_LEVELS.has(logging.level)) {
    throw new ConfigurationError('Configuration value "logging.level" must be DEBUG, INFO, WARNING, ERROR, or CRITICAL.');
  }
  requireString(logging.file, "logging.file");
  if (typeof logging.console_enabled !== "boolean" || typeof logging.file_enabled !== "boolean") {
    throw new ConfigurationError("Logging console_enabled and file_enabled values must be booleans.");
  }
  if (!Number.isSafeInteger(logging.max_bytes) || logging.max_bytes <= 0) {
    throw new ConfigurationError('Configuration value "logging.max_bytes" must be a positive integer.');
  }
  if (!Number.isInteger(logging.backup_count) || logging.backup_count < 0) {
    throw new ConfigurationError('Configuration value "logging.backup_count" must be a nonnegative integer.');
  }

  requireString(settings.api_base_url, "settings.api_base_url");
  let apiUrl;
  try {
    apiUrl = new URL(settings.api_base_url);
  } catch {
    throw new ConfigurationError('Configuration value "settings.api_base_url" must be a valid HTTPS URL.');
  }
  if (apiUrl.origin !== "https://api.tvmaze.com" || apiUrl.pathname !== "/" || apiUrl.search || apiUrl.hash) {
    throw new ConfigurationError('Configuration value "settings.api_base_url" must point to https://api.tvmaze.com.');
  }
  if (!Number.isInteger(settings.request_timeout_seconds) ||
      settings.request_timeout_seconds < 1 ||
      settings.request_timeout_seconds > 60) {
    throw new ConfigurationError('Configuration value "settings.request_timeout_seconds" must be an integer from 1 to 60.');
  }
  requireString(settings.favorites_storage_key, "settings.favorites_storage_key");
  requireString(settings.theme_storage_key, "settings.theme_storage_key");
  if (settings.default_theme !== "dark" && settings.default_theme !== "light") {
    throw new ConfigurationError('Configuration value "settings.default_theme" must be "dark" or "light".');
  }

  return configuration;
}

export async function loadConfiguration() {
  let response;
  const controller = new AbortController();
  const timeoutId = setTimeout(
    () => controller.abort(),
    DEFAULT_CONFIGURATION.settings.request_timeout_seconds * 1000
  );
  try {
    response = await fetch(CONFIG_URL, { cache: "no-store", signal: controller.signal });
  } catch (error) {
    const category = error && error.name === "AbortError" ? "TIMEOUT" : "DEPENDENCY_ERROR";
    throw new ConfigurationError(
      category === "TIMEOUT"
        ? "Configuration loading timed out. Check config/config.json and reload the page."
        : "Configuration could not be loaded. Check config/config.json and reload the page.",
      category
    );
  } finally {
    clearTimeout(timeoutId);
  }
  if (!response.ok) {
    throw new ConfigurationError(
      "Configuration could not be loaded. Check config/config.json and reload the page.",
      "DEPENDENCY_ERROR"
    );
  }

  let input;
  try {
    input = await response.json();
  } catch {
    throw new ConfigurationError("Configuration is not valid JSON. Correct config/config.json and reload the page.");
  }
  return validateConfiguration(input);
}
