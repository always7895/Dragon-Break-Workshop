import contextlib, io, json, unittest
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops, pm, pn, po, put, rbytes, rjson, rtxt, wjson, md, ae, af, ain, at
import modops_stability
from modops_stability import tune
_jl = json.loads
class _TuneSmokeMix(FakeMO2):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        self.engine = self.mp('Engine/SKSE/Plugins/EngineFixes.toml')
        self.base_display = self.mp('Display/SKSE/Plugins/SSEDisplayTweaks.ini')
        self.custom = self.mp('High/SKSE/Plugins/SSEDisplayTweaks_Custom.ini')
        self.lower_custom = self.mp('Low/SKSE/Plugins/SSEDisplayTweaks_Custom.ini')
        self.cs = self.mp('Shaders/SKSE/Plugins/CommunityShaders/SettingsUser.json')
        for p in (self.engine, self.base_display, self.custom, self.lower_custom, self.cs):
            md(p.parent)
        put(self.engine, "[Patches]\nbMaxStdIO = false\n")
        put(self.base_display, "[Render]\nFramerateLimit=60\n")
        put(self.custom, "[Render]\nFramerateLimit=237\nEnableVSync=false\n")
        put(self.lower_custom, "[Render]\nFramerateLimit=55\n")
        self.cs.write_text(json.dumps(_jl(
            '{"Upscaling":{"upscaleMethod":2,"qualityMode":1,"frameGenerationMode":0,"frameLimitMode":1,"reflexLo'
            'wLatencyMode":true,"frameGenerationAllowInMenus":true,"frameGenerationForceEnable":0,"reflexLowLaten'
            'cyBoost":false,"reflexUseMarkersToOptimize":false,"reflexUseFPSLimit":false,"presetDLSS":0,"sharpnes'
            'sEnabledDLSS":false},"Image Based Lighting":{"EnableIBL":1},"Extended Materials":{"EnableTerrain":1}'
            ',"Screen Space Shadows":{"SampleCount":3},"other":{"untouched":true}}'
        ), indent=2), "utf-8")
        modops.write_text(self.pf("modlist.txt"), "+High\n+Low\n+Engine\n+Display\n+Shaders\n")
        modops.write_json(self.pf("modops-c1.json"),
            {"winner": {"preset": {"cs": {"Upscaling": {"frameGenerationMode": 1}}}}})  # a measured winner: ultra defaults, FG on
        self.hardware = {"width": 3840, "height": 2160, "refresh_hz": 240, "vrr": None, "gpu": "NVIDIA GeForce RTX 5090", "vram_mib": 32607, "cpu_cores": 8, "ram_bytes": 192 * 2**30}
    def add_mod(self, name, files=None, *, skse=True):
        base = self.mp(name) / ("SKSE/Plugins" if skse else "")
        md(base)
        for rel, data in (files or {}).items():
            p = base / rel
            put(p, data if isinstance(data, bytes) else data.encode("utf-8"))
        ml = self.pf("modlist.txt")
        put(ml, f"+{name}\n" + rtxt(ml))
        return base
    def add_ngio(self):
        return self.add_mod("NGIO", {"NGIO-NG.dll": b"fixture NGIO"}) / "GrassControl.ini"
