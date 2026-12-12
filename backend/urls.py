from django.urls import path

from backend.core.schema import schema
from backend.core.views import BaseGraphQLView, health

urlpatterns = [
    path("api/health/", health, name="health"),
    path(
        "api/graphql/",
        BaseGraphQLView.as_view(schema=schema, graphql_ide=None, allow_queries_via_get=False),
        name="graphql",
    ),
]

handler404 = "backend.core.views.not_found"
handler500 = "backend.core.views.server_error"
