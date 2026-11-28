"""T25 offline start-of-run redundancy check: retention, protection, fallback, ownership."""
import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2

import modops_lean
import modops_overwrite

DAY = 86400


def touch(path, data=b"x", age=0):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    if age:
        stamp = time.time() - age
        os.utime(path, (stamp, stamp))
    return path


class LeanBase(FakeMO2):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        self.temp_dir = self.base / "temp"
        self.temp_dir.mkdir()
        self.runner = self.base / "runner"
        self.runner.mkdir()
        self.ctx.backup.mkdir(parents=True, exist_ok=True)
        (self.base / "catalog.json").write_text(
            json.dumps({"entries": []}), encoding="utf-8")

    def lean(self, **kwargs):
        kwargs.setdefault("runner_dir", self.runner)
        kwargs.setdefault("temp_dir", self.temp_dir)
        kwargs.setdefault("entries", [])
        return modops_lean.run(self.ctx, **kwargs)

    def names(self, folder):
        return sorted(p.name for p in folder.iterdir())


class QaEvidenceTests(LeanBase, unittest.TestCase):
    def runs(self, count, pass_at=None):
        root = self.ctx.profile_dir / "modops-worldqa"
        for index in range(count):
            name = f"20261101-0000{index:02d}"
            touch(root / name / "shot.png")
            status = "PASS" if index == pass_at else "UNVERIFIED"
            (root / name / "modops-world.json").write_text(
                json.dumps({"status": status}), encoding="utf-8")
        return root

    def test_keeps_newest_three_and_the_newest_pass(self):
        root = self.runs(8, pass_at=1)
        report = self.lean()
        self.assertEqual(["20261101-000001", "20261101-000005", "20261101-000006",
                          "20261101-000007"], self.names(root))
        self.assertEqual(4, len([r for r in report["removed"] if r["rule"] == "qa_evidence"]))
        self.assertEqual(8, report["removed_files"])

    def test_without_pass_keeps_three(self):
        root = self.runs(5)
        self.lean()
        self.assertEqual(3, len(self.names(root)))

    def test_other_entries_in_the_folder_are_not_touched(self):
        root = self.runs(5)
        touch(root / "notes.txt")
        touch(root / "20261101-0000AB" / "a.png")
        self.lean()
        self.assertIn("notes.txt", self.names(root))
        self.assertIn("20261101-0000AB", self.names(root))

    def test_worldqa_prune_runs_keeps_the_pass_too(self):
        import modops_worldqa
        root = self.runs(6, pass_at=0)
        modops_worldqa.prune_runs(self.ctx.profile_dir, 3)
        self.assertIn("20261101-000000", self.names(root))
        self.assertEqual(4, len(self.names(root)))


class BackupTests(LeanBase, unittest.TestCase):
    def make(self, prefix, count):
        out = []
        for index in range(count):
            folder = self.ctx.backup / f"{prefix}-20261101T0000{index:02d}Z-aaaa{index:02d}"
            touch(folder / "manifest.json")
            out.append(folder)
        return out

    def test_snapshots_keep_three_and_saves_keep_five(self):
        snaps = self.make("snapshot", 6)
        saves = self.make("saves", 8)
        report = self.lean()
        self.assertEqual([p.exists() for p in snaps], [False] * 3 + [True] * 3)
        self.assertEqual([p.exists() for p in saves], [False] * 3 + [True] * 5)
        self.assertEqual(3, report["kept"]["snapshots"])
        self.assertEqual(5, report["kept"]["save_backups"])

    def test_receipt_referenced_snapshot_is_kept(self):
        snaps = self.make("snapshot", 6)
        (self.ctx.profile_dir / "modops-tune.json").write_text(
            json.dumps({"snapshot": str(snaps[0])}), encoding="utf-8")
        self.lean()
        self.assertTrue(snaps[0].exists())
        self.assertFalse(snaps[1].exists())

    def test_current_launch_backup_is_never_deleted(self):
        saves = self.make("saves", 8)
        budget = mock.Mock(backup=saves[0])
        self.ctx._go_launch_budget = budget
        self.lean()
        self.assertTrue(saves[0].exists())
        self.assertFalse(saves[1].exists())

    def test_explicit_protect_and_in_flight_snapshots_survive(self):
        snaps = self.make("snapshot", 6)
        self.ctx._extra_snapshots = [snaps[1]]
        self.lean(protect=[snaps[0]])
        self.assertTrue(snaps[0].exists() and snaps[1].exists())
        self.assertFalse(snaps[2].exists())

    def test_real_saves_and_unrelated_backup_folders_are_untouched(self):
        saves_dir = self.ini / "Saves"
        touch(saves_dir / "Save1.ess")
        touch(self.ctx.profile_dir / "saves" / "Save2.ess")
        other = touch(self.ctx.backup / "keep-me" / "a.txt")
        self.make("saves", 9)
        self.lean()
        self.assertTrue((saves_dir / "Save1.ess").is_file())
        self.assertTrue((self.ctx.profile_dir / "saves" / "Save2.ess").is_file())
        self.assertTrue(other.is_file())

    def test_prune_uses_the_same_retention(self):
        self.make("saves", 7)
        import modops
        _keep, _ka, victims = modops._prune_plan(self.ctx, [], True)
        self.assertEqual(2, len(victims["backups"]))


