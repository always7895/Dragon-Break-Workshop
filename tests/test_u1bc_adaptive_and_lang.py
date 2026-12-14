"""U1b/U1c: any-hardware tune, renewal hygiene, owner-click mirrors and the zh/en game-language switch."""
import contextlib, io, json, os, time, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, modops
import modops_audit, modops_done as done, modops_hardware as hw, modops_loggates as lg, modops_mcm as mcm, modops_owner_click as owner
import modops_requirements as req, modops_sources as src, modops_stability as st, modops_translate as tr, modops_vfs_engine as vfs
import test_e4_log_gates as _e4, test_m2_bootstrap_hw as _m2, test_m5b_optimize_and_doctor as _m5b, test_owner_click_list as _oc
import test_u1_master_pipeline_gates as _u1

GIB, REAL_HW_REPORT = 2**30, st.hardware_report  # saved before FakeMO2 patches it
H = {  # (adapter, display, RAM GiB): H1..H4 of the U1b hardware matrix
    "intel_igpu_4g": (_m2.adapter(0x8086, 0x46A6, 4, "Intel(R) UHD Graphics"), {"width": 1920, "height": 1080, "refresh_hz": 60}, 16),
    "rtx3060_8g": (_m2.adapter(0x10DE, 0x2503, 8, "NVIDIA GeForce RTX 3060"), {"width": 1920, "height": 1080, "refresh_hz": 144}, 16),
    "rx7800xt_16g": (_m2.adapter(0x1002, 0x747E, 16, "AMD Radeon RX 7800 XT"), {"width": 2560, "height": 1440, "refresh_hz": 165}, 32),
    "rtx5090_32g": (_m2.adapter(0x10DE, 0x2B85, 32, "NVIDIA GeForce RTX 5090"), {"width": 3840, "height": 2160, "refresh_hz": 240}, 64)}


def _w(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))


def _quiet(fn, *a, **kw):
    with contextlib.redirect_stdout(io.StringIO()): return fn(*a, **kw)


