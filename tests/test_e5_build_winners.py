"""E5 offline checks: SliderSets coverage, BodySlide source-change rebuild, skeleton and behaviour winners."""
from pathlib import Path
import subprocess
import unittest
from unittest import mock
from fixture import FakeMO2, modops
import modops_build_pipeline as build
XPMSSE = "XP32 Maximum Skeleton Special Extended - XPMSSE"
RAGDOLLS = "Realistic Ragdolls and Force SE 1.92"
PANDORA, TK_OLD, TK_NEW = "Pandora Output", "TK Dodge SE 3.18", "TK Dodge RE - Script Free v0.55-rc3"
SKELETON = "meshes/actors/character/character assets/skeleton.nif"
FEMALE = "meshes/actors/character/character assets female/skeleton_female.nif"
BEHAVIOUR = "meshes/actors/character/behaviors/1hm_behavior.hkx"
def _write(path, data=b"x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
class E5Winners(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.mods = self.mo2 / "mods"
    def _body(self, mod):
        _write(self.mods / mod / SKELETON)
        _write(self.mods / mod / FEMALE)
    def test_skeleton_and_behaviour_winners(self):
        self._body(RAGDOLLS)
        self._body(XPMSSE)
        r1 = build.loose_winner_check(self.mo2, [RAGDOLLS, XPMSSE])
        self.assertEqual(("PASS", XPMSSE), (r1["status"], r1["skeleton"][0]["winner"]))
        r2 = build.loose_winner_check(self.mo2, [XPMSSE, RAGDOLLS])
        self.assertTrue((("FAIL", RAGDOLLS, "FAIL")) == ((r2["status"], r2["skeleton"][0]["winner"], r2["failures"][0]["status"])) and ("PASS") == (build.loose_winner_check(self.mo2, [XPMSSE, RAGDOLLS], skeleton_allowed=(RAGDOLLS,))["status"]))
        self.setUp()
        self._body(XPMSSE)
        self.assertEqual(("PASS", [XPMSSE]), (build.loose_winner_check(self.mo2, [XPMSSE])["status"], build.loose_winner_check(self.mo2, [XPMSSE])["skeleton"][0]["owners"]))
        abs_r = build.loose_winner_check(self.mo2, [])
        self.assertTrue(("FAIL") == (abs_r["status"]) and ("no loose provider for required skeleton") in (abs_r["failures"][0]["reason"]))
        _write(self.mods / XPMSSE / SKELETON)
        (self.mods / XPMSSE / FEMALE).unlink()
        mf = build.loose_winner_check(self.mo2, [XPMSSE])
        self.assertTrue(mf["status"] == "FAIL" and any("skeleton_female.nif" in r["file"] for r in mf["failures"]))
        _write(self.mods / XPMSSE / FEMALE)
        _write(self.mods / RAGDOLLS / FEMALE)
        rf = build.loose_winner_check(self.mo2, [XPMSSE, RAGDOLLS])
        self.assertEqual(("FAIL", [RAGDOLLS]), (rf["status"], [r["winner"] for r in rf["failures"] if r["file"] == FEMALE]))
        for m in (PANDORA, TK_OLD, TK_NEW):
            _write(self.mods / m / BEHAVIOUR)
        b_ok = build.loose_winner_check(self.mo2, [TK_OLD, TK_NEW, PANDORA])
        self.assertEqual((1, ["PASS"]), (b_ok["behaviour_conflicts"], [r["status"] for r in b_ok["behaviour"]]))
        b_bad = build.loose_winner_check(self.mo2, [PANDORA, TK_OLD, TK_NEW])
        self.assertTrue(((["FAIL"], TK_NEW, True)) == (([r["status"] for r in b_bad["behaviour"]], b_bad["behaviour"][0]["winner"], b_bad["behaviour"][0] in b_bad["failures"])) and (build._is_behaviour("meshes/actors/character/0_master.hkx") and build._is_behaviour("Meshes/Actors/Character/_1stperson/behaviors/a.hkx")) and not (build._is_behaviour("meshes/actors/character/animations/a.hkx") or build._is_behaviour("meshes/other/behaviors/a.hkx")))
        master = "meshes/actors/character/0_master.hkx"
        _write(self.mods / PANDORA / master)
        _write(self.mods / TK_NEW / master)
        m_bad = build.loose_winner_check(self.mo2, [PANDORA, TK_NEW])
        self.assertEqual(("FAIL", TK_NEW, "FAIL"), (m_bad["status"], m_bad["behaviour"][0]["winner"], m_bad["behaviour"][0]["status"]))
class E5Coverage(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        self.mods = self.mo2 / "mods"
        self.body = {"tool_mod": "BodySlide and Outfit Studio 6.1.0", "output_mod": "BodySlide Output", "source_mods": ["CBBE", "3BA"], "groups": ["CBBE Bodies"]}
        for name, grp in (("CBBE", "CBBE"), ("3BA", "CBBE Bodies")):
            root = self.mods / name / "CalienteTools" / "BodySlide"
            _write(root / "SliderSets" / f"{name}.osp", b"<SliderSet/>")
            _write(root / "SliderGroups" / "g.xml", f'<SliderGroups><Group name="{grp}"/></SliderGroups>'.encode())
        (self.ctx.profile_dir / "modlist.txt").write_text("+3BA\n+CBBE\n", encoding="utf-8")
    def test_coverage_and_verdict(self):
        cov = build.sliderset_coverage(self.ctx, self.body)
        self.assertTrue((("PASS", [])) == ((cov["status"], cov["uncovered"])) and (("PASS", "UNVERIFIED", "UNVERIFIED", "FAIL")) == ((build.e5_verdict(cov, {"status": "PASS"}, "GENERATED"), build.e5_verdict(cov, {"status": "PASS"}, "FAILED"), build.e5_verdict({"status": "UNVERIFIED"}, {"status": "PASS"}, None), build.e5_verdict(cov, {"status": "FAIL"}, "FAILED"))))
        mg = build.sliderset_coverage(self.ctx, dict(self.body, groups=["Not Defined Group"]))
        self.assertEqual(("UNVERIFIED", ["Not Defined Group"]), (mg["status"], mg["missing_groups"]))
        _write(self.mods / "Stray Body" / "CalienteTools" / "BodySlide" / "SliderSets" / "s.osp")
        (self.ctx.profile_dir / "modlist.txt").write_text("+Stray Body\n+3BA\n+CBBE\n", encoding="utf-8")
        unc = build.sliderset_coverage(self.ctx, self.body)
        self.assertEqual(("UNVERIFIED", ["Stray Body"]), (unc["status"], unc["uncovered"]))
class E5MergeRebuild(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        (self.ctx.profile_dir / "modlist.txt").write_text("+BodySlide and Outfit Studio 6.1.0\n+CBBE\n+3BA\n", encoding="utf-8")
        self.tool_dir = self.mo2 / "mods" / "BodySlide and Outfit Studio 6.1.0" / "CalienteTools" / "BodySlide"
        self.tool_dir.mkdir(parents=True)
        (self.tool_dir / "BodySlide.exe").write_bytes(b"pinned-body-fixture")
        (self.tool_dir / "Config.xml").write_text("<Config><TargetGame>-1</TargetGame><GameDataPath></GameDataPath><OutputDataPath></OutputDataPath><GameDataPaths><SkyrimSpecialEdition></SkyrimSpecialEdition></GameDataPaths></Config>", encoding="utf-8")
        self.cbbe, self.ba = self.mo2 / "mods" / "CBBE" / "CalienteTools" / "BodySlide", self.mo2 / "mods" / "3BA" / "CalienteTools" / "BodySlide"
        _write(self.cbbe / "SliderSets" / "CBBE.osp", b"<SliderSet/>")
        _write(self.cbbe / "SliderPresets" / "CBBE.xml", b'<SliderPresets><Preset name="CBBE Curvy"><Group name="CBBE"/></Preset><Preset name="CBBE Slim"><Group name="CBBE"/></Preset></SliderPresets>')
        _write(self.cbbe / "SliderGroups" / "base.xml", b'<SliderGroups><Group name="CBBE"/></SliderGroups>')
        _write(self.ba / "SliderSets" / "3BA.osp", b"<SliderSet/>")
        _write(self.ba / "SliderGroups" / "3BA.xml", b'<SliderGroups><Group name="CBBE Bodies"/></SliderGroups>')
        _write(self.ba / "ShapeData" / "shape.nif", b"shape v1")
        self.config = {"enabled": True, "merge_missing": True, "tool_mod": "BodySlide and Outfit Studio 6.1.0", "source_mods": ["CBBE", "3BA"], "preset": "CBBE Curvy", "groups": ["CBBE Bodies"], "output_mod": "BodySlide Output", "tool_sha256": build._hash(self.tool_dir / "BodySlide.exe"), "timeout_seconds": 30}
        self.target, self.gen, self.second, self.runs = self.mo2 / "mods" / "BodySlide Output", b"v1", False, 0
        for p in ("modops_worldqa.mo2_running", "modops.skyrim_running"):
            pt = mock.patch(p, return_value=False)
            pt.start()
            self.addCleanup(pt.stop)
        pt2 = mock.patch.object(modops, "snapshot", return_value=self.base / "snap")
        pt2.start()
        self.addCleanup(pt2.stop)
    def runner(self, args, **kw):
        self.runs += 1
        target = Path(args[args.index("--targetdir") + 1])
        _write(target / "meshes" / "actors" / "character" / "femalebody_0.nif", self.gen)
        if self.second:
            _write(target / "meshes" / "actors" / "character" / "femalebody_1.nif", self.gen)
        return subprocess.CompletedProcess(args, 0, "All command-line build sets processed successfully!")
    def receipt(self):
        return build._modops().load_json(self.target / build.BODY_ADDITIONS)
    def test_fingerprints_rebuilds_and_owner_diff_guard(self):
        first = build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        one = self.receipt()
        self.assertEqual(("GENERATED", set(self.config["source_mods"]), "CURRENT", 1, one["input_fingerprint"]), (first["status"], set(one["source_fingerprints"]), build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)["status"], self.runs, self.receipt()["input_fingerprint"]))
        _write(self.ba / "ShapeData" / "shape.nif", b"shape v2")
        self.gen = b"v2"
        r2 = build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        after2 = self.receipt()
        self.assertTrue((("GENERATED", 1, ["3BA"], b"v2", one["source_fingerprints"]["CBBE"], [])) == ((r2["status"], r2["rebuilt_count"], r2["changed_sources"], (self.target / "meshes/actors/character/femalebody_0.nif").read_bytes(), after2["source_fingerprints"]["CBBE"], after2["owner_stale"])) and (one["input_fingerprint"] != after2["input_fingerprint"] and one["source_fingerprints"]["3BA"] != after2["source_fingerprints"]["3BA"]))
        self.gen = b"slim"
        r3 = build.run_bodyslide(self.ctx, dict(self.config, preset="CBBE Slim"), execute=True, runner=self.runner)
        after3 = self.receipt()
        self.assertEqual(("GENERATED", 1, [], b"slim", "CBBE Slim", build._hash(self.target / "meshes/actors/character/femalebody_0.nif")), (r3["status"], r3["rebuilt_count"], r3["changed_sources"], (self.target / "meshes/actors/character/femalebody_0.nif").read_bytes(), after3["preset"], after3["files"]["meshes/actors/character/femalebody_0.nif"]))
        self.assertNotEqual(after2["input_fingerprint"], after3["input_fingerprint"])
        self.setUp()
        build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        b4 = self.receipt()
        owner = self.target / "meshes" / "actors" / "character" / "femalebody_1.nif"
        _write(owner, b"owner file")
        _write(self.ba / "ShapeData" / "shape.nif", b"shape v2")
        self.gen, self.second = b"v2", True
        r4 = build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        self.assertTrue((("UNVERIFIED", ["meshes/actors/character/femalebody_1.nif"], b"owner file", b4["source_fingerprints"]["3BA"])) == ((r4["status"], r4["owner_stale"], owner.read_bytes(), self.receipt()["source_fingerprints"]["3BA"])) and (("UNVERIFIED", 3)) == ((build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)["status"], self.runs)))
if __name__ == "__main__":
    unittest.main()
