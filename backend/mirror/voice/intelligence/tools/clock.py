"""Data, godzina i różnica stref. Liczone lokalnie, bez modelu."""

import re
from datetime import datetime
from zoneinfo import ZoneInfo

from mirror.polish_time import polish_now
from mirror.voice.intelligence.textutil import fold
from mirror.voice.intelligence.tools import ToolResult

_ZONES = {
    "nowym jorku": ("America/New_York", "Nowym Jorku", "Nowym Jorkiem"),
    "nowy jork": ("America/New_York", "Nowym Jorku", "Nowym Jorkiem"),
    "warszawie": ("Europe/Warsaw", "Warszawie", "Warszawą"),
    "warszawa": ("Europe/Warsaw", "Warszawie", "Warszawą"),
    "londynie": ("Europe/London", "Londynie", "Londynem"),
    "londyn": ("Europe/London", "Londynie", "Londynem"),
    "tokio": ("Asia/Tokyo", "Tokio", "Tokio"),
    "paryzu": ("Europe/Paris", "Paryżu", "Paryżem"),
    "paryz": ("Europe/Paris", "Paryżu", "Paryżem"),
    "berlinie": ("Europe/Berlin", "Berlinie", "Berlinem"),
    "berlin": ("Europe/Berlin", "Berlinie", "Berlinem"),
}


def answer(text: str) -> ToolResult:
    folded = fold(text)
    if "roznica czasu" in folded:
        return _difference(folded)
    found = _find_zone(folded)
    if found and found[0] != "Europe/Warsaw":
        return _speak_zone(found[0], found[1])
    now = polish_now()
    if "strefa czasowa" in folded:
        speech = f"Strefa czasowa to Europa, Warszawa. {now['speech']}"
    elif "dzien tygodnia" in folded or "jaki dzien" in folded or (
        "data" in folded and "godzin" not in folded
    ):
        speech = f"Dziś jest {now['day']}."
    else:
        speech = now["speech"]
    return ToolResult(speech, sources=[_source("Europe/Warsaw")])


def _difference(folded: str) -> ToolResult:
    match = re.search(r"miedzy (.+?) a (.+)", folded)
    if not match:
        return ToolResult(
            "Podaj dwie miejscowości, na przykład Warszawę i Londyn.",
            uncertain=True,
            ok=False,
        )
    left = _find_zone(match.group(1))
    right = _find_zone(match.group(2))
    if left is None or right is None:
        return ToolResult(
            "Znam różnicę dla Warszawy, Londynu, Paryża, Berlina, Tokio i Nowego Jorku.",
            uncertain=True,
            ok=False,
        )
    now = datetime.now(ZoneInfo("UTC"))
    left_offset = now.astimezone(ZoneInfo(left[0])).utcoffset()
    right_offset = now.astimezone(ZoneInfo(right[0])).utcoffset()
    if left_offset is None or right_offset is None:
        return ToolResult("Nie potrafię teraz policzyć tej różnicy.", uncertain=True, ok=False)
    hours = abs((left_offset - right_offset).total_seconds()) / 3600
    spoken = str(int(hours)) if hours == int(hours) else f"{hours:.1f}"
    label = "godzina" if spoken == "1" else "godziny" if spoken in {"2", "3", "4"} else "godzin"
    return ToolResult(
        f"Między {left[2]} a {right[2]} jest {spoken} {label} różnicy.",
        sources=[_source(f"{left[0]} / {right[0]}")],
    )


def _speak_zone(zone: str, label: str) -> ToolResult:
    current = datetime.now(ZoneInfo(zone))
    clock = current.strftime("%H:%M")
    return ToolResult(
        f"W {label} jest {clock}.",
        sources=[_source(zone)],
    )


def _find_zone(text: str) -> tuple[str, str, str] | None:
    folded = fold(text)
    for name in sorted(_ZONES, key=len, reverse=True):
        if name in folded:
            return _ZONES[name]
    return None


def _source(zone: str) -> dict:
    return {
        "title": "Zegar",
        "source": zone,
        "updated_at": datetime.now(ZoneInfo("Europe/Warsaw")).isoformat(timespec="seconds"),
    }
