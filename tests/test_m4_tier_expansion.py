"""M4 Phase D tier-expansion readiness gate. Offline; temp files only."""
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import fixture  # noqa: F401  a quiet PC, before the program copies names of the real one
import modops  # noqa: E402
from modops_size import TIER_EXPANSION_FILE, VERIFIED_MAX, tier_expansion_readiness  # noqa: E402
GATES = ["ref_handles_lt_800k", "xedit_masters_dll_audit", "papyrus_zero_dumps", "vram_ram_leak_check", "crowded_city_ui_stress", "cht_zero_gaps_and_mojibake"]
PASS = {g: "PASS" for g in GATES}

def entry(name, tier=1000, plugins=(), light=None, **kw): return {"name": name, "tier": tier, "plugins": list(plugins), "light": light, **kw}

def cat(rows, **scale): return {"entries": rows, "scale": {"size": 1000, "size_unit": 500, "size_base": 1000, "size_max": 5000, **scale}}

def ready_rows(extra=()):
    return [entry("A", plugins=["A.esp"], light=False), entry("B", 1500, ["B.esp"], light=True),
            entry("C", 2000, ["C.esp"], light=True, requires=["A"], patch_for=["B"]), entry("D", 2000), *extra]

class TierExpansionReadiness(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
    def policy(self, raw=None, **over):
        path = Path(self.tmp.name) / f"policy{len(list(Path(self.tmp.name).iterdir()))}.json"
        path.write_text(raw if raw is not None else json.dumps({**json.loads(TIER_EXPANSION_FILE.read_text(encoding="utf-8")), **over}), encoding="utf-8")
        return path
    def test_shipped_policy_matches_m4_phase_d(self):
        self.assertEqual({"schema": "modops.tier-expansion.v1", "verified_tiers": [1000, 1500], "staged_targets": list(range(2000, 5001, 500)), "max_tier_step": 500,
                          "max_ref_handles": 800000, "max_full_plugins": 244, "max_light_plugins": 3800, "esl_bias_min_pct": 90.0, "required_live_gates": GATES},
                         json.loads(TIER_EXPANSION_FILE.read_text(encoding="utf-8")))
        self.assertEqual(1500, VERIFIED_MAX)
        self.assertNotIn(b"\r", TIER_EXPANSION_FILE.read_bytes())
    def test_ready_only_when_static_and_all_live_gates_pass(self):
        rep = tier_expansion_readiness(cat(ready_rows()), 2000, evidence={**PASS, "ref_handles": 799999})
        self.assertEqual(("modops.tier-readiness.v1", 2000, "READY", 100.0, [], [], []),
                         (rep["schema"], rep["target_tier"], rep["status"], rep["esl_bias_pct"], rep["missing_dependencies"], rep["open_gates"], rep["blockers"]))
        self.assertEqual((4, 6, 2, False), (rep["budget"]["entries"], rep["budget"]["full"], rep["budget"]["light"], rep["budget"]["over"]))
    def test_unverified_when_only_live_gates_open(self):
        rep = tier_expansion_readiness(cat(ready_rows()), 2000)
        self.assertEqual(("UNVERIFIED", GATES, []), (rep["status"], rep["open_gates"], rep["blockers"]))
        rep = tier_expansion_readiness(cat(ready_rows()), 2000, evidence={**PASS, "papyrus_zero_dumps": "FAIL", "crowded_city_ui_stress": True})
        self.assertEqual(("UNVERIFIED", ["papyrus_zero_dumps", "crowded_city_ui_stress"]), (rep["status"], rep["open_gates"]))
    def test_blocked_on_cross_tier_or_disabled_dependency(self):
        rows = ready_rows([entry("E", 2000, requires=["Later"]), entry("Later", 2500), entry("F", 1500, patch_for=["Off"]), entry("Off", enabled=False)])
        rep = tier_expansion_readiness(cat(rows), 2000, evidence=PASS)
        self.assertEqual(("BLOCKED", ["E -> Later", "F -> Off"], ["missing_dependencies"]), (rep["status"], rep["missing_dependencies"], rep["blockers"]))
        self.assertEqual("READY", tier_expansion_readiness(cat(rows[:-1] + [entry("Off")], tier_status={"2000": "VERIFIED"}), 2500, evidence=PASS)["status"])
    def test_blocked_on_low_esl_bias_of_delta_entries(self):
        rows = ready_rows([entry("Full1", 2000, ["F1.esp"], light=False), entry("Unknown", 2000, ["U.esp"])] + [entry(f"L{i}", 2000, [f"L{i}.esp"], light=True) for i in range(6)])
        rep = tier_expansion_readiness(cat(rows), 2000, evidence=PASS)
        self.assertEqual(("BLOCKED", 80.0, ["esl_bias"]), (rep["status"], rep["esl_bias_pct"], rep["blockers"]))
        self.assertIsNone(tier_expansion_readiness(cat(ready_rows()[:2]), 2000, evidence=PASS)["esl_bias_pct"])
        self.assertEqual("READY", tier_expansion_readiness(cat(rows), 2000, evidence=PASS, policy_path=self.policy(esl_bias_min_pct=80))["status"])
    def test_blocked_over_plugin_caps(self):
        heavy = ready_rows([entry("Heavy", 1500, [f"H{i}.esp" for i in range(239)], light=False)])
        rep = tier_expansion_readiness(cat(heavy), 2000, evidence=PASS)
        self.assertEqual(("BLOCKED", ["plugin_budget"], 245, True), (rep["status"], rep["blockers"], rep["budget"]["full"], rep["budget"]["over"]))
        tight = self.policy(max_full_plugins=5, max_light_plugins=100)
        self.assertEqual(["plugin_budget"], tier_expansion_readiness(cat(ready_rows()), 2000, evidence=PASS, policy_path=tight)["blockers"])
        lights = self.policy(max_light_plugins=1)
        self.assertEqual(["plugin_budget"], tier_expansion_readiness(cat(ready_rows()), 2000, evidence=PASS, policy_path=lights)["blockers"])
    def test_blocked_when_intermediate_tier_skipped(self):
        rows = ready_rows([entry("G", 2500, ["G.esl"], light=True)])
        self.assertEqual(["staging"], tier_expansion_readiness(cat(rows), 2500, evidence=PASS)["blockers"])
        self.assertEqual(["staging"], tier_expansion_readiness(cat(rows, tier_status={"2000": "UNVERIFIED"}), 2500, evidence=PASS)["blockers"])
        self.assertEqual("READY", tier_expansion_readiness(cat(rows, tier_status={"2000": "VERIFIED"}), 2500, evidence=PASS)["status"])
        self.assertEqual("READY", tier_expansion_readiness(cat(rows), 2500, evidence=PASS, policy_path=self.policy(verified_tiers=[1000, 1500, 2000]))["status"])
        self.assertEqual("READY", tier_expansion_readiness(cat(rows[:2]), 1500, evidence=PASS)["status"])
    def test_blocked_on_ref_handles_at_or_over_cap(self):
        for refs, status in ((800000, "BLOCKED"), (900000, "BLOCKED"), (799999, "READY"), (None, "READY"), ("800000", "BLOCKED"), (True, "BLOCKED"), (900000.0, "BLOCKED"), (-1, "BLOCKED")):
            with self.subTest(refs=refs):
                rep = tier_expansion_readiness(cat(ready_rows()), 2000, evidence={**PASS, "ref_handles": refs})
                self.assertEqual((status, ["ref_handles"] if status == "BLOCKED" else []), (rep["status"], rep["blockers"]))
        rows_3k = ready_rows([entry("G", 2500, ["G.esl"], light=True), entry("H", 3000, ["H.esl"], light=True), entry("I", 3500, ["I.esl"], light=True)])
        self.assertEqual(["staging"], tier_expansion_readiness(cat(rows_3k, tier_status={"2000": "UNVERIFIED", "2500": "VERIFIED"}), 3000, evidence=PASS)["blockers"])
        self.assertEqual(["staging"], tier_expansion_readiness(cat(rows_3k, tier_status={"2000": "VERIFIED", "2500": "VERIFIED", "3000": "VERIFIED"}), 3500, evidence=PASS, policy_path=self.policy(staged_targets=[2000, 2500, 3000]))["blockers"])
        from fixture import FakeMO2
        fake = type("F", (FakeMO2, unittest.TestCase), {})("runTest")
        fake.setUp()
        try:
            (fake.base / "cat.json").write_text(json.dumps(cat(rows_3k)), encoding="utf-8")
            fake.ctx.catalogue, fake.ctx.size = fake.base / "cat.json", 2500
            modops.enforce_install_budget(fake.ctx, [])  # a size nobody tested on this PC is no reason to refuse it: the run tests it
            (fake.base / "cat.json").write_text(json.dumps(cat([*rows_3k, {**rows_3k[-1], "name": "Lonely", "tier": 1500, "requires": ["Not in the list"]}])), encoding="utf-8")
            with self.assertRaisesRegex(modops.ModopsError, "size 2500: the list lacks what these mods need: Lonely -> Not in the list"): modops.enforce_install_budget(fake.ctx, [])
        finally:
            fake.tearDown()
            fake.doCleanups()
    def test_bad_policy_target_and_evidence_fail_closed(self):
        bad = [Path(self.tmp.name) / "missing.json", self.policy(raw="{not json"), self.policy(raw="[]"), self.policy(schema="modops.tier-expansion.v0"),
               self.policy(max_tier_step=0), self.policy(max_full_plugins="244"), self.policy(max_ref_handles=True), self.policy(esl_bias_min_pct="x"),
               self.policy(verified_tiers="1000"), self.policy(verified_tiers=[True]), self.policy(required_live_gates=[]), self.policy(required_live_gates="PASS"),
               self.policy(required_live_gates=[""]), self.policy(esl_bias_min_pct=True), self.policy(esl_bias_min_pct=101),
               self.policy(raw=json.dumps({**json.loads(TIER_EXPANSION_FILE.read_text(encoding="utf-8")), "esl_bias_min_pct": "NaN"})),
               self.policy(raw=TIER_EXPANSION_FILE.read_text(encoding="utf-8").replace("90.0", "NaN"))]
        raw = json.loads(TIER_EXPANSION_FILE.read_text(encoding="utf-8"))
        del raw["required_live_gates"]
        bad.append(self.policy(raw=json.dumps(raw)))
        for path in bad:
            with self.subTest(path=path.name), self.assertRaisesRegex(modops.ModopsError, "invalid tier expansion policy"):
                tier_expansion_readiness(cat(ready_rows()), 2000, policy_path=path)
        for target in (2250, 999, 5500, "2000", True):
            with self.subTest(target=target), self.assertRaisesRegex(modops.ModopsError, "target_tier"): tier_expansion_readiness(cat(ready_rows()), target)
        for bad_ev in (["PASS"], "", 0, False):
            with self.subTest(bad_ev=bad_ev), self.assertRaisesRegex(modops.ModopsError, "evidence must be an object"):
                tier_expansion_readiness(cat(ready_rows()), 2000, evidence=bad_ev)
    def test_real_catalogue_static_audit_at_2000(self):
        catalogue = modops.load_json(ROOT / "config" / "modlist-catalog.json")
        rep = tier_expansion_readiness(catalogue, 2000)
        self.assertEqual(([], GATES), (rep["missing_dependencies"], rep["open_gates"]))
        self.assertNotEqual("READY", rep["status"])
        self.assertLessEqual(set(rep["blockers"]), {"plugin_budget"})
        # Offline (no ctx) unknown-light plugins count as full; an over-budget verdict must stem from those assumptions.
        if rep["budget"]["over"]: self.assertGreater(rep["budget"]["provisional"], rep["budget"]["full"] - rep["budget"]["full_limit"])
    def test_null_dep_lists_and_implicit_esl_extension_bias(self):
        rows = ready_rows([entry("NullDeps", 2000, ["N.esl"], light=None, requires=None, patch_for=None)])
        rep = tier_expansion_readiness(cat(rows), 2000, evidence=PASS)
        self.assertEqual((100.0, [], "READY"), (rep["esl_bias_pct"], rep["missing_dependencies"], rep["status"]))
        rep2 = tier_expansion_readiness(cat(rows + [entry("ExplicitFullEsl", 2000, ["E.esl"], light=False)]), 2000, evidence=PASS)
        self.assertEqual((75.0, ["esl_bias"], "BLOCKED"), (rep2["esl_bias_pct"], rep2["blockers"], rep2["status"]))
    def test_enforce_budget_tier_light_cap_and_go_cht_fill_finally_guard(self):
        from fixture import FakeMO2
        fake = type("F", (FakeMO2, unittest.TestCase), {})("runTest")
        fake.setUp()
        try:
            (fake.base / "cat.json").write_text(json.dumps(cat(ready_rows())), encoding="utf-8")
            fake.ctx.catalogue, fake.ctx.size, fake.ctx.compact = fake.base / "cat.json", 2000, True
            pol = self.policy(max_light_plugins=1)
            with mock.patch("modops_size.TIER_EXPANSION_FILE", pol), self.assertRaisesRegex(modops.ModopsError, r"light 2/1"):
                modops.enforce_install_budget(fake.ctx, [])
            with mock.patch("modops_size.TIER_EXPANSION_FILE", self.policy(max_light_plugins=2)), self.assertRaisesRegex(modops.ModopsError, r"unsafe go:.*light 3/2"):
                modops.enforce_install_budget(fake.ctx, [entry(f"E{i}", plugins=[f"X{i}.esl"], light=True) for i in range(3)])
            with mock.patch("modops.go_lstring_repair"), mock.patch("modops.generate_cht_fill", return_value={"cached": True, "plugins": []}), \
                 mock.patch("modops_translate.localize_overwrite_ui_files", side_effect=RuntimeError("boom")):
                self.assertEqual({"cached": True, "plugins": []}, modops.go_cht_fill(fake.ctx))
        finally:
            fake.tearDown()
            fake.doCleanups()
