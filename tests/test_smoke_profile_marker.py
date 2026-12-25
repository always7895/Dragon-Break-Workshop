"""Profile ownership markers must predate go audit writes, without adopting foreign profiles."""
import contextlib, io, unittest
from unittest import mock
from fixture import FakeMO2, modops
import modops_requirements

class GoProfileMarkerSmoke(FakeMO2, unittest.TestCase):
    OWNED, LEFTOVERS = {"schema": "modops.minimal-profile.v1", "profile": "Smoke"}, ("modops-requirements.json", "modops-requirements-cache.json")
    def marker(self): return self.ctx.profile_dir / ".modops-minimal-profile.json"

    def test_fresh_go_profile_is_owned_before_any_audit_write(self):
        self.catalog([])
        self.assertFalse(self.ctx.profile_dir.exists())
        self.args.acquire_only, calls = True, []
        def audit(ctx):
            self.assertEqual((self.OWNED, {self.marker().name}), (modops.load_json(self.marker()), {e.name for e in ctx.profile_dir.iterdir()} - {"modops-lean.json"}))
            calls.append("marker-before-audit")
            modops.write_json(ctx.profile_dir / self.LEFTOVERS[0], {"status": "audited"})
            modops.write_json(ctx.profile_dir / self.LEFTOVERS[1], {"cache": True})
            return [], {"summary": {"satisfied": 0, "auto_added": 0, "waiting_for_download": 0, "blocked": 0}}
        with mock.patch.object(modops_requirements, "audit", side_effect=audit), mock.patch.object(modops_requirements, "print_summary", return_value="[requirements] audited"), \
             mock.patch.object(modops, "run_acquire_only_inventory", return_value=0) as inv:
            self.assertEqual(0, modops.run_go(self.args))
        inv.assert_called_once()
        self.assertEqual((["marker-before-audit"], self.OWNED, set(self.LEFTOVERS) | {self.marker().name}, False),
                         (calls, modops.load_json(self.marker()), {e.name for e in self.ctx.profile_dir.iterdir()} - {"modops-lean.json"}, (self.ctx.profile_dir / "modlist.txt").exists()))

    def test_audit_then_failure_allows_second_go_without_deleting_profile(self):
        self.catalog([])
        self.args.acquire_only, calls = True, []
        def audit(ctx):
            self.assertEqual(self.OWNED, modops.load_json(self.marker()))
            calls.append("audit")
            modops.write_json(ctx.profile_dir / self.LEFTOVERS[0], {"sequence": len(calls)})
            modops.write_json(ctx.profile_dir / self.LEFTOVERS[1], {"cache": True})
            return [], {"summary": {"satisfied": 0, "auto_added": 0, "waiting_for_download": 0, "blocked": 0}}
        with mock.patch.object(modops_requirements, "audit", side_effect=audit), mock.patch.object(modops_requirements, "print_summary", return_value="[requirements] audited"), \
             mock.patch.object(modops, "run_acquire_only_inventory", side_effect=[RuntimeError("synthetic after-audit failure"), 0]) as inv:
            with self.assertRaisesRegex(RuntimeError, "after-audit failure"): modops.run_go(self.args)
            self.assertTrue(modops.load_json(self.marker()) == self.OWNED and all((self.ctx.profile_dir / n).is_file() for n in self.LEFTOVERS))
            self.assertEqual(0, modops.run_go(self.args))
        self.assertEqual((["audit", "audit"], 2, False), (calls, inv.call_count, (self.ctx.profile_dir / "modops-verify.json").exists()))

    def test_exact_audit_leftovers_can_be_adopted_without_modifying_them(self):
        for names in ((self.LEFTOVERS[0],), (self.LEFTOVERS[1],), self.LEFTOVERS, ("modops-hardware-report.json", "os-optimize-backup-20261225-01.json")):
            with self.subTest(names=names):
                self.ctx.profile_dir.mkdir(exist_ok=True)
                originals = {}
                for name in names:
                    payload = ("synthetic audit evidence: " + name).encode("utf-8")
                    (self.ctx.profile_dir / name).write_bytes(payload)
                    originals[name] = payload
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    modops.initialize_go_profile_marker(self.ctx)
                    modops.require_owned_profile(self.ctx)
                self.assertEqual(("[profile] adopted aborted go leftovers in Smoke\n", self.OWNED, originals),
                                 (out.getvalue(), modops.load_json(self.marker()), {n: (self.ctx.profile_dir / n).read_bytes() for n in names}))
                for f in self.ctx.profile_dir.iterdir(): f.unlink()
                self.ctx.profile_dir.rmdir()

    def test_foreign_empty_and_extra_content_stay_refused(self):
        for kind in ("empty", "modlist.txt", "plugins.txt", "extra.json", "subdirectory", "foreign-marker", "other-plus-allowed"):
            with self.subTest(kind=kind):
                self.ctx.profile = "Case-" + kind
                self.ctx.profile_dir = self.mo2 / "profiles" / self.ctx.profile
                self.ctx.profile_dir.mkdir()
                if kind in ("modlist.txt", "plugins.txt", "extra.json"): (self.ctx.profile_dir / kind).write_bytes(b"foreign content")
                elif kind == "subdirectory":
                    (self.ctx.profile_dir / self.LEFTOVERS[0]).write_bytes(b"report")
                    (self.ctx.profile_dir / "logs").mkdir()
                elif kind == "foreign-marker":
                    modops.write_json(self.ctx.profile_dir / ".modops-minimal-profile.json", {"schema": "foreign-profile", "profile": self.ctx.profile})
                elif kind == "other-plus-allowed":
                    (self.ctx.profile_dir / self.LEFTOVERS[0]).write_bytes(b"report")
                    (self.ctx.profile_dir / "extra.json").write_bytes(b"extra")
                before = {i.name for i in self.ctx.profile_dir.iterdir()}
                with self.assertRaisesRegex(modops.ModopsError, "not a minimal-owned profile"):
                    modops.initialize_go_profile_marker(self.ctx)
                    modops.require_owned_profile(self.ctx)
                self.assertEqual(before, {i.name for i in self.ctx.profile_dir.iterdir()})
                if kind != "foreign-marker": self.assertFalse((self.ctx.profile_dir / ".modops-minimal-profile.json").exists())

    def test_dry_run_and_fresh_owned_profile(self):
        self.catalog([])
        self.args.dry_run = True
        self.assertFalse(self.ctx.profile_dir.exists())
        with contextlib.redirect_stdout(io.StringIO()) as result: self.assertEqual(0, modops.run_go(self.args))
        self.assertTrue("DRY-RUN" in result.getvalue() and not self.ctx.profile_dir.exists() and not modops._go_lock_paths(self.ctx)[0].exists())
        modops.initialize_go_profile_marker(self.ctx)
        owned = self.marker().read_bytes()
        (self.ctx.profile_dir / "modlist.txt").write_bytes(b"+already-managed\n")
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            modops.initialize_go_profile_marker(self.ctx)
            modops.require_owned_profile(self.ctx)
        self.assertEqual(("", owned, b"+already-managed\n"), (stdout.getvalue(), self.marker().read_bytes(), (self.ctx.profile_dir / "modlist.txt").read_bytes()))
