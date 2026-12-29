from pathlib import Path
import hashlib, json, os, re, shutil, unittest
from fixture import FakeMO2, FakeRenewal, ROOT, put, searches, zip_file, pm, pn, po, rbytes, rjson, rtxt, md, ae, af, ain, at
from _helpers import group, plugin_bytes as _pb, record, sub
import modops, modops_size as size, modops_sources as sources, modops_stability as st

LIVE_BSARCH = Path(os.environ.get("MODOPS_LIVE_BSARCH", "__none__"))
BSARCH_SHA256 = "5a8f1fd36adb183fcf3eec04e092f61f2afa5e9a869ab181f81bd65a55e5b267"
GATES = ("ref_handles_lt_800k", "xedit_masters_dll_audit", "papyrus_zero_dumps", "vram_ram_leak_check", "crowded_city_ui_stress", "cht_zero_gaps_and_mojibake")
_SLOTS = ROOT / "config/renewal-slots.json"
_D = lambda ks, *vs: dict(zip(ks.split(), vs))
_write_archive = lambda path, files: modops.sha256(zip_file(path, files))
_esl = lambda data: data[:8] + (0x200).to_bytes(4, "little") + data[12:]


def _write_clean_receipts(prof_dir, tier_size, ref_handles=100000):
    ok, e4 = {"status": "PASS"}, {"e4": {"papyrus": {"status": "PASS", "unlisted_stack_blocks": 0}}}
    files = {
        "modops-size.json": {"schema": "modops.size.v1", "size": tier_size},
        "modops-refcount.json": {"spec_count": ref_handles, **ok},
        "modops-plugincheck.json": _D("schema status active malformed blocked disabled disabled_plugins", "modops.plugincheck.v1", "PASS", 5, [], [], [], []),
        "modops-deleted-records.json": _D("schema status missing unreadable unresolved_form_ids navmesh", "modops.deleted-records.v1", "PASS", [], [], {}, {"winning_deleted": []}),
        "modops-skse-scan.json": _D("schema incompatible unreadable unreadable_count counts", "modops.skse-scan.v1", [], [], 0, {"UNVERIFIED_UNREADABLE": 0}),
        "modops-world.json": _D("schema status crashed save_check visits log_gates perf ui_qa", "modops.worldqa.v5", "PASS", False, ok,
                                {"whiterun": ok, "dungeon": ok}, {**ok, **e4}, {**ok, "vram": {"delta_mib": 4096}, "frame_time": {"p1_low_fps": 72.0}}, ok),
        "modops-capacity.json": _D("schema over_capacity provisional counts", "modops.capacity.v1", False, 0, {"full": 5, "light": 0}),
        "modops-verify.json": _D("schema result launch_attempts game_closed profile_restored crash final_english log_gates",
                                 "modops.verify.v2", "VERIFY_PASS", 1, True, True, None, "PASS", e4),
        "modops-c1.json": _D("schema status fg_rollback selected_fg vistas", "modops.c1.v1", "PASS", True, False,
                             {"whiterun": {"median_fps": 95.0, "p1_low_fps": 72.0}, "riften": {"median_fps": 96.0, "p1_low_fps": 65.0},
                              "windhelm": {"median_fps": 105.0, "p1_low_fps": 78.0}}),
        "modops-readback.json": {"schema": "modops.settings-audit.v1", **ok, "differences": []},
        "modops-finalscan.json": {"schema": "modops.finalscan.v1", "ok": True, "counts": _D("english_left japanese_left mojibake_left raw_keys", 0, 0, 0, 0)},
        "modops-done.json": {"schema": "modops.done.v1", "status": "DONE", "rows": []},
    }
    for n, obj in files.items(): modops.write_json(prof_dir / n, obj)


def _renew_spec(new_name="NewMod", **new):
    b = _D("category cht_coverage esl known_defects full_slots dll runtimes save_safe pin_verified", "Combat", 0.0, False, 0, 1, False, ["1.7.104"], True, True)
    return {"soft_refs": {}, "slots": {"combat-slot": {"current": "old", "candidates": [
        {**b, "id": "old", "name": "OldMod", "quality_tier": 1, "supersedes": [], "plugins": ["OldMod.esp"]},
        {**b, "id": "new", "name": new_name, "quality_tier": 3, "supersedes": ["old"], "plugins": ["NewMod.esp"], **new}]}}}


