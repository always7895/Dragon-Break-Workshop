"""S3-1b planner/acquirer slices: synthetic captures/archives only.

The v1 golden was captured before editing modops.py, after byte comparison with
`git show 290ff393:tools/modops.py`. Only sha256_file's planner hash was stubbed
before plan_id derivation. Manifest/receipt serialization goldens are in
 test_modops_autonomy_goldens.py. Synthetic install/audit checks are not runtime qualification.
"""
import contextlib
import copy
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from mo2fixture import make_mo2, modops, run
from test_modops_newplan import base_catalogue, codes, hardware, plan, reasons, request as v1_request, tree
from test_modops_autonomy_synth_rules import archive, capture, gate, raw, request, syn
from test_modops_autonomy_synth import ROOT, s, sha

autonomy = modops.toolkit_sibling("autonomy")
POLICY_BYTES, POLICY = autonomy.load_policy(ROOT / autonomy.POLICY_PATH)
GOLDEN = Path(__file__).parent / "fixtures/autonomy-s3-1b-v1-plan.json"


def bundle(req=None, captures=None, archives=None, gates=None):
    req = request() if req is None else req
    captures = [capture()] if captures is None else captures
    archives = [archive(i + 1) for i in range(len(captures))] if archives is None else archives
    sources, rows = {}, []
    for i, (src, arc) in enumerate(zip(captures, archives)):
        digest = sha(raw(src))
        sources[digest] = raw(src)
        rows.append({"id": src["intake"]["id"], "intake": src["intake"], "source_ref": digest,
                     "archive_facts": arc, "gate": gates[i] if gates else gate(arc, src, POLICY_BYTES)})
    facts = {"schema": syn.FACTS_SCHEMA, "captured_on": "2026-10-07", "policy_sha256": sha(POLICY_BYTES),
             "request_sha256": sha(raw(req)), "sources": [{"file": f"source-{i}.json", "sha256": h} for i, h in enumerate(sources)],
             "candidates": rows}
    doc = syn.decode(syn.synthesize(raw(facts), sources, POLICY_BYTES, raw(req)))
    return doc, facts, sources, req


def solve(doc, req, facts):
    return modops.plan_new_modlist(doc["catalogue"], {c["id"]: c for c in doc["candidates"]}, modops.plan_request(req),
                                  modops.plan_hardware(hardware()), {"sources": {"sha256": sha(raw(facts["sources"]))}})


def snapshot(honoured=True, digest=None):
    return {"policy_sha256": digest or sha(POLICY_BYTES),
            "code_paths": {"automated_review": {"configured": honoured, "honoured": honoured, "reason": "synthetic"}}}


class PlannerTests(unittest.TestCase):
    def test_v1_bytes_match_captured_base_golden(self):
        golden = GOLDEN.read_bytes()
        self.assertEqual(sha(golden), "959e88beb82e868732ea70b7c5cc50f3bd576bf872ffaf76bffce33481d544bd")
        with mock.patch.object(modops, "sha256_file", return_value="0" * 64):
            actual = plan(base_catalogue(), v1_request(["weather", "interface"], ["sound"]))
        self.assertEqual(modops.plan_json_bytes(actual), golden)
        self.assertNotIn("review", actual)
        self.assertNotIn("facts", actual["inputs"])
        self.assertNotIn("sources", actual["inputs"])

    def test_selected_ranking_bindings_dates_and_honest_gaps(self):
        arc = archive()
        arc["lod_grass_unmodelled"] = True
        doc, f, _, req = bundle(archives=[arc])
        p = solve(doc, req, f)
        self.assertEqual(p["status"], "SELECTED")
        self.assertEqual(p["selected"][0]["ranking"], doc["candidates"][0]["ranking"])
        self.assertEqual(p["assumptions"]["ranking_order"], ["compatibility_recorded", "recorded_conflicts", "zh_tw_evidence"])
        self.assertEqual(p["catalogue"], {"id": doc["catalogue"]["id"], "qualification": "automated-policy", "generated_on": "2026-10-07"})
        self.assertEqual(p["review"], {"kind": "automated-policy", "trial_only": True, "policy_sha256": sha(POLICY_BYTES),
                         "facts_sha256": sha(raw(f)), "sources_sha256": sha(raw(f["sources"])),
                         "synthesizer_sha256": sha(Path(syn.__file__).read_bytes())})
        gap_codes = {v.split(":")[0] for v in p["gaps"]}
        self.assertTrue(set(doc["catalogue"]["gaps"]) <= gap_codes)
        self.assertIn("LOD_GRASS_UNMODELLED", gap_codes)
        self.assertNotIn("CATALOGUE_UNREVIEWED", gap_codes)
        self.assertNotIn("CATALOGUE_REVIEW_DECLARED", gap_codes)
        self.assertIn("content-byte accounting", p["stages"][-1]["detail"])
        self.assertIn("not a runtime memory measurement", p["resource_totals"]["basis"])
        self.assertFalse(p["authorizes_download_or_install"])

    def test_equal_facts_block_without_a_request_pin(self):
        doc, f, _, req = bundle(captures=[capture(1), capture(2)])
        p = solve(doc, req, f)
        self.assertEqual(codes(p), ["AMBIGUOUS_CHOICE"])
        self.assertEqual(p["selected"], [])
        self.assertIn("equal automated-policy facts; resolve with an owner pin or the tied candidates are excluded", p["blocked"][0]["detail"])
        self.assertNotIn("reviewed scores", p["blocked"][0]["detail"])
        for chosen in ("nexus.1.10", "nexus.2.20"):
            pinned = dict(req, pins=[{"category": "textures", "candidate": chosen}])
            self.assertEqual(solve(doc, pinned, f)["install_order"], [chosen])
        self.assertEqual(req["pins"], [])  # no solver-generated pin, even after repeated calls

    def test_automated_tie_storm_exhausts_search_limit(self):
        doc, f, _, req = bundle(captures=[capture(i) for i in range(1, 21)], req=dict(request(), search_limit=5))
        p = solve(doc, req, f)
        self.assertEqual(codes(p), ["SEARCH_LIMIT_REACHED"])
        self.assertEqual(p["search"]["attempts"], 5)
        self.assertEqual(p["selected"], [])
        self.assertIn("a plan was found", p["blocked"][0]["detail"])

    def test_equal_rank_minimal_set_dominance_only_drops_supersets(self):
        for broad in (1, 2):
            caps = [capture(1), capture(2)]
            caps[broad - 1]["intake"]["categories"] = ["textures", "other"]
            doc, f, _, req = bundle(req=dict(request(), required_categories=["textures", "other"]), captures=caps)
            p = solve(doc, req, f)
            self.assertEqual(p["install_order"], [f"nexus.{broad}.{broad * 10}"])
            self.assertTrue(reasons(p, f"nexus.{3 - broad}.{(3 - broad) * 10}")[0].startswith("EQUAL_RANK_NOT_NEEDED:"))
            self.assertEqual(p["search"]["tie_check"], {"complete_plans": 2, "candidate_sets": 2})

    def test_recorded_conflicts_rank_before_id_and_explain_first_difference(self):
        arcs = [archive(i) for i in (1, 2, 3)]
        arcs[2]["installed_paths"] = arcs[0]["installed_paths"][:]
        caps = [capture(i) for i in (1, 2, 3)]
        caps[2]["intake"]["categories"] = ["unrequested"]
        doc, f, _, req = bundle(captures=caps, archives=arcs)
        p = solve(doc, req, f)
        self.assertEqual(p["install_order"], ["nexus.2.20"])
        self.assertIn("recorded_conflicts 0 preferred to 1", " ".join(reasons(p, "nexus.1.10")))

    def test_factual_rank_key_order_without_inventing_scores(self):
        # Pure-key unit test, not admission evidence: S3's synthesizer only emits compatibility=false/zh_tw=none.
        doc, f, _, req = bundle(captures=[capture(1), capture(2)])
        for field, better, worse in (("compatibility_recorded", True, False),
                                     ("recorded_conflicts", 0, 1), ("zh_tw_evidence", "official", "community"),
                                     ("zh_tw_evidence", "community", "none")):
            changed = copy.deepcopy(doc)
            changed["candidates"][0]["ranking"][field] = worse
            changed["candidates"][1]["ranking"][field] = better
            p = solve(changed, req, f)
            self.assertEqual(p["install_order"], ["nexus.2.20"])
            self.assertIn(field, " ".join(reasons(p, "nexus.1.10")))

    def test_excluded_id_is_ineligible_not_missing_for_category_pin_or_exclude(self):
        src, arc = capture(), archive()
        excluded_gate = gate(arc, src, POLICY_BYTES)
        excluded_gate.update(verdict="EXCLUDE", reasons=["CODE_CONTENT"])
        for kwargs in ({}, {"pins": [{"category": "textures", "candidate": "nexus.1.10"}]}, {"exclude": ["nexus.1.10"]}):
            doc, f, _, req = bundle(req=dict(request(), **kwargs), gates=[excluded_gate])
            before = copy.deepcopy(doc)
            p = solve(doc, req, f)
            self.assertEqual(codes(p), ["CATEGORY_NO_ELIGIBLE_CANDIDATE"])
            self.assertIn("CODE_CONTENT", p["blocked"][0]["detail"])
            self.assertTrue(reasons(p, "nexus.1.10")[0].startswith("CODE_CONTENT:"))
            self.assertEqual(doc, before)

    def test_excluded_rows_do_not_break_search_with_an_eligible_alternative(self):
        caps, arcs = [capture(1), capture(2)], [archive(1), archive(2)]
        gates = [gate(a, c, POLICY_BYTES) for a, c in zip(arcs, caps)]
        gates[0].update(verdict="EXCLUDE", reasons=["SCAN_NOT_CLEAN"])
        doc, f, _, req = bundle(captures=caps, archives=arcs, gates=gates)
        p = solve(doc, req, f)
        self.assertEqual(p["install_order"], ["nexus.2.20"])
        self.assertTrue(reasons(p, "nexus.1.10")[0].startswith("SCAN_NOT_CLEAN:"))


class PlannerCommandTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.output = self.root / "output"
        self.seal_argv = []  # missing-input and disabled-path cases intentionally have no seal
        self.catalogue = self.root / "candidates.json"
        self.facts = self.root / "facts.json"
        self.req = self.root / "request.json"
        self.hw = self.root / "hardware.json"
        self.sources = self.root / "sources"
        self.sources.mkdir()
        self.mo2 = make_mo2(self.root / "mo2", profiles={"Fresh": {"modlist": "# empty\r\n"}})
        self.write_inputs(*bundle())

    def write_inputs(self, doc, f, sources, req):
        self.catalogue.write_bytes(raw(doc))
        self.facts.write_bytes(raw(f))
        self.req.write_bytes(raw(req))
        self.hw.write_bytes(raw(hardware()))
        for ref in f["sources"]:
            (self.sources / ref["file"]).write_bytes(sources[ref["sha256"]])

    def argv(self):
        return ["--report", str(self.output / "report.json"), "plan-new-modlist", "--candidates", str(self.catalogue),
                "--request", str(self.req), "--hardware", str(self.hw), "--target-mo2", str(self.mo2),
                "--facts", str(self.facts), "--sources", str(self.sources), "--out", str(self.output / "plan.json")]

    def invoke(self, state=None, argv=None):
        err = io.StringIO()
        self.error_codes = []
        original = modops.StageReport.record_error
        def record(stage, exc):
            self.error_codes.append(exc.code)
            return original(stage, exc)
        with mock.patch.object(autonomy, "status", return_value=state or snapshot()) as observed, \
                mock.patch.object(autonomy, "enabled", side_effect=AssertionError("do not take another snapshot")), \
                mock.patch.object(modops.StageReport, "record_error", record), contextlib.redirect_stderr(err):
            code = run(self.argv() if argv is None else argv)
        self.assertEqual(observed.call_count, 1)
        return code, err.getvalue()

    def refusal(self, expected, state=None, argv=None, exit_code=1):
        before = tree(self.root)
        code, err = self.invoke(state, argv)
        self.assertEqual(code, exit_code, err)
        self.assertEqual(self.error_codes, [expected], err)
        self.assertEqual(tree(self.root), before)
        self.assertFalse(self.output.exists())

    def test_disabled_precedes_bad_policy_and_missing_inputs_and_creates_nothing(self):
        self.catalogue.write_bytes(raw({"schema": syn.SCHEMA, "catalogue": {"policy_sha256": "f" * 64}}))
        self.req.unlink()
        self.facts.unlink()
        with mock.patch.object(syn, "validate_automated", side_effect=AssertionError("must not recompute")):
            self.refusal("AUTONOMY_DISABLED", snapshot(False), exit_code=3)

    def test_policy_mismatch_precedes_missing_facts_and_recomputation(self):
        self.facts.unlink()
        with mock.patch.object(syn, "validate_automated", side_effect=AssertionError("must not recompute")):
            self.refusal("AUTONOMY_POLICY_MISMATCH", snapshot(digest="f" * 64), exit_code=3)

    def test_policy_change_after_snapshot_refuses_before_writers(self):
        with mock.patch.object(autonomy, "load_policy", return_value=(POLICY_BYTES + b"\n", POLICY)):
            self.refusal("AUTONOMY_POLICY_MISMATCH", exit_code=3)

    def test_missing_facts_option_refuses(self):
        argv = self.argv()
        pos = argv.index("--facts")
        del argv[pos:pos + 2]
        self.refusal("AUTOMATED_INPUT_INVALID", argv=argv)

    def test_catalogue_edit_fails_exact_recomputation(self):
        doc = json.loads(self.catalogue.read_bytes())
        doc["candidates"][0]["name"] += " edited"
        self.catalogue.write_bytes(raw(doc))
        self.refusal("AUTOMATED_CATALOGUE_NOT_REPRODUCED")

    def test_facts_sources_request_and_synthesizer_are_bound(self):
        for what, code in ((self.facts, "AUTOMATED_FACTS_MISMATCH"),
                           (self.sources / "source-0.json", "AUTOMATED_SOURCE_MISMATCH"),
                           (self.req, "AUTOMATED_REQUEST_MISMATCH")):
            original = what.read_bytes()
            what.write_bytes(original + b"\n")
            self.refusal(code)
            what.write_bytes(original)
        doc = json.loads(self.catalogue.read_bytes())
        doc["catalogue"]["synthesizer_sha256"] = "e" * 64
        self.catalogue.write_bytes(raw(doc))
        self.refusal("AUTOMATED_SYNTHESIZER_MISMATCH")

    def test_invalid_capture_paths_are_refused_before_reading_them(self):
        f = json.loads(self.facts.read_bytes())
        f["sources"][0]["file"] = "../outside.json"
        self.facts.write_bytes(raw(f))
        self.refusal("AUTOMATED_INPUT_INVALID")

    def test_outputs_cannot_overwrite_facts_captures_or_capture_directory(self):
        for label, dest in (("--out", self.facts), ("--report", self.facts),
                            ("--out", self.sources / "source-0.json"), ("--report", self.sources / "new.json")):
            with self.subTest(label=label, dest=dest):
                argv = self.argv()
                argv[argv.index(label) + 1] = str(dest)
                # An unsafe --out may still yield the previously authorized safe report (existing v1 contract).
                if label == "--out" and dest == self.facts:
                    argv[argv.index("--report") + 1] = str(self.facts)
                self.refusal("PLAN_OUTPUT_UNSAFE", argv=argv)

    def test_exact_catalogue_and_inputs_read_once_then_used_not_reopened(self):
        original = syn.validate_automated
        def validate(*args):
            result = original(*args)
            self.catalogue.write_bytes(b"not a catalogue anymore")
            return result
        expected = sha(self.catalogue.read_bytes())
        with mock.patch.object(syn, "validate_automated", side_effect=validate) as checked:
            code, err = self.invoke()
        self.assertEqual(code, 0, err)
        checked.assert_called_once()
        p = json.loads((self.output / "plan.json").read_bytes())
        self.assertEqual(p["inputs"]["candidates"]["sha256"], expected)

    def test_quarantined_archive_to_facts_synthesis_and_plan_in_mo2fixture(self):
        quarantine = self.root / "quarantine"
        quarantine.mkdir()
        (quarantine / s.MARKER).write_bytes(b"synthetic owned quarantine")
        work = self.root / "facts-work"
        work.mkdir()
        limits = modops.ni_default_limits()
        limits.reserve = 0
        path = quarantine / "mod-1-10.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("textures/unique.dds", b"synthetic texture bytes")
        arc = s.archive_facts(path, "zip", POLICY, work=work, limits=limits)
        self.assertEqual(arc["reasons"], [])
        src = capture()
        g = gate(arc, src, POLICY_BYTES)
        g["facts"]["md5"] = hashlib.md5(path.read_bytes()).hexdigest()
        doc, f, captures, req = bundle(captures=[src], archives=[arc], gates=[g])
        self.write_inputs(doc, f, captures, req)
        target_before = tree(self.mo2)
        with mock.patch.object(syn, "validate_automated", wraps=syn.validate_automated) as checked:
            code, err = self.invoke()
        self.assertEqual(code, 0, err)
        checked.assert_called_once()
        p = json.loads((self.output / "plan.json").read_bytes())
        self.assertEqual(p["status"], "SELECTED")
        self.assertEqual(p["inputs"]["facts"]["sha256"], sha(raw(f)))
        self.assertEqual(p["inputs"]["sources"]["sha256"], sha(raw(f["sources"])))
        self.assertEqual(p["review"]["kind"], "automated-policy")
        self.assertEqual(p["acquisition"][0]["hash_trust"], "nexus-identity")
        self.assertEqual(tree(self.mo2), target_before)
        self.assertEqual(s.archive_facts(path, "zip", POLICY, work=work, limits=limits), arc)
        # Downstream admission is deliberately NOT enabled by this planner slice.
        with self.assertRaises(modops.ModopsError):
            modops.plan_candidates(doc)

    def test_v1_never_queries_autonomy_or_emits_review(self):
        from test_modops_newplan import catalogue
        self.catalogue.write_bytes(raw(catalogue(base_catalogue())))
        self.req.write_bytes(raw(v1_request(["weather", "interface"])))
        argv = self.argv()
        for label in ("--facts", "--sources"):
            pos = argv.index(label)
            del argv[pos:pos + 2]
        with mock.patch.object(autonomy, "status", side_effect=AssertionError("v1 must not query enablement")):
            self.assertEqual(run(argv), 0)
        p = json.loads((self.output / "plan.json").read_bytes())
        self.assertNotIn("review", p)
        self.assertNotIn("facts", p["inputs"])
        self.assertNotIn("sources", p["inputs"])


