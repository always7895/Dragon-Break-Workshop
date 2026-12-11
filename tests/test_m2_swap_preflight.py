"""M2 swap journal, C1 sidecars, BodySlide/OneDrive/input/crash-triage safeguards, Steam preflight, INI seed and shader prewarm."""
import builtins, ctypes, hashlib, json, ntpath, os, shutil, struct, sys, tempfile, threading, unittest
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import modops_bootstrap as boot, modops_elevate as el, modops_loggates as lg
import modops_net as net, modops_stability as S1

# M2-W2 offline suite: swap journal, C1 sidecar, cold BodySlide validation, OneDrive guard, English IME, crash triage, native verdict.
TOOLS = Path(__file__).resolve().parents[1] / "tools"

class TempCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dbw-m2w2-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ctx = SimpleNamespace(mo2=self.tmp / "MO2")
        self.jdir = self.tmp / "MO2" / "modops"

    def mkdir(self, name, payload):
        d = self.tmp / name
        d.mkdir(parents=True)
        (d / "f.txt").write_text(payload, encoding="utf-8")
        return d

class SwapJournalTests(TempCase):
    def paths(self):
        return self.mkdir("staged", "new"), self.mkdir("target", "old"), self.tmp / "previous"

    def journal(self, staged, target, previous, had=True):
        S1._atomic_json(self.jdir / (target.name + S1.SWAP_SUFFIX), {"schema": S1.SWAP_JOURNAL_SCHEMA, "staged": str(staged),
                        "target": str(target), "previous": str(previous), "had_target": had})

    def test_happy_swap_removes_journal(self):
        staged, target, previous = self.paths()
        S1.swap_dir(staged, target, previous, journal_dir=self.jdir)
        self.assertEqual((target / "f.txt").read_text(encoding="utf-8"), "new")
        self.assertEqual((previous / "f.txt").read_text(encoding="utf-8"), "old")
        self.assertEqual(list(self.jdir.glob("*" + S1.SWAP_SUFFIX)), [])

    def test_crash_between_renames_rolls_back(self):
        staged, target, previous = self.paths()
        self.journal(staged, target, previous)
        target.rename(previous)
        out = S1.reconcile_swap_journals(self.ctx)
        self.assertEqual(out, [f"ROLLED_BACK:{target}"])
        self.assertEqual((target / "f.txt").read_text(encoding="utf-8"), "old")
        self.assertTrue(staged.is_dir())
        self.assertEqual(list(self.jdir.iterdir()), [])

    def test_crash_before_first_rename_is_not_started(self):
        staged, target, previous = self.paths()
        self.journal(staged, target, previous)
        self.assertEqual(S1.reconcile_swap_journals(self.ctx), [f"NOT_STARTED:{target}"])
        self.assertEqual((target / "f.txt").read_text(encoding="utf-8"), "old")

    def test_crash_without_original_target_is_not_started(self):
        staged, previous = self.mkdir("staged", "new"), self.tmp / "previous"
        self.journal(staged, self.tmp / "target", previous, had=False)
        self.assertEqual(S1.reconcile_swap_journals(self.ctx), [f"NOT_STARTED:{self.tmp / 'target'}"])

    def test_crash_after_second_rename_completes(self):
        staged, target, previous = self.paths()
        self.journal(staged, target, previous)
        target.rename(previous)
        staged.rename(target)
        self.assertEqual(S1.reconcile_swap_journals(self.ctx), [f"COMPLETED:{target}"])
        self.assertEqual((target / "f.txt").read_text(encoding="utf-8"), "new")

    def test_unrecoverable_or_corrupt_journal_is_kept(self):
        staged, target, previous = self.tmp / "s", self.tmp / "t", self.tmp / "p"
        self.journal(staged, target, previous)
        (self.jdir / ("bad" + S1.SWAP_SUFFIX)).write_text("{not json", encoding="utf-8")
        out = S1.reconcile_swap_journals(self.ctx)
        self.assertEqual(len(out), 2)
        self.assertTrue(all(o.startswith("SWAP_JOURNAL_RECOVERY_FAILED:") for o in out))
        self.assertEqual(len(list(self.jdir.glob("*" + S1.SWAP_SUFFIX))), 2)

    def test_transient_permission_error_is_retried(self):
        staged, target, previous = self.paths()
        real, calls, sleeps = Path.rename, [], []
        def flaky(path, dest):
            calls.append(path.name)
            if len(calls) == 1:
                raise PermissionError(32, "locked by Defender")
            return real(path, dest)
        with mock.patch.object(Path, "rename", flaky):
            S1.swap_dir(staged, target, previous, journal_dir=self.jdir, sleep=sleeps.append)
        self.assertEqual(calls, ["target", "target", "staged"])
        self.assertEqual(sleeps, [0.3])
        self.assertEqual((target / "f.txt").read_text(encoding="utf-8"), "new")

    def test_in_process_failure_restores_target_and_drops_journal(self):
        staged, target, previous = self.paths()
        real = Path.rename
        def broken(path, dest):
            if path.name == "staged":
                raise OSError(112, "disk full")
            return real(path, dest)
        with mock.patch.object(Path, "rename", broken), self.assertRaises(OSError):
            S1.swap_dir(staged, target, previous, journal_dir=self.jdir)
        self.assertEqual((target / "f.txt").read_text(encoding="utf-8"), "old")
        self.assertFalse(previous.exists())
        self.assertEqual(list(self.jdir.glob("*" + S1.SWAP_SUFFIX)), [])

    def test_pending_journal_and_stale_previous_refuse(self):
        staged, target, previous = self.paths()
        self.journal(staged, target, previous)
        with self.assertRaisesRegex(RuntimeError, "SWAP_JOURNAL_PENDING"):
            S1.swap_dir(staged, target, previous, journal_dir=self.jdir)
        S1.reconcile_swap_journals(self.ctx)
        previous.mkdir()
        with self.assertRaisesRegex(FileExistsError, "SWAP_PRECONDITION"):
            S1.swap_dir(staged, target, previous, journal_dir=self.jdir)

    def test_retry_is_bounded(self):
        sleeps = []
        def locked():
            raise PermissionError(5, "denied")
        with self.assertRaises(PermissionError):
            S1._retry(locked, sleep=sleeps.append)
        self.assertEqual(len(sleeps), 5)
        self.assertAlmostEqual(sum(sleeps), 1.5)

class C1SidecarTests(TempCase):
    def setUp(self):
        super().setUp()
        self.ini, self.json_ = self.tmp / "SkyrimPrefs.ini", self.tmp / "SettingsUser.json"
        self.ini.write_bytes(b"\xef\xbb\xbf[Display]\r\nfFrameGen=0\r\n")
        self.new = self.tmp / "created.json"
        self.paths = [self.ini, self.json_, self.new]
        self.json_.write_bytes(b'{"frameGenerationMode": 0}')
        self.before = {p: p.read_bytes() for p in (self.ini, self.json_)}

    def mutate(self):
        self.ini.write_bytes(b"[Display]\nfFrameGen=1\n")
        self.json_.write_bytes(b'{"frameGenerationMode": 1}')
        self.new.write_bytes(b"{}")

    def assert_restored(self):
        for p, data in self.before.items():
            self.assertEqual(p.read_bytes(), data)
        self.assertFalse(self.new.exists())
        self.assertEqual(sorted(p.name for p in self.jdir.iterdir()), [])

    def test_trial_restores_after_clean_exit(self):
        state = {"n": 2}
        def running():
            state["n"] -= 1
            return ["SkyrimSE.exe"] if state["n"] > 0 else []
        def trial():
            self.assertTrue((self.jdir / S1.C1_SIDECAR).exists())
            self.mutate()
            return "fps"
        self.assertEqual(S1.run_c1_trial(self.ctx, self.paths, trial, processes=running, sleep=lambda s: None), "fps")
        self.assert_restored()

    def test_hard_kill_mid_trial_recovers_only_after_exit(self):
        S1.begin_c1_trial(self.ctx, self.paths)
        self.mutate()
        self.assertEqual(S1.reconcile_c1_sidecars(self.ctx, processes=lambda: ["ModOrganizer.exe"]),
                         ["C1_RESTORE_DEFERRED_RUNNING:modorganizer.exe"])
        self.assertEqual(self.ini.read_bytes(), b"[Display]\nfFrameGen=1\n")
        restored = S1.reconcile_c1_sidecars(self.ctx, processes=lambda: ["explorer.exe"])
        self.assertEqual(len(restored), 3)
        self.assert_restored()

    def test_game_still_running_keeps_sidecar_for_next_launch(self):
        clock = iter(range(0, 1000, 10))
        S1.run_c1_trial(self.ctx, self.paths, self.mutate, processes=lambda: ["usvfs_proxy_x86.exe"],
                        sleep=lambda s: None, clock=lambda: next(clock), exit_timeout=30)
        self.assertTrue((self.jdir / S1.C1_SIDECAR).exists())
        with self.assertRaisesRegex(RuntimeError, "C1_SIDECAR_PENDING"):
            S1.run_c1_trial(self.ctx, self.paths, self.mutate, processes=lambda: ["SkyrimSE.exe"], sleep=lambda s: None)
        S1.run_c1_trial(self.ctx, self.paths, lambda: None, processes=lambda: [])
        self.assert_restored()

    def test_corrupt_backup_fails_closed_and_keeps_sidecar(self):
        S1.begin_c1_trial(self.ctx, self.paths)
        next(self.jdir.glob(".modops-c1-0.bak")).write_bytes(b"tampered")
        with self.assertRaisesRegex(RuntimeError, "C1_SIDECAR_BAK_CORRUPT"):
            S1.reconcile_c1_sidecars(self.ctx, processes=lambda: [])
        self.assertTrue((self.jdir / S1.C1_SIDECAR).exists())

def nif(blocks=b"\0" * 4, n=1, version=(0x14020007, 1, 12, 100), types=1, sizes=None, count=None):
    """Minimal SSE NIF: header, block types, n block sizes summing to the block bytes, footer with one root."""
    ver, endian, user, bsver = version
    head = b"Gamebryo File Format, Version 20.2.0.7\n" + struct.pack("<IBIII", ver, endian, user, n if count is None else count, bsver)
    head += b"\x01\0" * 3 + struct.pack("<H", types) + (struct.pack("<I", 6) + b"NiNode") * types
    sizes = sizes or ([len(blocks)] + [0] * (n - 1))[:n]
    tables = struct.pack(f"<{n}H{n}I", *[0] * n, *sizes) + struct.pack("<III", 0, 0, 0)
    return head + tables + blocks + struct.pack("<II", 1, 0)

def pirt(morphs=1, verts=1, uv=b"\0\0"):
    """BodySlide TRI: one shape with position morphs (8-byte vertex) and a UV section (6-byte vertex)."""
    morph = b"\x03Big" + struct.pack("<fH", 1.0, verts) + struct.pack("<Hhhh", 0, 1, 2, 3) * verts
    return b"PIRT" + struct.pack("<H", 1) + b"\x04Body" + struct.pack("<H", morphs) + morph * morphs + uv

