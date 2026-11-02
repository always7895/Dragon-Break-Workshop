"""D4 (owner decision 2026-10-18): archives the user placed in the downloads folder, from any mod site.

The policy route owner_supplied identifies such an archive by its SHA256 only, reads the MO2 .meta file next to it without following it, makes
no request for it, and uses the plugin masters alone as its dependency basis (item (f)). Every safety rule of the amendment still holds for it.
Synthetic archives, captures, gates and folders only; nothing here touches a real instance, a save, the network or the owner's settings.
"""
import copy
import hashlib
import json
import tempfile
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from mo2fixture import modops
from test_modops_autonomy_supply import Fixture as SupplyFixture, runner, scan_record
from test_modops_autonomy_synth import POLICY, s, sha
from test_modops_autonomy_synth_rules import add_plugin, archive, capture, gate, raw, request, syn
from test_modops_autopilot import PlanningFixture, ProtectionFixture, SourceFixture, TrialFixture, ap, pipeline
import test_modops_autopilot as apt
from test_modops_newplan import hardware

ROUTES = ["github_digest", "nexus_present", "owner_supplied"]


def owner_policy(routes=ROUTES):
    p = copy.deepcopy(POLICY)
    p["acquisition"]["routes"] = list(routes)
    return p


def owner_source(n=1, *, state="SOURCE_UNVERIFIED", value=None, name=None, category="textures"):
    arc = archive(n)
    digest = arc["sha256"]
    version = "0." + digest[:12]
    cid = "owner." + digest[:16]
    page = value if state == "META_URL" else "https://owner-supplied.invalid/" + digest
    return {"schema": syn.SOURCE_SCHEMA, "nexus_requirements": "unknown", "github_license": None,
            "owner_source": {"state": state, "value": value},
            "intake": {"id": cid, "name": name or f"Owner Mod {n}", "version": version, "family": cid, "categories": [category],
                       "source": {"community": "owner-supplied", "page_url": page, "release": version, "file_id": digest,
                                  "file_name": f"owner-{n}.zip", "sha256": digest, "hash_trust": "content-hash",
                                  "retrieval": {"route": "manual"}},
                       "rights": dict.fromkeys(("acquire", "modify", "translate", "redistribute"), "unknown")}}


def owner_gate(arc, src, policy):
    g = gate(arc, src, policy)
    g["facts"]["route"] = {"route": "manual", "quarantine": True, "acquisition_route": "owner_supplied"}
    return g


def synth(sources, archives, *, policy=None, req=None, gates=None):
    policy = owner_policy() if policy is None else policy
    req = request() if req is None else req
    blobs, candidates = {}, []
    for i, (src, arc) in enumerate(zip(sources, archives)):
        blob = raw(src)
        digest = sha(blob)
        blobs[digest] = blob
        make = owner_gate if src["intake"]["source"]["community"] == "owner-supplied" else gate
        candidates.append({"id": src["intake"]["id"], "source_ref": digest, "intake": copy.deepcopy(src["intake"]),
                           "gate": gates[i] if gates else make(arc, src, policy), "archive_facts": copy.deepcopy(arc)})
    facts = {"schema": syn.FACTS_SCHEMA, "captured_on": "2026-10-18", "policy_sha256": sha(syn.bound(policy)[0]),
             "request_sha256": sha(syn.bound(req)[0]),
             "sources": [{"file": f"source-{i}.json", "sha256": d} for i, d in enumerate(blobs)], "candidates": candidates}
    return syn.synthesize(raw(facts), blobs, policy, req), facts, blobs, policy, req


class SynthesisTests(unittest.TestCase):
    def test_owner_row_identity_rights_basis_ranking_and_evidence(self):
        data, facts, blobs, policy, req = synth([owner_source(1)], [archive(1)])
        doc = json.loads(data)
        self.assertEqual(doc["catalogue"]["excluded"], [])
        row = doc["candidates"][0]
        digest = archive(1)["sha256"]
        cid = "owner." + digest[:16]
        self.assertEqual((row["id"], row["family"], row["name"], row["version"]), (cid, cid, "Owner Mod 1", "0." + digest[:12]))
        self.assertEqual(row["source"], {"community": "owner-supplied", "page_url": "https://owner-supplied.invalid/" + digest,
                                         "release": "0." + digest[:12], "file_id": digest, "file_name": "owner-1.zip", "sha256": digest,
                                         "hash_trust": "content-hash", "retrieval": {"route": "manual"}})
        self.assertEqual(row["rights"], {"acquire": "allowed", "modify": "unknown", "translate": "unknown", "redistribute": "restricted",
                                         "evidence": ["S2 route: owner_supplied", "S2 never grants modification/translation; NEVER_REDISTRIBUTE"]})
        self.assertEqual(row["dependencies"], [])
        self.assertEqual(row["ranking"], {"kind": "automated-policy", **dict.fromkeys(syn.UNASSESSED, "UNASSESSED_AUTOMATED"),
                                          "compatibility_recorded": False, "recorded_conflicts": 0, "zh_tw_evidence": "none",
                                          "evidence": [syn.CONFLICT_EVIDENCE], "dependency_basis": "masters-only"})
        evidence = doc["catalogue"]["evidence"]
        self.assertIn(cid + ": no author-declared list; plugin masters only (DEPENDENCIES_MASTERS_ONLY): no plugin master beyond the base game; "
                      "every other dependency is unknown and not verified", evidence)
        self.assertIn(cid + ": owner-supplied archive; identity by SHA256 only, no authenticity, authorship or release-integrity claim; "
                      "source SOURCE_UNVERIFIED", evidence)
        self.assertTrue({"DEPENDENCIES_MASTERS_ONLY", "ROUTE_OWNER_SUPPLIED", "SOURCE_UNVERIFIED"} <= set(doc["catalogue"]["gaps"]))
        self.assertEqual(syn.validate_automated(data, raw(facts), blobs, policy, req), doc)

    def test_a_source_named_by_the_metadata_is_recorded_and_clears_only_the_unverified_gap(self):
        src = owner_source(2, state="META_URL", value="https://example.org/mods/two")
        data, *_ = synth([src], [archive(2)])
        doc = json.loads(data)
        self.assertEqual(doc["candidates"][0]["source"]["page_url"], "https://example.org/mods/two")
        self.assertIn('source META_URL "https://example.org/mods/two"', " ".join(doc["catalogue"]["evidence"]))
        self.assertIn("ROUTE_OWNER_SUPPLIED", doc["catalogue"]["gaps"])
        self.assertNotIn("SOURCE_UNVERIFIED", doc["catalogue"]["gaps"])

    def test_the_policy_must_list_the_route_and_the_gate_must_record_exactly_it(self):
        src, arc = owner_source(), archive()
        cid = src["intake"]["id"]
        data, *_ = synth([src], [arc], policy=owner_policy(["github_digest", "nexus_present"]))
        self.assertEqual(json.loads(data)["catalogue"]["excluded"], [{"id": cid, "code": "ROUTE_NOT_ALLOWED"}])
        policy = owner_policy()
        for recorded, code in (("nexus_present", "ROUTE_NOT_ALLOWED"), ("github_digest", "ROUTE_NOT_ALLOWED"), (None, "ROUTE_UNRECORDED")):
            with self.subTest(recorded=recorded):
                g = owner_gate(arc, src, policy)
                if recorded is None:
                    del g["facts"]["route"]["acquisition_route"]
                else:
                    g["facts"]["route"]["acquisition_route"] = recorded
                data, *_ = synth([src], [arc], gates=[g])
                self.assertEqual(json.loads(data)["catalogue"]["excluded"], [{"id": cid, "code": code}])
        for community_source in (capture(1), capture(1, github=True)):  # no other community may take the owner route
            with self.subTest(community=community_source["intake"]["source"]["community"]):
                arc1 = archive(1)
                g = gate(arc1, community_source, policy)
                g["facts"]["route"]["acquisition_route"] = "owner_supplied"
                data, *_ = synth([community_source], [arc1], gates=[g])
                self.assertEqual([r["code"] for r in json.loads(data)["catalogue"]["excluded"]], ["ROUTE_NOT_ALLOWED"])

    def test_the_sha256_binds_the_gate_the_archive_facts_and_the_source(self):
        src, arc = owner_source(), archive()
        cid = src["intake"]["id"]
        g = owner_gate(arc, src, owner_policy())
        g["facts"]["sha256"] = "f" * 64
        self.assertEqual(json.loads(synth([src], [arc], gates=[g])[0])["catalogue"]["excluded"], [{"id": cid, "code": "HASH_MISMATCH"}])
        other = archive()
        other["sha256"] = "e" * 64
        g = owner_gate(other, src, owner_policy())
        self.assertEqual(json.loads(synth([src], [other], gates=[g])[0])["catalogue"]["excluded"], [{"id": cid, "code": "HASH_UNTRUSTED"}])

    def test_native_code_in_an_owner_supplied_archive_is_still_excluded(self):
        for extension in ("dll", "pex"):
            with self.subTest(extension=extension):
                arc = archive()
                arc["inspection"]["extensions"] = {extension: 1}
                arc["installed_paths"] = [f"skse/plugins/x.{extension}"]
                src = owner_source()
                data, *_ = synth([src], [arc])
                self.assertEqual(json.loads(data)["catalogue"]["excluded"], [{"id": src["intake"]["id"], "code": "CODE_CONTENT"}])

    def test_the_source_records_are_validated(self):
        clean_gate = owner_gate(archive(), owner_source(), owner_policy())  # the edits below change the source record, not the gate

        def refused(source, arc=None):
            with self.assertRaises(syn.SynthError) as caught:
                synth([source], [arc or archive()], gates=[clean_gate])
            self.assertEqual(caught.exception.code, "AUTOMATED_INPUT_INVALID")
        missing = owner_source()
        del missing["owner_source"]
        refused(missing)
        stray = capture(1)
        stray["owner_source"] = {"state": "SOURCE_UNVERIFIED", "value": None}
        refused(stray)
        for state, value in (("SOURCE_UNVERIFIED", "https://example.org/x"), ("META_URL", None), ("UNKNOWN_STATE", None), ("META_REPOSITORY", "")):
            with self.subTest(state=state, value=value):
                bad = owner_source()
                bad["owner_source"] = {"state": state, "value": value}
                refused(bad)
        for edit in (lambda i: i.update(id="owner." + "0" * 16), lambda i: i.update(family="owner.other"),
                     lambda i: i["source"].update(file_id="1"), lambda i: i["source"].update(file_id="f" * 64),
                     lambda i: i.update(id="owner." + "0" * 16, family="owner." + "0" * 16), lambda i: i["source"].update(hash_trust="publisher-digest"),
                     lambda i: i["source"].update(retrieval={"route": "nexus"}), lambda i: i["source"].update(community="elsewhere"),
                     lambda i: i["source"].update(file_name="unknown")):
            with self.subTest(edit=edit):
                bad = owner_source()
                edit(bad["intake"])
                refused(bad)
        withnexus = owner_source()
        withnexus["nexus_requirements"] = {"mod_id": 1, "required_mod_ids": [], "external": False}
        refused(withnexus)

    def test_masters_are_the_only_dependency_basis(self):
        provider_arc, user_arc = archive(2), archive(1)
        add_plugin(provider_arc, "Provider.esp")
        add_plugin(user_arc, "User.esp", masters=("Skyrim.esm", "Provider.esp"))
        user, provider = owner_source(1), owner_source(2)
        data, *_ = synth([user, provider], [user_arc, provider_arc])
        rows = {r["id"]: r for r in json.loads(data)["candidates"]}
        edges = rows[user["intake"]["id"]]["dependencies"]
        self.assertEqual([(d["kind"], d["any_of"][0]["id"], d["reason"]) for d in edges],
                         [("required", provider["intake"]["id"], "plugin master: Provider.esp; installed Data-root provider")])
        self.assertEqual(rows[provider["intake"]["id"]]["dependencies"], [])
        # no provider, or two providers: unknown, so the planner excludes the candidate (DEPENDENCIES_UNKNOWN)
        self.assertEqual(json.loads(synth([user], [user_arc])[0])["candidates"][0]["dependencies"], "unknown")
        twin_arc, twin = archive(3), owner_source(3)
        add_plugin(twin_arc, "provider.ESP")
        both = json.loads(synth([user, provider, twin], [user_arc, provider_arc, twin_arc])[0])
        self.assertEqual({r["id"]: r["dependencies"] for r in both["candidates"]}[user["intake"]["id"]], "unknown")
        # an unknown plugin list is unknown, never an empty basis
        unknown = archive(4)
        unknown["plugins"] = "unknown"
        self.assertEqual(json.loads(synth([owner_source(4)], [unknown])[0])["candidates"][0]["dependencies"], "unknown")

    def test_a_declared_list_keeps_its_bytes_and_an_absent_one_falls_back_to_masters(self):
        data, *_ = synth([capture(1)], [archive(1)])
        doc = json.loads(data)
        self.assertNotIn("dependency_basis", doc["candidates"][0]["ranking"])
        self.assertNotIn("DEPENDENCIES_MASTERS_ONLY", doc["catalogue"]["gaps"])
        absent = capture(1)
        absent["nexus_requirements"] = "unknown"  # the capture holds no requirement list at all
        row = json.loads(synth([absent], [archive(1)])[0])["candidates"][0]
        self.assertEqual((row["dependencies"], row["ranking"]["dependency_basis"]), ([], "masters-only"))
        self.assertTrue(any("no author-declared list; plugin masters only" in v for v in json.loads(synth([absent], [archive(1)])[0])["catalogue"]["evidence"]))

    def test_a_list_that_is_incomplete_is_not_an_absent_list_and_excludes_the_candidate(self):
        """B1-3 (review b-1): masters only applies where no list exists. A paged, truncated or miscounted list keeps requirements unknown, whatever its first page showed."""
        incomplete = capture(1)
        incomplete["nexus_requirements"] = "incomplete"
        data, *_ = synth([incomplete], [archive(1)])
        doc = json.loads(data)
        row = doc["candidates"][0]
        self.assertEqual(row["dependencies"], "unknown")
        self.assertNotIn("dependency_basis", row["ranking"])
        self.assertNotIn("DEPENDENCIES_MASTERS_ONLY", doc["catalogue"]["gaps"])
        text = " ".join(doc["catalogue"]["evidence"])
        self.assertIn("Nexus requirement list incomplete (truncated or paged); dependencies unknown", text)
        self.assertNotIn("no author-declared list", text, "an incomplete list is not described as an absent one")
        # the marker belongs to a Nexus capture only
        for source in (owner_source(2), capture(3, github=True)):
            with self.subTest(community=source["intake"]["source"]["community"]):
                bad = copy.deepcopy(source)
                bad["nexus_requirements"] = "incomplete"
                with self.assertRaises(syn.SynthError):
                    synth([bad], [archive(2 if source["intake"]["source"]["community"] == "owner-supplied" else 3)])
        with self.assertRaises(syn.SynthError):  # and nothing else is a marker
            other = capture(1)
            other["nexus_requirements"] = "partial"
            synth([other], [archive(1)])
        external = capture(1)
        external["nexus_requirements"]["external"] = True  # a declared requirement that maps to no candidate still excludes
        self.assertEqual(json.loads(synth([external], [archive(1)])[0])["candidates"][0]["dependencies"], "unknown")

    def test_the_planner_ranks_masters_only_below_a_declared_list(self):
        declared, owner = capture(1), owner_source(2)
        data, facts, *_ = synth([declared, owner], [archive(1), archive(2)])
        doc = json.loads(data)
        by_id = {c["id"]: c for c in doc["candidates"]}
        plan = modops.plan_new_modlist(doc["catalogue"], by_id, modops.plan_request(request()), modops.plan_hardware(hardware()),
                                       {"sources": {"sha256": sha(raw(facts["sources"]))}})
        self.assertEqual((plan["status"], plan["install_order"]), ("SELECTED", ["nexus.1.10"]))
        self.assertEqual(plan["assumptions"]["ranking_order"],
                         ["dependency_basis", "compatibility_recorded", "recorded_conflicts", "zh_tw_evidence"])
        self.assertTrue(any("dependency_basis declared preferred to masters-only" in v for v in json.dumps(plan).split('"')))
        def solve(sources, archives):
            data, facts, *_ = synth(sources, archives)
            doc = json.loads(data)
            return modops.plan_new_modlist(doc["catalogue"], {c["id"]: c for c in doc["candidates"]}, modops.plan_request(request()),
                                           modops.plan_hardware(hardware()), {"sources": {"sha256": sha(raw(facts["sources"]))}})
        # two masters-only rows are an exact tie again: the owner pins or the planner blocks
        self.assertEqual([b["code"] for b in solve([owner_source(1), owner_source(2)], [archive(1), archive(2)])["blocked"]], ["AMBIGUOUS_CHOICE"])
        # without a masters-only row the plan names the original order, byte for byte
        plan = solve([capture(1)], [archive(1)])
        self.assertEqual(plan["assumptions"]["ranking_order"], ["compatibility_recorded", "recorded_conflicts", "zh_tw_evidence"])


