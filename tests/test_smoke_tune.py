import contextlib, io, json, unittest
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops
import modops_stability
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
        for p in (self.engine, self.base_display, self.custom, self.lower_custom, self.cs):
            p.parent.mkdir(parents=True, exist_ok=True)
        self.engine.write_text("[Patches]\nbMaxStdIO = false\n", encoding="utf-8")
        self.base_display.write_text("[Render]\nFramerateLimit=60\n", encoding="utf-8")
        self.custom.write_text("[Render]\nFramerateLimit=237\nEnableVSync=false\n", encoding="utf-8")
        self.lower_custom.write_text("[Render]\nFramerateLimit=55\n", encoding="utf-8")
        self.cs.write_text(json.dumps({"Upscaling": { "upscaleMethod": 2, "qualityMode": 1, "frameGenerationMode": 0, "frameLimitMode": 1, "reflexLowLatencyMode": True, "frameGenerationAllowInMenus": True, "frameGenerationForceEnable": 0, "reflexLowLatencyBoost": False, "reflexUseMarkersToOptimize": False, "reflexUseFPSLimit": False, "presetDLSS": 0, "sharpnessEnabledDLSS": False}, "Image Based Lighting": {"EnableIBL": 1}, "Extended Materials": {"EnableTerrain": 1}, "Screen Space Shadows": {"SampleCount": 3}, "other": {"untouched": True}}, indent=2), encoding="utf-8")
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+High\n+Low\n+Engine\n+Display\n+Shaders\n")
        modops.write_json(self.ctx.profile_dir / "modops-c1.json", {"winner": {"preset": {"cs": {"Upscaling": {"frameGenerationMode": 1}}}}})  # a measured winner: ultra defaults, FG on
        self.hardware = {"width": 3840, "height": 2160, "refresh_hz": 240, "vrr": None, "gpu": "NVIDIA GeForce RTX 5090", "vram_mib": 32607, "cpu_cores": 8, "ram_bytes": 192 * 2**30}
    def add_mod(self, name, files=None, *, skse=True):
        base = self.mo2 / "mods" / name / ("SKSE/Plugins" if skse else "")
        base.mkdir(parents=True, exist_ok=True)
        for rel, data in (files or {}).items():
            p = base / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        ml = self.ctx.profile_dir / "modlist.txt"
        ml.write_text(f"+{name}\n" + ml.read_text(encoding="utf-8"), encoding="utf-8")
        return base
    def add_ngio(self):
        return self.add_mod("NGIO", {"NGIO-NG.dll": b"fixture NGIO"}) / "GrassControl.ini"
    def test_c1_fg_off_winner_caps_vrr_at_refresh_minus_5_with_nvidia_reflex(self):
        up = lambda r: {e["key"]: e["new"] for f in r["files"] if f["path"] == str(self.cs) for e in f["settings"] if e["section"] == "Upscaling"}
        off = tune(self.ctx, dry_run=True, hardware=dict(self.hardware, vrr=True), preset={"cs": {"Upscaling": {"frameGenerationMode": 0}}})  # C1 rolled FG back
        on, amd = tune(self.ctx, dry_run=True, hardware=dict(self.hardware, vrr=True)), tune(self.ctx, dry_run=True, hardware=dict(self.hardware, vrr=True, gpu="AMD Radeon RX 7900 XTX"))
        self.assertEqual(((False, 235, 0), (True, 117, 1)), tuple((r["frame_generation"], r["framerate_limit"], up(r)["frameGenerationMode"]) for r in (off, on)))
        self.assertEqual([(True, True, True, False)] * 2 + [(False, False, False, False)], [tuple(up(r)[k] for k in ("reflexLowLatencyMode", "reflexLowLatencyBoost", "reflexUseMarkersToOptimize", "reflexUseFPSLimit")) for r in (off, on, amd)])
    def test_hybrid_laptop_renders_on_dgpu_but_keeps_display_mode(self):
        def settings(_name, _index, ref):
            ref._obj.width, ref._obj.height, ref._obj.frequency = 2560, 1600, 240
            return 1
        dev = mock.Mock(description="Intel(R) UHD Graphics")
        gpus = [{"description": d, "vendor_id": v, "device_id": i, "vram_bytes": gib << 30} for d, v, i, gib in ((dev.description, 0x8086, 0x9A60, 1), ("NVIDIA GeForce RTX 4070 Laptop GPU", 0x10DE, 0x2820, 8))]
        with mock.patch.object(modops_stability, "_primary_display_device", return_value=dev), mock.patch.object(modops_stability.ctypes, "windll") as dll, mock.patch.object(modops_stability, "_nvsmi_lines", return_value=[]), mock.patch("modops_hardware.probe_dxgi_adapters", side_effect=[gpus, OSError("no DXGI")]):
            dll.user32.EnumDisplaySettingsW.side_effect = settings
            hw, fallback = modops_stability._tune_hardware(), modops_stability._tune_hardware()
        self.assertEqual(("NVIDIA GeForce RTX 4070 Laptop GPU", 8192, 2560, 1600, 240, dev.description), (*(hw[k] for k in ("gpu", "vram_mib", "width", "height", "refresh_hz")), fallback["gpu"]))
        up = {e["key"]: e["new"] for f in tune(self.ctx, dry_run=True, hardware=hw)["files"] if f["path"] == str(self.cs) for e in f["settings"]}
        self.assertEqual((3, True), (up["upscaleMethod"], up["reflexLowLatencyMode"]))
    def test_detected_non_vrr_display_beats_catalogue_default(self):
        modops.write_json(self.ctx.catalogue, {"scale": {"vrr": True}})
        r = tune(self.ctx, dry_run=True, hardware=dict(self.hardware, refresh_hz=60, vrr=False))
        self.assertEqual((False, "probe", 60), (r["policy"]["vrr"], r["policy"]["vrr_source"], r["framerate_limit"]))
    def test_older_cs_without_markers_and_144hz_preset_fg(self):
        up = lambda r: {e["key"]: e["new"] for f in r["files"] if f["path"] == str(self.cs) for e in f["settings"] if e["section"] == "Upscaling"}
        data = json.loads(self.cs.read_text(encoding="utf-8"))
        del data["Upscaling"]["reflexUseMarkersToOptimize"]
        self.cs.write_text(json.dumps(data), encoding="utf-8")
        for gpu in ("NVIDIA GeForce RTX 5090", "AMD Radeon RX 7900 XTX"):  # an older CS build without the markers key still tunes
            r = up(tune(self.ctx, dry_run=True, hardware=dict(self.hardware, gpu=gpu)))
            self.assertEqual((False, "NVIDIA" in gpu), ("reflexUseMarkersToOptimize" in r, r["reflexLowLatencyMode"]), gpu)
        r = tune(self.ctx, dry_run=True, hardware=dict(self.hardware, refresh_hz=144, vrr=True), preset={"cs": {"Upscaling": {"frameGenerationMode": 1}}})
        self.assertEqual((False, 141, 0), (r["frame_generation"], r["framerate_limit"], up(r)["frameGenerationMode"]))  # preset FG never beats the FG-off cap
    def test_ngio_ied_oar_and_quickloot_files(self):
        tune(self.ctx, hardware=self.hardware)
        self.assertFalse((self.mo2 / "overwrite" / "SKSE" / "Plugins" / "GrassControl.ini").exists())
        self.add_ngio()
        self.assertRaisesRegex(OSError, "snapshot denied", lambda: tune(self.ctx, hardware=self.hardware, snapshot_fn=mock.Mock(side_effect=OSError("snapshot denied"))))
        ow = self.mo2 / "overwrite" / "SKSE" / "Plugins" / "GrassControl.ini"
        self.assertFalse(ow.exists())
        res = tune(self.ctx, hardware=self.hardware)
        self.assertTrue(b"Asked-Enable-Raycast-Warning = true" in ow.read_bytes() and b"Ray-cast-error-message" not in ow.read_bytes())
        manifest = json.loads((Path(res["snapshot"]) / "manifest.json").read_text())
        self.assertTrue(any(r["rel"] == "overwrite/SKSE/Plugins/GrassControl.ini" and r["exists"] is False for r in manifest["records"]))
        before = ow.read_bytes()
        self.assertIsNone(tune(self.ctx, hardware=self.hardware)["snapshot"])
        self.assertEqual(before, ow.read_bytes())
        modops.restore(Path(res["snapshot"]))
        self.assertFalse(ow.exists())
        target = self.mo2 / "mods" / "NGIO" / "SKSE" / "Plugins" / "GrassControl.ini"
        for asked, warn in (("true", "false"), ("false", "true")):
            with self.subTest(asked=asked):
                raw = f"[Debug]\r\nAsked-Enable-Raycast-Warning = {asked} ; owner\r\n[RayCastConfig]\r\nRay-cast-error-message = {warn}\r\n".encode()
                target.write_bytes(raw)
                r2 = tune(self.ctx, hardware=self.hardware)
                upd = target.read_bytes()
                self.assertTrue(b"Asked-Enable-Raycast-Warning = true ; owner\r\n" in upd and f"Ray-cast-error-message = {warn}".encode() in upd and upd.count(b"\n") == upd.count(b"\r\n"))
                if asked == "false":
                    self.assertNotEqual(raw, upd)
                    modops.restore(Path(r2["snapshot"]))
                    self.assertEqual(raw, target.read_bytes())
        raw_bom = b"\xef\xbb\xbf[Debug]\r\n; owner comment\r\n[RayCastConfig]\r\nRay-cast-error-message = false\r\n"
        target.write_bytes(raw_bom)
        r3 = tune(self.ctx, hardware=self.hardware)
        upd3 = target.read_bytes()
        self.assertTrue(upd3.startswith(b"\xef\xbb\xbf") and b"; owner comment\r\n" in upd3 and b"Ray-cast-error-message = false\r\n" in upd3 and b"Asked-Enable-Raycast-Warning = true\r\n" in upd3)
        modops.restore(Path(r3["snapshot"]))
        self.assertEqual(raw_bom, target.read_bytes())
        target.write_text("[Debug]\n", encoding="utf-8")
        ow.parent.mkdir(parents=True, exist_ok=True)
        raw_ow = b"[Debug]\nAsked-Enable-Raycast-Warning=false\n"
        ow.write_bytes(raw_ow)
        r4 = tune(self.ctx, hardware=self.hardware)
        self.assertEqual(("[Debug]\n", True), (target.read_text(encoding="utf-8"), b"Asked-Enable-Raycast-Warning = true\n" in ow.read_bytes()))
        modops.restore(Path(r4["snapshot"]))
        self.assertEqual(raw_ow, ow.read_bytes())
        self.setUp()
        orig = b"\xef\xbb\xbf[GUI]\r\nDisableIntroBanner=false ; owner\r\nOther=kept\r\n"
        ied = self.add_mod("IED", {"ImmersiveEquipmentDisplays.dll": b"fixture", "ImmersiveEquipmentDisplays.ini": orig})
        res = tune(self.ctx, hardware=self.hardware)
        upd = (ied / "ImmersiveEquipmentDisplays.ini").read_bytes()
        self.assertTrue(upd.startswith(b"\xef\xbb\xbf") and b"DisableIntroBanner = true ; owner\r\n" in upd and b"Other=kept\r\n" in upd)
        modops.restore(Path(res["snapshot"]))
        self.assertEqual(orig, (ied / "ImmersiveEquipmentDisplays.ini").read_bytes())
        (ied / "ImmersiveEquipmentDisplays.ini").unlink()
        ow_ied = self.mo2 / "overwrite" / "SKSE" / "Plugins" / "ImmersiveEquipmentDisplays.ini"
        res2 = tune(self.ctx, hardware=self.hardware)
        self.assertIn(b"DisableIntroBanner = true", ow_ied.read_bytes())
        modops.restore(Path(res2["snapshot"]))
        self.assertFalse(ow_ied.exists())
        oar = self.add_mod("OAR", {"OpenAnimationReplacer.dll": b"fixture", "OpenAnimationReplacer.ini": "[UI]\nbShowWelcomeBanner=true\n"})
        tune(self.ctx, hardware=self.hardware)
        self.assertIn("bShowWelcomeBanner = false", (oar / "OpenAnimationReplacer.ini").read_text(encoding="utf-8"))
        self.setUp()
        raw_ql = b'{\n\t// comment\n\t"logLevel": "trace",\n\t"logFlush": "trace",\n\t"logEvents": false\n}\n'
        src = self.add_mod("QuickLoot", {"QuickLootIE.json": raw_ql}) / "QuickLootIE.json"
        tgt_ql = self.mo2 / "overwrite" / "SKSE" / "Plugins" / "QuickLootIE.json"
        res_ql = tune(self.ctx, hardware=self.hardware)
        self.assertEqual((raw_ql, raw_ql.replace(b'"trace"', b'"info"')), (src.read_bytes(), tgt_ql.read_bytes()))
        self.assertIsNone(tune(self.ctx, hardware=self.hardware)["snapshot"])
        modops.restore(Path(res_ql["snapshot"]))
        self.assertFalse(tgt_ql.exists())
        src.write_bytes(raw_ql.replace(b'"logFlush": "trace"', b'"logFlush": "warn"'))
        tune(self.ctx, hardware=self.hardware)
        self.assertTrue(b'"logFlush": "warn"' in tgt_ql.read_bytes() and b'"logLevel": "info"' in tgt_ql.read_bytes())
    def test_ultra_ini_readback_plugin_quality_and_vrr(self):
        tune(self.ctx, hardware=self.hardware)
        prefs = self.ctx.profile_dir / "SkyrimPrefs.ini"
        ptxt = prefs.read_text(encoding="utf-8")
        for key in ("bUsePrecipitationOcclusion", "bEnableImprovedSnow", "bEnableProjecteUVDiffuseNormals", "bToggleSparkles"):
            self.assertIn(key + " = 1", ptxt)
        self.assertEqual(("PASS", True), (modops_stability.readback(self.ctx, hardware=self.hardware)["status"], "LogLevel = message" in self.base_display.read_text(encoding="utf-8")))
        shadow = self.mo2 / "overwrite" / "SKSE" / "Plugins" / "SSEDisplayTweaks_Custom.ini"
        shadow.parent.mkdir(parents=True)
        shadow.write_text("[Render]\nFramerateLimit=60\n", encoding="utf-8")
        res = modops_stability.readback(self.ctx, hardware=self.hardware)
        self.assertTrue(res["status"] == "FAIL" and any(str(shadow) in d and "FramerateLimit" in d and "'60'" in d for d in res["differences"]), res["differences"])
        shadow.unlink()
        prefs.write_text(ptxt.replace("bToggleSparkles = 1", "bToggleSparkles = 0"), encoding="utf-8")
        self.assertTrue(any("bToggleSparkles" in d and "expected '1'" in d for d in modops_stability.readback(self.ctx, hardware=self.hardware)["differences"]))
        prefs.write_text(ptxt.replace("bToggleSparkles = 1", "BTOGGLESPARKLES = true").replace("fShadowDistance = 10000", "fShadowDistance = 10000.000000"), encoding="utf-8")
        self.assertEqual([], modops_stability.readback(self.ctx, hardware=self.hardware)["differences"])
        self.setUp()
        plugins = self.add_mod("Plugins", { "CBPCSystem.ini": "SkipFrames = 0 #keep\nSkipFramesPelvis = 1       #decrease for smoother\nActorBounceDistance = 2048 #I suggest 4096\n", "ImmersiveEquipmentDisplays.ini": "[General]\nLogLevel=debug\n", "AnimationMotionRevolution.ini": "[Debug]\nuLogLevel=1\n"})
        tune(self.ctx, hardware=self.hardware)
        txt = (plugins / "CBPCSystem.ini").read_text(encoding="utf-8")
        self.assertTrue(("SkipFramesPelvis = 0       #decrease" in txt and "ActorBounceDistance = 4096 #I suggest" in txt and "[]" not in txt) and ("LogLevel = message" in (plugins / "ImmersiveEquipmentDisplays.ini").read_text(encoding="utf-8") and "uLogLevel = 2" in (plugins / "AnimationMotionRevolution.ini").read_text(encoding="utf-8")))
        self.assertIsNone(tune(self.ctx, hardware=self.hardware)["snapshot"])
        (plugins / "CBPCSystem.ini").write_text("SkipFrames = 0\n", encoding="utf-8")
        tune(self.ctx, hardware=self.hardware)
        self.assertEqual("SkipFrames = 0\n", (plugins / "CBPCSystem.ini").read_text(encoding="utf-8"))
        self.setUp()
        for vrr in (True, False, None):
            with self.subTest(vrr=vrr):
                res = tune(self.ctx, dry_run=True, hardware=dict(self.hardware, vrr=vrr))
                exp = 117 if vrr is True else 120
                self.assertEqual((exp, True), (res["framerate_limit"], res["frame_generation"]))
                tgt = next(x for x in res["changes"] if x["key"] == "FramerateLimit")
                self.assertEqual((str(self.custom), ["237"], str(exp), str(self.base_display), "true"), (tgt["file"], tgt["old"], tgt["new"], next(x for x in res["changes"] if x["key"] == "Resolution")["file"], next(x for x in res["changes"] if x["key"] == "EnableVSync")["new"]))
        self.assertTrue("FramerateLimit=237" in self.custom.read_text() and "FramerateLimit=55" in self.lower_custom.read_text())
        self.catalog([])
        cat = modops.load_json(self.ctx.catalogue)
        cat["scale"] = {"frame_limit": "auto", "vrr": True}
        modops.write_json(self.ctx.catalogue, cat)
        for cli, exp, src, cap in ((None, None, "probe", 120), ("off", False, "cli", 120), ("unknown", None, "cli", 120), ("on", True, "cli", 117)):
            rep = tune(self.ctx, hardware=self.hardware, vrr=cli, dry_run=True)
            self.assertEqual((exp, src, cap), (rep["policy"]["vrr"], rep["policy"]["vrr_source"], rep["framerate_limit"]))
        del cat["scale"]["vrr"]
        modops.write_json(self.ctx.catalogue, cat)
        self.assertTrue((("probe", 117)) == ((lambda r: (r["policy"]["vrr_source"], r["framerate_limit"]))(tune(self.ctx, hardware=dict(self.hardware, vrr=True), dry_run=True))) and ((True, 90)) == ((lambda r: (r["frame_generation"], r["framerate_limit"]))(tune(self.ctx, hardware=self.hardware, fps=90, vrr="on", dry_run=True))))
        cat["scale"] = {"vrr": True}
        modops.write_json(self.ctx.catalogue, cat)
        modops.write_json(self.ctx.profile_dir / ".modops-minimal-profile.json", {"schema": "modops.minimal-profile.v1", "profile": "Smoke"})
        out = io.StringIO()
        with mock.patch.object(modops_stability, "_tune_hardware", return_value=self.hardware), contextlib.redirect_stdout(out):
            status = modops.main(["tune", "--profile", "Smoke", "--mo2", str(self.mo2), "--ini-dir", str(self.ini), "--catalog", str(self.ctx.catalogue), "--vrr", "off", "--dry-run"])
        rep3 = json.loads(out.getvalue())
        self.assertEqual((0, False, "cli", 120), (status, rep3["policy"]["vrr"], rep3["policy"]["vrr_source"], rep3["framerate_limit"]))
    def test_cs_edge_cases_bom_rollback_and_go_failure(self):
        data = json.loads(self.cs.read_text(encoding="utf-8"))
        data["Disable at Boot"] = {"Upscaling": False, "Other": "繁體"}
        self.cs.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        tune(self.ctx, hardware=self.hardware)
        upd = json.loads(self.cs.read_text(encoding="utf-8"))
        self.assertTrue((({"Upscaling": False, "Other": "繁體", "Effects11": True}, 3, 0, 1)) == ((upd["Disable at Boot"], upd["Upscaling"]["upscaleMethod"], upd["Upscaling"]["qualityMode"], upd["Upscaling"]["frameGenerationMode"])) and ("繁體") in (self.cs.read_text(encoding="utf-8")))
        self.setUp()
        d2 = json.loads(self.cs.read_text(encoding="utf-8"))
        d2["Disable at Boot"] = {"UnifiedWater": True, "Effects11": False}
        self.cs.write_text(json.dumps(d2, indent=1), encoding="utf-8")
        res = tune(self.ctx, hardware=self.hardware)
        self.assertTrue(({"UnifiedWater": True, "Effects11": True}) == (json.loads(self.cs.read_text())["Disable at Boot"]) and (("Disable at Boot", "Effects11", False, True)) in ([(c["section"], c["key"], c["old"], c["new"]) for c in res["changes"] if c["key"] == "Effects11"]) and ([]) == ([c for c in tune(self.ctx, hardware=self.hardware)["changes"] if c["key"] == "Effects11"]))
        self.setUp()
        self.assertNotIn("Disable at Boot", json.loads(self.cs.read_text()))
        tune(self.ctx, hardware=self.hardware)
        self.assertEqual({"Effects11": True}, json.loads(self.cs.read_text())["Disable at Boot"])
        d3 = json.loads(self.cs.read_text())
        d3["Disable at Boot"] = ["not", "an", "object"]
        self.cs.write_text(json.dumps(d3), encoding="utf-8")
        before = self.cs.read_bytes()
        self.assertRaisesRegex(ValueError, "Disable at Boot' is not an object", lambda: tune(self.ctx, hardware=self.hardware))
        self.assertEqual(before, self.cs.read_bytes())
        self.setUp()
        orig = json.loads(self.cs.read_text())
        feats = {k: orig[k] for k in ("Image Based Lighting", "Extended Materials", "Screen Space Shadows")}
        for data in ({"Disable at Boot": {"Upscaling": False}, **feats}, {"Upscaling": {}, **feats}):
            with self.subTest(data=data):
                self.cs.write_text(json.dumps(data), encoding="utf-8")
                old = self.cs.read_bytes()
                rep = tune(self.ctx, hardware=self.hardware, dry_run=True)
                self.assertTrue(any("missing or empty" in n for n in rep["notes"]) and not rep["frame_generation"] and old == self.cs.read_bytes())
        self.cs.write_text(json.dumps(orig), encoding="utf-8")
        rep_unk = tune(self.ctx, hardware=dict(self.hardware, refresh_hz=None), fps=90)
        self.assertTrue((rep_unk["framerate_limit"], rep_unk["frame_generation"]) == (None, None) and any("refresh unknown" in n for n in rep_unk["notes"]))
        after = json.loads(self.cs.read_text())
        self.assertTrue(after["Upscaling"] == orig["Upscaling"] and after["Disable at Boot"]["Effects11"] is True and b"FramerateLimit=237" in self.custom.read_bytes())
        d60 = json.loads(self.cs.read_text())
        d60["Upscaling"]["frameGenerationMode"] = 1
        self.cs.write_text(json.dumps(d60), encoding="utf-8")
        r60 = tune(self.ctx, hardware=dict(self.hardware, refresh_hz=60))
        self.assertEqual((60, 0), (r60["framerate_limit"], json.loads(self.cs.read_text())["Upscaling"]["frameGenerationMode"]))
        self.cs.unlink()
        for refresh, vrr, exp in ((60, False, 60), (144, True, 141), (240, True, 235), (240, False, 240), (240, None, 240)):  # FG off on 200 Hz+ VRR keeps 5 fps of headroom
            with self.subTest(refresh=refresh, vrr=vrr):
                r = tune(self.ctx, dry_run=True, fps="auto", hardware=dict(self.hardware, refresh_hz=refresh, vrr=vrr))  # "auto" clears the fps=90 saved above
                self.assertTrue(not r["frame_generation"] and r["framerate_limit"] == exp and any("not found" in n for n in r["notes"]))
        self.setUp()
        prefs, ini = self.ctx.profile_dir / "SkyrimPrefs.ini", self.ctx.profile_dir / "Skyrim.ini"
        prefs.write_bytes(b"\xef\xbb\xbf[Display]\r\n; comment\r\nbFull Screen=1 ; keep\r\nbFull Screen=1\r\nOther=42\r\n")
        ini.write_bytes(b"[Papyrus]\r\nfExtraTaskletBudgetMS=3\r\nfExtraTaskletBudgetMS=4\r\n")
        res = tune(self.ctx, hardware=self.hardware)
        data = prefs.read_bytes()
        self.assertTrue(data.startswith(b"\xef\xbb\xbf") and data.count(b"\n") == data.count(b"\r\n") and data.count(b"bFull Screen") == 1 and b"; comment\r\n" in data and b"; keep" in data and b"Other=42" in data and ini.read_bytes().count(b"fExtraTaskletBudgetMS") == 1 and Path(res["snapshot"]).is_dir())
        tracked = (prefs, ini, self.custom, self.base_display, self.cs, self.ctx.profile_dir / "modops-tune.json")
        before = {p: p.read_bytes() for p in tracked}
        again = tune(self.ctx, hardware=self.hardware)
        self.assertEqual(([], None, before), (again["changes"], again["snapshot"], {p: p.read_bytes() for p in tracked}))
        s = json.loads(self.cs.read_text())["Upscaling"]
        self.assertEqual((3, 0, 1, 0, True, True, True, False), (s["upscaleMethod"], s["qualityMode"], s["frameGenerationMode"], s["frameLimitMode"], s["reflexLowLatencyMode"], s["reflexLowLatencyBoost"], s["reflexUseMarkersToOptimize"], s["reflexUseFPSLimit"]))
        receipt = self.ctx.profile_dir / "modops-tune.json"
        receipt.unlink()
        r_rec = tune(self.ctx, hardware=self.hardware)
        self.assertEqual(([], True, self.hardware), (r_rec["changes"], receipt.is_file(), json.loads(receipt.read_text())["hardware"]))
        self.setUp()
        ow = self.mo2 / "overwrite" / "SKSE" / "Plugins" / "SSEDisplayTweaks_Custom.ini"
        ow.parent.mkdir(parents=True, exist_ok=True)
        orig_ow = b"[Render]\nFramerateLimit=90\n"
        ow.write_bytes(orig_ow)
        r_ow = tune(self.ctx, hardware=self.hardware)
        self.assertTrue(b"FramerateLimit = 120" in ow.read_bytes() and "FramerateLimit=237" in self.custom.read_text())
        modops.restore(Path(r_ow["snapshot"]))
        self.assertEqual(orig_ow, ow.read_bytes())
        ow.unlink()
        paths = (self.engine, self.custom, self.base_display, self.cs)
        snap_before, orig_replace = {p: p.read_bytes() for p in paths}, modops_stability.os.replace
        with mock.patch.object(modops_stability.os, "replace", side_effect=lambda s, d: (_ for _ in ()).throw(OSError("injected replace failure")) if Path(d) == self.custom else orig_replace(s, d)),  self.assertRaisesRegex(OSError, "injected replace failure"):
            tune(self.ctx, hardware=self.hardware)
        self.assertEqual((snap_before, False), ({p: p.read_bytes() for p in paths}, self.custom.with_name(self.custom.name + ".modops-tmp").exists()))
        self.setUp()
        self.catalog([self.entry(n) for n in ("High", "Low", "Engine", "Display", "Shaders")])
        modops.write_json(self.ctx.profile_dir / ".modops-minimal-profile.json", {"schema": "modops.minimal-profile.v1", "profile": "Smoke"})
        paths = (self.engine, self.custom, self.base_display, self.cs, self.ctx.profile_dir / "modlist.txt")
        before = {p: p.read_bytes() for p in paths}
        with mock.patch.object(modops, "ensure_7zip", return_value=self.base / "7za.exe"), mock.patch.object(modops, "ensure_skse"),  mock.patch.object(modops, "ensure_engine_part2"), mock.patch.object(modops, "repair_mod_acls"),  mock.patch.object(modops, "write_profile"), mock.patch.object(modops, "acquire", return_value={}),  mock.patch.object(modops_stability, "hardware_report", return_value={}), mock.patch.object(modops_stability, "disk_preflight", return_value={"warnings": []}),  mock.patch.object(modops_stability, "capacity", return_value={"over_capacity": False}), mock.patch.object(modops_stability, "_tune_hardware", return_value=self.hardware),  mock.patch("modops_mcm.apply", return_value={"blockers": []}), mock.patch.object(modops_stability, "skse_scan", side_effect=ValueError("after tune")),  self.assertRaisesRegex(ValueError, "after tune"):
            modops.run_go(self.args)
        self.assertEqual(before, {p: p.read_bytes() for p in paths})
    def test_cs_features_mcm_dlaa_dxgi_proxies_and_c1_preset(self):
        import modops_mcm
        data = json.loads(self.cs.read_text())
        data.update({"Image Based Lighting": {"EnableIBL": 0}, "Extended Materials": {"EnableTerrain": 0}, "Screen Space Shadows": {"SampleCount": 1}, "HDR Display": {"enableHDR": False}, "Disable at Boot": {"UnifiedWater": True}, "Exponential Height Fog": {"enabled": 0}})
        self.cs.write_text(json.dumps(data, indent=1), encoding="utf-8")
        prefs = self.ctx.profile_dir / "SkyrimPrefs.ini"
        prefs.write_text("[Display]\nbFXAAEnabled=1\nfShadowDistance=8000\n[Particles]\niMaxDesired=750\n[Decals]\nuMaxDecals=1000\n", encoding="utf-8")
        (self.ctx.profile_dir / "Skyrim.ini").write_text("[General]\nuGridsToLoad=5\n[Display]\niShadowMapResolutionPrimary=2048\n[Decals]\nuMaxSkinDecalPerActor=60\n", encoding="utf-8")
        tune(self.ctx, hardware=self.hardware)
        cs = json.loads(self.cs.read_text())
        self.assertEqual((1, 1, 3, False, True, 0, False, 1), (cs["Image Based Lighting"]["EnableIBL"], cs["Extended Materials"]["EnableTerrain"], cs["Screen Space Shadows"]["SampleCount"], cs["HDR Display"]["enableHDR"], cs["Disable at Boot"]["UnifiedWater"], cs["Exponential Height Fog"]["enabled"], cs["Upscaling"]["frameGenerationAllowInMenus"], cs["Upscaling"]["frameGenerationMode"]))
        ini, game = modops_stability._tune_values(prefs.read_text()), modops_stability._tune_values((self.ctx.profile_dir / "Skyrim.ini").read_text())
        for k, v in {("display", "fshadowdistance"): "10000", ("display", "bdrawlandshadows"): "1", ("display", "ireflectionresolutiondivider"): "1", ("particles", "imaxdesired"): "2000", ("decals", "umaxdecals"): "2000", ("display", "bfxaaenabled"): "0", ("display", "busetaa"): "0", ("display", "bsaoenable"): "0", ("display", "bscreenspacereflectionenabled"): "0"}.items():
            self.assertEqual([v], ini[k], k)
        for k, v in {("display", "ishadowmapresolutionprimary"): "4096", ("decals", "umaxskindecalperactor"): "100", ("general", "ugridstoload"): "5"}.items():
            self.assertEqual([v], game[k], k)
        self.assertTrue(not (any("tk-dodge" in c["file"] for c in tune(self.ctx, dry_run=True, hardware=self.hardware)["changes"])) and ([]) == (tune(self.ctx, hardware=self.hardware)["changes"]))
        presets = modops.load_json(modops.ROOT / "config" / "mcm-presets.json")
        modops_mcm._validate(presets)
        self.assertTrue("uTargetLockKey" not in presets["TrueDirectionalMovement"]["Keys"] and presets["Precision"]["Hitstop"]["bEnableHitstop"] == 1)
        d2 = json.loads(self.cs.read_text())
        d2.update({"Image Based Lighting": {"EnableIBL": False}, "Extended Materials": {"EnableTerrain": False}})
        self.cs.write_text(json.dumps(d2, indent=1), encoding="utf-8")
        snapped = []
        tune(self.ctx, hardware=self.hardware, snapshot_fn=lambda ps: snapped.extend(ps) or self.base)
        cs2 = json.loads(self.cs.read_text())
        self.assertTrue(cs2["Image Based Lighting"]["EnableIBL"] is True and cs2["Extended Materials"]["EnableTerrain"] is True and self.cs in snapped)
        for path, msg in ((("Screen Space Shadows", "SampleCount"), "Screen Space Shadows/SampleCount missing"), (("Upscaling", "presetDLSS"), "Upscaling keys missing.*presetDLSS")):
            with self.subTest(key=path):
                self.setUp()
                data = json.loads(self.cs.read_text())
                del data[path[0]][path[1]]
                self.cs.write_text(json.dumps(data, indent=1), encoding="utf-8")
                before = {p: p.read_bytes() for p in (self.cs, self.custom, self.base_display, self.engine)}
                self.assertRaisesRegex(ValueError, msg, lambda: tune(self.ctx, hardware=self.hardware))
                self.assertTrue((before) == ({p: p.read_bytes() for p in before}) and not ((self.ctx.profile_dir / "modops-tune.json").exists()))
        self.setUp()
        tune(self.ctx, hardware=self.hardware)
        s = json.loads(self.cs.read_text())["Upscaling"]
        self.assertEqual((3, 0), (s["upscaleMethod"], s["qualityMode"]))
        d = json.loads(self.cs.read_text())
        d["Upscaling"].update(upscaleMethod=2, qualityMode=1)
        self.cs.write_text(json.dumps(d, indent=1), encoding="utf-8")
        tune(self.ctx, hardware=dict(self.hardware, gpu="AMD Radeon RX 7900 XTX"))
        s2 = json.loads(self.cs.read_text())["Upscaling"]
        self.assertEqual((2, 1), (s2["upscaleMethod"], s2["qualityMode"]))
        self.setUp()
        rep = modops_stability.dxgi_proxy_report(self.ctx)
        self.assertEqual(("PASS", [], []), (rep["status"], rep["found"], rep["unknown"]))
        tune(self.ctx, hardware=self.hardware)
        (self.game / "dxgi.dll").write_bytes(b"fake proxy")
        rep_bad = modops_stability.dxgi_proxy_report(self.ctx)
        self.assertEqual(("FAIL", [("dxgi.dll", "game_root", None)]), (rep_bad["status"], [(r["proxy"], r["location"], r["owner"]) for r in rep_bad["unknown"]]))
        self.assertRaisesRegex(ValueError, "game-root DXGI/D3D proxy .*dxgi.dll .*PROXY_ALLOWLIST", lambda: tune(self.ctx, hardware=self.hardware))
        (self.game / "dxgi.dll").unlink()
        for root, owner in ((self.mo2 / "mods" / "ReShade", "ReShade"), (self.mo2 / "overwrite", "overwrite")):
            with self.subTest(owner=owner):
                root.mkdir(parents=True, exist_ok=True)
                (root / "d3d11.dll").write_bytes(b"fake proxy")
                if owner == "ReShade":
                    ml = self.ctx.profile_dir / "modlist.txt"
                    ml.write_text("+ReShade\n" + ml.read_text(encoding="utf-8"), encoding="utf-8")
                r_ok = modops_stability.dxgi_proxy_report(self.ctx)
                self.assertEqual(("PASS", [owner]), (r_ok["status"], [r["owner"] for r in r_ok["found"]]))
                tune(self.ctx, hardware=self.hardware)
                (root / "d3d11.dll").unlink()
        self.add_mod("ReShade", {"dxgi.dll": b"fake proxy"}, skse=False)
        with mock.patch.dict(modops_stability.PROXY_ALLOWLIST, {"reshade": "test allowlist"}, clear=True):
            (self.game / "dxgi.dll").write_bytes(b"fake proxy")
            r_al = modops_stability.dxgi_proxy_report(self.ctx)
            self.assertEqual(("PASS", [("ReShade", True)]), (r_al["status"], [(r["owner"], r["allowed"]) for r in r_al["found"] if r["location"] == "game_root"]))
            tune(self.ctx, hardware=self.hardware)
            (self.game / "dxgi.dll").write_bytes(b"other proxy")
            self.assertRaisesRegex(ValueError, "game-root DXGI/D3D proxy", lambda: tune(self.ctx, hardware=self.hardware))
        self.setUp()
        (self.game / "dxgi.dll").write_bytes(b"deployed by modops")
        dig = modops_stability._modops().sha256(self.game / "dxgi.dll")
        self.assertTrue((("PASS", "root-receipt")) == ((modops_stability.dxgi_proxy_report(self.ctx, root_receipt={"dxgi.dll": dig})["status"], modops_stability.dxgi_proxy_report(self.ctx, root_receipt={"dxgi.dll": dig})["found"][0]["owner"])) and ("FAIL") == (modops_stability.dxgi_proxy_report(self.ctx, root_receipt={"dxgi.dll": "0" * 64})["status"]))
        (self.game / "dxgi.dll").unlink()
        cs_dir = self.mo2 / "mods" / "CommunityShaders"
        cs_dir.mkdir(parents=True)
        for name in ("nvngx_dlss.dll", "sl.dlss.dll", "sl.interposer.dll", "sl.common.dll", "sl.reflex.dll", "sl.pcl.dll", "nvngx_dlssg.dll"):
            (self.game / name).write_bytes(b"streamline or dlss")
            (cs_dir / name).write_bytes(b"streamline or dlss")
        r_sl = modops_stability.dxgi_proxy_report(self.ctx)
        self.assertEqual(("PASS", [], []), (r_sl["status"], r_sl["found"], r_sl["unknown"]))
        preset = {"name": "t", "ini": {"SkyrimPrefs.ini": {"Display": {"iShadowMapResolution": 2048}}}, "cs": {"Screen Space Shadows": {"SampleCount": 1}, "Upscaling": {"qualityMode": 2, "frameGenerationMode": 0}}}
        tune(self.ctx, hardware=self.hardware, preset=preset)
        self.assertIn("iShadowMapResolution = 2048", (self.ctx.profile_dir / "SkyrimPrefs.ini").read_text(encoding="utf-8"))
        cs = json.loads(self.cs.read_text(encoding="utf-8"))
        self.assertEqual((1, 2, 0, "FAIL"), (cs["Screen Space Shadows"]["SampleCount"], cs["Upscaling"]["qualityMode"], cs["Upscaling"]["frameGenerationMode"], modops_stability.readback(self.ctx, hardware=self.hardware)["status"]))
        (self.ctx.profile_dir / "modops-c1.json").write_text(json.dumps({"winner": {"name": "t", "preset": preset}}), encoding="utf-8")
        self.assertEqual("PASS", modops_stability.readback(self.ctx, hardware=self.hardware)["status"])
        (self.ctx.profile_dir / "modops-c1.json").write_text(json.dumps({"winner": None}), encoding="utf-8")
        tune(self.ctx, hardware=self.hardware, preset={})
        self.assertTrue("iShadowMapResolution = 4096" in (self.ctx.profile_dir / "SkyrimPrefs.ini").read_text(encoding="utf-8") and json.loads(self.cs.read_text(encoding="utf-8"))["Upscaling"]["frameGenerationMode"] == 1)
    def cs206(self, display, plugins="*Skyrim.esm\n*Azurite Weathers III.esp\n", trp=True):
        data = json.loads(self.cs.read_text(encoding="utf-8"))
        data["Version"] = "2-0-6-0"
        self.cs.write_text(json.dumps(data, indent=1), encoding="utf-8")
        (self.ctx.profile_dir / "modops-hardware-report.json").write_text(json.dumps({"display": display}), encoding="utf-8")
        modops.write_text(self.ctx.profile_dir / "plugins.txt", plugins)
        if trp: self.add_mod("TRP", {"TheosRenderPipeline.dll": b"fixture", "TheosRenderPipeline.ini": "[FrameGeneration]\nEnabled=false\n"})
    def test_cs206_native_hdr10_weather_and_trp_deconflict(self):
        self.cs206({"hdr_active": True, "peak_nits": 1037.5, "sdr_white_nits": 480.0})
        with mock.patch("modops_hardware.read_autohdr", return_value=False), mock.patch("modops_hardware.apply_os_optimization") as heal:
            tune(self.ctx, hardware=self.hardware)
            cs = json.loads(self.cs.read_text(encoding="utf-8"))
            self.assertEqual({"dontShowHDRWarning": True, "enableHDR": True, "hdrAutoDetected": True, "hdrPaperWhite": 203, "hdrPeakNits": 1038, "hdrUIBrightness": 1.0}, cs["HDR Display"])
            self.assertEqual((True, True, True), tuple(cs["Disable at Boot"][k] for k in ("Effects11", "PhysicalSky", "PostProcessing")))
            self.assertEqual({"activePackId": "", "baselinePackIds": ["Theos Render Pipeline"], "defaultPacksSeen": ["Default Physical Sky", "Default Post Processing"]}, cs["Presets"])
            self.assertIn("bUse64bitsHDRRenderTarget = 1", (self.ctx.profile_dir / "SkyrimPrefs.ini").read_text(encoding="utf-8"))
            self.assertEqual({"status": "PASS", "differences": []}, modops_stability.readback(self.ctx, hardware=self.hardware))
            self.assertIsNone(tune(self.ctx, hardware=self.hardware)["snapshot"])
            heal.assert_not_called()
    def test_cs206_sdr_monitor_without_weather_or_trp(self):
        self.cs206({"hdr_active": False, "peak_nits": 80.0}, plugins="*Skyrim.esm\nAzurite Weathers III.esp\n", trp=False)  # inactive weather row
        tune(self.ctx, hardware=self.hardware)
        cs = json.loads(self.cs.read_text(encoding="utf-8"))
        self.assertEqual(({"enableHDR": False}, False, True), (cs["HDR Display"], "Presets" in cs, cs["Disable at Boot"]["Effects11"]))
        self.assertFalse({"PhysicalSky", "PostProcessing"} & set(cs["Disable at Boot"]))
        self.assertEqual("PASS", modops_stability.readback(self.ctx, hardware=self.hardware)["status"])
        self.cs.write_text(json.dumps(dict(cs, Presets={"baselinePackIds": ["My Pack"]})), encoding="utf-8")
        self.add_mod("TRP", {"TheosRenderPipeline.dll": b"fixture"})
        self.assertEqual([["My Pack", "Theos Render Pipeline"]], [c["new"] for c in tune(self.ctx, dry_run=True, hardware=self.hardware)["changes"] if c["key"] == "baselinePackIds"])
        self.cs.write_text(json.dumps(dict(cs, Version="1-9-1-0")), encoding="utf-8")  # CS v1: no HDR Display write
        self.assertFalse([c for c in tune(self.ctx, dry_run=True, hardware=self.hardware)["changes"] if c["section"] == "HDR Display"])
    def test_cs206_autohdr_self_heal_only_on_apply(self):
        import modops_hardware as hw
        key, exe = hw.AUTOHDR_KEY, str(self.game / "SkyrimSE.exe")
        reg = {exe.casefold(): "SwapEffectUpgradeEnable=1;AutoHDREnable=1;"}
        read = lambda hive, k, n: reg.get(n.casefold()) if (hive, k) == ("HKCU", key) else None  # noqa: E731
        write = lambda hive, k, n, v: reg.__setitem__(n.casefold(), v) if (hive, k) == ("HKCU", key) else self.fail(f"host write {k}")  # noqa: E731
        self.cs206({"hdr_active": True, "peak_nits": 1000.0}, trp=False)
        with mock.patch.object(hw, "_reg_read", read), mock.patch.object(hw, "_reg_write", write), mock.patch.object(hw, "_run") as run, mock.patch.object(hw, "audit_os_optimization") as audit:
            tune(self.ctx, dry_run=True, hardware=self.hardware)
            modops_stability.readback(self.ctx, hardware=self.hardware)
            self.assertIn("AutoHDREnable=1", reg[exe.casefold()])  # dry run and readback never write
            tune(self.ctx, hardware=self.hardware)
            self.assertEqual("SwapEffectUpgradeEnable=1;AutoHDREnable=0;", reg[exe.casefold()])
            run.assert_not_called()  # no fsutil / powercfg
            audit.assert_not_called()  # no host-wide GameDVR or power steps
            backups = list(self.ctx.profile_dir.glob("os-optimize-backup-*.json"))
            self.assertEqual(["auto_hdr"], [st["name"] for st in json.loads(backups[0].read_text(encoding="utf-8"))["steps"]])
            self.assertEqual(["RESTORED"], [st["status"] for st in hw.restore_os_optimization(backups[0], reg_writer=write)["steps"]])
            self.assertEqual("SwapEffectUpgradeEnable=1;AutoHDREnable=1;", reg[exe.casefold()])  # restore-compatible snapshot
            self.assertEqual([], json.loads(self.cs.read_text(encoding="utf-8"))["Presets"]["baselinePackIds"])  # weather overhaul, no TRP
        for disp, drop_cs in (({"hdr_active": False}, False), ({"hdr_active": True}, True)):
            self.cs206(disp, trp=False)
            if drop_cs: self.cs.unlink()
            with mock.patch.object(hw, "disable_skyrim_autohdr") as heal, mock.patch.object(hw, "apply_os_optimization") as host:
                tune(self.ctx, hardware=self.hardware)
                heal.assert_not_called()
                host.assert_not_called()
    def test_cs206_readback_passes_after_runtime_pack_append(self):
        self.cs206({"hdr_active": True, "peak_nits": 1000.0})
        with mock.patch("modops_hardware.disable_skyrim_autohdr"):
            tune(self.ctx, hardware=self.hardware)
        data = json.loads(self.cs.read_text(encoding="utf-8"))
        data["Presets"]["defaultPacksSeen"].append("Theos Render Pipeline")  # CS 2.0.6 at runtime
        self.cs.write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual({"status": "PASS", "differences": []}, modops_stability.readback(self.ctx, hardware=self.hardware))
        data["Presets"]["baselinePackIds"] = ["My Pack", "Default Physical Sky", "Theos Render Pipeline"]
        self.cs.write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([["My Pack", "Theos Render Pipeline"]], [c["new"] for c in tune(self.ctx, dry_run=True, hardware=self.hardware)["changes"] if c["key"] == "baselinePackIds"])
    def test_hw_preset_vram_sets_shader_ceiling_on_any_display(self):
        rep = self.ctx.profile_dir / "modops-hardware-report.json"
        fallback = lambda: (lambda p: (p.get("name"), p.get("fallback")))(modops_stability._hw_preset(self.ctx))
        self.assertEqual(("medium", True), fallback())  # no report
        for gib, want in ((24, "ultra"), (16, "ultra"), (12, "ultra-gi"), (8, "high"), (6, "medium"), (4, "low")):
            rep.write_text(json.dumps({"display": {"width": 1920, "height": 1080}, "gpu": {"vram_bytes": gib * 2**30}, "recommendations": {"texture_tier": "1K"}}), encoding="utf-8")
            self.assertEqual(want, modops_stability._hw_preset(self.ctx).get("name"), gib)
        for tex, want in (("4K", "ultra"), ("2K", "high"), ("1K", "low")):  # no VRAM figure: texture tier fallback
            rep.write_text(json.dumps({"gpu": {"vram_bytes": None}, "recommendations": {"texture_tier": tex}}), encoding="utf-8")
            self.assertEqual(want, modops_stability._hw_preset(self.ctx).get("name"), tex)
        rep.write_text(json.dumps({"gpu": {"vram_bytes": True}, "recommendations": {}}), encoding="utf-8")
        self.assertEqual(("medium", True), fallback())
    def test_weather_overhaul_match_is_anchored(self):
        for plugin, hit in (("alexander_wander.esp", False), ("my_gnat.esp", False), ("Azurite Weathers III.esp", True), ("NAT-ENB.esp", True)):
            self.cs206({"hdr_active": False}, plugins=f"*Skyrim.esm\n*{plugin}\n", trp=False)
            keys = {r["key"] for f in tune(self.ctx, dry_run=True, hardware=self.hardware)["files"] for r in f["settings"] if r["section"] == "Disable at Boot"}
            self.assertEqual(hit, "PhysicalSky" in keys, plugin)
    def test_bootstrap_first_run_optimizes_host_outside_test_runner(self):
        import modops_bootstrap as boot, modops_elevate as el, modops_hardware as hw
        from types import SimpleNamespace
        b = SimpleNamespace(project=modops.ROOT, profile="Fresh", settings={"mo2_root": str(self.base / "FreshMO2"), "game_root": str(self.game)})
        rep = {"display": {"hdr_active": True}, "recommendations": {"texture_tier": "2K"}}
        with mock.patch.object(hw, "build_hardware_report", return_value=rep) as build, mock.patch.object(hw, "apply_os_optimization", return_value={"steps": [{}, {}], "audit": {"summary": "2 CHANGE"}}) as apply:
            self.assertEqual({"hardware": {"texture_tier": "2K"}, "os_optimization": {"steps": 2, "summary": "2 CHANGE"}}, boot.NativeOps().optimize_host(b))
            hctx = build.call_args.args[0]
            self.assertEqual((Path(b.settings["mo2_root"]) / "profiles" / "Fresh", self.game, None), (Path(hctx.profile_dir), hctx.game, hctx.proxy_report))
            apply.assert_called_once_with(hctx, dry_run=False, fix_autohdr=True)
            build.side_effect = OSError("no DXGI")
            self.assertEqual({"os_optimization": {"error": "OSError: no DXGI"}}, boot.NativeOps().optimize_host(b))
        ops = boot.NativeOps()
        with mock.patch.object(el, "run", side_effect=OSError("skip")), mock.patch.object(ops, "optimize_host", return_value={"hardware": 1}) as opt:
            self.assertNotIn("hardware", ops.provision_host(b))  # unit tests never mutate the live OS
            with mock.patch.object(el, "under_test_runner", return_value=False):
                self.assertEqual(1, ops.provision_host(b)["hardware"])
            opt.assert_called_once_with(b)
    def test_c1_winner_refreshes_presets_but_keeps_measured_fg(self):
        stale = {"name": "ultra", "cs": {"Upscaling": {"qualityMode": 0, "frameGenerationMode": 1}}, "cs2": {"Grass Optimizations": {"FullDetailPixelSize": 16.0}}, "extra": 7}
        c1 = self.ctx.profile_dir / "modops-c1.json"
        for fgm, want in ((0, 0), (1, 1), (2, 0)):
            c1.write_text(json.dumps({"winner": {"preset": dict(stale, cs={"Upscaling": {"frameGenerationMode": fgm}})}}), encoding="utf-8")
            got = modops_stability.c1_winner_preset(self.ctx)
            self.assertEqual((4.0, 1, want, 7), (got["cs2"]["Grass Optimizations"]["FullDetailPixelSize"], got["cs2"]["Hair Specular"]["EnableSelfShadow"], got["cs"]["Upscaling"]["frameGenerationMode"], got["extra"]), fgm)
        c1.write_text(json.dumps({"winner": {"preset": dict(stale, name="gone")}}), encoding="utf-8")
        self.assertEqual(dict(stale, name="gone"), modops_stability.c1_winner_preset(self.ctx))
