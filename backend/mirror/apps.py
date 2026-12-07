import os

from django.apps import AppConfig


class MirrorConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "mirror"

    def ready(self) -> None:
        if os.environ.get("RUN_MAIN") != "true":
            return
        from mirror.voice.runtime import start_loading

        start_loading()