def frtri(v=1, md=1, ms=0, ext=0, x=0, lv=0):
    """FaceGen FRTRI003: 64-byte header, v vertices, md diff morphs and ms stat morphs."""
    head = b"FRTRI003" + struct.pack("<10i", v, 0, 0, lv, 0, x, ext, md, ms, 0) + b"\0" * 16
    body = b"\0" * (v * 12) + (b"\0" * (x * 8) if ext & 1 else b"")
    body += (struct.pack("<i", 4) + b"Big\0" + struct.pack("<f", 1.0) + b"\0" * (v * 6)) * md
    return head + body + (struct.pack("<i", 4) + b"Sta\0" + struct.pack("<ii", 1, 0)) * ms

NIF, TRI = nif(), frtri()

class BodySlideTests(TempCase):
    def out(self, files):
        d = self.tmp / "MO2" / "mods" / "BodySlide Output"
        for rel, data in files.items():
            (d / rel).parent.mkdir(parents=True, exist_ok=True)
            (d / rel).write_bytes(data)
        return d

    def test_cold_install_overrides_ksa_only_in_memory_only(self):
        catalogue = self.tmp / "catalog.json"
        catalogue.write_text(json.dumps({"himbo": {"ksa_only": True}}), encoding="utf-8")
        himbo = json.loads(catalogue.read_text(encoding="utf-8"))["himbo"]
        plan = S1.discover_cold_bodyslide_plan(self.ctx, {"group": "3BA"}, himbo)
        self.assertTrue(plan["cold_install"])
        self.assertIs(plan["himbo"]["ksa_only"], False)
        self.assertIs(himbo["ksa_only"], True)
        self.assertIs(json.loads(catalogue.read_text(encoding="utf-8"))["himbo"]["ksa_only"], True)

    def test_warm_install_keeps_ksa_only(self):
        self.out({"meshes/body.NIF": NIF})
        plan = S1.discover_cold_bodyslide_plan(self.ctx, {}, {"ksa_only": True})
        self.assertEqual((plan["cold_install"], plan["nif_count"], plan["himbo"]["ksa_only"]), (False, 1, True))
        self.assertIsNone(S1.discover_cold_bodyslide_plan(self.ctx, {}, None)["himbo"])

    def test_output_validation_codes(self):
        empty = S1.validate_body_output(self.tmp / "missing", trimorphs=True)
        self.assertEqual(empty["errors"], ["BODYSLIDE_ZERO_NIFS", "BODYSLIDE_MISSING_TRIMORPHS"])
        d = self.out({"a/body.nif": NIF, "a/body.tri": TRI})
        self.assertEqual(S1.validate_body_output(d, trimorphs=True)["status"], "PASS")
        (d / "a/body.tri").unlink()
        self.assertEqual(S1.validate_body_output(d, trimorphs=True)["errors"], ["BODYSLIDE_MISSING_TRIMORPHS"])
        self.assertEqual(S1.validate_body_output(d, trimorphs=False)["status"], "PASS")
        self.out({"a/body.tri": pirt()})
        self.assertEqual(S1.validate_body_output(d, trimorphs=True)["status"], "PASS")
        self.out({"a/hands.nif": b"\0" * 64, "a/x.tri": b"BAD!" + b"\0" * 8})
        bad = S1.validate_body_output(d, trimorphs=True)
        self.assertEqual((bad["errors"], bad["tri_count"], len(bad["bad_headers"])), (["BODYSLIDE_BAD_HEADER"], 2, 2))
        self.out({"b/old.nif": b"NetImmerse File Format, Version 4.0.0.2"})
        self.assertIn(str(d / "b" / "old.nif"), S1.validate_body_output(d, trimorphs=True)["bad_headers"])

    def test_header_read_backs_off_on_permission_error(self):
        d, sleeps, state = self.out({"body.nif": NIF}), [], {"n": 0}
        def flaky(*args, **kw):
            state["n"] += 1
            if state["n"] < 3:
                raise PermissionError(32, "USVFS lock")
            return builtins.open(*args, **kw)
        with mock.patch.object(S1, "open", flaky, create=True):
            res = S1.validate_body_output(d, trimorphs=False, sleep=sleeps.append)
        self.assertEqual((res["status"], sleeps), ("PASS", [0.3, 0.3]))

class OneDriveGuardTests(unittest.TestCase):
    def probe_with(self, table):
        return lambda p: table.get(os.path.normcase(str(p)))

    def test_cloud_tag_range(self):
        for tag in (0x9000001A, 0x9000101A, 0x9000601A, 0x9000F01A):
            self.assertTrue(lg.is_cloud_tag(tag), hex(tag))
        for tag in (0x9000001B, 0xA000001A, 0xA0000003, 0x80000017, 0):
            self.assertFalse(lg.is_cloud_tag(tag), hex(tag))

    def test_ancestor_cloud_reparse_fails_closed(self):
        root = os.path.abspath("Z:/Users/me/OneDriveBiz/Games/MO2")
        anc = os.path.normcase(os.path.abspath("Z:/Users/me/OneDriveBiz"))
        res = lg.guard_onedrive_runtime_paths([root], probe=self.probe_with({anc: (0x10 | 0x400, 0x9000601A)}), env={})
        self.assertEqual((res["status"], res["code"]), ("FAIL", "ONEDRIVE_MUTABLE_ROOT"))
        self.assertEqual(os.path.normcase(res["hits"][0]["ancestor"]), anc)
        self.assertIn("0x9000601a", res["hits"][0]["reason"])

    def test_recall_on_access_and_env_root_and_probe_error(self):
        a, b = os.path.abspath("Z:/data/a"), os.path.abspath("Z:/od/b")
        res = lg.guard_onedrive_runtime_paths([a], probe=self.probe_with({os.path.normcase(a): (0x00400000, 0)}), env={})
        self.assertEqual(res["status"], "FAIL")
        res = lg.guard_onedrive_runtime_paths([b], probe=lambda p: None, env={"OneDriveConsumer": "Z:/od"})
        self.assertEqual(res["hits"][0]["reason"], "ONEDRIVE_ENV_ROOT")
        self.assertEqual(lg.guard_onedrive_runtime_paths([os.path.abspath("Z:/odx")], probe=lambda p: None,
                                                         env={"OneDrive": "Z:/od"})["status"], "PASS")
        def denied(p):
            raise PermissionError(5, "denied")
        self.assertTrue(lg.guard_onedrive_runtime_paths([a], probe=denied, env={})["hits"][0]["reason"].startswith("PROBE_FAILED"))
        self.assertEqual(lg.guard_onedrive_runtime_paths([None], probe=denied, env={})["hits"][0]["reason"], "UNRESOLVED_ROOT")

    def test_plain_junction_and_clean_tree_pass(self):
        a = os.path.abspath("Z:/Games/MO2")
        res = lg.guard_onedrive_runtime_paths([a], probe=self.probe_with({os.path.normcase(a): (0x410, 0xA0000003)}), env={})
        self.assertEqual(res, {"status": "PASS", "code": None, "hits": []})

    def test_context_roots_are_exact(self):
        ctx = SimpleNamespace(mo2="m", ini="i", profile_dir="p", downloads="d", backup="b", project="ignored", saves_dir="x")
        self.assertEqual(lg.context_roots(ctx, "ROOT", ["s1", "s2"]), ["ROOT", "m", "i", "p", "d", "b", "s1", "s2"])
        self.assertIn(None, lg.context_roots(SimpleNamespace(mo2="m"), "ROOT", []))

    @unittest.skipUnless(sys.platform == "win32", "FindFirstFileW")
    def test_real_probe_on_windows(self):
        d = Path(tempfile.mkdtemp(prefix="dbw-m2w2-"))
        self.addCleanup(shutil.rmtree, d, True)
        attrs, tag = lg._win_probe(d)
        self.assertTrue(attrs & 0x10)
        self.assertFalse(lg.is_cloud_tag(tag))
        self.assertIsNone(lg._win_probe(d / "missing"))
        self.assertEqual(lg.guard_onedrive_runtime_paths([d], env={})["status"], "PASS")

class FakeInput:
    def __init__(self, layouts=(0x04040404,), fg=(100,), owners=None, starts=None):
        self.calls, self.layouts, self.fg = [], list(layouts), list(fg)
        self.owners, self.starts = owners or {100: 1, 200: 42}, starts or {42: 777}
        self.delivered, self.unloads = True, True

    def layout_list(self):
        self.calls.append(("layout_list",))
        return tuple(self.layouts)

    def foreground(self):
        self.calls.append(("foreground",))
        return self.fg.pop(0) if len(self.fg) > 1 else self.fg[0]

    def thread_layout(self, hwnd):
        self.calls.append(("thread_layout", hwnd))
        return 0x04040404 if hwnd else 0

    def load(self, klid, flags):
        self.calls.append(("load", klid, flags))
        if 0x04090409 not in self.layouts:
            self.layouts.append(0x04090409)
        return 0x04090409

    def unload(self, hkl):
        self.calls.append(("unload", hkl))
        if self.unloads:
            self.layouts.remove(hkl)
        return self.unloads

    def pid_of(self, hwnd):
        return self.owners.get(hwnd, 0)

    def process_start(self, pid):
        return self.starts.get(pid)

    def send(self, hwnd, msg, wp, lp):
        self.calls.append(("send", hwnd, msg, lp))
        return self.delivered

    def close_ime(self, pid, hwnd):
        self.calls.append(("close_ime", pid, hwnd))
        return {"status": "IME_CLOSED"}

class EnglishInputTests(unittest.TestCase):
    def session(self, api):
        t = {"now": 0.0}
        def sleep(s):
            t["now"] += s
        return lg.EnglishInputSession(api=api, sleep=sleep, clock=lambda: t["now"])

    def test_snapshot_before_load_and_notellshell(self):
        api = FakeInput()
        with self.session(api) as s:
            names = [c[0] for c in api.calls]
            self.assertLess(names.index("layout_list"), names.index("load"))
            self.assertLess(names.index("thread_layout"), names.index("load"))
            self.assertEqual((s.l0, s.h0), ((0x04040404,), 0x04040404))
            self.assertIn(("load", "00000409", 0x82), api.calls)

    def test_ownership_checks_before_ime_control(self):
        api = FakeInput()
        with self.session(api) as s:
            for pid, hwnd, start in ((42, 100, 777), (42, 200, 778), (42, 200, None), (43, 200, 777)):
                self.assertEqual(s.enforce_on_hwnd(pid, hwnd, expected_start=start)["status"], "IME_OWNERSHIP_MISMATCH")
            self.assertFalse([c for c in api.calls if c[0] in ("send", "close_ime")])
            self.assertIsNone(s.enforce_on_hwnd(42, 200, expected_start=777, ready=False)["ime"])
            self.assertNotIn("close_ime", [c[0] for c in api.calls])
            self.assertEqual(s.enforce_on_hwnd(42, 200, expected_start=777)["status"], "ENGLISH_REQUESTED")
            self.assertIn(("close_ime", 42, 200), api.calls)
            self.assertIn(("send", 200, 0x0050, 0x04090409), api.calls)

    def test_exit_polls_null_foreground_restores_h0_and_unloads(self):
        api = FakeInput(fg=(100, 0, 0, 0, 100))
        s = self.session(api)
        s.__enter__()
        api.fg = [0, 0, 0, 100]
        s.__exit__(None, None, None)
        self.assertIn(("send", 100, 0x0050, 0x04040404), api.calls)
        self.assertEqual([c for c in api.calls if c[0] == "unload"], [("unload", 0x04090409)])
        self.assertTrue(s.restored)
        s.__exit__(None, None, None)
        self.assertEqual(len([c for c in api.calls if c[0] == "unload"]), 1)

    def test_no_unload_when_english_preexisted_and_bounded_poll(self):
        api = FakeInput(layouts=(0x04090409, 0x04040404))
        s = self.session(api)
        s.__enter__()
        api.fg = [0]
        s.__exit__(None, None, None)
        self.assertNotIn("unload", [c[0] for c in api.calls])
        self.assertFalse([c for c in api.calls if c[0] == "send"])
        self.assertLessEqual(len([c for c in api.calls if c[0] == "foreground"]), 33)
        self.assertTrue(s.restored)

    def test_game_window_is_not_given_h0(self):
        api = FakeInput()
        with self.session(api) as s:
            s.enforce_on_hwnd(42, 200, expected_start=777)
            api.fg = [200]
        self.assertNotIn(("send", 200, 0x0050, 0x04040404), api.calls)

    def test_no_cross_process_imm_association(self):
        src = Path(lg.__file__).read_text(encoding="utf-8")
        self.assertNotIn("ImmAssociate" + "Context", src)
        self.assertNotIn("KLF_ACTIVATE", src)

