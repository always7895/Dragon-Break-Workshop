"""F11: deleted navmeshes and references across the load order, its caches and QuickAutoClean."""
import json
import os
import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fixture import FakeMO2, modops
import modops_deleted_records as dr
import modops_fastpath

DELETED = 0x20


def sr(tag, value):
    return tag + struct.pack("<H", len(value)) + value


def record(tag, formid, flags=0, *, compressed=False):
    body = sr(b"EDID", b"x\0")
    if compressed:
        body = struct.pack("<I", len(body)) + zlib.compress(body)
        flags |= 0x40000
    return struct.pack("<4sIIIIHH", tag, len(body), flags, formid, 0, 44, 0) + body


def group(label, payload, group_type=0):
    return struct.pack("<4sI4sI", b"GRUP", len(payload) + 24, label, group_type) + b"\0" * 8 + payload


def plugin(masters=(), *, esm=False, light=False, navm=b"", refs=b""):
    tes4 = sr(b"HEDR", struct.pack("<fII", 1.71, 1, 0))
    for name in masters:
        tes4 += sr(b"MAST", name.encode("cp1252") + b"\0") + sr(b"DATA", b"\0" * 8)
    flags = (1 if esm else 0) | (0x200 if light else 0)
    head = struct.pack("<4sIIIIHH", b"TES4", len(tes4), flags, 0, 0, 44, 0)
    body = b""
    if navm:  # NAVM lives in cell child groups; nest it like the game does.
        body += group(b"CELL", group(b"\0\0\0\0", group(b"\0\0\0\0", navm, 9), 6))
    if refs:
        body += group(b"CELL", group(b"\0\0\0\0", group(b"\0\0\0\0", refs, 8), 6))
    return head + tes4 + body


class DeletedRecordsBase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="f11-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.mo2 = self.base / "MO2"
        self.profile = self.mo2 / "profiles" / "Main"
        self.profile.mkdir(parents=True)
        self.mod = self.mo2 / "mods" / "Pack"
        self.mod.mkdir(parents=True)
        (self.profile / "modlist.txt").write_text("+Pack\n", encoding="utf-8")
        self.ctx = SimpleNamespace(mo2=self.mo2, profile_dir=self.profile, game=None, catalogue=None,
                                   dry=False)
        self.write("Base.esm", plugin(esm=True, navm=record(b"NAVM", 0x000800) + record(b"NAVM", 0x000801),
                                      refs=record(b"REFR", 0x000900) + record(b"REFR", 0x000901)))

    def write(self, name, data):
        path = self.mod / name
        old = path.stat().st_mtime_ns if path.exists() else 0
        path.write_bytes(data)
        # A same-size rewrite inside one timestamp tick would hit the stat cache; real edits move mtime.
        st = path.stat()
        if st.st_mtime_ns <= old:
            os.utime(path, ns=(st.st_atime_ns, old + 1_000_000))

    def order(self, *names):
        (self.profile / "plugins.txt").write_text("".join("*" + n + "\n" for n in names), encoding="utf-8")

    def run_scan(self, **kwargs):
        return dr.run(self.ctx, **kwargs)


