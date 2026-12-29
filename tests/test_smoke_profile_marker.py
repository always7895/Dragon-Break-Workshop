import contextlib, io, unittest
from unittest import mock
from fixture import FakeMO2, modops, po, put, rbytes, md, ae, af, at
import modops_requirements

class GoProfileMarkerSmoke(FakeMO2, unittest.TestCase):
    OWNED, LEFTOVERS = {"schema": "modops.minimal-profile.v1", "profile": "Smoke"}, ("modops-requirements.json", "modops-requirements-cache.json")
    def marker(self): return self.pf(".modops-minimal-profile.json")

    def test_fresh_go_profile_is_owned_before_any_audit_write(self):
        self.catalog([])
        af(self.ctx.profile_dir.exists())
        self.args.acquire_only, calls = True, []
        def audit(ctx):
            ae((self.OWNED, {self.marker().name}), (modops.load_json(self.marker()), {e.name for e in ctx.profile_dir.iterdir()} - {"modops-lean.json"}))
            calls.append("marker-before-audit")
            modops.write_json(ctx.profile_dir / self.LEFTOVERS[0], {"status": "audited"})
            modops.write_json(ctx.profile_dir / self.LEFTOVERS[1], {"cache": True})
            return [], {"summary": {"satisfied": 0, "auto_added": 0, "waiting_for_download": 0, "blocked": 0}}
        with po(modops_requirements, "audit", se=audit), po(modops_requirements, "print_summary", "[requirements] audited"), \
             po(modops, "run_acquire_only_inventory", 0) as inv:
            ae(0, modops.run_go(self.args))
        inv.assert_called_once()
        ae((["marker-before-audit"], self.OWNED, set(self.LEFTOVERS) | {self.marker().name}, False),
                         (calls, modops.load_json(self.marker()), {e.name for e in self.ctx.profile_dir.iterdir()} - {"modops-lean.json"},
                             (self.pf("modlist.txt")).exists()))

    def test_audit_then_failure_allows_second_go_without_deleting_profile(self):
        self.catalog([])
        self.args.acquire_only, calls = True, []
        def audit(ctx):
            ae(self.OWNED, modops.load_json(self.marker()))
            calls.append("audit")
            modops.write_json(ctx.profile_dir / self.LEFTOVERS[0], {"sequence": len(calls)})
            modops.write_json(ctx.profile_dir / self.LEFTOVERS[1], {"cache": True})
            return [], {"summary": {"satisfied": 0, "auto_added": 0, "waiting_for_download": 0, "blocked": 0}}
        with po(modops_requirements, "audit", se=audit), po(modops_requirements, "print_summary", "[requirements] audited"), \
             po(modops, "run_acquire_only_inventory", se=[RuntimeError("synthetic after-audit failure"), 0]) as inv:
            with self.assertRaisesRegex(RuntimeError, "after-audit failure"): modops.run_go(self.args)
            at(
                (modops.load_json(self.marker()) == self.OWNED and all((self.pf(n)).is_file() for n in self.LEFTOVERS))
                and (0) == (modops.run_go(self.args))
            )
        ae((["audit", "audit"], 2, False), (calls, inv.call_count, (self.pf("modops-verify.json")).exists()))

    def test_exact_audit_leftovers_can_be_adopted_without_modifying_them(self):
        for names in ((self.LEFTOVERS[0],), (self.LEFTOVERS[1],), self.LEFTOVERS, ("modops-hardware-report.json", "os-optimize-backup-20261225-01.json")):
            with self.subTest(names=names):
                md(self.ctx.profile_dir)
                originals = {}
                for name in names:
                    payload = ("synthetic audit evidence: " + name).encode("utf-8")
                    put(self.pf(name), payload)
                    originals[name] = payload
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    modops.initialize_go_profile_marker(self.ctx)
                    modops.require_owned_profile(self.ctx)
                ae(("[profile] adopted aborted go leftovers in Smoke\n", self.OWNED, originals),
                                 (out.getvalue(), modops.load_json(self.marker()), {n: rbytes(self.pf(n)) for n in names}))
                for f in self.ctx.profile_dir.iterdir(): f.unlink()
                self.ctx.profile_dir.rmdir()

    def test_foreign_empty_and_extra_content_stay_refused(self):
        for kind in ("empty", "modlist.txt", "plugins.txt", "extra.json", "subdirectory", "foreign-marker", "other-plus-allowed"):
            with self.subTest(kind=kind):
                self.ctx.profile = "Case-" + kind
                self.ctx.profile_dir = self.mo2 / "profiles" / self.ctx.profile
                self.ctx.profile_dir.mkdir()
                if kind in ("modlist.txt", "plugins.txt", "extra.json"): put(self.pf(kind), b"foreign content")
                elif kind == "subdirectory":
                    (self.pf(self.LEFTOVERS[0])).write_bytes(b"report")
                    (self.pf("logs")).mkdir()
                elif kind == "foreign-marker":
                    modops.write_json(self.pf(".modops-minimal-profile.json"), {"schema": "foreign-profile", "profile": self.ctx.profile})
                elif kind == "other-plus-allowed":
                    (self.pf(self.LEFTOVERS[0])).write_bytes(b"report")
                    put(self.pf("extra.json"), b"extra")
                before = {i.name for i in self.ctx.profile_dir.iterdir()}
                with self.assertRaisesRegex(modops.ModopsError, "not a minimal-owned profile"):
                    modops.initialize_go_profile_marker(self.ctx)
                    modops.require_owned_profile(self.ctx)
                ae(before, {i.name for i in self.ctx.profile_dir.iterdir()})
                if kind != "foreign-marker": af((self.pf(".modops-minimal-profile.json")).exists())

    def test_dry_run_and_fresh_owned_profile(self):
        self.catalog([])
        self.args.dry_run = True
        af(self.ctx.profile_dir.exists())
        with contextlib.redirect_stdout(io.StringIO()) as result: ae(0, modops.run_go(self.args))
        at("DRY-RUN" in result.getvalue() and not self.ctx.profile_dir.exists() and not modops._go_lock_paths(self.ctx)[0].exists())
        modops.initialize_go_profile_marker(self.ctx)
        owned = self.marker().read_bytes()
        put(self.pf("modlist.txt"), b"+already-managed\n")
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            modops.initialize_go_profile_marker(self.ctx)
            modops.require_owned_profile(self.ctx)
        ae(("", owned, b"+already-managed\n"), (stdout.getvalue(), self.marker().read_bytes(), rbytes(self.pf("modlist.txt"))))
