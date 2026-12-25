"""W20 track W4-TOUR: the world tour against a fake game and a synthetic install. Nothing is launched, no key is sent."""
import json, random, re, struct, types, unittest
from pathlib import Path
from unittest import mock
from fixture import ROOT, FakeMO2
import modops, modops_ready, modops_rules as rules, modops_tour as t, modops_vfs_engine as v, modops_worldqa as wq
import test_smoke_worldqa as _sw
ALL = sum(len(t.CFG[k]) for k in ("places", "states", "menus")) + 2  # with the two places of the test mod
CPP = (ROOT / "tools/qa_coc/ModOpsQACoc.cpp").read_text(encoding="utf-8")
def rec(tag, fid, *subs): return (body := b"".join(v.pack_subrecord(k, d) for k, d in subs)) and tag + struct.pack("<IIIIHH", len(body), 0, fid, 0, 0, 0) + body
def kids(kind, fid, inner): return v.pack_grup(struct.pack("<I", fid).decode("latin-1"), inner, kind)
def cell(fid, name, refs, at=None): return rec(b"CELL", fid, ("EDID", name.encode() + b"\0"), *([("XCLC", struct.pack("<iiI", *at, 0))] if at else [])) + kids(6, fid, rec(b"REFR", fid + 0x500, ("DATA", refs)))
def plugin(*groups, masters=()): return rec(b"TES4", 0, ("HEDR", struct.pack("<fII", 1.7, 1, 0x800)), *(("MAST", m.encode() + b"\0") for m in masters)) + b"".join(groups)
def inside(*cells): return v.pack_grup("CELL", kids(2, 0, kids(3, 0, b"".join(cells))))
def said(choice, conf=0.9): return {"status": "PASS" if choice == "clean" else "FAIL", "reason": "R", "answer": {"choice": choice, "confidence": conf}}
class Game:
    """Answers like the QA plugin: a clock, one cell, menus and flags; `crash_at`, `box_at` and `owner_after` spoil a run."""
    def __init__(self, folder, stops, *, objects=lambda sid: [], leak=0, crash_at=None, box_at=None, owner_after=None, refuse="(?!)", blind="(?!)", held=None):
        self.folder, self.stops, self.objects, self.leak, self.crash_at, self.box_at, self.owner_after = folder, stops, objects, leak, crash_at, box_at, owner_after
        self.now, self.here, self.dead, self.memory, self.sent, self.visited, self.flags, self.menus = 0.0, (0x14FF, True), False, 9000, [], [], {}, []
        self._last_injected_tick, self.refuse, self.blind, self.held, self.race = 0, refuse, blind, held or {}, "NordRace"
    def wait(self, seconds):
        self.now += seconds
        return self.dead or self.boxed
    boxed = property(lambda self: bool(self.box_at and self.visited and self.visited[-1] == self.box_at))
    def tick(self): return 99 if self.owner_after is not None and len(self.visited) >= self.owner_after else 0
    def key(self, name): self.flags["sneaking" if name == "LCtrl" else "weapon_drawn"] = True
    def request(self, command, **_kw):
        assert command in wq.NativeQAControl.COMMANDS or wq.NativeQAControl.TOUR.fullmatch(command), command
        self.sent.append(command)
        stop = next(s for s in self.stops if s["id"] == self.tour["at"])
        if self.visited[-1:] != [stop["id"]]: self.visited.append(stop["id"])
        if re.search(self.refuse, command): return {"ok": False}
        if command.startswith("tour player.setrace "): self.race = {"w": "WerewolfBeastRace", "d": "DLC1VampireBeastRace"}.get(command.split()[2][0], "NordRace")
        if "equipitem" in command: self.flags["torch" if "1d4ec" in command else "dual"] = True
        if command == "tour " + stop["go"]:
            self.now, self.memory, self.menus, self.flags = self.now + 6, self.memory + self.leak, [], {}
            self.here, self.dead = (0x05000000 | t._key(stop["cell"])[1], bool(stop.get("out"))), stop["id"] == self.crash_at
        for text, menu in (("menu MapMenu", "MapMenu"), ("barter", "BarterMenu"), ("train", "Training Menu"), ("menu LevelUp Menu", "LevelUp Menu"), ("showracemenu", "RaceSex Menu"),
                           ("@20673 activate", "Lockpicking Menu"), ("@3ac21 activate", "ContainerMenu"), ("@36ed3 activate", "Sleep/Wait Menu"), ("activate player", "Crafting Menu")):
            if text in command: self.menus = [menu]; break
        if command == "combat_mount": self.flags["mounted"] = True
        if command == "menus_close": self.menus = []
        self.flags["swimming"] = self.here[0] & 0xFFFFFF == 0x9B95
        survey = {"refs": 50, "actors": 3, "unloaded": 0, "floating": 0, "memory_mb": self.memory, "stacks": 12, "overstressed": False, "cell_winner": "ground.esp", "race": self.race, "female": False, **{k: self.flags.get(k, False) for k in ("torch", "dual")}, "settings": {**{n: 0 for n in t.CFG["settings"]}, **self.held}, "suspects": [], "seen": self.objects(self.visited[-1] if self.visited else "")}
        return {"ok": True, "open_menus": list(self.menus), **self.flags, **({"survey": survey} if command == "survey" else {}), **{f"perf_{k}": 60 for k in ("frames", "seconds", "median_fps", "p1_low_fps", "avg_fps", "max_frame_ms")}}
    def sample(self): return {"loaded": True, "cell": {"formId": f"{self.here[0]:08X}", "name": None, "isExterior": self.here[1], "worldspaceFormId": "0000003C"}}
    def view(self, label):
        if re.search(self.blind, label): return {"error": "capture timed out"}
        (path := self.folder / f"{label}.png").write_bytes(b"png")
        return {"path": str(path), "image": {"mean_luma": 80.0, "purple_share": 0.0, "grid": [80.0] * 144, "grid_size": [16, 9]}}
    def play(self, tour):
        self.tour = tour
        gone = t.run_stage(tour, native=self, sender=self, view=self.view, wait=self.wait, sample=self.sample, alive=lambda: not self.dead, crash_probe=lambda: self.dead and "crash.log",
            stability=types.SimpleNamespace(_last_input_tick=self.tick), clock=lambda: self.now, vram=lambda: 15000)
        return {"status": "CRASH", "reason": "NEW_CRASH_LOG", "probable_mod": "Bad Mod"} if self.dead else {"status": "UNVERIFIED" if gone else "PASS", "reason": "IN_GAME_MESSAGE_BOX" if gone else "ALIVE"}
