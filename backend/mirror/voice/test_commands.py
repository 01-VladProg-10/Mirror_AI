"""Deterministic Polish voice controls, independent of the language model."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django

django.setup()

from mirror.voice.actions import device_command, polish_number
from mirror.voice.intelligence.engine import Assistant
from mirror.voice.intelligence.planner import plan
from mirror.voice.intelligence.test_assistant import weather_fixture
from mirror.voice.intelligence.tools.widgets import operations


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.assistant = Assistant(Path(self.tmp.name) / "assistant.sqlite3")
        self.weather_patch = patch("mirror.voice.intelligence.tools.weather._forecast", return_value=weather_fixture())
        self.weather_patch.start()

    def tearDown(self):
        self.weather_patch.stop()
        self.assistant.store.close()
        self.tmp.cleanup()

    def test_weather_show_hide_and_last_explicit_city(self):
        missing = self.assistant.answer("Pokaż pogodę")
        self.assertIn("którego miasta", missing["reply"])
        self.assertEqual(missing["actions"], [{"name": "request_weather_city"}])
        shown = self.assistant.answer("Pokaż pogodę w Warszawie")
        self.assertEqual(shown["actions"][0]["name"], "update_widget")
        self.assertEqual(shown["actions"][0]["data"]["city"], "Warszawa")
        shown_again = self.assistant.answer("Wyświetl pogodę dla Krakowa")
        self.assertEqual(shown_again["actions"][0]["data"]["city"], "Kraków")
        previous = self.assistant.answer("Pokaż mi pogodę", last_weather_city="Kraków")
        self.assertEqual(previous["actions"][0]["data"]["city"], "Kraków")
        question = self.assistant.answer("Jaka jest pogoda w Opolu?")
        self.assertEqual(question["actions"][0]["name"], "refresh_widget")
        hidden = self.assistant.answer("Nie pokazuj już pogody")
        self.assertEqual(hidden["actions"], [{"name": "hide_widget", "widget": "weather"}])

    def test_calendar_and_multiple_widgets(self):
        calendar = self.assistant.answer("Co mam dzisiaj zaplanowane?")
        self.assertEqual(calendar["actions"][0]["widget"], "calendar")
        both = self.assistant.answer("Pokaż pogodę i kalendarz", last_weather_city="Warszawa")
        self.assertEqual({a["widget"] for a in both["actions"]}, {"weather", "calendar"})
        hide_weather = self.assistant.answer("Ukryj pogodę")
        self.assertEqual([a["widget"] for a in hide_weather["actions"]], ["weather"])
        hide_calendar = self.assistant.answer("Zamknij kalendarz")
        self.assertEqual([a["widget"] for a in hide_calendar["actions"]], ["calendar"])
        all_hidden = self.assistant.answer("Ukryj wszystkie widżety")
        self.assertEqual({a["widget"] for a in all_hidden["actions"]}, {"weather", "calendar", "tasks"})
        all_shown = self.assistant.answer("Pokaż wszystkie widżety", last_weather_city="Warszawa")
        self.assertEqual({a["widget"] for a in all_shown["actions"]}, {"weather", "calendar", "tasks"})

    def test_volume_commands(self):
        cases = {
            "Głośniej": 60, "Ciszej": 40, "Zwiększ głośność": 60,
            "Mów trochę głośniej": 60, "Ścisz": 40,
            "Czy możesz zwiększyć głośność?": 60,
            "Zwiększ głośność o 10 procent": 60,
            "Ustaw głośność na 30 procent": 30,
            "Ustaw głośność na 80 procent": 80,
            "Ustaw głośność na maksimum": 100,
            "Ustaw głośność na minimum": 0,
            "Wycisz": 0, "Wyłącz głos": 0,
        }
        for utterance, expected in cases.items():
            with self.subTest(utterance=utterance):
                self.assertEqual(plan(utterance).tools, ("device",))
                action = device_command(utterance, 50, 100)["actions"][0]
                self.assertEqual(action, {"name": "set_volume", "value": expected})
        for utterance in ("Włącz dźwięk", "Przywróć głos", "Wyłącz wyciszenie"):
            self.assertEqual(device_command(utterance, 0, 100)["actions"], [{"name": "restore_volume"}])
        self.assertEqual(device_command("Głośniej", 98, 100)["actions"][0]["value"], 100)
        self.assertEqual(device_command("Ciszej", 2, 100)["actions"][0]["value"], 0)

    def test_brightness_commands(self):
        for utterance, expected in (("Zwiększ jasność", 60), ("Zmniejsz jasność", 40),
                                    ("Rozjaśnij ekran", 60), ("Przyciemnij ekran", 40),
                                    ("Ustaw jasność na 50 procent", 50),
                                    ("Ustaw jasność na maksimum", 100),
                                    ("Ustaw jasność na minimum", 0)):
            with self.subTest(utterance=utterance):
                self.assertEqual(plan(utterance).tools, ("device",))
                self.assertEqual(device_command(utterance, 50, 50)["actions"][0]["value"], expected)

    def test_spoken_polish_percentages_take_priority_over_calculator(self):
        cases = {
            "zero": 0, "dziesięć": 10, "dwadzieścia": 20,
            "trzydzieści": 30, "czterdzieści": 40, "pięćdziesiąt": 50,
            "sześćdziesiąt": 60, "siedemdziesiąt": 70,
            "osiemdziesiąt": 80, "dziewięćdziesiąt": 90,
            "sto": 100, "dwadzieścia pięć": 25, "trzydzieści pięć": 35,
            "piędziesiąt": 50,
        }
        for spoken, expected in cases.items():
            utterance = f"Ustaw głośność na {spoken} procent"
            with self.subTest(utterance=utterance):
                self.assertEqual(polish_number(spoken), expected)
                self.assertEqual(plan(utterance).tools, ("device",))
                self.assertEqual(device_command(utterance, 40, 100)["actions"],
                                 [{"name": "set_volume", "value": expected}])
        brightness = "Ustaw jasność na pięćdziesiąt procent"
        self.assertEqual(plan(brightness).tools, ("device",))
        self.assertEqual(device_command(brightness, 40, 80)["actions"],
                         [{"name": "set_brightness", "value": 50}])
        self.assertEqual(plan("Ile to jest pięćdziesiąt podzielone przez dwa?").tools,
                         ("calculator",))

    def test_calendar_hide_through_full_interpretation(self):
        from mirror.voice.pipeline import interpret_text

        for utterance in ("Ukryj kalendarz", "Schowaj kalendarz", "Zamknij kalendarz",
                          "Nie pokazuj kalendarza", "Usuń kalendarz z ekranu", "Ukryć kalendarz"):
            with self.subTest(utterance=utterance), patch(
                "mirror.voice.intelligence.engine.get_assistant", return_value=self.assistant
            ):
                result = interpret_text(utterance, 50, 100)
                self.assertEqual(result["actions"], [{"name": "hide_widget", "widget": "calendar"}])
                self.assertEqual(result["reply"], "Ukrywam kalendarz.")

    def test_consecutive_commands_without_wake_phrase(self):
        shown = self.assistant.answer("Pokaż kalendarz")
        volume = self.assistant.answer("Ustaw głośność na pięćdziesiąt procent", volume=20)
        hidden = self.assistant.answer("Ukryj kalendarz")
        self.assertEqual(shown["actions"][0]["widget"], "calendar")
        self.assertEqual(volume["actions"], [{"name": "set_volume", "value": 50}])
        self.assertEqual(hidden["actions"], [{"name": "hide_widget", "widget": "calendar"}])

    def test_mentions_and_questions_do_not_execute(self):
        for utterance in ("Co oznacza głośność?", "Jak zwiększyć jasność?",
                          "Powiedziałem pokaż pogodę", "Wspomniałem o kalendarzu"):
            with self.subTest(utterance=utterance):
                self.assertFalse(operations(utterance))
                self.assertNotIn("device", plan(utterance).tools)
                self.assertNotIn("widget", plan(utterance).tools)
        self.assertEqual(device_command("Zwiększ głośność i zmniejsz jasność", 50, 50)["actions"], [])


if __name__ == "__main__":
    unittest.main()
