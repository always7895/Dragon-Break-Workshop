"""W20 X2: config/tool-rules.json starts a tool exactly when an input it reads changed."""
import contextlib, io, json, os, random, struct, subprocess, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeLod, FakeMO2, fake_xedit, put  # noqa: E402
import modops, modops_autogen as ag, modops_fastpath as fp, modops_gui_run as gr, modops_rules as rules, modops_stability as st  # noqa: E402

GAME = {"final_scan", "new_game"}  # every script and menu
RECORD = GAME | {"loot", "conflict_patch", "cht_fill"}  # every plugin record
GROUPS = {  # record group -> the generators that read it (A17 impact matrix)
    "WRLD": {"dyndolod", "grass", "xlodgen"}, "STAT": {"pgpatcher", "texgen", "dyndolod", "grass"}, "GRAS": {"pgpatcher", "texgen", "dyndolod", "grass"}, "LTEX": {"dyndolod", "grass", "xlodgen"},
    "WEAP": {"pgpatcher"}, "PERK": set(), "SPEL": set(), "QUST": set(), "NPC_": {"easynpc", "face_forward"}, "MATO": {"dyndolod", "pgpatcher"}, "CLFM": {"easynpc"}}
FACE = "meshes/actors/character/facegendata/facegeom/n.esp/0{}.nif"
FILES = {  # path -> what must start when the winning file changes; everything else must stay
    "textures/armor/{}.dds": {"pgpatcher"}, "textures/landscape/{}.dds": {"pgpatcher", "texgen", "xlodgen"}, "meshes/armor/{}.nif": {"pgpatcher"}, "meshes/architecture/{}.nif": {"pgpatcher", "grass"},
    "scripts/{}.pex": GAME | {"cht_fill"}, "skse/plugins/{}.dll": {"new_game", "loot"}, "meshes/actors/character/animations/{}/b.hkx": {"pandora", "new_game"},
    "meshes/actors/character/animations/openanimationreplacer/{}/b.hkx": set(), "calientetools/bodyslide/slidersets/{}.osp": {"bodyslide"}, FACE: {"easynpc", "pgpatcher", "face_forward"},
    "interface/{}.swf": GAME, "interface/translations/{}_chinese.txt": {"final_scan", "cht_fill"}, "mcm/settings/{}.ini": set(), "meshes/lod/{}_lod_0.nif": {"pgpatcher", "dyndolod", "grass"},
    "seasons/{}_win.ini": {"grass", "dyndolod"}, "sound/fx/{}.wav": set(), "nemesis_engine/mod/{}/info.ini": {"pandora", "new_game"}}
OWN = {"textures/armor/{}.dds": "PGPatcher Output", "meshes/armor/{}.nif": "PGPatcher Output", "textures/landscape/{}.dds": "TexGen Output - E114"}
TOOLS = [t for t in rules.RULES if t != "cht_priority"]

def plugin(groups, flags=0, masters=()):
    head = b"HEDR" + struct.pack("<HfII", 12, 1.71, 0, 0x800) + b"".join(b"MAST" + struct.pack("<H", len(m) + 1) + m.encode() + b"\0DATA\x08\0" + bytes(8) for m in masters)
    return struct.pack("<4sIIIIHH", b"TES4", len(head), flags, 0, 0, 44, 0) + head + b"".join(struct.pack("<4sI4sIII", b"GRUP", 24 + len(d), g.encode(), 0, 0, 0) + d for g, d in groups.items())

def bsa(folder, name):
    folder, name = folder.encode() + b"\0", name.encode() + b"\0"
    head = struct.pack("<4s8I", b"BSA\0", 105, 36, 3, 1, 1, len(folder), len(name), 0) + struct.pack("<QIIQ", 0, 1, 0, 0)
    return head + bytes([len(folder)]) + folder + struct.pack("<QII", 0, 0, 0) + name

