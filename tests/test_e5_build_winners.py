"""E5 offline checks: SliderSets coverage, BodySlide source-change rebuild, skeleton and behaviour winners.

Synthetic fixtures under TEMP only. Never launches BodySlide, MO2 or the game.
"""
from pathlib import Path
import subprocess
import unittest
from unittest import mock

from fixture import FakeMO2, modops
import modops_build_pipeline as build

XPMSSE = "XP32 Maximum Skeleton Special Extended - XPMSSE"
RAGDOLLS = "Realistic Ragdolls and Force SE 1.92"
PANDORA = "Pandora Output"
TK_OLD = "TK Dodge SE 3.18"
TK_NEW = "TK Dodge RE - Script Free v0.55-rc3"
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
        """Male and female body skeletons, both required by the check."""
        _write(self.mods / mod / SKELETON)
        _write(self.mods / mod / FEMALE)

    def test_skeleton_winner_must_be_xpmsse_or_allowlisted(self):
        self._body(RAGDOLLS)
        self._body(XPMSSE)
        lowest_first = [RAGDOLLS, XPMSSE]  # XPMSSE is higher priority, so it wins
        result = build.loose_winner_check(self.mo2, lowest_first)
        self.assertEqual("PASS", result["status"])
        self.assertEqual(XPMSSE, result["skeleton"][0]["winner"])
        result = build.loose_winner_check(self.mo2, [XPMSSE, RAGDOLLS])
        self.assertEqual("FAIL", result["status"])
        self.assertEqual(RAGDOLLS, result["skeleton"][0]["winner"])
        self.assertEqual("FAIL", result["failures"][0]["status"])
        allowed = build.loose_winner_check(self.mo2, [XPMSSE, RAGDOLLS],
                                           skeleton_allowed=(RAGDOLLS,))
        self.assertEqual("PASS", allowed["status"])

    def test_single_skeleton_provider_is_its_winner_and_absence_fails(self):
        self._body(XPMSSE)
        result = build.loose_winner_check(self.mo2, [XPMSSE])
        self.assertEqual("PASS", result["status"])
        self.assertEqual([XPMSSE], result["skeleton"][0]["owners"])
        absent = build.loose_winner_check(self.mo2, [])
        self.assertEqual("FAIL", absent["status"])
        self.assertIn("no loose provider for required skeleton", absent["failures"][0]["reason"])

    def test_behaviour_conflicts_must_be_won_by_pandora_output(self):
        _write(self.mods / PANDORA / BEHAVIOUR)
        _write(self.mods / TK_OLD / BEHAVIOUR)
        _write(self.mods / TK_NEW / BEHAVIOUR)
        # No skeleton is shipped in this fixture, so only the behaviour rows are asserted.
        result = build.loose_winner_check(self.mo2, [TK_OLD, TK_NEW, PANDORA])
        self.assertEqual(1, result["behaviour_conflicts"])
        self.assertEqual(["PASS"], [row["status"] for row in result["behaviour"]])
        result = build.loose_winner_check(self.mo2, [PANDORA, TK_OLD, TK_NEW])
        self.assertEqual(["FAIL"], [row["status"] for row in result["behaviour"]])
        self.assertEqual(TK_NEW, result["behaviour"][0]["winner"])
        self.assertIn(result["behaviour"][0], result["failures"])

    def test_master_hkx_and_non_behaviour_files_are_classified(self):
        self.assertTrue(build._is_behaviour("meshes/actors/character/0_master.hkx"))
        self.assertTrue(build._is_behaviour("Meshes/Actors/Character/_1stperson/behaviors/a.hkx"))
        self.assertFalse(build._is_behaviour("meshes/actors/character/animations/a.hkx"))
        self.assertFalse(build._is_behaviour("meshes/other/behaviors/a.hkx"))

    def test_master_hkx_conflict_not_won_by_pandora_fails(self):
        master = "meshes/actors/character/0_master.hkx"
        _write(self.mods / PANDORA / master)
        _write(self.mods / TK_NEW / master)
        result = build.loose_winner_check(self.mo2, [PANDORA, TK_NEW])
        self.assertEqual("FAIL", result["status"])
        self.assertEqual(TK_NEW, result["behaviour"][0]["winner"])
        self.assertEqual("FAIL", result["behaviour"][0]["status"])

    def test_female_skeleton_under_character_assets_female_is_checked(self):
        female = "meshes/actors/character/character assets female/skeleton_female.nif"
        _write(self.mods / XPMSSE / SKELETON)
        _write(self.mods / XPMSSE / female)
        _write(self.mods / RAGDOLLS / female)
        result = build.loose_winner_check(self.mo2, [XPMSSE, RAGDOLLS])
        self.assertEqual("FAIL", result["status"])
        bad = [row for row in result["failures"] if row["file"] == female]
        self.assertEqual([RAGDOLLS], [row["winner"] for row in bad])

    def test_missing_female_skeleton_is_a_fail_like_missing_male(self):
        _write(self.mods / XPMSSE / SKELETON)
        result = build.loose_winner_check(self.mo2, [XPMSSE])
        self.assertEqual("FAIL", result["status"])
        self.assertTrue(any("skeleton_female.nif" in row["file"] for row in result["failures"]))


