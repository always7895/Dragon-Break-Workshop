"""A4c: a failed go leaves EasyNPC Output consistent with its receipt; the face check ignores the
TIAS preset index, always models the implicit game plugins and gates per NPC (run 2026-11-26, go1500)."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from easynpc_fixture import facegeom, make_bsa, make_plugin  # noqa: E402
from fixture import FakeMO2  # noqa: E402
from test_p3_t4_faces import (HEAD_DEFAULT, HEAD_HAIR, NPC, OUT, RACE, Base, npc, race_record,  # noqa: E402
                              tint, u32, write_plugin)
from test_t35_no_manual import FakeClock, FakeProc, make_hooks  # noqa: E402
from test_t38_easynpc_rollback import FAIL_LOG, MASTERS  # noqa: E402

import modops  # noqa: E402
import modops_autogen as ag  # noqa: E402
import modops_conflicts as conflicts  # noqa: E402
import modops_easynpc_check as chk  # noqa: E402

ESP = "NPC Appearances Merged.esp"


def quiet(fn, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)


def sha(data):
    return hashlib.sha256(data).hexdigest()


class GoFailureRestoreTests(unittest.TestCase):
    """Order of run 1: pre-install snapshot, capacity snapshot of the old ESP, EasyNPC rewrites the
    folder (new ESP + receipt), go fails and restores the capacity snapshot."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="a4c-")
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.mo2, ini = base / "MO2", base / "ini"
        profile_dir = self.mo2 / "profiles" / "Main"
        profile_dir.mkdir(parents=True)
        ini.mkdir()
        (self.mo2 / "modops" / "states").mkdir(parents=True)
        (profile_dir / "modlist.txt").write_text("+EasyNPC Output\n", encoding="utf-8")
        (ini / "Skyrim.ini").write_text("[a]\n", encoding="utf-8")
        self.ctx = SimpleNamespace(mo2=self.mo2, ini=ini, game=None, backup=base / "backup",
                                   profile="Main", profile_dir=profile_dir, _extra_snapshots=[])
        self.ctx.backup.mkdir()
        self.out = self.mo2 / "mods" / "EasyNPC Output"
        self.out.mkdir(parents=True)
        (self.out / ESP).write_bytes(b"old build")
        self.pre_install = quiet(modops.snapshot, self.ctx)
        self.ctx._extra_snapshots.append(str(quiet(modops.snapshot, self.ctx, mod_files=[self.out / ESP])))
        (self.out / ESP).write_bytes(b"new build")
        (self.out / ".modops-autogen.json").write_text(
            json.dumps({"files": {ESP: sha(b"new build")}}), encoding="utf-8")

    def problems(self):
        return conflicts.generator_ownership_problems(self.mo2, conflicts.ordered_mods(self.ctx.profile_dir))

    def test_failed_go_keeps_the_rewritten_output_matching_its_receipt(self):
        quiet(modops.restore_go_failure, self.ctx, None, self.pre_install)
        self.assertEqual(b"new build", (self.out / ESP).read_bytes())
        self.assertEqual([], self.problems())

    def test_a_foreign_edit_is_still_rolled_back_and_caught(self):
        (self.out / ESP).write_bytes(b"edited by another tool")
        quiet(modops.restore_go_failure, self.ctx, None, self.pre_install)
        self.assertEqual(b"old build", (self.out / ESP).read_bytes())
        self.assertEqual([f"{ESP} in EasyNPC Output differs from its receipt hash"], self.problems())


