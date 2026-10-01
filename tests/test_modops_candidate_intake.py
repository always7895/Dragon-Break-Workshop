"""Captured Nexus identities are discovery, never a reviewed replacement decision. All fixtures are synthetic."""
import copy
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_modops_newplan import cand, catalogue, codes, hardware, plan, reasons, request, tree
from mo2fixture import make_mo2, modops, run


def observation(mid=11, fid=22, archive="Example-11-1.zip"):
    return {"mod": {"modId": mid, "name": f"Example {mid}", "status": "published", "version": "9.0",
                    "url": f"https://www.nexusmods.com/skyrimspecialedition/mods/{mid}",
                    "requirements": [], "endorsements": 99999, "downloads": 888888},
            "files": {"mod_id": mid, "files": [{"fileId": fid, "version": "1.0", "category": "MAIN", "date": "2026-09-29",
                                                "archive": archive, "url": modops.nexus_file_url(mid, fid)}]},
            "file_id": fid, "family": "world-map", "categories": ["world-map"]}


def observations(*entries):
    return {"schema": modops.NEW_CANDIDATE_OBSERVATIONS, "id": "example-discovery", "observed_on": "2026-10-01",
            "entries": list(entries or [observation()])}


def intake(data):
    raw = modops.plan_json_bytes(data)
    return modops.candidate_intake(data, {"sha256": hashlib.sha256(raw).hexdigest()})


