"""Synthetic MO2 tree for the MCM preset applier. Never touches a real installation."""
import contextlib, io, json, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, modops
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops_mcm
DEFAULTS = "[General]\nbOn=0\nsCap=abc\n\n[Debug]\nbDraw=0\n"
def quiet(fn, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()): return fn(*args, **kwargs)

def _w(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data) if isinstance(data, bytes) else path.write_text(data, encoding="utf-8", newline="\n")
    return path

class McmPresetSmoke(unittest.TestCase):
    def setUp(self):
        self.addCleanup((temp := tempfile.TemporaryDirectory(prefix="mcm-smoke-")).cleanup)
        self.mo2 = Path(temp.name) / "MO2"
        self.profile = self.mo2 / "profiles" / "Main"
        (self.mo2 / "overwrite").mkdir(parents=True)
        _w(self.profile / "modlist.txt", "+Synth\n")
        _w(self.mo2 / "mods" / "Synth" / "MCM" / "Config" / "Synth" / "settings.ini", DEFAULTS)
        self.folder = self.mo2 / "mods" / modops_mcm.MOD_NAME
        self.target = self.folder / "MCM" / "Settings" / "Synth.ini"
    presets = lambda self, pairs: {"Synth": {"General": pairs}}
    def _mcm_go_snapshot(self):
        ctx = SimpleNamespace(mo2=self.mo2, profile="Main", profile_dir=self.profile, backup=self.mo2 / "backups", ini=self.mo2 / "ini", game=self.mo2 / "game")
        for d in (ctx.backup, ctx.ini, ctx.game): d.mkdir(parents=True, exist_ok=True)
        return ctx, modops.snapshot(ctx, mods=[modops_mcm.MOD_NAME])
    def test_core_apply_idempotence_owner_edits_and_dry_run(self):
        dry = quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 1}), dry_run=True)
        self.assertEqual(("would-write", False), (dry["presets"]["Synth"]["file"], self.folder.exists()))
        rep = quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 1, "bMissing": 1}))
        text = self.target.read_text(encoding="utf-8")
        self.assertEqual(("written", [{"key": "General.bMissing", "reason": "unknown key"}]), (rep["presets"]["Synth"]["file"], rep["presets"]["Synth"]["skipped_keys"]))
        self.assertTrue("[General]" in text and "bOn=1" in text and "sCap" not in text and "bMissing" not in text and modops_mcm.SCHEMA in (self.folder / modops_mcm.RECEIPT).read_text(encoding="utf-8"))
        first, rep2 = self.target.read_bytes(), quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 1}))
        self.assertEqual(("kept", "unchanged", first), (rep2["presets"]["Synth"]["file"], rep2["receipt"], self.target.read_bytes()))
        rep3 = quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 3}))
        self.assertEqual(([], True), (rep3["presets"]["Synth"]["owner_kept"], "bOn=3" in self.target.read_text(encoding="utf-8")))
        rdata = json.loads((rpath := self.folder / modops_mcm.RECEIPT).read_text(encoding="utf-8"))
        for entry in rdata["presets"].values(): entry.pop("written", None)
        _w(rpath, json.dumps(rdata))
        quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 2}))
        self.assertIn("bOn=2", self.target.read_text(encoding="utf-8"))
        quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 1, "sCap": "x"}))
        _w(self.target, self.target.read_text(encoding="utf-8").replace("bOn=1", "bOn=9"))
        rep_keep, t_keep = quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 2, "sCap": "y"})), self.target.read_text(encoding="utf-8")
        self.assertTrue(rep_keep["presets"]["Synth"]["owner_kept"] == ["General.bOn"] and "bOn=9" in t_keep and "sCap=y" in t_keep)
        rep_rm = quiet(modops_mcm.apply, self.mo2, self.profile, {})
        self.assertEqual((["MCM/Settings/Synth.ini"], False, False), (rep_rm["removed"], self.target.exists(), "Synth.ini" in rpath.read_text(encoding="utf-8")))
    def test_providers_policy_gates_and_readback(self):
        owned = _w(self.mo2 / "overwrite" / "MCM" / "Settings" / "Synth.ini", "[General]\nbOn=7\n")
        rep = quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 1}))
        self.assertEqual(("skipped", "overwrite", False, "[General]\nbOn=7\n"), (rep["presets"]["Synth"]["status"], rep["presets"]["Synth"]["provider"], self.target.exists(), owned.read_text(encoding="utf-8")))
        presets_req = {**self.presets({"bOn": 1}), "__policy__": {"required": ["Synth"]}}
        rep_drift = quiet(modops_mcm.apply, self.mo2, self.profile, presets_req)
        self.assertTrue((rep_drift["presets"]["Synth"]["outcome"], rep_drift["blockers"][0]["file"]) == ("OVERWRITE_DRIFT", str(owned)) and "remove or relocate overwrite file" in rep_drift["blockers"][0]["reason"])
        self.assertRaisesRegex(modops.ModopsError, "Synth.*overwrite.*Synth.ini", modops.require_mcm_presets, rep_drift)
        orig_match = b"[General]\nbOn=1\nsCap=owner state\n"
        owned.write_bytes(orig_match)
        for _ in range(2):
            rep_ok = quiet(modops_mcm.apply, self.mo2, self.profile, presets_req)
            item = rep_ok["presets"]["Synth"]
            self.assertEqual(("APPLIED", "overwrite", True, str(owned), [], orig_match, False), (item["outcome"], item["effective_via"], item["effective_verified"], item["effective_path"], rep_ok["blockers"], owned.read_bytes(), self.target.exists()))
            self.assertTrue(modops.require_mcm_presets(rep_ok))
        owned.unlink()
        _w(self.mo2 / "mods" / "Lower" / "MCM" / "Settings" / "Synth.ini", "[General]\nbOn=5\n")
        _w(self.profile / "modlist.txt", "+Synth\n+Lower\n")
        rep_low = quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 1}))
        self.assertEqual(("skipped", "Lower", False), (rep_low["presets"]["Synth"]["status"], rep_low["presets"]["Synth"]["provider"], self.target.exists()))
        ui_path = _w(self.mo2 / "mods" / (ui_owner := "Nordic UI - TrueHUD Patch Style 2 1.2") / "MCM" / "Settings" / "Synth.ini", "[General]\nbOn=7\n")
        _w(self.profile / "modlist.txt", f"+{ui_owner}\n+Synth\n")
        rep_ui = quiet(modops_mcm.apply, self.mo2, self.profile, {**self.presets({"bOn": 1}), "__policy__": {"required": ["Synth"], "intentional_owners": {"Synth": [ui_owner]}}})
        e_ui = rep_ui["presets"]["Synth"]
        self.assertEqual(("INTENTIONAL_OWNER", ui_owner, str(ui_path), [], False), (e_ui["outcome"], e_ui["provider"], e_ui["provider_path"], rep_ui["blockers"], self.target.exists()))
        self.assertTrue(modops.require_mcm_presets(rep_ui) and "bOn=7" in ui_path.read_text(encoding="utf-8"))
        _w(self.mo2 / "mods" / "Unlisted UI" / "MCM" / "Settings" / "Synth.ini", "[General]\nbOn=8\n")
        _w(self.profile / "modlist.txt", "+Unlisted UI\n+Synth\n")
        rep_bad = quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 1}))
        self.assertEqual(("FAILED", 1), (rep_bad["presets"]["Synth"]["outcome"], len(rep_bad["blockers"])))
        _w(self.profile / "modlist.txt", f"+{modops_mcm.MOD_NAME}\n+Synth\n")
        rep_na = quiet(modops_mcm.apply, self.mo2, self.profile, {**self.presets({"bOn": 1}), "Uninstalled": {"General": {"bEnabled": 1}}, "__policy__": {"required": ["Synth", "Uninstalled"]}})
        self.assertEqual(("APPLIED", "NOT_APPLICABLE", True, str(self.target), []), (rep_na["presets"]["Synth"]["outcome"], rep_na["presets"]["Uninstalled"]["outcome"], rep_na["presets"]["Synth"]["effective_verified"], rep_na["presets"]["Synth"]["effective_path"], rep_na["blockers"]))
        self.assertTrue(modops.require_mcm_presets(rep_na))
        rej = quiet(modops_mcm.apply, self.mo2, self.profile, {**self.presets({"bMissing": 1}), "__policy__": {"required": ["Synth"]}})
        self.assertEqual(("FAILED", True), (rej["presets"]["Synth"]["outcome"], bool(rej["blockers"])))
        quiet(modops_mcm.apply, self.mo2, self.profile, presets_req)
        _w(self.target, self.target.read_text(encoding="utf-8").replace("bOn=1", "bOn=9"))
        mismatch = quiet(modops_mcm.apply, self.mo2, self.profile, presets_req)
        self.assertEqual(("kept", "FAILED"), (mismatch["presets"]["Synth"]["file"], mismatch["presets"]["Synth"]["outcome"]))
        self.assertTrue(all(f in mismatch["presets"]["Synth"]["reason"] for f in ("expected '1'", "changed in game", "remove the edited preset line to re-apply")))
        self.assertRaisesRegex(modops.ModopsError, "Synth.*expected", modops.require_mcm_presets, mismatch)
        _w(self.target, self.target.read_text(encoding="utf-8").replace("bOn=9\n", "") + "\n[Owner]\nsMemo=keep me\n")
        fixed = quiet(modops_mcm.apply, self.mo2, self.profile, presets_req)
        t_fix = self.target.read_text(encoding="utf-8")
        self.assertTrue((fixed["presets"]["Synth"]["outcome"], fixed["presets"]["Synth"]["effective_verified"]) == ("APPLIED", True) and "bOn=1" in t_fix and "sMemo=keep me" in t_fix)
    def test_overwrite_adoption_and_fail_closed_guards(self):
        _w(self.profile / "modlist.txt", f"+{modops_mcm.MOD_NAME}\n+Synth\n")
        source, presets = self.mo2 / "overwrite" / "MCM" / "Settings" / "Synth.ini", {**self.presets({"bOn": 1}), "__policy__": {"required": ["Synth"]}}
        _, snap = self._mcm_go_snapshot()
        _w(source, "[General]\nbOn=9\n")
        orig_link = Path.is_symlink
        with mock.patch.object(Path, "is_symlink", autospec=True, side_effect=lambda n: n == source or orig_link(n)):
            blocked = quiet(modops_mcm.apply, self.mo2, self.profile, presets, snapshot_dir=snap)
        self.assertEqual(("OVERWRITE_DRIFT", True, False), (blocked["presets"]["Synth"]["outcome"], "link" in blocked["blockers"][0]["reason"], self.target.exists()))
        source.write_bytes(b"[General]\nbOn=9\n" + b"x" * (64 * 1024))
        oversized = quiet(modops_mcm.apply, self.mo2, self.profile, presets, snapshot_dir=snap)
        self.assertEqual(("OVERWRITE_DRIFT", True, False), (oversized["presets"]["Synth"]["outcome"], "64 KiB" in oversized["blockers"][0]["reason"], self.target.exists()))
        self.assertRaisesRegex(modops.ModopsError, "overwrite.*Synth.ini", modops.require_mcm_presets, oversized)
        orig_fail = b"[General]\nbOn=9\n[Current]\nsScene=unchanged\n"
        source.write_bytes(orig_fail)
        ctx2, snap2 = self._mcm_go_snapshot()
        nw = modops_mcm._write_atomic
        with mock.patch.object(modops_mcm, "_write_atomic", side_effect=lambda p, b: (_ for _ in ()).throw(OSError("synthetic disk full")) if Path(p) == self.target else nw(p, b)):
            rep_f = quiet(modops_mcm.apply, self.mo2, self.profile, presets, snapshot_dir=snap2)
        self.assertTrue((rep_f["presets"]["Synth"]["outcome"], source.read_bytes(), self.target.exists()) == ("OVERWRITE_DRIFT", orig_fail, False) and "synthetic disk full" in rep_f["blockers"][0]["reason"])
        with self.assertRaises(modops.ModopsError): modops.require_mcm_presets(rep_f)
        quiet(modops.restore_go_failure, ctx2, None, snap2)
        self.assertEqual(orig_fail, source.read_bytes())
        original = b"[General]\nbOn=9\nsCap=owner choice\n\n[Current]\nsScene=active scene\n[Diagnostics]\nsLoopStatus=running\n"
        source.write_bytes(original)
        untouched, unrelated, overlay_before = _w(self.mo2 / "overwrite" / "FilterStates.json", b'{"state":"keep"}'), _w(source.with_name("Other.ini"), b"[General]\nbOn=9\n"), b"[Overlay]\nsOverlay=existing\n"
        (self.folder / modops_mcm.RECEIPT).unlink(missing_ok=True)
        _w(self.target, overlay_before)
        ctx3, snap3 = self._mcm_go_snapshot()
        rep = quiet(modops_mcm.apply, self.mo2, self.profile, presets, snapshot_dir=snap3)
        item, text = rep["presets"]["Synth"], self.target.read_text(encoding="utf-8")
        self.assertEqual(("APPLIED", True, False, []), (item["outcome"], item["effective_verified"], source.exists(), rep["blockers"]))
        self.assertTrue(all(s in text for s in ("bOn=1", "sCap=owner choice", "sScene=active scene", "sLoopStatus=running", "sOverlay=existing")) and "General.sCap" in item["owner_kept"] and "Current.sScene" in item["owner_kept"])
        adopted = json.loads((self.folder / modops_mcm.RECEIPT).read_text())["presets"]["Synth"]["overwrite_adoption"]
        self.assertEqual((modops_mcm._sha256(original), original), (adopted["sha256"], Path(adopted["snapshot"]).read_bytes()))
        quiet(modops.restore_go_failure, ctx3, None, snap3)
        self.assertEqual((original, overlay_before, False, b'{"state":"keep"}', b"[General]\nbOn=9\n"), (source.read_bytes(), self.target.read_bytes(), (self.folder / modops_mcm.RECEIPT).exists(), untouched.read_bytes(), unrelated.read_bytes()))

