import logging

import numpy as np

from mirror.voice.audio import decode_wav, prepare_speech
from mirror.voice.correct import correct_utterance
from mirror.voice.errors import ModelsNotReady, VoiceError
from mirror.voice.runtime import infer_lock, status
from mirror.voice.stt import transcriber

MAX_WAV_BYTES = 1_500_000
logger = logging.getLogger("mirror.voice")


def transcribe_wav(payload: bytes) -> dict:
    require_stt()
    if len(payload) > MAX_WAV_BYTES:
        raise VoiceError("Nagranie jest za długie.")
    audio, sample_rate = decode_wav(payload)
    logger.info(
        "STT input: %.2f s, %d Hz, rms %.4f, clipped %.3f",
        len(audio) / sample_rate, sample_rate,
        float(np.sqrt(np.mean(audio * audio))) if audio.size else 0,
        float(np.mean(np.abs(audio) > 0.99)) if audio.size else 0,
    )
    speech = prepare_speech(audio, sample_rate)
    if speech is None:
        logger.info("STT: silence or insufficient signal")
        return {"ok": True, "transcript": "", "silence": True}
    with infer_lock:
        text = transcriber.recognize(speech, 16_000)
    logger.info("STT result: %d characters", len(text))
    return {"ok": True, "transcript": text, "silence": not bool(text)}


def interpret_text(text: str, volume, brightness, last_weather_city: str = "") -> dict:
    heard = " ".join(str(text).split())[:400]
    if not heard:
        raise VoiceError("Brak tekstu do interpretacji.")
    corrected = correct_utterance(heard) or heard
    volume_level = parse_level(volume, 50)
    brightness_level = parse_level(brightness, 100)
    from mirror.voice.intelligence.engine import get_assistant
    from mirror.voice.intelligence.planner import plan

    if "mirror" in plan(corrected).tools:
        require_brain()
    result = get_assistant().answer(corrected, volume_level, brightness_level, last_weather_city[:100])
    result["ok"] = True
    result["heard"] = heard
    result["transcript"] = corrected
    return result


def require_stt() -> None:
    if status().get("stt") == "ready":
        return
    detail = status().get("detail") or "Rozpoznawanie mowy jeszcze się ładuje."
    raise ModelsNotReady(detail)


def require_brain() -> None:
    if status().get("brain") == "ready":
        return
    detail = status().get("detail") or "Bielik jeszcze się ładuje."
    raise ModelsNotReady(detail)


def parse_level(value, default: int) -> int:
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return default
    return max(0, min(100, number))
