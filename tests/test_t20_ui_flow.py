"""T20 end-to-end UI controls with fake native bridge, fake image judge."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops_uiqa as ui


class FakeSender:
    def __init__(self):
        self.keys = []

    def guard(self):
        return True

    def key(self, name, hold_ms=80):
        self.keys.append(name)
        native = getattr(self, "native", None)
        if native is None:
            return
        if name == "Tab":
            native.tween_open = True
        elif name == "Enter" and native.tween_open and self.keys[-2:-1] == ["Up"]:
            native.tween_open, native.stats_open = False, True
        elif name == "Escape":
            native.tween_open = native.stats_open = False
            if native.refuse_close:
                native.closed_refused = True
            if native.opened:
                native.opened = False
            if native.mcm_page:
                native.mcm_page = native.mcm_mode = False
        elif name == "Enter" and native.mcm_mode:
            native.mcm_page = True


class FakeNative:
    def __init__(self, book=True):
        self.calls, self.book = [], book
        self.opened = self.mcm_mode = self.mcm_page = self.refuse_close = False
        self.closed_refused = self.tween_open = self.stats_open = False

    def request(self, command, **kw):
        self.calls.append(command)
        if command == "book":
            return {"ok": self.book, "book_available": self.book}
        if command == "open_book":
            self.opened = self.book
            return {"ok": self.book}
        return {
            "ok": True, "ready": True,
            "menu_blocked": self.closed_refused or self.tween_open or self.stats_open,
            "stats_menu_open": self.stats_open, "book_menu_open": self.opened,
            "journal_menu_open": self.mcm_mode,
        }


class UIFlowOffline(unittest.TestCase):
    def setUp(self):
        self.sender, self.native = FakeSender(), FakeNative()
        self.sender.native = self.native
        self.images, self.calls = [], []

    def capture(self, label):
        self.images.append(label)
        return {"path": f"fake/{label}.png"}

    def judge(self, path, prompt, choices, expected, **kwargs):
        self.calls.append((path, expected))
        if expected == "mcm_selected":
            self.native.mcm_mode = True
        return {"status": "PASS", "backend": "fake", "answer": {"choice": expected, "confidence": .97}}

    def run_case(self, judge=None):
        return ui.run_ui_checks(
            self.sender, self.native, self.capture,
            judge=judge or self.judge, health_check=lambda: False, sleep=lambda _s: None)

    def test_entire_typed_menu_path_passes_when_all_proofs_arrive(self):
        r = self.run_case()
        self.assertEqual("PASS", r["status"], r)
        self.assertEqual(
            {"inventory", "magic", "map", "tween", "skills", "journal", "book", "mcm_list", "mcm_page"},
            {row["name"] for row in r["checks"] if row["status"] == "PASS" and not row["name"].endswith("_closed")})
        self.assertIn("open_book", self.native.calls)
        self.assertEqual(3, self.sender.keys.count("Enter"))
        self.assertTrue(any("mcm-nav" in p for p in self.images))

    def test_missing_book_and_ui_failure_modes(self):
        self.native = FakeNative(book=False)
        self.sender.native = self.native
        r = self.run_case()
        self.assertEqual("UNVERIFIED", r["status"])
        self.assertNotIn("open_book", self.native.calls)
        self.assertTrue(any(row["name"] == "book" and row["status"] == "UNVERIFIED" for row in r["checks"]))

        def uncertain(path, prompt, choices, expected, **kw):
            if "mcm-nav" in path:
                return {"status": "UNVERIFIED", "answer": {"choice": "mcm_selected", "confidence": .60}}
            return self.judge(path, prompt, choices, expected, **kw)

        def wrong(path, prompt, choices, expected, **kw):
            if expected == "all_zh" and "inventory" in str(path):
                return {"status": "FAIL", "answer": {"choice": "english", "confidence": .98}}
            return self.judge(path, prompt, choices, expected, **kw)

        self.setUp()
        r1 = self.run_case(uncertain)
        self.assertEqual(("UNVERIFIED", 1), (r1["status"], self.sender.keys.count("Enter")))
        self.setUp()
        r2 = self.run_case(wrong)
        self.assertEqual("UNVERIFIED", r2["status"])
        self.assertIn("inventory", r2["missing"])
        self.setUp()
        self.native.refuse_close = True
        r3 = self.run_case()
        self.assertEqual("UNVERIFIED", r3["status"])
        self.assertIn("UI_CLOSE_UNVERIFIED", r3["reason"])
        self.assertNotIn("P", self.sender.keys)

    def test_direct_menu_retries_once_when_first_key_is_swallowed(self):
        class SwallowFirstJournalSender(FakeSender):
            def __init__(self):
                super().__init__()
                self.journal_taps = 0

            def key(self, name, hold_ms=80):
                if name == "J":
                    self.journal_taps += 1
                    self.keys.append(name)
                    if self.journal_taps == 1:
                        return
                    self.native.journal_open = True
                    return
                super().key(name, hold_ms)
                if name == "Escape":
                    self.native.journal_open = False

        class JournalNative(FakeNative):
            def __init__(self):
                super().__init__()
                self.journal_open = False

            def request(self, command, **kw):
                reply = super().request(command, **kw)
                if "journal_menu_open" in reply:
                    j_open = bool(reply.get("journal_menu_open") or self.journal_open)
                    reply = {**reply, "journal_menu_open": j_open, "menu_blocked": bool(reply.get("menu_blocked") or self.journal_open)}
                return reply

        self.native = JournalNative()
        self.sender = SwallowFirstJournalSender()
        self.sender.native = self.native
        r = self.run_case()
        self.assertEqual("PASS", r["status"], r)
        self.assertEqual(2, self.sender.keys.count("J"))
        self.assertEqual("PASS", next(row["status"] for row in r["checks"] if row["name"] == "journal"))


if __name__ == "__main__":
    unittest.main()
