"""Synthetic-only regression coverage: never launches MO2, Skyrim or a debugger."""
import datetime as dt
import os
import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fixture import FakeMO2, modops
import modops_plugincheck as pc
import modops_autodebug as ad
import modops_worldqa as world


def sub(tag, data):
    return tag + struct.pack("<H", len(data)) + data


def plugin_bytes(payload, *, kind=b"QUST", compressed=False, masters=(), formid=0x00000800):
    tes4 = sub(b"HEDR", struct.pack("<fII", 1.7, 1, 0))
    for master in masters:
        tes4 += sub(b"MAST", master.encode("ascii") + b"\0")
    header = bytearray(24)
    struct.pack_into("<4sII", header, 0, b"TES4", len(tes4), 0)
    struct.pack_into("<H", header, 20, 44)
    if compressed:
        raw = struct.pack("<I", len(payload)) + zlib.compress(payload)
    else:
        raw = payload
    record = bytearray(24)
    struct.pack_into("<4sIIII", record, 0, kind, len(raw),
                     pc.COMPRESSED if compressed else 0, formid, 0)
    struct.pack_into("<H", record, 20, 44)
    return bytes(header) + tes4 + bytes(record) + raw


def script(props=(), *, status=True, name=b"QuestScript"):
    vmad = struct.pack("<HHH", 5, 2, 1)
    vmad += struct.pack("<H", len(name)) + name
    if status:
        vmad += b"\x00"
    vmad += struct.pack("<H", len(props))
    for key, kind, val in props:
        vmad += struct.pack("<H", len(key)) + key + bytes((kind, 0)) + val
    return vmad


def minidump():
    """Three streams: ModuleList, Exception, MemoryList; plus two module names/context."""
    data = bytearray(1280)
    struct.pack_into("<IIII", data, 0, 0x504D444D, 0xA793, 3, 32)
    for i, (tag, n, at) in enumerate(((4, 220, 100), (6, 168, 500), (5, 20, 700))):
        struct.pack_into("<III", data, 32 + i * 12, tag, n, at)
    struct.pack_into("<I", data, 100, 2)
    for i, (base, name_rva, name) in enumerate(
            ((0x70000000, 400, "ucrtbase.dll"), (0x71000000, 440, "Cool.dll"))):
        struct.pack_into("<QIIII", data, 104 + 108*i, base, 0x10000, 0, 0, name_rva)
        encoded = name.encode("utf-16le")
        struct.pack_into("<I", data, name_rva, len(encoded))
        data[name_rva + 4:name_rva + 4 + len(encoded)] = encoded
    struct.pack_into("<IIIIQQI", data, 500, 123, 0, 0xC0000409, 0,
                     0, 0x70000042, 1)
    struct.pack_into("<Q", data, 540, 5)
    struct.pack_into("<II", data, 660, 0x100, 900)
    struct.pack_into("<I", data, 700, 1)
    struct.pack_into("<QII", data, 704, 0x100000, 32, 800)
    struct.pack_into("<4Q", data, 800, 0x70000042, 0x71000020, 0x71000020, 0)
    struct.pack_into("<Q", data, 900 + 0x98, 0x100000)
    struct.pack_into("<Q", data, 900 + 0xF8, 0x70000042)
    return bytes(data)


