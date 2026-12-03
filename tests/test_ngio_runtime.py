"""NGIO runtime state machine tests: fake launcher and clock only, never a real game."""
import json, unittest
from pathlib import Path
from fixture import FakeMO2, modops
import modops_ngio as ngio
INI = "[GrassConfig]\nUse-grass-cache = false\nOnly-load-from-cache = false\nOnly-pregenerate-world-spaces = \n"
class Clock:
    def __init__(self): self.now = 0.0
    def __call__(self): return self.now
    def sleep(self, seconds): self.now += seconds
class NgioRuntime(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "# order\n")
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n")
        self.ini_path = self.mo2 / "overwrite" / "SKSE" / "Plugins" / "GrassControl.ini"
        self.ini_path.parent.mkdir(parents=True)
        self.ini_path.write_text(INI, encoding="utf-8")
        self.cache = self.base / "cache"
        self.ctx.download_cache = self.cache
        self.grass, self.trigger, self.clock = self.mo2 / "overwrite" / "Grass", self.game / ngio.TRIGGER, Clock()
        self.running, self.launches, self.stops, self.stopped, self.mo2_stopped = set(), 0, 0, [], []
        self.mo2_alive, self.owned, self.mo2_pid, self.script = False, None, None, []
    def cgid(self, name, data=b"\0\0\0\0"):
        self.grass.mkdir(parents=True, exist_ok=True)
        (self.grass / name).write_bytes(data)
    def launcher(self, ctx):
        self.launches += 1
        (self.script.pop(0) if self.script else (lambda: None))()
        return True
    def stop(self, pids):
        self.stops += 1
        self.stopped.append(set(pids))
        self.running -= set(pids)
    def stop_mo2(self, pids):
        self.mo2_stopped.append(set(pids))
        self.mo2_alive = False
    def go(self, **kwargs):
        execute = kwargs.pop("execute", True)
        limits = {"budget_seconds": 3600, "max_restarts": 5, "stall_seconds": 600, "poll_seconds": 30, **kwargs}
        return ngio.ngio_runtime( self.ctx, execute=execute, launcher=self.launcher, idle=lambda ctx: None, skyrim_pids=lambda: set(self.running), stop=self.stop, mo2_running=lambda: self.mo2_alive, frozen=lambda ctx, since: False, owned_game=lambda ctx: set(self.running) if self.owned is None else set(self.owned), owned_mo2=lambda ctx: self.mo2_pid, stop_mo2=self.stop_mo2, clock=self.clock, sleep=self.clock.sleep, **limits)
    def seed_store(self, names=("Tamrielx0000y0000.cgid", "Tamrielx0001y0000.cgid")):
        fp = ngio.fingerprint(self.ctx)
        entry = self.cache / ngio.STORE_NAME / fp
        (entry / "Grass").mkdir(parents=True)
        for name in names:
            (entry / "Grass" / name).write_bytes(b"\0\0\0\0")
        (entry / "manifest.json").write_text(json.dumps({"schema": ngio.SCHEMA, "status": "COMPLETE", "fingerprint": fp, "files": ngio.cgid_files(entry / "Grass")}), encoding="utf-8")
        return entry
    def fallback_asserts(self, report):
        self.assertEqual(("FALLBACK_LIVE_GRASS", "FALLBACK", "false", "true", False), (report["state"], report["status"], ngio._ini_value(self.ctx, *ngio.CONSUMER), ngio._ini_value(self.ctx, "GrassConfig", "Load-from-BSA"), self.trigger.exists()))
    def test_cache_generation_and_malformed_local(self):
        before = self.ini_path.read_bytes()
        self.assertEqual(("NEEDS_PRECACHE", before, False), (ngio.ngio_runtime(self.ctx)["status"], self.ini_path.read_bytes(), self.trigger.exists()))
        entry = self.seed_store()
        (entry / "Grass" / "Tamrielx0000y0000.cgid").write_bytes(b"\0\0\0\0\1")
        self.assertTrue(ngio._store_entry(self.ctx, ngio.fingerprint(self.ctx)) is None and ngio.ngio_runtime(self.ctx)["state"] == "NEEDS_GENERATION")
        self.setUp()
        self.seed_store()
        self.trigger.write_text("")
        rep = self.go()
        self.assertEqual(("CACHE_CLAIMED", "VERIFIED", 2, 0, 2, False, "true"), (rep["state"], rep["status"], rep["cgid_count"], self.launches, len(ngio.cgid_files(self.grass)), self.trigger.exists(), ngio._ini_value(self.ctx, *ngio.CONSUMER)))
        self.setUp()
        self.script = [lambda: self.cgid("Tamrielx0000y0000.cgid"), lambda: (self.cgid("Tamrielx0001y0000.cgid"), self.trigger.unlink())]
        rep = self.go()
        self.assertEqual(("GENERATED", "VERIFIED", 2, 1, 2, True, "true", 2, "CACHE_CLAIMED"), (rep["state"], rep["status"], rep["cgid_count"], rep["restarts"], rep["launches"], rep["trigger_cleared"], ngio._ini_value(self.ctx, *ngio.CONSUMER), len(ngio.cgid_files(self.cache / ngio.STORE_NAME / rep["fingerprint"] / "Grass")), self.go()["state"]))
        self.setUp()
        calls, real_sleep = {"n": 0}, self.clock.sleep
        def sleep(sec):
            calls["n"] += 1
            if calls["n"] == 1:
                self.running = set()
                self.cgid("Tamrielx0000y0000.cgid", b"\0\0\0\0")
                self.trigger.unlink()
            real_sleep(sec)
        self.script = [lambda: (setattr(self, "running", {4242}), self.cgid("Tamrielx0000y0000.cgid", b"\1\2"))]
        rep2 = ngio.ngio_runtime(self.ctx, execute=True, launcher=self.launcher, idle=lambda c: None, skyrim_pids=lambda: set(self.running), stop=self.stop, mo2_running=lambda: False, frozen=lambda c, s: False, owned_game=lambda c: set(self.running), clock=self.clock, sleep=sleep, budget_seconds=3600, max_restarts=5, stall_seconds=600, poll_seconds=30)
        self.assertEqual("GENERATED", rep2["state"])
        self.setUp()
        self.seed_store()
        self.cgid("Broken.cgid", b"  ")
        rep3 = self.go()
        self.assertEqual(("CACHE_CLAIMED", "VERIFIED", 2, b"  ", 0), (rep3["state"], rep3["status"], len(ngio.cgid_files(self.grass)), (Path(rep3["previous"]) / "Broken.cgid").read_bytes(), self.launches))
    def test_fallbacks_ownership_mo2_and_write_guards(self):
        for label, script, token in (("inconclusive", [lambda: self.cgid("Tamrielx0000y0000.cgid"), lambda: None, lambda: None], "inconclusive"), ("partial", [lambda: self.cgid("Tamrielx0000y0000.cgid", b"\1\2")], "partial"), ("boot", [lambda: (_ for _ in ()).throw(modops.ModopsError("[launch] SkyrimSE.exe exited during 60 s boot check"))] * 2, "inconclusive")):
            with self.subTest(label=label):
                self.setUp()
                self.script = script
                rep = self.go()
                self.fallback_asserts(rep)
                self.assertIn(token, rep["reason"])
                if label == "inconclusive":
                    self.assertFalse((self.cache / ngio.STORE_NAME / ngio.fingerprint(self.ctx)).exists())
        self.setUp()
        self.assertRaises(KeyboardInterrupt, lambda: ngio.ngio_runtime(self.ctx, execute=True, launcher=lambda c: (_ for _ in ()).throw(KeyboardInterrupt()), idle=lambda c: None, skyrim_pids=lambda: set(), stop=self.stop, mo2_running=lambda: False, frozen=lambda c, s: False, clock=self.clock, sleep=self.clock.sleep))
        self.assertEqual(("false", False), (ngio._ini_value(self.ctx, *ngio.CONSUMER), self.trigger.exists()))
        rep_err = ngio.ngio_runtime(self.ctx, execute=True, launcher=self.launcher, idle=lambda c: None, skyrim_pids=lambda: (_ for _ in ()).throw(OSError("tasklist failed")), stop=self.stop, mo2_running=lambda: False, clock=self.clock, sleep=self.clock.sleep)
        self.fallback_asserts(rep_err)
        self.assertIn("terminal error", rep_err["reason"])
        self.setUp()
        self.owned, self.script = {4242}, [lambda: (setattr(self, "running", {4242, 7777}), self.cgid("Tamrielx0000y0000.cgid"))]
        rep = self.go(budget_seconds=900, stall_seconds=10000)
        self.fallback_asserts(rep)
        self.assertEqual(([{4242}], True, "UNOWNED_SKYRIM_PROCESS", [7777]), (self.stopped, 7777 in self.running, rep["blocker"], rep["unowned_pids"]))
        self.setUp()
        self.owned, self.script = set(), [lambda: setattr(self, "running", {7777})]
        rep2 = self.go(budget_seconds=900, stall_seconds=10000)
        self.fallback_asserts(rep2)
        self.assertEqual(([], True), (self.stopped, 7777 in self.running))
        self.setUp()
        def boom_mo2():
            self.mo2_alive, self.mo2_pid = True, 5150
            raise modops.ModopsError("[launch] SkyrimSE.exe not observed")
        self.script = [boom_mo2, lambda: (self.cgid("Tamrielx0000y0000.cgid"), self.trigger.unlink())]
        self.assertEqual(("GENERATED", [{5150}]), (self.go()["state"], self.mo2_stopped))
        self.setUp()
        self.script = [lambda: (setattr(self, "mo2_alive", True), (_ for _ in ()).throw(modops.ModopsError("[launch] SkyrimSE.exe not observed")))[1]]
        rep3 = self.go()
        self.fallback_asserts(rep3)
        self.assertEqual(("MO2_STILL_RUNNING", False, []), (rep3["blocker"], rep3["retry_ready"], self.mo2_stopped))
        self.setUp()
        self.script = [lambda: (setattr(self, "running", {4242}), self.cgid("Tamrielx0000y0000.cgid"))] * 20
        rep4 = self.go(budget_seconds=900, stall_seconds=10000)
        self.fallback_asserts(rep4)
        self.assertTrue(ngio._ini_value(self.ctx, "GrassConfig", "Only-load-from-cache") == "false" and self.stopped == [{4242}] and "budget" in rep4["reason"])
        self.setUp()
        self.script = [lambda: (setattr(self, "running", {4242}), self.cgid(f"Tamrielx{self.launches:04}y0000.cgid"))] * 10
        rep5 = self.go(stall_seconds=60, max_restarts=2, budget_seconds=10**6)
        self.assertEqual(("FALLBACK_LIVE_GRASS", 3, "false"), (rep5["state"], self.launches, ngio._ini_value(self.ctx, *ngio.CONSUMER)))
        self.setUp()
        self.script = [lambda: (self.cgid("WhiterunWorldx0000y0000.cgid"), self.trigger.unlink())]
        rep_w = self.go(only_worlds=["WhiterunWorld"])
        txt = self.ini_path.read_text(encoding="utf-8")
        self.assertTrue((("GENERATED", "", False, INI.count(chr(10)))) == ((rep_w["state"], ngio._ini_value(self.ctx, *ngio.ONLY_WORLDS), "WhiterunWorld" in txt, txt.count(chr(10)))) and (ngio.fingerprint(self.ctx) + "/") not in (rep_w["stored"].replace("\\", "/") + "/"))
        self.setUp()
        self.script = [lambda: (setattr(self, "running", {4242}), setattr(self, "mo2_alive", True), setattr(self, "mo2_pid", 5150), self.cgid("Tamrielx0000y0000.cgid"))]
        rep_b = self.go(budget_seconds=900, stall_seconds=10000)
        self.fallback_asserts(rep_b)
        self.assertTrue("budget" in rep_b["reason"] and self.stopped == [{4242}] and self.mo2_stopped == [{5150}] and not self.mo2_alive)
        self.setUp()
        self.script = [lambda: (setattr(self, "running", {4242}), setattr(self, "mo2_alive", True))]
        rep_m = self.go(budget_seconds=900, stall_seconds=10000)
        self.assertEqual(("MO2_STILL_RUNNING", False, []), (rep_m["blocker"], rep_m["retry_ready"], self.mo2_stopped))
        self.setUp()
        self.ctx._last_game_launch = {"game_pids": [7777], "mo2_pid": None}
        self.assertEqual(set(), ngio._default_owned_game(self.ctx))
        self.script, stopped = [lambda: setattr(self, "running", {7777})], []
        rep_u = ngio.ngio_runtime(self.ctx, execute=True, launcher=self.launcher, idle=lambda c: None, skyrim_pids=lambda: set(self.running), stop=lambda p: stopped.append(set(p)), mo2_running=lambda: False, frozen=lambda c, s: False, clock=self.clock, sleep=self.clock.sleep, budget_seconds=900, stall_seconds=10000, poll_seconds=30)
        self.assertEqual(([], "UNOWNED_SKYRIM_PROCESS", [7777]), (stopped, rep_u["blocker"], rep_u["unowned_pids"]))
        self.ctx._last_game_launch = {"game_pids": [7777], "owned_game_pids": [7777]}
        self.assertEqual({7777}, ngio._default_owned_game(self.ctx))
        for mode in ("deny", "partial"):
            self.setUp()
            real, calls = ngio._write_ini, {"n": 0}
            def hook(ctx, changes, snapshot):
                calls["n"] += 1
                if calls["n"] > 1:
                    if mode == "deny":
                        raise PermissionError("denied")
                    changes = [c for c in changes if c[1] != "Load-from-BSA"]
                return real(ctx, changes, snapshot)
            self.script, ngio._write_ini = [lambda: None, lambda: None], hook
            try:
                r = self.go()
            finally:
                ngio._write_ini = real
            self.assertTrue(r["state"] == "FALLBACK_UNSAFE" and "Load-from-BSA" in r["unverified_flags"])
            if mode == "deny":
                self.assertTrue((r["status"], r["blocker"], r["retry_ready"], self.trigger.exists()) == ("BLOCKED", "FALLBACK_NOT_APPLIED", False, False) and "PermissionError" in r["write_error"])
if __name__ == "__main__":
    unittest.main()
