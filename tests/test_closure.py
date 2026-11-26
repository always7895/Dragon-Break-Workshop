"""English closure export, import validators and Nexus CHT search (T6a). Synthetic data only."""
import json
import struct
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import fixture  # noqa: F401  (puts tools/ on sys.path)
import modops_closure as cl
from test_smoke_translate import group, plugin_bytes, record, sub, z


def gap(mod, text, *, plugin="A.esp", formid="a.esp:000800", record="WEAP", field="FULL",
        surface="plugin_text", cls="EN", parsed=0, origin="a.esp", oid=0x800):
    return {"mod": mod, "surface": surface, "plugin": plugin, "formid": formid, "record": record,
            "subrecord": field, "n": 0, "text": text, "class": cls, "parsed": parsed,
            "origin": origin, "object_id": oid}


def scan(*gaps, edids=None, path=None):
    parsed = [{"path": path, "name": "A.esp", "record": {"edids": edids or {}}}]
    return SimpleNamespace(gaps=list(gaps), parsed=parsed, ctx=SimpleNamespace(profile="Synthetic"))


NL = chr(10)


class ExportSmoke(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="closure-test-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def lines(self, name):
        return [json.loads(x) for x in (self.root / name).read_text(encoding="utf-8").splitlines()]

    def test_filters_dedupe_and_chunks(self):
        gaps = [gap("ModA", f"Sword number {i} of fate", formid=f"a.esp:{0x800 + i:06X}",
                    oid=0x800 + i) for i in range(5)]
        gaps.append(gap("ModA", "Sword number 0 of fate", formid="a.esp:000999", oid=0x999))
        gaps.append(gap("ModB", "Sword number 0 of fate", formid="b.esp:000800"))
        gaps.append(gap("ModA", "$KEY", surface="translation_txt", record="txt", field="value"))
        gaps.append(gap("ModA", "CBBE 3BA", cls="EN"))  # technical id, stays source
        gaps.append(gap("ModA", "already", cls="CHT"))
        gaps.append(gap("ModB", "Other text here", formid="b.esp:000801"))
        manifest = cl.export_batches(scan(*gaps, edids={("a.esp", 0x800): b"MyEdid"}),
                                     self.root, chunk=2)
        self.assertEqual({"mods": 2, "unique": 6, "strings": 8, "batches": 4}, manifest["totals"])
        mod_a = next(m for m in manifest["mods"] if m["mod"] == "ModA")
        self.assertEqual([2, 2, 1], [f["lines"] for f in mod_a["files"]])
        first = self.lines(mod_a["files"][0]["file"])
        zero = next(r for r in first if r["en"] == "Sword number 0 of fate")
        self.assertEqual(3, zero["count"])
        self.assertEqual("MyEdid", zero["editor_id"])
        self.assertEqual(["ModB"], zero["shared_with"])
        self.assertEqual(cl.text_id("Sword number 0 of fate"), zero["id"])
        self.assertEqual(["A.esp|a.esp:000999|WEAP.FULL"], zero["also"])
        texts = {r["en"] for m in manifest["mods"] for f in m["files"] for r in self.lines(f["file"])}
        self.assertNotIn("$KEY", texts)
        self.assertNotIn("CBBE 3BA", texts)
        self.assertNotIn("already", texts)

    def test_known_texts_are_flagged_or_skipped(self):
        gaps = [gap("ModA", "Known text here", oid=0x800), gap("ModA", "Unknown text here", oid=0x801,
                                                              formid="a.esp:000801")]
        known = {"Known text here": "已知文字"}
        flagged = cl.export_batches(scan(*gaps), self.root, known=known)
        rows = [json.loads(x) for f in flagged["mods"][0]["files"]
                for x in (self.root / f["file"]).read_text(encoding="utf-8").splitlines()]
        self.assertEqual([True, None], [r.get("has_entry") for r in rows])
        self.assertEqual("已知文字", rows[0]["known_cht"])
        skipped = cl.export_batches(scan(*gaps), self.root, known=known, skip_known=True)
        self.assertEqual((1, 1), (skipped["totals"]["unique"], skipped["skipped_known"]))

    def test_speaker_comes_from_conditions(self):
        npc, voice = 0x00000802, 0x00000803

        def ctda(function, param):
            return sub("CTDA", struct.pack("<B3xfH2xIIII", 0, 1.0, function, param, 0, 0, 0)
                       + bytes(4))
        info = record("INFO", 0x01000804, [sub("NAM1", z("Hello there")), ctda(72, npc),
                                           ctda(426, voice), ctda(566, 7)])
        dial = record("DIAL", 0x01000803, [sub("EDID", z("MyTopic"))])
        path = self.root / "a.esp"
        path.write_bytes(plugin_bytes([group("DIAL", dial + group(struct.pack("<I", 0x01000803),
                                                                  info, 7))], masters=("base.esm",)))
        found = cl.dialogue_context(path, scan(edids={("base.esm", 0x802): b"MyNpc"}))
        context = found[("a.esp", 0x804)]
        self.assertEqual("base.esm:000802 MyNpc", context["speaker"])
        self.assertEqual("base.esm:000803", context["voice_type"])
        self.assertEqual("7", context["quest_alias"])

    def test_rerun_is_identical_and_drops_stale_chunks(self):
        gaps = [gap("ModA", f"Line {i} to translate", oid=0x800 + i, formid=f"a.esp:{i:06X}")
                for i in range(4)]
        cl.export_batches(scan(*gaps), self.root, chunk=1)
        before = {p.name: p.read_bytes() for p in self.root.glob("*.jsonl")}
        self.assertEqual(4, len(before))
        cl.export_batches(scan(*gaps), self.root, chunk=1)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.root.glob("*.jsonl")})
        cl.export_batches(scan(*gaps[:1]), self.root, chunk=1)
        self.assertEqual(1, len(list(self.root.glob("*.jsonl"))))

    def test_dialogue_context_reads_topic_quest_and_speaker(self):
        quest, npc = 0x00000801, 0x00000802
        info = record("INFO", 0x01000804, [sub("ANAM", struct.pack("<I", npc)),
                                           sub("NAM1", z("Hello there"))])
        dial = record("DIAL", 0x01000803, [sub("EDID", z("MyTopic")), sub("FULL", z("Chat")),
                                           sub("QNAM", struct.pack("<I", quest))])
        data = plugin_bytes([group("DIAL", dial + group(struct.pack("<I", 0x01000803), info, 7))],
                            masters=("base.esm",))
        path = self.root / "a.esp"
        path.write_bytes(data)
        edids = {("base.esm", 0x801): b"MyQuest", ("base.esm", 0x802): b"MyNpc"}
        found = cl.dialogue_context(path, scan(edids=edids))
        self.assertEqual({("a.esp", 0x804): {"topic": "MyTopic", "topic_text": "Chat",
                                                "quest": "base.esm:000801 MyQuest",
                                                "speaker": "base.esm:000802 MyNpc"}}, found)


