"""W19 1H: hub patches, same-page upgrades, renewal and expansion cards on the one owner-click page."""
import json, unittest
from unittest import mock
from fixture import modops
import modops_add as add, modops_compat_patches as cpp, modops_nexus_api, modops_owner_click as oc, modops_size as size, modops_sources as src
import test_e8b_go_compat_hook as e8b
RDO, AIO, COTN = "Relationship Dialogue Overhaul.esp", "AI Overhaul.esp", "COTN - Dawnstar.esp"
P = "AI Overhaul - "
ROW = lambda fid, name, cat="MISCELLANEOUS": {"fileId": fid, "name": name, "version": "1.0", "category": cat, "date": 1, "sizeInBytes": 1420}

def owners(edition="Final"):
    return {RDO.casefold(): {"name": f"Relationship Dialogue Overhaul - RDO {edition}".strip(), "version": edition, "plugins": [RDO]},
            AIO.casefold(): {"name": "AI Overhaul SSE"}, COTN.casefold(): {"name": "COTN Dawnstar"}, "embers xd.esp": {"name": "Embers XD"}, "embers xd.esm": {"name": "Embers XD"}}

def hub(trigger, modid):
    return {"id": trigger, "trigger_plugin": trigger, "target_plugins": [], "patch_plugins": [], "nexus_modid": modid, "file_id": None, "file_check": None,
            "status": "MASTERLIST_URL_ONLY", "patch_for": [], "master_owners": {trigger: owners()[trigger.casefold()]["name"]}, "url_text": []}

class Hub(unittest.TestCase):
    FILES = [ROW(316873, P + "Relationship Dialogue Overhaul Patch"), ROW(316874, P + "RDO Updated Patch"), ROW(5, P + "Embers XD + Requiem Patch"), ROW(6, P + "Embers XD Patch", "ARCHIVED")]
    PLUGINS = {316873: P + "Relationship Dialogue Overhaul Patch.esp", 316874: P + "RDO Updated Patch.esp", 5: P + "Embers XD + Requiem Patch.esp", 6: P + "Embers XD Patch.esp"}
    def run_hub(self, edition="Final", trigger=AIO, files=None, contents=None, **kw):
        rep, own = {"candidates": [hub(trigger, 35823)]}, owners(edition)
        cpp.resolve_hub_files(rep, [RDO, AIO, COTN, "Embers XD.esm", "Embers XD.esp"], own, files or (lambda _m: self.FILES), contents or (lambda _m, f: ["Data/" + self.PLUGINS[f]]), **kw)
        return rep
    def picked(self, *a, **kw): return [(c["status"], c["file_id"]) for c in self.run_hub(*a, **kw)["candidates"]]
    def test_edition_multi_mod_and_unknown_contents(self):
        item = self.run_hub()["candidates"][0]
        self.assertEqual((316873, [P + "Relationship Dialogue Overhaul Patch.esp"], ["Relationship Dialogue Overhaul - RDO Final"], 1420), tuple(item[k] for k in ("file_id", "patch_plugins", "patch_for", "size_bytes")))
        self.assertEqual({AIO: "AI Overhaul SSE", RDO: "Relationship Dialogue Overhaul - RDO Final"}, item["master_owners"])
        self.assertEqual([("PENDING_OWNER_CLICK", 316874)], self.picked("Updated"))
        self.assertEqual([("MASTERLIST_URL_ONLY", None)], self.picked(""))  # ambiguous edition
        self.assertEqual([("MASTERLIST_URL_ONLY", None)], self.picked(contents=lambda *_: None))
        both = [ROW(7, "x")], lambda *_: [P + "Embers XD + Relationship Dialogue Overhaul Patch.esp"]
        self.assertEqual([("PENDING_OWNER_CLICK", 7)], self.picked(files=lambda _m: both[0], contents=both[1]))
        self.assertEqual([("MASTERLIST_URL_ONLY", None)], self.picked(files=lambda _m: both[0], contents=lambda *_: [P + "Embers XD Patch.esp", P + "Requiem Patch.esp"]))  # loose archive, absent master
    def test_unpinned_fomod_names_its_patches(self):
        names = ["COTN Dawnstar - AI Overhaul Patch.esp", "COTN Dawnstar - Embers XD Patch.esp"] + [f"COTN Dawnstar - Absent{i} Patch.esp" for i in range(185)]
        kw = {"trigger": COTN, "files": lambda _m: [ROW(811241, "Collection", "MAIN")], "contents": lambda *_: names + ["fomod/ModuleConfig.xml"]}
        rep = self.run_hub(**kw)
        self.assertEqual(("MASTERLIST_URL_ONLY", [(811241, names[:2])]), (rep["candidates"][0]["status"], [(p["fileid"], p["patches"]) for p in rep["needs_fomod_pin"]]))
        self.assertEqual([("PENDING_OWNER_CLICK", 811241)], self.picked(rules={"fomod_choices": {"35823:811241": {"o": 1}}}, **kw))
        rep["counts"] = {}
        self.assertEqual(rep["needs_fomod_pin"], cpp.publish_candidates(object(), {}, rep, [])["needs_fomod_pin"])
    def test_offline_keeps_cache_and_time(self):
        cache, off = {}, mock.Mock(side_effect=modops.ModopsError("HTTP 429"))
        self.run_hub(cache=cache, now=100)
        for now, calls in ((200, 0), (100 + 8 * 86400, 1)):
            item = self.run_hub(cache=cache, now=now, files=off)["candidates"][0]
            self.assertEqual((316873, 100, calls, 100), (item["file_id"], item["checked_at"], off.call_count, cache["35823|ai overhaul.esp|"]["at"]))
        need = {"candidates": [{**hub(AIO, 9), "status": "NEEDS_FILE", "patch_plugins": ["X.esp"]}]}
        key = cpp._cache_key(need["candidates"][0])
        old = {key: {"check": "MATCH", "file_id": 3, "file_name": "X", "at": 100}}
        self.assertEqual("NEEDS_FILE", cpp._cache_apply(need, old, 9e6)["candidates"][0]["status"])
        need["candidates"][0]["file_check"] = "API_UNAVAILABLE"
        cpp._cache_apply(need, cpp._cache_store(need, old, 9e6, {AIO}), 9e6, stale=True)
        self.assertEqual((3, 100, 100), (need["candidates"][0]["file_id"], need["candidates"][0]["checked_at"], old[key]["at"]))
    def test_disabled_entry_covers_nothing(self):
        row = {"class": "PATCH_AVAILABLE", "patch_plugins": ["X.esp"], "urls": [{"url": "u", "nexus_mod_id": 9, "nexus_game": "skyrimspecialedition"}], "plugin": AIO, "target_plugins": [], "text": "patch", "state": "TRUE"}
        status = lambda on, **kw: cpp._candidates([row], *cpp.catalogue_index(cat := {"entries": [{"name": "X", "modid": 9, "plugins": ["X.esp"]}]}), set(), cover=cpp.catalogue_index(cat if on else {}))[0]["status"]
        self.assertEqual(("COVERED_BY_CATALOGUE", "NEEDS_FILE"), (status(True), status(False)))