class Tour(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.shots, data = Path(self.base / "shots"), self.ctx.game / "Data"
        for folder in (self.shots, data): folder.mkdir(parents=True, exist_ok=True)
        masters = {n: inside(*(cell(t._key(s["cell"])[1], s["id"], b"r" * 40, None) for s in {s["cell"]: s for s in t.CFG["places"] + t.CFG["states"] + t.CFG["menus"] if s["cell"].startswith(n)}.values())) for n in ("Skyrim.esm", "Dawnguard.esm", "Dragonborn.esm")}
        for name, body in masters.items(): (data / name).write_bytes(plugin(body))
        self.mod("Ground", {"ground.esp": plugin(inside(cell(0x01A27F, "x", b"moved" * 8)), masters=("Skyrim.esm",)), "meshes/tower.nif": b"nif-1"})
        self.mod("Island", {"island.esp": self.island(b"i" * 90)})
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        for name, text in (("modlist.txt", "+Ground\n+Island\n"), ("plugins.txt", "*ground.esp\n*island.esp\n")): (self.ctx.profile_dir / name).write_text(text, encoding="utf-8")
        for name in ("game_save_backup", "verify_crash_diagnosis"): self.enterContext(mock.patch.object(modops, name))
        self.enterContext(mock.patch.object(modops, "implicit_game_plugins", return_value=[*masters]))
        self.culprit = self.enterContext(mock.patch.object(modops, "crash_culprit", return_value=[]))
        self.enterContext(mock.patch.object(modops_ready, "state_hash", return_value="S"))
        self.enterContext(mock.patch("builtins.print"))
    def island(self, refs):
        world = rec(b"WRLD", 0x01000800, ("EDID", b"IslandWorld\0"))
        grid = kids(4, 0, kids(5, 0, cell(0x01000810, "", b"s", (0, 0)) + cell(0x01000811, "", refs, (3, -7))))
        return plugin(inside(cell(0x01000900, "IslandHall", b"h" * 45000), cell(0x01000901, "Closet", b"c")), v.pack_grup("WRLD", world + kids(1, 0x01000800, cell(0x01000805, "", b"p" * 900, (0, 0)) + grid)), masters=("Skyrim.esm",))
    def mod(self, name, files):
        for rel, body in files.items(): (p := self.ctx.mo2 / "mods" / name / rel).parent.mkdir(parents=True, exist_ok=True); p.write_bytes(body)
    def tour(self, look=lambda *_a: said("clean"), **game):
        games = []
        probe = lambda _ctx, tour: (games.append(Game(self.shots, tour["stops"], **game)), games[0].play(tour))[1]
        return t.run(self.ctx, probe=probe, look=look), (games or [None])[0]
    def test_a_plugin_shows_its_worlds_and_big_rooms_and_one_change_moves_one_stop(self):
        before = t.Install(self.ctx)
        self.assertEqual([("coc IslandHall", False), ("cow IslandWorld 3 -7", True)], [(s["go"], s["out"]) for s in before.added()])  # no closet, no persistent cell, nothing of the game
        stops = [dict(s, kind="place") for s in (*t.CFG["places"], *before.added())]
        old = {s["go"]: t.fingerprint(s, {}, before) for s in stops}
        self.mod("Island", {"island.esp": self.island(b"j" * 90)})
        after = t.Install(self.ctx)
        self.assertEqual(["cow IslandWorld 3 -7"], [s["go"] for s in stops if old[s["go"]] != t.fingerprint(s, {}, after)])
    def test_everything_is_seen_once_then_only_what_changed(self):
        receipt, game = self.tour(objects=lambda sid: [["0001", "ground.esp", "ground.esp", "Tower.nif"]] if sid == "riften" else [])
        self.assertEqual({"CLEAN": ALL}, dict(t.Counter(r["status"] for r in receipt["stops"].values())), {i: r["why"] for i, r in receipt["stops"].items() if r["status"] != "CLEAN"})
        self.assertEqual(("DONE", 0, "PASS", []), (receipt["last"]["why"], receipt["left"], receipt["endurance"]["status"], list(self.shots.glob("*-0.png"))))
        self.assertGreaterEqual(receipt["last"]["seconds"], t.LIMITS["full_seconds"])
        self.assertEqual((5, 4), (len({c for c in game.sent if c.startswith("tour fw")}), len({c for c in game.sent if c.startswith("tour set gamehour")})))
        self.assertEqual("m-race", [i for i in dict.fromkeys(game.visited)][-1])  # it leaves the player in another shape
        self.assertIsNone(self.tour()[1])  # nothing changed: the game is not started
        self.mod("Ground", {"meshes/tower.nif": b"nif-22"})
        self.assertEqual(["riften"], self.tour()[1].visited)
    def test_an_interrupted_tour_resumes_and_a_crash_is_named_once(self):
        for spoil in random.Random(4).sample(range(1, 50), 3):
            (self.ctx.profile_dir / t.RECEIPT).unlink(missing_ok=True)
            first, game = self.tour(owner_after=spoil)
            self.assertEqual(("OWNER_BACK", spoil, ALL - spoil), (first["last"]["why"], len(game.visited), first["left"]))
            _, rest = self.tour()
            self.assertFalse(set(game.visited) & set(rest.visited[:ALL - spoil]))
        (self.ctx.profile_dir / t.RECEIPT).unlink()
        receipt, _ = self.tour(crash_at="riften")
        self.assertEqual(("AGAIN", []), (receipt["stops"]["riften"]["status"], t.blockers(self.ctx)))  # once can be chance
        self.assertIn("・裂谷城：遊戲當機。只發生一次，下次再看一次。", receipt["report"])
        receipt, _ = self.tour(crash_at="riften")
        self.assertEqual(("CRASH", ["裂谷城：遊戲當機"]), (receipt["stops"]["riften"]["status"], t.blockers(self.ctx)))
        self.assertIn("・裂谷城：遊戲當機。建議：可能的來源：Bad Mod。", receipt["report"])
        self.assertEqual("\n".join(receipt["report"]) + "\n", (self.ctx.profile_dir / "modops-report.txt").read_text(encoding="utf-8-sig"))  # the tray sends the owner there
        self.assertEqual(2, self.culprit.call_count)
        receipt, _ = self.tour(crash_at="m-training")  # the tour opened that menu in its own way: no mod is switched off for it
        self.assertEqual(("CRASH", "DOUBT", 2, 1), (receipt["stops"]["riften"]["status"], receipt["stops"]["m-training"]["status"], self.culprit.call_count, len(t.blockers(self.ctx))))
        self.assertNotIn("riften", self.tour()[1].visited)
        for _ in range(2):  # a message box ends the run: tried twice, then left alone
            (p := self.ctx.profile_dir / t.RECEIPT).write_text(json.dumps({**(d := json.loads(p.read_text("utf-8"))), "stops": {k: x for k, x in d["stops"].items() if k != "ride" or x["status"] == "AGAIN"}}), encoding="utf-8")
            receipt, _ = self.tour(box_at="ride")
        self.assertEqual(("UNREACHED", "IN_GAME_MESSAGE_BOX"), (receipt["stops"]["ride"]["status"], receipt["stops"]["ride"]["why"]))
    def test_a_defect_needs_two_frames_or_a_fact_and_is_repaired_once(self):
        row = {"frames": ["a", "b", "c"], "facts": {"purple": 0, "floating": 0, "luma": 80, "fps": 60, "flicker": 0}}
        def verdict(*answers, **facts):
            seq = iter(answers)
            return (r := t.judge({**row, "facts": {**row["facts"], **facts}}, {"kind": "place", "zh": "x"}, lambda *_a: said(next(seq))))["status"], r["defects"]
        for name in (d for d, x in t.DEFECTS.items() if "see" in x and x.get("of") in (None, "place")):
            self.assertEqual([("DEFECT", [name]), ("DOUBT", []), ("CLEAN", [])], [verdict(name, name, "clean"), verdict(name, "clean", "clean"), verdict("clean", "clean", "clean")])
        self.assertEqual([("DEFECT", ["missing_or_purple"]), ("DEFECT", ["slow"]), ("DOUBT", [])], [verdict("missing_or_purple", "clean", "clean", purple=0.2), verdict("clean", "clean", "clean", fps=20), verdict("clean", "clean", "clean", flicker=40)])
        rules.write_json(marks := self.ctx.profile_dir / "modops-tool-marks.json", {"face_forward": "good", "loot": "L"})
        see = {"look": lambda path, *_a: said("black_face" if "riften" in path else "clean"), "objects": lambda sid: [["1", "ground.esp", "ground.esp", "tower.nif"]]}
        first, _ = self.tour(**see)
        self.assertEqual(("REPAIRING", None, "L", ["face_forward"], False), (first["stops"]["riften"]["status"], (m := json.loads(marks.read_text("utf-8")))["face_forward"], m["loot"], t.repairs_pending(self.ctx), t.wanted(self.ctx)))
        rules.write_json(marks, {**m, "face_forward": "new"})
        second, game = self.tour(**see)
        self.assertEqual((["riften"], "DEFECT", "new", ["Ground"], []), (game.visited, second["stops"]["riften"]["status"], json.loads(marks.read_text("utf-8"))["face_forward"], second["stops"]["riften"]["mods"]["black_face"], t.repairs_pending(self.ctx)))
        self.assertTrue(any("裂谷城：黑臉或膚色不合。建議：Ground" in line for line in second["report"]) and t.blockers(self.ctx))
        inst = t.Install(self.ctx)
        stop = {"id": "riften", "kind": "place", "zh": "r", "cell": "Skyrim.esm:042247", "go": "coc riftenorigin"}
        for by, want in (("Skyrim.esm", []), ("ground.esp", [["meshes/alphatest.nif", "ground.esp"]])):
            rec = {"stops": {"riften": {"status": "SEEN", "frames": [str(self.shots / "a.png")], "facts": row["facts"],
                                        "objects": [], "suspects": [["unloaded", ["1", by, by, "alphatest.nif"]]]}}, "tried": {}, "redo": []}
            t.finish(self.ctx, rec, [stop], inst, lambda *_a: said("clean"))
            self.assertEqual(want, rec["stops"]["riften"]["missing"])
        inst.plugins["cht.esp"] = ("ModOps - CHT Fill", Path("cht.esp"))
        self.assertEqual([], t.attribute({"facts": {"cell_winner": "cht.esp"}, "suspects": []}, "bad_light", inst))
    def test_a_refused_command_or_a_lost_picture_is_never_clean(self):
        for spoil in ({"refuse": "tour (fw|set|player|release)|camera_"}, {"blind": "-1$"}):
            (self.ctx.profile_dir / t.RECEIPT).unlink(missing_ok=True)
            self.tour(**spoil)
            self.assertEqual({"UNREACHED"}, {r["status"] for r in self.tour(**spoil)[0]["stops"].values()}, spoil)
        self.assertTrue(all(s.get("want") for s in t.CFG["states"] + t.CFG["menus"]))
        (self.ctx.profile_dir / t.RECEIPT).unlink()
        for _ in range(2): receipt, _g = self.tour(refuse="setrace|equipitem")
        self.assertEqual({"torch", "dualwield", "werewolf", "vampirelord", "m-race"}, {i for i, r in receipt["stops"].items() if r["status"] == "UNREACHED"})
    def test_the_gate_and_the_report_say_what_was_not_judged(self):
        gate = lambda: (s := {"live": True, "advice": {}}, modops_ready._world_tour(self.ctx, s), s["advice"]["world_tour"])[1:]
        self.assertEqual(("", "還沒巡迴"), gate())
        receipt, _ = self.tour(look=lambda *_a: {"status": "UNVERIFIED", "reason": "VISION_NO_VERIFIED_BACKEND:none"})
        self.assertEqual(("", f"{ALL} 處的畫面沒有經過判讀"), gate())
        self.assertTrue(any(f"畫面沒有經過判讀：{ALL} 處" in line for line in receipt["report"]))
        (self.ctx.profile_dir / t.RECEIPT).unlink()
        self.tour()
        self.assertIn(f"看過 {ALL} 處", gate()[1])
    def test_a_notice_is_read_out_and_words_or_movement_name_no_mod(self):
        asked = {}
        def look(path, question, choices, _expected):
            name = re.sub(r"-\d$", "", Path(path).stem)[5:]
            asked[name] = question, choices
            pick = {"riften": "error_notice", "solitude": "english_text", "windhelm": "wrong_animation", "markarth": "ui_overlap", "ride": "side_saddle"}.get(name, "clean")
            v = said("error_notice" if name == "falkreath" and path.endswith("-0.png") else pick)
            return {**v, "answer": {**v["answer"], **({"english_text": ["找不到設定檔"]} if v["answer"]["choice"] == "error_notice" else {})}}
        receipt, _ = self.tour(look=look, objects=lambda sid: [["1", "ground.esp", "ground.esp", "tower.nif"]])
        self.assertTrue(all(2 <= len(c) <= 12 and "error_notice" in c for _q, c in asked.values()))
        self.assertEqual(({"ride"}, True, True), ({n for n, (_q, c) in asked.items() if "side_saddle" in c}, "The rider is a man" in asked["ride"][0], "exact words" in asked["riften"][0]))
        self.assertEqual([[]] * 5, [m for i in ("riften", "solitude", "windhelm", "markarth", "ride") for m in receipt["stops"][i]["mods"].values()])
        text = "\n".join(receipt["report"])
        self.assertNotIn("Ground", text)
        self.assertTrue("裂谷城：畫面出現錯誤訊息「找不到設定檔」" in text and "佛克瑞斯：畫面上可能有錯誤訊息「找不到設定檔」" in text and "騎姿錯誤" in text)
    def test_the_game_is_asked_for_three_settings_and_broken_borders_are_visited(self):
        (self.ctx.profile_dir / "SkyrimPrefs.ini").write_text("[General]\nuLargeRefLODGridSize=11\n[Particles]\niMaxDesired=14000\n", encoding="utf-8")
        held = {"uLargeRefLODGridSize:General": 11, "iMaxDesired:Particles": 14000}
        receipt, _ = self.tour(held=held)
        self.assertEqual(([[0, 0], [11, 11], [14000, 14000]], False), ([r[1:] for r in receipt["settings"]], any("遊戲裡的設定" in line for line in receipt["report"])))
        (self.ctx.profile_dir / t.RECEIPT).unlink()
        wrong, _ = self.tour(held={**held, "iMaxDesired:Particles": 10000})
        self.assertIn("・遊戲裡的設定 iMaxDesired:Particles：應為 14000，實際是 10000", wrong["report"])
        for name in t.CFG["settings"]: self.assertIn(f'"{name}"', CPP)
        self.put_world((5, -9), (6, 3))
        self.assertEqual([("border 5 -9", "cow tamriel 5 -9", "skyrim.e")], [(s["id"], s["go"], s["cell"][:8]) for s in t.Install(self.ctx).added()][:1])
    def put_world(self, here, there):
        rules.write_json(self.ctx.profile_dir / "modops-conflict-patch.json", {"world": {"navmesh": [{"mods": [], "cells": [list(here)]}]}})
        (self.ctx.game / "Data" / "Skyrim.esm").write_bytes(plugin(v.pack_grup("WRLD", rec(b"WRLD", 0x3C, ("EDID", b"Tamriel\0")) + kids(1, 0x3C, kids(4, 0, kids(5, 0, cell(0x9000, "", b"a", here) + cell(0x9001, "", b"b", there)))))))
    def test_a_leak_shows_between_laps_and_a_missing_judge_never_loops(self):
        leak = self.tour(leak=40)[0]
        self.assertEqual(("memory", True, True), (leak["endurance"]["bad"][0], any("記憶體一直增加" in x for x in leak["report"]), any("memory keeps growing" in x for x in t.report(leak, "en"))))
        (self.ctx.profile_dir / t.RECEIPT).unlink()
        self.assertEqual([True, False, False, False], [self.tour(look=lambda *_a: {"status": "UNVERIFIED", "reason": "VISION_NO_VERIFIED_BACKEND:none"})[1] is not None for _ in range(4)])
class Contract(unittest.TestCase):
    def test_the_report_speaks_the_chosen_language(self):
        for x in [*t.CFG["places"], *t.CFG["states"], *t.CFG["menus"], *t.DEFECTS.values()]: self.assertTrue(x["zh"] and x["en"] and x.get("fix", "").count("{}") == x.get("fix_en", "").count("{}"), x)
        self.assertEqual(*(set(w) for w in t.CFG["words"].values()))
        rows = {x["id"]: {"status": s, "zh": x["zh"], "en": x["en"], "defects": [*t.DEFECTS], "doubts": ["error_notice"], "why": "NO_JUDGE"} for x, s in zip(t.CFG["places"], ("DEFECT", "REPAIRING", "AGAIN", "CRASH"))}
        receipt = {"stops": rows, "settings": [["x", 1, 2]], "endurance": {"status": "FAIL", "bad": ["memory", "vram", "slower", "scripts"]}}
        self.assertNotRegex("".join(t.report(receipt, "en")), "[\u3000-\u30ff\u4e00-\u9fff\uff00-\uffef]")
        self.assertEqual(len(t.report(receipt)), len(t.report(receipt, "en")))
        with mock.patch.object(t, "load", return_value=receipt): self.assertEqual(["Whiterun: Purple texture or missing model", "白漫城：紫色材質或缺少的模型"], [t.blockers(types.SimpleNamespace(lang=x))[0] for x in ("en", "zh")])
    def test_every_configured_step_is_accepted_by_both_sides(self):
        for name in wq.NativeQAControl.COMMANDS: self.assertIn(f'"{name}"', CPP)
        for s in t.CFG["places"] + t.CFG["states"] + t.CFG["menus"]:
            for line in (s["go"], *s.get("do", ())):
                if line.startswith("key "): self.assertIn(line[4:], wq.SCAN)
                elif line[0] == "!": self.assertIn(line[1:], wq.NativeQAControl.COMMANDS)
                elif not line.startswith("wait "): self.assertRegex("tour " + line, wq.NativeQAControl.TOUR)
            if isinstance(s.get("want"), str): self.assertIn(f'"{s["want"]}"sv', CPP)
        self.assertTrue(all(d["tool"] is None or d["tool"] in rules.RULES for d in t.DEFECTS.values()))
        self.assertTrue(all(re.search(r"[一-鿿]", d["zh"]) for d in t.DEFECTS.values()))
        self.assertRegex(CPP, r"clamp\(std::atoi\(seconds\), 900, ")
        self.assertEqual([1.0, 0.0], [wq.frame_metrics(40, 20, bytes(c) * 800)["purple_share"] for c in ((250, 10, 250), (90, 90, 95))])
class Hook(_sw.WorldQaSmoke):
    def test_the_session_runs_the_tour_in_place_of_the_action_tests(self):
        real, seen, tour = wq.live_world_probe, [], {"stops": [], "session_s": 4200}
        with mock.patch.object(wq, "live_world_probe", lambda *a, **k: real(*a, **k, tour=tour)), mock.patch.object(t, "run_stage", side_effect=lambda tour, **game: seen.append(set(game))), \
             mock.patch.object(wq, "run_action_qa", side_effect=AssertionError("action tests ran")):
            res = _sw.ProbeFlowSmoke.run_probe(self, pids=lambda: {4242}, calibrated=True)
        self.assertEqual(("PASS", 1), (res[0]["status"] if isinstance(res, tuple) else res["status"], len(seen)))
        self.assertLessEqual({"native", "sender", "view", "wait", "sample", "alive", "crash_probe", "stability", "mark"}, seen[0])
