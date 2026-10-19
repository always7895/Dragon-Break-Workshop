"""S3-1a synthesizer contracts; all captures, gates and archives are synthetic."""
import ast
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from mo2fixture import modops
from test_modops_autonomy_synth import POLICY, ROOT, fomod, group, hkx, nif, plugin, s, sha
from test_modops_zhtw import packed_bsa
from test_modops_autonomy_supply import runner

syn = modops.toolkit_sibling("autonomy_synth")


def raw(v):
    return syn.canonical(v)


def request(runtime="1.6.1170"):
    return {"schema": "modops.new-modlist-request.v1", "game_runtime": runtime,
            "target_resolution": {"width": 1920, "height": 1080}, "required_categories": ["textures"],
            "optional_categories": [], "optional_dependencies": [], "pins": [], "exclude": [],
            "budgets": dict(zip(syn.BUDGETS, (1024, 1024, 1024, 254, 4096))), "search_limit": 100}


def archive(mid=1):
    return {"schema": "modops.autonomy-archive-facts.v1", "sha256": sha(str(mid).encode()), "size": 100,
            "facts_code_sha256": sha(Path(s.__file__).read_bytes()), "seven_zip_version": "not-used",
            "inspection": {"verdict": "PASS", "reasons": [], "members": 1, "extensions": {"dds": 1}, "bsa": [], "sample": []},
            "unpacked_bytes": 1, "dds_bytes": 1, "non_dds_bytes": 0, "plugins": [], "bsa": [],
            "nif": dict(checked=0, se_format=0, le_format=0, other=0),
            "hkx": dict(checked=0, se_format=0, le_format=0, other=0),
            "generator_inputs": [], "exterior": False, "installed_paths": [f"textures/{mid}.dds"],
            "lod_grass_unmodelled": False, "fomod": {"present": False, "required_only": False, "answers": []}, "reasons": []}


def plugin_fact(name="A.esp", masters=(), hedr="0x3FD9999A", form=44, light=False, groups=()):
    return {"name": name, "masters": list(masters), "esm": False, "light": light, "hedr_version": hedr,
            "form_version": form, "top_groups": list(groups)}


def add_plugin(a, name="A.esp", **kw):
    a["plugins"].append(plugin_fact(name, **kw))
    a["installed_paths"].append(name.lower())


def capture(mid=1, fid=None, github=False):
    fid = fid or mid * 10
    if github:
        cid = f"github.{mid}.{fid}"
        src = {"community": "github", "page_url": f"https://github.com/Example/Mod{mid}/releases/tag/1.0",
               "retrieval": {"route": "github-release", "repo": f"Example/Mod{mid}", "tag": "1.0"}}
    else:
        cid = f"nexus.{mid}.{fid}"
        src = {"community": "nexus", "page_url": f"https://www.nexusmods.com/skyrimspecialedition/mods/{mid}",
               "retrieval": {"route": "nexus", "game": "skyrimspecialedition", "mod_id": mid, "file_id": fid}}
    src.update(release="1.0", file_id=str(fid), file_name=f"mod-{mid}-{fid}.zip", hash_trust="unverified",
               sha256=archive(mid)["sha256"] if github else "unknown")
    return {"schema": syn.SOURCE_SCHEMA, "intake": {"id": cid, "name": f"Mod {mid} file {fid}", "version": "1.0",
            "family": f"family.{mid}", "categories": ["textures"], "source": src,
            "rights": dict.fromkeys(("acquire", "modify", "translate", "redistribute"), "unknown")},
            "nexus_requirements": "unknown" if github else {"mod_id": mid, "required_mod_ids": [], "external": False},
            "github_license": None}


def gate(a, source, policy):
    rt = source["intake"]["source"]["retrieval"]
    route = {"route": rt["route"], "quarantine": True}
    if rt["route"] == "nexus":
        route["acquisition_route"] = "nexus_present"
    return {"verdict": "PASS", "stage": "inspection", "reasons": [], "review_kind": "automated-policy",
            "policy_sha256": sha(syn.bound(policy)[0]), "facts": {
                "rights": {"acquire": "ALLOW", "install_personal": "ALLOW", "modify_translate_private": "UNKNOWN",
                           "redistribute": "EXCLUDE", "evidence": ["NEVER_REDISTRIBUTE"], "notes": []},
                "route": route,
                "sha256": a["sha256"], "md5": "a" * 32, "size": a["size"],
                "identity": {"status": "IDENTIFIED", "mod_id": rt["mod_id"], "file_id": rt["file_id"]} if rt["route"] == "nexus" else None,
                "scan": {"status": "CLEAN", "signature_before": "1.2.3", "signature_after": "1.2.3", "threats": []}}}


