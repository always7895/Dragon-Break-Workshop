"""T11 offline build pipeline: synthetic fixture never launches MO2 or Skyrim."""
import contextlib, json, subprocess, unittest
from io import StringIO
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops
import modops_build_pipeline as build
class BuildPipelineSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        (self.ctx.profile_dir / "modlist.txt").write_text("+BodySlide and Outfit Studio 6.1.0\n+CBBE\n+3BA\n", encoding="utf-8")
        self.tool_dir = self.mo2 / "mods" / "BodySlide and Outfit Studio 6.1.0" / "CalienteTools" / "BodySlide"
        self.tool_dir.mkdir(parents=True)
        (self.tool_dir / "BodySlide.exe").write_bytes(b"pinned-body-fixture")
        (self.tool_dir / "Config.xml").write_text("<Config><TargetGame>-1</TargetGame><GameDataPath></GameDataPath><OutputDataPath></OutputDataPath><GameDataPaths><SkyrimSpecialEdition></SkyrimSpecialEdition></GameDataPaths></Config>", encoding="utf-8")
        self.cbbe, self.ba = self.mo2 / "mods" / "CBBE" / "CalienteTools" / "BodySlide", self.mo2 / "mods" / "3BA" / "CalienteTools" / "BodySlide"
        for root in (self.cbbe, self.ba):
            for sub in ("SliderGroups", "SliderSets", "ShapeData"):
                (root / sub).mkdir(parents=True)
            (root / "SliderSets" / (root.parent.parent.parent.name + ".osp")).write_bytes(b"<SliderSet/>")
        (self.cbbe / "SliderPresets").mkdir()
        (self.cbbe / "SliderPresets" / "CBBE.xml").write_text('<SliderPresets><Preset name="CBBE Curvy"><Group name="CBBE"/></Preset></SliderPresets>', encoding="utf-8")
        (self.cbbe / "SliderGroups" / "base.xml").write_text('<SliderGroups><Group name="CBBE"/></SliderGroups>', encoding="utf-8")
        (self.ba / "SliderGroups" / "3BA.xml").write_text('<SliderGroups><Group name="CBBE Bodies"/></SliderGroups>', encoding="utf-8")
        (self.ba / "ShapeData" / "shape.nif").write_bytes(b"synthetic shape data")
        self.config = {"enabled": True, "tool_mod": "BodySlide and Outfit Studio 6.1.0", "source_mods": ["CBBE", "3BA"], "preset": "CBBE Curvy", "groups": ["CBBE Bodies"], "output_mod": "BodySlide Output", "tool_sha256": build._hash(self.tool_dir / "BodySlide.exe"), "timeout_seconds": 30}
        self.target, self.runs = self.mo2 / "mods" / "BodySlide Output", []
        for p in ("modops_worldqa.mo2_running", "modops.skyrim_running"):
            pt = mock.patch(p, return_value=False)
            pt.start()
            self.addCleanup(pt.stop)
        for name in ("run_mo2_generator", "launch"):
            pt = mock.patch.object(modops, name, side_effect=AssertionError("forbidden " + name))
            pt.start()
            self.addCleanup(pt.stop)
    def runner(self, args, **kw):
        self.assertTrue(all(t in args for t in ("--quiet", "--groupbuild", "CBBE Bodies", "--preset", "CBBE Curvy")) and args[0].endswith("BodySlide.exe") and "OutfitStudio.exe" not in " ".join(args) and kw["stdin"] == subprocess.DEVNULL and "<TargetGame>4</TargetGame>" in (Path(kw["cwd"]) / "Config.xml").read_text(encoding="utf-8"))
        path = Path(args[args.index("--targetdir") + 1]) / "meshes" / "actors" / "character" / "femalebody_0.nif"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"synthetic valid nonempty mesh")
        self.runs.append(tuple(args))
        return subprocess.CompletedProcess(args, 0, "All command-line build sets processed successfully!")
    def test_bodyslide_cache_failures_root_deploy_and_probes(self):
        first = build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        self.assertTrue((("GENERATED", 0, 1, 1, True)) == ((first["status"], first["exit_code"], first["mesh_count"], len(self.runs), (self.target / build.BODY_RECEIPT).is_file())) and (("CURRENT", 1)) == ((build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)["status"], len(self.runs))))
        ml = self.ctx.profile_dir / "modlist.txt"
        ml.write_text("+BodySlide Output\n" + ml.read_text(encoding="utf-8"), encoding="utf-8")
        self.assertEqual(("CURRENT", 1), (build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)["status"], len(self.runs)))
        ml.write_text("+3BA\n+CBBE\n+BodySlide and Outfit Studio 6.1.0\n", encoding="utf-8")
        self.assertEqual(("GENERATED", 2, "CURRENT"), (build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)["status"], len(self.runs), build.run_bodyslide(self.ctx, self.config)["status"]))
        (self.ba / "ShapeData" / "shape.nif").write_bytes(b"shape changed")
        self.assertEqual("NEEDS_BUILD", build.run_bodyslide(self.ctx, self.config)["status"])
        build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        self.assertEqual(3, len(self.runs))
        (self.tool_dir / "BodySlide.exe").write_bytes(b"tampered")
        self.assertRaisesRegex(ValueError, "SHA256", lambda: build.run_bodyslide(self.ctx, self.config))
        self.assertEqual(3, len(self.runs))
        self.setUp()
        self.target.mkdir()
        (self.target / "owner-mesh.nif").write_bytes(b"precious mesh")
        self.assertRaisesRegex(ValueError, "owner-managed", lambda: build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner))
        self.assertEqual((b"precious mesh", []), ((self.target / "owner-mesh.nif").read_bytes(), self.runs))
        ev = self.base / "evidence.json"
        rep = build.run_bodyslide(self.ctx, self.config, execute=True, publish=False, runner=self.runner, evidence_path=ev)
        self.assertEqual(("VERIFIED_NO_PUBLISH", 1, b"precious mesh", 1, False), (rep["status"], rep["mesh_count"], (self.target / "owner-mesh.nif").read_bytes(), json.loads(ev.read_text())["mesh_count"], (self.target / build.BODY_RECEIPT).exists()))
        (self.target / "owner-mesh.nif").unlink()
        self.target.rmdir()
        build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        mesh = next(self.target.rglob("*.nif"))
        mesh.write_bytes(b"owner altered")
        self.assertRaisesRegex(ValueError, "mismatch", lambda: build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner))
        self.assertEqual(b"owner altered", mesh.read_bytes())
        self.setUp()
        for runner, cfg_ov, msg in ((lambda a, **k: subprocess.CompletedProcess(a, 0, ""), {}, "0 .nif"), (lambda a, **k: (self.runner(a, **k), subprocess.CompletedProcess(a, 8, "failed"))[1], {}, "returned 8"), (self.runner, {"preset": "not a real preset"}, "preset not found"), (self.runner, {"groups": ["Unknown"]}, "group missing")):
            self.assertRaisesRegex(ValueError, msg, lambda: build.run_bodyslide(self.ctx, {**self.config, **cfg_ov}, execute=True, runner=runner))
        self.assertFalse(self.target.exists())
        self.setUp()
        ini = self.ini / "Skyrim.ini"
        ini.write_bytes(b"original ini")
        initial = build.root_inventory(self.ctx)
        skse, dll = self.base / "pinned_loader.exe", self.base / "pinned_engine.dll"
        skse.write_bytes(b"new verified official loader")
        dll.write_bytes(b"new verified part2 dll")
        receipt = build.deploy_root(self.ctx, {"skse64_loader.exe": {"path": str(skse), "sha256": build._hash(skse)}, "d3dx9_42.dll": {"path": str(dll), "sha256": build._hash(dll)}})
        self.assertEqual(("DEPLOYED_ON_DISK", skse.read_bytes(), dll.read_bytes()), (receipt["status"], (self.game / "skse64_loader.exe").read_bytes(), (self.game / "d3dx9_42.dll").read_bytes()))
        ini.write_bytes(b"owner edited ini during deployment")
        self.assertEqual(("VANILLA_ROOT_0_DIFF", initial["files"], b"owner edited ini during deployment"), (build.restore_root_verified(self.ctx, receipt["snapshot"])["status"], build.root_inventory(self.ctx)["files"], ini.read_bytes()))
        self.assertRaisesRegex(ValueError, "SHA256 mismatch", lambda: build.deploy_root(self.ctx, {"d3dx9_42.dll": {"path": str(dll), "sha256": "0" * 64}}))
        self.assertRaisesRegex(ValueError, "allowlisted", lambda: build.deploy_root(self.ctx, {"other.dll": {"path": str(dll), "sha256": build._hash(dll)}}))
        deployed = build.deploy_root(self.ctx, {"d3dx9_42.dll": {"path": str(dll), "sha256": build._hash(dll)}})
        (self.game / "d3dx9_42.dll").write_bytes(b"owner changed")
        self.assertRaisesRegex(ValueError, "changed after deployment", lambda: build.restore_root_verified(self.ctx, deployed["snapshot"]))
        self.assertEqual(b"owner changed", (self.game / "d3dx9_42.dll").read_bytes())
        self.setUp()
        a, b = self.base / "engine.dll", self.base / "loader.exe"
        a.write_bytes(b"engine")
        b.write_bytes(b"loader")
        orig_inv, actual, calls = build.root_inventory(self.ctx), build.atomic_replace_bytes, [0]
        def half_fail(path, content, **kw):
            calls[0] += 1
            if calls[0] == 2:
                raise OSError("fixture write failed")
            return actual(path, content, **kw)
        with mock.patch.object(build, "atomic_replace_bytes", side_effect=half_fail), self.assertRaisesRegex(OSError, "fixture write failed"):
            build.deploy_root(self.ctx, {"d3dx9_42.dll": {"path": str(a), "sha256": build._hash(a)}, "skse64_loader.exe": {"path": str(b), "sha256": build._hash(b)}})
        self.assertEqual(orig_inv["files"], build.root_inventory(self.ctx)["files"])
        toml = self.base / "EngineFixes.toml"
        toml.write_text("[Patches]\nbMaxStdIO = true # 8192 handles\n", encoding="utf-8")
        with mock.patch("modops_stability._find_config", return_value=toml):
            self.assertEqual(("ENABLED_8192_EXPECTED", 8192), (build.engine_stdio_probe(self.ctx)["status"], build.engine_stdio_probe(self.ctx)["expected_handles"]))
        toml.write_text("[Patches]\nbMaxStdIO = false\n", encoding="utf-8")
        with mock.patch("modops_stability._find_config", return_value=toml):
            self.assertEqual("DISABLED_OR_MISSING", build.engine_stdio_probe(self.ctx)["status"])
        dest = self.mo2 / "mods" / "Address Library for SKSE Plugins" / "SKSE" / "Plugins"
        dest.mkdir(parents=True)
        bf = dest / "versionlib-1-7-104-0.bin"
        bf.write_bytes(b"not a real database")
        self.assertEqual("SUSPICIOUS_TRUNCATED", build.address_library_probe(self.ctx)["status"])
        bf.write_bytes(b"x" * 4096)
        self.assertEqual("PRESENT", build.address_library_probe(self.ctx)["status"])
        calls = []
        with mock.patch.object(build, "_vcpp_probe", return_value={"status": "OK"}):
            row = build.prerequisites_probe(runner=lambda a, **k: (calls.append(tuple(a)), subprocess.CompletedProcess(a, 0, "Microsoft.WindowsDesktop.App 10.0.15 [C:\\dotnet\\shared]" if a[-1] == "--list-runtimes" else ""))[1])
        self.assertEqual(([], "PRESENT", [("dotnet", "--list-sdks"), ("dotnet", "--list-runtimes")], 0), (row["dotnet_sdk"]["versions"], row["windows_desktop_runtime"]["status"], calls, row["mutations"]))
        from modops_shared import generator_modlist_sha256
        ml = self.ctx.profile_dir / "modlist.txt"
        ml.write_text("+Base\n# comment\n-Something\n", encoding="utf-8")
        orig_h = generator_modlist_sha256(ml, "BodySlide Output")
        for line, same in (("+BodySlide Output\n+Base\n# comment\n-Something\n", True), ("-BodySlide Output\n+Base\n# comment\n-Something\n", True), ("+BodySlide Output\n+Other\n+Base\n# comment\n-Something\n", False), ("+BodySlide Output\n-Something\n# comment\n+Base\n", False)):
            ml.write_text(line, encoding="utf-8")
            (self.assertEqual if same else self.assertNotEqual)(orig_h, generator_modlist_sha256(ml, "BodySlide Output"))
        records = {"schema": "modops.modlist-catalog.v1", "entries": []}
        modops.write_json(self.ctx.catalogue, records)
        with mock.patch.object(build, "run_bodyslide", return_value={"status": "GENERATED", "mesh_count": 1}) as body, mock.patch.object(modops, "write_profile") as prof:
            self.assertFalse(modops.generate(self.ctx, []))
            body.assert_not_called()
            prof.assert_not_called()
            records["build_pipeline"] = {"bodyslide": self.config}
            modops.write_json(self.ctx.catalogue, records)
            self.assertTrue(modops.generate(self.ctx, []))
            body.assert_called_once_with(self.ctx, self.config, execute=True, publish=True)
            prof.assert_called_once()
        cfg = self.base / "pipeline.json"
        cfg.write_text(json.dumps({"schema": "modops.build-pipeline.config.v1", "bodyslide": {"enabled": False}}), encoding="utf-8")
        self.catalog([])
        with mock.patch.object(modops, "Context", return_value=self.ctx),  mock.patch.object(build, "build_pipeline_status", return_value={"root": {"status": "PRESENT_ON_DISK"}, "engine_fixes": {"status": "ENABLED_8192_EXPECTED"}, "address_library": {"status": "PRESENT"}, "bodyslide": {"status": "GENERATED", "mesh_count": 14}, "synthesis": {"status": "NOT_CONFIGURED", "patchers": []}}),  contextlib.redirect_stdout(StringIO()):
            self.assertEqual((0, 1), (modops.main(["build-pipeline", "--config", str(cfg)]), modops.main(["build-pipeline", "--config", str(cfg), "--strict"])))
    def test_bodyslide_cold_install_empty_target_and_group_selection(self):
        for bad in ({"cold_install_groups": []}, {"cold_install_groups": ["dup", "dup"]}, {"cold_install_groups": ["bad,name"]}, {"cold_install_all_groups": "yes"}, {"cold_install_all_groups": 1}, {"unknown_key": True}):
            with self.assertRaises(ValueError):
                build._body_config({**self.config, **bad})
        self.assertIsNotNone(build._body_config({**self.config, "merge_missing": True, "cold_install_groups": ["CBBE", "CBBE Bodies"], "cold_install_all_groups": False}))
        seen_groups = []
        def merge_runner(args, **kw):
            groups = args[args.index("--groupbuild") + 1].split(",")
            seen_groups.append(groups)
            out = Path(args[args.index("--targetdir") + 1])
            for g in groups:
                slug = g.lower().replace(" ", "_")
                p = out / "meshes" / f"{slug}.nif"
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(f"mesh:{g}".encode())
            return subprocess.CompletedProcess(args, 0, "ok")
        mcfg = {**self.config, "merge_missing": True, "cold_install_groups": ["CBBE", "CBBE Bodies"]}
        self.assertFalse(self.target.exists())
        probe = build.run_bodyslide(self.ctx, mcfg, execute=False)
        self.assertEqual(("NEEDS_BUILD", True), (probe["status"], probe.get("cold_install")))
        r1 = build.run_bodyslide(self.ctx, mcfg, execute=True, runner=merge_runner)
        rec1 = modops.load_json(self.target / build.BODY_ADDITIONS)
        snap_manifest = modops.load_json(Path(rec1["snapshot"]) / "manifest.json")
        self.assertEqual(("GENERATED", True, True, [], ["CBBE", "CBBE Bodies"], 2, [["CBBE", "CBBE Bodies"]]),
                         (r1["status"], r1.get("cold_install"), rec1.get("cold_install"), rec1["owner_stale"], rec1["groups"], r1["added_count"], seen_groups))
        self.assertTrue(any(r["root"] == "mods" and r["rel"] == "BodySlide Output" and r["exists"] is False for r in snap_manifest["records"]))
        r2 = build.run_bodyslide(self.ctx, mcfg, execute=True, runner=merge_runner)
        self.assertEqual(("CURRENT", 1, 2), (r2["status"], len(seen_groups), len(list(self.target.rglob("*.nif")))))
        cat_data = {"build_pipeline": {"bodyslide": mcfg}}
        modops.write_json(self.ctx.catalogue, {"schema": "modops.modlist-catalog.v1", "entries": [], **cat_data})
        fps = modops.body_receipt_fingerprints(self.ctx, cat_data)
        self.assertEqual({build.BODY_ADDITIONS: rec1["input_fingerprint"]}, fps)
        for p in list(self.target.rglob("*.nif")):
            p.unlink()
        (self.target / "meta.ini").write_text("[General]\n", encoding="utf-8")
        modops.write_json(self.target / build.BODY_ADDITIONS, {"schema": "modops.bodyslide-additions.v1", "input_fingerprint": rec1["input_fingerprint"], "files": {}, "owner_stale": []})
        self.assertFalse(build._merge_current(self.target, modops.load_json(self.target / build.BODY_ADDITIONS), rec1["input_fingerprint"]))
        extra = self.mo2 / "mods" / "DisabledMod" / "CalienteTools" / "BodySlide"
        for sub in ("SliderGroups", "SliderSets"):
            (extra / sub).mkdir(parents=True)
        (extra / "SliderSets" / "d.osp").write_bytes(b"<SliderSet/>")
        (extra / "SliderGroups" / "d.xml").write_text('<SliderGroups><Group name="Disabled Group"/></SliderGroups>', encoding="utf-8")
        (self.ctx.profile_dir / "modlist.txt").write_text("+BodySlide and Outfit Studio 6.1.0\n+CBBE\n+3BA\n-DisabledMod\n", encoding="utf-8")
        seen_groups.clear()
        acfg = {**self.config, "merge_missing": True, "source_mods": ["CBBE", "3BA", "DisabledMod"], "cold_install_all_groups": True}
        r_all = build.run_bodyslide(self.ctx, acfg, execute=True, runner=merge_runner)
        self.assertEqual(("GENERATED", [["CBBE", "CBBE Bodies"]], "CURRENT"),
                         (r_all["status"], seen_groups, build.run_bodyslide(self.ctx, acfg, execute=True, runner=merge_runner)["status"]))
        self.setUp()
        (self.target / "meshes").mkdir(parents=True)
        (self.target / "meshes" / "owner.nif").write_bytes(b"owner prebuilt")
        seen_groups.clear()
        r_warm = build.run_bodyslide(self.ctx, {**self.config, "merge_missing": True, "cold_install_groups": ["CBBE", "CBBE Bodies"]}, execute=True, runner=merge_runner)
        rec_warm = modops.load_json(self.target / build.BODY_ADDITIONS)
        self.assertEqual(("GENERATED", [["CBBE Bodies"]], None, b"owner prebuilt"),
                         (r_warm["status"], seen_groups, rec_warm.get("cold_install"), (self.target / "meshes" / "owner.nif").read_bytes()))
if __name__ == "__main__":
    unittest.main()
