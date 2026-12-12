"""Load domain SDL files; export with python -m backend.core.api.contract."""

from functools import lru_cache
from pathlib import Path

from graphql import GraphQLSchema, build_schema, print_schema

CONTRACT_DIRECTORY = Path(__file__).resolve().parents[3] / "contracts/graphql"


@lru_cache(maxsize=1)
def load_contract() -> GraphQLSchema:
    """Read and validate the supported domain SDL once on first use."""
    return build_schema(
        "\n".join(path.read_text() for path in sorted(CONTRACT_DIRECTORY.glob("*.graphql")))
    )


if __name__ == "__main__":
    print(print_schema(load_contract()))
