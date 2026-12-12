"""The single browser operation command and read route."""

from django.urls import path

from backend.core.browser.views import operations

urlpatterns = [path("", operations), path("<uuid:job_id>/", operations)]
