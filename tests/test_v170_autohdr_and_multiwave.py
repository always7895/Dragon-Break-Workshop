"""V170-A: Auto HDR bit-0 read, opt-in reversible Auto HDR off, multi-wave tier curation with one click page. Offline."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2

import modops
import modops_hardware as hw
import modops_sources as src
import test_m5b_optimize_and_doctor as m5b

EXE = r"C:\Games\Skyrim Special Edition\SkyrimSE.exe"
KEY = ("HKCU", hw.AUTOHDR_KEY, EXE)
SHA = "cd" * 32


class AutoHdr(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.ctx = SimpleNamespace(mo2=Path("E:/Modding/MO2"), profile_dir=self.tmp, game_exe=EXE)

    def apply(self, fake, **kw):
        return hw.apply_os_optimization(self.ctx, dry_run=False, backup_dir=self.tmp, runner=fake.run, reg_reader=fake.read,
                                        reg_writer=fake.write, cache_dirs=[], **kw)

    def test_bit_zero_is_the_switch(self):
        per_app = lambda v: hw.read_autohdr(EXE, values={EXE.casefold(): v})
        self.assertEqual([True, False, True, False], [per_app(f"AutoHDREnable={n};") for n in (2097, 2096, 1, 0)])
        glob = {hw.AUTOHDR_GLOBAL.casefold(): "AutoHDREnable=1;"}
        self.assertTrue(hw.read_autohdr(EXE, values=glob))
        self.assertFalse(hw.read_autohdr(EXE, values={**glob, EXE.casefold(): "AutoHDREnable=2096;"}))
        self.assertIsNone(hw.read_autohdr(EXE, values={}))
        self.assertTrue(hw.read_autohdr(EXE, values={**glob, EXE.casefold(): "GpuPreference=2;"}))

    def test_per_app_without_token_falls_back_to_global_and_restores(self):
        fake = m5b.FakeOS()
        fake.reg[("HKCU", hw.AUTOHDR_KEY, hw.AUTOHDR_GLOBAL)] = "AutoHDREnable=1;"
        fake.reg[KEY] = "GpuPreference=2;"
        res = self.apply(fake, fix_autohdr=True)
        step = next(s for s in res["steps"] if s["name"] == "auto_hdr")
        self.assertEqual(("GpuPreference=2;AutoHDREnable=0;", "GpuPreference=2;"), (step["set"], step["previous"]))
        hw.restore_os_optimization(res["backup"], runner=fake.run, reg_writer=fake.write)
        self.assertEqual("GpuPreference=2;", fake.reg[KEY])

    def test_non_string_prev_and_elevated_step_name(self):
        fake = m5b.FakeOS()
        fake.reg[("HKCU", hw.AUTOHDR_KEY, hw.AUTOHDR_GLOBAL)] = "AutoHDREnable=1;"
        fake.reg[KEY] = {"regtype": 4}
        res = self.apply(fake, fix_autohdr=True)
        self.assertNotIn("auto_hdr", [s["name"] for s in res["steps"]])
        (self.tmp / ".modops-minimal-profile.json").write_text(json.dumps({"schema": "modops.minimal-profile.v1", "profile": "Main"}), encoding="utf-8")
        args = SimpleNamespace(audit=False, apply=True, restore_os=None, elevate=True, no_elevate=False,
                               include_mpo=False, os_only=True, fix_autohdr=True, json=False, result_file=None)
        ctx = SimpleNamespace(profile="Main", mo2=self.tmp, game=self.tmp, catalogue=self.tmp / "c.json", profile_dir=self.tmp, dry=True)
        with mock.patch("modops_elevate.can_elevate", return_value=True), \
             mock.patch("modops_elevate.elevate_os_optimize", return_value=(0, {"schema": "modops.os-optimize-apply.v1", "steps": []})), \
             mock.patch("modops_hardware.audit_os_optimization", return_value={"checks": {}, "summary": {}}):
            out = modops._run_optimize(args, ctx)
        self.assertEqual("auto_hdr", out["steps"][-1]["name"])
        self.assertEqual("SKIPPED_ELEVATED", out["steps"][-1]["result"]["status"])
        with mock.patch("modops_elevate.can_elevate", return_value=True), \
             mock.patch("modops_elevate.elevate_os_optimize", return_value=(0, {"schema": "modops.os-optimize-apply.v1", "steps": []})), \
             mock.patch("modops_hardware.audit_os_optimization", return_value={"checks": {"auto_hdr": {"status": "OPTIMAL"}}, "summary": {}}):
            out_opt = modops._run_optimize(args, ctx)
        self.assertEqual([], out_opt["steps"])

    def test_token_boundary_whitespace_case_and_unc_refusal(self):
        self.assertTrue(hw.read_autohdr(EXE, values={EXE.casefold(): "GpuPreference=2; autohdrenable=2097;"}))
        self.assertFalse(hw.read_autohdr(EXE, values={EXE.casefold(): "FakeAutoHDREnable=2097;"}))
        cleaned = hw._autohdr_off_value("GpuPreference=2; autohdrenable=2097;")
        self.assertEqual("GpuPreference=2;AutoHDREnable=0;", cleaned)
        self.assertFalse(hw.read_autohdr(EXE, values={EXE.casefold(): cleaned}))
        for bad_path in (r"\\attacker.example\share\SkyrimSE.exe", r"..\SkyrimSE.exe", r"C:\Games\..\SkyrimSE.exe", "SkyrimSE.exe"):
            with self.subTest(path=bad_path), self.assertRaises(ValueError):
                hw._reg_write("HKCU", hw.AUTOHDR_KEY, bad_path, "AutoHDREnable=0;")

    def test_fix_keeps_other_settings_and_restores_exactly(self):
        fake = m5b.FakeOS()
        prev = "AppStatus=1;GpuPreference=2;AutoHDREnable=2097;"
        fake.reg[KEY] = prev
        res = self.apply(fake, fix_autohdr=True)
        step = next(s for s in res["steps"] if s["name"] == "auto_hdr")
        self.assertEqual(("AppStatus=1;GpuPreference=2;AutoHDREnable=0;", prev, "APPLIED"), (step["set"], step["previous"], step["result"]["status"]))
        self.assertEqual(step["set"], fake.reg[KEY])
        self.assertFalse(hw.read_autohdr(EXE, values={EXE.casefold(): fake.reg[KEY]}))
        (one := self.tmp / "one.json").write_text(json.dumps({"schema": "modops.os-optimize-backup.v1", "steps": [step]}), encoding="utf-8")
        self.assertFalse(hw.restore_needs_elevation(one))  # HKCU: no UAC prompt
        out = hw.restore_os_optimization(res["backup"], runner=fake.run, reg_writer=fake.write)
        self.assertIn({"name": "auto_hdr", "status": "RESTORED"}, out["steps"])
        self.assertEqual(prev, fake.reg[KEY])

    def test_global_only_creates_then_deletes_the_app_value(self):
        fake = m5b.FakeOS()
        fake.reg[("HKCU", hw.AUTOHDR_KEY, hw.AUTOHDR_GLOBAL)] = "AutoHDREnable=1;"
        res = self.apply(fake, fix_autohdr=True)
        self.assertEqual("AutoHDREnable=0;", fake.reg[KEY])
        self.assertIsNone(next(s for s in res["steps"] if s["name"] == "auto_hdr")["previous"])
        hw.restore_os_optimization(res["backup"], runner=fake.run, reg_writer=fake.write)
        self.assertNotIn(KEY, fake.reg)
        self.assertEqual("AutoHDREnable=1;", fake.reg[("HKCU", hw.AUTOHDR_KEY, hw.AUTOHDR_GLOBAL)])

    def test_opt_out_leaves_auto_hdr_alone(self):
        fake = m5b.FakeOS()
        fake.reg[KEY] = "AutoHDREnable=2097;"
        res = self.apply(fake)
        self.assertEqual("CHANGE", res["audit"]["checks"]["auto_hdr"]["status"])
        self.assertNotIn("auto_hdr", [s["name"] for s in res["steps"]])
        self.assertEqual("AutoHDREnable=2097;", fake.reg[KEY])

    def test_writer_and_snapshot_refuse_other_values(self):
        for args in (("HKLM", hw.AUTOHDR_KEY, EXE, "AutoHDREnable=0;"), ("HKCU", r"Software\Evil", EXE, "AutoHDREnable=0;"),
                     ("HKCU", hw.AUTOHDR_KEY, r"C:\Evil\other.exe", "AutoHDREnable=0;"), ("HKCU", hw.AUTOHDR_KEY, hw.AUTOHDR_GLOBAL, "AutoHDREnable=0;"),
                     (*KEY, 1), (*KEY, "x" * 513), (*KEY, "AutoHDREnable=0;\x00"), ("HKCU", hw.AUTOHDR_KEY, EXE + "\n", "AutoHDREnable=0;")):
            with self.subTest(write=args), self.assertRaises(ValueError):
                hw._reg_write(*args)
        fake = m5b.FakeOS()
        for bad in ({"value": r"C:\Evil\other.exe"}, {"hive": "HKLM"}, {"previous": 5}):
            step = {"name": "auto_hdr", "kind": "reg", "hive": "HKCU", "key": hw.AUTOHDR_KEY, "value": EXE, "previous": "AutoHDREnable=1;", **bad}
            (snap := self.tmp / "crafted.json").write_text(json.dumps({"schema": "modops.os-optimize-backup.v1", "steps": [step]}), encoding="utf-8")
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                hw.restore_os_optimization(snap, runner=fake.run, reg_writer=fake.write)


def rel(repo):
    name = f"{repo.split('/')[1]}-1.0.zip"
    return {"tag_name": "v1.0", "assets": [{"name": name, "digest": "sha256:" + SHA,
                                            "browser_download_url": f"https://github.com/{repo}/releases/download/v1.0/{name}"}]}


class MultiWave(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True)
        self.catalog([self.entry("BaseMod", modid=10, fileid=100)])
        self.slots = self.base / "slots.json"
        self.slots.write_text(json.dumps({"schema": "modops.renewal-slots.v1", "slots": [], "exclude_patterns": [],
                                          "tier_expansion_categories": [{"nexus_category": "Alpha", "category": "Core", "quota": 1}]}), encoding="utf-8")
        self.gsrc = self.base / "global.json"
        self.gsrc.write_text(json.dumps({"schema": "modops.global-sources.v1", "curated_entries": [
            {"name": f"Glob{i}", "kind": "github", "platform": "github", "repo": f"auth/Glob{i}", "category": "Core", "plugins": []} for i in range(4)]}), encoding="utf-8")
        self.next_id = 5000

    def query(self, _q, _v=None):
        nodes = [{"modId": self.next_id + i, "name": f"Nx {self.next_id + i}", "summary": "SE", "version": "1.0"} for i in range(6)]
        self.next_id += 6
        return {"mods": {"nodes": nodes}}

    def run_waves(self, target=3000, **kw):
        return src.curate_to_tier(self.ctx, target, step_budget=3, max_calls_per_wave=40, query_fn=self.query, slots_path=self.slots,
                                  files_fn=lambda m: [{"fileId": m * 10, "name": f"Nx{m}.7z", "category": "MAIN", "version": "1.0"}],
                                  contents_fn=lambda m, f: [], github_fn=rel, global_sources_path=self.gsrc, **kw)

    def test_dry_run_chains_waves_and_writes_one_page(self):
        before, page = self.ctx.catalogue.read_bytes(), self.base / "click.html"
        rep = self.run_waves(click_output=page)
        self.assertEqual([2000, 2500, 3000], [w["tier"] for w in rep["waves"]])
        self.assertEqual(([3, 1, 0], [3, 3, 3]), ([w["global_auto_direct"] for w in rep["waves"]], [w["count"] for w in rep["waves"]]))
        self.assertEqual((9, 4, 4, 5, False, True), (rep["total_curated"], rep["total_auto_direct"], rep["global_auto_direct"],
                                                     rep["click_count"], rep["applied"], rep["all_grow_ok"]))
        side = json.loads(page.with_suffix(".json").read_text(encoding="utf-8"))
        self.assertEqual(5, len({(r["modid"], r["fileid"]) for r in side["rows"]}))
        self.assertEqual({"path": str(page), "count": 5}, rep["click_page"])
        self.assertEqual(before, self.ctx.catalogue.read_bytes())
        self.assertEqual([], list(self.ctx.mo2.rglob("modops-nexus-click-*")))

    def test_apply_writes_catalogue_once_and_default_page(self):
        rep = self.run_waves(target=2500, apply=True)
        self.assertTrue(rep["applied"])
        names = [e["name"] for e in json.loads(self.ctx.catalogue.read_text(encoding="utf-8"))["entries"]]
        self.assertEqual(7, len(names))
        self.assertEqual(1, len(list(self.ctx.catalogue.parent.glob(self.ctx.catalogue.name + ".backup-*"))))
        self.assertEqual(str(self.ctx.mo2 / "downloads" / "modops-nexus-click-2500.html"), rep["click_page"]["path"])
        self.assertEqual(2, len(json.loads((self.ctx.mo2 / "downloads" / "modops-nexus-click-2500.json").read_text(encoding="utf-8"))["rows"]))

    def test_invalid_target_tiers(self):
        for bad in (1500, 2250, 10500, "3000", None):
            with self.subTest(tier=bad), self.assertRaises(ValueError):
                src.curate_to_tier(self.ctx, bad)

    def test_clicks_dedupe_across_waves_and_4k_upgrades(self):
        self.catalog([self.entry("BaseMod", modid=10, fileid=100), self.entry("Tex", kind="nexus", modid=77, fileid=1, variants={"2K": 1, "4K": 99})])
        def fake_batch(ctx, tier, *, click_output, **_kw):
            rows = [{"modid": 5, "fileid": 50, "name": "Shared"}, {"modid": 77, "fileid": 99, "name": "Tex 4K"}, {"modid": 6 + tier, "fileid": 1, "name": "Own"}]
            src.write_click_list_html(click_output, "w", rows)
            return {"count": 1, "auto_direct": 1, "click_count": 3, "grow_ok": True, "grow_error": None, "api_calls": 0,
                    "call_budget": "OK", "source_breakdown": {"global_auto_direct": 1}}
        page = self.base / "all.html"
        with mock.patch.object(src, "curate_tier_batch", fake_batch):
            rep = src.curate_to_tier(self.ctx, 2500, click_output=page, include_4k_upgrades=True)
        rows = json.loads(page.with_suffix(".json").read_text(encoding="utf-8"))["rows"]
        self.assertEqual([(5, 50), (77, 99), (2006, 1), (2506, 1)], [(r["modid"], r["fileid"]) for r in rows])
        self.assertEqual((4, 2, 2), (rep["click_count"], rep["total_curated"], rep["global_auto_direct"]))
        rep = src.curate_to_tier(self.ctx, 2000, click_output=page, include_4k_upgrades=True, global_sources_path=self.gsrc,
                                 step_budget=1, max_calls_per_wave=5, github_fn=rel, query_fn=self.query, slots_path=self.slots)
        rows = json.loads(page.with_suffix(".json").read_text(encoding="utf-8"))["rows"]
        self.assertEqual([("4K_TEXTURE_UPGRADE", 77, 99)], [(r["reason"], r["modid"], r["fileid"]) for r in rows])

    def test_failed_wave_does_not_leak_clicks_totals_or_batch_files(self):
        page = self.base / "fail_wave.html"
        def fake_batch(ctx, tier, *, output_path, click_output, **_kw):
            Path(output_path).write_text(json.dumps({"tier": tier}), encoding="utf-8")
            ok = tier == 2000
            src.write_click_list_html(click_output, "w", [{"modid": tier, "fileid": 1, "name": f"M{tier}"}])
            return {"count": 500 if ok else 120, "auto_direct": 20 if ok else 10, "click_count": 1,
                    "grow_ok": ok, "grow_error": None if ok else "CAP", "api_calls": 1, "call_budget": "OK",
                    "source_breakdown": {"global_auto_direct": 15 if ok else 5}}
        with mock.patch.object(src, "curate_tier_batch", fake_batch):
            rep = src.curate_to_tier(self.ctx, 2500, click_output=page, apply=True)
        self.assertEqual((500, 20, 15, 1, True, False), (rep["total_curated"], rep["total_auto_direct"],
                                                         rep["global_auto_direct"], rep["click_count"], rep["applied"], rep["all_grow_ok"]))
        self.assertTrue((self.ctx.mo2 / "modops" / "tier-2000-batch.json").is_file())
        self.assertFalse((self.ctx.mo2 / "modops" / "tier-2500-batch.json").exists())
        rows = json.loads(page.with_suffix(".json").read_text(encoding="utf-8"))["rows"]
        self.assertEqual([2000], [r["modid"] for r in rows])
        existing_page = self.ctx.mo2 / "downloads" / "modops-nexus-click-2500.html"
        existing_page.parent.mkdir(parents=True, exist_ok=True)
        existing_page.write_text("KEEP_ME", encoding="utf-8")
        def fail_first(ctx, tier, *, output_path, click_output, **_kw):
            src.write_click_list_html(click_output, "w", [])
            return {"count": 0, "auto_direct": 0, "click_count": 0, "grow_ok": False, "grow_error": "ERR",
                    "api_calls": 1, "call_budget": "OK", "source_breakdown": {"global_auto_direct": 0}}
        with mock.patch.object(src, "curate_tier_batch", fail_first):
            rep0 = src.curate_to_tier(self.ctx, 2500, apply=True)
        self.assertEqual((False, False, None), (rep0["applied"], rep0["all_grow_ok"], rep0["click_page"]["path"]))
        self.assertEqual("KEEP_ME", existing_page.read_text(encoding="utf-8"))

    def test_partial_tier_subtracts_existing_count_and_cli_gates(self):
        self.catalog([self.entry(f"M{i}", modid=100 + i, fileid=1, tier=2000 if i >= 1500 else 1000) for i in range(1800)])
        seen = []
        def fake_batch(ctx, tier, *, target_count, output_path, click_output, **_kw):
            seen.append((tier, target_count))
            src.write_click_list_html(click_output, "w", [])
            return {"count": 0, "auto_direct": 0, "click_count": 0, "grow_ok": False, "grow_error": "STOP",
                    "api_calls": 0, "call_budget": "OK", "source_breakdown": {"global_auto_direct": 0}}
        with mock.patch.object(src, "curate_tier_batch", fake_batch):
            src.curate_to_tier(self.ctx, 2500)
        self.assertEqual([(2000, 200)], seen)
        bad_args = SimpleNamespace(size=None, plan_ceiling=False, curate_to=2500, curate=True, promote=False, execute=False,
                                   apply=False, include_4k=False, no_discover=False, max_calls_per_wave=120,
                                   click_output=None, cache=None, no_global=False, global_sources=None, json=False,
                                   output=None, evidence=None)
        with mock.patch.object(modops, "Context", return_value=self.ctx), self.assertRaises(modops.ModopsError):
            modops.run_tier_expand_command(bad_args)
        for bad_kw in ({"curate": False, "size": 2000}, {"curate": False, "output": "x.json"}, {"curate": False, "evidence": "e.json"},
                       {"curate_to": None, "curate": True, "no_discover": True}, {"curate_to": None, "curate": True, "include_4k": True}):
            with mock.patch.object(modops, "Context", return_value=self.ctx), self.assertRaises(modops.ModopsError):
                modops.run_tier_expand_command(SimpleNamespace(**{**vars(bad_args), **bad_kw}))
        ok_args = SimpleNamespace(**{**vars(bad_args), "curate": False, "cache": str(self.base / "cdir")})
        captured = {}
        def stub_to(ctx, target, **kw):
            captured.update(kw)
            return {"waves": [{"tier": 2500}], "total_curated": 1, "global_auto_direct": 7, "total_auto_direct": 9,
                    "click_page": {"path": None, "count": 0}, "all_grow_ok": False}
        with mock.patch.object(modops, "Context", return_value=self.ctx), mock.patch.object(src, "curate_to_tier", stub_to):
            rc = modops.run_tier_expand_command(ok_args)
        self.assertEqual((1, str(self.base / "cdir")), (rc, captured["cache_dir"]))


if __name__ == "__main__":
    unittest.main()
