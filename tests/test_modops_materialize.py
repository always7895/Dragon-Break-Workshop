"""materialize-trial-inputs: projection, bounded copier and verifier, journal grammar, managed layout, recovery,
replay and nested-audit propagation. Every trial is installed by the real planner, acquirer and installer from invented
synthetic archives in a temporary folder; no test reads or writes a real MO2 instance, game, profile or save.
"""
import contextlib
import copy
import hashlib
import io
import json
import os
import shutil
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from mo2fixture import modops, run  # noqa: E402
from test_modops_newaudit import AuditFixture, denied, opened, refused_open, reparse  # noqa: E402
from test_modops_newinstall import DLL_FILES, LIB_FILES, ui_files  # noqa: E402
from test_modops_newplan import tree  # noqa: E402


class MaterializeProjectionTests(unittest.TestCase):
    def receipt(self, files):
        mods = []
        for i, (folder, mapping) in enumerate(files.items()):
            mods.append({"id": f"m{i}", "folder": folder,
                         "inventory": {"files": {p: [len(data), hashlib.sha256(data).hexdigest()]
                                                   for p, data in mapping.items()}, "dirs": []}})
        return {"mods": mods, "modlist_priority": list(files)}

    def test_single_and_identical_use_actual_profile_rank_zero(self):
        rec = self.receipt({
            "First": {"meshes/a.hkx": b"same", "Pandora_Engine/mod/A/info.xml": b"<mod/>"},
            "Second": {"meshes/a.hkx": b"same"},
        })
        result = modops.tm_project(rec, ["First", "Second"], 100, 1024)
        self.assertEqual([e["outcome"] for e in result["entries"]], ["IDENTICAL", "SINGLE"])
        identical = next(e for e in result["entries"] if e["dest"] == "meshes/a.hkx")
        self.assertEqual((identical["winner"]["folder"], identical["winner"]["rank"]), ("First", 0))
        self.assertEqual(result["inventory"]["meshes/a.hkx"], [4, hashlib.sha256(b"same").hexdigest()])

    def test_conflicting_and_unknown_scope_paths_fail_closed(self):
        for files in (
            {"A": {"meshes/a.hkx": b"one"}, "B": {"meshes/a.hkx": b"two"}},
            {"A": {"Pandora_Engine/mod/A/native/x.dll": b"payload"}},
            {"A": {"meshes/a.unknown": b"unknown"}},
            {"A": {"Pandora_Engine/other/tool.exe": b"payload"}},
            {"A": {"outside.bsa": b"container"}},
        ):
            with self.subTest(files=files), self.assertRaises(modops.ModopsError):
                rec = self.receipt(files)
                modops.tm_project(rec, list(files), 100, 1024)

    def test_empty_native_directory_is_refused_from_receipt_directory_inventory(self):
        rec = self.receipt({"A": {"meshes/a.hkx": b"data"}})
        rec["mods"][0]["inventory"]["dirs"] = ["Pandora_Engine/mod/Plugin/native"]
        with self.assertRaisesRegex(modops.ModopsError, "native-directory"):
            modops.tm_project(rec, ["A"], 100, 1024)

    def test_excluded_meshes_are_counted_and_not_copied(self):
        rec = self.receipt({"A": {"meshes/a.hkx": b"copy", "meshes/a.dds": b"exclude", "textures/a.dds": b"outside"}})
        result = modops.tm_project(rec, ["A"], 100, 1024)
        self.assertEqual([e["dest"] for e in result["entries"]], ["meshes/a.hkx"])
        self.assertEqual(result["excluded_counts"]["meshes:.dds"], 1)
        self.assertEqual(result["excluded_counts"]["textures"], 1)

    def test_case_different_shared_ancestor_spellings_are_refused(self):
        rec = self.receipt({"A": {"meshes/Actors/a.hkx": b"a", "meshes/actors/b.hkx": b"b"}})
        with self.assertRaisesRegex(modops.ModopsError, "ancestor-spelling"):
            modops.tm_project(rec, ["A"], 100, 1024)

    def test_profile_order_must_match_receipt(self):
        rec = self.receipt({"A": {}, "B": {}})
        with self.assertRaisesRegex(modops.ModopsError, "priority"):
            modops.tm_project(rec, ["B", "A"], 100, 1024)


class MaterializePackedAuditGateTests(unittest.TestCase):
    @staticmethod
    def blocker(folder, rel):
        return (f"container input unresolved: {folder}/{rel}; "
                "archive contents are not inventoried as loose generator inputs")

    def setUp(self):
        self.receipt = {"mods": [
            {"folder": "First", "inventory": {"files": {"fOo.BsA": [0, "0" * 64], "meshes/a.hkx": [0, "0" * 64]}}},
            {"folder": "Second", "inventory": {"files": {"Bar.bsa": [0, "0" * 64]}}},
        ], "modlist_priority": ["First", "Second"]}
        self.nested = modops.StageReport("audit-new-trial")
        self.gi = {"status": "NOT_READY", "blocker_count": 2, "truncated_lists": [],
                   "container_blocker_count": 2, "other_blocker_count": 0,
                   "blockers": [self.blocker("Second", "Bar.bsa"), self.blocker("First", "fOo.BsA")]}
        self.nested.sections["audit"] = {
            "result": "NEEDS_HUMAN",
            "statuses": {"input_integrity": "PASS", "content_integrity": "PASS", "profile": "PASS",
                         "plugin_order": "PASS", "container_layer": "NOT_APPLICABLE", "record_layer": "NOT_ANALYSED"},
            "profile": {"enabled": ["First", "Second"]}, "loose_layer": {"priority": "actual profile"},
            "generation_inputs": self.gi,
        }

    def assert_generation_refused(self, packed_inputs=True):
        with self.assertRaises(modops.ModopsError) as caught:
            modops.tm_audit_gate(self.nested, self.receipt, {}, packed_inputs=packed_inputs)
        self.assertEqual(caught.exception.code, "MATERIALIZE_GENERATION_BLOCKER")

    def use_many_containers(self, *, extra=(), loose=None):
        files = {f"Archive{i:03}.bsa": [0, "0" * 64] for i in range(125)}
        files.update({rel: [0, "0" * 64] for rel in extra})
        self.receipt["mods"][0]["inventory"]["files"] = files
        self.receipt["mods"][1]["inventory"]["files"] = {}
        verified = [{"id": f"m{i}", "folder": mod["folder"], "inventory": mod["inventory"]["files"], "dirs": []}
                    for i, mod in enumerate(self.receipt["mods"])]
        gi, _ = modops.audit_generation_inputs(Path("unused"), verified, loose or {}, [],
                                                self.receipt["modlist_priority"])
        self.gi.clear()
        self.gi.update(gi)
        self.assertEqual(len(self.gi["blockers"]), 100)
        self.assertEqual(self.gi["blocker_count"], self.gi["container_blocker_count"] + self.gi["other_blocker_count"])

    def test_accepts_more_than_100_containers_with_exact_counts_and_truncated_display(self):
        self.use_many_containers()
        self.assertEqual((self.gi["blocker_count"], self.gi["container_blocker_count"], self.gi["other_blocker_count"]),
                         (125, 125, 0))
        self.assertIsNone(modops.tm_audit_gate(self.nested, self.receipt, {}, packed_inputs=True))
        self.assert_generation_refused(packed_inputs=False)

    def test_refuses_unsupported_container_hidden_beyond_display_cap(self):
        for rel in ("zzz.ba2", "zzz.BA2", "zzz/Hidden.bsa", "zzz/Hidden.BSA", "zzz\\Hidden.bsa"):
            with self.subTest(rel=rel):
                self.use_many_containers(extra=(rel,))
                self.assertEqual(self.gi["container_blocker_count"], 126)
                self.assertEqual(self.gi["other_blocker_count"], 0)
                self.assertNotIn(self.blocker("First", rel), self.gi["blockers"])
                self.assert_generation_refused()

    def test_refuses_other_blocker_hidden_beyond_display_cap(self):
        self.use_many_containers(extra=("Pandora_Engine/mod/Code/blob.unknown",))
        self.assertEqual((self.gi["container_blocker_count"], self.gi["other_blocker_count"]), (125, 1))
        self.assertTrue(all(item.startswith("container input unresolved: ") for item in self.gi["blockers"]))
        self.assert_generation_refused()

    def test_accepts_complete_exact_container_set_in_any_order(self):
        for status in ("NOT_APPLICABLE", "NOT_ANALYSED"):
            with self.subTest(container_layer=status):
                self.nested.sections["audit"]["statuses"]["container_layer"] = status
                self.assertIsNone(modops.tm_audit_gate(self.nested, self.receipt, {}, packed_inputs=True))

    def test_refuses_ba2_and_nested_bsa_even_when_in_receipt(self):
        for rel in ("Other.ba2", "Other.BA2", "nested/Other.bsa", "nested/Other.BSA", "nested\\Other.bsa"):
            with self.subTest(rel=rel):
                self.receipt["mods"][0]["inventory"]["files"][rel] = [0, "0" * 64]
                self.gi["blockers"].append(self.blocker("First", rel))
                self.gi.update(blocker_count=3, container_blocker_count=3)
                self.assert_generation_refused()
                self.gi["blockers"].pop()
                del self.receipt["mods"][0]["inventory"]["files"][rel]

    def test_refuses_extra_unrelated_blocker(self):
        self.gi["blockers"].append("duplicate discovered tool code example: Nemesis_Engine/mod/example")
        self.gi.update(blocker_count=3, other_blocker_count=1)
        self.assert_generation_refused()

    def test_refuses_container_count_above_expected_with_truncated_list(self):
        self.gi.update(blocker_count=3, container_blocker_count=3)
        self.assert_generation_refused()

    def test_refuses_missing_expected_container(self):
        self.gi["blockers"].pop()
        self.gi.update(blocker_count=1, container_blocker_count=1)
        self.assert_generation_refused()

    def test_refuses_incomplete_uncapped_blocker_display(self):
        # private-evidence/reviews/p3-cleanup-20261006/TASK.md item 3:
        # exact counts and a unique receipt-bound subset must also have the audit's display length.
        listed = list(self.gi["blockers"])
        for shown in (0, 1):
            with self.subTest(shown=shown):
                self.gi["blockers"] = listed[:shown]
                self.assert_generation_refused()
        self.gi["blockers"] = listed
        self.assertIsNone(modops.tm_audit_gate(self.nested, self.receipt, {}, packed_inputs=True))

    def test_refuses_capped_blocker_display_with_wrong_length(self):
        self.use_many_containers()
        listed = sorted(self.blocker(mod["folder"], rel) for mod in self.receipt["mods"]
                        for rel in mod["inventory"]["files"])
        self.assertEqual(len(listed), self.gi["blocker_count"])
        for shown in (0, modops.AUDIT_SHOWN - 1, modops.AUDIT_SHOWN + 1, len(listed)):
            with self.subTest(shown=shown):
                self.gi["blockers"] = listed[:shown]
                self.assert_generation_refused()
        self.gi["blockers"] = listed[:modops.AUDIT_SHOWN]
        self.assertIsNone(modops.tm_audit_gate(self.nested, self.receipt, {}, packed_inputs=True))

    def test_refuses_inconsistent_total_count(self):
        self.gi["blocker_count"] = 3
        self.assert_generation_refused()

    def test_refuses_duplicate_listed_blockers(self):
        self.gi["blockers"][1] = self.gi["blockers"][0]
        self.assert_generation_refused()

    def test_refuses_missing_or_ill_typed_counts(self):
        for packed in (True, False):
            if not packed:
                for mod in self.receipt["mods"]:
                    mod["inventory"]["files"] = {}
                self.gi.update(blockers=[], blocker_count=0, container_blocker_count=0, other_blocker_count=0)
            for key in ("blocker_count", "container_blocker_count", "other_blocker_count"):
                original = self.gi.pop(key)
                with self.subTest(packed=packed, key=key, missing=True):
                    self.assert_generation_refused(packed)
                for value in (None, str(original), float(original), False, True, [], {}, -1):
                    with self.subTest(packed=packed, key=key, value=value):
                        self.gi[key] = value
                        self.assert_generation_refused(packed)
                self.gi[key] = original

    def test_refuses_missing_or_malformed_truncated_lists_in_both_modes(self):
        for mod in self.receipt["mods"]:
            mod["inventory"]["files"] = {}
        self.gi.update(blockers=[], blocker_count=0, container_blocker_count=0, other_blocker_count=0)
        for packed in (False, True):
            del self.gi["truncated_lists"]
            self.assert_generation_refused(packed)
            for value in (None, "candidate", {}, [1], [[]], ["unknown"], ["candidate", "candidate"],
                          ["discovery", "candidate"]):
                with self.subTest(packed=packed, value=value):
                    self.gi["truncated_lists"] = value
                    self.assert_generation_refused(packed)
            self.gi["truncated_lists"] = []

    def test_refuses_blocker_not_exactly_bound_to_receipt_file(self):
        original = self.gi["blockers"][0]
        for blocker in (self.blocker("Unknown", "Bar.bsa"), self.blocker("First", "Bar.bsa"),
                        self.blocker("Second", "Missing.bsa"), self.blocker("Second", "bar.bsa"),
                        self.blocker("First", "meshes/a.hkx"), original + " extra", original.split(";")[0]):
            with self.subTest(blocker=blocker):
                self.gi["blockers"][0] = blocker
                self.assert_generation_refused()

    def test_refuses_malformed_blocker_list(self):
        for listed in (None, "not a list", [[], {}]):
            with self.subTest(listed=listed):
                self.gi["blockers"] = listed
                self.assert_generation_refused()

    def test_refuses_non_not_ready_generation_status(self):
        self.gi["status"] = "READY"
        self.assert_generation_refused()

    def test_flag_absent_still_refuses_container_blockers(self):
        self.assert_generation_refused(packed_inputs=False)

    def test_no_containers_and_zero_blockers_pass_in_both_modes(self):
        for mod in self.receipt["mods"]:
            mod["inventory"]["files"] = {}
        self.gi.update(blockers=[], blocker_count=0, container_blocker_count=0, other_blocker_count=0)
        for packed_inputs in (False, True):
            with self.subTest(packed_inputs=packed_inputs):
                self.assertIsNone(modops.tm_audit_gate(self.nested, self.receipt, {}, packed_inputs=packed_inputs))

    def test_flag_absent_zero_blockers_requires_exact_count_fields(self):
        self.gi.update(blockers=[], blocker_count=0)
        del self.gi["container_blocker_count"]
        del self.gi["other_blocker_count"]
        self.assert_generation_refused(packed_inputs=False)
        self.assert_generation_refused()

    def test_more_than_100_candidates_without_collisions_pass_in_both_modes(self):
        for packed in (False, True):
            with self.subTest(packed=packed):
                files = {f"meshes/{n:03}.hkx": [1, "0" * 64] for n in range(125)}
                if packed:
                    files["Foo.bsa"] = [0, "0" * 64]
                self.receipt["mods"][0]["inventory"]["files"] = files
                self.receipt["mods"][1]["inventory"]["files"] = {}
                verified = [{"id": "first", "folder": "First", "inventory": files, "dirs": []}]
                gi, _ = modops.audit_generation_inputs(Path("unused"), verified, {}, [], ["First", "Second"])
                self.gi.clear()
                self.gi.update(gi)
                self.assertEqual((gi["input_candidate_count"], len(gi["input_candidates"])), (125, 100))
                self.assertEqual(gi["truncated_lists"], ["candidate"])
                self.assertEqual((gi["blocker_count"], gi["container_blocker_count"], gi["other_blocker_count"]),
                                 (int(packed), int(packed), 0))
                self.assertIsNone(modops.tm_audit_gate(self.nested, self.receipt, {}, packed_inputs=packed))

    def test_hidden_out_of_scope_candidate_collision_is_a_per_item_blocker_in_both_modes(self):
        # A real overlap beyond the actual display cap, not a fabricated truncation flag.
        common = {f"aaa/{n:05}.txt": [1, "0" * 64] for n in range(modops.AUDIT_OVERLAPS)}
        path = "zzz/walk.hkx"
        self.assertFalse(modops.tm_path_intersects_scope(modops.ni_key(path.split("/"))))
        verified = []
        for i, mod in enumerate(self.receipt["mods"]):
            mod["inventory"]["files"] = common | {path: [1, str(i) * 64]}
            verified.append({"id": str(i), "folder": mod["folder"], "inventory": mod["inventory"]["files"], "dirs": []})
        sections = []
        for cap in (modops.AUDIT_OVERLAPS, modops.AUDIT_OVERLAPS + 1):
            with mock.patch.object(modops, "AUDIT_OVERLAPS", cap), mock.patch.object(modops, "report", return_value=modops.StageReport("test")):
                loose = modops.audit_loose(verified, {"0": set(), "1": set()}, modops._AuditNotes())
            self.assertEqual(loose["overlaps"], len(common) + 1)
            self.assertEqual(loose["listed_all"], cap > len(common))
            self.assertEqual(any(row["path"] == path for row in loose["entries"]), cap > len(common))
            gi, _ = modops.audit_generation_inputs(Path("unused"), verified, loose, [], ["First", "Second"])
            self.assertEqual(gi["loose_input_collisions"], [{"path": path, "outcome": "DIFFERS", "providers": ["First", "Second"]}])
            self.assertEqual(gi["loose_input_collision_count"], 1)
            self.assertEqual(gi["blockers"], [f"differing loose generator-input collision unresolved: {path}"])
            self.assertEqual((gi["blocker_count"], gi["container_blocker_count"], gi["other_blocker_count"]), (1, 0, 1))
            self.assertEqual(gi["truncated_lists"], [])
            self.gi.clear()
            self.gi.update(gi)
            for packed in (False, True):
                self.assert_generation_refused(packed)
            sections.append(gi)
        self.assertEqual(sections[0], sections[1])

    def use_loose_files(self, first, second):
        self.gi.update(blockers=[], blocker_count=0, container_blocker_count=0, other_blocker_count=0,
                       truncated_lists=[])
        self.nested.findings.clear()
        self.nested.human_actions.clear()
        for mod, files in zip(self.receipt["mods"], (first, second)):
            mod["inventory"] = {"files": files, "dirs": []}
        return [{"id": str(i), "folder": mod["folder"], "inventory": mod["inventory"]["files"],
                 "dirs": mod["inventory"]["dirs"]} for i, mod in enumerate(self.receipt["mods"])]

    def assert_audit_code_refused(self, packed):
        with self.assertRaises(modops.ModopsError) as caught:
            modops.tm_audit_gate(self.nested, self.receipt, {}, packed_inputs=packed)
        self.assertEqual(caught.exception.code, "MATERIALIZE_AUDIT_CODE")

    def test_accepts_excluded_mesh_differences_in_both_modes(self):
        # Deliberate reversal of test_human_action_still_refuses_excluded_mesh_differences_in_both_modes:
        # private-evidence/reviews/overlap-relevance-d2-20261006/PLAN-R2.md P3-2 supersedes D1's refusal.
        # Excluded providers cannot change projected bytes; generator relevance remains unqualified.
        for path in ("meshes/excluded.nif", "MESHES/A.NIF", "meshes/a.dds", "meshes/a.tri",
                     "meshes/a.egm", "meshes/a.btr", "meshes/a.bto"):
            for channel in ("findings", "human_actions"):
                self.use_loose_files({path: [1, "0" * 64]}, {path: [1, "1" * 64]})
                getattr(self.nested, channel).append({"code": "AUDIT_LOOSE_DIFFERS", "severity": "warn"})
                for packed in (False, True):
                    with self.subTest(path=path, channel=channel, packed=packed):
                        self.assertIsNone(modops.tm_audit_gate(self.nested, self.receipt, {}, packed_inputs=packed))

    def test_refuses_differing_copy_refuse_and_root_ancestor_keys_in_both_modes(self):
        for path in ("meshes/x.hkx", "meshes/x.txt", "meshes/x.json", "meshes/x.xml", "meshes/x.ini",
                     "meshes/x.unknown", "meshes", "Nemesis_Engine", "Nemesis_Engine/x.txt"):
            for channel in ("findings", "human_actions"):
                self.use_loose_files({path: [1, "0" * 64]}, {path: [1, "1" * 64]})
                # Zero candidate blockers isolate the gate's independent receipt-derived refusal.
                getattr(self.nested, channel).append({"code": "AUDIT_LOOSE_DIFFERS", "severity": "warn"})
                for packed in (False, True):
                    with self.subTest(path=path, channel=channel, packed=packed):
                        self.assert_audit_code_refused(packed)

    def test_excluded_difference_does_not_hide_relevant_difference(self):
        for path in ("meshes/x.hkx", "meshes/x.txt"):
            for channel in ("findings", "human_actions"):
                self.use_loose_files(*({"meshes/a.nif": [1, str(i) * 64], path: [1, str(i) * 64]} for i in range(2)))
                getattr(self.nested, channel).append({"code": "AUDIT_LOOSE_DIFFERS", "severity": "warn"})
                for packed in (False, True):
                    with self.subTest(path=path, channel=channel, packed=packed):
                        self.assert_audit_code_refused(packed)

    def test_differing_top_level_bsa_is_relevant_in_packed_mode(self):
        for channel in ("findings", "human_actions"):
            verified = self.use_loose_files({"Foo.bsa": [1, "0" * 64]}, {"Foo.bsa": [1, "1" * 64]})
            gi, _ = modops.audit_generation_inputs(Path("unused"), verified, {}, [], ["First", "Second"])
            self.gi.update(gi)
            self.assertEqual((gi["container_blocker_count"], gi["other_blocker_count"]), (2, 0))
            getattr(self.nested, channel).append({"code": "AUDIT_LOOSE_DIFFERS", "severity": "warn"})
            with self.subTest(channel=channel):
                self.assert_audit_code_refused(True)

    def test_excluded_file_folder_clash_keeps_conservative_refusal(self):
        for channel in ("findings", "human_actions"):
            self.use_loose_files({"meshes/a.nif": [1, "0" * 64]}, {})
            self.receipt["mods"][1]["inventory"]["dirs"] = ["meshes/a.nif"]
            getattr(self.nested, channel).append({"code": "AUDIT_LOOSE_FILE_FOLDER_CLASH", "severity": "warn"})
            for packed in (False, True):
                with self.subTest(channel=channel, packed=packed):
                    self.assert_audit_code_refused(packed)

    def test_overlap_code_without_corresponding_receipt_paths_still_refuses(self):
        for code in ("AUDIT_LOOSE_DIFFERS", "AUDIT_LOOSE_FILE_FOLDER_CLASH"):
            for channel in ("findings", "human_actions"):
                self.use_loose_files({}, {})
                getattr(self.nested, channel).append({"code": code, "severity": "warn"})
                for packed in (False, True):
                    with self.subTest(code=code, channel=channel, packed=packed):
                        self.assert_audit_code_refused(packed)

    def test_truncation_checks_both_complete_sets_without_other_signals(self):
        for case in ("excluded", "identical", "relevant", "clash"):
            for channel in ("findings", "human_actions"):
                path = "meshes/a.txt" if case == "relevant" else "meshes/a.nif"
                self.use_loose_files({path: [1, "0" * 64]},
                                     {} if case == "clash" else {path: [1, ("0" if case == "identical" else "1") * 64]})
                if case == "clash":
                    self.receipt["mods"][1]["inventory"]["dirs"] = [path]
                getattr(self.nested, channel).append({"code": "AUDIT_OVERLAPS_TRUNCATED", "severity": "warn"})
                for packed in (False, True):
                    with self.subTest(case=case, channel=channel, packed=packed):
                        if case in ("relevant", "clash"):
                            self.assert_audit_code_refused(packed)
                        else:
                            self.assertIsNone(modops.tm_audit_gate(self.nested, self.receipt, {}, packed_inputs=packed))

    def test_real_truncated_audit_uses_hidden_differences_and_accepts_all_identical(self):
        for case, path in (("relevant", "meshes/hidden.txt"), ("excluded", "meshes/hidden.nif"),
                           ("identical", "meshes/hidden.txt")):
            common = {"aaa/identical.txt": [1, "0" * 64]}
            verified = self.use_loose_files(common | {path: [1, "0" * 64]},
                                           common | {path: [1, ("0" if case == "identical" else "1") * 64]})
            with mock.patch.object(modops, "AUDIT_OVERLAPS", 1), mock.patch.object(modops, "report", return_value=self.nested):
                notes = modops._AuditNotes()
                loose = modops.audit_loose(verified, {"0": set(), "1": set()}, notes)
                notes.close()
            self.assertEqual(loose["overlaps"], 2)
            self.assertFalse(loose["listed_all"])
            self.assertEqual([row["path"] for row in loose["entries"]], ["aaa/identical.txt"])
            self.assertIn("AUDIT_OVERLAPS_TRUNCATED", [row["code"] for row in self.nested.findings])
            self.assertEqual(loose["differing"], int(case != "identical"))
            self.assertEqual(bool(self.nested.human_actions), case != "identical")
            gi, _ = modops.audit_generation_inputs(Path("unused"), verified, loose, [], ["First", "Second"])
            self.gi.update(gi)
            self.assertEqual((gi["blocker_count"], gi["other_blocker_count"]), (0, 0))
            for packed in (False, True):
                with self.subTest(case=case, packed=packed):
                    if case == "relevant":
                        self.assert_audit_code_refused(packed)
                    else:
                        self.assertIsNone(modops.tm_audit_gate(self.nested, self.receipt, {}, packed_inputs=packed))

    def test_excluded_animationdata_candidate_difference_remains_a_generation_blocker(self):
        path = "meshes/animationdata/x.nif"
        verified = self.use_loose_files({path: [1, "0" * 64]}, {path: [1, "1" * 64]})
        with mock.patch.object(modops, "report", return_value=self.nested):
            notes = modops._AuditNotes()
            loose = modops.audit_loose(verified, {"0": set(), "1": set()}, notes)
            notes.close()
        gi, _ = modops.audit_generation_inputs(Path("unused"), verified, loose, [], ["First", "Second"])
        self.gi.update(gi)
        self.assertEqual((gi["blocker_count"], gi["container_blocker_count"], gi["other_blocker_count"]), (1, 0, 1))
        self.assertEqual(gi["blockers"], [f"differing loose generator-input collision unresolved: {path}"])
        for packed in (False, True):
            with self.subTest(packed=packed):
                self.assert_generation_refused(packed)

    def test_real_notes_truncation_accepts_more_than_100_excluded_differences_in_both_modes(self):
        # R3 corrects P3-5: _AuditNotes.close emits a subject-bound truncation warning.
        # private-evidence/reviews/overlap-relevance-d2-20261006/PLAN-R3.md
        count = 125
        self.assertGreater(count, modops.AUDIT_SHOWN)
        verified = self.use_loose_files(*({f"meshes/{n:03}.nif": [1, str(i) * 64] for n in range(count)}
                                         for i in range(2)))
        with mock.patch.object(modops, "report", return_value=self.nested):
            notes = modops._AuditNotes()
            loose = modops.audit_loose(verified, {"0": set(), "1": set()}, notes)
            counts = notes.close()
        self.assertEqual(counts, {"AUDIT_LOOSE_DIFFERS": count})
        self.assertEqual(loose["differing"], count)
        notice, = [row for row in self.nested.findings if row["code"] == "AUDIT_FINDINGS_TRUNCATED"]
        self.assertEqual((notice["severity"], notice["subject"]), ("warn", "AUDIT_LOOSE_DIFFERS"))
        self.assertEqual(sum(row["code"] == "AUDIT_LOOSE_DIFFERS" for row in self.nested.findings), modops.AUDIT_SHOWN)
        self.assertEqual([row["code"] for row in self.nested.human_actions], ["AUDIT_LOOSE_DIFFERS"])
        gi, _ = modops.audit_generation_inputs(Path("unused"), verified, loose, [], ["First", "Second"])
        self.gi.update(gi)
        self.assertEqual((gi["blocker_count"], gi["other_blocker_count"]), (0, 0))
        for packed in (False, True):
            with self.subTest(packed=packed):
                self.assertIsNone(modops.tm_audit_gate(self.nested, self.receipt, {}, packed_inputs=packed))

    def test_findings_truncation_requires_the_subjects_complete_receipt_proof(self):
        for subject, path, accepted in (
            ("AUDIT_LOOSE_DIFFERS", "meshes/a.nif", True),
            ("AUDIT_LOOSE_DIFFERS", "meshes/hidden.txt", False),
            ("AUDIT_LOOSE_DIFFERS", None, False),
            ("AUDIT_LOOSE_FILE_FOLDER_CLASH", "textures/a.dds", True),
            ("AUDIT_LOOSE_FILE_FOLDER_CLASH", "meshes/a.nif", False),
            ("AUDIT_LOOSE_FILE_FOLDER_CLASH", None, False),
        ):
            for channel in ("findings", "human_actions"):
                first = {path: [1, "0" * 64]} if path else {}
                second = {path: [1, "1" * 64]} if path and subject == "AUDIT_LOOSE_DIFFERS" else {}
                self.use_loose_files(first, second)
                if path and subject == "AUDIT_LOOSE_FILE_FOLDER_CLASH":
                    self.receipt["mods"][1]["inventory"]["dirs"] = [path]
                # Isolate the emitted notice shape: displayed findings/actions cannot establish this proof.
                getattr(self.nested, channel).append({"code": "AUDIT_FINDINGS_TRUNCATED", "severity": "warn",
                                                      "subject": subject, "detail": "125 findings, the first 100 are listed"})
                for packed in (False, True):
                    with self.subTest(subject=subject, path=path, channel=channel, packed=packed):
                        if accepted:
                            self.assertIsNone(modops.tm_audit_gate(self.nested, self.receipt, {}, packed_inputs=packed))
                        else:
                            self.assert_audit_code_refused(packed)

    def test_findings_truncation_refuses_other_or_ill_typed_subjects(self):
        for subject in ("AUDIT_RECORDS_NOT_ANALYSED", "AUDIT_META_REWRITTEN", "AUDIT_OVERLAPS_TRUNCATED",
                        "AUDIT_FINDINGS_TRUNCATED", "FUTURE_CODE", "", None, True, 1, [], {}):
            for channel in ("findings", "human_actions"):
                self.use_loose_files({"meshes/a.nif": [1, "0" * 64]}, {"meshes/a.nif": [1, "1" * 64]})
                getattr(self.nested, channel).append({"code": "AUDIT_FINDINGS_TRUNCATED", "severity": "warn", "subject": subject})
                for packed in (False, True):
                    with self.subTest(subject=subject, channel=channel, packed=packed):
                        self.assert_audit_code_refused(packed)

    def test_findings_truncation_is_not_an_overlap_display_waiver(self):
        self.use_loose_files({}, {})
        self.nested.findings.append({"code": "AUDIT_FINDINGS_TRUNCATED", "severity": "warn"})
        for packed in (False, True):
            with self.subTest(packed=packed):
                self.assert_audit_code_refused(packed)

    def test_collision_paths_normalize_single_backslashes_in_files_and_directories(self):
        self.receipt["mods"][0]["inventory"] = {"files": {"meshes\\a.hkx": [1, "0" * 64], "meshes\\clash": [1, "0" * 64]}, "dirs": []}
        self.receipt["mods"][1]["inventory"] = {"files": {"meshes/a.hkx": [1, "1" * 64]}, "dirs": ["meshes\\clash"]}
        self.assertEqual(modops.tm_audit_collision_paths(self.receipt), {
            "differs": {modops.ni_key(["meshes", "a.hkx"])}, "clash": {modops.ni_key(["meshes", "clash"])}})


