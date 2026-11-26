"""C2: fixes for the Carbon review of d3ab5a9e..b05efed7 (findings 2, 3, 4.2, 5, 6 and 7)."""
import json
import re
import tempfile
import unittest
from pathlib import Path

import fixture  # noqa: F401  (puts tools/ on sys.path)
import modops_closure as cl
import modops_finalscan as fs
import modops_model_translate as mt
import modops_owner_terms as ot
import modops_translate as tr
import test_finalscan as _fs
import test_smoke_translate as _smoke
import test_t6e_japanese_source as _ja

ROOT = Path(__file__).resolve().parents[1]
SHIP = "ソリチュードの長船"


class FinalScanJapanese(_fs.FinalScanTests):
    """Finding 2: untranslated Japanese must fail the final scan and the conflict-patch gate."""

    def test_japanese_text_fails_the_final_scan(self):
        self.mod("Base", {"A.esp": self.plugin("WEAP", self.rec("WEAP", 0x800, FULL=SHIP),
                                               self.rec("WEAP", 0x801, FULL="鐵劍"))})
        self.profile(["Base"], ["A.esp"])
        report = self.run_scan()
        self.assertFalse(report["ok"])
        self.assertEqual(1, report["counts"]["japanese_left"])
        self.assertEqual(0, report["counts"]["english_left"])
        self.assertEqual([SHIP], [g["text"] for g in report["japanese_samples"]])

    def test_japanese_text_can_be_allowlisted_like_english(self):
        self.mod("Base", {"A.esp": self.plugin("WEAP", self.rec("WEAP", 0x800, FULL=SHIP))})
        self.profile(["Base"], ["A.esp"])
        allow = self.allowlist([{"plugin": "A.esp", "text": SHIP, "reason": "kept on purpose"}])
        report = self.run_scan(allow)
        self.assertEqual(0, report["counts"]["japanese_left"])
        self.assertTrue(report["ok"], report)

    def test_conflict_patch_text_with_kana_is_not_cht(self):
        self.mod(tr.CONFLICT_PATCH_MOD, {"ModOps - Conflict Patch.esp": self.plugin(
            "NPC_", self.rec("NPC_", 0x810, FULL="盜賊首領"), self.rec("NPC_", 0x811, FULL=SHIP))})
        self.profile([tr.CONFLICT_PATCH_MOD], ["ModOps - Conflict Patch.esp"])
        self.assertEqual("CHT", tr.classify(SHIP))  # the classifier alone would let it through
        report = self.run_scan()
        self.assertEqual([SHIP], [e["text"] for e in report["conflict_patch"]["english"]])
        self.assertFalse(report["ok"])

    def test_done_report_needs_japanese_left_zero(self):
        import modops_done
        source = Path(modops_done.__file__).read_text(encoding="utf-8")
        self.assertIn('"english_left", "japanese_left", "raw_keys"', source)


class JapaneseOriginClass(_ja.JapaneseSourceSmoke):
    """Finding 3: a copy of a Japanese plugin's records is Japanese by the record origin."""

    def test_copy_with_kanji_only_records_in_a_mostly_chinese_plugin(self):
        self.install()
        records = [self.weap(0x01000800 + i, FULL=f"漢字測試名稱{i}") for i in range(40)]
        copy = self.plugin(
            self.weap(0x00000802, FULL=_ja.BOX), self.weap(0x00000806, FULL="海賊船"),
            self.weap(0x00000801, FULL="帝国軍船"), *records, masters=[_ja.JA_PLUGIN])
        self.mod("Generated", {"Copy.esp": copy})
        self.profile(["Generated", "Ships"], [_ja.JA_PLUGIN, "Copy.esp"])
        scan = tr.scan_profile(self.ctx)
        self.assertNotIn("copy.esp", tr.japanese_plugins(scan.parsed))
        in_copy = {g["text"] for g in scan.japanese_gaps if g["plugin"] == "Copy.esp"}
        self.assertEqual({_ja.BOX, "海賊船", "帝国軍船"}, in_copy)
        # the Chinese records of the copy stay Chinese; 帝国軍船 is not machine-converted
        row = self.row(0x801, "帝国軍船", "帝國軍艦")
        built = self.build(scan, self.source_file([row]))
        got = {tr.decode_text(v) for f in built["files"]
               for *_x, v in tr.read_plugin_text(Path(f["path"]))["texts"]}
        self.assertIn("帝國軍艦", got)
        self.assertNotIn("帝國軍船", got)


