from pathlib import Path
from unittest import mock
import contextlib, json, os, re, struct, unittest
from fixture import FakeMO2, ROOT, put, quiet
from _helpers import group, plugin_bytes, record
import modops, modops_hardware as hw, modops_size as size, modops_sources as src, modops_translate as tr
# Every slot modid was checked against live Nexus GraphQL (gameId 1704); ids in the catalogue match it too.
LIVE_NEXUS_SE = set(map(int, (
    "21085 69980 120075 24858 76649 21294 59596 59818 33746 92109 3038 60033 30872 57339 17230 34705 86492 62775 51614 "
    "45147 63979 72347 12604 68518 42161 1988 74484 191684 117052 56956 105799 77779 36869 55728 60805 173 645 701 2154 "
    "2347 2424 11278 21654 25395 29885 32444 43158 50961 57976 63604 78992 80343 97536 106441 106659 141990 145439 192113 "
    "2182 2296 3479 6289 6824 9074 9121 11052 12125 20272 21954 22069 24791 26293 27839 29842 30191 33788 37061 37792 "
    "40102 41028 42731 44899 46000 47541 56235 56520 65274 65402 77947 84735 89775 100985 121336 122291 125349 139375 143767 "
    "198 266 659 1429 2017 2650 4703 5063 5870 8834 9519 12029 14365 15257 16185 19116 20517 22671 26686 29407 30174 32117 "
    "33261 33411 34549 37085 37737 39359 41252 43532 45249 46311 46546 49490 51073 52130 52313 54099 56361 57138 70478 76567 "
    "77530 83330 83340 87085 93212 93962 96876 97345 119571 135489 141818 152196 167380 193447 194402 68656 189511 189534"
).split()))
SHA, jd, jl, jls = "ab" * 32, json.dumps, (lambda p: json.loads(p.read_text("utf-8"))), json.loads
REL = {"tag_name": "v7.4.0", "assets": [{"name": "po3_SPID-7.4.0.7z", "digest": "sha256:" + SHA,
       "browser_download_url": "https://github.com/powerof3/Spell-Perk-Item-Distributor/releases/download/v7.4.0/po3_SPID-7.4.0.7z"}]}

class RenewalSlots(unittest.TestCase):
    def test_twenty_plus_real_slots_with_valid_supersession(self):
        eq, ok, cfg = self.assertEqual, self.assertTrue, src._slots_cfg()
        cands = [c for sl in cfg["slots"] for c in sl["known_candidates"]]
        mids = [c["modid"] for c in cands if "modid" in c]
        eq((True, len(cfg["slots"]), len(cands), len(mids)),
           (len(cfg["slots"]) >= 20, len({sl["slot_id"] for sl in cfg["slots"]}), len({c["id"] for c in cands}), len(set(mids))))
        for sl in cfg["slots"]:
            ids = {c["id"] for c in sl["known_candidates"]}
            eq([], [(c["id"], t) for c in sl["known_candidates"] for t in c.get("supersedes", ()) if t not in ids or t == c["id"]])
        edges = {c["id"]: c.get("supersedes", ()) for c in cands}
        acyclic = lambda n, p=(): n not in p and all(acyclic(t, p + (n,)) for t in edges.get(n, ()))
        cat = {e["modid"]: e for e in jls((ROOT / "config/modlist-catalog.json").read_text("utf-8-sig"))["entries"] if e.get("modid")}
        chains = {c["id"]: c.get("supersedes") for c in cands}
        ok(all(acyclic(n) for n in edges) and not (set(mids) - LIVE_NEXUS_SE) and sum(c.get("modid") in cat for c in cands) >= 20
           and {"term": "SPID"}.items() <= next(r for r in cfg["tier_expansion_categories"] if r.get("term") == "SPID").items())
        eq((["quickloot-re-21085", "quickloot-ee-69980"], ["consoleutil-24858"], None, "1 Fixes, engine and SKSE frameworks"),
           (chains["quickloot-ie-120075"], chains["consoleutil-ng-76649"], chains["cno-ae-191684"],
            next(sl["category"] for sl in cfg["slots"] if sl["slot_id"] == "base-object-swapper")))