class StaleOutputTests(FakeMO2, unittest.TestCase):
    SPEC = {"enabled": True, "idle_wait_seconds": 0}

    def setUp(self):
        super().setUp()
        self.profile = self.ctx.profile_dir
        self.profile.mkdir(parents=True, exist_ok=True)
        (self.mo2 / "mods" / "Lux").mkdir(parents=True)
        (self.mo2 / "mods" / "Lux" / "Lux.esp").write_bytes(b"x")
        (self.profile / "modlist.txt").write_text("+EasyNPC Output\n+Lux\n", encoding="utf-8")
        tools = self.mo2 / "tools" / "EasyNPC-0.9.6"
        tools.mkdir(parents=True)
        (tools / "EasyNPC.exe").write_bytes(b"x")
        self.appdata = self.base / "localappdata" / "EasyNPC"
        self.appdata.mkdir(parents=True)
        self.clock = FakeClock()
        self.starts = 0
        self.output = self.mo2 / "mods" / "EasyNPC Output"

    def run_easynpc(self, log):
        logs = {}
        hooks = make_hooks(self.clock, logs=logs)
        log_file = self.appdata / "Log_20261127_002900_1.txt"

        def launch(exe, args):
            self.starts += 1
            log_file.write_text("x", encoding="utf-8")
            logs[str(log_file)] = log
            merge = self.mo2 / "mods" / "NPC Merge 2026-11-27"
            merge.mkdir(exist_ok=True)
            make_plugin(merge / ESP, MASTERS, (0x100,))
            (merge / "build_info.json").write_text("{}", encoding="utf-8")
            return FakeProc(clock=self.clock)
        hooks.launch = launch
        return ag.autogen_easynpc(self.ctx, dict(self.SPEC, local_appdata=str(self.appdata)), hooks,
                                  snapshot=lambda ctx, mods=(): self.base / "snap", restore=lambda s: None)

    def installed(self, esp_bytes, receipt_esp_bytes):
        self.output.mkdir(exist_ok=True)
        (self.output / ESP).write_bytes(esp_bytes)
        (self.output / ".modops-autogen.json").write_text(json.dumps({
            "assessment": {"complete": True}, "files": {ESP: sha(receipt_esp_bytes)},
            "input_fingerprint": "older inputs", "schema": "modops.easynpc-auto.v1"}), encoding="utf-8")

    def test_failed_regeneration_switches_off_an_output_that_differs_from_its_receipt(self):
        # Disk after run 1: the old plugin next to the receipt of the new build (complete).
        self.installed(b"older plugin", b"newer plugin")
        result = self.run_easynpc(FAIL_LOG)
        self.assertEqual("FAILED", result["status"], result)
        self.assertTrue(result["disabled"])
        self.assertEqual("-EasyNPC Output\n+Lux\n", (self.profile / "modlist.txt").read_text(encoding="utf-8"))
        self.assertEqual([], conflicts.generator_ownership_problems(self.mo2, conflicts.ordered_mods(self.profile)))

    def test_failed_regeneration_keeps_a_complete_output_that_matches_its_receipt(self):
        self.installed(b"plugin", b"plugin")
        result = self.run_easynpc(FAIL_LOG)
        self.assertEqual("FAILED", result["status"], result)
        self.assertFalse(result["disabled"])
        self.assertEqual("+EasyNPC Output\n+Lux\n", (self.profile / "modlist.txt").read_text(encoding="utf-8"))

    def test_any_failed_regeneration_switches_off_an_output_that_differs_from_its_receipt(self):
        self.installed(b"older plugin", b"newer plugin")
        result = self.run_easynpc("2026-11-27 [FTL] EasyNPC crashed\n")
        self.assertEqual("FAILED", result["status"], result)
        self.assertFalse(result["error"].startswith("OUTPUT_INCOMPLETE"), result)
        self.assertTrue(result["disabled"])
        self.assertEqual("-EasyNPC Output\n+Lux\n", (self.profile / "modlist.txt").read_text(encoding="utf-8"))

    def test_missing_tool_switches_off_an_output_that_differs_from_its_receipt(self):
        shutil.rmtree(self.mo2 / "tools")
        self.installed(b"older plugin", b"newer plugin")
        result = self.run_easynpc("")
        self.assertEqual(("TOOL_MISSING", True), (result["status"], result["disabled"]))
        self.assertEqual("-EasyNPC Output\n+Lux\n", (self.profile / "modlist.txt").read_text(encoding="utf-8"))
        self.assertEqual([], conflicts.generator_ownership_problems(self.mo2, conflicts.ordered_mods(self.profile)))

    def test_dry_planning_keeps_a_matching_output_and_switches_off_a_mismatched_one(self):
        self.installed(b"plugin", b"plugin")
        hooks = make_hooks(self.clock)
        run = lambda: ag.autogen_easynpc(self.ctx, dict(self.SPEC), hooks, snapshot=None, restore=None,  # noqa: E731
                                         execute=False)
        self.assertEqual(("NEEDS_GENERATION", False), (run()["status"], run()["disabled"]))
        self.assertEqual("+EasyNPC Output\n+Lux\n", (self.profile / "modlist.txt").read_text(encoding="utf-8"))
        (self.output / ESP).write_bytes(b"restored older plugin")
        self.assertTrue(run()["disabled"])
        self.assertEqual("-EasyNPC Output\n+Lux\n", (self.profile / "modlist.txt").read_text(encoding="utf-8"))

    def test_current_state_of_another_build_regenerates(self):
        # The profile (state) was rolled back, the output was not: the receipt names other inputs.
        self.assertEqual("CURRENT", self.run_easynpc("2026-11-27 [INF] All tasks completed\n")["status"])
        receipt_path = self.output / ".modops-autogen.json"
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        receipt_path.write_text(json.dumps(dict(receipt, input_fingerprint="older inputs")), encoding="utf-8")
        self.assertEqual("CURRENT", self.run_easynpc("2026-11-27 [INF] All tasks completed\n")["status"])
        self.assertEqual(2, self.starts)

    def test_foreign_edit_of_a_current_output_is_left_to_the_ownership_check(self):
        self.run_easynpc("2026-11-27 [INF] All tasks completed\n")
        (self.output / ESP).write_bytes(b"edited by another tool")
        self.assertEqual("CURRENT", self.run_easynpc("")["status"])
        self.assertEqual(1, self.starts)
        self.assertEqual([f"{ESP} in EasyNPC Output differs from its receipt hash"],
                         conflicts.generator_ownership_problems(self.mo2, conflicts.ordered_mods(self.profile)))


