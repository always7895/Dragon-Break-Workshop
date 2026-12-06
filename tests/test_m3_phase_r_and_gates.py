"""M3 Part B offline tests: Phase R verifier and lock replay, CHT codec leaf, KR/JA/CHS/glyph gates and save locks."""
import ast
import builtins
import contextlib
import importlib
import io
import json
import os
import random
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import modops  # noqa: E402
import modops_compact as compact  # noqa: E402
import modops_contracts_leaf as contracts  # noqa: E402
import modops_decision_engine as pr  # noqa: E402
import modops_finalscan as fs  # noqa: E402
import modops_size as size  # noqa: E402
import modops_translate as tr  # noqa: E402

MODEL_MODULES = ("modops_models", "modops_model_translate")
TAIL = ["DynDOLOD.esp", "Occlusion.esp", "ModOps - Conflict Patch.esp", "ModOps - Classic MCM Globals.esp"]
BASE = ["A.esm", "B.esp", "L.esp"] + TAIL
SRC = "Deal %d damage to <Alias=Player>.[pagebreak]"
GOOD_CHT = "對 <Alias=Player> 造成 %d 點傷害。[pagebreak]"
STATE = {"plugins_txt_rows": BASE, "loadorder_txt_rows": BASE, "winning_plugin_sha256_map": {"B.esp": "b" * 64},
         "loot_masterlist_sha256": "c" * 64, "rules_sha256": "d" * 64}
H = "a" * 64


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


if __name__ == "__main__":
    unittest.main()
