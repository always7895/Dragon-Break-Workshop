import contextlib
import io
import json
import os
from pathlib import Path
import struct
import unittest
import zipfile
from unittest import mock

from fixture import FakeMO2, modops
import modops_compat
from modops_stability import parse_skse_version, skse_scan


RUNTIME = (1, 7, 104, 0)
OLD_RUNTIME = (1, 6, 1170, 0)
DLL_TIME = 1_700_000_000


def packed_runtime(runtime):
    major, minor, build, revision = (*runtime, 0)[:4]
    return (major << 24) | (minor << 16) | (build << 4) | revision


def version_data(*, runtimes=(RUNTIME,), independence=0, independence_ex=0,
                 name="CompatProbe", data_version=1):
    data = bytearray(848)
    struct.pack_into("<II", data, 0, data_version, 7)
    encoded = name.encode("ascii")
    data[8:8 + len(encoded)] = encoded
    struct.pack_into("<II", data, 772, independence_ex, independence)
    values = [packed_runtime(value) if isinstance(value, tuple) else value
              for value in runtimes]
    if len(values) > 16:
        raise ValueError("PluginVersionData has sixteen runtime slots")
    struct.pack_into("<16I", data, 780, *(values + [0] * (16 - len(values))))
    return bytes(data)


def version_resource(version):
    """A real VS_VERSION_INFO root with a binary VS_FIXEDFILEINFO value."""
    hi = (version[0] << 16) | version[1]
    lo = (version[2] << 16) | version[3]
    fixed = struct.pack("<13I", 0xFEEF04BD, 0x10000, hi, lo, hi, lo,
                        0x3F, 0, 0x40004, 2, 0, 0, 0)
    root = bytearray(struct.pack("<HHH", 0, len(fixed), 0))
    root.extend("VS_VERSION_INFO\0".encode("utf-16le"))
    root.extend(bytes((-len(root)) % 4))
    root.extend(fixed)
    struct.pack_into("<H", root, 0, len(root))
    return bytes(root)


def pe_dll(*, runtimes=(RUNTIME,), independence=0, independence_ex=0,
           export="SKSEPlugin_Version", name="CompatProbe", decoy=None,
           file_version=None):
    """PE32+ with a named DATA export and, optionally, an RT_VERSION tree.

    The exported structure is at file offset 0x600, not a guessed fixed offset.
    A non-exported decoy at 0xa00 tests that the export table is authoritative.
    """
    data = bytearray(0x1800)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 0x80)
    data[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<HHIIIHH", data, 0x84, 0x8664, 2, DLL_TIME, 0, 0, 0xF0, 0x2022)
    optional = 0x98
    struct.pack_into("<H", data, optional, 0x20B)
    struct.pack_into("<Q", data, optional + 24, 0x180000000)
    struct.pack_into("<II", data, optional + 32, 0x1000, 0x200)
    struct.pack_into("<II", data, optional + 56, 0x4000, 0x200)
    struct.pack_into("<I", data, optional + 108, 16)
    struct.pack_into("<II", data, optional + 112, 0x1100, 0x100)
    for index, (section_name, rva, raw, size) in enumerate((
            (b".rdata\0\0", 0x1000, 0x200, 0x1000),
            (b".rsrc\0\0\0", 0x3000, 0x1200, 0x400))):
        section = optional + 0xF0 + 40 * index
        data[section:section + 8] = section_name
        struct.pack_into("<IIII", data, section + 8, size, rva, size, raw)
        struct.pack_into("<I", data, section + 36, 0x40000040)
    struct.pack_into("<II", data, 0x300 + 20, 1, 1)
    struct.pack_into("<III", data, 0x300 + 28, 0x1140, 0x1150, 0x1160)
    struct.pack_into("<I", data, 0x340, 0x1400)
    struct.pack_into("<I", data, 0x350, 0x1180)
    struct.pack_into("<H", data, 0x360, 0)
    exported_name = export.encode("ascii") + b"\0"
    data[0x380:0x380 + len(exported_name)] = exported_name
    payload = version_data(runtimes=runtimes, independence=independence,
                           independence_ex=independence_ex, name=name)
    data[0x600:0x600 + len(payload)] = payload
    if export == "SKSEPlugin_Query":
        data[0x600:0x608] = b"\xB8\x01\x00\x00\x00\xC3\x90\x90"
    if decoy is not None:
        data[0xA00:0xA00 + len(decoy)] = decoy
    if file_version is not None:
        blob = version_resource(file_version)
        struct.pack_into("<II", data, optional + 112 + 2 * 8, 0x3000, 0x400)
        base = 0x1200
        for directory in (0, 0x20, 0x40):
            struct.pack_into("<HH", data, base + directory + 12, 0, 1)
        struct.pack_into("<II", data, base + 0x10, 16, 0x80000020)
        struct.pack_into("<II", data, base + 0x30, 1, 0x80000040)
        struct.pack_into("<II", data, base + 0x50, 0x409, 0x60)
        struct.pack_into("<IIII", data, base + 0x60, 0x3100, len(blob), 0, 0)
        data[base + 0x100:base + 0x100 + len(blob)] = blob
    return bytes(data)


def tes4(*, masters=(), version=1.71, light=False, records=()):
    records = tuple(records)
    body = b"HEDR" + struct.pack("<HfII", 12, version, len(records), 0x800)
    for master in masters:
        encoded = master.encode("cp1252") + b"\0"
        body += b"MAST" + struct.pack("<H", len(encoded)) + encoded
        body += b"DATA" + struct.pack("<H", 8) + bytes(8)
    result = struct.pack("<4sIIIII", b"TES4", len(body), 0x200 if light else 0,
                         0, 0, 44) + body
    content = b"".join(struct.pack("<4sIIIII", b"NPC_", 0, 0, formid, 0, 44)
                       for formid in records)
    if content:
        result += struct.pack("<4sI4sIII", b"GRUP", len(content) + 24,
                              b"NPC_", 0, 0, 0) + content
    return result


class CompatFixture(FakeMO2):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        self.catalog([])

    def put(self, path, data, *, timestamp=DLL_TIME):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        os.utime(path, (timestamp, timestamp))
        return path

    def dll(self, mod, filename="probe.dll", **kwargs):
        return self.put(self.mo2 / "mods" / mod / "SKSE" / "Plugins" / filename,
                        pe_dll(**kwargs))

    def plugin(self, mod, filename, **kwargs):
        return self.put(self.mo2 / "mods" / mod / filename, tes4(**kwargs))

    def profile(self, lines, active=(), inactive=(), order=None):
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "\n".join(lines) + "\n")
        modops.write_text(self.ctx.profile_dir / "plugins.txt",
                          "".join("*" + name + "\n" for name in active) +
                          "".join(name + "\n" for name in inactive))
        if order is None:
            order = (*active, *inactive)
        modops.write_text(self.ctx.profile_dir / "loadorder.txt", "\n".join(order) + "\n")

    def log(self, records, *, runtime=RUNTIME, timestamp=DLL_TIME + 100, header=True):
        text = ""
        if header:
            text = ("SKSE64 runtime: initialize (version = 2.3.1 "
                    f"{packed_runtime(runtime):08X} 01DA000000000000, os = 6.2 (9200))\n")
        for path, status in records:
            ending = ("loaded correctly (handle 1)" if status == "LOADED"
                      else "reported as incompatible during query")
            text += f"plugin {path} (00000001 CompatProbe 00010000) {ending}\n"
        return self.put(self.ini / "SKSE" / "skse64.log", text.encode("utf-8"),
                        timestamp=timestamp)

    def report(self, entries=None, **kwargs):
        kwargs.setdefault("write_reports", False)
        return modops_compat.compat(self.ctx, entries, **kwargs)

    def rows(self, report):
        return {row["name"]: row for row in report["mods"]}

    def artifact(self, row, kind):
        matches = [artifact for artifact in row["artifacts"] if artifact["kind"] == kind]
        self.assertEqual(1, len(matches), row)
        return matches[0]

    def tree(self):
        return {path.relative_to(self.base).as_posix(): path.read_bytes()
                for path in self.base.rglob("*") if path.is_file()}


