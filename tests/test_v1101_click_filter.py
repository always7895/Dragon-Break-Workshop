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


if __name__ == "__main__":
    unittest.main()
