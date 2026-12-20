import argparse, base64, contextlib, copy, datetime as dt, hashlib, json, os, struct, subprocess, tempfile, threading, time, types, unittest, zipfile, zlib
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops
import modops_skylink as skylink, modops_stability as stability, modops_worldqa as wq
def frames(rows, tagged=True):
    w, idx = max(len(n) for _, n, _ in rows), len(str(len(rows) - 1))
    return "\n".join(f"\t[{i:>{idx}}]" + (f"[{t}]" if tagged else "") + f" 0x{0x7FF600000000 + i * 0x1111:012X} {n:>{w}}{off}" for i, (t, n, off) in enumerate(rows))
PLUGINS = "PLUGINS:\n\tLight: 1\tRegular: 3\tTotal: 4\n\t[ 0]     Skyrim.esm\n\t[ A]     Patch.esp\n\t[ B]     Quest Mod.esp\n\t[FE:  1] Light.esl\n"
REGISTERS = 'REGISTERS:\n\tRAX 0x7FF612345678     (TESObjectREFR*) "Guard" [0x0A001234] ("Patch.esp")\n\t\tFormType: Reference (61)\n\tRCX 0x0000000000001ABC (FormID 0x1ABC -> TESForm* 0x7FF600001ABC)\n\tRDX 0x00007FF600002222 (TESObjectREFR*) "Nested"\n\t\t\tFile: "Quest Mod.esp"\n\t\t\tFormID: 0xFE001ABC\n'
def crash_log(call_stack, plugins=PLUGINS, registers=REGISTERS):
    return (f'CrashLoggerSSE v1.27.0\nUnhandled exception "EXCEPTION_ACCESS_VIOLATION" at 0x7FF6A1B2C3D4 SkyrimSE.exe+0D2B8D8\n\nSYSTEM SPECS:\n\tOS: Microsoft Windows 11\n\tCPU: Example\n\tDriver: Nvidia.dll+0000AA\n\n{call_stack}\n\n{registers}\nSTACK:\n\t[RSP+0] 0x1 Plain\n\nMODULES:\n\tSkyrimSE.exe 0x7FF600000000\n\tCool.dll     0x7FFB33330000\n\n{plugins}')
HYBRID = "CALL STACK ([P]robable / [S]tack scan):\n" + frames([("P", "SkyrimSE.exe", "+0D2B8D8"), ("P", "kernel32.dll", "+0012345"), ("S", "Cool.dll", "+0001234"), ("P", "Third.dll", "+000AAAA"), ("S", "Other.dll", "+0000010")])
CRASH_LOG = crash_log(HYBRID)
TIB_FALLBACK = "CALL STACK (HYBRID):\n\tFAILED TO READ TIB\nPROBABLE CALL STACK:\n" + frames([(None, "SkyrimSE.exe", "+0D2B8D8"), (None, "Cool.dll", "+0001234")], tagged=False)
SCAN_ONLY = "RECONSTRUCTED CALL STACK (STACK SCAN):\n" + frames([(None, "SkyrimSE.exe", "+0D2B8D8"), (None, "Cool.dll", "+0001234")], tagged=False)
DLL_BYTES = b"MZ fake CocOnLoad.dll"
HEADER_OK = {"status": "HEADER_OK", "compatible": True, "reason": "valid runtime independence declaration", "address_library_independent": True, "signature_independent": False, "exact_runtime_match": False, "runtime_versions": ["0x01000000", "0x01000000"]}
COMMIT = "7b27b1c44659d5e67e94e733d0800eda02b6ac49"
class WorldQaSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
    def make_mods(self):
        spec = {"ModA": ["SKSE/Plugins/Cool.dll"], "ModB": ["SKSE/Plugins/cool.dll", "Patch.esp"], "ModC": ["SKSE/Plugins/Other.dll"], "ModD": ["Light.esl"], "ModF": ["optional/Third.dll"], "ModE": ["SKSE/Plugins/Third.dll", "Quest Mod.esp", "Tool.exe"]}
        for mod, files in spec.items():
            for rel in files:
                p = self.mo2 / "mods" / mod / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"x")
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "# header\n+ModA\n-ModC\n+ModB\n+ModD\n+ModF\n+ModE\n")
class ProfileIniSmoke(WorldQaSmoke):
    def test_override_lifecycle_and_recovery(self):
        ini, prefs = self.ctx.profile_dir / "Skyrim.ini", self.ctx.profile_dir / "SkyrimPrefs.ini"
        sidecars = lambda: [p.name for p in ini.parent.glob("*.modops-worldqa*")]
        with wq.ProfileIni(ini, wq.ini_overrides()["Skyrim.ini"]): self.assertTrue(ini.is_file())
        self.assertEqual((False, []), (ini.exists(), sidecars()))
        original = b"[General]\r\nsLanguage=ENGLISH\r\n\r\n[Papyrus]\r\nbEnableLogging=0\r\n"
        ini.write_bytes(original)
        with self.assertRaises(RuntimeError), wq.ProfileIni(ini, wq.ini_overrides()["Skyrim.ini"]):
            text = ini.read_text(encoding="utf-8")
            self.assertTrue("sStartingConsoleCommand" not in text and "bEnableLogging = 1" in text and "sLanguage=ENGLISH" in text)
            raise RuntimeError("probe crashed")
        self.assertEqual((original, []), (ini.read_bytes(), sidecars()))
        raw = b"[Papyrus]\nbEnableLogging=0\n"
        ini.write_bytes(raw)
        for name, settings in wq.ini_overrides().items(): wq.ProfileIni(self.ctx.profile_dir / name, settings).__enter__()
        self.assertTrue("bEnableLogging = 1" in ini.read_text(encoding="utf-8") and prefs.is_file())
        self.assertEqual(["Skyrim.ini", "SkyrimPrefs.ini"], wq.restore_stale_overrides(self.ctx.profile_dir))
        self.assertEqual((raw, False, []), (ini.read_bytes(), prefs.exists(), wq.restore_stale_overrides(self.ctx.profile_dir)))
        wq.ProfileIni(ini, {("Papyrus", "bEnableLogging"): "1"}).__enter__()
        with wq.ProfileIni(ini, {("General", "sLanguage"): "FRENCH"}): self.assertIn("bEnableLogging=0", ini.read_text(encoding="utf-8"))
        self.assertEqual(raw, ini.read_bytes())
    def test_write_and_rollback_failures(self):
        ini, raw, real, failed = self.ctx.profile_dir / "Skyrim.ini", b"[Papyrus]\nbEnableLogging=0\n", Path.write_bytes, []
        ini.write_bytes(raw)
        def truncating(path, data):
            if path.name == "Skyrim.ini" and not failed:
                failed.append(path)
                real(path, data[:5])
                raise OSError("disk full")
            return real(path, data)
        with mock.patch.object(Path, "write_bytes", truncating), self.assertRaises(OSError) as raised: wq.ProfileIni(ini, wq.ini_overrides()["Skyrim.ini"]).__enter__()
        self.assertNotIsInstance(raised.exception, wq.RestoreFailed)
        self.assertEqual((raw, []), (ini.read_bytes(), [p.name for p in ini.parent.glob("*.modops-worldqa*")]))
        with mock.patch.object(Path, "write_bytes", lambda p, d: (_ for _ in ()).throw(OSError("locked")) if p.name == "Skyrim.ini" else real(p, d)), self.assertRaises(wq.RestoreFailed): wq.ProfileIni(ini, wq.ini_overrides()["Skyrim.ini"]).__enter__()
        self.assertEqual((["Skyrim.ini"], raw), (wq.restore_stale_overrides(self.ctx.profile_dir), ini.read_bytes()))
class ScenarioSmoke(unittest.TestCase):
    def test_qa_ini_overrides(self):
        overrides = wq.ini_overrides()
        self.assertEqual({("Papyrus", "bEnableLogging"): "1", ("Interface", "bShowTutorials"): "0"}, overrides["Skyrim.ini"])
        prefs = overrides["SkyrimPrefs.ini"]
        self.assertEqual(("0", "0"), (prefs[("MAIN", "bSaveOnTravel")], prefs[("MAIN", "bSaveOnRest")]))
        self.assertTrue(float(prefs[("SaveGame", "fAutosaveEveryXMins")]) > 1000 and not any(k[1].casefold() == "slocalsavepath" for s in overrides.values() for k in s))
class QaModSmoke(WorldQaSmoke):
    def setUp(self):
        super().setUp()
        self.source, self.built = self.base / "ModOpsQACoc.cpp", self.base / "ModOpsQACoc.dll"
        self.source.write_bytes(b"synthetic pinned plugin source")
        self.built.write_bytes(DLL_BYTES)
        self.pin()
        for p in (mock.patch.object(wq, "QA_COC_SOURCE", self.source), mock.patch.object(wq, "QA_COC_BUILT_DLL", self.built), mock.patch.object(stability, "parse_skse_version", return_value=dict(HEADER_OK))):
            p.start()
            self.addCleanup(p.stop)
    pin = lambda self, **changes: modops.write_json(self.base / "catalog.json", {"schema": "modops.modlist-catalog.v1", "entries": [], "qa_tools": {wq.COC_TOOL: {"upstream_commit": wq.QA_COC_UPSTREAM_COMMIT, "commonlib_commit": wq.QA_COC_COMMONLIB_COMMIT, "dll_sha256": hashlib.sha256(DLL_BYTES).hexdigest(), "source_sha256": hashlib.sha256(self.source.read_bytes()).hexdigest(), **changes}}})
    mod = property(lambda self: self.mo2 / "mods" / wq.COC_MOD)
    def test_install_repair_offline_and_extra_file_guard(self):
        with mock.patch.object(modops, "download_verified", side_effect=AssertionError("network prohibited")): info = wq.ensure_qa_mod(self.ctx)
        self.assertEqual((DLL_BYTES, [wq.COC_DLL], wq.COC_MOD, COMMIT, "HEADER_OK", True), ((self.mod / wq.COC_DLL).read_bytes(), [x.relative_to(self.mod).as_posix() for x in self.mod.rglob("*") if x.is_file()], info["mod"], info["commit"], info["header"]["status"], info["header"]["address_library_independent"]))
        (self.mod / wq.COC_DLL).write_bytes(b"tampered")
        wq.ensure_qa_mod(self.ctx)
        self.assertEqual(DLL_BYTES, (self.mod / wq.COC_DLL).read_bytes())
        (self.mod / "SKSE" / "Plugins" / "extra.dll").write_bytes(b"rogue")
        with self.assertRaisesRegex(wq.QaToolError, "unexpected file"): wq.ensure_qa_mod(self.ctx)
    def test_refusals_before_installing(self):
        for path in (self.source, self.built):
            with self.subTest(path=path.name):
                genuine = path.read_bytes()
                path.write_bytes(b"not what the catalogue pins")
                with self.assertRaisesRegex(wq.QaToolError, "SHA256 mismatch"): wq.ensure_qa_mod(self.ctx)
                self.assertFalse(self.mod.exists())
                path.write_bytes(genuine)
        for label, changes in (("wrong source commit", {"upstream_commit": "7b27b1c4"}), ("wrong CommonLib", {"commonlib_commit": "wrong"}), ("bad DLL hash", {"dll_sha256": "abc"}), ("bad source hash", {"source_sha256": None})):
            with self.subTest(label=label):
                self.pin(**changes)
                with self.assertRaises(wq.QaToolError): wq.ensure_qa_mod(self.ctx)
        modops.write_json(self.base / "catalog.json", {"schema": "modops.modlist-catalog.v1", "entries": []})
        with self.assertRaises(wq.QaToolError): wq.ensure_qa_mod(self.ctx)
        self.pin()
        with mock.patch.object(stability, "parse_skse_version", return_value={"status": "HEADER_BAD", "compatible": False, "reason": "bad"}), self.assertRaisesRegex(wq.QaToolError, "HEADER_BAD"): wq.ensure_qa_mod(self.ctx)
        self.built.unlink()
        with self.assertRaisesRegex(wq.QaToolError, "missing"): wq.ensure_qa_mod(self.ctx)
        self.assertFalse(self.mod.exists())
    def test_modlist_profile_files_write_profile_and_prune(self):
        profile, modlist, qa = self.ctx.profile_dir, self.ctx.profile_dir / "modlist.txt", wq.COC_MOD
        with self.assertRaises(FileNotFoundError): wq.QaModList(modlist).__enter__()
        self.assertFalse(modlist.exists() or list(profile.glob("*.modops-worldqa*")))
        for orig, exp in ((f"# header\r\n+ModA\r\n-ModC\r\n", f"# header\r\n+{qa}\r\n+ModA\r\n-ModC\r\n"), (f"+ModA\n-{qa}\n+ModB\n", f"+{qa}\n+ModA\n+ModB\n"), ("# header", f"# header\n+{qa}\n"), (f"# header\n+{qa}\n+ModA\n", f"# header\n+{qa}\n+ModA\n")):
            with self.subTest(orig=orig):
                modlist.write_bytes(orig.encode())
                with wq.QaModList(modlist): self.assertEqual(exp, modlist.read_bytes().decode())
                self.assertEqual(orig.encode(), modlist.read_bytes())
        originals = {"modlist.txt": b"# h\n+ModA\n", "plugins.txt": b"*A.esp\n"}
        for name, data in originals.items(): (profile / name).write_bytes(data)
        with self.assertRaises(RuntimeError), wq.ProfileFile(profile / "plugins.txt"), wq.QaModList(modlist):
            for name in originals: (profile / name).write_bytes(b"MO2 rewrote this")
            raise RuntimeError("probe crashed")
        self.assertEqual((originals, []), ({n: (profile / n).read_bytes() for n in originals}, [p.name for p in profile.glob("*.modops-worldqa*")]))
        wq.ProfileFile(profile / "plugins.txt").__enter__()
        wq.QaModList(modlist).__enter__()
        self.assertTrue(qa in modlist.read_text(encoding="utf-8") and wq.restore_stale_overrides(profile) == ["modlist.txt", "plugins.txt"])
        self.assertEqual((originals, []), ({n: (profile / n).read_bytes() for n in originals}, wq.restore_stale_overrides(profile)))
        wq.ensure_qa_mod(self.ctx)
        for name in ("Base", "Keep", "Stray"): (self.mo2 / "mods" / name).mkdir()
        available, _ = modops.write_profile(self.ctx, [self.entry("Base")])
        self.assertTrue(available == ["Base"] and wq.QA_MOD_PREFIX not in modlist.read_text(encoding="utf-8"))
        with mock.patch("builtins.print"): report = modops.prune(self.ctx, [self.entry("Base"), self.entry("Keep")], archives=False)
        self.assertEqual((["Stray"], True), (report["mods"], (self.mod / wq.COC_DLL).is_file()))
    def test_skse_log_evidence(self):
        loaded, init = "plugin ModOpsQACoc.dll (00000001 ModOpsQACoc 01000010) loaded correctly (handle 7)", "SKSE64 runtime: initialize (version = 2.3.1 01070680 01DC0000)\n"
        other, rejected = "plugin Other.dll (00000001 Other 00000001) loaded correctly (handle 1)\n", "plugin ModOpsQACoc.dll (00000001 ModOpsQACoc 01000010) reported as incompatible during load 0 (handle 0)"
        log, since = self.ini / "SKSE" / "skse64.log", time.time() - 100
        log.parent.mkdir(parents=True, exist_ok=True)
        for label, text, exp in (("loaded", init + "checking plugin C:\\Data\\SKSE\\Plugins\\ModOpsQACoc.dll\n" + loaded + "\n", True), ("absent", init + other, False), ("rejected", init + rejected + "\n", False), ("prev_only", init + loaded + "\n" + init + other, False)):
            with self.subTest(label):
                log.write_text(text, encoding="utf-8")
                res = wq.coc_plugin_evidence(self.ctx, since)
                self.assertEqual((exp, loaded if exp else None), (res["loaded"], res["line"]))
        log.write_text(init + rejected + "\n", encoding="utf-8")
        self.assertEqual([rejected], wq.coc_plugin_evidence(self.ctx, since)["rejected_lines"])
        log.write_text(init + loaded + "\n", encoding="utf-8")
        os.utime(log, (since - 50, since - 50))
        self.assertFalse(wq.coc_plugin_evidence(self.ctx, since)["loaded"])
        log.unlink()
        self.assertFalse(wq.coc_plugin_evidence(self.ctx, since)["loaded"])
class GuardSmoke(unittest.TestCase):
    def sender(self, foreground):
        events, sleeps = [], []
        s = wq.InputSender(4242, foreground_pid=lambda: foreground, send_scan=lambda c, up: events.append(("key", c, up)),
                           send_mouse=lambda dx, dy: events.append(("mouse", dx, dy)), sleep=sleeps.append)
        s.sleeps = sleeps
        return s, events
    def popup_sender(self, popups):
        state, events = {"reads": 0, "popups": list(popups)}, []
        def foreground():
            state["reads"] += 1
            if state["popups"] and state["reads"] % 40 == 0:
                state["popup_left"], state["popup_pid"] = 3, state["popups"].pop(0)
            if state.get("popup_left"):
                state["popup_left"] -= 1
                return state["popup_pid"]
            return 4242
        return wq.InputSender(4242, foreground_pid=foreground, send_scan=lambda c, up: events.append(("key", c, up, state.get("popup_left"))),
                              send_mouse=lambda dx, dy: events.append(("mouse", dx, dy, state.get("popup_left"))), sleep=lambda _: None), events
    def test_foreground_guards_and_walk_popups(self):
        sender, events = self.sender(999)
        for fn in (lambda: sender.key("W"), lambda: sender.mouse(100, 0), lambda: sender.chord(["W", "LShift"], 100)):
            with self.assertRaises(wq.ForegroundLost): fn()
        self.assertEqual(([], 0), (events, sender.sent))
        s_none, ev_none = self.sender(None)
        with self.assertRaises(wq.ForegroundLost): s_none.key("W")
        self.assertEqual(([], (True, 0, [])), (ev_none, tuple(wq.walk_phase(sender, 30, lambda: False)[k] for k in ("refused", "actions")) + (events,)))
        s_pop, ev_pop = self.popup_sender([555])
        res = wq.walk_phase(s_pop, wq.WALK_SECONDS, lambda: False)
        self.assertEqual(("DONE", False, 1, 555), (res["status"], res["refused"], len(res["interruptions"]), res["interruptions"][0]["thief_pid"]))
        self.assertFalse([e for e in ev_pop if e[0] == "key" and e[2] is False and e[3]])
        s_many, _ = self.popup_sender([555] * (wq.WALK_MAX_INTERRUPTIONS + 1))
        res = wq.walk_phase(s_many, max(20.0, wq.WALK_SECONDS), lambda: False)
        self.assertEqual(("NOT_FOREGROUND", wq.WALK_MAX_INTERRUPTIONS), (res["status"], len(res["interruptions"])))
        s_fail, _ = self.popup_sender([555])
        res = wq.walk_phase(s_fail, wq.WALK_SECONDS, lambda: "PROCESS_EXIT" if s_fail.refused else False)
        self.assertEqual(("FAILED", "PROCESS_EXIT", []), (res["status"], res["failure"], res["interruptions"]))
        s_ok, ev_ok = self.sender(4242)
        res = wq.walk_phase(s_ok, wq.WALK_SECONDS, lambda: False)
        self.assertEqual(("DONE", {0x11}, False), (res["status"], {e[1] for e in ev_ok if e[0] == "key"}, "sprint" in [a["action"] for a in res["log"]]))
    def test_key_release_on_slice_loss_and_interrupts(self):
        sender, events = self.sender(4242)
        sender.key("W")
        self.assertEqual([("key", 0x11, False), ("key", 0x11, True)], events)
        sender, events = self.sender(4242)
        sender._foreground_pid = iter([4242, 4242, 4242, 999]).__next__
        with self.assertRaises(wq.ForegroundLost): sender.chord(["W", "LShift"], 2500)
        self.assertEqual([("key", 0x11, False), ("key", 0x2A, False), ("key", 0x2A, True), ("key", 0x11, True)], events)
        self.assertTrue(len(sender.sleeps) == 2 and all(s <= wq.HOLD_SLICE_MS / 1000 for s in sender.sleeps))
        for label, exc, setup, act, exp in (
            ("sleep_ki", KeyboardInterrupt, lambda s, ev: setattr(s, "_sleep", mock.Mock(side_effect=KeyboardInterrupt)), lambda s: s.key("W", 2500), [("key", 0x11, False), ("key", 0x11, True)]),
            ("mid_chord", wq.ForegroundLost, lambda s, ev: setattr(s, "_foreground_pid", iter([4242, 999]).__next__), lambda s: s.chord(["W", "LShift"], 100), [("key", 0x11, False), ("key", 0x11, True)]),
            ("rel_ki", KeyboardInterrupt, lambda s, ev: setattr(s, "_send_scan", lambda c, up: (_ for _ in ()).throw(KeyboardInterrupt) if (up and c == 0x2A) else ev.append(("key", c, up))), lambda s: s.chord(["W", "LShift"], 100), [("key", 0x11, False), ("key", 0x2A, False), ("key", 0x11, True)]),
            ("down_ki", KeyboardInterrupt, lambda s, ev: setattr(s, "_send_scan", lambda c, up: (ev.append(("key", c, up)), (_ for _ in ()).throw(KeyboardInterrupt) if not up else None)), lambda s: s.key("W"), [("key", 0x11, False), ("key", 0x11, True)])):
            with self.subTest(label=label):
                s, ev = self.sender(4242)
                setup(s, ev)
                with self.assertRaises(exc): act(s)
                self.assertEqual(exp, ev)
