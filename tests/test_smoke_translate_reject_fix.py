"""Source-only kept text and source-scoped glossary senses; no live game or import."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fixture import modops
import modops_translate as tr
import modops_model_translate as mt


class KeptSourceValidationSmoke(unittest.TestCase):
    def test_five_cipher_fonts_are_only_kept_when_every_letter_is_inside_them(self):
        for face in ("MageScriptFont", "DwemerFont", "DaedricFont",
                     "FalmerFont", "DragonFont"):
            source = "<font face='$" + face + "'>\r\nEFT HAVPCMRNMODI\r\n</font>"
            with self.subTest(face=face):
                self.assertTrue(tr.keep_source_text(source))
                self.assertIsNone(tr.batch_problems(source, source))
                self.assertIsNone(mt.check_answer({"en": source, "terms": []}, source))
                prose = source + " The Jarl returned."
                self.assertFalse(tr.keep_source_text(prose))
                self.assertEqual("value is not Traditional Chinese",
                                 mt.check_answer({"en": prose, "terms": []}, prose))
        handwritten = "<font face='$HandwrittenFont'>A lengthy message</font>"
        self.assertFalse(tr.keep_source_text(handwritten))

    def test_short_codes_and_single_letters_unchanged_are_valid(self):
        for code in ("BFCO", "ARMR", "CBBE 3BA", "MH-101", "I", "K",
                     "V", "VI", "VII", "VIII", "A", "ChJSh\t", "OohQ\t",
                     "NOTUSED", "PDGAXP", "PLAYSTATION"):
            with self.subTest(code=code):
                self.assertTrue(tr.keep_source_text(code))
                self.assertIsNone(mt.check_answer({"en": code, "terms": []}, code))
                self.assertIsNone(tr.batch_problems(code, code))

    def test_ordinary_english_titles_and_prose_cannot_be_echoed(self):
        for source in ("Junk It", "SKY UI", "Iron Sword",
                       "Press the button", "The Jarl returned",
                       "Temp", "Back", "Exit", "Open", "Save",
                       "xxx", "basdfggggg", "MASTeleport"):
            with self.subTest(source=source):
                self.assertFalse(tr.keep_source_text(source))
                self.assertEqual("value is not Traditional Chinese",
                                 mt.check_answer({"en": source, "terms": []}, source))
        self.assertFalse(tr.keep_source_text("<font face='$DwemerFont'>A</font> Honest prose"))

    def test_caps_ui_words_and_two_part_camel_are_prose_with_or_without_corpus(self):
        official = frozenset(("back", "exit", "menu", "help", "wait", "next",
                              "quit", "left", "right", "reset", "skill",
                              "enter", "shift", "goto", "upto"))
        ordinary = ("BACK", "EXIT", "MENU", "HELP", "WAIT", "NEXT", "QUIT",
                    "LEFT", "RIGHT", "RESET", "SKILL", "ENTER", "SHIFT",
                    "GoTo", "UpTo")
        for corpus in ((), official):
            for source in ordinary:
                with self.subTest(source=source, corpus=bool(corpus)):
                    self.assertFalse(tr.keep_source_text(
                        source, english_words=corpus))
                    self.assertEqual("value is not Traditional Chinese",
                                     tr.batch_problems(
                                         source, source, english_words=corpus))
                    self.assertEqual("value is not Traditional Chinese",
                                     mt.check_answer(
                                         {"en": source, "terms": []}, source,
                                         lowercase_words=corpus))

    def test_codes_stay_kept_with_and_without_corpus(self):
        official = frozenset(("back", "exit", "menu", "help", "wait",
                              "reset", "enter", "next", "skill", "ba"))
        for corpus in ((), official):
            for code in ("NPC", "HP", "HUD", "DLC", "BFCO", "MH-101",
                         "VI", "XBOX", "ARMR", "FEC", "CBBE 3BA", "ChJSh\t"):
                with self.subTest(code=code, corpus=bool(corpus)):
                    self.assertTrue(tr.keep_source_text(
                        code, english_words=corpus))
                    self.assertIsNone(tr.batch_problems(
                        code, code, english_words=corpus))

    def test_corpus_blocks_vowelless_words_not_protected_by_fallback(self):
        self.assertTrue(tr.keep_source_text("PSST"))
        self.assertFalse(tr.keep_source_text(
            "PSST", english_words=frozenset(("psst",))))
        self.assertEqual("value is not Traditional Chinese",
                         tr.batch_problems(
                             "PSST", "PSST", english_words={"psst"}))

    def test_format_codes_and_markup_remain_mandatory_even_for_source_codes(self):
        self.assertEqual("tags, placeholders, numbers or line breaks differ",
                         tr.batch_problems("MH-101", "裝備-102"))
        source = "<font face='$DwemerFont'>K</font>"
        self.assertEqual("tags, placeholders, numbers or line breaks differ",
                         tr.batch_problems(source, "<font face='$DragonFont'>字</font>"))
        self.assertEqual("value is not Traditional Chinese",
                         mt.check_answer({"en": "Junk It", "terms": []}, "Junk It"))


class GlossaryContextSmoke(unittest.TestCase):
    def test_homographs_are_advisory_only_in_explicit_alternate_senses(self):
        examples = (
            ("Iron Maiden", "Iron", "鐵製", "鐵處女"),
            ("Atronach Iron", "Iron", "鐵製", "元素鐵"),
            ("Have you heard of Meteoric Iron and Glass?", "Iron", "鐵製",
             "你聽過隕鐵與玻璃嗎？"),
            ("Heavy Load", "Load", "載入", "高負載"),
            ("Animal Strength Dummy", "Dummy", "假人", "野獸之力虛擬能力"),
            ("Xelzaz's Chocolate Vanilla Cake", "Vanilla", "原版", "巧克力香草蛋糕"),
            ("Sack of Flour", "Sack", "袋子", "麵粉袋"),
            ("Bow down before the lord!", "Bow", "弓", "向領主下跪！"),
            ("Have you seen the Pale Lady?", "the Pale", "蒼原", "你看過蒼白女士嗎？"),
            ("Shouts from drinking games", "Shouts", "龍吼", "飲酒遊戲的喊聲"),
            ("Those words... Vile.", "Vile", "維爾", "那些話……真卑劣。"),
            ("Steel Spiked Maul", "Maul", "摩爾", "鋼製尖刺大槌"),
            ("Heavy Armor Conditioning Kit", "Conditioning", "輕若無物", "重甲保養組"),
            ("Blades of Akatosh", "Blades", "刀鋒衛士", "阿卡托什之刃"),
            ("(Inhale) Ah...", "Inhale", "吸入", "（吸氣）啊……"),
            ("1 tsp Extract from Vanilla Plant", "Vanilla", "原版", "1 茶匙香草精"),
        )
        for en, term, value, zh in examples:
            with self.subTest(en=en):
                self.assertTrue(tr.glossary_context_advisory(en, term))
                self.assertIsNone(mt.check_answer(
                    {"en": en, "terms": [[term, value]]}, zh))

    def test_plain_iron_weapon_still_enforces_and_mixed_senses_fail_closed(self):
        for source in ("Iron Sword", "Iron Maiden and Iron Sword"):
            with self.subTest(source=source):
                self.assertFalse(tr.glossary_context_advisory(source, "Iron"))
        self.assertEqual("glossary term not preserved: Iron",
                         mt.check_answer({"en": "Iron Sword",
                                          "terms": [["Iron", "鐵製"]]}, "鐵劍"))
        self.assertIsNone(mt.check_answer(
            {"en": "Iron Sword", "terms": [["Iron", "鐵製"]]}, "鐵製長劍"))
        index = tr.glossary_index({"Iron": "鐵製", "Whiterun": "白漫城"})
        self.assertIn(["Iron", "鐵製"], tr.glossary_hits("Iron Sword", index))
        self.assertNotIn(["Iron", "鐵製"], tr.glossary_hits("Iron Maiden", index))

    def test_proper_place_and_character_names_remain_enforced(self):
        for name, zh in (("Whiterun", "白漫城"), ("Thalmor", "梭默"),
                         ("Markarth", "馬卡斯"), ("Dragonborn", "龍裔")):
            source = "Meet " + name + " tomorrow."
            with self.subTest(name=name):
                self.assertFalse(tr.glossary_context_advisory(source, name))
                self.assertEqual("glossary term not preserved: " + name,
                                 mt.check_answer({"en": source,
                                                  "terms": [[name, zh]]},
                                                 "明天見面。"))

    def test_mainland_vocab_and_editor_ids_still_fail(self):
        self.assertEqual("mainland vocabulary: 按鍵綁定",
                         mt.check_answer({"en": "Mark Junk keybinding", "terms": []},
                                         "標記垃圾按鍵綁定", taiwan=("按鍵綁定",)))
        self.assertEqual("mainland vocabulary: 組件",
                         mt.check_answer({"en": "Components are ready.", "terms": []},
                                         "組件已準備好", taiwan=("組件",)))
        self.assertEqual("plugin name, FormID or EditorID changed",
                         mt.check_answer(
                             {"en": "Fury_Rampage Stack Enemy", "terms": []},
                             "狂怒_暴走疊層（敵人）"))

class KeptSourceQueueSmoke(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="kept-source-queue-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.profile = self.root / "profile"
        self.profile.mkdir()
        self.catalog = self.root / "catalog.json"
        self.catalog.write_text('{"scale": {}}', encoding="utf-8")
        self.ctx = SimpleNamespace(profile_dir=self.profile, game=self.root,
                                   catalogue=self.catalog, profile="Fixture")
        self.official = {"schema": mt.SCHEMA, "entries": {},
                         "ambiguous": {}, "sources": []}

    def scan(self, *sources):
        gaps = [{"text": source, "class": "EN", "mod": "Fixture",
                 "surface": "plugin_text", "parsed": 0,
                 "record": "BOOK", "subrecord": "DESC",
                 "formid": "01000100", "plugin": "Fixture.esp"}
                for source in sources]
        return SimpleNamespace(ctx=self.ctx, gaps=gaps,
                               parsed=[{"record": {"localized": False}}])

    def test_kept_source_not_in_new_todo_or_cht_todo_count(self):
        mage = "<font face='$MageScriptFont'>ABC XYZ</font>"
        scan = self.scan("BFCO", mage, "Junk It", "Iron Sword")
        pending = tr.cht_todo(scan)
        self.assertEqual((2, 2), (pending["strings"], pending["unique"]))
        self.assertEqual({"strings": 2, "unique": 2}, pending["kept_source"])
        self.assertEqual({"Iron Sword", "Junk It"},
                         {item["text"] for row in pending["mods"]
                          for item in row["entries"]})
        exported = [row["en"] for chunk in tr.todo_batches(scan) for row in chunk]
        self.assertEqual({"Junk It", "Iron Sword"}, set(exported))
        rebinding = [row["en"] for chunk in tr.todo_batches(
            scan, include_kept_source=True) for row in chunk]
        self.assertEqual({"BFCO", mage, "Junk It", "Iron Sword"}, set(rebinding))

    def test_todo_and_model_batch_use_official_corpus_words_when_available(self):
        scan = self.scan("BACK", "MENU", "GoTo", "PSST", "BFCO", "NPC")
        corpus = frozenset(("back", "menu", "goto", "psst"))
        without = tr.cht_todo(scan)
        self.assertEqual((3, 3), (without["strings"], without["kept_source"]["strings"]))
        with_words = tr.cht_todo(scan, english_words=corpus)
        self.assertEqual((4, 2), (with_words["strings"],
                                  with_words["kept_source"]["strings"]))
        queue = mt._mod_todo(scan, known={}, index=None, english_words=corpus)
        self.assertEqual({"BACK", "MENU", "GoTo", "PSST"},
                         {row["en"] for row in queue})
        self.assertEqual({"BACK", "MENU", "GoTo", "PSST"},
                         {row["en"] for part in tr.todo_batches(
                             scan, english_words=corpus) for row in part})

    def test_previously_signed_code_answer_imports_after_two_strikes_and_is_recorded(self):
        scan = self.scan("BFCO")
        queue = self.root / "old-signed-queue"
        with mock.patch.object(tr, "harvest_dictionary",
                               return_value={"entries": {}}), \
             mock.patch.object(tr, "keep_source_text", return_value=False):
            exported = mt.export_translation_queue(
                self.ctx, queue, scan=scan,
                official_loader=lambda *_: self.official,
                report=lambda _msg: None)
        self.assertEqual(1, exported["strings"])
        manifest = json.loads((queue / "manifest.json").read_text(encoding="utf-8"))
        receipt = manifest["batches"][0]
        (queue / "out" / receipt["file"]).write_text(
            '{"BFCO": "BFCO"}', encoding="utf-8")
        state_path = self.profile / mt.STATE_FILE
        state = json.loads(state_path.read_text(encoding="utf-8"))
        state["rejected_runs"] = {
            mt._digest("BFCO"): {"source_sha256": exported["rules_id"],
                                 "runs": 2, "reason": "value is not Traditional Chinese"}}
        mt._save(state_path, state)
        with mock.patch.object(tr, "harvest_dictionary", return_value={"entries": {}}):
            result = mt.import_translation_answers(
                self.ctx, queue, scan=scan,
                official_loader=lambda *_: self.official,
                report=lambda _msg: None)
        self.assertEqual((1, 1, 0),
                         (result["accepted"], result["kept_source"],
                          result["rejected"]))
        self.assertEqual("BFCO", tr.load_dictionary(
            self.profile / mt.LEARNED_FILE)["BFCO"])
        saved = json.loads(state_path.read_text(encoding="utf-8"))
        self.assertNotIn(mt._digest("BFCO"), saved["rejected_runs"])
        self.assertEqual(["BFCO"], saved["imported_batches"][
            receipt["batch_id"]]["kept_source_keys"])


if __name__ == "__main__":
    unittest.main()
