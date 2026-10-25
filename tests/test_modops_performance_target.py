"""The default performance objective of a machine: frame_budget_ms = 1000 / primary display refresh rate. Every machine here is synthetic example
data; no assertion depends on the hardware the tests run on."""
import hashlib
import json
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_modops_hardware as _hw  # noqa: E402  (module import, not the TestCase classes: those would run twice)
from mo2fixture import modops  # noqa: E402

GIB = 1024 ** 3


def machine(**over):
    return _hw.inventory(_hw.complete_probe(**over))


def digest_of(objective):
    return objective["objective_sha256"]


class DefaultObjectiveTests(unittest.TestCase):
    def test_same_hardware_produces_same_default_objective(self):
        first = machine()
        again = machine()
        # a different listing order of the same adapters and displays, and different irrelevant facts, change nothing
        igpu = {"name": "Example iGPU", "vram_bytes": GIB, "driver_version": "9"}
        gpu = _hw.FakeProbe().adapter_rows[0]
        reordered = machine(adapter_rows=[igpu, gpu], display_rows=[{"adapter": "Example iGPU", "primary": False, "width": 800, "height": 600, "refresh_hz": 60},
                                                                     _hw.on_adapter()[0]])
        plain = machine(adapter_rows=[gpu, igpu], display_rows=[_hw.on_adapter()[0], {"adapter": "Example iGPU", "primary": False, "width": 800, "height": 600, "refresh_hz": 60}],
                        build="10.0.1")
        for other in (again, reordered, plain):
            self.assertEqual(other["objective"], first["objective"])
        self.assertEqual(json.dumps(reordered, sort_keys=True), json.dumps(machine(adapter_rows=[gpu, igpu], display_rows=reordered["displays"]), sort_keys=True))
        objective = first["objective"]
        self.assertEqual((objective["schema"], objective["version"], objective["status"], objective["reasons"]), (modops.OBJECTIVE_SCHEMA, 1, "DERIVED", []))
        self.assertEqual(objective["primary_display_refresh_hz"], 144)
        self.assertEqual(objective["frame_budget_ms"], 1000 / 144)
        self.assertEqual(objective["effective_budget_ms"], 1000 / 144)
        self.assertIsNone(objective["owner_pin_ms"])
        self.assertEqual(objective["limits"], {"vram_mib": 16 * 1024, "ram_mib": 32 * 1024})
        self.assertEqual(objective["tier"], "high")
        self.assertEqual(objective["requires"], {"t6_p95_frame_ms_at_or_below": "effective_budget_ms", "crash_or_regression": False})
        # the digest is the SHA256 of the canonical objective without its digest and the observed free storage
        body = {k: v for k, v in objective.items() if k not in ("objective_sha256", "observed")}
        self.assertEqual(digest_of(objective), hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest())
        # other VRAM or RAM is another objective; free storage is observed, not part of the digest
        self.assertNotEqual(digest_of(machine(ram=64 * GIB)["objective"]), digest_of(objective))
        self.assertNotEqual(digest_of(machine(adapter_rows=[gpu | {"vram_bytes": 24 * GIB}])["objective"]), digest_of(objective))
        less_free = machine(free=10 * GIB)["objective"]
        self.assertEqual(digest_of(less_free), digest_of(objective))
        self.assertEqual((less_free["observed"]["disk_free_mib"], objective["observed"]["disk_free_mib"]), (10 * 1024, 500 * 1024))

    def test_refresh_change_recomputes_frame_budget_and_invalidates_plan(self):
        at_144 = machine()
        bound = modops.machine_plan_binding(at_144)
        self.assertEqual(set(bound), {"fingerprint_sha256", "objective_sha256", "objective_version"})
        self.assertEqual(modops.machine_plan_binding_status(bound, at_144), "CURRENT")
        self.assertEqual(modops.machine_plan_binding_status(bound, machine(free=1 * GIB)), "CURRENT")  # free storage moves with every download
        at_60 = machine(display_rows=_hw.on_adapter(refresh_hz=60))
        self.assertEqual(at_144["objective"]["frame_budget_ms"], 1000 / 144)
        self.assertEqual(at_60["objective"]["frame_budget_ms"], 1000 / 60)
        self.assertNotEqual(digest_of(at_60["objective"]), digest_of(at_144["objective"]))
        self.assertNotEqual(at_60["fingerprint"]["sha256"], at_144["fingerprint"]["sha256"])
        self.assertEqual(modops.machine_plan_binding_status(bound, at_60), "STALE")
        # a plan made at 60 Hz is current at 60 Hz and stale at 144 Hz
        self.assertEqual(modops.machine_plan_binding_status(modops.machine_plan_binding(at_60), at_60), "CURRENT")
        self.assertEqual(modops.machine_plan_binding_status(modops.machine_plan_binding(at_60), at_144), "STALE")
        # a driver, resolution or memory change invalidates it too, and a malformed or empty binding is never current
        gpu = _hw.FakeProbe().adapter_rows[0]
        for over in ({"adapter_rows": [gpu | {"driver_version": "1.2.3.5"}]}, {"display_rows": _hw.on_adapter(width=3840, height=2160)}, {"ram": 64 * GIB}):
            self.assertEqual(modops.machine_plan_binding_status(bound, machine(**over)), "STALE")
        for broken in (None, {}, "x", dict(bound, objective_sha256="0" * 64), dict(bound, extra=1)):
            self.assertEqual(modops.machine_plan_binding_status(broken, at_144), "STALE")
        # when the present refresh cannot be read, the binding is UNKNOWN, never CURRENT
        unreadable = machine(display_rows=_hw.on_adapter(refresh_hz=0))
        self.assertEqual(modops.machine_plan_binding_status(bound, unreadable), "UNKNOWN")
        self.assertIsNone(modops.machine_plan_binding(unreadable))

    def test_unknown_refresh_has_no_performance_pass(self):
        for refresh in (0, 1, None, 23, 1001, 5000, "144", 144.0, True):
            with self.subTest(refresh=refresh):
                inv = machine(display_rows=_hw.on_adapter(refresh_hz=refresh))
                objective = inv["objective"]
                self.assertEqual((objective["status"], objective["reasons"]), ("UNKNOWN", ["DISPLAY_REFRESH_UNKNOWN"]))
                self.assertEqual((objective["primary_display_refresh_hz"], objective["frame_budget_ms"], objective["effective_budget_ms"]), (None, None, None))
                for p95 in (0.1, 1.0, 16.0, 1e9):
                    verdict = modops.objective_verdict(objective, p95, False)
                    self.assertEqual(verdict, {"verdict": "NOT_QUALIFIED", "reason": "OBJECTIVE_UNKNOWN"})
                # an owner pin cannot stand in for the display: still no budget, still no pass
                pinned = modops.build_inventory(modops.collect_inventory(_hw.complete_probe(display_rows=_hw.on_adapter(refresh_hz=refresh))), pin_ms=5)["objective"]
                self.assertEqual((pinned["status"], pinned["owner_pin_ms"], pinned["effective_budget_ms"]), ("UNKNOWN", 5, None))
                self.assertEqual(modops.objective_verdict(pinned, 1.0, False)["verdict"], "NOT_QUALIFIED")
        # nothing but a derived objective can be turned into a pass by editing it
        derived = machine()["objective"]
        forged = dict(derived, status="UNKNOWN")
        self.assertEqual(modops.objective_verdict(forged, 1.0, False), {"verdict": "NOT_QUALIFIED", "reason": "OBJECTIVE_UNKNOWN"})
        unknown = machine(display_rows=_hw.on_adapter(refresh_hz=0))["objective"]
        forged = dict(unknown, status="DERIVED", effective_budget_ms=1000.0, frame_budget_ms=1000.0)
        self.assertEqual(modops.objective_verdict(forged, 1.0, False)["verdict"], "NOT_QUALIFIED")
        for nothing in (None, {}, [], "PASS", dict(derived, schema="other")):
            self.assertEqual(modops.objective_verdict(nothing, 1.0, False)["verdict"], "NOT_QUALIFIED")

    def test_verdict_needs_a_digest_a_consistent_budget_a_measurement_and_a_clean_run(self):
        objective = machine()["objective"]
        budget = 1000 / 144
        self.assertEqual(modops.objective_verdict(objective, budget, False), {"verdict": "PASS", "reason": "WITHIN_BUDGET"})
        self.assertEqual(modops.objective_verdict(objective, 3, False)["verdict"], "PASS")
        self.assertEqual(modops.objective_verdict(objective, budget + 0.001, False), {"verdict": "FAIL", "reason": "OVER_BUDGET"})
        self.assertEqual(modops.objective_verdict(objective, 3.0, True), {"verdict": "FAIL", "reason": "CRASH_OR_REGRESSION"})
        self.assertEqual(modops.objective_verdict(objective, None, False), {"verdict": "NOT_QUALIFIED", "reason": "MEASUREMENT_MISSING"})
        for bad in (0, 0.0, -1.0, math.nan, math.inf, "7", True, [7]):
            self.assertEqual(modops.objective_verdict(objective, bad, False), {"verdict": "NOT_QUALIFIED", "reason": "MEASUREMENT_INVALID"}, repr(bad))
        for unknown_run in (None, "no", 0, 1):
            self.assertEqual(modops.objective_verdict(objective, 3.0, unknown_run), {"verdict": "NOT_QUALIFIED", "reason": "CRASH_STATE_UNKNOWN"}, repr(unknown_run))
        # an objective edited after it was derived is refused, even when only the budget changed
        self.assertEqual(modops.objective_verdict(dict(objective, effective_budget_ms=100.0), 50.0, False),
                         {"verdict": "NOT_QUALIFIED", "reason": "OBJECTIVE_DIGEST_MISMATCH"})
        # a digest recomputed over a budget that is not 1000 / refresh (or that is looser than the display's) is refused as well
        for edit in ({"effective_budget_ms": 100.0, "frame_budget_ms": 100.0}, {"effective_budget_ms": 100.0}, {"primary_display_refresh_hz": 60}):
            body = {k: v for k, v in objective.items() if k not in ("objective_sha256", "observed")} | edit
            forged = body | {"objective_sha256": modops._objective_digest(body), "observed": objective["observed"]}
            self.assertEqual(modops.objective_verdict(forged, 50.0, False), {"verdict": "NOT_QUALIFIED", "reason": "OBJECTIVE_INCONSISTENT"}, edit)

    def test_owner_pin_only_tightens_and_needs_no_confirmation(self):
        default = machine()["objective"]
        self.assertEqual(default["status"], "DERIVED")  # no pin and no question: the ordinary path is complete on its own
        budget = 1000 / 144
        tighter = _hw.inventory(pin_ms=5)["objective"]
        self.assertEqual((tighter["frame_budget_ms"], tighter["owner_pin_ms"], tighter["effective_budget_ms"]), (budget, 5, 5))
        self.assertNotEqual(digest_of(tighter), digest_of(default))
        # the machine is the same, the target is tighter: a plan made for the old target is not current
        self.assertEqual(_hw.inventory(pin_ms=5)["fingerprint"], machine()["fingerprint"])
        self.assertEqual(modops.machine_plan_binding_status(modops.machine_plan_binding(machine()), _hw.inventory(pin_ms=5)), "STALE")
        self.assertEqual(modops.objective_verdict(tighter, 5.5, False)["verdict"], "FAIL")
        self.assertEqual(modops.objective_verdict(tighter, 4.5, False)["verdict"], "PASS")
        same = _hw.inventory(pin_ms=budget)["objective"]
        self.assertEqual(same["effective_budget_ms"], budget)
        for loose in (budget + 1e-9, 7, 16.7, 1000):
            with self.assertRaises(modops.ModopsError) as cm:
                _hw.inventory(pin_ms=loose)
            self.assertEqual(cm.exception.code, "OBJECTIVE_PIN_LOOSENS")
        for bad in (0, -1, math.nan, math.inf, True, "5", [5]):
            with self.assertRaises(modops.ModopsError) as cm:
                _hw.inventory(pin_ms=bad)
            self.assertEqual(cm.exception.code, "OBJECTIVE_PIN_INVALID", repr(bad))

    def test_incomplete_hardware_or_storage_never_qualifies_performance(self):
        gpu = _hw.FakeProbe().adapter_rows[0]
        game, downloads = _hw.win("Steam", "steamapps", "common", "Skyrim Special Edition"), _hw.win("Users", _hw.ACCOUNT, "Downloads")
        tools = _hw.win("Users", _hw.ACCOUNT, "AppData", "Local", "SkyrimModOps", "tools")
        cases = {"cpu name": ({"cpu_row": {"name": None, "logical_cores": 16}}, "CPU_UNKNOWN"),
                 "cpu cores": ({"cpu_row": {"name": "Example CPU", "logical_cores": None}}, "CPU_UNKNOWN"),
                 "driver": ({"adapter_rows": [{k: v for k, v in gpu.items() if k != "driver_version"}]}, "GPU_DRIVER_UNKNOWN"),
                 "width": ({"display_rows": _hw.on_adapter(width=None)}, "DISPLAY_RESOLUTION_UNKNOWN"),
                 "height": ({"display_rows": _hw.on_adapter(height=None)}, "DISPLAY_RESOLUTION_UNKNOWN"),
                 "storage of the game folder": ({"free_none": {_hw.key(game)}}, "STORAGE_UNKNOWN"),
                 "storage of the Downloads folder": ({"free_none": {_hw.key(downloads)}}, "STORAGE_UNKNOWN"),
                 "storage of a found tool folder": ({"free_none": {_hw.key(tools)}, "dirs": {_hw.key(tools)}}, "STORAGE_UNKNOWN"),
                 "no game folder at all": ({}, "STORAGE_UNKNOWN")}
        for label, (over, code) in cases.items():
            with self.subTest(label):
                probe = _hw.complete_probe(**over)
                if label == "no game folder at all":
                    probe.files.clear()
                inv = _hw.inventory(probe)
                self.assertIn(code, inv["unknown"])
                self.assertEqual(inv["status"], "INCOMPLETE")
                objective = inv["objective"]
                self.assertEqual((objective["status"], code in objective["reasons"]), ("UNKNOWN", True))
                self.assertIsNone(objective["effective_budget_ms"])              # nothing that could qualify
                self.assertEqual(objective["frame_budget_ms"], 1000 / 144)      # the display-derived figure stays informative
                self.assertEqual(modops.objective_verdict(objective, 1.0, False), {"verdict": "NOT_QUALIFIED", "reason": "OBJECTIVE_UNKNOWN"})
                self.assertIsNone(modops.machine_plan_binding(inv))
        # a storage reading that is missing altogether (no record for a required folder) is unknown too, and so is an empty list
        for dropped in (("game",), ("downloads",), ("game", "downloads", "tools")):
            raw = modops.collect_inventory(_hw.complete_probe())
            raw["paths"] = [r for r in raw["paths"] if r["role"] not in dropped]
            inv = modops.build_inventory(raw)
            self.assertIn("STORAGE_UNKNOWN", inv["unknown"], dropped)
            self.assertEqual((inv["objective"]["status"], inv["objective"]["effective_budget_ms"]), ("UNKNOWN", None), dropped)
        # a pin on an incomplete machine qualifies nothing either
        probe = _hw.complete_probe(cpu_row={"name": None, "logical_cores": None})
        pinned = modops.build_inventory(modops.collect_inventory(probe), pin_ms=5)["objective"]
        self.assertEqual((pinned["status"], pinned["effective_budget_ms"]), ("UNKNOWN", None))
        # the objective is derived exactly when the machine is completely known and every required folder's storage was measured
        for over in ({}, {"ram": None}, {"cpu_row": {"name": None, "logical_cores": 8}}, {"free_none": {_hw.key(game)}}, {"display_rows": _hw.on_adapter(refresh_hz=0)}):
            inv = _hw.inventory(_hw.complete_probe(**over))
            known = inv["fingerprint"]["complete"] and not inv["storage"]["unmeasured_roles"] and inv["primary_gpu"]["state"] == "RESOLVED"
            self.assertEqual(inv["objective"]["status"] == "DERIVED", known, over)
        control = _hw.inventory()
        self.assertEqual((control["objective"]["status"], control["storage"]["unmeasured_roles"]), ("DERIVED", []))
        self.assertEqual(modops.objective_verdict(control["objective"], 1.0, False)["verdict"], "PASS")

    def test_default_objective_needs_each_input_itself(self):
        inputs = {"refresh_hz": 144, "vram_bytes": 8 * GIB, "ram_bytes": 32 * GIB, "disk_free_bytes": GIB, "tier": "medium"}
        derived = modops.default_objective(**inputs)
        self.assertEqual((derived["status"], derived["reasons"], derived["effective_budget_ms"]), ("DERIVED", [], 1000 / 144))
        for name, code in (("refresh_hz", "DISPLAY_REFRESH_UNKNOWN"), ("vram_bytes", "GPU_VRAM_UNKNOWN"), ("ram_bytes", "RAM_UNKNOWN"), ("disk_free_bytes", "STORAGE_UNKNOWN")):
            with self.subTest(name):
                objective = modops.default_objective(**(inputs | {name: None}))
                self.assertEqual((objective["status"], objective["reasons"], objective["effective_budget_ms"]), ("UNKNOWN", [code], None))
                self.assertEqual(modops.objective_verdict(objective, 1.0, False)["verdict"], "NOT_QUALIFIED")
        # a reason the caller knows (the machine is not completely known) makes it UNKNOWN too, whatever the figures are
        known = modops.default_objective(**inputs, readiness=("CPU_UNKNOWN", "GPU_DRIVER_UNKNOWN"))
        self.assertEqual((known["status"], known["reasons"], known["effective_budget_ms"], known["frame_budget_ms"]), ("UNKNOWN", ["CPU_UNKNOWN", "GPU_DRIVER_UNKNOWN"], None, 1000 / 144))
        self.assertEqual(modops.default_objective(**inputs, readiness=()), derived)
        for bad in ([5], ("x", None), (b"x",)):
            with self.assertRaises(modops.ModopsError) as cm:
                modops.default_objective(**inputs, readiness=bad)
            self.assertEqual(cm.exception.code, "OBJECTIVE_INPUT_INVALID")

    def test_every_required_machine_value_is_needed_for_a_derived_objective(self):
        gpu = _hw.FakeProbe().adapter_rows[0]
        cases = {"vram": ({"adapter_rows": [{k: v for k, v in gpu.items() if k != "vram_bytes"}]}, "GPU_VRAM_UNKNOWN"),
                 "ram": ({"ram": None}, "RAM_UNKNOWN"), "refresh": ({"display_rows": _hw.on_adapter(refresh_hz=None)}, "DISPLAY_REFRESH_UNKNOWN")}
        for label, (over, code) in cases.items():
            with self.subTest(label):
                objective = machine(**over)["objective"]
                self.assertEqual((objective["status"], objective["reasons"]), ("UNKNOWN", [code]))
                self.assertEqual(modops.objective_verdict(objective, 1.0, False)["verdict"], "NOT_QUALIFIED")
        probe = _hw.complete_probe()
        probe.free_bytes = lambda path: None
        objective = _hw.inventory(probe)["objective"]
        self.assertEqual((objective["status"], objective["reasons"], objective["observed"]), ("UNKNOWN", ["STORAGE_UNKNOWN"], {"disk_free_mib": None}))
        # a full disk is a reading (0 bytes free), not a missing one
        full = machine(free=0)["objective"]
        self.assertEqual((full["status"], full["observed"]["disk_free_mib"]), ("DERIVED", 0))


if __name__ == "__main__":
    unittest.main()
