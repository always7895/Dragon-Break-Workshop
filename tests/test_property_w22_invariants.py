"""Property-based tests for W22 bug fixes, overwrite-first sorting, and formal invariants."""
import os, random, struct, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import fixture  # noqa: F401
import modops_autodebug as ad, modops_fastpath as fp, modops_loggates as lg, modops_mcm as mcm
import modops_rules as rules, modops_sort as ms, modops_sources as sources, modops_stability as st


def _put(path, data=b""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
    return path


class PropertyW22Invariants(unittest.TestCase):
    def test_prop_group_mods_preserves_overwrite_order_under_random_themes(self):
        rng = random.Random(20261225)
        with tempfile.TemporaryDirectory() as td:
            mods_dir = Path(td) / "mods"
            for trial in range(25):
                sub = mods_dir / f"t{trial}"
                names = [f"Mod_{i}" for i in range(8)] + [
                    "Tomato's Solitude PBR",
                    "Static Mesh Improvement Mod - SMIM PBR 2.1",
                    "Vanilla PBR AIO 1.33.1",
                    ms.SOURCES,
                    ms.REPAIR_MOD,
                ]
                for n in names:
                    (sub / n).mkdir(parents=True, exist_ok=True)
                shared = {}
                for i in range(8):
                    for k in range(rng.randint(1, 3)):
                        rel = f"meshes/f{rng.randint(0, 4)}.nif"
                        _put(sub / names[i] / rel, f"{trial}-{i}-{k}")
                        shared.setdefault(rel, []).append(names[i])
                # high_first respects PBR baseline below specialized PBR and SOURCES/REPAIR_MOD at bottom
                mid = names[:8]
                rng.shuffle(mid)
                hi = ["Tomato's Solitude PBR", *mid, "Static Mesh Improvement Mod - SMIM PBR 2.1", "Vanilla PBR AIO 1.33.1", ms.SOURCES, ms.REPAIR_MOD]
                places = {n: (rng.randint(1, 10), "") for n in hi}
                # Include case-mismatched rules (CE-1)
                c_rules = [(mid[0].lower(), mid[1].upper())] if len(mid) >= 2 else []
                grouped = [m for _, grp in ms.group_mods(sub, hi, set(), places, c_rules) for m in grp]
                pos = {m: idx for idx, m in enumerate(grouped)}  # lowest priority first
                # Every shared file must keep the exact same highest-priority winner as hi
                for rel, providers in shared.items():
                    expected_winner = min(providers, key=hi.index)
                    actual_winner = max(providers, key=pos.__getitem__)
                    self.assertEqual(expected_winner, actual_winner, (trial, rel))
                # Case-insensitive rule order must be preserved
                if c_rules:
                    a, b = mid[0], mid[1]
                    self.assertEqual(hi.index(a) < hi.index(b), pos[a] > pos[b], trial)
                # Specialized PBR always above baseline PBR
                self.assertGreater(pos["Tomato's Solitude PBR"], pos["Static Mesh Improvement Mod - SMIM PBR 2.1"])
                self.assertGreater(pos["Tomato's Solitude PBR"], pos["Vanilla PBR AIO 1.33.1"])
                # Bottom-pinned mods stay below every regular mod
                for regular in mid:
                    self.assertLess(pos[ms.SOURCES], pos[regular])
                    self.assertLess(pos[ms.REPAIR_MOD], pos[regular])

    def test_prop_install_digests_invariant_to_input_dict_permutation(self):
        rng = random.Random(42)
        base_items = [(f"mods/M{i}/meshes/a{j}.nif", f"{i * 100 + j}:1000") for i in range(6) for j in range(5)]
        with tempfile.TemporaryDirectory() as td:
            prof = Path(td) / "prof"
            _put(prof / "modlist.txt", "+M0\n+M1\n")
            ctx = SimpleNamespace(profile_dir=prof)
            ref = None
            for _ in range(20):
                shuffled = list(base_items)
                rng.shuffle(shuffled)
                with mock.patch.object(rules, "inputs", return_value=dict(shuffled)):
                    got = fp.install_digests(ctx)
                if ref is None:
                    ref = got
                else:
                    self.assertEqual(ref, got)

    def test_prop_trp_dlssg_and_preset_id_and_minidump_and_graphql_bound(self):
        rng = random.Random(99)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ctx = SimpleNamespace(ini=root / "ini")
            for n in range(0, 10):
                _put(ctx.ini / "SKSE/TheosRenderPipeline.log", f"TheosRenderPipeline v0-8-1-0\nruntime DLSS-G state status=0 actuallyPresented={n} maxGenerated=5\n")
                self.assertEqual(n >= 2, lg.frame_generation_enabled(ctx, 0), n)
            for good in ("trade & barter", "Precision", "MCM_Helper 1.6-3", "A & B - C.1"):
                self.assertIsNotNone(mcm.PRESET_ID.fullmatch(good), good)
            for bad in ("../evil", "a/b", "a\\b", "x;y", "x:y"):
                self.assertIsNone(mcm.PRESET_ID.fullmatch(bad), bad)
            for sz in (0, 1, 4, 15, 31):
                p = _put(root / f"d{sz}.dmp", bytes(rng.getrandbits(8) for _ in range(sz)))
                with self.assertRaises(ad.DumpError):
                    ad.read_minidump(p)
            # GraphQL batch complexity guard: _batch_mod_contents must batch at <= 20 pairs per call
            calls = []
            pairs = [(i, 1000 + i) for i in range(45)]
            sources._batch_mod_contents(pairs, query_fn=lambda q, _: (calls.append(q), {})[1], contents_fn=None, calls=[0], cap=10, sample=40)
            self.assertGreaterEqual(len(calls), 3)
            for q in calls:
                self.assertLessEqual(q.count(":modFileContents("), 40)  # <= 20 pairs * 2 aliases = 40 -> complexity <= 6000 <= 10000

    def test_prop_named_bsa_order_tracked(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ctx = SimpleNamespace(mo2=root / "mo2", game=root / "game", profile_dir=root / "mo2/profiles/P", catalogue=root / "c.json", dry=True)
            for d in (ctx.game / "Data", ctx.profile_dir, ctx.mo2 / "overwrite"):
                d.mkdir(parents=True)
            _put(ctx.catalogue, "{}")
            tes4 = b"TES4" + struct.pack("<IIIIHH", 16, 0, 0, 0, 44, 0) + b"HEDR" + struct.pack("<HfII", 12, 1.71, 0, 0x800)
            _put(ctx.mo2 / "mods/A/A.esp", tes4)
            _put(ctx.mo2 / "mods/A/A - Meshes.bsa", b"not-a-bsa")
            _put(ctx.mo2 / "mods/B/B.esp", tes4)
            _put(ctx.mo2 / "mods/B/B - Meshes.bsa", b"not-a-bsa")
            _put(ctx.profile_dir / "modlist.txt", "+A\n+B\n")
            _put(ctx.profile_dir / "plugins.txt", "*A.esp\n*B.esp\n")
            r1 = rules.inputs(ctx, "pgpatcher")
            # Reversing plugin order must change ~archive order for A - Meshes.bsa / B - Meshes.bsa (CE-6)
            _put(ctx.profile_dir / "plugins.txt", "*B.esp\n*A.esp\n")
            r2 = rules.inputs(ctx, "pgpatcher")
            self.assertNotEqual(r1["~archive order"], r2["~archive order"])

    def test_prop_ssedisplaytweaks_utf8_and_utf16_bom_stripped(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ctx = SimpleNamespace(mo2=root / "mo2", game=root / "game", profile_dir=root / "mo2/profiles/P", profile="P", ini=root / "ini", catalogue=root / "c.json", backup=root / "bak", lang="zh")
            for d in (ctx.game / "Data", ctx.profile_dir, ctx.mo2 / "overwrite", ctx.ini):
                d.mkdir(parents=True)
            _put(ctx.profile_dir / "modlist.txt", "+Base\n+Custom\n")
            _put(ctx.profile_dir / "plugins.txt", "")
            _put(ctx.mo2 / "mods/Base/SKSE/Plugins/EngineFixes.toml", "[Patches]\nbFormCaching = true\n")
            base_ini = _put(ctx.mo2 / "mods/Base/SKSE/Plugins/SSEDisplayTweaks.ini", b"\xef\xbb\xbf[Main]\nLogLevel = info\n[Render]\nFullscreen = true\n")
            custom_ini = _put(ctx.mo2 / "mods/Custom/SKSE/Plugins/SSEDisplayTweaks_Custom.ini", "[Render]\nFramerateLimit = 60\n".encode("utf-16"))
            hw = {"width": 3840, "height": 2160, "refresh_hz": 240, "vrr": True, "gpu": "NVIDIA GeForce RTX 5090"}
            st.tune(ctx, hardware=hw)
            for p in (base_ini, custom_ini):
                raw = p.read_bytes()
                self.assertFalse(raw.startswith((b"\xef\xbb\xbf", b"\xff\xfe", b"\xfe\xff")), p.name)
                self.assertIn("[Render]", raw.decode("utf-8"))

    def test_prop_lean_auto_prune_preserves_vfs_and_protects_generators(self):
        import json, modops_lean as lean
        rng = random.Random(20261225)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ctx = SimpleNamespace(mo2=root / "mo2", game=root / "game", profile_dir=root / "mo2/profiles/P", backup=root / "bak", downloads=root / "dl", tools=root / "tools", catalogue=root / "cat.json", dry=False, local_settings={})
            for d in (ctx.game / "Data", ctx.profile_dir, ctx.mo2 / "mods", ctx.mo2 / "overwrite", ctx.backup, ctx.downloads, ctx.tools):
                d.mkdir(parents=True)
            # 1. OS backups: 3 empty + 3 non-empty -> keeps only newest 2 non-empty
            for i in range(3): _put(ctx.profile_dir / f"os-optimize-backup-2026010{i}-000000.json", '{"schema":"modops.os-optimize-backup.v1","steps":[]}')
            for i in range(3, 6): _put(ctx.profile_dir / f"os-optimize-backup-2026010{i}-000000.json", '{"schema":"modops.os-optimize-backup.v1","steps":[{"name":"s"}]}')
            # 2. Retired owned vs unowned disabled mod
            _put(ctx.mo2 / "mods/RetiredOwned/.modops-install.json", '{"ok":true}')
            _put(ctx.mo2 / "mods/RetiredOwned/textures/x.dds", b"dead")
            _put(ctx.mo2 / "mods/UserUnowned/textures/u.dds", b"keep")
            # 3. Generator output shadows SourceForGen (MUST NOT prune SourceForGen!)
            _put(ctx.mo2 / "mods/PGPatcher Output/.modops-generate.json", '{"ok":true}')
            _put(ctx.mo2 / "mods/PGPatcher Output/meshes/gen.nif", b"patched")
            _put(ctx.mo2 / "mods/SourceForGen/.modops-install.json", '{"ok":true}')
            _put(ctx.mo2 / "mods/SourceForGen/meshes/gen.nif", b"orig")
            # 4. Real source mod Winner shadows ShadowedAsset (100% pure asset -> MUST prune) & ShadowedWithEsp (has esp -> MUST keep)
            pool = [f"textures/t{i}.dds" for i in range(6)]
            _put(ctx.mo2 / "mods/Winner/.modops-install.json", '{"ok":true}')
            for rel in pool: _put(ctx.mo2 / "mods/Winner" / rel, f"win-{rel}".encode())
            _put(ctx.mo2 / "mods/ShadowedAsset/.modops-install.json", '{"ok":true}')
            for rel in rng.sample(pool, 4): _put(ctx.mo2 / "mods/ShadowedAsset" / rel, b"loser")
            _put(ctx.mo2 / "mods/ShadowedWithEsp/.modops-install.json", '{"ok":true}')
            _put(ctx.mo2 / "mods/ShadowedWithEsp" / pool[0], b"loser")
            _put(ctx.mo2 / "mods/ShadowedWithEsp/keep.esp", b"TES4")
            entries = [
                {"name": "PGPatcher Output", "kind": "generated", "enabled": True},
                {"name": "Winner", "kind": "nexus", "enabled": True},
                {"name": "SourceForGen", "kind": "nexus", "enabled": True},
                {"name": "ShadowedAsset", "kind": "nexus", "enabled": True},
                {"name": "ShadowedWithEsp", "kind": "nexus", "enabled": True},
                {"name": "RetiredOwned", "kind": "nexus", "enabled": False},
                {"name": "UserUnowned", "kind": "nexus", "enabled": False},
            ]
            _put(ctx.catalogue, json.dumps({"entries": entries}))
            _put(ctx.profile_dir / "modlist.txt", "+PGPatcher Output\n+Winner\n+SourceForGen\n+ShadowedAsset\n+ShadowedWithEsp\n-RetiredOwned\n-UserUnowned\n")
            def vfs_snapshot():
                out = {}
                for ln in reversed((ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()):
                    if not ln.startswith("+"): continue
                    base = ctx.mo2 / "mods" / ln[1:]
                    if not base.is_dir(): continue
                    for p in base.rglob("*"):
                        if p.is_file() and not p.name.startswith(".modops-"): out[p.relative_to(base).as_posix().casefold()] = p.read_bytes()
                return out
            before = vfs_snapshot()
            lean.run(ctx, dry=False, runner_dir=None, temp_dir=root / "tmp", entries=[e for e in entries if e["enabled"]])
            self.assertEqual(before, vfs_snapshot())
            self.assertFalse((ctx.mo2 / "mods/ShadowedAsset").exists())
            self.assertFalse((ctx.mo2 / "mods/RetiredOwned").exists())
            self.assertTrue((ctx.mo2 / "mods/SourceForGen").exists())
            self.assertTrue((ctx.mo2 / "mods/ShadowedWithEsp").exists())
            self.assertTrue((ctx.mo2 / "mods/UserUnowned").exists())
            kept_os = sorted(p.name for p in ctx.profile_dir.glob("os-optimize-backup-*.json"))
            self.assertEqual(["os-optimize-backup-20260103-000000.json", "os-optimize-backup-20260105-000000.json"], kept_os)

    def test_prop_w25_hw_update_order_and_crash_guards(self):
        import modops, modops_hardware as hw, modops_lod as lod, modops_nexus_api as nx, modops_vfs_engine as vfs, modops_worldqa as wqa
        # 1. newer_files blocks UPDATE hotfix over MAIN and blocks 4K->2K downgrade
        entry = {"name": "Caves PBR", "file_name": "Exist's Caves PBR - 4k", "fileid": 100, "version": "1.0"}
        files = [
            {"fileId": 101, "name": "Exist's Caves PBR - 2k", "version": "1.1", "category": "MAIN"},
            {"fileId": 102, "name": "Exist's Caves PBR Hotfix", "version": "1.2", "category": "UPDATE"},
            {"fileId": 103, "name": "Exist's Caves PBR - 4k", "version": "1.1", "category": "MAIN"},
        ]
        picked = nx.newer_files(entry, files, "1.0", 100)
        self.assertEqual([103], [f["fileId"] for f in picked])
        # 2. 1K variant falls back to 2K instead of 4K; _apply_variant_row preserves version/file_name on raw int
        row = {"name": "Tex", "modid": 1, "fileid": 40, "file_name": "Tex 4K", "version": "2.0", "variants": {"4k": 40, "2k": 20}}
        ch, _ = modops.texture_variants([row], "1K")
        self.assertEqual(20, ch[0]["planned_fileid"])
        modops._apply_variant_row(row, 20, {}, 40, {})
        self.assertEqual((20, "Tex 4K"), (row["fileid"], row["file_name"]))
        # 3. Hardware guards: gpu=None safe, RTX 4090D/5090D matched, RX 580 rejected, cpu_isa valid
        self.assertIn("refuse", hw.plan_pc({"ram_gib": 32, "gpu": None, "display": {}, "build": 22631, "arm64": False}, scale_cfg={"texture_tiers": {"4K": {"min_vram_gib": 20}, "2K": {"min_vram_gib": 10}}}))
        self.assertIsNotNone(hw.FG_GPU_RE.search("NVIDIA GeForce RTX 4090D"))
        self.assertIsNotNone(hw.FG_GPU_RE.search("NVIDIA GeForce RTX 5090D"))
        self.assertIsNone(hw.FG_GPU_RE.search("AMD Radeon RX 580"))
        self.assertIn(hw.cpu_isa(), ("avx512", "avx2", "avx", "none"))
        # 4. Ordering: _UI_PINNED rejects non-generators; place_lod_plugins keeps master-flagged DynDOLOD.esm dep in master block
        self.assertIsNone(ms._UI_PINNED.search("Grass Cache Helper NG 1.0.3"))
        self.assertIsNone(ms._UI_PINNED.search("EasyNPC"))
        self.assertIsNotNone(ms._UI_PINNED.search("EasyNPC Output"))
        ordered = lod.place_lod_plugins(["Skyrim.esm", "Dep.esm", "Mod.esp", "DynDOLOD.esm", "DynDOLOD.esp"], lambda n: n.endswith(".esm"), masters_of=lambda n: ["DynDOLOD.esm"] if n == "Dep.esm" else [])
        self.assertLess(ordered.index("DynDOLOD.esm"), ordered.index("Dep.esm"))
        self.assertLess(ordered.index("Dep.esm"), ordered.index("Mod.esp"))
        # 5. Crash triage ignores CrashLogger.dll and prefers real mod over ModOps - CHT Fill
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ctx = SimpleNamespace(mo2=root / "mo2", profile_dir=root / "mo2/profiles/P")
            (ctx.profile_dir).mkdir(parents=True)
            _put(ctx.mo2 / "mods/Crash Logger 1.27.0/SKSE/Plugins/CrashLogger.dll", b"MZ")
            _put(ctx.mo2 / "mods/BadDll/SKSE/Plugins/BadMod.dll", b"MZ")
            _put(ctx.profile_dir / "modlist.txt", "+Crash Logger 1.27.0\n+BadDll\n")
            log = "Unhandled exception at 0x0001 CrashLogger.dll+0010\nPROBABLE CALL STACK:\n[0] 0x0001 CrashLogger.dll+0010\n[1] 0x0002 BadMod.dll+0020\n"
            self.assertEqual("BadDll", wqa.map_crash_to_mods(ctx, log)["probable_mod"])

    def test_prop_w26_hands_off_fomod_c1_vram_and_settle(self):
        import json, unittest.mock, modops_add as add, modops_c1 as c1, modops_combat_qa as cqa, modops_systemone as s1
        # 1. FOMOD CPU ISA auto-selection & tier-first before MARKED
        isa_group = {"group_type": "SelectExactlyOne", "candidates": [{"name": "AVX (recommended)"}, {"name": "AVX2"}, {"name": "AVX-512"}, {"name": "No-AVX"}]}
        self.assertEqual(["AVX-512"], s1.decide_fomod_choice({"name": "FSMP"}, isa_group, texture_tier="4K", cpu_isa="avx512"))
        self.assertEqual(["AVX2"], s1.decide_fomod_choice({"name": "FSMP"}, isa_group, texture_tier="4K", cpu_isa="avx2"))
        self.assertEqual(["No-AVX"], s1.decide_fomod_choice({"name": "FSMP"}, isa_group, texture_tier="4K", cpu_isa="none"))
        tex_group = {"group_type": "SelectExactlyOne", "candidates": [{"name": "4K"}, {"name": "2K"}, {"name": "1K"}]}
        self.assertEqual(["2K"], s1.decide_fomod_choice({"name": "Tex"}, tex_group, texture_tier="2K"))
        # 2. C1 ladder skips fg-on when fg_capable=False
        seen = []
        cfg = {"fg_ratio_max": 1.25, "presets": [{"name": "high", "ini": {}, "cs": {"Upscaling": {"frameGenerationMode": 0}}, "cs2": {}}]}
        rep = c1.run_ladder(cfg, run=lambda: (seen.append(1), {"status": "PASS", "c1": {"fg": False, "vistas": [{"key": k, "status": "PASS", "frame_time": {"p1_low_fps": 60, "median_fps": 80, "avg_fps": 80, "max_frame_ms": 20}} for k in ("whiterun", "riften", "windhelm")]}})[1], apply=lambda p: None, save=lambda r: None, readback=lambda: {"status": "PASS"}, fg_capable=False)
        self.assertEqual(1, len(seen))
        self.assertEqual("PASS", rep["status"])
        # 3. pgpatcher_priority keeps generated layers above PGPatcher/BodySlide/Pandora when PGPatcher Output is present
        ordered = ms.pgpatcher_priority(["BodySlide Output", "Pandora Output", "PGPatcher Output", "EasyNPC Output", "ModOps - Conflict Patch", "ModOps - CHT Fill", "Base"])
        self.assertLess(ordered.index("ModOps - CHT Fill"), ordered.index("PGPatcher Output"))
        self.assertLess(ordered.index("ModOps - Conflict Patch"), ordered.index("PGPatcher Output"))
        self.assertLess(ordered.index("PGPatcher Output"), ordered.index("BodySlide Output"))
        # 4. gpu_vram_used_mib falls back to DXGI when nvidia-smi returns None
        with unittest.mock.patch.object(cqa, "nvidia_smi_used_mib", return_value=None), unittest.mock.patch.object(cqa, "dxgi_used_mib", return_value=4096):
            self.assertEqual(4096, cqa.gpu_vram_used_mib())
        # 5. modops_add.settle ignores code==3 waits and substring false-matches
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ctx = SimpleNamespace(mo2=root / "mo2", profile_dir=root / "mo2/profiles/P", catalogue=root / "cat.json", lang="zh")
            ctx.profile_dir.mkdir(parents=True)
            _put(ctx.catalogue, json.dumps({"entries": [{"name": "Ice", "plugins": ["Ice.esp"]}]}))
            _put(ctx.profile_dir / add.STATE, json.dumps({"pending": [{"names": ["Ice"], "before": []}]}))
            self.assertEqual([], add.settle(ctx, 1, "Service error occurred"))
            self.assertEqual([], add.settle(ctx, 3, "Ice failed"))

    def test_prop_w27_visual_first_dlss5_spell_and_autodebug(self):
        import json, struct, modops_conflict_patch as cp, modops_conflicts as mc, modops_loggates as lg, modops_stability as st, modops_worldqa as wqa
        # 1. TRP DLSS 5 Neural Rendering quality-first keys & C1 qualityMode -> UpscaleType/QualityLevel sync
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ctx = SimpleNamespace(mo2=root / "mo2", profile_dir=root / "mo2/profiles/P", game=root / "game", ini=root / "ini", catalogue=root / "cat.json", lang="zh")
            for d in (ctx.profile_dir, ctx.game / "Data", ctx.ini): d.mkdir(parents=True, exist_ok=True)
            _put(ctx.catalogue, json.dumps({"entries": []}))
            _put(ctx.profile_dir / "modlist.txt", "+Base\n+TRP\n")
            _put(ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n")
            _put(ctx.mo2 / "mods/Base/SKSE/Plugins/EngineFixes.toml", "[Patches]\nbFormCaching = true\n")
            _put(ctx.mo2 / "mods/Base/SKSE/Plugins/SSEDisplayTweaks.ini", "[Main]\nLogLevel=message\n[Render]\nFullscreen=false\n")
            _put(ctx.mo2 / "mods/Base/SKSE/Plugins/CommunityShaders/SettingsUser.json", json.dumps({"Version": "2-0-8-0", "Upscaling": {}}))
            _put(ctx.mo2 / "mods/TRP/SKSE/Plugins/TheosRenderPipeline.dll", b"MZ")
            _put(ctx.mo2 / "mods/TRP/SKSE/Plugins/TheosRenderPipeline.ini", "[Settings]\nUpscaleType=3\nQualityLevel=2\n[FrameGeneration]\nEnabled=false\n[SourceDLSSG]\nNeuralRenderingEnabled=false\nNRBeforeUpscaling=false\nNRModelRate=1\nUIRecomposition=false\n[Performance]\nEnableGPUTimings=true\nDirectDLSSOutput=false\nDirectRCASOutput=false\n")
            hw = {"width": 3840, "height": 2160, "refresh_hz": 240, "vrr": True, "gpu": "NVIDIA GeForce RTX 5090"}
            r_ref = st.tune(ctx, dry_run=True, hardware=hw, preset={"name": "reference", "cs": {"Upscaling": {"qualityMode": 0, "frameGenerationMode": 1}}, "cs2": {}})
            got_ref = {(s["section"], s["key"]): s["new"] for f in r_ref["files"] if f["path"].endswith("TheosRenderPipeline.ini") for s in f["settings"]}
            self.assertEqual(("3", "true", "true", "0", "true", "false", "true", "true"), tuple(got_ref[k] for k in (("Settings", "UpscaleType"), ("SourceDLSSG", "NeuralRenderingEnabled"), ("SourceDLSSG", "NRBeforeUpscaling"), ("SourceDLSSG", "NRModelRate"), ("SourceDLSSG", "UIRecomposition"), ("Performance", "EnableGPUTimings"), ("Performance", "DirectDLSSOutput"), ("Performance", "DirectRCASOutput"))))
            r_q = st.tune(ctx, dry_run=True, hardware=hw, preset={"name": "ultra-gi", "cs": {"Upscaling": {"qualityMode": 1, "frameGenerationMode": 1}}, "cs2": {}})
            got_q = {(s["section"], s["key"]): s["new"] for f in r_q["files"] if f["path"].endswith("TheosRenderPipeline.ini") for s in f["settings"]}
            self.assertEqual(("3", "2"), (got_q[("Settings", "UpscaleType")], got_q[("Settings", "QualityLevel")]))  # CS active: no double-upscaling!
            # Standalone TRP without CS maps qualityMode -> UpscaleType=0, QualityLevel=2
            (ctx.mo2 / "mods/Base/SKSE/Plugins/CommunityShaders/SettingsUser.json").unlink()
            r_no_cs = st.tune(ctx, dry_run=True, hardware=hw, preset={"name": "ultra-gi", "cs": {"Upscaling": {"qualityMode": 1, "frameGenerationMode": 1}}, "cs2": {}})
            got_ncs = {(s["section"], s["key"]): s["new"] for f in r_no_cs["files"] if f["path"].endswith("TheosRenderPipeline.ini") for s in f["settings"]}
            self.assertEqual(("0", "2"), (got_ncs[("Settings", "UpscaleType")], got_ncs[("Settings", "QualityLevel")]))
        # 2. gate_trp live log verification (PASS w/ DLSS 5 NR + DLSS-G, FAIL on error, UNVERIFIED on missing init)
        ok_log = "[06:02:29.627] [1] [I] TheosRenderPipeline v0-8-1-0\n[06:02:29.628] [1] [I] TheosRenderPipeline loaded\n[06:37:05.539] [1] [I] [SourceDLSSG NR] frame=10 active=true evaluations=10\n[06:37:05.540] [1] [I] runtime DLSS-G state status=0 actuallyPresented=2\n"
        g_ok = lg.gate_trp(ok_log)
        self.assertEqual(("PASS", True, True), (g_ok["status"], g_ok["nr_active"], g_ok["dlssg_active"]))
        self.assertEqual("FAIL", lg.gate_trp("[06:02:29.627] [1] [I] TheosRenderPipeline v0-8-1-0\n[06:02:29.628] [1] [E] DLSS NR init failed\n")["status"])
        self.assertEqual("UNVERIFIED", lg.gate_trp("[06:02:29.627] [1] [I] TheosRenderPipeline v0-8-1-0\n[06:02:29.628] [1] [I] startup\n")["status"])
        # 3. SPEL record conflict merging + adversarial FormID/CTDA/EffectItem grammar invariants
        self.assertIn("SPEL", cp.LAYOUT)
        self.assertIn("SPEL", cp.ORDER)
        spit = b"\x00" * 32 + struct.pack("<I", 0x00012345)
        self.assertEqual(2, len(cp.decode_sub("SPEL", "SPIT", spit, ["Skyrim.esm"], "ModA.esp")))
        self.assertFalse(cp.same(((b"\x00\x08\x00\x01", (("F", ("moda.esp", 0x800)),)),), ((b"\x00\x08\x00\x01", (("F", ("modb.esp", 0x800)),)),)))
        self.assertEqual(("skyrim.esm", 0x14), cp.resolve(0x14, ["Dawnguard.esm", "Skyrim.esm"], "Mod.esp"))
        self.assertIn(24, cp._ctda_offsets(struct.pack("<B3sfH2siiII", 0, b"\0\0\0", 1.0, 0, b"\0\0", 0, 0, 4, 0x00012345), "SPEL", "CTDA"))
        e1, e2, m1, c1 = (b"EFID", struct.pack("<I", 0x01000001)), (b"EFID", struct.pack("<I", 0x01000002)), (b"EFIT", b"\0" * 12), (b"CTDA", struct.pack("<B3sfH2siiII", 0, b"\0\0\0", 1.0, 0, b"\0\0", 0, 0, 0, 0))
        g1 = cp.groups_of({"type": b"SPEL", "flags": 0, "masters": ["Skyrim.esm"], "own": "A.esp", "subs": [e1, m1, c1, e2, m1]})
        g2 = cp.groups_of({"type": b"SPEL", "flags": 0, "masters": ["Skyrim.esm"], "own": "A.esp", "subs": [e1, m1, e2, m1, c1]})
        self.assertFalse(cp.same(g1["EFID"], g2["EFID"]))
        with self.assertRaises(cp.Skip): cp._validate_effects("SPEL", [("OBND", [b"\0" * 12])])
        # 4. Tour auto-repair wiring + expanded 11-domain crash hints + hardened asset_winner & baseline quarantine guard
        repo_root = Path(__file__).resolve().parents[1]
        tour_cfg = json.loads((repo_root / "config/tour.json").read_text(encoding="utf-8"))
        for d in ("ground_hole", "floating_or_buried", "bad_light"): self.assertEqual("conflict_patch", tour_cfg["defects"][d]["tool"])
        self.assertIsNone(tour_cfg["defects"]["flicker"]["tool"])
        self.assertEqual("pandora", tour_cfg["defects"]["side_saddle"]["tool"])
        hint_codes = {row[0] for row in json.loads((repo_root / "config/crash-hints.json").read_text(encoding="utf-8"))}
        self.assertTrue({"SHADER_UPSCALER", "SPELL_MAGIC_EFFECT", "PAPYRUS_VM_SCRIPT", "NAVMESH_PATHING", "AUDIO_XAUDIO"} <= hint_codes)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ctx = SimpleNamespace(mo2=root / "mo2", profile_dir=root / "mo2/profiles/P", catalogue=root / "cat.json")
            ctx.profile_dir.mkdir(parents=True)
            _put(ctx.catalogue, json.dumps({"stability_baseline": [{"name": "Crash Logger 1.27.0"}], "entries": [{"name": "Crash Logger 1.27.0", "enabled": True}]}))
            _put(ctx.mo2 / "mods/BadMeshMod/meshes/clutter/king's_blade.nif", b"NIF")
            _put(ctx.mo2 / "mods/Pandora Output/meshes/actors/character/behaviors/0_master.hkx", b"HKX")
            _put(ctx.profile_dir / "modlist.txt", "+Pandora Output\n+BadMeshMod\n")
            log = 'Unhandled exception at 0x0001 SkyrimSE.exe+0010\nPOSSIBLE RELEVANT OBJECTS:\n\tName: "Data\\meshes\\clutter\\king\'s_blade.nif"\n'
            mapped = wqa.map_crash_to_mods(ctx, log)
            self.assertEqual(("BadMeshMod", "asset:Data\\meshes\\clutter\\king's_blade.nif"), (mapped["probable_mod"], mapped["via"]))
            self.assertIsNone(wqa.ModIndex(ctx).asset_winner("C:/Windows/System32/bad.nif"))
            self.assertIsNone(wqa.ModIndex(ctx).asset_winner("actors\\character\\behaviors\\0_master.hkx"))
            import modops_autodebug as ad
            self.assertEqual((False, "PROTECTED_FRAMEWORK"), ad.can_quarantine(ctx, "Crash Logger 1.27.0", [{"name": "Crash Logger 1.27.0", "enabled": True}]))
        # 5. Tier 1000 ships Theo's Render Pipeline & renewal-slots tracks True PBR + TRP upgrades; newer_files guards 1.5.97 & archive filenames
        import modops_nexus_api as nx
        cat = json.loads((repo_root / "config/modlist-catalog.json").read_text(encoding="utf-8"))
        trp_row = next(e for e in cat["entries"] if e.get("modid") == 192113)
        self.assertEqual(1000, trp_row["tier"])
        ren = json.loads((repo_root / "config/renewal-slots.json").read_text(encoding="utf-8"))
        self.assertIn("upscaler-to-trp", {c["id"] for c in ren["upgrade_chains"]})
        self.assertEqual([], nx.newer_files({"file_name": "CNO - 1.7.104", "fileid": 10}, [{"fileId": 11, "name": "CNO - 1.5.97", "version": "2.3.0", "category": "MAIN"}], "2.2.0", 10))
        self.assertEqual([20], [f["fileId"] for f in nx.newer_files({"file_name": "Sky Sync-153543-1-1-0-1777772776.7z", "fileid": 10}, [{"fileId": 10, "name": "Sky Sync", "version": "1.1.0", "category": "MAIN"}, {"fileId": 20, "name": "Sky Sync", "version": "1.2.0", "category": "MAIN"}], "1.1.0", 10)])

    def test_prop_w29_adversarial_round2_invariants(self):
        import json, struct, modops_add as add, modops_combat_qa as cqa, modops_conflict_patch as cp
        import modops_done as done, modops_lod as lod, modops_nexus_api as nx, modops_rules as rules
        import modops_vfs_engine as vfs, modops_worldqa as wqa
        # 1. newer_files: no single-MAIN hijack of OPTIONAL, 2048==2k norm, _ARC_TAIL before _RES_TIER
        self.assertEqual([], nx.newer_files({"file_name": "Lux - Optional Mesh", "fileid": 99},
            [{"fileId": 10, "name": "Lux - Main", "version": "7.0", "category": "MAIN"},
             {"fileId": 99, "name": "Lux - Optional Mesh", "version": "1.0", "category": "OPTIONAL"}], "1.0", 99))
        self.assertEqual([20], [f["fileId"] for f in nx.newer_files({"file_name": "Mines 2K", "fileid": 10},
            [{"fileId": 20, "name": "Mines 2048", "version": "2.0", "category": "MAIN"}], "1.0", 10)])
        self.assertEqual([20], [f["fileId"] for f in nx.newer_files({"file_name": "Helper-2048-1-0-1700000000.7z", "fileid": 10},
            [{"fileId": 20, "name": "Helper 4K Ready", "version": "1.1", "category": "MAIN"}], "1.0", 10)])
        # 2. conflict_patch: normalized SET_TAGS/KWDA sort, HEDR 1.71 ESL resolve, CIS1 requires CTDA
        p1 = {"type": b"NPC_", "flags": 0, "masters": ["Skyrim.esm", "Dawnguard.esm", "ModA.esp"], "own": "P1.esp",
              "subs": [(b"KWDA", struct.pack("<II", 0x01000800, 0x02000800)), (b"SPLO", struct.pack("<I", 0x01000800)), (b"SPLO", struct.pack("<I", 0x02000800))]}
        p2 = {"type": b"NPC_", "flags": 0, "masters": ["Skyrim.esm", "ModA.esp", "Dawnguard.esm"], "own": "P2.esp",
              "subs": [(b"KWDA", struct.pack("<II", 0x01000800, 0x02000800)), (b"SPLO", struct.pack("<I", 0x01000800)), (b"SPLO", struct.pack("<I", 0x02000800))]}
        g1, g2 = cp.groups_of(p1), cp.groups_of(p2)
        self.assertTrue(cp.same(g1["KWDA"], g2["KWDA"]) and cp.same(g1["SPLO"], g2["SPLO"]))
        m1 = {"type": b"MISC", "flags": 0, "masters": ["Skyrim.esm", "Dawnguard.esm", "ModA.esp"], "own": "P1.esp",
              "subs": [(b"KWDA", struct.pack("<II", 0x01000800, 0x02000800))]}
        m2 = {"type": b"MISC", "flags": 0, "masters": ["Skyrim.esm", "ModA.esp", "Dawnguard.esm"], "own": "P2.esp",
              "subs": [(b"KWDA", struct.pack("<II", 0x01000800, 0x02000800))]}
        self.assertTrue(cp.same(cp.groups_of(m1)["KWDA"], cp.groups_of(m2)["KWDA"]))
        self.assertEqual(("lightmaster.esl", 0x100), cp.resolve(0x100, ["LightMaster.esl", "Skyrim.esm"], "Patch.esp"))
        self.assertEqual(("skyrim.esm", 0x14), cp.resolve(0x14, [], "Standalone.esp"))
        with self.assertRaises(cp.Skip):
            cp._validate_effects("SPEL", [("OBND", [b"\0" * 12]), ("EFID", [cp.F(("skyrim.esm", 0x800))]), ("EFIT", [b"\0" * 12]), ("CIS1", [b"x\0"])])
        # 3. place_lod_plugins hoists non-master .esp masters of DynDOLOD.esm ahead of DynDOLOD.esm
        out = lod.place_lod_plugins(["Skyrim.esm", "Early.esp", "BaseWorld.esp", "HoistedWorld.esp", "DynDOLOD.esm", "DynDOLOD.esp"],
            lambda n: n.lower().endswith(".esm"), masters_of=lambda n: ["HoistedWorld.esp"] if n == "DynDOLOD.esm" else (["BaseWorld.esp"] if n == "HoistedWorld.esp" else []))
        self.assertLess(out.index("BaseWorld.esp"), out.index("HoistedWorld.esp"))
        self.assertLess(out.index("HoistedWorld.esp"), out.index("DynDOLOD.esm"))
        # 4. ModIndex.winner(base=True) returns highest-priority non-CHT mod; asset_winner keeps /data/ subfolder
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ctx = SimpleNamespace(mo2=root / "mo2", profile_dir=root / "mo2/profiles/P", game=root / "game")
            ctx.profile_dir.mkdir(parents=True)
            _put(ctx.mo2 / "mods/ModA_CHT/ModA.esp", b"TES4")
            _put(ctx.mo2 / "mods/ModA_Hotfix/ModA.esp", b"TES4")
            _put(ctx.mo2 / "mods/ModA_Base/ModA.esp", b"TES4")
            _put(ctx.mo2 / "mods/Scrolls/meshes/clutter/data/scroll.nif", b"NIF")
            _put(ctx.mo2 / "overwrite/Grass/tamrielx0000y0000.cgid", b"\x01\x02\x03\x04\x05")
            _put(ctx.profile_dir / "modlist.txt", "+ModA_CHT\n+ModA_Hotfix\n+ModA_Base\n+Scrolls\n")
            idx = wqa.ModIndex(ctx)
            self.assertEqual("ModA_Hotfix", idx.winner("ModA.esp", base=True))
            self.assertEqual("Scrolls", idx.asset_winner("meshes/clutter/data/scroll.nif"))
            self.assertEqual("Scrolls", idx.asset_winner(r"\Data\meshes\clutter\data\scroll.nif"))
            self.assertTrue(any(r["reason"] == "STALE_GRASS_CACHE" for r in vfs.scan(ctx, [])))
            # _vfs_roots unwraps bound method tagger.tags -> reversed data_roots; Reader prefers plugin.parent when roots=()
            ff = cp.FileFacts([root / "game/Data", root / "mo2/mods/ModBase", root / "mo2/mods/ModCHT"])
            tg = cp.Tagger([], {}, None, ff)
            self.assertEqual([root / "mo2/mods/ModCHT", root / "mo2/mods/ModBase", root / "game/Data"], cp._vfs_roots(tg.tags))
            st_no_roots = cp.StringTables(root / "mo2/mods/ModCHT/Foo.esp", (), [root / "game/Data"])
            self.assertEqual([root / "mo2/mods/ModCHT", root / "game/Data"], st_no_roots._folders())
            # folder_digest matches WindowsPath case-insensitive component sort order
            import modops_shared as sh
            fd = root / "fd_test"
            for rel in ("B/x.txt", "a/y.txt", "a_2/z.txt", "A/b.txt"): _put(fd / rel, rel.encode())
            want = sh.sha256_bytes(json.dumps([[p.relative_to(fd).as_posix(), p.stat().st_size] for p in sorted(fd.rglob("*")) if p.is_file()], ensure_ascii=False).encode("utf-8"))
            self.assertEqual(want, sh.folder_digest(fd, hash_suffixes=set()))
            arc = _put(root / "Test Mod.7z", b"7z")
            import unittest.mock as _um, modops as _mo
            with _um.patch.object(_mo, "nexus_hash_batch", lambda hs: {h: [] for h in hs}):
                self.assertEqual(arc, add.find_source(ctx, "file://localhost/" + arc.as_posix().replace(" ", "%20"), None)[1])
        # 5. Faster HDT-SMP unlocked in fomod_locks; scaled evaluate_perf; log_trp in LABEL_ZH
        repo_root = Path(__file__).resolve().parents[1]
        self.assertNotIn("Faster HDT-SMP", json.loads((repo_root / "config/modops-rules.json").read_text(encoding="utf-8"))["fomod_locks"])
        mon = SimpleNamespace(baseline_mib=1000, peak_mib=1000 + 8000, samples=5)
        frames = {"frames": 3600, "seconds": 60, "median_fps": 60, "p1_low_fps": 50, "avg_fps": 60, "max_frame_ms": 20}
        self.assertEqual("FAIL", cqa.evaluate_perf(frames, mon, vram_total_mib=8192)["status"])
        self.assertEqual("PASS", cqa.evaluate_perf(frames, mon, vram_total_mib=32768)["status"])
        self.assertIn("log_trp", done.LABEL_ZH)
        with rules.shared_scan(SimpleNamespace(mo2=Path("."), profile_dir=Path("."))): pass

    def test_prop_w31_w33_lang_translate_speed_invariants(self):
        import json, unittest.mock as _um, modops_model_translate as mt, modops_translate as tr, modops_worldqa as wq
        d = {"Flames": "烈焰術", "Iron Sword": "鐵劍", "Success": "成功", "Locked": "已上鎖", "Display": "顯示", "Whiterun": "白漫城"}
        self.assertEqual("法術書：烈焰術", tr._translation_for("Spell Tome: Flames", d, "plugin"))
        self.assertEqual("烈焰術之鐵劍", tr._translation_for("Iron Sword of Flames", d, "plugin"))
        self.assertEqual("極致烈焰術之鐵劍", tr._translation_for("Iron Sword of Extreme Flames", d, "plugin"))
        self.assertEqual('"成功"', tr._translation_for('"Success"', d, "skse_ui"))
        self.assertEqual("<img src='X'>已上鎖", tr._translation_for("<img src='X'>Locked", d, "skse_ui"))
        self.assertEqual("[顯示]", tr._translation_for("[Display]", d, "skse_ui"))
        self.assertEqual("5 秒", tr._translation_for("5 Seconds", d, "skse_ui"))
        self.assertEqual("白漫城的鑰匙", tr._translation_for("Whiterun's Key", d, "plugin"))
        self.assertFalse(tr._numbers_differ("Costs 200,000 gold.", "花費 200，000 金幣。"))
        self.assertNotIn("肴", tr.SIMPLIFIED_ONLY)
        self.assertEqual("CHT", tr.classify("佳肴"))
        self.assertEqual("影格率反鋸齒滑桿分頁", tr.taiwan_unify("幀率抗鋸齒滑塊選項卡", surface="skse_ui"))
        # UI hotkeys & non-equipment heads are never mis-composed
        self.assertIsNone(tr._translation_for("Custom Key", {"Custom": "自訂"}, "skse_ui"))
        self.assertIsNone(tr._translation_for("Font of Magicka", {"Font": "字型", "Magicka": "法力"}, "plugin"))
        # PredictablePersuasion TagRegex (with 威嚇) & DynamicRegionPopup HoldRegions CHT aliases & quoted '=' INI key
        pp = b'[TagRegex]\nsPersuadeTagRegex = " \\((Persuade)\\)$"\nsIntimidateTagRegex = " \\((Intimidate)\\)$"\n[CheckResults]\nsSuccessText = "Success"\n'
        pp_out, pp_chg = tr.fill_skse_ui(pp, "skse/plugins/predictablepersuasion.ini", d)
        self.assertTrue("說服" in pp_out.decode("utf-8") and "威嚇" in pp_out.decode("utf-8") and '"成功"' in pp_out.decode("utf-8"))
        self.assertEqual(3, len(pp_chg))
        trp_line = '"Intel XeFG presenter; latency owner=XeLL" = "當前幀率"\n'.encode("utf-8")
        trp_out, trp_chg = tr.fill_skse_ui(trp_line, "skse/plugins/theosrenderpipeline/lang/zh-tw.ini", d)
        self.assertEqual('"Intel XeFG presenter; latency owner=XeLL" = "目前影格率"\n', trp_out.decode("utf-8"))
        self.assertEqual(1, len(trp_chg))
        drp = b"[HoldRegions]\nHaafingar = Haafingar\nWhiterunHold = Whiterun Hold\nThePale = The Pale\n"
        drp_out, drp_chg = tr._patch_drp_ini(drp)
        self.assertTrue("海芬加領" in drp_out.decode("utf-8") and "Whiterun Hold, 白漫領, 白漫" in drp_out.decode("utf-8") and "蒼原領" in drp_out.decode("utf-8"))
        self.assertEqual(3, len(drp_chg))
        self.assertEqual({}, tr._patch_drp_ini(drp_out)[1])
        # Prompt context carries mod & ctx; focus_qa aborts immediately on desktop refusal
        pr = json.loads(mt._batch_prompt([{"en": "Charge", "class": "EN", "where": "PERK.FULL M.esp", "mod": "CombatMod", "ctx": "edid=PerkShieldCharge", "terms": []}]))
        self.assertEqual(("CombatMod", "edid=PerkShieldCharge"), (pr["items"][0]["mod"], pr["items"][0]["ctx"]))
        st = _um.Mock(_foreground_skyrim=lambda pid, allow_alt: (False, "foreground/input changed; refusing Alt fallback"))
        fq = wq.focus_qa(_um.Mock(), 7, st, check=lambda: None, steal=lambda *a: True, sleep=lambda s: None)
        self.assertEqual(("UNVERIFIED", "FOCUS_NOT_MOVED", 1), (fq["status"], fq["reason"], len(fq["took_and_back"])))


if __name__ == "__main__":
    unittest.main()
