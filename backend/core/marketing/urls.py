from django.urls import path

from backend.core.marketing.links import click, listen
from backend.core.marketing.views import marketing

urlpatterns = [
    path("<uuid:project_id>/<uuid:brief_id>/", marketing, name="marketing"),
    path("listen/<uuid:page_id>/", listen, name="marketing-listen"),
    path("listen/<uuid:page_id>/<uuid:destination_id>/", click, name="marketing-click"),
]