class BundledFirstRunMcmSmoke(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="btps-first-run-")
        self.addCleanup(tmp.cleanup)
        self.mo2 = Path(tmp.name) / "MO2"
        self.profile = self.mo2 / "profiles" / "Main"
        _w(self.mo2 / "mods" / "BTPS" / "BetterThirdPersonSelection.esp", b"fixture")
        (self.mo2 / "mods" / modops_mcm.MOD_NAME).mkdir(parents=True)
        _w(self.profile / "modlist.txt", "+ModOps - MCM Presets\n+BTPS\n")
        self.target = self.mo2 / "mods" / modops_mcm.MOD_NAME / "MCM" / "Settings" / "BetterThirdPersonSelection.ini"
        self.presets = {"__policy__": {"required": ["BetterThirdPersonSelection"]}, "BetterThirdPersonSelection": {"General": {"bIsEnabledInThirdPerson": 1, "fMaxInteractionRange": 200.0}, "Debug": {"bDraw_RayTraces": 0}}}
    def test_bundled_schema_precedence_and_drift(self):
        res = quiet(modops_mcm.apply, self.mo2, self.profile, self.presets)
        item = res["presets"]["BetterThirdPersonSelection"]
        self.assertEqual(("APPLIED", True, "bundled:config/mcm-bundled-schemas.json#BetterThirdPersonSelection", []), (item["outcome"], item["effective_verified"], item["source"], res["blockers"]))
        self.assertTrue(b"bIsEnabledInThirdPerson=1" in self.target.read_bytes() and b"fMaxInteractionRange=200.0" in self.target.read_bytes())
        self.assertEqual("kept", quiet(modops_mcm.apply, self.mo2, self.profile, self.presets)["presets"]["BetterThirdPersonSelection"]["file"])
        _w(self.mo2 / "mods" / "BTPS" / "MCM" / "Config" / "BetterThirdPersonSelection" / "settings.ini", "[General]\nbIsEnabledInThirdPerson=1\nfMaxInteractionRange=200.0\n[Debug]\nbDraw_RayTraces=0\n")
        self.assertTrue(quiet(modops_mcm.apply, self.mo2, self.profile, self.presets)["presets"]["BetterThirdPersonSelection"]["source"].startswith("mods/BTPS/MCM/Config"))
        (self.mo2 / "mods" / "BTPS" / "MCM" / "Config" / "BetterThirdPersonSelection" / "settings.ini").unlink()
        self.target.unlink()
        (self.mo2 / "mods" / modops_mcm.MOD_NAME / modops_mcm.RECEIPT).unlink()
        (self.mo2 / "mods" / "BTPS" / "BetterThirdPersonSelection.esp").unlink()
        self.assertEqual(("NOT_APPLICABLE", False), (quiet(modops_mcm.apply, self.mo2, self.profile, self.presets)["presets"]["BetterThirdPersonSelection"]["outcome"], self.target.exists()))
        _w(self.mo2 / "mods" / "BTPS" / "BetterThirdPersonSelection.esp", b"fixture")
        self.presets["BetterThirdPersonSelection"]["General"]["bImaginaryPrompt"] = 1
        with self.assertRaisesRegex(modops_mcm.MCMPresetError, "schema drift"): quiet(modops_mcm.apply, self.mo2, self.profile, self.presets)
        self.assertFalse(self.target.exists())

