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
                 72347, 12604, 68518, 42161, 1988, 74484, 191684, 117052, 56956, 105799, 77779, 36869, 55728, 60805}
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
        for sl in cfg["slots"]:
            ids = {c["id"] for c in sl["known_candidates"]}
            self.assertEqual([], [(c["id"], t) for c in sl["known_candidates"] for t in c.get("supersedes", ()) if t not in ids or t == c["id"]])
        self.assertEqual(set(), {c["modid"] for c in cands if "modid" in c} - LIVE_NEXUS_SE)
        cat = {e["modid"]: e for e in json.loads((ROOT / "config" / "modlist-catalog.json").read_text(encoding="utf-8-sig"))["entries"] if e.get("modid")}
        self.assertGreaterEqual(sum(c.get("modid") in cat for c in cands), 20)  # installed generations are pinned in the catalogue
        chains = {c["id"]: c.get("supersedes") for c in cands}
        self.assertEqual(["quickloot-re-21085", "quickloot-ee-69980"], chains["quickloot-ie-120075"])
        self.assertEqual(["consoleutil-24858"], chains["consoleutil-ng-76649"])
        self.assertTrue({"term": "SPID"}.items() <= next(r for r in cfg["tier_expansion_categories"] if r.get("term") == "SPID").items())


class ExclusiveGroupPeers(FakeMO2, unittest.TestCase):
    def test_higher_tier_curated_group_peer_becomes_a_candidate(self):
        slots = self.base / "slots.json"
        slots.write_text(json.dumps({"schema": "modops.renewal-slots.v1", "tier_expansion_categories": [], "slots": [
            {"slot_id": "x", "category": "Core", "known_candidates": [{"id": "nem", "modid": 60033, "name": "Nemesis", "quality_tier": 3}]}]}), encoding="utf-8")
        self.catalog([self.entry("FNIS", modid=3038), self.entry("Nemesis", modid=60033, enabled=False), self.entry("Other Engine", modid=777, enabled=False)])
        self.ctx.rules = {"exclusive_groups": [{"group": "behaviour-engine", "modids": [3038, 60033, 777]}]}
        spec = src.discover_renewal_spec(self.ctx, slots_path=slots)
        cands = spec["slots"]["exclusive-behaviour-engine"]["candidates"]
        self.assertEqual([("inst-3038", 1), ("cat-nemesis", 3)], [(c["id"], c["quality_tier"]) for c in cands])  # 777 has no higher curated tier


