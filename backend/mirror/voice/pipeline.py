from mirror.voice.actions import execute
from mirror.voice.audio import decode_wav, prepare_speech
from mirror.voice.brain import bielik
from mirror.voice.correct import correct_utterance
from mirror.voice.errors import ModelsNotReady, VoiceError
from mirror.voice.runtime import infer_lock, status
from mirror.voice.stt import transcriber

MAX_WAV_BYTES = 1_500_000


def transcribe_wav(payload: bytes) -> dict:
    require_stt()
    if len(payload) > MAX_WAV_BYTES:
        raise VoiceError("Nagranie jest za długie.")
    audio, sample_rate = decode_wav(payload)
    speech = prepare_speech(audio, sample_rate)
    if speech is None:
        return {"ok": True, "transcript": "", "silence": True}
    with infer_lock:
        text = transcriber.recognize(speech, 16_000)
    return {"ok": True, "transcript": text, "silence": not bool(text)}


def interpret_text(text: str, volume, brightness) -> dict:
    require_brain()
    heard = " ".join(str(text).split())[:400]
    if not heard:
        raise VoiceError("Brak tekstu do interpretacji.")
    corrected = correct_utterance(heard) or heard
    volume_level = parse_level(volume, 50)
    brightness_level = parse_level(brightness, 100)
    with infer_lock:
        decision = bielik.interpret(corrected, volume_level, brightness_level)
    result = execute(decision, corrected, volume_level, brightness_level)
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
