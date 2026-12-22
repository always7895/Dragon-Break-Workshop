"""U1d provenance ledger (INV13) and U1e auto-purge, eviction, vacancy refill, displacement and community pulse."""
import contextlib, hashlib, io, json, os, tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, ROOT, modops
import modops_audit as audit, modops_lean as lean, modops_size as size, modops_sources as src
SHA_A, SHA_B = "a" * 64, "b" * 64
TEX = "3 Textures: landscape, architecture, clutter"
quiet = lambda: contextlib.redirect_stdout(io.StringIO())
def put(path, data=b"x", age=100):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    os.utime(path, (time.time() - age,) * 2)
    return path
class LedgerLookup(unittest.TestCase):
    rows = [{"name": "Better Dialogue Patch", "kind": "nexus", "modid": 10, "fileid": 100, "sha256": SHA_A, "archive": "BDP-10-1-0-1.7z"},
            {"name": "Better Dialogue Patch ", "kind": "nexus", "modid": 10, "fileid": 101, "sha256": SHA_B, "archive": "BDP-10-1-1-2.7z"}]
    def ledger(self, d):
        modops.record_provenance(path := Path(d, "ledger.json"), "installed", *self.rows)
        return modops.provenance_rows(path)
    def test_similar_names_resolve_only_by_exact_codes(self):
        with self.subTest("positive"), tempfile.TemporaryDirectory() as d:
            rows = self.ledger(d)
            self.assertEqual(101, modops.resolve_provenance({"modid": 10, "fileid": 101}, rows)["fileid"])
            self.assertEqual(100, modops.resolve_provenance(SHA_A, rows)["fileid"])
            self.assertEqual(101, modops.resolve_provenance("nexus:skyrimspecialedition:10:101", rows)["fileid"])
            self.assertEqual(100, modops.resolve_provenance("bdp-10-1-0-1.7z", modops.provenance_index(rows))["fileid"])
        with self.subTest("names, modid alone and contradictions fail closed"), tempfile.TemporaryDirectory() as d:
            rows = self.ledger(d)
            for q in ({"name": "Better Dialogue Patch"}, {"modid": 10}, {"modid": 10, "fileid": 100, "sha256": SHA_B}, {"sha256": SHA_A, "fileid": 101}, {"sha256": "c" * 64}):
                self.assertIsNone(modops.resolve_provenance(q, rows), q)

    def test_g7_fail_closed_on_first_keyed_hit_empty_query_and_inferred_kind(self):
        rows = [{"uid": "nexus:skyrimspecialedition:10:100", "name": "A", "modid": 10, "fileid": 100, "sha256": SHA_A}, {"uid": "local:b", "name": "B", "modid": 11, "fileid": 5, "sha256": SHA_A}]
        self.assertIsNone(modops.resolve_provenance({"sha256": SHA_A, "modid": 10, "fileid": 100}, rows))  # ambiguous sha256 never falls through to (modid, fileid)
        for q in ("", "a\nb", {}): self.assertIsNone(modops.resolve_provenance(q, rows), q)
        self.assertEqual(("nexus:skyrimspecialedition:10:100", "github:o/r:/r.zip"), (modops.prov_uid({"modid": 10, "fileid": 100, "name": "A"}), modops.prov_uid({"repo": "o/r", "archive": "r.zip"})))

    def test_g7_sparse_runtime_row_keeps_seed_hashes(self):
        with tempfile.TemporaryDirectory() as d:
            ctx, seed = SimpleNamespace(mo2=Path(d), profile_dir=Path(d), provenance=Path(d, "l.json")), next(r for r in modops.provenance_rows(modops.REPO_PROVENANCE) if r.get("sha256"))
            modops.record_provenance(ctx.provenance, "queued", {k: seed[k] for k in ("uid", "name", "kind", "modid", "fileid") if seed.get(k)})
            hit = modops.resolve_provenance({"uid": seed["uid"], "sha256": seed["sha256"]}, modops.provenance_index(ctx))
            self.assertEqual(("queued", seed["sha256"], seed.get("archive")), (hit["status"], hit["sha256"], hit.get("archive")))

    def test_repo_seed_loads_and_indexes_in_constant_time(self):
        raw = modops.REPO_PROVENANCE.read_bytes()
        self.assertEqual((0, False), (raw.count(b"\r"), raw.startswith(b"\xef\xbb\xbf")))
        for needle in (b"C:\\\\Users", b"C:/Users", b"/home/", b"user_id="): self.assertNotIn(needle, raw)
        rows = modops.provenance_rows(modops.REPO_PROVENANCE)
        self.assertGreaterEqual(len(rows), 5417)
        idx, shas = modops.provenance_index(rows), [r for r in rows if r.get("sha256")]
        start = time.perf_counter()
        self.assertTrue(all(modops.resolve_provenance({"sha256": r["sha256"], "uid": r["uid"]}, idx) for r in shas))
        self.assertLess((time.perf_counter() - start) / len(shas), 0.005)

    def test_runtime_overlay_never_writes_the_tracked_seed(self):
        before = hashlib.sha256(modops.REPO_PROVENANCE.read_bytes()).hexdigest()
        with tempfile.TemporaryDirectory() as d:
            (mo2 := Path(d, "MO2") / "modops").mkdir(parents=True)
            ctx = SimpleNamespace(mo2=mo2.parent, profile_dir=Path(d, "p"))
            self.assertEqual(mo2 / "modops-provenance.json", modops.prov_path(ctx))
            Path(d, "p").mkdir()
            self.assertEqual(Path(d, "p", "modops-provenance.json"), modops.prov_path(SimpleNamespace(mo2=Path(d, "none"), profile_dir=Path(d, "p"))))
            seed = modops.provenance_rows(modops.REPO_PROVENANCE)[0]
            modops.record_provenance(modops.prov_path(ctx), "archive_pruned", {**seed, "md5": "f" * 32})
            hit = modops.resolve_provenance(seed["uid"], modops.provenance_index(ctx))
            self.assertEqual(("archive_pruned", "f" * 32), (hit["status"], hit["md5"]))  # the overlay wins over the seed row
            modops.record_provenance(repo := Path(d, "repo.json"), None, *modops.provenance_rows(modops.prov_path(ctx)))
            self.assertEqual(["archive_pruned"], [r["status"] for r in modops.provenance_rows(repo)])
        self.assertEqual(before, hashlib.sha256(modops.REPO_PROVENANCE.read_bytes()).hexdigest())

