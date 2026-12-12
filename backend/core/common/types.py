"""Shared, explicit types for identifiers, actors, and JSON transport boundaries."""

from uuid import UUID

from django.contrib.auth.models import AnonymousUser, User
from pydantic import JsonValue

type Actor = User | AnonymousUser | None
type Identifier = UUID | str
type JsonObject = dict[str, JsonValue]
