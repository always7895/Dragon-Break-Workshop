import json, subprocess, unittest
from pathlib import Path
from unittest import mock
from fixture import FakeBodySlide, modops, put, po, rbytes, rjson, rtxt, md, ae, af, at
import modops_build_pipeline as build
class BuildPipelineSmoke(FakeBodySlide, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.tool_dir, self.ba, self.runs = self.slides(self.TOOL), self.slides("3BA"), []
        for name in ("run_mo2_generator", "launch"):
            self.enterContext(po(modops, name, se=AssertionError("forbidden " + name)))
    def runner(self, args, **kw):
        self.assertTrue(all(t in args for t in ("--quiet", "--groupbuild", "CBBE Bodies", "--preset", "CBBE Curvy")) and args[0].endswith("BodySlide.exe") and "OutfitStudio.exe" not in " ".join(args) and kw["stdin"] == subprocess.DEVNULL and "<TargetGame>4</TargetGame>" in (Path(kw["cwd"]) / "Config.xml").read_text("utf-8"))
        put(Path(args[args.index("--targetdir") + 1]) / 'meshes/actors/character/femalebody_0.nif', b"synthetic valid nonempty mesh")
        self.runs.append(tuple(args))
        return subprocess.CompletedProcess(args, 0, "All command-line build sets processed successfully!")
    def test_bodyslide_cache_failures_and_modlist_hash(self):
        first = build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        at((("GENERATED", 0, 1, 1, True)) == ((first["status"], first["exit_code"], first["mesh_count"], len(self.runs),
            (self.target / build.BODY_RECEIPT).is_file())) and (("CURRENT", 1)) == ((build.run_bodyslide(self.ctx, self.config, execute=True,
            runner=self.runner)["status"], len(self.runs))))
        ml = self.pf("modlist.txt")
        put(ml, "+BodySlide Output\n" + rtxt(ml))
        ae(("CURRENT", 1), (build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)["status"], len(self.runs)))
        put(ml, "+3BA\n+CBBE\n+BodySlide and Outfit Studio 6.1.0\n")
        ae(("GENERATED", 2, "CURRENT"), (build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)["status"], len(self.runs),
            build.run_bodyslide(self.ctx, self.config)["status"]))
        put(self.ba / 'ShapeData/shape.nif', b"shape changed")
        ae("NEEDS_BUILD", build.run_bodyslide(self.ctx, self.config)["status"])
        build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        ae(3, len(self.runs))
        put(self.tool_dir / "BodySlide.exe", b"tampered")
        self.assertRaisesRegex(ValueError, "SHA256", lambda: build.run_bodyslide(self.ctx, self.config))
        ae(3, len(self.runs))
        self.setUp()
        put(self.target / "owner-mesh.nif", b"precious mesh")
        self.assertRaisesRegex(ValueError, "owner-managed", lambda: build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner))
        ae((b"precious mesh", []), (rbytes(self.target / "owner-mesh.nif"), self.runs))
        ev = self.base / "evidence.json"
        rep = build.run_bodyslide(self.ctx, self.config, execute=True, publish=False, runner=self.runner, evidence_path=ev)
        ae(("VERIFIED_NO_PUBLISH", 1, b"precious mesh", 1, False), (rep["status"], rep["mesh_count"], rbytes(self.target / "owner-mesh.nif"),
            rjson(ev)["mesh_count"], (self.target / build.BODY_RECEIPT).exists()))
        (self.target / "owner-mesh.nif").unlink()
        self.target.rmdir()
        build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        mesh = next(self.target.rglob("*.nif"))
        put(mesh, b"owner altered")
        self.assertRaisesRegex(ValueError, "mismatch", lambda: build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner))
        ae(b"owner altered", rbytes(mesh))
        self.setUp()
        for runner, cfg_ov, msg in ((lambda a, **k: subprocess.CompletedProcess(a, 0, ""), {}, "0 .nif"), (lambda a, **k: (self.runner(a, **k), subprocess.CompletedProcess(a, 8, "failed"))[1], {}, "returned 8"), (self.runner, {"preset": "not a real preset"}, "preset not found"), (self.runner, {"groups": ["Unknown"]}, "group missing")):
            self.assertRaisesRegex(ValueError, msg, lambda: build.run_bodyslide(self.ctx, {**self.config, **cfg_ov}, execute=True, runner=runner))
        af(self.target.exists())
        self.setUp()
        from modops_shared import generator_modlist_sha256
        ml = put(self.pf("modlist.txt"), "+Base\n# comment\n-Something\n")
        orig_h = generator_modlist_sha256(ml, "BodySlide Output")
        for line, same in (("+BodySlide Output\n+Base\n# comment\n-Something\n", True), ("-BodySlide Output\n+Base\n# comment\n-Something\n", True), ("+BodySlide Output\n+Other\n+Base\n# comment\n-Something\n", False), ("+BodySlide Output\n-Something\n# comment\n+Base\n", False)):
            put(ml, line)
            (self.assertEqual if same else self.assertNotEqual)(orig_h, generator_modlist_sha256(ml, "BodySlide Output"))
        records = {"schema": "modops.modlist-catalog.v1", "entries": []}
        modops.write_json(self.ctx.catalogue, records)
        with po(build, "run_bodyslide", {"status": "GENERATED", "mesh_count": 1}) as body, po(modops, "write_profile") as prof:
            af(modops.generate(self.ctx, []))
            body.assert_not_called()
            prof.assert_not_called()
            records["build_pipeline"] = {"bodyslide": self.config}
            modops.write_json(self.ctx.catalogue, records)
            at(modops.generate(self.ctx, []))
            body.assert_called_once_with(self.ctx, self.config, execute=True, publish=True)
            prof.assert_called_once()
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
                p = put(out / "meshes" / f"{slug}.nif", f"mesh:{g}".encode())
            return subprocess.CompletedProcess(args, 0, "ok")
        mcfg = {**self.config, "merge_missing": True, "cold_install_groups": ["CBBE", "CBBE Bodies"]}
        af(self.target.exists())
        probe = build.run_bodyslide(self.ctx, mcfg, execute=False)
        ae(("NEEDS_BUILD", True), (probe["status"], probe.get("cold_install")))
        r1 = build.run_bodyslide(self.ctx, mcfg, execute=True, runner=merge_runner)
        rec1 = modops.load_json(self.target / build.BODY_ADDITIONS)
        snap_manifest = modops.load_json(Path(rec1["snapshot"]) / "manifest.json")
        ae(("GENERATED", True, True, [], ["CBBE", "CBBE Bodies"], 2, [["CBBE", "CBBE Bodies"]]),
                         (r1["status"], r1.get("cold_install"), rec1.get("cold_install"), rec1["owner_stale"], rec1["groups"], r1["added_count"], seen_groups))
        at(any(r["root"] == "mods" and r["rel"] == "BodySlide Output" and r["exists"] is False for r in snap_manifest["records"]))
        r2 = build.run_bodyslide(self.ctx, mcfg, execute=True, runner=merge_runner)
        ae(("CURRENT", 1, 2), (r2["status"], len(seen_groups), len(list(self.target.rglob("*.nif")))))
        cat_data = {"build_pipeline": {"bodyslide": mcfg}}
        modops.write_json(self.ctx.catalogue, {"schema": "modops.modlist-catalog.v1", "entries": [], **cat_data})
        fps = modops.body_receipt_fingerprints(self.ctx, cat_data)
        ae({build.BODY_ADDITIONS: rec1["input_fingerprint"]}, fps)
        for p in list(self.target.rglob("*.nif")):
            p.unlink()
        put(self.target / "meta.ini", "[General]\n")
        modops.write_json(self.target / build.BODY_ADDITIONS, {"schema": "modops.bodyslide-additions.v1", "input_fingerprint": rec1["input_fingerprint"], "files": {}, "owner_stale": []})
        af(build._merge_current(self.target, modops.load_json(self.target / build.BODY_ADDITIONS), rec1["input_fingerprint"]))
        extra = self.mp('DisabledMod/CalienteTools/BodySlide')
        for sub in ("SliderGroups", "SliderSets"):
            md(extra / sub)
        put(extra / 'SliderSets/d.osp', b"<SliderSet/>")
        put(extra / 'SliderGroups/d.xml', '<SliderGroups><Group name="Disabled Group"/></SliderGroups>')
        put(self.pf("modlist.txt"), "+BodySlide and Outfit Studio 6.1.0\n+CBBE\n+3BA\n-DisabledMod\n")
        seen_groups.clear()
        acfg = {**self.config, "merge_missing": True, "source_mods": ["CBBE", "3BA", "DisabledMod"], "cold_install_all_groups": True}
        r_all = build.run_bodyslide(self.ctx, acfg, execute=True, runner=merge_runner)
        ae(("GENERATED", [["CBBE", "CBBE Bodies"]], "CURRENT"),
                         (r_all["status"], seen_groups, build.run_bodyslide(self.ctx, acfg, execute=True, runner=merge_runner)["status"]))
        self.setUp()
        put(self.target / 'meshes/owner.nif', b"owner prebuilt")
        seen_groups.clear()
        r_warm = build.run_bodyslide(self.ctx, {**self.config, "merge_missing": True, "cold_install_groups": ["CBBE", "CBBE Bodies"]}, execute=True, runner=merge_runner)
        rec_warm = modops.load_json(self.target / build.BODY_ADDITIONS)
        ae(("GENERATED", [["CBBE Bodies"]], None, b"owner prebuilt"),
                         (r_warm["status"], seen_groups, rec_warm.get("cold_install"), rbytes(self.target / 'meshes/owner.nif')))
