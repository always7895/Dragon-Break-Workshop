"""A4c: a failed go leaves EasyNPC Output consistent with its receipt; the face check ignores the"""
import contextlib, hashlib, io, json, shutil, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, str(Path(__file__).resolve().parent))
from easynpc_fixture import facegeom, make_bsa, make_plugin  # noqa: E402
from fixture import FakeMO2  # noqa: E402
from test_p3_order_faces_textures import HEAD_DEFAULT, HEAD_HAIR, NPC, OUT, RACE, Base, npc, race_record, tint, u32, write_plugin  # noqa: E402
from test_t35_no_manual import FakeClock, FakeProc, make_hooks  # noqa: E402
from test_t38_easynpc_rollback import FAIL_LOG, MASTERS  # noqa: E402
import modops, modops_autogen as ag, modops_conflicts as conflicts, modops_easynpc_check as chk  # noqa: E402
ESP = "NPC Appearances Merged.esp"
sha = lambda data: hashlib.sha256(data).hexdigest()
def _quiet(fn, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)
class GoFailureRestoreTests(unittest.TestCase):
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
        self.ctx = SimpleNamespace(mo2=self.mo2, ini=ini, game=None, backup=base / "backup", profile="Main", profile_dir=profile_dir, _extra_snapshots=[])
        self.ctx.backup.mkdir()
        self.out = self.mo2 / "mods" / "EasyNPC Output"
        self.out.mkdir(parents=True)
        (self.out / ESP).write_bytes(b"old build")
        self.pre_install = _quiet(modops.snapshot, self.ctx)
        self.ctx._extra_snapshots.append(str(_quiet(modops.snapshot, self.ctx, mod_files=[self.out / ESP])))
        (self.out / ESP).write_bytes(b"new build")
        (self.out / ".modops-autogen.json").write_text(json.dumps({"files": {ESP: sha(b"new build")}}), encoding="utf-8")
    def problems(self):
        return conflicts.generator_ownership_problems(self.mo2, conflicts.ordered_mods(self.ctx.profile_dir))
    def test_failed_go_keeps_rewritten_and_catches_foreign_edit(self):
        _quiet(modops.restore_go_failure, self.ctx, None, self.pre_install)
        self.assertEqual((b"new build", []), ((self.out / ESP).read_bytes(), self.problems()))
        self.setUp()
        (self.out / ESP).write_bytes(b"edited by another tool")
        _quiet(modops.restore_go_failure, self.ctx, None, self.pre_install)
        self.assertEqual((b"old build", [f"{ESP} in EasyNPC Output differs from its receipt hash"]), ((self.out / ESP).read_bytes(), self.problems()))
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
        self.clock, self.starts, self.output = FakeClock(), 0, self.mo2 / "mods" / "EasyNPC Output"
    def run_easynpc(self, log):
        hooks, log_file = make_hooks(self.clock, logs=(logs_ref := {})), self.appdata / "Log_20261127_002900_1.txt"
        def launch(exe, args):
            self.starts += 1
            log_file.write_text("x", encoding="utf-8")
            logs_ref[str(log_file)] = log
            merge = self.mo2 / "mods" / "NPC Merge 2026-11-27"
            merge.mkdir(exist_ok=True)
            make_plugin(merge / ESP, MASTERS, (0x100,))
            (merge / "build_info.json").write_text("{}", encoding="utf-8")
            return FakeProc(clock=self.clock)
        hooks.launch = launch
        return ag.autogen_easynpc(self.ctx, dict(self.SPEC, local_appdata=str(self.appdata)), hooks, snapshot=lambda ctx, mods=(): self.base / "snap", restore=lambda s: None)
    def installed(self, esp_bytes, receipt_esp_bytes):
        self.output.mkdir(exist_ok=True)
        (self.output / ESP).write_bytes(esp_bytes)
        (self.output / ".modops-autogen.json").write_text(json.dumps({ "assessment": {"complete": True}, "files": {ESP: sha(receipt_esp_bytes)}, "input_fingerprint": "older inputs", "schema": "modops.easynpc-auto.v1"}), encoding="utf-8")
    def test_stale_missing_dry_current_and_foreign_edit(self):
        for esp, rec, log, exp_st, exp_dis in ((b"older plugin", b"newer plugin", FAIL_LOG, "FAILED", True), (b"plugin", b"plugin", FAIL_LOG, "FAILED", False), (b"older plugin", b"newer plugin", "2026-11-27 [FTL] EasyNPC crashed\n", "FAILED", True)):
            with self.subTest(log=log[:20], exp_dis=exp_dis):
                self.setUp()
                self.installed(esp, rec)
                res = self.run_easynpc(log)
                self.assertEqual((exp_st, exp_dis, "-EasyNPC Output\n+Lux\n" if exp_dis else "+EasyNPC Output\n+Lux\n"), (res["status"], res["disabled"], (self.profile / "modlist.txt").read_text(encoding="utf-8")), res)
                if "[FTL]" in log:
                    self.assertFalse(res["error"].startswith("OUTPUT_INCOMPLETE"), res)
                if exp_dis and log == FAIL_LOG:
                    self.assertEqual([], conflicts.generator_ownership_problems(self.mo2, conflicts.ordered_mods(self.profile)))
        self.setUp()
        shutil.rmtree(self.mo2 / "tools")
        self.installed(b"older plugin", b"newer plugin")
        r_miss = self.run_easynpc("")
        self.assertEqual(("TOOL_MISSING", True, "-EasyNPC Output\n+Lux\n", []), (r_miss["status"], r_miss["disabled"], (self.profile / "modlist.txt").read_text(encoding="utf-8"), conflicts.generator_ownership_problems(self.mo2, conflicts.ordered_mods(self.profile))))
        self.setUp()
        self.installed(b"plugin", b"plugin")
        run = lambda: ag.autogen_easynpc(self.ctx, dict(self.SPEC), make_hooks(self.clock), snapshot=None, restore=None, execute=False)
        self.assertEqual(("NEEDS_GENERATION", False, "+EasyNPC Output\n+Lux\n"), (run()["status"], run()["disabled"], (self.profile / "modlist.txt").read_text(encoding="utf-8")))
        (self.output / ESP).write_bytes(b"restored older plugin")
        self.assertEqual((True, "-EasyNPC Output\n+Lux\n"), (run()["disabled"], (self.profile / "modlist.txt").read_text(encoding="utf-8")))
        self.setUp()
        self.assertEqual("CURRENT", self.run_easynpc("2026-11-27 [INF] All tasks completed\n")["status"])
        rp = self.output / ".modops-autogen.json"
        rp.write_text(json.dumps(dict(json.loads(rp.read_text(encoding="utf-8")), input_fingerprint="older inputs")), encoding="utf-8")
        self.assertEqual(("CURRENT", 2), (self.run_easynpc("2026-11-27 [INF] All tasks completed\n")["status"], self.starts))
        self.setUp()
        self.run_easynpc("2026-11-27 [INF] All tasks completed\n")
        (self.output / ESP).write_bytes(b"edited by another tool")
        self.assertEqual(("CURRENT", 1, [f"{ESP} in EasyNPC Output differs from its receipt hash"]), (self.run_easynpc("")["status"], self.starts, conflicts.generator_ownership_problems(self.mo2, conflicts.ordered_mods(self.profile))))
