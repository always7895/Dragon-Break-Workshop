"""C2: fixes for the Carbon review of d3ab5a9e..b05efed7 (findings 2, 3, 4.2, 5, 6 and 7)."""
import json, os, tempfile, types, unittest
from pathlib import Path
import fixture  # noqa: F401
import modops_closure as cl, modops_done, modops_model_translate as mt, modops_owner_terms as ot, modops_translate as tr
import test_finalscan as _fs, test_owner_terms as _o, test_smoke_translate as _smoke, test_t6e_japanese_source as _ja

ROOT, SHIP = Path(__file__).resolve().parents[1], "ソリチュードの長船"

class FinalScanJapanese(_fs.FinalScanTests):
    def test_japanese_detection_allowlisting_conflict_patch_and_done_contract(self):
        self.mod("Base", {"A.esp": self.plugin("WEAP", self.rec("WEAP", 0x800, FULL=SHIP), self.rec("WEAP", 0x801, FULL="鐵劍"))})
        self.profile(["Base"], ["A.esp"])
        rep = self.run_scan()
        self.assertEqual((False, 1, 0, [SHIP]), (rep["ok"], rep["counts"]["japanese_left"], rep["counts"]["english_left"], [g["text"] for g in rep["japanese_samples"]]))
        self.mod("Base", {"A.esp": self.plugin("WEAP", self.rec("WEAP", 0x800, FULL=SHIP))})
        rep_ok = self.run_scan(self.allowlist([{"plugin": "A.esp", "text": SHIP, "reason": "kept on purpose"}]))
        self.assertEqual((0, True), (rep_ok["counts"]["japanese_left"], rep_ok["ok"]))
        self.mod(tr.CONFLICT_PATCH_MOD, {"ModOps - Conflict Patch.esp": self.plugin("NPC_", self.rec("NPC_", 0x810, FULL="盜賊首領"), self.rec("NPC_", 0x811, FULL=SHIP))})
        self.profile([tr.CONFLICT_PATCH_MOD], ["ModOps - Conflict Patch.esp"])
        rep_cp = self.run_scan()
        self.assertEqual(("CHT", [SHIP], False, True), (tr.classify(SHIP), [e["text"] for e in rep_cp["conflict_patch"]["english"]], rep_cp["ok"],
                                                         '"english_left", "japanese_left", "raw_keys"' in Path(modops_done.__file__).read_text(encoding="utf-8")))

class JapaneseOriginClass(_ja.JapaneseSourceSmoke):
    def test_copy_with_kanji_only_records_in_a_mostly_chinese_plugin(self):
        self.install()
        self.mod("Generated", {"Copy.esp": self.plugin(self.weap(0x00000802, FULL=_ja.BOX), self.weap(0x00000806, FULL="海賊船"), self.weap(0x00000801, FULL="帝国軍船"),
                                                       *(self.weap(0x01000800 + i, FULL=f"漢字測試名稱{i}") for i in range(40)), masters=[_ja.JA_PLUGIN])})
        self.profile(["Generated", "Ships"], [_ja.JA_PLUGIN, "Copy.esp"])
        scan = tr.scan_profile(self.ctx)
        built = self.build(scan, self.source_file([self.row(0x801, "帝国軍船", "帝國軍艦")]))
        got = {tr.decode_text(v) for f in built["files"] for *_x, v in tr.read_plugin_text(Path(f["path"]))["texts"]}
        self.assertTrue("copy.esp" not in tr.japanese_plugins(scan.parsed) and {g["text"] for g in scan.japanese_gaps if g["plugin"] == "Copy.esp"} == {_ja.BOX, "海賊船", "帝国軍船"}
                        and "帝國軍艦" in got and "帝國軍船" not in got)

