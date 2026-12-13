"""Source intake routes."""

from django.urls import path

from backend.core.intake.views import analyze, draft

urlpatterns = [path("", analyze, name="intake"), path("draft/", draft, name="intake-draft")]
