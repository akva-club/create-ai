from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db import transaction

from backend.core.common.types import Actor, Identifier
from backend.core.common.validation import clean_list, identifier, invalid
from backend.core.errors import DomainError
from backend.core.projects.contracts import ProjectData
from backend.core.projects.models import Project
from backend.core.sessions.services import authenticated
from backend.core.uploads.models import Upload

SOURCE_URL_VALIDATOR = URLValidator(schemes=["http", "https"])


class ProjectUnavailable(DomainError):
    """Keep the same public error for missing projects and projects owned by another user."""


def owned(user: Actor, project_id: Identifier, *, lock: bool = False) -> Project:
    """Authorize access to a project, optionally locking its row in the caller transaction."""
    authenticated(user)
    projects = Project.objects.select_for_update() if lock else Project.objects
    project = projects.filter(pk=identifier(project_id), owner=user).first()
    if project is None:
        raise ProjectUnavailable("VALIDATION_ERROR", "The project is unavailable.")
    return project


@transaction.atomic
def create_project(user: Actor, data: ProjectData) -> Project:
    """Create a project with exactly one owned source; reject invalid or reused uploads."""
    authenticated(user)
    title = data["title"].strip()
    # Inspected links and uploads being identified can lack a performer; None says so.
    # A channel name never fills that gap, and a blank name is never accepted.
    artist = data["artist"].strip() if data["artist"] is not None else ""
    if not title or len(title) > 200 or len(artist) > 200:
        invalid()
    if not artist and data["artist"] is not None:
        invalid()
    tags = clean_list(data["tags"], 15)
    source = data.get("sourceUrl")
    upload_id = data.get("uploadId")
    if (source is None) == (upload_id is None):
        invalid("Select exactly one source.")
    upload = None
    if source is not None:
        try:
            if len(source) > 2000:
                invalid()
            SOURCE_URL_VALIDATOR(source)
        except ValidationError:
            invalid("Invalid URL.")
    else:
        upload = (
            Upload.objects.select_for_update().filter(pk=identifier(upload_id), owner=user).first()
        )
        if upload is None or Project.objects.filter(upload=upload).exists():
            invalid("The audio file is unavailable.")
    return Project.objects.create(
        owner=user, title=title, artist=artist, tags=tags, source_url=source, upload=upload
    )
