"""Regression checks for stored account conversations, their facts and their boundaries."""

import json
from datetime import UTC, date, datetime
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from pydantic import ValidationError

from backend.core.common.types import JsonObject
from backend.core.errors import DomainError
from backend.core.intake.contracts import (
    ConversationHistory,
    FactEdit,
    FactProposal,
    FactsUpdate,
    SourceObservation,
    TurnAnalysis,
    TurnRequest,
)
from backend.core.intake.conversations import ConversationService
from backend.core.intake.models import Conversation, ConversationMessage
from backend.core.intake.serialization import conversation_payload
from backend.core.intake.services import IntakeService
from backend.core.intake.sources import source_target
from backend.core.integrations.ollama import GenerationResult
from backend.core.tests.helpers import csrf_client, csrf_headers

User = get_user_model()
TRACK = "https://open.spotify.com/track/abc123"


def history(*contents: str) -> ConversationHistory:
    """Build complete alternating turns from message texts."""
    return ConversationHistory.model_validate(
        {
            "messages": [
                {"role": "user" if index % 2 == 0 else "assistant", "content": content}
                for index, content in enumerate(contents)
            ]
        }
    )


class ConversationServiceTests(TestCase):
    def setUp(self) -> None:
        """Create an account and a service over isolated model and source collaborators."""
        self.user = User.objects.create_user(username="conversation-owner", password=None)
        self.generator, self.reader = Mock(), Mock()
        self.service = ConversationService(IntakeService(self.generator, self.reader))

    def answer(self, reply: str, *facts: tuple[str, str, str]) -> None:
        """Make the model return ``reply`` and facts given as key, value and quote."""
        self.generator.generate.return_value = GenerationResult(
            copy=TurnAnalysis(
                task="clarification",
                reply=reply,
                facts=[
                    FactProposal(key=key, value=value, quote=quote) for key, value, quote in facts
                ],
            ),
            model="fixture-model",
            latency_ms=1,
        )

    def send(self, conversation: Conversation, content: str) -> JsonObject:
        """Run one turn and return the public conversation."""
        return conversation_payload(
            self.service.send(
                self.user, conversation.id, TurnRequest(content=content), today=date(2026, 12, 12)
            )
        )

    def context(self) -> JsonObject:
        """Return the context of the latest model call."""
        return self.generator.generate.call_args.args[0]

    def test_turns_keep_history_grounded_facts_and_asked_questions(self) -> None:
        """Store both messages and keep only facts quoted from the user's own words."""
        conversation = self.service.start(self.user, history())
        self.answer(
            "Which region do you target? What is your budget?",
            ("goal", "Promote a new single", "promote my new single"),
            ("niche", "Jazz", "jazz fans"),
        )
        first = self.send(conversation, "I want to promote my new single on TikTok.")
        self.assertEqual(first["title"], "I want to promote my new single on TikTok.")
        self.assertEqual(
            [(item["role"], item["model"]) for item in first["messages"]],
            [("user", None), ("assistant", "fixture-model")],
        )
        self.assertEqual(
            first["facts"],
            [
                {
                    "key": "goal",
                    "value": "Promote a new single",
                    "quote": "promote my new single",
                    "edited": False,
                }
            ],
        )
        self.assertEqual(
            first["askedQuestions"], ["Which region do you target?", "What is your budget?"]
        )
        self.answer("Thanks, noted.", ("budget", "500 EUR", "500 evrur"))
        second = self.send(conversation, "Fjárhagsáætlunin er 500 evrur.")
        memory = self.context()["memory"]
        self.assertEqual(memory["facts"], {"goal": "Promote a new single"})
        self.assertEqual(memory["askedQuestions"], first["askedQuestions"])
        self.assertEqual([fact["key"] for fact in second["facts"]], ["goal", "budget"])
        self.assertEqual(second["messageCount"], 4)

    def test_fact_values_must_be_english_apart_from_the_quote(self) -> None:
        """Accept a quoted non-English name inside a value and drop any other foreign text."""
        conversation = self.service.start(self.user, history())
        self.answer(
            "Who is the audience?",
            ("niche", "Hoppípolla fans", "Hoppípolla"),
            ("region", "Ísland og Færeyjar", "Iceland"),
        )
        payload = self.send(conversation, "Fans of Hoppípolla in Iceland.")
        self.assertEqual(
            [(fact["key"], fact["value"]) for fact in payload["facts"]],
            [("niche", "Hoppípolla fans")],
        )

    def test_edits_and_removals_outrank_earlier_messages(self) -> None:
        """Keep a user's removal and edit until a later message states the fact again."""
        conversation = self.service.start(self.user, history())
        self.answer("Noted.", ("goal", "Promote a single", "promote my single"))
        self.send(conversation, "Please promote my single.")
        cleared = conversation_payload(
            self.service.update_facts(self.user, conversation.id, FactsUpdate(facts=[]))
        )
        self.assertEqual(cleared["facts"], [])
        self.answer("Noted.", ("goal", "Promote a single", "promote my single"))
        self.assertEqual(self.send(conversation, "Any ideas?")["facts"], [])
        edited = conversation_payload(
            self.service.update_facts(
                self.user,
                conversation.id,
                FactsUpdate(facts=[FactEdit(key="goal", value="Grow live audience")]),
            )
        )
        self.assertEqual(
            edited["facts"],
            [{"key": "goal", "value": "Grow live audience", "quote": None, "edited": True}],
        )
        self.answer("Noted.", ("goal", "Book a tour", "book a tour"))
        stated = self.send(conversation, "Actually I want to book a tour.")
        self.assertEqual(
            stated["facts"],
            [{"key": "goal", "value": "Book a tour", "quote": "book a tour", "edited": False}],
        )

    def test_a_source_is_read_once_and_stays_current(self) -> None:
        """Reuse an observed link on later turns instead of reading it again."""
        self.reader.inspect.return_value = SourceObservation(
            kind="track",
            provider="Spotify",
            url=source_target(TRACK).url,
            retrieved_at=datetime(2026, 12, 1, tzinfo=UTC).isoformat(),
            title="Hoppípolla",
        )
        conversation = self.service.start(self.user, history())
        self.answer("Who is the release for?")
        self.send(conversation, f"Plan this track {TRACK}")
        payload = self.send(conversation, "It is for post-rock fans.")
        self.reader.inspect.assert_called_once()
        self.assertEqual(self.context()["source"]["title"], "Hoppípolla")
        self.assertEqual(self.context()["memory"]["links"], [source_target(TRACK).url])
        self.assertEqual([source["title"] for source in payload["sources"]], ["Hoppípolla"])

    def test_the_model_reads_only_recent_turns(self) -> None:
        """Bound the model context by message count and characters, starting with the user.

        Older user messages stay in memory, clipped, so stated preferences are not lost.
        """
        contents = [f"Message {index}" for index in range(20)]
        conversation = self.service.start(self.user, history(*contents))
        self.answer("Noted.")
        self.send(conversation, "Next step?")
        messages = self.context()["messages"]
        self.assertEqual(len(messages), self.service.WINDOW_MESSAGES)
        self.assertEqual(messages[0], {"role": "user", "content": "Message 10"})
        self.assertEqual(
            self.context()["memory"]["earlierRequests"],
            ["Message 0", "Message 2", "Message 4", "Message 6", "Message 8"],
        )
        long = self.service.start(self.user, history(*["x" * 2000] * 4))
        self.send(long, "y" * 2000)
        self.assertEqual(len(self.context()["messages"]), 3)
        self.assertEqual(
            self.context()["memory"]["earlierRequests"], ["x" * self.service.EARLIER_CHARS]
        )

    def test_a_turn_stored_meanwhile_rejects_the_answer(self) -> None:
        """Refuse to store an answer when another turn landed during generation."""
        conversation = self.service.start(self.user, history())
        self.answer("Noted.")
        result = self.generator.generate.return_value

        def concurrent(*args: object, **kwargs: object) -> GenerationResult[TurnAnalysis]:
            """Store another turn while the model is generating."""
            ConversationMessage.objects.create(
                conversation=conversation, position=0, role="user", content="Other tab."
            )
            return result

        self.generator.generate.side_effect = concurrent
        with self.assertRaises(DomainError) as changed:
            self.send(conversation, "Plan my release.")
        self.assertEqual(changed.exception.code, "CONVERSATION_CHANGED")
        self.assertEqual(conversation.messages.count(), 1)

    def test_invalid_answers_imports_and_limits_store_nothing(self) -> None:
        """Reject foreign replies, broken history, unsupported links and excess conversations."""
        conversation = self.service.start(self.user, history())
        self.answer("Hvað viltu gera?")
        with self.assertRaises(DomainError) as rejected:
            self.send(conversation, "Plan my release.")
        self.assertEqual(rejected.exception.code, "LLM_UNAVAILABLE")
        self.assertEqual(conversation.messages.count(), 0)
        with self.assertRaises(ValidationError):
            history("Only a question.")
        with self.assertRaises(DomainError) as unsupported:
            self.service.start(self.user, history("https://vm.tiktok.com/short", "Unsupported."))
        self.assertEqual(unsupported.exception.code, "UNSUPPORTED_SOURCE")
        with (
            patch("backend.core.intake.releases.MAX_CONVERSATIONS", 1),
            self.assertRaises(DomainError) as limited,
        ):
            self.service.start(self.user, history())
        self.assertEqual(limited.exception.code, "CONVERSATION_LIMIT")
        self.assertEqual(Conversation.objects.count(), 1)


