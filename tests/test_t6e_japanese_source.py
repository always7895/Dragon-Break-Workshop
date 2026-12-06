import json
import unittest
import zipfile
from pathlib import Path

import fixture  # noqa: F401
from fixture import FakeMO2
import modops
import modops_translate as tr
import test_smoke_translate as _smoke

ROOT = Path(__file__).resolve().parent.parent
JA_PLUGIN = "Ships.esl"
SHIP, GUARD, BOX, KEEP = "ソリチュードの長船", "ウィンドヘルム衛兵", "宝箱", "長船"

VIGILANT_FOMOD = (
    "<config><installSteps order='Explicit'>"
    "<installStep name=''><optionalFileGroups order='Explicit'>"
    "<group name='Core Files' type='SelectAll'><plugins order='Explicit'>"
    "<plugin name='Core'><files><folder source='00 Core Files' destination=''/></files><typeDescriptor><type name='Required'/></typeDescriptor></plugin>"
    "</plugins></group></optionalFileGroups></installStep>"
    "<installStep name=''><optionalFileGroups order='Explicit'>"
    "<group name='Please select a language.' type='SelectExactlyOne'><plugins order='Explicit'>"
    "<plugin name='日本語'><files><folder source='10 Japanese' destination=''/></files><typeDescriptor><type name='Optional'/></typeDescriptor></plugin>"
    "<plugin name='English'><files><folder source='10 English' destination=''/></files><typeDescriptor><type name='Optional'/></typeDescriptor></plugin>"
    "</plugins></group></optionalFileGroups></installStep></installSteps></config>")