class Table(unittest.TestCase):
    last = None
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.rng, self.clock = random.Random(20), 1_000_000_000
        self.ctx = SimpleNamespace(mo2=self.root / "mo2", game=self.root / "game", profile_dir=self.root / "mo2/profiles/P", profile="P", catalogue=self.root / "c.json", dry=False)
        for d in (self.ctx.game / "Data", self.ctx.profile_dir, self.ctx.mo2 / "overwrite"): d.mkdir(parents=True)
        put(self.ctx.catalogue, json.dumps({"scale": {"grass_precache": False}}))
        self.enterContext(mock.patch.object(rules, "ROOT", put(self.root / "repo/config/none").parents[1])), self.enterContext(contextlib.redirect_stdout(io.StringIO()))
    def write(self, mod, rel, data):
        path = put((self.ctx.mo2 / "mods" / mod if mod else self.ctx.mo2 / "overwrite") / rel, data)
        self.clock += 1_000_000_000
        os.utime(path, ns=(self.clock, self.clock))
        return path
    def profile(self, mods, plugins):
        put(self.ctx.profile_dir / "modlist.txt", "".join(f"+{m}\n" for m in mods)), put(self.ctx.profile_dir / "plugins.txt", "".join(f"*{p}\n" for p in plugins))
    def prints(self):
        trees = rules.scan(self.ctx)
        return {t: rules.digest(rules.inputs(self.ctx, t, trees)) for t in TOOLS}
    def expect(self, want, act, label):
        before, _ = self.last or self.prints(), act()
        self.last = after = self.prints()
        self.assertEqual({*want}, {t for t in TOOLS if before[t] != after[t]}, label)
    def test_random_edits_start_exactly_the_tools_of_the_impact_matrix(self):
        rng = self.rng
        mods = ["PGPatcher Output", "TexGen Output - E114", "Top", "Mid", "Low"]  # highest first
        groups = {f"p{i}.esp": {g: rng.randbytes(8) for g in rng.sample(sorted(GROUPS), 4)} for i in range(4)}
        for name, g in groups.items(): self.write("Low", name, plugin(g))
        for rel in FILES: self.write("Low", rel.format("base"), b"low"), self.write("Mid", rel.format("base"), b"mid")
        self.profile(mods, groups)
        self.expect((), lambda: None, "nothing")
        for rel, want in FILES.items():
            hit = lambda *a: want | {"install"}  # noqa: B023,E731
            self.expect(hit(), lambda: self.write("Top", rel.format("new"), b"x"), ("add", rel))
            self.expect(hit(), lambda: self.write("Mid", rel.format("base"), b"mix"), ("edit", rel))
            self.expect((), lambda: self.write("Low", rel.format("base"), b"lox"), ("edit below the winner", rel))
            self.expect(hit(), lambda: (self.ctx.mo2 / "mods/Mid" / rel.format("base")).unlink(), ("the file below now wins", rel))
            if rel in OWN:
                self.expect({"install"} | (want - {"pgpatcher"} if OWN[rel][0] == "P" else set()), lambda: self.write(OWN[rel], rel.format("base"), b"made"), ("own output", rel))
                self.expect({"pgpatcher"} if OWN[rel][0] == "P" else {"pgpatcher", "texgen", "xlodgen"}, lambda: self.write("Low", rel.format("base"), b"source"), ("source under the tool's own output", rel))
        for trial in range(24):
            name, group = rng.choice([(n, g) for n, gs in groups.items() for g in gs])
            groups[name][group] = rng.randbytes(8)
            self.expect(GROUPS[group] | RECORD | {"install"}, lambda: self.write("Low", name, plugin(groups[name])), (trial, name, group))
        for owner in sorted({o.replace("*", "") for t in TOOLS for o in rules.RULES[t].get("ignore", ())}):  # what a tool must not see never starts it
            blind = {t for t in TOOLS if rules._owned(owner, rules.RULES[t].get("ignore", ()))}
            self.profile([owner, *mods], [*groups, "z.esp"])
            self.last = None
            self.expect({*TOOLS} - blind - {"pandora", "bodyslide"}, lambda: self.write(owner, "z.esp", plugin({g: rng.randbytes(8) for g in (*GROUPS, "TXST")})), owner)  # noqa: B023
        self.profile(mods, groups)
        self.last, order = None, [*groups]
        order[0], order[1] = order[1], order[0]
        self.expect(RECORD | {"install"}, lambda: self.profile(mods, order), "plugin order of strangers")  # five face mods changed places on 2026-12-24 and an hour of terrain LOD would have been made again
        for n in order[:2]: self.write("Low", n, plugin({"STAT": struct.pack("<4sIIIIHH", b"STAT", 8, 0, 0x900, 0, 44, 0) + rng.randbytes(8)}, masters=("base.esm",)))
        self.last = None
        self.expect(GROUPS["STAT"] | RECORD | {"install"}, lambda: self.profile(mods, [*groups]), "plugin order where both change one record")
        self.expect({"grass", "pgpatcher", "install"}, lambda: self.write("Top", "Top.bsa", bsa("meshes\\clutter", "a.nif")), "archive with a mesh")
        self.expect({"install"}, lambda: self.write("Top", "Top2.bsa", bsa("sound\\fx", "a.wav")), "archive with sound only")
        self.expect((), lambda: (self.write("Mid", "skse/plugins/a.log", b"x"), self.write("", "shadercache/a.bin", b"x"), self.write("", "storageutildata/a.json", b"x"), self.write("Grass Cache", "grass/a.cgid", b"x")), "runtime files")
        self.last = None
        def rewrite():  # a generator run or a reinstall: every file again, same bytes, new times
            for path in [*(self.ctx.mo2 / "mods").rglob("*")]:
                if path.is_file(): self.write("", path, path.read_bytes())
        self.expect({"install"}, rewrite, "same bytes, new times")  # the fast path goes by time and only asks the tools again
        self.last, ini = None, self.write("Mid", "skse/plugins/r.ini", b"[a]\nb=1\n")
        self.expect((), lambda: self.write("Mid", "skse/plugins/r.ini", ini.read_bytes()), "the game rewrote an INI unchanged")
        self.expect(RECORD | {"install"} | {t for t in TOOLS if rules.RULES[t].get("types")}, lambda: self.write("Low", "p2.esp", b"not a plugin"), "an unreadable plugin counts whole")
    def test_decisions_name_the_change_and_old_receipts_only_start(self):
        self.ctx._go_report = {}
        self.write("A", "meshes/a.nif", b"1"), self.profile(["A"], [])
        good, why = rules.decide(self.ctx, "pgpatcher", None)
        self.assertEqual("no receipt", why)
        self.assertEqual((good, ""), rules.decide(self.ctx, "pgpatcher", good))
        self.assertEqual("output files changed", rules.decide(self.ctx, "pgpatcher", good, "output files changed")[1])
        for old in ("0" * 64, {"mods": []}, 7, ["x"]): self.assertIn("another rule set", rules.decide(self.ctx, "pgpatcher", json.dumps(old))[1])
        self.write("A", "meshes/b.nif", b"1")
        fresh, why = rules.decide(self.ctx, "pgpatcher", good)
        self.assertEqual((True, "1 input(s) changed, first: meshes/b.nif"), (fresh != good, why))
        self.assertEqual("1 input(s) changed, first: fact exe", rules.decide(self.ctx, "pgpatcher", fresh, exe="new")[1])
        self.assertIn({"decision": "RAN", "reason": why}, self.ctx._go_report["tools"]["PGPatcher"])
        with mock.patch.object(rules.os, "scandir", side_effect=PermissionError("locked")): self.assertEqual((None, True), ((r := rules.decide(self.ctx, "pgpatcher", fresh))[0], r[1].startswith("inputs unreadable")))
    def test_content_is_read_once_and_a_same_size_edit_still_counts(self):
        self.write("A", "textures/a.dds", b"1"), self.profile(["A"], [])
        first, calls, real = rules.decide(self.ctx, "pgpatcher", None)[0], [], rules.hash_file
        rules._SUMS.clear()  # a new process
        with mock.patch.object(rules, "hash_file", lambda path: calls.append(path) or real(path)):
            self.assertEqual((first, []), (rules.decide(self.ctx, "pgpatcher", first)[0], calls))
            self.write("A", "textures/a.dds", b"2")
            self.assertEqual("1 input(s) changed, first: textures/a.dds", rules.decide(self.ctx, "pgpatcher", first)[1])
    def test_pending_lists_only_enabled_tools_whose_inputs_moved(self):
        self.write("A", "meshes/a.nif", b"1"), self.profile(["PGPatcher Output", "A"], [])
        first, _ = rules.decide(self.ctx, "pgpatcher", None, exe="e")
        scan, _ = rules.decide(self.ctx, "final_scan", None, lang="zh")
        self.write("PGPatcher Output", ".modops-generate.json", json.dumps({"input_fingerprint": first})), put(self.ctx.profile_dir / "modops-finalscan.json", json.dumps({"ok": True, "input_fingerprint": scan}))
        self.assertEqual({t: "no receipt" for t in ("loot", "conflict_patch", "cht_fill", "face_forward")}, rules.pending(self.ctx))
        rules.mark(self.ctx)
        self.assertEqual({}, rules.pending(self.ctx))
        self.write("A", "scripts/a.pex", b"1")
        self.assertEqual(dict.fromkeys(("cht_fill", "final_scan"), "1 input(s) changed, first: scripts/a.pex"), rules.pending(self.ctx))
        rules.mark(self.ctx)
        put(self.ctx.profile_dir / "modops-finalscan.json", json.dumps({"ok": False, "input_fingerprint": scan}))
        self.assertEqual({"final_scan": "no receipt"}, rules.pending(self.ctx))
        self.ctx.catalogue.unlink()
        with self.assertRaises(OSError): rules.pending(self.ctx)
    def test_a_cache_depends_only_on_the_code_that_computes_it(self):
        rules.ROOT = modops.ROOT
        for tool, own in (("final_scan", "modops_finalscan"), ("new_game", "modops_newgame"), ("cht_priority", "modops_sort")):
            files = rules.code_files(rules.RULES[tool]["code"])
            self.assertTrue(f"~tools/{own}.py" in files and "~tools/modops_shared.py" in files, tool)
            self.assertFalse({f"~tools/{m}.py" for m in ("modops_combat_qa", "modops_owner_click", "modops")} & {*files}, tool)
    def test_fast_path_sees_every_edit_inside_a_mod(self):  # A17 F1, A19 #6
        self.write("A", "meshes/a.nif", b"1"), self.write("A", "A.esp", plugin({"WEAP": b"1"})), self.write("PGPatcher Output", "meshes/p.nif", b"1")
        self.profile(["PGPatcher Output", "A"], ["A.esp"])
        rows, never = [{"name": "A"}, {"name": "PGPatcher Output"}], lambda *_: False
        edits = (lambda: self.write("A", "A.esp", plugin({"WEAP": b"2"})), lambda: self.write("A", "meshes/a.nif", b"2"), lambda: self.write("A", "textures/t.dds", b"2"),
                 (self.ctx.mo2 / "mods/PGPatcher Output/meshes/p.nif").unlink, lambda: self.write("", "Scripts/x.pex", b"2"), lambda: put(self.ctx.game / "SkyrimSE.exe", b"x"))
        with mock.patch("modops_done._grass_cache_status", return_value="ALREADY_DONE"), mock.patch("modops_overwrite.pending", return_value=[]):
            for i, edit in enumerate(edits):
                fp.seal(self.ctx, rows)
                self.assertTrue(fp.current(self.ctx, rows, requires_install=never), i)
                edit()
                self.assertFalse(fp.current(self.ctx, rows, requires_install=never), i)
    def test_old_terrain_lod_is_named(self):  # A09 F5
        lod = self.write("xLODGen Terrain Output - E113", "textures/terrain/t.dds", b"1")
        ground = self.write("A", "textures/landscape/grass01.dds", b"1")
        self.profile(["xLODGen Terrain Output - E113", "A"], [])
        self.assertIn("older than 1 of 1 winning landscape textures, first: textures/landscape/grass01.dds", rules.terrain_lod_stale(self.ctx))
        now = ground.stat().st_ctime_ns + 10**9
        os.utime(lod, ns=(now, now))
        self.assertEqual("", rules.terrain_lod_stale(self.ctx))
    def test_a_plugin_that_only_loads_an_archive_counts_and_download_statistics_do_not(self):
        for name in ("a.esp", "b.esp"): self.write("Low", name, plugin({})), self.write("Low", name[0] + ".bsa", b"no archive")  # unreadable = always counted
        ini = put(self.ctx.mo2 / "ModOrganizer.ini", "[General]\ngame=1\n[Servers]\n1\\lastSeen=1\n[Settings]\nx=1\n")
        self.profile(["Low"], ["a.esp"]); one = self.prints()
        self.profile(["Low"], ["a.esp", "b.esp"]); two = self.prints()
        self.profile(["Low"], ["b.esp", "a.esp"]); three = self.prints()
        for tool in ("pgpatcher", "grass"): self.assertEqual(3, len({one[tool], two[tool], three[tool]}), tool)
        ini.write_text(ini.read_text().replace("lastSeen=1", "lastSeen=2")); self.assertEqual(three["new_game"], self.prints()["new_game"])
        ini.write_text(ini.read_text().replace("x=1", "x=2")); self.assertNotEqual(three["new_game"], self.prints()["new_game"])
    def test_a_failure_on_the_same_inputs_is_known_and_a_failed_step_is_never_recorded(self):
        put(self.ctx.catalogue, json.dumps({"lod_generation": {"automation": {"enabled": True}}})); self.profile([], [])
        state = self.ctx.profile_dir / "modops-lod-auto.json"
        self.assertIn("xlodgen", rules.pending(self.ctx))
        for tried, open_ in ((rules.digest(rules.inputs(self.ctx, "xlodgen")), False), (rules.decide(self.ctx, "xlodgen", "", options={"worlds": 5})[0], False), ("older inputs", True)):  # autogen_lod adds its options as a fact
            put(state, json.dumps({"tools": {"xlodgen": {"status": "KEPT", "tried": tried}}}))
            self.assertEqual(open_, "xlodgen" in rules.pending(self.ctx))
        self.ctx._tools_failed = {"face_forward"}; rules.mark(self.ctx)
        self.assertNotIn("face_forward", json.loads((self.ctx.profile_dir / rules.MARKS).read_text())); self.assertIn("face_forward", rules.pending(self.ctx))

