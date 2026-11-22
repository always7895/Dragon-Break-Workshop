"""T20 native camera zoom, thresholds and pinned QA build offline."""
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import modops_worldqa as wq


class T20CameraAndBudget(unittest.TestCase):
    def new_sender(self, foreground=4242):
        sent=[]
        box={"pid":foreground}
        sender=wq.InputSender(4242,
            foreground_pid=lambda:box["pid"],
            send_scan=lambda code,up:None,
            send_wheel=lambda delta:sent.append(delta),
            last_input=lambda:0,
            sleep=lambda s:None)
        return sender,sent,box

    def test_wheel_zoom_toward_full_body(self):
        sender,sent,box=self.new_sender()
        sender.wheel(-3)
        self.assertEqual([-120,-120,-120],sent)
        self.assertEqual(3,sender.sent)

    def test_foreground_lost_blocks_wheel_before_input(self):
        sender,sent,box=self.new_sender(foreground=12)
        with self.assertRaises(wq.ForegroundLost):
            sender.wheel(-3)
        self.assertEqual([],sent)
        self.assertEqual(0,sender.sent)

    def test_invalid_and_unbounded_wheel_refused(self):
        sender,sent,box=self.new_sender()
        for v in (0,8,-7,2.5,None,True):
            with self.subTest(v=v),self.assertRaises(ValueError):
                sender.wheel(v)
        self.assertEqual([],sent)

    def test_minimal_stability_does_not_relax_action_deadlines(self):
        self.assertGreaterEqual(wq.WALK_SECONDS,5)
        self.assertLessEqual(wq.WALK_SECONDS,10)
        self.assertGreaterEqual(wq.IDLE_SECONDS,5)
        self.assertLessEqual(wq.IDLE_SECONDS,10)
        self.assertGreater(wq.WORLD_SETTLE,0)
        self.assertLessEqual(wq.WORLD_SETTLE,10)
        self.assertLessEqual(wq.ACTION_QA_BUDGET_S,300)
        self.assertGreaterEqual(wq.SPRINT_OBSERVE_S,5)
        self.assertIn("NEW_CRASH_LOG",wq.CRASH_REASONS)
        self.assertIn("DLL_DIALOG",wq.CRASH_REASONS)

    def test_python_bridge_matches_native_fixed_command_whitelist(self):
        for command in ("bow","healing","book","open_book"):
            self.assertIn(command,wq.NativeQAControl.COMMANDS)
        self.assertNotIn("console",wq.NativeQAControl.COMMANDS)
        self.assertNotIn("arbitrary_form",wq.NativeQAControl.COMMANDS)

    def test_main_menu_visual_capture_is_bounded(self):
        from inspect import getsource
        source=getsource(wq._run)
        marker=source[source.index("initial_menu_frame = None"): ]
        self.assertIn("max_width=1280",marker)
        self.assertIn("max_bytes=3_000_000",marker)

    def test_native_cpp_and_dll_repro_hash_pins(self):
        source=ROOT/"tools/qa_coc/ModOpsQACoc.cpp"
        dll=ROOT/"tools/qa_coc/dist/ModOpsQACoc.dll"
        cfg=json.loads((ROOT/"config/modlist-catalog.json").read_text(encoding="utf8"))
        pinned=cfg["qa_tools"]["modops_qa_coc"] if "qa_tools" in cfg else (
            cfg["modops_qa_coc"])
        self.assertEqual(pinned["source_sha256"],
                         hashlib.sha256(source.read_bytes()).hexdigest())
        self.assertEqual(pinned["dll_sha256"],
                         hashlib.sha256(dll.read_bytes()).hexdigest())
        self.assertIn("open_book",source.read_text(encoding="utf8"))
        self.assertIn("book_menu_open",source.read_text(encoding="utf8"))


if __name__=="__main__":unittest.main()