class RunnerAndTempTests(LeanBase, unittest.TestCase):
    def test_runner_keeps_newest_twenty_runs_and_their_pairs(self):
        for index in range(25):
            stem = f"run-20261101-{index:06d}"
            touch(self.runner / (stem + ".log"), age=(100 - index) * 60)
            touch(self.runner / (stem + ".exit"), age=(100 - index) * 60)
        touch(self.runner / "runner.log")
        (self.runner / "retired").mkdir()
        report = self.lean()
        left = self.names(self.runner)
        self.assertEqual(42, len(left))
        self.assertIn("runner.log", left)
        self.assertIn("retired", left)
        self.assertNotIn("run-20261101-000000.log", left)
        self.assertNotIn("run-20261101-000004.exit", left)
        self.assertIn("run-20261101-000005.log", left)
        self.assertEqual(20, report["kept"]["runner_runs"])

    def test_missing_runner_folder_is_skipped(self):
        report = self.lean(runner_dir=self.base / "absent")
        self.assertNotIn("runner_runs", report["kept"])

    def test_default_runner_only_for_the_real_install(self):
        self.assertIsNone(modops_lean.default_runner(self.ctx))

    def test_default_runner_is_the_configured_service_queue(self):
        self.ctx.local_settings = {"service": {"queue": str(self.runner)}}
        self.assertEqual(self.runner, modops_lean.default_runner(self.ctx))

    def test_stale_toolkit_temp_folders_only(self):
        old = touch(self.temp_dir / "fresh-bootstrap-1" / "a.bin", age=3 * DAY)
        old_mod = touch(self.temp_dir / "modops-xyz" / "a.bin", age=2 * DAY)
        new = touch(self.temp_dir / "modops-new" / "a.bin")
        foreign = touch(self.temp_dir / "other-old" / "a.bin", age=9 * DAY)
        plain = touch(self.temp_dir / "modops-file.txt", age=9 * DAY)
        for folder in (old.parent, old_mod.parent, foreign.parent):
            stamp = time.time() - 3 * DAY
            os.utime(folder, (stamp, stamp))
        self.lean()
        self.assertFalse(old.parent.exists() or old_mod.parent.exists())
        self.assertTrue(new.exists() and foreign.exists() and plain.exists())


