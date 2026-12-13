"""Widżety na ekranie lustra: pogoda, kalendarz i zadania."""

from mirror.voice.intelligence.textutil import fold
from mirror.voice.intelligence.tools import ToolResult

_SHOW = ("pokaz", "wyswietl", "dodaj", "otworz")
_HIDE = ("usun", "schowaj", "ukryj", "zdejmij")
_NOUNS = (
    ("pogod", "weather"),
    ("kalendarz", "calendar"),
    ("do zrobienia", "tasks"),
    ("zadani", "tasks"),
)
_TITLES = {"weather": "Pogoda", "calendar": "Kalendarz", "tasks": "Na dziś"}
_HIDE_SPEECH = {
    "weather": "Usuwam pogodę z ekranu.",
    "calendar": "Usuwam kalendarz z ekranu.",
    "tasks": "Usuwam zadania z ekranu.",
}


def operations(text: str) -> list[tuple[str, str]]:
    folded = fold(text)
    if any(phrase in folded for phrase in ("zapamiet", "w pamieci", "z pamieci", "pamietasz")):
        return []
    marks = _marks(folded)
    nouns = _nouns(folded)
    if not marks and "do zrobienia" in folded:
        marks = [(0, "show")]
    if not marks:
        return []
    if not nouns and any(mode == "hide" for _, mode in marks):
        if any(word in folded for word in ("wszystk", "widzet", "widget")):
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


def answer(text: str) -> ToolResult:
    ops = operations(text)
    if not ops or ops == [("ask", "")]:
        return ToolResult(
            "Który widżet pokazać: pogodę, kalendarz czy zadania?",
            uncertain=True,
            ok=False,
        )
    speeches: list[str] = []
    actions: list[dict] = []
    for mode, name in ops:
        if mode == "hide":
            speeches.append(_HIDE_SPEECH[name])
            actions.append({"name": "hide_widget", "widget": name})
            continue
        title, body = _content(name, text)
        speeches.append(body)
        actions.append({"name": "show_widget", "widget": name, "title": title, "body": body})
    return ToolResult(" ".join(speeches), actions=actions)


def _marks(folded: str) -> list[tuple[int, str]]:
    marks: list[tuple[int, str]] = []
    for verb, mode in tuple((verb, "show") for verb in _SHOW) + tuple((verb, "hide") for verb in _HIDE):
        start = 0
        while True:
            place = folded.find(verb, start)
            if place < 0:
                break
            marks.append((place, mode))
            start = place + len(verb)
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
