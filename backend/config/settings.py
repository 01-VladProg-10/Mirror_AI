import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_local_env() -> None:
    for path in (BASE_DIR.parent / ".env", BASE_DIR / ".env"):
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError:
            continue
        for line in raw.splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_local_env()

SECRET_KEY = "dev-mirror-local-only"
DEBUG = True
ALLOWED_HOSTS = ["127.0.0.1", "localhost"]

INSTALLED_APPS = [
    "mirror.apps.MirrorConfig",
]

MIDDLEWARE = []

ROOT_URLCONF = "config.urls"
TEMPLATES = []
WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

LANGUAGE_CODE = "pl"
TIME_ZONE = "Europe/Warsaw"
USE_I18N = True
USE_TZ = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

MIRROR_MODELS_DIR = BASE_DIR / "models"
STT_REPO = "OpenVoiceOS/stt_pl_fastconformer_hybrid_large_pc_onnx"
BIELIK_REPO = "speakleash/Bielik-1.5B-v3.0-Instruct-GGUF"
BIELIK_FILE = "Bielik-1.5B-v3.0-Instruct.Q8_0.gguf"
LLAMA_PORT = 8099
WEATHER_LATITUDE = 52.2297
WEATHER_LONGITUDE = 21.0122
WEATHER_PLACE = "Warszawie"
ASSISTANT_DB = BASE_DIR / "data" / "assistant.sqlite3"
KNOWLEDGE_DIR = BASE_DIR / "data" / "knowledge"
TAVILY_API_KEY = os.environ.get("TAVILY_API_KEY", "")
BRAVE_API_KEY = os.environ.get("BRAVE_API_KEY", "")
SERPER_API_KEY = os.environ.get("SERPER_API_KEY", "")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "console": {"class": "logging.StreamHandler"},
    },
    "loggers": {
        "mirror.voice": {"handlers": ["console"], "level": "INFO"},
    },
}