class Generators(FakeLod, unittest.TestCase):
    def lod(self, hooks): return ag.autogen_lod(self.ctx, {"automation": {"enabled": True, "idle_wait_seconds": 0, "worldspaces": ["Tamriel", "DLC2SolstheimWorld"]}}, hooks, snapshot=lambda *a, **k: self.base / "snap", restore=self.restores.append, free_ram_gb=64)
    def test_a_ground_texture_reruns_texgen_and_dyndolod_only_when_texgen_output_moved(self):
        self.tools_installed(), put(self.profile / "modlist.txt", "+Ground\n+Lux\n+TexGen Output\n+DynDOLOD Output\n")
        started = lambda: (h := self.hooks_for_success(), self.assertEqual("CURRENT", self.lod(h)["status"]), [t for t in h.started if t != "xLODGenx64.exe"])[2]
        self.assertEqual((["TexGen.exe", "DynDOLOD.exe"], []), (started(), started()))
        put(self.mo2 / "mods/Ground/textures/landscape/a.dds", b"1")
        self.assertEqual((["TexGen.exe"], []), (started(), started()))
        next(p for p in (self.mo2 / "mods/DynDOLOD Output").rglob("*") if p.is_file() and not p.name.startswith(".modops")).write_bytes(b"damaged")
        self.assertEqual((["DynDOLOD.exe"], []), (started(), started()))
    def test_only_a_verdict_on_the_inputs_blocks_a_grass_retry(self):  # A21 #4
        busy = [gr.AutogenError("GPU_BUSY: grass: 1 running"), gr.AutogenError("owner input during the idle wait"), modops.DesktopLeaseError("DESKTOP_LEASE_LOST"), ValueError("close MO2 and Skyrim before offline grass generation"), PermissionError(13, "being used by another process"),
                OSError("[WinError 32] locked"), modops.urllib.error.URLError("getaddrinfo failed"), TimeoutError("timed out"), ValueError("grass inputs changed during generation; old cache retained"), ValueError("MO2 run failed 1: x"), RuntimeError("anything unknown")]
        verdicts = [ValueError("FasterNGIO exited 3: bad record"), ValueError("grass run skipped or failed files/worlds"), ValueError("incomplete grass cell/season coverage: Tamriel"), subprocess.TimeoutExpired("fng", 10)]
        for i, (exc, blocked) in enumerate([(e, False) for e in busy] + [(e, True) for e in verdicts]):
            for where in ("guard", "run") if not blocked else ("run",):
                def grass(_ctx, execute=False, **_k):
                    if execute and where == "run" and self.fail: raise exc  # noqa: B023
                    return {"status": "PASS" if execute else "NEEDS_PRECACHE"}
                run = lambda: ag.grass_after_verify(self.ctx, {"grass_precache": True}, None, grass_precache=grass, fingerprint=f"{i}{where}")["status"]  # noqa: B023,E731
                self.fail = True
                with mock.patch.object(ag, "guard", side_effect=exc if where == "guard" else None): first = run()
                self.fail = False
                with mock.patch.object(ag, "guard"): self.assertEqual(("FAILED", "ALREADY_TRIED") if blocked else ("FAILED", "DONE"), (first, run()), (exc, where))
    fail = False