class PluginVersionDataSmoke(CompatFixture, unittest.TestCase):
    def test_resolves_actual_export_instead_of_matching_unexported_bytes(self):
        dll = self.put(self.base / "actual.dll", pe_dll(
            runtimes=(OLD_RUNTIME,), decoy=version_data(runtimes=(RUNTIME,))))
        info = parse_skse_version(dll)
        self.assertEqual("HEADER_BAD", info["status"])
        self.assertFalse(info["compatible"])
        self.assertFalse(info["exact_runtime_match"])

    def test_exact_runtime_and_runtime_argument(self):
        dll = self.put(self.base / "exact.dll", pe_dll())
        info = parse_skse_version(dll, runtime=RUNTIME)
        self.assertEqual("HEADER_OK", info["status"])
        self.assertTrue(info["compatible"])
        self.assertTrue(info["exact_runtime_match"])
        self.assertEqual("CompatProbe", info["name"])
        old = parse_skse_version(dll, runtime=OLD_RUNTIME)
        self.assertEqual("HEADER_BAD", old["status"])
        self.assertFalse(old["compatible"])

    def test_address_library_v5_requires_layout_independence(self):
        for independence, extended, expected in ((5, 2, True), (1, 3, True),
                                                  (1, 2, False), (5, 0, False)):
            with self.subTest(independence=independence, extended=extended):
                dll = self.put(self.base / "portable.dll", pe_dll(
                    runtimes=(), independence=independence, independence_ex=extended))
                info = parse_skse_version(dll)
                self.assertEqual(expected, info["compatible"])
                self.assertEqual(expected, info["address_library_independent"])
                self.assertEqual("HEADER_OK" if expected else "HEADER_BAD", info["status"])

    def test_signature_independence_requires_layout_not_address_library(self):
        for independence, extended, expected in ((6, 0, True), (2, 1, True), (2, 0, False)):
            with self.subTest(independence=independence, extended=extended):
                dll = self.put(self.base / "signature.dll", pe_dll(
                    runtimes=(), independence=independence, independence_ex=extended))
                info = parse_skse_version(dll)
                self.assertEqual(expected, info["compatible"])
                self.assertFalse(info["address_library_independent"])
                self.assertEqual("HEADER_OK" if expected else "HEADER_BAD", info["status"])

    def test_runtime_array_stops_at_first_zero(self):
        dll = self.put(self.base / "terminated.dll", pe_dll(
            runtimes=(OLD_RUNTIME, 0, RUNTIME)))
        info = parse_skse_version(dll)
        self.assertFalse(info["compatible"])
        self.assertFalse(info["exact_runtime_match"])
        self.assertEqual("HEADER_BAD", info["status"])
        self.assertNotIn(f"0x{packed_runtime(RUNTIME):08X}", info["runtime_versions"])

    def test_legacy_query_export_is_not_declared_incompatible(self):
        dll = self.put(self.base / "legacy.dll", pe_dll(export="SKSEPlugin_Query"))
        info = parse_skse_version(dll)
        self.assertEqual("LEGACY_QUERY", info["status"])
        self.assertFalse(info["compatible"])

    def test_unexported_version_lookalike_is_unknown(self):
        dll = self.put(self.base / "no-version.dll", pe_dll(export="UnrelatedExport"))
        self.assertEqual("UNKNOWN", parse_skse_version(dll)["status"])

    def test_reads_file_version_from_real_pe_resource(self):
        dll = self.put(self.base / "versioned.dll", pe_dll(file_version=(4, 3, 2, 1)))
        self.assertEqual("4.3.2.1", modops_compat.dll_file_version(dll))


