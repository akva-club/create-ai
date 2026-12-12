from django.urls import path

from backend.core.uploads.views import upload_audio, upload_audio_file

urlpatterns = [
    path("", upload_audio, name="upload-audio"),
    path("<str:upload_id>/audio/", upload_audio_file, name="upload-audio-file"),
]
