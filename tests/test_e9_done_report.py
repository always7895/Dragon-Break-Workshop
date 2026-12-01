"""E9: the done report, with fake report files only (no game, no live profile writes)."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import modops_done  # noqa: E402
import modops_loggates  # noqa: E402
import modops_conflict_patch  # noqa: E402

PG_BODY = {"BodySlide.receipt": "fp1"}
CS_FILE = "C:/MO2/mods/CS/SKSE/Plugins/CommunityShaders/SettingsUser.json"
PRE_PIDS, FINAL_PIDS = [101], [202]


def conflict_summary(**override):
    """The summary the real writer (modops_conflict_patch.summarize) produces for a clean run."""
    result = {"analysis": {"conflict_records": 5, "classes": {"A": 5}, "classes_sum": 5,
                           "invariant_ok": True, "errors": []},
              "items": [], "leveled": 0, "parts": [], "skipped": [], "group_notes": []}
    summary = modops_conflict_patch.summarize(result)
    summary["vmad_fix"] = {"configured": 1, "skipped": 0, "invariant": True}
    summary.update(override)
    return summary


def e4_wrap(**statuses):
    """A modops-world.json log_gates record, merged by the real merge_e4."""
    rows = {"papyrus": {"status": "PASS", "unlisted_stack_blocks": 0, "blocking_stack_blocks": 0},
            "engine_fixes_preload": {"status": "PASS", "reason": "D3DX9_PRELOAD_OK"},
            "community_shaders": {"status": "PASS", "reason": "CS_CLEAN_ACTIVE"},
            "skse_cosave": {"status": "PASS", "reason": "SKSE_PLUGIN_LIST_CLEAN"}}
    rows.update(statuses)
    return modops_loggates.merge_e4({"status": "PASS"}, rows)


def good_go_report():
    return {"schema": "modops.verify.v1", "mode": "VERIFY", "result": "VERIFY_PASS",
            "game_pids": list(PRE_PIDS), "pagefile": {"status": "REPORTED", "commit_limit_gb": 96.0},
            "new_game_e3": "PASS"}


def good_reports():
    """Every report file a fully passing run leaves behind. A value of None means the file is absent."""
    return {
        "modops-lod-run.json": {"status": "CURRENT", "fingerprint": "lodfp", "pending": []},
        "modops-lod-gates.json": {"status": "PASS", "fingerprint": "lodfp", "problems": []},
        "modops-lod-auto.json": {"status": "CURRENT", "input_fingerprint": "lodfp"},
        "modops-loot.json": {"status": "PASS"},
        "modops-world.json": {
            "status": "PASS",
            "combat_qa": {"status": "PASS"},
            "perf": {"status": "PASS"},
            "log_gates": e4_wrap(),
            "visits": {"whiterun": {"status": "PASS"}, "dungeon": {"status": "PASS"}},
        },
        "modops-textures.json": {"purple_gate": "PASS"},
        "modops-finalscan.json": {"schema": "modops.finalscan.v1", "ok": True,
                                  "counts": {"english_left": 0, "japanese_left": 0, "raw_keys": 0,
                                             "translation_file_problems": 0, "allowlist_problems": 0}},
        "modops-e5.json": {"merge_status": "GENERATED",
                           "winners": {"status": "PASS", "skeleton": [{"winner": "XPMSSE"}]}},
        "modops-mcm-verify.json": {"status": "PASS"},
        "modops-newgame-e3.json": {"status": "PASS", "cosave": {"status": "PASS"},
                                   "reload_cosave": {"status": "PASS"}, "cosave_log": {"status": "PASS"}},
        "modops-second-go.json": {"status": "PASS", "rebuilt": [], "compared": "abc123",
                                  "generated_at": "2099-01-01T00:00:00+00:00"},
        "modops-refcount.json": {"status": "REPORT", "total": 1234, "spec_count": 99,
                                 "missing": [], "unreadable": []},
        "modops-generator-ownership.json": {"schema": "modops.generator-ownership.v1", "problems": []},
        "modops-autogen.json": {"easynpc": {"status": "CURRENT"}},
        "modops-skse-scan.json": {"dlls": [{"mod": "SKSE", "dll": "a.dll", "status": "LOADED",
                                            "effective": True, "winner": "SKSE"}],
                                  "unreadable_mods": []},
        "modops-masters.json": {"schema": "modops.masters.v1", "deactivated": [], "missing_masters": []},
        "modops-grass-auto.json": {"status": "DONE", "fingerprint": "grassfp"},
        "modops-deleted-records.json": {"status": "WARN", "udr": {"winning": 3},
                                        "navmesh": {"winning_deleted": [], "official_winning_deleted": [{}]}},
    }


ALLOWLISTS = {
    "config/log-gate-allowlists.json": {"papyrus_stack_allowlist": [
        {"pattern": "x", "script": "y", "reason": "benign probe"}]},
    "config/texture-qa-allowlist.json": {"schema": "s", "entries": [
        {"mod": "m", "reason": "runtime screenshot"}]},
}

PGPATCHER_RECEIPT = Path("mods") / "PGPatcher Output" / ".modops-generate.json"
CONFLICT_RECEIPT = Path("mods") / "ModOps - Conflict Patch" / ".modops-generate.json"
CS_OK = {"changes": [{"file": "C:/MO2/mods/Other/EngineFixes.toml", "key": "x"}], "notes": [], "dry_run": True}


class DoneReportTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.profile = self.root / "profile"
        self.profile.mkdir()
        self.mo2 = self.root / "mo2"
        (self.mo2 / "mods" / "PGPatcher Output").mkdir(parents=True)
        (self.mo2 / "mods" / "ModOps - Conflict Patch").mkdir(parents=True)
        self.catalogue = self.root / "catalogue.json"
        self.catalogue.write_text("{}", encoding="utf-8")
        self.ctx = SimpleNamespace(profile_dir=self.profile, mo2=self.mo2, catalogue=self.catalogue,
                                   ini=self.root / "ini", game=self.root / "game")
        self.reports = good_reports()
        self.allow_root = self.root / "repo"
        for rel, data in ALLOWLISTS.items():
            path = self.allow_root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data), encoding="utf-8")
        (self.mo2 / PGPATCHER_RECEIPT).write_text(json.dumps({"body_inputs": PG_BODY}), encoding="utf-8")
        self.write_conflict_receipt(conflict_summary())

    def tearDown(self):
        self._tmp.cleanup()

    def write_conflict_receipt(self, summary):
        (self.mo2 / CONFLICT_RECEIPT).write_text(json.dumps({"schema": "r", "summary": summary}),
                                                 encoding="utf-8")

    def write_profile(self, overrides=None):
        reports = dict(self.reports)
        reports.update(overrides or {})
        for name, data in reports.items():
            path = self.profile / name
            if data is None:
                if path.exists():
                    path.unlink()
                continue
            path.write_text(json.dumps(data), encoding="utf-8")

    def run_report(self, overrides=None, *, lod_fp="lodfp", body=PG_BODY, write_reports=True, go_report="good",
                   go_started=None, pipeline_started=None, from_go=False, cs=CS_OK, grass_fp="grassfp", grass_cache="ALREADY_DONE"):
        if write_reports:
            self.write_profile(overrides)
        if go_report == "good":
            go_report = good_go_report()
        with mock.patch.object(modops_done, "_current_lod_fingerprint", return_value=lod_fp), \
                mock.patch.object(modops_done, "_current_body_fingerprints", return_value=body), \
                mock.patch.object(modops_done, "_current_grass_fingerprint", return_value=grass_fp), \
                mock.patch.object(modops_done, "_grass_cache_status", return_value=grass_cache), \
                mock.patch.object(modops_done, "_cs_dry_run", return_value=cs), \
                mock.patch.object(modops_done, "REPO_ROOT", self.allow_root):
            return modops_done.done_report(self.ctx, go_report, go_started=go_started,
                                            pipeline_started=pipeline_started, from_go=from_go, write=False)

    def row(self, report, rid):
        matches = [r for r in report["rows"] if r["id"] == rid]
        self.assertEqual(len(matches), 1, rid)
        return matches[0]

    def assert_row(self, report, rid, status):
        row = self.row(report, rid)
        self.assertEqual(row["status"], status, f"{rid}: {row['reason']}")
        self.assertEqual(report["status"], "DONE" if all(r["status"] == "DONE" for r in report["rows"]) else "NOT_DONE")
        return row

    # --- all done -------------------------------------------------------------------------
    def test_all_criteria_done(self):
        report = self.run_report()
        self.assertEqual(report["status"], "DONE", [r for r in report["rows"] if r["status"] != "DONE"])
        self.assertIn("全部完成", report["summary_zh"])
        self.assertIn("關鍵項目", report["summary_zh"])

    def test_writes_modops_done_json(self):
        self.write_profile()
        with mock.patch.object(modops_done, "_current_lod_fingerprint", return_value="lodfp"), \
                mock.patch.object(modops_done, "_current_body_fingerprints", return_value=PG_BODY), \
                mock.patch.object(modops_done, "_current_grass_fingerprint", return_value="grassfp"), \
                mock.patch.object(modops_done, "_cs_dry_run", return_value=CS_OK), \
                mock.patch.object(modops_done, "REPO_ROOT", self.allow_root):
            report = modops_done.done_report(self.ctx, good_go_report())
        written = json.loads((self.profile / "modops-done.json").read_text(encoding="utf-8"))
        self.assertEqual(written["status"], report["status"])
        self.assertEqual(written["schema"], "modops.done.v1")

    def test_go_report_defaults_to_ctx_go_report(self):
        self.ctx._go_report = dict(good_go_report(), result="VERIFY_UNVERIFIED")
        report = self.run_report(go_report=None)
        self.assert_row(report, "verify", "NOT_DONE")

    def test_summary_is_traditional_chinese_without_english_criteria(self):
        report = self.run_report()
        for row in report["rows"]:
            self.assertNotIn(row["criterion"], report["summary_zh"])
        self.assertIn("GB", report["summary_zh"])
        self.assertIn("未驗證", report["summary_zh"])

    # --- verify (F3) ---------------------------------------------------------------------
    def test_verify_not_pass_is_not_done(self):
        report = self.run_report(go_report=dict(good_go_report(), result="VERIFY_UNVERIFIED"))
        self.assert_row(report, "verify", "NOT_DONE")

    def test_verify_e3_fail_after_pass_is_not_done(self):
        report = self.run_report(go_report=dict(good_go_report(), new_game_e3="FAIL",
                                                post_verify_failure="E3_FAIL"))
        self.assert_row(report, "verify", "NOT_DONE")

    def test_verify_requires_verify_mode(self):
        report = self.run_report(go_report=dict(good_go_report(), mode="PLAY"))
        self.assert_row(report, "verify", "NOT_DONE")

    def test_verify_after_lod_needs_post_lod_launch_evidence(self):
        lod = {"status": "CURRENT", "fingerprint": "lodfp", "pending": ["DynDOLOD Output - E1"]}
        report = self.run_report({"modops-lod-run.json": lod})
        self.assert_row(report, "verify", "NOT_DONE")
        final = dict(good_go_report(), first_verify_launch={"game_pids": list(PRE_PIDS)},
                     first_verify_outcome="VERIFY_PASS", game_pids=list(FINAL_PIDS))
        report = self.run_report({"modops-lod-run.json": lod}, go_report=final)
        self.assert_row(report, "verify", "DONE")
        same = dict(final, game_pids=list(PRE_PIDS))
        report = self.run_report({"modops-lod-run.json": lod}, go_report=same)
        self.assert_row(report, "verify", "NOT_DONE")

    def test_verify_falls_back_to_file_when_no_go_report(self):
        report = self.run_report({"modops-verify.json": good_go_report()}, go_report=None)
        self.assert_row(report, "verify", "DONE")
        (self.profile / "modops-verify.json").unlink()
        report = self.run_report(go_report=None, write_reports=False)
        self.assert_row(report, "verify", "MISSING")

    # --- freshness (F6) ------------------------------------------------------------------
    def test_report_older_than_go_start_is_stale_not_done(self):
        self.write_profile()
        old = time.time() - 3600
        for name in ("modops-loot.json", "modops-newgame-e3.json", "modops-e5.json", "modops-mcm-verify.json",
                     "modops-world.json", "modops-textures.json", "modops-finalscan.json",
                     "modops-deleted-records.json"):
            os.utime(self.profile / name, (old, old))
        report = self.run_report(write_reports=False, go_started=time.time() - 60)
        for rid in ("loot", "newgame_e3", "bodyslide", "xpmsse", "mcm", "world", "combat", "performance",
                    "log_papyrus", "purple", "english_scan", "visits", "deleted_records"):
            row = self.assert_row(report, rid, "NOT_DONE")
            self.assertIn("STALE", row["reason"], rid)
        self.assertIn("舊報告", report["summary_zh"])

    def test_fresh_reports_pass_with_go_start(self):
        report = self.run_report(go_started=time.time() - 60)
        self.assertEqual(report["status"], "DONE", [r for r in report["rows"] if r["status"] != "DONE"])

    # --- deleted records (F11) -----------------------------------------------------------
    def test_deleted_records_fail_or_unverified_is_not_done_and_absent_is_missing(self):
        for status in ("FAIL", "UNVERIFIED"):
            report = self.run_report({"modops-deleted-records.json": {"status": status}})
            self.assert_row(report, "deleted_records", "NOT_DONE")
        report = self.run_report({"modops-deleted-records.json": None})
        self.assert_row(report, "deleted_records", "MISSING")

    # --- lod / grass ---------------------------------------------------------------------
    def test_lod_not_current_is_not_done(self):
        report = self.run_report({"modops-lod-run.json": {"status": "STALE", "fingerprint": "lodfp"}})
        self.assert_row(report, "lod", "NOT_DONE")

    def test_lod_fingerprint_mismatch_is_not_done(self):
        report = self.run_report(lod_fp="other")
        self.assert_row(report, "lod", "NOT_DONE")

    def test_lod_post_gates_fail_missing_or_stale_are_not_done(self):
        failed = {"status": "FAIL", "fingerprint": "lodfp", "problems": ["REFS_OVER_LIMIT: 812000 >= 800000"]}
        report = self.run_report({"modops-lod-gates.json": failed})
        self.assert_row(report, "lod", "NOT_DONE")
        self.assertNotEqual("DONE", report["status"])
        older = {"status": "PASS", "fingerprint": "older", "problems": []}
        self.assert_row(self.run_report({"modops-lod-gates.json": older}), "lod", "NOT_DONE")
        self.assert_row(self.run_report({"modops-lod-gates.json": None}), "lod", "MISSING")

    def test_rolled_back_or_pending_lod_chain_is_not_done(self):
        # modops-lod-run.json stays CURRENT and the gates PASS after a failed final VERIFY.
        for state in ({"status": "ROLLED_BACK", "input_fingerprint": "lodfp"},
                      {"status": "CURRENT", "input_fingerprint": "older"}):
            row = self.assert_row(self.run_report({"modops-lod-auto.json": state}), "lod", "NOT_DONE")
            self.assertIn("LOD chain state", row["reason"])
        self.assert_row(self.run_report({"modops-lod-auto.json": None}), "lod", "MISSING")
        self.write_profile()
        (self.profile / "modops-autogen-fresh.json").write_text("{}", encoding="utf-8")
        row = self.assert_row(self.run_report(write_reports=False), "lod", "NOT_DONE")
        self.assertIn("pending", row["reason"])

    def test_grass_done_from_older_fingerprint_is_not_done(self):
        report = self.run_report(grass_fp="newer", grass_cache="NEEDS_PRECACHE")
        self.assert_row(report, "grass", "NOT_DONE")

    def test_grass_done_receipt_needs_a_ready_loaded_cache(self):
        for status in ("NEEDS_PRECACHE", "NEEDS_CONSUMER_CONFIG"):
            row = self.assert_row(self.run_report(grass_cache=status), "grass", "NOT_DONE")
            self.assertIn(status, row["reason"])
        self.assert_row(self.run_report(grass_cache=None), "grass", "MISSING")
        self.assert_row(self.run_report(grass_cache="PASS"), "grass", "DONE")

    def test_grass_failed_is_not_done(self):
        report = self.run_report({"modops-grass-auto.json": {"status": "FAILED", "fingerprint": "grassfp"}},
                                 grass_cache="NEEDS_PRECACHE")
        self.assert_row(report, "grass", "NOT_DONE")

    def test_grass_pregenerated_without_auto_file_is_done(self):
        report = self.run_report({"modops-grass-auto.json": None}, grass_cache="PREGENERATED")
        self.assert_row(report, "grass", "DONE")

    # --- the rest ------------------------------------------------------------------------
    def test_loot_fallback_is_not_done(self):
        report = self.run_report({"modops-loot.json": {"status": "FALLBACK", "reason": "TimeoutExpired"}})
        row = self.assert_row(report, "loot", "NOT_DONE")
        self.assertIn("FALLBACK", row["reason"])

    def test_papyrus_report_only_unlisted_blocks_stay_done(self):
        world = good_reports()["modops-world.json"]
        world["log_gates"] = e4_wrap(papyrus={"status": "PASS", "unlisted_stack_blocks": 3, "blocking_stack_blocks": 0})
        self.assert_row(self.run_report({"modops-world.json": world}), "log_papyrus", "DONE")

    def test_papyrus_unlisted_dumps_not_done(self):
        world = good_reports()["modops-world.json"]
        world["log_gates"] = e4_wrap(papyrus={"status": "FAIL", "unlisted_stack_blocks": 3, "blocking_stack_blocks": 3})
        report = self.run_report({"modops-world.json": world})
        self.assert_row(report, "log_papyrus", "NOT_DONE")

    def test_world_combat_performance_purple_not_pass_are_not_done(self):
        world = good_reports()["modops-world.json"]
        world["combat_qa"] = {"status": "FAIL"}
        self.assert_row(self.run_report({"modops-world.json": world}), "combat", "NOT_DONE")
        world = good_reports()["modops-world.json"]
        world["perf"] = {"status": "UNVERIFIED"}
        self.assert_row(self.run_report({"modops-world.json": world}), "performance", "NOT_DONE")
        report = self.run_report({"modops-textures.json": {"purple_gate": "FAIL"}})
        self.assert_row(report, "purple", "NOT_DONE")

    def test_visits_row_missing_until_written_and_not_done_on_fail(self):
        world = good_reports()["modops-world.json"]
        del world["visits"]
        self.assert_row(self.run_report({"modops-world.json": world}), "visits", "MISSING")
        world["visits"] = {"whiterun": {"status": "PASS"}, "dungeon": {"status": "FAIL"}}
        self.assert_row(self.run_report({"modops-world.json": world}), "visits", "NOT_DONE")

    def test_english_scan_uses_finalscan_contract(self):
        def scan(**counts):
            base = {"english_left": 0, "japanese_left": 0, "raw_keys": 0, "translation_file_problems": 0,
                    "allowlist_problems": 0}
            base.update(counts)
            return {"schema": "modops.finalscan.v1", "ok": not any(base.values()), "counts": base}
        for counts in ({"english_left": 2}, {"japanese_left": 1}, {"raw_keys": 1}, {"translation_file_problems": 1},
                       {"allowlist_problems": 1}):
            report = self.run_report({"modops-finalscan.json": scan(**counts)})
            self.assert_row(report, "english_scan", "NOT_DONE")
        report = self.run_report({"modops-finalscan.json": {"schema": "modops.finalscan.v1", "ok": True,
                                                            "counts": {"english_left": 0}}})
        self.assert_row(report, "english_scan", "MISSING")
        # an older report without japanese_left cannot show that Japanese text is gone
        report = self.run_report({"modops-finalscan.json": {
            "schema": "modops.finalscan.v1", "ok": True,
            "counts": {"english_left": 0, "raw_keys": 0, "translation_file_problems": 0,
                       "allowlist_problems": 0}}})
        self.assert_row(report, "english_scan", "MISSING")
        report = self.run_report({"modops-finalscan.json": dict(scan(), ok=False)})
        self.assert_row(report, "english_scan", "NOT_DONE")

    def test_e7_absent_makes_english_row_missing(self):
        self.assert_row(self.run_report({"modops-finalscan.json": None}), "english_scan", "MISSING")

    def test_conflict_invariant_from_the_receipt_summary(self):
        self.write_conflict_receipt(conflict_summary(invariant_ok=False))
        self.assert_row(self.run_report(), "conflict_patch", "NOT_DONE")
        self.write_conflict_receipt(conflict_summary(errors=[{"record": "x"}]))
        self.assert_row(self.run_report(), "conflict_patch", "NOT_DONE")
        (self.mo2 / CONFLICT_RECEIPT).unlink()
        self.assert_row(self.run_report(), "conflict_patch", "MISSING")

    def test_conflict_report_newer_than_receipt_must_hold_vmad_fix(self):
        bad = {"totals": {"invariant": True, "VMAD_FIX": {"invariant": False}}, "classification": {"ok": True}}
        self.write_profile({"modops-conflict-report.json": bad})
        old = time.time() - 3600
        os.utime(self.mo2 / CONFLICT_RECEIPT, (old, old))
        self.assert_row(self.run_report(write_reports=False), "conflict_patch", "NOT_DONE")
        os.utime(self.profile / "modops-conflict-report.json", (old - 60, old - 60))  # older report ignored
        self.assert_row(self.run_report(write_reports=False), "conflict_patch", "DONE")

    def test_bodyslide_receipt_mismatch_not_done(self):
        self.assert_row(self.run_report(body={"BodySlide.receipt": "fp2"}), "bodyslide", "NOT_DONE")

    def test_bodyslide_empty_inputs_both_sides_not_done(self):
        (self.mo2 / PGPATCHER_RECEIPT).write_text(json.dumps({"body_inputs": {}}), encoding="utf-8")
        self.assert_row(self.run_report(body={}), "bodyslide", "NOT_DONE")

    def test_bodyslide_unverified_status_not_done(self):
        report = self.run_report({"modops-e5.json": {"merge_status": "UNVERIFIED",
                                                     "winners": {"status": "PASS", "skeleton": [{"winner": "XPMSSE"}]}}})
        self.assert_row(report, "bodyslide", "NOT_DONE")

    def test_foreign_skeleton_winner_not_done(self):
        report = self.run_report({"modops-e5.json": {"merge_status": "CURRENT",
                                                     "winners": {"status": "FAIL", "skeleton": [{"winner": "Other"}]}}})
        self.assert_row(report, "xpmsse", "NOT_DONE")

    def test_mcm_difference_not_done(self):
        self.assert_row(self.run_report({"modops-mcm-verify.json": {"status": "FAIL"}}), "mcm", "NOT_DONE")

    def test_cs_compared_through_tune_dry_run(self):
        applied_equal = {"changes": [], "notes": [], "dry_run": True}  # applied tune, nothing left to change
        self.assert_row(self.run_report(cs=applied_equal), "cs", "DONE")
        pending = {"changes": [{"file": CS_FILE, "key": "k"}], "notes": []}
        self.assert_row(self.run_report(cs=pending), "cs", "NOT_DONE")
        missing_file = {"changes": [], "notes": ["Community Shaders SettingsUser.json not found; upscaling and "
                                                 "frame generation skipped"]}
        self.assert_row(self.run_report(cs=missing_file), "cs", "NOT_DONE")
        self.assert_row(self.run_report(cs="ValueError: foreign dxgi proxy"), "cs", "NOT_DONE")

    def test_newgame_failure_or_cosave_not_pass_not_done(self):
        report = self.run_report({"modops-newgame-e3.json": {
            "status": "PASS", "cosave": {"status": "PASS"}, "reload_cosave": {"status": "FAIL"},
            "cosave_log": {"status": "PASS"}}})
        self.assert_row(report, "newgame_e3", "NOT_DONE")

    def test_second_go_rebuild_is_not_done(self):
        marker = dict(good_reports()["modops-second-go.json"], rebuilt=["PGPatcher"])
        self.assert_row(self.run_report({"modops-second-go.json": marker}), "second_go", "NOT_DONE")

    def test_second_go_marker_needs_binding_fields(self):
        base = good_reports()["modops-second-go.json"]
        no_compared = {k: v for k, v in base.items() if k != "compared"}
        self.assert_row(self.run_report({"modops-second-go.json": no_compared}), "second_go", "MISSING")
        old = dict(base, generated_at="2000-01-01T00:00:00+00:00")
        row = self.assert_row(self.run_report({"modops-second-go.json": old}, go_started=time.time()),
                              "second_go", "NOT_DONE")
        self.assertIn("STALE", row["reason"])

    def test_second_go_marker_absent_is_missing(self):
        self.assert_row(self.run_report({"modops-second-go.json": None}), "second_go", "MISSING")

    def test_allowlist_entry_without_reason_not_done(self):
        bad = {"schema": "s", "entries": [{"mod": "m", "reason": ""}]}
        (self.allow_root / "config" / "texture-qa-allowlist.json").write_text(json.dumps(bad), encoding="utf-8")
        self.assert_row(self.run_report(), "allowlists", "NOT_DONE")

    def test_allowlist_non_dict_entry_not_done(self):
        bad = {"schema": "s", "entries": ["just a string"]}
        (self.allow_root / "config" / "texture-qa-allowlist.json").write_text(json.dumps(bad), encoding="utf-8")
        self.assert_row(self.run_report(), "allowlists", "NOT_DONE")

    # --- missing files, UNVERIFIED gates ---------------------------------------------------
    def test_missing_report_is_missing_row_and_not_done(self):
        self.assert_row(self.run_report({"modops-loot.json": None}), "loot", "MISSING")

    def test_d3dx9_unverified_is_not_done(self):
        world = good_reports()["modops-world.json"]
        world["log_gates"] = e4_wrap(engine_fixes_preload={"status": "UNVERIFIED", "reason": "D3DX9_42_NOT_FOUND"})
        self.assert_row(self.run_report({"modops-world.json": world}), "log_d3dx9_preload", "NOT_DONE")

    def test_community_shaders_unverified_is_not_done(self):
        world = good_reports()["modops-world.json"]
        world["log_gates"] = e4_wrap(community_shaders={"status": "UNVERIFIED", "reason": "CS_FORMAT_UNKNOWN"})
        self.assert_row(self.run_report({"modops-world.json": world}), "log_community_shaders", "NOT_DONE")

    def test_reference_count_gates_on_spec_count_and_tier_is_report_only(self):
        total_only = self.run_report({"modops-refcount.json": {
            "status": "REPORT", "total": 900000, "spec_count": 99, "missing": [], "unreadable": []}})
        self.assertEqual(total_only["status"], "DONE")
        self.assertNotIn("reference_count", total_only["shown"])
        self.assertEqual(total_only["shown"]["tier_status"]["1500"], "UNVERIFIED")
        self.assertFalse(any(r["id"] == "tier_status" for r in total_only["rows"]))
        for spec, status in ((799_999, "DONE"), (800_000, "NOT_DONE")):
            report = self.run_report({"modops-refcount.json": {
                "status": "REPORT", "total": spec, "spec_count": spec, "missing": [], "unreadable": []}})
            self.assert_row(report, "refcount", status)
        uncounted = self.run_report({"modops-refcount.json": {
            "status": "REPORT", "total": 1, "spec_count": 1, "missing": ["Gone.esp"], "unreadable": []}})
        self.assert_row(uncounted, "refcount", "NOT_DONE")

    def test_critical_rows_not_done(self):
        bad = {
            "generators": [
                {"modops-autogen.json": {"easynpc": {"status": "FAILED", "error": "FACE_COVERAGE_REGRESSION"}}},
                {"modops-autogen.json": {"easynpc": {"status": "NEEDS_GENERATION"}}},
                {"modops-autogen.json": {"error": "OSError: boom"}},
                {"modops-generator-ownership.json": {"problems": ["NPC.esp differs from its receipt hash"]}},
            ],
            "skse_dlls": [
                {"modops-skse-scan.json": {"dlls": [{"mod": "M", "dll": "m.dll", "status": "HEADER_BAD",
                                                     "effective": True, "winner": "M"}]}},
                {"modops-skse-scan.json": {"dlls": [{"mod": "M", "dll": "m.dll", "status": "UNKNOWN",
                                                     "effective": True, "winner": "M", "header": {}}]}},
                {"modops-skse-scan.json": {"dlls": [{"mod": "M", "dll": "m.dll", "status": "UNKNOWN",
                                                     "effective": False, "winner": None}]}},
                {"modops-skse-scan.json": {"dlls": [], "unreadable_mods": [{"name": "Locked"}]}},
            ],
            "masters": [
                {"modops-masters.json": {"deactivated": [], "missing_masters": [
                    {"plugin": "Fill.esp", "missing": ["Gone.esp"]}]}},
            ],
            "loot": [{"modops-loot.json": {"status": "FALLBACK"}}],
            "purple": [{"modops-textures.json": {"purple_gate": "FAIL"}}],
        }
        for rid, cases in bad.items():
            for overrides in cases:
                with self.subTest(rid=rid, overrides=overrides):
                    report = self.run_report(overrides)
                    self.assert_row(report, rid, "NOT_DONE")
                    self.assertEqual([rid], [r["id"] for r in modops_done.critical_open(report)])

    def test_critical_rows_pass_on_harmless_evidence(self):
        report = self.run_report({
            "modops-autogen.json": {"himbo": {"status": "CURRENT"}},  # EasyNPC not enabled
            "modops-skse-scan.json": {"dlls": [
                {"mod": "C", "dll": "msdia140.dll", "status": "NON_PLUGIN", "effective": True, "winner": "C"},
                {"mod": "H", "dll": "h.dll", "status": "UNKNOWN", "effective": True, "winner": "H",
                 "header": {"skse_exports_absent": True}},
                {"mod": "Old", "dll": "a.dll", "status": "HEADER_BAD", "effective": False, "winner": "SKSE"}]},
        })
        for rid in modops_done.CRITICAL_ROWS:
            self.assert_row(report, rid, "DONE")
        self.assertEqual([], modops_done.critical_open(report))

    def test_missing_critical_report_is_open(self):
        for name in ("modops-generator-ownership.json", "modops-autogen.json", "modops-skse-scan.json",
                     "modops-refcount.json", "modops-masters.json"):
            with self.subTest(name=name):
                report = self.run_report({name: None})
                self.assertTrue(modops_done.critical_open(report))

    def test_tier_1500_verified_only_when_catalogue_says_so(self):
        with mock.patch.object(modops_done, "_catalogue",
                               return_value={"scale": {"tier_status": {"1500": "VERIFIED"}}}):
            report = self.run_report()
        self.assertEqual(report["shown"]["tier_status"]["1500"], "VERIFIED")

    def test_pagefile_is_shown_from_the_go_report(self):
        report = self.run_report()
        self.assertEqual(report["shown"]["pagefile"]["commit_limit_gb"], 96.0)


class TwoTimeBaseTests(DoneReportTests):
    """Fastpath go: per-go files are fresh, pipeline files date from the earlier full go."""

    def test_missing_go_start_from_go_is_not_done(self):
        report = self.run_report(from_go=True)
        self.assert_row(report, "freshness", "NOT_DONE")
        self.assertEqual(report["status"], "NOT_DONE")
        report = self.run_report(from_go=True, go_started=time.time() - 60)
        self.assertEqual(report["status"], "DONE", [r for r in report["rows"] if r["status"] != "DONE"])

    def test_standalone_without_go_start_has_no_freshness_row(self):
        report = self.run_report()
        self.assertFalse([r for r in report["rows"] if r["id"] == "freshness"])

    def test_two_go_sequence_first_full_then_fastpath_is_done(self):
        self.write_profile()
        now = time.time()
        full_start, go2 = now - 1000, now - 100
        pipeline = ("modops-loot.json", "modops-textures.json", "modops-e5.json", "modops-mcm-verify.json")
        for name in os.listdir(self.profile):
            stamp = full_start + 50 if name in pipeline else go2 + 20
            os.utime(self.profile / name, (stamp, stamp))
        # Without the stored full-go start the fastpath go is strict: pipeline files are STALE.
        strict = self.run_report(write_reports=False, go_started=go2, from_go=True)
        for rid in ("loot", "purple", "bodyslide", "xpmsse", "mcm"):
            self.assert_row(strict, rid, "NOT_DONE")
        report = self.run_report(write_reports=False, go_started=go2, pipeline_started=full_start, from_go=True)
        self.assertEqual(report["status"], "DONE", [r for r in report["rows"] if r["status"] != "DONE"])
        # The first (full) go itself cannot be DONE: the second-go marker does not exist yet.
        first = self.run_report({"modops-second-go.json": None}, go_started=full_start - 10, from_go=True)
        self.assert_row(first, "second_go", "MISSING")

    def test_pipeline_file_older_than_the_full_go_is_still_stale(self):
        self.write_profile()
        now = time.time()
        for name in os.listdir(self.profile):
            os.utime(self.profile / name, (now - 5000, now - 5000) if name == "modops-loot.json" else (now, now))
        report = self.run_report(write_reports=False, go_started=now - 100, pipeline_started=now - 1000)
        self.assert_row(report, "loot", "NOT_DONE")

    def test_stale_pending_lod_from_the_first_go_is_ignored_in_the_second(self):
        pending = {"status": "CURRENT", "fingerprint": "lodfp", "pending": [{"mod": "DynDOLOD Output"}]}
        self.write_profile({"modops-lod-run.json": pending})
        now = time.time()
        for name in os.listdir(self.profile):
            os.utime(self.profile / name, (now, now))
        os.utime(self.profile / "modops-lod-run.json", (now - 900, now - 900))
        report = self.run_report(write_reports=False, go_started=now - 60, pipeline_started=now - 1000,
                                 from_go=True)
        self.assert_row(report, "verify", "DONE")

    def test_vmad_fix_invariant_comes_from_the_receipt(self):
        self.write_conflict_receipt(conflict_summary(vmad_fix={"configured": 1, "skipped": 1, "invariant": False}))
        self.assert_row(self.run_report(), "conflict_patch", "NOT_DONE")
        summary = conflict_summary()
        del summary["vmad_fix"]
        self.write_conflict_receipt(summary)
        self.assert_row(self.run_report(), "conflict_patch", "MISSING")

    def test_finalscan_error_form_is_not_done(self):
        err = {"schema": "modops.finalscan.v1", "ok": False, "error": "OSError: x"}
        row = self.assert_row(self.run_report({"modops-finalscan.json": err}), "english_scan", "NOT_DONE")
        self.assertIn("OSError", row["reason"])


class ConflictBindingTests(DoneReportTests):
    """R2-3: the conflict receipt must be bound to the active plugins and this go's patch step."""

    def write_receipt(self, **extra):
        data = {"schema": "r", "summary": conflict_summary(), "plugins": ["Patch1.esp"], "fingerprint": "fp1"}
        data.update(extra)
        (self.mo2 / CONFLICT_RECEIPT).write_text(json.dumps(data), encoding="utf-8")

    def write_plugins(self, lines):
        (self.profile / "plugins.txt").write_text(chr(10).join(lines) + chr(10), encoding="utf-8")

    def go_report_with(self, info):
        report = good_go_report()
        report["conflict_patch"] = info
        return report

    def test_listed_plugin_not_active_is_not_done(self):
        self.write_receipt()
        self.write_plugins(["*Skyrim.esm", "Patch1.esp"])
        self.assert_row(self.run_report(), "conflict_patch", "NOT_DONE")
        self.write_plugins(["*Skyrim.esm", "*patch1.esp"])
        self.assert_row(self.run_report(), "conflict_patch", "DONE")

    def test_failed_patch_step_with_stale_receipt_is_not_done(self):
        self.write_receipt()
        self.write_plugins(["*Patch1.esp"])
        failed = self.go_report_with({"status": "FAILED", "fingerprint": "fp1"})
        row = self.assert_row(self.run_report(go_report=failed), "conflict_patch", "NOT_DONE")
        self.assertIn("FAILED", row["reason"])

    def test_receipt_fingerprint_must_equal_the_one_this_go_recorded(self):
        self.write_receipt()
        self.write_plugins(["*Patch1.esp"])
        self.assert_row(self.run_report(go_report=self.go_report_with({"status": "CURRENT", "fingerprint": "other"})),
                        "conflict_patch", "NOT_DONE")
        self.assert_row(self.run_report(go_report=self.go_report_with({"status": "GENERATED", "fingerprint": "fp1"})),
                        "conflict_patch", "DONE")

    def test_go_conflict_patch_records_status_and_fingerprint(self):
        import modops
        import modops_conflict_patch as cp
        mo2 = self.root / "mo2b"
        out = mo2 / "mods" / cp.MOD_NAME
        out.mkdir(parents=True)
        (out / cp.RECEIPT_NAME).write_text(json.dumps({"fingerprint": "fpX"}), encoding="utf-8")
        ctx = SimpleNamespace(mo2=mo2, _go_report={"mode": "VERIFY"})
        with mock.patch.object(modops, "generate_conflict_patch", return_value={"status": "GENERATED"}):
            modops.go_conflict_patch(ctx)
        self.assertEqual(ctx._go_report["conflict_patch"], {"status": "GENERATED", "fingerprint": "fpX"})
        with mock.patch.object(modops, "generate_conflict_patch", side_effect=RuntimeError("x")):
            modops.go_conflict_patch(SimpleNamespace(mo2=mo2, profile_dir=self.profile, _go_report=ctx._go_report))
        self.assertEqual(ctx._go_report["conflict_patch"]["status"], "FAILED")


