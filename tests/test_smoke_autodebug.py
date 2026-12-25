"""Synthetic-only regression coverage: never launches MO2, Skyrim or a debugger."""
import contextlib, datetime as dt, io, struct, sys, tempfile, unittest, zlib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fixture import FakeMO2, modops
import modops_autodebug as ad, modops_autogen as ag, modops_compat, modops_shared, modops_plugincheck as pc, modops_stability as st, modops_worldqa as world

def sub(tag, data):
    return tag + struct.pack("<H", len(data)) + data

def plugin_bytes(payload, *, kind=b"QUST", compressed=False, masters=(), formid=0x00000800):
    tes4 = sub(b"HEDR", struct.pack("<fII", 1.7, 1, 0)) + b"".join(sub(b"MAST", m.encode("ascii") + b"\0") for m in masters)
    header, record = bytearray(24), bytearray(24)
    struct.pack_into("<4sII", header, 0, b"TES4", len(tes4), 0)
    struct.pack_into("<H", header, 20, 44)
    raw = struct.pack("<I", len(payload)) + zlib.compress(payload) if compressed else payload
    struct.pack_into("<4sIIII", record, 0, kind, len(raw), pc.COMPRESSED if compressed else 0, formid, 0)
    struct.pack_into("<H", record, 20, 44)
    return bytes(header) + tes4 + bytes(record) + raw

def script(props=(), *, status=True, name=b"QuestScript"):
    vmad = struct.pack("<HHH", 5, 2, 1) + struct.pack("<H", len(name)) + name + (b"\x00" if status else b"")
    return vmad + struct.pack("<H", len(props)) + b"".join(struct.pack("<H", len(k)) + k + bytes((t, 0)) + v for k, t, v in props)

def minidump():
    data = bytearray(1280)
    struct.pack_into("<IIII", data, 0, 0x504D444D, 0xA793, 3, 32)
    for i, (tag, n, at) in enumerate(((4, 220, 100), (6, 168, 500), (5, 20, 700))):
        struct.pack_into("<III", data, 32 + i * 12, tag, n, at)
    struct.pack_into("<I", data, 100, 2)
    for i, (base, rva, name) in enumerate(((0x70000000, 400, "ucrtbase.dll"), (0x71000000, 440, "Cool.dll"))):
        struct.pack_into("<QIIII", data, 104 + 108 * i, base, 0x10000, 0, 0, rva)
        enc = name.encode("utf-16le")
        struct.pack_into("<I", data, rva, len(enc))
        data[rva + 4:rva + 4 + len(enc)] = enc
    struct.pack_into("<IIIIQQI", data, 500, 123, 0, 0xC0000409, 0, 0, 0x70000042, 1)
    struct.pack_into("<Q", data, 540, 5)
    struct.pack_into("<II", data, 660, 0x100, 900)
    struct.pack_into("<I", data, 700, 1)
    struct.pack_into("<QII", data, 704, 0x100000, 32, 800)
    struct.pack_into("<4Q", data, 800, 0x70000042, 0x71000020, 0x71000020, 0)
    struct.pack_into("<Q", data, 900 + 0x98, 0x100000)
    struct.pack_into("<Q", data, 900 + 0xF8, 0x70000042)
    return bytes(data)

class VmadAndGateSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("+Provider\n+Other\n", encoding="utf-8")
    def fake_gate(self, scanned, *, active=("Bad.esp",), fix=True, sleeper=None):
        (self.ctx.profile_dir / "plugins.txt").write_text("".join("*" + p + "\n" for p in active), encoding="utf-8")
        seen = {k.casefold(): {"path": self.base / k, "provider": "Provider" if k == "Bad.esp" else "Other"} for k in active if k in scanned}
        with mock.patch.object(pc, "profile_winners", return_value=(list(active), seen)):
            return pc.gate(self.ctx, fix=fix, scan_one=lambda p: dict(scanned[p.name]), sleeper=sleeper or (lambda s: None))

    def test_vmad_plugin_scanning_and_gate_fixes(self):
        for blob in (script(), script([(b"Flag", 4, struct.pack("<i", 7))]), script([(b"Refs", 13, struct.pack("<Iii", 2, 13, 17))])):
            self.assertEqual(len(blob), pc.parse_vmad(blob))
        self.assertEqual(len(script()), pc.parse_vmad(script() + b"\xFE\xFFnot an alias layout"))
        for payload in (script(status=False), script(name=b"\0"), script()[:-1]):
            with self.assertRaises(pc.VmadError):
                pc.parse_vmad(payload)
        path = self.base / "Test.esp"
        for zipped in (False, True):
            path.write_bytes(plugin_bytes(sub(b"VMAD", script()), compressed=zipped))
            self.assertEqual(("PASS", 1), (pc.scan_plugin(path)["status"], pc.scan_plugin(path)["vmad"]))
        for bad in (plugin_bytes(sub(b"VMAD", script(status=False))), plugin_bytes(sub(b"VMAD", script()), compressed=True)[:-2], plugin_bytes(b"VMAD" + struct.pack("<H", 65000) + b"x")):
            path.write_bytes(bad)
            self.assertEqual("MALFORMED", pc.scan_plugin(path)["status"])
        b1, b2, b3, b4 = [bytearray(plugin_bytes(sub(b"VMAD", script()))) for _ in range(4)]
        struct.pack_into("<H", b1, 20, 43)
        struct.pack_into("<f", b1, 30, 0.94)
        path.write_bytes(b1)
        self.assertEqual("REVIEW", pc.scan_plugin(path)["status"])
        struct.pack_into("<H", b2, 24 + struct.unpack_from("<I", b2, 4)[0] + 20, 43)
        path.write_bytes(b2)
        r2 = pc.scan_plugin(path)
        self.assertTrue((r2["status"], r2["review"], r2["watch"], r2["tes4_form_version"], r2["records"], r2["form43_records"]) == ("PASS", [], [], 44, 1, 1) and r2["hedr_version"] >= 1.7)
        struct.pack_into("<f", b3, 30, 0.94)
        path.write_bytes(b3)
        r3 = pc.scan_plugin(path)
        self.assertTrue((r3["status"], r3["watch"], r3["tes4_form_version"], r3["form43_records"]) == ("REVIEW", [], 44, 0) and "FORM_VERSION_43_OLDRIM" in r3["review"] and r3["hedr_version"] < 1.7)
        struct.pack_into("<H", b4, 20, 43)
        path.write_bytes(b4)
        r4 = pc.scan_plugin(path)
        self.assertTrue((r4["status"], r4["review"], r4["watch"], r4["tes4_form_version"], r4["form43_records"]) == ("WATCH", [], ["TES4_FORM_BELOW_44_WITH_SSE_HEDR"], 43, 0) and r4["hedr_version"] >= 1.7)
        (self.base / "Bad.esp").write_bytes(plugin_bytes(sub(b"VMAD", script(status=False))))
        (self.base / "Dep.esp").write_bytes(plugin_bytes(sub(b"VMAD", script()), masters=("Bad.esp",)))
        self.assertEqual(("MALFORMED", ["Bad.esp"]), (pc.scan_plugin(self.base / "Bad.esp")["status"], pc.scan_plugin(self.base / "Dep.esp")["masters"]))
        watch = {"status": "WATCH", "watch": ["TES4_FORM_BELOW_44_WITH_SSE_HEDR"], "errors": [], "review": [], "masters": [], "vmad_errors": [], "form43_records": 1428, "records": 1428}
        mal = {"status": "MALFORMED", "watch": [], "review": [], "errors": ["QUST 0x00000800 VmadError: invalid property"], "vmad_errors": ["QUST 0x00000800 VmadError: invalid property"], "masters": []}
        with mock.patch("builtins.print") as pr:
            f_w, s_w = self.fake_gate({"Bad.esp": watch}, fix=False), self.fake_gate({"Bad.esp": watch}, fix=False)
            chg = self.fake_gate({"Bad.esp": mal}, fix=False)
            self.fake_gate({"Bad.esp": mal}, fix=False)
            self.fake_gate({"Bad.esp": dict(watch, watch=["DIFFERENT_WATCH_REASON"])}, fix=False)
            self.fake_gate({"Bad.esp": dict(watch, watch=["DIFFERENT_WATCH_REASON"])}, fix=False)
        for rep in (f_w, s_w):
            self.assertEqual(("WATCH", [], ["Bad.esp"], 1428, []), (rep["status"], rep["review"], rep["watch"], rep["form43_records"], rep["disabled"]))
        notices = [c.args[0] for c in pr.call_args_list if c.args and str(c.args[0]).startswith("[plugincheck] Bad.esp:")]
        self.assertTrue(len(notices) == 3 and "WATCH TES4_FORM_BELOW_44_WITH_SSE_HEDR" in notices[0] and "MALFORMED QUST 0x00000800 VmadError" in notices[1]
                        and "DIFFERENT_WATCH_REASON" in notices[2] and chg["malformed"] == ["Bad.esp"])
        rows = [r for r in modops.load_json(modops.ROOT / "config/modlist-catalog.json")["entries"] if r.get("name") == "Water Effects Brightness and Reflection Fix 0.6"]
        self.assertTrue((len(rows), rows[0]["modid"], rows[0]["fileid"], rows[0]["plugins"]) == (1, 63862, 649686, ["nchardak waterfall fix.esp"]))
        rep_d = self.fake_gate({"Bad.esp": {"status": "MALFORMED", "errors": ["QUST VmadError: truncated VMAD"], "vmad_errors": ["QUST VmadError: truncated VMAD"], "masters": [], "review": []}})
        self.assertEqual(("DEACTIVATED", ["Bad.esp"], "Provider", "Bad.esp\n", False, ["Bad.esp"]),
                         (rep_d["status"], rep_d["disabled_plugins"], rep_d["disabled_providers"][0]["provider"], (self.ctx.profile_dir / "plugins.txt").read_text(),
                          (self.ctx.profile_dir / "modops-quarantine.json").exists(), modops.load_json(self.ctx.profile_dir / "modops-plugincheck.json")["disabled"]))
        with self.assertRaisesRegex(modops.ModopsError, "master of active"):
            self.fake_gate({"Bad.esp": {"status": "MALFORMED", "errors": ["VmadError: broken"], "vmad_errors": ["VmadError: broken"], "masters": [], "review": []},
                            "Dependent.esp": {"status": "PASS", "errors": [], "masters": ["Bad.esp"], "review": []}}, active=("Bad.esp", "Dependent.esp"))
        self.assertTrue("*Bad.esp" in (self.ctx.profile_dir / "plugins.txt").read_text() and modops.load_json(self.ctx.profile_dir / "modops-plugincheck.json")["status"] == "BLOCKED_DEPENDENCY")
        for prob in ("SCAN_UNREADABLE: PermissionError: sharing violation", "QUST Bad subrecord overrun"):
            waits = []
            r = self.fake_gate({"Bad.esp": {"status": "MALFORMED", "errors": [prob], "masters": [], "review": []}}, sleeper=waits.append)
            self.assertEqual(("REVIEW", ["Bad.esp"], [2], [], True), (r["status"], r["review"], waits, r["disabled"], "*Bad.esp" in (self.ctx.profile_dir / "plugins.txt").read_text()))
        self.assertEqual(("DEACTIVATED", ["Bad.esp"]), tuple(self.fake_gate({}, active=("Bad.esp",), fix=True)[k] for k in ("status", "disabled")))
        with mock.patch.object(modops, "Context", return_value=self.ctx), mock.patch.object(modops, "require_owned_profile"), \
             mock.patch.object(pc, "gate", return_value={"status": "REVIEW"}) as gate, \
             mock.patch.object(modops_compat, "compat", return_value={"mods": [], "disabled": [], "report_write_errors": []}), \
             mock.patch.object(modops_compat, "summary", return_value="test"):
            modops.run_scale_command(SimpleNamespace(command="compat", fix=True, profile="Smoke"))
        gate.assert_called_once_with(self.ctx, fix=False)

