"""F9 bare-PC preflight, refusals and resumable owner-download wait.

Reuses the offline fresh-bootstrap fixture: fake registry/Defender/pagefile
probes, temporary folders, no network, installer, MO2 or game launch.
"""
import contextlib
import io
import json
import unittest

from fixture import ROOT  # noqa: F401  (puts tools/ on sys.path)
import modops_bootstrap as boot
import test_fresh_bootstrap as fresh


class _Case(unittest.TestCase):
    def setUp(self):
        fresh.FreshBootstrapOffline.setUp(self)

    seed_skse = fresh.FreshBootstrapOffline.seed_skse

    def bootstrap(self, project=None):
        return boot.Bootstrap(project or self.project, ops=self.ops, pins=self.pins, profile="Smoke")

    def prepare(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            receipt = self.bootstrap().prepare()
        return receipt, out.getvalue()

    def row(self, receipt, check):
        return next(row for row in receipt["preflight"] if row["check"] == check)

    def write_settings(self, **values):
        path = self.project / "config" / "local-settings.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(values), encoding="utf-8")

    def actions(self):
        return [event[0] for event in self.ops.events]


class PreflightWarnings(_Case):
    def test_small_custom_pagefile_warns_with_owner_step_and_continues(self):
        self.ops.paging_files = ["C:\\pagefile.sys 4096 8192"]
        receipt, out = self.prepare()
        row = self.row(receipt, "pagefile")
        self.assertEqual("WARN", row["status"])
        self.assertIn("8192 MB, below 20480 MB", row["detail"])
        self.assertIn("[preflight] WARN pagefile", out)
        self.assertIn("sysdm.cpl", out)
        self.assertIn("System managed size", out)
        self.assertEqual("PROVISIONED", receipt["status"])

    def test_pagefile_classification(self):
        self.assertEqual("OK", boot.pagefile_status(["?:\\pagefile.sys"])[0])
        self.assertEqual("OK", boot.pagefile_status(["C:\\pagefile.sys 0 0"])[0])
        self.assertEqual("OK", boot.pagefile_status(["C:\\pagefile.sys 16384 20480"])[0])
        self.assertEqual("OK", boot.pagefile_status(["C:\\pagefile.sys 4096 10240", "D:\\pagefile.sys 4096 10240"])[0])
        self.assertEqual(("WARN", "no pagefile is configured"), boot.pagefile_status([""]))
        self.assertEqual("UNVERIFIED", boot.pagefile_status(None)[0])

    def test_folders_missing_from_defender_exclusions_warn_by_name(self):
        self.ops.exclusions = [str(self.game)]
        receipt, out = self.prepare()
        row = self.row(receipt, "defender_exclusions")
        self.assertEqual("WARN", row["status"])
        mo2 = (self.project / "MO2").resolve()
        self.assertIn(str(mo2), row["detail"])
        self.assertIn(str((self.project / "ModOps-Tools").resolve()), row["detail"])
        self.assertIn(str(mo2 / "downloads"), row["detail"])
        self.assertNotIn(str(self.game.resolve()) + ";", row["detail"] + ";")
        self.assertIn("Virus & threat protection > Manage settings > Exclusions", out)

    def test_unreadable_defender_list_is_unverified_with_owner_step(self):
        self.ops.exclusions = None
        receipt, out = self.prepare()
        row = self.row(receipt, "defender_exclusions")
        self.assertEqual("UNVERIFIED", row["status"])
        self.assertIn("administrator", row["detail"])
        self.assertIn("[preflight] UNVERIFIED defender_exclusions", out)

    def test_excluded_parent_folder_covers_every_folder(self):
        receipt, _ = self.prepare()
        self.assertEqual("OK", self.row(receipt, "defender_exclusions")["status"])

    def test_steam_auto_update_warns_unless_only_on_launch(self):
        receipt, out = self.prepare()
        row = self.row(receipt, "steam_auto_update")
        self.assertEqual("WARN", row["status"])
        self.assertIn("AutoUpdateBehavior=0", row["detail"])
        self.assertIn("Only update this game when I launch it", out)
        manifest = self.library / "steamapps" / "appmanifest_489830.acf"
        manifest.write_text('"AppState" { "appid" "489830" "installdir" "Skyrim Special Edition" '
                            '"AutoUpdateBehavior" "1" }', encoding="utf-8")
        receipt, _ = self.prepare()
        self.assertEqual("OK", self.row(receipt, "steam_auto_update")["status"])


class Refusals(_Case):
    def test_game_under_program_files_refused_with_steam_move_step(self):
        game = self.base / "Program Files (x86)" / "Steam" / "steamapps" / "common" / "Skyrim Special Edition"
        game.mkdir(parents=True)
        (game / "SkyrimSE.exe").write_bytes(b"synthetic")
        self.write_settings(game_root=str(game))
        with self.assertRaisesRegex(boot.BootstrapError, "Skyrim game folder is inside .*Program Files") as caught:
            self.bootstrap().prepare()
        self.assertIn("Settings > Storage", str(caught.exception))
        self.assertIn("choose Move", str(caught.exception))
        self.assertEqual({"game_root": str(game)},
                         json.loads((self.project / "config" / "local-settings.json").read_text()))

    def test_mo2_under_program_files_refused_with_move_step(self):
        self.write_settings(mo2_root=str(self.base / "Program Files" / "MO2"))
        with self.assertRaisesRegex(boot.BootstrapError, "MO2 folder is inside") as caught:
            self.bootstrap().prepare()
        self.assertIn("C:\\DBW", str(caught.exception))
        self.assertNotIn("snapshot", self.actions())

    def test_workshop_folder_under_program_files_refused(self):
        project = self.base / "Program Files" / "Dragon Break Workshop"
        project.mkdir(parents=True)
        with self.assertRaisesRegex(boot.BootstrapError, "Dragon Break Workshop folder is inside"):
            self.bootstrap(project).prepare()
        self.assertFalse((project / "config" / "local-settings.json").exists())

    def test_never_launched_game_asks_for_one_steam_launch(self):
        self.ops.registry_path = None
        with self.assertRaisesRegex(boot.BootstrapError, "never been started") as caught:
            self.bootstrap().prepare()
        self.assertIn("Only update this game when I launch it", str(caught.exception))
        self.assertIn("start it once (Play)", str(caught.exception))
        self.assertIn("quit, then start again", str(caught.exception))
        self.assertFalse(any(a in self.actions() for a in ("download", "snapshot", "consent")))

    def test_existing_inis_count_as_launched_without_registry(self):
        self.ops.registry_path = None
        docs = self.base / "Redirected Documents" / "My Games" / "Skyrim Special Edition"
        docs.mkdir(parents=True)
        (docs / "Skyrim.ini").write_bytes(b"[General]\n")
        receipt, _ = self.prepare()
        self.assertEqual("PROVISIONED", receipt["status"])

    def test_missing_dlc_master_refused_before_any_install(self):
        (self.game / "Data" / "Dragonborn.esm").unlink()
        (self.game / "Data" / "HearthFires.esm").unlink()
        with self.assertRaisesRegex(boot.BootstrapError, "masters are missing .*HearthFires.esm, Dragonborn.esm") as caught:
            self.bootstrap().prepare()
        self.assertIn("Verify integrity of game files", str(caught.exception))
        self.assertFalse(any(a in self.actions() for a in ("download", "snapshot", "consent")))
        self.assertFalse((self.game / "skse64_loader.exe").exists())


class RuntimeAndInis(_Case):
    def test_missing_vc_runtime_without_consent_names_official_package(self):
        self.ops.vc_consent = None
        with self.assertRaisesRegex(boot.BootstrapError, "owner action required") as caught:
            self.bootstrap().prepare()
        self.assertIn(boot.VC_RUNTIME_PAGE, str(caught.exception))
        self.assertIn(self.pins["artifacts"]["vcredist"]["url"], str(caught.exception))
        self.assertNotIn("installer", self.actions())
        self.assertNotIn(("download", self.pins["artifacts"]["vcredist"]["url"]), self.ops.events)

    def test_declined_vc_runtime_stops(self):
        self.ops.vc_consent = False
        with self.assertRaisesRegex(boot.BootstrapError, "installation was declined"):
            self.bootstrap().prepare()
        self.assertNotIn("installer", self.actions())

    def test_installed_vc_runtime_is_not_prompted_or_downloaded(self):
        self.ops.vc_installed = True
        receipt, _ = self.prepare()
        self.assertEqual("PROVISIONED", receipt["status"])
        self.assertFalse(any(a in self.actions() for a in ("consent", "installer", "signature")))

    def test_inis_created_from_game_defaults_after_snapshot(self):
        instance = self.bootstrap()
        instance.discover()
        instance.ensure_inis()
        docs = instance.context.ini
        self.assertEqual((self.game / "Skyrim_Default.ini").read_bytes(), (docs / "Skyrim.ini").read_bytes())
        self.assertEqual((self.game / "Medium.ini").read_bytes(), (docs / "SkyrimPrefs.ini").read_bytes())
        self.assertEqual(["Skyrim.ini", "SkyrimPrefs.ini"],
                         sorted(boot.Path(row["copy"]).name for row in instance.receipt["inis"]))
        self.assertIn("snapshot", self.actions())

    def test_missing_game_ini_source_refused_without_writes(self):
        (self.game / "Medium.ini").unlink()
        instance = self.bootstrap()
        instance.discover()
        with self.assertRaisesRegex(boot.BootstrapError, "Game-supplied source for SkyrimPrefs.ini is missing"):
            instance.ensure_inis()
        self.assertFalse((instance.context.ini / "Skyrim.ini").exists())
        self.assertNotIn("snapshot", self.actions())


class ResumeAfterTimeout(_Case):
    def setUp(self):
        super().setUp()
        # MO2 becomes an owner click; it is requested after runtime and INIs finish.
        self.pins["artifacts"]["mo2"]["owner_click"] = True

    def provision(self, wait_seconds=2):
        clock = {"now": 0}

        def sleep(seconds):
            clock["now"] += seconds

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            result = boot.provision(self.bootstrap(), clock=lambda: clock["now"], sleep=sleep,
                                    wait_seconds=wait_seconds)
        return result, out.getvalue()

    def test_rerun_after_timeout_continues_without_redoing_finished_steps(self):
        with self.assertRaisesRegex(boot.BootstrapError, "did not arrive .*press Start again: bootstrap resumes"):
            self.provision()
        state = json.loads((self.project / ".bootstrap" / "state.json").read_text())
        self.assertEqual("WAITING_OWNER_DOWNLOADS", state["status"])
        self.assertEqual(["mo2"], state["missing"])
        self.assertTrue(state["page_opened"])
        self.assertEqual(["runtime", "inis"], state["completed"])
        first_snapshots = state["receipt"]["snapshots"]
        self.assertTrue(first_snapshots)
        self.assertEqual(1, self.actions().count("open_page"))
        self.assertEqual(1, self.actions().count("installer"))

        pin = self.pins["artifacts"]["mo2"]
        (self.owner_downloads / pin["filename"]).write_bytes(self.payloads[pin["url"]])
        receipt, out = self.provision()
        self.assertEqual("PROVISIONED", receipt["status"])
        self.assertIn("Resuming the run that stopped", out)
        self.assertIn("completed steps: runtime, inis", out)
        # The page is not reopened, the runtime is not reinstalled, INIs are not recopied.
        self.assertEqual(1, self.actions().count("open_page"))
        self.assertEqual(1, self.actions().count("installer"))
        self.assertEqual(1, self.actions().count("consent"))
        self.assertTrue(set(first_snapshots) <= set(receipt["snapshots"]))
        self.assertEqual(2, len(receipt["inis"]))
        state = json.loads((self.project / ".bootstrap" / "state.json").read_text())
        self.assertEqual("PROVISIONED", state["status"])
        self.assertEqual(b"synthetic MO2", (self.project / "MO2" / "ModOrganizer.exe").read_bytes())

    def test_new_missing_file_after_resume_reopens_the_page(self):
        with self.assertRaises(boot.BootstrapError):
            self.provision()
        state_path = self.project / ".bootstrap" / "state.json"
        state = json.loads(state_path.read_text())
        state["missing"] = ["skse"]
        state_path.write_text(json.dumps(state), encoding="utf-8")
        with self.assertRaises(boot.BootstrapError):
            self.provision()
        self.assertEqual(2, self.actions().count("open_page"))


if __name__ == "__main__":
    unittest.main()
