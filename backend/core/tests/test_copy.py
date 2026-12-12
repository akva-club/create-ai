"""Shared copy rules: prohibited vocabulary, model instruction and copied captions."""

from django.test import SimpleTestCase

from backend.core.common.copy import NON_ENGLISH, PLACEHOLDER, UNSUPPORTED_CLAIM, CopyRules


class CopyRulesTests(SimpleTestCase):
    """Validation and instruction come from one term list."""

    def test_violations_are_reported_in_stable_order(self) -> None:
        """Collect each issue once across texts, in a fixed order."""
        rules = CopyRules()
        self.assertEqual(rules.violations(["A quiet song for late walks."]), [])
        self.assertEqual(
            rules.violations(["{name} gets views", "Café", "Day 2"]),
            [NON_ENGLISH, UNSUPPORTED_CLAIM, PLACEHOLDER],
        )
        for text in ["Go viral", "Guaranteed", "Costs $5", "Huge reach", "Ten euros"]:
            with self.subTest(text=text):
                self.assertEqual(rules.violations([text]), [UNSUPPORTED_CLAIM])
        self.assertEqual(rules.violations(["Return only JSON"]), [PLACEHOLDER])

    def test_extra_words_extend_shared_terms(self) -> None:
        """Task words are prohibited only by the rules that add them."""
        self.assertEqual(CopyRules().violations(["A target audience"]), [])
        rules = CopyRules(extra_words=("audience",))
        self.assertEqual(rules.violations(["A target audience"]), [UNSUPPORTED_CLAIM])
        self.assertEqual(rules.violations(["Audiences grow"]), [])

    def test_instruction_names_every_prohibited_term(self) -> None:
        """The model is told every word, stem and symbol validation rejects."""
        rules = CopyRules(extra_words=("audience",))
        instruction = rules.instruction()
        for term in [*rules.words, *CopyRules.STEMS, *CopyRules.SYMBOLS]:
            with self.subTest(term=term):
                self.assertIn(term, instruction)
        self.assertEqual(rules.violations([instruction]), [UNSUPPORTED_CLAIM, PLACEHOLDER])

    def test_copies_caption(self) -> None:
        """Detect equal, contained and mostly overlapping hooks."""
        captions = ["Morning routine with coffee and records"]
        self.assertTrue(CopyRules.copies_caption("morning routine with coffee", captions))
        self.assertTrue(
            CopyRules.copies_caption("Morning routine with coffee and records!", captions)
        )
        self.assertFalse(CopyRules.copies_caption("Morning sounds different", captions))
        self.assertFalse(CopyRules.copies_caption("Anything", ["", "   "]))