class DllEvidenceSmoke(CompatFixture, unittest.TestCase):
    def test_no_version_data_helper_never_disables_its_mod(self):
        helper = self.dll("Crash Logger", "msdia140.dll", export="DiaGetClassObject")
        plugin = self.dll("Crash Logger", "CrashLogger.dll")
        self.profile(["+Crash Logger"])
        log = self.log([(plugin.name, "LOADED")])
        with log.open("a", encoding="utf-8") as stream:
            stream.write(f"plugin {helper.name} (00000000  00000000) no version data 0 (handle 0)\n")
        os.utime(log, (DLL_TIME + 100, DLL_TIME + 100))
        snapshot = mock.Mock()
        report = self.report([self.entry("Crash Logger")], fix=True, snapshot_fn=snapshot)
        scanned = skse_scan(self.ctx, fix=True, snapshot_fn=snapshot)
        row = self.rows(report)["Crash Logger"]
        self.assertIn(row["verdict"], ("FITS", "FITS_UNVERIFIED"))
        self.assertEqual("NON_PLUGIN", next(a["status"] for a in row["artifacts"]
                                            if a.get("dll") == helper.name))
        self.assertEqual([], report["would_disable"])
        self.assertEqual([], scanned["would_disable"])
        self.assertEqual([], report["disabled"])
        self.assertEqual([], scanned["disabled"])
        snapshot.assert_not_called()

    def test_real_rejection_is_not_hidden_by_no_version_data(self):
        helper = self.dll("Broken", "helper.dll", export="OtherExport")
        plugin = self.dll("Broken", "plugin.dll")
        self.profile(["+Broken"])
        log = self.log([(plugin.name, "REJECTED")])
        with log.open("a", encoding="utf-8") as stream:
            stream.write(f"plugin {helper.name} (00000000  00000000) no version data 0 (handle 0)\n")
        os.utime(log, (DLL_TIME + 100, DLL_TIME + 100))
        self.assertEqual(["Broken"], skse_scan(self.ctx)["would_disable"])
        report = self.report([self.entry("Broken")])
        self.assertEqual("DOES_NOT_FIT", self.rows(report)["Broken"]["verdict"])
        self.assertEqual(["Broken"], report["would_disable"])

    def test_query_plugin_and_helper_with_other_rejection_remain_rejected(self):
        query = self.dll("Legacy", "legacy.dll", export="SKSEPlugin_Query")
        helper = self.dll("Rejected", "other.dll", export="OtherExport")
        self.profile(["+Legacy", "+Rejected"])
        log = self.log([(helper.name, "REJECTED")])
        with log.open("a", encoding="utf-8") as stream:
            for dll in (query, helper):
                stream.write(f"plugin {dll.name} (00000000  00000000) no version data 0 (handle 0)\n")
        os.utime(log, (DLL_TIME + 100, DLL_TIME + 100))
        report = self.report([self.entry("Legacy"), self.entry("Rejected")])
        self.assertEqual({"Legacy", "Rejected"}, set(report["would_disable"]))
        self.assertEqual({"Legacy", "Rejected"}, set(skse_scan(self.ctx)["would_disable"]))

    def test_loaded_log_is_stronger_than_bad_header(self):
        dll = self.dll("Loaded", runtimes=(OLD_RUNTIME,))
        self.profile(["+Loaded"])
        self.log([(dll.name, "LOADED")])
        row = self.rows(self.report([self.entry("Loaded")]))["Loaded"]
        artifact = self.artifact(row, "skse_dll")
        self.assertEqual("FITS", row["verdict"])
        self.assertEqual("LOADED", artifact["status"])
        self.assertTrue(artifact["effective"])
        self.assertEqual("HEADER_BAD", artifact["header"]["status"])
        self.assertFalse((self.ctx.profile_dir / "modops-skse-proven.json").exists())

    def test_rejected_log_is_stronger_than_good_header(self):
        dll = self.dll("Rejected")
        self.profile(["+Rejected"])
        self.log([(dll.name, "REJECTED")])
        row = self.rows(self.report([self.entry("Rejected")]))["Rejected"]
        artifact = self.artifact(row, "skse_dll")
        self.assertEqual("DOES_NOT_FIT", row["verdict"])
        self.assertEqual("REJECTED", artifact["status"])
        self.assertEqual("HEADER_OK", artifact["header"]["status"])

    def test_log_must_be_strictly_newer_than_dll_for_both_outcomes(self):
        dll = self.dll("Timed")
        self.profile(["+Timed"])
        for status in ("LOADED", "REJECTED"):
            for delta in (-100, 0, 100):
                with self.subTest(status=status, delta=delta):
                    self.log([(dll.name, status)], timestamp=DLL_TIME + delta)
                    record = modops_compat.inspect_dlls(self.ctx)["dlls"][0]
                    self.assertEqual(status if delta > 0 else "HEADER_OK", record["status"])
                    self.assertEqual("HEADER_OK", record["header"]["status"])

    def test_log_must_postdate_both_dll_and_install_receipt(self):
        dll = self.dll("Updated")
        receipt = self.mo2 / "mods" / "Updated" / ".modops-install.json"
        self.put(receipt, b"{}", timestamp=DLL_TIME - 1000)
        self.profile(["+Updated"])
        self.log([(dll.name, "LOADED")], timestamp=DLL_TIME - 100)
        self.assertEqual("HEADER_OK", modops_compat.inspect_dlls(self.ctx)["dlls"][0]["status"])
        self.put(receipt, b"{}", timestamp=DLL_TIME + 1000)
        for log_time, expected in ((DLL_TIME + 100, "HEADER_OK"),
                                   (DLL_TIME + 1000, "HEADER_OK"),
                                   (DLL_TIME + 1001, "LOADED")):
            with self.subTest(log_time=log_time):
                self.log([(dll.name, "LOADED")], timestamp=log_time)
                self.assertEqual(expected, modops_compat.inspect_dlls(self.ctx)["dlls"][0]["status"])

    def test_preupdate_rejection_never_quarantines_replacement_dll(self):
        dll = self.dll("Updated")
        self.put(self.mo2 / "mods" / "Updated" / ".modops-install.json",
                 b'{"version":"1.1"}', timestamp=DLL_TIME + 1000)
        self.profile(["+Updated"])
        self.log([(dll.name, "REJECTED")], timestamp=DLL_TIME + 100)
        before = (self.ctx.profile_dir / "modlist.txt").read_bytes()
        snapshot = mock.Mock()
        report = self.report([self.entry("Updated")], fix=True, snapshot_fn=snapshot)
        scanned = skse_scan(self.ctx, fix=True, snapshot_fn=snapshot)
        self.assertEqual("FITS_UNVERIFIED", self.rows(report)["Updated"]["verdict"])
        self.assertEqual("HEADER_OK", scanned["dlls"][0]["status"])
        self.assertEqual([], report["disabled"])
        self.assertEqual([], scanned["disabled"])
        snapshot.assert_not_called()
        self.assertEqual(before, (self.ctx.profile_dir / "modlist.txt").read_bytes())
        self.assertFalse((self.ctx.profile_dir / "modops-quarantine.json").exists())
        self.log([(dll.name, "REJECTED")], timestamp=DLL_TIME + 2000)
        self.assertEqual(["Updated"], skse_scan(self.ctx)["would_disable"])

    def test_overwrite_and_game_dll_creation_invalidates_old_load_or_rejection(self):
        self.profile([])
        for root, filename in ((self.mo2 / "overwrite", "overwrite.dll"),
                               (self.game / "Data", "game.dll")):
            dll = self.put(root / "SKSE" / "Plugins" / filename, pe_dll())
            observed = dll.stat()
            reference = max(observed.st_mtime, observed.st_ctime, getattr(observed, "st_birthtime", 0))
            for status in ("LOADED", "REJECTED"):
                for when, expected in ((DLL_TIME + 100, "HEADER_OK"), (reference + 1, status)):
                    with self.subTest(provider=str(root), status=status, when=when):
                        self.log([(str(dll), status)], timestamp=when)
                        record = next(r for r in modops_compat.inspect_dlls(self.ctx)["dlls"] if r["path"] == str(dll))
                        self.assertEqual(expected, record["status"])

    def test_wrong_or_unidentified_runtime_log_cannot_prove_load_or_rejection(self):
        dll = self.dll("Runtime")
        self.profile(["+Runtime"])
        for status in ("LOADED", "REJECTED"):
            for header in (True, False):
                with self.subTest(status=status, header=header):
                    self.log([(dll.name, status)], runtime=OLD_RUNTIME, header=header)
                    self.assertEqual("HEADER_OK", modops_compat.inspect_dlls(self.ctx)["dlls"][0]["status"])

    def test_changed_runtime_uses_runtime_version_marker(self):
        modops.write_text(self.game / "runtime.version", "1.6.1170\n")
        dll = self.dll("Old Runtime", runtimes=(OLD_RUNTIME,))
        self.profile(["+Old Runtime"])
        self.log([(dll.name, "LOADED")], runtime=OLD_RUNTIME)
        report = modops_compat.inspect_dlls(self.ctx)
        self.assertEqual("1.6.1170", report["runtime"])
        self.assertEqual("LOADED", report["dlls"][0]["status"])
        self.assertTrue(report["dlls"][0]["header"]["exact_runtime_match"])

    def test_log_full_paths_and_dll_names_with_spaces(self):
        dll = self.dll("Mod With Spaces", "Plugin With Spaces.dll")
        self.profile(["+Mod With Spaces"])
        for path in (str(dll), str(dll).replace("/", "\\"), f'"{dll}"'):
            with self.subTest(path=path):
                self.log([(path, "LOADED")])
                record = modops_compat.inspect_dlls(self.ctx)["dlls"][0]
                self.assertEqual("LOADED", record["status"])
                self.assertEqual(dll.name, record["dll"])

    def test_first_enabled_mod_wins_and_only_winner_receives_log_evidence(self):
        self.dll("First Winner", "Shared.dll", runtimes=(OLD_RUNTIME,))
        self.dll("Second Loser", "shared.dll")
        self.profile(["# highest priority first", "+First Winner", "+Second Loser"])
        self.log([("Shared.dll", "LOADED")])
        report = modops_compat.inspect_dlls(self.ctx)
        records = {record["mod"]: record for record in report["dlls"]}
        self.assertTrue(records["First Winner"]["effective"])
        self.assertEqual("LOADED", records["First Winner"]["status"])
        self.assertFalse(records["Second Loser"]["effective"])
        self.assertNotIn(records["Second Loser"]["status"], ("LOADED", "REJECTED"))
        self.assertTrue(report["duplicates"])
        text = json.dumps(report["duplicates"])
        self.assertIn("First Winner", text)
        self.assertIn("Second Loser", text)

    def test_declared_update_dll_override_not_reported_as_duplicate(self):
        winner = self.dll("IED Update", "ImmersiveEquipmentDisplays.dll",
                          file_version=(1, 7, 4, 1))
        self.dll("IED Base", "ImmersiveEquipmentDisplays.dll",
                 runtimes=(OLD_RUNTIME,), file_version=(1, 7, 4, 0))
        self.profile(["+IED Update", "+IED Base"])
        self.log([(str(winner), "LOADED")])
        update = self.entry("IED Update", dependencies=["IED Base"])
        base = self.entry("IED Base")
        report = self.report([update, base])
        self.assertEqual([], report["duplicates"])
        self.assertEqual(1, len(report["intentional_dll_overrides"]))
        self.assertEqual("IED Update",
                         report["intentional_dll_overrides"][0]["winner"])
        self.assertEqual(["IED Update", "IED Base"],
                         report["intentional_dll_overrides"][0]["providers"])
        self.assertEqual("1.7.4.1",
                         report["intentional_dll_overrides"][0]["winner_file_version"])
        self.assertIn("[compat] intentional_dll_overrides: ImmersiveEquipmentDisplays.dll",
                      modops_compat.summary(report))
        without = self.report([self.entry("IED Update"), base])
        self.assertEqual(1, len(without["duplicates"]))
        self.assertEqual([], without["intentional_dll_overrides"])
        self.assertEqual("LOADED",
                         next(a for a in report["mods"][0]["artifacts"]
                              if a["kind"] == "skse_dll")["status"])

    def test_declared_dll_override_requires_loaded_and_newer_fixed_version(self):
        name = "ImmersiveEquipmentDisplays.dll"
        winner = self.dll("IED Update", name, file_version=(1, 7, 3, 0))
        self.dll("IED Base", name, file_version=(1, 7, 4, 0))
        self.profile(["+IED Update", "+IED Base"])
        rows = [self.entry("IED Update", dependencies=["IED Base"]),
                self.entry("IED Base")]
        self.log([(str(winner), "LOADED")])
        outdated = self.report(rows)
        self.assertEqual(1, len(outdated["duplicates"]))
        self.assertEqual([], outdated["intentional_dll_overrides"])
        # A current binary without runtime LOADED evidence also stays flagged.
        self.dll("IED Update", name, file_version=(1, 7, 5, 0))
        self.log([])
        unproven = self.report(rows)
        self.assertEqual(1, len(unproven["duplicates"]))
        self.assertEqual([], unproven["intentional_dll_overrides"])
        self.log([(str(winner), "LOADED")])
        accepted = self.report(rows)
        self.assertEqual([], accepted["duplicates"])
        self.assertEqual(1, len(accepted["intentional_dll_overrides"]))
        # No VS_FIXEDFILEINFO for a loser means no grounded ordering claim.
        self.dll("IED Base", name)
        unknown = self.report(rows)
        self.assertEqual(1, len(unknown["duplicates"]))
        self.assertEqual([], unknown["intentional_dll_overrides"])

    def test_physical_loser_path_rejection_never_poisoned_winner(self):
        self.dll("Winner", "shared.dll")
        loser = self.dll("Loser", "shared.dll")
        self.profile(["+Winner", "+Loser"])
        self.log([(str(loser), "REJECTED")])
        report = modops_compat.inspect_dlls(self.ctx)
        records = {record["mod"]: record for record in report["dlls"]}
        self.assertEqual("HEADER_OK", records["Winner"]["status"])
        self.assertFalse(records["Loser"]["effective"])
        self.assertNotIn(records["Loser"]["status"], ("LOADED", "REJECTED"))
        snapshot = mock.Mock()
        fixed = self.report([self.entry("Winner"), self.entry("Loser")],
                            fix=True, snapshot_fn=snapshot)
        self.assertEqual([], fixed["disabled"])
        snapshot.assert_not_called()

    def test_overwrite_then_first_enabled_mod_then_game_data_resolves_winner(self):
        relative = Path("SKSE") / "Plugins" / "shared.dll"
        game = self.put(self.game / "Data" / relative, pe_dll())
        mod = self.dll("Provider", "shared.dll")
        overwrite = self.put(self.mo2 / "overwrite" / relative, pe_dll())
        self.profile(["+Provider"])
        for expected, remove in ((overwrite, None), (mod, overwrite), (game, mod)):
            with self.subTest(expected=str(expected)):
                if remove is not None:
                    remove.unlink()
                observed = expected.stat()
                self.log([(str(self.game / "Data" / relative), "LOADED")],
                         timestamp=max(observed.st_mtime, observed.st_ctime,
                                       getattr(observed, "st_birthtime", 0)) + 1)
                records = modops_compat.inspect_dlls(self.ctx)["dlls"]
                effective = [record for record in records if record["effective"]]
                self.assertEqual(1, len(effective))
                self.assertEqual(expected.resolve(), Path(effective[0]["path"]).resolve())
                self.assertEqual("LOADED", effective[0]["status"])

    def test_proven_cache_is_neither_read_as_evidence_nor_rewritten(self):
        dll = self.dll("Unproven", runtimes=(OLD_RUNTIME,))
        self.profile(["+Unproven"])
        cache = self.ctx.profile_dir / "modops-skse-proven.json"
        modops.write_json(cache, {dll.name: modops.sha256(dll)})
        before = cache.read_bytes()
        report = modops_compat.inspect_dlls(self.ctx)
        self.assertEqual("HEADER_BAD", report["dlls"][0]["status"])
        self.assertEqual(before, cache.read_bytes())
        self.assertEqual("DOES_NOT_FIT", self.rows(self.report([self.entry("Unproven")]))[
            "Unproven"]["verdict"])

    def test_unavailable_runtime_cannot_reuse_matching_old_log_evidence(self):
        dll = self.dll("Unknown Runtime")
        self.profile(["+Unknown Runtime"])
        self.log([(dll.name, "LOADED")])
        modops.write_text(self.game / "runtime.version", "unknown\n")
        record = modops_compat.inspect_dlls(self.ctx)["dlls"][0]
        self.assertEqual("UNKNOWN", record["status"])
        self.assertIsNone(record["header"]["compatible"])