class Upgrades(unittest.TestCase):
    def up(self, *names, tier="4K", cats=("MAIN",) * 3, plugins=((), (), ())):
        files = [ROW(i + 1, n, c) for i, (n, c) in enumerate(zip(names, cats))]
        return [r["variants"] for r in size.same_page_upgrades([{"name": "E", "modid": 1, "fileid": 1}], lambda _m: files, lambda _m, f: None if plugins[f - 1] is None else ["a.dds", *plugins[f - 1]], tier)]
    def test_only_a_clean_resolution_step(self):
        self.assertEqual([{"2K": 1, "4K": 2}], self.up("Rocks 2K", "Rocks 4K", "Rocks 8K"))
        for names in (("Ennead 2K Rusted", "Ennead 4K Clean"), ("Rocks 2K", "Rocks PBR 4K"), ("Rocks 2K", "Rocks 4K Deutsch"), ("Rocks 2K", "Rocks 8K"), ("Rocks", "Rocks 4K"), ("Rocks 2K", "Rocks 4K", "Rocks - 4K")): self.assertEqual([], self.up(*names), names)
        two = "Rocks 2K", "Rocks 4K"
        self.assertEqual([[]] * 4, [self.up(*two, cats=("MAIN", "REMOVED")), self.up(*two, plugins=((), ("a.esp",))), self.up(*two, plugins=((), None)), self.up(*two, tier="2K")])
        kinds = [size.classify_unavailable({"variants": v}) for v in ({"default": 5}, {"4k_gray": 1, "4k_black": 2}, {"fur": 1, "no_fur": 2}, {"high_resolution": 1, "low_resolution": 2})]
        self.assertEqual(["SINGLE_FILE", "CONTENT_CHOICE", "CONTENT_CHOICE", "UNKNOWN_RESOLUTION"], kinds)
        rows = src._batch_mod_files([1], query_fn=lambda *_: {"m0": [{"fileId": 1, "sizeInBytes": "8888"}, {"fileId": 2, "sizeInBytes": "x"}]}, files_fn=None, calls=[0], cap=1)[1]
        self.assertEqual([8888, None], [r["sizeInBytes"] for r in rows])