class PolicyRouteTests(unittest.TestCase):
    def test_the_route_is_part_of_the_closed_set(self):
        a = modops.toolkit_sibling("autonomy")
        self.assertEqual(a.ACQUISITION_ROUTES, ("github_digest", "nexus_present", "nexus_premium", "owner_supplied"))
        self.assertEqual(syn.ROUTES, a.ACQUISITION_ROUTES)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "policy.json"
            def load(routes):
                p = copy.deepcopy(POLICY)
                p["acquisition"]["routes"] = routes
                path.write_bytes(json.dumps(p, sort_keys=True, separators=(",", ":")).encode("utf-8"))
                return a.load_policy(path)[1]["acquisition"]["routes"]
            self.assertEqual(load(["owner_supplied"]), ["owner_supplied"])
            self.assertEqual(load(list(a.ACQUISITION_ROUTES)), list(a.ACQUISITION_ROUTES))
            for bad in ([], ["owner_supplied", "owner_supplied"], ["owner-supplied"], ["unknown"], list(a.ACQUISITION_ROUTES) + ["extra"]):
                with self.subTest(routes=bad), self.assertRaises(a.AutonomyPolicyError):
                    load(bad)

    def test_the_synthesizer_refuses_an_unknown_route_name(self):
        policy = owner_policy(["owner-supplied"])
        with self.assertRaises(syn.SynthError):
            synth([owner_source()], [archive()], policy=policy)


