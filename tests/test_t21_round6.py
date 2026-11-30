"""T21 round 6: console children never open a window; mid-hold focus loss reruns the group once."""
import ast
import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(HERE))

import modops_refocus as refocus_mod
import modops_shared as shared
import modops_stability as stability
import modops_worldqa as wq
import test_action_qa as _aq
import test_t20_round3 as _t

SPAWN = {"run", "Popen", "check_output", "check_call", "call"}
# Modules that only run before the game starts (installers and build steps), not in-game.
PRE_GAME_ONLY = {"modops_bootstrap.py", "modops_build_pipeline.py",
                 "modops_synthesis.py", "modops_synthesis_install.py"}


SUBPROCESS_KWARGS = {"capture_output", "text", "check", "stdout", "stderr", "stdin"}


def spawn_call(node):
    """subprocess.X(...), or an injected runner/execute(...) called the way subprocess.run is."""
    func = node.func
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name)             and func.value.id == "subprocess" and func.attr in SPAWN:
        return True
    if isinstance(func, ast.Name) and func.id in ("runner", "execute"):
        return (bool(node.args) and isinstance(node.args[0], ast.List)) or             any(k.arg in SUBPROCESS_KWARGS for k in node.keywords)
    if isinstance(func, ast.BoolOp):
        return any(isinstance(v, ast.Attribute) and ast.unparse(v) in
                   {"subprocess." + name for name in SPAWN} for v in func.values)
    return False


def gui_mo2(call):
    """Popen of ModOrganizer.exe (a GUI program, started with cwd=ctx.mo2) never owns a console."""
    return any(k.arg == "cwd" and ast.unparse(k.value) == "ctx.mo2" for k in call.keywords)


class NoConsoleWindowScan(unittest.TestCase):
    def test_every_in_game_spawn_site_passes_creationflags(self):
        missing, seen = [], 0
        for path in sorted((ROOT / "tools").glob("modops*.py")):
            if path.name in PRE_GAME_ONLY:
                continue
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source)
            owner = {}
            for fn in ast.walk(tree):
                if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    for inner in ast.walk(fn):
                        owner[id(inner)] = fn
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and spawn_call(node):
                    seen += 1
                    if gui_mo2(node):
                        continue
                    if any(k.arg == "creationflags" for k in node.keywords):
                        continue
                    # **options: the enclosing function must put creationflags into the options
                    fn = owner.get(id(node))
                    if any(k.arg is None for k in node.keywords) and fn is not None                             and "creationflags" in ast.get_source_segment(source, fn):
                        continue
                    missing.append(f"{path.name}:{node.lineno}")
        self.assertGreater(seen, 20)
        self.assertEqual([], missing, "console child spawned without creationflags (opens a Windows Terminal window)")

    def test_terminate_tree_uses_no_window(self):
        calls = []
        shared.terminate_tree(5, runner=lambda args, **kw: calls.append(kw))
        self.assertEqual(getattr(shared.subprocess, "CREATE_NO_WINDOW", 0), calls[0]["creationflags"])

    def test_runner_service_children_have_no_window(self):
        service = (ROOT / "tools" / "launcher" / "Service.cs").read_text(encoding="utf-8")
        starts = [m.start() for m in re.finditer(r"new ProcessStartInfo\(", service)]
        self.assertGreaterEqual(len(starts), 3)
        for start in starts:
            text = service[start:start + 900]
            if text.startswith('new ProcessStartInfo("explorer.exe"') or "service-fake-child" in text:
                continue
            if "go --profile" in text[:200]:
                continue  # the go child: the claim site sets psi.CreateNoWindow (asserted below)
            self.assertIn("CreateNoWindow", text, text[:80])
        self.assertIn("psi.UseShellExecute = false; psi.CreateNoWindow = true;", service)