class ReclaimRetired(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        (prof := self.ctx.profile_dir).mkdir(parents=True)
        (prof / "modlist.txt").write_text("+Keep\n-Old\n+Enabled\n", encoding="utf-8")
        mods, dl = self.mo2 / "mods", self.mo2 / "downloads"
        for name, arc in (("Old", "Old.7z"), ("Old2", "Keep.7z"), ("Keep", "Keep.7z"), ("Enabled", ""), ("Referenced", "")):
            (mods / name / "textures").mkdir(parents=True)
            (mods / name / "textures" / "a.dds").write_bytes(b"x" * 1000)
            (mods / name / "meta.ini").write_text(f"[General]\ninstallationFile={dl / arc if arc else ''}\n", encoding="utf-8")
        for arc in ("Old.7z", "Keep.7z"):
            (dl / arc).write_bytes(b"a" * 500)
            (dl / (arc + ".meta")).write_text("[General]\n", encoding="utf-8")
        self.catalog([self.entry("Keep", archive="Keep.7z"), self.entry("Referenced"), self.entry("Old", enabled=False, superseded_by=["Keep"], archive="Old.7z")])
        self.names = ["Old", "Old2", "Enabled", "Referenced", "..\\Keep", "Missing"]

    def test_dry_run_reports_without_deleting_and_refuses_unsafe(self):
        rep = size.reclaim_retired_mods(self.ctx, self.names)
        self.assertEqual(["Old", "Old2"], [r["mod"] for r in rep["candidates"]])
        self.assertEqual({"Enabled": "ENABLED_IN_MODLIST", "Referenced": "REFERENCED_BY_CATALOGUE", "..\\Keep": "UNSAFE_NAME", "Missing": "NOT_A_PLAIN_DIR"},
                         {r["mod"]: r["reason"] for r in rep["refused"]})
        self.assertEqual([None, None], [rep["snapshot"], next(r for r in rep["candidates"] if r["mod"] == "Old2")["archive"]])  # Keep.7z stays pinned
        self.assertEqual((0, []), (rep["freed_bytes"], rep["reclaimed_mods"]))
        self.assertTrue((self.mo2 / "mods" / "Old").is_dir() and (self.mo2 / "downloads" / "Old.7z").is_file())

    def test_execute_snapshots_first_then_removes_dirs_and_archive(self):
        seen = []
        rep = size.reclaim_retired_mods(self.ctx, self.names, dry_run=False, snapshot_fn=lambda: seen.append((self.mo2 / "mods" / "Old").is_dir()) or "SNAP")
        self.assertEqual(([True], "SNAP", ["Old", "Old2"], ["Old.7z"]), (seen, rep["snapshot"], rep["reclaimed_mods"], rep["reclaimed_archives"]))
        self.assertFalse((self.mo2 / "mods" / "Old").exists() or (self.mo2 / "downloads" / "Old.7z").exists() or (self.mo2 / "downloads" / "Old.7z.meta").exists())
        self.assertTrue(all((self.mo2 / "mods" / n).is_dir() for n in ("Keep", "Enabled", "Referenced")) and (self.mo2 / "downloads" / "Keep.7z").is_file())
        self.assertEqual(rep["freed_bytes"], sum(r["bytes"] + r["archive_bytes"] for r in rep["candidates"]))

    @unittest.skipUnless(os.name == "nt", "NTFS junction")
    def test_junction_is_never_followed(self):
        import _winapi
        (outside := self.base / "outside").mkdir()
        (outside / "keep.txt").write_text("x", encoding="utf-8")
        _winapi.CreateJunction(str(outside), str(self.mo2 / "mods" / "Junction"))
        rep = size.reclaim_retired_mods(self.ctx, ["Junction"], dry_run=False, snapshot_fn=self.fail)
        self.assertEqual([{"mod": "Junction", "reason": "NOT_A_PLAIN_DIR"}], rep["refused"])
        self.assertTrue((outside / "keep.txt").is_file())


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

    def test_pinned_mirror_is_auto_and_leaves_the_click_card(self):
        self.cfg(("Alpha", 1))
        q = lambda qs, _v=None: {"mods": {"nodes": [{"modId": 36869, "name": "Spell Perk Item Distributor", "summary": "SE", "version": "7.3.3"}]}}
        rep = self.run_curate(target_count=1, query_fn=q, github_fn=lambda r: REL)
        self.assertEqual(("github", True, SHA, 0), (rep["entries"][0]["kind"], rep["entries"][0]["auto_download"], rep["entries"][0]["sha256"], rep["click_count"]))


def esp(new_ids, masters=("Skyrim.esm",), kind="MISC", flags=0):
    data = plugin_bytes([group(kind, b"".join(record(kind, fid, []) for fid in new_ids))], masters=masters)
    return data[:8] + struct.pack("<I", flags) + data[12:]


class CompactEslAudit(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        (prof := self.ctx.profile_dir).mkdir(parents=True)
        plugins = {"Direct.esp": esp([0x01000800, 0x01000FFF]), "Compact.esp": esp([0x01012345]), "Cell.esp": esp([0x01000900], kind="CELL"),
                   "Big.esp": esp(range(0x01001000, 0x01001000 + 2049)), "Master.esp": esp([0x01020000]),
                   "Dependent.esp": esp([0x02000800], masters=("Skyrim.esm", "Master.esp")), "Voice.esp": esp([0x01030000]),
                   "Light.esp": esp([0x01050000], flags=0x200), "Base.esm": esp([0x01060000]), "ccTest.esp": esp([0x01070000]), "Garbage.esp": b"NOPE"}
        for name, data in plugins.items():
            (d := self.mo2 / "mods" / name[:-4]).mkdir()
            (d / name).write_bytes(data)
        (self.mo2 / "mods" / "Voice" / "sound" / "voice" / "Voice.esp").mkdir(parents=True)
        (prof / "modlist.txt").write_text("".join(f"+{n[:-4]}\n" for n in plugins), encoding="utf-8")
        (prof / "plugins.txt").write_text("".join(f"*{n}\n" for n in plugins), encoding="utf-8")

    def test_verdicts_counts_and_read_only(self):
        before = {p: p.stat().st_mtime_ns for p in self.mo2.rglob("*")}
        rep = modops_audit.audit_esl_compact_candidates(self.ctx)
        self.assertEqual((7, 2, 1, 3), (rep["full_active"], rep["direct_esl_safe"], rep["compactable_esl"], rep["potential_slots_freed"]))
        self.assertEqual((["Direct.esp", "Dependent.esp"], ["Compact.esp"]), (rep["direct"], rep["compactable"]))
        self.assertEqual({"Cell.esp": "NEW_CELL_OR_WRLD", "Big.esp": "RECORD_COUNT_OVER_2048", "Master.esp": "IS_MASTER_FOR_OTHERS", "Voice.esp": "HAS_VOICE_OR_SEQ"},
                         {r["plugin"]: r["ineligible_reason"] for r in rep["ineligible_rows"]})
        self.assertEqual(["Garbage.esp"], [e["plugin"] for e in rep["errors"]])
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in self.mo2.rglob("*")})
        with contextlib.redirect_stdout(buf := io.StringIO()):
            rc = modops.main(["compact-esl", "--json", "--mo2", str(self.mo2), "--profile", "Smoke", "--catalog", str(self.base / "catalog.json")])
        self.assertEqual((0, 3), (rc, json.loads(buf.getvalue())["potential_slots_freed"]))


