from fixture import pm, pn, po, put, rjson, rtxt, wjson, md, ae, af, at
import datetime as dt, json, os, random, struct, tempfile, time, types, unittest
from pathlib import Path
from unittest import mock
import fixture  # noqa: F401  a quiet PC
import modops, modops_add as add, modops_autodebug as ad, modops_bootstrap as bs, modops_compat_patches as cpp
import modops_model_translate as mt, modops_models as models, modops_nexus_api as nx, modops_owner_click as oc, modops_vfs_engine as vfs, modops_worldqa as wq

_NS = types.SimpleNamespace
_TD = tempfile.TemporaryDirectory
_D = lambda ks, *vs: dict(zip(ks.split(), vs))
_e = lambda name, modid, **kw: _D("name kind modid fileid archive", name, "nexus", modid, modid * 10, name + ".7z") | kw


def _mk_prof(t, mods=(), modlist="", plugins=""):
    mo2, prof, ini = t / "mo2", t / "mo2/profiles/P", t / "ini"
    md(prof)
    md(ini / "SKSE")
    for mod, rel, data in mods: put(mo2 / "mods" / mod / rel, data)
    put(prof / "modlist.txt", modlist)
    put(prof / "plugins.txt", plugins)
    return mo2, prof, ini


class ClickFilterTests(unittest.TestCase):
    def test_disabled_entries_never_reach_page(self):
        req = [_e("Active Mod", 11), _e("Alternate Start", 272, enabled=False), _e("Smoother Skies", 58250, profile_disabled=True), _e("NoFile Off", 99, fileid=None, enabled=False)]
        opt = [_e("Active 4K", 12), _e("Mead PBR", 145140, enabled=False)]
        with _TD() as tmp:
            page = Path(tmp) / oc.OWNER_CLICK_PAGE
            plan = oc.write_owner_page(page, required=req, optional_4k=opt)
            html = rtxt(page)
        names = [r["mod_name"] for g in plan["groups"].values() for r in g] + [r["name"] for r in plan["url_only"]]
        ae((["Active 4K", "Active Mod"], 1), (sorted(names), plan["overall"]["total"]))
        at("mods/11?" in html and "mods/12?" in html and all(f"mods/{m}?" not in html for m in (272, 58250, 99, 145140)))

    def test_disabled_compat_filtered_and_none_inputs(self):
        c = lambda mid, **kw: _D("status nexus_modid file_id file_name file_check patch_plugins",
                                 "PENDING_OWNER_CLICK", mid, mid * 10, f"P{mid}.7z", "MATCH", [f"P{mid}.esp"]) | kw
        compat = [c(700), c(701, enabled=False), c(702, profile_disabled=True), c(703, enabled=False, status="MASTERLIST_URL_ONLY")]
        af(oc.compat_download_ok(compat[1]) or oc.compat_download_ok(compat[2]))
        with _TD() as tmp:
            page = Path(tmp) / oc.OWNER_CLICK_PAGE
            plan = oc.write_owner_page(page, required=[_e("Active Mod", 11)], optional_4k=None, compat_candidates=compat)
            html = rtxt(page)
        names = [r["mod_name"] for g in plan["groups"].values() for r in g] + [r["name"] for r in plan["url_only"]]
        ae((["Active Mod", "P700.esp"], 0), (sorted(names), oc.owner_click_plan(required=None, optional_4k=None, compat_candidates=None, cache_roots=[])["overall"]["total"]))
        at("mods/700?" in html and all(f"mods/{m}?" not in html for m in (701, 702, 703)))

    def test_state_round_trip_drops_disabled_compat(self):
        compat = [{"status": "PENDING_OWNER_CLICK", "nexus_modid": m, **kw} for m, kw in ((800, {}), (801, {"enabled": False}), (802, {"profile_disabled": True}))]
        with _TD() as tmp:
            oc.save_state(tmp, compat_candidates=[None, "x", 3, *compat])
            a1 = [c["nexus_modid"] for c in oc.load_state(tmp)["compat_candidates"]]
            oc.save_state(tmp, optional_4k=[])
            ae(([800], [800]), (a1, [c["nexus_modid"] for c in oc.load_state(tmp)["compat_candidates"]]))


