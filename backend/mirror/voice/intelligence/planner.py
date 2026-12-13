"""Wybór narzędzi z wypowiedzi. Bielik 1.5B nie jest tu routerem — myli się na JSON-ie."""

import re
from dataclasses import dataclass

from mirror.voice.intelligence.textutil import fold
from mirror.voice.intelligence.tools.widgets import operations


@dataclass(frozen=True)
class Plan:
    intent: str
    tools: tuple[str, ...]
    steps: tuple[str, ...]
    why: str
    clarify: str | None = None

    def as_dict(self) -> dict:
        return {
            "intent": self.intent,
            "tools": list(self.tools),
            "steps": list(self.steps),
            "why": self.why,
        }


def plan(text: str) -> Plan:
    from mirror.voice.actions import device_command

    folded = fold(text)
    tools: list[str] = []
    steps: list[str] = []
    clarify = None

    widget_ops = operations(text)
    device_decision = device_command(text, 50, 100)
    if widget_ops == [("ask", "")]:
        return Plan(
            "widget",
            ("widget",),
            ("Dopytaj, który widżet pokazać.",),
            "Dopytaj, który widżet pokazać.",
            "Który widżet pokazać: pogodę, kalendarz czy zadania?",
        )
    if widget_ops and all(mode == "hide" for mode, _ in widget_ops):
        return Plan("widget", ("widget",), ("Ukryj wskazane widżety.",), "Ukryj wskazane widżety.")
    shown = {name for mode, name in widget_ops if mode == "show"}
    handled = {name for _, name in widget_ops if name}
    if widget_ops:
        tools.append("widget")
        steps.append("Ustaw widżety na ekranie.")
    if "zapomnij" in folded:
        tools.append("memory_forget")
        steps.append("Usuń wskazaną pamięć.")
    elif _wants_memory_write(folded) and not _wants_memory_read(folded):
        tools.append("memory_write")
        steps.append("Zapisz informację, jeśli nie jest wrażliwa.")
        if _memory_is_empty(folded):
            clarify = "Co mam zapamiętać?"
    if _wants_memory_read(folded):
        tools.append("memory_read")
        steps.append("Odczytaj pamięć rozmów i preferencje.")
    if device_decision:
        tools.append("device")
        steps.append("Ustaw sterowanie aplikacji.")
    if _wants_weather(folded) and not widget_ops:
        tools.append("weather")
        steps.append("Pobierz pogodę z Open-Meteo.")
    if _wants_clock(folded):
        tools.append("clock")
        steps.append("Odczytaj datę i godzinę.")
    if _wants_calc(folded) and not device_decision:
        tools.append("calculator")
        steps.append("Policz wynik poza modelem.")
    if _wants_search(folded):
        tools.append("search")
        steps.append("Wyszukaj aktualne informacje w internecie.")
    if not device_decision and _wants_device(folded, handled):
        tools.append("mirror")
        steps.append("Wykonaj polecenie lustra.")
    elif _wants_greet(folded) and not tools:
        tools.append("mirror")
        steps.append("Przywitaj użytkownika.")
    if not tools:
        if _looks_like_question(text, folded):
            tools.append("knowledge")
            steps.append("Przeszukaj bazę wiedzy i odpowiedz z znalezionych fragmentów.")
        else:
            tools.append("mirror")
            steps.append("Odpowiedz na bieżącą rozmowę.")

    intent = tools[0] if len(tools) == 1 else "multi"
    return Plan(intent, tuple(tools), tuple(steps), " ".join(steps), clarify)


def _wants_weather(folded: str) -> bool:
    if re.search(r"\bile\s+stopni\b", folded) or re.search(r"\b(?:cieplo|zimno|chlodno|goraco)\b", folded):
        return True
    return any(
        word in folded
        for word in (
            "pogod",
            "parasol",
            "deszcz",
            "snieg",
            "wiatr",
            "zachmurz",
            "wilgotn",
            "temperatura",
            "temperatur",
            "slonc",
            "prognoz",
            "opad",
            "pada",
        )
    )


def _wants_clock(folded: str) -> bool:
    if re.search(r"za\s+\d+\s+dni", folded):
        return False
    if "roznica czasu" in folded or "strefa czasowa" in folded:
        return True
    if any(
        phrase in folded
        for phrase in ("ktora jest", "ktora godzina", "jaka godzina", "podaj godzine")
    ):
        return True
    if "jaki dzien" in folded or "dzien tygodnia" in folded:
        return True
    if "jaka data" in folded or "jaka jest data" in folded:
        return True
    return False


def _wants_calc(folded: str) -> bool:
    if _wants_weather(folded):
        return False
    if re.search(r"za\s+\d+\s+dni", folded) or "ile dni od" in folded:
        return True
    if _wants_clock(folded):
        return False
    if "%" in folded or "procent" in folded:
        return True
    if folded.startswith("ile to") or any(
        phrase in folded for phrase in ("ile wynosi", "oblicz", "policz", "przelicz")
    ):
        return True
    if "kilometr" in folded or "celsjusz" in folded or "fahrenheit" in folded:
        return True
    if re.search(r"\d+\s*[-+*/x]", folded):
        return True
    return False


def _wants_search(folded: str) -> bool:
    if _wants_weather(folded) or _wants_clock(folded) or _wants_calc(folded):
        return False
    if any(
        phrase in folded
        for phrase in ("wyszukaj", "poszukaj", "w internecie", "w sieci", "wiadomosc")
    ):
        return True
    return "aktualn" in folded


def _wants_memory_write(folded: str) -> bool:
    return any(word in folded for word in ("zapamietaj", "nazywam sie", "lubie", "wole", "przypomnij"))


def _wants_memory_read(folded: str) -> bool:
    return any(
        phrase in folded
        for phrase in (
            "pamietasz",
            "co lubie",
            "jak mam na imie",
            "jak sie nazywam",
            "co mowilem",
            "o czym rozmawialismy",
            "zapamietane",
            "w pamieci",
            "z pamieci",
        )
    )


def _wants_device(folded: str, handled: set[str] | None = None) -> bool:
    if "zadani" in folded and any(word in folded for word in ("pamiet", "zapamiet", "przypomn")):
        return False
    if any(
        word in folded
        for word in (
            "muzyk",
            "piosen",
        )
    ):
        return True
    handled = handled or set()
    if "kalendarz" in folded and "calendar" not in handled:
        return True
    if ("zadani" in folded or "do zrobienia" in folded) and "tasks" not in handled:
        return True
    return False


def _wants_greet(folded: str) -> bool:
    return any(word in folded for word in ("hejka", "kolego", "dzien dobry", "dobry wieczor"))


def _looks_like_question(text: str, folded: str) -> bool:
    if "?" in text:
        return True
    return folded.startswith(
        ("co ", "jak ", "dlaczego", "kto ", "gdzie", "kiedy", "czy ", "ile ", "jaki ", "jaka ", "jakie ")
    )


def _memory_is_empty(folded: str) -> bool:
    if "nazywam sie" in folded:
        return len(folded.split()) < 3
    if re.fullmatch(r"lubie[.!]?", folded.strip()):
        return True
    if "zapamietaj" in folded:
        tail = re.sub(r"^.*zapamietaj(?:\s*,)?(?:\s+ze)?", "", folded).strip(" .,!")
        return tail == ""
    if "przypomnij" in folded:
        tail = re.sub(r"^.*przypomnij mi(?:\s*,)?(?:\s+ze)?", "", folded).strip(" .,!")
        return tail == ""
    return False