class McmProfileOverlaySmoke(FakeMO2, unittest.TestCase):
    def test_write_profile_enables_mcm_overlay_with_high_priority(self):
        entry = self.entry("Source Mod", kind="local")
        self.catalog([entry])
        (self.mo2 / "mods" / entry["name"]).mkdir(parents=True)
        (self.mo2 / "mods" / modops_mcm.MOD_NAME).mkdir(parents=True)
        self.ctx.profile_dir.mkdir(parents=True)
        modops.write_profile(self.ctx, [entry])
        lines = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8-sig").splitlines()
        self.assertLess(lines.index("+" + modops_mcm.MOD_NAME), lines.index("+" + entry["name"]))

class VerifyAppliedSmoke(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="mcm-verify-")
        self.addCleanup(temp.cleanup)
        self.mo2 = Path(temp.name) / "MO2"
        self.profile = self.mo2 / "profiles" / "Main"
        (self.mo2 / "overwrite").mkdir(parents=True)
        _w(self.profile / "modlist.txt", "+Synth\n")
        self.defaults = _w(self.mo2 / "mods" / "Synth" / "MCM" / "Config" / "Synth" / "settings.ini", DEFAULTS)
        self.ctx, self.presets = SimpleNamespace(mo2=self.mo2, profile_dir=self.profile), {"Synth": {"General": {"bOn": 1}}}
        self.overlay, self.overwrite = self.mo2 / "mods" / modops_mcm.MOD_NAME / "MCM" / "Settings" / "Synth.ini", self.mo2 / "overwrite" / "MCM" / "Settings" / "Synth.ini"
    set_modlist = lambda self, *names: _w(self.profile / "modlist.txt", "".join(f"+{n}\n" for n in names))
    write_applied = lambda self, presets=None: (self.set_modlist(modops_mcm.MOD_NAME, "Synth"), quiet(modops_mcm.apply, self.mo2, self.profile, presets or self.presets))
    def test_verify_applied_and_coverage(self):
        self.set_modlist("Synth")
        r_miss = modops_mcm.verify_applied(self.ctx, self.presets)
        self.assertTrue(r_miss["status"] == "FAIL" and "no MCM/Settings/Synth.ini provider" in r_miss["differences"][0])
        self.write_applied()
        r_ok = modops_mcm.verify_applied(self.ctx, self.presets)
        self.assertEqual(("PASS", [], ["Synth"]), (r_ok["status"], r_ok["differences"], [c["preset"] for c in r_ok["checked"]]))
        _w(self.overlay, "[General]\nbOn=0\n")
        self.assertTrue((r_diff := modops_mcm.verify_applied(self.ctx, self.presets))["status"] == "FAIL" and "expected '1', got '0'" in r_diff["differences"][0])
        r_self_own = modops_mcm.verify_applied(self.ctx, dict(self.presets, __policy__={"intentional_owners": {"Synth": [modops_mcm.MOD_NAME]}}))
        self.assertEqual(("FAIL", []), (r_self_own["status"], r_self_own["intentional_owner"]))
        _w(self.overlay, "[General]\nsCap=abc\n")
        self.assertIn("missing key", modops_mcm.verify_applied(self.ctx, self.presets)["differences"][0])
        self.write_applied()
        r_unk = modops_mcm.verify_applied(self.ctx, {"Synth": {"General": {"bOn": 1, "bGone": 1}}})
        self.assertEqual(("FAIL", {"Synth": ["General.bGone (unknown key)"]}), (r_unk["status"], r_unk["skipped_keys"]))
        _w(self.overwrite, "[General]\nbOn=0\n")
        r_ov = modops_mcm.verify_applied(self.ctx, self.presets)
        self.assertTrue((r_ov["status"], r_ov["checked"][0]["provider"]) == ("FAIL", "overwrite") and "got '0'" in r_ov["differences"][0])
        self.overwrite.unlink()
        _w(self.mo2 / "mods" / "Owner" / "MCM" / "Settings" / "Synth.ini", "[General]\nbOn=0\n")
        self.set_modlist("Owner", "Synth")
        r_own = modops_mcm.verify_applied(self.ctx, dict(self.presets, __policy__={"intentional_owners": {"Synth": ["Owner"]}}))
        self.assertEqual(("PASS", ["Synth"]), (r_own["status"], [r["preset"] for r in r_own["intentional_owner"]]))
        r_na = modops_mcm.verify_applied(self.ctx, {"Other": {"General": {"bOn": 1}}})
        self.assertEqual((["Other"], "FAIL", ["no applicable preset to verify"]), (r_na["not_applicable"], r_na["status"], r_na["differences"]))
        self.assertIn("duplicate key", modops_mcm.verify_applied(self.ctx, {"Synth": {"General": {"bOn": 1, "BON": 1}}})["differences"][0])
        _w(self.defaults, "[General]\nbOn=0\nfScale=1.0\n")
        p_num = {"Synth": {"General": {"fScale": 1.5}}}
        self.write_applied(p_num)
        _w(self.overlay, "[General]\nfScale=1.500000\n")
        self.assertEqual("PASS", modops_mcm.verify_applied(self.ctx, p_num)["status"])
        _w(self.overlay, "[General]\nfScale=1.6\n")
        self.assertEqual("FAIL", modops_mcm.verify_applied(self.ctx, p_num)["status"])
        _w(self.defaults, "not an ini file\n")
        self.assertIn("defaults unreadable", modops_mcm.verify_applied(self.ctx, self.presets)["differences"][0])
        _w(self.defaults, DEFAULTS)

