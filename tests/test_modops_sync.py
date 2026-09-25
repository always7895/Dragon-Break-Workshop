"""profile-sync bound to a QA PASS verdict, and reference-safe cleanup-mods (M11). Synthetic MO2 instances only."""
import datetime
import json
import os
import stat
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from mo2fixture import fake_tasklist, make_mo2, modops, run, tree_hashes
from test_modops import _plugin

QA_MODLIST = "# managed\r\n+Patch\r\n+New Mod 2.0\r\n-Old Mod 1.0\r\n+Base\r\n"
FORMAL_MODLIST = "# managed\r\n+Patch\r\n+Old Mod 1.0\r\n+Base\r\n+Owner Extras\r\n"


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        tmp = Path(self.tmp.name)
        self.mo2 = make_mo2(tmp, mods={"Patch": {"Patch.esp": _plugin([])}, "New Mod 2.0": {"New.esp": _plugin([])},
                                       "Old Mod 1.0": {"Old.esp": _plugin([])}, "Base": {"readme.txt": "x"},
                                       "Owner Extras": {"x.txt": "x"}, "DynDOLOD Output": {"DynDOLOD.esp": _plugin([])}},
                            profiles={"QA": {"modlist": QA_MODLIST, "plugins": "*Patch.esp\r\n*DynDOLOD.esp\r\n*New.esp\r\n",
                                             "loadorder": "Patch.esp\r\nDynDOLOD.esp\r\nNew.esp\r\n", "archives": ""},
                                      "Formal": {"modlist": FORMAL_MODLIST, "plugins": "*Patch.esp\r\n*Old.esp\r\n",
                                                 "loadorder": "Patch.esp\r\nOld.esp\r\n"}})
        (self.mo2 / "profiles" / "QA" / "SkyrimPrefs.ini").write_text("[Display]\niSize W=3840\n", encoding="utf-8")
        (self.mo2 / "profiles" / "Formal" / "saves").mkdir()
        (self.mo2 / "profiles" / "Formal" / "saves" / "Save1.ess").write_bytes(b"formal save")
        # QA's lists already hold the generated LOD plugin before New.esp; the verdict binds these exact bytes.
        self.data = tmp / "Data"
        self.data.mkdir()
        (self.data / "Skyrim.esm").write_bytes(_plugin([]))
        self.rules = tmp / "rules.json"
        self.write_rules()
        self.verdict = tmp / "verdict.json"
        self.write_verdict("PASS")
        patcher = mock.patch.object(modops, "GAME_DATA", str(self.data))
        patcher.start()
        self.addCleanup(patcher.stop)

    def write_rules(self, **extra):
        self.rules.write_text(json.dumps({"schema": "modops.rules.v1", "lod_last": ["DynDOLOD.esp"]} | extra), encoding="utf-8")

    def write_verdict(self, status, lists=None):
        self.verdict.write_text(json.dumps({"schema": "modops.qa-verdict.v1", "status": status, "profile": "QA",
                                            "lists_sha256": lists or modops.list_hashes(self.mo2 / "profiles" / "QA")}), encoding="utf-8")

    def sync(self, *extra, report=None):
        argv = ["--mo2", str(self.mo2), "--rules", str(self.rules)] + (["--report", str(report)] if report else [])
        with fake_tasklist():
            return run(argv + ["profile-sync", "--from", "QA", "--to", "Formal", "--verdict", str(self.verdict), *extra])

    def lists(self, profile):
        return {n: (self.mo2 / "profiles" / profile / n).read_bytes() for n in modops.PROFILE_LISTS if (self.mo2 / "profiles" / profile / n).is_file()}

    def test_pass_verdict_copies_lists_and_leaves_saves_alone(self):
        saves = tree_hashes(self.mo2 / "profiles" / "Formal" / "saves")
        report = Path(self.tmp.name) / "sync.json"
        self.assertEqual(self.sync("--apply", report=report), 0)
        formal, qa = self.lists("Formal"), self.lists("QA")
        self.assertEqual(formal["modlist.txt"], qa["modlist.txt"])
        self.assertEqual(formal["archives.txt"], qa["archives.txt"])
        # rules.lod_last moves DynDOLOD.esp to the end in the formal copy
        self.assertEqual(formal["plugins.txt"], b"*Patch.esp\r\n*New.esp\r\n*DynDOLOD.esp\r\n")
        self.assertEqual(tree_hashes(self.mo2 / "profiles" / "Formal" / "saves"), saves)
        self.assertFalse((self.mo2 / "profiles" / "Formal" / "SkyrimPrefs.ini").exists())  # INIs only with --with-ini
        rep = json.loads(report.read_text(encoding="utf-8"))
        codes = [f["code"] for f in rep["findings"]]
        self.assertEqual(rep["status"], "PASS")
        self.assertIn("PROFILE_SYNCED", codes)
        self.assertIn("SAVES_UNTOUCHED", codes)
        # restore gives the formal lists back byte for byte and removes the archives.txt the sync added
        before = {"modlist.txt": FORMAL_MODLIST.encode(), "plugins.txt": b"*Patch.esp\r\n*Old.esp\r\n", "loadorder.txt": b"Patch.esp\r\nOld.esp\r\n"}
        with fake_tasklist():
            self.assertEqual(run(["--mo2", str(self.mo2), "restore", rep["rollback"]["snapshot"]]), 0)
        self.assertEqual(self.lists("Formal"), before)

    def test_with_ini_copies_profile_inis(self):
        self.assertEqual(self.sync("--apply", "--with-ini"), 0)
        self.assertEqual((self.mo2 / "profiles" / "Formal" / "SkyrimPrefs.ini").read_bytes(),
                         (self.mo2 / "profiles" / "QA" / "SkyrimPrefs.ini").read_bytes())

    def test_dry_run_writes_nothing(self):
        before = tree_hashes(self.mo2)
        self.assertEqual(self.sync(), 0)
        self.assertEqual(tree_hashes(self.mo2), before)

    def test_refusals(self):
        before = tree_hashes(self.mo2)
        self.write_verdict("FAIL")
        self.assertEqual(self.sync("--apply"), 1)
        stale = modops.list_hashes(self.mo2 / "profiles" / "QA") | {"plugins.txt": "0" * 64}
        self.write_verdict("PASS", stale)
        self.assertEqual(self.sync("--apply"), 1)
        self.write_verdict("PASS", {"modlist.txt": modops.list_hashes(self.mo2 / "profiles" / "QA")["modlist.txt"]})
        self.assertEqual(self.sync("--apply"), 1)  # a verdict that binds only modlist.txt
        self.write_verdict("PASS")
        with fake_tasklist('"ModOrganizer.exe","1","Console","1","1 K"\r\n'):
            self.assertEqual(run(["--mo2", str(self.mo2), "--rules", str(self.rules), "profile-sync", "--from", "QA", "--to", "Formal",
                                  "--verdict", str(self.verdict), "--apply"]), 1)
        self.assertEqual(tree_hashes(self.mo2), before)

    def test_missing_mod_folder_fails(self):
        import shutil
        shutil.rmtree(self.mo2 / "mods" / "Base")
        before = self.lists("Formal")
        self.assertEqual(self.sync("--apply"), 1)
        self.assertEqual(self.lists("Formal"), before)

    def test_formal_only_state_is_kept(self):
        self.write_rules(formal_only=["Owner Extras", "Patch"])
        path = self.mo2 / "profiles" / "Formal" / "modlist.txt"
        path.write_bytes(FORMAL_MODLIST.replace("+Patch", "-Patch").encode())
        self.assertEqual(self.sync("--apply"), 0)
        self.assertEqual(path.read_bytes(), b"# managed\r\n-Patch\r\n+New Mod 2.0\r\n-Old Mod 1.0\r\n+Base\r\n+Owner Extras\r\n")

    def test_keep_disabled_applies(self):
        self.write_rules(keep_disabled=[{"mod_glob": "New Mod*", "reason": "crashed"}])
        self.assertEqual(self.sync("--apply"), 0)
        self.assertIn(b"-New Mod 2.0\r\n", (self.mo2 / "profiles" / "Formal" / "modlist.txt").read_bytes())

    def test_new_plugin_problem_rolls_back(self):
        # plugins-check finds more problems in the formal profile after the copy than in QA: the sync is undone.
        before = self.lists("Formal")
        with mock.patch.object(modops, "plugin_problems", side_effect=[([], 2), ([("MALFORMED", "New.esp", "x")], 3)]):
            self.assertEqual(self.sync("--apply"), 1)
        self.assertEqual(self.lists("Formal"), before)


