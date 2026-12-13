import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone

from mirror.polish_time import polish_now
from mirror.voice.intelligence.textutil import fold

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

_ONES = {
    "zero": 0, "jeden": 1, "jedna": 1, "dwa": 2, "dwie": 2,
    "trzy": 3, "cztery": 4, "piec": 5, "szesc": 6, "siedem": 7,
    "osiem": 8, "dziewiec": 9,
}
_TENS = {
    "dziesiec": 10, "jedenascie": 11, "dwanascie": 12,
    "trzynascie": 13, "czternascie": 14, "pietnascie": 15,
    "szesnascie": 16, "siedemnascie": 17, "osiemnascie": 18,
    "dziewietnascie": 19, "dwadziescia": 20, "trzydziesci": 30,
    "czterdziesci": 40, "piecdziesiat": 50, "piedziesiat": 50,
    "szescdziesiat": 60, "siedemdziesiat": 70,
    "osiemdziesiat": 80, "dziewiecdziesiat": 90,
    "sto": 100,
}


def polish_number(words: str) -> int | None:
    """Read a Polish percentage from digits or one/two spoken number words."""
    tokens = re.findall(r"[a-z0-9]+", fold(words))
    if not tokens:
        return None
    if tokens[0].isdigit():
        return int(tokens[0])
    first = tokens[0]
    second = tokens[1] if len(tokens) > 1 else ""
    if first in _TENS:
        base = _TENS[first]
        return base + _ONES[second] if base in range(20, 100, 10) and second in _ONES else base
    if first == "piec" and second == "dziesiat":
        return 50
    return _ONES.get(first)


def _spoken_level_after(text: str, marker: str) -> int | None:
    match = re.search(r"\b" + marker + r"\s+([a-z0-9]+)(?:\s+([a-z]+))?", text)
    if not match:
        return None
    return polish_number(" ".join(part for part in match.groups() if part))


def device_command(text: str, volume: int, brightness: int) -> dict | None:
    """Resolve clear spoken controls without relying on the language model."""
    spoken = " ".join(fold(text).split()).strip(" .!?,")
    if re.match(r"^(?:jak|dlaczego|co znaczy|powiedzialem|wspomnialem|czy slowo)\b", spoken):
        return None
    volume_words = bool(re.search(r"\b(?:glosnosc|glosniej|ciszej|scisz|podglos\w*|wycisz\w*|dzwiek|glos|mow)\b", spoken))
    brightness_words = bool(re.search(r"\b(?:jasnosc|jasniej|przyciemn\w*|rozjasn\w*|ekran)\b", spoken))
    if volume_words and brightness_words:
        return {"reply": "Podaj osobno polecenie głośności i jasności.", "actions": []}
    target = ""
    if volume_words:
        target = "volume"
    elif brightness_words:
        target = "brightness"
    if not target:
        return None
    if target == "volume" and re.search(r"\b(?:wycisz|wylacz glos)\b", spoken):
        return {"reply": "Wyciszam.", "actions": [{"name": "set_volume", "value": 0}]}
    if target == "volume" and re.search(r"\b(?:wlacz dzwiek|przywroc glos|wylacz wyciszenie)\b", spoken):
        return {"reply": "Włączam dźwięk.", "actions": [{"name": "restore_volume"}]}
    if not re.search(r"\b(?:ustaw|zwieksz\w*|zmniejsz\w*|scisz\w*|podglos\w*|glosniej|ciszej|przyciemn\w*|rozjasn\w*|mow\w*|wlacz|wylacz)\b", spoken):
        return None
    current = volume if target == "volume" else brightness
    if re.search(r"\bna maksimum\b", spoken):
        level = 100
    elif re.search(r"\bna minimum\b", spoken):
        level = 0
    else:
        exact = _spoken_level_after(spoken, "na")
        delta = _spoken_level_after(spoken, "o")
        if exact is not None:
            level = exact
        else:
            if "ustaw" in spoken and re.search(r"\bna\b", spoken):
                return {"reply": "Nie zrozumiałem wartości. Podaj liczbę od zera do stu procent.", "actions": []}
            step = delta if delta is not None else 10
            if re.search(r"\b(?:zmniejsz\w*|scisz\w*|ciszej|przyciemn\w*)\b", spoken):
                level = current - step
            elif re.search(r"\b(?:zwieksz\w*|podglos\w*|glosniej|rozjasn\w*)\b", spoken):
                level = current + step
            else:
                return None
    level = clamp(level)
    label = "Głośność" if target == "volume" else "Jasność ekranu"
    return {"reply": f"{label} ustawiona na {level} procent.",
            "actions": [{"name": "set_volume" if target == "volume" else "set_brightness", "value": level}]}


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
    spoken = polish_number(str(raw))
    if spoken is not None:
        return clamp(spoken)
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


def calendar_data() -> dict:
    """Read the existing calendar file for the on-screen widget."""
    now = datetime.now(ZoneInfo("Europe/Warsaw"))
    path = settings.BASE_DIR / "data" / "calendar.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    events = raw.get("events", []) if isinstance(raw, dict) else []
    today: list[dict] = []
    upcoming: list[dict] = []
    for item in events if isinstance(events, list) else []:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()[:160]
        if not title:
            continue
        date_text = str(item.get("date") or "").strip()
        time_text = str(item.get("time") or "").strip()
        start = str(item.get("start") or item.get("datetime") or "").strip()
        if start:
            try:
                instant = datetime.fromisoformat(start.replace("Z", "+00:00"))
                if instant.tzinfo is None:
                    instant = instant.replace(tzinfo=ZoneInfo("Europe/Warsaw"))
                local = instant.astimezone(ZoneInfo("Europe/Warsaw"))
                date_text, time_text = local.date().isoformat(), local.strftime("%H:%M")
            except ValueError:
                continue
        if not date_text:
            date_text = now.date().isoformat()
        try:
            event_date = datetime.fromisoformat(date_text).date()
        except ValueError:
            continue
        if time_text and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", time_text):
            time_text = ""
        entry = {"title": title, "date": event_date.isoformat(), "time": time_text}
        if event_date == now.date():
            today.append(entry)
        elif event_date > now.date():
            upcoming.append(entry)
    key = lambda event: (event["date"], event["time"] or "99:99", event["title"])
    return {"date": now.date().isoformat(), "today": sorted(today, key=key),
            "upcoming": sorted(upcoming, key=key)[:5]}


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
    from mirror.voice.intelligence.tools.weather import home_today_speech

    return home_today_speech()


def weather_phrase(code: int) -> str:
    from mirror.voice.intelligence.tools.weather import phrase_for_code

    return phrase_for_code(code)
