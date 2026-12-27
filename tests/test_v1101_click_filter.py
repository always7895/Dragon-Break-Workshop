import json, random, sys, tempfile, types, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import fixture  # noqa: F401  a quiet PC
import modops, modops_add as add, modops_compat_patches as cpp, modops_nexus_api as nx, modops_owner_click as oc


def _e(name, modid, **kw):
    return {"name": name, "kind": "nexus", "modid": modid, "fileid": modid * 10, "archive": name + ".7z", **kw}


class ClickFilterTests(unittest.TestCase):
    def test_disabled_entries_never_reach_page(self):
        req = [_e("Active Mod", 11), _e("Alternate Start", 272, enabled=False), _e("Smoother Skies", 58250, profile_disabled=True), _e("NoFile Off", 99, fileid=None, enabled=False)]
        opt = [_e("Active 4K", 12), _e("Mead PBR", 145140, enabled=False)]
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / oc.OWNER_CLICK_PAGE
            plan = oc.write_owner_page(page, required=req, optional_4k=opt)
            html = page.read_text(encoding="utf-8")
        names = [r["mod_name"] for g in plan["groups"].values() for r in g] + [r["name"] for r in plan["url_only"]]
        self.assertEqual(sorted(names), ["Active 4K", "Active Mod"])
        self.assertIn("mods/11?", html)
        self.assertIn("mods/12?", html)
        for mid in (272, 58250, 99, 145140):
            self.assertNotIn(f"mods/{mid}?", html)
        self.assertEqual(plan["overall"]["total"], 1)

    def test_disabled_compat_filtered_and_none_inputs(self):
        def c(mid, **kw):
            return {"status": "PENDING_OWNER_CLICK", "nexus_modid": mid, "file_id": mid * 10, "file_name": f"P{mid}.7z", "file_check": "MATCH", "patch_plugins": [f"P{mid}.esp"], **kw}
        compat = [c(700), c(701, enabled=False), c(702, profile_disabled=True), c(703, enabled=False, status="MASTERLIST_URL_ONLY")]
        self.assertFalse(oc.compat_download_ok(compat[1]))
        self.assertFalse(oc.compat_download_ok(compat[2]))
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / oc.OWNER_CLICK_PAGE
            plan = oc.write_owner_page(page, required=[_e("Active Mod", 11)], optional_4k=None, compat_candidates=compat)
            html = page.read_text(encoding="utf-8")
        names = [r["mod_name"] for g in plan["groups"].values() for r in g] + [r["name"] for r in plan["url_only"]]
        self.assertEqual(sorted(names), ["Active Mod", "P700.esp"])
        self.assertIn("mods/700?", html)
        for mid in (701, 702, 703):
            self.assertNotIn(f"mods/{mid}?", html)
        plan = oc.owner_click_plan(required=None, optional_4k=None, compat_candidates=None, cache_roots=[])
        self.assertEqual(plan["overall"]["total"], 0)

    def test_state_round_trip_drops_disabled_compat(self):
        compat = [{"status": "PENDING_OWNER_CLICK", "nexus_modid": m, **kw} for m, kw in ((800, {}), (801, {"enabled": False}), (802, {"profile_disabled": True}))]
        with tempfile.TemporaryDirectory() as tmp:
            oc.save_state(tmp, compat_candidates=[None, "x", 3, *compat])
            self.assertEqual([c["nexus_modid"] for c in oc.load_state(tmp)["compat_candidates"]], [800])
            oc.save_state(tmp, optional_4k=[])  # a later save without compat keeps the filtered list
            self.assertEqual([c["nexus_modid"] for c in oc.load_state(tmp)["compat_candidates"]], [800])


