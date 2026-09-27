"""Stage reports, exit codes, the tool guard, atomic writes, snapshot/restore and the rules file (M01)."""
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mo2fixture import fake_tasklist, make_mo2, modops, run, tree_hashes

TASKLIST = '"System Idle Process","0","Services","0","8 K"\r\n"ModOrganizer.exe","4242","Console","1","90,000 K"\r\n' \
           '"SSEEdit64.exe","77","Console","1","10 K"\r\n"notepad.exe","5","Console","1","1 K"\r\n'


class StatusTests(unittest.TestCase):
    def test_status_derivation_and_exit_codes(self):
        cases = [
            ([], [], False, "PASS", 0),
            ([], [], True, "SKIPPED", 0),
            ([("A", "info", None), ("B", "warn", None)], [], False, "PASS", 0),
            ([], [("NEXUS_DOWNLOAD", "click")], False, "NEEDS_HUMAN", 3),
            ([("D", "warn", "DEFER")], [("H", "x")], False, "DEFER", 4),
            ([("E", "error", None), ("D", "warn", "DEFER")], [("H", "x")], False, "FAIL", 1),
            ([("R", "error", "ROLLBACK_FAILED"), ("E", "error", None)], [], False, "ROLLBACK_FAILED", 5),
        ]
        for findings, humans, skipped, status, code in cases:
            r = modops.StageReport("t")
            for c, sev, esc in findings:
                r.add(c, sev, escalate=esc)
            for c, text in humans:
                r.human(c, text)
            r.skipped = skipped
            self.assertEqual((r.status, modops.EXIT_CODES[r.status]), (status, code), (findings, humans, skipped))

    def test_bad_finding_is_rejected(self):
        with self.assertRaises(ValueError):
            modops.StageReport("t").add("X", "fatal")


class MainMappingTests(unittest.TestCase):
    def test_modops_error_is_mapped_and_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            mo2 = make_mo2(tmp, profiles={"QA": {"modlist": "+A\n"}})
            out = Path(tmp) / "r" / "report.json"
            code = run(["--mo2", str(mo2), "--report", str(out), "overrides", "Missing", "--profile", "QA"])
            self.assertEqual(code, 1)
            rep = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual((rep["schema"], rep["stage"], rep["status"]), ("modops.stage-report.v1", "overrides", "FAIL"))
            self.assertEqual(rep["findings"][0]["code"], "MOD_NOT_IN_MODLIST")

    def test_error_statuses_map_to_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            mo2 = make_mo2(tmp)
            for status, code in (("NEEDS_HUMAN", 3), ("DEFER", 4), ("ROLLBACK_FAILED", 5), ("FAIL", 1)):
                def boom(args, status=status):
                    raise modops.ModopsError("X", "stop", status)
                with mock.patch.object(modops, "cmd_activate", boom):
                    self.assertEqual(run(["--mo2", str(mo2), "activate", "A.esp", "--profile", "QA"]), code, status)

    def test_redirected_output_is_utf8_and_never_crashes(self):
        # A FOMOD group named in Simplified Chinese crashed install-list when stdout was a cp950 pipe (2026-09-26).
        with tempfile.TemporaryDirectory() as tmp:
            mo2 = make_mo2(tmp, profiles={"戏 QA": {"modlist": "", "plugins": "", "loadorder": ""}})
            raw = io.BytesIO()
            pipe = io.TextIOWrapper(raw, encoding="cp950", errors="strict")
            with fake_tasklist(), mock.patch.object(sys, "stdout", pipe):
                code = run(["--mo2", str(mo2), "activate", "戏.esp", "--profile", "戏 QA"])
                pipe.flush()
            self.assertEqual(code, 0)
            self.assertIn("戏 QA: active 戏.esp".encode("utf-8"), raw.getvalue())

    def test_interrupted_run_never_reports_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            mo2 = make_mo2(tmp)
            out = Path(tmp) / "report.json"

            def interrupted(args):
                raise KeyboardInterrupt

            with mock.patch.object(modops, "cmd_snapshot", interrupted):
                with self.assertRaises(KeyboardInterrupt):
                    modops.main(["--mo2", str(mo2), "--report", str(out), "snapshot", "--profile", "QA", "--out", str(Path(tmp) / "s")])
            rep = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual((rep["status"], rep["findings"][0]["code"]), ("FAIL", "INTERRUPTED"))

    def test_usage_error_is_2(self):
        self.assertEqual(run(["no-such-command"]), 2)

    def test_plugins_check_problems_still_exit_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            mo2 = make_mo2(tmp, profiles={"QA": {"modlist": "+A\n", "plugins": "*Ghost.esp\n"}})
            data = Path(tmp) / "Data"
            data.mkdir()
            out = Path(tmp) / "report.json"
            with mock.patch.object(modops, "GAME_DATA", str(data)):
                code = run(["--mo2", str(mo2), "--report", str(out), "plugins-check", "--profile", "QA"])
            self.assertEqual(code, 1)
            self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["findings"][0]["code"], "ACTIVE_BUT_MISSING")


