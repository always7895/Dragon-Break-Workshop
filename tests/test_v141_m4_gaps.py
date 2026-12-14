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
        (self.prof / "modlist.txt").write_text("".join(f"+M{i}\n" for i in range(2000)), encoding="utf-8")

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

    def test_known_fileid_never_falls_back_to_another_download_of_the_mod(self):
        (arc := self.mo2 / "downloads" / "Other.7z").write_bytes(b"x")
        arc.with_name("Other.7z.meta").write_text("[General]\nmodID=7001\nfileID=1\n", encoding="utf-8")
        files = [{"fileId": 70010, "name": "Clean.7z", "category": "MAIN", "version": "1", "date": 1700000000}]
        q = lambda qs, variables=None, **_k: {"files": {"files": files}} if "files:" in qs else {"mods": {"nodes": [{"modId": 7001, "name": "Clean", "summary": "SE", "endorsements": 3000}]}}
        rep = sources.curate_tier_batch(self.ctx, target_tier=2000, target_count=1, discover=True, max_calls=40, query_fn=q,
                                        files_fn=lambda *_a, **_k: files, contents_fn=lambda *_a, **_k: ["Clean.esl"],
                                        slots_path=ROOT / "config" / "renewal-slots.json")
        self.assertEqual((rep["entries"][0]["fileid"], rep["entries"][0]["archive"], rep["click_count"]), (70010, "", 1))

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


def _esl(data):
    return data[:8] + (0x200).to_bytes(4, "little") + data[12:]


def _renew_spec(new_name="NewMod", **new):
    base = {"category": "Combat", "cht_coverage": 0.0, "esl": False, "known_defects": 0, "full_slots": 1,
            "dll": False, "runtimes": ["1.7.104"], "save_safe": True, "pin_verified": True}
    return {"soft_refs": {}, "slots": {"combat-slot": {"current": "old", "candidates": [
        {**base, "id": "old", "name": "OldMod", "quality_tier": 1, "supersedes": [], "plugins": ["OldMod.esp"]},
        {**base, "id": "new", "name": new_name, "quality_tier": 3, "supersedes": ["old"], "plugins": ["NewMod.esp"], **new}]}}}