class FingerprintInputs(_smoke.FakeMO2, unittest.TestCase):
    """Finding 4.2: the Japanese rows, the validator and its data are fill inputs."""

    def test_pipeline_inputs_cover_the_japanese_rows_and_the_validator(self):
        files = tr.cht_pipeline_inputs(self.ctx, self.base / "none.json")["files"]
        names = {Path(p).name for p in files}
        for needed in ("cht-japanese-source.json", "modops_closure.py", "modops_s2twp.py",
                       "cht-glossary-overrides.json", "cht-taiwan-terms.json",
                       "cht-s2t-ambiguous.json", "cht-owner-terms.json", "modops_owner_terms.py"):
            self.assertIn(needed, names)

    def test_generate_fill_fingerprint_reads_the_same_inputs(self):
        source = (ROOT / "tools" / "modops.py").read_text(encoding="utf-8")
        for needle in ("modops_closure", "config/cht-japanese-source.json",
                       "model_translate.OFFICIAL_FILE"):
            self.assertIn(needle, source)


class OwnerTermsRequireTheNewForm(unittest.TestCase):
    """Finding 5: a triggered owner rule needs 聖靈 or 魔神, not only the absence of the old form."""

    @classmethod
    def setUpClass(cls):
        cls.rules = cl.Rules()

    def why(self, en, cht):
        return self.rules.problem({"en": en, "class": "EN", "record": "INFO", "field": "NAM1",
                                   "plugin": "A.esp"}, cht)

    def test_transliterations_and_synonyms_are_rejected(self):
        for cht in ("艾迪拉啊，真是一天……", "艾德拉啊，真是一天……"):
            self.assertIn("owner term", self.why("Aedra, what a day...", cht))
        self.assertIsNone(self.why("Aedra, what a day...", "聖靈啊，真是一天……"))
        for cht in ("戴德拉在此統治。", "惡魔在此統治。"):
            self.assertIn("owner term", self.why("The Daedra rule here.", cht))
        self.assertIsNone(self.why("The Daedra rule here.", "魔神在此統治。"))

    def test_owner_approved_transliterations_are_allowed(self):
        # Owner decision 2026-11-26: 迪德拉 (Daedra) and 伊德拉 (Aedra) are transliterations that stay.
        self.assertIsNone(self.why("The Daedra rule here.", "迪德拉在此統治。"))
        self.assertIsNone(self.why("A Daedric artifact.", "迪德拉神器。"))
        self.assertIsNone(self.why("Aedra, what a day...", "伊德拉啊，真是一天……"))
        self.assertIsNone(self.why("The Aedric weakness.", "伊德拉的弱點。"))
        # the old forms stay rejected next to them, and the other transliterations too
        self.assertIn("owner term", self.why("The Daedra rule here.", "迪德拉與魔族在此。"))
        self.assertIn("owner term", self.why("Aedra, what a day...", "艾德拉，真是一天。"))
        self.assertEqual("迪德拉在此統治。", ot.apply("The Daedra rule here.", "迪德拉在此統治。"))
        self.assertEqual([], ot.missing_forms("The Daedra rule here.", "迪德拉在此統治。"))

    def test_the_official_prince_compound_is_accepted(self):
        self.assertIsNone(self.why("He is the Daedric Prince of Debauchery.", "他是放蕩的魔侯。"))
        self.assertIn("owner term", self.why("He is the Daedric Prince.", "他是惡魔王子。"))

    def test_aedric_rule(self):
        rules = {r.id: r for r in ot.load_rules()}
        self.assertTrue(rules["aedric"].matches("the Aedric weakness"))
        self.assertFalse(rules["aedric"].matches("<img src='D_letter.png'>aedric Scourge"))
        self.assertEqual("洛克汗發現了聖靈的弱點。",
                         ot.apply("Lorkhan had found the Aedric weakness.", "洛克汗發現了創世神的弱點。"))
        self.assertIn("owner term", self.why("Lorkhan had found the Aedric weakness.",
                                             "洛克汗發現了創世神的弱點。"))

    def test_real_rules_path_with_official_cache_and_glossary(self):
        # modops-cht-official.json keeps a multi-variant text under "ambiguous" only, never in
        # "entries"; once the owner layer folds the variants into one it is a plain pair.
        with tempfile.TemporaryDirectory(prefix="c2-") as tmp:
            cache = Path(tmp) / "official.json"
            cache.write_text(json.dumps({
                "entries": {"Aedra and Daedra": "創世神與外來神", "Skyrim": "天際"},
                "ambiguous": {"Daedra": {"魔族": 5, "外來神": 3}, "Aedra": {"創世神": 4}},
                "lowercase_words": [], "case_counts": {}}), encoding="utf-8")
            glossary = Path(tmp) / "glossary.md"
            glossary.write_text("| English | CHT |" + chr(10) + "|---|---|" + chr(10)
                                + "| Aedra | 創世神 |" + chr(10) + "| Daedra | 魔族 |" + chr(10),
                                encoding="utf-8")
            rules = cl.Rules(official_cache=cache, glossary_md=glossary)
            self.assertEqual("魔神", rules.exact.get("Daedra"))
            self.assertEqual("聖靈", rules.exact.get("Aedra"))
            self.assertLessEqual({"魔神", "迪德拉", "魔侯"}, set(rules.terms["Daedra"]))

            def why(en, cht):
                return rules.problem({"en": en, "class": "EN", "record": "INFO", "field": "NAM1",
                                      "plugin": "A.esp"}, cht)
            for cht in ("伊德拉啊，真是一天……", "聖靈啊，真是一天……"):
                self.assertIsNone(why("Aedra, what a day...", cht))
            for cht in ("迪德拉在此統治。", "魔神在此統治。"):
                self.assertIsNone(why("The Daedra rule here.", cht))
            self.assertIsNone(why("The Daedric Prince of Debauchery rules.", "放蕩的魔侯統治。"))
            for cht in ("戴德拉在此統治。", "魔族在此統治。", "外來神在此統治。", "惡魔在此統治。"):
                self.assertIn("owner term", why("The Daedra rule here.", cht))
            self.assertIn("owner term", why("Aedra, what a day...", "艾迪拉啊，真是一天……"))

    def test_missing_forms_helper(self):
        self.assertEqual([("aedra", ("聖靈", "伊德拉"))], ot.missing_forms("Aedra rise", "艾迪拉升起"))
        self.assertEqual([], ot.missing_forms("Aedra rise", "聖靈升起"))
        self.assertEqual([], ot.missing_forms("Nothing here", "沒有"))


