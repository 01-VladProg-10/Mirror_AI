"""Deterministic tests for Polish voice routing and weather; no live service required."""

import os
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import numpy as np

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django

django.setup()

from django.conf import settings
from django.test import RequestFactory

from mirror.voice.audio import prepare_speech, rms
from mirror.voice.actions import calendar_data
from mirror.voice.correct import correct_utterance
from mirror.voice.stt import Transcriber
from mirror.voice.intelligence.planner import plan
from mirror.voice.intelligence.tools import weather


def forecast():
    return {
        "current": {"temperature_2m": 8, "apparent_temperature": 6,
                    "relative_humidity_2m": 70, "wind_speed_10m": 12,
                    "cloud_cover": 30, "weather_code": 2},
        "daily": {"time": ["2026-12-14"] * 7, "temperature_2m_min": [2] * 7,
                  "temperature_2m_max": [9] * 7, "weather_code": [61] * 7,
                  "precipitation_probability_max": [70] * 7,
                  "sunrise": ["2026-12-14T07:40"] * 7,
                  "sunset": ["2026-12-14T15:25"] * 7},
    }


class VoiceQualityTests(unittest.TestCase):
    def test_stt_preserves_polish_text(self):
        class FakeModel:
            def recognize(self, audio, sample_rate):
                self.last_rate = sample_rate
                return "Jaka będzie pogoda w Łodzi i Zielonej Górze"

        stt = Transcriber()
        stt._model = FakeModel()
        text = stt.recognize(np.zeros(16000, dtype=np.float32), 16000)
        self.assertEqual(text, "Jaka będzie pogoda w Łodzi i Zielonej Górze")
        self.assertEqual(stt._model.last_rate, 16000)

    def test_silence_and_speech_levels(self):
        rate = 16000
        t = np.arange(rate, dtype=np.float32) / rate
        self.assertIsNone(prepare_speech(np.zeros(rate, dtype=np.float32), rate))
        for level in (0.008, 0.06, 0.6):
            signal = level * np.sin(2 * np.pi * 180 * t)
            result = prepare_speech(signal.astype(np.float32), rate)
            self.assertIsNotNone(result)
            self.assertGreater(rms(result), 0.004)
            self.assertLess(float(np.max(np.abs(result))), 1.0)

    def test_speech_with_noise_and_pauses(self):
        rate = 16000
        rng = np.random.default_rng(42)
        t = np.arange(rate * 2, dtype=np.float32) / rate
        fan = 0.004 * np.sin(2 * np.pi * 90 * t)
        speech = np.zeros_like(t)
        for start, end in ((0.15, 0.6), (0.85, 1.4), (1.6, 1.85)):
            region = (t >= start) & (t < end)
            speech[region] = 0.04 * np.sin(2 * np.pi * 180 * t[region])
        noisy = speech + fan + rng.normal(0, 0.001, len(t))
        noisy[8000] += 0.3  # keyboard impulse
        result = prepare_speech(noisy.astype(np.float32), rate)
        self.assertIsNotNone(result)
        self.assertEqual(len(result), len(noisy))
        self.assertGreater(rms(result[int(1.6 * rate):int(1.85 * rate)]), 0.01)

    def test_polish_correction_preserves_places(self):
        for city in ("Warszawie", "Krakowie", "Wrocławiu", "Gdańsku", "Poznaniu",
                     "Opolu", "Rzeszowie", "Zielonej Górze", "Bielsku-Białej"):
            self.assertIn(city, correct_utterance(f"Jaka pogoda w {city}"))
        self.assertIn("pogoda w Pogodnie", correct_utterance("Jaka pogoda w Pogodnie"))

    def test_weather_routing(self):
        for phrase in ("Jaka pogoda w Warszawie?", "Powiedz mi, czy będzie dziś padać.",
                       "Ile stopni jest teraz w Krakowie?", "Czy jutro będzie ciepło w Gdańsku?",
                       "Jaka temperatura będzie w weekend w Opolu?"):
            self.assertIn("weather", plan(phrase).tools)

    def test_cities_and_actual_forecast_values(self):
        phrases = ("Warszawie", "Krakowie", "Wrocławiu", "Gdańsku", "Poznaniu",
                   "Opolu", "Rzeszowie", "Zielonej Górze", "Bielsku-Białej")
        with patch.object(weather, "_forecast", return_value=forecast()) as fetch:
            for city in phrases:
                result = weather.answer(f"Jaka jest teraz pogoda w {city}?")
                self.assertIn("8 stopni", result.speech)
                self.assertIn("12 kilometrów", result.speech)
                self.assertFalse(result.uncertain, city)
            self.assertEqual(fetch.call_count, len(phrases))

    def test_weather_widget_action_updates_city_without_duplicate_actions(self):
        with patch.object(weather, "_forecast", return_value=forecast()):
            warsaw = weather.answer("Jaka pogoda w Warszawie?")
            krakow = weather.answer("A jaka pogoda w Krakowie?")
        self.assertEqual(len(warsaw.actions), 1)
        self.assertEqual(len(krakow.actions), 1)
        self.assertEqual(warsaw.actions[0]["name"], "refresh_widget")
        self.assertEqual(warsaw.actions[0]["data"]["city"], "Warszawa")
        self.assertEqual(krakow.actions[0]["data"]["city"], "Kraków")
        self.assertEqual(krakow.actions[0]["data"]["temperature"], 8)
        self.assertEqual(krakow.actions[0]["data"]["rain_probability"], 70)

    def test_weather_error_has_no_widget_update(self):
        from mirror.voice.intelligence.tools.client import ToolError

        with patch.object(weather, "_forecast", side_effect=ToolError("niedostępne")):
            result = weather.answer("Jaka pogoda w Warszawie?")
        self.assertTrue(result.uncertain)
        self.assertEqual(result.actions, [])

    def test_calendar_today_upcoming_and_empty_state(self):
        now = datetime.now(ZoneInfo("Europe/Warsaw"))
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory) / "data"
            data_dir.mkdir()
            path = data_dir / "calendar.json"
            path.write_text(json.dumps({"events": [
                {"date": now.date().isoformat(), "time": "09:30", "title": "Spotkanie"},
                {"date": (now + timedelta(days=1)).date().isoformat(), "time": "14:00", "title": "Wizyta"},
            ]}), encoding="utf-8")
            with patch.object(settings, "BASE_DIR", Path(directory)):
                data = calendar_data()
                self.assertEqual(data["today"][0]["title"], "Spotkanie")
                self.assertEqual(data["today"][0]["time"], "09:30")
                self.assertEqual(data["upcoming"][0]["title"], "Wizyta")
                from mirror.voice.http import widget_calendar

                response = widget_calendar(RequestFactory().get("/api/widgets/calendar/"))
                self.assertEqual(response.status_code, 200)
                self.assertIn("Spotkanie", response.content.decode("utf-8"))
                path.write_text('{"events": []}', encoding="utf-8")
                self.assertEqual(calendar_data()["today"], [])

    def test_missing_and_ambiguous_city_never_use_home_forecast(self):
        with patch.object(weather, "_geocode", return_value=None), patch.object(weather, "_forecast") as fetch:
            result = weather.answer("Jaka pogoda w Nieistniejącymmieście?")
            self.assertTrue(result.uncertain)
            fetch.assert_not_called()
        with patch.object(weather, "_geocode", side_effect=weather.AmbiguousCity("Nowa Wieś")), patch.object(weather, "_forecast") as fetch:
            result = weather.answer("Jaka pogoda w Nowej Wsi?")
            self.assertIn("kilka miejscowości", result.speech)
            fetch.assert_not_called()

    def test_unknown_inflected_city_uses_geocoding(self):
        def locate(name):
            return (50.6827, 21.7489, "Sandomierz") if name == "Sandomierz" else None

        with patch.object(weather, "_geocode", side_effect=locate) as geocode, patch.object(weather, "_forecast", return_value=forecast()) as fetch:
            result = weather.answer("Ile stopni jest w Sandomierzu?")
        self.assertIn("Sandomierzu", result.speech)
        self.assertIn("8 stopni", result.speech)
        self.assertEqual(fetch.call_args.args, (50.6827, 21.7489))
        self.assertGreaterEqual(geocode.call_count, 2)

    def test_tomorrow_rain_uses_api_data(self):
        with patch.object(weather, "_forecast", return_value=forecast()):
            result = weather.answer("Czy jutro będzie padać w Krakowie?")
        self.assertIn("70 procent", result.speech)
        self.assertIn("Jutro", result.speech)


if __name__ == "__main__":
    unittest.main()
