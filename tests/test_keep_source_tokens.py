"""Narrow source-token and punctuation-only book markup regression checks."""
import json, unittest
from pathlib import Path
from types import SimpleNamespace
from fixture import modops  # noqa: F401
import modops_translate as tr

BOOK_ELLIPSIS = "[pagebreak]<font face='$HandwrittenFont'>\r\n...\r\n</font>"
KEPT = ("[/AttackCombE/]", "[/bp/]", "[BFCO-BaseTweaks-STYLE1]", "[isDWequipFX-perk]", "[isPowerAttackE]", BOOK_ELLIPSIS)
DIRECTIONS = ("[Cough]", "[Sigh]", "[Invisible]", "[Clear throat]", "[Blue Thistle]", "[Kissing]", "[Brief laughter]", "[Cut bonds]",
              "[Hidden]", "[Nod]", "[Wink]", "[Yawn]", "[Selects gift item]", "[Light snoring]", "[Heavy Cough]", "[Placeholder]")


class KeptSourceTokenTests(unittest.TestCase):
    def test_kept_tokens_directions_identifiers_book_markup_and_todo_accounting(self):
        words = {"attack", "power", "perk", "bp", "style"}
        for s in KEPT:
            self.assertTrue(tr.keep_source_text(s) and tr.keep_source_text(s, english_words=words) and tr.batch_problems(s, s) is None, s)
        dct = json.loads((Path(__file__).resolve().parents[1] / "config/cht-dictionary.json").read_text(encoding="utf-8-sig"))["entries"]
        for s in DIRECTIONS:
            self.assertTrue(s in dct and not tr.keep_source_text(s), s)
        for s in ("[fooBar]", "[hasPowerAttack]", "[ABCD-Style2]", "[/animationCode/]",
                  "[pagebreak]<p align='center'> ... </p>", "<font face='$HandwrittenFont'><br/>…</font>", "<p><b>?!</b></p>"):
            self.assertTrue(tr.keep_source_text(s), s)
        for s in ("[Clear throat]", "[Coughing loudly]", "[Blue-Thistle]", "[Cough][Sigh]", "Before [/bp/]", "[/bp/] after",
                  "[a-b]", "[ordinary]", "[DO-NOT-ENTER]", "[YES-NO]", "[HELP-ME]", "[FUS-RO-DAH]", "[ON-OFF]", "[NPC-Name]",
                  "<font face='$HandwrittenFont'>A lengthy message</font>", "[pagebreak]<p align='left'>... One word ...</p>",
                  "<br>Important!", "[pagebreak]<p>…[Cough]</p>", "[pagebreak]<font face='$HandwrittenFont'>\r\n</font>", "…"):
            self.assertFalse(tr.keep_source_text(s), s)
        real_texts = ("[Cough]", "A real sentence.")
        gaps = [{"text": v, "class": "EN", "mod": "Fixture", "surface": "plugin_text", "parsed": 0,
                 "record": "BOOK", "subrecord": "DESC", "plugin": "Fixture.esp", "formid": "01000001"} for v in (*KEPT, *real_texts)]
        scan = SimpleNamespace(ctx=SimpleNamespace(profile="Fixture"), gaps=gaps, parsed=[{"record": {"localized": False}}])
        todo = tr.cht_todo(scan)
        self.assertEqual(({"strings": 6, "unique": 6}, 2, 2), (todo["kept_source"], todo["strings"], todo["unique"]))
        self.assertEqual(set(real_texts), {i["en"] for b in tr.todo_batches(scan) for i in b})
        self.assertEqual(set(KEPT) | set(real_texts), {i["en"] for b in tr.todo_batches(scan, include_kept_source=True) for i in b})


if __name__ == "__main__":
    unittest.main()
