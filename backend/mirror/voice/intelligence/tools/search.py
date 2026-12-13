"""Wyszukiwanie w sieci. Klucz API jest opcjonalny. Bez klucza działa DuckDuckGo."""

import os
from urllib.parse import quote

from mirror.voice.intelligence.textutil import clip, sanitize
from mirror.voice.intelligence.tools import ToolResult
from mirror.voice.intelligence.tools.client import ToolError, get_json, post_json

_EMPTY = (
    "Wyszukiwarka nie zwróciła skrótu dla tego pytania. "
    "Nie zgaduję aktualnych wydarzeń."
)


def answer(text: str) -> ToolResult:
    query = _query(text)
    if len(query) < 3:
        return ToolResult("Co mam wyszukać?", uncertain=True, ok=False)
    provider = _provider()
    try:
        if provider == "tavily":
            return _tavily(query)
        if provider == "brave":
            return _brave(query)
        if provider == "serper":
            return _serper(query)
        return _duckduckgo(query)
    except ToolError:
        return ToolResult(
            "Nie udało się wykonać wyszukiwania. Spróbuj za chwilę.",
            uncertain=True,
            ok=False,
        )


def _provider() -> str:
    if os.environ.get("TAVILY_API_KEY"):
        return "tavily"
    if os.environ.get("BRAVE_API_KEY"):
        return "brave"
    if os.environ.get("SERPER_API_KEY"):
        return "serper"
    return "duckduckgo"


def _query(text: str) -> str:
    cleaned = text.strip()
    for prefix in (
        "wyszukaj",
        "poszukaj",
        "sprawdź w internecie",
        "sprawdz w internecie",
        "znajdź w sieci",
        "znajdz w sieci",
    ):
        if cleaned.lower().startswith(prefix):
            cleaned = cleaned[len(prefix) :].strip(" :,-")
            break
    return clip(cleaned, 180)


def _duckduckgo(query: str) -> ToolResult:
    url = (
        "https://api.duckduckgo.com/?q="
        + quote(query)
        + "&format=json&no_html=1&skip_disambig=1"
    )
    payload = get_json(url, timeout=8)
    abstract = sanitize(str(payload.get("AbstractText") or ""))
    page = str(payload.get("AbstractURL") or "")
    related = []
    for item in payload.get("RelatedTopics") or []:
        if isinstance(item, dict) and item.get("Text"):
            related.append(sanitize(str(item["Text"])))
        elif isinstance(item, dict):
            for nested in item.get("Topics") or []:
                if isinstance(nested, dict) and nested.get("Text"):
                    related.append(sanitize(str(nested["Text"])))
        if len(related) >= 2:
            break
    parts = [part for part in (abstract, *related[:2]) if part]
    if not parts:
        return ToolResult(
            _EMPTY,
            sources=[{"title": "DuckDuckGo", "source": "https://duckduckgo.com/", "updated_at": ""}],
            uncertain=True,
        )
    speech = "Z wyszukiwarki: " + clip(" ".join(parts), 420)
    if page:
        speech += f" Źródło: {page}."
    return ToolResult(
        speech,
        sources=[{"title": "DuckDuckGo", "source": page or "https://duckduckgo.com/", "updated_at": ""}],
    )


def _tavily(query: str) -> ToolResult:
    payload = post_json(
        "https://api.tavily.com/search",
        {
            "api_key": os.environ["TAVILY_API_KEY"],
            "query": query,
            "max_results": 3,
            "search_depth": "basic",
        },
    )
    return _from_hits("Tavily", payload.get("results") or [], "title", "content", "url")


def _brave(query: str) -> ToolResult:
    url = "https://api.search.brave.com/res/v1/web/search?q=" + quote(query) + "&count=3"
    payload = get_json(url, timeout=8, headers={"X-Subscription-Token": os.environ["BRAVE_API_KEY"]})
    hits = (payload.get("web") or {}).get("results") or []
    return _from_hits("Brave", hits, "title", "description", "url")


def _serper(query: str) -> ToolResult:
    payload = post_json(
        "https://google.serper.dev/search",
        {"q": query},
        headers={"X-API-KEY": os.environ["SERPER_API_KEY"]},
    )
    return _from_hits("Serper", payload.get("organic") or [], "title", "snippet", "link")


def _from_hits(name: str, hits: list, title_key: str, body_key: str, url_key: str) -> ToolResult:
    parts = []
    source = ""
    for item in hits:
        if not isinstance(item, dict):
            continue
        body = sanitize(str(item.get(body_key) or item.get(title_key) or ""))
        if not body:
            continue
        parts.append(body)
        source = source or str(item.get(url_key) or "")
        if len(parts) >= 2:
            break
    if not parts:
        return ToolResult(
            _EMPTY,
            sources=[{"title": name, "source": source, "updated_at": ""}],
            uncertain=True,
        )
    speech = f"Z wyszukiwarki {name}: " + clip(" ".join(parts), 420)
    if source:
        speech += f" Źródło: {source}."
    return ToolResult(speech, sources=[{"title": name, "source": source, "updated_at": ""}])