class TuneSmoke(_TuneSmokeMix, unittest.TestCase):
    def test_c1_fg_off_winner_caps_vrr_at_refresh_minus_5_with_nvidia_reflex(self):
        up = lambda r: {e["key"]: e["new"] for f in r["files"] if f["path"] == str(self.cs) for e in f["settings"] if e["section"] == "Upscaling"}
        off = tune(self.ctx, dry_run=True, hardware=dict(self.hardware, vrr=True), preset={"cs": {"Upscaling": {"frameGenerationMode": 0}}})  # C1 rolled FG back
        on = tune(self.ctx, dry_run=True, hardware=dict(self.hardware, vrr=True))
        amd = tune(self.ctx, dry_run=True, hardware=dict(self.hardware, vrr=True, gpu="AMD Radeon RX 7900 XTX"))
        ae(((False, 235, 0), (True, 117, 1)), tuple((r["frame_generation"], r["framerate_limit"], up(r)["frameGenerationMode"]) for r in (off, on)))
        ae([(True, True, True, False)] * 2 + [(False, False, False, False)], [tuple(up(r)[k] for k in ("reflexLowLatencyMode", "reflexLowLatencyBoost",
            "reflexUseMarkersToOptimize", "reflexUseFPSLimit")) for r in (off, on, amd)])
    def test_hybrid_laptop_renders_on_dgpu_but_keeps_display_mode(self):
        def settings(_name, _index, ref):
            ref._obj.width, ref._obj.height, ref._obj.frequency = 2560, 1600, 240
            return 1
        dev = mock.Mock(description="Intel(R) UHD Graphics")
        gpus = [{"description": d, "vendor_id": v, "device_id": i, "vram_bytes": gib << 30} for d, v, i, gib in ((dev.description, 0x8086, 0x9A60, 1), ("NVIDIA GeForce RTX 4070 Laptop GPU", 0x10DE, 0x2820, 8))]
        import modops_win32
        u32 = mock.Mock()
        u32.EnumDisplaySettingsW.side_effect = settings
        with po(modops_stability, "_primary_display_device", dev), po(modops_win32, "dll", u32), po(modops_stability, "_nvsmi_lines",
            []), pm("modops_hardware.probe_dxgi_adapters", se=[gpus, OSError("no DXGI")]):
            hw = modops_stability._tune_hardware()
            fallback = modops_stability._tune_hardware()
        ae(("NVIDIA GeForce RTX 4070 Laptop GPU", 8192, 2560, 1600, 240, dev.description), (*(hw[k] for k in ("gpu", "vram_mib", "width", "height",
            "refresh_hz")), fallback["gpu"]))
        up = {e["key"]: e["new"] for f in tune(self.ctx, dry_run=True, hardware=hw)["files"] if f["path"] == str(self.cs) for e in f["settings"]}
        ae((3, True), (up["upscaleMethod"], up["reflexLowLatencyMode"]))
    def test_detected_non_vrr_display_beats_catalogue_default(self):
        modops.write_json(self.ctx.catalogue, {"scale": {"vrr": True}})
        r = tune(self.ctx, dry_run=True, hardware=dict(self.hardware, refresh_hz=60, vrr=False))
        ae((False, "probe", 60), (r["policy"]["vrr"], r["policy"]["vrr_source"], r["framerate_limit"]))
    def test_older_cs_without_markers_and_144hz_preset_fg(self):
        up = lambda r: {e["key"]: e["new"] for f in r["files"] if f["path"] == str(self.cs) for e in f["settings"] if e["section"] == "Upscaling"}
        data = rjson(self.cs)
        del data["Upscaling"]["reflexUseMarkersToOptimize"]
        wjson(self.cs, data)
        for gpu in ("NVIDIA GeForce RTX 5090", "AMD Radeon RX 7900 XTX"):  # an older CS build without the markers key still tunes
            r = up(tune(self.ctx, dry_run=True, hardware=dict(self.hardware, gpu=gpu)))
            ae((False, "NVIDIA" in gpu), ("reflexUseMarkersToOptimize" in r, r["reflexLowLatencyMode"]), gpu)
        r100 = tune(self.ctx, dry_run=True, hardware=dict(self.hardware, refresh_hz=100, vrr=True), preset={"cs": {"Upscaling": {"frameGenerationMode": 1}}})
        ae((False, 97, 0), (r100["frame_generation"], r100["framerate_limit"], up(r100)["frameGenerationMode"]))  # below FG_MIN_HZ=120 never enables FG
        r144 = tune(self.ctx, dry_run=True, hardware=dict(self.hardware, refresh_hz=144, vrr=True), preset={"cs": {"Upscaling": {"frameGenerationMode": 1}}})
        ae((True, 69, 1), (r144["frame_generation"], r144["framerate_limit"], up(r144)["frameGenerationMode"]))  # >=120 Hz allows FG
    def test_ngio_ied_oar_and_quickloot_files(self):
        tune(self.ctx, hardware=self.hardware)
        af((self.mo2 / 'overwrite/SKSE/Plugins/GrassControl.ini').exists())
        self.add_ngio()
        self.assertRaisesRegex(OSError, "snapshot denied", lambda: tune(self.ctx, hardware=self.hardware, snapshot_fn=mock.Mock(side_effect=OSError("snapshot denied"))))
        ow = self.mo2 / 'overwrite/SKSE/Plugins/GrassControl.ini'
        af(ow.exists())
        res = tune(self.ctx, hardware=self.hardware)
        at(b"Asked-Enable-Raycast-Warning = true" in rbytes(ow) and b"Ray-cast-error-message" not in rbytes(ow))
        manifest = json.loads((Path(res["snapshot"]) / "manifest.json").read_text())
        at(any(r["rel"] == "overwrite/SKSE/Plugins/GrassControl.ini" and r["exists"] is False for r in manifest["records"]))
        before = rbytes(ow)
        at((tune(self.ctx, hardware=self.hardware)["snapshot"]) is None and (before) == (rbytes(ow)))
        modops.restore(Path(res["snapshot"]))
        af(ow.exists())
        target = self.mp('NGIO/SKSE/Plugins/GrassControl.ini')
        for asked, warn in (("true", "false"), ("false", "true")):
            with self.subTest(asked=asked):
                raw = f"[Debug]\r\nAsked-Enable-Raycast-Warning = {asked} ; owner\r\n[RayCastConfig]\r\nRay-cast-error-message = {warn}\r\n".encode()
                put(target, raw)
                r2 = tune(self.ctx, hardware=self.hardware)
                upd = rbytes(target)
                at(b"Asked-Enable-Raycast-Warning = true ; owner\r\n" in upd and f"Ray-cast-error-message = {warn}".encode() in upd
                    and upd.count(b"\n") == upd.count(b"\r\n"))
                if asked == "false":
                    self.assertNotEqual(raw, upd)
                    modops.restore(Path(r2["snapshot"]))
                    ae(raw, rbytes(target))
        raw_bom = b"\xef\xbb\xbf[Debug]\r\n; owner comment\r\n[RayCastConfig]\r\nRay-cast-error-message = false\r\n"
        put(target, raw_bom)
        r3 = tune(self.ctx, hardware=self.hardware)
        upd3 = rbytes(target)
        at(upd3.startswith(b"\xef\xbb\xbf") and b"; owner comment\r\n" in upd3 and b"Ray-cast-error-message = false\r\n" in upd3
            and b"Asked-Enable-Raycast-Warning = true\r\n" in upd3)
        modops.restore(Path(r3["snapshot"]))
        ae(raw_bom, rbytes(target))
        put(target, "[Debug]\n")
        md(ow.parent)
        raw_ow = b"[Debug]\nAsked-Enable-Raycast-Warning=false\n"
        put(ow, raw_ow)
        r4 = tune(self.ctx, hardware=self.hardware)
        ae(("[Debug]\n", True), (rtxt(target), b"Asked-Enable-Raycast-Warning = true\n" in rbytes(ow)))
        modops.restore(Path(r4["snapshot"]))
        ae(raw_ow, rbytes(ow))
        self.setUp()
        orig = b"\xef\xbb\xbf[GUI]\r\nDisableIntroBanner=false ; owner\r\nOther=kept\r\n"
        ied = self.add_mod("IED", {"ImmersiveEquipmentDisplays.dll": b"fixture", "ImmersiveEquipmentDisplays.ini": orig})
        res = tune(self.ctx, hardware=self.hardware)
        upd = rbytes(ied / "ImmersiveEquipmentDisplays.ini")
        at(upd.startswith(b"\xef\xbb\xbf") and b"DisableIntroBanner = true ; owner\r\n" in upd and b"Other=kept\r\n" in upd)
        modops.restore(Path(res["snapshot"]))
        ae(orig, rbytes(ied / "ImmersiveEquipmentDisplays.ini"))
        (ied / "ImmersiveEquipmentDisplays.ini").unlink()
        ow_ied = self.mo2 / 'overwrite/SKSE/Plugins/ImmersiveEquipmentDisplays.ini'
        res2 = tune(self.ctx, hardware=self.hardware)
        ain(b"DisableIntroBanner = true", rbytes(ow_ied))
        modops.restore(Path(res2["snapshot"]))
        af(ow_ied.exists())
        oar = self.add_mod("OAR", {"OpenAnimationReplacer.dll": b"fixture", "OpenAnimationReplacer.ini": "[UI]\nbShowWelcomeBanner=true\n"})
        tune(self.ctx, hardware=self.hardware)
        ain("bShowWelcomeBanner = false", rtxt(oar / "OpenAnimationReplacer.ini"))
        self.setUp()
        raw_ql = b'{\n\t// comment\n\t"logLevel": "trace",\n\t"logFlush": "trace",\n\t"logEvents": false\n}\n'
        src = self.add_mod("QuickLoot", {"QuickLootIE.json": raw_ql}) / "QuickLootIE.json"
        tgt_ql = self.mo2 / 'overwrite/SKSE/Plugins/QuickLootIE.json'
        res_ql = tune(self.ctx, hardware=self.hardware)
        at(
            ((raw_ql, raw_ql.replace(b'"trace"', b'"info"'))) == ((rbytes(src), rbytes(tgt_ql)))
            and (tune(self.ctx, hardware=self.hardware)["snapshot"]) is None
        )
        modops.restore(Path(res_ql["snapshot"]))
        af(tgt_ql.exists())
        put(src, raw_ql.replace(b'"logFlush": "trace"', b'"logFlush": "warn"'))
        tune(self.ctx, hardware=self.hardware)
        at(b'"logFlush": "warn"' in rbytes(tgt_ql) and b'"logLevel": "info"' in rbytes(tgt_ql))
    def test_ultra_ini_readback_plugin_quality_and_vrr(self):
        tune(self.ctx, hardware=self.hardware)
        prefs = self.pf("SkyrimPrefs.ini")
        ptxt = rtxt(prefs)
        for key in ("bUsePrecipitationOcclusion", "bEnableImprovedSnow", "bEnableProjecteUVDiffuseNormals", "bToggleSparkles"):
            ain(key + " = 1", ptxt)
        ae(("PASS", True), (modops_stability.readback(self.ctx, hardware=self.hardware)["status"],
            "LogLevel = message" in rtxt(self.base_display)))
        shadow = self.mo2 / 'overwrite/SKSE/Plugins/SSEDisplayTweaks_Custom.ini'
        md(shadow.parent)
        put(shadow, "[Render]\nFramerateLimit=60\n")
        res = modops_stability.readback(self.ctx, hardware=self.hardware)
        at(res["status"] == "FAIL" and any(str(shadow) in d and "FramerateLimit" in d and "'60'" in d for d in res["differences"]), res["differences"])
        shadow.unlink()
        put(prefs, ptxt.replace("bToggleSparkles = 1", "bToggleSparkles = 0"))
        at(any("bToggleSparkles" in d and "expected '1'" in d for d in modops_stability.readback(self.ctx, hardware=self.hardware)["differences"]))
        put(prefs, ptxt.replace("bToggleSparkles = 1", "BTOGGLESPARKLES = true").replace("fShadowDistance = 10000", "fShadowDistance = 10000.000000"))
        ae([], modops_stability.readback(self.ctx, hardware=self.hardware)["differences"])
        self.setUp()
        plugins = self.add_mod("Plugins", { "CBPCSystem.ini": "SkipFrames = 0 #keep\nSkipFramesPelvis = 1       #decrease for smoother\nActorBounceDistance = 2048 #I suggest 4096\n", "ImmersiveEquipmentDisplays.ini": "[General]\nLogLevel=debug\n", "AnimationMotionRevolution.ini": "[Debug]\nuLogLevel=1\n"})
        tune(self.ctx, hardware=self.hardware)
        txt = rtxt(plugins / "CBPCSystem.ini")
        at(("SkipFramesPelvis = 0       #decrease" in txt and "ActorBounceDistance = 4096 #I suggest" in txt and "[]" not in txt)
            and ("LogLevel = message" in (plugins / "ImmersiveEquipmentDisplays.ini").read_text("utf-8")
            and "uLogLevel = 2" in (plugins / "AnimationMotionRevolution.ini").read_text("utf-8")))
        self.assertIsNone(tune(self.ctx, hardware=self.hardware)["snapshot"])
        put(plugins / "CBPCSystem.ini", "SkipFrames = 0\n")
        tune(self.ctx, hardware=self.hardware)
        ae("SkipFrames = 0\n", rtxt(plugins / "CBPCSystem.ini"))
        self.setUp()
        for vrr in (True, False, None):
            with self.subTest(vrr=vrr):
                res = tune(self.ctx, dry_run=True, hardware=dict(self.hardware, vrr=vrr))
                exp = 117 if vrr is True else 120
                ae((exp, True), (res["framerate_limit"], res["frame_generation"]))
                tgt = next(x for x in res["changes"] if x["key"] == "FramerateLimit")
                ae((str(self.custom), ["237"], str(exp), str(self.base_display), "true"), (tgt["file"], tgt["old"], tgt["new"],
                    next(x for x in res["changes"] if x["key"] == "Resolution")["file"], next(x for x in res["changes"] if x["key"] == "EnableVSync")["new"]))
        at("FramerateLimit=237" in rtxt(self.custom) and "FramerateLimit=55" in rtxt(self.lower_custom))
        self.catalog([])
        cat = modops.load_json(self.ctx.catalogue)
        cat["scale"] = {"frame_limit": "auto", "vrr": True}
        modops.write_json(self.ctx.catalogue, cat)
        for cli, exp, src, cap in _jl('[[null,null,"probe",120],["off",false,"cli",120],["unknown",null,"cli",120],["on",true,"cli",117]]'):
            rep = tune(self.ctx, hardware=self.hardware, vrr=cli, dry_run=True)
            ae((exp, src, cap), (rep["policy"]["vrr"], rep["policy"]["vrr_source"], rep["framerate_limit"]))
        del cat["scale"]["vrr"]
        modops.write_json(self.ctx.catalogue, cat)
        at((("probe", 117)) == ((lambda r: (r["policy"]["vrr_source"], r["framerate_limit"]))(tune(self.ctx, hardware=dict(self.hardware, vrr=True),
            dry_run=True))) and ((True, 90)) == ((lambda r: (r["frame_generation"], r["framerate_limit"]))(tune(self.ctx, hardware=self.hardware, fps=90,
            vrr="on", dry_run=True))))
        cat["scale"] = {"vrr": True}
        modops.write_json(self.ctx.catalogue, cat)
        modops.write_json(self.pf(".modops-minimal-profile.json"), {"schema": "modops.minimal-profile.v1", "profile": "Smoke"})
        out = io.StringIO()
        with po(modops_stability, "_tune_hardware", self.hardware), contextlib.redirect_stdout(out):
            status = modops.main(["tune", "--profile", "Smoke", "--mo2", str(self.mo2), "--ini-dir", str(self.ini), "--catalog", str(self.ctx.catalogue), "--vrr", "off", "--dry-run"])
        rep3 = json.loads(out.getvalue())
        ae((0, False, "cli", 120), (status, rep3["policy"]["vrr"], rep3["policy"]["vrr_source"], rep3["framerate_limit"]))
    def test_cs_edge_cases_bom_rollback_and_go_failure(self):
        data = rjson(self.cs)
        data["Disable at Boot"] = {"Upscaling": False, "Other": "繁體"}
        wjson(self.cs, data, indent=1, ensure_ascii=False)
        tune(self.ctx, hardware=self.hardware)
        upd = rjson(self.cs)
        at((({"Upscaling": False, "Other": "繁體", "Effects11": True}, 3, 0, 1)) == ((upd["Disable at Boot"], upd["Upscaling"]["upscaleMethod"],
            upd["Upscaling"]["qualityMode"], upd["Upscaling"]["frameGenerationMode"])) and ("繁體") in (rtxt(self.cs)))
        self.setUp()
        d2 = rjson(self.cs)
        d2["Disable at Boot"] = {"UnifiedWater": True, "Effects11": False}
        wjson(self.cs, d2, indent=1)
        res = tune(self.ctx, hardware=self.hardware)
        at(({"UnifiedWater": True, "Effects11": True}) == (json.loads(self.cs.read_text())["Disable at Boot"]) and (("Disable at Boot", "Effects11", False,
            True)) in ([(c["section"], c["key"], c["old"],
            c["new"]) for c in res["changes"] if c["key"] == "Effects11"]) and ([]) == ([c for c in tune(self.ctx,
            hardware=self.hardware)["changes"] if c["key"] == "Effects11"]))
        self.setUp()
        self.assertNotIn("Disable at Boot", rjson(self.cs))
        tune(self.ctx, hardware=self.hardware)
        ae({"Effects11": True}, rjson(self.cs)["Disable at Boot"])
        d3 = rjson(self.cs)
        d3["Disable at Boot"] = ["not", "an", "object"]
        wjson(self.cs, d3)
        before = rbytes(self.cs)
        self.assertRaisesRegex(ValueError, "Disable at Boot' is not an object", lambda: tune(self.ctx, hardware=self.hardware))
        ae(before, rbytes(self.cs))
        self.setUp()
        orig = rjson(self.cs)
        feats = {k: orig[k] for k in ("Image Based Lighting", "Extended Materials", "Screen Space Shadows")}
        for data in ({"Disable at Boot": {"Upscaling": False}, **feats}, {"Upscaling": {}, **feats}):
            with self.subTest(data=data):
                wjson(self.cs, data)
                old = rbytes(self.cs)
                rep = tune(self.ctx, hardware=self.hardware, dry_run=True)
                at(any("missing or empty" in n for n in rep["notes"]) and not rep["frame_generation"] and old == rbytes(self.cs))
        wjson(self.cs, orig)
        rep_unk = tune(self.ctx, hardware=dict(self.hardware, refresh_hz=None), fps=90)
        at((rep_unk["framerate_limit"], rep_unk["frame_generation"]) == (None, None) and any("refresh unknown" in n for n in rep_unk["notes"]))
        after = rjson(self.cs)
        at(after["Upscaling"] == orig["Upscaling"] and after["Disable at Boot"]["Effects11"] is True and b"FramerateLimit=237" in self.custom.read_bytes())
        d60 = rjson(self.cs)
        d60["Upscaling"]["frameGenerationMode"] = 1
        wjson(self.cs, d60)
        r60 = tune(self.ctx, hardware=dict(self.hardware, refresh_hz=60))
        ae((60, 0), (r60["framerate_limit"], rjson(self.cs)["Upscaling"]["frameGenerationMode"]))
        self.cs.unlink()
        for refresh, vrr, exp in _jl(
            '[[60,false,60],[144,true,141],[240,true,235],[240,false,240],[240,null,240]]'):  # FG off on 200 Hz+ VRR keeps 5 fps of headroom
            with self.subTest(refresh=refresh, vrr=vrr):
                r = tune(self.ctx, dry_run=True, fps="auto", hardware=dict(self.hardware, refresh_hz=refresh, vrr=vrr))  # "auto" clears the fps=90 saved above
                at(not r["frame_generation"] and r["framerate_limit"] == exp and any("not found" in n for n in r["notes"]))
        self.setUp()
        prefs = self.pf("SkyrimPrefs.ini")
        ini = self.pf("Skyrim.ini")
        put(prefs, b"\xef\xbb\xbf[Display]\r\n; comment\r\nbFull Screen=1 ; keep\r\nbFull Screen=1\r\nOther=42\r\n")
        put(ini, b"[Papyrus]\r\nfExtraTaskletBudgetMS=3\r\nfExtraTaskletBudgetMS=4\r\n")
        res = tune(self.ctx, hardware=self.hardware)
        data = rbytes(prefs)
        at(data.startswith(b"\xef\xbb\xbf") and data.count(b"\n") == data.count(b"\r\n") and data.count(b"bFull Screen") == 1 and b"; comment\r\n" in data
            and b"; keep" in data and b"Other=42" in data and ini.read_bytes().count(b"fExtraTaskletBudgetMS") == 1 and Path(res["snapshot"]).is_dir())
        tracked = (prefs, ini, self.custom, self.base_display, self.cs, self.pf("modops-tune.json"))
        before = {p: rbytes(p) for p in tracked}
        again = tune(self.ctx, hardware=self.hardware)
        ae(([], None, before), (again["changes"], again["snapshot"], {p: rbytes(p) for p in tracked}))
        s = rjson(self.cs)["Upscaling"]
        ae((3, 0, 1, 0, True, True, True, False), (s["upscaleMethod"], s["qualityMode"], s["frameGenerationMode"], s["frameLimitMode"],
            s["reflexLowLatencyMode"], s["reflexLowLatencyBoost"], s["reflexUseMarkersToOptimize"], s["reflexUseFPSLimit"]))
        receipt = self.pf("modops-tune.json")
        receipt.unlink()
        r_rec = tune(self.ctx, hardware=self.hardware)
        ae(([], True, self.hardware), (r_rec["changes"], receipt.is_file(), rjson(receipt)["hardware"]))
        self.setUp()
        ow = self.mo2 / 'overwrite/SKSE/Plugins/SSEDisplayTweaks_Custom.ini'
        md(ow.parent)
        orig_ow = b"[Render]\nFramerateLimit=90\n"
        put(ow, orig_ow)
        r_ow = tune(self.ctx, hardware=self.hardware)
        at(b"FramerateLimit = 120" in rbytes(ow) and "FramerateLimit=237" in rtxt(self.custom))
        modops.restore(Path(r_ow["snapshot"]))
        ae(orig_ow, rbytes(ow))
        ow.unlink()
        paths = (self.engine, self.custom, self.base_display, self.cs)
        snap_before, orig_replace = {p: rbytes(p) for p in paths}, modops_stability.os.replace
        with po(modops_stability.os, "replace", se=lambda s,
            d: (_ for _ in ()).throw(OSError("injected replace failure")) if Path(d) == self.custom else orig_replace(s,
            d)),  self.assertRaisesRegex(OSError, "injected replace failure"):
            tune(self.ctx, hardware=self.hardware)
        ae((snap_before, False), ({p: rbytes(p) for p in paths}, self.custom.with_name(self.custom.name + ".modops-tmp").exists()))
        self.setUp()
        self.catalog([self.entry(n) for n in ("High", "Low", "Engine", "Display", "Shaders")])
        modops.write_json(self.pf(".modops-minimal-profile.json"), {"schema": "modops.minimal-profile.v1", "profile": "Smoke"})
        paths = (self.engine, self.custom, self.base_display, self.cs, self.pf("modlist.txt"))
        before = {p: rbytes(p) for p in paths}
        with po(modops, "ensure_7zip", self.base / "7za.exe"), mock.patch.object(modops, "ensure_skse"),  mock.patch.object(modops,
            "ensure_engine_part2"), mock.patch.object(modops, "repair_mod_acls"),  mock.patch.object(modops, "write_profile"), po(modops, "acquire",
            {}),  po(modops_stability, "hardware_report", {}), po(modops_stability, "disk_preflight", {"warnings": []}),  po(modops_stability, "capacity",
            {"over_capacity": False}), po(modops_stability, "_tune_hardware", self.hardware),  mock.patch("modops_mcm.apply",
            return_value={"blockers": []}), po(modops_stability, "skse_scan", se=ValueError("after tune")),  self.assertRaisesRegex(ValueError, "after tune"):
            modops.run_go(self.args)
        ae(before, {p: rbytes(p) for p in paths})
    def test_cs_features_mcm_dlaa_dxgi_proxies_and_c1_preset(self):
        import modops_mcm
        data = rjson(self.cs)
        data.update(_jl(
            '{"Image Based Lighting":{"EnableIBL":0},"Extended Materials":{"EnableTerrain":0},"Screen Space Shado'
            'ws":{"SampleCount":1},"HDR Display":{"enableHDR":false},"Disable at Boot":{"UnifiedWater":true},"Exp'
            'onential Height Fog":{"enabled":0}}'
        ))
        wjson(self.cs, data, indent=1)
        prefs = self.pf("SkyrimPrefs.ini")
        put(prefs, "[Display]\nbFXAAEnabled=1\nfShadowDistance=8000\n[Particles]\niMaxDesired=750\n[Decals]\nuMaxDecals=1000\n")
        put(self.pf("Skyrim.ini"), "[General]\nuGridsToLoad=5\n[Decals]\nuMaxSkinDecalPerActor=60\n")
        tune(self.ctx, hardware=self.hardware)
        cs = rjson(self.cs)
        ae((1, 1, 3, False, True, 0, False, 1), (cs["Image Based Lighting"]["EnableIBL"], cs["Extended Materials"]["EnableTerrain"],
            cs["Screen Space Shadows"]["SampleCount"], cs["HDR Display"]["enableHDR"], cs["Disable at Boot"]["UnifiedWater"],
            cs["Exponential Height Fog"]["enabled"], cs["Upscaling"]["frameGenerationAllowInMenus"], cs["Upscaling"]["frameGenerationMode"]))
        ini = modops_stability._tune_values(rtxt(prefs))
        game = modops_stability._tune_values(rtxt(self.pf("Skyrim.ini")))
        for k, v in {("display", "fshadowdistance"): "10000", ("display", "bdrawlandshadows"): "1", ("display", "ireflectionresolutiondivider"): "1", ("particles", "imaxdesired"): "2000", ("decals", "umaxdecals"): "2000", ("display", "bfxaaenabled"): "0", ("display", "busetaa"): "0", ("display", "bsaoenable"): "0", ("display", "bscreenspacereflectionenabled"): "0"}.items():
            ae([v], ini[k], k)
        for k, v in {("decals", "umaxskindecalperactor"): "100", ("general", "ugridstoload"): "5"}.items():
            ae([v], game[k], k)
        at(not (any("tk-dodge" in c["file"] for c in tune(self.ctx, dry_run=True, hardware=self.hardware)["changes"])) and ([]) == (tune(self.ctx,
            hardware=self.hardware)["changes"]))
        presets = modops.load_json(modops.ROOT / 'config/mcm-presets.json')
        modops_mcm._validate(presets)
        at("uTargetLockKey" not in presets["TrueDirectionalMovement"]["Keys"] and presets["Precision"]["Hitstop"]["bEnableHitstop"] == 1)
        d2 = rjson(self.cs)
        d2.update(_jl('{"Image Based Lighting":{"EnableIBL":false},"Extended Materials":{"EnableTerrain":false}}'))
        wjson(self.cs, d2, indent=1)
        snapped = []
        tune(self.ctx, hardware=self.hardware, snapshot_fn=lambda ps: snapped.extend(ps) or self.base)
        cs2 = rjson(self.cs)
        at(cs2["Image Based Lighting"]["EnableIBL"] is True and cs2["Extended Materials"]["EnableTerrain"] is True and self.cs in snapped)
        for path, msg in (
            (("Screen Space Shadows", "SampleCount"), "Screen Space Shadows/SampleCount missing"),
            (("Upscaling", "frameLimitMode"), "Upscaling keys missing.*frameLimitMode"),
        ):
            with self.subTest(key=path):
                self.setUp()
                data = rjson(self.cs)
                del data[path[0]][path[1]]
                wjson(self.cs, data, indent=1)
                before = {p: rbytes(p) for p in (self.cs, self.custom, self.base_display, self.engine)}
                self.assertRaisesRegex(ValueError, msg, lambda: tune(self.ctx, hardware=self.hardware))
                at((before) == ({p: rbytes(p) for p in before}) and not ((self.pf("modops-tune.json")).exists()))
        self.setUp()
        tune(self.ctx, hardware=self.hardware)
        s = rjson(self.cs)["Upscaling"]
        ae((3, 0), (s["upscaleMethod"], s["qualityMode"]))
        d = rjson(self.cs)
        d["Upscaling"].update(upscaleMethod=2, qualityMode=1)
        wjson(self.cs, d, indent=1)
        tune(self.ctx, hardware=dict(self.hardware, gpu="AMD Radeon RX 7900 XTX"))
        s2 = rjson(self.cs)["Upscaling"]
        ae((2, 1), (s2["upscaleMethod"], s2["qualityMode"]))
        self.setUp()
        rep = modops_stability.dxgi_proxy_report(self.ctx)
        ae(("PASS", [], []), (rep["status"], rep["found"], rep["unknown"]))
        tune(self.ctx, hardware=self.hardware)
        put(self.game / "dxgi.dll", b"fake proxy")
        rep_bad = modops_stability.dxgi_proxy_report(self.ctx)
        ae(("FAIL", [("dxgi.dll", "game_root", None)]), (rep_bad["status"], [(r["proxy"], r["location"], r["owner"]) for r in rep_bad["unknown"]]))
        self.assertRaisesRegex(ValueError, "game-root DXGI/D3D proxy .*dxgi.dll .*PROXY_ALLOWLIST", lambda: tune(self.ctx, hardware=self.hardware))
        (self.game / "dxgi.dll").unlink()
        for root, owner in ((self.mp('ReShade'), "ReShade"), (self.mo2 / "overwrite", "overwrite")):
            with self.subTest(owner=owner):
                md(root)
                put(root / "d3d11.dll", b"fake proxy")
                if owner == "ReShade":
                    ml = self.pf("modlist.txt")
                    put(ml, "+ReShade\n" + rtxt(ml))
                r_ok = modops_stability.dxgi_proxy_report(self.ctx)
                ae(("PASS", [owner]), (r_ok["status"], [r["owner"] for r in r_ok["found"]]))
                tune(self.ctx, hardware=self.hardware)
                (root / "d3d11.dll").unlink()
        self.add_mod("ReShade", {"dxgi.dll": b"fake proxy"}, skse=False)
        with mock.patch.dict(modops_stability.PROXY_ALLOWLIST, {"reshade": "test allowlist"}, clear=True):
            put(self.game / "dxgi.dll", b"fake proxy")
            r_al = modops_stability.dxgi_proxy_report(self.ctx)
            ae(("PASS", [("ReShade", True)]), (r_al["status"], [(r["owner"], r["allowed"]) for r in r_al["found"] if r["location"] == "game_root"]))
            tune(self.ctx, hardware=self.hardware)
            put(self.game / "dxgi.dll", b"other proxy")
            self.assertRaisesRegex(ValueError, "game-root DXGI/D3D proxy", lambda: tune(self.ctx, hardware=self.hardware))
        self.setUp()
        put(self.game / "dxgi.dll", b"deployed by modops")
        dig = modops_stability._modops().sha256(self.game / "dxgi.dll")
        at((("PASS", "root-receipt")) == ((modops_stability.dxgi_proxy_report(self.ctx, root_receipt={"dxgi.dll": dig})["status"],
            modops_stability.dxgi_proxy_report(self.ctx,
            root_receipt={"dxgi.dll": dig})["found"][0]["owner"])) and ("FAIL") == (modops_stability.dxgi_proxy_report(self.ctx,
            root_receipt={"dxgi.dll": "0" * 64})["status"]))
        (self.game / "dxgi.dll").unlink()
        cs_dir = self.mp('CommunityShaders')
        md(cs_dir)
        for name in _jl('["nvngx_dlss.dll","sl.dlss.dll","sl.interposer.dll","sl.common.dll","sl.reflex.dll","sl.pcl.dll","nvngx_dlssg.dll"]'):
            put(self.game / name, b"streamline or dlss")
            put(cs_dir / name, b"streamline or dlss")
        r_sl = modops_stability.dxgi_proxy_report(self.ctx)
        ae(("PASS", [], []), (r_sl["status"], r_sl["found"], r_sl["unknown"]))
        preset = _jl(
            '{"name":"t","ini":{"SkyrimPrefs.ini":{"Display":{"iShadowMapResolution":2048}}},"cs":{"Screen Space '
            'Shadows":{"SampleCount":1},"Upscaling":{"qualityMode":2,"frameGenerationMode":0}}}'
        )
        tune(self.ctx, hardware=self.hardware, preset=preset)
        ain("iShadowMapResolution = 2048", rtxt(self.pf("SkyrimPrefs.ini")))
        cs = rjson(self.cs)
        ae((1, 2, 0, "FAIL"), (cs["Screen Space Shadows"]["SampleCount"], cs["Upscaling"]["qualityMode"], cs["Upscaling"]["frameGenerationMode"],
            modops_stability.readback(self.ctx, hardware=self.hardware)["status"]))
        wjson(self.pf("modops-c1.json"), {"winner": {"name": "t", "preset": preset}})
        ae("PASS", modops_stability.readback(self.ctx, hardware=self.hardware)["status"])
        wjson(self.pf("modops-c1.json"), {"winner": None})
        tune(self.ctx, hardware=self.hardware, preset={})
        at("iShadowMapResolution = 4096" in (self.ctx.profile_dir / "SkyrimPrefs.ini").read_text("utf-8")
            and json.loads(self.cs.read_text("utf-8"))["Upscaling"]["frameGenerationMode"] == 1)
    def cs206(self, display, plugins="*Skyrim.esm\n*Azurite Weathers III.esp\n", trp=True):
        data = rjson(self.cs)
        data["Version"] = "2-0-6-0"
        wjson(self.cs, data, indent=1)
        wjson(self.pf("modops-hardware-report.json"), {"display": display})
        modops.write_text(self.pf("plugins.txt"), plugins)
        if trp: self.add_mod("TRP", {"TheosRenderPipeline.dll": b"fixture", "TheosRenderPipeline.ini": "[FrameGeneration]\nEnabled=false\n"})
    def test_cs206_native_hdr10_weather_and_trp_deconflict(self):
        self.cs206({"hdr_active": True, "peak_nits": 1037.5, "sdr_white_nits": 480.0})
        with pm("modops_hardware.read_autohdr", False), pm("modops_hardware.apply_os_optimization") as heal:
            tune(self.ctx, hardware=self.hardware)
            cs = rjson(self.cs)
            ae(_jl('{"dontShowHDRWarning":true,"enableHDR":true,"hdrAutoDetected":true,"hdrPaperWhite":480,"hdrPeakNits":1038,"hdrUIBrightness":1.0}'),
                cs["HDR Display"])
            ae((True, True, True), tuple(cs["Disable at Boot"][k] for k in ("Effects11", "PhysicalSky", "PostProcessing")))
            ae(_jl('{"activePackId":"","baselinePackIds":["Theos Render Pipeline"],"defaultPacksSeen":["Default Physical Sky","Default Post Processing"]}'),
                cs["Presets"])
            ain("bUse64bitsHDRRenderTarget = 1", rtxt(self.pf("SkyrimPrefs.ini")))
            at(
                ({"status": "PASS", "differences": []}) == (modops_stability.readback(self.ctx, hardware=self.hardware))
                and (tune(self.ctx, hardware=self.hardware)["snapshot"]) is None
            )
            heal.assert_not_called()
    def test_cs206_sdr_monitor_without_weather_or_trp(self):
        self.cs206({"hdr_active": False, "peak_nits": 80.0}, plugins="*Skyrim.esm\nAzurite Weathers III.esp\n", trp=False)  # inactive weather row
        tune(self.ctx, hardware=self.hardware)
        cs = rjson(self.cs)
        at(
            (({"enableHDR": False}, False, True)) == ((cs["HDR Display"], "Presets" in cs, cs["Disable at Boot"]["Effects11"]))
            and not ({"PhysicalSky", "PostProcessing"} & set(cs["Disable at Boot"]))
            and ("PASS") == (modops_stability.readback(self.ctx, hardware=self.hardware)["status"])
        )
        wjson(self.cs, dict(cs, Presets={"baselinePackIds": ["My Pack"]}))
        self.add_mod("TRP", {"TheosRenderPipeline.dll": b"fixture"})
        ae([["My Pack", "Theos Render Pipeline"]], [c["new"] for c in tune(self.ctx, dry_run=True,
            hardware=self.hardware)["changes"] if c["key"] == "baselinePackIds"])
        wjson(self.cs, dict(cs, Version="1-9-1-0"))  # CS v1: no HDR Display write
        af([c for c in tune(self.ctx, dry_run=True, hardware=self.hardware)["changes"] if c["section"] == "HDR Display"])
    def test_cs206_autohdr_self_heal_only_on_apply(self):
        import modops_hardware as hw
        key, exe = hw.AUTOHDR_KEY, str(self.game / "SkyrimSE.exe")
        reg = {exe.casefold(): "SwapEffectUpgradeEnable=1;AutoHDREnable=1;"}
        read = lambda hive, k, n: reg.get(n.casefold()) if (hive, k) == ("HKCU", key) else None  # noqa: E731
        write = lambda hive, k, n, v: reg.__setitem__(n.casefold(), v) if (hive, k) == ("HKCU", key) else self.fail(f"host write {k}")  # noqa: E731
        self.cs206({"hdr_active": True, "peak_nits": 1000.0}, trp=False)
        with pn(hw, "_reg_read", read), pn(hw, "_reg_write", write), po(hw, "_run") as run, po(hw, "audit_os_optimization") as audit:
            tune(self.ctx, dry_run=True, hardware=self.hardware)
            modops_stability.readback(self.ctx, hardware=self.hardware)
            ain("AutoHDREnable=1", reg[exe.casefold()])  # dry run and readback never write
            tune(self.ctx, hardware=self.hardware)
            ae("SwapEffectUpgradeEnable=1;AutoHDREnable=2096;", reg[exe.casefold()])
            run.assert_not_called()  # no fsutil / powercfg
            audit.assert_not_called()  # no host-wide GameDVR or power steps
            backups = list(self.ctx.profile_dir.glob("os-optimize-backup-*.json"))
            ae(
                (["auto_hdr"], ["RESTORED"], "SwapEffectUpgradeEnable=1;AutoHDREnable=1;",),
                ([st["name"] for st in json.loads(backups[0].read_text("utf-8"))["steps"]],
                 [st["status"] for st in hw.restore_os_optimization(backups[0], reg_writer=write)["steps"]], reg[exe.casefold()],),
            )  # restore-compatible snapshot
            ae([], rjson(self.cs)["Presets"]["baselinePackIds"])  # weather overhaul, no TRP
        for disp, drop_cs in (({"hdr_active": False}, False), ({"hdr_active": True}, True)):
            self.cs206(disp, trp=False)
            if drop_cs: self.cs.unlink()
            with po(hw, "disable_skyrim_autohdr") as heal, po(hw, "apply_os_optimization") as host:
                tune(self.ctx, hardware=self.hardware)
                heal.assert_not_called()
                host.assert_not_called()
    def test_cs206_readback_passes_after_runtime_pack_append(self):
        self.cs206({"hdr_active": True, "peak_nits": 1000.0})
        with pm("modops_hardware.disable_skyrim_autohdr"):
            tune(self.ctx, hardware=self.hardware)
        data = rjson(self.cs)
        data["Presets"]["defaultPacksSeen"].append("Theos Render Pipeline")  # CS 2.0.6 at runtime
        wjson(self.cs, data, indent=1)
        ae({"status": "PASS", "differences": []}, modops_stability.readback(self.ctx, hardware=self.hardware))
        data["Presets"]["baselinePackIds"] = ["My Pack", "Default Physical Sky", "Theos Render Pipeline"]
        wjson(self.cs, data, indent=1)
        ae([["My Pack", "Theos Render Pipeline"]], [c["new"] for c in tune(self.ctx, dry_run=True,
            hardware=self.hardware)["changes"] if c["key"] == "baselinePackIds"])
    def test_hw_preset_vram_sets_shader_ceiling_on_any_display(self):
        rep = self.pf("modops-hardware-report.json")
        fallback = lambda: (lambda p: (p.get("name"), p.get("fallback")))(modops_stability._hw_preset(self.ctx))
        ae(("medium", True), fallback())  # no report
        for gib, want in _jl('[[24,"ultra"],[16,"ultra"],[12,"ultra-gi"],[8,"high"],[6,"medium"],[4,"low"]]'):
            wjson(rep, {"display": {"width": 1920, "height": 1080}, "gpu": {"vram_bytes": gib * 2**30}, "recommendations": {"texture_tier": "1K"}})
            ae(want, modops_stability._hw_preset(self.ctx).get("name"), gib)
        for tex, want in (("4K", "ultra"), ("2K", "high"), ("1K", "low")):  # no VRAM figure: texture tier fallback
            wjson(rep, {"gpu": {"vram_bytes": None}, "recommendations": {"texture_tier": tex}})
            ae(want, modops_stability._hw_preset(self.ctx).get("name"), tex)
        wjson(rep, {"gpu": {"vram_bytes": True}, "recommendations": {}})
        ae(("medium", True), fallback())
    def test_weather_overhaul_match_is_anchored(self):
        for plugin, hit in _jl('[["alexander_wander.esp",false],["my_gnat.esp",false],["Azurite Weathers III.esp",true],["NAT-ENB.esp",true]]'):
            self.cs206({"hdr_active": False}, plugins=f"*Skyrim.esm\n*{plugin}\n", trp=False)
            keys = {r["key"] for f in tune(self.ctx, dry_run=True, hardware=self.hardware)["files"] for r in f["settings"] if r["section"] == "Disable at Boot"}
            ae(hit, "PhysicalSky" in keys, plugin)
    def test_bootstrap_first_run_optimizes_host_outside_test_runner(self):
        import modops_bootstrap as boot, modops_elevate as el, modops_hardware as hw
        from types import SimpleNamespace
        b = SimpleNamespace(project=modops.ROOT, profile="Fresh", settings={"mo2_root": str(self.base / "FreshMO2"), "game_root": str(self.game)})
        rep = _jl('{"display":{"hdr_active":true},"recommendations":{"texture_tier":"2K"}}')
        with po(hw, "build_hardware_report", rep) as build, po(hw, "apply_os_optimization", _jl('{"steps":[{},{}],"audit":{"summary":"2 CHANGE"}}')) as apply:
            ae(_jl('{"hardware":{"texture_tier":"2K"},"os_optimization":{"steps":2,"summary":"2 CHANGE"}}'), boot.NativeOps().optimize_host(b))
            hctx = build.call_args.args[0]
            ae((Path(b.settings["mo2_root"]) / 'profiles/Fresh', self.game, None), (Path(hctx.profile_dir), hctx.game, hctx.proxy_report))
            apply.assert_called_once_with(hctx, dry_run=False, fix_autohdr=True)
            build.side_effect = OSError("no DXGI")
            ae({"os_optimization": {"error": "OSError: no DXGI"}}, boot.NativeOps().optimize_host(b))
        ops = boot.NativeOps()
        b = SimpleNamespace(project=modops.ROOT, settings={"mo2_root": "m", "game_root": "g", "backup_dir": "b"}, context=None, download=None, steam_dir=lambda: "s", wait=lambda status: None)
        with po(el, "run", {"state": {}}), po(boot, "ensure_dotnet"), po(ops, "optimize_host", {"hardware": 1}) as opt:
            self.assertNotIn("hardware", ops.provision_host(b))  # unit tests never mutate the live OS
            with po(el, "under_test_runner", False):
                ae(1, ops.provision_host(b)["hardware"])
            opt.assert_called_once_with(b)
    def test_c1_winner_refreshes_presets_but_keeps_measured_fg(self):
        stale = _jl(
            '{"name":"ultra","cs":{"Upscaling":{"qualityMode":0,"frameGenerationMode":1}},"cs2":{"Grass Optimizat'
            'ions":{"FullDetailPixelSize":16.0}},"extra":7}'
        )
        c1 = self.pf("modops-c1.json")
        for fgm, want in ((0, 0), (1, 1), (2, 0)):
            wjson(c1, {"winner": {"preset": dict(stale, cs={"Upscaling": {"frameGenerationMode": fgm}})}})
            got = modops_stability.c1_winner_preset(self.ctx)
            ae((4.0, 1, want, 7), (got["cs2"]["Grass Optimizations"]["FullDetailPixelSize"], got["cs2"]["Hair Specular"]["EnableSelfShadow"],
                got["cs"]["Upscaling"]["frameGenerationMode"], got["extra"]), fgm)
        wjson(c1, {"winner": {"preset": dict(stale, name="gone")}})
        ae(dict(stale, name="gone"), modops_stability.c1_winner_preset(self.ctx))
