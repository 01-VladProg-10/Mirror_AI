"""Pogoda z Open-Meteo: teraz, doby, godziny, słońce i parasol."""

import re
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings

from mirror.polish_time import MONTHS
from mirror.voice.intelligence.textutil import fold
from mirror.voice.intelligence.tools import ToolResult
from mirror.voice.intelligence.tools.client import ToolError, get_json

_CACHE: dict[str, tuple[float, dict]] = {}
_CACHE_SECONDS = 600
_GEO_CACHE: dict[str, tuple[float, float, str] | None] = {}

_LOCATIVE = {
    "warszawie": "Warszawa",
    "krakowie": "Kraków",
    "wroclawiu": "Wrocław",
    "gdansku": "Gdańsk",
    "poznaniu": "Poznań",
    "lodzi": "Łódź",
    "lublinie": "Lublin",
    "szczecinie": "Szczecin",
    "katowicach": "Katowice",
    "bydgoszczy": "Bydgoszcz",
}
_SPOKEN = {
    "Warszawa": "Warszawie",
    "Kraków": "Krakowie",
    "Wrocław": "Wrocławiu",
    "Gdańsk": "Gdańsku",
    "Poznań": "Poznaniu",
    "Łódź": "Łodzi",
    "Lublin": "Lublinie",
    "Szczecin": "Szczecinie",
    "Katowice": "Katowicach",
    "Bydgoszcz": "Bydgoszczy",
}
_SKIP = {
    "domu",
    "pracy",
    "nocy",
    "ciagu",
    "sumie",
    "ogole",
    "tej",
    "tym",
    "polsce",
    "kraju",
    "miescie",
    "weekend",
    "tygodniu",
    "roku",
    "dniu",
}
_NUMBERS = {
    "jeden": 1,
    "dwa": 2,
    "trzy": 3,
    "cztery": 4,
    "piec": 5,
    "szesc": 6,
}


def home_today_speech() -> str:
    result = answer("Jaka będzie dzisiaj pogoda?")
    return result.speech


def answer(text: str) -> ToolResult:
    place, missing = _place(text)
    if missing:
        return ToolResult(missing, uncertain=True, ok=False)
    try:
        payload = _forecast(place[0], place[1])
    except (ToolError, KeyError, IndexError, TypeError, ValueError):
        return ToolResult(
            "Nie mogę teraz sprawdzić pogody. Brak połączenia z serwisem prognozy.",
            uncertain=True,
            ok=False,
        )
    offset = _day_offset(text)
    kind = _kind(text)
    try:
        speech = _speak(payload, place[2], offset, kind)
    except (KeyError, IndexError, TypeError, ValueError):
        return ToolResult(
            "Serwis pogody zwrócił niepełne dane.",
            uncertain=True,
            ok=False,
        )
    return ToolResult(speech, sources=[_source()])


def phrase_for_code(code: int) -> str:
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


def _speak(payload: dict, where: str, offset: int, kind: str) -> str:
    if kind == "sun":
        daily = payload["daily"]
        rise = _clock(daily["sunrise"][offset])
        sett = _clock(daily["sunset"][offset])
        return f"{_when(offset)} w {where} słońce wschodzi o {rise} i zachodzi o {sett}."
    if kind == "hourly":
        return _hourly(payload, where)
    if kind == "current":
        return _current(payload, where)
    if kind == "rain":
        return _rain(payload, where, offset)
    daily = payload["daily"]
    low = round(float(daily["temperature_2m_min"][offset]))
    high = round(float(daily["temperature_2m_max"][offset]))
    code = int(daily["weather_code"][offset])
    when = _when(offset)
    if offset == 0:
        return (
            f"Dziś w {where} będzie {phrase_for_code(code)}. "
            f"Temperatura od {low} do {high} stopni."
        )
    day = _calendar_day(offset)
    return (
        f"{when}, {day}, w {where} będzie {phrase_for_code(code)}. "
        f"Temperatura od {low} do {high} stopni."
    )


def _current(payload: dict, where: str) -> str:
    current = payload["current"]
    temperature = round(float(current["temperature_2m"]))
    feels = round(float(current["apparent_temperature"]))
    humidity = round(float(current["relative_humidity_2m"]))
    wind = round(float(current["wind_speed_10m"]))
    clouds = round(float(current["cloud_cover"]))
    code = int(current["weather_code"])
    return (
        f"Teraz w {where} jest {phrase_for_code(code)}. "
        f"Temperatura {_degrees(temperature)}, odczuwalna {_degrees(feels)}. "
        f"Wilgotność {humidity} procent, wiatr {wind} kilometrów na godzinę, "
        f"zachmurzenie {clouds} procent."
    )


def _hourly(payload: dict, where: str) -> str:
    hourly = payload["hourly"]
    times = hourly["time"]
    temperatures = hourly["temperature_2m"]
    start = _hour_index(times)
    parts = []
    for index in range(start, min(start + 4, len(times))):
        clock = _clock(times[index])
        temperature = round(float(temperatures[index]))
        parts.append(f"{clock} około {_degrees(temperature)}")
    return f"W najbliższych godzinach w {where}: " + ", ".join(parts) + "."


def _rain(payload: dict, where: str, offset: int) -> str:
    daily = payload["daily"]
    chance = round(float(daily["precipitation_probability_max"][offset]))
    code = int(daily["weather_code"][offset])
    wet = chance >= 40 or code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99)
    when = "Dziś" if offset == 0 else _when(offset)
    if wet:
        return (
            f"{when} w {where} może padać. Szansa opadów około {chance} procent. "
            "Weź parasol."
        )
    return (
        f"{when} w {where} raczej nie będzie padać. "
        f"Szansa opadów około {chance} procent."
    )


