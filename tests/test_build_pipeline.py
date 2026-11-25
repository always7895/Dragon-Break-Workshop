"""T11 offline build pipeline: synthetic fixture never launches MO2 or Skyrim."""
import json
from pathlib import Path
import subprocess
import unittest
from unittest import mock

from fixture import FakeMO2, modops
import modops_build_pipeline as build


class BuildPipelineSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "+BodySlide and Outfit Studio 6.1.0\n+CBBE\n+3BA\n", encoding="utf-8")
        self.tool_dir = self.mo2 / "mods" / "BodySlide and Outfit Studio 6.1.0" / "CalienteTools" / "BodySlide"
        self.tool_dir.mkdir(parents=True)
        (self.tool_dir / "BodySlide.exe").write_bytes(b"pinned-body-fixture")
        (self.tool_dir / "Config.xml").write_text(
            "<Config><TargetGame>-1</TargetGame><GameDataPath></GameDataPath>"
            "<OutputDataPath></OutputDataPath><GameDataPaths>"
            "<SkyrimSpecialEdition></SkyrimSpecialEdition></GameDataPaths></Config>",
            encoding="utf-8")
        self.cbbe = self.mo2 / "mods" / "CBBE" / "CalienteTools" / "BodySlide"
        self.ba = self.mo2 / "mods" / "3BA" / "CalienteTools" / "BodySlide"
        for root in (self.cbbe, self.ba):
            for sub in ("SliderGroups", "SliderSets", "ShapeData"):
                (root / sub).mkdir(parents=True)
            (root / "SliderSets" / (root.parent.parent.parent.name + ".osp")).write_bytes(b"<SliderSet/>")
        (self.cbbe / "SliderPresets").mkdir()
        (self.cbbe / "SliderPresets" / "CBBE.xml").write_text(
            '<SliderPresets><Preset name="CBBE Curvy"><Group name="CBBE"/></Preset></SliderPresets>',
            encoding="utf-8")
        (self.cbbe / "SliderGroups" / "base.xml").write_text(
            '<SliderGroups><Group name="CBBE"/></SliderGroups>', encoding="utf-8")
        (self.ba / "SliderGroups" / "3BA.xml").write_text(
            '<SliderGroups><Group name="CBBE Bodies"/></SliderGroups>', encoding="utf-8")
        (self.ba / "ShapeData" / "shape.nif").write_bytes(b"synthetic shape data")
        self.config = {"enabled": True, "tool_mod": "BodySlide and Outfit Studio 6.1.0",
                       "source_mods": ["CBBE", "3BA"], "preset": "CBBE Curvy",
                       "groups": ["CBBE Bodies"], "output_mod": "BodySlide Output",
                       "tool_sha256": build._hash(self.tool_dir / "BodySlide.exe"),
                       "timeout_seconds": 30}
        self.target = self.mo2 / "mods" / "BodySlide Output"
        self.runs = []
        for path in ("modops_worldqa.mo2_running", "modops.skyrim_running"):
            patch = mock.patch(path, return_value=False)
            patch.start()
            self.addCleanup(patch.stop)
        for name in ("run_mo2_generator", "launch"):
            patch = mock.patch.object(modops, name, side_effect=AssertionError("forbidden " + name))
            patch.start()
            self.addCleanup(patch.stop)

    def runner(self, args, **kw):
        self.assertTrue(args[0].endswith("BodySlide.exe"))
        self.assertIn("--quiet", args)
        self.assertIn("--groupbuild", args)
        self.assertIn("CBBE Bodies", args)
        self.assertIn("--preset", args)
        self.assertIn("CBBE Curvy", args)
        self.assertNotIn("OutfitStudio.exe", " ".join(args))
        self.assertEqual(subprocess.DEVNULL, kw["stdin"])
        target = Path(args[args.index("--targetdir") + 1])
        path = target / "meshes" / "actors" / "character" / "femalebody_0.nif"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"synthetic valid nonempty mesh")
        config = Path(kw["cwd"]) / "Config.xml"
        self.assertIn("<TargetGame>4</TargetGame>", config.read_text(encoding="utf-8"))
        self.runs.append(tuple(args))
        return subprocess.CompletedProcess(args, 0, "All command-line build sets processed successfully!")

    def test_fixture_exit_zero_mesh_and_hash_bound_cache(self):
        first = build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        self.assertEqual("GENERATED", first["status"])
        self.assertEqual(0, first["exit_code"])
        self.assertEqual(1, first["mesh_count"])
        self.assertEqual(1, len(self.runs))
        self.assertTrue((self.target / build.BODY_RECEIPT).is_file())
        self.assertEqual("CURRENT", build.run_bodyslide(
            self.ctx, self.config, execute=True, runner=self.runner)["status"])
        self.assertEqual(1, len(self.runs))
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "+3BA\n+CBBE\n+BodySlide and Outfit Studio 6.1.0\n", encoding="utf-8")
        self.assertEqual("GENERATED", build.run_bodyslide(
            self.ctx, self.config, execute=True, runner=self.runner)["status"])
        self.assertEqual(2, len(self.runs))
        self.assertEqual("CURRENT", build.run_bodyslide(self.ctx, self.config)["status"])

    def test_changed_source_and_tool_pin_forces_new_build_or_refusal(self):
        build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        (self.ba / "ShapeData" / "shape.nif").write_bytes(b"shape changed")
        self.assertEqual("NEEDS_BUILD", build.run_bodyslide(self.ctx, self.config)["status"])
        build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        self.assertEqual(2, len(self.runs))
        (self.tool_dir / "BodySlide.exe").write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "SHA256"):
            build.run_bodyslide(self.ctx, self.config)
        self.assertEqual(2, len(self.runs))

    def test_refuse_unowned_or_tampered_output(self):
        self.target.mkdir()
        (self.target / "owner-mesh.nif").write_bytes(b"precious mesh")
        with self.assertRaisesRegex(ValueError, "owner-managed"):
            build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        self.assertEqual(b"precious mesh", (self.target / "owner-mesh.nif").read_bytes())
        self.assertFalse(self.runs)
        (self.target / "owner-mesh.nif").unlink()
        self.target.rmdir()
        build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        mesh = next(self.target.rglob("*.nif"))
        mesh.write_bytes(b"owner altered")
        with self.assertRaisesRegex(ValueError, "mismatch"):
            build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        self.assertEqual(b"owner altered", mesh.read_bytes())

    def test_headless_zero_mesh_nonzero_exit_and_missing_preset_fail_closed(self):
        def no_mesh(args, **kw):
            return subprocess.CompletedProcess(args, 0, "")
        with self.assertRaisesRegex(ValueError, "0 .nif"):
            build.run_bodyslide(self.ctx, self.config, execute=True, runner=no_mesh)
        def fail_with_mesh(args, **kw):
            self.runner(args, **kw)
            return subprocess.CompletedProcess(args, 8, "failed")
        with self.assertRaisesRegex(ValueError, "returned 8"):
            build.run_bodyslide(self.ctx, self.config, execute=True, runner=fail_with_mesh)
        config = {**self.config, "preset": "not a real preset"}
        with self.assertRaisesRegex(ValueError, "preset not found"):
            build.run_bodyslide(self.ctx, config, execute=True, runner=self.runner)
        config = {**self.config, "groups": ["Unknown"]}
        with self.assertRaisesRegex(ValueError, "group missing"):
            build.run_bodyslide(self.ctx, config, execute=True, runner=self.runner)
        self.assertFalse(self.target.exists())

    def test_live_style_validation_does_not_touch_owner_output(self):
        self.target.mkdir()
        original = self.target / "owner.nif"
        original.write_bytes(b"unchanged-owner")
        evidence = self.base / "evidence.json"
        report = build.run_bodyslide(self.ctx, self.config, execute=True,
                                     publish=False, runner=self.runner,
                                     evidence_path=evidence)
        self.assertEqual("VERIFIED_NO_PUBLISH", report["status"])
        self.assertEqual(1, report["mesh_count"])
        self.assertEqual(b"unchanged-owner", original.read_bytes())
        self.assertEqual(1, json.loads(evidence.read_text())["mesh_count"])
        self.assertFalse((self.target / build.BODY_RECEIPT).exists())

    def test_snapshot_deploy_root_and_zero_diff_restore(self):
        ini = self.ini / "Skyrim.ini"
        ini.write_bytes(b"original ini")
        initial = build.root_inventory(self.ctx)
        skse = self.base / "pinned_loader.exe"
        dll = self.base / "pinned_engine.dll"
        skse.write_bytes(b"new verified official loader")
        dll.write_bytes(b"new verified part2 dll")
        sources = {"skse64_loader.exe": {"path": str(skse), "sha256": build._hash(skse)},
                   "d3dx9_42.dll": {"path": str(dll), "sha256": build._hash(dll)}}
        receipt = build.deploy_root(self.ctx, sources)
        self.assertEqual("DEPLOYED_ON_DISK", receipt["status"])
        self.assertEqual(skse.read_bytes(), (self.game / "skse64_loader.exe").read_bytes())
        self.assertEqual(dll.read_bytes(), (self.game / "d3dx9_42.dll").read_bytes())
        ini.write_bytes(b"owner edited ini during deployment")
        restored = build.restore_root_verified(self.ctx, receipt["snapshot"])
        self.assertEqual("VANILLA_ROOT_0_DIFF", restored["status"])
        self.assertEqual(initial["files"], build.root_inventory(self.ctx)["files"])
        self.assertEqual(b"owner edited ini during deployment", ini.read_bytes())

    def test_root_rejects_unpinned_or_changed_deployment(self):
        p = self.base / "pinned.dll"
        p.write_bytes(b"engine")
        with self.assertRaisesRegex(ValueError, "SHA256 mismatch"):
            build.deploy_root(self.ctx, {"d3dx9_42.dll": {
                "path": str(p), "sha256": "0" * 64}})
        with self.assertRaisesRegex(ValueError, "allowlisted"):
            build.deploy_root(self.ctx, {"other.dll": {
                "path": str(p), "sha256": build._hash(p)}})
        deployed = build.deploy_root(self.ctx, {"d3dx9_42.dll": {
            "path": str(p), "sha256": build._hash(p)}})
        (self.game / "d3dx9_42.dll").write_bytes(b"owner changed")
        with self.assertRaisesRegex(ValueError, "changed after deployment"):
            build.restore_root_verified(self.ctx, deployed["snapshot"])
        self.assertEqual(b"owner changed", (self.game / "d3dx9_42.dll").read_bytes())

    def test_partial_root_deployment_rolls_back(self):
        a = self.base / "engine.dll"
        b = self.base / "loader.exe"
        a.write_bytes(b"engine"); b.write_bytes(b"loader")
        src = {"d3dx9_42.dll": {"path": str(a), "sha256": build._hash(a)},
               "skse64_loader.exe": {"path": str(b), "sha256": build._hash(b)}}
        original = build.root_inventory(self.ctx)
        actual = build.atomic_replace_bytes
        calls = [0]
        def half_fail(path, content, **kw):
            calls[0] += 1
            if calls[0] == 2:
                raise OSError("fixture write failed")
            return actual(path, content, **kw)
        with mock.patch.object(build, "atomic_replace_bytes", side_effect=half_fail):
            with self.assertRaisesRegex(OSError, "fixture write failed"):
                build.deploy_root(self.ctx, src)
        self.assertEqual(original["files"], build.root_inventory(self.ctx)["files"])

    def test_engine_8192_setting_is_real_bool_and_address_placeholder_fails(self):
        toml = self.base / "EngineFixes.toml"
        toml.write_text("[Patches]\nbMaxStdIO = true # 8192 handles\n", encoding="utf-8")
        with mock.patch("modops_stability._find_config", return_value=toml):
            report = build.engine_stdio_probe(self.ctx)
        self.assertEqual("ENABLED_8192_EXPECTED", report["status"])
        self.assertEqual(8192, report["expected_handles"])
        toml.write_text("[Patches]\nbMaxStdIO = false\n", encoding="utf-8")
        with mock.patch("modops_stability._find_config", return_value=toml):
            self.assertEqual("DISABLED_OR_MISSING",
                             build.engine_stdio_probe(self.ctx)["status"])
        dest = self.mo2 / "mods" / "Address Library for SKSE Plugins" / "SKSE" / "Plugins"
        dest.mkdir(parents=True)
        binfile = dest / "versionlib-1-7-104-0.bin"
        binfile.write_bytes(b"not a real database")
        self.assertEqual("SUSPICIOUS_TRUNCATED",
                         build.address_library_probe(self.ctx)["status"])
        binfile.write_bytes(b"x" * 4096)
        self.assertEqual("PRESENT", build.address_library_probe(self.ctx)["status"])

    def test_dotnet_runtime_not_misclassified_as_sdk_no_install(self):
        calls = []
        def read_only_run(args, **kwargs):
            calls.append(tuple(args))
            text = ("Microsoft.WindowsDesktop.App 10.0.15 [C:\\dotnet\\shared]"
                    if args[-1] == "--list-runtimes" else "")
            return subprocess.CompletedProcess(args, 0, text)
        with mock.patch.object(build, "_vcpp_probe", return_value={"status": "OK"}):
            row = build.prerequisites_probe(runner=read_only_run)
        self.assertEqual([], row["dotnet_sdk"]["versions"])
        self.assertEqual("PRESENT", row["windows_desktop_runtime"]["status"])
        self.assertEqual([("dotnet", "--list-sdks"), ("dotnet", "--list-runtimes")], calls)
        self.assertEqual(0, row["mutations"])


    def test_generator_modlist_hash_excludes_only_owned_output_row(self):
        from modops_shared import generator_modlist_sha256
        path = self.ctx.profile_dir / "modlist.txt"
        path.write_text("+Base\n# comment\n-Something\n", encoding="utf-8")
        original = generator_modlist_sha256(path, "BodySlide Output")
        path.write_text("+BodySlide Output\n+Base\n# comment\n-Something\n", encoding="utf-8")
        self.assertEqual(original, generator_modlist_sha256(path, "BodySlide Output"))
        path.write_text("-BodySlide Output\n+Base\n# comment\n-Something\n", encoding="utf-8")
        self.assertEqual(original, generator_modlist_sha256(path, "BodySlide Output"))
        path.write_text("+BodySlide Output\n+Other\n+Base\n# comment\n-Something\n", encoding="utf-8")
        self.assertNotEqual(original, generator_modlist_sha256(path, "BodySlide Output"))
        path.write_text("+BodySlide Output\n-Something\n# comment\n+Base\n", encoding="utf-8")
        self.assertNotEqual(original, generator_modlist_sha256(path, "BodySlide Output"))

    def test_generated_output_modlist_self_insertion_is_a_cache_hit(self):
        build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        modlist = self.ctx.profile_dir / "modlist.txt"
        original = modlist.read_text(encoding="utf-8")
        modlist.write_text("+BodySlide Output\n" + original, encoding="utf-8")
        self.assertEqual("CURRENT", build.run_bodyslide(
            self.ctx, self.config, execute=True, runner=self.runner)["status"])
        self.assertEqual(1, len(self.runs))

    def test_generate_body_hook_requires_explicit_catalog_enable(self):
        from unittest import mock as mocked
        records = {"schema": "modops.modlist-catalog.v1", "entries": []}
        modops.write_json(self.ctx.catalogue, records)
        with mock.patch.object(build, "run_bodyslide", return_value={"status": "GENERATED", "mesh_count": 1}) as body, \
             mock.patch.object(modops, "write_profile") as profile:
            self.assertFalse(modops.generate(self.ctx, []))
            body.assert_not_called()
            profile.assert_not_called()
            records["build_pipeline"] = {"bodyslide": self.config}
            modops.write_json(self.ctx.catalogue, records)
            self.assertTrue(modops.generate(self.ctx, []))
            body.assert_called_once_with(self.ctx, self.config, execute=True, publish=True)
            profile.assert_called_once()

    def test_cli_strict_refuses_unconfigured_synthesis_without_launch(self):
        import contextlib
        from io import StringIO
        config = self.base / "pipeline.json"
        config.write_text(json.dumps({"schema":"modops.build-pipeline.config.v1",
                                      "bodyslide":{"enabled":False}}), encoding="utf-8")
        self.catalog([])
        with mock.patch.object(modops, "Context", return_value=self.ctx), \
             mock.patch.object(build, "build_pipeline_status", return_value={
                 "root": {"status":"PRESENT_ON_DISK"},
                 "engine_fixes":{"status":"ENABLED_8192_EXPECTED"},
                 "address_library":{"status":"PRESENT"},
                 "bodyslide":{"status":"GENERATED","mesh_count":14},
                 "synthesis":{"status":"NOT_CONFIGURED","patchers":[]}}):
            with contextlib.redirect_stdout(StringIO()):
                self.assertEqual(0, modops.main([
                    "build-pipeline", "--config", str(config)]))
                self.assertEqual(1, modops.main([
                    "build-pipeline", "--config", str(config), "--strict"]))


if __name__ == "__main__":
    unittest.main()