class ZeroNotFoundCompatTests(unittest.TestCase):
    def _cand(self, modid, plugin, trigger="Trig.esp", **kw):
        base = {
            "id": f"c{modid}", "trigger_plugin": trigger, "target_plugins": [], "patch_plugins": [plugin] if plugin else [],
            "patch_files": [], "state": "TRUE", "nexus_modid": modid, "modid_source": "masterlist",
            "nexus_url": cpp.NEXUS_MOD_URL.format(modid), "file_hint": plugin, "file_id": None, "file_name": None,
            "file_check": None, "url_text": [], "catalogue_entries": [], "status": "NEEDS_FILE",
            "patch_for": [], "master_owners": {trigger: "Owner"}, "masterlist_text": "",
        }
        return {**base, **kw}

    def test_transient_misses_never_cached_and_purged_on_load(self):
        c1 = self._cand(66666, "COW_RS_Patch.esp", trigger="College Of Winterhold - Quest Expansion.esp")
        c2 = self._cand(94863, "The Heart of Dibella QE - RS Children Patch.esp", trigger="The Heart Of Dibella - Quest Expansion.esp")
        c3 = self._cand(77777, "RealMissing.esp")
        c1["file_check"], c2["file_check"], c3["file_check"] = "API_UNAVAILABLE", "NAME_ONLY", "NO_MATCH"
        cache = {}
        cpp._cache_store({"candidates": [c1, c2, c3]}, cache, 1000.0, {c1["id"], c2["id"], c3["id"]})
        self.assertNotIn(cpp._cache_key(c1), cache)
        self.assertNotIn(cpp._cache_key(c2), cache)
        self.assertIn(cpp._cache_key(c3), cache)
        # Pre-existing poisoned transient entries from older runs are ignored by _cache_apply.
        poisoned = {
            cpp._cache_key(c1): {"check": "API_UNAVAILABLE", "at": 999.0},
            cpp._cache_key(c2): {"check": "NAME_ONLY", "at": 999.0, "file_id": 406162},
            cpp._cache_key(c3): {"check": "NO_MATCH", "at": 999.0},
        }
        fresh = [self._cand(66666, "COW_RS_Patch.esp", trigger=c1["trigger_plugin"]),
                 self._cand(94863, "The Heart of Dibella QE - RS Children Patch.esp", trigger=c2["trigger_plugin"]),
                 self._cand(77777, "RealMissing.esp")]
        cpp._cache_apply({"candidates": fresh}, poisoned, 1000.0)
        self.assertFalse(fresh[0].get("cached_miss"))
        self.assertFalse(fresh[1].get("cached_miss"))
        self.assertTrue(fresh[2].get("cached_miss"))

    def test_patcher_scripts_and_skypatcher_advisories_never_needs_file(self):
        u_164 = {"url": "https://www.nexusmods.com/skyrimspecialedition/mods/164/", "nexus_mod_id": 164, "nexus_game": "skyrimspecialedition"}
        u_19160 = {"url": "https://www.nexusmods.com/skyrimspecialedition/mods/19160/", "nexus_mod_id": 19160, "nexus_game": "skyrimspecialedition"}
        u_real = {"url": "https://www.nexusmods.com/skyrimspecialedition/mods/36042/", "nexus_mod_id": 36042, "nexus_game": "skyrimspecialedition"}
        by_pl = {"unlimitedbookshelves.esp": {"name": "Unlimited Bookshelves - SkyPatcher Edition", "modid": 12345},
                 "owl.esp": {"name": "Open World Loot", "modid": 49681}}
        rows = [
            {"class": "PATCH_AVAILABLE", "state": "TRUE", "plugin": "UnlimitedBookshelves.esp", "target_plugins": [],
             "patch_plugins": ["UnlimitedBookshelvesPatch.esp"], "patch_files": [], "urls": [u_164, u_19160],
             "text": (
                 "[SSEEdit](https://www.nexusmods.com/skyrimspecialedition/mods/164/) patcher script available here: "
                 "[Unlimited Bookshelves Patch Generator](https://www.nexusmods.com/skyrimspecialedition/mods/19160/)"
             )},
            {"class": "PATCH_AVAILABLE", "state": "TRUE", "plugin": "UnlimitedBookshelves.esp", "target_plugins": [],
             "patch_plugins": ["Gen.esp"], "patch_files": [], "urls": [u_19160],
             "text": "Run the zEdit patcher or Synthesis generator script for compatibility."},
            {"class": "PATCH_AVAILABLE", "state": "TRUE", "plugin": "OWL.esp", "target_plugins": [],
             "patch_plugins": ["Open World Loot - C.O.I.N.esp"], "patch_files": [], "urls": [u_real],
             "text": (
                 "A third party patch is available here: [lilebonymace's patches and xEdit scripts]"
                 "(https://www.nexusmods.com/skyrimspecialedition/mods/36042/) (**Open World Loot - C.O.I.N.esp**)"
             )},
        ]
        cands = cpp._candidates(rows, by_pl, {}, set())
        self.assertEqual([c["status"] for c in cands], ["PATCHER_ADVISORY", "PATCHER_ADVISORY", "NEEDS_FILE"])
        plan = oc.owner_click_plan(compat_candidates=cands[:2])
        self.assertEqual(plan["url_only"], [])
        self.assertNotIn("還找不到確定的檔案", oc.render_owner_download_html(plan))

    def test_resolve_files_uses_raise_on_api_error_and_rest_v1_fallback(self):
        c_cow = self._cand(66666, "COW_RS_Patch.esp", trigger="College Of Winterhold - Quest Expansion.esp",
                           masterlist_text="You seem to be using **RS Children Overhaul**, patch on page.")
        c_dib = self._cand(94863, "The Heart of Dibella QE - RS Children Patch.esp",
                           trigger="The Heart Of Dibella - Quest Expansion.esp",
                           masterlist_text="You seem to be using **RS Children Overhaul**, patch on page.")
        rep = {"candidates": [c_cow, c_dib], "counts": {}}
        seen_raise = []
        def fake_contents(modid, fid, *, raise_on_api_error=False):
            seen_raise.append(raise_on_api_error)
            if modid == 66666 and raise_on_api_error:
                raise modops.ModopsError("rate limited")
            return ["COW_RS_Patch.esp"] if fid == 349127 else ["The Heart of Dibella QE - RS Children Patch.esp"]
        files_map = {
            66666: [{"fileId": 349127, "name": "Patch for RS Children Overhaul", "category": "OPTIONAL", "date": 1}],
            94863: [{"fileId": 406162, "name": "The Heart of Dibella QE - RS Children patch", "category": "OPTIONAL", "date": 1}],
        }
        with mock.patch.object(add, "nexus_file_contents", side_effect=fake_contents):
            cpp.resolve_files(rep, files=files_map.get)
        self.assertTrue(seen_raise and all(seen_raise))
        self.assertEqual((c_cow["status"], c_cow["file_check"]), ("NEEDS_FILE", "API_UNAVAILABLE"))
        self.assertEqual((c_dib["status"], c_dib["file_check"], c_dib["file_id"]), ("PENDING_OWNER_CLICK", "MATCH", 406162))
        # REST v1 fallback when GraphQL is rate-limited.
        class _Sec:
            def __enter__(self): return self
            def __exit__(self, *a): return False
        rest_payload = {"files": [{"file_id": 349127, "name": "Patch for RS Children Overhaul", "version": "1.0",
                                   "category_name": "OPTIONAL", "uploaded_timestamp": 10, "size_in_bytes": 426092}]}
        with mock.patch("modops_sources._batch_mod_files", side_effect=modops.ModopsError("rate limited")), \
             mock.patch.object(nx, "read_credential", return_value=_Sec()), \
             mock.patch.object(nx, "_get", return_value=rest_payload):
            rows = cpp._file_rows(66666)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["fileId"], rows[0]["category"], rows[0]["sizeInBytes"]), (349127, "OPTIONAL", 426092))

    def test_hub_checked_none_needed_and_go_stage_order_and_property(self):
        hub_txt = (
            "It is recommended that you check the following compatibility patch compilation for this mod: "
            "[RS Children Patch Compendium](https://www.nexusmods.com/skyrimspecialedition/mods/13409/)"
        )
        hub = self._cand(13409, None, trigger="RSkyrimChildren.esm", status="MASTERLIST_URL_ONLY", masterlist_text=hub_txt)
        rep = {"candidates": [hub], "counts": {}}
        hfiles = [{"fileId": 128379, "name": "RSC FOMOD Beta", "category": "MAIN", "version": "1.0", "sizeInBytes": 1000}]
        cpp.resolve_hub_files(rep, ["RSkyrimChildren.esm"], {"rskyrimchildren.esm": {"name": "RS Children Overhaul"}},
                              files=lambda _m: hfiles, contents=lambda _m, _f: ["RSC UninstalledMod Patch.esp", "fomod/ModuleConfig.xml"], now=100.0)
        self.assertEqual((rep["candidates"][0]["status"], rep["candidates"][0]["file_check"]), ("HUB_CHECKED_NONE_NEEDED", "HUB_NONE_NEEDED"))
        html = oc.render_owner_download_html(oc.owner_click_plan(compat_candidates=rep["candidates"]))
        self.assertNotIn("還找不到確定的檔案", html)
        # go_stage purges stale transient cache and runs resolve_files BEFORE plan_review.
        events = []
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / "prof").mkdir()
            (t / "dl").mkdir()
            (t / "cat.json").write_text(json.dumps({"entries": []}), encoding="utf-8")
            c_item = self._cand(66666, "COW_RS_Patch.esp", trigger="College Of Winterhold - Quest Expansion.esp")
            cache_file = t / "prof" / cpp.FILE_CACHE
            cache_file.write_text(json.dumps({cpp._cache_key(c_item): {"check": "API_UNAVAILABLE", "at": 999.0}}), encoding="utf-8")
            ctx = types.SimpleNamespace(profile_dir=t / "prof", downloads=t / "dl", download_cache=None, mo2=t,
                                        catalogue=t / "cat.json", rules={}, lang="zh")
            def fake_resolve(r):
                events.append("resolve")
                for it in r["candidates"]:
                    it.update(cpp._file_fields(66666, {"fileId": 349127, "name": "Patch for RS Children Overhaul"}, "MATCH"))
            with mock.patch.object(cpp, "plan_review", side_effect=lambda *a, **k: events.append("plan_review")), \
                 mock.patch("modops_sources._dl_index", return_value={"by_id": {}}):
                cpp.go_stage(ctx, [{"name": "Owner"}], report_fn=lambda _c: {"candidates": [c_item], "counts": {}},
                             resolve=fake_resolve, screen=lambda *a, **k: [], clock=lambda: 1000.0)
            self.assertEqual(events, ["resolve", "plan_review"])
            saved = json.loads(cache_file.read_text(encoding="utf-8"))
            self.assertEqual(saved[cpp._cache_key(c_item)]["check"], "MATCH")
            self.assertNotIn("還找不到確定的檔案", (t / "dl" / oc.OWNER_CLICK_PAGE).read_text(encoding="utf-8"))
        # Property: clean resolved/advisory/checked mixes NEVER emit 還找不到確定的檔案.
        rng = random.Random(62)
        for _ in range(50):
            batch = []
            for idx in range(rng.randint(1, 8)):
                mid = 10000 + idx
                st = rng.choice(("PENDING_OWNER_CLICK", "PATCHER_ADVISORY", "HUB_CHECKED_NONE_NEEDED",
                                 "COVERED_BY_CATALOGUE", "TARGET_NOT_SELECTED", "REFUSED_BY_GATE"))
                kw = {"status": st}
                if st == "PENDING_OWNER_CLICK":
                    kw.update(file_id=mid * 10, file_name=f"P{mid}.7z", file_check="MATCH")
                batch.append(self._cand(mid, f"P{mid}.esp" if st != "HUB_CHECKED_NONE_NEEDED" else None, **kw))
            plan = oc.owner_click_plan(compat_candidates=batch)
            self.assertEqual(plan["url_only"], [])
            self.assertNotIn("還找不到確定的檔案", oc.render_owner_download_html(plan))

    def test_go_textures_defers_stale_dyndolod_and_pgpatcher_purples(self):
        import modops_textures as tex
        rep = {
            "status": "COMPLETE",
            "rows": [
                {"severity": "PURPLE", "mod": "PGPatcher Output"},
                {"severity": "PURPLE", "mod": "DynDOLOD Output - E115"},
                {"severity": "PURPLE", "mod": "DynDOLOD Output - E115"},
            ],
        }
        gate = tex.purple_gate(rep)
        self.assertEqual((gate["status"], gate["purple_outside_allowlist"], gate["pgpatcher_purple"], gate["dyndolod_purple"]), ("FAIL", 3, 1, 2))
        go = types.SimpleNamespace(ctx=types.SimpleNamespace(), entries=[{"name": "PGPatcher Output", "enabled": True}], touched=[], retexture=False)
        full_rep = {**rep, "purple_gate": "FAIL", "purple_outside_allowlist": 3, "purple_pgpatcher": 1, "purple_dyndolod": 2}
        with mock.patch.object(modops, "go_deleted_records_gate"), \
             mock.patch.object(modops, "run_texture_qa", return_value=full_rep), \
             mock.patch.object(modops, "repair_textures", return_value=[]), \
             mock.patch.object(modops, "_auto_quarantine_purple", side_effect=lambda _c, _e, r, _t: r), \
             mock.patch.object(modops, "find_pgpatcher", return_value=Path("PGPatcher.exe")):
            modops.go_textures(go)
            self.assertTrue(go.retexture)
            mixed = {**full_rep, "purple_outside_allowlist": 4}
            with mock.patch.object(modops, "run_texture_qa", return_value=mixed):
                with self.assertRaises(modops.ModopsError):
                    modops.go_textures(go)

    def test_can_quarantine_ignores_regenerable_modops_overlays_and_fast_agy_translate(self):
        import struct
        import modops_autodebug as ad, modops_models as models, modops_model_translate as mt
        def _esp(masters=()):
            body = b"HEDR" + struct.pack("<H", 12) + struct.pack("<fII", 1.71, 0, 0x800)
            for m in masters:
                raw = m.encode("cp1252") + b"\0"
                body += b"MAST" + struct.pack("<H", len(raw)) + raw + b"DATA" + struct.pack("<H", 8) + bytes(8)
            return b"TES4" + struct.pack("<IIIII", len(body), 0, 0, 0, 0) + body
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            mo2, prof, game = t / "mo2", t / "mo2" / "profiles" / "P", t / "game"
            (game / "Data").mkdir(parents=True)
            prof.mkdir(parents=True)
            for mod, pl, ms in (
                ("BrokenDll", "BrokenDll.esp", ()),
                ("ModOps - Conflict Patch", "ModOps - Conflict Patch.esp", ("BrokenDll.esp",)),
                ("ModOps - Face Forward", "ModOps - Face Forward.esp", ("BrokenDll.esp",)),
                ("ModOps - CHT Fill", "ModOps - CHT Fill - brokendll.esp", ("BrokenDll.esp",)),
                ("ModOps - CHT Lstring Repair", "BrokenCopy.esp", ("BrokenDll.esp",)),
            ):
                d = mo2 / "mods" / mod
                d.mkdir(parents=True)
                (d / pl).write_bytes(_esp(ms))
            (prof / "modlist.txt").write_text(
                "+ModOps - CHT Lstring Repair\n+ModOps - CHT Fill\n+ModOps - Face Forward\n+ModOps - Conflict Patch\n+BrokenDll\n",
                encoding="utf-8",
            )
            (prof / "plugins.txt").write_text(
                "*BrokenDll.esp\n*ModOps - Conflict Patch.esp\n*ModOps - Face Forward.esp\n*ModOps - CHT Fill - brokendll.esp\n*BrokenCopy.esp\n",
                encoding="utf-8",
            )
            ctx = types.SimpleNamespace(mo2=mo2, profile_dir=prof, game=game, catalogue=None)
            rows = [{"name": "BrokenDll", "plugins": ["BrokenDll.esp"], "enabled": True}]
            self.assertEqual((True, "EVIDENCE_SINGLE_MOD"), ad.can_quarantine(ctx, "BrokenDll", rows))
            # A real user dependent plugin must still block quarantine.
            (mo2 / "mods" / "UserDep").mkdir(parents=True)
            (mo2 / "mods" / "UserDep" / "UserDep.esp").write_bytes(_esp(("BrokenDll.esp",)))
            (prof / "modlist.txt").write_text("+UserDep\n" + (prof / "modlist.txt").read_text(encoding="utf-8"), encoding="utf-8")
            (prof / "plugins.txt").write_text((prof / "plugins.txt").read_text(encoding="utf-8") + "*UserDep.esp\n", encoding="utf-8")
            self.assertEqual((False, "MASTER_OF_ACTIVE_PLUGIN"), ad.can_quarantine(ctx, "BrokenDll", rows))
        # Fast agy translate order: prefers gemini-4-neon-medium when available, falls back cleanly when absent.
        agy_order = [e["model"] for e in models.DEFAULT_ORDERS["translate"] if isinstance(e, dict) and e.get("backend") == "agy"]
        self.assertEqual("gemini-4-neon-medium", agy_order[0])
        listing_fast = {
            "backends": [{"name": "agy", "status": "AVAILABLE", "reason": "OK", "models": ["gemini-4-carbon-high", "gemini-4-neon-medium"]}],
            "jobs": models._job_order({}),
        }
        self.assertEqual(("agy", "gemini-4-neon-medium", None), next(mt._choices(listing_fast)))
        listing_only_carbon = {
            "backends": [{"name": "agy", "status": "AVAILABLE", "reason": "OK", "models": ["gemini-4-carbon-high"]}],
            "jobs": models._job_order({}),
        }
        self.assertEqual(("agy", "gemini-4-carbon-high", None), next(mt._choices(listing_only_carbon)))

    def test_translate_throughput_and_add_replace_cli_flag(self):
        import modops_model_translate as mt, modops_models as models
        self.assertEqual((mt.PARALLEL, mt.DEFAULT_BATCH_SIZE, mt.BATCH_TIMEOUT), (10, 40, 180))
        self.assertGreaterEqual(models.MAX_TIMEOUT, 180)
        self.assertGreaterEqual(mt.DEFAULT_BATCH_LIMIT, 1000)
        self.assertGreaterEqual(mt.SAVE_EVERY, 5)
        seen = {}
        with mock.patch("modops_add.run_add", side_effect=lambda a: (seen.update(replace=a.replace, text=a.text), 0)[1]), \
             mock.patch.object(modops, "_skip_hostlock", return_value=True):
            rc = modops.main(["add", "--replace", "Some Quest Mod"])
        self.assertEqual((0, True, ["Some Quest Mod"]), (rc, seen.get("replace"), seen.get("text")))
        # translate --model-run --no-refill skips go_cht_fill while still using fast _left_scan path.
        with tempfile.TemporaryDirectory() as td:
            prof = Path(td) / "MO2" / "profiles" / "P"
            prof.mkdir(parents=True)
            captured = {}
            def fake_go_mt(ctx, *, refill=None, **kw):
                captured["refill_out"] = refill() if refill else None
                return {"status": "COMPLETE", "remaining_strings": 0, "calls": 1}
            with mock.patch.object(mt, "go_model_translation", side_effect=fake_go_mt), \
                 mock.patch.object(modops, "go_cht_fill", side_effect=AssertionError("no-refill must not call go_cht_fill")), \
                 mock.patch.object(modops, "_skip_hostlock", return_value=True):
                rc2 = modops.main(["translate", "--model-run", "--no-refill", "--profile", "P", "--mo2", str(Path(td) / "MO2"), "--game-root", td])
            self.assertEqual((0, {"status": "SKIPPED_NO_REFILL"}), (rc2, captured.get("refill_out")))
            # Transient single batch timeout after a successful batch must NOT abort the run; 3 consecutive timeouts do.
            scan = types.SimpleNamespace(gaps=[{"text": f"Synthetic lantern {i} glows softly.", "class": "EN", "mod": "M", "surface": "plugin_text",
                                                "record": "MISC", "subrecord": "FULL", "plugin": "M.esp", "parsed": 0} for i in range(6)],
                                         parsed=[{"record": {"localized": False}}], winners={}, harvested={})
            lst = {"backends": [{"name": "agy", "status": "AVAILABLE", "reason": "OK", "models": ["gemini-4-neon-medium"]}],
                   "jobs": {"translate": [{"backend": "agy", "model": "gemini-4-neon-medium"}]}}
            idx = [0]
            def flaky_runner(j, p, **kw):
                idx[0] += 1
                txt = json.loads(p)["items"][0]["text"]
                if idx[0] == 2 or idx[0] >= 4: return {"ok": False, "status": "ERROR", "error": "TIMEOUT_TREE_TERMINATED"}
                num = txt.split()[2]
                return {"ok": True, "status": "OK", "answer": {txt: f"合成燈籠 {num} 柔和發光。"}}
            ctx_t = types.SimpleNamespace(profile_dir=prof, game=Path(td), catalogue=Path(td) / "cat.json")
            with mock.patch.object(mt, "DEFAULT_BATCH_SIZE", 1):
                res = mt.translate_profile(ctx_t, scan=scan, listing=lst, runner=flaky_runner, max_batches=10,
                                           official_loader=lambda *a: {"entries": {}, "ambiguous": {}, "sources": []}, report=lambda *_: None)
            self.assertEqual(("PAUSED", "TIMEOUT", 2, 6), (res["status"], res["breaker"], res["accepted_batches"], res["attempted_batches"]))
        # grow_plan must honor measured budget when errors is empty (precedence bug fix).
        base = {"schema": "modops.modlist-catalog.v1", "entries": [], "scale": {"size": 1000, "size_unit": 500, "size_base": 1000, "size_max": 5000}}
        add_doc = {"entries": [{
            "name": "M1", "kind": "nexus", "modid": 123456, "fileid": 789, "category": "Core", "tier": 1000,
            "version": "1.0", "file_name": "M1", "file_version": "1.0", "archive": "m1.7z",
            "plugins": ["M1.esp"], "requires": [], "light": None, "cht": None, "runtime_evidence": "test", "why": "test",
        }]}
        m_bud = {"full": 1, "light": 0, "measured": 1, "assumed": 0, "unreadable": 0, "safe_esl_candidates": 0, "projected_full": 1, "projected_light": 0}
        with mock.patch.object(modops, "plugin_budget", side_effect=AssertionError("must use measured budget")):
            grown = modops.grow_plan(base, add_doc, measured=m_bud)[0]
        self.assertEqual(["M1"], [e["name"] for e in grown["entries"]])

    def test_z2p_r1_self_heal_autodebug_translate_and_click_guards(self):
        import modops_autodebug as ad, modops_model_translate as mt, modops_models as models
        # F-11 / CE-LIVE-6: _backend_status tolerates backend rows without 'reason'.
        self.assertEqual(("AVAILABLE", ""), models._backend_status({"backends": [{"name": "agy", "status": "AVAILABLE"}]}, "agy", "gemini-4-neon-medium"))
        # Z2P-CRIT-02B/2C: Baked Goods stem + dialog_text absorbed DLL + SkyLine.log busy DLL.
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            mo2, prof, ini = t / "mo2", t / "mo2" / "profiles" / "P", t / "ini"
            prof.mkdir(parents=True)
            (ini / "SKSE").mkdir(parents=True)
            for mod, dll in (("Baked Goods - Skyrim Engine Fixes 1.9.4", "BakedGoods.dll"),
                             ("Lingering Subtitle - Engine Fix", "LingeringSubtitleEngineFix.dll")):
                d = mo2 / "mods" / mod / "SKSE" / "Plugins"
                d.mkdir(parents=True)
                (d / dll).write_bytes(b"MZ")
            (prof / "modlist.txt").write_text("+Baked Goods - Skyrim Engine Fixes 1.9.4\n+Lingering Subtitle - Engine Fix\n", encoding="utf-8")
            (prof / "plugins.txt").write_text("", encoding="utf-8")
            ctx = types.SimpleNamespace(mo2=mo2, profile_dir=prof, ini=ini)
            # Absorbed standalone DLL in dialog_text takes priority over the bundle title.
            t1 = {"stack_hits": [], "after": 0}
            self.assertEqual(
                "Lingering Subtitle - Engine Fix",
                ad.select_evidence_culprit(ctx, t1, dialog_dlls=["Baked Goods"],
                                           dialog_text="LingeringSubtitleEngineFix.dll is already part of Baked Goods, please disable it."),
            )
            # Space-separated title still matches BakedGoods.dll via normalized stem.
            t2 = {"stack_hits": [], "after": 0}
            self.assertEqual("Baked Goods - Skyrim Engine Fixes 1.9.4", ad.select_evidence_culprit(ctx, t2, dialog_dlls=["Baked Goods"]))
            # SkyLine.log main thread busy fallback.
            (ini / "SKSE" / "SkyLine.log").write_text("[warn] main thread busy in: BakedGoods.dll\n", encoding="utf-8")
            t3 = {"stack_hits": [], "after": 0}
            self.assertEqual("Baked Goods - Skyrim Engine Fixes 1.9.4", ad.select_evidence_culprit(ctx, t3))
            # Z2P-CRIT-02A: go_first_start raises ModopsError when CRASH has no switched_off culprit.
            go = types.SimpleNamespace(
                ctx=types.SimpleNamespace(profile_dir=prof, mo2=mo2, _go_report={"mode": "VERIFY"}, _go_launch_budget=None),
                relaunches=0, rebuild=False,
            )
            with mock.patch.object(modops, "list_key", return_value="k1"), \
                 mock.patch.object(modops.modops_rules, "pending", return_value={"dyndolod": True}), \
                 mock.patch.object(modops.modops_worldqa, "world_qa", return_value={"status": "UNVERIFIED", "reason": "KDATALOADED_STALL"}), \
                 mock.patch.object(modops, "name_crash"), \
                 mock.patch.object(modops, "go_again", return_value=False):
                with self.assertRaises(modops.ModopsError):
                    modops.go_first_start(go)
        # Z2P-HIGH-07: English number word "twice" <-> "2", shader term ignored in non-shader prose, non-BOOK >3000 splits.
        item = {"en": "Poisons last twice as long and gain 50% power.", "where": "PERK.DESC M.esp", "mod": "QuestMod", "terms": [("Diffuse", "漫反射")]}
        self.assertIsNone(mt.check_answer(item, "毒藥持續時間變為 2 倍，威力提升 50%。"))
        # #121 #2: _num_words_cover must NOT let dropped tags/placeholders or dropped source digits slip past check_answer.
        self.assertIsNotNone(mt.check_answer(item, "毒藥持續時間變為 2 倍，威力提升。"))
        tagged = {"en": "<font color='#fff'>Poisons last twice as long and gain 50% power.</font>", "where": "PERK.DESC M.esp", "mod": "QuestMod"}
        self.assertIsNotNone(mt.check_answer(tagged, "毒藥持續時間變為 2 倍，威力提升 50%。"))
        self.assertIsNone(mt.check_answer(tagged, "<font color='#fff'>毒藥持續時間變為 2 倍，威力提升 50%。</font>"))
        # #121 #4: find_archive uses allow_cloud_leaf=True and skips a bad leaf in Downloads without aborting the loop.
        import modops_bootstrap as bs
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            dl, good = t / "dl", t / "dl" / "tool-good.zip"
            dl.mkdir()
            (dl / "tool-bad.zip").write_bytes(b"bad")
            good.write_bytes(b"good-data")
            h = bs.hash_file(good)
            b_inst = object.__new__(bs.Bootstrap)
            b_inst.cache = t / "cache"
            b_inst.settings = {"downloads_dir": str(t / "dl_cache")}
            b_inst.ops = types.SimpleNamespace(downloads=lambda: dl)
            b_inst.pins = {"artifacts": {"tool": {"url": "https://github.com/a/b", "sha256": h, "filename": "tool.zip", "filename_prefixes": ["tool"]}}}
            cloud_calls = []
            def fake_reg(p, *, allow_cloud_leaf=False):
                cloud_calls.append((p.name, allow_cloud_leaf))
                if p.name == "tool-bad.zip": raise bs.BootstrapError("symlink")
                return p.is_file()
            with mock.patch.object(bs, "_regular", side_effect=fake_reg):
                self.assertEqual(good, b_inst.find_archive("tool"))
            self.assertTrue(any(n == "tool-good.zip" and allow for n, allow in cloud_calls))
        long_q = ("Paragraph one text here. " * 80) + "\n\n" + ("Paragraph two text here. " * 80)
        splits = list(mt._iter_book_splits([{"en": long_q, "where": "QUST.CNAM Q.esp", "mod": "Q", "class": "EN"}], live=True))
        self.assertEqual(1, len(splits))
        # Z2P-HIGH-05: write_page_with_state prunes higher-tier zombie click cards on downsize.
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            dl, prof, cat = t / "dl", t / "prof", t / "cat.json"
            dl.mkdir()
            prof.mkdir()
            cat.write_text(json.dumps({"entries": [
                {"name": "Base", "modid": 10, "fileid": 100, "tier": 1000, "enabled": True},
                {"name": "HighTier", "modid": 20, "fileid": 200, "tier": 4000, "enabled": True},
            ]}), encoding="utf-8")
            oc.save_optional(dl, "repicks", [
                {"name": "Base", "modid": 10, "fileid": 101, "file_name": "Base 4K"},
                {"name": "HighTier", "modid": 20, "fileid": 201, "file_name": "High 4K"},
            ])
            ctx_sz = types.SimpleNamespace(downloads=dl, download_cache=None, mo2=t, profile_dir=prof, catalogue=cat, lang="zh", size=1000)
            html = oc.write_page_with_state(ctx_sz, []).read_text(encoding="utf-8")
            self.assertIn("mods/10?", html)
            self.assertNotIn("mods/20?", html)
        # #138 live fixes: CrashLoggerSSE v1.29 [ 1][P] frame without 0x address + CommunityShaders.log Incompatible DLL.
        import modops_worldqa as wq
        cl_text = "CALL STACK ([P]robable / [S]tack scan):\n[ 0][P] SkyrimSE.exe+041E9E8\n[ 1][P] ItemBasedTempering.dll+005D7DE\n"
        parsed = wq.parse_crash_log(cl_text)
        self.assertIn("ItemBasedTempering.dll", parsed["stack_modules"])
        self.assertEqual("P", parsed["stack_sources"]["ItemBasedTempering.dll"])
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            mo2, prof, ini = t / "mo2", t / "mo2" / "profiles" / "P", t / "ini"
            prof.mkdir(parents=True)
            (ini / "SKSE").mkdir(parents=True)
            for mod, dll in (("Item Based Tempering", "ItemBasedTempering.dll"), ("Dynamic Terrain Deformation skse", "NMN_DeformableTerrain.dll")):
                d = mo2 / "mods" / mod / "SKSE" / "Plugins"
                d.mkdir(parents=True)
                (d / dll).write_bytes(b"MZ")
            (prof / "modlist.txt").write_text("+Item Based Tempering\n+Dynamic Terrain Deformation skse\n", encoding="utf-8")
            (prof / "plugins.txt").write_text("", encoding="utf-8")
            ctx_c = types.SimpleNamespace(mo2=mo2, profile_dir=prof, ini=ini)
            (ini / "SKSE" / "crash-2026-12-27-02-09-23.log").write_text(cl_text, encoding="utf-8")
            (ini / "SKSE" / "CommunityShaders.log").write_text("[E] Incompatible DLL Data/SKSE/Plugins/NMN_DeformableTerrain.dll detected\n", encoding="utf-8")
            # R3-S-HIGH-01: dual-fault (fatal CrashLoggerSSE v1.29 + non-fatal CS Incompatible DLL) attributes fatal crash culprit.
            self.assertEqual("Item Based Tempering", ad.select_evidence_culprit(ctx_c, {"stack_hits": [], "after": 0}))
            (ini / "SKSE" / "crash-2026-12-27-02-09-23.log").unlink()
            self.assertEqual("Dynamic Terrain Deformation skse", ad.select_evidence_culprit(ctx_c, {"stack_hits": [], "after": 0}))
        # R2-S-HIGH-02: workers=1 survives 1st timeout; workers=10 survives 3 timeouts when 7 siblings succeed.
        with tempfile.TemporaryDirectory() as td:
            prof = Path(td) / "MO2" / "profiles" / "P"
            prof.mkdir(parents=True)
            lst = {"backends": [{"name": "agy", "status": "AVAILABLE", "reason": "OK", "models": ["gemini-4-neon-medium"]}],
                   "jobs": {"translate": [{"backend": "agy", "model": "gemini-4-neon-medium"}]}}
            ctx_t = types.SimpleNamespace(profile_dir=prof, game=Path(td), catalogue=Path(td) / "cat.json")
            gaps = [{"text": f"Arcane crystal {i} hums quietly.", "class": "EN", "mod": "M", "surface": "plugin_text",
                     "record": "MISC", "subrecord": "FULL", "plugin": "M.esp", "parsed": 0} for i in range(4)]
            sc = types.SimpleNamespace(gaps=gaps, parsed=[{"record": {"localized": False}}], winners={}, harvested={})
            n = [0]
            def run_w1(j, p, **kw):
                n[0] += 1
                txt = json.loads(p)["items"][0]["text"]
                if n[0] == 1: return {"ok": False, "status": "ERROR", "error": "TIMEOUT_TREE_TERMINATED"}
                return {"ok": True, "status": "OK", "answer": {txt: f"奧術水晶 {txt.split()[2]} 輕聲嗡鳴。"}}
            with mock.patch.object(mt, "DEFAULT_BATCH_SIZE", 1):
                r1 = mt.translate_profile(ctx_t, scan=sc, listing=lst, runner=run_w1, workers=1, max_batches=10,
                                          official_loader=lambda *a: {"entries": {}, "ambiguous": {}, "sources": []}, report=lambda *_: None)
            self.assertEqual((None, 3), (r1["breaker"], r1["accepted_batches"]))
        # R3-CRIT-01: 1,2,3,4,5 list numbers, Icon2Font leet digit, 2nd->二日, live book editorial brackets, BOOK. advisory glossary.
        self.assertIsNone(mt.check_answer({"en": "1,2,3,4,5. There are five chicks. Letter says that 6 chicks?", "where": "INFO.NAM1 G.esm"},
                                          "1、2、3、4、5。這裡有五隻小雞。信上卻說有6隻小雞？"))
        self.assertIsNone(mt.check_answer({"en": "Icon2Font Ratio", "where": "txt.value s.txt"}, "圖示與字型比例"))
        self.assertIsNone(mt.check_answer({"en": "2nd of Frostfall", "where": "BOOK.DESC B.esp"}, "霜降月二日"))
        self.assertTrue(mt._book_live_atoms_match("Read [illegible] by Prince Ebel] [pagebreak] <font size='18'>text</font>",
                                                  "閱讀［無法辨識］由艾貝爾王子［原文如此］ [pagebreak] <font size='18'>內文</font>"))
        self.assertFalse(mt._book_live_atoms_match("Read [pagebreak] text", "閱讀內文"))
        # R3-CRIT-02: rollback_fresh_autogen keeps unrelated fresh autogen when probable_mod names a distinct culprit.
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            mo2, prof = t / "mo2", t / "mo2" / "profiles" / "P"
            prof.mkdir(parents=True)
            (mo2 / "mods" / "DynDOLOD Output").mkdir(parents=True)
            (prof / "modlist.txt").write_text("+DynDOLOD Output\n+Item Based Tempering\n", encoding="utf-8")
            (prof / "plugins.txt").write_text("", encoding="utf-8")
            st_p = prof / "modops-lod-auto.json"
            st_p.write_text('{"status": "CURRENT"}', encoding="utf-8")
            fresh_rb = [{"mod": "DynDOLOD Output", "kind": "lod", "state_path": str(st_p), "fingerprint": "f1"}]
            ctx_rb = types.SimpleNamespace(mo2=mo2, profile_dir=prof, _autogen_fresh=fresh_rb)
            w_rb = {"status": "CRASH", "reason": "NEW_CRASH_LOG", "probable_mod": "Item Based Tempering"}
            self.assertEqual([], modops.rollback_fresh_autogen(ctx_rb, {"save_check": {}}, w_rb))
        # R3-HIGH-01: dispatch_auto_repairs quarantines CS Incompatible DLL from CommunityShaders.log.
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            mo2, prof, ini = t / "mo2", t / "mo2" / "profiles" / "P", t / "ini"
            prof.mkdir(parents=True)
            (ini / "SKSE").mkdir(parents=True)
            d = mo2 / "mods" / "Dynamic Terrain Deformation skse" / "SKSE" / "Plugins"
            d.mkdir(parents=True)
            (d / "NMN_DeformableTerrain.dll").write_bytes(b"MZ")
            (prof / "modlist.txt").write_text("+Dynamic Terrain Deformation skse\n", encoding="utf-8")
            (prof / "plugins.txt").write_text("", encoding="utf-8")
            (ini / "SKSE" / "CommunityShaders.log").write_text("[E] Incompatible DLL Data/SKSE/Plugins/NMN_DeformableTerrain.dll detected\n", encoding="utf-8")
            cat_p = t / "cat.json"
            cat_doc = {"schema": "modops.modlist-catalog.v1", "entries": [{"name": "Dynamic Terrain Deformation skse", "enabled": True}]}
            cat_p.write_text(json.dumps(cat_doc), encoding="utf-8")
            ctx_cs = types.SimpleNamespace(mo2=mo2, profile_dir=prof, ini=ini, catalogue=cat_p, game=t / "game")
            cs_res = {"log_gates": {"e4": {"community_shaders": {"status": "FAIL", "reason": "CS_INIT_OR_COMPILE_ERROR"}}}}
            rep_cs = wq.dispatch_auto_repairs(ctx_cs, cs_res, apply=False)
            self.assertTrue(any(a["culprit"] == "Dynamic Terrain Deformation skse" and a["action"] == "skse_dll_quarantine" for a in rep_cs["actions"]))


