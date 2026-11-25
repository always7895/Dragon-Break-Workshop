"""Profile ownership markers must predate go audit writes, without adopting foreign profiles."""
import contextlib
import io
import unittest
from unittest import mock

from fixture import FakeMO2, modops
import modops_requirements


class GoProfileMarkerSmoke(FakeMO2, unittest.TestCase):
    OWNED = {"schema": "modops.minimal-profile.v1", "profile": "Smoke"}
    LEFTOVERS = ("modops-requirements.json", "modops-requirements-cache.json")

    def marker(self):
        return self.ctx.profile_dir / ".modops-minimal-profile.json"

    def test_fresh_go_profile_is_owned_before_any_audit_write(self):
        self.catalog([])
        self.assertFalse(self.ctx.profile_dir.exists())
        audit_calls = []

        def audit(ctx):
            self.assertEqual(self.OWNED, modops.load_json(self.marker()))
            self.assertEqual([self.marker().name],
                             [entry.name for entry in ctx.profile_dir.iterdir()])
            audit_calls.append("marker-before-audit")
            modops.write_json(ctx.profile_dir / self.LEFTOVERS[0], {"status": "audited"})
            modops.write_json(ctx.profile_dir / self.LEFTOVERS[1], {"cache": True})
            return [], {"summary": {"satisfied": 0, "auto_added": 0,
                                    "waiting_for_download": 0, "blocked": 0}}

        self.args.acquire_only = True
        with mock.patch.object(modops_requirements, "audit", side_effect=audit), \
             mock.patch.object(modops_requirements, "print_summary",
                               return_value="[requirements] audited"), \
             mock.patch.object(modops, "run_acquire_only_inventory",
                               return_value=0) as inventory:
            self.assertEqual(0, modops.run_go(self.args))
        self.assertEqual(["marker-before-audit"], audit_calls)
        inventory.assert_called_once()
        self.assertEqual(self.OWNED, modops.load_json(self.marker()))
        self.assertEqual(set(self.LEFTOVERS) | {self.marker().name},
                         {entry.name for entry in self.ctx.profile_dir.iterdir()})
        self.assertFalse((self.ctx.profile_dir / "modlist.txt").exists())

    def test_audit_then_failure_allows_second_go_without_deleting_profile(self):
        self.catalog([])
        self.args.acquire_only = True
        calls = []

        def audit(ctx):
            self.assertEqual(self.OWNED, modops.load_json(self.marker()))
            calls.append("audit")
            modops.write_json(ctx.profile_dir / self.LEFTOVERS[0],
                              {"sequence": len(calls)})
            modops.write_json(ctx.profile_dir / self.LEFTOVERS[1], {"cache": True})
            return [], {"summary": {"satisfied": 0, "auto_added": 0,
                                    "waiting_for_download": 0, "blocked": 0}}

        with mock.patch.object(modops_requirements, "audit", side_effect=audit), \
             mock.patch.object(modops_requirements, "print_summary",
                               return_value="[requirements] audited"), \
             mock.patch.object(modops, "run_acquire_only_inventory",
                               side_effect=[RuntimeError("synthetic after-audit failure"), 0]) as inventory:
            with self.assertRaisesRegex(RuntimeError, "after-audit failure"):
                modops.run_go(self.args)
            self.assertEqual(self.OWNED, modops.load_json(self.marker()))
            self.assertTrue(all((self.ctx.profile_dir / name).is_file()
                                for name in self.LEFTOVERS))
            self.assertEqual(0, modops.run_go(self.args))
        self.assertEqual(["audit", "audit"], calls)
        self.assertEqual(2, inventory.call_count)
        self.assertFalse((self.ctx.profile_dir / "modops-verify.json").exists())

    def test_exact_audit_leftovers_can_be_adopted_without_modifying_them(self):
        for names in ((self.LEFTOVERS[0],), (self.LEFTOVERS[1],), self.LEFTOVERS):
            with self.subTest(names=names):
                self.ctx.profile_dir.mkdir(exist_ok=True)
                originals = {}
                for name in names:
                    path = self.ctx.profile_dir / name
                    payload = ("synthetic audit evidence: " + name).encode("utf-8")
                    path.write_bytes(payload)
                    originals[name] = payload
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    modops.initialize_go_profile_marker(self.ctx)
                    modops.require_owned_profile(self.ctx)
                self.assertEqual("[profile] adopted aborted go leftovers in Smoke\n",
                                 output.getvalue())
                self.assertEqual(self.OWNED, modops.load_json(self.marker()))
                self.assertEqual(originals,
                                 {name: (self.ctx.profile_dir / name).read_bytes()
                                  for name in names})
                for file in self.ctx.profile_dir.iterdir():
                    file.unlink()
                self.ctx.profile_dir.rmdir()

    def test_foreign_empty_and_extra_content_stay_refused(self):
        cases = ("empty", "modlist.txt", "plugins.txt", "extra.json",
                 "subdirectory", "foreign-marker", "other-plus-allowed")
        for kind in cases:
            with self.subTest(kind=kind):
                self.ctx.profile = "Case-" + kind
                self.ctx.profile_dir = self.mo2 / "profiles" / self.ctx.profile
                self.ctx.profile_dir.mkdir()
                if kind in ("modlist.txt", "plugins.txt", "extra.json"):
                    (self.ctx.profile_dir / kind).write_bytes(b"foreign content")
                if kind == "subdirectory":
                    (self.ctx.profile_dir / self.LEFTOVERS[0]).write_bytes(b"report")
                    (self.ctx.profile_dir / "logs").mkdir()
                if kind == "foreign-marker":
                    modops.write_json(self.ctx.profile_dir /
                                      ".modops-minimal-profile.json",
                                      {"schema": "foreign-profile", "profile": self.ctx.profile})
                if kind == "other-plus-allowed":
                    (self.ctx.profile_dir / self.LEFTOVERS[0]).write_bytes(b"report")
                    (self.ctx.profile_dir / "extra.json").write_bytes(b"extra")
                before = {item.name for item in self.ctx.profile_dir.iterdir()}
                with self.assertRaisesRegex(modops.ModopsError,
                                            "not a minimal-owned profile"):
                    modops.initialize_go_profile_marker(self.ctx)
                    modops.require_owned_profile(self.ctx)
                self.assertEqual(before,
                                 {item.name for item in self.ctx.profile_dir.iterdir()})
                if kind != "foreign-marker":
                    self.assertFalse((self.ctx.profile_dir /
                                      ".modops-minimal-profile.json").exists())

    def test_dry_run_creates_no_marker_profile_or_go_lock(self):
        self.catalog([])
        self.args.dry_run = True
        self.assertFalse(self.ctx.profile_dir.exists())
        with contextlib.redirect_stdout(io.StringIO()) as result:
            self.assertEqual(0, modops.run_go(self.args))
        self.assertIn("DRY-RUN", result.getvalue())
        self.assertFalse(self.ctx.profile_dir.exists())
        self.assertFalse(modops._go_lock_paths(self.ctx)[0].exists())

    def test_fresh_owned_profile_is_not_adopted_again_or_rewritten(self):
        modops.initialize_go_profile_marker(self.ctx)
        marker = self.marker()
        owned = marker.read_bytes()
        (self.ctx.profile_dir / "modlist.txt").write_bytes(b"+already-managed\n")
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            modops.initialize_go_profile_marker(self.ctx)
            modops.require_owned_profile(self.ctx)
        self.assertEqual("", stdout.getvalue())
        self.assertEqual(owned, marker.read_bytes())
        self.assertEqual(b"+already-managed\n",
                         (self.ctx.profile_dir / "modlist.txt").read_bytes())


if __name__ == "__main__":
    unittest.main()
