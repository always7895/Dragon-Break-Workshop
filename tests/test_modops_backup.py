import contextlib
import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mo2fixture import fake_tasklist, make_mo2, modops, run  # noqa: E402

RULES = {"schema": "modops.rules.v1", "translation_mod": "CHT Pack"}


class BackupCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        mods = {"Local A": {"a.esp": "A", "textures/t.dds": "T" * 100}, "Nexus B": {"b.esp": "B"}, "Local Off": {"o.esp": "O"},
                "CHT Pack": {"interface/translations/x_chinese.txt": "中文"}, "Git C": {"SKSE/Plugins/c.dll": "C"}}
        meta = {"Nexus B": {"modid": 5}, "Git C": {"url": "https://github.com/o/c/releases/tag/v1"}}
        self.mo2 = make_mo2(self.tmp, mods=mods, meta=meta, profiles={"QA": {
            "modlist": "+Local A\r\n+Nexus B\r\n-Local Off\r\n+CHT Pack\r\n+Git C\r\n"}})
        self.rules = self.tmp / "rules.json"
        self.rules.write_text(json.dumps(RULES), encoding="utf-8")
        self.dest = self.tmp / "Backups"

    def tearDown(self):
        modops.shutil.rmtree(modops.win_long(self.tmp), ignore_errors=True)  # TemporaryDirectory cannot remove long paths
        self._tmp.cleanup()

    def cli(self, *argv, mo2=None):
        out = self.tmp / "stage.json"
        with contextlib.redirect_stdout(io.StringIO()) as text, fake_tasklist(""):
            code = run(["--mo2", str(mo2 or self.mo2), "--rules", str(self.rules), "--report", str(out), *argv])
        return code, json.loads(out.read_text(encoding="utf-8")), text.getvalue()

    def backup(self, *extra):
        return self.cli("backup-local", "--dest", str(self.dest), "--profile", "QA", *extra)

    def manifest(self):
        return json.loads((self.dest / "manifest.json").read_text(encoding="utf-8"))


