"""W20 SAVE: no update breaks the save being played, no safe one waits, and what happens after a session or a failed update."""
import contextlib, io, json, os, random, struct, sys, tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import fixture  # noqa: F401  a quiet PC
import modops, modops_audit, modops_autodebug, modops_ready as ready, modops_saves as saves, modops_worldqa
from _helpers import bsa_file, group, plugin_bytes, record
from fixture_ess import make_sse_save
NOW = int(time.time()) - 5000
def plugin(light, ids, dropped_override=False):
    raw = bytearray(plugin_bytes([group("WEAP", b"".join(record("WEAP", i, []) for i in [*(() if dropped_override else (0x000012EB,)), *(0x01000000 | i for i in sorted(ids))]))], masters=["Skyrim.esm"]))
    raw[8:12] = struct.pack("<I", 0x200 * light)
    return bytes(raw)
def pex(variables, literal="text"):
    names = sorted({"x", literal, *(t for pair in variables for t in pair)})
    word, own = lambda t: struct.pack(">H", names.index(t)), sorted(p for p in variables if p[0])
    return (b"\xfa\x57\xc0\xde" + bytes(12) + b"\0\0" * 3 + struct.pack(">H", len(names)) + b"".join(struct.pack(">H", len(n.encode())) + n.encode() for n in names) + b"\x01" + bytes(8) + b"\0\x01" + bytes(7) + b"\0\x01\0\0" + b"\0\0\0\x01"
            + word("x") + bytes(4) + word(next(t for v, t in variables if not v)) + bytes(8) + struct.pack(">H", len(own)) + b"".join(word(v) + word(t) + bytes(4) + b"\x02" + word(literal) for v, t in own))
class World(unittest.TestCase):
    """Mods with one plugin or script each; `have` is the model that says what every file holds."""
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="w4-")))
        self.mo2, self.prof = root / "MO2", root / "MO2/profiles/P"
        for folder in (self.prof / "saves", self.mo2 / "mods", self.mo2 / "modops/states", root / "game/Data", root / "ini", root / "backup"): folder.mkdir(parents=True)
        self.root, self.have, self.on = root, {}, []
        self.enterContext(mock.patch.object(modops_autodebug, "event_evidence", lambda since: self.event))
        self.event, self.quiet = None, self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.done("DONE", NOW - 9000)
    def ctx(self, **kw): return SimpleNamespace(**{**dict(mo2=self.mo2, profile_dir=self.prof, profile="P", game=self.root / "game", ini=self.root / "ini", backup=self.root / "backup", catalogue=self.root / "cat.json", downloads=self.root / "dl", rules={}, lang="zh"), **kw})
    def put(self, path, data, at=None):
        (path := Path(path)).parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else (data if isinstance(data, str) else json.dumps(data)).encode())
        if at: os.utime(path, (at, at))
        return path
    def done(self, status, at):
        self.put(self.prof / "modops-done.json", {"status": status, "go_started": at - 60, "last_clean_verify": at if status == "DONE" else None}, at)
        self.put(self.prof / "modops-verify.json", {}, at)
    def mod(self, name, key=None, data=None, packed=False, folder=None, fileid=1, on=True):
        folder = folder or self.mo2 / "mods" / name
        if key and key.endswith(".esp"): self.put(folder / key, plugin(*data))
        elif key: self.put(folder / f"scripts/{key}.pex", pex(data)) if not packed else self.put(folder / f"{name}.bsa", bsa_file({f"scripts/{key}.pex": pex(data)}))
        else: self.put(folder / "textures/a.dds", b"x")
        self.put(folder / ".modops-install.json", {"name": name, "kind": "nexus", "modid": 7, "fileid": fileid, "version": str(fileid)})
        if on and name not in self.on: self.on.append(name)
        self.lists()
        return folder
    def lists(self):
        self.put(self.prof / "modlist.txt", "".join(f"+{n}\n" for n in reversed(self.on)))
        self.put(self.prof / "plugins.txt", "".join(f"*{n}\n" for n in sorted({p.name for m in self.on for p in (self.mo2 / "mods" / m).glob("*.esp")})))
    def save(self, plugins=(), scripts=None, name="Save1", at=NOW, played="010.00.00", player="Hero", **kw):
        self.put(self.prof / f"saves/{name}.skse", b"co", at)
        return self.put(self.prof / f"saves/{name}.ess", make_sse_save(full=["Skyrim.esm", *plugins], scripts=scripts or {}, played=played, player=player, **kw), at)
    def row(self, name, fileid=1, **kw): return {"name": name, "kind": "nexus", "modid": 7, "fileid": fileid, "version": str(fileid), "enabled": True, **kw}
