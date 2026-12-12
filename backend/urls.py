from django.urls import include, path

from backend.core.api.views import ApiGraphQLView
from backend.core.health import health
from backend.core.schema import schema

urlpatterns = [
    path("api/marketing/", include("backend.core.marketing.urls")),
    path("api/browser/", include("backend.core.browser.urls")),
    path("api/intake/", include("backend.core.intake.urls")),
    path("api/conversations/", include("backend.core.intake.conversation_urls")),
    path("api/session/", include("backend.core.sessions.urls")),
    path("api/uploads/", include("backend.core.uploads.urls")),
    path("api/projects/", include("backend.core.projects.urls")),
    path("api/videos/", include("backend.core.videos.urls")),
    path("api/health/", health, name="health"),
    path(
        "api/graphql/",
        ApiGraphQLView.as_view(schema=schema, graphql_ide=None, allow_queries_via_get=False),
        name="graphql",
    ),
]

handler404 = "backend.core.api.http.not_found"
handler500 = "backend.core.api.http.server_error"