class IntakeTests(unittest.TestCase):
    def test_imports_exact_file_not_mod_version_or_popularity_and_preserves_unknowns(self):
        data = observations(observation(), observation(33, 44, None))
        before = copy.deepcopy(data)
        result = intake(data)
        self.assertEqual(data, before)
        self.assertEqual(result, intake(data))
        cat, cands = modops.plan_candidates(result)
        self.assertEqual((cat["qualification"], cat["reviewed_on"]), ("unreviewed", "unknown"))
        self.assertIn(hashlib.sha256(modops.plan_json_bytes(data)).hexdigest(), cat["evidence"][0])
        self.assertEqual(cands["nexus.11.22"]["version"], "1.0")
        self.assertEqual(cands["nexus.33.44"]["source"]["file_name"], "unknown")
        for c in cands.values():
            for field in ("cost", "resources", "dependencies", "conflicts", "generators"):
                self.assertEqual(c[field], "unknown")
            self.assertEqual(c["ranking"], "unreviewed")
            self.assertEqual(c["source"]["sha256"], "unknown")
            self.assertEqual(c["source"]["hash_trust"], "unverified")
            self.assertEqual(c["skse"]["plugins"], "unknown")
            self.assertEqual(c["skse"]["status"], "unknown")
            self.assertTrue(all(c["rights"][k] == "unknown" for k in ("acquire", "modify", "translate", "redistribute")))
        p = modops.plan_new_modlist(cat, cands, modops.plan_request(request(["world-map"])), modops.plan_hardware(hardware()), {})
        self.assertEqual(p["status"], "BLOCKED")
        self.assertIn("CATALOGUE_UNREVIEWED", codes(p))
        for k in ("selected", "acquisition", "install_inputs", "install_order"):
            self.assertEqual(p[k], [])
        self.assertFalse(p["authorizes_download_or_install"])

    def test_each_unknown_blocks_even_when_other_fields_and_catalogue_are_reviewed(self):
        for field in ("dependencies", "conflicts", "generators", "file_name", "skse"):
            with self.subTest(field=field):
                c = cand("example", ["world-map"])
                if field == "file_name":
                    c["source"][field] = "unknown"
                elif field == "skse":
                    c[field] = {"plugins": "unknown", "status": "unknown", "evidence": []}
                else:
                    c[field] = "unknown"
                p = plan([c], request(["world-map"], pins=[{"category": "world-map", "candidate": "example"}]))
                self.assertEqual(p["status"], "BLOCKED")
                self.assertTrue(any("UNKNOWN" in r for r in reasons(p, "example")))
                self.assertEqual(p["selected"], [])

    def test_unreviewed_catalogue_blocks_even_with_fully_eligible_candidate(self):
        data = intake(observations())
        data["candidates"] = [cand("example", ["world-map"])]
        cat, cands = modops.plan_candidates(data)
        p = modops.plan_new_modlist(cat, cands, request(["world-map"]), modops.plan_hardware(hardware()), {})
        self.assertEqual(p["selected"], [])
        self.assertIn("CATALOGUE_UNREVIEWED", codes(p))

    def test_catalogue_gap_provenance_matches_all_qualifications(self):
        for qualification, marker in (("unreviewed", "CATALOGUE_UNREVIEWED"),
                                      ("synthetic", "CATALOGUE_SYNTHETIC"),
                                      ("owner-reviewed", "CATALOGUE_REVIEW_DECLARED")):
            with self.subTest(qualification=qualification):
                data = intake(observations())
                data["catalogue"]["qualification"] = qualification
                if qualification != "unreviewed":
                    data["catalogue"]["reviewed_on"] = "2026-10-01"
                cat, cands = modops.plan_candidates(data)
                p = modops.plan_new_modlist(cat, cands, request(["world-map"]), modops.plan_hardware(hardware()), {})
                self.assertEqual([g.split(":")[0] for g in p["gaps"] if g.startswith("CATALOGUE_")], [marker])
                if qualification != "owner-reviewed":
                    self.assertNotIn("CATALOGUE_REVIEW_DECLARED", json.dumps(p))
                self.assertEqual(p["selected"], [])

    def test_unknowns_do_not_break_a_mixed_reviewed_catalogue(self):
        a = intake(observations())["candidates"][0]
        good = cand("good", ["world-map"])
        p = plan([a, good], request(["world-map"]))
        self.assertEqual(p["install_order"], ["good"])
        self.assertTrue(any("DEPENDENCIES_UNKNOWN" in r for r in reasons(p, a["id"])))

    def test_multiple_unknown_archive_names_are_not_duplicate_identities(self):
        modops.plan_candidates(intake(observations(observation(1, 2, None), observation(3, 4, None))))

    def test_invalid_metadata_is_rejected_not_repaired(self):
        mutations = [lambda d: d.update(schema="wrong"), lambda d: d.update(entries=[]),
                     lambda d: d.update(observed_on="2026-02-31"), lambda d: d.update(extra=True),
                     lambda d: d["entries"].append(copy.deepcopy(d["entries"][0]))]
        def change(section, key, value):
            def mutate(d):
                e = d["entries"][0]
                obj = e if section == "entry" else e["files"]["files"][0] if section == "file" else e[section]
                obj[key] = value
            return mutate
        for section, key, values in [
            ("entry", "file_id", [True, 0, "22", 23]), ("entry", "family", ["bad family", None]),
            ("entry", "categories", [[], ["world-map", "world-map"]]),
            ("mod", "modId", [True, "11"]), ("mod", "url", ["https://www.nexusmods.com/skyrim/mods/11"]),
            ("mod", "status", ["hidden", None]), ("mod", "name", ["../Bad"]),
            ("files", "mod_id", [True, 12]), ("files", "files", [[], [None], {}]),
            ("file", "version", ["latest", None]), ("file", "date", [None, "2026-10-02"]),
            ("file", "archive", ["../path.zip", "storage/path.zip", "unknown", "CON.zip"]),
            ("file", "category", ["OLD_VERSION", "ARCHIVED"]), ("file", "url", [modops.nexus_file_url(12, 22)])]:
            mutations.extend(change(section, key, v) for v in values)
        mutations.append(lambda d: d["entries"][0]["files"]["files"].append(copy.deepcopy(d["entries"][0]["files"]["files"][0])))
        for i, mutate in enumerate(mutations):
            with self.subTest(i=i):
                d = observations()
                mutate(d)
                with self.assertRaises(modops.ModopsError) as ctx:
                    intake(d)
                self.assertEqual(ctx.exception.code, "PLAN_INPUT_INVALID")

    def test_unknown_skse_cannot_claim_qualified_status(self):
        for status in ("not-applicable", "documented", "tested"):
            with self.subTest(status=status):
                c = cand("example", ["world-map"], skse={"plugins": "unknown", "status": status, "evidence": ["test"]})
                with self.assertRaises(modops.ModopsError):
                    modops.plan_candidates(catalogue([c]))


class IntakeCommandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.src, self.out, self.report = (self.root / n for n in ("obs.json", "c.json", "report.json"))
        self.src.write_bytes(modops.plan_json_bytes(observations(observation(11, 22, None))))
        self.argv = ["--report", str(self.report), "candidate-intake", "--observations", str(self.src), "--out", str(self.out)]

    def tearDown(self):
        self.tmp.cleanup()

    def test_cli_binds_actual_bytes_then_planner_blocks_no_network_or_mo2_write(self):
        mo2 = make_mo2(self.root / "target")
        before = tree(mo2)
        with mock.patch.object(modops, "nexus_query", side_effect=AssertionError("no network")):
            self.assertEqual(run(self.argv + ["--target-mo2", str(mo2)]), 3)
        data = json.loads(self.out.read_bytes())
        self.assertIn(hashlib.sha256(self.src.read_bytes()).hexdigest(), data["catalogue"]["evidence"][0])
        self.assertEqual(json.loads(self.report.read_bytes())["inputs"][str(self.src)], hashlib.sha256(self.src.read_bytes()).hexdigest())
        r, h, p = (self.root / n for n in ("r.json", "h.json", "p.json"))
        r.write_bytes(modops.plan_json_bytes(request(["world-map"])))
        h.write_bytes(modops.plan_json_bytes(hardware()))
        args = ["--candidates", str(self.out), "--request", str(r), "--hardware", str(h), "--target-mo2", str(mo2)]
        self.assertEqual(run(["plan-new-modlist", *args, "--out", str(p)]), 3)
        self.assertEqual(json.loads(p.read_bytes())["selected"], [])
        cache = self.root / "cache"
        acq_report = self.root / "acq-report.json"
        self.assertEqual(run(["--report", str(acq_report), "acquire-new-modlist", *args, "--plan", str(p),
                              "--cache", str(cache), "--manifest", str(self.root / "acq.json"), "--execute"]), 3)
        self.assertIn("BLOCKED", acq_report.read_text(encoding="utf-8"))
        self.assertFalse(cache.exists())
        self.assertEqual(tree(mo2), before)

    def test_destinations_preserve_observation_bytes(self):
        before = self.src.read_bytes()
        self.assertEqual(run(self.argv[:-1] + [str(self.src)]), 1)
        self.assertEqual(self.src.read_bytes(), before)
        self.assertEqual(run(["--report", str(self.src), *self.argv[2:]]), 1)
        self.assertEqual(self.src.read_bytes(), before)
        self.assertFalse(self.out.exists())

    def test_target_and_hardlink_destinations_are_refused(self):
        mo2 = make_mo2(self.root / "target")
        before = tree(mo2)
        self.assertEqual(run(self.argv[:-1] + [str(mo2 / "c.json"), "--target-mo2", str(mo2)]), 1)
        self.assertEqual(tree(mo2), before)
        os.link(self.src, self.out)
        before = self.src.read_bytes()
        self.assertEqual(run(self.argv), 1)
        self.assertEqual(self.src.read_bytes(), before)
        self.assertEqual(self.out.read_bytes(), before)

    def test_strict_json_duplicate_keys_no_output(self):
        self.src.write_bytes(b'{"schema": 1, "schema": 2}')
        self.assertEqual(run(self.argv), 1)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