class TestTierLiveEvidenceAndPromotion(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.prof, self.policy = self.mo2 / "profiles/Smoke", self.base / "tier-expansion.json"
        md(self.prof)
        modops.write_json(self.policy, _D("schema verified_tiers staged_targets max_tier_step max_ref_handles max_full_plugins max_light_plugins esl_bias_min_pct required_live_gates",
                                          "modops.tier-expansion.v1", [1000, 1500], [2000, 2500], 500, 800000, 244, 3800, 90.0, list(GATES)))
        self.catalog([self.entry("ModA")])
        put(self.prof / "modlist.txt", "".join(f"+M{i}\n" for i in range(2000)))

    def test_collect_evidence_stale_size_and_promote_tier(self):
        _write_clean_receipts(self.prof, 1500)
        stale = size.collect_tier_live_evidence(self.ctx, 2000)
        _write_clean_receipts(self.prof, 2000)
        ev = size.collect_tier_live_evidence(self.ctx, 2000)
        ready = size.promote_tier(self.ctx, 2000, execute=False, policy_path=self.policy, evidence=ev)
        v1 = size.effective_verified_max(self.policy)
        prom = size.promote_tier(self.ctx, 2000, execute=True, policy_path=self.policy, evidence=ev)
        ae(({g: "STALE_SIZE" for g in GATES}, {g: "PASS" for g in GATES}, ("modops.tier-promotion.v1", "READY", 1500), ("PROMOTED", 2000), "VERIFIED"), (
            {g: stale[g] for g in GATES}, {g: ev[g] for g in GATES}, (ready["schema"], ready["status"], v1),
            (prom["status"], size.effective_verified_max(self.policy)), rjson(self.base / "catalog.json")["scale"]["tier_status"]["2000"]))
        at(list(self.base.glob("catalog.json.backup-*")))

    def test_promote_tier_blocks_open_gate_and_oversized_step(self):
        _write_clean_receipts(self.prof, 2000, ref_handles=950000)
        ev = {**size.collect_tier_live_evidence(self.ctx, 2000), "papyrus_zero_dumps": "OPEN"}
        b1 = size.promote_tier(self.ctx, 2000, execute=True, policy_path=self.policy, evidence=ev)
        _write_clean_receipts(self.prof, 2500)
        b2 = size.promote_tier(self.ctx, 2500, execute=True, policy_path=self.policy, evidence=size.collect_tier_live_evidence(self.ctx, 2500))
        at(b1["status"] in ("BLOCKED", "UNVERIFIED") and b2["status"] in ("BLOCKED", "UNVERIFIED") and size.effective_verified_max(self.policy) == 1500)


class TestCurateTierBatch(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.prof = self.mo2 / "profiles/Smoke"
        md(self.prof)
        self.catalog([self.entry("BaseMod", category="Core", modid=10, fileid=100, priority=1)])

    def test_curate_tier_batch_filters_esl_caps_calls_and_writes_html(self):
        ni = [0]
        def fq(qs, variables=None, **_kw):
            if "files:" in qs: return {"files": {"files": [{"fileId": 2001, "name": "CleanEsl.7z", "category": "MAIN", "date": 1700000000}]}}
            nodes = [_D("modId name summary endorsements", 9000 + idx, f"Bad VR Overhaul {idx}", "Skyrim VR only", 5000) if j == 3
                     else _D("modId name summary endorsements", 7000 + idx, f"Clean Patch {idx}", "Skyrim SE 1.6.1170 ESL patch", 3500)
                     for j in range(1, 5) for idx in (ni[0] * 10 + j,)]
            ni[0] += 1
            return {"mods": {"nodes": nodes}}
        oj, oh = self.base / "batch-2000.json", self.base / "batch-2000-click.html"
        rep = sources.curate_tier_batch(
            self.ctx, target_tier=2000, target_count=5, discover=True, max_calls=40, output_path=oj, click_output=oh, apply=True, query_fn=fq,
            files_fn=lambda m, **_k: [_D("fileId name categoryId category version date sizeInBytes", m * 10, f"Mod_{m}.7z", 1, "MAIN", "1.2", 1700000000, 12345)],
            contents_fn=lambda m, _f, **_k: [f"BadVR_{m}.esp", f"SKSE/Plugins/BadVR_{m}.dll"] if m >= 9000 else [f"Clean_{m}.esl", f"textures/clean_{m}.dds"],
            slots_path=_SLOTS)
        ae(("modops.tier-batch.v1", 5, 6), (rep["schema"], len(rep["entries"]), len(rjson(self.base / "catalog.json")["entries"])))
        at(rep["esl_bias_pct"] >= 90.0 and rep["api_calls"] <= sources.TIER_1_CALL_CAP and all("VR" not in e["name"] for e in rep["entries"]) and oj.is_file() and oh.is_file())

    def test_known_fileid_never_falls_back_to_another_download_of_the_mod(self):
        put(self.mo2 / "downloads/Other.7z", b"x")
        put(self.mo2 / "downloads/Other.7z.meta", "[General]\nmodID=7001\nfileID=1\n")
        files = [_D("fileId name category version date", 70010, "Clean.7z", "MAIN", "1", 1700000000)]
        q = lambda qs, variables=None, **_k: {"files": {"files": files}} if "files:" in qs else {"mods": {"nodes": [{"modId": 7001, "name": "Clean", "summary": "SE", "endorsements": 3000}]}}
        rep = sources.curate_tier_batch(self.ctx, target_tier=2000, target_count=1, discover=True, max_calls=40, query_fn=q,
                                        files_fn=lambda *_a, **_k: files, contents_fn=lambda *_a, **_k: ["Clean.esl"], slots_path=_SLOTS)
        ae((70010, "", 1), (rep["entries"][0]["fileid"], rep["entries"][0]["archive"], rep["click_count"]))

    def test_curate_graphql_contents_use_or_filter_and_skip_unknown_manifests(self):
        lst, prows = {70010: 0, 70020: 5, 70030: 3}, {70030: [{"modId": 7003, "filePath": "Full/Full.esp"}]}
        def fq(q, _v=None, **_kw):
            if "modFileContents" in q:
                return {a: ({"totalCount": lst[int(f)]} if a[0] == "a" else {"nodes": prows.get(int(f), []) if "op:OR" in q else []})
                        for a, f in re.findall(r"(\w+):modFileContents\(filter:\{(?:op:AND,)?fileId:\[\{value:(\d+)\}\]", q)}
            if "modFiles(" in q:
                return {a: [_D("fileId name categoryId category version date", int(m) * 10, f"F{m}.7z", 1, "MAIN", "1.0", 1700000000)]
                        for a, m in re.findall(r'(m\d+):modFiles\(modId:"(\d+)"', q)}
            return {"mods": {"nodes": [_D("modId name summary endorsements", m, f"Clean Mod {m}", "Skyrim SE 1.6.1170", 3000) for m in (7001, 7002, 7003)]}}
        rep = sources.curate_tier_batch(self.ctx, target_tier=2000, target_count=3, discover=True, max_calls=20,
                                        output_path=self.base / "b.json", click_output=self.base / "b.html", query_fn=fq, slots_path=_SLOTS)
        ae(([7002], []), ([e["modid"] for e in rep["entries"]], rep["entries"][0]["plugins"]))


class TestDiscoverySoftRefsAndRenewal(FakeRenewal, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.old_mod = self.mp("OldMod")

    def test_scan_profile_soft_refs_finds_ini_reference_and_respects_exclude(self):
        put(self.mp("IniUser/SKSE/Plugins/custom.ini"), "target = OldMod.esp\n")
        put(self.prof / "modlist.txt", "+IniUser\n+OldMod\n")
        at("oldmod.esp" in size.scan_profile_soft_refs(self.ctx)[0] and "oldmod.esp" not in size.scan_profile_soft_refs(self.ctx, exclude_mods=("IniUser",))[0])

    def test_discover_renewal_spec_and_click_list_for_unpinned_winner(self):
        self.catalog([self.entry("Dynamic Animation Replacer", kind="nexus", category="Animation", modid=33746, fileid=111, plugins=[], priority=1)])
        put(self.prof / "modlist.txt", "+Dynamic Animation Replacer\n")
        ch = self.base / "renew-click.html"
        spec = sources.discover_renewal_spec(
            self.ctx, discover=True, save_mode="clean_save", slots_path=_SLOTS, max_calls=15, click_output=ch,
            query_fn=searches(lambda *_a, **_k: {"mods": {"nodes": [{"modId": 99001, "name": "Better Animator", "summary": "SKSE 1.7.104 plugin", "endorsements": 15000}]}}),
            files_fn=lambda m, **_k: [{"fileId": 88001, "name": "BetterAnim.7z", "category": "MAIN", "date": 1700000000}],
            contents_fn=lambda _m, _f, **_k: ["SKSE/Plugins/BetterAnim.dll"],
            github_fn=lambda _r: {"tag_name": "v2.5.1", "assets": [{"name": "OAR.7z", "browser_download_url": "https://example.invalid/OAR.7z", "digest": "sha256:" + "a" * 64}]})
        at(spec["schema"] == "modops.renewal-spec.v1" and "animation-replacer" in spec["slots"]
           and spec["plan"]["animation-replacer"]["decision"] == "BLOCKED_UNVERIFIED_SOURCE"
           and spec["owner_click_needed"] and ch.is_file() and "nx-99001" in [p["id"] for p in spec["peers"]["animation-replacer"]]
           and 99001 not in [c["modid"] for c in spec["owner_click_needed"]])

    def test_discovered_addon_peer_never_replaces_installed_framework(self):
        self.catalog([self.entry("SkyUI", kind="nexus", category="UI", modid=12604, fileid=1, plugins=["SkyUI_SE.esp"], priority=1)])
        put(self.prof / "modlist.txt", "+SkyUI\n")
        spec = sources.discover_renewal_spec(
            self.ctx, discover=True, save_mode="clean_save", slots_path=_SLOTS, max_calls=15, click_output=self.base / "renew-click.html",
            query_fn=searches(lambda *_a, **_k: {"mods": {"nodes": [{"modId": 106418, "name": "SkyUI SE - Difficulty Persistence Fix", "summary": "SKSE 1.7.104 plugin", "endorsements": 15000}]}}),
            files_fn=lambda m, **_k: [{"fileId": 449662, "name": "Fix.7z", "category": "MAIN", "date": 1700000000}],
            contents_fn=lambda _m, _f, **_k: ["SKSE/Plugins/DifficultyFix.dll"])
        ae((("KEEP_CURRENT", []), ["nx-106418"]), ((spec["plan"]["ui-base"]["decision"], spec["owner_click_needed"]), [p["id"] for p in spec["peers"]["ui-base"]]))
        af("nx-106418" in [c["id"] for c in spec["slots"]["ui-base"]["candidates"]])

    def test_execute_renewal_promote_rollback_and_journal_recovery(self):
        sha = _write_archive(self.mo2 / "downloads/NewMod-1.0.zip", {"NewMod.esp": _pb([group("DIAL", b"")])})
        spec, sd, sr = _renew_spec(archive="NewMod-1.0.zip", sha256=sha), self.base / "state", self.base / "snaps"
        dry = size.execute_renewal(self.ctx, spec, save_mode="clean_save", execute=False, state_dir=sd, snap_root=sr)
        at(dry["schema"] == "modops.renew-exec.v1" and not (dry["executed"] or self.mp("NewMod").exists()))
        live = size.execute_renewal(self.ctx, spec, save_mode="clean_save", execute=True, state_dir=sd, snap_root=sr)
        ptxt, by = rtxt(self.prof / "plugins.txt"), {e["name"]: e for e in rjson(self.base / "catalog.json")["entries"]}
        at(live["executed"] and live["results"][0]["status"] == "PROMOTED" and self.mp("NewMod/NewMod.esp").is_file()
           and (self.prof / "modops-renew-receipt.json").is_file() and "*NewMod.esp" in ptxt and "*OldMod.esp" not in ptxt
           and not by["OldMod"]["enabled"] and by["NewMod"]["enabled"])
        ab = self.mp("AbortedMod")
        put(ab / "orphan.txt", "x")
        tok = size.snapshot_profile(self.prof, self.mo2 / "overwrite", sr, "u-crash")
        rb_m = sd / ".rollback-u-crash.json"
        modops.write_json(rb_m, {"staged_dirs": [str(ab)], "cat_backup": None})
        modops.write_json(sd / "renewal-u-crash.journal.json", _D("schema unit_id tier wave_index lock stage snapshot done attempt",
                                                                  "modops.renewal-journal.v1", "u-crash", 1500, 1, "abc", "R3", str(tok), ["R0", "R1", "R2"], 0))
        rolled = []
        size.reconcile_renewal_journals(sd, lambda r: (rolled.append(r), size._renew_rollback(sd, self.prof, self.mo2 / "overwrite", self.base / "catalog.json", r))[-1])
        at(rolled and not (ab.exists() or rb_m.exists()))

    def test_execute_renewal_soft_ref_block_and_invariance_rollback(self):
        sha = _write_archive(self.mo2 / "downloads/NewModFail-1.0.zip", {"NewMod.esp": _pb([group("DIAL", b"")])})
        spec = {**_renew_spec(archive="NewModFail-1.0.zip", sha256=sha), "soft_refs": {"oldmod.esp": ["OtherMod/cfg.ini"]}}
        r1 = size.execute_renewal(self.ctx, spec, save_mode="clean_save", execute=True, state_dir=self.base / "st2", snap_root=self.base / "sn2")
        r2 = size.execute_renewal(self.ctx, {**spec, "soft_refs": {}}, save_mode="active_save", execute=True, state_dir=self.base / "st3", snap_root=self.base / "sn3")
        old_esp = _pb([group("DIAL", record("DIAL", 0x01000800, []))])
        put(self.old_mod / "OldMod.esp", old_esp)
        inv_sha = _write_archive(self.mo2 / "downloads/NewModInv-1.0.zip", {"OldMod.esp": _pb([group("DIAL", b"")])})
        oc_, nc_ = spec["slots"]["combat-slot"]["candidates"]
        r3 = size.execute_renewal(self.ctx, {"soft_refs": {}, "slots": {"combat-slot": {"current": "old", "candidates": [
            {**oc_, "plugins": []}, {**nc_, "plugins": [], "archive": "NewModInv-1.0.zip", "sha256": inv_sha}]}}},
            save_mode="active_save", execute=True, state_dir=self.base / "st4", snap_root=self.base / "sn4")
        ae((("SUPERSESSION_ORPHANED_PATCHES", []), ("RENEWAL_REQUIRES_NEW_GAME", []), ("UPGRADE_REPLACE", "QUARANTINED", "PLUGIN_INVARIANCE_BLOCKED_ACTIVE_SAVE")), (
            (r1["plan"]["combat-slot"]["decision"], r1["results"]), (r2["plan"]["combat-slot"]["decision"], r2["results"]),
            (r3["plan"]["combat-slot"]["decision"], r3["results"][0]["status"], r3["results"][0]["reason"])))
        at(not self.mp("NewMod").exists() and rbytes(self.old_mod / "OldMod.esp") == old_esp and "*OldMod.esp" in rtxt(self.prof / "plugins.txt"))


class TestCliAndReadOnlyGuards(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.prof = self.mo2 / "profiles/Smoke"
        self.profile_files(modlist="+ModA\n", plugins="*Skyrim.esm\n", loadorder="Skyrim.esm\n")
        put(self.mp("ModA/textures/x.dds"), b"DDS x")
        self.catalog([self.entry("ModA")])

    def _ctx_args(self): return [*self.cli_args(), "--tools-dir", str(self.base / "tools")]

    def test_new_cli_commands_run(self):
        _write_clean_receipts(self.prof, 1500)
        os_p = self.base / "cli-renew.json"
        ae((0, 0, True), (modops.main(["tier-expand", *self._ctx_args(), "--size", "1500"]),
                          modops.main(["renew", *self._ctx_args(), "--output", str(os_p)]), os_p.is_file()))


class TestV141ReviewFixes(FakeRenewal, unittest.TestCase):
    def test_dry_run_lists_pending_journal_without_rollback(self):
        orphan = self.mp("Orphan")
        md(orphan)
        modops.write_json(self.state / ".rollback-u1.json", {"staged_dirs": [str(orphan)], "cat_backup": None})
        modops.write_json(self.state / "renewal-u1.journal.json", {"schema": "modops.renewal-journal.v1", "unit_id": "u1", "stage": "R3"})
        with pm("modops_tool_engine.require_idle", se=AssertionError("dry run must not idle-check")):
            dry = self.renew(_renew_spec(archive="NewMod-1.0.zip", sha256=self.sha), execute=False)
        size.execute_renewal(self.ctx, {"slots": {}}, execute=False, state_dir=self.base / "fresh-state")
        ae((["renewal-u1.journal.json"], [], True, True, False),
           (dry["pending_journals"], dry["reconciled"], orphan.is_dir(), (self.state / "renewal-u1.journal.json").is_file(), (self.base / "fresh-state").exists()))

    def test_unverified_save_fails_closed_on_execute(self):
        put(self.prof / "saves/corrupt.ess", b"not a save")
        rep = self.renew(_renew_spec(archive="NewMod-1.0.zip", sha256=self.sha), save_mode=None)
        modops.main(["renew", *self.cli_args(), "--spec", str(self._spec_file()), "--execute"])
        ae(("active_save", "RENEWAL_REQUIRES_NEW_GAME", [], False), (rep["save_mode"], rep["plan"]["combat-slot"]["decision"], rep["results"], self.mp("NewMod").exists()))

    def _spec_file(self):
        modops.write_json(p := self.base / "spec.json", _renew_spec(archive="NewMod-1.0.zip", sha256=self.sha))
        return p

    def test_r3_journals_staged_dir_before_copy_and_rolls_back_partial_copy(self):
        real, seen = shutil.copytree, []
        def boom(src, dst, *a, **kw):
            if Path(dst).parent == self.mo2 / "mods":
                seen.append(json.loads(next(self.state.glob(".rollback-*.json")).read_text("utf-8"))["staged_dirs"])
                Path(dst).mkdir()
                raise OSError("disk full")
            return real(src, dst, *a, **kw)
        with pn(size.shutil, "copytree", boom): rep = self.renew(_renew_spec(archive="NewMod-1.0.zip", sha256=self.sha))
        ae(([str(self.mp("NewMod"))], 2), (seen[0], len(seen)))
        at(rep["results"][0]["reason"].startswith("R3_FAILED:OSError") and not self.mp("NewMod").exists())

    def test_r5_counts_espfe_as_light_and_r7_reenables_catalogued_mod(self):
        bulk, names = self.mp("Bulk"), [f"Fe{i:03}.esp" for i in range(245)]
        for n in names: put(bulk / n, _esl(_pb([group("DIAL", b"")])))
        self.profile_files(modlist="+Bulk\n+OldMod\n", plugins="*Skyrim.esm\n*OldMod.esp\n" + "".join(f"*{n}\n" for n in names))
        self.catalog([self.entry("OldMod", plugins=["OldMod.esp"]), self.entry("NewMod", enabled=False, plugins=["NewMod.esp"])])
        rep = self.renew(_renew_spec(archive="NewMod-1.0.zip", sha256=self.sha))
        by = {e["name"]: e for e in rjson(self.base / "catalog.json")["entries"]}
        for n in names: put(bulk / n, _pb([group("DIAL", b"")]))
        spec = _renew_spec("NewMod2", archive="NewMod-1.0.zip", sha256=self.sha)
        spec["slots"]["combat-slot"]["candidates"][0].update(name="NewMod", plugins=["NewMod.esp"])
        shutil.rmtree(self.base / "snaps")
        ae(("PROMOTED", True, False, "R5_FAILED"), (rep["results"][0]["status"], by["NewMod"]["enabled"], by["OldMod"]["enabled"], self.renew(spec)["results"][0]["reason"]))

    def test_end_to_end_discover_nexus_download_meta_to_promotion(self):
        self.catalog([self.entry("Dynamic Animation Replacer", kind="nexus", category="Animation", modid=33746, fileid=111, plugins=[], priority=1)])
        md(self.mp("Dynamic Animation Replacer"))
        put(self.prof / "modlist.txt", "+Dynamic Animation Replacer\n")
        arc = self.mo2 / "downloads/OAR-92109-2-5.zip"
        _write_archive(arc, {"SKSE/Plugins/OpenAnimationReplacer.dll": b"MZ"})
        put(arc.with_name(arc.name + ".meta"), "[General]\nmodID=92109\nfileID=88001\n")
        spec = sources.discover_renewal_spec(
            self.ctx, discover=True, save_mode="clean_save", slots_path=_SLOTS, max_calls=15,
            query_fn=lambda *_a, **_k: {"mods": {"nodes": []}}, github_fn=lambda _r: {},
            files_fn=lambda m, **_k: [{"fileId": 88001 if m == 92109 else 1, "name": "OAR.7z", "category": "MAIN", "date": 1700000000}],
            contents_fn=lambda _m, _f, **_k: ["SKSE/Plugins/OpenAnimationReplacer.dll"])
        oar = next(c for c in spec["slots"]["animation-replacer"]["candidates"] if c["id"] == "oar-92109")
        ae(((88001, arc.name, True), "UPGRADE_REPLACE", False), ((oar["fileid"], oar["archive"], oar["pin_verified"]), spec["plan"]["animation-replacer"]["decision"], (self.mo2 / "modops").exists()))
        oar.pop("archive")
        run = lambda n: size.execute_renewal(self.ctx, spec, save_mode="clean_save", execute=True, state_dir=self.state / n, snap_root=self.base / f"snaps{n}")
        r_a = [r["status"] for r in run("a")["results"]]
        ex_a = self.mp("Open Animation Replacer").exists()
        oar["md5"] = hashlib.md5(rbytes(arc)).hexdigest()
        ae((["QUARANTINED"], False, ["PROMOTED"], True), (r_a, ex_a, [r["status"] for r in run("b")["results"]], self.mp("Open Animation Replacer/SKSE/Plugins/OpenAnimationReplacer.dll").is_file()))

    def test_github_candidate_reaches_click_list(self):
        self.catalog([self.entry("Nemesis Unlimited Behavior Engine", kind="nexus", modid=60033, fileid=1, plugins=["FNIS.esp"], priority=1)])
        put(self.prof / "modlist.txt", "+Nemesis Unlimited Behavior Engine\n")
        spec = sources.discover_renewal_spec(self.ctx, save_mode="clean_save", slots_path=_SLOTS)
        ain("https://github.com/Monitor221hz/Pandora-Behaviour-Engine-Plus/releases/latest", [c["url"] for c in spec["owner_click_needed"]])
        with po(modops, "request_json", se=modops.ModopsError("offline")): ae({}, sources._gh_latest("Monitor221hz/Pandora-Behaviour-Engine-Plus"))
        with po(modops, "request_json") as m:
            for bad in ("../evil", "org/..", "org/.", "./x", ".org/x", "org./x", "a..b/x", "a/b/c"): ae({}, sources._gh_latest(bad), bad)
            m.assert_not_called()
        at(sources._valid_gh_repo("o-1/.github"))

    def test_unpack_candidate_refuses_nexus_unsafe_names_and_fomod_only(self):
        dest = self.base / "u"
        for msg, cand, sub_ in (
            ("NEXUS_DOWNLOAD_REFUSED", {"id": "x", "url": "https://www.nexusmods.com/skyrimspecialedition/mods/1", "sha256": "a" * 64}, "a"),
            ("UNSAFE_ARCHIVE_NAME", {"id": "x", "archive": "..\\evil.zip", "url": "https://github.com/o/r/a.zip", "sha256": "a" * 64}, "b"),
        ):
            with self.assertRaisesRegex(ValueError, msg): size._unpack_candidate(cand, dest / sub_, self.ctx)
        ae(None, size._locate_archive({"archive": "../downloads/NewMod-1.0.zip"}, self.ctx))
        got, good = [], self.base / "src/Mod.zip"
        sha = _write_archive(good, {"Data/data/x.txt": b"x", "Data/textures/a.dds": b"DDS "})
        with pn(modops, "download_verified", lambda u, p, s: got.append(p.name) or good):
            size._unpack_candidate({"id": "x", "url": "https://github.com/o/r/releases/download/v1/Mod.zip?raw=1", "sha256": sha}, dest / "c", self.ctx)
        ae((["Mod.zip"], ["data/x.txt", "textures/a.dds"]), (got, sorted(p.relative_to(dest / "c").as_posix() for p in (dest / "c").rglob("*") if p.is_file())))
        fsha = _write_archive(self.mo2 / "downloads/Fomod.zip", {"fomod/ModuleConfig.xml": b"<config/>", "00 Core/Core.esp": b"TES4"})
        with self.assertRaisesRegex(ValueError, "FOMOD_ONLY_ARCHIVE"): size._unpack_candidate({"id": "f", "archive": "Fomod.zip", "sha256": fsha}, dest / "d", self.ctx)

    @unittest.skipUnless(os.name == "nt", "NTFS junction")
    def test_soft_ref_scan_skips_junctions(self):
        import _winapi
        outside = self.base / "outside/SKSE/Plugins"
        put(outside / "cfg.ini", "target = OldMod.esp\n")
        md(skse := self.mp("Linker/SKSE"))
        _winapi.CreateJunction(str(outside), str(skse / "Plugins"))
        put(self.prof / "modlist.txt", "+Linker\n+OldMod\n")
        af("oldmod.esp" in size.scan_profile_soft_refs(self.ctx)[0])

    def test_r5_never_reads_replaced_mod_plugin_and_scans_undeclared_plugins(self):
        put(self.mp("OldMod/FNIS.esp"), _pb([group("DIAL", b"")]))
        put(self.prof / "plugins.txt", "*Skyrim.esm\n*OldMod.esp\n*FNIS.esp\n")
        spec = _renew_spec(archive="NewMod-1.0.zip", sha256=self.sha, plugins=["NewMod.esp", "FNIS.esp"])
        spec["slots"]["combat-slot"]["candidates"][0]["plugins"] = ["OldMod.esp", "FNIS.esp"]
        r1 = self.renew(spec)
        at("RENEWAL_PLUGIN_MISSING: ['FNIS.esp']" in r1["results"][0]["reason"] and "*FNIS.esp" in rtxt(self.prof / "plugins.txt"))
        sha = _write_archive(self.mo2 / "downloads/NewMod-2.0.zip", {"NewMod.esp": _pb([]), "Extra.esp": _pb([])})
        shutil.rmtree(self.base / "snaps")
        put(self.prof / "plugins.txt", "*Skyrim.esm\n*OldMod.esp\n")
        r2 = self.renew(_renew_spec(archive="NewMod-2.0.zip", sha256=sha))
        by = {e["name"]: e for e in rjson(self.base / "catalog.json")["entries"]}
        ae(("PROMOTED", ["*Skyrim.esm", "*NewMod.esp", "*Extra.esp"], ["NewMod.esp", "Extra.esp"]),
           (r2["results"][0]["status"], rtxt(self.prof / "plugins.txt").split(), by["NewMod"]["plugins"]))

    def test_inactive_plugin_rows_are_reenabled(self):
        put(self.prof / "plugins.txt", "*Skyrim.esm\n*OldMod.esp\nFoo.esp\n")
        size._promote_profile_files(self.prof, ["OldMod"], ["Foo"], ["OldMod.esp"], ["Foo.esp"])
        ae(["*Skyrim.esm", "*Foo.esp"], rtxt(self.prof / "plugins.txt").split())

    def test_github_single_asset_without_digest_hands_archive_to_r0(self):
        self.catalog([self.entry("Nemesis Unlimited Behavior Engine", kind="nexus", modid=60033, fileid=1, plugins=["FNIS.esp"], priority=1)])
        put(self.prof / "modlist.txt", "+Nemesis Unlimited Behavior Engine\n")
        rel = {"tag_name": "v1", "assets": [{"name": "Pandora.zip", "browser_download_url": "https://github.com/x/y/Pandora.zip"}]}
        pick = lambda: next(c for sl in sources.discover_renewal_spec(
            self.ctx, discover=True, save_mode="clean_save", slots_path=_SLOTS, query_fn=lambda *_a, **_k: {"mods": {"nodes": []}},
            files_fn=lambda *_a, **_k: [], github_fn=lambda _r: rel)["slots"].values() for c in sl["candidates"] if c.get("repo"))
        c = pick()
        ae(("Pandora.zip", False, None, None), (c["archive"], c["pin_verified"], c.get("url"), c.get("sha256")))
        put(self.mo2 / "downloads/Pandora.zip", b"PK")
        at(pick()["pin_verified"] and size._locate_archive(c, self.ctx) == self.mo2 / "downloads/Pandora.zip")

    def test_download_index_newest_wins_and_cand_esl_flag(self):
        for i, n in enumerate(("old.7z", "new.7z")):
            p = put(self.mo2 / "downloads" / n, b"x")
            put(p.with_name(n + ".meta"), f"[General]\nmodID=5\nfileID={i + 1}\n")
            os.utime(p, (1_700_000_000 + i, 1_700_000_000 + i))
        idx, c = sources._dl_index(self.ctx), sources._cand_from_entry({"plugins": ["Fe.esp"], "esl": True}, "c")
        ae(("new.7z", "old.7z", True, 0), (idx["by_mod"][5].name, idx["by_id"][(5, 1)].name, c["esl"], c["full_slots"]))

    def test_reserved_names_and_read_only_cleanup(self):
        for bad in ("CON", "nul.esp", "COM1.7z", "lpt9"): af(size._bare(bad), bad)
        ro = put(self.base / "ro/sub/f.txt", b"x")
        os.chmod(ro, 0o444)
        size._rmtree(self.base / "ro")
        at(size._bare("CONSOLE.esp") and not (self.base / "ro").exists())


class TestV141EvidenceAndCliFixes(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.prof, self.policy = self.mo2 / "profiles/Smoke", self.base / "tier-expansion.json"
        md(self.prof)
        shutil.copy2(ROOT / "config/tier-expansion.json", self.policy)
        self.catalog([self.entry("ModA")])
        put(self.prof / "modlist.txt", "".join(f"+M{i}\n" for i in range(2000)))

    def _gates(self, ev): return {k: v for k, v in ev.items() if k not in ("ref_handles", "_sources")}

    def test_stale_tier1500_receipts_and_small_profile_never_promote_2000(self):
        _write_clean_receipts(self.prof, 1500)
        old = (self.prof / "modops-size.json").stat().st_mtime - 3600
        for p in self.prof.glob("modops-*.json"): os.utime(p, (old, old))
        modops.write_json(self.prof / "modops-size.json", {"schema": "modops.size.v1", "size": 2000})
        ev = size.collect_tier_live_evidence(self.ctx, 2000, policy_path=self.policy)
        rep = size.promote_tier(self.ctx, 2000, execute=True, policy_path=self.policy, evidence={g: "PASS" for g in self._gates(ev)} | {"ref_handles": 1})
        _write_clean_receipts(self.prof, 2000)
        g_ok = set(self._gates(size.collect_tier_live_evidence(self.ctx, 2000, policy_path=self.policy)).values())
        put(self.prof / "modlist.txt", "+ModA\n")
        g_lo = set(self._gates(size.collect_tier_live_evidence(self.ctx, 2000)).values())
        ae(({"OPEN"}, False, 1500, {"PASS"}, {"BELOW_TIER_FLOOR"}), (set(self._gates(ev).values()), rep["promoted"], size.effective_verified_max(self.policy), g_ok, g_lo))
        ain("modops-world.json", ev["_sources"]["stale"])

    def test_each_gate_fails_closed_on_its_own_receipt_field(self):
        cases = (
            ("modops-c1.json", lambda r: r.pop("status"), "vram_ram_leak_check"),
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
            ("modops-world.json", lambda r: r.update(catalogue_sha256="0" * 64), "papyrus_zero_dumps"),
        )
        for name, mutate, gate in cases:
            with self.subTest(name=name, gate=gate):
                _write_clean_receipts(self.prof, 2000)
                mutate(r := rjson(self.prof / name))
                modops.write_json(self.prof / name, r)
                ae("OPEN", size.collect_tier_live_evidence(self.ctx, 2000, policy_path=self.policy)[gate])

    def test_promote_restores_catalogue_when_policy_write_fails(self):
        _write_clean_receipts(self.prof, 2000)
        before, real = rbytes(self.base / "catalog.json"), size.atomic_replace_bytes
        def fp(path, data, **kw):
            if Path(path) == self.policy: raise OSError("locked")
            return real(path, data, **kw)
        with pn(size, "atomic_replace_bytes", fp), self.assertRaises(OSError): size.promote_tier(self.ctx, 2000, execute=True, policy_path=self.policy)
        ae(before, rbytes(self.base / "catalog.json"))

    def test_cli_rejects_conflicting_flags_and_failed_apply(self):
        ev = self.base / "ev.json"
        modops.write_json(ev, {})
        for ex in (["tier-expand", "--curate", "--execute"], ["tier-expand", "--promote", "--apply"], ["tier-expand", "--apply"],
                   ["tier-expand", "--promote", "--execute", "--evidence", str(ev)], ["renew", "--spec", str(ev), "--discover"]):
            with self.subTest(extra=ex): at(modops.main([ex[0], *self.cli_args(), *ex[1:]]) != 0)
        with pn(sources, "curate_tier_batch", lambda *a, **kw: {"applied": False}):
            ae(1, modops.main(["tier-expand", *self.cli_args(), "--curate", "--apply"]))

    def test_dry_curate_writes_nothing_by_default(self):
        rep = sources.curate_tier_batch(self.ctx, 2000, target_count=1, discover=False, query_fn=lambda *a, **k: {}, slots_path=_SLOTS)
        at(rep["batch_file"] is None and not (self.mo2 / "modops").exists())

    def test_receipt_for_another_tier_or_unsealed_go_never_passes(self):
        _write_clean_receipts(self.prof, 2000)
        ae({"PASS"}, set(self._gates(size.collect_tier_live_evidence(self.ctx, 2000, policy_path=self.policy)).values()))
        modops.write_json(self.prof / "modops-c1.json", {**rjson(self.prof / "modops-c1.json"), "size": 1500})
        ain("modops-c1.json", size.collect_tier_live_evidence(self.ctx, 2000, policy_path=self.policy)["_sources"]["stale"])
        _write_clean_receipts(self.prof, 2000)
        modops.write_json(self.prof / "modops-done.json", {"schema": "modops.done.v1", "status": "RUNNING", "rows": []})
        ae({"OPEN"}, set(self._gates(size.collect_tier_live_evidence(self.ctx, 2000, policy_path=self.policy)).values()))


class TierMemo(unittest.TestCase):
    def test_tier_memo_scans_once_per_table_and_restores(self):
        calls = []
        with pn(st, "plugin_paths", lambda m, g, mods: calls.append(1) or {"a": 1}):
            fake, saved = st.plugin_paths, size._tier_memo()
            st.plugin_paths("m", "g", ["x"])["b"] = 2
            ae(({"a": 1}, 1), (st.plugin_paths("m", "g", ["x"]), len(calls)))
            size._tier_memo(saved)
            self.assertIs(fake, st.plugin_paths)