BUDGET = SimpleNamespace(record=lambda: {}, backup=None)


class GoHookTests(unittest.TestCase):
    """modops.py hooks with stubs: marker, done report call and the fastpath seal start time."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.profile = Path(self._tmp.name)
        self.ctx = SimpleNamespace(profile_dir=self.profile, dry=False, _go_started=1000.0,
                                   _go_report={"mode": "VERIFY"})
        import modops
        self.modops = modops

    def tearDown(self):
        self._tmp.cleanup()

    def test_done_report_sees_the_post_lod_launch_pids(self):
        budget = SimpleNamespace(record=lambda: {"launch_attempts": 1, "game_pids": [202], "wer_clones": []})
        self.ctx._go_launch_budget = budget
        self.ctx._go_report = {"mode": "VERIFY", "game_pids": [101], "result": "VERIFY_PASS"}
        fake = {"status": "DONE", "rows": []}
        with mock.patch.object(modops_done, "done_report", return_value=fake) as call:
            self.modops.go_done_report(self.ctx)
        self.assertEqual(call.call_args.args[1]["game_pids"], [202])

    def test_post_lod_final_verify_and_cht_receipt_failure_update_the_report(self):
        src = (TOOLS / "modops.py").read_text(encoding="utf-8")
        lod = src[src.index("def post_lod_final_verify"):src.index("def finish_after_lod")]
        self.assertIn("report.update(ctx._go_launch_budget.record())", lod)
        cht = src[src.index('check_cht_fill_receipt(fill_folder, "after-game"'):]
        self.assertIn('post_verify_failed(ctx, "CHT_FILL_RECEIPT")', cht[:500])
        self.assertLess(cht.index('post_verify_failed(ctx, "CHT_FILL_RECEIPT")'), cht.index("return 1"))

    def test_post_verify_failed_turns_a_verify_pass_into_not_done(self):
        report = good_go_report()
        self.modops.post_verify_failed(SimpleNamespace(_go_report=report), "CHT_FILL_RECEIPT")
        self.assertEqual(report["result"], "POST_VERIFY_FAILED")

    def test_second_go_marker_is_truthful(self):
        marker = self.modops.go_second_go_marker(self.ctx, "abc", rebuilt=[])
        data = json.loads((self.profile / "modops-second-go.json").read_text(encoding="utf-8"))
        self.assertEqual((data["status"], data["compared"], data["rebuilt"]), ("PASS", "abc", []))
        self.assertTrue(data["generated_at"])
        self.assertEqual(marker, data)
        self.modops.go_second_go_marker(self.ctx, "abc", rebuilt=["LOD"])
        data = json.loads((self.profile / "modops-second-go.json").read_text(encoding="utf-8"))
        self.assertNotEqual(data["status"], "PASS")

    def test_marker_is_not_pass_when_the_go_failed(self):
        for outcome, rebuilt, want in ((0, [], "PASS"), (1, [], "FAIL"), (0, ["LOD"], "REBUILT")):
            data = self.modops.go_second_go_marker(self.ctx, {"manifest_sha256": "m"}, rebuilt, outcome=outcome)
            self.assertEqual((data["status"], data["outcome"]), (want, outcome))

    def test_compared_summary_lists_manifest_digest_and_size(self):
        import modops_fastpath
        ctx = SimpleNamespace(profile_dir=self.profile)
        with mock.patch.object(modops_fastpath, "manifest", return_value={"files": {"a": "1", "b": "2"}}):
            modops_fastpath.seal(ctx, [], source="s")
        summary = modops_fastpath.compared_summary(ctx)
        self.assertEqual(summary["watched_files"], 2)
        self.assertEqual(len(summary["manifest_sha256"]), 64)
        self.assertEqual(summary["receipt_sha256"], modops_fastpath.receipt_digest(ctx))
        self.assertIsNone(modops_fastpath.compared_summary(SimpleNamespace(profile_dir=self.profile / "none")))

    def test_failed_go_rewrites_done_report_in_the_wrapper(self):
        def boom(args):
            ctx = SimpleNamespace(profile_dir=self.profile, dry=False, _go_started=1.0, _go_report_writable=True, _go_launch_budget=BUDGET,
                                  _go_report={"mode": "VERIFY", "result": "PRELAUNCH"})
            args._go_receipt_context = ctx
            raise RuntimeError("go failed")
        wrapped = self.modops._record_go_verification(boom)
        args = SimpleNamespace()
        with mock.patch.object(modops_done, "done_report", return_value={"status": "NOT_DONE", "rows": []}) as call:
            with self.assertRaises(RuntimeError):
                wrapped(args)
        call.assert_called_once()
        self.assertEqual(call.call_args.args[1]["result"], "FAILED")

    def test_done_failure_path_never_masks_the_go_error(self):
        def boom(args):
            args._go_receipt_context = SimpleNamespace(
                profile_dir=self.profile, dry=False, _go_started=1.0, _go_report_writable=True, _go_launch_budget=BUDGET,
                _go_report={"mode": "VERIFY", "result": "PRELAUNCH"})
            raise RuntimeError("go failed")
        wrapped = self.modops._record_go_verification(boom)
        with mock.patch.object(modops_done, "done_report", side_effect=OSError("done broke")):
            with self.assertRaises(RuntimeError):
                wrapped(SimpleNamespace())
        with mock.patch.object(modops_done, "done_report", return_value={"status": "NOT_DONE", "rows": []}),                 mock.patch("builtins.print", side_effect=OSError("stdout closed")):
            with self.assertRaises(RuntimeError):
                wrapped(SimpleNamespace())

    def test_unowned_profile_go_does_not_write_done_report(self):
        def refused(args):
            args._go_receipt_context = SimpleNamespace(
                profile_dir=self.profile, dry=False, _go_started=1.0, _go_report_writable=False,
                _go_report={"mode": "VERIFY", "result": "PRELAUNCH"})
            raise RuntimeError("profile owned elsewhere")
        wrapped = self.modops._record_go_verification(refused)
        with mock.patch.object(modops_done, "done_report") as call:
            with self.assertRaises(RuntimeError):
                wrapped(SimpleNamespace())
        call.assert_not_called()

    def test_wrapper_does_not_write_done_twice_after_a_normal_tail(self):
        def ok(args):
            ctx = SimpleNamespace(profile_dir=self.profile, dry=False, _go_started=1.0, _go_report_writable=True, _go_launch_budget=BUDGET,
                                  _go_report={"mode": "VERIFY", "result": "VERIFY_PASS"})
            args._go_receipt_context = ctx
            self.modops.go_done_report(ctx)
            return 0
        wrapped = self.modops._record_go_verification(ok)
        with mock.patch.object(modops_done, "done_report", return_value={"status": "DONE", "rows": []}) as call:
            self.assertEqual(wrapped(SimpleNamespace()), 0)
        call.assert_called_once()

    def test_done_report_hook_passes_both_time_bases_and_never_raises(self):
        fake = {"status": "NOT_DONE", "rows": [{"id": "loot", "status": "MISSING"}, {"id": "lod", "status": "DONE"}]}
        with mock.patch.object(modops_done, "done_report", return_value=fake) as call:
            out = self.modops.go_done_report(self.ctx, pipeline_started=500.0)
        self.assertIs(out, fake)
        kwargs = call.call_args.kwargs
        self.assertEqual((kwargs["go_started"], kwargs["pipeline_started"], kwargs["from_go"]), (1000.0, 500.0, True))
        self.assertIs(call.call_args.args[1], self.ctx._go_report)
        with mock.patch.object(modops_done, "done_report", side_effect=RuntimeError("boom")):
            self.assertIsNone(self.modops.go_done_report(self.ctx))
        self.ctx.dry = True
        with mock.patch.object(modops_done, "done_report") as call:
            self.assertIsNone(self.modops.go_done_report(self.ctx))
        call.assert_not_called()

    def test_run_go_sets_go_start_and_hooks_both_tails(self):
        src = (TOOLS / "modops.py").read_text(encoding="utf-8")
        self.assertIn("ctx._go_started = time.time()", src)
        full = src.index("final_english_report(ctx)  # E7: report only")
        self.assertIn("go_done_report(ctx)", src[full:full + 400])
        fast = src.index("go_second_go_marker(ctx, compared, rebuilt=[], outcome=outcome)")
        tail = src[fast - 300:fast + 200]
        self.assertIn("final_english_report(ctx)", tail)
        self.assertIn("go_done_report(ctx, pipeline_started=pipeline_started)", tail)
        self.assertIn("e3_last_step(ctx, outcome)", src[fast - 400:fast])

    def test_fastpath_seal_stores_and_preserves_the_full_go_start(self):
        import modops_fastpath
        ctx = SimpleNamespace(profile_dir=self.profile)
        with mock.patch.object(modops_fastpath, "manifest", return_value={"files": {"a": "1"}}):
            modops_fastpath.seal(ctx, [], pipeline_started=1234.5)
            self.assertEqual(modops_fastpath.stored_pipeline_started(ctx), 1234.5)
            modops_fastpath.seal(ctx, [])  # a fastpath refresh keeps the stored start
            self.assertEqual(modops_fastpath.stored_pipeline_started(ctx), 1234.5)
        self.assertIsNone(modops_fastpath.stored_pipeline_started(SimpleNamespace(profile_dir=self.profile / "none")))


class ContractTests(unittest.TestCase):
    """Field names the done report reads, asserted against the writer code."""

    def source(self, name):
        return (TOOLS / name).read_text(encoding="utf-8")

    def test_conflict_summary_has_the_fields_read(self):
        summary = conflict_summary()
        for key in ("invariant_ok", "errors", "classes_sum", "conflict_records"):
            self.assertIn(key, summary)

    def test_e4_gate_names_come_from_the_log_gate_writer(self):
        world = e4_wrap()
        self.assertEqual(set(world["e4"]), {"papyrus", "engine_fixes_preload", "community_shaders", "skse_cosave"})
        text = self.source("modops_loggates.py")
        for name in world["e4"]:
            self.assertIn(f'"{name}"', text, name)
        self.assertIn("unlisted_stack_blocks", text)

    def test_go_verify_fields_exist_in_modops(self):
        text = self.source("modops.py")
        for needle in ('report["first_verify_launch"]', 'report["first_verify_outcome"]',
                       'report["new_game_e3"]', '"game_pids": []', '"modops.verify.v1"'):
            self.assertIn(needle, text, needle)
        self.assertIn("post_verify_failure", text)

    def test_report_file_names_and_fields_exist_in_writers(self):
        text = self.source("modops.py")
        for needle in ("modops-lod-run.json", "modops-e5.json", "modops-mcm-verify.json", "modops-newgame-e3.json",
                       "modops-textures.json", "modops-loot.json", "purple_gate"):
            self.assertIn(needle, text, needle)
        self.assertIn('"merge_status"', self.source("modops_build_pipeline.py"))
        self.assertIn('"cosave_log"', self.source("modops_newgame.py"))
        self.assertIn("GRASS_READY", self.source("modops_autogen.py"))
        conflict = self.source("modops_conflict_patch.py")
        self.assertIn('RECEIPT_NAME = ".modops-generate.json"', conflict)
        self.assertIn('MOD_NAME = "ModOps - Conflict Patch"', conflict)

    def test_e7_finalscan_field_names_when_the_module_is_present(self):
        path = TOOLS / "modops_finalscan.py"
        if not path.is_file():
            self.skipTest("E7 not in this tree")
        text = path.read_text(encoding="utf-8")
        for needle in ("modops.finalscan.v1", "english_left", "raw_keys", "translation_file_problems",
                       "allowlist_problems", '"ok"'):
            self.assertIn(needle, text, needle)


if __name__ == "__main__":
    unittest.main()
