"""English closure export, import validators and Nexus CHT search (T6a). Synthetic data only."""
import json, struct, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
import fixture  # noqa: F401
import modops_closure as cl
from _helpers import group, plugin_bytes, record, sub, z

def gap(mod, text, *, plugin="A.esp", formid="a.esp:000800", record="WEAP", field="FULL",
        surface="plugin_text", cls="EN", parsed=0, origin="a.esp", oid=0x800):
    return {"mod": mod, "surface": surface, "plugin": plugin, "formid": formid, "record": record,
            "subrecord": field, "n": 0, "text": text, "class": cls, "parsed": parsed, "origin": origin, "object_id": oid}

def scan(*gaps, edids=None, path=None):
    return SimpleNamespace(gaps=list(gaps), parsed=[{"path": path, "name": "A.esp", "record": {"edids": edids or {}}}], ctx=SimpleNamespace(profile="Synthetic"))

class ClosureExportImportAndSearchSmoke(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="closure-test-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_export_dedupe_known_rerun_dialogue_and_mod_search(self):
        lines = lambda d, n: [json.loads(x) for x in (d / n).read_text(encoding="utf-8").splitlines()]
        eroot = self.root / "exp"
        gaps = [gap("ModA", f"Sword number {i} of fate", formid=f"a.esp:{0x800 + i:06X}", oid=0x800 + i) for i in range(5)] + [
            gap("ModA", "Sword number 0 of fate", formid="a.esp:000999", oid=0x999), gap("ModB", "Sword number 0 of fate", formid="b.esp:000800"),
            gap("ModA", "$KEY", surface="translation_txt", record="txt", field="value"), gap("ModA", "CBBE 3BA", cls="EN"),
            gap("ModA", "already", cls="CHT"), gap("ModB", "Other text here", formid="b.esp:000801")]
        manifest = cl.export_batches(scan(*gaps, edids={("a.esp", 0x800): b"MyEdid"}), eroot, chunk=2)
        mod_a = next(m for m in manifest["mods"] if m["mod"] == "ModA")
        zero = next(r for r in lines(eroot, mod_a["files"][0]["file"]) if r["en"] == "Sword number 0 of fate")
        self.assertEqual(({"mods": 2, "unique": 6, "strings": 8, "batches": 4}, [2, 2, 1],
                          (3, "MyEdid", ["ModB"], cl.text_id("Sword number 0 of fate"), ["A.esp|a.esp:000999|WEAP.FULL"]), set()),
                         (manifest["totals"], [f["lines"] for f in mod_a["files"]],
                          (zero["count"], zero["editor_id"], zero["shared_with"], zero["id"], zero["also"]),
                          {r["en"] for m in manifest["mods"] for f in m["files"] for r in lines(eroot, f["file"])} & {"$KEY", "CBBE 3BA", "already"}))
        kroot, kgaps = self.root / "k", [gap("ModA", "Known text here", oid=0x800), gap("ModA", "Unknown text here", oid=0x801, formid="a.esp:000801")]
        flagged = cl.export_batches(scan(*kgaps), kroot, known={"Known text here": "已知文字"})
        krows = [r for f in flagged["mods"][0]["files"] for r in lines(kroot, f["file"])]
        skipped = cl.export_batches(scan(*kgaps), kroot, known={"Known text here": "已知文字"}, skip_known=True)
        self.assertEqual((([True, None], "已知文字"), (1, 1)), (([r.get("has_entry") for r in krows], krows[0]["known_cht"]), (skipped["totals"]["unique"], skipped["skipped_known"])))
        rroot, rgaps = self.root / "r", [gap("ModA", f"Line {i} to translate", oid=0x800 + i, formid=f"a.esp:{i:06X}") for i in range(4)]
        cl.export_batches(scan(*rgaps), rroot, chunk=1)
        before = {p.name: p.read_bytes() for p in rroot.glob("*.jsonl")}
        cl.export_batches(scan(*rgaps), rroot, chunk=1)
        self.assertEqual((4, before), (len(before), {p.name: p.read_bytes() for p in rroot.glob("*.jsonl")}))
        cl.export_batches(scan(*rgaps[:1]), rroot, chunk=1)
        self.assertEqual(1, len(list(rroot.glob("*.jsonl"))))
        ctda = lambda fn, p: sub("CTDA", struct.pack("<B3xfH2xIIII", 0, 1.0, fn, p, 0, 0, 0) + bytes(4))
        p1, p2 = self.root / "c1.esp", self.root / "c2.esp"
        p1.write_bytes(plugin_bytes([group("DIAL", record("DIAL", 0x01000803, [sub("EDID", z("MyTopic"))])
            + group(struct.pack("<I", 0x01000803), record("INFO", 0x01000804, [sub("NAM1", z("Hello there")), ctda(72, 0x802), ctda(426, 0x803), ctda(566, 7)]), 7))], masters=("base.esm",)))
        p2.write_bytes(plugin_bytes([group("DIAL", record("DIAL", 0x01000803, [sub("EDID", z("MyTopic")), sub("FULL", z("Chat")), sub("QNAM", struct.pack("<I", 0x801))])
            + group(struct.pack("<I", 0x01000803), record("INFO", 0x01000804, [sub("ANAM", struct.pack("<I", 0x802)), sub("NAM1", z("Hello there"))]), 7))], masters=("base.esm",)))
        c1 = cl.dialogue_context(p1, scan(edids={("base.esm", 0x802): b"MyNpc"}))[("c1.esp", 0x804)]
        self.assertEqual((("base.esm:000802 MyNpc", "base.esm:000803", "7"),
                          {("c2.esp", 0x804): {"topic": "MyTopic", "topic_text": "Chat", "quest": "base.esm:000801 MyQuest", "speaker": "base.esm:000802 MyNpc"}}),
                         ((c1["speaker"], c1["voice_type"], c1["quest_alias"]), cl.dialogue_context(p2, scan(edids={("base.esm", 0x801): b"MyQuest", ("base.esm", 0x802): b"MyNpc"}))))
        cat = self.root / "cat.json"
        cat.write_text(json.dumps({"entries": [{"name": "Big Mod 1.0", "version": "1.0", "modid": 10}, {"name": "Big Mod (CHT)", "modid": 777}]}), encoding="utf-8")
        calls = []
        srows = cl.find_cht_mods(["Big Mod 1.0"], cat,
            query=lambda t, v: calls.append(v["f"]["name"][0]["value"]) or {"mods": {"totalCount": 4, "nodes": [
                {"modId": 10, "name": "Big Mod"}, {"modId": 777, "name": "Big Mod (CHT)"}, {"modId": 778, "name": "Big Mod - Russian"}, {"modId": 779, "name": "Big Mod Traditional Chinese"}]}},
            files=lambda mid: [{"fileId": mid * 10, "name": "f", "version": "1", "category": "MAIN"}])
        fnd = {c["modid"]: c for c in srows[0]["candidates"]}
        self.assertEqual((["Big Mod"], "Big Mod", {777, 779}, "Big Mod (CHT)", None, 7770),
                         (calls, srows[0]["search"], set(fnd), fnd[777]["in_catalogue"], fnd[779]["in_catalogue"], fnd[777]["files"][0]["fileid"]))

    def test_import_validators_glossary_official_and_owner_terms(self):
        dpath = self.root / "dict.json"
        dpath.write_text(json.dumps({"schema": "modops.cht-dictionary.v1", "entries": {"Existing": "既有"}}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        rules = cl.Rules()
        row = lambda en, cht=None, **ex: {"id": cl.text_id(en), "en": en, "class": "EN", "record": "INFO", "field": "NAM1", "plugin": "A.esp", **ex, **({"cht": cht} if cht is not None else {})}
        wr = lambda nm, rws: (p := self.root / nm, p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rws), encoding="utf-8"), p)[2]
        imp = lambda p, **kw: cl.import_files([p], dictionary_path=dpath, rules=rules, reject_dir=self.root / "rejected", **kw)
        ents = lambda: json.loads(dpath.read_text(encoding="utf-8"))["entries"]
        sm = imp(wr("a.jsonl", [
            row("Hello there, <Alias=Player>.", "你好，<Alias=Player>。"), row("Hello you, <Alias=Player>.", "你好。"),
            row("You have %d gold.", "你有%d金幣。"), row("You owe %d gold.", "你欠金幣。"),
            row("Open $Menu at [Home].", "在[首頁]開啟$Menu。"), row("Open $Door at [Home].", "在首頁開啟$Door。"),
            row("I like the software.", "我喜歡软件。"), row("Take the pen.", "拿走这支笔。"),
            row("Go to the Alchemy Lab now.", "現在去煉金台。"), row("Go to the Alchemy Lab today.", "今天去鍊金設備。"),
            row("Not done yet"), row("Plain English back", "Plain English back, still English"), {"id": "bad", "en": "Wrong id", "cht": "錯誤"}]))
        rej = [json.loads(x) for x in (self.root / "rejected/a.rejected.jsonl").read_text(encoding="utf-8").splitlines()]
        rsns = {r["en"]: r["reason"] for r in rej if "en" in r}
        self.assertEqual(({"Existing", "Hello there, <Alias=Player>.", "You have %d gold.", "Open $Menu at [Home].", "Go to the Alchemy Lab today."}, (4, 1, 8),
                          ("square brackets differ", "id does not match en")),
                         (set(ents()), (sm["added"], sm["todo"], sm["rejected"]), (rsns["Open $Door at [Home]."], rsns["Wrong id"])))
        self.assertTrue("tags, placeholders" in rsns["Hello you, <Alias=Player>."] and "tags, placeholders" in rsns["You owe %d gold."]
                        and "mainland" in rsns["I like the software."] and "glossary term" in rsns["Go to the Alchemy Lab now."]
                        and "not Traditional" in rsns["Plain English back"] and any("simplified" in r["reason"] or "not Traditional" in r["reason"] for r in rej if r.get("en") == "Take the pen."))
        ws = imp(wr("e.jsonl", [row("Ends with space. ", "結尾有空白。"), row("  Starts with space", "開頭有空白")]))
        self.assertEqual((2, 0, "結尾有空白。 ", "  開頭有空白"), (ws["added"], ws["rejected"], ents()["Ends with space. "], ents()["  Starts with space"]))
        pb = wr("b.jsonl", [row("Good morning to you", "早安"), row("Existing", "覆蓋")])
        self.assertEqual(1, imp(pb)["added"])
        data = dpath.read_bytes()
        sec = imp(pb)
        dry = imp(wr("c.jsonl", [row("Good evening to you", "晚安"), row("Good evening to you", "晚上好")]), dry_run=True)
        self.assertEqual(((0, 1, 1, data, "既有"), sorted(ents()), (data, 1, 1)),
                         ((sec["added"], sec["unchanged"], sec["kept_existing"], dpath.read_bytes(), ents()["Existing"]), list(ents()), (dpath.read_bytes(), dry["added"], dry["rejected"])))
        sdir = self.root / "stat"
        sdir.mkdir()
        pd = sdir / "d.jsonl"
        pd.write_text(json.dumps(row("Bad one", "bad"), ensure_ascii=False) + "\n", encoding="utf-8")
        cl.import_files([pd], dictionary_path=dpath, rules=rules, reject_dir=sdir / "rejected")
        self.assertTrue((sdir / "rejected/d.rejected.jsonl").is_file())
        pd.write_text(json.dumps(row("Bad one", "壞的"), ensure_ascii=False) + "\n", encoding="utf-8")
        cl.import_files([pd], dictionary_path=dpath, rules=rules, reject_dir=sdir / "rejected")
        self.assertEqual((False, (1, 1)), ((sdir / "rejected/d.rejected.jsonl").exists(), (cl.status(sdir, dpath)["done"], cl.status(sdir, dpath)["total"])))
        s_ch = imp(wr("f.jsonl", [row("这是已经是中文的文字", "這是已經是中文的文字"), row("Plain new text", "新的文字")]))
        self.assertEqual(((1, 1, 0), False), ((s_ch["added"], s_ch["source_chinese"], s_ch["rejected"]), "这是已经是中文的文字" in ents()))
        g1 = self.root / "g1.md"
        g1.write_text("| English | CHT |\n|---|---|\n| Whiterun | 白漫 |\n| Dragonborn | 龍裔 |\n| Imperial | 帝國人 |\n", encoding="utf-8")
        r1 = cl.Rules(glossary_md=g1)
        why1 = lambda en, cht, field="NAM1", **ex: r1.problem({"en": en, "class": "EN", "record": "INFO", "field": field, "plugin": "A.esp", **ex}, cht)
        for en, good, bad, needle, kw in (("Go to Whiterun.", "前往白漫城。", "前往雪漫城。", "glossary term", {}), ("The Dragonborn comes.", "龍裔來了。", "龍之子來了。", "glossary term", {}),
                                          ("Destruction", "毀滅系", "破壞系", "authoritative", {"field": "FULL"}), ("Hello there, Matthew.", "你好，Matthew。", "你好 there, Matthew。", "English words left: there", {}),
                                          ("Ends with a space. ", "結尾有空白。 ", "結尾有空白。", "whitespace", {})):
            self.assertTrue(why1(en, good, **kw) is None and needle in why1(en, bad, **kw))
        self.assertTrue(why1("Welcome to the Imperial City.", "歡迎來到帝都。") is None and why1("Json Manager", "JSON 管理員", field="FULL") is None
                        and all("mainland" in why1(e, b) for e, b in (("Install the plugin.", "安裝插件。"), ("Open the info page.", "打開信息頁。"), ("The quality is high.", "質量很高。")))
                        and "too long" in why1("Iron Helmet", "鐵製頭盔" * 5, field="FULL") and "too long" in why1("Iron Helmet", "鐵製頭盔" * 5, field="DESC", also=["A.esp|a.esp:000800|ARMO.FULL"])
                        and why1("A long description of the helmet that is quite wordy here.", "這是一段說明頭盔的很長的文字，內容相當冗長，超過十六個字。", field="DESC") is None)
        g3 = self.root / "g3.md"
        g3.write_text("| English | CHT |\n|---|---|\n| Tamriel | 泰姆瑞爾大陸 |\n| The Pale | 蒼原 |\n| Health | 生命 |\n", encoding="utf-8")
        r3 = cl.Rules(glossary_md=g3)
        r3.exact["The Pale Blade"] = "灰白之劍"
        why3 = lambda en, cht, fld="NAM1": r3.problem({"en": en, "class": "EN", "record": "INFO", "field": fld, "plugin": "A.esp"}, cht)
        self.assertTrue(all(why3(e, c, f) is None for e, c, f in (("Return to Tamriel.", "返回泰姆瑞爾。", "NAM1"), ("Return to Tamriel.", "返回泰姆瑞爾大陸。", "NAM1"),
            ("The Pale Blade", "灰白之劍", "FULL"), ("Ride to The Pale.", "前往蒼原。", "NAM1"), ("Health and happiness to you.", "祝你健康快樂。", "NAM1"),
            ("Orcish Smithing", "獸人鍛造", "FULL"), ("It is called indigo, you know.", "那叫靛藍色（indigo），你知道的。", "NAM1")))
            and "glossary term" in why3("Return to Tamriel.", "返回泰姆里爾。") and "use 灰白之劍" in why3("The Pale Blade", "蒼原之刃", "FULL") and "authoritative" in why3("Smithing", "鍛造", "FULL"))
        mk_c = lambda nm, ent: (p := self.root / nm, p.write_text(json.dumps({"entries": ent, "ambiguous": {}, "lowercase_words": [], "case_counts": {}}), encoding="utf-8"), p)[2]
        ru_off = cl.Rules(official_cache=mk_c("o1.json", {"Greater Ward": "高級結界術", "Greater Healing": "高級治癒術", "Greater Fear": "高級威懼術", "Some Sentence": "x"}))
        self.assertTrue("高級" not in ru_off.taiwan and "插件" in ru_off.taiwan
                        and ru_off.problem({"en": "Stop casting Greater Ward.", "class": "EN", "record": "INFO", "field": "NAM1", "plugin": "A.esp"}, "別再施放高級結界術了。") is None)
        ru_nm = cl.Rules(official_cache=mk_c("on.json", {"Merryfair Farm": "梅瑞菲爾農場", "The Ragged Flagon": "漏壺", "Agent Lorcalin": "洛卡林特使", "Leather Hood": "革製兜帽",
                                                         "Board the Katariah": "登上卡塔瑞亞", "The Pit": "地窖", "Mjoll the Lioness": "雌獅穆月爾", "Ogmund": "歐格蒙",
                                                         "Meet Ogmund today": "今天見歐格蒙", "See Ogmund now": "現在見歐格蒙"}))
        whyn = lambda en, cht, rec="QUST", fld="NNAM": ru_nm.problem({"en": en, "class": "EN", "record": rec, "field": fld, "plugin": "A.esp"}, cht)
        self.assertTrue("official name not preserved: Merryfair Farm" in whyn("Take the hidden treasure near Merryfair Farm, outside Riften.", "從歡樂集市農場附近取走寶物，就在裂谷城外。")
                        and whyn("Take the hidden treasure near Merryfair Farm, outside Riften.", "從梅瑞菲爾農場附近取走寶物，就在裂谷城外。") is None
                        and "The Ragged Flagon" in whyn("Return to Vekel in The Ragged Flagon", "回到破爛酒瓶找維克爾") and whyn("Return to Vekel in The Ragged Flagon", "回到漏壺找維克爾") is None
                        and whyn("Cyrod Leather Hood", "賽瑞迪爾皮兜帽") is None and whyn("Board the Katariah in Solitude's harbor", "登上獨孤城港口的卡塔瑞亞號") is None
                        and "Agent Lorcalin" in whyn("Agent Lorcalin,", "特務洛卡林：") and whyn("The Pit of Strife", "紛爭深坑", "BOOK", "FULL") is None
                        and whyn("[pagebreak]\r\nThe Pit of Strife:\r\n", "[pagebreak]\r\n紛爭之坑：\r\n", "BOOK", "FULL") is None
                        and "The Pit" in whyn("Meet me at The Pit tonight", "今晚在坑洞見面", "BOOK", "FULL") and whyn("Meet me at The Pit tonight", "今晚在地窖見面", "BOOK", "FULL") is None
                        and "Ogmund" in whyn("Find evidence of Ogmund's worship.", "找出奧格蒙德崇拜的證據。") and whyn("Find evidence of Ogmund's worship.", "找出歐格蒙崇拜的證據。") is None)
        g4 = self.root / "g4.md"
        g4.write_text("| English | CHT |\n|---|---|\n| Daedra | 魔族 |\n", encoding="utf-8")
        ot_synth = self.root / "synth-owner-terms.json"
        ot_synth.write_text(json.dumps({"schema": "modops.owner-terms.v1", "rules": [
            {"id": "aedra", "trigger": r"(?<![>A-Za-z])Aedra\b", "flags": "i", "replace": [["創世神", "聖靈"]], "scope": "s", "reason": "r"},
            {"id": "daedra", "trigger": r"\bDaedra\b", "flags": "i", "replace": [["魔族", "魔神"], ["外來神", "魔神"]], "scope": "s", "reason": "r"},
        ]}, ensure_ascii=False), encoding="utf-8")
        import modops_owner_terms as _ot
        from unittest import mock as _mock
        with _mock.patch.object(_ot, "DEFAULT_PATH", ot_synth):
            ru_ow = cl.Rules(official_cache=mk_c("o2.json", {"Aedra and Daedra": "創世神與外來神"}), glossary_md=g4)
            whyo = lambda en, cht: ru_ow.problem({"en": en, "class": "EN", "record": "INFO", "field": "NAM1", "plugin": "A.esp"}, cht)
            self.assertTrue(whyo("Aedra and Daedra.", "聖靈與魔神。") is None and whyo("The Daedra rule here.", "魔神在此統治。") is None
                            and all("owner term" in whyo(e, b) for e, b in (("Aedra and Daedra.", "創世神與外來神。"), ("The Daedra rule here.", "外來神在此統治。"), ("The Daedra rule here.", "魔族在此統治。"))))