class MaterializeNestedAuditTests(AuditFixture):
    def test_nested_audit_is_the_qualified_audit_path_and_classifies_failures_closed(self):
        from test_modops_newinstall import ui_files
        ui = ui_files()
        del ui["UI Mod/core/UI.esp"]
        ui["UI Mod/core/ui-readme.txt"] = b"no plugin"
        self.installed(archives={"ex.lib": ("ex.lib-1.0.0.zip", self.archives["ex.lib"][1]),
                                 "ex.ui": ("ex.ui-1.0.0.zip", ui),
                                 "ex.dll": self.archives["ex.dll"]})
        args = type("Args", (), {"target_mo2": str(self.mo2), "receipt": str(self.receipt), "plan": str(self.dir / "plan.json"),
                                  "candidates": str(self.dir / "c.json"), "max_files": 2_000_000, "max_hash_mib": 1_048_576,
                                  "max_copy_mib": 1_048_576, "min_free_mib": 0, "out_root": str(self.dir / "materialized")})()
        outer = modops.StageReport("materialize-phase1-test")
        modops._REPORTS.append(outer)
        try:
            with mock.patch.object(modops, "require_tools_closed"):
                nested, doc, receipt, projection = modops.tm_nested_audit(args)
        finally:
            modops._REPORTS.pop()
        self.assertEqual(doc["statuses"]["content_integrity"], "PASS")
        self.assertEqual(receipt["modlist_priority"], doc["profile"]["enabled"])
        self.assertEqual(projection["scope"], modops.TM_SCOPE)
        self.assertIn("audit", outer.sections["materializer"]["audit"]["sections"])
        nested.findings.append({"code": "FUTURE_UNKNOWN_AUDIT_CODE", "severity": "warn", "text": "synthetic"})
        with self.assertRaisesRegex(modops.ModopsError, "FUTURE_UNKNOWN_AUDIT_CODE"):
            modops.tm_audit_gate(nested, receipt, projection)

    def test_cli_check_execute_and_exact_replay(self):
        from test_modops_newinstall import ui_files
        ui = ui_files()
        del ui["UI Mod/core/UI.esp"]
        ui["UI Mod/core/ui-readme.txt"] = b"no plugin"
        dll_name, dll_files = self.archives["ex.dll"]
        dll_files = dict(dll_files)
        dll_files["meshes/actors/character/behaviors/phase2.hkx"] = b"synthetic behavior"
        self.installed(archives={"ex.lib": self.archives["ex.lib"], "ex.ui": ("ex.ui-1.0.0.zip", ui),
                                 "ex.dll": (dll_name, dll_files)})
        target_before = {p.relative_to(self.mo2).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                         for p in self.mo2.rglob("*") if p.is_file()}
        out_root = self.dir / "private-inputs"
        attempt_count_after_commit = None
        committed_receipt = None
        for execute in (False, True, True):
            label = "first" if not execute else ("execute" if not (out_root / "SKYRIM-MODOPS-TRIAL-INPUTS").exists() else "replay")
            report_path = self.dir / "ev" / f"materialize-{label}.json"
            argv = ["--report", str(report_path), "materialize-trial-inputs", "--target-mo2", str(self.mo2),
                    "--receipt", str(self.receipt), "--out-root", str(out_root), "--max-copy-mib", "128",
                    "--max-hash-mib", "1024", "--min-free-mib", "0"]
            if execute:
                argv.append("--execute")
            with (contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()),
                  mock.patch.object(modops, "require_tools_closed")):
                code = run(argv)
            self.assertEqual(code, 0, report_path.read_text(encoding="utf-8") if report_path.exists() else "no report")
            report = json.loads(report_path.read_text(encoding="utf-8"))
            if not execute:
                self.assertEqual(report["status"], "SKIPPED")
                self.assertFalse(out_root.exists())
            else:
                self.assertIn(report["status"], ("PASS", "SKIPPED"))
                receipt = report.get("materializer", {}).get("receipt", {})
                self.assertEqual((receipt.get("status"), receipt.get("generation_ready"), receipt.get("runtime_ready"),
                                  receipt.get("accepted"), receipt.get("authorizes_generation")),
                                 ("COMPLETE", False, False, False, False))
                self.assertEqual(receipt.get("source_exclusivity"), "NOT_ESTABLISHED")
                self.assertEqual((out_root / "SKYRIM-MODOPS-TRIAL-INPUTS").read_bytes(), modops.TM_MARKER)
                self.assertFalse((out_root / modops.TM_LOCK_NAME).exists())
                ident = f"{receipt['identity']['install_id']}-{receipt['mid']}"
                state_dir = out_root / modops.TM_STATE_NAME / ident
                attempts = sorted(p.name for p in state_dir.iterdir() if p.is_dir())
                if label == "execute":
                    attempt_count_after_commit = len(attempts)
                    committed_receipt = receipt
                    final = out_root / ident
                    proof = modops.tm_verify_tree(final, receipt["destination"]["inventory"], [1 << 30])
                    self.assertEqual(proof["files"], receipt["destination"]["inventory"])
                else:
                    self.assertEqual(len(attempts), attempt_count_after_commit)
                    self.assertEqual(receipt, committed_receipt)
        ident = f"{committed_receipt['identity']['install_id']}-{committed_receipt['mid']}"
        final = out_root / ident
        rel = next(iter(committed_receipt["destination"]["inventory"]))
        victim = final.joinpath(*rel.split("/"))
        original = victim.read_bytes()
        victim.write_bytes(original + b"tamper")
        report_path = self.dir / "ev" / "tampered-replay.json"
        argv = ["--report", str(report_path), "materialize-trial-inputs", "--target-mo2", str(self.mo2),
                "--receipt", str(self.receipt), "--out-root", str(out_root), "--max-copy-mib", "128",
                "--max-hash-mib", "1024", "--min-free-mib", "0", "--execute"]
        with (contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()),
              mock.patch.object(modops, "require_tools_closed")):
            self.assertEqual(run(argv), 1)
        self.assertEqual(victim.read_bytes(), original + b"tamper")  # replay refuses; it never repairs committed bytes
        self.assertIn("MATERIALIZE_REPLAY_MISMATCH", [f["code"] for f in json.loads(report_path.read_text())["findings"]])
        target_after = {p.relative_to(self.mo2).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                        for p in self.mo2.rglob("*") if p.is_file()}
        self.assertEqual(target_after, target_before)

    def test_injected_postcopy_failure_rolls_back_only_ledger_owned_stage(self):
        from test_modops_newinstall import ui_files
        ui = ui_files()
        del ui["UI Mod/core/UI.esp"]
        ui["UI Mod/core/ui-readme.txt"] = b"no plugin"
        dll_name, dll_files = self.archives["ex.dll"]
        dll_files = dict(dll_files)
        dll_files["meshes/actors/character/behaviors/phase2.hkx"] = b"synthetic behavior"
        self.installed(archives={"ex.lib": self.archives["ex.lib"], "ex.ui": ("ex.ui-1.0.0.zip", ui),
                                 "ex.dll": (dll_name, dll_files)})
        out_root, rp = self.dir / "private-inputs", self.dir / "ev" / "failed.json"
        argv = ["--report", str(rp), "materialize-trial-inputs", "--target-mo2", str(self.mo2), "--receipt", str(self.receipt),
                "--out-root", str(out_root), "--max-copy-mib", "128", "--max-hash-mib", "1024", "--min-free-mib", "0", "--execute"]
        real_copy = modops.tm_copy_bounded
        def copy_then_fail(*args, **kwargs):
            real_copy(*args, **kwargs)
            raise modops.ModopsError("SYNTHETIC_COPY_FAILURE", "injected after owned copy")
        with (contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()),
              mock.patch.object(modops, "tm_copy_bounded", side_effect=copy_then_fail),
              mock.patch.object(modops, "require_tools_closed")):
            code = run(argv)
        self.assertEqual(code, 1)
        rep = json.loads(rp.read_text(encoding="utf-8"))
        self.assertEqual(rep["status"], "FAIL")
        self.assertFalse(any(p.is_dir() and modops.TM_TOP_ID.fullmatch(p.name) for p in out_root.iterdir()))
        state_dirs = list((out_root / modops.TM_STATE_NAME).glob("*"))
        attempt_dirs = [a for d in state_dirs for a in d.glob("attempt-*")]
        self.assertEqual(len(attempt_dirs), 1)
        events = [json.loads(line) for line in (attempt_dirs[0] / "journal.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(events[-1]["event"], "ROLLED_BACK")
        self.assertFalse((attempt_dirs[0] / "stage").exists())

    def test_receipt_write_failure_takes_back_verified_precommit_output(self):
        from test_modops_newinstall import ui_files
        ui = ui_files(); del ui["UI Mod/core/UI.esp"]; ui["UI Mod/core/ui-readme.txt"] = b"no plugin"
        dll_name, dll_files = self.archives["ex.dll"]; dll_files = dict(dll_files)
        dll_files["meshes/actors/character/behaviors/receipt-fail.hkx"] = b"synthetic"
        self.installed(archives={"ex.lib": self.archives["ex.lib"], "ex.ui": ("ex.ui-1.0.0.zip", ui),
                                 "ex.dll": (dll_name, dll_files)})
        out_root, rp = self.dir / "private-inputs", self.dir / "ev" / "receipt-fail.json"
        argv = ["--report", str(rp), "materialize-trial-inputs", "--target-mo2", str(self.mo2), "--receipt", str(self.receipt),
                "--out-root", str(out_root), "--max-copy-mib", "128", "--max-hash-mib", "1024", "--min-free-mib", "0", "--execute"]
        real_write = modops.tm_write_new
        def fail_receipt(path, data, pins):
            if path.name == "receipt.json":
                raise modops.ModopsError("SYNTHETIC_RECEIPT_WRITE", "fault at commit point")
            return real_write(path, data, pins)
        with (contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()),
              mock.patch.object(modops, "tm_write_new", side_effect=fail_receipt),
              mock.patch.object(modops, "require_tools_closed")):
            self.assertEqual(run(argv), 1)
        rep = json.loads(rp.read_text(encoding="utf-8"))
        ident = rep["materializer"]["identity"]
        mid = rep["materializer"]["mid"]
        self.assertFalse((out_root / f"{ident['install_id']}-{mid}").exists())
        attempt = next((out_root / modops.TM_STATE_NAME / f"{ident['install_id']}-{mid}").glob("attempt-*"))
        events = [json.loads(line) for line in (attempt / "journal.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(events[-1]["event"], "ROLLED_BACK")

    def test_commit_point_receipt_survives_missing_committed_event_and_replays(self):
        from test_modops_newinstall import ui_files
        ui = ui_files(); del ui["UI Mod/core/UI.esp"]; ui["UI Mod/core/ui-readme.txt"] = b"no plugin"
        dll_name, dll_files = self.archives["ex.dll"]; dll_files = dict(dll_files)
        dll_files["meshes/actors/character/behaviors/commit.hkx"] = b"synthetic"
        self.installed(archives={"ex.lib": self.archives["ex.lib"], "ex.ui": ("ex.ui-1.0.0.zip", ui),
                                 "ex.dll": (dll_name, dll_files)})
        out_root = self.dir / "private-inputs"
        def run_cmd(name):
            rp = self.dir / "ev" / (name + ".json")
            argv = ["--report", str(rp), "materialize-trial-inputs", "--target-mo2", str(self.mo2), "--receipt", str(self.receipt),
                    "--out-root", str(out_root), "--max-copy-mib", "128", "--max-hash-mib", "1024", "--min-free-mib", "0", "--execute"]
            with (contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()),
                  mock.patch.object(modops, "require_tools_closed")):
                code = run(argv)
            return code, json.loads(rp.read_text(encoding="utf-8"))
        append = modops.tm_journal_append
        def fail_committed(path, event, pins, create_new=False):
            if event["event"] == "COMMITTED":
                raise modops.ModopsError("SYNTHETIC_AFTER_COMMIT", "interrupt after receipt")
            return append(path, event, pins, create_new)
        with mock.patch.object(modops, "tm_journal_append", side_effect=fail_committed):
            code, first = run_cmd("after-commit")
        self.assertEqual(code, 0)
        self.assertTrue(first["materializer"]["receipt"]["accepted"] is False)
        attempt = next((out_root / modops.TM_STATE_NAME / f"{first['materializer']['identity']['install_id']}-{first['materializer']['mid']}").glob("attempt-*"))
        events = [json.loads(line) for line in (attempt / "journal.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(events[-1]["event"], "VERIFIED")
        code, replay = run_cmd("after-commit-replay")
        self.assertEqual(code, 0)
        self.assertEqual(replay["materializer"]["receipt"], first["materializer"]["receipt"])

    def test_unproven_retained_rollback_blocks_replay_without_deletion(self):
        from test_modops_newinstall import ui_files
        ui = ui_files(); del ui["UI Mod/core/UI.esp"]; ui["UI Mod/core/ui-readme.txt"] = b"no plugin"
        dll_name, dll_files = self.archives["ex.dll"]; dll_files = dict(dll_files)
        dll_files["meshes/actors/character/behaviors/rollback.hkx"] = b"synthetic rollback payload"
        self.installed(archives={"ex.lib": self.archives["ex.lib"], "ex.ui": ("ex.ui-1.0.0.zip", ui),
                                 "ex.dll": (dll_name, dll_files)})
        out_root = self.dir / "private-inputs"
        rp = self.dir / "ev" / "retained.json"
        argv = ["--report", str(rp), "materialize-trial-inputs", "--target-mo2", str(self.mo2), "--receipt", str(self.receipt),
                "--out-root", str(out_root), "--max-copy-mib", "128", "--max-hash-mib", "1024", "--min-free-mib", "0", "--execute"]
        real_verify = modops.tm_verify_tree
        calls = [0]
        def fail_second_rollback_verification(root, expected, budget, *args, **kwargs):
            if Path(root).name == "published":
                calls[0] += 1
                if calls[0] == 1:
                    raise modops.ModopsError("INJECTED_VERIFY_BUDGET", "not enough second-pass budget")
            return real_verify(root, expected, budget, *args, **kwargs)
        original_write = modops.tm_write_new
        def fail_receipt_write(path, data, pins):
            if path.name == "receipt.json":
                raise modops.ModopsError("SYNTHETIC_RECEIPT", "receipt write fault")
            return original_write(path, data, pins)
        with (contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()),
              mock.patch.object(modops, "tm_write_new", side_effect=fail_receipt_write),
              mock.patch.object(modops, "tm_verify_tree", side_effect=fail_second_rollback_verification),
              mock.patch.object(modops, "require_tools_closed")):
            self.assertEqual(run(argv), 5)
        state_dir = next((out_root / modops.TM_STATE_NAME).glob("*"))
        attempt = next(state_dir.glob("attempt-*"))
        retained = attempt / "rollback" / "published"
        self.assertTrue(retained.is_dir())
        before = sorted((p.relative_to(retained).as_posix(), hashlib.sha256(p.read_bytes()).hexdigest())
                        for p in retained.rglob("*") if p.is_file())
        retry_report = self.dir / "ev" / "retained-retry.json"
        retry = ["--report", str(retry_report), "materialize-trial-inputs", "--target-mo2", str(self.mo2), "--receipt", str(self.receipt),
                 "--out-root", str(out_root), "--max-copy-mib", "128", "--max-hash-mib", "1024", "--min-free-mib", "0", "--execute"]
        with (contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()),
              mock.patch.object(modops, "require_tools_closed")):
            self.assertEqual(run(retry), 5)
        after = sorted((p.relative_to(retained).as_posix(), hashlib.sha256(p.read_bytes()).hexdigest())
                       for p in retained.rglob("*") if p.is_file())
        self.assertEqual(after, before)
        self.assertEqual(json.loads(retry_report.read_text(encoding="utf-8"))["status"], "ROLLBACK_FAILED")

    def test_published_precommit_crash_is_boundedly_recovered_on_retry(self):
        from test_modops_newinstall import ui_files
        ui = ui_files(); del ui["UI Mod/core/UI.esp"]; ui["UI Mod/core/ui-readme.txt"] = b"no plugin"
        dll_name, dll_files = self.archives["ex.dll"]; dll_files = dict(dll_files)
        dll_files["meshes/actors/character/behaviors/recover.hkx"] = b"synthetic"
        self.installed(archives={"ex.lib": self.archives["ex.lib"], "ex.ui": ("ex.ui-1.0.0.zip", ui),
                                 "ex.dll": (dll_name, dll_files)})
        out_root = self.dir / "private-inputs"
        check_report = self.dir / "ev" / "recovery-check.json"
        check_args = ["--report", str(check_report), "materialize-trial-inputs", "--target-mo2", str(self.mo2),
                      "--receipt", str(self.receipt), "--out-root", str(out_root), "--max-copy-mib", "128",
                      "--max-hash-mib", "1024", "--min-free-mib", "0"]
        with (contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()),
              mock.patch.object(modops, "require_tools_closed")):
            self.assertEqual(run(check_args), 0)
        preflight = json.loads(check_report.read_text(encoding="utf-8"))["materializer"]
        identity, mid, projection = preflight["identity"], preflight["mid"], preflight["projection"]
        out_root.mkdir()
        (out_root / modops.TM_MARKER_NAME).write_bytes(modops.TM_MARKER)
        ident = f"{identity['install_id']}-{mid}"
        state_dir, attempt_dir, final = out_root / modops.TM_STATE_NAME / ident, None, out_root / ident
        state_dir.mkdir(parents=True)
        stamp = "attempt-20260930T120000Z-deadbeef"
        attempt_dir = state_dir / stamp
        attempt_dir.mkdir()
        inventory = projection["inventory"]
        for rel in inventory:
            dest = final.joinpath(*rel.split("/"))
            dest.parent.mkdir(parents=True, exist_ok=True)
            entry = next(e for e in projection["entries"] if e["dest"] == rel)
            src = self.mo2 / "mods" / entry["winner"]["folder"]
            src = src.joinpath(*entry["winner"]["src_rel"].split("/"))
            shutil.copyfile(src, dest)
        final_stat = os.lstat(final)
        journal = attempt_dir / "journal.jsonl"
        begin = {"event": "BEGIN", "schema": modops.TM_JOURNAL, "identity": identity, "mid": mid,
                 "inventory_sha256": modops.tm_inventory_sha(inventory), "file_count": len(inventory),
                 "bytes": projection["bytes"], "started": modops.utc_now(), "attempt": stamp}
        modops.tm_journal_append(journal, begin, [], create_new=True)
        modops.tm_journal_append(journal, {"event": "STAGE_CREATED", "dir_id": [final_stat.st_dev, final_stat.st_ino]}, [])
        modops.tm_journal_append(journal, {"event": "PUBLISH", "dir_id": [final_stat.st_dev, final_stat.st_ino],
                                           "inventory": {"files": inventory, "dirs": sorted(modops.tm_output_dirs(inventory))}}, [])
        modops.tm_journal_append(journal, {"event": "PUBLISHED", "dir_id": [final_stat.st_dev, final_stat.st_ino]}, [])
        rp = self.dir / "ev" / "recovered-retry.json"
        argv = ["--report", str(rp), "materialize-trial-inputs", "--target-mo2", str(self.mo2), "--receipt", str(self.receipt),
                "--out-root", str(out_root), "--max-copy-mib", "128", "--max-hash-mib", "1024", "--min-free-mib", "0", "--execute"]
        with (contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()),
              mock.patch.object(modops, "require_tools_closed")):
            recovered = run(argv)
        result = json.loads(rp.read_text(encoding="utf-8"))
        self.assertEqual(recovered, 0, result)
        attempt_dirs = list(state_dir.glob("attempt-*"))
        self.assertEqual(len(attempt_dirs), 2)
        journal_events = [[json.loads(line) for line in (attempt / "journal.jsonl").read_text(encoding="utf-8").splitlines()]
                          for attempt in attempt_dirs]
        self.assertTrue(any(len(events) > 1 and events[1]["event"] == "RECOVERED" for events in journal_events))
        self.assertEqual(result["materializer"]["receipt"]["status"], "COMPLETE")

    def test_install_lock_refuses_before_nested_audit(self):
        self.installed()
        lock = self.mo2 / "modops" / "new-installs" / modops.NI_LOCK
        lock.write_text("synthetic lock", encoding="utf-8")
        args = type("Args", (), {"target_mo2": str(self.mo2), "receipt": str(self.receipt), "plan": None,
                                  "candidates": None, "max_files": 2_000_000, "max_hash_mib": 1_048_576,
                                  "max_copy_mib": 1_048_576, "min_free_mib": 0,
                                  "out_root": str(self.dir / "materialized")})()
        try:
            with self.assertRaises(modops.ModopsError) as caught:
                modops.tm_nested_audit(args)
        finally:
            lock.unlink()
        self.assertEqual(caught.exception.code, "MATERIALIZE_INSTALL_LOCKED")

    def test_nested_audit_refusal_code_is_preserved(self):
        self.installed()
        saved = self.receipt.read_bytes()
        self.receipt.write_bytes(b"{")
        args = type("Args", (), {"target_mo2": str(self.mo2), "receipt": str(self.receipt), "plan": None,
                                  "candidates": None, "max_files": 2_000_000, "max_hash_mib": 1_048_576,
                                  "max_copy_mib": 1_048_576, "min_free_mib": 0, "out_root": str(self.dir / "materialized")})()
        outer = modops.StageReport("materialize-phase1-test")
        modops._REPORTS.append(outer)
        try:
            with self.assertRaises(modops.ModopsError) as caught:
                modops.tm_nested_audit(args)
        finally:
            modops._REPORTS.pop()
            self.receipt.write_bytes(saved)
        self.assertEqual(caught.exception.code, "AUDIT_RECEIPT_INVALID")
        self.assertIn("MATERIALIZE_AUDIT_REFUSED:AUDIT_RECEIPT_INVALID", [f["code"] for f in outer.findings])


class MaterializeFilesystemTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_containment_recognizes_descendants_and_alias_spellings(self):
        root = self.root / "managed"
        self.assertTrue(modops.tm_contains(root, root / ".state" / "receipt.json"))
        self.assertFalse(modops.tm_contains(root, self.root / "outside" / "report.json"))

    def test_preflight_never_authorizes_report_inside_output_root(self):
        out = self.root / "managed"
        out.mkdir()
        args = type("Args", (), {"max_files": 100, "max_hash_mib": 10, "max_copy_mib": 10, "min_free_mib": 0,
                                  "target_mo2": str(self.root / "mo2"), "receipt": str(self.root / "receipt.json"),
                                  "plan": None, "candidates": None, "out_root": str(out),
                                  "report": str(out / ".state" / "receipt.json")})()
        with (mock.patch.object(modops, "ni_named_roots", return_value=set()),
              mock.patch.object(modops, "audit_protected_roots", return_value=[]),
              mock.patch.object(modops, "ni_report_guard")):
            with self.assertRaises(modops.ModopsError) as caught:
                modops.tm_preflight_destinations(args)
        self.assertEqual(caught.exception.code, "MATERIALIZE_REPORT_IN_OUTPUT")

    def test_bounded_copy_tracks_created_file_and_verifies_exact_tree(self):
        src = self.root / "source.hkx"
        data = b"receipt-bound synthetic data"
        src.write_bytes(data)
        stage = self.root / "stage"
        stage.mkdir()
        dest = stage / "meshes" / "a.hkx"
        dest.parent.mkdir()
        ledger = {}
        modops.tm_copy_bounded(src, dest, len(data), hashlib.sha256(data).hexdigest(), [len(data)], [len(data)], ledger)
        self.assertIn(str(dest), ledger)
        inv = {"meshes/a.hkx": [len(data), hashlib.sha256(data).hexdigest()]}
        checked = modops.tm_verify_tree(stage, inv, [len(data)])
        self.assertEqual(checked["files"], inv)

    def test_copy_rejects_growth_and_budget_exhaustion_before_open(self):
        src, dest = self.root / "source", self.root / "dest"
        src.write_bytes(b"abc")
        with self.assertRaises(modops.ModopsError):
            modops.tm_copy_bounded(src, dest, 2, hashlib.sha256(b"ab").hexdigest(), [10], [10], {})
        self.assertFalse(dest.exists())
        with mock.patch.object(modops, "open", side_effect=AssertionError("source opened"), create=True):
            with self.assertRaisesRegex(modops.ModopsError, "budget"):
                modops.tm_copy_bounded(src, dest, 3, hashlib.sha256(b"abc").hexdigest(), [10], [2], {})

    def test_verifier_rejects_extras_hardlinks_and_budget_exhaustion(self):
        root = self.root / "tree"
        root.mkdir()
        f = root / "a.txt"
        f.write_bytes(b"a")
        digest = hashlib.sha256(b"a").hexdigest()
        with self.assertRaisesRegex(modops.ModopsError, "budget"):
            modops.tm_verify_tree(root, {"a.txt": [1, digest]}, [0])
        (root / "extra").write_bytes(b"x")
        with self.assertRaises(modops.ModopsError):
            modops.tm_verify_tree(root, {"a.txt": [1, digest]}, [10])
        (root / "extra").unlink()
        if hasattr(os, "link"):
            os.link(f, self.root / "hardlink")
            with self.assertRaises(modops.ModopsError):
                modops.tm_verify_tree(root, {"a.txt": [1, digest]}, [10])


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def junction(link, target):
    try:
        import _winapi
        _winapi.CreateJunction(str(target), str(link))  # a junction needs no privilege, unlike a symbolic link
    except (ImportError, AttributeError, OSError) as exc:
        raise unittest.SkipTest(f"junctions are unavailable: {exc}")


def codes_of(rep):
    return [f["code"] for f in rep["findings"]] + [h["code"] for h in rep["human_actions"]]


class TempCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()

    def decoy(self):
        """A folder standing in for an MO2 tree that nothing may ever be written through a junction into."""
        d = self.root / "decoy"
        (d / "meshes").mkdir(parents=True)
        (d / "sentinel.txt").write_bytes(b"sentinel")
        (d / "meshes" / "a.hkx").write_bytes(b"decoy behavior")
        return d


