from django.urls import path

from mirror.views import now

urlpatterns = [
    path("api/now/", now),
]