class TriageAndWorldActivitySmoke(FakeMO2, unittest.TestCase):
    def test_triage_quarantine_restore_and_world_activity(self):
        dmp = self.base / "sample.dmp"
        dmp.write_bytes(minidump())
        res = ad.read_minidump(dmp)
        self.assertTrue((res["exception_code"], res["fail_fast_parameter"], res["faulting_module"], res["module_counts"]["Cool.dll"]) == ("0xC0000409", 5, "ucrtbase.dll+0x42", 2)
                        and "Cool.dll+0x20" in res["stack_hits"])
        dll = self.mo2 / "mods/NiceMod/SKSE/Plugins/Cool.dll"
        dll.parent.mkdir(parents=True)
        dll.write_bytes(b"header")
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("+NiceMod\n", encoding="utf-8")
        (self.ini / "SKSE").mkdir(parents=True)
        (self.ini / "SKSE/skse64.log").write_bytes(b"last event\n")
        pap = self.ini / "Logs/Script/Papyrus.0.log"
        pap.parent.mkdir(parents=True)
        pap.write_bytes(b"one\nline 2\nline 3\nline 4\nlast\n")
        dumps = self.base / "CrashDumps"
        dumps.mkdir()
        (dumps / "SkyrimSE.exe.123.dmp").write_bytes(minidump())
        with mock.patch.object(ad, "event_evidence", return_value={"Id": 1000}):
            col = ad.collect(self.ctx, 0, dump_root=dumps)
        self.assertTrue((col["probable_mod"], len(col["papyrus_tail"]), len(col["skse_logs"])) == ("unknown", 5, 1) and "ucrtbase.dll+0x42" in col["ignored_modules"])
        calls = []
        inj = ad.collect(self.ctx, 123, gate_report={"scanned": []}, event_reader=lambda s, *, runner: calls.append(("event", s)) or {"event": "synthetic"},
                         dump_finder=lambda *a, **k: None, papyrus_reader=lambda *a, **k: ["b'fixture'"], skse_reader=lambda *a, **k: [])
        self.assertEqual(({"event": "synthetic"}, ["b'fixture'"], [("event", 123)]), (inj["event"], inj["papyrus_tail"], calls))
        rows = [self.entry("SkyUI 5"), self.entry("BaseMod"), self.entry("Dependent", requires=["BaseMod"]), *(self.entry(f"Another {n}", requires=["BaseMod"]) for n in range(5))]
        self.assertEqual(("PROTECTED_FRAMEWORK", "REQUIRED_BY_ENABLED_MOD", "NO_EVIDENCE", True, None, (False, "CATALOGUE_REQUIRES_UNVERIFIED"), (False, "PROTECTED_FRAMEWORK")),
                         (ad.can_quarantine(self.ctx, "SkyUI 5", rows)[1], ad.can_quarantine(self.ctx, "BaseMod", rows)[1], ad.can_quarantine(self.ctx, "unknown", rows)[1],
                          ad.can_quarantine(self.ctx, "Dependent", rows)[0], ad.catalogue_for_quarantine(self.ctx), ad.can_quarantine(self.ctx, "NiceMod", None), ad.can_quarantine(self.ctx, "SkyUI", None)))
        plugs = self.ctx.profile_dir / "plugins.txt"
        plugs.write_text("*Good.esp\nBroken.esp\n", encoding="utf-8")
        gate = {"scanned": [{"plugin": "Broken.esp", "status": "MALFORMED", "provider": "BrokenMod"}], "disabled": ["Broken.esp"]}
        triage = {"stack_hits": [], "faulting_module": "ucrtbase.dll+0x42"}
        self.assertEqual(("unknown", []), (ad.select_evidence_culprit(self.ctx, triage, gate_report=gate), triage["probable_reasons"]))
        plugs.write_text("*Good.esp\n*Broken.esp\n", encoding="utf-8")
        gate["disabled"] = []
        self.assertEqual("BrokenMod", ad.select_evidence_culprit(self.ctx, {"stack_hits": [], "faulting_module": "ucrtbase.dll+0x42"}, gate_report=gate))
        mrows = [self.entry("Culprit", plugins=["Culprit.esp"]), self.entry("Dependent", plugins=["Dependent.esp"])]
        for n, p, m in (("Culprit", "Culprit.esp", ()), ("Dependent", "Dependent.esp", ("Culprit.esp",))):
            (self.mo2 / "mods" / n).mkdir(parents=True, exist_ok=True)
            (self.mo2 / "mods" / n / p).write_bytes(plugin_bytes(sub(b"VMAD", script()), masters=m))
        (self.ctx.profile_dir / "modlist.txt").write_text("+Culprit\n+Dependent\n", encoding="utf-8")
        plugs.write_text("*Culprit.esp\n*Dependent.esp\n", encoding="utf-8")
        self.assertEqual("MASTER_OF_ACTIVE_PLUGIN", ad.can_quarantine(self.ctx, "Culprit", mrows)[1])
        plugs.write_text("*Culprit.esp\n", encoding="utf-8")
        self.assertEqual((True, True, "PROTECTED_FRAMEWORK", "PROTECTED_FRAMEWORK"),
                         (ad.can_quarantine(self.ctx, "Culprit", mrows)[0], ad.can_quarantine(self.ctx, "SkyUI - Survival Mode Integration", mrows + [self.entry("SkyUI - Survival Mode Integration")])[0],
                          ad.can_quarantine(self.ctx, "SkyUI", mrows + [self.entry("SkyUI")])[1], ad.can_quarantine(self.ctx, "Framework", mrows + [self.entry("Framework", framework=True)])[1]))
        plugs.write_text("*Other.esp\n*Orphan.esp\n", encoding="utf-8")
        with mock.patch.object(st, "_enabled_mod_names", return_value=["Culprit", "Other"]), mock.patch.object(ad, "_active_plugin_masters", return_value=(False, "NO_ACTIVE_PLUGIN_DEPENDENT")), \
             mock.patch.object(st, "_quarantine") as quar, mock.patch.object(st, "_set_mods") as smods, mock.patch.object(st, "_sync_active_plugins_after_isolation"), \
             mock.patch.object(modops, "repair_active_masters", side_effect=lambda c: plugs.write_text("*Other.esp\nOrphan.esp\n", encoding="utf-8")), contextlib.redirect_stdout(out := io.StringIO()):
            qres = ad.quarantine(self.ctx, "Culprit", [self.entry("Culprit"), self.entry("Other")])
            made_for_it = [self.entry("Culprit"), self.entry("Other"), self.entry("Filter", requires=["Culprit"]), self.entry("Skin", patch_for=["culprit"]), self.entry("Skin fix", requires=["Skin"])]
            self.assertEqual(["Culprit", "Filter", "Skin", "Skin fix"], ad.quarantine(self.ctx, "Culprit", made_for_it)["mods"])  # 2026-12-24: two add-ons kept a mod on that crashed every start
            self.assertEqual((False, "REQUIRED_BY_ENABLED_MOD"), ad.can_quarantine(self.ctx, "Culprit", [*made_for_it, self.entry("SkyUI", requires=["Culprit"])]))
            self.assertEqual([mock.call(self.ctx, ["Culprit"]), mock.call(self.ctx, ["Culprit", "Filter", "Skin", "Skin fix"])], quar.call_args_list)
            quar.reset_mock(), smods.reset_mock(), plugs.write_text("*Other.esp\n*Orphan.esp\n", encoding="utf-8")
            qres = ad.quarantine(self.ctx, "Culprit", [self.entry("Culprit"), self.entry("Other")])
        quar.assert_called_once_with(self.ctx, ["Culprit"])
        smods.assert_called_once_with(self.ctx, ["Other"])
        self.assertTrue((qres["status"], qres["dropped_plugins"]) == ("QUARANTINED", ["Orphan.esp"]) and "[triage] active plugins removed by master safety net: Orphan.esp" in out.getvalue())
        bs = type("BrokenStream", (), {"write": lambda self, t: (_ for _ in ()).throw(OSError("stdout closed")), "flush": lambda self: (_ for _ in ()).throw(OSError("stdout closed"))})()
        self.ctx._modops_created_separators = set()
        with mock.patch.object(sys, "stdout", bs), mock.patch.object(modops, "restore") as restored:
            modops.restore_go_failure(self.ctx, {"snapshot": str(self.base / "tune")}, self.base / "initial")
        self.assertEqual([self.base / "tune", self.base / "initial"], [c.args[0] for c in restored.call_args_list])
        saved = modops.snapshot(self.ctx)
        self.ctx._extra_snapshots = []
        with mock.patch.object(sys, "stdout", bs), self.assertRaisesRegex(RuntimeError, "original_go_failure"):
            try:
                raise RuntimeError("original_go_failure")
            except RuntimeError:
                modops.restore_go_failure(self.ctx, None, saved)
                raise
        coc = dt.datetime(2026, 11, 20, 1, 33, 57).timestamp()
        burst, early, followup = "[11/20/2026 - 01:33:57AM] New game initialization\n" * 568, "[11/20/2026 - 01:34:16AM] Premature log line\n", "[11/20/2026 - 01:34:27AM] Follow-up script event\n"
        pap.write_text(burst + early, encoding="utf-8")
        self.assertIsNone(world.papyrus_activity_signal(self.ctx, 0, coc_at=coc, include_coc_second=True))
        pap.write_text(burst + early + followup, encoding="utf-8")
        self.assertIsNone(world.papyrus_activity_signal(self.ctx, 0, coc_at=coc))
        sig = world.papyrus_activity_signal(self.ctx, 0, coc_at=coc, include_coc_second=True)
        self.assertEqual((coc, 568, 30), (sig["burst_at"], sig["burst_lines"], sig["followup_delay"]))
        coc2, row = dt.datetime(2026, 11, 10, 20, 38, 4).timestamp(), lambda s, m: f"[11/10/2026 - 08:38:{s:02d}PM] {m}\n"
        pap.write_text("".join(row(9, f"new game {i}") for i in range(26)) + row(39, "FollowerStats OnMenuOpen"), encoding="utf-8")
        self.assertEqual(("papyrus_activity", None), (world.papyrus_activity_signal(self.ctx, 0, coc_at=coc2)["signal"], world.papyrus_activity_signal(self.ctx, 0, coc_at=coc2 + 40)))
        (self.ini / "SKSE/skse64.log").write_text("[2026-11-10 20:37:50.0] plugin ModOpsQACoc.dll loaded\n", encoding="utf-8")
        self.assertIsNone(world.coc_command_time(self.ctx, 0))
        (self.ini / "SKSE" / world.COC_LOG).write_text("[2026-11-10 20:38:03.220] [tid=10] event=QA_COMMAND_SET\n[2026-11-10 20:38:04.220] [tid=10] event=COC_SUBMITTED command[coc riverwood] execute[true]\n", encoding="utf-8")
        self.assertEqual((coc2, "papyrus_activity"), (world.coc_command_time(self.ctx, 0), world.papyrus_activity_signal(self.ctx, 0)["signal"]))
        pap.write_text("".join(row(9, f"new game {i}") for i in range(26)), encoding="utf-8")
        self.assertIsNone(world.papyrus_activity_signal(self.ctx, 0, coc_at=coc2))
        class Clock:
            value = 0.0
            def monotonic(self):
                self.value += 0.10
                return self.value
            def time(self):
                return 1762000000 + self.value
            def sleep(self, s):
                self.value += s
        for cpu, alive, expected in (([1.0, 2.5], True, "PASS_UNATTENDED"), ([1.0, 1.0], True, "UNVERIFIED"), ([1.0, 2.5], False, "CRASH")):
            pids = {"first": True, "n": 0}
            def pid_set():
                if pids["first"]:
                    pids["first"] = False
                    return set()
                pids["n"] += 1
                return {4321} if alive or pids["n"] < 6 else set()
            stm = mock.Mock(MENU_TIMEOUT=3, MENU_SETTLE=1)
            stm.skyrim_pids.side_effect, stm._process_cpu_seconds.side_effect = pid_set, list(cpu)
            stm.latest_crash.return_value = stm.skyrim_dll_dialog.return_value = None
            stm._data_loaded.return_value, stm._foreground_skyrim.return_value = True, (False, "owner retained focus")
            fw = mock.Mock(done=False, poll=mock.Mock(return_value=False), evidence=mock.Mock(return_value={"mock": True}))
            r_w = world._base_result()
            with contextlib.ExitStack() as stack:
                for p in (mock.patch.object(world, "time", Clock()), mock.patch.object(world, "CHECK_EVERY", 0.1), mock.patch.object(world, "WORLD_TIMEOUT", 4),
                          mock.patch.object(world, "WORLD_SETTLE", 1), mock.patch.object(world, "SAMPLE_EVERY", 9999), mock.patch.object(world, "SignalWatch", return_value=fw),
                          mock.patch.object(world, "InputSender"), mock.patch.object(world.subprocess, "Popen", return_value=mock.Mock(poll=mock.Mock(return_value=0))),
                          mock.patch.object(modops, "skyrim_running", return_value=True), mock.patch.object(world, "coc_plugin_evidence", return_value={"loaded": True}),
                          mock.patch.object(world, "coc_command_failure", return_value=None), mock.patch.object(world, "coc_log_tail", return_value=[]),
                          mock.patch.object(world, "papyrus_activity_signal", return_value={"signal": "papyrus_activity", "verified": False, "burst_lines": 26, "followup_delay": 30}),
                          mock.patch.object(world, "_foreground_pid", return_value=0), mock.patch.object(world, "calibration_sample", return_value={})):
                    stack.enter_context(p)
                world._run(self.ctx, stm, r_w, walk_seconds=0, idle_seconds=1, screenshots=False, run_dir=self.base)
            self.assertEqual(expected, r_w["status"], r_w)
            if expected == "PASS_UNATTENDED":
                self.assertEqual((False, True), (r_w["verified"], r_w["process_alive"]))