def layer(index, color, value, preset):
    return [(b"TINI", bytes([index, 0])), (b"TINC", bytes(color)), (b"TINV", value.to_bytes(4, "little")),
            (b"TIAS", preset.to_bytes(2, "little", signed=True))]


class FaceCheckTests(Base):
    def test_tint_preset_index_alone_is_not_a_mismatch(self):
        # dunBluePalaceMareMaiden: USSEP keeps the preset (TIAS 652), EasyNPC writes -1.
        self.skyrim = {NPC: npc() + layer(16, (0xAC, 0x9F, 0x97, 0), 100, 652)}
        self.write_game()
        self.output(npc() + layer(16, (0xAC, 0x9F, 0x97, 0), 100, -1))
        self.names.append(OUT)
        cover = self.assess()["face_coverage"]
        self.assertEqual({"match": 1}, cover["on"])

    def test_tint_colour_difference_is_still_a_regression(self):
        self.skyrim = {NPC: npc() + layer(16, (0xAC, 0x9F, 0x97, 0), 100, 652)}
        self.write_game()
        self.output(npc() + layer(16, (0x10, 0x20, 0x30, 0), 100, 652))
        self.names.append(OUT)
        verdict = self.assess()
        self.assertTrue(verdict["problems"][0].startswith("FACE_COVERAGE_REGRESSION"), verdict)

    def test_plugins_txt_without_base_masters_still_sees_the_vanilla_record(self):
        # MO2 rewrites plugins.txt without Skyrim.esm; the engine loads it anyway.
        self.output(npc(face_ftst=0x777))
        verdict = self.assess(names=[OUT])
        self.assertTrue(verdict["problems"][0].startswith("FACE_COVERAGE_REGRESSION"), verdict)
        cover = verdict["face_coverage"]
        self.assertEqual(({"mismatch": 1}, {"match": 1}), (cover["on"], cover["off"]))

    def test_new_mismatch_on_one_npc_is_not_hidden_by_fixes_on_others(self):
        # The output fixes two vanilla NPCs that Faces.esp breaks, and breaks the mod-sourced Lady NPC.
        vanilla = (0x801, 0x802)
        self.skyrim = {form: npc(edid="Vanilla%x" % form) for form in vanilla}
        write_plugin(self.game / "Skyrim.esm", [], {
            b"RACE": {RACE: race_record()},
            b"HDPT": {HEAD_DEFAULT: [(b"PNAM", u32(0))], HEAD_HAIR: [(b"PNAM", u32(1))]},
            b"NPC_": self.skyrim})
        make_bsa(self.game / "Skyrim - Meshes0.bsa",
                 [rel for form in vanilla for rel in (facegeom("skyrim.esm", form), tint("skyrim.esm", form))])
        write_plugin(self.mods / "Faces" / "Faces.esp", ["Skyrim.esm"],
                     {b"NPC_": {form: npc(face_ftst=0x777, edid="Vanilla%x" % form) for form in vanilla}})
        write_plugin(self.mods / "Lady" / "Lady.esp", ["Skyrim.esm"], {b"NPC_": {0x01000800: npc(edid="Lady")}})
        for rel in ("meshes/actors/character/facegendata/facegeom/lady.esp/00000800.nif",
                    "textures/actors/character/facegendata/facetint/lady.esp/00000800.dds"):
            (self.mods / "Lady" / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.mods / "Lady" / rel).write_bytes(b"x")
        rows = {form: npc(edid="Vanilla%x" % form) for form in vanilla}
        rows[0x02000800] = npc(parts=(0x212,), edid="Lady")
        write_plugin(self.out / OUT, ["Skyrim.esm", "Faces.esp", "Lady.esp"], {b"NPC_": rows})
        self.order = ["Faces", "Lady"]
        verdict = self.assess(names=["Skyrim.esm", "Faces.esp", "Lady.esp", OUT])
        cover = verdict["face_coverage"]
        self.assertEqual((1, 2), (cover["on"]["mismatch"], cover["off"]["mismatch"]))
        self.assertTrue(cover["regression"])
        self.assertEqual([("Lady", "lady.esp:00000800", "match")],
                         [(m["edid"], m["form"], m["without"]) for m in cover["new_mismatches"]])
        self.assertIn("PNAM", cover["new_mismatches"][0]["fields"])
        self.assertIn("Lady lady.esp:00000800", verdict["problems"][0])
        self.assertTrue(verdict["problems"][0].startswith("FACE_COVERAGE_REGRESSION"), verdict)

    def test_creation_club_plugin_missing_from_plugins_txt_is_modelled(self):
        # MO2 leaves Skyrim.ccc creations out of plugins.txt; the engine loads them after the base masters.
        game_root = self.game.parent
        (game_root / "Skyrim.ccc").write_text("ccTest.esm\n", encoding="utf-8")
        write_plugin(self.game / "ccTest.esm", ["Skyrim.esm"], {b"NPC_": {0x01000800: npc(edid="Creation")}},
                     flags=1)
        make_bsa(self.game / "ccTest.bsa", [facegeom("cctest.esm", NPC), tint("cctest.esm", NPC)])
        write_plugin(self.out / OUT, ["Skyrim.esm", "ccTest.esm"],
                     {b"NPC_": {0x01000800: npc(face_ftst=0x777, edid="Creation")}})
        profile = self.base / "profile"
        profile.mkdir()
        (profile / "modlist.txt").write_text("", encoding="utf-8")
        (profile / "plugins.txt").write_text("*%s\n" % OUT, encoding="utf-8")
        ctx = SimpleNamespace(profile_dir=profile, mo2=self.base, game=game_root)
        context = ag._face_context(ctx, "EasyNPC Output")
        self.assertEqual(list(modops.BASE_MASTERS) + ["ccTest.esm"], context["implicit_plugins"])
        cover = chk.assess_output(self.out, "", context=context)["face_coverage"]
        self.assertEqual(({"mismatch": 1}, {"match": 1}), (cover["on"], cover["off"]))
        self.assertEqual(["Creation"], [m["edid"] for m in cover["new_mismatches"]])
        # Base masters alone (the earlier list) leave the creation's record unmodelled.
        base_only = chk.face_coverage(self.out, OUT, context["mods_dir"], [], self.game, [OUT], None)
        self.assertEqual({"source_unknown": 1}, base_only["on"])

    def dependent_patch(self, subs):
        # The output keeps the vanilla face; Patch.esp masters the output, so it loads only with it.
        self.output(npc())
        write_plugin(self.mods / "Patch" / "Patch.esp", ["Skyrim.esm", OUT], {b"NPC_": {NPC: subs}})
        self.order.append("Patch")
        return chk.face_coverage(self.out, OUT, self.mods, self.order, self.game, ["Skyrim.esm", OUT, "Patch.esp"],
                                 "EasyNPC Output")

    def test_dependent_patch_with_dangling_head_parts_is_left_to_face_forward(self):
        # FastLean patch case (DLC1Vingalmo/DLC1Harkon): head part 0x999 exists in no plugin.
        cover = self.dependent_patch(npc(parts=(0x999,)))
        self.assertFalse(cover["regression"], cover)
        self.assertEqual([], cover["new_mismatches"])
        self.assertEqual([("skyrim.esm:00000800", "patch.esp")],
                         [(m["form"], m["winner"]) for m in cover["left_to_face_forward"]])

    def test_dependent_patch_with_existing_head_parts_still_blocks(self):
        cover = self.dependent_patch(npc(face_ftst=0x777))
        self.assertTrue(cover["regression"], cover)
        self.assertEqual(["skyrim.esm:00000800"], [m["form"] for m in cover["new_mismatches"]])
        self.assertEqual([], cover["left_to_face_forward"])


class FaceForwardLeftoverTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="a4e-")
        self.addCleanup(temp.cleanup)
        self.ctx = SimpleNamespace(profile_dir=Path(temp.name))
        (self.ctx.profile_dir / "modops-easynpc-auto.json").write_text(json.dumps({
            "status": "CURRENT", "assessment": {"face_coverage": {"left_to_face_forward": [
                {"form": "dawnguard.esm:00003360"}, {"form": "dawnguard.esm:00003ba7"}]}}}), encoding="utf-8")
        self.state = self.ctx.profile_dir / "modops-face-forward.json"

    def report(self, result):
        return quiet(modops._report_face_forward_leftovers, self.ctx, result)

    def test_unrepaired_npcs_are_a_face_regression_of_the_run(self):
        self.state.write_text(json.dumps({"npcs": ["dawnguard.esm:00003360"]}), encoding="utf-8")
        missing = self.report({"status": "GENERATED", "npcs": ["dawnguard.esm:00003360"]})
        self.assertEqual(["dawnguard.esm:00003ba7"], missing)
        self.assertEqual(missing, json.loads(self.state.read_text(encoding="utf-8"))["easynpc_face_regression"])
        self.assertEqual(["dawnguard.esm:00003360", "dawnguard.esm:00003ba7"], self.report(None))

    def test_all_repaired_clears_the_record(self):
        self.state.write_text(json.dumps({"easynpc_face_regression": ["dawnguard.esm:00003ba7"]}), encoding="utf-8")
        self.assertEqual([], self.report({"npcs": ["dawnguard.esm:00003360", "dawnguard.esm:00003ba7"]}))
        self.assertEqual([], json.loads(self.state.read_text(encoding="utf-8"))["easynpc_face_regression"])


if __name__ == "__main__":
    unittest.main()