class E5Coverage(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        self.mods = self.mo2 / "mods"
        self.body = {"tool_mod": "BodySlide and Outfit Studio 6.1.0", "output_mod": "BodySlide Output",
                     "source_mods": ["CBBE", "3BA"], "groups": ["CBBE Bodies"]}
        for name, group in (("CBBE", "CBBE"), ("3BA", "CBBE Bodies")):
            root = self.mods / name / "CalienteTools" / "BodySlide"
            _write(root / "SliderSets" / (name + ".osp"), b"<SliderSet/>")
            _write(root / "SliderGroups" / "g.xml", f'<SliderGroups><Group name="{group}"/></SliderGroups>'.encode())
        self.set_modlist(["3BA", "CBBE"])

    def set_modlist(self, names):
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "".join("+" + name + "\n" for name in names), encoding="utf-8")

    def test_covered_sets_pass(self):
        result = build.sliderset_coverage(self.ctx, self.body)
        self.assertEqual("PASS", result["status"])
        self.assertEqual([], result["uncovered"])

    def test_uncovered_enabled_sliderset_is_unverified(self):
        _write(self.mods / "Stray Body" / "CalienteTools" / "BodySlide" / "SliderSets" / "s.osp")
        self.set_modlist(["Stray Body", "3BA", "CBBE"])
        result = build.sliderset_coverage(self.ctx, self.body)
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual(["Stray Body"], result["uncovered"])

    def test_missing_group_is_unverified(self):
        body = dict(self.body, groups=["Not Defined Group"])
        result = build.sliderset_coverage(self.ctx, body)
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual(["Not Defined Group"], result["missing_groups"])

    def test_verdict_never_passes_on_merge_failure_or_uncovered_set(self):
        coverage = build.sliderset_coverage(self.ctx, self.body)
        winners = {"status": "PASS"}
        self.assertEqual("PASS", build.e5_verdict(coverage, winners, "GENERATED"))
        self.assertEqual("UNVERIFIED", build.e5_verdict(coverage, winners, "FAILED"))
        self.assertEqual("UNVERIFIED", build.e5_verdict(
            {"status": "UNVERIFIED"}, winners, None))
        self.assertEqual("FAIL", build.e5_verdict(coverage, {"status": "FAIL"}, "FAILED"))