class Classes(World):
    def test_random_changes_wait_exactly_when_the_save_would_lose_something(self):
        rng, seen = random.Random("w4-save"), set()
        for case in range(160):
            self.on, script, copies = [], case % 2, []
            key = f"scr{case}" if script else f"P{case}.esp"
            base = frozenset({("", "quest"), ("v0", "int"), ("v1", "bool")}) if script else (False, frozenset({0x800, 0x801}))
            def vary():  # one small step from the same file, as an update is
                step = rng.choice(("same", "more", "less", "other"))
                if script: return {"same": base, "more": base | {("v2", "int")}, "less": base - {("v1", "bool")}, "other": base - {("v0", "int")} | {("v0", "float")}}[step]
                return {"same": base, "more": (False, base[1] | {0x802}), "less": (False, base[1] - {0x801}), "other": (True, base[1])}[step]
            for i in range(rng.randint(1, 3)):  # lowest priority first
                copies.append(rng.choice((None, vary(), vary(), base)))
                self.mod(f"M{case}-{i}", key if copies[i] else None, copies[i], packed=script and rng.random() < .4)
            pick, new = rng.randrange(len(copies)), rng.choice(("gone", None, vary(), vary(), vary()))
            rank = lambda i: (0 if not script or (self.mo2 / f"mods/M{case}-{i}/scripts").is_dir() else -1, i)  # a loose script wins over an archive
            order = sorted((i for i, c in enumerate(copies) if c), key=rank)
            before, others = order[-1] if order else None, [i for i in order if i != pick]
            in_save = rng.random() < .8
            path = self.save([key] if in_save and not script else [], {key: copies[before]} if in_save and script and before is not None else {}, at=NOW + case)
            staged = self.mod(f"M{case}-{pick}", key if new not in ("gone", None) else None, new, folder=self.root / f"staged{case}", on=False)
            after = new if new not in ("gone", None) else copies[others[-1]] if others else None
            if not in_save or before is None or copies[pick] and before != pick: loses = in_save and before is None and after is None and not script and copies[pick] is not None
            else: loses = after is None or (not copies[before] <= after if script else copies[before][0] != after[0] or not copies[before][1] <= after[1])
            ctx = self.ctx()
            state = {"path": path, "key": saves._key(path), "plugins": {"skyrim.esm", *([key.casefold()] if in_save and not script else [])}}
            why = saves.unsafe(state, [self.mo2 / f"mods/M{case}-{pick}"], [] if new == "gone" else [staged], saves._active(ctx))
            self.assertEqual([key.casefold()] if loses else [], why, (case, copies, pick, new))
            seen.add((script, new == "gone", loses))
        self.assertEqual(8, len(seen))  # every class of change, safe and unsafe
    def test_texts_and_overrides_are_free_and_unreadable_files_are_not(self):
        v = {("", "quest"), ("a", "int")}
        for key, was, now, want in (("s", pex(v), pex(v, "中文"), []), ("P.esp", plugin(False, {0x800}), plugin(False, {0x800}, True), []), ("s", pex(v), b"junk", ["ValueError"]), ("P.esp", plugin(False, {0x800}), b"junk", ["ValueError"])):
            rel, self.on = f"scripts/{key}.pex" if key == "s" else key, []
            self.put(self.mo2 / "mods/A" / rel, was), self.put(self.root / "new" / rel, now), self.mod("A")
            path = self.save([key] if key != "s" else [], {"s": v})
            self.assertEqual(want, saves.unsafe({"path": path, "key": saves._key(path), "plugins": {"p.esp"}}, [self.mo2 / "mods/A"], [self.root / "new"], saves._active(self.ctx())), key)
