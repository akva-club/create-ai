from django.urls import path

from backend.core.sessions.views import google_callback, google_login, guest_session, session

urlpatterns = [
    path("", session, name="session"),
    path("guest/", guest_session, name="guest_session"),
    path("google/callback/", google_callback, name="google_callback"),
    path("google/", google_login, name="google_login"),
]