BS = chr(92)  # MO2 writes 1\title; spelled this way so no source line looks like a UNC path
INI = f"[customExecutables]\r\nsize=1\r\n1{BS}title=Tool\r\n1{BS}binary={{mo2}}/mods/Tool Holder 1.0/tool.exe\r\n1{BS}workingDirectory=\r\n"


class CleanupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        tmp = Path(self.tmp.name)
        mods = {name: {"file.txt": "x" * 10} for name in ("New A 2.0", "Old A 1.0", "New B 2.0", "Old B 1.0", "New C 2.0",
                                                          "Tool Holder 1.0", "New T 2.0", "Pandora Output",
                                                          "Pandora Output rollback 20260925T000000Z")}
        self.mo2 = make_mo2(tmp, mods=mods, profiles={
            "QA": {"modlist": "+New A 2.0\r\n-Old A 1.0\r\n+New B 2.0\r\n-Old B 1.0\r\n+New T 2.0\r\n-Tool Holder 1.0\r\n"},
            "Formal": {"modlist": "+New A 2.0\r\n-Old A 1.0\r\n+New B 2.0\r\n-Old B 1.0\r\n"},
            "Skyrim CHT BFCO": {"modlist": "+Old B 1.0\n-Old A 1.0\n"}})
        (self.mo2 / "ModOrganizer.ini").write_bytes(INI.replace("{mo2}", self.mo2.as_posix()).encode("utf-8"))
        (self.mo2 / "modops" / "stock" / "Old A 1.0").mkdir(parents=True)
        self.install = tmp / "install.json"
        self.install.write_text(json.dumps({"schema": "modops.install-report.v1", "entries": [
            {"folder": "New A 2.0", "status": "PASS", "entry": {"old": "Old A 1.0"}, "replaced": {"QA": "Old A 1.0"}},
            {"folder": "New B 2.0", "status": "PASS", "entry": {"old": "old b 1.0"}, "replaced": {}},
            {"folder": "New T 2.0", "status": "PASS", "entry": {"old": "Tool Holder 1.0"}, "replaced": {}},
            {"folder": "New C 2.0", "status": "PASS", "entry": {}, "replaced": {}}]}), encoding="utf-8")
        past = time.time() - 60
        os.utime(self.install, (past, past))
        self.sync = tmp / "sync.json"
        self.write_sync("PASS", synced=True)

    def write_sync(self, status, synced=True, started=None):
        findings = [{"code": "PROFILE_SYNCED", "severity": "info"}] if synced else []
        self.sync.write_text(json.dumps({"schema": "modops.stage-report.v1", "stage": "profile-sync", "status": status,
                                         "started": started or modops.utc_now(), "findings": findings}), encoding="utf-8")

    def cleanup(self, *extra, report=None):
        argv = ["--mo2", str(self.mo2)] + (["--report", str(report)] if report else [])
        with fake_tasklist():
            return run(argv + ["cleanup-mods", "--install-report", str(self.install), *extra])

    def test_only_unreferenced_replaced_mods_are_deleted(self):
        report = Path(self.tmp.name) / "r.json"
        self.assertEqual(self.cleanup("--sync-report", str(self.sync), "--apply", report=report), 0)
        mods = self.mo2 / "mods"
        self.assertFalse((mods / "Old A 1.0").exists())
        self.assertTrue((mods / "Old B 1.0").is_dir())  # enabled in the BFCO profile
        self.assertTrue((mods / "Tool Holder 1.0").is_dir())  # an executable lives in it
        self.assertTrue((mods / "Pandora Output rollback 20260925T000000Z").is_dir())  # rollbacks only on request
        for profile in ("QA", "Formal", "Skyrim CHT BFCO"):
            self.assertNotIn(b"Old A 1.0", (self.mo2 / "profiles" / profile / "modlist.txt").read_bytes())
        self.assertEqual((self.mo2 / "profiles" / "QA" / "modlist.txt").read_bytes(),
                         b"+New A 2.0\r\n+New B 2.0\r\n-Old B 1.0\r\n+New T 2.0\r\n-Tool Holder 1.0\r\n")
        self.assertEqual((self.mo2 / "profiles" / "Skyrim CHT BFCO" / "modlist.txt").read_bytes(), b"+Old B 1.0\n")
        self.assertFalse((self.mo2 / "modops" / "stock" / "Old A 1.0").exists())
        rep = json.loads(report.read_text(encoding="utf-8"))
        kept = {f["subject"]: f["detail"] for f in rep["findings"] if f["code"] == "KEPT"}
        self.assertEqual(kept, {"Old B 1.0": "ENABLED_IN:Skyrim CHT BFCO", "Tool Holder 1.0": "EXECUTABLE:Tool"})
        deleted = [f for f in rep["findings"] if f["code"] == "DELETED"]
        self.assertEqual([(f["subject"], f["detail"]) for f in deleted], [("Old A 1.0", "1 files, 10 bytes")])

    def test_read_only_files_are_deleted(self):
        ro = self.mo2 / "mods" / "Old A 1.0" / "sub" / "readonly.dds"
        ro.parent.mkdir()
        ro.write_bytes(b"dds")
        os.chmod(ro, stat.S_IREAD)
        self.addCleanup(lambda: ro.exists() and os.chmod(ro, stat.S_IWRITE))
        report = Path(self.tmp.name) / "r.json"
        self.assertEqual(self.cleanup("--sync-report", str(self.sync), "--apply", report=report), 0)
        self.assertFalse((self.mo2 / "mods" / "Old A 1.0").exists())
        self.assertNotIn(b"Old A 1.0", (self.mo2 / "profiles" / "QA" / "modlist.txt").read_bytes())

    def test_rollbacks_and_never_delete(self):
        rules = Path(self.tmp.name) / "rules.json"
        rules.write_text(json.dumps({"schema": "modops.rules.v1", "never_delete": ["Old A*"], "generators": {"pandora": {
            "executable": "Pandora", "output_mod": "Pandora Output", "log": "{output}/Engine.log", "verify": "pandora_log",
            "timeout_s": 900, "triggers": ["Nemesis_Engine/**"]}}}), encoding="utf-8")
        with fake_tasklist():
            self.assertEqual(run(["--mo2", str(self.mo2), "--rules", str(rules), "cleanup-mods", "--install-report", str(self.install),
                                  "--sync-report", str(self.sync), "--include-rollbacks", "--apply"]), 0)
        self.assertTrue((self.mo2 / "mods" / "Old A 1.0").is_dir())
        self.assertFalse((self.mo2 / "mods" / "Pandora Output rollback 20260925T000000Z").exists())
        self.assertTrue((self.mo2 / "mods" / "Pandora Output").is_dir())

    def test_nothing_is_deleted_without_a_pass_sync_report(self):
        before = tree_hashes(self.mo2)
        self.assertEqual(self.cleanup("--apply"), 1)
        naive = datetime.datetime.now().isoformat(timespec="seconds")  # no UTC offset: refused, not a crash
        for status, synced, started in (("FAIL", True, None), ("PASS", False, None), ("PASS", True, "2020-01-01T00:00:00+00:00"),
                                        ("PASS", True, naive)):
            self.write_sync(status, synced, started)
            self.assertEqual(self.cleanup("--sync-report", str(self.sync), "--apply"), 1, (status, synced, started))
        self.write_sync("PASS")
        self.assertEqual(self.cleanup("--sync-report", str(self.sync)), 0)  # dry run
        self.assertEqual(tree_hashes(self.mo2), before)


if __name__ == "__main__":
    unittest.main()
