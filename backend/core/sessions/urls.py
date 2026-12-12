from allauth.socialaccount.providers.google.views import oauth2_callback as google_callback
from django.urls import path

from backend.core.sessions.views import google_login, session

urlpatterns = [
    path("", session, name="session"),
    path("google/callback/", google_callback, name="google_callback"),
    path("google/", google_login, name="google_login"),
]
