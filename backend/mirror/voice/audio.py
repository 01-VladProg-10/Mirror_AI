import io
import math
import wave

import numpy as np

from mirror.voice.errors import VoiceError

TARGET_RATE = 16_000
MIN_SECONDS = 0.18
MAX_SECONDS = 25


def decode_wav(payload: bytes) -> tuple[np.ndarray, int]:
    if len(payload) < 44:
        raise VoiceError("Nagranie jest puste.")
    try:
        with wave.open(io.BytesIO(payload), "rb") as source:
            channels = source.getnchannels()
            sample_width = source.getsampwidth()
            sample_rate = source.getframerate()
            frames = source.readframes(source.getnframes())
    except wave.Error as exc:
        raise VoiceError("Nie udało się odczytać nagrania.") from exc
    if sample_width != 2 or channels < 1:
        raise VoiceError("Nagranie ma nieobsługiwany format.")
    if sample_rate < 8_000 or sample_rate > 96_000:
        raise VoiceError("Nagranie ma nieobsługiwaną częstotliwość.")

    audio = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32_768.0
    if channels > 1:
        usable = audio.size - (audio.size % channels)
        audio = audio[:usable].reshape(-1, channels).mean(axis=1)
    return np.ascontiguousarray(audio, dtype=np.float32), sample_rate


def prepare_speech(audio: np.ndarray, sample_rate: int) -> np.ndarray | None:
    audio = resample(audio, sample_rate, TARGET_RATE)
    limit = TARGET_RATE * MAX_SECONDS
    if audio.size > limit:
        audio = audio[:limit]
    if audio.size < int(TARGET_RATE * MIN_SECONDS):
        return None
    audio = audio - float(np.mean(audio))
    audio = highpass(audio, TARGET_RATE)
    # Reject flat low-level input before gain can amplify it into a transcript.
    if rms(audio) < 0.003:
        return None
    audio = spectral_gate(audio)
    audio = normalize_speech(audio)
    if rms(audio) < 0.004:
        return None
    return np.ascontiguousarray(audio, dtype=np.float32)


def resample(audio: np.ndarray, source_rate: int, target_rate: int) -> np.ndarray:
    if source_rate == target_rate or audio.size == 0:
        return audio
    target_size = int(audio.size * target_rate / source_rate)
    if target_size < 1:
        return np.zeros(0, dtype=np.float32)
    source_x = np.linspace(0.0, 1.0, audio.size, endpoint=False)
    target_x = np.linspace(0.0, 1.0, target_size, endpoint=False)
    return np.interp(target_x, source_x, audio).astype(np.float32)


def highpass(audio: np.ndarray, sample_rate: int, cutoff: float = 100.0) -> np.ndarray:
    alpha = math.exp(-2.0 * math.pi * cutoff / sample_rate)
    output = np.empty_like(audio)
    previous_y = 0.0
    previous_x = 0.0
    for index, sample in enumerate(audio):
        current = float(sample)
        previous_y = alpha * (previous_y + current - previous_x)
        previous_x = current
        output[index] = previous_y
    return output


def spectral_gate(audio: np.ndarray) -> np.ndarray:
    frame = 512
    hop = 128
    if audio.size < frame:
        return audio
    window = np.hanning(frame).astype(np.float32)
    starts = list(range(0, max(1, audio.size - frame + 1), hop))
    if starts[-1] != audio.size - frame:
        starts.append(audio.size - frame)
    frames = [audio[start : start + frame] * window for start in starts]
    if not frames:
        return audio
    spectrum = np.fft.rfft(np.stack(frames), axis=1)
    magnitude = np.abs(spectrum)
    frame_energy = np.sqrt(np.mean(np.square(np.stack(frames), dtype=np.float64), axis=1))
    quiet = frame_energy <= np.percentile(frame_energy, 25)
    # A continuous utterance has no trustworthy noise-only frames. Leave it intact.
    if quiet.sum() < 3 or np.percentile(frame_energy, 75) < np.percentile(frame_energy, 25) * 1.8:
        return audio
    noise = np.median(magnitude[quiet], axis=0) + 1e-6
    gain = np.clip(1.0 - (noise[None, :] / (magnitude + 1e-6)) ** 1.2, 0.35, 1.0)
    # Smooth gains in time so individual consonant frames are not gated away.
    for index in range(1, gain.shape[0]):
        gain[index] = 0.65 * gain[index - 1] + 0.35 * gain[index]
    restored = np.fft.irfft(spectrum * gain, n=frame, axis=1).real.astype(np.float32)
    output = np.zeros(audio.size, dtype=np.float32)
    weight = np.zeros(audio.size, dtype=np.float32)
    for index, start in enumerate(starts):
        output[start : start + frame] += restored[index] * window
        weight[start : start + frame] += window * window
    weight = np.maximum(weight, 1e-6)
    return (output / weight).astype(np.float32)


def normalize_speech(audio: np.ndarray) -> np.ndarray:
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    if peak < 0.01:
        return audio
    level = rms(audio)
    gain = min(3.0, 0.12 / max(level, 1e-6), 0.95 / peak)
    return np.clip(audio * gain, -1.0, 1.0).astype(np.float32)


def rms(audio: np.ndarray) -> float:
    if audio.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(audio, dtype=np.float64))))
