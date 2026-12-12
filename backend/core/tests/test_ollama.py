"""Exercise the actual generator transport with in-memory HTTP responses."""

import io
import json
from http.client import IncompleteRead
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from django.test import SimpleTestCase

from backend.core.campaigns.contracts import CampaignCopy
from backend.core.errors import DomainError
from backend.core.integrations.ollama import OllamaClient
from backend.core.tests.test_campaign import valid_copy


class OllamaClientTests(SimpleTestCase):
    def setUp(self) -> None:
        """Construct an isolated client and replace only its HTTP transport."""
        self.client = OllamaClient("http://generator.test", "fixture-model")
        transport = patch.object(self.client.opener, "open")
        self.open = transport.start()
        self.addCleanup(transport.stop)

    def test_structured_request_is_bounded_and_uses_one_model_call(self) -> None:
        """Send the actual output schema and return validated, attributed model output."""
        envelope = {
            "done": True,
            "model": "fixture-model",
            "message": {"content": valid_copy().model_dump_json()},
        }
        self.open.return_value = io.BytesIO(json.dumps(envelope).encode())
        result = self.client.generate(
            {"rules": "Use saved evidence."}, CampaignCopy, task="campaign", timeout_seconds=42
        )
        self.assertEqual(result.copy, valid_copy())
        self.assertEqual(result.model, "fixture-model")
        self.assertGreaterEqual(result.latency_ms, 0)
        self.open.assert_called_once()
        request = self.open.call_args.args[0]
        payload = json.loads(request.data)
        self.assertEqual(request.full_url, "http://generator.test/api/chat")
        self.assertEqual(self.open.call_args.kwargs, {"timeout": 42})
        self.assertEqual(payload["format"], CampaignCopy.model_json_schema())
        self.assertFalse(payload["stream"])
        self.assertEqual(payload["keep_alive"], "20m")
        self.assertFalse(payload["think"])
        self.assertIn("English", payload["messages"][0]["content"])
        self.assertEqual(
            payload["options"], {"temperature": 0, "num_ctx": 4096, "num_predict": 900}
        )

    def test_larger_prompts_retain_the_full_context_window(self) -> None:
        """Reserve enough room for UTF-8 input, system instructions and the reply."""
        envelope = {
            "done": True,
            "model": "fixture-model",
            "message": {"content": valid_copy().model_dump_json()},
        }
        self.open.return_value = io.BytesIO(json.dumps(envelope).encode())
        self.client.generate(
            {"source": "x" * 5200}, CampaignCopy, task="campaign", timeout_seconds=42
        )
        payload = json.loads(self.open.call_args.args[0].data)
        self.assertEqual(payload["options"]["num_ctx"], 12288)

    def test_invalid_or_incomplete_responses_never_produce_copy(self) -> None:
        """Reject invalid envelopes, wrong models, incomplete output, and invalid schemas."""
        cases = [
            b"not JSON",
            b"[]",
            b'{"done":false,"model":"fixture-model","message":{"content":"{}"}}',
            b'{"done":true,"model":"other-model","message":{"content":"{}"}}',
            b'{"done":true,"model":"fixture-model","message":{"content":{}}}',
            b'{"done":true,"model":"fixture-model","message":{"content":"{"}}',
            b'{"done":true,"model":"fixture-model","message":{"content":"{}"}}',
            json.dumps(
                {
                    "done": True,
                    "done_reason": "length",
                    "model": "fixture-model",
                    "message": {"content": valid_copy().model_dump_json()},
                }
            ).encode(),
        ]
        for body in cases:
            with self.subTest(body=body):
                self.open.reset_mock()
                self.open.return_value = io.BytesIO(body)
                with self.assertRaises(DomainError) as caught:
                    self.client.generate({}, CampaignCopy, task="campaign", timeout_seconds=60)
                self.assertEqual(caught.exception.code, "LLM_UNAVAILABLE")
                self.open.assert_called_once()

    def test_transport_failures_are_explicit_and_never_retried(self) -> None:
        """Sanitize expected transport failures while preserving their diagnostic causes."""
        failures = [
            HTTPError("http://generator.test", 500, "private upstream details", None, None),
            URLError("private upstream details"),
            TimeoutError("private upstream details"),
            IncompleteRead(b"private upstream details"),
        ]
        for failure in failures:
            with self.subTest(failure=type(failure).__name__):
                self.open.reset_mock()
                self.open.side_effect = failure
                with self.assertRaises(DomainError) as caught:
                    self.client.generate({}, CampaignCopy, task="campaign", timeout_seconds=60)
                self.assertEqual(caught.exception.code, "LLM_UNAVAILABLE")
                self.assertIs(caught.exception.__cause__, failure)
                self.assertNotIn("private", caught.exception.message)
                self.open.assert_called_once()

    def test_oversized_prompt_is_rejected_before_io(self) -> None:
        """Refuse a context that would not fit the model window without calling it."""
        context = {"rules": "x" * self.client.MAX_PROMPT_CHARS}
        with self.assertRaises(DomainError) as caught:
            self.client.generate(context, CampaignCopy, task="campaign", timeout_seconds=60)
        self.assertEqual(caught.exception.code, "LLM_UNAVAILABLE")
        self.open.assert_not_called()

    def test_oversized_response_is_rejected(self) -> None:
        """Enforce the response limit before attempting JSON decoding."""
        self.open.return_value = io.BytesIO(b"x" * (self.client.MAX_RESPONSE_BYTES + 1))
        with self.assertRaises(DomainError) as caught:
            self.client.generate({}, CampaignCopy, task="campaign", timeout_seconds=60)
        self.assertEqual(caught.exception.code, "LLM_UNAVAILABLE")
        self.open.assert_called_once()

    def test_invalid_configuration_is_rejected_before_io(self) -> None:
        """Reject missing models, invalid endpoints, and unbounded timeouts immediately."""
        for url, model in [
            ("file:///tmp/model", "fixture-model"),
            ("http://user:password@generator.test", "fixture-model"),
            ("http://generator.test", ""),
        ]:
            with self.subTest(url=url, model=model), self.assertRaises(DomainError) as caught:
                OllamaClient(url, model)
            self.assertEqual(caught.exception.code, "CONFIGURATION_ERROR")
        for timeout in [0, -1, float("inf"), float("nan")]:
            with self.subTest(timeout=timeout), self.assertRaises(DomainError) as caught:
                self.client.generate({}, CampaignCopy, task="campaign", timeout_seconds=timeout)
            self.assertEqual(caught.exception.code, "CONFIGURATION_ERROR")
        self.open.assert_not_called()
