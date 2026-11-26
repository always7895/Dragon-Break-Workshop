import json
import zipfile
import unittest
from pathlib import Path

import fixture  # noqa: F401  (puts tools/ on sys.path)
from fixture import FakeMO2
import modops
import modops_translate as tr
import test_smoke_translate as _smoke

ROOT = Path(__file__).resolve().parent.parent
JA_PLUGIN = "Ships.esl"
SHIP, GUARD, BOX, KEEP = "ソリチュードの長船", "ウィンドヘルム衛兵", "宝箱", "長船"

# The Vigilant FOMOD of the live install: the Japanese option comes first, an English one follows.
VIGILANT_FOMOD = (
    "<config><installSteps order='Explicit'>"
    "<installStep name=''><optionalFileGroups order='Explicit'>"
    "<group name='Core Files' type='SelectAll'><plugins order='Explicit'>"
    "<plugin name='Core'><files><folder source='00 Core Files' destination=''/></files>"
    "<typeDescriptor><type name='Required'/></typeDescriptor></plugin>"
    "</plugins></group></optionalFileGroups></installStep>"
    "<installStep name=''><optionalFileGroups order='Explicit'>"
    "<group name='Please select a language.' type='SelectExactlyOne'><plugins order='Explicit'>"
    "<plugin name='日本語'><files><folder source='10 Japanese' destination=''/></files>"
    "<typeDescriptor><type name='Optional'/></typeDescriptor></plugin>"
    "<plugin name='English'><files><folder source='10 English' destination=''/></files>"
    "<typeDescriptor><type name='Optional'/></typeDescriptor></plugin>"
    "</plugins></group></optionalFileGroups></installStep>"
    "</installSteps></config>")