class DictionaryHasNoOldOrWrongForms(unittest.TestCase):
    def test_light_and_dark_keeps_demons_as_demons(self):
        entries = json.loads((ROOT / "config" / "cht-dictionary.json").read_text(
            encoding="utf-8"))["entries"]
        key = next(k for k in entries if "The Light and the Dark" in k)
        value = entries[key]
        self.assertIn("魔神敵人", value)                       # "their daedric enemies"
        self.assertIn("惡魔和巨魔是從黑暗中來的嗎", value)      # "Do demons and trolls ..."
        self.assertIn("居住在湮滅領域的惡魔", value)           # "the demons that live on Oblivion"

    def test_no_old_form_or_transliteration_in_the_shipped_dictionary(self):
        entries = json.loads((ROOT / "config" / "cht-dictionary.json").read_text(
            encoding="utf-8"))["entries"]
        for form in ("艾迪拉", "艾德拉", "戴德拉", "創世神", "外來神", "魔族"):
            self.assertEqual([], [k[:40] for k, v in entries.items() if form in v], form)

    def test_every_triggered_owner_rule_has_its_form_in_the_dictionary(self):
        entries = json.loads((ROOT / "config" / "cht-dictionary.json").read_text(
            encoding="utf-8"))["entries"]
        rules = ot.load_rules()
        bad = [k[:40] for k, v in entries.items() for r in rules
               if r.matches(k) and not any(f in v for f in r.forms())]
        self.assertEqual([], bad)


