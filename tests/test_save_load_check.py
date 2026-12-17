"""Offline save/load verification: no MO2, Skyrim, Windows input or real game files."""
import argparse, base64, hashlib, json, os, statistics, tempfile, time, unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, modops
import modops_worldqa as wq

def _wf(p, data=b"owner"):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p

class FakeClock:
    def __init__(self): self.now, self.base, self.sleeps, self.on_advance = 0.0, time.time(), [], None
    monotonic = lambda self: self.now
    epoch = lambda self: self.base + self.now
    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds
        if self.on_advance is not None: self.on_advance()

class FakeConsole:
    """Reconstruct the exact text from guarded scan-code calls, not clipboard text."""
    def __init__(self, ess, clock, *, make_save=True, lose_at=None):
        self.ess, self.clock, self.make_save, self.lose_at = ess, clock, make_save, lose_at
        self.sent, self.pid, self.commands, self.keys, self.buffer = 0, 4242, [], [], []
        self.in_console = self.close_blocked = self.load_keeps_console = self.ready_for_load = self.gray_panel = False
        self.delayed_save_seconds, self.pending_save_at = 0, None
    def _write_save(self):
        _wf(self.ess, b"save contents" * 4000)
        _wf(self.ess.parent / (wq.QA_SAVE_NAME + ".skse"), b"cosave")
        stamp = self.clock.epoch() + 0.5
        for ext in (".ess", ".skse"): os.utime(self.ess.parent / (wq.QA_SAVE_NAME + ext), (stamp, stamp))
    def finish_pending_save(self):
        if self.pending_save_at is not None and self.clock.now >= self.pending_save_at:
            self.pending_save_at = None
            self._write_save()
    def guard(self):
        if {"after_open": self.in_console, "after_save_enter": bool(self.commands and self.commands[-1] == "save " + wq.QA_SAVE_NAME), "save": not self.commands, "load": self.ready_for_load and not self.in_console}.get(self.lose_at):
            raise wq.ForegroundLost(f"Skyrim focus lost ({self.lose_at})")
    def key(self, name, hold_ms=80):
        self.guard()
        self.sent += 1
        self.keys.append(name)
        if name == "Grave":
            if not (self.close_blocked and self.in_console and self.commands): self.in_console = not self.in_console
        elif name == "Enter":
            cmd = "".join(self.buffer)
            self.commands, self.buffer = self.commands + [cmd], []
            if cmd == "load " + wq.QA_SAVE_NAME and not self.load_keeps_console: self.in_console = False
            if cmd == "save " + wq.QA_SAVE_NAME and self.make_save:
                if self.delayed_save_seconds: self.pending_save_at = self.clock.now + self.delayed_save_seconds
                else: self._write_save()
        else: self.buffer.append(" " if name == "Space" else name.lower())
    def chord(self, names, hold_ms):
        self.guard()
        self.sent += len(names)
        self.buffer.append("_" if names[-1] == "Minus" else names[-1].upper())

def sample_frame(label, *, console=False, night=False, gray_panel=False):
    """Synthetic 16x9 world: moving when closed, paused for a console."""
    cells = [12.5 + (i % 16) * 0.5 if night else 35.0 + (i % 16) * 2.0 for i in range(144)]
    if label.endswith("console-before-motion") and not console: cells = [v + (4.0 if i % 2 == 0 else 0.0) for i, v in enumerate(cells)]
    if console:
        op = 8.0 if night else 18.0
        cells = [(0.5 * v + 20.0) if gray_panel and i >= 80 else max(0.0, v - op) if i >= 80 else v for i, v in enumerate(cells)]
    if label == "save-check-post-20s": cells = [v + 1.0 for v in cells]
    return {"path": f"fake/{label}.png", "image": {"mean_luma": round(sum(cells) / len(cells), 2), "spread_luma": 5.0 if night else 30.0, "grid_size": [16, 9], "grid": cells}}

_REAL_SAVE_FRAMES = {
    "post17": "JyIcJxMTExYTDg4PEhsfHx8dEQ0PCAUGBAUSHA8RGyEaHRQGExkRCAsZLkg0ISUUKSIWDiIlOyUvNTYsIyoxOC0nGRoZFQ4lOS07NBEvJUc3KBUYCwwOKi46OSoYLB4QJiwUFA4VHhcyHiAdCAwiKCojFRAdJRkbIxctLQ0NHS4xMSUpKi4tHTYqNyshERYj",
    "after17": "JjMhGgoJCw0ICAUGBwwQECwvCgYHBAICAgIIDwYGDRANEwwECQ0LBQYNFycaDxIJGRIMDBcYIBQZGxsVDxQYHRgSDxMSDAYTHRYcGQYWESYZEgwNBQcJGBYcGxMKFg4HERILCQYOFA4YDQ4NAgUQFBIOCAYMFRIREAoWFQUFDhcVFA8SEhccEhwTGhMOBgkQ",
    "open17": "HhwZHg0MDQ8LCQcICA4SEhUYDQkJBQQEAgMJDwcIEBMRGA8FCw4LBQYOGiodEhUMHhYODRkaIhUbHh4ZExgcIR4WEhYWEAgXITQhHQkaFSwSDAkJBAUEEhATEw4IEQwEDQQCAgEDBAMFAwMCAAEDBBYDAgECBAMDAwIEBAEBAwQEBAMDAwQFAwUEBQQDAQID",
    "typed17": "HxwZHg0MDhALCQcICQ4SExUYDQkKBQQEAgMJDwcIEBMSGA8GCw4LBQYOGiodEhUMHhYODRkaIxUbHh8ZExgcIR4WExYWEAgXITQhHgkbFSwSDQoJBAUEEhATFA4IEQwEDQQCAgEDBAMFAwMCAAEDBBYDAgECBAMDAwIEBAEBAwQEBAMDAwQFAwUEBQQDAQID",
    "open16": "DRMTDgwQFhQcEhYQFxQeHg0NDQ0LEAwVHhITEhUZGBYODhEQCgwYEhkWIRgPIB8fDREPEAgOAh0QAxMUDhIUGwwOEA0JIkgBKSkNFBAVHSQJCQoFBAIBAQEDDAgMEQsOHQECAQEBAgQEBAMDAgMDAhoCAgEBAQIEBAQDBAQCAQIBAgICAgECBAUFBAMCAQIC",
    "typed16": "DRMTDgwQFhQcExYRGBQfHg0NDQ0LEAwVHhIUEhYaGBYODhEQCgwZEhkXIhkPIR8gDREPEAgPAh0QAxMUDxIVGwwOEA0JIkgBKSkNFBAVHSQJCQoFBAIBAQEDDAgMEQwOHQECAQEBAgQEBAMDAgMDAhoCAgEBAQIEBAQDBAQDAQIBAgICAgECBAUFBAMCAQIC",
}

def real_save_frame(label):
    grid = list(base64.b64decode(_REAL_SAVE_FRAMES[label]))
    assert len(grid) == 144, (label, len(grid))
    return {"path": f"offline-real-grid/{label}.png", "image": {"grid_size": [16, 9], "grid": grid, "mean_luma": statistics.mean(grid), "spread_luma": statistics.pstdev(grid)}}

def _mod_grid(frame, fn):
    img = frame["image"]
    img["grid"] = [fn(i, v) for i, v in enumerate(img["grid"])]
    img["mean_luma"] = round(sum(img["grid"]) / len(img["grid"]), 2)
    return frame

