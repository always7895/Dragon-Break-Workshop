"""NGIO runtime state machine tests: fake launcher and clock only, never a real game."""
import unittest
from pathlib import Path

from fixture import FakeMO2, modops
import modops_ngio as ngio

INI = ("[GrassConfig]\nUse-grass-cache = false\nOnly-load-from-cache = false\n"
       "Only-pregenerate-world-spaces = \n")


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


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
        self.grass = self.mo2 / "overwrite" / "Grass"
        self.trigger = self.game / ngio.TRIGGER
        self.clock = Clock()
        self.running = set()
        self.launches = 0
        self.stops = 0
        self.stopped = []
        self.mo2_stopped = []
        self.mo2_alive = False
        self.owned = None  # None: every running pid is ours
        self.mo2_pid = None
        self.script = []  # one callable per launch

    def cgid(self, name, data=b"\0\0\0\0"):
        self.grass.mkdir(parents=True, exist_ok=True)
        (self.grass / name).write_bytes(data)

    def launcher(self, ctx):
        self.launches += 1
        step = self.script.pop(0) if self.script else (lambda: None)
        step()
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
        limits = dict(budget_seconds=3600, max_restarts=5, stall_seconds=600, poll_seconds=30)
        limits.update(kwargs)
        return ngio.ngio_runtime(
            self.ctx, execute=execute, launcher=self.launcher,
            idle=lambda ctx: None, skyrim_pids=lambda: set(self.running), stop=self.stop,
            mo2_running=lambda: self.mo2_alive, frozen=lambda ctx, since: False,
            owned_game=lambda ctx: set(self.running) if self.owned is None else set(self.owned),
            owned_mo2=lambda ctx: self.mo2_pid, stop_mo2=self.stop_mo2,
            clock=self.clock, sleep=self.clock.sleep, **limits)

    def seed_store(self, names=("Tamrielx0000y0000.cgid", "Tamrielx0001y0000.cgid")):
        fp = ngio.fingerprint(self.ctx)
        entry = self.cache / ngio.STORE_NAME / fp
        (entry / "Grass").mkdir(parents=True)
        for name in names:
            (entry / "Grass" / name).write_bytes(b"\0\0\0\0")
        import json
        (entry / "manifest.json").write_text(json.dumps({
            "schema": ngio.SCHEMA, "status": "COMPLETE", "fingerprint": fp,
            "files": ngio.cgid_files(entry / "Grass")}), encoding="utf-8")
        return entry

    def test_cache_claim_is_verified_and_never_launches(self):
        self.seed_store()
        self.trigger.write_text("")
        report = self.go()
        self.assertEqual(("CACHE_CLAIMED", "VERIFIED", 2),
                         (report["state"], report["status"], report["cgid_count"]))
        self.assertEqual(0, self.launches)
        self.assertEqual(2, len(ngio.cgid_files(self.grass)))
        self.assertFalse(self.trigger.exists())
        self.assertEqual("true", ngio._ini_value(self.ctx, *ngio.CONSUMER))

    def test_tampered_store_is_not_claimed(self):
        entry = self.seed_store()
        (entry / "Grass" / "Tamrielx0000y0000.cgid").write_bytes(b"\0\0\0\0\1")
        self.assertIsNone(ngio._store_entry(self.ctx, ngio.fingerprint(self.ctx)))
        self.assertEqual("NEEDS_GENERATION", ngio.ngio_runtime(self.ctx)["state"])

    def test_status_call_writes_nothing(self):
        before = self.ini_path.read_bytes()
        report = ngio.ngio_runtime(self.ctx)
        self.assertEqual("NEEDS_PRECACHE", report["status"])
        self.assertEqual(before, self.ini_path.read_bytes())
        self.assertFalse(self.trigger.exists())

    def test_real_generation_restarts_then_clears_trigger_and_stores(self):
        def frozen_first():
            self.cgid("Tamrielx0000y0000.cgid")  # NGIO froze; trigger stays

        def finish():
            self.cgid("Tamrielx0001y0000.cgid")
            self.trigger.unlink()
        self.script = [frozen_first, finish]
        report = self.go()
        self.assertEqual(("GENERATED", "VERIFIED", 2, 1, 2),
                         (report["state"], report["status"], report["cgid_count"],
                          report["restarts"], report["launches"]))
        self.assertTrue(report["trigger_cleared"])
        self.assertEqual("true", ngio._ini_value(self.ctx, *ngio.CONSUMER))
        self.assertEqual(2, len(ngio.cgid_files(self.cache / ngio.STORE_NAME / report["fingerprint"] / "Grass")))
        self.assertEqual("CACHE_CLAIMED", self.go()["state"])  # now claimable

    def fallback_asserts(self, report):
        self.assertEqual(("FALLBACK_LIVE_GRASS", "FALLBACK"), (report["state"], report["status"]))
        self.assertEqual("false", ngio._ini_value(self.ctx, *ngio.CONSUMER))
        self.assertEqual("true", ngio._ini_value(self.ctx, "GrassConfig", "Load-from-BSA"))
        self.assertFalse(self.trigger.exists())

    def test_trigger_left_behind_is_inconclusive_fallback(self):
        # review r1 blocker 2: partial cache + trigger never removed must not be VERIFIED
        self.script = [lambda: self.cgid("Tamrielx0000y0000.cgid"), lambda: None, lambda: None]
        report = self.go()
        self.fallback_asserts(report)
        self.assertIn("inconclusive", report["reason"])
        self.assertFalse((self.cache / ngio.STORE_NAME / ngio.fingerprint(self.ctx)).exists())

    def test_partial_cgid_after_exit_falls_back_with_cleanup(self):
        # review r1 blocker 1: truncated .cgid must not raise out with consumer=true
        self.script = [lambda: self.cgid("Tamrielx0000y0000.cgid", b"\1\2")]
        report = self.go()
        self.fallback_asserts(report)
        self.assertIn("partial", report["reason"])

    def test_partial_cgid_during_poll_is_tolerated(self):
        def writing():
            self.running = {4242}
            self.cgid("Tamrielx0000y0000.cgid", b"\1\2")  # NGIO mid-write

        def finish():
            self.running = set()
            self.cgid("Tamrielx0000y0000.cgid", b"\0\0\0\0")
            self.trigger.unlink()
        calls = {"n": 0}
        real_sleep = self.clock.sleep

        def sleep(seconds):
            calls["n"] += 1
            if calls["n"] == 1:
                finish()
            real_sleep(seconds)
        self.script = [writing]
        report = ngio.ngio_runtime(
            self.ctx, execute=True, launcher=self.launcher, idle=lambda c: None,
            skyrim_pids=lambda: set(self.running), stop=self.stop,
            mo2_running=lambda: False, frozen=lambda c, s: False,
            owned_game=lambda c: set(self.running), clock=self.clock, sleep=sleep,
            budget_seconds=3600, max_restarts=5, stall_seconds=600, poll_seconds=30)
        self.assertEqual("GENERATED", report["state"])

    def test_unexpected_error_ends_in_fallback_and_cleanup(self):
        def boom(ctx):
            raise KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            ngio.ngio_runtime(self.ctx, execute=True, launcher=boom, idle=lambda c: None,
                              skyrim_pids=lambda: set(), stop=self.stop,
                              mo2_running=lambda: False, frozen=lambda c, s: False,
                              clock=self.clock, sleep=self.clock.sleep)
        self.assertEqual("false", ngio._ini_value(self.ctx, *ngio.CONSUMER))
        self.assertFalse(self.trigger.exists())

    def test_internal_error_returns_fallback(self):
        def bad_pids():
            raise OSError("tasklist failed")
        report = ngio.ngio_runtime(self.ctx, execute=True, launcher=self.launcher,
                                   idle=lambda c: None, skyrim_pids=bad_pids, stop=self.stop,
                                   mo2_running=lambda: False, clock=self.clock, sleep=self.clock.sleep)
        self.fallback_asserts(report)
        self.assertIn("terminal error", report["reason"])

    def test_only_owned_skyrim_pids_are_terminated(self):
        # review r1 blocker 3: a foreign new SkyrimSE.exe must never be killed
        def hang():
            self.running = {4242, 7777}
            self.cgid("Tamrielx0000y0000.cgid")
        self.owned = {4242}
        self.script = [hang]
        report = self.go(budget_seconds=900, stall_seconds=10000)
        self.fallback_asserts(report)
        self.assertEqual([{4242}], self.stopped)
        self.assertIn(7777, self.running)
        self.assertEqual("UNOWNED_SKYRIM_PROCESS", report["blocker"])
        self.assertEqual([7777], report["unowned_pids"])

    def test_unproven_pid_is_never_terminated(self):
        def hang():
            self.running = {7777}
        self.owned = set()
        self.script = [hang]
        report = self.go(budget_seconds=900, stall_seconds=10000)
        self.fallback_asserts(report)
        self.assertEqual([], self.stopped)
        self.assertIn(7777, self.running)

    def test_stranded_mo2_started_by_launch_is_cleaned_up(self):
        # review r1 blocker 4: only the MO2 instance launch() recorded may be stopped
        def boom():
            self.mo2_alive = True
            self.mo2_pid = 5150
            raise modops.ModopsError("[launch] SkyrimSE.exe not observed")

        def finish():
            self.cgid("Tamrielx0000y0000.cgid")
            self.trigger.unlink()
        self.script = [boom, finish]
        report = self.go()
        self.assertEqual("GENERATED", report["state"])
        self.assertEqual([{5150}], self.mo2_stopped)

    def test_stranded_unowned_mo2_gives_explicit_blocker(self):
        def boom():
            self.mo2_alive = True  # some MO2 we cannot prove we started
            raise modops.ModopsError("[launch] SkyrimSE.exe not observed")
        self.script = [boom]
        report = self.go()
        self.fallback_asserts(report)
        self.assertEqual("MO2_STILL_RUNNING", report["blocker"])
        self.assertFalse(report["retry_ready"])
        self.assertEqual([], self.mo2_stopped)

    def test_timeout_writes_live_grass_fallback(self):
        def hang():
            self.running = {4242}
            self.cgid("Tamrielx0000y0000.cgid")
        self.script = [hang] * 20
        report = self.go(budget_seconds=900, stall_seconds=10000)
        self.assertEqual(("FALLBACK_LIVE_GRASS", "FALLBACK"), (report["state"], report["status"]))
        self.assertIn("budget", report["reason"])
        self.assertEqual("false", ngio._ini_value(self.ctx, *ngio.CONSUMER))
        self.assertEqual("false", ngio._ini_value(self.ctx, "GrassConfig", "Only-load-from-cache"))
        self.assertEqual("true", ngio._ini_value(self.ctx, "GrassConfig", "Load-from-BSA"))
        self.assertFalse(self.trigger.exists())
        self.assertEqual([{4242}], self.stopped)

    def test_stall_restarts_then_restart_limit_falls_back(self):
        def hang():
            self.running = {4242}
            self.cgid(f"Tamrielx{self.launches:04}y0000.cgid")
        self.script = [hang] * 10
        report = self.go(stall_seconds=60, max_restarts=2, budget_seconds=10 ** 6)
        self.assertEqual("FALLBACK_LIVE_GRASS", report["state"])
        self.assertEqual(3, self.launches)
        self.assertEqual("false", ngio._ini_value(self.ctx, *ngio.CONSUMER))

    def test_boot_failures_without_cache_fall_back(self):
        def boom():
            raise modops.ModopsError("[launch] SkyrimSE.exe exited during 60 s boot check")
        self.script = [boom, boom]
        report = self.go()
        self.assertEqual("FALLBACK_LIVE_GRASS", report["state"])
        self.assertIn("inconclusive", report["reason"])
        self.assertFalse(self.trigger.exists())

    def test_only_worlds_restored_and_stored_under_separate_key(self):
        def finish():
            self.cgid("WhiterunWorldx0000y0000.cgid")
            self.trigger.unlink()
        self.script = [finish]
        report = self.go(only_worlds=["WhiterunWorld"])
        self.assertEqual("GENERATED", report["state"])
        self.assertEqual("", ngio._ini_value(self.ctx, *ngio.ONLY_WORLDS))
        self.assertNotIn("WhiterunWorld", self.ini_path.read_text(encoding="utf-8"))
        text = self.ini_path.read_text(encoding="utf-8")
        self.assertEqual(INI.count(chr(10)), text.count(chr(10)))
        self.assertNotIn(ngio.fingerprint(self.ctx) + "/", report["stored"].replace("\\", "/") + "/")

    def test_malformed_local_cache_is_preserved_and_good_cache_claimed(self):
        # review r2 blocker 1
        self.seed_store()
        self.cgid("Broken.cgid", b"")
        report = self.go()
        self.assertEqual(("CACHE_CLAIMED", "VERIFIED"), (report["state"], report["status"]))
        self.assertEqual(2, len(ngio.cgid_files(self.grass)))
        previous = Path(report["previous"])
        self.assertEqual(b"", (previous / "Broken.cgid").read_bytes())
        self.assertEqual(0, self.launches)

    def test_deadline_with_owned_mo2_goes_through_cleanup(self):
        # review r2 blocker 2
        def hang():
            self.running = {4242}
            self.mo2_alive = True
            self.mo2_pid = 5150
            self.cgid("Tamrielx0000y0000.cgid")
        self.script = [hang]
        report = self.go(budget_seconds=900, stall_seconds=10000)
        self.fallback_asserts(report)
        self.assertIn("budget", report["reason"])
        self.assertEqual([{4242}], self.stopped)
        self.assertEqual([{5150}], self.mo2_stopped)
        self.assertFalse(self.mo2_alive)

    def test_deadline_with_unprovable_mo2_blocks_retry(self):
        def hang():
            self.running = {4242}
            self.mo2_alive = True
        self.script = [hang]
        report = self.go(budget_seconds=900, stall_seconds=10000)
        self.assertEqual("MO2_STILL_RUNNING", report["blocker"])
        self.assertFalse(report["retry_ready"])
        self.assertEqual([], self.mo2_stopped)

    def test_unmanaged_concurrent_launch_pid_is_never_terminated(self):
        # review r2 blocker 3: game_pids alone (unmanaged observation) proves nothing
        self.ctx._last_game_launch = {"game_pids": [7777], "mo2_pid": None}
        self.assertEqual(set(), ngio._default_owned_game(self.ctx))

        def hang():
            self.running = {7777}
        self.script = [hang]
        stopped = []
        report = ngio.ngio_runtime(
            self.ctx, execute=True, launcher=self.launcher, idle=lambda c: None,
            skyrim_pids=lambda: set(self.running), stop=lambda p: stopped.append(set(p)),
            mo2_running=lambda: False, frozen=lambda c, s: False,
            clock=self.clock, sleep=self.clock.sleep, budget_seconds=900, stall_seconds=10000,
            poll_seconds=30)
        self.assertEqual([], stopped)
        self.assertEqual("UNOWNED_SKYRIM_PROCESS", report["blocker"])
        self.assertEqual([7777], report["unowned_pids"])
        self.ctx._last_game_launch = {"game_pids": [7777], "owned_game_pids": [7777]}
        self.assertEqual({7777}, ngio._default_owned_game(self.ctx))

    def test_fallback_write_failure_is_unsafe_not_fallback(self):
        # review r2 blocker 4
        real = ngio._write_ini
        calls = {"n": 0}

        def deny(ctx, changes, snapshot):
            calls["n"] += 1
            if calls["n"] > 1:  # let the initial consumer-enable write through
                raise PermissionError("denied")
            return real(ctx, changes, snapshot)
        self.script = [lambda: None, lambda: None]
        ngio._write_ini = deny
        try:
            report = self.go()
        finally:
            ngio._write_ini = real
        self.assertEqual(("FALLBACK_UNSAFE", "BLOCKED"), (report["state"], report["status"]))
        self.assertEqual("FALLBACK_NOT_APPLIED", report["blocker"])
        self.assertFalse(report["retry_ready"])
        self.assertIn("PermissionError", report["write_error"])
        self.assertIn("Load-from-BSA", report["unverified_flags"])
        self.assertFalse(self.trigger.exists())

    def test_fallback_partial_write_is_read_back(self):
        real = ngio._write_ini
        calls = {"n": 0}

        def partial(ctx, changes, snapshot):
            calls["n"] += 1
            if calls["n"] > 1:
                changes = [c for c in changes if c[1] != "Load-from-BSA"]
            return real(ctx, changes, snapshot)
        self.script = [lambda: None, lambda: None]
        ngio._write_ini = partial
        try:
            report = self.go()
        finally:
            ngio._write_ini = real
        self.assertEqual("FALLBACK_UNSAFE", report["state"])
        self.assertEqual(["Load-from-BSA"], report["unverified_flags"])


if __name__ == "__main__":
    unittest.main()
