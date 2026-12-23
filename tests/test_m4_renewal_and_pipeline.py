"""M4: renewal quarantine and best-in-slot scoring (modops_size), impact graph (modops_build_pipeline)."""
import json, os, shutil, struct, tempfile, unittest, zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import fixture  # noqa: F401
import modops, modops_build_pipeline as bp, modops_size as R
GIB, SHA = 1 << 30, "ab" * 32

class ImpactGraphTests(unittest.TestCase):
    def test_topo_order_and_validation(self):
        order = bp.topo_order()
        self.assertEqual((sorted(order), 16), (sorted(bp.STAGES), len(order)))
        self.assertTrue(all(order.index(d) < order.index(s) for s, (deps, _) in bp.STAGES.items() for d in deps))
        for bad, msg in (({"a": (("b",), ()), "b": (("a",), ())}, "cycle"), ({"a": (("zz",), ())}, "unknown")):
            with self.assertRaisesRegex(ValueError, msg): bp.topo_order(bad)
    def test_renewal_impact_answers_from_the_rule_table(self):
        run = lambda *paths: set(bp.plan_incremental_tools(None, {"M": [{"path": p, "hash": "1"} for p in paths]})["run"])
        self.assertEqual({"pgpatcher"}, run("Textures\\Armor\\Iron\\cuirass.dds"))
        self.assertEqual(set(), run("README.txt", "meshes/actors/character/animations/OpenAnimationReplacer/x/a.hkx"))
        self.assertEqual({"loot", "new_game"}, run("SKSE/Plugins/Other.dll"))
        self.assertTrue({"loot", "easynpc", "dyndolod", "grass"} <= run("Unknown.esp") and not {"pandora", "bodyslide"} & run("Unknown.esp"))
cand = lambda cid, **kw: dict({"id": cid, "pin_verified": True, "quality_tier": 1, "save_safe": True}, **kw)
decide = lambda current, *cands, **slot: R.plan_slot_renewals({"s": dict({"current": current, "candidates": list(cands)}, **slot)})["s"]
def pex(*strings):
    head = b"\xfa\x57\xc0\xde" + bytes(12) + b"\x00\x00" * 3
    return head + struct.pack(">H", len(strings)) + b"".join(struct.pack(">H", len(s)) + s.encode("cp1252") for s in strings)

