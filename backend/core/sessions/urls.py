from allauth.socialaccount.providers.apple.views import oauth2_callback as apple_callback
from allauth.socialaccount.providers.apple.views import oauth2_finish_login as apple_finish_callback
from allauth.socialaccount.providers.google.views import oauth2_callback as google_callback
from django.urls import path

from backend.core.sessions.views import provider_login, session

urlpatterns = [
    path("", session, name="session"),
    path("google/callback/", google_callback, name="google_callback"),
    path("apple/callback/", apple_callback, name="apple_callback"),
    path("apple/callback/finish/", apple_finish_callback, name="apple_finish_callback"),
    path("<str:provider>/", provider_login, name="provider_login"),
]
