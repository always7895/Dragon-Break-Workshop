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
            self.assertEqual(["os-optimize-backup-20260104-000000.json", "os-optimize-backup-20260105-000000.json"], kept_os)


if __name__ == "__main__":
    unittest.main()
