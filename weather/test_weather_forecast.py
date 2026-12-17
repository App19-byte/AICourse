import unittest
from datetime import date, timedelta
from unittest.mock import patch
from urllib.error import HTTPError

import weather_forecast


def sample_forecast():
    dates = [
        (date(2026, 9, 1) + timedelta(days=offset)).isoformat()
        for offset in range(7)
    ]
    return {
        "daily": {
            "time": dates,
            "weather_code": [0] * 7,
            "temperature_2m_max": [20.0] * 7,
            "temperature_2m_min": [12.0] * 7,
            "precipitation_probability_max": [10] * 7,
        }
    }


class WeatherForecastTests(unittest.TestCase):
    def test_blank_location_stops_before_api_request(self):
        with patch("builtins.input", return_value="  "), patch.object(
            weather_forecast, "request_json"
        ) as request:
            self.assertEqual(weather_forecast.main(), 1)
        request.assert_not_called()

    def test_can_check_another_location_then_exit(self):
        location = {
            "name": "London",
            "description": "London, England, United Kingdom",
            "latitude": 51.5,
            "longitude": -0.1,
        }
        with patch("builtins.input", side_effect=["London", "y", "Bristol", "n"]), \
                patch.object(weather_forecast, "find_locations", return_value=[location]) as find, \
                patch.object(weather_forecast, "get_forecast", return_value=sample_forecast()), \
                patch.object(weather_forecast, "display_forecast"):
            self.assertEqual(weather_forecast.main(), 0)

        self.assertEqual(find.call_count, 2)
        self.assertEqual([call.args[0] for call in find.call_args_list], ["London", "Bristol"])

    def test_can_exit_without_checking_a_location(self):
        with patch("builtins.input", return_value="exit"), patch.object(
            weather_forecast, "find_locations"
        ) as find:
            self.assertEqual(weather_forecast.main(), 0)
        find.assert_not_called()

    def test_validates_seven_consecutive_days(self):
        forecasts = weather_forecast.validate_forecast(sample_forecast())
        self.assertEqual(len(forecasts), 7)
        self.assertEqual(forecasts[0]["date"], date(2026, 9, 1))
        self.assertEqual(forecasts[-1]["date"], date(2026, 9, 7))

    def test_rejects_missing_forecast_day(self):
        payload = sample_forecast()
        payload["daily"]["time"].pop()
        with self.assertRaisesRegex(weather_forecast.WeatherDataError, "exactly 7 days"):
            weather_forecast.validate_forecast(payload)

    def test_rejects_nonconsecutive_dates(self):
        payload = sample_forecast()
        payload["daily"]["time"][2] = "2026-09-10"
        with self.assertRaisesRegex(weather_forecast.WeatherDataError, "not consecutive"):
            weather_forecast.validate_forecast(payload)

    def test_reports_http_api_errors(self):
        http_error = HTTPError(
            "https://example.test", 503, "Unavailable", None, None
        )
        with patch.object(weather_forecast, "urlopen", side_effect=http_error):
            with self.assertRaisesRegex(weather_forecast.WeatherDataError, "HTTP status 503"):
                weather_forecast.request_json("https://example.test", {})

    def test_location_lookup_is_restricted_to_uk(self):
        response = {
            "results": [
                {
                    "name": "London",
                    "country": "United States",
                    "country_code": "US",
                    "latitude": 38.3,
                    "longitude": -85.4,
                },
                {
                    "name": "London",
                    "admin1": "England",
                    "country": "United Kingdom",
                    "country_code": "GB",
                    "latitude": 51.5,
                    "longitude": -0.1,
                },
            ]
        }
        with patch.object(weather_forecast, "request_json", return_value=response) as request:
            locations = weather_forecast.find_locations("London")

        self.assertEqual(len(locations), 1)
        self.assertEqual(locations[0]["description"], "London, England, United Kingdom")
        self.assertEqual(request.call_args.args[1]["countryCode"], "GB")

    def test_location_lookup_rejects_non_uk_results(self):
        response = {
            "results": [
                {
                    "name": "London",
                    "country_code": "US",
                    "latitude": 38.3,
                    "longitude": -85.4,
                }
            ]
        }
        with patch.object(weather_forecast, "request_json", return_value=response):
            with self.assertRaisesRegex(weather_forecast.WeatherDataError, "No valid UK locations"):
                weather_forecast.find_locations("London")


if __name__ == "__main__":
    unittest.main()