class CrashMappingSmoke(WorldQaSmoke):
    def test_parse_crash_log_and_map_to_mods(self):
        parsed = wq.parse_crash_log(CRASH_LOG)
        self.assertEqual((["SkyrimSE.exe", "kernel32.dll", "Third.dll", "Cool.dll", "Other.dll"], {"SkyrimSE.exe": "P", "kernel32.dll": "P", "Cool.dll": "S", "Third.dll": "P", "Other.dll": "S"}), (parsed["stack_modules"], parsed["stack_sources"]))
        for exp in ({"formid": "0A001234", "plugin": "Patch.esp"}, {"formid": "FE001ABC", "plugin": "Light.esl"}, {"formid": "00001ABC", "plugin": "Skyrim.esm"}): self.assertIn(exp, parsed["formids"])
        self.assertTrue({"Quest Mod.esp", "Patch.esp"} <= set(parsed["plugins"]) and not ({"Nvidia.dll", "Plain"} & set(parsed["stack_modules"])))
        self.assertIn({"formid": "0A001234", "plugin": "Patch.esp"}, wq.parse_crash_log(crash_log(HYBRID, plugins=""))["formids"])
        for log, src in ((crash_log(TIB_FALLBACK), "P"), (crash_log(SCAN_ONLY), "S")):
            p = wq.parse_crash_log(log)
            self.assertEqual((["SkyrimSE.exe", "Cool.dll"], src), (p["stack_modules"], p["stack_sources"]["Cool.dll"]))
        self.make_mods()
        m = wq.map_crash_to_mods(self.ctx, CRASH_LOG)
        self.assertEqual(("ModE", "dll:Third.dll", "P", "ModA", None, None, "ModB", "ModD"), (m["probable_mod"], m["via"], m["stack_source"], m["modules"]["Cool.dll"], m["modules"]["SkyrimSE.exe"], m["modules"]["Other.dll"], m["plugins"]["Patch.esp"], m["plugins"]["Light.esl"]))
        ms = wq.map_crash_to_mods(self.ctx, crash_log(SCAN_ONLY))
        self.assertEqual(("ModA", "S"), (ms["probable_mod"], ms["stack_source"]))
        idx = wq.ModIndex(self.ctx)
        self.assertEqual(["ModE"] * 3, [idx.winner(n) for n in ("Third.dll", "Tool.exe", "quest mod.ESP")])
        mf = wq.map_crash_to_mods(self.ctx, CRASH_LOG.replace("Cool.dll", "ntdll.dll").replace("Third.dll", "ucrtbase.dll").replace("Other.dll", "msvcp140.dll"))
        self.assertEqual(("ModB", "formid:0A001234:Patch.esp"), (mf["probable_mod"], mf["via"]))
        extra = self.mo2 / "overwrite" / "SKSE" / "Plugins" / "Third.dll"
        extra.parent.mkdir(parents=True)
        extra.write_bytes(b"x")
        self.assertEqual("overwrite", wq.map_crash_to_mods(self.ctx, CRASH_LOG)["probable_mod"])
class WorldSignalSmoke(WorldQaSmoke):
    STAMP = "[11/09/2026 - 01:00:00PM] "
    def append(self, text):
        log = self.ini / "Logs" / "Script" / "Papyrus.0.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("ab") as f: f.write(text.encode("utf-8"))
        return log
    def test_message_box_and_papyrus_signal_watch(self):
        for lines in ([], ["event=QA_MENU_OPEN_EVENT"], ["menu_blocked=true"], ["event=QA_MESSAGE_BOX_OPEN_EVENT_OTHER"]):
            with self.subTest(lines=lines), mock.patch.object(wq, "_coc_log_lines", return_value=lines):
                self.assertIsNone(wq.message_box_menu_evidence(self.ctx, 1))
        op, cl = "event=QA_MESSAGE_BOX_OPEN_EVENT tid=4", "event=QA_MESSAGE_BOX_CLOSE_EVENT tid=4"
        for lines, exp in (([op], True), ([op, cl], False), ([cl, op], True)):
            with self.subTest(lines=lines), mock.patch.object(wq, "_coc_log_lines", return_value=lines):
                val = wq.message_box_menu_evidence(self.ctx, 1)
                self.assertEqual((exp, op if exp else None), (bool(val), val["line"] if val else None))
        log = self.ini / "Logs" / "Script" / "Papyrus.0.log"
        new_watch = lambda: (log.unlink(missing_ok=True), wq.SignalWatch(self.ctx, 0))[1]
        watch = wq.SignalWatch(self.ctx, 0)
        for chunk, exp in ((None, False), (self.STAMP + "Papyrus log opened (PC)\n", False), (self.STAMP + "VM is freezing...\n", False), (self.STAMP + "VM is thawing...\n", True)):
            if chunk: self.append(chunk)
            self.assertEqual(exp, watch.poll())
        watch = new_watch()
        self.append(self.STAMP + "VM is thawing...\n" + self.STAMP + "VM is freezing...\n")
        self.assertFalse(watch.poll())
        self.append(self.STAMP + "VM is thawing...\n")
        self.assertTrue(watch.poll())
        watch = new_watch()
        self.append(self.STAMP + "VM is freezing...\n" + self.STAMP + "VM is thaw")
        self.assertEqual((False, log.stat().st_size), (watch.poll(), watch.offset))
        self.append("ing...\n")
        self.assertTrue(watch.poll() and watch.poll())
        self.assertEqual((log.stat().st_size, ["freezing", "thawing"]), (watch.offset, [e["marker"] for e in watch.events]))
        watch = new_watch()
        self.append((self.STAMP + "VM is freezing...\n" + self.STAMP + "VM is thawing...\n") * 2)
        watch.poll()
        ev = watch.evidence()
        self.assertEqual((True, 4, self.STAMP.strip() + " VM is freezing...", True), (ev["done"], len(ev["events"]), ev["events"][0]["line"], "t" in ev["events"][0]))
        watch = new_watch()
        self.append(self.STAMP + "VM is freezing...\n")
        self.assertFalse(watch.poll())
        log.write_text("x\n", encoding="utf-8")
        self.assertFalse(watch.poll())
        self.append(self.STAMP + "VM is thawing...\n")
        self.assertFalse(watch.poll())
        log.write_text("VM is freezing...\nVM is thawing...\n", encoding="utf-8")
        os.utime(log, (1000, 1000))
        self.assertEqual((False, True), (wq.SignalWatch(self.ctx, 2000).poll(), wq.SignalWatch(self.ctx, 500).poll()))
        launched = dt.datetime(2026, 11, 9, 13, 0, 0).timestamp() - 5
        log.write_text("[11/09/2026 - 01:00:00PM] VM is freezing...\n[11/09/2026 - 01:00:42PM] VM is thawing...\nVM is freezing...\n", encoding="utf-8")
        os.utime(log, (launched + 100, launched + 100))
        watch = wq.SignalWatch(self.ctx, launched)
        self.assertEqual((True, [5.0, 47.0, None]), (watch.poll(), [e["line_t"] for e in watch.events]))
def dist(options, choice, p):
    rest = (1 - p) / (len(options) - 1)
    return {o: (p if o == choice else rest) for o in options}
def wait_for(condition, timeout=10):
    end = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > end:
            raise AssertionError("timed out waiting for the advisor worker")
        threading.Event().wait(0.005)
class FakeSystemOne:
    SCREENS, ACTIONS = tuple(wq.ADVISOR_QUESTIONS["screen"]["criteria"]), tuple(wq.ADVISOR_QUESTIONS["action"]["criteria"])
    def __init__(self, *, status="ready", script=None, gate=None, outcome="answers", **answer):
        self.status, self.gate, self.outcome = status, gate, outcome
        self.defaults = {"screen": "in_world", "screen_p": 0.9, "action": "none", "action_p": 0.9, "render_defect": 0.1, "error_text": 0.1, **answer}
        self.script, self.calls, self.started = list(script or []), [], threading.Event()
    def state(self):
        return self.status
    def evaluate(self, state, questions, images=None):
        self.calls.append({"state": state, "questions": questions, "images": images})
        self.started.set()
        if self.gate: self.gate.wait(10)
        if self.outcome == "none": return None
        if self.outcome == "raise": raise RuntimeError("boom")
        a = {**self.defaults, **(self.script.pop(0) if self.script else {})}
        return {"screen": {"type": "choice", "choice": a["screen"], "probabilities": dist(self.SCREENS, a["screen"], a["screen_p"])}, "render_defect": {"type": "noul", "noul": a["render_defect"]}, "error_text": {"type": "noul", "noul": a["error_text"]}, "action": {"type": "choice", "choice": a["action"], "probabilities": dist(self.ACTIONS, a["action"], a["action_p"])}}
class LiveAdvisorSmoke(unittest.TestCase):
    def advisor(self, client, **kw):
        adv = wq.LiveAdvisor(client, **kw)
        adv.start()
        self.addCleanup(adv.join, 5)
        self.addCleanup(adv.stop)
        return adv
    def judge(self, adv, n=1, path="a.png", **state):
        self.assertTrue(adv.submit(path, {"stage": "walk", "seconds_since_launch": 1.0, "controller_signal": "menu_settled", "walk_action": None, **state}))
        wait_for(lambda: adv.completed >= n)
    def test_recording_schema_dropping_scratch_and_cap(self):
        client = FakeSystemOne(script=[{"screen": "loading_screen", "render_defect": 0.25}, {}])
        adv = self.advisor(client, clock=iter([0.0, 0.5, 1.0, 3.0]).__next__)
        self.judge(adv, 1, "one.png", stage="main_menu_wait", seconds_since_launch=7.5)
        self.judge(adv, 2, "two.png")
        adv.stop()
        adv.join(5)
        ev = adv.evidence()
        first, summary, asked = ev["calls"][0], ev["summary"], client.calls[0]
        self.assertEqual((7.5, "main_menu_wait", "menu_settled", "one.png", 0.5, "loading_screen", 0.25, "none", None, 2, 0, 1.25, 2.0, 0, ["one.png"]), (first["t"], first["stage"], first["controller_signal"], first["screenshot"], first["latency_s"], first["answers"]["screen"]["choice"], first["answers"]["render_defect"], first["answers"]["action"]["choice"], first["action_taken"], summary["calls"], summary["unverified"], summary["median_latency_s"], summary["max_latency_s"], summary["actions_taken"], asked["images"]))
        self.assertAlmostEqual(0.9, first["answers"]["screen"]["probabilities"]["loading_screen"], 4)
        self.assertEqual(({"screen": "choice", "render_defect": "noul", "error_text": "noul", "action": "choice"}, {"main_menu", "loading_screen", "in_world", "message_box", "console_open", "black_or_frozen", "other_window"}, {"none", "wait", wq.ENTER_ACTION}), ({k: v["type"] for k, v in asked["questions"].items()}, set(asked["questions"]["screen"]["criteria"]), set(asked["questions"]["action"]["criteria"])))
        gate = threading.Event()
        c_drop = FakeSystemOne(gate=gate)
        adv = self.advisor(c_drop)
        with tempfile.TemporaryDirectory() as tmp:
            files = {n: Path(tmp) / n for n in ("f1.png", "f2.png", "f3.png", "report.png", "s_late.png", "r_late.png")}
            for p in files.values(): p.write_bytes(b"png")
            adv.submit(files["f1.png"], {"stage": "walk"}, scratch=True)
            wait_for(c_drop.started.is_set)
            self.assertTrue(adv.wants_frame())
            adv.submit(files["f2.png"], {"stage": "walk"}, scratch=True)
            self.assertFalse(adv.wants_frame())
            adv.submit(files["f3.png"], {"stage": "walk"}, scratch=True)
            adv.submit(files["report.png"], {"stage": "walk"})
            gate.set()
            wait_for(lambda: adv.completed >= 2)
            self.assertEqual(([str(files["f1.png"]), str(files["report.png"])], [False, False, True, True], 2), ([c["images"][0] for c in c_drop.calls], [files[k].exists() for k in ("f2.png", "f3.png", "report.png", "f1.png")], adv.evidence()["summary"]["frames_dropped"]))
            adv.stop()
            self.assertFalse(adv.submit(files["s_late.png"], {"stage": "walk"}, scratch=True) or adv.submit(files["r_late.png"], {"stage": "walk"}))
            self.assertEqual((False, True), (files["s_late.png"].exists(), files["r_late.png"].exists()))
        c_cap = FakeSystemOne()
        with mock.patch.object(wq, "ADVISOR_MAX_CALLS", 4):
            adv, accepted = self.advisor(c_cap), 0
            for i in range(10):
                if adv.submit(f"{i}.png", {"stage": "walk"}):
                    accepted += 1
                    wait_for(lambda: adv.completed >= accepted)
            self.assertFalse(adv.accepting())
        self.assertEqual((4, 4, 4), (accepted, len(c_cap.calls), adv.evidence()["summary"]["calls"]))
    def test_studio_client_ready_or_systemone_fallback(self):
        for state in ("ready", "down", "raise", "missing"):
            with self.subTest(state=state), tempfile.TemporaryDirectory() as tmp, mock.patch.dict(wq.sys.modules), mock.patch.object(wq.sys, "path", list(wq.sys.path)), mock.patch.object(wq, "studio_root", return_value=Path(tmp)), mock.patch("modops_models.systemone_client", return_value="fallback") as fallback:
                [wq.sys.modules.pop(name, None) for name in ("studio", "studio.systemone")]
                if state != "missing":
                    (pkg := Path(tmp, "studio")).mkdir()
                    (pkg / "__init__.py").write_text("", encoding="utf-8")
                    (pkg / "systemone.py").write_text("class SystemOneClient:\n    def state(self):\n        " + ("raise RuntimeError('boom')" if state == "raise" else f"return {state!r}") + "\n", encoding="utf-8")
                client = wq._studio_client()
                if state == "ready": self.assertEqual(("SystemOneClient", 0), (type(client).__name__, fallback.call_count))
                else: self.assertEqual("fallback", client), fallback.assert_called_once_with(require_vision=True, auto_start=True)
    def test_unavailable_unverified_and_flagged_summaries(self):
        idle_ev = wq.LiveAdvisor(FakeSystemOne()).evidence()["summary"]
        self.assertEqual((False, 0), (idle_ev["available"], idle_ev["calls"]))
        for status in ("down", "busy"):
            with self.subTest(status=status):
                client = FakeSystemOne(status=status)
                adv = self.advisor(client)
                adv.join(5)
                self.assertFalse(adv.submit("a.png", {"stage": "walk"}) or adv.running)
                ev = adv.evidence()
                self.assertEqual(([{"label": "SYSTEMONE_UNVERIFIED", "reason": f"System One is {status}"}], False, 0, 0, [], []), (ev["calls"], ev["summary"]["available"], ev["summary"]["calls"], ev["summary"]["unverified"], ev["summary"]["flagged"], client.calls))
        with mock.patch.object(wq, "_studio_client", side_effect=ImportError("no studio")):
            adv = self.advisor(None)
            adv.join(5)
        self.assertEqual("ImportError: no studio", adv.evidence()["calls"][0]["reason"])
        for outcome in ("none", "raise", "malformed"):
            with self.subTest(outcome=outcome):
                client = FakeSystemOne(outcome="answers" if outcome == "malformed" else outcome)
                if outcome == "malformed": client.evaluate = lambda *a, **k: {"screen": {"choice": "in_world"}}
                adv = self.advisor(client)
                self.judge(adv)
                self.assertIsNone(adv.claim_enter())
                ev = adv.evidence()
                self.assertEqual(("SYSTEMONE_UNVERIFIED", None, 1, 1), (ev["calls"][0]["label"], ev["calls"][0]["answers"], ev["summary"]["calls"], ev["summary"]["unverified"]))
        adv = self.advisor(FakeSystemOne(script=[{"render_defect": 0.6}, {"error_text": 0.59}, {"screen": "message_box"}, {"screen": "black_or_frozen"}, {"screen": "other_window"}, {"screen": "console_open"}, {"error_text": 0.7}]))
        for n, sig in enumerate(["menu_settled", "world_signal", "menu_settled", "world_signal", "walk_start", "walk_end", "data_loaded"], 1):
            self.judge(adv, n, f"{n}.png", controller_signal=sig)
        adv.frame_failed("SCREENSHOT_TOO_LARGE")
        adv.frame_failed("SCREENSHOT_TOO_LARGE")
        ev = adv.evidence()["summary"]
        self.assertEqual(({"SCREENSHOT_TOO_LARGE": 2}, {0: ["render_defect"], 3: ["screen:black_or_frozen"], 4: ["screen:other_window"], 6: ["error_text"]}), (ev["frame_failures"], {f["index"]: f["reasons"] for f in ev["flagged"]}))
    def test_enter_offers_caps_staleness_and_stop(self):
        enter = {"screen": "message_box", "screen_p": 0.9, "action": wq.ENTER_ACTION, "action_p": 0.9}
        for label, change, offered in (("all", {}, True), ("threshold", {"screen_p": 0.8, "action_p": 0.8}, True), ("low_act", {"action_p": 0.79}, False), ("low_scr", {"screen_p": 0.79}, False), ("wait", {"action": "wait"}, False), ("none", {"action": "none"}, False), ("in_world", {"screen": "in_world"}, False), ("console", {"screen": "console_open"}, False)):
            with self.subTest(label):
                adv = self.advisor(FakeSystemOne(**{**enter, **change}))
                self.judge(adv)
                self.assertEqual(offered, adv.claim_enter() is not None)
        for confirm in ("ENTER_SENT", "ENTER_INTERRUPTED"):
            with self.subTest(confirm=confirm):
                adv = self.advisor(FakeSystemOne(**enter))
                for n in range(1, 6):
                    self.judge(adv, n)
                    rec = adv.claim_enter()
                    self.assertEqual(n <= 3, rec is not None)
                    if rec: adv.confirm_action(rec, confirm)
                self.assertEqual(3, adv.evidence()["summary"]["actions_taken"])
        adv = self.advisor(FakeSystemOne(**enter))
        self.judge(adv)
        rec = adv.claim_enter()
        self.assertIsNone(adv.claim_enter())
        adv.confirm_action(rec, "REFUSED_NOT_FOREGROUND")
        self.assertEqual((0, "REFUSED_NOT_FOREGROUND"), (adv.evidence()["summary"]["actions_taken"], adv.evidence()["calls"][0]["action_taken"]))
        adv = self.advisor(FakeSystemOne(script=[enter, {}]))
        self.judge(adv, 1)
        self.judge(adv, 2)
        self.assertIsNone(adv.claim_enter())
        adv = self.advisor(FakeSystemOne(**enter))
        self.judge(adv, stage="world_wait")
        self.assertEqual((None, "message_box"), (adv.claim_enter(), adv.evidence()["calls"][0]["answers"]["screen"]["choice"]))
        adv = self.advisor(FakeSystemOne(**enter))
        self.judge(adv)
        with mock.patch.object(wq, "ADVISOR_ACT_MAX_AGE", -1): self.assertIsNone(adv.claim_enter())
        self.assertEqual("STALE_NOT_SENT", adv.evidence()["calls"][0]["action_taken"])
        gate = threading.Event()
        c_slow = FakeSystemOne(gate=gate, **enter)
        with mock.patch.object(wq, "ADVISOR_ACT_MAX_AGE", 0.05):
            adv = self.advisor(c_slow)
            adv.submit("slow.png", {"stage": "walk"})
            wait_for(c_slow.started.is_set)
            time.sleep(0.1)
            gate.set()
            wait_for(lambda: adv.completed >= 1)
            self.assertIsNone(adv.claim_enter())
        self.assertEqual("STALE_NOT_SENT", adv.evidence()["calls"][0]["action_taken"])
        adv = self.advisor(FakeSystemOne(**enter))
        self.judge(adv)
        adv.stop()
        self.assertFalse(adv.claim_enter() or adv.submit("late.png", {"stage": "idle"}))
        adv.join(5)
        adv.evidence()
        self.assertFalse(adv.accepting() or adv.running)
        for hung in (False, True):
            gate = threading.Event()
            c_stop = FakeSystemOne(gate=gate, **enter)
            adv = wq.LiveAdvisor(c_stop) if hung else self.advisor(c_stop)
            if hung: adv.start()
            adv.submit("hung.png" if hung else "a.png", {"stage": "walk", "seconds_since_launch": 4.0})
            wait_for(c_stop.started.is_set)
            adv.stop()
            if hung:
                adv.join(0.05)
                ev = adv.evidence()
                gate.set()
                adv.join(5)
                call = ev["calls"][0]
                self.assertEqual((1, "SYSTEMONE_UNVERIFIED", "no answer before the join timeout", "hung.png", 4.0, (1, 1, True)), (adv.completed, call["label"], call["reason"], call["screenshot"], call["t"], (ev["summary"]["calls"], ev["summary"]["unverified"], ev["summary"]["worker_still_running"])))
                self.assertGreater(call["latency_s"], 0)
            else:
                gate.set()
                adv.join(5)
                self.assertEqual((1, None), (adv.completed, adv.claim_enter()))
class CaptureFramesSmoke(unittest.TestCase):
    def capture(self, rgb, width, height, **kw):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "frame.png"
        with mock.patch.object(wq.os, "name", "nt"), mock.patch.object(wq, "_thread_dpi_aware"), mock.patch.object(wq, "_skyrim_hwnd", return_value=1), mock.patch.object(wq, "_print_window", return_value=(width, height, rgb)):
            return wq.capture_window(4242, path, **kw), path
    def test_decimation_limits_and_blank(self):
        rgb = bytes(v for y in range(2) for x in range(4) for v in (x, y, 9))
        self.assertEqual((2, 1, bytes((0, 0, 9, 2, 0, 9))), wq._decimate(4, 2, rgb, 2))
        out_w, out_h, d = wq._decimate(5, 4, bytes(5 * 4 * 3), 2)
        self.assertEqual((2, 2, 12), (out_w, out_h, len(d)))
        out, path = self.capture(rgb, 4, 2, max_width=2)
        raw = path.read_bytes()
        self.assertEqual((str(path), [2, 1], [16, 9], 2304, (2, 1), True),
                         (out["path"], out["size"], out["image"]["grid_size"], out["image"]["sample_count"], (int.from_bytes(raw[16:20], "big"), int.from_bytes(raw[20:24], "big")), out["image"]["spread_luma"] > 0))
        out_big, p_big = self.capture(rgb, 4, 2, max_bytes=10)
        self.assertEqual(("SCREENSHOT_TOO_LARGE", False), (out_big["error"], p_big.exists()))
        self.assertEqual(({"error": "SCREENSHOT_BLANK"}, False), (lambda o, p: (o, p.exists()))(*self.capture(bytes([7]) * 12, 2, 2)))