class SynthesisTests(unittest.TestCase):
    def setUp(self):
        self.policy = copy.deepcopy(POLICY)
        self.req = request()
        self.sources = [capture()]
        self.archives = [archive()]
        self.gates = []

    def inputs(self):
        sources, candidates = {}, []
        for index, (src, arc) in enumerate(zip(self.sources, self.archives)):
            blob = raw(src)
            digest = sha(blob)
            sources[digest] = blob
            candidates.append({"id": src["intake"]["id"], "source_ref": digest, "intake": copy.deepcopy(src["intake"]),
                               "gate": copy.deepcopy(self.gates[index]) if self.gates else gate(arc, src, self.policy),
                               "archive_facts": copy.deepcopy(arc)})
        bundle = {"schema": syn.FACTS_SCHEMA, "captured_on": "2026-10-07", "policy_sha256": sha(syn.bound(self.policy)[0]),
                  "request_sha256": sha(syn.bound(self.req)[0]), "sources": [{"file": f"capture-{i}.json", "sha256": d} for i, d in enumerate(sources)],
                  "candidates": candidates}
        return bundle, sources

    def run_synth(self):
        f, sources = self.inputs()
        return json.loads(syn.synthesize(raw(f), sources, self.policy, self.req))

    def row(self):
        result = self.run_synth()
        self.assertEqual(result["catalogue"]["excluded"], [])
        return result["candidates"][0]

    def has_evidence(self, exact):
        result = self.run_synth()
        self.assertIn(self.sources[0]["intake"]["id"] + ": " + exact, result["catalogue"]["evidence"])

    def refused(self, fn, code="AUTOMATED_INPUT_INVALID"):
        with self.assertRaises(syn.SynthError) as caught:
            fn()
        self.assertEqual(caught.exception.code, code)

    def test_known_row_every_field_and_exact_evidence(self):
        r = self.row()
        f, sources = self.inputs()
        cat = self.run_synth()["catalogue"]
        for k in ("id", "name", "version", "family", "categories"):
            self.assertEqual(r[k], self.sources[0]["intake"][k])
        self.assertEqual(r["source"]["sha256"], self.archives[0]["sha256"])
        self.assertEqual(r["source"]["hash_trust"], "nexus-identity")
        self.assertEqual(r["rights"], {"acquire": "allowed", "modify": "unknown", "translate": "unknown", "redistribute": "restricted",
                         "evidence": ["S2 route: nexus_present", "S2 never grants modification/translation; NEVER_REDISTRIBUTE"]})
        self.assertEqual(r["cost"], "free")
        self.assertEqual(r["skse"], {"plugins": False, "status": "not-applicable", "evidence": ["S2 inspection: no .dll"]})
        self.assertEqual(r["install"], {"fomod": "none", "choose": []})
        self.assertEqual(r["dependencies"], [])
        self.assertEqual(r["conflicts"], [])
        self.assertEqual(r["generators"], [])
        self.assertEqual(r["localization"], {"zh_tw": "unknown"})
        self.assertEqual(r["runtime"], {"status": "automated-header-checked", "supports": [self.req["game_runtime"]],
                                       "evidence": [syn.RUNTIME_EVIDENCE]})
        self.assertEqual(r["resources"], {"basis": "automated-content-bytes", "disk_mib": 1, "vram_mib": 1, "ram_mib": 0,
            "full_plugins": 0, "light_plugins": 0, "evidence": [syn.RESOURCE_EVIDENCE,
            "MiB=1048576 bytes, rounded up; disk=installed files (each BSA once); VRAM=uncompressed DDS; RAM=uncompressed non-DDS; plugins=Data-root headers"]})
        self.assertEqual(r["ranking"], {"kind": "automated-policy", **dict.fromkeys(syn.UNASSESSED, "UNASSESSED_AUTOMATED"),
            "compatibility_recorded": False, "recorded_conflicts": 0, "zh_tw_evidence": "none", "evidence": [syn.CONFLICT_EVIDENCE]})
        digest = f["candidates"][0]["source_ref"]
        for exact in ("S2 route: nexus_present", "archive_facts.fomod.present=false: no ModuleConfig",
                      "author declared no requirements on the Nexus page at capture " + digest + "; plugin masters base-game only",
                      syn.CONFLICT_EVIDENCE, "archive_facts.generator_inputs=[]; exterior=false; hkx.checked=0"):
            self.has_evidence(exact)
        self.assertEqual(cat["generated_on"], "2026-10-07")
        self.assertEqual(cat["id"], "automated." + sha(raw(f))[:12])
        self.assertEqual(cat["synthesizer_sha256"], sha(Path(syn.__file__).read_bytes()))
        self.assertIn("DEPENDENCIES_AUTHOR_DECLARED", cat["gaps"])
        self.assertIn("RESOURCES_CONTENT_BYTES", cat["gaps"])
        self.assertNotIn("LOD_GRASS_UNMODELLED", cat["gaps"])
        self.assertEqual(syn.validate_automated(syn.synthesize(raw(f), sources, self.policy, self.req), raw(f), sources, self.policy, self.req), self.run_synth())

    def test_canonical_stability_exact_pairs_and_self_contained_loading(self):
        f, sources = self.inputs()
        args = (raw(f), sources, self.policy, self.req)
        first = syn.synthesize(*args)
        original = copy.deepcopy(args)
        self.assertEqual(first, syn.synthesize(*args))
        self.assertEqual(args, original)
        self.assertEqual(first, raw(json.loads(first)))
        self.assertTrue(first.endswith(b"\n"))
        # Exact file encodings, not only canonical values, are bound.
        p, r = raw(self.policy), raw(self.req)
        f["policy_sha256"], f["request_sha256"] = sha(p), sha(r)
        f["candidates"][0]["gate"]["policy_sha256"] = sha(p)
        out = syn.synthesize(raw(f), sources, (p, self.policy), (r, self.req))
        self.assertEqual(json.loads(out)["catalogue"]["policy_sha256"], sha(p))
        self.assertEqual(out, syn.synthesize(raw(f), sources, p, r))
        self.refused(lambda: syn.synthesize(raw(f), sources, (p, {}), (r, self.req)))
        tree = ast.parse(Path(syn.__file__).read_text(encoding="utf-8"))
        imports = {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        imports |= {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        self.assertLessEqual(imports, {"__future__", "datetime", "hashlib", "json", "math", "pathlib", "re", "urllib"})
        self.assertNotIn("_modops_api", {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)})
        spec = importlib.util.spec_from_file_location("standalone_synth", syn.__file__)
        standalone = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(standalone)
        self.assertEqual(first, standalone.synthesize(*args))
        self.assertTrue((ROOT / "tools/Launcher/Build-Launcher.ps1").read_bytes().startswith(b"\xef\xbb\xbf"))

    def test_rights_restrictions_and_github_digest(self):
        self.sources = [capture(github=True)]
        r = self.row()
        self.assertEqual(r["source"]["hash_trust"], "publisher-digest")
        self.assertEqual(r["dependencies"], "unknown")
        self.has_evidence("GitHub structured requirements unavailable; dependencies unknown")
        self.has_evidence("S2 route: github_digest")
        self.sources[0]["github_license"] = {"repo": "Example/Mod1", "tag": "1.0", "commit_sha": "a" * 40,
                "blob_sha": "b" * 40, "spdx_id": "MIT", "modify": "restricted", "translate": "unknown"}
        self.sources[0]["intake"]["rights"]["translate"] = "restricted"
        r = self.row()
        self.assertEqual((r["rights"]["modify"], r["rights"]["translate"]), ("restricted", "restricted"))
        for digest in ("unknown", "f" * 64):
            self.sources[0]["intake"]["source"]["sha256"] = digest
            self.assertEqual(self.run_synth()["catalogue"]["excluded"], [{"id": "github.1.10", "code": "HASH_UNTRUSTED"}])

    def test_gate_scan_identity_route_and_inspection_exclusions(self):
        arc, src = self.archives[0], self.sources[0]
        good = gate(arc, src, self.policy)
        cases = []
        def change(keys, value, code):
            v = copy.deepcopy(good)
            target = v
            for key in keys[:-1]:
                target = target[key]
            target[keys[-1]] = value
            cases.append((v, code))
        change(("facts", "sha256"), "f" * 64, "HASH_MISMATCH")
        change(("facts", "size"), 999, "HASH_MISMATCH")
        change(("policy_sha256",), "f" * 64, "AUTONOMY_POLICY_MISMATCH")
        change(("facts", "identity", "mod_id"), 99, "MISMATCH")
        change(("facts", "identity", "file_id"), 99, "MISMATCH")
        change(("facts", "identity", "status"), "AMBIGUOUS", "HASH_UNTRUSTED")
        change(("facts", "identity"), None, "HASH_UNTRUSTED")
        change(("facts", "scan", "status"), "THREAT", "SCAN_NOT_CLEAN")
        change(("facts", "scan", "signature_before"), None, "SCAN_NOT_CLEAN")
        change(("facts", "scan", "signature_after"), "other", "SCAN_NOT_CLEAN")
        change(("facts", "scan", "threats"), ["synthetic threat"], "SCAN_NOT_CLEAN")
        change(("facts", "scan", "sha256"), "f" * 64, "HASH_MISMATCH")
        change(("facts", "identity", "md5"), "f" * 32, "HASH_MISMATCH")
        change(("facts", "hash"), {"sha256": "f" * 64}, "HASH_MISMATCH")
        change(("facts", "rights", "acquire"), "EXCLUDE", "RIGHTS_NOT_ALLOWED")
        change(("facts", "rights", "install_personal"), "UNKNOWN", "RIGHTS_NOT_ALLOWED")
        change(("facts", "route", "route"), "manual", "SOURCE_ROUTE_MISMATCH")
        change(("facts", "route", "quarantine"), False, "SOURCE_ROUTE_MISMATCH")
        change(("facts", "route", "acquisition_route"), "paid", "ROUTE_NOT_ALLOWED")
        change(("facts", "inspection"), {"verdict": "EXCLUDE"}, "INSPECTION_MISMATCH")
        cases.append(({"verdict": "EXCLUDE", "stages": ["rights"], "facts": {}, "reasons": ["CATALOGUE_ACQUIRE_RESTRICTED"]}, "CATALOGUE_ACQUIRE_RESTRICTED"))
        cases.append(({"verdict": "IDENTIFIED_AWAITING_REBIND", "stage": "rebind", "facts": {}, "reasons": ["IDENTIFIED_AWAITING_REBIND"]}, "IDENTIFIED_AWAITING_REBIND"))
        for g, code in cases:
            with self.subTest(code=code, gate=g):
                self.gates = [g]
                out = self.run_synth()
                self.assertEqual(out["candidates"], [])
                self.assertEqual(out["catalogue"]["excluded"], [{"id": "nexus.1.10", "code": code}])
                self.assertEqual(out["catalogue"]["excluded_rows"], [{"id": "nexus.1.10", "family": "family.1", "categories": ["textures"], "code": code}])
        self.gates = []
        for field in ("dll", "pex", "swf", "gfx", "exe"):
            self.archives[0]["inspection"]["extensions"] = {field: 1}
            self.assertEqual(self.run_synth()["catalogue"]["excluded"][0]["code"], "CODE_CONTENT")
        self.archives[0] = archive()
        self.archives[0]["inspection"] = "unknown"
        self.assertEqual(self.run_synth()["catalogue"]["excluded"][0]["code"], "INSPECTION_UNKNOWN")
        self.archives[0] = archive()
        self.archives[0]["inspection"].update(verdict="EXCLUDE", reasons=["BA2_UNINSPECTABLE"])
        self.assertEqual(self.run_synth()["catalogue"]["excluded"][0]["code"], "BA2_UNINSPECTABLE")
        self.archives[0] = archive()
        self.sources[0]["intake"]["rights"]["acquire"] = "restricted"
        self.assertEqual(self.run_synth()["catalogue"]["excluded"][0]["code"], "CATALOGUE_ACQUIRE_RESTRICTED")

    def test_nexus_route_must_be_explicit_not_inferred_from_quarantine(self):
        g = gate(self.archives[0], self.sources[0], self.policy)
        del g["facts"]["route"]["acquisition_route"]
        self.gates = [g]
        result = self.run_synth()
        self.assertEqual(result["candidates"], [])
        self.assertEqual(result["catalogue"]["excluded"], [{"id": "nexus.1.10", "code": "ROUTE_UNRECORDED"}])
        self.assertEqual(result["catalogue"]["excluded_rows"], [{"id": "nexus.1.10", "family": "family.1",
                         "categories": ["textures"], "code": "ROUTE_UNRECORDED"}])
        self.assertFalse(any("S2 route:" in ev for ev in result["catalogue"]["evidence"]))
        g["facts"]["route"]["acquisition_route"] = "nexus_present"
        self.assertEqual(self.row()["cost"], "free")
        self.has_evidence("S2 route: nexus_present")

    def test_route_policy_cost_and_existing_premium_entitlement(self):
        self.policy["acquisition"]["routes"] = []
        self.assertEqual(self.run_synth()["catalogue"]["excluded"][0]["code"], "ROUTE_NOT_ALLOWED")
        self.policy["acquisition"]["routes"] = ["nexus_premium"]
        self.assertEqual(self.run_synth()["catalogue"]["excluded"][0]["code"], "ROUTE_NOT_ALLOWED")
        g = gate(self.archives[0], self.sources[0], self.policy)
        g["facts"]["route"].update(acquisition_route="nexus_premium", entitled=False)
        self.gates = [g]
        self.assertEqual(self.run_synth()["catalogue"]["excluded"][0]["code"], "ROUTE_NOT_ALLOWED")
        g["facts"]["route"]["entitled"] = True
        self.assertEqual(self.row()["cost"], "free")
        self.has_evidence("S2 route: nexus_premium; existing entitlement recorded")

    def test_base_master_exclusion_and_unknown_placement(self):
        for name in ("Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm"):
            for prefix in ("", "nested/"):
                self.archives[0] = archive()
                self.archives[0]["installed_paths"].append(prefix + name.upper())
                self.assertEqual(self.run_synth()["catalogue"]["excluded"][0]["code"], "SHIPS_BASE_MASTER")
        self.archives[0] = archive()
        self.archives[0]["installed_paths"] = "unknown"
        self.assertEqual(self.run_synth()["catalogue"]["excluded"][0]["code"], "INSTALLED_PATHS_UNKNOWN")
        self.archives[0]["reasons"] = ["FOMOD_NONDETERMINISTIC"]
        self.assertEqual(self.run_synth()["catalogue"]["excluded"][0]["code"], "FOMOD_NONDETERMINISTIC")

    def test_fomod_classes_and_unknown_exact_evidence(self):
        cases = [({"present": True, "required_only": True, "answers": []}, "required-only", [],
                  "archive_facts.fomod: required-only; strict empty answers accepted"),
                 ({"present": True, "required_only": False, "answers": ["S / G / A"]}, "answers", ["S / G / A"],
                  "archive_facts.fomod: deterministic answers accepted by strict placement"),
                 ({"present": True, "required_only": "unknown", "answers": None}, "unknown", [],
                  "archive_facts.fomod: deterministic installation unknown"),
                 ({"present": "unknown", "required_only": "unknown", "answers": None}, "unknown", [],
                  "archive_facts.fomod: deterministic installation unknown"),
                 ({"present": True, "required_only": False, "answers": []}, "unknown", [],
                  "archive_facts.fomod: deterministic installation unknown")]
        for facts, mode, choose, ev in cases:
            with self.subTest(facts=facts):
                self.archives[0]["fomod"] = facts
                self.assertEqual(self.row()["install"], {"fomod": mode, "choose": choose})
                self.has_evidence(ev)

    def test_dependencies_known_masters_requirements_and_each_unknown(self):
        a = self.archives[0]
        add_plugin(a, masters=("Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm"))
        self.assertEqual(self.row()["dependencies"], [])
        a["plugins"][0]["masters"].append("Provider.esp")
        self.assertEqual(self.row()["dependencies"], "unknown")
        self.has_evidence("plugin master provider not unique: Provider.esp")
        self.sources.append(capture(2))
        self.archives.append(archive(2))
        add_plugin(self.archives[1], "Provider.esp")
        r = self.row()
        self.assertEqual(r["dependencies"], [{"kind": "required", "any_of": [{"id": "nexus.2.20", "version": "1.0"}],
                         "reason": "plugin master: Provider.esp; installed Data-root provider"}])
        self.sources[0]["nexus_requirements"]["required_mod_ids"] = [2]
        digest = self.inputs()[0]["candidates"][0]["source_ref"]
        self.assertEqual(self.row()["dependencies"][1]["reason"], "author-declared Nexus requirement: mod 2 at capture " + digest)
        self.has_evidence("author-declared Nexus requirements plus installed plugin masters at capture " + digest + "; declared, not verified")
        # Providers count only from selected Data-root headers, never nested/unselected source files.
        self.archives[1]["plugins"] = []
        self.archives[1]["installed_paths"] = ["option/provider.esp"]
        self.assertEqual(self.row()["dependencies"], "unknown")
        add_plugin(self.archives[1], "Provider.esp")
        self.archives[1]["fomod"] = {"present": True, "required_only": "unknown", "answers": None}
        self.assertEqual(self.row()["dependencies"], "unknown")
        self.archives[1]["fomod"] = archive()["fomod"]
        self.sources.append(capture(3))
        self.archives.append(archive(3))
        add_plugin(self.archives[2], "PROVIDER.ESP")
        self.assertEqual(self.row()["dependencies"], "unknown")
        self.archives[2]["plugins"] = []
        self.archives[2]["installed_paths"] = ["textures/3.dds"]
        a["plugins"][0]["masters"] = ["Skyrim.esm"]
        self.sources[2] = capture(2, 21)
        self.assertEqual(self.row()["dependencies"], "unknown")
        digest = self.inputs()[0]["candidates"][0]["source_ref"]
        self.has_evidence("author-declared Nexus requirement not uniquely admitted: mod 2 at capture " + digest)
        self.sources[0]["nexus_requirements"]["required_mod_ids"] = [999]
        self.assertEqual(self.row()["dependencies"], "unknown")
        for change in ("external", "plugins"):
            self.sources = [capture()]
            self.archives = [archive()]
            if change == "external":
                self.sources[0]["nexus_requirements"]["external"] = True
            else:
                self.archives[0]["plugins"] = "unknown"
            self.assertEqual(self.row()["dependencies"], "unknown")
            digest = self.inputs()[0]["candidates"][0]["source_ref"]
            self.has_evidence("author-declared requirements or plugin masters unresolved at capture " + digest)
        # D4 (owner decision 2026-10-18, item (f)): a Nexus requirement list that cannot be read no longer makes the dependencies unknown; the plugin
        # masters alone are the basis, labelled masters only (this case used to be unknown)
        self.sources = [capture()]
        self.archives = [archive()]
        self.sources[0]["nexus_requirements"] = "unknown"
        row = self.row()
        self.assertEqual(row["dependencies"], [])
        self.assertEqual(row["ranking"]["dependency_basis"], "masters-only")
        self.has_evidence("no author-declared list; plugin masters only (DEPENDENCIES_MASTERS_ONLY): no plugin master beyond the base game; "
                          "every other dependency is unknown and not verified")
        self.assertIn("DEPENDENCIES_MASTERS_ONLY", self.run_synth()["catalogue"]["gaps"])

    def test_required_mod_counts_admitted_and_excluded_files(self):
        self.sources = [capture(1), capture(2, 20), capture(2, 21)]
        self.archives = [archive(1), archive(2), archive(3)]
        self.sources[0]["nexus_requirements"]["required_mod_ids"] = [2]
        for code in ("CODE_CONTENT", "SCAN_NOT_CLEAN"):
            with self.subTest(code=code):
                self.archives[2] = archive(3)
                self.gates = [gate(a, src, self.policy) for a, src in zip(self.archives, self.sources)]
                if code == "CODE_CONTENT":
                    self.archives[2]["inspection"]["extensions"] = {"pex": 1}
                else:
                    self.gates[2]["facts"]["scan"]["status"] = "NOT_PERFORMED"
                result = self.run_synth()
                self.assertEqual([r["id"] for r in result["candidates"]], ["nexus.1.10", "nexus.2.20"])
                self.assertEqual(result["catalogue"]["excluded"], [{"id": "nexus.2.21", "code": code}])
                self.assertEqual(result["candidates"][0]["dependencies"], "unknown")
                digest = self.inputs()[0]["candidates"][0]["source_ref"]
                self.has_evidence("author-declared Nexus requirement not uniquely admitted: mod 2 at capture " + digest)

    def test_conflicts_bilateral_casefold_first_path_and_same_family_not_a_conflict(self):
        self.sources += [capture(2), capture(3)]
        self.archives += [archive(2), archive(3)]
        self.sources[1]["intake"]["family"] = self.sources[0]["intake"]["family"]
        self.assertTrue(all(not r["conflicts"] for r in self.run_synth()["candidates"]))
        self.archives[0]["installed_paths"] += ["textures/Z.dds", "textures/A.dds"]
        self.archives[1]["installed_paths"] += ["Textures/a.DDS", "textures/z.dds"]
        self.archives[2]["installed_paths"] += ["Textures/a.DDS"]
        rows = self.run_synth()["candidates"]
        for r in rows:
            self.assertEqual(r["ranking"]["recorded_conflicts"], 2)
            self.assertFalse(r["ranking"]["compatibility_recorded"])
            for conflict in r["conflicts"]:
                other = next(v for v in rows if v["id"] == conflict["candidate"])
                self.assertIn({"candidate": r["id"], "reason": conflict["reason"]}, other["conflicts"])
        self.assertEqual(rows[0]["conflicts"][0]["reason"], "installed path overlap: textures/a.dds (+1)")
        self.assertEqual(rows[0]["conflicts"][1]["reason"], "installed path overlap: textures/a.dds (+0)")
        self.has_evidence(syn.CONFLICT_EVIDENCE)

    def test_generators_hkx_exterior_unknown_and_lod_gap(self):
        for key, value in (("generator_inputs", ["meshes/animationdata/**"]), ("generator_inputs", "unknown"),
                           ("exterior", True), ("exterior", "unknown"), ("hkx", "unknown"),
                           ("hkx", dict(checked=1, se_format=1, le_format=0, other=0))):
            self.archives[0] = archive()
            self.archives[0][key] = value
            self.assertEqual(self.row()["generators"], "unknown")
            self.has_evidence("archive_facts: generator inputs, HKX presence or exterior generation unresolved; generation excluded")
        for label in ("STAT", "TREE", "GRAS", "LTEX"):
            self.archives[0] = archive()
            add_plugin(self.archives[0], groups=(label,))
            self.assertIn("LOD_GRASS_UNMODELLED", self.run_synth()["catalogue"]["gaps"])
            self.assertEqual(self.row()["generators"], [])
        for p in ("textures/terrain/a.dds", "meshes/lod/a.dds", "lod/a.dds"):
            self.archives[0] = archive()
            self.archives[0]["installed_paths"].append(p)
            self.assertIn("LOD_GRASS_UNMODELLED", self.run_synth()["catalogue"]["gaps"])
        for value in (True, "unknown"):
            with self.subTest(lod_grass_unmodelled=value):
                self.archives[0] = archive()
                self.archives[0]["lod_grass_unmodelled"] = value
                self.assertIn("LOD_GRASS_UNMODELLED", self.run_synth()["catalogue"]["gaps"])

    def test_top_group_record_type_character_set(self):
        add_plugin(self.archives[0])
        p = self.archives[0]["plugins"][0]
        for label in ("NPC_", "A1BC", "WRLD"):
            with self.subTest(label=label):
                p["top_groups"] = [label]
                self.assertEqual(self.row()["runtime"]["status"], "automated-header-checked")
        for label in ("A1B?", "npc_", "Npc_", "NPC\u00ff"):
            with self.subTest(label=label):
                p["top_groups"] = [label]
                self.refused(self.run_synth)

    def test_runtime_raw_hedr_threshold_form_bsa_nif_bto_btr_hkx(self):
        for hedr, form, runtime, known in (("0x3FD9999A", 44, "1.5.97", True), ("0x3FDAE148", 44, "1.6.1129", False),
                ("0x3FDAE148", 44, "1.6.1130", True), ("0x3FDAE148", 44, "1.6.1130.0", True),
                ("0x3FD9999A", 43, "1.6.1170", False), ("0x3FD9999A", 45, "1.6.1170", False),
                ("0x3FD99999", 44, "1.6.1170", False)):
            self.archives[0] = archive()
            add_plugin(self.archives[0], hedr=hedr, form=form)
            self.req["game_runtime"] = runtime
            r = self.row()["runtime"]
            self.assertEqual(r["status"], "automated-header-checked" if known else "unknown")
            self.assertEqual(r["supports"], [runtime] if known else [])
            self.assertEqual(r["evidence"], [syn.RUNTIME_EVIDENCE if known else "archive_facts: one or more SE header checks unknown or unsupported"])
        for field in ("plugins", "bsa", "nif", "hkx"):
            self.archives[0] = archive()
            self.archives[0][field] = "unknown"
            self.assertEqual(self.row()["runtime"]["status"], "unknown")
        for bsa in (104, 105, 106):
            self.archives[0] = archive()
            self.archives[0]["bsa"] = [{"name": "A.bsa", "version": bsa, "files": 0}]
            self.assertEqual(self.row()["runtime"]["status"], "automated-header-checked" if bsa == 105 else "unknown")
        for field, suffixes in (("nif", ("nif", "bto", "btr")), ("hkx", ("hkx",))):
            for suffix in suffixes:
                for kind in ("se_format", "le_format", "other"):
                    self.archives[0] = archive()
                    counts = self.archives[0][field]
                    counts["checked"] = counts[kind] = 1
                    self.archives[0]["installed_paths"].append("meshes/a." + suffix)
                    self.assertEqual(self.row()["runtime"]["status"], "automated-header-checked" if kind == "se_format" else "unknown")
                    if suffix == "hkx":
                        self.assertEqual(self.row()["generators"], "unknown")

    def test_content_units_ceil_no_bsa_double_count_and_unknowns(self):
        a = self.archives[0]
        a.update(unpacked_bytes=(1 << 20) + 1, dds_bytes=2 << 20, non_dds_bytes=(3 << 20) - 1)
        add_plugin(a, "A.esm")
        add_plugin(a, "B.esl", light=True)
        r = self.row()["resources"]
        self.assertEqual([r[k] for k in syn.BUDGETS], [2, 2, 3, 1, 1])
        self.assertEqual(r["evidence"][0], "content-byte accounting of the installed set; not a runtime memory measurement")
        for k in ("unpacked_bytes", "dds_bytes", "non_dds_bytes", "plugins"):
            self.archives[0] = archive()
            self.archives[0][k] = "unknown"
            self.assertEqual(self.row()["resources"], "unknown")
        self.archives[0] = archive()
        self.archives[0]["dds_bytes"] = (1 << 44) + 1
        self.assertEqual(self.row()["resources"], "unknown")

    def test_recomputation_refusals(self):
        f, sources = self.inputs()
        fb = raw(f)
        cb = syn.synthesize(fb, sources, self.policy, self.req)
        changed = json.loads(cb)
        changed["candidates"][0]["name"] = "Edited row"
        self.refused(lambda: syn.validate_automated(raw(changed), fb, sources, self.policy, self.req), "AUTOMATED_CATALOGUE_NOT_REPRODUCED")
        self.refused(lambda: syn.validate_automated(cb + b" ", fb, sources, self.policy, self.req), "AUTOMATED_CATALOGUE_NOT_REPRODUCED")
        f["captured_on"] = "2026-10-08"
        self.refused(lambda: syn.validate_automated(cb, raw(f), sources, self.policy, self.req), "AUTOMATED_FACTS_MISMATCH")
        changed = json.loads(cb)
        changed["catalogue"]["facts_sha256"] = sha(raw(f))
        self.refused(lambda: syn.validate_automated(raw(changed), raw(f), sources, self.policy, self.req), "AUTOMATED_CATALOGUE_NOT_REPRODUCED")
        p = copy.deepcopy(self.policy)
        p["caps"]["attempts"] += 1
        self.refused(lambda: syn.validate_automated(cb, fb, sources, p, self.req), "AUTONOMY_POLICY_MISMATCH")
        changed = json.loads(cb)
        changed["catalogue"]["synthesizer_sha256"] = "f" * 64
        self.refused(lambda: syn.validate_automated(raw(changed), fb, sources, self.policy, self.req), "AUTOMATED_SYNTHESIZER_MISMATCH")
        changed = dict(sources)
        changed[next(iter(changed))] += b" "
        self.refused(lambda: syn.validate_automated(cb, fb, changed, self.policy, self.req), "AUTOMATED_SOURCE_MISMATCH")
        req = request("1.5.97")
        self.refused(lambda: syn.validate_automated(cb, fb, sources, self.policy, req), "AUTOMATED_REQUEST_MISMATCH")

    def test_uniqueness_excluded_provider_and_sorted_rows(self):
        self.sources = [capture(3), capture(1), capture(2)]
        self.archives = [archive(3), archive(1), archive(2)]
        self.assertEqual([v['id'] for v in self.run_synth()['candidates']], ['nexus.1.10', 'nexus.2.20', 'nexus.3.30'])
        original = self.run_synth()
        for key in ('name', 'file_name', 'sha256', 'locator'):
            d = copy.deepcopy(original)
            left, right = d['candidates'][:2]
            if key == 'name':
                right['name'] = left['name'].upper()
            elif key == 'locator':
                right['source']['retrieval']['file_id'] = left['source']['retrieval']['file_id']
                right['source']['file_id'] = left['source']['file_id']
            else:
                right['source'][key] = left['source'][key]
            self.refused(lambda: syn.validate_structure(d))
        self.sources[1]['nexus_requirements']['required_mod_ids'] = [2]
        self.gates = [gate(a, src, self.policy) for a, src in zip(self.archives, self.sources)]
        self.gates[2].update(verdict='EXCLUDE', reasons=['THREAT'], stage='scan')
        self.assertEqual(self.run_synth()['candidates'][0]['dependencies'], 'unknown')
        self.assertEqual(self.run_synth()['catalogue']['excluded'], [{'id': 'nexus.2.20', 'code': 'THREAT'}])
        d = self.run_synth()
        d['catalogue']['excluded_rows'][0]['code'] = 'OTHER'
        self.refused(lambda: syn.validate_structure(d))

    def test_strict_bundle_and_malformed_facts(self):
        f, sources = self.inputs()
        def invalid(mutator):
            altered = copy.deepcopy(f)
            mutator(altered)
            self.refused(lambda: syn.synthesize(raw(altered), sources, self.policy, self.req))
        for mutation in (lambda v: v.update(captured_on="2026-02-30"), lambda v: v.update(captured_on="unknown"),
                         lambda v: v.update(extra=True), lambda v: v.pop("sources"),
                         lambda v: v["sources"][0].update(file="../escape.json"),
                         lambda v: v["sources"].append(v["sources"][0]),
                         lambda v: v["candidates"].append(v["candidates"][0]),
                         lambda v: v["candidates"][0].update(id="different"),
                         lambda v: v["candidates"][0]["intake"].update(name="unbound"),
                         lambda v: v["candidates"][0]["gate"]["facts"].pop("scan"),
                         lambda v: v["candidates"][0]["archive_facts"].pop("non_dds_bytes"),
                         lambda v: v["candidates"][0]["archive_facts"].update(dds_bytes=True),
                         lambda v: v["candidates"][0]["archive_facts"].update(exterior=0),
                         lambda v: v["candidates"][0]["archive_facts"]["inspection"].update(members=0),
                         lambda v: v["candidates"][0]["archive_facts"]["nif"].update(checked=1),
                         lambda v: v["candidates"][0]["archive_facts"]["installed_paths"].append("a.nif"),
                         lambda v: v["candidates"][0]["archive_facts"].update(facts_code_sha256="unknown")):
            with self.subTest(mutation=mutation):
                invalid(mutation)
        for bad in (b'{}', b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":1e999}', b'\xef\xbb\xbf{}', b'{"x":"\\ud800"}',
                    b'{"x":"\\u0000"}', b'[' * 34 + b'0' + b']' * 34, b'{}' + b' ' * syn.LIMIT):
            self.refused(lambda: syn.synthesize(bad, sources, self.policy, self.req))
        for k, value in (("mod_id", 999), ("external", "unknown"), ("required_mod_ids", None)):
            self.sources = [capture()]
            self.sources[0]["nexus_requirements"][k] = value
            self.refused(self.run_synth)

    def test_automated_structure_refuses_grants_scores_routes_and_bad_counts(self):
        doc = self.run_synth()
        def mutate_row(keys, value):
            d = copy.deepcopy(doc)
            r = d["candidates"][0]
            for k in keys[:-1]:
                r = r[k]
            r[keys[-1]] = value
            self.refused(lambda: syn.validate_structure(d))
        for keys, value in ((('source', 'hash_trust'), 'owner-verified'), (('source', 'hash_trust'), 'publisher-digest'),
                (('source', 'retrieval'), {'route': 'https', 'url': 'https://example.com/a.zip'}),
                (('source', 'retrieval'), {'route': 'manual'}), (('runtime', 'status'), 'tested'),
                (('resources', 'basis'), 'automated-upper-bound'), (('ranking', 'quality'), 100),
                (('ranking', 'compatibility_recorded'), True), (('ranking', 'recorded_conflicts'), 1),
                (('ranking', 'recorded_conflicts'), False), (('ranking', 'zh_tw_evidence'), 'official'),
                (('install', 'choose'), ['unbound']), (('localization', 'zh_tw'), 'complete'),
                (('conflicts',), [{'candidate': 'nexus.1.10', 'reason': 'self'}]),
                (('conflicts',), [{'candidate': 'other', 'reason': 'not bilateral'}]),
                (('dependencies',), [{'kind': 'required', 'any_of': [{'id': 'nexus.1.10', 'version': '1.0'}], 'reason': 'self'}])):
            with self.subTest(keys=keys, value=value):
                mutate_row(keys, value)
        for key in ("modify", "translate", "redistribute"):
            mutate_row(("rights", key), "allowed")
        for key in syn.UNASSESSED:
            mutate_row(("ranking", key), 50)
        for k in ("reviewed_on", "owner"):
            d = copy.deepcopy(doc)
            d["catalogue"][k] = "2026-10-07"
            self.refused(lambda: syn.validate_structure(d))

    def test_v1_projection_and_every_new_value_refused_without_changing_v1(self):
        self.archives[0]["fomod"] = {"present": True, "required_only": True, "answers": []}
        automated = self.row()
        projected = copy.deepcopy(automated)
        projected["source"]["hash_trust"] = "owner-verified"
        projected["runtime"]["status"] = "documented"
        projected["resources"]["basis"] = "declared-estimate"
        projected["install"]["fomod"] = "none"
        projected["ranking"] = "unreviewed"
        modops._pv_candidate(projected, "projection")
        for key in ("ranking", "runtime", "resources", "install"):
            row = copy.deepcopy(projected)
            row[key] = automated[key]
            with self.subTest(field=key), self.assertRaises(modops.ModopsError):
                modops._pv_candidate(row, "new automated value")
        row = copy.deepcopy(projected)
        row["source"]["hash_trust"] = "nexus-identity"
        with self.assertRaises(modops.ModopsError):
            modops._pv_candidate(row, "new hash trust")
        with self.assertRaises(modops.ModopsError):
            modops.plan_candidates(self.run_synth())
        # Shared-field invalid values rejected by BOTH local checks and v1's real validator.
        changes = [(('id',), 'UPPER'), (('name',), 'CON'), (('name',), '../path'), (('version',), 'latest'),
                   (('categories',), []), (('categories',), ['x', 'x']), (('source', 'file_name'), 'bad.exe'),
                   (('source', 'file_id'), ''), (('source', 'release'), ' '), (('source', 'page_url'), 'http://example.com'),
                   (('source', 'page_url'), 'https://example.com/?token=x'), (('source', 'retrieval', 'file_id'), True),
                   (('rights', 'evidence'), []), (('runtime', 'supports'), ['latest']), (('skse', 'plugins'), True),
                   (('resources', 'disk_mib'), True), (('resources', 'full_plugins'), 255),
                   (('dependencies',), [{'kind': 'required', 'any_of': [], 'reason': 'missing'}]),
                   (('conflicts',), [{'candidate': 'nexus.1.10', 'reason': 'self'}])]
        for keys, value in changes:
            with self.subTest(keys=keys, value=value):
                auto, human = copy.deepcopy(automated), copy.deepcopy(projected)
                for target in (auto, human):
                    for k in keys[:-1]:
                        target = target[k]
                    target[keys[-1]] = value
                self.refused(lambda: syn.validate_row(auto))
                with self.assertRaises(modops.ModopsError):
                    modops._pv_candidate(human, "bad shared field")

    def test_real_archive_facts_fomod_bsa_overlap_and_unknown_integration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            q, work = root / 'q', root / 'work'
            q.mkdir()
            work.mkdir()
            (q / s.MARKER).write_bytes(b'synthetic quarantine')
            limits = modops.ni_default_limits()
            limits.reserve = 0
            def facts(files, n):
                archive_path = q / (str(n) + '.zip')
                with zipfile.ZipFile(archive_path, 'w') as z:
                    for name, content in files.items():
                        z.writestr(name, content)
                return s.archive_facts(archive_path, 'zip', self.policy, work=work, limits=limits)
            # packed_bsa uses a 64-KiB LZ4 block descriptor: keep each block
            # below that bound, while aggregate decoded DDS content exceeds MiB.
            members = {'textures/common.dds': b'DDS ' + b'x' * 1000, 'meshes/lod/a.bto': nif()}
            members.update({f'textures/extra-{i}.dds': b'x' * 60000 for i in range(18)})
            bsa = packed_bsa(members, 105, True)
            self.sources = [capture(1), capture(2), capture(3)]
            self.archives = [facts({'Wrapper/Data/A.bsa': bsa, 'Wrapper/Data/A.esp': plugin()}, 1),
                facts({'fomod/ModuleConfig.xml': fomod(steps='', required='<file source="a.dds" destination="textures/common.dds"/>'),
                       'a.dds': b'loose DDS'}, 2),
                facts({'Third.bsa': packed_bsa({'textures/common.dds': b'packed overlap'}, 105, True)}, 3)]
            for observed in self.archives:
                self.assertEqual(observed['reasons'], [])
            # Consume COMPLETE native S2 gate output, including hash, scan and
            # inspection subrecords. Only external identity/Defender are fake.
            for index, (observed, src) in enumerate(zip(self.archives, self.sources), 1):
                row = copy.deepcopy(src['intake'])
                row['source']['sha256'] = observed['sha256']
                route = row['source']['retrieval']
                identity = lambda md5, r=route: {'matches': [{'mod_id': r['mod_id'], 'file_id': r['file_id']}]}
                observed_gate = s.gate(row, q / (str(index) + '.zip'), None, self.policy,
                    deps={'identify': identity, 'runner': runner(), 'work': work, 'limits': limits})
                self.assertEqual(observed_gate['verdict'], 'PASS', observed_gate)
                self.assertNotIn('acquisition_route', observed_gate['facts']['route'])
                self.gates.append(observed_gate)
            # Native S2 does not record the acquisition route: never infer it
            # from quarantine. Only explicit synthetic acquisition observations
            # added below let these fixtures proceed to catalogue assertions.
            missing_route = self.run_synth()
            self.assertEqual(missing_route['candidates'], [])
            self.assertEqual(missing_route['catalogue']['excluded'], [
                {'id': src['intake']['id'], 'code': 'ROUTE_UNRECORDED'} for src in self.sources])
            for observed_gate in self.gates:
                observed_gate['facts']['route']['acquisition_route'] = 'nexus_present'
            rows = self.run_synth()['candidates']
            self.assertEqual(rows[0]['resources']['disk_mib'], (len(bsa) + len(plugin()) + (1 << 20) - 1) // (1 << 20))
            self.assertEqual(rows[0]['resources']['vram_mib'], 2)
            self.assertEqual(rows[0]['resources']['ram_mib'], 1)
            self.assertEqual(rows[1]['install'], {'fomod': 'required-only', 'choose': []})
            # loose-BSA and BSA-BSA both bilateral; no ID-selected winner.
            for row in rows:
                self.assertEqual(row['ranking']['recorded_conflicts'], 2)
                self.assertTrue(all(c['reason'] == 'installed path overlap: textures/common.dds (+0)' for c in row['conflicts']))
            self.assertIn('LOD_GRASS_UNMODELLED', self.run_synth()['catalogue']['gaps'])
            self.sources = [capture()]
            self.gates = []
            for content, expected in ((hkx(8), 'automated-header-checked'), (hkx(4), 'unknown'), (b'bad', 'unknown')):
                self.archives = [facts({'A.esp': plugin(), 'odd/a.hkx': content}, 1)]
                self.assertEqual(self.row()['runtime']['status'], expected)
                self.assertEqual(self.row()['generators'], 'unknown')
            self.archives = [facts({'A.esp': b'unreadable'}, 1)]
            self.assertEqual(self.row()['resources'], 'unknown')
            self.assertEqual(self.row()['dependencies'], 'unknown')
            self.assertEqual(self.row()['runtime']['status'], 'unknown')
            self.assertEqual(self.archives[0]['lod_grass_unmodelled'], 'unknown')
            self.assertIn('LOD_GRASS_UNMODELLED', self.run_synth()['catalogue']['gaps'])
            self.archives = [facts({'A.esl': plugin(groups=(group(b'NPC_'),))}, 1)]
            row = self.row()
            self.assertEqual(row['resources']['full_plugins'], 0)
            self.assertEqual(row['resources']['light_plugins'], 1)
            self.assertEqual(row['runtime']['status'], 'automated-header-checked')
            self.assertEqual(row['dependencies'], [])
            self.archives = [facts({'fomod/ModuleConfig.xml': fomod('SelectAny'), 'a.dds': b'x'}, 1)]
            self.assertEqual(self.run_synth()['catalogue']['excluded'][0]['code'], 'FOMOD_NONDETERMINISTIC')


if __name__ == '__main__':
    unittest.main()
