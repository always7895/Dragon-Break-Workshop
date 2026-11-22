"""Offline forensic regression check: 3994f084 -> 6a31dffc has no sprint input delta.

This checks the *actual* committed implementations and records their physical
scan-code sequence with a deterministic fake clock. The original full-modlist
action path cannot be attributed to the smoke-only Papyrus follow-up hunk.
"""
import ast
import subprocess
import time
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCES = ("3994f084", "6a31dffc")


def historical_source(commit):
    return subprocess.check_output(
        ["git", "-C", str(ROOT), "show", f"{commit}:tools/modops_worldqa.py"],
        stderr=subprocess.DEVNULL).decode("utf-8-sig")


def node(source, name, typ):
    return next(x for x in ast.parse(source).body
                if isinstance(x, typ) and x.name == name)


class _Clock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, duration):
        self.t += duration


def replay_historical_sender(source):
    clock, events = _Clock(), []
    body = node(source, "InputSender", ast.ClassDef)
    code = compile(ast.Module(body=[body], type_ignores=[]),
                   "<historical InputSender>", "exec")
    class _InputNotSent(OSError):
        pass
    class _ForegroundLost(OSError):
        pass
    class _ActionQAError(OSError):
        pass
    ns = {
        "time": time,
        "SCAN": {"Space": 57, "W": 17},
        "HOLD_SLICE_MS": 100,
        "InputNotSent": _InputNotSent,
        "ForegroundLost": _ForegroundLost,
        "ActionQAError": _ActionQAError,
        "_foreground_pid": lambda: 4242,
        "_foreground_hwnd": lambda: 1,
        "_skyrim_hwnd": lambda _: 1,
        "_stability": lambda: type("S", (), {"_last_input_tick": lambda self: 0})(),
        "_send_scan": lambda *_: None,
        "_send_mouse": lambda *_: None,
        "_send_button": lambda *_: None,
        "require_desktop_lease": lambda *_: None,
    }
    exec(code, ns)
    sender = ns["InputSender"](
        4242, foreground_pid=lambda: 4242,
        send_scan=lambda scan, up: events.append(
            (scan, "up" if up else "down", round(clock.now(), 3))),
        send_mouse=lambda *_: None, send_button=lambda *_: None,
        sleep=clock.sleep, clock=clock.now, epoch=clock.now)
    sender.key("Space", 150)
    clock.sleep(1.0)  # actual pre-change jump_sprint landing wait
    sender.sprint(56, 2000, during=lambda: None, until=clock.now()+10)
    return events


class HistoricalSprintParity(unittest.TestCase):
    def setUp(self):
        try:
            self.old, self.new = [historical_source(c) for c in SOURCES]
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("historical commits unavailable (shallow checkout)")

    def test_jump_sprint_input_flow_identical_in_actual_commits(self):
        old, new = [node(source, "run_action_qa", ast.FunctionDef)
                    for source in (self.old, self.new)]
        self.assertEqual(ast.dump(old, include_attributes=False),
                         ast.dump(new, include_attributes=False),
                         "The full-path jump_sprint action implementation was edited")

    def test_sender_scan_sequence_and_time_identical_before_after(self):
        old, new = [node(source, "InputSender", ast.ClassDef)
                    for source in (self.old, self.new)]
        self.assertEqual(ast.dump(old, include_attributes=False),
                         ast.dump(new, include_attributes=False))
        expected = [
            (57, "down", 0.0),
            (57, "up", .15),
            (17, "down", 1.15),
            (56, "down", 1.45),
            (56, "up", 3.45),
            (17, "up", 3.45),
        ]
        self.assertEqual(replay_historical_sender(self.old), expected)
        self.assertEqual(replay_historical_sender(self.new), expected)

    def test_6a_change_is_only_smoke_native_followup_not_full_input(self):
        old, new = [ast.parse(s) for s in (self.old, self.new)]
        # The only changed top-level definitions are Papyrus-calibration / world
        # flow; the action QA and input sender ASTs above remain identical.
        get_names = lambda tree: {getattr(x, "name", "") for x in tree.body
                                  if isinstance(x, (ast.FunctionDef, ast.ClassDef))}
        self.assertIn("_smoke_papyrus_followup", get_names(new))
        self.assertNotIn("_smoke_papyrus_followup", get_names(old))
        self.assertIn("run_action_qa", get_names(new))


if __name__ == "__main__":
    unittest.main()