class AdvisorWiringSmoke(WorldQaSmoke):
    def test_advisor_flags_and_cli(self):
        for block, flags, exp in (({"world_qa": {"advisor": True}}, {}, True), ({"world_qa": {"advisor": True}}, {"no_world_review": True}, False),
                                  ({"world_qa": {"advisor": True}}, {"world_review": True, "no_world_review": True}, False), ({"world_qa": {"advisor": False}}, {}, False),
                                  ({"world_qa": {"advisor": False}}, {"world_review": True}, True), ({}, {}, False), ({}, {"world_review": True}, True)):
            with self.subTest(block=block, flags=flags):
                modops.write_json(self.base / "catalog.json", {"schema": "modops.modlist-catalog.v1", "entries": [], **block})
                self.assertEqual(exp, wq.advisor_wanted(self.ctx, argparse.Namespace(**{"world_review": False, "no_world_review": False, **flags})))
        for bad in ({"advisor": "yes"}, ["advisor"]):
            modops.write_json(self.base / "catalog.json", {"schema": "modops.modlist-catalog.v1", "entries": [], "world_qa": bad})
            with self.assertRaises(modops.ModopsError):
                wq.advisor_wanted(self.ctx, argparse.Namespace(world_review=False, no_world_review=False))
        seen = []
        for argv, exp in ((["go"], (False, False)), (["go", "--no-world-review"], (False, True)), (["go", "--world-review"], (True, False))):
            with mock.patch.object(modops, "run_go", lambda args: seen.append(args) or 0):
                modops.main([*argv, "--profile", "Smoke"])
            self.assertEqual(exp, (seen[-1].world_review, seen[-1].no_world_review))
    def test_advisor_auto_on_ready_vision_node_and_arrival_settle(self):
        modops.write_json(self.base / "catalog.json", {"schema": "modops.modlist-catalog.v1", "entries": []})
        node = lambda vis, ready: lambda: [{"id": "n", "supports_vision": vis, "ready": ready}]
        for env, flags, nodes, exp in (("0", {}, node(True, True), True), ("0", {"no_world_review": True}, node(True, True), False), ("0", {}, node(False, True), False),
                                       ("0", {}, node(True, False), False), ("1", {}, node(True, True), False), ("0", {}, mock.Mock(side_effect=OSError), False)):
            with self.subTest(env=env, flags=flags), mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": env}):
                self.assertIs(exp, wq.advisor_wanted(self.ctx, argparse.Namespace(**{"world_review": False, "no_world_review": False, **flags}), nodes_fn=nodes))
        frame = lambda m, s: {"path": f"{m}.png", "image": {"mean_luma": m, "spread_luma": s, "grid_size": [16, 9], "grid": [m] * 144}}
        black, lit = frame(0.44, 3.45), frame(42.0, 26.0)
        cap, waits = mock.Mock(), mock.Mock(return_value=False)
        self.assertEqual(((lit, False), 0, 0), (wq._await_arrival_world_frame(lit, cap, waits), cap.call_count, waits.call_count))
        cap.side_effect = [black, None, lit]
        self.assertEqual(((lit, False), 3), (wq._await_arrival_world_frame(black, cap, waits), waits.call_count))
        last = frame(0.5, 3.4)
        cap.side_effect = [black, None, last]
        self.assertEqual((last, False), wq._await_arrival_world_frame(black, cap, waits, polls=3))
        self.assertEqual("NATIVE_SETUP_UNAVAILABLE", wq.protect_qa_player(None, last, cap, native=object())["reason"])
        cap.reset_mock()
        self.assertEqual(((black, True), 0), (wq._await_arrival_world_frame(black, cap, mock.Mock(return_value=True)), cap.call_count))
