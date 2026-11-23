import pathlib
import sys
import unittest
from unittest import mock

from fixture import modops
import modops_translate as tr
import test_smoke_cht_fill_go as _x
import test_action_qa as _a


def locked_rename(real):
    def rename(self, target):
        if self.name == tr.FILL_MOD:
            raise PermissionError(13, "access denied", None, 5)
        return real(self, target)
    return rename


class LockedFillSwap(unittest.TestCase):
    def setUp(self):
        self.h = _x.ChtFillGoSmoke("test_real_pipeline_cache_and_exclusion")
        self.h.setUp()
        self.addCleanup(self.h.doCleanups)
        for name in ("ctx", "output", "set_dictionary", "receipt", "read_profile"):
            setattr(self, name, getattr(self.h, name))
        patch = mock.patch.object(modops, "FILL_LOCK_DELAY", 0)
        patch.start()
        self.addCleanup(patch.stop)

    def files(self):
        return {p.relative_to(self.output): p.read_bytes() for p in self.output.rglob("*") if p.is_file()}

    def test_locked_folder_is_updated_in_place_and_stays_enabled(self):
        first = modops.generate_cht_fill(self.ctx)
        old = set(first["plugins"])
        self.set_dictionary({"Iron Sword": "鐵劍"})
        calls = []
        real = pathlib.Path.rename
        fake = locked_rename(real)
        def counting(self, target):
            if self.name == tr.FILL_MOD:
                calls.append(1)
            return fake(self, target)
        with mock.patch.object(pathlib.Path, "rename", counting):
            result = modops.go_cht_fill(self.ctx)
        self.assertEqual(modops.FILL_LOCK_RETRIES, len(calls))
        self.assertFalse(result["cached"])
        new = set(result["plugins"])
        self.assertEqual(1, len(new))
        for name in old - new:
            self.assertFalse((self.output / name).exists())
        self.assertTrue(all((self.output / name).is_file() for name in new))
        self.assertIn("+" + tr.FILL_MOD, (self.ctx.profile_dir / "modlist.txt").read_text())
        self.assertEqual(new, set(self.receipt()["plugins"]))
        self.assertTrue(modops.generate_cht_fill(self.ctx)["cached"])

    def test_in_place_failure_keeps_previous_fill_enabled(self):
        modops.generate_cht_fill(self.ctx)
        before, files = self.read_profile(), self.files()
        self.set_dictionary({"Iron Sword": "鐵劍"})
        real = pathlib.Path.rename
        with mock.patch.object(pathlib.Path, "rename", locked_rename(real)), \
                mock.patch.object(modops, "_sync_fill_dir", side_effect=[OSError("locked file"), None]), \
                mock.patch("builtins.print") as printed:
            self.assertIsNone(modops.go_cht_fill(self.ctx))
        text = " ".join(str(c) for c in printed.call_args_list)
        self.assertIn("CHT_FILL_STALE_LOCKED", text)
        self.assertNotIn("deactivated", text)
        self.assertEqual(before, self.read_profile())
        self.assertEqual(files, self.files())

    def test_locked_file_replace_retries_then_overwrites_in_place(self):
        folder = self.h.base / "putfile"
        folder.mkdir()
        source, dest = folder / "src.txt", folder / "dest.txt"
        source.write_bytes(b"new")
        dest.write_bytes(b"old")
        real = modops.os.replace
        calls = []
        def flaky(a, b):
            calls.append(1)
            if len(calls) < 3:
                raise PermissionError(13, "denied", None, 5)
            return real(a, b)
        with mock.patch.object(modops.os, "replace", flaky):
            modops._put_file(source, dest)
        self.assertEqual(b"new", dest.read_bytes())
        dest.write_bytes(b"old")
        def always(a, b):
            raise PermissionError(13, "denied", None, 5)
        with mock.patch.object(modops.os, "replace", always):
            modops._put_file(source, dest)
        self.assertEqual(b"new", dest.read_bytes())
        self.assertEqual(["src.txt", "dest.txt"], sorted((p.name for p in folder.iterdir()), reverse=True))

    def test_other_rename_errors_still_deactivate(self):
        generated = modops.generate_cht_fill(self.ctx)
        before = self.read_profile()
        self.set_dictionary({"Iron Sword": "鐵劍"})
        with mock.patch.object(modops, "_swap_fill_dir", side_effect=OSError(2, "gone")):
            self.assertIsNone(modops.go_cht_fill(self.ctx))
        self.h.assert_disabled(before, generated["plugins"])


class SprintRetap(unittest.TestCase):
    class Bridge(_a.Bridge):
        retapped = False
        never = False
        def request(self, command, **kwargs):
            reply = super().request(command, **kwargs)
            if command == "state" and not self.retapped:
                reply.update(sprinting=False, moving_forward=True, running=True)
            return reply

        def await_state(self, reply, predicate, **kwargs):
            return _a.PollingBridge.await_state(self, reply, predicate, **kwargs)

    class Sender(_a.Sender):
        def retap(self, code):
            self.events.append(("retap", code))
            if not self.bridge.never:
                self.bridge.retapped = True
                self.bridge.state["sprinting"] = True

    def run_it(self, never):
        def factory(clock):
            bridge = self.Bridge(clock)
            bridge.never = never
            return bridge
        runner = _a.ActionQAOffline("run_actions")
        with mock.patch.object(_a, "Sender", self.Sender):
            return runner.run_actions(bridge_factory=factory)

    def test_ignored_sprint_press_is_repeated_while_moving(self):
        result, sender, _ = self.run_it(False)
        self.assertEqual("PASS", result["status"], result)
        row = result["groups"][1]
        self.assertEqual(1, row["sprint_retaps"])
        self.assertNotIn("failing_criterion", row)
        self.assertIs(True, row["during"]["sprinting"])
        self.assertEqual(1, sum(1 for e in sender.events if isinstance(e, tuple) and e[0] == "retap"))

    def test_sprint_never_observed_stays_unverified_after_bounded_retaps(self):
        result, sender, _ = self.run_it(True)
        self.assertEqual("UNVERIFIED", result["status"])
        row = result["groups"][1]
        self.assertEqual("sprinting_true", row["failing_criterion"])
        self.assertEqual(wq_max(), row["sprint_retaps"])


def wq_max():
    import modops_worldqa as wq
    return wq.SPRINT_MAX_RETAPS


if __name__ == "__main__":
    unittest.main()