class E5MergeRebuild(FakeMO2, unittest.TestCase):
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
        _write(self.cbbe / "SliderSets" / "CBBE.osp", b"<SliderSet/>")
        _write(self.cbbe / "SliderPresets" / "CBBE.xml",
               b'<SliderPresets><Preset name="CBBE Curvy"><Group name="CBBE"/></Preset>'
               b'<Preset name="CBBE Slim"><Group name="CBBE"/></Preset></SliderPresets>')
        _write(self.cbbe / "SliderGroups" / "base.xml", b'<SliderGroups><Group name="CBBE"/></SliderGroups>')
        _write(self.ba / "SliderSets" / "3BA.osp", b"<SliderSet/>")
        _write(self.ba / "SliderGroups" / "3BA.xml", b'<SliderGroups><Group name="CBBE Bodies"/></SliderGroups>')
        _write(self.ba / "ShapeData" / "shape.nif", b"shape v1")
        self.config = {"enabled": True, "merge_missing": True, "tool_mod": "BodySlide and Outfit Studio 6.1.0",
                       "source_mods": ["CBBE", "3BA"], "preset": "CBBE Curvy", "groups": ["CBBE Bodies"],
                       "output_mod": "BodySlide Output",
                       "tool_sha256": build._hash(self.tool_dir / "BodySlide.exe"), "timeout_seconds": 30}
        self.target = self.mo2 / "mods" / "BodySlide Output"
        self.gen = b"v1"
        self.second = False
        self.runs = 0
        for path in ("modops_worldqa.mo2_running", "modops.skyrim_running"):
            patch = mock.patch(path, return_value=False)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(modops, "snapshot", return_value=self.base / "snap")
        patch.start()
        self.addCleanup(patch.stop)

    def runner(self, args, **kw):
        self.runs += 1
        target = Path(args[args.index("--targetdir") + 1])
        _write(target / "meshes" / "actors" / "character" / "femalebody_0.nif", self.gen)
        if self.second:
            _write(target / "meshes" / "actors" / "character" / "femalebody_1.nif", self.gen)
        return subprocess.CompletedProcess(args, 0, "All command-line build sets processed successfully!")

    def receipt(self):
        return build._modops().load_json(self.target / build.BODY_ADDITIONS)

    def test_input_fingerprint_is_stable_and_source_fingerprints_recorded(self):
        first = build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        self.assertEqual("GENERATED", first["status"])
        one = self.receipt()
        self.assertEqual(set(self.config["source_mods"]), set(one["source_fingerprints"]))
        self.assertEqual("CURRENT", build.run_bodyslide(
            self.ctx, self.config, execute=True, runner=self.runner)["status"])
        self.assertEqual(1, self.runs)
        self.assertEqual(one["input_fingerprint"], self.receipt()["input_fingerprint"])

    def test_changed_source_rebuilds_tracked_output_and_updates_only_its_fingerprint(self):
        build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        before = self.receipt()
        _write(self.ba / "ShapeData" / "shape.nif", b"shape v2")
        self.gen = b"v2"
        result = build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        self.assertEqual("GENERATED", result["status"])
        self.assertEqual(1, result["rebuilt_count"])
        self.assertEqual(["3BA"], result["changed_sources"])
        self.assertEqual(b"v2", (self.target / "meshes/actors/character/femalebody_0.nif").read_bytes())
        after = self.receipt()
        self.assertNotEqual(before["input_fingerprint"], after["input_fingerprint"])
        self.assertNotEqual(before["source_fingerprints"]["3BA"], after["source_fingerprints"]["3BA"])
        self.assertEqual(before["source_fingerprints"]["CBBE"], after["source_fingerprints"]["CBBE"])
        self.assertEqual([], after["owner_stale"])

    def test_preset_only_change_rebuilds_tracked_output_and_records_new_bytes(self):
        build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        before = self.receipt()
        self.gen = b"slim"
        config = dict(self.config, preset="CBBE Slim")
        result = build.run_bodyslide(self.ctx, config, execute=True, runner=self.runner)
        self.assertEqual("GENERATED", result["status"])
        self.assertEqual(1, result["rebuilt_count"])
        self.assertEqual([], result["changed_sources"])
        self.assertEqual(b"slim", (self.target / "meshes/actors/character/femalebody_0.nif").read_bytes())
        after = self.receipt()
        self.assertNotEqual(before["input_fingerprint"], after["input_fingerprint"])
        self.assertEqual("CBBE Slim", after["preset"])
        digest = build._hash(self.target / "meshes/actors/character/femalebody_0.nif")
        self.assertEqual(digest, after["files"]["meshes/actors/character/femalebody_0.nif"])

    def test_owner_managed_output_that_differs_is_unverified_and_not_advanced(self):
        build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        before = self.receipt()
        owner = self.target / "meshes" / "actors" / "character" / "femalebody_1.nif"
        _write(owner, b"owner file")
        _write(self.ba / "ShapeData" / "shape.nif", b"shape v2")
        self.gen, self.second = b"v2", True
        result = build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual(["meshes/actors/character/femalebody_1.nif"], result["owner_stale"])
        self.assertEqual(b"owner file", owner.read_bytes())
        self.assertEqual(before["source_fingerprints"]["3BA"], self.receipt()["source_fingerprints"]["3BA"])
        again = build.run_bodyslide(self.ctx, self.config, execute=True, runner=self.runner)
        self.assertEqual("UNVERIFIED", again["status"])
        self.assertEqual(3, self.runs)


if __name__ == "__main__":
    unittest.main()