class ProbeFlowSmoke(WorldQaSmoke):
    def run_probe(self, *, pids, foreground=4242, signal=True, crash=None, dialog=None, calibrated=False, loaded=True, forbid_win32=False, dump_files=None, stop=None, walk_hook=None, coc=None, qa_error=None, stale=False, mo2_busy=False, coc_failure=None, advisor_client=None, settle=0, idle=0, flip_foreground_on_enter=False, report=False, ime_guard_factory=None, responsive=None, screenshots_override=None, protection_result=None, protection_hook=None, action_result=None, action_hook=None, restore_result=None, restore_hook=None, before_walk_hook=None, probe_kwargs=None, ctx_settings=None, budget=None, native_setup=None):
        calls, launched, flip = {"scan": [], "mouse": []}, {"yes": False}, {"lost": False}
        self.ctx.local_settings, self.ctx._go_launch_budget = ({} if ctx_settings is None else ctx_settings), budget
        profile = self.ctx.profile_dir
        for name, data in (("modlist.txt", b"# header\n+ModA\n-ModC\n"), ("plugins.txt", b"*A.esp\n")):
            if not (profile / name).exists(): (profile / name).write_bytes(data)
        self.original_lists = {name: (profile / name).read_bytes() for name in wq.PROFILE_LISTS}
        if stale:
            wq.ProfileFile(profile / "plugins.txt").__enter__()
            wq.QaModList(profile / "modlist.txt").__enter__()
        self.launch_lists, self.launches, self.watches, self.polls_at_data_loaded, self.protection_calls, self.startup_gate_calls = {}, [], [], [], [], []
        self.minidump = mock.Mock(return_value={"path": "skyrim.dmp"})
        popen = mock.Mock(return_value=mock.Mock(poll=mock.Mock(return_value=0)))
        fg_pid = lambda: 9999 if flip["lost"] else foreground
        def make_watch(_c, _s):
            w = types.SimpleNamespace(done=False, polls=0)
            w.poll = lambda: (setattr(w, "polls", w.polls + 1), setattr(w, "done", signal), w.done)[-1]
            w.evidence = lambda: {"done": w.done, "events": []}
            return (self.watches.append(w), w)[-1]
        def start(*_a, **_k):
            launched["yes"] = True
            self.launches.append(1)
            self.launch_lists = {n: (profile / n).read_bytes() for n in wq.PROFILE_LISTS}
            return popen.return_value
        def send_scan(*a):
            calls["scan"].append(a)
            if flip_foreground_on_enter and a == (wq.SCAN["Enter"], False):
                flip["lost"] = True
        def make_focus(pid, *, mode="verify"):
            evs, ev = [], lambda: {"lost_t": 0, "back_t": None, "thief_pid": fg_pid(), "thief_exe": "synthetic.exe", "owner_input": True, "action": "refused", "reason": "owner_input"}
            return types.SimpleNamespace(pid=pid, events=evs, is_front=lambda: fg_pid() == pid, wait=lambda **_kw: (evs.append(e := ev()), {"back": False, "failure": None, "event": e})[-1])
        make_ime = lambda pid: (last := {"status": "IME_UNVERIFIED", "pid": pid, "hwnd": None, "error": "FAKE_TEST_ONLY"}, types.SimpleNamespace(last=last, ensure=lambda **_kw: dict(last)))[-1]
        protect = lambda *a, **_kw: (self.protection_calls.append(a), protection_hook() if protection_hook else None, protection_result or {"status": "SENT", "command": "prepare"})[-1]
        native_mock = mock.Mock(cleanup=mock.Mock(return_value=[]), restore=mock.Mock(side_effect=lambda **_kw: (restore_hook() if restore_hook else None) or restore_result or {"status": "VERIFIED"}))
        if native_setup: native_setup(native_mock)
        real_sleep, vclk = time.sleep, [time.monotonic()]
        fake_sleep = (lambda s: vclk.__setitem__(0, vclk[0] + (0.002 if abs(float(s or 0) - 0.25) < 1e-6 else max(float(s or 0), 0.005)))) if advisor_client is None else (lambda s: (real_sleep(0.003), vclk.__setitem__(0, vclk[0] + min(0.002 if abs(float(s or 0) - 0.25) < 1e-6 else max(float(s or 0), 0.02), 0.15))))
        patches = [
            mock.patch("modops_worldqa_startup.await_action_startup_quiet", side_effect=lambda **kw: self.startup_gate_calls.append(len(self.protection_calls)) or {"status": "PASS"}),
            mock.patch("modops_ime.GameImeGuard", ime_guard_factory or make_ime),
            *[mock.patch.object(modops, k, v) for k, v in (("skyrim_running", lambda: launched["yes"]),)],
            *[mock.patch.object(stability, k, **kw) for k, kw in (
                ("FocusRecovery", dict(new=make_focus)), ("_skyrim_hwnd", dict(return_value=100)), ("_last_input_tick", dict(return_value=1000)),
                ("display_awake", dict(side_effect=lambda: contextlib.nullcontext(False))),
                ("desktop_isolation_status", dict(return_value={"thread_desktop": None, "input_desktop": None, "isolated": False})),
                ("_foreground_window_info", dict(side_effect=lambda: {"hwnd": 100 if fg_pid() == 4242 else 200, "pid": fg_pid(), "exe": "skyrimse.exe" if fg_pid() == 4242 else "other.exe", "class": "Skyrim" if fg_pid() == 4242 else "Other", "title": "Skyrim Special Edition" if fg_pid() == 4242 else "Other"})),
                ("skyrim_pids", dict(new=lambda **_k: pids() if launched["yes"] else set())), ("latest_crash", dict(new=lambda _c, after=None: crash if after is not None else None)),
                ("_data_loaded", dict(side_effect=lambda *a, **k: self.polls_at_data_loaded.append(self.watches[0].polls if self.watches else None) or loaded)),
                ("MENU_TIMEOUT", dict(new=0.05)), ("MENU_SETTLE", dict(new=0)), ("skyrim_dll_dialog", dict(return_value=dialog)), ("_dialog_dlls", dict(return_value=["Bad.dll"])),
                ("_foreground_skyrim", dict(side_effect=AssertionError("Skyrim must never be activated"))), ("_send_thread_dump_hotkey", dict(side_effect=AssertionError("no unguarded hotkey"))),
                ("_stall_evidence", dict(side_effect=AssertionError("stall evidence built in module"))), ("_process_cpu_seconds", dict(return_value=1.5)),
                ("_write_minidump", dict(new=self.minidump)), ("_thread_dump_files", dict(side_effect=dump_files, return_value=set())), ("stop_owned_skyrim", dict(new=stop or mock.Mock())))],
            *[mock.patch.object(wq, k, **kw) for k, kw in (
                ("NativeQAControl", dict(return_value=native_mock)), ("run_action_qa", dict(side_effect=lambda *a, **kw: (action_hook() if action_hook else None) or action_result or {"status": "PASS"})),
                ("protect_qa_player", dict(side_effect=protect)), ("_skyrim_hwnd", dict(return_value=100)),
                ("_foreground_hwnd", dict(side_effect=lambda: 100 if fg_pid() == 4242 else 200)),
                ("WORLD_SETTLE", dict(new=settle)), ("WORLD_TIMEOUT", dict(new=0.05)), ("DUMP_WAIT", dict(new=0.05)), ("WORLD_SIGNAL_CALIBRATED", dict(new=calibrated)),
                ("SignalWatch", dict(new=make_watch)), ("_foreground_pid", dict(side_effect=fg_pid)),
                ("ensure_qa_mod", dict(side_effect=qa_error, return_value={"mod": wq.COC_MOD, "commit": COMMIT, "header": dict(HEADER_OK)})),
                ("coc_plugin_evidence", dict(return_value=coc or {"loaded": True, "line": "plugin CocOnLoad.dll (00000001 CocOnLoad 01000010) loaded correctly (handle 7)", "rejected_lines": [], "log": "skse64.log"})),
                ("coc_log_tail", dict(return_value=["tail line"])), ("mo2_running", dict(return_value=mo2_busy)), ("coc_command_failure", dict(return_value=coc_failure)),
                ("_send_scan", dict(new=send_scan)), ("_send_mouse", dict(new=lambda *a: calls["mouse"].append(a))))],
            mock.patch.object(wq.time, "sleep", side_effect=fake_sleep), mock.patch.object(wq.time, "monotonic", side_effect=lambda: vclk[0]), mock.patch.object(wq.subprocess, "Popen", side_effect=start)]
        if responsive is not None: patches.append(mock.patch.object(wq, "owned_skyrim_window_hung", return_value=responsive))
        if forbid_win32: patches.append(mock.patch.object(wq.ctypes, "WinDLL", create=True, side_effect=AssertionError("no Win32 call on this path")))
        if walk_hook or before_walk_hook:
            real_walk = wq.walk_phase
            patches.append(mock.patch.object(wq, "walk_phase", lambda *a, **k: (before_walk_hook() if before_walk_hook else None, out := real_walk(*a, **k), walk_hook() if walk_hook else None, out)[-1]))
        with contextlib.ExitStack() as stack:
            for p in patches: stack.enter_context(p)
            result = (wq.world_qa if report else wq.live_world_probe)(self.ctx, walk_seconds=7, idle_seconds=idle, screenshots=(advisor_client is not None if screenshots_override is None else screenshots_override), review=advisor_client is not None, advisor_client=advisor_client, **(probe_kwargs or {}))
        return result, calls
    def assert_inis_restored(self):
        self.assertFalse(any((self.ctx.profile_dir / n).exists() for n in wq.PROFILE_INIS))
        self.assertEqual(([], self.original_lists), ([p.name for p in self.ctx.profile_dir.glob("*.modops-worldqa*")], {n: (self.ctx.profile_dir / n).read_bytes() for n in wq.PROFILE_LISTS}))
    def check_probe(self, exp=None, **kw):
        res, calls = self.run_probe(**kw)
        if exp: self.assertEqual(exp, (res["status"], res["reason"]))
        self.assert_inis_restored()
        return res, calls
    def test_in_game_message_box_paths(self):
        ev = {"open": True, "source": "MessageBoxMenu_open_close_event", "line": "opened"}
        with mock.patch.object(wq, "message_box_menu_evidence", return_value=ev), mock.patch.object(wq, "capture_window", return_value={"path": "message.png"}) as cap:
            res, calls = self.check_probe(("UNVERIFIED", "IN_GAME_MESSAGE_BOX"), pids=lambda: {4242}, forbid_win32=True)
        self.assertEqual(("message.png", 1, {"scan": [], "mouse": []}), (res["evidence"]["in_game_message_box"]["screenshot"]["path"], cap.call_count, calls))
        active = {"open": False}
        with mock.patch.object(wq, "message_box_menu_evidence", side_effect=lambda *_: ev if active["open"] else None), mock.patch.object(wq, "capture_window", return_value={"path": "walk-message.png"}):
            res, _ = self.check_probe(("UNVERIFIED", "IN_GAME_MESSAGE_BOX"), pids=lambda: {4242}, before_walk_hook=lambda: active.update(open=True))
        self.assertEqual("walk-message.png", res["evidence"]["in_game_message_box"]["screenshot"]["path"])
        with mock.patch.object(wq, "message_box_menu_evidence", return_value={"open": True}), mock.patch.object(wq, "capture_window", side_effect=OSError("capture denied")):
            res, calls = self.check_probe(("UNVERIFIED", "IN_GAME_MESSAGE_BOX"), pids=lambda: {4242})
        self.assertEqual(([], True), (calls["scan"], "capture denied" in res["evidence"]["in_game_message_box"]["screenshot"]["error"]))
        active["open"] = False
        with mock.patch.object(wq, "message_box_menu_evidence", side_effect=lambda *_: {"open": True} if active["open"] else None), mock.patch.object(wq, "capture_window", return_value={"path": "action-message.png"}):
            res, _ = self.check_probe(("UNVERIFIED", "IN_GAME_MESSAGE_BOX"), pids=lambda: {4242}, calibrated=True, action_result={"status": "FAIL", "reason": "GAME_HEALTH_FAILED"}, action_hook=lambda: active.update(open=True), restore_result={"status": "UNVERIFIED"})
        self.assertEqual("UNVERIFIED", res["qa_player_restore"]["status"])
    def test_protection_actions_restore_and_oar_baseline(self):
        oar = self.ini / "SKSE/OpenAnimationReplacer.log"
        oar.parent.mkdir(parents=True, exist_ok=True)
        oar.write_text("old FATAL\n", encoding="utf-8")
        os.utime(oar, (1, 1))
        rb = Path.read_bytes
        with mock.patch.object(Path, "read_bytes", lambda p: (_ for _ in ()).throw(PermissionError("stale absent OAR log denied")) if p == oar else rb(p)):
            res, _ = self.check_probe(pids=lambda: {4242}, calibrated=True)
        err = res["evidence"]["action_log_baseline_errors"][oar.name]
        self.assertEqual((True, "PASS", ("PermissionError", "stale absent OAR log denied", str(oar))), (bool(res["walk"]["actions"]), res["actions"]["status"], (err["type"], err["error"], err["path"])))
        oar.unlink()
        order = []
        res, _ = self.check_probe(pids=lambda: {4242}, calibrated=True, protection_hook=lambda: order.append("prepare"), action_hook=lambda: order.append("actions"), before_walk_hook=lambda: (self.assertEqual(1, len(self.protection_calls)), order.append("walk")), restore_hook=lambda: order.append("restore"))
        self.assertEqual((["prepare", "actions", "walk", "restore"], 1, "prepare", [1], "VERIFIED", True), (order, len(self.protection_calls), res["qa_player_protection"]["command"], self.startup_gate_calls, res["qa_player_restore"]["status"], bool(res["walk"]["actions"])))
        alive = {"v": True}
        for label, kw, exp in (
            ("prot_refused", dict(pids=lambda: {4242}, protection_result={"status": "REFUSED"}), ("UNVERIFIED", "QA_PLAYER_PROTECTION_UNVERIFIED", False)),
            ("prot_exit", dict(pids=lambda: {4242} if alive["v"] else set(), protection_result={"status": "REFUSED"}, protection_hook=lambda: alive.update(v=False)), ("CRASH", "PROCESS_EXIT", False)),
            ("act_hung", dict(pids=lambda: {4242}, calibrated=True, action_result={"status": "FAIL", "reason": "ACTION_WINDOW_HUNG"}), ("UNVERIFIED", "ACTION_QA_ACTION_WINDOW_HUNG", False)),
            ("act_exit", dict(pids=lambda: {4242} if alive["v"] else set(), calibrated=True, action_result={"status": "FAIL", "reason": "GAME_HEALTH_FAILED"}, action_hook=lambda: alive.update(v=False)), ("CRASH", "PROCESS_EXIT", False)),
            ("rest_unv", dict(pids=lambda: {4242}, calibrated=True, restore_result={"status": "UNVERIFIED"}), ("UNVERIFIED", "QA_PLAYER_RESTORE_UNVERIFIED", True))):
            with self.subTest(label=label):
                alive["v"] = True
                res, _ = self.check_probe(**kw)
                self.assertEqual(exp, (res["status"], res["reason"], "walk" in res))
                if label == "act_hung": self.assertNotIn("idle_end", [r["event"] for r in res["evidence"]["timeline"]])
        res, _ = self.run_probe(pids=lambda: {4242}, calibrated=True, action_result={"status": "FAIL", "reason": "ACTION_WINDOW_HUNG"}, restore_result={"status": "UNVERIFIED", "error": "NATIVE_REPLY_TIMEOUT"})
        self.assertEqual(("UNVERIFIED", "ACTION_QA_ACTION_WINDOW_HUNG", "UNVERIFIED", ["QA_PLAYER_RESTORE_UNVERIFIED"]), (res["status"], res["reason"], res["qa_player_restore"]["status"], res["secondary_reasons"]))
    def test_ime_retry_at_responsive_menu_settle(self):
        import modops_ime as ime
        class FakeBackend:
            def __init__(self): self.reads, self.open, self.messages = 0, True, []
            pid_of, get_context, default_ime_hwnd = lambda self, h: 4242 if h in (100, 200) else None, lambda self, h: None, lambda self, h: 200
            def message(self, hwnd, command, value=0, timeout_ms=300):
                self.messages.append((hwnd, command, timeout_ms))
                if command == 5:
                    self.reads += 1
                    if self.reads == 1: raise TimeoutError("loading thread is busy")
                    return int(self.open)
                self.open = False
                return 1
        backend, real_guard = FakeBackend(), ime.GameImeGuard
        res, _ = self.run_probe(pids=lambda: {4242}, ime_guard_factory=lambda pid: real_guard(pid, backend=backend, main_hwnd=lambda _p: 100), responsive={"source": "IsHungAppWindow", "window_found": True, "hung": False})
        self.assertEqual(("IME_CLOSED", 2, ["first_seen", "menu_settled"], ["IME_UNVERIFIED", "IME_CLOSED"], False, "menu_settled"), (res["ime"]["status"], res["ime"]["attempt_count"], [e["phase"] for e in res["ime"]["attempts"]], [e["status"] for e in res["ime"]["attempts"]], res["ime"]["after"], res["evidence"]["ime_responsiveness"][0]["phase"]))
        self.assertTrue(all(h == 200 and t <= 300 for h, _, t in backend.messages))
    def test_probe_core_outcomes_occlusion_and_crashes(self):
        res, calls = self.check_probe(("UNVERIFIED", "WORLD_UNCALIBRATED"), pids=lambda: {4242})
        self.assertEqual((False, False, True, "world", "riverwood", "DONE", "forward"), (res["verified"], res["crashed"], res["process_alive"], res["stage"], res["cell"], res["walk"]["status"], res["walk"]["log"][0]["action"]))
        self.assertTrue(res["walk"]["actions"] > 0 and res["walk"]["seconds"] >= 7 and calls["scan"] and calls["mouse"])
        self.assertEqual((True, True, ["tail line"], [True], {"done": True, "events": []}, 1, [1]), (res["evidence"]["data_loaded"], res["evidence"]["coc_on_load"]["loaded"], res["evidence"]["coc_on_load"]["log_tail"], [f["skyrim"] for f in res["evidence"]["foreground"]], res["evidence"]["papyrus"], len(self.watches), self.polls_at_data_loaded))
        self.assertTrue({"menu", "signal", "final"} <= {s["label"] for s in res["evidence"]["calibration"]["samples"]})
        self.assertEqual(["skyrim_started", "data_loaded", "coc_plugin_loaded", "menu_settled", "world_signal", "actions_start", "actions_end", "walk_start", "walk_end", "idle_start", "idle_end"], [e["event"] for e in res["evidence"]["timeline"]])
        self.assertRegex(res["evidence"]["launched_at_local"], r"[+-]\d\d:\d\d$")
        self.assertEqual((f"# header\n+{wq.COC_MOD}\n+ModA\n-ModC\n".encode(), self.original_lists["plugins.txt"]), (self.launch_lists["modlist.txt"], self.launch_lists["plugins.txt"]))
        self.check_probe(("PASS", "ALIVE"), pids=lambda: {4242}, calibrated=True)
        bright = WorldCalibrationSmoke.synthetic_image(reverse=True)
        dim = {**copy.deepcopy(bright), "mean_luma": 5.98, "spread_luma": 3.01}
        imgs = {"after-walk": dim, "after-walk-recovery-1": dim, "after-walk-recovery-2": bright}
        def fake_cap(pid, path, **kw):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"synthetic screenshot")
            return {"path": str(path), "image": copy.deepcopy(imgs.get(path.stem, bright)), "size": [64, 36]}
        with mock.patch.object(wq, "capture_window", side_effect=fake_cap):
            res, calls = self.check_probe(pids=lambda: {4242}, calibrated=True, screenshots_override=True)
        rec = res["walk"]["occlusion_recovery"]
        self.assertEqual((True, 2, True, ["arrival", "after-walk-occluded-1", "after-walk-occluded-2", "after-walk", "final"], bright, 2, True), (rec["triggered"], rec["attempts"], rec["recovered"], [r["label"] for r in res["screenshots"]], next(r["image"] for r in res["screenshots"] if r["label"] == "after-walk"), sum((s, up) == (wq.SCAN["S"], False) for s, up in calls["scan"]), all(Path(r["path"]).is_file() for r in res["screenshots"])))
        with mock.patch.object(wq, "recover_after_walk_occlusion", side_effect=AssertionError("disabled")) as rec_mock:
            res, calls = self.run_probe(pids=lambda: {4242}, calibrated=True, screenshots_override=False)
        rec_mock.assert_not_called()
        self.assertTrue("occlusion_recovery" not in res["walk"] and res["screenshots"] == [] and wq.SCAN["S"] not in [c for c, _ in calls["scan"]])
        res, calls = self.check_probe(("UNVERIFIED", "WORLD_TIMEOUT"), pids=lambda: {4242}, signal=False, calibrated=True)
        self.assertEqual((False, {"scan": [], "mouse": []}), (res["crashed"], calls))
        res, calls = self.check_probe(("UNVERIFIED", "NOT_FOREGROUND"), pids=lambda: {4242}, foreground=999, calibrated=True)
        self.assertEqual((False, False, True, {"scan": [], "mouse": []}, ("NOT_FOREGROUND", True, 0), [False], True), (res["crashed"], res["verified"], res["process_alive"], calls, (res["walk"]["status"], res["walk"]["refused"], res["walk"]["actions"]), [f["skyrim"] for f in res["evidence"]["foreground"]], "world_signal" in res["evidence"]))
        res, calls = self.run_probe(pids=lambda: {4242}, foreground=999, signal=False, calibrated=True)
        self.assertEqual(("UNVERIFIED", "WORLD_TIMEOUT", {"scan": [], "mouse": []}), (res["status"], res["reason"], calls))
        alive = {"yes": True}
        res, calls = self.check_probe(("CRASH", "PROCESS_EXIT"), pids=lambda: {4242} if alive["yes"] else set(), foreground=999, walk_hook=lambda: alive.update(yes=False))
        self.assertEqual({"scan": [], "mouse": []}, calls)
        self.make_mods()
        log = self.ini / "SKSE" / "crash-2026-11-09.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(CRASH_LOG, encoding="utf-8")
        seen = iter([{4242}])
        res, _ = self.check_probe(("CRASH", "PROCESS_EXIT"), pids=lambda: next(seen, set()), crash={"log": str(log), "mtime": 1.0, "suspects": {}})
        self.assertEqual((True, "ModE"), (res["crashed"], res["crash"]["mapping"]["probable_mod"]))
        res, _ = self.run_probe(pids=lambda: {4242}, dialog="Skyrim - missing DLL")
        self.assertEqual(("CRASH", "DLL_DIALOG", ["Bad.dll"]), (res["status"], res["reason"], res["dlls"]))
        gen = (({4242} if i == 0 else (_ for _ in ()).throw(subprocess.TimeoutExpired("tasklist", 15))) for i in range(2))
        res, _ = self.check_probe(("UNVERIFIED", "QA_DRIVER_UNVERIFIED"), pids=lambda: next(gen))
        self.assertFalse(res["crashed"])
    def test_stalls_setup_errors_and_coc_failures(self):
        for fg in (999, None):
            with self.subTest(fg=fg):
                res, calls = self.check_probe(("UNVERIFIED", "MAIN_MENU_TIMEOUT"), pids=lambda: {4242}, loaded=False, foreground=fg, forbid_win32=True)
                stall = res["stall"]
                self.assertEqual((False, {"scan": [], "mouse": []}, {"4242": 0.0}, {"path": "skyrim.dmp"}, True), (stall["thread_dump_sent"], calls, stall["cpu_seconds_in_10s"], stall["minidump"], "thread dump hotkey skipped" in stall["thread_dump_skipped"]))
                self.minidump.assert_called_once_with(self.ctx, 4242)
        res, calls = self.run_probe(pids=lambda: {4242}, loaded=False, forbid_win32=True)
        self.assertEqual((True, [(0x1D, False), (0x2A, False), (0x58, False), (0x58, True), (0x2A, True), (0x1D, True)], True), (res["stall"]["thread_dump_sent"], calls["scan"], "no new Crash Logger thread dump" in res["stall"]["errors"][0]))
        self.minidump.assert_called_once()
        dump, seen = self.base / "threaddump-1.log", []
        def files(_ctx):
            seen.append(1)
            if len(seen) == 1: return set()
            dump.write_text("dump", encoding="utf-8")
            os.utime(dump, (9e9, 9e9))
            return {dump}
        res, _ = self.run_probe(pids=lambda: {4242}, loaded=False, dump_files=files)
        self.assertEqual(([str(dump)], None, 0), (res["stall"]["thread_dumps"], res["stall"]["minidump"], self.minidump.call_count))
        ini, orig = self.ctx.profile_dir / "Skyrim.ini", b"[Papyrus]\nbEnableLogging=0\n"
        ini.write_bytes(orig)
        with mock.patch.object(wq.ProfileIni, "__enter__", side_effect=OSError("disk full")): res, _ = self.run_probe(pids=lambda: {4242})
        self.assertEqual(("UNVERIFIED", "QA_DRIVER_UNVERIFIED", "setup", [], orig, True), (res["status"], res["reason"], res["stage"], self.launches, ini.read_bytes(), "disk full" in res["error"]))
        ini.unlink()
        with mock.patch.object(wq.ProfileIni, "__enter__", side_effect=wq.RestoreFailed("locked")), self.assertRaises(wq.RestoreFailed): self.run_probe(pids=lambda: {4242})
        self.assertEqual([], self.launches)
        res, _ = self.check_probe(("UNVERIFIED", "WORLD_UNCALIBRATED"), pids=lambda: {4242}, stop=mock.Mock(side_effect=subprocess.TimeoutExpired("taskkill", 20)))
        self.assertIn("TimeoutExpired", res["evidence"]["cleanup_error"])
        with self.assertRaises(RuntimeError): self.run_probe(pids=lambda: {4242}, walk_hook=lambda: (_ for _ in ()).throw(RuntimeError("probe bug")))
        self.assert_inis_restored()
        self.check_probe(pids=lambda: {4242}, stale=True)
        self.assertEqual(f"# header\n+{wq.COC_MOD}\n+ModA\n-ModC\n".encode(), self.launch_lists["modlist.txt"])
        rejected = "plugin CocOnLoad.dll (00000001 CocOnLoad 01000010) reported as incompatible during load 0 (handle 0)"
        res, calls = self.check_probe(("UNVERIFIED", "COC_PLUGIN_NOT_LOADED"), pids=lambda: {4242}, coc={"loaded": False, "line": None, "rejected_lines": [rejected], "log": "skse64.log"})
        self.assertEqual((False, True, "loading", {"scan": [], "mouse": []}, [rejected], ["skyrim_started", "data_loaded"], False), (res["crashed"], res["process_alive"], res["stage"], calls, res["evidence"]["coc_on_load"]["rejected_lines"], [e["event"] for e in res["evidence"]["timeline"]], "world_signal" in res["evidence"]))
        res, _ = self.check_probe(("UNVERIFIED", "QA_TOOL_REFUSED"), pids=lambda: {4242}, qa_error=wq.QaToolError("SKSE/Plugins/CocOnLoad.dll: SHA256 mismatch"))
        self.assertEqual(("setup", [], True), (res["stage"], self.launches, "SHA256 mismatch" in res["error"]))
        plugin, clog = self.mo2 / "mods" / wq.COC_MOD / wq.COC_DLL, self.ini / "SKSE" / "crash-qa.log"
        plugin.parent.mkdir(parents=True, exist_ok=True)
        plugin.write_bytes(b"x")
        clog.parent.mkdir(parents=True, exist_ok=True)
        clog.write_text(crash_log("CALL STACK ([P]robable / [S]tack scan):\n" + frames([("P", "SkyrimSE.exe", "+0D2B8D8"), ("P", "ModOpsQACoc.dll", "+0001234")])), encoding="utf-8")
        seen = iter([{4242}])
        res, _ = self.check_probe(("CRASH", "PROCESS_EXIT"), pids=lambda: next(seen, set()), crash={"log": str(clog), "mtime": 1.0, "suspects": {}})
        self.assertEqual(wq.COC_MOD, res["crash"]["mapping"]["probable_mod"])
        res, calls = self.run_probe(pids=lambda: {4242}, stale=True, mo2_busy=True)
        self.assertEqual(("UNVERIFIED", "MO2_ALREADY_RUNNING", "setup", False, [], {"scan": [], "mouse": []}, True, ["modlist.txt.modops-worldqa", "plugins.txt.modops-worldqa"]), (res["status"], res["reason"], res["stage"], bool(res["verified"] or res["crashed"]), self.launches, calls, f"+{wq.COC_MOD}\n".encode() in (self.ctx.profile_dir / "modlist.txt").read_bytes(), sorted(p.name for p in self.ctx.profile_dir.glob("*.modops-worldqa*"))))
        wq.restore_stale_overrides(self.ctx.profile_dir)
        import modops_stability as _st
        with mock.patch.object(_st, "_toolhelp_processes", side_effect=OSError("toolhelp")) as th, mock.patch.object(wq.os, "name", "nt"), self.assertRaises(OSError): wq.mo2_running()
        th.assert_called_once_with(strict=True)
        with mock.patch.object(wq, "mo2_running", side_effect=OSError("toolhelp")): res = wq.live_world_probe(self.ctx, screenshots=False)
        self.assertEqual(("UNVERIFIED", "QA_DRIVER_UNVERIFIED", "setup", []), (res["status"], res["reason"], res["stage"], list(self.ctx.profile_dir.glob("*.modops-worldqa*"))))
        for tbl, exp in (({4242: (1, "ModOrganizer.exe")}, True), ({100: (1, "explorer.exe")}, False)):
            with mock.patch.object(_st, "_toolhelp_processes", return_value=tbl) as th2, mock.patch.object(wq.os, "name", "nt"):
                self.assertEqual(exp, wq.mo2_running())
                th2.assert_called_once_with(strict=True)
        line = "[2026-11-09 10:00:00] [error] console menu not found"
        res, calls = self.check_probe(("UNVERIFIED", "COC_COMMAND_NOT_DELIVERED"), pids=lambda: {4242}, signal=False, coc_failure=line)
        self.assertEqual(("world", True, line, ["tail line"], {"scan": [], "mouse": []}, False), (res["stage"], res["process_alive"], res["evidence"]["coc_on_load"]["failure_line"], res["evidence"]["coc_on_load"]["log_tail"], calls, "world_signal" in res["evidence"]))
        self.assertEqual("WORLD_UNCALIBRATED", self.run_probe(pids=lambda: {4242}, signal=True, coc_failure="empty command")[0]["reason"])
        coc_log = self.ini / "SKSE" / wq.COC_LOG
        coc_log.parent.mkdir(parents=True, exist_ok=True)
        coc_log.write_text("[info] started\n[error] event=QA_CONSOLE_NOT_READY\n", encoding="utf-8")
        mt = coc_log.stat().st_mtime
        self.assertEqual(("[error] event=QA_CONSOLE_NOT_READY", None), (wq.coc_command_failure(self.ctx, mt - 1), wq.coc_command_failure(self.ctx, mt + 5)))
        coc_log.write_text("[info] command sent\n", encoding="utf-8")
        self.assertIsNone(wq.coc_command_failure(self.ctx, 0))
        coc_log.unlink()
        self.assertIsNone(wq.coc_command_failure(self.ctx, 0))
    def advisor_probe(self, client, **kw):
        shots = iter(range(1, 100000))
        with mock.patch.object(wq, "ADVISOR_EVERY", 0), mock.patch.object(wq, "capture_window", lambda pid, path, **_k: {"path": str(path), "size": [1, 1], "n": next(shots)}):
            return self.run_probe(pids=lambda: {4242}, advisor_client=client, **kw)
    enter_taps = staticmethod(lambda calls, up=False: [a for a in calls["scan"] if a == (wq.SCAN["Enter"], up)])
    def test_advisor_in_probe(self):
        with mock.patch.object(wq, "LiveAdvisor", side_effect=AssertionError("no advisor")): self.assertNotIn("advisor", self.run_probe(pids=lambda: {4242})[0])
        res, calls = self.advisor_probe(FakeSystemOne(screen="message_box", action=wq.ENTER_ACTION), settle=1.5)
        self.assertEqual((3, 3, 3, 3, 3, "UNVERIFIED", "WORLD_UNCALIBRATED"), (len(self.enter_taps(calls)), len(self.enter_taps(calls, up=True)), res["advisor"]["summary"]["actions_taken"], sum(1 for c in res["advisor"]["calls"] if c["action_taken"] == "ENTER_SENT"), len(res["evidence"]["advisor_input"]), res["status"], res["reason"]))
        self.assert_inis_restored()
        res, calls = self.advisor_probe(FakeSystemOne(screen="message_box", action=wq.ENTER_ACTION), settle=1.5, flip_foreground_on_enter=True)
        self.assertEqual((1, 1, 1, [True]), (len(self.enter_taps(calls)), [c["action_taken"] for c in res["advisor"]["calls"] if c["action_taken"]].count("ENTER_INTERRUPTED"), res["advisor"]["summary"]["actions_taken"], [e.get("interrupted") for e in res["evidence"]["advisor_input"]]))
        res, calls = self.advisor_probe(FakeSystemOne(screen="message_box", action=wq.ENTER_ACTION), foreground=9999, idle=1.0)
        self.assertEqual(([], 0, "NOT_FOREGROUND", True), (calls["scan"], res["advisor"]["summary"]["actions_taken"], res["reason"], "REFUSED_NOT_FOREGROUND" in [c["action_taken"] for c in res["advisor"]["calls"]]))
        res, _ = self.advisor_probe(FakeSystemOne(), foreground=9999, idle=0.3)
        taken = [Path(c["screenshot"]).name for c in res["advisor"]["calls"]]
        self.assertTrue(taken and not [n for n in taken if n.startswith("advisor-")])
        client = FakeSystemOne()
        res, _ = self.advisor_probe(client, settle=0.5)
        self.assertTrue(any(Path(c["screenshot"]).name.startswith("advisor-") for c in res["advisor"]["calls"]) and {c["stage"] for c in res["advisor"]["calls"]} <= {"main_menu_wait", "menu_settle", "world_wait", "world_settle", "walk", "idle"})
        self.assertEqual({"stage", "seconds_since_launch", "controller_signal", "walk_action"}, set(client.calls[0]["state"]))
        hostile = dict(screen="black_or_frozen", render_defect=0.99, error_text=0.99, action="wait")
        for cal, exp in ((False, ("UNVERIFIED", "WORLD_UNCALIBRATED")), (True, ("PASS", "ALIVE"))):
            res, _ = self.advisor_probe(FakeSystemOne(**hostile), calibrated=cal, idle=0.3)
            self.assertEqual((exp, True), ((res["status"], res["reason"]), bool(res["advisor"]["summary"]["flagged"])))
        self.assertEqual(("CRASH", "NEW_CRASH_LOG"), (lambda r: (r["status"], r["reason"]))(self.advisor_probe(FakeSystemOne(), crash={"log": "x.log", "mtime": 1.0, "suspects": {}}, settle=0.3)[0]))
        down = FakeSystemOne(status="down")
        res, calls = self.advisor_probe(down, settle=0.3)
        self.assertEqual(("UNVERIFIED", "WORLD_UNCALIBRATED", [], [], [{"label": "SYSTEMONE_UNVERIFIED", "reason": "System One is down"}], False, True), (res["status"], res["reason"], down.calls, self.enter_taps(calls), res["advisor"]["calls"], res["advisor"]["summary"]["available"], res["walk"]["actions"] > 0))
        self.assert_inis_restored()
        order, real_stop = [], wq.LiveAdvisor.stop
        with mock.patch.object(wq.LiveAdvisor, "stop", lambda adv: order.append("advisor.stop") or real_stop(adv)): res, calls = self.advisor_probe(FakeSystemOne(screen="message_box", action=wq.ENTER_ACTION), settle=0.3, stop=mock.Mock(side_effect=lambda *_a: order.append("game.stop")))
        self.assertEqual((["advisor.stop", "game.stop"], len(self.enter_taps(calls))), (order, res["advisor"]["summary"]["actions_taken"]))
        with mock.patch.object(modops, "backup_saves"), self.assertRaises(KeyboardInterrupt): self.advisor_probe(FakeSystemOne(), report=True, walk_hook=lambda: (_ for _ in ()).throw(KeyboardInterrupt("walk interrupted")))
        saved = json.loads((self.ctx.profile_dir / "modops-world.json").read_text(encoding="utf-8"))
        self.assertEqual(("KeyboardInterrupt: walk interrupted", True), (saved["aborted"], saved["advisor"]["summary"]["available"]))
    def skylink_log(self, *lines):
        log = self.ini / "SKSE" / "skse64.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("SKSE64 runtime: initialize\n" + "\n".join(lines) + "\n", encoding="utf-8")
    skylink_catalogue = lambda self, enabled: modops.write_json(self.base / "catalog.json", {"schema": "modops.modlist-catalog.v1", "entries": [], "qa_tools": {"skylink": {"enabled": enabled}}})
    def test_skylink_in_probe(self):
        loaded = r"plugin SKSE\Plugins\SkyrimMCPPlugin.dll (01000000 SkyrimMCPPlugin 01000000) loaded correctly (handle 9)"
        self.skylink_log(loaded)
        self.assertEqual((True, False), (wq.skse_plugin_loaded(self.ctx, 0, wq.SKYLINK_PLUGIN)["loaded"], wq.skse_plugin_loaded(self.ctx, 0, "coconload.dll")["loaded"]))
        self.skylink_log(loaded, r"SkyrimMCPPlugin.dll failed to load (error 126)")
        self.assertFalse(wq.skse_plugin_loaded(self.ctx, 0, wq.SKYLINK_PLUGIN)["loaded"])
        with mock.patch.object(skylink, "world_state", side_effect=AssertionError("SkyLink is off")) as ws: res, _ = self.run_probe(pids=lambda: {4242})
        self.assertEqual(({"enabled": False, "plugin": None, "plugin_loaded": False, "samples": []}, 0), (res["evidence"]["skylink"], ws.call_count))
        read_plugin = wq.skse_plugin_loaded
        with mock.patch.object(wq, "skse_plugin_loaded", side_effect=lambda c, _s, m: read_plugin(c, 0, m)):
            self.skylink_catalogue(True)
            self.skylink_log(loaded)
            with mock.patch.object(skylink, "world_state", side_effect=AssertionError("refused")) as ws: res, _ = self.run_probe(pids=lambda: {4242})
            self.assertEqual(("refused", False, 0), (res["evidence"]["skylink_qa"]["status"], res["evidence"]["skylink"]["enabled"], ws.call_count))
            with mock.patch.object(wq, "ensure_skylink_qa", return_value={"status": "enabled", "mod": wq.SKYLINK_MOD}):
                reply = {"loaded": True, "position": {"x": 1.5, "y": 2.0, "z": 3.0}, "menus": [], "cell": {"name": "", "formId": "00009713"}, "evidence": {}}
                with mock.patch.object(skylink, "world_state", return_value=reply) as ws: res, _ = self.run_probe(pids=lambda: {4242})
                sky = res["evidence"]["skylink"]
                self.assertEqual((True, True, ["world_signal", "after_walk", "idle"], reply["position"], 3, "UNVERIFIED", "WORLD_UNCALIBRATED"), (sky["enabled"], sky["plugin_loaded"], [s["label"] for s in sky["samples"]], sky["samples"][0]["position"], ws.call_count, res["status"], res["reason"]))
                with mock.patch.object(skylink, "world_state", side_effect=AttributeError("boom")): samples = self.run_probe(pids=lambda: {4242})[0]["evidence"]["skylink"]["samples"]
                self.assertEqual((["world_signal", "after_walk", "idle"], {("UNVERIFIED", "sampler raised AttributeError")}), ([s["label"] for s in samples], {(s["status"], s["reason"]) for s in samples}))
                with mock.patch.object(skylink, "world_state", return_value={"status": "UNVERIFIED", "reason": "menu open", "loaded": False}): res, _ = self.run_probe(pids=lambda: {4242}, calibrated=True)
                self.assertEqual(("PASS", "ALIVE", 3), (res["status"], res["reason"], len(res["evidence"]["skylink"]["samples"])))
                self.skylink_log(r"plugin SKSE\Plugins\CocOnLoad.dll (00000001 CocOnLoad 01000010) loaded correctly (handle 7)")
                with mock.patch.object(skylink, "world_state", side_effect=AssertionError("no DLL")) as ws: sky = self.run_probe(pids=lambda: {4242})[0]["evidence"]["skylink"]
                self.assertEqual((True, False, [], 0), (sky["enabled"], sky["plugin_loaded"], sky["samples"], ws.call_count))
        self.skylink_catalogue(False)
        (self.ctx.profile_dir / "modlist.txt").write_bytes(f"+{wq.SKYLINK_MOD}\n".encode())
        self.assertTrue(self.run_probe(pids=lambda: {4242})[0]["evidence"]["skylink_profile_warning"])
    def _visual_run(self, *, camera_verdict, native_setup=None, deadline_s=None, ui_hook=None, session_s=None, save_effect=None, probe_kwargs=None, ui_phases=False, extra_patches=(), run_kwargs=None):
        import modops_actions_extra, modops_models, modops_uiqa
        self.fake_clock = {"now": 1000.0}
        patches = [
            mock.patch.object(modops_uiqa, "run_ui_checks", side_effect=lambda *a, **kw: (ui_hook(kw) if ui_hook else None, {"status": "PASS", "phase": kw["phase"] if ui_phases else "menus"})[-1]),
            mock.patch.object(modops_models, "detect", return_value={}), mock.patch.object(modops_uiqa, "camera_group_verdict", side_effect=camera_verdict),
            mock.patch.object(modops_uiqa, "ui_verdict", return_value={"status": "PASS"}), mock.patch.object(modops_actions_extra, "run_extra", return_value={"status": "PASS"}),
            mock.patch.object(wq, "run_save_load_check", side_effect=save_effect or (lambda *a, **kw: {"status": "PASS", "reason": "OK", "timings": {}, "commands": {}})),
            mock.patch.object(wq, "_qa_history_snapshot", return_value={}), mock.patch.object(wq, "_restore_qa_history", return_value={"status": "OK"}),
            mock.patch.object(wq, "MAIN_MENU_SIGNAL_WAIT_S", 0.0), mock.patch.object(wq, "PERF_EXTENSION_MAX_S", 0)]
        if session_s is not None: patches += [mock.patch.object(wq, "native_now", side_effect=lambda: self.fake_clock["now"]), mock.patch.object(wq, "native_session_end", side_effect=lambda *_a: self.fake_clock["now"] + session_s)]
        if deadline_s is not None: patches.append(mock.patch.object(wq, "native_session_deadline", side_effect=lambda *_a: time.time() + deadline_s))
        with contextlib.ExitStack() as stack:
            for p in patches + list(extra_patches): stack.enter_context(p)
            return self.run_probe(pids=lambda: {4242}, calibrated=True, native_setup=native_setup, probe_kwargs={"save_check": True, "visual_checks": True, **(probe_kwargs or {})}, **(run_kwargs or {}))[0]
    def _budget_run(self, *, left_after_menus, save_spends=0.0):
        events, ui = [], []
        setup = lambda n: (setattr(n.request, "side_effect", lambda cmd, **kw: events.append(cmd) or "req"), setattr(n.restore, "side_effect", lambda **kw: events.append("restore") or {"status": "VERIFIED"}))
        ui_hook = lambda kw: (ui.append((kw["phase"], kw["deadline_s"])), self.fake_clock.__setitem__("now", self.fake_clock["now"] + 900.0 - left_after_menus) if kw["phase"] == "menus" else None)
        save = lambda *a, **kw: (events.append("save_check"), self.fake_clock.__setitem__("now", self.fake_clock["now"] + save_spends), {"status": "PASS", "reason": "OK", "timings": {}, "commands": {}})[-1]
        return self._visual_run(camera_verdict=lambda g, **kw: {"status": "PASS"}, native_setup=setup, ui_hook=ui_hook, session_s=900.0, save_effect=save), events, ui
    def _visits_run(self, *, left_after_menus, console_spends=(25.0, 25.0), mcm_spends=100.0, save_spends=45.0, restore_result=None, walk_spends=0.0, capture_spends=0.0, idle_pause=0.0, occluded=False, probe_kwargs=None):
        import modops_combat_qa, test_visits_e18 as visits_tests
        self.skylink_catalogue(True)
        self.skylink_log(r"plugin SKSE\Plugins\SkyrimMCPPlugin.dll (01000000 SkyrimMCPPlugin 01000000) loaded correctly (handle 9)")
        read_plugin, real_stage = wq.skse_plugin_loaded, wq.run_visits_stage
        events, world, mono, spends = [], {"current": "riverwood", "queue": []}, {"t": 0.0}, iter(console_spends)
        world_state = lambda pid, timeout=None: (world.__setitem__("current", world["queue"].pop(0)) if world["queue"] else None, visits_tests.Driver.CELLS[world["current"]])[-1]
        console = lambda sender, command, *, capture, visit_world_closed: (events.append(("console", command)), self.fake_clock.__setitem__("now", self.fake_clock["now"] + next(spends, 25.0)), world.__setitem__("queue", ["loading", "whiterun" if "whiterun" in command else "dungeon"]), {"status": "SENT", "reason": "COMMAND_SUBMITTED", "keys": 20})[-1]
        stage = lambda *a, **kw: real_stage(*a, **{**kw, "wait": lambda s: (self.fake_clock.__setitem__("now", self.fake_clock["now"] + s), mono.__setitem__("t", mono["t"] + s), False)[-1], "clock": lambda: mono["t"]})
        setup = lambda n: (setattr(n.request, "side_effect", lambda cmd, **kw: events.append(("native", cmd)) or "req"), setattr(n.restore, "side_effect", lambda **kw: events.append(("restore", self.fake_clock["now"])) or restore_result or {"status": "VERIFIED"}))
        save = lambda *a, **kw: (events.append(("save_check", self.fake_clock["now"])), self.fake_clock.__setitem__("now", self.fake_clock["now"] + save_spends), {"status": "PASS", "reason": "OK", "timings": {}, "commands": {}})[-1]
        capture = lambda pid, path, **kw: (self.fake_clock.__setitem__("now", self.fake_clock["now"] + capture_spends + (idle_pause if Path(path).stem == "final" else 0.0)), {"path": str(path), "size": [64, 64], "image": {}})[-1]
        patches = [mock.patch.object(wq, "ensure_skylink_qa", return_value={"status": "enabled", "mod": wq.SKYLINK_MOD}), mock.patch.object(wq, "skse_plugin_loaded", side_effect=lambda c, _s, m: read_plugin(c, 0, m)),
                   mock.patch.object(skylink, "world_state", side_effect=world_state), mock.patch.object(wq, "send_guarded_console_command", side_effect=console),
                   mock.patch.object(wq, "run_visits_stage", side_effect=stage), mock.patch.object(modops_combat_qa, "world_gate", return_value=None),
                   mock.patch.object(wq, "capture_window", side_effect=capture), mock.patch.object(wq, "after_walk_occluded", return_value=occluded)]
        if walk_spends: patches.append(mock.patch.object(wq, "walk_phase", side_effect=lambda s, sec, chk, **kw: (self.fake_clock.__setitem__("now", self.fake_clock["now"] + walk_spends), {"seconds": 6.0, "actions": 3, "refused": False, "failure": None, "status": "DONE", "log": [], "interruptions": []})[-1]))
        return self._visual_run(camera_verdict=lambda g, **kw: {"status": "PASS"}, native_setup=setup, ui_hook=lambda kw: self.fake_clock.__setitem__("now", self.fake_clock["now"] + ((900.0 - left_after_menus) if kw["phase"] == "menus" else mcm_spends)), session_s=900.0, deadline_s=3600.0, save_effect=save, ui_phases=True, extra_patches=patches, probe_kwargs=probe_kwargs, run_kwargs={"screenshots_override": True}), events
    def test_main_menu_capture_retries_until_a_path_arrives(self):
        for frames, want in (([{"error": "capture timed out"}, {"error": "capture timed out"}, {"path": "menu.png"}], ("RENDERED_MENU_EVENT_THEN_SETTLE", 2, 1)), ([{"path": "menu.png"}], ("RENDERED_MENU_EVENT_THEN_SETTLE", None, 1))):
            settles, seq = [], iter(frames)
            rendered = mock.patch.object(wq, "main_menu_frame_when_rendered", side_effect=lambda lines, cap, *, settle_s: (settles.append(settle_s), next(seq))[1])
            res = self._visual_run(camera_verdict=lambda g, **kw: {"status": "PASS"}, extra_patches=(rendered,))
            self.assertEqual(want, (res["main_menu_signal"]["status"], res["main_menu_signal"].get("attempts"), sum(s.get("path") == "menu.png" for s in res["screenshots"])))
            self.assertEqual([wq.MAIN_MENU_SETTLE_S] + [0.0] * (len(frames) - 1), settles)
    def test_s7_wer_cycles_and_skip_ui(self):
        backup = self.ctx.backup / "s7-budget"
        backup.mkdir(parents=True, exist_ok=True)
        (backup / "manifest.json").write_text("{}", encoding="utf-8")
        budget, flag = modops.GameLaunchBudget(), {"clone": False}
        budget.backup, budget.details_fn = backup, lambda pids: [{"ProcessId": p, "ParentProcessId": 4242 if p == 5555 else 1, "CreationDate": None, "ExecutablePath": None if p == 5555 else "C:/s.exe", "CommandLine": None if p == 5555 else "s"} for p in pids]
        res, _ = self.run_probe(pids=lambda: {4242, 5555} if flag["clone"] else {4242}, calibrated=True, budget=budget, before_walk_hook=lambda: flag.update(clone=True))
        self.assertEqual(("CRASH", "GAME_CRASH_WER_CLONE", 5555, 4242, False), (res["status"], res["reason"], res["wer_clone"][0]["pid"], res["wer_clone"][0]["parent"], res["verified"]))
        for settings, exp_len in (({"save_check_cycles": 3}, 3), ({}, 1)):
            seen = []
            def fake_check(ctx, sender, pid, **kw):
                n = len(seen) + 1
                if kw["history_checkpoint"] is not None:
                    kw["history_checkpoint"].clear()
                    kw["history_checkpoint"]["cycle"] = n
                seen.append(kw)
                return {"status": "FAIL" if n == 3 else "PASS", "reason": f"R{n}", "timings": {}, "commands": {"save": {"n": n}}}
            with mock.patch.object(wq, "run_save_load_check", side_effect=fake_check), mock.patch.object(wq, "_qa_history_snapshot", return_value={}), mock.patch.object(wq, "_restore_qa_history", return_value={"status": "OK"}):
                res, _ = self.run_probe(pids=lambda: {4242}, calibrated=True, ctx_settings=settings, probe_kwargs={"save_check": True})
            self.assertEqual(exp_len, len(seen))
            if exp_len == 3:
                self.assertEqual((3, "R3", "world_qa_final", {"n": 3}, "SAVE_CHECK_R3", 3), (len(res["save_check_cycles"]), res["save_check"]["reason"], seen[1]["closed_world_reference"]["source"], res["save_check_history_command"], res["reason"], res["diagnostic"]["save_check_cycles"]))
                self.assertTrue(seen[1]["history_checkpoint"] is not seen[2]["history_checkpoint"] and seen[1]["closed_world_reference"] is not seen[0]["closed_world_reference"])
            else:
                self.assertTrue("save_check_cycles" not in res and "diagnostic" not in res)
        import modops_uiqa
        ui = mock.Mock(return_value={"status": "PASS", "phase": "menus"})
        with mock.patch.object(modops_uiqa, "run_ui_checks", ui): res = self._visual_run(camera_verdict=lambda g, **kw: {"status": "PASS"}, run_kwargs={"ctx_settings": {"skip_ui_menus": True}})
        ui.assert_not_called()
        self.assertTrue(res["ui_qa"] == {"status": "SKIPPED_DIAGNOSTIC"} and res["status"] != "PASS")
    def test_session_budget_visits_and_vision_ordering(self):
        _, _, ui = self._budget_run(left_after_menus=800.0)
        with mock.patch.object(wq, "PERF_EXTENSION_MAX_S", 0): later = sum(wq.native_step_cost_s(s) for s in wq.MENUS_LATER_STEPS) + wq.NATIVE_TAIL_S
        self.assertAlmostEqual(900.0 - later, ui[0][1], places=3)
        res, ev, _ = self._budget_run(left_after_menus=60.0)
        self.assertEqual(("UNVERIFIED", "NATIVE_SESSION_BUDGET", False, False, True, "walk_perf"), (res["status"], res["reason"], "walk" in res, "save_check" in ev, "restore" in ev, res["evidence"]["native_session_budget"][0]["step"]))
        res, ev, _ = self._budget_run(left_after_menus=150.0)
        self.assertEqual((True, False, "UNVERIFIED", "NATIVE_SESSION_BUDGET", ("UNVERIFIED", "NATIVE_SESSION_BUDGET"), "restore"), ("walk" in res, "save_check" in ev, res["status"], res["reason"], (res["save_check"]["status"], res["save_check"]["reason"]), ev[-1]))
        res, ev, ui = self._budget_run(left_after_menus=500.0, save_spends=300.0)
        self.assertEqual((True, ["menus"], "UNVERIFIED", "NATIVE_SESSION_BUDGET", "mcm_min", "restore"), ("save_check" in ev, [p for p, _ in ui], res["status"], res["reason"], res["evidence"]["native_session_budget"][0]["step"], ev[-1]))
        res, ev, ui = self._budget_run(left_after_menus=600.0, save_spends=45.0)
        self.assertTrue("save_check" in ev and [p for p, _ in ui] == ["menus", "mcm"] and res["reason"] != "NATIVE_SESSION_BUDGET" and "native_session_budget" not in res["evidence"])
        self.assertAlmostEqual(555.0 - wq.native_step_cost_s("visits") - wq.native_step_cost_s("menu_close") - wq.NATIVE_TAIL_S, ui[1][1], places=3)
        res, ev = self._visits_run(left_after_menus=551.0)
        self.assertEqual(("PASS", "ALIVE", ["PASS", "PASS"], [("console", "coc whiterunorigin"), ("console", "coc bleakfallsbarrow01")], "restore", "PASS", False), (res["status"], res["reason"], [res["visits"][k]["status"] for k in ("whiterun", "dungeon")], [e for e in ev if e[0] == "console"], ev[-1][0], res["save_check"]["status"], "native_session_budget" in res["evidence"]))
        res, ev = self._visits_run(left_after_menus=551.0, console_spends=(260.0, 25.0))
        self.assertEqual(("UNVERIFIED", "NATIVE_SESSION_BUDGET", "PASS", ("NOT_RUN", "NATIVE_SESSION_BUDGET"), [("console", "coc whiterunorigin")], "restore", "visit"), (res["status"], res["reason"], res["visits"]["whiterun"]["status"], (res["visits"]["dungeon"]["status"], res["visits"]["dungeon"]["reason"]), [e for e in ev if e[0] == "console"], ev[-1][0], res["evidence"]["native_session_budget"][0]["step"]))
        res, ev = self._visits_run(left_after_menus=551.0, mcm_spends=340.0)
        self.assertEqual(("UNVERIFIED", "NATIVE_SESSION_BUDGET", [("NOT_RUN", "NATIVE_SESSION_BUDGET")] * 2, [], "restore"), (res["status"], res["reason"], [(res["visits"][k]["status"], res["visits"][k]["reason"]) for k in ("whiterun", "dungeon")], [e for e in ev if e[0] == "console"], ev[-1][0]))
        for name, kw in (("walk", dict(left_after_menus=60.0)), ("save_check", dict(left_after_menus=190.0)), ("mcm", dict(left_after_menus=551.0, save_spends=300.0)), ("visit", dict(left_after_menus=551.0, mcm_spends=340.0))):
            with self.subTest(skip=name):
                res, ev = self._visits_run(restore_result={"status": "UNVERIFIED", "error": "X"}, **kw)
                self.assertEqual(("UNVERIFIED", "QA_PLAYER_RESTORE_UNVERIFIED", "UNVERIFIED", 1, True), (res["status"], res["reason"], res["qa_player_restore"]["status"], len([e for e in ev if e[0] == "restore"]), bool(res["evidence"]["native_session_budget"])))
        with mock.patch.object(wq, "PERF_EXTENSION_MAX_S", 0): cost = wq.native_step_cost_s("walk_perf") + wq.native_step_cost_s("idle") + wq.NATIVE_TAIL_S
        res, ev = self._visits_run(left_after_menus=cost + 0.001, walk_spends=wq.WALK_SECONDS + 30.0, capture_spends=wq.CAPTURE_TIMEOUT_S, idle_pause=wq.WALK_FOREGROUND_RETURN_S, occluded=True, probe_kwargs={"save_check": False})
        restore_at = next(e[1] for e in ev if e[0] == "restore")
        self.assertTrue(res["walk"]["occlusion_recovery"]["attempts"] == 4 and 1000.0 + 900.0 - cost + wq.NATIVE_TAIL_S < restore_at <= 1000.0 + 900.0 - wq.NATIVE_RESTORE_S - wq.NATIVE_RESERVE_S)
        with mock.patch.object(wq, "WALK_MAX_INTERRUPTIONS", 0), mock.patch.object(wq, "PERF_EXTENSION_MAX_S", 0): self.assertLess(wq.native_step_cost_s("walk_perf") + wq.native_step_cost_s("idle") + wq.NATIVE_TAIL_S, cost - 29.0)
        import modops_uiqa
        release, events = threading.Event(), []
        try:
            begin = time.monotonic()
            res = self._visual_run(camera_verdict=lambda g, **kw: release.wait(30) or {"status": "PASS"}, native_setup=lambda n: (setattr(n.request, "side_effect", lambda c, **kw: events.append(c) or "req"), setattr(n.restore, "side_effect", lambda **kw: events.append("restore") or {"status": "VERIFIED"})), deadline_s=0.5)
        finally: release.set()
        self.assertLess(time.monotonic() - begin, 10)
        gating = res["camera_qa"][modops_uiqa.CAMERA_GATING_GROUP]
        self.assertEqual(("VERIFIED", ["equipment_restore", "restore"], "UNVERIFIED", ("UNVERIFIED", "VISUAL_OR_ACTION_QA_UNVERIFIED"), True), (res["qa_equipment_restore"]["status"], [e for e in events if e in ("equipment_restore", "restore")], gating["status"], (res["status"], res["reason"]), gating["reason"].startswith("JUDGE_NATIVE_SESSION_DEADLINE:")))
        events = []
        res = self._visual_run(camera_verdict=lambda g, **kw: (self.assertTrue(callable(kw.get("time_left"))), events.append("camera"), {"status": "PASS"})[-1], native_setup=lambda n: setattr(n.request, "side_effect", lambda c, **kw: events.append(c) or "req"), ui_hook=lambda kw: events.append("ui:" + kw["phase"]))
        fc = events.index("camera")
        self.assertTrue(events.index("ui:menus") < fc and events.index("equipment_restore") < fc and res["evidence"]["vision_jobs_submitted"] >= 2)
        proof = ["...QA_EQUIPMENT_RESTORED_VERIFIED", "...QA_NATIVE_STATE_RESTORED_VERIFIED", "...QA_NATIVE_SESSION_EXPIRED"]
        for exp_proof, exp_reason in ((proof, "QA_NATIVE_SESSION_EXPIRED"), (None, "QA_PLAYER_RESTORE_UNVERIFIED")):
            res = self._visual_run(camera_verdict=lambda g, **kw: {"status": "PASS"}, native_setup=lambda n, ep=exp_proof: (setattr(n.await_state, "side_effect", wq.NativeQAError("NATIVE_REPLY_TIMEOUT")), setattr(n, "session_expiry_restore", mock.Mock(return_value=ep))))
            self.assertEqual(("UNVERIFIED", exp_reason, False, exp_proof), (res["status"], res["reason"], "walk" in res, res["qa_equipment_restore"].get("native_session_expired")))
    def test_combat_dll_dialog_skips_ui_qa(self):
        import modops_autodebug, modops_combat_qa
        dialog = lambda *a, **kw: (setattr(stability.skyrim_dll_dialog, "return_value", {"hwnd": 7}), kw["health_check"](), {"status": "UNVERIFIED", "reason": "GAME_HEALTH", "groups": []})[-1]
        miss = lambda *a, **kw: {"status": "UNVERIFIED", "reason": "LIGHT_ATTACK_MISS", "groups": []}
        for combat, crashed in ((dialog, True), (miss, False)):
            ui, collect = [], mock.Mock(return_value={"probable_mod": "Bad Mod"})
            with mock.patch.object(modops_combat_qa, "run_combat", side_effect=combat), mock.patch.object(modops_autodebug, "collect", collect):
                res = self._visual_run(camera_verdict=lambda g, **kw: {"status": "PASS"}, ui_hook=ui.append)
            if crashed: self.assertEqual(("CRASH", "DLL_DIALOG", [], False, ["Bad.dll"]), (res["status"], res["reason"], ui, "ui_qa" in res, collect.call_args.kwargs["dialog_dlls"]))
            else: self.assertTrue(ui and "ui_qa" in res and "LIGHT_ATTACK_MISS" in res["reason"] and not collect.called, res.get("reason"))