class PruneAndAuditProof(unittest.TestCase):
    def case(self, d, *, ledger=None):
        mo2 = Path(d, "mo2")
        put(mo2 / "mods" / "ModA" / "a.esp")
        arc = put(mo2 / "downloads" / "ModA-10-1-0-1700000000.7z", b"abc")
        (mo2 / "mods" / "ModA" / ".modops-install.json").write_text(json.dumps({"name": "ModA", "kind": "nexus", "modid": 10, "fileid": 100, "archive": arc.name, "sha256": hashlib.sha256(b"abc").hexdigest()}), encoding="utf-8")
        (cache := Path(d, "cache")).mkdir()
        put(cache / arc.name, b"abc")
        Path(d, "p").mkdir()
        ctx = SimpleNamespace(mo2=mo2, downloads=mo2 / "downloads", profile_dir=Path(d, "p"), rules={}, catalogue=Path(d, "none.json"), download_cache=cache, provenance=ledger or Path(d, "ledger.json"))
        with mock.patch.object(modops, "requires_install", return_value=False), quiet():
            rep = modops.prune_installed_archives(ctx, [{"name": "ModA", "kind": "nexus", "modid": 10, "fileid": 100}])
        return ctx, arc, rep

    def test_archive_pruned_after_ledger_row_and_cache_copy_removed(self):
        with tempfile.TemporaryDirectory() as d:
            ctx, arc, rep = self.case(d)
            self.assertEqual((1, False, False), (rep["count"], arc.exists(), (ctx.download_cache / arc.name).exists()))
            hit = modops.resolve_provenance(arc.name, modops.provenance_rows(ctx.provenance))
            self.assertEqual(("archive_pruned", hashlib.md5(b"abc").hexdigest(), 3, 100), (hit["status"], hit["md5"], hit["size_bytes"], hit["fileid"]))
            self.assertEqual(hit["uid"], modops.resolve_provenance(hit["md5"], modops.provenance_rows(ctx.provenance))["uid"])

    def test_unrecorded_archive_is_kept(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "blocker").write_text("file, not a folder", encoding="utf-8")
            ctx, arc, rep = self.case(d, ledger=Path(d, "blocker", "ledger.json"))
            self.assertEqual((0, True, True), (rep["count"], arc.exists(), (ctx.download_cache / arc.name).exists()))

    def test_post_prune_audit_proof_needs_current_receipt_and_matching_ledger(self):
        row, receipt = {"name": "ModA", "kind": "nexus", "modid": 10, "fileid": 100}, {"sha256": SHA_A}
        idx = modops.provenance_index([{"uid": "nexus:skyrimspecialedition:10:100", "name": "ModA", "modid": 10, "fileid": 100, "sha256": SHA_A}])
        self.assertTrue(audit._archive_sha_proof(None, row, receipt, True, idx)[0])
        for label, args in (("stale receipt", (row, receipt, False, idx)), ("no ledger", (row, receipt, True, {})), ("other fileid", ({**row, "fileid": 101}, receipt, True, idx)),
                            ("other sha256", (row, {"sha256": SHA_B}, True, idx))):
            with self.subTest(label): self.assertEqual((False, "exact pinned archive missing", None), audit._archive_sha_proof(None, *args))

    def test_g7_queued_row_without_sha256_cannot_forge_proof(self):
        row, q = {"name": "ModA", "kind": "nexus", "modid": 10, "fileid": 100}, modops.provenance_index([{"uid": "nexus:skyrimspecialedition:10:100", "name": "ModA", "modid": 10, "fileid": 100, "status": "queued"}])
        idx = modops.provenance_index([{"uid": "nexus:skyrimspecialedition:10:100", "name": "ModA", "modid": 10, "fileid": 100, "sha256": SHA_A}])
        for label, args in (("queued", (row, SHA_A, q)), ("empty sha", (row, "", idx)), ("pin differs", ({**row, "sha256": SHA_B}, SHA_A, idx))):
            with self.subTest(label): self.assertFalse(modops.provenance_proves(*args))
        self.assertTrue(modops.provenance_proves({**row, "sha256": SHA_A.upper()}, SHA_A, idx))
        self.assertEqual((False, "exact pinned archive missing", None), audit._archive_sha_proof(None, row, {}, True, idx))  # no KeyError

    def test_fomod_audit_classifies_pruned_ledger_proven(self):
        with tempfile.TemporaryDirectory() as d:
            ctx, arc, rep = self.case(d)
            ctx.download_cache = None
            row = {"name": "ModA", "kind": "nexus", "modid": 10, "fileid": 100, "version": None}
            (ctx.mo2 / "mods" / "ModA" / ".modops-install.json").write_text(json.dumps({**row, "archive": arc.name, "sha256": hashlib.sha256(b"abc").hexdigest(), "install_rule_inputs": modops.install_rule_inputs({}, row)}), encoding="utf-8")
            out = audit.fomod_audit(ctx, [row], {})
            self.assertEqual((["PRUNED_LEDGER_PROVEN"], []), ([c["classification"] for c in out["classifications"]], out["uncovered"]))
            ctx.provenance = Path(d, "empty.json")
            self.assertEqual(["ModA"], audit.fomod_audit(ctx, [row], {})["uncovered"])