class RuntimeSettingsAuditSmoke(FakeMO2, unittest.TestCase):
    def _seed_stack(self, *, signed_crash="true", dyn_havok="true"):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.mo2 / "overwrite").mkdir(parents=True, exist_ok=True)
        _w(self.ctx.profile_dir / "modlist.txt", f"+{modops_mcm.MOD_NAME}\n+Engine\n+Display\n+Shaders\n+OAR_A\n+OAR_B\n+Precision\n")
        _w(self.ctx.profile_dir / "SkyrimPrefs.ini", "[Interface]\nbGeneralSubtitles=0\nbDialogueSubtitles=0\n")
        _w(self.ctx.profile_dir / "Skyrim.ini", "[General]\nuGridsToLoad=5\n")
        _w(self.mo2 / "mods" / "Engine" / "SKSE" / "Plugins" / "EngineFixes.toml", f"[Fixes]\nbAnimationLoadSignedCrash = {signed_crash}\n[Patches]\nbFormCaching = true\n[Debug]\nbDisableTBB = false\n[MemoryManager]\nbOverrideMemoryManager = true\n")
        _w(self.mo2 / "mods" / "Display" / "SKSE" / "Plugins" / "SSEDisplayTweaks.ini", f"[HAVOK]\nDynamicMaxTimeScaling={dyn_havok}\n[Render]\nFullscreen=false\n")
        _w(self.mo2 / "mods" / "Shaders" / "SKSE" / "Plugins" / "CommunityShaders" / "SettingsUser.json", json.dumps({
            "Advanced": {"Compiler Threads": 2},
            "Menu": {"FirstTimeSetupCompleted": False},
            "Image Based Lighting": {"EnableIBL": 0},
            "Extended Materials": {"EnableTerrain": 0},
            "Screen Space Shadows": {"SampleCount": 1},
            "Disable at Boot": {"Effects11": False},
            "Upscaling": {"frameGenerationMode": 0, "frameGenerationForceEnable": 0, "frameGenerationAllowInMenus": False, "frameLimitMode": 0, "reflexLowLatencyBoost": False, "reflexUseMarkersToOptimize": False, "reflexUseFPSLimit": False, "presetDLSS": 0, "sharpnessEnabledDLSS": False, "reflexLowLatencyMode": False, "upscaleMethod": 3, "qualityMode": 0},
        }, indent=1) + "\n")
        _w(self.mo2 / "mods" / "OAR_A" / "SKSE" / "Plugins" / "OpenAnimationReplacer.ini", "[General]\nuAnimationLimit = 32767\n[UI]\nbShowWelcomeBanner = true\n")
        _w(self.mo2 / "mods" / "OAR_B" / "SKSE" / "Plugins" / "OpenAnimationReplacer.ini", "[General]\nuAnimationLimit = 32767\n")
        _w(self.mo2 / "mods" / "Precision" / "MCM" / "Config" / "Precision" / "settings.ini", "[AttackCollisions]\nbAttackCollisionsEnabled=1\nbEnableJumpIframes=1\nbNoPlayerTeammateAttackCollision=1\n[Debug]\nbDebug=0\n[Trails]\nbDisplayTrails=1\n[Hitstop]\nbEnableHitstop=1\nbApplyHitstopToTarget=1\n[Recoil]\nbRecoilPlayer=1\nbRecoilNPC=1\nbRecoilPowerAttack=1\n")
        (self.mo2 / "mods" / modops_mcm.MOD_NAME).mkdir(parents=True, exist_ok=True)
        quiet(modops_mcm.apply, self.mo2, self.ctx.profile_dir, json.loads((modops_mcm.PRESETS_FILE).read_text(encoding="utf-8")))
    def test_runtime_settings_tune_zero_conflict_oar_gate_and_audit(self):
        import modops_stability as st
        self._seed_stack(signed_crash="true", dyn_havok="true")
        hw = {"width": 1920, "height": 1080, "refresh_hz": 120, "vrr": True, "gpu": "NVIDIA RTX 4090"}
        st.tune(self.ctx, hardware=hw)
        dry = quiet(modops_mcm.apply_runtime_settings, self.ctx, dry_run=True, cpu_cores=16, ram_gb=64)
        self.assertEqual(("DRY_RUN", 12, False), (dry["status"], dry["hardware"]["compiler_threads"], (self.ctx.profile_dir / modops_mcm.AUDIT_FILE).exists()))
        rep = quiet(modops_mcm.apply_runtime_settings, self.ctx, cpu_cores=10, ram_gb=12)
        self.assertEqual(("APPLIED", 6, True, False), (rep["status"], rep["hardware"]["compiler_threads"], rep["ini"]["havok_dynamic_scaling"], rep["ini"]["static_fmaxtime_written"]))
        self.assertEqual("PASS", modops_mcm.verify_runtime_settings(self.ctx, cpu_cores=10, ram_gb=12)["status"])
        oar = st._tune_values((self.mo2 / "mods" / "OAR_A" / "SKSE" / "Plugins" / "OpenAnimationReplacer.ini").read_text(encoding="utf-8"))
        self.assertEqual((["false"], ["1"], ["65534"], ["true"]), tuple(oar.get(k) for k in (("filtering", "bfilteroutduplicateanimations"), ("general", "uparsingworkercount"), ("general", "uanimationlimit"), ("experimental", "bincreaseanimationlimit"))))
        self.assertEqual(["true"], oar.get(("experimental", "bdisablepreloading")))
        self.assertEqual("PASS", st.readback(self.ctx, hardware=hw)["status"])
        self.assertNotIn("fmaxtime", (self.ctx.profile_dir / "Skyrim.ini").read_text(encoding="utf-8").lower())
        self.assertEqual(25, rep["classic_papyrus_mcms"]["total"])
        self.assertEqual({"GLOB", "JSON", "MCM Recorder"}, set(rep["classic_papyrus_mcms"]["buckets"]))
        self.assertTrue(any("duplicate OpenAnimationReplacer.ini" in w for w in rep["warnings"]))
        self.assertTrue((self.ctx.profile_dir / modops_mcm.AUDIT_FILE).is_file())
        self.assertIsNotNone(rep["snapshot"])
    def test_bos4_migration_refuses_links_and_a_file_in_place_of_the_folder(self):
        self._seed_stack()
        root, run, real = self.mo2 / "mods/Swaps", lambda: quiet(modops_mcm.apply_runtime_settings, self.ctx, cpu_cores=10, ram_gb=12), Path.is_symlink
        src, dest, prof = root / "a_SWAP.ini", root / "BaseObjectSwapper", self.ctx.profile_dir / "modlist.txt"
        for path, body in ((prof, prof.read_text(encoding="utf-8") + "+Swaps\n+BOS\n"), (self.mo2 / "mods/BOS/SKSE/Plugins/po3_BaseObjectSwapper.dll", "dll"), (src, "rule")): _w(path, body)
        for bad in (src, dest):
            with self.subTest(link=bad.name), mock.patch.object(Path, "is_symlink", lambda p: p == bad or real(p)), self.assertRaisesRegex(modops_mcm.MCMPresetError, "refusing linked BOS"): run()
            self.assertEqual(("rule", False), (src.read_text(), dest.exists()))
        _w(dest, "file")
        with self.assertRaisesRegex(modops_mcm.MCMPresetError, "not a directory"): run()
        self.assertEqual(("rule", "file"), (src.read_text(), dest.read_text()))
        dest.unlink()
        self.assertEqual(("APPLIED", False, "rule"), (run()["bos_swap_configs"]["status"], src.exists(), (dest / "a_SWAP.ini").read_text()))
    def test_bos4_root_swap_ini_migration_is_snapshot_backed(self):
        self._seed_stack()
        mods, run = self.mo2 / "mods", lambda **kw: quiet(modops_mcm.apply_runtime_settings, self.ctx, cpu_cores=10, ram_gb=12, **kw)
        verify, sw, bd = lambda: modops_mcm.verify_runtime_settings(self.ctx, cpu_cores=10, ram_gb=12), mods / "Swaps", mods / "Swaps/BaseObjectSwapper"
        _w(self.ctx.profile_dir / "modlist.txt", (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8") + "+Swaps\n")
        for rel, body in (("a_SWAP.ini", "ruleA"), ("b_SWAP.ini", "same"), ("BaseObjectSwapper/b_SWAP.ini", "same"), ("c_SWAP.ini", "rootC"), ("BaseObjectSwapper/c_SWAP.ini", "subC"), ("c__root_SWAP.ini", "rootC2")): _w(sw / rel, body)
        _w(ov := self.mo2 / "overwrite" / "ov_SWAP.ini", "ovRule")
        roots = lambda: sorted(p.name for p in sw.glob("*_SWAP.ini"))
        self.assertEqual(("NOT_APPLICABLE", 4), (verify()["bos_swap_configs"]["status"], len(roots())))
        _w(self.ctx.profile_dir / "modlist.txt", (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8") + "+BOS\n")
        _w(mods / "BOS/SKSE/Plugins/po3_BaseObjectSwapper.dll", "dll")
        self.assertEqual(("FAIL", 5, 1), ((v := verify())["status"], sum("BaseObjectSwapper/" in d for d in v["differences"]), sum(str(ov) in d for d in v["differences"])))
        self.assertEqual(("WOULD_WRITE", 4), (run(dry_run=True)["bos_swap_configs"]["status"], len(roots())))
        rep = run()
        self.assertEqual(("APPLIED", 5, [], False, b"ovRule"), (rep["bos_swap_configs"]["status"], rep["bos_swap_configs"]["migrated_count"], roots(), ov.exists(), (ov.parent / "BaseObjectSwapper/ov_SWAP.ini").read_bytes()))
        self.assertEqual({"a_SWAP.ini": b"ruleA", "b_SWAP.ini": b"same", "c_SWAP.ini": b"subC", "c__root_SWAP.ini": b"rootC2", "c__root1_SWAP.ini": b"rootC"}, {p.name: p.read_bytes() for p in bd.iterdir()})
        self.assertEqual(("PASS", []), ((v := verify())["status"], v["differences"]))
        quiet(modops.restore, Path(rep["snapshot"]))
        self.assertEqual((["a_SWAP.ini", "b_SWAP.ini", "c_SWAP.ini", "c__root_SWAP.ini"], ["b_SWAP.ini", "c_SWAP.ini"], b"ovRule", False), (roots(), sorted(p.name for p in bd.iterdir()), ov.read_bytes(), (ov.parent / "BaseObjectSwapper/ov_SWAP.ini").exists()))
    def _settled(self, extra):
        self._seed_stack()
        quiet(modops_mcm.apply_runtime_settings, self.ctx, cpu_cores=10, ram_gb=12)
        _w(self.ctx.profile_dir / "modlist.txt", (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8") + extra)
        return self.mo2 / "mods", lambda: quiet(modops_mcm.apply_runtime_settings, self.ctx, cpu_cores=10, ram_gb=12), lambda: modops_mcm.verify_runtime_settings(self.ctx, cpu_cores=10, ram_gb=12)
    def test_fsmp_wind_off_overlay_beats_clobbering_mod_and_restores(self):
        mods, run, verify = self._settled("+Helmet Toggle 2 - SMP Hair Fix\n+Faster HDT-SMP\n")
        rel, hot = "SKSE/Plugins/hdtSkinnedMeshConfigs/configs.json", {"wind": {"enabled": True, "windStrength": 2.0}, "smp": {"maximumActiveSkeletons": 5}}
        _w(mods / "Faster HDT-SMP" / rel, json.dumps({**hot, "solver": {"numIterations": 8}}))
        clob, ow = _w(mods / "Helmet Toggle 2 - SMP Hair Fix" / rel, json.dumps(hot)), _w(self.mo2 / "overwrite" / rel, json.dumps({"wind": {"enabled": True}}))
        self.assertEqual(("PASS", "NOT_APPLICABLE"), ((v := verify())["status"], v["fsmp"]["status"]))
        _w(mods / "Faster HDT-SMP/SKSE/Plugins/hdtsmp64.dll", "dll")
        self.assertEqual(("FAIL", "DRIFT", 2), ((v := verify())["status"], v["fsmp"]["status"], sum("FSMP wind off" in d for d in v["differences"])))
        before, rep = {p: p.read_bytes() for p in (clob, ow)}, run()
        ov = mods / modops_mcm.MOD_NAME / rel
        cfg, owc = (json.loads(p.read_text(encoding="utf-8")) for p in (ov, ow))
        self.assertEqual(("APPLIED", "Faster HDT-SMP", False, 0.0, 20, 8, True, True), (rep["fsmp"]["status"], rep["fsmp"]["base_owner"], cfg["wind"]["enabled"], cfg["wind"]["windStrength"], cfg["smp"]["maximumActiveSkeletons"], cfg["solver"]["numIterations"], cfg["smp"]["autoAdjustMaxSkeletons"], cfg["smp"]["disable1stPersonViewPhysics"]))
        self.assertEqual((False, 0.0, 20, before[clob]), (owc["wind"]["enabled"], owc["wind"]["windStrength"], owc["smp"]["maximumActiveSkeletons"], clob.read_bytes()))
        self.assertEqual(("PASS", [], "OK"), ((v := verify())["status"], v["differences"], v["fsmp"]["status"]))
        quiet(modops.restore, Path(rep["snapshot"]))
        self.assertEqual((False, before), (ov.exists(), {p: p.read_bytes() for p in (clob, ow)}))
    def test_runtime_file_resolver_root_swap_target_moves_with_ini(self):
        mods, run, verify = self._settled("+Lightened\n+BOS\n")
        _w(mods / "BOS/SKSE/Plugins/po3_BaseObjectSwapper.dll", "dll")
        rj = _w(mods / "Lightened/RuntimeFileResolver/LightenedSkyrimUSSEP.json", json.dumps({"source": "a.ini", "target": "Data\\Lightened_Skyrim_SWAP.ini"}))
        lj = _w(mods / "Lightened/RuntimeFileResolver/list.json", json.dumps([{"target": "x_SWAP.ini"}, {"target": "BaseObjectSwapper\\y_SWAP.ini"}]))
        ini, bad = _w(self.mo2 / "overwrite/Lightened_Skyrim_SWAP.ini", "rule"), _w(mods / "Lightened/RuntimeFileResolver/bad.json", "{")
        before, rep = {p: p.read_bytes() for p in (rj, lj, ini, bad)}, run()
        self.assertEqual(("APPLIED", 3, "Data\\BaseObjectSwapper\\Lightened_Skyrim_SWAP.ini", ["BaseObjectSwapper\\x_SWAP.ini", "BaseObjectSwapper\\y_SWAP.ini"]), (rep["bos_swap_configs"]["status"], rep["bos_swap_configs"]["migrated_count"], json.loads(rj.read_text(encoding="utf-8"))["target"], [d["target"] for d in json.loads(lj.read_text(encoding="utf-8"))]))
        self.assertEqual((False, b"rule", b"{"), (ini.exists(), (ini.parent / "BaseObjectSwapper" / ini.name).read_bytes(), bad.read_bytes()))
        self.assertEqual(("PASS", []), ((v := verify())["status"], v["differences"]))
        quiet(modops.restore, Path(rep["snapshot"]))
        self.assertEqual((before, False), ({p: p.read_bytes() for p in before}, (ini.parent / "BaseObjectSwapper" / ini.name).exists()))
    def test_controlmap_and_hotkey_inis_heal_once(self):
        self._seed_stack()
        mods, rel = self.mo2 / "mods", "Interface/Controls/PC/controlmap.txt"
        _w(self.ctx.profile_dir / "modlist.txt", (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8") + "+Kontrol\n+Hotkeys\n")
        row = lambda n, kb, pad, remap: f"Hotkey{n}\t{kb}\t\t0xff\t{pad}\t{remap}\t0\t0\t0x908\r\n"
        head, menu = "// Main Gameplay\r\nForward\t0x11\t0xff\t0xff\t1\t1\t0\t0x801\r\n", "\r\n// Favorites\r\n" + row(1, "0x02,0x4f", "0xff", 0)
        source = head + row(1, "0x02,0x4f", "0x0001", 0) + row(2, "0x50,0x03", "0x0100+0x0001", 1) + row(3, "0x04", "0xff", 1) + row(4, "0x05,0x1e", "0xff", 1) + menu
        healed = head + row(1, "0x02", "0x0001", 1) + row(2, "0x03", "0x0100+0x0001", 1) + row(3, "0x04", "0xff", 1) + row(4, "0x05,0x1e", "0xff", 1) + menu
        (mods / "Kontrol" / rel).parent.mkdir(parents=True)
        (mods / "Kontrol" / rel).write_bytes(source.encode())
        _w(mods / "Hotkeys/SKSE/Plugins/ExtendedHotkeySystem.ini", "[WHITELIST]\nsWhitelist=2,3,4,5,6,7,8,9,10,11\n[Other]\nKeep=1\n")
        _w(mods / "Hotkeys/SKSE/Plugins/wheeler/wheelBehavior.ini", "[Other]\nVerbose = true\n[MainWheel.Debug]\nVerbose = true\nLogInput = True\n")
        run = lambda **kw: quiet(modops_mcm.apply_runtime_settings, self.ctx, cpu_cores=10, ram_gb=12, **kw)
        verify = lambda: modops_mcm.verify_runtime_settings(self.ctx, cpu_cores=10, ram_gb=12)
        target = mods / modops_mcm.MOD_NAME / rel
        self.assertEqual(("FAIL", "WOULD_WRITE", False), (verify()["status"], run(dry_run=True)["controlmap"]["status"], target.exists()))
        rep = run()
        self.assertEqual(("APPLIED", "Kontrol", 2, healed, source), (rep["controlmap"]["status"], rep["controlmap"]["source_owner"], rep["controlmap"]["repaired_hotkeys"], target.read_bytes().decode(), (mods / "Kontrol" / rel).read_bytes().decode()))
        ehs, wheel = ((mods / "Hotkeys/SKSE/Plugins" / n).read_text(encoding="utf-8") for n in ("ExtendedHotkeySystem.ini", "wheeler/wheelBehavior.ini"))
        self.assertTrue("sWhitelist = 2,3,4,5,6,7,8,9,10,11,59,60,61,62\n[Other]\nKeep=1" in ehs and wheel == "[Other]\nVerbose = true\n[MainWheel.Debug]\nVerbose = false\nLogInput = false\n")
        self.assertEqual(("PASS", []), (verify()["status"], verify()["differences"]))
        self.assertEqual(([], "OK"), ((again := run())["written_files"], again["controlmap"]["status"]))
        clean = healed.replace("Forward\t0x11", "Forward\t0x12")  # the provider no longer needs a repair: the overlay copy follows it
        (mods / "Kontrol" / rel).write_bytes(clean.encode())
        self.assertEqual(([str(target)], "PASS", clean), (run()["written_files"], verify()["status"], target.read_bytes().decode()))
        target.unlink()
        self.assertEqual(("PASS", [], {}), (verify()["status"], run()["written_files"], modops_mcm._ehs_pairs({("whitelist", "swhitelist"): [""]})))
        (mods / "Kontrol" / rel).write_bytes(source.encode())
        run()
        self.assertTrue(target.is_file())
        (mods / "Kontrol" / rel).unlink()  # provider gone: the stale overlay is drift, removed on apply
        self.assertEqual(("FAIL", "DRIFT"), (verify()["status"], verify()["controlmap"]["status"]))
        run()
        self.assertEqual((False, "PASS"), (target.exists(), verify()["status"]))
    def test_completionist_profile_seed_heals_once(self):
        import modops_uiqa
        self._seed_stack()
        _w(self.ctx.profile_dir / "modlist.txt", (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8") + "+Comp\n")
        _w(self.mo2 / "mods/Comp/SKSE/Plugins/Completionist.ini", "[General]\n")
        target, seeded = self.mo2 / "mods" / modops_mcm.MOD_NAME / "SKSE/Plugins/CompletionistData/Profiles/CompConfig.json", lambda t: any(str(t) in d for d in modops_mcm.verify_runtime_settings(self.ctx, cpu_cores=10, ram_gb=12)["differences"])
        self.assertTrue(seeded(target))
        quiet(modops_mcm.apply_runtime_settings, self.ctx, cpu_cores=10, ram_gb=12)
        self.assertEqual(("#99FFFF", 1, False), ((d := json.loads(target.read_text(encoding="utf-8")))["StateShout_GotColourString"], d["!b_SearchHighlightQuest"], seeded(target)))
        self.assertIn("error_notification", modops_uiqa.question_parts("inventory")[1][2])
    def test_oar_blocked_when_signed_crash_false_and_thread_bounds(self):
        self._seed_stack(signed_crash="false", dyn_havok="true")
        oar_ini = self.mo2 / "mods" / "OAR_A" / "SKSE" / "Plugins" / "OpenAnimationReplacer.ini"
        before = oar_ini.read_bytes()
        rep = quiet(modops_mcm.apply_runtime_settings, self.ctx, cpu_cores=2, ram_gb=4)
        self.assertEqual(("APPLIED_WITH_BLOCKS", "BLOCKED", 2), (rep["status"], rep["oar"]["status"], rep["hardware"]["compiler_threads"]))
        self.assertIn("bAnimationLoadSignedCrash", rep["oar"]["blocked_reason"])
        self.assertEqual(before, oar_ini.read_bytes())
        self.assertEqual("PASS", modops_mcm.verify_runtime_settings(self.ctx, cpu_cores=2, ram_gb=4)["status"])
        self.assertEqual(5, modops_mcm._probe_hw(self.ctx, 16, 10, {"min_threads": 2, "max_threads": 12})["compiler_threads"])
    def test_mcm_presets_expanded_coverage_and_overwrite_shadow(self):
        presets = json.loads(modops_mcm.PRESETS_FILE.read_text(encoding="utf-8"))
        self.assertEqual(set(), set(presets["__policy__"]["defaults_ok"]))
        for pid in ("AMatterOfTime", "Atlas Map Markers", "Azurite Weathers - MCM", "FloatingSubtitles", "Missives", "PotionDrinkingGrantsAlchemyXP", "SkyUI_SE", "CompassNavigationOverhaul"):
            self.assertIn(pid, presets)
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        _w(self.ctx.profile_dir / "modlist.txt", f"+{modops_mcm.MOD_NAME}\n+Source\n")
        _w(self.mo2 / "mods" / "Source" / "MCM" / "Config" / "FloatingSubtitles" / "settings.ini", "[Settings]\nbGeneralSubtitles=1\nbDialogueSubtitles=0\nbUseBTPSWidgetPosition=1\nbUseTrueHUDWidgetPosition=1\nbRequireLineOfSight=1\n")
        _w(self.mo2 / "overwrite" / "MCM" / "Settings" / "FloatingSubtitles.ini", "[Settings]\nbDialogueSubtitles=0\n")
        rep = quiet(modops_mcm.apply, self.mo2, self.ctx.profile_dir, presets)
        self.assertEqual([{"preset": "FloatingSubtitles", "path": str(self.mo2 / "overwrite" / "MCM" / "Settings" / "FloatingSubtitles.ini"), "required": False}], rep["overwrite_shadows"])