class StallEvidenceSmoke(WorldQaSmoke):
    def test_chord_interrupted_vs_refused(self):
        for fg, exp_scans, intr, skip_msg, has_err in (([4242, 4242, 999], [(0x1D, False), (0x1D, True)], True, "thread dump hotkey interrupted", True), ([999], [], False, "thread dump hotkey skipped", False)):
            scans, ans, minidump = [], list(fg), mock.Mock(return_value={"path": "skyrim.dmp"})
            sender = wq.InputSender(4242, foreground_pid=lambda a=ans: a.pop(0) if len(a) > 1 else a[0], send_scan=lambda c, up, s=scans: s.append((c, up)), send_mouse=lambda *a: None, sleep=lambda _: None)
            with mock.patch.object(wq.time, "sleep", lambda _: None), mock.patch.object(wq, "DUMP_WAIT", 0.05), mock.patch.object(stability, "_process_cpu_seconds", return_value=1.0), mock.patch.object(stability, "_thread_dump_files", return_value=set()), mock.patch.object(stability, "_write_minidump", minidump), mock.patch.object(stability, "_recent_skse_logs", return_value=[]):
                stall = wq.stall_evidence(self.ctx, stability, 4242, 0, sender=sender)
            self.assertEqual((exp_scans, False, intr, has_err, True, 1), (scans, stall["thread_dump_sent"], stall["thread_dump_interrupted"], bool(stall["errors"]), skip_msg in stall["thread_dump_skipped"], minidump.call_count))
