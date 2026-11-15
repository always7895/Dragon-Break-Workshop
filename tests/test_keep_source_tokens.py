"""Narrow source-token and punctuation-only book markup regression checks.

Only in-memory scan fixtures are used; no MO2, game, or live E: files.
"""
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from fixture import modops  # noqa: F401 - establish tools import path
import modops_translate as tr


BOOK_ELLIPSIS = "[pagebreak]<font face='$HandwrittenFont'>\r\n...\r\n</font>"
KEPT = (
    "[/AttackCombE/]",
    "[/bp/]",
    "[BFCO-BaseTweaks-STYLE1]",
    "[isDWequipFX-perk]",
    "[isPowerAttackE]",
    BOOK_ELLIPSIS,
)

# Every direction below is a real key in config/cht-dictionary.json.
DIRECTIONS = (
    "[Cough]", "[Sigh]", "[Invisible]", "[Clear throat]",
    "[Blue Thistle]", "[Kissing]", "[Brief laughter]", "[Cut bonds]",
    "[Hidden]", "[Nod]", "[Wink]", "[Yawn]",
    "[Selects gift item]", "[Light snoring]", "[Heavy Cough]",
    "[Placeholder]",
)


class KeptSourceTokenTests(unittest.TestCase):
    def test_six_live_opaque_sources_are_kept_without_exact_string_allowlist(self):
        for source in KEPT:
            with self.subTest(source=source):
                self.assertTrue(tr.keep_source_text(source))
                self.assertTrue(tr.keep_source_text(
                    source, english_words={"attack", "power", "perk", "bp", "style"}))
                self.assertIsNone(tr.batch_problems(source, source))

    def test_real_dictionary_bracketed_directions_are_not_kept(self):
        dictionary = json.loads((Path(__file__).resolve().parents[1] /
                                 "config/cht-dictionary.json").read_text(
                                     encoding="utf-8-sig"))["entries"]
        for source in DIRECTIONS:
            with self.subTest(source=source):
                self.assertIn(source, dictionary)
                self.assertFalse(tr.keep_source_text(source))

    def test_identifier_shape_is_required_and_not_embedded_prose(self):
        for source in ("[fooBar]", "[hasPowerAttack]", "[ABCD-Style2]",
                       "[/animationCode/]"):
            with self.subTest(source=source):
                self.assertTrue(tr.keep_source_text(source))
        for source in ("[Clear throat]", "[Coughing loudly]", "[Blue-Thistle]",
                       "[Cough][Sigh]", "Before [/bp/]", "[/bp/] after",
                       "[a-b]", "[ordinary]", "[DO-NOT-ENTER]", "[YES-NO]",
                       "[HELP-ME]", "[FUS-RO-DAH]", "[ON-OFF]", "[NPC-Name]"):
            with self.subTest(source=source):
                self.assertFalse(tr.keep_source_text(source))

    def test_book_markup_is_kept_only_with_visible_punctuation(self):
        for source in (
            "[pagebreak]<p align='center'> ... </p>",
            "<font face='$HandwrittenFont'><br/>…</font>",
            "<p><b>?!</b></p>",
        ):
            with self.subTest(source=source):
                self.assertTrue(tr.keep_source_text(source))
        for source in (
            "<font face='$HandwrittenFont'>A lengthy message</font>",
            "[pagebreak]<p align='left'>... One word ...</p>",
            "<br>Important!",
            "[pagebreak]<p>…[Cough]</p>",
            "[pagebreak]<font face='$HandwrittenFont'>\r\n</font>",
            "…",
        ):
            with self.subTest(source=source):
                self.assertFalse(tr.keep_source_text(source))

    def test_kept_source_accounting_and_explicit_reinclusion(self):
        real_texts = ("[Cough]", "A real sentence.")
        gaps = [
            {"text": value, "class": "EN", "mod": "Fixture",
             "surface": "plugin_text", "parsed": 0, "record": "BOOK",
             "subrecord": "DESC", "plugin": "Fixture.esp", "formid": "01000001"}
            for value in (*KEPT, *real_texts)
        ]
        scan = SimpleNamespace(
            ctx=SimpleNamespace(profile="Fixture"),
            gaps=gaps, parsed=[{"record": {"localized": False}}],
        )
        todo = tr.cht_todo(scan)
        self.assertEqual({"strings": 6, "unique": 6}, todo["kept_source"])
        self.assertEqual((2, 2), (todo["strings"], todo["unique"]))
        regular = {item["en"] for batch in tr.todo_batches(scan)
                   for item in batch}
        self.assertEqual(set(real_texts), regular)
        explicit = {item["en"] for batch in tr.todo_batches(
            scan, include_kept_source=True) for item in batch}
        self.assertEqual(set(KEPT) | set(real_texts), explicit)


if __name__ == "__main__":
    unittest.main()
