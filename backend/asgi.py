import os

from channels.auth import AuthMiddlewareStack
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.security.websocket import OriginValidator
from django.conf import settings
from django.core.asgi import get_asgi_application
from django.urls import path

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
http_application = get_asgi_application()

from backend.core.browser.consumer import BrowserConsumer  # noqa: E402

application = ProtocolTypeRouter(
    {
        "http": http_application,
        "websocket": OriginValidator(
            AuthMiddlewareStack(
                URLRouter(
                    [
                        path("api/browser/<uuid:job_id>/stream/", BrowserConsumer.as_asgi()),
                    ]
                )
            ),
            settings.CSRF_TRUSTED_ORIGINS,
        ),
    }
)
