from django.urls import path

from mirror.views import now
from mirror.voice.http import voice_interpret, voice_status, voice_transcribe

urlpatterns = [
    path("api/now/", now),
    path("api/voice/status/", voice_status),
    path("api/voice/transcribe/", voice_transcribe),
    path("api/voice/interpret/", voice_interpret),
]
