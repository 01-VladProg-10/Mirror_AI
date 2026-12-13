import json
import logging

from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST

from mirror.voice.errors import ModelsNotReady, VoiceError
from mirror.voice.pipeline import interpret_text, transcribe_wav
from mirror.voice.runtime import start_loading, status

logger = logging.getLogger("mirror.voice")


def voice_payload(data, code=200):
    return JsonResponse(data, status=code, json_dumps_params={"ensure_ascii": False})


@require_GET
def voice_status(request):
    start_loading()
    return voice_payload(status())


@require_GET
def widget_calendar(request):
    from mirror.voice.actions import calendar_data

    return voice_payload({"ok": True, "data": calendar_data()})


@require_POST
def voice_transcribe(request):
    start_loading()
    try:
        return voice_payload(transcribe_wav(request.body))
    except ModelsNotReady as exc:
        return voice_payload({"ok": False, "status": "loading", "error": str(exc)}, 503)
    except VoiceError as exc:
        return voice_payload({"ok": False, "error": str(exc)}, 400)
    except Exception:
        logger.exception("Rozpoznawanie mowy nie powiodło się.")
        return voice_payload({"ok": False, "error": "Nie udało się rozpoznać mowy."}, 500)


@require_POST
def voice_interpret(request):
    start_loading()
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return voice_payload({"ok": False, "error": "Niepoprawne polecenie."}, 400)
    if not isinstance(payload, dict):
        return voice_payload({"ok": False, "error": "Niepoprawne polecenie."}, 400)
    try:
        result = interpret_text(
            payload.get("text", ""),
            payload.get("volume", 50),
            payload.get("brightness", 100),
            str(payload.get("weather_city") or ""),
        )
    except ModelsNotReady as exc:
        return voice_payload({"ok": False, "status": "loading", "error": str(exc)}, 503)
    except VoiceError as exc:
        return voice_payload({"ok": False, "error": str(exc)}, 400)
    except Exception:
        logger.exception("Bielik nie zinterpretował polecenia.")
        return voice_payload({"ok": False, "error": "Nie udało się zrozumieć polecenia."}, 500)
    return voice_payload(result)
