import threading

from django.conf import settings

from mirror.voice.audio import TARGET_RATE


class Transcriber:
    def __init__(self) -> None:
        self._model = None
        self._lock = threading.Lock()

    def load(self) -> None:
        with self._lock:
            if self._model is not None:
                return
            import onnx_asr

            settings.MIRROR_MODELS_DIR.mkdir(parents=True, exist_ok=True)
            target = settings.MIRROR_MODELS_DIR / "fastconformer-pl"
            self._model = onnx_asr.load_model(
                settings.STT_REPO,
                path=target,
                providers=["CPUExecutionProvider"],
            )

    def recognize(self, audio, sample_rate: int) -> str:
        self.load()
        if sample_rate != TARGET_RATE:
            raise ValueError("Rozpoznawanie oczekuje 16 kHz.")
        result = self._model.recognize(audio, sample_rate=sample_rate)
        if isinstance(result, (list, tuple)):
            result = result[0] if result else ""
        text = " ".join(str(result or "").replace("▁", " ").split())
        return text.strip(" .,")


transcriber = Transcriber()