class OwnershipAndFailureTests(LeanBase, unittest.TestCase):
    def test_nothing_outside_owned_roots_is_deleted(self):
        outside = touch(self.base / "outside" / "run-20200101-000000.log", age=99 * DAY)
        mod_file = touch(self.mo2 / "mods" / "Real Mod" / "a.esp")
        game_file = touch(self.game / "Data" / "x.esp", age=99 * DAY)
        self.lean()
        self.assertTrue(outside.exists() and mod_file.exists() and game_file.exists())

    def test_remove_refuses_paths_outside_root_and_links(self):
        state = modops_lean._Run(False)
        victim = touch(self.base / "elsewhere" / "f.txt")
        self.assertFalse(state.remove(victim, self.ctx.backup, "x"))
        self.assertTrue(victim.exists())
        self.assertEqual("OUTSIDE_OWNED_ROOT", state.failed[0]["error"])
        self.assertFalse(state.remove(self.ctx.backup, self.ctx.backup, "x"))

    def test_locked_backup_is_reported_and_run_continues(self):
        folder = self.ctx.backup / "snapshot-20261101T000001Z-aaaaaa"
        touch(folder / "manifest.json")
        for index in range(2, 6):
            touch(self.ctx.backup / f"snapshot-20261101T00000{index}Z-aaaaaa" / "m.json")
        with mock.patch("modops_lean.shutil.rmtree", side_effect=PermissionError("locked")):
            report = self.lean()
        self.assertTrue(folder.exists())
        self.assertEqual("PermissionError", report["failed"][0]["error"])
        self.assertEqual(0, report["removed_files"])

    def test_dry_run_deletes_nothing_and_writes_no_report(self):
        for index in range(6):
            touch(self.ctx.backup / f"saves-20261101T00000{index}Z-aaaaaa" / "m.json")
        report = self.lean(dry=True)
        self.assertEqual(6, len(self.names(self.ctx.backup)))
        self.assertEqual(1, report["removed_files"])
        self.assertFalse((self.ctx.profile_dir / "modops-lean.json").exists())

    def test_report_and_summary_line(self):
        for index in range(7):
            touch(self.ctx.backup / f"saves-20261101T00000{index}Z-aaaaaa" / "m.json", b"y" * 10)
        with mock.patch("builtins.print") as printed:
            self.lean()
        line = [c.args[0] for c in printed.call_args_list if c.args][0]
        self.assertTrue(line.startswith("[lean] removed 2 files ("))
        self.assertIn("kept ", line)
        data = json.loads((self.ctx.profile_dir / "modops-lean.json").read_text(encoding="utf-8"))
        self.assertEqual(modops_lean.SCHEMA, data["schema"])
        self.assertEqual(2, data["removed_files"])

    def test_empty_mod_folders_are_removed_but_catalogued_ones_and_separators_stay(self):
        mods = self.mo2 / "mods"
        (mods / "Empty Orphan").mkdir()
        (mods / "Catalogued Empty").mkdir()
        (mods / "Has File").mkdir()
        touch(mods / "Has File" / "meta.ini")
        (mods / "Block_separator").mkdir()
        entries = [self.entry("Catalogued Empty")]
        self.lean(entries=entries)
        self.assertEqual(["Block_separator", "Catalogued Empty", "Has File"], self.names(mods))


class ListedEmptyModTests(LeanBase, unittest.TestCase):
    def test_empty_folder_listed_in_a_modlist_is_kept(self):
        mods = self.mo2 / "mods"
        (mods / "Listed Empty").mkdir()
        (mods / "Unlisted Empty").mkdir()
        (self.ctx.profile_dir / "modlist.txt").write_text("+Listed Empty\n", encoding="utf-8")
        self.lean()
        self.assertEqual(["Listed Empty"], self.names(mods))