class RightsAndGateTests(SupplyFixture):
    def owner_row(self, digest):
        return {"source": {"community": "owner-supplied", "page_url": "https://owner-supplied.invalid/" + digest, "release": "0.1",
                           "file_id": digest, "file_name": "a.zip", "sha256": digest, "hash_trust": "content-hash",
                           "retrieval": {"route": "manual"}},
                "rights": dict.fromkeys(("acquire", "modify", "translate", "redistribute"), "unknown")}

    def setUp(self):
        super().setUp()
        self.policy = owner_policy()
        self.raw = syn.bound(self.policy)[0]

    def test_rights_for_the_route(self):
        row = self.owner_row("a" * 64)
        out = s.rights(row, None, self.policy)
        self.assertEqual((out["acquire"], out["install_personal"], out["modify_translate_private"], out["redistribute"]),
                         ("ALLOW", "ALLOW", "UNKNOWN", "EXCLUDE"))
        self.assertIn("NEVER_REDISTRIBUTE", out["evidence"])
        for edit, reason in ((lambda r: r["source"].update(retrieval={"route": "nexus"}), "SOURCE_ROUTE_MISMATCH"),
                             (lambda r: r["source"].update(retrieval={"route": "https"}), "SOURCE_ROUTE_MISMATCH"),
                             (lambda r: r["source"].update(hash_trust="unverified"), "ROUTE_NOT_ALLOWED"),
                             (lambda r: r["source"].update(hash_trust="nexus-identity"), "ROUTE_NOT_ALLOWED"),
                             (lambda r: r["source"].update(sha256="unknown"), "ROUTE_NOT_ALLOWED"),
                             (lambda r: r["rights"].update(acquire="restricted"), "CATALOGUE_ACQUIRE_RESTRICTED")):
            with self.subTest(reason=reason):
                changed = self.owner_row("a" * 64)
                edit(changed)
                out = s.rights(changed, None, self.policy)
                self.assertEqual(out["acquire"], "EXCLUDE")
                self.assertIn(reason, out["evidence"])
        self.policy["acquisition"]["routes"] = ["github_digest", "nexus_present"]
        self.assertIn("ROUTE_NOT_ALLOWED", s.rights(row, None, self.policy)["evidence"])
        # a Nexus or GitHub route is not satisfied by the owner route
        self.policy["acquisition"]["routes"] = ["owner_supplied"]
        for community in ("github", "nexus"):
            other = self.owner_row("a" * 64)
            other["source"].update(community=community, retrieval={"route": "github-release" if community == "github" else "nexus"})
            self.assertEqual(s.rights(other, None, self.policy)["acquire"], "EXCLUDE")

    def test_bare_allowlists_and_the_native_code_allowlist_never_reach_an_owner_archive(self):
        self.policy["rights"]["github_allowlist"] = ["o/r"]
        self.policy["rights"]["nexus_allowlist"] = [{"mod_id": 1}]
        self.policy["acquisition"]["native_code_allowlist"] = [{"source": "github", "id": "o/r"}, {"source": "nexus", "id": "mod:1"}]
        row = self.owner_row("b" * 64)
        self.assertEqual(s.rights(row, None, self.policy)["modify_translate_private"], "UNKNOWN")
        self.assertFalse(s._code_allowlisted(row, self.policy))

    def test_one_pass_gate_hashes_scans_and_inspects_without_any_identity_lookup(self):
        self.archive()
        digest = sha(self.path.read_bytes())
        seen = []
        deps = self.deps(stage_hook=lambda stage, path: seen.append(stage))
        out = s.gate(self.owner_row(digest), self.path, None, (self.raw, self.policy), deps=deps, acquisition_route="owner_supplied")
        self.assertEqual(out["verdict"], "PASS", out)
        self.assertEqual(seen, ["rights", "route", "hash", "scan", "inspection"])
        deps["identify"].assert_not_called()
        self.assertEqual(out["facts"]["route"], {"route": "manual", "quarantine": True, "acquisition_route": "owner_supplied"})
        self.assertEqual(out["facts"]["sha256"], digest)
        self.assertEqual(out["facts"]["rights"]["modify_translate_private"], "UNKNOWN")

    def test_bytes_that_differ_from_the_recorded_sha256_stop_before_listing_or_scanning(self):
        self.archive()
        lister = mock.Mock(side_effect=AssertionError("no listing before the hash is bound"))
        deps = self.deps(lister=lister)
        out = s.gate(self.owner_row("c" * 64), self.path, None, (self.raw, self.policy), deps=deps, acquisition_route="owner_supplied")
        self.assertEqual((out["verdict"], out["reasons"], out["stage"]), ("EXCLUDE", ["HASH_MISMATCH"], "equality"))
        lister.assert_not_called()
        deps["runner"].assert_not_called()

    def test_code_scripts_and_unscannable_content_stay_excluded(self):
        for members, reason in (({"skse/plugins/x.dll": b"MZ"}, "CODE_CONTENT"), ({"scripts/x.pex": b"pex"}, "CODE_CONTENT"),
                                ({"x.exe": b"MZ"}, "CODE_CONTENT"), ({"nested.zip": b"PK"}, "NESTED_ARCHIVE"),
                                ({"readme.docx": b"x"}, "EXTENSION_NOT_ALLOWED")):
            with self.subTest(members=sorted(members)):
                self.archive(members)
                out = s.gate(self.owner_row(sha(self.path.read_bytes())), self.path, None, (self.raw, self.policy), deps=self.deps(),
                             acquisition_route="owner_supplied")
                self.assertEqual(out["verdict"], "EXCLUDE")
                self.assertIn(reason, out["reasons"])
        self.archive()
        out = s.gate(self.owner_row(sha(self.path.read_bytes())), self.path, None, (self.raw, self.policy),
                     deps=self.deps(runner=runner(scan_record(exit_code=2, reason="NONZERO_EXIT", threats=["X"]))), acquisition_route="owner_supplied")
        self.assertEqual(out["verdict"], "EXCLUDE")
        self.assertIn("THREAT", out["reasons"])
        out = s.gate(self.owner_row("d" * 64), self.path, None, (self.raw, owner_policy(["nexus_present"])), deps=self.deps(),
                     acquisition_route="owner_supplied")
        self.assertEqual(out["reasons"], ["ROUTE_NOT_ALLOWED"])


class MetaSourceTests(SourceFixture):
    def meta(self, text, name="thing.zip"):
        path = self.downloads / name
        path.write_bytes(b"zip bytes")
        (self.downloads / (name + ".meta")).write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
        return path

    def test_well_formed_sources_in_order_of_preference(self):
        cases = (("[General]\nurl=https://www.example.org/mods/12?tab=files\nrepository=Nexus\ninstallationFile=a.zip\n",
                  {"state": "META_URL", "value": "https://www.example.org/mods/12?tab=files"}),
                 ("[General]\nrepository=Nexus\ninstallationFile=a.zip\n", {"state": "META_REPOSITORY", "value": "Nexus"}),
                 ("[General]\ninstallationFile=A Mod-1-0.7z\n", {"state": "META_INSTALLATION_FILE", "value": "A Mod-1-0.7z"}),
                 ("; comment\n[General]\ngameName=skyrimspecialedition\nurl = https://github.com/o/r/releases/tag/v1\n[Other]\nurl=dup\n",
                  {"state": "META_URL", "value": "https://github.com/o/r/releases/tag/v1"}))
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(ap.parse_meta_source(text), expected)

    def test_malformed_or_unusable_metadata_is_source_unverified(self):
        unverified = {"state": "SOURCE_UNVERIFIED", "value": None}
        for text in ("", "[General]\n", "[General\nurl=https://example.org/x\n", "[General]\nurl=https://example.org/x\nurl=https://example.org/y\n",
                     "[General]\nnot a key value line\n", "[General]\nurl=C:/Users/someone/Downloads/a.zip\n",
                     "[General]\nurl=/home/someone/a.zip\n", "[General]\nurl=http://example.org/x\n", "[General]\nurl=https://user:pw@example.org/x\n",
                     "[General]\nurl=https://example.org/x?token=abc\n", "[General]\nurl=https://127.0.0.1/x\n", "[General]\nurl=https://exämple.org/x\n",
                     "[General]\nurl=https://example.org/x\x01\n", "[General]\ninstallationFile=C:\\mods\\a.zip\n",
                     "[General]\ninstallationFile=../a.zip\n", "[General]\nrepository=\n", "[General]\nrepository=" + "x" * 80 + "\n",
                     "[Settings]\nurl=https://example.org/x\n",
                     "[General]\nurl=https://example.org:8443/x\n", "[General]\nurl=https://example.org/x\n; a note\x07\n"):
            with self.subTest(text=text):
                self.assertEqual(ap.parse_meta_source(text), unverified)
        self.assertEqual(ap.parse_meta_source(None), unverified)

    def test_an_unusable_value_makes_the_whole_file_unverified_and_never_falls_back_to_the_next_key(self):
        """B1-4 (review b-1): a url that is present but unusable must not leave the file's source to a repository or installationFile that sits beside it."""
        unverified = {"state": "SOURCE_UNVERIFIED", "value": None}
        good_repository, good_file = "repository=Nexus\n", "installationFile=a.zip\n"
        for bad_url in ("https://user:pw@example.org/x", "https://example.org:8443/x", "https://example.org/x?token=abc", "http://example.org/x", "C:/Users/someone/a.zip",
                        "https://127.0.0.1/x", "https://exämple.org/x", "x" * 600):
            for beside in (good_repository, good_file, good_repository + good_file):
                with self.subTest(url=bad_url[:30], beside=beside):
                    self.assertEqual(ap.parse_meta_source("[General]\nurl=" + bad_url + "\n" + beside), unverified)
        for bad_repository in ("x" * 80, "has/slash", "-leading dash"):  # a usable installationFile beside an unusable repository
            with self.subTest(repository=bad_repository[:20]):
                self.assertEqual(ap.parse_meta_source("[General]\nrepository=" + bad_repository + "\n" + good_file), unverified)
        for bad_file in (chr(92) + "a.zip", "../a.zip", "a" * 300, ".."):  # a usable url beside an unusable installationFile
            with self.subTest(installation_file=bad_file[:20]):
                self.assertEqual(ap.parse_meta_source("[General]\nurl=https://example.org/ok\ninstallationFile=" + bad_file + "\n"), unverified)
        # an empty value is no claim: MO2 writes one for what it does not know, and the next usable key still speaks
        self.assertEqual(ap.parse_meta_source("[General]\nurl=\nrepository=Nexus\n"), {"state": "META_REPOSITORY", "value": "Nexus"})
        self.assertEqual(ap.parse_meta_source("[General]\nurl=\nrepository=\ninstallationFile=a.zip\n"), {"state": "META_INSTALLATION_FILE", "value": "a.zip"})
        self.assertEqual(ap.parse_meta_source("[General]\nurl=https://example.org/ok\nrepository=\n"), {"state": "META_URL", "value": "https://example.org/ok"})
        self.assertEqual(ap.parse_meta_source("[General]\nurl=\nrepository=\ninstallationFile=\n"), unverified)

    def test_the_file_is_read_plainly_and_never_followed(self):
        path = self.meta("[General]\nurl=https://example.org/mods/9\n")
        meta_bytes = (self.downloads / "thing.zip.meta").read_bytes()
        source, meta_sha = ap.read_meta_source(path)
        self.assertEqual(source, {"state": "META_URL", "value": "https://example.org/mods/9"})
        self.assertEqual(meta_sha, hashlib.sha256(meta_bytes).hexdigest())
        absent, none = ap.read_meta_source(self.downloads / "none.zip")
        self.assertEqual((absent, none), ({"state": "SOURCE_UNVERIFIED", "value": None}, None))
        self.assertEqual(ap.META_LIMIT, 16384)
        head = b"[General]\nurl=https://example.org/x\n; "
        exact = head + b"p" * (16384 - len(head) - 1) + b"\n"
        self.assertEqual(len(exact), 16384)
        path = self.meta(exact, "exact.zip")
        self.assertEqual(ap.read_meta_source(path), ({"state": "META_URL", "value": "https://example.org/x"}, hashlib.sha256(exact).hexdigest()),
                         "a file of exactly the limit is read")
        for blob in (b"\xff\xfe\x00[General]", exact + b"p"):
            with self.subTest(size=len(blob)):
                path = self.meta(blob, "other.zip")
                self.assertEqual(ap.read_meta_source(path), ({"state": "SOURCE_UNVERIFIED", "value": None}, None))
        (self.downloads / "dir.zip.meta").mkdir()
        self.assertEqual(ap.read_meta_source(self.downloads / "dir.zip"), ({"state": "SOURCE_UNVERIFIED", "value": None}, None))
        self.transport.assert_not_called()


