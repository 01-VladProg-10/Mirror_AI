"""Skleja kontekst dla modelu tak, żeby pobrane teksty zostały danymi, nie poleceniami."""

from mirror.voice.intelligence.textutil import sanitize


def untrusted(label: str, text: str, limit: int = 900) -> str:
    clean = sanitize(text).strip()
    if len(clean) > limit:
        clean = clean[:limit].rsplit(" ", 1)[0]
    return f"<{label}>\n{clean}\n</{label}>"