class OverwriteDeletionTests(LeanBase, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.overwrite = self.mo2 / "overwrite"
        self.entries = [self.entry("Pandora Output", kind="generated")]
        (self.mo2 / "mods" / "Pandora Output").mkdir(parents=True)

    def put(self, rel, data=b"x"):
        return touch(self.overwrite / rel, data)

    def test_regenerable_file_is_deleted_without_a_quarantine_mod(self):
        behavior = self.put("meshes/actors/character/behaviors/a.hkx")
        result = modops_overwrite.quarantine(self.ctx, self.entries)
        self.assertFalse(behavior.exists())
        self.assertEqual(1, len(result["deleted"]))
        self.assertTrue(result["regenerate"])
        self.assertFalse((self.mo2 / "mods" / modops_overwrite.QUARANTINE_MOD).exists())

    def test_locked_file_falls_back_to_quarantine(self):
        locked = self.put("meshes/actors/character/behaviors/a.hkx", b"old")
        real_unlink = Path.unlink

        def unlink(path, *a, **k):
            if path == locked:
                raise PermissionError("locked")
            return real_unlink(path, *a, **k)

        with mock.patch.object(Path, "unlink", unlink):
            result = modops_overwrite.quarantine(self.ctx, self.entries)
        self.assertEqual([], result["deleted"])
        self.assertEqual(["meshes/actors/character/behaviors/a.hkx"], result["moved"])
        stored = (self.mo2 / "mods" / modops_overwrite.QUARANTINE_MOD
                  / "meshes/actors/character/behaviors/a.hkx")
        self.assertEqual(b"old", stored.read_bytes())

    def test_user_config_moves_into_its_single_owning_mod(self):
        owner = self.mo2 / "mods" / "Fix Mod" / "SKSE" / "Plugins" / "Fix"
        owner.mkdir(parents=True)
        self.put("Data/SKSE/Plugins/Fix/Settings.ini", b"edited")
        result = modops_overwrite.quarantine(self.ctx, self.entries)
        self.assertEqual(["Data/SKSE/Plugins/Fix/Settings.ini"], result["adopted"])
        self.assertEqual(b"edited", (owner / "Settings.ini").read_bytes())
        self.assertFalse((self.mo2 / "mods" / modops_overwrite.QUARANTINE_MOD).exists())

    def test_user_config_with_two_owners_or_existing_target_is_quarantined(self):
        for name in ("Mod A", "Mod B"):
            (self.mo2 / "mods" / name / "SKSE" / "Plugins" / "Fix").mkdir(parents=True)
        self.put("Data/SKSE/Plugins/Fix/Settings.ini", b"edited")
        result = modops_overwrite.quarantine(self.ctx, self.entries)
        self.assertEqual(1, len(result["moved"]))
        self.assertEqual([], result["adopted"])

    def test_old_quarantine_entries_expire_and_empty_mod_disappears(self):
        folder = self.mo2 / "mods" / modops_overwrite.QUARANTINE_MOD
        old = touch(folder / "Data/SKSE/Plugins/a.ini", b"o")
        fresh = touch(folder / "Data/SKSE/Plugins/b.ini", b"n")
        (folder / "meta.ini").write_text("[General]\n", encoding="utf-8")
        now = time.time()
        modops_overwrite._write_receipt(folder / modops_overwrite.RECEIPT, {
            "schema": modops_overwrite.SCHEMA, "files": [
                {"path": "a", "stored_as": "Data/SKSE/Plugins/a.ini", "at": now - 40 * DAY},
                {"path": "b", "stored_as": "Data/SKSE/Plugins/b.ini", "at": now - 1 * DAY}]})
        report = self.lean()
        self.assertFalse(old.exists())
        self.assertTrue(fresh.exists())
        self.assertEqual(1, report["overwrite_quarantine"]["files"])
        modops_overwrite._write_receipt(folder / modops_overwrite.RECEIPT, {
            "schema": modops_overwrite.SCHEMA, "files": [
                {"path": "b", "stored_as": "Data/SKSE/Plugins/b.ini", "at": now - 99 * DAY}]})
        report = self.lean()
        self.assertTrue(report["overwrite_quarantine"]["mod_removed"])
        self.assertFalse(folder.exists())

    def test_legacy_entry_without_timestamp_is_kept_and_stamped(self):
        folder = self.mo2 / "mods" / modops_overwrite.QUARANTINE_MOD
        kept = touch(folder / "x.ini")
        modops_overwrite._write_receipt(folder / modops_overwrite.RECEIPT, {
            "schema": modops_overwrite.SCHEMA,
            "files": [{"path": "x.ini", "stored_as": "x.ini"}]})
        self.lean()
        self.assertTrue(kept.exists())
        receipt = json.loads((folder / modops_overwrite.RECEIPT).read_text(encoding="utf-8"))
        self.assertIn("at", receipt["files"][0])


class WiringTests(LeanBase, unittest.TestCase):
    def test_orphans_are_reported_not_deleted(self):
        archive = touch(self.ctx.downloads / "Old Mod-1.0.zip", b"z" * 2048)
        (self.mo2 / "mods" / "Unknown Mod").mkdir()
        touch(self.mo2 / "mods" / "Unknown Mod" / "a.esp")
        report = self.lean()
        self.assertTrue(archive.exists())
        self.assertTrue((self.mo2 / "mods" / "Unknown Mod" / "a.esp").exists())
        self.assertEqual([{"name": "Old Mod-1.0.zip", "bytes": 2048}],
                         report["orphans_reported"]["archives"])
        self.assertIn("Unknown Mod", report["orphans_reported"]["mods"])

    def test_go_and_update_call_lean_before_other_stages(self):
        text = (Path(modops_lean.__file__).parent / "modops.py").read_text(encoding="utf-8")
        go = text[text.index("def run_go("):]
        self.assertLess(go.index("modops_lean.run("), go.index("_go_verify_record(args)\n    ctx._go_report_writable"))
        upd = text[text.index("def run_update("):]
        self.assertLess(upd.index("modops_lean.run("), upd.index("detect_updates(ctx"))


if __name__ == "__main__":
    unittest.main()
