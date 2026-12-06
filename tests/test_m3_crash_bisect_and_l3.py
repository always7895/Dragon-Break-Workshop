"""M3 crash bisect, CrashLogger anchors, isolated L3 receipt and unified FG evaluator (offline)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import modops_autodebug as cb  # noqa: E402
import modops_c1 as c1  # noqa: E402
import modops_loggates as lg  # noqa: E402

H = "a" * 64
MASTERS = {"Skyrim.esm": [], "A.esp": ["Skyrim.esm"], "B.esp": ["A.esp"], "C.esp": [],
           "D.esp": [], "E.esp": ["D.esp"], "P.esp": ["B.esp", "C.esp"], "F.esp": [],
           "G.esp": [], "H.esp": ["G.esp"]}
SUSPECTS = ["A.esp", "B.esp", "C.esp", "D.esp", "E.esp", "F.esp", "G.esp", "H.esp"]
CF = {k.casefold(): [m.casefold() for m in v] for k, v in MASTERS.items()}


def drive(culprit, **kw):
    state, probes = cb.init_bisect(SUSPECTS, MASTERS, snapshot="snap-1", snapshot_sha256=H, **kw), []
    while state["status"] == "RUNNING":
        state, disable = cb.next_probe_set(state)
        if not disable:
            break
        probes.append(set(disable))
        state = cb.record_probe_outcome(state, culprit not in disable)
    return state, probes


class CrashBisectTests(unittest.TestCase):
    def test_closure_pulls_dependents(self):
        self.assertEqual(cb.dependents_closure(["a.esp"], CF), {"a.esp", "b.esp", "p.esp"})

    def test_every_probe_is_master_closed_and_converges(self):
        for culprit in [s.casefold() for s in SUSPECTS]:
            state, probes = drive(culprit)
            self.assertEqual((state["status"], state["culprit"]), ("CONVERGED", culprit))
            self.assertLessEqual(state["round"], state["max_rounds"])
            for off in probes:
                orphans = [p for p, ms in CF.items() if p not in off and set(ms) & off]
                self.assertEqual(orphans, [], culprit)
            self.assertEqual(set(state["quarantine"]), cb.dependents_closure([culprit], CF))
            proof = [r for r in state["history"] if not r["crashed"] and r["seeds"] == [culprit]]
            self.assertTrue(proof, culprit)

    def test_non_suspect_dependent_is_found(self):
        state, _ = drive("p.esp")
        self.assertEqual((state["status"], state["culprit"]), ("CONVERGED", "p.esp"))

    def test_max_round_halt_and_noncrash(self):
        state, probes = drive("h.esp", max_rounds=1)
        self.assertEqual((state["status"], len(probes)), ("HALTED_MAX_ROUNDS", 1))
        self.assertEqual(cb.next_probe_set(state), (state, []))
        gone, _ = drive("nobody")
        self.assertEqual((gone["status"], gone["culprit"]), ("INCONCLUSIVE", None))

    def test_c2_last_candidate_needs_its_own_clean_probe(self):
        state = cb.init_bisect(["C.esp", "D.esp", "F.esp", "G.esp"], MASTERS, snapshot="s", snapshot_sha256=H)
        state, disable = cb.next_probe_set(state)
        self.assertEqual((state["probe"]["seeds"], disable), (["f.esp", "c.esp"], ["c.esp", "f.esp", "p.esp"]))
        state = cb.record_probe_outcome(state, False)  # clean, but two seeds
        for seeds in (["f.esp"], ["p.esp"]):
            state, _ = cb.next_probe_set(state)
            self.assertEqual(state["probe"]["seeds"], seeds)
            state = cb.record_probe_outcome(state, True)
        self.assertEqual((state["status"], state["candidates"], state["culprit"]), ("RUNNING", ["c.esp"], None))
        state, disable = cb.next_probe_set(state)
        self.assertEqual((state["probe"]["seeds"], disable), (["c.esp"], ["c.esp", "p.esp"]))
        self.assertEqual(cb.record_probe_outcome(state, True)["status"], "INCONCLUSIVE")  # flaky crash: no culprit
        done = cb.record_probe_outcome(state, False)  # clean: c or its dependent p
        done, disable = cb.next_probe_set(done)
        self.assertEqual(disable, ["p.esp"])
        done = cb.record_probe_outcome(done, True)
        self.assertEqual((done["status"], done["culprit"]), ("CONVERGED", "c.esp"))

    def test_guards(self):
        with self.assertRaisesRegex(cb.BisectError, "SNAPSHOT_REQUIRED"):
            cb.init_bisect(SUSPECTS, MASTERS, snapshot="", snapshot_sha256=H)
        with self.assertRaisesRegex(cb.BisectError, "SNAPSHOT_REQUIRED"):
            cb.init_bisect(SUSPECTS, MASTERS, snapshot="s", snapshot_sha256="x" * 64)
        with self.assertRaisesRegex(cb.BisectError, "INACTIVE"):
            cb.init_bisect(["Z.esp"], MASTERS, snapshot="s", snapshot_sha256=H)
        with self.assertRaisesRegex(cb.BisectError, "PROTECTED_DEPENDENT"):
            cb.init_bisect(["A.esp", "C.esp"], MASTERS, snapshot="s", snapshot_sha256=H, protected=["B.esp"])
        state = cb.init_bisect(SUSPECTS, MASTERS, snapshot="s", snapshot_sha256=H, protected=["F.esp"])
        self.assertNotIn("f.esp", state["candidates"])
        for bad in (state, cb.next_probe_set(state)[0]):
            with self.assertRaises(cb.BisectError):
                cb.record_probe_outcome(bad, "yes" if bad["probe"] else True)
        one, disable = cb.next_probe_set(cb.init_bisect(["C.esp"], MASTERS, snapshot="s", snapshot_sha256=H))
        self.assertEqual((one["status"], disable), ("RUNNING", ["c.esp", "p.esp"]))
        one = cb.record_probe_outcome(one, False)  # crash gone: c or its dependent p
        one, disable = cb.next_probe_set(one)
        self.assertEqual(disable, ["p.esp"])
        one = cb.record_probe_outcome(one, True)
        self.assertEqual((one["status"], one["culprit"]), ("CONVERGED", "c.esp"))

    def test_persist_resume_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "modops" / "crash-bisect.json"
            state, disable = cb.next_probe_set(cb.init_bisect(SUSPECTS, MASTERS, snapshot="snap-7", snapshot_sha256=H))
            cb.save_json(path, state)
            again = cb.load_bisect(path)
            self.assertEqual(cb.next_probe_set(again)[1], disable)
            self.assertEqual(sorted(p.name for p in path.parent.iterdir()), ["crash-bisect.json"])
            path.write_text(json.dumps({"schema": "other"}), encoding="utf-8")
            with self.assertRaises(cb.BisectError):
                cb.load_bisect(path)
        restored = []
        done = cb.rollback(again, restored.append, lambda snap: H)
        self.assertEqual((restored, done["status"], done["probe"]), (["snap-7"], "ROLLED_BACK", None))
        with self.assertRaises(cb.BisectError):
            cb.rollback(dict(again, snapshot=None), restored.append, lambda snap: H)
        with self.assertRaisesRegex(cb.BisectError, "SNAPSHOT_HASH_MISMATCH"):
            cb.rollback(again, restored.append, lambda snap: "b" * 64)
        self.assertEqual(restored, ["snap-7"])  # the tampered snapshot was never restored


L3 = {"schema": "modops.l3.v1", "status": "PASS", "reason": "L3_STABLE", "cell_asserts": 8,
      "grid_changes": 9, "reloads": 8, "crash": False, "run": {"grids": []}, "cycles": [],
      "hops": {k: {} for k in ("whiterun", "mare", "dragonsreach", "riften", "windhelm",
                               "markarth", "falkreath", "barrow")}}
BIND = {k: f"{i}" * 64 for i, k in enumerate(cb.BINDINGS)}


def receipt(**change):
    return cb.build_l3_receipt(dict(L3, **change), commit="bc8a0b74", profile="ModOps-Main", run_id="run-37", bindings=BIND)


class L3AndFgTests(unittest.TestCase):
    def test_receipt_roundtrip_is_isolated(self):
        rec = receipt()
        self.assertEqual(cb.validate_l3_receipt(rec), [])
        self.assertNotIn("run", rec)
        self.assertIn("FOREIGN_KEYS:c1", cb.validate_l3_receipt(dict(rec, c1={"fg_ab": "PASS"})))
        self.assertIn("DIGEST_MISMATCH", cb.validate_l3_receipt(dict(rec, grid_changes=99)))

    def test_pass_requires_evidence_and_crash_consistency(self):
        self.assertIn("PASS_WITHOUT_EVIDENCE", cb.validate_l3_receipt(receipt(cell_asserts=7)))
        self.assertIn("PASS_WITHOUT_EVIDENCE", cb.validate_l3_receipt(receipt(grid_changes=5)))
        self.assertIn("PASS_WITHOUT_EVIDENCE", cb.validate_l3_receipt(receipt(reloads=8.0)))
        self.assertIn("CRASH_STATUS_MISMATCH", cb.validate_l3_receipt(receipt(status="FAIL", crash=True)))
        self.assertEqual(cb.validate_l3_receipt(receipt(status="CRASH", crash=True, reason="PROCESS_EXIT")), [])
        self.assertIn("BAD_STATUS", cb.validate_l3_receipt(receipt(status="OK")))
        with self.assertRaises(ValueError):
            cb.build_l3_receipt(dict(L3, schema="modops.c1.v1"), commit="x", profile="p", run_id="r", bindings=BIND)

    def test_fg_ratio_with_interop_credit(self):
        on, off = {"a": 60, "b": 60, "c": 60}, {"a": 80, "b": 70, "c": 65}
        fail = c1.fg_eval(on, off, interop_ms=1.0)
        self.assertEqual((fail["status"], fail["recommend"], fail["worst"]), ("FAIL", "fg-off", 1.253))
        ok = c1.fg_eval(on, off, interop_ms=2.0)
        self.assertEqual((ok["status"], ok["recommend"]), ("PASS", "fg-on"))

    def test_high_base_fps_falls_back_to_fg_off(self):
        on, off = {"a": 150, "b": 160, "c": 170}, {"a": 130, "b": 140, "c": 150}
        out = c1.fg_eval(on, off)
        self.assertEqual((out["status"], out["reason"], out["recommend"]), ("PASS", "FG_OFF_HIGH_BASE_FPS", "fg-off"))
        slow = {"a": 70, "b": 75, "c": 80}
        self.assertEqual(c1.fg_eval(slow, slow, refresh_hz=60)["ceiling_fps"], 60)
        self.assertEqual(c1.fg_eval(slow, slow, refresh_hz=60)["recommend"], "fg-off")
        self.assertEqual(c1.fg_eval(slow, slow)["recommend"], "fg-on")

    def test_missing_or_bogus_samples_unverified(self):
        for on in ({"a": 60, "b": 60}, {"a": 60, "b": True, "c": 60}, {"a": 60, "b": 0, "c": 1e999}):
            out = c1.fg_eval(on, {"a": 60, "b": 60, "c": 60})
            self.assertEqual((out["status"], out["recommend"]), ("UNVERIFIED", "fg-off"))

    def test_fg_ab_is_fg_eval_on_c1_trials(self):
        trial = lambda fg, fps: {"fg": fg, "vistas": [{"key": k, "frame_time": {"median_fps": v}} for k, v in fps.items()]}  # noqa: E731
        on, off = {"a": 60, "b": 60, "c": 60}, {"a": 80, "b": 70, "c": 65}
        plain = c1.fg_ab(trial(True, on), trial(False, off), 1.25)
        self.assertEqual((plain["status"], plain["worst"], plain["ceiling_fps"]), ("FAIL", 1.333, None))
        credited = c1.fg_ab(trial(True, on), trial(False, off), 1.25, interop_ms=1.0)
        self.assertEqual({k: credited[k] for k in ("status", "worst")}, {k: c1.fg_eval(on, off)[k] for k in ("status", "worst")})
        self.assertEqual(c1.fg_ab(trial(False, on), trial(False, off), 1.25)["reason"], "FG_STATE_NOT_PROVEN")


LOG = """Unhandled exception "EXCEPTION_ACCESS_VIOLATION" at 0x7FF71E0A1234 SkyrimSE.exe+0A1234

