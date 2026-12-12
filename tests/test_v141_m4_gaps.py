"""Smoke and adversarial regression tests for v1.4.1 M4 gap closures."""
from pathlib import Path
from unittest import mock
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2, ROOT
from _helpers import bsa_file, group, plugin_bytes, record, sub

import modops
import modops_build_pipeline as bp
import modops_size as size
import modops_sources as sources
import modops_toolpins as toolpins


LIVE_BSARCH = Path(r"E:\Modding\Skyrim\ModOps-Tools\xEdit-4.1.5f\BSArch64.exe")
BSARCH_SHA256 = "5a8f1fd36adb183fcf3eec04e092f61f2afa5e9a869ab181f81bd65a55e5b267"


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _write_archive(path, files):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        for rel, data in files.items():
            zf.writestr(rel, data)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_clean_receipts(prof_dir, tier_size, ref_handles=100000):
    files = {
        "modops-size.json": {"schema": "modops.size.v1", "size": tier_size},
        "modops-refcount.json": {"spec_count": ref_handles, "status": "PASS"},
        "modops-plugincheck.json": {
            "schema": "modops.plugincheck.v1", "status": "PASS",
            "active": 5, "malformed": [], "blocked": [],
            "disabled": [], "disabled_plugins": [],
        },
        "modops-deleted-records.json": {
            "schema": "modops.deleted-records.v1", "status": "PASS",
            "missing": [], "unreadable": [], "unresolved_form_ids": {},
            "navmesh": {"winning_deleted": []},
        },
        "modops-skse-scan.json": {
            "schema": "modops.skse-scan.v1", "incompatible": [],
            "unreadable": [], "unreadable_count": 0,
            "counts": {"UNVERIFIED_UNREADABLE": 0},
        },
        "modops-world.json": {
            "schema": "modops.worldqa.v5", "status": "PASS",
            "crashed": False, "save_check": {"status": "PASS"},
            "visits": {"whiterun": {"status": "PASS"}, "dungeon": {"status": "PASS"}},
            "log_gates": {"status": "PASS", "e4": {"papyrus": {"status": "PASS", "unlisted_stack_blocks": 0}}},
            "perf": {"status": "PASS", "vram": {"delta_mib": 4096}, "frame_time": {"p1_low_fps": 72.0}},
            "ui_qa": {"status": "PASS"},
        },
        "modops-capacity.json": {
            "schema": "modops.capacity.v1", "over_capacity": False,
            "provisional": 0, "counts": {"full": 5, "light": 0},
        },
        "modops-verify.json": {
            "schema": "modops.verify.v2", "result": "VERIFY_PASS", "launch_attempts": 1,
            "game_closed": True, "profile_restored": True, "crash": None, "final_english": "PASS",
            "log_gates": {"e4": {"papyrus": {"status": "PASS", "unlisted_stack_blocks": 0}}},
        },
        "modops-c1.json": {
            "schema": "modops.c1.v1", "status": "PASS", "fg_rollback": True, "selected_fg": False,
            "vistas": {
                "whiterun": {"median_fps": 95.0, "p1_low_fps": 72.0},
                "riften": {"median_fps": 96.0, "p1_low_fps": 65.0},
                "windhelm": {"median_fps": 105.0, "p1_low_fps": 78.0},
            },
        },
        "modops-readback.json": {
            "schema": "modops.settings-audit.v1", "status": "PASS", "differences": [],
        },
        "modops-finalscan.json": {
            "schema": "modops.finalscan.v1", "ok": True,
            "counts": {"english_left": 0, "japanese_left": 0, "mojibake_left": 0, "raw_keys": 0},
        },
        "modops-done.json": {"schema": "modops.done.v1", "status": "DONE", "rows": []},
        "modops-second-go.json": {
            "schema": "modops.second-go.v1", "status": "PASS", "outcome": 0, "rebuilt": [],
        },
    }
    for name, obj in files.items():
        modops.write_json(prof_dir / name, obj)