class PluginCompatibilitySmoke(CompatFixture, unittest.TestCase):
    def test_plugin_bad_is_fatal_launch_blocker_not_auto_disabled(self):
        plugin = self.plugin("Bad Light Tax", "BadLight.esp", light=True,
                             records=(0x023F02,))
        self.profile(["+Bad Light Tax"], active=["BadLight.esp"])
        row = self.entry("Bad Light Tax", plugins=["BadLight.esp"])
        snapshot = mock.Mock()
        report = self.report([row], fix=True, snapshot_fn=snapshot)
        artifact = self.artifact(self.rows(report)["Bad Light Tax"], "plugin")
        self.assertEqual("PLUGIN_BAD", artifact["status"])
        self.assertIn("ESL new FormIDs", artifact["reason"])
        self.assertEqual([], report["would_disable"])
        self.assertEqual([], report["disabled"])
        snapshot.assert_not_called()
        self.assertEqual(1, len(report["launch_blockers"]))
        self.assertEqual("BadLight.esp", report["launch_blockers"][0]["plugin"])
        with self.assertRaisesRegex(modops.ModopsError, "PLUGIN_BAD.*BadLight"):
            modops.require_compatible_plugins(report)
        plugin.write_bytes(tes4(light=False, records=(0x023F02,)))
        repaired = self.report([row])
        self.assertEqual("PLUGIN_OK",
                         self.artifact(self.rows(repaired)["Bad Light Tax"],
                                       "plugin")["status"])
        self.assertEqual([], repaired["launch_blockers"])
        self.assertTrue(modops.require_compatible_plugins(repaired))


    def test_implicit_base_and_installed_creation_masters_precede_profile_plugins(self):
        creation = "ccTest-Creation.esl"
        masters = (*modops.BASE_MASTERS, creation)
        for name in masters:
            self.put(self.game / "Data" / name, tes4())
        modops.write_text(self.game / "Skyrim.ccc", creation + "\nAbsentCreation.esl\n")
        self.plugin("Child", "Child.esp", masters=masters)
        self.profile(["+Child"], active=("Child.esp",), order=("Child.esp",))
        before = (self.ctx.profile_dir / "plugins.txt").read_bytes()
        snapshot = mock.Mock()
        report = self.report([self.entry("Child")], fix=True, snapshot_fn=snapshot)
        row = self.rows(report)["Child"]
        self.assertEqual("FITS", row["verdict"])
        self.assertEqual([], self.artifact(row, "plugin")["missing_masters"])
        self.assertEqual([], self.artifact(row, "plugin")["late_masters"])
        self.assertEqual([], report["disabled"])
        self.assertEqual(before, (self.ctx.profile_dir / "plugins.txt").read_bytes())
        snapshot.assert_not_called()

    def test_implicit_master_still_needs_a_file_and_creation_requires_game_data(self):
        self.plugin("Only Mod", "OnlyMod.esm")
        self.plugin("Child", "Child.esp", masters=("Skyrim.esm", "OnlyMod.esm"))
        modops.write_text(self.game / "Skyrim.ccc", "OnlyMod.esm\n")
        self.profile(["+Child", "+Only Mod"], active=("Child.esp",))
        report = self.report([self.entry("Child"), self.entry("Only Mod")])
        row = self.rows(report)["Child"]
        self.assertEqual("DOES_NOT_FIT", row["verdict"])
        self.assertEqual(["Skyrim.esm", "OnlyMod.esm"], self.artifact(row, "plugin")["missing_masters"])

    def test_missing_master_is_explicit_and_does_not_modify_report_only_profile(self):
        self.plugin("Missing", "Child.esp", masters=("Lost.esm",))
        self.profile(["+Missing"], active=("Child.esp",))
        before = self.tree()
        row = self.rows(self.report([self.entry("Missing")]))["Missing"]
        artifact = self.artifact(row, "plugin")
        self.assertEqual("DOES_NOT_FIT", row["verdict"])
        self.assertEqual(["Lost.esm"], artifact["missing_masters"])
        self.assertTrue(artifact["active"])
        self.assertTrue(artifact["effective"])
        self.assertEqual(before, self.tree())

    def test_loadorder_file_not_plugins_listing_defines_late_masters(self):
        self.plugin("Master", "Master.esm")
        self.plugin("Child", "Child.esp", masters=("Master.esm",))
        self.profile(["+Child", "+Master"], active=("Master.esm", "Child.esp"),
                     order=("Child.esp", "Master.esm"))
        entries = [self.entry("Master"), self.entry("Child")]
        row = self.rows(self.report(entries))["Child"]
        artifact = self.artifact(row, "plugin")
        self.assertEqual("DOES_NOT_FIT", row["verdict"])
        self.assertEqual([], artifact["missing_masters"])
        self.assertEqual(["Master.esm"], artifact["late_masters"])
        modops.write_text(self.ctx.profile_dir / "loadorder.txt", "Master.esm\nChild.esp\n")
        corrected = self.rows(self.report(entries))["Child"]
        self.assertEqual("FITS", corrected["verdict"])
        self.assertEqual([], self.artifact(corrected, "plugin")["late_masters"])

    def test_installed_but_inactive_master_is_not_available(self):
        self.plugin("Master", "Master.esm")
        self.plugin("Child", "Child.esp", masters=("Master.esm",))
        self.profile(["+Child", "+Master"], active=("Child.esp",), inactive=("Master.esm",),
                     order=("Master.esm", "Child.esp"))
        row = self.rows(self.report([self.entry("Master"), self.entry("Child")]))["Child"]
        self.assertEqual("DOES_NOT_FIT", row["verdict"])
        self.assertIn("Master.esm", self.artifact(row, "plugin")["missing_masters"])

    def test_shadowed_plugin_missing_master_does_not_disable_either_provider(self):
        self.plugin("Winner", "Shared.esp")
        self.plugin("Loser", "Shared.esp", masters=("Absent.esm",))
        self.profile(["+Winner", "+Loser"], active=("Shared.esp",))
        snapshot = mock.Mock()
        report = self.report([self.entry("Winner"), self.entry("Loser")],
                             fix=True, snapshot_fn=snapshot)
        rows = self.rows(report)
        self.assertEqual("FITS", rows["Winner"]["verdict"])
        self.assertTrue(self.artifact(rows["Winner"], "plugin")["effective"])
        self.assertFalse(self.artifact(rows["Loser"], "plugin")["effective"])
        self.assertEqual([], report["disabled"])
        snapshot.assert_not_called()

    def test_float32_hedr_1_71_is_supported_by_runtime_1_7_104(self):
        self.plugin("Modern", "Modern.esp", version=1.71)
        self.profile(["+Modern"], active=("Modern.esp",))
        self.assertGreater(struct.unpack("<f", struct.pack("<f", 1.71))[0], 1.71)
        report = self.report([self.entry("Modern")])
        self.assertEqual("1.7.104", report["runtime"])
        self.assertEqual("FITS", self.rows(report)["Modern"]["verdict"])

    def test_light_new_record_ids_use_expanded_1_71_range_but_not_full_range(self):
        for formid, expected in ((1, "FITS"), (0x7FF, "FITS"), (0x800, "FITS"),
                                 (0xFFF, "FITS"), (0x1000, "DOES_NOT_FIT")):
            with self.subTest(formid=hex(formid)):
                self.plugin("Light", "Light.esp", light=True, records=(formid,))
                self.profile(["+Light"], active=("Light.esp",))
                self.assertEqual(expected, self.rows(self.report([self.entry("Light")]))[
                    "Light"]["verdict"])

    def test_light_record_limit_does_not_count_master_overrides_as_new_records(self):
        self.plugin("Master", "Master.esm", records=range(0x1000, 0x1000 + 4097))
        self.plugin("Light", "Light.esp", masters=("Master.esm",), light=True,
                    records=(*range(0x1000, 0x1000 + 4097), 0x01000800))
        self.profile(["+Light", "+Master"], active=("Master.esm", "Light.esp"))
        report = self.report([self.entry("Master"), self.entry("Light")])
        self.assertEqual("FITS", self.rows(report)["Light"]["verdict"])

    def test_light_1_71_allows_exactly_4096_new_ids_when_master_index_is_nonzero(self):
        self.plugin("Master", "Master.esm")
        self.plugin("Boundary", "Boundary.esp", masters=("Master.esm",), light=True,
                    records=range(0x01000000, 0x01001000))
        self.profile(["+Boundary", "+Master"], active=("Master.esm", "Boundary.esp"))
        row = self.rows(self.report([self.entry("Master"), self.entry("Boundary")]))["Boundary"]
        self.assertEqual("FITS", row["verdict"])
        self.assertEqual(4096, self.artifact(row, "plugin")["esl_new_records"])

    def test_old_hedr_light_plugin_keeps_0x800_lower_bound_on_new_runtime(self):
        for formid, expected in ((0x7FF, "DOES_NOT_FIT"), (0x800, "FITS")):
            with self.subTest(formid=hex(formid)):
                self.plugin("Old Header", "OldHeader.esp", version=1.70, light=True,
                            records=(formid,))
                self.profile(["+Old Header"], active=("OldHeader.esp",))
                row = self.rows(self.report([self.entry("Old Header")]))["Old Header"]
                self.assertEqual(expected, row["verdict"])

    def test_light_plugin_cannot_define_more_than_4096_new_records(self):
        self.plugin("Too Many", "TooMany.esp", light=True, records=range(1, 4098))
        self.profile(["+Too Many"], active=("TooMany.esp",))
        self.assertEqual("DOES_NOT_FIT", self.rows(self.report([self.entry("Too Many")]))[
            "Too Many"]["verdict"])

    def test_nonlight_plugin_is_not_subject_to_light_formid_limit(self):
        self.plugin("Full", "Full.esp", records=(0x1000, 0x100000))
        self.profile(["+Full"], active=("Full.esp",))
        self.assertEqual("FITS", self.rows(self.report([self.entry("Full")]))["Full"]["verdict"])