class ExclusiveGroupPeers(FakeMO2, unittest.TestCase):
    def test_higher_tier_curated_group_peer_becomes_a_candidate(self):
        E, slots = self.entry, put(self.base / "slots.json",
            '{"schema":"modops.renewal-slots.v1","tier_expansion_categories":[],'
            '"slots":[{"slot_id":"x","category":"Core","known_candidates":[{"id":"nem","modid":60033,"name":"Nemesis","quality_tier":3}]}]}')
        self.catalog([E("FNIS", modid=3038), E("Nemesis", modid=60033, enabled=False), E("Other Engine", modid=777, enabled=False, quality_tier=None),
                      E("Retired Engine", modid=888, enabled=False, quality_tier=5, superseded_by=["FNIS"]),
                      E("Twin", modid=0, enabled=False, quality_tier=4), E("twin", modid=0, enabled=False, quality_tier=4)])
        self.ctx.rules = jls('{"exclusive_groups":[{"group":"behaviour-engine","modids":[3038,60033,777,888],"mod_names":["Twin"]}]}')
        cands = src.discover_renewal_spec(self.ctx, slots_path=slots)["slots"]["exclusive-behaviour-engine"]["candidates"]
        self.assertEqual([("inst-3038", 1), ("cat-60033", 3), ("cat-twin", 4)], [(c["id"], c["quality_tier"]) for c in cands])

