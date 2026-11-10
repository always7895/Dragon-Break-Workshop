"""TEMP-only controller tests: xEdit execution is mocked at its boundary."""
import ctypes
import os
from pathlib import Path
import subprocess
import sys
import time
import json
import unittest
from unittest import mock

from fixture import FakeMO2, modops
import modops_xedit as xedit


def plugin_bytes(*masters):
    body = b""
    for name in masters:
        data = name.encode("cp1252") + b"\0"
        body += b"MAST" + len(data).to_bytes(2, "little") + data
    return b"TES4" + len(body).to_bytes(4, "little") + bytes(16) + body


def check_result(plugin, status="PASS", details=(), marker=True, returncode=0):
    errors = 0 if status == "PASS" else 1
    return {
        "plugin": plugin,
        "status": status,
        "returncode": returncode,
        "process_status": "SUCCESS" if returncode == 0 else "FAILED",
        "check": {"status": status, "scope": "target", "plugin": plugin,
                  "errors": errors, "records": 12,
                  "marker_found": marker, "details": list(details)},
    }


class XeditControllerSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        self.configure()
        self.profile([], [])
        # No test may invoke an actual tool or download, even on an unexpected path.
        for name in ("run_mo2_generator", "download_verified"):
            patch = mock.patch.object(modops, name, side_effect=AssertionError(name))
            patch.start()
            self.addCleanup(patch.stop)

    def configure(self, enabled=True):
        modops.write_json(self.ctx.catalogue, {
            "schema": "modops.modlist-catalog.v1", "entries": [],
            "xedit": {**xedit.PIN, "enabled": enabled},
        })

    def put_plugin(self, provider, name, *masters):
        path = self.mo2 / "mods" / provider / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(plugin_bytes(*masters))
        return path

    def profile(self, providers, plugins):
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "".join("+" + name + "\n" for name in providers), encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text(
            "".join("*" + name + "\n" for name in plugins), encoding="utf-8")
        (self.ctx.profile_dir / "loadorder.txt").write_text(
            "".join(name + "\n" for name in plugins), encoding="utf-8")

    def active(self):
        return {line[1:].casefold() for line in
                (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8-sig").splitlines()
                if line.startswith("*")}

    def run_checks(self, side_effect=None):
        paths = {row["plugin"].casefold(): row["path"] for row in xedit.generated_targets(self.ctx)}

        def checked(ctx, name):
            result = side_effect(ctx, name)
            digest = modops.sha256(paths[name.casefold()])
            return {**result, "input_sha256": digest, "output_sha256": digest}

        with mock.patch.object(xedit, "generated_targets", wraps=xedit.generated_targets) as targets, \
             mock.patch.object(xedit, "check_generated_plugin", side_effect=checked) as check:
            result = modops.run_xedit_checks(self.ctx)
        report = json.loads((self.ctx.profile_dir / "modops-xedit-check.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(result, report)
        return result, targets, check

    def target(self, name="Generated Patch.esp"):
        self.put_plugin("ModOps - CHT Fill", name)
        self.profile(["ModOps - CHT Fill"], [name])
        return name

    def test_disabled_is_not_configured(self):
        self.configure(enabled=False)
        result, targets, check = self.run_checks()
        self.assertEqual("NOT_CONFIGURED", result["status"])
        self.assertEqual([], result["targets"])
        self.assertEqual([], result["disabled"])
        targets.assert_not_called()
        check.assert_not_called()

    def test_enabled_without_targets_is_not_a_pass(self):
        result, targets, check = self.run_checks()
        self.assertEqual("NO_TARGETS", result["status"])
        self.assertEqual([], result["targets"])
        self.assertEqual([], result["disabled"])
        targets.assert_called_with(self.ctx)
        check.assert_not_called()

    def test_pass_checks_winning_targets_once_with_provider_metadata(self):
        self.put_plugin("ModOps - CHT Fill", "Fill.esp")
        self.put_plugin("Synthesis Output", "Synth.esp")
        self.put_plugin("ModOps - CHT Fill", "Shared.esp")
        self.put_plugin("Author", "Shared.esp")
        self.profile(["Author", "ModOps - CHT Fill", "Synthesis Output"],
                     ["Fill.esp", "Synth.esp", "Shared.esp"])
        result, targets, check = self.run_checks(lambda ctx, name: check_result(name))
        self.assertEqual("PASS", result["status"])
        self.assertEqual([], result["disabled"])
        targets.assert_called_with(self.ctx)
        self.assertCountEqual([mock.call(self.ctx, "Fill.esp"), mock.call(self.ctx, "Synth.esp")],
                              check.call_args_list)
        self.assertEqual({("Fill.esp", "ModOps - CHT Fill", "cht_fill"),
                          ("Synth.esp", "Synthesis Output", "synthesis")},
                         {(row["plugin"], row["provider"], row["kind"]) for row in result["targets"]})
        self.assertEqual({"fill.esp", "synth.esp", "shared.esp"}, self.active())

    def test_exception_is_incomplete_and_does_not_stop_other_targets(self):
        self.put_plugin("ModOps - CHT Fill", "A.esp")
        self.put_plugin("ModOps - CHT Fill", "B.esp")
        self.profile(["ModOps - CHT Fill"], ["A.esp", "B.esp"])

        def check(ctx, name):
            if name == "A.esp":
                raise OSError("synthetic check failure")
            return check_result(name)

        result, _, called = self.run_checks(check)
        self.assertEqual("INCOMPLETE", result["status"])
        self.assertEqual({"A.esp": "INCOMPLETE", "B.esp": "PASS"},
                         {row["plugin"]: row["status"] for row in result["targets"]})
        self.assertEqual(2, called.call_count)
        self.assertEqual([], result["disabled"])
        self.assertEqual({"a.esp", "b.esp"}, self.active())

    def test_native_invalid_reference_disables_target_and_dependents(self):
        name = self.target()
        self.put_plugin("Author", "Dependent.esp", name)
        self.put_plugin("Author", "Shared.esp")
        self.profile(["ModOps - CHT Fill", "Author"], [name, "Dependent.esp", "Shared.esp"])
        log = self.base / "native.log"
        log.write_text(
            "[00:00] Start: Checking for Errors\n"
            f"[00:00] Checking for Errors in [04] {name}\n"
            "[00:00] BrokenReference [REFR:04000800]\n"
            "[00:00]     NAME - Base -> [03001234] <Error: Could not be resolved>\n"
            "[00:00] Done: Checking for Errors, Processed Records: 12, Errors found: 1, Elapsed Time: 00:00\n"
            "[00:00] --= All Done =--\n", encoding="utf-8")
        evidence = check_result(name, "FAIL")
        evidence["check"] = xedit.parse_check_log(
            log, started_ns=log.stat().st_mtime_ns, plugin=name)
        with mock.patch.object(modops, "repair_active_masters", wraps=modops.repair_active_masters) as repair:
            result, _, check = self.run_checks(lambda ctx, target: evidence)
        self.assertEqual("FAIL", result["status"])
        self.assertEqual(name, result["targets"][0]["plugin"])
        self.assertTrue(result["disabled"])
        check.assert_called_once_with(self.ctx, name)
        repair.assert_called()
        self.assertEqual({"shared.esp"}, self.active())

    def test_wrong_checked_plugin_does_not_disable_target(self):
        name = self.target()
        detail = "NAME - Base -> [03001234] <Error: Could not be resolved>"
        result, _, _ = self.run_checks(
            lambda ctx, target: check_result("OtherMaster.esm", "FAIL", [detail]))
        self.assertEqual("FAIL", result["status"])
        self.assertEqual([], result["disabled"])
        self.assertEqual({name.casefold()}, self.active())

    def test_ambiguous_or_incomplete_evidence_does_not_disable_target(self):
        name = self.target()
        detail = "NAME - Base -> [03001234] <Error: Could not be resolved>"
        unscoped = check_result(name, "FAIL", [detail])
        unscoped["check"].pop("scope")
        cases = [
            unscoped,
            check_result(name, "FAIL", [detail], marker=False),
            check_result(name, "INCOMPLETE", [detail]),
            check_result(name, "FAIL", ["DATA - Flags -> Other error"]),
        ]
        for evidence in cases:
            with self.subTest(evidence=evidence):
                result, _, _ = self.run_checks(lambda ctx, target: evidence)
                self.assertIn(result["status"], ("FAIL", "INCOMPLETE"))
                self.assertEqual([], result["disabled"])
                self.assertEqual({name.casefold()}, self.active())

    def test_native_unresolved_lstring_keeps_target_and_dependents_active(self):
        name = self.target()
        self.put_plugin("Author", "Dependent.esp", name)
        self.profile(["ModOps - CHT Fill", "Author"], [name, "Dependent.esp"])
        detail = "FULL - Name -> lstring ID [00001234] could not be resolved"
        result, _, _ = self.run_checks(
            lambda ctx, target: check_result(target, "FAIL", [detail]))
        self.assertEqual("FAIL", result["status"])
        self.assertEqual([], result["disabled"])
        self.assertEqual({name.casefold(), "dependent.esp"}, self.active())

    def test_generic_nonzero_process_failure_does_not_disable_target(self):
        name = self.target()
        result, _, _ = self.run_checks(lambda ctx, target: check_result(
            target, "FAIL", ["DATA - Flags -> Generic processing error"], returncode=1))
        self.assertEqual("FAIL", result["status"])
        self.assertEqual([], result["disabled"])
        self.assertEqual({name.casefold()}, self.active())


@unittest.skipUnless(os.name == "nt", "Windows process-tree cleanup")
class GeneratorTimeoutSmoke(FakeMO2, unittest.TestCase):
    def test_timeout_terminates_owned_parent_and_grandchild(self):
        parent = self.base / "authored_parent.py"
        marker = self.base / "child.pid"
        parent.write_text(
            "from pathlib import Path\nimport subprocess, sys, time\n"
            "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
            "ready = Path(sys.argv[1]).with_suffix('.tmp')\n"
            "ready.write_text(str(child.pid), encoding='ascii')\n"
            "ready.replace(sys.argv[1])\n"
            "time.sleep(60)\n", encoding="utf-8")
        real_popen = subprocess.Popen
        owned = set()
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        child_handle = None

        def cleanup():
            for pid in owned:
                real_popen(["taskkill", "/PID", str(pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).wait(timeout=10)
        self.addCleanup(cleanup)

        def popen(command, *args, **kwargs):
            if Path(command[0]).name != "ModOrganizer.exe":
                return real_popen(command, *args, **kwargs)
            proc = real_popen([sys.executable, str(parent), str(marker)], cwd=self.base)
            owned.add(proc.pid)
            wait = proc.wait

            def expire(timeout=None):
                nonlocal child_handle
                deadline = time.monotonic() + 5
                while not marker.is_file() and time.monotonic() < deadline:
                    time.sleep(0.01)
                self.assertTrue(marker.is_file(), "authored child did not start")
                child_pid = int(marker.read_text(encoding="ascii"))
                owned.add(child_pid)
                child_handle = kernel.OpenProcess(0x00100000, False, child_pid)
                self.assertTrue(child_handle)
                self.addCleanup(kernel.CloseHandle, ctypes.c_void_p(child_handle))
                self.assertEqual(258, kernel.WaitForSingleObject(ctypes.c_void_p(child_handle), 0))
                proc.wait = wait
                raise subprocess.TimeoutExpired(command, timeout)

            proc.wait = expire
            return proc

        with mock.patch.object(modops.subprocess, "Popen", side_effect=popen):
            with self.assertRaises(modops.ModopsError):
                modops.run_mo2_generator(self.ctx, self.base / "unused.exe", [], "authored fixture")
        self.assertEqual(0, kernel.WaitForSingleObject(ctypes.c_void_p(child_handle), 5000),
                         "generator grandchild survived the owned-tree timeout cleanup")


if __name__ == "__main__":
    unittest.main()
