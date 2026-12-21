"""M5-C: 20+ renewal slots, retired-mod reclaim, resumable multi-category curation, read-only compact-esl audit, *_DESC.ini CHT, M5-B P3."""
from pathlib import Path
from unittest import mock
import contextlib, io, json, os, re, struct, sys, unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2, ROOT
from _helpers import group, plugin_bytes, record

import modops, modops_audit, modops_hardware as hw, modops_size as size, modops_sources as src, modops_translate as tr

# Every slot modid was checked against live Nexus GraphQL (gameId 1704) on 2026-12-12; ids in the catalogue match it too.
LIVE_NEXUS_SE = {21085, 69980, 120075, 24858, 76649, 21294, 59596, 59818, 33746, 92109, 3038, 60033, 30872, 57339, 17230, 34705, 86492, 62775, 51614,
                 45147, 63979, 72347, 12604, 68518, 42161, 1988, 74484, 191684, 117052, 56956, 105799, 77779, 36869, 55728, 60805,
                 173, 645, 701, 2154, 2347, 2424, 11278, 21654, 25395, 29885, 32444, 43158, 50961, 57976, 78992, 80343, 97536, 106441, 106659, 192113}
SHA = "ab" * 32
REL = {"tag_name": "v7.4.0", "assets": [{"name": "po3_SPID-7.4.0.7z", "digest": "sha256:" + SHA,
       "browser_download_url": "https://github.com/powerof3/Spell-Perk-Item-Distributor/releases/download/v7.4.0/po3_SPID-7.4.0.7z"}]}

class RenewalSlots(unittest.TestCase):
    def test_twenty_plus_real_slots_with_valid_supersession(self):
        cfg = src._slots_cfg()
        cands = [c for sl in cfg["slots"] for c in sl["known_candidates"]]
        self.assertGreaterEqual(len(cfg["slots"]), 20)
        self.assertEqual(len(cfg["slots"]), len({sl["slot_id"] for sl in cfg["slots"]}))
        self.assertEqual(len(cands), len({c["id"] for c in cands}))
        mids = [c["modid"] for c in cands if "modid" in c]
        self.assertEqual(len(mids), len(set(mids)))  # one modid, one slot
        for sl in cfg["slots"]:
            ids = {c["id"] for c in sl["known_candidates"]}
            self.assertEqual([], [(c["id"], t) for c in sl["known_candidates"] for t in c.get("supersedes", ()) if t not in ids or t == c["id"]])
        edges, state = {c["id"]: c.get("supersedes", ()) for c in cands}, {}
        def acyclic(n):  # depth-first: a grey node met again closes a cycle such as A -> B -> A
            if state.get(n) == 1: return False
            if state.get(n) == 2: return True
            state[n] = 1
            ok = all(acyclic(t) for t in edges.get(n, ()))
            state[n] = 2
            return ok
        self.assertTrue(all(acyclic(n) for n in edges))
        self.assertEqual(set(), set(mids) - LIVE_NEXUS_SE)
        cat = {e["modid"]: e for e in json.loads((ROOT / "config" / "modlist-catalog.json").read_text(encoding="utf-8-sig"))["entries"] if e.get("modid")}
        self.assertGreaterEqual(sum(c.get("modid") in cat for c in cands), 20)  # installed generations are pinned in the catalogue
        chains = {c["id"]: c.get("supersedes") for c in cands}
        self.assertEqual(["quickloot-re-21085", "quickloot-ee-69980"], chains["quickloot-ie-120075"])
        self.assertEqual(["consoleutil-24858"], chains["consoleutil-ng-76649"])
        self.assertIsNone(chains["cno-ae-191684"])  # live 191684 ships DLL/ESP/MCM only, no SWF: a patch, never a replacement for 74484
        self.assertEqual("1 Fixes, engine and SKSE frameworks", next(sl["category"] for sl in cfg["slots"] if sl["slot_id"] == "base-object-swapper"))
        self.assertTrue({"term": "SPID"}.items() <= next(r for r in cfg["tier_expansion_categories"] if r.get("term") == "SPID").items())