class AcquireCommandTests(unittest.TestCase):
    setUp = PlannerCommandTests.setUp
    write_inputs = PlannerCommandTests.write_inputs
    invoke = PlannerCommandTests.invoke
    refusal = PlannerCommandTests.refusal

    def argv(self):
        return ["--report", str(self.output / "report.json"), "acquire-new-modlist", "--plan", str(self.root / "plan.json"),
                "--candidates", str(self.catalogue), "--request", str(self.req), "--hardware", str(self.hw),
                "--target-mo2", str(self.mo2), "--facts", str(self.facts), "--sources", str(self.sources),
                "--manifest", str(self.output / "manifest.json"), "--cache", str(self.root / "cache"), "--execute",
                "--min-free-mib", "0", "--local", str(self.root / "quarantine"), *self.seal_argv]

    def prepare(self, required_only=False):
        quarantine = self.root / "quarantine"
        quarantine.mkdir()
        (quarantine / s.MARKER).write_bytes(b"synthetic owned quarantine")
        work = self.root / "facts-work"
        work.mkdir()
        self.archive = quarantine / "mod-1-10.zip"
        with zipfile.ZipFile(self.archive, "w") as z:
            z.writestr("textures/unique.dds", b"synthetic texture bytes")
            if required_only:
                z.writestr("fomod/ModuleConfig.xml", '<config><moduleName>Required</moduleName><requiredInstallFiles>'
                           '<folder source="textures" destination="textures" /></requiredInstallFiles></config>')
        limits = modops.ni_default_limits()
        limits.reserve = 0
        arc = s.archive_facts(self.archive, "zip", POLICY, work=work, limits=limits)
        src = capture()
        g = gate(arc, src, POLICY_BYTES)
        g["facts"]["md5"] = hashlib.md5(self.archive.read_bytes()).hexdigest()
        self.write_inputs(*bundle(captures=[src], archives=[arc], gates=[g]))
        args = PlannerCommandTests.argv(self)
        args[args.index("--out") + 1] = str(self.root / "plan.json")
        args[args.index("--report") + 1] = str(self.root / "plan-report.json")
        with mock.patch.object(autonomy, "status", return_value=snapshot()), \
                mock.patch.object(autonomy, "enabled", return_value=True):
            self.assertEqual(run(args), 0)
        from test_modops_plan_seal import SyntheticSeal
        self.seal = SyntheticSeal(self, self.root)
        paths = {"plan": self.root / "plan.json", "candidates": self.catalogue, "request": self.req,
                 "hardware": self.hw, "facts": self.facts, "sources": self.sources}
        with mock.patch.object(autonomy, "status", return_value=snapshot()), \
                mock.patch.object(autonomy, "enabled", return_value=True):
            self.seal.create(paths, target=self.mo2, trial="Automated", context=self.seal.automated_context(paths), policy=POLICY)
        self.seal_argv = self.seal.argv
        self.assertFalse(self.output.exists())

    def shape_only_seal(self):
        # S6a: the CLI refuses a missing seal before the capability gate. These cases pin the order of the
        # LATER gates, so they carry a well-formed but unverified seal; no stage ever accepts it as proof.
        self.seal_argv = ["--sealed-root", str(self.root / "no-such-seal-root"), "--seal-sha256", "a" * 64]

    def test_disabled_precedes_missing_plan_policy_and_facts_with_no_writes(self):
        self.shape_only_seal()
        self.catalogue.write_bytes(raw({"schema": syn.SCHEMA, "catalogue": {"policy_sha256": "f" * 64}}))
        self.facts.unlink()
        with mock.patch.object(syn, "validate_automated", side_effect=AssertionError("must not recompute")):
            self.refusal("AUTONOMY_DISABLED", snapshot(False), exit_code=3)

    def test_policy_mismatch_precedes_missing_inputs_and_writers(self):
        self.shape_only_seal()
        self.facts.unlink()
        with mock.patch.object(syn, "validate_automated", side_effect=AssertionError("must not recompute")):
            self.refusal("AUTONOMY_POLICY_MISMATCH", snapshot(digest="f" * 64), exit_code=3)

    def test_policy_drift_and_missing_facts_option_write_nothing(self):
        self.shape_only_seal()
        with mock.patch.object(autonomy, "load_policy", return_value=(POLICY_BYTES + b"\n", POLICY)):
            self.refusal("AUTONOMY_POLICY_MISMATCH", exit_code=3)
        args = self.argv()
        i = args.index("--facts")
        del args[i:i + 2]
        self.refusal("AUTOMATED_INPUT_INVALID", argv=args)

    def test_recomputation_failure_precedes_every_writer_and_cache(self):
        self.prepare()
        for path, expected in ((self.facts, "AUTOMATED_FACTS_MISMATCH"), (self.req, "AUTOMATED_REQUEST_MISMATCH"),
                               (self.sources / "source-0.json", "AUTOMATED_SOURCE_MISMATCH")):
            original = path.read_bytes()
            path.write_bytes(original + b"\n")
            self.refusal(expected)
            path.write_bytes(original)
        doc = json.loads(self.catalogue.read_bytes())
        doc["candidates"][0]["name"] += " edited"
        self.catalogue.write_bytes(raw(doc))
        self.refusal("AUTOMATED_CATALOGUE_NOT_REPRODUCED")

    def test_capture_inputs_are_protected_from_outputs_and_cache(self):
        self.prepare()
        for label, dest in (("--report", self.facts), ("--report", self.sources / "source-0.json"),
                            ("--report", ROOT / autonomy.POLICY_PATH), ("--manifest", self.sources / "new.json"),
                            ("--cache", self.sources), ("--cache", self.sources.parent), ("--cache", self.sources / "nested")):
            args = self.argv()
            args[args.index(label) + 1] = str(dest)
            self.refusal("ACQUIRE_OUTPUT_UNSAFE", argv=args)

    def test_quarantine_facts_synthesis_plan_acquire_and_cached_replay(self):
        self.prepare()
        target_before = tree(self.mo2)
        with mock.patch.object(modops, "acquire_get", side_effect=AssertionError("network forbidden")), \
                mock.patch.object(syn, "validate_automated", wraps=syn.validate_automated) as checked:
            code, err = self.invoke()
        self.assertEqual(code, 0, err)
        checked.assert_called_once()
        man = json.loads((self.output / "manifest.json").read_bytes())
        p = json.loads((self.root / "plan.json").read_bytes())
        self.assertEqual(man["status"], "COMPLETE")
        self.assertEqual(man["review_kind"], "automated-policy")
        self.assertEqual(man["inputs"], p["inputs"])
        self.assertEqual(man["items"][0]["hash_trust"], "nexus-identity")
        self.assertEqual(man["items"][0]["origin"], "local")
        self.assertIn("automated-policy, not human or owner review", man["gaps"][0])
        self.assertIn("quality, stability, performance and integration are UNASSESSED_AUTOMATED", man["gaps"][0])
        self.assertNotIn("the owner review", raw(man).decode())
        cached = Path(man["cache"]["root"]) / man["items"][0]["path"]
        self.assertEqual(cached.read_bytes(), self.archive.read_bytes())
        self.assertEqual(tree(self.mo2), target_before)
        self.archive.unlink()
        with mock.patch.object(modops, "acquire_get", side_effect=AssertionError("network forbidden")):
            self.assertEqual(self.invoke()[0], 0)
        replay = json.loads((self.output / "manifest.json").read_bytes())
        self.assertEqual(replay["items"][0]["origin"], "cache")
        self.assertEqual(replay["inputs"], man["inputs"])

    def test_nexus_present_does_not_request_entitlement_or_network(self):
        self.prepare()
        self.archive.unlink()
        with mock.patch.object(modops, "acquire_get", side_effect=AssertionError("network forbidden")), \
                mock.patch.object(modops, "nexus_api_key", side_effect=AssertionError("credentials forbidden")):
            code, err = self.invoke()
        self.assertEqual(code, 3, err)
        man = json.loads((self.output / "manifest.json").read_bytes())
        self.assertEqual(man["status"], "INCOMPLETE")
        self.assertEqual(man["items"][0]["code"], "ACQUIRE_ROUTE_NOT_ALLOWED")
        self.assertEqual(man["install_inputs"], [])

    def test_input_change_after_recomputation_refuses_before_publication(self):
        self.prepare()
        original = self.catalogue.read_bytes()
        validate = syn.validate_automated
        def changed(*args):
            result = validate(*args)
            self.catalogue.write_bytes(b"changed after retained read")
            return result
        with mock.patch.object(syn, "validate_automated", side_effect=changed):
            code, err = self.invoke()
        self.assertEqual(code, 1, err)
        self.assertEqual(self.error_codes, ["PLAN_SEAL_PROJECTION_MISMATCH"], err)
        self.assertFalse((self.root / "cache").exists())
        self.assertFalse(self.output.exists())
        self.catalogue.write_bytes(original)
        code, err = self.invoke()
        self.assertEqual(code, 1, err)
        self.assertEqual(self.error_codes, ["PLAN_SEAL_INVALIDATED"], err)
        self.assertFalse((self.root / "cache").exists())
        self.assertFalse(self.output.exists())

    def test_stale_plan_never_creates_cache_or_manifest(self):
        self.prepare()
        self.hw.write_bytes(self.hw.read_bytes() + b"\n")
        code, err = self.invoke()
        self.assertEqual(code, 1, err)
        self.assertEqual(self.error_codes, ["PLAN_SEAL_PROJECTION_MISMATCH"])
        self.assertFalse((self.root / "cache").exists())
        self.assertFalse((self.output / "manifest.json").exists())
        self.assertFalse((self.output / "report.json").exists())

    def test_sealed_plan_from_another_tool_build_retains_stale_finding(self):
        self.prepare()
        with mock.patch.object(modops, "sha256_file", return_value="0" * 64):
            code, err = self.invoke()
        self.assertEqual(code, 1, err)
        self.assertEqual(self.error_codes, ["ACQUIRE_PLAN_STALE"], err)
        self.assertFalse((self.root / "cache").exists())
        self.assertFalse(self.output.exists())