class Page(e8b._Fixtures, unittest.TestCase):
    def test_four_card_kinds_parse_as_required_only(self):
        compat = {"status": "PENDING_OWNER_CLICK", "nexus_modid": 52, "file_id": 72, "file_name": "CC&#39;s Patch", "file_check": "MATCH", "patch_plugins": ["G.esp"], "patch_for": ["Gamma"], "trigger_plugin": "T.esp", "size_bytes": 2**21, "file_version": "1.2", "file_category": "OPTIONAL", "checked_at": 86400}
        card = lambda mid, **kw: {"name": f"M{mid}", "modid": mid, "fileid": mid * 10, "reason": "replaces Old", **kw}
        oc.save_optional(self.ctx.downloads, "renewals", [card(60), {"name": "gh", "modid": None, "url": "https://github.com/a/b"}])
        oc.save_optional(self.ctx.downloads, "expansions", [card(61), card(62)])
        (mod := self.ctx.mo2 / "mods" / "Done").mkdir(parents=True)
        (mod / "meta.ini").write_text("[General]\nmodid=62\n[installedFiles]\n1\\modid=62\n1\\fileid=620\n", encoding="utf-8")
        (self.ctx.profile_dir / "modlist.txt").write_text("+Done\n", encoding="utf-8")
        page = self.ctx.downloads / oc.OWNER_CLICK_PAGE
        with mock.patch.object(modops, "nexus_query", side_effect=AssertionError("polling used Nexus")):
            for required in ([self.target], []):
                oc.write_page_with_state(self.ctx, required, optional=[{"name": "Tex 4K", "modid": 53, "fileid": 73, "archive": "t.7z"}], compat=[compat])
                self.assertEqual([(4000, 1)] * len(required), [(e["modid"], e["fileid"]) for e in add.pending_nexus_click_entries(page)])
                text = self.page()
                self.assertEqual(len(required), text.count("click Files / Slow Download"))
        for part in ('<li data-group="4k"><a', '<li data-group="4k" data-kind="renewal"><a', '<li data-group="4k" data-kind="expansion"><a', '<li data-group="compat"><a', "CC's Patch", "compatibility patch for Gamma; pairs with T.esp; version 1.2; 2.0 MB; OPTIONAL; checked 1970-01-02 00:00 UTC", "replaces Old", "Nothing to click", "optional 4K upgrades"): self.assertIn(part, text)
        self.assertEqual([], [s for s in ("mods/62?", "github.com", "&amp;#39;", 'data-group="stalled"') if s in text])
    def test_renewal_and_expansion_state(self):
        (slots := self.base / "slots.json").write_text(json.dumps({**src._slots_cfg(), "slots": [{"slot_id": "s", "category": "Core", "known_candidates": [{"id": "a", "modid": 4000}, {"id": "b", "modid": 9100, "fileid": 5, "size_bytes": 7, "quality_tier": 3, "supersedes": ["a"], "save_safe": True}]}]}), encoding="utf-8")
        state = lambda group: [(r["modid"], r["fileid"], r["size_bytes"], r["kind"]) for r in oc.load_state(self.ctx.downloads).get(group, ())]
        for write, want in ((False, []), (True, [(9100, 5, 7, "renewal")])): self.assertEqual((1, want), (len(src.discover_renewal_spec(self.ctx, slots_path=slots, write=write)["owner_click_needed"]), state("renewals")))
        def wave(_ctx, tier, *, output_path, click_output, **_kw):
            src.write_click_list_html(click_output, "w", [{"modid": 8, "fileid": 9, "size_bytes": 1, "name": "N", "url": "https://x"}, {"modid": None, "name": "gh", "url": "https://github.com/a/b"}])
            output_path.write_text("{}", encoding="utf-8")
            return {"count": 1, "auto_direct": 0, "grow_ok": True, "grow_error": None, "source_breakdown": {"global_auto_direct": 0}}
        with mock.patch.object(src, "curate_tier_batch", wave):
            for apply, want in ((False, []), (True, [(8, 9, 1, "expansion")])): self.assertEqual((2, want), (src.curate_to_tier(self.ctx, 2000, step_budget=1, apply=apply)["click_count"], state("expansions")))
    def test_go_stage_rewrite_keeps_nmm(self):
        with mock.patch.object(modops_nexus_api, "mo2_handler_matches", return_value=True): self.assertEqual("OK", self.run_stage()["status"])
        self.assertTrue("file_id=12&amp;nmm=1" in self.page() and not modops._NMM)
        self.assertIn("777|target.esp|target - other patch.esp", json.loads((self.ctx.profile_dir / cpp.FILE_CACHE).read_text(encoding="utf-8")))
