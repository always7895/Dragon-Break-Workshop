"""W20 X5: what the owner is asked to download, which file a page gives this PC, and mods that do nothing."""
import html, itertools, json, random, re, time, unittest
from unittest import mock
from fixture import FakeCuration, FakeMO2, modops, put, searches, zip_file
import modops_add as add, modops_compat_patches as cpp, modops_owner_click as oc, modops_size as size, modops_sources as src
F = lambda fid, name, cat="MAIN", date=1, **kw: {"fileId": fid, "name": name, "version": "1.0", "category": cat, "date": date, "sizeInBytes": 2**20, **kw}
TRANSLATION, NET = {"tags": [{"name": "Translation"}]}, mock.Mock(side_effect=modops.ModopsError("rate limited"))

class Repick(unittest.TestCase):
    def codes(self, files, tier="4K", name="Mod", fid=1, plugins=None, **entry):
        rows = size.repick([{"name": name, "modid": 5, "fileid": fid, **entry}], {5: files}, lambda pairs: {f: (plugins or {}).get(f, []) for _, f in pairs}, tier)
        return [(r["code"], r["fileid"]) for r in rows]
    def test_real_pages(self):
        smp = [F(351414, "Better Fur - fine patch"), F(378669, "SMPFemaleClothing3.2"), F(381859, "Prisioner robes fix")]
        self.assertEqual([("ADDON_ONLY", 378669)], self.codes(smp, name="Vanilla SMP Clothing", fid=381859))
        shrines = [F(i, f"JS Shrines of the Divines SE - {i}K") for i in (1, 2, 4)] + [F(9, "JS Shrines of the Divines SE - Alternate Golden Shrines", "OPTIONAL")]
        self.assertEqual([[("LOWRES", 4)], [("LOWRES", 2)], []], [self.codes(shrines, tier) for tier in ("4K", "2K", "1K")])
        voices = [F(i, f"HD Voices {lang} (Part {n})") for i, (lang, n) in enumerate(itertools.product(("FRENCH", "ENGLISH"), (1, 2)), 1)]
        self.assertEqual([("ADDON_ONLY", 3)], self.codes(voices, name="SSE High Quality Voices", fid=4))
        auras = [F(1, "Auras - English version - ESP flagged as ESL"), F(2, "Auras - Version francaise - ESP flagged as ESL")]
        self.assertEqual(([("FOREIGN", 1)], [], 1), (self.codes(auras, fid=2), self.codes(auras), src._pick_main(auras, "4K")["fileId"]))
        old = [F(1, "Skeleton", "OLD_VERSION"), F(2, "Skeleton", date=5), F(3, "Skeleton Extra", date=9)]
        self.assertEqual([("OUTDATED", 2)], self.codes(old))
    def test_in_doubt_there_is_no_proposal(self):
        old = lambda name: F(1, name, "OLD_VERSION")
        new = lambda *names: [F(i, n, date=i) for i, n in enumerate(names, 2)]
        for name, files, want in (("Cool Fix for 1.7.99", new("Cool Fix for 1.7.104", "Cool Fix for 1.5.97"), [("OUTDATED", 2)]), ("Cool Fix", new("Cool Fix for 1.5.97"), []), ("Cool Fix", new("Cool Fix VR only"), []), ("Rocks Part 1", new("Rocks Part 2"), []),
                                  ("Rocks Part 1", new("Rocks Part 1", "Rocks Part 2"), [("OUTDATED", 2)]), ("Rocks 4K", new("Rocks 1K", "Rocks 2K"), []), ("Rocks 2K", new("Rocks 1K", "Rocks 2K"), [("OUTDATED", 3)]), ("Rocks SE", new("Rocks AE"), []), ("Rocks", new("Rocks", "Rocks"), [])):
            with self.subTest(name=name, files=[f["name"] for f in files]): self.assertEqual(want, self.codes([old(name), *files]))
        self.assertEqual([[], [("LOWRES", 2)]], [self.codes([F(1, "Solitude Spanish Roofs 2K"), F(2, n)]) for n in ("Solitude Blue Roofs 2K", "Solitude Spanish Roofs 4K")])  # a theme, not a language
    def test_faults_of_the_first_full_run(self):
        run = lambda files, entries, known=lambda f: []: [(r["code"], r["fileid"], r["plugins"]) for r in size.repick([{"name": "M", "modid": 5, **e} for e in entries], {5: files}, lambda pairs: {f: known(f) for _, f in pairs}, "4K")]
        page = [F(1, "Perks", "OLD_VERSION"), F(2, "Perks", date=5), F(3, "Perks Settings")]
        for rows in ([{"fileid": 1, "variants": {"2K": 1}}], [{"fileid": 1}, {"fileid": 3}], [{"fileid": 1}, {"fileid": 1}]): self.assertEqual([("OUTDATED", 2, [])], run(page, rows))
        self.assertEqual([[("OUTDATED", 2, None)]] * 2, [run(page, [{"fileid": 1}], {1: a, 2: b}.get) for a, b in ((["p.esp"], None), (None, ["p.esp"]))])  # not indexed yet: said, not dropped
        self.assertEqual([], run(page, [{"fileid": 1, "kind": "github"}]))
        plugins = {1: ["p.esp"], 2: ["P.esp", "spears.esp"]}
        self.assertEqual(([("OUTDATED", 2, plugins[2])], []), (run(page, [{"fileid": 1}], plugins.get), run(page, [{"fileid": 1}], {1: plugins[2], 2: plugins[1]}.get)))  # an update may add a plugin, never lose one
        sizes = [F(1, "Farm 4K", "OLD_VERSION"), F(2, "Farm 4K", date=5), F(3, "Farm 4K-2K", date=5)]
        self.assertEqual([("OUTDATED", 2, [])], run(sizes, [{"fileid": 1}]))
        self.assertEqual([("OUTDATED", 2, [])], run([{**f, "description": "Built on 1.6.1170"} for f in page], [{"fileid": 1}]))  # every file says it: no hint
        mains = [F(1, "Skeleton - Resources"), F(2, "Dragons Beauty"), F(3, "Dragons Gracile")]
        self.assertEqual(([], [("ADDON_ONLY", 2, [])]), (run(mains, [{"fileid": 1}]), run(mains[:2], [{"fileid": 1}])))  # equal main files are the owner's choice
    def test_the_description_names_the_build(self):
        bad = ("For runtime version 1.6.1170 (Steam) and 1.6.1179 (GOG)", "For Skyrim SE 1.5.97 (verified SKSE 2.0.17)", "For Skyrim AE v1.6.353 and below.", "SKSE 2.0.19 or 2.0.20 / SSE 1.5.97 (The last release before AE)", "Supports 1.5.97, 1.6.640, 1.6.1170, and VR", "Use with BOS 3.5 or lower")
        good = ("Supports SE 1.5.97 and AE 1.6.1170+", "For Skyrim 1.6.640 - 1.7.104. Also works for 1.6.1179 (GOG)", "For Skyrim AE v1.6.640 and above.", "Works on 1.7.99", "Textures 1.6.4", "", "For BOS 4.0 or higher")
        self.assertEqual([[True] * len(bad), [False] * len(good)], [[src.wrong_build(F(1, "Fix", description=d)) for d in texts] for texts in (bad, good)])
        for wrong, right in ((F(1, "Archery - GOG"), F(2, "Archery")), (F(1, "Lightened - For BOS versions 3.5 or lower"), F(2, "Lightened - For BOS 4.0 or higher")), (F(1, "Clock", description=bad[0]), F(2, "Clock", description=good[1]))):
            self.assertEqual(([("WRONG_BUILD", 2)], [], 2), (self.codes([wrong, right]), self.codes([right, wrong], fid=2), src._pick_main([wrong, right], "4K")["fileId"]))
    def test_a_successor_has_the_same_sex_race_and_body(self):
        words = ["Male", "Female", "Vampire", "Argonian", "CBBE", "HIMBO", "Orc", ""]
        for a, b in itertools.product(words, words): self.assertEqual(a == b, size.same_subject(f"Bright {a} Eyes", f"Bright {b} Eyes"), (a, b))
    def test_any_proposal_is_the_same_mod_and_never_above_the_pc(self):
        rng = random.Random(20)
        for i in range(400):
            words = rng.sample(["Rock", "Rug", "Wall", "Deutsch", "Patch"], 2)
            res = lambda: rng.choice(("", " 1K", " 2K", " 4K", " 8K"))
            files = [F(n + 1, rng.choice(words) + res(), rng.choice(("MAIN", "MAIN", "OLD_VERSION", "OPTIONAL")), n) for n in range(5)]
            plugins = {n + 1: rng.choice(([], [], ["A.esp"])) for n in range(5)}
            for code, fid in self.codes(files, plugins=plugins):
                new = files[fid - 1]["name"]
                cur = files[0]["name"]
                with self.subTest(i=i, files=[f["name"] for f in files]):
                    self.assertTrue("Deutsch" in cur or "Deutsch" not in new)
                    if code in ("LOWRES", "OUTDATED"): self.assertEqual((cur.split()[0], True, True), (new.split()[0], plugins[1] == plugins[fid] or code == "OUTDATED" and not plugins[1], "8K" not in new or "8K" in cur))
        self.assertEqual([], self.codes([F(1, "Rock 2K"), F(2, "Rock 4K")], variants={"2K": 1}))  # the texture tier step owns these
        self.assertEqual([], size.repick([{"name": "M", "modid": 5, "fileid": 1}], {5: [F(1, "R 2K"), F(2, "R 4K")]}, lambda _p: {1: [], 2: ["a.esp"]}, "4K"))