class SkyLinkQaSmoke(WorldQaSmoke):
    def setUp(self):
        super().setUp()
        self.dll, self.archive_name = b"fixture SkyrimMCPPlugin bytes", "SkyLink-1.0.0.zip"
        self.archive = self.ctx.downloads / self.archive_name
        self.archive.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(self.archive, "w") as z: z.writestr(wq.SKYLINK_DLL, self.dll)
        self.skylink_block = {"enabled": True, "kind": "nexus", "modid": 175682, "fileid": 735824, "version": "1.0.0", "archive": self.archive_name, "sha256": hashlib.sha256(self.archive.read_bytes()).hexdigest(), "files": {wq.SKYLINK_DLL: hashlib.sha256(self.dll).hexdigest()}}
        self.write_catalogue(self.skylink_block)
        self.installed = self.ctx.mo2 / "mods" / wq.SKYLINK_MOD
        p = mock.patch.object(stability, "parse_skse_version", return_value=dict(HEADER_OK))
        p.start()
        self.addCleanup(p.stop)
    write_catalogue = lambda self, block: modops.write_json(self.base / "catalog.json", {"schema": "modops.modlist-catalog.v1", "entries": [], "qa_tools": {"skylink": block}})
    def test_install_cache_and_pin_cleanup(self):
        stale = self.installed / "SKSE" / "Plugins" / "Unpinned.dll"
        stale.parent.mkdir(parents=True)
        stale.write_bytes(b"stale")
        res = wq.ensure_skylink_qa(self.ctx)
        self.assertEqual(("enabled", wq.SKYLINK_MOD, self.dll, {wq.SKYLINK_DLL}, True, self.archive_name), (res["status"], res["mod"], (self.installed / wq.SKYLINK_DLL).read_bytes(), {p.relative_to(self.installed).as_posix() for p in self.installed.rglob("*") if p.is_file()}, wq.SKYLINK_MOD.startswith(wq.QA_MOD_PREFIX), wq.skylink_pinned_archive(self.ctx)))
        cache = self.base / "shared-archives"
        cache.mkdir()
        cached, orig = cache / self.archive_name, self.archive.read_bytes()
        cached.write_bytes(orig)
        self.archive.unlink()
        self.ctx.download_cache = cache
        with mock.patch.object(modops.shutil, "move", side_effect=AssertionError("no move")), mock.patch.object(modops, "download_verified", side_effect=AssertionError("offline")): res = wq.ensure_skylink_qa(self.ctx)
        self.assertEqual(("enabled", self.dll, orig, False, [self.archive_name]), (res["status"], (self.installed / wq.SKYLINK_DLL).read_bytes(), cached.read_bytes(), self.archive.exists(), sorted(p.name for p in cache.iterdir())))
        cached.write_bytes(b"wrong shared-cache archive")
        self.archive.write_bytes(orig)
        self.assertEqual(("enabled", b"wrong shared-cache archive"), (wq.ensure_skylink_qa(self.ctx)["status"], cached.read_bytes()))
        self.archive.unlink()
        modops.shutil.rmtree(self.installed)
        res = wq.ensure_skylink_qa(self.ctx)
        self.assertEqual(("refused", False, True), (res["status"], self.installed.exists(), "archive not in downloads" in res["reason"]))
    def test_refusals_modlist_and_profile_warnings(self):
        for label, block in (("disabled", {**self.skylink_block, "enabled": False}), ("truthy", {**self.skylink_block, "enabled": "yes"}), ("no_sha", {**self.skylink_block, "sha256": None}), ("no_file_pin", {**self.skylink_block, "files": {wq.SKYLINK_DLL: None}}), ("traversal", {**self.skylink_block, "archive": "../SkyLink.zip"}), ("no_archive", {**self.skylink_block, "archive": None})):
            with self.subTest(label=label):
                self.write_catalogue(block)
                self.assertEqual(("refused", False), (wq.ensure_skylink_qa(self.ctx)["status"], self.installed.exists()))
        self.assertIsNone(wq.skylink_pinned_archive(self.ctx))
        (self.base / "catalog.json").unlink()
        self.assertEqual("refused", wq.ensure_skylink_qa(self.ctx)["status"])
        self.write_catalogue(self.skylink_block)
        with mock.patch.object(stability, "parse_skse_version", return_value={**HEADER_OK, "status": "HEADER_BAD", "compatible": False}): self.assertEqual(("refused", False), (wq.ensure_skylink_qa(self.ctx)["status"], self.installed.exists()))
        orig_zip = self.archive.read_bytes()
        self.archive.write_bytes(b"tampered")
        res = wq.ensure_skylink_qa(self.ctx)
        self.assertEqual(("refused", True), (res["status"], "does not match the pin" in res["reason"]))
        with zipfile.ZipFile(self.archive, "w") as z: z.writestr(wq.SKYLINK_DLL, b"a different plugin")
        self.write_catalogue({**self.skylink_block, "sha256": hashlib.sha256(self.archive.read_bytes()).hexdigest()})
        res = wq.ensure_skylink_qa(self.ctx)
        self.assertEqual(("refused", False, True), (res["status"], (self.installed / wq.SKYLINK_DLL).exists(), wq.SKYLINK_DLL in res["reason"]))
        self.archive.write_bytes(orig_zip)
        path, orig_list = self.ctx.profile_dir / "modlist.txt", f"+Alpha\n+{wq.SKYLINK_MOD}\n".encode()
        path.write_bytes(orig_list)
        with wq.QaModList(path, [wq.COC_MOD], disable=(wq.SKYLINK_MOD,)): self.assertTrue(f"-{wq.SKYLINK_MOD}\n".encode() in path.read_bytes() and f"+{wq.SKYLINK_MOD}\n".encode() not in path.read_bytes())
        self.assertEqual(orig_list, path.read_bytes())
        crlf = b"# Mod list\r\n+Alpha\r\n-Beta\r\n+ModOps QA - COC On Load\r\n+Gamma\r\n"
        path.write_bytes(crlf)
        with wq.QaModList(path, [wq.SKYLINK_MOD, wq.COC_MOD], disable=(wq.LEGACY_COC_MOD,)): self.assertEqual(f"# Mod list\r\n+{wq.SKYLINK_MOD}\r\n+{wq.COC_MOD}\r\n+Alpha\r\n-Beta\r\n-{wq.LEGACY_COC_MOD}\r\n+Gamma\r\n".encode(), path.read_bytes())
        self.assertEqual(crlf, path.read_bytes())
        path.unlink()
        self.assertEqual([], wq.skylink_profile_warning(self.ctx))
        path.write_bytes(f"+Alpha\n-{wq.SKYLINK_MOD}\n".encode())
        self.assertEqual([], wq.skylink_profile_warning(self.ctx))
        path.write_bytes(orig_list)
        self.assertTrue(wq.skylink_profile_warning(self.ctx) and path.read_bytes() == orig_list)
        path.write_bytes(b"+Alpha\n")
        for loc in (self.ctx.mo2 / "mods" / "Alpha", self.ctx.mo2 / "overwrite", self.ctx.game / "Data"):
            plug = loc / wq.SKYLINK_DLL
            plug.parent.mkdir(parents=True, exist_ok=True)
            plug.write_bytes(b"x")
            self.assertTrue(wq.skylink_profile_warning(self.ctx))
            plug.unlink()
        self.assertEqual([], wq.skylink_profile_warning(self.ctx))
class WorldQaSmokeRun(WorldQaSmoke):
    def test_world_qa_wrapper_reports_retention_and_aborts(self):
        events = []
        with mock.patch.object(wq, "live_world_probe", lambda _c, **_k: events.append("launch") or {"reason": "WORLD_UNCALIBRATED", "status": "UNVERIFIED", "evidence": {"x": 1}}), mock.patch.object(modops, "backup_saves", side_effect=lambda _c: events.append("backup")): res = wq.world_qa(self.ctx, review=False)
        saved = json.loads((self.ctx.profile_dir / "modops-world.json").read_text(encoding="utf-8"))
        self.assertEqual((["backup", "launch"], "modops_qa_coc: WORLD_UNCALIBRATED", "WORLD_UNCALIBRATED", {"x": 1}, ["modops-world.json"]), (events, wq.attempt_chain(res), saved["reason"], saved["attempts"][0]["evidence"], [p.name for p in self.ctx.profile_dir.glob("modops-world*.json")]))
        for reason, status in (("WORLD_TIMEOUT", "UNVERIFIED"), ("COC_PLUGIN_NOT_LOADED", "UNVERIFIED"), ("NOT_FOREGROUND", "UNVERIFIED"), ("NEW_CRASH_LOG", "CRASH")):
            launches = []
            with mock.patch.object(wq, "live_world_probe", lambda _c, r=reason, s=status, **_k: launches.append(1) or {"reason": r, "status": s, "evidence": {}}), mock.patch.object(modops, "backup_saves"): out = wq.world_qa(self.ctx)
            self.assertEqual(([1], status), (launches, out["status"]))
        tail = "; see modops-world.json and modops-worldqa/"
        self.assertEqual("in-world QA crashed (DLL_DIALOG); error dialog names A.dll, B.dll; probable mod: unknown" + tail, wq.crash_message({"reason": "DLL_DIALOG", "dlls": ["A.dll", "B.dll"], "crash": None}))
        for src, suffix in (("S", " (stack-scan frame)"), ("P", "")): self.assertEqual("in-world QA crashed (NEW_CRASH_LOG); probable mod: Dynamic String Distributor" + suffix + tail, wq.crash_message({"reason": "NEW_CRASH_LOG", "crash": {"mapping": {"probable_mod": "Dynamic String Distributor", "stack_source": src}}}))
        names = [f"20261101-00000{i}" for i in range(6)]
        for n in names:
            d = self.ctx.profile_dir / "modops-worldqa" / n
            d.mkdir(parents=True)
            (d / "arrival.png").write_bytes(b"x")
        (self.ctx.profile_dir / "modops-worldqa" / "notes").mkdir()
        with mock.patch.object(wq, "live_world_probe", return_value={"reason": "WORLD_UNCALIBRATED", "status": "UNVERIFIED", "evidence": {}}), mock.patch.object(modops, "backup_saves"): wq.world_qa(self.ctx)
        self.assertEqual(sorted(names[-modops.KEEP_BACKUPS:] + ["notes"]), sorted(p.name for p in (self.ctx.profile_dir / "modops-worldqa").iterdir()))
        for patch_ctx, exc, exp_aborted, exp_extra in (
            ([mock.patch.object(modops, "backup_saves"), mock.patch.object(wq, "mo2_running", return_value=False), mock.patch.object(wq, "ensure_qa_mod", side_effect=RuntimeError("probe boom"))], RuntimeError, "RuntimeError: probe boom", ("dir", str(self.ctx.profile_dir / "modops-worldqa"))),
            ([mock.patch.object(wq, "live_world_probe", side_effect=wq.RestoreFailed("locked ini")), mock.patch.object(modops, "backup_saves")], wq.RestoreFailed, "RestoreFailed: locked ini", ("att", [])),
            ([mock.patch.object(wq, "live_world_probe", lambda _c, *, holder, **_k: (holder.__setitem__("res", {"status": "PASS", "reason": "ALIVE", "evidence": {}}), (_ for _ in ()).throw(wq.RestoreFailed("locked ini")))), mock.patch.object(modops, "backup_saves")], wq.RestoreFailed, None, ("run", ("UNVERIFIED", "PASS"))),
            ([mock.patch.object(wq, "live_world_probe", side_effect=AssertionError("no probe")), mock.patch.object(modops, "backup_saves", side_effect=OSError("disk full"))], OSError, "OSError: disk full", ("att", []))):
            with contextlib.ExitStack() as st:
                for p in patch_ctx: st.enter_context(p)
                with self.assertRaises(exc): wq.world_qa(self.ctx, review=False)
            saved = json.loads((self.ctx.profile_dir / "modops-world.json").read_text(encoding="utf-8"))
            if exp_aborted: self.assertEqual(exp_aborted, saved["aborted"])
            if exp_extra[0] == "dir": self.assertEqual(exp_extra[1], str(Path(saved["evidence_dir"]).parent))
            elif exp_extra[0] == "att": self.assertEqual(exp_extra[1], saved["attempts"])
            else: self.assertEqual(exp_extra[1], (saved["status"], saved["run_status"]))
    def test_scale_commands_and_snapshot_sidecar_cleanup(self):
        ini, modlist = self.ctx.profile_dir / "Skyrim.ini", self.ctx.profile_dir / "modlist.txt"
        modops.write_json(self.ctx.profile_dir / ".modops-minimal-profile.json", {"schema": "modops.minimal-profile.v1", "profile": self.ctx.profile})
        orig, mod_orig, seen = b"[Papyrus]\nbEnableLogging=0\n", b"# h\n+ModA\n", []
        for cmd, dry, restored in (("tune", True, False), ("tune", False, True), ("soak", False, True), ("capacity", False, True), ("skse-scan", False, True), ("loot", False, True)):
            ini.write_bytes(orig)
            modlist.write_bytes(mod_orig)
            wq.ProfileIni(ini, {("Papyrus", "bEnableLogging"): "1"}).__enter__()
            wq.QaModList(modlist).__enter__()
            args = argparse.Namespace(**{**vars(self.args), "command": cmd, "fps": None, "vrr": None, "minutes": 1, "qa_save": None, "fix": True, "no_provision": True, "dry_run": dry})
            seen.clear()
            with mock.patch.object(stability, {"loot": "loot_sort"}.get(cmd, cmd.replace("-", "_")), lambda *_a, **_k: seen.append((ini.read_bytes(), modlist.read_bytes())) or {"status": "PASS"}), mock.patch("builtins.print"): modops.run_scale_command(args)
            self.assertEqual((1, restored, restored), (len(seen), seen[0][0] == orig, seen[0][1] == mod_orig))
            wq.restore_stale_overrides(self.ctx.profile_dir)
        s_ini = self.ini / "Skyrim.ini"
        s_ini.write_bytes(b"[General]\nsLanguage=ENGLISH\n")
        snap = modops.snapshot(self.ctx, include_profile=False)
        s_ini.write_bytes(b"[Papyrus]\nbEnableLogging=1\n")
        for sfx in (wq.BACKUP_SUFFIX, wq.ABSENT_SUFFIX, wq.BACKUP_SUFFIX + ".tmp"): (self.ini / f"Skyrim.ini{sfx}").write_bytes(b"[Papyrus]\nbEnableLogging=0\n")
        modops.restore(snap)
        self.assertEqual((b"[General]\nsLanguage=ENGLISH\n", [], []), (s_ini.read_bytes(), [p.name for p in self.ini.glob("*.modops-worldqa*")], wq.restore_stale_overrides(self.ini)))
_REAL_RUN1_LUMA = {"arrival": (35.88, 41.18, "eJwBIAHf/h/QM1IzfToIJCITggdZFIgLAxHSFWMTiBVEEt8K6gu+DqAjmC9qPEcjVAxaHNUETAZTCvYR8g+HE6cRSQ7kD7MDUiJBGEQ6xBdXPzUkFgWXBKQL1w48DHQMWgvECg8M2ARMDmgHvQw1DwohkhJcBRQEUgbKBdwEIAHOBZECvAj8C7INZwoVCLcFcgnXCU0FCAYIBl8GygchBrcFcgaeCrgDkARyBMkHFBB7ChwGiwP7AwEFkQg6DS8KpQqMCPYFMwT7BGUEOQTJFCoMSAmxB7EHmANMBOgOkw8jDHQQmg5oBVIE6AQ5AaMEyQpHCsoH6Qm4CRUKpQ6sECMToRCtDmgGkQZZBAcDIAdyEewMZwy+DbINVBBCDXoOWxEEEKARlL87TcY="), "after-walk": (42.19, 26.48, "eJwBIAHf/geLB1kICAlgC58O9w42DYANTg82C7IL5Ai3B8QHGwTWBvUJDwwDDBwK/AsDDMUNYQyTCvYLhgs1C8sOgAv9C4wKVA3SDRwLQRHGDKwLjA2GDZMN2AyACUcMhgymC1oMxQzLDhAO0g5oCowNrA0pEkkKNAsPCyIMjAxtDeQOQg4vC58LQQg6C6wMrBHsEFwLcwoCDfEKNAuGCeMM5As7DEII6QqyD2IREQo0DYAT7A9bFDcOsg/xECMNrAz3EsAP/gqfEaAdBxN1FB4UKhpYFeAXcBVdEkMUbw9CFK4TQxbHCkEPoBhkHQEdBx7oGqkfQBUYF0QZ+hi1G+IX2hJ1FjgObhjOGeEXRBw5HEYdJhy2HFIjnyF5Hn4h9iCeIygfcl11UBA="), "final": (66.50, 38.92, "eJwBIAHf/gqlCsoRsxAQEfIVXRWuFscRzBL4EjARoA2ADNgJ3QUgDBATNxAqESoQhxKIFq4VuhfnFFwU4BNvFFYWnBacEz0UKhnnFj4XMhUkFu0bMhPyFq4ahBSCE64YzhIqEh4V+RcyEboZtRNWFZsRsxPNE/8VRBcAFkQU2hMwEwUXiRgMEPgUUBddF5YY+hCHEsASaBbaEboQ/hUFE+AYfRRvGecW+RVEGUUlNRAQHaocvBlRHgEXyBgGFFwQbheoGWQY1BjCHSAsPSE6IJggmChuIfYiNB1AHSYbthWoHhoPgSBTFMch1iTkLAUk/S26J24x5yC3J40lkyFmLP8j5BywH4sYJR5sKMYk9iO+KioodCr+IHIy9DLuKTYykC/UNJYy9E9XXAY=")}
def _real_run1_image(label):
    mean, spread, compressed = _REAL_RUN1_LUMA[label]
    unpacked = zlib.decompress(base64.b64decode(compressed))
    assert len(unpacked) == 288
    return {"mean_luma": mean, "spread_luma": spread, "grid_size": [16, 9], "grid": [v / 100 for v in struct.unpack(">144H", unpacked)], "sample_count": 2304}
