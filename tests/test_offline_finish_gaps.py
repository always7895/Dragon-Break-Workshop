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

    def test_loot_cleanup_unverified_aborts_instead_of_falling_back(self):
        proc = mock.Mock(pid=4837)
        proc.poll.return_value = None
        proc.communicate.side_effect = subprocess.TimeoutExpired("MO2-LOOT", 150)
        proc.wait.side_effect = subprocess.TimeoutExpired("taskkill wait", 20)
        with mock.patch.object(stability, "ensure_loot_data", return_value=self.base / "loot-data"), \
             mock.patch.object(stability, "terminate_tree", return_value=mock.Mock(returncode=0)) as killed:
            with self.assertRaisesRegex(stability.LootCleanupError, "cleanup unverified"):
                modops.go_loot(self.ctx, lambda _ctx: stability.loot_sort(
                    self.ctx, exe=self.base / "LOOT.exe", runner=lambda *a, **k: proc,
                    clock=iter((0, 0, 1801)).__next__))
        killed.assert_called_once()
        self.assertEqual(4837, killed.call_args.args[0])

    def test_loot_timeout_cleanup_verified_allows_fallback(self):
        proc = mock.Mock(pid=4838)
        proc.poll.side_effect = [None, 0]
        proc.communicate.side_effect = subprocess.TimeoutExpired("MO2-LOOT", 150)
        proc.wait.return_value = 0
        with mock.patch.object(stability, "ensure_loot_data", return_value=self.base / "loot-data"), \
             mock.patch.object(stability, "terminate_tree", return_value=mock.Mock(returncode=0)) as killed:
            result = modops.go_loot(self.ctx, lambda _ctx: stability.loot_sort(
                self.ctx, exe=self.base / "LOOT.exe", runner=lambda *a, **k: proc,
                    clock=iter((0, 0, 1801)).__next__))
        self.assertEqual("FALLBACK", result["status"])
        self.assertIn("TimeoutExpired", result["reason"])
        killed.assert_called_once()

    def test_loot_kill_failure_aborts_even_if_wait_would_succeed(self):
        proc = mock.Mock(pid=4839)
        proc.poll.return_value = None
        proc.communicate.side_effect = subprocess.TimeoutExpired("MO2-LOOT", 150)
        with mock.patch.object(stability, "ensure_loot_data", return_value=self.base / "loot-data"), \
             mock.patch.object(stability, "terminate_tree", return_value=mock.Mock(returncode=1)):
            with self.assertRaisesRegex(stability.LootCleanupError, "tree kill failed"):
                modops.go_loot(self.ctx, lambda _ctx: stability.loot_sort(
                    self.ctx, exe=self.base / "LOOT.exe", runner=lambda *a, **k: proc,
                    clock=iter((0, 0, 1801)).__next__))
        proc.wait.assert_not_called()


if __name__ == "__main__":
    unittest.main()
