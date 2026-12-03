"""Offline finish gates: no MO2, LOOT, xEdit, game or Nexus session is launched."""
import subprocess
import unittest
from unittest import mock

from fixture import FakeMO2, modops
import modops_stability as stability


class OfflineFinishGates(FakeMO2, unittest.TestCase):
    def test_plugin_capacity_gate_uses_reserved_limit_before_install(self):
        self.catalog([])
        base = {"full": 244, "light": 287, "assumed": 0, "unreadable": 0}
        with mock.patch.object(modops, "plugin_budget", return_value=base):
            self.assertEqual(base, modops.enforce_install_budget(self.ctx, []))
        with mock.patch.object(modops, "plugin_budget", return_value=dict(base, full=245)):
            with self.assertRaisesRegex(modops.ModopsError, "full 245/244"):
                modops.enforce_install_budget(self.ctx, [])

    def test_loot_timeout_cleanup_outcomes(self):
        cases = (
            ("unverified", 4837, None, subprocess.TimeoutExpired("taskkill wait", 20), 0,
             stability.LootCleanupError, "cleanup unverified", True),
            ("verified", 4838, [None, 0], 0, 0, None, "FALLBACK", True),
            ("kill_failed", 4839, None, None, 1, stability.LootCleanupError, "tree kill failed", False),
        )
        for name, pid, poll, wait_val, kill_rc, exc, msg, wait_called in cases:
            with self.subTest(name=name):
                proc = mock.Mock(pid=pid)
                if isinstance(poll, list):
                    proc.poll.side_effect = poll
                else:
                    proc.poll.return_value = poll
                proc.communicate.side_effect = subprocess.TimeoutExpired("MO2-LOOT", 150)
                setattr(proc.wait, "side_effect" if isinstance(wait_val, Exception) else "return_value", wait_val)
                with mock.patch.object(stability, "ensure_loot_data", return_value=self.base / "loot-data"), \
                     mock.patch.object(stability, "terminate_tree", return_value=mock.Mock(returncode=kill_rc)) as killed:
                    run = lambda: modops.go_loot(self.ctx, lambda _c: stability.loot_sort(
                        self.ctx, exe=self.base / "LOOT.exe", runner=lambda *a, **k: proc,
                        clock=iter((0, 0, 1801)).__next__))
                    if exc:
                        with self.assertRaisesRegex(exc, msg):
                            run()
                    else:
                        res = run()
                        self.assertEqual(msg, res["status"])
                        self.assertIn("TimeoutExpired", res["reason"])
                killed.assert_called_once()
                self.assertEqual(pid, killed.call_args.args[0])
                if not wait_called:
                    proc.wait.assert_not_called()


if __name__ == "__main__":
    unittest.main()