water_like_frame = lambda frame: _mod_grid(frame, lambda i, v: v + 4.8 + (3.4 if i // 16 < 4 else -3.4 if i // 16 < 8 else 0.0))
panel_overlay_frame = lambda frame: _mod_grid(frame, lambda i, v: max(0.0, v - 30.0) if i // 16 >= 5 else v)

class SaveLoadOffline(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="save-check-")
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.ctx = SimpleNamespace(ini=root / "MyGames", mo2=root / "MO2", profile_dir=root / "MO2" / "profiles" / "Smoke")
        self.run_dir = self.ctx.profile_dir / "modops-worldqa" / "20261116-120000"
        crash_env = mock.patch.dict(os.environ, {"MODOPS_CRASH_DIR": str(root / "CrashLogs")})
        self.addCleanup(crash_env.stop)
        crash_env.start()
        self.clock = FakeClock()
        self.ess = self.ctx.profile_dir / "saves" / (wq.QA_SAVE_NAME + ".ess")
        self.sender = FakeConsole(self.ess, self.clock)
        self.clock.on_advance = self.sender.finish_pending_save
        self.frames, self.night = [], False
        self.__dict__.pop("capture", None)
    def capture(self, label):
        self.frames.append(label)
        if label == "save-check-before-load": self.sender.ready_for_load = True
        return sample_frame(label, console=self.sender.in_console, night=self.night, gray_panel=self.sender.gray_panel)
    def _patch_capture(self, fn):
        orig = self.capture
        self.capture = lambda label: fn(label, orig)
        return orig
    closed_world_reference = lambda self: {"source": "world_qa_final", "pid": 4242, "frame": sample_frame("world-qa-final", night=self.night), "sent_at_checkpoint": self.sender.sent, "world_qa_passed": True, "walk_checks": {k: True for k in wq.CONSOLE_REQUIRED_WALK_CHECKS}}
    load_crashes = lambda self: "load " + wq.QA_SAVE_NAME in self.sender.commands
    def run_check(self, *, signal=True, **kwargs):
        for k, v in (("closed_world_reference", self.closed_world_reference()), ("health_check", lambda: False), ("process_alive", lambda: True), ("run_dir", self.run_dir), ("launched_at", self.clock.base - 60)): kwargs.setdefault(k, v)
        return wq.run_save_load_check(self.ctx, self.sender, 4242, window_state=lambda: {"source": "IsHungAppWindow", "window_found": True, "hung": False}, capture=self.capture, cpu_seconds=lambda: 100 + self.clock.now,
                                      load_signal=lambda _at: {"burst_lines": 30, "followup_delay": 20} if (signal and self.clock.now >= 6) else None, clock=self.clock.monotonic, sleep=self.clock.sleep, epoch=self.clock.epoch, save_timeout=8, load_timeout=8, post_seconds=20, **kwargs)
    def _fresh(self, patch=None, setup=None, **kw):
        self.setUp()
        if setup: setup()
        if patch: self._patch_capture(patch)
        return self.run_check(**kw)
    def test_pass_and_console_evidence_timings(self):
        other = _wf(self.ess.parent / "MyRealSave.ess", b"untouched")
        res = self.run_check()
        self.assertEqual(("PASS", "SAVE_RELOAD_VERIFIED", ["save " + wq.QA_SAVE_NAME, "load " + wq.QA_SAVE_NAME], "papyrus_activity", b"untouched", 2), (res["status"], res["reason"], self.sender.commands, res["load_signal"]["source"], other.read_bytes(), len(res["cleanup"]["removed"])), res)
        self.assertTrue(res["size"] > 0 and res["timings"]["save_s"] >= 2 and res["timings"]["post_load_s"] >= 20 and "after-load" in res["screenshot_after_load"]["path"] and not (self.ess.exists() or self.ess.with_suffix(".skse").exists() or "crash_evidence" in res or (self.run_dir / "save-check-crash").exists()))
        for verb in ("save", "load"):
            ev = res["commands"][verb]
            self.assertEqual(("SENT", "COMMAND_SUBMITTED", "darkening"), (ev["status"], ev["reason"], ev["console_open_proof"]["direction"]))
            for step in ("before", "open", "typed", "after_enter"): self.assertTrue(ev["screenshots"][step] == f"fake/save-check-{verb}-console-{step.replace('_', '-')}.png" and step + "_capture_s" in ev["timings"])
            self.assertTrue(ev["open_grid_delta"] >= ev["console_open_proof"]["threshold"] and ev["open_signed_grid_delta"] < 0 and ev["timings"]["open_settle_s"] >= 0.6 and ev["timings"]["after_enter_settle_s"] >= 1.0 and all(k in ev["timings"] for k in ("open_key_s", "enter_key_s", "total_s")) and ev["timings"]["typing_s"] >= 0.04 * (len(verb + " " + wq.QA_SAVE_NAME) - 1) - 0.001)
            if verb == "save": self.assertTrue(ev["close_strategy"] == "guarded_grave_verified" and ev["console_close_proof"]["closed"] and "closed" in ev["screenshots"] and "close_key_s" in ev["timings"] and "close_settle_s" in ev["timings"])
            else: self.assertTrue(ev["close_strategy"] == "load_auto_close_verify_after_world" and "close_key_s" not in ev["timings"] and ev["console_close_proof"]["after_load"]["closed"] and ev["console_close_proof"]["post_20s"]["closed"])
        self.assertTrue("save-check-save-console-typed" in self.frames and "save-check-load-console-after-enter" in self.frames)
    def test_immediate_load_enter_refusal_variants(self):
        for kw in ({"process_exits": True}, {}, {"process_exits": True, "copy_fails": True}):
            with self.subTest(**kw):
                self.setUp()
                process_exits, copy_fails = kw.get("process_exits", False), kw.get("copy_fails", False)
                owner, orig_guard = _wf(self.ess.parent / "OwnerSave.ess", b"owner save"), self.sender.guard
                self.sender.guard = lambda: (_ for _ in ()).throw(wq.ForegroundLost("game exited" if process_exits else "focus lost")) if self.load_crashes() else orig_guard()
                with mock.patch.object(wq.shutil, "copyfileobj", wraps=wq.shutil.copyfileobj) as copier:
                    if copy_fails: copier.side_effect = OSError("evidence copy failed")
                    res = self.run_check(process_alive=lambda: not (process_exits and self.load_crashes()))
                load = res["commands"]["load"]
                self.assertTrue(load["enter_attempted"] and load["enter_sent"] and (load["status"], res["status"], owner.read_bytes()) == ("REFUSED_FOREGROUND", "UNVERIFIED", b"owner save"))
                if copy_fails: self.assertEqual(("QA_SAVE_CLEANUP_UNCERTAIN", "LOAD_INPUT_REFUSED_FOREGROUND", "UNCERTAIN", [], b"save contents" * 4000, b"cosave"), (res["reason"], res["cleanup"]["prior_reason"], res["crash_evidence"]["status"], res["cleanup"]["removed"], self.ess.read_bytes(), self.ess.with_suffix(".skse").read_bytes()))
                else:
                    recs = res["crash_evidence"]["files"]
                    self.assertEqual(("LOAD_INPUT_REFUSED_FOREGROUND", "VERIFIED", {str(self.ess), str(self.ess.with_suffix(".skse"))}), (res["reason"], res["crash_evidence"]["status"], {r["source"] for r in recs}))
                    self.assertTrue(all(r["verified"] and r["source_sha256"] == r["copy_sha256"] == hashlib.sha256(Path(r["copy"]).read_bytes()).hexdigest() for r in recs) and not (self.ess.exists() or self.ess.with_suffix(".skse").exists()))
    def test_load_crash_copy_failures_and_evidence_guards(self):
        owners = [_wf(self.ess.parent / n, b"owner data") for n in ("MyRealSave.ess", "MyRealSave.skse", wq.QA_SAVE_NAME + "2.ess", wq.QA_SAVE_NAME + ".ess.bak", wq.QA_SAVE_NAME + ".skse.bak", "ModOpsQA_SaveCheck.ess")] + [_wf(self.ctx.profile_dir / "save-backups" / (wq.QA_SAVE_NAME + ".ess"), b"owner data")]
        logs = [(self.ctx.ini / "SKSE" / "crash-old.log", -90, b"previous launch"), (self.ctx.ini / "SKSE" / "crash-first.log", -40, b"first log"), (self.ctx.mo2 / "overwrite" / "SKSE" / "crash-newest.log", -20, b"newest launch crash")]
        for path, delta, data in logs: os.utime(_wf(path, data), (self.clock.base + delta,) * 2)
        res = self.run_check(health_check=self.load_crashes)
        ev, directory = res["crash_evidence"], self.run_dir / "save-check-crash"
        self.assertEqual(("FAIL", "GAME_HEALTH_FAILED_DURING_LOAD", "VERIFIED", str(directory), "VERIFIED", {self.ess.name, self.ess.with_suffix(".skse").name, logs[-1][0].name}), (res["status"], res["reason"], ev["status"], ev["directory"], res["cleanup"]["status"], {p.name for p in directory.iterdir()}))
        expected = {str(self.ess): b"save contents" * 4000, str(self.ess.with_suffix(".skse")): b"cosave", str(logs[-1][0]): logs[-1][2]}
        for r in ev["files"]:
            c, d = expected[r["source"]], hashlib.sha256(expected[r["source"]]).hexdigest()
            self.assertEqual((True, len(c), d, d, c, float, int), (r["verified"], r["size"], r["source_sha256"], r["copy_sha256"], Path(r["copy"]).read_bytes(), type(r["mtime"]), type(r["mtime_ns"])))
        self.assertTrue(not self.ess.exists() and not self.ess.with_suffix(".skse").exists() and all(p.read_bytes() == b"owner data" for p in owners) and all(p.read_bytes() == data for p, _, data in logs))
        self.setUp()
        orig_hash = wq.hash_file
        with mock.patch.object(wq, "hash_file", side_effect=lambda p: "0" * 64 if Path(p).parent.name == "save-check-crash" and Path(p).suffix == ".skse" else orig_hash(p)): r1 = self.run_check(health_check=self.load_crashes)
        cosave = next(r for r in r1["crash_evidence"]["files"] if r["source"].endswith(".skse"))
        self.assertEqual(("UNVERIFIED", "QA_SAVE_CLEANUP_UNCERTAIN", "UNCERTAIN", "GAME_HEALTH_FAILED_DURING_LOAD", [], b"save contents" * 4000, b"cosave", "UNCERTAIN"), (r1["status"], r1["reason"], r1["cleanup"]["status"], r1["cleanup"]["prior_reason"], r1["cleanup"]["removed"], self.ess.read_bytes(), self.ess.with_suffix(".skse").read_bytes(), r1["crash_evidence"]["status"]))
        self.assertTrue(not cosave["verified"] and cosave["source_sha256"] == hashlib.sha256(b"cosave").hexdigest() != cosave["copy_sha256"])
        self.setUp()
        with mock.patch.object(wq.shutil, "copyfileobj", side_effect=OSError("copy refused")): r2 = self.run_check(health_check=self.load_crashes)
        self.assertTrue((r2["reason"], r2["cleanup"]["removed"]) == ("QA_SAVE_CLEANUP_UNCERTAIN", []) and self.ess.exists() and self.ess.with_suffix(".skse").exists() and all(not r["verified"] and "copy refused" in r["error"] for r in r2["crash_evidence"]["files"]))
        self.setUp()
        def changing_cosave():
            if self.load_crashes():
                c = self.ess.with_suffix(".skse")
                c.write_bytes(c.read_bytes() + b"still writing")
                os.utime(c, (self.clock.epoch() + 0.5,) * 2)
        self.clock.on_advance = changing_cosave
        r3 = self.run_check(health_check=self.load_crashes)
        cosave_p = self.ess.with_suffix(".skse")
        self.assertTrue(r3["reason"] == "QA_SAVE_CLEANUP_UNCERTAIN" and self.ess.exists() and cosave_p.exists() and not (self.run_dir / "save-check-crash" / cosave_p.name).exists() and "stable observation" in next(r for r in r3["crash_evidence"]["files"] if r["source"] == str(cosave_p))["error"])
        r4 = self._fresh(health_check=lambda: (self.ess.write_bytes(b"changed after stable observation"), True)[1] if self.load_crashes() else False)
        self.assertEqual(("QA_SAVE_CLEANUP_UNCERTAIN", b"changed after stable observation", False), (r4["reason"], self.ess.read_bytes(), (self.run_dir / "save-check-crash" / self.ess.name).exists()))
        self.setUp()
        existing = _wf(self.run_dir / "save-check-crash" / self.ess.name, b"earlier evidence")
        r5 = self.run_check(health_check=self.load_crashes)
        self.assertEqual(("QA_SAVE_CLEANUP_UNCERTAIN", b"earlier evidence", True, True), (r5["reason"], existing.read_bytes(), self.ess.exists(), self.ess.with_suffix(".skse").exists()))
        self.setUp()
        old = _wf(self.ctx.ini / "SKSE" / "crash-old.log", b"previous launch")
        os.utime(old, (self.clock.base - 120,) * 2)
        r6 = self.run_check(health_check=self.load_crashes)
        self.assertEqual(("GAME_HEALTH_FAILED_DURING_LOAD", None, b"previous launch", False), (r6["reason"], r6["crash_evidence"]["crash_log"], old.read_bytes(), (self.run_dir / "save-check-crash" / old.name).exists()))
        self.setUp()
        owner, probe = _wf(self.ctx.ini / "owner.skse", b"owner co-save"), self.ctx.ini / "symlink-probe"
        try: probe.symlink_to(owner)
        except OSError as exc: self.skipTest(f"symlinks unavailable: {exc}")
        probe.unlink()
        orig_key, cosave_s = self.sender.key, self.ess.with_suffix(".skse")
        self.sender.key = lambda name, h=80: (orig_key(name, h), (cosave_s.unlink(), cosave_s.symlink_to(owner)) if name == "Enter" and self.load_crashes() else None)
        r7 = self.run_check(health_check=self.load_crashes)
        rec7 = next(r for r in r7["crash_evidence"]["files"] if r["source"] == str(cosave_s))
        self.assertTrue(r7["reason"] == "QA_SAVE_CLEANUP_UNCERTAIN" and cosave_s.is_symlink() and self.ess.exists() and not (self.run_dir / "save-check-crash" / cosave_s.name).exists() and owner.read_bytes() == b"owner co-save" and not rec7["verified"] and rec7["source_sha256"] is None and "symlink preserved" in rec7["error"])
    def test_console_open_night_gray_and_noise_tolerance_cases(self):
        r1 = self._fresh(lambda l, o: sample_frame("save-check-save-console-before") if l.endswith(("console-open", "console-open-paused")) else o(l))
        ev1 = r1["commands"]["save"]
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_NOT_OPEN", "REFUSED", "CONSOLE_NOT_OPEN", 0.0, 1, [], False, False), (r1["status"], r1["reason"], ev1["status"], ev1["reason"], ev1["open_grid_delta"], self.sender.sent, self.sender.commands, "typed" in ev1["screenshots"], self.ess.exists()))
        for night, gray in ((False, False), (True, True)):
            r2 = self._fresh(setup=lambda n=night, g=gray: (setattr(self, "night", n), setattr(self.sender, "gray_panel", g), setattr(self.sender, "in_console", True)))
            if night: self.assertLess(sum(a - b for a, b in zip(sample_frame("c", console=False, night=True)["image"]["grid"], sample_frame("o", console=True, night=True, gray_panel=True)["image"]["grid"])) / 144, -1.5)
            ev2 = r2["commands"]["save"]
            self.assertTrue((r2["status"], r2["reason"], ev2["before_world_proof"]["verified"], self.sender.keys, self.sender.commands, self.ess.exists()) == ("UNVERIFIED", "SAVE_INPUT_CONSOLE_STATE_UNCERTAIN", False, [], [], False) and ev2["before_world_proof"]["grid_delta"] > 1.5)
        r_g = self._fresh(setup=lambda: (setattr(self, "night", True), setattr(self.sender, "gray_panel", True)))
        ev_g = r_g["commands"]["save"]
        self.assertTrue((r_g["status"], ev_g["console_open_proof"]["direction"], ev_g["before_world_proof"]["verified"], ev_g["console_open_proof"]["reason"], ev_g["console_close_proof"]["closed"]) == ("PASS", "brightening", True, "OPEN_PROOF", True) and ev_g["open_signed_grid_delta"] > 0, r_g)
        r0 = self._fresh()
        p0 = r0["commands"]["save"]["before_world_proof"]
        self.assertEqual(("PASS", True, 0.0, 1.0, "world_qa_final", "CLOSED_WORLD_REFERENCE_MATCH", False, ["save " + wq.QA_SAVE_NAME, "load " + wq.QA_SAVE_NAME]), (r0["status"], p0["verified"], p0["grid_delta"], p0["grid_correlation"], p0["source"], p0["reason"], "before_motion" in r0["commands"]["save"]["screenshots"], self.sender.commands))
        for delta, proof_key, extra in ((0.48, "before_world_proof", False), (0.558, "before_closed_world_proof", True)):
            with self.subTest(delta=delta):
                res = self._fresh(lambda l, o, d=delta: (f := o(l), f["image"].update(grid=[v + d for v in f["image"]["grid"]], mean_luma=f["image"]["mean_luma"] + d), f)[0] if l == "save-check-save-console-before" else o(l))
                proof = res["commands"]["save"][proof_key]
                self.assertTrue((res["status"], proof["verified"], proof["grid_delta"]) == ("PASS", True, delta) and proof["grid_correlation"] >= 0.9, res)
                if extra: self.assertEqual(3, self.sender.keys.count("Grave"))
    _mirror_before_load = lambda self: self._patch_capture(lambda l, o: (f := o(l), f["image"].__setitem__("grid", [v for r in range(9) for v in reversed(f["image"]["grid"][r * 16:r * 16 + 16])]), f)[0] if l == "save-check-before-load" else o(l))
    def _mirror_before_save(self, native_world):
        ref = self.closed_world_reference()
        g = ref["frame"]["image"]["grid"]
        ref["frame"]["image"]["grid"] = [v for r in range(9) for v in reversed(g[r * 16:r * 16 + 16])]
        if native_world is not None: ref["native_world"] = native_world
        return self.run_check(closed_world_reference=ref)
    def test_flowing_river_and_moving_actor_native_world_gates(self):
        r1 = self._fresh(lambda l, o: water_like_frame(o(l)) if l == "save-check-save-console-before" else o(l))
        p1 = r1["commands"]["save"]["before_closed_world_proof"]
        self.assertTrue((r1["status"], p1["verified"], p1["min_correlation"], p1["reason"], "max_delta" in p1, self.sender.commands) == ("PASS", True, 0.85, "CLOSED_WORLD_REFERENCE_MATCH", False, ["save " + wq.QA_SAVE_NAME, "load " + wq.QA_SAVE_NAME]) and 0.93 <= p1["grid_correlation"] <= 0.96, p1)
        self.assertAlmostEqual(4.8, p1["grid_delta"], places=3)
        r2 = self._fresh(lambda l, o: water_like_frame(o(l)) if l in ("save-check-before-load", "save-check-load-console-before") else o(l))
        p2 = r2["preload_closed_world_proof"]
        self.assertTrue((r2["status"], p2["verified"], r2["commands"]["load"]["before_world_proof"]["verified"], self.sender.keys.count("Grave")) == ("PASS", True, True, 3) and 0.93 < p2["grid_correlation"] < 0.96, p2)
        self.assertAlmostEqual(4.8, p2["grid_delta"], places=3)
        r3 = self._fresh(setup=self._mirror_before_load, post_load_state=mock.Mock(return_value=self.postload_native_state()))
        p3 = r3["preload_closed_world_proof"]
        self.assertTrue(p3["grid_correlation"] < wq.CONSOLE_CLOSED_MATCH_MIN_CORR and p3["verified"] and p3["panel_absent"] and p3["native_world_observed"] and r3["status"] == "PASS", p3)
        self.setUp()
        r4 = self._mirror_before_save(lambda: True)
        p4 = r4["commands"]["save"]["before_closed_world_proof"]
        self.assertTrue(p4["grid_correlation"] < wq.CONSOLE_CLOSED_MATCH_MIN_CORR and p4["verified"] and p4["panel_absent"] and p4["native_world_observed"] and r4["status"] == "PASS", p4)
        for nw in (None, lambda: False):
            with self.subTest(native_world=nw):
                self.setUp()
                res = self._mirror_before_save(nw)
                self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_STATE_UNCERTAIN", [], []), (res["status"], res["reason"], self.sender.keys, self.sender.commands))
    def test_panel_absent_near_black_overlay_drift_and_walk_gate_refusals(self):
        self._patch_capture(lambda l, o: (f := o(l), f["image"].update(grid=[v * 0.1 for v in f["image"]["grid"]], mean_luma=round(sum(v * 0.1 for v in f["image"]["grid"]) / 144, 2)), f)[0] if l == "save-check-save-console-before" else o(l))
        r = self._mirror_before_save(lambda: True)
        p = r["commands"]["save"]["before_closed_world_proof"]
        self.assertTrue(p["panel_absent"] and p["native_world_observed"] and not p["frame_not_black"] and not p["verified"] and (r["status"], r["reason"], self.sender.keys) == ("UNVERIFIED", "SAVE_INPUT_CONSOLE_STATE_UNCERTAIN", []), p)
        for probe in (mock.Mock(return_value=self.postload_native_state(menu_blocked=True)), None, mock.Mock(side_effect=wq.NativeQAError("no state"))):
            with self.subTest(probe=probe):
                res = self._fresh(setup=self._mirror_before_load, post_load_state=probe)
                self.assertEqual(("UNVERIFIED", "LOAD_INPUT_CONSOLE_STATE_UNCERTAIN", False, ["save " + wq.QA_SAVE_NAME], 2), (res["status"], res["reason"], res["preload_closed_world_proof"]["native_world_observed"], self.sender.commands, self.sender.keys.count("Grave")))
        r1 = self._fresh(lambda l, o: panel_overlay_frame(o(l)) if l == "save-check-save-console-before" else o(l))
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_STATE_UNCERTAIN", [], []), (r1["status"], r1["reason"], self.sender.keys, self.sender.commands))
        for key in ("before_closed_world_proof", "before_world_proof"): self.assertTrue(not r1["commands"]["save"][key]["verified"] and r1["commands"]["save"][key]["grid_correlation"] < wq.CONSOLE_CLOSED_MATCH_MIN_CORR and r1["commands"]["save"][key]["grid_delta"] > 1.5)
        r2 = self._fresh(lambda l, o: (setattr(self.sender, "sent", self.sender.sent + 1), o(l))[1] if l == "save-check-before-load" else o(l))
        self.assertEqual(("UNVERIFIED", "LOAD_INPUT_CONSOLE_STATE_UNCERTAIN", False, ["save " + wq.QA_SAVE_NAME], 2, False), (r2["status"], r2["reason"], r2["preload_closed_world_proof"]["verified"], self.sender.commands, self.sender.keys.count("Grave"), self.ess.exists()))
        r3 = self._fresh(lambda l, o: {**o(l), "image": {**o(l)["image"], "grid": [v + (-1.4 if i % 2 else 1.4) for i, v in enumerate(o(l)["image"]["grid"])]}} if l == "save-check-save-console-before" else o(l), setup=lambda: setattr(self, "night", True))
        p3 = r3["commands"]["save"]["before_world_proof"]
        self.assertTrue(p3["grid_delta"] <= 1.5 and p3["grid_correlation"] < wq.CONSOLE_CLOSED_MATCH_MIN_CORR and (r3["status"], r3["reason"], self.sender.keys) == ("UNVERIFIED", "SAVE_INPUT_CONSOLE_STATE_UNCERTAIN", []))
        for gate in wq.CONSOLE_REQUIRED_WALK_CHECKS:
            with self.subTest(gate=gate):
                ref = self.closed_world_reference()
                ref["walk_checks"][gate] = False
                res = self.run_check(closed_world_reference=ref)
                self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_STATE_UNCERTAIN", False, []), (res["status"], res["reason"], res["commands"]["save"]["before_world_proof"]["walk_checks"][gate], self.sender.keys))
        r_fail = self.run_check(closed_world_reference=self.closed_world_reference() | {"world_qa_passed": False})
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_STATE_UNCERTAIN", []), (r_fail["status"], r_fail["reason"], self.sender.keys))
        self.sender.sent += 1
        r_inp = self.run_check(closed_world_reference=self.closed_world_reference())
        p_inp = r_inp["commands"]["save"]["before_world_proof"]
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_STATE_UNCERTAIN", False, "CONSOLE_STATE_UNCERTAIN", [], []), (r_inp["status"], r_inp["reason"], p_inp["verified"], p_inp["reason"], self.sender.keys, self.sender.commands))
        for kind in ("pid", "frame", "none"):
            with self.subTest(kind=kind):
                self.setUp()
                ref = self.closed_world_reference()
                res = self.run_check(closed_world_reference=None if kind == "none" else (ref | {"pid": 9999} if kind == "pid" else ref | {"frame": {"error": "MISSING_WORLD_QA_FINAL"}}))
                self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_STATE_UNCERTAIN", []), (res["status"], res["reason"], self.sender.keys))
    def test_preload_animated_noise_close_and_run17_panels(self):
        for label, preload_ok in (("save-check-before-load", False), ("save-check-load-console-before", True)):
            with self.subTest(label=label):
                res = self._fresh(lambda l, o, target=label: panel_overlay_frame(o(l)) if l == target else o(l))
                pr = res["commands"]["load"]["before_world_proof"] if preload_ok else res["preload_closed_world_proof"]
                self.assertTrue((res["status"], res["reason"], res["preload_closed_world_proof"]["verified"], self.sender.commands, self.sender.keys.count("Grave"), self.ess.exists()) == ("UNVERIFIED", "LOAD_INPUT_CONSOLE_STATE_UNCERTAIN", preload_ok, ["save " + wq.QA_SAVE_NAME], 2, False) and pr["grid_correlation"] < wq.CONSOLE_CLOSED_MATCH_MIN_CORR and (not preload_ok or not pr["verified"]))
        r1 = self._fresh(lambda l, o: (f := o(l), f["image"].update(grid=[v + (4.0 if i % 2 else 0.0) for i, v in enumerate(f["image"]["grid"])], mean_luma=f["image"]["mean_luma"] + 2.0), f)[0] if l.endswith("console-open-paused") else o(l))
        self.assertTrue((r1["status"], r1["reason"], self.sender.keys, self.sender.commands) == ("UNVERIFIED", "SAVE_INPUT_CONSOLE_STATE_UNCERTAIN", ["Grave"], []) and r1["commands"]["save"]["console_open_proof"]["paused_grid_delta"] > 1.44)
        r2 = self._fresh(setup=lambda: setattr(self, "night", True))
        ev = r2["commands"]["save"]
        self.assertTrue(r2["status"] == "PASS" and 2.8 < ev["open_grid_delta"] < 7.3 and ev["open_grid_delta"] < wq.WORLD_MIN_GRID_CHANGE and ev["open_signed_grid_delta"] < 0 and ev["open_grid_delta"] > ev["console_open_proof"]["threshold"] > 3 * wq.CONSOLE_STILL_GRID_NOISE, r2)
        r3 = self._fresh(lambda l, o: (f := sample_frame("save-check-save-console-before"), f["image"].update(grid=[v - 0.48 for v in f["image"]["grid"]], mean_luma=f["image"]["mean_luma"] - 0.48), f)[0] if l.endswith(("console-open", "console-open-paused")) else o(l))
        self.assertTrue((r3["status"], r3["reason"], self.sender.keys, self.sender.commands) == ("UNVERIFIED", "SAVE_INPUT_CONSOLE_NOT_OPEN", ["Grave"], []) and r3["commands"]["save"]["open_grid_delta"] < 1.5)
        r4 = self._fresh(setup=lambda: setattr(self.sender, "close_blocked", True))
        ev4 = r4["commands"]["save"]
        self.assertTrue((r4["status"], r4["reason"], ev4["status"], ev4["reason"], ev4["close_strategy"], ev4["console_close_proof"]["closed"], self.sender.commands, self.sender.in_console) == ("UNVERIFIED", "SAVE_INPUT_CONSOLE_LEFT_OPEN", "REFUSED", "CONSOLE_LEFT_OPEN", "guarded_grave_verified", False, ["save " + wq.QA_SAVE_NAME], True) and ev4["screenshots"]["closed"] and not self.ess.exists() and not self.ess.with_suffix(".skse").exists())
        r5 = self._fresh()
        ld5 = r5["commands"]["load"]
        self.assertTrue((r5["status"], ld5["close_strategy"], self.sender.keys.count("Grave"), self.sender.in_console, ld5["console_close_proof"]["after_load"]["closed"], ld5["console_close_proof"]["post_20s"]["closed"]) == ("PASS", "load_auto_close_verify_after_world", 3, False, True, True) and "close_key_s" not in ld5["timings"] and "closed" not in ld5["screenshots"])
        r6 = self._fresh(setup=lambda: setattr(self.sender, "load_keeps_console", True))
        self.assertEqual(("FAIL", "CONSOLE_LEFT_OPEN", "SENT", False, 3, True, False), (r6["status"], r6["reason"], r6["commands"]["load"]["status"], r6["commands"]["load"]["console_close_proof"]["after_load"]["closed"], self.sender.keys.count("Grave"), self.sender.in_console, self.ess.exists()))
        r7 = self._fresh(lambda l, o: real_save_frame("after17") if l == "save-check-after-load" else real_save_frame("post17") if l == "save-check-post-20s" else o(l))
        proofs = r7["commands"]["load"]["console_close_proof"]
        self.assertTrue((r7["status"], r7["reason"]) == ("PASS", "SAVE_RELOAD_VERIFIED") and r7["post_load_checks"]["frame_grid_delta"] > 1 and not self.ess.exists(), r7)
        for stage in ("after_load", "post_20s"): self.assertEqual((True, "CLOSED_VERIFIED", "current_frame_panel_region", False), (proofs[stage]["closed"], proofs[stage]["reason"], proofs[stage]["method"], proofs[stage]["panel_detected"]), proofs[stage])
        for name in ("open17", "typed17", "open16", "typed16"):
            with self.subTest(name=name):
                p = wq._postload_console_panel_proof(real_save_frame(name))
                self.assertTrue((p["reason"], p["closed"], p["panel_detected"]) == ("CONSOLE_LEFT_OPEN", False, True) and p["separator_band_ratio"] < 0.5 and p["bottom_to_top_ratio"] < 0.3 and p["separator_step"] > 10, p)
    @staticmethod
    def postload_native_state(**updates):
        return {"schema": "modops.qa-control.v1", "pid": 4242, "command": "state", "request_id": "1" * 32, "ok": True, "ready": True, "control_map_present": True, "movement_controls_enabled": True, "menu_blocked": False, "first_person": True, "third_person": False} | updates
    def test_native_postload_and_open_console_blocks_pass(self):
        river = real_save_frame("after17")
        river["image"]["grid"] = [row for row in (55.547, 39.782, 45.629, 36.752, 41.999, 36.113, 31.640, 30.074, 29.099) for _ in range(16)]
        self.assertTrue(wq._postload_console_panel_proof(river)["panel_detected"])
        p1 = mock.Mock(side_effect=[self.postload_native_state(), self.postload_native_state(request_id="2" * 32)])
        r1 = self._fresh(lambda l, o: river if l == "save-check-after-load" else o(l), post_load_state=p1)
        c1 = r1["commands"]["load"]["console_close_proof"]
        self.assertEqual(("PASS", "SAVE_RELOAD_VERIFIED", 2, True, True, True, 3), (r1["status"], r1["reason"], p1.call_count, c1["after_load"]["panel_diagnostic"]["panel_detected"], c1["after_load"]["closed"], c1["post_20s"]["closed"], self.sender.keys.count("Grave")))
        p2 = mock.Mock(side_effect=[self.postload_native_state()] + [self.postload_native_state(request_id="2" * 32, menu_blocked=True)] * 16)  # blocked for every 3 s retry
        r2 = self._fresh(post_load_state=p2)
        c2 = r2["commands"]["load"]["console_close_proof"]
        self.assertEqual(("FAIL", "POSTLOAD_NATIVE_STATE_UNVERIFIED", True, False, False, 3), (r2["status"], r2["reason"], c2["after_load"]["closed"], c2["post_20s"]["closed"], c2["post_20s"]["panel_diagnostic"]["panel_detected"], self.sender.keys.count("Grave")))
        p3 = mock.Mock(return_value=self.postload_native_state(pid=4243))
        r3 = self._fresh(post_load_state=p3)
        self.assertEqual(("FAIL", "POSTLOAD_NATIVE_STATE_UNVERIFIED", 3), (r3["status"], r3["reason"], self.sender.keys.count("Grave")))
        p3.assert_called_once_with()
        self.setUp()
        orig_guard, focus_lost = self.sender.guard, False
        self.sender.guard = lambda: (_ for _ in ()).throw(wq.ForegroundLost("End of native read")) if focus_lost else orig_guard()
        def read_then_lose():
            nonlocal focus_lost
            focus_lost = True
            return self.postload_native_state()
        r4 = self.run_check(post_load_state=read_then_lose)
        self.assertEqual(("FAIL", "POSTLOAD_NATIVE_STATE_UNVERIFIED", "End of native read", False), (r4["status"], r4["reason"], r4["commands"]["load"]["console_close_proof"]["after_load"]["error"], self.ess.exists()))
        r5 = self._fresh(post_load_state=mock.Mock(side_effect=OSError("Native reply unavailable")))
        self.assertEqual(("FAIL", "POSTLOAD_NATIVE_STATE_UNVERIFIED", False), (r5["status"], r5["reason"], self.ess.exists() or self.ess.with_suffix(".skse").exists()))
        for idx, (label, frame_fn) in enumerate((("save-check-after-load", lambda: real_save_frame("typed16")), ("save-check-post-20s", lambda: real_save_frame("open17")), ("save-check-post-20s", lambda: sample_frame("save-check-post-20s", console=True)))):
            with self.subTest(idx=idx, label=label):
                self.setUp()
                self._patch_capture(lambda step, o, t=label, fn=frame_fn: fn() if step == t else o(step))
                res = self.run_check(run_dir=self.run_dir.with_name(f"20261116-12000{idx}"))
                ld, target = res["commands"]["load"]["console_close_proof"], "after_load" if label == "save-check-after-load" else "post_20s"
                self.assertEqual(("FAIL", "CONSOLE_LEFT_OPEN", False, "current_frame_panel_region", False), (res["status"], res["reason"], ld[target]["closed"], ld[target]["method"], self.ess.exists()))
    _cmd = lambda self, cmd: wq.send_guarded_console_command(self.sender, cmd, capture=self.capture, epoch=self.clock.epoch, clock=self.clock.monotonic, sleep=self.clock.sleep, closed_world_reference=self.closed_world_reference())
    def test_console_open_frame_focus_loss_whitelist_and_interkey(self):
        r1 = self._fresh(lambda l, o: {k: v for k, v in o(l).items() if k != "path"} if l.endswith("console-open") else o(l))
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_NOT_OPEN", None, [], 1), (r1["status"], r1["reason"], r1["commands"]["save"]["screenshots"]["open"], self.sender.commands, self.sender.sent))
        r2 = self._fresh(lambda l, o: {**o(l), "path": ""} if l.endswith("console-open") else o(l))
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_NOT_OPEN", [], ["Grave"]), (r2["status"], r2["reason"], self.sender.commands, self.sender.keys))
        r3 = self._fresh(setup=lambda: setattr(self.sender, "lose_at", "after_open"))
        cmd = r3["commands"]["save"]
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_REFUSED_FOREGROUND", "REFUSED_FOREGROUND", "opening", 1, [], False), (r3["status"], r3["reason"], cmd["status"], cmd["phase"], self.sender.sent, self.sender.commands, self.ess.exists()))
        self.setUp()
        with self.assertRaisesRegex(ValueError, "fixed QA save/load commands"): wq.send_guarded_console_command(self.sender, "coc riverwood", capture=self.capture, epoch=self.clock.epoch, clock=self.clock.monotonic, sleep=self.clock.sleep)
        self.assertTrue((self.sender.sent, self.frames, wq.QA_SAVE_NAME) == (0, [], "modopsqasavecheck") and wq.QA_SAVE_NAME.isascii() and wq.QA_SAVE_NAME.isalpha() and wq.QA_SAVE_NAME.islower())
        with mock.patch.object(self.sender, "chord", side_effect=AssertionError("modifier chord forbidden")) as chord: res = self.run_check()
        self.assertEqual(("PASS", ["save modopsqasavecheck", "load modopsqasavecheck"]), (res["status"], self.sender.commands), res)
        chord.assert_not_called()
        forbidden = {"LShift", "RShift", "LControl", "RControl", "LCtrl", "RCtrl", "LAlt", "RAlt", "LWin", "RWin"}
        self.assertTrue(self.sender.keys and forbidden.isdisjoint(self.sender.keys) and all(k in {"Grave", "Enter", "Space"} or len(k) == 1 and "A" <= k <= "Z" for k in self.sender.keys))
        for bad_cmd in ("save ModOpsQA_SaveCheck", "save modopsqa_savecheck", "load modopsqasavecheck_", "SAVE modopsqasavecheck", "load MODOPSQASAVECHECK"):
            with self.subTest(command=bad_cmd):
                self.setUp()
                with self.assertRaisesRegex(ValueError, "modifier-required"): self._cmd(bad_cmd)
                self.assertEqual((0, [], [], []), (self.sender.sent, self.sender.keys, self.sender.commands, self.frames))
        for future in ("modopsqa_SaveCheck", "ModOpsqasavecheck", "modopsqa_savecheck"):
            with self.subTest(future_name=future):
                self.setUp()
                with mock.patch.object(wq, "QA_SAVE_NAME", future), self.assertRaisesRegex(ValueError, "modifier-required"): self._cmd("save " + wq.QA_SAVE_NAME)
                self.assertEqual((0, []), (self.sender.sent, self.frames))
        self.setUp()
        c_str = "save " + wq.QA_SAVE_NAME
        ev = self._cmd(c_str)
        self.assertEqual(("SENT", len(c_str) - 1, [c_str], 0.6, 1.0), (ev["status"], len([v for v in self.clock.sleeps if abs(v - 0.04) < 1e-9]), self.sender.commands, ev["timings"]["open_settle_s"], ev["timings"]["after_enter_settle_s"]))
        r4 = self._fresh(lambda l, o: {"error": "SCREENSHOT_PREPARE_FAILED"} if l.endswith("console-typed") else o(l))
        c4 = r4["commands"]["save"]
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_TYPED_EVIDENCE_MISSING", "REFUSED", None, "SCREENSHOT_PREPARE_FAILED", []), (r4["status"], r4["reason"], c4["status"], c4["screenshots"]["typed"], c4["screenshot_errors"]["typed"], self.sender.commands))
        r5 = self._fresh(lambda l, o: {"error": "capture timed out"} if l.endswith("console-after-enter") else o(l), setup=lambda: setattr(self.sender, "make_save", False))
        ev5 = r5["commands"]["save"]
        self.assertTrue((r5["status"], r5["reason"], r5["cleanup"]["prior_reason"], r5["cleanup"]["status"], ev5["status"], ev5["reason"], ev5["screenshots"]["after_enter"], ev5["screenshot_errors"]["after_enter"]) == ("UNVERIFIED", "SAVE_FILE_NOT_CREATED", "SAVE_INPUT_CONSOLE_LEFT_OPEN", "NOT_CREATED", "REFUSED", "CONSOLE_LEFT_OPEN", None, "capture timed out") and ev5["screenshots"]["typed"])
    def test_lost_load_enter_is_retried(self):
        lost = []
        def flaky(name, hold_ms=80):
            if name == "Enter" and "".join(self.sender.buffer) == "load " + wq.QA_SAVE_NAME and not lost: return lost.append(self.sender.keys.append("Enter") or setattr(self.sender, "sent", self.sender.sent + 1))
            return FakeConsole.key(self.sender, name, hold_ms)
        self.sender.key = flaky
        res = self.run_check()
        self.assertEqual(("PASS", ["save " + wq.QA_SAVE_NAME, "load " + wq.QA_SAVE_NAME], 1), (res["status"], self.sender.commands, res["commands"]["load"]["enter_retries"]), res)
    def test_lost_load_enter_retry_frame_reaches_visual_reload(self):
        ae, dropped, shots = {"path": "fake/after-enter.png", "image": {"mean_luma": 0.001, "spread_luma": 0.08, "grid_size": [16, 9], "grid": [0.0] * 144}}, [], []
        def key(name, hold_ms=80):
            if name == "Enter" and not dropped and "".join(self.sender.buffer).startswith("load"): return dropped.append(self.sender.keys.append(name) or setattr(self.sender, "sent", self.sender.sent + 1))
            return FakeConsole.key(self.sender, name, hold_ms)
        self.sender.key = key
        self._patch_capture(lambda l, o: (shots.append(l), ae if l.endswith("load-console-after-enter-retry-1") else o(l))[1])
        r = self.run_check(signal=False, load_frame=lambda: self.capture("save-check-loading-sample"))
        self.assertEqual(("PASS", 1, "commands.load.after_enter_loading_frame"), (r["status"], r["commands"]["load"]["enter_retries"], r["loading_samples"][0]["source"]), r)
        sh = r["commands"]["load"]["screenshots"]
        self.assertEqual(("fake/save-check-load-console-after-enter.png", "fake/after-enter.png", "after_enter_retry_1"), (sh["after_enter"], sh["after_enter_retry_1"], r["commands"]["load"]["final_enter_step"]))
    def test_delayed_save_timeout_unstable_and_load_gates(self):
        self.sender.close_blocked, self.sender.delayed_save_seconds = True, 3.0
        foreign = _wf(self.ess.parent / "MyRealSave.ess", b"owner data")
        r1 = self.run_check()
        self.assertTrue((r1["status"], r1["reason"], r1["commands"]["save"]["enter_sent"], r1["cleanup"]["status"], r1["cleanup"]["save_observation"]["status"], r1["cleanup"]["late_save_stable"], set(r1["cleanup"]["removed"]), foreign.read_bytes()) == ("UNVERIFIED", "SAVE_INPUT_CONSOLE_LEFT_OPEN", True, "VERIFIED", "STABLE", str(self.ess), {str(self.ess), str(self.ess.with_suffix(".skse"))}, b"owner data") and not (self.ess.exists() or self.ess.with_suffix(".skse").exists()))
        self.sender = FakeConsole(self.ess, self.clock)
        self.clock.on_advance = self.sender.finish_pending_save
        self.assertEqual("PASS", self.run_check()["status"])
        self.setUp()
        self.sender.delayed_save_seconds = 3.0
        orig = self._patch_capture(lambda l, o: {"error": "post-Enter capture failed"} if l.endswith("console-after-enter") else o(l))
        r2 = self.run_check()
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_LEFT_OPEN", "STABLE", "VERIFIED", False), (r2["status"], r2["reason"], r2["cleanup"]["save_observation"]["status"], r2["cleanup"]["status"], self.ess.exists() or self.ess.with_suffix(".skse").exists()))
        self.sender, self.capture = FakeConsole(self.ess, self.clock), orig
        self.clock.on_advance = self.sender.finish_pending_save
        self.assertEqual("PASS", self.run_check()["status"])
        for delay, block, lose, use_ini, exp in ((3.0, False, "after_save_enter", False, ("UNVERIFIED", "SAVE_INPUT_REFUSED_FOREGROUND", "STABLE", "VERIFIED")), (3.0, True, None, True, ("UNVERIFIED", "SAVE_INPUT_CONSOLE_LEFT_OPEN", "STABLE", "VERIFIED")), (30.0, True, None, False, ("UNVERIFIED", "SAVE_FILE_NOT_CREATED", "NOT_WRITTEN", "NOT_CREATED"))):
            self.setUp()
            self.sender.delayed_save_seconds, self.sender.close_blocked, self.sender.lose_at = delay, block, lose
            target = self.ctx.ini / "Saves" / (wq.QA_SAVE_NAME + ".ess") if use_ini else self.ess
            self.sender.ess = target
            rx = self.run_check()
            self.assertEqual((*exp, False), (rx["status"], rx["reason"], rx["cleanup"]["save_observation"]["status"], rx["cleanup"]["status"], target.exists() or target.with_suffix(".skse").exists()))
            if lose: self.assertTrue(rx["commands"]["save"]["enter_attempted"] and rx["commands"]["save"]["enter_sent"] and rx["cleanup"]["removed"] == [str(target), str(target.with_suffix(".skse"))])
            elif use_ini: self.assertEqual({str(target), str(target.with_suffix(".skse"))}, set(rx["cleanup"]["removed"]))
            else: self.assertEqual("SAVE_INPUT_CONSOLE_LEFT_OPEN", rx["cleanup"]["prior_reason"])
        r6 = self._fresh(setup=lambda: setattr(self.sender, "delayed_save_seconds", 7.5))
        self.assertEqual(("UNVERIFIED", "QA_SAVE_CLEANUP_UNCERTAIN", "UNCERTAIN", "NOT_STABLE", False, True, [str(self.ess), str(self.ess.with_suffix(".skse"))], ["save " + wq.QA_SAVE_NAME], 1), (r6["status"], r6["reason"], r6["cleanup"]["status"], r6["cleanup"]["save_observation"]["status"], r6["cleanup"]["absence_verified"], self.ess.is_file(), r6["cleanup"]["preserved_unstable"], self.sender.commands, self.sender.keys.count("Enter")))
        self.setUp()
        self.sender.make_save, orig_key = False, self.sender.key
        self.sender.key = lambda name, hold_ms=80: (orig_key(name, hold_ms), os.utime(_wf(self.ess, b""), (self.clock.base - 5.0,) * 2) if name == "Enter" and self.sender.commands == ["save " + wq.QA_SAVE_NAME] else None)
        r7 = self.run_check()
        self.assertTrue((r7["status"], r7["reason"], r7["cleanup"]["status"], r7["cleanup"]["errors"], self.ess.exists(), self.ess.stat().st_size, r7["cleanup"]["preserved_unstable"], self.sender.keys.count("Enter")) == ("UNVERIFIED", "QA_SAVE_CLEANUP_UNCERTAIN", "UNCERTAIN", [], True, 0, [str(self.ess)], 1) and self.ess.stat().st_mtime < self.clock.base)
        r8 = self._fresh(setup=lambda: setattr(self.sender, "make_save", False))
        self.assertTrue((r8["status"], r8["reason"], r8["cleanup"]["status"], r8["cleanup"]["absence_verified"], self.sender.keys.count("Enter"), self.sender.keys.count("Grave") - 1, r8["cleanup"]["prior_reason"], r8["cleanup"]["save_observation"]["status"], self.sender.commands, self.ess.exists()) == ("UNVERIFIED", "SAVE_FILE_NOT_CREATED", "NOT_CREATED", True, 1, 1, "SAVE_NOT_WRITTEN_AFTER_CONSOLE_TYPED", "NOT_WRITTEN", ["save " + wq.QA_SAVE_NAME], False) and self.clock.monotonic() >= r8["commands"]["save"]["enter_clock"] + 8.0)
        r9 = self._fresh(signal=False)
        self.assertEqual(("FAIL", "LOAD_WORLD_TIMEOUT", False, False), (r9["status"], r9["reason"], self.ess.exists(), self.ess.with_suffix(".skse").exists()))
        for lose_at, exp in (("save", ("UNVERIFIED", "SAVE_INPUT_REFUSED_FOREGROUND", [])), ("load", ("UNVERIFIED", "LOAD_INPUT_REFUSED_FOREGROUND", ["save " + wq.QA_SAVE_NAME]))):
            r_l = self._fresh(setup=lambda l=lose_at: setattr(self.sender, "lose_at", l))
            self.assertEqual((*exp, False), (r_l["status"], r_l["reason"], self.sender.commands, self.ess.exists()))
        self.setUp()
        preserved = [_wf(self.ess.parent / n) for n in (wq.QA_SAVE_NAME + "2.ess", wq.QA_SAVE_NAME + ".ess.bak", wq.QA_SAVE_NAME + ".skse.bak", "ModOpsQA_SaveCheck.ess", "ModOpsQA_SaveCheck.skse", "modops-owner.skse")] + [_wf(self.ctx.ini / "Saves" / "Unrelated.ess")]
        r12 = self.run_check()
        self.assertTrue((r12["status"], set(r12["cleanup"]["removed"])) == ("PASS", {str(self.ess), str(self.ess.with_suffix(".skse"))}) and all(p.read_bytes() == b"owner" for p in preserved))
        r13 = self._fresh(setup=lambda: _wf(self.ess, b"owner's existing save"))
        self.assertEqual(("UNVERIFIED", "SAVE_NAME_ALREADY_EXISTS", b"owner's existing save", False), (r13["status"], r13["reason"], self.ess.read_bytes(), bool(self.sender.commands)))
        r14 = self._fresh(lambda l, o: sample_frame("save-check-before-load") if l in ("save-check-after-load", "save-check-post-20s") else o(l))
        self.assertEqual(("FAIL", "POSTLOAD_WORLD_NOT_STABLE", False), (r14["status"], r14["reason"], self.ess.exists()))
    def run_visual_reload(self, load_enter_frame, *, poll_error=None):
        self._patch_capture(lambda l, o: load_enter_frame if l == "save-check-load-console-after-enter" else {"error": poll_error} if l == "save-check-loading-sample" and poll_error else o(l))
        return self.run_check(signal=False, load_frame=lambda: self.capture("save-check-loading-sample"))
    def test_visual_reload_and_history_focus_loss(self):
        seen = iter([{"error": "SCREENSHOT_BLANK"}, sample_frame("save-check-after-load")])
        r0 = self.run_check(signal=False, load_frame=lambda: next(seen))
        self.assertEqual(("PASS", "loading_then_world_frames"), (r0["status"], r0["load_signal"]["source"]), r0)
        self.setUp()
        r1 = self.run_visual_reload({"error": "SCREENSHOT_BLANK"})
        self.assertTrue(r1["status"] == "PASS" and "save-check-loading-sample" in self.frames and "save-check-post-20s" in self.frames and r1["timings"]["post_load_s"] >= 20, r1)
        self.setUp()
        ae = {"path": "fake/after-enter.png", "image": {"mean_luma": 0.00112, "spread_luma": 0.07943, "grid_size": [16, 9], "grid": [0.0] * 144}}
        r2 = self.run_visual_reload(ae)
        self.assertTrue((r2["status"], r2["loading_samples"][0], r2["loading_samples"][1]["visible"]) == ("PASS", {"t": 0.0, "source": "commands.load.after_enter_loading_frame", "pid": self.sender.pid, "visible": False, "path": ae["path"], "error": None}, True) and r2["timings"]["post_load_s"] >= 20)
        for frame, poll_err, exp in (({"path": "fake/incomplete.png", "image": {"mean_luma": 0.0, "spread_luma": 0.0}}, None, "visible"), ({"error": "SCREENSHOT_TOO_LARGE"}, None, "cmds"), ({"error": "SCREENSHOT_BLANK"}, "SCREENSHOT_BLANK", "base")):
            self.setUp()
            rx = self.run_visual_reload(frame, poll_error=poll_err)
            self.assertEqual(("FAIL", "LOAD_WORLD_TIMEOUT"), (rx["status"], rx["reason"]))
            if exp == "visible": self.assertTrue(all(s["visible"] for s in rx["loading_samples"]))
            elif exp == "cmds": self.assertEqual(["save " + wq.QA_SAVE_NAME, "load " + wq.QA_SAVE_NAME], self.sender.commands)
        self.setUp()
        root = self.ctx.ini / "Saves"
        orig, new = _wf(root / "ConversationHistory" / (wq.QA_SAVE_NAME + ".json"), b"owner baseline"), root / "DialogueHistory" / (wq.QA_SAVE_NAME + ".json")
        new.parent.mkdir(parents=True, exist_ok=True)
        initial, snap, observed = wq._qa_history_snapshot(self.ctx), wq._qa_history_snapshot, {}
        def lose_after_read(ctx):
            orig.write_bytes(b"game history")
            new.write_bytes(b"new game history")
            res = snap(ctx)
            self.sender.lose_at = "after_save_enter"
            return res
        with mock.patch.object(wq, "_qa_history_snapshot", side_effect=lose_after_read): result = self.run_check(history_checkpoint=observed)
        self.assertTrue(result["status"] != "PASS" and observed == {} and result["commands"]["save"]["enter_sent"])
        with self.assertRaisesRegex(OSError, "differs from the owned save checkpoint"): wq._restore_qa_history(initial, observed, game_closed=True, save_command=result["commands"]["save"], run_dir=root / "evidence")
        self.assertEqual((b"game history", b"new game history"), (orig.read_bytes(), new.read_bytes()))

class SaveHistoryOffline(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ctx = SimpleNamespace(ini=self.root / "ini", profile_dir=self.root / "profile")
        self.original, self.created = _wf(self.ctx.ini / "Saves" / "ConversationHistory" / (wq.QA_SAVE_NAME + ".json"), b"[]"), self.ctx.profile_dir / "saves" / "DialogueHistory" / (wq.QA_SAVE_NAME + ".json")
        self.unrelated = _wf(self.created.with_name("owner.json"))
        self.command = {"command": "save " + wq.QA_SAVE_NAME, "enter_sent": True, "command_at": time.time() - 2}
        self.before = wq._qa_history_snapshot(self.ctx)
    restore = lambda self, *, checkpoint=None, **kwargs: wq._restore_qa_history(self.before, wq._qa_history_snapshot(self.ctx) if checkpoint is None else checkpoint, run_dir=self.root / "run", **({"game_closed": True, "save_command": self.command} | kwargs))
    def test_late_and_missing_and_live_history_cases(self):
        at_save = wq._qa_history_snapshot(self.ctx)
        self.created.write_bytes(b"another writer's late creation")
        self.original.write_bytes(b"another writer's late change")
        with self.assertRaisesRegex(OSError, "differs from the owned save checkpoint"): self.restore(checkpoint=at_save)
        self.assertEqual((b"another writer's late creation", b"another writer's late change"), (self.created.read_bytes(), self.original.read_bytes()))
        self.setUp()
        self.original.unlink()
        with self.assertRaisesRegex(OSError, "no observed mutation time"): self.restore()
        self.assertFalse(self.original.exists())
        self.setUp()
        self.original.write_bytes(b"external history")
        for opts in ({"game_closed": False}, {"save_command": {**self.command, "enter_sent": False}}, {"save_command": {**self.command, "command_at": time.time() + 1}}):
            with self.subTest(options=opts), self.assertRaises(OSError): self.restore(**opts)
            self.assertEqual(b"external history", self.original.read_bytes())
    @unittest.skipUnless(os.name == "nt", "native Windows file exclusion")
    def test_windows_history_restore_locking_and_write_failure(self):
        self.original.write_bytes(b"updated history")
        self.created.write_bytes(b"new history")
        restored = self.restore()
        self.assertEqual(("RESTORED", b"[]", False, b"owner", {b"updated history", b"new history"}), (restored["status"], self.original.read_bytes(), self.created.exists(), self.unrelated.read_bytes(), {Path(c["copy"]).read_bytes() for c in restored["preserved"]}))
        self.setUp()
        self.original.write_bytes(b"new bytes")
        other = _wf(self.original.with_name("alternate.json"), b"untouched")
        with wq._locked_qa_history(self.original, delete=False):
            for fn in (lambda: os.replace(other, self.original), lambda: os.rename(self.original.parent, self.original.parent.with_name("moved")), lambda: self.original.write_bytes(b"blocked")):
                with self.assertRaises(OSError): fn()
        self.assertEqual((b"new bytes", b"untouched"), (self.original.read_bytes(), other.read_bytes()))
        self.setUp()
        self.original.write_bytes(b"QA run history")
        rewrite, writes = wq._rewrite_qa_history, []
        def fail_first(stream, data):
            writes.append(data)
            if len(writes) == 1:
                rewrite(stream, b"partially written")
                raise OSError("injected disk failure")
            rewrite(stream, data)
        with mock.patch.object(wq, "_rewrite_qa_history", side_effect=fail_first), self.assertRaisesRegex(OSError, "injected disk failure"): self.restore()
        self.assertEqual(([b"[]", b"QA run history"], b"QA run history"), (writes, self.original.read_bytes()))

class WorldReportCopyOffline(unittest.TestCase):
    """Run-scoped report snapshots use only a temporary profile, no game."""
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="world-report-copy-")
        self.addCleanup(temp.cleanup)
        self.profile = Path(temp.name) / "profiles" / "Smoke"
        self.profile.mkdir(parents=True)
        self.ctx = SimpleNamespace(profile_dir=self.profile)
    _result = lambda self, stamp, reason: {"status": "UNVERIFIED", "reason": reason, "evidence": {"source": "offline_fixture"}, "evidence_dir": str(self.profile / "modops-worldqa" / stamp)}
    def test_every_run_and_abort_preserve_report(self):
        a, b = self._result("20261116-060942", "FIRST_RUN_REASON"), self._result("20261116-061942", "SECOND_RUN_REASON")
        with mock.patch.object(wq, "prune_runs", return_value=[]), mock.patch.object(modops, "game_save_backup"), mock.patch.object(wq, "live_world_probe", side_effect=[a, b]):
            wq.world_qa(self.ctx)
            first = self.profile / "modops-worldqa" / "20261116-060942" / "modops-world.json"
            orig = first.read_bytes()
            self.assertEqual("FIRST_RUN_REASON", json.loads(orig)["reason"])
            wq.world_qa(self.ctx)
        second = self.profile / "modops-worldqa" / "20261116-061942" / "modops-world.json"
        self.assertTrue((orig, second.read_bytes(), "SECOND_RUN_REASON") == (first.read_bytes(), (self.profile / "modops-world.json").read_bytes(), json.loads(second.read_text(encoding="utf-8"))["reason"]) and orig != second.read_bytes())
        failure = self._result("20261116-062042", "BEFORE_ABORT")
        with mock.patch.object(wq, "prune_runs", return_value=[]), mock.patch.object(modops, "game_save_backup"), mock.patch.object(wq, "live_world_probe", side_effect=lambda _c, *, holder, **_k: (holder.__setitem__("res", failure), (_ for _ in ()).throw(RuntimeError("simulated offline abort")))), self.assertRaisesRegex(RuntimeError, "simulated offline abort"): wq.world_qa(self.ctx)
        snap = self.profile / "modops-worldqa" / "20261116-062042" / "modops-world.json"
        data = json.loads(snap.read_text(encoding="utf-8"))
        self.assertTrue((self.profile / "modops-world.json").read_bytes() == snap.read_bytes() and data["status"] == "UNVERIFIED" and data["reason"] == "BEFORE_ABORT" and "RuntimeError: simulated offline abort" in data["aborted"])

class VerifyGateOffline(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx._go_launch_budget = modops.GameLaunchBudget()
        self.ctx._go_report = modops._go_verify_record(argparse.Namespace(play=False, no_world_qa=False, save_check=True))
        self.args.no_world_qa = self.args.play = self.args.world_review = self.args.no_world_review = False
        self.args.save_check, self.args.launch_timeout = True, 180
        backup = self.ctx.backup / "fake-save-backup"
        _wf(backup / "manifest.json", json.dumps({"schema": "modops.minimal-save-backup.v1", "count": 0}).encode("utf-8"))
        self.ctx._go_launch_budget.backup = backup
    def verify(self, save_status):
        seen = []
        def fake_world(ctx, **kwargs):
            seen.append(kwargs)
            modops.game_launch_claim(ctx)
            modops.game_pid_observed(ctx, {4242})
            return {"status": "PASS", "reason": "WORLD_PASS", "startup": {"status": "PASS", "reason": "STARTUP_PASS"}, "profile_restored": True, "game_closed": True, "ime": {"status": "IME_CLOSED"}, "evidence": {}, "attempts": [],
                    "save_check": {"status": save_status, "reason": "SAVE_RELOAD_VERIFIED" if save_status == "PASS" else "LOAD_WORLD_TIMEOUT", "size": 12_300_000, "timings": {"reload_s": 34}}}
        with mock.patch("modops_worldqa.world_qa", side_effect=fake_world), mock.patch("modops_worldqa.advisor_wanted", return_value=False), mock.patch.object(modops, "prune") as prune: code = modops.run_one_game_stage(self.ctx, self.args, [])
        return code, seen, prune
    def test_save_fail_and_pass_gates(self):
        c1, s1, p1 = self.verify("FAIL")
        self.assertEqual((1, True, "VERIFY_UNVERIFIED", "FAIL"), (c1, s1[0]["save_check"], self.ctx._go_report["result"], self.ctx._go_report["save_check"]["status"]))
        p1.assert_not_called()
        self.setUp()
        c2, s2, p2 = self.verify("PASS")
        self.assertEqual((0, True, "VERIFY_PASS"), (c2, s2[0]["save_check"], self.ctx._go_report["result"]))
        p2.assert_called_once()

class GoSaveCheckSettingOffline(FakeMO2, unittest.TestCase):
    """Exercise the real go CLI in read-only dry-run mode, never a game launch."""
    ABSENT = object()
    def dry_go(self, setting=ABSENT, *, flags=()):
        if setting is not self.ABSENT: (self.base / "absent.json").write_text(json.dumps({"save_check": setting}), encoding="utf-8")
        else: (self.base / "absent.json").unlink(missing_ok=True)
        seen, resolve, out, err = [], modops._go_save_check_enabled, StringIO(), StringIO()
        argv = ["go", "--profile", "Smoke", "--mo2", str(self.mo2), "--game-root", str(self.game), "--ini-dir", str(self.ini), "--catalog", str(self.base / "catalog.json"), "--dry-run", *flags]
        with mock.patch.object(modops, "read_catalogue", return_value=[]), mock.patch.object(modops, "build_identity", return_value="offline"), mock.patch.object(modops, "_go_save_check_enabled", side_effect=lambda a, s: (seen.append(v := resolve(a, s)), v)[1]), redirect_stdout(out), redirect_stderr(err):
            code = modops.main(argv)
        return code, seen, out.getvalue(), err.getvalue()
    def test_go_save_check_settings(self):
        for setting, flags, exp_seen, inc, exc in (
            (True, (), [True], ("[save-check] enabled by local-settings", "DRY-RUN"), ()), (self.ABSENT, (), [False], (), ("[save-check] enabled",)),
            (False, (), [False], (), ("[save-check] enabled",)), (True, ("--no-save-check",), [False], (), ("[save-check] enabled", "[save-check] ignored")),
            (True, ("--play",), [False], ("[save-check] ignored outside VERIFY",), ("[save-check] enabled",)), (True, ("--no-world-qa",), [False], ("[save-check] ignored outside VERIFY",), ()),
            (True, ("--save-check",), [True], ("[save-check] enabled by --save-check",), ("[save-check] enabled by local-settings",)),
        ):
            with self.subTest(setting=setting, flags=flags):
                code, seen, out, err = self.dry_go(setting, flags=flags)
                self.assertTrue((code, seen, err) == (0, exp_seen, "") and all(s in out for s in inc) and all(s not in out for s in exc))
                if flags in (("--play",), ("--no-world-qa",)): self.assertEqual(1, out.count("[save-check] ignored outside VERIFY"))
        for bad in ("true", 1, None, {}):
            with self.subTest(bad_value=bad):
                code, seen, out, err = self.dry_go(bad)
                self.assertTrue(code == 1 and seen == [] and "local-settings save_check must be boolean" in err and "DRY-RUN" not in out)
