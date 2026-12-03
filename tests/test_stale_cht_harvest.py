"""A3: positional harvest of old CHT text and the stale-plugin English counter."""
import json, unittest
from pathlib import Path
from fixture import FakeMO2, modops  # noqa: F401
import modops_translate as tr, test_smoke_translate as _t

PLUGIN = "Same.esp"

class StaleCHTHarvestTests(FakeMO2, unittest.TestCase):
    def mod(self, name, files):
        for rel, data in files.items():
            path = self.mo2 / "mods" / name / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))

    def profile(self, mods_high_first, plugins):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("# header\n" + "".join(f"+{m}\n" for m in mods_high_first), encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("# header\n" + "".join(f"*{p}\n" for p in plugins), encoding="utf-8")

    @staticmethod
    def weap(form_id, **texts):
        return _t.record("WEAP", form_id, [_t.sub("EDID", _t.z("Id" + format(form_id, "X")))] + [_t.sub(k, _t.z(v)) for k, v in texts.items()] + [_t.sub("DNAM", b"\x01\x02\x03\x04")])

    def plugin(self, *records):
        return _t.plugin_bytes([_t.group("WEAP", b"".join(records))])

    def stale_profile(self):
        self.mod("Base", {PLUGIN: self.plugin(self.weap(0x800, FULL="Iron Sword"), self.weap(0x801, FULL="Door"), self.weap(0x802, FULL="Door"),
                                              self.weap(0x803, FULL="Greater Seal"), self.weap(0x804, FULL="Changed in version two", DESC="Heals <mag> points"),
                                              self.weap(0x805, FULL="New record only in the original"))})
        self.mod("Base (CHT)", {PLUGIN: self.plugin(self.weap(0x800, FULL="鐵劍"), self.weap(0x801, FULL="門"), self.weap(0x802, FULL="大門"),
                                                    self.weap(0x803, FULL="高级封印"), self.weap(0x804, FULL="舊版文字", DESC="治療點數"),
                                                    self.weap(0x806, FULL="只存在於舊版"))})
        self.profile(["Base", "Base (CHT)"], [PLUGIN])

    def dictionary(self, entries=None):
        p = self.base / "hand.json"
        p.write_text(json.dumps({"entries": entries or {}}), encoding="utf-8")
        return p

    def test_positional_harvest_mismatches_fill_and_counters(self):
        self.assertEqual(("高階封印", "CHS"), (tr._s2twp_output("高级封印"), tr.classify_source("高级封印")))
        self.stale_profile()
        sc = tr.scan_profile(self.ctx)
        found = tr.harvest_positional(sc)
        key = lambda oid, sub: (PLUGIN.casefold(), "WEAP", PLUGIN.casefold(), oid, sub, 0)
        for oid, exp in ((0x800, ("Iron Sword", "鐵劍")), (0x801, ("Door", "門")), (0x802, ("Door", "大門")), (0x803, ("Greater Seal", "高階封印")), (0x804, ("Changed in version two", "舊版文字"))):
            self.assertEqual(exp, found[key(oid, "FULL")])
        self.assertTrue(all(k not in found for k in (key(0x804, "DESC"), key(0x805, "FULL"), key(0x806, "FULL"))))
        self.assertEqual({"Door": {"門": 1, "大門": 1}}, tr.harvest_dictionary(sc)["conflicts"])

        fill = tr.build_cht_fill(self.ctx, {"Iron Sword": "鋼劍"}, self.base / "out" / tr.FILL_NAME, scan=sc)
        written = {(t[1], t[3]): tr.decode_text(t[5]) for t in tr.read_plugin_text(Path(fill["files"][0]["path"]))["texts"]}
        self.assertEqual({"鋼劍": (0x800, "FULL"), "門": (0x801, "FULL"), "大門": (0x802, "FULL"), "高階封印": (0x803, "FULL"), "舊版文字": (0x804, "FULL")},
                         {v: k for k, v in written.items() if k[0] in range(0x800, 0x805) and k[1] == "FULL"})
        self.assertNotIn((0x805, "FULL"), written)

        self.assertEqual({"total": 7, "CHT": 0, "kept": 0, "left": 7, "left_chs": 0, "identifiers": 0, "other": 0, "english_after": 7}, tr.stale_english_counts(sc, [PLUGIN])["totals"])
        res = tr.cht_pipeline(self.ctx, self.base / "pipe", self.dictionary({"Iron Sword": "鋼劍"}))
        after = tr.stale_english_counts(res["scan_after"], [PLUGIN])
        self.assertEqual((2, 5, {"Heals <mag> points", "New record only in the original"}, 0, 2),
                         (after["totals"]["left"], after["totals"]["CHT"], {r["text"] for r in after["left"]}, after["totals"]["kept"], after["totals"]["english_after"]))

        rec = lambda k, fid, edid, full: _t.record(k, fid, [_t.sub("EDID", _t.z(edid)), _t.sub("FULL", _t.z(full))])
        self.mod("Base", {PLUGIN: _t.plugin_bytes([_t.group("WEAP", b"".join([rec("WEAP", 0x800, "IdA", "Iron Sword"), rec("WEAP", 0x801, "IdB", "Steel Sword"), rec("WEAP", 0x802, "IdC", "Sword 5"), rec("WEAP", 0x803, "IdD", "Sword 7")])), _t.group("ARMO", rec("ARMO", 0x804, "IdE", "Iron Helmet"))])})
        self.mod("Base (CHT)", {PLUGIN: _t.plugin_bytes([_t.group("WEAP", b"".join([rec("WEAP", 0x800, "IdA", "鐵劍"), rec("WEAP", 0x801, "Reused", "鋼劍"), rec("WEAP", 0x802, "IdC", "劍 6"), rec("WEAP", 0x803, "IdD", "劍 7")])), _t.group("MISC", rec("MISC", 0x804, "IdE", "鐵盔"))])})
        self.profile(["Base", "Base (CHT)"], [PLUGIN])
        got = {k[3]: v for k, v in tr.harvest_positional(tr.scan_profile(self.ctx)).items()}
        self.assertEqual({0x800: ("Iron Sword", "鐵劍"), 0x803: ("Sword 7", "劍 7")}, got)

    def test_kept_identifiers_receipts_tk_dodge_and_todo(self):
        self.stale_profile()
        receipt = self.ctx.profile_dir / tr.STALE_RECEIPT
        for text in ("{not json", '{"mods": []}', '{"mods": {"m": 5}}'):
            receipt.write_text(text, encoding="utf-8")
            self.assertEqual([], tr.stale_plugins(self.ctx.profile_dir))
        self.assertTrue(tr.STALE_ERRORS)
        receipt.write_text(json.dumps({"schema": "modops.cht-stale.v1", "mods": {"Base (CHT)": {"action": "below Base", "plugins": [{"plugin": PLUGIN, "fit": "UNKNOWN", "reasons": []}]}}}), encoding="utf-8")
        self.assertEqual(([PLUGIN], []), (tr.stale_plugins(self.ctx.profile_dir), tr.stale_plugins(self.base / "no-profile")))
        hand = self.dictionary()
        before = {str(p): p.read_bytes() for p in self.base.rglob("*") if p.is_file()}
        self.assertEqual((7, before), (tr.stale_report(self.ctx, hand)["totals"]["left"], {str(p): p.read_bytes() for p in self.base.rglob("*") if p.is_file()}))

        self.mod("Base", {PLUGIN: self.plugin(self.weap(0x800, FULL="VI"), self.weap(0x801, FULL="Plain words"))})
        self.profile(["Base"], [PLUGIN])
        c1 = tr.stale_english_counts(tr.scan_profile(self.ctx), [PLUGIN])
        self.assertEqual(((1, 1, 2), "format token (single letter or roman numeral)", "Plain words"),
                         ((c1["totals"]["kept"], c1["totals"]["left"], c1["totals"]["english_after"]), c1["kept"][0]["reason"], c1["left"][0]["text"]))

        self.mod("Base", {PLUGIN: self.plugin(self.weap(0x800, FULL="aaaMB_StorageCell"), self.weap(0x801, FULL="123"), self.weap(0x802, FULL="Axe"))})
        c2 = tr.stale_english_counts(tr.scan_profile(self.ctx), [PLUGIN])
        self.assertEqual(((1, 1, 1, 2), ["aaaMB_StorageCell"], True, ["123"]),
                         ((c2["totals"]["identifiers"], c2["totals"]["other"], c2["totals"]["left"], c2["totals"]["english_after"]), [r["text"] for r in c2["kept"]], "identifier" in c2["kept"][0]["reason"], [r["text"] for r in c2["other"]]))

        self.mod("Base", {PLUGIN: self.plugin(self.weap(0x800, FULL="[/bp/]"), self.weap(0x801, FULL="VII"))})
        todo = tr.cht_todo(tr.scan_profile(self.ctx))
        self.assertEqual(({"strings": 2, "unique": 2}, {("[/bp/]", "technical id (animation or keyword tag)"), ("VII", "format token (single letter or roman numeral)")}),
                         (todo["kept_source"], {(r["text"], r["reason"]) for r in todo["kept_source_entries"]}))
        for text in ("[/bp/]", "VI", "NOTUSED", "A lengthy message", "Iron Sword", "…"):
            self.assertEqual(tr.keep_source_text(text), tr.keep_source_reason(text) is not None, text)

        shipped_p = Path(tr.__file__).resolve().parents[1] / "config" / "cht-dictionary.json"
        shipped = tr.load_dictionary(shipped_p)
        for en in ("Dodge Key", "Stamina Cost", "Set dodge stamina cost. Default:10.0",
                   "Dodge is not available when player over the carry weight limit. If player cannot dodge always, try to disable this option. "):
            self.assertEqual((True, None, "CHT"), (en in shipped, tr.batch_problems(en, shipped[en]), tr.classify(shipped[en])))
        keys = {"$tkddodgekey": "Dodge Key", "$tkdstaminacost": "Stamina Cost", "$tkdstaminacostdesc": "Set dodge stamina cost. Default:10.0"}
        self.mod("TK", {"Interface/Translations/tkdodge_english.txt": ("\ufeff" + "".join(f"{k}\t{v}\r\n" for k, v in keys.items())).encode("utf-16-le")})
        self.profile(["TK"], [])
        tk_res = tr.cht_pipeline(self.ctx, self.base / "tk", shipped_p)
        self.assertEqual((3, 0), (tk_res["fill"]["surface_strings"]["translation_txt"], tk_res["todo"]["strings"]))

if __name__ == "__main__":
    unittest.main()
