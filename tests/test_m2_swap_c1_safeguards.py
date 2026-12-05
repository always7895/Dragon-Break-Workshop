"""M2-W2 offline suite: swap journal, C1 sidecar, cold BodySlide validation, OneDrive guard, English IME, crash triage, native verdict."""
import builtins
import ctypes
import json
import os
import shutil
import struct
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1] / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import modops_loggates as S2  # noqa: E402
import modops_stability as S1  # noqa: E402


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
            self.assertTrue(S2.is_cloud_tag(tag), hex(tag))
        for tag in (0x9000001B, 0xA000001A, 0xA0000003, 0x80000017, 0):
            self.assertFalse(S2.is_cloud_tag(tag), hex(tag))

    def test_ancestor_cloud_reparse_fails_closed(self):
        root = os.path.abspath("Z:/Users/me/OneDriveBiz/Games/MO2")
        anc = os.path.normcase(os.path.abspath("Z:/Users/me/OneDriveBiz"))
        res = S2.guard_onedrive_runtime_paths([root], probe=self.probe_with({anc: (0x10 | 0x400, 0x9000601A)}), env={})
        self.assertEqual((res["status"], res["code"]), ("FAIL", "ONEDRIVE_MUTABLE_ROOT"))
        self.assertEqual(os.path.normcase(res["hits"][0]["ancestor"]), anc)
        self.assertIn("0x9000601a", res["hits"][0]["reason"])

    def test_recall_on_access_and_env_root_and_probe_error(self):
        a, b = os.path.abspath("Z:/data/a"), os.path.abspath("Z:/od/b")
        res = S2.guard_onedrive_runtime_paths([a], probe=self.probe_with({os.path.normcase(a): (0x00400000, 0)}), env={})
        self.assertEqual(res["status"], "FAIL")
        res = S2.guard_onedrive_runtime_paths([b], probe=lambda p: None, env={"OneDriveConsumer": "Z:/od"})
        self.assertEqual(res["hits"][0]["reason"], "ONEDRIVE_ENV_ROOT")
        self.assertEqual(S2.guard_onedrive_runtime_paths([os.path.abspath("Z:/odx")], probe=lambda p: None,
                                                         env={"OneDrive": "Z:/od"})["status"], "PASS")

        def denied(p):
            raise PermissionError(5, "denied")
        self.assertTrue(S2.guard_onedrive_runtime_paths([a], probe=denied, env={})["hits"][0]["reason"].startswith("PROBE_FAILED"))
        self.assertEqual(S2.guard_onedrive_runtime_paths([None], probe=denied, env={})["hits"][0]["reason"], "UNRESOLVED_ROOT")

    def test_plain_junction_and_clean_tree_pass(self):
        a = os.path.abspath("Z:/Games/MO2")
        res = S2.guard_onedrive_runtime_paths([a], probe=self.probe_with({os.path.normcase(a): (0x410, 0xA0000003)}), env={})
        self.assertEqual(res, {"status": "PASS", "code": None, "hits": []})

    def test_context_roots_are_exact(self):
        ctx = SimpleNamespace(mo2="m", ini="i", profile_dir="p", downloads="d", backup="b", project="ignored", saves_dir="x")
        self.assertEqual(S2.context_roots(ctx, "ROOT", ["s1", "s2"]), ["ROOT", "m", "i", "p", "d", "b", "s1", "s2"])
        self.assertIn(None, S2.context_roots(SimpleNamespace(mo2="m"), "ROOT", []))

    @unittest.skipUnless(sys.platform == "win32", "FindFirstFileW")
    def test_real_probe_on_windows(self):
        d = Path(tempfile.mkdtemp(prefix="dbw-m2w2-"))
        self.addCleanup(shutil.rmtree, d, True)
        attrs, tag = S2._win_probe(d)
        self.assertTrue(attrs & 0x10)
        self.assertFalse(S2.is_cloud_tag(tag))
        self.assertIsNone(S2._win_probe(d / "missing"))
        self.assertEqual(S2.guard_onedrive_runtime_paths([d], env={})["status"], "PASS")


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
        return S2.EnglishInputSession(api=api, sleep=sleep, clock=lambda: t["now"])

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
        src = Path(S2.__file__).read_text(encoding="utf-8")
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
        p = S2.parse_crashlogger_log(log(extra="\t[ 5] 0x7FFA00000000 BadMod.dll+00ABCDE", plugin="BadMod.esp"))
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
        self.assertTrue(S2.parse_crashlogger_log(d / "crash.log")["device_removed"])

    def test_core_hook_stack_is_transparent(self):
        culprit = S2.resolve_culprit(S2.parse_crashlogger_log(log()), owner)
        self.assertEqual((culprit["mod"], culprit["reason"]), ("unknown", "ONLY_CORE_HOOK_FRAMES"))
        for name in ("EngineFixes.dll", "po3_Tweaks.dll", "CommunityShaders.dll", "CrashLogger.dll", "usvfs_x64.dll"):
            self.assertIn(name.lower(), S2.CORE_HOOK_DLLS)

    def test_no_four_char_prefix_matching(self):
        extra = "\t[ 5] 0x7FFA00000000 po3_PapyrusExtender.dll+0000100"
        culprit = S2.resolve_culprit(S2.parse_crashlogger_log(log(extra=extra)), owner)
        self.assertEqual((culprit["mod"], culprit["reason"], culprit["module"]), ("unknown", "UNCORROBORATED", "po3_papyrusextender.dll"))
        fault = S2.resolve_culprit(S2.parse_crashlogger_log(log(fault="po3_PapyrusExtender.dll+0000100")), owner)
        self.assertEqual((fault["mod"], fault["evidence"]), ("Papyrus Extender", ["EXCEPTION_MODULE"]))

    def test_registers_corroborate_stack_culprit(self):
        extra = "\t[ 5] 0x7FFA00000000 BadMod.dll+00ABCDE"
        culprit = S2.resolve_culprit(S2.parse_crashlogger_log(log(extra=extra, plugin="BadMod.esp")), owner)
        self.assertEqual(culprit["mod"], "Bad Mod")
        self.assertEqual(len(culprit["evidence"]), 2)

    def test_quarantine_then_repeat_halts(self):
        history, quarantined = [], []
        kw = {"owner_of": owner, "quarantine": lambda m: quarantined.append(m) or "disabled"}
        first = S2.parse_crashlogger_log(log(fault="BadMod.dll+00ABCDE"))
        self.assertEqual(S2.triage_crash_and_quarantine(first, history, **kw)["status"], "QUARANTINED")
        again = S2.parse_crashlogger_log(log(fault="badmod.DLL+abcde"))
        res = S2.triage_crash_and_quarantine(again, history, **kw)
        self.assertEqual(res["status"], "REPEAT_ROOT_CAUSE_HALT")
        self.assertEqual(quarantined, ["Bad Mod"])

    def test_unknown_culprit_never_quarantines_and_retries_are_bounded(self):
        history, quarantined = [], []
        kw = {"owner_of": owner, "quarantine": quarantined.append}
        self.assertEqual(S2.triage_crash_and_quarantine(S2.parse_crashlogger_log(log()), history, **kw)["status"], "NO_CORROBORATED_CULPRIT")
        self.assertEqual(S2.triage_crash_and_quarantine(S2.parse_crashlogger_log(log()), history, **kw)["status"], "REPEAT_ROOT_CAUSE_HALT")
        p2 = S2.parse_crashlogger_log(log(fault="BadMod.dll+0000001"))
        self.assertEqual(S2.triage_crash_and_quarantine(p2, history, **kw)["status"], "QUARANTINED")
        p3 = S2.parse_crashlogger_log(log(fault="BadMod.dll+0000002"))
        self.assertEqual(S2.triage_crash_and_quarantine(p3, history, **kw)["status"], "QUARANTINE_RETRIES_EXHAUSTED")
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
        ui = mock.patch.object(S2, "_ui_no_backend_ok", return_value=True)
        self.ui_ok = ui.start()
        self.addCleanup(ui.stop)

    def verdict(self, res=None, listing=None, ui=None, **kw):
        return S2.deterministic_native_verdict(res or good_res(), listing or good_listing(), native_ui=ui or good_ui(), **kw)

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
        self.assertIsNone(S2.deterministic_native_verdict(good_res(), good_listing()))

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
        self.assertFalse(hasattr(S2, "deterministic_vision_fallback"))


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
        res = S2.guard_onedrive_runtime_paths([games, os.path.abspath("Z:/Games/MO2")], env={"OneDrive": self.CLOUD},
                                              documents=lambda: docs, **kw)
        self.assertEqual([h["reason"] for h in res["hits"]], ["ONEDRIVE_KFM_DOCUMENTS"])
        local = os.path.abspath("Z:/Users/me/Documents")
        res = S2.guard_onedrive_runtime_paths([os.path.join(local, "My Games")], env={"OneDrive": self.CLOUD},
                                              documents=lambda: local, **kw)
        self.assertEqual(res["status"], "PASS")
        tagged = {os.path.normcase(self.CLOUD): (0x410, 0x9000001A)}
        res = S2.guard_onedrive_runtime_paths([games], env={}, documents=lambda: docs, resolve=lambda p: None,
                                              probe=lambda p: tagged.get(os.path.normcase(str(p))))
        self.assertEqual(res["hits"][0]["reason"], "ONEDRIVE_KFM_DOCUMENTS")

    def test_junction_is_resolved_before_the_walk(self):
        link, target = os.path.abspath("Z:/Games/MO2"), os.path.join(self.CLOUD, "MO2")
        resolve = lambda p: target if os.path.normcase(str(p)) == os.path.normcase(link) else None  # noqa: E731
        res = S2.guard_onedrive_runtime_paths([os.path.join(link, "profiles")], probe=lambda p: None,
                                              env={"OneDrive": self.CLOUD}, resolve=resolve, documents=lambda: None)
        self.assertEqual(res["hits"][0]["reason"], "ONEDRIVE_ENV_ROOT")
        self.assertEqual(os.path.normcase(res["hits"][0]["resolved"]), os.path.normcase(os.path.join(target, "profiles")))
        tagged = {os.path.normcase(self.CLOUD): (0x410, 0x9000101A)}
        probe = lambda p: tagged.get(os.path.normcase(str(p)))  # noqa: E731
        res = S2.guard_onedrive_runtime_paths([link], probe=probe, env={}, resolve=resolve, documents=lambda: None)
        self.assertTrue(res["hits"][0]["reason"].startswith("CLOUD_REPARSE"))
        plain = S2.guard_onedrive_runtime_paths([link], probe=probe, env={}, resolve=lambda p: None, documents=lambda: None)
        self.assertEqual(plain["status"], "PASS")

    @unittest.skipUnless(sys.platform == "win32", "CreateJunction + known_documents")
    def test_real_final_path_and_known_documents(self):
        d = Path(tempfile.mkdtemp(prefix="dbw-m2w2-"))
        self.addCleanup(shutil.rmtree, d, True)
        (d / "target").mkdir()
        import _winapi
        _winapi.CreateJunction(str(d / "target"), str(d / "link"))
        self.assertEqual(os.path.normcase(S2.final_path(d / "link")), os.path.normcase(S2.final_path(d / "target")))
        self.assertIsNone(S2.final_path(d / "missing"))
        self.assertEqual(S2._resolved(d / "link" / "no" / "such", S2.final_path), Path(S2.final_path(d / "target")) / "no" / "such")
        docs = S2.known_documents()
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
        src = Path(S2.__file__).read_text(encoding="utf-8")
        self.assertIn("SendMessageTimeoutW(hwnd, msg, wp, lp, SMTO_ABORTIFHUNG, SEND_TIMEOUT_MS", src)
        self.assertNotRegex(src, r"PostMessageW|SendMessageW\b")
        self.assertEqual((S2.SMTO_ABORTIFHUNG, S2.SEND_TIMEOUT_MS), (2, 500))