class MaterializeCopyAdversarialTests(TempCase):
    def setUp(self):
        super().setUp()
        self.data = b"receipt-bound synthetic bytes " * 40
        self.size, self.digest = len(self.data), sha(self.data)
        self.src = self.root / "src.hkx"
        self.src.write_bytes(self.data)
        self.stage = self.root / "stage"
        self.stage.mkdir()
        self.dest = self.stage / "out.hkx"

    def copy(self, hash_budget=None, copy_budget=None, ledger=None, size=None, digest=None, **kw):
        hb = [1 << 20] if hash_budget is None else hash_budget
        cb = [1 << 20] if copy_budget is None else copy_budget
        ledger = {} if ledger is None else ledger
        modops.tm_copy_bounded(self.src, self.dest, self.size if size is None else size,
                               self.digest if digest is None else digest, hb, cb, ledger, **kw)
        return hb, cb, ledger

    def refused(self, code, **kw):
        ledger = kw.setdefault("ledger", {})
        with self.assertRaises(modops.ModopsError) as caught:
            self.copy(**kw)
        self.assertEqual(caught.exception.code, code)
        return ledger

    def test_growth_while_reading_is_never_read_or_written_past_the_verified_size(self):
        def grow(path):
            with open(path, "ab") as fh:
                fh.write(b"g" * (1 << 20))
        patch, log = opened([self.src], on_read=grow)
        with patch:
            ledger = self.refused("MATERIALIZE_SOURCE_CHANGED")
        self.assertLessEqual(log["read"], self.size)
        self.assertEqual(self.dest.stat().st_size, self.size)  # the added bytes were not copied
        self.assertEqual(list(ledger), [str(self.dest)])  # the partial destination is owned, so rollback can remove it
        removed, kept = modops.tm_ledger_rollback(ledger, [])
        self.assertEqual((removed, kept), ([str(self.dest)], []))
        self.assertFalse(self.dest.exists())

    def test_growth_before_open_is_refused_before_a_destination_exists(self):
        def grow(path):
            with open(path, "ab") as fh:
                fh.write(b"g" * 1024)
        patch, log = opened([self.src], action=grow)
        with patch:
            ledger = self.refused("MATERIALIZE_SOURCE_CHANGED")
        self.assertEqual((log["read"], ledger), (0, {}))
        self.assertFalse(self.dest.exists())

    def test_shrinking_while_reading_is_a_source_change(self):
        def shrink(path):
            with open(path, "r+b") as fh:
                fh.truncate(self.size // 2)
        patch, _ = opened([self.src], on_read=shrink)
        with patch:
            ledger = self.refused("MATERIALIZE_SOURCE_CHANGED")
        self.assertEqual(list(ledger), [str(self.dest)])

    def test_a_replacement_file_object_between_lstat_and_open_is_refused(self):
        other = self.root / "other.hkx"
        other.write_bytes(self.data)  # same size and bytes, different file object
        def swap(path):
            os.replace(other, path)
        patch, log = opened([self.src], action=swap)
        with patch:
            ledger = self.refused("MATERIALIZE_SOURCE_CHANGED")
        self.assertEqual((log["read"], ledger), (0, {}))
        self.assertFalse(self.dest.exists())

    def test_read_failures_before_and_during_the_read_are_contained(self):
        with refused_open([self.src]):
            ledger = self.refused("MATERIALIZE_COPY_FAILED")
        self.assertEqual(ledger, {})
        self.assertFalse(self.dest.exists())
        def fail(path):
            raise OSError(5, "synthetic read failure")
        patch, _ = opened([self.src], on_read=fail)
        with patch:
            ledger = self.refused("MATERIALIZE_COPY_FAILED")
        self.assertEqual(list(ledger), [str(self.dest)])

    def test_links_and_hard_links_are_refused_before_the_source_is_opened(self):
        alias = self.root / "alias.hkx"
        os.link(self.src, alias)
        patch, log = opened([self.src])
        with patch:
            ledger = self.refused("MATERIALIZE_SOURCE_CHANGED")
        self.assertEqual((log["opens"], ledger), ([], {}))
        alias.unlink()
        patch, log = opened([self.src])
        with patch, reparse([self.src]):
            ledger = self.refused("MATERIALIZE_SOURCE_CHANGED")
        self.assertEqual((log["opens"], ledger), ([], {}))
        self.assertFalse(self.dest.exists())

    def test_budgets_are_charged_before_open_and_never_read_past(self):
        for name, kw in ("hash", {"hash_budget": [self.size - 1]}), ("copy", {"copy_budget": [self.size - 1]}):
            with self.subTest(name):
                budget = kw.get("hash_budget") or kw.get("copy_budget")
                patch, log = opened([self.src])
                with patch:
                    ledger = self.refused("MATERIALIZE_LIMIT", **kw)
                self.assertEqual((log["opens"], ledger, budget), ([], {}, [self.size - 1]))  # nothing was charged or opened
                self.assertFalse(self.dest.exists())
        hb, cb, ledger = self.copy(hash_budget=[self.size], copy_budget=[self.size])
        self.assertEqual((hb, cb), ([0], [0]))  # charged exactly the receipt size, no more
        self.assertEqual(self.dest.read_bytes(), self.data)
        self.assertEqual(list(ledger), [str(self.dest)])

    def test_a_declared_size_that_disagrees_with_the_file_is_refused_before_opening(self):
        for declared in (self.size - 1, self.size + 1):
            with self.subTest(declared=declared):
                patch, log = opened([self.src])
                with patch:
                    ledger = self.refused("MATERIALIZE_SOURCE_CHANGED", size=declared)
                self.assertEqual((log["opens"], ledger), ([], {}))
        with self.assertRaises(modops.ModopsError):
            self.copy(size=-1)
        self.assertFalse(self.dest.exists())

    def test_a_wrong_digest_leaves_an_owned_partial_destination_for_rollback(self):
        ledger = self.refused("MATERIALIZE_SOURCE_CHANGED", digest=sha(b"other"))
        self.assertEqual(list(ledger), [str(self.dest)])
        self.assertEqual(modops.tm_ledger_rollback(ledger, []), ([str(self.dest)], []))

    def test_an_existing_destination_is_never_overwritten_and_never_owned(self):
        self.dest.write_bytes(b"foreign")
        ledger = self.refused("MATERIALIZE_COPY_FAILED")
        self.assertEqual((ledger, self.dest.read_bytes()), ({}, b"foreign"))

    def test_free_space_reserve_is_checked_before_opening(self):
        patch, log = opened([self.src])
        with patch:
            ledger = self.refused("MATERIALIZE_SPACE", min_free_bytes=1 << 62)
        self.assertEqual((log["opens"], ledger), ([], {}))

    def test_a_replaced_pinned_parent_stops_the_copy_before_anything_is_opened_or_written(self):
        decoy = self.decoy()
        before = tree(decoy)
        pins = [(self.stage, (os.lstat(self.stage).st_dev, os.lstat(self.stage).st_ino))]
        moved = self.root / "stage.moved"
        self.stage.rename(moved)
        junction(self.stage, decoy)
        patch, log = opened([self.src])
        with patch:
            ledger = self.refused("MATERIALIZE_IDENTITY_CHANGED", pins=pins)
        self.assertEqual((log["opens"], ledger), ([], {}))
        self.assertEqual(tree(decoy), before)
        self.assertEqual(list(moved.iterdir()), [])


class MaterializeVerifierAdversarialTests(TempCase):
    def setUp(self):
        super().setUp()
        self.tree = self.root / "tree"
        (self.tree / "meshes").mkdir(parents=True)
        self.data = b"verified output bytes" * 30
        self.file = self.tree / "meshes" / "a.hkx"
        self.file.write_bytes(self.data)
        self.expected = {"meshes/a.hkx": [len(self.data), sha(self.data)]}

    def refused(self, code, expected=None, budget=None, **kw):
        with self.assertRaises(modops.ModopsError) as caught:
            modops.tm_verify_tree(self.tree, self.expected if expected is None else expected,
                                  [1 << 20] if budget is None else budget, **kw)
        self.assertEqual(caught.exception.code, code)

    def test_exact_budget_is_enough_and_is_fully_charged(self):
        budget = [len(self.data)]
        proof = modops.tm_verify_tree(self.tree, self.expected, budget)
        self.assertEqual((budget, proof["files"], proof["dirs"]), ([0], self.expected, ["meshes"]))

    def test_oversized_payload_is_refused_before_it_is_opened(self):
        self.file.write_bytes(self.data + b"x" * 5000)
        patch, log = opened([self.file])
        with patch:
            self.refused("MATERIALIZE_VERIFY_LIMIT")
        self.assertEqual(log["opens"], [])

    def test_insufficient_budget_is_refused_before_traversal_or_open(self):
        patch, log = opened([self.file])
        with patch:
            self.refused("MATERIALIZE_VERIFY_LIMIT", budget=[len(self.data) - 1])
        self.assertEqual(log["opens"], [])

    def test_a_payload_that_grows_while_hashed_is_never_read_past_its_size(self):
        def grow(path):
            with open(path, "ab") as fh:
                fh.write(b"g" * (1 << 20))
        patch, log = opened([self.file], on_read=grow)
        with patch:
            self.refused("MATERIALIZE_OUTPUT_UNPROVEN")
        self.assertLessEqual(log["read"], len(self.data))

    def test_an_entry_added_while_hashing_changes_the_entry_set_and_is_refused(self):
        def add(path):
            (self.tree / "late.txt").write_bytes(b"late")
        patch, _ = opened([self.file], on_read=add)
        with patch:
            self.refused("MATERIALIZE_OUTPUT_UNPROVEN")

    def test_excess_unknown_entries_are_refused_by_the_entry_bound_without_reading_them(self):
        for i in range(6):
            (self.tree / f"extra{i}.bin").write_bytes(b"x" * 10)
        patch, log = opened([self.tree / f"extra{i}.bin" for i in range(6)])
        with patch:
            self.refused("MATERIALIZE_VERIFY_LIMIT", max_entries=3)
        self.assertEqual(log["opens"], [])

    def test_enumeration_stops_at_the_entry_bound_instead_of_listing_a_whole_folder(self):
        for i in range(50):
            (self.tree / f"extra{i}.bin").write_bytes(b"x")
        real, seen = os.scandir, []

        class Counting:
            def __init__(self, path):
                self.scan = real(path)

            def __enter__(self):
                self.scan.__enter__()
                return self

            def __iter__(self):
                for entry in self.scan:
                    seen.append(entry.name)
                    yield entry

            def __exit__(self, *exc):
                return self.scan.__exit__(*exc)
        with mock.patch.object(os, "scandir", Counting):
            self.refused("MATERIALIZE_VERIFY_LIMIT", max_entries=3)
        self.assertLessEqual(len(seen), 4)

    def test_junctions_inside_and_at_the_root_are_never_followed(self):
        decoy = self.decoy()
        before = tree(decoy)
        junction(self.tree / "meshes2", decoy)
        patch, log = opened([decoy / "sentinel.txt", decoy / "meshes" / "a.hkx"])
        with patch:
            self.refused("MATERIALIZE_OUTPUT_UNPROVEN")
        self.assertEqual((log["opens"], tree(decoy)), ([], before))
        linked = self.root / "linked-root"
        junction(linked, self.tree)
        with self.assertRaises(modops.ModopsError) as caught:
            modops.tm_verify_tree(linked, self.expected, [1 << 20])
        self.assertEqual(caught.exception.code, "MATERIALIZE_OUTPUT_UNPROVEN")

    def test_malformed_expected_inventories_are_refused_before_any_traversal(self):
        good = sha(self.data)
        for name, expected in (("parent escape", {"../a.hkx": [1, good]}), ("absolute", {"C:/a.hkx": [1, good]}),
                               ("upper digest", {"a.hkx": [1, good.upper()]}), ("negative", {"a.hkx": [-1, good]}),
                               ("bool size", {"a.hkx": [True, good]}), ("short digest", {"a.hkx": [1, good[:10]]}),
                               ("case duplicates", {"a.hkx": [1, good], "A.HKX": [1, good]}),
                               ("long path", {"a/" * 130 + "b.hkx": [1, good]}), ("not a mapping", [["a", 1]])):
            with self.subTest(name):
                patch, log = opened([self.file])
                with patch:
                    self.refused("MATERIALIZE_VERIFY_LIMIT", expected=expected)
                self.assertEqual(log["opens"], [])

    def test_tampered_and_missing_payloads_are_refused(self):
        self.file.write_bytes(bytes([self.data[0] ^ 1]) + self.data[1:])
        self.refused("MATERIALIZE_OUTPUT_UNPROVEN")
        self.file.unlink()
        self.refused("MATERIALIZE_OUTPUT_UNPROVEN")


class MaterializeLedgerAdversarialTests(TempCase):
    def make(self):
        stage = self.root / "stage"
        ledger, pins = {}, []
        modops.tm_mkdir_owned(stage, pins, ledger)
        modops.tm_mkdir_owned(stage / "meshes", pins, ledger, pin=False)
        src = self.root / "src.hkx"
        src.write_bytes(b"owned bytes")
        modops.tm_copy_bounded(src, stage / "meshes" / "a.hkx", 11, sha(b"owned bytes"), [64], [64], ledger, pins)
        return stage, ledger, pins

    def test_rollback_removes_only_what_the_ledger_created(self):
        stage, ledger, pins = self.make()
        removed, kept = modops.tm_ledger_rollback(ledger, pins)
        self.assertEqual(kept, [])
        self.assertEqual(len(removed), 3)
        self.assertFalse(stage.exists())

    def test_a_foreign_entry_keeps_its_folder_and_everything_foreign(self):
        stage, ledger, pins = self.make()
        foreign = stage / "meshes" / "foreign.hkx"
        foreign.write_bytes(b"foreign")
        removed, kept = modops.tm_ledger_rollback(ledger, pins)
        self.assertEqual(foreign.read_bytes(), b"foreign")
        self.assertIn(str(stage / "meshes"), kept)
        self.assertIn(str(stage), kept)
        self.assertNotIn(str(foreign), removed)

    def test_a_hard_linked_owned_file_is_kept(self):
        stage, ledger, pins = self.make()
        alias = self.root / "alias.hkx"
        os.link(stage / "meshes" / "a.hkx", alias)
        removed, kept = modops.tm_ledger_rollback(ledger, pins)
        self.assertIn(str(stage / "meshes" / "a.hkx"), kept)
        self.assertEqual(alias.read_bytes(), b"owned bytes")

    def test_an_owned_parent_replaced_by_a_junction_is_never_followed(self):
        stage, ledger, pins = self.make()
        decoy = self.decoy()
        (decoy / "meshes" / "a.hkx").write_bytes(b"owned bytes")  # same name and bytes, different file object
        before = tree(decoy)
        (stage / "meshes").rename(self.root / "meshes.moved")
        junction(stage / "meshes", decoy / "meshes")
        removed, kept = modops.tm_ledger_rollback(ledger, pins)
        self.assertEqual(tree(decoy), before)
        self.assertEqual(removed, [])
        self.assertTrue((self.root / "meshes.moved" / "a.hkx").is_file())

    def test_a_replaced_pinned_stage_stops_the_whole_rollback(self):
        stage, ledger, pins = self.make()
        decoy = self.decoy()
        before = tree(decoy)
        stage.rename(self.root / "stage.moved")
        junction(stage, decoy)
        removed, kept = modops.tm_ledger_rollback(ledger, pins)
        self.assertEqual((removed, tree(decoy)), ([], before))
        self.assertEqual(len(kept), 3)
        self.assertTrue((self.root / "stage.moved" / "meshes" / "a.hkx").is_file())

    def test_owned_delete_refuses_a_swapped_verified_identity(self):
        stage, ledger, pins = self.make()
        proof = modops.tm_verify_tree(stage, {"meshes/a.hkx": [11, sha(b"owned bytes")]}, [64])
        (stage / "meshes" / "a.hkx").unlink()
        junction(stage / "meshes" / "a.hkx", self.decoy())
        with self.assertRaises(modops.ModopsError) as caught:
            modops.tm_owned_delete(stage, proof, pins)
        self.assertEqual((caught.exception.code, caught.exception.status), ("MATERIALIZE_ROLLBACK_FAILED", "ROLLBACK_FAILED"))
        self.assertTrue((self.root / "decoy" / "sentinel.txt").is_file())

    def test_managed_writes_never_replace_and_locks_are_released_only_by_their_owner(self):
        target = self.root / "receipt.json"
        target.write_bytes(b"committed")
        with self.assertRaises(modops.ModopsError) as caught:
            modops.tm_write_new(target, b"other", [])
        self.assertEqual(caught.exception.code, "MATERIALIZE_WRITE_FAILED")
        self.assertEqual(target.read_bytes(), b"committed")
        identity = {"install_id": "0123456789ab"}
        lock, ident, payload = modops.tm_lock_create(self.root, identity, "a" * 12, [], [1 << 20])
        with self.assertRaises(modops.ModopsError) as caught:
            modops.tm_lock_create(self.root, identity, "a" * 12, [], [1 << 20])
        self.assertEqual(caught.exception.code, "MATERIALIZE_LOCKED")
        lock.unlink()
        lock.write_bytes(b"a different owner")
        self.assertFalse(modops.tm_lock_release(lock, ident, payload, [], [1 << 20]))
        self.assertEqual(lock.read_bytes(), b"a different owner")


class MaterializeJournalGrammarTests(TempCase):
    ATTEMPT = "attempt-20200101T000000Z-deadbeef"
    IDENT = {"install_id": "0123456789ab", "scope": modops.TM_SCOPE}
    MID = "abcdefabcdef"
    DIGEST = "c" * 64

    def setUp(self):
        super().setUp()
        self.dir = self.root / self.ATTEMPT
        self.dir.mkdir()
        self.path = self.dir / "journal.jsonl"

    def ev(self, name, **kw):
        base = {
            "BEGIN": {"schema": modops.TM_JOURNAL, "identity": self.IDENT, "mid": self.MID, "inventory_sha256": "d" * 64,
                      "file_count": 1, "bytes": 3, "started": "2026-09-30T00:00:00+00:00", "attempt": self.ATTEMPT},
            "RECOVERED": {"attempt": "attempt-20260929T000000Z-00000000", "journal_sha256": "e" * 64, "removed": ["a.hkx"]},
            "STAGE_CREATED": {"dir_id": [1, 2]},
            "PUBLISH": {"dir_id": [1, 2], "inventory": {"files": {"a.hkx": [3, "f" * 64]}, "dirs": []}},
            "PUBLISHED": {"dir_id": [1, 2]}, "VERIFIED": {"receipt_sha256": self.DIGEST},
            "COMMITTED": {"receipt_sha256": self.DIGEST},
            "ROLLED_BACK": {"code": "X", "removed": []}, "ROLLBACK_FAILED": {"code": "X", "removed": [], "kept": ["stage"]},
        }[name]
        return {"event": name, **(base | kw)}

    def write(self, events):
        self.path.write_bytes(b"".join((json.dumps(e, sort_keys=True, separators=(",", ":")) + "\n").encode() for e in events))

    def read(self):
        return modops.tm_journal_read(self.path, self.IDENT, self.MID, [1 << 30])

    def refused(self, events=None):
        if events is not None:
            self.write(events)
        with self.assertRaises(modops.ModopsError) as caught:
            self.read()
        self.assertEqual((caught.exception.code, caught.exception.status), ("MATERIALIZE_STATE_UNKNOWN", "ROLLBACK_FAILED"))

    def full(self):
        return [self.ev(n) for n in ("BEGIN", "STAGE_CREATED", "PUBLISH", "PUBLISHED", "VERIFIED", "COMMITTED")]

    def test_every_interrupted_prefix_and_terminal_after_it_is_classified_not_rejected(self):
        full = self.full()
        for cut in range(1, len(full) + 1):
            with self.subTest(prefix=cut):
                self.write(full[:cut])
                events, digest = self.read()
                self.assertEqual(len(events), cut)
                self.assertEqual(digest, sha(self.path.read_bytes()))
                if cut < 6:
                    for terminal in ("ROLLED_BACK", "ROLLBACK_FAILED"):
                        self.write(full[:cut] + [self.ev(terminal)])
                        self.assertEqual(len(self.read()[0]), cut + 1)
        self.write([full[0], self.ev("RECOVERED"), self.ev("RECOVERED"), *full[1:]])
        self.assertEqual(len(self.read()[0]), 8)

    def test_event_order_violations_are_refused(self):
        full = self.full()
        b, sc, pub, pd, ver, com = full
        for name, events in (
                ("no BEGIN", [sc, pub]), ("BEGIN twice", [b, b]), ("unknown event", [b, {**sc, "event": "STAGE_MADE"}]),
                ("RECOVERED after stage", [b, sc, self.ev("RECOVERED")]), ("stage twice", [b, sc, sc]),
                ("PUBLISH without stage", [b, pub]), ("PUBLISHED without PUBLISH", [b, sc, pd]),
                ("VERIFIED without PUBLISHED", [b, sc, pub, ver]), ("COMMITTED without VERIFIED", [b, sc, pub, pd, com]),
                ("COMMITTED twice", full + [com]), ("COMMITTED digest differs", full[:5] + [self.ev("COMMITTED", receipt_sha256="9" * 64)]),
                ("event after terminal", [b, self.ev("ROLLED_BACK"), sc]), ("terminal after commit", full + [self.ev("ROLLED_BACK")]),
                ("terminal in the middle", [b, self.ev("ROLLED_BACK"), self.ev("ROLLBACK_FAILED")]),
                ("terminal only", [self.ev("ROLLED_BACK")]), ("two terminals", [b, self.ev("ROLLED_BACK"), self.ev("ROLLED_BACK")]),
                ("PUBLISHED identity differs", [b, sc, pub, self.ev("PUBLISHED", dir_id=[9, 9])])):
            with self.subTest(name):
                self.refused(events)

    def test_payloads_are_strictly_typed_and_exact(self):
        full = self.full()
        b = full[0]
        bad_inventory = lambda files: self.ev("PUBLISH", inventory={"files": files, "dirs": []})
        cases = {
            "BEGIN extra key": [{**b, "extra": 1}], "BEGIN missing key": [{k: v for k, v in b.items() if k != "started"}],
            "BEGIN other identity": [self.ev("BEGIN", identity={**self.IDENT, "scope": "other"})],
            "BEGIN other mid": [self.ev("BEGIN", mid="0" * 12)], "BEGIN other attempt": [self.ev("BEGIN", attempt="attempt-x")],
            "BEGIN schema": [self.ev("BEGIN", schema="other")], "BEGIN inventory sha": [self.ev("BEGIN", inventory_sha256="zz")],
            "BEGIN negative count": [self.ev("BEGIN", file_count=-1)], "BEGIN bool count": [self.ev("BEGIN", file_count=True)],
            "BEGIN string bytes": [self.ev("BEGIN", bytes="3")], "BEGIN started type": [self.ev("BEGIN", started=5)],
            "RECOVERED digest": [b, self.ev("RECOVERED", journal_sha256="e" * 10)],
            "RECOVERED removed type": [b, self.ev("RECOVERED", removed="a.hkx")],
            "RECOVERED removed item": [b, self.ev("RECOVERED", removed=[1])],
            "stage id bool": [b, self.ev("STAGE_CREATED", dir_id=[True, 2])], "stage id length": [b, self.ev("STAGE_CREATED", dir_id=[1, 2, 3])],
            "stage id string": [b, self.ev("STAGE_CREATED", dir_id="12")],
            "stage extra key": [b, {**self.ev("STAGE_CREATED"), "more": 1}],
            "publish upper digest": [b, full[1], bad_inventory({"a.hkx": [3, "F" * 64]})],
            "publish negative size": [b, full[1], bad_inventory({"a.hkx": [-3, "f" * 64]})],
            "publish bool size": [b, full[1], bad_inventory({"a.hkx": [True, "f" * 64]})],
            "publish short digest": [b, full[1], bad_inventory({"a.hkx": [3, "f" * 5]})],
            "publish inventory keys": [b, full[1], self.ev("PUBLISH", inventory={"files": {}})],
            "publish dirs type": [b, full[1], self.ev("PUBLISH", inventory={"files": {}, "dirs": "x"})],
            "VERIFIED digest": full[:4] + [self.ev("VERIFIED", receipt_sha256="C" * 64)],
            "ROLLED_BACK removed type": [b, self.ev("ROLLED_BACK", removed="x")],
            "ROLLED_BACK code type": [b, self.ev("ROLLED_BACK", code=3)],
            "ROLLBACK_FAILED kept type": [b, self.ev("ROLLBACK_FAILED", kept="stage")],
            "ROLLBACK_FAILED missing kept": [b, {k: v for k, v in self.ev("ROLLBACK_FAILED").items() if k != "kept"}],
        }
        for name, events in cases.items():
            with self.subTest(name):
                self.refused(events)

    def test_byte_level_corruption_is_refused(self):
        good = b"".join((json.dumps(e, sort_keys=True, separators=(",", ":")) + "\n").encode() for e in self.full())
        first, rest = good.split(b"\n", 1)
        for name, raw in (
                ("empty", b""), ("torn final line", good[:-9]), ("no final newline", good[:-1]), ("blank line", first + b"\n\n" + rest),
                ("bom", b"\xef\xbb\xbf" + good), ("invalid utf-8", first + b"\n\xff\xfe\n"), ("array line", first + b"\n[1]\n"),
                ("scalar line", first + b"\n7\n"), ("event not a string", b'{"event":1}\n'), ("no event", b"{}\n"),
                ("nul byte", first + b"\x00\n" + rest), ("deep nesting", first + b"\n" + b"[" * 200_000 + b"\n"),
                ("huge number", first + b"\n{\"event\":\"STAGE_CREATED\",\"dir_id\":[" + b"9" * 50_000 + b",2]}\n")):
            with self.subTest(name):
                self.path.write_bytes(raw)
                self.refused()

    def test_journal_file_kinds_and_size_bound_are_enforced(self):
        self.write(self.full())
        alias = self.root / "alias.jsonl"
        os.link(self.path, alias)
        self.refused()
        alias.unlink()
        with mock.patch.object(modops, "TM_JOURNAL_LIMIT", 100):
            self.refused()
        self.path.unlink()
        self.path.mkdir()
        self.refused()

    def test_appends_refuse_a_missing_hard_linked_or_oversized_journal_and_never_create_by_accident(self):
        event = self.ev("STAGE_CREATED")
        with self.assertRaises(modops.ModopsError) as caught:
            modops.tm_journal_append(self.path, event, [])
        self.assertEqual(caught.exception.code, "MATERIALIZE_JOURNAL_FAILED")
        self.assertFalse(self.path.exists())
        self.write([self.ev("BEGIN")])
        modops.tm_journal_append(self.path, event, [])
        with self.assertRaises(modops.ModopsError):
            modops.tm_journal_append(self.path, self.ev("BEGIN"), [], create_new=True)  # never rewrites an existing journal
        alias = self.root / "alias.jsonl"
        os.link(self.path, alias)
        before = self.path.read_bytes()
        with self.assertRaises(modops.ModopsError):
            modops.tm_journal_append(self.path, self.ev("PUBLISH"), [])
        self.assertEqual(self.path.read_bytes(), before)
        alias.unlink()
        with mock.patch.object(modops, "TM_JOURNAL_LIMIT", len(before) + 5), self.assertRaises(modops.ModopsError):
            modops.tm_journal_append(self.path, self.ev("PUBLISH"), [])
        self.assertEqual(self.path.read_bytes(), before)


class MaterializeProjectionAdversarialTests(unittest.TestCase):
    def receipt(self, files, dirs=None, order=None):
        mods = []
        for i, (folder, mapping) in enumerate(files.items()):
            mods.append({"id": f"m{i}", "folder": folder,
                         "inventory": {"files": {p: [len(d), sha(d)] for p, d in mapping.items()},
                                       "dirs": (dirs or {}).get(folder, [])}})
        return {"mods": mods, "modlist_priority": order or list(files)}

    def project(self, files, dirs=None, order=None):
        rec = self.receipt(files, dirs, order)
        return modops.tm_project(rec, rec["modlist_priority"], 1000, 1 << 20)

    def refused(self, code, files, dirs=None, order=None):
        with self.assertRaises(modops.ModopsError) as caught:
            self.project(files, dirs, order)
        self.assertEqual(caught.exception.code, code)
        return str(caught.exception)

    def test_winner_follows_the_actual_profile_rank_not_receipt_order_or_alphabet(self):
        files = {"C": {"meshes/a.hkx": b"same"}, "A": {"meshes/a.hkx": b"same"}, "B": {"meshes/a.hkx": b"same"}}
        result = self.project(files, order=["B", "C", "A"])
        entry = result["entries"][0]
        self.assertEqual((entry["outcome"], entry["winner"]["folder"], entry["winner"]["rank"]), ("IDENTICAL", "B", 0))
        self.assertEqual([(p["folder"], p["rank"]) for p in entry["providers"]], [("B", 0), ("C", 1), ("A", 2)])

    def test_one_differing_provider_among_identical_ones_refuses_whatever_its_rank(self):
        for order in (["A", "B", "C"], ["C", "B", "A"], ["B", "C", "A"]):
            with self.subTest(order=order):
                files = {"A": {"meshes/a.hkx": b"same"}, "B": {"meshes/a.hkx": b"same"}, "C": {"meshes/a.hkx": b"other"}}
                self.refused("MATERIALIZE_OVERLAP_REFUSED", files, order=order)
        self.refused("MATERIALIZE_OVERLAP_REFUSED", {"A": {"meshes/a.hkx": b"1234"}, "B": {"meshes/a.hkx": b"1235"}})  # same size

    def test_case_different_spelling_of_one_file_or_shared_folder_across_providers_is_refused(self):
        self.assertIn("case-spelling-collision", self.refused(
            "MATERIALIZE_SCOPE_REFUSED", {"A": {"meshes/a.hkx": b"same"}, "B": {"Meshes/A.hkx": b"same"}}))
        self.assertIn("ancestor-spelling-collision", self.refused(
            "MATERIALIZE_SCOPE_REFUSED", {"A": {"meshes/Actors/a.hkx": b"a"}, "B": {"meshes/actors/b.hkx": b"b"}}))
        self.assertIn("ancestor-spelling-collision", self.refused(
            "MATERIALIZE_SCOPE_REFUSED", {"A": {"Pandora_Engine/mod/X/info.xml": b"a", "pandora_engine/mod/X/b.xml": b"b"}}))

    def test_file_folder_clashes_across_providers_are_refused_including_empty_folders(self):
        self.assertIn("file-folder-clash", self.refused(
            "MATERIALIZE_SCOPE_REFUSED", {"A": {"meshes/a.hkx": b"file"}, "B": {"meshes/a.hkx/inner.hkx": b"below"}}))
        self.assertIn("file-folder-clash", self.refused(
            "MATERIALIZE_SCOPE_REFUSED", {"A": {"meshes/a.hkx": b"file"}, "B": {}}, dirs={"B": ["meshes/a.hkx"]}))
        self.assertIn("file-folder-clash", self.refused(
            "MATERIALIZE_SCOPE_REFUSED", {"A": {"meshes/a.hkx": b"file"}, "B": {}}, dirs={"B": ["meshes/a.hkx/deeper"]}))

    def test_differing_overlaps_outside_the_scope_are_allowed_and_counted(self):
        result = self.project({"A": {"textures/x.dds": b"one", "meshes/a.hkx": b"a"}, "B": {"textures/x.dds": b"two", "readme": b"r"}})
        self.assertEqual([e["dest"] for e in result["entries"]], ["meshes/a.hkx"])
        self.assertEqual(result["excluded_counts"], {"textures": 2, audit_class_of("readme"): 1})

    def test_lookalike_roots_tool_payload_native_and_containers_are_refused(self):
        for path, reason in (("Pandora_Engine/mod2/x.xml", "tool-payload-outside-mod"), ("Pandora_Engine/Pandora.exe", "tool-payload-outside-mod"),
                             ("Nemesis_Engine/mod", "tool-payload-outside-mod"), ("nemesis_engine/data.txt", "tool-payload-outside-mod"),
                             ("pandora_engine/MOD/A/NATIVE/x.hkx", "native"), ("Pandora_Engine/mod/A/native", "native"),
                             ("textures/pack.BSA", "container"), ("x.Ba2", "container"),
                             ("meshes/noext", "unknown-or-extensionless"), ("Nemesis_Engine/mod/A/tool.exe", "unknown-or-extensionless"),
                             ("Pandora_Engine/mod/A/plugin.dll", "unknown-or-extensionless")):
            with self.subTest(path):
                self.assertIn(reason, self.refused("MATERIALIZE_SCOPE_REFUSED", {"A": {path: b"payload"}}))

    def test_uppercase_extensions_and_out_of_scope_neighbours_are_classified_by_rule(self):
        result = self.project({"A": {"meshes/A.HKX": b"a", "meshes2/b.hkx": b"b", "Nemesis_Engine/mod/N/info.INI": b"i"}})
        self.assertEqual(sorted(e["dest"] for e in result["entries"]), ["Nemesis_Engine/mod/N/info.INI", "meshes/A.HKX"])
        self.assertEqual(sum(result["excluded_counts"].values()), 1)

    def test_entry_and_byte_bounds_refuse_before_any_projection(self):
        rec = self.receipt({"A": {"meshes/a.hkx": b"a", "meshes/b.hkx": b"b"}})
        with self.assertRaises(modops.ModopsError) as caught:
            modops.tm_project(rec, ["A"], 1, 1 << 20)
        self.assertEqual(caught.exception.code, "MATERIALIZE_LIMIT")
        with self.assertRaises(modops.ModopsError) as caught:
            modops.tm_project(rec, ["A"], 100, 1)
        self.assertEqual(caught.exception.code, "MATERIALIZE_LIMIT")


def audit_class_of(rel):
    return modops.audit_class(rel)


DEFAULT_HKX = {"meshes/actors/character/behaviors/a.hkx": b"behavior a",
               "meshes/actors/character/behaviors/b.hkx": b"behavior b"}
ATTEMPT = "attempt-20200101T000000Z-deadbeef"


class MatFixture(AuditFixture):
    """A synthetic installed trial (real planner, acquirer and installer) plus helpers to run materialize-trial-inputs."""

    def trial(self, lib=None, ui=None, dll=None, overrides=None, probe=True):
        u = ui_files(extra=ui or {})
        del u["UI Mod/core/UI.esp"]
        u["UI Mod/core/ui-readme.txt"] = b"no plugin"
        self.installed(overrides=overrides, archives={
            "ex.lib": ("ex.lib-1.0.0.zip", LIB_FILES | (lib or {})), "ex.ui": ("ex.ui-1.0.0.zip", u),
            "ex.dll": ("ex.dll-1.0.0.zip", DLL_FILES | (DEFAULT_HKX if dll is None else dll))})
        self.out = self.dir / "private-inputs"
        self.hkx = self.mo2 / "mods" / self.folders["ex.dll"] / "meshes" / "actors" / "character" / "behaviors"
        if probe:
            self.ids()

    def mat(self, name="m", execute=True, out=None, extra=(), patches=(), report=None):
        rp = Path(report) if report else self.dir / "ev" / f"{name}.json"
        argv = ["--report", str(rp), "materialize-trial-inputs", "--target-mo2", str(self.mo2), "--receipt", str(self.receipt),
                "--out-root", str(out or self.out), "--max-copy-mib", "128", "--max-hash-mib", "1024", "--min-free-mib", "0"]
        argv += (["--execute"] if execute else []) + list(extra)
        buf = io.StringIO()
        with contextlib.ExitStack() as stack:
            stack.enter_context(contextlib.redirect_stdout(buf))
            stack.enter_context(contextlib.redirect_stderr(buf))
            stack.enter_context(mock.patch.object(modops, "require_tools_closed"))
            for patch in patches:
                stack.enter_context(patch)
            code = run(argv)
        rep = json.loads(rp.read_text(encoding="utf-8")) if rp.is_file() else None
        self.assertNotIn("Traceback", buf.getvalue())
        return code, rep, buf.getvalue()

    def ids(self):
        if not hasattr(self, "_ids"):
            code, rep, text = self.mat("ids", execute=False, out=self.dir / "ids-probe")
            self.assertEqual(code, 0, text)
            m = rep["materializer"]
            self._ids = (m["identity"], m["mid"], m["projection"])
        return self._ids

    def ident_name(self):
        identity, mid, _ = self.ids()
        return f"{identity['install_id']}-{mid}"

    def decoy_dir(self, name="decoy"):
        """A folder standing in for an MO2 tree that nothing may be written through a link into."""
        d = self.dir / name
        (d / "meshes").mkdir(parents=True)
        (d / "sentinel.txt").write_bytes(b"sentinel")
        (d / "meshes" / "a.hkx").write_bytes(b"decoy behavior")
        return d

    def managed(self, out):
        out.mkdir()
        (out / modops.TM_MARKER_NAME).write_bytes(modops.TM_MARKER)
        return out / modops.TM_STATE_NAME / self.ident_name()

    def seed_journal(self, adir, names, dir_id=(1, 2), digest="c" * 64):
        identity, mid, proj = self.ids()
        inv = proj["inventory"]
        payload = {
            "BEGIN": {"schema": modops.TM_JOURNAL, "identity": identity, "mid": mid, "inventory_sha256": modops.tm_inventory_sha(inv),
                      "file_count": len(inv), "bytes": proj["bytes"], "started": modops.utc_now(), "attempt": adir.name},
            "STAGE_CREATED": {"dir_id": list(dir_id)},
            "PUBLISH": {"dir_id": list(dir_id), "inventory": {"files": inv, "dirs": sorted(modops.tm_output_dirs(inv))}},
            "PUBLISHED": {"dir_id": list(dir_id)}, "VERIFIED": {"receipt_sha256": digest},
            "COMMITTED": {"receipt_sha256": digest}, "ROLLED_BACK": {"code": "SEED", "removed": []},
            "ROLLBACK_FAILED": {"code": "SEED", "removed": [], "kept": ["stage"]}}
        adir.mkdir(parents=True, exist_ok=True)
        for i, name in enumerate(names):
            modops.tm_journal_append(adir / "journal.jsonl", {"event": name, **payload[name]}, [], create_new=(i == 0))

    def winners_into(self, folder):
        for e in self.ids()[2]["entries"]:
            dest = folder.joinpath(*e["dest"].split("/"))
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile((self.mo2 / "mods" / e["winner"]["folder"]).joinpath(*e["winner"]["src_rel"].split("/")), dest)

    def events(self, adir):
        return [json.loads(line) for line in (adir / "journal.jsonl").read_text(encoding="utf-8").splitlines()]

    def attempts(self, out=None):
        idir = (out or self.out) / modops.TM_STATE_NAME / self.ident_name()
        return sorted(p for p in idir.glob("attempt-*")) if idir.is_dir() else []

    def fail_copy(self, code="SYNTHETIC_COPY_FAILURE"):
        real = modops.tm_copy_bounded

        def copy_then_fail(*a, **kw):
            real(*a, **kw)
            raise modops.ModopsError(code, "injected after an owned copy")
        return mock.patch.object(modops, "tm_copy_bounded", side_effect=copy_then_fail)

    def committed(self, name="commit"):
        code, rep, text = self.mat(name)
        self.assertEqual(code, 0, text)
        return rep["materializer"]["receipt"]

    def prior_rollback(self):
        """Leave .state/<id>/attempt-* behind through a rolled-back attempt, so those folders pre-exist the next run."""
        code, rep, text = self.mat("prior", patches=[self.fail_copy()])
        self.assertEqual(code, 1, text)
        self.assertEqual(self.events(self.attempts()[0])[-1]["event"], "ROLLED_BACK")

    def assert_only_marker_and_state(self):
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), sorted([modops.TM_MARKER_NAME, modops.TM_STATE_NAME]))