class Language(unittest.TestCase):
    def test_only_traditional_chinese_translation_pages_pass(self):
        self.assertEqual([True, False, False, True, False], [add.foreign_page({**TRANSLATION, "name": n, "summary": s}) for n, s in (("Cutting Room Floor", "просто перевод"), ("Song (CHT)", ""), ("X", "繁體中文"), ("X", "简体"))] + [add.foreign_page({"name": "Cutting Room Floor", "tags": [{"name": "German"}]})])
        self.assertEqual([1], [n["modId"] for n in src._published([{"modId": 1, "name": "A"}, {"modId": 2, "name": "B", **TRANSLATION}])])
        self.assertEqual(3, src._pick_main([F(3, "Solitude Spanish Roofs")])["fileId"])  # a page without another file keeps its own

class Extra(FakeMO2, unittest.TestCase):
    def info(self, **kw): return {"name": "Hub", "files": [F(7, "A - B Patch", "OPTIONAL")], "contents": ["A - B Patch.esp"], "metadata_complete": True, "requirements": [{"modId": m, "modName": f"R{m}"} for m in (71, 72)], **kw}
    def test_one_file_of_a_hub_needs_no_page_requirement(self):
        ask = lambda extra: add.screen_one("https://www.nexusmods.com/skyrimspecialedition/mods/70?file_id=7", {"entries": []}, nexus=lambda m: self.info() if m == 70 else self.info(name=f"R{m}", requirements=[], contents=["textures/a.dds"], files=[F(m, "Main")]), rules={}, ctx=self.ctx, additional_file=extra)
        self.assertEqual(([], [], 2, 2**20), ((r := ask(True))["also_needed"], r["requires_modids"], len(ask(False)["also_needed"]), r["entry"]["size_bytes"]))
        self.assertEqual("REJECT", add.screen_one("https://www.nexusmods.com/skyrimspecialedition/mods/70?file_id=7", {"entries": []}, nexus=lambda _m: self.info(**TRANSLATION, summary="перевод"), rules={}, ctx=self.ctx)["verdict"])

