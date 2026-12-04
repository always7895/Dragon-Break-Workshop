"""Fast precision contract tests for required core mods, in-game-only settings, MCM presets, and translate caches."""
from __future__ import annotations

import hashlib
import importlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from fixture import FakeMO2, ROOT
import modops_first_run as first_run
import modops_mcm as mcm
import modops_owner_terms as owner_terms
import modops_translate as tr
import run_parallel as run_par


def _read_cfg(name: str) -> dict:
    return json.loads((ROOT / "config" / name).read_text(encoding="utf-8"))


class RequiredCoreModsPrecisionTests(unittest.TestCase):
    """Exact catalog, root vs MO2 split, SHA-256 pin, and grass/QA contracts."""

    def test_stability_baseline_root_and_mod_entries(self):
        catalog = _read_cfg("modlist-catalog.json")
        baseline = catalog["stability_baseline"]
        expected = (
            "SKSE64",
            "Address Library for SKSE Plugins",
            "SSE Engine Fixes 7.0.21",
            "SSE Engine Fixes Part 2",
            "Crash Logger 1.27.0",
            "SSE Display Tweaks 0.5.25",
            "powerofthree's Tweaks 1.17.1 1.7.99+",
            "Papyrus Tweaks NG 4.2.1",
            "Actor Limit Fix Anniversary 9",
            "No Grass In Objects NG 2.0.3",
            "Grass Cache Helper NG 1.0.3",
            "Bug Fixes SSE 10",
        )
        self.assertEqual(list(expected), [item["name"] for item in baseline])
        self.assertEqual(
            {"SKSE64", "SSE Engine Fixes Part 2"},
            {item["name"] for item in baseline if item.get("install_kind") == "root"},
        )
        mod_baseline = {item["name"] for item in baseline if item.get("install_kind") == "mod"}
        self.assertEqual(set(expected) - {"SKSE64", "SSE Engine Fixes Part 2"}, mod_baseline)
        entries = {entry["name"]: entry for entry in catalog["entries"]}
        for name in mod_baseline:
            self.assertIn(name, entries)
            self.assertTrue(entries[name].get("enabled", True), name)

    def test_pinned_native_qa_first_run_and_grass_generator(self):
        catalog = _read_cfg("modlist-catalog.json")
        qa = catalog["qa_tools"]["modops_qa_coc"]
        self.assertEqual(qa["source_sha256"], hashlib.sha256((ROOT / qa["source"]).read_bytes()).hexdigest())
        self.assertEqual(qa["dll_sha256"], hashlib.sha256((ROOT / qa["dll"]).read_bytes()).hexdigest())

        policy = first_run.verify_pin()
        self.assertTrue(policy["normal_go_play"] and policy["runtime"] == "1.7.104")

        grass = catalog["grass_generator"]
        self.assertEqual("Grass Cache", grass["output_mod"])
        for digest_key in ("sha256", "exe_sha256"):
            digest = grass[digest_key]
            self.assertEqual(64, len(digest))
            int(digest, 16)

        with tempfile.TemporaryDirectory(prefix="tamper-fr-") as td:
            tampered = Path(td) / "ModOpsFirstRun.dll"
            raw = first_run.DLL.read_bytes()
            tampered.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
            with mock.patch.object(first_run, "DLL", tampered), self.assertRaises(first_run.FirstRunError):
                first_run.verify_pin()

    def test_ast_discovery_matches_unittest_loader_parity(self):
        td = ROOT / "tests"
        def _walk(suite):
            for item in suite:
                if isinstance(item, unittest.TestSuite):
                    yield from _walk(item)
                else:
                    yield item.id()
        for path in sorted(td.glob("test_*.py")):
            mod_name = path.stem
            if mod_name == "test_precision_required_settings":
                continue
            shards = run_par._discover_module_targets(td, mod_name, "")
            if shards == [[mod_name]]:
                continue
            flat = [tid for shard in shards for tid in shard]
            expected = list(_walk(unittest.defaultTestLoader.loadTestsFromModule(importlib.import_module(mod_name))))
            self.assertEqual((len(expected), set(expected)), (len(flat), set(flat)), mod_name)