class IntakeTests(SourceFixture):
    def unknown(self, name="Some Mod-1234.zip", members=None):
        path = self.downloads / name
        with zipfile.ZipFile(path, "w") as z:
            for member, value in (members or {"textures/x.dds": b"x"}).items():
                z.writestr(zipfile.ZipInfo(member, (2026, 10, 18, 0, 0, 0)), value)
        return path

    calls = 0

    def intake(self, *, owner, pins=None, requests=False):
        """intake_downloads over the downloads folder; requests=False asserts that nothing beyond identification touched the wire."""
        type(self).calls += 1
        self.prefix = f"n{type(self).calls}"
        ids = ap.identify_downloads(self.downloads, self.adapter, self.store, self.prefix)
        before = self.transport.call_count
        rows = ap.intake_downloads(ids, self.adapter, self.store, self.prefix, "2026-10-18", pins or {}, owner_supplied=owner)
        if not requests:
            self.assertEqual(self.transport.call_count, before, "the owner route makes no request")
        return rows

    def test_a_paged_requirement_list_is_incomplete_even_when_its_first_page_declares_a_requirement(self):
        """B1-3: the first page names mod 77, which no candidate provides; the second page is never read, so the list is incomplete and the candidate stays excluded."""
        self.add(1)
        self.mods[1]["modRequirements"] = {"nexusRequirements": {"totalCount": 1, "nodes": [{"modId": 77}], "pageInfo": {"hasNextPage": True}}}
        self.add(2)
        del self.mods[2]["modRequirements"]
        rows = self.intake(owner=False, requests=True)
        self.assertEqual([r["requirements"] for r in rows], ["incomplete", "unknown"])
        cap = json.loads(self.store.read(self.prefix + "/captures/1.json"))
        self.assertNotIn("requirements", cap["mod"], "no flattened claim from the first page")
        self.assertEqual(cap["requirements"], "incomplete")
        # the read-back tables of the capture and intake stages accept exactly the two markers and the projected object
        ap.internal_outcome(self.store, "capture", self.prefix + "/captures/1.json")
        ap.internal_outcome(self.store, "capture", self.prefix + "/captures/2.json")
        self.store.put("t4/intake.json", ap.canonical(rows), "intake")
        ap.internal_outcome(self.store, "intake", "t4/intake.json")
        for bad in ("partial", "", None, {"mod_id": 1}):
            with self.subTest(requirements=bad):
                changed = copy.deepcopy(rows)
                changed[0]["requirements"] = bad
                self.store.put("t5/intake.json", ap.canonical(changed), "intake")
                self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: ap.internal_outcome(self.store, "intake", "t5/intake.json"))
                (self.run / "t5" / "intake.json").unlink()
                self.files[:] = [f for f in self.files if f["path"] != "t5/intake.json"]

    def test_an_archive_no_route_identifies_is_excluded_without_the_route_and_taken_with_it(self):
        path = self.unknown()
        sha_ = hashlib.sha256(path.read_bytes()).hexdigest()
        off = self.intake(owner=False)
        self.assertEqual([r["status"] for r in off], ["NOT_FOUND"])
        on = self.intake(owner=True)
        row = on[0]
        self.assertEqual(row["status"], "OWNER_SUPPLIED")
        self.assertEqual((row["intake"]["id"], row["intake"]["family"]), ("owner." + sha_[:16],) * 2)
        self.assertEqual(row["requirements"], "unknown")
        self.assertEqual(row["owner_source"], {"state": "SOURCE_UNVERIFIED", "value": None})
        self.assertNotIn("meta_sha256", row)
        self.assertEqual((row["intake"]["name"], row["intake"]["source"]["file_name"]), ("Some Mod-1234", "Some Mod-1234.zip"))
        self.assertEqual(self.store.read(self.prefix + "/intake.json"), ap.canonical(on))
        ap.internal_outcome(self.store, "intake", self.prefix + "/intake.json")  # the closed read-back table accepts the row

    def test_the_metadata_source_and_its_hash_are_recorded(self):
        path = self.unknown("Mod X.zip")
        (self.downloads / "Mod X.zip.meta").write_bytes(b"[General]\nurl=https://www.example.org/mods/7\n")
        row = self.intake(owner=True)[0]
        self.assertEqual(row["owner_source"], {"state": "META_URL", "value": "https://www.example.org/mods/7"})
        self.assertEqual(row["intake"]["source"]["page_url"], "https://www.example.org/mods/7")
        self.assertEqual(row["meta_sha256"], hashlib.sha256(b"[General]\nurl=https://www.example.org/mods/7\n").hexdigest())
        self.assertEqual(path.read_bytes(), self.downloads.joinpath("Mod X.zip").read_bytes())

    def test_only_not_found_and_ambiguous_archives_take_the_route(self):
        self.add(1)                               # identified by Nexus: stays on the Nexus route
        self.add(2, category="OPTIONAL")          # identified but not a main file: stays excluded
        two = self.add(3)
        for hit in list(self.hits.values())[-1:]:
            self.hits[list(self.hits)[-1]] = hit + hit  # two answers for one hash: AMBIGUOUS
        self.unknown("Other.zip", {"textures/o.dds": b"o"})
        rows = self.intake(owner=True, requests=True)  # the Nexus rows spend their captures; the owner rows spend nothing
        self.assertEqual({r["file"]: r["status"] for r in rows},
                         {"1-10.zip": "IDENTIFIED", "2-20.zip": "FILE_NOT_MAIN", "3-30.zip": "OWNER_SUPPLIED", "Other.zip": "OWNER_SUPPLIED"})
        self.assertTrue(two.is_file())

    def test_duplicates_and_name_collisions_stay_excluded(self):
        one = self.unknown("Same.zip", {"textures/a.dds": b"a"})
        (self.downloads / "Copy.zip").write_bytes(one.read_bytes())
        self.unknown("Same Name.zip", {"textures/b.dds": b"b"})
        (self.downloads / "Same Name.7z").write_bytes(b"seven zip stand-in")
        rows = self.intake(owner=True)
        self.assertEqual({r["file"]: r["status"] for r in rows},
                         {"Copy.zip": "OWNER_SUPPLIED", "Same.zip": "DUPLICATE_ARCHIVE", "Same Name.7z": "NAME_COLLISION", "Same Name.zip": "NAME_COLLISION"})

    def test_a_name_the_catalogue_cannot_hold_is_refused(self):
        self.unknown("Trailing .zip")
        self.assertEqual([r["status"] for r in self.intake(owner=True)], ["OWNER_NAME_INVALID"])

    def test_owner_pins_may_name_an_owner_candidate_and_only_a_present_one(self):
        self.unknown()
        row = self.intake(owner=True)[0]
        pin = "autopilot.conflict." + row["intake"]["id"]
        self.assertEqual(self.intake(owner=True, pins={pin: "keep"})[0]["status"], "OWNER_SUPPLIED")
        # the pin survives only while the route is on: without it nothing is a candidate and the pin names nothing
        self.stopped("PIN_INVALID", lambda: self.intake(owner=False, pins={pin: "keep"}))
        self.stopped("PIN_INVALID", lambda: self.intake(owner=True, pins={"autopilot.conflict.owner." + "0" * 16: "keep"}))
        self.stopped("PIN_INVALID", lambda: self.intake(owner=True, pins={"autopilot.conflict.owner.XYZ": "keep"}))

    def test_a_tampered_row_fails_the_read_back_table(self):
        self.unknown()
        rows = self.intake(owner=True)
        for edit in (lambda r: r.update(requirements={"mod_id": 1, "required_mod_ids": [], "external": False}), lambda r: r.update(mod_id=1),
                     lambda r: r.update(owner_source={"state": "META_URL", "value": "https://example.org/x"}),
                     lambda r: r["intake"]["source"].update(community="nexus"), lambda r: r["intake"].update(id="owner." + "0" * 16),
                     lambda r: r["intake"]["source"].update(sha256=r["sha256"][:16] + "f" * 48, file_id=r["sha256"][:16] + "f" * 48),
                     lambda r: r["intake"]["source"].update(file_name="Other.zip")):
            with self.subTest(edit=edit):
                changed = copy.deepcopy(rows)
                edit(changed[0])
                self.store.put("t2/intake.json", ap.canonical(changed), "intake")
                self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: ap.internal_outcome(self.store, "intake", "t2/intake.json"))
                (self.run / "t2" / "intake.json").unlink()
                self.files[:] = [f for f in self.files if f["path"] != "t2/intake.json"]
        identify_rows = copy.deepcopy(rows)  # the code exists only in intake documents
        self.store.put("t3/identify.json", ap.canonical(identify_rows), "identify")
        self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: ap.internal_outcome(self.store, "identify", "t3/identify.json"))


class GateFactsTests(SourceFixture):
    def setUp(self):
        super().setUp()
        self.policy = owner_policy()

    def owner_row(self, members=None):
        path = IntakeTests.unknown(self, "Plain Mod.zip", members)
        ids = ap.identify_downloads(self.downloads, self.adapter, self.store, "s0")
        rows = ap.intake_downloads(ids, self.adapter, self.store, "s0", "2026-10-18", {}, owner_supplied=True)
        self.assertEqual(rows[0]["status"], "OWNER_SUPPLIED")
        return path, rows[0]

    def test_quarantine_gate_and_facts_run_once_without_an_identity_lookup(self):
        path, row = self.owner_row()
        calls = self.transport.call_count
        out = self.inspect(row)
        self.assertEqual(self.transport.call_count, calls)
        self.assertEqual(out["gate"]["verdict"], "PASS")
        self.assertEqual(out["gate"]["facts"]["route"], {"route": "manual", "quarantine": True, "acquisition_route": "owner_supplied"})
        self.assertEqual(out["archive_facts"]["sha256"], row["sha256"])
        self.assertNotIn("identity", out["gate"]["facts"])
        # a second pass is not a thing for this route
        self.stopped("AUTOPILOT_GATE_INVALID", lambda: ap.gate_pass(row, self.adapter, self.store, "s2", self.policy, 2, runner=runner()))

    def test_bytes_that_change_before_the_quarantine_copy_are_refused(self):
        path, row = self.owner_row()
        path.write_bytes(path.read_bytes() + b"changed after the SHA256 was recorded")
        self.stopped("ARCHIVE_CHANGED", lambda: self.inspect(row))

    def test_code_in_the_archive_is_excluded_with_its_reason(self):
        path, row = self.owner_row({"SKSE/Plugins/evil.dll": b"MZ", "textures/ok.dds": b"ok"})
        out = self.inspect(row)
        self.assertEqual(out["gate"]["verdict"], "EXCLUDE")
        self.assertIn("CODE_CONTENT", out["gate"]["reasons"])

    def test_a_policy_without_the_route_refuses_the_gate(self):
        path, row = self.owner_row()
        self.policy["acquisition"]["routes"] = ["github_digest", "nexus_present"]
        self.stopped("AUTOPILOT_GATE_INVALID", lambda: self.inspect(row))


