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
        return {"cpu_name": "CPU", "cpu_cores": 8, "ram_bytes": 32 * 2**30, "gpu_name": "GPU", "vram_bytes": None if vram is None else vram * 2**30, "display_width": 3840, "display_height": height, "refresh_hz": 120, "mo2_free_bytes": 99 * 2**30}
    def test_vram_display_policy_and_variants(self):
        for vram, h, exp in ((20, 2160, "4K"), (20, 1440, "2K"), (10, 2160, "2K"), (9, 2160, "1K"), (None, 2160, None), (24, None, "2K")):
            with self.subTest(vram=vram, height=h):
                self.assertEqual(exp, modops.texture_tier(self.facts(vram, h), {}))
        scale = {"texture_tiers": {"4K": {"min_vram_gib": 24, "min_display_height": 1440}, "2K": {"min_vram_gib": 8}}}
        self.assertEqual(("4K", "2K", "1K"), (modops.texture_tier(self.facts(24, 1440), scale), modops.texture_tier(self.facts(8, 1440), scale), modops.texture_tier(self.facts(None), {}, "1K")))
        entries = [self.entry("Three", kind="nexus", fileid=100, variants={"1k": 101, "2K": 102}), self.entry("Only4", kind="nexus", fileid=400, variants={"4k": 401})]
        ch, _ = modops.texture_variants(entries, "4K")
        self.assertEqual((102, "2K", ["Only4"], [], 100), (ch[0]["planned_fileid"], ch[0]["variant_tier"], modops.texture_variants(entries, "2K")[1], modops.texture_variants(entries, None)[0], entries[0]["fileid"]))
    def test_cli_apply_backup_atomic_metadata_and_fomod_pin(self):
        cat = self.base / "catalog.json"
        self.catalog([self.entry("Texture", kind="nexus", modid=1, fileid=101, file_name="old", file_version="old", version="old", archive="old.7z", variants={"2k": 101, "4k": {"fileid": 102, "file_name": "new"}})])
        before, out = cat.read_bytes(), self.base / "report.json"
        args = ["plan", "--profile", "Smoke", "--catalog", str(cat), "--mo2", str(self.mo2), "--output", str(out)]
        with mock.patch.object(modops_stability, "planning_hardware", return_value=self.facts()), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual((0, before, 102), (modops.main(args), cat.read_bytes(), json.loads(out.read_text(encoding="utf-8"))["changes"][0]["planned_fileid"]))
            with mock.patch.object(modops.os, "replace", wraps=modops.os.replace) as replace:
                self.assertEqual(0, modops.main(args + ["--apply"]))
        row = modops.load_json(cat)["entries"][0]
        self.assertEqual((102, "new", "", "", "", modops.load_json(cat), json.dumps(modops.load_json(cat), indent=1, ensure_ascii=False) + "\n"), (row["fileid"], row["file_name"], row["file_version"], row["version"], row["archive"], json.loads(cat.read_text()), cat.read_text(encoding="utf-8")))
        backups = list(self.base.glob("catalog.json.backup-*"))
        self.assertEqual((1, before, False), (len(backups), backups[0].read_bytes(), cat.with_name(cat.name + ".modops-tmp").exists()))
        self.assertTrue(any(Path(c.args[1]) == cat for c in replace.call_args_list))
        self.setUp()
        self.catalog([self.entry("Pinned", kind="nexus", modid=1, fileid=101, file_name="Old 2K", file_version="1.0", version="1.0", archive="old-2k.7z", variants={"2k": 101, "4k": {"fileid": 102, "file_name": "New 4K", "file_version": "2.0", "version": "2.0", "archive": "new-4k.7z"}})])
        modops.write_json(self.base / "rules.json", {"fomod_choices": {"1:101": ["Body Types / Female Body Type / CBBE 3BA"]}})
        with mock.patch.object(modops_stability, "planning_hardware", return_value=self.facts()), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(0, modops.main(["plan", "--profile", "Smoke", "--catalog", str(self.ctx.catalogue), "--mo2", str(self.mo2), "--tier", "4K", "--output", str(self.base / "report.json"), "--apply"]))
        saved = modops.load_json(self.ctx.catalogue)["entries"][0]
        self.assertEqual((102, 101, ("New 4K", "2.0", "2.0", "new-4k.7z"), json.dumps(modops.load_json(self.ctx.catalogue), indent=1, ensure_ascii=False) + "\n"), (saved["fileid"], saved["fomod_choice_fileid"], tuple(saved[k] for k in ("file_name", "file_version", "version", "archive")), self.ctx.catalogue.read_text(encoding="utf-8")))
    def test_changed_receipt_fileid_triggers_acquisition_despite_complete_state(self):
        row = self.entry("Texture", kind="nexus", modid=1, fileid=102)
        folder = self.mo2 / "mods" / row["name"]
        folder.mkdir()
        modops.write_json(folder / ".modops-install.json", {"fileid": 101})
        ident = modops.hashlib.sha256(row["name"].casefold().encode()).hexdigest()[:20]
        modops.write_json(self.mo2 / "modops" / "states" / f"{ident}.json", {"name": row["name"], "status": "COMPLETE", "version": row["version"]})
        self.assertTrue(modops.requires_install(self.ctx, row))
        with mock.patch.object(modops, "resolve_nexus", return_value={}) as resolve:
            modops.acquire(self.ctx, [row], wait_seconds=0)
        self.assertEqual([row], resolve.call_args.args[1])
        modops.write_json(folder / ".modops-install.json", {"fileid": 102})
        self.assertFalse(modops.requires_install(self.ctx, row))
    def test_go_mcm_overlay_and_failure_gate(self):
        for fail in (False, True):
            with self.subTest(fail=fail):
                self.setUp()
                self.catalog([self.entry("Source MCM", priority=0), self.entry("ModOps - MCM Presets", kind="generated", category="Generated", priority=-1)])
                defaults = self.mo2 / "mods" / "Source MCM" / "MCM" / "Config" / "BetterThirdPersonSelection" / "settings.ini"
                defaults.parent.mkdir(parents=True, exist_ok=True)
                real_presets = modops.load_json(modops.ROOT / "config" / "mcm-presets.json")
                defaults.write_text("\n".join(f"[{sec}]\n" + "\n".join(f"{k}={1 if k == 'bIsEnabledInFirstPerson' else v}" for k, v in pairs.items()) + "\n" for sec, pairs in real_presets["BetterThirdPersonSelection"].items()), encoding="utf-8")
                self.args.soak_minutes, self.args.qa_save, self.args.no_world_review = 1, None, True
                real_apply, observed = modops_mcm.apply, {}
                def apply(mo2, profile_dir, presets, dry_run=False, *, snapshot_dir=None):
                    lines = (profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
                    self.assertTrue(lines.index("+ModOps - MCM Presets") < lines.index("+Source MCM") and not dry_run and snapshot_dir is not None)
                    if fail:
                        raise ValueError("preset failure for test")
                    self.assertEqual(real_presets, presets)
                    rep = real_apply(mo2, profile_dir, presets, dry_run=dry_run, snapshot_dir=snapshot_dir)
                    observed["written"] = (mo2 / "mods" / "ModOps - MCM Presets" / "MCM" / "Settings" / "BetterThirdPersonSelection.ini").read_text(encoding="utf-8")
                    self.assertEqual(("ok", "APPLIED", []), (rep["presets"]["BetterThirdPersonSelection"]["status"], rep["presets"]["BetterThirdPersonSelection"]["outcome"], rep["blockers"]))
                    self.assertTrue(all(rep["presets"][p]["outcome"] == "NOT_APPLICABLE" for p in set(real_presets) - {"BetterThirdPersonSelection", "__policy__"}))
                    return rep
                class StopAfterMCM(Exception): pass
                scanned = mock.Mock(side_effect=StopAfterMCM())
                with contextlib.ExitStack() as stack, contextlib.redirect_stdout(io.StringIO()):
                    for p in (mock.patch.object(modops, "build_identity", return_value="offline"), mock.patch.object(modops, "ensure_7zip", return_value=self.base / "7z.exe"), mock.patch.object(modops, "ensure_skse"), mock.patch.object(modops, "ensure_engine_part2"), mock.patch.object(modops, "check_skse_sources", return_value=[]), mock.patch.object(modops, "acquire", return_value={}), mock.patch.object(modops, "repair_mod_acls"), mock.patch.object(modops_stability, "hardware_report", return_value={}), mock.patch.object(modops_stability, "disk_preflight", return_value={"warnings": []}), mock.patch.object(modops_stability, "capacity", return_value={"over_capacity": False}), mock.patch.object(modops_stability, "tune", return_value={}), mock.patch.object(modops_stability, "skse_scan", side_effect=scanned), mock.patch.object(modops_mcm, "apply", side_effect=apply)):
                        stack.enter_context(p)
                    if fail:
                        with self.assertRaisesRegex(modops.ModopsError, "preset application FAILED: preset failure for test"):
                            modops.run_go(self.args)
                        scanned.assert_not_called()
                    else:
                        self.assertRaises(StopAfterMCM, lambda: modops.run_go(self.args))
                        scanned.assert_called_once()
                        self.assertIn("bIsEnabledInFirstPerson=0", observed["written"])
                self.assertFalse((self.mo2 / "mods" / "ModOps - MCM Presets").exists())
if __name__ == "__main__":
    unittest.main()
