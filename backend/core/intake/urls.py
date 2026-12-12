"""Public intake routes."""

from django.urls import path

from backend.core.intake.views import analyze

urlpatterns = [path("", analyze, name="intake")]