class Runs(World):
    def setUp(self):
        super().setUp()
        for name, ids in (("A", {0x800}), ("B", {0x801})): self.mod(name, name + ".esp", (False, ids))
        self.mod("Look")
        self.save(["A.esp", "B.esp"])
        self.rows = lambda *names: [self.row(n) for n in names]
    def hold(self, rows, entries=(), **kw): return {r["name"]: r for r in saves.hold(self.ctx(**kw), rows, list(entries))}
    def waiting(self): return {n: w["change"] for n, w in saves.load(self.ctx())["waiting"].items()}
    def test_a_playthrough_keeps_what_it_uses_and_everything_else_goes_on(self):
        got = self.hold([self.row("B", 2), self.row("Next", plugins=["Next.esp"]), self.row("Big", new_game=True)], [self.row("A", enabled=False, superseded_by=["Next"])])
        self.assertEqual(({"A", "B"}, {"A": "remove", "Next": "add", "Big": "add"}), (set(got), self.waiting()))  # Look goes: only a texture
        self.assertTrue(got["A"]["enabled"] and got["A"]["save_held"] and "2 項" not in saves.notice(self.ctx()) and "3 項更新要開新遊戲" in saves.notice(self.ctx()))
        for ids, held in (({0x801, 0x802}, False), ({0x802}, True)):
            staged, entry = self.mod("B", "B.esp", (False, ids), folder=self.root / f"s{held}", on=False), self.row("B", 2)
            self.assertEqual((held, 1 if held else 2), (saves.guard(self.ctx(), entry, staged), entry["fileid"]))
        self.assertEqual([1, 2], [self.hold([self.row("A"), self.row("B", f)])["B"]["fileid"] - (f - 2) for f in (2, 3)])  # another file is a new chance
        self.assertEqual("等你開新遊戲時才會加入", saves.add_note(self.ctx(), True))
        self.assertEqual("", saves.add_note(self.ctx(), False))
    def test_who_is_playing_and_what_ends_it(self):
        play = lambda **kw: bool(saves.playthrough(self.ctx(**kw)))
        self.assertTrue(play())
        self.hold(self.rows("B"))
        self.done("DONE", NOW + 80)  # a later test does not end it
        self.on.remove("A")
        self.lists()
        self.assertEqual((True, ["a.esp"]), (play(), sorted(saves.playthrough(self.ctx())["missing"])))
        self.save(["A.esp", "B.esp"], name="Save2", at=NOW + 100, played="011.00.00")
        self.on.append("A")
        self.lists()
        for name in ("Save2", "Fresh"):  # a new character started with the old set: the same protection
            self.assertEqual(({"A", "B"}, True), (set(self.hold(self.rows("B"))), play()))
            self.save(["A.esp", "B.esp"], name="Fresh", at=NOW + 200, played="000.05.00", player="Other")
        for change in (lambda: self.save(["Old.esp"], name="Save4", at=NOW - 20000), lambda: self.save(["A.esp"], name="ModOpsQA"), lambda: self.save(["A.esp"], name="Auto", at=NOW + 50), lambda: None):
            [p.unlink() for p in (self.prof / "saves").iterdir()]
            change()
            self.assertFalse(play())  # an old set, a QA name, written during a go, no save
    def test_the_owner_can_apply_what_waits(self):
        self.hold(self.rows("B"))
        self.assertEqual({"B"}, set(self.hold(self.rows("B"), allow_save_loss=True)))
        self.assertEqual({"B"}, set(self.hold(self.rows("B"))))  # a repeated run goes on with it
        self.assertIn("請開始新遊戲", saves.notice(self.ctx()))
        self.assertEqual(" Many mods", saves.notice(self.ctx(lang="en"))[:10])
    def test_after_play_backs_up_and_names_a_crash_the_second_time(self):
        for i in range(60): self.save(name=f"Q{i}", at=NOW - i * 43200)
        reason = lambda: (r := saves.after_play(self.ctx()))["reason"] + ("!" if not r["zh"] else "")
        self.assertEqual("PLAYED", reason())
        kept, index = sorted((self.root / "backup/played").glob("*.ess")), json.loads((self.root / "backup/played/index.json").read_text())
        self.assertTrue(20 < len(kept) == len(index) <= 42 and all(modops.sha256(p) == index[p.stem][".ess"] and p.with_suffix(".skse").is_file() for p in kept))
        self.assertEqual("PLAYED!", reason())  # nothing new, nothing to say
        self.event = {"Message": "Event Name: AppHangB1 P1: SkyrimSE.exe"}
        self.assertEqual("GAME_HUNG", reason())
        for at, mods, want in ((10, "AB", "CRASH_UNCLEAR"), (20, ("B", "Look"), "CRASH_FOUND")):
            self.put(self.root / "ini/SKSE/crash-1.log", "x", time.time() + at)
            with mock.patch.object(modops_worldqa, "map_crash_to_mods", return_value={"modules": {}, "plugins": dict.fromkeys(mods) | {m: m for m in mods}}): self.assertEqual(want, reason())
        with mock.patch.object(modops_autodebug, "quarantine", return_value={"status": "QUARANTINED"}) as off: self.assertEqual("B", saves.repair(self.ctx(), []))
        self.assertEqual(("B", None), (off.call_args.args[1], saves.repair(self.ctx(), [])))
        self.assertIn("「B」，已關閉並重新測試。存檔裡用到它", saves.notice(self.ctx()))
        with mock.patch.object(saves.shutil, "copy2", side_effect=OSError), mock.patch.object(saves, "KEEP_LAST", 99): self.assertTrue(self.save(name="New", at=NOW + 9) and reason() == "BACKUP_FAILED")
    def test_a_run_that_takes_a_plugin_of_the_save_is_named(self):
        ctx = self.ctx()
        self.assertEqual([], saves.lost(ctx))
        self.on = ["Look"]
        self.lists()
        self.assertEqual(["a.esp", "b.esp"], saves.lost(ctx))
        self.put(self.prof / "modops-quarantine.json", {"A": "x"})
        self.assertEqual(["b.esp"], saves.lost(ctx))
    def test_failed_updates_go_back_to_the_last_done_set_and_stay_out(self):
        files = lambda: {p.relative_to(self.mo2).as_posix(): p.read_bytes() for p in (self.mo2 / "mods").rglob("*") if p.is_file() and "C" not in p.parts}  # C is new: its folder stays, switched off
        before, lists, ctx, new = files(), (self.prof / "plugins.txt").read_bytes(), self.ctx(), [self.row("A"), self.row("B", 3), self.row("C"), self.row("Look")]
        self.put(ctx.catalogue, {"entries": new})  # the list was changed before the first snapshot
        self.put(self.mo2 / "modops/last-good.json", {"at": NOW})
        for fileid in (2, 3):  # two failed runs, each with its own snapshot
            modops.snapshot(ctx, mods=["B", "C"])
            self.mod("B", "B.esp", (False, {0x801, fileid}), fileid=fileid), self.mod("C", "C.esp", (False, {1}))
        self.assertTrue(saves.can_fall_back(ctx))
        saves.plan_fall_back(ctx)
        self.save(["A.esp"], name="Later", at=NOW + 500)
        self.assertTrue(saves.fall_back(ctx) and not saves.fall_back(ctx))
        self.assertEqual((before, lists, True, False), (files(), (self.prof / "plugins.txt").read_bytes(), (self.prof / "saves/Later.ess").is_file(), saves.can_fall_back(ctx)))
        self.on.remove("C")
        got = self.hold(new)
        self.assertEqual(({"A", "B", "Look"}, 1), (set(got), got["B"]["fileid"]))
        self.assertEqual("新版本有問題，已改回昨天能玩的版本。", saves.notice(ctx))
        self.assertEqual(4, self.hold([self.row("A"), self.row("B", 4), self.row("Look")])["B"]["fileid"])  # another version is a new chance
        self.put(self.mo2 / "modops/last-good.json", {"at": NOW + 900})
        self.assertTrue(modops.snapshot(ctx) and saves.can_fall_back(ctx))