class InGameOnlySettingsPrecisionTests(unittest.TestCase):
    """Config precision checks for C1 presets, Survival first-run, MCM policy, and hotkeys."""

    def test_c1_presets_and_first_run_survival_contract(self):
        c1 = _read_cfg("c1-presets.json")
        presets = c1["presets"]
        self.assertEqual(["ultra", "high", "medium", "low"], [p["name"] for p in presets])
        res_vals = [p["ini"]["SkyrimPrefs.ini"]["Display"]["iShadowMapResolution"] for p in presets]
        dist_vals = [p["ini"]["SkyrimPrefs.ini"]["Display"]["fShadowDistance"] for p in presets]
        lod_vals = [p["ini"]["SkyrimPrefs.ini"]["LOD"]["fLODFadeOutMultObjects"] for p in presets]
        upscale_modes = [p["cs"]["Upscaling"]["qualityMode"] for p in presets]
        self.assertTrue(all(a >= b for a, b in zip(res_vals, res_vals[1:])))
        self.assertTrue(all(a >= b for a, b in zip(dist_vals, dist_vals[1:])))
        self.assertTrue(all(a >= b for a, b in zip(lod_vals, lod_vals[1:])))
        self.assertTrue(all(a <= b for a, b in zip(upscale_modes, upscale_modes[1:])))
        required_cs = {"Screen Space GI", "Screen Space Shadows", "Extended Materials", "Upscaling"}
        for preset in presets:
            self.assertTrue(required_cs <= set(preset["cs"]), preset["name"])

        frp = _read_cfg("first-run-policy.json")
        self.assertEqual("modops.first-run-policy.v1", frp["schema"])
        self.assertIs(True, frp["normal_go_play"])
        surv = frp["survival"]
        self.assertEqual(
            ("ccQDRSSE001-SurvivalMode.esl", "0x8DF", "0x826", "0x828"),
            (surv["plugin"], surv["prompted_form"], surv["enabled_form"], surv["toggle_form"]),
        )

    def test_mcm_policy_and_hotkey_disjoint_uniqueness(self):
        presets = _read_cfg("mcm-presets.json")
        mcm._validate(presets)
        policy = presets["__policy__"]
        known = set(presets) - {"__policy__"}
        self.assertTrue(set(policy["required"]) <= known)
        self.assertTrue(set(policy["intentional_owners"]) <= known)
        self.assertEqual(set(), set(policy["defaults_ok"]) & known)
        self.assertIn("BetterThirdPersonSelection", policy["required"])
        self.assertEqual(-1, presets["fth_ItJustWorks"]["Control"]["iHotkey"])

        hk = _read_cfg("hotkey-defaults.json")
        self.assertEqual("modops.hotkey-defaults.v1", hk["schema"])
        diks = [presets[row["preset"]][row["section"]][row["key"]] for row in hk["assignments"]]
        self.assertTrue(all(isinstance(d, int) and not isinstance(d, bool) and d > 0 for d in diks))
        self.assertEqual(len(diks), len(set(diks)))
        reserved = {int(k) for k in hk["vanilla_controls"]} | {item["dik"] for item in hk["mod_keys"]}
        self.assertEqual(set(), set(diks) & reserved)