def layer(index, color, value, preset):
    return [(b"TINI", bytes([index, 0])), (b"TINC", bytes(color)), (b"TINV", value.to_bytes(4, "little")), (b"TIAS", preset.to_bytes(2, "little", signed=True))]
class FaceCheckTests(Base):
    def test_tint_mismatch_creation_club_and_dependent_patch(self):
        self.skyrim = {NPC: npc() + layer(16, (0xAC, 0x9F, 0x97, 0), 100, 652)}
        self.write_game()
        self.output(npc() + layer(16, (0xAC, 0x9F, 0x97, 0), 100, -1))
        self.names.append(OUT)
        self.assertEqual({"match": 1}, self.assess()["face_coverage"]["on"])
        self.output(npc() + layer(16, (0x10, 0x20, 0x30, 0), 100, 652))
        self.assertTrue(self.assess()["problems"][0].startswith("FACE_COVERAGE_REGRESSION"))
        self.setUp()
        self.output(npc(face_ftst=0x777))
        v = self.assess(names=[OUT])
        self.assertTrue(v["problems"][0].startswith("FACE_COVERAGE_REGRESSION") and (v["face_coverage"]["on"], v["face_coverage"]["off"]) == ({"mismatch": 1}, {"match": 1}))
        self.setUp()
        vanilla = (0x801, 0x802)
        self.skyrim = {f: npc(edid=f"Vanilla{f:x}") for f in vanilla}
        write_plugin(self.game / "Skyrim.esm", [], {b"RACE": {RACE: race_record()}, b"HDPT": {HEAD_DEFAULT: [(b"PNAM", u32(0))], HEAD_HAIR: [(b"PNAM", u32(1))]}, b"NPC_": self.skyrim})
        make_bsa(self.game / "Skyrim - Meshes0.bsa", [r for f in vanilla for r in (facegeom("skyrim.esm", f), tint("skyrim.esm", f))])
        write_plugin(self.mods / "Faces" / "Faces.esp", ["Skyrim.esm"], {b"NPC_": {f: npc(face_ftst=0x777, edid=f"Vanilla{f:x}") for f in vanilla}})
        write_plugin(self.mods / "Lady" / "Lady.esp", ["Skyrim.esm"], {b"NPC_": {0x01000800: npc(edid="Lady")}})
        for rel in ("meshes/actors/character/facegendata/facegeom/lady.esp/00000800.nif", "textures/actors/character/facegendata/facetint/lady.esp/00000800.dds"):
            (self.mods / "Lady" / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.mods / "Lady" / rel).write_bytes(b"x")
        rows = {f: npc(edid=f"Vanilla{f:x}") for f in vanilla}
        rows[0x02000800] = npc(parts=(0x212,), edid="Lady")
        write_plugin(self.out / OUT, ["Skyrim.esm", "Faces.esp", "Lady.esp"], {b"NPC_": rows})
        self.order = ["Faces", "Lady"]
        v = self.assess(names=["Skyrim.esm", "Faces.esp", "Lady.esp", OUT])
        cov = v["face_coverage"]
        self.assertTrue(((1, 2, True, [("Lady", "lady.esp:00000800", "match")])) == ((cov["on"]["mismatch"], cov["off"]["mismatch"], cov["regression"], [(m["edid"], m["form"], m["without"]) for m in cov["new_mismatches"]])) and ("PNAM" in cov["new_mismatches"][0]["fields"] and "Lady lady.esp:00000800" in v["problems"][0] and v["problems"][0].startswith("FACE_COVERAGE_REGRESSION")))
        self.setUp()
        gr = self.game.parent
        (gr / "Skyrim.ccc").write_text("ccTest.esm\n", encoding="utf-8")
        write_plugin(self.game / "ccTest.esm", ["Skyrim.esm"], {b"NPC_": {0x01000800: npc(edid="Creation")}}, flags=1)
        make_bsa(self.game / "ccTest.bsa", [facegeom("cctest.esm", NPC), tint("cctest.esm", NPC)])
        write_plugin(self.out / OUT, ["Skyrim.esm", "ccTest.esm"], {b"NPC_": {0x01000800: npc(face_ftst=0x777, edid="Creation")}})
        prof = self.base / "profile"
        prof.mkdir()
        (prof / "modlist.txt").write_text("", encoding="utf-8")
        (prof / "plugins.txt").write_text(f"*{OUT}\n", encoding="utf-8")
        ctx = SimpleNamespace(profile_dir=prof, mo2=self.base, game=gr)
        context = ag._face_context(ctx, "EasyNPC Output")
        self.assertEqual(list(modops.BASE_MASTERS) + ["ccTest.esm"], context["implicit_plugins"])
        c2 = chk.assess_output(self.out, "", context=context)["face_coverage"]
        self.assertEqual(({"mismatch": 1}, {"match": 1}, ["Creation"], {"source_unknown": 1}), (c2["on"], c2["off"], [m["edid"] for m in c2["new_mismatches"]], chk.face_coverage(self.out, OUT, context["mods_dir"], [], self.game, [OUT], None)["on"]))
        for subs, exp_reg, exp_new, exp_lff in ((npc(parts=(0x999,)), False, [], [("skyrim.esm:00000800", "patch.esp")]), (npc(face_ftst=0x777), True, ["skyrim.esm:00000800"], [])):
            self.setUp()
            self.output(npc())
            write_plugin(self.mods / "Patch" / "Patch.esp", ["Skyrim.esm", OUT], {b"NPC_": {NPC: subs}})
            self.order.append("Patch")
            cp = chk.face_coverage(self.out, OUT, self.mods, self.order, self.game, ["Skyrim.esm", OUT, "Patch.esp"], "EasyNPC Output")
            self.assertEqual((exp_reg, exp_new, exp_lff), (cp["regression"], [m["form"] for m in cp["new_mismatches"]], [(m["form"], m["winner"]) for m in cp["left_to_face_forward"]]))
    def test_inherited_tint_only_is_not_a_regression(self):
        usmp, fake = layer(16, (0x10, 0x20, 0x30, 0), 100, 652), layer(16, (0x40, 0x50, 0x60, 0), 100, 652)
        for usmp_face, out_face, exp in ((npc() + usmp, npc() + usmp, (False, [], [["TINT"]])), (npc() + usmp, npc() + fake, (True, [["TINT"]], [])), (npc(parts=(0x212,)) + usmp, npc(parts=(0x212,)) + usmp, (True, [["PNAM", "TINT"]], []))):
            with self.subTest(exp=exp):
                self.setUp()
                self.mod("USMP", "Unofficial Skyrim Modders Patch.esp", usmp_face)
                self.mod("IW", "Immersive Weapons.esp", npc())
                self.output(out_face)
                self.names.append(OUT)
                cov = self.assess()["face_coverage"]
                self.assertEqual(exp, (cov["regression"], [m["fields"] for m in cov["new_mismatches"]], [m["fields"] for m in cov["inherited_tint"]]), cov)
                self.assertEqual(["Tester skyrim.esm:00000800"], [f"{m['edid']} {m['form']}" for m in cov["new_mismatches"] + cov["inherited_tint"]])
    def test_hybrid_appearance_pnam_and_usmp_tint_is_inherited(self):
        # Run 25 DBInitiate1/2: EasyNPC takes PNAMs + FaceGen from the appearance plugin and TINT layers from USMP.
        usmp, fake, look = layer(16, (0x10, 0x20, 0x30, 0), 100, 652), layer(16, (0x40, 0x50, 0x60, 0), 100, 652), npc(parts=(HEAD_HAIR, 0x212))
        for out_face, exp in ((look + usmp, (False, [], [["TINT"]])), (look + fake, (True, [["TINT"]], []))):
            with self.subTest(exp=exp):
                self.setUp()
                self.mod("USMP", "Unofficial Skyrim Modders Patch.esp", npc() + usmp)
                self.mod("Look", "Look.esp", look, loose=("meshes/actors/character/facegendata/facegeom/skyrim.esm/00000800.nif", "textures/actors/character/facegendata/facetint/skyrim.esm/00000800.dds"))
                self.output(out_face)
                self.names.append(OUT)
                cov = self.assess()["face_coverage"]
                self.assertEqual(exp, (cov["regression"], [m["fields"] for m in cov["new_mismatches"]], [m["fields"] for m in cov["inherited_tint"]]), cov)