class Review(World):
    """The cases of the data review S4."""
    def test_going_back_loses_nothing_the_owner_clicked_added_or_set(self):
        ctx, add = self.ctx(), self.prof / "modops-add.json"
        self.mod("Old"), self.mod("Replaced")
        old, rows = [self.row("Old"), self.row("New", 2), self.row("Replaced")], lambda: json.loads(ctx.catalogue.read_text())["entries"]
        self.put(ctx.catalogue, {"entries": old}), self.put(self.mo2 / "modops/last-good.json", {"at": NOW}), self.put(self.prof / "SkyrimPrefs.ini", "fGamma=1")
        modops.snapshot(ctx, mods=["New", "Mine", "Never on"])
        self.on.remove("Replaced")
        self.put(ctx.catalogue, {"entries": [*old[:2], {**old[2], "enabled": False, "superseded_by": ["Mine"]}, self.row("Mine", 3), self.row("Never on", 4)]})
        self.put(add, {"pending": [{"names": ["Mine"], "before": [old[2]]}]})
        self.mod("New", fileid=2), self.mod("Mine", fileid=3), self.mod("Never on", fileid=4, on=False), self.put(self.prof / "SkyrimPrefs.ini", "fGamma=2")
        for again in (False, True):  # the second time without the added mod: it may be the cause
            self.assertTrue(saves.can_fall_back(ctx))
            saves.plan_fall_back(ctx)
            if not again:  # a power cut after the restore: the next go goes on with what the plan holds
                with mock.patch.object(modops, "write_catalogue", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt): saves.fall_back(ctx)
            self.assertTrue(saves.fall_back(ctx))
            on = {e["name"]: e.get("enabled") for e in rows()}
            self.assertEqual({"Old": True, "New": True, "Replaced": again, **({} if again else {"Mine": True})}, on)
            self.assertEqual((again, "fGamma=2", not again), ("Mine" in saves._held(ctx), (self.prof / "SkyrimPrefs.ini").read_text(), bool(json.loads(add.read_text())["pending"]) if add.is_file() else False))
            self.assertEqual([], [n for n in ("Old", "New", "Mine", "Never on") if not (self.mo2 / "mods" / n / "textures/a.dds").is_file()])
            kept = saves.hold(ctx, [e for e in rows() if e["enabled"]], rows())
            self.assertEqual({"Old", "Replaced"} if again else {"Old", "Mine"}, {e["name"] for e in kept})
            self.assertEqual([] if again else ["Replaced"], [p.name for p in modops.stale_owned_mods(ctx, kept)])
        self.assertFalse(saves.can_fall_back(ctx))
    def test_only_a_whole_save_backup_counts(self):
        ctx, victims = self.ctx(), lambda: modops.modops_lean.backup_victims(self.ctx())[0]
        self.save()
        good, copy, full = modops.backup_saves(ctx), modops.shutil.copytree, OSError(28, "No space left on device")
        with mock.patch.object(modops, "_tree_hashes", side_effect=full), self.assertRaises(OSError): modops.backup_saves(ctx)
        self.assertEqual([good], list(ctx.backup.glob("saves-*")))
        (torn := ctx.backup / "saves-29990101T000000Z-aaaaaa/profile").mkdir(parents=True)  # a power cut leaves no manifest
        self.put(torn / "S.ess", b"half")
        [p.unlink() for p in (self.prof / "saves").iterdir()]
        self.assertNotIn(good, victims())
        modops.backup_saves(ctx)  # of an emptied folder
        self.assertEqual((False, True), (good in victims(), torn.parent in victims()))
    def test_only_plugins_of_the_list_stop_a_run(self):
        for name in ("Ours", "Hand", "ModOps - CHT Fill"): self.mod(name, name + ".esp", (False, {0x800}))
        for name in ("Hand", "ModOps - CHT Fill"): (self.mo2 / "mods" / name / ".modops-install.json").unlink()
        self.save(["Ours.esp", "Hand.esp", "ModOps - CHT Fill.esp"])
        ctx = self.ctx()
        saves.playthrough(ctx)
        self.on = ["Ours"]  # Chinese to English, and a mod put in by hand is off
        self.lists()
        self.assertEqual([], saves.lost(ctx))
        self.on = []
        self.lists()
        self.assertEqual(["ours.esp"], saves.lost(ctx))
    def test_a_session_cut_by_a_blue_screen_is_handled_at_the_next_start(self):
        self.save()
        self.assertEqual("已備份 1 個新存檔。", saves.catch_up(self.ctx()))
        self.assertEqual("", saves.catch_up(self.ctx()))
        self.save(name="Save2", at=time.time() + 5)
        self.assertEqual("已備份 1 個新存檔。", saves.catch_up(self.ctx()))