class WinnerTests(DeletedRecordsBase):
    def test_winning_deleted_navmesh_fails_with_plugin_and_form(self):
        self.write("A.esp", plugin(["Base.esm"], navm=record(b"NAVM", 0x000800, DELETED)))
        self.order("Base.esm", "A.esp")
        report = self.run_scan()
        self.assertEqual("FAIL", report["status"])
        [row] = report["navmesh"]["winning_deleted"]
        self.assertEqual(("A.esp", "Pack", "NAVM", "00000800", "Base.esm", "000800"),
                         (row["plugin"], row["provider"], row["type"], row["form_id"], row["origin"],
                          row["object_id"]))
        self.assertTrue((self.profile / dr.REPORT).is_file())
        with self.assertRaisesRegex(modops.ModopsError, r"A\.esp 00000800"):
            modops.go_deleted_records_gate(self.ctx)

    def test_deleted_navmesh_overridden_later_passes(self):
        self.write("A.esp", plugin(["Base.esm"], navm=record(b"NAVM", 0x000800, DELETED)))
        self.write("B.esp", plugin(["Base.esm"], navm=record(b"NAVM", 0x000800)))
        self.order("Base.esm", "A.esp", "B.esp")
        report = self.run_scan()
        self.assertEqual("PASS", report["status"])
        self.assertEqual([], report["navmesh"]["winning_deleted"])
        [row] = report["navmesh"]["overridden_deleted"]
        self.assertEqual(("A.esp", "B.esp"), (row["plugin"], row["overridden_by"]))
        self.assertEqual("PASS", modops.go_deleted_records_gate(self.ctx)["status"])

    def test_redeleting_after_an_override_wins_again(self):
        self.write("A.esp", plugin(["Base.esm"], navm=record(b"NAVM", 0x000800)))
        self.write("B.esp", plugin(["Base.esm"], navm=record(b"NAVM", 0x000800, DELETED, compressed=True)))
        self.order("Base.esm", "A.esp", "B.esp")
        report = self.run_scan()
        self.assertEqual(["B.esp"], [r["plugin"] for r in report["navmesh"]["winning_deleted"]])

    def test_official_master_navmesh_deletion_is_reported_not_failed(self):
        self.write("Dawnguard.esm", plugin(["Base.esm"], esm=True, navm=record(b"NAVM", 0x000801, DELETED)))
        self.order("Base.esm", "Dawnguard.esm")
        report = self.run_scan()
        self.assertEqual("WARN", report["status"])
        self.assertEqual([], report["navmesh"]["winning_deleted"])
        self.assertEqual(["Dawnguard.esm"], [r["plugin"] for r in report["navmesh"]["official_winning_deleted"]])

    def test_udr_winning_is_warn_and_overridden_is_counted(self):
        self.write("A.esp", plugin(["Base.esm"], refs=record(b"REFR", 0x000900, DELETED)
                                   + record(b"ACHR", 0x000901, DELETED)))
        self.write("B.esp", plugin(["Base.esm"], refs=record(b"ACHR", 0x000901)))
        self.order("Base.esm", "A.esp", "B.esp")
        report = self.run_scan()
        self.assertEqual("WARN", report["status"])
        self.assertEqual(1, report["udr"]["winning"])
        self.assertEqual(1, report["udr"]["overridden"])
        self.assertEqual({"A.esp": 1}, report["udr"]["by_plugin"])
        self.assertEqual("REFR", report["udr"]["winning_sample"][0]["type"])
        self.assertEqual("WARN", modops.go_deleted_records_gate(self.ctx)["status"])

    def test_unreadable_plugin_is_unverified_and_xedit_is_not_run(self):
        self.write("Bad.esp", b"not a plugin")
        self.order("Base.esm", "Bad.esp")
        report = self.run_scan()
        self.assertEqual("UNVERIFIED", report["status"])
        self.assertEqual(["Bad.esp"], [u["plugin"] for u in report["unreadable"]])
        self.assertEqual("NOT_RUN", report["xedit_check_for_errors"]["status"])

    def test_dry_go_does_not_scan(self):
        self.order("Base.esm")
        self.ctx.dry = True
        self.assertIsNone(modops.go_deleted_records_gate(self.ctx))
        self.assertFalse((self.profile / dr.REPORT).exists())

    def test_esl_flagged_plugin_is_read_like_any_plugin(self):
        # ESL (TES4 flag 0x200) changes only the runtime FormID space; in the file the master
        # index is the same, so a light plugin's deletion and override are judged identically.
        self.write("L.esp", plugin(["Base.esm"], light=True, navm=record(b"NAVM", 0x000800, DELETED)))
        self.order("Base.esm", "L.esp")
        report = self.run_scan()
        self.assertEqual("FAIL", report["status"])
        self.assertEqual([("L.esp", "Base.esm", "000800")],
                         [(r["plugin"], r["origin"], r["object_id"]) for r in report["navmesh"]["winning_deleted"]])
        self.write("Fix.esp", plugin(["Base.esm"], light=True, navm=record(b"NAVM", 0x000800)))
        self.order("Base.esm", "L.esp", "Fix.esp")
        report = self.run_scan()
        self.assertEqual("PASS", report["status"])
        self.assertEqual(["Fix.esp"], [r["overridden_by"] for r in report["navmesh"]["overridden_deleted"]])

    def test_official_master_supplied_by_an_mo2_mod_is_still_exempt(self):
        # Decision: WARN. The exemption is by the engine's implicit plugin name; a mod copy of
        # Dawnguard.esm (e.g. a cleaned master) is still that master and is named with its provider.
        self.write("Dawnguard.esm", plugin(["Base.esm"], esm=True, navm=record(b"NAVM", 0x000801, DELETED)))
        self.order("Base.esm", "Dawnguard.esm")
        report = self.run_scan()
        self.assertEqual("WARN", report["status"])
        [row] = report["navmesh"]["official_winning_deleted"]
        self.assertEqual(("Dawnguard.esm", "Pack"), (row["plugin"], row["provider"]))
        self.assertEqual("WARN", modops.go_deleted_records_gate(self.ctx)["status"])

    def test_unverified_scan_refuses_the_fastpath_seal_and_drops_the_old_receipt(self):
        self.ctx.game = self.base / "game"
        self.order("Base.esm")
        self.assertEqual("PASS", modops.go_deleted_records_gate(self.ctx)["status"])
        self.ctx._go_report = {"result": "VERIFY_PASS"}
        done = {"rows": [{"id": "lod", "status": "DONE"}]}
        receipt = modops_fastpath.final_seal(self.ctx, [], 0, done)
        self.assertTrue(receipt.is_file())
        self.write("Bad.esp", b"not a plugin")
        self.order("Base.esm", "Bad.esp")
        self.assertEqual("UNVERIFIED", modops.go_deleted_records_gate(self.ctx)["status"])
        self.assertIsNone(modops_fastpath.final_seal(self.ctx, [], 0, done))
        self.assertFalse(receipt.exists())