class ExclusiveGroupPeers(FakeMO2, unittest.TestCase):
    def test_higher_tier_curated_group_peer_becomes_a_candidate(self):
        slots = self.base / "slots.json"
        slots.write_text(json.dumps({"schema": "modops.renewal-slots.v1", "tier_expansion_categories": [], "slots": [
            {"slot_id": "x", "category": "Core", "known_candidates": [{"id": "nem", "modid": 60033, "name": "Nemesis", "quality_tier": 3}]}]}), encoding="utf-8")
        self.catalog([self.entry("FNIS", modid=3038), self.entry("Nemesis", modid=60033, enabled=False), self.entry("Other Engine", modid=777, enabled=False, quality_tier=None),
                      self.entry("Retired Engine", modid=888, enabled=False, quality_tier=5, superseded_by=["FNIS"]),
                      self.entry("Twin", modid=0, enabled=False, quality_tier=4), self.entry("twin", modid=0, enabled=False, quality_tier=4)])
        self.ctx.rules = {"exclusive_groups": [{"group": "behaviour-engine", "modids": [3038, 60033, 777, 888], "mod_names": ["Twin"]}]}
        spec = src.discover_renewal_spec(self.ctx, slots_path=slots)  # quality_tier null counts as 1, no TypeError
        cands = spec["slots"]["exclusive-behaviour-engine"]["candidates"]
        self.assertEqual([("inst-3038", 1), ("cat-60033", 3), ("cat-twin", 4)], [(c["id"], c["quality_tier"]) for c in cands])  # retired 888 never returns