class TestV141ReviewFixes(FakeMO2, unittest.TestCase):
    """Carbon/Neon review of f179285d: P0 and P1 regressions."""
    def setUp(self):
        super().setUp()
        self.prof = self.mo2 / "profiles" / "Smoke"
        (self.prof / "saves").mkdir(parents=True, exist_ok=True)
        (self.prof / "modlist.txt").write_text("+OldMod\n", encoding="utf-8")
        (self.prof / "plugins.txt").write_text("*Skyrim.esm\n*OldMod.esp\n", encoding="utf-8")
        (self.prof / "loadorder.txt").write_text("Skyrim.esm\nOldMod.esp\n", encoding="utf-8")
        (self.mo2 / "mods" / "OldMod").mkdir(parents=True, exist_ok=True)
        (self.mo2 / "mods" / "OldMod" / "OldMod.esp").write_bytes(plugin_bytes([group("DIAL", b"")]))
        self.catalog([self.entry("OldMod", kind="nexus", category="Animation", modid=1111, fileid=2222, plugins=["OldMod.esp"], priority=1)])
        self.sha = _write_archive(self.mo2 / "downloads" / "NewMod-1.0.zip", {"NewMod.esp": plugin_bytes([group("DIAL", b"")])})
        self.state = self.base / "state"

    def _run(self, spec, execute=True, **kw):
        return size.execute_renewal(self.ctx, spec, save_mode="clean_save", execute=execute, state_dir=self.state,
                                    snap_root=self.base / "snaps", store_root=self.base / "store", **kw)

    def test_dry_run_lists_pending_journal_without_rollback(self):
        orphan = self.mo2 / "mods" / "Orphan"
        orphan.mkdir(parents=True)
        modops.write_json(self.state / ".rollback-u1.json", {"staged_dirs": [str(orphan)], "cat_backup": None})
        modops.write_json(self.state / "renewal-u1.journal.json", {"schema": "modops.renewal-journal.v1", "unit_id": "u1", "stage": "R3"})
        with mock.patch("modops_tool_engine.require_idle", side_effect=AssertionError("dry run must not idle-check")):
            dry = self._run(_renew_spec(archive="NewMod-1.0.zip", sha256=self.sha), execute=False)
        self.assertEqual(dry["pending_journals"], ["renewal-u1.journal.json"])
        self.assertEqual(dry["reconciled"], [])
        self.assertTrue(orphan.is_dir() and (self.state / "renewal-u1.journal.json").is_file())
        size.execute_renewal(self.ctx, {"slots": {}}, execute=False, state_dir=self.base / "fresh-state")
        self.assertFalse((self.base / "fresh-state").exists())

    def test_unverified_save_fails_closed_on_execute(self):
        (self.prof / "saves" / "corrupt.ess").write_bytes(b"not a save")
        rep = self._run(_renew_spec(archive="NewMod-1.0.zip", sha256=self.sha))
        self.assertEqual(rep["blocked"], "SAVE_PLUGIN_LIST_UNVERIFIED")
        self.assertFalse(rep["executed"])
        self.assertFalse((self.mo2 / "mods" / "NewMod").exists())
        self.assertNotEqual(modops.main(["renew", "--profile", "Smoke", "--mo2", str(self.mo2), "--game-root", str(self.game), "--ini-dir", str(self.ini),
                                         "--catalog", str(self.base / "catalog.json"), "--spec", str(self._spec_file()), "--save-mode", "clean_save", "--execute"]), 0)

    def _spec_file(self):
        modops.write_json(path := self.base / "spec.json", _renew_spec(archive="NewMod-1.0.zip", sha256=self.sha))
        return path

    def test_r3_journals_staged_dir_before_copy_and_rolls_back_partial_copy(self):
        real, seen = shutil.copytree, []
        def boom(src, dst, *a, **kw):
            if Path(dst).parent == self.mo2 / "mods":
                seen.append(json.loads(next(self.state.glob(".rollback-*.json")).read_text(encoding="utf-8"))["staged_dirs"])
                Path(dst).mkdir()
                raise OSError("disk full")
            return real(src, dst, *a, **kw)
        with mock.patch.object(size.shutil, "copytree", boom):
            rep = self._run(_renew_spec(archive="NewMod-1.0.zip", sha256=self.sha))
        self.assertEqual(seen[0], [str(self.mo2 / "mods" / "NewMod")])
        self.assertEqual(len(seen), 2)  # one retry from R2
        self.assertTrue(rep["results"][0]["reason"].startswith("R3_FAILED:OSError"))
        self.assertFalse((self.mo2 / "mods" / "NewMod").exists())

    def test_r5_counts_espfe_as_light_and_r7_reenables_catalogued_mod(self):
        bulk = self.mo2 / "mods" / "Bulk"
        bulk.mkdir(parents=True)
        names = [f"Fe{i:03}.esp" for i in range(245)]
        for n in names: (bulk / n).write_bytes(_esl(plugin_bytes([group("DIAL", b"")])))
        (self.prof / "modlist.txt").write_text("+Bulk\n+OldMod\n", encoding="utf-8")
        (self.prof / "plugins.txt").write_text("*Skyrim.esm\n*OldMod.esp\n" + "".join(f"*{n}\n" for n in names), encoding="utf-8")
        self.catalog([self.entry("OldMod", plugins=["OldMod.esp"]), self.entry("NewMod", enabled=False, plugins=["NewMod.esp"])])
        rep = self._run(_renew_spec(archive="NewMod-1.0.zip", sha256=self.sha))
        self.assertEqual(rep["results"][0]["status"], "PROMOTED")
        by = {e["name"]: e for e in json.loads((self.base / "catalog.json").read_text(encoding="utf-8"))["entries"]}
        self.assertTrue(by["NewMod"]["enabled"])
        self.assertFalse(by["OldMod"]["enabled"])
        for n in names: (bulk / n).write_bytes(plugin_bytes([group("DIAL", b"")]))  # 245 real full plugins: over 244
        spec = _renew_spec("NewMod2", archive="NewMod-1.0.zip", sha256=self.sha)
        spec["slots"]["combat-slot"]["candidates"][0].update(name="NewMod", plugins=["NewMod.esp"])
        shutil.rmtree(self.base / "snaps")
        self.assertEqual(self._run(spec)["results"][0]["reason"], "R5_FAILED")

    def test_end_to_end_discover_nexus_download_meta_to_promotion(self):
        self.catalog([self.entry("Dynamic Animation Replacer", kind="nexus", category="Animation", modid=33746, fileid=111, plugins=[], priority=1)])
        (self.mo2 / "mods" / "Dynamic Animation Replacer").mkdir(parents=True)
        (self.prof / "modlist.txt").write_text("+Dynamic Animation Replacer\n", encoding="utf-8")
        arc = self.mo2 / "downloads" / "OAR-92109-2-5.zip"
        _write_archive(arc, {"SKSE/Plugins/OpenAnimationReplacer.dll": b"MZ"})
        arc.with_name(arc.name + ".meta").write_text("[General]\nmodID=92109\nfileID=88001\n", encoding="utf-8")
        spec = sources.discover_renewal_spec(
            self.ctx, discover=True, save_mode="clean_save", slots_path=ROOT / "config" / "renewal-slots.json", max_calls=15,
            query_fn=lambda *_a, **_kw: {"mods": {"nodes": []}}, github_fn=lambda _r: {},
            files_fn=lambda mid, **_kw: [{"fileId": 88001 if mid == 92109 else 1, "name": "OAR.7z", "category": "MAIN", "date": 1700000000}],
            contents_fn=lambda _m, _f, **_kw: ["SKSE/Plugins/OpenAnimationReplacer.dll"])
        oar = next(c for c in spec["slots"]["animation-replacer"]["candidates"] if c["id"] == "oar-92109")
        self.assertEqual((oar["fileid"], oar["archive"], oar["pin_verified"]), (88001, arc.name, True))
        self.assertEqual(spec["plan"]["animation-replacer"]["decision"], "UPGRADE_REPLACE")
        self.assertFalse((self.mo2 / "modops").exists())  # dry discovery writes no default click page
        oar.pop("archive")  # the .meta modID/fileID index alone must hand R0 the archive
        run = lambda n: size.execute_renewal(self.ctx, spec, save_mode="clean_save", execute=True, state_dir=self.state / n,
                                             snap_root=self.base / f"snaps{n}", store_root=self.base / "store")
        self.assertEqual([r["status"] for r in run("a")["results"]], ["QUARANTINED"])  # INV3: no sha256/md5 pin, no install
        self.assertFalse((self.mo2 / "mods" / "Open Animation Replacer").exists())
        oar["md5"] = hashlib.md5(arc.read_bytes()).hexdigest()  # the Nexus files.json md5 pin
        self.assertEqual([r["status"] for r in run("b")["results"]], ["PROMOTED"])
        self.assertTrue((self.mo2 / "mods" / "Open Animation Replacer" / "SKSE" / "Plugins" / "OpenAnimationReplacer.dll").is_file())

    def test_github_candidate_reaches_click_list(self):
        self.catalog([self.entry("Nemesis Unlimited Behavior Engine", kind="nexus", modid=60033, fileid=1, plugins=["FNIS.esp"], priority=1)])
        (self.prof / "modlist.txt").write_text("+Nemesis Unlimited Behavior Engine\n", encoding="utf-8")
        spec = sources.discover_renewal_spec(self.ctx, save_mode="clean_save", slots_path=ROOT / "config" / "renewal-slots.json")
        self.assertIn("https://github.com/Monitor221hz/Pandora-Behaviour-Engine-Plus/releases/latest", [c["url"] for c in spec["owner_click_needed"]])
        with mock.patch.object(modops, "request_json", side_effect=modops.ModopsError("offline")):
            self.assertEqual(sources._gh_latest("Monitor221hz/Pandora-Behaviour-Engine-Plus"), {})
        with mock.patch.object(modops, "request_json") as m:
            for bad in ("../evil", "org/..", "org/.", "./x", ".org/x", "org./x", "a..b/x", "a/b/c"):
                self.assertEqual(sources._gh_latest(bad), {}, bad)
            m.assert_not_called()
        self.assertTrue(sources._valid_gh_repo("o-1/.github"))

    def test_unpack_candidate_refuses_nexus_unsafe_names_and_fomod_only(self):
        dest = self.base / "u"
        with self.assertRaisesRegex(ValueError, "NEXUS_DOWNLOAD_REFUSED"):
            size._unpack_candidate({"id": "x", "url": "https://www.nexusmods.com/skyrimspecialedition/mods/1", "sha256": "a" * 64}, dest / "a", self.ctx)
        with self.assertRaisesRegex(ValueError, "UNSAFE_ARCHIVE_NAME"):
            size._unpack_candidate({"id": "x", "archive": "..\\evil.zip", "url": "https://github.com/o/r/a.zip", "sha256": "a" * 64}, dest / "b", self.ctx)
        self.assertIsNone(size._locate_archive({"archive": "../downloads/NewMod-1.0.zip"}, self.ctx))
        got = []
        good = self.base / "src" / "Mod.zip"
        sha = _write_archive(good, {"Data/data/x.txt": b"x", "Data/textures/a.dds": b"DDS "})
        with mock.patch.object(modops, "download_verified", lambda url, path, sha256: got.append(path.name) or good):
            size._unpack_candidate({"id": "x", "url": "https://github.com/o/r/releases/download/v1/Mod.zip?raw=1", "sha256": sha}, dest / "c", self.ctx)
        self.assertEqual(got, ["Mod.zip"])
        self.assertEqual(sorted(p.relative_to(dest / "c").as_posix() for p in (dest / "c").rglob("*") if p.is_file()), ["data/x.txt", "textures/a.dds"])
        fomod = self.mo2 / "downloads" / "Fomod.zip"
        fsha = _write_archive(fomod, {"fomod/ModuleConfig.xml": b"<config/>", "00 Core/Core.esp": b"TES4"})
        with self.assertRaisesRegex(ValueError, "FOMOD_ONLY_ARCHIVE"):
            size._unpack_candidate({"id": "f", "archive": "Fomod.zip", "sha256": fsha}, dest / "d", self.ctx)

    @unittest.skipUnless(os.name == "nt", "NTFS junction")
    def test_soft_ref_scan_skips_junctions(self):
        import _winapi
        outside = self.base / "outside" / "SKSE" / "Plugins"
        outside.mkdir(parents=True)
        (outside / "cfg.ini").write_text("target = OldMod.esp\n", encoding="utf-8")
        (skse := self.mo2 / "mods" / "Linker" / "SKSE").mkdir(parents=True)
        _winapi.CreateJunction(str(outside), str(skse / "Plugins"))
        (self.prof / "modlist.txt").write_text("+Linker\n+OldMod\n", encoding="utf-8")
        self.assertNotIn("oldmod.esp", size.scan_profile_soft_refs(self.ctx)[0])



    def test_r5_never_reads_replaced_mod_plugin_and_scans_undeclared_plugins(self):
        (self.mo2 / "mods" / "OldMod" / "FNIS.esp").write_bytes(plugin_bytes([group("DIAL", b"")]))
        (self.prof / "plugins.txt").write_text("*Skyrim.esm\n*OldMod.esp\n*FNIS.esp\n", encoding="utf-8")
        spec = _renew_spec(archive="NewMod-1.0.zip", sha256=self.sha, plugins=["NewMod.esp", "FNIS.esp"])
        spec["slots"]["combat-slot"]["candidates"][0]["plugins"] = ["OldMod.esp", "FNIS.esp"]
        rep = self._run(spec)
        self.assertIn("RENEWAL_PLUGIN_MISSING: ['FNIS.esp']", rep["results"][0]["reason"])
        self.assertIn("*FNIS.esp", (self.prof / "plugins.txt").read_text(encoding="utf-8"))  # rolled back, no ghost
        sha = _write_archive(self.mo2 / "downloads" / "NewMod-2.0.zip", {"NewMod.esp": plugin_bytes([]), "Extra.esp": plugin_bytes([])})
        shutil.rmtree(self.base / "snaps")
        (self.prof / "plugins.txt").write_text("*Skyrim.esm\n*OldMod.esp\n", encoding="utf-8")
        rep = self._run(_renew_spec(archive="NewMod-2.0.zip", sha256=sha))
        self.assertEqual(rep["results"][0]["status"], "PROMOTED")
        self.assertEqual((self.prof / "plugins.txt").read_text(encoding="utf-8").split(), ["*Skyrim.esm", "*NewMod.esp", "*Extra.esp"])
        by = {e["name"]: e for e in json.loads((self.base / "catalog.json").read_text(encoding="utf-8"))["entries"]}
        self.assertEqual(by["NewMod"]["plugins"], ["NewMod.esp", "Extra.esp"])

    def test_inactive_plugin_rows_are_reenabled(self):
        (self.prof / "plugins.txt").write_text("*Skyrim.esm\n*OldMod.esp\nFoo.esp\n", encoding="utf-8")
        size._promote_profile_files(self.prof, ["OldMod"], ["Foo"], ["OldMod.esp"], ["Foo.esp"])
        self.assertEqual((self.prof / "plugins.txt").read_text(encoding="utf-8").split(), ["*Skyrim.esm", "*Foo.esp"])
        (self.prof / "plugins.txt").write_text("*Skyrim.esm\nPack - Main.esp\n", encoding="utf-8")
        self.assertEqual(bp._activate_dummies(self.prof, ["Pack - Main.esp"]), ["Pack - Main.esp"])
        self.assertEqual((self.prof / "plugins.txt").read_text(encoding="utf-8").split("\n")[1], "*Pack - Main.esp")
        self.assertEqual(bp._activate_dummies(self.prof, ["Pack - Main.esp"]), [])

    def test_github_single_asset_without_digest_hands_archive_to_r0(self):
        self.catalog([self.entry("Nemesis Unlimited Behavior Engine", kind="nexus", modid=60033, fileid=1, plugins=["FNIS.esp"], priority=1)])
        (self.prof / "modlist.txt").write_text("+Nemesis Unlimited Behavior Engine\n", encoding="utf-8")
        rel = {"tag_name": "v1", "assets": [{"name": "Pandora.zip", "browser_download_url": "https://github.com/x/y/Pandora.zip"}]}
        disc = lambda: sources.discover_renewal_spec(self.ctx, discover=True, save_mode="clean_save", slots_path=ROOT / "config" / "renewal-slots.json",
                                                     query_fn=lambda *_a, **_k: {"mods": {"nodes": []}}, files_fn=lambda *_a, **_k: [], github_fn=lambda _r: rel)
        pick = lambda sp: next(c for sl in sp["slots"].values() for c in sl["candidates"] if c.get("repo"))
        c = pick(disc())
        self.assertEqual((c["archive"], c["pin_verified"], c.get("url"), c.get("sha256")), ("Pandora.zip", False, None, None))
        (self.mo2 / "downloads" / "Pandora.zip").write_bytes(b"PK")
        self.assertTrue(pick(disc())["pin_verified"])
        self.assertEqual(size._locate_archive(c, self.ctx), self.mo2 / "downloads" / "Pandora.zip")

    def test_download_index_newest_wins_and_cand_esl_flag(self):
        for i, name in enumerate(("old.7z", "new.7z")):
            (p := self.mo2 / "downloads" / name).write_bytes(b"x")
            p.with_name(name + ".meta").write_text(f"[General]\nmodID=5\nfileID={i + 1}\n", encoding="utf-8")
            os.utime(p, (1_700_000_000 + i, 1_700_000_000 + i))
        idx = sources._dl_index(self.ctx)
        self.assertEqual((idx["by_mod"][5].name, idx["by_id"][(5, 1)].name), ("new.7z", "old.7z"))
        c = sources._cand_from_entry({"plugins": ["Fe.esp"], "esl": True}, "c")
        self.assertEqual((c["esl"], c["full_slots"]), (True, 0))

    def test_reserved_names_and_read_only_cleanup(self):
        for bad in ("CON", "nul.esp", "COM1.7z", "lpt9"):
            self.assertFalse(size._bare(bad), bad)
        self.assertTrue(size._bare("CONSOLE.esp"))
        with self.assertRaisesRegex(Exception, "unsafe BSA name"):
            bp.run_bsarch_pack(self.base / "BSArch64.exe", self.mo2 / "mods" / "OldMod", "AUX.bsa", [], compress=False)
        (ro := self.base / "ro" / "sub" / "f.txt").parent.mkdir(parents=True)
        ro.write_bytes(b"x")
        os.chmod(ro, 0o444)
        size._rmtree(self.base / "ro")
        self.assertFalse((self.base / "ro").exists())
        (ro2 := self.mo2 / "mods" / "OldMod" / "a" / "b.txt").parent.mkdir(parents=True)
        ro2.write_bytes(b"x")
        os.chmod(ro2, 0o444)
        bp._delete_and_prune(self.mo2 / "mods" / "OldMod", "a/b.txt")
        self.assertFalse((self.mo2 / "mods" / "OldMod" / "a").exists())