class CacheTests(DeletedRecordsBase):
    def setUp(self):
        super().setUp()
        self.write("A.esp", plugin(["Base.esm"], refs=record(b"REFR", 0x000900, DELETED)))
        self.write("B.esp", plugin(["Base.esm"], navm=record(b"NAVM", 0x000801)))
        self.order("Base.esm", "A.esp", "B.esp")

    def counted_run(self):
        with mock.patch.object(dr, "scan_plugin", wraps=dr.scan_plugin) as scan:
            report = self.run_scan()
        return report, scan.call_count

    def test_same_load_order_is_a_cache_hit_without_scanning(self):
        first, scans = self.counted_run()
        self.assertEqual(("MISS", 3), (first["cache"]["load_order"], scans))
        second, scans = self.counted_run()
        self.assertEqual(("HIT", 0), (second["cache"]["load_order"], scans))
        self.assertEqual(first["load_order_hash"], second["load_order_hash"])
        self.assertEqual(first["udr"], second["udr"])

    def test_changed_plugin_rescans_only_that_plugin(self):
        first, _ = self.counted_run()
        self.write("B.esp", plugin(["Base.esm"], navm=record(b"NAVM", 0x000801, DELETED)))
        second, scans = self.counted_run()
        self.assertNotEqual(first["load_order_hash"], second["load_order_hash"])
        self.assertEqual(("MISS", 1, 2), (second["cache"]["load_order"], scans,
                                         second["cache"]["plugins_from_cache"]))
        self.assertEqual("FAIL", second["status"])

    def test_reordering_changes_the_load_order_hash(self):
        first, _ = self.counted_run()
        self.order("Base.esm", "B.esp", "A.esp")
        second, scans = self.counted_run()
        self.assertNotEqual(first["load_order_hash"], second["load_order_hash"])
        self.assertEqual(("MISS", 0), (second["cache"]["load_order"], scans))

    def test_cache_keeps_only_current_plugins(self):
        self.counted_run()
        self.write("A.esp", plugin(["Base.esm"]))
        self.counted_run()
        cache = json.loads((self.profile / dr.CACHE).read_text(encoding="utf-8"))
        self.assertEqual(3, len(cache["plugins"]))

    def test_plugin_cache_is_keyed_by_file_name_as_well_as_content(self):
        # A scan stores the file name as the origin of the plugin's own forms: identical bytes
        # under another name must be rescanned, not reuse the old origin.
        own = plugin(["Base.esm"], navm=record(b"NAVM", 0x01000805, DELETED))
        self.write("Own.esp", own)
        self.order("Base.esm", "Own.esp")
        self.assertEqual(["Own.esp"], [r["origin"] for r in self.counted_run()[0]["navmesh"]["winning_deleted"]])
        (self.mod / "Own.esp").unlink()
        self.write("Renamed.esp", own)
        self.order("Base.esm", "Renamed.esp")
        report, scans = self.counted_run()
        self.assertEqual(1, scans)
        self.assertEqual(["Renamed.esp"], [r["origin"] for r in report["navmesh"]["winning_deleted"]])