class RenewalScorerTests(unittest.TestCase):
    def test_gates_and_decisions(self):
        old = cand("old")
        self.assertEqual(("BLOCKED_RUNTIME_INCOMPAT", "new"),
                         (lambda d: (d["decision"], d["id"]))(decide("old", old,
                                                                     cand("new", quality_tier=3, dll=True, runtimes=["1.6.1170"]))))
        self.assertEqual("UPGRADE_REPLACE",
                         decide("old", old, cand("new", quality_tier=3, dll=True, runtimes=["1.7.104"]), save_locked=False)["decision"])
        for pin in (False, "yes"): self.assertEqual("BLOCKED_UNVERIFIED_SOURCE",
                                                    decide("old", old, cand("new", quality_tier=3, pin_verified=pin))["decision"])
        for a, b in (("DAR", "OAR"), ("Nemesis", "Pandora"), ("NSF", "CrashLoggerNG")): self.assertEqual(("UPGRADE_REPLACE", b),
                (lambda d: (d["decision"], d["id"]))(decide(a, cand(a), cand(b, supersedes=[a]))))
        unsafe = (old, cand("new", quality_tier=3, save_safe=False))
        self.assertEqual(["BLOCKED_SAVE_LOCK", "UPGRADE_REPLACE", "UPGRADE_REPLACE"],
                         [decide("old", *unsafe)["decision"], decide("old", *unsafe, save_locked=False)["decision"],
                          decide(None, unsafe[1])["decision"]])
        self.assertEqual(["KEEP_CURRENT", "KEEP_CURRENT", "KEEP_CURRENT", "BLOCKED_RUNTIME_INCOMPAT"], [decide("old", cand("old", quality_tier=2), cand("new", quality_tier=2))["decision"], decide("old", old)["decision"],
                         decide("old", cand("old", quality_tier=2), cand("new", quality_tier=3, known_defects=2))["decision"], decide("old", cand("old", dll=True, runtimes=["1.5.97"]))["decision"]])
        d = decide("NSF", cand("NSF", dll=True, runtimes=["1.5.97"]), cand("Fork", quality_tier=3, pin_verified=False),
                   cand("CrashLoggerNG", supersedes=["NSF"], dll=True, runtimes=["1.7.104"]))
        self.assertEqual(("UPGRADE_REPLACE", "CrashLoggerNG"), (d["decision"], d["id"]))
    def test_score_weights_ties_and_duplicates(self):
        self.assertEqual((5, 54, 80),
                         (R.score(cand("x", known_defects=1)), R.score(cand("a", quality_tier=2, cht_coverage=0.5, esl=True, full_slots=2)),
                          R.score(cand("b", quality_tier=9, cht_coverage=4))))
        self.assertEqual(["a", "z"], [r["id"] for r in R.score_slot_candidates({"candidates": [cand("z"), cand("a")]})])
        with self.assertRaisesRegex(ValueError, "duplicate"): R.score_slot_candidates({"candidates": [cand("a"), cand("a")]})
    def test_soft_dependencies_orphans_new_game_and_invalidation(self):
        files = {"Scripts/PatchQuest.pex": pex("GetFormFromFile", "ModA.esp", "Debug"), "Scripts/Plain.pex": pex("ModA.esp", "Trace"),
                 "SKSE/Plugins/Tweaks_DISTR.ini": b"Spell = 0x800~ModA.esp|NONE\n", "SKSE/Plugins/x.dll": b"\x00ModB.esm\x00", "meshes/m.nif": b"ModA.esp"}
        self.assertEqual({"moda.esp": ["SKSE/Plugins/Tweaks_DISTR.ini", "Scripts/PatchQuest.pex"], "modb.esm": ["SKSE/Plugins/x.dll"]},
                         R.soft_dependencies(files))
        with self.assertRaises(ValueError): R.soft_dependencies({"a.pex": b"nope"})
        old, new = cand("old", plugins=["ModA.esp"]), cand("new", quality_tier=3, plugins=["ModB.esp"])
        self.assertEqual("SUPERSESSION_ORPHANED_PATCHES",
                         R.plan_slot_renewals({"s": {"current": "old", "candidates": [old, new], "save_locked": False}},
                                              soft_refs={"moda.esp": ["x.pex"]})["s"]["decision"])
        ok = decide("old", old, cand("new", quality_tier=3, plugins=["ModA.esp", "ModB.esp"]), save_locked=False)
        self.assertEqual(("UPGRADE_REPLACE", ["pandora_output", "oar_cache", "community_shaders_cache"]),
                         (ok["decision"], ok["invalidate_before_wave"]))
        self.assertEqual(["RENEWAL_REQUIRES_NEW_GAME"] * 2,
                         [decide("old", old, new)["decision"],
                          decide("old", cand("old"), cand("new", quality_tier=3, plugins=["N.esl"]))["decision"]])
        self.assertNotIn("invalidate_before_wave", decide("old", old, new))

def unit(**over): return dict({"schema": R.RENEWAL_SCHEMA, "unit_id": "visuals-w1", "tier": 2000, "wave_index": 1,
                               "replaces_mods": ["Old Mod"], "adds_entries": [{"name": "New Mod"}], "save_safe": True,
                               "rollback_snapshot_required": True}, **over)
def make_stages(log, fails=None, crash_at=None):
    fails = dict(fails or {})
    def stage(name):
        def run():
            log.append(name)
            if name == crash_at: raise KeyboardInterrupt("killed")
            if fails.get(name, 0) > 0:
                fails[name] -= 1
                return False
            return True
        return run
    return {**{s: stage(s) for s in R.STAGES}, "rollback": lambda rec: log.append(("rollback", rec["stage"], tuple(rec["done"])))}
def tes4(flags=0, ids=(0x800,), grup=True):
    recs = b"".join(b"WEAP" + struct.pack("<IIIIHH", 4, 0, fid, 0, 44, 0) + b"\0" * 4 for fid in ids)
    hedr = b"HEDR" + struct.pack("<HfiI", 12, 1.71, len(ids), 0x900)
    return b"TES4" + struct.pack("<IIIIHH", len(hedr), flags, 0, 0, 44,
                                 0) + hedr + (b"GRUP" + struct.pack("<I4sIHHI", 24 + len(recs), b"WEAP", 0, 0, 0,
                                                                    0) + recs if grup else recs)