class ZeroNotFoundCompatTests(unittest.TestCase):
    def _cand(self, modid, plugin, trigger="Trig.esp", **kw):
        return _D("id trigger_plugin target_plugins patch_plugins patch_files state nexus_modid modid_source nexus_url file_hint "
                  "file_id file_name file_check url_text catalogue_entries status patch_for master_owners masterlist_text",
                  f"c{modid}", trigger, [], [plugin] if plugin else [], [], "TRUE", modid, "masterlist",
                  cpp.NEXUS_MOD_URL.format(modid), plugin, None, None, None, [], [], "NEEDS_FILE", [], {trigger: "Owner"}, "") | kw

    def test_transient_misses_never_cached_and_purged_on_load(self):
        t1, t2 = "College Of Winterhold - Quest Expansion.esp", "The Heart Of Dibella - Quest Expansion.esp"
        c1, c2, c3 = self._cand(66666, "COW_RS_Patch.esp", trigger=t1), self._cand(94863, "The Heart of Dibella QE - RS Children Patch.esp", trigger=t2), self._cand(77777, "RealMissing.esp")
        c1["file_check"], c2["file_check"], c3["file_check"] = "API_UNAVAILABLE", "NAME_ONLY", "NO_MATCH"
        cache = {}
        cpp._cache_store({"candidates": [c1, c2, c3]}, cache, 1000.0, {c1["id"], c2["id"], c3["id"]})
        poisoned = {cpp._cache_key(c1): {"check": "API_UNAVAILABLE", "at": 999.0},
                    cpp._cache_key(c2): {"check": "NAME_ONLY", "at": 999.0, "file_id": 406162},
                    cpp._cache_key(c3): {"check": "NO_MATCH", "at": 999.0}}
        fresh = [self._cand(66666, "COW_RS_Patch.esp", trigger=t1), self._cand(94863, "The Heart of Dibella QE - RS Children Patch.esp", trigger=t2), self._cand(77777, "RealMissing.esp")]
        cpp._cache_apply({"candidates": fresh}, poisoned, 1000.0)
        at(cpp._cache_key(c1) not in cache and cpp._cache_key(c2) not in cache and cpp._cache_key(c3) in cache
           and not (fresh[0].get("cached_miss") or fresh[1].get("cached_miss")) and fresh[2].get("cached_miss"))

    def test_patcher_scripts_and_skypatcher_advisories_never_needs_file(self):
        u = lambda mid: {"url": f"https://www.nexusmods.com/skyrimspecialedition/mods/{mid}/", "nexus_mod_id": mid, "nexus_game": "skyrimspecialedition"}
        by_pl = {"unlimitedbookshelves.esp": {"name": "Unlimited Bookshelves - SkyPatcher Edition", "modid": 12345}, "owl.esp": {"name": "Open World Loot", "modid": 49681}}
        mk_r = lambda pl, pp, us, txt: _D("class state plugin target_plugins patch_plugins patch_files urls text", "PATCH_AVAILABLE", "TRUE", pl, [], [pp], [], us, txt)
        rows = [
            mk_r("UnlimitedBookshelves.esp", "UnlimitedBookshelvesPatch.esp", [u(164), u(19160)],
                 "[SSEEdit](https://www.nexusmods.com/skyrimspecialedition/mods/164/) patcher script available here: [Unlimited Bookshelves Patch Generator](https://www.nexusmods.com/skyrimspecialedition/mods/19160/)"),
            mk_r("UnlimitedBookshelves.esp", "Gen.esp", [u(19160)], "Run the zEdit patcher or Synthesis generator script for compatibility."),
            mk_r("OWL.esp", "Open World Loot - C.O.I.N.esp", [u(36042)],
                 "A third party patch is available here: [lilebonymace's patches and xEdit scripts](https://www.nexusmods.com/skyrimspecialedition/mods/36042/) (**Open World Loot - C.O.I.N.esp**)"),
        ]
        cands = cpp._candidates(rows, by_pl, {}, set())
        plan = oc.owner_click_plan(compat_candidates=cands[:2])
        ae((["PATCHER_ADVISORY", "PATCHER_ADVISORY", "NEEDS_FILE"], []), ([c["status"] for c in cands], plan["url_only"]))
        af("還找不到確定的檔案" in oc.render_owner_download_html(plan))

    def test_resolve_files_uses_raise_on_api_error_and_rest_v1_fallback(self):
        mt_t = "You seem to be using **RS Children Overhaul**, patch on page."
        c_cow = self._cand(66666, "COW_RS_Patch.esp", trigger="College Of Winterhold - Quest Expansion.esp", masterlist_text=mt_t)
        c_dib = self._cand(94863, "The Heart of Dibella QE - RS Children Patch.esp", trigger="The Heart Of Dibella - Quest Expansion.esp", masterlist_text=mt_t)
        seen_r = []
        def fc(mid, fid, *, raise_on_api_error=False):
            seen_r.append(raise_on_api_error)
            if mid == 66666 and raise_on_api_error: raise modops.ModopsError("rate limited")
            return ["COW_RS_Patch.esp"] if fid == 349127 else ["The Heart of Dibella QE - RS Children Patch.esp"]
        fmap = {66666: [{"fileId": 349127, "name": "Patch for RS Children Overhaul", "category": "OPTIONAL", "date": 1}],
                94863: [{"fileId": 406162, "name": "The Heart of Dibella QE - RS Children patch", "category": "OPTIONAL", "date": 1}]}
        with po(add, "nexus_file_contents", se=fc): cpp.resolve_files({"candidates": [c_cow, c_dib], "counts": {}}, files=fmap.get)
        class _Sec:
            def __enter__(self): return self
            def __exit__(self, *a): return False
        rp = {"files": [_D("file_id name version category_name uploaded_timestamp size_in_bytes", 349127, "Patch for RS Children Overhaul", "1.0", "OPTIONAL", 10, 426092)]}
        with pm("modops_sources._batch_mod_files", se=modops.ModopsError("rate limited")), po(nx, "read_credential", _Sec()), po(nx, "_get", rp):
            rows = cpp._file_rows(66666)
        at(seen_r and all(seen_r))
        ae((("NEEDS_FILE", "API_UNAVAILABLE"), ("PENDING_OWNER_CLICK", "MATCH", 406162), 1, (349127, "OPTIONAL", 426092)), (
            (c_cow["status"], c_cow["file_check"]), (c_dib["status"], c_dib["file_check"], c_dib["file_id"]),
            len(rows), (rows[0]["fileId"], rows[0]["category"], rows[0]["sizeInBytes"])))

    def test_hub_checked_none_needed_and_go_stage_order_and_property(self):
        hub = self._cand(13409, None, trigger="RSkyrimChildren.esm", status="MASTERLIST_URL_ONLY",
                         masterlist_text="It is recommended that you check the following compatibility patch compilation for this mod: [RS Children Patch Compendium](https://www.nexusmods.com/skyrimspecialedition/mods/13409/)")
        rep = {"candidates": [hub], "counts": {}}
        cpp.resolve_hub_files(rep, ["RSkyrimChildren.esm"], {"rskyrimchildren.esm": {"name": "RS Children Overhaul"}},
                              files=lambda _m: [{"fileId": 128379, "name": "RSC FOMOD Beta", "category": "MAIN", "version": "1.0", "sizeInBytes": 1000}],
                              contents=lambda _m, _f: ["RSC UninstalledMod Patch.esp", "fomod/ModuleConfig.xml"], now=100.0)
        ae(("HUB_CHECKED_NONE_NEEDED", "HUB_NONE_NEEDED"), (rep["candidates"][0]["status"], rep["candidates"][0]["file_check"]))
        af("還找不到確定的檔案" in oc.render_owner_download_html(oc.owner_click_plan(compat_candidates=rep["candidates"])))
        events = []
        with _TD() as tmp:
            t = Path(tmp)
            md(t / "prof")
            md(t / "dl")
            wjson(t / "cat.json", {"entries": []})
            ci = self._cand(66666, "COW_RS_Patch.esp", trigger="College Of Winterhold - Quest Expansion.esp")
            cf = wjson(t / "prof" / cpp.FILE_CACHE, {cpp._cache_key(ci): {"check": "API_UNAVAILABLE", "at": 999.0}})
            ctx = _NS(profile_dir=t / "prof", downloads=t / "dl", download_cache=None, mo2=t, catalogue=t / "cat.json", rules={}, lang="zh")
            def fres(r):
                events.append("resolve")
                for it in r["candidates"]: it.update(cpp._file_fields(66666, {"fileId": 349127, "name": "Patch for RS Children Overhaul"}, "MATCH"))
            with po(cpp, "plan_review", se=lambda *a, **k: events.append("plan_review")), pm("modops_sources._dl_index", {"by_id": {}}):
                cpp.go_stage(ctx, [{"name": "Owner"}], report_fn=lambda _c: {"candidates": [ci], "counts": {}}, resolve=fres, screen=lambda *a, **k: [], clock=lambda: 1000.0)
            ae((["resolve", "plan_review"], "MATCH"), (events, rjson(cf)[cpp._cache_key(ci)]["check"]))
            af("還找不到確定的檔案" in rtxt(t / "dl" / oc.OWNER_CLICK_PAGE))
        rng = random.Random(62)
        sts = ("PENDING_OWNER_CLICK", "PATCHER_ADVISORY", "HUB_CHECKED_NONE_NEEDED", "COVERED_BY_CATALOGUE", "TARGET_NOT_SELECTED", "REFUSED_BY_GATE")
        for _ in range(50):
            batch = [self._cand(10000 + i, f"P{10000 + i}.esp" if st != "HUB_CHECKED_NONE_NEEDED" else None, status=st,
                                **({"file_id": (10000 + i) * 10, "file_name": f"P{10000 + i}.7z", "file_check": "MATCH"} if st == "PENDING_OWNER_CLICK" else {}))
                     for i in range(rng.randint(1, 8)) for st in (rng.choice(sts),)]
            plan = oc.owner_click_plan(compat_candidates=batch)
            at(plan["url_only"] == [] and "還找不到確定的檔案" not in oc.render_owner_download_html(plan))

    def test_go_textures_defers_stale_dyndolod_and_pgpatcher_purples(self):
        rep = {"status": "COMPLETE", "rows": [{"severity": "PURPLE", "mod": m} for m in ("PGPatcher Output", "DynDOLOD Output - E115", "DynDOLOD Output - E115")]}
        g = vfs.purple_gate(rep)
        ae(("FAIL", 3, 1, 2), (g["status"], g["purple_outside_allowlist"], g["pgpatcher_purple"], g["dyndolod_purple"]))
        go = _NS(ctx=_NS(), entries=[{"name": "PGPatcher Output", "enabled": True}], touched=[], retexture=False)
        fr = {**rep, "purple_gate": "FAIL", "purple_outside_allowlist": 3, "purple_pgpatcher": 1, "purple_dyndolod": 2}
        with po(modops, "go_deleted_records_gate"), po(modops, "run_texture_qa", fr), po(modops, "repair_textures", []), \
             po(modops, "_auto_quarantine_purple", se=lambda _c, _e, r, _t: r), po(modops, "find_pgpatcher", Path("PGPatcher.exe")):
            modops.go_textures(go)
            at(go.retexture)
            with po(modops, "run_texture_qa", {**fr, "purple_outside_allowlist": 4}), self.assertRaises(modops.ModopsError): modops.go_textures(go)

    def test_can_quarantine_ignores_regenerable_modops_overlays_and_fast_agy_translate(self):
        def _esp(ms=()):
            body = b"HEDR" + struct.pack("<HfII", 12, 1.71, 0, 0x800)
            for m in ms:
                raw = m.encode("cp1252") + b"\0"
                body += b"MAST" + struct.pack("<H", len(raw)) + raw + b"DATA" + struct.pack("<H", 8) + bytes(8)
            return b"TES4" + struct.pack("<IIIII", len(body), 0, 0, 0, 0) + body
        with _TD() as tmp:
            t = Path(tmp)
            md(t / "game/Data")
            mods = (("BrokenDll", "BrokenDll.esp", ()), ("ModOps - Conflict Patch", "ModOps - Conflict Patch.esp", ("BrokenDll.esp",)),
                    ("ModOps - Face Forward", "ModOps - Face Forward.esp", ("BrokenDll.esp",)),
                    ("ModOps - CHT Fill", "ModOps - CHT Fill - brokendll.esp", ("BrokenDll.esp",)),
                    ("ModOps - CHT Lstring Repair", "BrokenCopy.esp", ("BrokenDll.esp",)))
            mo2, prof, _ = _mk_prof(t, [(m, p, _esp(ms)) for m, p, ms in mods],
                                    "".join(f"+{m[0]}\n" for m in reversed(mods)), "".join(f"*{m[1]}\n" for m in mods))
            ctx = _NS(mo2=mo2, profile_dir=prof, game=t / "game", catalogue=None)
            rows = [{"name": "BrokenDll", "plugins": ["BrokenDll.esp"], "enabled": True}]
            r1 = ad.can_quarantine(ctx, "BrokenDll", rows)
            put(mo2 / "mods/UserDep/UserDep.esp", _esp(("BrokenDll.esp",)))
            put(prof / "modlist.txt", "+UserDep\n" + rtxt(prof / "modlist.txt"))
            put(prof / "plugins.txt", rtxt(prof / "plugins.txt") + "*UserDep.esp\n")
            r2 = ad.can_quarantine(ctx, "BrokenDll", rows)
        agy_o = [e["model"] for e in models.DEFAULT_ORDERS["translate"] if isinstance(e, dict) and e.get("backend") == "agy"]
        mk_l = lambda ms: {"backends": [{"name": "agy", "status": "AVAILABLE", "reason": "OK", "models": ms}], "jobs": models._job_order({})}
        ae(((True, "EVIDENCE_SINGLE_MOD"), (False, "MASTER_OF_ACTIVE_PLUGIN"), "gemini-4-neon-medium",
            ("agy", "gemini-4-neon-medium", None), ("agy", "gemini-4-carbon-high", None)), (
            r1, r2, agy_o[0], next(mt._choices(mk_l(["gemini-4-carbon-high", "gemini-4-neon-medium"]))),
            next(mt._choices(mk_l(["gemini-4-carbon-high"])))))

    def test_translate_throughput_and_add_replace_cli_flag(self):
        at((mt.PARALLEL, mt.DEFAULT_BATCH_SIZE, mt.BATCH_TIMEOUT) == (10, 40, 180) and models.MAX_TIMEOUT >= 180 and mt.DEFAULT_BATCH_LIMIT >= 1000 and mt.SAVE_EVERY >= 5)
        seen = {}
        with pm("modops_add.run_add", se=lambda a: (seen.update(replace=a.replace, text=a.text), 0)[1]), po(modops, "_skip_hostlock", True):
            rc = modops.main(["add", "--replace", "Some Quest Mod"])
        with _TD() as td:
            prof = Path(td) / "MO2/profiles/P"
            md(prof)
            cap = {}
            with po(mt, "go_model_translation", se=lambda c, *, refill=None, **k: (cap.update(r=refill() if refill else None), {"status": "COMPLETE", "remaining_strings": 0, "calls": 1})[1]), \
                 po(modops, "go_cht_fill", se=AssertionError("no-refill must not call go_cht_fill")), po(modops, "_skip_hostlock", True):
                rc2 = modops.main(["translate", "--model-run", "--no-refill", "--profile", "P", "--mo2", str(Path(td) / "MO2"), "--game-root", td])
            scan = _NS(gaps=[_D("text class mod surface record subrecord plugin parsed", f"Synthetic lantern {i} glows softly.", "EN", "M", "plugin_text", "MISC", "FULL", "M.esp", 0) for i in range(6)],
                       parsed=[{"record": {"localized": False}}], winners={}, harvested={})
            lst = {"backends": [{"name": "agy", "status": "AVAILABLE", "reason": "OK", "models": ["gemini-4-neon-medium"]}],
                   "jobs": {"translate": [{"backend": "agy", "model": "gemini-4-neon-medium"}]}}
            idx = [0]
            def flaky(j, p, **kw):
                idx[0] += 1
                txt = json.loads(p)["items"][0]["text"]
                return {"ok": False, "status": "ERROR", "error": "TIMEOUT_TREE_TERMINATED"} if idx[0] == 2 or idx[0] >= 4 else {"ok": True, "status": "OK", "answer": {txt: f"合成燈籠 {txt.split()[2]} 柔和發光。"}}
            with pn(mt, "DEFAULT_BATCH_SIZE", 1):
                res = mt.translate_profile(_NS(profile_dir=prof, game=Path(td), catalogue=Path(td) / "cat.json"), scan=scan, listing=lst, runner=flaky, max_batches=10,
                                           official_loader=lambda *a: {"entries": {}, "ambiguous": {}, "sources": []}, report=lambda *_: None)
        base = {"schema": "modops.modlist-catalog.v1", "entries": [], "scale": _D("size size_unit size_base size_max", 1000, 500, 1000, 5000)}
        add_d = {"entries": [_D("name kind modid fileid category tier version file_name file_version archive plugins requires light cht runtime_evidence why",
                                "M1", "nexus", 123456, 789, "Core", 1000, "1.0", "M1", "1.0", "m1.7z", ["M1.esp"], [], None, None, "test", "test")]}
        mb = _D("full light measured assumed unreadable safe_esl_candidates projected_full projected_light", 1, 0, 1, 0, 0, 0, 1, 0)
        with po(modops, "plugin_budget", se=AssertionError("must use measured budget")): grown = modops.grow_plan(base, add_d, measured=mb)[0]
        ae(((0, True, ["Some Quest Mod"]), (0, {"status": "SKIPPED_NO_REFILL"}), ("PAUSED", "TIMEOUT", 2, 6), ["M1"]),
           ((rc, seen.get("replace"), seen.get("text")), (rc2, cap.get("r")), (res["status"], res["breaker"], res["accepted_batches"], res["attempted_batches"]), [e["name"] for e in grown["entries"]]))

    def test_z2p_r1_self_heal_autodebug_translate_and_click_guards(self):
        ae(("AVAILABLE", ""), models._backend_status({"backends": [{"name": "agy", "status": "AVAILABLE"}]}, "agy", "gemini-4-neon-medium"))
        with _TD() as td:
            mo2, prof, ini = _mk_prof(Path(td), (
                ("Baked Goods - Skyrim Engine Fixes 1.9.4", "SKSE/Plugins/BakedGoods.dll", b"MZ"),
                ("Lingering Subtitle - Engine Fix", "SKSE/Plugins/LingeringSubtitleEngineFix.dll", b"MZ")),
                "+Baked Goods - Skyrim Engine Fixes 1.9.4\n+Lingering Subtitle - Engine Fix\n")
            ctx = _NS(mo2=mo2, profile_dir=prof, ini=ini)
            c1 = ad.select_evidence_culprit(ctx, {"stack_hits": [], "after": 0}, dialog_dlls=["Baked Goods"],
                                            dialog_text="LingeringSubtitleEngineFix.dll is already part of Baked Goods, please disable it.")
            c2 = ad.select_evidence_culprit(ctx, {"stack_hits": [], "after": 0}, dialog_dlls=["Baked Goods"])
            put(ini / "SKSE/SkyLine.log", "[warn] main thread busy in: BakedGoods.dll\n")
            c3 = ad.select_evidence_culprit(ctx, {"stack_hits": [], "after": 0})
            go = _NS(ctx=_NS(profile_dir=prof, mo2=mo2, _go_report={"mode": "VERIFY"}, _go_launch_budget=None), relaunches=0, rebuild=False)
            with po(modops, "list_key", "k1"), po(modops.modops_rules, "pending", {"dyndolod": True}), \
                 po(modops.modops_worldqa, "world_qa", {"status": "UNVERIFIED", "reason": "KDATALOADED_STALL"}), \
                 po(modops, "name_crash"), po(modops, "go_again", False), self.assertRaises(modops.ModopsError):
                modops.go_first_start(go)
        ae(("Lingering Subtitle - Engine Fix", "Baked Goods - Skyrim Engine Fixes 1.9.4", "Baked Goods - Skyrim Engine Fixes 1.9.4"), (c1, c2, c3))
        item = {"en": "Poisons last twice as long and gain 50% power.", "where": "PERK.DESC M.esp", "mod": "QuestMod", "terms": [("Diffuse", "漫反射")]}
        tagged = {"en": "<font color='#fff'>Poisons last twice as long and gain 50% power.</font>", "where": "PERK.DESC M.esp", "mod": "QuestMod"}
        at(mt.check_answer(item, "毒藥持續時間變為 2 倍，威力提升 50%。") is None and mt.check_answer(item, "毒藥持續時間變為 2 倍，威力提升。") is not None
           and mt.check_answer(tagged, "毒藥持續時間變為 2 倍，威力提升 50%。") is not None
           and mt.check_answer(tagged, "<font color='#fff'>毒藥持續時間變為 2 倍，威力提升 50%。</font>") is None)
        with _TD() as td:
            t = Path(td)
            dl, good = t / "dl", put(t / "dl/tool-good.zip", b"good-data")
            put(dl / "tool-bad.zip", b"bad")
            bi = object.__new__(bs.Bootstrap)
            bi.cache, bi.settings, bi.ops = t / "cache", {"downloads_dir": str(t / "dl_cache")}, _NS(downloads=lambda: dl)
            bi.pins = {"artifacts": {"tool": {"url": "https://github.com/a/b", "sha256": bs.hash_file(good), "filename": "tool.zip", "filename_prefixes": ["tool"]}}}
            cc = []
            def freg(p, *, allow_cloud_leaf=False):
                cc.append((p.name, allow_cloud_leaf))
                if p.name == "tool-bad.zip": raise bs.BootstrapError("symlink")
                return p.is_file()
            with po(bs, "_regular", se=freg): ae(good, bi.find_archive("tool"))
            at(any(n == "tool-good.zip" and a for n, a in cc))
        long_q = ("Paragraph one text here. " * 80) + "\n\n" + ("Paragraph two text here. " * 80)
        ae(1, len(list(mt._iter_book_splits([{"en": long_q, "where": "QUST.CNAM Q.esp", "mod": "Q", "class": "EN"}], live=True))))
        with _TD() as td:
            t = Path(td)
            dl, prof, cat = t / "dl", t / "prof", t / "cat.json"
            md(dl)
            md(prof)
            wjson(cat, {"entries": [{"name": "Base", "modid": 10, "fileid": 100, "tier": 1000, "enabled": True},
                                    {"name": "HighTier", "modid": 20, "fileid": 200, "tier": 4000, "enabled": True}]})
            oc.save_optional(dl, "repicks", [{"name": "Base", "modid": 10, "fileid": 101, "file_name": "Base 4K"},
                                             {"name": "HighTier", "modid": 20, "fileid": 201, "file_name": "High 4K"}])
            html = oc.write_page_with_state(_NS(downloads=dl, download_cache=None, mo2=t, profile_dir=prof, catalogue=cat, lang="zh", size=1000), []).read_text("utf-8")
            at("mods/10?" in html and "mods/20?" not in html)
        cl_t = "CALL STACK ([P]robable / [S]tack scan):\n[ 0][P] SkyrimSE.exe+041E9E8\n[ 1][P] ItemBasedTempering.dll+005D7DE\n"
        parsed = wq.parse_crash_log(cl_t)
        at("ItemBasedTempering.dll" in parsed["stack_modules"] and parsed["stack_sources"]["ItemBasedTempering.dll"] == "P")
        with _TD() as td:
            mo2, prof, ini = _mk_prof(Path(td), (
                ("Item Based Tempering", "SKSE/Plugins/ItemBasedTempering.dll", b"MZ"),
                ("Dynamic Terrain Deformation skse", "SKSE/Plugins/NMN_DeformableTerrain.dll", b"MZ")),
                "+Item Based Tempering\n+Dynamic Terrain Deformation skse\n")
            ctx_c = _NS(mo2=mo2, profile_dir=prof, ini=ini)
            cl_p = put(ini / "SKSE/crash-2026-12-27-02-09-23.log", cl_t)
            put(ini / "SKSE/CommunityShaders.log", "[E] Incompatible DLL Data/SKSE/Plugins/NMN_DeformableTerrain.dll detected\n")
            a1 = ad.select_evidence_culprit(ctx_c, {"stack_hits": [], "after": 0})
            cl_p.unlink()
            a2 = ad.select_evidence_culprit(ctx_c, {"stack_hits": [], "after": 0})
            cat_p = wjson(Path(td) / "cat.json", {"schema": "modops.modlist-catalog.v1", "entries": [{"name": "Dynamic Terrain Deformation skse", "enabled": True}]})
            rep_cs = wq.dispatch_auto_repairs(_NS(mo2=mo2, profile_dir=prof, ini=ini, catalogue=cat_p, game=Path(td) / "game"),
                                              {"log_gates": {"e4": {"community_shaders": {"status": "FAIL", "reason": "CS_INIT_OR_COMPILE_ERROR"}}}}, apply=False)
            ae(("Item Based Tempering", "Dynamic Terrain Deformation skse"), (a1, a2))
            at(any(a["culprit"] == "Dynamic Terrain Deformation skse" and a["action"] == "skse_dll_quarantine" for a in rep_cs["actions"]))
        with _TD() as td:
            prof = Path(td) / "MO2/profiles/P"
            md(prof)
            lst = {"backends": [{"name": "agy", "status": "AVAILABLE", "reason": "OK", "models": ["gemini-4-neon-medium"]}],
                   "jobs": {"translate": [{"backend": "agy", "model": "gemini-4-neon-medium"}]}}
            sc = _NS(gaps=[_D("text class mod surface record subrecord plugin parsed", f"Arcane crystal {i} hums quietly.", "EN", "M", "plugin_text", "MISC", "FULL", "M.esp", 0) for i in range(4)],
                     parsed=[{"record": {"localized": False}}], winners={}, harvested={})
            n = [0]
            def rw1(j, p, **kw):
                n[0] += 1
                txt = json.loads(p)["items"][0]["text"]
                return {"ok": False, "status": "ERROR", "error": "TIMEOUT_TREE_TERMINATED"} if n[0] == 1 else {"ok": True, "status": "OK", "answer": {txt: f"奧術水晶 {txt.split()[2]} 輕聲嗡鳴。"}}
            with pn(mt, "DEFAULT_BATCH_SIZE", 1):
                r1 = mt.translate_profile(_NS(profile_dir=prof, game=Path(td), catalogue=Path(td) / "cat.json"), scan=sc, listing=lst, runner=rw1, workers=1, max_batches=10,
                                          official_loader=lambda *a: {"entries": {}, "ambiguous": {}, "sources": []}, report=lambda *_: None)
            ae((None, 3), (r1["breaker"], r1["accepted_batches"]))
        at(mt.check_answer({"en": "1,2,3,4,5. There are five chicks. Letter says that 6 chicks?", "where": "INFO.NAM1 G.esm"}, "1、2、3、4、5。這裡有五隻小雞。信上卻說有6隻小雞？") is None
           and mt.check_answer({"en": "Icon2Font Ratio", "where": "txt.value s.txt"}, "圖示與字型比例") is None
           and mt.check_answer({"en": "2nd of Frostfall", "where": "BOOK.DESC B.esp"}, "霜降月二日") is None
           and mt._book_live_atoms_match("Read [illegible] by Prince Ebel] [pagebreak] <font size='18'>text</font>", "閱讀［無法辨識］由艾貝爾王子［原文如此］ [pagebreak] <font size='18'>內文</font>")
           and not mt._book_live_atoms_match("Read [pagebreak] text", "閱讀內文"))
        with _TD() as td:
            mo2, prof, _ = _mk_prof(Path(td), modlist="+DynDOLOD Output\n+Item Based Tempering\n")
            md(mo2 / "mods/DynDOLOD Output")
            st_p = put(prof / "modops-lod-auto.json", '{"status": "CURRENT"}')
            ae([], modops.rollback_fresh_autogen(_NS(mo2=mo2, profile_dir=prof, _autogen_fresh=[{"mod": "DynDOLOD Output", "kind": "lod", "state_path": str(st_p), "fingerprint": "f1"}]),
                                                 {"save_check": {}}, {"status": "CRASH", "reason": "NEW_CRASH_LOG", "probable_mod": "Item Based Tempering"}))


