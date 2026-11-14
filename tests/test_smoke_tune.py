import contextlib
import io
import json
from pathlib import Path
import unittest
from unittest import mock

import modops_stability

from fixture import FakeMO2, modops
from modops_stability import tune


class TuneSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        self.engine = self.mo2 / "mods" / "Engine" / "SKSE" / "Plugins" / "EngineFixes.toml"
        self.base_display = self.mo2 / "mods" / "Display" / "SKSE" / "Plugins" / "SSEDisplayTweaks.ini"
        self.custom = self.mo2 / "mods" / "High" / "SKSE" / "Plugins" / "SSEDisplayTweaks_Custom.ini"
        self.lower_custom = self.mo2 / "mods" / "Low" / "SKSE" / "Plugins" / "SSEDisplayTweaks_Custom.ini"
        self.cs = self.mo2 / "mods" / "Shaders" / "SKSE" / "Plugins" / "CommunityShaders" / "SettingsUser.json"
        for path in (self.engine, self.base_display, self.custom, self.lower_custom, self.cs):
            path.parent.mkdir(parents=True, exist_ok=True)
        self.engine.write_text("[Patches]\nbMaxStdIO = false\n", encoding="utf-8")
        self.base_display.write_text("[Render]\nFramerateLimit=60\n", encoding="utf-8")
        self.custom.write_text("[Render]\nFramerateLimit=237\nEnableVSync=false\n", encoding="utf-8")
        self.lower_custom.write_text("[Render]\nFramerateLimit=55\n", encoding="utf-8")
        self.cs.write_text(json.dumps({"Upscaling": {"upscaleMethod": 2, "qualityMode": 1,
            "frameGenerationMode": 0, "frameLimitMode": 1, "reflexLowLatencyMode": True,
            "frameGenerationAllowInMenus": True}, "other": {"untouched": True}}, indent=2), encoding="utf-8")
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+High\n+Low\n+Engine\n+Display\n+Shaders\n")
        self.hardware = {"width": 3840, "height": 2160, "refresh_hz": 240, "vrr": None,
                         "gpu": "NVIDIA GeForce RTX 5090", "vram_mib": 32607,
                         "cpu_cores": 8, "ram_bytes": 192 * 2**30}

    def test_custom_winner_and_240hz_vrr_states(self):
        for vrr in (True, False, None):
            with self.subTest(vrr=vrr):
                facts = dict(self.hardware, vrr=vrr)
                result = tune(self.ctx, dry_run=True, hardware=facts)
                expected = 117 if vrr is True else 120
                self.assertEqual(expected, result["framerate_limit"])
                self.assertTrue(result["frame_generation"])
                target = next(x for x in result["changes"] if x["key"] == "FramerateLimit")
                self.assertEqual(str(self.custom), target["file"])
                self.assertEqual(["237"], target["old"])
                self.assertEqual(str(expected), target["new"])
                resolution = next(x for x in result["changes"] if x["key"] == "Resolution")
                self.assertEqual(str(self.base_display), resolution["file"])
                enable = next(x for x in result["changes"] if x["key"] == "EnableVSync")
                self.assertEqual("true", enable["new"])
        self.assertIn("FramerateLimit=237", self.custom.read_text())
        self.assertIn("FramerateLimit=55", self.lower_custom.read_text())

    def test_catalogue_cli_and_probe_vrr_precedence(self):
        self.catalog([])
        catalog = modops.load_json(self.ctx.catalogue)
        catalog["scale"] = {"frame_limit": "auto", "vrr": True}
        modops.write_json(self.ctx.catalogue, catalog)
        for cli, expected, source, cap in ((None, True, "catalogue", 117),
                                           ("off", False, "cli", 120),
                                           ("unknown", None, "cli", 120),
                                           ("on", True, "cli", 117)):
            with self.subTest(cli=cli):
                report = tune(self.ctx, hardware=self.hardware, vrr=cli, dry_run=True)
                self.assertEqual((expected, source, cap),
                                 (report["policy"]["vrr"], report["policy"]["vrr_source"],
                                  report["framerate_limit"]))
        del catalog["scale"]["vrr"]
        modops.write_json(self.ctx.catalogue, catalog)
        report = tune(self.ctx, hardware=dict(self.hardware, vrr=True), dry_run=True)
        self.assertEqual(("probe", 117), (report["policy"]["vrr_source"], report["framerate_limit"]))
        report = tune(self.ctx, hardware=self.hardware, fps=90, vrr="on", dry_run=True)
        self.assertTrue(report["frame_generation"])
        self.assertEqual(90, report["framerate_limit"])

    def test_tune_cli_vrr_override(self):
        self.catalog([])
        catalog = modops.load_json(self.ctx.catalogue)
        catalog["scale"] = {"vrr": True}
        modops.write_json(self.ctx.catalogue, catalog)
        modops.write_json(self.ctx.profile_dir / ".modops-minimal-profile.json",
                          {"schema": "modops.minimal-profile.v1", "profile": "Smoke"})
        output = io.StringIO()
        with mock.patch.object(modops_stability, "_tune_hardware", return_value=self.hardware), \
             contextlib.redirect_stdout(output):
            status = modops.main(["tune", "--profile", "Smoke", "--mo2", str(self.mo2),
                                  "--ini-dir", str(self.ini), "--catalog", str(self.ctx.catalogue),
                                  "--vrr", "off", "--dry-run"])
        report = json.loads(output.getvalue())
        self.assertEqual((0, False, "cli", 120),
                         (status, report["policy"]["vrr"], report["policy"]["vrr_source"],
                          report["framerate_limit"]))

    def test_nested_upscaling_name_does_not_shadow_top_level(self):
        data = {"Disable at Boot": {"Upscaling": False, "Other": "繁體"},
                "Upscaling": {"frameGenerationMode": 0, "qualityMode": 1, "upscaleMethod": 2}}
        self.cs.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        tune(self.ctx, hardware=self.hardware)
        updated = json.loads(self.cs.read_text(encoding="utf-8"))
        self.assertEqual(data["Disable at Boot"], updated["Disable at Boot"])
        self.assertEqual({"frameGenerationMode": 1, "qualityMode": 0, "upscaleMethod": 3},
                         updated["Upscaling"])
        self.assertIn("繁體", self.cs.read_text(encoding="utf-8"))

    def test_missing_or_empty_upscaling_block_is_skipped(self):
        for data in ({"Disable at Boot": {"Upscaling": False}}, {"Upscaling": {}}):
            with self.subTest(data=data):
                self.cs.write_text(json.dumps(data), encoding="utf-8")
                old = self.cs.read_bytes()
                report = tune(self.ctx, hardware=self.hardware, dry_run=True)
                self.assertTrue(any("missing or empty" in note for note in report["notes"]))
                self.assertFalse(report["frame_generation"])
                self.assertEqual(old, self.cs.read_bytes())

    def test_unknown_refresh_preserves_cs_and_frame_limit_even_with_override(self):
        before_cs = self.cs.read_bytes()
        report = tune(self.ctx, hardware=dict(self.hardware, refresh_hz=None), fps=90)
        self.assertIsNone(report["framerate_limit"])
        self.assertIsNone(report["frame_generation"])
        self.assertTrue(any("refresh unknown" in note for note in report["notes"]))
        self.assertEqual(before_cs, self.cs.read_bytes())
        self.assertIn(b"FramerateLimit=237", self.custom.read_bytes())

    def test_no_fg_60hz_and_vrr_caps_when_shaders_missing(self):
        self.cs.unlink()
        for refresh, vrr, expected in ((60, False, 60), (240, True, 237), (240, False, 240), (240, None, 240)):
            with self.subTest(refresh=refresh, vrr=vrr):
                result = tune(self.ctx, dry_run=True, hardware=dict(self.hardware, refresh_hz=refresh, vrr=vrr))
                self.assertFalse(result["frame_generation"])
                self.assertEqual(expected, result["framerate_limit"])
                self.assertTrue(any("not found" in n for n in result["notes"]))

    def test_60hz_turns_off_existing_frame_generation(self):
        data = json.loads(self.cs.read_text())
        data["Upscaling"]["frameGenerationMode"] = 1
        self.cs.write_text(json.dumps(data), encoding="utf-8")
        result = tune(self.ctx, hardware=dict(self.hardware, refresh_hz=60))
        self.assertEqual(60, result["framerate_limit"])
        self.assertEqual(0, json.loads(self.cs.read_text())["Upscaling"]["frameGenerationMode"])

    def test_bom_crlf_duplicates_comments_and_idempotence(self):
        prefs = self.ctx.profile_dir / "SkyrimPrefs.ini"
        prefs.write_bytes(b"\xef\xbb\xbf[Display]\r\n; comment\r\nbFull Screen=1 ; keep\r\nbFull Screen=1\r\nOther=42\r\n")
        ini = self.ctx.profile_dir / "Skyrim.ini"
        ini.write_bytes(b"[Papyrus]\r\nfExtraTaskletBudgetMS=3\r\nfExtraTaskletBudgetMS=4\r\n")
        result = tune(self.ctx, hardware=self.hardware)
        data = prefs.read_bytes()
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(data.count(b"\n"), data.count(b"\r\n"))
        self.assertEqual(1, data.count(b"bFull Screen"))
        self.assertIn(b"; comment\r\n", data)
        self.assertIn(b"; keep", data)
        self.assertIn(b"Other=42", data)
        self.assertEqual(1, ini.read_bytes().count(b"fExtraTaskletBudgetMS"))
        self.assertTrue(Path(result["snapshot"]).is_dir())
        before = {path: path.read_bytes() for path in (prefs, ini, self.custom, self.base_display, self.cs,
                  self.ctx.profile_dir / "modops-tune.json")}
        again = tune(self.ctx, hardware=self.hardware)
        self.assertEqual([], again["changes"])
        self.assertIsNone(again["snapshot"])
        self.assertEqual(before, {path: path.read_bytes() for path in before})
        settings = json.loads(self.cs.read_text())["Upscaling"]
        self.assertEqual((3, 0, 1, 0, False), (settings["upscaleMethod"], settings["qualityMode"],
            settings["frameGenerationMode"], settings["frameLimitMode"], settings["reflexLowLatencyMode"]))

    def test_missing_receipt_is_created_even_when_settings_are_current(self):
        tune(self.ctx, hardware=self.hardware)
        receipt = self.ctx.profile_dir / "modops-tune.json"
        receipt.unlink()
        result = tune(self.ctx, hardware=self.hardware)
        self.assertEqual([], result["changes"])
        self.assertTrue(receipt.is_file())
        self.assertEqual(self.hardware, json.loads(receipt.read_text())["hardware"])

    def test_overwrite_wins_and_is_restored_from_snapshot(self):
        overwrite = self.mo2 / "overwrite" / "SKSE" / "Plugins" / "SSEDisplayTweaks_Custom.ini"
        overwrite.parent.mkdir(parents=True)
        original = b"[Render]\nFramerateLimit=90\n"
        overwrite.write_bytes(original)
        result = tune(self.ctx, hardware=self.hardware)
        self.assertIn(b"FramerateLimit = 120", overwrite.read_bytes())
        self.assertIn("FramerateLimit=237", self.custom.read_text())
        modops.restore(Path(result["snapshot"]))
        self.assertEqual(original, overwrite.read_bytes())

    def test_atomic_replace_failure_restores_prior_configurations(self):
        paths = (self.engine, self.custom, self.base_display, self.cs)
        before = {p: p.read_bytes() for p in paths}
        replace = modops_stability.os.replace
        def fail_custom(src, dest):
            if Path(dest) == self.custom:
                raise OSError("injected replace failure")
            return replace(src, dest)
        with mock.patch.object(modops_stability.os, "replace", side_effect=fail_custom):
            with self.assertRaisesRegex(OSError, "injected replace failure"):
                tune(self.ctx, hardware=self.hardware)
        self.assertEqual(before, {p: p.read_bytes() for p in paths})
        self.assertFalse(self.custom.with_name(self.custom.name + ".modops-tmp").exists())

    def test_go_failure_restores_tune_snapshot_before_install_snapshot(self):
        self.catalog([self.entry(name) for name in ("High", "Low", "Engine", "Display", "Shaders")])
        modops.write_json(self.ctx.profile_dir / ".modops-minimal-profile.json",
                          {"schema": "modops.minimal-profile.v1", "profile": "Smoke"})
        paths = (self.engine, self.custom, self.base_display, self.cs,
                 self.ctx.profile_dir / "modlist.txt")
        before = {p: p.read_bytes() for p in paths}
        with mock.patch.object(modops, "ensure_7zip", return_value=self.base / "7za.exe"), \
             mock.patch.object(modops, "ensure_skse"), \
             mock.patch.object(modops, "ensure_engine_part2"), \
             mock.patch.object(modops, "repair_mod_acls"), \
             mock.patch.object(modops, "write_profile"), \
             mock.patch.object(modops, "acquire", return_value={}), \
             mock.patch.object(modops_stability, "hardware_report", return_value={}), \
             mock.patch.object(modops_stability, "disk_preflight", return_value={"warnings": []}), \
             mock.patch.object(modops_stability, "capacity", return_value={"over_capacity": False}), \
             mock.patch.object(modops_stability, "_tune_hardware", return_value=self.hardware), \
             mock.patch("modops_mcm.apply", return_value={"blockers": []}), \
             mock.patch.object(modops_stability, "skse_scan", side_effect=ValueError("after tune")):
            with self.assertRaisesRegex(ValueError, "after tune"):
                modops.run_go(self.args)
        self.assertEqual(before, {p: p.read_bytes() for p in paths})