class Temp(unittest.TestCase):
    SAVE = ["Skyrim.esm", "Old.esp"]
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="m4-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
    def mkdir(self, name, payload):
        (d := self.tmp / name).mkdir(parents=True)
        (d / "f.txt").write_text(payload, encoding="utf-8")
        return d
    def run_unit(self, stages, u=None, masters=None, plugins=None, snapshot=None, invariance=None):
        return R.run_renewal_unit(u or unit(), stages, self.tmp / "state", save_masters=masters or (lambda: list(self.SAVE)), new_plugins=plugins or ["Skyrim.esm", "Old.esp", "New.esp"],
                                  snapshot=snapshot or (lambda: "snap-1"), invariance=invariance or (lambda: {"status": "PASS"}))
    def quarantine(self): return json.loads((self.tmp / "state" / R.QUARANTINE_FILE).read_text(encoding="utf-8"))["units"]
    def journals(self): return list((self.tmp / "state").glob("*.journal.json"))
    def zip(self, members):
        with zipfile.ZipFile(path := self.tmp / f"a{len(list(self.tmp.glob('*.zip')))}.zip", "w") as zf:
            for name, data in members: zf.writestr(name, data)
        return path

class RenewalQuarantineTests(Temp):
    def test_unit_and_wave_schema(self):
        self.assertEqual([], R.validate_unit(unit()))
        for key, value in (("schema", "v0"), ("unit_id", "../x"), ("tier", 2100), ("tier", True), ("wave_index", 7), ("wave_index", 0),
                           ("replaces_mods", [""]), ("adds_entries", {}), ("save_safe", 1), ("rollback_snapshot_required", False)):
            self.assertEqual([f"SCHEMA_INVALID:{key}"], R.validate_unit(unit(**{key: value})), key)
        self.assertEqual((["SCHEMA_UNKNOWN_KEY:extra"], ["SCHEMA_INVALID:unit"]), (R.validate_unit(unit(extra=1)), R.validate_unit([])))
        waves = [unit(unit_id=f"u{i}", wave_index=i) for i in range(1, 7)]
        self.assertEqual(([], ["u7:SCHEMA_INVALID:wave_index"]),
                         (R.validate_waves(waves), R.validate_waves(waves + [unit(unit_id="u7", wave_index=7)])))
        self.assertEqual(["DUPLICATE_UNIT:u1", "DUPLICATE_WAVE:2000:3"],
                         R.validate_waves(waves + [unit(unit_id="u1", wave_index=2, tier=2500), unit(unit_id="z", wave_index=3)]))
    def test_tree_digest_refuses_links_and_hardlinks(self):
        src = self.mkdir("mod", "mesh")
        (src / "sub").mkdir()
        (src / "sub" / "a.dds").write_bytes(b"DDS ")
        os.link(src / "f.txt", self.tmp / "outside.txt")
        with self.assertRaisesRegex(ValueError, "STORE_HARDLINK_REFUSED"): R.tree_digest(src)
        (self.tmp / "outside.txt").unlink()
        try: os.symlink(src / "f.txt", src / "link.txt")
        except OSError: return
        with self.assertRaisesRegex(ValueError, "STORE_LINK_REFUSED"): R.tree_digest(src)
    def test_safe_extract(self):
        self.assertEqual({"files": 3, "bytes": 3},
                         R.safe_extract(self.zip([("Data/a.esp", b"x"), ("Data/sub/", b""), ("b.txt", b"yy")]), self.tmp / "out"))
        self.assertTrue((self.tmp / "out" / "b.txt").read_bytes() == b"yy" and (self.tmp / "out" / "Data" / "sub").is_dir())
        (link := zipfile.ZipInfo("lnk")).external_attr = 0o120777 << 16
        for bad in ("../evil.txt", "/abs.txt", "\\\\server\\x", "C:/x.txt", "a/../../x", "a.txt:stream", "a\\..\\..\\x", link, "./"):
            with self.assertRaisesRegex(ValueError, "ARCHIVE_MEMBER_REFUSED",
                                        msg=str(bad)): R.safe_extract(self.zip([("ok.txt", b"1"), (bad, b"x")]), self.tmp / "bad")
            self.assertFalse((self.tmp / "bad").exists(), bad)
        z = self.zip([(f"f{i}.txt", b"x") for i in range(3)])
        for kw in ({"max_files": 2}, {"max_bytes": 2}):
            with self.assertRaisesRegex(ValueError, "ARCHIVE_CAP_EXCEEDED"): R.safe_extract(z, self.tmp / "capped", **kw)
            self.assertFalse((self.tmp / "capped").exists())
        with mock.patch("warnings.warn"): dup = self.zip([("a.txt", b"1"), ("A.txt", b"2")])
        with self.assertRaises(FileExistsError): R.safe_extract(dup, self.tmp / "dup")
        self.assertFalse((self.tmp / "dup").exists())
    def test_save_lock_and_plugin_invariance(self):
        lock = R.save_lock_check(self.SAVE, ["skyrim.esm", "old.ESP", "New.esp"])
        self.assertEqual(("PASS", R.load_order_master_digest(self.SAVE)), (lock["status"], lock["load_order_master_digest"]))
        self.assertEqual(["QUARANTINED_SAVE_LOCK", "PASS", "SAVE_PLUGIN_LIST_UNVERIFIED"],
                         [R.save_lock_check(self.SAVE, ["Skyrim.esm"])["status"],
                          R.save_lock_check(self.SAVE, ["Skyrim.esm"], allow_save_loss=True)["status"],
                          R.save_lock_check(None, [])["status"]])
        self.assertEqual(((True, frozenset((0x800, 0x801))), (False, frozenset((0x800,)))),
                         (R.plugin_facts(tes4(0x200, (0x800, 0x801))), R.plugin_facts(tes4(grup=False))))
        for bad, code in ((tes4()[:-1], "PLUGIN_TRUNCATED"), (tes4() + b"\0", "PLUGIN_TRUNCATED"),
                          (b"TES3" + tes4()[4:], "PLUGIN_NOT_TES4"), (b"TES4", "PLUGIN_TRUNCATED")):
            with self.assertRaisesRegex(ValueError, code): R.plugin_facts(bad)
        base = {"A.esp": tes4(ids=(0x800,)), "B.esp": tes4(ids=(0x900,))}
        gate = lambda after, mode="active_save": R.plugin_invariance_gate(base, after, save_mode=mode)
        self.assertEqual({"status": "PASS", "changed": [], "requires": None},
                         gate({"a.ESP": base["A.esp"], "B.esp": base["B.esp"], "New.esp": tes4()}))
        for after in ({**base, "A.esp": tes4(0x200, (0x800,))}, {**base, "A.esp": tes4(ids=(0x001,))},
                      {"B.esp": base["B.esp"], "Merged.esp": tes4(ids=(0x800, 0x801))}):
            self.assertEqual({"status": "BLOCKED_ACTIVE_SAVE", "changed": ["a.esp"]}, gate(after))
            for mode in ("clean_save", "new_game"): self.assertEqual({"status": "PASS", "changed": ["a.esp"], "requires": mode},
                                                                     gate(after, mode))
        self.assertEqual(("SAVE_MODE_INVALID", "PLUGIN_UNREADABLE"),
                         (gate(base, "keep")["status"], gate({**base, "A.esp": b"junk"})["status"]))
    def test_run_promotes_retries_quarantines_and_rolls_back(self):
        log = []
        self.assertEqual(({"status": "PROMOTED", "unit_id": "visuals-w1", "attempts": 1}, list(R.STAGES), []),
                         (self.run_unit(make_stages(log)), log, self.journals()))
        log = []
        self.assertEqual((2, ["R0", "R1", "R2", "R3", "R4", "R2", "R3", "R4", "R5", "R6", "R7", "R8"]),
                         (self.run_unit(make_stages(log, {"R4": 1}))["attempts"], log))
        log = []
        res = self.run_unit(make_stages(log, {"R5": 2}))
        self.assertEqual((("QUARANTINED", "R5_FAILED"), ("rollback", "R5", ("R0", "R1", "R2", "R3", "R4")), 1, []),
                         ((res["status"], res["reason"]), log[-1], self.quarantine()[0]["attempt"], self.journals()))
        self.assertNotIn("R7", log)
        for stage in ("R0", "R1", "R7", "R8"):
            log = []
            self.assertEqual((f"{stage}_FAILED", 1),
                             (self.run_unit(make_stages(log, {stage: 1}), u=unit(unit_id=f"u-{stage}"))["reason"], log.count(stage)))
        self.assertEqual(5, len(self.quarantine()))
    def test_save_lock_drift_snapshot_and_invariance_block_promotion(self):
        log = []
        self.assertEqual(("QUARANTINED_SAVE_LOCK", [], "SAVE_PLUGIN_LIST_UNVERIFIED"),
                         (self.run_unit(make_stages(log), plugins=["Skyrim.esm", "New.esp"])["reason"], log,
                          self.run_unit(make_stages([]), masters=lambda: None)["reason"]))
        reads = iter([self.SAVE, self.SAVE + ["Played.esp"]])
        self.assertEqual("SAVE_LOCK_DRIFT",
                         self.run_unit(make_stages(log := []), masters=lambda: list(next(reads)),
                                       plugins=self.SAVE + ["Played.esp"])["reason"])
        self.assertNotIn("R7", log)
        stages, rolled = make_stages(log := [], {"R5": 2}), []
        stages["rollback"] = rolled.append
        self.assertEqual(("R5_FAILED", "snapshot", "snap-9"),
                         (self.run_unit(stages, snapshot=lambda: log.append("snapshot") or "snap-9")["reason"], log[0],
                          rolled[0]["snapshot"]))
        def broken(): raise OSError(28, "disk full")
        self.assertEqual(("SNAPSHOT_FAILED:OSError", [], []),
                         (self.run_unit(make_stages(log := []), snapshot=broken)["reason"], log, self.journals()))
        asked, verdict = [], {"status": "BLOCKED_ACTIVE_SAVE", "changed": ["a.esp"]}
        res = self.run_unit(make_stages(log := []), invariance=lambda: asked.append(log[-1]) or verdict)
        self.assertEqual(("PLUGIN_INVARIANCE_BLOCKED_ACTIVE_SAVE", ["R6"], ("rollback", "R7", ("R0", "R1", "R2", "R3", "R4", "R5", "R6"))),
                         (res["reason"], asked, log[-1]))
        self.assertEqual(("PLUGIN_INVARIANCE_None", "PROMOTED"),
                         (self.run_unit(make_stages([]), u=unit(unit_id="v2"), invariance=lambda: None)["reason"],
                          self.run_unit(make_stages([]), u=unit(unit_id="v3"))["status"]))
    def test_schema_pending_journal_and_crash_reconcile(self):
        log = []
        self.assertEqual(("SCHEMA_INVALID", []), (self.run_unit(make_stages(log), u=unit(wave_index=9))["status"], log))
        with self.assertRaises(KeyboardInterrupt): self.run_unit(make_stages(log, crash_at="R3"))
        with self.assertRaisesRegex(RuntimeError, "RENEWAL_JOURNAL_PENDING"): self.run_unit(make_stages(log))
        rolled = []
        out = R.reconcile_renewal_journals(self.tmp / "state", lambda rec: rolled.append((rec["stage"], rec["done"])))
        self.assertEqual(([("R3", ["R0", "R1", "R2"])], "INTERRUPTED_AT_R3", []), (rolled, out[0]["reason"], self.journals()))
        (self.tmp / "state" / "renewal-x.journal.json").write_text("[]", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "RENEWAL_JOURNAL_CORRUPT"): R.reconcile_renewal_journals(self.tmp / "state",
                rolled.append)
        (self.tmp / "state" / "renewal-x.journal.json").unlink()
        (self.tmp / "state" / R.QUARANTINE_FILE).write_text("[]", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "QUARANTINE_FILE_CORRUPT"): self.run_unit(make_stages([]), plugins=["Skyrim.esm"])
    def test_profile_snapshot_roundtrip(self):
        prof, ow, snaps = self.tmp / "profile", self.tmp / "overwrite", self.tmp / "snaps"
        prof.mkdir()
        (ow / "SKSE").mkdir(parents=True)
        for n in ("modlist.txt", "plugins.txt"): (prof / n).write_text(n, encoding="utf-8")
        (ow / "SKSE" / "gen.ini").write_text("gen", encoding="utf-8")
        snap = R.snapshot_profile(prof, ow, snaps, "u1")
        (prof / "modlist.txt").write_text("changed", encoding="utf-8")
        (prof / "loadorder.txt").write_text("new", encoding="utf-8")
        shutil.rmtree(ow)
        (ow / "x").mkdir(parents=True)
        R.restore_profile_snapshot(snap, prof, ow)
        self.assertEqual((["u1"], "modlist.txt", False, ["SKSE", "SKSE/gen.ini"]),
                         ([p.name for p in snaps.iterdir()], (prof / "modlist.txt").read_text(encoding="utf-8"),
                          (prof / "loadorder.txt").exists(), sorted(p.relative_to(ow).as_posix() for p in ow.rglob("*"))))
        with self.assertRaisesRegex(FileExistsError, "SNAPSHOT_EXISTS"): R.snapshot_profile(prof, ow, snaps, "u1")
        for victim in (Path(snap) / "plugins.txt", Path(snap) / "overwrite" / "SKSE" / "gen.ini"):
            good = victim.read_bytes()
            victim.write_bytes(b"tampered")
            with self.assertRaisesRegex(RuntimeError, "SNAPSHOT_CORRUPT"): R.restore_profile_snapshot(snap, prof, ow)
            victim.write_bytes(good)