class Due(World):
    def test_due_uses_the_same_facts(self):
        ctx, says = self.ctx(), {"ready": True, "blockers": [], "checks": []}
        self.put(self.prof / "plugins.txt", "")
        self.put(self.root / "cat.json", {"entries": [self.row("Later", 2), self.row("Other", 3)]})
        self.put(self.prof / "modops-saves.json", {"waiting": {"Later": {"change": "add", "wanted": [2, None, None]}}})
        with mock.patch.object(modops, "_watch_folders", return_value=[]): self.assertEqual(["Other"], [e["name"] for e in modops_audit.arrived(ctx, 0)[1]])
        self.enterContext(mock.patch.multiple("modops_tour", wanted=lambda ctx: False, blockers=lambda ctx: [], repairs_pending=lambda ctx: False))
        self.enterContext(mock.patch.object(ready.lock, "hold", return_value=("", "")))
        self.enterContext(mock.patch.object(modops_audit, "arrived", return_value=([], [], False)))
        for name, value in (("gate", says), ("inputs", {}), ("changed", []), ("state_hash", "h"), ("low_disk", ""), ("ai_note", ""), ("gpu_note", "")): self.enterContext(mock.patch.object(ready, name, lambda *a, _v=value, **k: _v))
        due = lambda: ready.due(ctx)
        self.save(at=NOW - 30)
        with mock.patch.object(ready, "_pids", return_value=[1]): self.assertNotIn("已備份", due()["zh"])  # still playing
        self.assertTrue(due()["zh"].startswith("已備份 1 個新存檔。") and "已備份" not in due()["zh"])
        self.assertEqual("可以從 MO2 直接玩了。有 1 項更新要開新遊戲才套用。", due()["zh"])
        self.put(self.prof / "modops-saves.json", {})
        says.update(ready=False, blockers=["DONE_ROWS"])
        self.done("NOT_DONE", NOW)
        self.put(self.mo2 / "modops/last-good.json", {"at": NOW})
        modops.snapshot(ctx)
        reasons = []
        while len(reasons) < 6 and "FALL_BACK" not in reasons:
            reasons.append(due()["reason"])
            self.done("NOT_DONE", time.time() + len(reasons))  # each try ended with a report
        self.assertEqual(["DONE_ROWS", "DONE_ROWS", "FALL_BACK"], reasons)
        self.assertTrue(saves.fall_back(ctx))
        for play, want in ((None, "new_game"), ({"x": 1}, "active_save")):
            with mock.patch.object(saves, "playthrough", return_value=play): self.assertEqual(want, saves.mode(ctx))
if __name__ == "__main__": unittest.main()
