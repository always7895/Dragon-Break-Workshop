"""M3 crash bisect, L3 isolation, FOMOD solver, phase R freeze/verify/replay and gates."""
import ast, builtins, contextlib, hashlib, importlib, io, json, os, random, re, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from xml.etree import ElementTree
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import modops, modops_autodebug as cb, modops_c1 as c1, modops_compact as compact
import modops_contracts_leaf as contracts, modops_decision_engine as pr, modops_finalscan as fs
import modops_loggates as lg, modops_size as size, modops_translate as tr
from test_smoke_install import fake_pe_skse_dll

# M3 crash bisect, CrashLogger anchors, isolated L3 receipt and unified FG evaluator (offline).
TOOLS = ROOT / "tools"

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

# M3 FOMOD auto-solver (D7): forced answers or a keyed Phase S escalation, never usable[:1].
def plugin(name, kind="Optional", files=None, flags=""):
    files = files if files is not None else f"<file source='{name}/{name}.esp' destination='{name}.esp'/>"
    return f"<plugin name='{name}'><files>{files}</files>{flags}<typeDescriptor><type name='{kind}'/></typeDescriptor></plugin>"

def group(kind, *plugins, name="G"):
    return f"<group name='{name}' type='{kind}'><plugins order='Explicit'>{''.join(plugins)}</plugins></group>"

def step(*groups, name="S", visible=""):
    return f"<installStep name='{name}'>{visible}<optionalFileGroups>{''.join(groups)}</optionalFileGroups></installStep>"

def module(*steps, extra=""):
    return f"<config><moduleName>T</moduleName><installSteps order='Explicit'>{''.join(steps)}</installSteps><requiredInstallFiles><file source='core.esm' destination='core.esm'/></requiredInstallFiles>{extra}</config>"

