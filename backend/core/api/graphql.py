"""Typed transport conversions and domain-error mapping for GraphQL."""

import dataclasses
import re
from collections.abc import Callable
from functools import wraps
from typing import cast, get_args, get_origin, get_type_hints

import strawberry
from graphql import GraphQLError
from pydantic import JsonValue
from strawberry.scalars import JSON

from backend.core.common.types import JsonObject
from backend.core.errors import DomainError


def domain_resolver[**P, T](function: Callable[P, T]) -> Callable[P, T]:
    """Map domain failures to public GraphQL error codes while preserving signatures."""

    @wraps(function)
    def wrapped(*args: P.args, **kwargs: P.kwargs) -> T:
        """Execute the resolver and translate only its expected domain errors."""
        try:
            return function(*args, **kwargs)
        except DomainError as error:
            raise GraphQLError(error.message, extensions={"code": error.code}) from error

    return wrapped


def input_dict(input: object) -> JsonObject:
    """Map a Strawberry input dataclass into its camel-case JSON boundary contract."""
    if not dataclasses.is_dataclass(input) or isinstance(input, type):
        raise TypeError("GraphQL input must be a dataclass instance.")
    return {
        re.sub(r"_([a-z])", lambda match: match[1].upper(), key): value
        for key, value in dataclasses.asdict(input).items()
    }


def to_api[T](type_: type[T], data: JsonValue) -> T:
    """Convert a projected public payload into its annotated Strawberry DTO."""
    if data is None or type_ is JSON or type_ in (str, int, float, bool, strawberry.ID):
        return cast(T, data)
    origin, args = get_origin(type_), get_args(type_)
    if origin is list:
        if not isinstance(data, list):
            raise TypeError("A GraphQL list field requires a list payload.")
        return cast(T, [to_api(args[0], item) for item in data])
    if args:
        return to_api(next(arg for arg in args if arg is not type(None)), data)
    if not isinstance(data, dict):
        raise TypeError("A GraphQL object field requires an object payload.")
    values = {}
    for name, annotation in get_type_hints(type_).items():
        camel = re.sub(r"_([a-z])", lambda match: match[1].upper(), name)
        values[name] = to_api(annotation, data[camel])
    return type_(**values)