class ReclaimRetired(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        E, mods, self.dl = self.entry, self.mo2 / "mods", self.mo2 / "downloads"
        put(self.ctx.profile_dir / "modlist.txt", "+Keep\n-Old\n+Enabled\n+Sub\n")
        put(self.mo2 / "profiles/Backup/modlist.txt", "+OtherProf\n")
        for name, arc in jls('[["Old","Old Shared, v1.7z"],["Old2","Keep.7z"],["Old3","Pinned.7z"],["Old4","Fomod.7z"],["Keep","Keep.7z"],'
                             '["Sub","Fomod.7z"],["Enabled",""],["Referenced",""],["Staged",""],["OtherProf",""]]'):
            put(mods / name / "textures/a.dds", b"x" * 1000)
            val = f'"{self.dl / arc}"' if "," in arc else str(self.dl / arc) if arc else ""
            put(mods / name / "meta.ini", f"[General]\ninstallationFile={val}\n")
        for arc in ("Old Shared, v1.7z", "Keep.7z", "Pinned.7z", "Fomod.7z"):
            put(self.dl / arc, b"a" * 500)
            put(self.dl / (arc + ".meta"), "[General]\n")
        self.catalog([E("Keep", archive="Keep.7z"), E("Referenced"), E("Fresh", file_name="Pinned.7z"), E("Staged", enabled=False),
                      E("Old", enabled=False, superseded_by=["Keep"], archive="Old Shared, v1.7z")])
        self.names = "Old Old2 Old3 Old4 Enabled OtherProf Referenced Staged ..\\Keep Missing".split()
    def test_dry_run_reports_without_deleting_and_refuses_unsafe(self):
        rep = size.reclaim_retired_mods(self.ctx, self.names)
        self.assertEqual(({"Old": str(self.dl / "Old Shared, v1.7z"), "Old2": None, "Old3": None, "Old4": None}, jls(
            '{"Enabled":"ENABLED_IN_MODLIST","OtherProf":"ENABLED_IN_MODLIST","Referenced":"REFERENCED_BY_CATALOGUE",'
            '"Staged":"REFERENCED_BY_CATALOGUE","..\\\\Keep":"UNSAFE_NAME","Missing":"NOT_A_PLAIN_DIR"}'), (None, 0, [])),
            ({r["mod"]: r["archive"] for r in rep["candidates"]}, {r["mod"]: r["reason"] for r in rep["refused"]},
             (rep["snapshot"], rep["freed_bytes"], rep["reclaimed_mods"])))
        self.assertTrue((self.mo2 / "mods/Old").is_dir() and (self.dl / "Old Shared, v1.7z").is_file())
    def test_execute_guards_then_snapshots_then_removes_dirs_and_archive(self):
        seen, md, dl = [], self.mo2 / "mods", self.dl
        with mock.patch.object(modops, "require_owned_profile", lambda ctx: seen.append("owned")), \
                mock.patch("modops_tool_engine.require_idle", lambda task: seen.append("idle")):
            rep = size.reclaim_retired_mods(self.ctx, self.names, dry_run=False, snapshot_fn=lambda: seen.append((md / "Old").is_dir()) or "SNAP")
        self.assertEqual((["owned", "idle", True], "SNAP", ["Old", "Old2", "Old3", "Old4"], ["Old Shared, v1.7z"],
                          sum(r["bytes"] + r["archive_bytes"] for r in rep["candidates"])),
                         (seen, rep["snapshot"], rep["reclaimed_mods"], rep["reclaimed_archives"], rep["freed_bytes"]))
        self.assertTrue(not any(p.exists() for p in (md / "Old", dl / "Old Shared, v1.7z", dl / "Old Shared, v1.7z.meta"))
                        and all((md / n).is_dir() for n in "Keep Enabled Referenced Sub".split())
                        and all((dl / a).is_file() for a in "Keep.7z Pinned.7z Fomod.7z".split()))
    def test_busy_or_foreign_profile_deletes_nothing(self):
        for target in ("modops.require_owned_profile", "modops_tool_engine.require_idle"):
            with self.subTest(target), mock.patch.object(modops, "require_owned_profile"), mock.patch(target, side_effect=modops.ModopsError("busy")):
                with self.assertRaises(modops.ModopsError): size.reclaim_retired_mods(self.ctx, ["Old"], dry_run=False, snapshot_fn=self.fail)
            self.assertTrue((self.mo2 / "mods/Old").is_dir() and (self.dl / "Old Shared, v1.7z").is_file())
    @unittest.skipUnless(os.name == "nt", "NTFS junction")
    def test_junction_is_never_followed_even_nested(self):
        import _winapi
        outside = put(self.base / "outside/keep.txt", "x").parent
        _winapi.CreateJunction(str(outside), str(self.mo2 / "mods/Junction"))
        (deep := self.mo2 / "mods/Nested/a/b").mkdir(parents=True)
        _winapi.CreateJunction(str(outside), str(deep / "link"))
        rep = size.reclaim_retired_mods(self.ctx, ["Junction", "Nested"], dry_run=False, snapshot_fn=self.fail)
        self.assertEqual(jls('[{"mod":"Junction","reason":"NOT_A_PLAIN_DIR"},{"mod":"Nested","reason":"CONTAINS_REPARSE_POINT"}]'), rep["refused"])
        self.assertTrue((outside / "keep.txt").is_file() and (deep / "link").exists())

class RenewPrune(FakeMO2, unittest.TestCase):
    def test_execute_prune_reclaims_only_rows_whose_replacement_is_enabled_and_keeps_the_receipt(self):
        E, prof, mp = self.entry, self.ctx.profile_dir, mock.patch.object
        put(prof / "modlist.txt", "+Keep\n-Old\n")
        self.catalog([E("Keep"), E("Old", enabled=False, superseded_by=["Keep"]), E("Gone", enabled=False, superseded_by=["NotInstalled"])])
        spec = put(self.base / "spec.json", "{}")
        argv = ["renew", "--spec", str(spec), "--execute", "--prune-retired", "--mo2", str(self.mo2), "--profile", "Smoke",
                "--catalog", str(self.base / "catalog.json")]
        for executed, results, dry in ((False, [], False), (True, [{"status": "QUARANTINED"}], True)):
            reclaim = mock.Mock(return_value={"dry_run": dry, "snapshot": "SNAP"})
            with self.subTest(results), mp(size, "execute_renewal", return_value={"executed": executed, "results": results}), \
                    mp(size, "reclaim_retired_mods", reclaim): rc = quiet(modops.main, argv)
            self.assertEqual((int(dry), ["Old"], dry, {"dry_run": dry, "snapshot": "SNAP"}),
                             (rc, reclaim.call_args.args[1], reclaim.call_args.kwargs["dry_run"], jl(prof / "modops-renew-receipt.json")["reclaim"]))

class CurateScale(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True)
        self.catalog([self.entry("BaseMod", modid=10, fileid=100)])
        self.slots, self.files_calls, self.queries = self.base / "slots.json", [], []
        self.cfg(("Alpha", 30), ("Beta", 10), ("Gamma", 10))
    def cfg(self, *cats):
        put(self.slots, jd({"schema": "modops.renewal-slots.v1", "slots": [], "exclude_patterns": [],
                            "tier_expansion_categories": [{"nexus_category": c, "category": "Core", "quota": q} for c, q in cats]}))
    def query(self, q, _v=None):
        self.queries.append(q)
        self.assertEqual((0, q.count("{")), (q.count("{{"), q.count("}")))
        cat = re.search(r'categoryName: \[\{ value: "(\w+)"', q)[1]
        off, n = int((re.search(r"offset: (\d+)", q) or [0, 0])[1]), int(re.search(r"count: (\d+)", q)[1])
        base = {"Alpha": 100000, "Beta": 200000, "Gamma": 300000}.get(cat) or 400000 + 1000 * int(cat[1:])
        return {"mods": {"nodes": [{"modId": base + off + i, "name": f"{cat} Mod {off + i}", "summary": "SE", "version": "1.0"} for i in range(n)]}}
    def run_curate(self, **kw):
        files = lambda m: self.files_calls.append(m) or [{"fileId": m * 10, "name": f"F{m}.7z", "category": "MAIN", "version": "1.0", "date": 1700000000}]
        args = {"target_count": 8, "max_calls": 40, "query_fn": self.query, "files_fn": files,
                "contents_fn": lambda m, f: [f"M{m}.esl"], "slots_path": self.slots, "github_fn": lambda r: {}, **kw}
        return src.curate_tier_batch(self.ctx, kw.pop("tier", 2000), **{k: v for k, v in args.items() if k != "tier"})
    def test_quota_rotation_and_resumable_cache(self):
        cache = self.base / "cur.cache.json"
        first = self.run_curate(cache_path=cache)
        self.files_calls.clear()
        again = self.run_curate(cache_path=cache)
        self.assertEqual((jls('{"Alpha":5,"Beta":2,"Gamma":1}'), jls('{"Alpha":10,"Beta":3,"Gamma":3}'),
                          0, [], [e["modid"] for e in first["entries"]], True),
                         (first["by_category"], jl(cache)["offsets"], again["api_calls"], self.files_calls,
                          [e["modid"] for e in again["entries"]], all("offset" not in q for q in self.queries[:3])))
    def test_bare_dry_run_writes_nothing_and_tier_ladder(self):
        before = sorted(self.base.rglob("*"))
        self.assertEqual([(t, None) for t in (2000, 2500, 3000)] + [before],
                         [(r["target_tier"], r["cache_file"]) for t in (2000, 2500, 3000) for r in (self.run_curate(tier=t),)] + [sorted(self.base.rglob("*"))])
        with self.assertRaisesRegex(ValueError, "target_tier"): self.run_curate(tier=1500)
    def test_max_calls_lifts_the_tier1_cap(self):
        self.cfg(*[(f"C{i}", 1) for i in range(70)])
        rep = self.run_curate(target_count=40, max_calls=200)
        with mock.patch.object(src, "curate_tier_batch", return_value={"applied": False}) as cur:
            quiet(modops.main, ["tier-expand", "--curate", "--max-calls", "200", "--cache", str(self.base / "c.json"),
                                "--mo2", str(self.mo2), "--profile", "Smoke", "--catalog", str(self.base / "catalog.json")])
        self.assertEqual((True, 200, str(self.base / "c.json")),
                         (src.TIER_1_CALL_CAP < rep["api_calls"] <= 200, cur.call_args.kwargs["max_calls"], cur.call_args.kwargs["cache_path"]))
    def test_resume_pages_on_and_stops_at_exhausted_categories(self):
        cache, rc = self.base / "cur.cache.json", self.run_curate
        cat = lambda q: re.search(r'categoryName: \[\{ value: "(\w+)"', q)[1]
        gamma_end = lambda q, v=None: self.queries.append(q) or {"mods": {"nodes": []}} if '"Gamma"' in q and "offset:" in q else self.query(q, v)
        rc(cache_path=cache)
        rc(cache_path=cache, target_count=20, query_fn=gamma_end)
        doc, q3 = jl(cache), {cat(q): int(re.search(r"offset: (\d+)", q)[1]) for q in self.queries[3:]}
        self.queries.clear()
        rc(cache_path=cache, target_count=40, query_fn=gamma_end)
        self.assertEqual((jls('{"Alpha":10,"Beta":3,"Gamma":3}'), ["Gamma"], 3, True, ["Alpha", "Beta"]),
                         (q3, doc["exhausted"], doc["offsets"]["Gamma"], doc["offsets"]["Alpha"] > 10, sorted(map(cat, self.queries))))
    def test_corrupt_cache_rows_and_negative_offsets_are_dropped(self):
        cache, row = self.base / "cur.cache.json", jls('{"name":"X","summary":"SE","category":"Core","nexus_category":"Alpha","rank":0.0}')
        for bad in ({"schema": src.CURATE_CACHE, "mods": [], "offsets": {}},
                    {"schema": src.CURATE_CACHE, "mods": {"abc": row, "-5": row, "7": {**row, "name": 3}, "8": {**row, "fileid": 1}},
                     "offsets": {"Alpha": -5, "Beta": "x"}, "exhausted": "Gamma"}):
            put(cache, jd(bad))
            self.queries.clear()
            rep = self.run_curate(cache_path=cache)
            self.assertEqual((jls('{"Alpha":5,"Beta":2,"Gamma":1}'), [], set()),
                             (rep["by_category"], [q for q in self.queries if "offset:" in q and "categoryName" in q],
                              {"abc", "-5", "7", "8"} & set(jl(cache)["mods"])))
    def test_poisoned_cached_pin_never_auto_downloads(self):
        cache, mid = self.base / "cur.cache.json", 555
        poison = {**jls('{"repo":"evil/x","tag":"9.9","archive":"x.7z"}'), "url": f"https://www.nexusmods.com/skyrimspecialedition/mods/{mid}", "sha256": SHA}
        put(cache, jd({"schema": src.CURATE_CACHE, "offsets": {}, "mods": {str(mid): {**jls(
            '{"name":"Poisoned","summary":"SE","category":"Core","nexus_category":"Alpha","rank":0.0,'
            '"fileid":5550,"file_name":"P.7z","has_contents":true,"plugins":["P.esl"],"dlls":false}'), "preferred_source": poison}}}))
        e0 = self.run_curate(cache_path=cache, target_count=1)["entries"][0]
        self.assertEqual((mid, "nexus", None, False),
                         (e0["modid"], e0["kind"], e0.get("auto_download"), "preferred_source" in jl(cache)["mods"][str(mid)]))
    def test_max_calls_bounds_and_short_budget(self):
        for bad in (0, -1, src.CURATE_CALL_MAX + 1):
            with self.assertRaisesRegex(ValueError, "max_calls"): self.run_curate(max_calls=bad)
        rep = self.run_curate(max_calls=3)
        self.assertEqual(((3, 3, "INSUFFICIENT_CALL_BUDGET"), "OK"),
                         ((rep["api_calls"], rep["effective_max_calls"], rep["call_budget"]), self.run_curate()["call_budget"]))
    def test_pinned_mirror_is_auto_and_leaves_the_click_card(self):
        self.cfg(("Alpha", 1))
        q = lambda qs, _v=None: jls('{"mods":{"nodes":[{"modId":36869,"name":"Spell Perk Item Distributor","summary":"SE","version":"7.3.3"}]}}')
        e0 = (rep := self.run_curate(target_count=1, query_fn=q, github_fn=lambda r: REL))["entries"][0]
        self.assertEqual(("github", True, SHA, 0), (e0["kind"], e0["auto_download"], e0["sha256"], rep["click_count"]))

def esp(new_ids, masters=("Skyrim.esm",), kind="MISC", flags=0, hedr=1.7):
    data = plugin_bytes([group(kind, b"".join(record(kind, fid, []) for fid in new_ids))], masters=masters).replace(struct.pack("<f", 1.7), struct.pack("<f", hedr), 1)
    return data[:8] + struct.pack("<I", flags) + data[12:]

LIVE_DESC = Path(os.environ.get("MODOPS_LIVE_MO2", "")) if os.environ.get("MODOPS_LIVE_MO2") else Path("__none__")

class DescIniDictionary(unittest.TestCase):
    def test_every_new_desc_entry_is_clean_taiwan_cht(self):
        entries = jl(ROOT / "config/cht-dictionary.json")["entries"]
        rows = {k: entries[k] for k in jl(ROOT / "tests/fixtures/m5c-desc-keys.json")}
        usable, rejected = tr.usable_dictionary(rows)
        tags = lambda t: re.findall(r"</?font[^>]*>", t)
        out, changed = tr.translate_desc_ini("".join(f"0x{i:X}~Test.esp|{k}|1\n" for i, k in enumerate(rows, 1)), usable)
        self.assertEqual((193, [], {}, {}, [], None, len(rows), []),
                         (len(rows), rejected, {k: (v, usable[k]) for k, v in rows.items() if usable[k] != v},
                          {k: p for k, v in rows.items() if (p := tr.batch_problems(k, v))},
                          [k for k, v in rows.items() if re.search(r"[\r\n|]", k + v) or tr.classify(v) != "CHT" or tags(k) != tags(v)],
                          re.search("亞曆德|邊塞領|軟腳蝦」奧拉瓦", jd(entries, ensure_ascii=False)),
                          len(changed), [r["text"] for r in tr.parse_desc_ini(out) if r.get("text") and tr.classify_source(r["text"]) == "EN"]))
    @unittest.skipUnless(
        os.environ.get("MODOPS_LIVE_TESTS") == "1" and (LIVE_DESC / "profiles/ModOps-Main/modlist.txt").is_file(),
        "live ModOps-Main (MODOPS_LIVE_TESTS=1)",
    )
    def test_live_desc_files_leave_no_english(self):
        from modops_vfs_engine import ordered_mods
        usable, _ = tr.usable_dictionary(jl(ROOT / "config/cht-dictionary.json")["entries"])
        roots = [LIVE_DESC / "mods" / m for m in ordered_mods(LIVE_DESC / "profiles/ModOps-Main")] + [LIVE_DESC / "overwrite"]
        win = {p.name.casefold(): p for r in roots for p in r.glob("*_DESC.ini")}
        left = {n: [r["text"] for r in tr.parse_desc_ini(tr.translate_desc_ini(tr._decode_data(p.read_bytes()), usable)[0])
                    if r.get("text") and tr.classify_source(r["text"]) == "EN"] for n, p in win.items()}
        self.assertTrue(len(win) >= 7 and not {n: t for n, t in left.items() if t})

class M5bCarbonP3(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "winreg")
    def test_zero_length_reg_binary_reads_as_bytes_and_audits_unknown(self):
        import winreg
        with mock.patch.object(winreg, "OpenKey", return_value=contextlib.nullcontext()), \
                mock.patch.object(winreg, "QueryValueEx", return_value=(None, winreg.REG_BINARY)):
            self.assertEqual(b"", hw._reg_read("HKCU", r"Software\x", "v"))
        row = hw.audit_os_optimization(None, runner=lambda cmd: mock.Mock(returncode=1, stdout=b"", stderr=b""),
                                       reg_reader=lambda h, k, n: b"" if n == "AutoGameModeEnabled" else None, cache_dirs=[])["checks"]["game_mode"]
        self.assertEqual(("UNKNOWN", None), (row["status"], row["current"]))