class PeriodicUltraLeanTests(unittest.TestCase):
    def _mk_ctx(self, td):
        t = Path(td)
        mo2, prof, bak, dl, cache, td_ = t / "mo2", t / "mo2/profiles/P", t / "bak", t / "mo2/downloads", t / "dlcache", t / "tools"
        for d in (prof, bak, dl, cache, td_, mo2 / "mods", mo2 / "modops", t / "ini/Saves", t / "game/Data"): md(d)
        cat = wjson(t / "cat.json", {"entries": []})
        return _NS(mo2=mo2, profile_dir=prof, profile="P", backup=bak, downloads=dl, download_cache=cache,
                   tools=td_, ini=t / "ini", game=t / "game", catalogue=cat, dry=False, local_settings={}, rules={})

    def test_snapshot_cap_active_recovery_save_cap_qa_replace_tmp_and_cli(self):
        ae((3, 5, 3), (vfs.KEEP_SNAPSHOTS, vfs.KEEP_SAVE_BACKUPS, vfs.KEEP_QA_RUNS))
        with _TD() as td:
            ctx, now = self._mk_ctx(td), time.time()
            wjson(ctx.mo2 / "modops" / vfs.LAST_GOOD, {"at": now - 5000})
            snaps = []
            for i in range(10):
                s = ctx.backup / f"snapshot-2026120{i // 2}T0000{i:02d}Z-aaaa{i:02d}"
                mf = wjson(s / "manifest.json", {"records": [{"root": "profile"}]})
                ts = now - 4000 + i * 100
                for p in (s, mf): os.utime(p, (ts, ts))
                snaps.append(s)
            wjson(ctx.mo2 / "modops/modops-restore-journal.json", {"snapshot": str(snaps[2])})
            for i in range(10):
                dstr = (dt.date.today() - dt.timedelta(days=i * 3)).strftime("%Y%m%d")
                wjson(ctx.backup / f"saves-{dstr}T0000{i:02d}Z-bbbb{i:02d}/manifest.json", {"files": ["Save1.ess"]})
            qrs = [ctx.profile_dir / "modops-worldqa", ctx.profile_dir / "modops-qa", ctx.backup / "qa-runs"]
            for qr in qrs:
                for i in range(6): wjson(qr / f"20261201-0000{i:02d}/modops-world.json", {"status": "FAIL"})
            rr = ctx.profile_dir / "modops-replace-snapshots"
            ar, sr = rr / "active111111", rr / "settled22222"
            for d in (ar, sr):
                put(d / "modlist.txt.bak", "+A\n")
                os.utime(d, (now - 3 * 86400, now - 3 * 86400))
            wjson(ctx.profile_dir / "modops-add.json", {"pending": [{"names": ["X"], "snapshot_dir": str(ar)}]})
            stales = [ctx.profile_dir / "old.tmp", ctx.mo2 / "modops/old.dbw-tmp", ctx.backup / "old.part", ctx.downloads / "old.part", ctx.download_cache / "old.tmp"]
            for f in stales:
                put(f, b"stale")
                os.utime(f, (now - 2 * 86400, now - 2 * 86400))
            ftmp = put(ctx.profile_dir / "fresh.tmp", b"fresh")
            pycs = [ctx.mo2 / "modops/__pycache__", ctx.tools / "helper/__pycache__"]
            for pc in pycs: put(pc / "x.pyc", b"pyc")
            run_l = lambda ents=(): vfs.lean_run(ctx, now=now, runner_dir=None, temp_dir=Path(td) / "tmp", entries=list(ents))
            rep = run_l()
            ae(sorted([snaps[0].name, snaps[2].name, snaps[8].name, snaps[9].name]), sorted(p.name for p in ctx.backup.glob("snapshot-*")))
            (ctx.mo2 / "modops/modops-restore-journal.json").unlink()
            run_l()
            at(len(list(ctx.backup.glob("snapshot-*"))) <= vfs.KEEP_SNAPSHOTS and len(list(ctx.backup.glob("saves-*"))) <= vfs.KEEP_SAVE_BACKUPS
               and all(len(list(q.iterdir())) == vfs.KEEP_QA_RUNS for q in qrs)
               and ar.is_dir() and not sr.exists() and all(not f.exists() for f in stales) and ftmp.is_file() and all(not p.exists() for p in pycs) and rep["removed_files"] > 0)
            (ctx.profile_dir / "modops-add.json").unlink()
            oo, fo = rr / "oldorph33333", rr / "neworph44444"
            for d in (oo, fo): put(d / "x.txt", "x")
            os.utime(oo, (now - 2 * 86400, now - 2 * 86400))
            run_l()
            at(not oo.exists() and fo.is_dir())
            sa, na = ctx.download_cache / "SpentMod-1.0.7z", ctx.download_cache / "NeedMod-1.0.7z"
            for a, b in ((sa, b"spent-archive-bytes"), (na, b"needed-archive-bytes")):
                put(a, b)
                os.utime(a, (now - 120, now - 120))
            ss, ns_ = modops.sha256(sa), modops.sha256(na)
            put(ctx.mo2 / "mods/SpentMod/SpentMod.esp", b"TES4")
            wjson(ctx.mo2 / "mods/SpentMod/.modops-install.json", {"name": "SpentMod", "sha256": ss, "fileid": 1001, "archive": sa.name,
                                                                  "rule_inputs": modops.install_rule_inputs({}, {"name": "SpentMod", "kind": "nexus"})})
            modops.record_provenance(modops.prov_path(ctx), "installed",
                                     _D("name kind modid fileid sha256 size_bytes archive", "SpentMod", "nexus", 101, 1001, ss, sa.stat().st_size, sa.name),
                                     _D("name kind modid fileid sha256 size_bytes archive", "NeedMod", "nexus", 102, 1002, ns_, na.stat().st_size, na.name))
            ae_l = [_D("name kind modid fileid sha256 enabled", "SpentMod", "nexus", 101, 1001, ss, True),
                    _D("name kind modid fileid sha256 enabled", "NeedMod", "nexus", 102, 1002, ns_, True)]
            wjson(ctx.catalogue, {"entries": ae_l})
            run_l(ae_l)
            at(not sa.exists() and na.is_file() and modops._skip_hostlock(["modops.py", "lean", "--dry-run"]) and not modops._skip_hostlock(["modops.py", "lean", "--profile", "P"]))
            with po(vfs, "lean_run", {"schema": vfs.LEAN_SCHEMA, "dry_run": True, "removed_files": 0}) as mr:
                rc = modops.main(["lean", "--dry-run", "--profile", "P", "--mo2", str(ctx.mo2), "--game-root", str(ctx.game)])
            ae((0, True), (rc, mr.call_args.kwargs["dry"]))

    def test_single_launch_folds_stale_c1_and_forced_new_game(self):
        with _TD() as td:
            ctx = self._mk_ctx(td)
            wjson(ctx.catalogue, {"entries": [], "new_game": {"enabled": True, "ap_cycle": True}})
            wjson(ctx.profile_dir / "modops-c1.json", {"schema": "modops.c1.v1", "status": "UNVERIFIED", "reason": "C1_STALE: CommunityShaders.dll changed",
                                                       "winner": {"name": "ultra", "preset": {"name": "ultra", "cs": {"Upscaling": {"frameGenerationMode": 0}}}}})
            wjson(ctx.profile_dir / "modops-newgame-e3.json", {"status": "PASS", "input_fingerprint": "same-fp"})
            ctx._go_launch_budget = _NS(launch_attempts=1, game_pids={4242}, wer_clones=[])
            ctx._go_report = {"mode": "VERIFY", "startup": {"status": "PASS"}, "ime": {}, "prune": {}}
            seen_kw = []
            vistas = [{"key": k, "status": "PASS", "frame_time": {"median_fps": 95.0, "p1_low_fps": 72.0}} for k in ("whiterun", "riften", "windhelm")]
            def fwq(_c, **kw):
                seen_kw.append(kw)
                return {"status": "PASS", "reason": "WORLD_PASS", "startup": {"status": "PASS"}, "ime": {"status": "IME_CLOSED"},
                        "profile_restored": True, "game_closed": True, "aborted": False, "evidence": {"data_loaded": True}, "c1": {"fg": False, "vistas": vistas},
                        "new_game_e3": {"status": "PASS", "reason": "NEW_GAME_SINGLE_LAUNCH_PASS", "single_launch": True, "pid": 4242, "relaunches": 0}}
            go = _NS(ctx=ctx, args=_NS(save_check=False, _smoke=False, launch_timeout=180), entries=[], relaunches=0, rebuild=False)
            with mock.patch.dict(os.environ, {"MODOPS_FORCE_E3": "1"}), po(modops.modops_rules, "decide", ("new-fp", "forced")), \
                 po(modops, "_prepare_in_session_new_game", {"spec": {"enabled": True}}) as m_prep, po(modops.modops_worldqa, "advisor_wanted", False), \
                 po(modops.modops_worldqa, "world_qa", se=fwq), po(modops.modops_stability, "tune", {"frame_generation": True, "trp": True}), \
                 po(modops.modops_stability, "graphics_card", "RTX 5090"), po(modops.modops_stability, "_render_dll_hashes", {"CommunityShaders": "h1", "TheosRenderPipeline": "h2"}), \
                 po(modops, "go_readback", {"status": "PASS", "differences": []}), po(modops, "note_first_start"), po(modops, "prune"), \
                 po(modops, "check_cht_fill_receipt"), po(modops.autogen, "clear_pending_lod"), \
                 po(modops, "go_c1", se=AssertionError("must not launch standalone go_c1")), po(modops, "go_ap_cycle", se=AssertionError("must not launch standalone go_ap_cycle")):
                at(modops.go_game(go) is None and modops.go_quality(go) is None and modops.go_new_game(go) is None)
            sc1, sng = rjson(ctx.profile_dir / "modops-c1.json"), rjson(ctx.profile_dir / "modops-newgame-e3.json")
            at(len(seen_kw) == 1 and seen_kw[0].get("unified") and seen_kw[0].get("c1") and seen_kw[0].get("new_game") and m_prep.call_count == 1)
            ae((("PASS", "C1_PASS_FG_OFF", True, {"CommunityShaders": "h1", "TheosRenderPipeline": "h2"}), "", ("PASS", "new-fp")),
               ((sc1["status"], sc1["reason"], sc1["in_session"], sc1["render_dlls"]), modops._c1_due(ctx), (sng["status"], sng["input_fingerprint"])))
