"""Pillar 4: executable proofs of the project invariants (INV1-INV42)."""
from __future__ import annotations
import ast, contextlib, functools, hashlib, io, inspect, itertools, json, os, random, struct, subprocess, sys, tempfile, time, unittest, zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import ROOT, FakeMO2, FakeRenewal, modops, put
import modops_audit as audit, modops_autodebug as ad, modops_bashtags as bt, modops_hostlock as hl, modops_lod as lod, modops_nexus_api as nx, modops_size as size
import modops_sort as sort, modops_stability as st, modops_translate as tr, modops_vfs_engine as vfs
import modops_build_pipeline as bp, modops_conflict_patch as cp, modops_faceforward as ff, modops_requirements as rq, modops_sources as src, modops_tool_engine as te
import test_m5b_optimize_and_doctor as _os, test_p3_conflict_patch as cpt, test_smoke_compact as sc, test_p3_order_faces_textures as pf, test_property_bug_regressions as _p, test_smoke_translate as ts
from test_smoke_autodebug import minidump
from _helpers import group, plugin_bytes, record, sub, z

TOOLS = ROOT / "tools"
SEED = _p.SEED
@functools.lru_cache(maxsize=None)
def tree(name): return ast.parse((TOOLS / name).read_text(encoding="utf-8"))
def all_trees(): return [(p.name, tree(p.name)) for p in sorted(TOOLS.glob("*.py"))]
def func(name, fn): return next(n for n in ast.walk(tree(name)) if isinstance(n, ast.FunctionDef) and n.name == fn)
def calls(node, *names):
    return [c for c in ast.walk(node) if isinstance(c, ast.Call) and getattr(c.func, "id", getattr(c.func, "attr", None)) in names]
def first_line(node, *names): return min((c.lineno for c in calls(node, *names)), default=None)


