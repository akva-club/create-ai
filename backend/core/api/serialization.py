import copy
from datetime import datetime, timedelta
from typing import cast

from django.conf import settings
from django.utils import timezone
from graphql import GraphQLList, GraphQLNonNull, GraphQLScalarType, GraphQLType
from pydantic import JsonValue

from backend.core.api.contract import load_contract
from backend.core.api.shapes import JSON_SHAPES, LEAF, Shape
from backend.core.common.models import Record
from backend.core.common.types import JsonObject
from backend.core.errors import DomainError


def project_shape(data: JsonValue, shape: Shape | None) -> JsonValue:
    """Project JSON values through an explicit allowlist without mutating source records."""
    if data is None:
        return None
    if shape is None:
        raise DomainError("CONTRACT_ERROR", "A public JSON field has no declared shape.")
    if shape is LEAF:
        # Leaf values are scalar or arrays of scalars; never pass arbitrary dictionaries.
        if isinstance(data, dict):
            return None
        if isinstance(data, list):
            return [project_shape(value, LEAF) for value in data if not isinstance(value, dict)]
        return copy.deepcopy(data)
    if isinstance(shape, list):
        if not isinstance(data, list):
            raise DomainError("INVALID_STORED_DATA", "A stored JSON collection must be a list.")
        return [project_shape(item, shape[0]) for item in data]
    if not isinstance(data, dict):
        raise DomainError("INVALID_STORED_DATA", "A stored JSON record must be an object.")
    return {key: project_shape(data[key], rule) for key, rule in shape.items() if key in data}


def contract_value(
    type_: GraphQLType | None, value: JsonValue, *, json_shape: Shape | None = None
) -> JsonValue:
    """Recursively project values using GraphQL types and known JSON field shapes."""
    if value is None:
        return None
    if isinstance(type_, GraphQLNonNull):
        return contract_value(type_.of_type, value, json_shape=json_shape)
    if isinstance(type_, GraphQLList):
        return [contract_value(type_.of_type, item, json_shape=json_shape) for item in value]
    if isinstance(type_, GraphQLScalarType):
        return project_shape(value, json_shape) if type_.name == "JSON" else copy.deepcopy(value)
    return {
        key: contract_value(field.type, value[key], json_shape=JSON_SHAPES.get((type_.name, key)))
        for key, field in type_.fields.items()
        if key in value
    }


def public(type_name: str, data: JsonObject) -> JsonObject:
    """Project a transport payload through the supported public GraphQL contract."""
    result = contract_value(load_contract().get_type(type_name), data)
    if not isinstance(result, dict):
        raise DomainError("CONTRACT_ERROR", "A public record must use an object contract.")
    return result


def presentation[T: JsonValue](data: T, *, now: datetime | None = None) -> T:
    """Recalculate age flags only on known provenance records in a fresh copy."""
    now = now or timezone.now()
    cutoff = now - timedelta(seconds=settings.CACHE_TTL_SECONDS)

    def visit(value: JsonValue) -> JsonValue:
        """Traverse copied public values and recalculate known evidence age flags."""
        if isinstance(value, list):
            return [visit(item) for item in value]
        if not isinstance(value, dict):
            return value
        result = {key: visit(item) for key, item in value.items()}
        if {"snapshotId", "retrievedAt", "isStale"} <= result.keys():
            try:
                retrieved = datetime.fromisoformat(result["retrievedAt"].replace("Z", "+00:00"))
                if not timezone.is_aware(retrieved):
                    raise ValueError("Evidence timestamps must include a timezone.")
                result["isStale"] = retrieved <= cutoff
            except (TypeError, ValueError, AttributeError) as error:
                raise DomainError(
                    "INVALID_STORED_DATA", "Invalid evidence retrieval timestamp."
                ) from error
        return result

    return cast(T, visit(data))


def stamp(record: Record) -> dict[str, str]:
    """Serialize the persistent record identity and UTC creation time."""
    return {"id": str(record.id), "createdAt": record.created_at.isoformat()}
