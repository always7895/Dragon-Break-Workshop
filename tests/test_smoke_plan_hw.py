import contextlib
import io
import json
import unittest
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, modops
import modops_mcm
import modops_stability


class PlanHardwareSmoke(FakeMO2, unittest.TestCase):
    def facts(self, vram=24, height=2160):
        return {"cpu_name": "CPU", "cpu_cores": 8, "ram_bytes": 32 * 2**30,
                "gpu_name": "GPU", "vram_bytes": None if vram is None else vram * 2**30,
                "display_width": 3840, "display_height": height, "refresh_hz": 120,
                "mo2_free_bytes": 99 * 2**30}

    def test_total_vram_and_display_boundaries_and_policy_override(self):
        for vram, height, expected in ((20, 2160, "4K"), (20, 1440, "2K"),
                                        (10, 2160, "2K"), (9, 2160, "1K"),
                                        (None, 2160, None), (24, None, "2K")):
            with self.subTest(vram=vram, height=height):
                self.assertEqual(expected, modops.texture_tier(self.facts(vram, height), {}))
        scale = {"texture_tiers": {"4K": {"min_vram_gib": 24, "min_display_height": 1440},
                                    "2K": {"min_vram_gib": 8}}}
        self.assertEqual("4K", modops.texture_tier(self.facts(24, 1440), scale))
        self.assertEqual("2K", modops.texture_tier(self.facts(8, 1440), scale))
        self.assertEqual("1K", modops.texture_tier(self.facts(None), {}, "1K"))

    def test_lowercase_nearest_lower_and_unknown_vram(self):
        entries = [self.entry("Three", kind="nexus", fileid=100, variants={"1k": 101, "2K": 102}),
                   self.entry("Only4", kind="nexus", fileid=400, variants={"4k": 401})]
        changes, unavailable = modops.texture_variants(entries, "4K")
        self.assertEqual((102, "2K"), (changes[0]["planned_fileid"], changes[0]["variant_tier"]))
        changes, unavailable = modops.texture_variants(entries, "2K")
        self.assertEqual(["Only4"], unavailable)
        self.assertEqual([], modops.texture_variants(entries, None)[0])
        self.assertEqual(100, entries[0]["fileid"])

    def test_cli_apply_backup_atomic_and_metadata(self):
        rows = [self.entry("Texture", kind="nexus", modid=1, fileid=101,
                           file_name="old", file_version="old", version="old", archive="old.7z",
                           variants={"2k": 101, "4k": {"fileid": 102, "file_name": "new"}})]
        self.catalog(rows)
        catalogue = self.base / "catalog.json"
        before = catalogue.read_bytes()
        output = self.base / "report.json"
        args = ["plan", "--profile", "Smoke", "--catalog", str(catalogue),
                "--mo2", str(self.mo2), "--output", str(output)]
        with mock.patch.object(modops_stability, "planning_hardware", return_value=self.facts()), \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(0, modops.main(args))
            self.assertEqual(before, catalogue.read_bytes())
            self.assertEqual(102, json.loads(output.read_text(encoding="utf-8"))["changes"][0]["planned_fileid"])
            with mock.patch.object(modops.os, "replace", wraps=modops.os.replace) as replace:
                self.assertEqual(0, modops.main(args + ["--apply"]))
        row = modops.load_json(catalogue)["entries"][0]
        self.assertEqual((102, "new", "", "", ""),
                         (row["fileid"], row["file_name"], row["file_version"],
                          row["version"], row["archive"]))
        self.assertEqual(modops.load_json(catalogue), json.loads(catalogue.read_text()))
        self.assertEqual(
            json.dumps(modops.load_json(catalogue), indent=1, ensure_ascii=False) + "\n",
            catalogue.read_text(encoding="utf-8"))

        backups = list(self.base.glob("catalog.json.backup-*"))
        self.assertEqual(1, len(backups))
        self.assertEqual(before, backups[0].read_bytes())
        self.assertTrue(any(Path(call.args[1]) == catalogue for call in replace.call_args_list))
        self.assertFalse(catalogue.with_name(catalogue.name + ".modops-tmp").exists())

    def test_plan_applies_explicit_variant_metadata_and_keeps_fomod_pin(self):
        rows = [self.entry("Pinned", kind="nexus", modid=1, fileid=101,
                           file_name="Old 2K", file_version="1.0", version="1.0",
                           archive="old-2k.7z", variants={"2k": 101, "4k": {
                               "fileid": 102, "file_name": "New 4K",
                               "file_version": "2.0", "version": "2.0",
                               "archive": "new-4k.7z"}})]
        self.catalog(rows)
        modops.write_json(self.base / "rules.json", {
            "fomod_choices": {"1:101": ["Body Types / Female Body Type / CBBE 3BA"]}})
        args = ["plan", "--profile", "Smoke", "--catalog", str(self.ctx.catalogue),
                "--mo2", str(self.mo2), "--tier", "4K",
                "--output", str(self.base / "report.json"), "--apply"]
        with mock.patch.object(modops_stability, "planning_hardware", return_value=self.facts()), \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(0, modops.main(args))
        saved = modops.load_json(self.ctx.catalogue)["entries"][0]
        self.assertEqual(102, saved["fileid"])
        self.assertEqual(101, saved["fomod_choice_fileid"])
        self.assertEqual(("New 4K", "2.0", "2.0", "new-4k.7z"),
                         tuple(saved[k] for k in ("file_name", "file_version", "version", "archive")))
        self.assertEqual(
            json.dumps(modops.load_json(self.ctx.catalogue), indent=1, ensure_ascii=False) + "\n",
            self.ctx.catalogue.read_text(encoding="utf-8"))

    def test_changed_receipt_fileid_triggers_acquisition_despite_complete_state(self):
        row = self.entry("Texture", kind="nexus", modid=1, fileid=102)
        folder = self.mo2 / "mods" / row["name"]
        folder.mkdir()
        modops.write_json(folder / ".modops-install.json", {"fileid": 101})
        identity = modops.hashlib.sha256(row["name"].casefold().encode()).hexdigest()[:20]
        modops.write_json(self.mo2 / "modops" / "states" / (identity + ".json"),
                          {"name": row["name"], "status": "COMPLETE", "version": row["version"]})
        self.assertTrue(modops.requires_install(self.ctx, row))
        with mock.patch.object(modops, "resolve_nexus", return_value={}) as resolve:
            modops.acquire(self.ctx, [row], wait_seconds=0)
        self.assertEqual([row], resolve.call_args.args[1])
        modops.write_json(folder / ".modops-install.json", {"fileid": 102})
        self.assertFalse(modops.requires_install(self.ctx, row))

    def go_to_mcm(self, fail=False):
        generated = self.entry("ModOps - MCM Presets", kind="generated", category="Generated", priority=-1)
        source = self.entry("Source MCM", priority=0)
        self.catalog([source, generated])
        defaults = self.mo2 / "mods" / "Source MCM" / "MCM" / "Config" / "BetterThirdPersonSelection" / "settings.ini"
        defaults.parent.mkdir(parents=True, exist_ok=True)
        real_presets = modops.load_json(modops.ROOT / "config" / "mcm-presets.json")
        default_lines = []
        for section, pairs in real_presets["BetterThirdPersonSelection"].items():
            default_lines.append(f"[{section}]")
            for key, value in pairs.items():
                default_lines.append(f"{key}={1 if key == 'bIsEnabledInFirstPerson' else value}")
            default_lines.append("")
        defaults.write_text("\n".join(default_lines), encoding="utf-8")
        self.args.soak_minutes = 1
        self.args.qa_save = None
        self.args.no_world_review = True
        real_apply = modops_mcm.apply
        observed = {}
        def apply(mo2, profile_dir, presets, dry_run=False, *, snapshot_dir=None):
            lines = (profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
            self.assertLess(lines.index("+ModOps - MCM Presets"), lines.index("+Source MCM"))
            self.assertFalse(dry_run)
            self.assertIsNotNone(snapshot_dir)
            if fail:
                raise ValueError("preset failure for test")
            self.assertEqual(real_presets, presets)
            report = real_apply(mo2, profile_dir, presets, dry_run=dry_run,
                                snapshot_dir=snapshot_dir)
            target = mo2 / "mods" / "ModOps - MCM Presets" / "MCM" / "Settings" / "BetterThirdPersonSelection.ini"
            observed["written"] = target.read_text(encoding="utf-8")
            self.assertEqual("ok", report["presets"]["BetterThirdPersonSelection"]["status"])
            self.assertEqual("APPLIED", report["presets"]["BetterThirdPersonSelection"]["outcome"])
            for pid in set(real_presets) - {"BetterThirdPersonSelection", "__policy__"}:
                self.assertEqual("NOT_APPLICABLE", report["presets"][pid]["outcome"])
            self.assertEqual([], report["blockers"])
            return report
        class StopAfterMCM(Exception): pass
        scanned = mock.Mock(side_effect=StopAfterMCM())
        patches = [mock.patch.object(modops, "build_identity", return_value="offline"),
                   mock.patch.object(modops, "ensure_7zip", return_value=self.base / "7z.exe"),
                   mock.patch.object(modops, "ensure_skse"), mock.patch.object(modops, "ensure_engine_part2"),
                   mock.patch.object(modops, "check_skse_sources", return_value=[]),
                   mock.patch.object(modops, "acquire", return_value={}), mock.patch.object(modops, "repair_mod_acls"),
                   mock.patch.object(modops_stability, "hardware_report", return_value={}),
                   mock.patch.object(modops_stability, "disk_preflight", return_value={"warnings": []}),
                   mock.patch.object(modops_stability, "capacity", return_value={"over_capacity": False}),
                   mock.patch.object(modops_stability, "tune", return_value={}),
                   mock.patch.object(modops_stability, "skse_scan", side_effect=scanned),
                   mock.patch.object(modops_mcm, "apply", side_effect=apply)]
        with contextlib.ExitStack() as stack, contextlib.redirect_stdout(io.StringIO()):
            for patch in patches:
                stack.enter_context(patch)
            if fail:
                with self.assertRaisesRegex(
                        modops.ModopsError, "preset application FAILED: preset failure for test"):
                    modops.run_go(self.args)
            else:
                with self.assertRaises(StopAfterMCM):
                    modops.run_go(self.args)
        if fail:
            scanned.assert_not_called()
        else:
            scanned.assert_called_once()
            self.assertIn("bIsEnabledInFirstPerson=0", observed["written"])
        self.assertFalse((self.mo2 / "mods" / "ModOps - MCM Presets").exists())

    def test_go_mcm_overlay_enabled_and_writes(self):
        self.go_to_mcm()

    def test_go_mcm_failure_blocks_pipeline_before_skse_scan(self):
        self.go_to_mcm(fail=True)


if __name__ == "__main__":
    unittest.main()
