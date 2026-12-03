"""E7: final-winner English scan, translation-file check and raw `$` keys (synthetic TEMP fixtures)."""
import json, unittest

from fixture import FakeMO2, modops  # noqa: F401
import modops_finalscan as fs, modops_translate as tr, test_smoke_translate as _t

utf16 = lambda text, bom=True: (b"\xff\xfe" if bom else b"") + text.encode("utf-16-le")


class FinalScanTests(FakeMO2, unittest.TestCase):
    mod, profile = _t.GapSmoke.mod, _t.GapSmoke.profile

    @staticmethod
    def rec(kind, form_id, **texts):
        return _t.record(kind, form_id, [_t.sub("EDID", _t.z("Id" + format(form_id, "X")))] + [_t.sub(k, _t.z(v)) for k, v in texts.items()])

    def plugin(self, kind, *records):
        return _t.plugin_bytes([_t.group(kind, b"".join(records))])

    def allowlist(self, entries):
        p = self.base / "allow.json"
        p.write_text(json.dumps({"entries": entries}), encoding="utf-8")
        return p

    def run_scan(self, allow=None):
        return fs.verify_final_winners(self.ctx, allowlist_path=allow)

    def test_clean_profile_allowlists_winners_and_conflict_patch(self):
        self.mod("Base", {"A.esp": self.plugin("WEAP", self.rec("WEAP", 0x800, FULL="鐵劍")),
                          "Interface/Translations/Foo_english.txt": utf16("$A\t一\r\n$B\t二\r\n"),
                          "MCM/Config/Foo/config.json": json.dumps({"content": [{"text": "$A"}, {"text": "二"}]})})
        self.profile(["Base"], ["A.esp"])
        rep = self.run_scan()
        self.assertEqual((True, 1), (rep["ok"], rep["counts"]["translation_files"]))
        r_bad_al = self.run_scan(self.allowlist([{"plugin": "A.esp"}]))
        self.assertEqual((False, 1), (r_bad_al["ok"], r_bad_al["counts"]["allowlist_problems"]))

        for p in ("Interface/Translations/Foo_english.txt", "MCM/Config/Foo/config.json"):
            (self.mo2 / "mods/Base" / p).unlink()
        self.mod("Base", {"A.esp": self.plugin("WEAP", self.rec("WEAP", 0x800, FULL="Iron Sword"),
                                               self.rec("WEAP", 0x801, FULL="Zzyzx Pillar of Dawn"),
                                               self.rec("WEAP", 0x802, FULL="鐵劍"))})
        r_en = self.run_scan()
        self.assertEqual((False, 2, [("Base", 2)]), (r_en["ok"], r_en["counts"]["english_left"], r_en["top_mods"]))
        r_al = self.run_scan(self.allowlist([{"plugin": "A.esp", "text": "Zzyzx Pillar of Dawn", "reason": "invented proper name"}]))
        self.assertEqual((1, 1, "Iron Sword"), (r_al["counts"]["english_left"], r_al["counts"]["english_allowlisted"], r_al["samples"][0]["text"]))

        self.mod("Low", {"A.esp": self.plugin("WEAP", self.rec("WEAP", 0x800, FULL="Iron Sword"))})
        self.mod("High", {"A.esp": self.plugin("WEAP", self.rec("WEAP", 0x800, FULL="鐵劍"))})
        self.profile(["High", "Low"], ["A.esp"])
        self.assertTrue(self.run_scan()["ok"])

        self.mod(tr.CONFLICT_PATCH_MOD, {"ModOps - Conflict Patch.esp": self.plugin(
            "NPC_", self.rec("NPC_", 0x810, FULL="盜賊首領"), self.rec("NPC_", 0x811, FULL="Bandit Leader"))})
        self.profile([tr.CONFLICT_PATCH_MOD], ["ModOps - Conflict Patch.esp"])
        r_cp = self.run_scan()
        cp = r_cp["conflict_patch"]
        self.assertEqual((False, 2, {"CHT": 1, "EN": 1}, ["Bandit Leader"]),
                         (r_cp["ok"], cp["records"], cp["texts"], [e["text"] for e in cp["english"]]))

    def test_translation_files_counterparts_and_raw_keys(self):
        self.mod("Base", {"Interface/Translations/Foo_english.txt": utf16("$A\t一\r\n", bom=False)})
        self.profile(["Base"], [])
        r_bom = self.run_scan()
        self.assertTrue(not r_bom["ok"] and "BOM" in r_bom["translation_problems"][0])

        self.mod("Base", {"Interface/Translations/Foo_english.txt": utf16("$A\tOne\r\n$B\tTwo\r\n")})
        self.mod(tr.FILL_MOD, {"Interface/Translations/Foo_english.txt": utf16("$A\t一\r\n")})
        self.profile([tr.FILL_MOD, "Base"], [])
        r_miss = self.run_scan()
        self.assertTrue(r_miss["counts"]["translation_file_problems"] == 1 and "missing" in r_miss["translation_problems"][0])

        self.mod("Base", {"Interface/Translations/Foo_english.txt": utf16("$A\t一\r\n")})
        self.profile(["Base"], [])
        self.assertIn("no winning counterpart", fs.verify_final_winners(self.ctx, language="traditional_chinese")["translation_problems"][0])
        self.mod("Base", {"Interface/Translations/Foo_traditional_chinese.txt": utf16("$A\t一\r\n$B\t二\r\n")})
        self.assertEqual(0, fs.verify_final_winners(self.ctx, language="traditional_chinese")["counts"]["translation_file_problems"])
        (self.mo2 / "mods/Base/Interface/Translations/Foo_traditional_chinese.txt").unlink()

        self.mod("Base", {"A.esp": self.plugin("MESG", self.rec("MESG", 0x820, FULL="$NoSuchKey")),
                          "Interface/Translations/Foo_english.txt": utf16("$A\t一\r\n"),
                          "MCM/Config/Foo/config.json": json.dumps({"content": [{"text": "$A"}, {"text": "$MissingKey"}, {"help": "$a"}]})})
        self.profile(["Base"], ["A.esp"])
        r_raw = self.run_scan()
        self.assertEqual((False, {"$MissingKey", "$NoSuchKey"}, 2), (r_raw["ok"], set(r_raw["raw_key_samples"]), r_raw["counts"]["raw_keys"]))

        self.mod("Base", {"Interface/Translations/Foo_english.txt": utf16("$Item List\t一\r\n$INFO1{}\t二{}\r\n"),
                          "MCM/Config/Foo/config.json": json.dumps({"content": [{"text": "$Item List"}, {"text": "$INFO1{$Medium}"}, {"text": "$Gone{$X}"}]})})
        self.profile(["Base"], [])
        self.assertEqual(["$Gone{$X}"], list(self.run_scan()["raw_key_samples"]))


if __name__ == "__main__":
    unittest.main()