class CompatReportSmoke(CompatFixture, unittest.TestCase):
    def test_raw_catalogue_keeps_incompatible_absent_disabled_and_extra_providers(self):
        entries = [self.entry("Wrong Runtime", supported_runtimes=["1.6.1170"]),
                   self.entry("Absent"), self.entry("Profile Disabled"),
                   self.entry("Textures", kind="nexus", priority=17, version="2.0")]
        for name in ("Wrong Runtime", "Profile Disabled", "Textures", "Extra Provider"):
            self.put(self.mo2 / "mods" / name / "textures" / "asset.dds", b"DDS fixture")
        self.catalog(entries)
        self.profile(["+Wrong Runtime", "-Profile Disabled", "+Textures", "+Extra Provider"])
        report = self.report()
        rows = self.rows(report)
        self.assertEqual({entry["name"] for entry in entries} | {"Extra Provider"}, set(rows))
        self.assertFalse(rows["Profile Disabled"]["enabled"])
        self.assertTrue(rows["Extra Provider"]["enabled"])
        self.assertEqual("nexus", rows["Textures"]["source_kind"])
        self.assertEqual(2, rows["Textures"]["priority"])
        self.assertEqual("2.0", rows["Textures"]["catalogue_version"])
        self.assertEqual("modops.compat.v1", report["schema"])

    def test_meta_and_receipt_versions_each_contribute_drift_evidence(self):
        for meta_version, receipt_version, drift in (("2.0", "2.0", False),
                                                     ("1.0", "2.0", True),
                                                     ("2.0", "1.0", True)):
            with self.subTest(meta=meta_version, receipt=receipt_version):
                root = self.mo2 / "mods" / "Versioned"
                self.put(root / "textures" / "asset.dds", b"DDS fixture")
                modops.write_text(root / "meta.ini", f"[General]\nversion={meta_version}\n")
                modops.write_json(root / ".modops-install.json", {"version": receipt_version})
                self.profile(["+Versioned"])
                row = self.rows(self.report([self.entry("Versioned", version="2.0")]))["Versioned"]
                self.assertEqual(drift, bool(row["version_drift"]))
                evidence = json.dumps(row["installed_versions"])
                self.assertIn(meta_version, evidence)
                self.assertIn(receipt_version, evidence)
                self.assertNotEqual("DOES_NOT_FIT", row["verdict"])

    def test_dll_fixed_file_version_compares_catalogue_file_version_not_only_mod_version(self):
        dll = self.dll("Versioned DLL", file_version=(4, 3, 2, 1))
        root = self.mo2 / "mods" / "Versioned DLL"
        modops.write_text(root / "meta.ini", "[General]\nversion=4.3.2.1\n")
        modops.write_json(root / ".modops-install.json", {"version": "4.3.2.1"})
        self.profile(["+Versioned DLL"])
        self.log([(dll.name, "LOADED")], timestamp=(root / ".modops-install.json").stat().st_mtime + 1)
        matching = self.entry("Versioned DLL", version="4.3.2.1", file_version="4.3.2.1")
        row = self.rows(self.report([matching]))["Versioned DLL"]
        self.assertEqual("4.3.2.1", self.artifact(row, "skse_dll")["file_version"])
        self.assertEqual("4.3.2.1", row["catalogue_file_version"])
        self.assertFalse(row["version_drift"])
        stale = dict(matching, file_version="4.3.2.0")
        row = self.rows(self.report([stale]))["Versioned DLL"]
        self.assertTrue(row["version_drift"])
        self.assertEqual("FITS", row["verdict"])
        self.assertTrue(any(item["version"] == "4.3.2.1" and "VS_FIXEDFILEINFO" in item["source"]
                            for item in row["version_drift"]))
        different_package = dict(matching, version="2.0")
        row = self.rows(self.report([different_package]))["Versioned DLL"]
        self.assertTrue(row["version_drift"])
        self.assertEqual("FITS", row["verdict"])

    def test_runtime_specific_address_library_artifact_is_reported(self):
        library = self.put(self.mo2 / "mods" / "Address Library" / "SKSE" / "Plugins" /
                           "versionlib-1-7-104-0.bin", b"synthetic address library")
        self.profile(["+Address Library"])
        row = self.rows(self.report([self.entry("Address Library")]))["Address Library"]
        artifact = self.artifact(row, "address_library")
        self.assertEqual(library.resolve(), Path(artifact["path"]).resolve())
        self.assertEqual("FITS", row["verdict"])

    def test_wrong_runtime_address_library_is_not_quarantined(self):
        self.put(self.mo2 / "mods" / "Address Library" / "SKSE" / "Plugins" /
                 "versionlib-1-6-1170-0.bin", b"old runtime address library")
        self.profile(["+Address Library"])
        snapshot = mock.Mock()
        report = self.report([self.entry("Address Library")], fix=True, snapshot_fn=snapshot)
        row = self.rows(report)["Address Library"]
        self.assertEqual("DOES_NOT_FIT", row["verdict"])
        self.assertEqual("MISSING", self.artifact(row, "address_library")["status"])
        self.assertEqual([], report["disabled"])
        snapshot.assert_not_called()

    def test_report_writes_only_json_and_markdown_without_profile_or_payload_changes(self):
        self.dll("Unverified")
        self.catalog([self.entry("Unverified")])
        self.profile(["+Unverified"])
        before = self.tree()
        with mock.patch.object(modops, "snapshot") as snapshot:
            report = modops_compat.compat(self.ctx)
        snapshot.assert_not_called()
        json_path = self.ctx.profile_dir / "modops-compat.json"
        markdown_path = self.ctx.profile_dir / "modops-compat.md"
        self.assertEqual(report, json.loads(json_path.read_text(encoding="utf-8")))
        markdown = markdown_path.read_text(encoding="utf-8")
        self.assertIn("Unverified", markdown)
        self.assertIn("FITS_UNVERIFIED", markdown)
        self.assertIn("1.7.104", markdown)
        after = self.tree()
        for path in (json_path, markdown_path):
            after.pop(path.relative_to(self.base).as_posix())
        self.assertEqual(before, after)
        summary = modops_compat.summary(report)
        self.assertIsInstance(summary, str)
        self.assertIn("FITS_UNVERIFIED", summary)

    def test_cli_compat_defaults_to_report_only_and_does_not_launch_any_process(self):
        self.dll("CLI Probe", runtimes=(OLD_RUNTIME,))
        self.catalog([self.entry("CLI Probe")])
        self.profile(["+CLI Probe"])
        modlist = (self.ctx.profile_dir / "modlist.txt").read_bytes()
        args = ["compat", "--profile", self.ctx.profile, "--catalog", str(self.ctx.catalogue),
                "--mo2", str(self.mo2), "--game-root", str(self.game),
                "--ini-dir", str(self.ini), "--backup-dir", str(self.ctx.backup),
                "--tools-dir", str(self.ctx.tools), "--downloads", str(self.ctx.downloads)]
        with contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(modops, "snapshot") as snapshot, \
                mock.patch("subprocess.Popen", side_effect=AssertionError("report mode launched a process")), \
                mock.patch("subprocess.run", side_effect=AssertionError("report mode launched a process")):
            self.assertEqual(0, modops.main(args))
        snapshot.assert_not_called()
        self.assertEqual(modlist, (self.ctx.profile_dir / "modlist.txt").read_bytes())
        self.assertTrue((self.ctx.profile_dir / "modops-compat.json").is_file())
        self.assertTrue((self.ctx.profile_dir / "modops-compat.md").is_file())