class Page(FakeMO2, unittest.TestCase):
    def test_page_shows_only_what_the_owner_must_or_may_do(self):
        rows = [self.entry(f"Mod {i}", kind="nexus", modid=i, fileid=i * 10, archive=f"m{i}.7z", enabled=i != 3) for i in range(1, 6)]
        rows[0]["archive_size_bytes"], rows[1]["requires"], rows[4]["requires"] = 5 * 2**20, ["Mod 1"], ["Mod 1"]
        self.catalog(rows), self.ctx.profile_dir.mkdir()
        put(self.mo2 / "mods/Done/meta.ini", "[General]\nmodid=60\nfileid=600\n"), put(self.ctx.profile_dir / "modlist.txt", "+Done\n")
        disk = put(self.ctx.downloads / "Tex-61.7z", "x")
        cache = put(self.ctx.downloads / ".modops-nexus-cache.json", json.dumps({f"{disk}|1|1": {"md5": "0" * 32, "matches": [{"modId": 61, "fileId": 610}]}}))
        for old in ("downloads/modops-nexus-click-4k.html", "downloads/modops-nexus-click-4000.json", "modops/modops-nexus-click-tier2000.html"): put(self.mo2 / old, "old")
        oc.save_optional(self.ctx.downloads, "repicks", [{"name": f"T{m}", "modid": m, "fileid": m * 10, "file_name": "T 4K", "kind": k, "gain": g, "purpose": "提高材質解析度：2K → 4K"} for m, g, k in ((60, 9, "fix"), (61, 9, "fix"), (62, 2, "repick"), (63, 4, "fix"))])
        page = oc.write_page_with_state(self.ctx, rows, compat=[{"status": "MASTERLIST_URL_ONLY", "nexus_modid": 30885, "trigger_plugin": "C.esp", "patch_for": []}], pins=[{"modid": 30885, "fileid": 1, "name": "Collection"}])
        text = page.read_text(encoding="utf-8")
        cards = re.findall(r"<li data-group.*?</li>", text)
        self.assertEqual([1, 2, 4, 5, 63, 62], [int(re.search(r"mods/(\d+)", c)[1]) for c in cards])  # disabled, installed and downloaded files are gone; the biggest gain is first
        self.assertTrue(all("用途：" in c and "不下載：" in c and "版本：" in c and ("大小：" in c or "大小未知" in c) for c in cards))
        self.assertLess(text.index("<h3>更新"), text.index("<h3>畫質升級"))  # the most valuable card leads
        self.assertIn("用途：〈Mod 2〉、〈Mod 5〉需要它", cards[0])
        self.assertEqual((1, 1, []), (text.count("Collection"), text.count("5.0 MB｜") + cards[0].count("大小：5.0 MB"), re.findall(r"nmm=|nxm:|[A-Za-z ]{40,}", re.sub(r"<style>.*?</style>|<script.*?</script>|<[^>]*>", "", text))))
        self.assertNotRegex(text, r"nmm=|nxm:")
        self.assertIn('h&&on&&li.getAttribute("data-group")==="4k"', text)  # a clicked file that is still missing never hides
        self.assertEqual([page.name], sorted(p.name for d in (self.ctx.downloads, self.mo2 / "modops") for p in d.glob("modops-nexus*")))
        self.assertTrue(cache.is_file())
        page.write_text("<html></html>", encoding="utf-8")  # the page is only a view
        self.assertEqual([1, 2, 4, 5], [e["modid"] for e in add.pending_nexus_click_entries(page)])
        rows[3]["fileid"], rows[4]["variants"] = 41, {"4K": 50}
        rows[4]["fileid"] = 49
        self.catalog(rows)
        oc.write_page_with_state(self.ctx, add.pending_nexus_click_entries(page))  # Mod 4 moved to another file; Mod 5 waits for its variant
        self.assertEqual([1, 2, 5], [e["modid"] for e in oc.load_state(self.ctx.downloads)["required"]])
    def test_a_locked_state_file_keeps_its_lists(self):
        oc.save_optional(self.ctx.downloads, "renewals", [{"modid": 1, "fileid": 2, "name": "R", "replaces": "Old"}])
        with mock.patch.object(oc, "read_json", side_effect=PermissionError(13, "locked")), mock.patch.object(modops, "FILL_LOCK_DELAY", 0): oc.save_state(self.ctx.downloads, optional_4k=[])
        self.assertEqual(1, len(oc.load_state(self.ctx.downloads)["renewals"]))