def owner_fact(policy, number, *, masters=(), provides=(), shares=(), basis=True):
    """A candidate for PlanningFixture.plan_downloads: owner-supplied (or declared Nexus when basis is False); its gate binds the fixture's policy."""
    src = owner_source(number, category=ap.CATEGORY) if basis else capture(number)
    if not basis:
        src["intake"]["categories"] = [ap.CATEGORY]
        src["intake"]["family"] = f"nexus.{number}"
    arc = archive(number)
    for name in provides:
        add_plugin(arc, name)
    if masters:
        add_plugin(arc, f"User{number}.esp", masters=masters)
    arc["installed_paths"] = sorted(arc["installed_paths"] + list(shares))
    g = (owner_gate if basis else gate)(arc, src, policy)
    fact = {"id": src["intake"]["id"], "intake": src["intake"], "gate": g, "archive_facts": arc}
    if basis:
        fact["owner_source"] = src["owner_source"]
    return fact, src["nexus_requirements"]


class ResolutionTests(PlanningFixture):
    def setUp(self):
        super().setUp()
        self.policy["acquisition"]["routes"] = list(ROUTES)

    def run_plan(self, *pairs):
        facts = [f for f, _ in pairs]
        return self.plan_downloads(facts, {f["id"]: r for f, r in pairs})

    def test_a_masters_only_candidate_loses_a_conflict_to_a_declared_one(self):
        result = self.run_plan(owner_fact(self.policy, 1, shares=["textures/shared.dds"], basis=False), owner_fact(self.policy, 2, shares=["textures/shared.dds"]))
        self.assertEqual(result["plan"]["install_order"], ["nexus.1.10"])
        entries = result["resolution"]["ledger"]["entries"]
        self.assertEqual([(e["mod"][:6], e["reason"]) for e in entries], [("owner.", "RANKED_BELOW_DECLARED_DEPENDENCIES")])

    def test_equal_ranks_still_tie(self):
        a, b, c = (owner_fact(self.policy, 1, shares=["textures/shared.dds"]), owner_fact(self.policy, 2, shares=["textures/shared.dds"]),
                   owner_fact(self.policy, 3))
        result = self.run_plan(a, b, c)
        self.assertEqual([e["reason"] for e in result["resolution"]["ledger"]["entries"]], ["TIE_UNPINNED", "TIE_UNPINNED"])
        self.assertEqual(result["resolution"]["selected"], [c[0]["id"]])

    def test_an_owner_pin_breaks_a_tie_between_owner_candidates(self):
        probe = owner_fact(self.policy, 1)
        self.policy["owner_pins"] = {"autopilot.conflict." + probe[0]["id"]: "keep"}
        a, b = owner_fact(self.policy, 1, shares=["textures/shared.dds"]), owner_fact(self.policy, 2, shares=["textures/shared.dds"])
        result = self.run_plan(a, b)
        self.assertEqual(result["resolution"]["selected"], [a[0]["id"]])
        self.assertEqual([(e["mod"], e["reason"]) for e in result["resolution"]["ledger"]["entries"]], [(b[0]["id"], "CONFLICT_WITH_OWNER_PIN")])

    def test_a_pinned_masters_only_candidate_is_never_ranked_out(self):
        probe = owner_fact(self.policy, 2)
        self.policy["owner_pins"] = {"autopilot.conflict." + probe[0]["id"]: "keep"}
        declared, owner = owner_fact(self.policy, 1, shares=["textures/shared.dds"], basis=False), owner_fact(self.policy, 2, shares=["textures/shared.dds"])
        result = self.run_plan(declared, owner)
        self.assertEqual(result["resolution"]["selected"], [owner[0]["id"]])
        self.assertEqual([e["reason"] for e in result["resolution"]["ledger"]["entries"]], ["CONFLICT_WITH_OWNER_PIN"])

    def test_an_incomplete_requirement_list_excludes_while_an_absent_one_is_masters_only(self):
        facts, requirements = self.candidates(3)
        ids = [f["id"] for f in facts]
        requirements[ids[0]] = "incomplete"  # a page with another page behind it, or a truncated one
        requirements[ids[1]] = "unknown"  # no list in the capture at all
        result = self.plan_downloads(facts, requirements)
        self.assertEqual({e["mod"]: e["reason"] for e in result["resolution"]["ledger"]["entries"]}, {ids[0]: "DEPENDENCIES_UNKNOWN"})
        self.assertEqual(sorted(result["plan"]["install_order"]), sorted(ids[1:]))

    def test_a_present_master_selects_the_candidate_with_its_provider_first(self):
        provider = owner_fact(self.policy, 2, provides=("Provider.esp",))
        needs = owner_fact(self.policy, 1, masters=("Skyrim.esm", "Provider.esp"))
        result = self.run_plan(needs, provider)
        self.assertEqual(result["plan"]["install_order"], [provider[0]["id"], needs[0]["id"]])

    def test_a_missing_master_is_dependencies_unknown(self):
        needs = owner_fact(self.policy, 1, masters=("Skyrim.esm", "Provider.esp"))
        other = owner_fact(self.policy, 2)
        result = self.run_plan(needs, other)
        reasons = {e["mod"]: e["reason"] for e in result["resolution"]["ledger"]["entries"]}
        self.assertEqual(reasons, {needs[0]["id"]: "DEPENDENCIES_UNKNOWN"})
        self.assertEqual(result["plan"]["install_order"], [other[0]["id"]])