class InstallAuditTests(unittest.TestCase):
    setUp = PlannerCommandTests.setUp
    write_inputs = PlannerCommandTests.write_inputs
    invoke = PlannerCommandTests.invoke
    refusal = PlannerCommandTests.refusal

    def argv(self):
        return ["--report", str(self.output / "report.json"), "install-new-modlist", "--plan", str(self.root / "plan.json"),
                "--manifest", str(self.root / "manifest.json"), "--candidates", str(self.catalogue), "--request", str(self.req),
                "--hardware", str(self.hw), "--target-mo2", str(self.mo2), "--facts", str(self.facts),
                "--sources", str(self.sources), "--trial", "Automated", "--execute", "--min-free-mib", "0", *self.seal_argv]

    def prepare(self, required_only=False):
        AcquireCommandTests.prepare(self, required_only)
        args = AcquireCommandTests.argv(self)
        args[args.index("--manifest") + 1] = str(self.root / "manifest.json")
        args[args.index("--report") + 1] = str(self.root / "acquire-report.json")
        self.assertEqual(self.invoke(argv=args)[0], 0)
        self.man = json.loads((self.root / "manifest.json").read_bytes())
        self.cached = Path(self.man["cache"]["root"]) / self.man["items"][0]["path"]

    def install(self):
        with mock.patch.object(modops, "require_tools_closed"):
            code, err = self.invoke()
        self.assertEqual(code, 0, err)
        self.receipt_path = next((self.mo2 / "modops/new-installs").glob("*/receipt.json"))
        self.receipt = json.loads(self.receipt_path.read_bytes())
        return self.receipt

    def audit_argv(self):
        return ["--report", str(self.root / "audit-output/report.json"), "audit-new-trial", "--target-mo2", str(self.mo2),
                "--receipt", str(self.receipt_path), "--plan", str(self.root / "plan.json"), "--candidates", str(self.catalogue),
                "--request", str(self.req), "--facts", str(self.facts), "--sources", str(self.sources)]

    test_disabled_precedes_missing_plan_policy_and_facts_with_no_writes = AcquireCommandTests.test_disabled_precedes_missing_plan_policy_and_facts_with_no_writes
    test_policy_mismatch_precedes_missing_inputs_and_writers = AcquireCommandTests.test_policy_mismatch_precedes_missing_inputs_and_writers
    shape_only_seal = AcquireCommandTests.shape_only_seal
    test_policy_drift_and_missing_facts_option_write_nothing = AcquireCommandTests.test_policy_drift_and_missing_facts_option_write_nothing
    test_recomputation_failure_precedes_every_writer_and_cache = AcquireCommandTests.test_recomputation_failure_precedes_every_writer_and_cache

    def test_pipeline_through_install_and_audit_including_required_only(self):
        self.prepare(required_only=True)
        prior = tree(self.mo2 / "profiles/Fresh")
        r = self.install()
        p = json.loads((self.root / "plan.json").read_bytes())
        self.assertEqual(r["review"], p["review"])
        self.assertEqual(r["inputs"], p["inputs"])
        self.assertEqual(r["mods"][0]["fomod"], "required-only")
        self.assertEqual(r["mods"][0]["choices"], [])
        self.assertEqual(tree(self.mo2 / "profiles/Fresh"), prior)
        wording = next(g for g in r["gaps"] if g.startswith("CATALOGUE_REVIEW_DECLARED:"))
        self.assertIn("automated-policy, not human or owner review", wording)
        self.assertIn("quality, stability, performance and integration are UNASSESSED_AUTOMATED", wording)
        self.assertNotIn("the owner review", raw(r).decode())
        self.assertEqual(modops.audit_receipt_problem(r, self.mo2.resolve(), r["install_id"]),
                         "is automated-policy trial evidence; only an enabled automated audit may consume it")
        self.assertIsNone(modops.audit_receipt_problem(r, self.mo2.resolve(), r["install_id"], allow_automated=True))
        plain_args = SimpleNamespace(target_mo2=str(self.mo2), receipt=str(self.receipt_path))
        with self.assertRaises(modops.ModopsError) as refused, \
                mock.patch.object(modops, "report", return_value=modops.StageReport("receipt-consumer")):
            modops.audit_receipt(plain_args, {}, [modops.NI_JOURNAL_LIMIT])
        self.assertEqual(refused.exception.code, "AUDIT_RECEIPT_INVALID")
        before = tree(self.mo2)
        with mock.patch.object(s, "archive_facts", side_effect=AssertionError("audit must not extract or scan")):
            code, err = self.invoke(argv=self.audit_argv())
        self.assertEqual(code, 0, err)
        audit = json.loads((self.root / "audit-output/report.json").read_bytes())["audit"]
        self.assertEqual(audit["review_kind"], "automated-policy")
        self.assertEqual(audit["statuses"]["input_integrity"], "PASS")
        self.assertEqual(audit["statuses"]["candidate_declarations"], "CHECKED")
        self.assertFalse(audit["runtime_ready"])
        self.assertFalse(audit["accepted"])
        self.assertEqual(tree(self.mo2), before)

    def test_tampered_cache_refuses_before_scratch_or_any_output(self):
        self.prepare()
        original = self.cached.read_bytes()
        for changed in (original + b"x", bytes([original[0] ^ 1]) + original[1:]):
            self.cached.write_bytes(changed)
            with mock.patch.object(modops.tempfile, "TemporaryDirectory", side_effect=AssertionError("no scratch on hash failure")):
                self.refusal("AUTOMATED_FACTS_MISMATCH")

    def test_recomputed_facts_and_md5_must_match_not_just_sha256(self):
        self.prepare()
        real = s.archive_facts
        def differing(*a, **kw):
            result = real(*a, **kw)
            result["unpacked_bytes"] += 1
            return result
        for execute in (True, False):
            args = self.argv()
            if not execute:
                args.remove("--execute")
            with self.subTest(execute=execute), mock.patch.object(s, "archive_facts", side_effect=differing):
                self.refusal("AUTOMATED_FACTS_MISMATCH", argv=args)
        real_hash = s.hash_archive
        def wrong_md5(*a, **kw):
            return dict(real_hash(*a, **kw), md5="0" * 32)
        with mock.patch.object(s, "hash_archive", side_effect=wrong_md5), \
                mock.patch.object(modops.tempfile, "TemporaryDirectory", side_effect=AssertionError("no scratch on hash failure")):
            self.refusal("AUTOMATED_FACTS_MISMATCH")

    def test_install_outputs_cannot_overwrite_facts_captures_or_policy(self):
        self.prepare()
        for dest in (self.facts, self.sources / "source-0.json", self.sources / "new.json", ROOT / autonomy.POLICY_PATH):
            args = self.argv()
            args[args.index("--report") + 1] = str(dest)
            before = tree(self.root)
            code, err = self.invoke(argv=args)
            self.assertEqual(code, 1, err)
            self.assertIn(self.error_codes[0], ("INSTALL_OUTPUT_UNSAFE", "INSTALL_OUTPUT_IN_TARGET"))
            self.assertEqual(tree(self.root), before)

    def test_facts_scratch_never_enters_target_cache_or_captures(self):
        self.prepare()
        for root in (self.mo2, self.cached.parent, self.sources):
            with mock.patch.object(modops.tempfile, "gettempdir", return_value=str(root)), \
                    mock.patch.object(modops.tempfile, "TemporaryDirectory", side_effect=AssertionError("protected scratch")):
                self.refusal("INSTALL_OUTPUT_UNSAFE")

    def test_check_only_recomputes_facts_but_does_not_install(self):
        self.prepare()
        args = self.argv()
        args.remove("--execute")
        before = tree(self.mo2)
        code, err = self.invoke(argv=args)
        self.assertEqual(code, 0, err)
        self.assertEqual(tree(self.mo2), before)
        rep = json.loads((self.output / "report.json").read_bytes())
        self.assertIn("INSTALL_CHECK_ONLY", [finding["code"] for finding in rep["findings"]])

    def test_install_replay_recomputes_facts_without_mutating_target(self):
        self.prepare()
        self.install()
        before = tree(self.mo2)
        with mock.patch.object(modops, "require_tools_closed", side_effect=AssertionError("replay must not execute")):
            self.assertEqual(self.invoke()[0], 0)
        self.assertEqual(tree(self.mo2), before)

    def test_install_manifest_review_kind_closed(self):
        self.prepare()
        for review in (None, "owner-reviewed"):
            man = copy.deepcopy(self.man)
            if review is None:
                del man["review_kind"]
            else:
                man["review_kind"] = review
            (self.root / "manifest.json").write_bytes(raw(man))
            self.refusal("INSTALL_MANIFEST_INVALID")

    def test_audit_disabled_policy_and_recomputation_no_report(self):
        self.prepare()
        self.install()
        args = self.audit_argv()
        for state, expected in ((snapshot(False), "AUTONOMY_DISABLED"), (snapshot(digest="f" * 64), "AUTONOMY_POLICY_MISMATCH")):
            before = tree(self.root)
            code, err = self.invoke(state, args)
            self.assertEqual((code, self.error_codes), (3, [expected]), err)
            self.assertEqual(tree(self.root), before)
        self.facts.write_bytes(self.facts.read_bytes() + b"\n")
        before = tree(self.root)
        code, err = self.invoke(argv=args)
        self.assertEqual((code, self.error_codes), (1, ["AUTOMATED_FACTS_MISMATCH"]), err)
        self.assertEqual(tree(self.root), before)

    def test_audit_inputs_are_receipt_bound_and_outputs_protect_them(self):
        self.prepare()
        self.install()
        args = self.audit_argv()
        before_receipt = self.receipt_path.read_bytes()
        changed = copy.deepcopy(self.receipt)
        changed["inputs"]["request"]["sha256"] = "f" * 64
        self.receipt_path.write_bytes(modops.plan_json_bytes(changed))
        before = tree(self.root)
        code, err = self.invoke(argv=args)
        self.assertEqual((code, self.error_codes), (1, ["AUDIT_CANDIDATES_OTHER"]), err)
        self.assertEqual(tree(self.root), before)
        self.receipt_path.write_bytes(before_receipt)
        for path in (self.facts, self.req, self.sources / "source-0.json", self.sources / "new.json", ROOT / autonomy.POLICY_PATH):
            argv = args[:]
            argv[argv.index("--report") + 1] = str(path)
            before = tree(self.root)
            code, err = self.invoke(argv=argv)
            self.assertEqual(code, 1, err)
            self.assertIn(self.error_codes[0], ("AUDIT_OUTPUT_UNSAFE", "AUDIT_OUTPUT_IN_TARGET"))
            self.assertEqual(tree(self.root), before)

    def test_plan_receipt_review_and_resource_basis_are_closed(self):
        self.prepare()
        r = self.install()
        p = json.loads((self.root / "plan.json").read_bytes())
        for field, value in (("review", None), ("review", dict(p["review"], trial_only=False))):
            doc = dict(p, **{field: value})
            self.assert_plan_refuses(doc, r)
        doc = copy.deepcopy(p)
        del doc["review"]
        self.assert_plan_refuses(doc, r)
        doc = copy.deepcopy(p)
        doc["selected"][0]["resources"]["basis"] = "measured"
        self.assert_plan_refuses(doc, r)
        for key in ("review", "facts", "sources"):
            bad = copy.deepcopy(r)
            if key == "review":
                bad.pop(key)
            else:
                bad["inputs"].pop(key)
            # Resolved like audit_receipt_document does; exact reasons so check order cannot make this vacuous (ci-repair review P2).
            self.assertEqual(modops.audit_receipt_problem(bad, self.mo2.resolve(), r["install_id"], allow_automated=True),
                             "has unknown or missing fields" if key == "review" else "has malformed input bindings")
        with self.assertRaises(modops.ModopsError) as raised:
            modops.audit_candidates(self.catalogue, r, [16 << 20])
        self.assertEqual(raised.exception.code, "AUTONOMY_DISABLED")

    def assert_plan_refuses(self, doc, receipt):
        # Isolate audit_plan's semantic check: bind the mutated bytes, not a hash-mismatch shortcut.
        path = self.root / "mutated-plan.json"
        encoded = modops.plan_json_bytes(doc)
        path.write_bytes(encoded)
        r = copy.deepcopy(receipt)
        r["plan"].update(bytes=len(encoded), sha256=sha(encoded))
        with self.assertRaises(modops.ModopsError) as raised:
            modops.audit_plan(path, r, [16 << 20])
        self.assertEqual(raised.exception.code, "AUDIT_PLAN_MISMATCH")

    def test_v1_plan_refuses_any_review_and_automated_basis(self):
        # The unsealed v1 generator is retired (S6a disposition 5): the frozen historical
        # receipt is read from its immutable fixture and the legacy plan is rebuilt read-only.
        from test_modops_newplan import catalogue as v1_catalogue
        def v1_binding(name, doc):
            data = modops.plan_json_bytes(doc)
            return {"file": name, "bytes": len(data), "sha256": sha(data)}
        cat = v1_catalogue(base_catalogue(), "owner-reviewed")
        cat["catalogue"]["evidence"] = ["synthetic v1 golden review; not a live review"]
        req, hw = v1_request(["weather", "interface"], ["sound"]), hardware()
        meta, cands = modops.plan_candidates(cat)
        binds = {k: v1_binding(k + ".json", v) for k, v in (("candidates", cat), ("request", req), ("hardware", hw))}
        with mock.patch.object(modops, "sha256_file", return_value="0" * 64):
            p = modops.plan_new_modlist(meta, cands, modops.plan_request(req), modops.plan_hardware(hw), binds, {"mod_folders": []})
        r = json.loads((Path(__file__).parent / "fixtures" / "autonomy-s3-1b-v1-receipt.json").read_bytes())
        baseline = self.root / "baseline-plan.json"
        baseline.write_bytes(modops.plan_json_bytes(p))
        self.assertEqual(set(modops.audit_plan(baseline, r, [16 << 20])[0]), set(p["install_order"]))
        for review in (None, {"kind": "automated-policy"}):
            self.assert_plan_refuses(dict(p, review=review), r)
        bad_plan = copy.deepcopy(p)
        bad_plan["selected"][0]["resources"]["basis"] = "automated-content-bytes"
        self.assert_plan_refuses(bad_plan, r)
        bad = dict(r, review={"kind": "automated-policy"})
        self.assertIsNotNone(modops.audit_receipt_problem(bad, Path("MO2"), r["install_id"]))

    def test_catalog_export_refuses_automated_profile_and_mod_in_another_profile(self):
        self.prepare()
        self.install()
        for profile in (self.receipt["profile"]["name"], "Fresh"):
            if profile == "Fresh":
                (self.mo2 / "profiles/Fresh/modlist.txt").write_text("+" + self.receipt["mods"][0]["folder"] + "\n", encoding="utf-8")
            args = ["--mo2", str(self.mo2), "--report", str(self.root / "export-report.json"), "catalog-export",
                    "--profile", profile, "--out", str(self.root / "export.json")]
            assert_non_admissible(self, args)

    def test_audit_receipt_only_cannot_bypass_gate(self):
        self.prepare()
        self.install()
        args = self.audit_argv()
        args = args[:args.index("--plan")]
        before = tree(self.root)
        code, err = self.invoke(snapshot(False), args)
        self.assertEqual((code, self.error_codes), (3, ["AUTONOMY_DISABLED"]), err)
        code, err = self.invoke(argv=args)
        self.assertEqual((code, self.error_codes), (1, ["AUTOMATED_INPUT_INVALID"]), err)
        self.assertEqual(tree(self.root), before)