class ModSettingsAndCachePrecisionTests(FakeMO2, unittest.TestCase):
    """Behavioral precision tests for MCM ownership/adoption/coverage and translate cache keys."""

    def _write_ini(self, rel_root: Path, rel_path: str, text: str):
        target = rel_root / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")

    def test_mcm_apply_verify_intentional_owner_adoption_and_coverage(self):
        mods = self.mo2 / "mods"
        (mods / mcm.MOD_NAME).mkdir(parents=True, exist_ok=True)
        self._write_ini(
            mods / "Precision",
            "MCM/Config/Precision/settings.ini",
            "[AttackCollisions]\nbAttackCollisionsEnabled=0\nbEnableJumpIframes=0\n",
        )
        owner_mod = "Nordic UI - TrueHUD Patch Style 2 1.2"
        self._write_ini(mods / owner_mod, "MCM/Config/TrueHUD/settings.ini", "[General]\nbEnableBossBars=0\n")
        self._write_ini(mods / owner_mod, "MCM/Settings/TrueHUD.ini", "[General]\nbEnableBossBars=1\n")
        self._write_ini(mods / "SkyUI_SE", "MCM/Config/SkyUI_SE/settings.ini", "[General]\nbEnable=1\n")
        self._write_ini(mods / "UnreviewedMod", "MCM/Config/UnreviewedMod/settings.ini", "[Main]\niVal=1\n")

        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text(
            f"+{mcm.MOD_NAME}\n+{owner_mod}\n+Precision\n+SkyUI_SE\n+UnreviewedMod\n",
            encoding="utf-8",
            newline="\n",
        )
        subset = {
            "Precision": {"AttackCollisions": {"bAttackCollisionsEnabled": 1, "bEnableJumpIframes": 1}},
            "TrueHUD": {"General": {"bEnableBossBars": 1}},
            "__policy__": {
                "required": ["Precision"],
                "intentional_owners": {"TrueHUD": [owner_mod]},
                "defaults_ok": {"SkyUI_SE": "author defaults kept"},
            },
        }
        rep = mcm.apply(self.mo2, self.ctx.profile_dir, subset)
        self.assertEqual([], rep["blockers"])
        self.assertEqual(("APPLIED", True), (rep["presets"]["Precision"]["outcome"], rep["presets"]["Precision"]["effective_verified"]))
        self.assertEqual("INTENTIONAL_OWNER", rep["presets"]["TrueHUD"]["outcome"])
        self.assertEqual("PASS", mcm.verify_applied(self.ctx, subset)["status"])

        overlay_ini = mods / mcm.MOD_NAME / "MCM" / "Settings" / "Precision.ini"
        overlay_ini.write_text("[AttackCollisions]\nbAttackCollisionsEnabled=0\nbEnableJumpIframes=1\n", encoding="utf-8")
        fail_ver = mcm.verify_applied(self.ctx, subset)
        self.assertEqual("FAIL", fail_ver["status"])
        self.assertTrue(any("Precision" in msg for msg in fail_ver["differences"]))

        overlay_ini.unlink()
        ow_file = self.mo2 / "overwrite" / "MCM" / "Settings" / "Precision.ini"
        ow_orig = b"[AttackCollisions]\nbAttackCollisionsEnabled=0\nbCustomExtra=9\n"
        ow_file.parent.mkdir(parents=True, exist_ok=True)
        ow_file.write_bytes(ow_orig)
        snap = self.base / "snap"
        snap.mkdir(parents=True, exist_ok=True)
        (snap / "manifest.json").write_text("{}\n", encoding="utf-8")
        adopted = mcm.apply(self.mo2, self.ctx.profile_dir, subset, snapshot_dir=snap)
        self.assertEqual([], adopted["blockers"])
        self.assertIn("bCustomExtra", adopted["presets"]["Precision"]["owner_kept"][0])
        self.assertFalse(ow_file.exists())
        self.assertEqual("PASS", mcm.verify_applied(self.ctx, subset)["status"])

        restored = mcm.restore_overwrite_adoptions(snap, self.mo2)
        self.assertEqual([str(ow_file)], restored)
        self.assertEqual(ow_orig, ow_file.read_bytes())

        cov = mcm.mcm_coverage(self.ctx, subset)
        self.assertEqual([{"mod": "SkyUI_SE", "mcm_id": "SkyUI_SE", "reason": "author defaults kept"}], cov["without_preset_ok"])
        self.assertEqual([{"mod": "UnreviewedMod", "mcm_id": "UnreviewedMod"}], cov["without_preset_unreviewed"])

    def test_translate_cached_dict_and_usable_fill_cache_invalidation(self):
        dict_path = self.base / "dict.json"
        dict_path.write_text(json.dumps({"entries": {"Iron Sword": "鐵劍", "Oak Shield": "橡木盾"}}), encoding="utf-8")
        saved_cache = dict(tr._USABLE_FILL_CACHE)
        self.addCleanup(lambda: (tr._USABLE_FILL_CACHE.clear(), tr._USABLE_FILL_CACHE.update(saved_cache)))

        d1 = tr.load_dictionary(dict_path)
        self.assertIsInstance(d1, tr._CachedDict)
        self.assertIsNotNone(d1._cache_token)
        kept = tr.merge_dictionary(d1, {})
        self.assertEqual(d1._cache_token, kept._cache_token)
        merged = tr.merge_dictionary(d1, {"Dagger": "匕首"})
        self.assertNotIsInstance(merged, tr._CachedDict)
        d1["Temp"] = "暫時"
        self.assertIsNone(d1._cache_token)

        d2 = tr.load_dictionary(dict_path)
        sc_empty = SimpleNamespace(gaps=[], refill_gaps=[])
        calls = 0
        real_usable = tr.usable_dictionary

        def counted_usable(entries):
            nonlocal calls
            calls += 1
            return real_usable(entries)

        with mock.patch.object(tr, "usable_dictionary", side_effect=counted_usable):
            res1 = tr._usable_fill_dictionary(sc_empty, d2)
            res2 = tr._usable_fill_dictionary(sc_empty, d2)
            self.assertEqual((res1, 1), (res2, calls))

            with mock.patch.object(owner_terms, "apply_table", wraps=owner_terms.apply_table):
                tr._usable_fill_dictionary(sc_empty, d2)
                self.assertEqual(2, calls)
            with mock.patch.object(owner_terms, "apply", wraps=owner_terms.apply):
                tr._usable_fill_dictionary(sc_empty, d2)
                self.assertEqual(3, calls)
            orig_rules = owner_terms.load_rules()
            alt_rules = list(orig_rules) + (list(orig_rules[:1]) if orig_rules else [])
            with mock.patch.object(owner_terms, "load_rules", side_effect=lambda: alt_rules):
                tr._usable_fill_dictionary(sc_empty, d2)
                self.assertEqual(4, calls)
            with mock.patch.object(tr, "classify_source", wraps=tr.classify_source):
                tr._usable_fill_dictionary(sc_empty, d2)
                self.assertEqual(5, calls)
            with mock.patch.object(tr, "classify", wraps=tr.classify):
                tr._usable_fill_dictionary(sc_empty, d2)
                self.assertEqual(6, calls)

            sc_gap = SimpleNamespace(gaps=[{"text": "Dragon Ring"}], refill_gaps=[])
            with mock.patch.object(tr, "_translation_for", side_effect=lambda t, _d: "龍戒" if t == "Dragon Ring" else None):
                out_gap = tr._usable_fill_dictionary(sc_gap, d2)
            self.assertEqual("龍戒", out_gap[0]["Dragon Ring"])
            self.assertEqual(7, calls)
            out_clean = tr._usable_fill_dictionary(sc_empty, d2)
            self.assertNotIn("Dragon Ring", out_clean[0])
            self.assertEqual(7, calls)
            out_clean[0]["Injected"] = "污染"
            out_clean[1].append({"en": "Injected", "reason": "mutated"})
            out_isolated = tr._usable_fill_dictionary(sc_empty, d2)
            self.assertNotIn("Injected", out_isolated[0])
            self.assertFalse(any(r.get("en") == "Injected" for r in out_isolated[1]))
            self.assertEqual(7, calls)


if __name__ == "__main__":
    unittest.main()