class HardwareMatrixTests(FakeMO2, unittest.TestCase):  # D1..D5
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        modops.write_json(self.base / "catalog.json", {"schema": "modops.modlist-catalog.v1", "entries": [], "scale": {"texture_tiers": _m2.SCALE["texture_tiers"]}})
        for rel, text in {"Engine/SKSE/Plugins/EngineFixes.toml": "[Patches]\n", "Display/SKSE/Plugins/SSEDisplayTweaks.ini": "[Render]\n"}.items(): _w(self.mo2 / "mods" / rel, text)
        self.cs = self.mo2 / "mods/Shaders/SKSE/Plugins/CommunityShaders/SettingsUser.json"
        _w(self.cs, json.dumps({"Version": "2-0-6-0", "Upscaling": {"upscaleMethod": 2, "upscaleMethodNoDLSS": 0}}))
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+Engine\n+Display\n+Shaders\n")

    def report(self, key):
        a, disp, ram = H[key]
        b = _m2.FakeBackend([a], dict(disp, color_space=0, max_luminance=0, sdr_white_raw=0), ram=ram * GIB)
        with mock.patch("shutil.disk_usage", return_value=SimpleNamespace(free=500 * GIB)): return hw.build_hardware_report(self.ctx, backend=b)

    def tune(self, key, **kw):
        rep = self.report(key)
        hard = {"width": rep["display"]["width"], "height": rep["display"]["height"], "refresh_hz": rep["display"]["refresh_hz"], "vrr": None, "gpu": rep["gpu"]["description"]}
        res = st.tune(self.ctx, dry_run=True, hardware=hard, **kw)
        vals = {(Path(f["path"]).name, r["section"], r["key"]): r["new"] for f in res["files"] for r in f["settings"]}
        return rep, res, vals

    def test_h1_4gb_igpu_caps_tier_and_picks_low_without_dlss(self):
        rep, res, v = self.tune("intel_igpu_4g")
        self.assertLessEqual(rep["recommendations"]["recommended_max_tier"], 1000)
        self.assertIn("VRAM_BELOW_6GIB", rep["recommendations"]["tier_caps"])
        self.assertEqual(("1024", "1024", "4000"), (v[("SkyrimPrefs.ini", "Display", "iShadowMapResolution")], v[("Skyrim.ini", "Display", "iShadowMapResolutionPrimary")], v[("SkyrimPrefs.ini", "Display", "fShadowDistance")]))
        self.assertNotIn(("SettingsUser.json", "Upscaling", "upscaleMethod"), v)
        self.assertEqual((2, False), (v[("SettingsUser.json", "Upscaling", "upscaleMethodNoDLSS")], res["frame_generation"]))

    def test_h2_rtx3060_144hz_dlss_and_fg_off_below_200hz_in_both_plans(self):
        rep, res, v = self.tune("rtx3060_8g")
        self.assertEqual((3, 0, False, False), (v[("SettingsUser.json", "Upscaling", "upscaleMethod")], v[("SettingsUser.json", "Upscaling", "frameGenerationMode")], res["frame_generation"], hw.resolve_upscaler_plan(rep)["fg"]))
        self.assertEqual("2048", v[("SkyrimPrefs.ini", "Display", "iShadowMapResolution")])  # medium: 8 GiB, 1080p
        self.assertEqual(2000, rep["recommendations"]["recommended_max_tier"])

    def test_h3_rx7800xt_1440p_high_preset_never_dlss(self):
        rep, res, v = self.tune("rx7800xt_16g")
        self.assertEqual(("2K", "2048", "8000"), (rep["recommendations"]["texture_tier"], v[("SkyrimPrefs.ini", "Display", "iShadowMapResolution")], v[("SkyrimPrefs.ini", "Display", "fShadowDistance")]))
        self.assertNotIn(("SettingsUser.json", "Upscaling", "upscaleMethod"), v)
        self.assertEqual(2, v[("SettingsUser.json", "Upscaling", "upscaleMethodNoDLSS")])
        self.assertFalse(res["frame_generation"] or hw.resolve_upscaler_plan(rep)["fg"])  # 165 Hz < 200 Hz
        c1 = {"name": "ultra", "cs": {"Upscaling": {"upscaleMethod": 3, "qualityMode": 0}}}  # an old C1 winner that still carries DLSS
        self.assertNotIn(("SettingsUser.json", "Upscaling", "upscaleMethod"), self.tune("rx7800xt_16g", preset=c1)[2])

    def test_h4_rtx5090_4k240_ultra_dlss_fg_on_uncapped(self):
        rep, res, v = self.tune("rtx5090_32g")
        self.assertEqual(("4K", None), (rep["recommendations"]["texture_tier"], rep["recommendations"]["recommended_max_tier"]))
        self.assertEqual(("4096", "4096", "10000", 3, 1), (v[("SkyrimPrefs.ini", "Display", "iShadowMapResolution")], v[("Skyrim.ini", "Display", "iShadowMapResolutionPrimary")], v[("SkyrimPrefs.ini", "Display", "fShadowDistance")], v[("SettingsUser.json", "Upscaling", "upscaleMethod")], v[("SettingsUser.json", "Upscaling", "frameGenerationMode")]))
        self.assertTrue(res["frame_generation"] and hw.resolve_upscaler_plan(rep)["fg"])

    def test_h5_go_hardware_report_written_and_c1_winner_beats_it(self):
        b = _m2.FakeBackend([H["rx7800xt_16g"][0]], dict(H["rx7800xt_16g"][1], color_space=0, max_luminance=0, sdr_white_raw=0))
        fail = lambda *a, **k: SimpleNamespace(returncode=1, stdout=b"", stderr=b"")  # noqa: E731
        with mock.patch.object(st, "build_hardware_report", lambda ctx: hw.build_hardware_report(ctx, backend=b)), mock.patch.object(st, "_ps_json", return_value=None):
            out = REAL_HW_REPORT(self.ctx, execute=fail, dxgi=True)
            self.assertNotIn("dxgi", REAL_HW_REPORT(self.ctx, execute=fail))  # only go asks for the DXGI probe
        self.assertEqual("2K", out["dxgi"]["texture_tier"])
        self.assertEqual("2K", json.loads((self.ctx.profile_dir / "modops-hardware-report.json").read_text(encoding="utf-8"))["recommendations"]["texture_tier"])
        self.assertIn("hardware_report(ctx, dxgi=True)", Path(modops.__file__).read_text(encoding="utf-8"))
        self.assertEqual("high", st._hw_preset(self.ctx)["name"])
        modops.write_json(self.ctx.profile_dir / "modops-c1.json", {"winner": {"preset": {"name": "low", "cs2": {}, "ini": {"SkyrimPrefs.ini": {"Display": {"iShadowMapResolution": 1024}}}}}})
        self.assertEqual("1024", self.tune("rx7800xt_16g")[2][("SkyrimPrefs.ini", "Display", "iShadowMapResolution")])
        (self.ctx.profile_dir / "modops-c1.json").unlink()
        (self.ctx.profile_dir / "modops-hardware-report.json").write_text("{broken", encoding="utf-8")
        self.assertEqual({}, st._hw_preset(self.ctx))  # corrupt or missing report: today's ultra defaults
        res = st.tune(self.ctx, dry_run=True, hardware={"width": 1920, "height": 1080, "refresh_hz": 60, "vrr": None, "gpu": "AMD"})
        self.assertIn(("Display", "iShadowMapResolution", "4096"), [(r["section"], r["key"], r["new"]) for f in res["files"] for r in f["settings"]])

    def test_h6_high_plan_upgrades_to_ultimate_without_elevation(self):
        fake, ctx = _m5b.FakeOS(), SimpleNamespace(mo2=Path("E:/Modding/MO2"), profile_dir=self.base)
        fake.active, kw = hw.HIGH_PLAN, {"runner": fake.run, "reg_reader": fake.read, "cache_dirs": []}
        self.assertEqual("OPTIMAL", hw.audit_os_optimization(ctx, **kw)["checks"]["power_plan"]["status"])  # Ultimate not offered: High stays
        fake.schemes.add(hw.ULTIMATE_PLAN)
        audit = hw.audit_os_optimization(ctx, **kw)
        self.assertEqual(("CHANGE", True), (audit["checks"]["power_plan"]["status"], audit["checks"]["power_plan"]["ultimate_upgrade_available"]))
        res = hw.apply_os_optimization(ctx, dry_run=False, backup_dir=self.base, **kw, reg_writer=fake.write)
        self.assertEqual(hw.MODOPS_ULTIMATE, fake.active)
        self.assertFalse(hw.os_needs_elevation({"checks": {"power_plan": audit["checks"]["power_plan"]}}))
        hw.restore_os_optimization(res["backup"], runner=fake.run, reg_writer=fake.write)
        self.assertEqual(hw.HIGH_PLAN, fake.active)


