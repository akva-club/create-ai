from datetime import UTC, datetime

from django.test import SimpleTestCase
from graphql import build_schema
from graphql.utilities import find_breaking_changes

from backend.core.api.contract import load_contract
from backend.core.api.serialization import presentation
from backend.core.errors import DomainError
from backend.core.schema import schema


class GraphQLContractTests(SimpleTestCase):
    def test_domain_schema_and_public_projection_contract_are_compatible(self) -> None:
        """Verify domain schema and public projection contract are compatible."""
        runtime = build_schema(schema.as_str())
        contract = load_contract()
        self.assertEqual(find_breaking_changes(runtime, contract), [])
        self.assertEqual(set(runtime.query_type.fields), set(contract.query_type.fields))
        self.assertEqual(set(runtime.mutation_type.fields), set(contract.mutation_type.fields))

    def test_invalid_stored_timestamps_do_not_preserve_untrusted_age_flags(self) -> None:
        """Reject corrupt or timezone-free evidence rather than retaining stale flags."""
        for retrieved in ["invalid", "2026-01-01T00:00:00", None]:
            with self.subTest(retrieved=retrieved), self.assertRaises(DomainError) as caught:
                presentation(
                    {"snapshotId": "fixture", "retrievedAt": retrieved, "isStale": False},
                    now=datetime(2026, 1, 1, tzinfo=UTC),
                )
            self.assertEqual(caught.exception.code, "INVALID_STORED_DATA")
