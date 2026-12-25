"""W20 LOD: real xLODGen terrain LOD: its options file, its window, its result and when it runs again."""
import contextlib, ctypes, json, re, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeClock, FakeLod, FakeProc, make_hooks, modops, put  # noqa: E402
import modops_autogen as ag, modops_gui_run as gr, modops_toolpins as pins  # noqa: E402
from modops_tool_engine import load_tool_registry, manifest  # noqa: E402
LEVELS, KINDS = (4, 8, 16, 32), (("meshes", ".btr"), ("textures", ".dds"), ("textures", "_n.dds"))
def noise(rgb, spread): return b"".join(bytes(min(255, c + (i % 2) * spread) for c in rgb) + b"\xff" for i in range(256))
class Options(unittest.TestCase):
    def test_options_file_and_pins(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = put(Path(tmp) / "s", "[Options]\nSimpleRecords=1\n\n[SSE LOD Options]\nTerrainGammaLOD4=9\n\n[Init]\nFirstStart=1\n")
            for _ in range(2): ag.write_terrain_options(path)
            text, row = path.read_text(encoding="utf-8"), load_tool_registry()["xlodgen"]
            with self.assertRaisesRegex(pins.ToolPinError, "not a pinned build"): pins.require("xlodgen", put(Path(tmp) / row["exe"], b"other build"))
        self.assertTrue(text.count("[SSE LOD Options]") == 1 and all(s in text for s in ("SimpleRecords=1", "FirstStart=1", "First64Start = 0")))
        rows = dict(re.findall(r"(?m)^(\w+) ?= ?(.*)$", text.split("[SSE LOD Options]")[1].split("\n[")[0]))
        levelled = {re.sub(r"\d+$", "", k) for k in rows if re.search(r"LOD\d+$", k)}
        self.assertEqual([], [f"{k}{n}" for k in levelled for n in LEVELS if f"{k}{n}" not in rows])
        self.assertTrue((row["exe"], row["source"]["tag"]) == (manifest("xlodgen")["defaults"]["exe"], "v" + pins.TOOL_PINS["xlodgen"]["version"]) and all(b["why"] for b in manifest("xlodgen")["options"]))
class Window(unittest.TestCase):
    def pick(self, names, worlds):
        ticks, sent, sel, exe = {0}, [], [0], Path("X:/Tools/xLODGenx64.exe").resolve()
        kids = {10: ("TCheckListBox", ""), 11: ("TButton", "Cancel"), 12: ("TButton", "Generate")}
        class User:
            FindWindowW = IsWindowVisible = IsWindowEnabled = GetWindowThreadProcessId = lambda self, *_: 1
            def EnumChildWindows(self, _, add, __): return all(add(h, 0) for h in kids)
            def GetClassNameW(self, h, buf, _): buf.value = kids[h][0]
            def SendMessageW(self, h, msg, w, l):
                if msg == 0x18B: return len(names)
                if msg in (0x189, 0xD): l.value = names[w] if msg == 0x189 else kids[h][1]
                if msg == 0x186: sel[0] = w
                if msg == 0x102: ticks.symmetric_difference_update({sel[0]})
            def PostMessageW(self, h, msg, *_): sent.append((h, msg))
        with mock.patch.object(gr, "wapi", lambda dll, name, *_: getattr(dll, name)): gr.pick_worldspaces(exe, worlds, 0, u=User(), image=lambda _: exe)
        return sorted(ticks), sent
    def test_every_worldspace_is_ticked_and_generate_pressed_once(self):
        names = ['Tamriel "Skyrim" [WRLD:0000003C]', 'AnkarithWorld [WRLD:FE000800]', 'DLC2SolstheimWorld "Solstheim" [WRLD:02000800]']
        for n in (1, 2, 3): self.assertEqual((list(range(n)), [(12, 0xF5)]), self.pick(names[:n], ["Tamriel"]))
        with self.assertRaisesRegex(gr.AutogenError, "not listed: DLC2SolstheimWorld"): self.pick(names[:2], ["Tamriel", "DLC2SolstheimWorld"])
    def test_a_tool_that_closes_itself_succeeds_only_with_its_done_line(self):
        loader = "[00:10] Background Loader: <Note: [DIAL:00000009] (in [FE1E1895] <Error: Could not be resolved>) was injected into Skyrim.esm>\n"  # cost 52 minutes of finished terrain on 2026-12-24
        for late, log, ok in ((1, "LOD generation done.\n", True), (1, loader + "LOD generation done.\n", True), (0, "still working\n", False), (0, "LOD generation done.\n<Error processing quad [1]>\n", False)):
            hooks, n = make_hooks(clock := FakeClock(), proc=FakeProc(exits_at=5, clock=clock)), iter(range(99))
            hooks.read_text = lambda _p, log=log, late=late, n=n: log if next(n) >= late else ""  # the log appears while the tool closes
            tool = {"label": "xlodgen", "exe": "x", "log_path": "l", "worlds": ["Tamriel"], "poll_seconds": 5, **{k: manifest("xlodgen")["defaults"][k] for k in ("success_regex", "failure_regex")}}
            with tempfile.TemporaryDirectory() as tmp, contextlib.nullcontext() if ok else self.assertRaises(gr.AutogenError): self.assertEqual("SUCCESS", gr.run_gui_tool(hooks, tool, evidence_path=Path(tmp) / "e")["status"])
    def test_a_finished_tool_that_stays_open_is_closed_and_never_costs_the_whole_timeout(self):
        exe, done = Path("X:/Tools/xLODGenx64.exe").resolve(), "[00:27] LOD generation done."
        for text, code, image, closed in ((done, "ascii", exe, 1), (done, "utf-16-le", exe, 1), ("[00:20] Building terrain LOD textures", "ascii", exe, 0), (None, "ascii", exe, 0), (done, "ascii", Path("C:/other.exe"), 0)):
            sent, raw = [], (text or "").encode(code) + b"\0\0"
            class User:
                FindWindowW = IsWindowVisible = GetWindowThreadProcessId = lambda self, *_: 1
                def EnumChildWindows(self, _, add, __): return add(5, 0)
                def GetClassNameW(self, h, buf, _): buf.value = "TMemo"
                def SendMessageTimeoutW(self, h, msg, w, buf, _flags, _ms, out):  # no text at all: the window is busy
                    if msg == 0xE: out._obj.value = len(raw) // 2  # noqa: B023
                    else: ctypes.memmove(buf, raw, min(len(raw), 2 * w))  # noqa: B023
                def PostMessageW(self, h, msg, *_): sent.append((h, msg))  # noqa: B023
            with mock.patch.object(gr, "wapi", lambda dll, name, *_: getattr(dll, name)): gr.close_finished(exe, u=User(), image=lambda _: image)  # noqa: B023
            self.assertEqual([(1, 0x10)] * closed, sent)
        clock, log = FakeClock(), []
        hooks = make_hooks(clock, proc=(proc := FakeProc(exits_at=1e9, clock=clock)))
        hooks.finish = lambda _exe: (setattr(proc, "exits_at", 0), log.append("LOD generation done.\n"))
        hooks.read_text = lambda _p: "".join(log)
        tool = {"label": "xlodgen", "exe": "x", "log_path": "l", "worlds": ["Tamriel"], "poll_seconds": 5, "timeout_seconds": 14400, **{k: manifest("xlodgen")["defaults"][k] for k in ("success_regex", "failure_regex")}}
        with tempfile.TemporaryDirectory() as tmp: self.assertEqual(("SUCCESS", True), ((r := gr.run_gui_tool(hooks, tool, evidence_path=Path(tmp) / "e"))["status"], r["seconds"] < 60))
    def test_grass_lod_window_gets_mode_and_density(self):
        exe = Path("X:/Tools/DynDOLODx64.exe").resolve()
        kids = {1: ("TButton", "High"), 2: ("TCheckBox", "High"), 3: ("TCheckBox", "Grass LOD"), 4: ("TComboBox", ["1", "2", "3"], 9, 1), 5: ("TComboBox", ["100%", "50%", "5%"], 7, 4), 6: ("TComboBox", ["1", "2"], 7, 8), 7: ("TComboBox", ["50"], 7, 1), 8: ("TButton", "OK"), 9: ("TCheckListBox", ["Tamriel", "Falskaar"], 0, 0)}
        for ticked, bad in ((0, None), (1, None), (0, "density")):
            sent, picked, ticks, row = [], {}, set(), [0]
            class User:
                FindWindowW = IsWindowVisible = IsWindowEnabled = GetWindowThreadProcessId = GetParent = GetDlgCtrlID = lambda self, *_: 1
                def EnumChildWindows(self, _, add, __): return all(add(h, 0) for h in kids)
                def GetClassNameW(self, h, buf, _): buf.value = kids[h][0]
                def GetWindowRect(self, h, ref): ref._obj.top, ref._obj.left = kids[h][2:]
                def SendMessageW(self, h, msg, w, l):
                    if msg in (0xD, 0x148, 0x189): l.value = kids[h][1] if msg == 0xD else kids[h][1][w]
                    if msg == 0x186: row[0] = w  # noqa: B023
                    if msg == 0x102: ticks.symmetric_difference_update({row[0]})  # noqa: B023
                    if msg == 0x14E: picked[h] = kids[h][1][w]  # noqa: B023
                    return {0xF0: ticked, 0x146: len(kids[h][1]) if h in kids else 0, 0x18B: 2}.get(msg, 0)  # noqa: B023
                def PostMessageW(self, h, *_): sent.append(h)  # noqa: B023
            with mock.patch.object(gr, "wapi", lambda dll, name, *_: getattr(dll, name)), self.assertRaises(gr.AutogenError) if bad else contextlib.nullcontext():
                gr.set_grass_lod(exe, {"preset": "High", "mode": 2, "density": 33 if bad else 50}, 0, sleep=lambda _: None, u=User(), image=lambda _: exe)
            self.assertEqual(([1] + [3] * (not ticked) + [8] * (not bad), {6: "2"} if bad else {6: "2", 5: "50%"}, {0, 1}), (sent, picked, ticks))  # nothing is ticked when it opens: "Select at least one worldspace"

class Tiles(unittest.TestCase):
    def check(self, pixel, drop=None):
        def texconv(argv, **_):
            for path in Path(argv[-1]).read_text(encoding="utf-8").splitlines(): put(Path(argv[argv.index("-o") + 1]) / Path(path).name, b"DDS " + pixel(Path(path).name))
            return mock.Mock(stdout="")
        with tempfile.TemporaryDirectory() as tmp:
            for n in LEVELS:
                for top, kind in KINDS if drop is None else [k for k in KINDS if (n, k[1]) != drop]:
                    put(Path(tmp) / f"{top}/terrain/Tamriel/Tamriel.{n}.-{n}.0{kind}")
            return gr.check_terrain(tmp, ["Tamriel"], "t", runner=texconv)
    def test_missing_level_black_purple_and_flat_tiles_are_refused(self):
        good, flat = noise((60, 58, 50), 40), noise((43, 41, 35), 0)
        for sea in (".none.", ".4."): self.assertEqual({"tamriel": 4}, self.check(lambda name, sea=sea: flat if sea in name else good))
        for drop in ((n, kind) for n in LEVELS for _, kind in KINDS):
            with self.assertRaisesRegex(gr.AutogenError, "TERRAIN_INCOMPLETE: 1 missing"): self.check(lambda _: good, drop)
        for bad in (noise((0, 0, 0), 2), noise((250, 0, 250), 2)):
            with self.assertRaisesRegex(gr.AutogenError, "BAD_COLOUR"): self.check(lambda name, bad=bad: bad if ".32." in name else good)
        with self.assertRaisesRegex(gr.AutogenError, "TERRAIN_FLAT"): self.check(lambda _: flat)
    def test_an_island_in_a_big_sea_is_no_failure(self):  # the numbers of a real run of 2026-12-24: tiles, tiles with detail
        good, flat = ((60, 58, 50), 40), ((43, 41, 35), 0)
        for worlds, ok in (({"Tamriel": (1360, 792), "Sols": (3060, 232), "Cairn": (765, 42), "Apo": (85, 0)}, True), ({"Tamriel": (1360, 0), "Sols": (3060, 0)}, False), ({"Tamriel": (1360, 792), "Sols": (3060, 3)}, False), ({"Tamriel": (1360, 300)}, False)):
            with tempfile.TemporaryDirectory() as tmp:
                for w, (n, _) in worlds.items():
                    for i in range(n):
                        (p := Path(tmp) / f"textures/terrain/{w}/{w}.{LEVELS[i % 4]}.{i}.0.dds").parent.mkdir(parents=True, exist_ok=True)
                        p.write_bytes(b"")
                    for level in LEVELS: put(Path(tmp) / f"textures/terrain/{w}/{w}.{level}.0.0_n.dds"), put(Path(tmp) / f"meshes/terrain/{w}/{w}.{level}.0.0.btr")
                colours = lambda files, _texconv, **_: [good if int(Path(f).name.split(".")[2]) < worlds[Path(f).name.split(".")[0]][1] else flat for f in files]  # noqa: B023
                with mock.patch.object(gr, "tile_colours", colours), contextlib.nullcontext() if ok else self.assertRaisesRegex(gr.AutogenError, "TERRAIN_FLAT"): gr.check_terrain(tmp, list(worlds), "t")
class Chain(FakeLod, unittest.TestCase):
    def lod(self, **kw):
        hooks, spec = self.hooks_for_success(**kw), {"automation": {"enabled": True, "idle_wait_seconds": 0, "worldspaces": ["Tamriel"]}}
        res = ag.autogen_lod(self.ctx, spec, hooks, snapshot=lambda *a, **k: self.base / "snap", restore=self.restores.append)
        return res["status"], [n.split(".")[0] for n in hooks.started], res
    def test_no_generator_sees_what_is_made_after_it(self):
        """2026-12-24: TexGen stopped at a record of the last Chinese fill that lies over another kind of record in the renewed mod; EasyNPC and PGPatcher would copy such old records."""
        later, made = ("ModOps - Conflict Patch", "ModOps - CHT Fill", "ModOps - Face Forward"), ("PGPatcher Output", "TexGen Output")
        self.tools_installed()
        for name in (*later, *made): self.add_mod(name, files=[f"{name} - X.esp"])
        rows, plugins = "".join(f"+{n}\n" for n in (*later, *made, "Lux")), "*Lux.esp\n" + "".join(f"*{n} - X.esp\n" for n in (*later, *made))
        self.profile_files(modlist=rows, plugins=plugins)
        shown = lambda: tuple(n for n in (*later, *made) if f"+{n}\n" in (self.profile / "modlist.txt").read_text("utf-8") and f"*{n} - X.esp\n" in (self.profile / "plugins.txt").read_text("utf-8"))
        hooks, seen = self.hooks_for_success(), []
        launch, hooks.launch = hooks.launch, lambda exe, args: seen.append(shown()) or launch(exe, args)
        ag.autogen_lod(self.ctx, {"automation": {"enabled": True, "idle_wait_seconds": 0, "worldspaces": ["Tamriel"]}}, hooks, snapshot=lambda *a, **k: self.base / "snap", restore=self.restores.append)
        self.assertEqual([("ModOps - Conflict Patch", "PGPatcher Output"), ("ModOps - Conflict Patch", "PGPatcher Output"), ("ModOps - Conflict Patch", "PGPatcher Output")], [tuple(n for n in s if n != "TexGen Output") for s in seen])
        self.profile_files(modlist=rows, plugins=plugins)
        with mock.patch("builtins.print"), modops.lod_outputs_disabled(self.ctx): self.assertEqual((), shown())
        self.assertEqual((*later, *made), shown())
    def test_ground_change_reruns_terrain_and_its_failure_keeps_the_old_terrain(self):
        self.tools_installed(), self.profile_files(modlist="+Ground\n+Lux\n+xLODGen Terrain Output - E113\n", plugins="*Lux.esp\n*xLODGen Terrain Output - E113.esp\n")
        old = self.add_mod("xLODGen Terrain Output - E113", files=["xLODGen Terrain Output - E113.esp"])
        self.assertEqual(("CURRENT", ["TexGen", "xLODGenx64", "DynDOLOD"]), self.lod()[:2])
        self.assertTrue((old / "out.bin").is_file() and "E113" not in (self.profile / "plugins.txt").read_text())
        self.assertEqual(("CURRENT", []), self.lod()[:2])
        put(self.mo2 / "mods/Ground/textures/pbr/landscape/dirt01.dds", b"1")  # TexGen reads no PBR ground
        before = (old / ".modops-autogen.json").read_bytes()
        for started in (["xLODGenx64"], []):  # these inputs failed once: not tried again until they change
            status, ran, res = self.lod(fail_exe="xLODGenx64.exe") if started else self.lod()
            self.assertEqual(("CURRENT", started, before), (status, ran, (old / ".modops-autogen.json").read_bytes()))
            self.assertIn("遠處地形 LOD 維持原狀", res["reason"])
        put(self.mo2 / "mods/Ground/textures/pbr/landscape/dirt02.dds", b"1")
        self.assertEqual(("CURRENT", ["xLODGenx64"]), self.lod()[:2])
    def test_grass_lod_follows_the_cache_and_its_failure_costs_only_the_grass(self):
        self.tools_installed(), self.profile_files(modlist="+Lux\n+Grass Cache\n")
        control = put(self.mo2 / "overwrite/SKSE/Plugins/GrassControl.ini", "[GrassConfig]\nDynDOLOD-Grass-Mode = 0\n")
        receipt = self.mo2 / "mods/Grass Cache/.modops-grass.json"
        cells = lambda n: put(receipt, json.dumps({"status": "COMPLETE", "completeness": {"files": {"a": n}}}))
        ini = self.ctx.tools / "dyndolod-standalone/Edit Scripts/DynDOLOD/DynDOLOD_SSE.ini"
        with mock.patch("modops_hardware.pc_facts", return_value={"gpu": {"vram_bytes": 32 << 30}, "ram_gib": 189}), mock.patch("modops_stability._tune_snapshot"):
            cells(1)
            last = put(ini.parent / "Presets/DynDOLOD_SSE_Default.ini", "[DynDOLOD]\nTamriel=1\n")  # a tick on a world it remembers as ticked would take it away
            self.assertEqual((["TexGen", "xLODGenx64", "DynDOLOD"], True, True), (self.lod()[1], "DynDOLOD-Grass-Mode = 2" in control.read_text(), "Wizard = 0" in ini.read_text()))
            self.assertEqual(([], False), (self.lod()[1], last.exists()))
            cells(2)
            self.assertEqual(["DynDOLOD"], self.lod()[1])
            cells(3)
            with mock.patch.object(ag, "run_gui_tool", side_effect=lambda h, t, **k: (_ for _ in ()).throw(gr.AutogenError("UI_STEP_FAILED: x")) if t.get("grass") else gr.run_gui_tool(h, t, **k)):
                status, ran, res = self.lod()
            self.assertEqual(("CURRENT", ["DynDOLOD"], True, True), (status, ran, "草地遠景沒有做成" in res["reason"], "DynDOLOD-Grass-Mode = 0" in control.read_text() and "Wizard = 1" in ini.read_text()))
            self.assertEqual([], self.lod()[1])
