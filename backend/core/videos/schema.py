import strawberry
from strawberry.types import Info

from backend.core.api.graphql import domain_resolver, to_api
from backend.core.api.serialization import presentation, public
from backend.core.application import video_renders, video_templates
from backend.core.projects.services import owned
from backend.core.videos.references import ReferenceSample
from backend.core.videos.renders import RenderRequest
from backend.core.videos.serialization import render_payload, template_payload
from backend.core.videos.templates import TemplateSource
from backend.core.videos.types import (
    ReferenceOptions,
    TemplateSourceInput,
    VideoRender,
    VideoTemplate,
)


@strawberry.type
class VideosQuery:
    @strawberry.field
    @domain_resolver
    def video_reference_options(
        self, info: Info, project_id: strawberry.ID, search_run_id: strawberry.ID | None = None
    ) -> ReferenceOptions:
        """Rank a saved search's reference videos by views; makes no provider calls."""
        project = owned(info.context.request.user, project_id)
        sample = ReferenceSample.of(project, search_run_id)
        return to_api(ReferenceOptions, presentation(public("ReferenceOptions", sample.payload())))


@strawberry.type
class VideosMutation:
    @strawberry.mutation
    @domain_resolver
    def create_video_template(
        self, info: Info, project_id: strawberry.ID, source: TemplateSourceInput
    ) -> VideoTemplate:
        """Adapt a research idea, a reference video or the brief into a three-scene template."""
        template = video_templates().create(
            info.context.request.user,
            project_id,
            TemplateSource.validated(
                source.language,
                source.search_run_id,
                source.reference_video_id,
                source.research_run_id,
                source.idea_id,
            ),
        )
        return to_api(VideoTemplate, presentation(template_payload(template)))

    @strawberry.mutation
    @domain_resolver
    def render_video(
        self,
        info: Info,
        project_id: strawberry.ID,
        template_id: strawberry.ID,
        upload_id: strawberry.ID,
        texts: list[str],
        start_seconds: float,
        palette: str,
    ) -> VideoRender:
        """Render a card MP4 of a template with an excerpt of an owned audio file."""
        render = video_renders().render(
            info.context.request.user,
            project_id,
            template_id,
            upload_id,
            RenderRequest.validated(texts, start_seconds, palette),
        )
        return to_api(VideoRender, presentation(render_payload(render)))