PROBABLE CALL STACK:
\t[0] 0x7FFB1C2D3E4F po3_Tweaks.dll+0012345
\t[1] 0x7FF71E0A1234 SkyrimSE.exe+0A1234

POSSIBLE RELEVANT OBJECTS:
\t[  12]\tTESObjectREFR(Name: `Chest`, FormID: 0x0A001234, File: `E.esp`)
\t[  13]\tNiNode(Name: `meshes\\clutter\\h.nif`)

REGISTERS:
\tRAX 0x0
"""
# C-1: engine/OS frames first, the mod DLL at [ 5], a column-0 register label inside the objects section
DEEP = """Unhandled exception "EXCEPTION_ACCESS_VIOLATION" at 0x7FFB00001234 ntdll.dll+0001234

PROBABLE CALL STACK:
\t[ 0] 0x7FFB00001234 ntdll.dll+0001234
\t[ 1] 0x7FFB00002234 KERNELBASE.dll+0002234
\t[ 2] 0x7FF71E0A1234 SkyrimSE.exe+0A1234
\t[ 3] 0x7FFB00003234 EngineFixes.dll+0003234
\t[ 4] 0x7FFB00004234 ucrtbase.dll+0004234
\t[ 5] 0x7FFB1C2D3E4F po3_Tweaks.dll+0012345
\t[ 8] 0x7FFB1C2D3E4F Late.dll+0012345

