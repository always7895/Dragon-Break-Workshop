"""E9: the done report, with fake report files only (no game, no live profile writes)."""
import json, os, sys, tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import modops_done, modops_loggates, modops_conflict_patch  # noqa: E402

PG_BODY, CS_FILE = {"BodySlide.receipt": "fp1"}, "C:/MO2/mods/CS/SKSE/Plugins/CommunityShaders/SettingsUser.json"
PRE_PIDS, FINAL_PIDS = [101], [202]
PGPATCHER_RECEIPT, CONFLICT_RECEIPT = Path("mods/PGPatcher Output/.modops-generate.json"), Path("mods/ModOps - Conflict Patch/.modops-generate.json")
CS_OK = {"changes": [{"file": "C:/MO2/mods/Other/EngineFixes.toml", "key": "x"}], "notes": [], "dry_run": True}
BUDGET = SimpleNamespace(record=lambda: {}, backup=None)
ALLOWLISTS = {"config/log-gate-allowlists.json": {"papyrus_stack_allowlist": [{"pattern": "x", "script": "y", "reason": "benign probe"}]},
              "config/texture-qa-allowlist.json": {"schema": "s", "entries": [{"mod": "m", "reason": "runtime screenshot"}]}}

def conflict_summary(**override):
    s = modops_conflict_patch.summarize({"analysis": {"conflict_records": 5, "classes": {"A": 5}, "classes_sum": 5, "invariant_ok": True, "errors": []},
                                         "items": [], "leveled": 0, "parts": [], "skipped": [], "group_notes": []})
    return {**s, "vmad_fix": {"configured": 1, "skipped": 0, "invariant": True}, **override}

def e4_wrap(**statuses):
    return modops_loggates.merge_e4({"status": "PASS"}, {
        "papyrus": {"status": "PASS", "unlisted_stack_blocks": 0, "blocking_stack_blocks": 0}, "engine_fixes_preload": {"status": "PASS", "reason": "D3DX9_PRELOAD_OK"},
        "community_shaders": {"status": "PASS", "reason": "CS_CLEAN_ACTIVE"}, "skse_cosave": {"status": "PASS", "reason": "SKSE_PLUGIN_LIST_CLEAN"}, **statuses})

good_go_report = lambda: {"schema": "modops.verify.v1", "mode": "VERIFY", "result": "VERIFY_PASS", "game_pids": list(PRE_PIDS),
                          "pagefile": {"status": "REPORTED", "commit_limit_gb": 96.0}, "new_game_e3": "PASS"}

def good_reports():
    return {
        "modops-lod-run.json": {"status": "CURRENT", "fingerprint": "lodfp", "pending": []},
        "modops-lod-gates.json": {"status": "PASS", "fingerprint": "lodfp", "problems": []},
        "modops-lod-auto.json": {"status": "CURRENT", "input_fingerprint": "lodfp"},
        "modops-loot.json": {"status": "PASS"},
        "modops-world.json": {"status": "PASS", "combat_qa": {"status": "PASS"}, "perf": {"status": "PASS"}, "log_gates": e4_wrap(), "visits": {"whiterun": {"status": "PASS"}, "dungeon": {"status": "PASS"}}},
        "modops-textures.json": {"purple_gate": "PASS"},
        "modops-finalscan.json": {"schema": "modops.finalscan.v1", "ok": True, "counts": {"english_left": 0, "japanese_left": 0, "raw_keys": 0, "translation_file_problems": 0, "allowlist_problems": 0}},
        "modops-e5.json": {"merge_status": "GENERATED", "winners": {"status": "PASS", "skeleton": [{"winner": "XPMSSE"}]}},
        "modops-mcm-verify.json": {"status": "PASS"},
        "modops-newgame-e3.json": {"status": "PASS", "cosave": {"status": "PASS"}, "reload_cosave": {"status": "PASS"}, "cosave_log": {"status": "PASS"}},
        "modops-second-go.json": {"status": "PASS", "rebuilt": [], "compared": "abc123", "generated_at": "2099-01-01T00:00:00+00:00"},
        "modops-refcount.json": {"status": "REPORT", "total": 1234, "spec_count": 99, "missing": [], "unreadable": []},
        "modops-generator-ownership.json": {"schema": "modops.generator-ownership.v1", "problems": []},
        "modops-autogen.json": {"easynpc": {"status": "CURRENT"}},
        "modops-skse-scan.json": {"dlls": [{"mod": "SKSE", "dll": "a.dll", "status": "LOADED", "effective": True, "winner": "SKSE"}], "unreadable_mods": []},
        "modops-masters.json": {"schema": "modops.masters.v1", "deactivated": [], "missing_masters": []},
        "modops-grass-auto.json": {"status": "DONE", "fingerprint": "grassfp"},
        "modops-deleted-records.json": {"status": "WARN", "udr": {"winning": 3}, "navmesh": {"winning_deleted": [], "official_winning_deleted": [{}]}},
    }

class DoneReportTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.profile, self.mo2, self.catalogue, self.allow_root = self.root / "profile", self.root / "mo2", self.root / "catalogue.json", self.root / "repo"
        self.profile.mkdir()
        for d in ("PGPatcher Output", "ModOps - Conflict Patch"):
            (self.mo2 / "mods" / d).mkdir(parents=True)
        self.catalogue.write_text("{}", encoding="utf-8")
        self.ctx = SimpleNamespace(profile_dir=self.profile, mo2=self.mo2, catalogue=self.catalogue, ini=self.root / "ini", game=self.root / "game")
        self.reports = good_reports()
        for rel, data in ALLOWLISTS.items():
            p = self.allow_root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(data), encoding="utf-8")
        (self.mo2 / PGPATCHER_RECEIPT).write_text(json.dumps({"body_inputs": PG_BODY}), encoding="utf-8")
        self.write_conflict_receipt(conflict_summary())

    def tearDown(self):
        self._tmp.cleanup()

    def write_conflict_receipt(self, summary):
        (self.mo2 / CONFLICT_RECEIPT).write_text(json.dumps({"schema": "r", "summary": summary}), encoding="utf-8")

    def write_profile(self, overrides=None):
        for name, data in {**self.reports, **(overrides or {})}.items():
            p = self.profile / name
            p.unlink(missing_ok=True) if data is None else p.write_text(json.dumps(data), encoding="utf-8")

    def run_report(self, overrides=None, *, lod_fp="lodfp", body=PG_BODY, write_reports=True, go_report="good",
                   go_started=None, pipeline_started=None, from_go=False, cs=CS_OK, grass_fp="grassfp", grass_cache="ALREADY_DONE", write=False):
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
            return modops_done.done_report(self.ctx, go_report, go_started=go_started, pipeline_started=pipeline_started, from_go=from_go, write=write)

    def row(self, report, rid):
        matches = [r for r in report["rows"] if r["id"] == rid]
        self.assertEqual(len(matches), 1, rid)
        return matches[0]

    def assert_row(self, report, rid, status):
        row = self.row(report, rid)
        self.assertEqual(row["status"], status, f"{rid}: {row['reason']}")
        self.assertEqual(report["status"], "DONE" if all(r["status"] == "DONE" for r in report["rows"]) else "NOT_DONE")
        return row

    def test_all_criteria_done_json_write_summary_and_shown_fields(self):
        rep = self.run_report(write=True)
        self.assertEqual(rep["status"], "DONE", [r for r in rep["rows"] if r["status"] != "DONE"])
        self.assertTrue(all(s in rep["summary_zh"] for s in ("全部完成", "關鍵項目", "GB", "未驗證")) and all(r["criterion"] not in rep["summary_zh"] for r in rep["rows"]))
        written = json.loads((self.profile / "modops-done.json").read_text(encoding="utf-8"))
        self.assertEqual((rep["status"], "modops.done.v1", 96.0), (written["status"], written["schema"], rep["shown"]["pagefile"]["commit_limit_gb"]))
        with mock.patch.object(modops_done, "_catalogue", return_value={"scale": {"tier_status": {"1500": "VERIFIED"}}}):
            self.assertEqual("VERIFIED", self.run_report()["shown"]["tier_status"]["1500"])

    def test_verify_and_freshness_criteria(self):
        self.ctx._go_report = dict(good_go_report(), result="VERIFY_UNVERIFIED")
        self.assert_row(self.run_report(go_report=None), "verify", "NOT_DONE")
        del self.ctx._go_report
        for go in (dict(good_go_report(), result="VERIFY_UNVERIFIED"), dict(good_go_report(), new_game_e3="FAIL", post_verify_failure="E3_FAIL"), dict(good_go_report(), mode="PLAY")):
            self.assert_row(self.run_report(go_report=go), "verify", "NOT_DONE")
        lod = {"status": "CURRENT", "fingerprint": "lodfp", "pending": ["DynDOLOD Output - E1"]}
        self.assert_row(self.run_report({"modops-lod-run.json": lod}), "verify", "NOT_DONE")
        final = dict(good_go_report(), first_verify_launch={"game_pids": list(PRE_PIDS)}, first_verify_outcome="VERIFY_PASS", game_pids=list(FINAL_PIDS))
        self.assert_row(self.run_report({"modops-lod-run.json": lod}, go_report=final), "verify", "DONE")
        self.assert_row(self.run_report({"modops-lod-run.json": lod}, go_report=dict(final, game_pids=list(PRE_PIDS))), "verify", "NOT_DONE")
        self.assert_row(self.run_report({"modops-verify.json": good_go_report()}, go_report=None), "verify", "DONE")
        (self.profile / "modops-verify.json").unlink()
        self.assert_row(self.run_report(go_report=None, write_reports=False), "verify", "MISSING")
        self.assertEqual("DONE", self.run_report(go_started=time.time() - 60)["status"])
        self.write_profile()
        old = time.time() - 3600
        for name in ("modops-loot.json", "modops-newgame-e3.json", "modops-e5.json", "modops-mcm-verify.json", "modops-world.json", "modops-textures.json", "modops-finalscan.json", "modops-deleted-records.json"):
            os.utime(self.profile / name, (old, old))
        stale = self.run_report(write_reports=False, go_started=time.time() - 60)
        for rid in ("loot", "newgame_e3", "bodyslide", "xpmsse", "mcm", "world", "combat", "performance", "log_papyrus", "purple", "english_scan", "visits", "deleted_records"):
            self.assertIn("STALE", self.assert_row(stale, rid, "NOT_DONE")["reason"], rid)
        self.assertIn("舊報告", stale["summary_zh"])

    def test_lod_grass_loot_deleted_world_and_finalscan_rows(self):
        for st in ("FAIL", "UNVERIFIED"):
            self.assert_row(self.run_report({"modops-deleted-records.json": {"status": st}}), "deleted_records", "NOT_DONE")
        self.assert_row(self.run_report({"modops-deleted-records.json": None}), "deleted_records", "MISSING")
        for ov, kw, exp in (
            ({"modops-lod-run.json": {"status": "STALE", "fingerprint": "lodfp"}}, {}, "NOT_DONE"),
            (None, {"lod_fp": "other"}, "NOT_DONE"),
            ({"modops-lod-gates.json": {"status": "FAIL", "fingerprint": "lodfp", "problems": ["REFS_OVER_LIMIT"]}}, {}, "NOT_DONE"),
            ({"modops-lod-gates.json": {"status": "PASS", "fingerprint": "older", "problems": []}}, {}, "NOT_DONE"),
            ({"modops-lod-gates.json": None}, {}, "MISSING"),
            ({"modops-lod-auto.json": None}, {}, "MISSING"),
        ):
            self.assert_row(self.run_report(ov, **kw), "lod", exp)
        for state in ({"status": "ROLLED_BACK", "input_fingerprint": "lodfp"}, {"status": "CURRENT", "input_fingerprint": "older"}):
            self.assertIn("LOD chain state", self.assert_row(self.run_report({"modops-lod-auto.json": state}), "lod", "NOT_DONE")["reason"])
        self.write_profile()
        (self.profile / "modops-autogen-fresh.json").write_text("{}", encoding="utf-8")
        self.assertIn("pending", self.assert_row(self.run_report(write_reports=False), "lod", "NOT_DONE")["reason"])
        (self.profile / "modops-autogen-fresh.json").unlink()
        self.assert_row(self.run_report(grass_fp="newer", grass_cache="NEEDS_PRECACHE"), "grass", "NOT_DONE")
        for st in ("NEEDS_PRECACHE", "NEEDS_CONSUMER_CONFIG"):
            self.assertIn(st, self.assert_row(self.run_report(grass_cache=st), "grass", "NOT_DONE")["reason"])
        for ov, gc, exp in ((None, None, "MISSING"), (None, "PASS", "DONE"),
                            ({"modops-grass-auto.json": {"status": "FAILED", "fingerprint": "grassfp"}}, "NEEDS_PRECACHE", "NOT_DONE"),
                            ({"modops-grass-auto.json": None}, "PREGENERATED", "DONE")):
            self.assert_row(self.run_report(ov, grass_cache=gc), "grass", exp)
        self.assertIn("FALLBACK", self.assert_row(self.run_report({"modops-loot.json": {"status": "FALLBACK", "reason": "TimeoutExpired"}}), "loot", "NOT_DONE")["reason"])
        self.assert_row(self.run_report({"modops-loot.json": None}), "loot", "MISSING")
        w = lambda **kw: {**good_reports()["modops-world.json"], **kw}
        w_no_v = {k: v for k, v in w().items() if k != "visits"}
        for ov, rid, exp in (
            ({"modops-world.json": w(log_gates=e4_wrap(papyrus={"status": "PASS", "unlisted_stack_blocks": 3, "blocking_stack_blocks": 0}))}, "log_papyrus", "DONE"),
            ({"modops-world.json": w(log_gates=e4_wrap(papyrus={"status": "FAIL", "unlisted_stack_blocks": 3, "blocking_stack_blocks": 3}))}, "log_papyrus", "NOT_DONE"),
            ({"modops-world.json": w(log_gates=e4_wrap(engine_fixes_preload={"status": "UNVERIFIED", "reason": "D3DX9_42_NOT_FOUND"}))}, "log_d3dx9_preload", "NOT_DONE"),
            ({"modops-world.json": w(log_gates=e4_wrap(community_shaders={"status": "UNVERIFIED", "reason": "CS_FORMAT_UNKNOWN"}))}, "log_community_shaders", "NOT_DONE"),
            ({"modops-world.json": w(combat_qa={"status": "FAIL"})}, "combat", "NOT_DONE"),
            ({"modops-world.json": w(perf={"status": "UNVERIFIED"})}, "performance", "NOT_DONE"),
            ({"modops-textures.json": {"purple_gate": "FAIL"}}, "purple", "NOT_DONE"),
            ({"modops-world.json": w_no_v}, "visits", "MISSING"),
            ({"modops-world.json": w(visits={"whiterun": {"status": "PASS"}, "dungeon": {"status": "FAIL"}})}, "visits", "NOT_DONE"),
        ):
            self.assert_row(self.run_report(ov), rid, exp)
        scan = lambda **c: {"schema": "modops.finalscan.v1", "ok": not any(c.values()), "counts": {"english_left": 0, "japanese_left": 0, "raw_keys": 0, "translation_file_problems": 0, "allowlist_problems": 0, **c}}
        for c in ({"english_left": 2}, {"japanese_left": 1}, {"raw_keys": 1}, {"translation_file_problems": 1}, {"allowlist_problems": 1}):
            self.assert_row(self.run_report({"modops-finalscan.json": scan(**c)}), "english_scan", "NOT_DONE")
        for inc in ({"english_left": 0}, {"english_left": 0, "raw_keys": 0, "translation_file_problems": 0, "allowlist_problems": 0}):
            self.assert_row(self.run_report({"modops-finalscan.json": {"schema": "modops.finalscan.v1", "ok": True, "counts": inc}}), "english_scan", "MISSING")
        self.assert_row(self.run_report({"modops-finalscan.json": dict(scan(), ok=False)}), "english_scan", "NOT_DONE")
        self.assert_row(self.run_report({"modops-finalscan.json": None}), "english_scan", "MISSING")

    def test_conflict_body_mcm_cs_newgame_second_go_allowlist_refcount_and_critical(self):
        for s in (conflict_summary(invariant_ok=False), conflict_summary(errors=[{"record": "x"}])):
            self.write_conflict_receipt(s)
            self.assert_row(self.run_report(), "conflict_patch", "NOT_DONE")
        (self.mo2 / CONFLICT_RECEIPT).unlink()
        self.assert_row(self.run_report(), "conflict_patch", "MISSING")
        self.write_conflict_receipt(conflict_summary())
        self.write_profile({"modops-conflict-report.json": {"totals": {"invariant": True, "VMAD_FIX": {"invariant": False}}, "classification": {"ok": True}}})
        old = time.time() - 3600
        os.utime(self.mo2 / CONFLICT_RECEIPT, (old, old))
        self.assert_row(self.run_report(write_reports=False), "conflict_patch", "NOT_DONE")
        os.utime(self.profile / "modops-conflict-report.json", (old - 60, old - 60))
        self.assert_row(self.run_report(write_reports=False), "conflict_patch", "DONE")
        (self.profile / "modops-conflict-report.json").unlink()
        self.assert_row(self.run_report(body={"BodySlide.receipt": "fp2"}), "bodyslide", "NOT_DONE")
        (self.mo2 / PGPATCHER_RECEIPT).write_text(json.dumps({"body_inputs": {}}), encoding="utf-8")
        self.assert_row(self.run_report(body={}), "bodyslide", "NOT_DONE")
        (self.mo2 / PGPATCHER_RECEIPT).write_text(json.dumps({"body_inputs": PG_BODY}), encoding="utf-8")
        self.assert_row(self.run_report({"modops-e5.json": {"merge_status": "UNVERIFIED", "winners": {"status": "PASS", "skeleton": [{"winner": "XPMSSE"}]}}}), "bodyslide", "NOT_DONE")
        self.assert_row(self.run_report({"modops-e5.json": {"merge_status": "CURRENT", "winners": {"status": "FAIL", "skeleton": [{"winner": "Other"}]}}}), "xpmsse", "NOT_DONE")
        self.assert_row(self.run_report({"modops-mcm-verify.json": {"status": "FAIL"}}), "mcm", "NOT_DONE")
        self.assert_row(self.run_report(cs={"changes": [], "notes": [], "dry_run": True}), "cs", "DONE")
        for bad_cs in ({"changes": [{"file": CS_FILE, "key": "k"}], "notes": []}, {"changes": [], "notes": ["Community Shaders SettingsUser.json not found; upscaling and frame generation skipped"]}, "ValueError: foreign dxgi proxy"):
            self.assert_row(self.run_report(cs=bad_cs), "cs", "NOT_DONE")
        self.assert_row(self.run_report({"modops-newgame-e3.json": {"status": "PASS", "cosave": {"status": "PASS"}, "reload_cosave": {"status": "FAIL"}, "cosave_log": {"status": "PASS"}}}), "newgame_e3", "NOT_DONE")
        base_sg = good_reports()["modops-second-go.json"]
        self.assert_row(self.run_report({"modops-second-go.json": dict(base_sg, rebuilt=["PGPatcher"])}), "second_go", "NOT_DONE")
        self.assert_row(self.run_report({"modops-second-go.json": {k: v for k, v in base_sg.items() if k != "compared"}}), "second_go", "MISSING")
        self.assertIn("STALE", self.assert_row(self.run_report({"modops-second-go.json": dict(base_sg, generated_at="2000-01-01T00:00:00+00:00")}, go_started=time.time()), "second_go", "NOT_DONE")["reason"])
        self.assert_row(self.run_report({"modops-second-go.json": None}), "second_go", "MISSING")
        al_path = self.allow_root / "config/texture-qa-allowlist.json"
        orig_al = al_path.read_text(encoding="utf-8")
        for bad_al in ([{"mod": "m", "reason": ""}], ["just a string"]):
            al_path.write_text(json.dumps({"schema": "s", "entries": bad_al}), encoding="utf-8")
            self.assert_row(self.run_report(), "allowlists", "NOT_DONE")
        al_path.write_text(orig_al, encoding="utf-8")
        tot_only = self.run_report({"modops-refcount.json": {"status": "REPORT", "total": 900000, "spec_count": 99, "missing": [], "unreadable": []}})
        self.assertTrue((tot_only["status"], tot_only["shown"]["tier_status"]["1500"]) == ("DONE", "UNVERIFIED") and "reference_count" not in tot_only["shown"] and not any(r["id"] == "tier_status" for r in tot_only["rows"]))
        for spec, st in ((799_999, "DONE"), (800_000, "NOT_DONE")):
            self.assert_row(self.run_report({"modops-refcount.json": {"status": "REPORT", "total": spec, "spec_count": spec, "missing": [], "unreadable": []}}), "refcount", st)
        self.assert_row(self.run_report({"modops-refcount.json": {"status": "REPORT", "total": 1, "spec_count": 1, "missing": ["Gone.esp"], "unreadable": []}}), "refcount", "NOT_DONE")
        bad_crit = {
            "generators": [{"modops-autogen.json": {"easynpc": {"status": "FAILED", "error": "FACE_COVERAGE_REGRESSION"}}}, {"modops-autogen.json": {"easynpc": {"status": "NEEDS_GENERATION"}}},
                           {"modops-autogen.json": {"error": "OSError: boom"}}, {"modops-generator-ownership.json": {"problems": ["NPC.esp differs from its receipt hash"]}}],
            "skse_dlls": [{"modops-skse-scan.json": {"dlls": [{"mod": "M", "dll": "m.dll", "status": "HEADER_BAD", "effective": True, "winner": "M"}]}},
                          {"modops-skse-scan.json": {"dlls": [{"mod": "M", "dll": "m.dll", "status": "UNKNOWN", "effective": True, "winner": "M", "header": {}}]}},
                          {"modops-skse-scan.json": {"dlls": [{"mod": "M", "dll": "m.dll", "status": "UNKNOWN", "effective": False, "winner": None}]}},
                          {"modops-skse-scan.json": {"dlls": [], "unreadable_mods": [{"name": "Locked"}]}}],
            "masters": [{"modops-masters.json": {"deactivated": [], "missing_masters": [{"plugin": "Fill.esp", "missing": ["Gone.esp"]}]}}],
            "loot": [{"modops-loot.json": {"status": "FALLBACK"}}], "purple": [{"modops-textures.json": {"purple_gate": "FAIL"}}]}
        for rid, cases in bad_crit.items():
            for ov in cases:
                rep = self.run_report(ov)
                self.assert_row(rep, rid, "NOT_DONE")
                self.assertEqual([rid], [r["id"] for r in modops_done.critical_open(rep)])
        harmless = self.run_report({"modops-autogen.json": {"himbo": {"status": "CURRENT"}}, "modops-skse-scan.json": {"dlls": [
            {"mod": "C", "dll": "msdia140.dll", "status": "NON_PLUGIN", "effective": True, "winner": "C"},
            {"mod": "H", "dll": "h.dll", "status": "UNKNOWN", "effective": True, "winner": "H", "header": {"skse_exports_absent": True}},
            {"mod": "Old", "dll": "a.dll", "status": "HEADER_BAD", "effective": False, "winner": "SKSE"}]}})
        for rid in modops_done.CRITICAL_ROWS:
            self.assert_row(harmless, rid, "DONE")
        self.assertEqual([], modops_done.critical_open(harmless))
        self.assertTrue(all(modops_done.critical_open(self.run_report({fn: None})) for fn in ("modops-generator-ownership.json", "modops-autogen.json", "modops-skse-scan.json", "modops-refcount.json", "modops-masters.json")))