def receipts():  # shaped like the live ModOps-Main receipts: nested counts, facts in sibling files, no size or catalogue stamp
    vistas = {v: {"median_fps": 72.0, "p1_low_fps": 50.0} for v in ("whiterun", "riften", "windhelm")}
    return {"modops-capacity.json": {"schema": "modops.capacity.v1", "counts": {"full": 244, "light": 3800},
                                     "over_capacity": False, "budget_measurement": {"provisional_plugins": []}},
            "modops-refcount.json": {"spec_count": 700_000, "spec_threshold": 800_000, "status": "REPORT"},
            "modops-plugincheck.json": {"schema": "modops.plugincheck.v1", "status": "WATCH", "watch": ["THGF.esp"]},
            "modops-deleted-records.json": {"schema": "modops.deleted-records.v1", "status": "WARN",
                                            "unresolved_form_ids": {}},
            "modops-verify.json": {"schema": "modops.verify.v1", "result": "VERIFY_PASS", "launch_attempts": 1,
                                   "game_closed": True, "profile_restored": True},
            "modops-done.json": {"schema": "modops.done.v1", "status": "DONE",
                                 "rows": [{"id": "verify", "status": "DONE"}]},
            "modops-finalscan.json": {"schema": "modops.finalscan.v1", "ok": True},
            "modops-c1.json": {"schema": "modops.c1.v1", "fg_ab": {"worst": 1.1}, "vistas": vistas},
            "modops-readback.json": {"status": "PASS", "differences": [], "runtime_settings": {"status": "PASS"}},
            "modops-world.json": {"schema": "modops.worldqa.v5", "status": "PASS", "crashed": False,
                                  "save_check": {"status": "PASS"}},
            "modops-size.json": {"schema": "modops.size.v1", "size": 2000}}
