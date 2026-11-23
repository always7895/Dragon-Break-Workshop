"""T24 offline install gaps: install_transform, stale overwrite, MCM, textures, BodySlide."""
import json
import subprocess
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, modops
import modops_build_pipeline as build
import modops_overwrite
import modops_textures

CATA = "meshes/actors/character/animations/OpenAnimationReplacer/CATA/Heavy Armor/male/"
GLOBAL = "meshes/actors/character/animations/male/"


def transform_entry(**extra):
    row = {
        "name": "Leviathan Fixture", "enabled": True, "priority": 0, "kind": "direct",
        "modid": 0, "fileid": None, "archive": "", "version": "2.3", "plugins": [],
        "install_transform": {
            "required": True, "method": "route",
            "file_mappings": [
                {"source_path": "Leviathan/data/" + GLOBAL + name,
                 "destination_path": CATA + name}
                for name in ("mt_idle.hkx", "mt_walkforward.hkx")]}}
    row.update(extra)
    return row


class InstallTransformTests(FakeMO2, unittest.TestCase):
    def archive(self, extra=None):
        path = self.base / "leviathan.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("Leviathan/data/" + GLOBAL + "mt_idle.hkx", b"idle")
            z.writestr("Leviathan/data/" + GLOBAL + "mt_walkforward.hkx", b"walk")
            z.writestr("Leviathan/data/" + GLOBAL + "mt_unrouted.hkx", b"extra")
            for name, data in (extra or {}).items():
                z.writestr(name, data)
        return path

    def test_install_routes_payload_into_cata_and_leaves_no_global_copy(self):
        row = transform_entry()
        self.assertTrue(modops.install_one(self.ctx, row, self.archive()))
        folder = self.mo2 / "mods" / row["name"]
        self.assertEqual(b"idle", (folder / (CATA + "mt_idle.hkx")).read_bytes())
        self.assertEqual(b"walk", (folder / (CATA + "mt_walkforward.hkx")).read_bytes())
        self.assertFalse((folder / "meshes/actors/character/animations/male").exists())
        receipt = modops.load_json(folder / ".modops-install.json")
        self.assertEqual(modops.install_transform_digest(row), receipt["install_transform"])
        self.assertEqual(2, len(receipt["transformed"]))
        self.assertFalse(modops.requires_install(self.ctx, row))

    def test_wrong_global_install_and_legacy_receipt_reinstall(self):
        row = transform_entry()
        folder = self.mo2 / "mods" / row["name"]
        (folder / GLOBAL.rstrip("/")).mkdir(parents=True)
        (folder / (GLOBAL + "mt_idle.hkx")).write_bytes(b"idle")
        modops.write_json(folder / ".modops-install.json", {
            "name": row["name"], "kind": "direct", "version": "2.3", "excluded": []})
        with mock.patch("builtins.print") as output:
            self.assertTrue(modops.requires_install(self.ctx, row))
        self.assertIn("install_transform not applied", str(output.call_args_list))

    def test_receipt_current_but_global_copy_back_still_reinstalls(self):
        row = transform_entry()
        modops.install_one(self.ctx, row, self.archive())
        folder = self.mo2 / "mods" / row["name"]
        self.assertFalse(modops.requires_install(self.ctx, row))
        (folder / GLOBAL.rstrip("/")).mkdir(parents=True)
        (folder / (GLOBAL + "mt_idle.hkx")).write_bytes(b"idle")
        self.assertTrue(modops.requires_install(self.ctx, row))

    def test_missing_source_fails_before_publish(self):
        row = transform_entry()
        row["install_transform"]["file_mappings"].append(
            {"source_path": "Leviathan/data/" + GLOBAL + "mt_missing.hkx",
             "destination_path": CATA + "mt_missing.hkx"})
        with self.assertRaisesRegex(modops.ModopsError, "INSTALL_TRANSFORM_SOURCE_MISSING"):
            modops.install_one(self.ctx, row, self.archive())
        self.assertFalse((self.mo2 / "mods" / row["name"]).exists())

    def test_invalid_mapping_is_rejected(self):
        row = transform_entry()
        row["install_transform"]["file_mappings"][0]["destination_path"] = "../x/mt_idle.hkx"
        with self.assertRaisesRegex(modops.ModopsError, "INVALID_INSTALL_TRANSFORM"):
            modops.install_transform_plan(row)
        row = transform_entry()
        row["install_transform"]["file_mappings"][0]["destination_path"] = "SKSE/x.dll"
        with self.assertRaisesRegex(modops.ModopsError, "executable or plugin"):
            modops.install_transform_plan(row)

    def test_entry_without_required_transform_is_unaffected(self):
        row = transform_entry()
        row["install_transform"]["required"] = False
        self.assertEqual([], modops.install_transform_plan(row))
        self.assertIsNone(modops.install_transform_digest(row))
        self.assertFalse(modops._install_transform_wrong(self.base, row))

    def test_catalogue_transforms_are_valid_and_match_cata_destinations(self):
        catalogue = modops.load_json(modops.ROOT / "config" / "modlist-catalog.json")
        rows = [e for e in catalogue["entries"] if e.get("install_transform", {}).get("required")]
        self.assertEqual(9, len(rows))
        for row in rows:
            pairs = modops.install_transform_plan(row)
            self.assertTrue(pairs, row["name"])
            for source, destination in pairs:
                self.assertIn("/OpenAnimationReplacer/CATA/", destination)
                self.assertTrue(source.endswith(".hkx"))


class OverwriteQuarantineTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.overwrite = self.mo2 / "overwrite"
        self.entries = [self.entry("Pandora Output", kind="generated"),
                        self.entry("PGPatcher Output", kind="generated")]
        for entry in self.entries:
            (self.mo2 / "mods" / entry["name"]).mkdir(parents=True)

    def put(self, relative, data=b"x"):
        path = self.overwrite / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_stale_behavior_nested_data_and_shadow_are_deleted_config_is_kept(self):
        behavior = "meshes/actors/character/_1stperson/Behaviors/mt_behavior.hkx"
        self.put(behavior, b"old behavior")
        self.put("Data/SKSE/Plugins/Fix/Settings.ini", b"[x]")
        self.put("textures/a.dds", b"stale")
        generated = self.mo2 / "mods" / "PGPatcher Output" / "textures" / "a.dds"
        generated.parent.mkdir(parents=True)
        generated.write_bytes(b"new")
        self.put("SKSE/Plugins/keep.log", b"log")
        self.assertTrue(modops_overwrite.pending(self.ctx, self.entries))
        result = modops_overwrite.quarantine(self.ctx, self.entries)
        self.assertEqual(["Data/SKSE/Plugins/Fix/Settings.ini"], result["moved"])
        self.assertEqual(2, len(result["deleted"]))
        self.assertTrue(result["regenerate"])
        folder = self.mo2 / "mods" / modops_overwrite.QUARANTINE_MOD
        self.assertFalse((folder / behavior).exists())
        self.assertFalse((folder / "textures/a.dds").exists())
        self.assertEqual(b"[x]", (folder / "Data/SKSE/Plugins/Fix/Settings.ini").read_bytes())
        self.assertEqual(b"new", generated.read_bytes())
        self.assertTrue((self.overwrite / "SKSE/Plugins/keep.log").is_file())
        self.assertFalse((self.overwrite / "Data").exists())
        receipt = json.loads((folder / modops_overwrite.RECEIPT).read_text(encoding="utf-8"))
        self.assertEqual(1, len(receipt["files"]))
        self.assertFalse(modops_overwrite.pending(self.ctx, self.entries))

    def test_non_pandora_shadow_does_not_force_regeneration(self):
        self.put("textures/a.dds")
        generated = self.mo2 / "mods" / "PGPatcher Output" / "textures" / "a.dds"
        generated.parent.mkdir(parents=True)
        generated.write_bytes(b"new")
        result = modops_overwrite.quarantine(self.ctx, self.entries)
        self.assertEqual(["textures/a.dds"], result["deleted"])
        self.assertEqual([], result["moved"])
        self.assertFalse(result["regenerate"])

    def test_dry_run_moves_nothing_and_clean_overwrite_is_noop(self):
        self.put("Data/x.ini")
        self.assertEqual([], modops_overwrite.quarantine(
            self.ctx, self.entries, dry_run=True)["moved"])
        self.assertTrue((self.overwrite / "Data/x.ini").is_file())
        (self.overwrite / "Data/x.ini").unlink()
        self.assertEqual([], modops_overwrite.quarantine(self.ctx, self.entries)["moved"])
        self.assertFalse((self.mo2 / "mods" / modops_overwrite.QUARANTINE_MOD).exists())

    def test_name_clash_keeps_both_copies(self):
        folder = self.mo2 / "mods" / modops_overwrite.QUARANTINE_MOD
        self.put("Data/SKSE/Plugins/x.ini", b"second")
        folder = folder / "Data/SKSE/Plugins"
        folder.mkdir(parents=True)
        (folder / "x.ini").write_bytes(b"first")
        modops_overwrite.quarantine(self.ctx, self.entries)
        self.assertEqual(b"first", (folder / "x.ini").read_bytes())
        self.assertEqual(b"second", (folder / "x.ini.dup1").read_bytes())

    def test_profile_lists_quarantine_mod_disabled(self):
        self.put("Data/SKSE/Plugins/x.ini")
        modops_overwrite.quarantine(self.ctx, self.entries)
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        modops.write_profile(self.ctx, [])
        rows = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
        self.assertIn("-" + modops_overwrite.QUARANTINE_MOD, rows)

    def test_fastpath_misses_while_overwrite_is_stale(self):
        self.put("Data/x.ini")
        import modops_fastpath
        with mock.patch.object(modops_fastpath, "manifest", return_value={"files": {"a": "b"}}), \
                mock.patch.object(modops_fastpath, "_receipt") as receipt:
            path = self.base / "fast.json"
            path.write_text(json.dumps({
                "schema": modops_fastpath.SCHEMA, "prelaunch_complete": True,
                "manifest": {"files": {"a": "b"}}}), encoding="utf-8")
            receipt.return_value = path
            self.assertFalse(modops_fastpath.current(
                self.ctx, self.entries, requires_install=lambda *_: False))
            modops_overwrite.quarantine(self.ctx, self.entries)
            self.assertTrue(modops_fastpath.current(
                self.ctx, self.entries, requires_install=lambda *_: False))


