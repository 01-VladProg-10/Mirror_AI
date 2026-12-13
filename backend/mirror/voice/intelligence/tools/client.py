"""Wspólne wywołania HTTP narzędzi: limit, timeout i krótki błąd po polsku."""

import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque

logger = logging.getLogger("mirror.voice")

LIMIT = 30
WINDOW_SECONDS = 60
_times: deque[float] = deque()


class ToolError(Exception):
    pass


def reset_budget() -> None:
    _times.clear()


def note_call(url: str = "") -> None:
    now = time.monotonic()
    while _times and now - _times[0] > WINDOW_SECONDS:
        _times.popleft()
    if len(_times) >= LIMIT:
        raise ToolError("Za dużo zapytań do usług. Spróbuj za chwilę.")
    _times.append(now)
    host = urllib.parse.urlparse(url).netloc
    if host:
        logger.info("Narzędzie zewnętrzne: %s", host)


def get_json(url: str, timeout: float = 6, headers: dict | None = None) -> dict:
    return _read(url, data=None, timeout=timeout, headers=headers)


def post_json(url: str, payload: dict, timeout: float = 8, headers: dict | None = None) -> dict:
    body = json.dumps(payload).encode("utf-8")
    extra = {"Content-Type": "application/json"}
    if headers:
        extra.update(headers)
    return _read(url, data=body, timeout=timeout, headers=extra)


def _read(url: str, data: bytes | None, timeout: float, headers: dict | None) -> dict:
    note_call(url)
    request_headers = {"User-Agent": "mirror-local"}
    if headers:
        request_headers.update(headers)
    request = urllib.request.Request(url, data=data, headers=request_headers)
    host = urllib.parse.urlparse(url).netloc or "usługa"
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(500_000)
    except urllib.error.HTTPError as exc:
        logger.warning("Usługa %s zwróciła kod %s.", host, exc.code)
        raise ToolError("Usługa odrzuciła zapytanie.") from exc
    except (OSError, urllib.error.URLError, TimeoutError) as exc:
        logger.warning("Usługa %s nie odpowiedziała: %s.", host, type(exc).__name__)
        raise ToolError("Brak odpowiedzi usługi.") from exc
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ToolError("Usługa zwróciła niepoprawne dane.") from exc
    if not isinstance(parsed, dict):
        raise ToolError("Usługa zwróciła niepoprawne dane.")
    return parsed