class FingerprintAndOfficialCache(_smoke.FakeMO2, unittest.TestCase):
    def test_pipeline_fingerprint_inputs_and_official_cache_invalidation(self):
        names = {Path(p).name for p in tr.cht_pipeline_inputs(self.ctx, self.base / "none.json")["files"]}
        src = (ROOT / "tools/modops.py").read_text(encoding="utf-8")
        self.assertTrue({"cht-japanese-source.json", "modops_closure.py", "modops_s2twp.py", "cht-glossary-overrides.json", "cht-taiwan-terms.json",
                         "cht-s2t-ambiguous.json", "cht-owner-terms.json", "modops_owner_terms.py"} <= names
                        and all(n in src for n in ("modops_closure", "config/cht-japanese-source.json", "model_translate.OFFICIAL_FILE", "view.official_cache = ctx.profile_dir / model_translate.OFFICIAL_FILE")))
        tr._T6A.clear()
        self.addCleanup(tr._T6A.clear)
        (self.base / "view").mkdir()
        cache = self.base / "official.json"
        gap = {"text": "Stop casting Greater Fear.", "class": "EN", "record": "INFO", "subrecord": "NAM1", "plugin": "A.esp"}
        cht = "別再施放高級威懼術了。"
        cache.write_text(json.dumps({"entries": {"Greater Ward": "高級結界術", "Greater Healing": "高級治癒術", "Greater Fear": "高級威懼術"}, "ambiguous": {}, "lowercase_words": [], "case_counts": {}}), encoding="utf-8")
        self.assertIn("mainland vocabulary", tr._t6a_problem(types.SimpleNamespace(profile_dir=self.base / "view"), gap, cht))
        tr._T6A.clear()
        ctx = types.SimpleNamespace(profile_dir=self.base / "view", official_cache=cache)
        self.assertIsNone(tr._t6a_problem(ctx, gap, cht))
        first = tr._T6A["official"]
        os.utime(cache, ns=(first[1] + 5_000_000_000, first[1] + 5_000_000_000))
        tr._t6a_problem(ctx, gap, cht)
        self.assertNotEqual(first, tr._T6A["official"])

class OwnerTermsAndKanaRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules, cls.entries = cl.Rules(), json.loads((ROOT / "config/cht-dictionary.json").read_text(encoding="utf-8"))["entries"]

    why = lambda self, en, cht, rules=None: (rules or self.rules).problem({"en": en, "class": "EN", "record": "INFO", "field": "NAM1", "plugin": "A.esp"}, cht)

    def test_owner_terms_required_forms_dictionary_filled_rewrites_and_kana(self):
        for en, ok_list, bad_list in (
            ("Aedra, what a day...", ("聖靈啊，真是一天……", "伊德拉啊，真是一天……", "創世神啊，真是一天……", "艾德拉啊，真是一天……", "艾德拉，真是一天。"), ("艾迪拉啊，真是一天……",)),
            ("The Daedra rule here.", ("魔神在此統治。", "迪德拉在此統治。", "魔族在此統治。", "迪德拉與魔族在此。"), ("戴德拉在此統治。", "惡魔在此統治。")),
            ("A Daedric artifact.", ("迪德拉神器。", "魔族神器。", "魔神神器。"), ()), ("The Aedric weakness.", ("伊德拉的弱點。", "聖靈的弱點。", "創世神的弱點。"), ()),
            ("He is the Daedric Prince of Debauchery.", ("他是放蕩的魔侯。",), ()), ("He is the Daedric Prince.", (), ("他是惡魔王子。",)),
        ):
            self.assertTrue(all(self.why(en, c) is None for c in ok_list) and all("owner term" in self.why(en, c) for c in bad_list))
        r_by_id = {r.id: r for r in ot.load_rules()}
        self.assertTrue((ot.apply("The Daedra rule here.", "迪德拉在此統治。"), ot.missing_forms("The Daedra rule here.", "迪德拉在此統治。")) == ("迪德拉在此統治。", [])
                        and r_by_id["aedric"].matches("the Aedric weakness") and not r_by_id["aedric"].matches("<img src='D_letter.png'>aedric Scourge")
                        and ot.apply("Lorkhan had found the Aedric weakness.", "洛克汗發現了創世神的弱點。") == "洛克汗發現了創世神的弱點。"
                        and self.why("Lorkhan had found the Aedric weakness.", "洛克汗發現了創世神的弱點。") is None)
        with tempfile.TemporaryDirectory(prefix="c2-") as tmp:
            cache = Path(tmp) / "official.json"
            gl = Path(tmp) / "glossary.md"
            cache.write_text(json.dumps({"entries": {"Aedra and Daedra": "創世神與外來神", "Skyrim": "天際"}, "ambiguous": {"Daedra": {"魔族": 5, "外來神": 3}, "Aedra": {"創世神": 4}}, "lowercase_words": [], "case_counts": {}}), encoding="utf-8")
            gl.write_text("| English | CHT |\n|---|---|\n| Aedra | 創世神 |\n| Daedra | 魔族 |\n", encoding="utf-8")
            rl = cl.Rules(official_cache=cache, glossary_md=gl)
            self.assertTrue({"魔神", "迪德拉", "魔族", "魔侯"} <= set(rl.terms["Daedra"]) and {"聖靈", "伊德拉", "創世神"} <= set(rl.terms["Aedra"]))
            for en, cht in (("Aedra, what a day...", "伊德拉啊，真是一天……"), ("Aedra, what a day...", "聖靈啊，真是一天……"), ("Aedra, what a day...", "創世神啊，真是一天……"),
                            ("The Daedra rule here.", "迪德拉在此統治。"), ("The Daedra rule here.", "魔神在此統治。"), ("The Daedra rule here.", "魔族在此統治。"), ("The Daedra rule here.", "外來神在此統治。"), ("The Daedric Prince of Debauchery rules.", "放蕩的魔侯統治。")):
                self.assertIsNone(self.why(en, cht, rl))
            for en, cht in (*(("The Daedra rule here.", x) for x in ("戴德拉在此統治。", "惡魔在此統治。")), ("Aedra, what a day...", "艾迪拉啊，真是一天……")):
                self.assertIn("owner term", self.why(en, cht, rl))
        self.assertTrue(bool(ot.missing_forms("Aedra rise", "艾迪拉升起")) and ot.missing_forms("Aedra rise", "聖靈升起") == [] and ot.missing_forms("Aedra rise", "伊德拉升起") == [] and ot.missing_forms("Nothing here", "沒有") == [])
        val = self.entries[next(k for k in self.entries if "The Light and the Dark" in k)]
        rules = ot.load_rules()
        src_ot = Path(_o.__file__).read_text(encoding="utf-8")
        self.assertTrue(all(s in val for s in ("魔神敵人", "惡魔和巨魔是從黑暗中來的嗎", "居住在湮滅領域的惡魔"))
                        and all(not [k for k, v in self.entries.items() if form in v] for form in ("艾迪拉", "艾德拉", "戴德拉"))
                        and not [k for k, v in self.entries.items() for r in rules if r.matches(k) and not any(f in v for f in r.forms())]
                        and 'self.assertEqual({1: "魔神護甲"}, slot[0][3])' in src_ot and 'self.assertEqual({1: "魔族護甲"}, slot[0][3])' not in src_ot)
        from unittest import mock as _m
        with tempfile.TemporaryDirectory(prefix="c2-ot-") as tmp2:
            p2 = Path(tmp2) / "terms.json"
            p2.write_text(json.dumps({"schema": ot.SCHEMA, "rules": [{"id": "daedra", "trigger": r"\bDaedra\b", "flags": "i", "replace": [["魔族", "魔神"]], "scope": "s", "reason": "r"}]}, ensure_ascii=False), encoding="utf-8")
            with _m.patch.object(ot, "DEFAULT_PATH", p2):
                self.assertTrue(tr._owner_fold("驅逐魔族") == tr._owner_fold("驅逐魔神")
                                and (tr._verified_owner_pair("驱逐魔族", "驅逐魔神", {}), tr._verified_owner_pair("驱逐魔族", "驅逐惡魔", {}), tr._verified_target_pair("驱逐魔族", "驅逐魔神", {})) == (True, False, False))
                base_b = b"\xff\xfe" + "$a\tBanish Daedra\r\n".encode("utf-16-le")
                cur_b = b"\xff\xfe" + "$a\t驅逐魔族\r\n".encode("utf-16-le")
                d_txt, chg_txt = tr.owner_term_txt(base_b, cur_b)
                self.assertEqual(({"$a": "驅逐魔神"}, (d_txt, {})), (chg_txt, tr.owner_term_txt(base_b, d_txt)))
        ja_txt = "帝国軍の船"
        txt = b"\xff\xfe" + "$a\t帝国軍の船\r\n".encode("utf-16-le")
        self.assertEqual(("帝國軍船", None, None, {}, (txt, {}), {}, ("JA", "CHT", "CHT", "EN"), None),
                         (tr._translation_for("帝国军船", {}), tr._translation_for(ja_txt, {}), tr._translation_for(ja_txt, {ja_txt: "帝國軍之船"}),
                          tr.fill_strings(_smoke.strings_file([(1, ja_txt)]), "strings", {})[1], tr.fill_translation_txt(txt, {}),
                          tr.fill_mcm_config(json.dumps({"content": [{"text": ja_txt}]}, ensure_ascii=False).encode("utf-8"), {})[1],
                          (tr.source_class("召喚の斧"), tr.classify("召喚の斧"), tr.source_class("召喚斧"), tr.source_class("Bound Axe")), tr.japanese_problem("ダメージ 25", "傷害 25")))
        self.assertTrue("kana" in tr.batch_problems("Bound Axe", "召喚の斧") and tr.batch_problems("Bound Axe", "召喚斧") is None
                        and "kana" in mt.check_answer({"en": "Bound Axe", "terms": [], "where": ""}, "召喚の斧"))
        for a, b, exp in (("ダメージ 25", "傷害 999", "tags, placeholders, numbers or line breaks differ"), ("一行目\r\n二行目", "第一行　第二行", "tags, placeholders, numbers or line breaks differ"),
                          ("宝箱", "<b>寶</b>の箱", "target still has kana"), ("宝箱", "<kana ひ>寶箱", "target still has kana")):
            self.assertEqual(exp, tr.japanese_problem(a, b))