class TwoTimeBaseAndConflictBindingTests(DoneReportTests):
    def write_receipt(self, **extra):
        (self.mo2 / CONFLICT_RECEIPT).write_text(json.dumps({"schema": "r", "summary": conflict_summary(), "plugins": ["Patch1.esp"], "fingerprint": "fp1", **extra}), encoding="utf-8")

    def write_plugins(self, lines):
        (self.profile / "plugins.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    def test_two_time_base_fastpath_and_stale_rules(self):
        self.assert_row(self.run_report(from_go=True), "freshness", "NOT_DONE")
        self.assertTrue(self.run_report(from_go=True, go_started=time.time() - 60)["status"] == "DONE" and not [r for r in self.run_report()["rows"] if r["id"] == "freshness"])
        self.write_profile()
        now = time.time()
        full_start, go2, pipe = now - 1000, now - 100, ("modops-loot.json", "modops-textures.json", "modops-e5.json", "modops-mcm-verify.json")
        for n in os.listdir(self.profile):
            s = full_start + 50 if n in pipe else go2 + 20
            os.utime(self.profile / n, (s, s))
        strict = self.run_report(write_reports=False, go_started=go2, from_go=True)
        for rid in ("loot", "purple", "bodyslide", "xpmsse", "mcm"):
            self.assert_row(strict, rid, "NOT_DONE")
        self.assertEqual("DONE", self.run_report(write_reports=False, go_started=go2, pipeline_started=full_start, from_go=True)["status"])
        self.assert_row(self.run_report({"modops-second-go.json": None}, go_started=full_start - 10, from_go=True), "second_go", "MISSING")
        self.write_profile()
        for n in os.listdir(self.profile):
            os.utime(self.profile / n, (now - 5000, now - 5000) if n == "modops-loot.json" else (now, now))
        self.assert_row(self.run_report(write_reports=False, go_started=now - 100, pipeline_started=now - 1000), "loot", "NOT_DONE")
        self.write_profile({"modops-lod-run.json": {"status": "CURRENT", "fingerprint": "lodfp", "pending": [{"mod": "DynDOLOD Output"}]}})
        for n in os.listdir(self.profile):
            os.utime(self.profile / n, (now, now))
        os.utime(self.profile / "modops-lod-run.json", (now - 900, now - 900))
        self.assert_row(self.run_report(write_reports=False, go_started=now - 60, pipeline_started=now - 1000, from_go=True), "verify", "DONE")
        self.write_conflict_receipt(conflict_summary(vmad_fix={"configured": 1, "skipped": 1, "invariant": False}))
        self.assert_row(self.run_report(), "conflict_patch", "NOT_DONE")
        self.write_conflict_receipt({k: v for k, v in conflict_summary().items() if k != "vmad_fix"})
        self.assert_row(self.run_report(), "conflict_patch", "MISSING")
        self.write_conflict_receipt(conflict_summary())
        self.assertIn("OSError", self.assert_row(self.run_report({"modops-finalscan.json": {"schema": "modops.finalscan.v1", "ok": False, "error": "OSError: x"}}), "english_scan", "NOT_DONE")["reason"])

    def test_conflict_receipt_binding_and_go_hook(self):
        self.write_receipt()
        self.write_plugins(["*Skyrim.esm", "Patch1.esp"])
        self.assert_row(self.run_report(), "conflict_patch", "NOT_DONE")
        self.write_plugins(["*Skyrim.esm", "*patch1.esp"])
        self.assert_row(self.run_report(), "conflict_patch", "DONE")
        self.write_plugins(["*Patch1.esp"])
        self.assertIn("FAILED", self.assert_row(self.run_report(go_report={**good_go_report(), "conflict_patch": {"status": "FAILED", "fingerprint": "fp1"}}), "conflict_patch", "NOT_DONE")["reason"])
        self.assert_row(self.run_report(go_report={**good_go_report(), "conflict_patch": {"status": "CURRENT", "fingerprint": "other"}}), "conflict_patch", "NOT_DONE")
        self.assert_row(self.run_report(go_report={**good_go_report(), "conflict_patch": {"status": "GENERATED", "fingerprint": "fp1"}}), "conflict_patch", "DONE")
        import modops, modops_conflict_patch as cp
        mo2 = self.root / "mo2b"
        out = mo2 / "mods" / cp.MOD_NAME
        out.mkdir(parents=True)
        (out / cp.RECEIPT_NAME).write_text(json.dumps({"fingerprint": "fpX"}), encoding="utf-8")
        ctx = SimpleNamespace(mo2=mo2, _go_report={"mode": "VERIFY"})
        with mock.patch.object(modops, "generate_conflict_patch", return_value={"status": "GENERATED"}):
            modops.go_conflict_patch(ctx)
        self.assertEqual({"status": "GENERATED", "fingerprint": "fpX"}, ctx._go_report["conflict_patch"])
        with mock.patch.object(modops, "generate_conflict_patch", side_effect=RuntimeError("x")):
            modops.go_conflict_patch(SimpleNamespace(mo2=mo2, profile_dir=self.profile, _go_report=ctx._go_report))
        self.assertEqual("FAILED", ctx._go_report["conflict_patch"]["status"])

class GoHookAndContractTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.profile = Path(self._tmp.name)
        self.ctx = SimpleNamespace(profile_dir=self.profile, dry=False, _go_started=1000.0, _go_report={"mode": "VERIFY"})
        import modops
        self.modops = modops

    def tearDown(self):
        self._tmp.cleanup()

    def test_go_hooks_markers_fastpath_and_wrapper(self):
        self.ctx._go_launch_budget = SimpleNamespace(record=lambda: {"launch_attempts": 1, "game_pids": [202], "wer_clones": []})
        self.ctx._go_report = {"mode": "VERIFY", "game_pids": [101], "result": "VERIFY_PASS"}
        with mock.patch.object(modops_done, "done_report", return_value={"status": "DONE", "rows": []}) as call:
            self.modops.go_done_report(self.ctx)
        self.assertEqual([202], call.call_args.args[1]["game_pids"])
        rep = good_go_report()
        self.modops.post_verify_failed(SimpleNamespace(_go_report=rep), "CHT_FILL_RECEIPT")
        self.assertEqual("POST_VERIFY_FAILED", rep["result"])
        marker = self.modops.go_second_go_marker(self.ctx, "abc", rebuilt=[])
        data = json.loads((self.profile / "modops-second-go.json").read_text(encoding="utf-8"))
        self.assertTrue((("PASS", "abc", []), marker) == ((data["status"], data["compared"], data["rebuilt"]), data) and bool(data["generated_at"]))
        self.modops.go_second_go_marker(self.ctx, "abc", rebuilt=["LOD"])
        self.assertNotEqual("PASS", json.loads((self.profile / "modops-second-go.json").read_text(encoding="utf-8"))["status"])
        for outcome, rebuilt, want in ((0, [], "PASS"), (1, [], "FAIL"), (0, ["LOD"], "REBUILT")):
            d = self.modops.go_second_go_marker(self.ctx, {"manifest_sha256": "m"}, rebuilt, outcome=outcome)
            self.assertEqual((want, outcome), (d["status"], d["outcome"]))
        import modops_fastpath
        fctx = SimpleNamespace(profile_dir=self.profile)
        with mock.patch.object(modops_fastpath, "manifest", return_value={"files": {"a": "1", "b": "2"}}):
            modops_fastpath.seal(fctx, [], source="s", pipeline_started=1234.5)
            self.assertEqual(1234.5, modops_fastpath.stored_pipeline_started(fctx))
            modops_fastpath.seal(fctx, [])
            self.assertEqual(1234.5, modops_fastpath.stored_pipeline_started(fctx))
        summ = modops_fastpath.compared_summary(fctx)
        self.assertEqual((2, 64, modops_fastpath.receipt_digest(fctx), None, None),
                         (summ["watched_files"], len(summ["manifest_sha256"]), summ["receipt_sha256"],
                          modops_fastpath.compared_summary(SimpleNamespace(profile_dir=self.profile / "none")),
                          modops_fastpath.stored_pipeline_started(SimpleNamespace(profile_dir=self.profile / "none"))))
        def boom(args, writable=True):
            args._go_receipt_context = SimpleNamespace(profile_dir=self.profile, dry=False, _go_started=1.0, _go_report_writable=writable,
                                                       _go_launch_budget=BUDGET, _go_report={"mode": "VERIFY", "result": "PRELAUNCH"})
            raise RuntimeError("go failed")
        wrapped = self.modops._record_go_verification(boom)
        with mock.patch.object(modops_done, "done_report", return_value={"status": "NOT_DONE", "rows": []}) as c1, self.assertRaises(RuntimeError):
            wrapped(SimpleNamespace())
        self.assertEqual((1, "FAILED"), (c1.call_count, c1.call_args.args[1]["result"]))
        with mock.patch.object(modops_done, "done_report", side_effect=OSError("done broke")), self.assertRaises(RuntimeError):
            wrapped(SimpleNamespace())
        with mock.patch.object(modops_done, "done_report", return_value={"status": "NOT_DONE", "rows": []}), mock.patch("builtins.print", side_effect=OSError("stdout closed")), self.assertRaises(RuntimeError):
            wrapped(SimpleNamespace())
        with mock.patch.object(modops_done, "done_report") as c_unowned, self.assertRaises(RuntimeError):
            self.modops._record_go_verification(lambda a: boom(a, False))(SimpleNamespace())
        c_unowned.assert_not_called()
        def ok(args):
            ctx = SimpleNamespace(profile_dir=self.profile, dry=False, _go_started=1.0, _go_report_writable=True, _go_launch_budget=BUDGET, _go_report={"mode": "VERIFY", "result": "VERIFY_PASS"})
            args._go_receipt_context = ctx
            self.modops.go_done_report(ctx)
            return 0
        with mock.patch.object(modops_done, "done_report", return_value={"status": "DONE", "rows": []}) as c_ok:
            self.assertEqual(0, self.modops._record_go_verification(ok)(SimpleNamespace()))
        c_ok.assert_called_once()
        fake = {"status": "NOT_DONE", "rows": [{"id": "loot", "status": "MISSING"}, {"id": "lod", "status": "DONE"}]}
        with mock.patch.object(modops_done, "done_report", return_value=fake) as c_tb:
            self.assertIs(fake, self.modops.go_done_report(self.ctx, pipeline_started=500.0))
        self.assertTrue((c_tb.call_args.kwargs["go_started"], c_tb.call_args.kwargs["pipeline_started"], c_tb.call_args.kwargs["from_go"]) == (1000.0, 500.0, True) and c_tb.call_args.args[1] is self.ctx._go_report)
        with mock.patch.object(modops_done, "done_report", side_effect=RuntimeError("boom")):
            self.assertIsNone(self.modops.go_done_report(self.ctx))
        self.ctx.dry = True
        with mock.patch.object(modops_done, "done_report") as c_dry:
            self.assertIsNone(self.modops.go_done_report(self.ctx))
        c_dry.assert_not_called()

    def test_writer_source_contracts(self):
        src = (TOOLS / "modops.py").read_text(encoding="utf-8")
        cht = src[src.index('check_cht_fill_receipt(fill_folder, "after-game"'):]
        full, fast = src.index("final_english_report(ctx)  # GAP-11/E7: report only, before the game"), src.index("go_second_go_marker(ctx, compared, rebuilt=[], outcome=outcome)")
        self.assertTrue("report.update(ctx._go_launch_budget.record())" in src[src.index("def post_lod_final_verify"):src.index("def finish_after_lod")]
                        and 'post_verify_failed(ctx, "CHT_FILL_RECEIPT")' in cht[:500] and cht.index('post_verify_failed(ctx, "CHT_FILL_RECEIPT")') < cht.index("return 1")
                        and "ctx._go_started = time.time()" in src and src.index("run_one_game_stage(ctx, args, entries)", full) - full < 600 and "go_done_report(ctx)" in src[full:]
                        and "final_english_report(ctx)" in src[fast - 300:fast + 200] and "go_done_report(ctx, pipeline_started=pipeline_started)" in src[fast - 300:fast + 200]
                        and "e3_last_step(ctx, outcome)" in src[fast - 400:fast])
        s, world, lg = conflict_summary(), e4_wrap(), (TOOLS / "modops_loggates.py").read_text(encoding="utf-8")
        self.assertTrue(all(k in s for k in ("invariant_ok", "errors", "classes_sum", "conflict_records"))
                        and set(world["e4"]) == {"papyrus", "engine_fixes_preload", "community_shaders", "skse_cosave"}
                        and all(n in lg for n in (*world["e4"], "unlisted_stack_blocks"))
                        and all(n in src for n in ('report["first_verify_launch"]', 'report["first_verify_outcome"]', 'report["new_game_e3"]', '"game_pids": []',
                                                   '"modops.verify.v1"', "post_verify_failure", "modops-lod-run.json", "modops-e5.json", "modops-mcm-verify.json",
                                                   "modops-newgame-e3.json", "modops-textures.json", "modops-loot.json", "purple_gate")))
        cp_txt = (TOOLS / "modops_conflict_patch.py").read_text(encoding="utf-8")
        self.assertTrue('"merge_status"' in (TOOLS / "modops_build_pipeline.py").read_text(encoding="utf-8")
                        and '"cosave_log"' in (TOOLS / "modops_newgame.py").read_text(encoding="utf-8")
                        and "GRASS_READY" in (TOOLS / "modops_autogen.py").read_text(encoding="utf-8")
                        and 'RECEIPT_NAME = ".modops-generate.json"' in cp_txt and 'MOD_NAME = "ModOps - Conflict Patch"' in cp_txt)
        fs_path = TOOLS / "modops_finalscan.py"
        if fs_path.is_file():
            fs_txt = fs_path.read_text(encoding="utf-8")
            self.assertTrue(all(n in fs_txt for n in ("modops.finalscan.v1", "english_left", "raw_keys", "translation_file_problems", "allowlist_problems", '"ok"')))