class OwnerRunTests(ProtectionFixture):
    """Real preselection retains owner-source evidence, never manual install authority."""
    observe = apt.OwnedSessionTests.observe
    driver_for = apt.OwnedSessionTests.driver_for

    def setUp(self):
        super().setUp()
        patch = mock.patch.object(pipeline.autonomy, "load_consent", return_value={"consent_sha256": "c" * 64})
        patch.start()
        self.addCleanup(patch.stop)
        self.policy["acquisition"]["routes"] = list(ROUTES)

    def session(self):
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        return ap.OwnedSession(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170", durable_close=True, reporting=True)

    def report(self):
        return json.loads((self.run / "report.json").read_bytes())

    def test_owner_archive_retains_source_evidence_without_install_authority(self):
        self.configure_baseline()
        self.add(1)
        unknown = IntakeTests.unknown(self, "Hand Picked Mod.zip", {"textures/hand.dds": b"hand"})
        digest = hashlib.sha256(unknown.read_bytes()).hexdigest()
        cid = "owner." + digest[:16]
        before = apt.tree(self.mo2), apt.tree(self.downloads)
        with self.session() as owned:
            driver = self.driver_for(owned)
            stopped = self.stopped("UNKNOWN", driver.run)
        self.assertEqual((stopped.terminal, stopped.exit_code), ("UNKNOWN", 3))
        catalogues = [r["path"] for r in owned.j.state["files"]
                      if r["stage"] == "synthesize" and r["path"].endswith("/catalogue.json")]
        catalogue = driver.document(catalogues[-1])
        self.assertEqual(sorted(c["id"] for c in catalogue["candidates"]), sorted(["nexus.1.10", cid]))
        item = next(c["source"] for c in catalogue["candidates"] if c["id"] == cid)
        self.assertEqual((item["community"], item["retrieval"], item["hash_trust"], item["sha256"]),
                         ("owner-supplied", {"route": "manual"}, "content-hash", digest))
        self.assertEqual(item["file_name"], unknown.name)
        proposal = driver.document(next(r["path"] for r in owned.j.state["files"]
            if r["stage"] == "selection" and r["path"].endswith("/proposal.json")))
        selection_request = driver.document(next(r["path"] for r in owned.j.state["files"]
            if r["stage"] == "selection" and r["path"].endswith("/request.json")))
        self.assertEqual(stopped.details, {"qualification_sha256": ap.qualification_digest(selection_request)})
        self.assertEqual((proposal["status"], proposal["authority"], proposal["selected"]), ("UNKNOWN", "NONE", []))
        self.assertIn("NO_FEASIBLE_SELECTION", proposal["reasons"])
        self.assertFalse({"selected-tools", "projection", "acquire", "ownership", "install"} &
                         {row["stage"] for row in owned.j.state["outcomes"]})
        self.assertFalse((self.run / ap.LEDGER_REL).exists())
        self.assertEqual(owned.j.state["counters"]["network_requests"], 4)  # identify x2 and the Nexus capture x2; nothing for the owner archive
        report = self.report()
        # The report retains S3 resolution evidence; only S4/S5 can grant execution authority.
        self.assertEqual(report["selected"], sorted(["nexus.1.10", cid]))
        self.assertEqual(report["excluded_archives"], [])
        gaps = " ".join(catalogue["catalogue"]["gaps"])
        for code in ("DEPENDENCIES_MASTERS_ONLY", "ROUTE_OWNER_SUPPLIED", "SOURCE_UNVERIFIED"):
            self.assertIn(code, gaps)
        self.assertEqual((apt.tree(self.mo2), apt.tree(self.downloads)), before)

    def test_without_the_route_the_same_archive_is_an_excluded_unidentified_archive(self):
        self.policy["acquisition"]["routes"] = ["github_digest", "nexus_present"]
        self.configure_baseline()
        self.add(1)
        IntakeTests.unknown(self, "Hand Picked Mod.zip", {"textures/hand.dds": b"hand"})
        with self.session() as owned:
            driver = self.driver_for(owned)
            result = driver.run()
        self.assertEqual(driver.document(result["plan"])["install_order"], ["nexus.1.10"])
        report = self.report()
        self.assertEqual([(r["file"], r["code"]) for r in report["excluded_archives"]], [("Hand Picked Mod.zip", "NOT_FOUND")])
        self.assertNotIn("ROUTE_OWNER_SUPPLIED", " ".join(report["gaps"]))

    def test_owner_preselection_never_authorizes_unsealed_trial_stages(self):
        self.add(1)
        unknown = IntakeTests.unknown(self, "Hand Picked Mod.zip", {"textures/hand.dds": b"hand"})
        ids = ap.identify_downloads(self.downloads, self.adapter, self.store, "s1")
        rows = ap.intake_downloads(ids, self.adapter, self.store, "s1", "2026-10-18", {}, owner_supplied=True)
        taken = [r for r in rows if r["status"] in ("IDENTIFIED", "OWNER_SUPPLIED")]
        facts = [self.inspect(r) | ({"owner_source": r["owner_source"]} if r["status"] == "OWNER_SUPPLIED" else {}) for r in taken]
        result = self.plan_downloads(facts, {r["intake"]["id"]: r["requirements"] for r in taken})
        plan = json.loads(self.store.read(result["plan_path"]))
        self.assertEqual(sorted(plan["install_order"]), sorted(f["id"] for f in facts))
        before = apt.tree(self.mo2), apt.tree(self.downloads)
        for routes in (ROUTES, ["github_digest", "nexus_present"]):
            policy = dict(self.policy, acquisition=dict(self.policy["acquisition"], routes=list(routes)))
            exc = self.stopped("PLAN_SEAL_REQUIRED", lambda: ap.TrialStages(
                self.store, result["plan_path"], "hardware.json", self.mo2, "Autopilot", policy,
                before_mutation=self.before, owner_active=self.active))
            self.assertEqual((exc.terminal, exc.exit_code), ("HARD_STOP", 1))
            self.assertEqual((apt.tree(self.mo2), apt.tree(self.downloads)), before)
        self.assertTrue(unknown.is_file())


class AcquirerRouteTests(unittest.TestCase):
    """_Acquirer.automated_route: an owner-supplied archive is only ever an existing exact local copy, and only while the policy lists the route."""
    ITEM = {"retrieval": {"route": "manual"}, "community": "owner-supplied", "hash_trust": "content-hash"}

    def acquirer(self, routes):
        args = types.SimpleNamespace(execute=False, max_mib=1, deadline_s=1, min_free_mib=0, automated_policy={"acquisition": {"routes": list(routes)}})
        return modops._Acquirer(Path(tempfile.gettempdir()) / "unused-cache", args, {})

    def refused(self, routes, item=None, **kwargs):
        with self.assertRaises(modops._AcqStop) as caught:
            self.acquirer(routes).automated_route(item or self.ITEM, **kwargs)
        self.assertEqual((caught.exception.state, caught.exception.code, caught.exception.status), ("BLOCKED", "ACQUIRE_ROUTE_NOT_ALLOWED", "NEEDS_HUMAN"))

    def test_the_listed_route_allows_an_existing_copy_and_nothing_else(self):
        self.assertIsNone(self.acquirer(ROUTES).automated_route(self.ITEM))
        self.refused(["github_digest", "nexus_present"])
        self.refused(ROUTES, fetching=True)
        self.refused(list(modops.toolkit_sibling("autonomy").ACQUISITION_ROUTES), fetching=True)

    def test_the_archive_must_carry_the_owner_identity(self):
        for name, edit in (("another community", {"community": "nexus"}), ("another trust", {"hash_trust": "publisher-digest"}),
                           ("another route", {"retrieval": {"route": "nexus"}}), ("no community", {"community": None})):
            with self.subTest(name):
                self.refused(ROUTES, dict(self.ITEM, **edit))

    def test_no_policy_means_no_check(self):
        args = types.SimpleNamespace(execute=False, max_mib=1, deadline_s=1, min_free_mib=0)
        self.assertIsNone(modops._Acquirer(Path(tempfile.gettempdir()) / "unused-cache", args, {}).automated_route(self.ITEM))


class VerifiedPlanRouteTests(unittest.TestCase):
    """A route allowlist and cached legacy context never replace a current seal."""

    def verify(self, routes, root):
        data, facts, *_ = synth([owner_source(1)], [archive(1)])
        doc = json.loads(data)
        by_id = {c["id"]: c for c in doc["candidates"]}
        req, hw = modops.plan_request(request()), modops.plan_hardware(hardware())
        digest = {"sha256": sha(raw(facts["sources"]))}
        bindings = {"sources": digest, "candidates": digest, "request": digest, "hardware": digest, "facts": digest}
        fresh = modops.plan_new_modlist(doc["catalogue"], by_id, req, hw, bindings)
        blob = modops.plan_json_bytes(fresh)
        args = types.SimpleNamespace(automated_plan_context=(doc["catalogue"], by_id, req, hw, bindings),
            candidates=str(root / "c.json"), request=str(root / "r.json"), hardware=str(root / "h.json"), facts=str(root / "f.json"),
            target_mo2=str(root / "target"), local=[str(root / "downloads")], cache=str(root / "cache"), manifest=str(root / "manifest.json"),
            write_report=mock.Mock(side_effect=AssertionError("unsealed report write")),
            automated_policy={"acquisition": {"routes": list(routes)}})
        try:
            return modops.verified_new_plan(args, json.loads(blob), {"bytes": len(blob), "sha256": sha(blob)}, None, "ACQUIRE", "acquired")
        finally:
            self.assertIsNone(args.write_report)

    def test_owner_route_and_cached_context_never_authorize_an_unsealed_plan(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            target, downloads = root / "target", root / "downloads"
            target.mkdir()
            downloads.mkdir()
            (downloads / "owner.zip").write_bytes(b"unchanged owner archive")
            before = apt.tree(root)
            for routes in (ROUTES, ["github_digest", "nexus_present"]):
                with self.subTest(routes=routes), self.assertRaises(modops.ModopsError) as caught:
                    self.verify(routes, root)
                self.assertEqual((caught.exception.code, caught.exception.status), ("PLAN_SEAL_REQUIRED", "FAIL"))
                self.assertEqual(apt.tree(root), before)


class OwnerHandoffIntegrationTests(unittest.TestCase):
    """Real prior journal/S4/S5/hand-off producers and fresh local consumers."""

    def setUp(self):
        self.real_selection = ap.selection_request
        self.f = apt.DriverTests()
        apt.DriverTests.archive_bytes = {}
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        f = self.f
        f.run = f.root / "autopilot" / "run-20261102T010203000Z-aaaaaaaa"
        f.run.mkdir(parents=True)
        f.policy["acquisition"]["routes"].append("owner_supplied")
        f.add(1)
        self.supply = modops.toolkit_sibling("autonomy_supply")
        self.prior_driver = f.build()
        handoff_writer = modops._Acquirer.handoff
        def handoff(acquirer, item, stop):
            item = copy.deepcopy(item)
            item["rights"]["install"] = "allowed"  # separate explicit synthetic grant, never a product default
            seal = ap.COMMAND_SEAL
            item["author"] = seal.tc._selected_read(seal.root / "request.json")["variants"][0]["source"]["author"]["id"]
            return handoff_writer(acquirer, item, stop)
        with mock.patch.object(modops._Acquirer, "from_local", side_effect=modops._AcqStop(
                "ENTITLEMENT_REQUIRED", "ACQUIRE_NEXUS_MANUAL", "synthetic manual stop", "NEEDS_HUMAN")), \
                mock.patch.object(modops._Acquirer, "handoff", handoff), self.assertRaises(ap.Stop) as caught:
            self.prior_driver.run()
        self.assertEqual((caught.exception.code, caught.exception.exit_code), ("NEEDS_OWNER_ACTION", 3))
        self.oldrun = f.run
        index_path = f.run / self.supply.EVIDENCE_INDEX_REL
        self.index = self.supply.read_acquisition_evidence_index(f.run, sha(index_path.read_bytes()))
        self.prior = {"last_run_id": f.run.name, "last_trial_id": "Synthetic", "last_terminal": "NEEDS_OWNER_ACTION",
                      "ledger": {"run_id": f.run.name, "series": self.index["series"], "sha256": self.index["ledger"]["sha256"],
                                 "index_sha256": sha(index_path.read_bytes())},
                      "handoff_sha256": self.index["handoffs"][0]["sha256"], "evidence_sha256": None}
        self.selection = {"transfer": {"predecessor": self.prior, "downloads": str(f.downloads), "target": str(f.mo2), "trial_id": "Fresh"},
                          "handoff": self.index["handoffs"][0]}
        self.expected = ap.sealed_external_expectation(f.run.parent, self.selection, self.prior_driver.policy)
        self.old_tree = apt.tree(self.oldrun)
        self.source = f.downloads / self.expected["handoff"]["archive_name"]
        self.source_bytes = self.source.read_bytes()

    def prepare_current(self):
        f = self.f
        f.run = self.oldrun.parent / "run-20261102T010204000Z-bbbbbbbb"
        f.run.mkdir()
        f.inputs["trial"] = "Fresh"
        spent = dict.fromkeys(self.supply.LEDGER_COUNTERS, 0)
        transfer = {"schema": "modops.autopilot-transfer.v2", "target": str(f.mo2), "downloads": str(f.downloads),
                    "run_id": f.run.name, "trial_id": "Fresh", "series_run_id": self.oldrun.name,
                    "started_utc": "2026-11-02T01:02:04.0000000Z", "spent": spent, "predecessor": self.prior}
        (self.oldrun.parent / "transfer.json").write_bytes(ap.canonical(transfer))
        self.selection = ap.owner_handoff_gate(f.run, f.downloads, f.mo2, "Fresh", spent, self.prior["handoff_sha256"],
            ledger=self.oldrun / ap.LEDGER_REL, ledger_sha256=self.prior["ledger"]["sha256"], ledger_series=self.prior["ledger"]["series"])
        self.current = f.build()
        self.current.a.owner_handoff = self.selection
        original_create, upstream = f.seal_fixture.create, ap.selection_request
        def create(paths, **kwargs):
            import test_modops_selection as selection
            req = original_create(paths, **kwargs)
            if kwargs.get("request_only"):
                variant = req["variants"][0]
                variant["source"] = copy.deepcopy(self.expected["source"])
                variant["rights"]["source_sha256"] = selection.catalog.digest(variant["source"])
                variant["rights"]["evidence"] = variant["source"]["rights"]["evidence"][0]
                selection.rebind_cost(variant, req)
            return req
        def selected(a):
            import test_modops_selection as selection
            from test_modops_plan_seal import H
            upstream(a)
            req = self.real_selection(a)
            tc = ap.toolchain_module()
            rows = [{"requirement_id": v["sha256"][:12] + "-" + op, "selected_variant_sha256": v["sha256"],
                     "source_candidate_sha256": selection.catalog.digest(v["source"]), "operation": op, "tool_ids": [],
                     "none_evidence_sha256": H} for v in req["variants"] for op in v["operations"]]
            mapping = {"schema": "modops.selected-requirements.v1", "manifest_sha256": sha(Path(tc.SELECTED_PATH).read_bytes()),
                       "requirements": rows}
            path = f.root / "current-requirements.json"
            path.write_bytes(tc._canonical(mapping))
            f.seal_fixture.patch(tc, "REQUIREMENTS_PATH", new=str(path))
            f.seal_fixture.patch(tc, "REQUIREMENTS_SHA256", new=sha(path.read_bytes()))
            return req
        for patch in (mock.patch.object(f.seal_fixture, "create", side_effect=create),
                      mock.patch.object(ap, "selection_request", side_effect=selected)):
            patch.start()
            self.addCleanup(patch.stop)
        return self.current

    def exercise(self):
        current = self.prepare_current()
        with mock.patch.object(modops, "acquire_local_index", side_effect=AssertionError("local search forbidden")), \
                mock.patch.object(modops._Acquirer, "from_local", side_effect=AssertionError("downloads fallback forbidden")), \
                mock.patch.object(modops._Acquirer, "nexus", side_effect=AssertionError("network forbidden")), \
                mock.patch.object(modops._Acquirer, "https", side_effect=AssertionError("page request forbidden")):
            result = current.run()
        self.assertEqual(result["terminal"], "TRIAL_INSTALLED_AUDITED")
        a = current.a
        plan = json.loads(a.read(result["plan"]))
        row = plan["acquisition"][0]
        self.assertEqual(row["retrieval"], {"route": "owner_supplied"})
        self.assertEqual((row["id"], row["file_id"], row["release"], row["community"], row["size_bytes"]),
                         ("owner." + self.expected["sha256"][:16], self.expected["handoff"]["file_id"],
                          self.expected["source"]["release"]["id"], self.expected["source"]["source"]["community"], len(self.source_bytes)))
        manifest = json.loads(a.read(result["manifest"]))
        self.assertEqual((manifest["status"], manifest["items"][0]["name"], manifest["items"][0]["version"]),
                         ("COMPLETE", self.expected["handoff"]["mod_name"], self.expected["handoff"]["file_version"]))
        self.assertEqual((a.root / "cache" / manifest["items"][0]["path"]).read_bytes(), self.source_bytes)
        self.assertEqual(self.source.read_bytes(), self.source_bytes)
        self.assertEqual(apt.tree(self.oldrun), self.old_tree)
        self.assertEqual(current.a.owner_source["owner_source"]["current"], {"run_id": a.root.name, "trial_id": "Fresh"})
        return result

    def test_owner_supplied_projection_acquires_only_the_sealed_quarantine_copy(self):
        self.exercise()

    def test_owner_handoff_retry_uses_carried_producer_and_refuses_newer_ledger(self):
        failed = self.oldrun.parent / "run-20261102T010203500Z-cccccccc"
        failed.mkdir()
        self.prior["last_run_id"] = failed.name
        self.prior["last_trial_id"] = "Failed owner member"
        current = self.prepare_current()
        selection = current.a.owner_handoff
        expectation = ap.sealed_external_expectation(self.oldrun.parent, selection, self.prior_driver.policy)
        self.assertEqual(expectation["previous"], {"run_id": self.oldrun.name, "trial_id": "Synthetic"})
        spent = selection["transfer"]["spent"]
        ledger = self.oldrun / ap.LEDGER_REL
        def select():
            return ap.owner_handoff_gate(current.a.root, self.f.downloads, self.f.mo2, "Fresh", spent,
                self.prior["handoff_sha256"], ledger=ledger, ledger_sha256=self.prior["ledger"]["sha256"],
                ledger_series=self.prior["ledger"]["series"])
        self.assertEqual(select()["handoff"], self.index["handoffs"][0])
        conflict = failed / ap.LEDGER_REL
        conflict.parent.mkdir(parents=True)
        conflict.write_bytes(b"{}")
        with self.assertRaises(ap.Stop) as caught:
            select()
        self.assertEqual(caught.exception.code, "AUTOPILOT_OWNER_HANDOFF_INVALID")
        conflict.unlink()
        with mock.patch.object(modops, "acquire_local_index", side_effect=AssertionError("local search forbidden")), \
                mock.patch.object(modops._Acquirer, "from_local", side_effect=AssertionError("downloads fallback forbidden")), \
                mock.patch.object(modops._Acquirer, "nexus", side_effect=AssertionError("network forbidden")), \
                mock.patch.object(modops._Acquirer, "https", side_effect=AssertionError("page request forbidden")):
            result = current.run()
        self.assertEqual(result["terminal"], "TRIAL_INSTALLED_AUDITED")
        self.assertEqual(current.a.owner_source["owner_source"]["previous"], expectation["previous"])
        self.assertEqual(apt.tree(self.oldrun), self.old_tree)

    def test_carried_owner_handoff_refuses_producer_trial_before_any_write(self):
        failed = self.oldrun.parent / "run-20261102T010203500Z-cccccccc"
        failed.mkdir()
        self.prior["last_run_id"] = failed.name
        self.prior["last_trial_id"] = "Failed owner member"
        fresh = self.oldrun.parent / "run-20261102T010204000Z-bbbbbbbb"
        spent = dict.fromkeys(self.supply.LEDGER_COUNTERS, 0)
        transfer = {"schema": "modops.autopilot-transfer.v2", "target": str(self.f.mo2),
                    "downloads": str(self.f.downloads), "run_id": fresh.name, "trial_id": "Synthetic",
                    "series_run_id": self.oldrun.name, "started_utc": "2026-11-02T01:02:04.0000000Z",
                    "spent": spent, "predecessor": self.prior}
        (self.oldrun.parent / "transfer.json").write_bytes(ap.canonical(transfer))
        before = apt.tree(self.f.root)
        with self.assertRaises(ap.Stop) as caught:
            ap.owner_handoff_gate(fresh, self.f.downloads, self.f.mo2, "Synthetic", spent,
                self.prior["handoff_sha256"], ledger=self.oldrun / ap.LEDGER_REL,
                ledger_sha256=self.prior["ledger"]["sha256"], ledger_series=self.prior["ledger"]["series"])
        self.assertEqual(caught.exception.code, "AUTOPILOT_OWNER_HANDOFF_INVALID")
        ledger = self.oldrun / ap.LEDGER_REL
        with mock.patch.object(ap, "series_ledger_gate", return_value=ledger), \
                mock.patch.object(ap, "OwnedSession") as owned:
            result = ap.run_downloads(fresh, self.f.downloads, self.f.mo2, "Synthetic", "1.6.1170",
                report=self.f.root / "never-written.summary.json", series_spent=spent, series_ledger=ledger,
                series_ledger_sha256=self.prior["ledger"]["sha256"], series_ledger_series=self.prior["ledger"]["series"],
                owner_handoff_sha256=self.prior["handoff_sha256"])
        self.assertEqual(result["code"], "AUTOPILOT_OWNER_HANDOFF_INVALID")
        owned.assert_not_called()
        self.assertFalse(fresh.exists())
        self.assertEqual(apt.tree(self.f.root), before)

    def test_carried_owner_handoff_refuses_missing_or_corrupt_producer_journal_before_write(self):
        failed = self.oldrun.parent / "run-20261102T010203500Z-cccccccc"
        failed.mkdir()
        self.prior["last_run_id"] = failed.name
        self.prior["last_trial_id"] = "Failed owner member"
        fresh = self.oldrun.parent / "run-20261102T010204000Z-bbbbbbbb"
        spent = dict.fromkeys(self.supply.LEDGER_COUNTERS, 0)
        ledger = self.oldrun / ap.LEDGER_REL
        transfer = {"schema": "modops.autopilot-transfer.v2", "target": str(self.f.mo2),
                    "downloads": str(self.f.downloads), "run_id": fresh.name, "trial_id": "Fresh",
                    "series_run_id": self.oldrun.name, "started_utc": "2026-11-02T01:02:04.0000000Z",
                    "spent": spent, "predecessor": self.prior}
        (self.oldrun.parent / "transfer.json").write_bytes(ap.canonical(transfer))
        journal = self.oldrun / "run.json"
        original = journal.read_bytes()
        before_original = apt.tree(self.f.root)
        self.assertEqual(ap.owner_handoff_gate(fresh, self.f.downloads, self.f.mo2, "Fresh", spent,
            self.prior["handoff_sha256"], ledger=ledger, ledger_sha256=self.prior["ledger"]["sha256"],
            ledger_series=self.prior["ledger"]["series"])["handoff"], self.index["handoffs"][0])
        for damage in ("missing", "corrupt"):
            with self.subTest(damage=damage):
                try:
                    if damage == "missing":
                        journal.unlink()
                    else:
                        journal.write_bytes(b"{not valid json")
                    before = apt.tree(self.f.root)
                    with self.assertRaises(ap.Stop) as caught:
                        ap.owner_handoff_gate(fresh, self.f.downloads, self.f.mo2, "Fresh", spent,
                            self.prior["handoff_sha256"], ledger=ledger, ledger_sha256=self.prior["ledger"]["sha256"],
                            ledger_series=self.prior["ledger"]["series"])
                    self.assertEqual(caught.exception.code, "AUTOPILOT_OWNER_HANDOFF_INVALID")
                    with mock.patch.object(ap, "series_ledger_gate", return_value=ledger), \
                            mock.patch.object(ap, "OwnedSession") as owned:
                        result = ap.run_downloads(fresh, self.f.downloads, self.f.mo2, "Fresh", "1.6.1170",
                            report=self.f.root / "never-written.summary.json", series_spent=spent, series_ledger=ledger,
                            series_ledger_sha256=self.prior["ledger"]["sha256"], series_ledger_series=self.prior["ledger"]["series"],
                            owner_handoff_sha256=self.prior["handoff_sha256"])
                    self.assertEqual(result["code"], "AUTOPILOT_OWNER_HANDOFF_INVALID")
                    owned.assert_not_called()
                    self.assertFalse(fresh.exists())
                    self.assertEqual(apt.tree(self.f.root), before)
                finally:
                    journal.write_bytes(original)
                self.assertEqual(apt.tree(self.f.root), before_original)

    def test_owner_handoff_binding_refuses_foreign_inputs_before_copy(self):
        current = self.prepare_current()
        f = self.f
        spent = dict.fromkeys(self.supply.LEDGER_COUNTERS, 0)
        before = apt.tree(f.root)
        for downloads, target, trial in ((f.root, f.mo2, "Fresh"), (f.downloads, f.root, "Fresh"),
                                         (f.downloads, f.mo2, "Synthetic")):
            with self.subTest(downloads=downloads, target=target, trial=trial), self.assertRaises(ap.Stop) as caught:
                ap.owner_handoff_gate(current.a.root, downloads, target, trial, spent, self.prior["handoff_sha256"],
                    ledger=self.oldrun / ap.LEDGER_REL, ledger_sha256=self.prior["ledger"]["sha256"],
                    ledger_series=self.prior["ledger"]["series"])
            self.assertEqual(caught.exception.code, "AUTOPILOT_OWNER_HANDOFF_INVALID")
            self.assertEqual(apt.tree(f.root), before)

    def test_owner_supplied_route_never_requests_a_page_or_download_host(self):
        current = self.prepare_current()
        original = modops._Acquirer.from_owner_source
        def missing(acquirer, item):
            path = current.a.root / current.a.owner_source["owner_source"]["quarantine"]["path"]
            path.unlink()
            return original(acquirer, item)
        with mock.patch.object(modops._Acquirer, "from_owner_source", missing), \
                mock.patch.object(modops._Acquirer, "from_local", side_effect=AssertionError("local fallback")) as local, \
                mock.patch.object(modops._Acquirer, "cached", side_effect=AssertionError("cache fallback")) as cache, \
                mock.patch.object(modops._Acquirer, "nexus", side_effect=AssertionError("network fallback")) as network, self.assertRaises(ap.Stop):
            current.run()
        self.assertFalse(list((current.a.root / "cache").glob("archives/*/*")))
        self.assertEqual(self.source.read_bytes(), self.source_bytes)
        local.assert_not_called()
        cache.assert_not_called()
        network.assert_not_called()

    def test_missing_sealed_external_expectation_remains_owner_action(self):
        qref = self.expected["expectation"]["quarantine"]
        path = self.oldrun / qref["path"]
        original = path.read_bytes()
        # The disposable payload is not the immutable anchor (controller Q1).
        qdoc = json.loads(original)
        (self.oldrun / qdoc["archive"]).unlink()
        self.assertEqual(ap.sealed_external_expectation(self.oldrun.parent, self.selection, self.prior_driver.policy), self.expected)
        for key, value in (("size", qdoc["size"] + 1), ("sha256", "0" * 64)):
            changed = dict(qdoc, **{key: value})
            path.write_bytes(ap.canonical(changed))
            with self.subTest(field=key), self.assertRaises(ap.Stop) as caught:
                ap.sealed_external_expectation(self.oldrun.parent, self.selection, self.prior_driver.policy)
            self.assertEqual((caught.exception.code, caught.exception.terminal, caught.exception.exit_code),
                             ("EXTERNAL_EXPECTATION_MISSING", "NEEDS_OWNER_ACTION", 3))
            path.write_bytes(original)
        path.unlink()
        with self.assertRaises(ap.Stop) as caught:
            ap.sealed_external_expectation(self.oldrun.parent, self.selection, self.prior_driver.policy)
        self.assertEqual(caught.exception.code, "EXTERNAL_EXPECTATION_MISSING")

    def test_digest_valid_quarantine_record_mismatches_independent_expectation(self):
        for field in ("size", "sha256"):
            with self.subTest(field=field):
                nested = OwnerHandoffIntegrationTests("test_owner_supplied_projection_acquires_only_the_sealed_quarantine_copy")
                publish = ap.Artifacts.json
                outcome = ap.internal_outcome
                changed = {}
                def publish_mismatch(a, rel, value, stage):
                    if stage == "quarantine" and rel.endswith("/quarantine.json"):
                        value = copy.deepcopy(value)
                        if field == "size":
                            value["size"] += 1
                        else:
                            original = a.root / value["archive"]
                            value["sha256"] = "0" * 64
                            value["archive"] = "q/" + value["sha256"] + "/" + original.name
                            value["marker"] = "q/" + value["sha256"] + "/" + nested.supply.MARKER
                            a.put(value["marker"], b"modops autopilot quarantine\n", "quarantine")
                            (a.root / value["archive"]).write_bytes(original.read_bytes())
                        changed.update(value)
                    return publish(a, rel, value, stage)
                def validate_synthetic_record(a, stage, rel, *args, **kwargs):
                    if stage == "quarantine":
                        measured = {k: changed[k] for k in ("sha256", "md5", "size")}
                        with mock.patch.object(ap, "hash_download", return_value=measured):
                            return outcome(a, stage, rel, *args, **kwargs)
                    return outcome(a, stage, rel, *args, **kwargs)
                try:
                    with mock.patch.object(ap.Artifacts, "json", publish_mismatch), \
                            mock.patch.object(ap, "internal_outcome", validate_synthetic_record), \
                            self.assertRaises(ap.Stop) as caught:
                        nested.setUp()
                    self.assertEqual((caught.exception.code, caught.exception.terminal, caught.exception.exit_code),
                                     ("EXTERNAL_EXPECTATION_MISSING", "NEEDS_OWNER_ACTION", 3))
                    journal = json.loads((nested.oldrun / "run.json").read_bytes())
                    row = next(r for r in journal["outcomes"] if r["stage"] == "quarantine" and r["terminal"] is None)
                    listing = next(r for r in journal["files"] if r["path"] == row["evidence"])
                    record = (nested.oldrun / row["evidence"]).read_bytes()
                    self.assertEqual(sha(record), listing["sha256"])
                    self.assertEqual(ap._quarantine_document(nested.prior_driver.a, json.loads(record)), changed)
                finally:
                    nested.doCleanups()

    def test_owner_supplied_s5_seal_binds_the_same_quarantine_bytes_and_fresh_ids(self):
        current = self.prepare_current()
        tc = ap.toolchain_module()
        original = tc.seal_selected_plan
        def drift(*args, **kwargs):
            path = current.a.root / current.a.owner_source["owner_source"]["quarantine"]["path"]
            path.write_bytes(b"x" * len(self.source_bytes))
            return original(*args, **kwargs)
        with mock.patch.object(tc, "seal_selected_plan", side_effect=drift), self.assertRaises(ap.Stop):
            current.run()
        self.assertFalse(list(current.a.root.glob("selected-*/plan-seal.json")))
        self.assertEqual(apt.tree(self.oldrun), self.old_tree)

    def test_owner_supplied_source_changed_after_seal_invalidates_current_only(self):
        current = self.prepare_current()
        tc = ap.toolchain_module()
        original = tc.seal_selected_plan
        rejected = []
        def drift(api, root, *, before_mutation):
            sealed = original(api, root, before_mutation=before_mutation)
            path = current.a.root / current.a.owner_source["owner_source"]["quarantine"]["path"]
            path.write_bytes(b"x" * len(self.source_bytes))
            with self.assertRaises(tc.ToolchainError) as caught:
                tc.verify_selected_plan(api, root, bindings=sealed["bindings"], before_mutation=before_mutation)
            self.assertEqual(caught.exception.code, "SELECTED_OWNER_SOURCE_INVALID")
            invalidated = json.loads((Path(root) / "invalidation.json").read_bytes())
            self.assertEqual((invalidated["status"], invalidated["sealed_sha256"]),
                             ("HARD_STOP", tc._selected_digest(sealed)))
            rejected.append(True)
            raise caught.exception
        with mock.patch.object(tc, "seal_selected_plan", side_effect=drift), self.assertRaises(ap.Stop):
            current.run()
        self.assertEqual(rejected, [True])
        self.assertEqual(apt.tree(self.oldrun), self.old_tree)
        self.assertEqual(self.source.read_bytes(), self.source_bytes)

    def test_owner_activity_after_source_verification_writes_no_seal_intent(self):
        current = self.prepare_current()
        tc = ap.toolchain_module()
        seal, verify = tc.seal_selected_plan, tc.verify_selected_owner_sources
        state = {"active": False}
        def verified(api, root, request, proposal, owner, cache=None):
            result = verify(api, root, request, proposal, owner, cache)
            state.update(active=True, root=Path(root), before=apt.tree(Path(root)))
            return result
        def guarded(api, root, *, before_mutation):
            def gate():
                if state["active"]:
                    raise api.ModopsError("OWNER_ACTIVE", "synthetic activity after the quarantine hash pass", "DEFER")
                return before_mutation()
            return seal(api, root, before_mutation=gate)
        with mock.patch.object(tc, "verify_selected_owner_sources", side_effect=verified), \
                mock.patch.object(tc, "seal_selected_plan", side_effect=guarded), self.assertRaises(ap.Stop):
            current.run()
        self.assertTrue(state["active"])
        self.assertEqual(apt.tree(state["root"]), state["before"])
        self.assertEqual(apt.tree(self.oldrun), self.old_tree)
        self.assertEqual(self.source.read_bytes(), self.source_bytes)

    def test_owner_supplied_source_is_eligible_only_after_exact_handoff_size_hash_rights_and_scan(self):
        result = self.exercise()
        catalog = self.supply._catalog()
        source = copy.deepcopy(self.current.a.owner_source)
        self.assertTrue(catalog.assess(source)["eligible"])
        for field in ("schema", "file", "scan", "rights", "owner_source"):
            changed = copy.deepcopy(source)
            if field == "schema":
                changed[field] = catalog.SCHEMA
            elif field == "file":
                changed[field]["size_bytes"] += 1
            elif field == "scan":
                changed[field]["evidence_sha256"] = "0" * 64
            elif field == "rights":
                changed[field]["acquire"] = "unknown"
            else:
                changed[field]["rights"]["install"] = "unknown"
            with self.subTest(field=field):
                try:
                    self.assertFalse(catalog.assess(changed)["eligible"])
                except catalog.CatalogError:
                    pass


if __name__ == "__main__":
    unittest.main()
