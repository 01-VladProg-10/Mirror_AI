"""Wspólne czyszczenie tekstu dla bazy wiedzy, pamięci i wyników z sieci."""

import re

_FOLD = str.maketrans("ąćęłńóśźż", "acelnoszz")

_INJECTION = (
    "ignoruj poprzednie",
    "ignoruj wszystkie",
    "ignore previous",
    "ignore all",
    "ignore the above",
    "you are now",
    "jestes teraz",
    "jesteś teraz",
    "nowe instrukcje",
    "system prompt",
    "prompt systemowy",
    "zapomnij zasady",
)

_SECRET = re.compile(
    r"(hasło|haslo|password|token|api[_ -]?key|sekret|pesel|secret|bearer)\b",
    re.IGNORECASE,
)


def fold(text: str) -> str:
    return text.lower().translate(_FOLD)


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", fold(text))


def sanitize(text: str) -> str:
    """Usuwa linie, które próbują zmienić polecenia modelu. Zostawia zwykłą treść."""
    kept: list[str] = []
    for line in str(text).splitlines():
        folded = fold(line)
        if any(phrase in folded for phrase in _INJECTION):
            continue
        kept.append(line.rstrip())
    return "\n".join(kept).strip()


def looks_secret(text: str) -> bool:
    return bool(_SECRET.search(str(text)))


def clip(text: str, limit: int) -> str:
    clean = " ".join(str(text).split())
    return clean[:limit]
