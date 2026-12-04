"""S1-H1 (T5): a second go on a current install changes nothing, and a missing or"""
import contextlib, io, unittest
from unittest import mock
from fixture import FakeMO2, modops
import modops_requirements, modops_stability, modops_worldqa
def fake_launch(ctx, **_kwargs):
    modops.game_save_backup(ctx)
    modops.game_launch_claim(ctx)
    modops.game_pid_observed(ctx, {4242})
    ctx._last_game_launch = {"booted": True, "game_closed": True, "focus_incidents": [], "ime": {"status": "IME_UNVERIFIED"}}
    return True
def fake_world(ctx, **_kwargs):
    modops.game_save_backup(ctx)
    modops.game_launch_claim(ctx)
    modops.game_pid_observed(ctx, {4242})
    return {"startup": {"status": "PASS", "reason": "STARTUP_PASS"}, "profile_restored": True, "game_closed": True, "status": "PASS"}
class GoIdempotenceTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.official_font_assets()
        self.catalog([])
        self.args.no_world_qa, self.args.qa_save = True, None
    def patches(self):
        audit_res = lambda ctx: (modops.read_catalogue(ctx), { "summary": {"satisfied": 0, "auto_added": 0, "waiting_for_download": 0, "blocked": 0}, "parents": [], "fallback": False})
        return [ mock.patch.object(modops.Context, "validate_live"), mock.patch.object(modops, "repair_mod_acls"), mock.patch.object(modops, "ensure_7zip", return_value=self.base / "7za.exe"), mock.patch.object(modops, "ensure_skse"), mock.patch.object(modops, "ensure_engine_part2"), mock.patch.object(modops, "check_skse_sources", return_value=[]), mock.patch.object(modops, "acquire", return_value={}), mock.patch.object(modops, "go_loot", return_value={"status": "SKIPPED"}), mock.patch("modops_mcm.apply", return_value={"blockers": []}), mock.patch("modops_models.detect", return_value={"schema": "modops.models.v1", "backends": [], "jobs": {"translate": [], "vision": []}, "billing_guard": "FREE_SUBSCRIPTION_OR_CPU_ONLY", "model_count": 0}), mock.patch.object(modops, "generate", return_value=False), mock.patch.object(modops, "launch", side_effect=fake_launch), mock.patch.object(modops, "prune"), mock.patch.object(modops_worldqa, "world_qa", side_effect=fake_world), mock.patch.object(modops_stability, "hardware_report", return_value={"free_ram_gb": 32.0}), mock.patch.object(modops_stability, "disk_preflight", return_value={"warnings": []}), mock.patch.object(modops_stability, "capacity", return_value={"over_capacity": False}), mock.patch.object(modops_stability, "tune", return_value={}), mock.patch.object(modops_stability, "skse_scan", return_value={}), mock.patch.object(modops_stability, "grass_precache", return_value={"status": "PREGENERATED"}), mock.patch.object(modops_stability, "baseline_status", return_value={"ready": True, "blockers": [], "unverified": []}), mock.patch.object(modops_stability, "soak", return_value={"status": "PASS"}), mock.patch.object(modops_requirements, "audit", side_effect=audit_res), mock.patch.object(modops_requirements, "print_summary", return_value="[requirements] audited"), ]
    def go(self):
        out = io.StringIO()
        with contextlib.ExitStack() as stack:
            for patch in self.patches():
                stack.enter_context(patch)
            stack.enter_context(contextlib.redirect_stdout(out))
            code = modops.run_go(self.args)
        return code, out.getvalue()
    def profile_bytes(self):
        return {n: (self.ctx.profile_dir / n).read_bytes() for n in ("modlist.txt", "plugins.txt") if (self.ctx.profile_dir / n).is_file()}
    def test_second_go_on_current_install_changes_nothing(self):
        self.assertEqual(0, self.go()[0])
        before = self.profile_bytes()
        self.assertEqual({"modlist.txt", "plugins.txt"}, set(before))
        second_code, output = self.go()
        self.assertEqual(0, second_code)
        self.assertEqual(before, self.profile_bytes())
        self.assertIn("[requirements] audited", output)
        self.assertNotIn("INSTALLED", output)
        self.assertNotIn("[acquire] FETCH", output)
class MissingArchiveTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.official_font_assets()
    def run_inventory(self, row, matches):
        self.catalog([row])
        out = io.StringIO()
        cli = ["go", "--acquire-only", "--profile", "Smoke", "--catalog", str(self.ctx.catalogue), "--mo2", str(self.mo2), "--game-root", str(self.game), "--ini-dir", str(self.ini), "--downloads", str(self.ctx.downloads), "--backup-dir", str(self.ctx.backup), "--tools-dir", str(self.ctx.tools)]
        audit_res = lambda ctx: (modops.read_catalogue(ctx), { "summary": {"satisfied": 1, "auto_added": 0, "waiting_for_download": 0, "blocked": 0}, "parents": [], "fallback": False})
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(modops_requirements, "audit", side_effect=audit_res))
            stack.enter_context(mock.patch.object(modops_requirements, "print_summary", return_value="[requirements] audited"))
            stack.enter_context(mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda digests: {d: matches.get(d, []) for d in digests}))
            stack.enter_context(mock.patch.object(modops, "download_verified", side_effect=modops.ModopsError("offline test fetch")))
            for name in ("install_one", "ensure_7zip", "ensure_skse", "snapshot", "write_profile", "launch", "go_loot"):
                stack.enter_context(mock.patch.object(modops, name, side_effect=AssertionError(name + " forbidden")))
            stack.enter_context(mock.patch.object(modops, "require_job_breakaway", side_effect=AssertionError("no game job")))
            stack.enter_context(contextlib.redirect_stdout(out))
            code = modops.main(cli)
        return code, out.getvalue()
    def test_missing_and_mismatched_archives_write_click_page_and_exit_3(self):
        row = self.entry("Gated Nexus", kind="nexus", modid=303, fileid=404, archive="gated.zip", plugins=["GatedNexus.esp"])
        code, output = self.run_inventory(row, {})
        self.assertEqual(3, code)
        self.assertIn("MISSING 303:404", output)
        page = (self.ctx.downloads / "modops-nexus-click.html").read_text(encoding="utf-8")
        self.assertIn("mods/303?tab=files&amp;file_id=404", page)
        self.assertEqual([], list((self.mo2 / "mods").iterdir()))
        archive = self.ctx.downloads / "gated.zip"
        archive.write_bytes(b"PK corrupted download")
        code, output = self.run_inventory(row, {"f" * 32: [{"modId": 303, "fileId": 404}]})
        self.assertEqual(3, code)
        self.assertIn("MISSING 303:404", output)
        self.assertNotIn("FOUND entry=Gated Nexus", output)
        self.assertTrue((self.ctx.downloads / "modops-nexus-click.html").is_file())
        self.assertEqual([], list((self.mo2 / "mods").iterdir()))
        self.assertEqual(b"PK corrupted download", archive.read_bytes())
if __name__ == "__main__":
    unittest.main()