class RenewalHygieneTests(FakeMO2, unittest.TestCase):  # D6..D9, U1c 1.2
    def test_r1_legacy_receipt_with_matching_fomod_is_current(self):
        pins = {"fomod_choices": ["Main/COIN - Requiem", "Patches/None"]}
        self.assertTrue(modops.install_rule_inputs_current({"fomod": list(pins["fomod_choices"])}, pins))
        self.assertFalse(modops.install_rule_inputs_current({"fomod": ["Main/Other"]}, pins))
        self.assertFalse(modops.install_rule_inputs_current({"install_rule_inputs": {}, "fomod": list(pins["fomod_choices"])}, pins))  # a recorded key that differs is a real change
        self.assertFalse(modops.install_rule_inputs_current({"fomod": list(pins["fomod_choices"])}, dict(pins, fomod_plugins=["A.esp"])))

    def test_r2_docs_only_mod_is_incomplete_game_data_is_not(self):
        for name, files in {"Docs": {"Images/a.jpg": b"j", "readme.txt": "r", "meta.ini": "[General]\n"}, "Tex": {"textures/a.dds": b"d", "a.png": b"p"},
                            "Dll": {"SKSE/Plugins/x.dll": b"x", "Images/b.png": b"p"}, "Ui": {"Interface/icon.png": b"p"}, "Esp": {"A.esp": b"e"}}.items():
            for rel, data in files.items(): _w(self.mo2 / "mods" / name / rel, data)
        rows = {r["name"]: (r["status"], r["missing_paths"]) for r in modops.payload_report(self.ctx, [self.entry(n) for n in ("Docs", "Tex", "Dll", "Ui")] + [self.entry("Esp", plugins=["A.esp"])])}
        self.assertEqual({"Docs": ("INCOMPLETE", ["<no game payload>"]), "Tex": ("COMPLETE", []), "Dll": ("COMPLETE", []), "Ui": ("COMPLETE", []), "Esp": ("COMPLETE", [])}, rows)
        self.assertFalse(modops.missing_payload(self.mo2 / "mods" / "Docs", self.entry("Docs")))  # report only: no reinstall loop
        self.assertIn("129909", src._slots_cfg()["blocked_modids"])

    def test_r3_version_drift_ignores_dll_and_meta_labels(self):
        row = lambda cat, inst, dll="7.0.0.1": {"catalogue_version": cat, "catalogue_file_version": "5.0", "installed_versions": inst,  # noqa: E731
                                                "artifacts": [{"kind": "skse_dll", "dll": "x.dll", "file_version": dll}]}
        self.assertEqual([], vfs._drift(row("5.0.0.4", [{"source": "install_receipt", "version": "5.0.0.4"}, {"source": "meta.ini", "version": "d2025.10.2.0"}])))
        self.assertEqual([], vfs._drift(row("1.2", [{"source": "meta.ini", "version": "1.0.0.0"}])))
        self.assertEqual(["catalogue.version", "install_receipt"], [d["source"] for d in vfs._drift(row("1.2", [{"source": "install_receipt", "version": "1.1"}]))])

    def test_r4_update_check_records_upload_time_for_staleness(self):
        e = self.entry("Old Mod", kind="nexus", modid=10, fileid=100, version="1.0")
        files = [{"fileId": 100, "name": "Old Mod", "version": "1.0", "category": "MAIN", "date": 1_600_000_000}, {"fileId": 101, "name": "Old Mod", "version": "1.1", "category": "MAIN", "uploaded_timestamp": "1700000000"}]
        rows = _quiet(modops.detect_updates, self.ctx, [e], nexus_lookup=lambda _m: files, github_lookup=lambda _r: "0")
        self.assertEqual((1_600_000_000, 1_700_000_000), (e["file_date_epoch"], rows[0]["file_date_epoch"]))
        self.assertTrue(src.is_stale_mod(e, now=1_600_000_000 + 19 * 30.44 * 86400))
        self.assertFalse(src.is_stale_mod(e, now=1_600_000_000 + 17 * 30.44 * 86400))
        bad = self.entry("Odd", kind="nexus", modid=11, fileid=5, version="1.0")
        _quiet(modops.detect_updates, self.ctx, [bad], nexus_lookup=lambda _m: [{"fileId": 5, "version": "1.0", "category": "MAIN", "date": "2020-01-01"}], github_lookup=lambda _r: "0")
        self.assertNotIn("file_date_epoch", bad)  # a non-epoch date never breaks the update check

    def test_r5_owner_click_moves_mirrored_nexus_rows_off_the_click_list(self):
        ns = SimpleNamespace(entry=lambda name, kind, archive="", **f: {"name": name, "kind": kind, "archive": archive, "enabled": True, **f})
        rows = [ns.entry("MCM Helper", "nexus", "mcm.7z", modid=53000, fileid=1), ns.entry("Plain", "nexus", "p.7z", modid=77, fileid=2), ns.entry("Direct", "nexus", "d.7z", modid=88, fileid=3)]
        report, summary, blockers = _oc.OwnerClickListSmoke.evidence(ns, rows)
        mirrors = [{"name": "MCM Helper", "modid": 53000, "kind": "github", "repo": "Exit-9B/MCM-Helper"}, {"name": "Direct", "modid": 88, "kind": "direct", "url": "https://example.org/d.7z"}]
        with mock.patch.object(src, "all_direct_mirrors", return_value=mirrors): plan = owner.build_inventory(rows, report, summary, blockers, [self.base])
        got = {k: [(r["name"], r["kind"], r.get("mirror")) for r in v] for k, v in plan["missing"].items()}
        self.assertEqual({"nexus": [("Plain", "nexus", None)], "github": [("MCM Helper", "mirror", "Exit-9B/MCM-Helper")], "direct": [("Direct", "mirror", "https://example.org/d.7z")]}, got)