LOG = """Skyrim SSE v1.6.1170
CrashLoggerSSE v1-17-0-0

Unhandled exception "EXCEPTION_ACCESS_VIOLATION" at 0x7FF71C6CB3A9 {fault}\tmov rcx, [rax+0x08]

SYSTEM SPECS:
\tOS: Windows 11

PROBABLE CALL STACK:
\t[ 0] 0x7FF71C6CB3A9 SkyrimSE.exe+012B3A9
\t[ 1] 0x7FFA1B2C1234 EngineFixes.dll+0012345
\t[ 2] 0x7FFA1B2C9999 po3_Tweaks.dll+0001111
\t[ 3] 0x7FFA1B2CAAAA CommunityShaders.dll+0002222
\t[ 4] 0x7FFA1B2CBBBB usvfs_x64.dll+0003333
{extra}
REGISTERS:
\tRAX 0x1EB4A1C2340      (TESObjectREFR*)
\t\tFormID: 0x0A013BBF
\t\tFile: "{plugin}"
\tRBX 0x1EB4A1C9999      (char*) "meshes\\\\armor\\\\bad\\\\cuirass.nif"

MODULES:
\tBadMod.dll 0x7FFA1B2D0000
"""
OWNERS = {"badmod.dll": "Bad Mod", "badmod.esp": "Bad Mod", "po3_papyrusextender.dll": "Papyrus Extender",
          "meshes\\\\armor\\\\bad\\\\cuirass.nif": "Bad Mod", "skyrim.esm": "Base"}

def log(fault="SkyrimSE.exe+012B3A9", extra="", plugin="Skyrim.esm"):
    return LOG.format(fault=fault, extra=extra, plugin=plugin)

def owner(name):
    return OWNERS.get(name.lower())

class CrashTriageTests(unittest.TestCase):
    def test_parse_fields(self):
        p = lg.parse_crashlogger_log(log(extra="\t[ 5] 0x7FFA00000000 BadMod.dll+00ABCDE", plugin="BadMod.esp"))
        self.assertEqual((p["exception"], p["module"], p["rva"]), ("EXCEPTION_ACCESS_VIOLATION", "SkyrimSE.exe", 0x12B3A9))
        self.assertEqual(p["frames"][-1], ("BadMod.dll", 0xABCDE))
        self.assertEqual(len(p["frames"]), 6)
        self.assertEqual((p["formids"], p["files"]), (["0A013BBF"], ["BadMod.esp"]))
        self.assertEqual(len(p["assets"]), 1)
        self.assertFalse(p["device_removed"])

    def test_parse_from_path(self):
        d = Path(tempfile.mkdtemp(prefix="dbw-m2w2-"))
        self.addCleanup(shutil.rmtree, d, True)
        (d / "crash.log").write_text(log() + "DXGI_ERROR_DEVICE_REMOVED\n", encoding="utf-8")
        self.assertTrue(lg.parse_crashlogger_log(d / "crash.log")["device_removed"])

    def test_core_hook_stack_is_transparent(self):
        culprit = lg.resolve_culprit(lg.parse_crashlogger_log(log()), owner)
        self.assertEqual((culprit["mod"], culprit["reason"]), ("unknown", "ONLY_CORE_HOOK_FRAMES"))
        for name in ("EngineFixes.dll", "po3_Tweaks.dll", "CommunityShaders.dll", "CrashLogger.dll", "usvfs_x64.dll"):
            self.assertIn(name.lower(), lg.CORE_HOOK_DLLS)

    def test_no_four_char_prefix_matching(self):
        extra = "\t[ 5] 0x7FFA00000000 po3_PapyrusExtender.dll+0000100"
        culprit = lg.resolve_culprit(lg.parse_crashlogger_log(log(extra=extra)), owner)
        self.assertEqual((culprit["mod"], culprit["reason"], culprit["module"]), ("unknown", "UNCORROBORATED", "po3_papyrusextender.dll"))
        fault = lg.resolve_culprit(lg.parse_crashlogger_log(log(fault="po3_PapyrusExtender.dll+0000100")), owner)
        self.assertEqual((fault["mod"], fault["evidence"]), ("Papyrus Extender", ["EXCEPTION_MODULE"]))

    def test_registers_corroborate_stack_culprit(self):
        extra = "\t[ 5] 0x7FFA00000000 BadMod.dll+00ABCDE"
        culprit = lg.resolve_culprit(lg.parse_crashlogger_log(log(extra=extra, plugin="BadMod.esp")), owner)
        self.assertEqual(culprit["mod"], "Bad Mod")
        self.assertEqual(len(culprit["evidence"]), 2)

    def test_quarantine_then_repeat_halts(self):
        history, quarantined = [], []
        kw = {"owner_of": owner, "quarantine": lambda m: quarantined.append(m) or "disabled"}
        first = lg.parse_crashlogger_log(log(fault="BadMod.dll+00ABCDE"))
        self.assertEqual(lg.triage_crash_and_quarantine(first, history, **kw)["status"], "QUARANTINED")
        again = lg.parse_crashlogger_log(log(fault="badmod.DLL+abcde"))
        res = lg.triage_crash_and_quarantine(again, history, **kw)
        self.assertEqual(res["status"], "REPEAT_ROOT_CAUSE_HALT")
        self.assertEqual(quarantined, ["Bad Mod"])

    def test_unknown_culprit_never_quarantines_and_retries_are_bounded(self):
        history, quarantined = [], []
        kw = {"owner_of": owner, "quarantine": quarantined.append}
        self.assertEqual(lg.triage_crash_and_quarantine(lg.parse_crashlogger_log(log()), history, **kw)["status"], "NO_CORROBORATED_CULPRIT")
        self.assertEqual(lg.triage_crash_and_quarantine(lg.parse_crashlogger_log(log()), history, **kw)["status"], "REPEAT_ROOT_CAUSE_HALT")
        p2 = lg.parse_crashlogger_log(log(fault="BadMod.dll+0000001"))
        self.assertEqual(lg.triage_crash_and_quarantine(p2, history, **kw)["status"], "QUARANTINED")
        p3 = lg.parse_crashlogger_log(log(fault="BadMod.dll+0000002"))
        self.assertEqual(lg.triage_crash_and_quarantine(p3, history, **kw)["status"], "QUARANTINE_RETRIES_EXHAUSTED")
        self.assertEqual(quarantined, ["Bad Mod"])

def good_res():
    res = {k: {"status": "PASS"} for k in ("startup", "actions", "combat_qa", "perf", "face_discoloration_fix", "extra_actions", "save_check")}
    res["ui_qa"] = {"phase": "all", "checks": [{"name": "inventory", "status": "PASS"}]}
    return res

def good_listing():
    return {"light": False, "jobs": {"vision": ["omp", "none", "ollama"]},
            "backends": [{"name": "omp", "status": "UNAVAILABLE", "reason": "NOT_INSTALLED"},
                         {"name": "ollama", "status": "UNAVAILABLE", "reason": "LOCAL_PORT_CLOSED"},
                         {"name": "deepseek", "status": "UNAVAILABLE", "reason": "LOCAL_CPU_SERVICE_DOWN", "vision": True}]}

def good_ui():
    return {"status": "PASS", "mcm_count": 20, "expected_min_mcm": 20, "hud_state": "VISIBLE",
            "luma_mean": 90.0, "grid_variance": 40.0, "magenta_ratio": 0.0}