class VmadParser(unittest.TestCase):
    def test_zero_and_one_property(self):
        self.assertEqual(len(script()), pc.parse_vmad(script()))
        blob = script([(b"Flag", 4, struct.pack("<i", 7))])
        self.assertEqual(len(blob), pc.parse_vmad(blob))

    def test_array_property(self):
        blob = script([(b"Refs", 13, struct.pack("<Iii", 2, 13, 17))])
        self.assertEqual(len(blob), pc.parse_vmad(blob))

    def test_missing_status_and_bad_name_and_truncated(self):
        for payload in (script(status=False), script(name=b"\0"), script()[:-1]):
            with self.subTest(payload=payload):
                with self.assertRaises(pc.VmadError):
                    pc.parse_vmad(payload)

    def test_quest_alias_trailer_not_false_positive(self):
        vmad = script() + b"\xFE\xFF" + b"not an alias layout"
        self.assertEqual(len(script()), pc.parse_vmad(vmad))

    def test_compressed_and_uncompressed_records(self):
        with tempfile.TemporaryDirectory() as folder:
            for zipped in (False, True):
                path = Path(folder) / f"Test{zipped}.esp"
                path.write_bytes(plugin_bytes(sub(b"VMAD", script()), compressed=zipped))
                row = pc.scan_plugin(path)
                self.assertEqual("PASS", row["status"], row["errors"])
                self.assertEqual(1, row["vmad"])
            path.write_bytes(plugin_bytes(sub(b"VMAD", script(status=False))))
            self.assertEqual("MALFORMED", pc.scan_plugin(path)["status"])
            path.write_bytes(plugin_bytes(sub(b"VMAD", script()), compressed=True)[:-2])
            self.assertEqual("MALFORMED", pc.scan_plugin(path)["status"])

    def test_subrecord_overrun_and_form_version_review(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "Bad.esp"
            path.write_bytes(plugin_bytes(b"VMAD" + struct.pack("<H", 65000) + b"x"))
            self.assertEqual("MALFORMED", pc.scan_plugin(path)["status"])
            binary = bytearray(plugin_bytes(sub(b"VMAD", script())))
            struct.pack_into("<H", binary, 20, 43)
            # A legacy TES4 form with genuinely Oldrim HEDR still reviews.
            # HEDR is the TES4 subrecord payload at offset 24 + 6.
            struct.pack_into("<f", binary, 30, 0.94)
            path.write_bytes(binary)
            self.assertEqual("REVIEW", pc.scan_plugin(path)["status"])

    def test_sse_tes4_with_old_form_records_is_pass_and_informational(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "Override.esp"
            binary = bytearray(plugin_bytes(sub(b"VMAD", script())))
            tes4_data_size = struct.unpack_from("<I", binary, 4)[0]
            # One ordinary record copied from an SSE master retains form 43.
            struct.pack_into("<H", binary, 24 + tes4_data_size + 20, 43)
            path.write_bytes(binary)
            report = pc.scan_plugin(path)
            self.assertEqual("PASS", report["status"], report)
            self.assertEqual([], report["review"])
            self.assertEqual([], report["watch"])
            self.assertEqual(44, report["tes4_form_version"])
            self.assertGreaterEqual(report["hedr_version"], 1.7)
            self.assertEqual(1, report["records"])
            self.assertEqual(1, report["form43_records"])

    def test_sse_tes4_with_oldrim_hedr_is_review(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "OldrimHedr.esp"
            binary = bytearray(plugin_bytes(sub(b"VMAD", script())))
            # HEDR is a float at the first TES4 subrecord payload.
            struct.pack_into("<f", binary, 24 + 6, 0.94)
            path.write_bytes(binary)
            report = pc.scan_plugin(path)
            self.assertEqual("REVIEW", report["status"])
            self.assertIn("FORM_VERSION_43_OLDRIM", report["review"])
            self.assertEqual([], report["watch"])
            self.assertEqual(44, report["tes4_form_version"])
            self.assertLess(report["hedr_version"], 1.7)
            self.assertEqual(0, report["form43_records"])

    def test_header_form43_sse_hedr_is_watch_not_oldrim_review(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "HeaderPort.esp"
            binary = bytearray(plugin_bytes(sub(b"VMAD", script())))
            struct.pack_into("<H", binary, 20, 43)
            path.write_bytes(binary)
            report = pc.scan_plugin(path)
            self.assertEqual("WATCH", report["status"])
            self.assertEqual([], report["review"])
            self.assertEqual(["TES4_FORM_BELOW_44_WITH_SSE_HEDR"], report["watch"])
            self.assertEqual(43, report["tes4_form_version"])
            self.assertGreaterEqual(report["hedr_version"], 1.7)
            self.assertEqual(0, report["form43_records"])

    def test_master_dependency_blocks_deactivation(self):
        with tempfile.TemporaryDirectory() as folder:
            d = Path(folder)
            bad = d / "Bad.esp"
            other = d / "Dependent.esp"
            bad.write_bytes(plugin_bytes(sub(b"VMAD", script(status=False))))
            other.write_bytes(plugin_bytes(sub(b"VMAD", script()), masters=("Bad.esp",)))
            bad_result = pc.scan_plugin(bad)
            other_result = pc.scan_plugin(other)
            self.assertEqual("MALFORMED", bad_result["status"])
            self.assertEqual(["Bad.esp"], other_result["masters"])


class TriageSmoke(FakeMO2, unittest.TestCase):
    def test_minidump_exception_and_stack_modules(self):
        path = self.base / "sample.dmp"
        path.write_bytes(minidump())
        result = ad.read_minidump(path)
        self.assertEqual("0xC0000409", result["exception_code"])
        self.assertEqual(5, result["fail_fast_parameter"])
        self.assertEqual("ucrtbase.dll+0x42", result["faulting_module"])
        self.assertIn("Cool.dll+0x20", result["stack_hits"])
        self.assertEqual(2, result["module_counts"]["Cool.dll"])

    def test_fake_skse_and_papyrus_triage_no_system_blame(self):
        dll = self.mo2 / "mods" / "NiceMod" / "SKSE" / "Plugins" / "Cool.dll"
        dll.parent.mkdir(parents=True); dll.write_bytes(b"header")
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("+NiceMod\n", encoding="utf-8")
        logs = self.ini / "SKSE"; logs.mkdir(parents=True)
        (logs / "skse64.log").write_bytes(b"last event\n")
        pap = self.ini / "Logs" / "Script" / "Papyrus.0.log"
        pap.parent.mkdir(parents=True)
        pap.write_bytes(b"one\nline 2\nline 3\nline 4\nlast\n")
        dumps = self.base / "CrashDumps"; dumps.mkdir()
        (dumps / "SkyrimSE.exe.123.dmp").write_bytes(minidump())
        with mock.patch.object(ad, "event_evidence", return_value={"Id": 1000}):
            result = ad.collect(self.ctx, 0, dump_root=dumps)
        self.assertEqual("unknown", result["probable_mod"])
        self.assertIn("ucrtbase.dll+0x42", result["ignored_modules"])
        self.assertEqual(5, len(result["papyrus_tail"]))
        self.assertEqual(1, len(result["skse_logs"]))

    def test_framework_and_requires_protection(self):
        rows = [self.entry("SkyUI 5"), self.entry("BaseMod"),
                self.entry("Dependent", requires=["BaseMod"])]
        self.assertEqual("PROTECTED_FRAMEWORK",
                         ad.can_quarantine(self.ctx, "SkyUI 5", rows)[1])
        self.assertEqual("REQUIRED_BY_ENABLED_MOD",
                         ad.can_quarantine(self.ctx, "BaseMod", rows)[1])
        self.assertEqual("NO_EVIDENCE",
                         ad.can_quarantine(self.ctx, "unknown", rows)[1])
        self.assertTrue(ad.can_quarantine(self.ctx, "Dependent", rows)[0])

    def test_missing_catalogue_fails_closed_even_for_nonframework(self):
        self.assertFalse(self.ctx.catalogue.is_file())
        self.assertIsNone(ad.catalogue_for_quarantine(self.ctx))
        self.assertEqual((False, "CATALOGUE_REQUIRES_UNVERIFIED"),
                         ad.can_quarantine(self.ctx, "NiceMod", None))
        self.assertEqual((False, "PROTECTED_FRAMEWORK"),
                         ad.can_quarantine(self.ctx, "SkyUI", None))

    def test_readers_are_injectable_without_windows_process(self):
        gate = {"scanned": []}
        calls = []
        def events(since, *, runner):
            calls.append(("event", since))
            return {"event": "synthetic"}
        data = ad.collect(
            self.ctx, 123, gate_report=gate,
            event_reader=events,
            dump_finder=lambda *a, **kw: None,
            papyrus_reader=lambda *a, **kw: ["b'fixture'"],
            skse_reader=lambda *a, **kw: [])
        self.assertEqual({"event": "synthetic"}, data["event"])
        self.assertEqual(["b'fixture'"], data["papyrus_tail"])
        self.assertEqual([("event", 123)], calls)

    def test_quarantine_drops_plugins_that_lose_their_master(self):
        import io
        from contextlib import redirect_stdout
        import modops_stability as st
        rows = [self.entry("Culprit"), self.entry("Other")]
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        plugins = self.ctx.profile_dir / "plugins.txt"
        plugins.write_text("*Other.esp\n*Orphan.esp\n", encoding="utf-8")

        def repair(ctx):
            plugins.write_text("*Other.esp\nOrphan.esp\n", encoding="utf-8")

        out = io.StringIO()
        with mock.patch.object(st, "_enabled_mod_names", return_value=["Culprit", "Other"]), \
             mock.patch.object(ad, "_active_plugin_masters",
                               return_value=(False, "NO_ACTIVE_PLUGIN_DEPENDENT")), \
             mock.patch.object(st, "_quarantine") as quarantined, \
             mock.patch.object(st, "_set_mods") as set_mods, \
             mock.patch.object(st, "_sync_active_plugins_after_isolation"), \
             mock.patch.object(modops, "repair_active_masters", side_effect=repair), \
             redirect_stdout(out):
            result = ad.quarantine(self.ctx, "Culprit", rows)
        self.assertEqual("QUARANTINED", result["status"])
        quarantined.assert_called_once_with(self.ctx, ["Culprit"])
        set_mods.assert_called_once_with(self.ctx, ["Other"])
        self.assertEqual(["Orphan.esp"], result["dropped_plugins"])
        self.assertIn("[triage] active plugins removed by master safety net: Orphan.esp",
                      out.getvalue())

    def test_deactivated_malformed_plugin_is_not_crash_evidence(self):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "plugins.txt").write_text(
            "*Good.esp\nBroken.esp\n", encoding="utf-8")
        gate = {"scanned": [{"plugin": "Broken.esp", "status": "MALFORMED",
                             "provider": "BrokenMod"}],
                "disabled": ["Broken.esp"]}
        triage = {"stack_hits": [], "faulting_module": "ucrtbase.dll+0x42"}
        self.assertEqual("unknown", ad.select_evidence_culprit(self.ctx, triage, gate_report=gate))
        self.assertEqual([], triage["probable_reasons"])
        # Still active and not deactivated: it remains evidence.
        (self.ctx.profile_dir / "plugins.txt").write_text(
            "*Good.esp\n*Broken.esp\n", encoding="utf-8")
        gate["disabled"] = []
        triage = {"stack_hits": [], "faulting_module": "ucrtbase.dll+0x42"}
        self.assertEqual("BrokenMod", ad.select_evidence_culprit(self.ctx, triage, gate_report=gate))

    def test_world_retry_refuses_fourth_quarantine(self):
        self.ctx._autodebug_retries = 0
        attempts = []
        def rerun():
            attempts.append(len(attempts) + 1)
            return {"status": "CRASH", "reason": "PROCESS_EXIT",
                    "triage": {"probable_mod": "Culprit" + str(len(attempts) + 1)}}
        first = {"status": "CRASH", "reason": "PROCESS_EXIT",
                 "triage": {"probable_mod": "Culprit1"}}
        with mock.patch.object(ad, "quarantine",
            return_value={"status": "QUARANTINED"}) as quarantined:
            with self.assertRaisesRegex(modops.ModopsError, "in-world QA crashed"):
                ad.retry_world_after_crash(self.ctx, first, [], rerun)
        self.assertEqual(3, quarantined.call_count)
        self.assertEqual(3, len(attempts))
        self.assertEqual(3, self.ctx._autodebug_retries)

    def test_master_dependency_and_exact_framework_names(self):
        rows = [self.entry("Culprit", plugins=["Culprit.esp"]),
                self.entry("Dependent", plugins=["Dependent.esp"])]
        for name, plugin, masters in (("Culprit","Culprit.esp",()),
                                      ("Dependent","Dependent.esp",("Culprit.esp",))):
            folder = self.mo2 / "mods" / name
            folder.mkdir(parents=True, exist_ok=True)
            (folder / plugin).write_bytes(plugin_bytes(sub(b"VMAD", script()),
                                                      masters=masters))
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "+Culprit\n+Dependent\n",encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text(
            "*Culprit.esp\n*Dependent.esp\n",encoding="utf-8")
        self.assertEqual("MASTER_OF_ACTIVE_PLUGIN",
                         ad.can_quarantine(self.ctx,"Culprit",rows)[1])
        (self.ctx.profile_dir / "plugins.txt").write_text("*Culprit.esp\n",encoding="utf-8")
        self.assertTrue(ad.can_quarantine(self.ctx,"Culprit",rows)[0])
        self.assertTrue(ad.can_quarantine(self.ctx,
            "SkyUI - Survival Mode Integration",
            rows + [self.entry("SkyUI - Survival Mode Integration")])[0])
        self.assertEqual("PROTECTED_FRAMEWORK",
                         ad.can_quarantine(self.ctx,"SkyUI",
                             rows + [self.entry("SkyUI")])[1])
        self.assertEqual("PROTECTED_FRAMEWORK",
                         ad.can_quarantine(self.ctx,"Framework",
                             rows + [self.entry("Framework",framework=True)])[1])

    def test_soak_shared_counter_stops_after_three_quarantines(self):
        import modops_stability as st
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        mods = ["Culprit1", "Culprit2", "Culprit3", "Culprit4"]
        self.ctx._autodebug_retries = 0
        launcher = mock.Mock(return_value={"crashed":True,
                                           "reason":"PROCESS_EXIT","crash":None})
        evidence = iter({"probable_mod":name} for name in mods)
        with mock.patch.object(st,"MAX_LAUNCHES",5), \
             mock.patch.object(st,"_qa_save_preflight"), \
             mock.patch.object(st,"_enabled_mod_names",return_value=mods), \
             mock.patch.object(st,"_set_mods"), \
             mock.patch.object(st,"_sync_active_plugins_after_isolation"), \
             mock.patch.object(st,"triage_missing_crashlog",
                               side_effect=lambda *x: next(evidence)), \
             mock.patch.object(modops,"snapshot",return_value=self.base/"snap"), \
             mock.patch.object(modops,"backup_saves"), \
             mock.patch.object(modops,"repair_active_masters"), \
             mock.patch.object(ad,"catalogue_for_quarantine",return_value=[]), \
             mock.patch.object(ad,"quarantine",
                               return_value={"status":"QUARANTINED"}) as isolated:
            report = st.soak(self.ctx,launcher=launcher,max_launches=5)
        self.assertEqual(4, launcher.call_count)
        self.assertEqual(3, isolated.call_count)
        self.assertEqual(3, self.ctx._autodebug_retries)
        self.assertEqual(mods[:3], report["triage_disabled"])
        self.assertEqual([], report["dll_dialog_disabled"])

    def test_broken_stdout_cannot_skip_go_snapshot_restore(self):
        import sys
        class BrokenStream:
            def write(self, text): raise OSError("stdout closed")
            def flush(self): raise OSError("stdout closed")
        self.ctx._modops_created_separators = set()
        with mock.patch.object(sys,"stdout",BrokenStream()), \
             mock.patch.object(modops,"restore") as restored:
            modops.restore_go_failure(
                self.ctx,{"snapshot":str(self.base/"tune")},
                self.base/"initial")
        self.assertEqual(2, restored.call_count)
        self.assertEqual(self.base/"tune",restored.call_args_list[0].args[0])
        self.assertEqual(self.base/"initial",restored.call_args_list[1].args[0])
        # Exercise the genuine restore() print with closed stdout; the
        # original go exception must propagate, not the logging OSError.
        saved = modops.snapshot(self.ctx)
        self.ctx._extra_snapshots = []
        with mock.patch.object(sys, "stdout", BrokenStream()):
            with self.assertRaisesRegex(RuntimeError, "original_go_failure"):
                try:
                    raise RuntimeError("original_go_failure")
                except RuntimeError:
                    modops.restore_go_failure(self.ctx, None, saved)
                    raise



class GateFixSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "+Provider\n+Other\n", encoding="utf-8")

    def fake_gate(self, scanned, *, active=("Bad.esp",), fix=True, sleeper=None):
        (self.ctx.profile_dir / "plugins.txt").write_text(
            "".join("*" + p + "\n" for p in active), encoding="utf-8")
        seen = {key.casefold(): {"path": self.base / key,
                                  "provider": "Provider" if key == "Bad.esp" else "Other"}
                for key in active if key in scanned}
        def inspect(path):
            return dict(scanned[path.name])
        with mock.patch.object(pc, "profile_winners", return_value=(list(active), seen)):
            result = pc.gate(self.ctx, fix=fix, scan_one=inspect,
                             sleeper=sleeper or (lambda seconds: None))
        return result

    def test_sse_header_watch_is_nonblocking_reported_once_per_go(self):
        watch = {"status": "WATCH", "watch": ["TES4_FORM_BELOW_44_WITH_SSE_HEDR"],
                 "errors": [], "review": [], "masters": [], "vmad_errors": [],
                 "form43_records": 1428, "records": 1428}
        with mock.patch("builtins.print") as printed:
            first = self.fake_gate({"Bad.esp": watch}, fix=False)
            second = self.fake_gate({"Bad.esp": watch}, fix=False)
        for report in (first, second):
            self.assertEqual("WATCH", report["status"])
            self.assertEqual([], report["review"])
            self.assertEqual(["Bad.esp"], report["watch"])
            self.assertEqual(1428, report["form43_records"])
            self.assertEqual([], report["disabled"])
        notices = [call.args[0] for call in printed.call_args_list
                   if call.args and str(call.args[0]).startswith("[plugincheck] Bad.esp:")]
        self.assertEqual(1, len(notices))  # two go passes, one log line
        self.assertIn("WATCH", notices[0])
        self.assertIn("TES4_FORM_BELOW_44_WITH_SSE_HEDR", notices[0])
        self.assertEqual("WATCH", modops.load_json(
            self.ctx.profile_dir / "modops-plugincheck.json")["status"])

    def test_changed_plugincheck_finding_logs_watch_then_malformed(self):
        watch = {"status": "WATCH", "watch": ["TES4_FORM_BELOW_44_WITH_SSE_HEDR"],
                 "errors": [], "review": [], "masters": [], "vmad_errors": []}
        malformed = {"status": "MALFORMED", "watch": [], "review": [],
                     "errors": ["QUST 0x00000800 VmadError: invalid property"],
                     "vmad_errors": ["QUST 0x00000800 VmadError: invalid property"],
                     "masters": []}
        with mock.patch("builtins.print") as printed:
            first = self.fake_gate({"Bad.esp": watch}, fix=False)
            self.fake_gate({"Bad.esp": watch}, fix=False)  # identical repeat
            changed = self.fake_gate({"Bad.esp": malformed}, fix=False)
            self.fake_gate({"Bad.esp": malformed}, fix=False)  # identical repeat
        notices = [call.args[0] for call in printed.call_args_list
                   if call.args and str(call.args[0]).startswith("[plugincheck] Bad.esp:")]
        self.assertEqual(2, len(notices), notices)
        self.assertIn("WATCH TES4_FORM_BELOW_44_WITH_SSE_HEDR", notices[0])
        self.assertIn("MALFORMED QUST 0x00000800 VmadError", notices[1])
        self.assertEqual("WATCH", first["scanned"][0]["status"])
        self.assertEqual("MALFORMED", changed["scanned"][0]["status"])
        self.assertEqual(["Bad.esp"], changed["malformed"])
        self.assertEqual("MALFORMED", modops.load_json(
            self.ctx.profile_dir / "modops-plugincheck.json")["scanned"][0]["status"])

    def test_changed_plugincheck_reason_logs_again_without_status_change(self):
        row = {"status": "WATCH", "errors": [], "review": [], "masters": [],
               "vmad_errors": [], "watch": ["TES4_FORM_BELOW_44_WITH_SSE_HEDR"]}
        changed = dict(row, watch=["DIFFERENT_WATCH_REASON"])
        with mock.patch("builtins.print") as printed:
            self.fake_gate({"Bad.esp": row}, fix=False)
            self.fake_gate({"Bad.esp": changed}, fix=False)
            self.fake_gate({"Bad.esp": changed}, fix=False)
        notices = [call.args[0] for call in printed.call_args_list
                   if call.args and str(call.args[0]).startswith("[plugincheck] Bad.esp:")]
        self.assertEqual(2, len(notices), notices)
        self.assertIn("TES4_FORM_BELOW_44_WITH_SSE_HEDR", notices[0])
        self.assertIn("DIFFERENT_WATCH_REASON", notices[1])

    def test_water_effects_plugin_catalogue_matches_verified_install(self):
        catalogue = modops.load_json(modops.ROOT / "config" / "modlist-catalog.json")
        rows = [row for row in catalogue["entries"]
                if row.get("name") == "Water Effects Brightness and Reflection Fix 0.6"]
        self.assertEqual(1, len(rows))
        entry = rows[0]
        self.assertEqual((63862, 649686), (entry["modid"], entry["fileid"]))
        self.assertEqual(["nchardak waterfall fix.esp"], entry["plugins"])
        self.assertIn("installed mo2 mod folder",
                      entry["plugin_evidence"].casefold())

    def test_proven_vmad_disables_plugin_not_entire_mod(self):
        row = {"status": "MALFORMED", "errors": ["QUST VmadError: truncated VMAD"],
               "vmad_errors": ["QUST VmadError: truncated VMAD"],
               "masters": [], "review": []}
        report = self.fake_gate({"Bad.esp": row})
        self.assertEqual("DEACTIVATED", report["status"])
        self.assertEqual(["Bad.esp"], report["disabled_plugins"])
        self.assertEqual("Provider", report["disabled_providers"][0]["provider"])
        self.assertEqual("Bad.esp\n", (self.ctx.profile_dir / "plugins.txt").read_text())
        self.assertFalse((self.ctx.profile_dir / "modops-quarantine.json").exists())
        self.assertEqual(["Bad.esp"], modops.load_json(
            self.ctx.profile_dir / "modops-plugincheck.json")["disabled"])

    def test_active_master_dependency_blocks_before_any_write(self):
        bad = {"status": "MALFORMED", "errors": ["VmadError: broken"],
               "vmad_errors": ["VmadError: broken"], "masters": [], "review": []}
        child = {"status": "PASS", "errors": [], "masters": ["Bad.esp"], "review": []}
        with self.assertRaisesRegex(modops.ModopsError, "master of active"):
            self.fake_gate({"Bad.esp": bad, "Dependent.esp": child},
                           active=("Bad.esp", "Dependent.esp"))
        self.assertIn("*Bad.esp", (self.ctx.profile_dir / "plugins.txt").read_text())
        self.assertFalse((self.ctx.profile_dir / "modops-quarantine.json").exists())
        report = modops.load_json(self.ctx.profile_dir / "modops-plugincheck.json")
        self.assertEqual("BLOCKED_DEPENDENCY", report["status"])

    def test_unreadable_and_structural_errors_review_no_deactivation(self):
        for problem in ("SCAN_UNREADABLE: PermissionError: sharing violation",
                        "QUST Bad subrecord overrun"):
            with self.subTest(problem=problem):
                waits = []
                broken = {"status": "MALFORMED", "errors": [problem],
                          "masters": [], "review": []}
                report = self.fake_gate({"Bad.esp": broken}, sleeper=waits.append)
                self.assertEqual("REVIEW", report["status"])
                self.assertEqual(["Bad.esp"], report["review"])
                self.assertEqual([2], waits)
                self.assertIn("*Bad.esp", (self.ctx.profile_dir / "plugins.txt").read_text())
                self.assertEqual([], report["disabled"])
                self.assertFalse((self.ctx.profile_dir / "modops-quarantine.json").exists())

    def test_missing_plugin_can_be_deactivated(self):
        report = self.fake_gate({}, active=("Bad.esp",), fix=True,
                                sleeper=lambda *_: None)
        self.assertEqual("DEACTIVATED", report["status"])
        self.assertEqual(["Bad.esp"], report["disabled"])

    def test_compat_fix_never_calls_destructive_gate(self):
        import modops_compat
        from types import SimpleNamespace
        context = self.ctx
        args = SimpleNamespace(command="compat", fix=True, profile="Smoke")
        with mock.patch.object(modops, "Context", return_value=context), \
             mock.patch.object(modops, "require_owned_profile"), \
             mock.patch.object(pc, "gate", return_value={"status": "REVIEW"}) as gate, \
             mock.patch.object(modops_compat, "compat", return_value={
                 "mods": [], "disabled": [], "report_write_errors": []}), \
             mock.patch.object(modops_compat, "summary", return_value="test"):
            modops.run_scale_command(args)
        gate.assert_called_once_with(context, fix=False)


class WorldActivitySmoke(FakeMO2, unittest.TestCase):
    def test_same_second_coc_burst_is_opt_in_and_still_needs_followup(self):
        coc = dt.datetime(2026, 11, 20, 1, 33, 57).timestamp()
        log = self.ini / "Logs" / "Script" / "Papyrus.0.log"
        log.parent.mkdir(parents=True)
        burst = "[11/20/2026 - 01:33:57AM] New game initialization\n" * 568
        early = "[11/20/2026 - 01:34:16AM] Premature log line\n"
        followup = "[11/20/2026 - 01:34:27AM] Follow-up script event\n"
        log.write_text(burst + early, encoding="utf-8")
        self.assertIsNone(world.papyrus_activity_signal(self.ctx, 0, coc_at=coc, include_coc_second=True))
        log.write_text(burst + early + followup, encoding="utf-8")
        self.assertIsNone(world.papyrus_activity_signal(self.ctx, 0, coc_at=coc))
        signal = world.papyrus_activity_signal(self.ctx, 0, coc_at=coc, include_coc_second=True)
        self.assertEqual((coc, 568, 30), (signal['burst_at'], signal['burst_lines'], signal['followup_delay']))

    def test_coc_activity_burst_and_delayed_lines(self):
        coc = dt.datetime(2026, 11, 10, 20, 38, 4).timestamp()
        log = self.ini / "Logs" / "Script" / "Papyrus.0.log"
        log.parent.mkdir(parents=True)
        def row(second, message):
            return f"[11/10/2026 - 08:38:{second:02d}PM] {message}\n"
        log.write_text("".join(row(9, f"new game {i}") for i in range(26))
                       + row(39, "FollowerStats OnMenuOpen"), encoding="utf-8")
        self.assertEqual("papyrus_activity",
                         world.papyrus_activity_signal(self.ctx, 0, coc_at=coc)["signal"])
        self.assertIsNone(world.papyrus_activity_signal(self.ctx, 0, coc_at=coc + 40))
        log.write_text("".join(row(9, f"new game {i}") for i in range(26)),
                       encoding="utf-8")
        self.assertIsNone(world.papyrus_activity_signal(self.ctx, 0, coc_at=coc))

    def test_coc_time_read_from_verified_native_submission_log(self):
        # ModOpsQACoc's own log proves submission; SKSE and legacy logs never do.
        skse = self.ini / "SKSE"
        skse.mkdir(parents=True, exist_ok=True)
        (skse / "skse64.log").write_text("[2026-11-10 20:37:50.0] plugin ModOpsQACoc.dll loaded\n",
                                         encoding="utf-8")
        self.assertIsNone(world.coc_command_time(self.ctx, 0))
        (skse / world.COC_LOG).write_text(
            "[2026-11-10 20:38:03.220] [tid=10] event=QA_COMMAND_SET\n"
            "[2026-11-10 20:38:04.220] [tid=10] event=COC_SUBMITTED "
            "command[coc riverwood] execute[true]\n",
            encoding="utf-8")
        coc = dt.datetime(2026, 11, 10, 20, 38, 4).timestamp()
        self.assertEqual(coc, world.coc_command_time(self.ctx, 0))
        log = self.ini / "Logs" / "Script" / "Papyrus.0.log"
        log.parent.mkdir(parents=True)
        log.write_text("".join(f"[11/10/2026 - 08:38:09PM] new game {i}\n" for i in range(26))
                       + "[11/10/2026 - 08:38:39PM] FollowerStats OnMenuOpen\n", encoding="utf-8")
        self.assertEqual("papyrus_activity",
                         world.papyrus_activity_signal(self.ctx, 0)["signal"])


    def test_run_unattended_requires_alive_cpu_progress(self):
        class Clock:
            value = 0.0
            def monotonic(self):
                self.value += 0.10
                return self.value
            def time(self):
                return 1762000000 + self.value
            def sleep(self, seconds):
                self.value += seconds
        import contextlib
        for cpu, alive, expected in (([1.0, 2.5], True, "PASS_UNATTENDED"),
                                      ([1.0, 1.0], True, "UNVERIFIED"),
                                      ([1.0, 2.5], False, "CRASH")):
            with self.subTest(cpu=cpu, alive=alive):
                st = mock.Mock()
                pids = {"first": True, "n": 0}
                def pid_set():
                    if pids["first"]:
                        pids["first"] = False
                        return set()
                    pids["n"] += 1
                    return {4321} if alive or pids["n"] < 6 else set()
                st.skyrim_pids.side_effect = pid_set
                st.latest_crash.return_value = None
                st.skyrim_dll_dialog.return_value = None
                st._data_loaded.return_value = True
                st._process_cpu_seconds.side_effect = list(cpu)
                st._foreground_skyrim.return_value = (False, "owner retained focus")
                st.MENU_TIMEOUT = 3
                st.MENU_SETTLE = 1
                fake_proc = mock.Mock()
                fake_proc.poll.return_value = 0
                fake_watch = mock.Mock(done=False)
                fake_watch.poll.return_value = False
                fake_watch.evidence.return_value = {"mock": True}
                result = world._base_result()
                result["evidence"]["skylink_qa"] = {"status": "disabled"}
                signal = {"signal": "papyrus_activity", "verified": False,
                          "burst_lines": 26, "followup_delay": 30}
                clock = Clock()
                with contextlib.ExitStack() as stack:
                    stack.enter_context(mock.patch.object(world, "time", clock))
                    stack.enter_context(mock.patch.object(world, "CHECK_EVERY", 0.1))
                    stack.enter_context(mock.patch.object(world, "WORLD_TIMEOUT", 4))
                    stack.enter_context(mock.patch.object(world, "WORLD_SETTLE", 1))
                    stack.enter_context(mock.patch.object(world, "SAMPLE_EVERY", 9999))
                    stack.enter_context(mock.patch.object(world, "SignalWatch",
                                                          return_value=fake_watch))
                    stack.enter_context(mock.patch.object(world, "InputSender"))
                    stack.enter_context(mock.patch.object(world.subprocess, "Popen",
                                                          return_value=fake_proc))
                    stack.enter_context(mock.patch.object(modops, "skyrim_running",
                                                          return_value=True))
                    stack.enter_context(mock.patch.object(world, "coc_plugin_evidence",
                                                          return_value={"loaded": True}))
                    stack.enter_context(mock.patch.object(world, "coc_command_failure",
                                                          return_value=None))
                    stack.enter_context(mock.patch.object(world, "coc_log_tail",
                                                          return_value=[]))
                    stack.enter_context(mock.patch.object(world, "papyrus_activity_signal",
                                                          return_value=signal))
                    stack.enter_context(mock.patch.object(world, "_foreground_pid",
                                                          return_value=0))
                    stack.enter_context(mock.patch.object(world, "calibration_sample",
                                                          return_value={}))
                    stack.enter_context(mock.patch.object(world, "skylink_enabled",
                                                          return_value=False))
                    world._run(self.ctx, st, result, walk_seconds=0, idle_seconds=1,
                               screenshots=False, run_dir=self.base)
                self.assertEqual(expected, result["status"], result)
                if expected == "PASS_UNATTENDED":
                    self.assertFalse(result["verified"])
                    self.assertTrue(result["process_alive"])
                else:
                    self.assertNotEqual("PASS_UNATTENDED", result["status"])

if __name__ == "__main__":
    unittest.main()