def own(name):
    return {"badmod.dll": "Bad Mod", "badmodhelper.dll": "Bad Mod"}.get(name.lower())


class TriageHardeningTests(unittest.TestCase):
    def test_other_top_n_frame_corroborates(self):
        extra = "\t[ 5] 0x1 BadMod.dll+00ABCDE\n\t[ 6] 0x2 BadModHelper.dll+0000010"
        culprit = S2.resolve_culprit(S2.parse_crashlogger_log(log(extra=extra)), own)
        self.assertEqual((culprit["mod"], culprit["evidence"]), ("Bad Mod", ["STACK_FRAME:badmodhelper.dll"]))
        same = "\t[ 5] 0x1 BadMod.dll+00ABCDE\n\t[ 6] 0x2 BadMod.dll+0000010"
        self.assertEqual(S2.resolve_culprit(S2.parse_crashlogger_log(log(extra=same)), own)["reason"], "UNCORROBORATED")
        far = "\n".join(["\t[ 5] 0x1 BadMod.dll+00ABCDE"] + [f"\t[{i}] 0x3 Other{i}.dll+0000001" for i in range(6, 10)]
                        + ["\t[10] 0x4 BadModHelper.dll+0000010"])
        self.assertEqual(S2.resolve_culprit(S2.parse_crashlogger_log(log(extra=far)), own)["reason"], "UNCORROBORATED")

    def test_repeat_key_is_normalised(self):
        parse = lambda **kw: S2.parse_crashlogger_log(log(**kw))  # noqa: E731
        p = parse(fault="BadMod.dll+00ABCDE", extra="\t[ 5] 0x1 Foo.dll+0000010")
        self.assertEqual(S2.root_cause_key(p), ("badmod.dll", "ABCDE", "EXCEPTION_ACCESS_VIOLATION", "foo.dll+10"))
        q = parse(fault="BADMOD.DLL+abcde", extra="\t[ 5] 0x2 FOO.dll+10")
        self.assertEqual(S2.root_cause_hash(p), S2.root_cause_hash(q))
        other_frame = parse(fault="BadMod.dll+00ABCDE", extra="\t[ 5] 0x1 Bar.dll+0000010")
        other_code = S2.parse_crashlogger_log(log(fault="BadMod.dll+00ABCDE", extra="\t[ 5] 0x1 Foo.dll+0000010")
                                              .replace("EXCEPTION_ACCESS_VIOLATION", "EXCEPTION_STACK_OVERFLOW"))
        other_rva = parse(fault="BadMod.dll+00ABCDF", extra="\t[ 5] 0x1 Foo.dll+0000010")
        hashes = {S2.root_cause_hash(x) for x in (p, other_frame, other_code, other_rva)}
        self.assertEqual(len(hashes), 4)
        self.assertEqual(S2.root_cause_key(parse())[3], "")


if __name__ == "__main__":
    unittest.main()