class WorldCalibrationSmoke(WorldQaSmoke):
    @staticmethod
    def synthetic_image(reverse=False):
        rgb = bytearray(v for y in range(36) for x in range(64) for s in (20 + ((x * 9 + y * 7) % 150),) for v in ((230 - s if reverse else s),) * 3)
        return wq.frame_metrics(64, 36, bytes(rgb))
    def world_fixture(self):
        epoch = 1700000000.0
        arrival, after = self.synthetic_image(), self.synthetic_image(reverse=True)
        final = {**copy.deepcopy(after), "grid": [round(v + 0.25, 2) for v in after["grid"]], "mean_luma": round(after["mean_luma"] + 0.25, 2)}
        return {"crashed": False, "crash": None, "process_alive": True, "walk": {"status": "DONE", "refused": False, "actions": 32, "seconds": 40.0},
                "screenshots": [{"label": "arrival", "path": "synthetic-arrival.png", "size": [64, 36], "image": arrival}, {"label": "after-walk", "path": "synthetic-after.png", "size": [64, 36], "image": after}, {"label": "final", "path": "synthetic-final.png", "size": [64, 36], "image": final}],
                "evidence": {"data_loaded": True, "launched_at": dt.datetime.fromtimestamp(epoch, dt.timezone.utc).isoformat(), "coc_on_load": {"loaded": True, "command_at": epoch + 17}, "world_signal": "papyrus_activity",
                             "papyrus_activity": {"signal": "papyrus_activity", "coc_at": epoch + 17, "burst_at": epoch + 18, "burst_lines": 80, "followup_at": epoch + 40, "followup_delay": 22.0},
                             "timeline": [{"t": 12, "event": "data_loaded"}, {"t": 42, "event": "world_signal"}, {"t": 60, "event": "walk_start"}, {"t": 100, "event": "walk_end"}, {"t": 140, "event": "idle_end"}],
                             "foreground": [{"t": 11, "skyrim": True}], "calibration": {"samples": [{"t": 102, "cpu_s": 150}, {"t": 120, "cpu_s": 165}, {"t": 140, "cpu_s": 195}], "window": {"source": "IsHungAppWindow", "window_found": True, "hung": False}}}}
    _quiet_smoke_native_state = staticmethod(lambda: {"pid": 4321, "schema": "modops.qa-control.v1", "command": "state", "request_id": "a" * 32, "ok": True, "ready": True, "control_map_present": True, "movement_controls_enabled": True, "menu_blocked": False, "first_person": False, "third_person": True})
    _quiet_smoke_coc = staticmethod(lambda at: {"at": at, "line": f"[{dt.datetime.fromtimestamp(at):%Y-%m-%d %H:%M:%S}] [info] event=COC_SUBMITTED command[coc riverwood] execute[true]"})
    def _same_second_smoke_world(self, with_followup=True):
        data = self.world_fixture()
        data["startup"], data["evidence"]["profile_size"] = {"pid": 4321}, 0
        act = data["evidence"]["papyrus_activity"]
        act["burst_at"] = act["coc_at"]
        if with_followup: act.update(followup_source="native_state", native_followup_state=self._quiet_smoke_native_state(), native_followup_started_at=act["burst_at"] + 20, native_coc_commands_at_idle=[self._quiet_smoke_coc(act["coc_at"])])
        return data
    def eval_cal(self, mut=None, **kw):
        d = self.world_fixture()
        if mut: mut(d)
        return wq.evaluate_world_calibration(d, **kw)
    def test_window_hung_and_unattended_idle_recheck(self):
        if os.name == "nt":
            user32 = mock.Mock(IsHungAppWindow=mock.Mock(return_value=True))
            with mock.patch.object(wq, "_skyrim_hwnd", return_value=1234), mock.patch.object(wq.ctypes, "WinDLL", return_value=user32): self.assertEqual({"source": "IsHungAppWindow", "window_found": True, "hung": True}, wq.owned_skyrim_window_hung(4321))
            user32.IsHungAppWindow.assert_called_once_with(1234)
            with mock.patch.object(wq, "_skyrim_hwnd", return_value=None): missing = wq.owned_skyrim_window_hung(4321)
            self.assertEqual((None, False, "SKYRIM_HWND_NOT_FOUND"), (missing["hung"], missing["window_found"], missing["error"]))
        def simulate(*, last_crash=None, last_pid=None, visual=False):
            clk, counts = [0.0], {"crash": 0, "pid": 0}
            fake_time = types.SimpleNamespace(monotonic=lambda: (clk.__setitem__(0, clk[0] + 0.10), clk[0])[-1], time=lambda: 1762000000 + clk[0], sleep=lambda s: clk.__setitem__(0, clk[0] + s))
            st = mock.Mock(skyrim_dll_dialog=mock.Mock(return_value=None), _data_loaded=mock.Mock(return_value=True), _process_cpu_seconds=mock.Mock(side_effect=[1.0, 2.5]), _foreground_skyrim=mock.Mock(return_value=(False, "owner retained focus")), MENU_TIMEOUT=3, MENU_SETTLE=1, FocusRecovery=mock.Mock(return_value=mock.Mock(is_front=mock.Mock(return_value=False), events=[], wait=mock.Mock(return_value={"back": False, "failure": None, "event": {"action": "refused", "reason": "owner_input"}}))))
            st.skyrim_pids.side_effect = lambda: (counts.__setitem__("pid", counts["pid"] + 1), set() if counts["pid"] in (1, last_pid) else {4321})[-1]
            st.latest_crash.side_effect = lambda *a, **k: (counts.__setitem__("crash", counts["crash"] + 1), {"log": "new-crash.log"} if counts["crash"] == last_crash else None)[-1]
            res, watch = wq._base_result(), mock.Mock(done=False, poll=mock.Mock(return_value=False), evidence=mock.Mock(return_value={"mock": True}))
            res["evidence"]["skylink_qa"] = {"status": "disabled"}
            sig = {"signal": "papyrus_activity", "verified": False, "burst_lines": 26, "followup_delay": 30}
            with contextlib.ExitStack() as stack:
                for attr, val in (("time", fake_time), ("CHECK_EVERY", 0.1), ("WORLD_TIMEOUT", 4), ("WORLD_SETTLE", 1), ("SAMPLE_EVERY", 9999)): stack.enter_context(mock.patch.object(wq, attr, val))
                for attr, val in (("SignalWatch", watch), ("InputSender", mock.Mock()), ("coc_plugin_evidence", {"loaded": True}), ("coc_command_failure", None), ("coc_log_tail", []), ("papyrus_activity_signal", sig), ("_foreground_pid", 0), ("calibration_sample", {}), ("skylink_enabled", False)): stack.enter_context(mock.patch.object(wq, attr, return_value=val))
                stack.enter_context(mock.patch.object(wq.subprocess, "Popen", return_value=mock.Mock(poll=mock.Mock(return_value=0))))
                stack.enter_context(mock.patch.object(modops, "skyrim_running", return_value=True))
                wq._run(self.ctx, st, res, walk_seconds=0, idle_seconds=1, screenshots=False, run_dir=self.base, visual_checks=visual)
            return res, counts
        normal, counts = simulate()
        full, _ = simulate(visual=True)
        self.assertEqual(("PASS_UNATTENDED", ("UNVERIFIED", "FULL_QA_NOT_RUN_FOREGROUND_DENIED", False), True, ("CRASH", "NEW_CRASH_LOG"), ("CRASH", "PROCESS_EXIT")), (normal["status"], (full["status"], full["reason"], full["verified"]), counts["crash"] > 2 and counts["pid"] > 2, (lambda r: (r["status"], r["reason"]))(simulate(last_crash=counts["crash"])[0]), (lambda r: (r["status"], r["reason"]))(simulate(last_pid=counts["pid"])[0])))
    def test_visual_grid_and_luma_gates(self):
        data = self.world_fixture()
        self.assertGreater(wq.grid_luminance_difference(data["screenshots"][0]["image"], data["screenshots"][1]["image"]), wq.WORLD_MIN_GRID_CHANGE)
        res = wq.evaluate_world_calibration(data)
        self.assertEqual(("PASS", "WORLD_PASS", True, 16, [16, 9], 2304), (res["status"], res["reason"], all(r["passed"] for r in res["checks"].values()), len(res["checks"]), data["screenshots"][0]["image"]["grid_size"], data["screenshots"][0]["image"]["sample_count"]))
        data["advisor"] = {"calls": [{"answers": {"screen": {"choice": "black_or_frozen"}}, "error": "disagrees"}], "status": "ERROR", "recommendation": "BLOCK"}
        self.assertEqual(res, wq.evaluate_world_calibration(data))
        r1 = self.world_fixture()
        for row in r1["screenshots"]: row["image"] = _real_run1_image(row["label"])
        before, walk, final = [row["image"] for row in r1["screenshots"]]
        self.assertAlmostEqual(-0.207310, wq.grid_shape_correlation(before, walk), delta=0.001)
        self.assertAlmostEqual(0.921438, wq.grid_shape_correlation(walk, final), delta=0.001)
        self.assertEqual(("PASS", "WORLD_PASS"), (wq.evaluate_world_calibration(r1)["status"], wq.evaluate_world_calibration(r1)["reason"]))
        r1["screenshots"][0]["image"], r1["screenshots"][1]["image"], r1["screenshots"][2]["image"] = walk, final, before
        bad = wq.evaluate_world_calibration(r1)
        self.assertEqual((True, False, "UNVERIFIED"), (bad["checks"]["walk_grid_changed"]["passed"], bad["checks"]["walk_shape_changed"]["passed"], bad["status"]))
        sc = self.world_fixture()
        b0 = sc["screenshots"][0]["image"]
        sc["screenshots"][1]["image"] = {**copy.deepcopy(b0), "grid": [round(v * 1.15 + 33, 2) for v in b0["grid"]], "mean_luma": round(b0["mean_luma"] * 1.15 + 33, 2), "spread_luma": round(b0["spread_luma"] * 1.15, 2)}
        dec = wq.evaluate_world_calibration(sc)
        self.assertEqual((True, False, "UNVERIFIED", True), (dec["checks"]["walk_grid_changed"]["passed"], dec["checks"]["walk_shape_changed"]["passed"], dec["status"], dec["checks"]["walk_shape_changed"]["actual"]["normalized_grid_correlation"] > 0.99))
        dim = self.world_fixture()
        for idx in (1, 2):
            f = dim["screenshots"][idx]["image"]
            f["grid"], f["mean_luma"], f["spread_luma"] = [round(v * 0.12 + 0.5 * (idx - 1), 2) for v in f["grid"]], round(f["mean_luma"] * 0.12 + 0.5 * (idx - 1), 2), round(f["spread_luma"] * 0.12, 2)
        dec = wq.evaluate_world_calibration(dim)
        self.assertEqual((True, True, "PASS"), (dec["checks"]["after_walk_visible"]["passed"], dec["checks"]["final_visible"]["passed"], dec["status"]))
        dim["screenshots"][2]["image"].update(mean_luma=0.0, spread_luma=0.0)
        self.assertFalse(wq.evaluate_world_calibration(dim)["checks"]["final_visible"]["passed"])
        for val in (0, 6, 100):
            r = self.eval_cal(lambda d, v=val: d["screenshots"][0].__setitem__("image", wq.frame_metrics(64, 36, bytes([v, v, v]) * (64 * 36))))
            self.assertEqual(("UNVERIFIED", False, True), (r["status"], r["checks"]["arrival_visible"]["passed"], "ARRIVAL_VISIBLE" in r["reason"]))
        for delta in (0.0, 0.5):
            r = self.eval_cal(lambda d, dl=delta: d["screenshots"][1]["image"].__setitem__("grid", [v + dl for v in d["screenshots"][0]["image"]["grid"]]))
            self.assertEqual(("UNVERIFIED", False), (r["status"], r["checks"]["walk_grid_changed"]["passed"]))
    def test_idle_foreground_crash_and_coc_provenance_gates(self):
        src = Path(wq.__file__).read_text(encoding="utf-8")
        body = src[src.index("walk = walk_phase(sender, walk_seconds"):src.index("res[\"walk\"] = {k: walk[k]")]
        self.assertTrue(body.index('mark("walk_end")') < body.index('perf_request("perf_sample")') and src.count('mark("walk_end")') == 1 and '"FULL_QA_ROWS_NOT_RUN"' in src)
        for variant, failed in (("identical", "idle_frame_changed"), ("hung", "idle_window_responsive"), ("missing_hung", "idle_window_responsive")):
            d = self.world_fixture()
            if variant == "identical": d["screenshots"][2]["image"] = copy.deepcopy(d["screenshots"][1]["image"])
            elif variant == "hung": d["evidence"]["calibration"]["window"]["hung"] = True
            else: del d["evidence"]["calibration"]["window"]
            dec = wq.evaluate_world_calibration(d)
            self.assertEqual(("UNVERIFIED", False, True), (dec["status"], dec["checks"][failed]["passed"], failed.upper() in dec["reason"]))
            if variant == "missing_hung":
                arch = wq.evaluate_world_calibration(d, archival_replay=True)
                self.assertEqual(("PASS", True), (arch["status"], arch["checks"][failed]["actual"]["historical_replay_exception"]))
        for mut_fn in (lambda d: (d["evidence"]["timeline"][-1].__setitem__("t", 160), d["evidence"]["calibration"].__setitem__("samples", [{"t": 102, "cpu_s": 100}, {"t": 130, "cpu_s": 102}, {"t": 160, "cpu_s": 104}])), lambda d: (d["evidence"]["timeline"].insert(-1, {"event": "idle_start", "t": 150}), d["evidence"]["timeline"][-1].__setitem__("t", 210), d["evidence"]["calibration"].__setitem__("samples", [{"t": 100, "cpu_s": 0}, {"t": 140, "cpu_s": 1000}, {"t": 150, "cpu_s": 1000}, {"t": 210, "cpu_s": 1004}]))):
            chk = self.eval_cal(mut_fn)["checks"]["idle_cpu_advanced"]
            self.assertEqual((False, 60.0, 4.0), (chk["passed"], chk["actual"]["wall_s"], chk["actual"]["cpu_delta_s"]))
            if chk["actual"]["cpu_per_wall_s"] and abs(chk["actual"]["cpu_per_wall_s"] - 0.0667) < 0.01: self.assertAlmostEqual(0.0667, chk["actual"]["cpu_per_wall_s"], delta=0.0001)
        for vals in ((100, 100, 100), (100, 105, 108)):
            r = self.eval_cal(lambda d, vs=vals: ([s.__setitem__("cpu_s", v) for s, v in zip(d["evidence"]["calibration"]["samples"], vs)], d["evidence"]["calibration"]["samples"][-1].__setitem__("t", 130) if vs[-1] != vs[0] else None))
            self.assertEqual(("UNVERIFIED", False), (r["status"], r["checks"]["idle_cpu_advanced"]["passed"]))
        r = self.eval_cal(lambda d: d["walk"].__setitem__("refused", True))
        self.assertEqual(("PASS_UNATTENDED", False, True), (r["status"], r["checks"]["walk_completed"]["passed"], "WALK_COMPLETED" in r["reason"]))
        r = self.eval_cal(lambda d: d["evidence"]["foreground"].extend([{"t": 83, "skyrim": False}, {"t": 88, "skyrim": True}]))
        self.assertEqual(("PASS_UNATTENDED", False, [83.0]), (r["status"], r["checks"]["foreground_entire_walk"]["passed"], r["checks"]["foreground_entire_walk"]["actual"]["lost_t"]))
        r = self.eval_cal(lambda d: (d["evidence"]["foreground"].extend([{"t": 83, "skyrim": False}, {"t": 86, "skyrim": True}]), d["walk"].__setitem__("interruptions", [{"lost_t": 82.6, "back_t": 85.9, "action": "natural", "walk_action": "forward", "thief_pid": 555}])))
        self.assertEqual(("PASS", True), (r["status"], r["checks"]["foreground_entire_walk"]["passed"]))
        for pauses in ([{"lost_t": 60.0, "back_t": 62.0}], [{"lost_t": 82.0, "back_t": 82.0 + wq.WALK_FOREGROUND_RETURN_S + 5}], [{"lost_t": 82.6, "back_t": 85.9}] * (wq.WALK_MAX_INTERRUPTIONS + 1), [{"lost_t": "x", "back_t": 85.9}, {"lost_t": 82.6, "back_t": 85.9}]):
            r = self.eval_cal(lambda d, p=pauses: (d["evidence"]["foreground"].extend([{"t": 83, "skyrim": False}, {"t": 86, "skyrim": True}]), d["walk"].__setitem__("interruptions", p)))
            self.assertTrue(not r["checks"]["foreground_entire_walk"]["passed"] and r["status"] != "PASS")
        self.assertFalse(self.eval_cal(lambda d: (d["evidence"]["foreground"].append({"t": 83, "skyrim": False}), d["walk"].__setitem__("interruptions", [{"lost_t": 82.6, "back_t": 85.9}])))["checks"]["foreground_entire_walk"]["passed"])
        for mut, check in ((lambda x: x.__setitem__("crash", {"log": "new-crash.log"}), "no_new_crash_or_dialog"), (lambda x: x.__setitem__("dialog", {"text": "missing DLL"}), "no_new_crash_or_dialog"), (lambda x: x.__setitem__("screenshots", []), "arrival_visible"), (lambda x: x.__setitem__("process_alive", False), "process_alive_at_idle_end")):
            r = self.eval_cal(mut)
            self.assertEqual(("UNVERIFIED", False), (r["status"], r["checks"][check]["passed"]))
        d = self.world_fixture()
        epoch = dt.datetime.fromisoformat(d["evidence"]["launched_at"]).timestamp()
        d["evidence"]["coc_on_load"]["command_at"] = epoch + 5
        d["evidence"]["papyrus_activity"].update(coc_at=epoch + 5, burst_at=epoch + 6, followup_at=epoch + 38)
        self.assertEqual(("UNVERIFIED", False), (lambda r: (r["status"], r["checks"]["coc_after_data_loaded"]["passed"]))(wq.evaluate_world_calibration(d)))
        log = self.ctx.ini / "SKSE" / wq.COC_LOG
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(f"[{dt.datetime.fromtimestamp(epoch - 110):%Y-%m-%d %H:%M:%S}.0] [tid=99] event=COC_SUBMITTED command[coc riverwood] execute[true]\n", encoding="utf-8")
        log.with_name("skse64.log").write_text(f"[{dt.datetime.fromtimestamp(epoch + 17):%Y-%m-%d %H:%M:%S}.0] event=COC_SUBMITTED command[coc riverwood]\n", encoding="utf-8")
        cmd_t = wq.coc_command_time(self.ctx, epoch)
        self.assertEqual(epoch - 110, cmd_t)
        d["evidence"]["coc_on_load"]["command_at"] = cmd_t
        d["evidence"]["papyrus_activity"].update(coc_at=cmd_t, burst_at=cmd_t + 1, followup_at=cmd_t + 30)
        self.assertEqual(("UNVERIFIED", False), (lambda r: (r["status"], r["checks"]["coc_current_launch"]["passed"]))(wq.evaluate_world_calibration(d)))
    def test_papyrus_smoke_and_same_second_calibration(self):
        self.assertEqual(("UNVERIFIED", False), (lambda r: (r["status"], r["checks"]["papyrus_burst_followup"]["passed"]))(self.eval_cal(lambda d: d["evidence"].__setitem__("papyrus_activity", {}))))
        pap = self.ctx.ini / "Logs" / "Script" / "Papyrus.0.log"
        pap.parent.mkdir(parents=True, exist_ok=True)
        since = time.time() - 5
        pap.write_text(f"[{dt.datetime.fromtimestamp(since - 30):%m/%d/%Y - %I:%M:%S%p}] main menu script initialized\n", encoding="utf-8")
        self.assertIsNone(wq.papyrus_activity_signal(self.ctx, since, coc_at=since + 1))
        since = float(int(time.time()) - 100)
        cmd_at, burst_at = since + 17, since + 21
        pap.write_text(f"[{dt.datetime.fromtimestamp(burst_at):%m/%d/%Y - %I:%M:%S%p}] a script initialized\n" * 25, encoding="utf-8")
        self.assertIsNone(wq.papyrus_activity_signal(self.ctx, since, coc_at=cmd_at))
        reply, command = self._quiet_smoke_native_state(), self._quiet_smoke_coc(cmd_at)
        read, guard = mock.Mock(return_value=reply), mock.Mock()
        with mock.patch.object(wq, "coc_command_rows", return_value=[command]), mock.patch.object(wq, "require_desktop_lease", return_value=None):
            with mock.patch.object(wq.time, "time", return_value=burst_at + 19.9): self.assertIsNone(wq._smoke_papyrus_followup(self.ctx, since, read, guard, 4321))
            read.assert_not_called()
            with mock.patch.object(wq.time, "time", side_effect=[burst_at + 20, burst_at + 20.5]): proof = wq._smoke_papyrus_followup(self.ctx, since, read, guard, 4321)
        read.assert_called_once_with()
        self.assertEqual(("native_state", burst_at + 20.5, 25, reply), (proof["followup_source"], proof["followup_at"], proof["burst_lines"], proof["native_followup_state"]))
        refused_read = mock.Mock()
        with mock.patch.object(wq, "coc_command_rows", return_value=[command]), mock.patch.object(wq, "require_desktop_lease", side_effect=wq.DesktopLeaseError("lost lease")), mock.patch.object(wq.time, "time", return_value=burst_at + 20), self.assertRaisesRegex(wq.DesktopLeaseError, "lost lease"): wq._smoke_papyrus_followup(self.ctx, since, refused_read, guard, 4321)
        refused_read.assert_not_called()
        with mock.patch.object(wq, "coc_command_rows", return_value=[command, command]): self.assertIsNone(wq._smoke_papyrus_followup(self.ctx, since, mock.Mock(side_effect=AssertionError("dup")), mock.Mock(), 4321))
        for field, val in ((None, None), ("pid", 4322), ("menu_blocked", True), ("request_id", "unbound"), ("movement_controls_enabled", False), ("native_followup_started_at", 1700000037), ("native_coc_commands_at_idle", []), ("native_event", "COC_SUBMITTED_FAILED"), ("native_log_timestamp", 1700000016), ("native_recorded_timestamp", 10**400), ("profile_size", 1000), ("profile_size", None), ("profile_size", False)):
            with self.subTest(field=field):
                data = self.world_fixture()
                data["startup"], data["evidence"]["profile_size"] = {"pid": 4321}, 0
                act, rep = data["evidence"]["papyrus_activity"], self._quiet_smoke_native_state()
                cmd = self._quiet_smoke_coc(act["coc_at"])
                act.update(followup_source="native_state", native_followup_state=rep, native_followup_started_at=act["burst_at"] + 20, native_coc_commands_at_idle=[cmd])
                if field == "native_event": cmd["line"] = cmd["line"].replace("COC_SUBMITTED", val)
                elif field == "native_log_timestamp": cmd["line"] = self._quiet_smoke_coc(val)["line"]
                elif field == "native_recorded_timestamp": cmd["at"] = val
                elif field == "profile_size": data["evidence"][field] = val
                elif field in ("native_followup_started_at", "native_coc_commands_at_idle"): act[field] = val
                elif field is not None: rep[field] = val
                dec = wq.evaluate_world_calibration(data)
                self.assertEqual((field is None, "PASS" if field is None else "UNVERIFIED"), (dec["checks"]["papyrus_burst_followup"]["passed"], dec["status"]))
        self.assertEqual(("PASS", False), (wq.evaluate_world_calibration(self._same_second_smoke_world())["status"], wq.evaluate_world_calibration(self._same_second_smoke_world(with_followup=False))["checks"]["papyrus_burst_followup"]["passed"]))
        for mut in (lambda x: x["evidence"]["papyrus_activity"]["native_followup_state"].__setitem__("pid", 4322), lambda x: x["evidence"].__setitem__("profile_size", 1000), lambda x: x["evidence"]["papyrus_activity"].__setitem__("burst_at", x["evidence"]["papyrus_activity"]["burst_at"] - 1)):
            d_bad = self._same_second_smoke_world()
            mut(d_bad)
            self.assertFalse(wq.evaluate_world_calibration(d_bad)["checks"]["papyrus_burst_followup"]["passed"])
        for source in (None, "papyrus"):
            data = self.world_fixture()
            data["startup"], data["evidence"]["profile_size"] = {"pid": 4321}, 1000
            act = data["evidence"]["papyrus_activity"]
            act.update(native_followup_state=self._quiet_smoke_native_state(), native_followup_started_at=act["burst_at"] + 20, native_coc_commands_at_idle=[])
            if source is not None: act["followup_source"] = source
            self.assertEqual(("UNVERIFIED", False), (lambda d: (d["status"], d["checks"]["papyrus_burst_followup"]["passed"]))(wq.evaluate_world_calibration(data)))
        data = self.world_fixture()
        data["startup"] = {"pid": 4321}
        act, rep = data["evidence"]["papyrus_activity"], self._quiet_smoke_native_state()
        act["burst_at"] = act["coc_at"]
        for chg in (None, {"pid": 4322}, {"ready": False}, {"menu_blocked": True}, {"movement_controls_enabled": False}, {"third_person": 1}):
            act["native_state"] = None if chg is None else rep | chg
            self.assertEqual(("UNVERIFIED", False), (lambda d: (d["status"], d["checks"]["papyrus_burst_followup"]["passed"]))(wq.evaluate_world_calibration(data)))
        act["native_state"] = rep
        self.assertEqual(("PASS", True), (lambda d: (d["status"], d["checks"]["papyrus_burst_followup"]["passed"]))(wq.evaluate_world_calibration(data)))