class KanaCopies(_smoke.FakeMO2, unittest.TestCase):
    mod, profile, plugin, weap = _smoke.GapSmoke.mod, _smoke.GapSmoke.profile, _smoke.GapSmoke.plugin, staticmethod(_smoke.GapSmoke.weap)
    def test_a_kana_copy_is_not_a_translation(self):
        self.mod("Base", {"Same.esp": self.plugin(self.weap(0x01000800, FULL="Bound Axe"), masters=["M.esm"])})
        self.mod("Kana", {"Same.esp": self.plugin(self.weap(0x01000800, FULL="召喚の斧"), masters=["M.esm"])})
        self.profile(["Kana", "Base"], ["Same.esp"])
        scan = tr.scan_profile(self.ctx)
        self.assertTrue("Bound Axe" not in tr.harvest_dictionary(scan)["entries"] and tr.harvest_positional(scan) == {}
                        and {tr._decoded_copy(scan, c)["cht"] for chain in tr.plugin_copies(scan).values() for c in chain} == {0})
        self.mod("Kana", {"Same.esp": self.plugin(self.weap(0x01000800, FULL="召喚斧"), masters=["M.esm"])})
        self.assertEqual("召喚斧", tr.harvest_dictionary(tr.scan_profile(self.ctx))["entries"].get("Bound Axe"))