class TestV141EvidenceAndCliFixes(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.prof = self.mo2 / "profiles" / "Smoke"
        self.prof.mkdir(parents=True, exist_ok=True)
        self.policy = self.base / "tier-expansion.json"
        shutil.copy2(ROOT / "config" / "tier-expansion.json", self.policy)
        self.catalog([self.entry("ModA")])
        (self.prof / "modlist.txt").write_text("".join(f"+M{i}\n" for i in range(2000)), encoding="utf-8")

    def _gates(self, ev): return {k: v for k, v in ev.items() if k not in ("ref_handles", "_sources")}

    def test_stale_tier1500_receipts_and_small_profile_never_promote_2000(self):
        _write_clean_receipts(self.prof, 1500)
        old = (self.prof / "modops-size.json").stat().st_mtime - 3600
        for p in self.prof.glob("modops-*.json"): os.utime(p, (old, old))
        modops.write_json(self.prof / "modops-size.json", {"schema": "modops.size.v1", "size": 2000})
        ev = size.collect_tier_live_evidence(self.ctx, 2000, policy_path=self.policy)
        self.assertEqual(set(self._gates(ev).values()), {"OPEN"})
        self.assertIn("modops-world.json", ev["_sources"]["stale"])
        passing = {g: "PASS" for g in self._gates(ev)} | {"ref_handles": 1}
        rep = size.promote_tier(self.ctx, 2000, execute=True, policy_path=self.policy, evidence=passing)
        self.assertFalse(rep["promoted"])
        self.assertEqual(size.effective_verified_max(self.policy), 1500)
        _write_clean_receipts(self.prof, 2000)
        self.assertEqual(set(self._gates(size.collect_tier_live_evidence(self.ctx, 2000, policy_path=self.policy)).values()), {"PASS"})
        (self.prof / "modlist.txt").write_text("+ModA\n", encoding="utf-8")
        self.assertEqual(set(self._gates(size.collect_tier_live_evidence(self.ctx, 2000)).values()), {"BELOW_TIER_FLOOR"})

    def test_each_gate_fails_closed_on_its_own_receipt_field(self):
        cases = [("modops-c1.json", lambda r: r.pop("status"), "vram_ram_leak_check"),
                 ("modops-c1.json", lambda r: r.update(selected_fg=True, fg_rollback=False, fg_ab={"worst": 1.0}), "crowded_city_ui_stress"),
                 ("modops-world.json", lambda r: r["perf"].update(status="FAIL"), "vram_ram_leak_check"),
                 ("modops-world.json", lambda r: r["log_gates"]["e4"]["papyrus"].update(status="FAIL"), "papyrus_zero_dumps"),
                 ("modops-verify.json", lambda r: r.update(crash={"dump": "x"}), "papyrus_zero_dumps"),
                 ("modops-skse-scan.json", lambda r: r.pop("unreadable_count"), "xedit_masters_dll_audit"),
                 ("modops-skse-scan.json", lambda r: r["counts"].update(UNVERIFIED_UNREADABLE=2), "xedit_masters_dll_audit"),
                 ("modops-world.json", lambda r: r["ui_qa"].update(status="FAIL"), "crowded_city_ui_stress"),
                 ("modops-readback.json", lambda r: r.update(unexpected_overwrite=["x"]), "crowded_city_ui_stress"),
                 ("modops-finalscan.json", lambda r: r["counts"].update(english_left=1), "cht_zero_gaps_and_mojibake"),
                 ("modops-refcount.json", lambda r: r.update(spec_count=0), "ref_handles_lt_800k"),
                 ("modops-world.json", lambda r: r.update(catalogue_sha256="0" * 64), "papyrus_zero_dumps")]
        for name, mutate, gate in cases:
            with self.subTest(name=name, gate=gate):
                _write_clean_receipts(self.prof, 2000)
                mutate(r := json.loads((self.prof / name).read_text(encoding="utf-8")))
                modops.write_json(self.prof / name, r)
                self.assertEqual(size.collect_tier_live_evidence(self.ctx, 2000, policy_path=self.policy)[gate], "OPEN")

    def test_promote_restores_catalogue_when_policy_write_fails(self):
        _write_clean_receipts(self.prof, 2000)
        before = (self.base / "catalog.json").read_bytes()
        real = size.atomic_replace_bytes
        def fail_policy(path, data, **kw):
            if Path(path) == self.policy: raise OSError("locked")
            return real(path, data, **kw)
        with mock.patch.object(size, "atomic_replace_bytes", fail_policy), self.assertRaises(OSError):
            size.promote_tier(self.ctx, 2000, execute=True, policy_path=self.policy)
        self.assertEqual((self.base / "catalog.json").read_bytes(), before)

    def test_cli_rejects_conflicting_flags_and_failed_apply(self):
        args = ["--profile", "Smoke", "--mo2", str(self.mo2), "--game-root", str(self.game), "--ini-dir", str(self.ini), "--catalog", str(self.base / "catalog.json")]
        ev = self.base / "ev.json"
        modops.write_json(ev, {})
        for extra in (["tier-expand", "--curate", "--execute"], ["tier-expand", "--promote", "--apply"], ["tier-expand", "--apply"],
                      ["tier-expand", "--promote", "--execute", "--evidence", str(ev)], ["renew", "--spec", str(ev), "--discover"]):
            with self.subTest(extra=extra):
                self.assertNotEqual(modops.main([extra[0], *args, *extra[1:]]), 0)
        with mock.patch.object(sources, "curate_tier_batch", lambda *a, **kw: {"applied": False}):
            self.assertEqual(modops.main(["tier-expand", *args, "--curate", "--apply"]), 1)

    def test_click_sidecar_and_dry_curate_write_nothing_by_default(self):
        out = self.base / "c.json"
        sources.write_click_list_html(out, "t", [])
        self.assertTrue(out.with_name("c.sidecar.json").is_file())
        self.assertNotIn(b"<!doctype", out.with_name("c.sidecar.json").read_bytes())
        rep = sources.curate_tier_batch(self.ctx, 2000, target_count=1, discover=False, query_fn=lambda *a, **k: {}, slots_path=ROOT / "config" / "renewal-slots.json")
        self.assertIsNone(rep["batch_file"])
        self.assertFalse((self.mo2 / "modops").exists())


    def test_receipt_for_another_tier_or_unsealed_go_never_passes(self):
        _write_clean_receipts(self.prof, 2000)
        self.assertEqual(set(self._gates(size.collect_tier_live_evidence(self.ctx, 2000, policy_path=self.policy)).values()), {"PASS"})
        modops.write_json(self.prof / "modops-c1.json", {**json.loads((self.prof / "modops-c1.json").read_text(encoding="utf-8")), "size": 1500})
        ev = size.collect_tier_live_evidence(self.ctx, 2000, policy_path=self.policy)
        self.assertIn("modops-c1.json", ev["_sources"]["stale"])
        _write_clean_receipts(self.prof, 2000)
        modops.write_json(self.prof / "modops-done.json", {"schema": "modops.done.v1", "status": "RUNNING", "rows": []})
        self.assertEqual(set(self._gates(size.collect_tier_live_evidence(self.ctx, 2000, policy_path=self.policy)).values()), {"OPEN"})

class TestV141PackFixes(TestExecutePackBsaWorkflow):
    def _runner(self, cmd, **kw):
        self.kw = kw
        stage, out_bsa = Path(cmd[2]), Path(cmd[3])
        out_bsa.write_bytes(bsa_file({p.relative_to(stage).as_posix(): p.read_bytes() for p in stage.rglob("*") if p.is_file()}, compressed=("-z" in cmd), embedded=True))
        return mock.Mock(returncode=0, stdout="ok")

    def test_activation_failure_restores_loose_files(self):
        with mock.patch.object(bp, "_idle", lambda: None), mock.patch.object(bp, "_activate_dummies", side_effect=OSError("plugins.txt locked")):
            row = bp.execute_pack_bsa(self.ctx, "PackMe", execute=True, runner=self._runner, packer_finder=lambda _c: self.fake_bsarch)["results"][0]
        self.assertEqual(row["status"], "ACTIVATE_FAILED")
        self.assertEqual((self.mod_dir / "sound" / "fx" / "hit.wav").read_bytes(), self.wav_bytes)
        self.assertEqual((self.kw["encoding"], self.kw["errors"]), ("utf-8", "replace"))

    def test_bsarch_refuses_unsafe_archive_name(self):
        for bad in ("..\\x.bsa", "a/b.bsa", "x.bsa.", "c:x.bsa"):
            with self.subTest(bad=bad), self.assertRaises(Exception):
                bp.run_bsarch_pack(self.fake_bsarch, self.mod_dir, bad, ["sound/fx/hit.wav"], compress=False, runner=self._runner)

    def test_packing_invalidates_pre_pack_receipts_and_counts_espfe(self):
        (self.prof / "modops-capacity.json").unlink()
        (fe := self.mo2 / "mods" / "PackMe" / "Fe.esp").write_bytes(_esl(plugin_bytes([])))
        (self.prof / "plugins.txt").write_text("*Skyrim.esm\n*Fe.esp\n", encoding="utf-8")
        modops.write_json(sp := self.prof / "modops-size.json", {"schema": "modops.size.v1", "size": 1500})
        os.utime(sp, (old := sp.stat().st_mtime - 3600, old))
        with mock.patch.object(bp, "_idle", lambda: None):
            rep = bp.execute_pack_bsa(self.ctx, "PackMe", execute=True, runner=self._runner, packer_finder=lambda _c: self.fake_bsarch)
        self.assertEqual(rep["results"][0]["status"], "PACKED")
        self.assertEqual(rep["light_count"], 1 + len(rep["results"][0]["dummies_activated"]))
        self.assertGreater(sp.stat().st_mtime, old + 1800)
        self.assertTrue(fe.is_file())


class TierMemo(unittest.TestCase):
    def test_tier_memo_scans_once_per_table_and_restores(self):
        import modops_stability as st
        calls = []
        with mock.patch.object(st, "plugin_paths", lambda m, g, mods: calls.append(1) or {"a": 1}):
            fake, saved = st.plugin_paths, size._tier_memo()
            st.plugin_paths("m", "g", ["x"])["b"] = 2  # a caller mutating its copy never poisons the memo
            self.assertEqual(({"a": 1}, 1), (st.plugin_paths("m", "g", ["x"]), len(calls)))
            size._tier_memo(saved)
            self.assertIs(fake, st.plugin_paths)
