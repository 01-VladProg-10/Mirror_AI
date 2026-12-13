"""Dokumenty i pamięć dostępne z poziomu aplikacji, obok głosu."""

import json
import logging

from django.views.decorators.http import require_http_methods

from mirror.voice.http import voice_payload
from mirror.voice.intelligence.engine import get_assistant
from mirror.voice.intelligence.textutil import looks_secret

logger = logging.getLogger("mirror.voice")


@require_http_methods(["GET", "POST"])
def documents(request):
    assistant = get_assistant()
    if request.method == "GET":
        return voice_payload({"documents": assistant.knowledge.list_documents()})
    payload, error = _body(request)
    if error:
        return error
    title = str(payload.get("title") or "Dokument").strip()
    text = str(payload.get("text") or "")
    source = str(payload.get("source") or "api")
    try:
        document_id = assistant.knowledge.add_text(title, text, source=source, fmt="txt")
    except ValueError as exc:
        return voice_payload({"ok": False, "error": str(exc)}, 400)
    return voice_payload({"ok": True, "id": document_id})


@require_http_methods(["GET", "POST", "DELETE"])
def document_detail(request, document_id: int):
    assistant = get_assistant()
    if request.method == "DELETE":
        if not assistant.knowledge.delete(document_id):
            return voice_payload({"ok": False, "error": "Nie ma takiego dokumentu."}, 404)
        return voice_payload({"ok": True})
    if request.method == "GET":
        document = assistant.knowledge.get_document(document_id)
        if document is None:
            return voice_payload({"ok": False, "error": "Nie ma takiego dokumentu."}, 404)
        return voice_payload(document)
    payload, error = _body(request)
    if error:
        return error
    try:
        assistant.knowledge.update(
            document_id,
            str(payload.get("text") or ""),
            title=str(payload["title"]) if payload.get("title") else None,
        )
    except ValueError as exc:
        return voice_payload({"ok": False, "error": str(exc)}, 400)
    return voice_payload({"ok": True})


@require_http_methods(["GET", "POST"])
def memories(request):
    if request.method == "POST":
        payload, error = _body(request)
        if error:
            return error
        content = str(payload.get("content") or "").strip()
        if not content or looks_secret(content):
            return voice_payload({"ok": False, "error": "Nie zapisuję pustych ani wrażliwych danych."}, 400)
        kind = str(payload.get("kind") or "long")
        if kind not in {"long", "preference", "knowledge", "task"}:
            return voice_payload({"ok": False, "error": "Niepoprawny rodzaj pamięci."}, 400)
        saved = get_assistant().memory.remember(
            kind,
            content,
            key=str(payload.get("key") or ""),
            source="api",
        )
        if not saved:
            return voice_payload({"ok": False, "error": "Nie zapisuję pustych ani wrażliwych danych."}, 400)
        return voice_payload({"ok": True})
    return voice_payload({"memories": get_assistant().memory.list_memories()})


@require_http_methods(["DELETE"])
def memory_detail(request, memory_id: int):
    if not get_assistant().memory.delete(memory_id):
        return voice_payload({"ok": False, "error": "Nie ma takiej pamięci."}, 404)
    return voice_payload({"ok": True})


def _body(request):
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, voice_payload({"ok": False, "error": "Niepoprawne dane."}, 400)
    if not isinstance(payload, dict):
        return None, voice_payload({"ok": False, "error": "Niepoprawne dane."}, 400)
    return payload, None