class Patches(unittest.TestCase):
    def test_the_downloaded_file_and_a_refused_page(self):
        files = [F(1, "Target - Other Patch A", "OPTIONAL"), F(2, "Target - Other Patch B", "OPTIONAL")]
        pick = lambda local: cpp.choose_patch_file(9, ["Other.esp"], files, lambda _m, _f: ["Other.esp"], local=local)[0]["fileId"]
        self.assertEqual((1, 2), (pick(()), pick({2})))
        group = [(f, {"P.esp": {}}) for f in ({"fileId": 1, "name": "x", "plugins": []}, {"fileId": 2, "name": "x", "plugins": []})]
        own = {}
        self.assertEqual(([], [2]), (cpp._hub_pick(group, own), [g[0]["fileId"] for g in cpp._hub_pick(group, own, {2})]))
        hub = lambda: {"candidates": [{"id": "h", "status": "MASTERLIST_URL_ONLY", "nexus_modid": 19348, "trigger_plugin": "Lantern.esp", "patch_plugins": []}]}
        self.assertEqual([1, 0], [len(cpp.resolve_hub_files(hub(), [], {}, lambda _m: [], lambda *_: None, rejected=r)["candidates"]) for r in ((), {19348})])

class Plan(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.rows = [self.entry(n, kind="nexus", modid=m, fileid=m * 10, plugins=[], category="3 Textures: landscape, architecture, clutter", priority=m) for m, n in enumerate(("Voices", "Rug", "Rock", "Wall"), 1)]
        self.catalog(self.rows), self.ctx.profile_dir.mkdir()
        put(self.ctx.profile_dir / "modlist.txt", "".join(f"+{r['name']}\n" for r in reversed(self.rows)))
        self.ctx.downloads.mkdir(parents=True, exist_ok=True)
    def test_downloaded_files_are_named_by_md5_and_take_their_row(self):
        for name in ("Rug 4K 2 1.0.7z", "Base-1-1.7z", "Private 7 photo.7z"): put(self.ctx.downloads / name, name)
        md5 = {modops.md5(self.ctx.downloads / n): [{"modId": m, "fileId": f}] for n, m, f in (("Rug 4K 2 1.0.7z", 2, 21), ("Base-1-1.7z", 1, 11))}
        pick = {"file_version": "2.0", "plugins": []}
        oc.save_optional(self.ctx.downloads, "repicks", [{**pick, "name": "Rug", "modid": 2, "fileid": 21, "old_fileid": 20, "code": "LOWRES", "file_name": "Rug 4K"}, {**pick, "name": "Voices", "modid": 1, "fileid": 11, "old_fileid": 10, "code": "ADDON_ONLY", "file_name": "Base"}])
        with mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda ds: {d: md5[d] for d in ds}) as net:  # a private file is never sent
            self.assertEqual((['Rug', 'Voices'], ([], 1)),
                (cpp.adopt_repicks(self.ctx, modops.load_json(self.ctx.catalogue)),
                (cpp.adopt_repicks(self.ctx, modops.load_json(self.ctx.catalogue)), net.call_count)))
        by = {e["name"]: e for e in modops.load_json(self.ctx.catalogue)["entries"]}
        self.assertEqual((21, "Rug 4K 2 1.0.7z", 10, ["Voices - Base"], 11), (by["Rug"]["fileid"], by["Rug"]["archive"], by["Voices"]["fileid"], by["Voices"]["requires"], by["Voices - Base"]["fileid"]))
    def test_every_page_is_reached_and_a_rate_limit_only_pauses(self):
        asked = []
        spec = {"owner_click_needed": [], "plan": {}, "progress": {"checked": 1, "old": 2}}
        def files(mids, *, sink, **_kw): asked.extend(mids), sink.update({m: [F(m * 10, "X 2K"), F(m * 10 + 1, "X 4K")] for m in mids})
        with mock.patch.object(cpp, "PAGES_PER_RUN", 3), mock.patch.multiple(src, _batch_mod_files=files, _batch_mod_contents=lambda pairs, **_k: {f: [] for _, f in pairs}, _resolve_texture_tier=lambda _c: "4K"), mock.patch.object(src, "discover_renewal_spec", return_value=spec) as renew:
            for want in (3, 4, 4): self.assertEqual(want, len(cpp.plan_review(self.ctx, self.rows)["repicks"]))
        self.assertEqual(([1, 2, 3, 4], True), (sorted(asked), renew.call_args.kwargs["discover"]))
        (self.mo2 / "modops/renewal-scan-state.json").unlink()
        with mock.patch.object(modops, "nexus_query", NET), mock.patch.object(modops, "nexus_hash_batch", NET): self.assertEqual(4, len(cpp.plan_review(self.ctx, self.rows)["repicks"]))
    def test_every_row_with_the_file_moves_and_an_unlisted_archive_is_read(self):
        twin = {**self.rows[1], "name": "Rug - Settings", "priority": 9}
        for inside, want in (("rug.esp", [21, 21]), ("other.esp", [20, 20])):
            self.catalog([{**self.rows[1], "plugins": ["rug.esp"], "variants": {"2K": 20}}, twin])
            arc = zip_file(self.ctx.downloads / "Rug-2-1.zip", {inside: "x"})
            oc.save_optional(self.ctx.downloads, "repicks", [{"name": "Rug", "modid": 2, "fileid": 21, "old_fileid": 20, "code": "OUTDATED", "file_name": "Rug", "file_version": "2", "plugins": None}])
            with mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda ds: {d: [{"modId": 2, "fileId": 21}] for d in ds}): cpp.adopt_repicks(self.ctx, modops.load_json(self.ctx.catalogue))
            rows = modops.load_json(self.ctx.catalogue)["entries"]
            self.assertEqual((want, want[0] == 20), ([e["fileid"] for e in rows], "variants" in rows[0]), arc.name)
    def test_a_file_that_wins_nothing_is_not_offered_and_other_cards_stay(self):
        put(self.mo2 / "mods/Rug/textures/r.dds", "r"), put(self.mo2 / "mods/Rug/Rug.esp", "r"), put(self.mo2 / "mods/Wall/textures/r.dds", "w"), put(self.mo2 / "mods/Rock/textures/k.dds", "k")
        put(self.ctx.profile_dir / "modops-conflicts.json", json.dumps({"file_overrides": [{"file": "textures/r.dds", "winner": "Wall", "losers": ["Rug"]}]}))
        card = lambda m, f: {"name": f"C{m}", "modid": m, "fileid": f, "old_fileid": m * 10, "file_name": "C"}
        oc.save_optional(self.ctx.downloads, "repicks", [card(1, 15), card(4, 46), card(3, 39)])  # chosen by hand; 46 left the page; 39 has a better proposal now
        def files(mids, *, sink, **_kw): sink.update({m: [F(m * 10, "X 2K"), *([F(m * 10 + 1, "X 4K")] if m in (2, 3) else []), F(m * 10 + 5, "Other")] for m in mids})
        with mock.patch.multiple(src, _batch_mod_files=files, _batch_mod_contents=lambda pairs, **_k: {f: [] for _, f in pairs}, _resolve_texture_tier=lambda _c: "4K"), mock.patch.object(src, "discover_renewal_spec", side_effect=modops.ModopsError("offline")): out = cpp.plan_review(self.ctx, self.rows)
        self.assertEqual(([(1, 15), (3, 31)], ["Rug"]), ([(r["modid"], r["fileid"]) for r in out["repicks"]], [r["mod"] for r in out["few_winning_textures"]]))
    def test_a_run_that_is_cut_off_keeps_what_it_read(self):
        asked = []
        def files(mids, *, sink, **_kw):
            asked.append(list(mids)), sink.update({m: [F(m * 10, "X 2K"), F(m * 10 + 1, "X 4K")] for m in mids[:2]})
            raise modops.ModopsError("rate limited")
        with mock.patch.multiple(src, _batch_mod_files=files, _resolve_texture_tier=lambda _c: "4K"), mock.patch.object(modops, "nexus_query", NET):
            cpp.plan_review(self.ctx, self.rows), cpp.plan_review(self.ctx, self.rows)
        self.assertEqual([[1, 2, 3, 4]] * 2, asked)  # their proposals were never proven, so they are not done
        with mock.patch.multiple(src, _batch_mod_files=lambda mids, **kw: files(mids, **kw) if 1 in mids else asked.append(list(mids)), _resolve_texture_tier=lambda _c: "1K"), mock.patch.object(src, "discover_renewal_spec", side_effect=modops.ModopsError("offline")):
            cpp.plan_review(self.ctx, self.rows), cpp.plan_review(self.ctx, self.rows)
        self.assertEqual([[1, 2, 3, 4], [3, 4]], asked[2:])
        self.assertIn("大小：1.0 MB", oc.write_page_with_state(self.ctx, self.rows[:1]).read_text(encoding="utf-8"))
    def test_a_cut_off_renewal_asks_the_unfinished_again_and_keeps_the_page(self):
        self.catalog([{**r, "file_date_epoch": 1} for r in self.rows]), oc.save_optional(self.ctx.downloads, "renewals", [{"modid": 9, "fileid": 9, "name": "Kept"}])
        hit = searches(lambda text, _v: {"mods": {"nodes": [{"modId": 90, "name": "Better Rug", "endorsements": 9 * 10**5}] if '"rug"' in text else []}})
        def query(q, v):
            if "modFiles" in q: raise modops.ModopsError("rate limited")
            return hit(q, v)
        spec = src.discover_renewal_spec(self.ctx, discover=True, write=True, query_fn=query)
        self.assertEqual((["1", "3", "4"], ["Kept"], True), (sorted(modops.load_json(self.mo2 / "modops/renewal-scan-state.json")["checked"]), [r["name"] for r in oc.load_state(self.ctx.downloads)["renewals"]], bool(spec["progress"]["stopped"])))
    def test_pins_hold_and_an_unknown_file_is_asked_again(self):
        pinned = [m for m in src.all_direct_mirrors() if m.get("sha256")]
        self.assertTrue({175362, 67925, 151404, 110459, 185927, 152114} <= {m.get("modid") for m in pinned})
        for m in pinned: self.assertEqual(m["sha256"], src.resolve_preferred_source({"name": m["name"], "kind": "nexus", "modid": m.get("modid"), "version": "0.1"}, mirrors=[m], github_fn=self.fail)["sha256"])
        f = put(self.ctx.downloads / "Rug-2-1.7z", "x")
        for age, want in ((60, 0), (7200, 1)):
            put(self.ctx.downloads / ".modops-nexus-cache.json", json.dumps({f"{f}|{f.stat().st_size}|{f.stat().st_mtime_ns}": {"md5": "0" * 32, "matches": [], "checked": time.time() - age}}))
            with mock.patch.object(modops, "nexus_hash_batch", return_value={}) as net: oc.arrived(self.ctx, [2])
            self.assertEqual(want, net.call_count)
    def test_a_found_successor_is_asked_again_and_a_fresh_page_is_not(self):
        path = self.base / "scan.json"
        rows = [(1, {"modid": m}, "T") for m in range(1, 8)]
        now = int(time.time())
        put(path, json.dumps({"checked": {str(m): now for m in (1, 2, 3)}, "found": [2]}))
        with mock.patch.object(size, "STALE_PER_RUN", 4): self.assertEqual([2, 4, 5, 6], [e["modid"] for _, e, _ in size.stale_round(rows, lambda _e: True, path)])
    def test_mods_that_do_nothing(self):
        mods = self.mo2 / "mods"
        voice = "Sound/Voice/{}/femaleeventoned/a.fuz"
        put(mods / "Voices" / voice.format("Gone.esp"), "v"), put(mods / "Voices/readme.txt", "r"), put(mods / "Rug/textures/r.dds", "r"), put(mods / "Rock/textures/r.dds", "k"), put(mods / "Rock/Rock.bsa", "b"), put(mods / "Wall/textures/w.dds", "w"), put(mods / "Wall" / voice.format("Gone.esp"), "v")
        put(self.ctx.profile_dir / "modops-conflicts.json", json.dumps({"file_overrides": [{"file": "textures/r.dds", "winner": "Rock", "losers": ["Rug"]}]}))
        put(self.ctx.profile_dir / "plugins.txt", "*Base.esp\n")
        got = lambda: {k: [r["mod"] for r in v] for k, v in cpp.unused_mods(self.ctx, {"entries": self.rows}).items()}
        self.assertEqual({"no_winning_file": ["Rug"], "few_winning_textures": [], "archive_without_loader": ["Rock"], "addon_without_base": ["Voices"]}, got())
        put(self.ctx.profile_dir / "plugins.txt", "*Gone.esp\n*Rock.esp\n"), put(mods / "Rug/textures/own.dds", "o")
        self.assertEqual({"no_winning_file": [], "few_winning_textures": [], "archive_without_loader": [], "addon_without_base": []}, got())
    def test_update_checks_every_mirror(self):
        row = self.entry("Wash That Blood Off 2", kind="nexus", modid=62358, version="1.0")
        with mock.patch.object(src, "resolve_preferred_source", return_value={"kind": "github", "repo": "powerof3/WashThatBloodOff", "tag": "v9.0", "archive": "a.zip", "url": "https://github.com/powerof3/WashThatBloodOff/releases/download/v9.0/a.zip", "sha256": "a" * 64}): self.assertEqual(["v9.0"], [m["tag"] for m in src.check_mirror_updates([row])])