class JapaneseSourceSmoke(_smoke.FakeMO2, unittest.TestCase):
    mod, profile, plugin, fill = _smoke.GapSmoke.mod, _smoke.GapSmoke.profile, _smoke.GapSmoke.plugin, _smoke.GapSmoke.fill
    weap = staticmethod(_smoke.GapSmoke.weap)
    def ja_plugin(self):
        return self.plugin(
            self.weap(0x800, FULL=SHIP), self.weap(0x801, FULL=GUARD), self.weap(0x802, FULL=BOX), self.weap(0x803, FULL=KEEP),
            self.weap(0x804, FULL="Plain English"), self.weap(0x805, FULL="マッドクラブの能力"), self.weap(0x806, FULL="海賊船"),
            self.weap(0x807, FULL="リフテンの長船"), self.weap(0x808, FULL="イヌ"))
    def install(self, data=None):
        self.mod("Ships", {JA_PLUGIN: data or self.ja_plugin()})
        self.profile(["Ships"], [JA_PLUGIN])
        return tr.scan_profile(self.ctx)
    def source_file(self, rows, name="ja.json"):
        path = self.base / name
        path.write_text(json.dumps({"schema": tr.JAPANESE_SOURCE_SCHEMA, "entries": rows}, ensure_ascii=False), encoding="utf-8")
        return path
    @staticmethod
    def row(oid, ja, cht, plugin=JA_PLUGIN):
        return {"plugin": plugin, "formid": f"{plugin.lower()}:{oid:06X}", "subrecord": "FULL", "n": 0, "ja": ja, "cht": cht}
    def build(self, scan, path=None):
        return tr.build_cht_fill(self.ctx, {}, self.base / "out" / tr.FILL_NAME, scan=scan, japanese_source=path or self.base / "none.json")

    def test_japanese_classification_report_and_validators(self):
        self.mod("Ships", {".modops-install.json": json.dumps({"fomod": ["Core Files / Core", "Please select a language. / 日本語"]})})
        scan = self.install()
        by_txt = {g["text"]: g for g in scan.japanese_gaps}
        self.assertTrue({SHIP, "マッドクラブの能力"} <= set(by_txt) and all(by_txt[t]["class"] == "JA" for t in (BOX, KEEP, "海賊船")))
        ov = scan.report["overall"]
        self.assertEqual(({"Plain English"}, 0, 1, len(scan.japanese_gaps), ov["JA"], {JA_PLUGIN.casefold()}),
                         ({g["text"] for g in scan.gaps}, ov["CHT"], ov["EN"], ov["JA"], ov["japanese_source"], tr.japanese_plugins(scan.parsed)))
        jrow = scan.report["japanese_source"]["mods"]["Ships"]
        self.assertEqual(("japanese_source", ["Please select a language. / 日本語"], len(scan.japanese_gaps)),
                         (jrow["classification"], jrow["installed_language_options"], scan.report["japanese_source"]["count"]))
        ch_scan = self.install(self.plugin(*[self.weap(0x800 + i, FULL=f"鐵劍{i}") for i in range(30)], self.weap(0x900, FULL="聖火の剣")))
        self.assertEqual((["聖火の剣"], 30, set()), ([g["text"] for g in ch_scan.japanese_gaps], ch_scan.report["overall"]["CHT"], tr.japanese_plugins(ch_scan.parsed)))
        usable, rej = tr.usable_dictionary({SHIP: "索利圖德長船", "Sword": "ソード", "Axe": "斧"})
        self.assertEqual(({"Axe": "斧"}, 2), (usable, len(rej)))
        self.assertIsNotNone(tr.reuse_problem("Ship", "ソリチュードの船"))
        self.assertIsNone(tr.japanese_problem("<dur>秒間、召喚する。", "召喚持續<dur>秒。"))
        for src, tgt, expected in ((SHIP, "索利圖德の長船", "target still has kana"), (SHIP, "索利图德的长船", "target is not Traditional Chinese"),
                                   (SHIP, "Solitude longship", "target is not Traditional Chinese"), ("<dur>秒間", "持續秒", "placeholders differ"),
                                   (" 長船の", "長船", "edge whitespace differs"), ("長船", "長船", "target equals source")):
            self.assertEqual(expected, tr.japanese_problem(src, tgt))
        hits, r_src = tr.read_japanese_source(self.source_file([self.row(0x800, SHIP, "索利圖德的長船"), self.row(0x801, GUARD, "ウィンド衛兵"),
                                                                self.row(0x802, "English text", "英文"), {"plugin": JA_PLUGIN}]))
        self.assertEqual(({(JA_PLUGIN.casefold(), 0x800, "FULL", 0): {SHIP: "索利圖德的長船"}},
                          {"target still has kana": 1, "source is not Japanese": 1, "malformed row": 1}), (hits, r_src))
        wrong = self.base / "wrong.json"
        wrong.write_text("{}", encoding="utf-8")
        self.assertEqual(({}, {"schema": 1}), tr.read_japanese_source(wrong))

    def test_japanese_fill_application_copies_and_legacy_rejection(self):
        scan = self.install()
        r1 = self.build(scan, None)
        r2 = tr.build_cht_fill(self.ctx, {SHIP: "索利圖德長船", KEEP: "長船"}, self.base / "out2" / tr.FILL_NAME, scan=scan, japanese_source=self.base / "none.json")
        for b in (r1, r2):
            self.assertEqual((set(), 0), ({tr.decode_text(v) for f in b["files"] for *_r, v in tr.read_plugin_text(Path(f["path"]))["texts"]} & {SHIP, KEEP, "索利圖德長船"}, b["records"]))
        self.assertEqual(({"no japanese-source translation at this field"}, len(scan.japanese_gaps)),
                         ({r["reason"] for r in r1["skipped"]["japanese_source"]["gaps"]}, len(r1["skipped"]["japanese_source"]["gaps"])))
        built = self.build(scan, self.source_file([self.row(0x800, SHIP, "索利圖德的長船"), self.row(0x802, BOX, "寶箱"), self.row(0x803, KEEP, "長船")]))
        got = {tr.decode_text(v) for f in built["files"] for *_r, v in tr.read_plugin_text(Path(f["path"]))["texts"]}
        self.assertTrue({"索利圖德的長船", "寶箱"} <= got and not (got & {SHIP, BOX}) and built["skipped"]["japanese_source"]["rejected_entries"]["target equals source"] == 1)
        after = tr.scan_profile(self.ctx, extra=[(Path(f["path"]).name, f["path"]) for f in built["files"]], validated_targets=built["validated_targets"])
        left = {g["text"] for g in after.japanese_gaps}
        self.assertTrue(GUARD in left and not (left & {SHIP, BOX}) and len(after.japanese_gaps) == len(scan.japanese_gaps) - 2 and after.report["overall"]["CHT"] == 2)
        b_one = self.build(scan, self.source_file([self.row(0x800, SHIP, "索利圖德的長船")], name="one.json"))
        self.assertEqual((1, [[]]), (b_one["records"], [r["entries"] for r in json.loads((Path(b_one["files"][0]["path"]).parent / tr.SOURCE_RECEIPT_NAME).read_text(encoding="utf-8"))["fills"].values()]))
        b_mis = self.build(scan, self.source_file([self.row(0x800, "別の文章", "索利圖德的長船"), self.row(0x8F0, GUARD, "風盔衛兵")], name="mis.json"))
        self.assertEqual(0, b_mis["records"])
        self.assertTrue({"japanese source text changed", "no japanese-source translation at this field"} <= {r["reason"] for r in b_mis["skipped"]["japanese_source"]["gaps"]})
        self.mod("Generated", {"Copy.esp": self.plugin(self.weap(0x800, FULL=SHIP), masters=[JA_PLUGIN])})
        self.profile(["Generated", "Ships"], [JA_PLUGIN, "Copy.esp"])
        self.assertIn("Copy.esp", {f["source"] for f in self.build(tr.scan_profile(self.ctx), self.source_file([self.row(0x800, SHIP, "索利圖德的長船")], name="cp.json"))["files"]})
        self.mod(tr.FILL_MOD, {"ModOps - CHT Fill - Ships.esp": self.plugin(self.weap(0x800, FULL=SHIP), masters=[JA_PLUGIN])})
        self.profile([tr.FILL_MOD, "Ships"], [JA_PLUGIN, "ModOps - CHT Fill - Ships.esp"])
        leg = tr.scan_profile(self.ctx)
        self.assertTrue(any(g["text"] == SHIP for g in leg.japanese_gaps) and leg.report["overall"]["CHT"] == 0)