class TestBsarchPinAndPackBsa(unittest.TestCase):
    def test_bsarch_pin_definition_and_mismatch_rejected(self):
        pin = toolpins.TOOL_PINS["bsarch"]
        self.assertIn(BSARCH_SHA256, pin["sha256"])
        self.assertEqual(pin["env"], "MODOPS_BSARCH_EXE")
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "BSArch64.exe"
            bad.write_bytes(b"tampered-binary")
            with self.assertRaises(toolpins.ToolPinError):
                toolpins.require("bsarch", bad)
            with self.assertRaises(toolpins.ToolPinError):
                toolpins.env_override("bsarch", {"MODOPS_BSARCH_EXE": str(bad)})
        if LIVE_BSARCH.is_file():
            ov = toolpins.env_override("bsarch", {"MODOPS_BSARCH_EXE": str(LIVE_BSARCH)})
            self.assertEqual(ov, LIVE_BSARCH)

    @unittest.skipUnless(LIVE_BSARCH.is_file(), "live BSArch64.exe not installed")
    def test_live_bsarch_pin_and_compressed_uncompressed_roundtrip(self):
        pinned = toolpins.require("bsarch", LIVE_BSARCH)
        self.assertEqual(pinned, LIVE_BSARCH)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mod_dir = root / "SampleMod"
            (mod_dir / "textures").mkdir(parents=True)
            (mod_dir / "sound" / "voice").mkdir(parents=True)
            dds = b"DDS " + (b"TEXDATA_" * 64)
            wav = b"RIFF" + (b"AUDIODATA" * 40)
            (mod_dir / "textures" / "a.dds").write_bytes(dds)
            (mod_dir / "sound" / "voice" / "b.wav").write_bytes(wav)
            comp_bsa = bp.run_bsarch_pack(
                LIVE_BSARCH, mod_dir, "SampleMod - Textures.bsa",
                ["textures/a.dds"], compress=True,
            )
            inv_comp = bp.bsa_inventory_pack(comp_bsa)
            self.assertEqual(len(inv_comp), 1)
            self.assertTrue(inv_comp[0]["compressed"])
            self.assertEqual(
                bp.roundtrip_gaps({"files": ["textures/a.dds"]}, inv_comp),
                [],
            )
            raw_bsa = bp.run_bsarch_pack(
                LIVE_BSARCH, mod_dir, "SampleMod.bsa",
                ["sound/voice/b.wav"], compress=False,
            )
            inv_raw = bp.bsa_inventory_pack(raw_bsa)
            self.assertEqual(len(inv_raw), 1)
            self.assertFalse(inv_raw[0]["compressed"])
            self.assertEqual(
                bp.roundtrip_gaps({"files": ["sound/voice/b.wav"]}, inv_raw),
                [],
            )


