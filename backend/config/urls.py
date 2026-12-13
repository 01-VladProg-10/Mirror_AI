from django.urls import path

from mirror.views import now
from mirror.voice.http import voice_interpret, voice_status, voice_transcribe, widget_calendar
from mirror.voice.intelligence.http import document_detail, documents, memories, memory_detail

urlpatterns = [
    path("api/now/", now),
    path("api/voice/status/", voice_status),
    path("api/voice/transcribe/", voice_transcribe),
    path("api/voice/interpret/", voice_interpret),
    path("api/widgets/calendar/", widget_calendar),
    path("api/knowledge/documents/", documents),
    path("api/knowledge/documents/<int:document_id>/", document_detail),
    path("api/memory/", memories),
    path("api/memory/<int:memory_id>/", memory_detail),
]