class JapaneseSourceSmoke(_smoke.FakeMO2, unittest.TestCase):
    """Class JA: kana is neither English nor Chinese; it is reported, never converted or counted CHT."""

    mod, profile, plugin, fill = (
        _smoke.GapSmoke.mod, _smoke.GapSmoke.profile,
        _smoke.GapSmoke.plugin, _smoke.GapSmoke.fill)
    weap = staticmethod(_smoke.GapSmoke.weap)

    def ja_plugin(self):
        return self.plugin(
            self.weap(0x00000800, FULL=SHIP), self.weap(0x00000801, FULL=GUARD),
            self.weap(0x00000802, FULL=BOX), self.weap(0x00000803, FULL=KEEP),
            self.weap(0x00000804, FULL="Plain English"),
            self.weap(0x00000805, FULL="マッドクラブの能力"),
            self.weap(0x00000806, FULL="海賊船"),
            self.weap(0x00000807, FULL="リフテンの長船"), self.weap(0x00000808, FULL="イヌ"))

    def install(self, data=None):
        self.mod("Ships", {JA_PLUGIN: data or self.ja_plugin()})
        self.profile(["Ships"], [JA_PLUGIN])
        return tr.scan_profile(self.ctx)

    def source_file(self, rows, name="ja.json"):
        path = self.base / name
        path.write_text(json.dumps({"schema": tr.JAPANESE_SOURCE_SCHEMA, "entries": rows},
                                   ensure_ascii=False), encoding="utf-8")
        return path

    @staticmethod
    def row(oid, ja, cht, plugin=JA_PLUGIN):
        return {"plugin": plugin, "formid": f"{plugin.lower()}:{oid:06X}",
                "subrecord": "FULL", "n": 0, "ja": ja, "cht": cht}

    def build(self, scan, path=None):
        return tr.build_cht_fill(self.ctx, {}, self.base / "out" / tr.FILL_NAME, scan=scan,
                                 japanese_source=path or self.base / "none.json")

    # -- classification ------------------------------------------------------------------

    def test_kana_is_japanese_source_not_cht_and_not_a_gap(self):
        scan = self.install()
        texts = {g["text"] for g in scan.japanese_gaps}
        self.assertIn(SHIP, texts)
        self.assertIn("マッドクラブの能力", texts)
        self.assertEqual({"Plain English"}, {g["text"] for g in scan.gaps})
        row = scan.report["overall"]
        self.assertEqual((0, 1), (row["CHT"], row["EN"]))
        self.assertEqual(len(scan.japanese_gaps), row["JA"])
        self.assertEqual(row["JA"], scan.report["overall"]["japanese_source"])

    def test_kanji_only_text_of_a_japanese_plugin_is_japanese_source(self):
        scan = self.install()
        by_text = {g["text"]: g for g in scan.japanese_gaps}
        for text in (BOX, KEEP, "海賊船"):
            self.assertEqual("JA", by_text[text]["class"], text)
        self.assertEqual(0, scan.report["overall"]["CHT"])

    def test_a_few_kana_strings_do_not_make_a_chinese_plugin_japanese(self):
        chinese = self.plugin(*[self.weap(0x800 + i, FULL=f"鐵劍{i}") for i in range(30)],
                              self.weap(0x900, FULL="聖火の剣"))
        scan = self.install(chinese)
        self.assertEqual(["聖火の剣"], [g["text"] for g in scan.japanese_gaps])
        self.assertEqual(30, scan.report["overall"]["CHT"])
        self.assertEqual(set(), tr.japanese_plugins(scan.parsed))

    def test_japanese_plugin_rule_needs_five_kana_strings_and_a_fifth_of_cjk(self):
        scan = self.install()
        self.assertEqual({JA_PLUGIN.casefold()}, tr.japanese_plugins(scan.parsed))

    def test_report_names_the_installed_language_option(self):
        self.mod("Ships", {".modops-install.json": json.dumps(
            {"fomod": ["Core Files / Core", "Please select a language. / 日本語"]})})
        scan = self.install()
        row = scan.report["japanese_source"]["mods"]["Ships"]
        self.assertEqual("japanese_source", row["classification"])
        self.assertEqual(["Please select a language. / 日本語"],
                         row["installed_language_options"])
        self.assertEqual(len(scan.japanese_gaps), scan.report["japanese_source"]["count"])

    # -- never converted -----------------------------------------------------------------

    def test_japanese_is_never_filled_without_a_japanese_source_entry(self):
        scan = self.install()
        result = self.build(scan, None)
        # Even a dictionary entry for the Japanese text (and the s2twp fallback) must not apply.
        result2 = tr.build_cht_fill(self.ctx, {SHIP: "索利圖德長船", KEEP: "長船"},
                                    self.base / "out2" / tr.FILL_NAME, scan=scan,
                                    japanese_source=self.base / "none.json")
        for built in (result, result2):
            texts = {tr.decode_text(v) for f in built["files"]
                     for *_r, v in tr.read_plugin_text(Path(f["path"]))["texts"]}
            self.assertFalse(texts & {SHIP, KEEP, "索利圖德長船"})
            self.assertEqual(0, built["records"])
        reasons = {r["reason"] for r in result["skipped"]["japanese_source"]["gaps"]}
        self.assertEqual({"no japanese-source translation at this field"}, reasons)
        self.assertEqual(len(scan.japanese_gaps), len(result["skipped"]["japanese_source"]["gaps"]))

    def test_dictionary_and_harvest_refuse_kana(self):
        usable, rejected = tr.usable_dictionary({SHIP: "索利圖德長船", "Sword": "ソード", "Axe": "斧"})
        self.assertEqual({"Axe": "斧"}, usable)
        self.assertEqual(2, len(rejected))
        self.assertIsNotNone(tr.reuse_problem("Ship", "ソリチュードの船"))

    # -- translation from the Japanese source file -----------------------------------------

    def test_japanese_source_entry_fills_exactly_its_field_and_counts_cht(self):
        scan = self.install()
        path = self.source_file([self.row(0x800, SHIP, "索利圖德的長船"),
                                 self.row(0x802, BOX, "寶箱"),
                                 self.row(0x803, KEEP, "長船")])
        built = self.build(scan, path)
        got = {tr.decode_text(v) for f in built["files"]
               for *_r, v in tr.read_plugin_text(Path(f["path"]))["texts"]}
        self.assertEqual({"索利圖德的長船", "寶箱", "長船"} - {KEEP}, got & {"索利圖德的長船", "寶箱"})
        # The fill plugin keeps the field; the source text of the same record is not left behind.
        self.assertNotIn(SHIP, got)
        self.assertNotIn(BOX, got)
        # 長船 -> 長船 is "target equals source": rejected, never emitted.
        self.assertEqual(1, built["skipped"]["japanese_source"]["rejected_entries"]["target equals source"])
        after = tr.scan_profile(
            self.ctx, extra=[(Path(f["path"]).name, f["path"]) for f in built["files"]],
            validated_targets=built["validated_targets"])
        left = {g["text"] for g in after.japanese_gaps}
        self.assertNotIn(SHIP, left)
        self.assertNotIn(BOX, left)
        self.assertIn(GUARD, left)
        self.assertEqual(len(scan.japanese_gaps) - 2, len(after.japanese_gaps))
        self.assertEqual(2, after.report["overall"]["CHT"])

    def test_entry_for_another_text_or_field_is_not_applied(self):
        scan = self.install()
        path = self.source_file([self.row(0x800, "別の文章", "索利圖德的長船"),   # source changed
                                 self.row(0x8F0, GUARD, "風盔衛兵")])             # another record
        built = self.build(scan, path)
        self.assertEqual(0, built["records"])
        reasons = {r["reason"] for r in built["skipped"]["japanese_source"]["gaps"]}
        self.assertIn("japanese source text changed", reasons)
        self.assertIn("no japanese-source translation at this field", reasons)

    def test_generated_copy_of_a_record_uses_the_same_field_entry(self):
        # A generated copy (PGPatcher output): another plugin carries the record and its Japanese text.
        scan = self.install()
        self.mod("Generated", {"Copy.esp": self.plugin(
            self.weap(0x00000800, FULL=SHIP), masters=[JA_PLUGIN])})
        self.profile(["Generated", "Ships"], [JA_PLUGIN, "Copy.esp"])
        scan = tr.scan_profile(self.ctx)
        built = self.build(scan, self.source_file([self.row(0x800, SHIP, "索利圖德的長船")]))
        self.assertIn("Copy.esp", {f["source"] for f in built["files"]})

    def test_entry_must_be_traditional_without_kana_and_keep_placeholders(self):
        self.assertIsNone(tr.japanese_problem("<dur>秒間、召喚する。", "召喚持續<dur>秒。"))
        self.assertEqual("target still has kana", tr.japanese_problem(SHIP, "索利圖德の長船"))
        self.assertEqual("target is not Traditional Chinese", tr.japanese_problem(SHIP, "索利图德的长船"))
        self.assertEqual("target is not Traditional Chinese", tr.japanese_problem(SHIP, "Solitude longship"))
        self.assertEqual("placeholders differ", tr.japanese_problem("<dur>秒間", "持續秒"))
        self.assertEqual("edge whitespace differs", tr.japanese_problem(" 長船の", "長船"))
        self.assertEqual("target equals source", tr.japanese_problem("長船", "長船"))

    def test_source_file_rows_are_validated_on_read(self):
        path = self.source_file([self.row(0x800, SHIP, "索利圖德的長船"),
                                 self.row(0x801, GUARD, "ウィンド衛兵"),
                                 self.row(0x802, "English text", "英文"),
                                 {"plugin": JA_PLUGIN}])
        hits, rejected = tr.read_japanese_source(path)
        self.assertEqual({(JA_PLUGIN.casefold(), 0x800, "FULL", 0)}, set(hits))
        self.assertEqual({SHIP: "索利圖德的長船"}, hits[(JA_PLUGIN.casefold(), 0x800, "FULL", 0)])
        self.assertEqual({"target still has kana": 1, "source is not Japanese": 1,
                          "malformed row": 1}, rejected)
        wrong = self.base / "wrong.json"
        wrong.write_text("{}", encoding="utf-8")
        self.assertEqual(({}, {"schema": 1}), tr.read_japanese_source(wrong))

    def test_fill_receipt_does_not_record_japanese_source_rows(self):
        scan = self.install()
        built = self.build(scan, self.source_file([self.row(0x800, SHIP, "索利圖德的長船")]))
        self.assertEqual(1, built["records"])
        sidecar = Path(built["files"][0]["path"]).parent / tr.SOURCE_RECEIPT_NAME
        fills = json.loads(sidecar.read_text(encoding="utf-8"))["fills"]
        self.assertEqual([[]], [row["entries"] for row in fills.values()])

    def test_legacy_fill_with_kana_text_is_reported_not_trusted(self):
        # A fill made by the old s2twp path: kana in the "Chinese" text.
        legacy = self.plugin(self.weap(0x00000800, FULL="ソリチュードの長船"), masters=[JA_PLUGIN])
        self.mod("Ships", {JA_PLUGIN: self.ja_plugin()})
        self.mod(tr.FILL_MOD, {"ModOps - CHT Fill - Ships.esp": legacy})
        self.profile([tr.FILL_MOD, "Ships"], [JA_PLUGIN, "ModOps - CHT Fill - Ships.esp"])
        scan = tr.scan_profile(self.ctx)
        self.assertTrue(any(g["text"] == SHIP for g in scan.japanese_gaps))
        self.assertEqual(0, scan.report["overall"]["CHT"])