class GuardTests(unittest.TestCase):
    def test_running_tools_from_csv(self):
        self.assertEqual(modops.running_tools(TASKLIST), ["ModOrganizer.exe", "SSEEdit64.exe"])
        self.assertEqual(modops.running_tools('"Pandora Behaviour Engine+.exe","1","Console","1","1 K"\r\n'),
                         ["Pandora Behaviour Engine+.exe"])
        self.assertEqual(modops.running_tools('"notepad.exe","5","Console","1","1 K"\r\n'), [])

    def test_writer_refuses_while_a_tool_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            mo2 = make_mo2(tmp, profiles={"QA": {"modlist": "-A\n"}})
            before = tree_hashes(mo2)
            with fake_tasklist('"SkyrimSE.exe","1","Console","1","1 K"\r\n'):
                self.assertEqual(run(["--mo2", str(mo2), "set-state", "enable", "A", "--profile", "QA"]), 1)
            self.assertEqual(tree_hashes(mo2), before)
            with fake_tasklist(""):
                self.assertEqual(run(["--mo2", str(mo2), "set-state", "enable", "A", "--profile", "QA"]), 0)
            self.assertEqual((mo2 / "profiles" / "QA" / "modlist.txt").read_bytes(), b"+A\n")


class AtomicWriteTests(unittest.TestCase):
    def test_interrupted_write_keeps_original(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "modlist.txt"
            path.write_bytes(b"+A\r\n-B\r\n")
            with mock.patch.object(modops.os, "replace", side_effect=OSError("power cut")):
                with self.assertRaises(OSError):
                    modops.write_modlist(path, ["+A", "+B", ""], "\r\n")
            self.assertEqual(path.read_bytes(), b"+A\r\n-B\r\n")
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ["modlist.txt"])


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.mo2 = make_mo2(self.tmp, mods={"Mod": {"SKSE/Plugins/mod.ini": "a=1\r\n"}},
                            profiles={"QA": {"modlist": b"# h\r\n+Mod\r\n", "plugins": b"*A.esp\r\n", "loadorder": b"A.esp\n"}},
                            ini="[General]\r\nselected_profile=QA\r\n")
        self.snap = self.tmp / "snap"
        self.guard = fake_tasklist("")
        self.guard.__enter__()

    def tearDown(self):
        self.guard.__exit__(None, None, None)
        self._tmp.cleanup()

    def test_round_trip_restores_bytes(self):
        before = tree_hashes(self.mo2)
        self.assertEqual(run(["--mo2", str(self.mo2), "snapshot", "--profile", "QA", "--ini", "--file", "mods/Mod/SKSE",
                              "--out", str(self.snap)]), 0)
        manifest = json.loads((self.snap / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["schema"], "modops.snapshot.v1")
        self.assertEqual(sorted(f["src"] for f in manifest["files"]),
                         ["ModOrganizer.ini", "mods/Mod/SKSE/Plugins/mod.ini", "profiles/QA/loadorder.txt",
                          "profiles/QA/modlist.txt", "profiles/QA/plugins.txt"])
        (self.mo2 / "profiles" / "QA" / "modlist.txt").write_bytes(b"+Other\n")
        (self.mo2 / "mods" / "Mod" / "SKSE" / "Plugins" / "mod.ini").write_bytes(b"a=2\n")
        out = self.tmp / "restore.json"
        self.assertEqual(run(["--mo2", str(self.mo2), "--report", str(out), "restore", str(self.snap)]), 0)
        self.assertEqual(tree_hashes(self.mo2), before)
        self.assertEqual((self.mo2 / "profiles" / "QA" / "modlist.txt").read_bytes(), b"# h\r\n+Mod\r\n")
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["rollback"], {"snapshot": str(self.snap)})

    def test_restore_only_glob(self):
        run(["--mo2", str(self.mo2), "snapshot", "--profile", "QA", "--out", str(self.snap)])
        (self.mo2 / "profiles" / "QA" / "modlist.txt").write_bytes(b"+X\n")
        (self.mo2 / "profiles" / "QA" / "plugins.txt").write_bytes(b"*X.esp\n")
        self.assertEqual(run(["--mo2", str(self.mo2), "restore", str(self.snap), "--only", "*/modlist.txt"]), 0)
        self.assertEqual((self.mo2 / "profiles" / "QA" / "modlist.txt").read_bytes(), b"# h\r\n+Mod\r\n")
        self.assertEqual((self.mo2 / "profiles" / "QA" / "plugins.txt").read_bytes(), b"*X.esp\n")

    def test_tampered_copy_restores_nothing(self):
        run(["--mo2", str(self.mo2), "snapshot", "--profile", "QA", "--out", str(self.snap)])
        (self.mo2 / "profiles" / "QA" / "modlist.txt").write_bytes(b"+Changed\n")
        (self.mo2 / "profiles" / "QA" / "plugins.txt").write_bytes(b"*Changed.esp\n")
        before = tree_hashes(self.mo2)
        (self.snap / "profiles" / "QA" / "plugins.txt").write_bytes(b"*Evil.esp\r\n")
        self.assertEqual(run(["--mo2", str(self.mo2), "restore", str(self.snap)]), 1)
        self.assertEqual(tree_hashes(self.mo2), before)

    def test_verify_mismatch_after_write_is_rollback_failed(self):
        run(["--mo2", str(self.mo2), "snapshot", "--profile", "QA", "--out", str(self.snap)])
        with mock.patch.object(modops, "sha256_file", return_value="0" * 64):
            self.assertEqual(run(["--mo2", str(self.mo2), "restore", str(self.snap)]), 5)

    def test_restore_refuses_manifest_without_instance_or_with_bad_entries(self):
        run(["--mo2", str(self.mo2), "snapshot", "--profile", "QA", "--out", str(self.snap)])
        (self.mo2 / "profiles" / "QA" / "modlist.txt").write_bytes(b"+Changed\n")
        before = tree_hashes(self.mo2)
        path =self.snap / "manifest.json"
        good = json.loads(path.read_text(encoding="utf-8"))
        for manifest in ({k: v for k, v in good.items() if k != "mo2"},
                         good | {"files": good["files"] + [{"src": "profiles/QA/modlist.txt"}]}):
            path.write_text(json.dumps(manifest), encoding="utf-8")
            out = self.tmp / "restore.json"
            self.assertEqual(run(["--mo2", str(self.mo2), "--report", str(out), "restore", str(self.snap)]), 1)
            self.assertIn(json.loads(out.read_text(encoding="utf-8"))["findings"][0]["code"], ("SNAPSHOT_OTHER_INSTANCE", "SNAPSHOT_INVALID"))
            self.assertEqual(tree_hashes(self.mo2), before)

    def test_snapshot_refuses_to_overwrite_and_paths_outside_root(self):
        self.assertEqual(run(["--mo2", str(self.mo2), "snapshot", "--profile", "QA", "--out", str(self.snap)]), 0)
        self.assertEqual(run(["--mo2", str(self.mo2), "snapshot", "--profile", "QA", "--out", str(self.snap)]), 1)
        self.assertEqual(run(["--mo2", str(self.mo2), "snapshot", "--profile", "QA", "--file", "../secret", "--out", str(self.tmp / "s2")]), 1)