class INV1SaveBackupBeforeLaunch(unittest.TestCase):
    """Every `moshortcut://:SKSE` launch is preceded by a save backup on all paths that reach it."""
    def test_every_launch_site_is_enumerated_and_guarded(self):
        sites = set()
        for name, t in all_trees():
            for fn in (n for n in ast.walk(t) if isinstance(n, ast.FunctionDef)):
                inner = [g for g in ast.walk(fn) if isinstance(g, ast.FunctionDef) and g is not fn]
                if any(isinstance(c, ast.Constant) and c.value == "moshortcut://:SKSE" for c in ast.walk(fn)) and not any(
                        isinstance(c, ast.Constant) and c.value == "moshortcut://:SKSE" for g in inner for c in ast.walk(g)): sites.add((name, fn.name))  # innermost function
        self.assertEqual({("modops.py", "launch"), ("modops_stability.py", "live_soak_probe"), ("modops_worldqa.py", "_run")}, sites)  # a new site must be proven here
        launch = func("modops.py", "launch")
        lit = next(c.lineno for c in ast.walk(launch) if isinstance(c, ast.Constant) and c.value == "moshortcut://:SKSE")
        self.assertLess(first_line(launch, "game_save_backup"), lit)
        attempt = next(n for n in ast.walk(tree("modops_stability.py")) if isinstance(n, ast.FunctionDef) and n.name == "attempt" and calls(n, "launcher"))
        self.assertLess(first_line(attempt, "backup_saves"), first_line(attempt, "launcher"))
        refs = [n for n in ast.walk(tree("modops_stability.py")) if isinstance(n, ast.Name) and n.id == "live_soak_probe"]
        self.assertEqual(1, len(refs))  # only as the default `launcher`, which runs inside attempt()
        wq = tree("modops_worldqa.py")
        self.assertEqual(["live_world_probe"], sorted({f.name for f in ast.walk(wq) if isinstance(f, ast.FunctionDef) and f.name != "_run" and calls(f, "_run")}))
        users = sorted({f.name for _, t in all_trees() for f in ast.walk(t) if isinstance(f, ast.FunctionDef) and calls(f, "live_world_probe")})
        self.assertEqual(["world_qa"], users)
        wqa = func("modops_worldqa.py", "world_qa")
        self.assertLess(first_line(wqa, "game_save_backup"), first_line(wqa, "live_world_probe"))

    def test_launch_budget_refuses_without_a_backup_manifest(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(modops, "backup_saves", return_value=d):
            ctx = SimpleNamespace(_go_launch_budget=modops.GameLaunchBudget())
            self.assertRaisesRegex(modops.ModopsError, "manifest missing", modops.game_save_backup, ctx)
            (Path(d) / "manifest.json").write_text("{}", encoding="utf-8")
            self.assertEqual(Path(d), modops.game_save_backup(ctx))


class INV2AtomicGameRoot(unittest.TestCase):
    def test_root_copies_are_durable_atomic_and_lod_recovery_follows_the_snapshot(self):
        root_copy = func("modops.py", "_root_copy")
        self.assertTrue(any(k.arg == "durable" and getattr(k.value, "value", None) is True for c in calls(root_copy, "atomic_replace_bytes") for k in c.keywords))
        for fn in ("ensure_skse", "ensure_engine_part2"):
            node = func("modops.py", fn)
            self.assertEqual([], calls(node, "copy", "copy2", "copyfile", "copyfileobj", "write_bytes"), fn)
            self.assertTrue(calls(node, "_root_copy"), fn)
        go = inspect.getsource(modops.run_go)
        self.assertLess(go.index("snap=snapshot("), go.index("recover_killed_lod("))
        self.assertLess(go.index("snap=snapshot("), go.index("load_pending_lod("))
        with tempfile.TemporaryDirectory() as d:
            src, dst = Path(d) / "s.dll", Path(d) / "d.dll"
            src.write_bytes(b"MZ" + os.urandom(64))
            dst.write_bytes(b"MZ")  # truncated by a killed copy
            with mock.patch.object(modops.shutil, "copy2", side_effect=AssertionError("non-atomic copy")): modops._root_copy(src, dst)
            self.assertEqual(src.read_bytes(), dst.read_bytes())


class INV3HashBeforeInstall(unittest.TestCase):
    def test_renew_install_refuses_every_archive_without_a_matching_pin(self):
        self.assertEqual(1, len(calls(tree("modops_size.py"), "_unpack_candidate")))  # the only renew --execute install path
        with tempfile.TemporaryDirectory() as d:
            arc = Path(d) / "m.zip"
            with zipfile.ZipFile(arc, "w") as z: z.writestr("a.esp", b"TES4")
            sha, md5 = hashlib.sha256(arc.read_bytes()).hexdigest(), hashlib.md5(arc.read_bytes()).hexdigest()
            pins = {"sha256": (None, "", "0" * 64, sha, sha.upper()), "md5": (None, "", "0" * 32, md5)}
            for n, (s, m) in enumerate(itertools.product(*pins.values())):
                cand, dest = {k: v for k, v in (("id", "x"), ("sha256", s), ("md5", m)) if v is not None}, Path(d) / f"out{n}"
                ok = bool(s or m) and (not s or s.lower() == sha) and (not m or m == md5)  # every present pin must match: a good md5 never excuses a wrong sha256
                with self.subTest(sha256=s, md5=m), mock.patch.object(size, "_locate_archive", return_value=arc):
                    if ok:
                        size._unpack_candidate(cand, dest, SimpleNamespace())
                        self.assertTrue((dest / "a.esp").is_file())
                    else:
                        self.assertRaisesRegex(ValueError, "UNVERIFIED_ARCHIVE_REFUSED", size._unpack_candidate, cand, dest, SimpleNamespace())
                        self.assertFalse(dest.exists())


class INV4NoAutomatedNexusDownload(unittest.TestCase):
    def test_no_tool_calls_a_nexus_download_and_the_entry_point_refuses_offline(self):
        used = {name: sorted(ast.unparse(c.func) for c in calls(t, "auto_download_pending", "download_premium_archive", "premium_download_url")) for name, t in all_trees()}
        # only the API module calls premium_download_url: from download_premium_archive (itself never called) and leak_audit with a non-Premium {}
        self.assertEqual({"modops_nexus_api.py": ["premium_download_url", "premium_download_url"]}, {k: v for k, v in used.items() if v})
        users = {f.name: calls(f, "premium_download_url") for f in tree("modops_nexus_api.py").body if isinstance(f, ast.FunctionDef) and calls(f, "premium_download_url")}
        self.assertEqual({"download_premium_archive", "leak_audit"}, set(users))
        self.assertEqual("{}", ast.unparse(users["leak_audit"][0].args[0]))
        with mock.patch("socket.socket", side_effect=AssertionError("network used")), mock.patch("urllib.request.urlopen", side_effect=AssertionError("network used")):
            got = nx.auto_download_pending(SimpleNamespace(), [{"modid": 1, "fileid": 2}], {}, lambda *a: None, secret="k")
        self.assertEqual({"disabled": True, "reason": "NEXUS_TOS_OWNER_ONLY", "route": "CLICK_PAGE", "downloaded": 0}, got)


class INV5CapacityOrderIdempotency(unittest.TestCase):
    def test_limits_and_esl_hedr_ranges(self):
        self.assertEqual((254, 4096), (st.FULL_LIMIT, st.LIGHT_LIMIT))
        r = random.Random(f"{SEED}:INV5e")
        for i in range(200):
            hedr, ids = r.choice((1.7, 1.71, None, 0.94, 1.705)), [r.randrange(0, 0x1100) for _ in range(r.randint(0, 6))]
            low = 0 if (hedr or 0) >= 1.705 else 0x800
            with self.subTest(seed=SEED, i=i, hedr=hedr, ids=ids):
                ok, why = st.eligibility({"flags": 0, "new_records": len(ids), "new_ids": ids, "hedr_version": hedr})
                self.assertEqual(all(low <= x <= 0xFFF for x in ids), ok, why)

    def test_topological_sort_respects_edges_and_is_idempotent_on_200_dags(self):
        r = random.Random(f"{SEED}:INV5s")
        for i in range(200):
            nodes = [f"p{n}.esp" for n in range(r.randint(1, 25))]
            r.shuffle(nodes)
            pos = {n: k for k, n in enumerate(sorted(nodes))}
            pred = {n: {m for m in nodes if pos[m] < pos[n] and r.random() < 0.15} for n in nodes}  # edges follow a hidden order: a DAG
            rank = r.choice((None, {n: r.randint(0, 5) for n in nodes}))  # none or total: a partial rank mixes ranks with positions
            with self.subTest(seed=SEED, i=i):
                out = sort.topological(nodes, pred, rank)
                at = {n: k for k, n in enumerate(out)}
                self.assertEqual(sorted(nodes), sorted(out))
                self.assertTrue(all(at[m] < at[n] for n in nodes for m in pred[n]))
                self.assertEqual(out, sort.topological(out, pred, rank))
        self.assertRaisesRegex(ValueError, "cycle", sort.topological, ["a", "b"], {"a": {"b"}, "b": {"a"}})

    def test_dyndolod_esm_precedes_every_plugin_that_masters_it(self):
        r = random.Random(f"{SEED}:INV5l")
        for i in range(200):
            names = [f"m{n}.esm" for n in range(r.randint(0, 4))] + [f"p{n}.esp" for n in range(r.randint(0, 8))] + ["DynDOLOD.esm", "DynDOLOD.esp"][: r.randint(1, 2)]
            r.shuffle(names)
            needs = {n for n in names if not n.casefold().startswith("dyndolod") and r.random() < 0.3}
            masters_of = lambda n: ["DynDOLOD.esm"] if n in needs else []
            is_master = lambda n: n.casefold().endswith(".esm")
            with self.subTest(seed=SEED, i=i):
                out = lod.place_lod_plugins(names, is_master, masters_of=masters_of)
                self.assertEqual(sorted(names), sorted(out))
                self.assertTrue(all(out.index("DynDOLOD.esm") < out.index(n) for n in needs))
                self.assertEqual(out, lod.place_lod_plugins(out, is_master, masters_of=masters_of))


class INV6ReadyToPlaySoundness(unittest.TestCase):
    def test_ready_is_never_true_on_missing_null_future_or_error_evidence(self):
        r, now = random.Random(f"{SEED}:INV6"), time.time()
        good = {"capacity": {"over_capacity": False}, "refcount": {"spec_count": 10}, "done": {"status": "DONE"}, "finalscan": {"ok": True}}
        with tempfile.TemporaryDirectory() as d:
            for i in range(120):
                prof = Path(d) / f"p{i}"
                kind = r.choice(("missing_profile", "null", "future", "error", "clean"))
                if kind != "missing_profile":
                    prof.mkdir()
                    (prof / "plugins.txt").write_text("*A.esp\n", encoding="utf-8")
                    os.utime(prof / "plugins.txt", (now - 100, now - 100))
                    for name, body in good.items():
                        bad = (kind == "null" and r.random() < 0.5) or name == "done" and kind == "null"
                        (p := prof / f"modops-{name}.json").write_text(json.dumps({k: None for k in body} if bad else body), encoding="utf-8")
                        t = now + 7200 if kind == "future" and name == "finalscan" else now
                        os.utime(p, (t, t))
                status = "ERROR" if kind == "error" else r.choice(("PASS", "NONE", None))
                rep = {"capacity": good["capacity"], "ref_handles": {"spec_count": 10}, "cht": {"done": "DONE"}, "crash": {"status": status},
                       "save_health": {"status": r.choice(("PASS", status))}, "stale_evidence": audit._stale_evidence(prof)}
                with self.subTest(seed=SEED, i=i, kind=kind):
                    verdict = audit._ready_to_play(rep)
                    self.assertEqual(kind == "clean", verdict["ready"], verdict)


class INV7PaidApiDualGate(unittest.TestCase):
    def test_exhaustive_gate_matrix(self):
        urls = ("https://api.example.com/v1", "http://api.example.com/v1", "http://127.0.0.1:8080/v1", "https://localhost/v1")
        flags, envs = (True, False, None, "true"), (None, "1", "0", "true")
        bad, n = [], 0
        for url, allow, glob, rt, key, opt, val in itertools.product(urls, flags, flags, (None, True, False), ("OPENAI_API_KEY", "", None, "PATH", "bad-key"), envs, ("sk", "", None)):
            env = {k: v for k, v in (("MODOPS_ALLOW_PAID_API", opt), ("OPENAI_API_KEY", val), ("PATH", val)) if v is not None}
            n += 1
            if (why := _p.paid_gate_violation(url, allow, glob, rt, key, env)): bad.append((url, allow, glob, rt, key, env, why))
        self.assertEqual(11520, n)
        self.assertEqual([], bad[:5])


class INV8HostLock(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lock = Path(self.tmp.name) / "host.lock"
        self.env = mock.patch.dict(os.environ, {hl.LOCK_ENV: str(self.lock)})
        self.env.start()
        os.environ.pop(hl.TOKEN_ENV, None)
    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_bootstrap_go_holds_the_lock(self):
        main = next(n for n in tree("modops_bootstrap.py").body if isinstance(n, ast.If) and "__main__" in ast.unparse(n.test))
        withs = [w for w in ast.walk(main) if isinstance(w, ast.With) and "modops_hostlock.held" in ast.unparse(w.items[0].context_expr)]
        self.assertTrue(withs and calls(withs[0], "main"))

    def test_empty_and_dead_locks_recover_fast_live_locks_refuse(self):
        for body in (b"", b"{", json.dumps({"pid": 2**31 - 7, "start": "gone", "token": "x"}).encode()):
            self.lock.write_bytes(body)
            os.utime(self.lock, (time.time() - 60, time.time() - 60))
            t = time.monotonic()
            with self.subTest(body=body), hl.held("proof", timeout=2, poll=0.01) as token:
                self.assertEqual(token, json.loads(self.lock.read_text(encoding="utf-8"))["token"])
            self.assertLess(time.monotonic() - t, 2)
            self.assertEqual([], list(self.lock.parent.glob("*.stale")))
        self.lock.write_text(json.dumps({**hl.owner_record(), "token": "live"}), encoding="utf-8")
        with self.assertRaises(hl.HostLockError), hl.held("proof", timeout=0.05, poll=0.01): pass
        self.assertEqual("live", json.loads(self.lock.read_text(encoding="utf-8"))["token"])

    def test_takeover_renames_before_it_deletes(self):
        held = func("modops_hostlock.py", "held")
        self.assertLess(first_line(held, "replace"), first_line(held, "unlink"))  # os.replace(path, grave) moves the lock aside first
        self.assertEqual(["grave.unlink", "path.unlink"], sorted(ast.unparse(c.func) for c in calls(held, "unlink")))
        own = next(n for n in ast.walk(held) if isinstance(n, ast.If) and any(ast.unparse(c.func) == "path.unlink" for c in calls(n, "unlink")))
        self.assertIn("== token", ast.unparse(own.test))  # the live lock is deleted only by its own holder


_REGEX_KEY = r"(?i)(pattern|patterns|regex|_re|allowlist|legacy|successor|_words|trigger|log_errors)$"
_CHILD = r'''
import json, re, sys, time
from pathlib import Path
key, found = re.compile(sys.argv[2]), set()
def walk(o, k):
    if isinstance(o, dict): [walk(v, str(x)) for x, v in o.items()]
    elif isinstance(o, list): [walk(v, k) for v in o]
    elif isinstance(o, str) and key.search(k): found.add(o)
for p in Path(sys.argv[1]).rglob("*.json"):
    if p.stat().st_size < 4_000_000: walk(json.loads(p.read_text(encoding="utf-8-sig")), "")
rx = []
for s in sorted(found):
    try: rx.append(re.compile(s, re.I))
    except re.error: pass
worst = 0.0
for r in rx:
    alpha = "".join(c for c in r.pattern if c.isalnum() or c in " -_.") or "a"
    for s in ("a" * 5000, " " * 5000, "(" * 5000, "\\" * 5000, "aA1 " * 1250, (alpha * 5000)[:5000], (alpha * 5000)[:4999] + "!", ("x " + alpha) * (5000 // (len(alpha) + 2))):
        t = time.perf_counter()
        r.search(s)
        worst = max(worst, time.perf_counter() - t)
print(json.dumps({"regexes": len(rx), "worst_s": worst}))
'''


class INV9ConfigRegexLinear(unittest.TestCase):
    def test_every_config_regex_is_fast_on_adversarial_5000_char_inputs(self):
        out = subprocess.run([sys.executable, "-I", "-c", _CHILD, str(ROOT / "config"), _REGEX_KEY], capture_output=True, text=True, timeout=60)
        self.assertEqual(0, out.returncode, out.stderr)
        res = json.loads(out.stdout)
        self.assertGreaterEqual(res["regexes"], 100)
        self.assertLess(res["worst_s"], 0.25, res)


class INV10ChtZeroLeak(unittest.TestCase):
    def test_gate_rejects_kana_hangul_reordered_specifiers_dropped_pagebreaks_and_big5_mojibake(self):
        bad = [("Iron Sword", "鐵劍ｱｲｱﾝ"), ("Iron Sword", "鐵劍ㇰ"), ("Iron Sword", "鐵劍 검"), ("Iron Sword", "嚙踝蕭鐵劍"),
               ("%d of %s", "%s 的 %d"), ("Page one[pagebreak]Page two", "第一頁第二頁"), ("Iron Sword", "铁剑")]
        for en, zh in bad:
            with self.subTest(en=en, zh=zh): self.assertIsNotNone(tr.batch_problems(en, zh))
        for en, zh in (("Iron Sword", "鐵劍"), ("%d of %s", "%d 的 %s"), ("Page one[pagebreak]Page two", "第一頁[pagebreak]第二頁")):
            with self.subTest(en=en, zh=zh): self.assertIsNone(tr.batch_problems(en, zh))


class Inv11SafeInstalledArchivePruning(unittest.TestCase):
    """INV11: an archive is deleted only when its installed, non-empty, current mod recorded it; every doubt keeps it."""
    def case(self, *, arc="ModA.7z", age=100, sha=True, receipt=True, files=("a.esp",), rule_inputs=None, needs=False, dry=False, meta_ini=False, has_sha=True, extra=(), pandora=False):
        with tempfile.TemporaryDirectory() as d:
            mo2 = Path(d, "mo2")
            (folder := mo2 / "mods" / "ModA").mkdir(parents=True)
            (mo2 / "downloads").mkdir()
            Path(d, "p").mkdir()
            (path := mo2 / "downloads" / arc).write_bytes(b"abc")
            os.utime(path, (time.time() - age,) * 2)
            for f in files: (folder / f).parent.mkdir(parents=True, exist_ok=True), (folder / f).write_bytes(b"x")
            meta = {**({"sha256": hashlib.sha256(b"abc" if sha else b"other").hexdigest()} if has_sha else {}), **({"archive": arc} if receipt else {})}
            (folder / ".modops-install.json").write_text(json.dumps({**meta, **({"install_rule_inputs": rule_inputs} if rule_inputs else {})}), encoding="utf-8")
            if pandora: (po := mo2 / "mods" / "Pandora Output" / "Pandora_Engine").mkdir(parents=True), (po / "PreviousOutput.txt").write_text("data/meshes/a.nif\n")
            if meta_ini: (folder / "meta.ini").write_text(f"[General]\ninstallationFile=C:/dl/{arc}\n", encoding="utf-8")
            ctx = SimpleNamespace(mo2=mo2, downloads=mo2 / "downloads", profile_dir=Path(d, "p"), rules={}, catalogue=Path(d, "none.json"))
            with mock.patch.object(modops, "requires_install", return_value=needs), contextlib.redirect_stdout(io.StringIO()):
                rep = modops.prune_installed_archives(ctx, [{"name": "ModA", "kind": "nexus"}, *extra], dry_run=dry)
            return path.exists(), rep, Path(d, "p", "modops-archive-prune.json").is_file()

    def test_verified_installed_archive_is_deleted_and_recorded(self):
        kept, rep, logged = self.case()
        self.assertEqual((kept, rep["count"], rep["freed_bytes"], rep["deleted"], logged), (False, 1, 3, ["ModA.7z"], True))
        self.assertFalse(self.case(receipt=False, meta_ini=True)[0])  # meta.ini installationFile also proves the owner

    def test_pandora_in_place_originals_are_kept(self):
        self.assertEqual((self.case(files=("meshes/a.nif",), pandora=True)[0], self.case(files=("meshes/actors/a.hkx",))[0], self.case(files=("meshes/a.nif",))[0]), (True, True, False))

    def test_every_doubt_keeps_the_archive(self):
        for label, kw in (("crdownload", {"arc": "ModA.7z.crdownload"}), ("part", {"arc": "ModA.7z.part"}), ("recent", {"age": 5}),
                          ("hash mismatch", {"sha": False}), ("no owner", {"receipt": False}), ("core tool", {"arc": "SKSE64 2.2.6.7z"}),
                          ("pending rule change", {"rule_inputs": {"fomod_choices": ["x"]}}), ("requires install", {"needs": True}),
                          ("metadata only", {"files": ()}), ("no sha256 receipt", {"has_sha": False}),
                          ("no sha256, meta.ini owner", {"has_sha": False, "receipt": False, "meta_ini": True}),
                          ("shared with an uninstalled entry", {"extra": ({"name": "ModB", "kind": "nexus", "archive": "ModA.7z"},)}),
                          ("dry run", {"dry": True})):
            with self.subTest(label):
                kept, rep, logged = self.case(**kw)
                self.assertTrue(kept)
                self.assertEqual(rep["count"], int(label == "dry run"))
                self.assertFalse(logged and label == "dry run")

    def test_newest_backups_are_always_retained(self):
        import modops_lean as lean
        self.assertGreaterEqual(min(lean.KEEP_SAVES, lean.KEEP_SNAPSHOTS), 5)


def _vmad_obj(fid):  # VMAD v5, one script with one object property (u16, alias, FormID)
    w = lambda s: struct.pack("<H", len(s)) + s
    return struct.pack("<hhH", 5, 2, 1) + w(b"S") + b"\0" + struct.pack("<H", 1) + w(b"Obj") + b"\x01\x01" + struct.pack("<HhI", 0, -1, fid)


class INV12TesFileMasterClampPreservation(ts._ProfileBase, unittest.TestCase):
    FIDS = {b"CONT": (b"CNTO", b"SNAM", b"QNAM", b"SCRI"), b"SPEL": (b"EFID", b"ETYP", b"MDOB"), b"ARMO": (b"EITM", b"ETYP", b"YNAM", b"ZNAM", b"RNAM"), b"NPC_": (b"RNAM", b"PKID", b"SCRI", b"INAM")}
    def test_clamp_pins_only_out_of_range_master_bytes_and_is_idempotent(self):
        r = random.Random(f"{SEED}:INV12")
        for i in range(500):
            kind, own = r.choice(list(self.FIDS)), r.choice((0, 1, 2, 5))
            fid = lambda: 0 if r.random() < 0.1 else (r.choice((*range(own + 1), own + 1, own + 3, 0xFD, 0xFE, 0xFF)) << 24) | r.randrange(1 << 24)
            body, want, vm_bad = b"", b"", False
            for _ in range(r.randint(1, 7)):
                tag, f = r.choice((*self.FIDS[kind], b"EDID", b"DATA", b"ACBS", b"VMAD")), None
                if tag == b"VMAD": p, vm_bad = _vmad_obj(v := fid()), vm_bad or own < (v >> 24) < 0xFE
                elif tag == b"CNTO": p = struct.pack("<II", f := fid(), r.randrange(1, 99)) + b"\0" * r.choice((0, 4))
                elif tag in self.FIDS[kind]: p = struct.pack("<I", f := fid())
                else: p = bytes(r.randrange(256) for _ in range(r.choice((3, 4, 8, 24))))  # non-FormID fields, even 4-byte ones, stay raw
                body += sub(tag.decode(), p)
                want += sub(tag.decode(), struct.pack("<I", (own << 24) | (f & 0xFFFFFF)) + p[4:] if f is not None and own < (f >> 24) < 0xFE else p)
            out = tr._clamp_record_formids(body, kind, own)
            with self.subTest(seed=SEED, i=i, kind=kind, own=own):  # an extra parent master K >= 1 can never rebind a pinned self-reference
                self.assertEqual(None if vm_bad else want, out)
                if out is not None: self.assertEqual(out, tr._clamp_record_formids(out, kind, own))
    def test_cht_fill_skips_out_of_range_vmad_record_instead_of_dangling_override(self):
        recs = [record("WEAP", 0x800 + n, [sub("EDID", z(f"W{n}")), sub("VMAD", _vmad_obj(v)), sub("FULL", z(en))]) for n, (v, en) in enumerate(((0x05000801, "Iron Sword"), (0x00000800, "Steel Sword")))]
        self.mod("B", {"B.esp": plugin_bytes([group("WEAP", b"".join(recs))])})
        self.profile(["B"], ["B.esp"])
        res = tr.build_cht_fill(self.ctx, {"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"}, self.base / "out" / tr.FILL_NAME)
        self.assertEqual(([{"formid": "b.esp:000800", "record": "WEAP", "reason": "corrupted out-of-range VMAD FormID"}], 1),
                         ([{k: s.get(k) for k in ("formid", "record", "reason")} for s in res["skipped"]["records"]], res["records"]))
    def test_clamped_fill_passes_final_verify_and_unclamped_tamper_fails(self):
        import modops_finalscan as fs
        self.mod("Skyrim", {"Skyrim.esm": plugin_bytes([])})
        self.mod("A", {"A.esp": plugin_bytes([group("ARMO", record("ARMO", 0x01000800, [sub("EDID", z("AR")), sub("FULL", z("Iron Helmet")), sub("MODL", struct.pack("<I", 0x02000A2D))]))], masters=["Skyrim.esm"])})
        self.profile(["Skyrim", "A"], ["Skyrim.esm", "A.esp"])
        (self.ctx.profile_dir / "modops-translate-dictionary.json").write_text(json.dumps({"entries": (d := {"Iron Helmet": "鐵頭盔"})}, ensure_ascii=False), encoding="utf-8")
        res = tr.build_cht_fill(self.ctx, d, self.base / "out" / tr.FILL_NAME)
        fill = Path(res["files"][0]["path"])
        self.mod(tr.FILL_MOD, {tr.SOURCE_RECEIPT_NAME: (fill.parent / tr.SOURCE_RECEIPT_NAME).read_bytes()})
        for raw in ((data := fill.read_bytes()), data.replace(struct.pack("<I", 0x01000A2D), struct.pack("<I", 0x02000A2D))):
            with self.subTest(tampered=raw is not data):
                self.assertEqual(1, data.count(struct.pack("<I", 0x01000A2D)))  # TESFile pins byte 02 to A.esp (index 01 in the fill)
                self.mod(tr.FILL_MOD, {fill.name: raw})
                self.profile([tr.FILL_MOD, "Skyrim", "A"], ["Skyrim.esm", "A.esp", fill.name])
                fin = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
                if raw is data: self.assertEqual((True, []), (fin["ok"], fin["gate_problems"]))
                else: self.assertTrue(not fin["ok"] and any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin["gate_problems"]), fin["gate_problems"])


class INV13VfsGenderSupersessionAndDedupSoundness(unittest.TestCase):
    DAR = "DynamicAnimationReplacer/_CustomConditions/"
    LEAK = {"YY Anim Replacer - Princess Horse Riding": {"horse/mt_ride.hkx": ""}, "Pretty Combat Animations": {"1hm_attack.hkx": ""}, "Pretty Jump Animations": {"jump/jumpstart.hkx": ""},
            "2B Dodge": {DAR + "900/_conditions.txt": 'IsActorBase("Skyrim.esm" | 0x7)', DAR + "900/dodge.hkx": ""}}
    SAFE = {"Girly Animation": {"female/mt_idle.hkx": ""}, "Feminize - Crafting": {DAR + "50/_conditions.txt": "IsFemale() AND\nIsInFaction(x)", DAR + "50/craft.hkx": ""},
            "Girly DAR Walk": {DAR + "60/_conditions.txt": "ISFEMALE()", DAR + "60/walk.hkx": ""}, "Female Combat OAR": {"OpenAnimationReplacer/F/config.json": '{"conditions":[{"condition":"IsFemale"}]}', "OpenAnimationReplacer/F/a.hkx": ""},
            "Female Preset OAR": {"OpenAnimationReplacer/P/config.json": '{"conditionPresets":[{"name":"Fem"}]}', "OpenAnimationReplacer/P/b.hkx": ""}, "Pretty Sit Idles Oar": {"Female/sit.hkx": "", "Male/sit.hkx": ""},
            "Unisex Pretty Combat Animations": {"1hm_idle.hkx": ""}}
    DROP, KEEP = "Animals Report No Crime - SkyPatcher", "SkyPatcher - NARC Remade - No Animals Report Crimes"
    def test_guard_disables_exactly_the_leaking_superseded_and_duplicate_mods_idempotently(self):
        r, pools = random.Random(f"{SEED}:INV13"), (("dodge", "sprint", "parry"), ("swim", "climb", "roll"), ("torch", "bow", "cloak"))
        for i in range(30):
            with tempfile.TemporaryDirectory() as d:
                files, state, want = {}, {}, {}
                for n in r.sample(sorted({**self.LEAK, **self.SAFE}), r.randint(2, 8)): files[n], state[n] = {**self.LEAK, **self.SAFE}[n], r.choice(("on", "on", "off"))
                for g, pool in enumerate(pools):
                    subj = " ".join(r.sample(pool, r.randint(0, 2))).title() or "Animations"
                    old, succ, s = f"{subj} {r.choice(('(Superseded)', '(superceded)', '( SUPERSEDED )'))}", f"{subj} {r.choice(('Remastered', 'SE', 'NG'))}", r.choice(("on", "off", "absent", "other"))
                    state[old] = "on"
                    if s != "absent": state[succ if s != "other" else f"Zz{g} Remastered"] = "on" if s == "other" else s
                    if s == "on" and subj != "Animations": want[old] = "SUPERSEDED_MOD"
                state.update({self.DROP: r.choice(("on", "off")), self.KEEP: r.choice(("on", "off", "absent"))})
                want.update({n: "FEMALE_ANIM_SHARED_LEAK" for n in self.LEAK if state.get(n) == "on"})
                if state[self.DROP] == state[self.KEEP] == "on": want[self.DROP] = "DUPLICATE_EXCLUSIVE_MOD"
                for n, rels in files.items():
                    for rel, text in rels.items(): (p := Path(d) / "mods" / n / "meshes/actors/character/animations" / rel).parent.mkdir(parents=True, exist_ok=True), p.write_text(text, encoding="utf-8")
                avail, off_list = [n for n, s in state.items() if s != "absent"], [n for n, s in state.items() if s == "off"]
                r.shuffle(avail)
                order, off, moves = sort.vfs_ui_map_guard(d, avail, off_list)
                again = sort.vfs_ui_map_guard(d, order, [*off_list, *off])
                with self.subTest(seed=SEED, i=i, state=state):
                    self.assertEqual((want, avail, []), (off, order, moves))
                    self.assertEqual((order, {}, []), again)


class INV14ScandirWalkOracleAndHeaderCacheCoherence(unittest.TestCase):
    @staticmethod
    def oracle(root, deadline):  # os.walk topdown over casefold-sorted names; one clock tick per folder and per file
        events, paths = [], []
        for cur, ds, fs in os.walk(root):
            ds.sort(key=str.casefold)
            pre = "" if (rel := Path(cur).relative_to(root).as_posix()) == "." else rel.casefold() + "/"
            events += [None, *((pre + f.casefold(), Path(cur) / f) for f in sorted(fs, key=str.casefold))]
        for t, e in enumerate(events):
            if t >= deadline: return paths, True
            if e: paths.append(e)
        return paths, False
    def test_walk_files_equals_os_walk_oracle_under_any_deadline(self):
        r = random.Random(f"{SEED}:INV14")
        for i in range(40):
            with tempfile.TemporaryDirectory() as d:
                dirs = [root := Path(d) / "m"]
                root.mkdir()
                for _ in range(r.randint(0, 30)):
                    parent, name = r.choice(dirs), r.choice("Ff") + _p.word(r, 5) + r.choice(("", ".DDS", ".nif", ".Hkx"))
                    if name.casefold() in {c.name.casefold() for c in parent.iterdir()}: continue
                    if r.random() < 0.35: (sub_dir := parent / name).mkdir(), dirs.append(sub_dir)
                    else: (parent / name).write_bytes(b"x")
                deadline = r.choice((float("inf"), r.randrange(0, 40)))
                got = vfs._walk_files(root, clock=itertools.count().__next__, deadline=deadline)
                with self.subTest(seed=SEED, i=i, deadline=deadline): self.assertEqual((*self.oracle(root, deadline), []), (got[0], got[2], got[1]))
    def test_read_header_follows_every_flag_or_size_change(self):
        r, old = random.Random(f"{SEED}:INV14h"), time.time_ns() - 60_000_000_000
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(st._HEADER_CACHE, clear=True):
            p, n, ns = Path(d) / "x.esp", 1, old
            for i in range(60):
                if r.random() < 0.5: n += 1  # size moves by one byte, mtime kept (a repeated (mtime, size) key is the documented cache limit)
                else: ns += 1000  # same size, new mtime (NTFS keeps 100 ns ticks)
                flags, hdr = r.choice((0, 1, st.LIGHT_FLAG, st.LIGHT_FLAG | 1, 0x80, 0x280)), sub("HEDR", struct.pack("<fII", 1.71, 0, 0x800)) + sub("CNAM", b"a" * n + b"\0")
                p.write_bytes(b"TES4" + struct.pack("<IIIIHH", len(hdr), flags, 0, 0, 44, 0) + hdr)
                os.utime(p, ns=(ns, ns))
                with self.subTest(seed=SEED, i=i): self.assertEqual(((len(hdr), flags), (len(hdr), flags)), (st._read_header(p), st._read_header(p)))
            self.assertTrue(st._HEADER_CACHE)  # the cache was warm throughout


class INV15VfsDisabledModlistExclusionSoundness(unittest.TestCase):
    def test_texture_qa_owners_equal_the_active_vfs_projection_for_all_27_states(self):
        mods = ("Alpha", "Beta", "Gamma")
        for states in itertools.product(("on", "off", "absent"), repeat=3):
            with tempfile.TemporaryDirectory() as d:
                ctx = SimpleNamespace(game=Path(d), mo2=Path(d), profile_dir=Path(d) / "p")
                (Path(d) / "Data").mkdir(), ctx.profile_dir.mkdir()
                for m in mods:
                    for rel, raw in ((f"meshes/{m}.nif", _p.NIF(f"textures\\x\\{m}.dds")), ("meshes/shared.nif", _p.NIF(f"textures\\x\\{m}.dds")), ("textures/x/shared.dds", b"DDS ")):
                        (f := Path(d) / "mods" / m / rel).parent.mkdir(parents=True, exist_ok=True), f.write_bytes(raw)
                (ctx.profile_dir / "modlist.txt").write_text("".join(f"{'+' if s == 'on' else '-'}{m}\n" for m, s in zip(mods, states) if s != "absent"), encoding="utf-8")
                rep = vfs.texture_qa(ctx, [{"name": m, "enabled": True} for m in mods], cache_path=Path(d) / "c.json")
                active = [m for m, s in zip(mods, states) if s == "on"] + [m for m, s in zip(mods, states) if s == "absent"]
                with self.subTest(states=states):
                    self.assertEqual(set(active), {r["mod"] for r in rep["rows"]})
                    self.assertEqual(active[:1], [r["mod"] for r in rep["rows"] if r["mesh"] == "meshes/shared.nif"])


class INV16StepIndexedFomodLockBijection(unittest.TestCase):
    def test_four_lock_pairs_map_one_to_one_and_receipts_match_only_their_own_multiset(self):
        pairs, got = list(itertools.product(("日本語", "English"), ("Default", "No Low beams"))), {}
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            for pair in pairs: got[pair] = _p.fomod_run(d, {"fomod_locks": {"1:2": _p.fomod_locks(pair)}})
        self.assertEqual({pair: [f"{_p.LANG} / {c}" for c in pair] for pair in pairs}, got)
        for want, seen in itertools.product(pairs, pairs):
            exp = modops.install_rule_inputs({"fomod_locks": {"1:2": _p.fomod_locks(want)}}, {"name": "Lang", "modid": 1, "fileid": 2})
            with self.subTest(want=want, seen=seen): self.assertIs(want == seen, modops.install_rule_inputs_current({"install_rule_inputs": {}, "fomod": got[seen]}, exp))
        exp = modops.install_rule_inputs({"fomod_locks": {"1:2": _p.fomod_locks(("English", "Default"))}}, {"name": "Lang", "modid": 1, "fileid": 2})
        self.assertFalse(modops.install_rule_inputs_current({"install_rule_inputs": {}, "fomod": [f"{_p.LANG} / Default", f"{_p.LANG} / English"]}, exp))


class INV17DecisionArbitrationSafetyEnvelope(unittest.TestCase):
    OUTCOMES = {"valid_high_conf": ("m0", 0.9), "valid_low_conf": ("m0", 0.6), "none_choice": ("none", 0.99), "out_of_domain_choice": ("Evil.esp", 0.99), "exception": None,
                "bool_conf": ("m0", True), "over_unit_conf": ("m0", 1.5)}
    def test_model_never_invents_overrides_or_escapes_the_candidate_set(self):
        r = random.Random(f"{SEED}:INV17")
        for det, (outcome, ans) in itertools.product(range(4), self.OUTCOMES.items()):
            names, prov, tri, dlg = _p.culprit_world(r, det)
            fn = lambda *a, **k: {"ok": True, "answers": {"culprit": {"choice": ans[0], "confidence": ans[1]}}} if ans else 1 / 0
            with mock.patch.object(ad, "_providers", return_value=prov), mock.patch.object(ad, "_active_plugin_names", return_value=[]):
                got = ad.select_evidence_culprit(None, tri, dialog_dlls=dlg, decision_fn=fn)
            with self.subTest(det=det, outcome=outcome):
                if len(names) < 2: self.assertEqual(names[0] if names else "unknown", got)
                else: self.assertTrue(got in {*names, "unknown"} and (got != "unknown") == (outcome == "valid_high_conf"))


class INV21VisualFidelityAndQualityRankBounds(unittest.TestCase):
    def test_visual_metrics_bounds_for_every_synthetic_frame(self):
        import math, modops_worldqa as worldqa
        shapes = ((1, 1), (1, 3), (3, 1), (2, 2), (5, 7), (64, 64))
        for w, h in shapes:
            for pattern in range(5):  # black, white, checkerboard, gradient, step edge with halo
                rgb = bytearray(w * h * 3)
                for y in range(h):
                    for x in range(w):
                        v = (0, 255, 255 * ((x + y) % 2), (x * 255 // max(1, w - 1) + y * 255 // max(1, h - 1)) // 2, 255 if x == w // 2 else (0 if x < w // 2 else 255))[pattern]
                        p = 3 * (y * w + x)
                        rgb[p:p + 3] = bytes((v, 255 - v, v // 2))
                with self.subTest(shape=(w, h), pattern=pattern):
                    m = worldqa.visual_fidelity_metrics(w, h, bytes(rgb))
                    for key, low, high in (("sky_clip_fraction", 0.0, 1.0), ("black_crush_fraction", 0.0, 1.0), ("dynamic_range_p95_p05", 0.0, 255.0), ("halo_overshoot_ratio", 0.0, float("inf"))):
                        self.assertTrue(type(value := m[key]) is float and math.isfinite(value) and low <= value <= high, (key, value))
                    self.assertIsInstance(m["flags"] if "flags" in m else m["warnings"], list)
    def test_quality_rank_bounds_and_strict_material_monotonicity(self):
        templates = ("TruePBR", "Vanilla PBR AIO", "Complex Material", "4K Pack", "Plain Pack", "2K Pack", "1K Legacy")
        observed = [sort.quality_vfs_rank(name) for name in templates]
        self.assertEqual(list(range(7)), observed)
        self.assertTrue(all(a < b for a, b in zip(observed, observed[1:])))
        for i in range(100):
            rank = sort.quality_vfs_rank(name := f"{templates[i % 7]} {i}", {"name": name, "kind": "nexus"})
            self.assertEqual((int, True, i % 7), (type(rank), rank in range(7), rank))

class INV22VfsMaterialRankTopologicalSoundness(unittest.TestCase):
    def test_seeded_dags_preserve_edges_and_cross_component_vfs_rank(self):
        r = random.Random(20261221)
        templates = {0: "TruePBR", 1: "Vanilla PBR AIO", 2: "Complex Parallax", 3: "4K", 4: "Plain", 5: "2K", 6: "1K"}
        for case in range(120):
            n = r.randint(12, 20)
            entries = [{"name": f"{templates[i % 7]} {i:02d}", "requires": [], "patch_for": [], "after": []} for i in range(n)]
            by, ranks, component = {e["name"]: e for e in entries}, {e["name"]: sort.quality_vfs_rank(e["name"]) for e in entries}, {e["name"]: i % 3 for i, e in enumerate(entries)}
            load = []
            for rank in range(6, -1, -1):
                r.shuffle(group := [name for name in by if ranks[name] == rank])
                load.extend(group)
            for j in range(1, n):
                child, candidates = load[j], [load[k] for k in range(j) if component[load[k]] == component[load[j]]]
                for _ in range(r.randint(0, 2)):
                    if not candidates: break
                    parent, field = r.choice(candidates), r.choice(("requires", "patch_for", "after"))
                    if parent not in by[child][field]: by[child][field].append(parent)
            ordered = modops.sort_mods([by[name] for name in load[::-1]])[::-1]
            self.assertEqual((len(entries), {e["name"] for e in entries}), (len(ordered), set(ordered)))
            for e in entries:
                for field in ("requires", "patch_for", "after"):
                    for parent in e[field]: self.assertLess(ordered.index(parent), ordered.index(e["name"]), (case, field, parent, e["name"]))
            for a in by:
                for b in by:
                    if component[a] == component[b] or ranks[a] == ranks[b]: continue
                    high, low = (a, b) if ranks[a] < ranks[b] else (b, a)
                    self.assertGreater(ordered.index(high), ordered.index(low), (case, high, low))
class INV23HeadPartExtraClosureTerminationAndMonotonicity(unittest.TestCase):
    def test_seeded_directed_graph_extra_part_closure(self):
        r = random.Random(20261222); separations = redundant = 0
        for case in range(400):
            n = 6 + case % 4
            V = list(range(n))
            kind = case % 4
            extra = ({(u, (u + 1) % n) for u in V} if kind == 0 else {(0, 0), (1, 1)} if kind == 1 else {(0, 1), (0, 2), (1, 3), (2, 3)} if kind == 2 else {(0, 1), (3, 4), (6, 7)})
            E = {(u, v) for u in V for v in V if r.random() < 0.22 and (kind != 3 or u // 3 == v // 3)} | extra
            S = {case % n}
            def cl(seed):
                T = set(seed)
                for _ in range(n + 1):
                    N = T | {v for u, v in E if u in T}
                    if N == T: return T
                    T = N
                raise AssertionError("closure failed to terminate")
            T = cl(S)
            closed = [{v for i, v in enumerate(V) if mask >> i & 1} for mask in range(1 << n)]
            closed = [U for U in closed if S <= U and all(u not in U or v in U for u, v in E)]
            self.assertIn(T, closed); self.assertTrue(all(T <= U for U in closed)); self.assertEqual(T, cl(T))
            for u, e in E:
                if u in S: self.assertEqual(T, cl(S | {e})); redundant += 1
            for w in set(V) - T: U = cl(S | {w}); self.assertTrue(T < U); separations += 1
        self.assertGreater(redundant, 0); self.assertGreater(separations, 0)
class INV24DisabledDllSelfHealAndBosBatchPayloadConservation(unittest.TestCase):
    def test_disabled_dll_self_heal_and_bos_batch_payload_conservation(self):
        import modops_mcm as mcm, test_smoke_mcm as sm; r = random.Random(f"{SEED}:INV24")
        for i in range(25):
            with tempfile.TemporaryDirectory() as d:
                f, disabled, active = Path(d), set(), set()
                for j in range(r.randint(1, 4)):
                    stem, mode = f"s{j}", (i + j) % 4
                    if mode != 2: disabled.add(stem); sm._w(f / f"{stem}.dll.disabled{r.choice(('', '.1'))}", b"x")
                    if mode == 1 or (mode == 0 and j > 0) or (mode == 3 and r.random() < .5): active.add(stem); sm._w(f / f"{stem}.dll", b"x")
                sm._w(f / "helper.dll", b"x")
                receipt = "invalid" if i % 5 == 4 else r.choice(("absent", "valid"))
                entry = {"sha256": hashlib.sha256(b"x").hexdigest()}
                if receipt != "absent": sm._w(f / ".modops-install.json", json.dumps([] if receipt == "invalid" else {"sha256": entry["sha256"]}))
                expected = receipt != "invalid" and all(stem in active for stem in disabled)
                with self.subTest(i=i, receipt=receipt): self.assertEqual(expected, modops.github_folder_intact(f, entry))
        for i in range(25):
            c = sm.RuntimeSettingsAuditSmoke("test_bos4_root_swap_ini_migration_is_snapshot_backed")
            c.setUp(); self.addCleanup(c.doCleanups); c._seed_stack()
            prof = c.ctx.profile_dir; sm._w(prof / "modlist.txt", (prof / "modlist.txt").read_text(encoding="utf-8") + "+Swaps\n+BOS\n")
            sm._w(c.mo2 / "mods/BOS/SKSE/Plugins/po3_BaseObjectSwapper.dll", b"dll")
            roots = [c.mo2 / "overwrite", c.mo2 / "mods/Swaps"]; rels = ["overwrite/ov_SWAP.ini", "mods/Swaps/a_SWAP.ini", "mods/Swaps/a__root_SWAP.ini", "mods/Swaps/BaseObjectSwapper/a_SWAP.ini"]
            rels += [r.choice(("mods/Swaps/b_SWAP.ini", "mods/Swaps/b__root_SWAP.ini", "mods/Swaps/BaseObjectSwapper/b_SWAP.ini", "overwrite/extra_SWAP.ini")) for _ in range(r.randint(0, 4))]
            payloads = [r.randbytes(16) for _ in rels]
            if i % 2: payloads[3] = payloads[1]
            for rel, pay in zip(rels, payloads): sm._w(c.mo2 / rel, pay)
            snap = lambda root: {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
            before = {root: snap(root) for root in roots}
            payloads_before = {root: set(before[root].values()) for root in roots}
            with contextlib.redirect_stdout(io.StringIO()): rep = mcm.apply_runtime_settings(c.ctx, cpu_cores=10, ram_gb=12)
            self.assertEqual(payloads_before, {root: set(snap(root).values()) for root in roots})
            self.assertEqual([], [p for root in roots for p in root.glob("*_SWAP.ini")])
            with contextlib.redirect_stdout(io.StringIO()): self.assertEqual("PASS", mcm.verify_runtime_settings(c.ctx, cpu_cores=10, ram_gb=12)["status"])
            with contextlib.redirect_stdout(io.StringIO()): modops.restore(Path(rep["snapshot"]))
            self.assertEqual(before, {root: snap(root) for root in roots})
class INV25CharacterSkinFsmpAndRfrBosCoherence(unittest.TestCase):
    """holistic_qa raises exactly the v141 codes whose coherence invariant a random VFS stack breaks: no false positive, no false negative."""
    def test_codes_fire_iff_an_invariant_is_violated(self):
        r, bnp, fams, sfx = random.Random(f"{SEED}:INV25"), "BnP Male Skin", ("Males of Skyrim by zzjay", "Tempered Skins for Males"), ("", " 4K", " 2.2 fix", " Update", " v1.3")
        for i in range(60):
            kw, broken = {}, set()
            if (mode := r.randrange(5)):  # 1 same family, 2 split families, 3 BnP SK dummy, 4 BnP dummy under another skin
                fam = r.choice(fams) if mode in (2, 4) else bnp
                head, body = fam + r.choice(sfx), (bnp if mode == 2 else fam) + r.choice(sfx)
                kw["skin"] = [("head", head, 9), ("body_1", body, 9)] + ([(r.choice(("head_sk", "body_1_sk")), "BnP SK fix", r.choice((152, 256)))] if mode > 2 else [])
                broken |= {"skin_family_match"} if mode == 2 else {"sk_dummy_match"} if mode == 4 else set()
            if (hph := r.randrange(4)):  # morphs: HPH-named small, big; then maybe the esm or the HPH mesh
                kw["tri"] = ("Female Head Morphs for HPH", 10) if hph == 1 else ("Head Morphs", 200_001) if hph == 2 else ("Head Morphs", 10)
                kw["hph_esm"], kw["nif"] = r.random() < .3, r.choice((None, 10, 200_001))
                if hph < 3 and not kw["hph_esm"] and kw["nif"] != 200_001: broken.add("hph_mesh_morph_match")
            if r.random() < .5:
                kw["npc"] = (r.choice((0x7, 0x7, 0x01000007, 0x14)), r.choice(("Skyrim.esm", "Skyrim.esm", "Dawnguard.esm")), r.random() < .8)
                if kw["npc"] == (0x7, "Skyrim.esm", True): broken.add("no_player_000007_override")
            kw.update(hair=r.random() < .6, smp_dll=r.random() < .7, wind=(r.random() < .7, r.choice((0, 0.1, 0.5, 2.0))) if r.random() < .8 else None)
            if kw["hair"] and kw["smp_dll"] and kw["wind"] and kw["wind"][0] and kw["wind"][1] > 0.1: broken.add("fsmp_wind_safe_for_low_mass")
            kw.update(bos=r.random() < .6, rfr=(r.choice(("foo_SWAP.ini", "Data\\foo_SWAP.ini", "Data/BaseObjectSwapper/foo_SWAP.ini", "BaseObjectSwapper\\foo_SWAP.ini")), r.random() < .5) if r.random() < .8 else None)
            if kw["bos"] and kw["rfr"] and "BaseObjectSwapper" not in kw["rfr"][0]: broken.add("rfr_bos4_subdir_target")
            want = sorted({"skin_family_match": "SKIN_HEAD_BODY_MISMATCH", "sk_dummy_match": "SKIN_HEAD_BODY_MISMATCH", "hph_mesh_morph_match": "ORPHAN_HPH_ASSET",
                           "no_player_000007_override": "PLAYER_NPC_OVERRIDE", "fsmp_wind_safe_for_low_mass": "FSMP_WIND_EXPLOSION", "rfr_bos4_subdir_target": "RFR_LEGACY_BOS_TARGET"}[k] for k in broken)
            with self.subTest(seed=SEED, i=i, kw=kw), tempfile.TemporaryDirectory() as d: self.assertEqual(want, _p.v141_stack(d, **kw)[1])
class INV26Npc7ScandirEquivalenceAndTriHeaderSoundness(unittest.TestCase):
    def test_scandir_verdict_matches_winning_file_and_tri_threshold(self):
        r, names = random.Random(f"{SEED}:INV26"), ("A.esp", "B.esm", "C.esl", "Skyrim.esm", "Dawnguard.esm")
        bad, ok = (plugin_bytes([group("NPC_", record("NPC_", fid, [sub("EDID", b"P\0")]))], masters=("Skyrim.esm",)) for fid in (0x7, 0x14))
        for i in range(25):
            with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": "1"}):
                root, verts, active = Path(d), (2000, 2001)[i] if i < 2 else r.randint(100, 6000), r.sample(names[:3], r.randint(1, 3))
                for m in (roots := [f"mods/M{j}" for j in range(r.randint(2, 5))] + ["overwrite"]):
                    link = _p.put(root / m / "readme.txt", bad)  # a non-plugin file with a bad payload
                    for p in (root / m / r.choice((n, n.upper())) for n in r.sample(names, r.randint(0, 3))):
                        kind, data = r.randrange(6), r.choice((bad, ok, ok))
                        with contextlib.suppress(OSError): p.mkdir() if kind == 0 else p.symlink_to(link) if kind == 1 else p.write_bytes(data)  # symlinks need privilege on Windows
                _p.put(root / "mods/M0/meshes/actors/character/character assets/femalehead.tri", (b"FRTRI003" + struct.pack("<I", verts)).ljust(r.choice((64, 342_000)), b"\0"))
                _p.put(root / "p/modlist.txt", "".join(f"{'+' if m == 'mods/M0' or r.random() < .8 else '-'}{m[5:]}\n" for m in roots[:-1])), _p.put(root / "p/plugins.txt", "".join(f"*{n}\n" for n in (*names[3:], *active)))
                ctx = SimpleNamespace(profile_dir=root / "p", mo2=root, game=None)
                want, got = any((w := audit.winning_file(ctx, vfs.ordered_mods(ctx.profile_dir), n)) and w[1].read_bytes() == bad for n in active), audit.holistic_qa(ctx)["dimensions"]["characters"].get("warnings") or ()
                with self.subTest(seed=SEED, i=i, verts=verts): self.assertEqual((want, verts > 2000), ("PLAYER_NPC_OVERRIDE" in got, "ORPHAN_HPH_ASSET" in got))

class INV27ToolRegistryDAGPinAndHostBoundarySoundness(unittest.TestCase):
    def test_dag_merge_pins_and_host_boundaries(self):
        r, reg = random.Random(f"{SEED}:INV27"), te.load_tool_registry()
        self.assertTrue(all(te._pin(e)[1] and all(len(s) == 64 for s in te._pin(e)[1]) for e in reg.values() if e["enabled"]))
        for i in range(120):
            new = {n: {"enabled": r.random() < .8, "dag": {"tags": ["plugin"], "after": r.sample(["loot", "texgen"], r.randint(0, 2)), "before": r.sample(["bsa_pack", "shader_prewarm"], r.randint(0, 2))}} for n in (f"x{k}" for k in range(r.randint(1, 6)))}
            for a, b in zip(on := [n for n in new if new[n]["enabled"]], on[1:]): new[b]["dag"]["after"].append(a)
            pos = dict(zip(out := bp.merge_registry_stages(bp.STAGES, new), itertools.count()))
            with self.subTest(seed=SEED, i=i):
                self.assertEqual(set(bp.STAGES) | set(on), set(out))
                self.assertTrue(all(pos[d] < pos[s] for s, (deps, _t) in out.items() for d in deps) and all(pos[n] < pos[b] for n in on for b in new[n]["dag"]["before"]))
                self.assertEqual([out] * 2, [bp.merge_registry_stages(out, {}), bp.merge_registry_stages(bp.STAGES, new)])
                if on: self.assertRaises(ValueError, bp.merge_registry_stages, out, new)  # a second merge never duplicates a stage
                if len(on) > 1: self.assertRaisesRegex(ValueError, "cycle", bp.merge_registry_stages, bp.STAGES, {**new, on[0]: {"enabled": True, "dag": {"tags": ["plugin"], "after": [on[-1]]}}})
        def ok(**e):
            try: return bool(te.validate_tool_entry("t", {"label": "T", "enabled": False, "source": {"kind": "nexus", "modid": 1}, **e}))
            except ValueError: return False
        direct, repo = lambda host, sha="0" * 64: ok(source={"kind": "direct", "url": f"https://{host}/a.zip", "sha256": sha}), lambda name: ok(source={"kind": "github", "repo": name})
        runs = lambda mod: ok(exe="t.exe", pin={"label": "x", "version": "1", "source": "s", "sha256": {}}, run={"argv": ["-x"], "output_mod": mod})
        for check, good, bad in ((direct, ("example.com", "nexus-cdn.com.evil.org"), ("nexus-cdn.com", "cf-files.nexus-cdn.com", "a.nexus-cdn.com.", "www.nexusmods.com")),
                                 (runs, ("Tool Output", "Console", "COM10"), ("NUL", "con", "Aux.txt", "COM1", "lpt9 .x", "..", "a/b")), (repo, ("a/b.c", "a/.github"), ("a/..", "a/.", "../b", "a/../b"))):
            for value in good + bad: self.assertIs(value in good, check(value), value)
        self.assertFalse(direct("example.com", "0" * 63) or ok(enabled=True))  # enabled needs a pin
class INV28InstalledModRegistryFileIdDisambiguation(unittest.TestCase):
    def test_modid_and_fileid_pick_one_folder_in_any_order(self):
        r = random.Random(f"{SEED}:INV28")
        for i in range(200):
            rows = [{"folder": f"F{m}_{f}", "modid": m, "fileid": f, "enabled": r.random() < .5} for m in r.sample(range(1, 50), 3) for f in r.sample(range(1, 90), r.randint(1, 4))]
            want, shuffled = r.choice(rows), r.sample(rows, len(rows))
            with self.subTest(seed=SEED, i=i): self.assertEqual({want["folder"]}, {rq.match_installed_mod({"mods": m}, modid=want["modid"], fileid=f)["folder"] for m in (rows, shuffled) for f in (want["fileid"], str(want["fileid"]))})
class _RenewalProof(FakeRenewal):
    CAND = {"id": "nx-9", "name": "NewMod", "modid": 9, "fileid": 90, "quality_tier": 3, "pin_verified": True, "save_safe": True, "plugins": ["NewMod.esp"], "archive": "NewMod-1.0.zip"}
    def spec(self): return {"slots": {"s": {"current": "old", "candidates": [{"id": "old", "name": "OldMod", "catalogue_name": "OldMod", "modid": 1111, "fileid": 2222, "quality_tier": 1, "pin_verified": True, "plugins": ["OldMod.esp"]}, {**self.CAND, "sha256": self.sha}]}}}
    def run_renewal(self, **kw):
        with contextlib.redirect_stdout(io.StringIO()): return self.renew(self.spec(), stage_hooks=kw)["results"][0]
    def world(self):
        roots = [self.mo2 / "mods", self.mo2 / "overwrite", *(self.prof / n for n in size.SNAPSHOT_FILES), self.ctx.catalogue]
        return {str(p): p.read_bytes() for root in roots for p in (root.rglob("*") if root.is_dir() else [root]) if p.is_file()}
class INV29RenewalConservationCrossSlotUniquenessAndForeignDirGuard(_RenewalProof, unittest.TestCase):
    def test_random_slots_never_share_a_mod(self):
        r, ups = random.Random(f"{SEED}:INV29"), 0
        ident = lambda c: {("id", c["id"]), ("m", c["modid"]), *([("r", c["repo"].casefold())] if c.get("repo") else [])}
        for i in range(300):
            pool = [{"id": f"c{k}", "modid": r.choice((k, 100 + k % 4)), "quality_tier": r.randint(1, 4), "pin_verified": r.random() < .9, "save_safe": True, **({"repo": r.choice(("O/R", "o/r", "A/B"))} if r.random() < .3 else {})} for k in range(12)]
            slots = {f"s{k}": {"current": f"c{k}", "candidates": [pool[k], *r.sample(pool[4:] + [pool[(k + 1) % 4]], 4)]} for k in range(4)}
            by, plan = {c["id"]: c for c in pool}, size.plan_slot_renewals(slots)
            for name, row in ((n, w) for n, w in plan.items() if w["decision"] == "UPGRADE_REPLACE"):
                ups, others = ups + 1, set().union(*(ident(by[s["current"]]) | (ident(by[plan[n]["id"]]) if plan[n]["decision"] == "UPGRADE_REPLACE" else set()) for n, s in slots.items() if n != name))
                with self.subTest(seed=SEED, i=i, slot=name): self.assertEqual(set(), ident(by[row["id"]]) & others)
        self.assertGreater(ups, 100)
    def test_enabled_count_is_conserved_and_a_foreign_folder_is_refused(self):
        enabled = lambda: ((self.prof / "modlist.txt").read_text(encoding="utf-8").count("+"), sum(e["enabled"] for e in modops.load_json(self.ctx.catalogue)["entries"]))
        foreign, before, world, res = put(self.mo2 / "mods/NewMod/mine.txt", b"owner"), enabled(), self.world(), self.run_renewal()
        self.assertEqual(("QUARANTINED", True, world), (res["status"], "FOREIGN_MOD_DIR_COLLISION" in res["reason"], self.world()))
        foreign.unlink(), foreign.parent.rmdir()
        self.assertEqual(("PROMOTED", before), (self.run_renewal()["status"], enabled()))
        self.assertEqual({"+NewMod", "-OldMod"}, set((self.prof / "modlist.txt").read_text(encoding="utf-8").split()))
class INV30HardwareResolutionMonotonicityAndSeparatorInvariance(unittest.TestCase):
    def test_every_separator_ceiling_and_incumbent(self):
        name = lambda k, a, b: f"Rocks{a}{k}K{b}Parallax" if k else "Rocks Parallax"
        for (tier, cap), new, old, a, b in itertools.product((("1K", 1), ("2K", 2), ("4K", 8)), (0, 1, 2, 4, 8), (0, 1, 2, 4, 8), "_- (", "_- )"):
            with self.subTest(tier=tier, new=new, old=old, a=a, b=b): self.assertIs((not new or new <= cap) and not (old <= cap and 0 < new < old), size.res_fits(tier, name(old, b, a), name(new, a, b)))
        for a, b, tier in itertools.product("_- ", "_- ", ("1K", "2K")):
            for rows in itertools.permutations({"fileId": k, "name": name(k, a, b), "version": "1", "category": "MAIN"} for k in (4, 8)): self.assertEqual(4, src._pick_main(rows, tier)["fileId"], (a, b, tier))
class INV31RenewalRollbackExactStateAndUniqueSnapshotIds(_RenewalProof, unittest.TestCase):
    def test_every_failing_stage_restores_the_exact_bytes(self):
        put(self.mo2 / "overwrite/keep/a.bin", b"\x00\xff"), put(self.prof / "plugins.txt", b"\xef\xbb\xbf*Skyrim.esm\r\n*OldMod.esp\r\n")
        before, stages = self.world(), [s for s in size.STAGES if s != "R0"]
        def boom(): raise OSError("disk full")
        dirty = lambda: bool(put(self.prof / "modlist.txt", "+Broken\n") and put(self.mo2 / "overwrite/new.bin", b"n") and (self.mo2 / "overwrite/keep/a.bin").unlink())  # damages the live profile, then fails
        for i, (stage, hook) in enumerate(itertools.product(stages, (boom, dirty)), 1):
            res = self.run_renewal(**{stage: hook})  # a failing R8 also undoes the R7 promotion
            with self.subTest(stage=stage, i=i): self.assertEqual(("QUARANTINED", False, before, i), (res["status"], "SNAPSHOT" in res["reason"], self.world(), len([p for p in (self.base / "snaps").iterdir() if not p.name.startswith(".")])))
        self.assertEqual("PROMOTED", self.run_renewal()["status"])
class INV32SnapshotIntegrityTamperRefusal(FakeMO2, unittest.TestCase):
    def test_one_changed_or_injected_file_restores_nothing(self):
        r = random.Random(f"{SEED}:INV32")
        self.profile_files(modlist="+A\n", plugins="*A.esp\n"), put(self.ctx.profile_dir / "saves/s.ess", b"save"), put(self.mo2 / "mods/A/a/x.bin", b"good"), put(self.ini / "Skyrim.ini", "[General]\n")
        live = lambda: {str(p): p.read_bytes() for root in (self.ctx.profile_dir, self.mo2 / "mods", self.ini) for p in root.rglob("*") if p.is_file()}
        with contextlib.redirect_stdout(io.StringIO()):
            snap, good = modops.snapshot(self.ctx, mods=["A"]), live()
            for path in good: Path(path).write_bytes(b"live")
            changed, files = live(), [p for p in (snap / "payload").rglob("*") if p.is_file()]
            for victim in files:
                at = r.randrange(len(raw := victim.read_bytes()))
                victim.write_bytes(raw[:at] + bytes([raw[at] ^ 1 << r.randrange(8)]) + raw[at + 1:])
                with self.subTest(victim=victim.name): self.assertRaises(modops.ModopsError, modops.restore, snap), self.assertEqual(changed, live())
                victim.write_bytes(raw)
            for extra in (put(p / "injected.esp") for p in {p.parent for p in files} - {snap / "payload"}):
                with self.subTest(extra=extra): self.assertRaises(modops.ModopsError, modops.restore, snap), self.assertEqual(changed, live()), extra.unlink()
            modops.restore(snap)
        self.assertEqual(good, live())
class INV33ZeroGeneratorPlayer0x7NonMutation(ts._ProfileBase, unittest.TestCase):
    PEER = ("skyrim.esm", 0x800, b"NPC_")  # the positive control beside the player
    def test_cht_fill_and_conflict_patch_emit_the_peer_never_the_player(self):
        npc = lambda fid, name, extra=(): record("NPC_", fid, [sub("EDID", z(f"N{fid}")), sub("VMAD", _vmad_obj(0x14)), sub("FULL", z(name)), *extra])
        plug = lambda name, *extra, masters=("Skyrim.esm",): plugin_bytes([group("NPC_", b"".join(npc(f, name, extra) for f in (7, 0x800)))], masters=masters)
        for name, data in (("Skyrim.esm", plug("Prisoner", masters=())), ("A.esp", plug("Iron Man", sub("SNAM", struct.pack("<II", 0x900, 1)))), ("B.esp", plug("Prisoner"))): self.mod(name[:-4], {name: data})
        visible = {n.casefold(): {"name": n, "path": self.mo2 / "mods" / n[:-4] / n} for n in ("Skyrim.esm", "A.esp", "B.esp")}
        fix = lambda fid: {"id": f"f{fid}", "plugin": "Skyrim.esm", "type": "NPC_", "object_id": fid, "script": "S", "properties": [{"name": "P", "target": {"plugin": "Skyrim.esm", "object_id": 0x800, "type": "NPC_", "edid": "N2048"}}]}
        got = cp.run(order := [v["name"] for v in visible.values()], visible, set(), lambda _k: frozenset({"Names", "Actors.Factions.Add"}), vmad_fixes=[fix(7), fix(0x800)])
        self.assertEqual(([self.PEER], [self.PEER], True), ([p["rk"] for p in got["analysis"]["plans"]], [i["rk"] for k, i in got["items"] if k == "rec"], "VMAD_FIX VMAD_FIX_PLAYER_REFUSED" in {s["reason"] for s in got["skipped"]}))
        self.profile(["B", "A", "Skyrim"], order)
        res = tr.build_cht_fill(self.ctx, {"Prisoner": "囚犯", "Iron Man": "鐵人"}, self.base / "out" / tr.FILL_NAME)
        self.assertEqual({self.PEER}, set().union(*(cp.scan_plugin(f["path"], Path(f["path"]).name)["recs"] for f in res["files"])))
    def test_face_forward_repairs_the_peer_never_the_player(self):
        broken, key = (t := _face(self)).subs([0x01000800]), ("skyrim.esm", "00000800")
        for name in ("Patch", "Fill"): pf.write_plugin(t.mods / name / f"{name}.esp", ["Skyrim.esm", "Gone.esp"], {b"NPC_": {7: broken, pf.NPC: broken}})
        self.assertEqual([key], [row[0] for row in ff.detect(ff._load_order(t.load_order()))])
        self.assertEqual((["skyrim.esm:00000800"], {key}), (ff.run(t.load_order(), t.base, t.state)["npcs"], set(ff.chk.npc_records(t.mods / ff.MOD / ff.PLUGIN))))
def _face(case):  # the P3 face-forward world: broken heads whose FaceGen source is Skyrim.esm
    t = pf.FaceForwardTests("load_order")
    t.setUp(), case.addCleanup(t.doCleanups)
    return t
class INV34FaceForwardBijectiveRemap253CapAndUnicodeMasters(unittest.TestCase):
    def test_remap_is_a_bijection_and_masters_encode(self):
        r = random.Random(f"{SEED}:INV34")
        for i in range(100):
            used, pos = set(r.sample(pool := [f"m{k}.esp" for k in range(300)], r.randint(1, 253))), {n: k for k, n in enumerate(r.sample(pool, 300))}
            masters, fid = ff.compact_masters(used, pos)
            keys = {(r.choice(masters), r.randrange(1, 1 << 24)) for _ in range(60)}
            with self.subTest(seed=SEED, i=i): self.assertEqual((sorted(used, key=pos.get), keys), (masters, {(masters[v >> 24], v & 0xFFFFFF) for v in map(fid, keys)}))
        for name, raw in (("中文臉.esp", "中文臉.esp".encode()), ("é.esp", b"\xe9.esp"), ("A.esp", b"A.esp")): self.assertEqual(raw + b"\0", cp.encode_master(name))
    def test_build_stops_at_253_masters_and_keeps_every_reference(self):
        t, npcs, face = _face(self), (0x800, 0x801, 0x802), "中文臉.esp"
        t.skyrim = {n: pf.npc() for n in npcs}
        t.write_game(), pf.make_bsa(t.game / "Skyrim - Meshes0.bsa", [f("skyrim.esm", n) for n in npcs for f in (pf.facegeom, pf.tint)])
        t.order, t.names, ghosts = ["P0", "P1", "P2"], ["Skyrim.esm", "P0.esp", "P1.esp", "P2.esp"], {}
        for k, (n, count) in enumerate(zip(npcs, (150, 150, 60))):
            ghosts[n] = [f"g{k}.esp", face, *(f"g{k}_{j}.esp" for j in range(count - 2))]  # PNAM points at the ASCII master
            pf.write_plugin(t.mods / f"P{k}/P{k}.esp", ["Skyrim.esm", *(g.encode().decode("latin-1") for g in ghosts[n])], {b"NPC_": {n: t.subs([0x01000999], [(b"SPLO", pf.u32((j + 1) << 24 | 0xA00 + j)) for j in range(count)])}})
        res, out = ff.run(t.load_order(), t.base, t.state), t.mods / ff.MOD / ff.PLUGIN
        self.assertEqual(("GENERATED", ["skyrim.esm:00000800", "skyrim.esm:00000802"], [("skyrim.esm:00000801", "MORE_THAN_253_MASTERS")]), (res["status"], res["npcs"], [tuple(u) for u in res["unfixed"]]))
        self.assertTrue(len(masters := ff._header(out)[0]) == len(set(masters)) <= 253 and "中文臉.esp".encode() + b"\0" in out.read_bytes())
        for n in (0x800, 0x802):
            _head, subs, names = ff._raw_npcs(out, {key := ("skyrim.esm", f"{n:08x}")})[key]
            self.assertEqual([(g, 0xA00 + j) for j, g in enumerate(ghosts[n])], [(names[v >> 24], v & 0xFFFFFF) for tag, p in subs if tag == b"SPLO" for v in struct.unpack("<I", p)])
class INV35UniversalTuneBoundsAndOSRestoreIdempotence(FakeMO2, unittest.TestCase):
    def test_framerates_stay_ordered_and_below_refresh(self):
        self.profile_files(modlist="+Core\n")
        put(self.mo2 / "mods/Core/SKSE/Plugins/EngineFixes.toml", "[Patches]\n"), put(self.mo2 / "mods/Core/SKSE/Plugins/SSEDisplayTweaks.ini", "[Render]\n"), put(self.mo2 / "mods/Core/SKSE/Plugins/CommunityShaders.dll")
        r = random.Random(f"{SEED}:INV35")
        for hz, vrr in itertools.product(sorted({24, 30, 48, 60, 144, 199, 200, 240, 360, *r.sample(range(24, 361), 12)}), (True, False, None)):
            fps, gpu, vram = r.choice((None, 30, 90, 500)), r.choice((None, "NVIDIA GeForce RTX 5090", "AMD Radeon RX 7900 XTX", "Intel(R) UHD Graphics")), r.choice((None, 6, 8, 12, 24, 32))
            put(self.ctx.profile_dir / "modops-hardware-report.json", json.dumps({"gpu": {"vram_bytes": vram and vram << 30}}))
            res = st.tune(self.ctx, fps=fps, dry_run=True, hardware={"width": 1920, "height": 1080, "refresh_hz": hz, "vrr": vrr, "gpu": gpu})
            val = {s["key"]: s["new"] for f in res["files"] for s in f["settings"]}
            lo, hi, cap = (int(val[k]) for k in ("MinimumFramerate", "MaximumFramerate", "FramerateLimit"))
            with self.subTest(seed=SEED, hz=hz, vrr=vrr, fps=fps, gpu=gpu, vram=vram):
                self.assertTrue(0 < lo <= cap <= hz and lo <= hi <= hz, (lo, hi, cap))
                if vram is None: self.assertEqual(("medium", True, False), (*(st._hw_preset(self.ctx)[k] for k in ("name", "fallback")), res["frame_generation"]))
                if gpu is None or hz < 200: self.assertFalse(res["frame_generation"])
    def test_os_apply_then_restore_is_the_identity(self):
        r, exe = random.Random(f"{SEED}:INV35os"), r"C:\Games\Skyrim Special Edition\SkyrimSE.exe"
        ctx, _ = SimpleNamespace(mo2=Path("E:/M"), profile_dir=self.base, game_exe=exe), put(self.base / "modops-hardware-report.json", json.dumps({"system": {"hardware_gpus": 2}}))
        for i in range(40):
            fake = _os.FakeOS()
            fake.la, fake.d83, fake.active = r.randrange(4), r.randrange(2), r.choice(sorted(fake.schemes))
            for _name, (hive, key, value, _rec) in _os.hw.OS_REGISTRY.items():
                fake.reg.pop((hive, key, value), None)
                if r.random() < .7: fake.reg[(hive, key, value)] = r.randrange(6)
            if r.random() < .7: fake.reg[("HKCU", _os.hw.AUTOHDR_KEY, exe)] = r.choice(("AutoHDREnable=1;", "AppStatus=1;gpupreference=1;", "GpuPreference=2;", ""))
            before, kw = fake.state(), {"include_mpo": r.random() < .5, "fix_autohdr": r.random() < .5, "reg_reader": fake.read, "cache_dirs": []}
            with self.subTest(seed=SEED, i=i), mock.patch.object(_os.hw, "has_battery", return_value=r.random() < .5):
                res = _os.hw.apply_os_optimization(ctx, dry_run=False, backup_dir=self.base, runner=fake.run, reg_writer=fake.write, **kw)
                self.assertEqual([], _os.hw.apply_os_optimization(ctx, runner=fake.run, **kw)["steps"])  # a second apply plans nothing
                for _ in range(2): _os.hw.restore_os_optimization(res["backup"], runner=fake.run, reg_writer=fake.write), self.assertEqual(before, fake.state())
class INV36VersionWeakOrderAndUpdateEpistemicHonesty(FakeMO2, unittest.TestCase):
    def test_strict_weak_order_and_zero_padding(self):
        r, newer, core = random.Random(f"{SEED}:INV36"), modops.version_newer, lambda: ".".join(str(r.randrange(3)) for _ in range(r.randint(1, 4)))
        vs = [r.choice(("", "v")) + core() + r.choice(("", "", "a", "g", "-rc1", "rc2", "-beta", "-beta.2", "-alpha")) for _ in range(60)]
        same = lambda x, y: not newer(x, y) and not newer(y, x)
        for a, b, c in (r.choices(vs, k=3) for _ in range(6000)):
            if newer(a, a) or newer(a, b) and newer(b, a) or newer(a, b) and newer(b, c) and not newer(a, c) or same(a, b) and same(b, c) and not same(a, c): self.fail(f"not a strict weak order: {a} {b} {c}")
        for v in (core() for _ in range(100)): self.assertTrue(v.count(".") == 3 or same(v, v + ".0") and newer(v, v + "-rc1") and newer(v + "g", v + "f") and newer(v + "f", v), v)
    def test_an_unknown_check_is_never_up_to_date_and_never_wipes(self):
        self.args.include_tools, path = self.catalog([]) is None, self.mo2 / "modops/tool-updates.json"
        for states in itertools.product(("unknown", "same", "newer"), repeat=3):
            modops.write_json(path, {"updates": [{"name": f"T{i}"} for i in range(3)]})
            rows = [{"name": f"T{i}", "source": "tool", "repo": f"o/t{i}", "installed": "1", "available": {"same": "1", "newer": "2"}.get(s, s), "update": s == "newer"} for i, s in enumerate(states)]
            with self.subTest(states=states), mock.patch.object(modops, "detect_updates", return_value=rows), contextlib.redirect_stdout(io.StringIO()) as out: modops.run_update(self.args)
            text, kept = out.getvalue(), {u["name"] for u in modops.load_json(path)["updates"]}
            self.assertEqual(("unknown" in states, set(states) == {"same"}, {f"T{i}" for i, s in enumerate(states) if s != "same"}), ("UNVERIFIED (unknown)" in text, "up to date" in text, kept), states)
def _env(case, base):  # a FakeMO2 environment used as a helper: it is never collected as a TestCase of its own
    t = type("Env", (base, unittest.TestCase), {"runTest": lambda self: None})()
    t.setUp(), case.addCleanup(t.doCleanups)
    return t
class INV37PersistentWorldCellIsNeverPlacedInAnExteriorBlock(unittest.TestCase):
    def test_persistent_cell_is_skipped_and_its_exterior_twin_is_forwarded(self):
        t, wrld = _env(self, cpt.T12ConflictPatchEnv), record("WRLD", 60, [sub("EDID", z("Tamriel")), sub("DATA", b"\0")])
        def world(image, persistent=0x400):
            cell = lambda fid, grid, flags: record("CELL", fid, [sub("EDID", z(f"C{fid}")), sub("DATA", bytes(2)), sub("XCLC", struct.pack("<iiI", *grid, 0)), sub("XCIM", struct.pack("<I", image))], flags)
            block = group(struct.pack("<hh", 1, -1), group(struct.pack("<hh", 4, -1), cell(0x812, (-5, 39), 0), 5), 4)
            return [group("WRLD", wrld + group(struct.pack("<I", 60), cell(0x813, (0, 0), persistent) + block, 1))]
        for flags, forwarded, skipped in ((0x400, {0x812}, {("CELL skyrim.esm:000813", "PERSISTENT_WORLD_CELL")}), (0, {0x812, 0x813}, set())):  # only the flag decides
            res, order, visible = t.three(world(0x901, flags), world(0x911, flags), world(0x901, flags), {"a.esp": {"C.ImageSpace"}})
            path, info, _ = t.written(res, order, visible)  # runs validate_plugin
            got = t.read_back(path)
            with self.subTest(flags=flags):
                self.assertEqual((forwarded, skipped), ({k[1] for k in got if k[2] == b"CELL"}, {(s["record"], s["reason"]) for s in res["skipped"]}))
                self.assertEqual({t.sky_key(0x911)}, {t.keys(got["skyrim.esm", n, b"CELL"], "XCIM")[0] for n in forwarded})
class INV38Utf8MasterRoundTripsEndToEnd(unittest.TestCase):
    def test_chinese_master_survives_read_patch_and_validate(self):
        for name, raw in (("中文模組.esp", "中文模組.esp".encode()), ("é模.esp", "é模.esp".encode()), ("é.esp", b"\xe9.esp")):
            t, armo = _env(self, cpt.T12ConflictPatchEnv), lambda *kw: cpt.ag(cpt.armo(0x800, "Base", kw))
            t.game_plugin(cpt.SKY, plugin_bytes(armo(0x900)))
            t.mod("Han", {name: plugin_bytes([], masters=(cpt.SKY,))}), t.mod("ModB", {"B.esp": plugin_bytes(armo(0x900), masters=(cpt.SKY,))})
            t.mod("ModA", {"A.esp": plugin_bytes(armo(0x900, 0x01000A00), masters=(cpt.SKY, "@@")).replace(sub("MAST", b"@@\0"), sub("MAST", raw + b"\0"))})
            data = bytearray((path := t.mo2 / "mods/ModA/A.esp").read_bytes())
            struct.pack_into("<I", data, 4, data.index(b"GRUP") - 24), path.write_bytes(data)  # the real name is longer than its placeholder
            self.assertEqual([cpt.SKY, name], vfs._tes4(path)["masters"])
            res, order, visible = t.execute(["ModB", "ModA", "Han"], [name, "A.esp", "B.esp"], {"a.esp": {"Keywords"}})
            out, info, built = t.written(res, order, visible)  # runs validate_plugin
            with self.subTest(name=name):
                self.assertEqual(([cpt.SKY, name], info["masters"], True), (info["masters"], vfs._tes4(out)["masters"], sub("MAST", raw + b"\0") in built))
                self.assertIn((name.casefold(), 0xA00), t.keys(t.read_back(out)["skyrim.esm", 0x800, b"ARMO"], "KWDA"))
                out.write_bytes(built.replace(raw, b"x" * len(raw)))  # counterexample: another master of the same length
                self.assertRaisesRegex(ValueError, "masters not in the load order", cp.validate_plugin, out, info, order, visible)
class INV39LootLiteralNamesAreNotRegexes(unittest.TestCase):
    def test_literal_metacharacters_and_real_regexes(self):
        active = lambda text, *on: bt.evaluate(f'active("{text}")', bt.ConditionContext(active=on))
        for name, regex_twin in (("Foo+Bar.esp", "FoooBar.esp"), ("Mod (SE).esp", "Mod SE.esp"), ("Patch [1].esp", "Patch 1.esp")):
            with self.subTest(name=name): self.assertEqual([True, True, False, False], [active(name, name), active(name, name.upper()), active(name, regex_twin), active(name)])
        for text, on, want in ((r"Patch \[\d\]\.esp", "Patch [1].esp", True), (r"Foo.*\.esp", "Foo+Bar.esp", True), (r"(A|B)\.esp", "B.esp", True), (r"Foo.*\.esp", "Bar.esp", False)):
            with self.subTest(text=text, on=on): self.assertIs(want, active(text, on))
class INV40KilledCompactAndFaceForwardRetryAndCellGuard(unittest.TestCase):
    def compact(self):
        t = sc.CompactSmoke("_run_one")
        t.setUp(), self.addCleanup(t.doCleanups)
        return t, t.folder / ".modops-compact/Pack.esp.orig"
    def test_a_killed_compact_retries_and_a_foreign_backup_is_kept(self):
        t, orig = self.compact()
        put(orig, t.original), put(t.folder / ".modops-compact-Pack.esp.tmp", b"half")  # killed before the receipt
        self.assertEqual(("COMPACTED", t.original, "RESTORED", t.original), (t._run_one()["status"], orig.read_bytes(), sc.compact.restore_compacted(t.path)["status"], t.path.read_bytes()))
        t, orig = self.compact()
        real = os.replace
        def killed(src, dst): return None if Path(dst) == t.path else real(src, dst)  # receipt written, plugin never swapped
        with mock.patch.object(sc.compact.os, "replace", killed): t._run_one()
        self.assertEqual((t.original, True, "COMPACTED"), (t.path.read_bytes(), orig.with_name("Pack.esp.json").is_file(), t._run_one()["status"]))
        t, orig = self.compact()
        put(orig, b"another version")  # counterexample: the only copy of other bytes
        self.assertEqual(("RECEIPT_CONFLICT", b"another version", t.original), (t._run_one()["reason"], orig.read_bytes(), t.path.read_bytes()))
    def test_a_remapped_interior_cell_is_refused(self):
        t, fid = self.compact()[0], 0x12345
        nest = lambda rec: sc.group(int.from_bytes(b"CELL", "little"), sc.group(fid % 10, sc.group(fid // 10 % 10, rec, 3), 2), 0)
        body = sc.sr(b"EDID", b"Room\0") + sc.sr(b"DATA", b"\1\0")
        t.path.write_bytes(data := sc.plugin(nest(sc.record(b"CELL", fid, body))))
        res = t._run_one()
        self.assertEqual(("UNSUPPORTED_RECORD", True, data), (res["reason"], "CELL block labels" in res["detail"], t.path.read_bytes()))
        t.path.write_bytes(sc.plugin(nest(sc.record(b"MISC", fid, sc.sr(b"EDID", b"Room\0")))))  # the same tree without a CELL
        self.assertEqual("COMPACTED", t._run_one()["status"])
    def test_a_killed_face_forward_is_not_foreign(self):
        for left in ((), (ff.PLUGIN + ".tmp",), (ff.PLUGIN + ".tmp", ff.RECEIPT + ".modops-tmp")):
            for foreign in ((), ("owner.txt",), (ff.PLUGIN,)):
                t = _face(self)
                (folder := t.mods / ff.MOD).mkdir()
                for n in left + foreign: put(folder / n, b"mine")
                with self.subTest(left=left, foreign=foreign):
                    self.assertEqual("FOREIGN_FOLDER" if foreign else "GENERATED", ff.run(t.load_order(), t.base, t.state)["status"])
                    self.assertEqual([b"mine"] * len(foreign), [(folder / n).read_bytes() for n in foreign])
class INV41LargeDumpAndUniqueOsBackups(FakeMO2, unittest.TestCase):
    def test_a_bad_or_oversized_dump_is_reported_and_never_read_into_memory(self):
        dump, quiet = self.base / "dumps/SkyrimSE.exe.1.dmp", {"event_reader": lambda *_a, **_k: None, "skse_reader": lambda *_a: []}
        def collect():
            with contextlib.redirect_stdout(io.StringIO()), mock.patch.object(Path, "read_bytes", side_effect=AssertionError("dump read into memory")): return ad.collect(self.ctx, 0, dump_root=dump.parent, papyrus_reader=lambda *_a: [], **quiet)
        put(dump, minidump())
        self.assertEqual((str(dump), False), (collect()["dump"], "dump_error" in collect()))
        with mock.patch.object(ad.mmap, "mmap", side_effect=OSError(12, "Not enough memory")): self.assertIn("Not enough memory", collect()["dump_error"])
        with mock.patch.object(ad, "MAX_DUMP_BYTES", 1 << 20):
            with dump.open("r+b") as f: f.truncate((1 << 20) + 1)
            self.assertEqual((None, True), ((res := collect())["dump"], "invalid minidump header" in res["dump_error"]))
        put(dump, b"")
        self.assertIn("dump_error", collect())
    def test_two_backups_in_one_clock_tick_never_collide(self):
        fake, ctx = _os.FakeOS(), SimpleNamespace(mo2=Path("E:/M"), profile_dir=self.base, game_exe=None)
        before, kw = fake.state(), {"dry_run": False, "backup_dir": self.base / "b", "runner": fake.run, "reg_writer": fake.write, "reg_reader": fake.read, "cache_dirs": []}
        with mock.patch.object(_os.hw.time, "time_ns", return_value=10**18), mock.patch.object(_os.hw.time, "strftime", return_value="20260101-000000"):
            first, second = (_os.hw.apply_os_optimization(ctx, **kw)["backup"] for _ in range(2))
        self.assertEqual({Path(first), Path(second)}, set((self.base / "b").glob("os-optimize-backup-*.json")))
        self.assertTrue(first != second and fake.state() != before)
        _os.hw.restore_os_optimization(first, runner=fake.run, reg_writer=fake.write)
        self.assertEqual(before, fake.state())  # the second backup did not overwrite the first
class INV42ReceiptStateHashHairMassAndHolisticPrecision(unittest.TestCase):
    def test_a_receipt_is_fresh_only_while_its_state_hash_matches(self):
        with tempfile.TemporaryDirectory() as d:
            prof, now = Path(d) / "profiles/P", time.time()
            put(prof / "plugins.txt", "*A.esp\n"), put(prof / "modlist.txt", "+A\n-B\n")
            for name, (key, kind) in audit.EVIDENCE.items():
                write = (lambda _c, n, body: modops.write_json(prof / n, body)) if name == "done" else modops.write_state_receipt
                write(SimpleNamespace(profile_dir=prof), f"modops-{name}.json", {key: kind()})
            touch = lambda: [os.utime(prof / n, (now + 30, now + 30)) for n in ("plugins.txt", "modlist.txt")]
            touch()  # MO2 rewrote both lists unchanged
            self.assertEqual(["done"], audit._stale_evidence(prof))
            for name, text in (("modlist.txt", "+A\n+B\n"), ("plugins.txt", "A.esp\n*B.esp\n")):
                old = (prof / name).read_text(encoding="utf-8")
                put(prof / name, text), touch()
                with self.subTest(changed=name): self.assertEqual(list(audit.EVIDENCE), audit._stale_evidence(prof))
                put(prof / name, old), touch()
            self.assertEqual(["done"], audit._stale_evidence(prof))
    def test_wind_warns_only_on_the_winning_low_mass(self):
        for mass, bad in (("0.01", True), ("50", False), ("<!-- x -->50", False)):
            xml = f"<!-- <mass>0.01</mass> --><mass>{mass}</mass>" if mass == "50" else f"<mass>{mass}</mass>"
            with self.subTest(mass=mass), tempfile.TemporaryDirectory() as d:  # "Extra" wins over the remake's own 0.01
                self.assertEqual(["FSMP_WIND_EXPLOSION"] if bad else [], _p.v141_stack(d, hair=True, smp_dll=True, wind=(True, 1.0), files=[("meshes/hair/smp/hair.xml", xml)])[1])
    def test_known_upstream_gaps_are_info_and_new_ones_warn(self):
        vmad = lambda n: struct.pack("<hhHH", 5, 2, 1, len(n)) + n.encode() + b"\0\0\0"
        known = "MAG_JourneymanDistribution_Script"
        for plugin, script, want in (("Journeyman.esp", known, "INFO"), ("Journeyman.esp", "qf_new", "WARN"), ("Other.esp", known, "WARN")):
            for udr, conflicts in (({"Dawnguard.esm": 2}, "INFO"), ({"Dawnguard.esm": 2, "Mod.esp": 1}, "WARN")):
                with self.subTest(plugin=plugin, script=script, udr=udr), tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": "1"}):
                    ctx = SimpleNamespace(profile_dir=Path(d) / "p", mo2=Path(d), game=None)
                    put(Path(d) / "mods/Q" / plugin, plugin_bytes([group("QUST", record("QUST", 0x800, [sub("VMAD", vmad(script))]))]))
                    put(ctx.profile_dir / "modlist.txt", "+Q\n"), put(ctx.profile_dir / "plugins.txt", f"*{plugin}\n")
                    modops.write_json(ctx.profile_dir / "modops-deleted-records.json", {"status": "WARN", "udr": {"by_plugin": udr}})
                    dims = audit.holistic_qa(ctx)["dimensions"]
                    self.assertEqual((want, conflicts), (dims["quests"]["status"], dims["conflicts"]["status"]))

if __name__ == "__main__":
    unittest.main()
