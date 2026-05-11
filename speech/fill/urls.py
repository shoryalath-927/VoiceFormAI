from django.urls import path
from . import views

urlpatterns = [
    path("process/",        views.process_speech,     name="process_speech"),
    path("desktop-fill/",   views.desktop_fill_field,  name="desktop_fill_field"),
    path("parse-speech/",   views.parse_speech,        name="parse_speech_fill"),
    path("desktop-match/",  views.desktop_match,       name="desktop_match"),
    path("profiles/",       views.api_profiles,        name="api_profiles"),
    path("auto-fill/",      views.api_auto_fill,       name="api_auto_fill"),
]
