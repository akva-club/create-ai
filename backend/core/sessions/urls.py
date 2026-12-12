from django.urls import path

from backend.core.sessions.views import session

urlpatterns = [path("", session, name="session")]
