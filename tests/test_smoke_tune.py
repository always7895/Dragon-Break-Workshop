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
    def add_ngio(self):
        dll = self.mo2 / "mods" / "NGIO" / "SKSE" / "Plugins" / "NGIO-NG.dll"
        dll.parent.mkdir(parents=True)
        dll.write_bytes(b"fixture NGIO")
        modlist = self.ctx.profile_dir / "modlist.txt"
        modlist.write_text("+NGIO\n" + modlist.read_text(encoding="utf-8"), encoding="utf-8")
        return dll.parent / "GrassControl.ini"

    def test_ngio_fresh_prompt_marker_is_snapshotted_and_restorable(self):
        self.add_ngio()
        target = self.mo2 / "overwrite" / "SKSE" / "Plugins" / "GrassControl.ini"
        result = tune(self.ctx, hardware=self.hardware)
        self.assertIn(b"Asked-Enable-Raycast-Warning = true", target.read_bytes())
        self.assertNotIn(b"Ray-cast-error-message", target.read_bytes())
        manifest = json.loads((Path(result["snapshot"]) / "manifest.json").read_text())
        self.assertTrue(any(r["rel"] == "overwrite/SKSE/Plugins/GrassControl.ini" and
                            r["exists"] is False for r in manifest["records"]))
        before = target.read_bytes()
        self.assertIsNone(tune(self.ctx, hardware=self.hardware)["snapshot"])
        self.assertEqual(before, target.read_bytes())
        modops.restore(Path(result["snapshot"]))
        self.assertFalse(target.exists())

    def test_ngio_existing_asked_false_is_corrected_and_owner_warning_kept(self):
        target = self.add_ngio()
        for asked, warning in (("true", "false"), ("false", "true")):
            with self.subTest(asked=asked):
                raw = ("[Debug]\r\nAsked-Enable-Raycast-Warning = " + asked +
                       " ; owner\r\n[RayCastConfig]\r\nRay-cast-error-message = " + warning + "\r\n").encode()
                target.write_bytes(raw)
                result = tune(self.ctx, hardware=self.hardware)
                updated = target.read_bytes()
                self.assertIn(b"Asked-Enable-Raycast-Warning = true ; owner\r\n", updated)
                self.assertIn(("Ray-cast-error-message = " + warning).encode(), updated)
                self.assertEqual(updated.count(b"\n"), updated.count(b"\r\n"))
                if asked == "false":
                    self.assertNotEqual(raw, updated)
                    modops.restore(Path(result["snapshot"]))
                    self.assertEqual(raw, target.read_bytes())

    def test_ngio_missing_marker_preserves_warning_bom_and_comments(self):
        target = self.add_ngio()
        raw = b"\xef\xbb\xbf[Debug]\r\n; owner comment\r\n[RayCastConfig]\r\nRay-cast-error-message = false\r\n"
        target.write_bytes(raw)
        result = tune(self.ctx, hardware=self.hardware)
        updated = target.read_bytes()
        self.assertTrue(updated.startswith(b"\xef\xbb\xbf"))
        self.assertIn(b"; owner comment\r\n", updated)
        self.assertIn(b"Ray-cast-error-message = false\r\n", updated)
        self.assertIn(b"Asked-Enable-Raycast-Warning = true\r\n", updated)
        modops.restore(Path(result["snapshot"]))
        self.assertEqual(raw, target.read_bytes())

    def test_ngio_overwrite_precedence_corrects_false_and_restores(self):
        lower = self.add_ngio()
        lower.write_text("[Debug]\n", encoding="utf-8")
        target = self.mo2 / "overwrite" / "SKSE" / "Plugins" / "GrassControl.ini"
        target.parent.mkdir(parents=True)
        raw = b"[Debug]\nAsked-Enable-Raycast-Warning=false\n"
        target.write_bytes(raw)
        result = tune(self.ctx, hardware=self.hardware)
        self.assertIn(b"Asked-Enable-Raycast-Warning = true\n", target.read_bytes())
        self.assertEqual("[Debug]\n", lower.read_text(encoding="utf-8"))
        modops.restore(Path(result["snapshot"]))
        self.assertEqual(raw, target.read_bytes())

    def test_ngio_snapshot_failure_prevents_first_run_ini_creation(self):
        self.add_ngio()
        target = self.mo2 / "overwrite" / "SKSE" / "Plugins" / "GrassControl.ini"
        with self.assertRaisesRegex(OSError, "snapshot denied"):
            tune(self.ctx, hardware=self.hardware, snapshot_fn=mock.Mock(side_effect=OSError("snapshot denied")))
        self.assertFalse(target.exists())

    def test_absent_ngio_does_not_create_prompt_preferences(self):
        tune(self.ctx, hardware=self.hardware)
        self.assertFalse((self.mo2 / "overwrite" / "SKSE" / "Plugins" / "GrassControl.ini").exists())

    def test_ied_intro_false_is_forced_in_normal_tune_and_restored(self):
        mod = self.mo2 / "mods" / "IED" / "SKSE" / "Plugins"
        mod.mkdir(parents=True)
        (mod / "ImmersiveEquipmentDisplays.dll").write_bytes(b"fixture")
        ini = mod / "ImmersiveEquipmentDisplays.ini"
        original = b"\xef\xbb\xbf[GUI]\r\nDisableIntroBanner=false ; owner\r\nOther=kept\r\n"
        ini.write_bytes(original)
        profile = self.ctx.profile_dir / "modlist.txt"
        profile.write_text("+IED\n" + profile.read_text(encoding="utf-8"), encoding="utf-8")
        result = tune(self.ctx, hardware=self.hardware)
        updated = ini.read_bytes()
        self.assertIn(b"DisableIntroBanner = true ; owner\r\n", updated)
        self.assertIn(b"Other=kept\r\n", updated)
        self.assertTrue(updated.startswith(b"\xef\xbb\xbf"))
        modops.restore(Path(result["snapshot"]))
        self.assertEqual(original, ini.read_bytes())

    def test_ied_missing_ini_is_generated_only_if_dll_enabled(self):
        mod = self.mo2 / "mods" / "IED" / "SKSE" / "Plugins"
        mod.mkdir(parents=True)
        (mod / "ImmersiveEquipmentDisplays.dll").write_bytes(b"fixture")
        profile = self.ctx.profile_dir / "modlist.txt"
        profile.write_text("+IED\n" + profile.read_text(encoding="utf-8"), encoding="utf-8")
        target = self.mo2 / "overwrite" / "SKSE" / "Plugins" / "ImmersiveEquipmentDisplays.ini"
        result = tune(self.ctx, hardware=self.hardware)
        self.assertIn(b"DisableIntroBanner = true", target.read_bytes())
        modops.restore(Path(result["snapshot"]))
        self.assertFalse(target.exists())

    def test_oar_welcome_banner_is_disabled_for_fresh_mod(self):
        mod = self.mo2 / "mods" / "OAR" / "SKSE" / "Plugins"
        mod.mkdir(parents=True)
        (mod / "OpenAnimationReplacer.dll").write_bytes(b"fixture")
        target = mod / "OpenAnimationReplacer.ini"
        target.write_text("[UI]\nbShowWelcomeBanner=true\n", encoding="utf-8")
        profile = self.ctx.profile_dir / "modlist.txt"
        profile.write_text("+OAR\n" + profile.read_text(encoding="utf-8"), encoding="utf-8")
        tune(self.ctx, hardware=self.hardware)
        self.assertIn("bShowWelcomeBanner = false", target.read_text(encoding="utf-8"))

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
            "frameGenerationAllowInMenus": True, "frameGenerationForceEnable": 0,
            "reflexLowLatencyBoost": False, "reflexUseFPSLimit": False, "presetDLSS": 0,
            "sharpnessEnabledDLSS": False},
            "Image Based Lighting": {"EnableIBL": 1}, "Extended Materials": {"EnableTerrain": 1},
            "Screen Space Shadows": {"SampleCount": 3},
            "other": {"untouched": True}}, indent=2), encoding="utf-8")
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+High\n+Low\n+Engine\n+Display\n+Shaders\n")
        self.hardware = {"width": 3840, "height": 2160, "refresh_hz": 240, "vrr": None,
                         "gpu": "NVIDIA GeForce RTX 5090", "vram_mib": 32607,
                         "cpu_cores": 8, "ram_bytes": 192 * 2**30}

    def test_quicklootie_trace_logging_goes_to_overwrite_copy_and_restores(self):
        mod = self.mo2 / "mods" / "QuickLoot" / "SKSE" / "Plugins"
        mod.mkdir(parents=True)
        source = mod / "QuickLootIE.json"
        raw = b'{\n\t// comment\n\t"logLevel": "trace",\n\t"logFlush": "trace",\n\t"logEvents": false\n}\n'
        source.write_bytes(raw)
        profile = self.ctx.profile_dir / "modlist.txt"
        profile.write_text("+QuickLoot\n" + profile.read_text(encoding="utf-8"), encoding="utf-8")
        target = self.mo2 / "overwrite" / "SKSE" / "Plugins" / "QuickLootIE.json"
        result = tune(self.ctx, hardware=self.hardware)
        self.assertEqual(raw, source.read_bytes())
        self.assertEqual(raw.replace(b'"trace"', b'"info"'), target.read_bytes())
        self.assertIsNone(tune(self.ctx, hardware=self.hardware)["snapshot"])
        modops.restore(Path(result["snapshot"]))
        self.assertFalse(target.exists())
        source.write_bytes(raw.replace(b'"logFlush": "trace"', b'"logFlush": "warn"'))
        tune(self.ctx, hardware=self.hardware)
        self.assertIn(b'"logFlush": "warn"', target.read_bytes())
        self.assertIn(b'"logLevel": "info"', target.read_bytes())

    def test_ultra_ini_display_keys_and_display_tweaks_log_level(self):
        tune(self.ctx, hardware=self.hardware)
        prefs = (self.ctx.profile_dir / "SkyrimPrefs.ini").read_text(encoding="utf-8")
        for key in ("bUsePrecipitationOcclusion", "bEnableImprovedSnow",
                    "bEnableProjecteUVDiffuseNormals", "bToggleSparkles"):
            self.assertIn(key + " = 1", prefs)
        self.assertIn("LogLevel = message", self.base_display.read_text(encoding="utf-8"))

    def test_readback_fails_overwritten_value_and_reads_overwrite_shadow(self):
        tune(self.ctx, hardware=self.hardware)
        self.assertEqual("PASS", modops_stability.readback(self.ctx, hardware=self.hardware)["status"])
        shadow = self.mo2 / "overwrite" / "SKSE" / "Plugins" / "SSEDisplayTweaks_Custom.ini"
        shadow.parent.mkdir(parents=True)
        shadow.write_text("[Render]\nFramerateLimit=60\n", encoding="utf-8")
        result = modops_stability.readback(self.ctx, hardware=self.hardware)
        self.assertEqual("FAIL", result["status"])
        self.assertTrue(any(str(shadow) in d and "FramerateLimit" in d and "'60'" in d
                            for d in result["differences"]), result["differences"])
        prefs = self.ctx.profile_dir / "SkyrimPrefs.ini"
        shadow.unlink()
        prefs.write_text(prefs.read_text(encoding="utf-8").replace(
            "bToggleSparkles = 1", "bToggleSparkles = 0"), encoding="utf-8")
        self.assertTrue(any("bToggleSparkles" in d and "expected '1'" in d for d in
                            modops_stability.readback(self.ctx, hardware=self.hardware)["differences"]))

    def test_readback_accepts_normalised_equal_values(self):
        tune(self.ctx, hardware=self.hardware)
        prefs = self.ctx.profile_dir / "SkyrimPrefs.ini"
        prefs.write_text(prefs.read_text(encoding="utf-8").replace(
            "bToggleSparkles = 1", "BTOGGLESPARKLES = true").replace(
            "fShadowDistance = 10000", "fShadowDistance = 10000.000000"), encoding="utf-8")
        self.assertEqual([], modops_stability.readback(self.ctx, hardware=self.hardware)["differences"])

    def test_plugin_ini_quality_values_from_plugin_own_files(self):
        plugins = self.mo2 / "mods" / "Plugins" / "SKSE" / "Plugins"
        plugins.mkdir(parents=True)
        (plugins / "CBPCSystem.ini").write_text(
            "SkipFrames = 0 #keep\nSkipFramesPelvis = 1       #decrease for smoother\n"
            "ActorBounceDistance = 2048 #I suggest 4096\n", encoding="utf-8")
        (plugins / "ImmersiveEquipmentDisplays.ini").write_text("[General]\nLogLevel=debug\n", encoding="utf-8")
        (plugins / "AnimationMotionRevolution.ini").write_text("[Debug]\nuLogLevel=1\n", encoding="utf-8")
        profile = self.ctx.profile_dir / "modlist.txt"
        profile.write_text("+Plugins\n" + profile.read_text(encoding="utf-8"), encoding="utf-8")
        tune(self.ctx, hardware=self.hardware)
        text = (plugins / "CBPCSystem.ini").read_text(encoding="utf-8")
        self.assertIn("SkipFramesPelvis = 0       #decrease", text)
        self.assertIn("ActorBounceDistance = 4096 #I suggest", text)
        self.assertNotIn("[]", text)
        self.assertIn("LogLevel = message", (plugins / "ImmersiveEquipmentDisplays.ini").read_text(encoding="utf-8"))
        self.assertIn("uLogLevel = 2", (plugins / "AnimationMotionRevolution.ini").read_text(encoding="utf-8"))
        self.assertIsNone(tune(self.ctx, hardware=self.hardware)["snapshot"])
        # a CBPC ini without the keys is left alone (no "[]" header is added)
        (plugins / "CBPCSystem.ini").write_text("SkipFrames = 0\n", encoding="utf-8")
        tune(self.ctx, hardware=self.hardware)
        self.assertEqual("SkipFrames = 0\n", (plugins / "CBPCSystem.ini").read_text(encoding="utf-8"))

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
        data = json.loads(self.cs.read_text(encoding="utf-8"))
        data["Disable at Boot"] = {"Upscaling": False, "Other": "繁體"}
        self.cs.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        tune(self.ctx, hardware=self.hardware)
        updated = json.loads(self.cs.read_text(encoding="utf-8"))
        self.assertEqual({"Upscaling": False, "Other": "繁體", "Effects11": True}, updated["Disable at Boot"])
        self.assertEqual((3, 0, 1), (updated["Upscaling"]["upscaleMethod"], updated["Upscaling"]["qualityMode"],
                                     updated["Upscaling"]["frameGenerationMode"]))
        self.assertIn("繁體", self.cs.read_text(encoding="utf-8"))

    def test_effects11_disabled_at_boot_is_set_and_idempotent(self):
        data = json.loads(self.cs.read_text(encoding="utf-8"))
        data["Disable at Boot"] = {"UnifiedWater": True, "Effects11": False}
        self.cs.write_text(json.dumps(data, indent=1), encoding="utf-8")
        result = tune(self.ctx, hardware=self.hardware)
        boot = json.loads(self.cs.read_text())["Disable at Boot"]
        self.assertEqual({"UnifiedWater": True, "Effects11": True}, boot)
        self.assertIn(("Disable at Boot", "Effects11", False, True),
                      [(c["section"], c["key"], c["old"], c["new"]) for c in result["changes"]
                       if c["key"] == "Effects11"])
        again = tune(self.ctx, hardware=self.hardware)
        self.assertEqual([], [c for c in again["changes"] if c["key"] == "Effects11"])
        self.assertEqual(boot, json.loads(self.cs.read_text())["Disable at Boot"])

    def test_effects11_added_when_block_absent_and_non_object_fails(self):
        self.assertNotIn("Disable at Boot", json.loads(self.cs.read_text()))
        tune(self.ctx, hardware=self.hardware)
        self.assertEqual({"Effects11": True}, json.loads(self.cs.read_text())["Disable at Boot"])
        data = json.loads(self.cs.read_text())
        data["Disable at Boot"] = ["not", "an", "object"]
        self.cs.write_text(json.dumps(data), encoding="utf-8")
        before = self.cs.read_bytes()
        with self.assertRaisesRegex(ValueError, "Disable at Boot' is not an object"):
            tune(self.ctx, hardware=self.hardware)
        self.assertEqual(before, self.cs.read_bytes())

    def test_missing_or_empty_upscaling_block_is_skipped(self):
        features = json.loads(self.cs.read_text())
        features = {key: features[key] for key in ("Image Based Lighting", "Extended Materials", "Screen Space Shadows")}
        for data in ({"Disable at Boot": {"Upscaling": False}, **features}, {"Upscaling": {}, **features}):
            with self.subTest(data=data):
                self.cs.write_text(json.dumps(data), encoding="utf-8")
                old = self.cs.read_bytes()
                report = tune(self.ctx, hardware=self.hardware, dry_run=True)
                self.assertTrue(any("missing or empty" in note for note in report["notes"]))
                self.assertFalse(report["frame_generation"])
                self.assertEqual(old, self.cs.read_bytes())

    def test_unknown_refresh_preserves_cs_and_frame_limit_even_with_override(self):
        before_upscale = json.loads(self.cs.read_text())["Upscaling"]
        report = tune(self.ctx, hardware=dict(self.hardware, refresh_hz=None), fps=90)
        self.assertIsNone(report["framerate_limit"])
        self.assertIsNone(report["frame_generation"])
        self.assertTrue(any("refresh unknown" in note for note in report["notes"]))
        after = json.loads(self.cs.read_text())
        self.assertEqual(before_upscale, after["Upscaling"])
        self.assertIs(True, after["Disable at Boot"]["Effects11"])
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

    def test_cs_features_ini_values_and_kept_values(self):
        import modops_mcm
        data = json.loads(self.cs.read_text())
        data.update({"Image Based Lighting": {"EnableIBL": 0}, "Extended Materials": {"EnableTerrain": 0},
                     "Screen Space Shadows": {"SampleCount": 1},
                     "HDR Display": {"enableHDR": False}, "Disable at Boot": {"UnifiedWater": True},
                     "Exponential Height Fog": {"enabled": 0}})
        self.cs.write_text(json.dumps(data, indent=1), encoding="utf-8")
        prefs = self.ctx.profile_dir / "SkyrimPrefs.ini"
        prefs.write_text("[Display]\nbFXAAEnabled=1\nfShadowDistance=8000\n[Particles]\niMaxDesired=750\n"
                         "[Decals]\nuMaxDecals=1000\n", encoding="utf-8")
        (self.ctx.profile_dir / "Skyrim.ini").write_text(
            "[General]\nuGridsToLoad=5\n[Display]\niShadowMapResolutionPrimary=2048\n"
            "[Decals]\nuMaxSkinDecalPerActor=60\n", encoding="utf-8")
        tune(self.ctx, hardware=self.hardware)
        cs = json.loads(self.cs.read_text())
        self.assertEqual(1, cs["Image Based Lighting"]["EnableIBL"])
        self.assertEqual(1, cs["Extended Materials"]["EnableTerrain"])
        self.assertEqual(3, cs["Screen Space Shadows"]["SampleCount"])
        self.assertIs(False, cs["HDR Display"]["enableHDR"])
        self.assertIs(True, cs["Disable at Boot"]["UnifiedWater"])
        self.assertEqual(0, cs["Exponential Height Fog"]["enabled"])
        self.assertIs(False, cs["Upscaling"]["frameGenerationAllowInMenus"])
        self.assertEqual(1, cs["Upscaling"]["frameGenerationMode"])
        ini = modops_stability._tune_values(prefs.read_text())
        game = modops_stability._tune_values((self.ctx.profile_dir / "Skyrim.ini").read_text())
        for key, value in {("display", "fshadowdistance"): "10000", ("display", "bdrawlandshadows"): "1",
                           ("display", "ireflectionresolutiondivider"): "1",
                           ("particles", "imaxdesired"): "2000", ("decals", "umaxdecals"): "2000",
                           ("display", "bfxaaenabled"): "0", ("display", "busetaa"): "0",
                           ("display", "bsaoenable"): "0",
                           ("display", "bscreenspacereflectionenabled"): "0"}.items():
            self.assertEqual([value], ini[key], key)
        for key, value in {("display", "ishadowmapresolutionprimary"): "4096",
                           ("decals", "umaxskindecalperactor"): "100",
                           ("general", "ugridstoload"): "5"}.items():
            self.assertEqual([value], game[key], key)
        dry = tune(self.ctx, dry_run=True, hardware=self.hardware)
        self.assertFalse(any("tk-dodge" in c["file"] for c in dry["changes"]))
        again = tune(self.ctx, hardware=self.hardware)
        self.assertEqual([], again["changes"])
        presets = modops.load_json(modops.ROOT / "config" / "mcm-presets.json")
        modops_mcm._validate(presets)
        self.assertNotIn("uTargetLockKey", presets["TrueDirectionalMovement"]["Keys"])
        self.assertEqual(1, presets["Precision"]["Hitstop"]["bEnableHitstop"])

    def test_cs_features_stored_as_booleans_snapshot_and_missing_notes(self):
        data = json.loads(self.cs.read_text())
        data.update({"Image Based Lighting": {"EnableIBL": False}, "Extended Materials": {"EnableTerrain": False}})
        self.cs.write_text(json.dumps(data, indent=1), encoding="utf-8")
        snapped = []
        tune(self.ctx, hardware=self.hardware, snapshot_fn=lambda paths: snapped.extend(paths) or self.base)
        cs = json.loads(self.cs.read_text())
        self.assertIs(True, cs["Image Based Lighting"]["EnableIBL"])
        self.assertIs(True, cs["Extended Materials"]["EnableTerrain"])
        self.assertIn(self.cs, snapped)

    def test_missing_owned_feature_key_fails_tune_without_writes(self):
        data = json.loads(self.cs.read_text())
        del data["Screen Space Shadows"]["SampleCount"]
        self.cs.write_text(json.dumps(data, indent=1), encoding="utf-8")
        before = {p: p.read_bytes() for p in (self.cs, self.custom, self.base_display, self.engine)}
        with self.assertRaisesRegex(ValueError, "Screen Space Shadows/SampleCount missing"):
            tune(self.ctx, hardware=self.hardware)
        self.assertEqual(before, {p: p.read_bytes() for p in before})
        self.assertFalse((self.ctx.profile_dir / "modops-tune.json").exists())

    def test_missing_owned_upscaling_key_fails_tune(self):
        data = json.loads(self.cs.read_text())
        del data["Upscaling"]["presetDLSS"]
        self.cs.write_text(json.dumps(data, indent=1), encoding="utf-8")
        before = self.cs.read_bytes()
        with self.assertRaisesRegex(ValueError, "Upscaling keys missing.*presetDLSS"):
            tune(self.ctx, hardware=self.hardware)
        self.assertEqual(before, self.cs.read_bytes())

    def test_dlaa_values_written_only_on_rtx(self):
        # Pinned source: doodlum/skyrim-community-shaders dd2677fc4020db1da91b39cebef3dbfbe8913983.
        # UpscaleMethod kDLSS = 3 and qualityMode 0 selects DLAA in the DLSS preset list.
        tune(self.ctx, hardware=self.hardware)
        settings = json.loads(self.cs.read_text())["Upscaling"]
        self.assertEqual((3, 0), (settings["upscaleMethod"], settings["qualityMode"]))
        data = json.loads(self.cs.read_text())
        data["Upscaling"].update(upscaleMethod=2, qualityMode=1)
        self.cs.write_text(json.dumps(data, indent=1), encoding="utf-8")
        tune(self.ctx, hardware=dict(self.hardware, gpu="AMD Radeon RX 7900 XTX"))
        settings = json.loads(self.cs.read_text())["Upscaling"]
        self.assertEqual((2, 1), (settings["upscaleMethod"], settings["qualityMode"]))

    def test_proxy_not_found_passes(self):
        report = modops_stability.dxgi_proxy_report(self.ctx)
        self.assertEqual(("PASS", [], []), (report["status"], report["found"], report["unknown"]))
        tune(self.ctx, hardware=self.hardware)

    def test_unowned_game_root_proxy_fails_tune(self):
        (self.game / "dxgi.dll").write_bytes(b"fake proxy")
        report = modops_stability.dxgi_proxy_report(self.ctx)
        self.assertEqual("FAIL", report["status"])
        self.assertEqual([("dxgi.dll", "game_root", None)],
                         [(r["proxy"], r["location"], r["owner"]) for r in report["unknown"]])
        with self.assertRaisesRegex(ValueError, "game-root DXGI/D3D proxy .*dxgi.dll .*PROXY_ALLOWLIST"):
            tune(self.ctx, hardware=self.hardware)

    def test_mod_and_overwrite_proxies_are_report_only(self):
        for root, owner in ((self.mo2 / "mods" / "ReShade", "ReShade"), (self.mo2 / "overwrite", "overwrite")):
            with self.subTest(owner=owner):
                root.mkdir(parents=True, exist_ok=True)
                (root / "d3d11.dll").write_bytes(b"fake proxy")
                if owner == "ReShade":
                    profile = self.ctx.profile_dir / "modlist.txt"
                    profile.write_text("+ReShade\n" + profile.read_text(encoding="utf-8"), encoding="utf-8")
                report = modops_stability.dxgi_proxy_report(self.ctx)
                self.assertEqual("PASS", report["status"])
                self.assertEqual([owner], [r["owner"] for r in report["found"]])
                tune(self.ctx, hardware=self.hardware)
                (root / "d3d11.dll").unlink()

    def test_game_root_copy_owned_by_allowlisted_mod_by_sha256(self):
        mod = self.mo2 / "mods" / "ReShade"
        mod.mkdir(parents=True)
        (mod / "dxgi.dll").write_bytes(b"fake proxy")
        profile = self.ctx.profile_dir / "modlist.txt"
        profile.write_text("+ReShade\n" + profile.read_text(encoding="utf-8"), encoding="utf-8")
        with mock.patch.dict(modops_stability.PROXY_ALLOWLIST, {"reshade": "test allowlist"}, clear=True):
            (self.game / "dxgi.dll").write_bytes(b"fake proxy")
            report = modops_stability.dxgi_proxy_report(self.ctx)
            self.assertEqual("PASS", report["status"])
            game = [r for r in report["found"] if r["location"] == "game_root"]
            self.assertEqual([("ReShade", True)], [(r["owner"], r["allowed"]) for r in game])
            tune(self.ctx, hardware=self.hardware)
            # Same name, different bytes: not the mod's file, so unowned again.
            (self.game / "dxgi.dll").write_bytes(b"other proxy")
            with self.assertRaisesRegex(ValueError, "game-root DXGI/D3D proxy"):
                tune(self.ctx, hardware=self.hardware)

    def test_root_receipt_sha_owns_game_root_copy(self):
        (self.game / "dxgi.dll").write_bytes(b"deployed by modops")
        digest = modops_stability._modops().sha256(self.game / "dxgi.dll")
        report = modops_stability.dxgi_proxy_report(self.ctx, root_receipt={"dxgi.dll": digest})
        self.assertEqual("PASS", report["status"])
        self.assertEqual("root-receipt", report["found"][0]["owner"])
        report = modops_stability.dxgi_proxy_report(self.ctx, root_receipt={"dxgi.dll": "0" * 64})
        self.assertEqual("FAIL", report["status"])

    def test_streamline_and_dlss_dlls_are_not_flagged(self):
        names = ("nvngx_dlss.dll", "sl.dlss.dll", "sl.interposer.dll", "sl.common.dll",
                 "sl.reflex.dll", "sl.pcl.dll", "nvngx_dlssg.dll")
        mod = self.mo2 / "mods" / "CommunityShaders"
        mod.mkdir(parents=True)
        for name in names:
            (self.game / name).write_bytes(b"streamline or dlss")
            (mod / name).write_bytes(b"streamline or dlss")
        report = modops_stability.dxgi_proxy_report(self.ctx)
        self.assertEqual(("PASS", [], []), (report["status"], report["found"], report["unknown"]))
        tune(self.ctx, hardware=self.hardware)

    def test_c1_preset_overrides_tune_and_kept_winner_passes_readback(self):
        preset = {"name": "t", "ini": {"SkyrimPrefs.ini": {"Display": {"iShadowMapResolution": 2048}}},
                  "cs": {"Screen Space Shadows": {"SampleCount": 1}, "Upscaling": {"qualityMode": 2,
                                                                                   "frameGenerationMode": 0}}}
        tune(self.ctx, hardware=self.hardware, preset=preset)
        self.assertIn("iShadowMapResolution = 2048", (self.ctx.profile_dir / "SkyrimPrefs.ini").read_text(encoding="utf-8"))
        cs = json.loads(self.cs.read_text(encoding="utf-8"))
        self.assertEqual((1, 2, 0), (cs["Screen Space Shadows"]["SampleCount"], cs["Upscaling"]["qualityMode"],
                                     cs["Upscaling"]["frameGenerationMode"]))
        self.assertEqual("FAIL", modops_stability.readback(self.ctx, hardware=self.hardware)["status"])  # no winner kept
        (self.ctx.profile_dir / "modops-c1.json").write_text(
            json.dumps({"winner": {"name": "t", "preset": preset}}), encoding="utf-8")
        self.assertEqual("PASS", modops_stability.readback(self.ctx, hardware=self.hardware)["status"])
        (self.ctx.profile_dir / "modops-c1.json").write_text(json.dumps({"winner": None}), encoding="utf-8")
        tune(self.ctx, hardware=self.hardware)   # no winner: back to the baseline values
        self.assertIn("iShadowMapResolution = 4096", (self.ctx.profile_dir / "SkyrimPrefs.ini").read_text(encoding="utf-8"))
        self.assertEqual(1, json.loads(self.cs.read_text(encoding="utf-8"))["Upscaling"]["frameGenerationMode"])
