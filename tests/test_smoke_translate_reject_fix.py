"""Source-only kept text and source-scoped glossary senses; no live game or import."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import modops_translate as tr
import modops_model_translate as mt
class KeptSourceValidationSmoke(unittest.TestCase):
    def test_cipher_fonts_short_codes_prose_and_corpus_rules(self):
        for face in ("MageScriptFont", "DwemerFont", "DaedricFont", "FalmerFont", "DragonFont"):
            src = f"<font face='${face}'>\r\nEFT HAVPCMRNMODI\r\n</font>"
            with self.subTest(face=face):
                self.assertTrue(tr.keep_source_text(src) and tr.batch_problems(src, src) is None and mt.check_answer({"en": src, "terms": []}, src) is None)
                prose = src + " The Jarl returned."
                self.assertFalse(tr.keep_source_text(prose))
                self.assertEqual("value is not Traditional Chinese", mt.check_answer({"en": prose, "terms": []}, prose))
        self.assertFalse(tr.keep_source_text("<font face='$HandwrittenFont'>A lengthy message</font>"))
        self.assertFalse(tr.keep_source_text("<font face='$DwemerFont'>A</font> Honest prose"))
        for code in ("BFCO", "ARMR", "CBBE 3BA", "MH-101", "I", "K", "V", "VI", "VII", "VIII", "A", "ChJSh\t", "OohQ\t", "NOTUSED", "PDGAXP", "PLAYSTATION"):
            with self.subTest(code=code):
                self.assertTrue(tr.keep_source_text(code) and mt.check_answer({"en": code, "terms": []}, code) is None and tr.batch_problems(code, code) is None)
        for src in ("Junk It", "SKY UI", "Iron Sword", "Press the button", "The Jarl returned", "Temp", "Back", "Exit", "Open", "Save", "xxx", "basdfggggg", "MASTeleport"):
            with self.subTest(source=src):
                self.assertFalse(tr.keep_source_text(src))
                self.assertEqual("value is not Traditional Chinese", mt.check_answer({"en": src, "terms": []}, src))
        official = frozenset(("back", "exit", "menu", "help", "wait", "next", "quit", "left", "right", "reset", "skill", "enter", "shift", "goto", "upto", "ba"))
        for corpus in ((), official):
            for src in ("BACK", "EXIT", "MENU", "HELP", "WAIT", "NEXT", "QUIT", "LEFT", "RIGHT", "RESET", "SKILL", "ENTER", "SHIFT", "GoTo", "UpTo"):
                with self.subTest(source=src, corpus=bool(corpus)):
                    self.assertFalse(tr.keep_source_text(src, english_words=corpus))
                    self.assertEqual("value is not Traditional Chinese", tr.batch_problems(src, src, english_words=corpus))
                    self.assertEqual("value is not Traditional Chinese", mt.check_answer({"en": src, "terms": []}, src, lowercase_words=corpus))
            for code in ("NPC", "HP", "HUD", "DLC", "BFCO", "MH-101", "VI", "XBOX", "ARMR", "FEC", "CBBE 3BA", "ChJSh\t"):
                with self.subTest(code=code, corpus=bool(corpus)):
                    self.assertTrue(tr.keep_source_text(code, english_words=corpus) and tr.batch_problems(code, code, english_words=corpus) is None)
        self.assertTrue(tr.keep_source_text("PSST") and not tr.keep_source_text("PSST", english_words=frozenset(("psst",))))
        self.assertEqual("value is not Traditional Chinese", tr.batch_problems("PSST", "PSST", english_words={"psst"}))
        self.assertEqual("tags, placeholders, numbers or line breaks differ", tr.batch_problems("MH-101", "裝備-102"))
        self.assertEqual("tags, placeholders, numbers or line breaks differ", tr.batch_problems("<font face='$DwemerFont'>K</font>", "<font face='$DragonFont'>字</font>"))
        self.assertEqual("value is not Traditional Chinese", mt.check_answer({"en": "Junk It", "terms": []}, "Junk It"))
class GlossaryContextSmoke(unittest.TestCase):
    def test_homographs_enforced_names_and_mainland_vocab(self):
        for en, term, val, zh in ( ("Iron Maiden", "Iron", "鐵製", "鐵處女"), ("Atronach Iron", "Iron", "鐵製", "元素鐵"), ("Have you heard of Meteoric Iron and Glass?", "Iron", "鐵製", "你聽過隕鐵與玻璃嗎？"), ("Heavy Load", "Load", "載入", "高負載"), ("Animal Strength Dummy", "Dummy", "假人", "野獸之力虛擬能力"), ("Xelzaz's Chocolate Vanilla Cake", "Vanilla", "原版", "巧克力香草蛋糕"), ("Sack of Flour", "Sack", "袋子", "麵粉袋"), ("Bow down before the lord!", "Bow", "弓", "向領主下跪！"), ("Have you seen the Pale Lady?", "the Pale", "蒼原", "你看過蒼白女士嗎？"), ("Shouts from drinking games", "Shouts", "龍吼", "飲酒遊戲的喊聲"), ("Those words... Vile.", "Vile", "維爾", "那些話……真卑劣。"), ("Steel Spiked Maul", "Maul", "摩爾", "鋼製尖刺大槌"), ("Heavy Armor Conditioning Kit", "Conditioning", "輕若無物", "重甲保養組"), ("Blades of Akatosh", "Blades", "刀鋒衛士", "阿卡托什之刃"), ("(Inhale) Ah...", "Inhale", "吸入", "（吸氣）啊……"), ("1 tsp Extract from Vanilla Plant", "Vanilla", "原版", "1 茶匙香草精")):
            with self.subTest(en=en):
                self.assertTrue(tr.glossary_context_advisory(en, term) and mt.check_answer({"en": en, "terms": [[term, val]]}, zh) is None)
        for src in ("Iron Sword", "Iron Maiden and Iron Sword"):
            self.assertFalse(tr.glossary_context_advisory(src, "Iron"))
        self.assertEqual("glossary term not preserved: Iron", mt.check_answer({"en": "Iron Sword", "terms": [["Iron", "鐵製"]]}, "鐵劍"))
        self.assertIsNone(mt.check_answer({"en": "Iron Sword", "terms": [["Iron", "鐵製"]]}, "鐵製長劍"))
        idx = tr.glossary_index({"Iron": "鐵製", "Whiterun": "白漫城"})
        self.assertTrue(["Iron", "鐵製"] in tr.glossary_hits("Iron Sword", idx) and ["Iron", "鐵製"] not in tr.glossary_hits("Iron Maiden", idx))
        for name, zh in (("Whiterun", "白漫城"), ("Thalmor", "梭默"), ("Markarth", "馬卡斯"), ("Dragonborn", "龍裔")):
            src = f"Meet {name} tomorrow."
            with self.subTest(name=name):
                self.assertFalse(tr.glossary_context_advisory(src, name))
                self.assertEqual(f"glossary term not preserved: {name}", mt.check_answer({"en": src, "terms": [[name, zh]]}, "明天見面。"))
        self.assertEqual("mainland vocabulary: 按鍵綁定", mt.check_answer({"en": "Mark Junk keybinding", "terms": []}, "標記垃圾按鍵綁定", taiwan=("按鍵綁定",)))
        self.assertEqual("mainland vocabulary: 組件", mt.check_answer({"en": "Components are ready.", "terms": []}, "組件已準備好", taiwan=("組件",)))
        self.assertEqual("plugin name, FormID or EditorID changed", mt.check_answer({"en": "Fury_Rampage Stack Enemy", "terms": []}, "狂怒_暴走疊層（敵人）"))
class KeptSourceQueueSmoke(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="kept-source-queue-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.profile = self.root / "profile"
        self.profile.mkdir()
        self.catalog = self.root / "catalog.json"
        self.catalog.write_text('{"scale": {}}', encoding="utf-8")
        self.ctx = SimpleNamespace(profile_dir=self.profile, game=self.root, catalogue=self.catalog, profile="Fixture")
        self.official = {"schema": mt.SCHEMA, "entries": {}, "ambiguous": {}, "sources": []}
    def scan(self, *sources):
        gaps = [{"text": s, "class": "EN", "mod": "Fixture", "surface": "plugin_text", "parsed": 0, "record": "BOOK", "subrecord": "DESC", "formid": "01000100", "plugin": "Fixture.esp"} for s in sources]
        return SimpleNamespace(ctx=self.ctx, gaps=gaps, parsed=[{"record": {"localized": False}}])
    def test_kept_source_queue_corpus_and_two_strike_import(self):
        mage = "<font face='$MageScriptFont'>ABC XYZ</font>"
        scan = self.scan("BFCO", mage, "Junk It", "Iron Sword")
        pending = tr.cht_todo(scan)
        self.assertEqual(((2, 2), {"strings": 2, "unique": 2}, {"Iron Sword", "Junk It"}), ((pending["strings"], pending["unique"]), pending["kept_source"], {i["text"] for r in pending["mods"] for i in r["entries"]}))
        self.assertEqual({"Junk It", "Iron Sword"}, {r["en"] for ch in tr.todo_batches(scan) for r in ch})
        self.assertEqual({"BFCO", mage, "Junk It", "Iron Sword"}, {r["en"] for ch in tr.todo_batches(scan, include_kept_source=True) for r in ch})
        sc2 = self.scan("BACK", "MENU", "GoTo", "PSST", "BFCO", "NPC")
        corpus = frozenset(("back", "menu", "goto", "psst"))
        wo, ww = tr.cht_todo(sc2), tr.cht_todo(sc2, english_words=corpus)
        self.assertEqual(((3, 3), (4, 2)), ((wo["strings"], wo["kept_source"]["strings"]), (ww["strings"], ww["kept_source"]["strings"])))
        self.assertEqual({"BACK", "MENU", "GoTo", "PSST"}, {r["en"] for r in mt._mod_todo(sc2, known={}, index=None, english_words=corpus)})
        self.assertEqual({"BACK", "MENU", "GoTo", "PSST"}, {r["en"] for part in tr.todo_batches(sc2, english_words=corpus) for r in part})
        sc3, queue = self.scan("BFCO"), self.root / "old-signed-queue"
        with mock.patch.object(tr, "harvest_dictionary", return_value={"entries": {}}), mock.patch.object(tr, "keep_source_text", return_value=False):
            exp = mt.export_translation_queue(self.ctx, queue, scan=sc3, official_loader=lambda *_: self.official, report=lambda _m: None)
        self.assertEqual(1, exp["strings"])
        rec = json.loads((queue / "manifest.json").read_text(encoding="utf-8"))["batches"][0]
        (queue / "out" / rec["file"]).write_text('{"BFCO": "BFCO"}', encoding="utf-8")
        sp = self.profile / mt.STATE_FILE
        st = json.loads(sp.read_text(encoding="utf-8"))
        st["rejected_runs"] = {mt._digest("BFCO"): {"source_sha256": exp["rules_id"], "runs": 2, "reason": "value is not Traditional Chinese"}}
        mt._save(sp, st)
        with mock.patch.object(tr, "harvest_dictionary", return_value={"entries": {}}):
            res = mt.import_translation_answers(self.ctx, queue, scan=sc3, official_loader=lambda *_: self.official, report=lambda _m: None)
        saved = json.loads(sp.read_text(encoding="utf-8"))
        self.assertEqual(((1, 1, 0), "BFCO", False, ["BFCO"]), ((res["accepted"], res["kept_source"], res["rejected"]), tr.load_dictionary(self.profile / mt.LEARNED_FILE)["BFCO"], mt._digest("BFCO") in saved["rejected_runs"], saved["imported_batches"][rec["batch_id"]]["kept_source_keys"]))
if __name__ == "__main__":
    unittest.main()
