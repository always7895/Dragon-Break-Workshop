"""T20 native camera zoom, thresholds and pinned QA build offline."""
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import modops_worldqa as wq

class T20CameraAndBudget(unittest.TestCase):
    def new_sender(self, foreground=4242):
        sent, box = [], {"pid": foreground}
        sender = wq.InputSender(4242, foreground_pid=lambda: box["pid"], send_scan=lambda c, u: None,
                                send_wheel=sent.append, last_input=lambda: 0, sleep=lambda s: None)
        return sender, sent, box

    def test_wheel_and_foreground_guards(self):
        sender, sent, _ = self.new_sender()
        sender.wheel(-3)
        self.assertEqual(([-120, -120, -120], 3), (sent, sender.sent))
        for v in (0, 8, -7, 2.5, None, True):
            with self.subTest(v=v), self.assertRaises(ValueError):
                sender.wheel(v)
        self.assertEqual([-120, -120, -120], sent)

        sender2, sent2, _ = self.new_sender(foreground=12)
        with self.assertRaises(wq.ForegroundLost):
            sender2.wheel(-3)
        self.assertEqual(([], 0), (sent2, sender2.sent))

    def test_budgets_commands_menu_and_cpp_pins(self):
        self.assertTrue(5 <= wq.WALK_SECONDS <= 10 and 5 <= wq.IDLE_SECONDS <= 10)
        self.assertTrue(0 < wq.WORLD_SETTLE <= 10 and wq.ACTION_QA_BUDGET_S <= 300 and wq.SPRINT_OBSERVE_S >= 5)
        for reason in ("NEW_CRASH_LOG", "DLL_DIALOG"):
            self.assertIn(reason, wq.CRASH_REASONS)
        for cmd in ("bow", "healing", "book", "open_book"):
            self.assertIn(cmd, wq.NativeQAControl.COMMANDS)
        for bad in ("console", "arbitrary_form"):
            self.assertNotIn(bad, wq.NativeQAControl.COMMANDS)

        from inspect import getsource
        src = getsource(wq._run)
        marker = src[src.index("initial_menu_frame = None"):]
        self.assertIn("max_width=1280", marker)
        self.assertIn("max_bytes=3_000_000", marker)

        source, dll = ROOT / "tools/qa_coc/ModOpsQACoc.cpp", ROOT / "tools/qa_coc/dist/ModOpsQACoc.dll"
        cfg = json.loads((ROOT / "config/modlist-catalog.json").read_text(encoding="utf8"))
        pinned = cfg["qa_tools"]["modops_qa_coc"] if "qa_tools" in cfg else cfg["modops_qa_coc"]
        self.assertEqual(pinned["source_sha256"], hashlib.sha256(source.read_bytes()).hexdigest())
        self.assertEqual(pinned["dll_sha256"], hashlib.sha256(dll.read_bytes()).hexdigest())
        cpp_text = source.read_text(encoding="utf8")
        self.assertIn("open_book", cpp_text)
        self.assertIn("book_menu_open", cpp_text)

if __name__ == "__main__":
    unittest.main()
