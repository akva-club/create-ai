"""Campaign budget writes use isolated accounts and real PostgreSQL transactions."""

from unittest.mock import Mock, patch

from django.test import TestCase
from pydantic import ValidationError

from backend.core.briefs.services import save_brief
from backend.core.campaigns.context import retrieve_context
from backend.core.common.types import JsonObject
from backend.core.creators.advisor import Recommendation
from backend.core.creators.budget import latest_budget
from backend.core.creators.contracts import Allocation, BudgetEdit
from backend.core.creators.models import BudgetRevision
from backend.core.creators.planning import apply_budget
from backend.core.creators.services import set_creator_rate, set_shortlist
from backend.core.integrations.ollama import GenerationResult
from backend.core.projects.serialization import export_payload, read_project
from backend.core.tests.helpers import budget_proposal, csrf_client, csrf_headers
from backend.core.tests.test_shortlist_history import DomainFixture, brief_data


class BudgetTests(DomainFixture, TestCase):
    def edit(self) -> BudgetEdit:
        """Return a versioned proposal with all active shortlist identities."""
        project = read_project(self.user, self.project.pk)
        data = budget_proposal(project["budget"]["version"]).model_dump()
        if project["budget"]["plan"]:
            data.update(
                plan=project["budget"]["plan"],
                budget_minor=project["budget"]["budgetMinor"],
                reserve_bps=project["brief"]["reserveBps"],
            )
        data["packages"] = [
            {key: value for key, value in item.items() if key != "handle"}
            for item in project["shortlist"]
        ]
        return BudgetEdit.model_validate(data)

    def test_graphql_round_trip_includes_quotes_and_preserves_search(self) -> None:
        """Exclude comparisons, keep the exact brief and count agreed packages only once."""
        self.shortlist(3)
        edit = self.edit()
        quoted, agreed, comparison = edit.packages
        quoted.quote_minor, quoted.payment_status = 125, "Quoted"
        agreed.quote_minor, agreed.rate_minor = 400, 325
        agreed.posts, agreed.payment_status = 2, "Paid"
        comparison.quote_minor, comparison.included = 5000, False
        payload = {
            "query": """mutation($id:ID!,$edit:BudgetEditInput!){
              applyBudget(projectId:$id,input:$edit){
                brief{id} budget{version remainingMinor knownCostsMinor unknownRates
                plan{production expenses{amountMinor day status}}}
                shortlist{included rateMinor quoteMinor posts paymentStatus}
              }}""",
            "variables": {
                "id": str(self.project.pk),
                "edit": edit.model_dump(mode="json", by_alias=True),
            },
        }
        client = csrf_client(self.user)
        url = "/api/graphql/"
        self.assertEqual(
            client.post(url, payload, content_type="application/json").status_code, 403
        )
        response = client.post(
            url, payload, content_type="application/json", **csrf_headers(client)
        )
        project = response.json()["data"]["applyBudget"]
        self.assertEqual(project["brief"]["id"], str(self.brief.pk))
        self.assertEqual(project["budget"]["knownCostsMinor"], 575)
        self.assertEqual(project["budget"]["remainingMinor"], 325)
        self.assertEqual(project["budget"]["unknownRates"], 0)
        self.assertNotEqual(project["budget"]["version"], edit.version)
        self.assertEqual(project["shortlist"][1]["posts"], 2)
        self.assertFalse(project["shortlist"][2]["included"])
        self.assertEqual(project["budget"]["plan"]["expenses"][0]["amountMinor"], 125)
        self.assertEqual(
            export_payload(self.user, self.project.id)["project"]["budget"]["remainingMinor"], 325
        )
        self.assertEqual(
            retrieve_context(self.project).spending_focus,
            ["creators", "ads", "production", "promo"],
        )
        self.assert_domain(
            lambda: set_creator_rate(self.user, self.project.pk, agreed.creator_id, 326)
        )
        self.assert_domain(
            lambda: set_creator_rate(self.user, self.project.pk, agreed.creator_id, None)
        )
        self.assert_domain(lambda: set_shortlist(self.user, self.project.id, []))

    def test_limits_and_non_planner_edits(self) -> None:
        """Protect envelopes when changing the total, editing a brief or removing a quote."""
        self.shortlist(1)
        edit = self.edit()
        edit.packages[0].rate_minor = 450
        edit.plan.expenses[0].amount_minor = 181
        self.assert_domain(lambda: apply_budget(self.user, self.project.pk, edit))
        self.assertIsNone(self.project.shortlist.first().rate_minor)
        self.assertIsNone(latest_budget(self.project))
        edit.plan.expenses[0].amount_minor = 180
        edit.budget_minor = 2000
        apply_budget(self.user, self.project.pk, edit)
        self.assertEqual(self.project.briefs.count(), 2)
        self.assertEqual(self.project.briefs.first().data["budgetMinor"], 2000)
        self.assertEqual(self.brief.data["budgetMinor"], 1001)
        self.assert_domain(
            lambda: save_brief(self.user, self.project.pk, brief_data(budgetMinor=990))
        )
        self.assertEqual(self.project.briefs.count(), 2)
        self.assertEqual(BudgetRevision.objects.count(), 1)

    def test_reject_foreign_owner_incomplete_shortlist_and_stale_writes(self) -> None:
        """A project lock plus the version token prevents overwriting concurrent edits."""
        self.shortlist()
        edit = self.edit()
        self.assert_domain(lambda: apply_budget(self.other, self.project.id, edit))
        incomplete = edit.model_copy(update={"packages": edit.packages[:1]})
        self.assert_domain(lambda: apply_budget(self.user, self.project.id, incomplete))
        edit.packages[1].creator_id = self.creators[3].pk
        self.assert_domain(lambda: apply_budget(self.user, self.project.id, edit))
        set_creator_rate(self.user, self.project.id, self.creators[0].pk, 20)
        self.assert_domain(lambda: apply_budget(self.user, self.project.id, edit), "STALE_BUDGET")
        edit = self.edit()
        apply_budget(self.user, self.project.id, edit)
        self.assert_domain(lambda: apply_budget(self.user, self.project.id, edit), "STALE_BUDGET")

    def test_fully_reserved_and_zero(self) -> None:
        """Allow free work and unknown prices, forbid even a cent of actual expense."""
        self.shortlist()
        edit = self.edit()
        edit.packages[0].rate_minor = 0
        edit.reserve_bps = 10000
        self.assert_domain(lambda: apply_budget(self.user, self.project.id, edit))
        edit.plan.expenses = []
        apply_budget(self.user, self.project.id, edit)
        edit = self.edit()
        edit.budget_minor = 0
        apply_budget(self.user, self.project.id, edit)
        summary = read_project(self.user, self.project.pk)["budget"]
        self.assertEqual(summary["remainingMinor"], 0)
        self.assertEqual(summary["unknownRates"], 1)
        self.assertEqual(retrieve_context(self.project).spending_focus, [])

    def test_contract_bounds_and_rounding(self) -> None:
        """Reject invalid splits, unbounded ledgers, invalid obligations and bad assumptions."""
        self.shortlist(1)
        edit = self.edit()
        plan = edit.plan.model_dump()
        for patch_data in [
            {"promo": 11},
            {"creators": False},
            {"ad_cpm_minor": 0},
            {"stream_bps": 10001},
            {"expenses": plan["expenses"] * 51},
            {"expenses": [{**plan["expenses"][0], "day": 8}]},
        ]:
            with self.assertRaises(ValidationError):
                Allocation.model_validate({**plan, **patch_data})
        for status in ("Quoted", "Paid", "Committed", "Invalid"):
            data = edit.model_dump()
            data["packages"][0]["payment_status"] = status
            with self.assertRaises(ValidationError):
                BudgetEdit.model_validate(data)
        self.assertEqual(
            edit.plan.limits(901), {"creators": 450, "ads": 180, "production": 180, "promo": 91}
        )

    def test_advice_is_explicit_and_never_mutates_the_plan(self) -> None:
        """Validate advice over GraphQL without calling a live provider during tests."""
        edit = self.edit()
        payload: JsonObject = {
            "query": """mutation($id:ID!,$v:String!){
                recommendBudget(projectId:$id,version:$v){strategy reason nextStep}}""",
            "variables": {"id": str(self.project.pk), "v": edit.version},
        }
        client = csrf_client(self.user)
        advice = Recommendation(
            strategy="Organic first",
            reason="Test a live performance.",
            next_step="Film the chorus outside.",
        )
        model = Mock()
        model.generate.return_value = GenerationResult(advice, "fixture", 5)
        with patch("backend.core.creators.schema.copy_generator", return_value=model):
            response = client.post(
                "/api/graphql/", payload, content_type="application/json", **csrf_headers(client)
            )
        self.assertEqual(response.json()["data"]["recommendBudget"]["nextStep"], advice.next_step)
        model.generate.assert_called_once()
        self.assertFalse(BudgetRevision.objects.exists())