POSSIBLE RELEVANT OBJECTS:
RAX:
\t[  12]\tTESObjectREFR(Name: `Chest`, FormID: 0x0A001234, File: `E.esp`)

REGISTERS:
\tRAX 0x0
"""


class AnchoredBisectTests(unittest.TestCase):
    def owner(self, kind, mod):
        return {"po3_tweaks.dll": "po3_Tweaks.dll", "e.esp": "E.esp", "meshes\\clutter\\h.nif": "H.esp",
                "late.dll": "Late.dll", "ntdll.dll": "Windows"}.get(mod.casefold())

    def test_anchors_rank_dll_then_formid_owner_then_asset(self):
        self.assertEqual(cb.anchored_suspects(LOG, self.owner), ["po3_tweaks.dll", "e.esp", "h.esp"])
        self.assertEqual(cb.anchored_suspects("no anchors here", self.owner), [])
        self.assertEqual(cb.anchored_suspects(LOG + LOG, lambda k, m: "E.esp"), ["e.esp"])

    def test_c1_frames_0_to_7_skip_engine_and_register_labels(self):
        self.assertEqual(cb.anchored_suspects(DEEP, self.owner), ["po3_tweaks.dll", "e.esp"])
        self.assertEqual((cb.section_header("RAX:"), cb.section_header("R8:"), cb.section_header("\tSTACK:")), (None, None, None))
        self.assertEqual((cb.section_header("RFLAGS:"), cb.section_header("EFLAGS:"), cb.section_header("FLAGS:")), (None, None, None))
        self.assertEqual(cb.section_header("POSSIBLE RELEVANT OBJECTS:"), "POSSIBLE RELEVANT OBJECTS")
        parsed = lg.parse_crashlogger_log(DEEP)
        self.assertEqual((parsed["files"], parsed["formids"], len(parsed["frames"])), (["E.esp"], ["0A001234"], 7))

    def test_suspect_first_probe_converges_in_two_launches(self):
        state = cb.init_bisect(SUSPECTS + ["po3_Tweaks.dll"], MASTERS, snapshot="s", snapshot_sha256=H,
                               skse_requires={"po3_Tweaks.dll": ["A.esp"]}, anchored=["E.esp", "Ghost.esp"])
        self.assertEqual(state["anchored"], ["e.esp"])
        self.assertIn("po3_tweaks.dll", cb.dependents_closure(["a.esp"], state["masters"]))
        state, disable = cb.next_probe_set(state)
        self.assertEqual((state["probe"]["seeds"], disable), (["e.esp"], ["e.esp"]))
        state = cb.record_probe_outcome(state, False)  # crash gone with E alone off: proven
        self.assertEqual((state["status"], state["culprit"], state["round"]), ("CONVERGED", "e.esp", 1))
        miss, _ = cb.next_probe_set(cb.init_bisect(SUSPECTS, MASTERS, snapshot="s", snapshot_sha256=H, anchored=["E.esp"]))
        miss = cb.record_probe_outcome(miss, True)  # still crashes: E cleared, halving resumes
        self.assertNotIn("e.esp", miss["candidates"])
        self.assertEqual(miss["anchored"], [])

    def test_probe_with_missing_master_is_refused(self):
        self.assertEqual(cb.missing_masters({"a.esp"}, CF), ["b.esp->a.esp"])
        self.assertEqual(cb.missing_masters(cb.dependents_closure(["a.esp"], CF), CF), [])
        state = cb.init_bisect(["A.esp"], MASTERS, snapshot="s", snapshot_sha256=H)
        with mock.patch.object(cb, "dependents_closure", lambda seeds, masters: set(seeds)):
            with self.assertRaisesRegex(cb.BisectError, "PROBE_MISSING_MASTER"):
                cb.next_probe_set(state)


class L3IsolationTests(unittest.TestCase):
    def test_receipt_binds_every_digest_and_detects_drift(self):
        self.assertNotIn("done_receipt_sha256", cb.BINDINGS)  # C-3: done receipt binds L3, never the reverse
        self.assertIn("catalogue_sha256", cb.BINDINGS)
        rec = receipt()
        self.assertEqual(cb.validate_l3_receipt(rec, BIND), [])
        for key in cb.BINDINGS:
            self.assertIn(f"STALE:{key}", cb.validate_l3_receipt(rec, dict(BIND, **{key: "f" * 64})))
        with self.assertRaisesRegex(ValueError, "L3_BINDINGS_INCOMPLETE"):
            cb.build_l3_receipt(L3, commit="x", profile="p", run_id="r", bindings=dict(BIND, vfs_merkle_root="nope"))
        unbound = {k: v for k, v in rec.items() if k != "ini_bundle_sha256"}
        self.assertIn("UNBOUND:ini_bundle_sha256", cb.validate_l3_receipt(unbound))

    def test_l2_precondition_aborts_upfront(self):
        world = {"status": "PASS", **{k: BIND[k] for k in cb.L2_BOUND}}
        self.assertIsNone(cb.l2_precondition(world, BIND))
        for bad in (dict(world, status="FAIL"), dict(world, load_order_sha256="e" * 64), {}, None):
            with self.assertRaisesRegex(cb.BisectError, "PRECONDITION_L2_NOT_FRESH"):
                cb.l2_precondition(bad, BIND)

    def test_overwrite_telemetry_never_moves_the_merkle_root(self):
        base = {"mods/a/Skyrim.ini": "1", "overwrite/SKSE/Plugins/po3_Tweaks.ini": "2"}
        noise = {"overwrite/SKSE/Plugins/po3_Tweaks.log": "x", "Overwrite\\ShaderCache\\a.bin": "y",
                 "overwrite/NetScriptFramework/Crash_1.txt": "z", "overwrite/CrashLog-1.log": "w",
                 "overwrite/modops/telemetry/fps.json": "v", "overwrite/SKSE/Plugins/po3_PapyrusExtender_QuestCache.json": "q"}
        root = cb.vfs_merkle_root(base)
        self.assertEqual(root, cb.vfs_merkle_root({**base, **noise}))
        self.assertNotEqual(root, cb.vfs_merkle_root(dict(base, **{"overwrite/SKSE/Plugins/po3_Tweaks.ini": "3"})))
        self.assertNotEqual(root, cb.vfs_merkle_root(dict(base, **{"overwrite/new.esp": "1"})))
        self.assertEqual(root, cb.vfs_merkle_root(dict(reversed(list(base.items())))))

    def test_atomic_write_under_shared_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "modops" / "modops-l3.json"
            cb.write_l3_receipt(path, receipt())
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), receipt())
            self.assertEqual(sorted(p.name for p in path.parent.iterdir()), ["modops-l3.json"])
            lock = path.parent / cb.LOCK_NAME
            for held in ("held", json.dumps({"pid": __import__("os").getpid(), "start": "unknown"})):
                lock.write_text(held, encoding="utf-8")  # unreadable or live owner: wait, never steal
                with self.assertRaisesRegex(cb.BisectError, "RECEIPT_LOCK_BUSY"):
                    cb.write_l3_receipt(path, receipt(grid_changes=7), timeout_s=0.1, sleep=lambda s: None)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["grid_changes"], 9)
            with self.assertRaisesRegex(ValueError, "L3_RECEIPT_INVALID"):
                cb.write_l3_receipt(Path(tmp) / "x.json", dict(receipt(), sha256="0"))

    def test_c4_killed_writer_lock_is_reclaimed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "modops-l3.json"
            lock = path.with_name(cb.LOCK_NAME)
            lock.write_text(json.dumps({"pid": (1 << 30) + 3, "start": 1}), encoding="utf-8")  # no such process
            cb.write_l3_receipt(path, receipt(grid_changes=7), timeout_s=0.05, sleep=lambda s: None)
            self.assertEqual((json.loads(path.read_text(encoding="utf-8"))["grid_changes"], lock.exists()), (7, False))


if __name__ == "__main__":
    unittest.main()