class MaterializeAdversarialTrialTests(MatFixture):
    def test_source_growth_and_read_failures_after_the_audit_roll_back_the_owned_stage_and_a_retry_completes(self):
        self.trial()
        src = self.hkx / "a.hkx"
        size = src.stat().st_size
        real = modops.tm_copy_bounded

        def grow(path):
            with open(path, "ab") as fh:
                fh.write(b"g" * (1 << 20))

        def hooked(kind, log):
            def copy(source, *a, **kw):
                if Path(source) != src:
                    return real(source, *a, **kw)
                if kind == "grow-before":
                    grow(source)
                    return real(source, *a, **kw)
                if kind == "unreadable":
                    with refused_open([src]):
                        return real(source, *a, **kw)
                patch, seen = opened([src], on_read=grow)
                log.append(seen)
                with patch:
                    return real(source, *a, **kw)
            return mock.patch.object(modops, "tm_copy_bounded", side_effect=copy)
        for kind, expect in (("grow-before", "MATERIALIZE_SOURCE_CHANGED"), ("unreadable", "MATERIALIZE_COPY_FAILED"),
                             ("grow-while-reading", "MATERIALIZE_SOURCE_CHANGED")):
            with self.subTest(kind), self.kept(src):
                log = []
                code, rep, text = self.mat(kind, patches=[hooked(kind, log)])
                self.assertEqual(code, 1, text)
                self.assertIn(expect, codes_of(rep))
                if log:
                    self.assertLessEqual(log[0]["read"], size)  # the added bytes were never read
                self.assert_only_marker_and_state()
                self.assertEqual(events_last(self.events(self.attempts()[-1])), "ROLLED_BACK")
                self.assertFalse((self.attempts()[-1] / "stage").exists())
                self.assertFalse((self.out / modops.TM_LOCK_NAME).exists())
        receipt = self.committed("retry")  # a terminated attempt never blocks a retry
        self.assertEqual(receipt["status"], "COMPLETE")
        self.assertEqual(len(self.attempts()), 4)

    def test_byte_and_space_limits_refuse_before_anything_is_created(self):
        self.trial(dll={"meshes/actors/character/behaviors/big.hkx": os.urandom(2 << 20)})
        before = tree(self.mo2)
        for name, extra in (("copy", ("--max-copy-mib", "1")), ("space", ("--min-free-mib", str(modops.NEW_PLAN_MIB)))):
            for execute in (False, True):
                with self.subTest(name, execute=execute):
                    code, rep, text = self.mat(f"{name}{execute}", execute=execute, extra=extra)
                    self.assertEqual(code, 1, text)
                    self.assertIn("MATERIALIZE_LIMIT" if name == "copy" else "MATERIALIZE_SPACE", codes_of(rep))
                    self.assertFalse(self.out.exists())
        self.assertEqual(tree(self.mo2), before)

    def test_out_root_report_and_input_containment_refuse_before_any_write(self):
        self.trial()
        before = tree(self.mo2)
        decoy = self.decoy_dir()
        decoy_before = tree(decoy)
        game = self.dir / "Game"
        userdata = self.dir / "userdata"
        userdata.mkdir()
        (userdata / "keep.txt").write_bytes(b"the owner's files")
        linked, under_link = self.dir / "linked-out", self.dir / "linked-parent"
        junction(linked, decoy)
        junction(under_link, decoy)
        cases = (
            ("out inside the target MO2", dict(out=self.mo2 / "private"), "MO2-like folder"),
            ("out inside mods", dict(out=self.mo2 / "mods" / "private"), "MO2-like folder"),
            ("out inside the game folder", dict(out=game / "private"), "game folder"),
            ("out is the target MO2", dict(out=self.mo2), "MO2-like folder"),
            ("report inside the absent out-root", dict(report=self.out / "r.json"), "no report may be written"),
            ("report at a would-be receipt", dict(report=self.out / modops.TM_STATE_NAME / "x" / "receipt.json"),
             "no report may be written"),
            ("plan inside the out-root", dict(extra=("--plan", str(self.out / "plan.json"))), "outside one another"),
            ("non-empty unmarked out-root", dict(out=userdata), "no toolkit marker"),
            ("out inside the target MO2, other letter case", dict(out=Path(str(self.mo2 / "private").swapcase())), "MO2-like folder"),
            ("out inside the target MO2, long-path spelling", dict(out=Path("\\\\?\\" + str(self.mo2 / "private"))), None),
            ("out-root is a junction", dict(out=linked), None),
            ("out-root below a junction", dict(out=under_link / "child"), None))
        for name, kw, expect in cases:
            for execute in (False, True):
                with self.subTest(name, execute=execute):
                    code, rep, text = self.mat("guard", execute=execute, **kw)
                    self.assertEqual(code, 1, text)
                    if expect:
                        self.assertIn(expect, text + json.dumps(rep))
                    self.assertFalse(self.out.exists())
                    if "report" in kw:
                        self.assertFalse(Path(kw["report"]).exists())
        self.assertEqual((tree(self.mo2), tree(decoy), (userdata / "keep.txt").read_bytes()),
                         (before, decoy_before, b"the owner's files"))
        self.assertEqual(sorted(p.name for p in userdata.iterdir()), ["keep.txt"])


class MaterializeManagedLayoutTests(MatFixture):
    def scenario(self, name):
        """Build an out-root with one hostile or foreign managed component; return (out, extra folders to keep exact)."""
        self.count = getattr(self, "count", 0) + 1
        out, decoy = self.dir / f"out-{self.count}", self.decoy_dir(f"decoy-{self.count}")
        ident = self.ident_name()
        idir = self.managed(out)
        state = out / modops.TM_STATE_NAME
        att = idir / ATTEMPT
        alias = self.dir / f"alias-{self.count}"
        if name == "state junction":
            junction(state, decoy)
        elif name == "identity junction":
            state.mkdir()
            junction(idir, decoy)
        elif name == "final junction":
            junction(out / ident, decoy)
        elif name == "final is a file":
            (out / ident).write_bytes(b"not a folder")
        elif name == "attempt junction":
            idir.mkdir(parents=True)
            junction(att, decoy)
        elif name in ("stage junction", "rollback junction"):
            self.seed_journal(att, ["BEGIN"] if name.startswith("stage") else ["BEGIN", "ROLLED_BACK"])
            junction(att / name.split()[0], decoy)
        elif name == "unknown top-level file":
            (out / "notes.txt").write_bytes(b"foreign")
        elif name == "unknown top-level folder":
            (out / "other").mkdir()
        elif name == "unknown entry in .state":
            state.mkdir()
            (state / "other").mkdir()
        elif name == "unknown entry in identity folder":
            idir.mkdir(parents=True)
            (idir / "notes.txt").write_bytes(b"foreign")
        elif name == "unknown entry in attempt":
            self.seed_journal(att, ["BEGIN"])
            (att / "notes.txt").write_bytes(b"foreign")
        elif name == "attempt with content but no journal":
            (att / "stage").mkdir(parents=True)
        elif name == "hard-linked marker":
            os.link(out / modops.TM_MARKER_NAME, alias)
        elif name == "foreign marker bytes":
            (out / modops.TM_MARKER_NAME).write_bytes(b"something else\n")
        elif name == "marker is a folder":
            (out / modops.TM_MARKER_NAME).unlink()
            (out / modops.TM_MARKER_NAME).mkdir()
        elif name == "marker is a junction":
            (out / modops.TM_MARKER_NAME).unlink()
            junction(out / modops.TM_MARKER_NAME, decoy)
        elif name == "hard-linked journal":
            self.seed_journal(att, ["BEGIN"])
            os.link(att / "journal.jsonl", alias)
        elif name == "hard-linked receipt":
            idir.mkdir(parents=True)
            (idir / "receipt.json").write_bytes(b"{}")
            os.link(idir / "receipt.json", alias)
        elif name == "receipt not bound by any journal":
            idir.mkdir(parents=True)
            (idir / "receipt.json").write_bytes(b"{}")
        elif name == "receipt junction":
            idir.mkdir(parents=True)
            junction(idir / "receipt.json", decoy)
        elif name == "lock file":
            (out / modops.TM_LOCK_NAME).write_bytes(b"stale")
        elif name == "lock folder":
            (out / modops.TM_LOCK_NAME).mkdir()
        elif name == "lock junction":
            junction(out / modops.TM_LOCK_NAME, decoy)
        else:
            raise AssertionError(name)
        return out, decoy, alias

    def test_links_foreign_entries_and_stale_locks_in_the_managed_layout_refuse_without_writing(self):
        names = ("state junction", "identity junction", "final junction", "final is a file", "attempt junction", "stage junction",
                 "rollback junction", "unknown top-level file", "unknown top-level folder", "unknown entry in .state",
                 "unknown entry in identity folder", "unknown entry in attempt", "attempt with content but no journal",
                 "hard-linked marker", "foreign marker bytes", "marker is a folder", "marker is a junction", "hard-linked journal",
                 "hard-linked receipt", "receipt not bound by any journal", "receipt junction", "lock file", "lock folder",
                 "lock junction")
        self.trial()
        target_before = tree(self.mo2)
        for name in names:
            out, decoy, alias = self.scenario(name)
            before, decoy_before = tree(out), tree(decoy)
            alias_before = alias.read_bytes() if alias.exists() else None
            for execute in (False, True):
                with self.subTest(name, execute=execute):
                    code, rep, text = self.mat("layout", execute=execute, out=out)
                    self.assertEqual(code, 1 if name.startswith("lock") else 5, text)  # a lock only refuses; foreign state is exit 5
                    self.assertTrue([c for c in codes_of(rep) if c.startswith("MATERIALIZE_")], codes_of(rep))
                    self.assertEqual((tree(out), tree(decoy)), (before, decoy_before))  # nothing written through anything
                    self.assertEqual(alias.read_bytes() if alias.exists() else None, alias_before)
        self.assertEqual(tree(self.mo2), target_before)

    def swap_when(self, when, target_of, decoy):
        """Patch tm_mkdir_owned so that target_of(path) is replaced by a junction into decoy just before the mkdir that
        `when` selects, as a hostile writer racing between the check and the use would."""
        real = modops.tm_mkdir_owned

        def mkdir(path, pins, ledger, pin=True):
            if when(path):
                target = target_of(path)
                target.rename(target.with_name(target.name + ".moved"))
                junction(target, decoy)
            return real(path, pins, ledger, pin)
        return mock.patch.object(modops, "tm_mkdir_owned", mkdir)

    def test_a_new_attempt_folder_replaced_before_the_stage_is_made_is_detected(self):
        self.trial()
        decoy = self.decoy_dir()
        before = tree(decoy)
        code, rep, text = self.mat(patches=[self.swap_when(lambda p: p.name == "stage", lambda p: p.parent, decoy)])
        self.assertEqual(code, 5, text)
        self.assertEqual(tree(decoy), before)
        self.assertFalse((self.out / self.ident_name()).exists())

    def test_preexisting_state_and_identity_folders_replaced_after_validation_are_detected(self):
        self.trial()
        self.prior_rollback()
        for which, target_of in (("state", lambda p: p.parent.parent), ("identity", lambda p: p.parent)):
            with self.subTest(which):
                decoy = self.decoy_dir(f"decoy-{which}")
                if which == "state":
                    (decoy / self.ident_name()).mkdir()  # the tree a redirected run would happily continue in
                before = tree(decoy)
                code, rep, text = self.mat(which, patches=[self.swap_when(lambda p: p.name.startswith("attempt-"), target_of, decoy)])
                self.assertEqual(code, 5, text)
                self.assertEqual(tree(decoy), before)
                # put the real folders back for the next case
                link = self.out / modops.TM_STATE_NAME if which == "state" else self.out / modops.TM_STATE_NAME / self.ident_name()
                os.rmdir(link)
                link.with_name(link.name + ".moved").rename(link)
                (self.out / modops.TM_LOCK_NAME).unlink(missing_ok=True)

    def swap_during_copy(self, target_of, on_call, decoy):
        real = modops.tm_copy_bounded
        calls = [0]

        def copy(src, dest, *a, **kw):
            calls[0] += 1
            if calls[0] == on_call:
                target = target_of(Path(dest))
                target.rename(target.with_name(target.name + ".moved"))
                junction(target, decoy)
            return real(src, dest, *a, **kw)
        return mock.patch.object(modops, "tm_copy_bounded", side_effect=copy)

    def test_the_stage_or_an_owned_subfolder_replaced_during_copying_is_never_written_through(self):
        self.trial()
        for name, target_of in (("stage", lambda d: next(p for p in d.parents if p.name == "stage")),
                                ("owned subfolder", lambda d: d.parent)):
            with self.subTest(name):
                decoy = self.decoy_dir(f"decoy-{name.replace(' ', '')}")
                (decoy / "stage-target").mkdir()
                before = tree(decoy)
                code, rep, text = self.mat(name.replace(" ", ""), patches=[self.swap_during_copy(target_of, 2, decoy)])
                self.assertEqual(code, 5, text)
                self.assertEqual(tree(decoy), before)
                self.assertFalse((self.out / self.ident_name()).exists())
                shutil.rmtree(self.out)  # a fresh, unmanaged start for the next case (the junction is removed, not followed)


