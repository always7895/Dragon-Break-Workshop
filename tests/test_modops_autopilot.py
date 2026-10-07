"""S3-3 prerequisites and downloads-stage primitives; synthetic inputs only.

No live network, MO2, scanner or native execution. No coordinator/runtime claim.
Existing S3-1b golden fixtures are deliberately not updated.
"""
import ast
import copy
import inspect
import io
import json
import tempfile
import unittest
import urllib.error
import zipfile
from pathlib import Path
from unittest import mock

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
        with mock.patch.object(modops, "plan_request", wraps=modops.plan_request) as validated, \
                mock.patch.object(modops, "verified_new_plan", wraps=modops.verified_new_plan) as verified, \
                mock.patch.object(modops, "acquire_get", side_effect=AssertionError("network forbidden")):
            self.prepare(required_only=True)
            before_profile = tree(self.mo2 / "profiles/Fresh")
            downloads_before = tree(self.root / "quarantine")
            r = self.install()
            installed = tree(self.mo2)
            code, err = self.invoke(argv=self.audit_argv())
        self.assertEqual(code, 0, err)
        self.assertEqual(validated.call_count, 4)  # plan, acquire, install, receipt-bound audit
        for call in validated.call_args_list:
            self.assertEqual(call.kwargs, {"automated": True})
            self.assertEqual(call.args[0]["required_categories"], [])
            self.assertEqual(call.args[0]["exact_selection"], ["nexus.1.10"])
        self.assertEqual(verified.call_count, 2)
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


class SourceFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.run = self.root / "run"
        self.downloads = self.root / "downloads"
        self.run.mkdir()
        self.downloads.mkdir()
        self.files, self.counters, self.checkpoints = [], {}, []
        self.policy = copy.deepcopy(pipeline.POLICY)
        self.check = mock.Mock()
        self.store = ap.Artifacts(self.run, self.files, self.counters, self.policy["caps"],
                                 checkpoint=lambda: self.checkpoints.append(copy.deepcopy((self.files, self.counters))),
                                 check=self.check)
        self.hits, self.mods, self.listings = {}, {}, {}
        self.transport = mock.Mock(side_effect=self.wire)
        self.wait = mock.Mock()
        self.adapter = ap.NexusAdapter(self.store, query_once=self.transport, wait=self.wait)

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
        with zipfile.ZipFile(path, "w") as out:
            for member, value in (members or {f"textures/{mid}-{fid}.dds": f"data-{mid}-{fid}".encode()}).items():
                out.writestr(member, value)
        h = supply.hash_archive(path)
        self.hits[h["md5"]] = [{"gameId": modops.NEXUS_GAME_ID, "fileName": name, "fileSize": h["size"],
                                "modFile": {"modId": mid, "fileId": fid, "name": "File", "version": "1.0",
                                            "category": category, "mod": {"name": mod_name or f"Mod {mid}"}}}]
        self.mods[mid] = {"modId": mid, "name": mod_name or f"Mod {mid}", "status": "published",
                          "modRequirements": {"nexusRequirements": {"nodes": []}}}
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