class JapaneseHasNoFallbackTranslation(unittest.TestCase):
    """The s2twp fallback never turns Japanese into kana-bearing pseudo-CHT (any resource writer)."""

    TEXT = "帝国軍の船"

    def test_translation_for_is_none_for_kana(self):
        self.assertEqual("帝國軍船", tr._translation_for("帝国军船", {}))
        self.assertIsNone(tr._translation_for(self.TEXT, {}))
        self.assertIsNone(tr._translation_for(self.TEXT, {self.TEXT: "帝國軍之船"}))

    def test_strings_txt_and_mcm_writers_leave_it_alone(self):
        data, changed = tr.fill_strings(_smoke.strings_file([(1, self.TEXT)]), "strings", {})
        self.assertEqual({}, changed)
        txt = b"\xff\xfe" + ("$a\t" + self.TEXT + "\r\n").encode("utf-16-le")
        data, changed = tr.fill_translation_txt(txt, {})
        self.assertEqual({}, changed)
        self.assertEqual(txt, data)
        config = json.dumps({"content": [{"text": self.TEXT}]}, ensure_ascii=False).encode("utf-8")
        data, changed = tr.fill_mcm_config(config, {})
        self.assertEqual({}, changed)


class ValidatorOfficialCache(unittest.TestCase):
    """generate_cht_fill runs the fill in a disposable profile that has no official cache."""

    def setUp(self):
        tr._T6A.clear()
        self.addCleanup(tr._T6A.clear)
        tmp = tempfile.TemporaryDirectory(prefix="c2-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "view").mkdir()

    def write_cache(self, name="official.json"):
        path = self.root / name
        path.write_text(json.dumps({
            "entries": {"Greater Ward": "高級結界術", "Greater Healing": "高級治癒術",
                        "Greater Fear": "高級威懼術"},
            "ambiguous": {}, "lowercase_words": [], "case_counts": {}}), encoding="utf-8")
        return path

    def ctx(self, **extra):
        import types
        return types.SimpleNamespace(profile_dir=self.root / "view", **extra)

    GAP = {"text": "Stop casting Greater Ward.", "class": "EN", "record": "INFO",
           "subrecord": "NAM1", "plugin": "A.esp"}

    def test_official_cache_attribute_is_used_not_the_missing_profile_file(self):
        cht = "別再施放高級結界術了。"
        self.assertIn("mainland vocabulary", tr._t6a_problem(self.ctx(), self.GAP, cht))
        tr._T6A.clear()
        self.assertIsNone(tr._t6a_problem(self.ctx(official_cache=self.write_cache()), self.GAP, cht))

    def test_cache_key_follows_the_file_time(self):
        import os
        cache = self.write_cache()
        ctx = self.ctx(official_cache=cache)
        self.assertIsNone(tr._t6a_problem(ctx, self.GAP, "別再施放高級結界術了。"))
        first = tr._T6A["official"]
        os.utime(cache, ns=(first[1] + 5_000_000_000, first[1] + 5_000_000_000))
        tr._t6a_problem(ctx, self.GAP, "別再施放高級結界術了。")
        self.assertNotEqual(first, tr._T6A["official"])

    def test_generate_fill_hands_the_real_cache_to_the_view(self):
        source = (ROOT / "tools" / "modops.py").read_text(encoding="utf-8")
        self.assertIn("view.official_cache = ctx.profile_dir / model_translate.OFFICIAL_FILE", source)


class OwnerTermsOnFilledIds(unittest.TestCase):
    """Finding 6: an ID the gap fill wrote is still rewritten (its key can be Simplified)."""

    def test_filled_id_with_a_chinese_key_gets_the_owner_form(self):
        import test_owner_terms as _o
        source = Path(_o.__file__).read_text(encoding="utf-8")
        self.assertIn('self.assertEqual({1: "魔神護甲"}, slot[0][3])', source)
        self.assertNotIn('self.assertEqual({1: "魔族護甲"}, slot[0][3])', source)

    def test_owner_fold_equates_a_dictionary_value_with_its_owner_rewrite(self):
        self.assertEqual(tr._owner_fold("驅逐魔族"), tr._owner_fold("驅逐魔神"))
        self.assertTrue(tr._verified_owner_pair("驱逐魔族", "驅逐魔神", {}))
        self.assertFalse(tr._verified_owner_pair("驱逐魔族", "驅逐惡魔", {}))
        self.assertFalse(tr._verified_target_pair("驱逐魔族", "驅逐魔神", {}))

    def test_txt_owner_rewrite_does_not_skip_filled_keys(self):
        base = b"\xff\xfe" + "$a\tBanish Daedra\r\n".encode("utf-16-le")
        current = b"\xff\xfe" + "$a\t驅逐魔族\r\n".encode("utf-16-le")
        data, changed = tr.owner_term_txt(base, current)
        self.assertEqual({"$a": "驅逐魔神"}, changed)
        self.assertEqual((data, {}), tr.owner_term_txt(base, data))  # idempotent


class KanaIsNeverChinese(unittest.TestCase):
    """Finding 7."""

    def test_batch_problems_and_check_answer_reject_kana(self):
        self.assertIn("kana", tr.batch_problems("Bound Axe", "召喚の斧"))
        self.assertIsNone(tr.batch_problems("Bound Axe", "召喚斧"))
        self.assertIn("kana", mt.check_answer({"en": "Bound Axe", "terms": [], "where": ""}, "召喚の斧"))

    def test_kana_text_is_ja_in_copies_and_interface_values(self):
        self.assertEqual("JA", tr.source_class("召喚の斧"))
        self.assertEqual("CHT", tr.classify("召喚の斧"))
        self.assertEqual("CHT", tr.source_class("召喚斧"))
        self.assertEqual("EN", tr.source_class("Bound Axe"))

    def test_japanese_problem_checks_tokens_and_raw_kana(self):
        self.assertIsNone(tr.japanese_problem("ダメージ 25", "傷害 25"))
        self.assertEqual("tags, placeholders, numbers or line breaks differ",
                         tr.japanese_problem("ダメージ 25", "傷害 999"))
        self.assertEqual("tags, placeholders, numbers or line breaks differ",
                         tr.japanese_problem("一行目\r\n二行目", "第一行　第二行"))
        self.assertEqual("target still has kana", tr.japanese_problem("宝箱", "<b>寶</b>の箱"))
        self.assertEqual("target still has kana", tr.japanese_problem("宝箱", "<kana ひ>寶箱"))


class KanaCopies(_smoke.FakeMO2, unittest.TestCase):
    mod, profile, plugin = (_smoke.GapSmoke.mod, _smoke.GapSmoke.profile, _smoke.GapSmoke.plugin)
    weap = staticmethod(_smoke.GapSmoke.weap)

    def test_a_kana_copy_is_not_a_translation(self):
        base = self.plugin(self.weap(0x01000800, FULL="Bound Axe"), masters=["M.esm"])
        kana = self.plugin(self.weap(0x01000800, FULL="召喚の斧"), masters=["M.esm"])
        good = self.plugin(self.weap(0x01000800, FULL="召喚斧"), masters=["M.esm"])
        self.mod("Base", {"Same.esp": base})
        self.mod("Kana", {"Same.esp": kana})
        self.profile(["Kana", "Base"], ["Same.esp"])
        scan = tr.scan_profile(self.ctx)
        self.assertNotIn("Bound Axe", tr.harvest_dictionary(scan)["entries"])
        self.assertEqual({}, tr.harvest_positional(scan))
        copies = [c for chain in tr.plugin_copies(scan).values() for c in chain]
        self.assertEqual({0}, {tr._decoded_copy(scan, c)["cht"] for c in copies})
        self.mod("Kana", {"Same.esp": good})
        scan = tr.scan_profile(self.ctx)
        self.assertEqual("召喚斧", tr.harvest_dictionary(scan)["entries"].get("Bound Axe"))


if __name__ == "__main__":
    unittest.main()