class ImportSmoke(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="closure-test-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.dictionary = self.root / "dict.json"
        self.dictionary.write_text(json.dumps(
            {"schema": "modops.cht-dictionary.v1", "entries": {"Existing": "既有"}},
            ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        self.rules = cl.Rules()

    def write(self, name, rows):
        path = self.root / name
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                        encoding="utf-8")
        return path

    def row(self, en, cht=None, **extra):
        row = {"id": cl.text_id(en), "en": en, "class": "EN", "record": "INFO", "field": "NAM1",
               "plugin": "A.esp", **extra}
        if cht is not None:
            row["cht"] = cht
        return row

    def run_import(self, path, **kw):
        return cl.import_files([path], dictionary_path=self.dictionary, rules=self.rules,
                               reject_dir=self.root / "rejected", **kw)

    def entries(self):
        return json.loads(self.dictionary.read_text(encoding="utf-8"))["entries"]

    def test_validators(self):
        rows = [
            self.row("Hello there, <Alias=Player>.", "你好，<Alias=Player>。"),
            self.row("Hello you, <Alias=Player>.", "你好。"),
            self.row("You have %d gold.", "你有%d金幣。"),
            self.row("You owe %d gold.", "你欠金幣。"),
            self.row("Open $Menu at [Home].", "在[首頁]開啟$Menu。"),
            self.row("Open $Door at [Home].", "在首頁開啟$Door。"),
            self.row("I like the software.", "我喜歡软件。"),
            self.row("Take the pen.", "拿走这支笔。"),
            self.row("Go to the Alchemy Lab now.", "現在去煉金台。"),
            self.row("Go to the Alchemy Lab today.", "今天去鍊金設備。"),
            self.row("Not done yet"),
            self.row("Plain English back", "Plain English back, still English"),
            {"id": "bad", "en": "Wrong id", "cht": "錯誤"},
        ]
        summary = self.run_import(self.write("a.jsonl", rows))
        self.assertEqual({"Existing", "Hello there, <Alias=Player>.", "You have %d gold.",
                          "Open $Menu at [Home].", "Go to the Alchemy Lab today."},
                         set(self.entries()))
        self.assertEqual(4, summary["added"])
        self.assertEqual(1, summary["todo"])
        self.assertEqual(8, summary["rejected"])
        rejected = [json.loads(x) for x in
                    (self.root / "rejected" / "a.rejected.jsonl").read_text(encoding="utf-8").splitlines()]
        reasons = {r["en"]: r["reason"] for r in rejected if "en" in r}
        self.assertIn("tags, placeholders", reasons["Hello you, <Alias=Player>."])
        self.assertIn("tags, placeholders", reasons["You owe %d gold."])
        self.assertEqual("square brackets differ", reasons["Open $Door at [Home]."])
        self.assertIn("mainland", reasons["I like the software."])
        self.assertIn("glossary term", reasons["Go to the Alchemy Lab now."])
        self.assertIn("not Traditional", reasons["Plain English back"])
        self.assertEqual("id does not match en", reasons["Wrong id"])
        self.assertTrue(any("simplified" in r["reason"] or "not Traditional" in r["reason"]
                            for r in rejected if r.get("en") == "Take the pen."))

    def test_stronger_validators(self):
        glossary = self.root / "glossary.md"
        glossary.write_text("| English | CHT |\n|---|---|\n| Whiterun | 白漫 |\n| Dragonborn | 龍裔 |\n| Imperial | 帝國人 |\n", encoding="utf-8")
        rules = cl.Rules(glossary_md=glossary)

        def why(en, cht, field="NAM1", **extra):
            return rules.problem({"en": en, "class": "EN", "record": "INFO", "field": field,
                                  "plugin": "A.esp", **extra}, cht)
        self.assertIn("glossary term", why("Go to Whiterun.", "前往雪漫城。"))
        self.assertIsNone(why("Go to Whiterun.", "前往白漫城。"))
        self.assertIn("glossary term", why("The Dragonborn comes.", "龍之子來了。"))
        self.assertIsNone(why("The Dragonborn comes.", "龍裔來了。"))
        self.assertIsNone(why("Welcome to the Imperial City.", "歡迎來到帝都。"))
        self.assertIn("authoritative", why("Destruction", "破壞系", field="FULL"))
        self.assertIsNone(why("Destruction", "毀滅系", field="FULL"))
        self.assertIn("mainland", why("Install the plugin.", "安裝插件。"))
        self.assertIn("mainland", why("Open the info page.", "打開信息頁。"))
        self.assertIn("mainland", why("The quality is high.", "質量很高。"))
        self.assertIn("English words left: there", why("Hello there, Matthew.", "你好 there, Matthew。"))
        self.assertIsNone(why("Hello there, Matthew.", "你好，Matthew。"))
        self.assertIsNone(why("Json Manager", "JSON 管理員", field="FULL"))
        self.assertIn("whitespace", why("Ends with a space. ", "結尾有空白。"))
        self.assertIsNone(why("Ends with a space. ", "結尾有空白。 "))
        self.assertIn("too long", why("Iron Helmet", "鐵製頭盔" * 5, field="FULL"))
        self.assertIn("too long", why("Iron Helmet", "鐵製頭盔" * 5, field="DESC",
                                      also=["A.esp|a.esp:000800|ARMO.FULL"]))
        self.assertIsNone(why("A long description of the helmet that is quite wordy here.",
                              "這是一段說明頭盔的很長的文字，內容相當冗長，超過十六個字。", field="DESC"))

    def test_round3_variants_precedence_common_words_whitespace(self):
        glossary = self.root / "glossary3.md"
        glossary.write_text(
            "| English | CHT |" + NL + "|---|---|" + NL + "| Tamriel | 泰姆瑞爾大陸 |" + NL
            + "| The Pale | 蒼原 |" + NL + "| Health | 生命 |" + NL, encoding="utf-8")
        rules = cl.Rules(glossary_md=glossary)
        rules.exact["The Pale Blade"] = "灰白之劍"

        def why(en, cht, field="NAM1"):
            return rules.problem({"en": en, "class": "EN", "record": "INFO", "field": field,
                                  "plugin": "A.esp"}, cht)
        # official variants: 泰姆瑞爾 and 泰姆瑞爾大陸 both stand for Tamriel, 泰姆里爾 does not
        self.assertIsNone(why("Return to Tamriel.", "返回泰姆瑞爾。"))
        self.assertIsNone(why("Return to Tamriel.", "返回泰姆瑞爾大陸。"))
        self.assertIn("glossary term", why("Return to Tamriel.", "返回泰姆里爾。"))
        # the whole-text official pair wins over the term rule for The Pale
        self.assertIsNone(why("The Pale Blade", "灰白之劍", field="FULL"))
        self.assertIn("use 灰白之劍", why("The Pale Blade", "蒼原之刃", field="FULL"))
        self.assertIsNone(why("Ride to The Pale.", "前往蒼原。"))
        # a common word is only enforced for a whole-text match
        self.assertIsNone(why("Health and happiness to you.", "祝你健康快樂。"))
        self.assertIsNone(why("Orcish Smithing", "獸人鍛造", field="FULL"))
        self.assertIn("authoritative", why("Smithing", "鍛造", field="FULL"))
        # quoted source words are not English residue
        self.assertIsNone(why("It is called indigo, you know.", "那叫靛藍色（indigo），你知道的。"))

    def test_official_usage_overrides_mainland_list_and_chinese_source_skipped(self):
        cache = self.root / "official.json"
        cache.write_text(json.dumps({"entries": {
            "Greater Ward": "高級結界術", "Greater Healing": "高級治癒術", "Greater Fear": "高級威懼術",
            "Some Sentence": "x"}, "ambiguous": {}, "lowercase_words": [], "case_counts": {}}),
            encoding="utf-8")
        rules = cl.Rules(official_cache=cache)
        self.assertNotIn("高級", rules.taiwan)
        self.assertIn("插件", rules.taiwan)
        self.assertIsNone(rules.problem({"en": "Stop casting Greater Ward.", "class": "EN",
                                         "record": "INFO", "field": "NAM1", "plugin": "A.esp"},
                                        "別再施放高級結界術了。"))
        path = self.write("f.jsonl", [self.row("这是已经是中文的文字", "這是已經是中文的文字"),
                                      self.row("Plain new text", "新的文字")])
        summary = self.run_import(path)
        self.assertEqual((1, 1, 0), (summary["added"], summary["source_chinese"], summary["rejected"]))
        self.assertNotIn("这是已经是中文的文字", self.entries())

    def test_official_multi_word_names_must_keep_their_official_value(self):
        cache = self.root / "official-names.json"
        cache.write_text(json.dumps({"entries": {
            "Merryfair Farm": "梅瑞菲爾農場", "The Ragged Flagon": "漏壺", "Agent Lorcalin": "洛卡林特使",
            "Leather Hood": "革製兜帽", "Board the Katariah": "登上卡塔瑞亞"},
            "ambiguous": {}, "lowercase_words": [], "case_counts": {}}), encoding="utf-8")
        rules = cl.Rules(official_cache=cache)

        def why(en, cht):
            return rules.problem({"en": en, "class": "EN", "record": "QUST", "field": "NNAM",
                                  "plugin": "A.esp"}, cht)
        en = "Take the hidden treasure near Merryfair Farm, outside Riften."
        self.assertIn("official name not preserved: Merryfair Farm",
                      why(en, "從歡樂集市農場附近取走寶物，就在裂谷城外。"))
        self.assertIsNone(why(en, "從梅瑞菲爾農場附近取走寶物，就在裂谷城外。"))
        self.assertIn("The Ragged Flagon", why("Return to Vekel in The Ragged Flagon", "回到破爛酒瓶找維克爾"))
        self.assertIsNone(why("Return to Vekel in The Ragged Flagon", "回到漏壺找維克爾"))
        # a name inside a longer Title Case phrase is another item; a quest line is not a name
        self.assertIsNone(why("Cyrod Leather Hood", "西羅帝爾皮兜帽"))
        self.assertIsNone(why("Board the Katariah in Solitude's harbor", "登上獨孤城港口的卡塔瑞亞號"))
        self.assertIn("Agent Lorcalin", why("Agent Lorcalin,", "特務洛卡林："))

    def test_official_name_followed_by_of_is_another_name(self):
        cache = self.root / "official-of.json"
        cache.write_text(json.dumps({"entries": {"The Pit": "地窖", "Mjoll the Lioness": "雌獅穆月爾"},
                                     "ambiguous": {}, "lowercase_words": [], "case_counts": {}}),
                         encoding="utf-8")
        rules = cl.Rules(official_cache=cache)

        def why(en, cht):
            return rules.problem({"en": en, "class": "EN", "record": "BOOK", "field": "FULL",
                                  "plugin": "A.esp"}, cht)
        self.assertIsNone(why("The Pit of Strife", "紛爭深坑"))
        self.assertIsNone(why("[pagebreak]\r\nThe Pit of Strife:\r\n", "[pagebreak]\r\n紛爭之坑：\r\n"))
        self.assertIn("The Pit", why("Meet me at The Pit tonight", "今晚在坑洞見面"))
        self.assertIsNone(why("Meet me at The Pit tonight", "今晚在地窖見面"))

    def test_possessive_names_are_checked(self):
        cache = self.root / "official-poss.json"
        cache.write_text(json.dumps({"entries": {
            "Ogmund": "歐格蒙", "Meet Ogmund today": "今天見歐格蒙", "See Ogmund now": "現在見歐格蒙"},
            "ambiguous": {}, "lowercase_words": [], "case_counts": {}}), encoding="utf-8")
        rules = cl.Rules(official_cache=cache)
        row = {"en": "Find evidence of Ogmund's worship.", "class": "EN", "record": "QUST",
               "field": "NNAM", "plugin": "A.esp"}
        self.assertIn("Ogmund", rules.problem(row, "找出奧格蒙德崇拜的證據。") or "")
        self.assertIsNone(rules.problem(row, "找出歐格蒙崇拜的證據。"))

    def test_official_phrase_suppresses_inner_term_rules(self):
        cache = self.root / "official2.json"
        cache.write_text(json.dumps({"entries": {"Aedra and Daedra": "創世神與外來神"},
                                     "ambiguous": {}, "lowercase_words": [], "case_counts": {}}),
                         encoding="utf-8")
        glossary = self.root / "glossary4.md"
        glossary.write_text("| English | CHT |" + NL + "|---|---|" + NL + "| Daedra | 魔族 |" + NL,
                            encoding="utf-8")
        rules = cl.Rules(official_cache=cache, glossary_md=glossary)

        def why(en, cht):
            return rules.problem({"en": en, "class": "EN", "record": "INFO", "field": "NAM1",
                                  "plugin": "A.esp"}, cht)
        # Owner terms (T6c) beat the official pair: 聖靈 and 魔神, never 創世神, 外來神 or 魔族.
        self.assertIsNone(why("Aedra and Daedra.", "聖靈與魔神。"))
        self.assertIn("owner term", why("Aedra and Daedra.", "創世神與外來神。"))
        self.assertIn("owner term", why("The Daedra rule here.", "外來神在此統治。"))
        self.assertIn("owner term", why("The Daedra rule here.", "魔族在此統治。"))
        self.assertIsNone(why("The Daedra rule here.", "魔神在此統治。"))

    def test_import_copies_source_edge_whitespace(self):
        path = self.write("e.jsonl", [self.row("Ends with space. ", "結尾有空白。"),
                                      self.row("  Starts with space", "開頭有空白")])
        summary = self.run_import(path)
        self.assertEqual((2, 0), (summary["added"], summary["rejected"]))
        entries = self.entries()
        self.assertEqual("結尾有空白。 ", entries["Ends with space. "])
        self.assertEqual("  開頭有空白", entries["  Starts with space"])

    def test_idempotent_and_existing_wins(self):
        rows = [self.row("Good morning to you", "早安"), self.row("Existing", "覆蓋")]
        path = self.write("b.jsonl", rows)
        first = self.run_import(path)
        data = self.dictionary.read_bytes()
        self.assertEqual((1, 1), (first["added"], first["kept_existing"]))
        second = self.run_import(path)
        self.assertEqual((0, 1, 1), (second["added"], second["unchanged"], second["kept_existing"]))
        self.assertEqual(data, self.dictionary.read_bytes())
        self.assertEqual("既有", self.entries()["Existing"])
        self.assertEqual(list(sorted(self.entries())), list(self.entries()))

    def test_dry_run_and_conflicting_lines(self):
        rows = [self.row("Good evening to you", "晚安"), self.row("Good evening to you", "晚上好")]
        before = self.dictionary.read_bytes()
        summary = self.run_import(self.write("c.jsonl", rows), dry_run=True)
        self.assertEqual(before, self.dictionary.read_bytes())
        self.assertFalse((self.root / "rejected").exists())
        self.assertEqual((1, 1), (summary["added"], summary["rejected"]))

    def test_rejected_file_is_removed_once_clean_and_status(self):
        path = self.write("d.jsonl", [self.row("Bad one", "bad")])
        self.run_import(path)
        self.assertTrue((self.root / "rejected" / "d.rejected.jsonl").is_file())
        self.write("d.jsonl", [self.row("Bad one", "壞的")])
        self.run_import(path)
        self.assertFalse((self.root / "rejected" / "d.rejected.jsonl").exists())
        stat = cl.status(self.root, self.dictionary)
        self.assertEqual((1, 1), (stat["done"], stat["total"]))


class ChtModSearchSmoke(unittest.TestCase):
    def test_finds_chinese_named_mods_and_marks_catalogue(self):
        with tempfile.TemporaryDirectory(prefix="closure-test-") as temp:
            catalogue = Path(temp) / "cat.json"
            catalogue.write_text(json.dumps({"entries": [
                {"name": "Big Mod 1.0", "version": "1.0", "modid": 10},
                {"name": "Big Mod (CHT)", "modid": 777}]}), encoding="utf-8")
            calls = []

            def query(text, variables):
                calls.append(variables["f"]["name"][0]["value"])
                return {"mods": {"totalCount": 4, "nodes": [
                    {"modId": 10, "name": "Big Mod"},
                    {"modId": 777, "name": "Big Mod (CHT)"},
                    {"modId": 778, "name": "Big Mod - Russian"},
                    {"modId": 779, "name": "Big Mod Traditional Chinese"}]}}

            rows = cl.find_cht_mods(["Big Mod 1.0"], catalogue, query=query,
                                    files=lambda mid: [{"fileId": mid * 10, "name": "f",
                                                        "version": "1", "category": "MAIN"}])
        self.assertEqual(["Big Mod"], calls)
        self.assertEqual("Big Mod", rows[0]["search"])
        found = {c["modid"]: c for c in rows[0]["candidates"]}
        self.assertEqual({777, 779}, set(found))
        self.assertEqual("Big Mod (CHT)", found[777]["in_catalogue"])
        self.assertIsNone(found[779]["in_catalogue"])
        self.assertEqual(7770, found[777]["files"][0]["fileid"])


if __name__ == "__main__":
    unittest.main()
