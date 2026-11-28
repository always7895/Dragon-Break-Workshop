"""F5: LOD tool switches, log and exit-code gates, LOD plugin placement, order drift and the
post-LOD plugin/reference budgets, plus grass failures that fail go."""
import contextlib
import json
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_t35_no_manual as _t35  # noqa: E402

from fixture import FakeMO2, modops  # noqa: E402
import modops_autogen as ag  # noqa: E402
import modops_compat  # noqa: E402
import modops_mcm  # noqa: E402
import modops_stability as stability  # noqa: E402
import modops_gui_run as gr  # noqa: E402
import modops_lod as lod  # noqa: E402
import modops_refcount as rc  # noqa: E402

TEXGEN_TAIL = (Path(__file__).resolve().parent / "fixtures" / "a1-texgen-log-tail.txt").read_text(encoding="utf-8")
MASTERS = {"skyrim.esm", "update.esm", "dyndolod.esm", "a.esm", "b.esm"}


def is_master(name):
    return name.casefold() in MASTERS


class ExitingProc:
    """A launcher process that has exited with `code` once the tool was told to finish."""

    def __init__(self, code):
        self.pid = 4243
        self.code = code

    def poll(self):
        return self.code

    def wait(self, timeout=None):
        return self.code


class LodTools(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        paths = {k: self.root / "tools" / (k + ".exe") for k in ag.LOD_TOOL_ORDER}
        automation = {"idle_wait_seconds": 0, "worldspaces": ["Tamriel", "DLC2SolstheimWorld"]}
        self.tools = {t["key"]: t for t in ag.build_lod_tools(mock.Mock(), automation, paths,
                                                              self.root / "work", "High")}

    def run_tool(self, tool, log_text, proc=None):
        clock = _t35.FakeClock()
        logs = {tool["log_path"]: log_text}
        launched = []
        hooks = _t35.make_hooks(clock, logs=logs, proc=proc)
        inner = hooks.launch
        hooks.launch = lambda exe, args: launched.append(args) or inner(exe, args)
        tool = dict(tool, setup_steps=[], start_steps=[], finish_steps=[], timeout_seconds=60)
        tool.pop("completion_dialog", None)
        evidence_path = self.root / "evidence.json"
        try:
            gr.run_gui_tool(hooks, tool, evidence_path=evidence_path)
        finally:
            self.evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
        return launched

    def test_built_switches_are_documented_and_a_bad_switch_never_launches(self):
        for tool in self.tools.values():
            gr.check_switches(tool)  # -sse, -o:<folder>\, -t:<folder>\
        bad = dict(self.tools["texgen"], args=self.tools["texgen"]["args"] + ["-autoexit"])
        with self.assertRaisesRegex(gr.AutogenError, "UNSUPPORTED_SWITCH: texgen: -autoexit"):
            self.run_tool(bad, TEXGEN_TAIL)
        self.assertEqual("FAILED", self.evidence["status"])
        for arg in ("-o:C:\\Out", '-o:"C:\\Out\\"', "-tes5", "-p:C:\\plugins"):
            with self.assertRaises(gr.AutogenError, msg=arg):
                gr.check_switches({"label": "x", "args": [arg], "allowed_switches": ag.LOD_SWITCHES})

    def test_real_texgen_log_passes_and_a_known_error_line_fails(self):
        launched = self.run_tool(self.tools["texgen"], TEXGEN_TAIL)
        self.assertEqual(1, len(launched))
        self.assertEqual("SUCCESS", self.evidence["status"])
        broken = TEXGEN_TAIL + "[02:33] LODGen process error, exit code 3\n"
        with self.assertRaisesRegex(gr.AutogenError, "LOG_ERROR: texgen: .*LODGen process error"):
            self.run_tool(self.tools["texgen"], broken)
        self.assertEqual("FAILED", self.evidence["status"])

    def test_dyndolod_needs_the_documented_end_lines_for_every_worldspace(self):
        done = ("DynDOLOD plugins generated successfully\n"
                "LODGen generated object LOD for Tamriel successfully\n")
        with self.assertRaisesRegex(gr.AutogenError, "LOG_INCOMPLETE: dyndolod: .*DLC2SolstheimWorld"):
            self.run_tool(self.tools["dyndolod"], done)
        self.run_tool(self.tools["dyndolod"],
                      done + "LODGen generated object LOD for DLC2SolstheimWorld successfully\n")
        self.assertEqual("SUCCESS", self.evidence["status"])
        with self.assertRaisesRegex(gr.AutogenError, "LOG_ERROR: dyndolod: .*Occlusion.esp is not the last"):
            self.run_tool(self.tools["dyndolod"],
                          "<Error: Occlusion.esp is not the last plugin or could not be added>\n" + done)

    def test_nonzero_exit_code_fails_the_tool(self):
        with self.assertRaisesRegex(gr.AutogenError, "TOOL_EXIT_CODE: texgen: 1"):
            self.run_tool(self.tools["texgen"], TEXGEN_TAIL, proc=ExitingProc(1))
        self.assertEqual(1, self.evidence["exit_code"])
        self.run_tool(self.tools["texgen"], TEXGEN_TAIL, proc=ExitingProc(0))
        self.assertEqual("SUCCESS", self.evidence["status"])


class Placement(unittest.TestCase):
    LIVE_LIKE = ["Skyrim.esm", "Update.esm", "A.esm", "DynDOLOD.esm", "B.esm", "X.esp", "Occlusion.esp",
                 "Y.esp", "DynDOLOD.esp", "Z.esp", "ModOps - Conflict Patch.esp",
                 "ModOps - CHT Fill - X.esp", "ModOps - Face Forward.esp"]
    WANT = ["Skyrim.esm", "Update.esm", "A.esm", "B.esm", "DynDOLOD.esm", "X.esp", "Y.esp", "Z.esp",
            "DynDOLOD.esp", "Occlusion.esp", "ModOps - Conflict Patch.esp", "ModOps - CHT Fill - X.esp",
            "ModOps - Face Forward.esp"]

    def test_documented_places_and_problems(self):
        self.assertEqual(self.WANT, lod.place_lod_plugins(self.LIVE_LIKE, is_master))
        problems = lod.placement_problems(self.LIVE_LIKE, is_master)
        self.assertEqual(2, len(problems))  # DynDOLOD.esp already sits at its slot
        self.assertIn("LOD_ORDER: DynDOLOD.esm at 4, expected 5", problems)
        self.assertIn("LOD_ORDER: Occlusion.esp at 7, expected 10", problems)
        self.assertEqual([], lod.placement_problems(self.WANT, is_master))
        # A plugin that is not part of the ModOps tail after Occlusion.esp is a violation.
        late = self.WANT + ["Late.esp"]
        self.assertTrue(lod.placement_problems(late, is_master))
        # Retained Synthesis output stays after the fills (write_profile) and counts as tail.
        synth = self.WANT + ["Synthesis.esp"]
        self.assertEqual([], lod.placement_problems(synth, is_master, tail=["synthesis.esp"]))
        self.assertEqual(["X.esp"], lod.place_lod_plugins(["X.esp"], is_master))

    def test_non_contiguous_tail_moves_behind_the_lod_plugins(self):
        # LOOT left an ordinary plugin between tail rows: the tail rows still follow Occlusion.esp.
        names = ["Skyrim.esm", "DynDOLOD.esm", "A.esp", "DynDOLOD.esp", "Occlusion.esp",
                 "ModOps - CHT Fill - Dyn.esp", "Late.esp", "ModOps - Conflict Patch.esp"]
        want = ["Skyrim.esm", "DynDOLOD.esm", "A.esp", "Late.esp", "DynDOLOD.esp", "Occlusion.esp",
                "ModOps - CHT Fill - Dyn.esp", "ModOps - Conflict Patch.esp"]
        self.assertEqual(want, lod.place_lod_plugins(names, is_master))
        self.assertEqual([], lod.placement_problems(want, is_master))
        masters = {"modops - cht fill - dyn.esp": ["DynDOLOD.esp"],
                   "modops - conflict patch.esp": ["Occlusion.esp"]}
        for case in (names, want):
            placed = lod.place_lod_plugins(case, is_master)
            for plugin, needs in masters.items():
                row = [n for n in placed if n.casefold() == plugin][0]
                self.assertTrue(all(placed.index(m) < placed.index(row) for m in needs), placed)

    def test_inactive_row_inside_the_tail_and_a_dependent_follow_the_tail(self):
        names = ["Skyrim.esm", "A.esp", "DynDOLOD.esp", "ModOps - CHT Fill - Dyn.esp", "Inactive.esp",
                 "Synthesis.esp", "Occlusion.esp"]
        placed = lod.place_lod_plugins(names, is_master, tail=["synthesis.esp"])
        self.assertEqual(["Skyrim.esm", "A.esp", "Inactive.esp", "DynDOLOD.esp", "Occlusion.esp",
                          "ModOps - CHT Fill - Dyn.esp", "Synthesis.esp"], placed)
        # A plugin that masters Occlusion.esp (or a tail row) is never left in front of the LOD
        # plugins: the master list decides, whatever its name.
        names = ["Skyrim.esm", "Needs.esp", "DynDOLOD.esp", "Occlusion.esp", "After.esp"]
        masters = {"needs.esp": ["Occlusion.esp"], "after.esp": ["Needs.esp"]}
        placed = lod.place_lod_plugins(names, is_master, masters_of=lambda n: masters.get(n.casefold(), []))
        self.assertEqual(["Skyrim.esm", "DynDOLOD.esp", "Occlusion.esp", "Needs.esp", "After.esp"], placed)
        self.assertEqual([], lod.placement_problems(placed, is_master,
                                                    masters_of=lambda n: masters.get(n.casefold(), [])))

    def test_lock_with_a_non_contiguous_tail_and_an_inactive_row(self):
        with tempfile.TemporaryDirectory() as folder:
            profile = Path(folder)
            rows = ["*Skyrim.esm", "*DynDOLOD.esm", "*A.esp", "*DynDOLOD.esp", "*Occlusion.esp",
                    "*ModOps - CHT Fill - Dyn.esp", "Inactive.esp", "*Late.esp",
                    "*ModOps - Conflict Patch.esp"]
            (profile / "plugins.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
            lod.lock_lod_order(profile, is_master, lambda path, text: Path(path).write_text(text, encoding="utf-8"))
            got = (profile / "plugins.txt").read_text(encoding="utf-8").splitlines()
            self.assertEqual(["*Skyrim.esm", "*DynDOLOD.esm", "*A.esp", "Inactive.esp", "*Late.esp",
                              "*DynDOLOD.esp", "*Occlusion.esp", "*ModOps - CHT Fill - Dyn.esp",
                              "*ModOps - Conflict Patch.esp"], got)

    def test_lock_lod_order_in_modops_passes_masters(self):
        # write_profile and the post-LOD gates hand the same master reader to the placement.
        import inspect
        self.assertIn("masters_of", inspect.getsource(modops.lock_lod_order))
        self.assertIn("masters_of", inspect.getsource(modops._post_lod_gates))
        self.assertIn("place_lod_plugins", inspect.getsource(modops.write_profile))

    def test_lock_rewrites_both_files_and_keeps_flags_and_comments(self):
        with tempfile.TemporaryDirectory() as folder:
            profile = Path(folder)
            rows = ["# Generated by Dragon Break Workshop"] + [
                ("" if n == "Y.esp" else "*") + n for n in self.LIVE_LIKE]
            (profile / "plugins.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
            (profile / "loadorder.txt").write_text("\n".join(self.LIVE_LIKE) + "\n", encoding="utf-8")
            written = []

            def write_text(path, text):
                written.append(Path(path).name)
                Path(path).write_text(text, encoding="utf-8")
            self.assertEqual(["plugins.txt", "loadorder.txt"],
                             lod.lock_lod_order(profile, is_master, write_text))
            plugins = (profile / "plugins.txt").read_text(encoding="utf-8").splitlines()
            self.assertEqual("# Generated by Dragon Break Workshop", plugins[0])
            self.assertEqual([("" if n == "Y.esp" else "*") + n for n in self.WANT], plugins[1:])
            self.assertEqual(self.WANT, (profile / "loadorder.txt").read_text(encoding="utf-8").splitlines())
            self.assertEqual([], lod.lock_lod_order(profile, is_master, write_text))  # idempotent
            self.assertEqual(2, len(written))


class PostLodReport(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.ctx = SimpleNamespace(profile_dir=root / "profile", mo2=root / "mo2", game=root / "game")
        self.ctx.profile_dir.mkdir()
        rows = [n for n in Placement.WANT if n.casefold() not in ("skyrim.esm", "update.esm")]
        (self.ctx.profile_dir / "plugins.txt").write_text("".join("*" + n + "\n" for n in rows), encoding="utf-8")
        (self.ctx.profile_dir / "modops-lod-auto.json").write_text(
            json.dumps({"status": "CURRENT", "input_fingerprint": "fp"}), encoding="utf-8")
        self.refs = {"status": "REPORT", "spec_count": 300000, "total": 1800000, "plugins": 13,
                     "missing": [], "unreadable": []}
        self.seen = {}

    def report(self, *, now="fp", counts=None, refs=None, light=()):
        def count_refs(mo2, profile, data, implicit=()):
            self.seen["implicit"] = list(implicit)
            return dict(self.refs, **(refs or {}))
        return lod.post_lod_report(
            self.ctx, {"counts": counts or {"full": 9, "light": 2}, "issues": []},
            implicit=["Skyrim.esm", "Update.esm", "ccBGSSSE001-Fish.esm"], is_master=is_master,
            is_light=lambda n: n in light, fingerprint_now=now, count_refs=count_refs)

    def test_pass_counts_implicit_plugins(self):
        result = self.report(light={"ccBGSSSE001-Fish.esm"})
        self.assertEqual("PASS", result["status"], result["problems"])
        self.assertEqual(["Skyrim.esm", "Update.esm", "ccBGSSSE001-Fish.esm"], self.seen["implicit"])
        self.assertEqual((11, 3), (result["plugins"]["full"], result["plugins"]["light"]))
        self.assertEqual({"DynDOLOD.esm": 3, "DynDOLOD.esp": 7, "Occlusion.esp": 8}, result["lod_plugins"])

    def test_order_drift_fails(self):
        result = self.report(now="changed")
        self.assertEqual("FAIL", result["status"])
        self.assertTrue(any(p.startswith("ORDER_DRIFT") for p in result["problems"]))
        (self.ctx.profile_dir / "modops-lod-auto.json").write_text(json.dumps({"status": "FAILED"}))
        self.assertTrue(any(p.startswith("ORDER_UNVERIFIED") for p in self.report()["problems"]))

    def test_budgets_over_limit_fail(self):
        refs = self.report(refs={"spec_count": rc.FAIL_THRESHOLD})
        self.assertEqual(["REFS_OVER_LIMIT: 800000 >= 800000"], refs["problems"])
        self.assertEqual("PASS", self.report(refs={"spec_count": rc.FAIL_THRESHOLD - 1})["status"])
        # 252 listed full plugins plus three implicit full masters: 255 > 254.
        full = self.report(counts={"full": 252, "light": 0})
        self.assertEqual(["PLUGIN_BUDGET: full 255/254, light 0/4096"], full["problems"])
        light = self.report(counts={"full": 10, "light": 4096}, light={"ccBGSSSE001-Fish.esm"})
        self.assertIn("PLUGIN_BUDGET: full 12/254, light 4097/4096", light["problems"])
        missing = self.report(refs={"missing": ["Gone.esp"]})
        self.assertTrue(missing["problems"][0].startswith("REFS_UNVERIFIED"))

    def test_count_refs_counts_unlisted_implicit_plugins(self):
        (self.ctx.profile_dir / "plugins.txt").write_text("*A.esp\n", encoding="utf-8")
        result = rc.count_refs(self.ctx.mo2, self.ctx.profile_dir, None, implicit=["Skyrim.esm", "a.esp"])
        self.assertEqual(["Skyrim.esm", "A.esp"], result["missing"])


class GoTail(unittest.TestCase):
    def ctx(self):
        return SimpleNamespace(_go_report={"mode": "VERIFY", "result": "VERIFY_PASS"})

    def test_grass_failures_fail_go(self):
        self.assertEqual("GRASS_FAILED", modops.lod_grass_failure(
            None, {"status": "ALREADY_TRIED", "previous": "FAILED"}))
        # A DONE receipt whose cache is no longer ready or loaded is not a pass.
        self.assertEqual("GRASS_NOT_READY", modops.lod_grass_failure(
            None, {"status": "ALREADY_TRIED", "previous": "DONE"}))
        self.assertEqual("GRASS_SKIPPED", modops.lod_grass_failure(None, {"status": "SKIPPED", "error": "x"}))
        self.assertIsNone(modops.lod_grass_failure(None, {"status": "SKIPPED", "reason": "SKIPPED"}))
        hooks = _t35.make_hooks(_t35.FakeClock())

        def boom(ctx, execute, timeout_seconds=None):
            raise RuntimeError("x")
        with tempfile.TemporaryDirectory() as folder:
            ctx = SimpleNamespace(profile_dir=Path(folder))
            result = ag.grass_after_verify(ctx, {"grass_precache": True}, hooks, grass_precache=boom,
                                           fingerprint="")
        self.assertEqual("GRASS_SKIPPED", modops.lod_grass_failure(None, result))
        ctx = self.ctx()
        self.assertEqual(1, modops.finish_after_lod(ctx, None, [], 0, {"status": "CURRENT"},
                                                    {"status": "ALREADY_TRIED", "previous": "FAILED"}, None))
        self.assertEqual("GRASS_FAILED", ctx._go_report["post_verify_failure"])

    def test_done_grass_receipt_with_a_lost_cache_is_retried_once(self):
        hooks = _t35.make_hooks(_t35.FakeClock())
        calls = []

        def precache(ctx, execute, timeout_seconds=None):
            calls.append(execute)
            return {"status": "PASS" if execute else "NEEDS_CONSUMER_CONFIG"}
        with tempfile.TemporaryDirectory() as folder:
            ctx = SimpleNamespace(profile_dir=Path(folder))
            (ctx.profile_dir / "modops-grass-auto.json").write_text(
                json.dumps({"status": "DONE", "fingerprint": "fp"}), encoding="utf-8")
            result = ag.grass_after_verify(ctx, {"grass_precache": True}, hooks, grass_precache=precache,
                                           fingerprint="fp")
            self.assertEqual("DONE", result["status"])
            self.assertEqual("NEEDS_CONSUMER_CONFIG", result["retry_of_done"])
            self.assertEqual([False, True], calls)
            self.assertIsNone(modops.lod_grass_failure(None, result))

            def failing(ctx, execute, timeout_seconds=None):
                if execute:
                    raise OSError("still no cache")
                return {"status": "NEEDS_PRECACHE"}
            (ctx.profile_dir / "modops-grass-auto.json").write_text(
                json.dumps({"status": "DONE", "fingerprint": "fp"}), encoding="utf-8")
            failed = ag.grass_after_verify(ctx, {"grass_precache": True}, hooks, grass_precache=failing,
                                           fingerprint="fp")
            self.assertEqual("FAILED", failed["status"])
            self.assertEqual("GRASS_FAILED", modops.lod_grass_failure(None, failed))
            again = ag.grass_after_verify(ctx, {"grass_precache": True}, hooks, grass_precache=failing,
                                          fingerprint="fp")
            self.assertEqual({"status": "ALREADY_TRIED", "previous": "FAILED"}, again)

    def test_current_chain_runs_the_post_lod_gates(self):
        calls = []

        def gates(ctx, capacity_fn):
            calls.append("gates")
            raise modops.ModopsError("post-LOD gate FAIL: REFS_OVER_LIMIT")
        ctx = self.ctx()
        with mock.patch.object(modops, "_post_lod_gates", gates):
            self.assertEqual(1, modops.finish_after_lod(ctx, None, [], 0, {"status": "CURRENT"}, None, None))
        self.assertEqual(["gates"], calls)
        self.assertEqual("POST_LOD_GATE", ctx._go_report["post_verify_failure"])
        self.assertEqual("POST_VERIFY_FAILED", ctx._go_report["result"])
        with mock.patch.object(modops, "_post_lod_gates", lambda c, f: calls.append("ok")):
            self.assertEqual(0, modops.finish_after_lod(self.ctx(), None, [], 0, {"status": "CURRENT"}, None, None))
            self.assertEqual(0, modops.finish_after_lod(self.ctx(), None, [], 0, {"status": "DISABLED"}, None, None))
        self.assertEqual(["gates", "ok"], calls)


def _plugin(masters=(), master_flag=False):
    """A minimal TES4 record with `masters` MAST/DATA pairs (the ESM flag when master_flag)."""
    body = b"HEDR" + struct.pack("<HfII", 12, 1.71, 0, 0x800)
    for name in masters:
        raw = name.encode("ascii") + b"\0"
        body += b"MAST" + struct.pack("<H", len(raw)) + raw + b"DATA" + struct.pack("<H", 8) + bytes(8)
    return struct.pack("<4sIIIIHH", b"TES4", len(body), 1 if master_flag else 0, 0, 0, 44, 0) + body


class LootThenLockGo(FakeMO2, unittest.TestCase):
    """run_go with LOOT mocked to the order that used to fail: after go_loot the lock puts DynDOLOD.esp
    and Occlusion.esp in front of the CHT fill and the conflict patch, and go does not fail."""
    PLUGINS = {
        "Base.esm": _plugin(master_flag=True),
        "DynDOLOD.esm": _plugin(master_flag=True),
        "Plain.esp": _plugin(),
        "DynDOLOD.esp": _plugin(["DynDOLOD.esm"]),
        "Occlusion.esp": _plugin(["DynDOLOD.esm"]),
        "ModOps - CHT Fill - Dyn.esp": _plugin(["Base.esm", "DynDOLOD.esp"]),
        "Late.esp": _plugin(),
        "ModOps - Conflict Patch.esp": _plugin(["Base.esm", "Occlusion.esp"]),
    }
    LOOT_ORDER = ["Base.esm", "DynDOLOD.esm", "Plain.esp", "DynDOLOD.esp", "Occlusion.esp",
                  "ModOps - CHT Fill - Dyn.esp", "Late.esp", "ModOps - Conflict Patch.esp"]
    WANT = ["Base.esm", "DynDOLOD.esm", "Plain.esp", "Late.esp", "DynDOLOD.esp", "Occlusion.esp",
            "ModOps - CHT Fill - Dyn.esp", "ModOps - Conflict Patch.esp"]

    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True)
        mods = []
        for name, data in self.PLUGINS.items():
            folder = self.mo2 / "mods" / ("Mod " + name)
            folder.mkdir()
            (folder / name).write_bytes(data)
            mods.append("+Mod " + name)
        (self.ctx.profile_dir / "modlist.txt").write_text("\n".join(reversed(mods)) + "\n", encoding="utf-8")
        self.write_order(self.WANT)
        modops.write_json(self.ctx.catalogue, {"schema": "modops.modlist-catalog.v1", "entries": []})
        for name in ("run_mo2_generator", "download_verified"):
            patch = mock.patch.object(modops, name, side_effect=AssertionError(name))
            patch.start()
            self.addCleanup(patch.stop)
        self.args.soak_minutes = 1
        self.args.qa_save = None

    def write_order(self, names):
        (self.ctx.profile_dir / "plugins.txt").write_text("".join("*" + n + "\n" for n in names), encoding="utf-8")
        (self.ctx.profile_dir / "loadorder.txt").write_text("".join(n + "\n" for n in names), encoding="utf-8")

    def order(self):
        rows = (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8-sig").splitlines()
        return [r.lstrip("*") for r in rows if r.strip() and not r.startswith("#")]

    def patches(self):
        return [
            mock.patch.object(modops, "build_identity", return_value="fixture"),
            mock.patch.object(modops.Context, "validate_live"),
            mock.patch.object(modops, "require_owned_profile"),
            mock.patch.object(modops, "require_job_breakaway"),
            mock.patch.object(modops, "repair_mod_acls"),
            mock.patch.object(modops, "ensure_7zip", return_value=self.base / "7za.exe"),
            mock.patch.object(modops, "ensure_skse"),
            mock.patch.object(modops, "ensure_engine_part2"),
            mock.patch.object(modops, "check_skse_sources", return_value=[]),
            mock.patch.object(modops, "acquire", return_value={}),
            mock.patch.object(modops, "run_conflicts", side_effect=lambda ctx, entries, **kw: (entries, {})),
            mock.patch.object(modops, "generate", return_value=False),
            mock.patch.object(modops, "localize"),
            mock.patch.object(modops, "go_cht_fill", return_value={}),
            mock.patch.object(modops, "go_conflict_patch"),
            mock.patch.object(modops, "run_xedit_checks", return_value={
                "status": "NO_TARGETS", "targets": [], "disabled": []}),
            mock.patch.object(modops, "repair_active_masters", return_value=[]),
            mock.patch.object(modops, "run_one_game_stage", return_value=0),
            mock.patch.object(modops, "prune"),
            mock.patch.object(modops_mcm, "apply", return_value={"blockers": []}),
            mock.patch.object(modops_compat, "compat", return_value={}),
            mock.patch.object(modops_compat, "summary", return_value="compat"),
            mock.patch.object(stability, "hardware_report", return_value={}),
            mock.patch.object(stability, "disk_preflight", return_value={"warnings": []}),
            mock.patch.object(stability, "capacity", return_value={"over_capacity": False}),
            mock.patch.object(stability, "tune", return_value={}),
            mock.patch.object(stability, "skse_scan", return_value={}),
            mock.patch.object(stability, "grass_precache", return_value={"status": "SKIPPED"}),
            mock.patch.object(stability, "baseline_status",
                              return_value={"ready": True, "blockers": [], "unverified": []}),
            mock.patch.object(stability, "soak", return_value={"status": "PASS"}),
        ]

    def test_loot_order_is_locked_before_the_validator(self):
        seen = {}

        def loot(ctx, sorter):
            self.write_order(self.LOOT_ORDER)  # LOOT left Late.esp between the tail rows
            return {"status": "PASS"}
        real_lock = modops.lock_lod_order

        def lock(ctx):
            seen.setdefault("before_lock", self.order())
            result = real_lock(ctx)
            seen.setdefault("after_lock", self.order())
            return result
        validated = []
        real_validate = modops.require_valid_load_order

        def validate(ctx):
            validated.append(self.order())
            return real_validate(ctx)
        with contextlib.ExitStack() as stack:
            for patch in self.patches() + [
                    mock.patch.object(modops, "go_loot", side_effect=loot),
                    mock.patch.object(modops, "lock_lod_order", side_effect=lock),
                    mock.patch.object(modops, "require_valid_load_order", side_effect=validate)]:
                stack.enter_context(patch)
            self.assertEqual(0, modops.run_go(self.args))
        self.assertEqual(self.LOOT_ORDER, seen["before_lock"])
        self.assertEqual(self.WANT, seen["after_lock"])
        self.assertTrue(validated)
        for order in validated:
            self.assertLess(order.index("DynDOLOD.esp"), order.index("ModOps - CHT Fill - Dyn.esp"))
            self.assertLess(order.index("Occlusion.esp"), order.index("ModOps - Conflict Patch.esp"))
        self.assertEqual(self.WANT, self.order())

    def test_every_loot_call_site_is_followed_by_the_lock(self):
        text = (Path(modops.__file__)).read_text(encoding="utf-8")
        for call in ("loot=go_loot(ctx,loot_sort)", "result=loot_sort(ctx,provision=not args.no_provision)"):
            at = 0
            while True:
                at = text.find(call, at)
                if at < 0:
                    break
                tail = text[at + len(call):].lstrip().splitlines()[0]
                self.assertTrue(tail.startswith("lock_lod_order(ctx)"), (call, tail))
                at += len(call)
        self.assertEqual(3, text.count("lock_lod_order(ctx)") - text.count("def lock_lod_order(ctx)"))


if __name__ == "__main__":
    unittest.main()
