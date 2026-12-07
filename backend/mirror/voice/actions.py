import json
import re

from django.conf import settings
from django.utils import timezone

from mirror.polish_time import polish_now

ALLOWED = {
    "greet",
    "get_time",
    "get_weather",
    "set_brightness",
    "set_volume",
    "music",
    "show_calendar",
    "show_tasks",
}


def execute(decision: dict, transcript: str, volume: int, brightness: int) -> dict:
    speeches: list[str] = []
    client: list[dict] = []
    for action in decision.get("actions", [])[:1]:
        name = action.get("name")
        if name == "greet":
            speeches.append(decision.get("reply") or "Słucham.")
        elif name == "get_time":
            speeches.append(polish_now()["speech"])
        elif name == "get_weather":
            speeches.append(weather_speech())
        elif name == "set_volume":
            level = resolve_level(action.get("value", ""), volume, transcript)
            speeches.append(level_speech("Głośność", level, volume, transcript))
            client.append({"name": "set_volume", "value": level})
        elif name == "set_brightness":
            level = resolve_level(action.get("value", ""), brightness, transcript)
            speeches.append(level_speech("Jasność", level, brightness, transcript))
            client.append({"name": "set_brightness", "value": level})
        elif name == "music":
            mode = music_mode(str(action.get("value", "")), transcript)
            speeches.append(music_speech(mode))
            client.append({"name": "music", "value": mode})
        elif name == "show_calendar":
            body = calendar_speech()
            speeches.append(body)
            client.append({"name": "show_calendar", "title": "Kalendarz", "body": body})
        elif name == "show_tasks":
            body = tasks_speech()
            speeches.append(body)
            client.append({"name": "show_tasks", "title": "Na dziś", "body": body})

    reply = " ".join(part for part in speeches if part).strip()
    if not reply:
        reply = (decision.get("reply") or "").strip() or "Słucham."
    return {"reply": reply, "actions": client}


def resolve_level(raw, current: int, transcript: str) -> int:
    match = re.search(r"\d{1,3}", str(raw))
    if match:
        return clamp(int(match.group(0)))
    return adjust_level(transcript, current)


def adjust_level(text: str, current: int) -> int:
    folded = text.lower()
    match = re.search(r"\b(\d{1,3})\b", folded)
    if match:
        return clamp(int(match.group(1)))
    if any(word in folded for word in ("zmniejsz", "ścisz", "scisz", "przyciemn", "ciszej")):
        return clamp(current - 15)
    if any(
        word in folded
        for word in ("zwiększ", "zwieksz", "podgłoś", "podglos", "głośniej", "glosniej", "rozjaś", "rozjas")
    ):
        return clamp(current + 15)
    return clamp(current)


def clamp(value: int) -> int:
    return max(0, min(100, int(value)))


def level_speech(label: str, level: int, previous: int, transcript: str) -> str:
    folded = transcript.lower()
    raising = any(word in folded for word in ("zwiększ", "zwieksz", "podgłoś", "podglos", "głośniej", "rozjaś"))
    lowering = any(word in folded for word in ("zmniejsz", "ścisz", "scisz", "przyciemn", "ciszej"))
    if level == previous and raising and level == 100:
        return f"{label} jest już maksymalna."
    if level == previous and lowering and level == 0:
        return f"{label} jest już minimalna."
    return f"Ustawiam {label.lower()} na {level}."


def music_mode(raw: str, transcript: str) -> str:
    token = raw.strip().lower()
    if token in {"on", "off", "pause"}:
        return token
    folded = transcript.lower()
    if any(word in folded for word in ("wyłącz", "wylacz", "zatrzymaj", "stop")):
        return "off"
    if any(word in folded for word in ("pauz", "wstrzymaj")):
        return "pause"
    return "on"


def music_speech(mode: str) -> str:
    if mode == "off":
        return "Wyłączam muzykę."
    if mode == "pause":
        return "Wstrzymuję muzykę."
    return "Włączam muzykę."


def calendar_speech() -> str:
    titles = titles_for_today(settings.BASE_DIR / "data" / "calendar.json", "events")
    if not titles:
        return "Dziś nie masz nic w kalendarzu."
    return "Dziś w kalendarzu: " + ", ".join(titles) + "."


def tasks_speech() -> str:
    titles = titles_for_today(settings.BASE_DIR / "data" / "tasks.json", "tasks")
    if not titles:
        return "Na dziś nie masz zapisanych zadań."
    return "Na dziś: " + ", ".join(titles) + "."


def titles_for_today(path, key: str) -> list[str]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    today = timezone.localdate().isoformat()
    titles = []
    for item in data.get(key, []):
        if not isinstance(item, dict):
            continue
        title = str(item.get("title", "")).strip()
        when = str(item.get("date", "")).strip()
        if title and (not when or when == today):
            titles.append(title)
    return titles


def weather_speech() -> str:
    import urllib.error
    import urllib.request

    query = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={settings.WEATHER_LATITUDE}&longitude={settings.WEATHER_LONGITUDE}"
        "&daily=weather_code,temperature_2m_max,temperature_2m_min"
        "&timezone=Europe%2FWarsaw&forecast_days=1"
    )
    request = urllib.request.Request(query, headers={"User-Agent": "mirror-local"})
    try:
        with urllib.request.urlopen(request, timeout=6) as response:
            payload = json.loads(response.read().decode("utf-8"))
        daily = payload["daily"]
        code = int(daily["weather_code"][0])
        low = round(float(daily["temperature_2m_min"][0]))
        high = round(float(daily["temperature_2m_max"][0]))
    except (OSError, urllib.error.URLError, KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError):
        return "Nie mogę teraz sprawdzić pogody. Brak połączenia z serwisem prognozy."
    return (
        f"Dziś w {settings.WEATHER_PLACE} będzie {weather_phrase(code)}. "
        f"Temperatura od {low} do {high} stopni."
    )


def weather_phrase(code: int) -> str:
    if code == 0:
        return "bezchmurnie"
    if code in (1, 2):
        return "z niewielkim zachmurzeniem"
    if code == 3:
        return "pochmurno"
    if code in (45, 48):
        return "mgliście"
    if code in (51, 53, 55, 56, 57):
        return "z mżawką"
    if code in (61, 63, 65, 66, 67, 80, 81, 82):
        return "deszczowo"
    if code in (71, 73, 75, 77, 85, 86):
        return "śnieżnie"
    if code in (95, 96, 99):
        return "burzowo"
    return "zmiennie"