class TestExecutePackBsaWorkflow(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.prof = self.mo2 / "profiles" / "Smoke"
        self.prof.mkdir(parents=True, exist_ok=True)
        (self.prof / "modlist.txt").write_text(
            "+PackMe\n+Pandora Output\n", encoding="utf-8",
        )
        (self.prof / "plugins.txt").write_text("*Skyrim.esm\n", encoding="utf-8")
        (self.prof / "loadorder.txt").write_text("Skyrim.esm\n", encoding="utf-8")
        modops.write_json(self.prof / "modops-capacity.json", {"counts": {"light": 10}})
        self.fake_bsarch = self.base / "tools" / "BSArch64.exe"
        self.fake_bsarch.parent.mkdir(parents=True, exist_ok=True)
        self.fake_bsarch.write_bytes(b"fake-bsarch")
        self.catalog([self.entry("PackMe", category="Visuals")])
        self.mod_dir = self.mo2 / "mods" / "PackMe"
        (self.mod_dir / "sound" / "fx").mkdir(parents=True, exist_ok=True)
        self.wav_bytes = b"RIFF0000WAVE" * 8
        (self.mod_dir / "sound" / "fx" / "hit.wav").write_bytes(self.wav_bytes)
        p_out = self.mo2 / "mods" / "Pandora Output" / "meshes"
        p_out.mkdir(parents=True, exist_ok=True)
        (p_out / "out.nif").write_bytes(b"nifdata")

    def test_pack_bsa_dry_run_auto_and_live_execute_with_dummy(self):
        with mock.patch.object(bp, "_idle", lambda: None):
            dry = bp.execute_pack_bsa(
                self.ctx, auto=True, min_loose=1, execute=False,
                packer_finder=lambda _c: self.fake_bsarch,
            )
            self.assertEqual(dry["schema"], "modops.pack-bsa.v1")
            self.assertFalse(dry["executed"])
            self.assertEqual([r["mod"] for r in dry["results"]], ["PackMe"])
            self.assertTrue((self.mod_dir / "sound" / "fx" / "hit.wav").is_file())

            def fake_runner(cmd, **_kw):
                stage, out_bsa = Path(cmd[2]), Path(cmd[3])
                members = {
                    p.relative_to(stage).as_posix(): p.read_bytes()
                    for p in stage.rglob("*") if p.is_file()
                }
                out_bsa.write_bytes(bsa_file(members, compressed=("-z" in cmd), embedded=True))
                return mock.Mock(returncode=0, stdout="ok")

            res = bp.execute_pack_bsa(
                self.ctx, "PackMe", execute=True, runner=fake_runner,
                packer_finder=lambda _c: self.fake_bsarch,
            )
            row = res["results"][0]
            self.assertEqual(row["status"], "PACKED")
            self.assertTrue((self.mod_dir / "PackMe.bsa").is_file())
            self.assertFalse((self.mod_dir / "sound" / "fx" / "hit.wav").exists())
            self.assertFalse((self.mod_dir / "sound").exists())
            self.assertTrue(row["dummies_activated"])
            plugins_txt = (self.prof / "plugins.txt").read_text(encoding="utf-8")
            for dum in row["dummies_activated"]:
                self.assertIn(f"*{dum}", plugins_txt)

    def test_pack_bsa_roundtrip_mismatch_restores_loose_file(self):
        def bad_runner(cmd, **_kw):
            out_bsa = Path(cmd[3])
            out_bsa.write_bytes(bsa_file({"other/empty.txt": b"x"}, compressed=False, embedded=True))
            return mock.Mock(returncode=0, stdout="bad")

        with mock.patch.object(bp, "_idle", lambda: None):
            res = bp.execute_pack_bsa(
                self.ctx, "PackMe", execute=True, runner=bad_runner,
                packer_finder=lambda _c: self.fake_bsarch,
            )
        self.assertNotEqual(res["results"][0]["status"], "PACKED")
        self.assertTrue((self.mod_dir / "sound" / "fx" / "hit.wav").is_file())


class TestTierLiveEvidenceAndPromotion(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.prof = self.mo2 / "profiles" / "Smoke"
        self.prof.mkdir(parents=True, exist_ok=True)
        self.policy = self.base / "tier-expansion.json"
        modops.write_json(self.policy, {
            "schema": "modops.tier-expansion.v1",
            "verified_tiers": [1000, 1500],
            "staged_targets": [2000, 2500],
            "max_tier_step": 500,
            "max_ref_handles": 800000,
            "max_full_plugins": 244,
            "max_light_plugins": 3800,
            "esl_bias_min_pct": 90.0,
            "required_live_gates": [
                "ref_handles_lt_800k", "xedit_masters_dll_audit",
                "papyrus_zero_dumps", "vram_ram_leak_check",
                "crowded_city_ui_stress", "cht_zero_gaps_and_mojibake",
            ],
        })
        self.catalog([self.entry("ModA")])

    def test_collect_evidence_stale_size_and_promote_tier(self):
        _write_clean_receipts(self.prof, 1500)
        stale = size.collect_tier_live_evidence(self.ctx, 2000)
        for gate in (
            "ref_handles_lt_800k", "xedit_masters_dll_audit",
            "papyrus_zero_dumps", "vram_ram_leak_check",
            "crowded_city_ui_stress", "cht_zero_gaps_and_mojibake",
        ):
            self.assertEqual(stale[gate], "STALE_SIZE")

        _write_clean_receipts(self.prof, 2000)
        ev = size.collect_tier_live_evidence(self.ctx, 2000)
        for gate in (
            "ref_handles_lt_800k", "xedit_masters_dll_audit",
            "papyrus_zero_dumps", "vram_ram_leak_check",
            "crowded_city_ui_stress", "cht_zero_gaps_and_mojibake",
        ):
            self.assertEqual(ev[gate], "PASS")

        ready = size.promote_tier(self.ctx, 2000, execute=False, policy_path=self.policy, evidence=ev)
        self.assertEqual(ready["schema"], "modops.tier-promotion.v1")
        self.assertEqual(ready["status"], "READY")
        self.assertEqual(size.effective_verified_max(self.policy), 1500)

        promoted = size.promote_tier(self.ctx, 2000, execute=True, policy_path=self.policy, evidence=ev)
        self.assertEqual(promoted["status"], "PROMOTED")
        self.assertEqual(size.effective_verified_max(self.policy), 2000)
        cat_obj = json.loads((self.base / "catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(cat_obj["scale"]["tier_status"]["2000"], "VERIFIED")
        self.assertTrue(list(self.base.glob("catalog.json.backup-*")))

    def test_promote_tier_blocks_open_gate_and_oversized_step(self):
        _write_clean_receipts(self.prof, 2000, ref_handles=950000)
        ev = size.collect_tier_live_evidence(self.ctx, 2000)
        ev["papyrus_zero_dumps"] = "OPEN"
        blocked = size.promote_tier(self.ctx, 2000, execute=True, policy_path=self.policy, evidence=ev)
        self.assertIn(blocked["status"], ("BLOCKED", "UNVERIFIED"))
        self.assertEqual(size.effective_verified_max(self.policy), 1500)

        _write_clean_receipts(self.prof, 2500)
        ev25 = size.collect_tier_live_evidence(self.ctx, 2500)
        step_block = size.promote_tier(self.ctx, 2500, execute=True, policy_path=self.policy, evidence=ev25)
        self.assertIn(step_block["status"], ("BLOCKED", "UNVERIFIED"))
        self.assertEqual(size.effective_verified_max(self.policy), 1500)


class TestCurateTierBatch(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.prof = self.mo2 / "profiles" / "Smoke"
        self.prof.mkdir(parents=True, exist_ok=True)
        self.catalog([self.entry("BaseMod", category="Core", modid=10, fileid=100, priority=1)])

    def test_curate_tier_batch_filters_esl_caps_calls_and_writes_html(self):
        node_idx = [0]
        def fake_query(query_str, variables=None, **_kw):
            self.assertNotIn("modFileContents", "")
            if "files:" in query_str:
                return {"files": {"files": [{"fileId": 2001, "name": "CleanEsl.7z", "category": "MAIN", "date": 1700000000}]}}
            cat_mids = []
            for j in range(1, 5):
                idx = node_idx[0] * 10 + j
                if j == 3:
                    cat_mids.append({"modId": 9000 + idx, "name": f"Bad VR Overhaul {idx}", "summary": "Skyrim VR only", "endorsements": 5000})
                else:
                    cat_mids.append({"modId": 7000 + idx, "name": f"Clean Patch {idx}", "summary": "Skyrim SE 1.6.1170 ESL patch", "endorsements": 3500})
            node_idx[0] += 1
            return {"mods": {"nodes": cat_mids}}

        def fake_files(mid, **_kw):
            return [{"fileId": mid * 10, "name": f"Mod_{mid}.7z", "categoryId": 1, "category": "MAIN", "version": "1.2", "date": 1700000000, "sizeInBytes": 12345}]

        def fake_contents(mid, fid, **_kw):
            if mid >= 9000:
                return [f"BadVR_{mid}.esp", f"SKSE/Plugins/BadVR_{mid}.dll"]
            return [f"Clean_{mid}.esl", f"textures/clean_{mid}.dds"]

        out_json = self.base / "batch-2000.json"
        out_html = self.base / "batch-2000-click.html"
        slots = ROOT / "config" / "renewal-slots.json"
        rep = sources.curate_tier_batch(
            self.ctx, target_tier=2000, target_count=5, discover=True, max_calls=40,
            output_path=out_json, click_output=out_html, apply=True,
            query_fn=fake_query, files_fn=fake_files, contents_fn=fake_contents,
            slots_path=slots,
        )
        self.assertEqual(rep["schema"], "modops.tier-batch.v1")
        self.assertEqual(len(rep["entries"]), 5)
        self.assertGreaterEqual(rep["esl_bias_pct"], 90.0)
        self.assertLessEqual(rep["api_calls"], sources.TIER_1_CALL_CAP)
        self.assertTrue(all("VR" not in e["name"] for e in rep["entries"]))
        self.assertTrue(out_json.is_file())
        self.assertTrue(out_html.is_file())
        self.assertTrue(out_html.with_suffix(".json").is_file())
        cat_after = json.loads((self.base / "catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(len(cat_after["entries"]), 6)

    def test_curate_graphql_contents_use_or_filter_and_skip_unknown_manifests(self):
        # Live 2026-12-12: an ANDed extension list returned 0 nodes, so all 500 picks (USSEP too) counted as ESL.
        import re
        listing = {70010: 0, 70020: 5, 70030: 3}  # fileId -> unfiltered totalCount; 0 = Nexus has no file list
        plugin_rows = {70030: [{"modId": 7003, "filePath": "Full/Full.esp"}]}
        def fake_query(q, _vars=None, **_kw):
            if "modFileContents" in q:
                out = {}
                for alias, fid in re.findall(r"(\w+):modFileContents\(filter:\{(?:op:AND,)?fileId:\[\{value:(\d+)\}\]", q):
                    fid = int(fid)
                    if alias[0] == "a": out[alias] = {"totalCount": listing[fid]}
                    else: out[alias] = {"nodes": plugin_rows.get(fid, []) if "op:OR" in q else []}
                return out
            if "modFiles(" in q:
                return {a: [{"fileId": int(m) * 10, "name": f"F{m}.7z", "categoryId": 1, "category": "MAIN", "version": "1.0", "date": 1700000000}]
                        for a, m in re.findall(r'(m\d+):modFiles\(modId:"(\d+)"', q)}
            return {"mods": {"nodes": [{"modId": m, "name": f"Clean Mod {m}", "summary": "Skyrim SE 1.6.1170", "endorsements": 3000} for m in (7001, 7002, 7003)]}}
        rep = sources.curate_tier_batch(
            self.ctx, target_tier=2000, target_count=3, discover=True, max_calls=20,
            output_path=self.base / "b.json", click_output=self.base / "b.html",
            query_fn=fake_query, slots_path=ROOT / "config" / "renewal-slots.json",
        )
        self.assertEqual([e["modid"] for e in rep["entries"]], [7002])
        self.assertEqual(rep["entries"][0]["plugins"], [])


class TestDiscoverySoftRefsAndRenewal(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.prof = self.mo2 / "profiles" / "Smoke"
        (self.prof / "saves").mkdir(parents=True, exist_ok=True)
        (self.prof / "modlist.txt").write_text("+OldMod\n", encoding="utf-8")
        (self.prof / "plugins.txt").write_text("*Skyrim.esm\n*OldMod.esp\n", encoding="utf-8")
        (self.prof / "loadorder.txt").write_text("Skyrim.esm\nOldMod.esp\n", encoding="utf-8")
        self.old_mod = self.mo2 / "mods" / "OldMod"
        self.old_mod.mkdir(parents=True, exist_ok=True)
        (self.old_mod / "OldMod.esp").write_bytes(plugin_bytes([group("DIAL", b"")]))
        self.catalog([
            self.entry(
                "OldMod", kind="nexus", category="Animation",
                modid=1111, fileid=2222, plugins=["OldMod.esp"], priority=1,
            ),
        ])

    def test_scan_profile_soft_refs_finds_ini_reference_and_respects_exclude(self):
        cfg_mod = self.mo2 / "mods" / "IniUser" / "SKSE" / "Plugins"
        cfg_mod.mkdir(parents=True, exist_ok=True)
        (cfg_mod / "custom.ini").write_text("target = OldMod.esp\n", encoding="utf-8")
        (self.prof / "modlist.txt").write_text("+IniUser\n+OldMod\n", encoding="utf-8")
        soft, _ = size.scan_profile_soft_refs(self.ctx)
        self.assertIn("oldmod.esp", soft)
        soft_ex, _ = size.scan_profile_soft_refs(self.ctx, exclude_mods=("IniUser",))
        self.assertNotIn("oldmod.esp", soft_ex)

    def test_discover_renewal_spec_and_click_list_for_unpinned_winner(self):
        self.catalog([
            self.entry(
                "Dynamic Animation Replacer", kind="nexus", category="Animation",
                modid=33746, fileid=111, plugins=[], priority=1,
            ),
        ])
        (self.prof / "modlist.txt").write_text("+Dynamic Animation Replacer\n", encoding="utf-8")
        slots = ROOT / "config" / "renewal-slots.json"
        click_html = self.base / "renew-click.html"
        spec = sources.discover_renewal_spec(
            self.ctx, discover=True, save_mode="clean_save", slots_path=slots,
            max_calls=15, click_output=click_html,
            query_fn=lambda *_a, **_kw: {"mods": {"nodes": [{"modId": 99001, "name": "Better Animator", "summary": "SKSE 1.6.1170 plugin", "endorsements": 15000}]}},
            files_fn=lambda mid, **_kw: [{"fileId": 88001, "name": "BetterAnim.7z", "category": "MAIN", "date": 1700000000}],
            contents_fn=lambda _mid, _fid, **_kw: ["SKSE/Plugins/BetterAnim.dll"],
            github_fn=lambda repo: {"tag_name": "v2.5.1", "assets": [{"name": "OAR.7z", "browser_download_url": "https://example.invalid/OAR.7z", "digest": "sha256:" + "a" * 64}]},
        )
        self.assertEqual(spec["schema"], "modops.renewal-spec.v1")
        self.assertIn("animation-replacer", spec["slots"])
        self.assertEqual(spec["plan"]["animation-replacer"]["decision"], "BLOCKED_UNVERIFIED_SOURCE")
        self.assertTrue(spec["owner_click_needed"])
        self.assertTrue(click_html.is_file())
        self.assertIn("nx-99001", [p["id"] for p in spec["peers"]["animation-replacer"]])
        self.assertNotIn(99001, [c["modid"] for c in spec["owner_click_needed"]])

    def test_discovered_addon_peer_never_replaces_installed_framework(self):
        # Live 2026-12-12: "SkyUI SE - Difficulty Persistence Fix" outscored installed SkyUI and reached the click page.
        self.catalog([
            self.entry("SkyUI", kind="nexus", category="UI", modid=12604, fileid=1, plugins=["SkyUI_SE.esp"], priority=1),
        ])
        (self.prof / "modlist.txt").write_text("+SkyUI\n", encoding="utf-8")
        spec = sources.discover_renewal_spec(
            self.ctx, discover=True, save_mode="clean_save", slots_path=ROOT / "config" / "renewal-slots.json",
            max_calls=15, click_output=self.base / "renew-click.html",
            query_fn=lambda *_a, **_kw: {"mods": {"nodes": [{"modId": 106418, "name": "SkyUI SE - Difficulty Persistence Fix", "summary": "SKSE plugin", "endorsements": 15000}]}},
            files_fn=lambda mid, **_kw: [{"fileId": 449662, "name": "Fix.7z", "category": "MAIN", "date": 1700000000}],
            contents_fn=lambda _mid, _fid, **_kw: ["SKSE/Plugins/DifficultyFix.dll"],
        )
        self.assertEqual(spec["plan"]["ui-base"]["decision"], "KEEP_CURRENT")
        self.assertEqual(spec["owner_click_needed"], [])
        self.assertEqual([p["id"] for p in spec["peers"]["ui-base"]], ["nx-106418"])
        self.assertNotIn("nx-106418", [c["id"] for c in spec["slots"]["ui-base"]["candidates"]])

    def test_execute_renewal_promote_rollback_and_journal_recovery(self):
        new_arc = self.mo2 / "downloads" / "NewMod-1.0.zip"
        new_esp = plugin_bytes([group("DIAL", b"")])
        sha = _write_archive(new_arc, {"NewMod.esp": new_esp})
        spec = {
            "slots": {
                "combat-slot": {
                    "current": "old",
                    "save_locked": False,
                    "candidates": [
                        {
                            "id": "old", "name": "OldMod", "category": "Combat",
                            "quality_tier": 1, "cht_coverage": 0.0, "esl": False,
                            "supersedes": [], "known_defects": 0, "full_slots": 1,
                            "plugins": ["OldMod.esp"], "dll": False,
                            "runtimes": ["1.7.104"], "save_safe": True, "pin_verified": True,
                        },
                        {
                            "id": "new", "name": "NewMod", "category": "Combat",
                            "quality_tier": 3, "cht_coverage": 0.0, "esl": False,
                            "supersedes": ["old"], "known_defects": 0, "full_slots": 1,
                            "plugins": ["NewMod.esp"], "dll": False,
                            "runtimes": ["1.7.104"], "save_safe": True, "pin_verified": True,
                            "archive": "NewMod-1.0.zip", "sha256": sha,
                        },
                    ],
                },
            },
            "soft_refs": {},
        }
        state_dir, snap_root, store_root = self.base / "state", self.base / "snaps", self.base / "store"
        dry = size.execute_renewal(
            self.ctx, spec, save_mode="clean_save", execute=False,
            state_dir=state_dir, snap_root=snap_root, store_root=store_root,
        )
        self.assertEqual(dry["schema"], "modops.renew-exec.v1")
        self.assertFalse(dry["executed"])
        self.assertFalse((self.mo2 / "mods" / "NewMod").exists())

        live = size.execute_renewal(
            self.ctx, spec, save_mode="clean_save", execute=True,
            state_dir=state_dir, snap_root=snap_root, store_root=store_root,
        )
        self.assertTrue(live["executed"])
        self.assertEqual(live["results"][0]["status"], "PROMOTED")
        self.assertTrue((self.mo2 / "mods" / "NewMod" / "NewMod.esp").is_file())
        self.assertTrue((self.prof / "modops-renew-receipt.json").is_file())
        plugins_txt = (self.prof / "plugins.txt").read_text(encoding="utf-8")
        self.assertIn("*NewMod.esp", plugins_txt)
        self.assertNotIn("*OldMod.esp", plugins_txt)
        cat_after = json.loads((self.base / "catalog.json").read_text(encoding="utf-8"))
        by_name = {e["name"]: e for e in cat_after["entries"]}
        self.assertFalse(by_name["OldMod"]["enabled"])
        self.assertTrue(by_name["NewMod"]["enabled"])

        # Journal recovery cleans aborted staged directory
        aborted = self.mo2 / "mods" / "AbortedMod"
        aborted.mkdir(parents=True, exist_ok=True)
        (aborted / "orphan.txt").write_text("x", encoding="utf-8")
        snap_tok = size.snapshot_profile(self.prof, self.mo2 / "overwrite", snap_root, "u-crash")
        rb_meta = state_dir / ".rollback-u-crash.json"
        modops.write_json(rb_meta, {"staged_dirs": [str(aborted)], "cat_backup": None})
        modops.write_json(state_dir / "renewal-u-crash.journal.json", {
            "schema": "modops.renewal-journal.v1", "unit_id": "u-crash",
            "tier": 1500, "wave_index": 1, "lock": "abc",
            "stage": "R3", "snapshot": str(snap_tok),
            "done": ["R0", "R1", "R2"], "attempt": 0,
        })
        rolled = []
        size.reconcile_renewal_journals(state_dir, lambda rec: (rolled.append(rec), size._renew_rollback(
            state_dir, self.prof, self.mo2 / "overwrite", self.base / "catalog.json", rec))[-1])
        self.assertTrue(rolled)
        self.assertFalse(aborted.exists())
        self.assertFalse(rb_meta.exists())

    def test_execute_renewal_soft_ref_block_and_invariance_rollback(self):
        new_arc = self.mo2 / "downloads" / "NewModFail-1.0.zip"
        sha = _write_archive(new_arc, {"NewMod.esp": plugin_bytes([group("DIAL", b"")])})
        spec = {
            "slots": {
                "combat-slot": {
                    "current": "old",
                    "save_locked": False,
                    "candidates": [
                        {
                            "id": "old", "name": "OldMod", "category": "Combat",
                            "quality_tier": 1, "cht_coverage": 0.0, "esl": False,
                            "supersedes": [], "known_defects": 0, "full_slots": 1,
                            "plugins": ["OldMod.esp"], "dll": False,
                            "runtimes": ["1.7.104"], "save_safe": True, "pin_verified": True,
                        },
                        {
                            "id": "new", "name": "NewMod", "category": "Combat",
                            "quality_tier": 3, "cht_coverage": 0.0, "esl": False,
                            "supersedes": ["old"], "known_defects": 0, "full_slots": 1,
                            "plugins": ["NewMod.esp"], "dll": False,
                            "runtimes": ["1.7.104"], "save_safe": True, "pin_verified": True,
                            "archive": "NewModFail-1.0.zip", "sha256": sha,
                        },
                    ],
                },
            },
            "soft_refs": {"oldmod.esp": ["OtherMod/cfg.ini"]},
        }
        state_dir, snap_root, store_root = self.base / "st2", self.base / "sn2", self.base / "sr2"
        res = size.execute_renewal(
            self.ctx, spec, save_mode="clean_save", execute=True,
            state_dir=state_dir, snap_root=snap_root, store_root=store_root,
        )
        self.assertEqual(res["plan"]["combat-slot"]["decision"], "SUPERSESSION_ORPHANED_PATCHES")
        self.assertEqual(res["results"], [])
        self.assertFalse((self.mo2 / "mods" / "NewMod").exists())

        # active_save with a declared plugin swap is blocked at planning, before any staging
        spec_inv = {**spec, "soft_refs": {}}
        res2 = size.execute_renewal(
            self.ctx, spec_inv, save_mode="active_save", execute=True,
            state_dir=self.base / "st3", snap_root=self.base / "sn3", store_root=self.base / "sr3",
        )
        self.assertEqual(res2["plan"]["combat-slot"]["decision"], "RENEWAL_REQUIRES_NEW_GAME")
        self.assertEqual(res2["results"], [])
        self.assertFalse((self.mo2 / "mods" / "NewMod").exists())

        # Undeclared plugins pass planning; R6 invariance catches the FormID drop before R7 and rolls back
        old_esp = plugin_bytes([group("DIAL", record("DIAL", 0x01000800, []))])
        (self.old_mod / "OldMod.esp").write_bytes(old_esp)
        inv_arc = self.mo2 / "downloads" / "NewModInv-1.0.zip"
        inv_sha = _write_archive(inv_arc, {"OldMod.esp": plugin_bytes([group("DIAL", b"")])})
        old_c, new_c = spec["slots"]["combat-slot"]["candidates"]
        spec_r6 = {"soft_refs": {}, "slots": {"combat-slot": {"current": "old", "candidates": [
            {**old_c, "plugins": []},
            {**new_c, "plugins": [], "archive": "NewModInv-1.0.zip", "sha256": inv_sha},
        ]}}}
        res3 = size.execute_renewal(
            self.ctx, spec_r6, save_mode="active_save", execute=True,
            state_dir=self.base / "st4", snap_root=self.base / "sn4", store_root=self.base / "sr4",
        )
        self.assertEqual(res3["plan"]["combat-slot"]["decision"], "UPGRADE_REPLACE")
        self.assertEqual(res3["results"][0]["status"], "QUARANTINED")
        self.assertEqual(res3["results"][0]["reason"], "PLUGIN_INVARIANCE_BLOCKED_ACTIVE_SAVE")
        self.assertFalse((self.mo2 / "mods" / "NewMod").exists())
        self.assertEqual((self.old_mod / "OldMod.esp").read_bytes(), old_esp)
        self.assertIn("*OldMod.esp", (self.prof / "plugins.txt").read_text(encoding="utf-8"))


class TestCliAndReadOnlyGuards(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.prof = self.mo2 / "profiles" / "Smoke"
        self.prof.mkdir(parents=True, exist_ok=True)
        (self.prof / "modlist.txt").write_text("+ModA\n", encoding="utf-8")
        (self.prof / "plugins.txt").write_text("*Skyrim.esm\n", encoding="utf-8")
        (self.prof / "loadorder.txt").write_text("Skyrim.esm\n", encoding="utf-8")
        mod_a = self.mo2 / "mods" / "ModA" / "textures"
        mod_a.mkdir(parents=True, exist_ok=True)
        (mod_a / "x.dds").write_bytes(b"DDS x")
        self.catalog([self.entry("ModA")])

    def _ctx_args(self):
        return [
            "--profile", "Smoke", "--mo2", str(self.mo2), "--game-root", str(self.game),
            "--ini-dir", str(self.ini), "--catalog", str(self.base / "catalog.json"),
            "--tools-dir", str(self.base / "tools"),
        ]

    def test_build_pipeline_stays_read_only_and_new_cli_commands_run(self):
        rc_ro = modops.main(["build-pipeline", *self._ctx_args(), "--pack-bsa", "ModA", "--execute"])
        self.assertNotEqual(rc_ro, 0)
        rc_bp = modops.main(["build-pipeline", *self._ctx_args(), "--pack-bsa", "ModA"])
        self.assertEqual(rc_bp, 0)
        rc_pack = modops.main(["pack-bsa", *self._ctx_args(), "--mod", "ModA"])
        self.assertEqual(rc_pack, 0)
        _write_clean_receipts(self.prof, 1500)
        rc_tier = modops.main(["tier-expand", *self._ctx_args(), "--size", "1500"])
        self.assertEqual(rc_tier, 0)
        out_spec = self.base / "cli-renew.json"
        rc_renew = modops.main(["renew", *self._ctx_args(), "--output", str(out_spec)])
        self.assertEqual(rc_renew, 0)
        self.assertTrue(out_spec.is_file())