class PrunePlanAndEviction(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        self.dl = self.mo2 / "downloads"

    def names(self, entries):
        return sorted(p.name for p in modops._prune_plan(self.ctx, entries, True)[2]["archives"])

    def test_prune_plan_keeps_needed_archives_and_purges_orphans(self):
        entries = [self.entry("Active", kind="nexus", modid=1234, fileid=5), self.entry("NewStyle", kind="nexus", modid=2345, fileid=6),
                   self.entry("MetaOnly", kind="nexus", modid=3456, fileid=7), self.entry("Git", kind="github", archive="Git_1.0.zip"),
                   self.entry("NoReceipt", kind="nexus", modid=4567, fileid=8, archive="NoReceipt.7z")]
        self.catalog(entries + [self.entry("OldOff", enabled=False, kind="nexus", modid=5678, fileid=9)])
        put(self.mo2 / "mods" / "NoReceipt" / "x.esp")
        for n in ("Active-1234-1-0-1700000000.7z", "NewStyle 2345 1.0 2026-01-01T00-00Z abc.7z", "renamed.7z", "Git_1.0.zip", "NoReceipt.7z",
                  "OldOff-5678-1-0-1700000000.7z", "Orphan-777-1-0-1700000000.7z", "Recent.7z.crdownload"): put(self.dl / n)
        (self.dl / "renamed.7z.meta").write_text("[General]\nmodID=3456\n", encoding="utf-8")
        self.assertEqual(["OldOff-5678-1-0-1700000000.7z", "Orphan-777-1-0-1700000000.7z"], self.names(entries))

    def test_prune_records_identity_before_deleting(self):
        entries = [self.entry("Active", kind="nexus", modid=1234, fileid=5)]
        self.catalog(entries)
        keep, gone = put(self.dl / "Active-1234-1-0-1700000000.7z"), put(self.dl / "Orphan-777-1-0-1700000000.7z", b"orphan")
        put(self.mo2 / "mods" / "Leftover" / "l.esp")
        self.ctx.provenance = Path(self.base, "blocker", "ledger.json")
        Path(self.base, "blocker").write_text("x", encoding="utf-8")
        with quiet(), self.assertRaises(OSError): modops.prune(self.ctx, entries, archives=True)
        self.assertTrue(gone.exists() and (self.mo2 / "mods" / "Leftover").is_dir())  # a failed ledger write deletes nothing
        self.ctx.provenance = Path(self.base, "ledger.json")
        with quiet(): rep = modops.prune(self.ctx, entries, archives=True)
        self.assertEqual((True, False, ["Orphan-777-1-0-1700000000.7z"], ["Leftover"]), (keep.exists(), gone.exists(), rep["archives"], rep["mods"]))
        hit = modops.resolve_provenance(hashlib.sha256(b"orphan").hexdigest(), modops.provenance_rows(self.ctx.provenance))
        self.assertEqual(("evicted", "777", 6), (hit["status"], str(hit["modid"]), hit["size_bytes"]))
        self.assertEqual("evicted", modops.resolve_provenance("local:leftover", modops.provenance_rows(self.ctx.provenance))["status"])

    def test_g7_skypatcher_overlay_survives_prune_in_zh_only(self):
        put(self.mo2 / "mods" / modops.SP_NAMES_MOD / "SKSE/Plugins/SkyPatcher/w.ini")
        victims = lambda: [p.name for p in modops._prune_plan(self.ctx, [], False)[2]["mods"]]
        self.assertNotIn(modops.SP_NAMES_MOD, victims())
        with mock.patch.object(self.ctx, "lang", "en", create=True): self.assertIn(modops.SP_NAMES_MOD, victims())
        (self.mo2 / "mods" / modops.SP_NAMES_MOD / "SKSE/Plugins/SkyPatcher/w.ini").unlink()
        self.assertIn(modops.SP_NAMES_MOD, victims())

    def test_g7_prune_keeps_the_canonical_uid_of_a_known_archive(self):
        self.catalog([])
        led = Path(self.base, "ledger.json")
        self.ctx.provenance = led
        put(self.dl / "GhOnly-1.0.zip", b"ghonly")
        modops.record_provenance(led, "installed", {"uid": "github:a/b:v1/GhOnly-1.0.zip", "name": "GhOnly", "kind": "github", "repo": "a/b", "archive": "GhOnly-1.0.zip", "sha256": hashlib.sha256(b"ghonly").hexdigest()})
        with quiet(): modops.prune(self.ctx, [], archives=True)  # known non-Nexus archive alone: no unbound mid NameError
        self.assertEqual([("github:a/b:v1/GhOnly-1.0.zip", "github", None, "evicted")], [(r["uid"], r["kind"], r["modid"], r["status"]) for r in modops.provenance_rows(led)])
        put(self.dl / "AA-Unknown-777-1-0-1700000000.7z", b"unk777")
        put(self.dl / "ZZ-GhTwo-999-1-0-1700000000.zip", b"ghtwo")
        modops.record_provenance(led, "installed", {"uid": "github:c/d:v2/ZZ-GhTwo-999-1-0-1700000000.zip", "name": "GhTwo", "kind": "github", "repo": "c/d", "archive": "ZZ-GhTwo-999-1-0-1700000000.zip", "sha256": hashlib.sha256(b"ghtwo").hexdigest()})
        with quiet(): modops.prune(self.ctx, [], archives=True)  # unknown Nexus before known GitHub: no cross-row modid leak
        by_uid = {r["uid"]: r for r in modops.provenance_rows(led)}
        self.assertIsNone(by_uid["github:c/d:v2/ZZ-GhTwo-999-1-0-1700000000.zip"]["modid"])
        self.assertEqual("777", str(modops.resolve_provenance(hashlib.sha256(b"unk777").hexdigest(), modops.provenance_rows(led))["modid"]))

    def test_evict_rows_tombstones_custom_catalogue_only(self):
        blocked = int(next(iter(src._slots_cfg()["blocked_modids"])))
        entries = [self.entry("Bad", kind="nexus", modid=blocked, fileid=1), self.entry("Guide", kind="nexus", modid=42, fileid=2),
                   self.entry("Good", kind="nexus", modid=43, fileid=3, plugins=["Good.esp"]), self.entry("Gen", kind="generated")]
        self.catalog(entries)
        put(self.mo2 / "mods" / "Guide" / "readme.txt")
        put(self.mo2 / "mods" / "Guide" / "images" / "a.png")
        (self.mo2 / "mods" / "Gen").mkdir()
        repo = ROOT / "config" / "modlist-catalog.json"
        before = repo.read_bytes()
        with mock.patch.object(self.ctx, "catalogue", repo): self.assertEqual(["bad", "guide"], modops.evict_rows(self.ctx, entries))
        self.assertEqual(before, repo.read_bytes())
        self.assertEqual(["bad", "guide"], modops.evict_rows(self.ctx, entries))
        rows = {e["name"]: e for e in modops.load_json(self.base / "catalog.json")["entries"]}
        self.assertEqual(({"name": "Bad", "modid": blocked, "repo": None, "enabled": False, "evicted": "blocked"}, "INCOMPLETE", True), (rows["Bad"], rows["Guide"]["evicted"], rows["Good"]["enabled"]))
        self.assertEqual({"evicted"}, {r["status"] for r in modops.provenance_rows(modops.prov_path(self.ctx))})
        self.assertIn("Guide", [p.name for p in modops._prune_plan(self.ctx, modops.read_catalogue(self.ctx), False)[2]["mods"]])

class RefillDisplacementPulse(FakeMO2, unittest.TestCase):
    def update(self, tier, live):
        self.args.expand = True
        with mock.patch.object(modops, "read_catalogue", return_value=[{"name": f"m{i}"} for i in range(live)]), mock.patch.object(lean, "run"), \
                mock.patch.object(size, "profile_size", return_value=tier), mock.patch.object(modops, "detect_updates", return_value=[]), \
                mock.patch.object(src, "check_mirror_updates", return_value=[]), mock.patch.object(src, "curate_tier_batch") as cur, quiet():
            modops.run_update(self.args)
        return [c.kwargs["target_count"] for c in cur.call_args_list]

    def test_vacancy_refill_only_above_verified_tier_with_open_slots(self):
        self.assertEqual(([10], [], [], [500]), (self.update(2000, 1990), self.update(2000, 2000), self.update(1000, 10), self.update(4000, 1000)))

    def test_global_refill_fills_the_emptiest_genre_first(self):
        gs = self.base / "gs.json"
        gs.write_text(json.dumps({"schema": "modops.global-sources.v1", "curated_entries": [
            {"name": "Busy Mod", "category": "B", "url": "https://example.invalid/b.7z", "sha256": SHA_A},
            {"name": "Empty Mod", "category": "A", "url": "https://example.invalid/a.7z", "sha256": SHA_B}]}), encoding="utf-8")
        existing = [{"name": f"b{i}", "category": "B"} for i in range(40)]
        pin = {"kind": "github", "repo": "o/r", "tag": "1", "archive": "a.7z", "url": "https://github.com/o/r/releases/download/1/a.7z", "sha256": SHA_B}
        with mock.patch.object(src, "resolve_preferred_source", return_value=pin):
            out, _ = src._curate_global_first(self.ctx, {"entries": existing}, {}, existing, 2000, 1, global_sources_path=gs, excl_pats=[], used_ids=set(),
                                              used_names={e["name"] for e in existing}, used_plugs=set(), calls=[0], cap=5)
        self.assertEqual(["A"], [o["category"] for o in out])

    def spec(self, *, endorse=20000, name="Shiny Textures", needed=False, age_days=900):
        rows = [self.entry("Old Textures", kind="nexus", modid=500, fileid=1, category=TEX, file_date_epoch=int(time.time()) - age_days * 86400)]
        self.catalog(rows + ([self.entry("User", kind="nexus", modid=501, fileid=2, category=TEX, requires=["Old Textures"], file_date_epoch=int(time.time()))] if needed else []))
        (slots := self.base / "slots.json").write_text(json.dumps({"schema": "modops.renewal-slots.v1", "slots": [], "policy": {"auto_replace_stale_same_category": True, "staleness_months": 18},
                                                                     "tier_expansion_categories": [{"category": TEX, "nexus_category": "Textures"}]}), encoding="utf-8")
        node = {"modId": 900, "name": name, "summary": "landscape retexture", "endorsements": endorse}
        return src.discover_renewal_spec(self.ctx, discover=True, save_mode="clean_save", slots_path=slots, query_fn=lambda *_a, **_k: {"mods": {"nodes": [node]}},
                                         files_fn=lambda *_a: [{"fileId": 9001, "name": "Main", "category": "MAIN", "version": "1"}], contents_fn=lambda *_a: [])

    def test_stale_incumbent_yields_only_to_a_peer_two_tiers_above(self):
        ids = lambda sp: [c["id"] for c in sp["slots"].get("stale-500", {}).get("candidates", ())]
        self.assertEqual(["inst-500", "nx-900"], ids(self.spec()))
        for label, kw in (("one tier", {"endorse": 5000}), ("patch", {"name": "Shiny Textures - SkyPatcher Patch"}), ("not aged", {"age_days": 100})):
            with self.subTest(label):
                sp = self.spec(**kw)
                self.assertEqual(["inst-500"], ids(sp))
                self.assertIn("nx-900", [p["id"] for p in sp["peers"].get("stale-500", ())])  # stays advisory
        self.assertNotIn("stale-500", self.spec(needed=True)["slots"])  # a depended-upon incumbent is never displaced

    def test_community_pulse_weekly_cache_and_advisory_topics(self):
        calls, seen = [0], []
        repos = {"trustedguy": [{"full_name": "trustedguy/Thing"}], "topic:skse": [{"full_name": "someone/CoolPlugin"}, {"full_name": "x/Forked", "fork": True}]}
        fn = lambda a: (seen.append(a), repos[a])[1]
        gcfg, gm = {"trusted_github_authors": ["trustedguy"], "github_topics": {"skse": "2 UI, HUD, QoL"}}, {}
        with quiet() as out: names = [r["repo"] for r in src._author_rows(gcfg, gm, [], calls, 10, fn)]
        self.assertEqual((["trustedguy/Thing"], True), (names, "advisory someone/CoolPlugin" in out.getvalue()))
        self.assertTrue(all(k.endswith(time.strftime(":%G-%V")) for k in gm))
        rows = list(src._author_rows({**gcfg, "github_topics_auto_adopt": True}, gm, [], calls, 10, fn))
        self.assertEqual((2, [("someone/CoolPlugin", "2 UI, HUD, QoL")]), (calls[0], [(r["repo"], r["category"]) for r in rows if r["discovered"].startswith("topic:")]))
        with mock.patch.object(src.time, "strftime", return_value="2099-01"), quiet(): list(src._author_rows(gcfg, gm, [], calls, 10, fn))
        self.assertEqual(4, calls[0])  # a new ISO week lists every key again
        with mock.patch.object(modops, "request_json", return_value={"items": [{"full_name": "a/b"}]}) as rq:
            self.assertEqual([{"full_name": "a/b"}], src._gh_author_repos("topic:skse"))
        self.assertIn("/search/repositories?q=topic:skse+stars:>=25+pushed:>", rq.call_args.args[0])

if __name__ == "__main__":
    unittest.main()