class Expand(FakeCuration, unittest.TestCase):
    PAGE = 8
    def test_free_places_take_no_refused_row_and_no_padding(self):
        put(self.mo2 / "mods/BaseMod/textures/rock.dds", "r"), put(self.ctx.profile_dir / "modlist.txt", "+BaseMod\n")
        off = [self.entry("Refused", kind="nexus", modid=5000, fileid=1, enabled=False, exclude_reason="VR_ONLY"), self.entry("Nx 5001", kind="github", repo="a/b", tag="1", archive="x.zip", enabled=False, exclude_reason="no use")]
        self.catalog([self.entry("BaseMod", modid=10, fileid=100), *off])
        contents = {5002: ["Data/textures/rock.dds"], 5003: ["Textures/moss.dds", "textures/rock.dds"], 5004: ["00 Core/textures/moss.dds"], 5005: ["readme.txt"], 5006: ["a.esl", "textures/rock.dds"], 5007: ["SKSE/Plugins/b.dll"]}
        run = lambda: src.curate_tier_batch(self.ctx, 2000, target_count=8, max_calls=20, query_fn=self.query, slots_path=self.slots, files_fn=lambda m: [F(m * 10, f"Nx{m} NG")], contents_fn=lambda m, _f: contents.get(m, []) if m < 5008 else None)
        self.assertEqual([5003, 5006, 5007], sorted(e["modid"] for e in run()["entries"]))