class FomodSolverTests(unittest.TestCase):
    def run_fomod(self, xml, rules=None, blobs=None, entry=None, encoding="utf-8", **kw):
        with tempfile.TemporaryDirectory() as tmp:
            src, tgt = Path(tmp, "src"), Path(tmp, "out")
            (src / "fomod").mkdir(parents=True)
            tgt.mkdir()
            for rel in blobs or set(re.findall(r"source='([^']+)'", xml if isinstance(xml, str) else "")):
                (src / rel).parent.mkdir(parents=True, exist_ok=True)
                (src / rel).write_bytes((blobs or {}).get(rel, rel.encode()))
            (src / "fomod" / "ModuleConfig.xml").write_bytes(xml if isinstance(xml, bytes) else xml.encode(encoding))
            answers = modops.assemble_fomod(src, tgt, rules or {}, entry or {"name": "Mod", "modid": 1, "fileid": 2, "sha256": "c" * 64}, **kw)
            return answers, sorted(p.relative_to(tgt).as_posix() for p in tgt.rglob("*") if p.is_file() and p.name != "core.esm")

    def escalation(self, xml, **kw):
        with self.assertRaises(modops.FomodEscalation) as cm: self.run_fomod(xml, **kw)
        return cm.exception.payload

    def test_dtd_entities_and_size_refused(self):
        xxe = "<!DOCTYPE c [<!ENTITY x SYSTEM 'file:///c:/windows/win.ini'>]><config>&x;</config>"
        for doc in (xxe, "<!doctype c><config/>", "<!ENTITY a 'b'><config/>"):
            for enc in ("utf-8", "utf-8-sig", "utf-16"):
                with self.assertRaisesRegex(modops.ModopsError, "DTD_FORBIDDEN"): self.run_fomod(doc, encoding=enc)
        with self.assertRaisesRegex(modops.ModopsError, "XML_TOO_LARGE"): self.run_fomod(b"<config>" + b" " * (4 << 20) + b"</config>")

    def test_select_exactly_one_forced_or_escalated(self):
        self.assertEqual(["G / B"], self.run_fomod(module(step(group("SelectExactlyOne", plugin("A"), plugin("B", "Recommended")))))[0])
        self.assertEqual(["G / B"], self.run_fomod(module(step(group("SelectExactlyOne", plugin("A", "NotUsable"), plugin("B")))))[0])
        self.assertEqual(["G / A"], self.run_fomod(module(step(group("SelectExactlyOne", plugin("A"), plugin("B", "CouldBeUsable")))))[0])
        with self.assertRaisesRegex(modops.ModopsError, "CONTRADICTORY_REQUIRED"):
            self.run_fomod(module(step(group("SelectExactlyOne", plugin("A", "Required"), plugin("B", "Required")))))
        with self.assertRaisesRegex(modops.ModopsError, "NO_USABLE_OPTION"): self.run_fomod(module(step(group("SelectExactlyOne", plugin("A", "NotUsable")))))

    def test_escalation_payload_is_keyed_over_the_full_group(self):
        xml = module(step(group("SelectAll", plugin("Core")), name="A"),
                     step(group("SelectExactlyOne", plugin("CBBE"), plugin("UNP"), plugin("X", "CouldBeUsable"), name="Body"), name="B"))
        esc = self.escalation(xml)
        self.assertEqual({k: esc[k] for k in contracts.FOMOD_KEY_FIELDS},
                         {"archive_sha256": "c" * 64, "step_idx": 1, "group_name": "Body", "candidates_sha256": hashlib.sha256(b"CBBE\nUNP\nX").hexdigest()})
        self.assertEqual((esc["phase"], esc["kind"], esc["group_type"], [c["name"] for c in esc["candidates"]]), ("S", "fomod_choice", "SelectExactlyOne", ["CBBE", "UNP"]))

    def test_phase_r_lock_binds_full_group_and_may_pick_optional(self):
        xml = module(step(group("SelectExactlyOne", plugin("A", "Recommended"), plugin("B")), name="S"))
        sha = modops.fomod_candidates_sha256(["A", "B"])
        locked = lambda lock: {"fomod_locks": {"1:2": {"S/G": lock}}}
        self.assertEqual((["G / B"], ["B.esp"]), self.run_fomod(xml, locked({"candidates_sha256": sha, "choice": ["B"]})))
        with self.assertRaisesRegex(modops.ModopsError, "PRESET_STALE"): self.run_fomod(xml, locked({"candidates_sha256": "d" * 64, "choice": ["B"]}))
        for bad in (["A", "B"], ["Z"], []):
            with self.assertRaisesRegex(modops.ModopsError, "PRESET_INVALID"): self.run_fomod(xml, locked({"candidates_sha256": sha, "choice": bad}))

    def test_at_most_at_least_all_any(self):
        self.assertEqual([], self.run_fomod(module(step(group("SelectAtMostOne", plugin("A"), plugin("B")))))[0])
        self.assertEqual(["G / A", "G / B"], self.run_fomod(module(step(group("SelectAtLeastOne", plugin("A", "Recommended"), plugin("B", "Recommended"), plugin("C")))))[0])
        self.escalation(module(step(group("SelectAtLeastOne", plugin("A"), plugin("B")))))
        self.escalation(module(step(group("SelectAtMostOne", plugin("A", "Recommended"), plugin("B", "Recommended")))))
        self.assertEqual(["A.esp", "B.esp"], self.run_fomod(module(step(group("SelectAll", plugin("A"), plugin("B")))))[1])
        self.assertEqual(["G / B", "G / C"], self.run_fomod(module(step(group("SelectAny", plugin("A"), plugin("B", "Required"), plugin("C", "Recommended")))))[0])

    def test_runtime_compatible_dll_picks_1_7_104_instead_of_escalating(self):
        old, new = fake_pe_skse_dll("CBPC", runtime=(1 << 24) | (6 << 16) | (1179 << 4)), fake_pe_skse_dll("CBPC")
        xml = module(step(group("SelectExactlyOne", plugin("Skyrim 1.6.1170", files="<folder source='Old' destination='SKSE/Plugins'/>"),
                                plugin("Skyrim 1.7", files="<folder source='New' destination='SKSE/Plugins'/>"), name="Version")))
        answers, files = self.run_fomod(xml, blobs={"Old/cbp.dll": old, "New/cbp.dll": new, "core.esm": b"x"})
        self.assertEqual((["Version / Skyrim 1.7"], ["SKSE/Plugins/cbp.dll"]), (answers, files))

    def test_at_most_one_lock_may_choose_nothing(self):
        xml = module(step(group("SelectAtMostOne", plugin("A", "Recommended"), plugin("B")), name="S"))
        sha = modops.fomod_candidates_sha256(["A", "B"])
        locked = lambda choice: {"fomod_locks": {"1:2": {"S/G": {"candidates_sha256": sha, "choice": choice}}}}
        self.assertEqual(([], []), self.run_fomod(xml, locked([])))
        self.assertEqual((["G / B"], ["B.esp"]), self.run_fomod(xml, locked(["B"])))
        for bad in (["A", "B"], ["B", "B"], "B", [1]):
            with self.assertRaisesRegex(modops.ModopsError, "PRESET_INVALID"): self.run_fomod(xml, locked(bad))
        req = module(step(group("SelectAny", plugin("A", "Required"), plugin("B")), name="S"))
        with self.assertRaisesRegex(modops.ModopsError, "PRESET_INVALID"): self.run_fomod(req, locked(["B"]))
        self.assertEqual(["G / A"], self.run_fomod(req, locked([]) | {"fomod_locks": {"1:2": {"S/G": {"candidates_sha256": sha, "choice": ["A"]}}}})[0])

    def test_runtime_compatible_dlls_escalate_or_skip(self):
        old, new = fake_pe_skse_dll("X", runtime=(1 << 24) | (6 << 16) | (1179 << 4)), fake_pe_skse_dll("X")
        dll = lambda d: f"<folder source='{d}' destination='SKSE/Plugins'/>"
        blobs = {"Old/x.dll": old, "N1/x.dll": new, "N2/x.dll": new, "core.esm": b"x"}
        xml = module(step(group("SelectExactlyOne", plugin("Old", files=dll("Old")), plugin("New 1", files=dll("N1")), plugin("New 2", files=dll("N2")), name="Version")))
        esc = self.escalation(xml, blobs=blobs, archive_sha256="e" * 64)
        self.assertEqual((["New 1", "New 2"], modops.fomod_candidates_sha256(["Old", "New 1", "New 2"]), "e" * 64),
                         ([c["name"] for c in esc["candidates"]], esc["candidates_sha256"], esc["archive_sha256"]))
        self.assertEqual("c" * 64, self.escalation(xml, blobs=blobs)["archive_sha256"])
        opt = module(step(group("SelectAtMostOne", plugin("Old", files=dll("Old")), plugin("New 1", files=dll("N1")), name="Version")))
        self.assertEqual(([], []), self.run_fomod(opt, blobs={k: v for k, v in blobs.items() if not k.startswith("N2")}))

    def test_locks_resolve_through_choice_fileid_and_name(self):
        xml = module(step(group("SelectExactlyOne", plugin("A"), plugin("B")), name="S"))
        lock = {"S/G": {"candidates_sha256": modops.fomod_candidates_sha256(["A", "B"]), "choice": ["B"]}}
        for key, entry in (("1:7", {"name": "Mod", "modid": 1, "fileid": 2, "fomod_choice_fileid": 7}), ("Mod", {"name": "Mod", "modid": 1, "fileid": 2})):
            self.assertEqual({"fomod_locks": lock}, modops.install_rule_inputs({"fomod_locks": {key: lock}}, entry))
            self.assertEqual(["G / B"], self.run_fomod(xml, {"fomod_locks": {key: lock}}, entry=entry)[0])
        self.assertEqual({}, modops.install_rule_inputs({"fomod_locks": {"1:9": lock}}, {"name": "Mod", "modid": 1, "fileid": 2}))

    def test_pre_lock_receipt_stays_current_only_when_answers_match(self):
        lock = {"S/G": {"candidates_sha256": "a" * 64, "choice": ["B"]}, "T/G": {"candidates_sha256": "b" * 64, "choice": ["B"]},
                "A/B/Sheath/Type": {"candidates_sha256": "d" * 64, "choice": ["X"]}, "Pick a/b": {"candidates_sha256": "f" * 64, "choice": ["Y"]}}
        expected = {"fomod_plugins": ["p.esp"], "fomod_locks": lock}
        good = {"install_rule_inputs": {"fomod_plugins": ["p.esp"]}, "fomod": ["G / B", "Other / Z", "G / B", "B/Sheath/Type / X", "Pick a/b / Y"]}
        current = modops.install_rule_inputs_current
        self.assertTrue(current(good, expected))
        self.assertTrue(current({"install_rule_inputs": expected}, expected))
        for bad in ({**good, "fomod": ["G / B", "B/Sheath/Type / X", "Pick a/b / Y"]},  # missing repeated group count
                    {**good, "fomod": good["fomod"] + ["G / B"]},  # extra repeated group count
                    {**good, "fomod": good["fomod"] + ["G / D"]}, {**good, "fomod": None}, {**good, "fomod": [123]},
                    {**good, "install_rule_inputs": {}}, {**good, "install_rule_inputs": {**expected, "fomod_locks": {}}}, {**good, "install_rule_inputs": None}):
            self.assertFalse(current(bad, expected))
        distinct_dup = {"S/G": {"candidates_sha256": "a" * 64, "choice": ["B"]}, "T/G": {"candidates_sha256": "b" * 64, "choice": ["C"]}}
        self.assertFalse(current({"install_rule_inputs": {}, "fomod": ["G / B", "G / C"]}, {"fomod_locks": distinct_dup}))
        for bad_lock in (None, {}, {"choice": ["B"]}, {"candidates_sha256": "Z" * 64, "choice": ["B"]},
                         {"candidates_sha256": "a" * 64, "choice": None}, {"candidates_sha256": "a" * 64, "choice": {}},
                         {"candidates_sha256": "a" * 64, "choice": [1]}, {"candidates_sha256": "a" * 64, "choice": ["A", "A"]}):
            self.assertFalse(current({"install_rule_inputs": {}, "fomod": []}, {"fomod_locks": {"S/G": bad_lock}}))
        self.assertFalse(current({"install_rule_inputs": {}, "fomod": ["Options / Wrong"]},
                                 {"fomod_locks": {"Buffs/Debuffs/Options": {"candidates_sha256": "a" * 64, "choice": []}}}))
        self.assertTrue(current({"install_rule_inputs": {}, "fomod": []}, {"fomod_locks": {"S/G": {"candidates_sha256": "a" * 64, "choice": []}}}))
        self.assertFalse(current({"install_rule_inputs": {}, "fomod": ["G / X"]}, {"fomod_locks": {"S/G": {"candidates_sha256": "a" * 64, "choice": []}}}))
        self.assertFalse(current({"install_rule_inputs": {}, "fomod": []}, {"fomod_locks": []}))
        self.assertFalse(current(good, {**expected, "fomod_locks": {**lock, "S/G": {"candidates_sha256": "a" * 64, "choice": ["Q"]}}}))
        self.assertFalse(current({"install_rule_inputs": {}, "fomod": []}, {"fomod_choices": ["G / B"]}))

    def test_preferences_and_wanted_plugins_resolve_before_escalation(self):
        xml = module(step(group("SelectExactlyOne", plugin("CBBE"), plugin("UNP"), name="Body")))
        self.escalation(xml)
        self.assertEqual(["Body / UNP"], self.run_fomod(xml, {"fomod_preferences": [{"mod_glob": "Mod", "group": "Body", "option_substring": "UNP"}]})[0])
        self.assertEqual(["Body / CBBE"], self.run_fomod(xml, {"fomod_plugins": {"Mod": ["CBBE.esp"]}})[0])
        self.assertEqual(["Body / UNP"], self.run_fomod(xml, {"fomod_choices": {"1:2": ["S / Body / UNP"]}})[0])

    def test_invisible_step_never_queues_always_install(self):
        setf = "<conditionFlags><flag name='hd'>On</flag></conditionFlags>"
        hidden = plugin("H", files="<file source='H/always.txt' destination='always.txt' alwaysInstall='true'/><file source='H/usable.txt' destination='usable.txt' installIfUsable='true'/>")
        vis = "<visible><flagDependency flag='hd' value='On'/></visible>"
        xml = module(step(group("SelectExactlyOne", plugin("Base", "Required", flags=setf)), name="One"), step(group("SelectAtMostOne", hidden, name="Hd"), name="Two", visible=vis))
        self.assertEqual(["Base.esp", "always.txt", "usable.txt"], self.run_fomod(xml)[1])
        self.assertEqual(["Base.esp"], self.run_fomod(xml.replace("value='On'/></visible>", "value='Off'/></visible>"))[1])

    def test_thin_wrappers_keep_their_seams(self):
        deps = ElementTree.fromstring("<dependencies operator='Or'><flagDependency flag='a' value='1'/><compositeDependency operator='And'>"
                                      "<flagDependency flag='b' value='1'/><fileDependency file='X.esp' state='Active'/></compositeDependency></dependencies>")
        self.assertEqual((False, True, True), tuple(modops._fomod_deps(deps, flags, active) for flags, active in
                                                    (({"b": "1"}, lambda r: False), ({"a": "1"}, lambda r: False), ({"b": "1"}, lambda r: r == "X.esp"))))
        with tempfile.TemporaryDirectory() as tmp:
            (path := Path(tmp, "ModuleConfig.xml")).write_bytes(b"\xff\xfe" + "<config><moduleName>T</moduleName></config>".encode("utf-16-le"))
            self.assertEqual("T", modops.read_fomod_xml(path).findtext("moduleName"))
            path.write_text("<!DOCTYPE l [<!ENTITY a 'lol'>]><config>&a;</config>", encoding="utf-8")
            with self.assertRaisesRegex(modops.ModopsError, "DTD_FORBIDDEN"): modops.read_fomod_xml(path)

