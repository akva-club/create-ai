from django.urls import path

from backend.core.videos.views import render_file

urlpatterns = [path("renders/<str:render_id>/file", render_file, name="video-render-file")]