class FaceForwardLeftoverTests(unittest.TestCase):
    def test_unrepaired_and_all_repaired(self):
        with tempfile.TemporaryDirectory(prefix="a4e-") as tmp:
            ctx = SimpleNamespace(profile_dir=Path(tmp))
            (ctx.profile_dir / "modops-easynpc-auto.json").write_text(json.dumps({ "status": "CURRENT", "assessment": {"face_coverage": {"left_to_face_forward": [ {"form": "dawnguard.esm:00003360"}, {"form": "dawnguard.esm:00003ba7"}]}}}), encoding="utf-8")
            state = ctx.profile_dir / "modops-face-forward.json"
            state.write_text(json.dumps({"npcs": ["dawnguard.esm:00003360"]}), encoding="utf-8")
            missing = _quiet(modops._report_face_forward_leftovers, ctx, {"status": "GENERATED", "npcs": ["dawnguard.esm:00003360"]})
            self.assertEqual((["dawnguard.esm:00003ba7"], ["dawnguard.esm:00003ba7"], ["dawnguard.esm:00003360", "dawnguard.esm:00003ba7"]), (missing, json.loads(state.read_text(encoding="utf-8"))["easynpc_face_regression"], _quiet(modops._report_face_forward_leftovers, ctx, None)))
            state.write_text(json.dumps({"easynpc_face_regression": ["dawnguard.esm:00003ba7"]}), encoding="utf-8")
            self.assertEqual(([], []), (_quiet(modops._report_face_forward_leftovers, ctx, {"npcs": ["dawnguard.esm:00003360", "dawnguard.esm:00003ba7"]}), json.loads(state.read_text(encoding="utf-8"))["easynpc_face_regression"]))