class BackupTests(BackupCase):
    def test_mirrors_only_enabled_mods_no_download_brings_back(self):
        code, _, out = self.backup()
        self.assertEqual((code, self.dest.exists()), (0, False))  # a dry run writes nothing
        self.assertIn("to copy: 3 files", out)
        code, stage, out = self.backup("--apply")
        self.assertEqual((code, stage["status"]), (0, "PASS"))
        m = self.manifest()
        self.assertEqual(sorted(m["mods"]), ["CHT Pack", "Local A"])  # not Nexus, GitHub or disabled mods
        self.assertEqual((m["mods"]["CHT Pack"]["kind"], m["mods"]["Local A"]["kind"]), ("translation", "local"))
        for name, entry in m["mods"].items():
            for rel, rec in entry["files"].items():
                data = (self.dest / "mods" / name / rel).read_bytes()
                self.assertEqual(data, (self.mo2 / "mods" / name / rel).read_bytes())
                self.assertEqual(rec["sha256"], modops.hashlib.sha256(data).hexdigest())

    def test_incremental_runs_copy_only_changes_and_prune_the_rest(self):
        self.backup("--apply")
        self.assertIn("to copy: 0 files", self.backup("--apply")[2])
        src = self.mo2 / "mods" / "Local A" / "a.esp"
        src.write_text("A2", encoding="utf-8")
        os.utime(src, ns=(time.time_ns(), time.time_ns() + 10**9))
        (self.mo2 / "mods" / "Local A" / "textures" / "t.dds").unlink()
        (self.dest / "mods" / "Local A" / "stray.modops-tmp").write_text("left by an interrupted run", encoding="utf-8")
        code, _, out = self.backup("--apply")
        self.assertIn("to copy: 1 files", out)
        self.assertEqual((self.dest / "mods" / "Local A" / "a.esp").read_text(encoding="utf-8"), "A2")
        self.assertFalse((self.dest / "mods" / "Local A" / "textures").exists())  # removed file, then its empty folder
        self.assertFalse((self.dest / "mods" / "Local A" / "stray.modops-tmp").exists())
        self.assertEqual(sorted(self.manifest()["mods"]["Local A"]["files"]), ["a.esp"])
        (self.mo2 / "profiles" / "QA" / "modlist.txt").write_bytes(b"-Local A\r\n+CHT Pack\r\n")
        self.backup("--apply")
        self.assertEqual(sorted(self.manifest()["mods"]), ["CHT Pack"])
        self.assertFalse((self.dest / "mods" / "Local A").exists())

    def test_destination_must_be_separate_and_ours(self):
        self.dest.mkdir()
        (self.dest / "keep.txt").write_text("someone else's file", encoding="utf-8")
        code, stage, _ = self.backup("--apply")
        self.assertEqual((code, stage["findings"][-1]["code"]), (1, "BACKUP_DEST_NOT_EMPTY"))
        self.assertTrue((self.dest / "keep.txt").is_file())
        for dest in (self.mo2 / "backup", self.tmp):  # inside the instance, or around it
            code, stage, _ = self.cli("backup-local", "--dest", str(dest), "--profile", "QA", "--apply")
            self.assertEqual((code, stage["findings"][-1]["code"]), (1, "BACKUP_DEST_UNSAFE"))

    def test_verify_finds_a_corrupt_file(self):
        self.backup("--apply")
        self.assertEqual(self.backup("--verify")[0], 0)
        (self.dest / "mods" / "Local A" / "a.esp").write_text("X", encoding="utf-8")
        code, stage, _ = self.backup("--verify")
        self.assertEqual((code, [f["code"] for f in stage["findings"]]), (1, ["BACKUP_FILE_CORRUPT"]))

    def test_unsafe_manifest_paths_are_refused(self):
        self.backup("--apply")
        m = self.manifest()
        m["mods"]["Local A"]["files"]["../../escape.txt"] = {"size": 1, "sha256": "0" * 64}
        (self.dest / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
        code, stage, _ = self.backup("--apply")
        self.assertEqual((code, stage["findings"][-1]["code"]), (1, "BACKUP_MANIFEST_INVALID"))

    def test_restore_round_trip_skip_conflict_and_force(self):
        self.backup("--apply")
        fresh = make_mo2(self.tmp / "fresh", profiles={"QA": {"modlist": ""}})
        code, _, out = self.cli("restore-local", "--src", str(self.dest), "--apply", mo2=fresh)
        self.assertEqual(code, 0)
        for name in ("Local A", "CHT Pack"):
            for rel in self.manifest()["mods"][name]["files"]:
                self.assertEqual((fresh / "mods" / name / rel).read_bytes(), (self.mo2 / "mods" / name / rel).read_bytes())
        self.assertIn("already complete, skipped", self.cli("restore-local", "--src", str(self.dest), "--apply", mo2=fresh)[2])
        (fresh / "mods" / "Local A" / "a.esp").write_text("edited", encoding="utf-8")
        code, stage, _ = self.cli("restore-local", "--src", str(self.dest), "--apply", mo2=fresh)
        self.assertEqual([f["code"] for f in stage["findings"]], ["RESTORE_CONFLICT"])
        self.assertEqual((fresh / "mods" / "Local A" / "a.esp").read_text(encoding="utf-8"), "edited")  # left alone
        code, stage, _ = self.cli("restore-local", "--src", str(self.dest), "--only", "Local A", "--force", "--apply", mo2=fresh)
        self.assertEqual((fresh / "mods" / "Local A" / "a.esp").read_text(encoding="utf-8"), "A")
        aside = list((fresh / "modops" / "replaced").iterdir())
        self.assertEqual((len(aside), (aside[0] / "a.esp").read_text(encoding="utf-8")), (1, "edited"))

    def test_paths_past_max_path_round_trip(self):
        deep = self.mo2 / "mods" / "Local A" / "meshes"
        for i in range(12):
            deep = deep / f"folder-with-a-long-name-{i:02d}"
        os.makedirs(modops.win_long(deep))
        with open(modops.win_long(deep / "deep.nif"), "wb") as fh:
            fh.write(b"nif")
        self.assertGreater(len(str(self.dest / "mods" / "Local A" / deep.relative_to(self.mo2 / "mods" / "Local A") / "deep.nif")), 260)
        self.assertEqual(self.backup("--apply")[0], 0)
        self.assertEqual(self.backup("--verify")[0], 0)
        fresh = make_mo2(self.tmp / "fresh", profiles={"QA": {"modlist": ""}})
        self.assertEqual(self.cli("restore-local", "--src", str(self.dest), "--only", "Local A", "--apply", mo2=fresh)[0], 0)
        rel = deep.relative_to(self.mo2)
        with open(modops.win_long(fresh / rel / "deep.nif"), "rb") as fh:
            self.assertEqual(fh.read(), b"nif")


class BackupSafetyTests(BackupCase):
    """Regressions for the defects the 2026-09-26 adversarial review reproduced. Each keeps the backup a true picture
    of what is on disk and never lets a mistake upstream (wrong instance, empty profile, interruption) destroy it."""

    def files_in_backup(self, name):
        return sorted(modops.tree_files(self.dest / "mods" / name))

    def test_wrong_instance_or_empty_profile_never_wipes_the_backup(self):
        self.backup("--apply")
        before = self.manifest()["mods"]
        (self.mo2 / "profiles" / "QA" / "modlist.txt").write_bytes(b"")
        code, stage, _ = self.backup("--apply")
        self.assertEqual((code, stage["findings"][-1]["code"]), (1, "BACKUP_SELECTION_EMPTY"))
        (self.mo2 / "profiles" / "QA" / "modlist.txt").unlink()
        self.assertEqual(self.backup("--apply")[1]["findings"][-1]["code"], "PROFILE_MISSING")
        other = make_mo2(self.tmp / "other", profiles={"QA": {"modlist": ""}})
        modops.shutil.rmtree(other / "mods")
        code, stage, _ = self.cli("backup-local", "--dest", str(self.dest), "--profile", "QA", "--apply", mo2=other)
        self.assertEqual(stage["findings"][-1]["code"], "MO2_NOT_FOUND")
        self.assertEqual(self.manifest()["mods"], before)
        self.assertEqual(self.files_in_backup("Local A"), ["a.esp", "textures/t.dds"])

    def test_a_mod_gone_from_mo2_is_kept_until_pruned_explicitly(self):
        self.backup("--apply")
        modops.shutil.rmtree(self.mo2 / "mods" / "Local A")
        code, stage, _ = self.backup("--apply")
        self.assertIn("BACKUP_SOURCE_MISSING", [f["code"] for f in stage["findings"]])
        self.assertEqual(self.files_in_backup("Local A"), ["a.esp", "textures/t.dds"])
        self.backup("--apply", "--prune-missing")
        self.assertNotIn("Local A", self.manifest()["mods"])
        self.assertFalse((self.dest / "mods" / "Local A").exists())

    def interrupt_after(self, calls):
        real = modops.copy_verified
        count = {"n": 0}

        def flaky(*a, **k):
            count["n"] += 1
            if count["n"] > calls:
                raise KeyboardInterrupt
            return real(*a, **k)
        return mock.patch.object(modops, "copy_verified", flaky)

    def test_an_interrupted_run_leaves_a_true_manifest_and_restore_refuses_the_gap(self):
        with self.interrupt_after(1), mock.patch.object(modops, "BACKUP_SAVE_EVERY", 1):
            with self.assertRaises(KeyboardInterrupt):
                self.backup("--apply")
        m = self.manifest()
        listed = {n: sorted(e["files"]) for n, e in m["mods"].items()}
        missing = {n: e.get("missing", []) for n, e in m["mods"].items()}
        for name in listed:  # every listed file is really there; the rest is listed as missing
            self.assertEqual(sorted(set(listed[name]) | set(missing[name])),
                             sorted(modops.tree_files(self.mo2 / "mods" / name)))
            for rel in listed[name]:
                self.assertTrue((self.dest / "mods" / name / rel).is_file())
        self.assertTrue(any(missing.values()))
        code, stage, _ = self.backup("--verify")
        self.assertEqual((code, "BACKUP_INCOMPLETE" in [f["code"] for f in stage["findings"]]), (0, True))
        fresh = make_mo2(self.tmp / "fresh", profiles={"QA": {"modlist": ""}})
        code, stage, _ = self.cli("restore-local", "--src", str(self.dest), "--apply", mo2=fresh)
        self.assertIn("RESTORE_INCOMPLETE", [f["code"] for f in stage["findings"]])
        self.backup("--apply")  # the next run completes it
        self.assertFalse(any(e.get("missing") for e in self.manifest()["mods"].values()))

    def test_an_interrupted_update_never_lists_an_old_hash_for_new_bytes(self):
        self.backup("--apply")
        src = self.mo2 / "mods" / "Local A" / "a.esp"
        src.write_bytes(b"A2")
        os.utime(src, ns=(time.time_ns(), time.time_ns() + 10**9))
        with self.interrupt_after(0):
            with self.assertRaises(KeyboardInterrupt):
                self.backup("--apply")
        entry = self.manifest()["mods"]["Local A"]
        self.assertEqual((sorted(entry["files"]), entry["missing"]), (["textures/t.dds"], ["a.esp"]))
        self.assertEqual(self.backup("--verify")[0], 0)  # nothing listed is corrupt

    def test_case_only_renames_keep_every_file(self):
        self.backup("--apply")
        mods = self.mo2 / "mods"
        os.rename(mods / "Local A" / "textures", mods / "Local A" / "tmpname")
        os.rename(mods / "Local A" / "tmpname", mods / "Local A" / "Textures")
        os.rename(mods / "Local A", mods / "tmpname")
        os.rename(mods / "tmpname", mods / "Local a")
        (self.mo2 / "profiles" / "QA" / "modlist.txt").write_bytes(b"+Local a\r\n+CHT Pack\r\n")
        code, stage, _ = self.backup("--apply")
        self.assertEqual(code, 0)
        self.assertEqual(sorted(self.manifest()["mods"]), ["CHT Pack", "Local a"])
        self.assertEqual([f["code"] for f in self.backup("--verify")[1]["findings"]], [])
        self.assertEqual(len(self.files_in_backup("Local a")), 2)

    def test_a_file_that_changes_during_the_copy_keeps_its_last_good_copy(self):
        self.backup("--apply")
        src = self.mo2 / "mods" / "Local A" / "a.esp"
        src.write_bytes(b"A2")
        os.utime(src, ns=(time.time_ns(), time.time_ns() + 10**9))
        real = modops.copy_verified

        def racing(s, d, **k):
            if s.endswith("a.esp"):
                with open(s, "wb") as fh:
                    fh.write(b"A3-while-copying")
            return real(s, d, **k)

        with mock.patch.object(modops, "copy_verified", racing):
            code, stage, _ = self.backup("--apply")
        self.assertIn("BACKUP_SOURCE_CHANGED", [f["code"] for f in stage["findings"]])
        self.assertEqual((self.dest / "mods" / "Local A" / "a.esp").read_bytes(), b"A")  # the last good copy
        self.assertEqual(self.backup("--verify")[0], 0)
        self.assertIn("to copy: 1 files", self.backup("--apply")[2])  # retried next run

    def test_read_only_and_unreadable_sources(self):
        src = self.mo2 / "mods" / "Local A" / "a.esp"
        os.chmod(src, modops.stat.S_IREAD)
        try:
            self.backup("--apply")
            self.assertTrue(os.access(self.dest / "mods" / "Local A" / "a.esp", os.W_OK))  # never read-only in the backup
            real = modops.copy_verified

            def locked(s, d, **k):
                if s.endswith("t.dds"):
                    raise PermissionError(13, "locked by another process")
                return real(s, d, **k)

            (self.mo2 / "mods" / "CHT Pack" / "new.txt").write_text("n", encoding="utf-8")
            t = self.mo2 / "mods" / "Local A" / "textures" / "t.dds"
            t.write_bytes(b"T2")
            os.utime(t, ns=(time.time_ns(), time.time_ns() + 10**9))
            with mock.patch.object(modops, "copy_verified", locked):
                code, stage, _ = self.backup("--apply")
            self.assertEqual(code, 0)  # one locked file does not abort the rest
            self.assertIn("new.txt", self.manifest()["mods"]["CHT Pack"]["files"])
            self.assertEqual((self.dest / "mods" / "Local A" / "textures" / "t.dds").read_bytes(), b"T" * 100)
        finally:
            os.chmod(src, modops.stat.S_IWRITE | modops.stat.S_IREAD)

    def test_a_mod_named_with_a_leading_dot(self):
        folder = self.mo2 / "mods" / ".NET Script Framework"
        folder.mkdir()
        (folder / "x.dll").write_bytes(b"dll")
        (self.mo2 / "profiles" / "QA" / "modlist.txt").write_bytes(b"+.NET Script Framework\r\n+Local A\r\n")
        self.assertEqual(self.backup("--apply")[0], 0)
        self.assertEqual(self.backup("--apply")[0], 0)
        self.assertEqual(self.backup("--verify")[0], 0)
        self.assertIn(".NET Script Framework", self.manifest()["mods"])

    def test_restore_guards(self):
        self.backup("--apply")
        self.assertEqual(self.cli("restore-local", "--src", str(self.dest), "--only", "--apply")[1]["findings"][-1]["code"], "USAGE")
        code, stage, _ = self.cli("restore-local", "--src", str(self.dest), "--apply", mo2=self.tmp / "typo")
        self.assertEqual(stage["findings"][-1]["code"], "MO2_NOT_FOUND")
        fresh = make_mo2(self.tmp / "fresh", profiles={"QA": {"modlist": ""}})
        (fresh / "mods" / "Local A").mkdir()
        (fresh / "mods" / "Local A" / "mine.txt").write_text("owner", encoding="utf-8")
        real = os.replace

        def failing(a, b):
            if ".modops-restore-" in str(a):
                raise PermissionError(5, "in use")
            return real(a, b)

        with mock.patch.object(modops.os, "replace", failing):
            code, stage, _ = self.cli("restore-local", "--src", str(self.dest), "--only", "Local A", "--force", "--apply", mo2=fresh)
        self.assertEqual((code, stage["findings"][-1]["code"]), (1, "RESTORE_FAILED"))
        self.assertEqual((fresh / "mods" / "Local A" / "mine.txt").read_text(encoding="utf-8"), "owner")  # put back
        self.assertEqual([p.name for p in (fresh / "mods").iterdir() if p.name.startswith(".modops")], [])  # no staging left


class BackupRoundTwoTests(BackupCase):
    """Regressions for the defects the second review (same day) reproduced against the first rewrite."""

    def junction(self, link, target):
        import _winapi
        _winapi.CreateJunction(str(target), str(link))

    def bump(self, path, data):
        path.write_bytes(data)
        os.utime(path, ns=(time.time_ns(), time.time_ns() + 10**9))

    def test_the_last_good_copy_survives_an_interrupted_run_and_a_failed_retry(self):
        self.backup("--apply")
        a = self.mo2 / "mods" / "Local A" / "a.esp"
        self.bump(a, b"A2")
        real = modops.copy_verified
        with mock.patch.object(modops, "copy_verified", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.backup("--apply")
        entry = self.manifest()["mods"]["Local A"]
        self.assertEqual((entry["missing"], sorted(entry["stale"])), (["a.esp"], ["a.esp"]))

        def locked(s, d, **k):
            if s.endswith("a.esp"):
                raise PermissionError(13, "locked")
            return real(s, d, **k)

        with mock.patch.object(modops, "copy_verified", locked):
            code, stage, _ = self.backup("--apply")
        self.assertEqual(code, 0)
        self.assertEqual((self.dest / "mods" / "Local A" / "a.esp").read_bytes(), b"A")  # the last good copy
        self.assertIn("a.esp", self.manifest()["mods"]["Local A"]["files"])
        self.assertEqual([f["code"] for f in self.backup("--verify")[1]["findings"]], [])
        self.backup("--apply")
        self.assertEqual((self.dest / "mods" / "Local A" / "a.esp").read_bytes(), b"A2")

    def test_names_compare_like_ntfs_not_casefold(self):
        self.assertEqual(modops.name_key("Straße"), "STRAßE")
        self.assertNotEqual(modops.name_key("Straße Mod"), modops.name_key("Strasse Mod"))
        for name in ("Straße Mod", "Strasse Mod"):
            (self.mo2 / "mods" / name).mkdir()
            (self.mo2 / "mods" / name / f"{name}.esp").write_text(name, encoding="utf-8")
        (self.mo2 / "profiles" / "QA" / "modlist.txt").write_text("+Straße Mod\n+Strasse Mod\n", encoding="utf-8", newline="")
        self.assertEqual(self.backup("--apply")[0], 0)
        self.assertEqual(self.backup("--apply")[0], 0)
        self.assertEqual([f["code"] for f in self.backup("--verify")[1]["findings"]], [])
        self.assertEqual(sorted(self.manifest()["mods"]), ["Strasse Mod", "Straße Mod"])

    def test_one_folder_under_two_spellings_is_backed_up_once(self):
        other = self.mo2 / "profiles" / "Formal"
        other.mkdir()
        (other / "modlist.txt").write_bytes(b"+local a\r\n")
        code, stage, _ = self.cli("backup-local", "--dest", str(self.dest), "--profile", "QA", "Formal", "--apply")
        self.assertEqual(code, 0)
        self.assertIn("BACKUP_NAME_CASE", [f["code"] for f in stage["findings"]])
        self.assertEqual(self.cli("backup-local", "--dest", str(self.dest), "--profile", "QA", "Formal", "--verify")[0], 0)

    def test_links_fail_closed_in_the_backup_and_count_as_missing_in_the_source(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "precious.txt").write_text("keep", encoding="utf-8")
        self.junction(self.mo2 / "mods" / "Local A" / "linked", outside)
        code, stage, _ = self.backup("--apply")
        self.assertEqual(code, 0)
        entry = self.manifest()["mods"]["Local A"]
        self.assertIn("linked", entry["missing"])
        self.assertIn("BACKUP_SOURCE_LINK", [f["code"] for f in stage["findings"]])
        fresh = make_mo2(self.tmp / "fresh", profiles={"QA": {"modlist": ""}})
        self.assertIn("RESTORE_INCOMPLETE", [f["code"] for f in self.cli("restore-local", "--src", str(self.dest), "--apply", mo2=fresh)[1]["findings"]])
        self.junction(self.dest / "mods" / "Local A" / "evil", outside)
        code, stage, _ = self.backup("--apply")
        self.assertEqual((code, stage["findings"][-1]["code"]), (1, "BACKUP_DEST_LINK"))
        self.assertTrue((outside / "precious.txt").is_file())

    def test_restore_edge_cases(self):
        self.backup("--apply")
        m = self.manifest()
        m["mods"]["Local A"]["missing"] = ["textures/t.dds"]
        del m["mods"]["Local A"]["files"]["textures/t.dds"]
        (self.dest / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
        # the live folder is more complete than the incomplete backup: nothing to do, even with --force
        code, stage, out = self.cli("restore-local", "--src", str(self.dest), "--allow-incomplete", "--force", "--apply")
        self.assertIn("Local A: already complete", out)
        self.assertTrue((self.mo2 / "mods" / "Local A" / "textures" / "t.dds").is_file())
        fresh = make_mo2(self.tmp / "fresh", profiles={"QA": {"modlist": ""}})
        (fresh / "mods" / ".modops-restore-dead0000").mkdir()
        code, stage, _ = self.cli("restore-local", "--src", str(self.dest), "--only", "Local A", "local a", "--allow-incomplete",
                                  "--apply", mo2=fresh)
        codes = [f["code"] for f in stage["findings"]]
        self.assertEqual((codes.count("RESTORE_INCOMPLETE"), "RESTORE_LEFTOVER_REMOVED" in codes, "RESTORE_REPLACED" in codes), (1, True, False))
        not_mo2 = self.tmp / "NotMO2"
        (not_mo2 / "mods").mkdir(parents=True)
        self.assertEqual(self.cli("restore-local", "--src", str(self.dest), "--apply", mo2=not_mo2)[1]["findings"][-1]["code"], "MO2_NOT_FOUND")

    def test_a_failed_rollback_escalates_and_names_the_folder(self):
        self.backup("--apply")
        fresh = make_mo2(self.tmp / "fresh", profiles={"QA": {"modlist": ""}})
        (fresh / "mods" / "Local A").mkdir()
        (fresh / "mods" / "Local A" / "mine.txt").write_text("owner", encoding="utf-8")
        real = os.replace

        def failing(a, b):  # the swap and the move back fail; the part files inside staging still land
            if os.path.basename(str(a)).startswith(".modops-restore-") or ("replaced" in str(a) and str(b).endswith("Local A")):
                raise PermissionError(5, "in use")
            return real(a, b)

        with mock.patch.object(modops.os, "replace", failing):
            code, stage, _ = self.cli("restore-local", "--src", str(self.dest), "--only", "Local A", "--force", "--apply", mo2=fresh)
        self.assertEqual((code, stage["status"]), (5, "ROLLBACK_FAILED"))
        failed = next(f for f in stage["findings"] if f["code"] == "RESTORE_ROLLBACK_FAILED")
        self.assertIn("replaced", failed["detail"])
        self.assertTrue(list((fresh / "mods").glob(".modops-restore-*")))  # the verified copy is kept, not deleted

    def test_unreadable_files_do_not_crash_verify_or_restore(self):
        self.backup("--apply")
        real = modops.sha256_file

        def denied(p):
            if str(p).endswith("a.esp"):
                raise PermissionError(13, "denied")
            return real(p)

        with mock.patch.object(modops, "sha256_file", denied):
            code, stage, out = self.backup("--verify")
            self.assertEqual((code, [f["code"] for f in stage["findings"]]), (1, ["BACKUP_FILE_UNREADABLE"]))
            self.assertIn("files checked", out)
            fresh = make_mo2(self.tmp / "fresh", profiles={"QA": {"modlist": ""}})
            (fresh / "mods" / "Local A").mkdir()
            (fresh / "mods" / "Local A" / "a.esp").write_text("A", encoding="utf-8")
            code, stage, _ = self.cli("restore-local", "--src", str(self.dest), "--apply", mo2=fresh)
        self.assertIn("RESTORE_CONFLICT", [f["code"] for f in stage["findings"]])
        self.assertTrue((fresh / "mods" / "CHT Pack").is_dir())  # the rest still restored


class BackupRoundThreeTests(BackupCase):
    """Regressions for the third review of the same day."""

    def bump(self, path, data):
        path.write_bytes(data)
        os.utime(path, ns=(time.time_ns(), time.time_ns() + 10**9))

    @unittest.skipUnless(os.name == "nt", "NTFS names")
    def test_name_key_is_the_ntfs_upcase_table(self):
        self.assertNotEqual(modops.name_key("Local ı"), modops.name_key("Local i"))  # dotless i: two folders on NTFS
        self.assertNotEqual(modops.name_key("µ"), modops.name_key("Μ"))  # micro sign and capital mu
        self.assertEqual(modops.name_key("ᾳ"), modops.name_key("ᾼ"))  # alpha with ypogegrammeni: one folder
        self.assertEqual(modops.name_key("Textures/T.dds"), modops.name_key("textures/t.DDS"))

    def test_an_emptied_mod_keeps_its_backup(self):
        self.backup("--apply")
        for f in (self.mo2 / "mods" / "Local A").rglob("*"):
            if f.is_file():
                f.unlink()
        code, stage, _ = self.backup("--apply")
        self.assertIn("BACKUP_SOURCE_EMPTY", [f["code"] for f in stage["findings"]])
        self.assertEqual(len(self.manifest()["mods"]["Local A"]["files"]), 2)
        self.assertTrue((self.dest / "mods" / "Local A" / "a.esp").is_file())

    def test_older_copies_restore_only_when_allowed_and_are_named(self):
        self.backup("--apply")
        self.bump(self.mo2 / "mods" / "Local A" / "a.esp", b"A2")
        with mock.patch.object(modops, "copy_verified", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.backup("--apply")
        fresh = make_mo2(self.tmp / "fresh", profiles={"QA": {"modlist": ""}})
        code, stage, _ = self.cli("restore-local", "--src", str(self.dest), "--only", "Local A", "--allow-incomplete", "--apply", mo2=fresh)
        codes = [f["code"] for f in stage["findings"]]
        self.assertIn("RESTORE_OLDER_COPY", codes)
        self.assertNotIn("RESTORE_INCOMPLETE", codes)  # every gap was filled by its older copy
        self.assertEqual((fresh / "mods" / "Local A" / "a.esp").read_bytes(), b"A")

    def test_a_locked_file_in_the_backup_does_not_stop_the_run(self):
        self.backup("--apply")
        (self.mo2 / "mods" / "Local A" / "textures" / "t.dds").unlink()
        real = modops.remove_tree

        def locked(path):
            if path.endswith("t.dds"):
                raise PermissionError(32, "in use by another process")
            return real(path)

        with mock.patch.object(modops, "remove_tree", locked):
            code, stage, _ = self.backup("--apply")
        self.assertEqual(code, 0)
        self.assertIn("BACKUP_SWEEP_SKIPPED", [f["code"] for f in stage["findings"]])
        self.backup("--apply")  # the next run retries and removes it
        self.assertFalse((self.dest / "mods" / "Local A" / "textures" / "t.dds").exists())

    def test_empty_folders_come_back_and_failed_restores_leave_no_staging(self):
        (self.mo2 / "mods" / "Local A" / "SKSE" / "Plugins" / "MyPlugin").mkdir(parents=True)
        self.backup("--apply")
        fresh = make_mo2(self.tmp / "fresh", profiles={"QA": {"modlist": ""}})
        self.cli("restore-local", "--src", str(self.dest), "--only", "Local A", "--apply", mo2=fresh)
        self.assertTrue((fresh / "mods" / "Local A" / "SKSE" / "Plugins" / "MyPlugin").is_dir())
        (self.dest / "mods" / "CHT Pack" / "interface" / "translations" / "x_chinese.txt").write_text("corrupt", encoding="utf-8")
        code, stage, _ = self.cli("restore-local", "--src", str(self.dest), "--only", "CHT Pack", "--apply", mo2=fresh)
        self.assertEqual((code, stage["findings"][-1]["code"]), (1, "RESTORE_FAILED"))
        self.assertEqual(list((fresh / "mods").glob(".modops-restore-*")), [])
        (fresh / "mods" / ".modops-restore-dead0000").mkdir()
        self.cli("restore-local", "--src", str(self.dest), mo2=fresh)  # a dry run deletes nothing
        self.assertTrue((fresh / "mods" / ".modops-restore-dead0000").is_dir())

    def test_ctrl_c_between_the_two_renames_puts_the_owner_folder_back(self):
        self.backup("--apply")
        fresh = make_mo2(self.tmp / "fresh", profiles={"QA": {"modlist": ""}})
        (fresh / "mods" / "Local A").mkdir()
        (fresh / "mods" / "Local A" / "mine.txt").write_text("owner", encoding="utf-8")
        real = os.replace

        def interrupted(a, b):
            if os.path.basename(str(a)).startswith(".modops-restore-"):
                raise KeyboardInterrupt
            return real(a, b)

        with mock.patch.object(modops.os, "replace", interrupted):
            with self.assertRaises(KeyboardInterrupt):
                self.cli("restore-local", "--src", str(self.dest), "--only", "Local A", "--force", "--apply", mo2=fresh)
        self.assertEqual((fresh / "mods" / "Local A" / "mine.txt").read_text(encoding="utf-8"), "owner")

    def test_a_missing_folder_counts_as_a_gap_when_the_target_is_more_complete(self):
        self.backup("--apply")
        m = self.manifest()
        m["mods"]["Local A"]["missing"] = ["textures"]
        del m["mods"]["Local A"]["files"]["textures/t.dds"]
        (self.dest / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
        out = self.cli("restore-local", "--src", str(self.dest), "--allow-incomplete", "--force", "--apply")[2]
        self.assertIn("Local A: already complete", out)


class BackupRoundFourTests(BackupCase):
    """Regressions for the fourth review of the same day."""

    def bump(self, path, data):
        path.write_bytes(data)
        os.utime(path, ns=(time.time_ns(), time.time_ns() + 10**9))

    def interrupted_update(self, after_copies=0):
        """Back up, change both Local A files, then stop the next run after `after_copies` real copies."""
        self.backup("--apply")
        self.bump(self.mo2 / "mods" / "Local A" / "a.esp", b"A2")
        self.bump(self.mo2 / "mods" / "Local A" / "textures" / "t.dds", b"T2")
        real, calls = modops.copy_verified, {"n": 0}

        def stop(*a, **k):
            calls["n"] += 1
            if calls["n"] > after_copies:
                raise KeyboardInterrupt
            return real(*a, **k)

        with mock.patch.object(modops, "copy_verified", stop):
            with self.assertRaises(KeyboardInterrupt):
                self.backup("--apply")

    def test_an_emptied_mod_with_only_stale_copies_keeps_them(self):
        self.interrupted_update()
        for f in (self.mo2 / "mods" / "Local A").rglob("*"):
            if f.is_file():
                f.unlink()
        code, stage, _ = self.backup("--apply")
        self.assertIn("BACKUP_SOURCE_EMPTY", [f["code"] for f in stage["findings"]])
        self.assertEqual(len(self.files_on_disk("Local A")), 2)

    def files_on_disk(self, name):
        return sorted(modops.tree_files(self.dest / "mods" / name))

    def test_a_replaced_guarded_copy_is_recorded_at_once(self):
        self.interrupted_update(after_copies=1)  # a.esp replaced by its new copy, then Ctrl+C
        entry = self.manifest()["mods"]["Local A"]
        self.assertIn("a.esp", entry["files"])  # saved right after the guarded copy was replaced
        modops.shutil.rmtree(self.mo2 / "mods" / "Local A")  # the mod vanishes
        self.backup("--apply")
        self.assertEqual((self.dest / "mods" / "Local A" / "a.esp").read_bytes(), b"A2")
        self.assertEqual((self.dest / "mods" / "Local A" / "textures" / "t.dds").read_bytes(), b"T" * 100)  # the old copy

    def test_a_rewritten_backup_copy_is_copied_again(self):
        self.backup("--apply")
        copy = self.dest / "mods" / "Local A" / "a.esp"
        copy.write_bytes(b"X")  # same size, new time
        self.assertIn("to copy: 1 files", self.backup("--apply")[2])
        self.assertEqual(copy.read_bytes(), b"A")

    def test_an_unreadable_stale_copy_keeps_its_guard(self):
        self.interrupted_update()
        modops.shutil.rmtree(self.mo2 / "mods" / "Local A")
        real = modops.sha256_file

        def locked(p):
            if str(p).endswith("a.esp"):
                raise PermissionError(32, "in use")
            return real(p)

        with mock.patch.object(modops, "sha256_file", locked):
            self.backup("--apply")
        self.assertIn("a.esp", self.manifest()["mods"]["Local A"]["stale"])
        self.backup("--apply")
        self.assertEqual((self.dest / "mods" / "Local A" / "a.esp").read_bytes(), b"A")

    def test_names_outside_the_bmp_stay_apart(self):
        self.assertNotEqual(modops.name_key("Patch \U00010428"), modops.name_key("Patch \U00010400"))

    def restore_setup(self):
        self.backup("--apply")
        fresh = make_mo2(self.tmp / "fresh", profiles={"QA": {"modlist": ""}})
        (fresh / "mods" / "Local A").mkdir()
        (fresh / "mods" / "Local A" / "mine.txt").write_text("owner", encoding="utf-8")
        return fresh

    def test_a_second_interrupt_during_the_rollback_still_escalates(self):
        fresh, real = self.restore_setup(), os.replace

        def failing(a, b):
            if os.path.basename(str(a)).startswith(".modops-restore-"):
                raise PermissionError(5, "in use")
            if "replaced" in str(a):
                raise KeyboardInterrupt
            return real(a, b)

        out = self.tmp / "stage.json"
        with mock.patch.object(modops.os, "replace", failing), fake_tasklist(""), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(KeyboardInterrupt):
                run(["--mo2", str(fresh), "--rules", str(self.rules), "--report", str(out), "restore-local", "--src", str(self.dest),
                     "--only", "Local A", "--force", "--apply"])
        stage = json.loads(out.read_text(encoding="utf-8"))
        failed = next(f for f in stage["findings"] if f["code"] == "RESTORE_ROLLBACK_FAILED")
        self.assertIn("replaced", failed["detail"])
        self.assertTrue(list((fresh / "mods").glob(".modops-restore-*")))

    def test_an_interrupt_after_the_swap_names_the_old_folder(self):
        fresh, real = self.restore_setup(), os.replace

        def swap_then_stop(a, b):
            real(a, b)
            if os.path.basename(str(a)).startswith(".modops-restore-"):
                raise KeyboardInterrupt

        out = self.tmp / "stage.json"
        with mock.patch.object(modops.os, "replace", swap_then_stop), fake_tasklist(""), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(KeyboardInterrupt):
                run(["--mo2", str(fresh), "--rules", str(self.rules), "--report", str(out), "restore-local", "--src", str(self.dest),
                     "--only", "Local A", "--force", "--apply"])
        stage = json.loads(out.read_text(encoding="utf-8"))
        self.assertTrue(any(f["code"] == "RESTORE_REPLACED" and "replaced" in f["detail"] for f in stage["findings"]))

    def test_complete_means_older_copies_and_empty_folders_too(self):
        (self.mo2 / "mods" / "Local A" / "SKSE" / "Plugins" / "MyPlugin").mkdir(parents=True)
        self.interrupted_update()
        (self.mo2 / "mods" / "Local A" / "a.esp").unlink()
        code, stage, out = self.cli("restore-local", "--src", str(self.dest), "--only", "Local A", "--allow-incomplete")
        self.assertIn("RESTORE_CONFLICT", [f["code"] for f in stage["findings"]])  # the backup still holds a.esp
        (self.mo2 / "mods" / "Local A" / "SKSE" / "Plugins" / "MyPlugin").rmdir()
        self.bump(self.mo2 / "mods" / "Local A" / "a.esp", b"A")
        entry = self.manifest()["mods"]["Local A"]
        self.assertFalse(modops.restore_identical(self.mo2 / "mods" / "Local A", entry))  # its empty folder is gone


if __name__ == "__main__":
    unittest.main()
