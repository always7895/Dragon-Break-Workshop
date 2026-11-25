import json
import struct
import unittest
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, modops
from test_smoke_translate import bsa_file, group, plugin_bytes, record, strings_file, sub, z
import modops_translate as tr


class ChtFillGoSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.root = self.base / "root"
        (self.root / "config").mkdir(parents=True)
        self.dictionary = self.root / "config" / "cht-dictionary.json"
        self.set_dictionary({"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"})
        self.root_patch = mock.patch.object(modops, "ROOT", self.root)
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)
        self.ctx.profile_dir.mkdir()
        self.profile("+B\n+A\n", "*A.esp\n*B.esp\n")
        self.mod("A", "A.esp", "Iron Sword")
        self.mod("B", "B.esp", "Steel Sword")
        self.output = self.mo2 / "mods" / tr.FILL_MOD

    def set_dictionary(self, entries):
        self.dictionary.write_text(json.dumps({"entries": entries}, ensure_ascii=False), encoding="utf-8")

    def profile(self, mods, plugins):
        (self.ctx.profile_dir / "modlist.txt").write_text(mods, encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text(plugins, encoding="utf-8")
        (self.ctx.profile_dir / "loadorder.txt").write_text(plugins.replace("*", ""), encoding="utf-8")

    def mod(self, name, filename, text):
        folder = self.mo2 / "mods" / name
        folder.mkdir(exist_ok=True)
        item = record("WEAP", 0x800, [sub("FULL", z(text))])
        (folder / filename).write_bytes(plugin_bytes([group("WEAP", item)]))

    def resource_inputs(self):
        folder = self.mo2 / "mods" / "B"
        localized = record("WEAP", 0x800, [sub("FULL", struct.pack("<I", 1))])
        (folder / "B.esp").write_bytes(plugin_bytes([group("WEAP", localized)], localized=True))
        rel = "strings/b_english.strings"
        (folder / "B.bsa").write_bytes(bsa_file({rel: strings_file([(1, "Iron Sword")])}))
        ui = folder / "Interface" / "Translations" / "UI_english.txt"
        ui.parent.mkdir(parents=True, exist_ok=True)
        ui.write_bytes("\ufeff$Name\tSteel Sword\r\n".encode("utf-16-le"))
        return rel, ui


    def read_profile(self):
        return {n: (self.ctx.profile_dir / n).read_bytes() for n in
                ("modlist.txt", "plugins.txt", "loadorder.txt")}

    def receipt(self):
        return modops.load_json(self.output / ".modops-cht-fill.json")

    def assert_disabled(self, before, plugins):
        after = self.read_profile()
        expected_modlist = before["modlist.txt"].replace(
            ("+" + tr.FILL_MOD).encode(), ("-" + tr.FILL_MOD).encode())
        expected_plugins = before["plugins.txt"]
        for name in plugins:
            expected_plugins = expected_plugins.replace(("*" + name + "\n").encode(), (name + "\n").encode())
        self.assertEqual(expected_modlist, after["modlist.txt"])
        self.assertEqual(expected_plugins, after["plugins.txt"])
        self.assertEqual(before["loadorder.txt"], after["loadorder.txt"])

    def test_publish_stages_with_parent_acl_inheritance(self):
        from modops_shared import inherited_temp_dir
        with mock.patch.object(modops, "inherited_temp_dir",
                               wraps=inherited_temp_dir) as staged:
            result = modops.generate_cht_fill(self.ctx)
        self.assertFalse(result["cached"])
        staged.assert_called_once_with(self.mo2, ".modops-cht-")
        self.assertEqual(set(result["plugins"]),
                         {path.name for path in self.output.iterdir()
                          if path.suffix.lower() in (".esp", ".esm", ".esl")})
        self.assertTrue(self.output.is_dir())

    def test_deferred_translation_still_syncs_the_hand_dictionary_offline(self):
        """VERIFY defers model translation, but new hand entries must reach the fill."""
        import modops_model_translate as mt
        for authorized in (False, True):
            with self.subTest(authorized=authorized),                  mock.patch.object(mt, "sync_hand_dictionary", return_value=None) as sync,                  mock.patch.object(mt, "go_model_translation", return_value={}) as translate:
                self.ctx._model_translation_authorized = authorized
                modops.generate_cht_fill(self.ctx)
                self.assertEqual(0 if authorized else 1, sync.call_count)
                self.assertEqual(1 if authorized else 0, translate.call_count)
                if not authorized:
                    sync.assert_called_once_with(self.ctx, self.ctx.profile_dir, self.dictionary)

    def test_a_failed_hand_dictionary_sync_never_blocks_the_fill(self):
        import modops_model_translate as mt
        self.ctx._model_translation_authorized = False
        with mock.patch.object(mt, "sync_hand_dictionary", side_effect=OSError("locked")):
            result = modops.generate_cht_fill(self.ctx)
        self.assertEqual(2, len(result["plugins"]))

    def test_real_pipeline_cache_and_exclusion(self):
        with mock.patch.object(tr, "cht_pipeline", wraps=tr.cht_pipeline) as pipeline:
            first = modops.generate_cht_fill(self.ctx)
            self.assertEqual(2, len(first["plugins"]))
            self.assertFalse(first["cached"])
            self.assertEqual(2, len(self.receipt()["plugins"]))
            self.assertEqual(2, len(self.receipt()["inputs"]["active_plugins"]))
            self.assertTrue(all(tr.plugin_header(self.output / p)["esl"] for p in first["plugins"]))
            profile = self.read_profile()
            mod_lines = profile["modlist.txt"].decode().splitlines()
            self.assertEqual(["+" + tr.FILL_MOD, "-ModOps Generated 001_separator"], mod_lines[:2])
            self.assertTrue(modops._separator_managed(self.mo2 / "mods" / mod_lines[1][1:]))
            self.assertEqual(["*" + p for p in first["plugins"]],
                             profile["plugins.txt"].decode().splitlines()[-2:])
            self.assertEqual(first["plugins"], profile["loadorder.txt"].decode().splitlines()[-2:])
            self.assertTrue(modops.generate_cht_fill(self.ctx)["cached"])
            self.assertEqual(1, pipeline.call_count)
            self.assertEqual(profile, self.read_profile())
            self.assertNotIn(tr.FILL_MOD, self.receipt()["inputs"]["enabled_low_first"])
            self.assertFalse(any(tr.FILL_MOD in p for p in self.receipt()["inputs"]["files"]))
            report = modops.load_json(self.ctx.profile_dir / "modops-translate" / "cht-fill-summary.json")
            self.assertEqual({self.output / p for p in first["plugins"]},
                             {Path(row["path"]) for row in report["fill"]["files"]})
            self.assertFalse((self.output / "reports").exists())

    def test_synthesis_output_is_not_a_fill_input_but_remains_in_profile(self):
        import modops_synthesis as synthesis
        self.mod("Synthesis Output", "Synthesis.esp", "Iron Sword")
        output = self.mo2 / "mods" / "Synthesis Output"
        modops.write_json(output / synthesis.RECEIPT, {
            "schema": "modops.synthesis-receipt.v1",
            "plugins": ["Synthesis.esp"],
            "files": synthesis._tree(output, exclude=(synthesis.RECEIPT,)),
        })
        modops.write_json(self.ctx.catalogue, {
            "entries": [], "synthesis": {"enabled": True, "output_mod": "Synthesis Output",
                                         "outputs": ["Synthesis.esp"], "patchers": {"Example": {}}},
        })
        self.profile("+Synthesis Output\n+B\n+A\n",
                     "*A.esp\n*B.esp\n*Synthesis.esp\n")
        generated = modops.generate_cht_fill(self.ctx)
        self.assertEqual(2, len(generated["plugins"]))
        self.assertNotIn("Synthesis.esp", self.receipt()["inputs"]["active_plugins"])
        self.assertNotIn("Synthesis Output", self.receipt()["inputs"]["enabled_low_first"])
        self.assertIn("+Synthesis Output", self.read_profile()["modlist.txt"].decode())
        self.assertIn("*Synthesis.esp", self.read_profile()["plugins.txt"].decode())
        # Even a stale receipt must not feed the configured output into the fill.
        plugin = output / "Synthesis.esp"
        plugin.write_bytes(plugin.read_bytes() + b"changed")
        self.assertTrue(modops.generate_cht_fill(self.ctx)["cached"])

    def test_second_fill_then_synthesis_places_patch_after_fill(self):
        import modops_synthesis as synthesis
        self.mod("Synthesis Output", "Synthesis.esp", "Iron Sword")
        output = self.mo2 / "mods" / "Synthesis Output"
        modops.write_json(output / synthesis.RECEIPT, {
            "schema": "modops.synthesis-receipt.v1", "plugins": ["Synthesis.esp"],
            "files": synthesis._tree(output, exclude=(synthesis.RECEIPT,)),
        })
        config = {"enabled": True, "output_mod": "Synthesis Output",
                  "outputs": ["Synthesis.esp"], "patchers": {"Example": {}}}
        modops.write_json(self.ctx.catalogue, {"entries": [], "synthesis": config})
        self.profile("+Synthesis Output\n+B\n+A\n", "*A.esp\n*B.esp\n*Synthesis.esp\n")
        result = {"status": "CURRENT", "output_mod": "Synthesis Output", "plugins": ["Synthesis.esp"]}
        with mock.patch.object(modops, "ensure_synthesis_bundle", return_value={}), \
             mock.patch.object(modops, "run_synthesis", return_value=result):
            first = modops.generate_cht_fill(self.ctx)
            entries, _ = modops.apply_synthesis(self.ctx, [], config)
            # Simulate LOOT putting the previous patch before its generated inputs.
            for filename in ("plugins.txt", "loadorder.txt"):
                path = self.ctx.profile_dir / filename
                rows = path.read_text(encoding="utf-8-sig").splitlines()
                patch_row = next(row for row in rows if row.lstrip("*") == "Synthesis.esp")
                rows.remove(patch_row)
                rows.insert(0, patch_row)
                path.write_text("\n".join(rows) + "\n", encoding="utf-8")
            second = modops.generate_cht_fill(self.ctx)
            self.assertTrue(second["cached"])
            self.assertEqual(first["plugins"], second["plugins"])
            modops.apply_synthesis(self.ctx, entries, config)
        for filename in ("plugins.txt", "loadorder.txt"):
            rows = [row.lstrip("*") for row in
                    (self.ctx.profile_dir / filename).read_text(encoding="utf-8-sig").splitlines()]
            self.assertTrue(all(rows.index(plugin) < rows.index("Synthesis.esp")
                                for plugin in second["plugins"]))
        self.assertNotIn("Synthesis.esp", self.receipt()["inputs"]["active_plugins"])

    def test_changes_and_missing_output_regenerate_and_remove_stale_plugins(self):
        first = modops.generate_cht_fill(self.ctx)
        old = set(first["plugins"])
        self.set_dictionary({"Iron Sword": "鐵劍"})
        second = modops.generate_cht_fill(self.ctx)
        self.assertFalse(second["cached"])
        self.assertEqual(1, len(second["plugins"]))
        self.assertFalse(any((self.output / p).exists() for p in old - set(second["plugins"])))
        self.assertFalse(any(p in (self.ctx.profile_dir / "plugins.txt").read_text() for p in old - set(second["plugins"])))
        (self.output / second["plugins"][0]).unlink()
        self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"])
        self.assertTrue((self.output / second["plugins"][0]).is_file())

    def test_inputs_include_every_copy_resources_and_active_order(self):
        modops.generate_cht_fill(self.ctx)
        def changed(path, content):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"])
            self.assertTrue(modops.generate_cht_fill(self.ctx)["cached"])
        changed(self.mo2 / "mods" / "A" / "Interface" / "Translations" / "A_english.txt", b"$A\tApple\n")
        changed(self.mo2 / "mods" / "A" / "MCM" / "Config" / "A" / "config.json", b'{"modName":"Apple"}')
        changed(self.mo2 / "mods" / "A" / "Strings" / "A_english.STRINGS", b"unused strings")
        changed(self.game / "Data" / "Unused.esp", plugin_bytes([]))
        changed(self.mo2 / "mods" / "B" / "A.esp", plugin_bytes([]))
        self.profile("+B\n+A\n", "*B.esp\n*A.esp\n")
        self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"])

    def test_failures_deactivate_owned_output_and_are_nonblocking(self):
        generated = modops.generate_cht_fill(self.ctx)
        before = self.read_profile()
        output = {p.relative_to(self.output): p.read_bytes() for p in self.output.rglob("*") if p.is_file()}
        reports_dir = self.ctx.profile_dir / "modops-translate"
        reports = {p.name: p.read_bytes() for p in reports_dir.iterdir()}
        self.set_dictionary({"Iron Sword": "鐵劍"})
        with mock.patch.object(tr, "cht_pipeline", side_effect=ValueError("pipeline broke")):
            self.assertIsNone(modops.go_cht_fill(self.ctx))
        self.assert_disabled(before, generated["plugins"])
        self.assertEqual(output, {p.relative_to(self.output): p.read_bytes() for p in self.output.rglob("*") if p.is_file()})
        self.assertEqual(reports, {p.name: p.read_bytes() for p in reports_dir.iterdir()})
        for filename, data in before.items():
            (self.ctx.profile_dir / filename).write_bytes(data)
        original_write = modops.write_text
        def fail_profile(path, text):
            if path == self.ctx.profile_dir / "plugins.txt":
                raise OSError("profile write failed")
            return original_write(path, text)
        with mock.patch.object(modops, "write_text", side_effect=fail_profile), mock.patch("builtins.print") as printed:
            self.assertIsNone(modops.go_cht_fill(self.ctx))
        self.assertTrue(any("deactivation failed" in str(call) for call in printed.call_args_list))
        self.assertEqual(before, self.read_profile())
        self.assertEqual(output, {p.relative_to(self.output): p.read_bytes() for p in self.output.rglob("*") if p.is_file()})
        self.assertEqual(reports, {p.name: p.read_bytes() for p in reports_dir.iterdir()})

    def test_failure_keeps_colliding_provider_plugin_active(self):
        result = modops.generate_cht_fill(self.ctx)
        shared = result["plugins"][0]
        other = self.mo2 / "mods" / "Other" / shared
        other.parent.mkdir()
        other.write_bytes(plugin_bytes([]))
        before = self.read_profile()
        self.set_dictionary({"Iron Sword": "鐵劍"})
        with mock.patch.object(tr, "cht_pipeline", side_effect=ValueError("pipeline broke")), \
             mock.patch("builtins.print") as printed:
            self.assertIsNone(modops.go_cht_fill(self.ctx))
        self.assert_disabled(before, result["plugins"][1:])
        self.assertEqual(plugin_bytes([]), other.read_bytes())
        self.assertTrue(any("shared plugin names left unchanged" in str(call) for call in printed.call_args_list))

    def test_non_owned_and_capacity_rejected_without_mutation(self):
        self.output.mkdir()
        (self.output / "owner.txt").write_text("user", encoding="utf-8")
        self.profile("+" + tr.FILL_MOD + "\n+B\n+A\n", "*A.esp\n*B.esp\n")
        before = self.read_profile()
        self.assertIsNone(modops.go_cht_fill(self.ctx))
        self.assertEqual("user", (self.output / "owner.txt").read_text())
        self.assertEqual(before, self.read_profile())
        (self.output / "owner.txt").unlink()
        self.output.rmdir()
        with mock.patch("modops_stability.LIGHT_LIMIT", 0):
            self.assertIsNone(modops.go_cht_fill(self.ctx))
        self.assertFalse(self.output.exists())
        self.assertEqual(before, self.read_profile())

    def test_changed_output_and_unexpected_files_invalidate_cache(self):
        result = modops.generate_cht_fill(self.ctx)
        plugin = self.output / result["plugins"][0]
        plugin.write_bytes(b"damaged")
        self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"])
        self.assertTrue(tr.plugin_header(plugin)["esl"])
        (self.output / "stale.txt").write_text("stale", encoding="utf-8")
        self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"])
        self.assertFalse((self.output / "stale.txt").exists())
        report = self.ctx.profile_dir / "modops-translate" / "cht-fit.json"
        report.unlink()
        self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"])
        self.assertTrue(report.is_file())

    def test_implicit_master_is_usable_and_remains_active_after_repair(self):
        (self.game / "Data" / "Skyrim.esm").write_bytes(plugin_bytes([]))
        path = self.mo2 / "mods" / "A" / "A.esp"
        item = record("WEAP", 0x01000800, [sub("FULL", z("Iron Sword"))])
        path.write_bytes(plugin_bytes([group("WEAP", item)], masters=["Skyrim.esm"]))
        result = modops.generate_cht_fill(self.ctx)
        self.assertTrue(result["plugins"])
        self.assertEqual([], modops.repair_active_masters(self.ctx))
        active = tr.active_plugins(self.ctx.profile_dir)
        self.assertIn("A.esp", active)
        self.assertTrue(all(p in active for p in result["plugins"]))

    def test_ccc_creations_are_scanned_ordered_hashed_and_respect_disabling(self):
        data = self.game / "Data"
        (data / "Skyrim.esm").write_bytes(plugin_bytes([]))
        resource = record("WEAP", 0x800, [sub("FULL", z("Iron Sword"))])
        (data / "_ResourcePack.esl").write_bytes(plugin_bytes([group("WEAP", resource)]))
        (data / "ccFish.esm").write_bytes(plugin_bytes([], masters=["_ResourcePack.esl"]))
        ccc = self.game / "Skyrim.ccc"
        ccc.write_text("# creations\n_resourcepack.esl\nccFish.esm\nMissing.esl\n", encoding="utf-8")
        item = record("WEAP", 0x03000800, [sub("FULL", z("Steel Sword"))])
        (self.mo2 / "mods" / "B" / "B.esp").write_bytes(
            plugin_bytes([group("WEAP", item)], masters=["Skyrim.esm", "_ResourcePack.esl", "ccFish.esm"]))
        result = modops.generate_cht_fill(self.ctx)
        report = modops.load_json(self.ctx.profile_dir / "modops-translate" / "cht-fill-summary.json")
        self.assertIn("_ResourcePack.esl", {row["source"] for row in report["fill"]["files"]})
        self.assertNotIn("_ResourcePack.esl", tr.active_plugins(self.ctx.profile_dir))
        self.assertIn("game/Skyrim.ccc", self.receipt()["inputs"]["files"])
        self.assertEqual([], modops.repair_active_masters(self.ctx))
        self.assertTrue(all(p in tr.active_plugins(self.ctx.profile_dir) for p in result["plugins"]))
        self.assertTrue(modops.generate_cht_fill(self.ctx)["cached"])
        ccc.write_text("# changed\n_resourcepack.esl\nccFish.esm\n", encoding="utf-8")
        self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"])
        ccc.write_text("ccFish.esm\n_resourcepack.esl\n", encoding="utf-8")
        before = self.read_profile()
        self.assertIsNone(modops.go_cht_fill(self.ctx))
        self.assert_disabled(before, self.receipt()["plugins"])
        ccc.write_text("_resourcepack.esl\nccFish.esm\n", encoding="utf-8")
        self.profile("+B\n+A\n", "_ResourcePack.esl\n*A.esp\n*B.esp\n")
        before = self.read_profile()
        self.assertIsNone(modops.go_cht_fill(self.ctx))
        self.assertEqual(before, self.read_profile())

    def test_fill_joins_existing_generated_run(self):
        sep = self.mo2 / "mods" / "ModOps Generated 003_separator"
        sep.mkdir()
        (sep / ".modops-separator").write_text("Skyrim-ModOps separator\n", encoding="utf-8")
        (sep / "meta.ini").write_text("[General]\ncategory=0\n", encoding="utf-8")
        self.profile("+B\n-ModOps Generated 003_separator\n+A\n", "*A.esp\n*B.esp\n")
        modops.generate_cht_fill(self.ctx)
        rows = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(["+" + tr.FILL_MOD, "+B", "-ModOps Generated 003_separator", "+A"], rows)

    def test_missing_or_out_of_order_masters_do_not_publish(self):
        path = self.mo2 / "mods" / "B" / "B.esp"
        item = record("WEAP", 0x01000800, [sub("FULL", z("Steel Sword"))])
        path.write_bytes(plugin_bytes([group("WEAP", item)], masters=["A.esp"]))
        self.profile("+B\n+A\n", "*B.esp\n*A.esp\n")
        before = self.read_profile()
        self.assertIsNone(modops.go_cht_fill(self.ctx))
        self.assertFalse(self.output.exists())
        self.assertEqual(before, self.read_profile())
        self.profile("+B\n+A\n", "*A.esp\n*B.esp\n")
        (self.ctx.profile_dir / "loadorder.txt").write_text("B.esp\nA.esp\n", encoding="utf-8")
        before = self.read_profile()
        self.assertIsNone(modops.go_cht_fill(self.ctx))
        self.assertFalse(self.output.exists())
        self.assertEqual(before, self.read_profile())

    def test_resource_outputs_are_installed_winners_and_cache_repromotes(self):
        rel, _ = self.resource_inputs()
        with mock.patch.object(tr, "cht_pipeline", wraps=tr.cht_pipeline) as pipeline:
            first = modops.generate_cht_fill(self.ctx)
            summary = modops.load_json(self.ctx.profile_dir / "modops-translate" / "cht-fill-summary.json")
            resources = summary["fill"]["resource_files"]
            self.assertEqual({"translation_txt", "localized_strings"}, {r["surface"] for r in resources})
            self.assertEqual({"plugin_text": 1, "translation_txt": 1, "localized_strings": 1},
                             summary["fill"]["surface_strings"])
            for row in resources:
                path = self.output / row["relative"]
                self.assertEqual(path, Path(row["path"]))
                self.assertTrue(path.is_file())
                self.assertEqual(modops.sha256(path), self.receipt()["outputs"][row["relative"]])
            scan = tr.scan_profile(self.ctx)
            self.assertEqual(tr.FILL_MOD, scan.winners[rel][0])
            self.assertEqual(tr.FILL_MOD, scan.winners["interface/translations/ui_english.txt"][0])
            self.assertEqual("鐵劍".encode(), tr.parse_strings(scan.winners[rel][1].read_bytes(), "strings")[1])
            self.assertEqual("鋼劍", tr.parse_translation_txt(scan.winners["interface/translations/ui_english.txt"][1])["$name"])
            lines = (self.ctx.profile_dir / "modlist.txt").read_text().splitlines()
            lines.remove("+" + tr.FILL_MOD)
            lines.insert(1, "+" + tr.FILL_MOD)
            (self.ctx.profile_dir / "modlist.txt").write_text("\n".join(lines) + "\n")
            self.assertTrue(modops.generate_cht_fill(self.ctx)["cached"])
            self.assertEqual(1, pipeline.call_count)
            self.assertEqual("+" + tr.FILL_MOD, (self.ctx.profile_dir / "modlist.txt").read_text().splitlines()[0])
            self.assertEqual(["*" + p for p in first["plugins"]],
                             self.read_profile()["plugins.txt"].decode().splitlines()[-len(first["plugins"]):])
            Path(resources[0]["path"]).unlink()
            self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"])
            self.assertTrue(Path(resources[0]["path"]).is_file())

    def test_bsa_members_order_and_profile_ini_invalidate_cache(self):
        rel, _ = self.resource_inputs()
        folder = self.mo2 / "mods" / "B"
        alternate = folder / "Alternate.bsa"
        alternate.write_bytes(bsa_file({rel: strings_file([(1, "Steel Sword")])}))
        ini = self.ctx.profile_dir / "SkyrimCustom.ini"
        ini.write_text("[Archive]\nsResourceArchiveList=B.bsa, Alternate.bsa\n")
        self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"])
        self.assertTrue(modops.generate_cht_fill(self.ctx)["cached"])
        ini.write_text("[Archive]\nsResourceArchiveList=Alternate.bsa, B.bsa\n")
        self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"])
        manifest = self.receipt()["inputs"]["pipeline"]
        self.assertIn(str(ini), manifest["runtime"]["ini_inputs"])
        self.assertEqual(["Alternate.bsa", "B.bsa"],
                         [Path(row["path"]).name for row in manifest["runtime"]["loaded_archives"]])
        (folder / "B.bsa").write_bytes(bsa_file({rel: strings_file([(1, "Steel Sword")])}))
        self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"])
        self.assertTrue(modops.generate_cht_fill(self.ctx)["cached"])

    def test_new_highest_run_preserves_existing_separator(self):
        sep = self.mo2 / "mods" / "Other_separator"
        sep.mkdir()
        self.profile("+B\n-Other_separator\n+A\n", "*A.esp\n*B.esp\n")
        modops.generate_cht_fill(self.ctx)
        rows = (self.ctx.profile_dir / "modlist.txt").read_text().splitlines()
        self.assertEqual(["+" + tr.FILL_MOD, "-ModOps Generated 001_separator",
                          "+B", "-Other_separator", "+A"], rows)
        self.assertTrue(sep.is_dir())

    def test_publication_failure_rolls_back_resources_reports_and_separator(self):
        self.resource_inputs()
        modops.generate_cht_fill(self.ctx)
        self.set_dictionary({"Iron Sword": "鐵劍"})
        self.profile("+B\n-Other_separator\n+" + tr.FILL_MOD + "\n+A\n", "*A.esp\n*B.esp\n")
        before = self.read_profile()
        files = {p.relative_to(self.output): p.read_bytes() for p in self.output.rglob("*") if p.is_file()}
        reports = self.ctx.profile_dir / "modops-translate"
        report_files = {p.name: p.read_bytes() for p in reports.iterdir()}
        separators = {p.name for p in (self.mo2 / "mods").iterdir() if p.name.endswith("_separator")}
        original_write = modops.write_text

        def fail_once(path, text):
            if path == self.ctx.profile_dir / "plugins.txt":
                raise OSError("publication failure")
            return original_write(path, text)

        with mock.patch.object(modops, "write_text", side_effect=fail_once):
            with self.assertRaisesRegex(OSError, "publication failure"):
                modops.generate_cht_fill(self.ctx)
        self.assertEqual(before, self.read_profile())
        self.assertEqual(files, {p.relative_to(self.output): p.read_bytes() for p in self.output.rglob("*") if p.is_file()})
        self.assertEqual(report_files, {p.name: p.read_bytes() for p in reports.iterdir()})
        self.assertEqual(separators, {p.name for p in (self.mo2 / "mods").iterdir() if p.name.endswith("_separator")})

    def test_rejects_unsafe_and_duplicate_resource_paths_before_publication(self):
        self.resource_inputs()
        before = self.read_profile()
        pipeline = tr.cht_pipeline

        def corrupted(view, out_dir, dictionary_path):
            result = pipeline(view, out_dir, dictionary_path)
            result["fill"]["resource_files"][0]["relative"] = "../escape"
            return result

        with mock.patch.object(tr, "cht_pipeline", side_effect=corrupted):
            with self.assertRaises(modops.ModopsError):
                modops.generate_cht_fill(self.ctx)
        self.assertEqual(before, self.read_profile())
        self.assertFalse(self.output.exists())

        def duplicate(view, out_dir, dictionary_path):
            result = pipeline(view, out_dir, dictionary_path)
            row = dict(result["fill"]["resource_files"][0])
            row["relative"] = row["relative"].swapcase()
            result["fill"]["resource_files"].append(row)
            return result

        with mock.patch.object(tr, "cht_pipeline", side_effect=duplicate):
            with self.assertRaises(modops.ModopsError):
                modops.generate_cht_fill(self.ctx)
        self.assertEqual(before, self.read_profile())
        self.assertFalse(self.output.exists())

    def test_rejects_linked_resource_before_publication(self):
        self.resource_inputs()
        before = self.read_profile()
        pipeline = tr.cht_pipeline

        def linked(view, out_dir, dictionary_path):
            result = pipeline(view, out_dir, dictionary_path)
            path = Path(result["fill"]["resource_files"][0]["path"])
            target = Path(out_dir) / "link-target"
            target.write_bytes(path.read_bytes())
            path.unlink()
            try:
                path.symlink_to(target)
            except (OSError, NotImplementedError):
                self.skipTest("file symlinks unavailable")
            return result

        with mock.patch.object(tr, "cht_pipeline", side_effect=linked):
            with self.assertRaises(modops.ModopsError):
                modops.generate_cht_fill(self.ctx)
        self.assertEqual(before, self.read_profile())
        self.assertFalse(self.output.exists())

    def test_snapshot_and_prune_keep_fill_without_catalogue_entry(self):
        modops.generate_cht_fill(self.ctx)
        before = {p.relative_to(self.output): p.read_bytes() for p in self.output.rglob("*") if p.is_file()}
        snap = modops.snapshot(self.ctx, mods=[tr.FILL_MOD])
        self.set_dictionary({"Iron Sword": "鐵劍"})
        modops.generate_cht_fill(self.ctx)
        modops.restore(snap)
        self.assertEqual(before, {p.relative_to(self.output): p.read_bytes() for p in self.output.rglob("*") if p.is_file()})
        entries = [self.entry("A"), self.entry("B")]
        modops.prune(self.ctx, entries, archives=False)
        self.assertTrue(self.output.is_dir())


if __name__ == "__main__":
    unittest.main()