class PeriodicUltraLeanTests(unittest.TestCase):
    def _mk_ctx(self, td):
        t = Path(td)
        mo2, prof, bak, dl, cache, tools_d = t / "mo2", t / "mo2/profiles/P", t / "bak", t / "mo2/downloads", t / "dlcache", t / "tools"
        for d in (prof, bak, dl, cache, tools_d, mo2 / "mods", mo2 / "modops", t / "ini/Saves", t / "game/Data"):
            d.mkdir(parents=True, exist_ok=True)
        cat = t / "cat.json"
        cat.write_text(json.dumps({"entries": []}), encoding="utf-8")
        return types.SimpleNamespace(
            mo2=mo2, profile_dir=prof, profile="P", backup=bak, downloads=dl, download_cache=cache,
            tools=tools_d, ini=t / "ini", game=t / "game", catalogue=cat, dry=False, local_settings={}, rules={},
        )

    def test_snapshot_cap_active_recovery_save_cap_qa_replace_tmp_and_cli(self):
        import datetime as dt, os, time
        import modops_lean as lean
        self.assertEqual((3, 5, 3), (lean.KEEP_SNAPSHOTS, lean.KEEP_SAVE_BACKUPS, lean.KEEP_QA_RUNS))
        with tempfile.TemporaryDirectory() as td:
            ctx = self._mk_ctx(td)
            now = time.time()
            # 1) 10 whole snapshots since last-good + 1 older snapshot referenced by active recovery journal.
            (ctx.mo2 / "modops" / lean.LAST_GOOD).write_text(json.dumps({"at": now - 5000}), encoding="utf-8")
            snaps = []
            for i in range(10):
                s = ctx.backup / f"snapshot-2026120{i // 2}T0000{i:02d}Z-aaaa{i:02d}"
                s.mkdir(parents=True)
                mf = s / "manifest.json"
                mf.write_text(json.dumps({"records": [{"root": "profile"}]}), encoding="utf-8")
                ts = now - 4000 + i * 100
                os.utime(s, (ts, ts))
                os.utime(mf, (ts, ts))
                snaps.append(s)
            # Protect snaps[2] via an active recovery journal; non-active retention stays capped at KEEP_SNAPSHOTS (3).
            (ctx.mo2 / "modops" / "modops-restore-journal.json").write_text(json.dumps({"snapshot": str(snaps[2])}), encoding="utf-8")
            # 2) Save-backup retention <= KEEP_SAVE_BACKUPS (5) across 10 weekly/recent saves.
            saves = []
            for i in range(10):
                dstr = (dt.date.today() - dt.timedelta(days=i * 3)).strftime("%Y%m%d")
                sv = ctx.backup / f"saves-{dstr}T0000{i:02d}Z-bbbb{i:02d}"
                sv.mkdir(parents=True)
                (sv / "manifest.json").write_text(json.dumps({"files": ["Save1.ess"]}), encoding="utf-8")
                saves.append(sv)
            # 3) QA-run retention <= KEEP_QA_RUNS (3) across modops-worldqa, modops-qa, and backup/qa-runs.
            qa_roots = [ctx.profile_dir / "modops-worldqa", ctx.profile_dir / "modops-qa", ctx.backup / "qa-runs"]
            for qr in qa_roots:
                for i in range(6):
                    rd = qr / f"20261201-0000{i:02d}"
                    rd.mkdir(parents=True)
                    (rd / "modops-world.json").write_text(json.dumps({"status": "FAIL"}), encoding="utf-8")
            # 4) modops-replace-snapshots: active unsettled kept (even >24h), settled pruned, orphaned >24h pruned.
            rep_root = ctx.profile_dir / "modops-replace-snapshots"
            active_rep, settled_rep = rep_root / "active111111", rep_root / "settled22222"
            for d in (active_rep, settled_rep):
                d.mkdir(parents=True)
                (d / "modlist.txt.bak").write_text("+A\n", encoding="utf-8")
                os.utime(d, (now - 3 * 86400, now - 3 * 86400))
            (ctx.profile_dir / "modops-add.json").write_text(json.dumps({"pending": [{"names": ["X"], "snapshot_dir": str(active_rep)}]}), encoding="utf-8")
            # 5) Stale .tmp / .part (>24h) + __pycache__ pruned; fresh (<24h) kept.
            stale_files = [ctx.profile_dir / "old.tmp", ctx.mo2 / "modops" / "old.dbw-tmp", ctx.backup / "old.part",
                           ctx.downloads / "old.part", ctx.download_cache / "old.tmp"]
            fresh_tmp = ctx.profile_dir / "fresh.tmp"
            for f in stale_files:
                f.write_bytes(b"stale")
                os.utime(f, (now - 2 * 86400, now - 2 * 86400))
            fresh_tmp.write_bytes(b"fresh")
            pycs = [ctx.mo2 / "modops" / "__pycache__", ctx.tools / "helper" / "__pycache__"]
            for pyc in pycs:
                pyc.mkdir(parents=True)
                (pyc / "x.pyc").write_bytes(b"pyc")
            rep = lean.run(ctx, now=now, runner_dir=None, temp_dir=Path(td) / "tmp", entries=[])
            kept_snaps = sorted(p.name for p in ctx.backup.glob("snapshot-*"))
            self.assertEqual(sorted([snaps[0].name, snaps[2].name, snaps[8].name, snaps[9].name]), kept_snaps)
            # Removing the active recovery journal shrinks remaining snapshots strictly to <= KEEP_SNAPSHOTS (3).
            (ctx.mo2 / "modops" / "modops-restore-journal.json").unlink()
            lean.run(ctx, now=now, runner_dir=None, temp_dir=Path(td) / "tmp", entries=[])
            self.assertLessEqual(len(list(ctx.backup.glob("snapshot-*"))), lean.KEEP_SNAPSHOTS)
            self.assertLessEqual(len(list(ctx.backup.glob("saves-*"))), lean.KEEP_SAVE_BACKUPS)
            for qr in qa_roots:
                self.assertEqual(lean.KEEP_QA_RUNS, len(list(qr.iterdir())))
            self.assertTrue(active_rep.is_dir())
            self.assertFalse(settled_rep.exists())
            self.assertTrue(all(not f.exists() for f in stale_files))
            self.assertTrue(fresh_tmp.is_file())
            self.assertTrue(all(not p.exists() for p in pycs))
            self.assertGreater(rep["removed_files"], 0)
            # 6) Orphaned >24h replace-snapshot without modops-add.json is pruned; fresh (<24h) unstated is kept.
            (ctx.profile_dir / "modops-add.json").unlink()
            old_orph, fresh_orph = rep_root / "oldorph33333", rep_root / "neworph44444"
            for d in (old_orph, fresh_orph):
                d.mkdir(parents=True)
                (d / "x.txt").write_text("x", encoding="utf-8")
            os.utime(old_orph, (now - 2 * 86400, now - 2 * 86400))
            lean.run(ctx, now=now, runner_dir=None, temp_dir=Path(td) / "tmp", entries=[])
            self.assertFalse(old_orph.exists())
            self.assertTrue(fresh_orph.is_dir())
            # 7) Spent archive in download_cache is pruned while an uninstalled enabled mod's archive is preserved.
            spent_arc, need_arc = ctx.download_cache / "SpentMod-1.0.7z", ctx.download_cache / "NeedMod-1.0.7z"
            for arc, raw in ((spent_arc, b"spent-archive-bytes"), (need_arc, b"needed-archive-bytes")):
                arc.write_bytes(raw)
                os.utime(arc, (now - 120, now - 120))
            s_sha, n_sha = modops.sha256(spent_arc), modops.sha256(need_arc)
            (ctx.mo2 / "mods" / "SpentMod").mkdir(parents=True)
            (ctx.mo2 / "mods" / "SpentMod" / "SpentMod.esp").write_bytes(b"TES4")
            (ctx.mo2 / "mods" / "SpentMod" / ".modops-install.json").write_text(
                json.dumps({"name": "SpentMod", "sha256": s_sha, "fileid": 1001, "archive": spent_arc.name,
                            "rule_inputs": modops.install_rule_inputs({}, {"name": "SpentMod", "kind": "nexus"})}),
                encoding="utf-8",
            )
            prows = [
                {"name": "SpentMod", "kind": "nexus", "modid": 101, "fileid": 1001, "sha256": s_sha,
                 "size_bytes": spent_arc.stat().st_size, "archive": spent_arc.name},
                {"name": "NeedMod", "kind": "nexus", "modid": 102, "fileid": 1002, "sha256": n_sha,
                 "size_bytes": need_arc.stat().st_size, "archive": need_arc.name},
            ]
            modops.record_provenance(modops.prov_path(ctx), "installed", *prows)
            arc_entries = [
                {"name": "SpentMod", "kind": "nexus", "modid": 101, "fileid": 1001, "sha256": s_sha, "enabled": True},
                {"name": "NeedMod", "kind": "nexus", "modid": 102, "fileid": 1002, "sha256": n_sha, "enabled": True},
            ]
            ctx.catalogue.write_text(json.dumps({"entries": arc_entries}), encoding="utf-8")
            lean.run(ctx, now=now, runner_dir=None, temp_dir=Path(td) / "tmp", entries=arc_entries)
            self.assertFalse(spent_arc.exists())
            self.assertTrue(need_arc.is_file())
            # 8) CLI modops.py lean --dry-run and _skip_hostlock contract.
            self.assertTrue(modops._skip_hostlock(["modops.py", "lean", "--dry-run"]))
            self.assertFalse(modops._skip_hostlock(["modops.py", "lean", "--profile", "P"]))
            with mock.patch.object(lean, "run", return_value={"schema": lean.SCHEMA, "dry_run": True, "removed_files": 0}) as m_run:
                rc = modops.main(["lean", "--dry-run", "--profile", "P", "--mo2", str(ctx.mo2), "--game-root", str(ctx.game)])
            self.assertEqual((0, True), (rc, m_run.call_args.kwargs["dry"]))

    def test_single_launch_folds_stale_c1_and_forced_new_game(self):
        import os
        with tempfile.TemporaryDirectory() as td:
            ctx = self._mk_ctx(td)
            ctx.catalogue.write_text(json.dumps({
                "entries": [], "new_game": {"enabled": True, "ap_cycle": True},
            }), encoding="utf-8")
            (ctx.profile_dir / "modops-c1.json").write_text(json.dumps({
                "schema": "modops.c1.v1", "status": "UNVERIFIED", "reason": "C1_STALE: CommunityShaders.dll changed",
                "winner": {"name": "ultra", "preset": {"name": "ultra", "cs": {"Upscaling": {"frameGenerationMode": 0}}}},
            }), encoding="utf-8")
            (ctx.profile_dir / "modops-newgame-e3.json").write_text(json.dumps({
                "status": "PASS", "input_fingerprint": "same-fp",
            }), encoding="utf-8")
            budget = types.SimpleNamespace(launch_attempts=1, game_pids={4242}, wer_clones=[])
            ctx._go_launch_budget = budget
            ctx._go_report = {"mode": "VERIFY", "startup": {"status": "PASS"}, "ime": {}, "prune": {}}
            seen_kwargs = []
            vistas = [{"key": k, "status": "PASS", "frame_time": {"median_fps": 95.0, "p1_low_fps": 72.0}}
                      for k in ("whiterun", "riften", "windhelm")]
            def fake_world_qa(_c, **kw):
                seen_kwargs.append(kw)
                return {
                    "status": "PASS", "reason": "WORLD_PASS", "startup": {"status": "PASS"}, "ime": {"status": "IME_CLOSED"},
                    "profile_restored": True, "game_closed": True, "aborted": False, "evidence": {"data_loaded": True},
                    "c1": {"fg": False, "vistas": vistas},
                    "new_game_e3": {"status": "PASS", "reason": "NEW_GAME_SINGLE_LAUNCH_PASS", "single_launch": True, "pid": 4242, "relaunches": 0},
                }
            go = types.SimpleNamespace(
                ctx=ctx, args=types.SimpleNamespace(save_check=False, _smoke=False, launch_timeout=180),
                entries=[], relaunches=0, rebuild=False,
            )
            with mock.patch.dict(os.environ, {"MODOPS_FORCE_E3": "1"}), \
                 mock.patch.object(modops.modops_rules, "decide", return_value=("new-fp", "forced")), \
                 mock.patch.object(modops, "_prepare_in_session_new_game", return_value={"spec": {"enabled": True}}) as m_prep, \
                 mock.patch.object(modops.modops_worldqa, "advisor_wanted", return_value=False), \
                 mock.patch.object(modops.modops_worldqa, "world_qa", side_effect=fake_world_qa), \
                 mock.patch.object(modops.modops_stability, "tune", return_value={"frame_generation": True, "trp": True}), \
                 mock.patch.object(modops.modops_stability, "graphics_card", return_value="RTX 5090"), \
                 mock.patch.object(modops.modops_stability, "_render_dll_hashes", return_value={"CommunityShaders": "h1", "TheosRenderPipeline": "h2"}), \
                 mock.patch.object(modops, "go_readback", return_value={"status": "PASS", "differences": []}), \
                 mock.patch.object(modops, "note_first_start"), \
                 mock.patch.object(modops, "prune"), \
                 mock.patch.object(modops, "check_cht_fill_receipt"), \
                 mock.patch.object(modops.autogen, "clear_pending_lod"), \
                 mock.patch.object(modops, "go_c1", side_effect=AssertionError("must not launch standalone go_c1")), \
                 mock.patch.object(modops, "go_ap_cycle", side_effect=AssertionError("must not launch standalone go_ap_cycle")):
                self.assertIsNone(modops.go_game(go))
                self.assertIsNone(modops.go_quality(go))
                self.assertIsNone(modops.go_new_game(go))
            self.assertEqual(1, len(seen_kwargs))
            self.assertTrue(seen_kwargs[0].get("unified") and seen_kwargs[0].get("c1") and seen_kwargs[0].get("new_game"))
            self.assertEqual(1, m_prep.call_count)
            saved_c1 = json.loads((ctx.profile_dir / "modops-c1.json").read_text(encoding="utf-8"))
            self.assertEqual(("PASS", "C1_PASS_FG_OFF", True, {"CommunityShaders": "h1", "TheosRenderPipeline": "h2"}),
                             (saved_c1["status"], saved_c1["reason"], saved_c1["in_session"], saved_c1["render_dlls"]))
            self.assertEqual("", modops._c1_due(ctx))
            saved_ng = json.loads((ctx.profile_dir / "modops-newgame-e3.json").read_text(encoding="utf-8"))
            self.assertEqual(("PASS", "new-fp"), (saved_ng["status"], saved_ng["input_fingerprint"]))


if __name__ == "__main__":
    unittest.main()
