"""overlay-sync: stale zh-TW overlay files after an update are kept, hidden, retranslated or merged (M07)."""
import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mo2fixture import fake_tasklist, make_mo2, modops, run, tree_hashes
from test_modops import _plugin, _rec, _sub

OVERLAY = "zz - FastLean V8 Unified Taiwan CHT Overlay"
TMOD = "CHT - Updated Mod Translations"
TR = "Interface/Translations/QuickLootEE_english.txt"


def pex(strings, major=3, minor=2, game=1):
    w = lambda b: struct.pack(">H", len(b)) + b
    return (struct.pack(">IBBHQ", modops.PEX_MAGIC, major, minor, game, 0) + w(b"QuickLoot.psc") + w(b"user") + w(b"pc")
            + struct.pack(">H", len(strings)) + b"".join(w(s) for s in strings) + b"\0" * 8)


def misc(form_id, full, data=b"DATA", extra_full=None):
    body = _sub(b"FULL", full.encode("utf-8") + b"\0") + _sub(b"DATA", data)
    if extra_full is not None:
        body += _sub(b"FULL", extra_full.encode("utf-8") + b"\0")
    return _rec(b"MISC", form_id, body)


def localized(data):
    data = bytearray(data)
    struct.pack_into("<I", data, 8, 0x80)
    return bytes(data)


class PluginTests(unittest.TestCase):
    def test_retranslate_leaves_only_text_differences(self):
        new = _plugin([misc(0x800, "Gold", b"NEW!"), misc(0x801, "Brand new")])
        cht = _plugin([misc(0x800, "金幣", b"OLD!")])
        merged, _ = modops.retranslate(new, cht)
        self.assertEqual(modops.plugin_nontext_diff(new, merged), [])
        tampered = merged.replace(b"NEW!", b"BAD!")
        self.assertIn("MISC:00000800 non-text data differs", modops.plugin_nontext_diff(new, tampered))

    def test_masters_and_record_keys_are_compared(self):
        new = _plugin([misc(0x800, "Gold")])
        self.assertIn("record keys or order differ", modops.plugin_nontext_diff(new, _plugin([misc(0x801, "Gold")])))
        other = new.replace(b"Skyrim.esm", b"Update.esm")
        self.assertIn("TES4 masters differ", modops.plugin_nontext_diff(new, other))

    def test_text_count_change_and_cjk_share(self):
        new = _plugin([misc(0x800, "Gold", extra_full="Second")])
        old = _plugin([misc(0x800, "金幣")])
        self.assertEqual(modops.text_count_changes(new, old), ["MISC:00000800"])
        self.assertEqual(modops.cjk_share(_plugin([misc(0x800, "金幣"), misc(0x801, "Sword")])), 0.5)


class PexTests(unittest.TestCase):
    def test_header_and_string_table(self):
        self.assertEqual(modops.pex_strings(pex([b"OnInit", "拾取".encode()])), [b"OnInit", "拾取".encode()])

    def test_unknown_version_or_truncation_fails_closed(self):
        with self.assertRaises(ValueError):
            modops.pex_strings(pex([b"x"], major=4))
        with self.assertRaises(ValueError):
            modops.pex_strings(pex([b"abcdef"])[:-12])
        with self.assertRaises(ValueError):
            modops.pex_strings(b"not a script at all")


class MergeTranslationTests(unittest.TestCase):
    def test_merge_rules(self):
        new = [("$A", "Loot"), ("$B", "Take all"), ("$C", "Open"), ("$D", "Search"), ("$E", "New option")]
        overlay = [("$B", "全部拿取"), ("$A", "拾取"), ("$C", "打开"), ("$Gone", "舊的")]
        chinese = [("$C", "開啟"), ("$D", "搜尋")]
        rows, stats = modops.merge_translation(new, overlay, chinese)
        self.assertEqual(rows, [("$A", "拾取"), ("$B", "全部拿取"), ("$C", "開啟"), ("$D", "搜尋"), ("$E", "New option")])
        self.assertEqual((stats["overlay"], stats["chinese"], stats["queued"], stats["simplified"], stats["dropped"]),
                         (2, 2, [("$E", "New option")], ["$C"], ["$Gone"]))

    def test_utf16_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x_english.txt"
            rows = [("$A", "拾取"), ("$B", "Take all")]
            path.write_bytes(modops.translation_bytes(rows))
            self.assertTrue(path.read_bytes().startswith(b"\xff\xfe"))
            self.assertIn("\r\n".encode("utf-16-le"), path.read_bytes())
            self.assertEqual(modops.read_translation(path), rows)


class OverlaySyncTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.rules = self.tmp / "rules.json"
        self.rules.write_text(json.dumps({"schema": "modops.rules.v1", "translation_overlays": ["zz - * CHT Overlay", "CHT - *"],
                                          "translation_mod": TMOD}), encoding="utf-8")
        self.guard = fake_tasklist("")
        self.guard.__enter__()

    def tearDown(self):
        self.guard.__exit__(None, None, None)
        self._tmp.cleanup()

    def instance(self, new_files, overlay_files, old_files=None, tmod=True):
        mods = {"Mod 2.0": new_files, OVERLAY: overlay_files}
        lines = ["# header", f"+{OVERLAY}", "+Mod 2.0"]
        if old_files is not None:
            mods["Mod 1.0"] = old_files
            lines.append("-Mod 1.0")
        if tmod:
            mods[TMOD] = {"meta.ini": "[General]\n"}
            lines.insert(1, f"+{TMOD}")
        return make_mo2(self.tmp, mods=mods, profiles={"QA": {"modlist": "\r\n".join(lines) + "\r\n"}})

    def sync(self, mo2, *extra, apply=True):
        out, log = self.tmp / "stage.json", self.tmp / "overlay-log.json"
        argv = ["--mo2", str(mo2), "--rules", str(self.rules), "--report", str(out), "overlay-sync", "--profile", "QA",
                "--mod", "Mod 2.0", "--log", str(log), *extra, *(["--apply"] if apply else [])]
        code = run(argv)
        return code, json.loads(out.read_text(encoding="utf-8")), json.loads(log.read_text(encoding="utf-8"))

    def actions(self, log):
        return {a["file"]: (a["action"], a["code"]) for a in log["actions"]}

    def test_rule_zero_keeps_an_overlay_file_the_update_did_not_change(self):
        esp = _plugin([misc(0x800, "Gold")])
        mo2 = self.instance({"Mod.esp": esp}, {"Mod.esp": _plugin([misc(0x800, "金幣")])}, old_files={"Mod.esp": esp})
        before = tree_hashes(mo2)
        code, stage, log = self.sync(mo2, "--old", "Mod 1.0")
        self.assertEqual((code, self.actions(log)), (0, {"Mod.esp": ("KEEP", "UNCHANGED_BY_UPDATE")}))
        self.assertEqual(tree_hashes(mo2 / "mods"), {k[5:]: v for k, v in before.items() if k.startswith("mods/")})

    def test_new_plugin_already_translated_hides_the_overlay_and_restore_undoes_it(self):
        mo2 = self.instance({"PG_1.esp": _plugin([misc(0x800, "金幣", b"NEW!")])}, {"PG_1.esp": _plugin([misc(0x800, "金幣", b"OLD!")])})
        before = tree_hashes(mo2 / "mods")
        code, stage, log = self.sync(mo2)
        self.assertEqual((code, self.actions(log)), (0, {"PG_1.esp": ("HIDE", "NEW_ALREADY_TRANSLATED")}))
        self.assertFalse((mo2 / "mods" / OVERLAY / "PG_1.esp").exists())
        self.assertTrue((mo2 / "mods" / OVERLAY / "PG_1.esp.mohidden").is_file())
        self.assertEqual(log["done"][0]["sha256"], before[f"{OVERLAY}/PG_1.esp"])
        self.assertTrue((mo2 / "modops" / "overlay" / "Mod 2.0" / "overlay-log.json").is_file())
        self.assertEqual(run(["--mo2", str(mo2), "restore", stage["rollback"]["snapshot"]]), 0)
        self.assertEqual(tree_hashes(mo2 / "mods"), before)

    def test_retranslate_keeps_new_data_and_overlay_text(self):
        new = _plugin([misc(0x800, "Gold", b"NEW!"), misc(0x801, "Sword")])
        mo2 = self.instance({"Mod.esp": new}, {"Mod.esp": _plugin([misc(0x800, "金幣", b"OLD!"), misc(0x801, "長劍")])})
        code, stage, log = self.sync(mo2)
        self.assertEqual((code, self.actions(log)), (0, {"Mod.esp": ("RETRANSLATE", "RETRANSLATE")}))
        merged = (mo2 / "mods" / OVERLAY / "Mod.esp").read_bytes()
        self.assertEqual(modops.plugin_nontext_diff(new, merged), [])
        self.assertIn("金幣".encode(), merged)
        self.assertIn(b"NEW!", merged)
        self.assertTrue(Path(stage["rollback"]["snapshot"], "mods", OVERLAY, "Mod.esp").is_file())

    def test_tampered_retranslation_is_detected_and_the_backup_restored(self):
        overlay = _plugin([misc(0x800, "金幣", b"OLD!"), misc(0x801, "長劍")])
        mo2 = self.instance({"Mod.esp": _plugin([misc(0x800, "Gold", b"NEW!"), misc(0x801, "Sword")])}, {"Mod.esp": overlay})
        real = modops.retranslate
        with mock.patch.object(modops, "retranslate", lambda n, t: (real(n, t)[0].replace(b"NEW!", b"BAD!"), {})):
            code, stage, _ = self.sync(mo2)
        self.assertEqual((code, stage["status"]), (1, "FAIL"))
        self.assertIn("RETRANSLATE_VERIFY", [f["code"] for f in stage["findings"]])
        self.assertEqual((mo2 / "mods" / OVERLAY / "Mod.esp").read_bytes(), overlay)

    def test_tampered_retranslation_is_restored_when_the_overlay_name_has_brackets(self):
        # "[" in a mod name must not turn the snapshot lookup into a glob that matches nothing.
        name = "zz - [v2] CHT Overlay"
        overlay = _plugin([misc(0x800, "金幣", b"OLD!"), misc(0x801, "長劍")])
        mo2 = make_mo2(self.tmp, mods={"Mod 2.0": {"Mod.esp": _plugin([misc(0x800, "Gold", b"NEW!"), misc(0x801, "Sword")])},
                                       name: {"Mod.esp": overlay}},
                       profiles={"QA": {"modlist": f"# header\r\n+{name}\r\n+Mod 2.0\r\n"}})
        real = modops.retranslate
        with mock.patch.object(modops, "retranslate", lambda n, t: (real(n, t)[0].replace(b"NEW!", b"BAD!"), {})):
            code, stage, _ = self.sync(mo2)
        self.assertEqual((code, stage["status"]), (1, "FAIL"))
        self.assertEqual((mo2 / "mods" / name / "Mod.esp").read_bytes(), overlay)

    def test_localized_plugin_and_changed_text_count_need_a_human(self):
        mo2 = self.instance({"Loc.esp": localized(_plugin([misc(0x800, "Gold")])), "Count.esp": _plugin([misc(0x800, "Gold", extra_full="Two")])},
                            {"Loc.esp": localized(_plugin([misc(0x800, "金幣")])), "Count.esp": _plugin([misc(0x800, "金幣")])})
        before = tree_hashes(mo2 / "mods")
        code, stage, log = self.sync(mo2)
        self.assertEqual(code, 3)
        self.assertEqual(self.actions(log), {"Loc.esp": ("NEEDS_HUMAN", "LOCALIZED_PLUGIN"), "Count.esp": ("NEEDS_HUMAN", "TEXT_COUNT_CHANGED")})
        self.assertEqual(tree_hashes(mo2 / "mods"), before)

    def test_quickloot_style_update(self):
        """The observed case: a stale translated maintenance script, a translation file and an overlay-only texture."""
        new_tr = modops.translation_bytes([("$QL_Take", "Take"), ("$QL_TakeAll", "Take All"), ("$QL_New", "Sort by weight")])
        overlay_tr = modops.translation_bytes([("$QL_Take", "拿取"), ("$QL_TakeAll", "全部拿取"), ("$QL_Old", "舊選項")])
        esp = _plugin([misc(0x800, "QuickLoot")])
        mo2 = self.instance(
            {"Scripts/QuickLootMaintenance.pex": pex([b"OnInit", b"QuickLoot 3.0"]), TR: new_tr, "QuickLootEE.esp": esp,
             "Scripts/Translated.pex": pex([b"OnInit", b"Hello"]), "Interface/QuickLoot/icon.dds": b"DDS new"},
            {"scripts/quicklootmaintenance.pex": pex([b"OnInit", b"QuickLoot 2.0"]), TR: overlay_tr, "QuickLootEE.esp": esp,
             "Scripts/Translated.pex": pex([b"OnInit", "你好".encode()]), "Interface/QuickLoot/icon.dds": b"DDS old"},
            old_files={"QuickLootEE.esp": esp})
        code, stage, log = self.sync(mo2, "--old", "Mod 1.0")
        self.assertEqual(code, 3)
        self.assertEqual(self.actions(log), {
            "Scripts/QuickLootMaintenance.pex": ("HIDE", "PEX_STALE"), TR: ("MERGE", "TRANSLATION_MERGED"),
            "QuickLootEE.esp": ("KEEP", "UNCHANGED_BY_UPDATE"), "Scripts/Translated.pex": ("NEEDS_HUMAN", "PEX_TRANSLATED_LITERALS"),
            "Interface/QuickLoot/icon.dds": ("NEEDS_HUMAN", "OVERLAY_BINARY_STALE")})
        self.assertTrue((mo2 / "mods" / OVERLAY / "scripts" / "quicklootmaintenance.pex.mohidden").is_file())
        merged = mo2 / "mods" / TMOD / TR
        self.assertEqual(modops.read_translation(merged), [("$QL_Take", "拿取"), ("$QL_TakeAll", "全部拿取"), ("$QL_New", "Sort by weight")])
        self.assertEqual((mo2 / "mods" / OVERLAY / TR).read_bytes(), overlay_tr)  # the older overlay is left alone
        self.assertEqual([(q["key"], q["mod"]) for q in log["queue"]], [("$QL_New", TMOD)])
        self.assertEqual(json.loads((mo2 / "modops" / "overlay" / "Mod 2.0" / "overlay-log.json").read_text(encoding="utf-8"))["queue"],
                         log["queue"])
        # Review 2026-09-27: the lost-key check must not bring back $QL_Old, which the merge dropped with the mod.
        self.assertEqual(modops.lost_translation_keys(mo2, "QA", modops.load_rules(self.rules)), [])
        # restore removes the added translation file and brings back the hidden script
        self.assertEqual(run(["--mo2", str(mo2), "restore", stage["rollback"]["snapshot"]]), 0)
        self.assertFalse(merged.exists())
        self.assertTrue((mo2 / "mods" / OVERLAY / "scripts" / "quicklootmaintenance.pex").is_file())

    def test_translation_mod_must_sit_above_the_overlay(self):
        mo2 = self.instance({TR: modops.translation_bytes([("$A", "Take")])}, {TR: modops.translation_bytes([("$A", "拿取")])}, tmod=False)
        code, stage, log = self.sync(mo2)
        self.assertEqual((code, self.actions(log)), (3, {TR: ("NEEDS_HUMAN", "TRANSLATION_MOD_NOT_ABOVE")}))

    def test_install_report_names_the_new_and_old_mods(self):
        esp = _plugin([misc(0x800, "Gold")])
        mo2 = self.instance({"Mod.esp": esp}, {"Mod.esp": _plugin([misc(0x800, "金幣")])}, old_files={"Mod.esp": esp})
        ir = self.tmp / "install.json"
        ir.write_text(json.dumps({"schema": "modops.install-report.v1", "entries": [
            {"folder": "Mod 2.0", "status": "PASS", "replaced": {"QA": "mod 1.0"}, "entry": {"old": "Mod 1.0"}}]}), encoding="utf-8")
        out, log = self.tmp / "stage.json", self.tmp / "overlay-log.json"
        self.assertEqual(run(["--mo2", str(mo2), "--rules", str(self.rules), "--report", str(out), "overlay-sync", "--profile", "QA",
                              "--install-report", str(ir), "--log", str(log)]), 0)
        self.assertEqual(self.actions(json.loads(log.read_text(encoding="utf-8"))), {"Mod.esp": ("KEEP", "UNCHANGED_BY_UPDATE")})

    def test_dry_run_writes_nothing(self):
        mo2 = self.instance({"PG_1.esp": _plugin([misc(0x800, "金幣", b"NEW!")])}, {"PG_1.esp": _plugin([misc(0x800, "金幣", b"OLD!")])})
        before = tree_hashes(mo2)
        code, _, log = self.sync(mo2, apply=False)
        self.assertEqual((code, log["applied"]), (0, False))
        self.assertEqual(tree_hashes(mo2), before)


class RetranslateSnapshotTests(unittest.TestCase):
    def test_out_is_snapshotted_before_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            mo2 = make_mo2(tmp, mods={OVERLAY: {"Mod.esp": _plugin([misc(0x800, "金幣", b"OLD!")])}, "Mod": {"Mod.esp": _plugin([misc(0x800, "Gold", b"NEW!")])}})
            out, report = mo2 / "mods" / OVERLAY / "Mod.esp", tmp / "r.json"
            old = out.read_bytes()
            self.assertEqual(run(["--mo2", str(mo2), "--report", str(report), "retranslate", str(mo2 / "mods" / "Mod" / "Mod.esp"),
                                  str(out), "--out", str(out)]), 0)
            self.assertIn(b"NEW!", out.read_bytes())
            snap = json.loads(report.read_text(encoding="utf-8"))["rollback"]["snapshot"]
            with fake_tasklist(""):
                self.assertEqual(run(["--mo2", str(mo2), "restore", snap]), 0)
            self.assertEqual(out.read_bytes(), old)


if __name__ == "__main__":
    unittest.main()