class Reconcile(FakeMO2, unittest.TestCase):
    def test_an_interrupted_renewal_is_undone_or_finished_and_overwrite_stays(self):
        for done, want in ((["R0", "R1", "R2"], ("+Old\n", "QUARANTINED")), ([f"R{i}" for i in range(8)], ("+New\n", "PROMOTED"))):
            with self.subTest(done=done):
                self.setUp()
                self.catalog([]), (prof := self.ctx.profile_dir).mkdir()
                state = self.mo2 / "modops/renewal-state"
                mine = self.mo2 / "overwrite/SKSE/me.jslot"
                put(prof / "modlist.txt", "+Old\n"), put(self.mo2 / "overwrite/a.txt", "a")
                snap = size.snapshot_profile(prof, self.mo2 / "overwrite", self.base / "snaps", "u1")
                put(prof / "modlist.txt", "+New\n"), put(mine, "mine"), put(state / "renew-u1-x/f", "tmp"), put(state / ".rollback-u1.json", "{}")
                put(state / "renewal-u1.journal.json", json.dumps({"schema": size.JOURNAL_SCHEMA, "unit_id": "u1", "stage": f"R{len(done)}", "done": done, "snapshot": snap}))
                out = size.reconcile_renewal(self.ctx)
                self.assertEqual((*want, "mine", [], []), ((prof / "modlist.txt").read_text(), out[0]["status"], mine.read_text(), size.reconcile_renewal(self.ctx), [p.name for p in state.iterdir() if p.name != size.QUARANTINE_FILE]))
