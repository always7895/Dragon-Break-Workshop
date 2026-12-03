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
import modops_refocus as refocus_mod  # noqa: E402
import modops_shared as shared  # noqa: E402
import modops_stability as stability  # noqa: E402
import modops_worldqa as wq  # noqa: E402
import test_action_qa as _aq  # noqa: E402
import test_t20_round3 as _t  # noqa: E402

SPAWN = {"run", "Popen", "check_output", "check_call", "call"}
PRE_GAME_ONLY = {"modops_bootstrap.py", "modops_build_pipeline.py", "modops_synthesis.py", "modops_synthesis_install.py"}
SUBPROCESS_KWARGS = {"capture_output", "text", "check", "stdout", "stderr", "stdin"}

def spawn_call(node):
    fn = node.func
    if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) and fn.value.id == "subprocess" and fn.attr in SPAWN:
        return True
    if isinstance(fn, ast.Name) and fn.id in ("runner", "execute"):
        return (bool(node.args) and isinstance(node.args[0], ast.List)) or any(k.arg in SUBPROCESS_KWARGS for k in node.keywords)
    return isinstance(fn, ast.BoolOp) and any(isinstance(v, ast.Attribute) and ast.unparse(v) in {"subprocess." + n for n in SPAWN} for v in fn.values)

class NoConsoleWindowScan(unittest.TestCase):
    def test_spawn_sites_terminate_tree_and_service_cs(self):
        missing, seen = [], 0
        for path in sorted((ROOT / "tools").glob("modops*.py")):
            if path.name in PRE_GAME_ONLY:
                continue
            src = path.read_text(encoding="utf-8")
            tree = ast.parse(src)
            owner = {id(inner): fn for fn in ast.walk(tree) if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) for inner in ast.walk(fn)}
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and spawn_call(node):
                    seen += 1
                    if any(k.arg == "cwd" and ast.unparse(k.value) == "ctx.mo2" for k in node.keywords) or any(k.arg == "creationflags" for k in node.keywords):
                        continue
                    fn = owner.get(id(node))
                    if any(k.arg is None for k in node.keywords) and fn is not None and "creationflags" in ast.get_source_segment(src, fn):
                        continue
                    missing.append(f"{path.name}:{node.lineno}")
        self.assertTrue(seen > 20 and missing == [])
        calls = []
        shared.terminate_tree(5, runner=lambda args, **kw: calls.append(kw))
        self.assertEqual(getattr(shared.subprocess, "CREATE_NO_WINDOW", 0), calls[0]["creationflags"])
        svc = (ROOT / "tools/launcher/Service.cs").read_text(encoding="utf-8")
        starts = [m.start() for m in re.finditer(r"new ProcessStartInfo\(", svc)]
        self.assertGreaterEqual(len(starts), 3)
        for st in starts:
            txt = svc[st:st + 900]
            if not (txt.startswith('new ProcessStartInfo("explorer.exe"') or "service-fake-child" in txt or "go --profile" in txt[:200]):
                self.assertIn("CreateNoWindow", txt)
        self.assertIn("psi.UseShellExecute = false; psi.CreateNoWindow = true;", svc)

