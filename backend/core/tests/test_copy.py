"""Shared copy rules: prohibited vocabulary, model instruction and copied captions."""

from django.test import SimpleTestCase

from backend.core.common.copy import (
    NON_ENGLISH,
    PLACEHOLDER,
    UNSUPPORTED_CLAIM,
    CopyRules,
    SourceCaptions,
)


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
        terms = [*rules.words, *CopyRules.STEMS, *CopyRules.SYMBOLS, *CopyRules.PLACEHOLDER_WORDS]
        for term in terms:
            with self.subTest(term=term):
                self.assertIn(term, instruction)
        self.assertEqual(rules.violations([instruction]), [UNSUPPORTED_CLAIM, PLACEHOLDER])

    def test_quoted_source_values_may_repeat(self) -> None:
        """Observed names pass whole or in part; other non-English text still fails."""
        rules = CopyRules()
        title, artist = "«Ágætis byrjun» - «Hoppípolla» HD", "Sigur Rós"
        quoted = [title, artist, ""]
        reply = f"You shared {title} by {artist}. Plan the Hoppípolla release?"
        self.assertEqual(rules.violations([reply], quoted), [])
        self.assertEqual(rules.violations([reply]), [NON_ENGLISH])
        self.assertEqual(rules.violations(["Promote Hoppípollu now"], quoted), [NON_ENGLISH])
        self.assertEqual(rules.violations(["Song [Live]"], ["Song [Live]"]), [])
        self.assertEqual(rules.violations(["Song [Live] TODO"], ["Song [Live]"]), [PLACEHOLDER])
        self.assertIn("except names quoted exactly", rules.plain_text_instruction("the title"))
        self.assertNotIn("except", rules.plain_text_instruction())

    def test_placeholder_words_are_rejected(self) -> None:
        """Every placeholder word the instruction names is rejected in any case."""
        rules = CopyRules()
        for word in CopyRules.PLACEHOLDER_WORDS:
            with self.subTest(word=word):
                self.assertEqual(rules.violations([f"Add a {word.upper()} here"]), [PLACEHOLDER])
        self.assertEqual(rules.violations([rules.plain_text_instruction()]), [PLACEHOLDER])


class SourceCaptionsTests(SimpleTestCase):
    """Copied hooks are detected without flagging short or unrelated captions."""

    def test_detects_equal_contained_and_overlapping_hooks(self) -> None:
        """Detect equal, contained and mostly overlapping hooks."""
        sources = SourceCaptions(["Morning routine with coffee and records"])
        self.assertTrue(sources.copied_by("morning routine with coffee"))
        self.assertTrue(sources.copied_by("Morning routine with coffee and records!"))
        self.assertTrue(sources.copied_by("Morning routine with coffee and old records"))
        self.assertFalse(sources.copied_by("Morning sounds different"))

    def test_short_or_blank_captions_do_not_flag_hooks(self) -> None:
        """A short caption inside a longer hook is not a copy; blank captions are ignored."""
        sources = SourceCaptions(["a", "love", "", "   "])
        self.assertFalse(sources.copied_by("A quiet love song for late walks"))
        self.assertTrue(sources.copied_by("Love"))
        self.assertEqual(len(sources.sources), 2)
