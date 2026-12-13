"""Widżety na ekranie lustra: pogoda, kalendarz i zadania."""

import re

from mirror.voice.intelligence.textutil import fold
from mirror.voice.intelligence.tools import ToolResult

_SHOW = ("pokaz", "pokazac", "wyswietl", "wyswietlic", "dodaj", "otworz", "otworzyc", "chce zobaczyc", "chcialbym zobaczyc")
_HIDE = ("usun", "usunac", "schowaj", "schowac", "ukryj", "ukryc", "zdejmij", "zamknij", "zamknac", "nie pokazuj", "nie pokazywac", "nie wyswietlaj")
_NOUNS = (
    ("pogod", "weather"),
    ("kalendarz", "calendar"),
    ("do zrobienia", "tasks"),
    ("zadani", "tasks"),
)
_TITLES = {"weather": "Pogoda", "calendar": "Kalendarz", "tasks": "Na dziś"}
_HIDE_SPEECH = {
    "weather": "Ukrywam pogodę.",
    "calendar": "Ukrywam kalendarz.",
    "tasks": "Ukrywam zadania.",
}


def operations(text: str) -> list[tuple[str, str]]:
    folded = fold(text)
    if re.match(r"^\s*(?:powiedzialem|wspomnialem|co znaczy|jak|czy slowo)\b", folded):
        return []
    if any(phrase in folded for phrase in ("zapamiet", "w pamieci", "z pamieci", "pamietasz")):
        return []
    marks = _marks(folded)
    nouns = _nouns(folded)
    if not marks and any(phrase in folded for phrase in ("co mam dzisiaj zaplanowane", "co mam dzis zaplanowane")):
        return [("show", "calendar")]
    if not marks and "do zrobienia" in folded:
        marks = [(0, "show")]
    if not marks:
        return []
    if not nouns and any(word in folded for word in ("wszystk", "widzet", "widget")):
        if "wszystk" in folded:
            mode = marks[0][1]
            return [(mode, "weather"), (mode, "calendar"), (mode, "tasks")]
        if any(mode == "hide" for _, mode in marks):
            return [("hide", "weather"), ("hide", "calendar"), ("hide", "tasks")]
    if not nouns and any(mode == "show" for _, mode in marks):
        if "widzet" in folded or "widget" in folded:
            return [("ask", "")]
        return []
    found: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for index, name in nouns:
        earlier = [mode for place, mode in marks if place <= index]
        mode = earlier[-1] if earlier else marks[0][1]
        item = (mode, name)
        if item not in seen:
            seen.add(item)
            found.append(item)
    return found


def answer(text: str, last_weather_city: str = "") -> ToolResult:
    ops = operations(text)
    if not ops or ops == [("ask", "")]:
        return ToolResult(
            "Który widżet pokazać: pogodę, kalendarz czy zadania?",
            uncertain=True,
            ok=False,
        )
    speeches: list[str] = []
    actions: list[dict] = []
    uncertain = False
    for mode, name in ops:
        if mode == "hide":
            speeches.append(_HIDE_SPEECH[name])
            actions.append({"name": "hide_widget", "widget": name})
            continue
        if name == "weather":
            from mirror.voice.intelligence.tools import weather

            if not weather.requested_city(text) and not last_weather_city:
                speeches.append("Dla którego miasta pokazać pogodę?")
                actions.append({"name": "request_weather_city"})
                uncertain = True
                continue
            query = text if weather.requested_city(text) else f"{text} w {last_weather_city}"
            result = weather.answer(query)
            speeches.append(result.speech)
            uncertain = uncertain or result.uncertain
            for action in result.actions:
                actions.append({**action, "name": "update_widget"})
            continue
        title, body = _content(name, text)
        speeches.append(body)
        action = {"name": "show_widget", "widget": name, "title": title, "body": body}
        if name == "calendar":
            from mirror.voice.actions import calendar_data

            action["data"] = calendar_data()
        actions.append(action)
    return ToolResult(" ".join(speeches), actions=actions, uncertain=uncertain)


def _marks(folded: str) -> list[tuple[int, str]]:
    marks: list[tuple[int, str]] = []
    for verb, mode in tuple((verb, "show") for verb in _SHOW) + tuple((verb, "hide") for verb in _HIDE):
        for match in re.finditer(r"\b" + re.escape(verb) + r"\b", folded):
            marks.append((match.start(), mode))
    if "muzyk" not in folded and "piosen" not in folded:
        if "wlacz" in folded and "glos" not in folded:
            marks.append((folded.find("wlacz"), "show"))
        if "wylacz" in folded:
            marks.append((folded.find("wylacz"), "hide"))
    marks.sort()
    return marks


def _nouns(folded: str) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    seen: set[str] = set()
    for needle, name in _NOUNS:
        place = folded.find(needle)
        if place < 0 or name in seen:
            continue
        seen.add(name)
        found.append((place, name))
    found.sort()
    return found


def _content(name: str, text: str) -> tuple[str, str]:
    if name == "weather":
        from mirror.voice.intelligence.tools import weather

        return _TITLES[name], weather.answer(text).speech
    if name == "calendar":
        from mirror.voice.actions import calendar_speech

        return _TITLES[name], calendar_speech()
    from mirror.voice.actions import tasks_speech

    return _TITLES[name], tasks_speech()