def assert_non_admissible(test, args):
    before = tree(test.root)
    errors = []
    original = modops.StageReport.record_error
    def record(stage, exc):
        errors.append(exc.code)
        return original(stage, exc)
    with mock.patch.object(modops.StageReport, "record_error", record), \
            mock.patch.object(autonomy, "status", side_effect=AssertionError("admission is not an enablement path")), \
            contextlib.redirect_stderr(io.StringIO()):
        test.assertEqual(run(args), 1)
    test.assertEqual(errors, ["AUTOMATED_CATALOGUE_NOT_ADMISSIBLE"])
    test.assertEqual(tree(test.root), before)


class NonAdmissibleTests(unittest.TestCase):
    setUp = PlannerCommandTests.setUp
    write_inputs = PlannerCommandTests.write_inputs

    def refuse(self, command, options):
        args = ["--report", str(self.output / "report.json"), command]
        for key, value in options.items():
            args += ["--" + key, str(value)]
        assert_non_admissible(self, args)

    def test_ordinary_profile_export_still_writes_its_report(self):
        self.output.mkdir()  # legacy catalog-export requires an existing artifact parent
        args = ["--mo2", str(self.mo2), "--report", str(self.output / "report.json"), "catalog-export",
                "--profile", "Fresh", "--out", str(self.output / "export.json")]
        with mock.patch.object(autonomy, "status", side_effect=AssertionError("v1 export does not query autonomy")):
            self.assertEqual(run(args), 0)
        self.assertEqual(json.loads((self.output / "report.json").read_bytes())["status"], "PASS")
        self.assertEqual(json.loads((self.output / "export.json").read_bytes())["schema"], "modops.modlist-catalog.v1")

    def test_lifecycle_plan(self):
        doc = json.loads(self.catalogue.read_bytes())
        with self.assertRaises(modops.ModopsError) as raised:
            modops.candidate_lifecycle(doc, doc, {}, {})
        self.assertEqual(raised.exception.code, "AUTOMATED_CATALOGUE_NOT_ADMISSIBLE")

    def test_prepare_lifecycle(self):
        self.refuse("prepare-lifecycle-trial", {"before": self.catalogue, "after": self.catalogue, "lifecycle-request": self.req,
                    "request": self.req, "out": self.output / "request.json"})

    def test_continuation_localization_export_and_builder(self):
        options = {"candidates": self.catalogue, "target-mo2": self.mo2, "receipt": self.root / "receipt.json",
                   "translation-rules": self.req, "out-root": self.output}
        self.refuse("export-trial-localization", options)
        self.refuse("build-trial-localization", dict(options, **{"queue-root": self.root / "queue", "translated": self.req}))

    def test_continuation_audit_capture_cannot_bypass_command_guard(self):
        for document in ("candidates", "receipt"):
            args = SimpleNamespace(**{document: str(self.catalogue)})
            with self.assertRaises(modops.ModopsError) as raised:
                modops.audit_run_mapped(args, capture=True)
            self.assertEqual(raised.exception.code, "AUTOMATED_CATALOGUE_NOT_ADMISSIBLE")