DESC_FAMILY = re.compile(r"worth little to modern merchants|currency of|alchemy station|A mystical scroll|mechanical spider|naturally-occurring magic stone|paragon glints|"
                         r"^<font size=\"23\"|Hevnoraak|Xelzaz|Mehrunes' Razor|ancient vampire|vampiric (?:legacy|power)|Azura's Star|Dwemer lexicon|Eldergleam|soul ?gem that")


class DescIniDictionary(unittest.TestCase):
    def test_new_desc_entries_are_clean_taiwan_cht(self):
        entries = json.loads((ROOT / "config" / "cht-dictionary.json").read_text(encoding="utf-8"))["entries"]
        rows = {k: v for k, v in entries.items() if DESC_FAMILY.search(k) and not re.search(r"[\r\n]", k)}  # a DESC row is one line
        self.assertGreaterEqual(len(rows), 120)
        usable, rejected = tr.usable_dictionary(rows)
        self.assertEqual(([], {}), (rejected, {k: (v, usable[k]) for k, v in rows.items() if usable[k] != v}))  # already Taiwan-unified
        self.assertEqual({}, {k: p for k, v in rows.items() if (p := tr.batch_problems(k, v))})
        self.assertEqual([], [k for k, v in rows.items() if re.search(r"[\r\n]|\|-?\d+$", v) or tr.classify(v) != "CHT"])
        text = "".join(f"0x{i:X}~Test.esp|{k}\n" for i, k in enumerate(rows, 1))
        out, changed = tr.translate_desc_ini(text, usable)
        self.assertEqual(len(rows), len(changed))
        self.assertEqual([], [r["text"] for r in tr.parse_desc_ini(out) if r.get("text") and tr.classify_source(r["text"]) == "EN"])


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
