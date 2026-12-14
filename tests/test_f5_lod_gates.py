"""F5: LOD tool switches, log and exit-code gates, LOD plugin placement, order drift and go tail."""
import contextlib, inspect, json, struct, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_t35_no_manual as _t35  # noqa: E402
from fixture import FakeMO2, modops  # noqa: E402
import modops_autogen as ag, modops_compat, modops_gui_run as gr, modops_lod as lod, modops_mcm, modops_refcount as rc, modops_stability as stability  # noqa: E402

TEXGEN_TAIL = (Path(__file__).resolve().parent / "fixtures/a1-texgen-log-tail.txt").read_text(encoding="utf-8")
MASTERS = {"skyrim.esm", "update.esm", "dyndolod.esm", "a.esm", "b.esm"}
is_master = lambda name: name.casefold() in MASTERS

class ExitingProc:
    def __init__(self, code):
        self.pid, self.code = 4243, code
    def poll(self):
        return self.code
    def wait(self, timeout=None):
        return self.code

class LodToolsPlacementAndReportTests(unittest.TestCase):
    LIVE_LIKE = ["Skyrim.esm", "Update.esm", "A.esm", "DynDOLOD.esm", "B.esm", "X.esp", "Occlusion.esp",
                 "Y.esp", "DynDOLOD.esp", "Z.esp", "ModOps - Conflict Patch.esp", "ModOps - CHT Fill - X.esp", "ModOps - Face Forward.esp"]
    WANT = ["Skyrim.esm", "Update.esm", "A.esm", "B.esm", "DynDOLOD.esm", "X.esp", "Y.esp", "Z.esp",
            "DynDOLOD.esp", "Occlusion.esp", "ModOps - Conflict Patch.esp", "ModOps - CHT Fill - X.esp", "ModOps - Face Forward.esp"]

    def test_switches_logs_exit_codes_and_placement(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            tools = {t["key"]: t for t in ag.build_lod_tools(mock.Mock(), {"idle_wait_seconds": 0, "worldspaces": ["Tamriel", "DLC2SolstheimWorld"]},
                                                             {k: root / "tools" / (k + ".exe") for k in ag.LOD_TOOL_ORDER}, root / "work", "High")}
            ev_path = root / "evidence.json"
            def run_tool(tool, log_text, proc=None):
                launched, hooks = [], _t35.make_hooks(_t35.FakeClock(), logs={tool["log_path"]: log_text}, proc=proc)
                inner = hooks.launch
                hooks.launch = lambda exe, args: launched.append(args) or inner(exe, args)
                gr.run_gui_tool(hooks, {k: v for k, v in dict(tool, setup_steps=[], start_steps=[], finish_steps=[], timeout_seconds=60).items() if k != "completion_dialog"}, evidence_path=ev_path)
                return launched
            ev = lambda: json.loads(ev_path.read_text(encoding="utf-8"))
            for t in tools.values():
                gr.check_switches(t)
            with self.assertRaisesRegex(gr.AutogenError, "UNSUPPORTED_SWITCH: texgen: -autoexit"):
                run_tool(dict(tools["texgen"], args=tools["texgen"]["args"] + ["-autoexit"]), TEXGEN_TAIL)
            self.assertEqual("FAILED", ev()["status"])
            for arg in ("-o:C:\\Out", '-o:"C:\\Out\\"', "-tes5", "-p:C:\\plugins"):
                with self.assertRaises(gr.AutogenError):
                    gr.check_switches({"label": "x", "args": [arg], "allowed_switches": ag.LOD_SWITCHES})
            self.assertEqual((1, "SUCCESS"), (len(run_tool(tools["texgen"], TEXGEN_TAIL)), ev()["status"]))
            with self.assertRaisesRegex(gr.AutogenError, "LOG_ERROR: texgen: .*LODGen process error"):
                run_tool(tools["texgen"], TEXGEN_TAIL + "[02:33] LODGen process error, exit code 3\n")
            self.assertEqual("FAILED", ev()["status"])
            done = "DynDOLOD plugins generated successfully\nLODGen generated object LOD for Tamriel successfully\n"
            with self.assertRaisesRegex(gr.AutogenError, "LOG_INCOMPLETE: dyndolod: .*DLC2SolstheimWorld"):
                run_tool(tools["dyndolod"], done)
            run_tool(tools["dyndolod"], done + "LODGen generated object LOD for DLC2SolstheimWorld successfully\n")
            self.assertEqual("SUCCESS", ev()["status"])
            with self.assertRaisesRegex(gr.AutogenError, "LOG_ERROR: dyndolod: .*Occlusion.esp is not the last"):
                run_tool(tools["dyndolod"], "<Error: Occlusion.esp is not the last plugin or could not be added>\n" + done)
            with self.assertRaisesRegex(gr.AutogenError, "TOOL_EXIT_CODE: texgen: 1"):
                run_tool(tools["texgen"], TEXGEN_TAIL, proc=ExitingProc(1))
            self.assertEqual(1, ev()["exit_code"])
            run_tool(tools["texgen"], TEXGEN_TAIL, proc=ExitingProc(0))
            self.assertEqual("SUCCESS", ev()["status"])
            self.assertEqual((self.WANT, {"LOD_ORDER: DynDOLOD.esm at 4, expected 5", "LOD_ORDER: Occlusion.esp at 7, expected 10"}, [], [], ["X.esp"]),
                             (lod.place_lod_plugins(self.LIVE_LIKE, is_master), set(lod.placement_problems(self.LIVE_LIKE, is_master)),
                              lod.placement_problems(self.WANT, is_master), lod.placement_problems(self.WANT + ["Synthesis.esp"], is_master, tail=["synthesis.esp"]),
                              lod.place_lod_plugins(["X.esp"], is_master)))
            self.assertTrue(lod.placement_problems(self.WANT + ["Late.esp"], is_master))
            nms = ["Skyrim.esm", "DynDOLOD.esm", "A.esp", "DynDOLOD.esp", "Occlusion.esp", "ModOps - CHT Fill - Dyn.esp", "Late.esp", "ModOps - Conflict Patch.esp"]
            wnt = ["Skyrim.esm", "DynDOLOD.esm", "A.esp", "Late.esp", "DynDOLOD.esp", "Occlusion.esp", "ModOps - CHT Fill - Dyn.esp", "ModOps - Conflict Patch.esp"]
            self.assertEqual((wnt, []), (lod.place_lod_plugins(nms, is_master), lod.placement_problems(wnt, is_master)))
            for cs in (nms, wnt):
                pl = lod.place_lod_plugins(cs, is_master)
                self.assertTrue(pl.index("DynDOLOD.esp") < pl.index("ModOps - CHT Fill - Dyn.esp") and pl.index("Occlusion.esp") < pl.index("ModOps - Conflict Patch.esp"))
            self.assertEqual(["Skyrim.esm", "A.esp", "Inactive.esp", "DynDOLOD.esp", "Occlusion.esp", "ModOps - CHT Fill - Dyn.esp", "Synthesis.esp"],
                             lod.place_lod_plugins(["Skyrim.esm", "A.esp", "DynDOLOD.esp", "ModOps - CHT Fill - Dyn.esp", "Inactive.esp", "Synthesis.esp", "Occlusion.esp"], is_master, tail=["synthesis.esp"]))
            m_fn = lambda n: {"needs.esp": ["Occlusion.esp"], "after.esp": ["Needs.esp"]}.get(n.casefold(), [])
            p_dep = lod.place_lod_plugins(["Skyrim.esm", "Needs.esp", "DynDOLOD.esp", "Occlusion.esp", "After.esp"], is_master, masters_of=m_fn)
            self.assertEqual((["Skyrim.esm", "DynDOLOD.esp", "Occlusion.esp", "Needs.esp", "After.esp"], []), (p_dep, lod.placement_problems(p_dep, is_master, masters_of=m_fn)))
            m6 = lod.place_lod_plugins(["Skyrim.esm", "M6.esp", "DynDOLOD.esm", "DynDOLOD.esp"], is_master, masters_of=lambda n: ["DynDOLOD.esm"] if n == "M6.esp" else [])
            self.assertLess(m6.index("DynDOLOD.esm"), m6.index("M6.esp"))
            self.assertTrue("masters_of" in inspect.getsource(modops.lock_lod_order) and "masters_of" in inspect.getsource(modops._post_lod_gates) and "place_lod_plugins" in inspect.getsource(modops.write_profile))
            prof = root / "prof"
            prof.mkdir()
            (prof / "plugins.txt").write_text("\n".join(["*Skyrim.esm", "*DynDOLOD.esm", "*A.esp", "*DynDOLOD.esp", "*Occlusion.esp", "*ModOps - CHT Fill - Dyn.esp", "Inactive.esp", "*Late.esp", "*ModOps - Conflict Patch.esp"]) + "\n", encoding="utf-8")
            lod.lock_lod_order(prof, is_master, lambda p, t: Path(p).write_text(t, encoding="utf-8"))
            self.assertEqual(["*Skyrim.esm", "*DynDOLOD.esm", "*A.esp", "Inactive.esp", "*Late.esp", "*DynDOLOD.esp", "*Occlusion.esp", "*ModOps - CHT Fill - Dyn.esp", "*ModOps - Conflict Patch.esp"],
                             (prof / "plugins.txt").read_text(encoding="utf-8").splitlines())
            (prof / "plugins.txt").write_text("\n".join(["# Generated by Dragon Break Workshop", *(("" if n == "Y.esp" else "*") + n for n in self.LIVE_LIKE)]) + "\n", encoding="utf-8")
            (prof / "loadorder.txt").write_text("\n".join(self.LIVE_LIKE) + "\n", encoding="utf-8")
            written = []
            wfn = lambda p, t: written.append(Path(p).name) or Path(p).write_text(t, encoding="utf-8")
            self.assertEqual((["plugins.txt", "loadorder.txt"], ["# Generated by Dragon Break Workshop", *(("" if n == "Y.esp" else "*") + n for n in self.WANT)], self.WANT, [], 2),
                             (lod.lock_lod_order(prof, is_master, wfn), (prof / "plugins.txt").read_text(encoding="utf-8").splitlines(),
                              (prof / "loadorder.txt").read_text(encoding="utf-8").splitlines(), lod.lock_lod_order(prof, is_master, wfn), len(written)))

    def test_post_lod_report_and_go_tail(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            ctx = SimpleNamespace(profile_dir=root / "profile", mo2=root / "mo2", game=root / "game")
            ctx.profile_dir.mkdir()
            (ctx.profile_dir / "plugins.txt").write_text("".join(f"*{n}\n" for n in self.WANT if n.casefold() not in ("skyrim.esm", "update.esm")), encoding="utf-8")
            (ctx.profile_dir / "modops-lod-auto.json").write_text(json.dumps({"status": "CURRENT", "input_fingerprint": "fp"}), encoding="utf-8")
            base_refs, seen = {"status": "REPORT", "spec_count": 300000, "total": 1800000, "plugins": 13, "missing": [], "unreadable": []}, {}
            rep_fn = lambda *, now="fp", counts=None, refs=None, light=(): lod.post_lod_report(
                ctx, {"counts": counts or {"full": 9, "light": 2}, "issues": []}, implicit=["Skyrim.esm", "Update.esm", "ccBGSSSE001-Fish.esm"],
                is_master=is_master, is_light=lambda n: n in light, fingerprint_now=now,
                count_refs=lambda mo2, prof, data, implicit=(): seen.setdefault("implicit", list(implicit)) and dict(base_refs, **(refs or {})))
            res = rep_fn(light={"ccBGSSSE001-Fish.esm"})
            self.assertEqual(("PASS", ["Skyrim.esm", "Update.esm", "ccBGSSSE001-Fish.esm"], (11, 3), {"DynDOLOD.esm": 3, "DynDOLOD.esp": 7, "Occlusion.esp": 8},
                              ["REFS_OVER_LIMIT: 800000 >= 800000"], "PASS", ["PLUGIN_BUDGET: full 255/254, light 0/4096"]),
                             (res["status"], seen["implicit"], (res["plugins"]["full"], res["plugins"]["light"]), res["lod_plugins"],
                              rep_fn(refs={"spec_count": rc.FAIL_THRESHOLD})["problems"], rep_fn(refs={"spec_count": rc.FAIL_THRESHOLD - 1})["status"],
                              rep_fn(counts={"full": 252, "light": 0})["problems"]))
            self.assertIn("PLUGIN_BUDGET: full 12/254, light 4097/4096", rep_fn(counts={"full": 10, "light": 4096}, light={"ccBGSSSE001-Fish.esm"})["problems"])
            self.assertTrue(rep_fn(refs={"missing": ["Gone.esp"]})["problems"][0].startswith("REFS_UNVERIFIED"))
            drift = rep_fn(now="changed")
            self.assertTrue(drift["status"] == "FAIL" and any(p.startswith("ORDER_DRIFT") for p in drift["problems"]))
            (ctx.profile_dir / "modops-lod-auto.json").write_text(json.dumps({"status": "FAILED"}))
            self.assertTrue(any(p.startswith("ORDER_UNVERIFIED") for p in rep_fn()["problems"]))
            (ctx.profile_dir / "plugins.txt").write_text("*A.esp\n", encoding="utf-8")
            self.assertEqual(["Skyrim.esm", "A.esp"], rc.count_refs(ctx.mo2, ctx.profile_dir, None, implicit=["Skyrim.esm", "a.esp"])["missing"])
            self.assertEqual(("GRASS_FAILED", "GRASS_NOT_READY", "GRASS_SKIPPED", None),
                             (modops.lod_grass_failure(None, {"status": "ALREADY_TRIED", "previous": "FAILED"}),
                              modops.lod_grass_failure(None, {"status": "ALREADY_TRIED", "previous": "DONE"}),
                              modops.lod_grass_failure(None, {"status": "SKIPPED", "error": "x"}),
                              modops.lod_grass_failure(None, {"status": "SKIPPED", "reason": "SKIPPED"})))
            hooks, c0, calls = _t35.make_hooks(_t35.FakeClock()), SimpleNamespace(profile_dir=root / "gprof"), []
            c0.profile_dir.mkdir()
            self.assertEqual("GRASS_SKIPPED", modops.lod_grass_failure(None, ag.grass_after_verify(
                c0, {"grass_precache": True}, hooks, grass_precache=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")), fingerprint="")))
            (c0.profile_dir / "modops-grass-auto.json").write_text(json.dumps({"status": "DONE", "fingerprint": "fp"}))
            r_ok = ag.grass_after_verify(c0, {"grass_precache": True}, hooks,
                                         grass_precache=lambda c, execute=False, timeout_seconds=None: calls.append(execute) or {"status": "PASS" if execute else "NEEDS_CONSUMER_CONFIG"}, fingerprint="fp")
            self.assertEqual(("DONE", "NEEDS_CONSUMER_CONFIG", [False, True], None), (r_ok["status"], r_ok["retry_of_done"], calls, modops.lod_grass_failure(None, r_ok)))
            failing = lambda c, execute=False, timeout_seconds=None: (_ for _ in ()).throw(OSError("no cache")) if execute else {"status": "NEEDS_PRECACHE"}
            (c0.profile_dir / "modops-grass-auto.json").write_text(json.dumps({"status": "DONE", "fingerprint": "fp"}))
            failed = ag.grass_after_verify(c0, {"grass_precache": True}, hooks, grass_precache=failing, fingerprint="fp")
            self.assertEqual((("FAILED", "GRASS_FAILED"), {"status": "ALREADY_TRIED", "previous": "FAILED"}),
                             ((failed["status"], modops.lod_grass_failure(None, failed)), ag.grass_after_verify(c0, {"grass_precache": True}, hooks, grass_precache=failing, fingerprint="fp")))
        mk_c = lambda: SimpleNamespace(_go_report={"mode": "VERIFY", "result": "VERIFY_PASS"})
        c1, c2, gcalls = mk_c(), mk_c(), []
        self.assertEqual((1, "GRASS_FAILED"), (modops.finish_after_lod(c1, None, [], 0, {"status": "CURRENT"}, {"status": "ALREADY_TRIED", "previous": "FAILED"}, None), c1._go_report["post_verify_failure"]))
        with mock.patch.object(modops, "_post_lod_gates", lambda c, f: gcalls.append("gates") or (_ for _ in ()).throw(modops.ModopsError("post-LOD gate FAIL: REFS_OVER_LIMIT"))):
            self.assertEqual(1, modops.finish_after_lod(c2, None, [], 0, {"status": "CURRENT"}, None, None))
        with mock.patch.object(modops, "_post_lod_gates", lambda c, f: gcalls.append("ok")):
            self.assertEqual((0, 0), (modops.finish_after_lod(mk_c(), None, [], 0, {"status": "CURRENT"}, None, None), modops.finish_after_lod(mk_c(), None, [], 0, {"status": "DISABLED"}, None, None)))
        self.assertEqual((["gates", "ok"], "POST_LOD_GATE", "POST_VERIFY_FAILED"), (gcalls, c2._go_report["post_verify_failure"], c2._go_report["result"]))

def _plugin(masters=(), master_flag=False):
    body = b"HEDR" + struct.pack("<HfII", 12, 1.71, 0, 0x800) + b"".join(b"MAST" + struct.pack("<H", len(m) + 1) + m.encode("ascii") + b"\0DATA" + struct.pack("<H", 8) + bytes(8) for m in masters)
    return struct.pack("<4sIIIIHH", b"TES4", len(body), 1 if master_flag else 0, 0, 0, 44, 0) + body

class LootThenLockGo(FakeMO2, unittest.TestCase):
    PLUGINS = {"Base.esm": _plugin(master_flag=True), "DynDOLOD.esm": _plugin(master_flag=True), "Plain.esp": _plugin(),
               "DynDOLOD.esp": _plugin(["DynDOLOD.esm"]), "Occlusion.esp": _plugin(["DynDOLOD.esm"]),
               "ModOps - CHT Fill - Dyn.esp": _plugin(["Base.esm", "DynDOLOD.esp"]), "Late.esp": _plugin(), "ModOps - Conflict Patch.esp": _plugin(["Base.esm", "Occlusion.esp"])}
    LOOT_ORDER = ["Base.esm", "DynDOLOD.esm", "Plain.esp", "DynDOLOD.esp", "Occlusion.esp", "ModOps - CHT Fill - Dyn.esp", "Late.esp", "ModOps - Conflict Patch.esp"]
    WANT = ["Base.esm", "DynDOLOD.esm", "Plain.esp", "Late.esp", "DynDOLOD.esp", "Occlusion.esp", "ModOps - CHT Fill - Dyn.esp", "ModOps - Conflict Patch.esp"]
    def write_order(self, names):
        (self.ctx.profile_dir / "plugins.txt").write_text("".join(f"*{n}\n" for n in names), encoding="utf-8")
        (self.ctx.profile_dir / "loadorder.txt").write_text("".join(f"{n}\n" for n in names), encoding="utf-8")
    def order(self):
        return [r.lstrip("*") for r in (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8-sig").splitlines() if r.strip() and not r.startswith("#")]
    def test_loot_order_is_locked_before_validator_and_at_all_call_sites(self):
        self.ctx.profile_dir.mkdir(parents=True)
        mods = []
        for name, data in self.PLUGINS.items():
            (self.mo2 / "mods" / ("Mod " + name)).mkdir()
            (self.mo2 / "mods" / ("Mod " + name) / name).write_bytes(data)
            mods.append("+Mod " + name)
        (self.ctx.profile_dir / "modlist.txt").write_text("\n".join(reversed(mods)) + "\n", encoding="utf-8")
        self.write_order(self.WANT)
        modops.write_json(self.ctx.catalogue, {"schema": "modops.modlist-catalog.v1", "entries": []})
        self.args.soak_minutes, self.args.qa_save = 1, None
        seen, validated, real_lock, real_val = {}, [], modops.lock_lod_order, modops.require_valid_load_order
        with contextlib.ExitStack() as stack:
            for p in (mock.patch.object(modops, "run_mo2_generator", side_effect=AssertionError("gen")), mock.patch.object(modops, "download_verified", side_effect=AssertionError("dl")),
                      mock.patch.object(modops, "build_identity", return_value="fixture"), mock.patch.object(modops.Context, "validate_live"),
                      mock.patch.object(modops, "require_owned_profile"), mock.patch.object(modops, "require_job_breakaway"),
                      mock.patch.object(modops, "repair_mod_acls"), mock.patch.object(modops, "ensure_7zip", return_value=self.base / "7za.exe"),
                      mock.patch.object(modops, "ensure_skse"), mock.patch.object(modops, "ensure_engine_part2"),
                      mock.patch.object(modops, "check_skse_sources", return_value=[]), mock.patch.object(modops, "acquire", return_value={}),
                      mock.patch.object(modops, "run_conflicts", side_effect=lambda ctx, entries, **kw: (entries, {})),
                      mock.patch.object(modops, "generate", return_value=False), mock.patch.object(modops, "localize"),
                      mock.patch.object(modops, "go_cht_fill", return_value={}), mock.patch.object(modops, "go_conflict_patch"),
                      mock.patch.object(modops, "run_xedit_checks", return_value={"status": "NO_TARGETS", "targets": [], "disabled": []}),
                      mock.patch.object(modops, "repair_active_masters", return_value=[]), mock.patch.object(modops, "run_one_game_stage", return_value=0),
                      mock.patch.object(modops, "prune"), mock.patch.object(modops_mcm, "apply", return_value={"blockers": []}),
                      mock.patch.object(modops_compat, "compat", return_value={}), mock.patch.object(modops_compat, "summary", return_value="compat"),
                      mock.patch.object(stability, "hardware_report", return_value={}), mock.patch.object(stability, "disk_preflight", return_value={"warnings": []}),
                      mock.patch.object(stability, "capacity", return_value={"over_capacity": False}), mock.patch.object(stability, "tune", return_value={}),
                      mock.patch.object(stability, "skse_scan", return_value={}), mock.patch.object(stability, "grass_precache", return_value={"status": "SKIPPED"}),
                      mock.patch.object(stability, "baseline_status", return_value={"ready": True, "blockers": [], "unverified": []}),
                      mock.patch.object(stability, "soak", return_value={"status": "PASS"}),
                      mock.patch.object(modops, "go_loot", side_effect=lambda ctx, s: self.write_order(self.LOOT_ORDER) or {"status": "PASS"}),
                      mock.patch.object(modops, "lock_lod_order", side_effect=lambda ctx: (seen.setdefault("before", self.order()), res := real_lock(ctx), seen.setdefault("after", self.order()), res)[1]),
                      mock.patch.object(modops, "require_valid_load_order", side_effect=lambda ctx: validated.append(self.order()) or real_val(ctx))):
                stack.enter_context(p)
            self.assertEqual(0, modops.run_go(self.args))
        self.assertEqual((self.LOOT_ORDER, self.WANT, self.WANT), (seen["before"], seen["after"], self.order()))
        self.assertTrue(validated and all(o.index("DynDOLOD.esp") < o.index("ModOps - CHT Fill - Dyn.esp") and o.index("Occlusion.esp") < o.index("ModOps - Conflict Patch.esp") for o in validated))
        text = Path(modops.__file__).read_text(encoding="utf-8")
        for call in ("loot=go_loot(ctx,loot_sort)", "result=loot_sort(ctx,provision=not args.no_provision)"):
            at = 0
            while (at := text.find(call, at)) >= 0:
                self.assertTrue(text[at + len(call):].lstrip().splitlines()[0].startswith("lock_lod_order(ctx)"))
                at += len(call)
        # three after LOOT, one after post-LOD enables fresh LOD outputs in place
        self.assertEqual((4, 1), (text.count("lock_lod_order(ctx)") - text.count("def lock_lod_order(ctx)"), text.count("enable_lod_outputs(ctx, ctx._lod_pending_rows, entries)\n        lock_lod_order(ctx)")))