class VigilantSourceSelection(FakeMO2, unittest.TestCase):
    """The FOMOD language pin: the English ESM is the source, the Japanese one never installs."""

    def archive(self, name):
        path = self.mo2 / "downloads" / name
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("fomod/ModuleConfig.xml", VIGILANT_FOMOD)
            z.writestr("00 Core Files/Core.txt", b"core")
            z.writestr("10 Japanese/Vigilant.esm", b"TES4 japanese")
            z.writestr("10 English/Vigilant.esm", b"TES4 english")
        return path

    def entry_row(self):
        return self.entry("VIGILANT SE 1.8.2", kind="nexus", modid=11849, fileid=764410,
                          archive="vigilant.zip", plugins=["Vigilant.esm"])

    def install_with(self, rules):
        row = self.entry_row()
        archive = self.archive(row["archive"])
        self.ctx.rules = rules
        self.ctx.verified_nexus_md5 = {row["name"]: modops.md5(archive)}
        self.assertTrue(modops.install_one(self.ctx, row, archive))
        return (self.mo2 / "mods" / row["name"] / "Vigilant.esm").read_bytes()

    def test_repository_rule_selects_the_english_option(self):
        rules = json.loads((ROOT / "config" / "modops-rules.json").read_text(encoding="utf-8"))
        self.assertEqual(["Please select a language. / English"], rules["fomod_choices"]["11849:764410"])
        self.assertEqual(b"TES4 english", self.install_with({"fomod_choices": {
            "11849:764410": rules["fomod_choices"]["11849:764410"]}}))

    def test_without_the_rule_the_first_option_is_japanese(self):
        # The root cause of the Japanese text: no pin, so the installer took the first option.
        self.assertEqual(b"TES4 japanese", self.install_with({}))

    def test_catalogue_records_the_reason(self):
        catalogue = json.loads((ROOT / "config" / "modlist-catalog.json").read_text(encoding="utf-8"))
        row = next(e for e in catalogue["entries"] if e["name"] == "VIGILANT SE 1.8.2")
        self.assertIn("English", " ".join(row["selection_notes"]))
        self.assertIn("Japanese", " ".join(row["selection_notes"]))


if __name__ == "__main__":
    unittest.main()