class ReclaimRetired(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        (prof := self.ctx.profile_dir).mkdir(parents=True)
        (prof / "modlist.txt").write_text("+Keep\n-Old\n+Enabled\n+Sub\n", encoding="utf-8")
        (other := self.mo2 / "profiles" / "Backup").mkdir()
        (other / "modlist.txt").write_text("+OtherProf\n", encoding="utf-8")
        mods, self.dl = self.mo2 / "mods", self.mo2 / "downloads"
        for name, arc in (("Old", "Old Shared, v1.7z"), ("Old2", "Keep.7z"), ("Old3", "Pinned.7z"), ("Old4", "Fomod.7z"), ("Keep", "Keep.7z"), ("Sub", "Fomod.7z"),
                          ("Enabled", ""), ("Referenced", ""), ("Staged", ""), ("OtherProf", "")):
            (mods / name / "textures").mkdir(parents=True)
            (mods / name / "textures" / "a.dds").write_bytes(b"x" * 1000)
            val = f'"{self.dl / arc}"' if "," in arc else str(self.dl / arc) if arc else ""  # Qt quotes a value with a space or comma
            (mods / name / "meta.ini").write_text(f"[General]\ninstallationFile={val}\n", encoding="utf-8")
        for arc in ("Old Shared, v1.7z", "Keep.7z", "Pinned.7z", "Fomod.7z"):
            (self.dl / arc).write_bytes(b"a" * 500)
            (self.dl / (arc + ".meta")).write_text("[General]\n", encoding="utf-8")
        self.catalog([self.entry("Keep", archive="Keep.7z"), self.entry("Referenced"), self.entry("Fresh", file_name="Pinned.7z"), self.entry("Staged", enabled=False),
                      self.entry("Old", enabled=False, superseded_by=["Keep"], archive="Old Shared, v1.7z")])
        self.names = ["Old", "Old2", "Old3", "Old4", "Enabled", "OtherProf", "Referenced", "Staged", "..\\Keep", "Missing"]

    def test_dry_run_reports_without_deleting_and_refuses_unsafe(self):
        rep = size.reclaim_retired_mods(self.ctx, self.names)
        self.assertEqual({"Old": str(self.dl / "Old Shared, v1.7z"), "Old2": None, "Old3": None, "Old4": None}, {r["mod"]: r["archive"] for r in rep["candidates"]})
        self.assertEqual({"Enabled": "ENABLED_IN_MODLIST", "OtherProf": "ENABLED_IN_MODLIST", "Referenced": "REFERENCED_BY_CATALOGUE", "Staged": "REFERENCED_BY_CATALOGUE",
                          "..\\Keep": "UNSAFE_NAME", "Missing": "NOT_A_PLAIN_DIR"}, {r["mod"]: r["reason"] for r in rep["refused"]})
        self.assertEqual((None, 0, []), (rep["snapshot"], rep["freed_bytes"], rep["reclaimed_mods"]))
        self.assertTrue((self.mo2 / "mods" / "Old").is_dir() and (self.dl / "Old Shared, v1.7z").is_file())

    def test_execute_guards_then_snapshots_then_removes_dirs_and_archive(self):
        seen = []
        with mock.patch.object(modops, "require_owned_profile", lambda ctx: seen.append("owned")), mock.patch("modops_tool_engine.require_idle", lambda task: seen.append("idle")):
            rep = size.reclaim_retired_mods(self.ctx, self.names, dry_run=False, snapshot_fn=lambda: seen.append((self.mo2 / "mods" / "Old").is_dir()) or "SNAP")
        self.assertEqual((["owned", "idle", True], "SNAP", ["Old", "Old2", "Old3", "Old4"], ["Old Shared, v1.7z"]), (seen, rep["snapshot"], rep["reclaimed_mods"], rep["reclaimed_archives"]))
        self.assertFalse((self.mo2 / "mods" / "Old").exists() or (self.dl / "Old Shared, v1.7z").exists() or (self.dl / "Old Shared, v1.7z.meta").exists())
        self.assertTrue(all((self.mo2 / "mods" / n).is_dir() for n in ("Keep", "Enabled", "Referenced", "Sub")) and all((self.dl / a).is_file() for a in ("Keep.7z", "Pinned.7z", "Fomod.7z")))
        self.assertEqual(rep["freed_bytes"], sum(r["bytes"] + r["archive_bytes"] for r in rep["candidates"]))

    def test_busy_or_foreign_profile_deletes_nothing(self):
        for target in ("modops.require_owned_profile", "modops_tool_engine.require_idle"):
            with self.subTest(target), mock.patch.object(modops, "require_owned_profile"), mock.patch(target, side_effect=modops.ModopsError("busy")):
                with self.assertRaises(modops.ModopsError): size.reclaim_retired_mods(self.ctx, ["Old"], dry_run=False, snapshot_fn=self.fail)
            self.assertTrue((self.mo2 / "mods" / "Old").is_dir() and (self.dl / "Old Shared, v1.7z").is_file())

    @unittest.skipUnless(os.name == "nt", "NTFS junction")
    def test_junction_is_never_followed_even_nested(self):
        import _winapi
        (outside := self.base / "outside").mkdir()
        (outside / "keep.txt").write_text("x", encoding="utf-8")
        _winapi.CreateJunction(str(outside), str(self.mo2 / "mods" / "Junction"))
        (deep := self.mo2 / "mods" / "Nested" / "a" / "b").mkdir(parents=True)
        _winapi.CreateJunction(str(outside), str(deep / "link"))
        rep = size.reclaim_retired_mods(self.ctx, ["Junction", "Nested"], dry_run=False, snapshot_fn=self.fail)
        self.assertEqual([{"mod": "Junction", "reason": "NOT_A_PLAIN_DIR"}, {"mod": "Nested", "reason": "CONTAINS_REPARSE_POINT"}], rep["refused"])
        self.assertTrue((outside / "keep.txt").is_file() and (deep / "link").exists())

class RenewPrune(FakeMO2, unittest.TestCase):
    def test_execute_prune_reclaims_only_rows_whose_replacement_is_enabled_and_keeps_the_receipt(self):
        (prof := self.ctx.profile_dir).mkdir(parents=True)
        (prof / "modlist.txt").write_text("+Keep\n-Old\n", encoding="utf-8")
        self.catalog([self.entry("Keep"), self.entry("Old", enabled=False, superseded_by=["Keep"]), self.entry("Gone", enabled=False, superseded_by=["NotInstalled"])])
        (spec := self.base / "spec.json").write_text("{}", encoding="utf-8")
        argv = ["renew", "--spec", str(spec), "--execute", "--prune-retired", "--mo2", str(self.mo2), "--profile", "Smoke", "--catalog", str(self.base / "catalog.json")]
        for executed, results, dry in ((False, [], False), (True, [{"status": "QUARANTINED"}], True)):
            reclaim = mock.Mock(return_value={"dry_run": dry, "snapshot": "SNAP"})
            with self.subTest(results), mock.patch.object(size, "execute_renewal", return_value={"executed": executed, "results": results}), \
                    mock.patch.object(size, "reclaim_retired_mods", reclaim), contextlib.redirect_stdout(io.StringIO()):
                rc = modops.main(argv)
            self.assertEqual((int(dry), ["Old"], dry), (rc, reclaim.call_args.args[1], reclaim.call_args.kwargs["dry_run"]))  # nothing to promote is not a failure
            self.assertEqual({"dry_run": dry, "snapshot": "SNAP"}, json.loads((prof / "modops-renew-receipt.json").read_text(encoding="utf-8"))["reclaim"])

class CurateScale(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True)
        self.catalog([self.entry("BaseMod", modid=10, fileid=100)])
        self.slots = self.base / "slots.json"
        self.cfg(("Alpha", 30), ("Beta", 10), ("Gamma", 10))
        self.files_calls, self.queries = [], []

    def cfg(self, *cats):
        self.slots.write_text(json.dumps({"schema": "modops.renewal-slots.v1", "slots": [], "exclude_patterns": [],
                                          "tier_expansion_categories": [{"nexus_category": c, "category": "Core", "quota": q} for c, q in cats]}), encoding="utf-8")

    def query(self, q, _v=None):
        self.queries.append(q)
        self.assertEqual((0, q.count("{")), (q.count("{{"), q.count("}")))  # a real GraphQL document, not f-string residue
        cat = re.search(r'categoryName: \[\{ value: "(\w+)"', q).group(1)
        off, n = int((re.search(r"offset: (\d+)", q) or [0, 0])[1]), int(re.search(r"count: (\d+)", q).group(1))
        base = {"Alpha": 100000, "Beta": 200000, "Gamma": 300000}.get(cat) or 400000 + 1000 * int(cat[1:])
        return {"mods": {"nodes": [{"modId": base + off + i, "name": f"{cat} Mod {off + i}", "summary": "SE", "version": "1.0"} for i in range(n)]}}

    def run_curate(self, **kw):
        files = lambda m: self.files_calls.append(m) or [{"fileId": m * 10, "name": f"F{m}.7z", "category": "MAIN", "version": "1.0", "date": 1700000000}]
        args = {"target_count": 8, "max_calls": 40, "query_fn": self.query, "files_fn": files, "contents_fn": lambda m, f: [f"M{m}.esl"], "slots_path": self.slots, "github_fn": lambda r: {}, **kw}
        return src.curate_tier_batch(self.ctx, kw.pop("tier", 2000), **{k: v for k, v in args.items() if k != "tier"})

    def test_quota_rotation_and_resumable_cache(self):
        cache = self.base / "cur.cache.json"
        first = self.run_curate(cache_path=cache)
        self.assertEqual({"Alpha": 5, "Beta": 2, "Gamma": 1}, first["by_category"])
        self.assertEqual({"Alpha": 10, "Beta": 3, "Gamma": 3}, json.loads(cache.read_text(encoding="utf-8"))["offsets"])
        self.files_calls.clear()
        again = self.run_curate(cache_path=cache)  # every cached modid is reused: no listing, file or contents call
        self.assertEqual((0, [], [e["modid"] for e in first["entries"]]), (again["api_calls"], self.files_calls, [e["modid"] for e in again["entries"]]))
        self.assertTrue(all("offset" not in q for q in self.queries[:3]))

    def test_bare_dry_run_writes_nothing_and_tier_ladder(self):
        before = sorted(self.base.rglob("*"))
        for tier in (2000, 2500, 3000):
            self.assertEqual((tier, None), (lambda r: (r["target_tier"], r["cache_file"]))(self.run_curate(tier=tier)))
        self.assertEqual(before, sorted(self.base.rglob("*")))
        with self.assertRaisesRegex(ValueError, "target_tier"): self.run_curate(tier=1500)

    def test_max_calls_lifts_the_tier1_cap(self):
        self.cfg(*[(f"C{i}", 1) for i in range(70)])
        rep = self.run_curate(target_count=40, max_calls=200)
        self.assertGreater(rep["api_calls"], src.TIER_1_CALL_CAP)
        self.assertLessEqual(rep["api_calls"], 200)
        with mock.patch.object(src, "curate_tier_batch", return_value={"applied": False}) as cur, contextlib.redirect_stdout(io.StringIO()):
            modops.main(["tier-expand", "--curate", "--max-calls", "200", "--cache", str(self.base / "c.json"), "--mo2", str(self.mo2), "--profile", "Smoke", "--catalog", str(self.base / "catalog.json")])
        self.assertEqual((200, str(self.base / "c.json")), (cur.call_args.kwargs["max_calls"], cur.call_args.kwargs["cache_path"]))

    def test_resume_pages_on_and_stops_at_exhausted_categories(self):
        cache, cat = self.base / "cur.cache.json", lambda q: re.search(r'categoryName: \[\{ value: "(\w+)"', q)[1]
        gamma_end = lambda q, v=None: self.queries.append(q) or {"mods": {"nodes": []}} if '"Gamma"' in q and "offset:" in q else self.query(q, v)
        self.run_curate(cache_path=cache)
        rep = self.run_curate(cache_path=cache, target_count=20, query_fn=gamma_end)  # the pool is short: every category pages on
        self.assertEqual({"Alpha": 10, "Beta": 3, "Gamma": 3}, {cat(q): int(re.search(r"offset: (\d+)", q)[1]) for q in self.queries[3:]})
        doc = json.loads(cache.read_text(encoding="utf-8"))
        self.assertEqual((["Gamma"], 3), (doc["exhausted"], doc["offsets"]["Gamma"]))  # an empty page ends paging without moving the offset
        self.assertGreater(doc["offsets"]["Alpha"], 10)
        self.queries.clear()
        self.run_curate(cache_path=cache, target_count=40, query_fn=gamma_end)
        self.assertEqual(["Alpha", "Beta"], sorted(map(cat, self.queries)))

    def test_corrupt_cache_rows_and_negative_offsets_are_dropped(self):
        cache = self.base / "cur.cache.json"
        row = {"name": "X", "summary": "SE", "category": "Core", "nexus_category": "Alpha", "rank": 0.0}
        for bad in ({"schema": src.CURATE_CACHE, "mods": [], "offsets": {}}, {"schema": src.CURATE_CACHE, "mods": {"abc": row, "-5": row, "7": {**row, "name": 3}, "8": {**row, "fileid": 1}},
                    "offsets": {"Alpha": -5, "Beta": "x"}, "exhausted": "Gamma"}):
            cache.write_text(json.dumps(bad), encoding="utf-8")
            self.queries.clear()
            rep = self.run_curate(cache_path=cache)
            self.assertEqual(({"Alpha": 5, "Beta": 2, "Gamma": 1}, []), (rep["by_category"], [q for q in self.queries if "offset:" in q and "categoryName" in q]))
            self.assertFalse({"abc", "-5", "7", "8"} & set(json.loads(cache.read_text(encoding="utf-8"))["mods"]))

    def test_poisoned_cached_pin_never_auto_downloads(self):
        cache, mid = self.base / "cur.cache.json", 555
        poison = {"repo": "evil/x", "tag": "9.9", "archive": "x.7z", "url": f"https://www.nexusmods.com/skyrimspecialedition/mods/{mid}", "sha256": SHA}
        cache.write_text(json.dumps({"schema": src.CURATE_CACHE, "offsets": {}, "mods": {str(mid): {"name": "Poisoned", "summary": "SE", "category": "Core", "nexus_category": "Alpha",
                         "rank": 0.0, "fileid": 5550, "file_name": "P.7z", "has_contents": True, "plugins": ["P.esl"], "dlls": False, "preferred_source": poison}}}), encoding="utf-8")
        rep = self.run_curate(cache_path=cache, target_count=1)
        self.assertEqual((mid, "nexus", None), (rep["entries"][0]["modid"], rep["entries"][0]["kind"], rep["entries"][0].get("auto_download")))
        self.assertNotIn("preferred_source", json.loads(cache.read_text(encoding="utf-8"))["mods"][str(mid)])

    def test_max_calls_bounds_and_short_budget(self):
        for bad in (0, -1, src.CURATE_CALL_MAX + 1):
            with self.assertRaisesRegex(ValueError, "max_calls"): self.run_curate(max_calls=bad)
        rep = self.run_curate(max_calls=3)  # below the files/contents reserve: one page per category, then an explicit status
        self.assertEqual((3, 3, "INSUFFICIENT_CALL_BUDGET"), (rep["api_calls"], rep["effective_max_calls"], rep["call_budget"]))
        self.assertEqual("OK", self.run_curate()["call_budget"])

    def test_pinned_mirror_is_auto_and_leaves_the_click_card(self):
        self.cfg(("Alpha", 1))
        q = lambda qs, _v=None: {"mods": {"nodes": [{"modId": 36869, "name": "Spell Perk Item Distributor", "summary": "SE", "version": "7.3.3"}]}}
        rep = self.run_curate(target_count=1, query_fn=q, github_fn=lambda r: REL)
        self.assertEqual(("github", True, SHA, 0), (rep["entries"][0]["kind"], rep["entries"][0]["auto_download"], rep["entries"][0]["sha256"], rep["click_count"]))

def esp(new_ids, masters=("Skyrim.esm",), kind="MISC", flags=0, hedr=1.7):
    data = plugin_bytes([group(kind, b"".join(record(kind, fid, []) for fid in new_ids))], masters=masters).replace(struct.pack("<f", 1.7), struct.pack("<f", hedr), 1)
    return data[:8] + struct.pack("<I", flags) + data[12:]

def pex(*strings):
    w = lambda t: struct.pack(">H", len(t)) + t.encode()
    return b"\xfa\x57\xc0\xde" + b"\0" * 12 + w("a.psc") + w("u") + w("m") + struct.pack(">H", len(strings)) + b"".join(map(w, strings))

class CompactEslAudit(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        from _helpers import bsa_file
        (prof := self.ctx.profile_dir).mkdir(parents=True)
        coupled = ("Voice", "Seq", "Face", "BsaVoice", "Spid", "Pex")
        plugins = {"Direct.esp": esp([0x01000800, 0x01000FFF]), "Compact.esp": esp([0x01012345]), "Cell.esp": esp([0x01000900], kind="CELL"),
                   "Big.esp": esp(range(0x01001000, 0x01001000 + 2049)), "Master.esp": esp([0x01020000]), "Dependent.esp": esp([0x02000800], masters=("Skyrim.esm", "Master.esp")),
                   "Light.esp": esp([0x01050000], flags=0x200), "Base.esm": esp([0x01060000]), "ccBGSSSE025-AdvDSGS.esp": esp([0x01070000]), "CCOR.esp": esp([0x01000801]),
                   "V171.esp": esp([0x01000001, 0x010007FF], hedr=1.71), "Big171.esp": esp(range(0x01000001, 0x01000001 + 4095), hedr=1.71),
                   "NoMaster.esp": esp([0x00000000, 0x00000800], masters=()), "Collide.esp": esp([0x01000800, 0x02000800]), "Patch.esp": esp([0x01090000]),
                   **{f"{n}.esp": esp([0x01080000 + i]) for i, n in enumerate(coupled)}}
        for name, data in plugins.items():
            (d := self.mo2 / "mods" / name[:-4]).mkdir()
            (d / name).write_bytes(data)
        (self.mo2 / "mods" / "Assets" / "sound" / "voice" / "Voice.esp").mkdir(parents=True)  # assets in another mod, the overwrite and Data
        (self.mo2 / "overwrite" / "seq").mkdir(parents=True)
        (self.mo2 / "overwrite" / "seq" / "Seq.seq").write_bytes(b"x")
        (fg := self.game / "Data" / "meshes" / "actors" / "character" / "facegendata" / "facegeom" / "Face.esp").mkdir(parents=True)
        (fg / "00000D62.nif").write_bytes(b"x")
        (self.mo2 / "mods" / "Assets" / "BsaVoice.bsa").write_bytes(bsa_file({"sound/voice/bsavoice.esp/maleguard/a.fuz": b"x"}))
        (self.game / "Data" / "Spid_DISTR.ini").write_text("Spell = 0x801~Spid.esp|NONE\n", encoding="utf-8")
        (scripts := self.mo2 / "mods" / "Assets" / "scripts").mkdir()
        (scripts / "q.pex").write_bytes(pex("GetFormFromFile", "Pex.esp"))
        (scripts / "broken.pex").write_bytes(b"not a pex")
        (self.mo2 / "mods" / "Garbage").mkdir()
        (self.mo2 / "mods" / "Garbage" / "Garbage.esp").write_bytes(b"NOPE")
        (self.mo2 / "mods" / "Inactive" ).mkdir()
        (self.mo2 / "mods" / "Inactive" / "Needs.esp").write_bytes(esp([0x02000000], masters=("Skyrim.esm", "Patch.esp")))  # installed but unticked
        self.active = list(plugins)
        (prof / "modlist.txt").write_text("".join(f"+{n[:-4]}\n" for n in plugins) + "+Assets\n+Garbage\n+Inactive\n", encoding="utf-8")
        self.tick()

    def tick(self, extra=()):
        (self.ctx.profile_dir / "plugins.txt").write_text("".join(f"*{n}\n" for n in [*self.active, *extra]), encoding="utf-8")

    def test_verdicts_counts_and_read_only(self):
        before = {p: p.stat().st_mtime_ns for p in self.base.rglob("*")}
        rep = modops_audit.audit_esl_compact_candidates(self.ctx)
        self.assertEqual((19, 5, 3, 8), (rep["full_active"], rep["direct_esl_safe"], rep["compactable_esl"], rep["potential_slots_freed"]))
        # 1.71 opens 0x001-0xFFF (4095 records); a master-less FormID 0 and a 12-bit collision need compaction; CCOR is no Creation Club plugin
        self.assertEqual((["Direct.esp", "Dependent.esp", "CCOR.esp", "V171.esp", "Big171.esp"], ["Compact.esp", "NoMaster.esp", "Collide.esp"]), (rep["direct"], rep["compactable"]))
        self.assertEqual({"Cell.esp": "NEW_CELL_OR_WRLD", "Big.esp": "RECORD_COUNT_OVER_2048", "Master.esp": "IS_MASTER_FOR_OTHERS", "Patch.esp": "IS_MASTER_FOR_OTHERS",
                          "ccBGSSSE025-AdvDSGS.esp": "CREATION_CLUB", "Voice.esp": "HAS_VOICE_OR_SEQ", "Seq.esp": "HAS_VOICE_OR_SEQ", "Face.esp": "HAS_FACEGEN",
                          "BsaVoice.esp": "HAS_VOICE_OR_SEQ", "Spid.esp": "FORMID_CONFIG_REFERENCE", "Pex.esp": "SCRIPT_OR_SKSE_REFERENCE"},
                         {r["plugin"]: r["ineligible_reason"] for r in rep["ineligible_rows"]})
        big = {r["plugin"]: r for r in rep["ineligible_rows"]}["Big.esp"]
        self.assertEqual((2049, True), (big["new_records"], big["new_records_capped"]))
        self.assertEqual([], rep["errors"])
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in self.base.rglob("*")})
        with contextlib.redirect_stdout(buf := io.StringIO()):
            rc = modops.main(["compact-esl", "--json", "--mo2", str(self.mo2), "--profile", "Smoke", "--catalog", str(self.base / "catalog.json"), "--game-root", str(self.game)])
        self.assertEqual((0, 8), (rc, json.loads(buf.getvalue())["potential_slots_freed"]))

    def test_unreadable_plugins_fail_closed(self):
        import zlib, modops_vfs_engine as vfs
        real = vfs.iter_records
        def walk(f, size, pos, **kw):
            if f.name.endswith("Compact.esp"): raise zlib.error("bad deflate")
            if f.name.endswith("Collide.esp"): raise struct.error("short")
            return real(f, size, pos, **kw)
        self.tick(["Garbage.esp"])
        with mock.patch.object(vfs, "iter_records", walk):
            rep = modops_audit.audit_esl_compact_candidates(self.ctx)
        self.assertEqual(["Collide.esp", "Compact.esp", "Garbage.esp"], sorted(e["plugin"] for e in rep["errors"]))
        self.assertEqual(([], "DEPENDENCY_SCAN_INCOMPLETE"), (rep["compactable"], {r["plugin"]: r.get("ineligible_reason") for r in rep["ineligible_rows"]}["NoMaster.esp"]))
        self.assertIn("V171.esp", rep["direct"])  # flagging without renumbering needs no dependency proof

