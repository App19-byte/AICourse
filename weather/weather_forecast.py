import json
import math
import sys
from datetime import date, timedelta
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
TIMEOUT_SECONDS = 15
FORECAST_DAYS = 7

WEATHER_CODES = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    56: "Light freezing drizzle",
    57: "Dense freezing drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    66: "Light freezing rain",
    67: "Heavy freezing rain",
    71: "Slight snow fall",
    73: "Moderate snow fall",
    75: "Heavy snow fall",
    77: "Snow grains",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    85: "Slight snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}


class WeatherDataError(Exception):
    """Raised when a weather service response cannot be used safely."""


def request_json(endpoint, parameters):
    """Request and validate a JSON object from an Open-Meteo endpoint."""
    url = f"{endpoint}?{urlencode(parameters)}"
    request = Request(url, headers={"User-Agent": "WeatherForecast/1.0"})
    try:
        with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            if response.status != 200:
                raise WeatherDataError(
                    f"Weather service returned HTTP status {response.status}."
                )
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        raise WeatherDataError(
            f"Weather service returned HTTP status {error.code}."
        ) from error
    except URLError as error:
        raise WeatherDataError(
            f"Could not connect to the weather service: {error.reason}"
        ) from error
    except (TimeoutError, OSError) as error:
        raise WeatherDataError(f"Weather service request failed: {error}") from error
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise WeatherDataError("Weather service returned invalid JSON.") from error

    if not isinstance(payload, dict):
        raise WeatherDataError("Weather service returned an unexpected response.")
    if payload.get("error"):
        reason = payload.get("reason", "The service rejected the request.")
        raise WeatherDataError(f"Weather service error: {reason}")
    return payload


def find_locations(location_name):
    """Resolve a place name into validated locations."""
    payload = request_json(
        GEOCODING_URL,
        {
            "name": location_name,
            "count": 5,
            "language": "en",
            "format": "json",
            "countryCode": "GB",
        },
    )
    results = payload.get("results", [])
    if not isinstance(results, list):
        raise WeatherDataError("Geocoding service returned an invalid results list.")
    if not results:
        raise WeatherDataError(f"No UK locations found for '{location_name}'.")

    locations = []
    for result in results:
        if not isinstance(result, dict) or result.get("country_code") != "GB":
            continue
        name = result.get("name")
        latitude = result.get("latitude")
        longitude = result.get("longitude")
        if not isinstance(name, str) or not name.strip():
            continue
        if (isinstance(latitude, bool) or not isinstance(latitude, (int, float))
                or not math.isfinite(latitude) or not -90 <= latitude <= 90):
            continue
        if (isinstance(longitude, bool) or not isinstance(longitude, (int, float))
                or not math.isfinite(longitude) or not -180 <= longitude <= 180):
            continue

        description = [name]
        admin_area = result.get("admin1")
        country = result.get("country")
        if isinstance(admin_area, str) and admin_area and admin_area != name:
            description.append(admin_area)
        if isinstance(country, str) and country:
            description.append(country)
        locations.append({
            "name": name,
            "description": ", ".join(description),
            "latitude": latitude,
            "longitude": longitude,
        })

    if not locations:
        raise WeatherDataError(
            f"No valid UK locations found for '{location_name}'."
        )
    return locations


def choose_location(locations):
    """Choose one match, prompting only when the place name is ambiguous."""
    if len(locations) == 1:
        return locations[0]

    print("\nSeveral locations matched:")
    for index, location in enumerate(locations, start=1):
        print(f"  {index}. {location['description']}")

    while True:
        choice = input(f"Choose a location (1-{len(locations)}): ").strip()
        if choice.isdigit() and 1 <= int(choice) <= len(locations):
            return locations[int(choice) - 1]
        print(f"Enter a number from 1 to {len(locations)}.")


def get_forecast(location):
    """Fetch a seven-day daily forecast for the selected coordinates."""
    return request_json(
        FORECAST_URL,
        {
            "latitude": location["latitude"],
            "longitude": location["longitude"],
            "daily": (
                "weather_code,temperature_2m_max,temperature_2m_min,"
                "precipitation_probability_max"
            ),
            "temperature_unit": "celsius",
            "timezone": "auto",
            "forecast_days": FORECAST_DAYS,
        },
    )