class ConversationHttpTests(TestCase):
    def setUp(self) -> None:
        """Sign in one account and compose the routes over isolated collaborators."""
        self.user = User.objects.create_user(username="conversation-http", password=None)
        self.other = User.objects.create_user(username="conversation-other", password=None)
        self.client = csrf_client(self.user)
        self.generator = Mock()
        self.generator.generate.return_value = GenerationResult(
            copy=TurnAnalysis(
                task="release_planning",
                reply="What is your budget?",
                facts=[FactProposal(key="goal", value="Promote a single", quote="my single")],
            ),
            model="fixture-model",
            latency_ms=1,
        )
        reader = Mock()
        service = ConversationService(IntakeService(self.generator, reader))
        patcher = patch("backend.core.intake.views.conversation_service", return_value=service)
        patcher.start()
        self.addCleanup(patcher.stop)

    def call(self, method: str, path: str, body: JsonObject | None = None) -> JsonObject:
        """Send a CSRF-protected JSON request and return status and body."""
        response = getattr(self.client, method)(
            path,
            data=json.dumps(body) if body is not None else None,
            content_type="application/json",
            **csrf_headers(self.client),
        )
        return {
            "status": response.status_code,
            "body": response.json() if response.content else None,
        }

    def test_accounts_import_continue_edit_list_and_delete_conversations(self) -> None:
        """Carry an imported browser chat through a stored turn and fact edits."""
        created = self.call(
            "post",
            "/api/conversations/",
            {
                "messages": [
                    {"role": "user", "content": "Hi."},
                    {"role": "assistant", "content": "What are we releasing?"},
                ]
            },
        )
        self.assertEqual(created["status"], 201)
        path = f"/api/conversations/{created['body']['id']}/"
        turn = self.call("post", f"{path}messages/", {"content": "Promote my single."})
        self.assertEqual(turn["status"], 200)
        self.assertEqual(turn["body"]["task"], "release_planning")
        self.assertEqual(turn["body"]["messageCount"], 4)
        self.assertEqual([fact["key"] for fact in turn["body"]["facts"]], ["goal"])
        edited = self.call(
            "put", f"{path}facts/", {"facts": [{"key": "budget", "value": "300 EUR"}]}
        )
        self.assertEqual(
            [(fact["key"], fact["edited"]) for fact in edited["body"]["facts"]],
            [("budget", True)],
        )
        listed = self.call("get", "/api/conversations/")["body"]["conversations"]
        self.assertEqual([(item["title"], item["messageCount"]) for item in listed], [("Hi.", 4)])
        self.assertEqual(self.call("delete", path)["status"], 204)
        self.assertEqual(self.call("get", path)["status"], 404)

    def test_missing_sessions_other_owners_and_invalid_input_are_rejected(self) -> None:
        """Keep conversations private and validate bodies before any model call."""
        anonymous = csrf_client()
        self.assertEqual(anonymous.get("/api/conversations/").status_code, 401)
        self.assertEqual(self.client.post("/api/conversations/").status_code, 403)
        foreign = Conversation.objects.create(owner=self.other)
        path = f"/api/conversations/{foreign.id}/"
        self.assertEqual(self.call("get", path)["status"], 404)
        self.assertEqual(self.call("post", f"{path}messages/", {"content": "Hi"})["status"], 404)
        own = self.call("post", "/api/conversations/", {"messages": []})["body"]["id"]
        invalid = [
            ("post", f"/api/conversations/{own}/messages/", {}),
            ("post", f"/api/conversations/{own}/messages/", {"content": "x" * 2001}),
            ("put", f"/api/conversations/{own}/facts/", {"facts": [{"key": "mood", "value": "x"}]}),
            ("post", "/api/conversations/", {"messages": [{"role": "user", "content": "Hi"}]}),
        ]
        for method, target, body in invalid:
            with self.subTest(target=target, body=body):
                self.assertEqual(self.call(method, target, body)["status"], 400)
        self.assertEqual(self.call("patch", f"/api/conversations/{own}/")["status"], 405)
        self.generator.generate.assert_not_called()
