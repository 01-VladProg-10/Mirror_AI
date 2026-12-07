import logging
import os
import threading

logger = logging.getLogger("mirror.voice")

infer_lock = threading.Lock()
_start_lock = threading.Lock()
_status_lock = threading.Lock()
_started = False
_status = {
    "stt": "pending",
    "brain": "pending",
    "detail": "Oczekiwanie na modele.",
    "error": "",
}


def start_loading() -> None:
    global _started
    with _start_lock:
        if _started:
            return
        _started = True
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
    os.environ["HF_HUB_DISABLE_XET"] = "1"
    threading.Thread(target=_load, name="mirror-models", daemon=True).start()


def ready() -> bool:
    current = status()
    return current["stt"] == "ready" and current["brain"] == "ready"


def status() -> dict:
    with _status_lock:
        return dict(_status)


def _set(**kwargs) -> None:
    with _status_lock:
        _status.update(kwargs)


def _load() -> None:
    try:
        from mirror.voice.brain import bielik
        from mirror.voice.stt import transcriber

        _set(stt="loading", detail="Pobieram i ładuję rozpoznawanie mowy.")
        transcriber.load()
        _set(stt="ready", brain="loading", detail="Pobieram i ładuję Bielika.")
        bielik.load()
        _set(brain="ready", detail="Nasłuchuję. Powiedz: hejka kolego.", error="")
        logger.info("Modele głosu są gotowe.")
    except Exception as exc:
        logger.exception("Nie udało się uruchomić modeli głosu.")
        current = status()
        _set(
            stt="error" if current["stt"] != "ready" else current["stt"],
            brain="error" if current["brain"] != "ready" else current["brain"],
            detail="Nie udało się uruchomić modeli lokalnych.",
            error=f"{type(exc).__name__}: {exc}",
        )
