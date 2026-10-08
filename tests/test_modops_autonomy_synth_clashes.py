"""S3-4n prefix conflicts: pure archive-fact dicts, no archive/pipeline fixtures."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from mo2fixture import modops
import test_modops_autonomy_synth_rules as rules
import test_modops_newplan as newplan

syn = rules.syn
ap = modops.toolkit_sibling("autopilot")


class FileFolderClashTests(unittest.TestCase):
    inputs = rules.SynthesisTests.inputs
    run_synth = rules.SynthesisTests.run_synth

    def setUp(self):
        self.policy = copy.deepcopy(rules.POLICY)
        self.req = dict(rules.request(), required_categories=[], optional_categories=[ap.CATEGORY],
                        exact_selection=[f"nexus.{i}.{i * 10}" for i in (1, 2, 3)])
        self.sources = [rules.capture(i) for i in (1, 2, 3)]
        self.archives = [rules.archive(i) for i in (1, 2, 3)]
        self.gates = []
        for source in self.sources:
            source["intake"]["categories"] = [ap.CATEGORY]
        self.archives[0]["installed_paths"] = ["Textures/Shared.dds"]
        self.archives[1]["installed_paths"] = ["textures/shared.DDS/child.dds"]
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.files, self.counters = [], {}
        self.store = ap.Artifacts(self.root, self.files, self.counters, self.policy["caps"],
                                 checkpoint=lambda: None, check=lambda: None)

    def resolve(self, doc, pins=(), prefix="resolve"):
        return ap.resolve_candidates(self.store, doc, self.req,
                                     {"autopilot.conflict." + cid: "keep" for cid in pins}, prefix, stop_on_terminal=False)

    def test_clash_bilateral_tie_and_unrelated_survivor(self):
        doc = self.run_synth()
        a, b, other = doc["candidates"]
        reason = "installed file/folder clash: textures/shared.dds (+0)"
        self.assertEqual(a["conflicts"], [{"candidate": b["id"], "reason": reason}])
        self.assertEqual(b["conflicts"], [{"candidate": a["id"], "reason": reason}])
        self.assertEqual(other["conflicts"], [])
        out = self.resolve(doc)
        self.assertEqual(out["selected"], [other["id"]])
        self.assertEqual([(e["mod"], e["reason"]) for e in out["ledger"]["entries"]],
                         [(a["id"], "TIE_UNPINNED"), (b["id"], "TIE_UNPINNED")])

    def test_overlap_reason_wins_and_bidirectional_clashes_count_unique_keys(self):
        self.archives[0]["installed_paths"] += ["z.dds/child.dds", "a.dds/child.dds"]
        self.archives[1]["installed_paths"] += ["z.dds", "a.dds"]
        rows = self.run_synth()["candidates"]
        self.assertEqual(rows[0]["conflicts"], [{"candidate": rows[1]["id"],
                         "reason": "installed file/folder clash: a.dds (+2)"}])
        for arc in self.archives[:2]:
            arc["installed_paths"] += ["same.dds", "more.dds"]
        rows = self.run_synth()["candidates"]
        reason = "installed path overlap: more.dds (+1)"
        self.assertEqual(rows[0]["conflicts"], [{"candidate": rows[1]["id"], "reason": reason}])
        self.assertEqual(rows[1]["conflicts"], [{"candidate": rows[0]["id"], "reason": reason}])

    def test_packed_folder_side_is_intentional_conservative_superset(self):
        self.archives[1]["bsa"] = [{"name": "Packed.bsa", "version": 105, "files": 1}]
        self.archives[1]["installed_paths"].append("packed.bsa")
        # Only the BSA member supplies this ancestor; archive_facts deliberately
        # flattens it together with loose paths. No new packed-overlap pass.
        rows = self.run_synth()["candidates"]
        self.assertEqual(rows[0]["conflicts"][0]["reason"], "installed file/folder clash: textures/shared.dds (+0)")
        self.assertEqual(self.resolve(self.run_synth())["selected"], ["nexus.3.30"])

    def test_one_owner_pin_keeps_one_both_pins_contradict(self):
        doc = self.run_synth()
        one = self.resolve(doc, ("nexus.1.10",), "one")
        self.assertEqual(one["selected"], ["nexus.1.10", "nexus.3.30"])
        self.assertEqual([(e["mod"], e["reason"]) for e in one["ledger"]["entries"]],
                         [("nexus.2.20", "CONFLICT_WITH_OWNER_PIN")])
        with self.assertRaises(ap.Stop) as caught:
            self.resolve(doc, ("nexus.1.10", "nexus.2.20"), "both")
        self.assertEqual(caught.exception.code, "PINS_CONTRADICT")

    def test_overlap_plus_clash_component_and_inputs_digest_invariant(self):
        base = self.resolve(self.run_synth(), prefix="base")
        self.archives[0]["installed_paths"] = ["unrelated.dds"]
        no_clash = self.resolve(self.run_synth(), prefix="no-clash")
        self.assertEqual(base["ledger"]["inputs_sha256"], no_clash["ledger"]["inputs_sha256"])
        self.assertNotEqual(base["selected"], no_clash["selected"])
        self.archives[0]["installed_paths"] = ["one.dds"]
        self.archives[1]["installed_paths"] = ["one.dds", "two.dds"]
        self.archives[2]["installed_paths"] = ["two.dds/child.dds"]
        connected = self.resolve(self.run_synth(), prefix="connected")
        self.assertEqual(connected["selected"], [])
        self.assertEqual([e["reason"] for e in connected["ledger"]["entries"]], ["TIE_UNPINNED"] * 3)

    def test_exact_reproduction_and_plan_downloads_bootstrap_rebound(self):
        facts, sources = self.inputs()
        args = (rules.raw(facts), sources, self.policy, self.req)
        body = syn.synthesize(*args)
        self.assertEqual(rules.raw(syn.validate_automated(body, *args)), body)
        self.assertTrue(json.loads(body)["candidates"][0]["conflicts"])
        self.store.json("hardware.json", newplan.hardware(), "hardware")
        candidates = [{k: row[k] for k in ("id", "intake", "gate", "archive_facts")} for row in facts["candidates"]]
        requirements = {src["intake"]["id"]: src["nexus_requirements"] for src in self.sources}
        def outcome(*args):
            selected = json.loads(self.store.read("a2/request.json"))["exact_selection"]
            return {"install_order": selected, "selected": [{"id": cid} for cid in selected]}
        # Only the final command is stubbed; both syntheses, conflict resolution
        # and plan_downloads' exact stable() comparison execute for real.
        with mock.patch.object(ap, "default_plugin_slots", return_value={"counts": {"full_plugins": 0, "light_plugins": 0}}), \
                mock.patch.object(ap, "planning_command", return_value="not-dispatched"), \
                mock.patch.object(ap, "planning_outcome", side_effect=outcome):
            out = ap.plan_downloads(self.store, candidates, requirements, self.policy, "2026-10-07", "1.6.1170",
                                    "hardware.json", self.root / "synthetic-game", self.root / "synthetic-target")
        self.assertEqual(out["plan"]["install_order"], ["nexus.3.30"])
        self.assertEqual(self.counters["attempts"], 2)
        first, second = (json.loads(self.store.read(f"a{i}/catalogue.json")) for i in (1, 2))
        self.assertEqual(first["candidates"], second["candidates"])

    def test_reason_limit_and_preexisting_64_partner_whole_synthesis_refusal(self):
        key = "/".join(["a" * 200, "b" * 200, "c" * 200 + ".dds"])
        self.archives[0]["installed_paths"] = [key]
        self.archives[1]["installed_paths"] = [key + "/child.dds"]
        reason = self.run_synth()["candidates"][0]["conflicts"][0]["reason"]
        self.assertEqual(len(reason), 512)
        self.assertTrue(reason.startswith("installed file/folder clash: " + key[:200]))
        self.assertTrue(reason.endswith("... (+0)"))
        self.sources = [rules.capture(i) for i in range(1, 67)]
        self.archives = [rules.archive(i) for i in range(1, 67)]
        self.req["exact_selection"] = sorted(src["intake"]["id"] for src in self.sources)
        for src in self.sources:
            src["intake"]["categories"] = [ap.CATEGORY]
        self.archives[0]["installed_paths"] = ["textures"]
        with self.assertRaises(syn.SynthError) as caught:
            self.run_synth()
        self.assertEqual(caught.exception.code, "AUTOMATED_INPUT_INVALID")

    def test_clashes_use_only_admitted_candidates(self):
        self.archives[1]["inspection"]["verdict"] = "EXCLUDE"
        self.archives[1]["inspection"]["reasons"] = ["CODE_CONTENT"]
        doc = self.run_synth()
        self.assertEqual(doc["catalogue"]["excluded"], [{"id": "nexus.2.20", "code": "CODE_CONTENT"}])
        self.assertTrue(all(not row["conflicts"] for row in doc["candidates"]))

    @unittest.skipUnless(os.name == "nt", "property is for NTFS upcase, not the non-Windows str.upper fallback")
    def test_ntfs_name_key_equality_implies_casefold_for_every_bmp_unit(self):
        groups = {}
        for unit in range(0x10000):
            char = chr(unit)
            key, fold = modops.name_key(char), char.casefold()
            self.assertEqual(groups.setdefault(key, fold), fold, f"U+{unit:04X}")
        self.assertEqual("\u212a".casefold(), "k".casefold())
        self.assertNotEqual(modops.name_key("\u212a"), modops.name_key("k"))


if __name__ == "__main__":
    unittest.main()
