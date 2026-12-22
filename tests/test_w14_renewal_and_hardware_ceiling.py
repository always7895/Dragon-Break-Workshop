"""W14: safe same-category renewal, hardware-ceiling textures and the same-count update --renew flow."""
from pathlib import Path
from unittest import mock
import contextlib, hashlib, io, json, re, sys, unittest, zipfile
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2, ROOT, github_release, modops, put
import modops_audit as audit, modops_size as size, modops_sort as sort, modops_sources as src
REAL, OLD, NEW, TEX = ROOT / "config/renewal-slots.json", 1_300_000_000, 4_000_000_000, sort.CATEGORIES[3]
NEW_SLOTS = set("""weather-overhaul water-overhaul mountain-textures landscape-textures snow-shader grass-overhaul female-skin male-skin perk-overhaul magic-overhaul combat-ai creature-bears creature-wolves city-overhaul town-overhaul music-soundtrack""".split())
class Renewal(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.prof, self.mods, self.arc, self.slots = self.ctx.profile_dir, self.mo2 / "mods", self.mo2 / "downloads/9003.zip", self.base / "slots.json"
        modops.write_json(self.prof / ".modops-minimal-profile.json", {"schema": "modops.minimal-profile.v1", "profile": "Smoke"})
        self.slot_file([])
        self.nodes, self.files, self.contents, self.hashes = lambda q: [], {}, {}, {}
        for p in (mock.patch.object(src, "RENEWAL_SLOTS_FILE", self.slots), mock.patch.object(modops, "nexus_query", self.nexus),
                  mock.patch.object(modops, "github_latest", lambda _r: "0"), mock.patch.object(src, "_gh_latest", lambda _r: {}), mock.patch("modops_tool_engine.require_idle")): self.enterContext(p)
    def slot_file(self, slots): modops.write_json(self.slots, {**src._slots_cfg(REAL), "slots": slots})
    def nexus(self, q, variables):  # one fake GraphQL endpoint: aliases, batching and the call budget stay real
        if "mods(filter" in q: return {"mods": {"nodes": self.nodes(q)}}
        if "$id" in q: return {"modFiles": self.files.get(int(variables["id"]), [])}
        out = {a: self.files.get(int(m), []) for a, m in re.findall(r'(m\d+):modFiles\(modId:"(\d+)"', q)}
        out |= {a: [{"gameId": 1704, "modFile": {"modId": m, "fileId": f}} for m, f in self.hashes.get(d, ())] for a, d in re.findall(r'(h\d+):fileHash\(md5:"(\w+)"', q)}
        for k, j, f in re.findall(r"([ac])(\d+):modFileContents\(filter:\{(?:op:AND,)?fileId:\[\{value:(\d+)", q): out[k + j] = {"totalCount": int(int(f) in self.contents), "nodes": []}
        return out
    def install(self, *rows):
        ents = [self.entry(n, kind="nexus", modid=m, fileid=m * 10, category=TEX, file_date_epoch=ts, priority=i) for i, (n, m, ts) in enumerate(rows)]
        for e in ents: (self.mods / e["name"] / "textures").mkdir(parents=True)
        (self.prof / "modlist.txt").write_text("".join(f"+{e['name']}\n" for e in ents), encoding="utf-8")
        self.catalog(ents)
    def offer(self, mid, name, owned=True):  # a loose-texture Nexus mod; owned: the owner already downloaded its archive
        self.files[mid], self.contents[mid * 10] = [{"fileId": mid * 10, "name": name, "version": "1", "category": "MAIN", "date": NEW}], True
        if owned:
            with zipfile.ZipFile(arc := self.mo2 / f"downloads/{mid}.zip", "w") as z: z.writestr("textures/a.dds", f"new {mid}")
            Path(f"{arc}.meta").write_text(f"[General]\nmodID={mid}\nfileID={mid * 10}\n", encoding="utf-8")
            self.hashes[hashlib.md5(arc.read_bytes()).hexdigest()] = [(mid, mid * 10)]
        return {"modId": mid, "name": name, "endorsements": 90_000, "updatedAt": "2099-01-01", "summary": ""}
    def bears(self):
        self.install(("Better Bears", 9001, OLD), ("Rocks", 9002, NEW))
        self.nodes = lambda q, bear=self.offer(9003, "HD Bears 4K"): [bear] if '"bear"' in q else []
    def discover(self, **kw): return src.discover_renewal_spec(self.ctx, **{"discover": True, **kw})
    def catalogue(self): return {e["name"]: e for e in modops.load_json(self.ctx.catalogue)["entries"]}
    def update(self, **kw):
        vars(self.args).update(kw)
        with contextlib.redirect_stdout(io.StringIO()) as out: return modops.run_update(self.args), out.getvalue()
    def test_p01_forty_calls_on_45_slots_still_resolve_files_and_contents(self):
        self.install(*((f"Base {i}", 8000 + i, NEW) for i in range(45)))
        self.slot_file([{"slot_id": f"s{i}", "category": TEX, "nexus_category": "Models and Textures", "search_terms": [f"term{i}x"], "known_candidates": [{"id": f"b{i}", "modid": 8000 + i}]} for i in range(45)])
        self.nodes = lambda q: [self.offer(7000 + int(m[1]), f"Peer {m[1]}", owned=False)] if (m := re.search(r"term(\d+)x", q)) else []
        for fns in ({}, {"files_fn": self.files.get, "contents_fn": lambda _m, _f: []}):  # batched, then one call per mod
            spec = self.discover(max_calls=40, **fns)
            self.assertEqual((45, True, True), (len({s for s in spec["slots"] if not s.startswith("stale-")}), any(p["contents_known"] for ps in spec["peers"].values() for p in ps), spec["api_calls"] <= 40), fns)
    def test_p02_only_a_known_same_subject_uninstalled_mod_replaces_a_stale_one(self):
        self.bears()
        row = lambda spec: (spec["plan"]["stale-9001"]["decision"], [p["id"] for p in spec["peers"].get("stale-9001", ())])
        self.assertEqual(("UPGRADE_REPLACE", ["nx-9003"]), row(self.discover()))  # control: only the gates below stop the others
        blind = self.discover(contents_fn=lambda _m, _f: None)
        peer, own = blind["peers"]["stale-9001"][0], {"id": "o", "quality_tier": 1, "pin_verified": True}
        self.assertEqual((False, True, ("KEEP_CURRENT", ["nx-9003"])), (peer["contents_known"], peer["pin_verified"], row(blind)))
        self.assertEqual("BLOCKED_UNVERIFIED_SOURCE", size.plan_slot_renewals({"s": {"current": "o", "candidates": [own, peer]}})["s"]["decision"])  # the planner refuses it too
        self.nodes = lambda q, found=[self.offer(9002, "Bears and Rocks 4K"), self.offer(9004, "Dragon Armor 4K")]: found
        self.assertEqual(("KEEP_CURRENT", ["nx-9004"]), row(self.discover()))  # installed Rocks is no peer; the unrelated mod stays advisory
    def test_p03_nexus_md5_promotes_and_a_tampered_or_unknown_archive_rolls_back(self):
        self.bears()
        spec, good, state = self.discover(), self.arc.read_bytes(), lambda: ((self.prof / "modlist.txt").read_bytes(), self.ctx.catalogue.read_bytes(), sorted(p.name for p in self.mods.iterdir()))
        self.hashes, before = {}, state()  # Nexus no longer knows the file: the local .meta alone pins nothing
        self.arc.write_bytes(good + b"evil")
        for sp in (spec, self.discover()):
            res = size.execute_renewal(self.ctx, sp, execute=True)["results"][0]
            self.assertEqual(("QUARANTINED", True, before), (res["status"], "UNVERIFIED_ARCHIVE_REFUSED" in res["reason"], state()), res)
            self.assertEqual([size.QUARANTINE_FILE], [p.name for p in (self.mo2 / "modops/renewal-state").iterdir()])  # no journal or staging left
        self.arc.write_bytes(good)
        self.assertEqual("PROMOTED", size.execute_renewal(self.ctx, spec, execute=True)["results"][0]["status"])
        self.assertEqual((b"new 9003", False, True), ((self.mods / "HD Bears 4K/textures/a.dds").read_bytes(), *(self.catalogue()[n]["enabled"] for n in ("Better Bears", "HD Bears 4K"))))
    def test_p04_host_tier_picks_the_file_and_scores_the_peer(self):
        self.bears()
        self.files[9003] = [{"fileId": i, "name": f"Bears {t}", "version": "1", "category": "MAIN"} for i, t in ((41, "4K PBR"), (12, "1K"), (23, "2K"))]
        for tier, fid in (("1K", 12), ("2K", 23), ("4K", 41)):
            modops.write_json(self.prof / "modops-hardware-report.json", {"recommendations": {"texture_tier": tier}})
            self.assertEqual([fid], [p["fileid"] for p in self.discover()["peers"]["stale-9001"]], tier)
        for hi in ("Rocks 4K", "Rocks 8K", "Rocks 4K PBR", "Rocks 8K PBR"):
            self.assertEqual([-1, 1], [src._peer_tier(3000, hi, src._slots_cfg()["policy"], None, t) - src._peer_tier(3000, "Rocks", src._slots_cfg()["policy"], None, t) for t in ("1K", "4K")], hi)
    def test_p05_disk_dll_guard_and_rotating_scan(self):
        self.bears()
        modops.write_json(self.mods / "Better Bears/SKSE/Plugins/foo.dll", "MZ")
        self.assertEqual((False, "KEEP_CURRENT"), ("dlls" in self.catalogue()["Better Bears"], self.discover()["plan"]["stale-9001"]["decision"]))
        self.install(*((f"Thing{chr(97 + i)} Old", 8100 + i, OLD + i) for i in range(18)))
        scan = lambda write: {k for k in self.discover(write=write)["slots"] if k.startswith("stale-")}
        self.assertEqual((scan(False), False), (scan(False), (self.mo2 / "modops/renewal-scan-state.json").exists()))  # read-only runs never move the cursor
        self.assertEqual({f"stale-{8100 + i}" for i in range(18)}, set().union(*(scan(True) for _ in range(3))))  # 6 a run: three runs sweep all
    def test_p05_upload_dates_persist_only_with_apply(self):
        self.install(("Better Bears", 9001, None))
        self.files[9001], raw = [{"fileId": 90010, "name": "Bears", "version": "1.0", "category": "MAIN", "date": OLD}], self.ctx.catalogue.read_bytes()
        self.assertEqual((0, raw), (self.update(apply=False)[0], self.ctx.catalogue.read_bytes()))
        self.assertEqual((0, OLD), (self.update(apply=True)[0], self.catalogue()["Better Bears"]["file_date_epoch"]))
    def test_p06_update_expands_a_tier_vacancy_only_on_request(self):
        self.install(("Rocks", 9002, NEW))
        with mock.patch.object(size, "profile_size", return_value=2000), mock.patch.object(src, "curate_tier_batch") as curate:
            self.assertEqual((0, 0, 0, 2000, 500), (self.update(apply=True)[0], curate.call_count, self.update(expand=True)[0], curate.call_args.args[1], curate.call_args.kwargs["target_count"]))
    def test_p06_renew_replaces_one_for_one_and_reclaims_only_after_success(self):
        self.bears()
        run, good, state = size.execute_renewal, self.arc.read_bytes(), lambda: sorted(p.name for p in self.mods.iterdir())
        for execute in (lambda *a, **k: self.arc.write_bytes(good + b"x") and run(*a, **k), lambda *a, **k: {"blocked": "SAVE_LOCK", "results": []}):  # corrupted after planning; blocked
            with mock.patch.object(size, "execute_renewal", side_effect=execute): rc, out = self.update(apply=True, renew=True)
            self.assertEqual((1, True, ["Better Bears", "Rocks"]), (rc, "nothing reclaimed" in out, state()), out)
        self.arc.write_bytes(good)
        self.assertEqual([(0, ["Better Bears", "Rocks"]), (0, ["HD Bears 4K", "Rocks"])], [(self.update(apply=a)[0], state()) for a in (False, True)])
        self.assertEqual((state(), ["Better Bears"]), (sorted(n for n, e in self.catalogue().items() if e["enabled"]), modops.load_json(self.prof / "modops-renew-receipt.json")["reclaim"]["reclaimed_mods"]))
    def test_p1_texture_variant_keys_and_8k_fallback(self):
        pick = lambda tier, **v: [c["planned_fileid"] for c in modops.texture_variants([{"name": "M", "fileid": 1, "variants": v}], tier)[0]]
        for key in ("4k (FOMOD)", "4k_fomod", "4k-2k"): self.assertEqual(([4], [2]), tuple(pick(t, **{key: 4, "2k": 2, "8k": 8}) for t in ("4K", "2K")), key)
        self.assertEqual(([8], [2], []), (pick("4K", **{"8k": 8, "2k": 2}), pick("2K", **{"8k": 8, "2k": 2}), pick("1K", **{"8k": 8})))
    def test_p1_complementary_hair_and_new_slots_on_the_real_catalogue(self):
        self.install(("Vanilla hair - Salt and Wind", 45147, OLD))
        self.nodes = lambda q, hair=self.offer(63979, "Vanilla hair remake"): [hair]
        for spec in (self.discover(discover=d, slots_path=REAL) for d in (False, True)):
            self.assertEqual((False, False), ("vanilla-hair-replacer" in spec["slots"], "UPGRADE_REPLACE" in {r["decision"] for r in spec["plan"].values()}))
        (self.prof / "modlist.txt").unlink()  # no modlist: every enabled catalogue row counts as installed
        self.catalog(rows := modops.load_json(ROOT / "config/modlist-catalog.json")["entries"])
        ids, spec, names = [s["slot_id"] for s in src._slots_cfg(REAL)["slots"]], self.discover(discover=False, slots_path=REAL), {e["name"] for e in rows}
        self.assertEqual((set(), len(set(ids))), (NEW_SLOTS - set(ids), len(ids)))
        claims = [c["name"] for s in spec["slots"].values() for c in s["candidates"] if c["name"] in names]
        mine = {c["name"] for s in NEW_SLOTS & set(spec["slots"]) for c in spec["slots"][s]["candidates"]} & names
        self.assertEqual((True, [], []), (len(mine) >= 14, [n for n in mine if claims.count(n) > 1], [s for s in NEW_SLOTS & set(spec["plan"]) if spec["plan"][s]["decision"] == "UPGRADE_REPLACE"]))  # no catalogue row fills two slots or candidates
    def test_p1_same_plugins_are_save_safe_and_doctor_stays_nine_rows(self):
        cand = lambda i, t, *p: {"id": i, "quality_tier": t, "pin_verified": True, "save_safe": False, "plugins": p}
        plan = lambda *p: size.plan_slot_renewals({"s": {"current": "a", "save_locked": True, "candidates": [cand("a", 1, "Bears.esp"), cand("b", 3, *p)]}})["s"]["decision"]
        self.assertEqual(["UPGRADE_REPLACE", "RENEWAL_REQUIRES_NEW_GAME", "RENEWAL_REQUIRES_NEW_GAME"], [plan("bears.ESP"), plan("Other.esp"), plan()])
        modops.write_json(self.prof / "modops-renew-receipt.json", {"results": [{"status": "PROMOTED"}, {"status": "QUARANTINED"}], "reclaim": {"reclaimed_mods": ["Old"]}, "owner_click_needed": [1, 2]})
        self.assertEqual((9, True), (len(lines := audit.doctor_lines(audit.run_doctor(self.ctx, os_audit={"summary": {}}))), "[doctor] renewal: 1/2 promoted, 1 reclaimed, 2 owner clicks" in lines[8]))
    def test_p1_review_guards_subject_dedup_res_dll_and_dir_identity(self):
        self.assertEqual((False, True, True), (size.same_subject("Better Dragons", "Dragon Priest Masks Retexture 4K"), size.same_subject("Better Bears", "HD Bears 4K"), size.same_subject("Old Textures", "Shiny Textures")))
        dup = {"id": "nx-9999", "modid": 9999, "quality_tier": 4, "pin_verified": True, "save_safe": True}
        plan = size.plan_slot_renewals({"s1": {"current": "a", "candidates": [{"id": "a", "quality_tier": 1, "pin_verified": True}, dup]}, "s2": {"current": "b", "candidates": [{"id": "b", "quality_tier": 1, "pin_verified": True}, dup]}})
        self.assertEqual(("UPGRADE_REPLACE", "KEEP_CURRENT"), (plan["s1"]["decision"], plan["s2"]["decision"]))
        self.assertEqual((False, False, False, True), (size.res_fits("1K", "Old", "HD 4K"), size.res_fits("2K", "Old", "HD 8K"), size.res_fits("4K", "Old 4K", "HD 2K"), size.res_fits("4K", "Old 2K", "HD 4K")))
        self.bears()
        self.assertEqual("KEEP_CURRENT", self.discover(contents_fn=lambda _m, _f: ["SKSE/Plugins/evil.dll"])["plan"]["stale-9001"]["decision"])
        hijack = self.mods / "HD Bears 4K"
        hijack.mkdir()
        cand = {"id": "nx-9003", "name": "HD Bears 4K", "modid": 9003, "fileid": 90030}
        self.assertFalse(size.dir_matches_cand(hijack, cand))
        (hijack / "meta.ini").write_text("[General]\nmodID=9003\nfileID=90030\n", encoding="utf-8")
        self.assertTrue(size.dir_matches_cand(hijack, cand))
        with mock.patch.object(modops, "nexus_query", side_effect=modops.ModopsError("rate limited")), mock.patch.object(modops, "github_latest", side_effect=modops.ModopsError("rate limited")):
            modops.write_json(tp := self.mo2 / "modops/tool-updates.json", {"updates": [{"name": "PGPatcher"}]})
            self.assertEqual((0, ["PGPatcher"]), (self.update(apply=False, renew=True, include_tools=True)[0], [u["name"] for u in modops.load_json(tp)["updates"]]))
    def test_r4_glued_and_pixel_resolutions_respect_the_host_ceiling(self):
        for tex, name, ok in (("2K", "4KTextures", False), ("2K", "Rocks4KParallax", False), ("2K", "Rocks 4096", False), ("2K", "14Kills", True), ("2K", "4 Kings", True), ("2K", "Rocks 2K", True), ("4K", "16K Dragon", False)):
            with self.subTest(tex=tex, name=name): self.assertIs(ok, size.res_fits(tex, "Rocks", name))
    def test_g8_promotion_keeps_slots_and_puts_masters_before_esps(self):
        for old, new, want in (("Old.esp", "OLD.esp", "A.esm Old.esp Z.esp"), ("Old.esp", "New.esp", "A.esm Z.esp New.esp"), ("Old.esm", "New.esm", "A.esm New.esm Z.esp"), ("Old.esp", "New.esl", "A.esm New.esl Z.esp"), ("Old.esp", "Z.esp", "A.esm Z.esp")):
            for fn, pfx in (("plugins.txt", "*"), ("loadorder.txt", "")): put(self.prof / fn, "".join(f"{pfx}{n}\n" for n in ("A.esm", old, "Z.esp")))
            put(self.prof / "modlist.txt", "+Top\n+Old\n+Base\n")
            size._promote_profile_files(self.prof, ["Old"], ["New"], [old], [new])
            read = lambda fn: (self.prof / fn).read_text(encoding="utf-8").split()
            with self.subTest(old=old, new=new): self.assertEqual((["*" + n for n in want.split()], want.split(), "+Top +New -Old +Base".split()), tuple(map(read, ("plugins.txt", "loadorder.txt", "modlist.txt"))))
    def test_plugin_masters_decode_utf8_then_cp1252(self):
        body = b"".join(b"MAST" + (len(r) + 1).to_bytes(2, "little") + r + b"\0" for r in ("\u5929\u969b.esm".encode(), "Caf\u00e9.esm".encode("cp1252"), b"Skyrim.esm"))
        self.assertEqual(["\u5929\u969b.esm", "Caf\u00e9.esm", "Skyrim.esm"], modops.plugin_masters(put(self.base / "m.esp", b"TES4" + len(body).to_bytes(4, "little") + bytes(16) + body)))
    def test_audit2_curation_skips_tools_blocked_and_cross_source_duplicates(self):
        real = src._slots_cfg(REAL)
        modops.write_json(self.slots, {**real, "slots": [], "tier_expansion_categories": [{"nexus_category": "Alpha", "category": "Core", "quota": 1}]})
        self.catalog([self.entry("Shared Thing", kind="github", repo="auth/SharedThing"), self.entry("Nexus Owned", modid=77, fileid=770)])
        names = ["OpenShield", "WireClaw", "MO2Plugin Sorter", "MO2 Plugin Sorter", "OneClickPowerAttack", "One Click Power Attack", "SharedThing", "Good Mod"]
        pages = iter([[{"modId": 5000 + i, "name": n, "summary": "SE", "version": "1.0"} for i, n in enumerate(names)]])
        repos = ("auth/OpenShield", "auth/wireclaw", "auth/MO2Plugin-Sorter", "auth/OneClickPowerAttack", "auth/NexusOwned", "auth/GoodRepo")
        glob = put(self.base / "global.json", json.dumps({"schema": "modops.global-sources.v1", "curated_entries": [{"name": r.split("/")[1], "kind": "github", "repo": r, "category": "Core", "plugins": []} for r in repos]}))
        rep = src.curate_tier_batch(self.ctx, 2000, target_count=20, max_calls=9, slots_path=self.slots, global_sources_path=glob, github_fn=github_release, author_repos_fn=lambda _a: [],
                                    query_fn=lambda *_a: {"mods": {"nodes": next(pages, [])}}, files_fn=lambda m: [{"fileId": m, "name": "Main", "version": "1", "category": "MAIN"}], contents_fn=lambda _m, _f: [])
        self.assertEqual(["Good Mod", "GoodRepo"], sorted(e["name"] for e in rep["entries"]))
    def test_audit2_light_plugins_need_a_positive_statement(self):
        for file, summary, light in (("Main ESPFE", "", True), ("Main ESL-flagged", "", True), ("Main", "This mod is ESL flagged.", True), ("Main", "Flagged as ESL", True), ("Main (not ESL)", "", False), ("Main", "not ESL flagged", False), ("Main", "An ESL version is available", False)):
            with self.subTest(file=file, summary=summary): self.assertIs(light, src._is_light({"name": "Mod", "file_name": file, "summary": summary, "plugins": ["A.esp"]}))
