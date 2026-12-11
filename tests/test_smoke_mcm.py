"""Synthetic MO2 tree for the MCM preset applier. Never touches a real installation."""
import contextlib, io, json, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, modops
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops_mcm

DEFAULTS = "[General]\nbOn=0\nsCap=abc\n\n[Debug]\nbDraw=0\n"
quiet = lambda fn, *a, **kw: (ctx := io.StringIO(), None)[1]
def quiet(fn, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)

def _w(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data) if isinstance(data, bytes) else path.write_text(data, encoding="utf-8", newline="\n")
    return path

class McmPresetSmoke(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="mcm-smoke-")
        self.addCleanup(temp.cleanup)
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
        for d in (ctx.backup, ctx.ini, ctx.game):
            d.mkdir(parents=True, exist_ok=True)
        return ctx, modops.snapshot(ctx, mods=[modops_mcm.MOD_NAME])

    def test_core_apply_idempotence_owner_edits_and_dry_run(self):
        dry = quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 1}), dry_run=True)
        self.assertEqual(("would-write", False), (dry["presets"]["Synth"]["file"], self.folder.exists()))
        rep = quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 1, "bMissing": 1}))
        text = self.target.read_text(encoding="utf-8")
        self.assertEqual(("written", [{"key": "General.bMissing", "reason": "unknown key"}]), (rep["presets"]["Synth"]["file"], rep["presets"]["Synth"]["skipped_keys"]))
        self.assertTrue("[General]" in text and "bOn=1" in text and "sCap" not in text and "bMissing" not in text and modops_mcm.SCHEMA in (self.folder / modops_mcm.RECEIPT).read_text(encoding="utf-8"))
        first = self.target.read_bytes()
        rep2 = quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 1}))
        self.assertEqual(("kept", "unchanged", first), (rep2["presets"]["Synth"]["file"], rep2["receipt"], self.target.read_bytes()))
        rep3 = quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 3}))
        self.assertEqual(([], True), (rep3["presets"]["Synth"]["owner_kept"], "bOn=3" in self.target.read_text(encoding="utf-8")))
        rpath = self.folder / modops_mcm.RECEIPT
        rdata = json.loads(rpath.read_text(encoding="utf-8"))
        for entry in rdata["presets"].values():
            entry.pop("written", None)
        _w(rpath, json.dumps(rdata))
        quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 2}))
        self.assertIn("bOn=2", self.target.read_text(encoding="utf-8"))
        quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 1, "sCap": "x"}))
        _w(self.target, self.target.read_text(encoding="utf-8").replace("bOn=1", "bOn=9"))
        rep_keep = quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 2, "sCap": "y"}))
        t_keep = self.target.read_text(encoding="utf-8")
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
        with self.assertRaisesRegex(modops.ModopsError, "Synth.*overwrite.*Synth.ini"):
            modops.require_mcm_presets(rep_drift)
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
        ui_owner = "Nordic UI - TrueHUD Patch Style 2 1.2"
        ui_path = _w(self.mo2 / "mods" / ui_owner / "MCM" / "Settings" / "Synth.ini", "[General]\nbOn=7\n")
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
        with self.assertRaisesRegex(modops.ModopsError, "Synth.*expected"):
            modops.require_mcm_presets(mismatch)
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
        with self.assertRaisesRegex(modops.ModopsError, "overwrite.*Synth.ini"):
            modops.require_mcm_presets(oversized)
        orig_fail = b"[General]\nbOn=9\n[Current]\nsScene=unchanged\n"
        source.write_bytes(orig_fail)
        ctx2, snap2 = self._mcm_go_snapshot()
        nw = modops_mcm._write_atomic
        with mock.patch.object(modops_mcm, "_write_atomic", side_effect=lambda p, b: (_ for _ in ()).throw(OSError("synthetic disk full")) if Path(p) == self.target else nw(p, b)):
            rep_f = quiet(modops_mcm.apply, self.mo2, self.profile, presets, snapshot_dir=snap2)
        self.assertTrue((rep_f["presets"]["Synth"]["outcome"], source.read_bytes(), self.target.exists()) == ("OVERWRITE_DRIFT", orig_fail, False) and "synthetic disk full" in rep_f["blockers"][0]["reason"])
        with self.assertRaises(modops.ModopsError):
            modops.require_mcm_presets(rep_f)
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
        with self.assertRaisesRegex(modops_mcm.MCMPresetError, "schema drift"):
            quiet(modops_mcm.apply, self.mo2, self.profile, self.presets)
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
        for pid in ("Other", "Third"):
            _w(self.mo2 / "mods" / "Other" / "MCM" / "Config" / pid / "settings.ini", DEFAULTS)
        self.set_modlist("Other", "Synth")
        cov = modops_mcm.mcm_coverage(self.ctx, {"Synth": {"General": {"bOn": 1}}, "__policy__": {"defaults_ok": {"Other": "author defaults kept"}}})
        self.assertEqual((2, [{"mod": "Other", "mcm_id": "Other", "reason": "author defaults kept"}], [{"mod": "Other", "mcm_id": "Third"}]), (cov["mods_with_mcm"], cov["without_preset_ok"], cov["without_preset_unreviewed"]))
        cov2 = modops_mcm.mcm_coverage(self.ctx, {"Synth": {"General": {"bOn": 1}}, "__policy__": {}})
        self.assertEqual(([], [{"mod": "Other", "mcm_id": "Other"}, {"mod": "Other", "mcm_id": "Third"}]), (cov2["without_preset_ok"], cov2["without_preset_unreviewed"]))
        _w(self.mo2 / "mods" / "Bad" / "MCM" / "Config", "not a folder")
        self.set_modlist("Bad", "Synth")
        self.assertEqual({"mods_with_mcm": 1, "without_preset_ok": [], "without_preset_unreviewed": []}, modops_mcm.mcm_coverage(self.ctx, self.presets))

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
            "Upscaling": {"frameGenerationMode": 0, "frameGenerationForceEnable": 0, "frameGenerationAllowInMenus": False, "frameLimitMode": 0, "reflexLowLatencyBoost": False, "reflexUseFPSLimit": False, "presetDLSS": 0, "sharpnessEnabledDLSS": False, "reflexLowLatencyMode": False, "upscaleMethod": 3, "qualityMode": 0},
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
        self.assertEqual("PASS", st.readback(self.ctx, hardware=hw)["status"])
        self.assertNotIn("fmaxtime", (self.ctx.profile_dir / "Skyrim.ini").read_text(encoding="utf-8").lower())
        self.assertEqual(25, rep["classic_papyrus_mcms"]["total"])
        self.assertEqual({"GLOB", "JSON", "MCM Recorder"}, set(rep["classic_papyrus_mcms"]["buckets"]))
        self.assertTrue(any("duplicate OpenAnimationReplacer.ini" in w for w in rep["warnings"]))
        self.assertTrue((self.ctx.profile_dir / modops_mcm.AUDIT_FILE).is_file())
        self.assertIsNotNone(rep["snapshot"])

    def test_oar_blocked_when_signed_crash_false_and_thread_bounds(self):
        self._seed_stack(signed_crash="false", dyn_havok="true")
        rep = quiet(modops_mcm.apply_runtime_settings, self.ctx, cpu_cores=2, ram_gb=4)
        self.assertEqual(("APPLIED_WITH_BLOCKS", "BLOCKED", 2), (rep["status"], rep["oar"]["status"], rep["hardware"]["compiler_threads"]))
        self.assertIn("bAnimationLoadSignedCrash", rep["oar"]["blocked_reason"])
        self.assertIn("uAnimationLimit = 32767", (self.mo2 / "mods" / "OAR_A" / "SKSE" / "Plugins" / "OpenAnimationReplacer.ini").read_text(encoding="utf-8"))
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

if __name__ == "__main__":
    unittest.main()
