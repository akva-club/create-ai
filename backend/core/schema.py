import strawberry

from backend.core.database import database_connected


@strawberry.type
class Query:
    @strawberry.field
    def health(self) -> str:
        return "OK" if database_connected() else "ERROR"


schema = strawberry.Schema(query=Query)
