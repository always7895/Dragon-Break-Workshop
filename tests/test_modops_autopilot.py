"""S3-3 prerequisites and downloads-stage primitives; synthetic inputs only.

No live network, MO2, scanner or native execution. No coordinator/runtime claim.
Existing S3-1b golden fixtures are deliberately not updated.
"""
import ast
import contextlib
import copy
import getpass
import inspect
import io
import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
import urllib.error
import zipfile
from pathlib import Path
from unittest import mock

import private_only
from mo2fixture import make_mo2, modops
from test_modops_autonomy_synth import plugin
import test_modops_autonomy_pipeline as pipeline
from test_modops_autonomy_synth_rules import archive, capture, gate, raw, request, syn
from test_modops_newplan import cand, catalogue, dep, hardware, request as v1_request, tree


def exact_request(*ids, **over):
    return dict(request(), required_categories=[], optional_categories=["textures"],
                exact_selection=list(ids), **over)


class RequestTests(unittest.TestCase):
    def test_relaxation_requires_explicit_automated_branch(self):
        req = exact_request("nexus.1.10")
        before = copy.deepcopy(req)
        self.assertIs(modops.plan_request(req, automated=True), req)
        syn.request_input(req)
        self.assertEqual(req, before)
        for kwargs in ({}, {"automated": False}, {"automated": "automated-policy"}, {"automated": 1}):
            with self.subTest(kwargs=kwargs), self.assertRaises(modops.ModopsError) as caught:
                modops.plan_request(req, **kwargs)
            self.assertEqual(caught.exception.code, "PLAN_INPUT_INVALID")
            self.assertIn("required_categories", str(caught.exception))

    def test_required_categories_and_exact_selection_are_independently_validated(self):
        bad = []
        for selection in (None, [], "nexus.1.10", [None], [""], ["BAD ID"], ["nexus.1.10"] * 2, ["x"] * 5001):
            bad.append(dict(exact_request("nexus.1.10"), exact_selection=selection))
        absent = exact_request("nexus.1.10")
        del absent["exact_selection"]
        bad.append(absent)
        for required in (None, "textures", [None], ["textures"] * 257):
            bad.append(dict(exact_request("nexus.1.10"), required_categories=required))
        bad.extend((dict(exact_request("nexus.1.10"), exclude=["nexus.1.10"]),
                    dict(exact_request("nexus.1.10"), required_categories=["textures"]),
                    dict(exact_request("nexus.1.10"), pins=[{"category": "absent", "candidate": "nexus.1.10"}])))
        for i, req in enumerate(bad):
            with self.subTest(case=i):
                with self.assertRaises(modops.ModopsError) as caught:
                    modops.plan_request(req, automated=True)
                self.assertEqual(caught.exception.code, "PLAN_INPUT_INVALID")
                with self.assertRaises(syn.SynthError) as caught:
                    syn.request_input(req)
                self.assertEqual(caught.exception.code, "AUTOMATED_INPUT_INVALID")

    def test_exact_only_accepts_no_optional_categories_and_preserves_ordinary_requests(self):
        req = exact_request("nexus.1.10")
        req["optional_categories"] = []
        self.assertIs(modops.plan_request(req, automated=True), req)
        syn.request_input(req)
        ordinary = request()
        for automated in (False, True):
            before = raw(ordinary)
            self.assertIs(modops.plan_request(ordinary, automated=automated), ordinary)
            syn.request_input(ordinary)
            self.assertEqual(raw(ordinary), before)

    def test_synthesis_rebinds_request_without_changing_candidate_or_excluded_rows(self):
        caps, arcs = [capture(i) for i in (1, 2, 3)], [archive(i) for i in (1, 2, 3)]
        gates = [gate(a, c, pipeline.POLICY_BYTES) for a, c in zip(arcs, caps)]
        gates[2].update(verdict="EXCLUDE", reasons=["CODE_CONTENT"])
        bootstrap = exact_request(*(c["intake"]["id"] for c in caps))
        doc, facts, sources, _ = pipeline.bundle(req=bootstrap, captures=caps, archives=arcs, gates=gates)
        final = exact_request("nexus.1.10", "nexus.2.20")
        changed = copy.deepcopy(facts)
        changed["request_sha256"] = syn.sha(raw(final))
        with self.assertRaises(syn.SynthError) as caught:
            syn.synthesize(raw(facts), sources, pipeline.POLICY_BYTES, raw(final))
        self.assertEqual(caught.exception.code, "AUTOMATED_REQUEST_MISMATCH")
        rebound = syn.decode(syn.synthesize(raw(changed), sources, pipeline.POLICY_BYTES, raw(final)))
        self.assertEqual(raw(doc["candidates"]), raw(rebound["candidates"]))
        self.assertEqual(raw(doc["catalogue"]["excluded_rows"]), raw(rebound["catalogue"]["excluded_rows"]))
        self.assertNotEqual(doc["catalogue"]["facts_sha256"], rebound["catalogue"]["facts_sha256"])
        self.assertNotEqual(doc["catalogue"]["id"], rebound["catalogue"]["id"])


class EligibilityTests(unittest.TestCase):
    def analyze(self, rows, req=None):
        meta, cands = modops.plan_candidates(catalogue(rows))
        req = modops.plan_request(req or v1_request(["textures"]))
        before = copy.deepcopy((meta, cands, req))
        result = modops.plan_eligibility(meta, cands, req)
        self.assertEqual((meta, cands, req), before)
        detailed, _, _ = modops.plan_eligibility(meta, cands, req, details=True)
        self.assertEqual(result, {cid: [s.split(":", 1)[0] for s in why] for cid, why in detailed.items()})
        with mock.patch.object(modops, "plan_eligibility", wraps=modops.plan_eligibility) as shared:
            p = modops.plan_new_modlist(meta, cands, req, modops.plan_hardware(hardware()), {})
        shared.assert_called_once_with(meta, cands, req, details=True)
        for cid, why in detailed.items():
            if why:
                rejected = next(r for r in p["rejected"] if r["id"] == cid)
                self.assertEqual(rejected["reasons"], why)
        return result, p

    def test_static_reasons_and_transitive_dependency_ineligibility(self):
        result, p = self.analyze([
            cand("valid", ["textures"]),
            cand("weak", ["textures"], runtime={"status": "unknown", "supports": [], "evidence": []}),
            cand("dependent", ["textures"], deps=[dep("weak")]),
            cand("transitive", ["textures"], deps=[dep("dependent")]),
        ])
        self.assertEqual(result, {"valid": [], "weak": ["RUNTIME_UNKNOWN"],
                                  "dependent": ["DEPENDENCY_INELIGIBLE"], "transitive": ["DEPENDENCY_INELIGIBLE"]})
        self.assertEqual(p["install_order"], ["valid"])

    def test_unresolved_versions_and_requested_optional_dependencies(self):
        rows = [cand("valid", ["textures"]), cand("missing", ["textures"], deps=[dep("absent")]),
                cand("version", ["textures"], deps=[dep("valid", version="2.0")]),
                cand("optional", ["other"], deps=[dep("missing", kind="optional")])]
        result, _ = self.analyze(rows)
        self.assertEqual(result, {"valid": [], "missing": ["DEPENDENCY_UNRESOLVED"],
                                  "version": ["DEPENDENCY_UNRESOLVED"], "optional": []})
        requested, _ = self.analyze(rows, v1_request(["textures"], optional_dependencies=["missing"]))
        self.assertEqual(requested["optional"], ["DEPENDENCY_INELIGIBLE"])

    def test_unavoidable_cycles_and_a_viable_alternative(self):
        rows = [cand("a", ["textures"], deps=[dep("b")]), cand("b", ["other"], deps=[dep("a")]),
                cand("leads-in", ["other"], deps=[dep("a")]), cand("escape", ["other"])]
        result, p = self.analyze(rows)
        self.assertEqual(result, {"a": ["DEPENDENCY_CYCLE"], "b": ["DEPENDENCY_CYCLE"],
                                  "leads-in": ["DEPENDENCY_CYCLE"], "escape": []})
        self.assertEqual(p["status"], "BLOCKED")
        rows[1]["dependencies"] = [dep("a", "escape")]
        result, p = self.analyze(rows)
        self.assertTrue(all(not r for r in result.values()))
        self.assertEqual(p["install_order"], ["escape", "b", "a"])

    def test_exact_selection_and_individual_not_total_budgets(self):
        rows = [cand("a", ["textures"], deps=[dep("b")]), cand("b", ["other"])]
        result, _ = self.analyze(rows, v1_request(["textures"], exact_selection=["a"]))
        self.assertEqual(result, {"a": ["DEPENDENCY_INELIGIBLE"], "b": ["OUTSIDE_EXACT_SELECTION"]})
        req = v1_request(["textures"])
        req["budgets"]["disk_mib"] = 250
        rows = [cand(i, ["textures"], res={"disk_mib": 100}) for i in ("a", "b", "c")]
        result, _ = self.analyze(rows, req)
        self.assertEqual(result, dict.fromkeys(("a", "b", "c"), []))  # aggregate check belongs to the coordinator
        rows[0]["resources"]["disk_mib"] = 251
        result, _ = self.analyze(rows, req)
        self.assertEqual(result["a"], ["OVER_BUDGET"])

    def test_automated_unknown_runtime_and_its_dependent_do_not_poison_valid_rows(self):
        caps, arcs = [capture(i) for i in (1, 2, 3)], [archive(i) for i in (1, 2, 3)]
        arcs[1]["nif"] = "unknown"
        caps[2]["nexus_requirements"]["required_mod_ids"] = [2]
        req = exact_request(*(c["intake"]["id"] for c in caps))
        doc, facts, sources, _ = pipeline.bundle(req=req, captures=caps, archives=arcs)
        by_id = {c["id"]: c for c in doc["candidates"]}
        before = copy.deepcopy((doc, req))
        eligible = modops.plan_eligibility(doc["catalogue"], by_id, req)
        self.assertEqual(eligible, {"nexus.1.10": [], "nexus.2.20": ["RUNTIME_UNKNOWN"],
                                    "nexus.3.30": ["DEPENDENCY_INELIGIBLE"]})
        self.assertEqual((doc, req), before)
        final = dict(req, exact_selection=[cid for cid, why in eligible.items() if not why])
        facts["request_sha256"] = syn.sha(raw(final))
        rebound = syn.decode(syn.synthesize(raw(facts), sources, pipeline.POLICY_BYTES, raw(final)))
        p = modops.plan_new_modlist(rebound["catalogue"], {c["id"]: c for c in rebound["candidates"]},
                                   modops.plan_request(final, automated=True), modops.plan_hardware(hardware()),
                                   {"sources": {"sha256": syn.sha(raw(facts["sources"]))}})
        self.assertEqual((p["status"], p["install_order"]), ("SELECTED", final["exact_selection"]))

    def test_gate_excluded_id_participates_without_invented_facts(self):
        caps, arcs = [capture(1), capture(2)], [archive(1), archive(2)]
        caps[1]["nexus_requirements"]["required_mod_ids"] = [1]
        gates = [gate(a, c, pipeline.POLICY_BYTES) for a, c in zip(arcs, caps)]
        gates[0].update(verdict="EXCLUDE", reasons=["CODE_CONTENT"])
        doc, _, _, req = pipeline.bundle(req=exact_request("nexus.1.10", "nexus.2.20"),
                                         captures=caps, archives=arcs, gates=gates)
        by_id = {c["id"]: c for c in doc["candidates"]}
        before = copy.deepcopy((doc, by_id, req))
        eligible = modops.plan_eligibility(doc["catalogue"], by_id, req)
        # Synthesis cannot map an excluded provider to a declared dependency, so it leaves this unknown.
        self.assertEqual(eligible, {"nexus.1.10": ["CODE_CONTENT"], "nexus.2.20": ["DEPENDENCIES_UNKNOWN"]})
        self.assertEqual((doc, by_id, req), before)
        self.assertNotIn("nexus.1.10", by_id)
        # Pure-analysis case: an explicit reference to an excluded identity must not invent its version.
        explicit = copy.deepcopy(by_id)
        explicit["nexus.2.20"]["dependencies"] = [dep("nexus.1.10", version="1.0")]
        self.assertEqual(modops.plan_eligibility(doc["catalogue"], explicit, req),
                         {"nexus.1.10": ["CODE_CONTENT"], "nexus.2.20": ["DEPENDENCY_INELIGIBLE"]})


class RelaxedPipelineTests(unittest.TestCase):
    # Reuse only fixture plumbing, not inherited tests. The real plan, acquisition,
    # installer and audit all revalidate the newly bound exact-only request.
    setUp = pipeline.PlannerCommandTests.setUp
    invoke = pipeline.PlannerCommandTests.invoke
    argv = pipeline.InstallAuditTests.argv
    prepare = pipeline.InstallAuditTests.prepare
    install = pipeline.InstallAuditTests.install
    audit_argv = pipeline.InstallAuditTests.audit_argv

    def write_inputs(self, doc, facts, sources, req):
        req = dict(req, required_categories=[], optional_categories=["textures"],
                   exact_selection=sorted(c["id"] for c in facts["candidates"]))
        facts = dict(facts, request_sha256=syn.sha(raw(req)))
        doc = syn.decode(syn.synthesize(raw(facts), sources, pipeline.POLICY_BYTES, raw(req)))
        pipeline.PlannerCommandTests.write_inputs(self, doc, facts, sources, req)

    def test_relaxed_request_survives_plan_acquire_install_and_audit(self):
        with mock.patch.object(modops, "plan_request", wraps=modops.plan_request) as validated,                 mock.patch.object(modops, "verified_new_plan", wraps=modops.verified_new_plan) as verified,                 mock.patch.object(modops, "acquire_get", side_effect=AssertionError("network forbidden")):
            self.prepare(required_only=True)
            before_profile = tree(self.mo2 / "profiles/Fresh")
            downloads_before = tree(self.root / "quarantine")
            r = self.install()
            installed = tree(self.mo2)
            code, err = self.invoke(argv=self.audit_argv())
        self.assertEqual(code, 0, err)
        # The relaxed request is revalidated automated=True at every plan consumer: the sealed projection and its fixture,
        # acquire, install and the receipt-bound audit (observed: 5 calls, was 4).
        self.assertEqual(validated.call_count, 5)
        for call in validated.call_args_list:
            self.assertEqual(call.kwargs, {"automated": True})
            self.assertEqual(call.args[0]["required_categories"], [])
            self.assertEqual(call.args[0]["exact_selection"], ["nexus.1.10"])
        self.assertEqual(verified.call_count, 4)  # observed on the sealed acquire and install paths (was 2)
        for call in verified.call_args_list:
            self.assertEqual(call.args[0].automated_plan_context[2]["required_categories"], [])
        p = json.loads((self.root / "plan.json").read_bytes())
        self.assertEqual((p["status"], p["install_order"]), ("SELECTED", ["nexus.1.10"]))
        self.assertEqual(self.man["status"], "COMPLETE")
        self.assertEqual(self.man["items"][0]["origin"], "local")
        self.assertEqual(r["review"], p["review"])
        self.assertEqual(r["inputs"], p["inputs"])
        self.assertEqual(r["mods"][0]["fomod"], "required-only")
        rep = json.loads((self.root / "audit-output/report.json").read_bytes())
        self.assertEqual(rep["status"], "PASS")
        self.assertEqual(rep["audit"]["review_kind"], "automated-policy")
        self.assertFalse(rep["audit"]["runtime_ready"])
        self.assertFalse(rep["audit"]["accepted"])
        self.assertEqual(tree(self.mo2), installed)
        self.assertEqual(tree(self.mo2 / "profiles/Fresh"), before_profile)
        self.assertEqual(tree(self.root / "quarantine"), downloads_before)

    def test_check_only_committed_replay_accepts_relaxed_request_without_mutation(self):
        self.prepare()
        self.install()
        before = tree(self.mo2)
        args = self.argv()
        args.remove("--execute")
        with mock.patch.object(modops, "require_tools_closed", side_effect=AssertionError("no installation on replay")):
            code, err = self.invoke(argv=args)
        self.assertEqual(code, 0, err)
        rep = json.loads((self.output / "report.json").read_bytes())
        self.assertEqual(rep["status"], "SKIPPED")  # the backend's exact committed-no-op result, not a fresh install PASS
        self.assertIn("INSTALL_ALREADY_COMPLETE", [f["code"] for f in rep["findings"]])
        self.assertEqual(tree(self.mo2), before)


ap = modops.toolkit_sibling("autopilot")
supply = modops.toolkit_sibling("autonomy_supply")


def summary_v2(phase, terminal, exit_code, code, *, recorded=None, reusable=False, details=None,
               formal=None, source=None):
    # Independent literal v2 oracle; do not derive expectations from the writer.
    return {"schema": "modops.autopilot-summary.v2", "honesty": ap.TerminalReport.HONESTY,
            "phase": phase, "terminal": terminal, "recorded_terminal": recorded, "exit": exit_code, "code": code,
            "runtime": "NOT_RUN", "finalized": phase == "FINAL", "run_reusable": reusable, "details": details,
            "formal_saves": {"status": formal} if formal is not None else None, "formal_baseline_source": source}


class SourceFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Path-independent archive bytes are reusable; each test still gets a
        # private file and actual hashes/inspection. No gate result is mocked.
        cls.archive_bytes = {}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        if getattr(self, "class_fixture", False):
            type(self).addClassCleanup(self.tmp.cleanup)
        else:
            self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.local, self.roaming = self.root / "local", self.root / "roaming"
        self.local.mkdir()
        self.roaming.mkdir()
        # All pipeline and class-prepared fixtures inherit these guards. Never
        # resolve/open the owner's known folders or inherit a live baseline.
        for patch in (mock.patch.dict(ap.os.environ, {"LOCALAPPDATA": str(self.local)}),
                      mock.patch.object(pipeline.autonomy, "_local_appdata", return_value=self.local, create=True),
                      mock.patch.object(pipeline.autonomy, "_roaming_appdata", return_value=self.roaming, create=True),
                      mock.patch.object(pipeline.autonomy, "_known_folder",
                                        side_effect=AssertionError("real known-folder resolver forbidden"), create=True)):
            patch.start()
            self.addCleanup(patch.stop)
        self.known_folder_sentinel = pipeline.autonomy._known_folder
        self.addCleanup(self.known_folder_sentinel.assert_not_called)
        ap.os.environ.pop("MODOPS_FORMAL_SAVES_BASELINE", None)
        self.run = self.root / "run"
        self.downloads = self.root / "downloads"
        self.run.mkdir()
        self.downloads.mkdir()
        self.files, self.counters, self.checkpoints = [], {}, []
        self.policy = copy.deepcopy(pipeline.POLICY)
        # D4 (2026-10-18): the committed policy lists the owner_supplied route. The fixtures of the earlier slices model a policy without it, where an archive no
        # route identifies stays an excluded, unidentified archive; the tests of the owner-supplied route (tests/test_modops_owner_supplied.py) set their own routes.
        self.policy["acquisition"]["routes"] = [r for r in self.policy["acquisition"]["routes"] if r != "owner_supplied"]
        self.check = mock.Mock()
        self.store = ap.Artifacts(self.run, self.files, self.counters, self.policy["caps"],
                                 checkpoint=lambda: self.checkpoints.append(copy.deepcopy((self.files, self.counters))),
                                 check=self.check)
        self.hits, self.mods, self.listings = {}, {}, {}
        self.transport = mock.Mock(side_effect=self.wire)
        self.wait = mock.Mock()
        self.adapter = ap.NexusAdapter(self.store, query_once=self.transport, wait=self.wait)

    def copy_prepared(self, fixture):
        self.run = self.root / "prepared-run"
        self.mo2 = self.root / "prepared-target"
        shutil.copytree(fixture.run, self.run)
        shutil.copytree(fixture.mo2, self.mo2)
        self.snapshot, self.inputs = copy.deepcopy((fixture.snapshot, fixture.inputs))
        doc = ap.RunJournal.inspect(self.run, self.snapshot, self.policy, self.inputs)
        self.store = ap.Artifacts(self.run, doc["files"], doc["counters"], self.policy["caps"],
                                  checkpoint=lambda: self.fail("historical copy must not checkpoint"), check=self.check)
        # Original paths/IDs/hashes are NEVER rebound. These private historical
        # copies support artifact checks, NOT ownership or execution/resume.
        self.assertEqual((tree(self.run), tree(self.mo2)), fixture.prepared_tree)
        self.addCleanup(lambda: self.assertEqual((tree(fixture.run), tree(fixture.mo2)), fixture.prepared_tree))
        return self.store

    def wire(self, query, variables, **bounds):
        self.assertEqual(bounds["timeout"], 60)
        self.assertGreater(self.checkpoints[-1][1]["network_requests"], 0)
        if "fileHash(" in query:
            data = {"fileHash": self.hits.get(variables["md5"], [])}
        elif "modFiles(" in query:
            data = {"modFiles": self.listings[int(variables["id"])]}
        else:
            data = {"mod": self.mods[int(variables["id"])]}
        value = {"data": data}
        body = raw(value)
        self.assertLess(len(body), bounds["max_bytes"])
        return body, copy.deepcopy(value)

    def add(self, mid=1, fid=None, name=None, members=None, category="MAIN", archive_name=True, mod_name=None):
        fid = fid or mid * 10
        name = name or f"{mid}-{fid}.zip"
        path = self.downloads / name
        entries = tuple((member, value.encode() if isinstance(value, str) else bytes(value))
                        for member, value in (members or {f"textures/{mid}-{fid}.dds": f"data-{mid}-{fid}".encode()}).items())
        if entries not in self.archive_bytes:
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w") as out:
                for member, value in entries:
                    out.writestr(zipfile.ZipInfo(member, (2026, 10, 7, 0, 0, 0)), value)
            self.archive_bytes[entries] = buffer.getvalue()
        path.write_bytes(self.archive_bytes[entries])
        h = supply.hash_archive(path)
        self.hits[h["md5"]] = [{"gameId": modops.NEXUS_GAME_ID, "fileName": name, "fileSize": h["size"],
                                "modFile": {"modId": mid, "fileId": fid, "name": "File", "version": "1.0",
                                            "category": category, "mod": {"name": mod_name or f"Mod {mid}"}}}]
        self.mods[mid] = {"modId": mid, "name": mod_name or f"Mod {mid}", "status": "published",
                          "modRequirements": {"nexusRequirements": {"totalCount": 0, "nodes": []}}}
        self.listings.setdefault(mid, []).append({"fileId": fid, "name": "File", "version": "1.0", "category": category,
                                                 "date": 1700000000, "sizeInBytes": h["size"],
                                                 "uri": name if archive_name else "storage/subdir/name.zip"})
        return path

    def intake(self, pins=None, prefix="s1"):
        ids = ap.identify_downloads(self.downloads, self.adapter, self.store, prefix)
        return ap.intake_downloads(ids, self.adapter, self.store, prefix, "2026-10-07", pins or {})

    def inspect(self, row, scanner=None, before=None):
        from test_modops_autonomy_supply import runner
        root = self.root / "pinned-tool"
        root.mkdir(exist_ok=True)
        with mock.patch.object(modops, "seven_zip_root", return_value=root), \
                mock.patch.object(modops, "_seven_zip_managed_valid", return_value=root / "7z.exe"), \
                mock.patch.object(modops, "_seven_zip_download", side_effect=AssertionError("must not download")):
            return ap.gate_and_facts(row, self.adapter, self.store, "s1", self.policy, "1.6.1170",
                                     before_mutation=before or mock.Mock(), runner=scanner or runner())

    def stopped(self, code, fn):
        with self.assertRaises(ap.Stop) as caught:
            fn()
        self.assertEqual(caught.exception.code, code)
        return caught.exception


class SourceIsolationTests(unittest.TestCase):
    def test_s33d_r3_swallowed_known_folder_call_fails_at_cleanup(self):
        class Swallowed(SourceFixture):
            def runTest(self):
                try:
                    pipeline.autonomy._known_folder(pipeline.autonomy.FOLDERID_LocalAppData)
                except AssertionError:
                    pass  # mirrors run_downloads' broad handler
        result = unittest.TestResult()
        Swallowed().run(result)
        self.assertEqual(result.errors, [])
        self.assertEqual(len(result.failures), 1, "cleanup must detect even a swallowed resolver call")
        self.assertIn("Expected '_known_folder' to not have been called", result.failures[0][1])


class ArtifactTests(SourceFixture):
    def test_prepared_archives_reuse_bytes_not_mutable_download_files(self):
        first = self.add(name="first.zip")
        expected = first.read_bytes()
        first.write_bytes(b"test-only corruption")
        with mock.patch.object(zipfile, "ZipFile", side_effect=AssertionError("prepared ZIP must be reused")):
            second = self.add(name="second.zip")
        self.assertEqual(second.read_bytes(), expected)
        self.assertEqual(first.read_bytes(), b"test-only corruption")
        self.assertNotEqual(modops.ni_file_id(first), modops.ni_file_id(second))
        with zipfile.ZipFile(second) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(archive.read("textures/1-10.dds"), b"data-1-10")

    def test_immutable_listed_artifacts_and_new_store_reuse(self):
        self.store.put("s1/facts.json", b"hello", "facts")
        first = copy.deepcopy(self.files)
        self.store.put("s1/facts.json", b"hello", "facts")
        self.assertEqual(self.files, first)
        restored = ap.Artifacts(self.run, copy.deepcopy(self.files), dict(self.counters), self.policy["caps"],
                                checkpoint=mock.Mock(), check=mock.Mock())
        self.assertEqual(restored.read("s1/facts.json"), b"hello")
        self.stopped("AUTOPILOT_FILE_CHANGED", lambda: restored.put("s1/facts.json", b"other", "facts"))
        (self.run / "s1/facts.json").write_bytes(b"other")
        self.stopped("AUTOPILOT_FILE_CHANGED", lambda: restored.read("s1/facts.json"))

    def test_unlisted_and_case_alias_refused(self):
        (self.run / "unlisted.json").write_bytes(b"{}")
        self.stopped("AUTOPILOT_UNLISTED_FILE", lambda: self.store.read("unlisted.json"))
        self.stopped("AUTOPILOT_UNLISTED_FILE", lambda: self.store.put("unlisted.json", b"{}", "facts"))
        self.store.put("listed.json", b"{}", "facts")
        self.stopped("AUTOPILOT_FILE_CHANGED", lambda: self.store.read("LISTED.json"))
        for path in ("../escape", "a/../b", "a:ads", "a~1/file"):
            with self.subTest(path=path), self.assertRaises(modops.ModopsError):
                self.store.put(path, b"bad", "facts")

    def test_disk_cap_and_stop_before_write(self):
        self.policy["caps"]["disk_bytes"] = 1
        self.stopped("CAP_REACHED", lambda: self.store.put("a.json", b"{}", "facts"))
        self.assertEqual(list(self.run.iterdir()), [])
        self.check.side_effect = ap.Stop("STOPPED", "STOPPED", 3)
        self.stopped("STOPPED", lambda: self.store.put("a.json", b"0", "facts"))
        self.assertEqual(list(self.run.iterdir()), [])


class NetworkTests(SourceFixture):
    def test_b1_pending_before_each_network_attempt_has_no_transport(self):
        store = mock.Mock()
        store.record.return_value = None
        store.counters = {"network_bytes": 0, "network_requests": 0,
                          "nexus_requests": 0}
        store.caps = {"network_bytes": 1 << 20, "network_requests": 2,
                      "nexus_requests": 2}
        sender = mock.Mock(side_effect=AssertionError("network must not start"))
        def deferred():
            raise ap.Stop("S5A_PENDING_ROLLBACK")
        adapter = ap.NexusAdapter(store, query_once=sender,
                                  pending_check=deferred)
        with self.assertRaises(ap.Stop) as caught:
            adapter.query("synthetic bounded query")
        self.assertEqual(caught.exception.code, "S5A_PENDING_ROLLBACK")
        sender.assert_not_called()
        store.put.assert_not_called()

    def test_cache_stable_in_run_and_new_adapter_with_only_listed_answers(self):
        self.add()
        md5 = next(iter(self.hits))
        expected = self.adapter.identify(md5=md5)
        expected["matches"][0]["mod_id"] = 900
        self.assertEqual(self.adapter.identify(md5=md5)["matches"][0]["mod_id"], 1)
        restored = ap.Artifacts(self.run, copy.deepcopy(self.files), dict(self.counters), self.policy["caps"],
                                checkpoint=mock.Mock(), check=mock.Mock())
        adapter = ap.NexusAdapter(restored, query_once=mock.Mock(side_effect=AssertionError("cache hit")))
        self.assertEqual(adapter.identify(md5=md5)["matches"][0]["mod_id"], 1)
        self.assertEqual(self.transport.call_count, 1)
        self.assertEqual(self.counters["network_requests"], 1)
        self.assertEqual(self.counters["nexus_requests"], 1)
        self.assertEqual(self.counters["network_bytes"], self.files[0]["bytes"])

    def error(self, code="NEXUS_TRANSPORT", size=7, retry=True):
        exc = modops.ModopsError(code, "synthetic", "DEFER")
        exc.response_bytes, exc.retryable = size, retry
        return exc

    def test_transport_retries_count_every_attempt_and_failed_body(self):
        self.add()
        def respond(q, v, **kw):
            if self.transport.call_count < 3:
                raise self.error()
            return self.wire(q, v, **kw)
        self.transport.side_effect = respond
        self.adapter.identify(md5=next(iter(self.hits)))
        self.assertEqual(self.transport.call_count, 3)
        self.assertEqual(self.counters["attempts"], 2)
        self.assertEqual(self.counters["network_requests"], 3)
        self.assertEqual(self.counters["network_bytes"], 14 + self.files[0]["bytes"])
        self.assertEqual(self.wait.call_count, 20)  # 5 s then 15 s, with stop checks each second

    def test_retry_budget_checked_before_transport(self):
        self.transport.side_effect = self.error()
        for cap in ("network_requests", "nexus_requests", "network_bytes", "attempts"):
            with self.subTest(cap=cap):
                self.counters.clear()
                saved = self.policy["caps"][cap]
                self.policy["caps"][cap] = 7 if cap == "network_bytes" else (0 if cap == "attempts" else 1)
                self.transport.reset_mock()
                self.stopped("CAP_REACHED", lambda: self.adapter.query("q"))
                self.assertEqual(self.transport.call_count, 1)
                self.policy["caps"][cap] = saved

    def test_no_retry_or_cache_on_rate_limit_or_bad_answer(self):
        for code in ("NEXUS_RATE_LIMIT", "NEXUS_GRAPHQL_INVALID", "NEXUS_HTTP", "NEXUS_JSON_INVALID"):
            with self.subTest(code=code):
                self.transport.side_effect = self.error(code, retry=False)
                self.transport.reset_mock()
                exc = self.stopped("LOOKUP_FAILED", lambda: self.adapter.query("q"))
                self.assertEqual((exc.terminal, exc.exit_code), ("DEFER", 4))
                self.assertEqual(self.transport.call_count, 1)
        self.assertEqual(self.files, [])
        self.assertEqual(self.counters["network_bytes"], 28)

    def test_exhausted_transport_and_missing_accounting_fail_closed(self):
        self.transport.side_effect = self.error()
        self.stopped("LOOKUP_FAILED", lambda: self.adapter.query("q"))
        self.assertEqual(self.transport.call_count, 3)
        self.transport.side_effect = modops.ModopsError("NEXUS_TRANSPORT", "no accounting")
        self.stopped("AUTOPILOT_ACCOUNTING_INVALID", lambda: self.adapter.query("q"))

    def test_budget_cap_and_stop_prevent_any_http_attempt(self):
        for key in ("network_requests", "nexus_requests", "network_bytes"):
            self.counters[key] = self.policy["caps"][key]
            self.stopped("CAP_REACHED", lambda: self.adapter.query("q"))
            self.counters.clear()
        self.check.side_effect = ap.Stop("STOPPED", "STOPPED", 3)
        self.stopped("STOPPED", lambda: self.adapter.query("q"))
        self.transport.assert_not_called()


class OnceTests(unittest.TestCase):
    def response(self, data, code=200, headers=None):
        result = io.BytesIO(data)
        result.code, result.headers = code, headers or {}
        return result

    def invoke(self, response, **kw):
        opener = mock.Mock()
        opener.open.return_value = response
        with mock.patch.object(modops.urllib.request, "build_opener", return_value=opener) as build:
            answer = modops.nexus_query_once("query", {"x": 1}, timeout=2, **kw)
        self.assertEqual(opener.open.call_count, 1)
        self.assertIs(build.call_args.args[0], modops._NoRedirect)
        return answer

    def test_single_attempt_raw_bytes_and_strict_envelope(self):
        blob = b'{"data":{"answer":7}}'
        self.assertEqual(self.invoke(self.response(blob)), (blob, {"data": {"answer": 7}}))
        for body, code in ((b'{"data":{},"data":{}}', "NEXUS_JSON_INVALID"),
                           (b'{"errors":["no"],"data":{}}', "NEXUS_GRAPHQL_INVALID")):
            with self.subTest(body=body), self.assertRaises(modops.ModopsError) as caught:
                self.invoke(self.response(body))
            self.assertEqual((caught.exception.code, caught.exception.response_bytes), (code, len(body)))
            self.assertFalse(caught.exception.retryable)

    def test_429_depleted_header_size_limit_and_http_error_counted(self):
        for response, limit, code in ((self.response(b"rate", 429), 100, "NEXUS_RATE_LIMIT"),
                                      (self.response(b'{}', headers={"x-rl-hourly-remaining": "0"}), 100, "NEXUS_RATE_LIMIT"),
                                      (self.response(b"a" * 10), 5, "NEXUS_RESPONSE_LIMIT"),
                                      (self.response(b"bad", 503), 100, "NEXUS_HTTP")):
            with self.subTest(code=code), self.assertRaises(modops.ModopsError) as caught:
                self.invoke(response, max_bytes=limit)
            self.assertEqual(caught.exception.code, code)
            self.assertLessEqual(caught.exception.response_bytes, limit)
            self.assertFalse(caught.exception.retryable)
        opener = mock.Mock()
        opener.open.side_effect = urllib.error.HTTPError("https://invalid.test", 429, "rate", {}, io.BytesIO(b"body"))
        with mock.patch.object(modops.urllib.request, "build_opener", return_value=opener), \
                self.assertRaises(modops.ModopsError) as caught:
            modops.nexus_query_once("q", timeout=2)
        self.assertEqual((caught.exception.code, caught.exception.response_bytes), ("NEXUS_RATE_LIMIT", 4))
        self.assertEqual(opener.open.call_count, 1)


    def test_partial_transport_body_is_counted_and_never_retried_here(self):
        import http.client
        response = mock.Mock(code=200, headers={})
        response.read.side_effect = [b"part", http.client.IncompleteRead(b"ial", 10)]
        opener = mock.Mock()
        opener.open.return_value = response
        with mock.patch.object(modops.urllib.request, "build_opener", return_value=opener), \
                self.assertRaises(modops.ModopsError) as caught:
            modops.nexus_query_once("q", timeout=2)
        self.assertEqual((caught.exception.code, caught.exception.response_bytes), ("NEXUS_TRANSPORT", 7))
        self.assertTrue(caught.exception.retryable)
        self.assertEqual(opener.open.call_count, 1)
        response.close.assert_called_once()


class IntakeTests(SourceFixture):
    def test_dedup_not_found_ambiguous_and_nonrecursive(self):
        first = self.add(name="a.zip")
        (self.downloads / "b.zip").write_bytes(first.read_bytes())
        missing = self.add(2)
        self.hits[supply.hash_archive(missing)["md5"]] = []
        ambiguous = self.add(3)
        hit = self.hits[supply.hash_archive(ambiguous)["md5"]]
        hit.append(copy.deepcopy(hit[0]))
        (self.downloads / "nested").mkdir()
        (self.downloads / "nested/ignored.zip").write_bytes(b"not inspected")
        before = tree(self.downloads)
        rows = self.intake()
        self.assertEqual({r["file"]: r["status"] for r in rows},
                         {"a.zip": "IDENTIFIED", "b.zip": "DUPLICATE_ARCHIVE", "2-20.zip": "NOT_FOUND", "3-30.zip": "AMBIGUOUS"})
        self.assertEqual(self.transport.call_count, 5)  # 3 identities + one mod's two captures
        self.assertEqual(tree(self.downloads), before)

    def test_archive_cap_precedes_hashing_and_network(self):
        for i in range(201):
            (self.downloads / f"{i}.zip").write_bytes(b"")
        with mock.patch.object(supply, "hash_archive", side_effect=AssertionError("cap first")):
            self.stopped("CAP_REACHED", lambda: self.intake())
        self.transport.assert_not_called()
        self.assertEqual(self.files, [])

    def test_main_only_unknown_archive_names_and_per_entry_refusal(self):
        self.add(1)
        self.add(2, category="UPDATE")
        self.add(3, category="OLD_VERSION")
        self.add(4, archive_name=False)
        self.add(5)
        self.mods[5]["status"] = "hidden"
        rows = self.intake()
        self.assertEqual([r["status"] for r in rows], ["IDENTIFIED", "FILE_NOT_MAIN", "FILE_NOT_MAIN",
                                                         "ARCHIVE_NAME_UNKNOWN", "PLAN_INPUT_INVALID"])
        self.assertFalse((self.run / "q").exists())
        self.assertEqual(rows[0]["intake"]["categories"], [ap.CATEGORY])
        self.assertEqual(rows[0]["intake"]["family"], "nexus.1")

    def test_ambiguous_mod_all_members_and_file_pin(self):
        self.add(1, 10)
        self.add(1, 11)
        self.assertEqual([r["status"] for r in self.intake()], ["MOD_FILES_AMBIGUOUS"] * 2)
        rows = self.intake({"autopilot.file.1": "11"}, prefix="s2")
        self.assertEqual([r["status"] for r in rows], ["MOD_FILES_AMBIGUOUS", "IDENTIFIED"])

    def test_name_collision_excludes_every_member(self):
        self.add(1, mod_name="Same")
        self.add(2, mod_name="same")
        self.add(3)
        self.assertEqual([r["status"] for r in self.intake()], ["NAME_COLLISION", "NAME_COLLISION", "IDENTIFIED"])

    def test_invalid_pin_grammar_and_absent_or_nonmain_pins(self):
        for pin in ({"autopilot.foo": "x"}, {"autopilot.fileX1": "2"}, {"autopilot.file.1": "01"},
                    {"autopilot.conflict.nexus.1.10": "no"}, {"autopilot.file.1": 10}):
            self.stopped("PIN_INVALID", lambda: ap.owner_pins(pin))
        self.assertEqual(ap.owner_pins({"elsewhere": "unrelated"}), ({}, set()))
        self.add(1)
        self.add(2, category="OPTIONAL")
        for i, pin in enumerate(({"autopilot.file.1": "99"}, {"autopilot.file.2": "20"},
                                  {"autopilot.conflict.nexus.9.90": "keep"})):
            self.stopped("PIN_INVALID", lambda: self.intake(pin, prefix=f"p{i}"))

    def test_requirements_raw_projection_not_lossy_empty_list(self):
        self.add()
        nr = self.mods[1]["modRequirements"]["nexusRequirements"]
        nr["nodes"] = [{"modId": 1}, {"modId": 2}, {"modId": "3"}, {"modId": "2"}]
        nr["totalCount"] = 4
        rows = self.intake()
        self.assertEqual(rows[0]["requirements"], {"mod_id": 1, "required_mod_ids": [2, 3], "external": False})
        self.assertEqual(self.mods[1]["modRequirements"]["nexusRequirements"], nr)  # adapter never mutates the cached raw capture
        for value in ("01", "0", -1, True, 1.5, None, "10000000000", "2147483648"):
            projected = ap.project_requirements({"modRequirements": {"nexusRequirements": {"totalCount": 1, "nodes": [{"modId": value}]}}}, 1)
            self.assertTrue(projected["external"])
        # Review b-1, B1-3: a capture with no requirement list at all is "unknown" (masters only, item (f)); a list that is there but cannot be trusted whole
        # (a node that is not an object, a page info of the wrong shape, a count that differs, another page, a truncated page, a payload of the wrong type) is "incomplete"
        # and its dependencies stay unknown, so the candidate stays excluded.
        for payload in ({}, {"modRequirements": None}, {"modRequirements": {}}, {"modRequirements": {"nexusRequirements": None}}):
            with self.subTest(payload=payload):
                self.assertEqual(ap.project_requirements(payload, 1), "unknown")
        for payload in ({"modRequirements": {"nexusRequirements": {"totalCount": 1, "nodes": [None]}}},
                        {"modRequirements": {"nexusRequirements": {"totalCount": 0, "nodes": [], "pageInfo": None}}},
                        {"modRequirements": {"nexusRequirements": {"nodes": [], "totalCount": 2}}},
                        {"modRequirements": {"nexusRequirements": {"totalCount": 0, "nodes": [], "pageInfo": {"hasNextPage": True}}}},
                        {"modRequirements": {"nexusRequirements": {"totalCount": 1, "nodes": [{"modId": 2}], "pageInfo": {"hasNextPage": True}}}},
                        {"modRequirements": {"nexusRequirements": {"totalCount": 0, "nodes": [], "truncated": True}}},
                        {"modRequirements": {"nexusRequirements": {"totalCount": 5001, "nodes": [{"modId": 2}] * 5001}}},
                        {"modRequirements": {"nexusRequirements": "malformed"}}, {"modRequirements": "malformed"}, {"modRequirements": []}):
            with self.subTest(payload=str(payload)[:100]):
                self.assertEqual(ap.project_requirements(payload, 1), "incomplete")
        self.assertEqual(ap.project_requirements({"modRequirements": {"nexusRequirements": {
            "totalCount": 0, "nodes": [], "pageInfo": {"hasNextPage": False}}}}, 1),
            {"mod_id": 1, "required_mod_ids": [], "external": False})
        self.assertEqual(ap.project_requirements({"modRequirements": {"nexusRequirements": {
            "totalCount": 2, "nodes": [{"modId": 2, "externalRequirement": True}, {"url": "external"}]}}}, 1),
            {"mod_id": 1, "required_mod_ids": [2], "external": True})

    def test_missing_count_is_incomplete_and_capture_has_no_false_flattened_claim(self):
        self.add()
        del self.mods[1]["modRequirements"]["nexusRequirements"]["totalCount"]
        self.assertEqual(self.intake()[0]["requirements"], "incomplete")
        cap = json.loads(self.store.read("s1/captures/1.json"))
        self.assertNotIn("requirements", cap["mod"])
        self.assertEqual(cap["requirements"], "incomplete")
        query = next(c.args[0] for c in self.transport.call_args_list if "mod(modId:" in c.args[0])
        self.assertIn("nexusRequirements { totalCount nodes", query)
        for count in (None, True, "0", -1):
            self.assertEqual(ap.project_requirements({"modRequirements": {"nexusRequirements": {
                "nodes": [], "totalCount": count}}}, 1), "incomplete")

    def test_r7_out_of_range_file_dates_exclude_only_affected_mods(self):
        for mid in (1, 2, 3):
            self.add(mid)
        self.listings[1][0]["date"] = 10**12
        self.listings[2][0]["date"] = 1e300
        rows = self.intake()
        self.assertEqual({row["mod_id"]: row["status"] for row in rows},
                         {1: "CAPTURE_INVALID", 2: "CAPTURE_INVALID", 3: "IDENTIFIED"})

    def test_r7_files_query_io_and_validation_errors_are_not_capture_exclusions(self):
        self.add()
        query = self.adapter.query
        for error in (OSError("synthetic cache write failure"), ValueError("synthetic checkpoint failure")):
            def failed(text, variables=None):
                if "modFiles" in text:
                    raise error
                return query(text, variables)
            with self.subTest(error=type(error).__name__), mock.patch.object(self.adapter, "query", side_effect=failed):
                with self.assertRaises(type(error)) as caught:
                    self.intake()
                self.assertIs(caught.exception, error)

    def test_bad_capture_excludes_only_affected_mod(self):
        for mid in range(1, 7):
            self.add(mid)
        self.mods[1] = None
        self.mods[2] = ["bad shape"]
        self.listings[3] = [None]
        del self.listings[4][0]["name"]
        self.listings[5][0]["fileId"] = None
        rows = self.intake()
        self.assertEqual([r["status"] for r in rows], ["CAPTURE_INVALID"] * 5 + ["IDENTIFIED"])
        for mid in range(1, 6):
            self.assertEqual(json.loads(self.store.read(f"s1/captures/{mid}.json")),
                             {"mod_id": mid, "status": "CAPTURE_INVALID"})

    def test_capture_budget_and_defer_are_not_archive_exclusions(self):
        self.add()
        for index, exc in enumerate((ap.Stop("CAP_REACHED", "CAP_REACHED", 3), ap.Stop("LOOKUP_FAILED", "DEFER", 4))):
            with mock.patch.object(self.adapter, "capture", side_effect=exc):
                self.assertIs(self.stopped(exc.code, lambda: self.intake(prefix=f"fail{index}")), exc)

    def test_missing_requirements_capture_is_unknown_and_a_malformed_one_is_incomplete(self):
        self.add()
        self.add(2)
        del self.mods[1]["modRequirements"]
        self.mods[2]["modRequirements"] = {"nexusRequirements": "malformed"}
        self.assertEqual([r["requirements"] for r in self.intake()], ["unknown", "incomplete"])

    def test_hash_cap_and_stop_inside_hash_loop(self):
        path = self.add()
        expected = supply.hash_archive(path)
        self.assertEqual(ap.hash_download(path, expected["size"], mock.Mock()), expected)
        self.stopped("CAP_REACHED", lambda: ap.hash_download(path, expected["size"] - 1, mock.Mock()))
        check = mock.Mock(side_effect=[None, ap.Stop("STOPPED", "STOPPED", 3)])
        self.stopped("STOPPED", lambda: ap.hash_download(path, expected["size"], check))
        self.assertEqual(check.call_count, 2)


class GateFactsTests(SourceFixture):
    def test_two_pass_gate_route_rebind_facts_and_two_immutable_syntheses(self):
        path = self.add()
        before = tree(self.downloads)
        row = self.intake()[0]
        guard = mock.Mock()
        candidate = self.inspect(row, before=guard)
        self.assertGreaterEqual(guard.call_count, 2)
        self.assertEqual(self.transport.call_count, 3)  # one MD5 for identify AND both gates
        first = json.loads(self.store.read("s1/gates/nexus.1.10.1.json"))
        second = json.loads(self.store.read("s1/gates/nexus.1.10.2.json"))
        self.assertEqual(first["verdict"], "IDENTIFIED_AWAITING_REBIND")
        self.assertEqual(second["verdict"], "PASS")
        self.assertEqual(second["facts"]["sha256"], supply.hash_archive(path)["sha256"])
        self.assertEqual(second["facts"]["route"]["acquisition_route"], "nexus_present")
        self.assertEqual(candidate["intake"]["source"]["sha256"], "unknown")  # original intake projection, not forged provenance
        req = exact_request("nexus.1.10")
        req["optional_categories"] = [ap.CATEGORY]
        requirements = {candidate["id"]: row["requirements"]}
        first = ap.synthesize_attempt(self.store, 1, req, [candidate], requirements, self.policy, "2026-10-07")
        second = ap.synthesize_attempt(self.store, 2, req, [candidate], requirements, self.policy, "2026-10-07")
        self.assertEqual(first["candidates"], second["candidates"])
        self.assertEqual(first["catalogue"]["excluded"], [])
        self.assertEqual(first["candidates"][0]["source"]["hash_trust"], "nexus-identity")
        self.assertEqual(first["candidates"][0]["dependencies"], [])
        paths = [r["path"] for r in self.files]
        self.assertLess(paths.index("a1/request.json"), paths.index("a1/facts.json"))
        self.assertEqual(tree(self.downloads), before)
        self.assertTrue(all(not p.is_file() for p in (self.run / "work").rglob("*")))
        self.assertGreater(self.counters["disk_bytes"], sum(r["bytes"] for r in self.files) + path.stat().st_size)

    def test_code_archive_excluded_with_complete_unknown_facts(self):
        self.add(members={"scripts/evil.pex": b"not executed"})
        row = self.intake()[0]
        candidate = self.inspect(row)
        self.assertIn("CODE_CONTENT", candidate["gate"]["reasons"])
        syn.archive_input(candidate["archive_facts"])
        self.assertTrue(all(candidate["archive_facts"][k] == "unknown" for k in supply.FACT_FIELDS))
        req = exact_request("nexus.1.10")
        req["optional_categories"] = [ap.CATEGORY]
        doc = ap.synthesize_attempt(self.store, 1, req, [candidate], {candidate["id"]: row["requirements"]}, self.policy, "2026-10-07")
        self.assertEqual(doc["candidates"], [])
        self.assertEqual(doc["catalogue"]["excluded"], [{"id": "nexus.1.10", "code": "CODE_CONTENT"}])

    def test_threat_deletes_quarantine_only_and_keeps_gate_evidence(self):
        from test_modops_autonomy_supply import runner, scan_record
        path = self.add()
        before = tree(self.downloads)
        row = self.intake()[0]
        scan = runner(scan_record(exit_code=2, reason="NONZERO_EXIT", threats=["Synthetic.Test"]))
        candidate = self.inspect(row, scanner=scan)
        self.assertIn("THREAT", candidate["gate"]["reasons"])
        self.assertTrue(candidate["gate"]["facts"]["scan"]["deleted"])
        self.assertFalse((self.run / "q" / row["sha256"] / path.name).exists())
        for record in self.files:
            self.store.read(record["path"])  # no missing listed file after expected threat deletion
        self.assertEqual(tree(self.downloads), before)

    def test_copy_hash_drift_and_protection_guard_before_copy(self):
        path = self.add()
        row = self.intake()[0]
        path.write_bytes(b"changed")
        self.stopped("ARCHIVE_CHANGED", lambda: ap.quarantine_copy(row, self.store, before_mutation=mock.Mock()))
        self.assertFalse((self.run / "q" / row["sha256"] / path.name).exists())
        self.stopped("FORMAL_SAVE_CHANGED", lambda: ap.quarantine_copy(row, self.store,
                     before_mutation=mock.Mock(side_effect=ap.Stop("FORMAL_SAVE_CHANGED"))))

    def test_gate_swallowed_budget_and_lookup_failure_are_not_exclusions(self):
        self.add()
        row = self.intake()[0]
        with mock.patch.object(self.adapter, "identify", side_effect=lambda **kw: self.adapter.query("uncached")):
            self.counters["network_requests"] = self.policy["caps"]["network_requests"]
            self.stopped("CAP_REACHED", lambda: self.inspect(row))
        self.counters["network_requests"] = 3
        with mock.patch.object(self.adapter, "identify", side_effect=RuntimeError("synthetic lookup")):
            exc = self.stopped("LOOKUP_FAILED", lambda: self.inspect(row))
        self.assertEqual(exc.exit_code, 4)

    def test_work_disk_cap_before_extraction(self):
        self.add(members={"textures/a.dds": b"d" * 100000})
        row = self.intake()[0]
        self.policy["caps"]["disk_bytes"] = self.counters["disk_bytes"] + row["size"] + 10000
        with mock.patch.object(modops, "ni_extract_zip", side_effect=AssertionError("cap before extraction")):
            self.stopped("CAP_REACHED", lambda: self.inspect(row))

    def test_r7_folder_listing_charges_zero_and_real_zip_gate_passes(self):
        self.add(members={"textures/": b"", "textures/x.dds": b"d" * 100})
        row = self.intake()[0]
        observed, charges, pending = [], [], []
        real_listing, real_charge = supply.list_archive, self.store.charge
        def listing(path, lim, work):
            value = real_listing(path, lim, work)
            self.assertEqual(value, ("zip", [(('textures',), None), (('textures', 'x.dds'), 100)]))
            observed.append(lim.max_bytes)
            pending.append(True)
            return value
        def charge(size):
            if pending:
                pending.pop()
                charges.append(size)
            return real_charge(size)
        with mock.patch.object(supply, "list_archive", side_effect=listing), \
                mock.patch.object(self.store, "charge", side_effect=charge):
            candidate = self.inspect(row)
        self.assertEqual(candidate["gate"]["verdict"], "PASS")
        self.assertEqual(observed, [modops.ni_default_limits().max_bytes])
        self.assertEqual(charges, [400])
        self.assertFalse(pending)

    def test_seven_zip_offline_scope_never_uses_default_bootstrap(self):
        root = self.root / "tool"
        root.mkdir()
        original = modops.ensure_seven_zip
        with mock.patch.object(modops, "seven_zip_root", return_value=root), \
                mock.patch.object(modops, "_seven_zip_managed_valid", return_value=None), \
                mock.patch.object(modops, "_seven_zip_download", side_effect=AssertionError("no bootstrap")):
            with self.assertRaises(ap.Stop) as caught, ap.offline_seven_zip():
                self.fail("missing tool entered scope")
            self.assertEqual(caught.exception.code, "TOOL_MISSING")
        self.assertIs(modops.ensure_seven_zip, original)
        archive = self.root / "a.7z"
        archive.write_bytes(b"synthetic")
        with mock.patch.object(modops, "seven_zip_root", return_value=root), \
                mock.patch.object(modops, "_seven_zip_managed_valid", return_value=root / "7z.exe") as valid, \
                mock.patch.object(modops, "newinstall_native", return_value=(1, b"synthetic refusal")) as native, \
                mock.patch.object(modops, "_seven_zip_download", side_effect=AssertionError("no bootstrap")):
            with ap.offline_seven_zip():
                for call in (lambda: supply.list_archive(archive, modops.ni_default_limits(), self.run),
                             lambda: modops.ni_extract_7z(archive, self.run / "extracted", modops.ni_default_limits(), "test", self.run)):
                    with self.assertRaises(modops.ModopsError):
                        call()
                valid.return_value = None
                with self.assertRaises(ap.Stop):
                    modops.ensure_seven_zip()  # drift after preflight cannot bootstrap either
            self.assertEqual(native.call_count, 2)
            self.assertTrue(all(c.args[0][0] == str(root / "7z.exe") for c in native.call_args_list))
        self.assertIs(modops.ensure_seven_zip, original)


class PlanningFixture(SourceFixture):
    def setUp(self):
        super().setUp()
        self.mo2 = make_mo2(self.root / "target", profiles={"Existing": {"modlist": "# keep\n", "plugins": ""}})
        self.game_data = self.root / "game/Data"
        self.game_data.mkdir(parents=True)
        for name in modops.BASE_MASTERS:
            (self.game_data / name).write_bytes(plugin(flags=1))
        self.hw = hardware()

    def candidates(self, count=3, *, conflicts=(), dependencies=None, unknown=(), excluded=(), sizes=None):
        sources, arcs = [capture(i) for i in range(1, count + 1)], [archive(i) for i in range(1, count + 1)]
        for src in sources:
            src["intake"]["categories"] = [ap.CATEGORY]
            src["intake"]["family"] = "nexus." + str(src["nexus_requirements"]["mod_id"])
        for a, b in conflicts:
            shared = f"textures/overlap-{a}-{b}.dds"
            for mid in (a, b):
                arcs[mid - 1]["installed_paths"].append(shared)
                arcs[mid - 1]["installed_paths"].sort()
        for owner, providers in (dependencies or {}).items():
            sources[owner - 1]["nexus_requirements"]["required_mod_ids"] = providers
        for mid in unknown:
            arcs[mid - 1]["nif"] = "unknown"
        for mid, size in (sizes or {}).items():
            arcs[mid - 1]["unpacked_bytes"] = size << 20
            arcs[mid - 1]["dds_bytes"] = size << 20
        facts, requirements = [], {}
        for mid, (src, arc) in enumerate(zip(sources, arcs), 1):
            g = gate(arc, src, self.policy)
            if mid in excluded:
                g.update(verdict="EXCLUDE", reasons=["CODE_CONTENT"])
            facts.append({"id": src["intake"]["id"], "intake": src["intake"], "gate": g, "archive_facts": arc})
            requirements[src["intake"]["id"]] = src["nexus_requirements"]
        return facts, requirements

    def pins(self, *ids):
        self.policy["owner_pins"] = {f"autopilot.conflict.nexus.{i}.{i * 10}": "keep" for i in ids}

    def plan_downloads(self, facts=None, requirements=None, *, main=None):
        if facts is None:
            facts, requirements = self.candidates()
        self.store.json("hardware.json", self.hw, "hardware")
        autonomy = modops.toolkit_sibling("autonomy")
        policy_raw = ap.canonical(self.policy)
        with mock.patch.object(autonomy, "status", return_value=pipeline.snapshot(digest=ap.digest(policy_raw))), \
                mock.patch.object(autonomy, "load_policy", return_value=(policy_raw, self.policy)):
            return ap.plan_downloads(self.store, facts, requirements, self.policy, "2026-10-07", "1.6.1170",
                                     "hardware.json", self.game_data, self.mo2, main=main)

    def resolve(self, facts, requirements):
        req = ap.planning_request(self.hw, self.policy, self.counters,
                                 ap.default_plugin_slots(self.game_data, self.check), "1.6.1170", [c["id"] for c in facts])
        doc = ap.synthesize_attempt(self.store, 1, req, facts, requirements, self.policy, "2026-10-07")
        return ap.resolve_candidates(self.store, doc, req, self.policy["owner_pins"], "a1")


class ResolutionTests(PlanningFixture):
    def test_unknown_runtime_removed_before_conflicts_and_dependents_cascade(self):
        facts, requirements = self.candidates(4, conflicts=[(1, 2)], unknown=[2], dependencies={3: [2], 4: [3]})
        result = self.plan_downloads(facts, requirements)
        self.assertEqual(result["plan"]["install_order"], ["nexus.1.10"])
        entries = result["resolution"]["ledger"]["entries"]
        self.assertEqual([(r["mod"], r["reason"], r["cascaded_from"]) for r in entries],
                         [("nexus.2.20", "RUNTIME_UNKNOWN", None), ("nexus.3.30", "cascade:nexus.2.20", "nexus.2.20"),
                          ("nexus.4.40", "cascade:nexus.2.20", "nexus.2.20")])
        self.assertEqual(self.counters["exclusions"], 3)
        # Inputs are the complete facts set and the inverted synthesized edges, not just admitted/selected IDs.
        inputs = {"category_of": {c["id"]: ap.CATEGORY for c in facts}, "required_categories": [],
                  "dependents": {"nexus.1.10": [], "nexus.2.20": ["nexus.3.30"], "nexus.3.30": ["nexus.4.40"], "nexus.4.40": []}}
        self.assertEqual(result["resolution"]["ledger"]["inputs_sha256"], ap.digest(ap.canonical(inputs)))

    def test_all_members_of_unpinned_component_excluded_not_picked_by_id(self):
        result = self.plan_downloads(*self.candidates(4, conflicts=[(1, 2), (2, 3)]))
        self.assertEqual(result["plan"]["install_order"], ["nexus.4.40"])
        self.assertEqual([(r["mod"], r["reason"]) for r in result["resolution"]["ledger"]["entries"]],
                         [(f"nexus.{i}.{i * 10}", "TIE_UNPINNED") for i in (1, 2, 3)])

    def test_pin_neighbours_then_recomputed_unpinned_component(self):
        self.pins(1)
        result = self.plan_downloads(*self.candidates(5, conflicts=[(1, 2), (2, 3), (3, 4)]))
        self.assertEqual(result["resolution"]["selected"], ["nexus.1.10", "nexus.5.50"])
        self.assertEqual([r["reason"] for r in result["resolution"]["ledger"]["entries"]],
                         ["CONFLICT_WITH_OWNER_PIN", "TIE_UNPINNED", "TIE_UNPINNED"])
        req = json.loads(self.store.read(f"a{result['plan_attempt']}/request.json"))
        self.assertEqual(req["pins"], [])  # conflict pins are not category pins

    def test_two_nonadjacent_pins_exclude_all_neighbours(self):
        self.pins(1, 3)
        result = self.plan_downloads(*self.candidates(4, conflicts=[(1, 2), (2, 3), (3, 4)]))
        self.assertEqual(result["resolution"]["selected"], ["nexus.1.10", "nexus.3.30"])
        self.assertEqual([r["mod"] for r in result["resolution"]["ledger"]["entries"]], ["nexus.2.20", "nexus.4.40"])

    def test_conflicting_pins_refuse_before_plan(self):
        self.pins(1, 2)
        planner = mock.Mock(side_effect=AssertionError("contradictory pins must not reach planner"))
        exc = self.stopped("PINS_CONTRADICT", lambda: self.plan_downloads(*self.candidates(conflicts=[(1, 2)]), main=planner))
        self.assertEqual((exc.terminal, exc.exit_code), ("PINS_CONTRADICT", 3))
        planner.assert_not_called()
        self.assertEqual(self.counters["attempts"], 1)
        self.assertFalse((self.run / "a2").exists())

    def test_ineligible_pin_is_void_and_its_component_becomes_unpinned(self):
        self.pins(1)
        result = self.plan_downloads(*self.candidates(4, conflicts=[(1, 2), (2, 3)], unknown=[1]))
        self.assertEqual(result["plan"]["install_order"], ["nexus.4.40"])
        self.assertEqual(result["resolution"]["void_pins"], ["nexus.1.10"])
        self.assertEqual([r["reason"] for r in result["resolution"]["ledger"]["entries"]],
                         ["RUNTIME_UNKNOWN", "TIE_UNPINNED", "TIE_UNPINNED"])

    def test_dependency_cascade_voids_pin_and_reresolves_survivors(self):
        self.pins(1, 3)
        facts, reqs = self.candidates(6, conflicts=[(1, 2), (3, 4), (4, 5)], dependencies={3: [2]})
        result = self.plan_downloads(facts, reqs)
        self.assertEqual(result["resolution"]["void_pins"], ["nexus.3.30"])
        self.assertEqual(result["resolution"]["selected"], ["nexus.1.10", "nexus.5.50", "nexus.6.60"])
        self.assertEqual(result["resolution"]["ledger"]["entries"][1]["cascaded_from"], "nexus.2.20")

    def test_excluded_identity_in_ledger_and_pin_void(self):
        self.pins(1)
        result = self.plan_downloads(*self.candidates(excluded=[1]))
        self.assertEqual(result["resolution"]["ledger"]["entries"][0]["reason"], "CODE_CONTENT")
        self.assertEqual(result["resolution"]["void_pins"], ["nexus.1.10"])
        self.assertEqual(result["plan"]["install_order"], ["nexus.2.20", "nexus.3.30"])

    def test_absent_pin_is_not_silently_void(self):
        self.pins(9)
        self.stopped("PIN_INVALID", lambda: self.plan_downloads(*self.candidates()))
        self.assertFalse((self.run / "a2").exists())

    def test_individual_budget_exclusion_vs_total_budget_no_id_dropping(self):
        self.hw["disk_free_mib"] = 2
        facts, reqs = self.candidates(sizes={1: 3})
        result = self.plan_downloads(facts, reqs)
        self.assertEqual(result["resolution"]["selected"], ["nexus.2.20", "nexus.3.30"])
        self.assertEqual(result["resolution"]["ledger"]["entries"][0]["reason"], "OVER_BUDGET")

    def test_aggregate_budget_exceeded_before_second_synthesis_or_planner(self):
        self.hw["disk_free_mib"] = 2
        planner = mock.Mock(side_effect=AssertionError("over budget must not invoke planner"))
        exc = self.stopped("OVER_BUDGET", lambda: self.plan_downloads(main=planner))
        self.assertEqual((exc.terminal, exc.exit_code), ("OVER_BUDGET", 3))
        self.assertEqual(exc.details["selected"], ["nexus.1.10", "nexus.2.20", "nexus.3.30"])
        self.assertEqual(exc.details["over_budget"], [{"key": "disk_mib", "total": 3, "budget": 2}])
        self.assertEqual(json.loads(self.store.read("a1/resolution.json")), exc.details)
        self.assertEqual(self.counters["attempts"], 1)
        planner.assert_not_called()

    def test_nothing_eligible_empty_and_all_excluded(self):
        planner = mock.Mock(side_effect=AssertionError("nothing to plan"))
        self.stopped("NOTHING_ELIGIBLE", lambda: self.plan_downloads([], {}, main=planner))
        self.assertFalse((self.run / "a1").exists())
        self.stopped("NOTHING_ELIGIBLE", lambda: self.plan_downloads(*self.candidates(2, conflicts=[(1, 2)]), main=planner))
        self.assertFalse((self.run / "a2").exists())
        planner.assert_not_called()

    def test_exclusion_cap_includes_entire_cascade(self):
        self.policy["caps"]["exclusions"] = 1
        exc = self.stopped("CAP_REACHED", lambda: self.resolve(*self.candidates(3, unknown=[1], dependencies={2: [1]})))
        self.assertEqual(exc.exit_code, 3)
        self.assertFalse((self.run / "a1/ledger-1.json").exists())
        self.assertNotIn("exclusions", self.counters)

    def test_ledger_snapshots_self_hash_and_unchanged_source_inputs(self):
        facts, reqs = self.candidates(4, unknown=[1, 2])
        before = raw([facts, reqs])
        result = self.resolve(facts, reqs)
        self.assertEqual(raw([facts, reqs]), before)
        paths = result["ledger"]["snapshots"]
        self.assertEqual(len(paths), 2)
        for path in paths:
            doc = json.loads(self.store.read(path))
            self.assertEqual(doc["self_sha256"], ap.digest(ap.canonical({k: v for k, v in doc.items() if k != "self_sha256"})))
        last = json.loads(self.store.read(paths[-1]))
        self.assertEqual(result["ledger"]["sha256"], last["self_sha256"])
        req = json.loads(self.store.read("a1/request.json"))
        doc = json.loads(self.store.read("a1/catalogue.json"))
        self.stopped("AUTOPILOT_UNLISTED_FILE", lambda: ap.resolve_candidates(self.store, doc, req, {}, "a1"))


class PlanningTests(PlanningFixture):
    def test_two_attempts_then_one_real_plan_bound_exact_and_target_unchanged(self):
        before = tree(self.mo2), tree(self.game_data)
        facts, reqs = self.candidates(4, unknown=[2], excluded=[4])
        with mock.patch.object(modops, "plan_new_modlist", wraps=modops.plan_new_modlist) as planner, \
                mock.patch.object(pipeline.autonomy, "classify", wraps=pipeline.autonomy.classify) as classified:
            result = self.plan_downloads(facts, reqs)
        planner.assert_called_once()
        classified.assert_called_once()
        self.assertEqual(classified.call_args.args[0].stage, "plan")
        self.assertEqual((result["bootstrap_attempt"], result["plan_attempt"]), (1, 2))
        self.assertEqual(self.counters["attempts"], 2)
        self.assertEqual((tree(self.mo2), tree(self.game_data)), before)
        a = json.loads(self.store.read("a1/request.json"))
        b = json.loads(self.store.read("a2/request.json"))
        self.assertEqual(a["exact_selection"], [c["id"] for c in facts])
        self.assertEqual(b["exact_selection"], ["nexus.1.10", "nexus.3.30"])
        self.assertEqual(b["required_categories"], [])
        self.assertEqual(b["optional_categories"], [ap.CATEGORY])
        self.assertEqual(b["search_limit"], 100000)
        self.assertEqual(b["budgets"]["full_plugins"], 249)
        self.assertEqual(result["plan"]["target"], {"inspected": True, "existing_mod_folders": 0, "collisions": []})
        self.assertEqual(set(result["plan"]["install_order"]), set(b["exact_selection"]))
        first = json.loads(self.store.read("a1/catalogue.json"))
        second = json.loads(self.store.read("a2/catalogue.json"))
        self.assertEqual(raw(first["candidates"]), raw(second["candidates"]))
        self.assertEqual(raw(first["catalogue"]["excluded_rows"]), raw(second["catalogue"]["excluded_rows"]))
        self.assertNotEqual(first["catalogue"]["facts_sha256"], second["catalogue"]["facts_sha256"])
        self.assertFalse((self.run / "a1/plan.json").exists())
        paths = [r["path"] for r in self.files]
        for n in (1, 2):
            self.assertLess(paths.index(f"a{n}/request.json"), paths.index(f"a{n}/facts.json"))
        for record in self.files:
            self.store.read(record["path"])

    def test_exact_policy_bytes_not_canonical_reencoding(self):
        facts, requirements = self.candidates(2)
        policy_bytes = raw(self.policy)  # different whitespace from mapping-only canonical binding
        self.assertNotEqual(ap.digest(policy_bytes), ap.digest(ap.canonical(self.policy)))
        for c in facts:
            c["gate"]["policy_sha256"] = ap.digest(policy_bytes)
        self.store.json("hardware.json", self.hw, "hardware")
        with mock.patch.object(pipeline.autonomy, "status", return_value=pipeline.snapshot(digest=ap.digest(policy_bytes))), \
                mock.patch.object(pipeline.autonomy, "load_policy", return_value=(policy_bytes, self.policy)):
            result = ap.plan_downloads(self.store, facts, requirements, (policy_bytes, self.policy), "2026-10-07", "1.6.1170",
                                      "hardware.json", self.game_data, self.mo2)
        self.assertEqual(result["plan"]["review"]["policy_sha256"], ap.digest(policy_bytes))
        self.assertEqual(json.loads(self.store.read("a1/facts.json"))["policy_sha256"], ap.digest(policy_bytes))

    def test_maximum_200_independent_rows_remain_exact_with_fixed_search_limit(self):
        facts, requirements = self.candidates(200)
        result = self.plan_downloads(facts, requirements)
        self.assertEqual(set(result["plan"]["install_order"]), {c["id"] for c in facts})
        self.assertEqual(result["plan"]["search"]["limit"], 100000)
        self.assertLessEqual(result["plan"]["search"]["attempts"], 100000)

    def test_synthesis_row_drift_is_hard_stop_before_command(self):
        original = ap.synthesize_attempt
        def changed(*args, **kw):
            doc = original(*args, **kw)
            if args[1] == 2:
                doc["candidates"][0]["resources"]["disk_mib"] += 1
            return doc
        planner = mock.Mock(side_effect=AssertionError("changed rows cannot be planned"))
        with mock.patch.object(ap, "synthesize_attempt", side_effect=changed):
            self.stopped("AUTOPILOT_SYNTHESIS_CHANGED", lambda: self.plan_downloads(main=planner))
        planner.assert_not_called()

    def test_selected_set_mismatch_hard_stops(self):
        real = modops.plan_new_modlist
        def different(*args, **kwargs):
            doc = real(*args, **kwargs)
            doc["install_order"] = doc["install_order"][:-1]
            doc["selected"] = doc["selected"][:-1]
            return doc
        with mock.patch.object(modops, "plan_new_modlist", side_effect=different):
            self.stopped("AUTOPILOT_SELECTION_CHANGED", lambda: self.plan_downloads())

    def test_attempt_cap_and_retry_counter_are_shared(self):
        self.counters["attempts"] = self.policy["caps"]["attempts"] - 1
        self.stopped("CAP_REACHED", lambda: self.plan_downloads())
        last = self.policy["caps"]["attempts"]
        self.assertTrue((self.run / f"a{last}/catalogue.json").exists())
        self.assertFalse((self.run / f"a{last + 1}").exists())
        self.assertEqual(self.counters["attempts"], last)

    def test_policy_less_than_two_attempts_refused_before_writes(self):
        self.policy["caps"]["attempts"] = 1
        facts, reqs = self.candidates()
        before = tree(self.run)
        exc = self.stopped("POLICY_ATTEMPTS_TOO_LOW", lambda: ap.plan_downloads(self.store, facts, reqs, self.policy,
                           "2026-10-07", "1.6.1170", "absent.json", self.game_data, self.mo2))
        self.assertEqual(exc.exit_code, 3)
        self.assertEqual(tree(self.run), before)

    def test_downloads_to_actual_plan_integration_no_download_or_target_writes(self):
        self.add(1)
        self.add(2)
        self.add(3, members={"scripts/not-executed.pex": b"code rejected"})
        before = tree(self.downloads), tree(self.mo2)
        rows = self.intake()
        candidates = [self.inspect(row) for row in rows]
        requirements = {r["intake"]["id"]: r["requirements"] for r in rows}
        with mock.patch.object(modops, "acquire_get", side_effect=AssertionError("planning never downloads")):
            result = self.plan_downloads(candidates, requirements)
        self.assertEqual(result["plan"]["install_order"], ["nexus.1.10", "nexus.2.20"])
        self.assertEqual(result["resolution"]["ledger"]["entries"][0]["reason"], "CODE_CONTENT")
        self.assertEqual(self.transport.call_count, 9)
        self.assertEqual((tree(self.downloads), tree(self.mo2)), before)


class HardwareBudgetTests(PlanningFixture):
    def test_base_cc_full_light_flagged_esp_and_duplicate_ccc_entries(self):
        (self.game_data / "ccABC.esp").write_bytes(plugin(flags=0x200))
        (self.game_data / "ccDEF.esl").write_bytes(plugin())
        (self.game_data / "ccGHI.esm").write_bytes(plugin(flags=1))
        (self.game_data / "Inactive.esp").write_bytes(b"not enabled, not parsed")
        (self.game_data.parent / "Skyrim.ccc").write_text("ccABC.esp\nccDEF.esl\nccGHI.esm\nCCABC.ESP\nAbsent.esl\n", encoding="utf-8")
        defaults = ap.default_plugin_slots(self.game_data, self.check)
        self.assertEqual(defaults["counts"], {"full_plugins": 6, "light_plugins": 2})
        self.policy["caps"]["disk_bytes"] = 50 << 20
        req = ap.planning_request(self.hw, self.policy, {"disk_bytes": 3 << 20}, defaults, "1.6.1170", ["nexus.1.10"])
        self.assertEqual(req["budgets"], {"disk_mib": 47, "vram_mib": 12288, "ram_mib": 32768,
                                           "full_plugins": 248, "light_plugins": 4094})
        self.assertEqual(req["target_resolution"], {"width": 2560, "height": 1440})

    def test_missing_or_unreadable_defaults_never_assumed_zero(self):
        base = self.game_data / "Skyrim.esm"
        for data in (b"bad", b"TES4\xff\xff\xff\xff"):
            base.write_bytes(data)
            self.stopped("AUTOPILOT_BASE_PLUGINS_UNKNOWN", lambda: ap.default_plugin_slots(self.game_data, self.check))
        base.unlink()
        self.stopped("AUTOPILOT_BASE_PLUGINS_UNKNOWN", lambda: ap.default_plugin_slots(self.game_data, self.check))
        base.write_bytes(plugin())
        (self.game_data.parent / "Skyrim.ccc").write_text("../escape.esl", encoding="utf-8")
        self.stopped("AUTOPILOT_BASE_PLUGINS_UNKNOWN", lambda: ap.default_plugin_slots(self.game_data, self.check))

    def test_owner_activity_callback_during_default_plugin_reads(self):
        self.check.side_effect = ap.Stop("NO_OBSERVATION_OWNER_ACTIVE", "DEFER", 4)
        exc = self.stopped("NO_OBSERVATION_OWNER_ACTIVE", lambda: ap.default_plugin_slots(self.game_data, self.check))
        self.assertEqual(exc.exit_code, 4)

    def test_detect_hardware_real_command_with_only_detection_seams_stubbed(self):
        before = tree(self.mo2)
        with mock.patch.object(modops, "read_gpus", return_value=[{"name": "Synthetic", "vram_bytes": 8 << 30}]), \
                mock.patch.object(modops, "read_display", return_value={"width": 1920, "height": 1080, "refresh_hz": 60}), \
                mock.patch.object(modops, "read_memory_bytes", return_value=16 << 30), \
                mock.patch.object(modops, "read_cpu", return_value={"name": "Synthetic", "logical_cores": 4}), \
                mock.patch.object(modops, "GAME_DATA", str(self.game_data)), \
                mock.patch.object(modops.shutil, "disk_usage", return_value=mock.Mock(free=100 << 30)):
            doc = ap.detect_hardware(self.store, self.mo2)
        self.assertEqual(doc["schema"], "modops.hardware.v1")
        self.assertEqual(modops.plan_hardware(doc)["vram_mib"], 8140)
        self.assertEqual(tree(self.mo2), before)
        self.assertEqual(json.loads(self.store.read("hardware.json")), doc)


class PlanningCommandTests(PlanningFixture):
    def test_nested_reports_preserve_parent_identity_and_success_bytes(self):
        parent = modops.StageReport("outer-autopilot")
        parent.add("PARENT_ONLY")
        before = parent.to_json()
        modops._REPORTS.append(parent)
        try:
            result = self.plan_downloads()
            self.assertIs(modops.report(), parent)
            self.assertEqual(parent.findings, before["findings"])
            self.assertEqual(parent.inputs, {})
            self.assertEqual(parent.outputs, {})
        finally:
            modops._REPORTS.remove(parent)
        doc = json.loads(self.store.read(result["outcome"]))
        self.assertEqual((doc["stage"], doc["exit"]), ("plan", 0))
        self.assertEqual(self.store.read(doc["artifact"]), modops.plan_json_bytes(result["plan"]))
        self.assertIn("SELECTED 3 candidates", doc["stdout"])

    def test_early_system_exit_records_status_but_missing_report_is_not_success(self):
        for i, code in enumerate((0, 2, "synthetic malformed local settings")):
            with self.subTest(code=code):
                result = ap.planning_command(self.store, "plan", [], f"exit{i}", f"exit{i}/plan.json",
                                             main=mock.Mock(side_effect=SystemExit(code)))
                doc = json.loads(self.store.read(result))
                self.assertEqual(doc["exit"], code if type(code) is int else 1)
                self.assertIsNone(doc["report"])
                self.stopped("AUTOPILOT_REPORT_MISSING", lambda: ap.planning_outcome(self.store, result))

    def test_actual_local_setting_system_exit_is_bounded_and_stack_preserved(self):
        settings = self.root / "invalid-settings.json"
        settings.write_text("[]", encoding="utf-8")
        def early(argv):
            with mock.patch.object(modops, "LOCAL_SETTINGS", settings), mock.patch.dict(modops.os.environ, {}, clear=True):
                modops.local_setting("AUTOPILOT_SYNTHETIC_SETTING", "synthetic")
        result = ap.planning_command(self.store, "plan", [], "local-setting", "local-setting/plan.json", main=early)
        doc = json.loads(self.store.read(result))
        self.assertEqual(doc["exit"], 1)
        self.assertIn("must be a JSON object of strings", doc["stderr"])
        self.stopped("AUTOPILOT_REPORT_MISSING", lambda: ap.planning_outcome(self.store, result))

    def test_stack_corruption_refused_and_original_stack_restored(self):
        saved = modops._REPORTS[:]
        def broken(argv):
            modops._REPORTS.append(modops.StageReport("leak"))
            raise SystemExit(0)
        self.stopped("AUTOPILOT_REPORT_STACK_CHANGED", lambda: ap.planning_command(
            self.store, "plan", [], "leak", "leak/plan.json", main=broken))
        self.assertEqual(modops._REPORTS, saved)

    def synthetic_command(self, *, status="PASS", code=0, change=None, artifact=None):
        def main(argv):
            report_path, output_path = Path(argv[argv.index("--report") + 1]), Path(argv[argv.index("--out") + 1])
            rep = modops.StageReport("plan-new-modlist")
            if status == "SKIPPED":
                rep.skipped = True
            elif status == "NEEDS_HUMAN":
                rep.human("NO_COMPATIBLE_SELECTION", "synthetic")
            elif status == "FAIL":
                rep.add("SYNTHETIC_ERROR", "error")
            else:
                rep.add("PLAN_SELECTED")
            body = raw(artifact or {"schema": modops.NEW_PLAN_LEGACY_SCHEMA, "status": "SELECTED", "blocked": []})
            output_path.write_bytes(body)
            rep.outputs[str(output_path)] = ap.digest(body)
            doc = rep.to_json()
            if change:
                change(doc)
            report_path.write_bytes(raw(doc))
            raise SystemExit(code)
        return main

    def test_plan_outcome_closed_unknown_skipped_blocked_and_exit_status_disagreement(self):
        cases = [("SKIPPED", 0), ("PASS", 3), ("NEEDS_HUMAN", 3), ("FAIL", 1), ("PASS", 4), ("PASS", 5)]
        for i, (status, code) in enumerate(cases):
            with self.subTest(status=status, code=code):
                result = ap.planning_command(self.store, "plan", [], f"case{i}", f"case{i}/plan.json",
                                             main=self.synthetic_command(status=status, code=code))
                self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: ap.planning_outcome(self.store, result))
        result = ap.planning_command(self.store, "plan", [], "blocked", "blocked/plan.json",
                  main=self.synthetic_command(artifact={"schema": modops.NEW_PLAN_LEGACY_SCHEMA, "status": "BLOCKED",
                                                         "blocked": [{"code": "BUDGET_EXCEEDS_HARDWARE"}]}))
        self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: ap.planning_outcome(self.store, result))

    def test_wrong_report_schema_stage_or_artifact_hash_refused(self):
        changes = [lambda r: r.update(schema="wrong"), lambda r: r.update(stage="install-new-modlist"),
                   lambda r: r["outputs"].update(dict.fromkeys(r["outputs"], "0" * 64)),
                   lambda r: r.update(status="PASS", human_actions=[{"code": "BLOCKED", "text": "not pass"}])]
        for i, change in enumerate(changes):
            result = ap.planning_command(self.store, "plan", [], f"bad{i}", f"bad{i}/plan.json",
                                         main=self.synthetic_command(change=change))
            self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: ap.planning_outcome(self.store, result))

    def test_all_blocked_plan_codes_are_invariant_breaches(self):
        for i, code in enumerate(("BUDGET_EXCEEDS_HARDWARE", "EXACT_SELECTION_INELIGIBLE", "NO_COMPATIBLE_SELECTION",
                                   "AMBIGUOUS_CHOICE", "SEARCH_LIMIT_REACHED", "AUTONOMY_DISABLED")):
            with self.subTest(code=code):
                result = ap.planning_command(self.store, "plan", [], f"blocked{i}", f"blocked{i}/plan.json",
                            main=self.synthetic_command(status="NEEDS_HUMAN", code=3,
                                change=lambda r: r.update(human_actions=[{"code": code, "text": "synthetic"}]),
                                artifact={"schema": modops.NEW_PLAN_LEGACY_SCHEMA, "status": "BLOCKED", "blocked": [{"code": code}]}))
                exc = self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: ap.planning_outcome(self.store, result))
                self.assertEqual(exc.terminal, "HARD_STOP")

    def test_stop_before_command_writes_and_wall_time_at_return(self):
        self.check.side_effect = ap.Stop("STOPPED", "STOPPED", 3)
        before = tree(self.run)
        self.stopped("STOPPED", lambda: ap.planning_command(self.store, "plan", [], "stopped", "stopped/plan.json"))
        self.assertEqual(tree(self.run), before)
        self.check.side_effect = None
        with mock.patch.object(ap.time, "monotonic", side_effect=[0, self.policy["caps"]["stage_wall_seconds"] + 1]):
            self.stopped("CAP_REACHED", lambda: ap.planning_command(self.store, "plan", [], "late", "late/plan.json",
                                                                    main=self.synthetic_command()))
        self.assertFalse((self.run / "late/plan.json").exists())

    def test_changed_listed_report_or_plan_refused(self):
        result = ap.planning_command(self.store, "plan", [], "changed", "changed/plan.json", main=self.synthetic_command())
        self.assertEqual(ap.planning_outcome(self.store, result)["status"], "SELECTED")
        (self.run / "changed/plan.json").write_bytes(b"changed")
        self.stopped("AUTOPILOT_FILE_CHANGED", lambda: ap.planning_outcome(self.store, result))

    def test_bounded_output_and_no_command_on_disk_cap_stop_or_reused_paths(self):
        def noisy(argv):
            print("x" * 65537)
        self.stopped("AUTOPILOT_COMMAND_OUTPUT_LIMIT", lambda: ap.planning_command(
            self.store, "plan", [], "noisy", "noisy/plan.json", main=noisy))
        self.policy["caps"]["disk_bytes"] = self.counters["disk_bytes"]
        never = mock.Mock(side_effect=AssertionError("no dispatch"))
        self.stopped("CAP_REACHED", lambda: ap.planning_command(self.store, "plan", [], "cap", "cap/plan.json", main=never))
        never.assert_not_called()
        self.stopped("AUTOPILOT_COMMAND_INVALID", lambda: ap.planning_command(self.store, "install", [], "install", "install/receipt.json"))


class OutcomeTableTests(SourceFixture):
    def evidence(self, stage, status="PASS", exit_code=0, codes=(), *, doc=None, mutate=None):
        prefix = f"table{len(self.files)}"
        command = ap.COMMANDS[stage][0]
        rep = modops.StageReport(command)
        for code in codes:
            if status == "NEEDS_HUMAN":
                rep.human(code, "synthetic")
            else:
                rep.add(code, "error" if status in ("FAIL", "ROLLBACK_FAILED") else "warn" if status == "DEFER" else "info",
                        escalate=status if status in ("DEFER", "ROLLBACK_FAILED") else None)
        rep.skipped = status == "SKIPPED"
        artifact, key = None, "synthetic-output"
        expected = None
        if doc is not None:
            if stage == "audit":
                rep.sections["audit"] = doc
            else:
                body = raw(doc)
                artifact = prefix + "/artifact.json"
                self.store.put(artifact, body, stage)
                if stage in ("install", "install-probe"):
                    path = self.root / (prefix + "-receipt.json")
                    path.write_bytes(body)
                    key = str(path)
                    expected = {"path": path, "install_id": "1" * 12}
                rep.outputs[key] = ap.digest(body)
        value = rep.to_json()
        self.assertEqual(value["status"], status)
        if mutate:
            mutate(value)
        self.store.put(prefix + "/report.json", raw(value), stage)
        if stage == "audit" and doc is not None:
            artifact = prefix + "/artifact.json"
            self.store.put(artifact, raw(value), stage)
        result = {"schema": ap.COMMAND_SCHEMA, "stage": stage, "exit": exit_code, "report": prefix + "/report.json",
                  "artifact": artifact, "output_key": key, "stdout": "", "stderr": "",
                  "seal_sha256": ap.digest(b"synthetic command seal identity") if stage in ap.PLAN_DEPENDENT_COMMANDS else None}
        rel = prefix + "/command.json"
        self.store.json(rel, result, stage)
        return rel, expected

    def outcome(self, stage, status="PASS", exit_code=0, codes=(), *, doc=None, mutate=None, **kwargs):
        rel, expected = self.evidence(stage, status, exit_code, codes, doc=doc, mutate=mutate)
        return ap.autopilot_outcome(self.store, rel, expected_install=expected, **kwargs)

    def test_new_internal_stages_reject_malformed_evidence(self):
        for stage in ("selection", "selected-tools", "projection"):
            for index, value in enumerate((None, [], {})):
                with self.subTest(stage=stage, value=value):
                    rel = f"invalid/{stage}/{index}.json"
                    self.store.json(rel, value, stage)
                    self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: ap.internal_outcome(self.store, stage, rel))

    @staticmethod
    def manifest(origin="local"):
        return {"schema": modops.ACQ_SCHEMA, "status": "COMPLETE",
                "items": [{"state": "ACQUIRED", "status": "PASS", "code": "ACQUIRED", "origin": origin}]}

    @staticmethod
    def receipt():
        return {"schema": modops.NI_RECEIPT, "stage": "install", "status": "COMPLETE", "runtime_ready": False,
                "accepted": False, "install_id": "1" * 12}

    @staticmethod
    def audit_doc(status="PASS"):
        return {"schema": modops.AUDIT_SCHEMA, "result": status, "runtime_ready": False, "accepted": False,
                "authorizes_write": False}

    def test_hardware_plan_acquire_install_and_probe_pass_rows(self):
        detected = {"schema": "modops.hardware.v1", "gpu": {"name": "Synthetic", "vram_gib": 8}, "other_gpus": [],
                    "cpu": {"name": "Synthetic", "logical_cores": 4}, "ram_gib": 16, "display": hardware()["display"],
                    "disks_free_gib": {"mo2": 100, "game": 100}, "tier": modops.VRAM_TIERS[0][1], "notes": [],
                    "recommended": {"texture_resolution": "2K", "frame_cap": 60, "max_refresh": 60, "vsync": True, "borderless": True}}
        calls = [("hardware", "PASS", (), detected),
                 ("plan", "PASS", ("PLAN_SELECTED",), {"schema": modops.NEW_PLAN_LEGACY_SCHEMA, "status": "SELECTED", "blocked": []}),
                 ("acquire", "PASS", ("ACQUIRED",), self.manifest()),
                 ("acquire", "PASS", ("ACQUIRED",), self.manifest("cache")),
                 ("install", "PASS", ("INSTALL_COMPLETE",), self.receipt()),
                 ("install", "PASS", ("INSTALL_ALREADY_COMPLETE",), self.receipt()),
                 ("install-probe", "SKIPPED", ("INSTALL_ALREADY_COMPLETE",), self.receipt())]
        with mock.patch.object(pipeline.autonomy, "classify", wraps=pipeline.autonomy.classify) as classified:
            for stage, status, codes, doc in calls:
                with self.subTest(stage=stage, codes=codes):
                    out = self.outcome(stage, status, codes=codes, doc=doc)
                    self.assertIsNone(out["terminal"])
                    self.assertEqual(out["classification"]["kind"], "PASS")
        self.assertEqual(classified.call_count, len(calls))

    def test_s0r3_h3_an_unknown_code_beside_success_evidence_is_hard_stop_through_autopilot_outcome(self):
        """Review S0-3 H3: the production adapter validates the report's ACTUAL codes against the stage contract (tools/autonomy.py COMMAND_STAGE_DIAGNOSTICS) before it reduces
        the report to a row: valid success evidence plus an unknown info or warn code is HARD_STOP AUTOPILOT_OUTCOME_UNLISTED; the explicit diagnostics of the stage still pass."""
        detected = {"schema": "modops.hardware.v1", "gpu": {"name": "Synthetic", "vram_gib": 8}, "other_gpus": [],
                    "cpu": {"name": "Synthetic", "logical_cores": 4}, "ram_gib": 16, "display": hardware()["display"],
                    "disks_free_gib": {"mo2": 100, "game": 100}, "tier": modops.VRAM_TIERS[0][1], "notes": [],
                    "recommended": {"texture_resolution": "2K", "frame_cap": 60, "max_refresh": 60, "vsync": True, "borderless": True}}
        plan = {"schema": modops.NEW_PLAN_LEGACY_SCHEMA, "status": "SELECTED", "blocked": []}
        cases = (("hardware", "PASS", (), detected, ()),
                 ("plan", "PASS", ("PLAN_SELECTED",), plan, ("ACQUISITION_NOT_AUTHORIZED", "TARGET_NOT_INSPECTED")),
                 ("acquire", "PASS", ("ACQUIRED",), self.manifest(), ("ACQUIRE_STALE_PARTIAL", "LOCAL_HASH_MISMATCH")),
                 ("install", "PASS", ("INSTALL_COMPLETE",), self.receipt(), ("RUNTIME_NOT_QUALIFIED", "SKSE_NOT_PROVEN")),
                 ("install", "PASS", ("INSTALL_ALREADY_COMPLETE",), self.receipt(), ("INSTALL_ID",)),
                 ("install-probe", "SKIPPED", ("INSTALL_ALREADY_COMPLETE",), self.receipt(), ("INSTALL_ID",)))
        for stage, status, evidence, doc, diagnostics in cases:
            for unknown in ("BRAND_NEW_INFO_CODE", "PLAN_SELECTED_BUT_ODD"):
                for severity_status in ("info", "warn"):
                    with self.subTest(stage=stage, evidence=evidence, unknown=unknown, severity=severity_status):
                        rel, expected = self.evidence(stage, status, 0, (*evidence, unknown), doc=doc,
                                                      mutate=None if severity_status == "info" else lambda value, u=unknown: [f.update(severity="warn") for f in value["findings"] if f["code"] == u])
                        exc = self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: ap.autopilot_outcome(self.store, rel, expected_install=expected))
                        self.assertEqual(exc.terminal, "HARD_STOP")
                        self.assertIn(unknown, exc.details["codes"])
            for diagnostic in diagnostics:
                with self.subTest(stage=stage, evidence=evidence, diagnostic=diagnostic):
                    out = self.outcome(stage, status, 0, (*evidence, diagnostic), doc=doc)
                    self.assertIsNone(out["terminal"])
                    self.assertEqual(out["classification"]["kind"], "PASS")
        # a hardware report carries no finding at all: any code beside the (code-less) success is unlisted
        self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.outcome("hardware", "PASS", 0, ("PLAN_SELECTED",), doc=detected))
        # each stage lists only its own diagnostics: a real diagnostic of another stage, beside valid success evidence, is unlisted too
        for stage, status, evidence, doc, foreign in (("hardware", "PASS", (), detected, "INSTALL_ID"), ("hardware", "PASS", (), detected, "ACQUIRED"),
                                                      ("plan", "PASS", ("PLAN_SELECTED",), plan, "INSTALL_ID"), ("plan", "PASS", ("PLAN_SELECTED",), plan, "ACQUIRED"),
                                                      ("acquire", "PASS", ("ACQUIRED",), self.manifest(), "ACQUISITION_NOT_AUTHORIZED"),
                                                      ("install", "PASS", ("INSTALL_COMPLETE",), self.receipt(), "ACQUIRED"), ("install", "PASS", ("INSTALL_COMPLETE",), self.receipt(), "PLAN_SELECTED"),
                                                      ("install-probe", "SKIPPED", ("INSTALL_ALREADY_COMPLETE",), self.receipt(), "ACQUISITION_NOT_AUTHORIZED")):
            with self.subTest(stage=stage, foreign=foreign):
                self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.outcome(stage, status, 0, (*evidence, foreign), doc=doc))
        # the audit stage: an audit code the command cannot add is unlisted, the ones it can add pass
        self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.outcome("audit", "PASS", 0, ("AUDIT_BRAND_NEW",), doc=self.audit_doc()))
        out = self.outcome("audit", "PASS", 0, ("AUDIT_JOURNAL_TORN",), doc=self.audit_doc())
        self.assertEqual(out["terminal"], "TRIAL_INSTALLED_AUDITED")

    @staticmethod
    def beside(code, severity="info"):
        """mutate=: add one non-causal finding (information or warning: never an error, an escalation or a human action) to a report of any status."""
        def add(value):
            value["findings"].append({"code": code, "severity": severity, "subject": "", "detail": "", "rule": None})
        return add

    def test_s0r4_k3_every_report_is_held_to_the_contract_of_its_row_through_autopilot_outcome(self):
        """Review S0-4 K3: the report's actual codes are validated against the contract of its row (tools/autonomy.py COMMAND_ROW_CAUSAL and COMMAND_STAGE_DIAGNOSTICS) before the
        row's own handling, for a refusal, a deferral, a stale-input row and an incomplete audit as for a success. Real bound reports through autopilot_outcome."""
        unknown = "BRAND_NEW_INFO_CODE"
        diagnostic = {"acquire": "ACQUIRE_STALE_PARTIAL", "install": "INSTALL_ID"}
        for stage in ("acquire", "install"):
            # exit 1 FAIL with exactly TOOLS_RUNNING
            for severity in ("info", "warn"):
                with self.subTest(row="TOOLS_RUNNING", stage=stage, severity=severity):
                    exc = self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.outcome(stage, "FAIL", 1, ["TOOLS_RUNNING"], mutate=self.beside(unknown, severity)))
                    self.assertEqual((exc.terminal, exc.exit_code), ("HARD_STOP", 1))
                    self.assertIn(unknown, exc.details["codes"])
            with self.subTest(row="TOOLS_RUNNING", stage=stage, listed=diagnostic[stage]):
                exc = self.stopped("TOOLS_RUNNING", lambda: self.outcome(stage, "FAIL", 1, ["TOOLS_RUNNING"], mutate=self.beside(diagnostic[stage])))
                self.assertEqual((exc.terminal, exc.exit_code), ("DEFER", 4))
            # a diagnostic of another stage is no diagnostic of this one
            with self.subTest(row="TOOLS_RUNNING", stage=stage, foreign="AUDIT_JOURNAL_TORN"):
                self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.outcome(stage, "FAIL", 1, ["TOOLS_RUNNING"], mutate=self.beside("AUDIT_JOURNAL_TORN")))
            # exit 4 DEFER
            for severity in ("info", "warn"):
                with self.subTest(row="STAGE_DEFER", stage=stage, severity=severity):
                    exc = self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.outcome(stage, "DEFER", 4, ["ACQUIRE_NETWORK"], mutate=self.beside(unknown, severity)))
                    self.assertEqual((exc.terminal, exc.exit_code), ("HARD_STOP", 1))
            with self.subTest(row="STAGE_DEFER", stage=stage, listed=diagnostic[stage]):
                exc = self.stopped("STAGE_DEFER", lambda: self.outcome(stage, "DEFER", 4, ["ACQUIRE_NETWORK"], mutate=self.beside(diagnostic[stage])))
                self.assertEqual((exc.terminal, exc.exit_code), ("DEFER", 4))
            with self.subTest(row="STAGE_DEFER", stage=stage, unknown_causal=True):
                self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.outcome(stage, "DEFER", 4, ["BRAND_NEW_DEFER"]))
                self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.outcome(stage, "DEFER", 4, ["ACQUIRE_NETWORK", "BRAND_NEW_DEFER"]))
            for code in sorted(pipeline.autonomy.COMMAND_ROW_CAUSAL[(stage, "STAGE_DEFER")]):
                with self.subTest(row="STAGE_DEFER", stage=stage, listed_causal=code):
                    if stage == "acquire" and code == "ACQUIRE_RATE_LIMITED":  # S6b: a provider's rate limit is the RATE_LIMITED terminal of an acquisition, never a plain deferral
                        exc = self.stopped("RATE_LIMITED", lambda: self.outcome(stage, "DEFER", 4, [code]))
                        self.assertEqual((exc.terminal, exc.exit_code), ("RATE_LIMITED", 4))
                    else:
                        self.stopped("STAGE_DEFER", lambda: self.outcome(stage, "DEFER", 4, [code]))
        # only an acquisition has a provider that an earlier refusal halted
        self.assertIn("ACQUIRE_PROVIDER_HALTED", pipeline.autonomy.COMMAND_ROW_CAUSAL[("acquire", "STAGE_DEFER")])
        self.assertNotIn("ACQUIRE_PROVIDER_HALTED", pipeline.autonomy.COMMAND_ROW_CAUSAL[("install", "STAGE_DEFER")])
        self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.outcome("install", "DEFER", 4, ["ACQUIRE_PROVIDER_HALTED"]))
        # the stale-input rows (they are rows only when the owner's programs are also active)
        for reason in ("INSTALL_PLAN_STALE", "INSTALL_TARGET_CHANGED"):
            with self.subTest(row=reason):
                exc = self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.outcome("install", "FAIL", 1, [reason], mutate=self.beside(unknown), owner_active=lambda: True))
                self.assertEqual((exc.terminal, exc.exit_code), ("HARD_STOP", 1))
                exc = self.stopped(reason, lambda: self.outcome("install", "FAIL", 1, [reason], mutate=self.beside("INSTALL_ID"), owner_active=lambda: True))
                self.assertEqual((exc.terminal, exc.exit_code), ("DEFER", 4))
        # the incomplete audit (exit 3, NEEDS_HUMAN)
        passable = sorted(ap.AUDIT_INCOMPLETE_CODES)[0]
        with self.subTest(row="AUDIT_NEEDS_HUMAN"):
            exc = self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.outcome("audit", "NEEDS_HUMAN", 3, [passable], doc=self.audit_doc("NEEDS_HUMAN"), mutate=self.beside(unknown)))
            self.assertEqual(exc.terminal, "HARD_STOP")
            self.assertIn(unknown, exc.details["codes"])
            out = self.outcome("audit", "NEEDS_HUMAN", 3, [passable], doc=self.audit_doc("NEEDS_HUMAN"), mutate=self.beside("AUDIT_JOURNAL_TORN"))
            self.assertEqual(out["terminal"], "TRIAL_INSTALLED_AUDIT_INCOMPLETE")
            self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.outcome("audit", "NEEDS_HUMAN", 3, [passable, "AUDIT_BRAND_NEW"], doc=self.audit_doc("NEEDS_HUMAN")))
            out = self.outcome("audit", "NEEDS_HUMAN", 3, [passable, "AUDIT_LOOSE_DIFFERS"], doc=self.audit_doc("NEEDS_HUMAN"))
            self.assertEqual(out["terminal"], "AUDIT_FINDINGS")
        # stronger outcomes keep precedence: a safety fact, and a rollback failure that an unknown code sits beside
        for fact in ("formal_save_changed", "intent_ambiguous", "protection_failed"):
            with self.subTest(fact=fact):
                self.stopped("AUTOPILOT_SAFETY_FACT", lambda: self.outcome("install", "FAIL", 1, ["TOOLS_RUNNING"], mutate=self.beside(unknown), facts=frozenset({fact})))
                self.stopped("AUTOPILOT_SAFETY_FACT", lambda: self.outcome("acquire", "DEFER", 4, ["BRAND_NEW_DEFER"], facts=frozenset({fact})))
        with self.subTest(row="ROLLBACK_FAILED"):
            for mutate, codes in ((self.beside(unknown), ["INSTALL_ROLLBACK_FAILED"]), (None, ["BRAND_NEW_ROLLBACK_CODE"])):
                exc = self.stopped("ROLLBACK_FAILED", lambda: self.outcome("install", "ROLLBACK_FAILED", 5, codes, mutate=mutate))
                self.assertEqual((exc.terminal, exc.exit_code), ("ROLLBACK_FAILED", 5))

    def test_s0r5_l3_a_failure_only_audit_code_is_no_human_action_through_autopilot_outcome(self):
        """Review S0-5 L3: the audit row's causal codes are the codes the audit emits as human actions (tools/autonomy.py AUDIT_HUMAN_CODES). A failure-only code of the audit (the audit
        raises it with the status FAIL, so a real report that carries it is FAIL, never NEEDS_HUMAN) as a human action of an exit 3 NEEDS_HUMAN report is not a report the audit makes:
        HARD_STOP AUTOPILOT_OUTCOME_UNLISTED, alone and beside any real human code. Real bound reports through autopilot_outcome."""
        incomplete = sorted(ap.AUDIT_INCOMPLETE_CODES)
        for code in ("AUDIT_STATE_INVALID", "AUDIT_ATTEMPT_UNRESOLVED", "AUDIT_ASSET_ADDED", "AUDIT_MISSING_MASTER", "AUDIT_RECEIPT_INVALID"):
            for codes in ([code], [incomplete[0], code], [*incomplete, code], ["AUDIT_LOOSE_DIFFERS", code]):
                with self.subTest(code=code, codes=codes):
                    exc = self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.outcome("audit", "NEEDS_HUMAN", 3, codes, doc=self.audit_doc("NEEDS_HUMAN")))
                    self.assertEqual((exc.terminal, exc.exit_code), ("HARD_STOP", 1))
                    self.assertIn(code, exc.details["codes"])
        # a real human code still gives AUDIT_FINDINGS, beside the incomplete classes or alone; an incomplete-only set still gives TRIAL_INSTALLED_AUDIT_INCOMPLETE
        for codes in (["AUDIT_LOOSE_DIFFERS"], [incomplete[0], "AUDIT_LOOSE_DIFFERS"], [*incomplete, "AUDIT_META_REWRITTEN"]):
            with self.subTest(real=codes):
                self.assertEqual(self.outcome("audit", "NEEDS_HUMAN", 3, codes, doc=self.audit_doc("NEEDS_HUMAN"))["terminal"], "AUDIT_FINDINGS")
        self.assertEqual(self.outcome("audit", "NEEDS_HUMAN", 3, incomplete, doc=self.audit_doc("NEEDS_HUMAN"))["terminal"], "TRIAL_INSTALLED_AUDIT_INCOMPLETE")
        # every code of the table is a row of its own, accepted: the passable classes end incomplete, every other human code ends AUDIT_FINDINGS
        for code in sorted(pipeline.autonomy.AUDIT_HUMAN_CODES):
            with self.subTest(table=code):
                out = self.outcome("audit", "NEEDS_HUMAN", 3, [code], doc=self.audit_doc("NEEDS_HUMAN"))
                self.assertEqual(out["terminal"], "TRIAL_INSTALLED_AUDIT_INCOMPLETE" if code in ap.AUDIT_INCOMPLETE_CODES else "AUDIT_FINDINGS")
        # the refusal does not depend on the run asking for a launch
        self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.outcome("audit", "NEEDS_HUMAN", 3, ["AUDIT_STATE_INVALID"], doc=self.audit_doc("NEEDS_HUMAN"), launch_follows=True))

    @staticmethod
    def audit_notes_report(*cases):
        """A real audit report from the production `_AuditNotes`: each (code, count) is noted `count` times through `notes.human` and the notes are closed, exactly as audit_run does,
        so the report carries the first AUDIT_SHOWN warnings of a code, the truncation warning beyond that and one human action per code."""
        rep = modops.StageReport("audit-new-trial")
        modops._REPORTS.append(rep)
        try:
            notes = modops._AuditNotes()
            for code, count in cases:
                for i in range(count):
                    notes.human(code, f"subject {i}", "detail")
            notes.close()
        finally:
            modops._REPORTS.pop()
        return rep.to_json()

    def test_s0r6_l4_a_truncated_audit_report_keeps_its_terminal_through_autopilot_outcome(self):
        """Review S0-6 L4: `_AuditNotes.close` adds the warning AUDIT_FINDINGS_TRUNCATED when one code has more than AUDIT_SHOWN cases. It is a listed diagnostic of the audit stage, never a
        human action: the exit 3 NEEDS_HUMAN report of a large audit ends AUDIT_FINDINGS, or TRIAL_INSTALLED_AUDIT_INCOMPLETE when every code is an incomplete class, not an unknown outcome.
        Real bound reports made by the production `_AuditNotes`, through autopilot_outcome."""
        limit = modops.AUDIT_SHOWN
        incomplete = sorted(ap.AUDIT_INCOMPLETE_CODES)
        cases = {
            "a real human code one over the limit": ([("AUDIT_LOOSE_DIFFERS", limit + 1)], "AUDIT_FINDINGS"),
            "a real human code far over the limit beside a small incomplete class": ([("AUDIT_LOOSE_DIFFERS", limit + 50), (incomplete[0], 2)], "AUDIT_FINDINGS"),
            "an incomplete class over the limit": ([(incomplete[0], limit + 1)], "TRIAL_INSTALLED_AUDIT_INCOMPLETE"),
            "every incomplete class, two over the limit": ([(code, limit + 1 if index in (0, 3) else 1) for index, code in enumerate(incomplete)], "TRIAL_INSTALLED_AUDIT_INCOMPLETE"),
        }
        for name, (spec, terminal) in cases.items():
            with self.subTest(name):
                real = self.audit_notes_report(*spec)
                self.assertIn("AUDIT_FINDINGS_TRUNCATED", [f["code"] for f in real["findings"]], "the report is a truncated one")
                self.assertNotIn("AUDIT_FINDINGS_TRUNCATED", [h["code"] for h in real["human_actions"]])
                self.assertEqual(real["status"], "NEEDS_HUMAN")
                out = self.outcome("audit", "NEEDS_HUMAN", 3, [h["code"] for h in real["human_actions"]], doc=self.audit_doc("NEEDS_HUMAN"),
                                   mutate=lambda value, r=real: value.update(findings=r["findings"], human_actions=r["human_actions"]))
                self.assertEqual(out["terminal"], terminal)
                self.assertEqual(out["exit"], 3)
        # the listing is what decides it: the same report with another unknown warning in place of the truncation is an unknown outcome
        real = self.audit_notes_report(("AUDIT_LOOSE_DIFFERS", limit + 1))
        other = [dict(f, code="AUDIT_BRAND_NEW_WARNING") if f["code"] == "AUDIT_FINDINGS_TRUNCATED" else f for f in real["findings"]]
        exc = self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.outcome("audit", "NEEDS_HUMAN", 3, ["AUDIT_LOOSE_DIFFERS"], doc=self.audit_doc("NEEDS_HUMAN"),
                                                                                  mutate=lambda value: value.update(findings=other, human_actions=real["human_actions"])))
        self.assertIn("AUDIT_BRAND_NEW_WARNING", exc.details["codes"])
        # and the truncation warning is a diagnostic, not a cause: as a human action it is unlisted
        self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.outcome("audit", "NEEDS_HUMAN", 3, ["AUDIT_FINDINGS_TRUNCATED"], doc=self.audit_doc("NEEDS_HUMAN")))

    def test_audit_pass_all_seven_incomplete_codes_and_other_human_findings(self):
        out = self.outcome("audit", doc=self.audit_doc())
        self.assertEqual(out["terminal"], "TRIAL_INSTALLED_AUDITED")
        for code in ap.AUDIT_INCOMPLETE_CODES:
            with self.subTest(code=code):
                out = self.outcome("audit", "NEEDS_HUMAN", 3, [code], doc=self.audit_doc("NEEDS_HUMAN"))
                self.assertEqual(out["terminal"], "TRIAL_INSTALLED_AUDIT_INCOMPLETE")
                self.assertEqual(out["classification"]["kind"], "FAIL")  # terminal observation, not EXCLUDABLE/PASS
        out = self.outcome("audit", "NEEDS_HUMAN", 3, [*ap.AUDIT_INCOMPLETE_CODES, "AUDIT_LOOSE_DIFFERS"],
                           doc=self.audit_doc("NEEDS_HUMAN"))
        self.assertEqual(out["terminal"], "AUDIT_FINDINGS")
        syntax = ast.parse(inspect.getsource(modops.audit_run))
        emitted = {n.args[0].value for n in ast.walk(syntax) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                   and n.func.attr == "human" and n.args and isinstance(n.args[0], ast.Constant)}
        self.assertTrue(ap.AUDIT_INCOMPLETE_CODES <= emitted)
        self.assertEqual(len(ap.AUDIT_INCOMPLETE_CODES), 7)

    def test_s33d_r3_outcome_write_refusal_chains_from_classified_defer(self):
        import traceback
        for stage in ("acquire", "install"):
            with self.subTest(stage=stage):
                rel, _ = self.evidence(stage, "DEFER", 4, ["ACQUIRE_NETWORK"])
                trial = mock.Mock(a=self.store, owner_active=lambda: False)
                refusal = ap.cap_reached("disk_bytes", 0)
                with mock.patch.object(self.store, "charge", side_effect=refusal):
                    caught = self.stopped("CAP_REACHED", lambda: ap.TrialStages.finish(trial, rel, stage))
                self.assertIs(caught, refusal)
                self.assertIsNot(caught.__cause__, caught)
                self.assertIsInstance(caught.__cause__, ap.Stop)
                self.assertEqual(caught.__cause__.code, "STAGE_DEFER")
                self.assertIn("STAGE_DEFER", "".join(traceback.format_exception(caught)))

    def test_defer_tools_and_activity_qualified_stale_rows(self):
        for stage in ("acquire", "install"):
            for status, code, reason in (("DEFER", 4, "ACQUIRE_NETWORK"), ("FAIL", 1, "TOOLS_RUNNING")):
                with self.subTest(stage=stage, status=status):
                    exc = self.stopped("STAGE_DEFER" if code == 4 else reason,
                                       lambda: self.outcome(stage, status, code, [reason]))
                    self.assertEqual((exc.terminal, exc.exit_code), ("DEFER", 4))
        for reason in ("INSTALL_PLAN_STALE", "INSTALL_TARGET_CHANGED"):
            check = mock.Mock(return_value=True)
            exc = self.stopped(reason, lambda: self.outcome("install", "FAIL", 1, [reason], owner_active=check))
            self.assertEqual(exc.exit_code, 4)
            check.assert_called_once_with()
            for active in (False, None, "active"):
                self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.outcome("install", "FAIL", 1, [reason],
                                                                                 owner_active=lambda: active))
        self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.outcome("install", "FAIL", 1,
                     ["TOOLS_RUNNING", "INSTALL_VERIFY_FAILED"], owner_active=lambda: True))

    def test_rollback_row_and_probe_does_not_accept_it(self):
        exc = self.stopped("ROLLBACK_FAILED", lambda: self.outcome("install", "ROLLBACK_FAILED", 5, ["INSTALL_ROLLBACK_FAILED"]))
        self.assertEqual((exc.terminal, exc.exit_code), ("ROLLBACK_FAILED", 5))
        self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.outcome("install-probe", "ROLLBACK_FAILED", 5, ["INSTALL_ROLLBACK_FAILED"]))
        self.assertEqual(ap.FINAL_FAILURES, {"HARD_STOP", "FAIL", "ROLLBACK_FAILED"})

    def test_unknown_combinations_skips_and_acquire_needs_human_are_hard_stop(self):
        for stage in ap.COMMANDS:
            for status, code, reasons in (("SKIPPED", 0, ()), ("PASS", 4, ()), ("FAIL", 1, ("UNHANDLED",)),
                                           ("NEEDS_HUMAN", 3, ("ACQUIRE_ROUTE_NOT_ALLOWED",))):
                if stage == "audit" and status == "NEEDS_HUMAN":
                    continue
                with self.subTest(stage=stage, status=status):
                    self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.outcome(stage, status, code, reasons))
        self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.outcome("install-probe", "PASS", codes=["INSTALL_ALREADY_COMPLETE"],
                                                                       doc=self.receipt()))
        self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.outcome("install-probe", "SKIPPED", codes=["INSTALL_CHECK_ONLY"],
                                                                       doc=self.receipt()))

    def test_artifact_integrity_schema_and_nonlocal_origins_fail_closed(self):
        for origin in ("https", "nexus", "github-release", None):
            self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.outcome("acquire", doc=self.manifest(origin)))
        self.stopped("AUTOPILOT_ARTIFACT_MISSING", lambda: self.outcome("acquire"))
        self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: self.outcome("acquire", doc={"schema": "wrong"}))
        self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: self.outcome("acquire", doc=self.manifest(),
                     mutate=lambda r: r["outputs"].update(dict.fromkeys(r["outputs"], "0" * 64))))
        self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: self.outcome("audit", doc=self.audit_doc(),
                     mutate=lambda r: r["audit"].update(accepted=True)))
        self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: self.outcome("acquire", "DEFER", 4, ["ACQUIRE_NETWORK"], doc={"schema": "wrong"}))

    def test_formal_and_intent_safety_facts_always_override_allowed_rows(self):
        for fact in ("formal_save_changed", "intent_ambiguous", "protection_failed"):
            self.stopped("AUTOPILOT_SAFETY_FACT", lambda: self.outcome("install", "FAIL", 1, ["TOOLS_RUNNING"], facts=frozenset({fact})))
            self.stopped("AUTOPILOT_SAFETY_FACT", lambda: self.outcome("acquire", doc=self.manifest(), facts=frozenset({fact})))

    def test_probe_receipt_must_be_current_and_plan_derived(self):
        rel, expected = self.evidence("install-probe", "SKIPPED", codes=["INSTALL_ALREADY_COMPLETE"], doc=self.receipt())
        self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: ap.autopilot_outcome(self.store, rel))
        self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: ap.autopilot_outcome(self.store, rel,
                     expected_install=dict(expected, install_id="2" * 12)))
        expected["path"].write_bytes(b"changed after the probe")
        self.stopped("AUTOPILOT_FILE_CHANGED", lambda: ap.autopilot_outcome(self.store, rel, expected_install=expected))


# S5a-PREFS: the synthetic owner SkyrimPrefs.ini (borderless, with the identifying fields the plan discloses).
S5A_PREFS = (b"[Display]\r\nbBorderless=1\r\nsD3DDevice=\"Synthetic GPU\"\r\n"
             b"[Bethesda.net]\r\nuPersistentUuidData0=1\r\nuPersistentUuidData1=2\r\n")


@contextlib.contextmanager
def entry_is_link(*paths):
    """H2b: make the DirEntry metadata of the given paths read as a symbolic link. Preflight now walks every ancestry root down from DirEntry metadata,
    which has no inode on Windows, so the inode-based `_acq_is_link` seams below cannot see the link there; this seam is added next to them, not instead."""
    marked, real = {ap.os.path.normcase(str(p)) for p in paths}, ap.os.scandir

    def scandir(path, *args, **kwargs):
        folder, inner = ap.os.path.normcase(str(path)), real(path, *args, **kwargs)

        class Listing:
            def __enter__(self):
                inner.__enter__()
                return self

            def __exit__(self, *exc):
                return inner.__exit__(*exc)

            def __iter__(self):
                for entry in inner:
                    if ap.os.path.normcase(ap.os.path.join(folder, entry.name)) in marked:
                        yield _Entry(entry.name, mock.Mock(st_mode=stat.S_IFLNK, st_file_attributes=0x400, st_reparse_tag=0xA000000C, st_nlink=1))
                    else:
                        yield entry
        return Listing()
    with mock.patch.object(ap.os, "scandir", scandir):
        yield


@contextlib.contextmanager
def vanish_after_first_lstat(target):
    """Path.lstat of `target` works once (the reader's first look) and then finds no file (the post-read re-check)."""
    real, seen = Path.lstat, []

    def lstat(path, *args, **kwargs):
        if path == target:
            seen.append(path)
            if len(seen) > 1:
                raise FileNotFoundError(str(path))
        return real(path, *args, **kwargs)
    with mock.patch.object(Path, "lstat", lstat):
        yield


@contextlib.contextmanager
def overlong_read():
    """Every opened stream returns NI_INI_LIMIT + 1 bytes from read(): the file grew after the lstat."""
    opened = Path.open

    def grown(path, *args, **kwargs):
        wrapped = mock.MagicMock(wraps=opened(path, *args, **kwargs))
        wrapped.__enter__.return_value = wrapped
        wrapped.__exit__.side_effect = lambda *args: wrapped.close()
        wrapped.read = lambda size=-1: b"x" * ((1 << 20) + 1)
        return wrapped
    with mock.patch.object(Path, "open", grown):
        yield


class TrialFixture(PlanningFixture):
    def setUp(self):
        super().setUp()
        from test_modops_plan_seal import SyntheticSeal
        self.seal_fixture = SyntheticSeal(self, self.root / "s6-fixture")
        def selected_inputs(artifacts):
            inputs = json.loads((artifacts.root / "run.json").read_bytes())["inputs"]
            return self.seal_fixture.selection_inputs(artifacts, policy=self.policy, target=Path(inputs["target"]), trial=inputs["trial"])
        selection_patch = mock.patch.object(ap, "selection_request", side_effect=selected_inputs)
        selection_patch.start()
        self.addCleanup(selection_patch.stop)
        self.before = mock.Mock()
        self.active = mock.Mock(return_value=False)
        policy_path = self.root / "policy.json"
        policy_path.write_bytes(ap.canonical(self.policy))
        for patch in (mock.patch.object(pipeline.autonomy, "status", side_effect=lambda: pipeline.snapshot(digest=ap.digest(ap.canonical(self.policy)))),
                      mock.patch.object(pipeline.autonomy, "POLICY_PATH", policy_path),
                      mock.patch.object(modops, "require_tools_closed"),
                      mock.patch.object(modops, "acquire_get", side_effect=AssertionError("network forbidden")),
                      mock.patch.object(modops, "nexus_query", side_effect=AssertionError("network forbidden")),
                      mock.patch.object(modops, "_seven_zip_download", side_effect=AssertionError("bootstrap forbidden"))):
            patch.start()
            self.addCleanup(patch.stop)
        # The owner's real Documents are never read: the trial seed reads this fixture My Games folder.
        self.prefs_docs = self.root / "prefs-docs"
        self.my_games = self.prefs_docs / "My Games" / "Skyrim Special Edition"
        self.my_games.mkdir(parents=True)
        (self.my_games / "SkyrimPrefs.ini").write_bytes(S5A_PREFS)
        patch = mock.patch.object(modops, "qa_documents_dir", return_value=self.prefs_docs)
        patch.start()
        self.addCleanup(patch.stop)
        tool = self.root / "pinned-tool"
        tool.mkdir()
        for patch in (mock.patch.object(modops, "seven_zip_root", return_value=tool),
                      mock.patch.object(modops, "_seven_zip_managed_valid", return_value=tool / "7z.exe")):
            patch.start()
            self.addCleanup(patch.stop)

    def prepare_trial(self, *, plugins=False, my_games=None, trial="Autopilot"):
        self.add(1, members={"One.esp": plugin()} if plugins else None)
        self.add(2)
        rows = self.intake()
        facts = [self.inspect(row) for row in rows]
        result = self.plan_downloads(facts, {r["intake"]["id"]: r["requirements"] for r in rows})
        return self.seal_trial(result, trial=trial, my_games=my_games)

    def seal_trial(self, result, *, trial, my_games=None):
        prefix = result["plan_path"].rsplit("/", 1)[0]
        paths = {"plan": self.store.path(result["plan_path"]), "candidates": self.store.path(prefix + "/catalogue.json"),
                 "request": self.store.path(prefix + "/request.json"), "hardware": self.store.path("hardware.json"),
                 "facts": self.store.path(prefix + "/facts.json"), "sources": self.store.path(prefix + "/sources/anchor").parent}
        self.seal_fixture.create(paths, target=self.mo2, trial=trial, context=self.seal_fixture.automated_context(paths),
                                 artifacts=self.store, policy=self.policy)
        result["plan_path"] = self.seal_fixture.plan_rel
        self.trial = ap.TrialStages(self.store, result["plan_path"], "hardware.json", self.mo2, trial, self.policy,
                                   before_mutation=self.before, owner_active=self.active, my_games=my_games)
        return result

    def audit_trial(self, receipt_rel, prefix):
        try:
            return self.trial.audit(receipt_rel, prefix)
        except ap.Stop as exc:
            self.fail(f"{exc.code}: {self.store.read(prefix + '/command.json').decode()}")


class TrialStageTests(TrialFixture):
    def test_real_offline_plan_acquire_install_audit_and_byte_protection(self):
        self.prepare_trial()
        before = tree(self.downloads), tree(self.mo2 / "profiles/Existing"), tree(self.game_data)
        temp_before, ensure_before, prestate_before = tempfile.tempdir, modops.ensure_seven_zip, modops.ni_prestate
        with mock.patch.object(pipeline.autonomy, "classify", wraps=pipeline.autonomy.classify) as classified:
            acquired = self.trial.acquire("a2/acquire1")
            installed = self.trial.install_trial(acquired["manifest_path"], "a2/install1")
            target = tree(self.mo2)
            audited = self.audit_trial(installed["receipt_path"], "a2/audit1")
        self.assertEqual([c.args[0].stage for c in classified.call_args_list], ["acquire", "install", "audit"])
        self.assertEqual(audited["terminal"], "TRIAL_INSTALLED_AUDITED")
        self.assertEqual([i["origin"] for i in acquired["document"]["items"]], ["local", "local"])
        self.assertEqual(installed["document"]["install_id"], self.trial.install["install_id"])
        self.assertEqual((tempfile.tempdir, modops.ensure_seven_zip, modops.ni_prestate), (temp_before, ensure_before, prestate_before))
        self.assertEqual(tree(self.mo2), target)
        self.assertEqual((tree(self.downloads), tree(self.mo2 / "profiles/Existing"), tree(self.game_data)), before)
        self.assertGreaterEqual(self.before.call_count, 4)
        for stage in ("acquire1", "install1", "audit1"):
            outcome = json.loads(self.store.read(f"a2/{stage}/outcome.json"))
            self.assertIsNotNone(outcome["report_sha256"])
            self.assertEqual(outcome["exit"], 0)
        self.assertFalse(audited["document"]["runtime_ready"])
        self.assertFalse(audited["document"]["accepted"])
        self.assertEqual(self.counters.get("download_bytes", 0), 0)
        for entry in self.files:
            self.store.read(entry["path"])

    def test_real_plugin_audit_is_incomplete_not_runtime_pass(self):
        self.prepare_trial(plugins=True)
        acquired = self.trial.acquire("a2/acquire1")
        installed = self.trial.install_trial(acquired["manifest_path"], "a2/install1")
        audited = self.audit_trial(installed["receipt_path"], "a2/audit1")
        self.assertEqual((audited["exit"], audited["terminal"]), (3, "TRIAL_INSTALLED_AUDIT_INCOMPLETE"))
        self.assertIn("AUDIT_RECORD_SEMANTICS_NOT_ANALYSED", audited["codes"])

    def test_committed_probe_is_check_only_exact_noop_then_audit(self):
        self.prepare_trial()
        acquired = self.trial.acquire("a2/acquire1")
        self.trial.install_trial(acquired["manifest_path"], "a2/install1")
        before = tree(self.mo2)
        def check(argv):
            self.assertNotIn("--execute", argv)
            return modops.main(argv)
        with mock.patch.object(modops, "ni_execute", side_effect=AssertionError("probe may not execute")):
            probed = self.trial.install_trial(acquired["manifest_path"], "resume1/probe", probe=True, main=check)
        self.assertEqual(probed["status"], "SKIPPED")
        self.assertIn("INSTALL_ALREADY_COMPLETE", probed["codes"])
        self.assertEqual(tree(self.mo2), before)
        self.assertEqual(self.audit_trial(probed["receipt_path"], "resume1/audit")["terminal"], "TRIAL_INSTALLED_AUDITED")

    def test_uncommitted_probe_is_hard_stop_and_never_executes(self):
        self.prepare_trial()
        acquired = self.trial.acquire("a2/acquire1")
        before = tree(self.mo2)
        with mock.patch.object(modops, "ni_execute", side_effect=AssertionError("probe may not execute")):
            self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.trial.install_trial(acquired["manifest_path"], "resume1/probe", probe=True))
        self.assertEqual(tree(self.mo2), before)
        outcome = json.loads(self.store.read("resume1/probe/outcome.json"))
        self.assertEqual(outcome["terminal"], "HARD_STOP")
        desc = json.loads(self.store.read("resume1/probe/command.json"))
        self.assertIsNone(desc["artifact"])

    def test_cache_replay_remains_offline_new_manifest_namespace(self):
        self.prepare_trial()
        one = self.trial.acquire("a2/acquire1")
        before = self.store.read(one["manifest_path"])
        count = self.counters["disk_bytes"]
        two = self.trial.acquire("retry1/acquire")
        self.assertEqual([i["origin"] for i in two["document"]["items"]], ["cache", "cache"])
        self.assertGreater(self.counters["disk_bytes"], count)
        self.assertEqual(self.store.read(one["manifest_path"]), before)
        self.stopped("AUTOPILOT_UNLISTED_FILE", lambda: self.trial.acquire("a2/acquire1"))

    def test_premium_policy_refused_before_writes_and_guards_are_required(self):
        self.prepare_trial()
        self.policy["acquisition"]["routes"].append("nexus_premium")
        before = tree(self.run), tree(self.mo2)
        exc = self.stopped("ROUTE_WOULD_FETCH", lambda: ap.TrialStages(self.store, "a2/plan.json", "hardware.json", self.mo2,
                           "Autopilot", self.policy, before_mutation=self.before, owner_active=self.active))
        self.assertEqual((exc.terminal, exc.exit_code), ("ROUTE_WOULD_FETCH", 3))
        self.assertEqual((tree(self.run), tree(self.mo2)), before)
        self.stopped("AUTOPILOT_GUARD_MISSING", lambda: ap.TrialStages(self.store, "a2/plan.json", "hardware.json", self.mo2,
                     "Autopilot", self.policy, before_mutation=None, owner_active=self.active))

    def test_before_mutation_stop_prevents_acquire_and_install(self):
        self.prepare_trial()
        self.before.side_effect = ap.Stop("FORMAL_SAVE_CHANGED")
        before = tree(self.run), tree(self.mo2)
        self.stopped("FORMAL_SAVE_CHANGED", lambda: self.trial.acquire("a2/acquire1"))
        self.assertEqual((tree(self.run), tree(self.mo2)), before)
        self.before.side_effect = None
        acquired = self.trial.acquire("a2/acquire1")
        self.before.side_effect = ap.Stop("NO_OBSERVATION_OWNER_ACTIVE", "DEFER", 4)
        before = tree(self.run), tree(self.mo2)
        self.stopped("NO_OBSERVATION_OWNER_ACTIVE", lambda: self.trial.install_trial(acquired["manifest_path"], "a2/install1"))
        self.assertEqual((tree(self.run), tree(self.mo2)), before)

    def test_cache_and_install_reservations_stop_before_dispatch(self):
        self.prepare_trial()
        left = self.counters["disk_bytes"]
        original = self.policy["caps"]["disk_bytes"]
        # Spend the budget without altering the bound policy bytes.
        self.counters["disk_bytes"] = original
        main = mock.Mock(side_effect=AssertionError("cap must prevent dispatch"))
        self.stopped("CAP_REACHED", lambda: self.trial.acquire("a2/acquire1", main=main))
        self.assertFalse((self.run / "cache").exists())
        self.counters["disk_bytes"] = left
        acquired = self.trial.acquire("a2/acquire1")
        self.counters["disk_bytes"] = original - (1 << 20)
        before = tree(self.mo2)
        self.stopped("CAP_REACHED", lambda: self.trial.install_trial(acquired["manifest_path"], "a2/install1", main=main))
        self.assertEqual(tree(self.mo2), before)
        main.assert_not_called()

    def test_actual_tools_open_install_refusal_defers_without_target_writes(self):
        self.prepare_trial()
        acquired = self.trial.acquire("a2/acquire1")
        before = tree(self.mo2)
        with mock.patch.object(modops, "require_tools_closed", side_effect=modops.ModopsError("TOOLS_RUNNING", "synthetic MO2")):
            exc = self.stopped("TOOLS_RUNNING", lambda: self.trial.install_trial(acquired["manifest_path"], "a2/install1"))
        self.assertEqual((exc.terminal, exc.exit_code), ("DEFER", 4))
        self.assertEqual(tree(self.mo2), before)
        out = json.loads(self.store.read("a2/install1/outcome.json"))
        self.assertEqual((out["exit"], out["terminal"]), (1, "DEFER"))
        self.active.assert_not_called()  # TOOLS_RUNNING is itself the distinct backend refusal

    def test_interrupted_uncommitted_install_probe_never_recovers_with_execute(self):
        self.prepare_trial()
        acquired = self.trial.acquire("a2/acquire1")
        # Synthetic kill after BEGIN, before first publication, bypassing cleanup
        # only in this test. The actual journal is left unresolved for the probe.
        temp_before, ensure_before, prestate_before = tempfile.tempdir, modops.ensure_seven_zip, modops.ni_prestate
        with mock.patch.object(modops, "ni_stage", side_effect=KeyboardInterrupt()), \
                mock.patch.object(modops, "ni_after_failure"), self.assertRaises(KeyboardInterrupt):
            self.trial.install_trial(acquired["manifest_path"], "a2/torn")
        self.assertEqual((tempfile.tempdir, modops.ensure_seven_zip, modops.ni_prestate), (temp_before, ensure_before, prestate_before))
        journal = next(self.trial.install["path"].parent.glob("attempt-*/journal.jsonl"))
        self.assertEqual([json.loads(line)["event"] for line in journal.read_text().splitlines()], ["BEGIN"])
        before = tree(self.mo2)
        with mock.patch.object(modops, "ni_execute", side_effect=AssertionError("no recovery execution")):
            self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.trial.install_trial(acquired["manifest_path"], "resume1/probe", probe=True))
        self.assertEqual(tree(self.mo2), before)
        self.assertFalse(self.trial.install["path"].exists())

    def test_backend_rollback_failure_propagates_five_no_extra_rollback(self):
        self.prepare_trial()
        acquired = self.trial.acquire("a2/acquire1")
        with mock.patch.object(modops, "ni_stage", side_effect=modops.ModopsError("INSTALL_VERIFY_FAILED", "synthetic")), \
                mock.patch.object(modops, "ni_take_back", return_value=([], ["synthetic protection failure"])) as rollback:
            exc = self.stopped("ROLLBACK_FAILED", lambda: self.trial.install_trial(acquired["manifest_path"], "a2/install1"))
        self.assertEqual((exc.terminal, exc.exit_code), ("ROLLBACK_FAILED", 5))
        rollback.assert_called_once()
        out = json.loads(self.store.read("a2/install1/outcome.json"))
        self.assertEqual(out["exit"], 5)
        self.assertEqual(out["terminal"], "ROLLBACK_FAILED")

    def test_local_miss_never_fetches_and_acquire_needs_human_hard_stops(self):
        self.prepare_trial()
        before = tree(self.mo2), tree(self.downloads)
        with mock.patch.object(modops._Acquirer, "from_local", return_value=None):
            exc = self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.trial.acquire("a2/acquire1"))
        self.assertEqual(exc.terminal, "HARD_STOP")
        self.assertIn("ACQUIRE_ROUTE_NOT_ALLOWED", exc.details["codes"])
        self.assertEqual((tree(self.mo2), tree(self.downloads)), before)

    def test_nonlocal_origin_is_hard_stop_even_on_exit_zero(self):
        self.prepare_trial()
        real = modops._Acquirer.acquired
        def wrong(run, base, item, found, origin):
            return dict(real(run, base, item, found, origin), origin="nexus")
        with mock.patch.object(modops._Acquirer, "acquired", wrong):
            exc = self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.trial.acquire("a2/acquire1"))
        self.assertEqual(exc.details["exit"], 0)
        self.assertEqual(json.loads(self.store.read("a2/acquire1/outcome.json"))["terminal"], "HARD_STOP")

    def test_manifest_validation_precedes_success_outcome_record(self):
        self.prepare_trial()
        def wrong(argv):
            try:
                modops.main(argv)
            except SystemExit as exc:
                self.assertEqual(exc.code, 0)
            manifest = Path(argv[argv.index("--manifest") + 1])
            report = Path(argv[argv.index("--report") + 1])
            doc = json.loads(manifest.read_bytes())
            doc["plan"]["sha256"] = "0" * 64
            manifest.write_bytes(raw(doc))
            rep = json.loads(report.read_bytes())
            rep["outputs"][str(manifest)] = ap.digest(manifest.read_bytes())
            report.write_bytes(raw(rep))
            return 0
        self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: self.trial.acquire("a2/acquire1", main=wrong))
        out = json.loads(self.store.read("a2/acquire1/outcome.json"))
        self.assertEqual(out["terminal"], "HARD_STOP")
        self.assertEqual(out["details"]["cause"], "INSTALL_MANIFEST_OTHER_PLAN")

    def test_missing_pinned_tool_cannot_bootstrap_or_run_install(self):
        self.prepare_trial()
        acquired = self.trial.acquire("a2/acquire1")
        before = tree(self.mo2)
        with mock.patch.object(modops, "_seven_zip_managed_valid", return_value=None):
            exc = self.stopped("TOOL_MISSING", lambda: self.trial.install_trial(acquired["manifest_path"], "a2/install1"))
        self.assertEqual(exc.exit_code, 3)
        self.assertEqual(tree(self.mo2), before)


class JournalTests(TrialFixture):
    def setUp(self):
        super().setUp()
        self.snapshot = {"policy_sha256": ap.digest(ap.canonical(self.policy)), "consent_sha256": "c" * 64,
                         "code_paths": {k: {"honoured": True, "reason": "synthetic"}
                                        for k in ("autopilot", "automated_review", "network_capture", "selected_tools", "automated_acquisition")}}
        self.inputs = {"downloads": str(self.downloads), "target": str(self.mo2), "trial": "Synthetic", "runtime": "1.6.1170"}
        self.preflight = mock.Mock()

    def create(self):
        self.journal = ap.RunJournal.create(self.run, self.snapshot, self.policy, self.inputs,
                                            preflight=self.preflight, check=self.check)
        self.store = self.journal.artifacts
        self.files, self.counters = self.store.files, self.store.counters
        self.adapter = ap.NexusAdapter(self.store, query_once=self.durable_wire, wait=self.wait)
        return self.journal

    def durable_wire(self, query, variables, **bounds):
        current = json.loads((self.run / "run.json").read_bytes())
        self.assertGreater(current["counters"]["network_requests"], 0)
        self.assertIsNotNone(current["active"])
        self.checkpoints.append((current["files"], current["counters"]))
        return self.wire(query, variables, **bounds)

    def inspect_journal(self):
        return ap.RunJournal.inspect(self.run, self.snapshot, self.policy, self.inputs)

    def identify_stage(self):
        def operation(prefix):
            ap.identify_downloads(self.downloads, self.adapter, self.store, prefix)
            return prefix + "/identify.json"
        return self.journal.perform("identify", operation)

    def test_disabled_missing_guard_and_small_cap_refused_before_any_write(self):
        for key in self.snapshot["code_paths"]:
            self.snapshot["code_paths"][key]["honoured"] = False
        exc = self.stopped("AUTONOMY_DISABLED", self.create)
        self.assertEqual(set(exc.details), {"autopilot", "automated_review", "network_capture"})
        self.assertEqual(tree(self.run), [])
        self.preflight.assert_not_called()
        for key in self.snapshot["code_paths"]:
            self.snapshot["code_paths"][key]["honoured"] = True
        self.stopped("AUTOPILOT_GUARD_MISSING", lambda: ap.RunJournal.create(self.run, self.snapshot, self.policy,
                     self.inputs, preflight=None, check=self.check))
        self.policy["caps"]["disk_bytes"] = ap.RUN_LIMIT
        self.snapshot["policy_sha256"] = ap.digest(ap.canonical(self.policy))
        self.stopped("CAP_REACHED", self.create)
        self.assertEqual(tree(self.run), [])

    def test_nonempty_or_incomplete_run_not_adopted_and_missing_parent_not_created(self):
        (self.run / "unrelated").write_bytes(b"keep")
        before = tree(self.run)
        self.stopped("AUTOPILOT_RUN_NOT_EMPTY", self.create)
        self.assertEqual(tree(self.run), before)
        (self.run / "unrelated").unlink()
        (self.run / ap.RUN_MARKER).write_bytes(ap.RUN_MARKER_BYTES)
        self.stopped("AUTOPILOT_RUN_NOT_EMPTY", self.create)
        self.stopped("AUTOPILOT_RUN_INVALID", self.inspect_journal)
        self.stopped("AUTOPILOT_PATH_UNSAFE", lambda: ap.RunJournal.create(self.root / "missing/run", self.snapshot,
                     self.policy, self.inputs, preflight=self.preflight, check=self.check))
        self.assertFalse((self.root / "missing").exists())

    def test_atomic_self_hash_and_reserved_metadata_slots(self):
        real_replace, real_fsync = ap.os.replace, ap.os.fsync
        events = []
        def replace(src, dest):
            self.assertEqual(events[-1], "fsync")
            events.append(Path(dest).name)
            return real_replace(src, dest)
        def fsync(fd):
            events.append("fsync")
            return real_fsync(fd)
        with mock.patch.object(ap.os, "replace", side_effect=replace), mock.patch.object(ap.os, "fsync", side_effect=fsync):
            journal = self.create()
            journal.checkpoint()
        self.assertEqual(events, ["fsync", ap.RUN_MARKER, "fsync", "run.json", "fsync", "run.json"])
        doc = self.inspect_journal()
        self.assertEqual(doc["self_sha256"], ap.digest(ap.canonical({k: v for k, v in doc.items() if k != "self_sha256"})))
        self.assertEqual(doc["counters"]["disk_bytes"], 2 * ap.RUN_LIMIT + len(ap.RUN_MARKER_BYTES))
        self.assertEqual(doc["captured_on"], doc["started"][:10])
        self.assertEqual(list(self.run.glob(".run-write-*")), [])
        self.preflight.assert_called_once()

    def test_real_identify_intake_lifecycle_persists_intent_counters_and_outcomes(self):
        self.create()
        self.add(1)
        self.add(2)
        self.mods[2] = None
        before = tree(self.downloads), tree(self.mo2)
        with mock.patch.object(pipeline.autonomy, "classify", wraps=pipeline.autonomy.classify) as classified:
            ids = self.identify_stage()["document"]
            identify_rel = self.journal.state["outcomes"][0]["evidence"]
            def intake_stage(prefix):
                active = self.inspect_journal()["active"]
                self.assertEqual(active["stage"], "intake")
                self.assertEqual(active["inputs"], [self.store.record(identify_rel)])
                ap.intake_downloads(ids, self.adapter, self.store, prefix, self.journal.state["captured_on"], {})
                return prefix + "/intake.json"
            result = self.journal.perform("intake", intake_stage, inputs=[identify_rel])
        self.assertEqual([r["status"] for r in result["document"]], ["IDENTIFIED", "CAPTURE_INVALID"])
        doc = self.inspect_journal()
        self.assertIsNone(doc["active"])
        self.assertIsNone(doc["terminal"])
        self.assertEqual([r["stage"] for r in doc["outcomes"]], ["identify", "intake"])
        self.assertEqual([c.args[0].stage for c in classified.call_args_list], ["identify", "intake"])
        self.assertEqual(doc["counters"]["network_requests"], 5)
        for row in doc["outcomes"]:
            self.assertEqual(row["report_sha256"], ap.digest(self.store.read(row["evidence"])))
        self.assertEqual((tree(self.downloads), tree(self.mo2)), before)

    def test_exception_and_stop_are_durable_no_progress_after_terminal(self):
        journal = self.create()
        exc = self.stopped("LOOKUP_FAILED", lambda: journal.perform("identify", mock.Mock(side_effect=ap.Stop("LOOKUP_FAILED", "DEFER", 4))))
        self.assertEqual(exc.exit_code, 4)
        doc = self.inspect_journal()
        self.assertEqual((doc["terminal"], doc["outcomes"][0]["classification"]["kind"]), ("DEFER", "DEFER"))
        self.assertIsNone(doc["active"])
        never = mock.Mock()
        self.stopped("AUTOPILOT_FINAL", lambda: journal.perform("identify", never))
        never.assert_not_called()  # a DEFER is not permission for an ad-hoc in-memory retry

    def test_unexpected_exception_becomes_classified_final_hard_stop(self):
        journal = self.create()
        self.stopped("AUTOPILOT_STAGE_EXCEPTION", lambda: journal.perform("capture", mock.Mock(side_effect=KeyError("synthetic"))))
        doc = self.inspect_journal()
        self.assertEqual(doc["terminal"], "HARD_STOP")
        self.assertEqual(doc["outcomes"][0]["classification"]["kind"], "HARD_STOP")

    def test_interruption_retains_active_and_original_manifest_binding(self):
        journal = self.create()
        self.store.put("manifest.json", b"original manifest", "acquire")
        def interrupted(prefix):
            active = self.inspect_journal()["active"]
            self.assertEqual(active["stage"], "install")
            self.assertEqual(active["inputs"], [self.store.record("manifest.json")])
            raise KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            journal.perform("install", interrupted, inputs=["manifest.json"])
        doc = self.inspect_journal()
        self.assertEqual(doc["active"]["stage"], "install")
        self.assertEqual(doc["outcomes"], [])
        self.stopped("AUTOPILOT_INTENT_AMBIGUOUS", lambda: journal.begin("install"))
        self.assertEqual(self.inspect_journal(), doc)

    def test_guard_trips_after_stage_only_reserved_failure_checkpoint_is_written(self):
        journal = self.create()
        def operation(prefix):
            self.check.side_effect = ap.Stop("FORMAL_SAVE_CHANGED")
            return prefix + "/never.json"
        self.stopped("AUTOPILOT_SAFETY_FACT", lambda: journal.perform("quarantine", operation))
        doc = self.inspect_journal()
        self.assertEqual(doc["terminal"], "HARD_STOP")
        self.assertEqual(doc["outcomes"][0]["classification"]["reason"], "FACT:formal_save_changed")
        self.assertEqual(doc["files"], [])

    def test_failed_atomic_checkpoint_preserves_old_state_and_poisoned_instance(self):
        journal = self.create()
        before = (self.run / "run.json").read_bytes()
        with mock.patch.object(ap.os, "replace", side_effect=OSError("synthetic replace failure")), self.assertRaises(OSError):
            journal.begin("install")
        self.assertEqual((self.run / "run.json").read_bytes(), before)
        self.assertIsNone(self.inspect_journal()["active"])
        self.stopped("AUTOPILOT_JOURNAL_UNUSABLE", journal.checkpoint)
        self.stopped("AUTOPILOT_JOURNAL_UNUSABLE", lambda: journal.begin("identify"))
        self.assertEqual(list(self.run.glob(".run-write-*")), [])

    def test_checkpoint_refuses_external_run_change_and_inspection_detects_listed_drift(self):
        journal = self.create()
        self.store.put("listed.json", b"exact", "facts")
        (self.run / "listed.json").write_bytes(b"other")
        self.stopped("AUTOPILOT_FILE_CHANGED", self.inspect_journal)
        (self.run / "listed.json").write_bytes(b"exact")
        (self.run / "run.json").write_bytes(b"{}")
        self.stopped("AUTOPILOT_RUN_CHANGED", journal.checkpoint)
        self.stopped("AUTOPILOT_RUN_INVALID", self.inspect_journal)

    def test_policy_consent_input_drift_and_rechecksummed_structural_corruption(self):
        self.create()
        saved = copy.deepcopy(self.snapshot)
        self.snapshot["consent_sha256"] = "d" * 64
        self.stopped("AUTOPILOT_INPUTS_CHANGED", self.inspect_journal)
        self.snapshot = saved
        self.inputs["trial"] = "Other"
        self.stopped("AUTOPILOT_INPUTS_CHANGED", self.inspect_journal)
        self.inputs["trial"] = "Synthetic"
        original = json.loads((self.run / "run.json").read_bytes())
        for change in (lambda d: d["counters"].update(network_requests=True),
                       lambda d: d.update(attempt=1), lambda d: d.update(terminal="HARD_STOP"),
                       lambda d: d.update(unknown="field"), lambda d: d.update(active={"bad": "intent"})):
            doc = copy.deepcopy(original)
            change(doc)
            doc["self_sha256"] = ap.digest(ap.canonical({k: v for k, v in doc.items() if k != "self_sha256"}))
            (self.run / "run.json").write_bytes(ap.canonical(doc))
            self.stopped("AUTOPILOT_RUN_INVALID", self.inspect_journal)

    def test_hardware_command_lifecycle_is_bound_to_exact_command_and_output(self):
        journal = self.create()
        with mock.patch.object(modops, "read_gpus", return_value=[{"name": "Synthetic", "vram_bytes": 8 << 30}]), \
                mock.patch.object(modops, "read_display", return_value={"width": 1920, "height": 1080, "refresh_hz": 60}), \
                mock.patch.object(modops, "read_memory_bytes", return_value=16 << 30), \
                mock.patch.object(modops, "read_cpu", return_value={"name": "Synthetic", "logical_cores": 4}), \
                mock.patch.object(modops, "GAME_DATA", str(self.game_data)), \
                mock.patch.object(modops.shutil, "disk_usage", return_value=mock.Mock(free=100 << 30)):
            out = journal.perform("hardware", lambda prefix: ap.planning_command(self.store, "hardware", ["--mo2", str(self.mo2)],
                                  prefix, prefix + "/hardware.json"))
        doc = self.inspect_journal()
        self.assertEqual(out["document"]["schema"], "modops.hardware.v1")
        outcome = doc["outcomes"][0]
        command = json.loads(self.store.read(outcome["evidence"]))
        self.assertEqual(outcome["report_sha256"], ap.digest(self.store.read(command["report"])))
        self.assertEqual(outcome["code"], "HARDWARE_COMPLETE")

    def test_unknown_internal_status_and_old_evidence_cannot_advance(self):
        journal = self.create()
        self.store.json("old.json", [], "identify")
        self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: journal.perform("identify", lambda prefix: "old.json"))
        self.assertEqual(self.inspect_journal()["terminal"], "HARD_STOP")

    def test_internal_tables_accept_captures_gates_facts_synthesis_and_refuse_unlisted(self):
        self.create().begin("intake")
        self.add()
        rows = self.intake()
        candidate = self.inspect(rows[0])
        for stage, path in (("identify", "s1/identify.json"), ("intake", "s1/intake.json"),
                            ("capture", "s1/captures/1.json"), ("gate", "s1/gates/nexus.1.10.1.json"),
                            ("gate", "s1/gates/nexus.1.10.2.json"), ("facts", "s1/archive-facts/nexus.1.10.json")):
            self.assertEqual(ap.internal_outcome(self.store, stage, path)["classification"]["kind"], "PASS")
        req = exact_request(candidate["id"])
        req["optional_categories"] = [ap.CATEGORY]
        ap.synthesize_attempt(self.store, 1, req, [candidate], {candidate["id"]: rows[0]["requirements"]}, self.policy, "2026-10-07")
        self.assertEqual(ap.internal_outcome(self.store, "synthesize", "a1/catalogue.json")["code"], "SYNTHESIS_COMPLETE")
        bad = copy.deepcopy(rows)
        bad[0]["status"] = "SURPRISE"
        self.store.json("bad.json", bad, "intake")
        self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: ap.internal_outcome(self.store, "intake", "bad.json"))
        for stage in ("quarantine", "resolve"):
            self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: ap.internal_outcome(self.store, stage, "bad.json"))
        for stage in ("report", "unknown"):
            self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: ap.internal_outcome(self.store, stage, "bad.json"))

    def test_command_refusal_keeps_report_exit_and_classification_not_pipeline_exit(self):
        journal = self.create()
        def project(prefix):
            prepared = self.prepare_trial(trial=self.inputs["trial"])
            rel = prefix + "/projection.json"
            self.store.json(rel, {"plan": prepared["plan_path"], "seal_sha256": self.seal_fixture.sha256,
                                  "binding": self.seal_fixture.current.binding_rel}, "projection")
            return rel
        journal.perform("projection", project)
        def tools_open(argv):
            report_path = Path(argv[argv.index("--report") + 1])
            report = modops.StageReport("acquire-new-modlist")
            report.add("TOOLS_RUNNING", "error", "synthetic", "MO2 open")
            report_path.write_bytes(raw(report.to_json()))
            return 1
        self.stopped("TOOLS_RUNNING", lambda: journal.perform("acquire", lambda prefix:
                     ap._command(self.store, "acquire", [], prefix, prefix + "/manifest.json",
                                 main=tools_open, dispatch_check=self.check)))
        doc = self.inspect_journal()
        row = doc["outcomes"][-1]
        self.assertEqual((row["exit"], row["terminal"], row["classification"]["kind"]), (1, "DEFER", "HARD_STOP"))
        command = json.loads(self.store.read(row["evidence"]))
        self.assertEqual(row["report_sha256"], ap.digest(self.store.read(command["report"])))

    def test_unknown_stop_label_cannot_create_an_unlisted_terminal(self):
        journal = self.create()
        self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: journal.perform("capture",
                     mock.Mock(side_effect=ap.Stop("SURPRISE", "DEFER", 4))))
        doc = self.inspect_journal()
        self.assertEqual(doc["terminal"], "HARD_STOP")
        self.assertEqual(doc["outcomes"][0]["classification"]["kind"], "HARD_STOP")

    def test_r7_failure_table_refuses_audit_success_and_unlisted_defer_stops(self):
        for terminal in ("TRIAL_INSTALLED_AUDITED", "TRIAL_INSTALLED_AUDIT_INCOMPLETE", "AUDIT_FINDINGS", "DEFER"):
            with self.subTest(terminal=terminal):
                self.run = self.root / ("failure-" + terminal)
                journal = self.create()
                self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: journal.perform("capture",
                    mock.Mock(side_effect=ap.Stop(terminal, terminal, ap.TERMINAL_EXITS[terminal]))))
                doc = self.inspect_journal()
                row = doc["outcomes"][-1]
                self.assertEqual((doc["terminal"], row["exit"], row["classification"]["kind"]),
                                 ("HARD_STOP", 1, "HARD_STOP"))
                self.assertIsNone(row["evidence"])

    def test_counter_reset_poisons_checkpoint(self):
        journal = self.create()
        self.store.put("retained.json", b"exact", "facts")
        before = (self.run / "run.json").read_bytes()
        self.counters["disk_bytes"] -= 1
        self.stopped("AUTOPILOT_RUN_CHANGED", journal.checkpoint)
        self.assertEqual((self.run / "run.json").read_bytes(), before)
        self.assertEqual(self.inspect_journal()["files"][0]["path"], "retained.json")

    def test_removed_file_record_poisons_checkpoint_without_changing_durable_bytes(self):
        journal = self.create()
        self.store.put("retained.json", b"exact", "facts")
        self.store.put("second.json", b"other", "facts")
        before = (self.run / "run.json").read_bytes()
        self.files.pop(0)
        self.stopped("AUTOPILOT_RUN_CHANGED", journal.checkpoint)
        self.assertEqual((self.run / "run.json").read_bytes(), before)
        self.assertEqual([row["path"] for row in self.inspect_journal()["files"]], ["retained.json", "second.json"])
        self.stopped("AUTOPILOT_JOURNAL_UNUSABLE", journal.checkpoint)
        self.assertEqual((self.run / "run.json").read_bytes(), before)

    def test_changed_bound_policy_rejected_without_writes(self):
        self.create()
        before = tree(self.run)
        self.policy["owner_pins"] = {"another.feature": "keep"}
        self.snapshot["policy_sha256"] = ap.digest(ap.canonical(self.policy))
        self.stopped("AUTOPILOT_INPUTS_CHANGED", self.inspect_journal)
        self.assertEqual(tree(self.run), before)

    def test_internal_gate_lookup_failure_defers_not_excludes(self):
        self.create()
        self.store.json("lookup.json", {"verdict": "EXCLUDE", "stage": "identity", "reasons": ["LOOKUP_FAILED"], "facts": {}}, "gate")
        exc = self.stopped("LOOKUP_FAILED", lambda: ap.internal_outcome(self.store, "gate", "lookup.json"))
        self.assertEqual((exc.terminal, exc.exit_code), ("DEFER", 4))

    def test_monotonic_ledger_binding_persisted_and_no_reset(self):
        journal = self.create()
        sources, reqs = self.candidates(3, unknown=[2])
        req = ap.planning_request(self.hw, self.policy, self.counters,
                                 ap.default_plugin_slots(self.game_data, self.check), "1.6.1170", [c["id"] for c in sources])
        cat = ap.synthesize_attempt(self.store, 1, req, sources, reqs, self.policy, "2026-10-07")
        resolved = ap.resolve_candidates(self.store, cat, req, {}, "a1")
        journal.bind_resolution("a1/resolution.json")
        binding = self.inspect_journal()["ledger"]
        self.assertEqual(binding["sha256"], resolved["ledger"]["sha256"])
        self.assertEqual(binding["inputs_sha256"], resolved["ledger"]["inputs_sha256"])
        removed = copy.deepcopy(resolved)
        ledger = removed["ledger"]
        ledger.update(entries=[], snapshots=[])
        ledger["sha256"] = ap.digest(ap.canonical({"schema": pipeline.autonomy.LEDGER_SCHEMA,
                                                  "inputs_sha256": ledger["inputs_sha256"], "entries": []}))
        self.store.json("reset.json", removed, "resolve")
        self.stopped("AUTOPILOT_LEDGER_INVALID", lambda: journal.bind_resolution("reset.json"))
        self.assertEqual(self.inspect_journal()["ledger"], binding)


class DriverTests(TrialFixture):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # One real full pipeline for assertions about already-recorded artifacts.
        # Live interruption/mutation tests below still execute their own pipeline.
        f = cls()
        f.class_fixture = True
        f.setUp()
        try:
            f.add(1)
            f.add(2)
            f.protected_before = tree(f.downloads), tree(f.mo2 / "profiles/Existing"), tree(f.game_data)
            driver = f.build()
            f.planning_stages = []
            original = modops.plan_new_modlist
            def planned(*args, **kwargs):
                f.planning_stages.append(f.inspect_journal()["active"]["stage"])
                return original(*args, **kwargs)
            tool_module = ap.toolchain_module()
            f.selected_calls = []
            real_selected = tool_module.selected_command
            def selected(api, root, action, ledger=None):  # S6b: what the pipeline hands to every selected-tool action
                f.selected_calls.append((action, ledger))
                return real_selected(api, root, action, ledger)
            with mock.patch.object(modops, "plan_new_modlist", side_effect=planned), mock.patch.object(tool_module, "selected_command", selected):
                f.result = driver.run()
            f.prepared_tree = tree(f.run), tree(f.mo2)
            cls.prepared = f
        finally:
            # Restore all process/provider/tool patches now, not after the class.
            # Only the synthetic files remain alive through addClassCleanup.
            try:
                f.known_folder_sentinel.assert_not_called()
            finally:
                if not f.doCleanups():
                    raise AssertionError("prepared driver fixture cleanup failed")

    def prepared_copy(self):
        return self.copy_prepared(self.prepared)

    create = JournalTests.create
    durable_wire = JournalTests.durable_wire
    inspect_journal = JournalTests.inspect_journal

    def setUp(self):
        super().setUp()
        self.preflight = mock.Mock()
        self.inputs = {"downloads": str(self.downloads), "target": str(self.mo2), "trial": "Synthetic", "runtime": "1.6.1170"}
        self.dispatches = []
        for patch in (mock.patch.object(modops, "read_gpus", return_value=[{"name": "Synthetic", "vram_bytes": 8 << 30}]),
                      mock.patch.object(modops, "read_display", return_value={"width": 1920, "height": 1080, "refresh_hz": 60}),
                      mock.patch.object(modops, "read_memory_bytes", return_value=16 << 30),
                      mock.patch.object(modops, "read_cpu", return_value={"name": "Synthetic", "logical_cores": 4}),
                      mock.patch.object(modops, "GAME_DATA", str(self.game_data)),
                      mock.patch.object(modops.shutil, "disk_usage", return_value=mock.Mock(free=100 << 30))):
            patch.start()
            self.addCleanup(patch.stop)

    def build(self, **kwargs):
        from test_modops_autonomy_supply import runner
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        self.snapshot = {"policy_sha256": ap.digest(ap.canonical(self.policy)), "consent_sha256": "c" * 64,
                         "code_paths": {k: {"honoured": True, "reason": "synthetic"}
                                        for k in ("autopilot", "automated_review", "network_capture", "selected_tools", "automated_acquisition")}}
        self.create()
        def main(argv):
            current = self.inspect_journal()
            self.assertIsNotNone(current["active"])
            self.assertEqual(len(current["outcomes"]) + 1, current["active"]["sequence"])
            self.dispatches.append((current["active"]["stage"], argv))
            return modops.main(argv)
        options = {"before_mutation": self.before, "owner_active": self.active, "query_once": self.durable_wire,
                   "wait": self.wait, "runner": runner(), "main": main}
        options.update(kwargs)
        self.driver = ap.DownloadsDriver(self.journal, self.policy, self.game_data, **options)
        return self.driver

    def test_qualification_unchanged_stops_before_selection_dispatch_and_ledger(self):
        self.add(1)
        driver = self.build()
        compare = ap.qualification_reentry
        def unchanged(request, prior):
            return compare(request, {"terminal": "NOT_QUALIFIED", "sha256": ap.qualification_digest(request)})
        with mock.patch.object(ap, "qualification_reentry", side_effect=unchanged), self.assertRaises(ap.Stop) as refused:
            driver.run()
        self.assertEqual((refused.exception.terminal, refused.exception.exit_code), ("NOT_QUALIFIED", 3))
        self.assertFalse(any(argv[0] == "select-candidates" for _, argv in self.dispatches))
        self.assertFalse((self.run / "work/acq-ledger/ledger.json").exists())

    def test_qualification_changed_proceeds_through_real_selection(self):
        self.add(1)
        driver = self.build()
        driver.a.prior_qualification = {"terminal": "UNKNOWN", "sha256": "0" * 64}
        result = driver.run()
        self.assertTrue(any(argv[0] == "select-candidates" for _, argv in self.dispatches))
        self.assertEqual(result["terminal"], "TRIAL_INSTALLED_AUDITED")

    def test_full_fresh_driver_durable_edges_exact_plan_manifest_receipt_and_protection(self):
        f = self.prepared
        self.prepared_copy()
        before = f.protected_before
        driver, result = f.driver, f.result
        # S4/S5 authorize the exact projection; no legacy planner is called.
        self.assertEqual(f.planning_stages, [])
        self.assertEqual((result["terminal"], result["exit"]), ("TRIAL_INSTALLED_AUDITED", 0))
        doc = self.inspect_journal()
        stages = [r["stage"] for r in doc["outcomes"]]
        self.assertEqual(stages, ["hardware", "identify", "capture", "capture", "intake"] +
                         ["quarantine", "gate", "gate", "facts"] * 2 +
                         ["synthesize", "resolve", "synthesize", "selection", "selected-tools", "projection", "acquire", "install", "audit"])
        self.assertEqual([stage for stage, _ in f.dispatches], ["hardware", "selection", "acquire", "install", "audit"])
        self.assertEqual((doc["counters"]["attempts"], doc["counters"]["network_requests"]), (2, 6))
        self.assertEqual(doc["counters"]["download_bytes"], 0)
        # S6b: the run owns one durable acquisition ledger, bound by a listed journal artifact; the selected-tool and acquisition operations charged it (local copies: no request)
        supply = ap.api.toolkit_sibling("autonomy_supply")
        binding_rel = next(r["path"] for r in doc["files"] if r["path"].endswith("/ledger-binding.json"))
        binding = json.loads(self.store.read(binding_rel))
        ledger = supply.AcqLedger.load(f.run / ap.LEDGER_REL)
        index_raw = self.store.read(supply.EVIDENCE_INDEX_REL)
        index = supply.read_acquisition_evidence_index(f.run, ap.digest(index_raw))
        self.assertEqual(index["ledger"]["sha256"], ap.digest((f.run / ap.LEDGER_REL).read_bytes()))
        self.assertEqual(self.store.record(supply.EVIDENCE_INDEX_REL)["sha256"], ap.digest(index_raw))
        self.assertEqual(self.store.record(supply.EVIDENCE_LEDGER_REL)["sha256"], index["ledger"]["sha256"])
        self.assertEqual((binding["series"], binding["policy_sha256"], binding["carried_from"]), (ledger.series, ledger.policy_sha256, ledger.carried_from))
        self.assertEqual((ledger.counters["network_requests"], ledger.counters["attempts"], ledger.stop), (doc["counters"]["network_requests"], doc["counters"]["attempts"], None),
                         "capture requests and resolution attempts share the ledger; local acquisition added no request")
        self.assertEqual(ledger.counters["download_bytes"], 0, "the local archives were materialized through the shared ledger as disk spend, not as downloads")
        self.assertGreater(ledger.counters["disk_bytes"], 0)
        acquire_argv = next(argv for stage, argv in f.dispatches if stage == "acquire")
        flag = lambda name: acquire_argv[acquire_argv.index(name) + 1]  # the acquire command is handed the ledger, its exact digest and the bound predecessor
        self.assertEqual(flag("--budget-ledger"), str(f.run / ap.LEDGER_REL))
        self.assertRegex(flag("--budget-ledger-sha256"), r"[0-9a-f]{64}")
        self.assertEqual(flag("--budget-carried-from"), "none")
        self.assertEqual([a for a, _ in f.selected_calls], ["validate", "provision", "seal", "verify"])
        self.assertTrue(all(isinstance(passed, supply.AcqLedger) and passed.series == ledger.series for _, passed in f.selected_calls),
                        "every selected-tool action runs under the run's one ledger")
        self.assertIsNone(doc["active"])
        for row in doc["outcomes"]:
            self.assertEqual(row["classification"]["kind"], "PASS")
            self.assertTrue(row["evidence"].startswith(f"stages/{row['sequence']:05d}-{row['stage']}/"))
        plan, manifest, receipt = (driver.document(result[k]) for k in ("plan", "manifest", "receipt"))
        self.assertEqual((manifest["seal_sha256"], receipt["plan"]["seal_sha256"]), (plan["seal"]["sha256"],) * 2)
        seal_rel = next(r["path"] for r in doc["files"] if r["path"].endswith("/plan-seal.json"))
        self.assertEqual(ap.toolchain_module()._selected_digest(json.loads(self.store.read(seal_rel))), plan["seal"]["sha256"])
        self.assertEqual(plan["install_order"], ["nexus.1.10", "nexus.2.20"])
        self.assertEqual(receipt["manifest"]["sha256"], ap.digest(self.store.read(result["manifest"])))
        self.assertEqual(receipt["plan"]["sha256"], ap.digest(self.store.read(result["plan"])))
        self.assertEqual([i["origin"] for i in manifest["items"]], ["local", "local"])
        self.assertEqual(receipt["inputs"], plan["inputs"])
        self.assertFalse(receipt["accepted"])
        self.assertFalse(receipt["runtime_ready"])
        self.assertEqual((tree(f.downloads), tree(f.mo2 / "profiles/Existing"), tree(f.game_data)), before)
        before = tree(f.run), tree(f.mo2)
        self.stopped("AUTOPILOT_FINAL", driver.run)
        self.assertEqual((tree(f.run), tree(f.mo2)), before)

    def test_plugin_trial_has_durable_audit_incomplete_not_runtime_pass(self):
        self.add(members={"One.esp": plugin()})
        result = self.build().run()
        self.assertEqual((result["terminal"], result["exit"]), ("TRIAL_INSTALLED_AUDIT_INCOMPLETE", 3))
        last = self.inspect_journal()["outcomes"][-1]
        self.assertEqual((last["exit"], last["classification"]["kind"]), (3, "FAIL"))

    def test_unidentified_duplicate_capture_invalid_and_code_archives_remain_reportable(self):
        path = self.add(1)
        (self.downloads / "duplicate.zip").write_bytes(path.read_bytes())
        unknown = self.add(2)
        del self.hits[supply.hash_archive(unknown)["md5"]]
        self.add(3)
        self.mods[3] = None
        self.add(4, members={"scripts/excluded.pex": b"not executed"})
        before = tree(self.downloads)
        driver = self.build()
        result = driver.run()
        rows = driver.document(result["intake"])
        self.assertEqual([r["status"] for r in rows], ["IDENTIFIED", "NOT_FOUND", "CAPTURE_INVALID", "IDENTIFIED", "DUPLICATE_ARCHIVE"])
        self.assertEqual(driver.document(result["plan"])["install_order"], ["nexus.1.10"])
        resolution = driver.document(result["resolution"])
        self.assertEqual([(r["mod"], r["reason"]) for r in resolution["ledger"]["entries"]], [("nexus.4.40", "CODE_CONTENT")])
        self.assertEqual(self.inspect_journal()["ledger"]["sha256"], resolution["ledger"]["sha256"])
        invalid_sha = supply.hash_archive(self.downloads / "3-30.zip")["sha256"]
        self.assertFalse((self.run / "q" / invalid_sha).exists())
        quarantines = [driver.document(row["evidence"]) for row in self.inspect_journal()["outcomes"]
                       if row["stage"] == "quarantine" and row["evidence"] is not None]
        self.assertTrue(quarantines)  # the real driver did quarantine eligible archives
        self.assertNotIn(invalid_sha, [row["sha256"] for row in quarantines])
        self.assertEqual(tree(self.downloads), before)

    def test_threat_deletes_only_disposable_copy_with_valid_listed_history(self):
        from test_modops_autonomy_supply import runner, scan_record
        path = self.add()
        sha = supply.hash_archive(path)["sha256"]
        before = tree(self.downloads), tree(self.mo2)
        driver = self.build(runner=runner(scan_record(exit_code=2, reason="NONZERO_EXIT", threats=["Synthetic.Test"])))
        self.stopped("NOTHING_ELIGIBLE", driver.run)
        doc = self.inspect_journal()
        self.assertEqual(doc["terminal"], "NOTHING_ELIGIBLE")
        self.assertFalse((self.run / "q" / sha / path.name).exists())
        ledger = driver.document(doc["ledger"]["resolution"])["ledger"]
        self.assertEqual(ledger["entries"][0]["reason"], "THREAT")
        self.assertEqual((tree(self.downloads), tree(self.mo2)), before)
        self.assertEqual([s for s, _ in self.dispatches], ["hardware"])

    def test_unpinned_overlap_tie_excludes_all_and_never_plans(self):
        for mid in (1, 2):
            self.add(mid, members={"textures/shared.dds": str(mid).encode()})
        driver = self.build()
        self.stopped("NOTHING_ELIGIBLE", driver.run)
        doc = self.inspect_journal()
        self.assertEqual(doc["counters"]["exclusions"], 2)
        resolved = driver.document(doc["ledger"]["resolution"])
        self.assertEqual([e["reason"] for e in resolved["ledger"]["entries"]], ["TIE_UNPINNED"] * 2)
        self.assertEqual(len(resolved["ledger"]["snapshots"]), 2)
        self.assertEqual(doc["outcomes"][-1]["evidence"], doc["ledger"]["resolution"])
        self.assertEqual([s for s, _ in self.dispatches], ["hardware"])

    def test_owner_pin_keeps_only_conflict_free_selection(self):
        self.pins(1)
        for mid in (1, 2):
            self.add(mid, members={"textures/shared.dds": str(mid).encode()})
        driver = self.build()
        result = driver.run()
        self.assertEqual(driver.document(result["plan"])["install_order"], ["nexus.1.10"])
        self.assertEqual(driver.document(result["resolution"])["ledger"]["entries"][0]["reason"], "CONFLICT_WITH_OWNER_PIN")

    def test_contradictory_pins_are_terminal_before_second_synthesis_or_plan(self):
        self.pins(1, 2)
        for mid in (1, 2):
            self.add(mid, members={"textures/shared.dds": str(mid).encode()})
        self.stopped("PINS_CONTRADICT", self.build().run)
        doc = self.inspect_journal()
        self.assertEqual((doc["terminal"], doc["counters"]["attempts"]), ("PINS_CONTRADICT", 1))
        self.assertEqual([s for s, _ in self.dispatches], ["hardware"])

    def test_empty_downloads_terminal_durable_without_invalid_empty_request(self):
        self.stopped("NOTHING_ELIGIBLE", self.build().run)
        doc = self.inspect_journal()
        self.assertEqual(doc["terminal"], "NOTHING_ELIGIBLE")
        self.assertEqual(doc["counters"]["attempts"], 0)
        self.assertFalse(any(r["path"].endswith("request.json") for r in doc["files"]))

    def test_network_defer_durable_at_capture_not_a_candidate_exclusion(self):
        self.add()
        driver = self.build()
        error = modops.ModopsError("NEXUS_RATE_LIMIT", "synthetic")
        error.response_bytes = 0
        original = driver.adapter.query_once
        def wire(query, variables, **kw):
            if "modFiles(" in query:
                raise error
            return original(query, variables, **kw)
        driver.adapter.query_once = wire
        self.stopped("LOOKUP_FAILED", driver.run)
        doc = self.inspect_journal()
        self.assertEqual((doc["stage"], doc["terminal"], doc["counters"]["network_requests"]), ("capture", "DEFER", 3))
        self.assertEqual(doc["outcomes"][-1]["classification"]["kind"], "DEFER")
        self.wait.assert_not_called()
        self.stopped("AUTOPILOT_FINAL", driver.run)  # resume remains a separate unimplemented operation

    def test_quarantine_protection_failure_prevents_copy_and_is_classified(self):
        self.add()
        self.before.side_effect = ap.Stop("FORMAL_SAVE_CHANGED")
        self.stopped("AUTOPILOT_SAFETY_FACT", self.build().run)
        doc = self.inspect_journal()
        self.assertEqual(doc["stage"], "quarantine")
        self.assertEqual(doc["outcomes"][-1]["classification"]["reason"], "FACT:formal_save_changed")
        self.assertFalse((self.run / "q").exists())

    def test_partial_run_and_missing_guard_cannot_be_reentered(self):
        driver = self.build()
        before = tree(self.run)
        self.stopped("AUTOPILOT_GUARD_MISSING", lambda: ap.DownloadsDriver(self.journal, self.policy, self.game_data,
                     before_mutation=None, owner_active=self.active))
        self.assertEqual(tree(self.run), before)
        self.journal.begin("identify")
        before = tree(self.run)
        self.stopped("AUTOPILOT_INTENT_AMBIGUOUS", driver.run)
        self.assertEqual(tree(self.run), before)
        self.assertEqual(self.dispatches, [])

    def test_synthesis_row_drift_is_rejected_before_plan(self):
        self.add()
        driver = self.build()
        original = syn.synthesize
        calls = []
        def changed(*args, **kwargs):
            result = original(*args, **kwargs)
            calls.append(1)
            if len(calls) == 2:
                doc = syn.decode(result)
                doc["candidates"][0]["resources"]["disk_mib"] += 1
                result = ap.canonical(doc)
            return result
        with mock.patch.object(syn, "synthesize", side_effect=changed):
            self.stopped("AUTOPILOT_SYNTHESIS_CHANGED", driver.run)
        self.assertEqual(self.inspect_journal()["terminal"], "HARD_STOP")
        self.assertEqual([s for s, _ in self.dispatches], ["hardware"])

    def test_malformed_selector_refusal_is_not_nothing_eligible(self):
        self.add()
        driver = self.build()
        main = driver.main
        def malformed(argv):
            if argv[0] == "select-candidates":
                print(json.dumps({"status": "BLOCKED"}))
                return 3
            return main(argv)
        driver.main = malformed
        before = tree(self.mo2)
        self.stopped("AUTOPILOT_EVIDENCE_INVALID", driver.run)
        self.assertEqual(self.inspect_journal()["terminal"], "HARD_STOP")
        self.assertFalse(any(row["stage"] in ("acquire", "ownership", "install") for row in self.inspect_journal()["outcomes"]))
        self.assertEqual(tree(self.mo2), before)

    def test_selected_mismatch_rejected_before_acquire(self):
        self.add()
        driver = self.build()
        before = tree(self.mo2)
        original = modops.project_selected_plan
        changed_once = False
        def changed(*args, **kwargs):
            nonlocal changed_once
            doc = original(*args, **kwargs)
            if not changed_once:
                doc.update(install_order=[], selected=[])
                changed_once = True
            return doc
        with mock.patch.object(modops, "project_selected_plan", side_effect=changed):
            self.stopped("AUTOPILOT_SELECTION_CHANGED", driver.run)
        self.assertEqual(self.inspect_journal()["terminal"], "HARD_STOP")
        self.assertEqual([s for s, _ in self.dispatches], ["hardware", "selection"])
        self.assertTrue(self.store.current_seal.failed)
        self.assertEqual(tree(self.mo2), before)

    def test_interrupted_install_retains_exact_original_inputs_no_automatic_replay(self):
        self.add()
        driver = self.build()
        with mock.patch.object(modops, "ni_stage", side_effect=KeyboardInterrupt()), \
                mock.patch.object(modops, "ni_after_failure"), self.assertRaises(KeyboardInterrupt):
            driver.run()
        doc = self.inspect_journal()
        self.assertEqual(doc["active"]["stage"], "install")
        refs = {r["path"]: r for r in doc["active"]["inputs"]}
        acquired = driver.document(doc["outcomes"][-1]["evidence"])
        self.assertEqual(refs[acquired["artifact"]], self.store.record(acquired["artifact"]))
        journals = list(self.mo2.glob("modops/new-installs/*/attempt-*/journal.jsonl"))
        self.assertEqual(len(journals), 1)
        self.assertEqual([json.loads(line)["event"] for line in journals[0].read_text().splitlines()], ["BEGIN"])
        before = tree(self.mo2), tree(self.run)
        self.stopped("AUTOPILOT_INTENT_AMBIGUOUS", driver.run)
        self.assertEqual((tree(self.mo2), tree(self.run)), before)

    def test_disk_cap_before_command_dispatch_is_durable(self):
        self.add()
        driver = self.build()
        self.store.charge(self.policy["caps"]["disk_bytes"] - self.counters["disk_bytes"])
        self.stopped("CAP_REACHED", driver.run)
        doc = self.inspect_journal()
        self.assertEqual((doc["stage"], doc["terminal"]), ("hardware", "CAP_REACHED"))
        self.assertEqual(self.dispatches, [])
        self.assertFalse((self.run / "q").exists())

    def test_guard_stop_during_hash_is_durable_without_transport_or_quarantine(self):
        self.add()
        driver = self.build()
        original = ap.hash_download
        def stopped(*args, **kwargs):
            self.check.side_effect = ap.Stop("STOPPED", "STOPPED", 3)
            return original(*args, **kwargs)
        with mock.patch.object(ap, "hash_download", side_effect=stopped):
            self.stopped("STOPPED", driver.run)
        doc = self.inspect_journal()
        self.assertEqual((doc["stage"], doc["terminal"]), ("identify", "STOPPED"))
        self.assertEqual(doc["counters"]["network_requests"], 0)
        self.assertFalse((self.run / "q").exists())

    def test_actual_install_tools_refusal_remains_defer_without_install(self):
        self.add()
        driver = self.build()
        def closed(*args, **kwargs):
            if self.journal.state["active"]["stage"] == "install":
                raise modops.ModopsError("TOOLS_RUNNING", "synthetic")
        before = tree(self.mo2)
        with mock.patch.object(modops, "require_tools_closed", side_effect=closed):
            self.stopped("TOOLS_RUNNING", driver.run)
        doc = self.inspect_journal()
        self.assertEqual((doc["stage"], doc["terminal"]), ("install", "DEFER"))
        self.assertEqual((doc["outcomes"][-1]["exit"], doc["outcomes"][-1]["classification"]["kind"]), (1, "HARD_STOP"))
        self.assertEqual(tree(self.mo2), before)

    def test_manifest_postvalidation_failure_never_records_acquire_success(self):
        self.add()
        driver = self.build()
        with mock.patch.object(ap.TrialStages, "verify_manifest", side_effect=ap.Stop("AUTOPILOT_EVIDENCE_INVALID")):
            self.stopped("AUTOPILOT_EVIDENCE_INVALID", driver.run)
        doc = self.inspect_journal()
        self.assertEqual((doc["stage"], doc["terminal"]), ("acquire", "HARD_STOP"))
        self.assertEqual(doc["outcomes"][-1]["classification"]["kind"], "HARD_STOP")
        self.assertNotIn("install", [s for s, _ in self.dispatches])

    def test_over_budget_stops_at_resolution_no_second_synthesis_or_plan(self):
        for mid in (1, 2, 3):
            self.add(mid)
        driver = self.build()
        original = ap.planning_request
        def limited(*args, **kwargs):
            req = original(*args, **kwargs)
            req["budgets"]["disk_mib"] = 2  # each row=1; total=3
            return req
        with mock.patch.object(ap, "planning_request", side_effect=limited):
            exc = self.stopped("OVER_BUDGET", driver.run)
        self.assertEqual(exc.details["over_budget"], [{"key": "disk_mib", "total": 3, "budget": 2}])
        doc = self.inspect_journal()
        self.assertEqual((doc["stage"], doc["terminal"], doc["counters"]["attempts"]), ("resolve", "OVER_BUDGET", 1))
        self.assertEqual(doc["counters"]["exclusions"], 0)
        self.assertEqual(doc["ledger"]["resolution"], doc["outcomes"][-1]["evidence"])
        self.assertEqual([s for s, _ in self.dispatches], ["hardware"])

    def test_quarantine_table_rejects_changed_copy_and_unbound_marker(self):
        self.prepared_copy()
        out = next(r for r in self.inspect_journal()["outcomes"] if r["stage"] == "quarantine")
        rel = out["evidence"]
        doc = json.loads(self.store.read(rel))
        self.assertEqual(ap.internal_outcome(self.store, "quarantine", rel)["code"], "QUARANTINE_COMPLETE")
        self.store.path(doc["archive"]).write_bytes(b"changed disposable archive")
        self.stopped("ARCHIVE_CHANGED", lambda: ap.internal_outcome(self.store, "quarantine", rel))
        # Listed history remains inspectable; archive bytes are deliberately disposable.
        self.assertEqual(self.inspect_journal()["terminal"], "TRIAL_INSTALLED_AUDITED")
        self.store.path(doc["marker"]).write_bytes(b"changed marker")
        self.stopped("AUTOPILOT_FILE_CHANGED", self.inspect_journal)

    def test_each_ledger_update_is_bound_before_next_exclusion(self):
        self.add(1, members={"scripts/one.pex": b"excluded"})
        self.add(2, members={"scripts/two.pex": b"excluded"})
        self.add(3)
        driver = self.build()
        original = self.journal.bind_resolution
        observed = []
        def bound(rel):
            original(rel)
            doc = self.inspect_journal()
            self.assertEqual(doc["active"]["stage"], "resolve")
            self.assertEqual(doc["ledger"]["resolution"], rel)
            observed.append(len(driver.document(rel)["ledger"]["entries"]))
        with mock.patch.object(self.journal, "bind_resolution", side_effect=bound):
            driver.run()
        self.assertEqual(observed, [1, 2, 2])


class ProtectionFixture(TrialFixture):
    create = JournalTests.create
    durable_wire = JournalTests.durable_wire
    inspect_journal = JournalTests.inspect_journal
    build = DriverTests.build

    def setUp(self):
        super().setUp()
        self.preflight = mock.Mock()
        self.inputs = {"downloads": str(self.downloads), "target": str(self.mo2), "trial": "Synthetic", "runtime": "1.6.1170"}
        self.dispatches = []
        self.toolkit = self.root / "toolkit"
        self.toolkit.mkdir()
        self.baseline = self.toolkit / "private-evidence/project-final/runtime-preflight/FORMAL-SAVES.json"
        self.saves = self.root / "formal-saves"
        self.saves.mkdir()
        self.save = self.saves / "formal.ess"
        self.save.write_bytes(b"synthetic formal save: never a real save")
        (self.mo2 / "ModOrganizer.ini").write_text("[General]\ngamePath=" + str(self.game_data.parent) + "\n", encoding="utf-8")
        self.process = mock.Mock(return_value=mock.Mock(stdout='"python.exe","1234","Console","1","100 K"\n'))
        def snapshot():
            return {"policy_sha256": ap.digest(ap.canonical(self.policy)), "consent_sha256": "c" * 64,
                    "code_paths": {k: {"honoured": True, "reason": "synthetic"}
                                   for k in ("autopilot", "automated_review", "network_capture", "selected_tools", "automated_acquisition")}}
        for patch in (mock.patch.object(pipeline.autonomy, "status", side_effect=snapshot),
                      mock.patch.object(pipeline.autonomy, "__file__", str(self.toolkit / "tools/autonomy.py")),
                      mock.patch.object(modops, "FORMAL_BASELINE", self.baseline),
                      mock.patch.object(modops, "DEFAULT_MO2", str(self.mo2)),
                      mock.patch.object(modops, "GAME_DATA", str(self.game_data)),
                      mock.patch.object(modops, "documents_dir", return_value=self.root / "documents"),
                      mock.patch.dict(ap.os.environ, {"LOCALAPPDATA": str(self.local)}),
                      mock.patch.object(ap.subprocess, "run", self.process),
                      mock.patch.object(modops, "read_gpus", return_value=[{"name": "Synthetic", "vram_bytes": 8 << 30}]),
                      mock.patch.object(modops, "read_display", return_value={"width": 1920, "height": 1080, "refresh_hz": 60}),
                      mock.patch.object(modops, "read_memory_bytes", return_value=16 << 30),
                      mock.patch.object(modops, "read_cpu", return_value={"name": "Synthetic", "logical_cores": 4}),
                      mock.patch.object(modops.shutil, "disk_usage", return_value=mock.Mock(free=100 << 30))):
            patch.start()
            self.addCleanup(patch.stop)

    def baseline_doc(self):
        return {"roots": [str(self.saves)], "count": 1, "files": [
            {"path": str(self.save), "bytes": self.save.stat().st_size, "sha256": ap.digest(self.save.read_bytes()).upper()}]}

    def configure_baseline(self, value=None, *, bom=False):
        self.baseline.parent.mkdir(parents=True, exist_ok=True)
        self.baseline.write_bytes((b"\xef\xbb\xbf" if bom else b"") + ap.canonical(value if value is not None else self.baseline_doc()))

    def inspect_preflight(self, **kwargs):
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        return ap.DownloadsPreflight.inspect(kwargs.pop("run", self.run), kwargs.pop("downloads", self.downloads),
                                            kwargs.pop("target", self.mo2), "Synthetic", "1.6.1170", **kwargs)

    def guarded_driver(self):
        p = self.inspect_preflight()
        self.check.side_effect = p.check
        return p, self.build(before_mutation=p.before_mutation, owner_active=p.owner_active, completion_check=p.completion)


class PreflightTests(ProtectionFixture):
    def test_b1_global_pending_blocks_at_startup_before_any_run_claim(self):
        before_run, before_mo2 = tree(self.run), tree(self.mo2)
        with mock.patch.object(modops, "skse_require_no_pending",
                               side_effect=modops.ModopsError(
                                   "S5A_PENDING_ROLLBACK", "synthetic pending")) as gate:
            with self.assertRaises(ap.Stop) as caught:
                self.inspect_preflight()
        self.assertEqual(caught.exception.code, "S5A_PENDING_ROLLBACK")
        self.assertTrue(any(c.kwargs.get("action") == "startup" for c in gate.call_args_list))
        self.assertEqual(tree(self.run), before_run)
        self.assertEqual(tree(self.mo2), before_mo2)

    def test_b1_direct_autopilot_cli_refuses_pending_before_font_stage(self):
        from types import SimpleNamespace
        args = SimpleNamespace(
            run=str(self.run), downloads=str(self.downloads),
            target_mo2=str(self.mo2), trial="Synthetic", runtime="1.6.1170",
            report=None, observed_launch=False,
            series_spent_error=lambda message: self.fail(message))
        blocked = modops.ModopsError("S5A_PENDING_ROLLBACK", "synthetic pending")
        original = tree(self.root)
        with mock.patch.object(modops, "skse_cli_game_root",
                               return_value=self.game_data.parent), \
             mock.patch.object(modops, "skse_require_no_pending",
                               side_effect=blocked) as checked, \
             mock.patch.object(modops, "toolkit_sibling",
                               wraps=modops.toolkit_sibling) as loader:
            with self.assertRaises(modops.ModopsError) as caught:
                modops.cmd_autopilot(args)
        self.assertEqual(caught.exception.code, "S5A_PENDING_ROLLBACK")
        self.assertEqual(checked.call_args.kwargs["action"], "startup")
        self.assertEqual(tree(self.root), original)
        self.assertFalse(any(c.args == ("font_store",) for c in loader.call_args_list))

    def test_b1_direct_acquire_cli_refuses_pending_before_budget_ledger(self):
        from types import SimpleNamespace
        args = SimpleNamespace(execute=True, target_mo2=str(self.mo2))
        blocked = modops.ModopsError("S5A_PENDING_ROLLBACK", "synthetic pending")
        original = tree(self.root)
        with mock.patch.object(modops, "require_plan_seal", return_value=None), \
             mock.patch.object(modops, "skse_cli_game_root",
                               return_value=self.game_data.parent), \
             mock.patch.object(modops, "skse_require_no_pending",
                               side_effect=blocked) as checked, \
             mock.patch.object(modops, "acq_ledger_for",
                               side_effect=AssertionError("budget writer must not start")):
            with self.assertRaises(modops.ModopsError) as caught:
                modops.cmd_acquire_new_modlist(args)
        self.assertEqual(caught.exception.code, "S5A_PENDING_ROLLBACK")
        self.assertEqual(checked.call_args.kwargs["action"], "acquisition")
        self.assertEqual(tree(self.root), original)

    def test_t3_direct_autopilot_cli_rechecks_pending_before_run_downloads(self):
        from types import SimpleNamespace
        for observed, action in ((False, "acquisition"), (True, "launch")):
            with self.subTest(observed=observed):
                args = SimpleNamespace(
                    run=str(self.run), downloads=str(self.downloads),
                    target_mo2=str(self.mo2), trial="Synthetic", runtime="1.6.1170",
                    report=None, observed_launch=observed,
                    series_spent_error=lambda message: self.fail(message))
                seen = []
                def gate(game, *, action, **kwargs):
                    seen.append(action)
                    if action != "startup":
                        raise modops.ModopsError("S5A_PENDING_ROLLBACK", "synthetic pending")
                before = tree(self.root)
                with mock.patch.object(modops, "skse_cli_game_root", return_value=self.game_data.parent), \
                     mock.patch.object(modops, "skse_require_no_pending", side_effect=gate), \
                     mock.patch.object(ap, "run_downloads",
                                       side_effect=AssertionError("no run may start under a pending stage")) as started:
                    with self.assertRaises(modops.ModopsError) as caught:
                        modops.cmd_autopilot(args)
                self.assertEqual(caught.exception.code, "S5A_PENDING_ROLLBACK")
                self.assertEqual(seen, ["startup", action])
                started.assert_not_called()
                self.assertEqual(tree(self.root), before)

    def test_t3_acquire_guard_wrapper_rechecks_pending_before_every_original_guard(self):
        from types import SimpleNamespace
        args = SimpleNamespace(execute=True, target_mo2=str(self.mo2), local=None, cache=str(self.root / "cache"),
                               plan=str(self.root / "plan.json"))
        row = {"id": "one", "file_name": "one.7z", "sha256": "a" * 64, "hash_trust": "x", "community": "x",
               "page_url": "x", "retrieval": {"route": "nexus"}}
        plan = {"acquisition": [row], "plan_id": "p", "planner": {"sha256": "b" * 64}, "catalogue": {}}
        cands = {"one": {"name": "One", "version": "1", "source": {}, "rights": None}}
        trace = []
        class Fake:
            def __init__(self, cache, args, local):
                self.quota, self.handoffs = {}, {}
            def guard(self):
                trace.append("original-guard")
            def item(self, item):
                self.guard()
                trace.append("network")
                return {"state": "ACQUIRED", "status": "PASS", "code": "OK", "detail": "", "id": item["id"]}
        def gate(game, *, action, **kwargs):
            trace.append("pending:" + action)
            raise modops.ModopsError("S5A_PENDING_ROLLBACK", "synthetic pending")
        ledger = mock.Mock()
        with mock.patch.object(modops, "require_plan_seal", return_value=None), \
             mock.patch.object(modops, "acquire_destinations", return_value=None), \
             mock.patch.object(modops, "acquire_verified_plan",
                               return_value=(plan, cands, {"qualification": "x"}, {})), \
             mock.patch.object(modops, "acquire_local_index", return_value={}), \
             mock.patch.object(modops, "acquire_cache_root", return_value=[]), \
             mock.patch.object(modops, "_Acquirer", Fake), \
             mock.patch.object(modops, "skse_cli_game_root", return_value=None), \
             mock.patch.object(modops, "skse_require_no_pending", side_effect=gate):
            with self.assertRaises(modops.ModopsError) as caught:
                modops._cmd_acquire_new_modlist(args, ledger)
        self.assertEqual(caught.exception.code, "S5A_PENDING_ROLLBACK")
        self.assertEqual(trace, ["pending:acquisition"])

    def test_root_guard_resolves_once_per_distinct_root_without_pairwise_filesystem_reads(self):
        p = self.inspect_preflight()
        roots = {p.run, p.downloads, p.target, *(path for _, path in p.protected)}
        with mock.patch.object(ap, "checked_path", wraps=ap.checked_path) as checked, \
                mock.patch.object(modops, "_acq_within", side_effect=AssertionError("roots already checked/resolved")):
            p.root_check()
        calls = [(call.args[0], call.kwargs) for call in checked.call_args_list]
        self.assertEqual(len(calls), len(roots) + 3)
        self.assertEqual(calls[:len(roots)], [(path, {"absent": path not in (p.downloads, p.target)})
                         for path in dict.fromkeys([p.run, p.downloads, p.target, *(path for _, path in p.protected)])])
        self.assertEqual(calls[len(roots):], [(p.target / part, {"absent": True}) for part in ("mods", "modops", "profiles")])

    def test_root_guard_never_reuses_filesystem_observations_across_calls(self):
        p = self.inspect_preflight()
        p.root_check()
        hidden = self.root / "preserved-downloads"
        self.downloads.rename(hidden)
        try:
            self.stopped("AUTOPILOT_PATH_UNSAFE", p.root_check)
        finally:
            hidden.rename(self.downloads)
        original, ident = modops._acq_is_link, self.downloads.stat().st_ino
        with mock.patch.object(modops, "_acq_is_link", side_effect=lambda st: st.st_ino == ident or original(st)), entry_is_link(self.downloads):
            self.stopped("AUTOPILOT_PATH_UNSAFE", p.root_check)
        p.root_check()
        with mock.patch.object(modops, "ni_named_roots", side_effect=modops.ModopsError("PLAN_PATH_UNSUPPORTED", "synthetic namespace drift")):
            with self.assertRaises(modops.ModopsError) as caught:
                p.root_check()
        self.assertEqual(caught.exception.code, "PLAN_PATH_UNSUPPORTED")

    def test_root_guard_containment_uses_component_boundaries_and_canonical_case(self):
        p = self.inspect_preflight()
        # A lexical prefix is NOT ancestry, including absent protected roots.
        p.protected.append(("lookalike", self.root / "run-other"))
        p.root_check()
        p.protected.append(("same root", Path(str(self.run).upper())))
        self.stopped("AUTOPILOT_ROOT_OVERLAP", p.root_check)

    def test_single_snapshot_readonly_bundle_roots_game_and_pinned_tool(self):
        before = tree(self.root)
        with mock.patch.object(pipeline.autonomy, "status", wraps=pipeline.autonomy.status) as snapshot:
            p = self.inspect_preflight()
        snapshot.assert_called_once_with()
        self.assertEqual(tree(self.root), before)
        self.assertEqual(p.game_data, self.game_data)
        self.assertEqual(p.formal.last["status"], "NOT_CONFIGURED")
        self.assertEqual(p.defaults["counts"]["full_plugins"], len(modops.BASE_MASTERS))
        modops._seven_zip_download.assert_not_called()
        self.assertFalse((self.mo2 / "modops").exists())
        self.process.assert_called_with(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                                        check=True, timeout=5, shell=False)

    def test_disabled_reports_all_reasons_without_touching_paths(self):
        snapshot = {"code_paths": {k: {"honoured": False, "reason": "CODE_PATH_DISABLED"}
                                   for k in ("autopilot", "automated_review", "network_capture")}}
        before = tree(self.root)
        with mock.patch.object(pipeline.autonomy, "status", return_value=snapshot):
            exc = self.stopped("AUTONOMY_DISABLED", lambda: self.inspect_preflight(run=self.root / "missing/run"))
        self.assertEqual(set(exc.details), set(snapshot["code_paths"]))
        self.assertEqual(tree(self.root), before)
        self.process.assert_not_called()

    def test_policy_routes_pins_and_attempts_refuse_before_writes(self):
        for field, value, code in (("owner_pins", {"autopilot.bad": "keep"}, "PIN_INVALID"),
                                   ("acquisition", dict(self.policy["acquisition"], routes=["nexus_premium"]), "ROUTE_WOULD_FETCH"),
                                   ("caps", dict(self.policy["caps"], attempts=1), "POLICY_ATTEMPTS_TOO_LOW")):
            original = self.policy[field]
            self.policy[field] = value
            (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
            before = tree(self.root)
            self.stopped(code, self.inspect_preflight)
            self.assertEqual(tree(self.root), before)
            self.policy[field] = original
        self.process.assert_not_called()

    def test_tool_missing_and_unknown_game_refuse_without_bootstrap(self):
        with mock.patch.object(modops, "_seven_zip_managed_valid", return_value=None):
            self.stopped("TOOL_MISSING", self.inspect_preflight)
        modops._seven_zip_download.assert_not_called()
        (self.mo2 / "ModOrganizer.ini").write_bytes(b"[General]\n")
        self.stopped("AUTOPILOT_GAME_UNKNOWN", self.inspect_preflight)
        self.assertEqual(tree(self.run), [])

    def test_run_overlap_protected_ancestry_and_nonempty_refused(self):
        self.configure_baseline()
        for parent in (self.downloads, self.mo2, self.game_data, self.toolkit, self.saves):
            with self.subTest(parent=parent):
                self.stopped("AUTOPILOT_ROOT_OVERLAP", lambda: self.inspect_preflight(run=parent / "run"))
                self.assertFalse((parent / "run").exists())
        inferred = self.root / "other-mo2"
        inferred.mkdir()
        (inferred / "ModOrganizer.ini").write_bytes(b"fixture")
        exc = self.stopped("AUTOPILOT_PREFLIGHT_INVALID", lambda: self.inspect_preflight(run=inferred / "run"))
        self.assertEqual(exc.details["cause"], "AUTOPILOT_OUTPUT_IN_TARGET")
        (self.run / "unrelated").write_bytes(b"keep")
        before = tree(self.run)
        self.stopped("AUTOPILOT_RUN_NOT_EMPTY", self.inspect_preflight)
        self.assertEqual(tree(self.run), before)

    def test_reparse_ancestor_and_namespace_spelling_are_checked_before_resolution(self):
        link = self.root / "alias"
        link.mkdir()
        original = modops._acq_is_link
        ident = link.stat().st_ino
        with mock.patch.object(modops, "_acq_is_link", side_effect=lambda st: st.st_ino == ident or original(st)), entry_is_link(link):
            self.stopped("AUTOPILOT_PATH_UNSAFE", lambda: self.inspect_preflight(run=link / "new"))
        for text in (str(self.root / "trailing. "), str(self.run) + ":ads", "\\\\?\\" + str(self.run)):
            with self.subTest(text=text), self.assertRaises((ap.Stop, modops.ModopsError)):
                self.inspect_preflight(run=text)
        self.assertEqual(tree(link), [])

    def test_process_activity_and_unreadable_or_malformed_observation_fail_closed(self):
        self.process.return_value.stdout = '"ModOrganizer.exe","888","Console","1","100 K"\n'
        exc = self.stopped("NO_OBSERVATION_OWNER_ACTIVE", self.inspect_preflight)
        self.assertEqual((exc.terminal, exc.exit_code), ("DEFER", 4))
        for output in ("", "garbage", '"SkyrimSE.exe","not a PID","x","1","0"'):
            self.process.return_value.stdout = output
            self.stopped("AUTOPILOT_PROCESS_CHECK_FAILED", self.inspect_preflight)
        self.process.side_effect = ap.subprocess.TimeoutExpired("tasklist", 5)
        self.stopped("AUTOPILOT_PROCESS_CHECK_FAILED", self.inspect_preflight)
        self.assertEqual(tree(self.run), [])

    def test_s33d_stop_path_uses_local_known_folder_not_environment(self):
        other = self.root / "environment-local"
        stop = other / "SkyrimModOps/autopilot.stop"
        stop.parent.mkdir(parents=True)
        stop.write_bytes(b"synthetic decoy STOP")
        with mock.patch.dict(ap.os.environ, {"LOCALAPPDATA": str(other)}):
            p = self.inspect_preflight()
            self.assertEqual(p.launcher_stop, self.local / "SkyrimModOps/autopilot.stop")
        stop.unlink()
        real_stop = self.local / "SkyrimModOps/autopilot.stop"
        real_stop.parent.mkdir(parents=True)
        real_stop.write_bytes(b"synthetic actual STOP")
        with mock.patch.dict(ap.os.environ, {"LOCALAPPDATA": str(other)}):
            exc = self.stopped("STOPPED", self.inspect_preflight)
            self.assertEqual((exc.terminal, exc.exit_code), ("STOPPED", 3))
        pipeline.autonomy._known_folder.assert_not_called()

    def test_s33d_unresolvable_local_known_folder_refuses_without_environment_fallback(self):
        with mock.patch.object(pipeline.autonomy, "_local_appdata", return_value=None):
            exc = self.stopped("AUTOPILOT_STOP_UNREADABLE", self.inspect_preflight)
        self.assertEqual((exc.terminal, exc.exit_code), ("HARD_STOP", 1))
        self.process.assert_not_called()

    def test_stop_files_checked_before_processes_and_modlist_drift_defers(self):
        (self.run / "STOP").write_bytes(b"")
        self.stopped("STOPPED", self.inspect_preflight)
        self.process.assert_not_called()
        (self.run / "STOP").unlink()
        p = self.inspect_preflight()
        p.launcher_stop.parent.mkdir()
        p.launcher_stop.write_bytes(b"")
        self.stopped("STOPPED", p.check)
        p.launcher_stop.unlink()
        path = self.mo2 / "profiles/Existing/modlist.txt"
        path.write_bytes(path.read_bytes() + b"# synthetic owner edit\n")
        self.stopped("NO_OBSERVATION_OWNER_ACTIVE", p.check)

    def test_target_writes_cannot_enter_a_broad_formal_save_root(self):
        # Use a nonempty MO2 as formal baseline: actual hashes still have to match.
        doc = {"roots": [str(self.mo2)], "files": []}
        for path in self.mo2.rglob("*"):
            if path.is_file():
                doc["files"].append({"path": str(path), "sha256": ap.digest(path.read_bytes()), "bytes": path.stat().st_size})
        doc["count"] = len(doc["files"])
        self.configure_baseline(doc)
        before = tree(self.mo2)
        self.stopped("AUTOPILOT_TARGET_PROTECTED", self.inspect_preflight)
        self.assertEqual(tree(self.mo2), before)
        self.assertEqual(tree(self.run), [])

    def test_r7_ini_drift_with_owner_activity_is_defer(self):
        p = self.inspect_preflight()
        (self.mo2 / "ModOrganizer.ini").write_bytes(b"owner rewriting ini")
        self.process.return_value.stdout = '"ModOrganizer.exe","888","Console","1","100 K"\n'
        exc = self.stopped("NO_OBSERVATION_OWNER_ACTIVE", p.check)
        self.assertEqual((exc.terminal, exc.exit_code), ("DEFER", 4))
        exc = self.stopped("NO_OBSERVATION_OWNER_ACTIVE", self.inspect_preflight)
        self.assertEqual((exc.terminal, exc.exit_code), ("DEFER", 4))

    def test_r7_ini_read_race_is_mapped_at_the_current_activity_observation(self):
        p = self.inspect_preflight()
        read = modops.tf_read
        for active in (False, True):
            for fresh in (False, True):
                self.process.return_value.stdout = '"python.exe","1234","Console","1","100 K"\n'
                def changed(reader, path, *args, **kwargs):
                    if path == self.mo2 / "ModOrganizer.ini":
                        if active:
                            self.process.return_value.stdout = '"ModOrganizer.exe","888","Console","1","100 K"\n'
                        raise modops.ModopsError("TRIALFEEDBACK_INPUT_CHANGED", "synthetic ini read race")
                    return read(reader, path, *args, **kwargs)
                with self.subTest(active=active, fresh=fresh), mock.patch.object(modops, "tf_read", side_effect=changed):
                    exc = self.stopped("NO_OBSERVATION_OWNER_ACTIVE" if active else "AUTOPILOT_INPUTS_CHANGED",
                                       self.inspect_preflight if fresh else p.check)
                    self.assertEqual((exc.terminal, exc.exit_code), ("DEFER", 4) if active else ("HARD_STOP", 1))

    def test_r8_first_ini_read_keeps_missing_oversized_unreadable_causes(self):
        ini = self.mo2 / "ModOrganizer.ini"
        original, opened = ini.read_bytes(), open
        cases = {"missing": "TRIALFEEDBACK_INPUT_MISSING", "oversized": "TRIALFEEDBACK_INPUT_TOO_LARGE",
                 "unreadable": "TRIALFEEDBACK_INPUT_UNREADABLE"}
        for mode, cause in cases.items():
            for active in (False, True):
                with self.subTest(mode=mode, active=active), contextlib.ExitStack() as stack:
                    ini.write_bytes(original)
                    self.process.return_value.stdout = ('"ModOrganizer.exe","888","Console","1","100 K"\n' if active
                                                        else '"python.exe","1234","Console","1","100 K"\n')
                    if mode == "missing":
                        ini.unlink()
                    elif mode == "oversized":
                        stack.enter_context(mock.patch.object(modops, "NI_INI_LIMIT", 1))
                    else:
                        def unreadable(path, *args, **kwargs):
                            if Path(str(path).removeprefix("\\\\?\\")) == ini:
                                raise PermissionError("synthetic first-read denial")
                            return opened(path, *args, **kwargs)
                        stack.enter_context(mock.patch("builtins.open", side_effect=unreadable))
                    exc = self.stopped("AUTOPILOT_PREFLIGHT_INVALID", self.inspect_preflight)
                    self.assertEqual((exc.terminal, exc.exit_code), ("HARD_STOP", 1))
                    self.assertEqual(exc.details, {"cause": cause})
                    self.assertEqual(tree(self.run), [])
        ini.write_bytes(original)

    def test_game_configuration_drift_and_stop_inspection_failure_refuse(self):
        p = self.inspect_preflight()
        original = modops.ni_lookup
        with mock.patch.object(modops, "ni_lookup", side_effect=lambda path: "unknown" if Path(path) == self.run / "STOP" else original(path)):
            self.stopped("AUTOPILOT_STOP_UNREADABLE", p.check)
        (self.mo2 / "ModOrganizer.ini").write_bytes(b"[General]\ngamePath=other\n")
        self.stopped("AUTOPILOT_INPUTS_CHANGED", p.check)

    def test_r7_fresh_preflight_has_no_resume_parameter_or_inspection_state(self):
        self.assertNotIn("resume", inspect.signature(ap.DownloadsPreflight.inspect).parameters)
        p = self.inspect_preflight()
        self.assertNotIn("inspected", vars(p))
        before = tree(self.root)
        claim = ap.RunOwnership(p)
        self.assertEqual(claim.phase, "new")
        self.assertEqual(tree(self.root), before)


class BundleBaselineTests(ProtectionFixture):
    def launcher_baseline(self, value=None):
        path = self.roaming / "SkyrimModOps/FORMAL-SAVES.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(ap.canonical(self.baseline_doc() if value is None else value))
        return path

    @contextlib.contextmanager
    def never_open(self, *roots):
        # tf_read uses builtins.open; Path.open uses io.open. Also guard directory
        # enumeration so an ignored baseline cannot cause its saves to be read.
        opened, io_open, scan = open, io.open, ap.os.scandir
        def guarded(fn, path, *args, **kwargs):
            if not isinstance(path, int):
                candidate = Path(str(path).removeprefix("\\\\?\\"))
                self.assertFalse(any(candidate == root or root in candidate.parents for root in roots),
                                 "ignored baseline/root was opened")
            return fn(path, *args, **kwargs)
        with mock.patch("builtins.open", side_effect=lambda p, *a, **k: guarded(opened, p, *a, **k)), \
                mock.patch.object(io, "open", side_effect=lambda p, *a, **k: guarded(io_open, p, *a, **k)), \
                mock.patch.object(ap.os, "scandir", side_effect=lambda p, *a, **k: guarded(scan, p, *a, **k)):
            yield

    def test_s33d_bundle_known_folder_baseline_protects_without_environment(self):
        baseline = self.launcher_baseline()
        before = baseline.read_bytes()
        p = self.inspect_preflight()
        self.assertEqual(p.formal.path, baseline)
        self.assertEqual(p.observed["schema"], "modops.autopilot-preflight.v2")
        self.assertEqual(p.observed["formal"]["source"], "known_folder")
        self.assertEqual(p.completion(), {"status": "PASS", "baseline_sha256": ap.digest(before), "files": 1})
        self.save.write_bytes(b"synthetic changed save")
        self.stopped("FORMAL_SAVE_CHANGED", p.completion)
        self.assertEqual(baseline.read_bytes(), before)

    def test_s33d_bundle_environment_agreement_and_binding_survive_later_changes(self):
        baseline = self.launcher_baseline()
        with mock.patch.dict(ap.os.environ, {"MODOPS_FORMAL_SAVES_BASELINE": str(baseline)}):
            p = self.inspect_preflight()
        self.assertEqual(p.observed["formal"]["source"], "environment")
        pipeline.autonomy._roaming_appdata.assert_called_once_with()
        with mock.patch.dict(ap.os.environ, {"MODOPS_FORMAL_SAVES_BASELINE": str(self.root / "decoy.json")}), \
                mock.patch.object(pipeline.autonomy, "_roaming_appdata", side_effect=AssertionError("resolved twice")):
            self.assertEqual(p.before_mutation()["status"], "PASS")
            self.assertEqual(p.completion()["status"], "PASS")
            self.save.write_bytes(b"changed after binding")
            self.stopped("FORMAL_SAVE_CHANGED", p.completion)

    def test_s33d_bundle_absent_and_unresolvable_known_folder(self):
        p = self.inspect_preflight()
        self.assertEqual(p.observed["formal"]["source"], "none")
        self.assertEqual(p.completion(), {"status": "NOT_CONFIGURED", "baseline_sha256": None, "files": 0})
        baseline = self.roaming / "SkyrimModOps/FORMAL-SAVES.json"
        with mock.patch.dict(ap.os.environ, {"MODOPS_FORMAL_SAVES_BASELINE": str(baseline)}):
            exc = self.stopped("FORMAL_BASELINE_INVALID", self.inspect_preflight)
            self.assertEqual((exc.terminal, exc.exit_code), ("HARD_STOP", 1))
        with mock.patch.object(pipeline.autonomy, "_roaming_appdata", return_value=None):
            self.stopped("FORMAL_BASELINE_INVALID", self.inspect_preflight)
        self.assertFalse(baseline.exists())

    def test_s33d_present_launcher_baseline_unreadable_invalid_directory_unknown_or_link_refuses(self):
        baseline = self.launcher_baseline()
        with mock.patch.object(modops, "tf_baseline", side_effect=PermissionError("synthetic denial")):
            self.stopped("FORMAL_BASELINE_INVALID", self.inspect_preflight)
        baseline.write_bytes(b"invalid JSON")
        self.stopped("FORMAL_BASELINE_INVALID", self.inspect_preflight)
        baseline.unlink()
        baseline.mkdir()
        self.stopped("FORMAL_BASELINE_INVALID", self.inspect_preflight)
        baseline.rmdir()
        self.launcher_baseline()
        lookup = modops.ni_lookup
        with mock.patch.object(modops, "ni_lookup", side_effect=lambda p: "unknown" if Path(p) == baseline else lookup(p)):
            self.stopped("FORMAL_BASELINE_INVALID", self.inspect_preflight)
        link, inode = modops._acq_is_link, baseline.stat().st_ino
        with mock.patch.object(modops, "_acq_is_link", side_effect=lambda st: st.st_ino == inode or link(st)):
            self.stopped("FORMAL_BASELINE_INVALID", self.inspect_preflight)
        self.assertEqual(tree(self.run), [])

    def test_s33d_environment_decoy_never_opens_another_baseline_or_roots(self):
        decoy_root = self.root / "decoy-saves"
        decoy_root.mkdir()
        decoy = self.root / "decoy.json"
        decoy.write_bytes(ap.canonical({"roots": [str(decoy_root)], "count": 0, "files": []}))
        self.launcher_baseline()
        with mock.patch.dict(ap.os.environ, {"MODOPS_FORMAL_SAVES_BASELINE": str(decoy)}), self.never_open(decoy, decoy_root):
            exc = self.stopped("FORMAL_BASELINE_SOURCE_MISMATCH", self.inspect_preflight)
        self.assertEqual((exc.terminal, exc.exit_code, exc.details), ("HARD_STOP", 1, None))

    def test_s33d_checkout_ignores_valid_decoy_and_never_reads_environment(self):
        self.configure_baseline()
        decoy_root = self.root / "decoy-saves"
        decoy_root.mkdir()
        decoy = self.launcher_baseline({"roots": [str(decoy_root)], "count": 0, "files": []})
        get = ap.os.environ.get
        def ignored(name, *args):
            self.assertNotEqual(name, "MODOPS_FORMAL_SAVES_BASELINE", "checkout must not read the variable")
            return get(name, *args)
        with mock.patch.dict(ap.os.environ, {"MODOPS_FORMAL_SAVES_BASELINE": str(decoy)}), \
                mock.patch.object(ap.os.environ, "get", side_effect=ignored), self.never_open(decoy, decoy_root), \
                mock.patch.object(pipeline.autonomy, "_roaming_appdata", side_effect=AssertionError("checkout resolver")):
            p = self.inspect_preflight()
            self.assertEqual((p.formal.path, p.observed["formal"]["source"]), (self.baseline, "checkout"))
            self.save.write_bytes(b"changed project save")
            self.stopped("FORMAL_SAVE_CHANGED", p.completion)

    def test_s33d_unknown_private_lookup_never_falls_back_to_launcher(self):
        self.launcher_baseline()
        private = self.toolkit / "private-evidence"
        lookup = modops.ni_lookup
        with mock.patch.object(modops, "ni_lookup", side_effect=lambda p: "unknown" if Path(p) == private else lookup(p)), \
                mock.patch.object(pipeline.autonomy, "_roaming_appdata", side_effect=AssertionError("must be checkout")):
            exc = self.stopped("FORMAL_BASELINE_INVALID", self.inspect_preflight)
        self.assertEqual((exc.terminal, exc.exit_code), ("HARD_STOP", 1))

    def test_s33d_launcher_baseline_folder_and_roots_protect_run_and_target(self):
        baseline = self.launcher_baseline()
        for parent in (baseline.parent, self.saves):
            with self.subTest(parent=parent):
                self.stopped("AUTOPILOT_ROOT_OVERLAP", lambda: self.inspect_preflight(run=parent / "run"))
                self.assertFalse((parent / "run").exists())
        # A broad launcher baseline root is a target write boundary, not permission.
        doc = {"roots": [str(self.mo2)], "files": []}
        for path in self.mo2.rglob("*"):
            if path.is_file():
                doc["files"].append({"path": str(path), "sha256": ap.digest(path.read_bytes())})
        doc["count"] = len(doc["files"])
        self.launcher_baseline(doc)
        self.stopped("AUTOPILOT_TARGET_PROTECTED", self.inspect_preflight)

    def test_s33d_fixture_scrubs_inherited_baseline_outside_its_root(self):
        outside = self.root / "inherited.json"
        outside.write_bytes(ap.canonical(self.baseline_doc()))
        with mock.patch.dict(ap.os.environ, {"MODOPS_FORMAL_SAVES_BASELINE": str(outside)}), self.never_open(outside, self.saves):
            fixture = ProtectionFixture()
            try:
                fixture.setUp()
                self.assertNotIn("MODOPS_FORMAL_SAVES_BASELINE", ap.os.environ)
                p = fixture.inspect_preflight()
                self.assertEqual(p.observed["formal"]["source"], "none")
                self.assertEqual(p.formal.last["status"], "NOT_CONFIGURED")
                self.assertEqual(p.formal.path, fixture.roaming / "SkyrimModOps/FORMAL-SAVES.json")
            finally:
                fixture.doCleanups()


class FormalSaveTests(ProtectionFixture):
    @contextlib.contextmanager
    def cloud_metadata(self, paths, *, attributes=0x420, tag=0x9000201A, expose=False, symlink=False):
        # DirEntry exposes the cloud tag; lstat may hide it or expose only the bit.
        paths = {Path(path) for path in paths}
        scandir, lstat, os_stat = ap.os.scandir, ap.os.lstat, ap.os.stat
        def changed(st, path, *, raw):
            if Path(str(path).removeprefix("\\\\?\\")) not in paths:
                return st
            values = {k: getattr(st, k) for k in dir(st) if k.startswith("st_")}
            values.update(st_file_attributes=attributes, st_reparse_tag=tag if raw else 0)
            if symlink:
                values["st_mode"] = ap.stat.S_IFLNK | 0o777
            return type("CloudStat", (), values)()
        class Entry:
            def __init__(self, entry):
                self.entry, self.name = entry, entry.name
            def stat(self, *, follow_symlinks=True):
                return changed(self.entry.stat(follow_symlinks=follow_symlinks), self.entry.path, raw=True)
            def __getattr__(self, name):
                return getattr(self.entry, name)
        @contextlib.contextmanager
        def listing(path):
            with scandir(path) as entries:
                yield (Entry(entry) for entry in entries)
        with mock.patch.object(ap.os, "scandir", side_effect=listing), \
                mock.patch.object(ap.os, "lstat", side_effect=lambda path, *a, **k: changed(lstat(path, *a, **k), path, raw=False) if expose else lstat(path, *a, **k)), \
                mock.patch.object(ap.os, "stat", side_effect=lambda path, *a, **k: changed(os_stat(path, *a, **k), path, raw=False) if expose else os_stat(path, *a, **k)):
            yield

    def test_r7_resident_cloud_saves_use_direntry_tags_in_both_placeholder_modes(self):
        doc = self.baseline_doc()
        doc["files"][0]["local_resident_cloud_reparse_tag"] = "0x9000201a"
        self.configure_baseline(doc)
        before = tree(self.saves), self.baseline.read_bytes()
        for expose in (False, True):
            with self.subTest(expose=expose), self.cloud_metadata([self.save], expose=expose):
                p = self.inspect_preflight()
                self.assertEqual(p.formal.last["status"], "PASS")
                self.assertEqual(p.before_mutation()["status"], "PASS")
                self.assertEqual(p.completion()["files"], 1)
                if expose:
                    self.stopped("AUTOPILOT_FILE_UNSAFE", lambda: ap.plain_file(self.save))
        self.assertEqual((tree(self.saves), self.baseline.read_bytes()), before)

    def test_r7_cloud_save_root_chain_is_formal_only(self):
        self.configure_baseline()
        with self.cloud_metadata([self.saves, self.save], expose=True):
            p = self.inspect_preflight()
            self.assertEqual(p.before_mutation()["status"], "PASS")
            self.assertEqual(p.completion()["status"], "PASS")
            self.stopped("AUTOPILOT_PATH_UNSAFE", lambda: ap.checked_path(self.saves))

    def test_r7_cloud_save_without_recorded_tag_still_passes(self):
        self.configure_baseline()
        with self.cloud_metadata([self.save]):
            self.assertEqual(self.inspect_preflight().completion()["status"], "PASS")

    def test_r7_cloud_unsafe_attributes_tags_and_symlinks_refuse_before_open(self):
        doc = self.baseline_doc()
        doc["files"][0]["local_resident_cloud_reparse_tag"] = "0x9000201a"
        self.configure_baseline(doc)
        p = self.inspect_preflight()
        cases = [dict(attributes=0x420 | bit) for bit in (0x1000, 0x40000, 0x400000)]
        cases += [dict(tag=0xB000201A), dict(tag=0x9000301A), dict(tag=0xA0000003), dict(symlink=True)]
        original = Path.open
        def unopened(path, *args, **kwargs):
            self.assertNotEqual(path, self.save, "unsafe metadata must refuse BEFORE opening a save")
            return original(path, *args, **kwargs)
        for case in cases:
            with self.subTest(case=case), self.cloud_metadata([self.save], **case), \
                    mock.patch.object(Path, "open", autospec=True, side_effect=unopened):
                self.stopped("FORMAL_SAVE_PROTECTION_FAILED", p.completion)
                self.assertEqual(p.formal.last["status"], "UNVERIFIED")
                self.stopped("FORMAL_SAVE_PROTECTION_FAILED", self.inspect_preflight)

    def test_r8_noncloud_nonsurrogate_tags_refuse_without_recorded_tag(self):
        self.configure_baseline()
        p = self.inspect_preflight()
        added = self.saves / "added.ess"
        opened = Path.open
        for tag in (0x80000013, 0x80000017, 0x8000001B, 0):
            for extra in (False, True):
                with self.subTest(tag=hex(tag), added=extra):
                    added.unlink(missing_ok=True)
                    member = added if extra else self.save
                    if extra:
                        added.write_bytes(b"synthetic unbaselined member")
                    def unopened(path, *args, **kwargs):
                        self.assertNotEqual(path, member, "non-cloud member must not be opened")
                        return opened(path, *args, **kwargs)
                    with self.cloud_metadata([member], tag=tag), \
                            mock.patch.object(Path, "open", autospec=True, side_effect=unopened):
                        self.stopped("FORMAL_SAVE_PROTECTION_FAILED", p.completion)
                        self.stopped("FORMAL_SAVE_PROTECTION_FAILED", self.inspect_preflight)

    def test_r8_unsafe_formal_root_and_subdirectory_chain_refused(self):
        subdir = self.saves / "subfolder"
        subdir.mkdir()
        self.configure_baseline()
        p = self.inspect_preflight()
        cases = [dict(attributes=0x420 | bit) for bit in (0x1000, 0x40000, 0x400000)]
        cases += [dict(tag=0xA0000003), dict(tag=0x80000013), dict(symlink=True)]
        for directory in (self.saves, subdir):
            for expose in (False, True):
                for case in cases:
                    with self.subTest(directory=directory.name, expose=expose, case=case), \
                            self.cloud_metadata([directory], expose=expose, **case):
                        self.stopped("FORMAL_SAVE_PROTECTION_FAILED", p.completion)
                        self.stopped("FORMAL_SAVE_PROTECTION_FAILED", self.inspect_preflight)

    def test_r8_saves_and_settings_formal_branch_accepts_only_safe_cloud_chain(self):
        settings = self.root / "documents/My Games/Skyrim Special Edition"
        self.saves = settings / "Saves"
        self.saves.mkdir(parents=True)
        self.save = self.saves / "formal.ess"
        self.save.write_bytes(b"synthetic Documents formal save")
        self.configure_baseline()
        with self.cloud_metadata([settings], expose=True):
            p = self.inspect_preflight()
            self.assertIn(settings, p.formal_protected)
            self.assertIn(("the game's saves and settings folder", settings), p.protected)
            self.assertEqual(p.before_mutation()["status"], "PASS")
            self.assertEqual(p.completion()["status"], "PASS")
        with self.cloud_metadata([settings], tag=0xA0000003, expose=True):
            self.stopped("FORMAL_SAVE_PROTECTION_FAILED", p.completion)
            self.stopped("FORMAL_SAVE_PROTECTION_FAILED", self.inspect_preflight)

    def test_r8_formal_member_attributes_refuse_before_resolve_or_native_open(self):
        import ntpath
        self.configure_baseline()
        p = self.inspect_preflight()
        added = self.saves / "added.ess"
        added.write_bytes(b"synthetic added save")
        resolve, opened = Path.resolve, Path.open
        for member in (self.save, added):
            for bit in (0x1000, 0x40000, 0x400000):
                with self.subTest(member=member.name, bit=bit), contextlib.ExitStack() as stack:
                    stack.enter_context(self.cloud_metadata([member], attributes=0x420 | bit))
                    def untouched(path, function, *args, **kwargs):
                        self.assertNotEqual(Path(str(path).removeprefix("\\\\?\\")), member,
                                            "unsafe DirEntry must refuse before resolve/open")
                        return function(path, *args, **kwargs)
                    stack.enter_context(mock.patch.object(Path, "resolve", autospec=True,
                        side_effect=lambda path, *a, **k: untouched(path, resolve, *a, **k)))
                    stack.enter_context(mock.patch.object(Path, "open", autospec=True,
                        side_effect=lambda path, *a, **k: untouched(path, opened, *a, **k)))
                    if hasattr(ntpath, "_getfinalpathname"):
                        native = ntpath._getfinalpathname
                        stack.enter_context(mock.patch.object(ntpath, "_getfinalpathname",
                            side_effect=lambda path: untouched(path, native)))
                    self.stopped("FORMAL_SAVE_PROTECTION_FAILED", p.completion)
                    self.assertEqual(p.formal.last["status"], "UNVERIFIED")

    def test_checkout_missing_unreadable_and_bundle_present_invalid_are_not_unconfigured(self):
        (self.toolkit / "private-evidence").mkdir()
        self.stopped("FORMAL_BASELINE_INVALID", self.inspect_preflight)
        self.configure_baseline()
        with mock.patch.object(modops, "tf_baseline", side_effect=OSError("unreadable")):
            self.stopped("FORMAL_BASELINE_INVALID", self.inspect_preflight)
        self.baseline.write_bytes(b"not JSON")
        self.stopped("FORMAL_BASELINE_INVALID", self.inspect_preflight)
        self.assertEqual(tree(self.run), [])

    def test_existing_reader_bom_hashes_and_single_baseline_resolution(self):
        self.configure_baseline(bom=True)
        before = tree(self.saves), self.baseline.read_bytes()
        with mock.patch.object(modops, "tf_baseline", wraps=modops.tf_baseline) as reader:
            p = self.inspect_preflight()
        reader.assert_called_once()
        with mock.patch.object(modops, "FORMAL_BASELINE", self.root / "different"):
            self.assertEqual(p.before_mutation()["status"], "PASS")
            self.assertEqual(p.completion()["baseline_sha256"], ap.digest(before[1]))
        self.assertEqual((tree(self.saves), self.baseline.read_bytes()), before)

    def test_malformed_file_bindings_count_duplicates_and_outside_roots_refused(self):
        original = self.baseline_doc()
        mutations = [lambda d: d.update(count=True), lambda d: d.update(count=0),
                     lambda d: d.update(count=2, files=d["files"] * 2),
                     lambda d: d["files"][0].update(path=str(self.root / "outside.ess")),
                     lambda d: d["files"][0].update(sha256="bad"),
                     lambda d: d["files"][0].update(bytes=-1)]
        for mutate in mutations:
            doc = copy.deepcopy(original)
            mutate(doc)
            self.configure_baseline(doc)
            self.stopped("FORMAL_BASELINE_INVALID", self.inspect_preflight)
        self.assertEqual(tree(self.run), [])

    def test_added_removed_changed_save_and_baseline_bytes_are_detected(self):
        self.configure_baseline()
        original = self.save.read_bytes()
        p = self.inspect_preflight()
        self.save.write_bytes(b"changed")
        self.stopped("FORMAL_SAVE_CHANGED", p.before_mutation)
        self.save.write_bytes(original)
        self.save.unlink()
        self.stopped("FORMAL_SAVE_CHANGED", p.completion)
        self.save.write_bytes(original)
        extra = self.saves / "unexpected.skse"
        extra.write_bytes(b"added")
        self.stopped("FORMAL_SAVE_CHANGED", p.completion)
        extra.unlink()
        self.assertEqual(p.completion()["status"], "PASS")
        self.baseline.write_bytes(self.baseline.read_bytes() + b" ")
        self.stopped("FORMAL_SAVE_CHANGED", p.completion)

    def test_absent_bundle_baseline_becoming_configured_is_not_silently_adopted(self):
        p = self.inspect_preflight()
        self.configure_baseline()
        self.stopped("FORMAL_SAVE_CHANGED", p.completion)

    def test_save_reparse_and_hardlink_metadata_refuse(self):
        self.configure_baseline()
        p = self.inspect_preflight()
        real = ap.plain_file
        def hardlink(path, **kwargs):
            if Path(path) == self.save:
                raise ap.Stop("AUTOPILOT_FILE_UNSAFE")
            return real(path, **kwargs)
        with mock.patch.object(ap, "plain_file", side_effect=hardlink):
            self.stopped("FORMAL_SAVE_PROTECTION_FAILED", p.completion)
        ident, original = self.save.stat().st_ino, modops._acq_is_link
        with mock.patch.object(modops, "_acq_is_link", side_effect=lambda st: st.st_ino == ident or original(st)):
            self.stopped("FORMAL_SAVE_PROTECTION_FAILED", p.completion)

    def test_actual_hardlink_and_deleted_baseline_invalidate_protection_status(self):
        self.configure_baseline()
        p = self.inspect_preflight()
        alias = self.root / "synthetic-save-alias"
        ap.os.link(self.save, alias)
        self.stopped("FORMAL_SAVE_PROTECTION_FAILED", p.completion)
        self.assertEqual(p.formal.last["status"], "UNVERIFIED")
        alias.unlink()
        self.assertEqual(p.completion()["status"], "PASS")
        self.baseline.unlink()
        self.stopped("FORMAL_SAVE_PROTECTION_FAILED", p.completion)
        self.assertEqual(p.formal.last["status"], "UNVERIFIED")

    def _drift_at_mutation(self, wanted):
        self.configure_baseline()
        self.add()
        p, driver = self.guarded_driver()
        begin = self.journal.begin
        def changed(stage, inputs=()):
            prefix = begin(stage, inputs)
            if stage == wanted:
                self.save.write_bytes(b"synthetic interference before mutation")
            return prefix
        with mock.patch.object(self.journal, "begin", side_effect=changed):
            self.stopped("AUTOPILOT_SAFETY_FACT", driver.run)
        doc = self.inspect_journal()
        self.assertEqual((doc["stage"], doc["terminal"]), (wanted, "HARD_STOP"))
        self.assertEqual(doc["outcomes"][-1]["classification"]["reason"], "FACT:formal_save_changed")
        self.assertEqual(p.formal.last["status"], "CHANGED")
        self.assertNotIn(wanted, [s for s, _ in self.dispatches])
        self.assertFalse(list(self.mo2.glob("modops/new-installs/*/receipt.json")))

    def test_actual_save_drift_prevents_quarantine(self):
        self._drift_at_mutation("quarantine")
        self.assertFalse((self.run / "q").exists())

    def test_actual_save_drift_prevents_acquisition(self):
        self._drift_at_mutation("acquire")
        self.assertFalse((self.run / "cache").exists())

    def test_actual_save_drift_prevents_install(self):
        self._drift_at_mutation("install")

    def test_real_guards_hash_before_mutations_and_completion_without_save_writes(self):
        self.configure_baseline()
        self.add()
        before = tree(self.saves), self.baseline.read_bytes(), tree(self.downloads)
        p, driver = self.guarded_driver()
        stages = []
        verify = p.formal.verify
        def tracked():
            stages.append(self.journal.state["active"]["stage"])
            return verify()
        with mock.patch.object(p.formal, "verify", side_effect=tracked):
            result = driver.run()
        self.assertEqual(result["terminal"], "TRIAL_INSTALLED_AUDITED")
        for stage in ("quarantine", "acquire", "install", "audit"):
            self.assertIn(stage, stages)
        self.assertEqual(stages[-1], "audit")
        self.assertEqual((tree(self.saves), self.baseline.read_bytes(), tree(self.downloads)), before)

    def test_actual_save_drift_at_completion_overrides_audit_success_before_terminal(self):
        self.configure_baseline()
        self.add()
        p, driver = self.guarded_driver()
        original = driver.main
        def changed(argv):
            try:
                return original(argv)
            finally:  # main exits through SystemExit, captured by the command adapter
                if self.journal.state["active"]["stage"] == "audit":
                    self.save.write_bytes(b"synthetic interference")
        driver.main = changed
        self.stopped("AUTOPILOT_SAFETY_FACT", driver.run)
        doc = self.inspect_journal()
        self.assertEqual((doc["stage"], doc["terminal"]), ("audit", "HARD_STOP"))
        self.assertEqual(doc["outcomes"][-1]["classification"]["reason"], "FACT:formal_save_changed")
        self.assertFalse(any(r["terminal"] == "TRIAL_INSTALLED_AUDITED" for r in doc["outcomes"]))

    def test_save_drift_overrides_boundary_stop_and_no_quarantine_starts(self):
        self.configure_baseline()
        self.add()
        p, driver = self.guarded_driver()
        finish = self.journal._finish
        def changed(out, evidence):
            finish(out, evidence)
            if out["code"] == "INTAKE_COMPLETE":
                self.save.write_bytes(b"synthetic interference")
                (self.run / "STOP").write_bytes(b"")
        with mock.patch.object(self.journal, "_finish", side_effect=changed):
            self.stopped("AUTOPILOT_SAFETY_FACT", driver.run)
        last = self.inspect_journal()["outcomes"][-1]
        self.assertEqual((last["stage"], last["classification"]["reason"]), ("guard", "FACT:formal_save_changed"))
        self.assertFalse((self.run / "q").exists())


class BoundaryTests(ProtectionFixture):
    def test_real_boundary_stop_has_guard_observation_not_next_stage_intent(self):
        self.add()
        p, driver = self.guarded_driver()
        finish = self.journal._finish
        def stopped(out, evidence):
            finish(out, evidence)
            if out["code"] == "IDENTIFY_COMPLETE":
                (self.run / "STOP").write_bytes(b"")
        with mock.patch.object(self.journal, "_finish", side_effect=stopped):
            self.stopped("STOPPED", driver.run)
        doc = self.inspect_journal()
        self.assertEqual([r["stage"] for r in doc["outcomes"]], ["hardware", "identify", "guard"])
        self.assertEqual(doc["terminal"], "STOPPED")
        self.assertIsNone(doc["active"])
        self.assertFalse(any("capture" in r["path"] for r in doc["files"]))
        self.assertEqual([s for s, _ in self.dispatches], ["hardware"])

    def test_between_stage_listed_drift_is_sealed_without_dispatch(self):
        driver = self.build()
        finish = self.journal._finish
        def changed(out, evidence):
            finish(out, evidence)
            if out["code"] == "HARDWARE_COMPLETE":
                self.store.path(evidence).write_bytes(b"changed")
        with mock.patch.object(self.journal, "_finish", side_effect=changed):
            self.stopped("AUTOPILOT_SAFETY_FACT", driver.run)
        # Listed drift intentionally makes inspect refuse; inspect the durable
        # journal structure separately, never adopt the corrupt evidence.
        doc = json.loads((self.run / "run.json").read_bytes())
        ap.RunJournal._validate(doc, self.policy["caps"])
        self.assertEqual((doc["stage"], doc["terminal"]), ("guard", "HARD_STOP"))
        self.assertEqual(doc["outcomes"][-1]["classification"]["reason"], "FACT:protection_failed")
        self.stopped("AUTOPILOT_FILE_CHANGED", self.inspect_journal)
        self.assertEqual([s for s, _ in self.dispatches], ["hardware"])

    def test_cooperative_stage_deadline_caps_before_next_write_and_resets_scope(self):
        self.build()
        clock = [0]
        def operation(prefix):
            self.store.json(prefix + "/identify.json", [], "identify")
            clock[0] = self.policy["caps"]["stage_wall_seconds"] + 1
            self.store.check()
            self.fail("deadline failed to stop")
        with mock.patch.object(ap.time, "monotonic", side_effect=lambda: clock[0]):
            self.stopped("CAP_REACHED", lambda: self.journal.perform("identify", operation))
        doc = self.inspect_journal()
        self.assertEqual((doc["stage"], doc["terminal"]), ("identify", "CAP_REACHED"))
        self.assertIsNone(self.journal._deadline)
        self.assertEqual(self.dispatches, [])

    def test_completion_refusal_cannot_downgrade_original_hard_stop(self):
        self.build()
        protection = mock.Mock(side_effect=ap.Stop("STOPPED", "STOPPED", 3))
        self.stopped("AUTOPILOT_SAFETY_FACT", lambda: self.journal.perform("identify",
                     mock.Mock(side_effect=ap.Stop("AUTOPILOT_FILE_CHANGED")), completion_check=protection))
        doc = self.inspect_journal()
        self.assertEqual(doc["terminal"], "HARD_STOP")
        self.assertEqual(doc["outcomes"][-1]["classification"]["reason"], "FACT:protection_failed")
        protection.assert_called_once()
        for value in (None, {}, {"status": "PASS", "baseline_sha256": None, "files": 0},
                      {"status": "NOT_CONFIGURED", "baseline_sha256": None, "files": 1}):
            self.stopped("FORMAL_SAVE_PROTECTION_FAILED", lambda: ap.RunJournal._completion(lambda: value))

    def test_formal_completion_remains_bounded_after_stop(self):
        self.configure_baseline()
        p = self.inspect_preflight()
        (self.run / "STOP").write_bytes(b"")
        # STOP does not skip protection, but an expired protection deadline fails closed.
        clock = iter((0, self.policy["caps"]["stage_wall_seconds"] + 1))
        with mock.patch.object(ap.time, "monotonic", side_effect=lambda: next(clock)):
            self.stopped("FORMAL_SAVE_PROTECTION_FAILED", p.completion)
        self.assertEqual(p.formal.last["status"], "UNVERIFIED")
        self.assertIsNone(p.deadline)

    def test_boundary_owner_activity_defers_and_existing_terminal_is_immutable(self):
        self.add()
        p, driver = self.guarded_driver()
        self.process.return_value.stdout = '"SkyrimSE.exe","999","Console","1","100 K"\n'
        self.stopped("NO_OBSERVATION_OWNER_ACTIVE", driver.run)
        doc = self.inspect_journal()
        self.assertEqual((doc["stage"], doc["terminal"]), ("guard", "DEFER"))
        self.assertEqual(doc["outcomes"][-1]["classification"]["kind"], "DEFER")
        self.assertEqual(self.dispatches, [])
        before = tree(self.run)
        self.stopped("AUTOPILOT_FINAL", driver.run)
        self.stopped("AUTOPILOT_FINAL", lambda: self.journal.seal(ap.Stop("STOPPED", "STOPPED", 3)))
        self.assertEqual(tree(self.run), before)


class PreflightEvidenceTests(ProtectionFixture):
    def bind(self):
        p = self.inspect_preflight()
        self.snapshot = p.snapshot
        self.check.side_effect = p.check
        self.create()
        out = self.journal.perform("preflight", lambda prefix: ap.PreflightEvidence.publish(p, self.store, prefix),
                                   completion_check=p.completion)
        return p, self.journal.state["outcomes"][-1]["evidence"], out

    def test_s33d_source_schema_and_report_projection_are_bound(self):
        self.configure_baseline()
        p, rel, out = self.bind()
        good = out["document"]
        self.assertEqual(good["schema"], "modops.autopilot-preflight.v2")
        self.assertEqual(good["formal"]["source"], "checkout")
        result = {"terminal": "STOPPED", "code": "STOPPED"}
        report = ap.TerminalReport.project(self.journal.state, self.store, result, [p.completion()])
        self.assertEqual(report["formal_baseline_source"], "checkout")
        self.assertIn(b'Formal baseline source: "checkout"', ap.TerminalReport.render(report))
        self.assertEqual(set(report["formal_saves"]), {"status", "baseline_sha256", "files"})
        mutations = (lambda d: d.update(schema="modops.autopilot-preflight.v1"),
                     lambda d: d["formal"].pop("source"),
                     lambda d: d["formal"].update(source="none"),
                     lambda d: d["formal"].update(source="environment"),
                     lambda d: d["formal"].update(source="known_folder"),
                     lambda d: d["formal"].update(source="unknown"))
        for i, mutate in enumerate(mutations):
            doc = copy.deepcopy(good)
            mutate(doc)
            invalid = rel.rsplit("/", 1)[0] + f"/s33d-invalid-{i}.json"
            self.store.json(invalid, doc, "preflight")
            self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: ap.PreflightEvidence.read(self.store, invalid))

    def test_configured_exact_preimages_are_listed_and_stage_bound(self):
        self.configure_baseline(bom=True)
        before = tree(self.saves), tree(self.mo2), tree(self.downloads)
        p, rel, out = self.bind()
        doc = self.inspect_journal()
        self.assertEqual(out["code"], "PREFLIGHT_COMPLETE")
        self.assertEqual(doc["outcomes"][0]["report_sha256"], ap.digest(self.store.read(rel)))
        prefix = rel.rsplit("/", 1)[0]
        self.assertEqual(self.store.read(prefix + "/formal-baseline.json"), self.baseline.read_bytes())
        self.assertEqual(self.store.read(prefix + "/ModOrganizer.ini"), (self.mo2 / "ModOrganizer.ini").read_bytes())
        self.assertEqual(self.store.read(prefix + "/policy.json"), ap.canonical(self.policy))
        self.assertEqual(out["document"]["formal"]["baseline_sha256"], ap.digest(self.baseline.read_bytes()))
        self.assertEqual(ap.PreflightEvidence.verify(p, self.store, rel)["status"], "PASS")
        self.assertEqual((tree(self.saves), tree(self.mo2), tree(self.downloads)), before)
        self.assertEqual(pipeline.autonomy.status.call_count, 1)

    def test_bundle_absence_is_explicit_and_no_empty_baseline_is_fabricated(self):
        p, rel, out = self.bind()
        self.assertFalse(any(r["path"].endswith("formal-baseline.json") for r in self.files))
        self.assertEqual(out["document"]["formal"], {"path": str(self.roaming / "SkyrimModOps/FORMAL-SAVES.json"),
                                                    "configured": False, "source": "none", "roots": [],
                                                    "baseline_sha256": None, "files": 0})
        self.assertEqual(ap.PreflightEvidence.verify(p, self.store, rel)["status"], "NOT_CONFIGURED")

    def test_listed_preimages_are_never_adopted_after_change(self):
        self.configure_baseline()
        p, rel, _ = self.bind()
        path = self.store.path(rel.rsplit("/", 1)[0] + "/formal-baseline.json")
        path.write_bytes(path.read_bytes() + b" ")
        self.stopped("AUTOPILOT_FILE_CHANGED", lambda: ap.PreflightEvidence.verify(p, self.store, rel))
        self.stopped("AUTOPILOT_FILE_CHANGED", self.inspect_journal)

    def test_fresh_completion_refuses_valid_rebaseline_of_changed_save(self):
        self.configure_baseline()
        p, rel, _ = self.bind()
        self.save.write_bytes(b"changed synthetic save")
        self.configure_baseline()  # synthetic adversarial re-baseline, never a product operation
        before = tree(self.root)
        self.stopped("FORMAL_SAVE_CHANGED", p.completion)
        self.assertEqual(tree(self.root), before)

    def test_original_root_identity_survives_plain_directory_replacement(self):
        p = self.inspect_preflight()
        old = self.root / "downloads-preimage"
        self.downloads.rename(old)
        self.downloads.mkdir()
        self.snapshot = p.snapshot
        self.create()
        self.stopped("AUTOPILOT_INPUTS_CHANGED", lambda: ap.PreflightEvidence.publish(p, self.store, "binding"))
        self.assertEqual(self.files, [])

    def test_policy_and_game_default_drift_refuse_against_original_evidence(self):
        p, rel, _ = self.bind()
        policy_path = self.root / "policy.json"
        old = policy_path.read_bytes()
        policy_path.write_bytes(old + b" ")
        self.stopped("AUTOPILOT_INPUTS_CHANGED", lambda: ap.PreflightEvidence.verify(p, self.store, rel))
        policy_path.write_bytes(old)
        # This binding covers default names/light flags and counts, not game-file hashes.
        (self.game_data / modops.BASE_MASTERS[0]).write_bytes(plugin(flags=0x201))
        with self.assertRaises((ap.Stop, modops.ModopsError)):
            ap.PreflightEvidence.verify(p, self.store, rel)

    def test_closed_preflight_table_refuses_missing_and_malformed_members(self):
        p, rel, _ = self.bind()
        good = json.loads(self.store.read(rel))
        for i, mutate in enumerate((lambda d: d.update(schema="other"),
                                    lambda d: d["roots"]["target"].update(identity=[True, 2]),
                                    lambda d: d["formal"].update(configured=True),
                                    lambda d: d.update(consent_sha256="bad"))):
            value = copy.deepcopy(good)
            mutate(value)
            # Sibling projection alone cannot redirect to unlisted preimages.
            target = rel.rsplit("/", 1)[0] + f"/invalid-{i}.json"
            self.store.json(target, value, "preflight")
            with self.assertRaises(ap.Stop):
                ap.internal_outcome(self.store, "preflight", target)


    def test_observation_must_bind_this_journal_not_just_a_valid_snapshot(self):
        p = self.inspect_preflight()
        self.snapshot = dict(p.snapshot, consent_sha256="d" * 64)
        self.create()
        self.stopped("AUTOPILOT_INPUTS_CHANGED", lambda: self.journal.perform("preflight",
                     lambda prefix: ap.PreflightEvidence.publish(p, self.store, prefix)))
        doc = self.inspect_journal()
        self.assertEqual(doc["terminal"], "HARD_STOP")
        self.assertEqual(doc["outcomes"][-1]["code"], "AUTOPILOT_INPUTS_CHANGED")

    def test_self_rehashed_preflight_outcome_cannot_lose_its_bound_evidence(self):
        _, _, _ = self.bind()
        doc = self.inspect_journal()
        for mutate in (lambda d: d["outcomes"][0].update(evidence=None),
                       lambda d: d["outcomes"][0].update(report_sha256="0" * 64),
                       lambda d: d["outcomes"][0].update(code="IDENTIFY_COMPLETE")):
            value = copy.deepcopy(doc)
            mutate(value)
            value["self_sha256"] = ap.digest(ap.canonical({k: v for k, v in value.items() if k != "self_sha256"}))
            self.stopped("AUTOPILOT_RUN_INVALID", lambda: ap.RunJournal._validate(value, self.policy["caps"]))


class OwnershipTests(ProtectionFixture):
    def prepare_trial(self, **kwargs):
        return super().prepare_trial(trial="Synthetic", **kwargs)

    def own(self, *, durable=False):
        self.p = self.inspect_preflight()
        if durable:
            self.snapshot = self.p.snapshot
            self.check.side_effect = self.p.check
            self.create()
            self.journal.begin("preflight")
        self.lease = ap.TargetOwnership(self.p, self.store)
        self.lease.acquire()
        def release():
            if self.lease.phase in ("held", "installed") and self.lease.path.exists():
                self.lease.release()
        self.addCleanup(release)
        return self.lease

    def test_actual_installer_lock_excludes_competitors_and_is_durably_charged(self):
        before = tree(self.downloads), tree(self.mo2 / "profiles"), tree(self.saves)
        lease = self.own(durable=True)
        self.assertEqual(lease.path.name, modops.NI_LOCK)
        doc = self.inspect_journal()
        self.assertEqual(doc["counters"]["disk_bytes"], 2 * ap.RUN_LIMIT + len(ap.RUN_MARKER_BYTES) + len(lease.raw))
        other = ap.TargetOwnership(self.p, self.store)
        exc = self.stopped("AUTOPILOT_TARGET_LOCKED", other.acquire)
        self.assertEqual((exc.terminal, exc.exit_code), ("DEFER", 4))
        ctx = mock.Mock(mo2=self.mo2, root=lease.path.parent / "123456abcdef", install_id="123456abcdef")
        with self.assertRaises(modops.ModopsError) as caught:
            modops.ni_lock(ctx)
        self.assertEqual(caught.exception.code, "INSTALL_LOCKED")
        self.assertEqual(lease.path.read_bytes(), lease.raw)
        self.assertEqual((tree(self.downloads), tree(self.mo2 / "profiles"), tree(self.saves)), before)
        lease.release()
        self.assertFalse(lease.path.exists())
        lease.release()  # explicit idempotent release, never a fresh lock adoption
        self.stopped("AUTOPILOT_OWNERSHIP_INVALID", lease.acquire)

    def test_stale_same_pid_lock_is_never_stolen_or_removed(self):
        p = self.inspect_preflight()
        lease = ap.TargetOwnership(p, self.store)
        lease.path.parent.mkdir(parents=True)
        raw = ap.canonical({"pid": ap.os.getpid(), "run": str(self.run)})
        lease.path.write_bytes(raw)
        before = tree(self.root)
        self.stopped("AUTOPILOT_TARGET_LOCKED", lease.acquire)
        self.assertEqual(tree(self.root), before)

    def test_stop_activity_and_budget_refuse_before_lock_write(self):
        p = self.inspect_preflight()
        lease = ap.TargetOwnership(p, self.store)
        (self.run / "STOP").write_bytes(b"")
        self.stopped("STOPPED", lease.acquire)
        (self.run / "STOP").unlink()
        self.process.return_value.stdout = '"ModOrganizer.exe","888","Console","1","100 K"\n'
        self.stopped("NO_OBSERVATION_OWNER_ACTIVE", lease.acquire)
        self.process.return_value.stdout = '"python.exe","888","Console","1","100 K"\n'
        self.store.counters["disk_bytes"] = self.policy["caps"]["disk_bytes"]
        self.stopped("CAP_REACHED", lease.acquire)
        self.assertFalse((self.mo2 / "modops").exists())

    def test_creation_race_preserves_winner_and_never_refunds_reservation(self):
        p = self.inspect_preflight()
        lease = ap.TargetOwnership(p, self.store)
        create = modops.ni_create
        def raced(path):
            path.write_bytes(b"other owner won")
            return create(path)
        with mock.patch.object(modops, "ni_create", side_effect=raced):
            self.stopped("AUTOPILOT_TARGET_LOCKED", lease.acquire)
        self.assertEqual(lease.path.read_bytes(), b"other owner won")
        self.assertEqual(self.store.counters["disk_bytes"], len(lease.raw))

    def test_race_after_claim_rechecks_activity_and_releases_only_own_lock(self):
        p = self.inspect_preflight()
        lease = ap.TargetOwnership(p, self.store)
        original = ap.os.fsync
        def interfered(fd):
            original(fd)
            (self.mo2 / "profiles/Unexpected").mkdir()
        with mock.patch.object(ap.os, "fsync", side_effect=interfered):
            exc = self.stopped("AUTOPILOT_TARGET_CHANGED", lease.acquire)
            self.assertEqual((exc.terminal, exc.exit_code), ("HARD_STOP", 1))
        self.assertFalse(lease.path.exists())
        self.assertTrue((self.mo2 / "profiles/Unexpected").exists())

    def test_partial_lock_write_is_not_adopted_or_deleted(self):
        p = self.inspect_preflight()
        lease = ap.TargetOwnership(p, self.store)
        with mock.patch.object(ap.os, "fsync", side_effect=OSError("synthetic interrupted lock flush")):
            with self.assertRaises(OSError):
                lease.acquire()
        self.assertTrue(lease.path.exists())
        self.assertEqual(lease.phase, "new")
        self.stopped("AUTOPILOT_OWNERSHIP_LOST", lease.release)

    def test_lock_changed_bytes_are_never_deleted_even_when_pid_matches(self):
        lease = self.own()
        lease.path.write_bytes(b"foreign replacement")
        self.stopped("AUTOPILOT_OWNERSHIP_LOST", lease.check)
        self.stopped("AUTOPILOT_OWNERSHIP_LOST", lease.release)
        self.assertEqual(lease.path.read_bytes(), b"foreign replacement")
        lease.phase = "abandoned"  # fixture cleanup must not delete the foreign file

    def test_identical_bytes_at_a_different_identity_do_not_prove_ownership(self):
        lease = self.own()
        aside = lease.path.with_name("old-lock")
        lease.path.rename(aside)  # retain original inode so it cannot be reused
        lease.path.write_bytes(lease.raw)
        self.stopped("AUTOPILOT_OWNERSHIP_LOST", lease.check)
        self.stopped("AUTOPILOT_OWNERSHIP_LOST", lease.release)
        self.assertEqual(lease.path.read_bytes(), lease.raw)
        lease.phase = "abandoned"

    def test_unexpected_new_profiles_mods_and_replaced_parents_are_refused(self):
        lease = self.own()
        for sub in ("profiles", "mods"):
            path = self.mo2 / sub / "Unexpected"
            path.mkdir()
            exc = self.stopped("AUTOPILOT_TARGET_CHANGED", lease.check)
            self.assertEqual((exc.terminal, exc.exit_code), ("HARD_STOP", 1))
            path.rmdir()
        old = self.mo2 / "mods-old"
        (self.mo2 / "mods").rename(old)
        (self.mo2 / "mods").mkdir()
        self.stopped("AUTOPILOT_OWNERSHIP_LOST", lease.check)
        (self.mo2 / "mods").rmdir()
        old.rename(self.mo2 / "mods")
        lease.check()

    def r8_entries_change_rule(self, point):
        p = self.inspect_preflight()
        lease = ap.TargetOwnership(p, self.store)
        if point == "check":
            lease.acquire()
            self.addCleanup(lambda: lease.release() if lease.phase == "held" else None)
        if point == "verify":
            rel = ap.PreflightEvidence.publish(p, self.store, "r8-preflight")
        for active in (False, True):
            changed, probes = [], []
            entries, owner = ap.TargetOwnership.entries_for, ap.DownloadsPreflight.owner_active
            def raced(preflight):
                value = entries(preflight)
                value["profiles"]["SyntheticNewProfile"] = [0, 0]
                changed.append(True)
                return value
            def activity(preflight, *, final=False):
                if changed:
                    probes.append(final)
                    return active
                return owner(preflight, final=final)
            operations = {"inspect": self.inspect_preflight, "acquire": lease.acquire,
                          "check": lease.check, "run": ap.RunOwnership(p).acquire,
                          "verify": lambda: ap.PreflightEvidence.verify(p, self.store, rel)}
            before = tree(self.run), tree(self.mo2)
            with self.subTest(point=point, active=active), \
                    mock.patch.object(ap.TargetOwnership, "entries_for", side_effect=raced), \
                    mock.patch.object(ap.DownloadsPreflight, "owner_active", activity):
                exc = self.stopped("NO_OBSERVATION_OWNER_ACTIVE" if active else "AUTOPILOT_TARGET_CHANGED",
                                   operations[point])
                self.assertEqual((exc.terminal, exc.exit_code), ("DEFER", 4) if active else ("HARD_STOP", 1))
                self.assertEqual(probes, [False])
                self.assertEqual((tree(self.run), tree(self.mo2)), before)

    def test_r8_entries_mismatch_at_inspect_uses_owner_rule(self):
        self.r8_entries_change_rule("inspect")

    def test_r8_entries_mismatch_at_evidence_verify_uses_owner_rule(self):
        self.r8_entries_change_rule("verify")

    def test_r8_entries_mismatch_at_target_acquire_uses_owner_rule(self):
        self.r8_entries_change_rule("acquire")

    def test_r8_entries_mismatch_at_lease_check_uses_owner_rule(self):
        self.r8_entries_change_rule("check")

    def test_r8_entries_mismatch_at_run_acquire_uses_owner_rule(self):
        self.r8_entries_change_rule("run")

    def test_real_installer_borrows_same_lock_without_unlock_gap(self):
        lease = self.own()
        self.prepare_trial()
        self.trial.before_mutation = lambda: (lease.check(), self.p.before_mutation())
        acquired = self.trial.acquire("owned/acquire")
        original_lock, original_unlock = modops.ni_lock, modops.ni_unlock
        transaction = modops.ni_transaction
        def locked(ctx, args, lim):
            self.assertEqual(lease.phase, "installing")
            self.assertIs(lease.borrowed, ctx)
            self.assertEqual(lease.path.read_bytes(), lease.raw)
            self.assertEqual(modops.ni_file_id(lease.path), lease.identity)
            return transaction(ctx, args, lim)
        with mock.patch.object(modops, "ni_transaction", side_effect=locked):
            with lease.installer_scope(self.trial):
                installed = self.trial.install_trial(acquired["manifest_path"], "owned/install")
                self.assertTrue(lease.path.exists())
                lease.check()
        self.assertEqual((modops.ni_lock, modops.ni_unlock), (original_lock, original_unlock))
        self.assertEqual(lease.phase, "installed")
        self.assertIsNone(lease.borrowed)
        self.assertEqual(lease.bound["profile"], installed["document"]["profile"]["name"])
        audited = self.audit_trial(installed["receipt_path"], "owned/audit")
        self.assertEqual(audited["terminal"], "TRIAL_INSTALLED_AUDITED")
        lease.check()
        lease.release()
        self.assertFalse(lease.path.exists())

    def test_scope_rejects_wrong_backend_context_nested_scope_and_early_release(self):
        lease = self.own()
        self.prepare_trial()
        original = modops.ni_lock, modops.ni_unlock
        with lease.installer_scope(self.trial):
            ctx = mock.Mock(mo2=self.root / "not-target")
            self.stopped("AUTOPILOT_OWNERSHIP_INVALID", lambda: modops.ni_lock(ctx))
            self.stopped("AUTOPILOT_OWNERSHIP_INVALID", lease.release)
            with self.assertRaises(ap.Stop) as caught:
                with lease.installer_scope(self.trial):
                    self.fail("nested scope admitted")
            self.assertEqual(caught.exception.code, "AUTOPILOT_OWNERSHIP_INVALID")
        self.assertEqual((modops.ni_lock, modops.ni_unlock), original)
        self.assertEqual(lease.phase, "held")

    def test_scope_restores_backend_on_interruption_without_adopting_a_trial(self):
        lease = self.own()
        self.prepare_trial()
        original = modops.ni_lock, modops.ni_unlock
        with self.assertRaises(KeyboardInterrupt):
            with lease.installer_scope(self.trial):
                raise KeyboardInterrupt()
        self.assertEqual((modops.ni_lock, modops.ni_unlock), original)
        self.assertTrue(lease.path.exists())
        self.assertFalse((self.mo2 / "profiles" / lease.bound["profile"]).exists())

    def test_backend_rollback_failure_retains_lease_and_restores_adapters(self):
        lease = self.own()
        self.prepare_trial()
        acquired = self.trial.acquire("owned/acquire")
        original = modops.ni_lock, modops.ni_unlock
        with mock.patch.object(modops, "ni_stage", side_effect=modops.ModopsError("INSTALL_VERIFY_FAILED", "synthetic")), \
                mock.patch.object(modops, "ni_take_back", return_value=([], ["synthetic protection failure"])) as rollback:
            with lease.installer_scope(self.trial):
                exc = self.stopped("ROLLBACK_FAILED", lambda: self.trial.install_trial(acquired["manifest_path"], "owned/install"))
        self.assertEqual((exc.terminal, exc.exit_code), ("ROLLBACK_FAILED", 5))
        rollback.assert_called_once()
        self.assertEqual((modops.ni_lock, modops.ni_unlock), original)
        self.assertEqual(lease.path.read_bytes(), lease.raw)
        self.assertIsNone(lease.borrowed)
        lease.release()

    def test_stop_does_not_prevent_releasing_only_our_lock(self):
        lease = self.own()
        (self.run / "STOP").write_bytes(b"")
        self.stopped("STOPPED", lease.check)
        lease.release()
        self.assertFalse(lease.path.exists())
        self.assertTrue((self.run / "STOP").exists())

    def test_new_profile_between_preflight_and_claim_is_not_adopted(self):
        p = self.inspect_preflight()
        (self.mo2 / "profiles/Unexpected").mkdir()
        lease = ap.TargetOwnership(p, self.store)
        exc = self.stopped("AUTOPILOT_TARGET_CHANGED", lease.acquire)
        self.assertEqual((exc.terminal, exc.exit_code), ("HARD_STOP", 1))
        self.assertFalse(lease.path.exists())
        self.assertFalse((self.mo2 / "modops").exists())

    def test_locked_target_is_a_durable_defer_not_unlisted_failure(self):
        p = self.inspect_preflight()
        self.snapshot = p.snapshot
        self.create()
        lease = ap.TargetOwnership(p, self.store)
        lease.path.parent.mkdir(parents=True)
        lease.path.write_bytes(b"other owner")
        self.stopped("AUTOPILOT_TARGET_LOCKED", lambda: self.journal.perform("preflight", lambda prefix: lease.acquire(),
                     completion_check=p.completion))
        doc = self.inspect_journal()
        self.assertEqual((doc["terminal"], doc["outcomes"][-1]["exit"]), ("DEFER", 4))
        self.assertEqual(doc["outcomes"][-1]["classification"]["kind"], "DEFER")
        self.assertEqual(lease.path.read_bytes(), b"other owner")

    def test_trial_path_checks_formal_roots_then_detects_new_profile_activity(self):
        lease = self.own()
        self.prepare_trial()
        profile = self.mo2 / "profiles" / (self.trial.trial + " -nm-" + self.trial.install["install_id"])
        self.p.formal.roots.append(profile / "saves")
        self.stopped("AUTOPILOT_TARGET_PROTECTED", lambda: lease.bind_trial(self.trial))
        self.p.formal.roots.pop()
        profile.mkdir()
        exc = self.stopped("AUTOPILOT_TARGET_CHANGED", lambda: lease.bind_trial(self.trial))
        self.assertEqual((exc.terminal, exc.exit_code), ("HARD_STOP", 1))
        self.assertIsNone(lease.bound)


class RunOwnershipTests(ProtectionFixture):
    def claim(self):
        self.p = self.inspect_preflight()
        self.claimed = ap.RunOwnership(self.p).acquire()
        self.addCleanup(lambda: self.claimed.release() if self.claimed.phase == "held" else None)
        return self.claimed

    def owned_journal(self):
        lease = self.claim()
        return ap.RunJournal.create(self.run, self.p.snapshot, self.p.policy, self.p.inputs,
            preflight=self.p.before_mutation, check=self.p.check, ownership=lease)

    def test_claim_precedes_every_journal_write_and_is_charged_once(self):
        real_replace = ap.os.replace
        events = []
        def replace(src, dest):
            self.claimed.verify()
            events.append(Path(dest).name)
            return real_replace(src, dest)
        with mock.patch.object(ap.os, "replace", side_effect=replace):
            journal = self.owned_journal()
        doc = ap.RunJournal.inspect(self.run, self.p.snapshot, self.p.policy, self.p.inputs)
        self.assertEqual(events, [ap.RUN_MARKER, "run.json"])
        self.assertEqual(doc["run_owner"], self.claimed.binding())
        self.assertEqual(doc["counters"]["disk_bytes"], 2 * ap.RUN_LIMIT + len(ap.RUN_MARKER_BYTES) + len(self.claimed.raw))
        before = tree(self.run)
        self.stopped("AUTOPILOT_RUN_NOT_EMPTY", lambda: ap.RunJournal.create(self.run, self.p.snapshot, self.p.policy,
                     self.p.inputs, preflight=self.p.before_mutation, check=self.p.check, ownership=self.claimed))
        self.assertEqual(tree(self.run), before)
        journal.checkpoint()

    def test_lock_cannot_be_adopted_without_live_object_or_after_release(self):
        lease = self.claim()
        self.stopped("AUTOPILOT_RUN_NOT_EMPTY", lambda: ap.RunJournal.create(self.run, self.p.snapshot, self.p.policy,
                     self.p.inputs, preflight=self.p.before_mutation, check=self.p.check))
        lease.release()
        self.stopped("AUTOPILOT_OWNERSHIP_LOST", lambda: ap.RunJournal.create(self.run, self.p.snapshot, self.p.policy,
                     self.p.inputs, preflight=self.p.before_mutation, check=self.p.check, ownership=lease))
        self.assertEqual(tree(self.run), [])

    def test_foreign_claim_blocks_failure_checkpoints_and_is_never_deleted(self):
        journal = self.owned_journal()
        original = (self.run / "run.json").read_bytes()
        self.claimed.path.write_bytes(b"foreign")
        self.stopped("AUTOPILOT_OWNERSHIP_LOST", journal.checkpoint)
        self.assertTrue(journal._broken)
        self.assertEqual((self.run / "run.json").read_bytes(), original)
        self.stopped("AUTOPILOT_OWNERSHIP_LOST", self.claimed.release)
        self.assertEqual(self.claimed.path.read_bytes(), b"foreign")
        self.claimed.phase = "abandoned"

    def test_same_bytes_new_inode_do_not_authorize_journal_write(self):
        journal = self.owned_journal()
        original = (self.run / "run.json").read_bytes()
        self.claimed.path.rename(self.run / "old-lock")
        self.claimed.path.write_bytes(self.claimed.raw)
        self.stopped("AUTOPILOT_OWNERSHIP_LOST", journal.checkpoint)
        self.assertEqual((self.run / "run.json").read_bytes(), original)
        self.claimed.phase = "abandoned"

    def test_exclusive_create_race_preserves_winner_and_no_marker(self):
        p = self.inspect_preflight()
        claim = ap.RunOwnership(p)
        create = modops.ni_create
        def raced(path):
            path.write_bytes(b"winner")
            return create(path)
        with mock.patch.object(modops, "ni_create", side_effect=raced):
            exc = self.stopped("AUTOPILOT_RUN_LOCKED", claim.acquire)
        self.assertEqual((exc.terminal, exc.exit_code), ("DEFER", 4))
        self.assertEqual(claim.path.read_bytes(), b"winner")
        self.assertFalse((self.run / ap.RUN_MARKER).exists())

    def test_partial_flush_leaves_unadoptable_claim(self):
        p = self.inspect_preflight()
        claim = ap.RunOwnership(p)
        with mock.patch.object(ap.os, "fsync", side_effect=OSError("synthetic partial flush")), self.assertRaises(OSError):
            claim.acquire()
        self.assertEqual(claim.phase, "new")
        self.assertTrue(claim.path.exists())
        self.stopped("AUTOPILOT_RUN_NOT_EMPTY", lambda: ap.RunOwnership(p).acquire())
        self.assertFalse((self.run / "run.json").exists())

    def test_prepublication_unrelated_file_is_not_adopted_or_removed(self):
        p = self.inspect_preflight()
        claim = ap.RunOwnership(p)
        fsync = ap.os.fsync
        def raced(fd):
            fsync(fd)
            (self.run / "other").write_bytes(b"keep")
        with mock.patch.object(ap.os, "fsync", side_effect=raced):
            self.stopped("AUTOPILOT_RUN_NOT_EMPTY", claim.acquire)
        self.assertFalse(claim.path.exists())
        self.assertEqual((self.run / "other").read_bytes(), b"keep")
        self.assertFalse((self.run / ap.RUN_MARKER).exists())

    def test_cap_counts_claim_before_first_write(self):
        p = self.inspect_preflight()
        p.policy[1]["caps"]["disk_bytes"] = 2 * ap.RUN_LIMIT + len(ap.RUN_MARKER_BYTES)
        claim = ap.RunOwnership(p)
        self.stopped("CAP_REACHED", claim.acquire)
        self.assertEqual(tree(self.run), [])

    def test_absent_run_created_stop_safe_release_and_no_more_checkpoint(self):
        self.run.rmdir()
        journal = self.owned_journal()
        (self.run / "STOP").write_bytes(b"")
        self.stopped("STOPPED", journal.check)
        self.claimed.release()
        before = tree(self.run)
        self.stopped("AUTOPILOT_OWNERSHIP_LOST", journal.checkpoint)
        self.assertEqual(tree(self.run), before)


class OwnedSessionTests(ProtectionFixture):
    def test_b1_rechecks_pending_after_run_ownership(self):
        calls = []
        def checked(root, *, action, **kwargs):
            calls.append(action)
            if len(calls) == 2:
                raise modops.ModopsError("S5A_PENDING_ROLLBACK", "appeared after ownership")
            return {"state": "CLEAR"}
        before_mo2 = tree(self.mo2)
        with mock.patch.object(modops, "skse_require_no_pending", side_effect=checked):
            with self.assertRaises(ap.Stop) as caught:
                with self.session():
                    self.fail("an unresolved stage must never enter the session")
        self.assertEqual(caught.exception.code, "S5A_PENDING_ROLLBACK")
        self.assertEqual(calls[:2], ["startup", "startup"])
        self.assertEqual(tree(self.mo2), before_mo2)

    def test_t3_driver_wires_the_nexus_adapter_to_the_acquisition_check(self):
        with self.session() as owned:
            driver = self.driver_for(owned)
            blocked = modops.ModopsError("S5A_PENDING_ROLLBACK", "synthetic pending")
            with mock.patch.object(modops, "skse_require_no_pending", side_effect=blocked) as gate:
                with self.assertRaises(ap.Stop) as caught:
                    driver.adapter.pending_check()
            self.assertEqual(caught.exception.code, "S5A_PENDING_ROLLBACK")
            self.assertEqual(gate.call_args.kwargs["action"], "acquisition")


    def setUp(self):
        super().setUp()
        patch = mock.patch.object(pipeline.autonomy, "load_consent", return_value={"consent_sha256": "c" * 64})
        self.consent = patch.start()
        self.addCleanup(patch.stop)

    def session(self):
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        return ap.OwnedSession(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170")

    def observe(self, owned):
        self.journal, self.snapshot = owned.j, owned.p.snapshot
        self.store, self.files, self.counters = owned.j.artifacts, owned.j.state["files"], owned.j.state["counters"]
        return self.inspect_journal()

    def driver_for(self, owned, **options):
        from test_modops_autonomy_supply import runner
        self.observe(owned)
        def main(argv):
            self.dispatches.append((self.inspect_journal()["active"]["stage"], argv))
            return modops.main(argv)
        return owned.driver(query_once=self.durable_wire, wait=self.wait, runner=runner(), main=options.get("main", main))

    def observe_hardware(self, owned):
        driver = self.driver_for(owned)
        def hardware(prefix):
            owned.before_mutation()
            return ap.planning_command(owned.j.artifacts, "hardware", ["--mo2", str(self.mo2)],
                                       prefix, prefix + "/hardware.json", main=driver.main)
        driver.stage("hardware", hardware)
        return self.observe(owned)

    def test_owned_check_runs_actual_preflight_once_with_or_without_target_lease(self):
        owned = self.session()
        with owned:
            with mock.patch.object(owned.p, "check", wraps=owned.p.check) as checked, \
                    mock.patch.object(owned.run_lease, "verify", wraps=owned.run_lease.verify) as run_check, \
                    mock.patch.object(owned.lease, "check", wraps=owned.lease.check) as target_check:
                owned.check()
            checked.assert_called_once_with()
            run_check.assert_called_once_with()
            target_check.assert_not_called()
            self.assertEqual(owned.lease.phase, "new")
            self.assertFalse(owned.lease.path.exists())
            # A bootstrap without the target claim still performs the real
            # preflight check; skipping duplicate work is not skipping guards.
            lease = owned.lease
            owned.lease = None
            try:
                with mock.patch.object(owned.p, "check", wraps=owned.p.check) as checked:
                    owned.check()
                checked.assert_called_once_with()
                (self.run / "STOP").write_bytes(b"")
                self.stopped("STOPPED", owned.check)
            finally:
                owned.lease = lease
            self.stopped("STOPPED", owned.check)

    def historical_run(self, owned, *, schema=None, sequence=2):
        """A pre-S6a run on disk: preflight, then the target claim as the second outcome, in the v1 ownership shape."""
        self.observe(owned)
        path = self.run / "run.json"
        doc = json.loads(path.read_bytes())
        rel = f"stages/{sequence:05d}-ownership/ownership.json"
        claim = {"schema": schema or ap.OwnedSession.SCHEMA_V1, "preflight": doc["outcomes"][0]["evidence"], "run_owner": doc["run_owner"],
                 "target_lock": {"path": str(Path(self.mo2) / "modops/new-installs" / modops.NI_LOCK), "sha256": "a" * 64, "bytes": 8, "identity": [1, 2]},
                 "target_containers": {}}
        if schema == ap.OwnedSession.SCHEMA:
            claim["seal_sha256"] = "b" * 64
        data = ap.canonical(claim)
        (self.run / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.run / rel).write_bytes(data)
        doc["files"].append({"path": rel, "sha256": ap.digest(data), "bytes": len(data), "stage": "ownership"})
        doc["counters"]["disk_bytes"] += len(data)
        doc["outcomes"].append({"sequence": sequence, "stage": "ownership", "attempt": 0, "exit": 0, "code": "OWNERSHIP_COMPLETE", "report_sha256": ap.digest(data),
                                "terminal": None, "classification": {"kind": "PASS", "reason": "INTERNAL"}, "evidence": rel})
        doc["self_sha256"] = ap.digest(ap.canonical({k: v for k, v in doc.items() if k != "self_sha256"}))
        path.write_bytes(ap.canonical(doc))
        return doc, rel

    def test_a_pre_s6a_run_stays_valid_read_only_and_a_v1_claim_never_authorizes(self):
        # S6a repair S1: historical (v1) ownership claimed the target second; that run still validates and recovers read-only.
        self.configure_baseline(bom=True)
        with self.session() as owned:
            doc, rel = self.historical_run(owned)
            inspected = self.inspect_journal()
            self.assertEqual([r["stage"] for r in inspected["outcomes"]], ["preflight", "ownership"])
            self.assertEqual(ap.recovery_run(self.run)[1]["self_sha256"], doc["self_sha256"])
            caps = ap.document_caps(ap.RunJournal.bindings(self.snapshot, self.policy, self.inputs), doc)
            store = ap.Artifacts(Path(os.path.abspath(self.run)).resolve(), doc["files"], doc["counters"], caps,
                                 checkpoint=lambda: self.fail("read-only"), check=lambda: None, series_spent=doc.get("series_spent"))
            claim = ap.OwnedSession.read_ownership(store, rel, doc["schema"])
            self.assertEqual(claim["schema"], ap.OwnedSession.SCHEMA_V1)
            self.assertNotIn("seal_sha256", claim)
            # no authority: the seal-bearing validation of a claim refuses the v1 document and a v1 command record
            self.assertNotEqual(ap.OwnedSession.SCHEMA, ap.OwnedSession.SCHEMA_V1)
            self.assertNotEqual(ap.COMMAND_SCHEMA, ap.COMMAND_SCHEMA_V1)

    def test_a_current_ownership_claim_cannot_be_the_second_outcome_nor_a_v1_one_a_later_outcome(self):
        self.configure_baseline(bom=True)
        with self.session() as owned:
            self.historical_run(owned, schema=ap.OwnedSession.SCHEMA)
            self.stopped("AUTOPILOT_INPUTS_CHANGED", self.inspect_journal)
        self.tearDown(), self.setUp()
        self.configure_baseline(bom=True)
        with self.session() as owned:
            self.historical_run(owned, sequence=3)
            with self.assertRaises(ap.Stop):
                self.inspect_journal()
            with self.assertRaises(ap.RecoveryRefusal) as refused:
                ap.recovery_run(self.run)
            self.assertEqual(refused.exception.code, "RECOVERY_BINDING_FAILED")

    def test_a_v1_command_record_never_satisfies_a_plan_dependent_stage(self):
        self.configure_baseline(bom=True)
        with self.session() as owned:
            store = self.observe(owned) and owned.j.artifacts
            body = {"schema": ap.COMMAND_SCHEMA_V1, "stage": "acquire", "exit": 0, "report": None, "artifact": None,
                    "output_key": "x", "stdout": "", "stderr": ""}
            rel = "historical/acquire-command.json"
            store.json(rel, body, "acquire")
            self.stopped("PLAN_SEAL_PROJECTION_MISMATCH", lambda: ap.autopilot_outcome(store, rel))
            hardware = dict(body, stage="hardware")
            store.json("historical/hardware-command.json", hardware, "hardware")
            self.stopped("AUTOPILOT_REPORT_MISSING", lambda: ap.autopilot_outcome(store, "historical/hardware-command.json"))
            store.json("historical/mixed.json", dict(body, seal_sha256="a" * 64), "acquire")
            self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: ap.autopilot_outcome(store, "historical/mixed.json"))
            store.json("historical/v2-unsealed.json", dict(body, schema=ap.COMMAND_SCHEMA), "acquire")
            self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: ap.autopilot_outcome(store, "historical/v2-unsealed.json"))

    def test_full_owned_bootstrap_real_trial_borrow_and_durable_protection(self):
        self.configure_baseline(bom=True)
        self.add()
        before = tree(self.downloads), tree(self.saves), tree(self.mo2 / "profiles/Existing"), tree(self.game_data)
        with self.session() as owned:
            boot = self.observe(owned)
            self.assertEqual([r["stage"] for r in boot["outcomes"]], ["preflight"])
            self.assertEqual(owned.lease.phase, "new")
            self.assertFalse(owned.lease.path.exists())
            self.assertEqual(pipeline.autonomy.status.call_count, 1)
            driver = self.driver_for(owned)
            result = driver.run()
            self.assertEqual((result["terminal"], result["exit"]), ("TRIAL_INSTALLED_AUDITED", 0))
            owned.run_lease.verify()
            owned.lease.check()
            self.assertEqual(owned.lease.phase, "installed")
            claim = ap.OwnedSession.read_ownership(owned.j.artifacts, owned.ownership_rel)
            self.assertEqual(set(claim["target_containers"]), {"modops", "modops/new-installs"})
            self.assertEqual(claim["target_containers"], owned.target_containers())
            doc = self.inspect_journal()
            log = doc["protections"]
            for stage in ("ownership", "quarantine", "acquire", "install"):
                self.assertTrue(any(r["stage"] == stage and r["when"] == "before_mutation" for r in log), stage)
            self.assertEqual((log[-1]["stage"], log[-1]["when"], log[-1]["status"]), ("audit", "completion", "PASS"))
            self.assertTrue(all(r["baseline_sha256"] == ap.digest(self.baseline.read_bytes()) for r in log))
            self.assertEqual([r["sequence"] for r in log], list(range(1, len(log) + 1)))
            scope = next(r for r in self.files if r["path"].endswith("/target-scope.json"))
            bound = json.loads(self.store.read(scope["path"]))
            self.assertEqual(bound["trial"]["install_id"], json.loads(self.store.read(result["receipt"]))["install_id"])
            self.assertEqual(bound["ownership"], owned.ownership_rel)
        self.assertFalse(owned.run_lease.path.exists())
        self.assertFalse(owned.lease.path.exists())
        self.assertEqual((tree(self.downloads), tree(self.saves), tree(self.mo2 / "profiles/Existing"), tree(self.game_data)), before)
        # Read-only historical inspection does NOT require a currently held lock.
        self.assertEqual(self.inspect_journal(), doc)
        self.assertFalse((self.run / "report.json").exists())

    def test_bundle_absence_log_is_explicit_not_invented_pass(self):
        self.add()
        with self.session() as owned:
            self.driver_for(owned).run()
            self.assertTrue(all(r["status"] == "NOT_CONFIGURED" and r["baseline_sha256"] is None for r in self.inspect_journal()["protections"]))

    def test_disabled_snapshot_writes_nothing_and_never_claims(self):
        snapshot = {"code_paths": {}}
        before = tree(self.run), tree(self.mo2)
        with mock.patch.object(pipeline.autonomy, "status", return_value=snapshot):
            self.stopped("AUTONOMY_DISABLED", self.session)
        self.assertEqual((tree(self.run), tree(self.mo2)), before)

    def test_exact_bootstrap_cannot_be_used_as_general_restart_or_guard_bypass(self):
        with self.session() as owned:
            driver = self.driver_for(owned)
            driver.before_mutation = mock.Mock()
            before = tree(self.run)
            self.stopped("AUTOPILOT_INTENT_AMBIGUOUS", driver.run)
            self.assertEqual(tree(self.run), before)
            driver.before_mutation = owned.before_mutation
            self.journal.begin("hardware")
            before = tree(self.run)
            self.stopped("AUTOPILOT_INTENT_AMBIGUOUS", driver.run)
            self.assertEqual(tree(self.run), before)
            self.assertEqual(self.dispatches, [])

    def test_partial_bootstrap_refuses_extra_listed_evidence(self):
        with self.session() as owned:
            driver = self.driver_for(owned)
            self.store.json("extra.json", {}, "other")
            self.stopped("AUTOPILOT_INTENT_AMBIGUOUS", driver.run)
            self.assertEqual(self.dispatches, [])

    def test_target_contention_is_durable_and_run_claim_is_released(self):
        lock = self.mo2 / "modops/new-installs" / modops.NI_LOCK
        lock.parent.mkdir(parents=True)
        lock.write_bytes(b"other controller")
        before = tree(self.mo2)
        owned = self.session()
        self.stopped("AUTOPILOT_TARGET_LOCKED", owned.__enter__)
        doc = self.observe(owned)
        self.assertEqual((doc["stage"], doc["terminal"]), ("guard", "DEFER"))
        self.assertEqual(owned.lease.phase, "new")
        self.assertEqual(doc["counters"]["network_requests"], 0)
        self.assertEqual(tree(self.mo2), before)
        self.assertEqual(lock.read_bytes(), b"other controller")
        self.assertFalse(owned.run_lease.path.exists())
        self.assertEqual(doc["protections"][-1]["when"], "completion")

    def test_changed_consent_blocks_every_claim_before_mutation(self):
        owned = self.session()
        self.consent.return_value = {"consent_sha256": "d" * 64}
        self.stopped("AUTOPILOT_INPUTS_CHANGED", owned.__enter__)
        self.assertFalse((self.mo2 / "modops").exists())
        self.assertFalse(owned.run_lease.path.exists())
        self.assertIsNone(owned.j)
        self.assertFalse((self.run / "run.json").exists())

    def test_save_change_before_mutation_and_after_stop_is_logged_and_classified(self):
        self.configure_baseline()
        self.add()
        with self.session() as owned:
            driver = self.driver_for(owned)
            original = ap.quarantine_copy
            def changed(*args, **kwargs):
                self.save.write_bytes(b"synthetic outside interference")
                return original(*args, **kwargs)
            with mock.patch.object(ap, "quarantine_copy", side_effect=changed):
                self.stopped("AUTOPILOT_SAFETY_FACT", driver.run)
            doc = self.inspect_journal()
            self.assertEqual(doc["outcomes"][-1]["classification"]["reason"], "FACT:formal_save_changed")
            self.assertEqual([r["status"] for r in doc["protections"][-2:]], ["CHANGED", "CHANGED"])
            self.assertFalse((self.run / "q").exists())

    def test_boundary_stop_logs_completion_without_product_dispatch(self):
        self.configure_baseline()
        with self.session() as owned:
            driver = self.driver_for(owned)
            # Admission succeeds; STOP arrives on the first stage begin check.
            admit = owned.admit
            def stopped(value):
                admit(value)
                (self.run / "STOP").write_bytes(b"")
            with mock.patch.object(owned, "admit", side_effect=stopped):
                self.stopped("STOPPED", driver.run)
            doc = self.inspect_journal()
            self.assertEqual((doc["stage"], doc["terminal"]), ("guard", "STOPPED"))
            self.assertEqual((doc["protections"][-1]["status"], doc["protections"][-1]["when"]), ("PASS", "completion"))
            self.assertEqual(self.dispatches, [])
        self.assertFalse(owned.run_lease.path.exists())

    def test_completion_save_drift_cannot_admit_audit_success(self):
        self.configure_baseline()
        self.add()
        with self.session() as owned:
            def main(argv):
                try:
                    return modops.main(argv)
                finally:
                    if "audit-new-trial" in argv:
                        self.save.write_bytes(b"synthetic interference at completion")
            driver = self.driver_for(owned, main=main)
            self.stopped("AUTOPILOT_SAFETY_FACT", driver.run)
            doc = self.inspect_journal()
            self.assertEqual(doc["terminal"], "HARD_STOP")
            self.assertEqual(doc["protections"][-1]["status"], "CHANGED")
            self.assertEqual(doc["outcomes"][-1]["classification"]["reason"], "FACT:formal_save_changed")

    def test_protection_history_cannot_be_rewritten(self):
        with self.session() as owned:
            self.observe_hardware(owned)
            original = (self.run / "run.json").read_bytes()
            self.journal.state["protections"][0]["when"] = "completion"
            self.stopped("AUTOPILOT_RUN_CHANGED", self.journal.checkpoint)
            self.assertEqual((self.run / "run.json").read_bytes(), original)
        # New run is not opened: this test intentionally preserves the poisoned state.

    def test_inspection_rejects_rehashed_protection_binding_drift(self):
        with self.session() as owned:
            doc = self.observe_hardware(owned)
            for change in (lambda d: d["protections"][0].update(baseline_sha256="0" * 64, status="PASS"),
                           lambda d: d["protections"][0].update(intent=999),
                           lambda d: d["run_owner"].update(identity=[True, 1])):
                value = copy.deepcopy(doc)
                change(value)
                value["self_sha256"] = ap.digest(ap.canonical({k: v for k, v in value.items() if k != "self_sha256"}))
                (self.run / "run.json").write_bytes(ap.canonical(value))
                with self.assertRaises(ap.Stop):
                    self.inspect_journal()
            (self.run / "run.json").write_bytes(ap.canonical(doc))

    def test_interrupt_retains_claims_original_install_intent_and_restores_backend(self):
        self.add()
        owned = self.session()
        lock, unlock = modops.ni_lock, modops.ni_unlock
        with self.assertRaises(KeyboardInterrupt):
            with owned:
                driver = self.driver_for(owned)
                with mock.patch.object(modops, "ni_stage", side_effect=KeyboardInterrupt()), mock.patch.object(modops, "ni_after_failure"):
                    driver.run()
        self.assertEqual((modops.ni_lock, modops.ni_unlock), (lock, unlock))
        doc = self.inspect_journal()
        self.assertEqual(doc["active"]["stage"], "install")
        self.assertIsNone(doc["terminal"])
        self.assertTrue(any(r["path"].endswith("/manifest.json") for r in doc["active"]["inputs"]))
        self.assertTrue(owned.run_lease.path.exists())
        self.assertTrue(owned.lease.path.exists())
        self.stopped("AUTOPILOT_RUN_NOT_EMPTY", self.session)
        # Do not steal or clean these claims: TemporaryDirectory owns the synthetic fixture.

    def test_stop_already_present_after_bootstrap_seals_without_hardware(self):
        with self.session() as owned:
            driver = self.driver_for(owned)
            (self.run / "STOP").write_bytes(b"")
            self.stopped("STOPPED", driver.run)
            self.assertEqual(self.inspect_journal()["terminal"], "STOPPED")
            self.assertEqual(self.dispatches, [])

    def test_changed_policy_at_boundary_prevents_hardware_and_is_durable(self):
        with self.session() as owned:
            driver = self.driver_for(owned)
            path = self.root / "policy.json"
            path.write_bytes(path.read_bytes() + b" ")
            self.stopped("AUTOPILOT_INPUTS_CHANGED", driver.run)
            doc = self.inspect_journal()
            self.assertEqual((doc["stage"], doc["terminal"]), ("guard", "HARD_STOP"))
            self.assertEqual(self.dispatches, [])

    def test_missing_tool_after_bootstrap_never_bootstraps_or_dispatches(self):
        with self.session() as owned:
            driver = self.driver_for(owned)
            with mock.patch.object(modops, "_seven_zip_managed_valid", return_value=None):
                self.stopped("TOOL_MISSING", driver.run)
            self.assertEqual(self.inspect_journal()["terminal"], "TOOL_MISSING")
            self.assertEqual(self.dispatches, [])
            modops._seven_zip_download.assert_not_called()

    def test_actual_trial_scope_is_listed_before_backend_borrows_lock(self):
        self.add()
        with self.session() as owned:
            driver = self.driver_for(owned)
            original = modops.ni_transaction
            seen = []
            def transaction(ctx, args, lim):
                doc = self.inspect_journal()
                prefix = doc["active"]["prefix"]
                scope = json.loads(self.store.read(prefix + "/target-scope.json"))
                self.assertEqual(scope["trial"]["root"], str(ctx.root))
                self.assertEqual(scope["trial"]["profile"], ctx.profile)
                self.assertEqual(scope["trial"]["folders"], ctx.folders)
                self.assertEqual(owned.lease.path.read_bytes(), owned.lease.raw)
                self.assertEqual(modops.ni_file_id(owned.lease.path), owned.lease.identity)
                seen.append(ctx.install_id)
                return original(ctx, args, lim)
            with mock.patch.object(modops, "ni_transaction", side_effect=transaction):
                driver.run()
            self.assertEqual(seen, [owned.lease.bound["install_id"]])

    def test_postterminal_protection_is_not_an_ad_hoc_finalization(self):
        with self.session() as owned:
            driver = self.driver_for(owned)
            self.stopped("NOTHING_ELIGIBLE", driver.run)
            before = tree(self.run)
            self.stopped("AUTOPILOT_INTENT_AMBIGUOUS", owned.completion)
            self.stopped("AUTOPILOT_FINAL", driver.run)
            self.assertEqual(tree(self.run), before)

    def test_owned_outcome_must_keep_namespace_code_and_digest(self):
        self.add()
        with self.session() as owned:
            self.driver_for(owned).run()
            doc = self.observe(owned)
            index = next(i for i, row in enumerate(doc["outcomes"]) if row["stage"] == "ownership")
            for mutate in (lambda d: d["outcomes"][index].update(evidence=None),
                           lambda d: d["outcomes"][index].update(report_sha256="0" * 64),
                           lambda d: d["outcomes"][index].update(code="PREFLIGHT_COMPLETE")):
                value = copy.deepcopy(doc)
                mutate(value)
                value["self_sha256"] = ap.digest(ap.canonical({k: v for k, v in value.items() if k != "self_sha256"}))
                self.stopped("AUTOPILOT_RUN_INVALID", lambda: ap.RunJournal._validate(value, self.policy["caps"]))

    def test_failed_release_is_not_suppressed_by_a_provisional_audit_success(self):
        self.add()
        owned = self.session()
        with self.assertRaises(ap.Stop) as caught:
            with owned:
                self.assertEqual(self.driver_for(owned).run()["terminal"], "TRIAL_INSTALLED_AUDITED")
                owned.lease.path.write_bytes(b"foreign lock after audit")
        self.assertEqual(caught.exception.code, "AUTOPILOT_OWNERSHIP_LOST")
        self.assertTrue(owned.run_lease.path.exists())
        self.assertEqual(owned.lease.path.read_bytes(), b"foreign lock after audit")
        self.assertFalse(owned.closed)
        self.assertFalse((self.run / "report.json").exists())


class RunClosureTests(ProtectionFixture):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(pipeline.autonomy, "load_consent", return_value={"consent_sha256": "c" * 64})
        self.consent = patch.start()
        self.addCleanup(patch.stop)

    def session(self):
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        return ap.OwnedSession(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170", durable_close=True)

    observe = OwnedSessionTests.observe
    driver_for = OwnedSessionTests.driver_for

    def inspect_close(self, owned):
        return ap.RunClosure.inspect(self.run, owned.p.snapshot, owned.p.policy, owned.p.inputs)

    def claim_target(self, owned, claim=True):
        """Prepare real synthetic seal evidence without changing protected downloads; claim=False stops before the ownership stage."""
        from types import SimpleNamespace
        self.observe(owned)
        seed = Path(tempfile.mkdtemp(prefix="closure-seal-inputs-", dir=self.root))
        paths = {key: seed / (name + ".json") for key, name in
                 (("plan", "plan"), ("candidates", "catalogue"), ("request", "request"),
                  ("hardware", "hardware"), ("facts", "facts"))}
        paths["sources"] = seed / "sources"
        paths["sources"].mkdir()
        with mock.patch.object(pipeline, "POLICY_BYTES", ap.canonical(self.policy)):
            source, request = pipeline.capture(), pipeline.request()
            request["exact_selection"] = [source["intake"]["id"]]
            values = pipeline.bundle(req=request, captures=[source])
        fixture = SimpleNamespace(catalogue=paths["candidates"], req=paths["request"],
                                  hw=paths["hardware"], facts=paths["facts"], sources=paths["sources"])
        pipeline.PlannerCommandTests.write_inputs(fixture, *values)
        def project(prefix):
            owned.j.artifacts.put("hardware.json", paths["hardware"].read_bytes(), "hardware")
            context = self.seal_fixture.automated_context(paths)
            self.seal_fixture.create(paths, target=self.mo2, trial=owned.j.state["inputs"]["trial"],
                                     context=context, artifacts=owned.j.artifacts, policy=self.policy)
            rel = prefix + "/projection.json"
            owned.j.artifacts.json(rel, {"plan": self.seal_fixture.plan_rel,
                "seal_sha256": self.seal_fixture.sha256, "binding": self.seal_fixture.current.binding_rel}, "projection")
            return rel
        owned.j.perform("projection", project, completion_check=owned.completion, input_check=owned.input_completion)
        if claim:
            owned.acquire_target()

    def test_a_v1_claim_after_a_real_projection_is_refused_by_the_second_outcome_rule(self):
        # R2-T1: with a real projection outcome at sequence 2 the claim at sequence 3 is contiguous and journal-valid,
        # so only the "v1 iff second outcome" rule of the inspection refuses it, with its own code.
        self.configure_baseline(bom=True)
        self.add()
        with self.session() as owned:
            RunClosureTests.claim_target(self, owned, claim=False)
            doc = json.loads((self.run / "run.json").read_bytes())
            stages = [r["stage"] for r in doc["outcomes"]]
            self.assertIn("projection", stages)
            sequence = len(stages) + 1
            original = (self.run / "run.json").read_bytes()
            try:
                OwnedSessionTests.historical_run(self, owned, sequence=sequence)
                ap.RunJournal._validate(json.loads((self.run / "run.json").read_bytes()), dict.fromkeys(ap.COUNTERS, 1 << 62))
                self.stopped("AUTOPILOT_INPUTS_CHANGED", self.inspect_journal)
            finally:
                (self.run / "run.json").write_bytes(original)
            (self.run / "STOP").write_bytes(b"")  # end the session through the ordinary STOP path
            self.stopped("STOPPED", lambda: owned.j.perform("install", lambda prefix: self.fail("STOP must prevent installer dispatch"),
                         completion_check=owned.completion, input_check=owned.input_completion))

    def test_a_v1_ownership_claim_cannot_be_recorded_as_a_current_outcome(self):
        # S6a repair S1: a seal-less historical claim passes the v1 reader but never the current ownership outcome check.
        self.configure_baseline(bom=True)
        self.add()
        with self.session() as owned:
            RunClosureTests.claim_target(self, owned, claim=False)
            seal = self.seal_fixture.current
            def claim_v1(prefix):
                owned.before_mutation()
                owned.lease.acquire()
                rel = prefix + "/ownership.json"
                owned.j.artifacts.json(rel, {"schema": ap.OwnedSession.SCHEMA_V1, "preflight": owned.preflight_rel,
                    "run_owner": owned.run_lease.binding(), "target_containers": owned.target_containers(),
                    "target_lock": {"path": str(owned.lease.path), "sha256": ap.digest(owned.lease.raw), "bytes": len(owned.lease.raw),
                                    "identity": owned.lease.identity}}, "ownership")
                return rel
            self.stopped("AUTOPILOT_INPUTS_CHANGED", lambda: owned.j.perform("ownership", claim_v1, inputs=[owned.preflight_rel, seal.binding_rel],
                         completion_check=owned.completion, input_check=owned.input_completion))

    def stopped_run(self, owned):
        if owned.ownership_rel is None:
            RunClosureTests.claim_target(self, owned)
        (self.run / "STOP").write_bytes(b"")
        self.stopped("STOPPED", lambda: owned.j.perform("install",
            lambda prefix: self.fail("STOP must prevent installer dispatch"),
            completion_check=owned.completion, input_check=owned.input_completion))

    def closure(self):
        return json.loads((self.run / ap.RunClosure.NAME).read_bytes())

    def rewrite_closure(self, doc):
        doc["self_sha256"] = ap.digest(ap.canonical({k: v for k, v in doc.items() if k != "self_sha256"}))
        (self.run / ap.RunClosure.NAME).write_bytes(ap.canonical(doc))

    def test_r7_bundle_stop_inside_verify_is_not_a_sticky_safety_failure(self):
        self.add()
        with self.session() as owned:
            original, hit = owned.p._formal_verify, []
            def verify(*, final):
                if not final and not hit:
                    hit.append(True)
                    (self.run / "STOP").write_bytes(b"")
                return original(final=final)
            with mock.patch.object(owned.p, "_formal_verify", side_effect=verify):
                exc = self.stopped("STOPPED", self.driver_for(owned).run)
            self.assertEqual((exc.terminal, exc.exit_code), ("STOPPED", 3))
            self.assertTrue(hit)
            self.assertEqual(owned.j.state["terminal"], "STOPPED")
            self.assertEqual(owned.p.formal.last["status"], "NOT_CONFIGURED")
        self.assertEqual((owned.result["terminal"], owned.result["exit"], owned.result["finalized"]), ("STOPPED", 3, True))
        self.assertEqual(owned.result["formal_saves"]["status"], "NOT_CONFIGURED")
        self.assertFalse((self.run / ap.RunOwnership.NAME).exists())
        self.assertFalse(owned.lease.path.exists())

    def test_full_entry_finalizes_only_after_atomic_release_without_postrelease_write(self):
        self.configure_baseline(bom=True)
        self.add()
        owned = self.session()
        with owned:
            result = self.driver_for(owned).run()
            self.assertEqual(result["terminal"], "TRIAL_INSTALLED_AUDITED")
            original_run = (self.run / "run.json").read_bytes()
            self.assertEqual(self.inspect_close(owned)["phase"], "NOT_STARTED")
            replace, rename = ap.os.replace, ap.os.rename
            events = []
            def replace_checked(src, dst):
                owned.run_lease.verify()
                events.append(("write", Path(dst).name))
                return replace(src, dst)
            def release_checked(src, dst):
                owned.run_lease.verify()
                closure = self.closure()
                self.assertEqual(closure["events"][-1]["phase"], "RUN_RELEASE_INTENT")
                self.assertFalse(owned.lease.path.exists())
                self.assertFalse(self.inspect_close(owned)["finalized"])
                events.append(("release", Path(dst).name))
                return rename(src, dst)
            with mock.patch.object(ap.os, "replace", side_effect=replace_checked), mock.patch.object(ap.os, "rename", side_effect=release_checked):
                owned.close()
        self.assertEqual(events[-1], ("release", ap.RunClosure.RELEASE))
        self.assertEqual([e[0] for e in events], ["write"] * 4 + ["release"])
        self.assertEqual((self.run / "run.json").read_bytes(), original_run)
        self.assertEqual(self.inspect_close(owned), owned.result)
        self.assertTrue(owned.result["finalized"])
        self.assertEqual((owned.result["terminal"], owned.result["exit"], owned.result["runtime"]), ("TRIAL_INSTALLED_AUDITED", 0, "NOT_RUN"))
        proof = self.run / ap.RunClosure.RELEASE
        self.assertEqual(proof.read_bytes(), owned.run_lease.raw)
        self.assertEqual(modops.ni_file_id(proof), owned.run_lease.identity)
        self.assertFalse(owned.run_lease.path.exists())
        self.assertEqual(owned.result["formal_saves"]["status"], "PASS")
        self.assertFalse((self.run / "report.json").exists())

    def test_wrapper_returns_finalized_no_candidates_refusal_and_bundle_status(self):
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        result = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170",
                                  query_once=self.durable_wire, wait=self.wait)
        self.assertTrue(result["finalized"])
        self.assertEqual((result["terminal"], result["exit"]), ("NOTHING_ELIGIBLE", 3))
        self.assertEqual(result["formal_saves"], {"status": "NOT_CONFIGURED", "baseline_sha256": None, "files": 0})
        self.assertEqual(pipeline.autonomy.status.call_count, 1)

    def test_real_fresh_wrapper_returns_audited_only_after_verified_closure(self):
        from test_modops_autonomy_supply import runner
        self.add()
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        before = tree(self.downloads), tree(self.game_data), tree(self.mo2 / "profiles/Existing")
        snapshot = pipeline.autonomy.status.side_effect
        stages = []
        def observed_snapshot():
            path = self.run / "run.json"
            stages.append(json.loads(path.read_bytes())["active"]["stage"] if path.exists() else "preflight")
            return snapshot()
        with mock.patch.object(pipeline.autonomy, "status", side_effect=observed_snapshot):
            result = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170",
                                      query_once=self.durable_wire, wait=self.wait, runner=runner())
        self.assertEqual((result["finalized"], result["terminal"], result["exit"]), (True, "TRIAL_INSTALLED_AUDITED", 0), result)
        self.assertEqual((tree(self.downloads), tree(self.game_data), tree(self.mo2 / "profiles/Existing")), before)
        # Preflight and selection take the coordinator snapshot; since S6a every plan-bound command and stage re-derives its automated
        # plan context from a FRESH authorization snapshot (projection x3, acquire x5, install x6, audit x2) and nothing else reads it.
        self.assertEqual(stages, ["preflight", "selection", "projection", "projection", "projection",
                                  "acquire", "acquire", "acquire", "acquire", "acquire",
                                  "install", "install", "install", "install", "install", "install", "audit", "audit"])
        self.assertFalse((self.run / ap.RunOwnership.NAME).exists())
        self.assertTrue((self.run / ap.RunClosure.RELEASE).exists())
        self.assertFalse((self.mo2 / "modops/new-installs" / modops.NI_LOCK).exists())

    def assert_r7_durable_failure(self, result, stage, backend_exit):
        self.assertEqual((result["finalized"], result["terminal"], result["exit"]), (True, "HARD_STOP", 1), result)
        doc = ap.RunJournal.inspect(self.run, pipeline.autonomy.status(), self.policy, self.inputs)
        row = doc["outcomes"][-1]
        self.assertIsNone(doc["active"])
        self.assertEqual((doc["terminal"], row["stage"], row["exit"]), ("HARD_STOP", stage, 1))
        self.assertNotEqual(row["classification"]["kind"], "PASS")
        self.assertEqual(row["code"], "AUTOPILOT_OUTCOME_UNLISTED")
        commands = [r for r in doc["files"] if r["stage"] == stage and r["path"].endswith("/command.json")]
        self.assertEqual(len(commands), 1)
        self.assertEqual(json.loads((self.run / commands[0]["path"]).read_bytes())["exit"], backend_exit)
        self.assertFalse((self.run / ap.RunOwnership.NAME).exists())
        self.assertTrue((self.run / ap.RunClosure.RELEASE).is_file())
        self.assertFalse((self.mo2 / "modops/new-installs" / modops.NI_LOCK).exists())
        report = json.loads((self.run / "report.json").read_bytes())
        self.assertEqual((report["result"]["terminal"], report["result"]["exit"]), ("HARD_STOP", 1))
        self.assertIn("HARD_STOP", (self.run / "REPORT.md").read_text(encoding="utf-8"))

    def test_r7_plan_blocked_exit_three_is_durable_hard_stop(self):
        self.add()
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        def blocked(argv):
            if "plan-new-modlist" not in argv:
                return modops.main(argv)
            report = modops.StageReport("plan-new-modlist")
            report.human("BUDGET_EXCEEDS_HARDWARE", "synthetic BLOCKED plan")
            output = Path(argv[argv.index("--out") + 1])
            output.write_bytes(raw({"schema": modops.NEW_PLAN_LEGACY_SCHEMA, "status": "BLOCKED",
                                    "blocked": [{"code": "BUDGET_EXCEEDS_HARDWARE"}]}))
            report.outputs[str(output)] = ap.digest(output.read_bytes())
            Path(argv[argv.index("--report") + 1]).write_bytes(raw(report.to_json()))
            return 3
        # The legacy command remains read-only; it is never the owned driver's authorization path.
        with ap.OwnedSession(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170",
                             durable_close=True, reporting=True) as owned:
            self.claim_target(owned)
            owned.j.artifacts.current_seal.require_current_seal("projection")
            def advisory(prefix):
                return ap.planning_command(owned.j.artifacts, "plan", [], prefix, prefix + "/plan.json", main=blocked)
            self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: owned.j.perform("plan", advisory,
                completion_check=owned.completion, input_check=owned.input_completion))
        self.assert_r7_durable_failure(owned.result, "plan", 3)

    def test_r7_nonlocal_acquire_exit_zero_is_durable_hard_stop(self):
        from test_modops_autonomy_supply import runner
        self.add()
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        acquired = modops._Acquirer.acquired
        def wrong(run, base, item, found, origin):
            return dict(acquired(run, base, item, found, origin), origin="nexus")
        with mock.patch.object(modops._Acquirer, "acquired", wrong):
            result = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170",
                                      query_once=self.durable_wire, wait=self.wait, runner=runner())
        self.assert_r7_durable_failure(result, "acquire", 0)

    def r8_classified_failure(self, interference):
        from test_modops_autonomy_supply import runner
        self.add()
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        acquired, outcome = modops._Acquirer.acquired, ap.autopilot_outcome
        classified = []
        def wrong(run, base, item, found, origin):
            return dict(acquired(run, base, item, found, origin), origin="nexus")
        def finishing(artifacts, result, **kwargs):
            try:
                return outcome(artifacts, result, **kwargs)
            except ap.Stop as exc:
                if json.loads(artifacts.read(result))["stage"] == "acquire":
                    classified.append((exc.code, exc.terminal, exc.exit_code))
                    if interference == "stop":
                        (self.run / "STOP").write_bytes(b"synthetic after classification")
                    else:
                        self.process.return_value.stdout = '"ModOrganizer.exe","4567","Console","1","100 K"\n'
                raise
        with mock.patch.object(modops._Acquirer, "acquired", wrong), \
                mock.patch.object(ap, "autopilot_outcome", side_effect=finishing):
            result = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170",
                                      query_once=self.durable_wire, wait=self.wait, runner=runner())
        self.assertEqual(classified, [("AUTOPILOT_OUTCOME_UNLISTED", "HARD_STOP", 1)])
        self.assert_r7_durable_failure(result, "acquire", 0)
        run = json.loads((self.run / "run.json").read_bytes())
        records = [r for r in run["files"] if r["stage"] == "acquire" and r["path"].endswith("/outcome.json")]
        self.assertEqual(len(records), 1)
        self.assertEqual(json.loads((self.run / records[0]["path"]).read_bytes())["terminal"], "HARD_STOP")
        report = json.loads((self.run / "report.json").read_bytes())
        self.assertNotEqual(report["next_action"], ap.TerminalReport.NEW_RUN)

    def test_r8_classified_failure_survives_finish_stop(self):
        self.r8_classified_failure("stop")

    def test_r8_classified_failure_survives_finish_owner_activity(self):
        self.r8_classified_failure("owner")

    def r7_rollback_run(self, interference):
        from test_modops_autonomy_supply import runner
        self.add()
        self.configure_baseline()
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        outcome = ap.autopilot_outcome
        def finishing(artifacts, result, **kwargs):
            desc = json.loads(artifacts.read(result))
            if interference == "finish-stop" and desc["stage"] == "install":
                (self.run / "STOP").write_bytes(b"synthetic finish STOP")
            return outcome(artifacts, result, **kwargs)
        def failed_rollback(*args, **kwargs):
            if interference == "stop":
                (self.run / "STOP").write_bytes(b"synthetic rollback STOP")
            elif interference == "owner":
                self.process.return_value.stdout = '"ModOrganizer.exe","4567","Console","1","100 K"\n'
            elif interference == "formal":
                self.save.write_bytes(b"synthetic changed save during rollback")
            return [], ["synthetic protection failure"]
        check = ap.RunJournal.check
        def expired(journal):
            if (interference == "deadline" and journal.state["active"] is not None
                    and journal.state["active"]["stage"] == "install" and rollback.called):
                journal._deadline = 0
            return check(journal)
        with mock.patch.object(modops, "ni_stage", side_effect=modops.ModopsError("INSTALL_VERIFY_FAILED", "synthetic")), \
                mock.patch.object(modops, "ni_take_back", side_effect=failed_rollback) as rollback, \
                mock.patch.object(ap, "autopilot_outcome", side_effect=finishing), \
                mock.patch.object(ap.RunJournal, "check", expired):
            result = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170",
                                      query_once=self.durable_wire, wait=self.wait, runner=runner())
        rollback.assert_called_once()
        self.assertEqual((result["finalized"], result["terminal"], result["exit"]), (True, "ROLLBACK_FAILED", 5), result)
        self.assertFalse(result.get("next_action"))
        doc = ap.RunJournal.inspect(self.run, pipeline.autonomy.status(), self.policy, self.inputs)
        row = doc["outcomes"][-1]
        self.assertEqual((doc["terminal"], row["stage"], row["terminal"], row["exit"]),
                         ("ROLLBACK_FAILED", "install", "ROLLBACK_FAILED", 5))
        self.assertIsNone(doc["active"])
        self.assertNotIn("audit", [r["stage"] for r in doc["outcomes"]])
        for name in ("command", "report", "outcome"):
            records = [r for r in doc["files"] if r["stage"] == "install" and r["path"].endswith("/" + name + ".json")]
            self.assertEqual(len(records), 1, name)
            value = json.loads((self.run / records[0]["path"]).read_bytes())
            self.assertEqual(value["status"] if name == "report" else value["exit"], "ROLLBACK_FAILED" if name == "report" else 5)
        report = json.loads((self.run / "report.json").read_bytes())
        self.assertEqual((report["result"]["terminal"], report["result"]["exit"]), ("ROLLBACK_FAILED", 5))
        self.assertEqual(report["next_action"], "No runtime QA or acceptance is implied.")
        self.assertIn("ROLLBACK_FAILED", (self.run / "REPORT.md").read_text(encoding="utf-8"))
        self.assertFalse((self.run / ap.RunOwnership.NAME).exists())
        self.assertTrue((self.run / ap.RunClosure.RELEASE).is_file())
        self.assertFalse((self.mo2 / "modops/new-installs" / modops.NI_LOCK).exists())
        if interference == "formal":
            self.assertEqual(result["formal_saves"]["status"], "CHANGED")
            for value in (row, result, report["result"]):
                self.assertEqual(value["code"], "AUTOPILOT_SAFETY_FACT")
                self.assertEqual(value["classification"]["reason"], "FACT:formal_save_changed")

    def test_r7_install_rollback_failure_survives_stop_after_dispatch(self):
        self.r7_rollback_run("stop")

    def test_r7_install_rollback_failure_survives_owner_activity_after_dispatch(self):
        self.r7_rollback_run("owner")

    def test_r7_install_rollback_failure_survives_completion_formal_change(self):
        self.r7_rollback_run("formal")

    def test_r7_install_rollback_failure_survives_outcome_write_stop(self):
        self.r7_rollback_run("finish-stop")

    def test_r7_install_rollback_failure_survives_post_dispatch_deadline(self):
        self.r7_rollback_run("deadline")

    def r8_rollback_run(self, interference):
        from test_modops_autonomy_supply import runner
        self.add()
        self.configure_baseline()
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        command, put = ap._command, ap.Artifacts.put
        stores, refused, charges, removed = [], [], [], []
        def dispatch(artifacts, stage, *args, **kwargs):
            if stage == "install":
                stores.append(artifacts)
            return command(artifacts, stage, *args, **kwargs)
        def failed_rollback(*args, **kwargs):
            if interference == "disk":
                a = stores[0]
                a.charge(a.caps["disk_bytes"] - a.counters["disk_bytes"] - 64)
                charges.append(a.counters["disk_bytes"])
            elif interference == "ini":
                with (self.mo2 / "ModOrganizer.ini").open("ab") as stream:
                    stream.write(b"\n[Geometry]\nsynthetic=changed\n")
            elif interference == "formal":
                self.save.write_bytes(b"synthetic R8 changed save")
            return [], ["synthetic rollback protection failure"]
        def binding(store, rel, body, stage):
            if stage == "install" and rel.endswith("/" + ("outcome" if interference == "missing-report" else interference) + ".json"):
                refused.append(rel)
                if interference == "command":
                    raise PermissionError("synthetic binding denied")
                raise ap.Stop("AUTOPILOT_FILE_CHANGED" if interference == "report" else "CAP_REACHED",
                              "HARD_STOP" if interference == "report" else "CAP_REACHED",
                              1 if interference == "report" else 3)
            return put(store, rel, body, stage)
        def backend(argv):
            try:
                return modops.main(argv)
            except SystemExit as exc:
                if interference == "missing-report" and "install-new-modlist" in argv:
                    self.assertEqual(exc.code, 5)
                    Path(argv[argv.index("--report") + 1]).unlink()
                    removed.append(True)
                raise
        with mock.patch.object(ap, "_command", side_effect=dispatch), \
                mock.patch.object(ap.Artifacts, "put", binding), \
                mock.patch.object(modops, "ni_stage", side_effect=modops.ModopsError("INSTALL_VERIFY_FAILED", "synthetic")), \
                mock.patch.object(modops, "ni_take_back", side_effect=failed_rollback) as rollback:
            result = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170",
                                      query_once=self.durable_wire, wait=self.wait, runner=runner(), main=backend)
        rollback.assert_called_once()
        if interference == "missing-report":
            self.assertEqual(removed, [True])
        self.assertEqual((result["finalized"], result["terminal"], result["exit"]), (True, "ROLLBACK_FAILED", 5), result)
        run = ap.RunJournal.inspect(self.run, pipeline.autonomy.status(), self.policy, self.inputs)
        row = run["outcomes"][-1]
        report = json.loads((self.run / "report.json").read_bytes())
        for value in (row, result, report["result"], self.closure()["events"][-1]["result"]):
            self.assertEqual((value["terminal"], value["exit"]), ("ROLLBACK_FAILED", 5))
            if interference in ("formal", "report"):
                self.assertEqual(value["code"], "AUTOPILOT_SAFETY_FACT")
                self.assertEqual(value["classification"]["reason"],
                                 "FACT:formal_save_changed" if interference == "formal" else "FACT:protection_failed")
        self.assertNotIn("audit", [r["stage"] for r in run["outcomes"]])
        self.assertIn("ROLLBACK_FAILED", (self.run / "REPORT.md").read_text(encoding="utf-8"))
        self.assertFalse((self.run / ap.RunOwnership.NAME).exists())
        self.assertFalse((self.mo2 / "modops/new-installs" / modops.NI_LOCK).exists())
        self.assertTrue((self.run / ap.RunClosure.RELEASE).is_file())
        if interference == "disk":
            self.assertEqual(len(charges), 1)
            self.assertEqual(run["counters"]["disk_bytes"], charges[0])
            for name in ("report", "command", "outcome"):
                self.assertEqual(len([r for r in run["files"] if r["stage"] == "install"
                                      and r["path"].endswith("/" + name + ".json")]), 1)
        if interference in ("report", "command", "outcome", "missing-report"):
            self.assertEqual(len(refused), 1)
            self.assertFalse((self.run / refused[0]).exists())
            self.assertNotIn(refused[0], [r["path"] for r in run["files"]])

    def test_r8_exit_five_binding_has_reserved_disk_headroom(self):
        self.r8_rollback_run("disk")

    def test_r8_exit_five_survives_inactive_ini_change(self):
        self.r8_rollback_run("ini")

    def test_r8_exit_five_keeps_formal_save_fact(self):
        self.r8_rollback_run("formal")

    def test_r8_exit_five_keeps_binding_safety_fact(self):
        self.r8_rollback_run("report")

    def test_r8_exit_five_survives_binding_exception(self):
        self.r8_rollback_run("command")

    def test_r8_exit_five_survives_outcome_write_refusal(self):
        self.r8_rollback_run("outcome")

    def test_r8_exit_five_stays_observed_when_report_missing_and_failure_write_refuses(self):
        self.r8_rollback_run("missing-report")

    def r8_durable_cap(self, bound):
        from test_modops_autonomy_supply import runner
        self.add()
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        scan, command, now, run_downloads = ap.TargetObservation.scan, ap._command, ap.time.monotonic, ap.run_downloads
        scans, dispatched, results, clock = [], [], [], [None]
        limit = 2 if bound == "target_entries" else self.policy["caps"][bound]
        def scanning(*args, **kwargs):
            scans.append(True)
            if bound == "target_entries" and len(scans) == 2:
                with mock.patch.object(ap.TargetObservation, "MAX_ENTRIES", limit):
                    return scan(*args, **kwargs)
            return scan(*args, **kwargs)
        def dispatch(artifacts, stage, *args, **kwargs):
            if stage == "install":
                if bound == "disk_bytes":
                    artifacts.charge(artifacts.caps["disk_bytes"] - artifacts.counters["disk_bytes"])
                elif bound == "stage_wall_seconds":
                    clock[0] = now() + limit + 1
            return command(artifacts, stage, *args, **kwargs)
        def backend(argv):
            dispatched.append(argv)
            return modops.main(argv)
        def run(*args, **kwargs):
            result = run_downloads(*args, **kwargs, query_once=self.durable_wire, wait=self.wait, runner=runner(), main=backend)
            results.append(result)
            return result
        output = io.StringIO()
        args = mock.Mock(run=self.run, downloads=self.downloads, target_mo2=self.mo2,
                         trial="Synthetic", runtime="1.6.1170", report=None)
        with mock.patch.object(ap.TargetObservation, "scan", side_effect=scanning), \
                mock.patch.object(ap, "_command", side_effect=dispatch), \
                mock.patch.object(ap.time, "monotonic", side_effect=lambda: now() if clock[0] is None else clock[0]), \
                mock.patch.object(ap, "run_downloads", side_effect=run), contextlib.redirect_stdout(output):
            self.assertEqual(modops.cmd_autopilot(args), 3)
        result = results[0]
        self.assertEqual((result["finalized"], result["terminal"]), (True, "CAP_REACHED"), result)
        journal = ap.RunJournal.inspect(self.run, pipeline.autonomy.status(), self.policy, self.inputs)
        report = json.loads((self.run / "report.json").read_bytes())
        expected = {"bound": bound, "limit": limit}
        for value in (result, journal["outcomes"][-1], report["result"], *(e["result"] for e in self.closure()["events"])):
            self.assertEqual(value.get("details"), expected)
        for text in (output.getvalue(), (self.run / "REPORT.md").read_text(encoding="utf-8")):
            self.assertIn(json.dumps(expected, sort_keys=True), text)
        self.assertFalse(any("install-new-modlist" in argv or "audit-new-trial" in argv for argv in dispatched))
        for bad in ({"bound": str(self.root), "limit": limit}, {"bound": bound, "limit": True},
                    {"bound": bound, "limit": limit, "path": str(self.root)}):
            invalid = copy.deepcopy(journal)
            invalid["outcomes"][-1]["details"] = bad
            invalid["self_sha256"] = ap.digest(ap.canonical({k: v for k, v in invalid.items() if k != "self_sha256"}))
            self.stopped("AUTOPILOT_RUN_INVALID", lambda: ap.RunJournal._validate(invalid, self.policy["caps"]))

    def test_r8_inrun_entry_cap_details_reach_journal_closure_reports_cli(self):
        self.r8_durable_cap("target_entries")

    def test_r8_inrun_deadline_details_reach_journal_closure_reports_cli(self):
        self.r8_durable_cap("stage_wall_seconds")

    def test_r8_inrun_disk_cap_details_reach_journal_closure_reports_cli(self):
        self.r8_durable_cap("disk_bytes")

    def s6b_final_run(self, wrap_command=None, selected=None, limited=False, defer_mid_loop=False, omit_ledger=False, child_exclusions=0):
        """One full owned run through cmd_autopilot with a seam; returns its final result."""
        from test_modops_autonomy_supply import runner
        self.add()
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        results, run_downloads, command = [], ap.run_downloads, ap._command
        tool_module = ap.toolchain_module()
        real_selected = tool_module.selected_command

        def run(*args, **kwargs):
            result = run_downloads(*args, **kwargs, query_once=self.durable_wire, wait=self.wait, runner=runner(), main=modops.main)
            results.append(result)
            return result

        def dispatch(artifacts, stage, *args, **kwargs):
            supply = modops.toolkit_sibling("autonomy_supply")
            before = supply.AcqLedger.load(artifacts.root / ap.LEDGER_REL) if stage == "acquire" else None
            out = command(artifacts, stage, *args, **kwargs)
            if wrap_command is not None and stage == "acquire":
                wrap_command(artifacts, before)
            return out

        def rate_limited(acquirer, item):  # the child meets a provider rate limit: its ledger records the stop and an attempt
            modops.acq_ledger().charge(attempts=1, exclusions=child_exclusions)
            modops.acq_ledger().stop_global({"provider": "api.example.invalid", "status": 429, "reset_epoch": 2000, "recorded_epoch": 1000, "headers": {}})
            if defer_mid_loop:
                raise modops.ModopsError("OWNER_ACTIVE", "synthetic mid-loop deferral", "DEFER")
            base = {k: item[k] for k in ("id", "name", "version", "file_name", "sha256", "hash_trust")} | {"route": item["retrieval"]["route"]}
            return base | {"state": "RATE_LIMITED", "status": "DEFER", "code": "ACQUIRE_RATE_LIMITED", "detail": "synthetic provider rate limit"}

        def selected_command(api, root, action, ledger=None):
            if selected is not None and action == "provision":
                raise tool_module.ToolchainError(selected, "synthetic transfer stop")
            return real_selected(api, root, action, ledger)
        real_acquire = modops.cmd_acquire_new_modlist
        def acquire_command(args):
            try:
                return real_acquire(args)
            finally:
                if omit_ledger:
                    modops.report().sections.pop("acquisition_evidence", None)
        args = mock.Mock(run=self.run, downloads=self.downloads, target_mo2=self.mo2, trial="Synthetic", runtime="1.6.1170", report=None)
        item_patch = mock.patch.object(modops._Acquirer, "item", rate_limited) if limited else contextlib.nullcontext()
        with mock.patch.object(ap, "_command", side_effect=dispatch), mock.patch.object(tool_module, "selected_command", selected_command), item_patch, \
                mock.patch.object(ap, "run_downloads", side_effect=run), mock.patch.object(modops, "cmd_acquire_new_modlist", acquire_command), contextlib.redirect_stdout(io.StringIO()):
            modops.cmd_autopilot(args)
        return results[0]

    def test_s6b_child_error_syncs_attempt_and_exclusion_deltas_once(self):
        result = self.s6b_final_run(limited=True, defer_mid_loop=True, child_exclusions=1)
        self.assertTrue(result["finalized"], result)
        self.assertNotEqual(result["exit"], 0)
        ledger = modops.toolkit_sibling("autonomy_supply").AcqLedger.load(self.run / ap.LEDGER_REL)
        journal = ap.RunJournal.inspect(self.run, pipeline.autonomy.status(), self.policy, self.inputs)
        self.assertGreaterEqual(ledger.counters["attempts"], 1)
        self.assertEqual(ledger.counters["exclusions"], 1)
        for key in ("network_requests", "nexus_requests", "network_bytes", "download_bytes", "attempts", "exclusions"):
            self.assertEqual(journal["counters"][key], ledger.counters[key], key)


    def test_s6b_a_ledger_swapped_after_the_child_is_a_hard_stop(self):
        supply = modops.toolkit_sibling("autonomy_supply")

        def swap(artifacts, before):
            path = artifacts.root / ap.LEDGER_REL
            old = supply.AcqLedger.load(path)
            forged = supply.AcqLedger(old.caps, None, series=old.series, carried_from=old.carried_from, sequence=old.sequence + 9)  # zero spend, a higher sequence
            path.write_bytes(ap.canonical(forged.document()) + bytes([10]))
        result = self.s6b_final_run(wrap_command=swap)
        self.assertEqual((result["finalized"], result["terminal"], result["exit"], result["code"]), (True, "HARD_STOP", 1, "AUTOPILOT_SERIES_LEDGER_INVALID"), result)

    def test_s6b_the_childs_stop_and_spend_cannot_vanish_from_the_reloaded_ledger(self):
        """R5 item 3: the child recorded a stop and an attempt; a ledger put back to the pre-child counters, without the stop, with a higher sequence is refused."""
        supply = modops.toolkit_sibling("autonomy_supply")

        def swap(artifacts, before):
            forged = supply.AcqLedger(before.caps, before.counters, series=before.series, carried_from=before.carried_from, sequence=before.sequence + 9, lowered=before.lowered)
            (artifacts.root / ap.LEDGER_REL).write_bytes(ap.canonical(forged.document()) + bytes([10]))
        result = self.s6b_final_run(wrap_command=swap, limited=True)
        self.assertEqual((result["terminal"], result["exit"], result["code"]), ("HARD_STOP", 1, "AUTOPILOT_SERIES_LEDGER_INVALID"), result)

    def test_s6b_a_stop_the_child_recorded_cannot_vanish_even_with_the_childs_counters(self):
        supply = modops.toolkit_sibling("autonomy_supply")

        def swap(artifacts, before):
            ended = supply.AcqLedger.load(artifacts.root / ap.LEDGER_REL)
            self.assertIsNotNone(ended.stop)
            forged = supply.AcqLedger(ended.caps, ended.counters, series=ended.series, carried_from=ended.carried_from, sequence=ended.sequence + 9, lowered=ended.lowered)
            (artifacts.root / ap.LEDGER_REL).write_bytes(ap.canonical(forged.document()) + bytes([10]))  # the child's own counters, the stop dropped
        result = self.s6b_final_run(wrap_command=swap, limited=True)
        self.assertEqual((result["terminal"], result["exit"], result["code"]), ("HARD_STOP", 1, "AUTOPILOT_SERIES_LEDGER_INVALID"), result)

    def test_s6b_defer_mid_loop_cannot_hide_a_swapped_ledger_without_child_evidence(self):
        supply = modops.toolkit_sibling("autonomy_supply")
        def swap(artifacts, before):
            forged = supply.AcqLedger(before.caps, before.counters, series=before.series, carried_from=before.carried_from,
                                      sequence=before.sequence + 9, lowered=before.lowered)
            (artifacts.root / ap.LEDGER_REL).write_bytes(ap.canonical(forged.document()) + b"\n")
        result = self.s6b_final_run(wrap_command=swap, limited=True, defer_mid_loop=True, omit_ledger=True)
        self.assertEqual((result["terminal"], result["exit"], result["code"]), ("HARD_STOP", 1, "AUTOPILOT_SERIES_LEDGER_INVALID"), result)
        self.assertFalse((self.run / supply.EVIDENCE_INDEX_REL).exists())


    def test_s6b_a_provisioning_rate_limit_is_the_rate_limited_terminal(self):
        result = self.s6b_final_run(selected="SELECTED_RATE_LIMITED")
        self.assertEqual((result["finalized"], result["terminal"], result["exit"], result["code"]), (True, "RATE_LIMITED", 4, "RATE_LIMITED"), result)
        self.assertEqual(result["next_action"], ap.TerminalReport.NEW_RUN)
        supply = modops.toolkit_sibling("autonomy_supply")
        ledger = supply.AcqLedger.load(self.run / ap.LEDGER_REL)
        self.assertTrue(ledger.series)
        self.assertFalse((self.run / supply.EVIDENCE_INDEX_REL).exists())

    def test_s6b_a_provisioning_budget_or_ledger_stop_has_its_own_code(self):
        for selected, code in (("SELECTED_BUDGET_EXCEEDED", "ACQUIRE_BUDGET_EXCEEDED"),):
            with self.subTest(selected=selected):
                result = self.s6b_final_run(selected=selected)
                self.assertEqual((result["terminal"], result["exit"], result["code"]), ("HARD_STOP", 1, code), result)
                self.assertNotEqual(result["code"], "SELECTED_HARD_STOP")

    def test_s6b_a_provisioning_ledger_invalid_stop_has_its_own_code(self):
        result = self.s6b_final_run(selected="SELECTED_LEDGER_INVALID")
        self.assertEqual((result["terminal"], result["exit"], result["code"]), ("HARD_STOP", 1, "ACQUIRE_LEDGER_INVALID"), result)

    def test_s6b_an_acquisition_rate_limit_is_the_final_rate_limited_terminal(self):
        """R4 item 6: an acquire that exits 4 DEFER with ACQUIRE_RATE_LIMITED is recorded, closed and reported as the RATE_LIMITED terminal (exit 4), with the new-run advice and a valid report."""
        from test_modops_autonomy_supply import runner
        self.add()
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        real_item, dispatched, results, run_downloads = modops._Acquirer.item, [], [], ap.run_downloads

        def limited(acquirer, item):
            base = {k: item[k] for k in ("id", "name", "version", "file_name", "sha256", "hash_trust")} | {"route": item["retrieval"]["route"]}
            return base | {"state": "RATE_LIMITED", "status": "DEFER", "code": "ACQUIRE_RATE_LIMITED", "detail": "synthetic provider rate limit"}

        def backend(argv):
            dispatched.append(argv[0])
            return modops.main(argv)

        def run(*args, **kwargs):
            result = run_downloads(*args, **kwargs, query_once=self.durable_wire, wait=self.wait, runner=runner(), main=backend)
            results.append(result)
            return result
        output = io.StringIO()
        args = mock.Mock(run=self.run, downloads=self.downloads, target_mo2=self.mo2, trial="Synthetic", runtime="1.6.1170", report=None)
        with mock.patch.object(modops._Acquirer, "item", limited), mock.patch.object(ap, "run_downloads", side_effect=run), contextlib.redirect_stdout(output):
            self.assertEqual(modops.cmd_autopilot(args), 4)
        result = results[0]
        self.assertEqual((result["finalized"], result["terminal"], result["exit"], result["code"]), (True, "RATE_LIMITED", 4, "RATE_LIMITED"), result)
        self.assertEqual(result["next_action"], ap.TerminalReport.NEW_RUN)
        self.assertNotIn("install-new-modlist", dispatched)
        journal = ap.RunJournal.inspect(self.run, pipeline.autonomy.status(), self.policy, self.inputs)
        self.assertEqual((journal["outcomes"][-1]["terminal"], journal["outcomes"][-1]["exit"], journal["outcomes"][-1]["code"]), ("RATE_LIMITED", 4, "RATE_LIMITED"))
        report = json.loads((self.run / "report.json").read_bytes())
        self.assertEqual((report["result"]["terminal"], report["result"]["exit"]), ("RATE_LIMITED", 4))
        for event in self.closure()["events"]:
            self.assertEqual((event["result"]["terminal"], event["result"]["exit"]), ("RATE_LIMITED", 4))
        self.assertIn("RATE_LIMITED", (self.run / "REPORT.md").read_text(encoding="utf-8"))

    def test_r7_failure_writer_retains_ownership_journal_and_budget_guards(self):
        with self.session() as owned:
            self.observe(owned)
            owned.j.begin("install")
            writer = self.store.failure_writer()
            before = copy.deepcopy(owned.j.state)
            owned.run_lease.path.write_bytes(b"foreign claim")
            self.stopped("AUTOPILOT_OWNERSHIP_LOST", lambda: writer.put("fatal.json", b"failure", "install"))
            self.assertFalse((self.run / "fatal.json").exists())
            owned.run_lease.path.write_bytes(owned.run_lease.raw)
            run_raw = (self.run / "run.json").read_bytes()
            (self.run / "run.json").write_bytes(b"foreign journal")
            self.stopped("AUTOPILOT_RUN_CHANGED", lambda: writer.put("fatal.json", b"failure", "install"))
            self.assertFalse((self.run / "fatal.json").exists())
            (self.run / "run.json").write_bytes(run_raw)
            cap = writer.caps["disk_bytes"]
            writer.caps["disk_bytes"] = writer.counters["disk_bytes"]
            try:
                exc = self.stopped("CAP_REACHED", lambda: writer.put("fatal.json", b"failure", "install"))
                self.assertEqual((exc.terminal, exc.exit_code), ("CAP_REACHED", 3))
                self.assertEqual(exc.details, {"bound": "disk_bytes", "limit": writer.counters["disk_bytes"]})
                self.assertFalse((self.run / "fatal.json").exists())
            finally:
                writer.caps["disk_bytes"] = cap
            self.assertEqual(owned.j.state, before)
            self.assertEqual((self.run / "run.json").read_bytes(), run_raw)
            owned.j._failure(ap.Stop("ROLLBACK_FAILED", "ROLLBACK_FAILED", 5), None, owned.completion)
        self.assertEqual((owned.result["finalized"], owned.result["terminal"], owned.result["exit"]),
                         (True, "ROLLBACK_FAILED", 5))

    def test_constructor_formal_failure_is_unfinalized_without_invented_evidence(self):
        self.baseline.parent.mkdir(parents=True)
        before = tree(self.run), tree(self.mo2)
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        result = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170")
        self.assertEqual((result["finalized"], result["terminal"], result["exit"]), (False, "HARD_STOP", 1))
        self.assertNotIn("formal_saves", result)
        self.assertEqual((tree(self.run), tree(self.mo2)), before)

    def test_initial_disabled_entry_is_not_reported_finalized_and_writes_nothing(self):
        before = tree(self.run), tree(self.mo2)
        with mock.patch.object(pipeline.autonomy, "status", return_value={"code_paths": {}}):
            result = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170")
        self.assertEqual((result["finalized"], result["terminal"], result["exit"]), (False, "AUTONOMY_DISABLED", 3))
        self.assertEqual((tree(self.run), tree(self.mo2)), before)

    def test_stop_closes_with_protection_and_keeps_terminal_bytes_immutable(self):
        self.configure_baseline()
        with self.session() as owned:
            self.stopped_run(owned)
            raw = (self.run / "run.json").read_bytes()
            counters = copy.deepcopy(owned.j.state["counters"])
        self.assertEqual((self.run / "run.json").read_bytes(), raw)
        self.assertEqual(owned.j.state["counters"], counters)
        self.assertEqual((owned.result["finalized"], owned.result["terminal"]), (True, "STOPPED"))
        self.assertEqual(owned.result["formal_saves"]["status"], "PASS")
        self.assertEqual(self.dispatches, [])
        self.assertEqual([e["phase"] for e in self.closure()["events"]], list(ap.RunClosure.PHASES))

    def test_target_release_failure_durably_overrides_audit_without_rewriting_it(self):
        self.add()
        owned = self.session()
        with self.assertRaises(ap.Stop):
            with owned:
                self.driver_for(owned).run()
                raw = (self.run / "run.json").read_bytes()
                owned.lease.path.write_bytes(b"foreign")
        result = self.inspect_close(owned)
        self.assertEqual((result["finalized"], result["phase"], result["terminal"], result["exit"]), (False, "FAILED", "HARD_STOP", 1))
        self.assertEqual((self.run / "run.json").read_bytes(), raw)
        self.assertTrue(owned.run_lease.path.exists())
        self.assertEqual(owned.lease.path.read_bytes(), b"foreign")
        self.assertFalse((self.run / ap.RunClosure.RELEASE).exists())
        self.assertFalse(owned.closed)

    def test_run_release_failure_records_failed_and_does_not_claim_success(self):
        owned = self.session()
        with self.assertRaises(OSError):
            with owned:
                self.stopped_run(owned)
                with mock.patch.object(ap.os, "rename", side_effect=OSError("synthetic denied rename")):
                    owned.close()
        result = self.inspect_close(owned)
        self.assertEqual((result["finalized"], result["phase"], result["terminal"]), (False, "FAILED", "HARD_STOP"))
        self.assertTrue(owned.run_lease.path.exists())
        self.assertFalse(owned.lease.path.exists())

    def test_fsync_failure_cannot_finalize_or_release_claims(self):
        owned = self.session().__enter__()
        self.stopped_run(owned)
        raw = (self.run / "run.json").read_bytes()
        with mock.patch.object(ap.os, "fsync", side_effect=OSError("synthetic closure fsync failure")), self.assertRaises(OSError):
            owned.close()
        self.assertEqual((self.run / "run.json").read_bytes(), raw)
        self.assertEqual(self.inspect_close(owned)["phase"], "NOT_STARTED")
        self.assertTrue(owned.run_lease.path.exists())
        self.assertTrue(owned.lease.path.exists())
        self.assertFalse((self.run / ap.RunClosure.RELEASE).exists())
        self.stopped("AUTOPILOT_CLOSE_CHANGED", owned.close)

    def test_close_metadata_cannot_be_restarted_after_failure(self):
        owned = self.session().__enter__()
        self.stopped_run(owned)
        with mock.patch.object(owned.lease, "release", side_effect=OSError("synthetic refusal")), self.assertRaises(OSError):
            owned.close()
        before = tree(self.run)
        self.stopped("AUTOPILOT_CLOSE_CHANGED", owned.close)
        self.assertEqual(tree(self.run), before)
        self.assertTrue(owned.lease.path.exists())

    def test_interruption_before_release_is_incomplete_never_finalized(self):
        owned = self.session()
        with self.assertRaises(KeyboardInterrupt):
            with owned:
                self.stopped_run(owned)
                with mock.patch.object(ap.os, "rename", side_effect=KeyboardInterrupt()):
                    owned.close()
        result = self.inspect_close(owned)
        self.assertEqual((result["finalized"], result["phase"], result["terminal"]), (False, "RUN_RELEASE_INTENT", "HARD_STOP"))
        self.assertTrue(owned.run_lease.path.exists())
        self.assertFalse(owned.lease.path.exists())
        self.assertFalse((self.run / ap.RunClosure.RELEASE).exists())

    def test_interruption_after_actual_rename_has_read_only_release_proof(self):
        owned = self.session()
        rename = ap.os.rename
        def interrupted(src, dst):
            rename(src, dst)
            raise KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            with owned:
                self.stopped_run(owned)
                with mock.patch.object(ap.os, "rename", side_effect=interrupted):
                    owned.close()
        before = tree(self.run), tree(self.mo2)
        result = self.inspect_close(owned)
        self.assertEqual((result["finalized"], result["terminal"]), (True, "STOPPED"))
        self.assertEqual((tree(self.run), tree(self.mo2)), before)
        self.assertFalse(owned.closed)  # durable proof, not forged live ownership

    def test_interruption_at_each_metadata_phase_preserves_nonfinal_history(self):
        # Reuse isolated synthetic roots without ever reclaiming an old claim.
        for phase in ap.RunClosure.PHASES:
            with self.subTest(phase=phase):
                self.run = self.root / ("run-" + phase)
                self.run.mkdir()
                # Prior interrupted target claim is preserved under its old path;
                # each case has its own synthetic MO2 clone.
                if phase != ap.RunClosure.PHASES[0]:
                    import shutil
                    next_mo2 = self.root / ("mo2-" + phase)
                    shutil.copytree(self.mo2, next_mo2, ignore=shutil.ignore_patterns("modops"))
                    self.mo2 = next_mo2
                    self.inputs["target"] = str(self.mo2)
                owned = self.session()
                publish = ap.RunClosure.publish
                def interrupted(obj, current, *args):
                    publish(obj, current, *args)
                    if current == phase:
                        raise KeyboardInterrupt()
                with self.assertRaises(KeyboardInterrupt):
                    with owned:
                        self.stopped_run(owned)
                        with mock.patch.object(ap.RunClosure, "publish", interrupted):
                            owned.close()
                result = self.inspect_close(owned)
                self.assertEqual((result["finalized"], result["phase"]), (False, phase))
                self.assertTrue(owned.run_lease.path.exists())

    def test_save_change_during_target_release_wins_over_stop_and_is_durable(self):
        self.configure_baseline()
        with self.session() as owned:
            self.stopped_run(owned)
            original = owned.lease.release
            def changed():
                original()
                self.save.write_bytes(b"synthetic changed during release")
            with mock.patch.object(owned.lease, "release", side_effect=changed):
                owned.close()
        result = owned.result
        self.assertTrue(result["finalized"])
        self.assertEqual(result["terminal"], "HARD_STOP")
        self.assertEqual(result["formal_saves"]["status"], "CHANGED")
        self.assertEqual(result["classification"]["reason"], "FACT:formal_save_changed")
        self.assertEqual(owned.j.state["terminal"], "STOPPED")

    def test_new_baseline_cannot_be_adopted_at_close(self):
        with self.session() as owned:
            self.stopped_run(owned)
            self.configure_baseline()
        self.assertEqual(owned.result["terminal"], "HARD_STOP")
        self.assertEqual(owned.result["formal_saves"]["status"], "CHANGED")
        self.assertEqual(owned.result["classification"]["reason"], "FACT:formal_save_changed")

    def test_missing_original_preflight_never_manufactures_formal_pass(self):
        owned = self.session()
        with mock.patch.object(ap.PreflightEvidence, "publish", side_effect=ap.Stop("AUTOPILOT_INPUTS_CHANGED")):
            self.stopped("AUTOPILOT_INPUTS_CHANGED", owned.__enter__)
        self.assertTrue(owned.result["finalized"])
        self.assertEqual((owned.result["terminal"], owned.result["formal_saves"]["status"]), ("HARD_STOP", "UNVERIFIED"))
        self.assertIsNone(self.closure()["preflight"])
        self.assertIsNone(self.closure()["target_lock"])

    def r7_preflight_refusal(self, point, refusal, *, change_save=False):
        self.configure_baseline()
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        protected = tree(self.saves), tree(self.mo2), tree(self.downloads)
        calls = []
        begin, publish = ap.RunJournal.begin, ap.PreflightEvidence.publish
        def interfere():
            calls.append(point)
            if change_save:
                self.save.write_bytes(b"synthetic changed during preflight")
            if refusal == "STOPPED":
                (self.run / "STOP").write_bytes(b"synthetic preflight STOP")
            elif refusal == "DEFER":
                self.process.return_value.stdout = '"ModOrganizer.exe","4567","Console","1","100 K"\n'
            else:
                raise ap.Stop(refusal, refusal, 3)
        def guarded_begin(journal, stage, inputs=()):
            if point == "begin" and stage == "preflight":
                interfere()
            return begin(journal, stage, inputs)
        def guarded_publish(preflight, artifacts, prefix):
            if point == "publish":
                interfere()
            return publish(preflight, artifacts, prefix)
        with mock.patch.object(ap.RunJournal, "begin", guarded_begin), \
                mock.patch.object(ap.PreflightEvidence, "publish", side_effect=guarded_publish), \
                mock.patch.object(modops, "main", side_effect=AssertionError("no product dispatch")):
            result = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170")
        self.assertEqual(calls, [point])
        expected = ("HARD_STOP", 1, "AUTOPILOT_SAFETY_FACT") if change_save else (
            refusal, 4 if refusal == "DEFER" else 3,
            "NO_OBSERVATION_OWNER_ACTIVE" if refusal == "DEFER" else refusal)
        self.assertEqual((result["terminal"], result["exit"], result["code"]), expected, result)
        self.assertTrue(result["finalized"])
        doc = ap.RunJournal.inspect(self.run, pipeline.autonomy.status(), self.policy, self.inputs)
        self.assertIsNone(doc["active"])
        self.assertEqual(len(doc["outcomes"]), 1)
        row = doc["outcomes"][0]
        self.assertEqual((row["stage"], row["terminal"], row["exit"], row["code"]), ("preflight", *expected))
        if change_save:
            self.assertEqual(row["classification"]["reason"], "FACT:formal_save_changed")
        else:
            self.assertFalse(row["classification"]["reason"].startswith("FACT:"))
            self.assertEqual((tree(self.saves), tree(self.mo2), tree(self.downloads)), protected)
        unknown = {"status": "UNVERIFIED", "baseline_sha256": None, "files": 0}
        self.assertEqual(result["formal_saves"], unknown)
        closure = self.closure()
        self.assertIsNone(closure["preflight"])
        self.assertIsNone(closure["target_lock"])
        self.assertEqual([e["phase"] for e in closure["events"]], list(ap.RunClosure.PHASES))
        for event in closure["events"]:
            self.assertEqual(event["protection"], unknown)
            self.assertEqual((event["result"]["terminal"], event["result"]["exit"]), expected[:2])
        self.assertFalse((self.run / ap.RunOwnership.NAME).exists())
        self.assertTrue((self.run / ap.RunClosure.RELEASE).is_file())
        self.assertFalse((self.mo2 / "modops/new-installs" / modops.NI_LOCK).exists())
        report = json.loads((self.run / "report.json").read_bytes())
        self.assertEqual(report["formal_saves"], unknown)
        self.assertEqual((report["result"]["terminal"], report["result"]["exit"]), expected[:2])
        if change_save:
            for value in (result, report["result"], *(e["result"] for e in closure["events"])):
                self.assertEqual(value["classification"]["reason"], "FACT:formal_save_changed")
            self.assertIn("FACT:formal_save_changed", (self.run / "REPORT.md").read_text(encoding="utf-8"))
        if not change_save and refusal in ("DEFER", "STOPPED"):
            self.assertEqual(result["next_action"], ap.TerminalReport.NEW_RUN)
            self.assertEqual(report["next_action"], ap.TerminalReport.NEW_RUN)
            self.assertIn(ap.TerminalReport.NEW_RUN, (self.run / "REPORT.md").read_text(encoding="utf-8"))
        before = tree(self.run), tree(self.mo2)
        policy = (ap.canonical(self.policy), self.policy)
        self.assertTrue(ap.RunClosure.inspect(self.run, pipeline.autonomy.status(), policy, self.inputs)["finalized"])
        status = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170")
        self.assertEqual((status["code"], status["recorded_terminal"]), ("AUTOPILOT_RUN_EXISTS", expected[0]))
        self.assertEqual((tree(self.run), tree(self.mo2)), before)
        return doc, closure

    def test_r7_preflight_begin_stop_keeps_durable_stopped_unverified(self):
        self.r7_preflight_refusal("begin", "STOPPED")

    def test_r7_preflight_begin_owner_keeps_durable_defer_unverified(self):
        self.r7_preflight_refusal("begin", "DEFER")

    def test_r7_preflight_publish_stop_keeps_durable_stopped_unverified(self):
        self.r7_preflight_refusal("publish", "STOPPED")

    def test_r7_preflight_publish_owner_keeps_durable_defer_unverified(self):
        self.r7_preflight_refusal("publish", "DEFER")

    def test_r7_preflight_cap_keeps_durable_cap_unverified(self):
        self.r7_preflight_refusal("publish", "CAP_REACHED")

    def test_r7_preflight_tool_missing_keeps_durable_refusal_unverified(self):
        self.r7_preflight_refusal("publish", "TOOL_MISSING")

    def test_r7_preflight_completion_safety_fact_still_overrides_stop(self):
        self.r7_preflight_refusal("publish", "STOPPED", change_save=True)

    def test_r7_preflight_unverified_exception_is_narrow(self):
        run, closure = self.r7_preflight_refusal("publish", "STOPPED")
        for change in (lambda r: r["outcomes"][0].update(stage="guard"),
                       lambda r: r["outcomes"].append(copy.deepcopy(r["outcomes"][0])),
                       lambda r: r["outcomes"][0]["classification"].update(reason="FACT:protection_failed")):
            value = copy.deepcopy(run)
            change(value)
            self.stopped("AUTOPILOT_CLOSE_INVALID", lambda: ap.RunClosure.validate(closure, value))
        for status in ("PASS", "NOT_CONFIGURED", "CHANGED"):
            value = copy.deepcopy(closure)
            for event in value["events"]:
                event["protection"].update(status=status, baseline_sha256="a" * 64 if status == "PASS" else None)
            value["self_sha256"] = ap.digest(ap.canonical({k: v for k, v in value.items() if k != "self_sha256"}))
            self.stopped("AUTOPILOT_CLOSE_INVALID", lambda: ap.RunClosure.validate(value, run))

    def test_foreign_target_contention_releases_only_owned_run_claim(self):
        lock = self.mo2 / "modops/new-installs" / modops.NI_LOCK
        lock.parent.mkdir(parents=True)
        lock.write_bytes(b"another owner")
        owned = self.session()
        self.stopped("AUTOPILOT_TARGET_LOCKED", owned.__enter__)
        self.assertEqual((owned.result["finalized"], owned.result["terminal"], owned.result["exit"]), (True, "DEFER", 4))
        self.assertIsNone(self.closure()["target_lock"])
        self.assertEqual(lock.read_bytes(), b"another owner")

    def test_lost_run_claim_prevents_all_closure_writes(self):
        owned = self.session().__enter__()
        self.stopped_run(owned)
        owned.run_lease.path.write_bytes(b"foreign run owner")
        before = tree(self.run)
        self.stopped("AUTOPILOT_OWNERSHIP_LOST", owned.close)
        self.assertEqual(tree(self.run), before)
        self.assertFalse((self.run / ap.RunClosure.NAME).exists())
        self.assertTrue(owned.lease.path.exists())

    def test_reservation_precedes_initial_claim_even_at_low_cap(self):
        owned = self.session()
        owned.p.policy[1]["caps"]["disk_bytes"] = 2 * ap.RUN_LIMIT + len(ap.RUN_MARKER_BYTES) + len(owned.run_lease.raw)
        with mock.patch.object(owned, "bindings"):
            self.stopped("CAP_REACHED", owned.__enter__)
        self.assertEqual(tree(self.run), [])
        self.assertFalse((self.mo2 / "modops").exists())

    def test_exact_closure_reservation_and_no_counter_reset(self):
        with self.session() as owned:
            self.observe(owned)
            doc = owned.j.state
            self.assertEqual(doc["finalization"], ap.RunClosure.RESERVATION)
            self.assertGreaterEqual(doc["counters"]["disk_bytes"], 2 * ap.RUN_LIMIT + len(ap.RUN_MARKER_BYTES)
                                    + len(owned.run_lease.raw) + 2 * ap.RunClosure.LIMIT)
            self.stopped_run(owned)
            counters = copy.deepcopy(doc["counters"])
        self.assertEqual(owned.j.state["counters"], counters)
        self.assertLess((self.run / ap.RunClosure.NAME).stat().st_size, ap.RunClosure.LIMIT)
        before = tree(self.run)
        self.stopped("AUTOPILOT_OWNERSHIP_LOST", owned.j.checkpoint)
        self.assertEqual(tree(self.run), before)

    def test_release_destination_race_never_overwrites_a_foreign_receipt(self):
        owned = self.session().__enter__()
        self.stopped_run(owned)
        rename = ap.os.rename
        def raced(src, dst):
            Path(dst).write_bytes(b"foreign release receipt")
            return rename(src, dst)
        with mock.patch.object(ap.os, "rename", side_effect=raced), self.assertRaises(FileExistsError):
            owned.close()
        self.assertEqual((self.run / ap.RunClosure.RELEASE).read_bytes(), b"foreign release receipt")
        self.assertTrue(owned.run_lease.path.exists())
        self.stopped("AUTOPILOT_OWNERSHIP_LOST", lambda: self.inspect_close(owned))

    def test_release_proof_replaced_with_identical_bytes_is_not_ownership(self):
        with self.session() as owned:
            self.stopped_run(owned)
        proof = self.run / ap.RunClosure.RELEASE
        raw = proof.read_bytes()
        proof.rename(self.run / "preserved-proof")
        proof.write_bytes(raw)
        self.stopped("AUTOPILOT_OWNERSHIP_LOST", lambda: self.inspect_close(owned))

    def test_both_claim_and_proof_cannot_be_finalized(self):
        with self.session() as owned:
            self.stopped_run(owned)
        owned.run_lease.path.write_bytes(owned.run_lease.raw)
        self.stopped("AUTOPILOT_OWNERSHIP_LOST", lambda: self.inspect_close(owned))

    def test_rehashed_invalid_closure_shapes_and_safety_downgrade_are_refused(self):
        with self.session() as owned:
            self.stopped_run(owned)
        original = self.closure()
        changes = [lambda d: d.update(run_sha256="0" * 64),
                   lambda d: d["events"].reverse(),
                   lambda d: d["events"][-1]["result"].update(terminal="TRIAL_INSTALLED_AUDITED", exit=0),
                   lambda d: d["events"][-1]["protection"].update(status="PASS", baseline_sha256="0" * 64),
                   lambda d: d.update(target_lock=None),
                   lambda d: d["events"][-1].update(phase="OTHER")]
        for change in changes:
            value = copy.deepcopy(original)
            change(value)
            self.rewrite_closure(value)
            self.stopped("AUTOPILOT_CLOSE_INVALID", lambda: self.inspect_close(owned))
        self.rewrite_closure(original)
        self.assertTrue(self.inspect_close(owned)["finalized"])

    def test_fatal_terminal_cannot_be_downgraded_by_stop_and_rollback_keeps_exit_five(self):
        for terminal, exit_code in (("HARD_STOP", 1), ("FAIL", 1), ("ROLLBACK_FAILED", 5)):
            original = {"terminal": terminal, "exit": exit_code, "code": "ORIGINAL",
                        "classification": {"kind": "HARD_STOP", "reason": "original"}}
            self.assertEqual(ap.RunClosure.outcome(original, ap.Stop("STOPPED", "STOPPED", 3)), original)
            safety = ap.RunClosure.outcome(original, ap.Stop("FORMAL_SAVE_CHANGED"))
            self.assertEqual(safety["classification"]["reason"], "FACT:formal_save_changed")
            self.assertEqual(safety["exit"], exit_code)

    def test_stop_after_audit_is_not_finalized_as_audit_success(self):
        self.add()
        with self.session() as owned:
            self.driver_for(owned).run()
            (self.run / "STOP").write_bytes(b"")
        self.assertEqual(owned.j.state["terminal"], "TRIAL_INSTALLED_AUDITED")
        self.assertEqual((owned.result["finalized"], owned.result["terminal"], owned.result["exit"]), (True, "STOPPED", 3))

    def test_policy_drift_during_target_release_is_rechecked(self):
        self.add()
        with self.session() as owned:
            self.driver_for(owned).run()
            release = owned.lease.release
            def drift():
                release()
                path = self.root / "policy.json"
                path.write_bytes(path.read_bytes() + b" ")
            with mock.patch.object(owned.lease, "release", side_effect=drift):
                owned.close()
        self.assertEqual(owned.result["terminal"], "HARD_STOP")
        self.assertEqual(owned.result["code"], "AUTOPILOT_INPUTS_CHANGED")

    def test_finalizer_never_closes_an_active_install_or_creates_replay_permission(self):
        owned = self.session().__enter__()
        self.claim_target(owned)
        owned.j.begin("install")
        before = tree(self.run), tree(self.mo2)
        self.stopped("AUTOPILOT_INTENT_AMBIGUOUS", owned.close)
        self.assertEqual((tree(self.run), tree(self.mo2)), before)
        self.assertTrue(owned.run_lease.path.exists())
        self.assertTrue(owned.lease.path.exists())


class S33dPrecedenceTests(ProtectionFixture):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(pipeline.autonomy, "load_consent", return_value={"consent_sha256": "c" * 64})
        patch.start()
        self.addCleanup(patch.stop)

    def repair_entry(self, summary):
        from test_modops_autonomy_supply import runner
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        entry, results, output = ap.run_downloads, [], io.StringIO()
        def run(*args, **kwargs):
            result = entry(*args, **kwargs, query_once=self.durable_wire, wait=self.wait, runner=runner())
            results.append(result)
            return result
        args = mock.Mock(run=self.run, downloads=self.downloads, target_mo2=self.mo2,
                         trial="Synthetic", runtime="1.6.1170", report=summary)
        with mock.patch.object(ap, "run_downloads", side_effect=run), contextlib.redirect_stdout(output):
            code = modops.cmd_autopilot(args)
        self.assertEqual(code, results[0]["exit"], output.getvalue())
        return results[0], output.getvalue()

    def test_s33d_r3_install_checkpoint_failure_never_exports_premutation_pass(self):
        self.add()
        self.configure_baseline()
        put, atomic, verify = ap.Artifacts.put, ap.RunJournal._atomic, ap.FormalSaves.verify
        fault, pending, checks = [], [], []
        def binding(store, rel, body, stage):
            if stage == "install" and rel.endswith("/report.json"):
                self.assertTrue(list((self.mo2 / "mods").iterdir()), "installer must have mutated the target")
                fault.append(rel)
                pending.append(True)
            return put(store, rel, body, stage)
        def checkpoint(journal, path, body):
            if pending and Path(path).name == "run.json":
                pending.clear()
                raise PermissionError("synthetic journal checkpoint refusal")
            return atomic(journal, path, body)
        def verified(formal, *args, **kwargs):
            checks.append(bool(fault))
            return verify(formal, *args, **kwargs)
        summary = self.root / "broken.summary.json"
        with mock.patch.object(ap.Artifacts, "put", binding), mock.patch.object(ap.RunJournal, "_atomic", checkpoint), \
                mock.patch.object(ap.FormalSaves, "verify", verified):
            result, _ = self.repair_entry(summary)
        self.assertEqual(len(fault), 1)
        self.assertTrue(checks)
        self.assertNotIn(True, checks, "no completion hash followed the install")
        self.assertEqual((result["phase"], result["code"], result["exit"]), ("REFUSED", "AUTOPILOT_INTENT_AMBIGUOUS", 1))
        self.assertEqual(result["formal_saves"], {"status": "UNVERIFIED"})
        self.assertEqual(summary.read_bytes(), ap.canonical(summary_v2("REFUSED", "HARD_STOP", 1,
                         "AUTOPILOT_INTENT_AMBIGUOUS", formal="UNVERIFIED", source="checkout")))

    def test_s33d_r3_unfinalized_closure_exports_its_unverified_protection(self):
        self.configure_baseline()
        protection, rename, seen = ap.RunClosure.protection, ap.os.rename, []
        def changed(closure):
            if not seen:
                self.assertEqual(closure.o.p.formal.last["status"], "PASS")
                self.downloads.rename(self.root / "downloads-old")
                self.downloads.mkdir()
            value, error = protection(closure)
            seen.append(value["status"])
            return value, error
        def refused(src, dst):
            if Path(dst).name == ap.RunClosure.RELEASE:
                raise PermissionError("synthetic release refusal")
            return rename(src, dst)
        summary = self.root / "unverified.summary.json"
        with mock.patch.object(ap.RunClosure, "protection", changed), mock.patch.object(ap.os, "rename", refused):
            result, _ = self.repair_entry(summary)
        self.assertEqual(seen, ["UNVERIFIED", "UNVERIFIED"])
        events = json.loads((self.run / ap.RunClosure.NAME).read_bytes())["events"]
        self.assertEqual(events[-1]["phase"], "FAILED")
        self.assertTrue(all(e["protection"]["status"] == "UNVERIFIED" for e in events))
        self.assertEqual((result["phase"], result["code"]), ("REFUSED", "AUTOPILOT_SAFETY_FACT"))
        self.assertEqual(result["classification"]["reason"], "FACT:protection_failed")
        self.assertEqual(result["formal_saves"], events[-1]["protection"])
        self.assertEqual(summary.read_bytes(), ap.canonical(summary_v2("REFUSED", "HARD_STOP", 1,
                         "AUTOPILOT_SAFETY_FACT", formal="UNVERIFIED", source="checkout")))

    def test_s33d_r3_unjournaled_install_exit_five_survives_binding_failure(self):
        self.add()
        self.configure_baseline()
        put, atomic, hit, pending = ap.Artifacts.put, ap.RunJournal._atomic, [], []
        def binding(store, rel, body, stage):
            if stage == "install" and rel.endswith("/report.json"):
                self.assertEqual(json.loads(body)["status"], "ROLLBACK_FAILED")
                hit.append(rel)
                pending.append(True)
            return put(store, rel, body, stage)
        def checkpoint(journal, path, body):
            if pending and Path(path).name == "run.json":
                pending.clear()
                raise PermissionError("synthetic exit-five binding refusal")
            return atomic(journal, path, body)
        summary = self.root / "exit-five.summary.json"
        with mock.patch.object(ap.Artifacts, "put", binding), mock.patch.object(ap.RunJournal, "_atomic", checkpoint), \
                mock.patch.object(modops, "ni_stage", side_effect=modops.ModopsError("INSTALL_VERIFY_FAILED", "synthetic")), \
                mock.patch.object(modops, "ni_take_back", return_value=([], ["synthetic rollback failure"])):
            result, output = self.repair_entry(summary)
        self.assertEqual(len(hit), 1)
        doc = json.loads((self.run / "run.json").read_bytes())
        self.assertEqual(doc["active"]["stage"], "install")
        self.assertEqual(doc["outcomes"][-1]["stage"], "ownership")
        self.assertFalse(any(row["stage"] == "install" for row in doc["outcomes"]))
        self.assertEqual((result["phase"], result["terminal"], result["exit"]), ("REFUSED", "ROLLBACK_FAILED", 5))
        self.assertEqual(result["code"], "AUTOPILOT_SAFETY_FACT")
        self.assertEqual(result["classification"]["reason"], "FACT:intent_ambiguous")
        self.assertIn("ROLLBACK_FAILED: AUTOPILOT_SAFETY_FACT", output)
        self.assertFalse(result["run_reusable"])
        self.assertEqual(summary.read_bytes(), ap.canonical(summary_v2("REFUSED", "ROLLBACK_FAILED", 5,
                         "AUTOPILOT_SAFETY_FACT", formal="UNVERIFIED", source="checkout")))

    def test_s33d_r3_closure_cap_details_survive_later_publish_failure(self):
        self.configure_baseline()
        activity = ap.DownloadsPreflight.target_activity
        for bound, limit in (("target_entries", ap.TargetObservation.MAX_ENTRIES),
                             ("stage_wall_seconds", self.policy["caps"]["stage_wall_seconds"])):
            with self.subTest(bound=bound):
                self.run = self.root / bound
                hit = []
                def capped(preflight, *args, **kwargs):
                    if kwargs.get("final"):
                        hit.append(True)
                        with mock.patch.object(ap.TargetObservation, "scan", side_effect=ap.cap_reached(bound, limit)):
                            return activity(preflight, *args, **kwargs)
                    return activity(preflight, *args, **kwargs)
                summary = self.root / (bound + ".summary.json")
                with mock.patch.object(ap.DownloadsPreflight, "target_activity", capped), \
                        mock.patch.object(ap.TerminalReport, "publish", side_effect=ap.Stop("AUTOPILOT_REPORT_WRITE_FAILED")):
                    result, output = self.repair_entry(summary)
                self.assertEqual(hit, [True])
                details = {"bound": bound, "limit": limit}
                events = json.loads((self.run / ap.RunClosure.NAME).read_bytes())["events"]
                self.assertEqual(events[-1]["result"]["details"], details)
                self.assertEqual((result["phase"], result["terminal"], result["code"], result["exit"]),
                                 ("REFUSED", "HARD_STOP", "CAP_REACHED", 1))
                self.assertEqual(result["details"], details)
                self.assertIn(json.dumps(details, sort_keys=True), output)
                self.assertNotIn("NOT_WRITTEN", output)
                self.assertEqual(summary.read_bytes(), ap.canonical(summary_v2("REFUSED", "HARD_STOP", 1,
                                 "CAP_REACHED", details=details, formal="PASS", source="checkout")))

    def test_s33d_r3_replaced_cap_does_not_leak_old_details(self):
        publish = ap.RunClosure.publish
        def capped(driver):
            raise driver.j.seal(ap.cap_reached("disk_bytes", 7), completion_check=driver.completion_check)
        def refused(closure, phase, *args):
            if phase == "PREPARED":
                raise ap.Stop("AUTOPILOT_CLOSE_CHANGED")
            return publish(closure, phase, *args)
        summary = self.root / "close-changed.summary.json"
        with mock.patch.object(ap.DownloadsDriver, "run", capped), mock.patch.object(ap.RunClosure, "publish", refused):
            result, output = self.repair_entry(summary)
        self.assertEqual((result["phase"], result["code"], result["exit"]), ("REFUSED", "AUTOPILOT_CLOSE_CHANGED", 1))
        self.assertIsNone(result["details"])
        self.assertNotIn('"bound"', output)
        self.assertEqual(summary.read_bytes(), ap.canonical(summary_v2("REFUSED", "HARD_STOP", 1,
                         "AUTOPILOT_CLOSE_CHANGED", formal="NOT_CONFIGURED", source="none")))

    def failure_run(self, mode, *, exit_five=True, report=None):
        from test_modops_autonomy_supply import runner
        self.add()
        self.configure_baseline()
        command, put, charge, check = ap._command, ap.Artifacts.put, ap.Artifacts.charge, ap.RunJournal.check
        acquired = modops._Acquirer.acquired
        hit, writing, observed = [], [], []
        stage = "acquire" if mode == "nonlocal" else "install"
        def dispatch(store, name, *args, **kwargs):
            rel = command(store, name, *args, **kwargs)
            if name == stage:
                desc = json.loads(store.read(rel))
                observed.append(desc["exit"])
                if mode in ("receipt-cap", "receipt-lock", "descriptor"):
                    path = store.root / (rel if mode == "descriptor" else desc["artifact"])
                    path.write_bytes(path.read_bytes() + b" ")
                    hit.append("changed")
            return rel
        def charged(store, size):
            if writing:
                hit.append("write-refused")
                raise ap.cap_reached("rollback_binding_bytes" if exit_five else "disk_bytes", 0)
            return charge(store, size)
        def binding(store, rel, body, name):
            is_outcome = name == stage and rel.endswith("/outcome.json")
            if is_outcome and mode in ("receipt-cap", "postflight-cap", "nonlocal"):
                writing.append(True)
            try:
                value = put(store, rel, body, name)
            finally:
                writing.clear()
            if is_outcome and mode in ("lock", "receipt-lock"):
                (self.mo2 / "modops/new-installs" / modops.NI_LOCK).write_bytes(b"foreign lock; never remove")
                hit.append("lock-changed")
            return value
        def checked(journal):
            if (mode in ("postflight-cap", "postflight") and journal.state["active"] is not None
                    and journal.state["active"]["stage"] == "install"
                    and journal.artifacts.record(journal.state["active"]["prefix"] + "/command.json") is not None
                    and "postflight" not in hit):
                hit.append("postflight")
                raise ap.Stop("AUTOPILOT_FILE_CHANGED" if mode == "postflight-cap" else "STOPPED",
                              "HARD_STOP" if mode == "postflight-cap" else "STOPPED", 1 if mode == "postflight-cap" else 3)
            return check(journal)
        def wrong(run, base, item, found, origin):
            return dict(acquired(run, base, item, found, origin), origin="nexus")
        output, results = io.StringIO(), []
        entry = ap.run_downloads
        def backend(argv):
            try:
                return modops.main(argv)
            except SystemExit as exc:
                if mode == "receipt-cap" and exit_five and "install-new-modlist" in argv:
                    self.assertEqual(exc.code, 0)
                    path = Path(argv[argv.index("--report") + 1])
                    doc = json.loads(path.read_bytes())
                    doc["status"] = "ROLLBACK_FAILED"
                    doc["findings"].append({"code": "ROLLBACK_FAILED", "severity": "error", "subject": "",
                                            "detail": "synthetic exit 5 with a bound receipt", "rule": None,
                                            "escalate": "ROLLBACK_FAILED"})
                    path.write_bytes(ap.canonical(doc))
                    return 5
                raise
        def run(*args, **kwargs):
            result = entry(*args, **kwargs, query_once=self.durable_wire, wait=self.wait, runner=runner(), main=backend)
            results.append(result)
            return result
        args = mock.Mock(run=self.run, downloads=self.downloads, target_mo2=self.mo2,
                         trial="Synthetic", runtime="1.6.1170", report=report)
        with contextlib.ExitStack() as stack:
            for patch in (mock.patch.object(ap, "_command", side_effect=dispatch),
                          mock.patch.object(ap.Artifacts, "put", binding), mock.patch.object(ap.Artifacts, "charge", charged),
                          mock.patch.object(ap.RunJournal, "check", checked), mock.patch.object(ap, "run_downloads", side_effect=run)):
                stack.enter_context(patch)
            if exit_five and mode != "receipt-cap":
                stack.enter_context(mock.patch.object(modops, "ni_stage", side_effect=modops.ModopsError("INSTALL_VERIFY_FAILED", "synthetic")))
                stack.enter_context(mock.patch.object(modops, "ni_take_back", return_value=([], ["synthetic rollback failure"])))
            if mode == "nonlocal":
                stack.enter_context(mock.patch.object(modops._Acquirer, "acquired", wrong))
            with contextlib.redirect_stdout(output):
                exit_code = modops.cmd_autopilot(args)
        doc = json.loads((self.run / "run.json").read_bytes())
        row, result = doc["outcomes"][-1], results[0]
        self.assertEqual((row["stage"], row["terminal"], row["exit"]),
                         (stage, "ROLLBACK_FAILED" if exit_five else "HARD_STOP", 5 if exit_five else 1), (row, hit))
        expected = "AUTOPILOT_OUTCOME_UNLISTED" if mode == "nonlocal" else (
            "ROLLBACK_FAILED" if mode in ("lock", "postflight") else "AUTOPILOT_SAFETY_FACT")
        self.assertEqual(row["code"], expected)
        if expected == "AUTOPILOT_SAFETY_FACT":
            self.assertEqual(row["classification"]["reason"], "FACT:protection_failed")
        report = next(r for r in doc["files"] if r["stage"] == stage and r["path"].endswith("/report.json"))
        self.assertEqual(row["report_sha256"], report["sha256"])
        self.assertEqual((result["terminal"], result["exit"], result["code"]), (row["terminal"], row["exit"], row["code"]))
        self.assertEqual(exit_code, row["exit"], output.getvalue())
        self.assertNotIn("audit", [r["stage"] for r in doc["outcomes"]])
        if mode in ("lock", "receipt-lock"):
            self.assertEqual((self.mo2 / "modops/new-installs" / modops.NI_LOCK).read_bytes(), b"foreign lock; never remove")
            self.assertFalse(result["finalized"])
        if mode in ("receipt-cap", "postflight-cap", "nonlocal"):
            self.assertIn("write-refused", hit)
            self.assertFalse((self.run / f"stages/{row['sequence']:05d}-{stage}/outcome.json").exists())
        if mode != "postflight-cap" and mode != "postflight":
            self.assertEqual(observed, [5 if exit_five else 0])
        return result, row

    def test_s33d_finish_exit_five_receipt_fact_survives_refused_outcome(self):
        self.failure_run("receipt-cap")

    def test_s33d_command_postflight_fact_and_report_survive_refused_outcome(self):
        self.failure_run("postflight-cap")

    def test_s33d_command_postflight_exit_five_retains_bound_report_hash(self):
        self.failure_run("postflight")

    def test_s33d_installer_exit_lock_preserves_exit_five_through_cli(self):
        summary = self.root / "rollback.summary.json"
        result, _ = self.failure_run("lock", report=summary)
        self.assertEqual(result["details"], {"after": "AUTOPILOT_OWNERSHIP_LOST"})
        self.assertEqual(summary.read_bytes(), ap.canonical(summary_v2("REFUSED", "ROLLBACK_FAILED", 5,
                         "ROLLBACK_FAILED", formal="PASS", source="checkout")))

    def test_s33d_r3_closure_formal_fact_survives_unfinalized_release(self):
        self.add()
        self.configure_baseline()
        finish = ap.RunClosure.finish
        def changed(closure, **kwargs):
            self.assertEqual(closure.j.state["outcomes"][-1]["terminal"], "TRIAL_INSTALLED_AUDITED")
            self.save.write_bytes(b"synthetic changed formal save at completion")
            return finish(closure, **kwargs)
        summary = self.root / "changed.summary.json"
        with mock.patch.object(ap.RunClosure, "finish", changed), \
                mock.patch.object(ap.TargetOwnership, "release", side_effect=ap.Stop("AUTOPILOT_OWNERSHIP_LOST")):
            result, _ = self.repair_entry(summary)
        self.assertEqual((result["phase"], result["terminal"], result["exit"], result["code"]),
                         ("REFUSED", "HARD_STOP", 1, "AUTOPILOT_SAFETY_FACT"))
        self.assertEqual(result["classification"]["reason"], "FACT:formal_save_changed")
        self.assertIsNone(result["details"], "a kept safety fact must not get details.after")
        self.assertFalse(result["finalized"])
        self.assertEqual(summary.read_bytes(), ap.canonical(summary_v2("REFUSED", "HARD_STOP", 1,
                         "AUTOPILOT_SAFETY_FACT", formal="CHANGED", source="checkout")))

    def test_s33d_installer_exit_lock_preserves_receipt_fact_without_exit_five(self):
        self.failure_run("receipt-lock", exit_five=False)

    def test_s33d_descriptor_change_after_observed_exit_five_stays_exit_five(self):
        self.failure_run("descriptor")

    def test_s33d_nonlocal_acquire_final_failure_survives_outcome_disk_cap(self):
        self.failure_run("nonlocal", exit_five=False)

    def test_s33d_install_receipt_fact_survives_outcome_disk_cap_without_exit_five(self):
        self.failure_run("receipt-cap", exit_five=False)

    def test_s33d_closure_nonformal_safety_overrides_plain_final_failure(self):
        boundary = ap.OwnedSession.boundary
        def later(owned):
            if owned.j is not None and owned.j.state["terminal"] is not None:
                raise ap.Stop("AUTOPILOT_FILE_CHANGED")
            return boundary(owned)
        def driver(driver):
            raise driver.j.seal(ap.Stop("AUTOPILOT_OUTCOME_UNLISTED"), completion_check=driver.completion_check)
        with mock.patch.object(ap.OwnedSession, "boundary", later), mock.patch.object(ap.DownloadsDriver, "run", driver):
            result = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170")
        self.assertEqual((result["terminal"], result["exit"], result["code"]), ("HARD_STOP", 1, "AUTOPILOT_SAFETY_FACT"))
        self.assertEqual(result["classification"]["reason"], "FACT:protection_failed")
        self.assertTrue(result["finalized"])

    def test_s33d_preflight_target_race_is_unverified_but_unknowns_remain_facts(self):
        publish = ap.PreflightEvidence.publish
        for code in ("AUTOPILOT_TARGET_CHANGED", "AUTOPILOT_STAGE_EXCEPTION", "AUTOPILOT_OUTCOME_UNLISTED"):
            with self.subTest(code=code):
                self.run = self.root / code
                def changed(preflight, artifacts, prefix):
                    if code == "AUTOPILOT_TARGET_CHANGED":
                        (self.mo2 / "mods/raced").mkdir()
                        return publish(preflight, artifacts, prefix)
                    raise ap.Stop(code)
                with mock.patch.object(ap.PreflightEvidence, "publish", side_effect=changed):
                    result = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170")
                self.assertTrue(result["finalized"], result)
                self.assertEqual((result["terminal"], result["exit"]), ("HARD_STOP", 1))
                self.assertEqual(result["formal_saves"], {"status": "UNVERIFIED", "baseline_sha256": None, "files": 0})
                self.assertEqual(result["code"], code if code == "AUTOPILOT_TARGET_CHANGED" else "AUTOPILOT_SAFETY_FACT")
                if code != "AUTOPILOT_TARGET_CHANGED":
                    self.assertEqual(result["classification"]["reason"], "FACT:protection_failed")
                else:
                    self.assertFalse(result["classification"]["reason"].startswith("FACT:"))

    def test_s33d_earliest_safety_fact_also_keeps_a_later_observed_exit_five(self):
        prior = {"terminal": "HARD_STOP", "exit": 1, "code": "AUTOPILOT_SAFETY_FACT",
                 "classification": {"kind": "HARD_STOP", "reason": "FACT:intent_ambiguous"}}
        result = ap.RunClosure.outcome(prior, ap.Stop("ROLLBACK_FAILED", "ROLLBACK_FAILED", 5))
        self.assertEqual(result, dict(prior, terminal="ROLLBACK_FAILED", exit=5))
        for code in ap.SAFETY_FACTS:
            self.assertEqual(ap.RunClosure.outcome(result, ap.Stop(code)), result)
        completion = ap.RunClosure.outcome(result, ap.Stop("FORMAL_SAVE_CHANGED"), completion=True)
        self.assertEqual(completion["classification"]["reason"], "FACT:formal_save_changed")
        self.assertEqual((completion["terminal"], completion["exit"]), ("ROLLBACK_FAILED", 5))

    def test_s33d_preclaim_closure_cap_has_bound_and_limit(self):
        # Enough for the journal and claim, not the closure/report reservation.
        self.policy["caps"]["disk_bytes"] = 2 * ap.RUN_LIMIT + 65536
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        before = tree(self.root)
        summary = self.root / "cap.summary.json"
        result = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170", report=summary)
        self.assertEqual((result["terminal"], result["exit"]), ("CAP_REACHED", 3))
        self.assertEqual(result["details"], {"bound": "disk_bytes", "limit": self.policy["caps"]["disk_bytes"]})
        self.assertEqual(summary.read_bytes(), ap.canonical(summary_v2("REFUSED", "CAP_REACHED", 3, "CAP_REACHED",
                         details={"bound": "disk_bytes", "limit": self.policy["caps"]["disk_bytes"]},
                         formal="NOT_CONFIGURED", source="none")))
        self.assertEqual([r for r in tree(self.root) if r[0] != summary.name], before)

    def test_s33d_run_claim_race_never_advises_reusing_an_empty_run(self):
        def foreign(lease):
            lease.path.write_bytes(b"foreign autopilot claim")
            raise ap.Stop("AUTOPILOT_RUN_LOCKED", "DEFER", 4)
        with mock.patch.object(ap.RunOwnership, "acquire", foreign):
            result = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170")
        self.assertEqual((result["code"], result["exit"]), ("AUTOPILOT_RUN_LOCKED", 4))
        self.assertIn("another autopilot", result["next_action"])
        self.assertNotIn("same empty", result["next_action"])
        self.assertEqual((self.run / ap.RunOwnership.NAME).read_bytes(), b"foreign autopilot claim")


class TargetActivityTests(ProtectionFixture):
    session = RunClosureTests.session
    driver_for = OwnedSessionTests.driver_for
    observe = OwnedSessionTests.observe
    inspect_close = RunClosureTests.inspect_close

    def setUp(self):
        super().setUp()
        patch = mock.patch.object(pipeline.autonomy, "load_consent", return_value={"consent_sha256": "c" * 64})
        patch.start()
        self.addCleanup(patch.stop)

    def existing_file(self, rel="mods/Existing/textures/deep/file.dds"):
        path = self.mo2 / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"original")
        return path

    def change_preserving_metadata(self, path):
        before = path.stat()
        path.write_bytes(b"modified")
        ap.os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertEqual((path.stat().st_size, path.stat().st_mtime_ns), (before.st_size, before.st_mtime_ns))

    def scan(self):
        try:
            return ap.TargetObservation.scan(self.mo2, lambda: None)
        except ap.Stop as exc:
            self.fail(f"stable fixture refused: {exc.code}: {exc.details}")

    def test_r7_target_scan_reads_metadata_not_contents(self):
        path = self.existing_file()
        with mock.patch.object(Path, "open", side_effect=AssertionError("target observation must not read file contents")):
            original = self.scan()
        path.write_bytes(b"metadata changed size")
        self.assertNotEqual(self.scan(), original)

    def test_r7_target_download_subtrees_are_excluded(self):
        supplied = self.mo2 / "incoming"
        supplied.mkdir()
        configured = self.mo2 / "configured-downloads"
        configured.mkdir()
        ini = self.mo2 / "ModOrganizer.ini"
        ini.write_bytes(ini.read_bytes() + b"[Settings]\ndownload_directory=%BASE_DIR%/configured-downloads\n")
        p = self.inspect_preflight(downloads=supplied)
        for root in (supplied, configured):
            (root / "in-progress.zip").write_bytes(b"legitimate downloading")
            (root / "new-folder").mkdir()
        self.assertEqual(p.target_activity(), p.target_observation)

    def test_r8_download_base_directory_matches_mo2_and_not_instance_default(self):
        ini = self.mo2 / "ModOrganizer.ini"
        original = ini.read_bytes()
        default = self.mo2 / "downloads"
        default.mkdir()
        for base in (self.root / "external-data", self.mo2 / "shared-data"):
            for configured in (None, "%BASE_DIR%/custom-dl"):
                with self.subTest(base=base.name, configured=configured):
                    expected = base / ("downloads" if configured is None else "custom-dl")
                    expected.mkdir(parents=True)
                    settings = "[Settings]\nbase_directory=" + base.as_posix() + "\n"
                    if configured:
                        settings += "download_directory=" + configured + "\n"
                    ini.write_bytes(original + settings.encode("utf-8"))
                    p = self.inspect_preflight()
                    # R8 N17 excludes/protects the configured path only inside the target.
                    self.assertEqual(p.mo2_downloads, expected.resolve() if base.parent == self.mo2 else None)
                    (expected / "legitimate.zip").write_bytes(b"downloading")
                    self.assertEqual(p.target_activity(), p.target_observation)
                    path = default / "not-mo2-download.zip"
                    path.write_bytes(b"must remain observed")
                    self.stopped("AUTOPILOT_TARGET_CHANGED", p.target_activity)
                    path.unlink()

    def test_s33d_mo2_download_ancestors_and_noncanonical_spellings_refuse_lexically(self):
        ini = self.mo2 / "ModOrganizer.ini"
        original = ini.read_bytes()
        for text, code in (("%BASE_DIR%/..", "AUTOPILOT_TARGET_PROTECTED"),
                           (str(self.root).upper(), "AUTOPILOT_TARGET_PROTECTED"),
                           (str(self.mo2), "AUTOPILOT_TARGET_PROTECTED"),
                           (str(self.root / "TARGET~1/downloads"), "AUTOPILOT_ROOT_OVERLAP"),
                           (str(self.root / "external./downloads"), "AUTOPILOT_ROOT_OVERLAP"),
                           ('"' + str(self.root / "external ") + '"', "AUTOPILOT_ROOT_OVERLAP"),
                           (str(self.root / "external:stream"), "AUTOPILOT_ROOT_OVERLAP"),
                           ("\\\\?\\" + str(self.root / "external"), "AUTOPILOT_ROOT_OVERLAP"),
                           ("\\\\.\\" + str(self.root / "external"), "AUTOPILOT_ROOT_OVERLAP"),
                           ("//synthetic.invalid/share./downloads", "AUTOPILOT_ROOT_OVERLAP")):
            with self.subTest(text=text):
                ini.write_bytes(original + ("[Settings]\ndownload_directory=" + text + "\n").encode("utf-8"))
                self.stopped(code, self.inspect_preflight)
                self.assertEqual(tree(self.run), [])

    def test_s33d_r3_qsettings_device_spellings_refuse_before_run_writes(self):
        ini = self.mo2 / "ModOrganizer.ini"
        original = ini.read_bytes()
        backslash = chr(92)
        spellings = []
        for prefix in (backslash * 2 + "?" + backslash, backslash * 2 + "." + backslash,
                       backslash * 2 + "??" + backslash):
            for path in (self.root, self.mo2, self.mo2 / "inside", self.root / "outside"):
                spellings.append((prefix + str(path)).replace(backslash, backslash * 2))
            spellings.append((prefix + self.root.as_posix()).replace(backslash, backslash * 2))
            spellings.append(backslash * 4 + prefix[2:-1] + "/" + self.root.as_posix())
        spellings.extend(("//?/share/downloads", "//./share/downloads", "//??/share/downloads"))
        for name in ("download_directory", "base_directory"):
            for text in spellings:
                with self.subTest(setting=name, text=text):
                    ini.write_bytes(original + ("[Settings]\n" + name + "=" + text + "\n").encode("utf-8"))
                    self.stopped("AUTOPILOT_ROOT_OVERLAP", self.inspect_preflight)
                    self.assertEqual(tree(self.run), [])

    def test_r8_external_mo2_downloads_are_not_resolved_or_protected(self):
        ini = self.mo2 / "ModOrganizer.ini"
        original, checked = ini.read_bytes(), ap.checked_path
        outside = self.root / "external-downloads"
        outside.mkdir()
        candidates = (outside, self.root / "100%external", Path(r"\\synthetic.invalid\mo2-downloads"))
        for candidate in candidates:
            with self.subTest(candidate=str(candidate)):
                ini.write_bytes(original + ("[Settings]\ndownload_directory=" + candidate.as_posix() + "\n").encode("utf-8"))
                def untouched(path, *args, **kwargs):
                    self.assertNotEqual(Path(path), candidate, "outside MO2 downloads must not be resolved or inspected")
                    return checked(path, *args, **kwargs)
                with mock.patch.object(ap, "checked_path", side_effect=untouched):
                    p = self.inspect_preflight()
                    self.assertIsNone(p.mo2_downloads)
                    self.assertNotIn("MO2 downloads", [label for label, _ in p.protected])
                    self.assertEqual(p.target_activity(), p.target_observation)
        ini.write_bytes(original)
        self.stopped("AUTOPILOT_ROOT_OVERLAP", lambda: self.inspect_preflight(run=self.downloads / "nested-run"))
        inside = self.mo2 / "unsafe-downloads"
        inside.mkdir()
        ini.write_bytes(original + b"[Settings]\ndownload_directory=%BASE_DIR%/unsafe-downloads\n")
        identity, link = inside.stat().st_ino, modops._acq_is_link
        with mock.patch.object(modops, "_acq_is_link", side_effect=lambda st: st.st_ino == identity or link(st)), entry_is_link(inside):
            self.stopped("AUTOPILOT_PATH_UNSAFE", self.inspect_preflight)

    def test_r7_target_entry_bound_is_cap_reached_with_limit(self):
        self.assertEqual(ap.TargetObservation.MAX_ENTRIES, 1000000)
        p = self.inspect_preflight()
        with mock.patch.object(ap.TargetObservation, "MAX_ENTRIES", 2):
            for final in (False, True):
                with self.subTest(final=final):
                    exc = self.stopped("CAP_REACHED", lambda: p.target_activity(final=final))
                    self.assertEqual((exc.terminal, exc.exit_code), ("HARD_STOP", 1) if final else ("CAP_REACHED", 3))
                    self.assertEqual(exc.details, {"bound": "target_entries", "limit": 2})

    def test_r8_preinstall_observation_uses_remaining_deadline_and_never_dispatches_late(self):
        self.add()
        clock, dispatched, deadlines = [100.0], [], []
        real_command, scan = ap._command, ap.TargetObservation.scan
        with mock.patch.object(ap.time, "monotonic", side_effect=lambda: clock[0]):
            with self.session() as owned:
                limit = owned.j.caps["stage_wall_seconds"]
                def command(artifacts, stage, *args, **kwargs):
                    if stage == "install":
                        clock[0] += limit * 0.3
                    return real_command(artifacts, stage, *args, **kwargs)
                def observe(*args, **kwargs):
                    value = scan(*args, **kwargs)
                    if not deadlines:
                        deadlines.append((owned.p.deadline, owned.j._deadline))
                        clock[0] += limit * 0.9
                    return value
                def backend(argv):
                    dispatched.append(argv)
                    return modops.main(argv)
                with mock.patch.object(ap, "_command", side_effect=command), \
                        mock.patch.object(ap.TargetObservation, "scan", side_effect=observe):
                    self.stopped("CAP_REACHED", self.driver_for(owned, main=backend).run)
        self.assertTrue(owned.result["finalized"])
        self.assertEqual((owned.result["terminal"], owned.result["exit"]), ("CAP_REACHED", 3))
        self.assertFalse(any("install-new-modlist" in argv for argv in dispatched))
        self.assertEqual(len(deadlines), 1)
        self.assertEqual(*deadlines[0])

    def test_r8_closure_target_change_deadline_is_not_a_formal_save_fact(self):
        path = self.existing_file()
        p = self.inspect_preflight()
        path.write_bytes(b"changed target metadata")
        clock, limit = [100.0], self.policy["caps"]["stage_wall_seconds"]
        def slow_owner():
            clock[0] += limit + 1
            return []
        with mock.patch.object(ap.time, "monotonic", side_effect=lambda: clock[0]), \
                mock.patch.object(ap, "owner_processes", side_effect=slow_owner):
            exc = self.stopped("CAP_REACHED", lambda: p.target_activity(final=True))
        self.assertEqual((exc.terminal, exc.exit_code), ("HARD_STOP", 1))
        self.assertEqual(exc.details, {"bound": "stage_wall_seconds", "limit": limit})
        self.assertIsNone(p.deadline)
        prior = {"terminal": "TRIAL_INSTALLED_AUDITED", "exit": 0, "code": "TRIAL_INSTALLED_AUDITED",
                 "classification": {"kind": "PASS", "reason": "EXIT_0"}}
        result = ap.RunClosure.outcome(prior, exc)
        self.assertEqual((result["code"], result["terminal"], result["exit"]), ("CAP_REACHED", "HARD_STOP", 1))
        self.assertNotIn("FACT:", result["classification"]["reason"])
        final = dict(prior, terminal="HARD_STOP", exit=1, code="AUTOPILOT_TARGET_CHANGED")
        self.assertEqual(ap.RunClosure.outcome(final, exc), final)

    def test_r7_target_deadline_is_cap_reached_except_final_closure(self):
        p = self.inspect_preflight()
        limit = self.policy["caps"]["stage_wall_seconds"]
        for final in (False, True):
            with self.subTest(final=final), mock.patch.object(ap.time, "monotonic", side_effect=[0, limit + 1]):
                exc = self.stopped("CAP_REACHED", lambda: p.target_activity(final=final))
                self.assertEqual((exc.terminal, exc.exit_code), ("HARD_STOP", 1) if final else ("CAP_REACHED", 3))
                self.assertEqual(exc.details, {"bound": "stage_wall_seconds", "limit": limit})
            self.assertIsNone(p.deadline)

    def test_r7_vanished_listed_entry_uses_single_owner_activity_rule(self):
        path = self.existing_file("z-later.txt")
        original = Path.lstat
        for active in (False, True):
            for final in (False, True):
                path.write_bytes(b"original")
                p = self.inspect_preflight()
                changed = []
                def vanished(node):
                    if node == path and not changed:
                        changed.append(True)
                        path.unlink()
                    return original(node)
                with self.subTest(active=active, final=final), mock.patch.object(Path, "lstat", autospec=True, side_effect=vanished), \
                        mock.patch.object(p, "owner_active", return_value=active) as owner:
                    code = "NO_OBSERVATION_OWNER_ACTIVE" if active else "AUTOPILOT_TARGET_CHANGED"
                    exc = self.stopped(code, lambda: p.target_activity(final=final))
                    self.assertEqual((exc.terminal, exc.exit_code), ("DEFER", 4) if active else ("HARD_STOP", 1))
                    owner.assert_called_once()
                    self.assertEqual(owner.call_args.args, ())
                    self.assertEqual(set(owner.call_args.kwargs), {"final", "check"})
                    self.assertEqual(owner.call_args.kwargs["final"], final)
                    self.assertTrue(callable(owner.call_args.kwargs["check"]))
                self.assertTrue(changed)

    def test_r7_listed_entry_type_change_is_a_changed_observation(self):
        path = self.existing_file("z-type.txt")
        p = self.inspect_preflight()
        original, changed = Path.lstat, []
        def replaced(node):
            if node == path and not changed:
                changed.append(True)
                path.unlink()
                path.mkdir()
            return original(node)
        with mock.patch.object(Path, "lstat", autospec=True, side_effect=replaced):
            exc = self.stopped("AUTOPILOT_TARGET_CHANGED", p.target_activity)
        self.assertEqual((exc.terminal, exc.exit_code), ("HARD_STOP", 1))

    def test_r7_metadata_drift_before_install_dispatch_prevents_install(self):
        path = self.existing_file()
        self.add()
        with self.session() as owned:
            driver = self.driver_for(owned)
            main = driver.main
            def command(argv):
                try:
                    return main(argv)
                finally:
                    if "acquire-new-modlist" in argv:
                        path.write_bytes(b"changed nonowned metadata before install")
            driver.main = command
            self.stopped("AUTOPILOT_TARGET_CHANGED", driver.run)
            self.assertNotIn("install", [s for s, _ in self.dispatches])
            self.assertFalse(list(self.mo2.glob("modops/new-installs/*/receipt.json")))
        self.assertEqual((owned.result["terminal"], owned.result["exit"], owned.result["finalized"]), ("HARD_STOP", 1, True))

    def test_r7_complete_run_has_only_preflight_preinstall_and_closure_scans(self):
        self.add(members={"textures/": b"", "textures/folder.dds": b"data"})
        scans, dispatches = [], []
        original = ap.TargetObservation.scan
        def scan(*args, **kwargs):
            scans.append(list(dispatches))
            return original(*args, **kwargs)
        with mock.patch.object(ap.TargetObservation, "scan", side_effect=scan):
            with self.session() as owned:
                driver = self.driver_for(owned)
                main = driver.main
                def command(argv):
                    dispatches.append(next(a for a in argv if a in ("hardware", "select-candidates", "acquire-new-modlist",
                                                                   "install-new-modlist", "audit-new-trial")))
                    return main(argv)
                driver.main = command
                driver.run()
        self.assertEqual(owned.result["terminal"], "TRIAL_INSTALLED_AUDITED")
        self.assertEqual(scans, [[], ["hardware", "select-candidates", "acquire-new-modlist"],
                                ["hardware", "select-candidates", "acquire-new-modlist", "install-new-modlist", "audit-new-trial"]])

    def test_freshly_written_files_have_stable_read_observations(self):
        path = self.mo2 / "fresh.txt"
        for i in range(100):
            path.write_bytes(str(i).encode())
            self.assertEqual(self.scan(), self.scan())

    def test_metadata_mutations_in_every_nonowned_namespace_are_detected(self):
        paths = [self.existing_file(rel) for rel in ("mods/Existing/textures/deep/file.dds",
                 "profiles/Existing/plugins.txt", "profiles/Existing/saves/nested/file.ess",
                 "modops/new-installs/previous/receipt.json", "staging/old.zip", "logs/session.log", "custom.ini")]
        for path in paths:
            with self.subTest(path=path.relative_to(self.mo2)):
                p = self.inspect_preflight()
                path.write_bytes(b"changed metadata")
                exc = self.stopped("AUTOPILOT_TARGET_CHANGED", p.target_activity)
                self.assertEqual((exc.terminal, exc.exit_code), ("HARD_STOP", 1))

    def test_r7_metadata_observation_does_not_claim_same_size_time_byte_detection(self):
        path = self.existing_file()
        p = self.inspect_preflight()
        self.change_preserving_metadata(path)
        self.assertEqual(p.target_activity(), p.target_observation)

    def test_add_remove_rename_and_empty_directory_changes_are_not_ignored(self):
        path = self.existing_file()
        p = self.inspect_preflight()
        path.unlink()
        self.stopped("AUTOPILOT_TARGET_CHANGED", p.target_activity)
        path.write_bytes(b"original")
        p = self.inspect_preflight()
        path.rename(path.with_name("renamed.dds"))
        self.stopped("AUTOPILOT_TARGET_CHANGED", p.target_activity)
        p = self.inspect_preflight()
        (path.parent / "empty-new-folder").mkdir()
        self.stopped("AUTOPILOT_TARGET_CHANGED", p.target_activity)

    def test_same_bytes_at_another_inode_are_not_the_original_file(self):
        for name in ("mods/Existing/textures/deep/file.dds", "custom.ini"):
            with self.subTest(path=name):
                path = self.existing_file(name)
                p = self.inspect_preflight()
                stamp, parent = path.stat(), path.parent.stat()
                retained = self.root / (path.name + ".retained-original")
                path.rename(retained)
                path.write_bytes(b"original")
                ap.os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
                ap.os.utime(path.parent, ns=(parent.st_atime_ns, parent.st_mtime_ns))
                current, current_parent = path.stat(), path.parent.stat()
                self.assertEqual((current_parent.st_atime_ns, current_parent.st_mtime_ns),
                                 (parent.st_atime_ns, parent.st_mtime_ns))
                self.assertNotEqual(current.st_ino, stamp.st_ino)
                self.assertEqual(tuple(getattr(current, key) for key in ("st_dev", "st_size", "st_mtime_ns", "st_nlink")),
                                 tuple(getattr(stamp, key) for key in ("st_dev", "st_size", "st_mtime_ns", "st_nlink")))
                self.assertEqual(path.read_bytes(), retained.read_bytes())
                self.stopped("AUTOPILOT_TARGET_CHANGED", p.target_activity)

    def test_actual_hardlink_reparse_metadata_and_unreadable_target_refuse(self):
        path = self.existing_file()
        p = self.inspect_preflight()
        alias = self.root / "other-link"
        ap.os.link(path, alias)
        self.stopped("AUTOPILOT_ACTIVITY_UNKNOWN", p.target_activity)
        alias.unlink()
        identity, original = path.stat().st_ino, modops._acq_is_link
        with mock.patch.object(modops, "_acq_is_link", side_effect=lambda st: st.st_ino == identity or original(st)):
            self.stopped("AUTOPILOT_ACTIVITY_UNKNOWN", p.target_activity)
        real_scandir, inside = ap.os.scandir, ap.os.path.normcase(str(self.mo2))

        def inaccessible(path, *args, **kwargs):  # only the target tree is inaccessible: the root-down ancestry walks of tick() still list their folders
            if ap.os.path.normcase(str(path)).startswith(inside):
                raise PermissionError("synthetic inaccessible tree")
            return real_scandir(path, *args, **kwargs)
        with mock.patch.object(ap.os, "scandir", inaccessible):
            self.stopped("AUTOPILOT_ACTIVITY_UNKNOWN", p.target_activity)

    def test_bounded_tree_enumeration_stop_and_deadline_checks(self):
        self.existing_file()
        p = self.inspect_preflight()
        with mock.patch.object(ap.TargetObservation, "MAX_ENTRIES", 2):
            self.stopped("CAP_REACHED", p.target_activity)
        (self.run / "STOP").write_bytes(b"")
        self.stopped("STOPPED", p.target_activity)
        self.assertEqual(p.target_activity(final=True), p.target_observation)
        with mock.patch.object(ap.time, "monotonic", side_effect=[0, self.policy["caps"]["stage_wall_seconds"] + 1]):
            self.stopped("CAP_REACHED", lambda: p.target_activity(final=True))
        self.assertIsNone(p.deadline)

    def test_mutation_during_metadata_read_and_directory_walk_refuse(self):
        path = self.existing_file("deep.bin")
        path.write_bytes(b"x" * ((1 << 20) + 2))
        changed, reads = False, 0
        original = Path.lstat
        def lstat(node):
            nonlocal reads
            value = original(node)
            if node == path:
                reads += 1
            return value
        def check():
            nonlocal changed
            if reads and not changed:
                changed = True
                path.write_bytes(b"changed during metadata scan")
        with mock.patch.object(Path, "lstat", autospec=True, side_effect=lstat):
            self.stopped("AUTOPILOT_TARGET_CHANGED", lambda: ap.TargetObservation.scan(self.mo2, check))
        self.assertTrue(changed)
        scan = ap.os.scandir
        changed = False
        def raced(root):
            nonlocal changed
            if Path(root) == self.mo2 / "profiles" and not changed:
                changed = True
                (self.mo2 / "unexpected-after-root-enumeration").mkdir()
            return scan(root)
        with mock.patch.object(ap.os, "scandir", side_effect=raced):
            self.stopped("AUTOPILOT_TARGET_CHANGED", lambda: ap.TargetObservation.scan(self.mo2, lambda: None))

    def test_preflight_binds_compact_metadata_observation_and_ownership_containers(self):
        self.existing_file()
        with self.session() as owned:
            doc = ap.PreflightEvidence.read(owned.j.artifacts, owned.preflight_rel)
            self.assertEqual(doc["target_observation"], owned.p.target_observation)
            self.assertIsNone(owned.ownership_rel)
            self.assertEqual(owned.lease.phase, "new")
            self.assertFalse(owned.lease.path.exists())
            self.assertEqual(owned.p.target_activity(owned.lease), doc["target_observation"])
            self.stopped("NOTHING_ELIGIBLE", self.driver_for(owned).run)
        self.assertTrue(owned.result["finalized"])
        self.assertEqual(owned.p.target_activity(owned.lease, final=True), doc["target_observation"])

    def test_closed_target_observation_schema_refuses_malformed_bindings(self):
        value = self.scan()
        for key, bad in (("schema", "other"), ("sha256", "bad"), ("entries", True), ("entries", 0), ("bytes", -1)):
            with self.subTest(key=key, value=bad):
                with self.assertRaises(ValueError):
                    ap.TargetObservation.validate(dict(value, **{key: bad}))
        with self.session() as owned:
            doc = ap.PreflightEvidence.read(owned.j.artifacts, owned.preflight_rel)
            doc["target_observation"]["bytes"] = -1
            owned.j.artifacts.json("bad/preflight.json", doc, "preflight")
            self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: ap.PreflightEvidence.read(owned.j.artifacts, "bad/preflight.json"))
            # The test deliberately adds listed evidence, so never admit it as a fresh bootstrap.
            owned.j.seal(ap.Stop("SYNTHETIC_TEST_END"), completion_check=owned.completion)

    def test_preclaim_modlist_drift_writes_no_run_claim_or_target_lock(self):
        path = self.existing_file("profiles/Existing/modlist.txt")
        owned = self.session()
        path.write_bytes(b"owner modlist change")
        before = tree(self.run), tree(self.mo2)
        self.stopped("NO_OBSERVATION_OWNER_ACTIVE", owned.__enter__)
        self.assertEqual((tree(self.run), tree(self.mo2)), before)

    def test_boundary_modlist_drift_never_dispatches_the_next_product_stage(self):
        path = self.existing_file("profiles/Existing/modlist.txt")
        with self.session() as owned:
            driver = self.driver_for(owned)
            path.write_bytes(b"owner modlist change")
            self.stopped("NO_OBSERVATION_OWNER_ACTIVE", driver.run)
            self.assertEqual(self.dispatches, [])
            self.assertEqual(owned.j.state["outcomes"][-1]["stage"], "guard")
        self.assertEqual((owned.result["finalized"], owned.result["terminal"]), (True, "DEFER"))
        self.assertEqual(self.inspect_close(owned), owned.result)

    def test_lease_creation_recheck_catches_modlist_drift_and_releases_only_own_claim(self):
        path = self.existing_file("profiles/Existing/modlist.txt")
        p = self.inspect_preflight()
        lease = ap.TargetOwnership(p, self.store)
        fsync = ap.os.fsync
        def changed(fd):
            fsync(fd)
            path.write_bytes(b"modified")
        with mock.patch.object(ap.os, "fsync", side_effect=changed):
            self.stopped("NO_OBSERVATION_OWNER_ACTIVE", lease.acquire)
        self.assertFalse(lease.path.exists())
        self.assertEqual(path.read_bytes(), b"modified")

    def test_created_containers_never_mask_unowned_children_or_existing_subtrees(self):
        self.existing_file("modops/new-installs/previous/receipt.json")
        with self.session() as owned:
            self.assertEqual(owned.target_containers(), {})
            path = self.mo2 / "modops/new-installs/previous/receipt.json"
            path.write_bytes(b"changed metadata")
            self.stopped("AUTOPILOT_TARGET_CHANGED", lambda: owned.p.target_activity(owned.lease))
            owned.j.seal(ap.Stop("AUTOPILOT_TARGET_CHANGED"), completion_check=owned.completion)
        self.assertEqual(owned.result["terminal"], "HARD_STOP")

    def test_full_install_scope_is_exact_and_drift_after_audit_cannot_finalize_success(self):
        path = self.existing_file()
        self.add()
        with self.session() as owned:
            self.driver_for(owned).run()
            before = (self.run / "run.json").read_bytes()
            scope = owned.lease.activity_scope()
            self.assertEqual(set(scope["trees"]), {
                *(f"mods/{v}" for v in owned.lease.bound["folders"].values()),
                "profiles/" + owned.lease.bound["profile"], "modops/new-installs/" + owned.lease.bound["install_id"]})
            self.assertEqual(owned.p.target_activity(owned.lease), owned.p.target_observation)
            path.write_bytes(b"changed metadata")
        self.assertEqual((self.run / "run.json").read_bytes(), before)
        self.assertEqual(owned.j.state["terminal"], "TRIAL_INSTALLED_AUDITED")
        self.assertEqual((owned.result["finalized"], owned.result["terminal"], owned.result["exit"]), (True, "HARD_STOP", 1))

    def test_nonowned_addition_during_release_is_caught_even_after_stop(self):
        with self.session() as owned:
            RunClosureTests.stopped_run(self, owned)
            release = owned.lease.release
            def changed():
                release()
                (self.mo2 / "modops/new-installs/not-ours.txt").write_bytes(b"foreign")
            with mock.patch.object(owned.lease, "release", side_effect=changed):
                owned.close()
        self.assertEqual(owned.j.state["terminal"], "STOPPED")
        self.assertEqual((owned.result["finalized"], owned.result["terminal"]), (True, "HARD_STOP"))
        self.assertEqual(owned.result["code"], "AUTOPILOT_TARGET_CHANGED")
        self.assertEqual((self.mo2 / "modops/new-installs/not-ours.txt").read_bytes(), b"foreign")

    def _drift_before_mutation(self, stage):
        path = self.existing_file("profiles/Existing/modlist.txt")
        self.add()
        with self.session() as owned:
            driver = self.driver_for(owned)
            begin = owned.j.begin
            def changed(name, inputs=()):
                prefix = begin(name, inputs)
                if name == stage:
                    path.write_bytes(b"owner modlist change")
                return prefix
            with mock.patch.object(owned.j, "begin", side_effect=changed):
                self.stopped("NO_OBSERVATION_OWNER_ACTIVE", driver.run)
            self.assertEqual(owned.j.state["stage"], stage)
            self.assertNotIn(stage, [s for s, _ in self.dispatches])
            self.assertFalse(list(self.mo2.glob("modops/new-installs/*/receipt.json")))
        self.assertEqual((owned.result["finalized"], owned.result["terminal"]), (True, "DEFER"))

    def test_modlist_drift_before_quarantine_prevents_copy(self):
        self._drift_before_mutation("quarantine")
        self.assertFalse((self.run / "q").exists())

    def test_modlist_drift_before_acquire_prevents_cache_write(self):
        self._drift_before_mutation("acquire")
        self.assertFalse((self.run / "cache").exists())

    def test_modlist_drift_before_install_prevents_target_write(self):
        self._drift_before_mutation("install")

    def test_lock_is_reverified_after_full_scan_before_accepting_observation(self):
        p = self.inspect_preflight()
        lease = ap.TargetOwnership(p, self.store).acquire()
        scan = ap.TargetObservation.scan
        def changed(*args, **kwargs):
            value = scan(*args, **kwargs)
            lease.path.write_bytes(b"foreign claim after scan")
            return value
        with mock.patch.object(ap.TargetObservation, "scan", side_effect=changed):
            self.stopped("AUTOPILOT_OWNERSHIP_LOST", lambda: p.target_activity(lease))
        self.stopped("AUTOPILOT_OWNERSHIP_LOST", lease.release)
        self.assertEqual(lease.path.read_bytes(), b"foreign claim after scan")

    def test_formal_save_safety_cannot_be_downgraded_by_target_activity(self):
        self.configure_baseline()
        path = self.existing_file()
        with self.session() as owned:
            (self.run / "STOP").write_bytes(b"")
            self.stopped("STOPPED", self.driver_for(owned).run)
            self.save.write_bytes(b"changed formal save")
            self.change_preserving_metadata(path)
        self.assertEqual(owned.result["terminal"], "HARD_STOP")
        self.assertEqual(owned.result["classification"]["reason"], "FACT:formal_save_changed")


class TerminalReportTests(ProtectionFixture):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        f = cls()
        f.class_fixture = True
        f.setUp()
        try:
            with f.session() as owned:
                f.stopped_run(owned)
            f.owned = owned
            f.prepared_tree = tree(f.run), tree(f.mo2)
            cls.prepared_stop = f
        finally:
            try:
                f.known_folder_sentinel.assert_not_called()
            finally:
                if not f.doCleanups():
                    raise AssertionError("prepared report fixture cleanup failed")

    def setUp(self):
        super().setUp()
        patch = mock.patch.object(pipeline.autonomy, "load_consent", return_value={"consent_sha256": "c" * 64})
        patch.start()
        self.addCleanup(patch.stop)

    observe = OwnedSessionTests.observe
    driver_for = OwnedSessionTests.driver_for
    stopped_run = RunClosureTests.stopped_run
    inspect_close = RunClosureTests.inspect_close
    closure = RunClosureTests.closure
    rewrite_closure = RunClosureTests.rewrite_closure

    def session(self):
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        return ap.OwnedSession(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170", durable_close=True, reporting=True)

    def report(self):
        return json.loads((self.run / "report.json").read_bytes())

    def test_full_report_bound_to_closure_with_all_protections_and_immutable_terminal(self):
        self.configure_baseline()
        self.add()
        before = tree(self.downloads), tree(self.saves), tree(self.mo2 / "profiles/Existing"), tree(self.game_data)
        with self.session() as owned:
            self.driver_for(owned).run()
            run_raw = (self.run / "run.json").read_bytes()
            counters = copy.deepcopy(owned.j.state["counters"])
            rename = ap.os.rename
            events = []
            def watched(src, dst):
                owned.run_lease.verify()
                events.append(Path(dst).name)
                if Path(dst).name == ap.RunClosure.RELEASE:
                    self.assertEqual([r["path"] for r in self.closure()["reports"]], ["report.json", "REPORT.md"])
                    self.assertFalse(self.inspect_close(owned)["finalized"])
                return rename(src, dst)
            with mock.patch.object(ap.os, "rename", side_effect=watched):
                owned.close()
        self.assertEqual(events, ["report.json", "REPORT.md", ap.RunClosure.RELEASE])
        self.assertEqual((self.run / "run.json").read_bytes(), run_raw)
        report = self.report()
        self.assertEqual(report["counters"], counters)
        self.assertEqual(report["policy_sha256"], owned.p.snapshot["policy_sha256"])
        self.assertEqual(report["consent_sha256"], "c" * 64)
        self.assertEqual(report["honesty"], ap.TerminalReport.HONESTY)
        self.assertEqual(report["runtime"], "NOT_RUN")
        self.assertEqual(report["formal_saves"]["status"], "PASS")
        self.assertEqual(report["protection_observations"], owned.j.state["protections"] + [e["protection"] for e in self.closure()["events"]])
        self.assertEqual(report["result"]["terminal"], "TRIAL_INSTALLED_AUDITED")
        self.assertTrue(owned.result["finalized"])
        self.assertEqual(report["selected"], ["nexus.1.10"])
        self.assertEqual(report["excluded_archives"], [])
        self.assertEqual(report["excluded_candidates"], [])
        self.assertTrue({"QUALITY_UNASSESSED", "DEPENDENCIES_AUTHOR_DECLARED"} <= set(report["gaps"]))
        for record in owned.j.state["files"]:
            if record["path"].endswith(("/plan.json", "/manifest.json", "/receipt.json", "/audit.json")):
                evidence = json.loads(owned.j.artifacts.read(record["path"]))
                for gap in evidence.get("gaps", []) + evidence.get("plan_gaps", []) + evidence.get("audit", {}).get("gaps", []):
                    self.assertIn(gap, report["gaps"])
        self.assertTrue(any(g.startswith("GENERATORS_NOT_RUN:") for g in report["gaps"]))
        self.assertTrue(any(g.startswith("AUTOMATED_OBSERVATIONS_PROCEDURAL:") for g in report["gaps"]))
        md = (self.run / "REPORT.md").read_bytes()
        self.assertEqual(md, ap.TerminalReport.render(report))
        self.assertIn(ap.TerminalReport.DOWNLOADS, md.decode())
        self.assertIn("requires verified closure", md.decode())
        self.assertEqual((tree(self.downloads), tree(self.saves), tree(self.mo2 / "profiles/Existing"), tree(self.game_data)), before)

    def test_exclusions_include_unidentified_gate_and_ledger_without_losing_codes(self):
        self.add(10, 20, members={"textures/shared.dds": b"one"})
        self.add(11, 21, members={"textures/shared.dds": b"two"})
        self.add(12, 22, members={"SKSE/Plugins/bad.dll": b"code"})
        unknown = self.downloads / "unidentified.zip"
        with zipfile.ZipFile(unknown, "w") as z:
            z.writestr("textures/other.dds", b"unknown")
        with self.session() as owned:
            self.stopped("NOTHING_ELIGIBLE", self.driver_for(owned).run)
        report = self.report()
        self.assertEqual(report["selected"], [])
        self.assertIn(("unidentified.zip", "NOT_FOUND"), [(r["file"], r["code"]) for r in report["excluded_archives"]])
        codes = {(r["id"], r["code"]) for r in report["excluded_candidates"]}
        self.assertTrue({("nexus.10.20", "TIE_UNPINNED"), ("nexus.11.21", "TIE_UNPINNED"), ("nexus.12.22", "CODE_CONTENT")} <= codes)
        self.assertTrue(report["ledger"]["entries"])
        self.assertTrue(all(r["evidence"] for r in report["excluded_candidates"]))

    def r7_gate_refusal_report(self, mode):
        self.add()
        with self.session() as owned:
            driver = self.driver_for(owned)
            if mode == "lookup":
                identify = driver.adapter.identify
                def failed(*args, **kwargs):
                    if owned.j.state["active"]["stage"] == "gate":
                        raise ap.Stop("LOOKUP_FAILED", "DEFER", 4)
                    return identify(*args, **kwargs)
                patch = mock.patch.object(driver.adapter, "identify", side_effect=failed)
                code, terminal, exit_code = "LOOKUP_FAILED", "DEFER", 4
            else:
                listing = supply.list_archive
                def oversized(*args, **kwargs):
                    kind, entries = listing(*args, **kwargs)
                    return kind, [(parts, 1 << 40 if size is not None else None) for parts, size in entries]
                patch = mock.patch.object(supply, "list_archive", side_effect=oversized)
                code, terminal, exit_code = "CAP_REACHED", "CAP_REACHED", 3
            with patch:
                self.stopped(code, driver.run)
        self.assertEqual((owned.result["terminal"], owned.result["exit"], owned.result["finalized"]),
                         (terminal, exit_code, True))
        report = self.report()
        self.assertEqual(report["excluded_candidates"], [])
        stopped = report["stop_reasons"]
        self.assertEqual(len(stopped), 1)
        self.assertEqual((stopped[0]["id"], stopped[0]["code"]), ("nexus.1.10", code))
        self.assertEqual(stopped[0]["gate_reasons"], ["LOOKUP_FAILED" if mode == "lookup" else "INTERNAL_ERROR"])
        self.assertEqual(len(stopped[0]["evidence"]), 1)
        self.assertIn(stopped[0]["evidence"][0], [r["path"] for r in owned.j.state["files"]])
        self.assertIn("## Stop reasons", (self.run / "REPORT.md").read_text())

    def test_r7_gate_lookup_refusal_is_reported_as_stop_not_exclusion(self):
        self.r7_gate_refusal_report("lookup")

    def test_r7_gate_cap_refusal_is_reported_as_stop_not_exclusion(self):
        self.r7_gate_refusal_report("cap")

    def test_plugin_incomplete_findings_are_gaps_not_runtime_pass(self):
        self.add(10, 20, members={"Example.esp": plugin()})
        with self.session() as owned:
            self.driver_for(owned).run()
        report = self.report()
        self.assertEqual(report["result"]["terminal"], "TRIAL_INSTALLED_AUDIT_INCOMPLETE")
        self.assertTrue(report["audit_findings"])
        self.assertIn("AUDIT_RECORD_SEMANTICS_NOT_ANALYSED", report["gaps"])
        self.assertEqual(report["runtime"], "NOT_RUN")

    def test_stop_report_and_not_configured_are_explicit(self):
        f = self.prepared_stop
        doc = f.report()
        self.assertTrue(f.inspect_close(f.owned)["finalized"])
        self.assertEqual(doc["result"]["terminal"], "STOPPED")
        self.assertEqual(doc["formal_saves"], {"status": "NOT_CONFIGURED", "baseline_sha256": None, "files": 0})
        self.assertEqual(f.dispatches, [])

    def test_report_bytes_and_self_rehashed_false_projection_refuse(self):
        with self.session() as owned:
            self.stopped_run(owned)
        path = self.run / "report.json"
        original, closure = path.read_bytes(), self.closure()
        path.write_bytes(original + b" ")
        self.stopped("AUTOPILOT_FILE_CHANGED", lambda: self.inspect_close(owned))
        changed = json.loads(original)
        changed["runtime"] = "PASS"
        raw = ap.canonical(changed)
        path.write_bytes(raw)
        closure["reports"][0].update(sha256=ap.digest(raw), bytes=len(raw))
        self.rewrite_closure(closure)
        self.stopped("AUTOPILOT_REPORT_INVALID", lambda: self.inspect_close(owned))

    def test_markdown_drift_refuses_even_when_json_is_unchanged(self):
        with self.session() as owned:
            self.stopped_run(owned)
        path = self.run / "REPORT.md"
        path.write_bytes(path.read_bytes() + b"changed")
        self.stopped("AUTOPILOT_FILE_CHANGED", lambda: self.inspect_close(owned))

    def test_private_copy_does_not_forge_preflight_or_live_release_identity(self):
        f = self.prepared_stop
        self.assertTrue(f.inspect_close(f.owned)["finalized"])
        self.run = self.root / "prepared-run"
        self.mo2 = self.root / "prepared-target"
        shutil.copytree(f.run, self.run)
        shutil.copytree(f.mo2, self.mo2)
        self.assertEqual((tree(self.run), tree(self.mo2)), f.prepared_tree)
        self.assertNotEqual(modops.ni_file_id(self.run), modops.ni_file_id(f.run))
        self.assertNotEqual(modops.ni_file_id(self.run / ap.RunClosure.RELEASE),
                            modops.ni_file_id(f.run / ap.RunClosure.RELEASE))
        # The earlier absolute preflight binding already refuses relocation.
        # Do not rewrite it or mock the later inode proof to speed up tests.
        self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: self.inspect_close(f.owned))
        self.assertEqual((tree(f.run), tree(f.mo2)), f.prepared_tree)
        self.assertTrue(f.inspect_close(f.owned)["finalized"])

    def test_existing_report_never_adopted_or_overwritten(self):
        owned = self.session().__enter__()
        self.stopped_run(owned)
        foreign = self.run / "report.json"
        foreign.write_bytes(b"foreign")
        self.stopped("AUTOPILOT_UNLISTED_FILE", owned.close)
        self.assertEqual(foreign.read_bytes(), b"foreign")
        self.assertTrue(owned.run_lease.path.exists())
        self.assertFalse((self.run / ap.RunClosure.RELEASE).exists())
        self.assertFalse(self.inspect_close(owned)["finalized"])

    def test_report_destination_race_keeps_foreign_bytes(self):
        owned = self.session().__enter__()
        self.stopped_run(owned)
        rename = ap.os.rename
        def raced(src, dst):
            if Path(dst).name == "report.json":
                Path(dst).write_bytes(b"foreign race")
            return rename(src, dst)
        with mock.patch.object(ap.os, "rename", side_effect=raced), self.assertRaises(FileExistsError):
            owned.close()
        self.assertEqual((self.run / "report.json").read_bytes(), b"foreign race")
        self.assertTrue(owned.run_lease.path.exists())

    def test_report_limit_and_reservation_precede_release_and_first_claim(self):
        owned = self.session()
        cap = 2 * ap.RUN_LIMIT + len(ap.RUN_MARKER_BYTES) + len(owned.run_lease.raw) + 2 * ap.RunClosure.LIMIT
        owned.p.policy[1]["caps"]["disk_bytes"] = cap
        with mock.patch.object(owned, "bindings"):
            self.stopped("CAP_REACHED", owned.__enter__)
        self.assertEqual(tree(self.run), [])

    def test_budget_report_names_totals_without_dropping_candidates(self):
        for mid in (1, 2, 3):
            self.add(mid)
        original = ap.planning_request
        def limited(*args, **kwargs):
            req = original(*args, **kwargs)
            req["budgets"]["disk_mib"] = 2
            return req
        with self.session() as owned:
            with mock.patch.object(ap, "planning_request", side_effect=limited):
                self.stopped("OVER_BUDGET", self.driver_for(owned).run)
        doc = self.report()
        self.assertEqual(doc["over_budget"], [{"key": "disk_mib", "total": 3, "budget": 2}])
        self.assertEqual(doc["selected"], ["nexus.1.10", "nexus.2.20", "nexus.3.30"])
        self.assertEqual(doc["excluded_candidates"], [])
        self.assertEqual([s for s, _ in self.dispatches], ["hardware"])

    def test_save_change_during_release_is_in_report_not_old_pass(self):
        self.configure_baseline()
        with self.session() as owned:
            self.stopped_run(owned)
            release = owned.lease.release
            def changed():
                release()
                self.save.write_bytes(b"synthetic change")
            with mock.patch.object(owned.lease, "release", side_effect=changed):
                owned.close()
        doc = self.report()
        self.assertEqual(doc["formal_saves"]["status"], "CHANGED")
        self.assertEqual(doc["result"]["classification"]["reason"], "FACT:formal_save_changed")
        self.assertEqual(doc["result"]["terminal"], "HARD_STOP")
        self.assertTrue(any(r["status"] == "PASS" for r in doc["protection_observations"]))

    def test_publication_limit_does_not_release_or_mutate_terminal_counters(self):
        owned = self.session().__enter__()
        self.stopped_run(owned)
        raw = (self.run / "run.json").read_bytes()
        with mock.patch.object(ap.TerminalReport, "render", return_value=b"x" * (ap.TerminalReport.LIMIT + 1)):
            self.stopped("AUTOPILOT_REPORT_LIMIT", owned.close)
        self.assertEqual((self.run / "run.json").read_bytes(), raw)
        self.assertTrue(owned.run_lease.path.exists())
        self.assertFalse((self.run / "report.json").exists())

    def test_crash_between_reports_cannot_finalize_or_implicitly_continue(self):
        owned = self.session().__enter__()
        self.stopped_run(owned)
        rename = ap.os.rename
        def crash(src, dst):
            rename(src, dst)
            if Path(dst).name == "report.json":
                raise KeyboardInterrupt()
        with mock.patch.object(ap.os, "rename", side_effect=crash), self.assertRaises(KeyboardInterrupt):
            owned.close()
        self.assertTrue((self.run / "report.json").exists())
        self.assertFalse((self.run / "REPORT.md").exists())
        self.assertFalse(self.inspect_close(owned)["finalized"])
        outcome = ap.ResumeInspection.inspect(self.run, owned.p.snapshot, owned.p.policy, owned.p.inputs)
        self.assertEqual(outcome["code"], "HARD_STOP_INTERRUPTED")
        self.assertFalse(outcome["eligible"])

    def test_r7_failed_release_intent_keeps_hash_bound_reports_and_interrupted_status(self):
        owned = self.session().__enter__()
        self.stopped_run(owned)
        replace, calls = ap.os.replace, []
        def failed(src, dst):
            if Path(dst).name == ap.RunClosure.NAME:
                calls.append(True)
                if len(calls) == 4:
                    raise PermissionError("synthetic release intent replace failure")
            return replace(src, dst)
        with mock.patch.object(ap.os, "replace", side_effect=failed), self.assertRaises(PermissionError):
            owned.close()
        self.assertEqual([e["phase"] for e in self.closure()["events"]],
                         ["PREPARED", "TARGET_RELEASE_INTENT", "TARGET_RELEASED", "FAILED"])
        self.assertEqual([r["path"] for r in self.closure()["reports"]], ["report.json", "REPORT.md"])
        before = tree(self.root)
        result = self.inspect_close(owned)
        self.assertEqual((result["finalized"], result["phase"]), (False, "FAILED"))
        status = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170")
        self.assertEqual((status["code"], status["exit"]), ("HARD_STOP_INTERRUPTED", 1))
        self.assertIn("new trial label", status["next_action"])
        self.assertFalse(owned.lease.path.exists())
        self.assertNotIn(ap.TargetOwnership.LOCK_GUIDANCE, status["next_action"])
        self.assertNotIn(ap.TargetOwnership.LOCK_GUIDANCE, status["report"]["next_action"])
        self.assertEqual(tree(self.root), before)
        self.assertTrue(owned.run_lease.path.exists())
        self.assertFalse((self.run / ap.RunClosure.RELEASE).exists())
        (self.run / "REPORT.md").write_bytes(b"changed conditional report")
        self.stopped("AUTOPILOT_FILE_CHANGED", lambda: self.inspect_close(owned))

    def test_r7_missing_or_changed_listed_reports_refuse_readonly_with_file_changed(self):
        with self.session() as owned:
            self.stopped_run(owned)
        for name in ("report.json", "REPORT.md"):
            path = self.run / name
            original = path.read_bytes()
            for mode in ("missing", "changed"):
                with self.subTest(name=name, mode=mode):
                    if mode == "missing":
                        path.unlink()
                    else:
                        path.write_bytes(original + b"changed")
                    before = tree(self.root)
                    result = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170",
                                              report=self.root / "never-written.json")
                    self.assertEqual((result["code"], result["terminal"], result["exit"]),
                                     ("AUTOPILOT_FILE_CHANGED", "HARD_STOP", 1))
                    self.assertEqual(tree(self.root), before)
                    path.write_bytes(original)
        self.assertTrue(self.inspect_close(owned)["finalized"])

    def test_release_failure_keeps_reports_conditional_and_closure_authoritative(self):
        owned = self.session().__enter__()
        self.stopped_run(owned)
        rename = ap.os.rename
        def fail(src, dst):
            if Path(dst).name == ap.RunClosure.RELEASE:
                raise OSError("synthetic release failure")
            return rename(src, dst)
        with mock.patch.object(ap.os, "rename", side_effect=fail), self.assertRaises(OSError):
            owned.close()
        result = self.inspect_close(owned)
        self.assertEqual((result["finalized"], result["terminal"]), (False, "HARD_STOP"))
        self.assertEqual(self.report()["result"]["terminal"], "STOPPED")
        self.assertEqual(self.report()["finalization"], ap.TerminalReport.CONDITIONAL)


class ResumeInspectionTests(ProtectionFixture):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(pipeline.autonomy, "load_consent", return_value={"consent_sha256": "c" * 64})
        patch.start()
        self.addCleanup(patch.stop)

    session = TerminalReportTests.session
    observe = OwnedSessionTests.observe
    driver_for = OwnedSessionTests.driver_for
    stopped_run = RunClosureTests.stopped_run

    def inspect_resume(self, owned):
        return ap.ResumeInspection.inspect(self.run, owned.p.snapshot, owned.p.policy, owned.p.inputs)

    def test_r7_present_live_claim_status_has_wait_or_interrupted_caveat(self):
        with self.session() as owned:
            RunClosureTests.claim_target(self, owned)
            before = tree(self.root)
            status = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170")
            self.assertEqual((status["code"], status["exit"]), ("HARD_STOP_INTERRUPTED", 1))
            caveat = "if another autopilot process is still running this run, wait for it to finish; otherwise the run was interrupted and is final"
            self.assertIn(caveat, status["report"]["next_action"])
            self.assertIn(caveat, status["next_action"])
            self.assertEqual(tree(self.root), before)
            owned.run_lease.verify()
            owned.lease.verify_lock()
            self.stopped_run(owned)

    def test_r7_interrupted_lock_guidance_and_next_fresh_run_name_retained_lock(self):
        owned = self.session()
        with self.assertRaises(KeyboardInterrupt), owned:
            RunClosureTests.claim_target(self, owned)
            raise KeyboardInterrupt()
        before = tree(self.root)
        status = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170")
        guidance = status["report"]["next_action"]
        self.assertIn("modops/new-installs/.install-new-modlist.lock", guidance)
        self.assertIn("AUTOPILOT_TARGET_LOCKED", guidance)
        self.assertIn("autopilot never removes it", guidance)
        self.assertIn("no autopilot or installer is running", guidance)
        self.assertEqual(tree(self.root), before)
        new_run = self.root / "new-run"
        result = ap.run_downloads(new_run, self.downloads, self.mo2, "New trial", "1.6.1170")
        self.assertEqual((result["terminal"], result["exit"], result["code"], result["finalized"]),
                         ("DEFER", 4, "AUTOPILOT_TARGET_LOCKED", True))
        report = json.loads((new_run / "report.json").read_bytes())
        for text in (result["next_action"], report["next_action"], (new_run / "REPORT.md").read_text()):
            self.assertIn("modops/new-installs/.install-new-modlist.lock", text)
            self.assertIn("autopilot never removes it", text)
            self.assertIn("no autopilot or installer is running", text)
        self.assertEqual(owned.lease.path.read_bytes(), owned.lease.raw)
        self.assertTrue(owned.run_lease.path.exists())
        self.assertFalse((new_run / ap.RunOwnership.NAME).exists())
        before = tree(self.root)
        status = ap.run_downloads(new_run, self.downloads, self.mo2, "New trial", "1.6.1170")
        self.assertIn("modops/new-installs/.install-new-modlist.lock", status["next_action"])
        self.assertEqual(tree(self.root), before)

    def r7_locked_run_with_closure_change(self, change):
        self.configure_baseline()
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        lock = self.mo2 / "modops/new-installs" / modops.NI_LOCK
        lock.parent.mkdir(parents=True)
        lock.write_bytes(b"synthetic foreign target claim")
        protection = ap.RunClosure.protection
        calls = []
        def changed(closure):
            calls.append(True)
            if len(calls) == 1:
                if change == "STOPPED":
                    (self.run / "STOP").write_bytes(b"synthetic STOP during closure")
                else:
                    self.save.write_bytes(b"synthetic changed save during closure")
            return protection(closure)
        with mock.patch.object(ap.RunClosure, "protection", changed), \
                mock.patch.object(modops, "main", side_effect=AssertionError("no product dispatch")):
            result = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170")
        self.assertEqual(len(calls), 2)
        self.assertTrue(result["finalized"])
        self.assertEqual((result["terminal"], result["exit"]), (change, 3 if change == "STOPPED" else 1))
        if change == "HARD_STOP":
            self.assertEqual(result["code"], "AUTOPILOT_SAFETY_FACT")
            self.assertEqual(result["classification"]["reason"], "FACT:formal_save_changed")
            self.assertEqual(result["formal_saves"]["status"], "CHANGED")
        doc = ap.RunJournal.inspect(self.run, pipeline.autonomy.status(), self.policy, self.inputs)
        self.assertEqual((doc["terminal"], doc["outcomes"][-1]["code"]), ("DEFER", "AUTOPILOT_TARGET_LOCKED"))
        self.assertNotIn("AUTOPILOT_TARGET_LOCKED", ap.ResumeInspection.DEFER_CODES)
        self.assertEqual(lock.read_bytes(), b"synthetic foreign target claim")
        self.assertFalse((self.run / ap.RunOwnership.NAME).exists())
        self.assertTrue((self.run / ap.RunClosure.RELEASE).is_file())
        report = json.loads((self.run / "report.json").read_bytes())
        self.assertEqual(report["result"]["terminal"], change)
        self.assertIn('"terminal": "' + change + '"', (self.run / "REPORT.md").read_text(encoding="utf-8"))
        before = tree(self.root)
        with mock.patch.object(modops, "main", side_effect=AssertionError("status must not dispatch")):
            status = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170")
        self.assertEqual((status["terminal"], status["recorded_terminal"], status["code"], status["exit"]),
                         (change, change, "AUTOPILOT_RUN_EXISTS", 3))
        self.assertEqual(status["report_path"], str(self.run / "REPORT.md"))
        self.assertEqual(tree(self.root), before)

    def test_r7_locked_run_status_uses_closure_stop_not_journal_defer(self):
        self.r7_locked_run_with_closure_change("STOPPED")

    def test_r7_locked_run_status_uses_closure_safety_fact_not_journal_defer(self):
        self.r7_locked_run_with_closure_change("HARD_STOP")

    def test_every_active_stage_is_final_and_read_only_including_old_replay_safe_stages(self):
        owned = self.session().__enter__()
        self.observe(owned)
        # Generate each active-stage input independently; no inspector claims it.
        for stage in sorted(ap.RUN_STAGES):
            with self.subTest(stage=stage):
                saved = owned.j._head
                owned.j.begin(stage)
                before = tree(self.run), tree(self.mo2)
                with mock.patch.object(modops, "main", side_effect=AssertionError("no probe/replay")):
                    out = self.inspect_resume(owned)
                self.assertEqual((out["action"], out["terminal"], out["code"]), ("FINAL", "HARD_STOP_INTERRUPTED", "HARD_STOP_INTERRUPTED"))
                self.assertEqual(out["classification"]["reason"], "FACT:intent_ambiguous")
                self.assertFalse(out["eligible"])
                self.assertEqual(out["report"]["install_probe"], "NOT_RUN")
                self.assertEqual(out["report"]["formal_saves"]["status"], "UNVERIFIED")
                self.assertIn("new trial label", out["report"]["next_action"])
                self.assertEqual((tree(self.run), tree(self.mo2)), before)
                # Test-only restoration to generate the next independent input.
                (self.run / "run.json").write_bytes(saved)
                owned.j._head, owned.j.state = saved, json.loads(saved)
                owned.j.artifacts.files, owned.j.artifacts.counters = owned.j.state["files"], owned.j.state["counters"]

    def test_interrupted_transport_reports_persisted_minimum_without_fresh_budget(self):
        self.add()
        owned = self.session()
        def interrupted(*args, **kwargs):
            raise KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            with owned:
                driver = self.driver_for(owned)
                driver.adapter.query_once = interrupted
                driver.run()
        before = tree(self.run), tree(self.mo2)
        out = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170")
        self.assertEqual(out["terminal"], "HARD_STOP_INTERRUPTED")
        self.assertEqual(out["counters"]["network_requests"], 1)
        self.assertEqual(out["counters"]["network_bytes"], 0)
        self.assertEqual(out["report"]["accounting"], "at least 1 requests; bytes of an interrupted attempt unknown")
        self.assertEqual((tree(self.run), tree(self.mo2)), before)
        self.assertFalse((self.run / "report.json").exists())

    def test_clean_stopped_is_status_only_and_requires_a_new_run(self):
        with self.session() as owned:
            self.stopped_run(owned)
        before = tree(self.run), tree(self.mo2)
        out = self.inspect_resume(owned)
        self.assertEqual(out["action"], "CLEAN_BOUNDARY")
        self.assertTrue(out["eligible"])
        self.assertFalse(out["authorizes_execution"])
        result = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170")
        self.assertEqual(result["code"], "AUTOPILOT_RUN_EXISTS")
        self.assertEqual((tree(self.run), tree(self.mo2)), before)

    def test_clean_lookup_defer_is_eligible_without_repeating_network(self):
        self.add()
        with self.session() as owned:
            driver = self.driver_for(owned)
            def limited(*args, **kwargs):
                error = modops.ModopsError("NEXUS_RATE_LIMIT", "synthetic")
                error.response_bytes = 7
                raise error
            driver.adapter.query_once = limited
            self.stopped("LOOKUP_FAILED", driver.run)
        before = tree(self.run), tree(self.mo2)
        out = self.inspect_resume(owned)
        self.assertTrue(out["eligible"])
        self.assertEqual(out["counters"]["network_requests"], 1)
        self.assertEqual(out["counters"]["network_bytes"], 7)
        self.assertEqual((tree(self.run), tree(self.mo2)), before)

    def test_final_terminals_never_become_resume_candidates(self):
        with self.session() as owned:
            self.observe(owned)
            error = owned.j.seal(ap.Stop("ORIGINAL"), completion_check=owned.completion)
            self.assertEqual(error.code, "ORIGINAL")
        out = self.inspect_resume(owned)
        self.assertEqual((out["eligible"], out["code"]), (False, "AUTOPILOT_FINAL"))

    def test_closure_stop_after_audit_cannot_resume_completed_trial(self):
        self.add()
        with self.session() as owned:
            self.driver_for(owned).run()
            (self.run / "STOP").write_bytes(b"")
        self.assertEqual(owned.result["terminal"], "STOPPED")
        self.assertEqual(self.inspect_resume(owned)["code"], "AUTOPILOT_FINAL")

    def test_real_torn_install_is_final_without_probe_execute_or_claim_recovery(self):
        self.add()
        owned = self.session()
        with self.assertRaises(KeyboardInterrupt):
            with owned:
                driver = self.driver_for(owned)
                with mock.patch.object(modops, "ni_stage", side_effect=KeyboardInterrupt()), mock.patch.object(modops, "ni_after_failure"):
                    driver.run()
        run = self.inspect_journal()
        self.assertEqual(run["active"]["stage"], "install")
        manifest = next(r for r in run["active"]["inputs"] if r["path"].endswith("/manifest.json"))
        self.assertEqual(ap.digest((self.run / manifest["path"]).read_bytes()), manifest["sha256"])
        before = tree(self.run), tree(self.mo2)
        with mock.patch.object(modops, "main", side_effect=AssertionError("no backend dispatch")):
            result = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170")
        self.assertEqual(result["code"], "HARD_STOP_INTERRUPTED")
        self.assertEqual(result["counters"], run["counters"])
        self.assertEqual((tree(self.run), tree(self.mo2)), before)
        self.assertTrue(owned.run_lease.path.exists())
        self.assertTrue(owned.lease.path.exists())

    def test_real_committed_install_still_never_continues_to_audit_on_interruption(self):
        self.add()
        owned = self.session()
        def interrupt_after_install(argv):
            try:
                return modops.main(argv)
            finally:
                if "install-new-modlist" in argv:
                    raise KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            with owned:
                self.driver_for(owned, main=interrupt_after_install).run()
        run = self.inspect_journal()
        self.assertEqual(run["active"]["stage"], "install")
        receipt = owned.lease.bound["root"] / "receipt.json"
        self.assertEqual(json.loads(receipt.read_bytes())["status"], "COMPLETE")
        before = tree(self.run), tree(self.mo2)
        with mock.patch.object(modops, "main", side_effect=AssertionError("no replay/probe/audit")):
            result = self.inspect_resume(owned)
        self.assertEqual(result["code"], "HARD_STOP_INTERRUPTED")
        self.assertFalse(result["eligible"])
        self.assertEqual(result["report"]["install_probe"], "NOT_RUN")
        self.assertEqual((tree(self.run), tree(self.mo2)), before)

    def test_actual_tools_refusal_is_clean_boundary_not_interrupted_install(self):
        self.add()
        with self.session() as owned:
            driver = self.driver_for(owned)
            def tools(*args, **kwargs):
                if owned.j.state["active"]["stage"] == "install":
                    raise modops.ModopsError("TOOLS_RUNNING", "synthetic")
            with mock.patch.object(modops, "require_tools_closed", side_effect=tools):
                self.stopped("TOOLS_RUNNING", driver.run)
        out = self.inspect_resume(owned)
        self.assertTrue(out["eligible"])
        self.assertFalse(out["authorizes_execution"])
        self.assertIsNone(owned.j.state["active"])
        self.assertEqual(owned.j.state["outcomes"][-1]["exit"], 1)

    def test_consent_and_listed_drift_refuse_before_status_decision(self):
        with self.session() as owned:
            self.stopped_run(owned)
        snapshot = dict(owned.p.snapshot, consent_sha256="d" * 64)
        self.stopped("AUTOPILOT_INPUTS_CHANGED", lambda: ap.ResumeInspection.inspect(self.run, snapshot, owned.p.policy, owned.p.inputs))
        record = owned.j.state["files"][0]
        (self.run / record["path"]).write_bytes(b"changed")
        self.stopped("AUTOPILOT_FILE_CHANGED", lambda: self.inspect_resume(owned))


class ProductTests(ProtectionFixture):
    """R6 fresh-run/CLI gaps; one class-prepared full pipeline, no live services."""
    session = TerminalReportTests.session
    observe = OwnedSessionTests.observe
    driver_for = OwnedSessionTests.driver_for
    stopped_run = RunClosureTests.stopped_run

    def setUp(self):
        super().setUp()
        patch = mock.patch.object(pipeline.autonomy, "load_consent", return_value={"consent_sha256": "c" * 64})
        patch.start()
        self.addCleanup(patch.stop)

    def cli(self, argv):
        with mock.patch("sys.stdout", new_callable=io.StringIO) as stdout, \
                mock.patch("sys.stderr", new_callable=io.StringIO) as stderr, self.assertRaises(SystemExit) as exit:
            modops.main(argv)
        return exit.exception.code, stdout.getvalue(), stderr.getvalue()

    def argv(self, **options):
        values = dict(run=self.run, downloads=self.downloads, **{"target-mo2": self.mo2}, trial="Synthetic", runtime="1.6.1170")
        values.update(options)
        return ["autopilot", *[word for key, value in values.items() for word in ("--" + key, str(value))]]

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from test_modops_autonomy_supply import runner
        f = cls()
        f.class_fixture = True
        f.setUp()
        try:
            f.add()
            f.configure_baseline()
            f.summary = f.root / "summary.json"
            f.defer_summary = f.root / "deferred.summary.json"
            f.first_run = f.run
            f.protected_before = tree(f.downloads), tree(f.saves), tree(f.mo2 / "profiles/Existing"), tree(f.game_data)
            before = tree(f.root)
            f.process.return_value.stdout = '"ModOrganizer.exe","888","Console","1","100 K"\n'
            f.deferred = f.cli(f.argv(report=f.defer_summary))
            f.assertEqual(f.deferred[0], 4, f.deferred)
            # Owner activity here is inside inspect, before a complete protected
            # set: R2 keeps this refusal unguarded and strictly write-free.
            f.assertFalse(f.defer_summary.exists())
            f.assertIn("AUTOPILOT_SUMMARY_UNGUARDED", f.deferred[1])
            f.assertEqual(tree(f.root), before)
            f.first_tree = tree(f.first_run)
            f.process.return_value.stdout = '"synthetic.exe","1","Console","1","0"\n'
            f.run = f.root / "new-run"
            entry = ap.run_downloads
            def selected(argv):
                if argv[0] == "select-candidates":
                    f.summary_events.append("selection")
                return modops.main(argv)
            def synthetic(*args, **kwargs):
                return entry(*args, **kwargs, query_once=f.durable_wire, wait=f.wait, runner=runner(), main=selected)
            f.summary_reservations, f.summary_events = [], []
            charge, command = ap.Artifacts.charge, ap._command
            def charged(store, size):
                before_charge = store.counters["disk_bytes"]
                value = charge(store, size)
                if size == 4096:
                    persisted = json.loads((store.root / "run.json").read_bytes())["counters"]["disk_bytes"]
                    f.summary_reservations.append((before_charge, store.counters["disk_bytes"], persisted))
                    f.summary_events.append("reserve")
                return value
            def dispatched(store, stage, *args, **kwargs):
                f.summary_events.append(stage)
                return command(store, stage, *args, **kwargs)
            with mock.patch.object(ap, "run_downloads", side_effect=synthetic), \
                    mock.patch.object(ap.Artifacts, "charge", charged), mock.patch.object(ap, "_command", side_effect=dispatched):
                f.completed = f.cli(f.argv(trial="Fresh", report=f.summary))
            f.assertEqual(f.completed[0], 0, f.completed)
            f.prepared_tree = tree(f.run), tree(f.mo2)
            cls.prepared = f
            cls.addClassCleanup(lambda: f.assertEqual((tree(f.run), tree(f.mo2)), f.prepared_tree))
        finally:
            try:
                f.known_folder_sentinel.assert_not_called()
            finally:
                if not f.doCleanups():
                    raise AssertionError("prepared product fixture cleanup failed")

    def test_run_downloads_unchanged_bound_qualification_stops_before_selector(self):
        from test_modops_autonomy_supply import runner
        supply = modops.toolkit_sibling("autonomy_supply")
        self.add()
        self.configure_baseline()
        self.process.return_value.stdout = '"synthetic.exe","1","Console","1","0"\n'
        first = self.root.resolve() / "run-20261102T010203000Z-aaaaaaaa"
        second = self.root.resolve() / "run-20261102T010204000Z-bbbbbbbb"
        spent = dict.fromkeys(supply.LEDGER_COUNTERS, 0)
        selected = []
        def dispatch(argv):
            if argv[0] == "select-candidates":
                selected.append(argv)
            return modops.main(argv)
        def refuse_first(request, prior):
            sha = ap.qualification_digest(request)
            raise ap.Stop("NOT_QUALIFIED", "NOT_QUALIFIED", 3, details={"qualification_sha256": sha})
        self.run = first
        with mock.patch.object(ap, "qualification_reentry", side_effect=refuse_first):
            initial = ap.run_downloads(first, self.downloads, self.mo2, "Previous", "1.6.1170", series_spent=spent,
                query_once=self.durable_wire, wait=self.wait, runner=runner(), main=dispatch)
        self.assertEqual((initial["terminal"], initial["exit"]), ("NOT_QUALIFIED", 3), initial)
        sha = initial["details"]["qualification_sha256"]
        transfer = {"schema": "modops.autopilot-transfer.v2", "target": str(self.mo2.resolve()), "downloads": str(self.downloads.resolve()),
                    "run_id": second.name, "series_run_id": first.name, "trial_id": "Fresh",
                    "started_utc": "2026-11-02T01:02:03.0000000Z", "spent": spent,
                    "predecessor": {"last_run_id": first.name, "last_trial_id": "Previous", "last_terminal": "NOT_QUALIFIED",
                                    "evidence_sha256": sha, "ledger": None, "handoff_sha256": None}}
        (second.parent / "transfer.json").write_bytes(ap.canonical(transfer))
        self.run = second
        result = ap.run_downloads(second, self.downloads, self.mo2, "Fresh", "1.6.1170", series_spent=spent,
            prior_qualification_sha256=sha, query_once=self.durable_wire, wait=self.wait, runner=runner(), main=dispatch)
        self.assertEqual((result["terminal"], result["exit"], result["details"]["reason"]), ("NOT_QUALIFIED", 3, "EVIDENCE_UNCHANGED"), result)
        self.assertEqual(selected, [])
        self.assertFalse((second / ap.LEDGER_REL).exists())

    def test_cli_bound_predecessor_carries_ledger_through_owned_run(self):
        from test_modops_autonomy_supply import runner
        from test_modops_acquire import FakeArtifacts
        supply = modops.toolkit_sibling("autonomy_supply")
        self.add()
        self.configure_baseline()
        self.process.return_value.stdout = '"synthetic.exe","1","Console","1","0"\n'
        self.run = self.root.resolve() / "run-20261102T010205000Z-cccccccc"
        previous = self.run.parent / "run-20261102T010204000Z-bbbbbbbb"
        spent = dict.fromkeys(supply.LEDGER_COUNTERS, 0)
        spent.update(attempts=2, exclusions=1)
        policy = modops.toolkit_sibling("autonomy").load_policy(self.root / "policy.json")
        ledger = ap.acq_ledger_open(FakeArtifacts(previous), policy, spent)
        old = ledger.path.read_bytes()
        flags = [word for key, value in spent.items() for word in ("--series-spent-" + key.replace("_", "-"), str(value))]
        triplet = ["--series-ledger", str(ledger.path), "--series-ledger-sha256", ap.digest(old), "--series-ledger-series", ledger.series]
        prior = {"last_run_id": previous.name, "last_trial_id": "Previous", "last_terminal": "DEFER", "evidence_sha256": None,
                 "ledger": {"run_id": previous.name, "series": ledger.series, "sha256": ap.digest(old), "index_sha256": None},
                 "handoff_sha256": None}
        transfer = {"schema": "modops.autopilot-transfer.v2", "target": str(self.mo2.resolve()), "downloads": str(self.downloads.resolve()),
                    "run_id": self.run.name, "series_run_id": previous.name, "trial_id": "FreshBound",
                    "started_utc": "2026-11-02T01:02:03.0000000Z", "spent": spent, "predecessor": prior}
        (self.run.parent / "transfer.json").write_bytes(ap.canonical(transfer))
        entry = ap.run_downloads
        def synthetic(*args, **kwargs):
            return entry(*args, **kwargs, query_once=self.durable_wire, wait=self.wait, runner=runner(), main=modops.main)
        with mock.patch.object(ap, "run_downloads", side_effect=synthetic):
            code, stdout, stderr = self.cli(self.argv(trial="FreshBound") + flags + triplet)
        self.assertEqual(code, 0, (stdout, stderr))
        carried = supply.AcqLedger.load(self.run / ap.LEDGER_REL)
        self.assertEqual(carried.series, ledger.series)
        self.assertEqual((carried.counters["attempts"], carried.counters["exclusions"]), (4, 1))
        self.assertEqual(ledger.path.read_bytes(), old)

    def test_mo2_defer_then_second_fresh_run_completes_without_touching_first(self):
        f = self.prepared
        self.assertIn("NO_OBSERVATION_OWNER_ACTIVE", f.deferred[1])
        self.assertIn("TRIAL_INSTALLED_AUDITED", f.completed[1])
        self.assertIn(str(f.run / "REPORT.md"), f.completed[1])
        self.assertEqual(tree(f.first_run), f.first_tree)
        self.assertEqual((tree(f.downloads), tree(f.saves), tree(f.mo2 / "profiles/Existing"), tree(f.game_data)), f.protected_before)
        doc = json.loads((f.run / "run.json").read_bytes())
        self.assertEqual(doc["inputs"]["trial"], "Fresh")
        self.assertFalse((f.run / ap.RunOwnership.NAME).exists())
        self.assertTrue((f.run / ap.RunClosure.RELEASE).exists())

    def test_optional_summary_is_redacted_reserved_and_not_a_runtime_claim(self):
        f = self.prepared
        raw = f.summary.read_bytes()
        summary = json.loads(raw)
        self.assertEqual(raw, ap.canonical(summary_v2("FINAL", "TRIAL_INSTALLED_AUDITED", 0,
                         "TRIAL_INSTALLED_AUDITED", formal="PASS", source="checkout")))
        self.assertEqual(summary["schema"], "modops.autopilot-summary.v2")
        self.assertEqual((summary["terminal"], summary["exit"], summary["finalized"]), ("TRIAL_INSTALLED_AUDITED", 0, True))
        self.assertEqual(summary["runtime"], "NOT_RUN")
        self.assertEqual(summary["honesty"], ap.TerminalReport.HONESTY)
        self.assertEqual(set(summary), {"schema", "honesty", "phase", "terminal", "recorded_terminal", "exit", "code",
                                        "runtime", "finalized", "run_reusable", "details", "formal_saves", "formal_baseline_source"})
        for value in summary.values():
            self.assertNotIn(ap.os.path.normcase(str(f.root)), ap.os.path.normcase(str(value)))
        self.assertNotIn(json.dumps(str(f.root))[1:-1], raw.decode())
        self.assertLessEqual(len(raw), 4096)
        self.assertEqual(len(f.summary_reservations), 1)
        before_charge, after_charge, persisted = f.summary_reservations[0]
        self.assertEqual(after_charge - before_charge, 4096)
        self.assertEqual(persisted, after_charge)
        self.assertGreaterEqual(json.loads((f.run / "run.json").read_bytes())["counters"]["disk_bytes"], persisted)
        self.assertEqual(f.summary_events, ["reserve", "hardware", "selection", "acquire", "install", "audit"])
        path = self.root / "existing.summary.json"
        before, prepared_before = tree(self.root), tree(f.root)
        with mock.patch.object(ap.OwnedSession, "__init__", side_effect=AssertionError("status cannot claim")):
            result = ap.run_downloads(f.run, f.downloads, f.mo2, "Fresh", "1.6.1170", report=path)
        self.assertEqual((result["code"], result["exit"], result["recorded_terminal"]), ("AUTOPILOT_RUN_EXISTS", 3, "TRIAL_INSTALLED_AUDITED"))
        self.assertEqual(path.read_bytes(), ap.canonical(summary_v2("EXISTING", None, 3, "AUTOPILOT_RUN_EXISTS",
                         recorded="TRIAL_INSTALLED_AUDITED", formal="UNVERIFIED", source="checkout")))
        self.assertEqual([r for r in tree(self.root) if r[0] != path.name], before)
        self.assertEqual(tree(f.root), prepared_before)

    def test_r7_summary_failure_preserves_finalized_terminal_and_cli_warning(self):
        from test_modops_autonomy_supply import runner
        self.add()
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        destination, run_driver = ap.summary_destination, ap.DownloadsDriver.run
        for terminal, code, exit_code in (("ROLLBACK_FAILED", "ROLLBACK_FAILED", 5),
                                         ("DEFER", "NO_OBSERVATION_OWNER_ACTIVE", 4),
                                         ("STOPPED", "STOPPED", 3),
                                         ("TRIAL_INSTALLED_AUDITED", "TRIAL_INSTALLED_AUDITED", 0)):
            with self.subTest(terminal=terminal):
                self.run = self.root / terminal
                summary_path = self.root / (terminal + ".json")
                sealed, returned = [], []
                def refuse(driver):
                    if exit_code == 0:
                        return run_driver(driver)
                    raise driver.j.seal(ap.Stop(code, terminal, exit_code), completion_check=driver.completion_check)
                def failing_summary(preflight, text):
                    publish = destination(preflight, text)
                    def fail(result):
                        sealed.append(copy.deepcopy(result))
                        if exit_code == 0:
                            with mock.patch.object(ap, "_read_created", return_value=b"synthetic read-back mismatch"):
                                publish(result)
                        else:
                            with mock.patch.object(ap.os, "fsync", side_effect=OSError("synthetic summary fsync")):
                                publish(result)
                    return fail
                entry = ap.run_downloads
                def captured(*args, **kwargs):
                    result = entry(*args, **kwargs, query_once=self.durable_wire, wait=self.wait, runner=runner())
                    returned.append(result)
                    return result
                with mock.patch.object(ap.DownloadsDriver, "run", refuse), \
                        mock.patch.object(ap, "summary_destination", side_effect=failing_summary), \
                        mock.patch.object(ap, "run_downloads", side_effect=captured):
                    cli = self.cli(self.argv(report=summary_path))
                self.assertEqual(cli[0], exit_code, cli)
                self.assertEqual(len(sealed), 1)
                result = returned[0]
                for key in ("terminal", "exit", "code", "finalized", "phase", "classification", "formal_saves", "report_path"):
                    self.assertEqual(result[key], sealed[0][key], key)
                self.assertTrue(result["finalized"])
                summary_code = "AUTOPILOT_FILE_CHANGED" if exit_code == 0 else "AUTOPILOT_REPORT_WRITE_FAILED"
                self.assertEqual((result["summary"], result["summary_error"]), ("NOT_WRITTEN", summary_code))
                self.assertIn("warning: summary NOT_WRITTEN: " + summary_code, cli[1])
                report = json.loads((self.run / "report.json").read_bytes())
                self.assertEqual((report["result"]["terminal"], report["result"]["exit"]), (terminal, exit_code))
                self.assertTrue((self.run / ap.RunClosure.RELEASE).exists())
                self.assertFalse((self.run / ap.RunOwnership.NAME).exists())
                if terminal in ("DEFER", "STOPPED"):
                    self.assertEqual(result["next_action"], ap.TerminalReport.NEW_RUN)

    def test_r7_preflight_refusal_advice_has_no_nonexistent_trial_or_audit(self):
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        self.run = self.root / "absent-run"
        for mode in ("owner", "stop"):
            with self.subTest(mode=mode):
                if mode == "owner":
                    self.process.return_value.stdout = '"ModOrganizer.exe","888","Console","1","100 K"\n'
                else:
                    self.process.return_value.stdout = '"synthetic.exe","1","Console","1","0"\n'
                    stop = self.local / "SkyrimModOps/autopilot.stop"
                    stop.parent.mkdir(parents=True, exist_ok=True)
                    stop.write_bytes(b"synthetic stop only")
                before = tree(self.root)
                result = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170")
                self.assertEqual(result["exit"], 4 if mode == "owner" else 3)
                self.assertFalse(result["finalized"])
                self.assertFalse(self.run.exists())
                self.assertEqual(tree(self.root), before)
                self.assertIn("Nothing was written", result["next_action"])
                self.assertIn("run again", result["next_action"])
                self.assertNotIn("trial", result["next_action"])
                self.assertNotIn("audit-new-trial", result["next_action"])
                self.assertIn("tools" if mode == "owner" else "STOP", result["next_action"])

    def test_r8_enter_refusal_advice_has_no_nonexistent_trial_or_audit(self):
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        stop = self.local / "SkyrimModOps/autopilot.stop"
        stop.parent.mkdir(parents=True, exist_ok=True)
        for point, cls, name in (("bindings", ap.OwnedSession, "bindings"),
                                 ("acquire", ap.RunOwnership, "acquire"),
                                 ("create", ap.RunJournal, "create")):
            for mode in ("owner", "stop"):
                with self.subTest(point=point, mode=mode):
                    self.run = self.root / (point + "-" + mode)
                    self.process.return_value.stdout = '"synthetic.exe","1","Console","1","0"\n'
                    stop.unlink(missing_ok=True)
                    original, calls = getattr(cls, name), []
                    before = tree(self.root)
                    def refuse(*args, **kwargs):
                        calls.append(True)
                        if mode == "owner":
                            self.process.return_value.stdout = '"ModOrganizer.exe","888","Console","1","100 K"\n'
                        else:
                            stop.write_bytes(b"synthetic stop only")
                        return original(*args, **kwargs)
                    with mock.patch.object(cls, name, side_effect=refuse) if point == "create" else mock.patch.object(cls, name, refuse):
                        result = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170")
                    self.assertEqual(calls, [True])
                    self.assertEqual(result["exit"], 4 if mode == "owner" else 3)
                    self.assertFalse(result["finalized"])
                    self.assertFalse((self.run / ap.RUN_MARKER).exists())
                    self.assertFalse((self.run / "run.json").exists())
                    self.assertFalse((self.run / ap.RunOwnership.NAME).exists())
                    if point == "create":
                        self.assertTrue(self.run.is_dir())
                        self.assertEqual(list(self.run.iterdir()), [])
                        self.run.rmdir()  # only the empty synthetic directory created in this case
                    else:
                        self.assertFalse(self.run.exists())
                    stop.unlink(missing_ok=True)
                    self.assertEqual(tree(self.root), before)
                    self.assertIn("run again", result["next_action"])
                    self.assertNotIn("trial", result["next_action"])
                    self.assertNotIn("audit-new-trial", result["next_action"])
                    self.assertIn("tools" if mode == "owner" else "STOP", result["next_action"])
                    self.process.return_value.stdout = '"synthetic.exe","1","Console","1","0"\n'
                    self.inspect_preflight()  # the same empty --run remains usable

    def test_existing_finished_cli_status_is_read_only(self):
        f = self.prepared
        before, outside_before = tree(f.root), tree(self.root)
        path = self.root / "cli-existing.summary.json"
        result = self.cli(f.argv(trial="Fresh", report=path))
        self.assertEqual(result[0], 3, result)
        self.assertIn("AUTOPILOT_RUN_EXISTS", result[1])
        self.assertIn("TRIAL_INSTALLED_AUDITED", result[1])
        self.assertIn("new trial label", result[1])
        self.assertEqual(tree(f.root), before)
        self.assertEqual([r for r in tree(self.root) if r[0] != path.name], outside_before)
        self.assertEqual(path.read_bytes(), ap.canonical(summary_v2("EXISTING", None, 3, "AUTOPILOT_RUN_EXISTS",
                         recorded="TRIAL_INSTALLED_AUDITED", formal="UNVERIFIED", source="checkout")))

    def test_parser_exact_options_default_runtime_and_exit_mapping(self):
        for code in (0, 1, 3, 4, 5):
            with self.subTest(code=code), mock.patch.object(ap, "run_downloads", return_value={
                    "terminal": "SYNTHETIC", "code": "SYNTHETIC_CODE", "exit": code, "report_path": "REPORT.md"}) as call:
                args = self.argv(report=self.root / "not-written.json")
                result = self.cli(args)
                self.assertEqual(result[0], code)
                self.assertIn("SYNTHETIC: SYNTHETIC_CODE; report: REPORT.md", result[1])
                call.assert_called_once_with(str(self.run), str(self.downloads), str(self.mo2), "Synthetic", "1.6.1170",
                                             report=str(self.root / "not-written.json"))
        with mock.patch.object(ap, "run_downloads", return_value={"terminal": "SYNTHETIC", "code": "X", "exit": 0}) as call:
            self.assertEqual(self.cli(self.argv()[:-2])[0], 0)
            self.assertEqual(call.call_args.args[-1], "1.7.104")
        self.assertFalse((self.root / "not-written.json").exists())
        with mock.patch.object(ap, "run_downloads", side_effect=AssertionError("invalid usage must not execute")):
            for extra in (["--resume"], ["--execute"], ["--offline"], ["--enable"], ["--runt", "1.6.1170"]):
                self.assertEqual(self.cli(self.argv() + extra)[0], 2, extra)
            self.assertEqual(self.cli(self.argv(runtime="unknown"))[0], 2)
            for missing in ("--run", "--downloads", "--target-mo2", "--trial"):
                args = self.argv()
                at = args.index(missing)
                del args[at:at + 2]
                self.assertEqual(self.cli(args)[0], 2, missing)
        self.assertEqual(modops._REPORTS, [])

    def test_disabled_cli_even_with_global_or_local_report_writes_nothing(self):
        before = tree(self.root)
        with mock.patch.object(pipeline.autonomy, "status", return_value={"code_paths": {}}):
            for args in (self.argv(report=self.root / "not-written.json"),
                         ["--report", str(self.root / "not-written.json"), *self.argv()]):
                result = self.cli(args)
                self.assertEqual(result[0], 3, result)
                self.assertIn("AUTONOMY_DISABLED", result[1])
                self.assertIn("network_capture", result[1])
                self.assertEqual(tree(self.root), before)

    def test_optional_report_destinations_refuse_before_any_run_write(self):
        self.configure_baseline()
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        existing = self.root / "exists.json"
        existing.write_bytes(b"do not replace")
        paths = [(existing, "AUTOPILOT_REPORT_EXISTS"), (self.root / "missing/report.json", "AUTOPILOT_PATH_UNSAFE")]
        paths += [(path, "AUTOPILOT_OUTPUT_IN_TARGET") for path in (
            self.downloads / "report.json", self.mo2 / "report.json", self.run / "other.json",
            self.toolkit / "report.json", self.saves / "summary.json")]
        for path, code in paths:
            with self.subTest(path=path):
                before = tree(self.root)
                result = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170", report=path)
                self.assertEqual(result["exit"], 1, result)
                self.assertEqual(result["code"], code, result)
                self.assertFalse(result["finalized"])
                self.assertEqual(tree(self.root), before)
        self.assertEqual(existing.read_bytes(), b"do not replace")

    def test_readable_terminals_and_exhausted_budget_map_to_existing_not_execution(self):
        (self.run / ap.RUN_MARKER).write_bytes(ap.RUN_MARKER_BYTES)
        before = tree(self.root)
        for terminal in ap.TERMINAL_EXITS:
            with self.subTest(terminal=terminal), mock.patch.object(ap.ResumeInspection, "inspect", return_value={
                    "code": "CAP_REACHED" if terminal == "CAP_REACHED" else "AUTOPILOT_FINAL",
                    "terminal": "HARD_STOP", "recorded_terminal": terminal}), \
                    mock.patch.object(ap.OwnedSession, "__init__", side_effect=AssertionError("never execute existing runs")):
                result = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170")
                self.assertEqual((result["code"], result["exit"], result["recorded_terminal"]), ("AUTOPILOT_RUN_EXISTS", 3, terminal))
                self.assertEqual(tree(self.root), before)
        for code, exit in (("AUTOPILOT_INPUTS_CHANGED", 1), ("AUTOPILOT_FILE_CHANGED", 1),
                           ("AUTOPILOT_RUN_INVALID", 1), ("AUTOPILOT_RUN_LOCKED", 4)):
            with mock.patch.object(ap.ResumeInspection, "inspect", side_effect=ap.Stop(code, "DEFER" if exit == 4 else "HARD_STOP", exit)):
                result = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170")
                self.assertEqual((result["code"], result["exit"]), (code, exit))
                self.assertEqual(tree(self.root), before)

    def test_unverifiable_closure_writes_guarded_status_but_changed_listed_file_writes_nothing(self):
        with self.session() as owned:
            self.stopped_run(owned)
        (self.run / ap.RunClosure.RELEASE).unlink()  # synthetic interrupted release
        before = tree(self.root)
        out = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170", report=self.root / "none.json")
        self.assertEqual((out["code"], out["exit"]), ("HARD_STOP_INTERRUPTED", 1))
        self.assertEqual(out["report"]["install_probe"], "NOT_RUN")
        self.assertIn("audit-new-trial", out["report"]["next_action"])
        self.assertEqual((self.root / "none.json").read_bytes(), ap.canonical(summary_v2("INTERRUPTED", None, 1,
                         "HARD_STOP_INTERRUPTED", recorded="HARD_STOP", formal="UNVERIFIED", source="none")))
        self.assertEqual([r for r in tree(self.root) if r[0] != "none.json"], before)
        (self.run / owned.j.state["files"][0]["path"]).write_bytes(b"changed")
        before = tree(self.root)
        summary = self.root / "changed.summary.json"
        out = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170", report=summary)
        self.assertEqual((out["code"], out["exit"]), ("AUTOPILOT_FILE_CHANGED", 1))
        self.assertEqual((out["summary"], out["summary_error"]), ("NOT_WRITTEN", "AUTOPILOT_SUMMARY_UNGUARDED"))
        self.assertFalse(summary.exists())
        self.assertEqual(tree(self.root), before)

    def test_stop_and_deadline_during_backend_never_start_next_stage(self):
        for mode in ("stop", "deadline"):
            with self.subTest(mode=mode):
                self.run = self.root / mode
                elapsed, commands = [100.0], []
                def backend(argv):
                    commands.append(argv)
                    try:
                        return modops.main(argv)
                    finally:
                        if mode == "stop":
                            (self.run / "STOP").write_bytes(b"")
                        else:
                            elapsed[0] += self.policy["caps"]["stage_wall_seconds"] + 1
                with mock.patch.object(ap.time, "monotonic", side_effect=lambda: elapsed[0]):
                    out = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170", main=backend)
                self.assertEqual(out["terminal"], "STOPPED" if mode == "stop" else "CAP_REACHED", out)
                self.assertTrue(out["finalized"], out)
                self.assertEqual(len(commands), 1)
                doc = json.loads((self.run / "run.json").read_bytes())
                self.assertEqual(doc["counters"]["network_requests"], 0)
                self.assertNotIn("identify", [r["stage"] for r in doc["outcomes"]])


class SummaryV2Tests(ProtectionFixture):
    launcher_baseline = BundleBaselineTests.launcher_baseline
    session = TerminalReportTests.session
    stopped_run = RunClosureTests.stopped_run
    observe = OwnedSessionTests.observe
    driver_for = OwnedSessionTests.driver_for

    def setUp(self):
        super().setUp()
        patch = mock.patch.object(pipeline.autonomy, "load_consent", return_value={"consent_sha256": "c" * 64})
        patch.start()
        self.addCleanup(patch.stop)

    def entry(self, report):
        return ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170", report=report,
                                query_once=self.durable_wire, wait=self.wait)

    def assert_summary(self, path, expected, before=None):
        self.assertEqual(path.read_bytes(), ap.canonical(expected))
        self.assertLessEqual(path.stat().st_size, 4096)
        def values(value):
            if isinstance(value, dict):
                for v in value.values():
                    yield from values(v)
            elif isinstance(value, list):
                for v in value:
                    yield from values(v)
            else:
                yield str(value)
        for value in values(json.loads(path.read_bytes())):
            self.assertNotIn(ap.os.path.normcase(str(self.root)), ap.os.path.normcase(value))
        if before is not None:
            self.assertEqual([r for r in tree(self.root) if r[0] != path.relative_to(self.root).as_posix()], before)

    def test_s33d_guarded_prerun_refusal_reuse_and_cap_matrix(self):
        p = self.root / "refused.summary.json"
        cases = [("NO_OBSERVATION_OWNER_ACTIVE", "DEFER", 4, True, None), ("STOPPED", "STOPPED", 3, True, None),
                 ("AUTOPILOT_RUN_LOCKED", "DEFER", 4, False, None),
                 ("CAP_REACHED", "CAP_REACHED", 3, False, {"bound": "disk_bytes", "limit": 1}),
                 ("FORMAL_SAVE_CHANGED", "HARD_STOP", 1, False, None),
                 ("AUTOPILOT_INTENT_AMBIGUOUS", "HARD_STOP", 1, False, None)]
        for exists in (False, True):
            for code, terminal, exit_code, reusable, details in cases:
                with self.subTest(exists=exists, code=code):
                    self.run = self.root / (code + str(exists))
                    if exists:
                        self.run.mkdir()
                    before = tree(self.root)
                    with mock.patch.object(ap.OwnedSession, "bindings", side_effect=ap.Stop(code, terminal, exit_code, details=details)):
                        result = self.entry(p)
                    self.assertEqual((result["phase"], result["code"], result["exit"], result["run_reusable"]),
                                     ("REFUSED", code, exit_code, reusable))
                    self.assert_summary(p, summary_v2("REFUSED", terminal, exit_code, code, reusable=reusable, details=details,
                                                      formal="NOT_CONFIGURED", source="none"), before)
                    p.unlink()

    def test_s33d_early_stop_inside_formal_root_writes_nothing_and_never_claims_reuse_after_safety(self):
        self.configure_baseline()
        stop = self.local / "SkyrimModOps/autopilot.stop"
        stop.parent.mkdir()
        stop.write_bytes(b"synthetic STOP before root_check")
        before, saves = tree(self.root), tree(self.saves)
        result = self.entry(self.saves / "summary.json")
        self.assertEqual((result["code"], result["exit"]), ("STOPPED", 3))
        self.assertEqual((result["summary"], result["summary_error"]), ("NOT_WRITTEN", "AUTOPILOT_SUMMARY_UNGUARDED"))
        self.assertEqual(tree(self.root), before)
        self.assertEqual(tree(self.saves), saves)
        stop.unlink()
        self.save.write_bytes(b"synthetic preflight changed formal save")
        before = tree(self.root)
        result = self.entry(self.root / "unguarded.summary.json")
        self.assertEqual((result["code"], result["exit"], result["run_reusable"]), ("FORMAL_SAVE_CHANGED", 1, False))
        self.assertEqual(result["summary_error"], "AUTOPILOT_SUMMARY_UNGUARDED")
        self.assertEqual(tree(self.root), before)

    def test_s33d_s6a_sibling_layout_all_phases_checkout_and_bundle(self):
        parent = self.local / "SkyrimModOps/autopilot"
        parent.mkdir(parents=True)
        for mode in ("bundle", "checkout"):
            with self.subTest(mode=mode):
                if mode == "checkout":
                    self.configure_baseline()
                else:
                    self.launcher_baseline()
                source = "checkout" if mode == "checkout" else "known_folder"
                self.run = parent / (mode + "-refused")
                summary = parent / (self.run.name + ".summary.json")
                before = tree(self.root)
                with mock.patch.object(ap.OwnedSession, "bindings", side_effect=ap.Stop("STOPPED", "STOPPED", 3)):
                    self.assertEqual(self.entry(summary)["exit"], 3)
                self.assert_summary(summary, summary_v2("REFUSED", "STOPPED", 3, "STOPPED", reusable=True,
                                                       formal="PASS", source=source), before)
                self.run = parent / (mode + "-final")
                summary = parent / (self.run.name + ".summary.json")
                self.assertTrue(self.entry(summary)["finalized"])
                self.assert_summary(summary, summary_v2("FINAL", "NOTHING_ELIGIBLE", 3, "NOTHING_ELIGIBLE", formal="PASS", source=source))
                for interrupted in (False, True):
                    if interrupted:
                        (self.run / ap.RunClosure.RELEASE).unlink()
                    summary = parent / (self.run.name + (".interrupted" if interrupted else ".existing") + ".summary.json")
                    before = tree(self.root)
                    with mock.patch.object(ap.FormalSaves, "verify", side_effect=AssertionError("status never rehashes saves")), \
                            mock.patch.object(pipeline.autonomy, "_roaming_appdata", side_effect=AssertionError("status never resolves baseline")):
                        result = self.entry(summary)
                    expected = (summary_v2("INTERRUPTED", None, 1, "HARD_STOP_INTERRUPTED", recorded="HARD_STOP",
                                           formal="UNVERIFIED", source=source) if interrupted else
                                summary_v2("EXISTING", None, 3, "AUTOPILOT_RUN_EXISTS", recorded="NOTHING_ELIGIBLE",
                                           formal="UNVERIFIED", source=source))
                    self.assertFalse(result["run_reusable"])
                    self.assert_summary(summary, expected, before)
    def test_s33d_bundle_baseline_folder_refuses_both_run_and_summary(self):
        self.launcher_baseline()
        parent = self.local / "SkyrimModOps/autopilot"
        parent.mkdir(parents=True)
        # The bundle baseline folder is never a launcher run/summary location.
        self.run = self.roaming / "SkyrimModOps/prohibited-run"
        before = tree(self.root)
        result = self.entry(parent / "not-written.summary.json")
        self.assertEqual(result["code"], "AUTOPILOT_ROOT_OVERLAP")
        self.assertEqual(tree(self.root), before)
        self.run = parent / "safe-run"
        result = self.entry(self.roaming / "SkyrimModOps/prohibited.summary.json")
        self.assertEqual(result["code"], "AUTOPILOT_OUTPUT_IN_TARGET")
        self.assertEqual(tree(self.root), before)

    def destinations(self):
        return [(self.root / "existing-report.json", "AUTOPILOT_REPORT_EXISTS"),
                (self.root / "missing/summary.json", "AUTOPILOT_PATH_UNSAFE"),
                *((p / "forbidden.summary.json", "AUTOPILOT_OUTPUT_IN_TARGET") for p in
                  (self.downloads, self.mo2, self.run, self.toolkit, self.saves, self.baseline.parent, self.mo2 / "mo2-downloads"))]

    def test_s33d_destination_matrix_each_summary_phase_never_writes_protected_roots(self):
        self.configure_baseline()
        (self.mo2 / "mo2-downloads").mkdir()
        with (self.mo2 / "ModOrganizer.ini").open("ab") as stream:
            stream.write(b"[Settings]\ndownload_directory=%BASE_DIR%/mo2-downloads\n")
        (self.root / "existing-report.json").write_bytes(b"never replace this file")
        p = self.inspect_preflight()
        for path, code in self.destinations():
            with self.subTest(fresh=path):
                before = tree(self.root)
                with self.assertRaises((ap.Stop, modops.ModopsError)) as caught:
                    ap.summary_destination(p, path)
                self.assertEqual(caught.exception.code, code)
                # Both would-be FINAL and journaled REFUSED paths validate this
                # destination before entering OwnedSession: no run write occurs.
                with mock.patch.object(ap.DownloadsDriver, "run", side_effect=AssertionError("must not dispatch")):
                    result = self.entry(path)
                self.assertEqual((result["code"], result["exit"]), (code, 1))
                self.assertEqual(tree(self.root), before)
        # Status paths use listed evidence, not today's live baseline or settings.
        with self.session() as owned:
            self.stopped_run(owned)
        for interrupted in (False, True):
            if interrupted:
                (self.run / ap.RunClosure.RELEASE).unlink()
            for path, code in self.destinations():
                with self.subTest(interrupted=interrupted, path=path):
                    before = tree(self.root)
                    result = self.entry(path)
                    self.assertEqual((result["code"], result["exit"]), ("HARD_STOP_INTERRUPTED", 1) if interrupted
                                     else ("AUTOPILOT_RUN_EXISTS", 3))
                    self.assertEqual((result["summary"], result["summary_error"]), ("NOT_WRITTEN", code))
                    self.assertEqual(tree(self.root), before)

    def test_s33d_existing_without_listed_preflight_writes_no_summary(self):
        with mock.patch.object(ap.PreflightEvidence, "publish", side_effect=ap.Stop("STOPPED", "STOPPED", 3)):
            result = self.entry(None)
        self.assertTrue(result["finalized"])
        before = tree(self.root)
        result = self.entry(self.root / "no-guard.summary.json")
        self.assertEqual((result["code"], result["exit"]), ("AUTOPILOT_RUN_EXISTS", 3))
        self.assertEqual(result["summary_error"], "AUTOPILOT_SUMMARY_UNGUARDED")
        self.assertEqual(tree(self.root), before)

    def test_s33d_canonical_report_is_only_an_output_for_finalized_runs(self):
        before = tree(self.root)
        with mock.patch.object(ap.OwnedSession, "bindings", side_effect=ap.Stop("STOPPED", "STOPPED", 3)):
            result = self.entry(self.run / "report.json")
        self.assertEqual((result["code"], result["exit"]), ("STOPPED", 3))
        self.assertEqual(result["summary_error"], "AUTOPILOT_REPORT_CANONICAL_ONLY_FINAL")
        self.assertEqual(tree(self.root), before)
        result = self.entry(self.run / "report.json")
        self.assertTrue(result["finalized"])
        self.assertEqual(json.loads((self.run / "report.json").read_bytes())["schema"], "modops.autopilot-report.v1")
        before = tree(self.root)
        result = self.entry(self.run / "report.json")
        self.assertEqual(result["code"], "AUTOPILOT_RUN_EXISTS")
        self.assertEqual(result["summary_error"], "AUTOPILOT_REPORT_CANONICAL_ONLY_FINAL")
        self.assertEqual(tree(self.root), before)

    def test_s33d_closed_summary_values_redact_details_and_reject_unlisted_codes(self):
        p = self.inspect_preflight()
        report = self.root / "redacted.summary.json"
        publish = ap.summary_destination(p, report)
        result = dict(summary_v2("REFUSED", "HARD_STOP", 1, "AUTOPILOT_FILE_CHANGED"),
                      details={"path": str(self.save)}, formal_saves={"status": "UNVERIFIED", "path": str(self.save),
                      "baseline_sha256": "a" * 64}, formal_baseline_source="none")
        publish(result)
        self.assert_summary(report, summary_v2("REFUSED", "HARD_STOP", 1, "AUTOPILOT_FILE_CHANGED",
                                              formal="UNVERIFIED", source="none"))
        for key, value in (("code", str(self.save)), ("code", "UNLISTED_CODE"), ("runtime", "PASS"),
                           ("formal_baseline_source", str(self.baseline)), ("run_reusable", "true")):
            path = self.root / (key + ".json")
            changed = dict(result, **{key: value})
            writer = ap.summary_destination(p, path)
            self.stopped("AUTOPILOT_SUMMARY_INVALID", lambda: writer(changed))
            self.assertFalse(path.exists())


class LauncherSummaryDriftPinTests(unittest.TestCase):
    """S6a read-only source/golden pins; never resolves a Windows user folder."""

    def test_csharp_closed_contract_copies_match_python(self):
        import re
        launcher = Path(__file__).resolve().parents[1] / "tools" / "Launcher"
        source = (launcher / "AutopilotRun.cs").read_text(encoding="utf-8")

        def strings(name):
            body = re.search(r"\b" + name + r"\s*=\s*\{(.*?)\};", source, re.S)
            self.assertIsNotNone(body, name)
            values = re.findall(r'"([^"\\]*)"', body[1])
            self.assertEqual(len(values), len(set(values)), name + " has duplicates")
            return set(values)

        self.assertEqual(re.search(r'HONESTY = "([^"\\]*)";', source)[1], ap.TerminalReport.HONESTY)
        self.assertEqual(strings("SUMMARY_CODES"), set(ap.SUMMARY_CODES))  # S5a-5 mirrored RUNTIME_CLOSURE_UNOBSERVED: the launcher's list is the whole Python list again
        self.assertFalse(any(code.startswith("RECOVERY_") for code in strings("SUMMARY_CODES")), "the recovery codes are their own table and stay out of the summary mirror")
        self.assertEqual(strings("CAP_BOUNDS"), set(ap.CAP_BOUNDS))
        self.assertEqual(strings("SUMMARY_COUNTERS"), set(ap.SUMMARY_COUNTERS))
        # Spend.TryRead maps keys to constructor positions through this array's order.
        counters = re.search(r"\bSUMMARY_COUNTERS\s*=\s*\{(.*?)\};", source, re.S)
        self.assertEqual(re.findall(r'"([^"\\]*)"', counters[1]), list(ap.SUMMARY_COUNTERS))
        # AUTO-S0 repair D7: the launcher no longer observes processes to wait for an idle PC, so it holds no copy of the guarded-tool list (the pipeline's own census is the only observer)
        self.assertNotIn("GUARDED_TOOLS", source)
        # D8: the further shared budget items it carries are the same names, in the same order, as the pipeline's
        self.assertEqual(strings("SERIES_EXTRA"), set(ap.SERIES_EXTRA))
        extra = re.search(r"\bSERIES_EXTRA\s*=\s*\{(.*?)\};", source, re.S)
        self.assertEqual(re.findall(r'"([^"\\]*)"', extra[1]), list(ap.SERIES_EXTRA))
        self.assertEqual(set(ap.LEDGER_SYNC), (strings("SUMMARY_COUNTERS") | strings("SERIES_EXTRA")) - {"disk_bytes", "stage_seconds"})
        self.assertEqual(strings("SAFETY"), set(ap.SAFETY_FACTS))
        body = re.search(r"TERMINAL_EXITS = .*?\{(.*?)\};", source, re.S)[1]
        rows = re.findall(r'\{\s*"([A-Z_]+)",\s*(\d+)\s*\}', body)
        self.assertEqual(len(rows), len(ap.TERMINAL_EXITS))
        self.assertEqual({name: int(exit_code) for name, exit_code in rows}, ap.TERMINAL_EXITS)
        # Extract the actual status tuple at the Python producer check, not a second Python copy.
        producer = ast.parse(inspect.getsource(ap.summary_document))
        statuses = [ast.literal_eval(node) for node in ast.walk(producer)
                    if isinstance(node, ast.Tuple) and all(isinstance(v, ast.Constant) for v in node.elts)
                    and any(isinstance(v, ast.Constant) and v.value == "UNVERIFIED" for v in node.elts)]
        self.assertEqual(len(statuses), 1)
        self.assertEqual(strings("FORMAL_STATUSES"), set(statuses[0]))

    def test_committed_phase_goldens_are_exact_canonical_summaries(self):
        folder = Path(__file__).resolve().parents[1] / "tools" / "Launcher" / "tests"
        for phase, terminal, exit_code, code, recorded in (
            ("FINAL", "TRIAL_INSTALLED_AUDITED", 0, "TRIAL_INSTALLED_AUDITED", None),
            ("REFUSED", "DEFER", 4, "STAGE_DEFER", None),
            ("EXISTING", None, 3, "AUTOPILOT_RUN_EXISTS", "DEFER"),
            ("INTERRUPTED", None, 1, "HARD_STOP_INTERRUPTED", "HARD_STOP"),
        ):
            with self.subTest(phase=phase):
                result = dict(phase=phase, terminal=terminal, exit=exit_code, code=code,
                              recorded_terminal=recorded, runtime="NOT_RUN", finalized=phase == "FINAL",
                              run_reusable=False, formal_saves={"status": "PASS"}, formal_baseline_source="checkout")
                self.assertEqual((folder / f"autopilot-summary-{phase}.json").read_bytes(),
                                 ap.canonical(ap.summary_document(result)))

    def test_series_v3_goldens_are_exact_canonical_summaries(self):
        # Compares bytes: a golden is never regenerated by a test. It is written once
        # from this same summary_document call and then only compared.
        folder = Path(__file__).resolve().parents[1] / "tools/Launcher/tests"
        for name, result in series_golden_results().items():
            with self.subTest(golden=name):
                expected = dict(result, schema="modops.autopilot-summary.v3")
                self.assertEqual(ap.summary_document(result, series=True), expected)
                self.assertEqual((folder / ("autopilot-summary-v3-" + name + ".json")).read_bytes(), ap.canonical(expected))

    def test_r3_launcher_docs_disclose_recovery_and_qualification(self):
        private_only.require("docs/NEW-MODLIST-LAUNCHER.md")
        root = Path(__file__).resolve().parents[1]
        for name in ("README.md", "docs/NEW-MODLIST-LAUNCHER.md"):
            text = (root / name).read_text(encoding="utf-8")
            with self.subTest(path=name, item="A28"):
                self.assertNotIn("the launcher entry are later slices", text)
            with self.subTest(path=name, item="A29"):
                self.assertIn("synthetic non-UI tests and static pins only", text)
                self.assertIn("not been exercised in a running launcher or against a real MO2", text)
            with self.subTest(path=name, item="A30"):
                self.assertIn("I have checked: no autopilot is running", text)
                self.assertIn("clears only the launcher's record", text)
            with self.subTest(path=name, item="A5/A20"):
                self.assertIn("the result comes from its summary", text)
                self.assertIn("no machine-readable result; see REPORT.md", text)

    def test_d5_docs_and_the_launcher_say_the_run_does_not_wait_for_the_owner_to_be_away_and_the_marker_reader_does_not_block_the_unlink(self):
        """Owner decision 2026-10-18 (D5 removed): the observed launch starts right after the install and audit and does not wait for the owner to be away; the launcher's
        marker reader opens with FileShare.ReadWrite | FileShare.Delete. Line wraps do not matter."""
        root = Path(__file__).resolve().parents[1]
        private_only.require("docs/AUTOMATION-STATUS.md", "docs/NEW-MODLIST-LAUNCHER.md")
        flat = lambda name: " ".join((root / name).read_text(encoding="utf-8").split())
        for name, phrases in {
                "docs/NEW-MODLIST-LAUNCHER.md": ("After the trial is installed and audited the game starts right away: the run does not wait for the PC to be idle (owner decision 2026-10-18)",
                                                "keyboard or mouse input during the roughly two minutes the game runs ends an otherwise clean run DEFER (`RUNTIME_OWNER_INTERFERED`)",
                                                "found before the run writes anything for the launch, they end it with no restore marker and nothing to restore",
                                                "found by the producer just before the game starts, after the restore marker is written, they also end it DEFER, and the run then restores the dedicated instance from its snapshot"),
                "docs/AUTOPILOT.md": ("starts the launch right away: it does not wait for you to stop using the keyboard or mouse (owner decision 2026-10-18)",
                                      "The `observed_launch` statement changed again the same day by your decision: it no longer waits for you to be away",
                                      "found before the run writes anything for the launch, that leaves no marker and nothing to restore",
                                      "found by the producer just before the game starts, after the restore marker is written, the run also ends DEFER and then restores the dedicated instance from its snapshot",
                                      # review b-1: B1-1 (the two consent statements), B1-3 (an incomplete list is not an absent one), B1-4 (a present but unusable meta value)
                                      "A consent recorded under the earlier text reads `CONSENT_STATEMENT_CHANGED`, honours nothing and has to be granted again on this page",
                                      "a list that is there but incomplete (another page, truncated, a count that differs, too many nodes) is not an absent list, so its dependencies stay unknown and the candidate is excluded",
                                      "any of the three values that is present but unusable (the next key is never used instead)"),
                "docs/AUTOMATION-STATUS.md": ("D5 (observed launch; the owner-away wait was removed by owner decision on 2026-10-18; in source, never run for real)",
                                              "`runtime-prepare` now reads no idle time and sleeps for none", "`idle-wait.json` and `idle_wait` no longer exist", "the producer is not given `MODOPS_QA_IDLE_S`",
                                              "`owner_idle_s` is written to `result.json` only in a not-started result",
                                              "`FileShare.ReadWrite | FileShare.Delete`", "retries the marker's final unlink on a sharing violation (5 tries, 0.2 s apart)"),
        }.items():
            text = flat(name)
            for phrase in phrases:
                with self.subTest(path=name, phrase=phrase):
                    self.assertIn(phrase, text)
        self.assertNotIn("any input in the 10 minutes before the launch defers the run", flat("docs/NEW-MODLIST-LAUNCHER.md"))
        for name, gone in (("docs/NEW-MODLIST-LAUNCHER.md", "the run waits, before it writes anything for the launch"), ("docs/AUTOPILOT.md", "waits up to 30 minutes for 10 minutes without keyboard or mouse input before it launches"),
                           ("docs/AUTOMATION-STATUS.md", "reaches the producer's 600 s plus a 15 s margin")):
            with self.subTest(path=name, gone=gone):
                self.assertNotIn(gone, flat(name))
        launcher = (root / "tools" / "Launcher" / "ObservedLaunch.cs").read_text(encoding="utf-8")
        self.assertIn("public const FileShare MarkerShare = FileShare.ReadWrite | FileShare.Delete;", launcher)
        self.assertIn("AutopilotRun.ReadPlain(path, 4096, MarkerShare)", launcher, "the one reader of launch-restore-pending.json opens it with the marker share")
        self.assertEqual(launcher.count("DedicatedMark.PendingPath("), 1, "ReadMarker is the launcher's only reader of launch-restore-pending.json")
        core = (root / "tools" / "Launcher" / "Core.cs").read_text(encoding="utf-8")
        self.assertIn("The game starts right after the install and audit; the run does not wait for the PC to be idle.", core)
        self.assertNotIn("waits up to 30 minutes", core)
        self.assertNotIn("Any input in the 10 minutes before the launch defers the run", core)

    def test_s5a5_docs_disclose_the_observed_launch_scoped_off_owner_only_and_unexercised(self):
        """LAUNCH-8: the owner-facing docs say what S5a put into source, scoped (manual and legacy paths unchanged; automated mode in the marked dedicated instance only,
        exemption rule v1 and (e)-only NEEDS_HUMAN), off, owner-only and not exercised, and no longer carry the sentences S5a made stale. Line wraps do not matter."""
        root = Path(__file__).resolve().parents[1]
        rule = "230e4a58074791dae328554736aed4fd88a7c0a0d7ba67ed325b5aabd6fb50f6"
        self.assertEqual(modops.EXEMPTION_RULE_SHA256, rule, "the digest the docs print is the toolkit's rule digest")
        private_only.require("docs/AUTOMATION-STATUS.md", "docs/NEW-MODLIST-LAUNCHER.md", "AGENTS.md",
                             ".claude/skills/skyrim-runtime-qa/SKILL.md", ".claude/skills/project-maintenance/SKILL.md")

        def flat(name):
            return " ".join((root / name).read_text(encoding="utf-8").split())

        required = {
            "docs/AUTOMATION-STATUS.md": (
                "Autonomy (S0–S6b and S5a source)", "S5a is in source and, since 2026-10-18 (owner delegation, QS4), enabled in the committed policy", "Next: S5b, S4.", "S3a is in source: the System-One calibration schema, evaluator and binding check in `tools/system_one.py`",
                "no gate is configured in the policy and no calibration exists, so every System-One question is FAIL (`NO_GATE`), and the labels and the limits are owner decisions",
                "`audit_launch_gate`", "`seed_ini_launch_problem`", "`autopilot --recover-launch`",
                "they describe the manual and legacy paths, which are unchanged", "works in the marked dedicated MO2 instance only", "applies exemption rule v1", rule,
                "`AUDIT_LAUNCH_PASSABLE`", "a run that asked for a launch never exits 0", "`TRIAL_CODE_SIGNALS_ONLY` exits 3", "`-TrialAutomatedInputs`", "S5a-4b replaced the temporary row P24",
                "Since S5a-PREFS the install also seeds SkyrimPrefs.ini as a byte copy", "walks the unresolved path root down from directory metadata (`root_down_walk`) before anything resolves it", "That enforcement is in source",
                "enabled in the committed policy since 2026-10-18, owner delegation, QS4: the policy code path `observed_launch` is true and the policy key `observed_launch_exemption_rule_sha256` binds rule v1; "
                "it runs only after the user's consent",
                "are `SEEDED_UNCHANGED` before the launch and, after it, still the seed or exactly the state MO2's launch measurably leaves them in",
                "before the launch, at row DG8b, the two files must equal the receipt's seed byte for byte", "it also accepts exactly MO2's measured launch rewrite",
                "Skyrim.ini = the seed followed by MO2's fixed `[Launcher]` append (`MO2_SKYRIM_INI_APPEND`", "SkyrimCustom.ini = MO2's fixed content (`MO2_SKYRIM_CUSTOM_INI`) over an empty seed",
                "any other change fails with a `*_CHANGED` reason", "`Test-QaTrialSeedIniBinding`",
                "On the manual and legacy paths only the baseline-covered, audit-PASS subset is handled",
                "built and checked by synthetic non-UI tests and static pins only; not exercised in a running launcher or against a real MO2",
                "The NXM-1 run-mode path (the one close of MO2's nxm-registration box inside an automated observed launch) is unproven at runtime: QS2 run-5 saw no box (`NXM_BOX_NOT_SEEN`)",
                "The observed launch refuses a game folder whose `skse64_loader.exe` or `SkyrimSE.exe` asks for elevation, in `runtime-prepare` and again beside the Steam check before the marker",
                "ends the run as HARD_STOP `RUNTIME_ELEVATION_REQUESTED` (row DG7b)", "the PowerShell producer and the manual launch are unchanged",
                "a `uiAccess` of `true`, an external `<binary>.manifest` file or folder beside the binary, a `RUNASADMIN` or `RUNASHIGHEST` compatibility layer", "by the binary's full path or by its file name in any folder",
                "or a binary, manifest, registry key or listing that cannot be judged",
                # SX1: the System-One sidecar is xor 1.2, reached only through the client
                "SX1 is in source: the System-One sidecar is now xor 1.2", "`tools/system_one_client.py` is the only code that talks to it",
                "`Invoke-QaLaunch.ps1` leaves `vision: UNAVAILABLE` (and fails a pilot scenario) unless `python tools/system_one_client.py status --require-folder` exits 0",
                "`modops.py status` reports `system_one` instead of `decider`", "Next: S5b, S4.",
                # SX2: the launcher is on the System One folder and URL
                "SX2 is in source", "a read-only Check sidecar button", "the System One folder and loopback URL (`system_one_dir`, `system_one_url`; an old `decider_dir` is ignored)",
                "the static precondition `Settings.SystemOneOk` in place of the decider folder", "its bundle carries `tools/system_one_client.py`",
            ),
            "README.md": (
                "**Observed launch (single run; source only, enabled in the policy).**", "manual and legacy paths unchanged", "marked dedicated MO2 instance only", "exemption rule v1", rule, "(e)-only NEEDS_HUMAN",
                "synthetic non-UI tests and static pins only", "not been exercised in a running launcher or against a real MO2", "a launch-requested run never exits 0", "`TRIAL_CODE_SIGNALS_ONLY` (exit 3)",
                "Restore the dedicated MO2 instance after an interrupted launch", "autopilot --recover-launch <dead run dir> --out <new folder>", "neither kills nor adopts the runtime",
                "if only the launcher process is killed", "a Windows shutdown, a PC crash or a killed Python process leaves an interrupted run that needs Restore", "`seed_ini_launch_problem`",
                "The policy path `observed_launch` is true (2026-10-18, owner delegation, QS4) and rule v1 is bound",
                "not PASS, not runtime QA, not FINAL_ACCEPT",
                "requires Skyrim.ini and SkyrimCustom.ini to equal the seed byte for byte before the launch and, after it, to be the seed or exactly MO2's measured launch rewrite",
                "(`seed_ini_launch_problem`, `after_launch=True`); any other change fails",
                "(the v2 keys plus `runtime_reason`; `runtime` then takes one of the closed states, while v2 and v3 always say `NOT_RUN`)",
                "a byte copy of the owner's global My Games `SkyrimPrefs.ini`", "no runtime QA: the optional observed launch below is one launch for code signals only",
            ),
            "docs/NEW-MODLIST-LAUNCHER.md": (
                "### Observed launch (single run; source only, enabled in the policy)", "Scope: manual and legacy paths unchanged; automated mode in the marked dedicated instance only", rule, "and (e)-only NEEDS_HUMAN",
                "synthetic non-UI tests and static pins only", "not been exercised in a running launcher or against a real MO2", "**No as the default**",
                "writes `modops/dedicated-instance.json` only after Yes", "never a series (no series budget), never retried", "`modops.autopilot-summary.v4`", "`OBSERVED_EXIT_ZERO`", "a v2 or v3 file is not read for it",
                "The confirmation names the run id", "`RECOVERY_GUARD_HELD`", "the live-holder refusal", "`FORMAL_SAVE_CHANGED` or `FORMAL_SAVE_PROTECTION_FAILED`",
                "block new runs in that launcher window", "even after a later restore reports RECOVERED", "tells three cases apart (ASTRA-13)", "only when this launcher window owns the launch",
                "neither kills nor adopts the runtime", "If only the launcher process is killed", "A Windows shutdown, a PC crash or a killed Python process leaves an interrupted run",
                "After a crash of the launched game, a regression",
                "Enabled in the committed policy on 2026-10-18 (owner delegation, QS4): the policy code path `observed_launch` is true and the policy key `observed_launch_exemption_rule_sha256` binds rule v1",
                "not PASS, not full QA, not FINAL_ACCEPT",
                "(the v2 keys plus `runtime_reason`; `runtime` then takes one of the closed states `NOT_RUN`, `DEFERRED`, `CODE_SIGNALS_ONLY`, `STOPPED`, `RESTORE_PENDING` and `RESTORE_FAILED`, while v2 and v3 always say `NOT_RUN`)",
                "a DEFER before the runtime stages (`runtime` `NOT_RUN`) keeps the ordinary DEFER text",
                "the launcher refuses a relative, drive-relative, root-relative, quoted or malformed path, a UNC path and any path that does not start with a drive letter and a separator",
                "it makes no claim about a mapped network drive letter", "verifies it with a plain `dedicated-instance check` (without `--for-mark`)",
                "the instance stays blocked until the owner runs Restore (ASTRA-5)", "Clearing the record never clears a pending `launch-restore-pending.json`",
                # SX2: the launcher is on the System One folder and URL (MIN-2a repair 1: these sentences described kept code and moved out of the removed trial-feedback section)
                "the retired `MODOPS_DECIDER_DIR`, `MODOPS_DECIDER_PYTHON` and `MODOPS_DECIDER_VISION`", "An old `decider_dir` stays in the settings file as an unknown key and is never read",
                "The existing Settings precondition (`Settings.SystemOneOk`, the same one the QA buttons use)",
                "`Invoke-QaLaunch.ps1` (`python tools/system_one_client.py status --require-folder`; otherwise `vision: UNAVAILABLE` and the verdict fails closed)",
                "The model page's **Check sidecar** button runs plain `status`, which checks that the server is ready and reads images and, when a folder is configured, that it serves a model from that folder; it needs no folder and never hashes",
                "the URL must pass a mirror of the client's loopback rule when it is saved, and the Python client stays authoritative and applies its own rule at every run",
            ),
            ".claude/skills/skyrim-runtime-qa/SKILL.md": (
                "`-TrialAutomatedInputs`", "no stray-save move (`stray_save_move` is `SKIPPED_AUTOMATED`)", "its text is not echoed", "its own exit code (0, 1, 3 or 4)", "`evidence-manifest.json`",
                "`modops-trial-evidence-v1 session=", "`modops-trial-refused-v1 reason=",
                "**Run mode unproven:** the NXM-1 path inside an automated observed launch has not been exercised at runtime", "QS2 run-5 saw no box (`NXM_BOX_NOT_SEEN`)",
                "**Elevation (H2a):** the observed launch refuses a game folder whose `skse64_loader.exe` or `SkyrimSE.exe` asks for administrator rights", "(HARD_STOP `RUNTIME_ELEVATION_REQUESTED`, row DG7b)",
                "The manual launch and the PowerShell producer are unchanged.", "a `uiAccess` of `true`, an external `<binary>.manifest` beside the binary, a `RUNASADMIN` or `RUNASHIGHEST` layer",
                "by the binary's full path or its file name in any folder", "a binary, manifest, registry key or folder listing that cannot be judged also refuses",
                # SX1: the visual judgments use the xor 1.2 sidecar through the client; nothing falls back
                "System-One sidecar **xor 1.2**", "`python tools/system_one_client.py status --require-folder` exits 0 only when a System-One folder with a `models` folder is configured",
                "the server is ready, reads images and serves a model from that folder's `models`; it never hashes. Otherwise `vision` stays `UNAVAILABLE` and a pilot scenario fails its verdict", "Nothing falls back to another model or a guess.",
                "`python tools/system_one_client.py ask --image F --question Q --options a,b`", "`\"advisory\": true`", "`SYSTEM_ONE_UNAVAILABLE` before the game is touched",
            ),
            "AGENTS.md": (
                "use only the standard library and talk to the xor 1.2 sidecar's loopback llama-server through `tools/system_one_client.py`",
                "**System-One sidecar** xor 1.2 (Qwen3.6-35B-A3B with its vision projector, served by llama.cpp on loopback from",
                "owner change 2026-10-17, replacing `Mapika/decider-2b-vision`; fallback: Von 1.2; CPU-first, so the game keeps the GPU; one sidecar at a time)",
                "an optional free local translator (every string still passes the deterministic validator)",
                "read-only screenshot or log triage for any agent (`python tools/system_one_client.py ask`), which is advice whose claims are checked like Gemini's",
                "Only `tools/system_one_client.py` talks to it, never through a fallback.",
                "`MODOPS_LLM_BASE_URL=http://127.0.0.1:30001/v1`, `MODOPS_LLM_MODEL=xor` and `MODOPS_LLM_NO_THINKING=1` (no reasoning block) make it the free local translator",
            ),
        }
        forbidden = {
            "AGENTS.md": ("run with the decider's own environment", "System-One sidecar** `Mapika/decider-2b-vision`"),
            ".claude/skills/skyrim-runtime-qa/SKILL.md": ("**decider-2b-vision**", "(decider venv Python)", "decider venv"),
            "docs/AUTOMATION-STATUS.md": ("until S5a-4b it ends HARD_STOP", "that audit predicate is S5a-1 and is not yet in source", "Next: S5a, S3a, S5b, S4.", "Next: S3a, S5b, S4.", "Next: SX, S5b, S4.", "S5 launch enforcement is a future slice",
                                          "SkyrimPrefs.ini is unseeded", "Only the baseline-covered, audit-PASS subset is handled", "remain `SEEDED_UNCHANGED`, checked before and after the launch",
                                          "applied before the launch at row DG8b and after it by the automated assessor with `after_launch=True`, with an exact PowerShell mirror",
                                          "the launcher still shows the old folder setting until SX2", "Settings.DeciderOk"),
            "README.md": ("There is no runtime QA or localization on this page", "a future item-(e) observed launch", "`SkyrimPrefs.ini` stays unseeded", "S5 must check unchanged",
                          "checks unchanged Skyrim.ini and SkyrimCustom.ini before and after the launch", "v2 keys plus `runtime` and `runtime_reason`", "a Windows shutdown, a crash or a killed Python process"),
            "docs/NEW-MODLIST-LAUNCHER.md": ("OBSERVED_LAUNCH_NOT_IMPLEMENTED", "v2 keys plus `runtime` and `runtime_reason`", "A Windows shutdown, a crash or a killed Python process",
                                             "verifies it with the same check again", "malformed or network path is refused", "Until slice SX2 changes the launcher itself", "Settings.DeciderOk",
                                             "only when a URL is set", "(`python tools/system_one_client.py status`; otherwise", "button, which only reads the status",
                                             "checks only that the server is ready and needs no folder, and only reads the status"),
        }
        for name, phrases in required.items():
            text = flat(name)
            for phrase in phrases:
                with self.subTest(path=name, phrase=phrase):
                    self.assertIn(" ".join(phrase.split()), text)
        for name, phrases in forbidden.items():
            text = flat(name)
            for phrase in phrases:
                with self.subTest(path=name, absent=phrase):
                    self.assertNotIn(" ".join(phrase.split()), text)
        # the touched files stay LF only: bytes are read, because read_text turns a CRLF into an LF and could never fail
        for name in required:
            with self.subTest(path=name, item="no CR"):
                self.assertNotIn(b"\r", (root / name).read_bytes())
        # the delegated owner actions (owner delegation 2026-10-19): AGENTS.md (the controller's SAFETY-15 bullet) and the maintenance skill
        agents, maintenance = root / "AGENTS.md", root / ".claude" / "skills" / "project-maintenance" / "SKILL.md"
        self.assertTrue(agents.is_file() and maintenance.is_file())
        for phrase in ("SAFETY-15: marking the dedicated MO2 instance (never the real one)", "writing a consent", "starting launch recovery (Restore)",
                       "only through the launcher's delegated route", "a delegated Restore is refused after any blocker under \"When to stop\"",
                       "(including a formal-save change, a protection or rollback failure and a runtime crash or regression)",
                       "and after malformed evidence or an unknown outcome, until the owner's word", "starting launch recovery (Restore) and pressing Start",
                       "The controller performs exactly these actions once reserved to the owner",
                       "The owner's word, wherever this section asks for it, is the owner's own message in the controller chat",
                       "Enabling a code path in `config/autonomy-policy.json`: a reviewed commit by the controller, only after the delegated route is committed",
                       "`TRIAL_POLICY_PASSED` alone is not acceptance", "with FINAL_ACCEPT only under the gates in \"Authority\"",
                       "Still the owner's alone", "credentials, sign-in, CAPTCHA and challenge pages", "the Nexus free-account website download click",
                       "the subscription translators' usage-credit statement", "the agents' own permission rules",
                       "every change to `docs/AUTONOMY-AMENDMENT.md` (such as admitting native generation or localization)", "production use of cloud inference"):
            with self.subTest(path="AGENTS.md", phrase=phrase):
                self.assertIn(phrase, flat("AGENTS.md"))
        for phrase in ("## Delegated owner actions", "Marking the dedicated MO2 instance", "starting launch recovery (Restore)",
                       "run only through the launcher's delegated route", "only after the delegated route is committed", "like Clear stop",
                       "starting launch recovery (Restore) and pressing Start run only through"):
            with self.subTest(path="project-maintenance/SKILL.md", phrase=phrase):
                self.assertIn(phrase, flat(".claude/skills/project-maintenance/SKILL.md"))
        # AUTO-S0 (2026-10-24): the reviewed r2 section words the two layers differently. The old phrase "works only while `config/autonomy-policy.json` enables `owner_delegation`" is not in
        # it (RESULT-S0.md, finding F2); the r2 phrases below are what the text now says about the page, the delegated route and the Stop request.
        for phrase in ("the installation user grants fresh matching consent through the launcher, or the controller uses the committed delegated route after its checks pass",
                       "Only the launcher consent page or the committed delegated route writes consent and records each write",
                       "No pipeline stage or controller code writes the consent file directly or clears the owner's Stop request"):
            with self.subTest(path="docs/AUTONOMY-AMENDMENT.md", phrase=phrase):
                self.assertIn(phrase, flat("docs/AUTONOMY-AMENDMENT.md"))

    # ------------------------------------------------------------------ S5a-5: the observed-launch mirrors, the recovery interface and the bundle payload

    LAUNCHER = Path(__file__).resolve().parents[1] / "tools" / "Launcher"

    @staticmethod
    def cs_strings(source, name):
        import re
        body = re.search(r"\b" + name + r"\s*=\s*\{(.*?)\};", source, re.S)
        assert body, name
        return re.findall(r'"([^"\\]*)"', body[1])

    def lang_entries(self):
        import re
        core = (self.LAUNCHER / "Core.cs").read_text(encoding="utf-8")
        return {key: (zh, en) for key, zh, en in re.findall(r'\{ "([a-z][A-Za-z0-9_.]*)", new\[\] \{ "((?:\\.|[^"\\])*)", "((?:\\.|[^"\\])*)" \} \}', core)}

    def test_s5a5_observed_summary_mirrors_match_python(self):
        import re
        source = (self.LAUNCHER / "AutopilotRun.cs").read_text(encoding="utf-8")
        self.assertEqual(re.search(r'SUMMARY_V4 = "([^"]*)";', source)[1], ap.SUMMARY_V4)
        self.assertEqual(self.cs_strings(source, "RUNTIME_STATES"), list(ap.RUNTIME_STATES))
        self.assertEqual(set(self.cs_strings(source, "FINAL_FAILURES")), set(ap.FINAL_FAILURES))
        block = re.search(r"RUNTIME_REASONS = new Dictionary<string, string\[\]>\(StringComparer\.Ordinal\) \{(.*?)\n        \};", source, re.S)[1]
        reasons = {key: tuple(re.findall(r'"([A-Z_]+)"', states)) for key, states in re.findall(r'\{ "([A-Z_]+)", new\[\] \{ ([^}]*) \} \}', block)}
        self.assertEqual(reasons, {key: tuple(value) for key, value in ap.RUNTIME_REASONS.items()})
        self.assertEqual(set(self.cs_strings(source, "ALARM_CODES")), {"RUNTIME_CRASH", "RUNTIME_RESTORE_BLOCKED", "RUNTIME_CLEANUP_UNPROVEN",
                                                                         "RUNTIME_OUTSIDE_WRITE", "RUNTIME_INSTANCE_UNPROVEN", "RUNTIME_STEAM_IN_JOB"})
        self.assertEqual(set(self.cs_strings(source, "ALARM_CODES")), set(ap.RUNTIME_ALARM_CODES), "review S0-3 H1: the launcher's alarm list is the toolkit's")
        # the one non-failure terminal beside RESTORE_PENDING is the restore deferral, in the toolkit and in the launcher
        self.assertEqual(ap.RESTORE_DEFER, ("DEFER", "RUNTIME_RESTORE_DEFERRED"))
        self.assertIn('Str(d, "terminal") == "DEFER" && Str(d, "code") == "RUNTIME_RESTORE_DEFERRED" && Str(d, "runtime") == "RESTORE_PENDING" && Str(d, "runtime_reason") == "MARKER_RETAINED"', source)
        self.assertIn('terminal == "DEFER" && code == "RUNTIME_RESTORE_DEFERRED"', source)
        self.assertLessEqual(set(self.cs_strings(source, "ALARM_CODES")), set(ap.SUMMARY_CODES))
        exits = [int(n) for n in re.search(r"OBSERVED_EXITS = \{ ([0-9, ]+) \}", source)[1].split(",")]
        self.assertEqual(set(exits), set(ap.TERMINAL_EXITS.values()) - {0}, "a launch-requested run never exits 0")
        guidance = dict(re.findall(r'\{ "([A-Z_]+/[A-Z_]+)", "(ap\.guidance\.[a-z]+)" \}', source))
        lang = self.lang_entries()
        want = {"ap.guidance.pending": ap.RESTORE_PENDING_GUIDANCE, "ap.guidance.unknown": ap.RESTORE_UNKNOWN_GUIDANCE, "ap.guidance.notverified": ap.RESTORE_NOT_VERIFIED_GUIDANCE,
                "ap.guidance.next": ap.RECOVERY_NEXT_ACTION, "ap.guidance.formal": ap.RECOVERY_FORMAL_ACTION}
        self.assertEqual({tuple(pair.split("/")): lang[key][1] for pair, key in guidance.items()}, dict(ap.RESTORE_GUIDANCE))
        for key, text in want.items():
            with self.subTest(key=key):
                self.assertEqual(lang[key][1], text, "the launcher's English guidance is the toolkit's sentence, byte for byte")
                self.assertTrue(lang[key][0])
        # the consent translation and the Restore label are plan-pinned texts
        self.assertEqual(lang["ap.restoreinstance"][1], "Restore the dedicated MO2 instance after an interrupted launch")
        self.assertIn("Restore the dedicated MO2 instance", ap.RESTORE_PENDING_GUIDANCE, "the guidance names the button")

    def test_s5a5_recovery_interface_matches_the_cli(self):
        import re
        source = (self.LAUNCHER / "ObservedLaunch.cs").read_text(encoding="utf-8")
        run_source = (self.LAUNCHER / "AutopilotRun.cs").read_text(encoding="utf-8")
        kinds = self.cs_strings(source, "KINDS")
        exits = [int(n) for n in re.search(r"KIND_EXITS = \{ ([0-9, ]+) \}", source)[1].split(",")]
        table = {**ap.RECOVERY_CODES, **ap.RECOVERY_REUSED}
        by_kind = {}
        for result, exit_code in table.values():
            by_kind.setdefault(result, set()).add(exit_code)
        by_kind["RECOVERED"] = {0}
        self.assertEqual({k: {e} for k, e in zip(kinds, exits)}, by_kind, "every recovery result has one exit, and the launcher maps exactly those")
        self.assertEqual(ap.RECOVERY_CODES["RECOVERY_GUARD_HELD"], ("DEFER", 4))
        self.assertIn('"RECOVERY_GUARD_HELD"', source)
        for code in table:
            if code.startswith("RECOVERY_"):
                self.assertNotIn('"' + code + '"', run_source, "recovery codes are not part of the summary mirror")
        # the first-line pattern of the launcher parses what the CLI prints, for every result kind (the real printer, with the engine stubbed)
        pattern = re.search(r'Regex\.Match\(stdout\[0\], @"([^"]+)"\)', source)[1].replace("\\z", "\\Z")
        guidance_lines = []
        for code, (result, exit_code) in list(table.items()) + [("RECOVERED", ("RECOVERED", 0))]:
            got = {"result": result, "exit": exit_code, "code": code, "reasons": ["PREPARED:PREIMAGE", "OUTCOME:LAUNCH_ROWS"], "record": None, "next_action": None}
            for record_error in (None, "OSError"):
                for next_action in (None, ap.RECOVERY_NEXT_ACTION, ap.RECOVERY_FORMAL_ACTION):
                    got = dict(got, record="recovery-record.json" if record_error is None else None, next_action=next_action)
                    if record_error:
                        got["record_error"] = record_error
                    out = io.StringIO()
                    with mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", "X"), mock.patch.object(ap, "recover_launch", return_value=dict(got)), contextlib.redirect_stdout(out):
                        status = ap.recover_launch_command("run", "out")
                    lines = out.getvalue().splitlines()
                    self.assertEqual(status, exit_code)
                    self.assertIsNotNone(re.fullmatch(pattern, lines[0]), lines[0])
                    self.assertTrue(lines[1].startswith("reasons: "), lines)
                    self.assertTrue(lines[1].startswith("reasons: PREPARED:PREIMAGE; "))
                    if record_error:
                        self.assertEqual(lines[2], "warning: record NOT_WRITTEN: OSError")
                        self.assertIsNotNone(re.fullmatch(r"warning: record NOT_WRITTEN: [A-Za-z0-9_]{1,64}", lines[2]))
                    if next_action:
                        guidance_lines.append(lines[-1])
                        self.assertEqual(lines[-1], next_action)
        lang = self.lang_entries()
        self.assertEqual({line for line in guidance_lines}, {lang["ap.guidance.next"][1], lang["ap.guidance.formal"][1]})

    def test_s5a5_dedicated_marker_mirrors_and_the_writer_parity_chain(self):
        import hashlib
        import re
        source = (self.LAUNCHER / "ObservedLaunch.cs").read_text(encoding="utf-8")
        self.assertEqual(set(self.cs_strings(source, "MarkerKeys")), set(modops.DEDICATED_MARKER_KEYS))
        self.assertEqual(set(self.cs_strings(source, "ProgramKeys")), set(modops.DEDICATED_PROGRAM_KEYS))
        self.assertEqual(set(self.cs_strings(source, "FileKeys")), {"path", "bytes", "sha256"})
        self.assertEqual(int(re.search(r"MarkerLimit = (\d+) << (\d+);", source)[1]) << int(re.search(r"MarkerLimit = (\d+) << (\d+);", source)[2]), modops.DEDICATED_MARKER_LIMIT)
        self.assertEqual(int(re.search(r"ManifestFiles = (\d+);", source)[1]), modops.DEDICATED_MANIFEST_FILES)
        self.assertEqual(re.search(r'MarkerPath\(string root\) \{ return Path\.Combine\(root, "([^"]+)", "([^"]+)"\); \}', source).groups(), modops.DEDICATED_MARKER)
        self.assertEqual(re.search(r'PendingPath\(string root\) \{ return Path\.Combine\(root, "([^"]+)", "([^"]+)"\); \}', source).groups(), modops.LAUNCH_RESTORE_PENDING)
        self.assertIn('"modops.dedicated-instance.v1"', source)
        self.assertEqual(modops.DEDICATED_SCHEMA, "modops.dedicated-instance.v1")
        self.assertIn('"' + modops.DEDICATED_CHECK_SCHEMA + '"', source)
        for key in ap.MARKER_KEYS:
            self.assertIn('"' + key + '"', source, "the pending marker keys the launcher reads")
        self.assertEqual(len(ap.MARKER_KEYS), 4)
        # chain: (1) the C# writer's output for the golden check equals the golden marker bytes (CoreTests, group DEDMARK);
        # (2) the golden bytes are exactly the canonical serialization Python would write for that marker object;
        # (3) a live synthetic marker in that serialization is accepted by dedicated_marker_read.
        tests = self.LAUNCHER / "tests"
        check = json.loads((tests / "dedicated-check-for-mark.json").read_text(encoding="utf-8"))
        golden = (tests / "dedicated-instance-marker.golden.json").read_bytes()
        self.assertEqual(check["schema"], modops.DEDICATED_CHECK_SCHEMA)
        self.assertEqual((check["mode"], check["ok"], check["failure"], check["authorizes"]), ("for-mark", True, None, "NOTHING"))
        self.assertEqual(json.loads(golden), check["marker"], "the golden marker is the marker of the golden check")
        canonical = lambda marker: json.dumps(marker, ensure_ascii=True, separators=(",", ":")).encode("ascii") + b"\n"
        self.assertEqual(golden, canonical(check["marker"]))
        # the account name of whoever runs the tests (not a literal: this file must not name the owner); a very short name would match by accident
        account = getpass.getuser().encode("utf-8")
        for private in (b"Users", b"AppData", b"Temp") + ((account,) if len(account) >= 4 else ()):
            self.assertNotIn(private, golden + (tests / "dedicated-check-for-mark.json").read_bytes())
        self.assertIn(b"caf\\u00e9.py", golden, "a non-ASCII path is escaped exactly as ensure_ascii does")
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp).resolve() / "MO2-Autopilot"
            for rel, data in {"ModOrganizer.exe": b"mo2", "uibase.dll": b"ui", "plugins/caf\u00e9.py": b"x = 1", "dlls/d.dll": b"d", "portable.txt": b""}.items():
                (target / rel).parent.mkdir(parents=True, exist_ok=True)
                (target / rel).write_bytes(data)
            (target / "modops").mkdir()
            marker = {"schema": modops.DEDICATED_SCHEMA, "root": str(target), "root_id": modops.dedicated_root_id(target), "real_instance": str(Path(tmp).resolve() / "MO2"),
                      "portable_sha256": hashlib.sha256(b"").hexdigest(), "program": modops.dedicated_program_manifest(target)}
            (target / "modops" / "dedicated-instance.json").write_bytes(canonical(marker))
            self.assertEqual(modops.dedicated_marker_read(target), marker)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp).resolve()
            (target / "modops").mkdir()
            (target / "modops" / "dedicated-instance.json").write_bytes(golden)
            self.assertEqual(modops.dedicated_marker_read(target), check["marker"], "the golden bytes themselves pass the strict reader")

    def test_s5a5_the_bundle_carries_the_exemption_rule_document(self):
        root = Path(__file__).resolve().parents[1]
        build = (self.LAUNCHER / "Build-Launcher.ps1").read_bytes().decode("utf-8-sig")
        name = "'" + "/".join(modops.EXEMPTION_RULE_RELATIVE) + "'"
        self.assertEqual(build.count(name), 2, "F-0b-1: the payload list and the required-module list")
        import re
        self.assertEqual(re.search(r"\$ruleSha = '([0-9a-f]{64})'", build)[1], modops.EXEMPTION_RULE_SHA256)
        self.assertIn("-cne $ruleSha) { throw ", build)
        self.assertEqual(modops.exemption_rule_digest(root), modops.EXEMPTION_RULE_SHA256, "the document in the tree is rule v1")
        self.assertLess(build.index("$ruleSha"), build.index("$stampOutput = @("), "the rule is checked before the payload is stamped")

    def test_sx2_the_bundle_carries_the_system_one_client_and_its_calibration_module(self):
        """A launcher outside a checkout runs `tools/system_one_client.py` (`status` for the model page's Check sidecar button, `status --require-folder` for Invoke-QaLaunch.ps1), and the client loads
        `tools/system_one.py` from beside itself: both files are in the payload list and in the required-module list, and both exist in the tree."""
        root = Path(__file__).resolve().parents[1]
        build = (self.LAUNCHER / "Build-Launcher.ps1").read_bytes().decode("utf-8-sig")
        for name in ("tools/system_one_client.py", "tools/system_one.py"):
            with self.subTest(name=name):
                self.assertEqual(build.count("'" + name + "'"), 2, "the payload list and the required-module list")
                self.assertTrue((root / name).is_file())

    def test_sx2_the_launcher_default_url_is_the_clients_default(self):
        """S-F0 (SX2 review 1): the SystemOneUrl.Default literal in Core.cs must be the DEFAULT_URL of tools/system_one_client.py, and the client's own rule must accept it."""
        import importlib.util
        import re
        root = Path(__file__).resolve().parents[1]
        core = (self.LAUNCHER / "Core.cs").read_bytes().decode("utf-8-sig")
        start = core.index("public static class SystemOneUrl")
        literals = re.findall(r'public const string Default = "([^"\\]*)";', core[start:start + 4000])
        self.assertEqual(len(literals), 1, "one Default literal in the SystemOneUrl class")
        client_source = (root / "tools" / "system_one_client.py").read_text(encoding="utf-8")
        defaults = re.findall(r'^DEFAULT_URL = "([^"\\]*)"$', client_source, re.M)
        self.assertEqual(len(defaults), 1, "one DEFAULT_URL literal in the client")
        self.assertEqual(literals[0], defaults[0], "the launcher's Default is the client's DEFAULT_URL")
        spec = importlib.util.spec_from_file_location("system_one_client_default_pin", root / "tools" / "system_one_client.py")
        client = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(client)
        self.assertEqual(client.DEFAULT_URL, literals[0])
        self.assertEqual(client.validate_url(literals[0]), literals[0], "the client accepts its default as is")

    def test_sx2_the_systemoneok_comment_names_the_launch_gate_and_the_buttons_plain_status(self):
        """U-F0 (SX2 review 1): Invoke-QaLaunch.ps1 runs `status --require-folder`; the model page's Check sidecar button runs plain `status`. The comment of
        Settings.SystemOneOk says both, as the launcher doc does."""
        import re
        core = (self.LAUNCHER / "Core.cs").read_bytes().decode("utf-8-sig")
        end = core.index("public static bool SystemOneOk(string dir)")
        comment = " ".join(re.sub(r"[ \t]*//[ \t]*", " ", core[core.rindex("\n\n", 0, end):end]).split())
        self.assertIn("Invoke-QaLaunch.ps1 runs `system_one_client.py status --require-folder`", comment)
        self.assertIn("The model page's Check sidecar button runs plain `status`, which checks that the server is ready and reads images and, when a folder is configured, that it serves a model from that folder; it needs no folder and never hashes", comment)
        self.assertNotIn("checks only that the server is ready and needs no folder", comment)
        self.assertNotIn("runs `system_one_client.py status`;", comment)

    def test_s5a5_a_subset_run_can_never_stand_in_for_the_full_launcher_test(self):
        """D10: MODOPS_CORETESTS_ONLY (the mutation campaign's fast path) announces itself, ends on its own result line and makes the full Test-Launcher.ps1 refuse."""
        import os
        import re
        script = (self.LAUNCHER / "Test-Launcher.ps1").read_bytes().decode("utf-8-sig")
        core = (self.LAUNCHER / "tests" / "CoreTests.cs").read_text(encoding="utf-8")
        self.assertTrue((self.LAUNCHER / "Test-Launcher.ps1").read_bytes().startswith(b"\xef\xbb\xbf"))
        self.assertLess(script.index("param([switch]$PinsOnly)"), script.index("$ErrorActionPreference"))
        refusal = "if (-not $PinsOnly -and $env:MODOPS_CORETESTS_ONLY) { throw "
        self.assertEqual(script.count(refusal), 1)
        self.assertLess(script.index(refusal), script.index("$form = [IO.File]::ReadAllText"), "the refusal is the first thing the script does")
        self.assertLess(script.index("if ($PinsOnly) {"), script.index("$csc = "), "-PinsOnly stops before the compiler")
        self.assertLess(core.index('Console.WriteLine("SUBSET: " + only)'), core.index('wanted("QAPROFILE")'))
        self.assertIn('(subset == null ? "LAUNCHER_CORE_TESTS=" : "LAUNCHER_CORE_TESTS_SUBSET=")', core)
        for group in ("QAPROFILE", "SETTINGS", "JSONRULES", "AUTONOMY", "APSTOPS", "APINPUTS", "APSUMMARIES", "FULLQA", "OBSLAUNCH", "ORPHANS", "CLAUDE", "GEMINI", "SYSTEMONE"):
            self.assertIn('wanted("' + group + '")', core, "every old group is a named group, so a subset skips it unless named")
        self.assertIn("ObservedTests.Run(root, args[0], self, wanted)", core)
        if os.name == "nt":
            powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
            if powershell.is_file():
                env = dict(os.environ, MODOPS_CORETESTS_ONLY="DEDSET")
                done = subprocess.run([str(powershell), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(self.LAUNCHER / "Test-Launcher.ps1")],
                                      env=env, capture_output=True, timeout=120)
                self.assertNotEqual(done.returncode, 0)
                self.assertIn(b"MODOPS_CORETESTS_ONLY is set", done.stdout + done.stderr)
                self.assertNotIn(b"PASS", done.stdout, "nothing ran before the refusal")

    def test_s5a5_new_launcher_texts_hold_no_claim_of_success(self):
        lang = self.lang_entries()
        prefixes = ("ap.observed", "ap.start.observed", "ap.intro.observed", "ap.target.observed", "ap.dedicated", "ap.restoreinstance", "ap.guidance", "ap.runtime", "ap.defer",
                    "ap.restore.generic", "ap.summary.unreadable")
        new = {key: pair for key, pair in lang.items() if key.startswith(prefixes)}
        new["ap.close"] = lang["ap.close"]
        self.assertGreaterEqual(len(new), 40)
        # S5a-5 repair 1: the reworded rule text and the three new texts are inside this census, and the rule text names a drive letter and holds no example path
        for key in ("ap.dedicated.root.bad", "ap.dedicated.root.busy", "ap.observed.notstarted", "ap.restoreinstance.formalstop", "ap.restoreinstance.blocked"):  # repair 2 adds the general block text
            self.assertIn(key, new)
        blocked_zh, blocked_en = lang["ap.restoreinstance.blocked"]
        self.assertIn("重新啟動啟動器", blocked_zh)
        self.assertIn("restarting the launcher clears the block", blocked_en)
        self.assertNotEqual(blocked_en, lang["ap.restoreinstance.formal"][1], "the general block text is not the formal-save sentence")
        unparsed_zh, unparsed_en = lang["ap.restoreinstance.unparsed"]  # repair 3: it no longer promises that a RECOVERED result unblocks new runs
        self.assertIn("new runs stay blocked in this launcher window until it is restarted", unparsed_en)
        self.assertIn("重新啟動啟動器", unparsed_zh)
        bad_zh, bad_en = lang["ap.dedicated.root.bad"]
        self.assertIn("以磁碟機代號開頭的完整資料夾路徑", bad_zh)
        self.assertIn("starts with a drive letter", bad_en)
        self.assertNotRegex(bad_zh + bad_en, r"[A-Za-z]:[\\/]")
        for key, (zh, en) in new.items():
            with self.subTest(key=key):
                self.assertTrue(zh and en)
                self.assertFalse(any(term in en for term in ("up to date", "success", "passed", "succeeded", "healthy", "stable", "all clear", "works")), en)
                self.assertFalse(any(term in zh for term in ("已是最新", "成功", "通過", "已驗證", "穩定")), zh)
        line = next(line for line in (self.LAUNCHER / "Core.cs").read_text(encoding="utf-8").splitlines() if '"ap.result.TRIAL_CODE_SIGNALS_ONLY"' in line)
        for term in ("success", "passed", "verified", "成功", "通過", "已驗證"):
            self.assertNotIn(term, line)
        for term in ("code signals only", "not PASS", "只看程式訊號", "不是 PASS"):
            self.assertIn(term, line)
        # a key the new code uses is either an ap. key (the census above) or one of the few older keys it needs
        import re
        older = {"qa.folderexists", "autonomy.refresh", "check.mo2", "nav.autonomy", "nav.autopilot", "settings.browse", "settings.mo2bad", "state.running", "busy", "check.python",
                 "nav.settings", "notfound", "settings.invalid"}
        for name in ("AutopilotPage.cs", "AutopilotRun.cs", "ObservedLaunch.cs"):
            source = (self.LAUNCHER / name).read_text(encoding="utf-8")
            for key in re.findall(r'Lang\.[TFB][a-z]*\("([^"]+)"', source):
                self.assertTrue(key.startswith("ap.") or key in older, (name, key))
        form = (self.LAUNCHER / "MainForm.cs").read_text(encoding="utf-8")
        region = form[form.index("internal void ReadDedicatedCheck"):form.index("public bool StartAutopilot")]
        for key in re.findall(r'Lang\.[TFB][a-z]*\("([^"]+)"', region):
            self.assertTrue(key.startswith("ap.") or key in older, key)

    def test_launcher_autopilot_lang_literals_have_both_languages(self):
        import re
        launcher = Path(__file__).resolve().parents[1] / "tools" / "Launcher"
        core = (launcher / "Core.cs").read_text(encoding="utf-8")
        entries = re.findall(r'\{ "(ap\.[^"]+|nav\.autopilot)", new\[\] \{ "((?:\\.|[^"\\])*)", "((?:\\.|[^"\\])*)" \} \}', core)
        self.assertGreater(len(entries), 50)
        mapping = {key: (zh, en) for key, zh, en in entries}
        self.assertEqual(len(entries), len(mapping))
        for key, pair in mapping.items():
            self.assertTrue(all(pair), key)
            self.assertFalse(any(term in text for text in pair for term in ("up to date", "success", "已是最新")), key)
        # S5a-4c (LAUNCH-10): the census extends to the disclosure strings of the report of a run that asked for a launch (they carry "never PASS" and "not verified" as denials)
        for text in (ap.RUNTIME_DISCLOSURE, ap.RUNTIME_DISCLOSURE_SIGNALS, ap.RUNTIME_DISCLOSURE_NXM, ap.RESTORE_PENDING_GUIDANCE, ap.RESTORE_UNKNOWN_GUIDANCE,
                     ap.RESTORE_NOT_VERIFIED_GUIDANCE):  # repair 1: and to the three fixed guidance texts of the report's next action
            self.assertFalse(any(term in text for term in ("up to date", "success", "已是最新")), text)
        for name in ("AutopilotRun.cs", "AutopilotPage.cs", "MainForm.cs", "ObservedLaunch.cs", "Pages.cs"):  # S5a-5: and to the new non-UI file and the Settings page
            source = (launcher / name).read_text(encoding="utf-8")
            for key in re.findall(r'Lang\.[TF]\("(ap\.[^"]+)"', source):
                if key.endswith("."):
                    continue  # dynamic closed tables are checked by CoreTests
                self.assertIn(key, mapping)
            # Keys inside any Lang.T/F argument expression, ternaries included.
            for call in re.finditer(r'Lang\.[TF]\(', source):
                depth, i = 1, call.end()
                while i < len(source) and depth:
                    depth += {"(": 1, ")": -1}.get(source[i], 0)
                    i += 1
                for key in re.findall(r'"(ap\.[^"]+)"', source[call.end():i]):
                    if not key.endswith("."):
                        self.assertIn(key, mapping, name)


# S3-4n additions: no existing assertions or fixture bytes are changed.
S34N_INI = (b"\xef\xbb\xbf[General]\r\nsLanguage=ENGLISH\r\n[Archive]\r\n"
            b"sResourceArchiveList=Skyrim - Misc.bsa\r\nsResourceArchiveList2=\r\n"
            b"sArchiveToLoadInMemoryList=\r\n")


def s34n_bsa():
    # The requested legacy bsa() builder omits lookup hashes/offsets. Fill only
    # those metadata fields for this single-member fixture; do not change it.
    import struct
    from test_modops_zhtw import bsa
    codec = modops.toolkit_sibling("localization_binary")
    data = bytearray(bsa({"textures\\one.dds": b"synthetic"}))
    struct.pack_into("I", data, 24, len(b"textures\0"))
    struct.pack_into("Q", data, 36, codec.lookup_hash("textures", False))
    struct.pack_into("Q", data, 52, 60 + len(b"one.dds\0"))
    struct.pack_into("Q", data, 60 + 1 + len(b"textures\0"), codec.lookup_hash("one.dds", True))
    return bytes(data)


class TrialIniReaderTests(SourceFixture):
    def setUp(self):
        super().setUp()
        self.game = self.root / "game"
        self.game.mkdir()
        self.source = self.game / "Skyrim_Default.ini"

    def test_exact_bytes_checkout_and_bundle_no_global_ini_lookup(self):
        self.source.write_bytes(S34N_INI)
        paths = (Path(ap.__file__), Path(modops.toolkit_sibling("container_layer").__file__))
        for toolkit in (self.root / "checkout", self.root / "bundle"):
            tools = toolkit / "tools"
            tools.mkdir(parents=True)
            for path in paths:
                shutil.copyfile(path, tools / path.name)
            before = tree(self.root)
            with self.subTest(toolkit=toolkit.name), mock.patch.object(modops, "__file__", str(tools / "modops.py")), \
                    mock.patch.dict(modops.sys.modules):
                for name in ("autopilot", "container_layer"):
                    modops.sys.modules.pop("_modops_bundled_" + name, None)
                loaded = modops.toolkit_sibling("autopilot")
                self.assertEqual(Path(loaded.__file__), tools / "autopilot.py")
                self.assertEqual(loaded.read_trial_ini(self.game), (S34N_INI, None))
                self.assertEqual(Path(modops.toolkit_sibling("container_layer").__file__), tools / "container_layer.py")
            self.assertEqual(tree(self.root), before)

    def test_absent_not_plain_oversize_and_parser_refusals(self):
        self.assertEqual(ap.read_trial_ini(self.game), (None, "ABSENT"))
        self.source.mkdir()
        self.assertEqual(ap.read_trial_ini(self.game), (None, "NOT_PLAIN"))
        self.source.rmdir()
        for data, reason in ((b"x" * ((1 << 20) + 1), "TOO_LARGE"),
                             (b"[Archive]\nsResourceArchiveList=\n", "LISTS_INCOMPLETE"),
                             (S34N_INI + b"sResourceArchiveList2=duplicate\n", "INI_UNREADABLE"),
                             (b"\xff", "INI_UNREADABLE"), (b"[Archive]\n\0", "INI_UNREADABLE")):
            with self.subTest(reason=reason, size=len(data)):
                self.source.write_bytes(data)
                # an oversize file is refused from lstat, before any open
                never = mock.patch.object(Path, "open", side_effect=AssertionError("oversize must never be opened")) \
                    if reason == "TOO_LARGE" else contextlib.nullcontext()
                with never:
                    self.assertEqual(ap.read_trial_ini(self.game), (None, reason))

    def test_hardlink_and_link_ancestry_never_read(self):
        self.source.write_bytes(S34N_INI)
        other = self.game / "other.ini"
        ap.os.link(self.source, other)
        with mock.patch.object(Path, "open", side_effect=AssertionError("must refuse before open")):
            self.assertEqual(ap.read_trial_ini(self.game), (None, "NOT_PLAIN"))
        other.unlink()
        real = Path.lstat
        for linked in (self.game, self.source):
            def reparse(path, *args, **kwargs):
                st = real(path, *args, **kwargs)
                if path == linked:
                    return mock.Mock(st_mode=st.st_mode, st_nlink=1, st_file_attributes=0x400)
                return st
            with self.subTest(linked=linked.name), mock.patch.object(Path, "lstat", reparse), entry_is_link(linked), \
                    mock.patch.object(Path, "open", side_effect=AssertionError("reparse must never be opened")):
                self.assertEqual(ap.read_trial_ini(self.game), (None, "NOT_PLAIN"))

    def test_the_post_lstat_mappings_of_read_trial_ini_are_unchanged(self):
        # S5a-PREFS repair 1 changed these for read_trial_prefs only: here a vanished file is ABSENT and growth is TOO_LARGE, as before.
        self.source.write_bytes(S34N_INI)
        with vanish_after_first_lstat(self.source):
            self.assertEqual(ap.read_trial_ini(self.game), (None, "ABSENT"))
        with mock.patch.object(Path, "open", side_effect=FileNotFoundError("gone after the lstat")):
            self.assertEqual(ap.read_trial_ini(self.game), (None, "ABSENT"))
        with overlong_read():
            self.assertEqual(ap.read_trial_ini(self.game), (None, "TOO_LARGE"))

    def test_unreadable_identity_change_and_bounded_single_read(self):
        self.source.write_bytes(S34N_INI)
        with mock.patch.object(Path, "open", side_effect=PermissionError("private path must not escape")):
            self.assertEqual(ap.read_trial_ini(self.game), (None, "UNREADABLE"))
        with mock.patch.object(ap.os, "fstat", return_value=mock.Mock(st_dev=-1, st_ino=-1)):
            self.assertEqual(ap.read_trial_ini(self.game), (None, "UNREADABLE"))
        opened = Path.open
        streams = []
        def watch(path, *args, **kwargs):
            wrapped = mock.MagicMock(wraps=opened(path, *args, **kwargs))
            wrapped.__enter__.return_value = wrapped
            wrapped.__exit__.side_effect = lambda *args: wrapped.close()
            streams.append(wrapped)
            return wrapped
        with mock.patch.object(Path, "open", watch):
            self.assertEqual(ap.read_trial_ini(self.game), (S34N_INI, None))
        self.assertEqual(len(streams), 1)
        streams[0].read.assert_called_once_with((1 << 20) + 1)

    def test_seed_record_refuses_unknown_reason_and_malformed_bindings(self):
        valid = {"schema": "modops.autopilot-ini-seed.v1", "source": "game:Skyrim_Default.ini",
                 "ini_files": [], "not_seeded": "ABSENT"}
        for doc in (None, [], dict(valid, not_seeded="private/path"), dict(valid, source="other"),
                    dict(valid, extra=True), dict(valid, not_seeded=None), dict(valid, ini_files=[{}])):
            with self.subTest(doc=doc):
                self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: ap.ini_seed_record(ap.canonical(doc)))

    def test_closed_seed_record_projection_unseeded_reasons(self):
        for i, reason in enumerate(("ABSENT", "NOT_PLAIN", "TOO_LARGE", "UNREADABLE", "INI_UNREADABLE", "LISTS_INCOMPLETE")):
            rel = f"stages/{i:05d}-install/ini-seed.json"
            doc = {"schema": "modops.autopilot-ini-seed.v1", "source": "game:Skyrim_Default.ini",
                   "ini_files": [], "not_seeded": reason}
            self.store.json(rel, doc, "install")
            run = {"files": [self.store.record(rel)], "outcomes": [], "ledger": None, "counters": {},
                   "self_sha256": "a" * 64, "inputs": {}, "policy_sha256": "b" * 64, "consent_sha256": "c" * 64,
                   "active": None}
            report = ap.TerminalReport.project(run, self.store, {"terminal": "AUDIT_FINDINGS", "code": "AUDIT_FINDINGS"}, [])
            self.assertIn("TRIAL_INI_NOT_SEEDED:" + reason, report["gaps"])


class TrialIniStagesTests(ProtectionFixture):
    def prepared(self, state):
        fixture = self.prepared_ini[state]
        self.enterContext(fixture.seal_fixture.activate())
        return fixture

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.prepared_ini = {}
        for state in ("absent", "seeded", "orphan", "subfolder", "noprefs", "noprefs-loose"):
            f = cls()
            f.class_fixture = True
            f.setUp()
            try:
                if state != "absent":
                    (f.game_data.parent / "Skyrim_Default.ini").write_bytes(S34N_INI)
                if state.startswith("noprefs"):  # a machine whose game never wrote My Games SkyrimPrefs.ini
                    (f.my_games / "SkyrimPrefs.ini").unlink()
                name = {"orphan": "Orphan.bsa", "subfolder": "extra/Hidden.bsa"}.get(state, "One.bsa")
                members = {"One.esp": plugin()} if state == "noprefs-loose" else {"One.esp": plugin(), name: s34n_bsa()}
                f.add(1, members=members)
                rows = f.intake()
                facts = [f.inspect(row) for row in rows]
                f.assertEqual(facts[0]["gate"]["verdict"], "PASS", facts)
                planned = f.plan_downloads(facts, {r["intake"]["id"]: r["requirements"] for r in rows})
                f.seal_trial(planned, trial="IniTrial")
                f.protected = tree(f.game_data.parent), tree(f.downloads), tree(f.mo2 / "profiles/Existing"), tree(f.saves)
                f.acquired = f.trial.acquire("seed/acquire")
                f.installed = f.trial.install_trial(f.acquired["manifest_path"], "seed/install")
                f.audited = f.audit_trial(f.installed["receipt_path"], "seed/audit")
                cls.prepared_ini[state] = f
            finally:
                if not f.doCleanups():
                    raise AssertionError("INI prepared fixture cleanup failed")

    def test_seeded_bsa_exact_terminal_binding_gaps_and_unchanged_game(self):
        f = self.prepared_ini["seeded"]
        doc = f.audited["document"]
        self.assertEqual(f.audited["terminal"], "TRIAL_INSTALLED_AUDIT_INCOMPLETE")
        self.assertLessEqual(set(f.audited["codes"]), ap.AUDIT_INCOMPLETE_CODES)
        self.assertIn("AUDIT_CONTAINER_PRECEDENCE_UNQUALIFIED", f.audited["codes"])
        self.assertEqual(doc["container_layer"]["ini_lists"], "COMPLETE")
        self.assertEqual(doc["profile"]["ini_files"], {n: "SEEDED_UNCHANGED" for n in ("Skyrim.ini", "SkyrimCustom.ini", "SkyrimPrefs.ini")})
        self.assertTrue(any(g.startswith("PROFILE_INI_UNQUALIFIED:") for g in doc["gaps"]))
        self.assertFalse(any(g.startswith("PROFILE_INI_NOT_SEEDED:") for g in doc["gaps"]))
        record = json.loads(f.store.read("seed/install/ini-seed.json"))
        expected = [{"name": n, "source": n, "bytes": len(data), "sha256": ap.digest(data)}
                    for n, data in (("Skyrim.ini", S34N_INI), ("SkyrimCustom.ini", b""), ("SkyrimPrefs.ini", S5A_PREFS))]
        self.assertEqual(record, {"schema": "modops.autopilot-ini-seed.v2",
                                  "source": "game:Skyrim_Default.ini+my_games:SkyrimPrefs.ini",
                                  "ini_files": expected, "not_seeded": None})
        self.assertEqual(f.installed["document"]["profile"]["ini_files"], expected)
        for n, data in (("Skyrim.ini", S34N_INI), ("SkyrimCustom.ini", b""), ("SkyrimPrefs.ini", S5A_PREFS)):
            self.assertEqual(f.store.read("seed/install/ini/" + n), data)
            profile = f.mo2 / "profiles" / f.installed["document"]["profile"]["name"]
            self.assertEqual((profile / n).read_bytes(), data)
        self.assertEqual((profile / "SkyrimPrefs.ini").read_bytes(), (f.my_games / "SkyrimPrefs.ini").read_bytes())
        self.assertEqual((tree(f.game_data.parent), tree(f.downloads), tree(f.mo2 / "profiles/Existing"), tree(f.saves)), f.protected)

    def test_unseeded_baseline_and_seeded_negative_controls(self):
        for state in ("absent", "orphan"):
            f = self.prepared_ini[state]
            self.assertEqual(f.audited["terminal"], "AUDIT_FINDINGS")
            self.assertIn("AUDIT_CONTAINER_UNRESOLVED", f.audited["codes"])
            self.assertEqual(f.audited["document"]["container_layer"]["ini_lists"], "INCOMPLETE" if state == "absent" else "COMPLETE")
        doc = self.prepared_ini["subfolder"].audited["document"]
        self.assertTrue(any(g.startswith("NOT_LOADED_BY_MODEL:") and "hidden.bsa" in g.lower()
                            for g in doc["container_layer"]["gaps"]))

    def test_install_only_without_prefs_seeds_nothing_and_names_the_gap(self):
        # A machine whose game never wrote My Games SkyrimPrefs.ini: nothing is seeded (all or nothing), the terminal names the gap.
        for state, terminals in (("noprefs", {"AUDIT_FINDINGS"}), ("noprefs-loose", {"TRIAL_INSTALLED_AUDITED", "TRIAL_INSTALLED_AUDIT_INCOMPLETE"})):
            f = self.prepared_ini[state]
            with self.subTest(state=state):
                record = json.loads(f.store.read("seed/install/ini-seed.json"))
                self.assertEqual(record, {"schema": "modops.autopilot-ini-seed.v2", "source": "game:Skyrim_Default.ini+my_games:SkyrimPrefs.ini",
                                          "ini_files": [], "not_seeded": "PREFS_ABSENT"})
                self.assertFalse([r for r in f.files if r["path"].startswith("seed/install/ini/")])
                self.assertEqual(f.installed["document"]["profile"]["ini_files"], [])
                profile = f.mo2 / "profiles" / f.installed["document"]["profile"]["name"]
                self.assertFalse((profile / "Skyrim.ini").exists())
                self.assertFalse((profile / "SkyrimPrefs.ini").exists())
                self.assertIn(f.audited["terminal"], terminals)
                if state == "noprefs":
                    self.assertIn("AUDIT_CONTAINER_UNRESOLVED", f.audited["codes"])
                f.store.json("stages/00001-install/ini-seed.json", record, "install")
                run = {"files": [f.store.record("stages/00001-install/ini-seed.json")], "outcomes": [], "ledger": None, "counters": {},
                       "self_sha256": "a" * 64, "inputs": {}, "policy_sha256": "b" * 64, "consent_sha256": "c" * 64, "active": None}
                report = ap.TerminalReport.project(run, f.store, {"terminal": f.audited["terminal"], "code": f.audited["terminal"]}, [])
                self.assertIn("TRIAL_INI_NOT_SEEDED:PREFS_ABSENT", report["gaps"])

    def test_seed_reused_for_probe_even_if_source_disappears(self):
        f = self.prepared("seeded")
        source = f.game_data.parent / "Skyrim_Default.ini"
        source.unlink()
        before = tree(f.mo2)
        try:
            probed = f.trial.install_trial(f.acquired["manifest_path"], "seed/probe", probe=True)
        finally:
            source.write_bytes(S34N_INI)
        self.assertIn("INSTALL_ALREADY_COMPLETE", probed["codes"])
        self.assertEqual([row["name"] for row in probed["document"]["profile"]["ini_files"]], ["Skyrim.ini", "SkyrimCustom.ini", "SkyrimPrefs.ini"])
        self.assertEqual(probed["document"]["profile"]["ini_files"], f.installed["document"]["profile"]["ini_files"])
        self.assertEqual(tree(f.mo2), before)
        self.assertFalse((f.run / "seed/probe/ini-seed.json").exists())

    def test_changed_missing_or_extra_profile_ini_is_evidence_invalid(self):
        f = self.prepared("seeded")
        profile = f.mo2 / "profiles" / f.installed["document"]["profile"]["name"]
        for i, (name, data) in enumerate((("Skyrim.ini", S34N_INI + b"; changed\n"),
                                         ("SkyrimCustom.ini", b"[General]\nsLanguage=changed\n"),
                                         ("Skyrim.ini", None), ("SkyrimPrefs.ini", S5A_PREFS + b"; changed\n"),
                                         ("SkyrimPrefs.ini", None))):
            path = profile / name
            old = path.read_bytes() if path.exists() else None
            try:
                path.unlink(missing_ok=True) if data is None else path.write_bytes(data)
                exc = self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: f.trial.audit(f.installed["receipt_path"], f"seed/drift{i}"))
                self.assertEqual(exc.terminal, "HARD_STOP")
            finally:
                path.unlink(missing_ok=True) if old is None else path.write_bytes(old)
        # The old "extra SkyrimPrefs.ini" intent, kept: a prefs file the install never seeded (absent state) is CREATED_AFTER_INSTALL.
        g = self.prepared("absent")
        self.assertEqual(g.installed["document"]["profile"]["ini_files"], [])
        extra = g.mo2 / "profiles" / g.installed["document"]["profile"]["name"] / "SkyrimPrefs.ini"
        self.assertFalse(extra.exists())
        extra.write_bytes(b"[Display]\n")
        try:
            exc = self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: g.trial.audit(g.installed["receipt_path"], "seed/drift-created"))
            self.assertEqual(exc.terminal, "HARD_STOP")
        finally:
            extra.unlink(missing_ok=True)

    def test_adapter_rejects_install_and_audit_binding_disagreement(self):
        f = self.prepared("seeded")
        # Exercise the real adapter validators without rerunning the backend.
        # Listed evidence is left unchanged; finish's parsed result is perturbed.
        real_finish = ap.TrialStages.finish
        for mode in ("receipt", "audit-ini", "audit-lists"):
            def finish(trial, result, prefix, *, installed=False, validate=None):
                out = copy.deepcopy(f.installed if installed else f.audited)
                if mode == "receipt":
                    out["document"]["profile"]["ini_files"] = []
                elif mode == "audit-ini":
                    out["document"]["profile"]["ini_files"] = {}
                else:
                    out["document"]["container_layer"]["ini_lists"] = "INCOMPLETE"
                validate(out)
                return out
            command = "seed/install/command.json" if mode == "receipt" else "seed/audit/command.json"
            with self.subTest(mode=mode), mock.patch.object(ap, "_command", return_value=command), \
                    mock.patch.object(ap.TrialStages, "finish", finish):
                self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: f.trial.install_trial(f.acquired["manifest_path"], "seed/bad", probe=True)
                             if mode == "receipt" else f.trial.audit(f.installed["receipt_path"], "seed/bad"))
        self.assertIs(ap.TrialStages.finish, real_finish)


class TrialIniReportTests(ProtectionFixture):
    observe = OwnedSessionTests.observe
    driver_for = OwnedSessionTests.driver_for

    def test_one_seeded_downloads_driver_report_and_bundle_disclosure(self):
        (self.game_data.parent / "Skyrim_Default.ini").write_bytes(S34N_INI)
        self.add(1, members={"One.esp": plugin(), "One.bsa": s34n_bsa()})
        self.configure_baseline()
        before = tree(self.game_data.parent), tree(self.downloads), tree(self.saves), tree(self.mo2 / "profiles/Existing")
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        with mock.patch.object(pipeline.autonomy, "load_consent", return_value={"consent_sha256": "c" * 64}):
            with ap.OwnedSession(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170", durable_close=True, reporting=True) as owned:
                self.driver_for(owned).run()
        report = json.loads((self.run / "report.json").read_bytes())
        self.assertEqual(report["result"]["terminal"], "TRIAL_INSTALLED_AUDIT_INCOMPLETE")
        self.assertEqual(report["runtime"], "NOT_RUN")
        self.assertEqual(report["ini_seed"]["schema"], "modops.autopilot-ini-seed.v2")
        self.assertEqual(report["ini_seed"]["source"], "game:Skyrim_Default.ini+my_games:SkyrimPrefs.ini")
        self.assertEqual(report["ini_seed"]["ini_files"][0]["sha256"], ap.digest(S34N_INI))
        self.assertEqual([r["name"] for r in report["ini_seed"]["ini_files"]], ["Skyrim.ini", "SkyrimCustom.ini", "SkyrimPrefs.ini"])
        self.assertEqual(report["ini_seed"]["ini_files"][2]["sha256"], ap.digest(S5A_PREFS))
        text = (self.run / "REPORT.md").read_text(encoding="utf-8")
        for phrase in ("game:Skyrim_Default.ini", ap.digest(S34N_INI), ap.digest(S5A_PREFS), "game defaults", "SkyrimCustom.ini is empty",
                       "global SkyrimPrefs.ini", "byte copy of the owner's global SkyrimPrefs.ini, taken at install", "audited INI bytes"):
            self.assertIn(phrase, text)
        self.assertNotIn("Synthetic GPU", text)  # the report carries names, sizes and SHA256 only, never the prefs bytes
        self.assertNotIn("uPersistentUuidData", (self.run / "report.json").read_text(encoding="utf-8"))
        self.assertFalse(any(g.startswith("TRIAL_INI_NOT_SEEDED:") for g in report["gaps"]))
        self.assertEqual((tree(self.game_data.parent), tree(self.downloads), tree(self.saves), tree(self.mo2 / "profiles/Existing")), before)
        self.assertTrue(owned.result["finalized"])


# S5a-PREFS: the trial profile also receives the owner's global My Games SkyrimPrefs.ini (PLAN-S5a-PREFS draft 7).
class _Entry:
    """A DirEntry stand-in with chosen metadata: a real folder cannot be made to list a case-colliding name or a cloud tag."""
    def __init__(self, name, st):
        self.name, self._st = name, st

    def stat(self, follow_symlinks=True):
        return self._st


def fake_stat(real, *, mode=None, attrs=None, tag=0):
    return mock.Mock(st_mode=real.st_mode if mode is None else mode,
                     st_file_attributes=getattr(real, "st_file_attributes", 0) if attrs is None else attrs, st_reparse_tag=tag)


class TrialPrefsReaderTests(SourceFixture):
    def setUp(self):
        super().setUp()
        self.docs = self.root / "docs"
        self.games = self.docs / "My Games" / "Skyrim Special Edition"
        self.games.mkdir(parents=True)
        self.prefs = self.games / "SkyrimPrefs.ini"
        self.prefs.write_bytes(S5A_PREFS)

    def key(self, path):
        return ap.os.path.normcase(str(path))

    @contextlib.contextmanager
    def scandir_with(self, overrides=None, inject=None):
        """Patch os.scandir: record every enumerated folder, replace chosen entries' metadata, list extra entries first."""
        overrides, inject, calls, real = overrides or {}, inject or {}, [], ap.os.scandir
        test = self

        def scandir(path):
            folder = test.key(path)
            calls.append(folder)
            inner = real(path)

            class Listing:
                def __enter__(self):
                    inner.__enter__()
                    return self

                def __exit__(self, *exc):
                    return inner.__exit__(*exc)

                def __iter__(self):
                    yield from inject.get(folder, ())
                    for entry in inner:
                        child = test.key(ap.os.path.join(folder, entry.name))
                        yield _Entry(entry.name, overrides[child]) if child in overrides else entry
            return Listing()
        with mock.patch.object(ap.os, "scandir", scandir):
            yield calls

    def never_open(self):
        return mock.patch.object(Path, "open", side_effect=AssertionError("the file must never be opened"))

    def test_a_present_file_is_read_once_through_one_handle(self):
        self.assertEqual(ap.read_trial_prefs(self.games), (S5A_PREFS, None))
        self.assertEqual(ap.read_trial_prefs(str(self.games)), (S5A_PREFS, None))
        opened = Path.open
        streams = []

        def watch(path, *args, **kwargs):
            wrapped = mock.MagicMock(wraps=opened(path, *args, **kwargs))
            wrapped.__enter__.return_value = wrapped
            wrapped.__exit__.side_effect = lambda *args: wrapped.close()
            streams.append(wrapped)
            return wrapped
        with mock.patch.object(Path, "open", watch):
            self.assertEqual(ap.read_trial_prefs(self.games), (S5A_PREFS, None))
        self.assertEqual(len(streams), 1)
        streams[0].read.assert_called_once_with((1 << 20) + 1)

    def test_a_missing_folder_and_a_missing_file_are_absent(self):
        self.prefs.unlink()
        self.assertEqual(ap.read_trial_prefs(self.games), (None, "ABSENT"))
        self.games.rmdir()
        self.assertEqual(ap.read_trial_prefs(self.games), (None, "ABSENT"))
        (self.docs / "My Games").rmdir()
        self.assertEqual(ap.read_trial_prefs(self.games), (None, "ABSENT"))

    def test_link_hardlink_oversize_and_identity_refusals_mirror_read_trial_ini(self):
        other = self.games / "other.ini"
        ap.os.link(self.prefs, other)
        with self.never_open():
            self.assertEqual(ap.read_trial_prefs(self.games), (None, "NOT_PLAIN"))  # st_nlink 2
        other.unlink()
        real = Path.lstat

        def reparse(path, *args, **kwargs):
            st = real(path, *args, **kwargs)
            if path == self.prefs:
                return mock.Mock(st_mode=st.st_mode, st_nlink=1, st_file_attributes=0x400)
            return st
        with mock.patch.object(Path, "lstat", reparse), self.never_open():
            self.assertEqual(ap.read_trial_prefs(self.games), (None, "NOT_PLAIN"))
        self.prefs.write_bytes(b"x" * ((1 << 20) + 1))
        with self.never_open():  # the size bound is decided from lstat, before any open
            self.assertEqual(ap.read_trial_prefs(self.games), (None, "TOO_LARGE"))
        self.prefs.write_bytes(S5A_PREFS)
        with mock.patch.object(Path, "open", side_effect=PermissionError("private path must not escape")):
            self.assertEqual(ap.read_trial_prefs(self.games), (None, "UNREADABLE"))
        with mock.patch.object(ap.os, "fstat", return_value=mock.Mock(st_dev=-1, st_ino=-1)):
            self.assertEqual(ap.read_trial_prefs(self.games), (None, "UNREADABLE"))

    def test_a_file_changed_between_lstat_and_open_or_during_the_read_is_unreadable(self):
        opened = Path.open

        def grow(path, *args, **kwargs):
            with open(path, "ab") as other:
                other.write(b"; grown\n")
            return opened(path, *args, **kwargs)
        with mock.patch.object(Path, "open", grow):
            self.assertEqual(ap.read_trial_prefs(self.games), (None, "UNREADABLE"))
        self.prefs.write_bytes(S5A_PREFS)

        def grow_while_reading(path, *args, **kwargs):
            wrapped = mock.MagicMock(wraps=opened(path, *args, **kwargs))
            wrapped.__enter__.return_value = wrapped
            wrapped.__exit__.side_effect = lambda *args: wrapped.close()
            inner_read = wrapped._mock_wraps.read

            def read(size=-1):
                data = inner_read(size)
                with open(path, "ab") as other:
                    other.write(b"; grown during the read\n")
                return data
            wrapped.read = read
            return wrapped
        with mock.patch.object(Path, "open", grow_while_reading):
            self.assertEqual(ap.read_trial_prefs(self.games), (None, "UNREADABLE"))

    def test_no_filesystem_call_for_a_non_local_path(self):
        guards = [mock.patch.object(ap.os, name, side_effect=AssertionError(name)) for name in ("lstat", "stat", "scandir")]
        guards += [mock.patch.object(Path, name, side_effect=AssertionError(name)) for name in ("lstat", "resolve")]
        with contextlib.ExitStack() as stack:  # removed before a failure is reported (the traceback printer uses os.lstat)
            for guard in guards:
                stack.enter_context(guard)
            self.assert_no_filesystem_call_for_non_local_paths()

    def assert_no_filesystem_call_for_non_local_paths(self):
        unc = "\\\\server\\share\\Documents\\My Games\\Skyrim Special Edition"
        self.assertEqual(ap.read_trial_prefs(unc), (None, "NOT_PLAIN"))
        self.assertEqual(ap.read_trial_prefs(Path(unc)), (None, "NOT_PLAIN"))
        with mock.patch("ctypes.WinDLL") as kernel:  # a plain volume mapping on a drive that is not FIXED (a network drive)
            k = kernel.return_value

            def fill_volume(drive_text, buffer, size):
                buffer.value = "\\Device\\HarddiskVolume7"
                return len(buffer.value) + 2
            k.QueryDosDeviceW.side_effect = fill_volume
            k.GetDriveTypeW.return_value = 4
            self.assertEqual(ap.read_trial_prefs("Z:\\Documents\\My Games\\Skyrim Special Edition"), (None, "NOT_PLAIN"))
        for text in ("", "relative\\My Games", "C:\\a\\~1\\x", "C:\\a\\\\b"):
            self.assertEqual(ap.read_trial_prefs(text), (None, "NOT_PLAIN"), text)

    def refuse_ancestor(self, node, st):
        with self.scandir_with({self.key(node): st}) as calls, self.never_open():
            self.assertEqual(ap.read_trial_prefs(self.games), (None, "NOT_PLAIN"))
        self.assertNotIn(self.key(node), calls)  # a refused node is never enumerated
        return calls

    def test_a_link_ancestor_is_refused_without_following_it(self):
        import nt
        for node in (self.docs / "My Games", self.games):
            real = ap.os.lstat(node)
            link = fake_stat(real, mode=stat.S_IFLNK, attrs=0x400, tag=0xA000000C)
            guards = [mock.patch.object(Path, "resolve", side_effect=AssertionError("resolve")),
                      mock.patch.object(ap.os.path, "realpath", side_effect=AssertionError("realpath")),
                      mock.patch.object(ap.os.path, "abspath", side_effect=AssertionError("abspath")),
                      mock.patch.object(nt, "_getfinalpathname", side_effect=AssertionError("_getfinalpathname"))]
            with self.subTest(node=node.name):
                with contextlib.ExitStack() as stack:
                    for guard in guards:
                        stack.enter_context(guard)
                    calls = self.refuse_ancestor(node, link)
                self.assertNotIn(self.key(self.games), calls)  # nothing below the refused node, and My Games itself is not listed

    def test_a_real_junction_ancestor_is_refused(self):
        target = self.root / "target"
        (target / "Skyrim Special Edition").mkdir(parents=True)
        (target / "Skyrim Special Edition" / "SkyrimPrefs.ini").write_bytes(S5A_PREFS)
        link = self.docs / "Linked"
        done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, text=True)
        if done.returncode != 0:
            self.skipTest("cannot create a junction here: " + (done.stdout + done.stderr)[:120])
        self.addCleanup(lambda: ap.os.rmdir(link) if ap.os.path.lexists(link) else None)
        with self.never_open():
            self.assertEqual(ap.read_trial_prefs(link / "Skyrim Special Edition"), (None, "NOT_PLAIN"))

    def test_no_resident_cloud_exception_and_cloud_and_non_folder_ancestors(self):
        for node in (self.docs / "My Games", self.games):
            real = ap.os.lstat(node)
            cases = {"resident cloud tag, no cloud bit": fake_stat(real, attrs=0x400, tag=0x9000601A),
                     "cloud placeholder bit": fake_stat(real, attrs=0x40000),
                     "offline bit": fake_stat(real, attrs=0x1000),
                     "recall on data access": fake_stat(real, attrs=0x400000),
                     "not a folder": fake_stat(real, mode=stat.S_IFREG)}
            for label, st in cases.items():
                with self.subTest(node=node.name, case=label):
                    self.refuse_ancestor(node, st)

    def test_the_file_metadata_and_qa_plain_problem_each_refuse_alone(self):
        real = ap.os.lstat(self.prefs)
        with self.scandir_with({self.key(self.prefs): fake_stat(real, attrs=0x400000)}), self.never_open():
            self.assertEqual(ap.read_trial_prefs(self.games), (None, "NOT_PLAIN"))
        with self.scandir_with({self.key(self.prefs): fake_stat(real, mode=stat.S_IFDIR)}), self.never_open():
            self.assertEqual(ap.read_trial_prefs(self.games), (None, "NOT_PLAIN"))
        with mock.patch.object(ap.api, "qa_plain_problem", return_value="CLOUD_PLACEHOLDER") as problem, self.never_open():
            self.assertEqual(ap.read_trial_prefs(self.games), (None, "NOT_PLAIN"))  # the walk and the file's DirEntry are clean
        problem.assert_called_once_with(self.prefs)

    def test_exactly_one_entry_per_name(self):
        real = ap.os.lstat(self.prefs)
        plain = _Entry("skyrimprefs.ini", fake_stat(real))
        with self.scandir_with({self.key(self.prefs): fake_stat(real, attrs=0x400000)}, {self.key(self.games): [plain]}), self.never_open():
            self.assertEqual(ap.read_trial_prefs(self.games), (None, "NOT_PLAIN"))
        folder = ap.os.lstat(self.docs / "My Games")
        twice = _Entry("my games", fake_stat(folder))
        with self.scandir_with(None, {self.key(self.docs): [twice]}), self.never_open():
            self.assertEqual(ap.read_trial_prefs(self.games), (None, "NOT_PLAIN"))

    def test_the_normalized_path_is_walked_and_read(self):
        spelled = self.docs / "My Games" / "gone" / ".." / "Skyrim Special Edition"
        plain, reads = [], []
        real_plain, real_read = ap.api.qa_plain_problem, ap._plain_ini_bytes
        with self.scandir_with() as calls, \
                mock.patch.object(ap.api, "qa_plain_problem", side_effect=lambda p: plain.append(p) or real_plain(p)), \
                mock.patch.object(ap, "_plain_ini_bytes", side_effect=lambda p, **kw: reads.append(p) or real_read(p, **kw)):
            self.assertEqual(ap.read_trial_prefs(spelled), (S5A_PREFS, None))
        self.assertFalse([c for c in calls if "gone" in c or ".." in c], calls)
        self.assertIn(self.key(self.games), calls)
        # qa_plain_problem and the read use the normalized file path too, never the input spelling
        self.assertEqual((plain, reads), ([self.prefs], [self.prefs]))
        for used in plain + reads:
            self.assertFalse(".." in str(used) or "gone" in str(used), used)

    def test_after_the_first_lstat_a_vanished_file_or_growth_is_unreadable_not_absent_or_too_large(self):
        with vanish_after_first_lstat(self.prefs):  # the post-read re-lstat finds no file
            self.assertEqual(ap.read_trial_prefs(self.games), (None, "UNREADABLE"))
        with mock.patch.object(Path, "open", side_effect=FileNotFoundError("gone after the lstat")):  # the open finds no file
            self.assertEqual(ap.read_trial_prefs(self.games), (None, "UNREADABLE"))
        with overlong_read():  # the lstat size was within the limit, the read returns one byte too many
            self.assertEqual(ap.read_trial_prefs(self.games), (None, "UNREADABLE"))
        # the verdicts of the first lstat alone stay
        self.prefs.unlink()
        self.assertEqual(ap.read_trial_prefs(self.games), (None, "ABSENT"))
        self.prefs.write_bytes(b"x" * ((1 << 20) + 1))
        self.assertEqual(ap.read_trial_prefs(self.games), (None, "TOO_LARGE"))


class TrialPrefsSeedTests(TrialFixture):
    """seed_ini under the v2 record: the path, the all-or-nothing writes and the closed record."""
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(ap, "read_trial_ini", return_value=(S34N_INI, None))
        patch.start()
        self.addCleanup(patch.stop)
        self.prepare_trial()
        self.count = 0

    def seed(self):
        self.count += 1
        self.trial.ini_seed_rel = None
        prefix = f"prefs/seed{self.count}"
        self.trial.seed_ini(prefix)
        return prefix, json.loads(self.store.read(prefix + "/ini-seed.json"))

    def ini_files(self, prefix):
        return [r["path"] for r in self.files if r["path"].startswith(prefix + "/ini/")]

    def test_the_default_path_is_the_documents_my_games_folder(self):
        seen = []
        real = ap.read_trial_prefs
        with mock.patch.object(ap, "read_trial_prefs", side_effect=lambda path: seen.append(path) or real(path)):
            self.seed()
        self.assertEqual(seen, [self.prefs_docs / "My Games" / "Skyrim Special Edition"])

    def test_an_explicit_folder_wins_and_construction_never_resolves_documents(self):
        with mock.patch.object(modops, "qa_documents_dir", side_effect=AssertionError("resolved in __init__")) as documents:
            self.trial = ap.TrialStages(self.store, self.trial.paths["plan"], "hardware.json", self.mo2, "Autopilot", self.policy,
                                        before_mutation=self.before, owner_active=self.active)
            documents.assert_not_called()
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        (elsewhere / "SkyrimPrefs.ini").write_bytes(b"[Display]\n")
        self.trial.my_games = elsewhere
        prefix, record = self.seed()
        self.assertEqual(self.store.read(prefix + "/ini/SkyrimPrefs.ini"), b"[Display]\n")

    def test_v2_writes_three_files_and_the_record_in_receipt_order(self):
        prefix, record = self.seed()
        bodies = {"Skyrim.ini": S34N_INI, "SkyrimCustom.ini": b"", "SkyrimPrefs.ini": S5A_PREFS}
        self.assertEqual(record, {"schema": "modops.autopilot-ini-seed.v2", "source": "game:Skyrim_Default.ini+my_games:SkyrimPrefs.ini",
                                  "ini_files": [{"name": n, "source": n, "bytes": len(b), "sha256": ap.digest(b)} for n, b in bodies.items()],
                                  "not_seeded": None})
        self.assertEqual(self.ini_files(prefix), [f"{prefix}/ini/{n}" for n in bodies])
        for name, body in bodies.items():
            self.assertEqual(self.store.read(f"{prefix}/ini/{name}"), body)
        self.assertEqual(list(bodies), sorted(bodies))  # the order of ni_ini_files' normalization
        self.assertEqual([r["name"] for r in self.trial.seed_binding()], list(bodies))

    def test_a_prefs_failure_writes_nothing_and_records_the_prefs_reason(self):
        prefs = self.my_games / "SkyrimPrefs.ini"
        for reason in ("ABSENT", "NOT_PLAIN", "TOO_LARGE"):
            if prefs.is_dir():
                prefs.rmdir()
            prefs.unlink(missing_ok=True)
            if reason == "NOT_PLAIN":
                prefs.mkdir()
            elif reason == "TOO_LARGE":
                prefs.write_bytes(b"x" * ((1 << 20) + 1))
            with self.subTest(reason=reason):
                prefix, record = self.seed()
                self.assertEqual((record["ini_files"], record["not_seeded"]), ([], "PREFS_" + reason))
                self.assertEqual(self.ini_files(prefix), [])  # not even Skyrim.ini
                self.assertEqual(self.trial.seed_binding(), [])
        with mock.patch.object(ap, "read_trial_prefs", return_value=(None, "UNREADABLE")):
            prefix, record = self.seed()
            self.assertEqual((record["ini_files"], record["not_seeded"]), ([], "PREFS_UNREADABLE"))
            self.assertEqual(self.ini_files(prefix), [])

    def test_an_unresolved_documents_folder_is_prefs_unresolved(self):
        with mock.patch.object(modops, "qa_documents_dir", side_effect=ValueError("DOCUMENTS_UNRESOLVED")):
            prefix, record = self.seed()
        self.assertEqual((record["ini_files"], record["not_seeded"]), ([], "PREFS_UNRESOLVED"))
        self.assertEqual(self.ini_files(prefix), [])

    def test_the_skyrim_ini_reason_wins_and_nothing_is_written(self):
        with mock.patch.object(ap, "read_trial_ini", return_value=(None, "LISTS_INCOMPLETE")):
            prefix, record = self.seed()
        self.assertEqual((record["ini_files"], record["not_seeded"]), ([], "LISTS_INCOMPLETE"))
        self.assertEqual(self.ini_files(prefix), [])

    def test_the_report_gap_names_the_missing_prefs_seed(self):
        (self.my_games / "SkyrimPrefs.ini").unlink()
        prefix, record = self.seed()
        # the projection collects the gap from a stages/NNNNN-install/ini-seed.json record
        self.store.json("stages/00001-install/ini-seed.json", record, "install")
        run = {"files": [self.store.record("stages/00001-install/ini-seed.json")], "outcomes": [], "ledger": None, "counters": {},
               "self_sha256": "a" * 64, "inputs": {}, "policy_sha256": "b" * 64, "consent_sha256": "c" * 64, "active": None}
        report = ap.TerminalReport.project(run, self.store, {"terminal": "AUDIT_FINDINGS", "code": "AUDIT_FINDINGS"}, [])
        self.assertIn("TRIAL_INI_NOT_SEEDED:PREFS_ABSENT", report["gaps"])


class TrialPrefsConstructorTests(TrialFixture):
    """TrialStages(..., my_games=...) given to the constructor is the folder the seed reads; Documents is never resolved."""

    def test_the_constructor_argument_is_seeded_and_installed_without_resolving_documents(self):
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        body = b"[Display]\r\nbBorderless=0\r\n; from the constructor folder\r\n"
        (elsewhere / "SkyrimPrefs.ini").write_bytes(body)
        self.assertNotEqual(body, S5A_PREFS)
        with mock.patch.object(ap, "read_trial_ini", return_value=(S34N_INI, None)), \
                mock.patch.object(modops, "qa_documents_dir", side_effect=AssertionError("Documents must not be resolved")) as documents:
            self.prepare_trial(my_games=elsewhere)
            self.assertEqual(self.trial.my_games, elsewhere)
            acquired = self.trial.acquire("ctor/acquire")
            installed = self.trial.install_trial(acquired["manifest_path"], "ctor/install")
        documents.assert_not_called()
        record = json.loads(self.store.read("ctor/install/ini-seed.json"))
        self.assertEqual(record["not_seeded"], None)
        self.assertEqual(record["ini_files"][2], {"name": "SkyrimPrefs.ini", "source": "SkyrimPrefs.ini", "bytes": len(body), "sha256": ap.digest(body)})
        profile = self.mo2 / "profiles" / installed["document"]["profile"]["name"]
        self.assertEqual((profile / "SkyrimPrefs.ini").read_bytes(), body)


class TrialPrefsRecordTests(SourceFixture):
    V1 = "modops.autopilot-ini-seed.v1"
    V2 = "modops.autopilot-ini-seed.v2"
    S1, S2 = "game:Skyrim_Default.ini", "game:Skyrim_Default.ini+my_games:SkyrimPrefs.ini"

    def rows(self, names=("Skyrim.ini", "SkyrimCustom.ini", "SkyrimPrefs.ini"), custom=b""):
        bodies = {"Skyrim.ini": S34N_INI, "SkyrimCustom.ini": custom, "SkyrimPrefs.ini": S5A_PREFS}
        return [{"name": n, "source": n, "bytes": len(bodies[n]), "sha256": ap.digest(bodies[n])} for n in names]

    def record(self, schema, source, rows, reason=None):
        return ap.canonical({"schema": schema, "source": source, "ini_files": rows, "not_seeded": reason})

    def test_v1_is_accepted_unchanged_and_v2_is_accepted(self):
        v1 = self.record(self.V1, self.S1, self.rows(("Skyrim.ini", "SkyrimCustom.ini")))
        self.assertEqual(ap.ini_seed_record(v1)["schema"], self.V1)
        v2 = self.record(self.V2, self.S2, self.rows())
        self.assertEqual(ap.ini_seed_record(v2)["schema"], self.V2)
        empty = self.record(self.V2, self.S2, [], "PREFS_ABSENT")
        self.assertEqual(ap.ini_seed_record(empty)["not_seeded"], "PREFS_ABSENT")
        for reason in ("ABSENT", "NOT_PLAIN", "TOO_LARGE", "UNREADABLE", "INI_UNREADABLE", "LISTS_INCOMPLETE", "PREFS_UNRESOLVED",
                       "PREFS_NOT_PLAIN", "PREFS_TOO_LARGE", "PREFS_UNREADABLE"):
            self.assertEqual(ap.ini_seed_record(self.record(self.V2, self.S2, [], reason))["not_seeded"], reason)
        self.assertEqual(ap.ini_seed_record(self.record(self.V2, self.S2, self.rows(custom=b"")))["not_seeded"], None)
        big = self.rows()
        big[2].update(bytes=0, sha256=ap.digest(b""))
        self.assertEqual(ap.ini_seed_record(self.record(self.V2, self.S2, big))["ini_files"][2]["bytes"], 0)  # a prefs row of 0 bytes
        big[2].update(bytes=(1 << 20) + 1)
        self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: ap.ini_seed_record(self.record(self.V2, self.S2, big)))

    def test_refused_shapes(self):
        cases = {
            "v2 with two rows": self.record(self.V2, self.S2, self.rows(("Skyrim.ini", "SkyrimCustom.ini"))),
            "v2 in draft 1's order": self.record(self.V2, self.S2, self.rows(("Skyrim.ini", "SkyrimPrefs.ini", "SkyrimCustom.ini"))),
            "v2 with a non-empty SkyrimCustom.ini": self.record(self.V2, self.S2, self.rows(custom=b"[General]\n")),
            "a PREFS_ reason in v1": self.record(self.V1, self.S1, [], "PREFS_ABSENT"),
            "v1 with three rows": self.record(self.V1, self.S1, self.rows()),
            "v1 schema with the v2 source": self.record(self.V1, self.S2, self.rows(("Skyrim.ini", "SkyrimCustom.ini"))),
            "v2 schema with the v1 source": self.record(self.V2, self.S1, self.rows()),
            "v2 with an unknown reason": self.record(self.V2, self.S2, [], "PREFS_OTHER"),
            "v2 reason with rows": self.record(self.V2, self.S2, self.rows(), "PREFS_ABSENT"),
        }
        for label, raw in cases.items():
            with self.subTest(label):
                self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: ap.ini_seed_record(raw))

    def test_the_report_text_for_v1_and_v2_and_the_prefs_gaps(self):
        old = "MO2 copies the owner's global SkyrimPrefs.ini at first open"
        new = "SkyrimPrefs.ini is a byte copy of the owner's global SkyrimPrefs.ini, taken at install"
        for i, (schema, source, names) in enumerate(((self.V1, self.S1, ("Skyrim.ini", "SkyrimCustom.ini")),
                                                     (self.V2, self.S2, ("Skyrim.ini", "SkyrimCustom.ini", "SkyrimPrefs.ini")))):
            rel = f"stages/{i + 1:05d}-install/ini-seed.json"
            self.store.json(rel, json.loads(self.record(schema, source, self.rows(names))), "install")
            run = {"files": [self.store.record(rel)], "outcomes": [], "ledger": None, "counters": {},
                   "self_sha256": "a" * 64, "inputs": {}, "policy_sha256": "b" * 64, "consent_sha256": "c" * 64, "active": None}
            doc = ap.TerminalReport.project(run, self.store, {"terminal": "AUDIT_FINDINGS", "code": "AUDIT_FINDINGS"}, [])
            text = ap.TerminalReport.render(doc).decode("utf-8")
            with self.subTest(schema=schema):
                self.assertIn(old if schema == self.V1 else new, text)
                self.assertNotIn(new if schema == self.V1 else old, text)
        for i, reason in enumerate(("PREFS_ABSENT", "PREFS_NOT_PLAIN", "PREFS_TOO_LARGE", "PREFS_UNREADABLE", "PREFS_UNRESOLVED")):
            rel = f"stages/{i + 10:05d}-install/ini-seed.json"
            self.store.json(rel, json.loads(self.record(self.V2, self.S2, [], reason)), "install")
            run = {"files": [self.store.record(rel)], "outcomes": [], "ledger": None, "counters": {},
                   "self_sha256": "a" * 64, "inputs": {}, "policy_sha256": "b" * 64, "consent_sha256": "c" * 64, "active": None}
            report = ap.TerminalReport.project(run, self.store, {"terminal": "AUDIT_FINDINGS", "code": "AUDIT_FINDINGS"}, [])
            self.assertIn("TRIAL_INI_NOT_SEEDED:" + reason, report["gaps"])



# S6b: fast synthetic budget/contract checks; exactly one full flagged run.
S6B_COUNTERS = ("network_requests", "network_bytes", "nexus_requests", "disk_bytes")
# Distinct per component: a swapped or reordered mapping can never pass unseen.
S6B_DISTINCT = {"network_requests": 1, "network_bytes": 20, "nexus_requests": 300, "disk_bytes": 4000}


def series_golden_results():
    def build(*args, counters, **kwargs):
        return dict(summary_v2(*args, formal="PASS", source="checkout", **kwargs), counters=counters)
    return {
        "FINAL": build("FINAL", "DEFER", 4, "TOOLS_RUNNING", counters=dict(S6B_DISTINCT)),
        "FINAL-AUDITED": build("FINAL", "TRIAL_INSTALLED_AUDITED", 0, "TRIAL_INSTALLED_AUDITED", counters=dict(S6B_DISTINCT)),
        "REFUSED": build("REFUSED", "DEFER", 4, "TOOLS_RUNNING", reusable=True, counters=None),
        "EXHAUSTED": build("REFUSED", "CAP_REACHED", 3, "CAP_REACHED", reusable=True,
                           details={"bound": "nexus_requests", "limit": 0}, counters=None),
    }


def caps_reads(source):
    """Qualified owner of every read of a "caps" key (subscript or .get), in source order."""
    found = []

    def visit(node, owner):
        for child in ast.iter_child_nodes(node):
            name = owner
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = owner + [child.name]
            if (isinstance(child, ast.Subscript) and isinstance(child.slice, ast.Constant) and child.slice.value == "caps"
                    or isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute) and child.func.attr == "get"
                    and child.args and isinstance(child.args[0], ast.Constant) and child.args[0].value == "caps"):
                found.append(".".join(owner))
            visit(child, name)
    visit(ast.parse(source), [])
    return found


class SeriesSpentTests(ProtectionFixture):
    cli = ProductTests.cli
    argv = ProductTests.argv

    def setUp(self):
        super().setUp()
        self.spent = dict.fromkeys(S6B_COUNTERS, 1)
        patch = mock.patch.object(pipeline.autonomy, "load_consent", return_value={"consent_sha256": "c" * 64})
        patch.start()
        self.addCleanup(patch.stop)

    def entry(self, **kwargs):
        return ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170",
                                series_spent=self.spent, **kwargs)

    def journal(self, spent=None):
        return ap.RunJournal.create(self.run, pipeline.autonomy.status(), self.policy, self.inputs,
                                    preflight=lambda: None, check=lambda: None, series_spent=spent)

    def test_effective_caps_only_narrow_and_never_mutate_policy(self):
        caps = self.policy["caps"]
        before = ap.canonical(self.policy)
        self.assertIs(ap.effective_caps(caps, None), caps)
        narrowed = ap.effective_caps(caps, self.spent)
        self.assertEqual(narrowed, {k: v - self.spent.get(k, 0) for k, v in caps.items()})
        for key in S6B_COUNTERS:
            self.assertEqual(ap.effective_caps(caps, dict(self.spent, **{key: 1 << 42}))[key], 0)
        for bad in ({}, dict(self.spent, extra=0), dict(self.spent, disk_bytes=True),
                    dict(self.spent, disk_bytes=-1), dict(self.spent, disk_bytes="1"),
                    dict(self.spent, disk_bytes=(1 << 42) + 1)):
            with self.subTest(bad=bad), self.assertRaises(ap.Stop):
                ap.effective_caps(caps, bad)
        self.assertEqual(ap.canonical(self.policy), before)

    def test_cli_all_four_canonical_or_usage_error(self):
        self.run = self.root / "fresh-series-cli"
        flags = [word for key in S6B_COUNTERS for word in ("--series-spent-" + key.replace("_", "-"), "0")]
        before = tree(self.mo2)
        for bad in ("-0", "+1", "01", "1.0", "1e2", "-1", " 1", str((1 << 42) + 1)):
            with self.subTest(value=bad):
                self.assertEqual(self.cli(self.argv() + flags[:-1] + [bad])[0], 2)
                self.assertFalse(self.run.exists())
        for count in (2, 4, 6):
            self.assertEqual(self.cli(self.argv() + flags[:count])[0], 2)
            self.assertFalse(self.run.exists())
        for key in S6B_COUNTERS:
            for limit in (self.policy["caps"][key], 1 << 42):
                options = dict.fromkeys(S6B_COUNTERS, 0) | {key: limit}
                argv = [word for name, value in options.items() for word in ("--series-spent-" + name.replace("_", "-"), str(value))]
                code, stdout, _ = self.cli(self.argv() + argv)
                self.assertEqual(code, 3)
                self.assertIn("CAP_REACHED", stdout)
                self.assertFalse(self.run.exists())
        self.assertEqual(tree(self.mo2), before)

    def test_cli_the_further_budget_items_reach_exactly_their_own_keys_and_need_all_four_counters(self):
        self.run = self.root / "fresh-extra-cli"
        four = [word for key in S6B_COUNTERS for word in ("--series-spent-" + key.replace("_", "-"), "0")]
        extra = {"download_bytes": 4, "attempts": 1, "exclusions": 2, "stage_seconds": 3}
        more = [word for key, value in extra.items() for word in ("--series-spent-" + key.replace("_", "-"), str(value))]
        for refused in (more, four[:-2] + more, more[:2]):
            self.assertEqual(self.cli(self.argv() + refused)[0], 2)
        for bad in ("-1", "-0", "01", "1.0", "1e2", " 1", str((1 << 42) + 1)):
            self.assertEqual(self.cli(self.argv() + four + ["--series-spent-attempts", bad])[0], 2)
        # Execute the real CLI and owned pipeline using only the fixture's local transport.
        from test_modops_autonomy_supply import runner
        self.add()
        self.configure_baseline()
        entry = ap.run_downloads
        def synthetic(*args, **kwargs):
            return entry(*args, **kwargs, query_once=self.durable_wire, wait=self.wait, runner=runner(), main=modops.main)
        with mock.patch.object(ap, "run_downloads", side_effect=synthetic):
            code, stdout, stderr = self.cli(self.argv() + four + more)
        self.assertEqual(code, 0, (stdout, stderr))
        supply = modops.toolkit_sibling("autonomy_supply")
        final = supply.AcqLedger.load(self.run / ap.LEDGER_REL)
        doc = json.loads((self.run / "run.json").read_bytes())
        for key in ap.SERIES_REPORTED:
            self.assertEqual(final.counters[key], extra[key] + doc["counters"].get(key, 0))
        self.assertEqual(ap.document_caps((ap.canonical(self.policy), self.policy), doc)["stage_wall_seconds"],
                         self.policy["caps"]["stage_wall_seconds"] - extra["stage_seconds"])
        # A fresh carried ledger admits only the remaining allowance; a failed charge changes no bytes.
        carried = final.carry(self.root / "budget-consumption.json")
        for key in extra:
            remaining = carried.caps[key] - carried.counters[key]
            if remaining:
                carried.charge(**{key: remaining})
            before = carried.path.read_bytes()
            with self.assertRaises(supply.LedgerError) as exhausted:
                carried.charge(**{key: 1})
            self.assertEqual(exhausted.exception.bound, key)
            self.assertEqual(carried.path.read_bytes(), before)

    def test_exhaustion_is_guarded_reusable_refusal_before_claim(self):
        self.run = self.root / "new-series-run"
        for key in S6B_COUNTERS:
            for extra in (0, 1):
                self.spent = dict.fromkeys(S6B_COUNTERS, 0)
                self.spent[key] = self.policy["caps"][key] + extra
                report = self.root / (key + str(extra) + ".json")
                before = tree(self.run), tree(self.mo2)
                with mock.patch.object(ap.RunOwnership, "acquire", side_effect=AssertionError("no claim")):
                    result = self.entry(report=report)
                self.assertEqual((result["terminal"], result["exit"], result["run_reusable"]), ("CAP_REACHED", 3, True))
                expected = dict(summary_v2("REFUSED", "CAP_REACHED", 3, "CAP_REACHED", reusable=True,
                    details={"bound": key, "limit": 0}, formal="NOT_CONFIGURED", source="none"),
                    schema="modops.autopilot-summary.v3", counters=None)
                self.assertEqual(json.loads(report.read_bytes()), expected)
                self.assertEqual((tree(self.run), tree(self.mo2)), before)

    def test_existing_directory_with_flags_refuses_before_summary_guard(self):
        for occupied in (False, True):
            if occupied:
                (self.run / "foreign").write_bytes(b"keep")
            before = tree(self.root)
            with mock.patch.object(ap, "summary_destination", side_effect=AssertionError("unguarded")):
                result = self.entry(report=self.root / "summary.json")
            self.assertEqual((result["code"], result["exit"]), ("AUTOPILOT_SERIES_SPENT_INVALID", 1))
            self.assertEqual(tree(self.root), before)

    def test_v1_exact_bytes_and_v2_closed_fixed_baseline_and_effective_validation(self):
        j = self.journal()
        v1 = copy.deepcopy(j.state)
        self.assertNotIn("series_spent", v1)
        self.assertEqual(v1["schema"], "modops.autopilot-run.v1")
        self.assertEqual((self.run / "run.json").read_bytes(), ap.canonical(v1))
        self.run = self.root / "v2-run"
        j2 = self.journal(self.spent)
        v2 = copy.deepcopy(j2.state)
        legacy = dict(v2, schema="modops.autopilot-run.v1", started=v1["started"], captured_on=v1["captured_on"])
        del legacy["series_spent"]
        legacy["self_sha256"] = ap.digest(ap.canonical({k: v for k, v in legacy.items() if k != "self_sha256"}))
        self.assertEqual(ap.canonical(legacy), ap.canonical(v1))
        self.assertEqual((self.run / ap.RUN_MARKER).read_bytes(), ap.RUN_MARKER_BYTES)
        self.assertEqual(ap.RunJournal.inspect(self.run, pipeline.autonomy.status(), self.policy, self.inputs), v2)
        self.assertEqual(j2.caps, ap.effective_caps(self.policy["caps"], self.spent))
        for change in ({"series_spent": None}, {"series_spent": {}}, {"schema": "modops.autopilot-run.v1"},
                       {"counters": dict(v2["counters"], network_requests=self.policy["caps"]["network_requests"])}):
            bad = dict(v2, **change)
            bad["self_sha256"] = ap.digest(ap.canonical({k: v for k, v in bad.items() if k != "self_sha256"}))
            self.stopped("AUTOPILOT_RUN_INVALID", lambda: ap.RunJournal._validate(bad, j2.caps))
        j2.state["series_spent"]["network_bytes"] += 1
        self.stopped("AUTOPILOT_RUN_CHANGED", j2.checkpoint)

    def test_narrowed_adapter_request_byte_and_disk_bounds(self):
        for key in S6B_COUNTERS:
            spent = dict.fromkeys(S6B_COUNTERS, 0)
            spent[key] = self.policy["caps"][key] - 10
            caps = ap.effective_caps(self.policy["caps"], spent)
            a = ap.Artifacts(self.run, [], {}, caps, checkpoint=lambda: None, check=lambda: None, series_spent=spent)
            if key == "disk_bytes":
                self.stopped("CAP_REACHED", lambda: a.charge(11))
                a.charge(10)
            elif key == "network_bytes":
                def limited(query, variables, **bounds):
                    self.assertEqual(bounds["max_bytes"], 10)
                    error = modops.ModopsError("NEXUS_RESPONSE_LIMIT", "limit")
                    error.response_bytes = 10
                    raise error
                adapter = ap.NexusAdapter(a, query_once=limited, wait=self.fail)
                error = self.stopped("CAP_REACHED", lambda: adapter.identify(md5="a" * 32))
                self.assertEqual(error.details, {"bound": key, "limit": 10})
            else:
                a.counters[key] = 10
                adapter = ap.NexusAdapter(a, query_once=lambda *a, **kw: self.fail("transport"), wait=self.fail)
                error = self.stopped("CAP_REACHED", lambda: adapter.identify(md5="a" * 32))
                self.assertEqual(error.details, {"bound": key, "limit": 10})

    def test_planner_uses_remaining_disk_and_source_has_single_policy_caps_constructor(self):
        self.spent["disk_bytes"] = self.policy["caps"]["disk_bytes"] - (8 << 20)
        result = ap.planning_request(self.hw, self.policy, {"disk_bytes": 2 << 20},
            ap.default_plugin_slots(self.game_data, lambda: None), "1.6.1170", ["nexus.1.10"], series_spent=self.spent)
        self.assertEqual(result["budgets"]["disk_mib"], 6)
        source = Path(ap.__file__).read_text(encoding="utf-8")
        # Any spelling of a "caps" read, aliased or .get(), outside the two sanctioned owners.
        self.assertEqual(caps_reads(source), ["policy_caps", "PreflightEvidence.read"])
        for snippet in ('config["caps"]["attempts"]', "cfg['caps']", 'cfg.get("caps")', "cfg.get('caps', {})",
                        'self.policy[1]["caps"]'):
            with self.subTest(snippet=snippet):
                self.assertEqual(caps_reads("def stage(cfg):\n    return " + snippet), ["stage"])

    def test_plan_downloads_caps_binding_receives_the_baseline(self):
        caps = ap.effective_caps(self.policy["caps"], self.spent)
        store = ap.Artifacts(self.run, [], {}, caps, checkpoint=lambda: None, check=lambda: None, series_spent=self.spent)
        store.json("hardware.json", self.hw, "hardware")
        facts, requirements = self.candidates(count=1)
        with mock.patch.object(ap, "planning_request", side_effect=ap.Stop("REACHED_REQUEST")) as called:
            self.stopped("REACHED_REQUEST", lambda: ap.plan_downloads(store, facts, requirements, self.policy,
                "2026-10-07", "1.6.1170", "hardware.json", self.game_data, self.mo2))
        self.assertEqual(called.call_args.kwargs["series_spent"], self.spent)
        store.caps = self.policy["caps"]
        self.stopped("AUTOPILOT_POLICY_MISMATCH", lambda: ap.plan_downloads(store, facts, requirements, self.policy,
            "2026-10-07", "1.6.1170", "hardware.json", self.game_data, self.mo2))

    def test_small_disk_remainder_is_refused_after_the_summary_guard_not_before(self):
        self.run = self.root / "new-series-run"
        self.spent = dict.fromkeys(S6B_COUNTERS, 0)
        # Positive but below the minimal journal reservation (2 * RUN_LIMIT + marker).
        self.spent["disk_bytes"] = self.policy["caps"]["disk_bytes"] - 1000000
        report = self.root / "small.json"
        before = tree(self.run), tree(self.mo2)
        with mock.patch.object(ap.RunOwnership, "acquire", side_effect=AssertionError("no claim")):
            result = self.entry(report=report)
        self.assertEqual((result["terminal"], result["exit"], result["run_reusable"]), ("CAP_REACHED", 3, False))
        self.assertNotIn("summary", result)  # written, not NOT_WRITTEN / AUTOPILOT_SUMMARY_UNGUARDED
        # Resulting shape: guarded v3 REFUSED CAP_REACHED, counters null, limit = the effective cap, never reusable.
        expected = dict(summary_v2("REFUSED", "CAP_REACHED", 3, "CAP_REACHED", reusable=False,
            details={"bound": "disk_bytes", "limit": 1000000}, formal="NOT_CONFIGURED", source="none"),
            schema="modops.autopilot-summary.v3", counters=None)
        self.assertEqual(json.loads(report.read_bytes()), expected)
        self.assertEqual((tree(self.run), tree(self.mo2)), before)

    def _late_counter_read_failure(self, report_of, exc):
        self.run = self.root / "new-series-run"
        final = {"finalized": True, "phase": "FINAL", "terminal": "TRIAL_INSTALLED_AUDITED", "exit": 0,
                 "code": "TRIAL_INSTALLED_AUDITED", "runtime": "NOT_RUN"}
        written = []

        class Owned:
            closed, result = True, final

            def __init__(owned, *args, **kwargs):
                owned.p = ap.api.argparse.Namespace(run=self.run, snapshot=None, policy=None, inputs=None)
                owned.j = ap.api.argparse.Namespace(artifacts=ap.api.argparse.Namespace(charge=lambda n: None))

            def __enter__(owned):
                return owned

            def __exit__(owned, *exc):
                return False

            def driver(owned, **kwargs):
                return ap.api.argparse.Namespace(run=lambda: None)
        with mock.patch.object(ap, "OwnedSession", Owned), \
                mock.patch.object(ap, "summary_destination", side_effect=lambda p, report, **kw: (
                    None if report == self.run / "report.json" else written.append)), \
                mock.patch.object(ap.RunJournal, "inspect", side_effect=exc):
            result = self.entry(report=report_of(self.run))
        return result, written

    def test_post_final_counter_read_failure_keeps_the_final_result_and_forfeits_only_the_summary(self):
        result, written = self._late_counter_read_failure(lambda run: self.root / "late.json", ap.Stop("AUTOPILOT_RUN_CHANGED"))
        self.assertEqual((result["terminal"], result["exit"], result["finalized"]), ("TRIAL_INSTALLED_AUDITED", 0, True))
        self.assertNotIn("counters", result)
        self.assertEqual((result["summary"], result["summary_error"]), ("NOT_WRITTEN", "AUTOPILOT_RUN_CHANGED"))
        self.assertEqual(written, [])

    def test_post_final_counter_read_failure_of_a_canonical_only_report_stays_canonical_only(self):
        # N1: report.json was published by the closure; a failed counters read must not turn it into NOT_WRITTEN.
        result, written = self._late_counter_read_failure(lambda run: run / "report.json", ap.Stop("AUTOPILOT_RUN_CHANGED"))
        self.assertEqual((result["terminal"], result["exit"], result["finalized"]), ("TRIAL_INSTALLED_AUDITED", 0, True))
        self.assertNotIn("counters", result)
        self.assertNotIn("summary", result)
        self.assertNotIn("summary_error", result)
        self.assertEqual(written, [])

    def test_post_final_counter_read_failure_without_a_code_is_not_called_a_write_failure(self):
        result, _ = self._late_counter_read_failure(lambda run: self.root / "late.json", KeyError("x"))
        self.assertEqual((result["summary"], result["summary_error"]), ("NOT_WRITTEN", "AUTOPILOT_RUN_INVALID"))

    def test_only_a_v2_run_document_may_carry_a_series_baseline(self):
        bound = (ap.canonical(self.policy), self.policy)
        v1, v2 = "modops.autopilot-run.v1", "modops.autopilot-run.v2"
        self.assertEqual(ap.document_caps(bound, {"schema": v1}), self.policy["caps"])
        self.assertEqual(ap.document_caps(bound, {"schema": v2, "series_spent": self.spent}),
                         ap.effective_caps(self.policy["caps"], self.spent))
        for schema in (v1, "modops.autopilot-run.v9"):
            for baseline in ({}, self.spent, None):
                with self.subTest(schema=schema, baseline=baseline):
                    self.stopped("AUTOPILOT_RUN_INVALID", lambda: ap.document_caps(
                        bound, {"schema": schema, "series_spent": baseline}))
        self.journal()
        raw = json.loads((self.run / "run.json").read_bytes())
        raw["series_spent"] = {}
        (self.run / "run.json").write_bytes(ap.canonical(raw))
        self.stopped("AUTOPILOT_RUN_INVALID", lambda: ap.RunJournal.inspect(
            self.run, pipeline.autonomy.status(), self.policy, self.inputs))

    def test_flagged_prerun_refusal_never_advises_reusing_the_same_run(self):
        self.run = self.root / "new-series-run"
        with mock.patch.object(ap.OwnedSession, "bindings", side_effect=ap.Stop("NO_OBSERVATION_OWNER_ACTIVE", "DEFER", 4)):
            flagged = self.entry(report=self.root / "flagged.json")
            control = ap.run_downloads(self.root / "plain-run", self.downloads, self.mo2, "Synthetic", "1.6.1170")
        # run_reusable stays the launcher's retry gate; the flags refuse every existing directory.
        self.assertTrue(flagged["run_reusable"])
        self.assertTrue(flagged["next_action"].endswith("use a new empty --run."), flagged["next_action"])
        self.assertNotIn("may be reused", flagged["next_action"])
        self.assertIn("the same empty --run may be reused.", control["next_action"])

    def test_exhaustion_summary_shape_is_closed_to_counter_bounds_limit_zero_and_flags(self):
        refused = dict(summary_v2("REFUSED", "CAP_REACHED", 3, "CAP_REACHED", reusable=True,
                                  details={"bound": "disk_bytes", "limit": 0}), counters=None)
        for key in S6B_COUNTERS:
            doc = ap.summary_document(dict(refused, details={"bound": key, "limit": 0}), series=True)
            self.assertEqual((doc["run_reusable"], doc["details"]), (True, {"bound": key, "limit": 0}))
        for details in ({"bound": "disk_bytes", "limit": 1}, {"bound": "attempts", "limit": 0},
                        {"bound": "attempts", "limit": 10}):
            with self.subTest(details=details):
                self.stopped("AUTOPILOT_SUMMARY_INVALID", lambda: ap.summary_document(dict(refused, details=details), series=True))
        # Without the flags nothing is exhaustion: the reusable CAP_REACHED is refused.
        self.stopped("AUTOPILOT_SUMMARY_INVALID", lambda: ap.summary_document(refused))
        # A finalized summary is never reusable.
        final = dict(refused, finalized=True, phase="FINAL", counters=dict(S6B_DISTINCT))
        self.stopped("AUTOPILOT_SUMMARY_INVALID", lambda: ap.summary_document(final, series=True))

    def test_v3_counter_projection_is_closed_and_phase_bound(self):
        counters = dict(S6B_DISTINCT)
        final = dict(summary_v2("FINAL", "DEFER", 4, "TOOLS_RUNNING", formal="PASS"), counters=counters)
        self.assertEqual(ap.summary_document(final, series=True), dict(final, schema="modops.autopilot-summary.v3"))
        for bad in (None, {}, dict(counters, extra=1), dict(counters, disk_bytes=True),
                    dict(counters, disk_bytes=-1), dict(counters, disk_bytes=(1 << 42) + 1), dict(counters, attempts=True), dict(counters, exclusions=-1), dict(counters, download_bytes="1")):
            self.stopped("AUTOPILOT_SUMMARY_INVALID", lambda: ap.summary_document(dict(final, counters=bad), series=True))
        # AUTO-S0 repair D8: the further shared budget items are optional members of the same closed object, never required
        wider = dict(counters, download_bytes=5, attempts=6, exclusions=7)
        self.assertEqual(ap.summary_document(dict(final, counters=wider), series=True), dict(final, counters=wider, schema="modops.autopilot-summary.v3"))
        for phase in ("REFUSED", "EXISTING", "INTERRUPTED"):
            result = (summary_v2(phase, "DEFER", 4, "TOOLS_RUNNING") if phase == "REFUSED" else
                      summary_v2(phase, None, 3 if phase == "EXISTING" else 1,
                                 "AUTOPILOT_RUN_EXISTS" if phase == "EXISTING" else "HARD_STOP_INTERRUPTED",
                                 recorded="DEFER" if phase == "EXISTING" else "HARD_STOP"))
            self.assertIsNone(ap.summary_document(dict(result, counters=counters), series=True)["counters"])

    def test_one_flagged_pipeline_all_caps_bindings_final_journal_report_and_status(self):
        from test_modops_autonomy_supply import runner
        self.run = self.root / "new-series-run"
        self.add()
        self.configure_baseline()
        before = ap.canonical(self.policy)
        report = self.root / "summary.json"
        def wire(query, variables, **bounds):
            doc = json.loads((self.run / "run.json").read_bytes())
            self.checkpoints.append((doc["files"], doc["counters"]))
            return self.wire(query, variables, **bounds)
        result = self.entry(report=report, query_once=wire, wait=self.wait, runner=runner())
        self.assertEqual((result["terminal"], result["finalized"]), ("TRIAL_INSTALLED_AUDITED", True), result)
        doc = ap.RunJournal.inspect(self.run, pipeline.autonomy.status(), self.policy, self.inputs)
        summary = json.loads(report.read_bytes())
        self.assertEqual(summary["schema"], "modops.autopilot-summary.v3")
        # AUTO-S0 repair D8: the finished run reports the four summary counters and, beside them, its own download bytes, attempts and exclusions, so that the launcher can carry every
        # shared budget item to the next fresh run (it adds the time it measured itself)
        self.assertEqual(summary["counters"], {k: doc["counters"][k] for k in S6B_COUNTERS + ap.SERIES_REPORTED})
        self.assertEqual(list(summary["counters"]), sorted(S6B_COUNTERS + ap.SERIES_REPORTED))
        self.assertGreater(summary["counters"]["attempts"], 0)
        self.assertLessEqual(report.stat().st_size, 4096)
        self.assertEqual(json.loads((self.run / "report.json").read_bytes())["series_spent"], self.spent)
        bound = (ap.canonical(self.policy), self.policy)
        self.assertTrue(ap.RunClosure.inspect(self.run, pipeline.autonomy.status(), bound, self.inputs)["finalized"])
        ap.summary_guard(self.run, doc, bound)
        state = ap.ResumeInspection.inspect(self.run, pipeline.autonomy.status(), bound, self.inputs)
        self.assertEqual(state["code"], "AUTOPILOT_FINAL")
        self.assertEqual(ap.canonical(self.policy), before)
        # Existing runs never accept a caller-supplied baseline, even an equal one.
        result = self.entry(report=self.root / "forbidden.json")
        self.assertEqual(result["code"], "AUTOPILOT_SERIES_SPENT_INVALID")
        self.assertFalse((self.root / "forbidden.json").exists())


class RouteStateTests(unittest.TestCase):
    """route-1 (private-evidence/reviews/delegated-route-20261019): `modops.py route-state`, the clean-start fact of the delegated launcher route. Synthetic folders and the
    two seams (the Documents folder and the process census) only: no game, no SKSE, no real Documents folder, no real process list."""
    LOG = b"SKSE64 runtime: initialize (version = 2.3.1 01070680 01DD5A36E1639B62, image base = 00007FF6)\r\nplugin one loaded\r\n"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = self.root / "data"
        self.docs = self.root / "docs"
        self.skse = self.docs / "My Games" / "Skyrim Special Edition" / "SKSE"
        self.skse.mkdir(parents=True)
        (self.data / "autopilot").mkdir(parents=True)
        self.log = self.skse / "skse64.log"

    @staticmethod
    def idle():
        return True, [("explorer.exe", 4), ("python.exe", 8)]

    @staticmethod
    def run_name(n, tail="0123abcd"):
        return "run-20261019T1234567%02dZ-%s" % (n, tail)

    def copy(self, run, content, stage="00003-runtime", launch=None):
        launch = launch or "trial-launch-" + "%032x" % len(content)
        folder = self.data / "autopilot" / run / "work" / "stages" / stage / launch
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "skse64.log").write_bytes(content)
        return folder / "skse64.log"

    def state(self, processes=None, data=None):
        return ap.route_state(str(data or self.data), documents=lambda: self.docs, processes=processes or self.idle)

    def junction(self, link, target):
        done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_the_document_is_closed_and_every_reason_is_listed(self):
        doc = self.state()
        self.assertEqual(set(doc), {"schema", "reason", "run_id", "skse64_sha256", "unreadable"})
        self.assertEqual(doc["schema"], "modops.route-state.v1")
        self.assertEqual(ap.ROUTE_STATE_REASONS, ("MATCH", "NO_SKSE_LOG", "LOG_READONLY", "NO_MATCH", "AMBIGUOUS", "GAME_RUNNING", "TOO_MANY_RUNS", "BAD_DATA", "ERROR"))
        self.assertEqual(ap.ROUTE_LOG_LIMIT, 16 << 20)
        self.assertEqual((ap.ROUTE_MAX_RUNS, ap.ROUTE_MAX_COPIES, ap.ROUTE_DOCUMENT_LIMIT), (4096, 64, 4096))

    def test_a_missing_log_is_no_skse_log(self):
        doc = self.state()
        self.assertEqual((doc["reason"], doc["run_id"], doc["skse64_sha256"], doc["unreadable"]), ("NO_SKSE_LOG", None, None, 0))

    def test_a_log_and_no_runs_is_no_match(self):
        self.log.write_bytes(self.LOG)
        shutil.rmtree(self.data / "autopilot")
        doc = self.state()
        self.assertEqual((doc["reason"], doc["run_id"]), ("NO_MATCH", None))
        self.assertEqual(doc["skse64_sha256"], ap.digest(self.LOG))

    def test_one_match_names_its_run(self):
        self.log.write_bytes(self.LOG)
        self.copy(self.run_name(1), self.LOG + b"older start\r\n")  # another start's log: not equal
        self.copy(self.run_name(2), self.LOG)
        doc = self.state()
        self.assertEqual((doc["reason"], doc["run_id"], doc["unreadable"]), ("MATCH", self.run_name(2), 0))
        self.assertEqual(doc["skse64_sha256"], ap.digest(self.LOG))

    def test_two_matching_launch_folders_are_ambiguous_in_one_run_or_in_two(self):
        self.log.write_bytes(self.LOG)
        self.copy(self.run_name(1), self.LOG, stage="00003-runtime", launch="trial-launch-" + "a" * 32)
        self.copy(self.run_name(1), self.LOG, stage="00005-runtime", launch="trial-launch-" + "b" * 32)
        self.assertEqual(self.state()["reason"], "AMBIGUOUS")
        shutil.rmtree(self.data / "autopilot" / self.run_name(1) / "work" / "stages" / "00005-runtime")
        self.assertEqual(self.state()["reason"], "MATCH")
        self.copy(self.run_name(2), self.LOG)
        doc = self.state()
        self.assertEqual((doc["reason"], doc["run_id"]), ("AMBIGUOUS", None))

    def test_a_log_rewritten_after_the_match_matches_nothing(self):
        self.log.write_bytes(self.LOG)
        self.copy(self.run_name(1), self.LOG)
        self.assertEqual(self.state()["reason"], "MATCH")
        self.log.write_bytes(self.LOG.replace(b"01DD5A36E1639B62", b"01DD5A36E1639B63"))  # a later start by any path rewrites the log
        doc = self.state()
        self.assertEqual((doc["reason"], doc["run_id"]), ("NO_MATCH", None))

    def test_a_copy_outside_the_launch_folder_shape_is_not_a_candidate(self):
        self.log.write_bytes(self.LOG)
        run = self.data / "autopilot" / self.run_name(1)
        for rel in ("work/stages/00003-runtime/other-folder/skse64.log", "work/stages/00003-stage/trial-launch-x/skse64.log", "work/skse64.log", "skse64.log",
                    "work/stages/x-runtime/trial-launch-x/skse64.log", "work/stages/00003-runtime-extra/trial-launch-x/skse64.log", "work/stages/runtime/trial-launch-x/skse64.log"):
            (run / rel).parent.mkdir(parents=True, exist_ok=True)
            (run / rel).write_bytes(self.LOG)
        self.assertEqual(self.state()["reason"], "NO_MATCH")
        self.copy("not-a-run-name", self.LOG)
        self.assertEqual(self.state()["reason"], "NO_MATCH")

    def test_a_read_only_log_is_refused_because_skse_could_not_rewrite_it(self):
        self.log.write_bytes(self.LOG)
        self.copy(self.run_name(1), self.LOG)
        os.chmod(self.log, stat.S_IREAD)
        self.addCleanup(os.chmod, self.log, stat.S_IWRITE | stat.S_IREAD)
        doc = self.state()
        self.assertEqual((doc["reason"], doc["run_id"], doc["skse64_sha256"]), ("LOG_READONLY", None, None))

    def test_a_game_process_is_game_running_in_any_case_and_never_a_match(self):
        self.log.write_bytes(self.LOG)
        self.copy(self.run_name(1), self.LOG)
        for name in ("SkyrimSE.exe", "skyrimse.EXE", "SKYRIMSE.EXE", "skse64_loader.exe", "SKSE64_Loader.EXE"):
            with self.subTest(name=name):
                doc = self.state(processes=lambda name=name: (True, [("explorer.exe", 4), (name, 99)]))
                self.assertEqual((doc["reason"], doc["run_id"]), ("GAME_RUNNING", None))
        self.assertEqual(self.state()["reason"], "MATCH")

    def test_an_incomplete_or_malformed_census_is_game_running_never_a_match(self):
        self.log.write_bytes(self.LOG)
        self.copy(self.run_name(1), self.LOG)

        def boom():
            raise OSError("census")
        for label, seam in (("not complete, empty", lambda: (False, [])),
                            ("not complete, partial list", lambda: (False, [("explorer.exe", 4)])),
                            ("complete is a truthy non-True", lambda: (1, [("explorer.exe", 4)])),
                            ("complete is None", lambda: (None, [])),
                            ("an exception", boom),
                            ("a non-str name", lambda: (True, [(b"SkyrimSE.exe", 9)])),
                            ("an integer name", lambda: (True, [(7, 9)])),
                            ("an empty name", lambda: (True, [("", 9)])),
                            ("a malformed row", lambda: (True, [()])),
                            ("a non-iterable list", lambda: (True, None)),
                            ("not a pair", lambda: 5)):
            with self.subTest(label):
                self.assertEqual(self.state(processes=seam)["reason"], "GAME_RUNNING")
        with mock.patch.object(ap, "toolhelp_processes", lambda: (False, [])):  # the listed seam itself, through the wrapper's default
            self.assertEqual(ap.route_state(str(self.data), documents=lambda: self.docs)["reason"], "GAME_RUNNING")
        self.assertTrue(ap.route_game_present(lambda: (False, [])))
        self.assertFalse(ap.route_game_present(self.idle))

    def test_a_reparse_point_in_the_logs_or_a_copys_ancestry_is_never_read(self):
        elsewhere = self.root / "elsewhere"
        (elsewhere / "SKSE").mkdir(parents=True)
        (elsewhere / "SKSE" / "skse64.log").write_bytes(self.LOG)
        shutil.rmtree(self.skse)
        self.junction(self.skse, elsewhere / "SKSE")
        self.addCleanup(lambda: os.rmdir(self.skse) if self.skse.exists() and os.path.isjunction(self.skse) else None)
        doc = self.state()
        self.assertEqual(doc["reason"], "ERROR")
        self.assertIsNone(doc["skse64_sha256"])
        os.rmdir(self.skse)
        self.skse.mkdir()
        self.log.write_bytes(self.LOG)
        real = self.root / "real-stage"
        (real / ("trial-launch-" + "c" * 32)).mkdir(parents=True)
        (real / ("trial-launch-" + "c" * 32) / "skse64.log").write_bytes(self.LOG)
        stages = self.data / "autopilot" / self.run_name(1) / "work" / "stages"
        stages.mkdir(parents=True)
        self.junction(stages / "00003-runtime", real)
        self.addCleanup(lambda: os.rmdir(stages / "00003-runtime") if os.path.isjunction(stages / "00003-runtime") else None)
        doc = self.state()
        self.assertEqual((doc["reason"], doc["run_id"], doc["unreadable"]), ("NO_MATCH", None, 1))

    def test_too_many_runs(self):
        self.log.write_bytes(self.LOG)
        with mock.patch.object(ap, "ROUTE_MAX_RUNS", 3):
            for n in range(3):
                self.copy(self.run_name(n), self.LOG + bytes([n]))
            self.assertEqual(self.state()["reason"], "NO_MATCH")
            self.copy(self.run_name(3), self.LOG)
            doc = self.state()
            self.assertEqual((doc["reason"], doc["run_id"]), ("TOO_MANY_RUNS", None))
            self.assertEqual(doc["skse64_sha256"], ap.digest(self.LOG))

    def test_an_oversized_log_or_copy(self):
        self.log.write_bytes(self.LOG)
        self.copy(self.run_name(1), self.LOG)
        with mock.patch.object(ap, "ROUTE_LOG_LIMIT", len(self.LOG) - 1):
            doc = self.state()
            self.assertEqual((doc["reason"], doc["run_id"]), ("ERROR", None))  # the current log itself is over the limit
        with mock.patch.object(ap, "ROUTE_LOG_LIMIT", len(self.LOG)):
            self.assertEqual(self.state()["reason"], "MATCH")  # exactly at the limit
            self.copy(self.run_name(2), self.LOG + b"x")  # a copy over the limit is skipped and counted
            doc = self.state()
            self.assertEqual((doc["reason"], doc["run_id"], doc["unreadable"]), ("MATCH", self.run_name(1), 1))

    def test_an_unreadable_copy_is_skipped_and_counted_never_matched(self):
        self.log.write_bytes(self.LOG)
        self.copy(self.run_name(1), self.LOG)
        bad = self.data / "autopilot" / self.run_name(2) / "work" / "stages" / "00003-runtime" / ("trial-launch-" + "d" * 32)
        (bad / "skse64.log").mkdir(parents=True)  # a folder where the copy should be
        doc = self.state()
        self.assertEqual((doc["reason"], doc["run_id"], doc["unreadable"]), ("MATCH", self.run_name(1), 1))
        shutil.rmtree(self.data / "autopilot" / self.run_name(1))
        doc = self.state()
        self.assertEqual((doc["reason"], doc["unreadable"]), ("NO_MATCH", 1))

    def test_more_than_64_launch_folders_in_a_run_are_counted_not_read(self):
        self.log.write_bytes(self.LOG)
        with mock.patch.object(ap, "ROUTE_MAX_COPIES", 2):
            for n in range(3):
                self.copy(self.run_name(1), self.LOG if n == 2 else self.LOG + bytes([n]), launch="trial-launch-%032x" % n)
            doc = self.state()
            self.assertEqual((doc["reason"], doc["unreadable"]), ("NO_MATCH", 1))  # the third folder, the matching one, was beyond the bound

    def test_a_folder_that_only_starts_like_a_run_name_is_not_a_run(self):
        self.log.write_bytes(self.LOG)
        self.copy(self.run_name(1) + "-extra", self.LOG)
        self.copy(self.run_name(2) + "x", self.LOG)
        doc = self.state()
        self.assertEqual((doc["reason"], doc["run_id"], doc["unreadable"]), ("NO_MATCH", None, 0))

    def test_every_launch_folder_beyond_the_bound_is_counted(self):
        self.log.write_bytes(self.LOG)
        with mock.patch.object(ap, "ROUTE_MAX_COPIES", 2):
            for n in range(5):
                self.copy(self.run_name(1), self.LOG + bytes([n]), launch="trial-launch-%032x" % n)
            doc = self.state()
            self.assertEqual((doc["reason"], doc["unreadable"]), ("NO_MATCH", 3))  # five folders, two read, three counted

    def test_a_stage_listing_that_fails_is_counted_never_matched(self):
        self.log.write_bytes(self.LOG)
        self.copy(self.run_name(1), self.LOG)
        real = os.scandir

        def failing(path, *args, **kwargs):
            if str(path).endswith("stages"):
                raise PermissionError("denied")
            return real(path, *args, **kwargs)
        with mock.patch.object(ap.os, "scandir", failing):
            doc = self.state()
        self.assertEqual((doc["reason"], doc["run_id"], doc["unreadable"]), ("NO_MATCH", None, 1))

    def test_a_file_that_changes_while_it_is_read_is_refused(self):
        self.log.write_bytes(self.LOG)

        class Shifting:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self, count):
                return b"shorter than its size"[:3]
        with mock.patch.object(ap, "open", create=True, return_value=Shifting()):
            with self.assertRaises(ValueError):
                ap.route_read_plain(self.log)
            self.assertEqual(self.state()["reason"], "ERROR")
        self.assertEqual(ap.route_read_plain(self.log), self.LOG)

    def test_bad_data_roots(self):
        for label, value in (("relative", "data"), ("empty", ""), ("not a string", None), ("drive relative", "C:data"), ("rooted without a drive", "\\data\\x"), ("NUL", "C:\\a\0b")):
            with self.subTest(label):
                self.assertEqual(ap.route_state(value, documents=lambda: self.docs, processes=self.idle)["reason"], "BAD_DATA")
        target = self.root / "real-data"
        target.mkdir()
        link = self.root / "linked-data"
        self.junction(link, target)
        self.addCleanup(lambda: os.rmdir(link) if os.path.isjunction(link) else None)
        self.assertEqual(self.state(data=link)["reason"], "BAD_DATA")
        self.assertEqual(self.state(data=self.root / "absent-data")["reason"], "NO_SKSE_LOG")  # an absent folder is plain; only the log decides

    def test_the_documents_folder_failing_is_error(self):
        def unresolved():
            raise ValueError("DOCUMENTS_UNRESOLVED")
        self.assertEqual(ap.route_state(str(self.data), documents=unresolved, processes=self.idle)["reason"], "ERROR")

    def test_the_document_goes_to_the_json_file_create_only_and_nothing_to_stdout(self):
        self.log.write_bytes(self.LOG)
        self.copy(self.run_name(1), self.LOG)
        out = self.root / "state.json"
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = ap.route_state_command(str(self.data), str(out), documents=lambda: self.docs, processes=self.idle)
        self.assertEqual((code, stdout.getvalue()), (0, ""))
        raw = out.read_bytes()
        self.assertLessEqual(len(raw), 4096)
        self.assertEqual(json.loads(raw), {"schema": "modops.route-state.v1", "reason": "MATCH", "run_id": self.run_name(1), "skse64_sha256": ap.digest(self.LOG), "unreadable": 0})
        self.assertTrue(raw.endswith(b"\n"))
        # an existing file is never replaced: exit 2, no document, nothing on stdout
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = ap.route_state_command(str(self.data), str(out), documents=lambda: self.docs, processes=self.idle)
        self.assertEqual((code, stdout.getvalue(), out.read_bytes()), (2, "", raw))
        # a document that reports a failure (no log) is still a document: exit 0
        other = self.root / "state2.json"
        self.log.unlink()
        with contextlib.redirect_stdout(io.StringIO()):
            code = ap.route_state_command(str(self.data), str(other), documents=lambda: self.docs, processes=self.idle)
        self.assertEqual((code, json.loads(other.read_bytes())["reason"]), (0, "NO_SKSE_LOG"))

    def test_usage_errors_and_a_failed_write_exit_two_with_no_document(self):
        out = self.root / "never.json"
        for label, data, target in (("no data", "", str(out)), ("no json", str(self.data), ""), ("relative json", str(self.data), "never.json"),
                                    ("absent folder", str(self.data), str(self.root / "absent" / "never.json")), ("NUL in the path", str(self.data), str(out) + "\0")):
            with self.subTest(label):
                stdout = io.StringIO()
                with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(io.StringIO()):
                    code = ap.route_state_command(data, target, documents=lambda: self.docs, processes=self.idle)
                self.assertEqual((code, stdout.getvalue()), (2, ""))
        self.assertFalse(out.exists())
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(io.StringIO()), mock.patch.object(ap.os, "fsync", side_effect=OSError("disk")):
            code = ap.route_state_command(str(self.data), str(out), documents=lambda: self.docs, processes=self.idle)
        self.assertEqual((code, stdout.getvalue(), out.exists()), (2, "", False))  # a partial document is removed
        link = self.root / "linked-out"
        target = self.root / "real-out"
        target.mkdir()
        self.junction(link, target)
        self.addCleanup(lambda: os.rmdir(link) if os.path.isjunction(link) else None)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = ap.route_state_command(str(self.data), str(link / "never.json"), documents=lambda: self.docs, processes=self.idle)
        self.assertEqual((code, (target / "never.json").exists()), (2, False))  # a reparse point in the destination's ancestry

    def test_an_absent_destination_folder_is_refused_before_the_document_is_built(self):
        stderr = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(stderr), mock.patch.object(ap, "route_state", side_effect=AssertionError("must not run")):
            code = ap.route_state_command(str(self.data), str(self.root / "absent" / "never.json"), documents=lambda: self.docs, processes=self.idle)
        self.assertEqual(code, 2)
        self.assertIn("unsafe or its folder is absent", stderr.getvalue())

    def test_a_document_over_its_size_bound_is_not_written(self):
        out = self.root / "big.json"
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(io.StringIO()), mock.patch.object(ap, "ROUTE_DOCUMENT_LIMIT", 10):
            code = ap.route_state_command(str(self.data), str(out), documents=lambda: self.docs, processes=self.idle)
        self.assertEqual((code, stdout.getvalue(), out.exists()), (2, "", False))

    def test_the_command_is_reachable_through_the_parser_and_prints_nothing(self):
        self.log.write_bytes(self.LOG)
        self.copy(self.run_name(1), self.LOG)
        out = self.root / "cli.json"
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.object(ap, "toolhelp_processes", self.idle), mock.patch.object(modops, "qa_documents_dir", lambda: self.docs), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as caught:
            modops.main(["route-state", "--data", str(self.data), "--json", str(out)])
        self.assertEqual((caught.exception.code, stdout.getvalue()), (0, ""))
        self.assertEqual(json.loads(out.read_bytes())["reason"], "MATCH")
        for missing, given in (("--json", ["--data", str(self.data)]), ("--data", ["--json", str(self.root / "never.json")])):
            stderr = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as caught:
                modops.main(["route-state"] + given)
            self.assertEqual(caught.exception.code, 2)  # the parser itself requires both arguments
            self.assertIn("required: " + missing, stderr.getvalue())

    def test_the_command_reads_and_writes_nothing_else(self):
        self.log.write_bytes(self.LOG)
        self.copy(self.run_name(1), self.LOG)
        before = sorted(str(q.relative_to(self.root)) for q in self.root.rglob("*"))
        digests = {q: ap.digest(q.read_bytes()) for q in self.root.rglob("*") if q.is_file()}
        out = self.root / "state.json"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ap.route_state_command(str(self.data), str(out), documents=lambda: self.docs, processes=self.idle), 0)
        self.assertEqual(sorted(str(q.relative_to(self.root)) for q in self.root.rglob("*") if q != out), before)
        self.assertEqual({q: ap.digest(q.read_bytes()) for q in self.root.rglob("*") if q.is_file() and q != out}, digests)



# ---------------------------------------------------------------- AUTO-S0 (2026-10-24): the stage table against the entry points of tools/autonomy.py, a result of an unknown schema,
# and the budgets a new run takes over (the pure half is tests/test_modops_autonomy_s0.py; the launcher half is tools/Launcher/tests/CoreTests.cs)
S0_AUTONOMY = modops.toolkit_sibling("autonomy")

# The classification of every stage of the pipeline (a second copy, so that moving a stage from "mutation" to "read-only" is a visible, reviewed edit of two files):
# the entry point whose activity deferral the stage runs behind, or None for a stage that reads, or writes only this run's own evidence folder.
# S6a: selection and projection only write this run's own folder; selected-tools provisions pinned tools under its own owned root (tool_provisioning).
EXPECTED_STAGE_ENTRY_POINTS = {
    "hardware": None, "plan": None, "install-probe": None, "audit": None,
    "selection": None, "selected-tools": "tool_provisioning", "projection": None,
    "acquire": "acquisition_cache_write", "quarantine": "acquisition_cache_write",
    "install": "install_publish", "ownership": "install_publish",
    "preflight": None, "identify": None, "capture": None, "intake": None, "gate": None, "facts": None, "synthesize": None, "resolve": None, "report": None, "guard": None,
    "runtime-prepare": None, "runtime": "launch", "runtime-feedback": None,
    "localize-queue": None, "localize-translate": "localization_write", "localize-build": "localization_write", "localize-close": None,
}


class StageTableTests(unittest.TestCase):
    def test_every_run_stage_is_classified_against_the_entry_points(self):
        self.assertEqual(set(ap.STAGE_ENTRY_POINTS), set(ap.RUN_STAGES))
        self.assertEqual(ap.STAGE_ENTRY_POINTS, EXPECTED_STAGE_ENTRY_POINTS)
        for stage, entry in ap.STAGE_ENTRY_POINTS.items():
            with self.subTest(stage=stage):
                self.assertTrue(entry is None or entry in S0_AUTONOMY.ENTRY_POINTS)
                if entry == "tool_provisioning":
                    # the one entry point governed by the selected_tools path alone, which stays disabled by policy
                    self.assertEqual(S0_AUTONOMY.ENTRY_POINTS[entry], {"selected_tools"})
                elif entry is not None:
                    # the capability paths that govern the stage today are the legacy ones; the entry point lists at least one of them
                    self.assertTrue(S0_AUTONOMY.ENTRY_POINTS[entry] & set(S0_AUTONOMY.LEGACY_CODE_PATHS), entry)
        # the rollback of a launch is not a journal stage: it runs in the closure (LaunchRestore) and in `autopilot --recover-launch`, which has its own owner-activity refusal
        self.assertNotIn("rollback", ap.STAGE_ENTRY_POINTS.values())

    def test_the_stages_that_write_outside_the_run_folder_name_an_entry_point(self):
        mutating = {stage for stage, entry in ap.STAGE_ENTRY_POINTS.items() if entry is not None}
        self.assertEqual(mutating, {"acquire", "quarantine", "install", "ownership", "runtime", "localize-translate", "localize-build", "selected-tools"})

    def test_the_acquire_stage_is_governed_by_automated_acquisition_and_every_plan_dependent_stage_is_sealed(self):
        self.assertEqual(ap.STAGE_CAPABILITY, {"acquire": "automated_acquisition"})
        self.assertTrue({"acquire", "install", "install-probe", "audit", "projection", "ownership", "runtime-feedback"} <= ap.PLAN_DEPENDENT_STAGES)
        self.assertTrue(ap.PLAN_DEPENDENT_STAGES <= set(ap.RUN_STAGES))


class JournalS0Tests(PlanningFixture):
    create = JournalTests.create
    durable_wire = JournalTests.durable_wire
    inspect_journal = JournalTests.inspect_journal

    def setUp(self):
        super().setUp()
        self.snapshot = {"policy_sha256": ap.digest(ap.canonical(self.policy)), "consent_sha256": "c" * 64,
                         "code_paths": {k: {"honoured": True, "reason": "synthetic"} for k in ("autopilot", "automated_review", "network_capture", "selected_tools", "automated_acquisition")}}
        self.inputs = {"downloads": str(self.downloads), "target": str(self.mo2), "trial": "Synthetic", "runtime": "1.6.1170"}
        self.preflight = mock.Mock()

    def test_a_stage_without_a_classification_cannot_begin(self):
        journal = self.create()
        before = (self.run / "run.json").read_bytes()
        with mock.patch.dict(ap.STAGE_ENTRY_POINTS):
            del ap.STAGE_ENTRY_POINTS["identify"]
            self.stopped("AUTOPILOT_COMMAND_INVALID", lambda: journal.begin("identify"))
        self.assertIsNone(self.inspect_journal()["active"])
        self.assertEqual((self.run / "run.json").read_bytes(), before, "a refused begin writes no intent")
        self.assertIsNotNone(journal.begin("identify"), "control: the classified stage begins")

    def test_an_unknown_result_schema_ends_the_run_as_hard_stop_whatever_the_exit_code(self):
        journal = self.create()

        def operation(prefix):
            rel = prefix + "/command.json"
            self.store.json(rel, {"schema": "modops.autopilot-command.v9", "stage": "hardware", "exit": 0, "report": prefix + "/report.json", "artifact": None,
                                  "output_key": "", "stdout": "", "stderr": ""}, "hardware")
            return rel
        exc = self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: journal.perform("hardware", operation))
        self.assertEqual((exc.terminal, exc.exit_code), ("HARD_STOP", 1))
        doc = self.inspect_journal()
        self.assertEqual(doc["terminal"], "HARD_STOP")
        self.assertEqual(doc["outcomes"][-1]["classification"]["kind"], "HARD_STOP")
        self.assertIsNone(doc["active"])

    def test_new_run_carries_budgets_without_replaying_intent(self):
        """A fresh run takes over what the earlier run spent (narrower caps, run schema v2 with a series baseline), starts with no intent, no outcome and no terminal of
        its own, and never adopts, resumes or rewrites the earlier run, which stays an interrupted run with its pending intent."""
        first = self.create()
        first.begin("identify")   # a durable intent without an outcome: the run is interrupted
        first.state["counters"]["network_requests"] = 7
        first.state["counters"]["network_bytes"] = 4096
        first.state["counters"]["nexus_requests"] = 3
        first.checkpoint()
        interrupted = self.inspect_journal()
        self.assertEqual(interrupted["active"]["stage"], "identify")
        first_bytes = (self.run / "run.json").read_bytes()
        spent = {key: interrupted["counters"][key] for key in ap.SUMMARY_COUNTERS}
        self.assertEqual((spent["network_requests"], spent["network_bytes"], spent["nexus_requests"]), (7, 4096, 3))
        self.assertTrue(ap.valid_series_spent(spent))
        # the interrupted run directory is never adopted, whatever the baseline
        self.stopped("AUTOPILOT_RUN_NOT_EMPTY", lambda: ap.RunJournal.create(self.run, self.snapshot, self.policy, self.inputs, preflight=self.preflight, check=self.check,
                                                                           series_spent=spent))
        second_dir = self.root / "second-run"
        second = ap.RunJournal.create(second_dir, self.snapshot, self.policy, self.inputs, preflight=self.preflight, check=self.check, series_spent=spent)
        state = second.state
        self.assertEqual((state["schema"], state["series_spent"]), ("modops.autopilot-run.v2", spent))
        self.assertEqual((state["active"], state["outcomes"], state["terminal"], state["stage"], state["attempt"], state["files"]), (None, [], None, None, 0, []))
        self.assertEqual({key: state["counters"][key] for key in ("network_requests", "network_bytes", "nexus_requests")}, dict.fromkeys(("network_requests", "network_bytes", "nexus_requests"), 0),
                         "the new run counts its own spending from zero; the baseline narrows its caps")
        self.assertEqual(second.caps, ap.effective_caps(self.policy["caps"], spent))
        self.assertEqual(second.caps["network_requests"], self.policy["caps"]["network_requests"] - 7)
        self.assertEqual(second.caps["network_bytes"], self.policy["caps"]["network_bytes"] - 4096)
        self.assertEqual(second.caps["nexus_requests"], self.policy["caps"]["nexus_requests"] - 3)
        self.assertEqual({k: v for k, v in second.caps.items() if k not in ap.SUMMARY_COUNTERS}, {k: v for k, v in self.policy["caps"].items() if k not in ap.SUMMARY_COUNTERS},
                         "a baseline of the four summary counters alone narrows no other item (the further items are carried when given: test_every_shared_budget_item_carries_and_is_enforced_at_its_boundary)")
        self.assertEqual((self.run / "run.json").read_bytes(), first_bytes, "the earlier run is untouched")
        self.assertEqual(self.inspect_journal()["active"]["stage"], "identify", "and still pending: it is never resumed")
        # an exhausted baseline refuses the new run before it exists
        exhausted = dict(spent, network_requests=self.policy["caps"]["network_requests"])
        refused = self.root / "exhausted-run"
        exc = self.stopped("CAP_REACHED", lambda: ap.RunJournal.create(refused, self.snapshot, self.policy, self.inputs, preflight=self.preflight, check=self.check,
                                                                      series_spent=exhausted))
        self.assertEqual(exc.details, {"bound": "network_requests", "limit": 0})
        self.assertFalse(refused.exists())
        # a baseline that is not exactly the four counters is refused, never repaired
        for bad in ({}, dict(spent, extra=1), dict(spent, network_bytes=-1), dict(spent, network_bytes=True), dict(spent, network_bytes="1")):
            with self.subTest(bad=bad):
                self.stopped("AUTOPILOT_SERIES_SPENT_INVALID", lambda: ap.effective_caps(self.policy["caps"], bad))

    def test_every_shared_budget_item_carries_and_is_enforced_at_its_boundary(self):
        """AUTO-S0 repair D8 (review S0-1, amendment item (b)): the request, byte, disk, time, attempt and exclusion budget all persist across fresh runs. What a run carries
        narrows the cap of the same name, down to zero and never below; the journal enforces what is left at the boundary and records the baseline in its own document."""
        caps = self.policy["caps"]
        carried = {"network_requests": 1, "network_bytes": 2, "nexus_requests": 3, "disk_bytes": 4, "download_bytes": 5, "attempts": 6, "exclusions": 7, "stage_seconds": 8}
        self.assertTrue(ap.valid_series_spent(carried))
        expected = {key: value - carried.get(key, 0) for key, value in caps.items() if key != "stage_wall_seconds"}
        expected["stage_wall_seconds"] = caps["stage_wall_seconds"] - carried["stage_seconds"]
        self.assertEqual(ap.effective_caps(caps, carried), expected)
        self.assertEqual(set(expected), set(caps), "every cap of the policy has its carried item")
        for item, cap in (("network_requests", "network_requests"), ("network_bytes", "network_bytes"), ("nexus_requests", "nexus_requests"), ("disk_bytes", "disk_bytes"),
                          ("download_bytes", "download_bytes"), ("attempts", "attempts"), ("exclusions", "exclusions"), ("stage_seconds", "stage_wall_seconds")):
            with self.subTest(item=item):
                self.assertEqual(ap.effective_caps(caps, dict(carried, **{item: caps[cap] - 1}))[cap], 1, "one left")
                self.assertEqual(ap.effective_caps(caps, dict(carried, **{item: caps[cap]}))[cap], 0, "the whole cap spent leaves nothing")
                self.assertEqual(ap.effective_caps(caps, dict(carried, **{item: caps[cap] + 1}))[cap], 0, "more than the cap never goes below zero")
        for bad in (dict(carried, wall=1), {k: v for k, v in carried.items() if k == "attempts"}, {k: v for k, v in carried.items() if k != "disk_bytes"}, dict(carried, attempts=-1),
                    dict(carried, attempts=True), dict(carried, attempts="1"), dict(carried, attempts=ap.SERIES_LIMIT + 1), dict(carried, stage_seconds=1.5)):
            with self.subTest(bad=bad):
                self.stopped("AUTOPILOT_SERIES_SPENT_INVALID", lambda: ap.effective_caps(caps, bad))
        # a run that carries them records the baseline and enforces what is left
        journal = ap.RunJournal.create(self.root / "carry-run", self.snapshot, self.policy, self.inputs, preflight=self.preflight, check=self.check, series_spent=carried)
        self.assertEqual(json.loads((self.root / "carry-run" / "run.json").read_bytes())["series_spent"], carried)
        self.assertEqual(journal.caps, expected)
        # attempts: the last remaining attempt is allowed, the next is CAP_REACHED at the carried limit; none left refuses the first
        one_left = ap.RunJournal.create(self.root / "one-attempt-left", self.snapshot, self.policy, self.inputs, preflight=self.preflight, check=self.check,
                                        series_spent=dict(carried, attempts=caps["attempts"] - 1))
        self.assertEqual(one_left.artifacts.attempt(), 1)
        self.assertEqual(self.stopped("CAP_REACHED", one_left.artifacts.attempt).details, {"bound": "attempts", "limit": 1})
        none_left = ap.RunJournal.create(self.root / "no-attempt-left", self.snapshot, self.policy, self.inputs, preflight=self.preflight, check=self.check,
                                         series_spent=dict(carried, attempts=caps["attempts"]))
        self.assertEqual(self.stopped("CAP_REACHED", none_left.artifacts.attempt).details, {"bound": "attempts", "limit": 0})
        # the four summary counters refuse the run before it exists; a baseline of them alone is the earlier behaviour
        refused = self.root / "no-request-left"
        exc = self.stopped("CAP_REACHED", lambda: ap.RunJournal.create(refused, self.snapshot, self.policy, self.inputs, preflight=self.preflight, check=self.check,
                                                                      series_spent=dict(carried, network_requests=caps["network_requests"])))
        self.assertEqual(exc.details, {"bound": "network_requests", "limit": 0})
        self.assertFalse(refused.exists())
        four = {key: carried[key] for key in ap.SUMMARY_COUNTERS}
        self.assertEqual(ap.effective_caps(caps, four)["attempts"], caps["attempts"])

    def test_the_summary_counters_of_a_finished_run_report_the_further_items_the_launcher_carries(self):
        self.assertEqual(ap.SERIES_REPORTED, ("download_bytes", "attempts", "exclusions"))
        self.assertEqual(ap.SERIES_EXTRA, ("download_bytes", "attempts", "exclusions", "stage_seconds"))
        self.assertEqual(ap.SPENT_CAP, {"stage_seconds": "stage_wall_seconds"})
        self.assertEqual(ap.SERIES_LIMIT, 1 << 42)


class BoundaryGuardTests(ProtectionFixture):
    """AUTO-S0 repair D6 (review S0-1): the entry contract of tools/autonomy.py guards the real production boundaries of the pipeline, with the observers the journal already
    uses. Owner or modlist activity that appears exactly at a boundary ends the run as a visible DEFER, and nothing behind the boundary happens: no command dispatched, no
    write to the target, no further stage. (tests/test_modops_autonomy_s0.py checks the contract itself with plain callables.)"""
    session = RunClosureTests.session
    driver_for = OwnedSessionTests.driver_for
    observe = OwnedSessionTests.observe
    inspect_close = RunClosureTests.inspect_close

    def setUp(self):
        super().setUp()
        patch = mock.patch.object(pipeline.autonomy, "load_consent", return_value={"consent_sha256": "c" * 64})
        patch.start()
        self.addCleanup(patch.stop)

    def arm_at(self, entry, caller, nth=1):
        """Owner activity (as DownloadsPreflight.owner_active reports it) from the moment the boundary `caller` asks the contract about `entry` for the `nth` time; every
        earlier observation is idle. The activity is visible to the entry contract's own observer only: every other protection of the pipeline reads an idle owner, so a
        guard that is missing or does not block lets the stage run, and the test sees the dispatch and the writes."""
        import sys as _sys
        state = {"armed": False, "asked": []}
        real = ap.stage_guard

        def to_the_contract():
            frame = _sys._getframe(2)
            while frame is not None:
                if frame.f_code.co_name == "stage_decision":
                    return True
                frame = frame.f_back
            return False

        def guard(owned, name, **kwargs):
            where = (name, _sys._getframe(1).f_code.co_name)
            state["asked"].append(where)
            if where == (entry, caller) and state["asked"].count(where) == nth:
                state["target_before"] = tree(self.mo2)
                ledger_dir = self.run / ap.LEDGER_REL
                state["ledger_before"] = tree(ledger_dir.parent) if ledger_dir.parent.exists() else None
                state["armed"] = True
            return real(owned, name, **kwargs)
        for patch in (mock.patch.object(ap, "stage_guard", guard),
                      mock.patch.object(ap.DownloadsPreflight, "owner_active", lambda self, *args, **kwargs: state["armed"] and to_the_contract())):
            patch.start()
            self.addCleanup(patch.stop)
        return state

    def test_activity_at_the_ownership_claim_defers_before_the_target_lock(self):
        state, owned, exc, before = self.deferred_driver("install_publish", "claim")
        self.assertEqual((exc.terminal, exc.exit_code), ("DEFER", 4))
        self.assertIn(("install_publish", "claim"), state["asked"])
        self.assertEqual((owned.result["terminal"], owned.result["exit"]), ("DEFER", 4))
        self.assertEqual([stage for stage, _ in self.dispatches], ["hardware", "selection", "acquire"])
        self.assertEqual(tree(self.mo2), before, "no target lock, no write to the target")


    @staticmethod
    def unlocked(rows):
        """The target as a tree without its ownership lock (the ownership stage claims it before any of the guarded stages and the session releases it at its end)."""
        return [row for row in rows if not row[0].endswith(".install-new-modlist.lock")]

    def deferred_driver(self, entry, caller, nth=1):
        self.add()
        state = self.arm_at(entry, caller, nth)
        with self.session() as owned:
            before = tree(self.mo2)
            driver = self.driver_for(owned)
            exc = self.stopped("NO_OBSERVATION_OWNER_ACTIVE", driver.run)
        return state, owned, exc, before

    def test_activity_at_the_selected_tool_boundary_defers_before_provisioning(self):
        state, owned, exc, before = self.deferred_driver("tool_provisioning", "selected_guard")
        self.assertEqual((exc.terminal, exc.exit_code), ("DEFER", 4))
        self.assertIn(("tool_provisioning", "selected_guard"), state["asked"])
        self.assertEqual((owned.result["terminal"], owned.result["exit"]), ("DEFER", 4))
        self.assertEqual([stage for stage, _ in self.dispatches], ["hardware", "selection"])
        self.assertIsNone(getattr(owned.j.artifacts, "current_seal", None))
        self.assertFalse({"ownership", "acquire", "install"} & {row["stage"] for row in owned.j.state["outcomes"]})
        self.assertEqual(tree(self.mo2), before)

    def test_activity_at_the_acquisition_boundary_defers_before_the_command(self):
        state, owned, exc, before = self.deferred_driver("acquisition_cache_write", "guarded", nth=2)   # the quarantine of the one candidate asks first; the second is acquire
        self.assertEqual((exc.terminal, exc.exit_code), ("DEFER", 4))
        self.assertEqual(state["asked"].count(("acquisition_cache_write", "guarded")), 2)
        self.assertEqual((owned.result["terminal"], owned.result["exit"]), ("DEFER", 4))
        self.assertEqual([stage for stage, _ in self.dispatches], ["hardware", "selection"], "the acquire command is never dispatched")
        self.assertEqual(self.unlocked(tree(self.mo2)), self.unlocked(before))
        ledger_dir = self.run / ap.LEDGER_REL
        self.assertIsNotNone(getattr(owned.j.artifacts, "current_seal", None))
        self.assertIsNotNone(state["ledger_before"])
        self.assertEqual(tree(ledger_dir.parent), state["ledger_before"], "owner deferral begins no ledger or index write")
        self.assertFalse((self.run / modops.toolkit_sibling("autonomy_supply").EVIDENCE_INDEX_REL).exists())

    def test_activity_at_the_quarantine_boundary_defers_before_the_first_copy(self):
        state, owned, exc, before = self.deferred_driver("acquisition_cache_write", "guarded", nth=1)
        self.assertEqual((exc.terminal, exc.exit_code), ("DEFER", 4))
        self.assertEqual(state["asked"].count(("acquisition_cache_write", "guarded")), 1)
        self.assertEqual([stage for stage, _ in self.dispatches], ["hardware"])
        self.assertEqual(self.unlocked(tree(self.mo2)), self.unlocked(before))
        self.assertEqual([r["stage"] for r in self.inspect_journal()["outcomes"] if r["stage"] == "quarantine" and r["classification"]["kind"] == "PASS"], [])

    def test_activity_at_the_install_boundary_defers_before_the_install_writes(self):
        state, owned, exc, before = self.deferred_driver("install_publish", "guarded")
        self.assertEqual((exc.terminal, exc.exit_code), ("DEFER", 4))
        self.assertEqual((owned.result["terminal"], owned.result["exit"]), ("DEFER", 4))
        self.assertEqual([stage for stage, _ in self.dispatches], ["hardware", "selection", "acquire"], "the install command is never dispatched")
        self.assertEqual(self.unlocked(tree(self.mo2)), self.unlocked(state["target_before"]), "no mod folder, journal or receipt is written to the target")
        self.assertFalse(list(self.mo2.glob("modops/new-installs/*/receipt.json")))

    def test_every_other_observation_is_idle_and_the_run_completes_with_no_activity(self):
        """Control: the same fixture with no activity completes (the guards add refusals only)."""
        self.add()
        state = self.arm_at("install_publish", "never-called")
        with self.session() as owned:
            driver = self.driver_for(owned)
            result = driver.run()
        self.assertEqual((result["terminal"], result["exit"]), ("TRIAL_INSTALLED_AUDITED", 0))
        self.assertIn(("install_publish", "claim"), state["asked"])
        self.assertEqual({entry for entry, _ in state["asked"]}, {"install_publish", "acquisition_cache_write", "tool_provisioning"})
        self.assertEqual(state["asked"].count(("install_publish", "guarded")), 1)


class RollbackDiagnosticTests(unittest.TestCase):
    def setUp(self):
        from test_modops_acquire import AcquireTests
        self.fixture = AcquireTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.target = make_mo2(self.fixture.dir / "target")
        self.assertEqual(self.fixture.make_plan(target=self.target), 0)
        self.store = self.fixture.seal.journal.artifacts
        self.before = tree(self.target), tree(self.fixture.dir / "downloads")

    def reject(self, document):
        def backend(argv):
            failure = SystemExit(5)
            failure.modops_failure_report = document
            raise failure
        with self.assertRaises(ap.Stop) as raised:
            ap._command(self.store, "install", [], "probe/install", "probe/install/receipt.json",
                main=backend, receipt_path=self.target / "unused-receipt.json", dispatch_check=lambda: None)
        self.assertEqual((raised.exception.terminal, raised.exception.exit_code), ("ROLLBACK_FAILED", 5))
        self.assertIsNone(self.store.record("probe/install/report.json"))
        self.assertIsNone(self.store.record("probe/install/command.json"))
        self.assertFalse((self.store.root / "work/probe/install/command/report.json").exists())
        self.assertEqual((tree(self.target), tree(self.fixture.dir / "downloads")), self.before)
        self.assertEqual(self.fixture.net.calls, [])
        self.assertFalse((self.fixture.dir / "cache").exists())

    def test_non_document_cannot_become_failure_evidence(self):
        self.reject(["not a stage report"])

    def test_success_report_cannot_replace_rollback_failure(self):
        self.reject(modops.StageReport("install-new-modlist").to_json())

    def test_oversized_diagnostic_cannot_consume_unbounded_failure_storage(self):
        report = modops.StageReport("install-new-modlist").to_json()
        report.update(status="ROLLBACK_FAILED", oversized="x" * ap.REPORT_LIMIT)
        self.reject(report)


class StageInterlockSiteTests(unittest.TestCase):
    """T-3: every S5a pending-interlock dispatch site refuses, and sits where its position matters."""

    def gate(self, events, *, refuse_at=None):
        def check(game, *, action, **kwargs):
            events.append(("pending", action))
            count = sum(1 for e in events if e[0] == "pending")
            if refuse_at is not None and count == refuse_at:
                raise modops.ModopsError("S5A_PENDING_ROLLBACK", "synthetic pending")
            return {"state": "CLEAR"}
        return mock.patch.object(modops, "skse_require_no_pending", side_effect=check)

    def stage_probe(self, name, events):
        import types
        driver = object.__new__(ap.DownloadsDriver)
        boot = mock.Mock()
        boot.p = mock.Mock(game=Path("D:/synthetic-game"))
        boot.guard = None
        boot.check.side_effect = lambda: events.append("check")
        boot.boundary.side_effect = lambda: events.append("boundary")
        driver.bootstrap = boot
        seal = mock.Mock()
        seal.require_current_seal.side_effect = lambda n: events.append("seal")
        driver.a = types.SimpleNamespace(current_seal=seal)
        driver.owner_active = lambda: False
        driver.before_mutation = lambda: events.append("before_mutation")
        driver.completion_check = None
        driver.j = mock.Mock()
        driver.j.state = {"terminal": None, "outcomes": [{"evidence": None}]}
        driver.j.perform.side_effect = lambda n, guarded, **kw: guarded("prefix")
        return driver

    def run_stage(self, name, *, refuse_at=None):
        events = []
        driver = self.stage_probe(name, events)
        operation = mock.Mock(side_effect=lambda prefix: events.append("operation") or {"ok": True})
        with self.gate(events, refuse_at=refuse_at), \
             mock.patch.object(ap, "observe_supported_machine", side_effect=lambda *a, **k: events.append("machine")), \
             mock.patch.object(ap, "check_supported_machine"), \
             mock.patch.object(ap, "stage_guard", side_effect=lambda *a, **k: events.append("stage_guard")):
            try:
                driver.stage(name, operation)
                error = None
            except ap.Stop as exc:
                error = exc
        return events, operation, error

    def test_t3_stage_checks_pending_before_the_entry_guard_and_again_before_the_operation(self):
        for name, action in (("acquire", "acquisition"), ("quarantine", "acquisition"), ("runtime", "launch")):
            with self.subTest(name=name):
                events, operation, error = self.run_stage(name)
                self.assertIsNone(error)
                marks = [i for i, e in enumerate(events) if isinstance(e, tuple)]
                self.assertEqual([events[i] for i in marks], [("pending", action)] * 2)
                inner = [i for i, e in enumerate(events)
                         if e in ("stage_guard", "seal", "before_mutation") and i < events.index("operation")]
                self.assertTrue(inner)
                self.assertLess(marks[0], min(inner))
                self.assertGreater(marks[1], max(inner))
                self.assertLess(marks[1], events.index("operation"))

    def test_t3_stage_refuses_at_each_check_without_running_the_operation(self):
        for name in ("acquire", "quarantine", "runtime"):
            for refuse_at in (1, 2):
                with self.subTest(name=name, refuse_at=refuse_at):
                    events, operation, error = self.run_stage(name, refuse_at=refuse_at)
                    self.assertIsNotNone(error)
                    self.assertEqual(error.code, "S5A_PENDING_ROLLBACK")
                    operation.assert_not_called()
                    self.assertEqual("stage_guard" in events or "seal" in events, refuse_at == 2)

    def owned_probe(self, events):
        import types
        owned = object.__new__(ap.OwnedSession)
        owned.ownership_rel = None
        owned.lease = mock.Mock()
        owned.lease.phase, owned.lease.raw = "new", b"lease"
        owned.lease.path, owned.lease.identity = Path("D:/synthetic-lease"), ["1", "2"]
        owned.lease.acquire.side_effect = lambda: events.append("lease")
        seal = mock.Mock(sha256="a" * 64, binding_rel="seal")
        owned.j = mock.Mock()
        owned.j.artifacts.current_seal = seal
        owned.j.perform.side_effect = lambda name, claim, **kw: claim("prefix")
        owned.j.state = {"outcomes": [{"evidence": "e"}], "files": {}}
        owned.p = types.SimpleNamespace(game=Path("D:/synthetic-game"), supported_machine=None)
        owned.before_mutation = lambda: None
        owned.preflight_rel = "pre"
        owned.run_lease = mock.Mock()
        owned.target_containers = lambda: {}
        owned.completion = owned.input_completion = None
        return owned

    def run_acquire_target(self, *, refuse_at=None):
        events = []
        owned = self.owned_probe(events)
        error = None
        with self.gate(events, refuse_at=refuse_at), \
             mock.patch.object(ap, "observe_supported_machine"), mock.patch.object(ap, "stage_guard"):
            try:
                owned.acquire_target()
            except ap.Stop as exc:
                error = exc
        return events, owned, error

    def test_t3_target_ownership_checks_pending_before_and_after_the_lease(self):
        events, owned, error = self.run_acquire_target()
        self.assertIsNone(error)
        self.assertEqual(events, [("pending", "acquisition"), "lease", ("pending", "acquisition")])
        for refuse_at in (1, 2):
            with self.subTest(refuse_at=refuse_at):
                events, owned, error = self.run_acquire_target(refuse_at=refuse_at)
                self.assertEqual(error.code, "S5A_PENDING_ROLLBACK")
                self.assertEqual(owned.lease.acquire.call_count, refuse_at - 1)
                owned.j.artifacts.json.assert_not_called()

    def runtime_probe(self):
        import types
        runtime = object.__new__(ap.ObservedRuntime)
        runtime.p = types.SimpleNamespace(game=Path("D:/synthetic-game"), target=Path("D:/synthetic-target"),
                                          run=Path("D:/synthetic-run/RunX"), tick=0,
                                          owner_active=lambda: False, target_activity=lambda lease: None)
        runtime.o = mock.Mock()
        runtime.a = mock.Mock()
        runtime.profile, runtime.iid = "P", "I"
        return runtime

    def test_t3_observed_launch_checks_pending_before_protection_and_session(self):
        import types
        runtime = self.runtime_probe()
        runtime.context = lambda prefix: types.SimpleNamespace(prefix=prefix, plan={"session": {}})
        runtime.fresh_status = runtime.font_check = lambda: None
        runtime.native = mock.Mock()
        runtime.under_job = mock.Mock(return_value="done")
        events = []
        with self.gate(events, refuse_at=1), mock.patch.object(ap, "require_supported_machine"):
            with self.assertRaises(ap.Stop) as caught:
                runtime.launch("prefix")
        self.assertEqual(caught.exception.code, "S5A_PENDING_ROLLBACK")
        runtime.o.j.protect.assert_not_called()
        runtime.native.NativeSession.assert_not_called()
        runtime.under_job.assert_not_called()
        with self.gate([], refuse_at=None), mock.patch.object(ap, "require_supported_machine"):
            self.assertEqual(runtime.launch("prefix"), "done")
        runtime.o.j.protect.assert_called_once()

    def test_t3_observed_launch_rechecks_pending_after_ownership_before_the_marker(self):
        import types
        runtime = self.runtime_probe()
        runtime.engine = lambda c: mock.Mock()
        runtime.census = lambda: []
        runtime.launch_receipt = lambda c: {}
        runtime.observe_outside = lambda c, tick: None
        c = types.SimpleNamespace(prefix="px", plan={"env": {}}, plan_raw=b"{}",
                                  manifest={"trial": "T", "root_id": "R"}, marker="marker")
        restore = mock.Mock()
        restore.trial_observation.return_value = "T"
        events = []
        with self.gate(events, refuse_at=1), \
             mock.patch.object(ap, "stage_decision", return_value=(mock.Mock(kind="PROCEED"), [])), \
             mock.patch.object(ap, "census_present", return_value=False), \
             mock.patch.object(ap, "steam_alive", return_value=True), \
             mock.patch.object(ap, "session_locked", return_value=False), \
             mock.patch.object(ap, "elevation_requests", return_value=[]), \
             mock.patch.object(ap, "launch_environment", return_value={}), \
             mock.patch.object(ap, "LaunchRestore", restore), \
             mock.patch.object(ap.RecoveryGuard, "acquire", return_value=mock.Mock()):
            with self.assertRaises(ap.Stop) as caught:
                runtime.under_job(c)
        self.assertEqual(caught.exception.code, "S5A_PENDING_ROLLBACK")
        self.assertEqual(events, [("pending", "launch")])
        restore.write_marker.assert_not_called()
        runtime.o.release_runtime.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
