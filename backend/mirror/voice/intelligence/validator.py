"""Ostatnia kontrola odpowiedzi zanim trafi do mowy."""

from mirror.voice.intelligence.textutil import sanitize


def guard(reply: str, uncertain: bool) -> tuple[str, bool]:
    clean = " ".join(sanitize(reply).split())
    if not clean:
        return "Nie mam wystarczających danych, żeby odpowiedzieć.", True
    return clean[:700], uncertain