class RulesTests(unittest.TestCase):
    def write(self, tmp, data):
        path = Path(tmp) / "rules.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_tracked_rules_file_loads(self):
        rules = modops.load_rules()
        self.assertEqual(rules["lod_last"], ["DynDOLOD.esp", "Occlusion.esp"])
        self.assertIn("CHT - *", rules["translation_overlays"])

    def test_rejects_unknown_keys_bad_patterns_and_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            for data in ({"schema": "modops.rules.v1", "surprise": 1},
                         {"schema": "modops.rules.v1", "lod_last": ["re:(unclosed.esp"]},
                         {"schema": "modops.rules.v1", "translation_mod": 5},
                         {"schema": "modops.rules.v0"}):
                with self.assertRaises(modops.ModopsError, msg=data) as ctx:
                    modops.load_rules(self.write(tmp, data))
                self.assertEqual(ctx.exception.code, "RULES_INVALID")

    def test_named_rules_file_must_exist(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(modops.ModopsError) as ctx:
                modops.load_rules(Path(tmp) / "typo.json")
            self.assertEqual(ctx.exception.code, "RULES_MISSING")
            with mock.patch.dict(modops.os.environ, {"MODOPS_RULES": str(Path(tmp) / "typo.json")}):
                with self.assertRaises(modops.ModopsError):
                    modops.load_rules()

    def test_lod_last_rule_drives_activate(self):
        with tempfile.TemporaryDirectory() as tmp:
            mo2 = make_mo2(tmp, profiles={"QA": {"modlist": "", "plugins": "*A.esp\n*Last.esp\n", "loadorder": "A.esp\nLast.esp\n"}})
            rules = self.write(tmp, {"schema": "modops.rules.v1", "lod_last": [r"re:la.t\.esp"]})
            with fake_tasklist(""):
                self.assertEqual(run(["--mo2", str(mo2), "--rules", str(rules), "activate", "New.esp", "--profile", "QA"]), 0)
            self.assertEqual((mo2 / "profiles" / "QA" / "plugins.txt").read_text(encoding="utf-8"), "*A.esp\n*New.esp\n*Last.esp\n")


if __name__ == "__main__":
    unittest.main()