def validate_forecast(payload):
    """Validate and normalize the seven daily forecast entries."""
    if not isinstance(payload, dict):
        raise WeatherDataError("Forecast response has an invalid format.")

    daily = payload.get("daily")
    if not isinstance(daily, dict):
        raise WeatherDataError("Forecast response is missing its daily data.")

    required_fields = (
        "time",
        "weather_code",
        "temperature_2m_max",
        "temperature_2m_min",
        "precipitation_probability_max",
    )
    for field in required_fields:
        if not isinstance(daily.get(field), list):
            raise WeatherDataError(f"Forecast response is missing '{field}' data.")
        if len(daily[field]) != FORECAST_DAYS:
            raise WeatherDataError(
                f"Forecast response must contain exactly {FORECAST_DAYS} days "
                f"of '{field}' data."
            )

    dates = daily["time"]
    parsed_dates = []
    for value in dates:
        try:
            parsed_dates.append(date.fromisoformat(value))
        except (TypeError, ValueError) as error:
            raise WeatherDataError("Forecast contains an invalid date.") from error

    for previous, current in zip(parsed_dates, parsed_dates[1:]):
        if current != previous + timedelta(days=1):
            raise WeatherDataError("Forecast dates are not consecutive.")

    forecasts = []
    for index, forecast_date in enumerate(parsed_dates):
        high = daily["temperature_2m_max"][index]
        low = daily["temperature_2m_min"][index]
        code = daily["weather_code"][index]
        rain_chance = daily["precipitation_probability_max"][index]

        if not isinstance(high, (int, float)) or isinstance(high, bool) or not math.isfinite(high):
            raise WeatherDataError("Forecast contains an invalid high temperature.")
        if not isinstance(low, (int, float)) or isinstance(low, bool) or not math.isfinite(low):
            raise WeatherDataError("Forecast contains an invalid low temperature.")
        if not isinstance(code, int) or isinstance(code, bool):
            raise WeatherDataError("Forecast contains an invalid weather code.")
        if rain_chance is not None and (
            not isinstance(rain_chance, (int, float))
            or isinstance(rain_chance, bool)
            or not math.isfinite(rain_chance)
            or not 0 <= rain_chance <= 100
        ):
            raise WeatherDataError("Forecast contains an invalid rain probability.")

        forecasts.append({
            "date": forecast_date,
            "high": high,
            "low": low,
            "weather": WEATHER_CODES.get(code, f"Weather code {code}"),
            "rain_chance": rain_chance,
        })
    return forecasts


def display_forecast(location, forecasts):
    """Print the location and daily forecast in a readable table."""
    print(f"\nWeather forecast for {location['description']}")
    print(f"Coordinates: {location['latitude']:.4f}, {location['longitude']:.4f}")
    print(f"{'Date':<13} {'Conditions':<30} {'Low':>8} {'High':>8} {'Rain':>8}")
    print("-" * 72)

    for forecast in forecasts:
        day_label = forecast["date"].strftime("%a %d %b")
        rain = (
            f"{forecast['rain_chance']:.0f}%"
            if forecast["rain_chance"] is not None
            else "N/A"
        )
        print(
            f"{day_label:<13} {forecast['weather']:<30} "
            f"{forecast['low']:>6.1f} C {forecast['high']:>6.1f} C {rain:>8}"
        )


def ask_to_check_another_location():
    """Ask whether to look up another location; default to exiting."""
    while True:
        answer = input("\nCheck another UK location? (y/n): ").strip().lower()
        if answer in {"y", "yes"}:
            return True
        if answer in {"n", "no", ""}:
            return False
        print("Please enter y or n.")


def main():
    try:
        while True:
            location_name = input(
                "Enter a UK city or town (or type 'exit' to quit): "
            ).strip()
            if location_name.lower() in {"exit", "quit"}:
                print("Goodbye.")
                return 0
            if not location_name:
                print("Please enter a location.", file=sys.stderr)
                return 1

            location = choose_location(find_locations(location_name))
            forecasts = validate_forecast(get_forecast(location))
            display_forecast(location, forecasts)
            if not ask_to_check_another_location():
                print("Goodbye.")
                return 0
    except WeatherDataError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt):
        print("\nWeather lookup cancelled.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
