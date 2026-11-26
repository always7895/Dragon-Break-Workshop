"""E7: final-winner English scan, translation-file check and raw `$` keys (synthetic TEMP fixtures)."""
import json
import unittest

from fixture import FakeMO2, modops  # noqa: F401 - establish tools import path
import modops_finalscan as fs
import modops_translate as tr
import test_smoke_translate as _t


def utf16(text, bom=True):
    return (b"\xff\xfe" if bom else b"") + text.encode("utf-16-le")


class FinalScanTests(FakeMO2, unittest.TestCase):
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
    def rec(kind, form_id, **texts):
        return _t.record(kind, form_id, [_t.sub("EDID", _t.z("Id" + format(form_id, "X")))]
                         + [_t.sub(k, _t.z(v)) for k, v in texts.items()])

    def plugin(self, kind, *records):
        return _t.plugin_bytes([_t.group(kind, b"".join(records))])

    def allowlist(self, entries):
        path = self.base / "allow.json"
        path.write_text(json.dumps({"entries": entries}), encoding="utf-8")
        return path

    def run_scan(self, allow=None):
        return fs.verify_final_winners(self.ctx, allowlist_path=allow)

    def test_clean_profile_passes(self):
        self.mod("Base", {
            "A.esp": self.plugin("WEAP", self.rec("WEAP", 0x800, FULL="鐵劍")),
            "Interface/Translations/Foo_english.txt": utf16("$A\t一\r\n$B\t二\r\n"),
            "MCM/Config/Foo/config.json": json.dumps({"content": [{"text": "$A"}, {"text": "二"}]})})
        self.profile(["Base"], ["A.esp"])
        report = self.run_scan()
        self.assertTrue(report["ok"], report)
        self.assertEqual(1, report["counts"]["translation_files"])

    def test_english_left_allowlist_and_kept_source(self):
        self.mod("Base", {"A.esp": self.plugin(
            "WEAP", self.rec("WEAP", 0x800, FULL="Iron Sword"),
            self.rec("WEAP", 0x801, FULL="Zzyzx Pillar of Dawn"),
            self.rec("WEAP", 0x802, FULL="鐵劍"))})
        self.profile(["Base"], ["A.esp"])
        report = self.run_scan()
        self.assertFalse(report["ok"])
        self.assertEqual(2, report["counts"]["english_left"])
        self.assertEqual([("Base", 2)], report["top_mods"])
        allow = self.allowlist([{"plugin": "A.esp", "text": "Zzyzx Pillar of Dawn",
                                 "reason": "invented proper name"}])
        report = self.run_scan(allow)
        self.assertEqual(1, report["counts"]["english_left"])
        self.assertEqual(1, report["counts"]["english_allowlisted"])
        self.assertEqual("Iron Sword", report["samples"][0]["text"])

    def test_allowlist_entry_without_reason_is_a_problem(self):
        self.mod("Base", {"A.esp": self.plugin("WEAP", self.rec("WEAP", 0x800, FULL="鐵劍"))})
        self.profile(["Base"], ["A.esp"])
        report = self.run_scan(self.allowlist([{"plugin": "A.esp"}]))
        self.assertFalse(report["ok"])
        self.assertEqual(1, report["counts"]["allowlist_problems"])

    def test_final_winner_is_judged_not_the_overridden_english(self):
        self.mod("Low", {"A.esp": self.plugin("WEAP", self.rec("WEAP", 0x800, FULL="Iron Sword"))})
        self.mod("High", {"A.esp": self.plugin("WEAP", self.rec("WEAP", 0x800, FULL="鐵劍"))})
        self.profile(["High", "Low"], ["A.esp"])
        self.assertTrue(self.run_scan()["ok"])

    def test_conflict_patch_npc_records_must_be_cht(self):
        self.mod(tr.CONFLICT_PATCH_MOD, {"ModOps - Conflict Patch.esp": self.plugin(
            "NPC_", self.rec("NPC_", 0x810, FULL="盜賊首領"), self.rec("NPC_", 0x811, FULL="Bandit Leader"))})
        self.profile([tr.CONFLICT_PATCH_MOD], ["ModOps - Conflict Patch.esp"])
        report = self.run_scan()
        patch = report["conflict_patch"]
        self.assertEqual(2, patch["records"])
        self.assertEqual({"CHT": 1, "EN": 1}, patch["texts"])
        self.assertEqual(["Bandit Leader"], [e["text"] for e in patch["english"]])
        self.assertFalse(report["ok"])

    def test_translation_file_without_bom_is_malformed(self):
        self.mod("Base", {"Interface/Translations/Foo_english.txt": utf16("$A\t一\r\n", bom=False)})
        self.profile(["Base"], [])
        report = self.run_scan()
        self.assertFalse(report["ok"])
        self.assertIn("BOM", report["translation_problems"][0])

    def test_fill_missing_english_keys_is_reported(self):
        self.mod("Base", {"Interface/Translations/Foo_english.txt": utf16("$A\tOne\r\n$B\tTwo\r\n")})
        self.mod(tr.FILL_MOD, {"Interface/Translations/Foo_english.txt": utf16("$A\t一\r\n")})
        self.profile([tr.FILL_MOD, "Base"], [])
        report = self.run_scan()
        self.assertEqual(1, report["counts"]["translation_file_problems"])
        self.assertIn("missing", report["translation_problems"][0])

    def test_missing_runtime_language_counterpart(self):
        self.mod("Base", {"Interface/Translations/Foo_english.txt": utf16("$A\t一\r\n")})
        self.profile(["Base"], [])
        report = fs.verify_final_winners(self.ctx, language="traditional_chinese")
        self.assertIn("no winning counterpart", report["translation_problems"][0])
        self.mod("Base", {"Interface/Translations/Foo_traditional_chinese.txt": utf16("$A\t一\r\n$B\t二\r\n")})
        report = fs.verify_final_winners(self.ctx, language="traditional_chinese")
        self.assertEqual(0, report["counts"]["translation_file_problems"])

    def test_raw_key_in_mcm_and_plugin_text(self):
        self.mod("Base", {
            "A.esp": self.plugin("MESG", self.rec("MESG", 0x820, FULL="$NoSuchKey")),
            "Interface/Translations/Foo_english.txt": utf16("$A\t一\r\n"),
            "MCM/Config/Foo/config.json": json.dumps(
                {"content": [{"text": "$A"}, {"text": "$MissingKey"}, {"help": "$a"}]})})
        self.profile(["Base"], ["A.esp"])
        report = self.run_scan()
        self.assertFalse(report["ok"])
        self.assertEqual({"$MissingKey", "$NoSuchKey"}, set(report["raw_key_samples"]))
        self.assertEqual(2, report["counts"]["raw_keys"])

    def test_parameterised_and_spaced_keys_resolve(self):
        self.mod("Base", {
            "Interface/Translations/Foo_english.txt": utf16(
                "$Item List\t\u4e00\r\n$INFO1{}\t\u4e8c{}\r\n"),
            "MCM/Config/Foo/config.json": json.dumps(
                {"content": [{"text": "$Item List"}, {"text": "$INFO1{$Medium}"}, {"text": "$Gone{$X}"}]})})
        self.profile(["Base"], [])
        self.assertEqual(["$Gone{$X}"], list(self.run_scan()["raw_key_samples"]))


if __name__ == "__main__":
    unittest.main()