class ArtifactTests(SourceFixture):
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
        rows = self.intake()
        self.assertEqual(rows[0]["requirements"], {"mod_id": 1, "required_mod_ids": [2, 3], "external": False})
        self.assertEqual(self.mods[1]["modRequirements"]["nexusRequirements"], nr)  # adapter never mutates the cached raw capture
        for value in ("01", "0", -1, True, 1.5, None, "10000000000", "2147483648"):
            projected = ap.project_requirements({"modRequirements": {"nexusRequirements": {"nodes": [{"modId": value}]}}}, 1)
            self.assertTrue(projected["external"])
        for payload in ({}, {"modRequirements": None}, {"modRequirements": {"nexusRequirements": {"nodes": [None]}}},
                        {"modRequirements": {"nexusRequirements": {"nodes": [], "pageInfo": None}}},
                        {"modRequirements": {"nexusRequirements": {"nodes": [], "totalCount": 2}}},
                        {"modRequirements": {"nexusRequirements": {"nodes": [], "pageInfo": {"hasNextPage": True}}}}):
            self.assertEqual(ap.project_requirements(payload, 1), "unknown")
        self.assertEqual(ap.project_requirements({"modRequirements": {"nexusRequirements": {
            "nodes": [{"modId": 2, "externalRequirement": True}, {"url": "external"}]}}}, 1),
            {"mod_id": 1, "required_mod_ids": [2], "external": True})

    def test_missing_requirements_capture_stays_unknown(self):
        self.add()
        self.add(2)
        del self.mods[1]["modRequirements"]
        self.mods[2]["modRequirements"] = {"nexusRequirements": "malformed"}
        self.assertEqual([r["requirements"] for r in self.intake()], ["unknown", "unknown"])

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
            body = raw(artifact or {"schema": modops.NEW_PLAN_SCHEMA, "status": "SELECTED", "blocked": []})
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
                  main=self.synthetic_command(artifact={"schema": modops.NEW_PLAN_SCHEMA, "status": "BLOCKED",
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
                                artifact={"schema": modops.NEW_PLAN_SCHEMA, "status": "BLOCKED", "blocked": [{"code": code}]}))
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
                  "artifact": artifact, "output_key": key, "stdout": "", "stderr": ""}
        rel = prefix + "/command.json"
        self.store.json(rel, result, stage)
        return rel, expected

    def outcome(self, stage, status="PASS", exit_code=0, codes=(), *, doc=None, mutate=None, **kwargs):
        rel, expected = self.evidence(stage, status, exit_code, codes, doc=doc, mutate=mutate)
        return ap.autopilot_outcome(self.store, rel, expected_install=expected, **kwargs)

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
                 ("plan", "PASS", ("PLAN_SELECTED",), {"schema": modops.NEW_PLAN_SCHEMA, "status": "SELECTED", "blocked": []}),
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

    def test_audit_pass_all_seven_incomplete_codes_and_other_human_findings(self):
        out = self.outcome("audit", doc=self.audit_doc())
        self.assertEqual(out["terminal"], "TRIAL_INSTALLED_AUDITED")
        for code in ap.AUDIT_INCOMPLETE_CODES:
            with self.subTest(code=code):
                out = self.outcome("audit", "NEEDS_HUMAN", 3, [code], doc=self.audit_doc("NEEDS_HUMAN"))
                self.assertEqual(out["terminal"], "TRIAL_INSTALLED_AUDIT_INCOMPLETE")
                self.assertEqual(out["classification"]["kind"], "FAIL")  # terminal observation, not EXCLUDABLE/PASS
        out = self.outcome("audit", "NEEDS_HUMAN", 3, [*ap.AUDIT_INCOMPLETE_CODES, "AUDIT_LOOSE_CONFLICT"],
                           doc=self.audit_doc("NEEDS_HUMAN"))
        self.assertEqual(out["terminal"], "AUDIT_FINDINGS")
        syntax = ast.parse(inspect.getsource(modops.audit_run))
        emitted = {n.args[0].value for n in ast.walk(syntax) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                   and n.func.attr == "human" and n.args and isinstance(n.args[0], ast.Constant)}
        self.assertTrue(ap.AUDIT_INCOMPLETE_CODES <= emitted)
        self.assertEqual(len(ap.AUDIT_INCOMPLETE_CODES), 7)

    def test_defer_tools_and_activity_qualified_stale_rows(self):
        for stage in ("acquire", "install"):
            for status, code, reason in (("DEFER", 4, "SYNTHETIC_DEFER"), ("FAIL", 1, "TOOLS_RUNNING")):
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
        self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: self.outcome("acquire", "DEFER", 4, ["WAIT"], doc={"schema": "wrong"}))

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


class TrialFixture(PlanningFixture):
    def setUp(self):
        super().setUp()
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
        tool = self.root / "pinned-tool"
        tool.mkdir()
        for patch in (mock.patch.object(modops, "seven_zip_root", return_value=tool),
                      mock.patch.object(modops, "_seven_zip_managed_valid", return_value=tool / "7z.exe")):
            patch.start()
            self.addCleanup(patch.stop)

    def prepare_trial(self, *, plugins=False):
        self.add(1, members={"One.esp": plugin()} if plugins else None)
        self.add(2)
        rows = self.intake()
        facts = [self.inspect(row) for row in rows]
        result = self.plan_downloads(facts, {r["intake"]["id"]: r["requirements"] for r in rows})
        self.trial = ap.TrialStages(self.store, result["plan_path"], "hardware.json", self.mo2, "Autopilot", self.policy,
                                   before_mutation=self.before, owner_active=self.active)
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
        self.policy["caps"]["disk_bytes"] = left
        # Policy bytes must stay bound: changing caps invalidates this context;
        # simulate spent bytes instead, as a resumed run would.
        self.policy["caps"]["disk_bytes"] = original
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


if __name__ == "__main__":
    unittest.main()