class LanguageSwitchTests(FakeMO2, unittest.TestCase):  # U1c 2.3
    def catalogue(self):
        self.catalog([self.entry("Base"), self.entry("Foo CHT 1.0"), self.entry("Bar Strings", kind="translation"), self.entry("Bar Patch", patch_for=["Foo CHT 1.0"])])

    def set_lang(self, lang):
        self.ctx.lang = lang
        return self.ctx

    def test_l1_zh_default_and_settings_language_case_insensitive(self):
        self.assertEqual("zh", self.ctx.lang)
        self.catalogue()
        self.assertEqual({"Base", "Foo CHT 1.0", "Bar Strings", "Bar Patch"}, {e["name"] for e in _quiet(modops.read_catalogue, self.ctx)})
        _w(self.base / "ls.json", json.dumps({"language": "EN"}))
        with mock.patch.dict(os.environ, {"MODOPS_LOCAL_SETTINGS": str(self.base / "ls.json")}): self.assertEqual("en", modops.Context(self.args).lang)
        with mock.patch.dict(os.environ, {"MODOPS_LANG": "en"}): self.assertEqual("zh", modops.Context(SimpleNamespace(**vars(self.args), game_lang="zh")).lang)  # --lang wins

    def test_l2_en_drops_translation_rows_and_skips_cht_steps(self):
        self.catalogue()
        with mock.patch.dict(os.environ, {"MODOPS_LANG": "en"}): ctx = modops.Context(self.args)
        self.assertEqual("en", ctx.lang)
        rows = _quiet(modops.read_catalogue, ctx)
        self.assertEqual(["Base"], [e["name"] for e in rows])  # Bar Patch follows its CHT target out
        self.assertEqual(["Base"], [e["name"] for e in req.curated_only(ctx, [self.entry("Base"), self.entry("Foo CHT 1.0"), self.entry("Bar Strings", kind="translation")])])
        with mock.patch.object(modops, "generate_cht_fill", side_effect=AssertionError("en never fills")), mock.patch.object(modops, "go_lstring_repair", side_effect=AssertionError("en never repairs")):
            self.assertIsNone(_quiet(modops.go_cht_fill, ctx))
            self.assertIsNone(_quiet(modops.localize, ctx, rows))
        self.assertEqual([], list((self.mo2 / "mods").iterdir()))

    def test_l3_zh_en_zh_round_trip_of_owned_cht_overlays(self):
        import modops_lstring as ls
        _w(self.mo2 / "mods/Base/base.txt", "x")
        _w(self.mo2 / "mods/Foo CHT 1.0/strings.txt", "x")
        _w(self.mo2 / "mods" / ls.OVERLAY_MOD / ls.RECEIPT_NAME, json.dumps({"schema": ls.SCHEMA, "mod": ls.OVERLAY_MOD, "outputs": {}}))
        _w(self.mo2 / "mods" / tr.FILL_MOD / ".modops-cht-fill.json", json.dumps({"schema": "modops.cht-fill-receipt.v1", "mod": tr.FILL_MOD, "plugins": []}))
        _w(self.mo2 / "mods" / modops.SP_NAMES_MOD / "SKSE/Plugins/SkyPatcher/x.ini", "filterByWeapons=a:fullName=~~\n")
        _w(self.mo2 / "mods" / "ModOps - CHT Fonts" / "Interface/fontconfig.txt", "x")
        self.catalog([self.entry("Base"), self.entry("Foo CHT 1.0")])
        cht = ("Foo CHT 1.0", tr.FILL_MOD, ls.OVERLAY_MOD, modops.SP_NAMES_MOD, "ModOps - CHT Fonts")

        def run(lang, fill_on=False):
            if fill_on: modops.write_text(self.ctx.profile_dir / "modlist.txt", f"+{tr.FILL_MOD}\n")
            with mock.patch("modops_fonts.owned_fonts", return_value=True): _quiet(modops.write_profile, self.set_lang(lang), _quiet(modops.read_catalogue, self.ctx))
            rows = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
            return {n: next((r[0] for r in rows if r[1:] == n), None) for n in cht}

        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        first = run("zh", fill_on=True)
        self.assertEqual(dict.fromkeys(cht, "+"), first)
        self.assertEqual(dict.fromkeys(cht), run("en"))  # nothing CHT stays listed, so nothing stays enabled
        again = run("zh")
        self.assertEqual(dict(first, **{tr.FILL_MOD: "-"}), again)  # the fill waits for its zh regeneration
        with mock.patch.object(modops, "go_lstring_repair"), mock.patch.object(modops, "generate_cht_fill", return_value="regenerated") as gen, mock.patch.object(modops, "localize_compare_equipment"), mock.patch.object(modops, "go_skypatcher_names"):
            self.assertEqual("regenerated", modops.go_cht_fill(self.ctx))
        gen.assert_called_once()

    def test_l4_en_finalscan_done_and_doctor_pass_on_english_text_only(self):
        counts = {"english_left": 50, "japanese_left": 0, "raw_keys": 0, "translation_file_problems": 0, "mojibake_left": 0, "taiwan_unify_left": 4, "missing_glyphs": 0, "desc_ini_english_left": 9}
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        scan = lambda c: {"schema": "modops.finalscan.v1", "ok": False, "counts": c}  # noqa: E731
        with mock.patch.object(modops, "run_input_fingerprint", return_value=None), mock.patch("modops_finalscan.verify_final_winners", side_effect=lambda _c: scan(dict(counts))):
            self.assertFalse(_quiet(modops.final_english_report, self.set_lang("zh"))["ok"])
            rep = _quiet(modops.final_english_report, self.set_lang("en"))
            self.assertEqual((True, "en"), (rep["ok"], rep["lang"]))
            self.assertEqual("DONE", done._check_english(done._Run(self.ctx, None, None))["status"])
            doc = modops_audit.run_doctor(self.ctx, os_audit={"summary": {"OPTIMAL": 9}})
            self.assertEqual(0, doc["cht"]["english_left"])
            self.assertNotIn("CHT_ENGLISH_LEFT", doc["ready_to_play"]["blockers"])
        with mock.patch.object(modops, "run_input_fingerprint", return_value=None), mock.patch("modops_finalscan.verify_final_winners", side_effect=lambda _c: scan(dict(counts, raw_keys=3))):
            self.assertFalse(_quiet(modops.final_english_report, self.ctx)["ok"])  # en still fails broken $KEY labels
            self.assertEqual("NOT_DONE", done._check_english(done._Run(self.ctx, None, None))["status"])
            self.assertIn("CHT_FINALSCAN_FAIL", modops_audit.run_doctor(self.ctx, os_audit={"summary": {"OPTIMAL": 9}})["ready_to_play"]["blockers"])

    def test_l5_add_lang_is_report_language_and_bad_game_lang_refused(self):
        seen = []
        with mock.patch("modops_add.run_add", side_effect=lambda a: seen.append(modops.Context(a).lang) or 0):
            self.assertEqual(0, modops.main(["add", "--lang", "en", "--profile", "Smoke", "--catalog", str(self.base / "catalog.json"), "--mo2", str(self.mo2)]))
        self.assertEqual(["zh"], seen)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit): modops.main(["go", "--profile", "Smoke", "--lang", "xx"])

    def test_l6_cs_language_and_cs_cht_gate_follow_lang(self):
        cs = self.mo2 / "mods/Shaders/SKSE/Plugins/CommunityShaders/SettingsUser.json"
        _w(cs, json.dumps({"General": {"Language": "zh_TW"}, "Advanced": {"Compiler Threads": 6}}))
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+Shaders\n")
        _quiet(mcm.apply_runtime_settings, self.set_lang("en"), cpu_cores=8, ram_gb=16)
        self.assertEqual("en", json.loads(cs.read_text(encoding="utf-8"))["General"]["Language"])
        _quiet(mcm.apply_runtime_settings, self.set_lang("zh"), cpu_cores=8, ram_gb=16)
        self.assertEqual("zh_TW", json.loads(cs.read_text(encoding="utf-8"))["General"]["Language"])
        _w(Path(self.ctx.ini) / "SKSE" / "CommunityShaders.log", _e4.CS_CHT.replace("'zh_TW'", "'en'"))
        zh = lg.evaluate_e4(self.ctx, None, allow={})["cs_cht"]
        en = lg.evaluate_e4(self.set_lang("en"), None, allow={})["cs_cht"]
        self.assertNotEqual("PASS", zh["status"])
        self.assertEqual(("PASS", "CS_EN_MODE"), (en["status"], en["reason"]))

    def test_l7_mcm_unlocked_en_restores_english_and_keeps_script_guard(self):
        for rel, text in {"Engine/SKSE/Plugins/EngineFixes.toml": "[Patches]\n", "Display/SKSE/Plugins/SSEDisplayTweaks.ini": "[Render]\n"}.items(): _w(self.mo2 / "mods" / rel, text)
        _w(self.mo2 / "mods/MCMU/SKSE/Plugins/MCM-Unlocked.dll", b"x")
        _w(ini := self.mo2 / "mods/MCMU/SKSE/Plugins/MCM-Unlocked.ini", _u1.MCMU)
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+MCMU\n+Engine\n+Display\n")
        st.tune(self.set_lang("zh"), hardware=_u1.HW)
        self.assertIn("AutoSort_English = + 自動排序", ini.read_bytes().decode("utf-8"))
        st.tune(self.set_lang("en"), hardware=_u1.HW)
        text = ini.read_bytes().decode("utf-8")
        self.assertEqual(text.replace("bOverwriteInvalidScripts = 0", "bOverwriteInvalidScripts = 1"), _u1.MCMU.replace("Choose whether to fully reset.", json.loads((modops.ROOT / "config/cht-skse-ui.json").read_text(encoding="utf-8"))["mcm_unlocked_en"]["ResetWarning_English"]))
        self.assertIn("bOverwriteInvalidScripts = 0", text)

    def test_l8_ui_qa_language_is_report_only_in_en(self):
        src_text = Path(__import__("modops_worldqa").__file__).read_text(encoding="utf-8")
        self.assertIn('smoke_menu_report_only = ("language",) if smoke or getattr(ctx, "lang", "zh") == "en" else ()', src_text)
        self.assertIn('"language_gating": not smoke_menu_report_only', src_text)


if __name__ == "__main__":
    unittest.main()
