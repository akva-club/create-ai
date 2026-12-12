"""Claude client configuration and response handling without network access."""

from types import SimpleNamespace
from unittest.mock import patch

import anthropic
import httpx2
from django.test import SimpleTestCase
from pydantic import BaseModel

from backend.core.errors import DomainError
from backend.core.integrations.claude import ClaudeClient


class Copy(BaseModel):
    """Minimal structured output used by the client tests."""

    text: str


class ClaudeClientTests(SimpleTestCase):
    """Map Claude responses and failures to generation results and domain errors."""

    def setUp(self) -> None:
        """Build a client whose request method is patched per test."""
        self.client = ClaudeClient("test-key", "claude-haiku-5-5")

    def respond(self, stop_reason: str, parsed: Copy | None) -> SimpleNamespace:
        """Return a parsed message stand-in."""
        return SimpleNamespace(stop_reason=stop_reason, parsed_output=parsed)

    def test_returns_validated_copy_and_model(self) -> None:
        """A finished response yields its parsed output."""
        with patch.object(
            self.client.client.messages,
            "parse",
            return_value=self.respond("end_turn", Copy(text="ok")),
        ) as parse:
            result = self.client.generate({"a": 1}, Copy, task="test", timeout_seconds=5)
        self.assertEqual((result.copy.text, result.model), ("ok", "claude-haiku-5-5"))
        kwargs = parse.call_args.kwargs
        self.assertEqual((kwargs["timeout"], kwargs["output_format"]), (5, Copy))
        self.assertEqual(kwargs["thinking"], {"type": "adaptive"})
        self.assertEqual(kwargs["output_config"], {"effort": "medium"})
        self.assertEqual(kwargs["max_tokens"], 4096 + ClaudeClient.THINKING_TOKENS)

    def test_reserves_thinking_tokens_above_the_answer_limit(self) -> None:
        """A caller's answer limit gets the reasoning reserve added to the request."""
        with patch.object(
            self.client.client.messages,
            "parse",
            return_value=self.respond("end_turn", Copy(text="ok")),
        ) as parse:
            self.client.generate({}, Copy, task="test", timeout_seconds=5, max_tokens=300)
        self.assertEqual(parse.call_args.kwargs["max_tokens"], 300 + ClaudeClient.THINKING_TOKENS)

    def test_rejects_refusals_truncation_and_missing_output(self) -> None:
        """Refusals, output limits and empty parses are unavailable generations."""
        for response in (
            self.respond("refusal", None),
            self.respond("max_tokens", None),
            self.respond("end_turn", None),
        ):
            with (
                self.subTest(stop_reason=response.stop_reason),
                patch.object(self.client.client.messages, "parse", return_value=response),
                self.assertRaises(DomainError) as raised,
            ):
                self.client.generate({}, Copy, task="test", timeout_seconds=5)
            self.assertEqual(raised.exception.code, "LLM_UNAVAILABLE")

    def test_maps_transport_and_validation_errors(self) -> None:
        """SDK and schema failures become unavailable generations."""
        request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
        for error in (
            anthropic.APITimeoutError(request),
            anthropic.APIConnectionError(request=request),
            ValueError("bad json"),
        ):
            with (
                self.subTest(error=type(error).__name__),
                patch.object(self.client.client.messages, "parse", side_effect=error),
                self.assertRaises(DomainError) as raised,
            ):
                self.client.generate({}, Copy, task="test", timeout_seconds=5)
            self.assertEqual(raised.exception.code, "LLM_UNAVAILABLE")

    def test_rejects_invalid_configuration(self) -> None:
        """Empty keys, empty models and bad timeouts fail before any request."""
        for key, model in (("", "claude-haiku-5-5"), ("key", " ")):
            with self.subTest(model=model), self.assertRaises(DomainError):
                ClaudeClient(key, model)
        with self.assertRaises(DomainError) as raised:
            self.client.generate({}, Copy, task="test", timeout_seconds=0)
        self.assertEqual(raised.exception.code, "CONFIGURATION_ERROR")
