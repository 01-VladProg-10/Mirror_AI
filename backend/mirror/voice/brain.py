import json

SYSTEM_PROMPT = """Jesteś mózgiem inteligentnego lustra. Użytkownik mówi po polsku.
Zwróć wyłącznie JSON bez markdown:
{"reply":"krótka odpowiedź","actions":[{"name":"NAZWA","value":""}]}
Dozwolone name: greet, get_time, get_weather, set_brightness, set_volume, music, show_calendar, show_tasks.
value to liczba 0-100 dla jasności i głośności, on/off/pause dla music, a w pozostałych akcjach pusty string.
Nie wymyślaj godziny, pogody, kalendarza ani zadań. Przy tych prośbach reply zostaw puste.
Nie przedstawiaj przypuszczeń jako faktów. Gdy nie znasz odpowiedzi, zostaw reply puste.
Pogodę, godzinę i obliczenia uzupełniają narzędzia. Nie wpisuj własnych liczb.
Zwiększ to +15 wobec podanego stanu, zmniejsz to -15. Trzymaj wartość w zakresie 0-100.
Wybierz jedną akcję pasującą do OSTATNIEJ wypowiedzi, nie do przykładu.
Przykłady:
Stan: głośność 50, jasność 70. Użytkownik: Hejka kolego.
{"reply":"Hejka. Słucham.","actions":[{"name":"greet","value":""}]}
Stan: głośność 50, jasność 70. Użytkownik: Która jest godzina?
{"reply":"","actions":[{"name":"get_time","value":""}]}
Stan: głośność 50, jasność 70. Użytkownik: Jaka będzie dzisiaj pogoda?
{"reply":"","actions":[{"name":"get_weather","value":""}]}
Stan: głośność 50, jasność 70. Użytkownik: Zwiększ jasność ekranu.
{"reply":"","actions":[{"name":"set_brightness","value":"85"}]}
Stan: głośność 40, jasność 70. Użytkownik: Ścisz.
{"reply":"","actions":[{"name":"set_volume","value":"25"}]}
Stan: głośność 50, jasność 70. Użytkownik: Włącz muzykę.
{"reply":"","actions":[{"name":"music","value":"on"}]}
Stan: głośność 50, jasność 70. Użytkownik: Otwórz kalendarz.
{"reply":"","actions":[{"name":"show_calendar","value":""}]}
Stan: głośność 50, jasność 70. Użytkownik: Co mam dzisiaj do zrobienia?
{"reply":"","actions":[{"name":"show_tasks","value":""}]}
"""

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


class Bielik:
    def __init__(self) -> None:
        self._ready = False

    def load(self) -> None:
        from mirror.voice import llama_server

        llama_server.ensure_started()
        self._ready = True

    def interpret(self, text: str, volume: int, brightness: int) -> dict:
        if not self._ready:
            self.load()
        from mirror.voice import llama_server

        user = f"Stan: głośność {volume}, jasność {brightness}. Użytkownik: {text}"
        raw = llama_server.complete(SYSTEM_PROMPT, user)
        try:
            return normalize_decision(json.loads(extract_json(raw)))
        except (json.JSONDecodeError, ValueError, TypeError):
            return decision_from_keywords(text)

    def reply_grounded(self, question: str, data: str, conversation: str) -> dict:
        if not self._ready:
            self.load()
        from mirror.voice import llama_server
        from mirror.voice.intelligence.prompt import GROUNDED_PROMPT

        user = f"{conversation}\n{data}\nPytanie: {question}"
        raw = llama_server.complete(GROUNDED_PROMPT, user)
        try:
            payload = json.loads(extract_json(raw))
        except (json.JSONDecodeError, ValueError, TypeError):
            return {"reply": "Nie mam wystarczających danych.", "uncertain": True}
        if not isinstance(payload, dict):
            return {"reply": "Nie mam wystarczających danych.", "uncertain": True}
        reply = str(payload.get("reply", "")).strip()
        if not reply:
            return {"reply": "Nie mam wystarczających danych.", "uncertain": True}
        return {"reply": reply, "uncertain": bool(payload.get("uncertain", False))}


def extract_json(raw: str) -> str:
    start = raw.find("{")
    end = raw.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("Brak JSON.")
    return raw[start : end + 1]


def normalize_decision(data: dict) -> dict:
    if not isinstance(data, dict):
        raise TypeError("Oczekiwano obiektu.")
    reply = str(data.get("reply", "")).strip()
    actions = []
    incoming = data.get("actions") or []
    if isinstance(incoming, dict):
        incoming = [incoming]
    for item in incoming:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "")).strip()
        if name not in ALLOWED:
            continue
        value = item.get("value")
        actions.append({"name": name, "value": "" if value is None else str(value).strip()})
        break
    if not actions:
        raise ValueError("Brak akcji.")
    return {"reply": reply, "actions": actions}


def decision_from_keywords(text: str) -> dict:
    folded = text.lower()
    if "pogod" in folded:
        return bare("get_weather")
    if any(word in folded for word in ("godzin", "która jest", "ktora jest", "jaki dzień", "jaki dzien")):
        return bare("get_time")
    if "kalendarz" in folded:
        return bare("show_calendar")
    if any(word in folded for word in ("zadani", "do zrobienia", "plan dnia")):
        return bare("show_tasks")
    if any(word in folded for word in ("muzyk", "piosen")):
        if any(word in folded for word in ("wyłącz", "wylacz", "zatrzymaj", "stop")):
            return bare("music", "off")
        if any(word in folded for word in ("pauz", "wstrzymaj")):
            return bare("music", "pause")
        return bare("music", "on")
    if any(word in folded for word in ("jasno", "ekran", "przyciemn", "rozjaś")):
        return bare("set_brightness", "")
    if any(word in folded for word in ("głoś", "glos", "głos", "dźwięk", "dzwiek", "ścisz", "scisz")):
        return bare("set_volume", "")
    return {"reply": "Słucham.", "actions": [{"name": "greet", "value": ""}]}


def bare(name: str, value: str = "") -> dict:
    return {"reply": "", "actions": [{"name": name, "value": value}]}


bielik = Bielik()
