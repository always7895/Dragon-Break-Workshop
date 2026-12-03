import pathlib, unittest
from unittest import mock

from fixture import modops
import modops_translate as tr, modops_worldqa as wq
import test_action_qa as _a, test_smoke_cht_fill_go as _x


def locked_rename(real):
    return lambda self, target: (_ for _ in ()).throw(PermissionError(13, "access denied", None, 5)) if self.name == tr.FILL_MOD else real(self, target)


class LockedFillSwap(unittest.TestCase):
    def setUp(self):
        self.h = _x.ChtFillGoSmoke("test_real_pipeline_cache_and_exclusion")
        self.h.setUp()
        self.addCleanup(self.h.doCleanups)
        for n in ("ctx", "output", "set_dictionary", "receipt", "read_profile"):
            setattr(self, n, getattr(self.h, n))
        p = mock.patch.object(modops, "FILL_LOCK_DELAY", 0)
        p.start()
        self.addCleanup(p.stop)

    def files(self):
        return {p.relative_to(self.output): p.read_bytes() for p in self.output.rglob("*") if p.is_file()}

    def test_locked_swap_inplace_sync_put_file_and_deactivation(self):
        old = set(modops.generate_cht_fill(self.ctx)["plugins"])
        self.set_dictionary({"Iron Sword": "鐵劍"})
        calls, fake = [], locked_rename(pathlib.Path.rename)
        with mock.patch.object(pathlib.Path, "rename", lambda s, t: (calls.append(1) if s.name == tr.FILL_MOD else None, fake(s, t))[1]):
            res = modops.go_cht_fill(self.ctx)
        new = set(res["plugins"])
        self.assertEqual((modops.FILL_LOCK_RETRIES, False, 1, new, True),
                         (len(calls), res["cached"], len(new), set(self.receipt()["plugins"]), modops.generate_cht_fill(self.ctx)["cached"]))
        self.assertTrue(all(not (self.output / n).exists() for n in old - new) and all((self.output / n).is_file() for n in new))
        self.assertIn("+" + tr.FILL_MOD, (self.ctx.profile_dir / "modlist.txt").read_text())

        before, f_snap = self.read_profile(), self.files()
        self.set_dictionary({"Iron Sword": "鋼劍"})
        with mock.patch.object(pathlib.Path, "rename", locked_rename(pathlib.Path.rename)), \
             mock.patch.object(modops, "_sync_fill_dir", side_effect=[OSError("locked file"), None]), \
             mock.patch("builtins.print") as printed:
            self.assertIsNone(modops.go_cht_fill(self.ctx))
        txt = " ".join(str(c) for c in printed.call_args_list)
        self.assertTrue("CHT_FILL_STALE_LOCKED" in txt and "deactivated" not in txt and self.read_profile() == before and self.files() == f_snap)

        folder = self.h.base / "putfile"
        folder.mkdir()
        src, dst = folder / "src.txt", folder / "dest.txt"
        src.write_bytes(b"new")
        dst.write_bytes(b"old")
        real_rep, rc = modops.os.replace, []
        with mock.patch.object(modops.os, "replace", lambda a, b: rc.append(1) or ((_ for _ in ()).throw(PermissionError(13, "denied", None, 5)) if len(rc) < 3 else real_rep(a, b))):
            modops._put_file(src, dst)
        self.assertEqual(b"new", dst.read_bytes())
        dst.write_bytes(b"old")
        with mock.patch.object(modops.os, "replace", side_effect=PermissionError(13, "denied", None, 5)):
            modops._put_file(src, dst)
        self.assertEqual((b"new", ["src.txt", "dest.txt"]), (dst.read_bytes(), sorted((p.name for p in folder.iterdir()), reverse=True)))

        gen = modops.generate_cht_fill(self.ctx)
        b_deact = self.read_profile()
        self.set_dictionary({"Iron Sword": "鐵劍"})
        with mock.patch.object(modops, "_swap_fill_dir", side_effect=OSError(2, "gone")):
            self.assertIsNone(modops.go_cht_fill(self.ctx))
        self.h.assert_disabled(b_deact, gen["plugins"])


class SprintRetap(unittest.TestCase):
    class Bridge(_a.Bridge):
        retapped = never = False
        def request(self, cmd, **kw):
            reply = super().request(cmd, **kw)
            if cmd == "state" and not self.retapped:
                reply.update(sprinting=False, moving_forward=True, running=True)
            return reply
        await_state = _a.PollingBridge.await_state

    class Sender(_a.Sender):
        def retap(self, code):
            self.events.append(("retap", code))
            if not self.bridge.never:
                self.bridge.retapped = self.bridge.state["sprinting"] = True

    def test_sprint_retap_recovery_and_bounded_exhaustion(self):
        for never in (False, True):
            def factory(clock, never=never):
                b = self.Bridge(clock)
                b.never = never
                return b
            with mock.patch.object(_a, "Sender", self.Sender):
                res, sender, _ = _a.ActionQAOffline("run_actions").run_actions(bridge_factory=factory)
            row = res["groups"][1]
            if not never:
                self.assertEqual(("PASS", 1, True, 1),
                                 (res["status"], row["sprint_retaps"], row["during"]["sprinting"],
                                  sum(1 for e in sender.events if isinstance(e, tuple) and e[0] == "retap")))
                self.assertNotIn("failing_criterion", row)
            else:
                self.assertEqual(("UNVERIFIED", "sprinting_true", wq.SPRINT_MAX_RETAPS),
                                 (res["status"], row["failing_criterion"], row["sprint_retaps"]))


if __name__ == "__main__":
    unittest.main()
