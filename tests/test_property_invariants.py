from __future__ import annotations
import json, math, os, random, struct, sys, tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2, ROOT, modops
import modops_bashtags as bt
import modops_bootstrap as boot
import modops_build_pipeline as bp
import modops_conflict_patch as cp
import modops_done as done_mod
import modops_fastpath as fp
import modops_lean as lean
import modops_lod as lod
import modops_model_translate as mt
import modops_models as models
import modops_shared as sh
import modops_sort as sort
import modops_stability as st
import modops_translate as tr
import modops_uiqa as uiqa
import modops_worldqa as wq
from _helpers import group, plugin_bytes, sub, z
U32 = lambda v: struct.pack("<I", v)
raw_rec = lambda kind, fid, body, flags=0: kind + struct.pack("<IIIIHH", len(body), flags, fid, 0, 44, 0) + body
class PropertyInvariantsTest(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.rng = random.Random(20261203)
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        self.ctx.backup.mkdir(parents=True, exist_ok=True)
    def test_c14_tasklist_pids_toolhelp_fast_path_and_fallbacks(self):
        ok = SimpleNamespace(returncode=0, stdout='"SkyrimSE.exe","1234","Console","1","100"\n')
        snap = {77: (4, "explorer.exe"), 1234: (4, "skyrimse.exe")}
        with mock.patch.object(st.os, "name", "nt"), mock.patch.object(st, "_toolhelp_processes", return_value=snap) as th, mock.patch.object(st.subprocess, "run", side_effect=AssertionError("tasklist spawned")):
            st.subprocess.run.__module__ = "subprocess"  # stand-in for the unpatched stdlib function
            self.assertEqual({1234}, st._tasklist_pids(n for n in ("SkyrimSE.exe",)))
            th.assert_called_once_with(strict=True)
        for case in ("toolhelp_error", "no_windll", "runner", "patched_run"):
            with self.subTest(case=case), mock.patch.object(st.os, "name", "nt"), mock.patch.object(st, "_toolhelp_processes", side_effect=AttributeError("no WinDLL") if case == "no_windll" else OSError("snap")) as th, mock.patch.object(st.subprocess, "run", return_value=ok) as run:
                if case != "patched_run": run.__module__ = "subprocess"
                runner = mock.Mock(return_value=ok) if case == "runner" else None
                self.assertEqual({1234}, st._tasklist_pids((n for n in ("SkyrimSE.exe",)), runner=runner))
                self.assertEqual((case in ("toolhelp_error", "no_windll"), 1), (th.called, (runner or run).call_count))
    def test_prop_windows_process_guard_truth_table(self):
        runner = mock.Mock(return_value=SimpleNamespace(returncode=0, stdout='"SkyrimSE.exe","1234","Console","1","100"\n"skyrimse.exe","5678","Console","1","100"\n'))
        for os_name in ("nt", "posix"):
            for win_flag, exp_run in ((False, False), (True, True), (None, os_name == "nt")):
                with mock.patch.object(st.os, "name", os_name):
                    runner.reset_mock()
                    pids = st._tasklist_pids(("SkyrimSE.exe",), runner=runner, windows=win_flag)
                    self.assertEqual({1234, 5678} if exp_run else set(), pids)
                    self.assertEqual(int(exp_run), runner.call_count)
                    self.assertEqual(st.skyrim_pids(runner=runner, windows=win_flag), pids)
                    self.assertEqual([], st.skyrim_process_details([], runner=runner, windows=win_flag))
        with mock.patch.object(st, "skyrim_pids", return_value={0, 100, 200, 300}), mock.patch.object(st, "terminate_tree", return_value=SimpleNamespace(returncode=0)) as tk:
            stopped = st.stop_owned_skyrim({100}, windows=True)
            self.assertEqual([200, 300], stopped)
            self.assertEqual([200, 300], [c.args[0] for c in tk.call_args_list])
            self.assertEqual([], st.stop_owned_skyrim(set(), windows=False))
        for base in ({}, {"__COMPAT_LAYER": "RunAsInvoker"}, {"__COMPAT_LAYER": "highdpiaware"}):
            e1 = sh.game_launch_env(base)
            self.assertEqual(e1, sh.game_launch_env(e1))
        good_lease = {"run_id": "r", "attempt_id": "a", "user": "PC\\u", "session_id": 1, "pid": 100, "start_filetime": 9, "issued_at": 100.0, "expires_at": 200.0, "ttl_seconds": 100.0, "port": 1234, "key": "a" * 64}
        self.assertEqual(100, sh._validate_lease_state(good_lease, 150.0)["pid"])
        for mut, now in (({**good_lease, "pid": True}, 150.0), ({**good_lease, "ttl_seconds": float("nan")}, 150.0), (good_lease, 200.0), ({**good_lease, "extra": 1}, 150.0)):
            with self.assertRaises(sh.DesktopLeaseError):
                sh._validate_lease_state(mut, now)
    def test_prop_esp_parent_remap_ofst_cell_and_xxxx(self):
        cp_cell = {t.encode() for t in cp.LAYOUT["CELL"]}
        tr_cell = tr._PARENT_FORM_IDS[b"CELL"] | tr._PARENT_FORM_ID_ARRAYS[b"CELL"] | tr._PARENT_NON_FORM_IDS[b"CELL"]
        self.assertTrue(cp_cell <= tr_cell)
        for trial in range(12):
            root = self.base / f"esp_{trial}"
            root.mkdir()
            lo = ["Skyrim.esm", "AuxA.esm", "AuxB.esm", "Orig.esp", "Win.esp"]
            mhdt = self.rng.randbytes(70000) if trial == 0 else self.rng.randbytes(32)
            w_sub = tr._encode_sub(b"EDID", z(f"World{trial}")) + tr._encode_sub(b"FULL", z("World")) + tr._encode_sub(b"MHDT", mhdt) + tr._encode_sub(b"OFST", U32(trial) * 4) + tr._encode_sub(b"LTMP", U32(0x01000222)) + tr._encode_sub(b"RNAM", struct.pack("<hhI", -1, 2, 1) + struct.pack("<Ihh", 0x02000333, 3, 4))
            win_w = plugin_bytes([group("WRLD", raw_rec(b"WRLD", 0x01000800, w_sub))], masters=["Skyrim.esm", "Orig.esp", "AuxA.esm"])
            c_sub = tr._encode_sub(b"EDID", z(f"Cell{trial}")) + tr._encode_sub(b"FULL", z("Cell")) + tr._encode_sub(b"DATA", b"\x01\0") + tr._encode_sub(b"XGLB", U32(0x01000444)) + tr._encode_sub(b"LNAM", b"\x02\0\0\0") + tr._encode_sub(b"XWCN", U32(1)) + tr._encode_sub(b"XWCS", U32(2)) + tr._encode_sub(b"XWCU", b"\0" * 16)
            win_c = plugin_bytes([group("CELL", raw_rec(b"CELL", 0x01000900, c_sub))], masters=["Skyrim.esm", "Orig.esp"])
            (pw := root / "Win.esp").write_bytes(win_w if trial % 2 == 0 else win_c)
            kind = b"WRLD" if trial % 2 == 0 else b"CELL"
            ident = ("orig.esp", 0x800 if kind == b"WRLD" else 0x900)
            rewritten, extra = tr._remap_winning_parent(pw, kind, ident, ["Skyrim.esm", "Orig.esp"], [b"Skyrim.esm\0", b"Orig.esp\0"], lo, {})
            self.assertNotIn(b"OFST", [t for t, _ in tr.iter_subrecords(tr._record_body(rewritten, 0, len(rewritten), struct.unpack_from("<I", rewritten, 8)[0]))])
            tr._assert_winning_parent_integrity(pw, kind, ident, rewritten, ["Skyrim.esm", "Orig.esp"], extra, {})
    def test_prop_compare_versions_strict_weak_order(self):
        vers = ["0", "0.0", "1", "1.0", "1.0.0", "1.0.0.0", "1.0.0.1", "1.0.0.2", "1.0.1", "1.0a", "1.0.0a", "1.0b", "1.0-alpha", "1.0.0-alpha", "1.0-beta", "1.2.3", "1.10", "2", "2.0.0", "4.3.8a"]
        for _ in range(15):
            vers.append(".".join(str(self.rng.randint(0, 12)) for _ in range(self.rng.randint(1, 5))) + self.rng.choice(["", "a", "-rc1", ".0"]))
        for a in vers:
            self.assertEqual(0, bt.compare_versions(a, a))
            for b in vers:
                ab, ba = bt.compare_versions(a, b), bt.compare_versions(b, a)
                self.assertEqual(ab, -ba)
                for c in vers:
                    bc, ac = bt.compare_versions(b, c), bt.compare_versions(a, c)
                    if ab == 0: self.assertEqual(bc, ac)
                    if ab < 0 and bc < 0: self.assertLess(ac, 0)
    def test_prop_kleene_k3_algebra_exhaustive(self):
        vals, rank = (False, bt.UNKNOWN, True), {bt.UNKNOWN: 0, False: 1, True: 1}
        for a in vals:
            self.assertIs(bt._kleene_not(bt._kleene_not(a)), a)
            for b in vals:
                self.assertIs(bt._kleene_and(a, b), bt._kleene_and(b, a))
                self.assertIs(bt._kleene_or(a, b), bt._kleene_or(b, a))
                self.assertIs(bt._kleene_not(bt._kleene_and(a, b)), bt._kleene_or(bt._kleene_not(a), bt._kleene_not(b)))
                self.assertIs(bt._kleene_not(bt._kleene_or(a, b)), bt._kleene_and(bt._kleene_not(a), bt._kleene_not(b)))
                for a2 in (vals if a is bt.UNKNOWN else (a,)):
                    for b2 in (vals if b is bt.UNKNOWN else (b,)):
                        for op in (bt._kleene_and, bt._kleene_or):
                            if op(a, b) is not bt.UNKNOWN: self.assertIs(op(a2, b2), op(a, b))
                        self.assertGreaterEqual(rank[bt._kleene_not(a2)], rank[bt._kleene_not(a)])
                for c in vals:
                    self.assertIs(bt._kleene_and(bt._kleene_and(a, b), c), bt._kleene_and(a, bt._kleene_and(b, c)))
                    self.assertIs(bt._kleene_or(bt._kleene_or(a, b), c), bt._kleene_or(a, bt._kleene_or(b, c)))
    def test_prop_lod_placement_idempotence_and_gate_soundness(self):
        pool = ["Skyrim.esm", "Update.esm", "ModA.esm", "DynDOLOD.esm", "A.esp", "B.esp", "DynDOLOD.esp", "Occlusion.esp", "ModOps - CHT Fill.esp", "ModOps - Conflict Patch.esp", "Synth.esp"]
        is_m = lambda n: n.lower().endswith(".esm")
        masters_of = lambda n: {"b.esp": ["Occlusion.esp"]}.get(n.casefold(), [])
        ce = ["Skyrim.esm", "DynDOLOD.esm", "ModOps - CHT Fill.esp", "DynDOLOD.esp", "A.esp"]
        self.assertTrue(lod.placement_problems(ce, is_m))
        for _ in range(300):
            ns = self.rng.sample(pool, self.rng.randint(2, len(pool)))
            m_fn = masters_of if self.rng.random() < 0.5 else None
            p1 = lod.place_lod_plugins(ns, is_m, tail=("synth.esp",), masters_of=m_fn)
            self.assertEqual(sorted(ns), sorted(p1))
            self.assertEqual(p1, lod.place_lod_plugins(p1, is_m, tail=("synth.esp",), masters_of=m_fn))
            probs = lod.placement_problems(ns, is_m, tail=("synth.esp",), masters_of=m_fn)
            self.assertEqual(probs == [], p1 == ns)
            self.assertEqual([], lod.placement_problems(p1, is_m, tail=("synth.esp",), masters_of=m_fn))
    def test_prop_topological_and_priority_invariants(self):
        for _ in range(200):
            nodes = [f"m{i}" for i in range(self.rng.randint(2, 16))]
            perm = list(nodes)
            self.rng.shuffle(perm)
            idx = {x: i for i, x in enumerate(perm)}
            preds = {x: [y for y in nodes if idx[y] < idx[x] and self.rng.random() < 0.3] for x in nodes}
            out = sort.topological(nodes, preds)
            self.assertEqual(sorted(nodes), sorted(out))
            self.assertEqual(out, sort.topological(out, preds))
            pos = {x: i for i, x in enumerate(out)}
            for u, ps in preds.items():
                for p in ps: self.assertLess(pos[p], pos[u])
            preds[perm[0]].append(perm[-1])
            preds[perm[-1]].append(perm[0])
            with self.assertRaises(ValueError):
                sort.topological(nodes, preds)
        mods = ["ModOps - CHT Fill", "DynDOLOD Output - E115", "PGPatcher Output", "BodySlide Output", "Pandora Output", "SkyUI", sort.REPAIR_MOD]
        for _ in range(100):
            ns = self.rng.sample(mods, self.rng.randint(1, len(mods)))
            p1, r1 = sort.pgpatcher_priority(ns), sort.repair_lowest_priority(ns)
            self.assertEqual((sorted(ns), p1), (sorted(p1), sort.pgpatcher_priority(p1)))
            self.assertEqual((sorted(ns), r1), (sorted(r1), sort.repair_lowest_priority(r1)))
            if sort.REPAIR_MOD in r1: self.assertEqual(sort.REPAIR_MOD, r1[-1])
    def test_prop_model_isolation_denial_proof_and_url_guard(self):
        unsafe = self.base / "unsafe-ctx"
        (unsafe / "Local").mkdir(parents=True)
        (unsafe / "AGENTS.md").write_text("private instructions", encoding="utf-8")
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(unsafe / "Local")}):
            with self.assertRaises(models.ModelGuardError) as exc: models._safe_prompt_root()
            self.assertEqual("CONTEXT_FILES_IN_TEMP_ANCESTRY", exc.exception.reason)
            tbl = {"backends": [{"name": "agy", "status": "AVAILABLE", "reason": "FAKE", "models": ["gemini-4-carbon-high"]}], "jobs": {"translate": [{"backend": "agy", "model": "gemini-4-carbon-high"}]}}
            with mock.patch.object(models, "_agy_verified", return_value=True), mock.patch.object(models, "_direct_executable", return_value="agy.exe"):
                res = models.run("translate", "tiny", backend="agy", model="gemini-4-carbon-high", listing=tbl, settings=self.base / "absent.json", runner=lambda *a, **kw: {"status": "OK", "stdout": b'{"status":"SUCCESS","response":"{\\"ok\\":true}"}', "stderr": b"", "code": 0, "reason": ""})
            self.assertTrue(res["ok"])
        for tname in ("write_file", "Write_File", "run_command", "browser_open"):
            ev_mix = json.dumps({"events": [{"type": "permission_denied", "tool": "write_file"}, {"type": "tool_call", "id": "x1", "tool": tname}, {"type": "tool_result", "tool_call_id": "x1", "status": "ok"}]}).encode()
            self.assertEqual((False, "UNSAFE_TOOL_EXECUTED"), models._agy_denial_proof(ev_mix))
            st_mix = (json.dumps({"event": "step_update", "step_update": {"step_type": "tool", "tool_name": tname, "state": "DONE"}}) + "\n" + json.dumps({"event": "result", "result": {"denied_actions": ["command"]}})).encode()
            self.assertEqual((False, "UNSAFE_TOOL_EXECUTED"), models._agy_denial_proof(st_mix))
        for bad, rem in (("http://example.com/v1", True), ("https://10.0.0.1/v1", True), ("https://169.254.169.254/v1", True), ("https://[fc00::1]/v1", True), ("https://user:pass@api.example.com/v1", True), ("https://api.example.com/v1?x=1", True), ("https://api.example.com/v1/../x", True), ("http://127.0.0.1/v1", False), ("http://127.0.0.2:8080/v1", False)):
            with self.assertRaises(ValueError): models.provider_url(bad, allow_remote=rem)
        with self.assertRaises(models.ModelGuardError) as paid: models._provider_auth("https://api.example.com/v1", False, "")
        self.assertEqual("PAID_API_BLOCKED", paid.exception.status)
        scrubbed = models.scrub_text(r"path C:\Users\alice\Docs\secret.txt; save AutoSave_1.ess")
        self.assertTrue("<user>" in scrubbed and "<save>" in scrubbed and not any(s in scrubbed for s in ("alice", "secret.txt", "AutoSave_1")))
    def test_prop_backup_chronological_order_same_second(self):
        for trial in range(25):
            bdir = self.base / f"bak_prop_{trial}"
            bdir.mkdir()
            ctx = SimpleNamespace(backup=bdir, profile_dir=self.ctx.profile_dir, mo2=self.mo2)
            for prefix, keep in (("snapshot", lean.KEEP_SNAPSHOTS), ("saves", lean.KEEP_SAVES)):
                items = []
                for idx in range(keep + 3):
                    name = f"{prefix}-20261203T1500{idx // 4:02d}Z-{self.rng.randbytes(3).hex()}"
                    d = bdir / name
                    if d.exists(): continue
                    d.mkdir()
                    (d / "manifest.json").write_text("{}", encoding="utf-8")
                    t = 1700000000.0 + idx * 10.0
                    os.utime(d, (t, t))
                    os.utime(d / "manifest.json", (t, t))
                    items.append((lean._backup_key(d), d))
                victims, _ = lean.backup_victims(ctx)
                vnames = {v.name for v in victims if v.name.startswith(prefix)}
                kept_items = [k for k, d in items if d.name not in vnames]
                del_items = [k for k, d in items if d.name in vnames]
                self.assertTrue(not del_items or max(del_items) < min(kept_items))
    def test_prop_bodyslide_cold_guard_and_case_preservation(self):
        out_mod = self.mo2 / "mods" / "BodySlide Output"
        self.assertFalse(bp._merge_current(out_mod, {"schema": "modops.bodyslide-additions.v1", "input_fingerprint": "fp", "files": {}}, "fp"))
        (self.ctx.profile_dir / "modlist.txt").write_text("+BodySlide\n+Src\n+BodySlide Output\n", encoding="utf-8")
        tool = self.mo2 / "mods" / "BodySlide" / "CalienteTools" / "BodySlide"
        tool.mkdir(parents=True)
        (tool / "BodySlide.exe").write_bytes(b"exe")
        (tool / "Config.xml").write_text("<Config/>", encoding="utf-8")
        src = self.mo2 / "mods" / "Src" / "CalienteTools" / "BodySlide"
        (src / "SliderPresets").mkdir(parents=True)
        (src / "SliderGroups").mkdir(parents=True)
        (src / "SliderPresets" / "p.xml").write_text("<SliderPresets><Preset name=\"P1\"/></SliderPresets>", encoding="utf-8")
        (src / "SliderGroups" / "g.xml").write_text("<SliderGroups><Group name=\"G1\"/></SliderGroups>", encoding="utf-8")
        (out_mod / "meshes").mkdir(parents=True)
        old_nif = out_mod / "meshes" / "body.nif"
        old_nif.write_bytes(b"old-nif")
        (out_mod / bp.BODY_ADDITIONS).write_text(json.dumps({"schema": "modops.bodyslide-additions.v1", "input_fingerprint": "old", "files": {"meshes/body.nif": sh.hash_file(old_nif)}, "source_fingerprints": {"Src": "old"}}), encoding="utf-8")
        cfg = {"enabled": True, "merge_missing": True, "tool_mod": "BodySlide", "source_mods": ["Src"], "preset": "P1", "groups": ["G1"], "output_mod": "BodySlide Output", "tool_sha256": sh.hash_file(tool / "BodySlide.exe")}
        def fake_runner(argv, **_kw):
            td = Path(argv[argv.index("--targetdir") + 1])
            (td / "Meshes").mkdir(parents=True, exist_ok=True)
            (td / "Meshes" / "Body.nif").write_bytes(b"new-nif")
            return SimpleNamespace(returncode=0, stdout="ok")
        with mock.patch.object(modops, "skyrim_running", return_value=False), mock.patch.object(wq, "mo2_running", return_value=True) as mo2:  # never read the live host
            blocked = bp.run_bodyslide(self.ctx, cfg, execute=True, runner=mock.Mock(side_effect=AssertionError("ran while MO2 was open")))
            self.assertEqual(("UNVERIFIED", True, b"old-nif"), (blocked["status"], "close MO2 and Skyrim" in blocked["reason"], old_nif.read_bytes()), blocked)
            mo2.return_value = False
            res = bp.run_bodyslide(self.ctx, cfg, execute=True, runner=fake_runner)
        self.assertEqual("GENERATED", res["status"], res)
        self.assertEqual((1, 0), (res["rebuilt_count"], res["removed_count"]))
        self.assertEqual(b"new-nif", (out_mod / "Meshes" / "Body.nif").read_bytes())
    def test_prop_book_split_roundtrip_and_atom_injection(self):
        atoms = ["<Alias=Player>", "[pagebreak]", "[SURV=Cold water.]", "[emphasis mine]", "%s", "$GOLD", "{0}", "\r\n\r\n", "\n\n"]
        words = ["Skyrim", "Whiterun", "dragon", "chronicle", "winter", "mountain", "valley", "scroll"]
        for _ in range(30):
            chunks = []
            while len("".join(chunks)) < mt.MAX_SOURCE_CHARS + 500:
                chunks.append(self.rng.choice(atoms) if self.rng.random() < 0.18 else self.rng.choice(words))
            book = " ".join(chunks)
            sp = mt._split_long_book(book)
            self.assertTrue(all(0 < len(s) <= mt.MAX_SOURCE_CHARS for s in sp["segments"]))
            self.assertEqual(book, mt._join_long_book(sp, sp["segments"]))
        self.assertFalse(mt._book_import_atoms_match("Read [emphasis mine] now.", "閱讀 [pagebreak] 現在。"))
        self.assertFalse(mt._book_import_atoms_match("Keep [SURV=A] now.", "保留 [SURV=B] 現在。"))
    def test_prop_bootstrap_onedrive_and_pagefile(self):
        for p, want in ((r"C:\Users\u\OneDrive\Docs", True), (r"C:\Users\u\OneDrive - Org\Docs", True), (r"C:/Users/u/onedrive/Docs", True), (r"C:\Users\u\OneDriveBackup\Docs", False), (r"C:\Users\u\MyOneDrive\Docs", False)):
            self.assertEqual(want, boot.is_onedrive_path(p))
        for _ in range(50):
            managed = self.rng.random() < 0.25
            entries = (["?:\\pagefile.sys"] if managed else [f"{chr(67 + i)}:\\pagefile.sys 1024 {v}" for i, v in enumerate(self.rng.randint(1024, 15000) for _ in range(self.rng.randint(1, 3)))])
            total = sum(int(e.split()[2]) for e in entries) if not managed else 0
            st_p, _ = boot.pagefile_status(entries)
            self.assertEqual("OK" if managed or total >= boot.PAGEFILE_MIN_MB else "WARN", st_p)
    def test_prop_grass_ini_semantic_invariance_and_modlist_filter(self):
        p1, p2, p3, mp = self.base / "g1.ini", self.base / "g2.ini", self.base / "g3.ini", self.base / "modlist.txt"
        for i in range(15):
            sz, grid = 40 + i, 5 + (i % 3)
            fade1, fade2 = self.rng.randint(3000, 12000), self.rng.randint(3000, 12000)
            p1.write_text(f"[Grass]\r\niMinGrassSize={sz}\r\nfGrassStartFadeDistance={fade1}\r\n; comment\r\n[General]\r\nuGridsToLoad={grid}\r\n", encoding="utf-8")
            p2.write_text(f"[General]\nuGridsToLoad = {grid}\n[Grass]\n# note\nfGrassStartFadeDistance = {fade2}\niMinGrassSize = {sz}\n", encoding="utf-8")
            p3.write_text(f"[Grass]\niMinGrassSize={sz + 1}\n[General]\nuGridsToLoad={grid}\n", encoding="utf-8")
            self.assertEqual(st._grass_text_sha256(p1, ini=True), st._grass_text_sha256(p2, ini=True))
            self.assertNotEqual(st._grass_text_sha256(p1, ini=True), st._grass_text_sha256(p3, ini=True))
        mp.write_bytes(b"\xef\xbb\xbf+Alpha\r\n-Disabled\r\n+Grass Cache\r\n+Beta\n")
        self.assertEqual([b"+Alpha", b"+Beta"], st._grass_modlist_rows(mp))
    def test_prop_done_fastpath_vision_monotonicity(self):
        for bad in (None, True, False, float("nan"), float("inf"), float("-inf"), "bad"):
            self.assertIsNone(done_mod._epoch(bad))
        shot = self.base / "shot.png"
        shot.write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 120)
        absent = lambda n: {"name": n, "status": "UNAVAILABLE", "reason": "NOT_INSTALLED", "models": []}
        bare = {"backends": [absent("claude-cli"), absent("agy")], "jobs": {"vision": ["claude-cli", {"backend": "agy", "model": "m"}, "none"]}}
        verdict = {"status": "UNVERIFIED", "reason": "VISION_NO_VERIFIED_BACKEND: none", "answer": None, "attempts": [{"status": "UNAVAILABLE"}]}
        checks = [{"name": n, "status": "UNVERIFIED", "verdict": verdict, "screenshot": str(shot)} for n in sorted(uiqa.MENU_PHASE_REQUIRED)] + [{"name": n + "_closed", "status": "PASS"} for n in sorted(uiqa.MENU_PHASE_REQUIRED)]
        checks += [{"name": n, "status": "UNVERIFIED", "reason": "MCM_NAVIGATION_UNVERIFIED"} for n in sorted(uiqa.MCM_PHASE_REQUIRED)] + [{"name": "mcm_closed", "status": "PASS"}]
        res = {k: {"status": "PASS"} for k in ("actions", "extra_actions", "combat_qa", "perf", "face_discoloration_fix", "save_check")}
        res.update(main_menu_qa={**verdict, "screenshot": str(shot)}, camera_qa={uiqa.CAMERA_GATING_GROUP: {**verdict, "screenshot": str(shot)}}, ui_qa={"phase": "all", "reason": "UI_SCREEN_OR_NATIVE_UNVERIFIED", "checks": checks, "navigation": [{"step": 0, "verdict": verdict}]})
        self.assertEqual("DETERMINISTIC_NO_BACKEND", wq.deterministic_vision_fallback(res, bare))
        self.assertIsNone(wq.deterministic_vision_fallback(res, bare, smoke=True))
        self.assertIsNone(wq.deterministic_vision_fallback({**res, "perf": {"status": "FAIL"}}, bare))
        self.assertIsNone(wq.deterministic_vision_fallback(res, {"backends": [{"name": "agy", "status": "AVAILABLE", "reason": "OK"}], "jobs": {"vision": ["agy", "none"]}}))
        with mock.patch.object(done_mod, "_critical_checks" if hasattr(done_mod, "_critical_checks") else "_check_verify", side_effect=lambda *a: {"id": "verify", "criterion": "c", "status": done_mod.DONE, "evidence": "e", "reason": "ok"}):
            rep = done_mod.done_report(self.ctx, go_report={"mode": "VERIFY", "result": "VERIFY_FAIL"}, write=False)
            self.assertEqual(done_mod.NOT_DONE, rep["status"])
        self.assertTrue(fp.final_blockers(self.ctx, 1, {"rows": [{"id": "loot", "status": "DONE"}, {"id": "lod", "status": "DONE"}]}))
    def test_prop_uia_ps1_static_invariants(self):
        ps1 = ROOT / "tools" / "uia" / "Drive-Window.ps1"
        raw = ps1.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf") and b"\r\n" not in raw)
        txt = raw.decode("utf-8-sig")
        self.assertFalse(any(bad in txt.lower() for bad in ("invoke-expression", "$matches")))
        for sym in ("Find-StepScope", "Find-BlockingDialog", "Send-ButtonClick", "Invoke-ClickWithRetry", "0x00F5"):
            self.assertIn(sym, txt)
    def test_prop_lod_fingerprint_ignores_post_lod_tail(self):
        import modops_autogen as ag
        def build(tag, ff=b"FF01", ff_on=True, base=b"BASE", cht=b"CHT1"):
            mo2 = self.base / "lodfp" / tag
            prof = mo2 / "profiles" / "P"
            prof.mkdir(parents=True)
            rows = (("Base", "Base.esp", base), ("DynDOLOD Output", "DynDOLOD.esp", b"LOD1"), ("ModOps - CHT Fill - Base", "ModOps - CHT Fill - Base.esp", cht), ("ModOps - Face Forward", "ModOps - Face Forward.esp", ff))
            for mod, name, data in rows:
                (mo2 / "mods" / mod).mkdir(parents=True)
                (mo2 / "mods" / mod / name).write_bytes(data)
            (prof / "modlist.txt").write_text("".join("+" + r[0] + "\n" for r in reversed(rows)), encoding="utf-8")
            act = ["*Base.esp", "*DynDOLOD.esp", "*ModOps - CHT Fill - Base.esp", ("*" if ff_on else "") + "ModOps - Face Forward.esp"]
            (prof / "plugins.txt").write_text("\n".join(act) + "\n", encoding="utf-8")
            return ag.lod_fingerprint(SimpleNamespace(mo2=mo2, profile_dir=prof), cache={})
        base = build("b0")
        for i in range(10):
            ff, on, cht = self.rng.randbytes(self.rng.randint(1, 48)), self.rng.random() < 0.5, self.rng.randbytes(8)
            self.assertEqual(base, build(f"t{i}", ff=ff, ff_on=on, cht=cht), i)
        self.assertNotEqual(base, build("control", base=b"BAS2"))
    def test_prop_lod_lock_preserves_rows_and_syncs_loadorder(self):
        is_m = lambda n: n.lower().endswith(".esm")
        write = lambda path, text: path.write_text(text, encoding="utf-8")
        pool = ["X.esm", "Y.esm", "A.esp", "B.esp", "C.esp", "DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp", "ModOps - Conflict Patch.esp", "ModOps - CHT Fill.esp", "ModOps - Face Forward.esp"]
        for trial in range(150):
            prof = self.base / "lock" / str(trial)
            prof.mkdir(parents=True)
            ns = self.rng.sample(pool, self.rng.randint(3, len(pool)))
            act = {n.casefold(): self.rng.random() < 0.8 for n in ns}
            rows = [("*" if act[n.casefold()] else "") + n for n in ns]
            if trial % 5 == 0:
                rows.append(self.rng.choice(rows).lstrip("*"))
            lo_pool = [n for idx, n in enumerate(ns) if trial % 7 != 0 or idx % 2 == 0]
            lo = ["Skyrim.esm", "Update.esm", "ccBGSSSE001-Fish.esm", *lo_pool] + (["Hidden.esm"] if trial % 3 == 0 else [])
            (prof / "plugins.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
            (prof / "loadorder.txt").write_text("\n".join(lo) + "\n", encoding="utf-8")
            lod.lock_lod_order(prof, is_m, write)
            out = [r.strip() for r in (prof / "plugins.txt").read_text(encoding="utf-8").splitlines() if r.strip()]
            names = [r.lstrip("*") for r in out]
            self.assertEqual(len(names), len({n.casefold() for n in names}), trial)
            self.assertEqual(act, {r.lstrip("*").casefold(): r.startswith("*") for r in out}, trial)
            keys = {n.casefold() for n in names}
            lo_out = [r.strip() for r in (prof / "loadorder.txt").read_text(encoding="utf-8").splitlines() if r.strip()]
            self.assertEqual([n.casefold() for n in names], [n.casefold() for n in lo_out if n.casefold() in keys], trial)
            unlisted = [r.casefold() for r in lo if r.casefold() not in keys]
            self.assertEqual(unlisted, [r.casefold() for r in lo_out if r.casefold() not in keys], trial)
            if "A.esp" in keys and "ccBGSSSE001-Fish.esm" not in keys:
                self.assertLess(lo_out.index("ccBGSSSE001-Fish.esm"), lo_out.index("A.esp"), trial)
            self.assertEqual([], lod.lock_lod_order(prof, is_m, write), trial)
    def test_prop_display_awake_nesting_and_desktop_tristate(self):
        state = {"cur": 0x80000000}
        def set_state(flags):
            prev = state["cur"]
            if flags & 0x80000000:
                state["cur"] = flags
            return prev
        k32 = SimpleNamespace(SetThreadExecutionState=set_state, GetCurrentThreadId=lambda: 7)
        def nest(level):
            with st.display_awake(kernel32=k32):
                if level > 1:
                    nest(level - 1)
                self.assertEqual(0x80000003, state["cur"], level)
        for depth in range(1, 5):
            nest(depth)
            self.assertEqual(0x80000000, state["cur"], depth)
        calls_os = []
        oneshot_rec = SimpleNamespace(SetThreadExecutionState=lambda flags: (calls_os.append(flags), 1)[1], GetCurrentThreadId=lambda: 7)
        with st.display_awake(kernel32=oneshot_rec):
            pass
        self.assertEqual([0x80000003, 0x80000001], calls_os)
        names = {101: "Default"}
        def query(handle, index, buf, size, needed):
            if handle in names:
                buf.value = names[handle]
                return True
            return False
        locked = SimpleNamespace(GetThreadDesktop=lambda tid: 101, OpenInputDesktop=lambda flags, inherit, access: 0, GetUserObjectInformationW=query, CloseDesktop=lambda h: True)
        res = st.desktop_isolation_status(user32=locked, kernel32=k32)
        self.assertEqual(("Default", None, None), (res["thread_desktop"], res["input_desktop"], res["isolated"]))
    def test_prop_conflict_patch_lod_input_ignores_modops_tail(self):
        root = self.base / "cpfp"
        root.mkdir()
        paths = {n: root / n for n in ("Base.esp", "DynDOLOD.esp", "ModOps - Face Forward.esp", "ModOps - CHT Fill.esp")}
        for p in paths.values():
            p.write_bytes(b"1111")
        order, vis = list(paths), {n.casefold(): {"path": str(p)} for n, p in paths.items()}
        before = cp.lod_input_fingerprint(order, vis, cache={})
        for _ in range(8):
            paths["ModOps - Face Forward.esp"].write_bytes(self.rng.randbytes(16))
            paths["ModOps - CHT Fill.esp"].write_bytes(self.rng.randbytes(16))
            self.assertEqual(before, cp.lod_input_fingerprint(order, vis, cache={}))
        paths["Base.esp"].write_bytes(b"2222")
        self.assertNotEqual(before, cp.lod_input_fingerprint(order, vis, cache={}))
    def test_prop_lod_profile_capture_and_partial_disable_sync_loadorder(self):
        import modops_autogen as ag
        prof, mo2 = self.base / "i5" / "prof", self.base / "i5" / "mo2"
        prof.mkdir(parents=True)
        (mo2 / "mods" / "DynDOLOD Output").mkdir(parents=True)
        (mo2 / "mods" / "DynDOLOD Output" / "DynDOLOD.esp").write_bytes(b"LOD")
        ml, pl, lo = b"+Base\n+DynDOLOD Output\n", b"*Base.esp\n*DynDOLOD.esp\n", b"Base.esp\nDynDOLOD.esp\n"
        for name, data in (("modlist.txt", ml), ("plugins.txt", pl), ("loadorder.txt", lo)):
            (prof / name).write_bytes(data)
        with ag.LodOutputsHidden(prof, ["DynDOLOD Output"]):
            (prof / "loadorder.txt").write_bytes(b"MUTATED\n")
        self.assertEqual((ml, pl, lo), tuple((prof / n).read_bytes() for n in ("modlist.txt", "plugins.txt", "loadorder.txt")))
        with self.assertRaises(RuntimeError), ag.LodOutputsHidden(prof, ["DynDOLOD Output"]):
            (prof / "loadorder.txt").write_bytes(b"MUTATED\n")
            raise RuntimeError("boom")
        self.assertEqual(lo, (prof / "loadorder.txt").read_bytes())
        ctx = SimpleNamespace(mo2=mo2, profile_dir=prof)
        disabled = ag.disable_partial_lod_chain(ctx)
        self.assertEqual(["DynDOLOD Output"], disabled)
        self.assertEqual(["*Base.esp"], (prof / "plugins.txt").read_text(encoding="utf-8").splitlines())
        self.assertEqual(["Base.esp"], (prof / "loadorder.txt").read_text(encoding="utf-8").splitlines())