WORLD = {"schema": "modops.worldqa.v5", "status": "PASS", "crashed": False, "save_check": {"status": "PASS"}}
GATED = [name for _, name, _ in R.RECEIPT_GATES]

class PromotionReceiptTests(Temp):
    def check(self, docs, target=2000, current=1500, sha=SHA, **stamp):
        shutil.rmtree(d := self.tmp / "profile", ignore_errors=True)
        d.mkdir()
        for name, doc in docs.items():
            if doc is not None: (d / name).write_text(json.dumps(dict(doc, **stamp)), encoding="utf-8")
        return R.verify_tier_promotion_receipts(d, target, verified_max=current, catalogue_sha256=sha)
    def failed(self, change):
        change(docs := receipts())
        return [x.split(":", 1)[1] for x in self.check(docs)["failed"]]
    def test_receipts_gate_one_step(self):
        self.assertEqual({"status": "PASS", "failed": [], "verified_max": 2000}, self.check(receipts()))
        for fg_ab, extra, status in ((None, {}, "PASS"), ({"worst": 1.6}, {"fg_rollback": True, "selected_fg": False}, "PASS"),
                                     ({"worst": 1.3}, {}, "FAIL"), ({"worst": 1.6}, {"fg_rollback": True, "selected_fg": True}, "FAIL")):
            docs = receipts()
            docs["modops-c1.json"].update(fg_ab=fg_ab, **extra)
            self.assertEqual(status, self.check(docs)["status"], (fg_ab, extra))  # a C1 FG rollback passes on its FG-off winner
        self.assertEqual((["TIER_STEP"], "CATALOGUE_SHA256"),
                         (self.check(receipts(), current=1250)["failed"], self.check(receipts(), sha="AB" * 32)["failed"][0]))
        stamped = [self.check(receipts(), **kw) for kw in ({"size": 1500}, {"catalogue_sha256": "cd" * 32},
                                                           {"size": 2000, "catalogue_sha256": SHA})]
        self.assertEqual([(1500, 7), (1500, 7), (2000, 0)],
                         [(r["verified_max"], len(r["failed"])) for r in stamped])  # a stamp, where present, must match
        for name in GATED:
            res = self.check({**receipts(), name: None})
            self.assertTrue((res["status"], len(res["failed"]), res["verified_max"]) == ("FAIL", 1,
                                                                                         1500) and res["failed"][0].endswith(name), name)
        siblings = {"modops-size.json": GATED, "modops-refcount.json": ["modops-capacity.json"], "modops-finalscan.json": ["modops-done.json"],
                    "modops-deleted-records.json": ["modops-plugincheck.json"]}
        for name, hit in siblings.items(): self.assertEqual(hit, self.failed(lambda d: d.update({name: None})), name)
    def test_each_gate_rejects_its_own_breach(self):
        def put(name, path, value):
            def change(docs):
                *parents, key = path.split(".")
                node = docs[name]
                for p in parents: node = node[p]
                node[key] = value
            return change
        cases = (("capacity", "modops-capacity.json", "counts.full", 245), ("capacity", "modops-capacity.json", "counts.light", 3801),
                 ("capacity", "modops-capacity.json", "budget_measurement.provisional_plugins", ["x.esp"]),
                 ("capacity", "modops-capacity.json", "over_capacity", True), ("capacity", "modops-refcount.json", "spec_count", 800_000),
                 ("plugincheck", "modops-plugincheck.json", "status", "REVIEW"), ("plugincheck", "modops-deleted-records.json", "status", "FAIL"),
                 ("plugincheck", "modops-deleted-records.json", "unresolved_form_ids", {"a.esp": 1}),
                 ("verify", "modops-verify.json", "launch_attempts", 2), ("verify", "modops-verify.json", "schema", "modops.verify.v3"),
                 ("verify", "modops-verify.json", "result", "POST_VERIFY_FAILED"), ("done", "modops-done.json", "status", "NOT_DONE"),
                 ("done", "modops-done.json", "rows", [{"id": "lod", "status": "NOT_DONE"}]), ("done", "modops-finalscan.json", "ok", False),
                 ("readback", "modops-readback.json", "differences", [{"key": "x"}]), ("readback", "modops-readback.json", "status", "FAIL"),
                 ("world", "modops-world.json", "save_check.status", "FAIL"), ("world", "modops-world.json", "crashed", True),
                 ("world", "modops-world.json", "status", "UNVERIFIED"), ("world", "modops-world.json", "save_check", {"status": "FAIL"}),
                 ("done", "modops-done.json", "rows", [{"id": "second_go", "status": "NOT_DONE"}]),
                 ("c1", "modops-c1.json", "status", "FAIL"), ("c1", "modops-c1.json", "status", "UNVERIFIED"))
        for gate, name, path, value in cases: self.assertEqual([f"modops-{gate}.json"], self.failed(put(name, path, value)), (name, path))
        self.assertEqual(["modops-c1.json"], self.failed(put("modops-c1.json", "vistas.riften.p1_low_fps", 29.9)))
        done = lambda **kw: lambda d: d.update({"modops-done.json": {"schema": "modops.done.v1", "status": "DONE", **kw}})
        self.assertEqual(([], ["modops-done.json"], ["modops-done.json"]), (self.failed(done(open_rows=[])), self.failed(done(open_rows=[{"id": "lod"}])), self.failed(done())))  # open_rows alone decides; neither key fails closed
        legacy = {"modops-capacity.json": {"schema": "modops.capacity.v1", "full": 244, "light": 3800, "provisional": 0,
                                           "over_capacity": False, "reference_handles": 700_000},
                  "modops-plugincheck.json": {"status": "PASS", "unresolved_formids": 0, "deleted_records": "GATE_OK"},
                  "modops-verify.json": dict(receipts()["modops-verify.json"], schema="modops.verify.v2"),
                  "modops-readback.json": {"status": "PASS", "unexpected_overwrite": []}, "modops-world.json": WORLD}
        self.assertEqual([], self.failed(lambda d: d.update({**legacy, "modops-refcount.json": None, "modops-deleted-records.json": None})))


if __name__ == "__main__": unittest.main()