class NativeVerdictTests(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("MODOPS_NO_MODEL_CONFIG", None)
        ui = mock.patch.object(lg, "_ui_no_backend_ok", return_value=True)
        self.ui_ok = ui.start()
        self.addCleanup(ui.stop)

    def verdict(self, res=None, listing=None, ui=None, **kw):
        return lg.deterministic_native_verdict(res or good_res(), listing or good_listing(), native_ui=ui or good_ui(), **kw)

    def test_baseline_passes(self):
        self.assertEqual(self.verdict(), "DETERMINISTIC_NO_BACKEND")
        self.ui_ok.assert_called_once()

    def test_u9_hole1_startup_mcm_hud_required(self):
        res = good_res()
        del res["startup"]
        self.assertIsNone(self.verdict(res=res))
        for key, value in (("mcm_count", 19), ("mcm_count", None), ("mcm_count", True), ("hud_state", "HIDDEN"), ("hud_state", None)):
            ui = good_ui()
            ui[key] = value
            self.assertIsNone(self.verdict(ui=ui), (key, value))
        self.assertIsNone(lg.deterministic_native_verdict(good_res(), good_listing()))

    def test_u9_hole2_falsy_save_check_rejected(self):
        for value in (None, {}, {"status": "FAIL"}, "PASS"):
            res = good_res()
            res["save_check"] = value
            self.assertIsNone(self.verdict(res=res), value)
        res = good_res()
        del res["save_check"]
        self.assertIsNone(self.verdict(res=res))

    def test_u9_hole3_native_unavailable_fails_closed(self):
        res = good_res()
        res["ui_qa"]["checks"].append({"name": "mcm_open", "status": "NATIVE_UNAVAILABLE"})
        self.assertIsNone(self.verdict(res=res))
        res = good_res()
        res["perf"] = {"status": "NATIVE_UNAVAILABLE"}
        self.assertIsNone(self.verdict(res=res))
        res = good_res()
        res["ui_qa"] = None
        self.assertIsNone(self.verdict(res=res))

    def test_u9_hole4_none_sentinel_light_and_unsafe_never_bypass(self):
        listing = good_listing()
        listing["backends"][1] = {"name": "ollama", "status": "AVAILABLE"}
        self.assertIsNone(self.verdict(listing=listing))
        for light in (True, None):
            listing = good_listing()
            listing["light"] = light
            self.assertIsNone(self.verdict(listing=listing), light)
        for reason in ("UNSAFE_TOOLS", "INSTALLED_NOT_PROBED", "ISOLATED_NO_AUTH", "DISABLED_BY_ENV"):
            listing = good_listing()
            listing["backends"][0]["reason"] = reason
            self.assertIsNone(self.verdict(listing=listing), reason)
        listing = good_listing()
        listing["backends"].append({"name": "text-only", "status": "AVAILABLE", "reason": "INSTALLED_NOT_PROBED"})
        self.assertIsNone(self.verdict(listing=listing))
        listing = good_listing()
        listing["backends"][2]["status"] = "AVAILABLE"
        self.assertIsNone(self.verdict(listing=listing))
        self.assertIsNone(self.verdict(listing={"light": False, "jobs": {"vision": ["none"]}, "backends": []}))
        self.assertIsNone(self.verdict(listing=dict(good_listing(), error="boom")))

    def test_disabled_by_env_needs_explicit_opt_out(self):
        listing = good_listing()
        listing["backends"][0]["reason"] = "DISABLED_BY_ENV"
        os.environ["MODOPS_NO_MODEL_CONFIG"] = "1"
        self.assertEqual(self.verdict(listing=listing), "DETERMINISTIC_NO_BACKEND")

    def test_smoke_only_allows_skipped_combat(self):
        res = good_res()
        res["combat_qa"] = {"status": "SKIPPED_SMOKE"}
        self.assertIsNone(self.verdict(res=res))
        self.assertEqual(self.verdict(res=res, smoke=True), "DETERMINISTIC_NO_BACKEND")
        self.assertEqual(self.verdict(smoke=True), "DETERMINISTIC_NO_BACKEND")

    def test_monotonic_every_gate_flip_fails(self):
        for key in good_res():
            if key == "ui_qa":
                continue
            res = good_res()
            res[key] = {"status": "FAIL"}
            self.assertIsNone(self.verdict(res=res), key)
        for key, bad in (("status", "FAIL"), ("luma_mean", 2.0), ("luma_mean", 252.0), ("grid_variance", 11.9),
                         ("magenta_ratio", 0.005), ("magenta_ratio", None)):
            ui = good_ui()
            ui[key] = bad
            self.assertIsNone(self.verdict(ui=ui), (key, bad))
        res = good_res()
        res["extra_actions"] = {"status": "PASS_WITH_NATIVE_EXCEPTIONS"}
        self.assertEqual(self.verdict(res=res), "DETERMINISTIC_NO_BACKEND")
        self.ui_ok.return_value = False
        self.assertIsNone(self.verdict())

    def test_ui_checker_absent_fails_closed_and_fallback_untouched(self):
        mock.patch.stopall()
        with mock.patch.dict(sys.modules, {"modops_worldqa": None}):
            self.assertIsNone(self.verdict())
        self.assertFalse(hasattr(lg, "deterministic_vision_fallback"))

BOM = b"\xef\xbb\xbf"
SKYRIM_INI = BOM + b"[General]\r\nsLanguage=ENGLISH\r\n[Display]\r\nfFrameGen=0\r\n[Fonts]\r\nsFontConfigFile=Interface\\fontconfig.txt\r\n"

class SwapHardeningTests(TempCase):
    def test_only_transient_winerrors_are_retried(self):
        for exc in (OSError(2, "missing"), PermissionError(13, "denied"), OSError(112, "disk full")):
            sleeps = []
            def boom(e=exc):
                raise e
            with self.assertRaises(OSError):
                S1._retry(boom, sleep=sleeps.append)
            self.assertEqual(sleeps, [], exc)
        for exc in (OSError(13, "sharing", None, 32), OSError(33, "lock"), PermissionError(5, "denied")):
            calls, sleeps = [], []
            def flaky(e=exc):
                calls.append(1)
                if len(calls) < 3:
                    raise e
                return "ok"
            self.assertEqual(S1._retry(flaky, sleep=sleeps.append), "ok")
            self.assertEqual(sleeps, [0.3, 0.3], exc)

    def test_swap_and_reconcile_run_inside_the_lock(self):
        held = []
        class Lock:
            def __enter__(self):
                held.append("enter")
            def __exit__(self, *exc):
                held.append("exit")
        staged, target, previous = self.mkdir("staged", "new"), self.mkdir("target", "old"), self.tmp / "previous"
        real = S1._atomic_json
        with mock.patch.object(S1, "_atomic_json", lambda *a: (held.append("journal"), real(*a))):
            S1.swap_dir(staged, target, previous, journal_dir=self.jdir, lock=Lock)
        self.assertEqual(held, ["enter", "journal", "exit"])
        held.clear()
        self.assertEqual(S1.reconcile_swap_journals(self.ctx, lock=Lock), [])
        self.assertEqual(held, ["enter", "exit"])

    def test_named_mutex_excludes_other_threads_and_survives_abandon(self):
        name = f"Local\\DragonBreak.M2W2.{os.getpid()}.{threading.get_ident()}"
        inside, release, out = threading.Event(), threading.Event(), {}
        def holder():
            with S1.named_mutex(name):
                inside.set()
                release.wait(10)
        t = threading.Thread(target=holder)
        t.start()
        self.assertTrue(inside.wait(10))
        with self.assertRaisesRegex(TimeoutError, "SWAP_MUTEX_TIMEOUT"):
            with S1.named_mutex(name, timeout_ms=50):
                pass
        release.set()
        t.join(10)
        with S1.named_mutex(name, timeout_ms=1000):
            out["free"] = True
        k32, handles = S1._kernel32(), []
        def abandon():
            handles.append(k32.CreateMutexW(None, False, name))
            out["wait"] = k32.WaitForSingleObject(handles[0], 1000)
        t = threading.Thread(target=abandon)
        t.start()
        t.join(10)
        try:
            with S1.named_mutex(name, timeout_ms=1000):
                out["abandoned"] = True
        finally:
            k32.CloseHandle(handles[0])
        self.assertEqual(out, {"free": True, "wait": 0, "abandoned": True})

class C1HardeningTests(TempCase):
    def setUp(self):
        super().setUp()
        self.ini = self.tmp / "Skyrim.ini"
        self.ini.write_bytes(SKYRIM_INI)

    def test_each_guarded_process_defers_restore(self):
        S1.begin_c1_trial(self.ctx, [self.ini])
        for name in ("SKYRIMSE.EXE", "ModOrganizer.exe", "usvfs_proxy_x64.exe", "USVFS_PROXY_X86.exe"):
            out = S1.reconcile_c1_sidecars(self.ctx, processes=lambda n=name: ["explorer.exe", n])
            self.assertEqual(out, ["C1_RESTORE_DEFERRED_RUNNING:" + name.lower()])
        self.assertEqual(S1.c1_blockers(lambda: ["SkyrimSE.exe", "ModOrganizer.exe", "x.exe"]),
                         ["modorganizer.exe", "skyrimse.exe"])
        self.assertEqual(S1.reconcile_c1_sidecars(self.ctx, processes=lambda: ["skse64_loader.exe"]), [str(self.ini)])

    def test_scoped_restore_keeps_language_and_fonts(self):
        S1.begin_c1_trial(self.ctx, [self.ini], scoped={self.ini: [("Display", "fFrameGen"), ("display", "bFG")]})
        self.assertEqual(list(self.jdir.glob("*.bak")), [])
        data = self.ini.read_bytes().replace(b"fFrameGen=0\r\n", b"fFrameGen=1\r\nbFG=1\r\n")
        self.ini.write_bytes(data.replace(b"[Fonts]\r\n", b"[Fonts]\r\nsFontConfigFile2=x\r\n"))
        self.assertEqual(S1.reconcile_c1_sidecars(self.ctx, processes=lambda: []), [str(self.ini)])
        want = SKYRIM_INI.replace(b"[Fonts]\r\n", b"[Fonts]\r\nsFontConfigFile2=x\r\n")
        self.assertEqual(self.ini.read_bytes(), want)
        self.assertEqual(list(self.jdir.iterdir()), [])

    def test_scope_may_not_touch_language_or_fonts(self):
        for keys in ([("Fonts", "sFontConfigFile")], [("GENERAL", "SLANGUAGE")], [("Display", "x"), ("fonts", "y")]):
            with self.assertRaisesRegex(ValueError, "C1_SCOPE_FORBIDDEN"):
                S1.begin_c1_trial(self.ctx, [self.ini], scoped={self.ini: keys})
        self.assertFalse((self.jdir / S1.C1_SIDECAR).exists())

    def test_post_write_readback_drift_keeps_sidecar(self):
        for scoped in (None, {self.ini: [("Display", "fFrameGen")]}):
            S1.begin_c1_trial(self.ctx, [self.ini], scoped=scoped)
            torn = lambda p, data, sleep=None: Path(p).write_bytes(data + b"x")  # noqa: E731
            with mock.patch.object(S1, "_atomic_write", torn), self.assertRaisesRegex(RuntimeError, "C1_READBACK_DRIFT"):
                S1.reconcile_c1_sidecars(self.ctx, processes=lambda: [])
            self.assertTrue((self.jdir / S1.C1_SIDECAR).exists())
            S1.reconcile_c1_sidecars(self.ctx, processes=lambda: [])
            self.assertFalse((self.jdir / S1.C1_SIDECAR).exists())

    def test_ini_get_and_put(self):
        text = "[A]\r\nk=1\r\n\r\n[B]\r\nx=2\r\n"
        self.assertEqual((S1.ini_get(text, "a", "K"), S1.ini_get(text, "B", "k")), ("1", None))
        self.assertEqual(S1.ini_put(text, "A", "k", "5"), "[A]\r\nk=5\r\n\r\n[B]\r\nx=2\r\n")
        self.assertEqual(S1.ini_put(text, "A", "n", "7"), "[A]\r\nk=1\r\nn=7\r\n\r\n[B]\r\nx=2\r\n")
        self.assertEqual(S1.ini_put(text, "A", "K", None), "[A]\r\n\r\n[B]\r\nx=2\r\n")
        self.assertEqual(S1.ini_put(text, "C", "z", "1"), "[A]\r\nk=1\r\n\r\n[B]\r\nx=2\r\n[C]\r\nz=1\r\n")
        self.assertEqual(S1.ini_put("[A]\n", "A", "k", "1"), "[A]\nk=1\n")
        self.assertEqual(S1.ini_put(text, "B", "missing", None), text)

    def test_real_process_snapshot_sees_this_python(self):
        names = {n.casefold() for n in S1.running_process_names()}
        self.assertIn(Path(sys.executable).name.casefold(), names)

class BodySlideStructureTests(unittest.TestCase):
    def test_nif_bounds(self):
        self.assertTrue(S1.nif_ok(nif()))
        self.assertTrue(S1.nif_ok(nif(blocks=b"\0" * 9, n=3, types=2)))
        bad = {"truncated": nif()[:-1], "trailing": nif() + b"\0", "zero_blocks": nif(n=0),
               "size_past_eof": nif(sizes=[999]), "le_user_version": nif(version=(0x14020007, 1, 11, 83)),
               "big_endian": nif(version=(0x14020007, 0, 12, 100)), "old_version": nif(version=(0x14000005, 1, 12, 100)),
               "type_index_out_of_range": nif(types=0), "huge_block_count": nif(count=2**31),
               "header_only": b"Gamebryo File Format, Version 20.2.0.7\n", "no_newline": b"Gamebryo File Format",
               "netimmerse": nif().replace(b"Gamebryo", b"NetImmerse", 1)}
        for why, data in bad.items():
            self.assertFalse(S1.nif_ok(data), why)

    def test_tri_bounds(self):
        uv = struct.pack("<H", 1) + b"\x02UV" + struct.pack("<H", 1) + b"\x02uv" + struct.pack("<fH", 1.0, 2)
        uv += struct.pack("<Hhh", 0, 1, 2) * 2
        for why, data in (("pirt", pirt()), ("no_uv_section", pirt(uv=b"")), ("uv", pirt(uv=uv)), ("verts", pirt(verts=3)),
                          ("frtri", frtri()), ("stat", frtri(md=0, ms=1)), ("texture", frtri(ext=1, x=2))):
            self.assertTrue(S1.tri_ok(data), why)
        for why, data in (("zero_morphs", pirt(morphs=0)), ("truncated", pirt()[:-1]), ("trailing", pirt() + b"\0"),
                          ("uv_truncated", pirt(uv=uv[:-1])), ("lying_vertex_count",
                          pirt().replace(struct.pack("<fH", 1.0, 1), struct.pack("<fH", 1.0, 60000))),
                          ("bad_magic", b"PIRX" + pirt()[4:]), ("frtri_no_vertices", frtri(v=0)),
                          ("frtri_no_morphs", frtri(md=0)), ("frtri_truncated", frtri()[:-1]), ("frtri_trailing", frtri() + b"\0"),
                          ("frtri_labelled", frtri(lv=1)), ("frtri_negative", frtri(v=-1)), ("frtri_header_only", frtri()[:40])):
            self.assertFalse(S1.tri_ok(data), why)

    def test_truncated_output_fails_validation(self):
        d = Path(tempfile.mkdtemp(prefix="dbw-m2w2-"))
        self.addCleanup(shutil.rmtree, d, True)
        (d / "body_0.nif").write_bytes(nif()[:-3])
        (d / "body.tri").write_bytes(pirt())
        res = S1.validate_body_output(d, trimorphs=True)
        self.assertEqual((res["errors"], res["bad_headers"]), (["BODYSLIDE_BAD_HEADER"], [str(d / "body_0.nif")]))

class OneDriveKfmAndJunctionTests(unittest.TestCase):
    CLOUD = os.path.abspath("Z:/Users/me/OneDrive")

    def test_kfm_documents_flag_roots_under_documents(self):
        docs = os.path.join(self.CLOUD, "Documents")
        games = os.path.join(docs, "My Games", "Skyrim Special Edition")
        kw = {"probe": lambda p: None, "resolve": lambda p: None}
        res = lg.guard_onedrive_runtime_paths([games, os.path.abspath("Z:/Games/MO2")], env={"OneDrive": self.CLOUD},
                                              documents=lambda: docs, **kw)
        self.assertEqual([h["reason"] for h in res["hits"]], ["ONEDRIVE_KFM_DOCUMENTS"])
        local = os.path.abspath("Z:/Users/me/Documents")
        res = lg.guard_onedrive_runtime_paths([os.path.join(local, "My Games")], env={"OneDrive": self.CLOUD},
                                              documents=lambda: local, **kw)
        self.assertEqual(res["status"], "PASS")
        tagged = {os.path.normcase(self.CLOUD): (0x410, 0x9000001A)}
        res = lg.guard_onedrive_runtime_paths([games], env={}, documents=lambda: docs, resolve=lambda p: None,
                                              probe=lambda p: tagged.get(os.path.normcase(str(p))))
        self.assertEqual(res["hits"][0]["reason"], "ONEDRIVE_KFM_DOCUMENTS")

    def test_junction_is_resolved_before_the_walk(self):
        link, target = os.path.abspath("Z:/Games/MO2"), os.path.join(self.CLOUD, "MO2")
        resolve = lambda p: target if os.path.normcase(str(p)) == os.path.normcase(link) else None  # noqa: E731
        res = lg.guard_onedrive_runtime_paths([os.path.join(link, "profiles")], probe=lambda p: None,
                                              env={"OneDrive": self.CLOUD}, resolve=resolve, documents=lambda: None)
        self.assertEqual(res["hits"][0]["reason"], "ONEDRIVE_ENV_ROOT")
        self.assertEqual(os.path.normcase(res["hits"][0]["resolved"]), os.path.normcase(os.path.join(target, "profiles")))
        tagged = {os.path.normcase(self.CLOUD): (0x410, 0x9000101A)}
        probe = lambda p: tagged.get(os.path.normcase(str(p)))  # noqa: E731
        res = lg.guard_onedrive_runtime_paths([link], probe=probe, env={}, resolve=resolve, documents=lambda: None)
        self.assertTrue(res["hits"][0]["reason"].startswith("CLOUD_REPARSE"))
        plain = lg.guard_onedrive_runtime_paths([link], probe=probe, env={}, resolve=lambda p: None, documents=lambda: None)
        self.assertEqual(plain["status"], "PASS")

    @unittest.skipUnless(sys.platform == "win32", "CreateJunction + known_documents")
    def test_real_final_path_and_known_documents(self):
        d = Path(tempfile.mkdtemp(prefix="dbw-m2w2-"))
        self.addCleanup(shutil.rmtree, d, True)
        (d / "target").mkdir()
        import _winapi
        _winapi.CreateJunction(str(d / "target"), str(d / "link"))
        self.assertEqual(os.path.normcase(lg.final_path(d / "link")), os.path.normcase(lg.final_path(d / "target")))
        self.assertIsNone(lg.final_path(d / "missing"))
        self.assertEqual(lg._resolved(d / "link" / "no" / "such", lg.final_path), Path(lg.final_path(d / "target")) / "no" / "such")
        docs = lg.known_documents()
        sid = ctypes.c_ulong(1)
        self.assertTrue(ctypes.WinDLL("kernel32").ProcessIdToSessionId(os.getpid(), ctypes.byref(sid)))
        if sid.value != 0:
            self.assertTrue(docs and Path(docs).is_dir(), docs)
        else:
            self.assertTrue(docs is None or isinstance(docs, str))
            if docs and Path(docs).exists():
                self.assertTrue(Path(docs).is_dir(), docs)

class InputHardeningTests(unittest.TestCase):
    session = EnglishInputTests.session

    def test_send_timeout_and_unload_failure_are_reported(self):
        api = FakeInput()
        with self.session(api) as s:
            api.delivered = False
            self.assertEqual(s.enforce_on_hwnd(42, 200, expected_start=777)["status"], "SEND_TIMEOUT")
            api.unloads = False
        self.assertEqual((s.warnings, s.restored), (["UNLOAD_KEYBOARD_LAYOUT_FAILED"], False))
        self.assertEqual(self.session(FakeInput()).__enter__().warnings, [])

    def test_real_api_uses_send_message_timeout(self):
        src = Path(lg.__file__).read_text(encoding="utf-8")
        self.assertIn("SendMessageTimeoutW(hwnd, msg, wp, lp, SMTO_ABORTIFHUNG, SEND_TIMEOUT_MS", src)
        self.assertNotRegex(src, r"PostMessageW|SendMessageW\b")
        self.assertEqual((lg.SMTO_ABORTIFHUNG, lg.SEND_TIMEOUT_MS), (2, 500))

def own(name):
    return {"badmod.dll": "Bad Mod", "badmodhelper.dll": "Bad Mod"}.get(name.lower())

class TriageHardeningTests(unittest.TestCase):
    def test_other_top_n_frame_corroborates(self):
        extra = "\t[ 5] 0x1 BadMod.dll+00ABCDE\n\t[ 6] 0x2 BadModHelper.dll+0000010"
        culprit = lg.resolve_culprit(lg.parse_crashlogger_log(log(extra=extra)), own)
        self.assertEqual((culprit["mod"], culprit["evidence"]), ("Bad Mod", ["STACK_FRAME:badmodhelper.dll"]))
        same = "\t[ 5] 0x1 BadMod.dll+00ABCDE\n\t[ 6] 0x2 BadMod.dll+0000010"
        self.assertEqual(lg.resolve_culprit(lg.parse_crashlogger_log(log(extra=same)), own)["reason"], "UNCORROBORATED")
        far = "\n".join(["\t[ 5] 0x1 BadMod.dll+00ABCDE"] + [f"\t[{i}] 0x3 Other{i}.dll+0000001" for i in range(6, 10)]
                        + ["\t[10] 0x4 BadModHelper.dll+0000010"])
        self.assertEqual(lg.resolve_culprit(lg.parse_crashlogger_log(log(extra=far)), own)["reason"], "UNCORROBORATED")

    def test_repeat_key_is_normalised(self):
        parse = lambda **kw: lg.parse_crashlogger_log(log(**kw))  # noqa: E731
        p = parse(fault="BadMod.dll+00ABCDE", extra="\t[ 5] 0x1 Foo.dll+0000010")
        self.assertEqual(lg.root_cause_key(p), ("badmod.dll", "ABCDE", "EXCEPTION_ACCESS_VIOLATION", "foo.dll+10"))
        q = parse(fault="BADMOD.DLL+abcde", extra="\t[ 5] 0x2 FOO.dll+10")
        self.assertEqual(lg.root_cause_hash(p), lg.root_cause_hash(q))
        other_frame = parse(fault="BadMod.dll+00ABCDE", extra="\t[ 5] 0x1 Bar.dll+0000010")
        other_code = lg.parse_crashlogger_log(log(fault="BadMod.dll+00ABCDE", extra="\t[ 5] 0x1 Foo.dll+0000010")
                                              .replace("EXCEPTION_ACCESS_VIOLATION", "EXCEPTION_STACK_OVERFLOW"))
        other_rva = parse(fault="BadMod.dll+00ABCDF", extra="\t[ 5] 0x1 Foo.dll+0000010")
        hashes = {lg.root_cause_hash(x) for x in (p, other_frame, other_code, other_rva)}
        self.assertEqual(len(hashes), 4)
        self.assertEqual(lg.root_cause_key(parse())[3], "")

# M2-W2 offline suite: Steam/host preflight, first-launch INI seed, shader prewarm, and net gateway.

J = ntpath.join
STEAM, LIB = r"C:\Steam", r"D:\SteamLibrary"
GAME = J(LIB, "steamapps", "common", "Skyrim Special Edition")
INI_DIR = r"C:\Users\o\Documents\My Games\Skyrim Special Edition"
ACF_PATH = J(LIB, "steamapps", "appmanifest_489830.acf")
PROFILE = r"D:\MO2\profiles\ModOps-Main"

ACF = ('"AppState"\n{\n "appid" "489830"\n "installdir" "Skyrim Special Edition"\n'
       ' "StateFlags" "4"\n "AutoUpdateBehavior" "1"\n}\n')
LEGACY = ('"LibraryFolders"\n{\n "TimeNextStatsReport" "1"\n "ContentStatsID" "-1"\n'
          ' "1" "D:\\\\SteamLibrary"\n}\n')
MODERN = ('"libraryfolders"\n{\n "0"\n {\n  "path" "C:\\\\Steam"\n  "apps"\n  {\n   "228980" "1"\n'
          '  }\n }\n "1" // second library\n {\n  "path" "D:\\\\SteamLibrary"\n  "apps"\n'
          '  {\n   "489830" "12345"\n  }\n }\n}\n')
FLAGS = {"long_paths_enabled": True, "pagefile_commit_gb": 32, "vcredist_ok": True,
         "dotnet_desktop_ok": True, "controlled_folder_access": 0,
         "documents_path": r"C:\Users\p\Documents"}

def tmpdir():
    return tempfile.TemporaryDirectory(prefix="dbw-m2w2-")

def steam_fs(vdf, lib=LIB, acf_text=ACF):
    game = J(lib, "steamapps", "common", "Skyrim Special Edition")
    files = {J(STEAM, "steamapps", "libraryfolders.vdf"): vdf,
             J(lib, "steamapps", "appmanifest_489830.acf"): acf_text, J(game, "SkyrimSE.exe"): ""}
    return files, game

def run_preflight(files, *, mo2=r"E:\DBW\MO2", tier=1500, flags=None, ver="1.7.104.0",
                  free=None, mounted=None):
    free = {"C:": 50, "D:": 500, "E:": 500} if free is None else free
    return boot.preflight(steam_roots=[STEAM], mo2_root=mo2, tier=tier, flags=flags or FLAGS,
                          read_text=files.get, is_file=files.__contains__,
                          file_version=lambda exe: ver, free_gb=free.get, mounted=mounted)

def row(out, name):
    return next(c for c in out["checks"] if c["check"] == name)

def acf(flags="4", appid="489830", folder="Skyrim Special Edition"):
    return (f'"AppState"\n{{\n "appid" "{appid}"\n "StateFlags" "{flags}"\n'
            f' "installdir" "{folder}"\n}}\n')

def game_fs(**kw):
    return {ACF_PATH: acf(**kw), J(GAME, "SkyrimSE.exe"): "",
            J(GAME, "Skyrim_Default.ini"): "\ufeff[General]\r\nsLanguage=GERMAN\r\n"
                                            "uGridsToLoad=5\r\n\r\n[Display]\r\nfGamma=1\r\n"}

class SteamPreflightTests(unittest.TestCase):
    def test_legacy_numeric_library_found(self):
        files, game = steam_fs(LEGACY)
        self.assertEqual(boot.discover_skyrim([STEAM], read_text=files.get,
                                              is_file=files.__contains__)["game_root"], game)

    def test_modern_path_apps_format_and_escapes(self):
        kv = boot.parse_kv(MODERN)
        self.assertEqual(boot.libraries(kv), [(STEAM, frozenset({"228980"})),
                                              (LIB, frozenset({"489830"}))])
        files, game = steam_fs(MODERN)
        self.assertEqual(run_preflight(files)["settings"]["game_data"], J(game, "Data"))

    def test_parser_rejects_malformed_vdf(self):
        for bad in ('"a" {', '"a" "b" }', '"a" "unterminated', '"a"', '{ "a" "b" }'):
            with self.assertRaises(boot.VdfError, msg=bad):
                boot.parse_kv(bad)
        self.assertEqual(boot.parse_kv('\ufeffa b [$WIN32]\n"c" "x\\"y"'), {"a": "b", "c": 'x"y'})

    def test_ready_verdict_has_no_remediation(self):
        out = run_preflight(steam_fs(LEGACY)[0])
        self.assertEqual((out["status"], out["remediation"]), ("READY", []))
        self.assertEqual([c["check"] for c in out["checks"]], list(boot.ORDER))

    def test_wrong_runtime_blocks(self):
        out = run_preflight(steam_fs(LEGACY)[0], ver="1.6.1170.0")
        self.assertEqual(out["status"], "BLOCKED")
        self.assertEqual(out["remediation"], [boot.STEPS["runtime"]])

    def test_unreadable_version_is_unverified(self):
        out = run_preflight(steam_fs(LEGACY)[0], ver=None)
        self.assertEqual(out["status"], "UNVERIFIED")

    def test_space_sums_roles_on_one_drive(self):
        files = steam_fs(LEGACY)[0]
        ok = run_preflight(files, mo2=r"D:\DBW\MO2", free={"D:": 225})
        self.assertEqual(ok["status"], "READY")
        low = run_preflight(files, mo2=r"D:\DBW\MO2", free={"D:": 224})
        self.assertEqual((low["status"], row(low, "space")["status"]), ("BLOCKED", "FAIL"))
        tier3000 = run_preflight(files, tier=3000, free={"D:": 500, "E:": 400})
        self.assertIn("E: 400/460 GB", row(tier3000, "space")["detail"])
        unknown = run_preflight(files, free={"D:": 500})
        self.assertEqual(row(unknown, "space")["status"], "UNVERIFIED")

    def test_host_flags_fail_in_fixed_order(self):
        flags = dict(FLAGS, long_paths_enabled=False, pagefile_commit_gb=8, vcredist_ok=None)
        out = run_preflight(steam_fs(LEGACY)[0], flags=flags)
        self.assertEqual(out["status"], "BLOCKED")
        self.assertEqual(out["remediation"], [boot.STEPS[k] for k in ("long_paths", "pagefile",
                                                                        "vcredist")])

    def test_missing_or_unsafe_install_not_found(self):
        unsafe = ACF.replace("Skyrim Special Edition", "..\\\\evil")
        for files in (steam_fs(LEGACY, acf_text=unsafe)[0], steam_fs(LEGACY, acf_text=ACF.replace(
                "489830", "72850"))[0], {}):
            out = run_preflight(files)
            self.assertEqual((out["status"], out["settings"]), ("BLOCKED", {}))
            self.assertEqual(out["remediation"][0], boot.STEPS["steam"])

    def test_malformed_library_vdf_is_a_verdict(self):
        files = steam_fs('"libraryfolders" { "1" ')[0]
        out = run_preflight(files)
        self.assertEqual((out["status"], out["checks"][0]["status"]), ("BLOCKED", "FAIL"))
        self.assertIn("malformed Steam VDF", out["checks"][0]["detail"])

    def test_unknown_tier_rejected(self):
        with self.assertRaises(ValueError):
            run_preflight({}, tier=1234)

class SteamHardeningTests(unittest.TestCase):
    def test_registry_roots_normalised_and_deduplicated(self):
        reg = {("HKCU", r"Software\Valve\Steam", "SteamPath"): "c:/program files (x86)/steam",
               ("HKLM", r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"):
                   r"C:\Program Files (x86)\Steam",
               ("HKLM", r"SOFTWARE\Valve\Steam", "InstallPath"): r"D:\Steam"}
        roots = boot.steam_roots_from_registry(lambda *k: reg.get(k))
        self.assertEqual(roots, [r"c:\program files (x86)\steam", r"D:\Steam"])
        self.assertEqual(boot.steam_roots_from_registry(lambda *k: None), [])

    def test_state_flags_must_be_fully_installed(self):
        files = steam_fs(LEGACY, acf_text=ACF.replace('"StateFlags" "4"', '"StateFlags" "1026"'))[0]
        out = run_preflight(files)
        self.assertEqual((out["status"], out["settings"]), ("BLOCKED", {}))
        self.assertIn("StateFlags 1026", row(out, "steam")["detail"])

    def test_auto_update_must_be_only_on_launch(self):
        for value, status in (("1", "PASS"), ("0", "FAIL"), ("2", "FAIL")):
            acf_text = ACF.replace('"AutoUpdateBehavior" "1"', f'"AutoUpdateBehavior" "{value}"')
            out = run_preflight(steam_fs(LEGACY, acf_text=acf_text)[0])
            self.assertEqual(row(out, "auto_update")["status"], status, value)
        missing = run_preflight(steam_fs(LEGACY, acf_text=ACF.replace(' "AutoUpdateBehavior" "1"\n', ""))[0])
        self.assertEqual(missing["remediation"], [boot.STEPS["auto_update"]])

    def test_escaped_paths_and_unmounted_library(self):
        files, game = steam_fs(MODERN)
        out = run_preflight(files, mounted=lambda d: d != "D:")
        self.assertEqual(out["status"], "BLOCKED")
        self.assertIn("unmounted drive D:", row(out, "steam")["detail"])
        self.assertEqual(run_preflight(files, mounted=lambda d: True)["settings"]["game_root"], game)
        self.assertEqual(boot.libraries(boot.parse_kv(MODERN))[1][0], "D:\\SteamLibrary")

    def test_controlled_folder_access_and_onedrive(self):
        files = steam_fs(LEGACY)[0]
        for cfa, allowed, status in ((1, False, "FAIL"), (1, True, "PASS"), (2, False, "PASS"),
                                     (0, False, "PASS"), (None, False, "UNVERIFIED")):
            flags = dict(FLAGS, controlled_folder_access=cfa, cfa_apps_allowed=allowed)
            self.assertEqual(row(run_preflight(files, flags=flags), "controlled_folder_access")
                             ["status"], status, (cfa, allowed))
        kfm = dict(FLAGS, documents_path=r"C:\Users\p\OneDrive\Documents")
        out = run_preflight(files, flags=kfm)
        self.assertEqual((out["status"], row(out, "onedrive_kfm")["status"]), ("BLOCKED", "FAIL"))
        mo2 = run_preflight(files, mo2=r"C:\Users\p\OneDrive\MO2", free={"C:": 999, "D:": 500})
        self.assertIn("OneDrive\\MO2", row(mo2, "onedrive_kfm")["detail"])
        self.assertEqual(row(run_preflight(files, flags=dict(FLAGS, documents_path=None)),
                             "onedrive_kfm")["status"], "UNVERIFIED")

    def test_flags_from_elevate_feeds_preflight(self):
        files = steam_fs(LEGACY)[0]
        tail = {"controlled_folder_access": 0, "documents_path": r"C:\Users\p\Documents"}
        before = {c: "COMPLIANT" for c in el.ELEVATED_CHECKS} | {"long_paths": "NEEDS_ACTION", "pagefile": "NEEDS_ACTION"}
        blocked = run_preflight(files, flags=boot.flags_from_elevate(before) | tail)
        self.assertEqual(blocked["status"], "BLOCKED")
        self.assertEqual([c["check"] for c in blocked["checks"] if c["status"] == "FAIL"], ["long_paths", "pagefile"])
        after = {c: "COMPLIANT" for c in el.ELEVATED_CHECKS} | {"long_paths": "SETTLED", "pagefile": "SETTLED"}
        ready = run_preflight(files, flags=boot.flags_from_elevate(after) | tail)
        self.assertEqual((ready["status"], ready["remediation"]), ("READY", []))

class FakeRegistry:
    def __init__(self, value=None, deny=False, sticky=False):
        self.value, self.deny, self.sticky, self.sets = value, deny, sticky, []

    def get(self):
        return self.value

    def set(self, value):
        if self.deny:
            raise PermissionError(5, "Access is denied")
        self.sets.append(value)
        self.value = self.value if self.sticky else value

class IniSeedTests(unittest.TestCase):
    def seed(self, files, hardware=None):
        written = {}
        res = boot.seed_first_launch(library=LIB, ini_dir=INI_DIR, hardware=hardware,
                                     read_text=files.get, is_file=files.__contains__,
                                     write=written.__setitem__, cloud_roots=[],
                                     readonly=lambda p: False, registry=FakeRegistry(),
                                     local_appdata="L", make_dir=lambda p, exist_ok: None)
        return res, written

    def test_verify_install_ok(self):
        fs = game_fs(flags="6")
        self.assertEqual((GAME, None), boot.verify_install(LIB, read_text=fs.get,
                                                            is_file=fs.__contains__))

    def test_stateflags_without_bit4_blocks(self):
        fs = game_fs(flags="1026")
        res, written = self.seed(fs)
        self.assertEqual("BLOCKED_UNINSTALLED", res["verdict"])
        self.assertIn("StateFlags", res["reason"])
        self.assertEqual({}, written)

    def test_wrong_appid_blocks(self):
        res, _ = self.seed(game_fs(appid="72850"))
        self.assertIn("appid", res["reason"])

    def test_unsafe_installdir_blocks(self):
        for folder in ("..", "a\\\\b", "C:x", " "):
            res, _ = self.seed(game_fs(folder=folder))
            self.assertEqual("BLOCKED_UNINSTALLED", res["verdict"], folder)

    def test_missing_exe_and_malformed_acf_block(self):
        fs = game_fs()
        del fs[J(GAME, "SkyrimSE.exe")]
        self.assertIn("SkyrimSE.exe", self.seed(fs)[0]["reason"])
        fs = game_fs()
        fs[ACF_PATH] = '"AppState"\n{\n "appid" "489830"\n'
        self.assertIn("unreadable", self.seed(fs)[0]["reason"])

    def test_missing_default_ini_blocks(self):
        fs = game_fs()
        del fs[J(GAME, "Skyrim_Default.ini")]
        res, written = self.seed(fs)
        self.assertEqual(("BLOCKED_UNINSTALLED", {}), (res["verdict"], written))

    def test_seeds_both_with_resolution_and_subtitles(self):
        res, written = self.seed(game_fs(), {"width": 2560, "height": 1440})
        self.assertEqual(("SEEDED", "2560x1440"), (res["verdict"], res["resolution"]))
        sky = written[J(INI_DIR, "Skyrim.ini")]
        prefs = written[J(INI_DIR, "SkyrimPrefs.ini")]
        self.assertIn("sLanguage=ENGLISH\r\n", sky)
        self.assertNotIn("GERMAN", sky)
        self.assertNotIn("\ufeff", sky)
        self.assertIn("uGridsToLoad=5", sky)
        for line in ("iSize W=2560", "iSize H=1440", "bDialogueSubtitles=1",
                     "bGeneralSubtitles=1", "bBorderless=1"):
            self.assertIn(line + "\r\n", prefs)

    def test_already_present_reads_nothing(self):
        fs = {J(INI_DIR, "Skyrim.ini"): "x", J(INI_DIR, "SkyrimPrefs.ini"): "y"}
        res, written = self.seed(fs)
        self.assertEqual(("ALREADY_PRESENT", {}), (res["verdict"], written))

    def test_only_missing_file_is_seeded(self):
        fs = {**game_fs(), J(INI_DIR, "Skyrim.ini"): "owner"}
        res, written = self.seed(fs)
        self.assertEqual(["SkyrimPrefs.ini"], res["seeded"])
        self.assertEqual([J(INI_DIR, "SkyrimPrefs.ini")], list(written))

    def test_prefs_source_from_game_preset(self):
        fs = {**game_fs(), J(GAME, "Skyrim", "SkyrimPrefs.ini"): "[Display]\nfGamma=1.2\n"}
        _, written = self.seed(fs)
        self.assertIn("fGamma=1.2", written[J(INI_DIR, "SkyrimPrefs.ini")])

    def test_resolution_defaults(self):
        for hw in (None, {}, {"width": "x", "height": 1}, {"width": 100, "height": 100},
                   {"width": 3840}):
            self.assertEqual((1920, 1080), boot.resolution(hw), hw)
        self.assertEqual((3440, 1440), boot.resolution({"width": "3440", "height": 1440}))

    def test_set_ini_replace_insert_append(self):
        text = "[general]\nSLANGUAGE=GERMAN\n\n[Display]\nfGamma=1\n"
        out = boot.set_ini(text, "General", "sLanguage", "ENGLISH")
        self.assertEqual(1, out.count("sLanguage"))
        self.assertIn("sLanguage=ENGLISH", out)
        out = boot.set_ini(out, "Display", "iSize W", "800")
        self.assertLess(out.index("fGamma"), out.index("iSize W"))
        out = boot.set_ini(out, "Interface", "bGeneralSubtitles", "1")
        self.assertTrue(out.endswith("[Interface]\r\nbGeneralSubtitles=1\r\n"))
        self.assertTrue(boot.set_ini("", "A", "b", "1").startswith("[A]"))

    def test_write_atomic_real_file(self):
        with tmpdir() as d:
            path = os.path.join(d, "sub", "Skyrim.ini")
            boot.write_atomic(path, "[A]\r\nb=1\r\n")
            with open(path, "rb") as f:
                self.assertEqual(b"[A]\r\nb=1\r\n", f.read())
            self.assertEqual(["Skyrim.ini"], os.listdir(os.path.dirname(path)))

class IniHardeningTests(unittest.TestCase):
    def seed(self, files, **kw):
        written, made = {}, []
        args = {"library": LIB, "ini_dir": INI_DIR, "read_text": files.get,
                "is_file": files.__contains__, "write": written.__setitem__,
                "cloud_roots": [], "readonly": lambda p: False, "registry": FakeRegistry(),
                "local_appdata": r"C:\Users\o\AppData\Local",
                "make_dir": lambda p, exist_ok: made.append(p)}
        return boot.seed_first_launch(**{**args, **kw}), written, made

    def test_seeds_documents_and_mo2_profile(self):
        fs = {**game_fs(), J(PROFILE, "settings.ini"): "[General]\nLocalSettings=true\n"}
        res, written, made = self.seed(fs, profile_dir=PROFILE)
        self.assertEqual(["Skyrim.ini", "SkyrimPrefs.ini", "profile/Skyrim.ini",
                          "profile/SkyrimPrefs.ini"], res["seeded"])
        self.assertIn("sLanguage=ENGLISH\r\n", written[J(PROFILE, "Skyrim.ini")])
        self.assertEqual(written[J(INI_DIR, "Skyrim.ini")], written[J(PROFILE, "Skyrim.ini")])
        self.assertTrue(res["local_settings"])
        self.assertEqual([J(r"C:\Users\o\AppData\Local", "Skyrim Special Edition")], made)
        fs[J(PROFILE, "settings.ini")] = "[General]\nLocalSettings=false\n"
        self.assertFalse(self.seed(fs, profile_dir=PROFILE)[0]["local_settings"])

    def test_profile_only_missing_is_seeded(self):
        fs = {**game_fs(), J(INI_DIR, "Skyrim.ini"): "a", J(INI_DIR, "SkyrimPrefs.ini"): "b",
              J(PROFILE, "SkyrimPrefs.ini"): "c"}
        res, written, _ = self.seed(fs, profile_dir=PROFILE)
        self.assertEqual((["profile/Skyrim.ini"], [J(PROFILE, "Skyrim.ini")]),
                         (res["seeded"], list(written)))

    def test_onedrive_kfm_blocks_before_any_read(self):
        reads = []
        fs = game_fs()
        cloud = r"C:\Users\o\OneDrive"
        kfm = J(cloud, "Documents", "My Games", "Skyrim Special Edition")
        for ini_dir, profile in ((kfm, None), (INI_DIR, J(cloud, "MO2", "profiles", "P"))):
            res, written, _ = self.seed(fs, ini_dir=ini_dir, profile_dir=profile,
                                        cloud_roots=[cloud.upper()],
                                        read_text=lambda p: reads.append(p))
            self.assertEqual(("BLOCKED_ONEDRIVE", {}), (res["verdict"], written))
        self.assertEqual([], reads)
        self.assertEqual("SEEDED", self.seed(fs, cloud_roots=[r"C:\Users\o\OneDriveX"])[0][
            "verdict"])
        self.assertEqual(["C:/od"], boot.onedrive_roots({"OneDrive": "C:/od", "TEMP": "x"}))

    def test_read_only_ini_blocks(self):
        fs = {**game_fs(), J(INI_DIR, "Skyrim.ini"): "owner"}
        res, written, _ = self.seed(fs, readonly=lambda p: p.endswith("Skyrim.ini"))
        self.assertEqual(("BLOCKED_READ_ONLY_INI", {}), (res["verdict"], written))
        self.assertIn("Skyrim.ini", res["reason"])

    def test_registry_seed_verify_and_elevation(self):
        env = lambda reg, appdata="L": boot.seed_environment(  # noqa: E731
            GAME, registry=reg, local_appdata=appdata, make_dir=lambda p, exist_ok: None)
        reg = FakeRegistry()
        self.assertEqual({"registry": "SEEDED", "appdata": "ENSURED"}, env(reg))
        self.assertEqual([GAME + "\\"], reg.sets)
        same = FakeRegistry(GAME.upper())
        self.assertEqual("PRESENT", env(same)["registry"])
        self.assertEqual([], same.sets)
        self.assertEqual("ELEVATION_REQUIRED", env(FakeRegistry("x", deny=True))["registry"])
        self.assertEqual("VERIFY_FAILED", env(FakeRegistry("x", sticky=True))["registry"])
        self.assertEqual("LOCALAPPDATA_UNSET", env(FakeRegistry(GAME), "")["appdata"])
        res = self.seed(game_fs(), registry=FakeRegistry(deny=True))[0]
        self.assertEqual(("SEEDED", "ELEVATION_REQUIRED"), (res["verdict"], res["registry"]))

    def test_real_readonly_flag(self):
        with tmpdir() as d:
            path = os.path.join(d, "Skyrim.ini")
            self.assertFalse(boot.is_readonly(path))
            with open(path, "w", encoding="utf-8") as f:
                f.write("x")
            os.chmod(path, 0o444)
            try:
                self.assertTrue(boot.is_readonly(path))
            finally:
                os.chmod(path, 0o666)
            self.assertFalse(boot.is_readonly(path))

LOG_OK = ("[12:00:00.001] [4242 ] [I] CommunityShaders v1-9-1-0\n"
          "[12:00:05.000] [4242 ] [I] Saved disk cache info (plugin version: 1-9-1-0)\n"
          "[12:00:06.000] [4242 ] [I] NativeMenu: System menu hooks installed\n")
KEYS = {"cs_version": "1.9.1.0", "gpu_driver": "581.57", "preset_digest": "ab" * 32}

class FakeGame:
    def __init__(self, logs, alive=True, busy=0):
        self.logs, self.t, self.closed, self.launched, self.is_alive = logs, 0.0, 0, 0, alive
        self.busy, self.busy_polls = busy, 0

    def run(self, receipt, keys=KEYS, timeout=10.0):
        return lg.run_prewarm(keys, receipt_path=receipt, launch_menu=self.launch,
                              read_log=self.read, close_game=self.close,
                              writers=self.writers,
                              clock=lambda: self.t, sleep=self.sleep, timeout_s=timeout,
                              alive=lambda: self.is_alive)

    def launch(self):
        self.launched += 1

    def writers(self):
        self.busy_polls += 1
        return ["ShaderCache/a.bin"] if self.busy_polls <= self.busy else []

    def read(self):
        return self.logs[min(int(self.t), len(self.logs) - 1)]

    def sleep(self, s):
        self.t += s

    def close(self):
        self.closed += 1

class ShaderPrewarmTests(unittest.TestCase):
    def setUp(self):
        self.dir = tmpdir()
        self.receipt = os.path.join(self.dir.name, lg.RECEIPT_NAME)

    def tearDown(self):
        self.dir.cleanup()

    def test_key_deterministic_and_sensitive(self):
        k = lg.prewarm_key(**KEYS)
        self.assertEqual(k, lg.prewarm_key(**KEYS))
        self.assertRegex(k, "^[0-9a-f]{64}$")
        self.assertNotEqual(k, lg.prewarm_key(**{**KEYS, "gpu_driver": "581.58"}))
        with self.assertRaises(ValueError):
            lg.prewarm_key("1.9.1.0", "", "x")

    def test_parse_log_markers(self):
        info = lg.parse_log(LOG_OK)
        self.assertEqual(("1-9-1-0", True, True, []),
                         (info["version"], info["saved"], info["menu"], info["errors"]))

    def test_error_rules(self):
        bad = ["[x] [1] [E] boom", "[x] [1] [C] crit",
               "[x] [1] [W] Shader compilation failed for Lighting"]
        for line in bad:
            self.assertEqual(1, len(lg.parse_log(line)["errors"]), line)
        fine = "[x] [1] [I] Shader compile error count 0\n[x] [1] [W] slow cache"
        self.assertEqual([], lg.parse_log(fine)["errors"])

    def test_pass_waits_for_both_markers_then_closes(self):
        game = FakeGame(["", LOG_OK.split("\n")[0], LOG_OK[:LOG_OK.rfind("[12:00:06")], LOG_OK])
        res = game.run(self.receipt)
        self.assertEqual("PASS", res["status"])
        self.assertEqual((1, 1, 3.0), (game.launched, game.closed, game.t))
        with open(self.receipt, encoding="utf-8") as f:
            rec = json.load(f)
        self.assertEqual((lg.SCHEMA, "PASS", res["key"], "1-9-1-0"),
                         (rec["schema"], rec["status"], rec["key"], rec["cs_log_version"]))

    def test_skip_when_key_current_and_pass(self):
        FakeGame([LOG_OK]).run(self.receipt)
        game = FakeGame([LOG_OK])
        self.assertEqual("SKIPPED_CURRENT", game.run(self.receipt)["status"])
        self.assertEqual((0, 0), (game.launched, game.closed))

    def test_rerun_when_key_changes(self):
        FakeGame([LOG_OK]).run(self.receipt)
        game = FakeGame([LOG_OK])
        self.assertEqual("PASS", game.run(self.receipt, {**KEYS, "cs_version": "1.9.2"})[
            "status"])
        self.assertEqual(1, game.launched)

    def test_rerun_after_prior_failure(self):
        FakeGame([""]).run(self.receipt, timeout=2)
        game = FakeGame([LOG_OK])
        self.assertEqual("PASS", game.run(self.receipt)["status"])

    def test_cs_error_fails_closed(self):
        game = FakeGame([LOG_OK + "[x] [1] [E] Failed to load shader cache\n"])
        res = game.run(self.receipt)
        self.assertEqual(("FAIL_CS_ERROR", 1), (res["status"], game.closed))

    def test_timeout(self):
        game = FakeGame([LOG_OK.split("\n")[0]])
        res = game.run(self.receipt, timeout=5)
        self.assertEqual(("TIMEOUT", 1), (res["status"], game.closed))
        self.assertGreaterEqual(game.t, 5)

    def test_process_exit(self):
        res = FakeGame([""], alive=False).run(self.receipt)
        self.assertEqual("PROCESS_EXIT", res["status"])

    def test_close_called_when_launch_raises(self):
        game = FakeGame([LOG_OK])
        def boom():
            raise OSError("no exe")
        game.launch = boom
        with self.assertRaises(OSError):
            game.run(self.receipt)
        self.assertEqual(1, game.closed)
        self.assertFalse(os.path.exists(self.receipt))

    def test_corrupt_receipt_ignored(self):
        with open(self.receipt, "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertEqual("PASS", FakeGame([LOG_OK]).run(self.receipt)["status"])

class ShaderCacheHandleTests(unittest.TestCase):
    def setUp(self):
        self.dir = tmpdir()
        self.receipt = os.path.join(self.dir.name, lg.RECEIPT_NAME)

    def tearDown(self):
        self.dir.cleanup()

    def test_markers_wait_for_open_cache_writers(self):
        game = FakeGame([LOG_OK], busy=2)
        self.assertEqual("PASS", game.run(self.receipt)["status"])
        self.assertEqual((3, 2.0, 1), (game.busy_polls, game.t, game.closed))

    def test_writers_never_released_times_out(self):
        game = FakeGame([LOG_OK], busy=10**6)
        self.assertEqual("TIMEOUT", game.run(self.receipt, timeout=4)["status"])
        with open(self.receipt, encoding="utf-8") as f:
            self.assertEqual(["ShaderCache/a.bin"], json.load(f)["open_cache_writers"])

    def test_writers_not_polled_before_markers(self):
        game = FakeGame([""], busy=10**6)
        game.run(self.receipt, timeout=3)
        self.assertEqual(0, game.busy_polls)

    def test_real_cache_writers(self):
        with tmpdir() as d:
            path = os.path.join(d, "sub", "a.bin")
            os.makedirs(os.path.dirname(path))
            with open(path, "wb") as held:
                held.write(b"x")
                busy = lg.cache_writers(d)
            self.assertEqual([path] if os.name == "nt" else [], busy)
            self.assertEqual([], lg.cache_writers(d))
            self.assertEqual([], lg.cache_writers(os.path.join(d, "missing")))

class FakeResp:
    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, n):
        return self.data[:n]

class FakeOpener:
    def __init__(self, data=b"payload"):
        self.data, self.calls = data, []

    def open(self, req, timeout):
        self.calls.append((req.full_url, timeout))
        return FakeResp(self.data)

HOSTS = ("github.com", "objects.githubusercontent.com")
PIN = hashlib.sha256(b"payload").hexdigest()

class NetGatewayTests(unittest.TestCase):
    def refused(self, code, fn, *a, **kw):
        with self.assertRaises(net.NetRefused) as cm:
            fn(*a, **kw)
        self.assertEqual(code, cm.exception.code)

    def test_check_url_allowlist(self):
        self.assertEqual("github.com", net.check_url("https://github.com/a/b", HOSTS).hostname)
        self.assertEqual(443, net.check_url("https://GitHub.com:443/x", HOSTS).port)
        for url, code in (("https://user:pw@github.com/x", "USERINFO_REFUSED"),
                          ("https://github.com@evil.example/x", "USERINFO_REFUSED"),
                          ("http://github.com/x", "HTTPS_REQUIRED"),
                          ("ftp://github.com/x", "HTTPS_REQUIRED"),
                          ("https://140.82.112.3/x", "RAW_IP_REFUSED"),
                          ("https://[::1]/x", "RAW_IP_REFUSED"),
                          ("https://evil.github.com/x", "HOST_NOT_ALLOWED"),
                          ("https://github.com./x", "HOST_NOT_ALLOWED"),
                          ("https://github.com.evil.example/x", "HOST_NOT_ALLOWED"),
                          ("https://github.com:8443/x", "PORT_REFUSED"),
                          ("https://github.com:99999/x", "URL_MALFORMED"),
                          ("https://[::1/x", "URL_MALFORMED")):
            self.refused(code, net.check_url, url, HOSTS)

    def test_loopback_only(self):
        self.assertEqual(8188, net.check_url("http://127.0.0.1:8188/q", (), loopback=True).port)
        self.assertEqual("::1", net.check_url("http://[::1]:5000/", (), loopback=True).hostname)
        for url in ("http://localhost:8188/q", "https://127.0.0.1:8188/q",
                    "http://127.0.0.1/q", "http://10.0.0.1:80/", "http://u@127.0.0.1:1/"):
            with self.assertRaises(net.NetRefused, msg=url):
                net.check_url(url, (), loopback=True)
        op = FakeOpener(b"{}")
        self.assertEqual(b"{}", net.loopback_get("http://127.0.0.1:8188/queue", opener=op))
        self.refused("LOOPBACK_ONLY", net.loopback_get, "http://evil.example:80/", opener=op)
        self.assertEqual(1, len(op.calls))

    def test_unpinned_artifact_blocked_before_any_open(self):
        op = FakeOpener()
        for pin in (None, "", "abc", "g" * 64, "a" * 63, "a" * 65, 7, b"a" * 64):
            self.refused("UNPINNED_ARTIFACT_BLOCKED", net.fetch, "https://github.com/x",
                         sha256=pin, hosts=HOSTS, opener=op)
        self.refused("HOST_NOT_ALLOWED", net.fetch, "https://evil.example/x", sha256=PIN,
                     hosts=HOSTS, opener=op)
        self.assertEqual([], op.calls)

    def test_fetch_verifies_body_and_size(self):
        op = FakeOpener()
        self.assertEqual(b"payload", net.fetch("https://github.com/x", sha256=PIN.upper(),
                                               hosts=HOSTS, opener=op))
        self.refused("HASH_MISMATCH", net.fetch, "https://github.com/x", sha256="0" * 64,
                     hosts=HOSTS, opener=op)
        self.refused("RESPONSE_TOO_LARGE", net.fetch, "https://github.com/x", sha256=PIN,
                     hosts=HOSTS, opener=op, max_bytes=3)

    def test_redirects_revalidated_and_auth_stripped(self):
        h = net.Redirects(HOSTS)
        req = urllib.request.Request("https://github.com/a", headers={"Authorization": "t"})
        req.add_unredirected_header("Apikey", "k")
        new = h.redirect_request(req, None, 302, "Found", {},
                                 "https://objects.githubusercontent.com/b")
        self.assertNotIn("Authorization", new.headers)
        self.assertNotIn("Apikey", new.unredirected_hdrs)
        same = h.redirect_request(req, None, 302, "Found", {}, "https://github.com/c")
        self.assertEqual("t", same.headers["Authorization"])
        for url, code in (("https://evil.example/x", "HOST_NOT_ALLOWED"),
                          ("http://github.com/x", "HTTPS_REQUIRED")):
            self.refused(code, h.redirect_request, req, None, 302, "Found", {}, url)
        self.refused("REDIRECT_REFUSED", net.Redirects(HOSTS, 0).redirect_request, req, None,
                     302, "Found", {}, "https://github.com/c")

    def test_opener_ignores_system_proxies(self):
        old = os.environ.get("HTTPS_PROXY")
        os.environ["HTTPS_PROXY"] = "http://proxy.example:3128"
        try:
            op, default = net.build_opener(HOSTS), urllib.request.build_opener()
        finally:
            os.environ.pop("HTTPS_PROXY") if old is None else os.environ.update(HTTPS_PROXY=old)
        proxied = lambda o: [h.proxies for h in o.handlers  # noqa: E731
                             if isinstance(h, urllib.request.ProxyHandler)]
        self.assertEqual([], proxied(op))
        self.assertIn("proxy.example", str(proxied(default)))
        self.assertEqual(1, len([h for h in op.handlers if isinstance(h, net.Redirects)]))