class CompatFixSmoke(CompatFixture, unittest.TestCase):
    def test_fix_snapshots_and_isolates_only_effective_rejection_and_missing_master(self):
        rejected = self.dll("Rejected", "reject.dll")
        loaded = self.dll("Loaded", "loaded.dll", runtimes=(OLD_RUNTIME,))
        self.dll("Header Bad", "header.dll", runtimes=(OLD_RUNTIME,))
        self.dll("Duplicate Winner", "shared.dll")
        self.dll("Duplicate Loser", "shared.dll")
        self.plugin("Rejected", "Rejected.esp")
        self.plugin("Missing Master", "Missing.esp", masters=("Absent.esm",))
        self.plugin("Late Master", "Late.esp", masters=("Base.esm",))
        self.plugin("Base", "Base.esm")
        names = ("Rejected", "Missing Master", "Loaded", "Header Bad",
                 "Duplicate Winner", "Duplicate Loser", "Late Master", "Base")
        entries = [self.entry(name) for name in names]
        self.catalog(entries)
        self.profile(["+" + name for name in names],
                     active=("Rejected.esp", "Missing.esp", "Late.esp", "Base.esm"))
        self.log([(rejected.name, "REJECTED"), (loaded.name, "LOADED")])
        before = (self.ctx.profile_dir / "modlist.txt").read_bytes()
        payloads = {path: path.read_bytes() for path in (self.mo2 / "mods").rglob("*")
                    if path.is_file()}
        snapshot_path = self.base / "compat-snapshot"

        def save_snapshot():
            self.assertEqual(before, (self.ctx.profile_dir / "modlist.txt").read_bytes())
            snapshot_path.mkdir()
            (snapshot_path / "modlist.txt").write_bytes(before)
            return snapshot_path

        snapshot = mock.Mock(side_effect=save_snapshot)
        report = self.report(fix=True, snapshot_fn=snapshot)
        snapshot.assert_called_once_with()
        self.assertEqual({"Rejected", "Missing Master"}, set(report["disabled"]))
        self.assertEqual(str(snapshot_path), report["snapshot"])
        self.assertEqual(before, (snapshot_path / "modlist.txt").read_bytes())
        lines = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
        for name in names:
            self.assertIn(("-" if name in report["disabled"] else "+") + name, lines)
        plugins = (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8").splitlines()
        self.assertIn("Rejected.esp", plugins)
        self.assertIn("Missing.esp", plugins)
        self.assertNotIn("*Rejected.esp", plugins)
        self.assertNotIn("*Missing.esp", plugins)
        self.assertIn("*Late.esp", plugins)
        quarantine = modops.load_json(self.ctx.profile_dir / "modops-quarantine.json")
        self.assertEqual({"Rejected", "Missing Master"}, set(quarantine))
        self.assertEqual(payloads, {path: path.read_bytes() for path in payloads})
        self.assertFalse((self.ctx.profile_dir / "modops-skse-proven.json").exists())
        again_snapshot = mock.Mock()
        again = self.report(fix=True, snapshot_fn=again_snapshot)
        self.assertEqual([], again["disabled"])
        again_snapshot.assert_not_called()

    def test_skse_scan_uses_same_evidence_and_never_isolates_header_or_duplicate_alone(self):
        rejected = self.dll("Rejected", "rejected.dll")
        self.dll("Header Bad", "old.dll", runtimes=(OLD_RUNTIME,))
        self.dll("Winner", "shared.dll")
        self.dll("Loser", "shared.dll")
        self.profile(["+Rejected", "+Header Bad", "+Winner", "+Loser"])
        self.log([(rejected.name, "REJECTED")])
        snapshot = mock.Mock(return_value=self.base / "skse-snapshot")
        report = skse_scan(self.ctx, fix=True, snapshot_fn=snapshot)
        self.assertEqual(["Rejected"], report["disabled"])
        self.assertEqual(["Rejected"], report["would_disable"])
        self.assertTrue(report["duplicates"])
        snapshot.assert_called_once_with()
        lines = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
        self.assertIn("-Rejected", lines)
        for name in ("Header Bad", "Winner", "Loser"):
            self.assertIn("+" + name, lines)
        self.assertFalse((self.ctx.profile_dir / "modops-skse-proven.json").exists())


class UnreadableProviderSmoke(CompatFixture, unittest.TestCase):
    def test_denied_scandir_continues_reports_and_never_isolates_unreadable_mod(self):
        good = self.dll("Readable", "good.dll")
        denied = self.dll("Denied", "denied.dll")
        root = self.mo2 / "mods" / "Denied"
        self.catalog([self.entry("Readable"), self.entry("Denied")])
        self.log([(good.name, "LOADED"), (denied.name, "REJECTED")])
        original_scan = os.scandir
        for blocked in (root, denied.parent):
            with self.subTest(path=str(blocked)):
                self.profile(["+Readable", "+Denied"])
                before = (self.ctx.profile_dir / "modlist.txt").read_bytes()

                def scan(path):
                    if Path(path) == blocked:
                        raise PermissionError(13, "fixture scandir denied", str(path))
                    return original_scan(path)

                snapshot = mock.Mock()
                with mock.patch("os.scandir", side_effect=scan):
                    report = self.report(fix=True, snapshot_fn=snapshot, write_reports=True)
                    scan_report = skse_scan(self.ctx, fix=True, snapshot_fn=snapshot)
                rows = self.rows(report)
                self.assertEqual("FITS", rows["Readable"]["verdict"])
                self.assertEqual("UNVERIFIED_UNREADABLE", rows["Denied"]["verdict"])
                artifact = next(a for a in rows["Denied"]["artifacts"] if a["status"] == "UNREADABLE")
                self.assertEqual(str(blocked), artifact["path"])
                self.assertIn("PermissionError", artifact["error"])
                self.assertEqual(1, report["counts"]["UNVERIFIED_UNREADABLE"])
                self.assertIn("UNVERIFIED_UNREADABLE=1", modops_compat.summary(report))
                self.assertEqual([], report["disabled"])
                self.assertEqual([], scan_report["disabled"])
                self.assertEqual("UNVERIFIED_UNREADABLE", scan_report["unreadable_mods"][0]["verdict"])
                self.assertEqual(before, (self.ctx.profile_dir / "modlist.txt").read_bytes())
                saved = modops.load_json(self.ctx.profile_dir / "modops-compat.json")
                self.assertEqual("UNVERIFIED_UNREADABLE", self.rows(saved)["Denied"]["verdict"])
                snapshot.assert_not_called()

    def test_denied_stat_on_directory_dll_plugin_and_metadata_is_not_missing(self):
        good = self.dll("Readable", "good.dll")
        denied = self.dll("Denied", "denied.dll")
        plugin = self.plugin("Denied", "Denied.esp")
        root = self.mo2 / "mods" / "Denied"
        receipt, meta = root / ".modops-install.json", root / "meta.ini"
        modops.write_json(receipt, {"version": "1.0"})
        modops.write_text(meta, "[General]\nversion=1.0\n")
        self.log([(good.name, "LOADED"), (denied.name, "REJECTED")])
        original_stat = os.stat
        for blocked in (root, denied.parent, denied, plugin, receipt, meta):
            with self.subTest(path=str(blocked)):
                self.profile(["+Readable", "+Denied"], active=("Denied.esp",))

                def denied_stat(path, *args, **kwargs):
                    if Path(path) == blocked:
                        raise PermissionError(13, "fixture stat denied", str(path))
                    return original_stat(path, *args, **kwargs)

                snapshot = mock.Mock()
                with mock.patch("os.stat", side_effect=denied_stat):
                    report = self.report([self.entry("Readable"), self.entry("Denied")],
                                         fix=True, snapshot_fn=snapshot)
                    scan_report = skse_scan(self.ctx, fix=True, snapshot_fn=snapshot)
                self.assertEqual("UNVERIFIED_UNREADABLE", self.rows(report)["Denied"]["verdict"])
                self.assertEqual("FITS", self.rows(report)["Readable"]["verdict"])
                self.assertTrue(any(e["path"] == str(blocked) and e["status"] == "UNREADABLE"
                                    for e in report["unreadable"]))
                self.assertEqual([], report["disabled"])
                self.assertEqual([], scan_report["disabled"])
                snapshot.assert_not_called()

    def test_unreadable_provider_does_not_prove_lower_winner_or_missing_master(self):
        self.dll("Denied", "shared.dll")
        self.dll("Lower", "shared.dll")
        self.plugin("Child", "Child.esp", masters=("Hidden.esm",))
        self.plugin("Denied", "Hidden.esm")
        self.profile(["+Child", "+Denied", "+Lower"], active=("Hidden.esm", "Child.esp"))
        self.log([("shared.dll", "REJECTED")])
        blocked = self.mo2 / "mods" / "Denied"
        original_scan = os.scandir

        def scan(path):
            if Path(path) == blocked:
                raise PermissionError(13, "fixture provider denied", str(path))
            return original_scan(path)

        snapshot = mock.Mock()
        with mock.patch("os.scandir", side_effect=scan):
            report = self.report([self.entry("Child"), self.entry("Denied"), self.entry("Lower")],
                                 fix=True, snapshot_fn=snapshot)
        rows = self.rows(report)
        child = self.artifact(rows["Child"], "plugin")
        self.assertEqual([], child["missing_masters"])
        self.assertEqual(["Hidden.esm"], child["unverified_masters"])
        self.assertEqual("FITS_UNVERIFIED", rows["Child"]["verdict"])
        lower = self.artifact(rows["Lower"], "skse_dll")
        self.assertEqual("UNKNOWN", lower["status"])
        self.assertFalse(lower["effective"])
        self.assertEqual("FITS_UNVERIFIED", rows["Lower"]["verdict"])
        self.assertEqual([], report["disabled"])
        snapshot.assert_not_called()

    def test_readable_rejection_can_be_isolated_without_walking_denied_provider(self):
        rejected = self.dll("Rejected", "rejected.dll")
        self.plugin("Denied", "Hidden.esp")
        self.profile(["+Rejected", "+Denied"], active=("Hidden.esp",))
        self.log([(rejected.name, "REJECTED")])
        blocked = self.mo2 / "mods" / "Denied"
        original_scan = os.scandir

        def scan(path):
            if Path(path) == blocked:
                raise PermissionError(13, "fixture provider denied", str(path))
            return original_scan(path)

        with mock.patch("os.scandir", side_effect=scan):
            report = self.report([self.entry("Rejected"), self.entry("Denied")],
                                 fix=True, snapshot_fn=lambda: self.base / "snapshot")
        self.assertEqual(["Rejected"], report["disabled"])
        self.assertIn("+Denied", (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8"))
        self.assertIn("*Hidden.esp", (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8"))
        self.assertEqual({"Rejected"}, set(modops.load_json(self.ctx.profile_dir / "modops-quarantine.json")))

    def test_denied_plugin_read_overrides_missing_master_and_rejected_dll(self):
        dll = self.dll("Denied", "denied.dll")
        plugin = self.plugin("Denied", "Denied.esp", masters=("Missing.esm",))
        self.profile(["+Denied"], active=("Denied.esp",))
        self.log([(dll.name, "REJECTED")])
        original_open = Path.open

        def denied_open(path, *args, **kwargs):
            if path == plugin:
                raise PermissionError(13, "fixture open denied", str(path))
            return original_open(path, *args, **kwargs)

        snapshot = mock.Mock()
        with mock.patch.object(Path, "open", denied_open):
            report = self.report([self.entry("Denied")], fix=True, snapshot_fn=snapshot)
        self.assertEqual("UNVERIFIED_UNREADABLE", self.rows(report)["Denied"]["verdict"])
        self.assertEqual("UNREADABLE", self.artifact(self.rows(report)["Denied"], "plugin")["status"])
        self.assertEqual([], report["disabled"])
        snapshot.assert_not_called()


class GoCompatReportSmoke(FakeMO2, unittest.TestCase):
    def test_compat_or_summary_failure_blocks_game_and_restores_snapshot(self):
        import modops_stability
        self.official_font_assets()
        archive = self.base / "fixture.zip"
        with zipfile.ZipFile(archive, "w") as stream:
            stream.writestr("Data/retained.txt", b"installed payload")
        row = self.entry("Kept", kind="https", archive=archive.name,
                         url="https://example.org/fixture.zip", sha256=modops.sha256(archive))
        self.catalog([row])
        args = ["go", "--profile", "Smoke", "--mo2", str(self.mo2), "--game-root", str(self.game),
                "--ini-dir", str(self.ini), "--backup-dir", str(self.ctx.backup),
                "--tools-dir", str(self.ctx.tools), "--catalog", str(self.ctx.catalogue),
                "--wait-seconds", "0", "--no-world-qa"]
        failures = (("compat", IndexError("malformed plugin")),
                    ("summary", OSError("summary formatting failed")))
        for which, failure in failures:
            with self.subTest(which=which), contextlib.ExitStack() as stack:
                output = stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
                errors = stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
                stack.enter_context(mock.patch.object(modops, "download_verified", return_value=archive))
                stack.enter_context(mock.patch.object(modops, "ensure_7zip", return_value=self.base / "7za.exe"))
                stack.enter_context(mock.patch.object(modops, "repair_mod_acls"))
                restore = stack.enter_context(mock.patch.object(modops, "restore"))
                stage = stack.enter_context(mock.patch.object(modops, "run_one_game_stage", return_value=0))
                if which == "compat":
                    stack.enter_context(mock.patch.object(
                        modops_compat, "compat", side_effect=failure))
                else:
                    stack.enter_context(mock.patch.object(
                        modops_compat, "compat", return_value={"launch_blockers": []}))
                    stack.enter_context(mock.patch.object(
                        modops_compat, "summary", side_effect=failure))
                stack.enter_context(mock.patch("modops_mcm.apply", return_value={"blockers": []}))
                for name, result in {
                    "capacity": {"over_capacity": False}, "tune": {},
                    "skse_scan": {"disabled": []}, "loot_sort": {"dirty_plugins": []},
                    "grass_precache": {"status": "PREGENERATED"},
                    "baseline_status": {"ready": True, "blockers": [], "unverified": []},
                    "soak": {"status": "PASS"},
                }.items():
                    stack.enter_context(mock.patch.object(modops_stability, name, return_value=result))
                self.assertEqual(1, modops.main(args))
                restore.assert_called()
                stage.assert_not_called()
                self.assertIn("compat check unavailable", errors.getvalue())
                self.assertIn(str(failure), errors.getvalue())


if __name__ == "__main__":
    unittest.main()