class MaterializeStateClassificationTests(MatFixture):
    def root(self):
        self.count = getattr(self, "count", 0) + 1
        out = self.dir / f"rc-{self.count}"
        return out, self.managed(out)

    def seed_attempt(self, idir, names, stamp=ATTEMPT, **kw):
        adir = idir / stamp
        self.seed_journal(adir, names, **kw)
        return adir

    def refused_unchanged(self, out, code=5, modes=(False, True)):
        before = tree(out)
        for execute in modes:
            got, rep, text = self.mat("case", execute=execute, out=out)
            self.assertEqual(got, code, text)
            self.assertEqual(tree(out), before)
            self.assertFalse((out / modops.TM_LOCK_NAME).exists())

    def test_abandoned_attempts_do_not_block_a_retry_and_keep_their_own_journals(self):
        for names in (["BEGIN"], ["BEGIN", "STAGE_CREATED"], ["BEGIN", "ROLLED_BACK"]):
            with self.subTest(names):
                if not hasattr(self, "out"):
                    self.trial()
                out, idir = self.root()
                adir = self.seed_attempt(idir, names)
                if names[-1] == "ROLLED_BACK":
                    (adir / "rollback").mkdir()  # an empty rollback folder holds nothing back
                seeded = (adir / "journal.jsonl").read_bytes()
                code, rep, text = self.mat("retry", out=out)
                self.assertEqual(code, 0, text)
                self.assertEqual(rep["materializer"]["receipt"]["status"], "COMPLETE")
                self.assertEqual((adir / "journal.jsonl").read_bytes(), seeded)
                self.assertEqual(len(self.attempts(out)), 2)

    def test_a_retained_stage_or_rollback_blocks_everything_and_is_never_touched(self):
        self.trial()
        _, _, proj = self.ids()
        cases = {}
        for label, names, fill in (("partial stage", ["BEGIN", "STAGE_CREATED"], "partial"),
                                   ("complete unpublished stage", ["BEGIN", "STAGE_CREATED", "PUBLISH"], "full"),
                                   ("stage after a rollback label", ["BEGIN", "STAGE_CREATED", "ROLLED_BACK"], "partial"),
                                   ("stage after a failed rollback", ["BEGIN", "STAGE_CREATED", "ROLLBACK_FAILED"], "partial")):
            with self.subTest(label):
                out, idir = self.root()
                adir = self.seed_attempt(idir, names)
                stage = adir / "stage"
                if fill == "full":
                    self.winners_into(stage)
                else:
                    (stage / "meshes").mkdir(parents=True)
                    (stage / "meshes" / "partial.hkx").write_bytes(b"half written")
                self.refused_unchanged(out)
                self.assertTrue(stage.is_dir())
        for label, terminal in (("rollback residue after ROLLED_BACK", "ROLLED_BACK"), ("rollback residue after ROLLBACK_FAILED", "ROLLBACK_FAILED")):
            with self.subTest(label):
                out, idir = self.root()
                adir = self.seed_attempt(idir, ["BEGIN", "STAGE_CREATED", "PUBLISH", "PUBLISHED", terminal])
                self.winners_into(adir / "rollback" / "published")
                kept = tree(adir / "rollback")
                self.refused_unchanged(out)
                self.assertEqual(tree(adir / "rollback"), kept)

    def publish_final(self, out, names, dir_id=None, stamp=ATTEMPT):
        final = out / self.ident_name()
        self.winners_into(final)
        st = os.lstat(final)
        adir = self.seed_attempt(out / modops.TM_STATE_NAME / self.ident_name(), names, stamp=stamp,
                            dir_id=dir_id or (st.st_dev, st.st_ino))
        return final, adir

    def test_interrupted_publication_is_recovered_only_after_bounded_proof_and_only_under_execute(self):
        self.trial()
        for names in (["BEGIN", "STAGE_CREATED", "PUBLISH", "PUBLISHED"], ["BEGIN", "STAGE_CREATED", "PUBLISH", "PUBLISHED", "VERIFIED"]):
            with self.subTest(names[-1]):
                out, idir = self.root()
                final, adir = self.publish_final(out, names)
                before = tree(out)
                code, rep, text = self.mat("check", execute=False, out=out)
                self.assertEqual((code, tree(out)), (0, before), text)  # check mode never recovers
                self.assertIn("MATERIALIZE_RECOVERY_REQUIRED", codes_of(rep))
                seeded = (adir / "journal.jsonl").read_bytes()
                code, rep, text = self.mat("recover", out=out)
                self.assertEqual(code, 0, text)
                self.assertEqual((adir / "journal.jsonl").read_bytes(), seeded)
                newest = self.attempts(out)[-1]
                self.assertIn("RECOVERED", [e["event"] for e in self.events(newest)])
                self.assertEqual(rep["materializer"]["receipt"]["status"], "COMPLETE")

    def test_recovery_refuses_unproven_published_output_and_never_deletes_it(self):
        self.trial()
        names = ["BEGIN", "STAGE_CREATED", "PUBLISH", "PUBLISHED"]
        with self.subTest("foreign file added to the published folder"):
            out, idir = self.root()
            final, adir = self.publish_final(out, names)
            (final / "foreign.txt").write_bytes(b"foreign")
            self.refused_unchanged(out, modes=(True,))
        with self.subTest("published bytes changed"):
            out, idir = self.root()
            final, adir = self.publish_final(out, names)
            victim = next(p for p in final.rglob("*") if p.is_file())
            victim.write_bytes(victim.read_bytes() + b"x")
            self.refused_unchanged(out, modes=(True,))
        with self.subTest("journaled folder identity differs"):
            out, idir = self.root()
            final, adir = self.publish_final(out, names, dir_id=(1, 2))
            self.refused_unchanged(out, modes=(True,))
        with self.subTest("two candidate owners"):
            out, idir = self.root()
            final, adir = self.publish_final(out, names)
            self.seed_attempt(idir, names, stamp="attempt-20200101T000001Z-cafebabe", dir_id=(os.lstat(final).st_dev, os.lstat(final).st_ino))
            self.refused_unchanged(out, modes=(True,))
        with self.subTest("a folder with the final name and no journal at all"):
            out, idir = self.root()
            final = out / self.ident_name()
            self.winners_into(final)
            kept = tree(final)
            code, rep, text = self.mat("case", out=out)
            self.assertEqual(code, 5, text)  # only empty managed state folders may appear beside the foreign folder
            self.assertEqual(tree(final), kept)
            self.assertFalse(any(p.is_file() for p in (out / modops.TM_STATE_NAME).rglob("*")))
            self.assertFalse((out / modops.TM_LOCK_NAME).exists())
            code, rep, text = self.mat("check", execute=False, out=out)
            self.assertEqual(code, 0, text)
        with self.subTest("an attempt that committed is not a recovery candidate"):
            out, idir = self.root()
            final, adir = self.publish_final(out, names + ["VERIFIED", "COMMITTED"])
            self.refused_unchanged(out, modes=(True,))

    def test_receipt_and_journal_tampering_after_commit_never_deletes_or_repairs_anything(self):
        self.trial()
        self.committed()
        ident = self.ident_name()
        rp, final, jp = self.out / modops.TM_STATE_NAME / ident / "receipt.json", self.out / ident, self.attempts()[0] / "journal.jsonl"
        good_r, good_j = rp.read_bytes(), jp.read_bytes()
        alias, decoy = self.dir / "alias", self.decoy_dir()
        digest = hashlib.sha256(good_r).hexdigest()

        def reset():
            if rp.is_dir():
                os.rmdir(rp)
            rp.unlink(missing_ok=True)
            alias.unlink(missing_ok=True)
            rp.write_bytes(good_r)
            jp.write_bytes(good_j)

        def hardlinked_receipt():
            os.link(rp, alias)

        def receipt_junction():
            rp.unlink()
            junction(rp, decoy)
        cases = (
            ("foreign receipt bytes", lambda: rp.write_bytes(b"{}"), 5),
            ("hard-linked receipt", hardlinked_receipt, 5),
            ("receipt is a junction", receipt_junction, 5),
            ("receipt removed", lambda: rp.unlink(), 5),
            ("torn journal", lambda: jp.write_bytes(good_j[:-6]), 5),
            ("journal digest differs from the receipt", lambda: jp.write_bytes(good_j.replace(digest.encode(), b"0" * 64)), 5),
            ("journal deleted", lambda: jp.unlink(), 5))
        before_final, decoy_before = tree(final), tree(decoy)
        for name, tamper, expect in cases:
            with self.subTest(name):
                reset()
                tamper()
                snap = tree(self.out)
                for execute in (False, True):
                    code, rep, text = self.mat("tamper", execute=execute, extra=())
                    if name == "receipt removed" and not execute:
                        self.assertEqual(code, 0, text)  # check mode reports and never recovers
                    else:
                        self.assertEqual(code, expect, text)
                    self.assertEqual(tree(self.out), snap)
                    self.assertEqual((tree(final), tree(decoy)), (before_final, decoy_before))
                    self.assertFalse((self.out / modops.TM_LOCK_NAME).exists())
        reset()
        code, rep, text = self.mat("restored")
        self.assertEqual(code, 0, text)  # restoring the exact bytes restores the no-op replay

    def test_a_missing_or_linked_final_folder_with_a_committed_receipt_is_a_replay_failure(self):
        self.trial()
        self.committed()
        final = self.out / self.ident_name()
        moved = self.dir / "final-moved"
        decoy = self.decoy_dir()
        before = tree(self.out)
        final.rename(moved)
        try:
            code, rep, text = self.mat("missing")
            self.assertEqual(code, 1, text)
            self.assertIn("MATERIALIZE_REPLAY_MISMATCH", codes_of(rep))
            junction(final, decoy)
            decoy_before = tree(decoy)
            code, rep, text = self.mat("linked")
            self.assertIn(code, (1, 5), text)
            self.assertEqual(tree(decoy), decoy_before)
            self.assertEqual(len(self.attempts()), 1)  # no new attempt was begun
        finally:
            if final.exists():
                os.rmdir(final)
            moved.rename(final)
        self.assertEqual(tree(self.out), before)