class DialogDllAttributionSmoke(FakeMO2, unittest.TestCase):
    def test_dialog_dll_names_single_active_provider(self):
        for mod, dll in (("SCAR AE Support", "SCAR.dll"), ("Other Mod", "Other.dll")):
            (self.mo2 / "mods" / mod / "SKSE" / "Plugins").mkdir(parents=True)
            (self.mo2 / "mods" / mod / "SKSE" / "Plugins" / dll).write_bytes(b"x")
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("+SCAR AE Support\n+Other Mod\n", encoding="utf-8")
        one = [{"type": "DLL_DIALOG_MODULE", "mod": "SCAR AE Support"}]
        triage = {"stack_hits": []}
        self.assertEqual(("SCAR AE Support", one), (ad.select_evidence_culprit(self.ctx, triage, dialog_dlls=["SCAR", "scar.dll"]), triage["probable_reasons"]))
        col = ad.collect(self.ctx, 0, event_reader=lambda s, *, runner: None, dump_finder=lambda *a, **k: None, papyrus_reader=lambda *a, **k: [], skse_reader=lambda *a, **k: [], dialog_dlls=["SCAR"])
        self.assertEqual(("SCAR AE Support", one), (col["probable_mod"], col["probable_reasons"]))
        for dlls in (["SCAR", "Other.dll"], ["ucrtbase.dll"], ["Ghost"], ["", " "]):
            self.assertEqual("unknown", ad.select_evidence_culprit(self.ctx, {"stack_hits": []}, dialog_dlls=dlls), dlls)

class QuarantineAndBsodSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        self.q = self.ctx.profile_dir / "modops-quarantine.json"
    def test_quarantine_updates_are_strict_and_durable(self):
        for bad in (b"{broken", b"[]"):
            self.q.write_bytes(bad)
            for call in (lambda: ag.quarantine_outputs(self.ctx, ["A"]), lambda: ag.unquarantine_outputs(self.ctx, ["A"]), lambda: st._quarantine(self.ctx, ["A"])):
                with self.assertRaises(ValueError): call()
            self.assertEqual((bad, []), (self.q.read_bytes(), list(self.q.parent.glob("*.corrupt*"))))
        with mock.patch.object(ag, "read_json", side_effect=PermissionError("locked")), self.assertRaises(PermissionError): ag.update_quarantine_file(self.q, dict.clear)
        self.q.unlink()
        with mock.patch.object(modops_shared.os, "fsync", wraps=modops_shared.os.fsync) as sync:
            self.assertEqual({"A": 1}, ag.update_quarantine_file(self.q, lambda d: d.update(A=1)))
            self.assertEqual(1, sync.call_count)
            modops_shared.write_json(self.q.with_name("plain.json"), {})
            self.assertEqual(1, sync.call_count)
        ag.unquarantine_outputs(self.ctx, ["a"])
        self.assertEqual({}, modops.load_json(self.q))
    def test_rollback_disables_every_output_before_a_failing_quarantine(self):
        (ml := self.ctx.profile_dir / "modlist.txt").write_text("+Out A\n+Out B\n+Keep\n", encoding="utf-8")
        self.q.write_text("{broken", encoding="utf-8")
        self.ctx._autogen_fresh = [{"mod": m, "kind": "lod", "state_path": str(self.base / "s.json"), "fingerprint": "f"} for m in ("Out A", "Out B")]
        with self.assertRaises(ValueError): ag.rollback_fresh_outputs(self.ctx, "x")
        self.assertEqual("-Out A\n-Out B\n+Keep\n", ml.read_text(encoding="utf-8"))
    def test_bsod_preflight_states(self):
        def event(eid, at, value):
            return (f"<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System><EventID>{eid}</EventID>"
                f"<TimeCreated SystemTime='2026-12-{at}.2461159Z'/></System><EventData><Data Name='x'>{value}</Data></EventData></Event>")
        def check(*rows, scan=lambda: []): return ag.bsod_preflight_warning(read=lambda _days: rows, scan=scan)
        def denied(_days): raise PermissionError("denied")
        netio = event(1019, "23T07:49:48", "NETIO.SYS"), event(1001, "23T07:49:48", "0x000000d1 (0x8)")
        older = event(1001, "21T16:44:51", "0x0000001e (0x5)"), event(1019, "21T16:44:50", "NETIO.SYS")
        self.assertEqual(("OK", 0), (lambda r: (r["status"], r["count"]))(check()))
        self.assertEqual(("OK", 1), (lambda r: (r["status"], r["count"]))(check(*netio)))
        for bad in (check("<Event>"), check("<Event/>"), ag.bsod_preflight_warning(read=denied)): self.assertEqual("UNVERIFIED", bad["status"])
        warn = check(*netio, *older, scan=lambda: ["adgnetworkwfpdrv"])
        self.assertEqual(("WARN", "NETIO.SYS", 2, ["adgnetworkwfpdrv"]), tuple(warn[k] for k in ("status", "bucket", "count", "wfp_drivers")))
        self.assertIn("SockFilter", warn["message"])
        self.assertIn("otherdrv", check(*netio, *older, scan=lambda: ["otherdrv"])["message"])
        codes = event(1001, "23T07:49:48", "0x00000133 (0x1)"), event(1001, "22T07:49:48", "0x00000133 (0x1)")
        self.assertEqual(("WARN", "0x00000133"), (lambda r: (r["status"], r["bucket"]))(check(*codes, scan=self.fail)))
