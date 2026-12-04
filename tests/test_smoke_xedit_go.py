"""TEMP-only controller tests: xEdit execution is mocked at its boundary."""
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest import mock
from fixture import FakeMO2, modops
import modops_xedit as xedit
def plugin_bytes(*masters):
    body = b"".join(b"MAST" + (len(d := n.encode("cp1252") + b"\0")).to_bytes(2, "little") + d for n in masters)
    return b"TES4" + len(body).to_bytes(4, "little") + bytes(16) + body
def check_result(plugin, status="PASS", details=(), marker=True, returncode=0):
    return {"plugin": plugin, "status": status, "returncode": returncode, "process_status": "SUCCESS" if returncode == 0 else "FAILED", "check": {"status": status, "scope": "target", "plugin": plugin, "errors": 0 if status == "PASS" else 1, "records": 12, "marker_found": marker, "details": list(details)}}
class XeditControllerSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        self.configure()
        self.profile([], [])
        for name in ("run_mo2_generator", "download_verified"):
            pt = mock.patch.object(modops, name, side_effect=AssertionError(name))
            pt.start()
            self.addCleanup(pt.stop)
    def configure(self, enabled=True):
        modops.write_json(self.ctx.catalogue, {"schema": "modops.modlist-catalog.v1", "entries": [], "xedit": {**xedit.PIN, "enabled": enabled}})
    def put_plugin(self, provider, name, *masters):
        p = self.mo2 / "mods" / provider / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(plugin_bytes(*masters))
        return p
    def profile(self, providers, plugins):
        (self.ctx.profile_dir / "modlist.txt").write_text("".join(f"+{n}\n" for n in providers), encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("".join(f"*{n}\n" for n in plugins), encoding="utf-8")
        (self.ctx.profile_dir / "loadorder.txt").write_text("".join(f"{n}\n" for n in plugins), encoding="utf-8")
    def active(self):
        return {l[1:].casefold() for l in (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8-sig").splitlines() if l.startswith("*")}
    def run_checks(self, side_effect=None):
        paths = {r["plugin"].casefold(): r["path"] for r in xedit.generated_targets(self.ctx)}
        def checked(ctx, name):
            res = side_effect(ctx, name)
            dig = modops.sha256(paths[name.casefold()])
            return {**res, "input_sha256": dig, "output_sha256": dig}
        with mock.patch.object(xedit, "generated_targets", wraps=xedit.generated_targets) as targets,  mock.patch.object(xedit, "check_generated_plugin", side_effect=checked) as check:
            result = modops.run_xedit_checks(self.ctx)
        self.assertEqual(result, json.loads((self.ctx.profile_dir / "modops-xedit-check.json").read_text(encoding="utf-8-sig")))
        return result, targets, check
    def target(self, name="Generated Patch.esp"):
        self.put_plugin("ModOps - CHT Fill", name)
        self.profile(["ModOps - CHT Fill"], [name])
        return name
    def test_disabled_no_targets_pass_and_exception(self):
        self.configure(enabled=False)
        res0, tg0, chk0 = self.run_checks()
        self.assertEqual(("NOT_CONFIGURED", [], []), (res0["status"], res0["targets"], res0["disabled"]))
        tg0.assert_not_called()
        chk0.assert_not_called()
        self.configure(enabled=True)
        res1, tg1, chk1 = self.run_checks()
        self.assertEqual(("NO_TARGETS", [], []), (res1["status"], res1["targets"], res1["disabled"]))
        tg1.assert_called_with(self.ctx)
        chk1.assert_not_called()
        self.put_plugin("ModOps - CHT Fill", "Fill.esp")
        self.put_plugin("Synthesis Output", "Synth.esp")
        self.put_plugin("ModOps - CHT Fill", "Shared.esp")
        self.put_plugin("Author", "Shared.esp")
        self.profile(["Author", "ModOps - CHT Fill", "Synthesis Output"], ["Fill.esp", "Synth.esp", "Shared.esp"])
        res2, tg2, chk2 = self.run_checks(lambda c, n: check_result(n))
        self.assertEqual(("PASS", [], {("Fill.esp", "ModOps - CHT Fill", "cht_fill"), ("Synth.esp", "Synthesis Output", "synthesis")}, {"fill.esp", "synth.esp", "shared.esp"}), (res2["status"], res2["disabled"], {(r["plugin"], r["provider"], r["kind"]) for r in res2["targets"]}, self.active()))
        self.assertCountEqual([mock.call(self.ctx, "Fill.esp"), mock.call(self.ctx, "Synth.esp")], chk2.call_args_list)
        self.setUp()
        self.put_plugin("ModOps - CHT Fill", "A.esp")
        self.put_plugin("ModOps - CHT Fill", "B.esp")
        self.profile(["ModOps - CHT Fill"], ["A.esp", "B.esp"])
        res3, _, called = self.run_checks(lambda c, n: (_ for _ in ()).throw(OSError("synthetic check failure")) if n == "A.esp" else check_result(n))
        self.assertEqual(("INCOMPLETE", {"A.esp": "INCOMPLETE", "B.esp": "PASS"}, 2, [], {"a.esp", "b.esp"}), (res3["status"], {r["plugin"]: r["status"] for r in res3["targets"]}, called.call_count, res3["disabled"], self.active()))
    def test_native_error_disables_and_ambiguous_or_lstring_keeps_active(self):
        name = self.target()
        self.put_plugin("Author", "Dependent.esp", name)
        self.put_plugin("Author", "Shared.esp")
        self.profile(["ModOps - CHT Fill", "Author"], [name, "Dependent.esp", "Shared.esp"])
        log = self.base / "native.log"
        log.write_text(f"[00:00] Start: Checking for Errors\n[00:00] Checking for Errors in [04] {name}\n" "[00:00] BrokenReference [REFR:04000800]\n[00:00]     NAME - Base -> [03001234] <Error: Could not be resolved>\n" "[00:00] Done: Checking for Errors, Processed Records: 12, Errors found: 1, Elapsed Time: 00:00\n[00:00] --= All Done =--\n", encoding="utf-8")
        ev = check_result(name, "FAIL")
        ev["check"] = xedit.parse_check_log(log, started_ns=log.stat().st_mtime_ns, plugin=name)
        with mock.patch.object(modops, "repair_active_masters", wraps=modops.repair_active_masters) as repair:
            res, _, chk = self.run_checks(lambda c, t: ev)
        self.assertTrue(res["status"] == "FAIL" and res["targets"][0]["plugin"] == name and res["disabled"] and self.active() == {"shared.esp"})
        chk.assert_called_once_with(self.ctx, name)
        repair.assert_called()
        detail = "NAME - Base -> [03001234] <Error: Could not be resolved>"
        unscoped = check_result(name, "FAIL", [detail])
        unscoped["check"].pop("scope")
        for ev_case in (check_result("OtherMaster.esm", "FAIL", [detail]), unscoped, check_result(name, "FAIL", [detail], marker=False), check_result(name, "INCOMPLETE", [detail]), check_result(name, "FAIL", ["DATA - Flags -> Other error"]), check_result(name, "FAIL", ["DATA - Flags -> Generic processing error"], returncode=1)):
            with self.subTest(ev=ev_case):
                self.setUp()
                n = self.target()
                r, _, _ = self.run_checks(lambda c, t: ev_case)
                self.assertTrue(r["status"] in ("FAIL", "INCOMPLETE") and r["disabled"] == [] and self.active() == {n.casefold()})
        self.setUp()
        n2 = self.target()
        self.put_plugin("Author", "Dependent.esp", n2)
        self.profile(["ModOps - CHT Fill", "Author"], [n2, "Dependent.esp"])
        r_ls, _, _ = self.run_checks(lambda c, t: check_result(t, "FAIL", ["FULL - Name -> lstring ID [00001234] could not be resolved"]))
        self.assertEqual(("FAIL", [], {n2.casefold(), "dependent.esp"}), (r_ls["status"], r_ls["disabled"], self.active()))
@unittest.skipUnless(os.name == "nt", "Windows process-tree cleanup")
class GeneratorTimeoutSmoke(FakeMO2, unittest.TestCase):
    def test_timeout_terminates_owned_parent_and_grandchild(self):
        parent, marker = self.base / "authored_parent.py", self.base / "child.pid"
        parent.write_text("from pathlib import Path\nimport subprocess, sys, time\n" "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n" "ready = Path(sys.argv[1]).with_suffix('.tmp')\nready.write_text(str(child.pid), encoding='ascii')\n" "ready.replace(sys.argv[1])\ntime.sleep(60)\n", encoding="utf-8")
        real_popen, owned, kernel, child_handle = subprocess.Popen, set(), ctypes.WinDLL("kernel32", use_last_error=True), None
        kernel.OpenProcess.restype = ctypes.c_void_p
        self.addCleanup(lambda: [real_popen(["taskkill", "/PID", str(p), "/T", "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).wait(timeout=10) for p in owned])
        def popen(cmd, *args, **kwargs):
            if Path(cmd[0]).name != "ModOrganizer.exe":
                return real_popen(cmd, *args, **kwargs)
            proc = real_popen([sys.executable, str(parent), str(marker)], cwd=self.base)
            owned.add(proc.pid)
            wait = proc.wait
            def expire(timeout=None):
                nonlocal child_handle
                deadline = time.monotonic() + 5
                raw = None
                while time.monotonic() < deadline:
                    if marker.is_file():
                        try:
                            raw = marker.read_text(encoding="ascii")
                            break
                        except PermissionError:
                            pass
                    time.sleep(0.01)
                self.assertTrue(raw is not None, "authored child did not start")
                cpid = int(raw)
                owned.add(cpid)
                child_handle = kernel.OpenProcess(0x00100000, False, cpid)
                self.assertTrue(child_handle)
                self.addCleanup(kernel.CloseHandle, ctypes.c_void_p(child_handle))
                self.assertEqual(258, kernel.WaitForSingleObject(ctypes.c_void_p(child_handle), 0))
                proc.wait = wait
                raise subprocess.TimeoutExpired(cmd, timeout)
            proc.wait = expire
            return proc
        with mock.patch.object(modops.subprocess, "Popen", side_effect=popen), self.assertRaises(modops.ModopsError):
            modops.run_mo2_generator(self.ctx, self.base / "unused.exe", [], "authored fixture")
        self.assertEqual(0, kernel.WaitForSingleObject(ctypes.c_void_p(child_handle), 5000), "generator grandchild survived the owned-tree timeout cleanup")
if __name__ == "__main__":
    unittest.main()
