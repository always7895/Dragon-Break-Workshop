"""A3: positional harvest of old CHT text and the stale-plugin English counter.

Synthetic TEMP-only fixtures; no MO2, game or live E: files.
"""
import json
import unittest
from pathlib import Path

from fixture import FakeMO2, modops  # noqa: F401 - establish tools import path
import modops_translate as tr
import test_smoke_translate as _t

PLUGIN = "Same.esp"


class StaleCHTHarvestTests(FakeMO2, unittest.TestCase):
    def mod(self, name, files):
        for rel, data in files.items():
            path = self.mo2 / "mods" / name / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))

    def profile(self, mods_high_first, plugins):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "# header\n" + "".join(f"+{m}\n" for m in mods_high_first), encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text(
            "# header\n" + "".join(f"*{p}\n" for p in plugins), encoding="utf-8")

    @staticmethod
    def weap(form_id, **texts):
        return _t.record("WEAP", form_id, [_t.sub("EDID", _t.z("Id" + format(form_id, "X")))]
                         + [_t.sub(k, _t.z(v)) for k, v in texts.items()]
                         + [_t.sub("DNAM", b"\x01\x02\x03\x04")])

    def plugin(self, *records):
        return _t.plugin_bytes([_t.group("WEAP", b"".join(records))])

    def stale_profile(self):
        """An EN original that wins over its (older) CHT translation, as `go` leaves stale ones."""
        self.mod("Base", {PLUGIN: self.plugin(
            self.weap(0x800, FULL="Iron Sword"),
            self.weap(0x801, FULL="Door"), self.weap(0x802, FULL="Door"),
            self.weap(0x803, FULL="Greater Seal"),
            self.weap(0x804, FULL="Changed in version two", DESC="Heals <mag> points"),
            self.weap(0x805, FULL="New record only in the original"))})
        self.mod("Base (CHT)", {PLUGIN: self.plugin(
            self.weap(0x800, FULL="鐵劍"),
            self.weap(0x801, FULL="門"), self.weap(0x802, FULL="大門"),
            self.weap(0x803, FULL="高級封印"),
            self.weap(0x804, FULL="舊版文字", DESC="治療點數"),
            self.weap(0x806, FULL="只存在於舊版"))})
        self.profile(["Base", "Base (CHT)"], [PLUGIN])

    def dictionary(self, entries=None):
        path = self.base / "hand.json"
        path.write_text(json.dumps({"entries": entries or {}}), encoding="utf-8")
        return path

    def test_taiwan_idiom_target_is_converted_not_dropped(self):
        # "高級" is Traditional characters but Mainland wording: Taiwan usage is "高階".
        self.assertEqual("高階封印", tr._s2twp_output("高級封印"))
        self.assertEqual("CHS", tr.classify_source("高級封印"))

    def test_positional_harvest_is_by_formid_and_subrecord(self):
        self.stale_profile()
        found = tr.harvest_positional(tr.scan_profile(self.ctx))
        key = lambda oid, sub: (PLUGIN.casefold(), "WEAP", PLUGIN.casefold(), oid, sub, 0)  # noqa: E731
        self.assertEqual(("Iron Sword", "鐵劍"), found[key(0x800, "FULL")])
        # One EN text with two translations is a conflict for the text dictionary, not here.
        self.assertEqual(("Door", "門"), found[key(0x801, "FULL")])
        self.assertEqual(("Door", "大門"), found[key(0x802, "FULL")])
        self.assertEqual(("Greater Seal", "高階封印"), found[key(0x803, "FULL")])
        # The original changed this EN text: the old CHT still carries over by position.
        self.assertEqual(("Changed in version two", "舊版文字"), found[key(0x804, "FULL")])
        # Placeholders must match; a record that left the original is not carried.
        self.assertNotIn(key(0x804, "DESC"), found)
        self.assertNotIn(key(0x805, "FULL"), found)
        self.assertNotIn(key(0x806, "FULL"), found)
        self.assertEqual({"Door": {"門": 1, "大門": 1}}, tr.harvest_dictionary(
            tr.scan_profile(self.ctx))["conflicts"])

    def test_harvest_skips_mismatched_edid_record_type_and_numbers(self):
        def rec(kind, form_id, edid, full):
            return _t.record(kind, form_id, [_t.sub("EDID", _t.z(edid)), _t.sub("FULL", _t.z(full))])

        base = _t.plugin_bytes([_t.group("WEAP", b"".join([
            rec("WEAP", 0x800, "IdA", "Iron Sword"), rec("WEAP", 0x801, "IdB", "Steel Sword"),
            rec("WEAP", 0x802, "IdC", "Sword 5"), rec("WEAP", 0x803, "IdD", "Sword 7")])),
            _t.group("ARMO", rec("ARMO", 0x804, "IdE", "Iron Helmet"))])
        old = _t.plugin_bytes([_t.group("WEAP", b"".join([
            rec("WEAP", 0x800, "IdA", "鐵劍"), rec("WEAP", 0x801, "Reused", "鋼劍"),
            rec("WEAP", 0x802, "IdC", "劍 6"), rec("WEAP", 0x803, "IdD", "劍 7")])),
            _t.group("MISC", rec("MISC", 0x804, "IdE", "鐵盔"))])
        self.mod("Base", {PLUGIN: base})
        self.mod("Base (CHT)", {PLUGIN: old})
        self.profile(["Base", "Base (CHT)"], [PLUGIN])
        found = tr.harvest_positional(tr.scan_profile(self.ctx))
        got = {k[3]: v for k, v in found.items()}
        self.assertEqual(("Iron Sword", "鐵劍"), got[0x800])  # a true match
        self.assertNotIn(0x801, got)  # EDID mismatch (reused or compacted FormID)
        self.assertNotIn(0x802, got)  # a changed number
        self.assertEqual(("Sword 7", "劍 7"), got[0x803])  # same digits
        self.assertNotIn(0x804, got)  # record type changed

    def test_malformed_stale_receipt_does_not_break_the_fill(self):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        receipt = self.ctx.profile_dir / tr.STALE_RECEIPT
        for text in ("{not json", '{"mods": []}', '{"mods": {"m": 5}}'):
            receipt.write_text(text, encoding="utf-8")
            self.assertEqual([], tr.stale_plugins(self.ctx.profile_dir))
        self.assertTrue(tr.STALE_ERRORS)

    def test_fill_carries_old_cht_where_the_text_dictionary_has_no_entry(self):
        self.stale_profile()
        sc = tr.scan_profile(self.ctx)
        fill = tr.build_cht_fill(self.ctx, {"Iron Sword": "鋼劍"}, self.base / "out" / tr.FILL_NAME, scan=sc)
        written = {(t[1], t[3]): tr.decode_text(t[5]) for t in
                   tr.read_plugin_text(Path(fill["files"][0]["path"]))["texts"]}
        self.assertEqual("鋼劍", written[(0x800, "FULL")])  # the dictionary entry still wins
        self.assertEqual("門", written[(0x801, "FULL")])
        self.assertEqual("大門", written[(0x802, "FULL")])
        self.assertEqual("高階封印", written[(0x803, "FULL")])
        self.assertEqual("舊版文字", written[(0x804, "FULL")])
        self.assertNotIn((0x805, "FULL"), written)

    def test_counter_before_and_after_the_pipeline(self):
        self.stale_profile()
        before = tr.stale_english_counts(tr.scan_profile(self.ctx), [PLUGIN])
        self.assertEqual({"total": 7, "CHT": 0, "kept": 0, "left": 7, "left_chs": 0, "identifiers": 0,
                          "other": 0, "english_after": 7}, before["totals"])
        result = tr.cht_pipeline(self.ctx, self.base / "pipe", self.dictionary({"Iron Sword": "鋼劍"}))
        after = tr.stale_english_counts(result["scan_after"], [PLUGIN])
        # 0x805 and the placeholder-mismatch DESC have no usable translation: they stay, counted.
        self.assertEqual(2, after["totals"]["left"])
        self.assertEqual(5, after["totals"]["CHT"])
        self.assertEqual({"Heals <mag> points", "New record only in the original"},
                         {row["text"] for row in after["left"]})
        self.assertEqual((0, 2), (after["totals"]["kept"], after["totals"]["english_after"]))

    def test_counter_separates_kept_source_with_a_reason(self):
        self.mod("Base", {PLUGIN: self.plugin(self.weap(0x800, FULL="VI"), self.weap(0x801, FULL="Plain words"))})
        self.profile(["Base"], [PLUGIN])
        counts = tr.stale_english_counts(tr.scan_profile(self.ctx), [PLUGIN])
        self.assertEqual((1, 1, 2), (counts["totals"]["kept"], counts["totals"]["left"],
                                     counts["totals"]["english_after"]))
        self.assertEqual("format token (single letter or roman numeral)", counts["kept"][0]["reason"])
        self.assertEqual("Plain words", counts["left"][0]["text"])

    def test_identifiers_are_kept_with_a_reason_and_symbols_are_not_english(self):
        self.mod("Base", {PLUGIN: self.plugin(self.weap(0x800, FULL="aaaMB_StorageCell"), self.weap(0x801, FULL="123"),
                                              self.weap(0x802, FULL="Axe"))})
        self.profile(["Base"], [PLUGIN])
        counts = tr.stale_english_counts(tr.scan_profile(self.ctx), [PLUGIN])
        self.assertEqual((1, 1, 1, 2), (counts["totals"]["identifiers"], counts["totals"]["other"],
                                        counts["totals"]["left"], counts["totals"]["english_after"]))
        self.assertEqual(["aaaMB_StorageCell"], [row["text"] for row in counts["kept"]])
        self.assertIn("identifier", counts["kept"][0]["reason"])
        self.assertEqual(["123"], [row["text"] for row in counts["other"]])

    def test_shipped_dictionary_translates_the_tk_dodge_menu(self):
        shipped = tr.load_dictionary(Path(tr.__file__).resolve().parents[1] / "config" / "cht-dictionary.json")
        for en in ("Dodge Key", "Stamina Cost", "Set dodge stamina cost. Default:10.0",
                   "Dodge is not available when player over the carry weight limit. "
                   "If player cannot dodge always, try to disable this option. "):
            self.assertIn(en, shipped)
            self.assertIsNone(tr.batch_problems(en, shipped[en]))
            self.assertEqual("CHT", tr.classify(shipped[en]))

    def test_tk_dodge_menu_text_leaves_nothing_for_the_translator(self):
        keys = {"$tkddodgekey": "Dodge Key", "$tkdstaminacost": "Stamina Cost",
                "$tkdstaminacostdesc": "Set dodge stamina cost. Default:10.0"}
        text = "﻿" + "".join(f"{k}\t{v}\r\n" for k, v in keys.items())
        self.mod("TK", {"Interface/Translations/tkdodge_english.txt": text.encode("utf-16-le")})
        self.profile(["TK"], [])
        shipped = Path(tr.__file__).resolve().parents[1] / "config" / "cht-dictionary.json"
        result = tr.cht_pipeline(self.ctx, self.base / "tk", shipped)
        self.assertEqual(3, result["fill"]["surface_strings"]["translation_txt"])
        self.assertEqual(0, result["todo"]["strings"])

    def test_receipt_plugins_and_read_only_report(self):
        self.stale_profile()
        receipt = {"schema": "modops.cht-stale.v1", "mods": {
            "Base (CHT)": {"action": "below Base", "plugins": [{"plugin": PLUGIN, "fit": "UNKNOWN", "reasons": []}]}}}
        (self.ctx.profile_dir / tr.STALE_RECEIPT).write_text(json.dumps(receipt), encoding="utf-8")
        self.assertEqual([PLUGIN], tr.stale_plugins(self.ctx.profile_dir))
        self.assertEqual([], tr.stale_plugins(self.base / "no-profile"))
        hand = self.dictionary()
        before = {str(p): p.read_bytes() for p in self.base.rglob("*") if p.is_file()}
        report = tr.stale_report(self.ctx, hand)
        self.assertEqual(7, report["totals"]["left"])
        self.assertEqual(before, {str(p): p.read_bytes() for p in self.base.rglob("*") if p.is_file()})

    def test_todo_lists_every_kept_source_text_with_its_reason(self):
        self.mod("Base", {PLUGIN: self.plugin(self.weap(0x800, FULL="[/bp/]"), self.weap(0x801, FULL="VII"))})
        self.profile(["Base"], [PLUGIN])
        todo = tr.cht_todo(tr.scan_profile(self.ctx))
        self.assertEqual({"strings": 2, "unique": 2}, todo["kept_source"])
        self.assertEqual({("[/bp/]", "technical id (animation or keyword tag)"),
                          ("VII", "format token (single letter or roman numeral)")},
                         {(row["text"], row["reason"]) for row in todo["kept_source_entries"]})

    def test_reason_exists_exactly_when_the_text_is_kept(self):
        for text in ("[/bp/]", "VI", "NOTUSED", "A lengthy message", "Iron Sword", "…"):
            self.assertEqual(tr.keep_source_text(text), tr.keep_source_reason(text) is not None, text)


if __name__ == "__main__":
    unittest.main()