class ThiefOwnerAndFocusRerun(unittest.TestCase):
    TABLE = {4: (0, "system"), 100: (4, "svchost.exe"), 200: (100, "windowsterminal.exe"),
             201: (200, "openconsole.exe"), 202: (201, "python.exe"), 203: (202, "tasklist.exe"), 300: (4, "unrelated.exe")}
    def test_thief_ancestry_and_refocus_events(self):
        with mock.patch.object(stability, "_process_cmdlines") as lines:
            info = stability.process_ancestry(200, table=self.TABLE)
        lines.assert_not_called()
        self.assertEqual((200, 100, "windowsterminal.exe", "svchost.exe", [201, 202, 203], "python.exe", False),
                         (info["pid"], info["ppid"], info["exe"], info["parent_exe"], [c["pid"] for c in info["children"]], info["children"][1]["exe"], "cmdline" in info))
        with mock.patch.object(stability, "_process_table", return_value=self.TABLE), \
             mock.patch.object(stability, "_process_cmdlines", return_value={200: "wt.exe -d D:/x", 202: "python.exe job.py"}) as clines:
            live = stability.process_ancestry(200)
        self.assertEqual(("wt.exe -d D:/x", "python.exe job.py", [200, 201, 202, 203]), (live["cmdline"], live["children"][1]["cmdline"], clines.call_args[0][0]))
        self.assertIsNone(stability.process_ancestry(999, table=self.TABLE)["ppid"])
        if os.name == "nt":
            me = stability.process_ancestry(os.getpid())
            self.assertTrue(me["pid"] == os.getpid() and isinstance(me["ppid"], int) and me["exe"].endswith(".exe"))
        class Stab(_t.FakeStability):
            def process_ancestry(self, pid):
                return stability.process_ancestry(pid, table=ThiefOwnerAndFocusRerun.TABLE)
        events = []
        self.assertTrue(refocus_mod.make_refocus(1, Stab(thief={"hwnd": 7, "pid": 200, "exe": "windowsterminal.exe",
                        "class": "CASCADIA_HOSTING_WINDOW_CLASS", "title": "Windows PowerShell"}, accept_on=1), events=events, sleep=lambda _: None)())
        owner = events[0]["thief_owner"]
        self.assertEqual((200, 100, "python.exe"), (owner["pid"], owner["ppid"], owner["children"][1]["exe"]))

    def test_mid_hold_focus_rerun_and_key_release(self):
        def run_with(lost_calls, regain):
            cnt, orig = {"lost": 0, "regain": 0}, _aq.Sender.button
            def btn(s, name, ms, *, during=None):
                if name == "right" and ms == 1800 and cnt["lost"] < lost_calls:
                    cnt["lost"] += 1
                    s.sent += 1
                    raise wq.ForegroundLost("foreground is not the main HWND of Skyrim PID 1")
                return orig(s, name, ms, during=during)
            with mock.patch.object(_aq.Sender, "button", btn), \
                 mock.patch.object(_aq.Sender, "regain_focus", lambda s: cnt.__setitem__("regain", cnt["regain"] + 1) or regain, create=True):
                return _aq.ActionQAOffline("run_actions").run_actions()[0], cnt
        r1, c1 = run_with(1, True)
        self.assertEqual(("PASS", 1, 1, ["flames"], True),
                         (r1["status"], c1["regain"], [g["name"] for g in r1["groups"]].count("flames"), [n["group"] for n in r1["focus_reruns"]], r1["focus_reruns"][0]["regained"]))
        r2, c2 = run_with(2, True)
        self.assertTrue(r2["status"] != "PASS" and r2["failed_group"] == "flames" and c2["regain"] == 1)
        r3, _ = run_with(1, False)
        self.assertEqual(("UNVERIFIED", "flames", False), (r3["status"], r3["failed_group"], r3["focus_reruns"][0]["regained"]))
        state, sent = {"front": "game"}, []
        raw = wq.InputSender(7, foreground_pid=lambda: 7 if state["front"] == "game" else 99,
                             foreground_hwnd=lambda: 1 if state["front"] == "game" else 2, main_hwnd=lambda pid: 1,
                             last_input=lambda: 1, send_scan=lambda code, up: sent.append((code, up)), sleep=lambda _: state.update(front="other"))
        with self.assertRaises(wq.ForegroundLost):
            raw.key("W", 500)
        self.assertEqual([(wq.SCAN["W"], False), (wq.SCAN["W"], True)], sent)
        self.assertEqual((True, False), (refocus_mod.RefocusSender(object(), lambda: True).regain_focus(), refocus_mod.RefocusSender(object(), None).regain_focus()))

if __name__ == "__main__":
    unittest.main()
