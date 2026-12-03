"""Offline forensic regression check: 3994f084 -> 6a31dffc has no sprint input delta."""
import ast
import subprocess
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ("3994f084", "6a31dffc")

def node(source, name, typ):
    return next(x for x in ast.parse(source).body if isinstance(x, typ) and x.name == name)

class _Clock:
    def __init__(self):
        self.t = 0.0
    def now(self):
        return self.t
    def sleep(self, duration):
        self.t += duration

def replay_historical_sender(source):
    clock, events = _Clock(), []
    code = compile(ast.Module(body=[node(source, "InputSender", ast.ClassDef)], type_ignores=[]), "<historical InputSender>", "exec")
    ns = {"time": time, "SCAN": {"Space": 57, "W": 17}, "HOLD_SLICE_MS": 100,
          "InputNotSent": type("_InputNotSent", (OSError,), {}), "ForegroundLost": type("_ForegroundLost", (OSError,), {}),
          "ActionQAError": type("_ActionQAError", (OSError,), {}), "_foreground_pid": lambda: 4242, "_foreground_hwnd": lambda: 1,
          "_skyrim_hwnd": lambda _: 1, "_stability": lambda: type("S", (), {"_last_input_tick": lambda self: 0})(),
          "_send_scan": lambda *_: None, "_send_mouse": lambda *_: None, "_send_button": lambda *_: None, "require_desktop_lease": lambda *_: None}
    exec(code, ns)
    sender = ns["InputSender"](4242, foreground_pid=lambda: 4242,
                               send_scan=lambda sc, up: events.append((sc, "up" if up else "down", round(clock.now(), 3))),
                               send_mouse=lambda *_: None, send_button=lambda *_: None, sleep=clock.sleep, clock=clock.now, epoch=clock.now)
    sender.key("Space", 150)
    clock.sleep(1.0)
    sender.sprint(56, 2000, during=lambda: None, until=clock.now() + 10)
    return events

class HistoricalSprintParity(unittest.TestCase):
    def test_sprint_ast_sender_timing_and_followup_scope(self):
        try:
            old_s, new_s = [subprocess.check_output(["git", "-C", str(ROOT), "show", f"{c}:tools/modops_worldqa.py"],
                                                    stderr=subprocess.DEVNULL).decode("utf-8-sig") for c in SOURCES]
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("historical commits unavailable (shallow checkout)")
        for sym, typ in (("run_action_qa", ast.FunctionDef), ("InputSender", ast.ClassDef)):
            self.assertEqual(ast.dump(node(old_s, sym, typ), include_attributes=False),
                             ast.dump(node(new_s, sym, typ), include_attributes=False), sym)
        exp = [(57, "down", 0.0), (57, "up", .15), (17, "down", 1.15), (56, "down", 1.45), (56, "up", 3.45), (17, "up", 3.45)]
        self.assertEqual((exp, exp), (replay_historical_sender(old_s), replay_historical_sender(new_s)))
        names = lambda s: {getattr(x, "name", "") for x in ast.parse(s).body if isinstance(x, (ast.FunctionDef, ast.ClassDef))}
        old_n, new_n = names(old_s), names(new_s)
        self.assertTrue("_smoke_papyrus_followup" in new_n and "_smoke_papyrus_followup" not in old_n and "run_action_qa" in new_n)

if __name__ == "__main__":
    unittest.main()