class DataGapTests(unittest.TestCase):
    def test_mcm_defaults_ok_is_validated_and_disjoint_from_presets(self):
        import modops_mcm
        presets = modops_mcm.json.loads(
            (modops.ROOT / "config" / "mcm-presets.json").read_text(encoding="utf-8"))
        modops_mcm._validate(presets)
        ok = presets["__policy__"]["defaults_ok"]
        self.assertEqual(11, len(ok))
        self.assertFalse(set(ok) & (set(presets) - {"__policy__"}))
        bad = json.loads(json.dumps(presets))
        bad["__policy__"]["defaults_ok"]["Precision"] = "clash"
        with self.assertRaises(modops_mcm.MCMPresetError):
            modops_mcm._validate(bad)

    def test_catalogue_texture_exclusions_are_valid_and_only_on_installable_kinds(self):
        catalogue = modops.load_json(modops.ROOT / "config" / "modlist-catalog.json")
        wanted = {"Praedy's Apocrypha - SE 1.2", "JS Purses and Septims SE 2K Clean Direct",
                  "Octo's Survey - PBR Mossy and Frozen Mountains 1.0.0", "Vanilla PBR AIO 1.33.1"}
        seen = set()
        for row in catalogue["entries"]:
            if row.get("exclude_files"):
                modops.normalized_exclusions(row)
                if row["name"] in wanted:
                    seen.add(row["name"])
                    self.assertEqual("nexus", row["kind"])
        self.assertEqual(wanted, seen)

    def test_bodyslide_merge_config_is_valid(self):
        catalogue = modops.load_json(modops.ROOT / "config" / "modlist-catalog.json")
        config = build._body_config(catalogue["build_pipeline"]["bodyslide"])
        self.assertTrue(config["merge_missing"])
        self.assertEqual("CBBE Curvy", config["preset"])

    def test_pgpatcher_purple_signature_tracks_only_its_rows(self):
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            profile = Path(temp)
            self.assertIsNone(modops_textures.pgpatcher_purple_signature(profile))
            rows = [{"severity": "PURPLE", "mod": "PGPatcher Output", "mesh": "meshes/a.nif"},
                    {"severity": "PURPLE", "mod": "Other", "mesh": "meshes/b.nif"},
                    {"severity": "DEGRADED", "mod": "PGPatcher Output", "mesh": "meshes/c.nif"}]
            report = {"status": "COMPLETE", "rows": rows}
            (profile / "modops-textures.json").write_text(json.dumps(report), encoding="utf-8")
            first = modops_textures.pgpatcher_purple_signature(profile)
            self.assertEqual(64, len(first))
            rows[1]["mesh"] = "meshes/z.nif"
            (profile / "modops-textures.json").write_text(json.dumps(report), encoding="utf-8")
            self.assertEqual(first, modops_textures.pgpatcher_purple_signature(profile))
            rows[0]["mesh"] = "meshes/new.nif"
            (profile / "modops-textures.json").write_text(json.dumps(report), encoding="utf-8")
            self.assertNotEqual(first, modops_textures.pgpatcher_purple_signature(profile))
            report["status"] = "PARTIAL_TIME_LIMIT"
            (profile / "modops-textures.json").write_text(json.dumps(report), encoding="utf-8")
            self.assertIsNone(modops_textures.pgpatcher_purple_signature(profile))


class BodySlideMergeTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        (self.ctx.profile_dir / "modlist.txt").write_text("+Tool\n+Src\n", encoding="utf-8")
        self.tool = self.mo2 / "mods" / "Tool" / "CalienteTools" / "BodySlide"
        self.tool.mkdir(parents=True)
        (self.tool / "BodySlide.exe").write_bytes(b"pinned")
        (self.tool / "Config.xml").write_text(
            "<Config><TargetGame>-1</TargetGame><GameDataPath></GameDataPath>"
            "<OutputDataPath></OutputDataPath><GameDataPaths>"
            "<SkyrimSpecialEdition></SkyrimSpecialEdition></GameDataPaths></Config>",
            encoding="utf-8")
        src = self.mo2 / "mods" / "Src" / "CalienteTools" / "BodySlide"
        for sub in ("SliderGroups", "SliderSets", "ShapeData", "SliderPresets"):
            (src / sub).mkdir(parents=True)
        (src / "SliderSets" / "s.osp").write_bytes(b"<SliderSet/>")
        (src / "ShapeData" / "s.nif").write_bytes(b"shape")
        (src / "SliderGroups" / "g.xml").write_text(
            '<SliderGroups><Group name="KSA Only"/></SliderGroups>', encoding="utf-8")
        (src / "SliderPresets" / "p.xml").write_text(
            '<SliderPresets><Preset name="CBBE Curvy"/></SliderPresets>', encoding="utf-8")
        self.config = {"enabled": True, "merge_missing": True, "trimorphs": True,
                       "tool_mod": "Tool", "source_mods": ["Src"], "preset": "CBBE Curvy",
                       "groups": ["KSA Only"], "output_mod": "BodySlide Output",
                       "tool_sha256": build._hash(self.tool / "BodySlide.exe"),
                       "timeout_seconds": 30}
        self.target = self.mo2 / "mods" / "BodySlide Output"
        (self.target / "meshes").mkdir(parents=True)
        (self.target / "meshes" / "existing.nif").write_bytes(b"owner built")
        self.calls = []
        for path in ("modops_worldqa.mo2_running", "modops.skyrim_running"):
            patch = mock.patch(path, return_value=False)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(modops, "snapshot", return_value=self.base / "snap")
        patch.start()
        self.addCleanup(patch.stop)

    def runner(self, args, **kw):
        self.calls.append(args)
        out = Path(args[args.index("--targetdir") + 1])
        (out / "meshes").mkdir(parents=True, exist_ok=True)
        (out / "meshes" / "existing.nif").write_bytes(b"would overwrite")
        (out / "meshes" / "kreis").mkdir(exist_ok=True)
        (out / "meshes" / "kreis" / "ksa.nif").write_bytes(b"new ksa mesh")
        (out / "meshes" / "kreis" / "ksa.tri").write_bytes(b"new ksa tri")
        return subprocess.CompletedProcess(args, 0, "ok")

    def test_adds_only_missing_files_keeps_owner_output_and_is_current_after(self):
        first = build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        self.assertEqual("GENERATED", first["status"])
        self.assertEqual(2, first["added_count"])
        for flag in ("--groupbuild", "--preset", "--trimorphs", "--targetdir"):
            self.assertIn(flag, self.calls[0])
        self.assertEqual(b"owner built", (self.target / "meshes" / "existing.nif").read_bytes())
        self.assertEqual(b"new ksa mesh", (self.target / "meshes/kreis/ksa.nif").read_bytes())
        receipt = json.loads((self.target / build.BODY_ADDITIONS).read_text(encoding="utf-8"))
        self.assertEqual({"meshes/kreis/ksa.nif", "meshes/kreis/ksa.tri"}, set(receipt["files"]))
        self.assertEqual("CURRENT", build.run_bodyslide(self.ctx, self.config)["status"])
        # a modlist edit must not trigger another BodySlide run
        (self.ctx.profile_dir / "modlist.txt").write_text("+Other\n+Tool\n+Src\n", encoding="utf-8")
        self.assertEqual("CURRENT", build.run_bodyslide(self.ctx, self.config)["status"])
        self.assertEqual(1, len(self.calls))
        # a deleted addition rebuilds only what is missing
        (self.target / "meshes/kreis/ksa.tri").unlink()
        again = build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        self.assertEqual(1, again["added_count"])
        self.assertEqual(b"owner built", (self.target / "meshes" / "existing.nif").read_bytes())

    def test_cli_failure_is_unverified_and_touches_nothing(self):
        def broken(args, **kw):
            return subprocess.CompletedProcess(args, 3, "boom")
        result = build.run_bodyslide(self.ctx, self.config, execute=True, runner=broken)
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual([self.target / "meshes"], sorted(
            p for p in self.target.iterdir()))
        self.assertEqual(["existing.nif"], [p.name for p in (self.target / "meshes").iterdir()])

    def test_missing_preset_is_unverified(self):
        self.config["preset"] = "Nope"
        result = build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual([], self.calls)


if __name__ == "__main__":
    unittest.main()