class GrassProjectionSmoke(unittest.TestCase):
    def test_old_and_new_receipts_compare_on_the_same_projection(self):
        st, files = modops_stability, {k: {"size": 1} for k in ("a.esp", "a.bsa", "seasons/x.ini", "meshes/landscape/r.nif", "meshes/custom/w.nif", "meshes/dlc01/armor/a.nif")}
        worn = {f"meshes/{d}/x.nif": {"size": 1} for d in ("actors", "armor", "clothes", "animobjects", "loadscreenart")}
        old = {"schema": "v2", "mods": ["texture pack"], "files": {**files, **worn}, "generator": {"v": 1}}
        new = {"schema": "v2", "files": files, "generator": {"v": 1}}
        fp, receipt = st.sha256_json(new), lambda inputs: {"inputs": inputs, "input_fingerprint": st.sha256_json(inputs)}
        self.assertEqual(new, st._grass_project(old))
        self.assertTrue(st._grass_receipt_current(receipt(old), fp) and st._grass_receipt_current(receipt(new), fp))
        for changed in ({**old, "generator": {"v": 2}}, {**old, "files": {**files, "a.esp": {"size": 2}}}, {**old, "files": {k: v for k, v in files.items() if "landscape" not in k}}):
            self.assertFalse(st._grass_receipt_current(receipt(changed), fp))
        self.assertFalse(st._grass_receipt_current({**receipt(old), "input_fingerprint": "forged"}, fp) or st._grass_receipt_current({"input_fingerprint": "x"}, fp))