class Settings(FakeMO2, unittest.TestCase):
    def test_frame_generation_c1_and_grass_distance_follow_the_facts(self):  # A11 #3 #6
        plugins = self.mo2 / "mods/CS/SKSE/Plugins"
        for n in ("EngineFixes.toml", "SSEDisplayTweaks.ini", "TheosRenderPipeline.ini", "CommunityShaders.dll", "TheosRenderPipeline.dll"): put(plugins / n, "[Main]\nx=1\n")
        put(self.ctx.profile_dir / "modlist.txt", "+CS\n"), put(self.ctx.profile_dir / "plugins.txt", "")
        hw = {"width": 3840, "height": 2160, "refresh_hz": 240, "vrr": None, "gpu": "NVIDIA GeForce RTX 5090"}
        tune = lambda mode: st.tune(self.ctx, dry_run=True, hardware=hw, preset={"cs": {"Upscaling": {"frameGenerationMode": mode}}})
        for mode, want in ((0, "false"), (1, "true")):
            got = {(r["section"], r["key"]): r["new"] for f in tune(mode)["files"] for r in f["settings"]}
            self.assertEqual((bool(mode), want), (tune(mode)["frame_generation"], got[("FrameGeneration", "Enabled")]))
            self.assertFalse({k for _, k in got} & {"iShadowMapResolutionPrimary", "iMaxAnisotropy", "bUseCombinedObjects", "fInteriorShadowDistance", "EnabledCreator"})
        ultra = next(p for p in json.loads((modops.ROOT / "config/c1-presets.json").read_text(encoding="utf-8"))["presets"] if p["name"] == "ultra")
        c1 = put(self.ctx.profile_dir / "modops-c1.json", json.dumps({"status": "PASS", "winner": {"preset": ultra}}))
        os.utime(c1, (c1.stat().st_mtime + 60,) * 2)
        self.assertEqual("", st.c1_stale(self.ctx))
        os.utime(c1, (1, 1))
        self.assertIn("was installed after the measurement", st.c1_stale(self.ctx))
        put(c1, json.dumps({"status": "PASS", "winner": {"preset": {**ultra, "ini": {}}}}))
        self.assertIn("preset ultra changed", st.c1_stale(self.ctx))
        fade = lambda: (st.grass_apply_policy(self.ctx, {"status": "SKIPPED"}), st._grass_ini_values((self.ctx.profile_dir / "SkyrimPrefs.ini").read_text())[("grass", "fgrassstartfadedistance")])[1]
        self.assertEqual("7000", fade())
        put(self.mo2 / "mods/CS/Grass/tamrielx0y0.cgid", b"\0\0\0\0")
        self.assertEqual(st.GRASS_FADE, fade())

if __name__ == "__main__": unittest.main()