class MaterializeWinnerAndReplayTests(MatFixture):
    SAME = {"UI Mod/core/meshes/actors/character/behaviors/a.hkx": b"behavior a"}  # byte-identical to the DLL mod's

    def forge(self, mutate, raw=None):
        ident = self.ident_name()
        rp, adir = self.out / modops.TM_STATE_NAME / ident / "receipt.json", self.attempts()[-1]
        doc = json.loads(rp.read_text(encoding="utf-8"))
        mutate(doc)
        data = raw(doc) if raw else modops.plan_json_bytes(doc)
        rp.write_bytes(data)
        events = self.events(adir)
        for ev in events:
            if ev["event"] in ("VERIFIED", "COMMITTED"):
                ev["receipt_sha256"] = hashlib.sha256(data).hexdigest()  # a consistent local forgery: journal rebound too
        (adir / "journal.jsonl").write_bytes(b"".join(
            (json.dumps(e, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n").encode() for e in events))

    def test_identical_overlap_winner_is_the_actual_profile_rank_and_replay_verifies_every_claim(self):
        self.trial(ui=self.SAME)
        receipt = self.committed()
        ui, dll = self.folders["ex.ui"], self.folders["ex.dll"]
        entry = next(e for e in receipt["entries"] if e["dest"] == "meshes/actors/character/behaviors/a.hkx")
        self.assertEqual((entry["outcome"], entry["winner"]["folder"], entry["winner"]["rank"]), ("IDENTICAL", ui, 0))
        self.assertEqual([(p["folder"], p["rank"]) for p in entry["providers"]], [(ui, 0), (dll, 2)])  # not alphabetical
        self.assertLess(dll, ui)  # alphabetically the DLL mod would win; the actual profile order says otherwise
        single = next(e for e in receipt["entries"] if e["dest"].endswith("b.hkx"))
        self.assertEqual((single["outcome"], single["winner"]["folder"]), ("SINGLE", dll))
        self.assertTrue(set(modops.TM_OUTPUT_GAPS) <= set(receipt["gaps"]))
        self.assertEqual({k: receipt[k] for k in ("generation_ready", "runtime_ready", "accepted", "authorizes_generation")},
                         dict.fromkeys(("generation_ready", "runtime_ready", "accepted", "authorizes_generation"), False))
        original = {p: p.read_bytes() for p in (self.out / modops.TM_STATE_NAME).rglob("*") if p.is_file()}
        final_before = tree(self.out / self.ident_name())
        code, rep, text = self.mat("replay")
        self.assertEqual((code, rep["materializer"]["receipt"]), (0, receipt), text)

        def entry_of(doc):
            return next(e for e in doc["entries"] if e["outcome"] == "IDENTICAL")

        def winner_is_the_other_provider(doc):
            e = entry_of(doc)
            e["winner"] = {k: e["providers"][1][k] for k in ("mod_id", "folder", "src_rel", "rank")}

        def swapped_providers(doc):
            entry_of(doc)["providers"].reverse()

        def drop(doc, *path):
            for key in path[:-1]:
                doc = doc[key]
            del doc[path[-1]]

        def set_(doc, value, *path):
            for key in path[:-1]:
                doc = doc[key]
            doc[path[-1]] = value
        mutations = {
            "winner names the other provider": winner_is_the_other_provider,
            "winner rank": lambda d: entry_of(d)["winner"].update(rank=5),
            "providers order": swapped_providers,
            "outcome": lambda d: entry_of(d).update(outcome="SINGLE"),
            "provider dropped": lambda d: entry_of(d)["providers"].pop(),
            "provider rank": lambda d: entry_of(d)["providers"][0].update(rank=1),
            "excluded counts": lambda d: d["scope"]["excluded_counts"].update(textures=99),
            "gap removed": lambda d: d["gaps"].remove("NOT_GENERATION_READY"),
            "generation_ready": lambda d: d.update(generation_ready=True),
            "accepted": lambda d: d.update(accepted=True),
            "authorizes_generation": lambda d: d.update(authorizes_generation=True),
            "runtime_ready": lambda d: d.update(runtime_ready=True),
            "source exclusivity": lambda d: d.update(source_exclusivity="ESTABLISHED"),
            "identity receipt digest last digit": lambda d: set_(d, d["identity"]["receipt_sha256"][:-1] + ("0" if d["identity"]["receipt_sha256"][-1] != "0" else "1"), "identity", "receipt_sha256"),
            "identity materializer digest": lambda d: set_(d, "0" * 64, "identity", "materializer_sha256"),
            "mid": lambda d: d.update(mid="0" * 12),
            "install target": lambda d: set_(d, "elsewhere", "install", "target"),
            "audit codes": lambda d: set_(d, {"AUDIT_LOOSE_DIFFERS": 1}, "audit", "allowed_non_error_codes"),
            "inventory digest": lambda d: d["destination"]["inventory"].update({next(iter(d["destination"]["inventory"])): [1, "0" * 64]}),
            "profile enabled order": lambda d: d["profile"]["enabled"].reverse(),
            "unknown extra key": lambda d: d.update(note="harmless"),
            "attempt renamed": lambda d: d.update(attempt="attempt-19990101T000000Z-00000000")}
        for name, mutate in mutations.items():
            with self.subTest(name):
                self.forge(mutate)
                snapshot = tree(self.out)
                code, rep, text = self.mat("forged")
                self.assertEqual(code, 1, text)
                self.assertIn("MATERIALIZE_REPLAY_MISMATCH", codes_of(rep))
                self.assertEqual(tree(self.out), snapshot)  # nothing repaired, replaced or added
                self.assertFalse((self.out / modops.TM_LOCK_NAME).exists())
                for path, data in original.items():
                    path.write_bytes(data)
        self.assertEqual(tree(self.out / self.ident_name()), final_before)
        with self.subTest("reserialized receipt with other bytes"):
            self.forge(lambda d: None, raw=lambda d: json.dumps(d, sort_keys=True, separators=(",", ":")).encode())
            code, rep, text = self.mat("reformatted")
            self.assertEqual(code, 5, text)
            for path, data in original.items():
                path.write_bytes(data)
        code, rep, text = self.mat("clean")
        self.assertEqual((code, rep["materializer"]["receipt"]), (0, receipt), text)

    def refused_overlap(self, **kw):
        self.trial(probe=False, **kw)
        before = tree(self.mo2)
        for execute in (False, True):
            code, rep, text = self.mat("differs", execute=execute)
            self.assertEqual(code, 1, text)
            self.assertTrue({"MATERIALIZE_OVERLAP_REFUSED", "MATERIALIZE_SCOPE_REFUSED"} & set(codes_of(rep)), codes_of(rep))
            self.assertFalse(self.out.exists())
        self.assertEqual(tree(self.mo2), before)

    def test_a_differing_in_scope_overlap_of_the_same_size_is_refused_and_nothing_is_written(self):
        self.refused_overlap(ui={"UI Mod/core/meshes/actors/character/behaviors/a.hkx": b"behavior X"})

    def test_a_differing_in_scope_overlap_of_another_size_is_refused_and_nothing_is_written(self):
        self.refused_overlap(ui={"UI Mod/core/meshes/actors/character/behaviors/a.hkx": b"other"})

    def test_a_file_below_another_mods_in_scope_file_is_refused_and_nothing_is_written(self):
        self.refused_overlap(ui={"UI Mod/core/meshes/actors/character/behaviors/a.hkx/inner.hkx": b"x"})

    def test_differing_or_clashing_overlaps_outside_the_scope_are_allowed_and_counted_but_never_copied(self):
        self.trial(lib={"Lib 1.0/textures/shared/diff.dds": b"lib version", "Lib 1.0/textures/clash": b"a file here"},
                   ui={"UI Mod/core/textures/shared/diff.dds": b"ui version", "UI Mod/core/textures/clash/inner.dds": b"a folder"})
        receipt = self.committed()
        self.assertTrue({"AUDIT_LOOSE_DIFFERS", "AUDIT_LOOSE_FILE_FOLDER_CLASH"} <= set(receipt["audit"]["allowed_non_error_codes"]))
        self.assertGreaterEqual(receipt["scope"]["excluded_counts"].get("textures", 0), 4)
        self.assertFalse(any(e["dest"].startswith("textures") for e in receipt["entries"]))
        self.assertFalse((self.out / self.ident_name() / "textures").exists())

    def test_an_overlap_that_is_an_ancestor_of_the_scope_is_refused_by_the_gate(self):
        self.trial(probe=False, lib={"Lib 1.0/Nemesis_Engine": b"a file where the scope has a folder"},
                   ui={"UI Mod/core/Nemesis_Engine/mod/N/info.ini": b"[General]\n"})
        code, rep, text = self.mat("ancestor")
        self.assertEqual(code, 1, text)
        self.assertTrue({"MATERIALIZE_AUDIT_CODE", "MATERIALIZE_SCOPE_REFUSED", "MATERIALIZE_AUDIT_FAILED"} & set(codes_of(rep)), codes_of(rep))
        self.assertFalse(self.out.exists())

class MaterializeLockAndRollbackTests(MatFixture):
    def test_a_lock_replaced_during_the_run_is_left_and_reported_and_replay_never_locks(self):
        self.trial()
        lock, real = self.out / modops.TM_LOCK_NAME, modops.tm_journal_append

        def swap_lock(path, event, pins, create_new=False):
            if event["event"] == "COMMITTED":
                lock.unlink()
                lock.write_bytes(b"another owner")
            return real(path, event, pins, create_new)
        code, rep, text = self.mat("swapped", patches=[mock.patch.object(modops, "tm_journal_append", side_effect=swap_lock)])
        self.assertIn("MATERIALIZE_LOCK_LEFT", codes_of(rep))
        self.assertEqual(lock.read_bytes(), b"another owner")  # someone else's lock is never removed
        self.assertEqual(rep["materializer"]["receipt"]["status"], "COMPLETE")
        for execute in (False, True):
            code, rep, text = self.mat("blocked", execute=execute)
            self.assertEqual(code, 1, text)
            self.assertIn("MATERIALIZE_LOCKED", text + json.dumps(rep))
            self.assertEqual(lock.read_bytes(), b"another owner")
        lock.unlink()
        with mock.patch.object(modops, "tm_lock_create", side_effect=AssertionError("a replay must not lock")):
            code, rep, text = self.mat("replay")
        self.assertEqual(code, 0, text)

    def test_an_empty_preexisting_out_root_is_adopted_but_a_foreign_lock_or_entry_appearing_during_bootstrap_refuses(self):
        self.trial()
        self.out.mkdir()
        self.assertEqual(self.mat("empty")[0], 0)
        self.assertEqual((self.out / modops.TM_MARKER_NAME).read_bytes(), modops.TM_MARKER)
        real = modops.tm_lock_create
        for name, race, expect_code in (("foreign lock created first", lambda out: (out / modops.TM_LOCK_NAME).write_bytes(b"other"), 1),
                                        ("foreign entry appears after the lock", None, 5)):
            with self.subTest(name):
                shutil.rmtree(self.out, ignore_errors=True)
                self.out.mkdir()

                def lock(out, identity, mid, pins, budget, race=race, name=name):
                    if name.startswith("foreign lock"):
                        race(out)
                    created = real(out, identity, mid, pins, budget)
                    if race is None:
                        (out / "notes.txt").write_bytes(b"foreign")
                    return created
                code, rep, text = self.mat("bootstrap", patches=[mock.patch.object(modops, "tm_lock_create", side_effect=lock)])
                self.assertEqual(code, expect_code, text)
                self.assertFalse((self.out / self.ident_name()).exists())
                if race is not None:
                    self.assertEqual((self.out / modops.TM_LOCK_NAME).read_bytes(), b"other")  # a foreign lock is never removed
                else:
                    self.assertEqual((self.out / "notes.txt").read_bytes(), b"foreign")
                    self.assertFalse(any(p.is_file() and p.suffix == ".hkx" for p in self.out.rglob("*")))

    def test_a_rollback_folder_planted_as_a_junction_never_receives_the_published_output(self):
        self.trial()
        decoy = self.decoy_dir()
        before = tree(decoy)
        real = modops.tm_write_new

        def plant(path, data, pins):
            if path.name == "receipt.json":
                junction(self.attempts()[0] / "rollback", decoy)
                raise modops.ModopsError("SYNTHETIC_RECEIPT_WRITE", "fault at the commit point")
            return real(path, data, pins)
        code, rep, text = self.mat("planted", patches=[mock.patch.object(modops, "tm_write_new", side_effect=plant)])
        self.assertEqual(code, 5, text)
        self.assertEqual(tree(decoy), before)
        final = self.out / self.ident_name()
        self.assertTrue(any(p.suffix == ".hkx" for p in final.rglob("*")))  # kept where it was published
        code, rep, text = self.mat("retry")
        self.assertEqual(code, 5, text)
        self.assertEqual(tree(decoy), before)

    def test_a_failed_rollback_keeps_the_stage_and_blocks_every_retry_until_a_person_resolves_it(self):
        self.trial()
        with mock.patch.object(Path, "unlink", side_effect=PermissionError(13, "synthetic removal refusal")):
            code, rep, text = self.mat("failed", patches=[self.fail_copy()])
        self.assertEqual(code, 5, text)
        stage = self.attempts()[0] / "stage"
        kept = tree(stage)
        self.assertTrue(kept)
        for execute in (False, True):
            code, rep, text = self.mat("retry", execute=execute)
            self.assertEqual(code, 5, text)
            self.assertEqual(tree(stage), kept)
            self.assertFalse((self.out / self.ident_name()).exists())
            self.assertFalse((self.out / modops.TM_LOCK_NAME).exists())

    def test_foreign_content_in_the_stage_or_the_published_folder_is_retained_and_never_deleted(self):
        self.trial()
        real_verify, real_write = modops.tm_verify_tree, modops.tm_write_new
        stage_calls = [0]

        def foreign_in_stage(root, expected, budget, *a, **kw):
            if Path(root).name == "stage" and stage_calls[0] == 0:
                stage_calls[0] += 1
                (Path(root) / "foreign.txt").write_bytes(b"a foreign writer")
            return real_verify(root, expected, budget, *a, **kw)
        code, rep, text = self.mat("stage", patches=[mock.patch.object(modops, "tm_verify_tree", side_effect=foreign_in_stage)])
        self.assertEqual(code, 5, text)
        stage = self.attempts()[0] / "stage"
        self.assertEqual((stage / "foreign.txt").read_bytes(), b"a foreign writer")
        self.assertEqual(self.events(self.attempts()[0])[-1]["event"], "ROLLBACK_FAILED")
        code, rep, text = self.mat("retry")
        self.assertEqual(code, 5, text)
        self.assertEqual((stage / "foreign.txt").read_bytes(), b"a foreign writer")
        shutil.rmtree(self.out)

        def foreign_in_final(path, data, pins):
            if path.name == "receipt.json":
                (self.out / self.ident_name() / "foreign.txt").write_bytes(b"a foreign writer")
                raise modops.ModopsError("SYNTHETIC_RECEIPT_WRITE", "fault at the commit point")
            return real_write(path, data, pins)
        code, rep, text = self.mat("final", patches=[mock.patch.object(modops, "tm_write_new", side_effect=foreign_in_final)])
        self.assertEqual(code, 5, text)
        final = self.out / self.ident_name()
        self.assertEqual((final / "foreign.txt").read_bytes(), b"a foreign writer")  # unproven output is left where it is
        self.assertTrue(any(p.suffix == ".hkx" for p in final.rglob("*")))
        code, rep, text = self.mat("final-retry")
        self.assertEqual(code, 5, text)
        self.assertEqual((final / "foreign.txt").read_bytes(), b"a foreign writer")


class MaterializeAuditPropagationTests(MatFixture):
    def surfaced(self, rep):
        """Every code the outer report carries: its own findings and the embedded nested audit's."""
        nested = rep.get("materializer", {}).get("audit", {})
        return set(codes_of(rep)) | {f["code"] for f in nested.get("findings", [])} | {h["code"] for h in nested.get("human_actions", [])}

    def test_every_nested_audit_refusal_is_carried_by_the_materializer_and_writes_nothing(self):
        self.trial()
        before = tree(self.mo2)
        lib = self.mo2 / "mods" / self.folders["ex.lib"]
        dds, meta = lib / "textures" / "lib" / "stone.dds", lib / "meta.ini"
        ml = self.pdir / "modlist.txt"
        other = self.dir / "other.json"
        other.write_bytes(b"{}")
        jp = self.attempt / "journal.jsonl"
        ui, lb, dl = (self.folders[c] for c in ("ex.ui", "ex.lib", "ex.dll"))
        header = modops.NI_LIST_HEADER + "\r\n"

        def flip():
            data = bytearray(dds.read_bytes())
            data[0] ^= 1
            dds.write_bytes(bytes(data))

        def forged():
            self.rewrite_receipt(lambda r: r["mods"][2].update(choices=["Main / Style / Light", "Main / Extras / (none)"]), journal=True)

        def rewrite(*lines):
            return lambda: ml.write_bytes((header + "".join(l + "\r\n" for l in lines)).encode())

        def overwrite():
            (self.mo2 / "overwrite" / "textures").mkdir(parents=True)
            (self.mo2 / "overwrite" / "textures" / "late.dds").write_bytes(b"generated later")

        def foreign():
            stranger = self.mo2 / "mods" / f"Stranger -nm-{self.iid}"
            stranger.mkdir()
            (stranger / "meta.ini").write_bytes(f"[modops]\nnewModlistInstall={self.iid}\n".encode())
        plan, cands = ("--plan", str(self.dir / "plan.json")), ("--candidates", str(self.dir / "c.json"))
        cases = (
            ("malformed receipt", lambda: self.receipt.write_bytes(b"{"), (), "AUDIT_RECEIPT_INVALID"),
            ("installed byte flipped", flip, (), "AUDIT_ASSET_CHANGED"),
            ("file added", lambda: (lib / "textures" / "added.dds").write_bytes(b"added"), (), "AUDIT_ASSET_ADDED"),
            ("file removed", lambda: dds.unlink(), (), "AUDIT_ASSET_MISSING"),
            ("identity lost", lambda: meta.write_bytes(meta.read_bytes().replace(b"candidate=ex.lib", b"candidate=ex.other")), (),
             "AUDIT_META_IDENTITY_LOST"),
            ("metadata rewritten", lambda: meta.write_bytes(meta.read_bytes().replace(b"\r\n", b"\n") + b"[installedFiles]\nsize=0\n"), (),
             "AUDIT_META_REWRITTEN"),
            ("priority changed", rewrite(f"+{lb}", f"+{ui}", f"+{dl}"), (), "AUDIT_PROFILE_PRIORITY_CHANGED"),
            ("trial mod disabled", rewrite(f"+{ui}", f"-{lb}", f"+{dl}"), (), "AUDIT_PROFILE_MOD_NOT_ENABLED"),
            ("unmanaged entry", lambda: ml.write_bytes(ml.read_bytes() + b"*Unmanaged: Foreign\r\n"), (), "AUDIT_PROFILE_UNMANAGED"),
            ("unknown profile file", lambda: (self.pdir / "notes.txt").write_bytes(b"x"), (), "AUDIT_PROFILE_UNKNOWN_ENTRY"),
            ("overwrite content", overwrite, (), "AUDIT_OVERWRITE_ACTIVE"),
            ("foreign suffix folder", foreign, (), "AUDIT_FOREIGN_SUFFIX"),
            ("other plan", lambda: None, ("--plan", str(other)), "AUDIT_PLAN_OTHER"),
            ("other candidates", lambda: None, ("--candidates", str(other)), "AUDIT_CANDIDATES_OTHER"),
            ("forged receipt against the bound plan", forged, plan + cands, "AUDIT_PLAN_MISMATCH"))
        for name, change, extra, expect in cases:
            with self.subTest(name), self.kept(self.receipt, jp, dds, meta, ml):
                try:
                    change()
                    code, rep, text = self.mat("audit", extra=extra)
                    self.assertEqual(code, 1, text)
                    self.assertIn(expect, self.surfaced(rep))
                    self.assertIn("MATERIALIZE_AUDIT_REFUSED:" + expect, codes_of(rep))  # same code, in the outer report
                    self.assertFalse(self.out.exists())
                finally:
                    (lib / "textures" / "added.dds").unlink(missing_ok=True)
                    (self.pdir / "notes.txt").unlink(missing_ok=True)
                    shutil.rmtree(self.mo2 / "overwrite", ignore_errors=True)
                    for stranger in (self.mo2 / "mods").glob("Stranger*"):
                        shutil.rmtree(stranger)
        self.assertEqual(tree(self.mo2), before)

    def test_facts_the_auditor_derives_again_refuse_the_materializer_too(self):
        self.trial()
        real = modops.skse_plugin_info

        def later_view(path):
            return real(path) | {"verdict": "REJECT", "detail": "synthetic later verdict"}
        with mock.patch.object(modops, "skse_plugin_info", later_view):
            code, rep, text = self.mat("facts")
        self.assertEqual(code, 1, text)
        self.assertIn("MATERIALIZE_AUDIT_REFUSED:AUDIT_SKSE_REJECT", codes_of(rep))
        self.assertFalse(self.out.exists())
        with mock.patch.object(modops, "audit_plugin_facts", side_effect=ValueError("synthetic malformed header")):
            code, rep, text = self.mat("malformed")
        self.assertEqual(code, 1, text)
        self.assertIn("MATERIALIZE_AUDIT_REFUSED:AUDIT_PLUGIN_MALFORMED", codes_of(rep))
        self.assertFalse(self.out.exists())

    def second_audit_after(self, change):
        real, calls = modops.tm_nested_audit, [0]

        def audit(args):
            calls[0] += 1
            if calls[0] == 2:
                change()
            return real(args)
        return mock.patch.object(modops, "tm_nested_audit", side_effect=audit)

    def test_a_source_changed_between_the_two_audits_rolls_the_stage_back_and_a_retry_completes(self):
        self.trial()
        a = self.hkx / "a.hkx"
        ml, ini = self.pdir / "modlist.txt", self.mo2 / "ModOrganizer.ini"
        lock = self.mo2 / "modops" / "new-installs" / modops.NI_LOCK
        plan = self.dir / "plan.json"

        def flip():
            data = bytearray(a.read_bytes())
            data[0] ^= 1
            a.write_bytes(bytes(data))
        cases = (
            ("in-scope byte flipped after it was copied", flip, ()),
            ("benign profile rewrite", lambda: ml.write_bytes(b"\xef\xbb\xbf" + ml.read_bytes()), ()),
            ("installer lock appears", lambda: lock.write_bytes(b"a concurrent installer"), ()),
            ("overwrite content appears", lambda: ((self.mo2 / "overwrite").mkdir(),
                                                   (self.mo2 / "overwrite" / "late.txt").write_bytes(b"late")), ()),
            ("ModOrganizer.ini rewritten", lambda: ini.write_bytes(ini.read_bytes() + b"[Settings]\r\n"), ()),
            ("bound plan changed", lambda: plan.write_bytes(plan.read_bytes() + b" "), ("--plan", str(plan))))
        for n, (name, change, extra) in enumerate(cases):
            self.out = self.dir / f"race-{n}"
            with self.subTest(name), self.kept(a, ml, ini, plan):
                try:
                    code, rep, text = self.mat("race", patches=[self.second_audit_after(change)], extra=extra)
                    self.assertEqual(code, 1, text)
                    self.assertFalse((self.out / self.ident_name()).exists())
                    self.assertFalse((self.out / modops.TM_LOCK_NAME).exists())
                    self.assertFalse((self.attempts()[-1] / "stage").exists())
                    self.assertEqual(self.events(self.attempts()[-1])[-1]["event"], "ROLLED_BACK")
                finally:
                    lock.unlink(missing_ok=True)
                    shutil.rmtree(self.mo2 / "overwrite", ignore_errors=True)
        self.out = self.dir / "race-retry"
        receipt = self.committed("retry")
        self.assertEqual(receipt["status"], "COMPLETE")


class MaterializeGateTableTests(MatFixture):
    BLOCKING = ("AUDIT_META_REWRITTEN", "AUDIT_CONTAINERS_NOT_PARSED", "AUDIT_OVERWRITE_ACTIVE", "AUDIT_PROFILE_UNMANAGED",
                "AUDIT_PROFILE_UNKNOWN_ENTRY", "AUDIT_MO2_PATHS_CUSTOM", "AUDIT_FOREIGN_SUFFIX", "AUDIT_STATE_UNKNOWN_ENTRY",
                "AUDIT_JOURNAL_TORN", "AUDIT_RECOVERY_UNREFERENCED", "AUDIT_FACTS_DIFFER", "AUDIT_FINDINGS_TRUNCATED",
                "INSTALL_COMPLETE", "FOMOD_PICK", "SOMETHING_NEW")

    def setUp(self):
        super().setUp()
        self.trial()
        args = types.SimpleNamespace(target_mo2=str(self.mo2), receipt=str(self.receipt), plan=None, candidates=None, max_files=2_000_000,
                                     max_hash_mib=1_048_576, max_copy_mib=1_048_576, min_free_mib=0, out_root=str(self.out))
        outer = modops.StageReport("gate-test")
        modops._REPORTS.append(outer)
        try:
            with mock.patch.object(modops, "require_tools_closed"):
                _, self.doc, self.receipt_doc, self.projection = modops.tm_nested_audit(args)
        finally:
            modops._REPORTS.pop()

    def gate(self, doc=None, findings=(), humans=(), receipt=None):
        nested = types.SimpleNamespace(sections={"audit": doc if doc is not None else self.doc},
                                       findings=list(findings), human_actions=list(humans))
        return modops.tm_audit_gate(nested, receipt or self.receipt_doc, self.projection)

    def refused(self, code, **kw):
        with self.assertRaises(modops.ModopsError) as caught:
            self.gate(**kw)
        self.assertEqual(caught.exception.code, code)

    def test_the_unmodified_audit_passes_and_only_the_closed_code_table_is_allowed(self):
        self.gate()
        for code in ("AUDIT_COMMIT_UNRECORDED", "AUDIT_ATTEMPT_ABANDONED", "AUDIT_RECORDS_NOT_ANALYSED"):
            self.gate(findings=[{"code": code, "severity": "info"}])
            self.gate(humans=[{"code": code, "text": "1 case(s)"}])
        for code in self.BLOCKING:
            with self.subTest(code):
                self.refused("MATERIALIZE_AUDIT_CODE", findings=[{"code": code, "severity": "warn"}])
                self.refused("MATERIALIZE_AUDIT_CODE", humans=[{"code": code, "text": "1 case(s)"}])

    def test_overlap_truncation_passes_only_with_complete_receipt_proof(self):
        # Second deliberate reversal: AUDIT_OVERLAPS_TRUNCATED is conditional, not always BLOCKING.
        # Authorized by private-evidence/reviews/overlap-relevance-d2-20261006/PLAN-R3.md; all other table codes stay.
        for case in ("identical", "excluded", "relevant", "clash"):
            receipt = copy.deepcopy(self.receipt_doc)
            path = "meshes/truncated.txt" if case == "relevant" else "meshes/truncated.nif"
            receipt["mods"][0]["inventory"]["files"][path] = [1, "0" * 64]
            if case == "clash":
                receipt["mods"][1]["inventory"]["dirs"].append(path)
            else:
                receipt["mods"][1]["inventory"]["files"][path] = [1, ("0" if case == "identical" else "1") * 64]
            for channel in ("findings", "humans"):
                kw = {channel: [{"code": "AUDIT_OVERLAPS_TRUNCATED", "severity": "warn"}]}
                with self.subTest(case=case, channel=channel):
                    if case in ("relevant", "clash"):
                        self.refused("MATERIALIZE_AUDIT_CODE", receipt=receipt, **kw)
                    else:
                        self.gate(receipt=receipt, **kw)

    def test_loose_overlap_codes_pass_only_when_every_key_is_proven_outside_the_scope(self):
        def with_files(mod_index, files):
            receipt = copy.deepcopy(self.receipt_doc)
            for mod, extra in zip(receipt["mods"], files):
                mod["inventory"]["files"].pop("meta.ini", None)  # every mod holds one; MO2 never serves it, so it is no overlap
                mod["inventory"]["files"].update({p: [len(d), sha(d)] for p, d in extra.items()})
            return receipt
        differs, clash = "AUDIT_LOOSE_DIFFERS", "AUDIT_LOOSE_FILE_FOLDER_CLASH"
        for code in (differs, clash):
            for kind in ("finding", "human"):
                kw = {"findings": [{"code": code, "severity": "warn"}]} if kind == "finding" else {"humans": [{"code": code, "text": "1 case(s)"}]}
                with self.subTest(f"{code} {kind}"):
                    self.refused("MATERIALIZE_AUDIT_CODE", receipt=with_files(0, [{}, {}, {}]), **kw)  # no overlap at all: nothing is proven
        outside = with_files(0, [{"textures/x.dds": b"one"}, {"textures/x.dds": b"two"}])
        inside = with_files(0, [{"meshes/x.hkx": b"one"}, {"meshes/x.hkx": b"two"}])
        ancestor = with_files(0, [{"Nemesis_Engine": b"file"}, {"Nemesis_Engine/mod/N/info.ini": b"i"}])
        self.gate(findings=[{"code": differs, "severity": "warn"}], receipt=outside)
        self.gate(humans=[{"code": differs, "text": "1 case(s)"}], receipt=outside)
        for name, receipt in (("in scope", inside),):
            with self.subTest(name):
                self.refused("MATERIALIZE_AUDIT_CODE", findings=[{"code": differs, "severity": "warn"}], receipt=receipt)
                self.refused("MATERIALIZE_AUDIT_CODE", humans=[{"code": differs, "text": "1 case(s)"}], receipt=receipt)
        with self.subTest("file below an in-scope root's ancestor"):
            self.refused("MATERIALIZE_AUDIT_CODE", humans=[{"code": clash, "text": "1 case(s)"}], receipt=ancestor)

    def test_statuses_binding_and_generation_diagnostics_outside_the_gate_are_refused(self):
        def mutated(change):
            doc = copy.deepcopy(self.doc)
            change(doc)
            return doc
        cases = {
            "result FAIL": (lambda d: d.update(result="FAIL"), "MATERIALIZE_AUDIT_FAILED"),
            "result STOPPED": (lambda d: d.update(result="STOPPED"), "MATERIALIZE_AUDIT_FAILED"),
            "input integrity": (lambda d: d["statuses"].update(input_integrity="FAIL"), "MATERIALIZE_AUDIT_STATUS"),
            "content integrity": (lambda d: d["statuses"].update(content_integrity="METADATA_REWRITTEN"), "MATERIALIZE_AUDIT_STATUS"),
            "profile": (lambda d: d["statuses"].update(profile="NEEDS_HUMAN"), "MATERIALIZE_AUDIT_STATUS"),
            "plugin order": (lambda d: d["statuses"].update(plugin_order="FAIL"), "MATERIALIZE_AUDIT_STATUS"),
            "container layer": (lambda d: d["statuses"].update(container_layer="NOT_ANALYSED"), "MATERIALIZE_AUDIT_STATUS"),
            "record layer": (lambda d: d["statuses"].update(record_layer="PASS"), "MATERIALIZE_AUDIT_STATUS"),
            "missing status": (lambda d: d["statuses"].pop("profile"), "MATERIALIZE_AUDIT_STATUS"),
            "invalidated": (lambda d: d.update(invalidated={"changed": ["profile"]}), "MATERIALIZE_AUDIT_BINDING"),
            "enabled order": (lambda d: d["profile"]["enabled"].reverse(), "MATERIALIZE_AUDIT_BINDING"),
            "priority basis": (lambda d: d["loose_layer"].update(priority="declared"), "MATERIALIZE_AUDIT_BINDING"),
            "generation status": (lambda d: d["generation_inputs"].update(status="INVALIDATED"), "MATERIALIZE_GENERATION_BLOCKER"),
            "generation blockers": (lambda d: d["generation_inputs"].update(blocker_count=1), "MATERIALIZE_GENERATION_BLOCKER"),
            "generation missing": (lambda d: d.pop("generation_inputs"), "MATERIALIZE_GENERATION_BLOCKER")}
        for name, (change, code) in cases.items():
            with self.subTest(name):
                self.refused(code, doc=mutated(change))
        self.refused("MATERIALIZE_AUDIT_FAILED", findings=[{"code": "AUDIT_ASSET_CHANGED", "severity": "error"}])
        with self.assertRaises(modops.ModopsError):
            modops.tm_audit_gate(types.SimpleNamespace(sections={}, findings=[], human_actions=[]), self.receipt_doc, self.projection)


BIG = {"meshes/actors/character/behaviors/big.hkx": os.urandom(400 << 10)}


class MaterializeRepairTests(MatFixture):
    """Regressions for the ten findings of the Astra exact-diff review of the first implementation."""

    def root(self):
        self.count = getattr(self, "count", 0) + 1
        out = self.dir / f"rp-{self.count}"
        return out, self.managed(out)

    def seed(self, idir, names, stamp=ATTEMPT, **kw):
        adir = idir / stamp
        self.seed_journal(adir, names, **kw)
        return adir

    def publish_final(self, out, names, stamp=ATTEMPT):
        final = out / self.ident_name()
        self.winners_into(final)
        st = os.lstat(final)
        return final, self.seed(out / modops.TM_STATE_NAME / self.ident_name(), names, stamp=stamp, dir_id=(st.st_dev, st.st_ino))

    def forge(self, mutate):
        rp, adir = self.out / modops.TM_STATE_NAME / self.ident_name() / "receipt.json", self.attempts()[-1]
        doc = json.loads(rp.read_text(encoding="utf-8"))
        mutate(doc)
        data = modops.plan_json_bytes(doc)
        rp.write_bytes(data)
        events = self.events(adir)
        for ev in events:
            if ev["event"] in ("VERIFIED", "COMMITTED"):
                ev["receipt_sha256"] = hashlib.sha256(data).hexdigest()
        (adir / "journal.jsonl").write_bytes(b"".join(
            (json.dumps(e, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n").encode() for e in events))

    def recording_verifier(self):
        real, lists = modops.tm_verify_tree, []

        def verify(root, expected, budget, *a, **kw):
            lists.append(budget)
            return real(root, expected, budget, *a, **kw)
        return lists, lambda: mock.patch.object(modops, "tm_verify_tree", side_effect=verify)

    # 1 -- a report may not land in another materialization's output root
    def test_a_report_below_any_materializer_marker_is_refused_before_a_writer_exists(self):
        self.trial()
        self.committed()
        ident = self.ident_name()
        receipt = self.out / modops.TM_STATE_NAME / ident / "receipt.json"
        alias = self.dir / "alias-of-a"
        junction(alias, self.out)
        before, receipt_bytes = tree(self.out), receipt.read_bytes()
        other = self.dir / "root-b"
        cases = (("the committed receipt", receipt), ("a journal folder", self.attempts()[0] / "x.json"),
                 ("beside the marker", self.out / "r.json"), ("inside the published folder", self.out / ident / "r.json"),
                 ("through a junction to the root", alias / "r.json"))
        for name, report in cases:
            for execute in (False, True):
                with self.subTest(name, execute=execute):
                    code, _, text = self.mat("foreign", execute=execute, out=other, report=report)
                    self.assertEqual(code, 1, text)
                    self.assertIn("no report may be written", text)
                    self.assertEqual((receipt.read_bytes(), tree(self.out)), (receipt_bytes, before))
                    self.assertFalse(other.exists())
        code, rep, text = self.mat("clean", execute=False, out=other, report=self.dir / "ev" / "fine.json")
        self.assertEqual(code, 0, text)  # an ordinary report location is unaffected

    # 2 -- an uninspectable stage or rollback is never absent
    def test_an_uninspectable_stage_or_rollback_of_an_earlier_attempt_blocks_with_exit_5(self):
        self.trial()
        for label, names, folder in (("stage", ["BEGIN", "STAGE_CREATED"], "stage"),
                                     ("rollback", ["BEGIN", "STAGE_CREATED", "ROLLED_BACK"], "rollback")):
            out, idir = self.root()
            adir = self.seed(idir, names)
            if folder == "stage":
                (adir / "stage" / "meshes").mkdir(parents=True)
                (adir / "stage" / "meshes" / "partial.hkx").write_bytes(b"half written")
            else:
                self.winners_into(adir / "rollback" / "published")
            before = tree(out)
            for execute in (False, True):
                with self.subTest(label, execute=execute):
                    code, rep, text = self.mat("unknown", execute=execute, out=out, patches=[denied([adir / folder])])
                    self.assertEqual(code, 5, text)
                    self.assertEqual(tree(out), before)
                    self.assertFalse((out / modops.TM_LOCK_NAME).exists())
                    self.assertEqual(len(self.attempts(out)), 1)

    # 3 -- an existing rollback folder is pinned before the take-back rename
    def test_an_existing_rollback_folder_swapped_after_validation_never_receives_the_published_output(self):
        self.trial()
        names = ["BEGIN", "STAGE_CREATED", "PUBLISH", "PUBLISHED"]
        real_dir, real_pin = modops.tm_state_dir, modops.tm_pin_existing
        for label, target in (("swapped after validation", "tm_state_dir"), ("swapped after pinning", "tm_pin_existing")):
            with self.subTest(label):
                out, idir = self.root()
                final, adir = self.publish_final(out, names)
                (adir / "rollback").mkdir()
                decoy = self.decoy_dir(f"decoy-{self.count}")
                decoy_before, final_before = tree(decoy), tree(final)

                def swap(path):
                    os.rmdir(path)
                    junction(path, decoy)

                def state_dir(path, what):
                    result = real_dir(path, what)
                    if what == "rollback" and Path(path).name == "rollback":
                        swap(path)
                    return result

                def pin_existing(path, pins):
                    real_pin(path, pins)
                    if Path(path).name == "rollback":
                        swap(path)
                hook = mock.patch.object(modops, target, state_dir if target == "tm_state_dir" else pin_existing)
                code, rep, text = self.mat("rollback-swap", out=out, patches=[hook])
                self.assertEqual(code, 5, text)
                self.assertEqual(tree(decoy), decoy_before)
                self.assertEqual(tree(final), final_before)  # the published folder was not moved into the junction or deleted

    # 4 -- bootstrap keeps the read-only preflight identities
    def test_state_or_identity_folders_replaced_by_identical_copies_after_preflight_are_detected(self):
        self.trial()
        real_root, real_lock = modops.tm_managed_root, modops.tm_lock_create

        def replaced_by_copy(path):
            copy, original = self.dir / f"copy-{self.count}", self.dir / f"original-{self.count}-{path.name}"
            shutil.copytree(path, copy)
            path.rename(original)
            copy.rename(path)
        for label, which, when in (("state at bootstrap", "state", "bootstrap"), ("identity at bootstrap", "identity", "bootstrap"),
                                   ("state at the lock", "state", "lock"), ("identity at the lock", "identity", "lock")):
            with self.subTest(label):
                out, idir = self.root()
                self.seed(idir, ["BEGIN"])
                victim = idir if which == "identity" else out / modops.TM_STATE_NAME

                def managed_root(o, create, *a, **kw):
                    if create:
                        replaced_by_copy(victim)
                    return real_root(o, create, *a, **kw)

                def lock(*a, **kw):
                    replaced_by_copy(victim)
                    return real_lock(*a, **kw)
                hook = mock.patch.object(modops, "tm_managed_root", managed_root) if when == "bootstrap" else \
                    mock.patch.object(modops, "tm_lock_create", lock)
                code, rep, text = self.mat("replaced", out=out, patches=[hook])
                self.assertEqual(code, 5, text)
                self.assertEqual(len(self.attempts(out)), 1)  # no new attempt was begun in the replacement
                self.assertFalse((out / modops.TM_LOCK_NAME).exists())
                self.assertFalse((out / self.ident_name()).exists())

    # 5 -- the verifier's second enumeration is bounded too
    def test_the_final_entry_set_recheck_stops_at_the_first_unexpected_entry(self):
        tree_root = self.root_dir = Path(tempfile.mkdtemp(dir=self.dir))
        (tree_root / "meshes").mkdir()
        data = b"verified output bytes" * 30
        victim = tree_root / "meshes" / "a.hkx"
        victim.write_bytes(data)
        expected = {"meshes/a.hkx": [len(data), sha(data)]}

        def flood(_):
            for i in range(400):
                (tree_root / f"foreign{i}.bin").write_bytes(b"x")
        real, seen = os.scandir, []

        class Counting:
            def __init__(self, path):
                self.scan = real(path)

            def __enter__(self):
                self.scan.__enter__()
                return self

            def __iter__(self):
                for entry in self.scan:
                    seen.append(entry.name)
                    yield entry

            def __exit__(self, *exc):
                return self.scan.__exit__(*exc)
        patch, _ = opened([victim], on_read=flood)
        with patch, mock.patch.object(os, "scandir", Counting):
            with self.assertRaises(modops.ModopsError) as caught:
                modops.tm_verify_tree(tree_root, expected, [1 << 20], max_entries=4)
        self.assertEqual(caught.exception.code, "MATERIALIZE_OUTPUT_UNPROVEN")
        self.assertLessEqual(len(seen), 6)  # two entries enumerated first, at most two more before the refusal

    # 6 -- one invocation-wide hash budget
    def test_every_reader_of_an_invocation_charges_one_budget_that_is_never_replenished(self):
        self.trial(dll=BIG)
        payload = len(BIG["meshes/actors/character/behaviors/big.hkx"])
        limit = 8 << 20
        extra = ("--max-hash-mib", "8")
        lists, hook = self.recording_verifier()
        with hook():
            code, rep, text = self.mat("first", extra=extra)
        self.assertEqual(code, 0, text)
        self.assertEqual(len({id(b) for b in lists}), 1)
        self.assertGreater(limit - lists[0][0], 3 * payload)  # copy, stage proof and final proof plus the small readers
        lists.clear()
        with hook():
            code, rep, text = self.mat("replay", extra=extra)
        self.assertEqual(code, 0, text)
        self.assertEqual(len(lists), 1)
        self.assertGreater(limit - lists[0][0], payload)  # the replay proof shares the invocation's budget with the readers before it
        out, idir = self.root()
        final, adir = self.publish_final(out, ["BEGIN", "STAGE_CREATED", "PUBLISH", "PUBLISHED"])
        lists.clear()
        with hook():
            code, rep, text = self.mat("recover", out=out, extra=extra)
        self.assertEqual(code, 0, text)
        self.assertGreaterEqual(len(lists), 4)  # recovery proves the folder twice, then the stage and the final folder
        self.assertEqual(len({id(b) for b in lists}), 1)
        self.assertGreater(limit - lists[0][0], 5 * payload)

    def test_an_exhausted_budget_keeps_the_published_output_instead_of_replenishing_for_rollback(self):
        self.trial(dll=BIG)
        extra = ("--max-hash-mib", "1")
        lists, hook = self.recording_verifier()
        with hook():
            code, rep, text = self.mat("exhausted", extra=extra)
        self.assertEqual(code, 5, text)
        self.assertIn("MATERIALIZE_ROLLBACK_FAILED", codes_of(rep))
        self.assertEqual(len({id(b) for b in lists}), 1)
        final = self.out / self.ident_name()
        expected = self.ids()[2]["inventory"]
        self.assertEqual({p.relative_to(final).as_posix(): p.read_bytes() for p in final.rglob("*") if p.is_file()},
                         {k: BIG[k] for k in expected})  # not moved, not deleted
        self.assertFalse((self.attempts()[0] / "rollback").exists())
        self.assertEqual(self.events(self.attempts()[0])[-1]["event"], "ROLLBACK_FAILED")
        self.assertFalse((self.out / modops.TM_LOCK_NAME).exists())
        before = tree(self.out)
        code, rep, text = self.mat("retry")
        self.assertEqual(code, 5, text)  # a retry with a fresh budget still may not touch or replace the retained output
        self.assertEqual(tree(self.out), before)

    # 7 -- identity and receipt bind the profile bytes the audit read now
    def test_identity_and_receipt_follow_the_current_profile_list_bytes(self):
        self.trial()
        first = self.committed("first")
        first_root = self.out / first["destination"]["folder"]
        first_before, first_receipt = tree(first_root), (self.out / modops.TM_STATE_NAME / first["destination"]["folder"] / "receipt.json").read_bytes()
        for name in ("modlist.txt", "plugins.txt", "loadorder.txt"):
            with self.subTest(name):
                path = self.pdir / name
                original = path.read_bytes()
                path.write_bytes(b"\xef\xbb\xbf" + original)
                try:
                    code, rep, text = self.mat("bom")
                    self.assertEqual(code, 0, text)
                    second = rep["materializer"]["receipt"]
                finally:
                    path.write_bytes(original)
                self.assertNotEqual(second["mid"], first["mid"])
                actual = sha(b"\xef\xbb\xbf" + original)
                self.assertEqual(second["profile"]["list_sha256"][name], actual)
                self.assertEqual(second["identity"]["profile_list_sha256"][name], actual)
                self.assertNotEqual(first["profile"]["list_sha256"][name], actual)
                self.assertEqual(tree(first_root), first_before)
        code, rep, text = self.mat("replay")
        self.assertEqual((code, rep["materializer"]["receipt"]), (0, first), text)
        self.assertEqual((self.out / modops.TM_STATE_NAME / first["destination"]["folder"] / "receipt.json").read_bytes(), first_receipt)

    # 8 -- exact receipt types
    def test_replay_rejects_receipts_whose_values_only_compare_equal(self):
        self.trial()
        self.committed()
        original = {p: p.read_bytes() for p in (self.out / modops.TM_STATE_NAME).rglob("*") if p.is_file()}
        mutations = {
            "generation_ready 0": lambda d: d.update(generation_ready=0),
            "runtime_ready 0": lambda d: d.update(runtime_ready=0),
            "accepted 0": lambda d: d.update(accepted=0),
            "authorizes_generation 0": lambda d: d.update(authorizes_generation=0),
            "attempt is a list": lambda d: d.update(attempt=["x"]),
            "attempt is a number": lambda d: d.update(attempt=7),
            "bytes as float": lambda d: d["entries"][0].update(bytes=float(d["entries"][0]["bytes"])),
            "inventory size as float": lambda d: d["destination"]["inventory"].update(
                {(k := next(iter(d["destination"]["inventory"]))): [float(d["destination"]["inventory"][k][0]), d["destination"]["inventory"][k][1]]})}
        for name, mutate in mutations.items():
            with self.subTest(name):
                self.forge(mutate)
                snapshot = tree(self.out)
                code, rep, text = self.mat("typed")
                self.assertEqual(code, 1, text)
                self.assertIn("MATERIALIZE_REPLAY_MISMATCH", codes_of(rep))
                self.assertEqual(tree(self.out), snapshot)
                self.assertFalse((self.out / modops.TM_LOCK_NAME).exists())
                for path, data in original.items():
                    path.write_bytes(data)
        code, rep, text = self.mat("restored")
        self.assertEqual(code, 0, text)

    # 9 -- the complete managed layout must fit the path bound
    def test_the_final_stage_and_rollback_layout_must_fit_the_windows_path_bound(self):
        self.trial()
        longest = len("meshes/actors/character/behaviors/a.hkx")
        ident, attempt = len("0123456789ab-0123456789ab"), len(ATTEMPT)
        fits = 259 - (1 + len(modops.TM_STATE_NAME) + 1 + ident + 1 + attempt + 1 + len("rollback") + 1 + len("published") + 1) - longest

        def out_of(length):
            room = length - len(str(self.dir)) - 1
            self.assertGreater(room, 8)
            return self.dir / ("o" * room)
        self.assertEqual(len(str(out_of(fits))), fits)
        for length in (200, fits + 1):
            for execute in (False, True):
                with self.subTest(length=length, execute=execute):
                    out = out_of(length)
                    code, rep, text = self.mat("long", execute=execute, out=out)
                    self.assertEqual(code, 1, text)
                    self.assertIn("MATERIALIZE_PATH_LIMIT", codes_of(rep))
                    self.assertFalse(out.exists())
        out = out_of(fits)
        code, rep, text = self.mat("fits", execute=False, out=out)
        self.assertEqual(code, 0, text)
        code, rep, text = self.mat("fits-execute", out=out)
        self.assertEqual(code, 0, text)  # every managed path of the largest allowed root really exists

    # 10 -- the copy is reserved once
    def test_free_space_is_reserved_for_the_copy_only_before_it_is_made(self):
        self.trial(dll={"meshes/actors/character/behaviors/big.hkx": os.urandom(4 << 20)})
        payload, reserve = 4 << 20, 8 << 20

        def usage(free_at_start, extra_after_copy=0):
            def disk_usage(path):
                staged = sum(p.stat().st_size for p in self.out.rglob("*") if p.is_file()) if self.out.exists() else 0
                extra = extra_after_copy if staged >= payload else 0
                return types.SimpleNamespace(total=1 << 40, used=0, free=free_at_start - staged - extra)
            return mock.patch.object(shutil, "disk_usage", disk_usage)
        with self.subTest("reserve plus one and a half payloads"), usage(reserve + payload * 3 // 2):
            code, rep, text = self.mat("space", extra=("--min-free-mib", "8"))
            self.assertEqual(code, 0, text)
            self.assertEqual(rep["materializer"]["receipt"]["status"], "COMPLETE")
        shutil.rmtree(self.out)
        with self.subTest("space consumed elsewhere during the copy is still refused after it"), \
                usage(reserve + payload * 6 // 5, extra_after_copy=payload // 2):
            code, rep, text = self.mat("space-after", extra=("--min-free-mib", "8"))
            self.assertEqual(code, 1, text)
            self.assertIn("MATERIALIZE_SPACE", codes_of(rep))
            self.assertEqual(self.events(self.attempts()[0])[-1]["event"], "ROLLED_BACK")
            self.assertFalse((self.attempts()[0] / "stage").exists())
        shutil.rmtree(self.out)
        with self.subTest("below the reserve plus the payload before the copy"), usage(reserve + payload * 9 // 10):
            code, rep, text = self.mat("space-before", extra=("--min-free-mib", "8"))
            self.assertEqual(code, 1, text)
            self.assertIn("MATERIALIZE_SPACE", codes_of(rep))
            self.assertFalse(self.out.exists())


    # repair 2 -- managed-state readers charge the invocation budget
    def test_managed_state_readers_charge_the_shared_budget_and_keep_their_own_caps(self):
        path = self.dir / "managed.bin"
        path.write_bytes(b"x" * 10_000)
        shared = [1 << 20]
        data, _ = modops.tm_plain_file(path, 64 * 1024, "materializer journal", shared)
        self.assertEqual((len(data), shared[0]), (10_000, (1 << 20) - 10_000))
        short = [9_999]
        with self.assertRaises(modops.ModopsError) as caught:
            modops.tm_plain_file(path, 64 * 1024, "materializer journal", short)
        self.assertEqual((caught.exception.code, short[0]), ("AUDIT_LIMIT", 9_999))  # refused before reading, not charged
        roomy = [1 << 30]
        with self.assertRaises(modops.ModopsError) as caught:
            modops.tm_plain_file(path, 9_999, "materializer journal", roomy)
        self.assertEqual((caught.exception.code, roomy[0]), ("MATERIALIZE_STATE_UNKNOWN", 1 << 30))  # the per-file cap still applies

    def test_marker_lock_journal_and_receipt_readers_all_use_the_invocation_budget(self):
        self.trial()
        real, calls = modops.audit_read, []

        def recording(path, hashes, limit, what, *a, **kw):
            if "materializer" in what:
                calls.append((what, id(hashes), limit))
            return real(path, hashes, limit, what, *a, **kw)
        lists, hook = self.recording_verifier()
        out, idir = self.root()
        self.seed(idir, ["BEGIN", "ROLLED_BACK"])
        seen = set()
        for name, target in (("first", self.out), ("replay", self.out), ("abandoned", out)):
            calls.clear()
            lists.clear()
            with hook(), mock.patch.object(modops, "audit_read", recording):
                code, rep, text = self.mat(name, out=target)
            self.assertEqual(code, 0, text)
            self.assertEqual(len({ident for _, ident, _ in calls}), 1, (name, calls))  # one list for every managed-state reader
            if lists:
                self.assertEqual({id(b) for b in lists}, {calls[0][1]})  # and it is the list the tree proofs charge
            seen |= {what for what, _, _ in calls}
        self.assertEqual(seen, {"materializer marker", "materializer lock", "owned materializer lock", "materializer journal",
                                "materializer receipt"})
    def test_a_journal_larger_than_the_remaining_budget_is_refused_not_read_for_free(self):
        self.trial()
        out, idir = self.root()
        adir = self.seed(idir, ["BEGIN", "ROLLED_BACK"])
        events = self.events(adir)
        events[0]["started"] = "s" * (2 << 20)
        (adir / "journal.jsonl").write_bytes(b"".join(
            (json.dumps(e, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n").encode() for e in events))
        before = tree(out)
        for execute in (False, True):
            with self.subTest(execute=execute):
                code, rep, text = self.mat("big-journal", out=out, execute=execute, extra=("--max-hash-mib", "1"))
                self.assertNotEqual(code, 0, text)
                self.assertIn("AUDIT_LIMIT", codes_of(rep))
                self.assertEqual(tree(out), before)
                self.assertFalse((out / modops.TM_LOCK_NAME).exists())
        code, rep, text = self.mat("big-journal-ok", out=out, execute=False, extra=("--max-hash-mib", "8"))
        self.assertEqual(code, 0, text)  # the same bytes are fine when the invocation budget covers them


    def test_initial_lock_verification_budget_is_checked_before_creating_the_lock(self):
        out = self.dir / "lock-budget"
        out.mkdir()
        identity, mid = {"install_id": "0123456789ab"}, "a" * 12
        stamp, nonce = "2026-09-30T00:00:00Z", "b" * 32
        payload = modops.plan_json_bytes({"pid": os.getpid(), "started": stamp, "nonce": nonce,
                                         "install_id": identity["install_id"], "mid": mid})
        with mock.patch.object(modops, "utc_now", return_value=stamp), \
                mock.patch.object(modops.uuid, "uuid4", return_value=types.SimpleNamespace(hex=nonce)):
            for available in (0, len(payload) - 1):
                budget = [available]
                with self.subTest(available=available), mock.patch.object(modops.os, "open", wraps=os.open) as opening:
                    with self.assertRaises(modops.ModopsError) as caught:
                        modops.tm_lock_create(out, identity, mid, [], budget)
                    self.assertEqual(caught.exception.code, "AUDIT_LIMIT")
                    opening.assert_not_called()
                    self.assertEqual(budget, [available])
                    self.assertEqual(list(out.iterdir()), [])
            budget = [len(payload)]
            path, ident, actual = modops.tm_lock_create(out, identity, mid, [], budget)
            self.assertEqual((actual, path.read_bytes(), budget), (payload, payload, [0]))
            self.assertEqual(ident, (path.stat().st_dev, path.stat().st_ino))

    # repair 2 -- the path bound counts UTF-16 code units
    def test_the_path_bound_counts_utf16_units_of_non_bmp_destinations(self):
        folder = "\U0001F600" * 20
        dest = f"meshes/{folder}/a.hkx"
        self.trial(dll={dest: b"non-bmp destination"})
        units = len(dest.encode("utf-16-le")) // 2
        self.assertEqual((len(dest), units), (33, 53))
        ident, attempt = len("0123456789ab-0123456789ab"), len(ATTEMPT)
        fits = 259 - (1 + len(modops.TM_STATE_NAME) + 1 + ident + 1 + attempt + 1 + len("rollback") + 1 + len("published") + 1) - units

        def out_of(length):
            room = length - len(str(self.dir)) - 1
            self.assertGreater(room, 8)
            return self.dir / ("o" * room)
        self.assertEqual(len(str(out_of(fits))), fits)
        for length in (fits + 1, fits + 20):  # within the bound when code points are counted, beyond it in UTF-16 units
            for execute in (False, True):
                with self.subTest(length=length, execute=execute):
                    out = out_of(length)
                    code, rep, text = self.mat("non-bmp-long", execute=execute, out=out)
                    self.assertEqual(code, 1, text)
                    self.assertIn("MATERIALIZE_PATH_LIMIT", codes_of(rep))
                    self.assertFalse(out.exists())
        out = out_of(fits)
        code, rep, text = self.mat("non-bmp-fits", execute=False, out=out)
        self.assertEqual(code, 0, text)
        code, rep, text = self.mat("non-bmp-fits-execute", out=out)
        self.assertEqual(code, 0, text)


def events_last(events):
    return events[-1]["event"]


if __name__ == "__main__":
    unittest.main()