class FocusRecoverySmoke(unittest.TestCase):
    def fixture(self, *, mode="verify"):
        state = {"front": {"hwnd": 200, "pid": 555, "exe": "windowsterminal.exe", "class": "CASCADIA_HOSTING_WINDOW_CLASS"}, "last": 100, "uptime": 10000, "alive": True, "attempts": 0}
        clock = types.SimpleNamespace(t=0.0, callback=None)
        clock.monotonic = lambda: clock.t
        clock.sleep = lambda s: (setattr(clock, "t", clock.t + s), clock.callback(clock.t) if clock.callback else None)
        def activate(pid):
            self.assertEqual(4242, pid)
            state["attempts"] += 1
            state["front"] = {"hwnd": 100, "pid": 4242, "exe": "skyrimse.exe", "class": "Skyrim"}
            return True, None
        return stability.FocusRecovery(4242, mode=mode, main_hwnd=lambda _p: 100, foreground=lambda: dict(state["front"]), last_input=lambda: state["last"], tick_ms=lambda: state["uptime"], activate=activate, alive=lambda _p: state["alive"], clock=clock.monotonic, sleep=clock.sleep), state, clock
    def test_verify_recovery_refusals_and_limits(self):
        rec, state, clock = self.fixture()
        clock.callback = lambda t: state.update(front={"hwnd": 100, "pid": 4242, "exe": "skyrimse.exe", "class": "Skyrim"}) if t >= .5 else None
        out = rec.wait(limit_s=3, phase="walk")
        self.assertEqual((True, "natural", "windowsterminal.exe", 0), (out["back"], out["event"]["action"], out["event"]["thief_exe"], state["attempts"]))
        rec, state, clock = self.fixture()
        out = rec.wait(limit_s=3)
        self.assertEqual((True, "recaptured", 1, 555, False, "none", True), (out["back"], out["event"]["action"], state["attempts"], out["event"]["thief_pid"], out["event"]["owner_input"], out["event"]["activation_input"], clock.t >= 1))
        clock.t += 0.3
        state["front"] = {"hwnd": 200, "pid": 555, "exe": "windowsterminal.exe", "class": "terminal"}
        sec = rec.wait(limit_s=1)
        self.assertEqual((False, True, "rapid_reloss", 1), (sec["back"], rec.disabled, sec["event"]["reason"], state["attempts"]))
        rec, state, clock = self.fixture()
        clock.callback = lambda t: state.update(last=110) if t >= .5 else None
        out = rec.wait(limit_s=2)
        self.assertEqual(("refused", "owner_input", 0), (out["event"]["action"], out["event"]["reason"], state["attempts"]))
        rec, state, _ = self.fixture()
        self.assertEqual(("owner_input", 0), (rec.wait(limit_s=1.5, owner_input_at_loss=True)["event"]["reason"], state["attempts"]))
        for exe, cls in (("consent.exe", "#32770"), ("explorer.exe", "CabinetWClass"), ("credentialuibroker.exe", "CredentialUI"), ("applicationframehost.exe", "ApplicationFrameWindow"), (None, "some_class"), ("windowsterminal.exe", None)):
            rec, state, _ = self.fixture()
            state["front"].update(exe=exe, **{"class": cls})
            self.assertEqual(("refused", 0), (rec.wait(limit_s=2)["event"]["action"], state["attempts"]))
        rec, state, _ = self.fixture()
        state["front"] = {"hwnd": 200, "pid": 4242, "exe": "skyrimse.exe", "class": "#32770"}
        self.assertEqual(("unsafe_foreground", 0), (rec.wait(limit_s=2)["event"]["reason"], state["attempts"]))
        rec, state, clock = self.fixture()
        for _ in range(3):
            base = clock.t
            clock.callback = lambda t, b=base: state.update(front={"hwnd": 100, "pid": 4242, "exe": "skyrimse.exe", "class": "Skyrim"}) if t >= b + .5 else None
            self.assertTrue(rec.wait(limit_s=1)["back"])
            state["front"] = {"hwnd": 200, "pid": 555, "exe": "windowsterminal.exe", "class": "terminal"}
            clock.t += 3
        clock.callback = None
        self.assertEqual(("verify_incident_limit", 0), (rec.wait(limit_s=2)["event"]["reason"], state["attempts"]))
        for alt in (False, True):
            rec, state, _ = self.fixture()
            rec._activate = lambda _p, u=alt, st=state: (st.__setitem__("attempts", st["attempts"] + 1), (st.__setitem__("last", 105), (False, "WINDOWS_REFUSED", "alt_tap"))[-1] if u else (False, "WINDOWS_REFUSED"))[-1]
            out = rec.wait(limit_s=3)
            self.assertEqual((False, "WINDOWS_REFUSED", 1, False), (out["back"], out["event"]["reason"], state["attempts"], out["event"]["owner_input"]))
            if alt: self.assertEqual("alt_tap", out["event"]["activation_input"])
        for sit in ("owner", "credential", "appframe", "dialog", "unknown", "disabled", "rapid", "limit"):
            rec, state, _ = self.fixture()
            if sit in ("credential", "appframe", "unknown"): state["front"]["exe"] = {"credential": "credentialuibroker.exe", "appframe": "applicationframehost.exe", "unknown": None}[sit]
            elif sit == "dialog": state["front"].update(pid=4242, **{"class": "#32770"})
            elif sit == "disabled": rec.disabled = True
            elif sit == "rapid": rec._recovered_at = 0.0
            elif sit == "limit": rec.events = [{}, {}, {}]
            rec._activate = mock.Mock(side_effect=AssertionError("activator must never run"))
            out = rec.wait(limit_s=1.5, owner_input_at_loss=sit == "owner")
            self.assertEqual((False, "none"), (out["back"], out["event"]["activation_input"]))
        rec, state, clock = self.fixture()
        clock.callback = lambda t: state.update(alive=False) if t >= .5 else None
        self.assertEqual(("PROCESS_EXIT", 0), (rec.wait(limit_s=5)["failure"], state["attempts"]))
    def test_low_level_activation_play_guardian_and_hwnd_guard(self):
        def simulate(*, direct=False, retry=False, interference=None, authorized=True):
            st, user32, trace = {"hwnd": 200, "tick": 100, "calls": 0}, mock.Mock(), {}
            def set_front(hwnd):
                self.assertEqual(100, hwnd)
                st["calls"] += 1
                if direct or (retry and st["calls"] == 2): st["hwnd"] = hwnd
                if interference == "foreign_window": st["hwnd"] = 300
                elif interference == "physical_input": st["tick"] = 101
            user32.SetForegroundWindow.side_effect = set_front
            user32.keybd_event.side_effect = lambda vk, sc, fl, ex: (self.assertEqual(0x12, vk), st.update(tick=105))
            with mock.patch.object(stability, "_skyrim_hwnd", return_value=100), mock.patch.object(stability, "_window_pid", side_effect=lambda h: 4242 if h == 100 else 555), mock.patch.object(stability, "_foreground_hwnd", side_effect=lambda: st["hwnd"]), mock.patch.object(stability, "_last_input_tick", side_effect=lambda: st["tick"]):
                return stability._foreground_skyrim(4242, trace=trace, user32=user32, allow_alt=authorized), trace, st, user32
        for kw, exp in ((dict(direct=True), ((True, None), "none", 1, 0)), (dict(authorized=False), (False, "none", 1, 0)), (dict(retry=True), ((True, None), "alt_tap", 2, [0, 2])), (dict(), (False, "alt_tap", 2, 2)), (dict(interference="foreign_window"), (False, "none", 1, 0)), (dict(interference="physical_input"), (False, "none", 1, 0))):
            out, tr, st, u32 = simulate(**kw)
            self.assertEqual(exp, (out if kw.get("direct") or kw.get("retry") else out[0], tr["activation_input"], st["calls"], [a.args[2] for a in u32.keybd_event.call_args_list] if kw.get("retry") else u32.keybd_event.call_count))
        rec, state, clock = self.fixture(mode="play")
        self.assertTrue(rec.wait(limit_s=3)["back"])
        clock.t += 4
        state["front"] = {"hwnd": 200, "pid": 555, "exe": "windowsterminal.exe", "class": "terminal"}
        self.assertEqual(("play_cooldown", 1), (rec.wait(limit_s=2)["event"]["reason"], state["attempts"]))
        seq = iter([{4242}, set()])
        g = stability.PlayFocusGuardian(4242, recovery=rec, pids=lambda: next(seq, set()), poll_s=0)
        g.run()
        g.stop()
        self.assertIsNone(g._thread)
        for return_at, stop_at in ((None, 125), (125, 130)):
            rec, state, clock = self.fixture(mode="play")
            game, browser = {"hwnd": 100, "pid": 4242, "exe": "skyrimse.exe", "class": "Skyrim"}, {"hwnd": 200, "pid": 555, "exe": "browser.exe", "class": "Chrome_WidgetWin_1"}
            state["front"] = game
            clock.callback = lambda t, ret=return_at, st=state: (st.__setitem__("uptime", 10000 + int(t * 1000)), st.__setitem__("front", game) if (ret and t >= ret) else (st.update(front=browser, last=15000) if t >= 5 else None))
            g = stability.PlayFocusGuardian(4242, recovery=rec, pids=lambda: {4242}, poll_s=.5)
            g._stop = types.SimpleNamespace(is_set=lambda lim=stop_at, c=clock: c.t >= lim, wait=lambda iv, c=clock: c.sleep(max(.5, iv)))
            g.run()
            inc = rec.events[0]
            self.assertEqual((0, 1, True, "owner_input", "refused"), (state["attempts"], len(rec.events), inc["owner_input"], inc["reason"], inc["action"]))
            if return_at: self.assertTrue(inc["back_t"] >= 125 and inc["returned_after_refusal"])
        rec, state, clock = self.fixture(mode="play")
        state["front"] = {"hwnd": 100, "pid": 4242, "exe": "skyrimse.exe", "class": "Skyrim"}
        for idx in range(65):
            clock.t = float(idx)
            self.assertTrue(rec.wait(limit_s=0)["back"])
        self.assertEqual((50, 15, 64), (len(rec.events), rec.events[0]["lost_t"], rec.events[-1]["lost_t"]))
        for fg_pid, hwnd in ((4242, 200), (9999, 100)):
            ev = []
            s = wq.InputSender(4242, foreground_pid=lambda p=fg_pid: p, foreground_hwnd=lambda h=hwnd: h, main_hwnd=lambda _p: 100, last_input=lambda: 101, send_scan=lambda c, up, e=ev: e.append(("key", c, up)), send_mouse=lambda dx, dy, e=ev: e.append(("mouse", dx, dy)), sleep=lambda _: None)
            for fn in (lambda: s.key("W"), lambda: s.mouse(10, 0)):
                with self.assertRaises(wq.ForegroundLost): fn()
            self.assertEqual([], ev)
        ev, hstate = [], {"hwnd": 100}
        s = wq.InputSender(4242, foreground_pid=lambda: 4242, foreground_hwnd=lambda: hstate["hwnd"], main_hwnd=lambda _p: 100, last_input=lambda: 101, send_scan=lambda c, up: ev.append((c, up)), send_mouse=lambda *_: None, sleep=lambda _: hstate.update(hwnd=200))
        with self.assertRaises(wq.ForegroundLost): s.key("W", hold_ms=300)
        self.assertEqual([(0x11, False), (0x11, True)], ev)
class PerProcessDpiAndForegroundOwnerTests(WorldQaSmoke):
    def test_dpi_env_and_foreground_owner_recording(self):
        import modops_shared
        for env, exp in (({}, ("HighDpiAware", False)), ({"__COMPAT_LAYER": "RunAsInvoker HIGHDPIAWARE"}, ("RunAsInvoker HIGHDPIAWARE", False))):
            with mock.patch.dict(os.environ, env, clear=True): self.assertEqual(exp, (modops_shared.game_launch_env()["__COMPAT_LAYER"], "__COMPAT_LAYER" in os.environ if not env else False))
        self.assertEqual({"__COMPAT_LAYER": "Win8RTM HighDpiAware", "KEEP": "1"}, modops_shared.game_launch_env({"__COMPAT_LAYER": "Win8RTM", "KEEP": "1"}))
        self.ctx._go_launch_budget = mock.Mock(launch_attempts=0, game_pids=set())
        with mock.patch.dict(os.environ, {}, clear=True):
            st, mo2, clock = mock.Mock(skyrim_pids=mock.Mock(return_value=set()), latest_crash=mock.Mock(return_value=None), stop_owned_skyrim=mock.Mock(return_value=[])), mock.Mock(poll=mock.Mock(return_value=0)), [0.0]
            with mock.patch.object(modops, "skyrim_running", return_value=False), mock.patch.object(wq.subprocess, "Popen", return_value=mo2) as popen_wq, mock.patch.object(wq.time, "monotonic", side_effect=lambda: (clock.__setitem__(0, clock[0] + 100.0), clock[0])[-1]), mock.patch.object(wq.time, "sleep", return_value=None):
                wq._run(self.ctx, st, wq._base_result(), walk_seconds=0, idle_seconds=0, screenshots=False, run_dir=self.base)
            self.assertEqual("HighDpiAware", popen_wq.call_args.kwargs["env"]["__COMPAT_LAYER"])
            pids, t = iter((set(), {99}, {99}, set())), [0.0]
            with contextlib.ExitStack() as stack:
                for tgt, attr, val in ((modops, "skyrim_running", False), (wq, "prepare_plain_launch_qa", {}), (stability, "skyrim_dll_dialog", None), (modops.time, "sleep", None)): stack.enter_context(mock.patch.object(tgt, attr, return_value=val))
                for tgt, attr in ((modops, "game_save_backup"), (modops, "game_launch_claim"), (modops, "game_pid_observed"), (wq, "restore_stale_overrides"), (stability, "stop_owned_skyrim")): stack.enter_context(mock.patch.object(tgt, attr))
                stack.enter_context(mock.patch.object(stability, "skyrim_pids", side_effect=lambda: next(pids, set())))
                popen_launch = stack.enter_context(mock.patch.object(modops.subprocess, "Popen", return_value=mo2))
                stack.enter_context(mock.patch.object(modops.time, "monotonic", side_effect=lambda: (t.__setitem__(0, t[0] + 31.0), t[0])[-1]))
                self.assertTrue(modops.launch(self.ctx, keep_open=False))
            self.assertEqual("HighDpiAware", popen_launch.call_args.kwargs["env"]["__COMPAT_LAYER"])
            with contextlib.ExitStack() as stack:
                for tgt, attr, val in ((stability, "skyrim_pids", set()), (modops, "skyrim_running", True), (stability, "skyrim_dll_dialog", None), (stability, "latest_crash", None), (stability, "_data_loaded", True)): stack.enter_context(mock.patch.object(tgt, attr, return_value=val))
                clk = [0.0]
                for tgt, attr, kw in ((stability, "stop_owned_skyrim", {}), (stability.time, "sleep", {"side_effect": lambda s: clk.__setitem__(0, clk[0] + max(float(s or 0), 0.1))}), (stability.time, "monotonic", {"side_effect": lambda: (clk.__setitem__(0, clk[0] + 0.1), clk[0])[-1]})): stack.enter_context(mock.patch.object(tgt, attr, **kw))
                stack.enter_context(mock.patch.object(stability, "MENU_SETTLE", 0))
                popen_soak = stack.enter_context(mock.patch.object(stability.subprocess, "Popen", return_value=mo2))
                stability.live_soak_probe(self.ctx, minutes=1)
            self.assertEqual(("HighDpiAware", False), (popen_soak.call_args.kwargs["env"]["__COMPAT_LAYER"], "__COMPAT_LAYER" in os.environ))
        self.assertIn("title", stability._foreground_window_info() if os.name == "nt" else {"title": None})
        state, owner = {"front": True, "launched": False, "sleeps": 0}, {"hwnd": 777, "pid": 8888, "exe": "powershell.exe", "class": "ConsoleWindowClass", "title": "Windows PowerShell"}
        st = mock.Mock(skyrim_dll_dialog=mock.Mock(return_value=None), latest_crash=mock.Mock(return_value=None), _process_cpu_seconds=mock.Mock(return_value=5.0), MENU_TIMEOUT=5, MENU_SETTLE=0)
        st.skyrim_pids.side_effect, st._data_loaded.side_effect, st._foreground_window_info.return_value = lambda: {4242} if state["launched"] else set(), [False, True], owner
        st.FocusRecovery.return_value = mock.Mock(events=[], is_front=mock.Mock(return_value=False), wait=mock.Mock(return_value={"back": False, "failure": None, "event": {}}))
        res = wq._base_result()
        res["evidence"]["skylink_qa"] = {"status": "disabled"}
        clk = [1000.0]
        with contextlib.ExitStack() as stack:
            for tgt, attr in ((modops, "game_launch_claim"), (modops, "game_pid_observed")): stack.enter_context(mock.patch.object(tgt, attr))
            for tgt, attr, val in ((modops, "skyrim_running", lambda: state["launched"]), (wq.subprocess, "Popen", lambda *_a, **_k: state.update(launched=True) or mock.Mock(poll=mock.Mock(return_value=0))), (wq, "_foreground_pid", lambda: 4242 if state["front"] else 8888), (wq, "_foreground_hwnd", lambda: 100 if state["front"] else 777), (wq.time, "monotonic", lambda: clk[0]), (wq.time, "sleep", lambda _s: (clk.__setitem__(0, clk[0] + max(float(_s or 0), 0.005)), state.__setitem__("sleeps", state["sleeps"] + 1), state.__setitem__("front", False) if state["sleeps"] >= 2 else None))): stack.enter_context(mock.patch.object(tgt, attr, side_effect=val))
            stack.enter_context(mock.patch("modops_ime.GameImeGuard", return_value=mock.Mock(last={"status": "IME_CLOSED"}, ensure=mock.Mock(return_value={"status": "IME_CLOSED"}))))
            for attr, val in (("SignalWatch", mock.Mock(poll=mock.Mock(return_value=False), evidence=mock.Mock(return_value={"done": False, "events": []}))), ("InputSender", mock.Mock()), ("_skyrim_hwnd", 100), ("coc_plugin_evidence", {"loaded": True}), ("coc_command_failure", None), ("_papyrus_marker", None), ("_coc_log_lines", []), ("papyrus_activity_signal", None)): stack.enter_context(mock.patch.object(wq, attr, return_value=val))
            stack.enter_context(mock.patch.object(wq, "WORLD_TIMEOUT", 0.01))
            wq._run(self.ctx, st, res, walk_seconds=0, idle_seconds=0, screenshots=False, run_dir=self.base)
        self.assertEqual(([True, False], owner), ([r["skyrim"] for r in res["evidence"]["foreground"]], res["evidence"]["foreground"][1]["owner"]))
class LaneT2LiveQaContractsSmoke(unittest.TestCase):
    def test_vision_budget_downscaling_perf_order_and_killmove(self):
        import inspect, modops_combat_qa as cqa, modops_models as models, modops_uiqa as uiqa, modops_vision as vision
        self.assertEqual((35.0, 50.0, 3.0, 10.0, 960, 450_000), (vision.MODEL_TIMEOUT, vision.VERDICT_BUDGET, vision.MIN_ATTEMPT_S, vision.LATER_RESERVE_S, vision.CAPTURE_MAX_W, vision.CAPTURE_MAX_B))
        self.assertEqual((4, 8.0, 45, 35.0, 12.0, 2.0, 9.0, 960, 450_000, 0.8, 8.0), (wq.WORLD_SETTLE, wq.SAVE_CHECK_POST_SECONDS, cqa.PERF_SECONDS_TARGET, cqa.PERF_MIN_SECONDS, cqa.PERF_VISTA_SECONDS, cqa.PERF_VISTA_SETTLE_S, cqa.PERF_VISTA_MIN_SECONDS, wq.VISION_MAX_W, wq.VISION_MAX_B, uiqa.MCM_PAGE_FIRST_SETTLE_S, uiqa.HUD_QUIET_MAX_S))
        self.assertGreaterEqual(min(vision.MODEL_TIMEOUT, vision.VERDICT_BUDGET - vision.LATER_RESERVE_S), 35.0)
        vision.reset_tripped_backends()
        self.addCleanup(vision.reset_tripped_backends)
        status_by_name = {"agy": {"name": "agy", "status": "AVAILABLE", "models": []}}
        with mock.patch.object(models, "_pick_agy_model", return_value="gemini-4-hydrogen-medium"):
            self.assertTrue(vision._later_runnable(["agy"], status_by_name))
            with vision._TRIPPED_LOCK:
                vision._TRIPPED_BACKENDS["agy:gemini-4-hydrogen-medium"] = "QUOTA_EXHAUSTED"
            self.assertFalse(vision._later_runnable(["agy"], status_by_name))
        noisy = os.urandom(960 * 540 * 3)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "noisy.png"
            with mock.patch.object(wq.os, "name", "nt"), mock.patch.object(wq, "_thread_dpi_aware"), mock.patch.object(wq, "_skyrim_hwnd", return_value=1), mock.patch.object(wq, "_print_window", return_value=(960, 540, noisy)):
                capped = wq.capture_window(4242, p, max_width=960, max_bytes=450_000)
            self.assertTrue("path" in capped and capped["size"][0] < 960 and p.stat().st_size <= 450_000, capped)
        run_src, vista_src = inspect.getsource(wq._run), inspect.getsource(wq.run_vista_perf)
        self.assertTrue(vista_src.index('"vista_lock"') < vista_src.index('"perf_start"') < vista_src.index('"perf_stop"') < vista_src.index('"vista_release"'))
        perf_stop_idx = run_src.rindex('perf_request("perf_stop")')
        vista_idx = run_src.index("run_vista_perf(", perf_stop_idx)
        submit_idx = run_src.index('vision_jobs["submit"]()', perf_stop_idx)
        self.assertTrue(perf_stop_idx < vista_idx < submit_idx)
        from test_t8a_combat_qa import Clock, World
        clock, caps, sleeps = Clock(), [], []
        world = World(clock)
        orig_req = world.request
        def km_req(cmd, **kw):
            out = orig_req(cmd, **kw)
            if "combat_hp1" in world.calls and world.s.get("dummy_dead"):
                seen = sum(1 for c in world.calls[world.calls.index("combat_hp1"):] if c == "state")
                out.update(player_in_killmove=(seen == 1), killmove_events=1, killmove_age_ms=150 if seen == 1 else 700)
            return out
        world.request = km_req
        res = cqa.run_combat(world, world, capture=lambda lbl: (caps.append(lbl), {"path": lbl + ".png"})[-1], health_check=lambda: None, window_state=lambda: {"hung": False}, sleep=lambda dt_s: (sleeps.append(round(float(dt_s), 3)), clock.sleep(dt_s))[-1], clock=clock.monotonic)
        self.assertEqual("PASS", res["status"], res)
        self.assertIn("combat-killmove", caps)
        self.assertIn(0.3, sleeps)
        self.assertLess(world.calls.index("combat_killmove_prep"), world.calls.index("combat_hp1"))
        self.assertGreater(world.calls.index("combat_killmove_restore"), world.calls.index("combat_hp1"))
        clock2 = Clock()
        world2 = World(clock2)
        orig_req2 = world2.request
        world2.request = lambda cmd, **kw: (_ for _ in ()).throw(RuntimeError("hp1_boom")) if cmd == "combat_hp1" else orig_req2(cmd, **kw)
        res2 = cqa.run_combat(world2, world2, capture=lambda lbl: {"path": lbl + ".png"}, health_check=lambda: None, window_state=lambda: {"hung": False}, sleep=clock2.sleep, clock=clock2.monotonic)
        self.assertEqual("RuntimeError:hp1_boom", next(g["reason"] for g in res2["groups"] if g["name"] == "kill"))
        self.assertIn("combat_killmove_prep", world2.calls)
        self.assertIn("combat_killmove_restore", world2.calls)