class QuickAutoCleanAllowlist(FakeMO2, unittest.TestCase):
    def test_official_masters_and_vetted_entries_only(self):
        config = self.base / "qac.json"
        config.write_text(json.dumps({"plugins": [{"plugin": "Vetted.esp", "reason": "known ITMs"}]}),
                          encoding="utf-8")
        allowed = dr.qac_allowlist(config)
        self.assertIn("update.esm", allowed)
        self.assertIn("vetted.esp", allowed)
        self.assertNotIn("skyrim.esm", allowed)
        config.write_text(json.dumps({"plugins": [{"plugin": "NoReason.esp"}]}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "reason"):
            dr.qac_allowlist(config)

    def test_repo_allowlist_is_valid(self):
        self.assertTrue({"update.esm", "dawnguard.esm", "hearthfires.esm", "dragonborn.esm"} <= dr.qac_allowlist())

    def test_clean_once_recorded_in_install_receipt(self):
        folder = self.mo2 / "mods" / "Dirty"
        folder.mkdir()
        (folder / "Dirty.esp").write_bytes(b"TES4" + bytes(24))
        (folder / "Other.esp").write_bytes(b"TES4" + bytes(24))
        receipt = folder / ".modops-install.json"
        receipt.write_text(json.dumps({"name": "Dirty", "sha256": "a" * 64}), encoding="utf-8")
        (self.ini / "Skyrim.ini").write_text("[General]\n", encoding="utf-8")
        exe = self.base / "SSEEdit.exe"
        exe.write_bytes(b"fake")
        with mock.patch.dict(os.environ, {"MODOPS_XEDIT_EXE": str(exe)}), \
             mock.patch.object(modops.subprocess, "Popen") as executed:
            executed.return_value.wait.return_value = 0
            first = modops.run_quick_auto_clean(self.ctx, ["Dirty.esp", "Other.esp"], ["Dirty"],
                                                allowlist=["Dirty.esp"])
            self.assertEqual(1, executed.call_count)
            second = modops.run_quick_auto_clean(self.ctx, ["Dirty.esp"], ["Dirty"], allowlist=["Dirty.esp"])
            self.assertEqual(1, executed.call_count)
        self.assertEqual(["RAN", "SKIP"], [row["status"] for row in first])
        self.assertEqual("NOT_ALLOWLISTED", first[1]["reason"])
        self.assertEqual("CURRENT", second[0]["status"])
        stored = json.loads(receipt.read_text(encoding="utf-8"))
        self.assertEqual("a" * 64, stored["sha256"])
        self.assertEqual(modops.sha256(folder / "Dirty.esp"), stored["quick_auto_clean"]["dirty.esp"]["after_sha256"])
        # A changed plugin (e.g. an updated mod file) is cleaned again.
        (folder / "Dirty.esp").write_bytes(b"TES4" + bytes(25))
        with mock.patch.dict(os.environ, {"MODOPS_XEDIT_EXE": str(exe)}), \
             mock.patch.object(modops.subprocess, "Popen") as executed:
            executed.return_value.wait.return_value = 0
            third = modops.run_quick_auto_clean(self.ctx, ["Dirty.esp"], ["Dirty"], allowlist=["Dirty.esp"])
        self.assertEqual(("RAN", 1), (third[0]["status"], executed.call_count))

    def test_plugin_without_install_receipt_is_skipped(self):
        folder = self.mo2 / "mods" / "Owner"
        folder.mkdir()
        (folder / "Owner.esp").write_bytes(b"TES4" + bytes(24))
        with mock.patch.object(modops.subprocess, "Popen") as executed:
            rows = modops.run_quick_auto_clean(self.ctx, ["Owner.esp"], ["Owner"], allowlist=["Owner.esp"])
        self.assertEqual("NO_INSTALL_RECEIPT", rows[0]["reason"])
        executed.assert_not_called()

    def test_output_in_overwrite_is_recorded_and_not_redone(self):
        folder = self.mo2 / "mods" / "Dirty"
        folder.mkdir()
        (folder / "Dirty.esp").write_bytes(b"TES4" + bytes(24))
        receipt = folder / ".modops-install.json"
        receipt.write_text(json.dumps({"name": "Dirty"}), encoding="utf-8")
        (self.ini / "Skyrim.ini").write_text("[General]\n", encoding="utf-8")
        exe = self.base / "SSEEdit.exe"
        exe.write_bytes(b"fake")
        overwrite = self.mo2 / "overwrite" / "Dirty.esp"

        def xedit_saves_into_overwrite(*args, **kwargs):
            overwrite.parent.mkdir(parents=True, exist_ok=True)
            overwrite.write_bytes(b"TES4" + bytes(20))
            process = mock.MagicMock()
            process.wait.return_value = 0
            return process
        with mock.patch.dict(os.environ, {"MODOPS_XEDIT_EXE": str(exe)}), \
             mock.patch.object(modops.subprocess, "Popen", side_effect=xedit_saves_into_overwrite) as executed:
            first = modops.run_quick_auto_clean(self.ctx, ["Dirty.esp"], ["Dirty"], allowlist=["Dirty.esp"])
            second = modops.run_quick_auto_clean(self.ctx, ["Dirty.esp"], ["Dirty"], allowlist=["Dirty.esp"])
        self.assertEqual(1, executed.call_count)
        self.assertEqual(("UNVERIFIED", "OUTPUT_IN_OVERWRITE"), (first[0]["status"], first[0]["reason"]))
        self.assertEqual(("SKIP", "OUTPUT_IN_OVERWRITE"), (second[0]["status"], second[0]["reason"]))
        stored = json.loads(receipt.read_text(encoding="utf-8"))["quick_auto_clean"]["dirty.esp"]
        self.assertEqual((modops.sha256(folder / "Dirty.esp"), modops.sha256(overwrite), "OUTPUT_IN_OVERWRITE"),
                         (stored["before_sha256"], stored["overwrite_sha256"], stored["output"]))

    def test_official_masters_cleaned_in_generated_mod_keyed_to_source_hash(self):
        data = self.game / "Data"
        for name in ("Update.esm", "Dawnguard.esm", "Skyrim.esm"):
            (data / name).write_bytes(b"TES4" + name.encode())
        sources = {n: modops.sha256(data / n) for n in ("Update.esm", "Dawnguard.esm", "Skyrim.esm")}
        profile = self.ctx.profile_dir
        profile.mkdir(parents=True)
        (profile / "modlist.txt").write_text("# Generated\n+Other\n", encoding="utf-8")
        (self.ini / "Skyrim.ini").write_text("[General]\n", encoding="utf-8")
        exe = self.base / "SSEEdit.exe"
        exe.write_bytes(b"fake")
        calls = []

        def xedit(cmd, **kwargs):
            plugin = json.loads(json.dumps(cmd))[-2].split()[-1]
            calls.append(plugin)
            out = self.mo2 / "overwrite" / plugin
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"CLEANED" + plugin.encode())
            process = mock.MagicMock()
            process.wait.return_value = 0
            return process
        with mock.patch.dict(os.environ, {"MODOPS_XEDIT_EXE": str(exe)}), \
             mock.patch.object(modops.subprocess, "Popen", side_effect=xedit):
            first = modops.clean_official_masters(self.ctx)
            second = modops.clean_official_masters(self.ctx)
        mod = self.mo2 / "mods" / modops.CLEAN_MASTERS_MOD
        self.assertEqual(["RAN", "RAN", "SKIP", "SKIP"], [r["status"] for r in first])
        self.assertEqual(["CURRENT", "CURRENT", "SKIP", "SKIP"], [r["status"] for r in second])
        self.assertEqual(2, len(calls))
        self.assertEqual(b"CLEANEDUpdate.esm", (mod / "Update.esm").read_bytes())
        self.assertFalse((mod / "Skyrim.esm").exists())
        self.assertEqual({n: modops.sha256(data / n) for n in sources}, sources)  # game files untouched
        self.assertFalse((self.mo2 / "overwrite" / "Update.esm").exists())
        self.assertEqual(["# Generated", "+" + modops.CLEAN_MASTERS_MOD, "+Other"],
                         (profile / "modlist.txt").read_text(encoding="utf-8").splitlines())
        # A game update (new source hash) cleans again.
        (data / "Update.esm").write_bytes(b"TES4 patched")
        with mock.patch.dict(os.environ, {"MODOPS_XEDIT_EXE": str(exe)}), \
             mock.patch.object(modops.subprocess, "Popen", side_effect=xedit):
            third = modops.clean_official_masters(self.ctx)
        self.assertEqual("RAN", third[0]["status"])
        self.assertEqual(3, len(calls))


class XeditDeveloperMessage(unittest.TestCase):
    def test_marks_message_shown_today(self):
        import datetime
        from modops_shared import xedit_skip_developer_message
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Plugins.sseviewsettings"
            day = datetime.date(2026, 11, 30)
            xedit_skip_developer_message(path, day)  # missing file: section is created
            self.assertEqual("[DeveloperMessage]\nLastShownOn=46356\n", path.read_text())
            path.write_text("[frmMain]\nLeft=1\n\n[DeveloperMessage]\nLastShownOn=46261\nVersion=4010506\n\n"
                            "[Init]\nFirstStart=1\n")
            xedit_skip_developer_message(path, day)
            self.assertEqual("[frmMain]\nLeft=1\n\n[DeveloperMessage]\nLastShownOn=46356\nVersion=4010506\n\n"
                             "[Init]\nFirstStart=1\n", path.read_text())


if __name__ == "__main__":
    unittest.main()
