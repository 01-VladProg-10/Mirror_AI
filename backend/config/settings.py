from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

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
