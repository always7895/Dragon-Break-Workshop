"""Offline cold-capacity plugin classification, inventory and mismatch regressions."""
import contextlib
import hashlib
import io
import json
import os
import struct
import unittest
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, modops
import modops_stability as stability
from test_smoke_sort import real_tes4


class PluginLightSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.table = self.base / "owner-bound-plugin-light.json"
        settings = mock.patch.dict(os.environ, {"MODOPS_PLUGIN_LIGHT": str(self.table)})
        settings.start()
        self.addCleanup(settings.stop)

    def plugin(self, provider, name, *, light=False, broken=False):
        folder = self.mo2 / "mods" / provider
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        if broken:
            path.write_bytes(b"broken TES4")
        else:
            data = bytearray(real_tes4())
            if light:
                struct.pack_into("<I", data, 8, stability.LIGHT_FLAG)
            path.write_bytes(data)
        return path

    def row(self, name="Example", plugin="Example.esp", *, light=None, modid=17, fileid=25):
        return self.entry(name, kind="local", modid=modid, fileid=fileid,
                          plugins=[plugin], light=light, archive=name + ".zip")

    def record(self, name, light, entries, *, rules=None):
        if rules is not None:
            self.ctx.rules = rules
        content = {"__policy__": {"generated_by": "test fixture"},
                   "plugins": {name: {"light": light, "owners": sorted(
                       stability.plugin_owner_id(e) for e in entries),
                       "rules": stability.plugin_light_rules_hash(
                           self.ctx.rules, entries)}}}
        modops.write_json(self.table, content)
        return content

    def budget(self, entries):
        result = stability.measure_plugin_budget(self.ctx, entries)
        self.assertEqual(result["full"] + result["light"],
                         result["measured"] + result["recorded"] +
                         result["assumed"] + result["unreadable"])
        self.assertEqual(result["recorded"],
                         result["recorded_full"] + result["recorded_light"])
        return result

    def test_valid_record_classifies_cold_uninstalled_plugin(self):
        entry = self.row()
        self.record("Example.esp", True, [entry])
        result = self.budget([entry])
        self.assertEqual((len(modops.BASE_MASTERS), 1), (result["full"], result["light"]))
        self.assertEqual((0, 1, len(modops.BASE_MASTERS), 0),
                         (result["measured"], result["recorded"], result["assumed"],
                          result["unreadable"]))
        self.assertEqual((0, 1), (result["recorded_full"], result["recorded_light"]))
        self.assertNotIn("Example.esp", result["provisional_plugins"])

    def test_installed_header_has_priority_over_record_and_unknown_catalogue(self):
        entry = self.row()
        self.record("Example.esp", True, [entry])
        self.plugin("Example", "Example.esp", light=False)
        result = self.budget([entry])
        self.assertEqual((len(modops.BASE_MASTERS) + 1, 0),
                         (result["full"], result["light"]))
        self.assertEqual((1, 0), (result["measured"], result["recorded"]))
        self.assertEqual([{"plugin": "Example.esp", "light": False}],
                         result["measured_plugin_classes"])

    def test_explicit_catalogue_full_overrides_a_light_record(self):
        entry = self.row(light=False)
        self.record("Example.esp", True, [entry])
        result = self.budget([entry])
        self.assertEqual((len(modops.BASE_MASTERS) + 1, 0, 0),
                         (result["full"], result["light"], result["recorded"]))
        self.assertEqual(len(modops.BASE_MASTERS) + 1, result["assumed"])

    def test_owner_set_change_falls_back_to_conservative_unknown(self):
        entry = self.row()
        self.record("Example.esp", True, [entry])
        other = self.row(name="Overlay", modid=18, fileid=26)
        result = self.budget([entry, other])
        self.assertEqual((0, len(modops.BASE_MASTERS) + 1),
                         (result["recorded"], result["full"]))
        self.assertIn("Example.esp", result["provisional_plugins"])

    def test_rule_inputs_changed_and_unrelated_rules_do_not_interfere(self):
        entry = self.row()
        self.record("Example.esp", True, [entry], rules={
            "variant_subdir": {"17:25": "Main"}})
        good = self.budget([entry])
        self.assertEqual(1, good["recorded"])
        self.ctx.rules["variant_subdir"]["17:25"] = "Other"
        stale = self.budget([entry])
        self.assertEqual(0, stale["recorded"])
        self.assertEqual(len(modops.BASE_MASTERS) + 1, stale["full"])
        self.ctx.rules["variant_subdir"]["17:25"] = "Main"
        self.ctx.rules["clear_esl_flags"] = {"999:999": ["Unrelated.esp"]}
        self.assertEqual(1, self.budget([entry])["recorded"])

    def test_translation_overlay_unknown_does_not_force_recorded_light_to_full(self):
        first = self.row(name="Base", light=True)
        overlay = self.row(name="Translation", light=None, modid=18, fileid=26)
        self.record("Example.esp", True, [first, overlay])
        result = self.budget([first, overlay])
        self.assertEqual((len(modops.BASE_MASTERS), 1, 1),
                         (result["full"], result["light"], result["recorded"]))
        self.assertEqual([], result["provisional_plugins"])

    def test_explicit_full_owner_wins_even_when_only_light_patch_is_pending(self):
        original = self.row("Original", "Shared.esp", light=False)
        replacement = self.row("Replacement", "Shared.esp", light=True,
                               modid=18, fileid=26)
        replacement["patch_for"] = ["Original"]
        self.plugin("Original", "Shared.esp", light=True)
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_bytes(b"+Original\n")
        self.record("Shared.esp", True, [original, replacement])
        result = self.budget([original, replacement])
        self.assertEqual((len(modops.BASE_MASTERS) + 1, 0),
                         (result["full"], result["recorded"]))

    def test_recorded_full_class_is_counted_not_assumed(self):
        entry = self.row()
        self.record("Example.esp", False, [entry])
        result = self.budget([entry])
        self.assertEqual((1, 0, len(modops.BASE_MASTERS)),
                         (result["recorded_full"], result["recorded_light"],
                          result["assumed"]))
        self.assertEqual(len(modops.BASE_MASTERS) + 1, result["full"])

    def test_loader_rejects_missing_bad_json_wrong_types_and_casefold_twins(self):
        self.assertEqual({}, stability.load_plugin_light_table())
        self.table.write_text("{broken", encoding="utf-8")
        self.assertEqual({}, stability.load_plugin_light_table())
        for invalid in ([], {}, {"plugins": []}, {"plugins": "not an object"}):
            modops.write_json(self.table, invalid)
            self.assertEqual({}, stability.load_plugin_light_table())
        entry = self.row()
        valid = {"light": True,
                 "owners": [stability.plugin_owner_id(entry)],
                 "rules": stability.plugin_light_rules_hash({}, [entry])}
        modops.write_json(self.table, {
            "__policy__": {"ignored": True},
            "plugins": {"Good.esp": valid, "good.ESP": valid,
                        "Safe.esl": valid, "Dir/Wrong.esp": valid,
                        "BadOwner.esp": {**valid, "owners": 5},
                        "BadClass.esp": {**valid, "light": 1},
                        "BadRules.esp": {**valid, "rules": None}}})
        self.assertEqual(["safe.esl"], list(stability.load_plugin_light_table()))
        self.assertEqual(True, stability.load_plugin_light_table()["safe.esl"]["light"])

    def test_canonical_rule_hash_includes_only_relevant_owner_inputs(self):
        row = self.row("Owner", "Owner.esp")
        rules = {
            "clear_esl_flags": {"17:25": ["Owner.esp"]},
            "variant_subdir": {"17:25": "Main"},
            "fomod_choices": {"17:25": ["Choose / A"]},
            "fomod_preferences": [
                {"mod_glob": "Owner", "option_substring": "Choice", "group": "Version"}],
            "unrelated": {"anything": True}}
        effective = modops.install_rule_inputs(rules, row)
        expected = hashlib.sha256(json.dumps({"17:25": effective},
            sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
        self.assertEqual(expected, stability.plugin_light_rules_hash(rules, [row]))
        self.assertEqual(hashlib.sha256(b"{}").hexdigest(),
                         stability.plugin_light_rules_hash({}, [row]))
        self.assertEqual("17:25", stability.plugin_owner_id(row))
        anonymous = self.entry("Direct Owner", archive="author.zip", sha256="c" * 64)
        self.assertEqual("name:Direct Owner|archive:author.zip|sha256:" + "c" * 64,
                         stability.plugin_owner_id(anonymous))

    def test_without_valid_table_or_wrong_rows_the_old_assumptions_remain(self):
        entry = self.row()
        self.table.write_bytes(b"{invalid")
        result = self.budget([entry])
        self.assertEqual((0, len(modops.BASE_MASTERS) + 1),
                         (result["recorded"], result["full"]))
        modops.write_json(self.table, {"plugins": {
            "Example.esp": {"light": "true", "owners": ["17:25"],
                            "rules": "invalid"}}})
        self.assertEqual(0, self.budget([entry])["recorded"])
        self.assertEqual(1, len(self.budget([entry])["provisional_plugins"]))

    def test_mismatch_is_logged_and_inserted_into_capacity_report(self):
        entry = self.row()
        self.record("Example.esp", True, [entry])
        self.plugin("Example", "Example.esp", light=False)
        measurement = stability.measure_plugin_budget(self.ctx, [entry])
        report = {"schema": "modops.capacity.v1", "over_capacity": False,
                  "budget_measurement": measurement}
        out = io.StringIO()
        with mock.patch.object(stability, "measure_plugin_budget",
                               side_effect=AssertionError("no second measurement")), \
             contextlib.redirect_stdout(out):
            modops.annotate_plugin_light_mismatches(self.ctx, report, [entry])
        self.assertIn("[capacity] plugin-light mismatch: Example.esp recorded light measured full",
                      out.getvalue())
        self.assertEqual([{"plugin": "Example.esp", "recorded": "light",
                           "measured": "full"}], report["plugin_light_mismatches"])
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(stability, "measure_plugin_budget",
                               side_effect=AssertionError("no second measurement")), \
             contextlib.redirect_stdout(io.StringIO()):
            post = modops.post_cht_capacity_gate(
                self.ctx, lambda ctx, fix=False: {"over_capacity": False,
                                                  "budget_measurement": measurement}, [entry])
        self.assertEqual(report["plugin_light_mismatches"],
                         post["plugin_light_mismatches"])
        saved = modops.load_json(self.ctx.profile_dir / "modops-capacity-post-cht.json")
        self.assertEqual(report["plugin_light_mismatches"],
                         saved["plugin_light_mismatches"])
        self.assertTrue(self.table.is_file())

    def test_no_mismatch_when_no_header_or_matching_record(self):
        entry = self.row()
        self.record("Example.esp", True, [entry])
        self.assertEqual([], stability.plugin_light_mismatches(
            stability.measure_plugin_budget(self.ctx, [entry])))
        self.plugin("Example", "Example.esp", light=True)
        self.assertEqual([], stability.plugin_light_mismatches(
            stability.measure_plugin_budget(self.ctx, [entry])))

    def test_mismatch_failures_are_advisory_and_preserve_over_capacity(self):
        entry = self.row()
        self.record("Example.esp", True, [entry])
        report = {"over_capacity": True, "budget_measurement": {
            "measured_plugin_classes": [{"plugin": "Example.esp", "light": False}]}}
        output = io.StringIO()
        with mock.patch.object(stability, "load_plugin_light_table",
                               side_effect=OSError("unavailable")), \
             contextlib.redirect_stdout(output):
            self.assertIs(report, modops.annotate_plugin_light_mismatches(
                self.ctx, report, [entry]))
        self.assertTrue(report["over_capacity"])
        self.assertNotIn("plugin_light_mismatches", report)
        self.assertIn("[capacity] plugin-light mismatch check skipped: OSError",
                      output.getvalue())

        error_report = {"over_capacity": False,
                        "budget_measurement_error": "ValueError: unreadable header"}
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            modops.annotate_plugin_light_mismatches(self.ctx, error_report, [entry])
        self.assertFalse(error_report["over_capacity"])
        self.assertNotIn("plugin_light_mismatches", error_report)
        self.assertIn("[capacity] plugin-light mismatch check skipped: ValueError",
                      output.getvalue())

        missing = {"over_capacity": True}
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            modops.annotate_plugin_light_mismatches(self.ctx, missing, [entry])
        self.assertTrue(missing["over_capacity"])
        self.assertIn("[capacity] plugin-light mismatch check skipped: ValueError",
                      output.getvalue())


class PluginLightInventorySmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.table = self.base / "plugin-light-only-on-write.json"
        setting = mock.patch.dict(os.environ, {"MODOPS_PLUGIN_LIGHT": str(self.table)})
        setting.start()
        self.addCleanup(setting.stop)
        self.ctx.profile_dir.mkdir(parents=True)
        (self.ctx.profile_dir / "modlist.txt").write_bytes(b"+Active\n-Inactive\n")
        self.entries = [
            self.entry("Active", kind="local", modid=1, fileid=11,
                       plugins=["ActiveLight.esp", "Conflicting.esp"], light=None),
            self.entry("Inactive", kind="local", modid=2, fileid=22,
                       plugins=["InactiveFull.esp", "Conflicting.esp"], light=None),
            self.entry("Missing", kind="local", modid=3, fileid=33,
                       plugins=["Missing.esp"], light=None),
            self.entry("Unreadable", kind="local", modid=4, fileid=44,
                       plugins=["Unreadable.esp"], light=None),
        ]
        self.catalog(self.entries)
        self.put("Active", "ActiveLight.esp", light=True)
        self.put("Active", "Conflicting.esp", light=True)
        self.put("Inactive", "InactiveFull.esp", light=False)
        self.put("Inactive", "Conflicting.esp", light=False)
        self.put("Unreadable", "Unreadable.esp", broken=True)

    def put(self, provider, name, *, light=False, broken=False):
        folder = self.mo2 / "mods" / provider
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        if broken:
            path.write_bytes(b"bad TES4")
        else:
            data = bytearray(real_tes4())
            if light:
                struct.pack_into("<I", data, 8, stability.LIGHT_FLAG)
            path.write_bytes(data)

    def snapshot(self):
        return {str(file.relative_to(self.base)): file.read_bytes()
                for file in self.base.rglob("*") if file.is_file()}

    def argv(self, *, write=False):
        args = ["plugin-light", "--profile", "Smoke", "--catalog",
                str(self.ctx.catalogue), "--mo2", str(self.mo2),
                "--game-root", str(self.game), "--ini-dir", str(self.ini),
                "--downloads", str(self.ctx.downloads),
                "--backup-dir", str(self.ctx.backup),
                "--tools-dir", str(self.ctx.tools)]
        return args + (["--write"] if write else [])

    def test_preview_prints_counts_without_any_filesystem_write(self):
        before = self.snapshot()
        with contextlib.redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(0, modops.main(self.argv()))
        self.assertEqual(before, self.snapshot())
        self.assertFalse(self.table.exists())
        self.assertIn("[plugin-light] light 1, full 1, not found 1, "
                      "unreadable 1, left out 1", stdout.getvalue())

    def test_write_is_atomic_sorted_owner_bound_and_ignores_conflicts(self):
        before = self.snapshot()
        with contextlib.redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(0, modops.main(self.argv(write=True)))
        self.assertTrue(self.table.is_file())
        after = self.snapshot()
        self.assertEqual(set(after) - set(before),
                         {"plugin-light-only-on-write.json"})
        for key, value in before.items():
            self.assertEqual(value, after[key])
        self.assertIn("[plugin-light] wrote ", stdout.getvalue())
        document = modops.load_json(self.table)
        self.assertEqual("modops.py plugin-light", document["__policy__"]["generated_by"])
        self.assertEqual("Smoke", document["__policy__"]["profile"])
        self.assertTrue(document["__policy__"]["commit"])
        self.assertEqual(["ActiveLight.esp", "InactiveFull.esp"],
                         sorted(document["plugins"]))
        self.assertEqual(True, document["plugins"]["ActiveLight.esp"]["light"])
        self.assertEqual(False, document["plugins"]["InactiveFull.esp"]["light"])
        self.assertEqual(["2:22"], document["plugins"]["InactiveFull.esp"]["owners"])
        self.assertEqual(stability.plugin_light_rules_hash({}, [self.entries[1]]),
                         document["plugins"]["InactiveFull.esp"]["rules"])
        self.assertEqual(document["plugins"],
                         {row["name"]: {"light": row["light"],
                          "owners": row["owners"], "rules": row["rules"]}
                          for row in stability.load_plugin_light_table().values()})
        self.assertEqual(json.dumps(document, ensure_ascii=False, indent=2,
                                    sort_keys=True) + "\n",
                         self.table.read_text(encoding="utf-8"))
        self.assertNotIn("\r", self.table.read_text(encoding="utf-8"))

    def test_preview_omits_unsupported_metadata_even_with_uninstalled_owner(self):
        table, counts = stability.plugin_light_inventory(self.ctx, self.entries)
        self.assertEqual({"light": 1, "full": 1, "not_found": 1,
                          "unreadable": 1, "left_out": 1}, counts)
        self.assertNotIn("Conflicting.esp", table["plugins"])
        self.assertNotIn("Unreadable.esp", table["plugins"])
        self.assertNotIn("Missing.esp", table["plugins"])
        self.assertIn("InactiveFull.esp", table["plugins"])

    def test_stale_nexus_receipt_rules_are_excluded_even_when_archive_is_missing(self):
        row = self.entry("Old Nexus", kind="nexus", modid=91, fileid=92,
                         archive="archive-not-downloaded.zip",
                         plugins=["OldNexus.esp"], light=None)
        self.put("Old Nexus", "OldNexus.esp", light=True)
        self.ctx.rules = {"variant_subdir": {"91:92": "New layout"}}
        modops.write_json(self.mo2 / "mods" / "Old Nexus" / ".modops-install.json",
                          {"fileid": 92, "archive": row["archive"],
                           "install_rule_inputs": {"variant_subdir": "Old layout"}})
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(modops.requires_install(self.ctx, row),
                             "missing Nexus archive deliberately defers a rule-only reinstall")
            table, counts = stability.plugin_light_inventory(self.ctx, [row])
        self.assertNotIn("OldNexus.esp", table["plugins"])
        self.assertEqual({"light": 0, "full": 0, "not_found": 0,
                          "unreadable": 0, "left_out": 1}, counts)

    def test_changed_file_id_and_incomplete_installed_owner_are_left_out(self):
        row = self.entry("New File ID", kind="nexus", modid=93, fileid=95,
                         archive="new-id.zip", plugins=["Current.esp"])
        self.put("New File ID", "Current.esp", light=True)
        modops.write_json(self.mo2 / "mods" / "New File ID" / ".modops-install.json",
                          {"fileid": 94, "install_rule_inputs": {}})
        table, counts = stability.plugin_light_inventory(self.ctx, [row])
        self.assertNotIn("Current.esp", table["plugins"])
        self.assertEqual(1, counts["left_out"])

        partial = self.entry("Incomplete", kind="nexus", modid=96, fileid=97,
                             archive="missing-payload.zip",
                             plugins=["Present.esp", "Absent.esp"])
        self.put("Incomplete", "Present.esp", light=True)
        table, counts = stability.plugin_light_inventory(self.ctx, [partial])
        self.assertEqual({}, table["plugins"])
        self.assertEqual((1, 1), (counts["left_out"], counts["not_found"]))

    def test_inventory_leaves_out_owners_when_requires_install_cannot_be_read(self):
        row = self.entry("Inaccessible", kind="local", modid=98, fileid=99,
                         plugins=["Inaccessible.esp"])
        self.put("Inaccessible", "Inaccessible.esp", light=True)
        for exception_type in (OSError, ValueError):
            with self.subTest(error=exception_type.__name__), \
                 mock.patch.object(modops, "requires_install",
                                   side_effect=exception_type("unavailable")):
                table, counts = stability.plugin_light_inventory(self.ctx, [row])
                self.assertNotIn("Inaccessible.esp", table["plugins"])
                self.assertEqual(1, counts["left_out"])


if __name__ == "__main__":
    unittest.main()