# M3 Part B offline tests: Phase R verifier and lock replay, CHT codec leaf, KR/JA/CHS/glyph gates and save locks.

MODEL_MODULES = ("modops_models", "modops_model_translate")
TAIL = ["DynDOLOD.esp", "Occlusion.esp", "ModOps - Conflict Patch.esp", "ModOps - Classic MCM Globals.esp"]
BASE = ["A.esm", "B.esp", "L.esp"] + TAIL
SRC = "Deal %d damage to <Alias=Player>.[pagebreak]"
GOOD_CHT = "對 <Alias=Player> 造成 %d 點傷害。[pagebreak]"
STATE = {"plugins_txt_rows": BASE, "loadorder_txt_rows": BASE, "winning_plugin_sha256_map": {"B.esp": "b" * 64},
         "loot_masterlist_sha256": "c" * 64, "rules_sha256": "d" * 64}

def imported(path):
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    return {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} | {
        (n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}

class ModelImportBlocker:
    """sys.meta_path finder that fails any model import (SR-1 runtime gate)."""
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in MODEL_MODULES:
            raise AssertionError("MODEL_IMPORT_FORBIDDEN")
        return None

def domain(kind):
    """(candidates, rules_ctx) with one valid candidate 'ok' plus deliberately bad ones."""
    if kind == "sort_order":
        swapped = ["A.esm", "L.esp", "B.esp"] + TAIL
        return ([{"id": "ok", "order": list(BASE)}, {"id": "ok2", "order": swapped}, {"id": "inv", "order": ["B.esp", "A.esm", "L.esp"] + TAIL}],
                {"masters": {"B.esp": ["A.esm"], "ModOps - Conflict Patch.esp": ["A.esm"]}, "lod_tail": TAIL, "active": BASE,
                 "light": ["L.esp", "ModOps - Classic MCM Globals.esp"], "save_plugins": ["B.esp"]})
    if kind == "conflict_tiebreak":
        good = {"winner": "B.esp", "masters": ["A.esm"], "deleted_navmesh": False, "deleted_persistent_refs": 0,
                "protected_subrecords_lost": 0, "xedit_errors": 0}
        return ([dict(good, id="ok"), dict(good, id="navm", deleted_navmesh=True), dict(good, id="xedit", xedit_errors=2),
                 dict(good, id="miss", masters=["Gone.esm"]), {"id": "facts_missing", "winner": "B.esp"}], {"active": BASE})
    if kind == "compat_patch_select":
        cat = {"Good": {"sha256": H, "requires": ["A.esm"], "light": True}, "Unpinned": {"requires": ["A.esm"], "light": True},
               "Orphan": {"sha256": H, "patch_for": ["Missing.esp"], "light": True}, "Heavy": {"sha256": H, "light": False},
               "Nexus": {"modid": 1, "fileid": 2, "md5": "e" * 32, "light": True}}
        return ([{"id": "ok", "entry": "Good"}, {"id": "ok2", "entry": "Nexus"}, {"id": "unp", "entry": "Unpinned"},
                 {"id": "orph", "entry": "Orphan"}, {"id": "heavy", "entry": "Heavy"}, {"id": "nocat", "entry": "Ghost"}],
                {"catalog": cat, "active": BASE, "full_count": 244, "light_count": 10})
    if kind == "fomod_choice":
        esc = {"archive_sha256": H, "step_idx": 0, "group_name": "Body", "candidates_sha256": "b" * 64,
               "group_type": "SelectExactlyOne", "candidates": [{"name": "CBBE", "type": "Optional"}, {"name": "UNP", "type": "Optional"}]}
        key = {k: esc[k] for k in contracts.FOMOD_KEY_FIELDS}
        return ([{"id": "ok", "key": key, "choice": ["CBBE"]}, {"id": "two", "key": key, "choice": ["CBBE", "UNP"]},
                 {"id": "ghost", "key": key, "choice": ["Nope"]}, {"id": "stale", "key": dict(key, step_idx=1), "choice": ["UNP"]},
                 {"id": "dup", "key": key, "choice": ["UNP", "UNP"]}], {"fomod_escalation": esc})
    if kind == "crash_hypothesis":
        return ([{"id": "ok", "mod": "Bad Mod"}, {"id": "ef", "mod": "EngineFixes"}, {"id": "other", "mod": "Other"}],
                {"parsed_crash": {"anchors": [{"mod": "Bad Mod", "kind": "faulting_dll"}, {"mod": "EngineFixes", "kind": "hook_dll"}]},
                 "quarantinable": ["Bad Mod", "EngineFixes"]})
    bad = {"drop": "對 <Alias=Player> 造成傷害。[pagebreak]", "kr": "對 <Alias=Player> 造成 %d 점 傷害。[pagebreak]",
           "ja": "對 <Alias=Player> に %d 點傷害。[pagebreak]", "chs": "對 <Alias=Player> 造成 %d 点伤害。[pagebreak]",
           "long": GOOD_CHT + "龍" * 1400, "glyph": "對 <Alias=Player> 造成 %d 點傷害！[pagebreak]"}
    return ([{"id": "ok", "source": SRC, "target": GOOD_CHT}] + [{"id": k, "source": SRC, "target": v} for k, v in bad.items()],
            {"glyphs": frozenset(ch for ch in GOOD_CHT + "龍" if ord(ch) > 0x7F), "simplified_only": frozenset("点伤")})

def frozen(kind, state=STATE):
    cands, rules = domain(kind)
    return pr.freeze_decision_context(kind, cands, input_state_sha256=pr.compute_input_state_sha256(state), rules_digest="r1"), rules

def envelope(fc, *ids, **extra):
    env = {"schema": pr.PROPOSAL_SCHEMA, "kind": fc["kind"], "input_state_sha256": fc["input_state_sha256"],
           "context_sha256": fc["context_sha256"], "backend": "ollama", "model": "qwen", "raw_sha256": H, "elapsed_s": 0.1,
           "proposals": [{"candidate_id": i, "rank": n + 1, "directives": {}} for n, i in enumerate(ids)]}
    env.update(extra)
    return env

def with_order(fc, order):
    env = envelope(fc, "ok")
    env["proposals"][0]["directives"] = {"order": order}
    return env

class FreezeTests(unittest.TestCase):
    def test_bounds_ids_and_kinds(self):
        sha = pr.compute_input_state_sha256(STATE)
        many = [{"id": f"c{i}"} for i in range(33)]
        for cands, kind, code in ((many, "sort_order", "TOO_MANY"), ([], "sort_order", "TOO_MANY"),
                                  ([{"id": "x"}, {"id": "x"}], "sort_order", "CANDIDATE_IDS"), ([{"id": 3}], "sort_order", "CANDIDATE_IDS"),
                                  ([{"id": "x", "blob": "龍" * 6000}], "sort_order", "TOO_LARGE"), ([{"id": "x"}], "merge_order", "KIND")):
            with self.subTest(code), self.assertRaisesRegex(ValueError, code):
                pr.freeze_decision_context(kind, cands, input_state_sha256=sha, rules_digest="r")
        self.assertEqual(32, len(pr.freeze_decision_context("sort_order", many[:32], input_state_sha256=sha, rules_digest="r")["allowed_ids"]))

    def test_hash_is_order_free_and_detached_from_caller(self):
        cands, _ = domain("sort_order")
        a = pr.freeze_decision_context("sort_order", cands, input_state_sha256=H, rules_digest="r")
        b = pr.freeze_decision_context("sort_order", cands[::-1], input_state_sha256=H, rules_digest="r")
        cands[0]["order"].append("Evil.esp")
        self.assertEqual(a, b)
        self.assertNotIn("Evil.esp", a["candidates"][1]["order"])
        self.assertNotEqual(a["context_sha256"], pr.freeze_decision_context("sort_order", cands, input_state_sha256=H, rules_digest="r")["context_sha256"])
        self.assertNotEqual(pr.compute_input_state_sha256(STATE), pr.compute_input_state_sha256(dict(STATE, rules_sha256="e" * 64)))

class VerifyTests(unittest.TestCase):
    def test_each_domain_accepts_a_valid_candidate(self):
        for kind in pr.PHASE_SR_KINDS:
            fc, rules = frozen(kind)
            with self.subTest(kind):
                got = pr.verify_proposal(fc, envelope(fc, "ok"), rules_ctx=rules)
                self.assertEqual(("PHASE_R_ACCEPTED", "ok"), (got["status"], got["selected_id"]))

    def test_each_domain_rejects_its_bad_candidates(self):
        expect = {"sort_order": {"inv": "MASTER_INVERSION_OR_CYCLE"},
                  "conflict_tiebreak": {"navm": "DELETED_RECORD_WINS", "xedit": "XEDIT_ERRORS", "miss": "MISSING_MASTER",
                                        "facts_missing": "DELETED_RECORD_WINS"},
                  "compat_patch_select": {"unp": "UNPINNED", "orph": "MISSING_MASTER", "heavy": "PLUGIN_BUDGET", "nocat": "NOT_IN_CATALOGUE"},
                  "crash_hypothesis": {"ef": "UNCORROBORATED", "other": "NOT_QUARANTINABLE"},
                  "cht_term_disambig": {"drop": "PLACEHOLDER_MISMATCH", "kr": "SCRIPT_LEAK:KR", "ja": "SCRIPT_LEAK:JA",
                                        "chs": "SCRIPT_LEAK:CHS", "long": "TOO_LONG", "glyph": "GLYPH_MISSING"},
                  "fomod_choice": {"two": "FOMOD_GROUP_SIZE", "ghost": "FOMOD_CHOICE_UNKNOWN", "stale": "FOMOD_KEY_MISMATCH",
                                   "dup": "FOMOD_CHOICE_UNKNOWN"}}
        for kind, bad in expect.items():
            fc, rules = frozen(kind)
            for cid, reason in bad.items():
                with self.subTest(kind=kind, cid=cid):
                    got = pr.verify_proposal(fc, envelope(fc, cid), rules_ctx=rules)
                    self.assertEqual("PHASE_R_REJECTED", got["status"])
                    self.assertTrue(any(r.startswith(f"{cid}:{reason}") for r in got["reasons"]), got["reasons"])

    def test_rank_order_picks_first_passing(self):
        fc, rules = frozen("crash_hypothesis")
        env = envelope(fc, "other", "ok", "ef")
        env["proposals"][0]["rank"], env["proposals"][1]["rank"], env["proposals"][2]["rank"] = 3, 2, 1
        self.assertEqual("ok", pr.verify_proposal(fc, env, rules_ctx=rules)["selected_id"])

    def test_sort_order_directive_invariants(self):
        fc, rules = frozen("sort_order")
        cases = {"LOD_TAIL_ORDER": ["A.esm", "B.esp", "L.esp", "Occlusion.esp", "DynDOLOD.esp"] + TAIL[2:],
                 "LOD_TAIL_ORDER ": ["A.esm", "L.esp"] + TAIL + ["B.esp"],
                 "SAVE_PLUGIN_REMOVED": ["A.esm", "L.esp"] + TAIL, "DUPLICATE_PLUGIN": ["A.esm", "B.esp", "B.esp", "L.esp"] + TAIL,
                 "PLUGIN_BUDGET": ["A.esm", "B.esp"] + [f"F{i}.esp" for i in range(240)] + ["L.esp"] + TAIL,
                 "MISSING_MASTER": ["B.esp", "L.esp"] + TAIL}
        for reason, order in cases.items():
            with self.subTest(reason):
                self.assertTrue(any(reason.strip() in r for r in pr.verify_proposal(fc, with_order(fc, order), rules_ctx=rules)["reasons"]))
        xs = [f"X{i}.esp" for i in range(3801)]
        light = dict(rules, light=rules["light"] + xs, active=["A.esm", "B.esp"] + xs + TAIL)
        self.assertIn("ok:PLUGIN_BUDGET", pr.verify_proposal(fc, with_order(fc, ["A.esm", "B.esp"] + xs + TAIL), rules_ctx=light)["reasons"])
        cyc = dict(rules, masters={"A.esm": ["B.esp"], "B.esp": ["A.esm"]})
        self.assertIn("ok:MASTER_INVERSION_OR_CYCLE:A.esm", pr.verify_proposal(fc, envelope(fc, "ok"), rules_ctx=cyc)["reasons"])
        selfm = dict(rules, masters={"B.esp": ["B.esp"]})
        self.assertIn("ok:MASTER_INVERSION_OR_CYCLE:B.esp", pr.verify_proposal(fc, envelope(fc, "ok"), rules_ctx=selfm)["reasons"])

    def test_i2_sort_order_cannot_drop_or_add_active_plugins(self):
        fc, rules = frozen("sort_order")
        dropped = ["A.esm", "B.esp"] + TAIL  # L.esp is neither a master nor a save plugin: only I-2 catches it
        self.assertEqual(["ok:ACTIVE_SET_MISMATCH"], pr.verify_proposal(fc, with_order(fc, dropped), rules_ctx=rules)["reasons"])
        added = ["A.esm", "B.esp", "L.esp", "Evil.esp"] + TAIL
        self.assertEqual(["ok:ACTIVE_SET_MISMATCH"], pr.verify_proposal(fc, with_order(fc, added), rules_ctx=rules)["reasons"])
        cased = ["a.ESM", "B.esp", "l.esp"] + TAIL
        self.assertEqual("PHASE_R_ACCEPTED", pr.verify_proposal(fc, with_order(fc, cased), rules_ctx=rules)["status"])
        no_active = {k: v for k, v in rules.items() if k != "active"}  # unknown active set fails closed
        self.assertEqual(["ok:MALFORMED:KeyError"], pr.verify_proposal(fc, envelope(fc, "ok"), rules_ctx=no_active)["reasons"])

    def test_envelope_is_fail_closed(self):
        fc, rules = frozen("crash_hypothesis")
        bad_shape = envelope(fc, "ok")
        bad_shape["proposals"][0]["rank"] = True
        drift = pr.compute_input_state_sha256(dict(STATE, plugins_txt_rows=BASE[::-1]))
        tampered = dict(fc, candidates=fc["candidates"] + [{"id": "zz", "mod": "Bad Mod"}])
        cases = [(envelope(fc, "ok", schema="v0"), "SCHEMA"), (envelope(fc, "ok", input_state_sha256=drift), "INPUT_STATE_SHA256_MISMATCH"),
                 (envelope(fc, "ok", context_sha256=H), "CONTEXT_SHA256_MISMATCH"), (envelope(fc, "ok", note="x"), "UNKNOWN_KEY:note"),
                 (envelope(fc), "PROPOSAL_COUNT"), (envelope(fc, "ok", "ok", "ok", "ok"), "PROPOSAL_COUNT"),
                 (envelope(fc, "ghost"), "CANDIDATE_NOT_ALLOWED"), (bad_shape, "PROPOSAL_SHAPE"), ([], "ENVELOPE_NOT_OBJECT"),
                 ({k: v for k, v in envelope(fc, "ok").items() if k != "proposals"}, "MISSING_KEY:proposals")]
        for env, reason in cases:
            with self.subTest(reason):
                self.assertIn(reason, pr.verify_proposal(fc, env, rules_ctx=rules)["reasons"])
        self.assertIn("FROZEN_CONTEXT_TAMPERED", pr.verify_proposal(tampered, envelope(fc, "ok"), rules_ctx=rules)["reasons"])
        unknown = envelope(fc, "ok")
        unknown["proposals"][0]["directives"] = {"mod": "EngineFixes"}
        self.assertEqual(["ok:UNKNOWN_DIRECTIVE_KEY"], pr.verify_proposal(fc, unknown, rules_ctx=rules)["reasons"])
        fc2, rules2 = frozen("conflict_tiebreak")
        winner = envelope(fc2, "ok")
        winner["proposals"][0]["directives"] = {"winner": "Other.esp"}  # facts belong to the frozen candidate only
        self.assertEqual(["ok:UNKNOWN_DIRECTIVE_KEY"], pr.verify_proposal(fc2, winner, rules_ctx=rules2)["reasons"])
        fc3, rules3 = frozen("sort_order")
        self.assertEqual(["ok:MALFORMED:TypeError"], pr.verify_proposal(fc3, with_order(fc3, 7), rules_ctx=rules3)["reasons"])

class NoWritesGuard:
    """Context manager that turns every file-system write into a test failure."""
    def __enter__(self):
        real_open = builtins.open
        def guarded_open(file, mode="r", *a, **k):
            if any(c in mode for c in "wax+"):
                raise AssertionError(f"DISK_WRITE {file}")
            return real_open(file, mode, *a, **k)
        self.patches = [mock.patch.object(builtins, "open", guarded_open),
                        mock.patch.object(os, "replace", side_effect=AssertionError("DISK_WRITE replace")),
                        mock.patch.object(os, "open", side_effect=AssertionError("DISK_WRITE os.open")),
                        mock.patch.object(Path, "write_bytes", side_effect=AssertionError("DISK_WRITE"))]
        for p in self.patches:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in self.patches:
            p.stop()

class RunAndReplayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.lock = Path(self.tmp.name) / "decision_lock.json"
        self.baseline = mock.Mock(return_value={"baseline": True})

    def test_accepted_proposal_double_compiles_and_seals_lock(self):
        fc, rules = frozen("sort_order")
        got = pr.run_phase_sr(fc, baseline_fn=self.baseline, rules_ctx=rules, propose_fn=lambda f: envelope(f, "ok2"), lock_path=self.lock)
        self.assertEqual(("PHASE_R_ACCEPTED", "ok2", 1), (got["outcome"], got["selected_id"], got["phase_s_calls"]))
        sealed = self.lock.read_bytes()
        self.assertEqual(sealed, pr.compile_decision_lock(fc, got))
        self.assertNotIn(b"\r", sealed)
        self.assertEqual(json.loads(sealed)["schema"], pr.LOCK_SCHEMA)
        self.assertEqual([self.lock], list(Path(self.tmp.name).iterdir()))  # PID temp file removed
        self.baseline.assert_not_called()

    def test_nondeterministic_compile_falls_back(self):
        fc, rules = frozen("sort_order")
        got = pr.run_phase_sr(fc, baseline_fn=self.baseline, rules_ctx=rules, propose_fn=lambda f: envelope(f, "ok"),
                              lock_path=self.lock, compile_fn=lambda f, v: os.urandom(8))
        self.assertEqual(("FALLBACK_DETERMINISTIC", ["REPLAY_NOT_BYTE_IDENTICAL"]), (got["outcome"], got["reasons"]))
        self.assertFalse(self.lock.exists())

    def test_disabled_or_crashing_phase_s_uses_baseline(self):
        fc, rules = frozen("crash_hypothesis")
        for propose, reason in ((None, "PHASE_S_DISABLED"), (mock.Mock(side_effect=TimeoutError()), "PHASE_S_FAILED:TimeoutError")):
            got = pr.run_phase_sr(fc, baseline_fn=self.baseline, rules_ctx=rules, propose_fn=propose, lock_path=self.lock)
            self.assertEqual(("FALLBACK_DETERMINISTIC", [reason], {"baseline": True}), (got["outcome"], got["reasons"], got["result"]))

    def test_replay_with_model_imports_blocked_makes_zero_llm_calls(self):
        fc, rules = frozen("cht_term_disambig")
        pr.run_phase_sr(fc, baseline_fn=self.baseline, rules_ctx=rules, propose_fn=lambda f: envelope(f, "ok"), lock_path=self.lock)
        sealed = self.lock.read_bytes()
        # A batch run may have imported a model module already: drop it so the blocker really sees the import.
        saved = {n: sys.modules.pop(n) for n in ("modops_decision_engine", "modops_contracts_leaf") + MODEL_MODULES if n in sys.modules}
        blocker = ModelImportBlocker()
        sys.meta_path.insert(0, blocker)
        try:
            with self.assertRaisesRegex(AssertionError, "MODEL_IMPORT_FORBIDDEN"):
                importlib.import_module("modops_models")
            fresh = importlib.import_module("modops_decision_engine")
            propose = mock.Mock(side_effect=AssertionError("Phase S must not run on replay"))
            for _ in range(2):
                got = fresh.run_phase_sr(fc, baseline_fn=self.baseline, rules_ctx=rules, propose_fn=propose, lock_path=self.lock)
                self.assertEqual(("REPLAYED_LOCK", 0, "ok"), (got["outcome"], got["phase_s_calls"], got["selected_id"]))
            propose.assert_not_called()
            self.assertEqual(sealed, self.lock.read_bytes())
            self.assertFalse(set(MODEL_MODULES) & set(sys.modules))
        finally:
            sys.meta_path.remove(blocker)
            sys.modules.update(saved)

    def test_drifted_state_invalidates_lock(self):
        fc, rules = frozen("crash_hypothesis")
        pr.run_phase_sr(fc, baseline_fn=self.baseline, rules_ctx=rules, propose_fn=lambda f: envelope(f, "ok"), lock_path=self.lock)
        drifted, _ = frozen("crash_hypothesis", dict(STATE, rules_sha256="f" * 64))
        self.assertIn("INPUT_STATE_SHA256_MISMATCH", pr.replay_decision_lock(drifted, self.lock.read_bytes(), rules_ctx=rules)["reasons"])
        got = pr.run_phase_sr(drifted, baseline_fn=self.baseline, rules_ctx=rules, lock_path=self.lock)
        self.assertEqual("FALLBACK_DETERMINISTIC", got["outcome"])
        edited = self.lock.read_bytes().replace(b'"directives": {}', b'"directives": {} ')
        self.assertEqual(["LOCK_BYTES_DRIFT"], pr.replay_decision_lock(fc, edited, rules_ctx=rules)["reasons"])
        self.assertEqual(["LOCK_UNREADABLE"], pr.replay_decision_lock(fc, b"{", rules_ctx=rules)["reasons"])
        no_rules = dict(rules, quarantinable=[])
        self.assertEqual("PHASE_R_REJECTED", pr.replay_decision_lock(fc, self.lock.read_bytes(), rules_ctx=no_rules)["status"])

    def test_property_300_adversarial_envelopes_reject_without_writes(self):
        rng = random.Random(1204)
        bad_ids = {k: [c["id"] for c in domain(k)[0] if not c["id"].startswith("ok")] for k in pr.PHASE_SR_KINDS}
        orders = [["B.esp", "A.esm", "L.esp"] + TAIL, ["A.esm", "B.esp", "L.esp", "Occlusion.esp", "DynDOLOD.esp"] + TAIL[2:],
                  ["A.esm", "L.esp"] + TAIL, ["A.esm", "B.esp"] + [f"F{i}.esp" for i in range(245)] + TAIL, ["A.esm", "B.esp"] + TAIL]
        targets = ["對 %d 傷害", "對 <Alias=Player> 造成 %d 점 傷害。[pagebreak]", "對 <Alias=Player> 造成 %d 點ダメージ。[pagebreak]"]
        mutators = [
            lambda fc, e: e.update(input_state_sha256=pr.compute_input_state_sha256(dict(STATE, loot_masterlist_sha256=H))),
            lambda fc, e: e.update(context_sha256=H), lambda fc, e: e.update(schema="modops.phase-sr-proposal.v0"),
            lambda fc, e: e.update(extra=1), lambda fc, e: e.update(proposals=[]),
            lambda fc, e: e.update(proposals=e["proposals"] * 4), lambda fc, e: e["proposals"][0].update(candidate_id="ghost"),
            lambda fc, e: e["proposals"][0].update(rank="1"), lambda fc, e: e["proposals"][0].update(directives={"script": "x"}),
            lambda fc, e: e.update(proposals=[{"candidate_id": i, "rank": 1, "directives": {}} for i in bad_ids[fc["kind"]][:3]]),
        ]
        sort_mut = [lambda fc, e, o=o: e["proposals"][0].update(directives={"order": o}) for o in orders]
        cht_mut = [lambda fc, e, t=t: e["proposals"][0].update(directives={"target": t}) for t in targets]
        rejected = 0
        for _ in range(300):
            kind = rng.choice(pr.PHASE_SR_KINDS)
            fc, rules = frozen(kind)
            env = envelope(fc, "ok")
            pool = mutators + (sort_mut if kind == "sort_order" else cht_mut if kind == "cht_term_disambig" else [])
            rng.choice(pool)(fc, env)
            with NoWritesGuard():
                got = pr.run_phase_sr(fc, baseline_fn=self.baseline, rules_ctx=rules, propose_fn=lambda f, env=env: env, lock_path=self.lock)
            rejected += got["outcome"] == "FALLBACK_DETERMINISTIC" and got["result"] == {"baseline": True}
        self.assertEqual(300, rejected)
        self.assertEqual([], list(Path(self.tmp.name).iterdir()))

    def test_decision_engine_has_no_model_or_network_imports(self):
        tree = ast.parse(Path(pr.__file__).read_text(encoding="utf-8"))
        self.assertFalse([n for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id in ("eval", "exec", "__import__")])
        self.assertEqual({"json", "os", "re", "struct", "pathlib", "modops_conflicts", "modops_contracts_leaf", "modops_lstring",
                          "modops_shared"}, imported(pr.__file__))
        self.assertFalse(imported(pr.__file__) & {*MODEL_MODULES, "urllib", "http", "modops_translate"})

    def test_leaf_imports_only_re_and_hosts_share_it(self):
        self.assertEqual({"re"}, imported(contracts.__file__))
        self.assertIn("fomod_choice", contracts.PHASE_SR_KINDS)
        self.assertEqual(pr.PHASE_SR_KINDS, contracts.PHASE_SR_KINDS)
        self.assertEqual(("faulting_dll", "formid_owner", "asset_winner"), tuple(a[0] for a in contracts.CRASH_PARSE_ANCHORS))
        self.assertTrue(all(isinstance(a, tuple) and len(a) == 3 for a in contracts.CRASH_PARSE_ANCHORS))
        self.assertIs(pr.contracts, contracts)
        self.assertIs(fs.cc, contracts)
        self.assertIs(tr._TAG, contracts.TAG)  # D3: one placeholder regex for translate and Phase R
        self.assertIs(tr._KANA, contracts.KANA)
        self.assertIs(fs.load_order_master_digest, size.load_order_master_digest)  # D2: one canonical digest

    def test_c1_faulting_dll_anchor_matches_frames_0_to_7(self):
        rx = re.compile(contracts.CRASH_PARSE_ANCHORS[0][2])
        for frame in ("[0]", "[ 0]", "[ 2]", "[7]"):
            with self.subTest(frame):
                self.assertEqual("BadMod.dll", rx.match(f"\t{frame} 0x7FF6A1B2C3D4 BadMod.dll+0012345").group("mod"))
        self.assertIsNone(rx.match("\t[ 8] 0x7FF6A1B2C3D4 Deep.dll+0012345"))
        self.assertIsNone(rx.match("\t[12] 0x7FF6A1B2C3D4 Deep.dll+0012345"))

class KoreanAndSaveLockTests(unittest.TestCase):
    def test_hangul_is_kr_not_other(self):
        for text in ("檔案 저장", "ᄀ", "ㄱ", "ꥠ", "ힰ"):
            self.assertEqual("KR", contracts.script_class(text))
            self.assertTrue(contracts.has_hangul(text))
        self.assertIsNone(contracts.script_class("<font face='가'>龍裔 %s"))
        self.assertEqual(("JA", "CHS", None), (contracts.script_class("ドラゴン"), contracts.script_class("龙", frozenset("龙")),
                                               contracts.script_class("龍")))
        counts = contracts.leak_counts(["龍", "용", "ア", "龙", "가나"], frozenset("龙"))
        self.assertEqual({"korean_left": 2, "japanese_left": 1, "simplified_left": 1}, counts)
        with self.assertRaisesRegex(RuntimeError, "KOREAN_LEFT: 2"):
            fs.script_leak_gate(counts)

    def test_ce5_translate_classify_keeps_hangul_other(self):
        self.assertEqual("OTHER", tr.classify("한국어"))
        self.assertEqual("KR", contracts.script_class("한국어"))

    def test_save_lock_on_any_plugin_removal_direction(self):
        tier1000 = [{"name": "Keep", "plugins": ["Keep.esp"]}, {"name": "Old Patch", "plugins": ["OldPatch.esp"]}]
        upward = [{"name": "Keep"}] + [{"name": f"New {i}"} for i in range(500)]
        same = [{"name": "Keep"}, {"name": "New Patch", "plugins": ["NewPatch.esp"]}]
        downward = [{"name": "Keep"}]
        save = ["keep.esp", "oldpatch.esp"]
        for label, new in (("upward", upward), ("same-tier", same), ("downward", downward)):
            with self.subTest(label):
                self.assertEqual("QUARANTINED_SAVE_LOCK: oldpatch.esp", size.resize_save_lock(tier1000, new, save))
                self.assertIsNone(size.resize_save_lock(tier1000, new, save, allow_save_loss=True))
                self.assertIsNone(size.resize_save_lock(tier1000, new, save, has_saves=False))
        self.assertIsNone(size.resize_save_lock(tier1000, tier1000 + [{"name": "Extra"}], save))
        self.assertIsNone(size.resize_save_lock(tier1000, downward, ["keep.esp"]))
        self.assertEqual("SAVE_PLUGIN_LIST_UNVERIFIED", size.resize_save_lock(tier1000, downward, ["keep.esp"], uncertain=["x.ess"]))

    def test_c5_upward_resize_that_drops_a_save_plugin_is_refused(self):
        old = [{"name": "Keep", "plugins": ["Keep.esp"]}, {"name": "Old Patch", "plugins": ["OldPatch.esp"]}]
        new = [{"name": "Keep", "plugins": ["Keep.esp"]}, {"name": "New Patch", "plugins": ["NewPatch.esp"]}]
        ctx = SimpleNamespace(size=1500, profile_dir=None)
        def resize(saves, after=1500, **kw):
            with mock.patch.object(size, "profile_size", return_value=1000), mock.patch.object(size, "selected_size", return_value=after), \
                    mock.patch("modops.read_catalogue", return_value=old), \
                    mock.patch("modops_saverefs.newest_save_plugin_sets", return_value=saves), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                return size.describe_go_resize(ctx, {}, new, **kw), out.getvalue()
        with self.assertRaisesRegex(modops.ModopsError, "size 1500 would disable save plugins: oldpatch.esp; use go --size 1500"):
            resize(({"oldpatch.esp"}, []))
        with self.assertRaisesRegex(modops.ModopsError, "would disable save plugins: unverified save headers"):
            resize((set(), ["a.ess"]))
        got, out = resize(({"oldpatch.esp"}, []), allow_save_loss=True)
        self.assertEqual((["New Patch"], ["Old Patch"]), (got["enabled"], got["disabled"]))
        self.assertNotIn("UNVERIFIED", out)  # 1500 is the audited VERIFIED_MAX
        out = resize((set(), []), after=2000)[1]
        self.assertIn(f"(UNVERIFIED: above the audited {size.VERIFIED_MAX} tier)", out)

    def test_ess_master_digest_lock(self):
        ess = ["Skyrim.esm", "Update.esm", "Keep.esp"]
        self.assertIsNone(fs.ess_master_lock(ess, ["Skyrim.esm", "update.esm", "New.esp", "Keep.esp"]))
        self.assertEqual("ESS_MASTER_DIGEST_MISMATCH", fs.ess_master_lock(ess, ["Skyrim.esm", "Keep.esp"]))
        self.assertEqual("ESS_MASTER_DIGEST_MISMATCH", fs.ess_master_lock(ess, ["Skyrim.esm", "Keep.esp", "Update.esm"]))
        self.assertEqual(size.load_order_master_digest(["A.esp"]), size.load_order_master_digest(["a.ESP"]))

    def test_formid_changing_esl_ops_lock_active_saves(self):
        save = ["Skyrim.esm", "Patch.esp"]
        for op in ("compact", "merge", "esl_flag"):
            with self.subTest(op):
                self.assertEqual(f"QUARANTINED_SAVE_LOCK: FORMID_{op.upper()} patch.esp",
                                 compact.formid_change_save_lock(["Patch.esp", "Other.esp"], op, save))
                self.assertIsNone(compact.formid_change_save_lock(["Patch.esp"], op, save, allow_save_loss=True))
                self.assertIsNone(compact.formid_change_save_lock(["Patch.esp"], op, save, has_saves=False))
        self.assertIsNone(compact.formid_change_save_lock(["Other.esp"], "compact", save))
        self.assertEqual("SAVE_PLUGIN_LIST_UNVERIFIED", compact.formid_change_save_lock(["Other.esp"], "merge", save, uncertain=["a.ess"]))
        with self.assertRaisesRegex(ValueError, "FORMID_OP_UNKNOWN"):
            compact.formid_change_save_lock(["Patch.esp"], "rename", save)

class GateTests(unittest.TestCase):
    def test_kana_chs_and_glyph_gates(self):
        counts = contracts.leak_counts(["龍", "ア", "龙"], frozenset("龙"))
        with self.assertRaisesRegex(RuntimeError, "KANA_LEFT: 1"):
            fs.script_leak_gate(counts)
        with self.assertRaisesRegex(RuntimeError, "SIMPLIFIED_LEFT: 1"):
            fs.script_leak_gate(dict(counts, japanese_left=0))
        with self.assertRaisesRegex(RuntimeError, "KOREAN_LEFT: 1"):
            fs.script_leak_gate(dict(counts, korean_left=1))
        self.assertIsNone(fs.script_leak_gate({"korean_left": 0, "japanese_left": 0, "simplified_left": 0}))
        glyphs = frozenset("龍裔造成點傷害的")
        self.assertIsNone(fs.font_glyph_gate(["龍裔 <font face='$Ｘ'> %d", "造成[pagebreak]傷害"], glyphs))
        with self.assertRaisesRegex(RuntimeError, "CHT_GLYPH_MISSING: 2 glyphs: 劍盾"):
            fs.font_glyph_gate(["龍裔的劍", "盾"], glyphs)
        with self.assertRaisesRegex(RuntimeError, "CHT_GLYPH_MISSING"):
            fs.font_glyph_gate(["龍"], frozenset())  # no table: fail closed
        self.assertEqual(["劍"], contracts.missing_glyphs("<b>劍</b> %s", glyphs))

    def test_default_simplified_set_excludes_tw_valid_characters(self):
        self.assertTrue({"点", "伤", "龙"} <= tr.SIMPLIFIED_ONLY)
        self.assertFalse({"龍", "點", "傷", "的"} & tr.SIMPLIFIED_ONLY)

    def test_final_scan_reports_leaks_and_missing_glyphs(self):
        texts = [("Skyrim.esm", i, "WEAP", "FULL", 0, t.encode("utf-8")) for i, t in enumerate(("龍裔", "검", "点"))]
        plugin = {"name": "X.esp", "mod": "X", "path": "X.esp", "record": {"texts": texts, "records": [t[:2] for t in texts]}}
        sc = SimpleNamespace(gaps=[], parsed=[plugin], fill_record_winners={}, winners={}, providers={}, strings=None)
        scan = lambda sc, **kw: fs.verify_final_winners(SimpleNamespace(profile="P"), scan=sc, allowlist_path="missing.json", **kw)
        got = scan(sc, glyphs=frozenset("龍"))
        self.assertEqual((1, 1), (got["counts"]["korean_left"], got["counts"]["simplified_left"]))
        self.assertFalse(got["ok"])
        self.assertEqual(["KOREAN_LEFT: 1 winning strings leak", "CHT_GLYPH_MISSING: 3 glyphs: 点裔검"], got["gate_problems"])
        self.assertEqual(["KOREAN_LEFT: 1 winning strings leak"], scan(sc)["gate_problems"])  # no glyph table: glyph gate off
        self.assertEqual([], scan(SimpleNamespace(**{**vars(sc), "parsed": []}))["gate_problems"])

class CompactionTests(unittest.TestCase):
    def test_touched_tools_stay_compact(self):
        for name in ("modops_contracts_leaf", "modops_decision_engine", "modops_finalscan", "modops_translate", "modops_size", "modops_compact"):
            data = (TOOLS / f"{name}.py").read_bytes()
            with self.subTest(name):
                self.assertNotIn(b"\r", data)
                self.assertLess(len(data) / len(data.splitlines()), 85.0)