class AcquireRouteTests(unittest.TestCase):
    def setUp(self):
        from test_modops_acquire import AcquireTests, candidates, request
        self.fixture = AcquireTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.assertEqual(self.fixture.make_plan(cands=[candidates()[0]], req=request(["tool"])), 0)
        self.plan = json.loads((self.fixture.dir / "plan.json").read_bytes())
        self.candidate = json.loads((self.fixture.dir / "c.json").read_bytes())["candidates"][0]

    def acquirer(self, policy=POLICY, cache="cache"):
        root = self.fixture.dir
        args = SimpleNamespace(execute=True, max_mib=1, deadline_s=10, min_free_mib=0,
            plan=str(root / "plan.json"), candidates=str(root / "c.json"),
            request=str(root / "r.json"), hardware=str(root / "h.json"), cache=str(root / cache),
            sealed_root=str(self.fixture.seal.root), seal_sha256=self.fixture.seal.sha256, target_mo2=None)
        if policy is not None:
            args.automated_policy = policy
        return modops._Acquirer(Path(args.cache), args, {})

    def item(self, route="github-release", trust="publisher-digest"):
        item = copy.deepcopy(self.plan["acquisition"][0])
        item.update(name=self.candidate["name"], version=self.candidate["version"], hash_trust=trust)
        item["retrieval"]["route"] = route
        return item

    def test_github_missing_invalid_or_conflicting_digest_never_downloads(self):
        from test_modops_acquire import Resp
        for digest in (None, "", "md5:" + "a" * 32, "sha256:short", "sha256:" + "b" * 64):
            item = self.item()
            acq = self.acquirer()
            with mock.patch.object(modops, "acquire_get", return_value=(Resp(), "api.github.com")) as get, \
                    mock.patch.object(modops, "_acq_json", return_value={"assets": [{"name": item["file_name"], "digest": digest}]}), \
                    mock.patch.object(acq, "download", side_effect=AssertionError("must not fetch")):
                with self.assertRaises(modops._AcqStop) as raised:
                    acq.github(item, item["retrieval"], modops._AcqBudget(10))
            self.assertEqual(get.call_count, 1)
            conflict = digest == "sha256:" + "b" * 64
            self.assertEqual(raised.exception.code, "ACQUIRE_DIGEST_CONFLICT" if conflict else "ACQUIRE_DIGEST_MISSING")
            self.assertEqual(modops.EXIT_CODES[raised.exception.status], 1 if conflict else 3)

    def test_github_digest_is_required_only_for_automated_acquisition(self):
        from test_modops_acquire import BYTES, Resp
        for policy, digest in ((POLICY, "sha256:" + self.item()["sha256"].upper()), (None, None)):
            item = self.item()
            acq = self.acquirer(policy, cache="automated-cache" if policy is not None else "standalone-cache")
            acq.guard()
            modops.acquire_cache_root(Path(acq.args.cache), True)
            body = BYTES[item["id"]]
            asset = {"name": item["file_name"], "digest": digest,
                     "browser_download_url": f"https://github.com/{item['retrieval']['repo']}/releases/download/"
                                             f"{item['retrieval']['tag']}/{item['file_name']}"}
            response = Resp(body=body)
            with mock.patch.object(modops, "acquire_get", side_effect=[(Resp(), "api.github.com"),
                    (response, "github.com")]) as get, \
                    mock.patch.object(modops, "_acq_json", return_value={"assets": [asset]}):
                path, size = acq.github(item, item["retrieval"], modops._AcqBudget(10))
            self.assertEqual(get.call_count, 2)
            self.assertEqual((path.read_bytes(), size, sha(path.read_bytes())), (body, len(body), item["sha256"]))
            self.assertTrue(response.closed)

    def test_trust_routes_policy_and_network_operation_are_separate(self):
        for route, trust, modes, fetching, allowed in (
            ("github-release", "publisher-digest", ["github_digest"], True, True),
            ("github-release", "owner-verified", ["github_digest"], False, False),
            ("github-release", "nexus-identity", ["github_digest"], False, False),
            ("github-release", "publisher-digest", ["nexus_present"], True, False),
            ("nexus", "nexus-identity", ["nexus_present"], False, True),
            ("nexus", "nexus-identity", ["nexus_present"], True, False),
            ("nexus", "nexus-identity", ["nexus_premium"], True, True),
            ("nexus", "publisher-digest", ["nexus_present"], False, False),
            ("https", "publisher-digest", ["github_digest", "nexus_premium"], False, False),
            ("manual", "nexus-identity", ["github_digest", "nexus_present"], False, False),
        ):
            acq = self.acquirer({"acquisition": {"routes": modes}})
            with self.subTest(route=route, trust=trust, modes=modes, fetching=fetching):
                if allowed:
                    acq.automated_route(self.item(route, trust), fetching=fetching)
                else:
                    with self.assertRaises(modops._AcqStop) as raised:
                        acq.automated_route(self.item(route, trust), fetching=fetching)
                    self.assertEqual(raised.exception.code, "ACQUIRE_ROUTE_NOT_ALLOWED")