class ThiefOwnerEvidence(unittest.TestCase):
    TABLE = {4: (0, "system"), 100: (4, "svchost.exe"), 200: (100, "windowsterminal.exe"),
             201: (200, "openconsole.exe"), 202: (201, "python.exe"), 203: (202, "tasklist.exe"),
             300: (4, "unrelated.exe")}

    def test_ancestry_names_pid_parent_and_console_clients(self):
        info = stability.process_ancestry(200, table=self.TABLE)
        self.assertEqual((200, 100, "windowsterminal.exe", "svchost.exe"),
                         (info["pid"], info["ppid"], info["exe"], info["parent_exe"]))
        self.assertEqual([201, 202, 203], [c["pid"] for c in info["children"]])
        self.assertEqual("python.exe", info["children"][1]["exe"])

    def test_live_ancestry_reports_the_thief_command_line(self):
        with mock.patch.object(stability, "_process_table", return_value=self.TABLE),                 mock.patch.object(stability, "_process_cmdlines",
                                  return_value={200: "wt.exe -d D:/x", 202: "python.exe job.py"}) as lines:
            info = stability.process_ancestry(200)
        self.assertEqual("wt.exe -d D:/x", info["cmdline"])
        self.assertEqual("python.exe job.py", info["children"][1]["cmdline"])
        self.assertEqual([200, 201, 202, 203], lines.call_args[0][0])

    def test_table_lookup_never_spawns_a_command_line_query(self):
        with mock.patch.object(stability, "_process_cmdlines") as lines:
            info = stability.process_ancestry(200, table=self.TABLE)
        lines.assert_not_called()
        self.assertNotIn("cmdline", info)

    def test_unknown_pid_is_empty_evidence(self):
        self.assertIsNone(stability.process_ancestry(999, table=self.TABLE)["ppid"])

    @unittest.skipUnless(os.name == "nt", "Toolhelp snapshot")
    def test_live_table_reads_this_process(self):
        info = stability.process_ancestry(os.getpid())
        self.assertEqual(os.getpid(), info["pid"])
        self.assertIsInstance(info["ppid"], int)
        self.assertTrue(info["exe"].endswith(".exe"))

    def test_refocus_event_records_thief_owner(self):
        class Stab(_t.FakeStability):
            def process_ancestry(self, pid):
                return stability.process_ancestry(pid, table=ThiefOwnerEvidence.TABLE)
        stab = Stab(thief={"hwnd": 7, "pid": 200, "exe": "windowsterminal.exe",
                           "class": "CASCADIA_HOSTING_WINDOW_CLASS", "title": "Windows PowerShell"},
                    accept_on=1)
        events = []
        refocus = refocus_mod.make_refocus(1, stab, events=events, sleep=lambda _s: None)
        self.assertTrue(refocus())
        owner = events[0]["thief_owner"]
        self.assertEqual((200, 100), (owner["pid"], owner["ppid"]))
        self.assertEqual("python.exe", owner["children"][1]["exe"])


class MidHoldFocusRerun(unittest.TestCase):
    def run_with(self, lost_calls, regain):
        helper = _aq.ActionQAOffline("run_actions")
        counter = {"lost": 0, "regain": 0}
        original = _aq.Sender.button

        def button(self, name, ms, *, during=None):
            if name == "right" and ms == 1800 and counter["lost"] < lost_calls:
                counter["lost"] += 1
                self.sent += 1
                raise wq.ForegroundLost("foreground is not the main HWND of Skyrim PID 1")
            return original(self, name, ms, during=during)

        def regain_focus(self):
            counter["regain"] += 1
            return regain

        with mock.patch.object(_aq.Sender, "button", button), \
                mock.patch.object(_aq.Sender, "regain_focus", regain_focus, create=True):
            result, sender, bridge = helper.run_actions()
        return result, counter

    def test_lost_foreground_mid_hold_refocuses_and_reruns_group_once(self):
        result, counter = self.run_with(1, True)
        self.assertEqual("PASS", result["status"], result.get("reason"))
        self.assertEqual(1, counter["regain"])
        names = [g["name"] for g in result["groups"]]
        self.assertEqual(1, names.count("flames"))
        self.assertEqual(["flames"], [n["group"] for n in result["focus_reruns"]])
        self.assertTrue(result["focus_reruns"][0]["regained"])

    def test_second_loss_in_the_rerun_fails_without_a_third_try(self):
        result, counter = self.run_with(2, True)
        self.assertNotEqual("PASS", result["status"])
        self.assertEqual("flames", result["failed_group"])
        self.assertEqual(1, counter["regain"])

    def test_refocus_failure_fails_the_group(self):
        result, counter = self.run_with(1, False)
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual("flames", result["failed_group"])
        self.assertFalse(result["focus_reruns"][0]["regained"])

    def test_raw_sender_releases_keys_when_hold_loses_focus(self):
        state, sent = {"front": "game"}, []
        raw = wq.InputSender(
            7, foreground_pid=lambda: 7 if state["front"] == "game" else 99,
            foreground_hwnd=lambda: 1 if state["front"] == "game" else 2,
            main_hwnd=lambda pid: 1, last_input=lambda: 1,
            send_scan=lambda code, up: sent.append((code, up)),
            sleep=lambda _s: state.update(front="other"))
        with self.assertRaises(wq.ForegroundLost):
            raw.key("W", 500)
        self.assertEqual([(wq.SCAN["W"], False), (wq.SCAN["W"], True)], sent)

    def test_refocus_sender_exposes_regain_focus(self):
        sender = refocus_mod.RefocusSender(object(), lambda: True)
        self.assertTrue(sender.regain_focus())
        self.assertFalse(refocus_mod.RefocusSender(object(), None).regain_focus())


if __name__ == "__main__":
    unittest.main()