def _forecast(latitude: float, longitude: float) -> dict:
    key = f"{latitude:.3f},{longitude:.3f}"
    cached = _CACHE.get(key)
    now = time.monotonic()
    if cached and now - cached[0] < _CACHE_SECONDS:
        return cached[1]
    url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={latitude}&longitude={longitude}"
        "&current=temperature_2m,apparent_temperature,relative_humidity_2m,"
        "wind_speed_10m,cloud_cover,weather_code"
        "&hourly=temperature_2m,precipitation_probability,weather_code"
        "&daily=weather_code,temperature_2m_max,temperature_2m_min,"
        "precipitation_probability_max,sunrise,sunset"
        "&timezone=Europe%2FWarsaw&forecast_days=7"
    )
    payload = get_json(url, timeout=6)
    _CACHE[key] = (now, payload)
    return payload


_COORDS = {
    "warszawa": (52.2297, 21.0122, "Warszawie"),
    "krakow": (50.0647, 19.9450, "Krakowie"),
    "wroclaw": (51.1079, 17.0385, "Wrocławiu"),
    "gdansk": (54.3520, 18.6466, "Gdańsku"),
    "poznan": (52.4064, 16.9252, "Poznaniu"),
    "lodz": (51.7592, 19.4560, "Łodzi"),
    "lublin": (51.2465, 22.5684, "Lublinie"),
    "szczecin": (53.4285, 14.5528, "Szczecinie"),
    "katowice": (50.2649, 19.0238, "Katowicach"),
    "bydgoszcz": (53.1235, 18.0084, "Bydgoszczy"),
}


def _place(text: str) -> tuple[tuple[float, float, str], str]:
    home = (settings.WEATHER_LATITUDE, settings.WEATHER_LONGITUDE, settings.WEATHER_PLACE)
    folded = fold(text)
    if any(word in folded for word in ("u mnie", "tutaj", " w domu")):
        return home, ""
    match = re.search(r"\bw\s+([a-z]{3,})", folded)
    if not match or match.group(1) in _SKIP:
        return home, ""
    token = match.group(1)
    name = _LOCATIVE.get(token, token)
    known = _COORDS.get(fold(name))
    if known:
        return known, ""
    found = _geocode(name)
    if found is None:
        return home, f"Nie znalazłem miejscowości {name}."
    latitude, longitude, official = found
    return (latitude, longitude, _SPOKEN.get(official, official)), ""


def _geocode(name: str) -> tuple[float, float, str] | None:
    key = fold(name)
    if key in _GEO_CACHE:
        return _GEO_CACHE[key]
    url = (
        "https://geocoding-api.open-meteo.com/v1/search?name="
        + urllib_quote(name)
        + "&count=1&language=pl&format=json"
    )
    try:
        payload = get_json(url, timeout=6)
    except ToolError:
        _GEO_CACHE[key] = None
        return None
    results = payload.get("results") or []
    if not results:
        _GEO_CACHE[key] = None
        return None
    top = results[0]
    official = str(top.get("name") or name)
    if key[:4] not in fold(official) and fold(official)[:4] not in key:
        _GEO_CACHE[key] = None
        return None
    found = (float(top["latitude"]), float(top["longitude"]), official)
    _GEO_CACHE[key] = found
    return found


def urllib_quote(value: str) -> str:
    from urllib.parse import quote

    return quote(value)


def _kind(text: str) -> str:
    folded = fold(text)
    if "wschod" in folded or "zachod slonc" in folded or "slonca" in folded:
        return "sun"
    if "godzinow" in folded:
        return "hourly"
    if any(word in folded for word in ("parasol", "pada", "deszcz")):
        return "rain"
    if "teraz" in folded or "aktualnie" in folded or "w tej chwili" in folded:
        return "current"
    if any(word in folded for word in ("bedzie", "dzisiaj", "dzis", "jutro", "pojutrze", "za ")):
        return "daily"
    return "current"


def _day_offset(text: str) -> int:
    folded = fold(text)
    if "pojutrze" in folded:
        return 2
    if "jutro" in folded:
        return 1
    match = re.search(r"za\s+(\d+|jeden|dwa|trzy|cztery|piec|szesc)\s+dni", folded)
    if not match:
        return 0
    raw = match.group(1)
    offset = int(raw) if raw.isdigit() else _NUMBERS[raw]
    return min(offset, 6)


def _when(offset: int) -> str:
    if offset == 0:
        return "Dziś"
    if offset == 1:
        return "Jutro"
    if offset == 2:
        return "Pojutrze"
    return f"Za {offset} dni"


def _calendar_day(offset: int) -> str:
    target = date.today() + timedelta(days=offset)
    return f"{target.day} {MONTHS[target.month - 1]}"


def _degrees(value: int) -> str:
    number = abs(int(value))
    if number == 1:
        unit = "stopień"
    elif number % 10 in (2, 3, 4) and number not in (12, 13, 14):
        unit = "stopnie"
    else:
        unit = "stopni"
    return f"{int(value)} {unit}"


def _clock(value: str) -> str:
    return str(value)[11:16]


def _hour_index(times: list) -> int:
    current = datetime.now(ZoneInfo("Europe/Warsaw")).strftime("%Y-%m-%dT%H")
    for index, stamp in enumerate(times):
        if str(stamp).startswith(current):
            return index
    return 0


def _source() -> dict:
    return {
        "title": "Open-Meteo",
        "source": "https://open-meteo.com/",
        "updated_at": date.today().isoformat(),
    }