class VigilantSourceSelection(FakeMO2, unittest.TestCase):
    def install_with(self, rules):
        row = self.entry("VIGILANT SE 1.8.2", kind="nexus", modid=11849, fileid=764410, archive="vigilant.zip", plugins=["Vigilant.esm"])
        path = self.mo2 / "downloads/vigilant.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("fomod/ModuleConfig.xml", VIGILANT_FOMOD)
            z.writestr("00 Core Files/Core.txt", b"core")
            z.writestr("10 Japanese/Vigilant.esm", b"TES4 japanese")
            z.writestr("10 English/Vigilant.esm", b"TES4 english")
        self.ctx.rules, self.ctx.verified_nexus_md5 = rules, {row["name"]: modops.md5(path)}
        self.assertTrue(modops.install_one(self.ctx, row, path))
        return (self.mo2 / "mods" / row["name"] / "Vigilant.esm").read_bytes()
    def test_fomod_language_pin_and_catalogue(self):
        rules = json.loads((ROOT / "config/modops-rules.json").read_text(encoding="utf-8"))
        self.assertEqual(["Please select a language. / English"], rules["fomod_choices"]["11849:764410"])
        with self.assertRaisesRegex(modops.FomodEscalation, "Please select a language"):  # M3: two equal options escalate, never the first
            self.install_with({})
        self.assertEqual(b"TES4 english", self.install_with({"fomod_choices": {"11849:764410": rules["fomod_choices"]["11849:764410"]}}))
        notes = " ".join(next(e for e in json.loads((ROOT / "config/modlist-catalog.json").read_text(encoding="utf-8"))["entries"] if e["name"] == "VIGILANT SE 1.8.2")["selection_notes"])
        self.assertTrue("English" in notes and "Japanese" in notes)

if __name__ == "__main__":
    unittest.main()
