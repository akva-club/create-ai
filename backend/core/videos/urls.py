from django.urls import path

from backend.core.videos.views import clip_file, render_file
from backend.core.videos.worker_views import claim_job, job_audio, job_failure, job_result

urlpatterns = [
    path("renders/<str:render_id>/file", render_file, name="video-render-file"),
    path("clips/<str:job_id>/file", clip_file, name="video-clip-file"),
    path("worker/jobs/claim", claim_job, name="video-worker-claim"),
    path("worker/jobs/<str:job_id>/result", job_result, name="video-worker-result"),
    path("worker/jobs/<str:job_id>/audio", job_audio, name="video-worker-audio"),
    path("worker/jobs/<str:job_id>/failure", job_failure, name="video-worker-failure"),
]