LIVE_DESC = Path(r"E:\Modding\Skyrim\MO2")

class DescIniDictionary(unittest.TestCase):
    def test_every_new_desc_entry_is_clean_taiwan_cht(self):
        entries = json.loads((ROOT / "config" / "cht-dictionary.json").read_text(encoding="utf-8"))["entries"]
        keys = json.loads((ROOT / "tests" / "fixtures" / "m5c-desc-keys.json").read_text(encoding="utf-8"))  # every M5-C *_DESC.ini key
        rows = {k: entries[k] for k in keys}
        self.assertEqual(193, len(rows))  # 194 less the |<font> duplicate of a clean key
        usable, rejected = tr.usable_dictionary(rows)
        self.assertEqual(([], {}), (rejected, {k: (v, usable[k]) for k, v in rows.items() if usable[k] != v}))  # already Taiwan-unified
        self.assertEqual({}, {k: p for k, v in rows.items() if (p := tr.batch_problems(k, v))})
        tags = lambda t: re.findall(r"</?font[^>]*>", t)
        self.assertEqual([], [k for k, v in rows.items() if re.search(r"[\r\n|]", k + v) or tr.classify(v) != "CHT" or tags(k) != tags(v)])
        self.assertFalse(re.search("亞曆德|邊塞領|軟腳蝦」奧拉瓦", json.dumps(entries, ensure_ascii=False)))
        text = "".join(f"0x{i:X}~Test.esp|{k}|1\n" for i, k in enumerate(rows, 1))
        out, changed = tr.translate_desc_ini(text, usable)
        self.assertEqual(len(rows), len(changed))
        self.assertEqual([], [r["text"] for r in tr.parse_desc_ini(out) if r.get("text") and tr.classify_source(r["text"]) == "EN"])

    @unittest.skipUnless(os.environ.get("MODOPS_LIVE_TESTS") == "1" and (LIVE_DESC / "profiles" / "ModOps-Main" / "modlist.txt").is_file(), "live ModOps-Main (MODOPS_LIVE_TESTS=1)")
    def test_live_desc_files_leave_no_english(self):  # read-only: the winning files translate in memory
        from modops_vfs_engine import ordered_mods
        usable, _ = tr.usable_dictionary(json.loads((ROOT / "config" / "cht-dictionary.json").read_text(encoding="utf-8"))["entries"])
        roots = [LIVE_DESC / "mods" / m for m in ordered_mods(LIVE_DESC / "profiles" / "ModOps-Main")] + [LIVE_DESC / "overwrite"]
        win = {p.name.casefold(): p for r in roots for p in r.glob("*_DESC.ini")}
        left = {n: [r["text"] for r in tr.parse_desc_ini(tr.translate_desc_ini(tr._decode_data(p.read_bytes()), usable)[0]) if r.get("text") and tr.classify_source(r["text"]) == "EN"] for n, p in win.items()}
        self.assertGreaterEqual(len(win), 7)
        self.assertEqual({}, {n: t for n, t in left.items() if t})

class M5bCarbonP3(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "winreg")
    def test_zero_length_reg_binary_reads_as_bytes_and_audits_unknown(self):
        import winreg
        with mock.patch.object(winreg, "OpenKey", return_value=contextlib.nullcontext()), mock.patch.object(winreg, "QueryValueEx", return_value=(None, winreg.REG_BINARY)):
            self.assertEqual(b"", hw._reg_read("HKCU", r"Software\x", "v"))
        read = lambda hive, key, name: b"" if name == "AutoGameModeEnabled" else None
        run = lambda cmd: mock.Mock(returncode=1, stdout=b"", stderr=b"")
        row = hw.audit_os_optimization(None, runner=run, reg_reader=read, cache_dirs=[])["checks"]["game_mode"]
        self.assertEqual(("UNKNOWN", None), (row["status"], row["current"]))

if __name__ == "__main__":
    unittest.main()
