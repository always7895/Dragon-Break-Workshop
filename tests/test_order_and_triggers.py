"""100x Airtight Mod/ESP Ordering and Exact Zero-Redundancy Tool-Triggering tests."""
import hashlib, json, os, random, struct, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from fixture import FakeMO2, modops, put
from _helpers import bsa_file, group, plugin_bytes, record, strings_file, sub
import modops_conflict_patch as cp
import modops_finalscan as fs
import modops_lod as lod
import modops_rules as rules
import modops_sort as ms
import modops_stability as st
import modops_translate as tr


def _mk_dds(w, h):
    buf = bytearray(20)
    buf[:4] = b"DDS "
    struct.pack_into("<2I", buf, 12, h, w)
    return bytes(buf)


def _edid(name):
    return sub("EDID", name.encode("latin-1") + b"\x00")


class RandomizedWithinCategoryOrderTests(unittest.TestCase):
    """Owner Rule #1: overwrite/load-order correctness always beats intra-category order."""

    def test_randomized_within_category_overwrite_invariants(self):
        rng = random.Random(20261226)
        with tempfile.TemporaryDirectory(prefix="ord-perm-") as td:
            mo2 = Path(td) / "mo2"
            mods = mo2 / "mods"
            specs = [
                ("Tomato's Whiterun PBR", "3 Textures", 4096, ["textures/pbr/whiterun/wall.dds", "textures/pbr/whiterun/wall_msn.dds"]),
                ("Praedy's Tel Mithryn PBR", "3 Textures", 2048, ["textures/pbr/tel/tower.dds"]),
                ("Solitude_PBR_4K", "3 Textures", 4096, ["textures/pbr/solitude/stone.dds"]),
            ]
            pbr_aios = [
                ("Skurkbro's Retexture Project AIO", "3 Textures", 4096, ["textures/pbr/whiterun/wall.dds", "textures/pbr/tel/tower.dds"]),
                ("Vanaheimr - Landscapes - AIO - PBR - 4K", "3 Textures", 4096, ["textures/pbr/solitude/stone.dds"]),
            ]
            pbr_bases = [
                ("Static Mesh Improvement Mod - SMIM PBR 2.1", "3 Textures", 2048, ["textures/pbr/whiterun/wall.dds", "textures/pbr/solitude/stone.dds"]),
                ("Vanilla PBR AIO 1.33.1", "3 Textures", 2048, ["textures/pbr/whiterun/wall.dds", "textures/pbr/tel/tower.dds"]),
            ]
            standalone_4k = ("Nordic Ruins Standalone 4K", "3 Textures", ["textures/ruins/floor.dds"])
            broad_202x = ("Skyrim 202X 10.7 - Architecture 4K", "3 Textures", ["textures/ruins/floor.dds", "textures/whiterun/wall.dds"])
            plain_base = ("Depths of Skyrim - An Underwater Overhaul SSE", "4 Lighting", ["meshes/water/kelp.nif"])
            plain_fix = ("Depths of Skyrim - Mesh Fixes", "4 Lighting", ["meshes/water/kelp.nif"])
            armor_base = ("Aegis Anuad", "11 Armour", ["meshes/armor/aegis.nif"])
            armor_refit = ("Aegis Anuad - HIMBO Refit", "11 Armour", ["meshes/armor/aegis.nif"])
            esl_base = ("Quick Light SE", "2 UI", ["QuickLight.esp"])
            esl_up = ("Quick Light SE - ESL Flagged", "2 UI", ["QuickLight.esp"])
            # Secondary non-PBR mod in a different theme sharing the same whiterun wall texture set!
            non_pbr_other_theme = ("Skyland Whiterun Complex Parallax", "4 Lighting", ["textures/whiterun/wall_msn.dds"])
            gen_outputs = [
                "ModOps - Face Forward",
                "ModOps - CHT Fill",
                "ModOps - Conflict Patch",
                "DynDOLOD Output - E115",
                "TexGen Output - E114",
                "xLODGen Terrain Output - E113",
                "EasyNPC Output",
                "PGPatcher Output",
                "Pandora Output",
                "BodySlide Output",
            ]
            all_names = (
                [x[0] for x in specs + pbr_aios + pbr_bases]
                + [standalone_4k[0], broad_202x[0], plain_base[0], plain_fix[0], armor_base[0], armor_refit[0], esl_base[0], esl_up[0], non_pbr_other_theme[0]]
                + gen_outputs
                + ["Grass Cache", ms.REPAIR_MOD, ms.SOURCES]
            )
            for name in all_names:
                (mods / name).mkdir(parents=True, exist_ok=True)
            for name, _, sz, files in specs + pbr_aios + pbr_bases:
                (mods / name / "PBRNifPatcher").mkdir(exist_ok=True)
                for rel in files:
                    put(mods / name / rel, _mk_dds(sz, sz))
            for name, _, files in (standalone_4k, broad_202x, plain_base, plain_fix, armor_base, armor_refit, esl_base, esl_up, non_pbr_other_theme):
                for rel in files:
                    put(mods / name / rel, f"{name}:{rel}".encode("utf-8"))

            base_entries = [
                {"name": plain_base[0], "category": "4 Lighting, weather, water, sky"},
                {"name": plain_fix[0], "category": "4 Lighting, weather, water, sky", "patch_for": [plain_base[0]], "requires": [plain_base[0]]},
                {"name": armor_base[0], "category": "11 Armour, weapons, items (distributed by SPID/KID)"},
                {
                    "name": armor_refit[0],
                    "category": "11 Armour, weapons, items (distributed by SPID/KID)",
                    "patch_for": [armor_base[0]],
                    "requires": [armor_base[0]],
                },
                {"name": esl_base[0], "category": "2 UI, HUD, QoL"},
                {"name": esl_up[0], "category": "2 UI, HUD, QoL", "patch_for": [esl_base[0]], "requires": [esl_base[0]]},
                {"name": standalone_4k[0], "category": "3 Textures: landscape, architecture, clutter"},
                {"name": broad_202x[0], "category": "3 Textures: landscape, architecture, clutter"},
                {"name": non_pbr_other_theme[0], "category": "4 Lighting, weather, water, sky"},
                *(
                    {"name": n, "category": "3 Textures: landscape, architecture, clutter"}
                    for n, _, _, _ in specs + pbr_aios + pbr_bases
                ),
                *({"name": n, "kind": "generated"} for n in gen_outputs),
                {"name": "Grass Cache", "kind": "generated"},
                {"name": ms.REPAIR_MOD, "kind": "local"},
                {"name": ms.SOURCES, "kind": "local"},
            ]

            for trial in range(40):
                # Arbitrarily permute entries within every category bucket AND shuffle buckets
                by_cat = {}
                for e in base_entries:
                    by_cat.setdefault(ms.entry_category(e), []).append(dict(e))
                cats = list(by_cat)
                rng.shuffle(cats)
                shuffled = []
                for c in cats:
                    rng.shuffle(by_cat[c])
                    shuffled.extend(by_cat[c])
                hi = modops.sort_mods(shuffled, mo2)
                # Put generated outputs in strict hierarchy at top, Grass Cache below them, bottom-pinned at bottom
                non_gen = [n for n in hi if n not in gen_outputs and n not in ("Grass Cache", ms.REPAIR_MOD, ms.SOURCES)]
                hi = ms.repair_lowest_priority([*gen_outputs, *non_gen[:3], "Grass Cache", *non_gen[3:], ms.REPAIR_MOD, ms.SOURCES])
                # Randomly assign non-generated themes to stress cross-category gravity!
                made_idx = len(ms.LABELS["themes"]) - 1
                places = {
                    n: (made_idx, "") if (n in gen_outputs or n == "Grass Cache") else (rng.randint(1, made_idx - 2), "")
                    for n in hi
                }
                rules_list = [
                    (e["name"], d)
                    for e in shuffled
                    for k in ("after", "before", "requires", "patch_for", "dependencies")
                    for d in (e.get(k) or ())
                ]
                grouped_low = [m for _, blk in ms.group_mods(mods, hi, set(), places, rules_list) for m in blk]
                # Higher index in grouped_low == higher VFS priority (wins conflicts)
                gpos = {m: i for i, m in enumerate(grouped_low)}

                # 1. Specialized PBR > PBR AIO > SMIM PBR / Vanilla PBR AIO
                for sp, _, _, _ in specs:
                    for aio, _, _, _ in pbr_aios:
                        self.assertGreater(gpos[sp], gpos[aio], (trial, sp, aio))
                    for base, _, _, _ in pbr_bases:
                        self.assertGreater(gpos[sp], gpos[base], (trial, sp, base))
                for aio, _, _, _ in pbr_aios:
                    for base, _, _, _ in pbr_bases:
                        self.assertGreater(gpos[aio], gpos[base], (trial, aio, base))

                # 2. Standalone 4K > Skyrim 202X broad AIO
                self.assertGreater(gpos[standalone_4k[0]], gpos[broad_202x[0]], trial)

                # 3. Patches, fixes, refits, ESL upgrades always win over base mods
                for child, parent in ((plain_fix[0], plain_base[0]), (armor_refit[0], armor_base[0]), (esl_up[0], esl_base[0])):
                    self.assertGreater(gpos[child], gpos[parent], (trial, child, parent))

                # 4. Complete secondary overwrite chain on whiterun/wall texture set (even across themes!)
                # Tomato's PBR > Skurkbro's AIO > SMIM PBR / Vanilla PBR AIO > Skyland Complex Parallax > Skyrim 202X
                self.assertGreater(gpos["Tomato's Whiterun PBR"], gpos["Skurkbro's Retexture Project AIO"], trial)
                self.assertGreater(gpos["Skurkbro's Retexture Project AIO"], gpos["Static Mesh Improvement Mod - SMIM PBR 2.1"], trial)
                self.assertGreater(gpos["Static Mesh Improvement Mod - SMIM PBR 2.1"], gpos["Skyland Whiterun Complex Parallax"], trial)
                self.assertGreater(gpos["Vanilla PBR AIO 1.33.1"], gpos["Skyland Whiterun Complex Parallax"], trial)
                self.assertGreater(gpos["Skyland Whiterun Complex Parallax"], gpos["Skyrim 202X 10.7 - Architecture 4K"], trial)

                # 5. Generated outputs keep strict relative order, and Grass Cache never jumps above higher mods
                for a, b in zip(gen_outputs, gen_outputs[1:]):
                    self.assertGreater(gpos[a], gpos[b], (trial, a, b))
                for higher in non_gen[:3]:
                    self.assertGreater(gpos[higher], gpos["Grass Cache"], (trial, higher))

                # 6. Bottom-pinned mods: REPAIR_MOD > SOURCES, both below every ordinary mod
                self.assertGreater(gpos[ms.REPAIR_MOD], gpos[ms.SOURCES], trial)
                for reg in non_gen:
                    self.assertGreater(gpos[reg], gpos[ms.REPAIR_MOD], (trial, reg))


class RightPaneLodAndChtSafetyTests(FakeMO2, unittest.TestCase):
    def test_place_lod_plugins_transitive_masters_and_parity(self):
        is_m = lambda n: n.lower().endswith((".esm", ".esl"))
        masters = {
            "dyndolod.esm": ["Skyrim.esm", "HoistedBase.esp"],
            "patcha.esm": ["DynDOLOD.esm"],
            "patchb.esm": ["PatchA.esm"],
            "taila.esp": ["Occlusion.esp"],
            "tailb.esp": ["TailA.esp"],
        }
        m_fn = lambda n: masters.get(n.casefold(), [])
        # Deliberately pass transitive master patches and tail patches out of order
        raw = [
            "Skyrim.esm",
            "PatchB.esm",
            "PatchA.esm",
            "Regular.esp",
            "HoistedBase.esp",
            "TailB.esp",
            "DynDOLOD.esm",
            "Occlusion.esp",
            "DynDOLOD.esp",
            "TailA.esp",
            "ModOps - Conflict Patch.esp",
            "ModOps - CHT Fill.esp",
            "ModOps - Face Forward.esp",
        ]
        placed = lod.place_lod_plugins(raw, is_m, masters_of=m_fn)
        self.assertLess(placed.index("HoistedBase.esp"), placed.index("DynDOLOD.esm"))
        self.assertLess(placed.index("DynDOLOD.esm"), placed.index("PatchA.esm"))
        self.assertLess(placed.index("PatchA.esm"), placed.index("PatchB.esm"))
        self.assertLess(placed.index("PatchB.esm"), placed.index("Regular.esp"))
        self.assertLess(placed.index("DynDOLOD.esp"), placed.index("Occlusion.esp"))
        self.assertLess(placed.index("Occlusion.esp"), placed.index("TailA.esp"))
        self.assertLess(placed.index("TailA.esp"), placed.index("TailB.esp"))
        self.assertEqual([], lod.placement_problems(placed, is_m, masters_of=m_fn))

        # Verify lock_lod_order achieves 100% plugins.txt == loadorder.txt parity
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "plugins.txt").write_text("".join(f"*{n}\n" for n in raw), encoding="utf-8")
        (self.ctx.profile_dir / "loadorder.txt").write_text("".join(f"{n}\n" for n in raw), encoding="utf-8")
        lod.lock_lod_order(self.ctx.profile_dir, is_m, lambda p, t: Path(p).write_text(t, encoding="utf-8"), masters_of=m_fn)
        plugs = [l.lstrip("*") for l in (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8").splitlines() if l.strip()]
        lo = [l.strip() for l in (self.ctx.profile_dir / "loadorder.txt").read_text(encoding="utf-8").splitlines() if l.strip()]
        self.assertEqual(plugs, lo)
        self.assertEqual(placed, plugs)

    def test_cht_damage_localized_gmst_and_partial_facegen_and_repair_lowest(self):
        # CE-11a: LOCALIZED_FLAG (0x80) flip must be rejected by _damage
        gmst_s = [group("GMST", record("GMST", 0x800, [_edid("sTest"), sub("DATA", b"Hello\x00")]))]
        gmst_s_cht = [group("GMST", record("GMST", 0x800, [_edid("sTest"), sub("DATA", "你好\x00".encode("utf-8"))]))]
        base_p = put(self.base / "base_s.esp", plugin_bytes(gmst_s, localized=False))
        good_cht = put(self.base / "good_s.esp", plugin_bytes(gmst_s_cht, localized=False))
        loc_flip = put(self.base / "loc_flip.esp", plugin_bytes(gmst_s_cht, localized=True))
        self.assertEqual("", ms._damage(base_p, good_cht))
        self.assertIn("masters or header differ", ms._damage(base_p, loc_flip))

        # CE-11b: numeric GMST.DATA (f* / i* / b*) edit must NOT be ignored as text
        gmst_f1 = [group("GMST", record("GMST", 0x801, [_edid("fJumpHeightMin"), sub("DATA", struct.pack("<f", 76.0))]))]
        gmst_f2 = [group("GMST", record("GMST", 0x801, [_edid("fJumpHeightMin"), sub("DATA", struct.pack("<f", 99.0))]))]
        p_f1 = put(self.base / "f1.esp", plugin_bytes(gmst_f1))
        p_f2 = put(self.base / "f2.esp", plugin_bytes(gmst_f2))
        self.assertIn("DATA is no text and was changed", ms._damage(p_f1, p_f2))

        # CE-11c: INFO reparented from DIAL 0x800 to DIAL 0x801 GRUP must be caught by _damage
        info_rec = record("INFO", 0x900, [sub("NAM1", b"Hello\x00")])
        g_info_a = [group("DIAL", record("DIAL", 0x800, [_edid("D1")]) + group(struct.pack("<I", 0x800), info_rec, 7) + record("DIAL", 0x801, [_edid("D2")]))]
        g_info_b = [group("DIAL", record("DIAL", 0x800, [_edid("D1")]) + record("DIAL", 0x801, [_edid("D2")]) + group(struct.pack("<I", 0x801), info_rec, 7))]
        p_ia, p_ib = put(self.base / "ia.esp", plugin_bytes(g_info_a)), put(self.base / "ib.esp", plugin_bytes(g_info_b))
        self.assertIn("has other fields", ms._damage(p_ia, p_ib))

        # CE-13: _clamp_record_formids clamps WEAP.CNAM, NPC_.SNAM, COED, and CTDA out-of-range FormIDs
        weap_body = sub("CNAM", struct.pack("<I", 0x02000999))
        clamped_w = tr._clamp_record_formids(weap_body, b"WEAP", own=1)
        self.assertEqual(0x01000999, struct.unpack_from("<I", clamped_w, 6)[0])
        npc_body = sub("SNAM", struct.pack("<II", 0x02000777, 0)) + sub("COED", struct.pack("<III", 0x02000888, 0, 0))
        clamped_n = tr._clamp_record_formids(npc_body, b"NPC_", own=1)
        self.assertEqual(0x01000777, struct.unpack_from("<I", clamped_n, 6)[0])
        self.assertEqual(0x01000888, struct.unpack_from("<I", clamped_n, 20)[0])

        # TRANSLATION regex alignment
        for lbl in ("Mod zh-TW", "Mod Taiwan Localization", "Mod - CHT"):
            self.assertIsNotNone(ms.TRANSLATION.search(lbl), lbl)

        # Pure tint-only FaceGen pack stays below whole-face pack; whole-head pack is not inverted
        put(self.mo2 / "mods/WholeB/meshes/actors/character/facegendata/facegeom/skyrim.esm/00000002.nif", b"meshB")
        put(self.mo2 / "mods/WholeB/textures/actors/character/facegendata/facetint/skyrim.esm/00000002.dds", b"tintB")
        put(self.mo2 / "mods/PartialPack/meshes/actors/character/facegendata/facegeom/skyrim.esm/00000001.nif", b"meshA")
        put(self.mo2 / "mods/PartialPack/textures/actors/character/facegendata/facetint/skyrim.esm/00000001.dds", b"tintA")
        put(self.mo2 / "mods/PartialPack/textures/actors/character/facegendata/facetint/skyrim.esm/00000002.dds", b"oldTintB")
        put(self.mo2 / "mods/TintOnlyB/textures/actors/character/facegendata/facetint/skyrim.esm/00000002.dds", b"oldTintB")
        edges = ms.patch_edges(self.mo2, ["WholeB", "PartialPack", "TintOnlyB"])
        self.assertIn("TintOnlyB", edges.get("WholeB", ()))
        self.assertNotIn("PartialPack", edges.get("WholeB", ()))

        # repair_lowest_priority puts SOURCES strictly below REPAIR_MOD (case-insensitive)
        out = ms.repair_lowest_priority([ms.SOURCES.lower(), ms.REPAIR_MOD.lower(), "Alpha", "Beta"])
        self.assertEqual(["Alpha", "Beta", ms.REPAIR_MOD.lower(), ms.SOURCES.lower()], out)


class ConflictPatchAndExactTriggerTests(FakeMO2, unittest.TestCase):
    def test_conflict_patch_ce14_ce16_partition_and_code_digest(self):
        # Code change sensitivity in rules_digest()
        d1 = cp.rules_digest()
        with mock.patch.object(rules, "code_files", return_value={"~tools/modops_conflict_patch.py": "deadbeef"}):
            d2 = cp.rules_digest()
        self.assertNotEqual(d1, d2)

        # partition() tie-break determinism regardless of input order
        vis = {"a.esp": {"name": "A.esp", "path": Path("a.esp")}}
        base_item = {"header": bytes(24), "flags": 0, "applied": [], "notes": [], "winner": "w"}
        item1 = ("rec", {**base_item, "rk": ("a.esp", 0x800, b"ARMO"), "type": "ARMO", "subs": [("EDID", [b"x\x00"])]})
        item2 = ("rec", {**base_item, "rk": ("a.esp", 0x800, b"WEAP"), "type": "WEAP", "subs": [("EDID", [b"y\x00"])]})
        p_fwd, _ = cp.partition([item1, item2], ["A.esp"], vis)
        p_rev, _ = cp.partition([item2, item1], ["A.esp"], vis)
        self.assertEqual([e[1]["type"] for e in p_fwd[0]], [e[1]["type"] for e in p_rev[0]])

        # CE-14 residual: non-merging FORWARD_A replacement runs BEFORE B_PURE_ADDITION merge so addition is preserved
        # Build 4 plugins: Skyrim.esm (base), AddMod.esp (B_PURE_ADDITION), ReplMod.esp (FORWARD_A), WinMod.esp (winner)
        def kw_rec(kws):
            subs = [_edid("Arm")]
            if kws:
                subs.append(sub("KSIZ", struct.pack("<I", len(kws))))
                subs.append(sub("KWDA", b"".join(struct.pack("<I", k) for k in kws)))
            return [group("ARMO", record("ARMO", 0x800, subs))]

        put(self.game / "Data/Skyrim.esm", plugin_bytes(kw_rec([0x900])))
        put(self.mo2 / "mods/AddMod/AddMod.esp", plugin_bytes(kw_rec([0x900, 0x901]), masters=["Skyrim.esm"]))
        put(self.mo2 / "mods/ReplMod/ReplMod.esp", plugin_bytes(kw_rec([0x900, 0x902]), masters=["Skyrim.esm"]))
        put(self.mo2 / "mods/WinMod/WinMod.esp", plugin_bytes(kw_rec([0x900, 0x903]), masters=["Skyrim.esm"]))
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("+WinMod\n+ReplMod\n+AddMod\n", encoding="utf-8")
        order = ["Skyrim.esm", "AddMod.esp", "ReplMod.esp", "WinMod.esp"]
        vis_m = modops.plugin_paths(self.mo2, self.game, ["AddMod", "ReplMod", "WinMod"])
        analysis = cp.analyse(order, vis_m, set(), lambda _p: set())
        meta, positions = analysis["meta"], analysis["positions"]
        for it in meta.values():
            it["masters_set"] = frozenset(m.casefold() for m in it["masters"])
        plan = {
            "rk": ("skyrim.esm", 0x800, b"ARMO"),
            "winner": "winmod.esp",
            "later_gen": [],
            "forwards": [
                {"sub": "KWDA", "loser": "addmod.esp", "base": "skyrim.esm", "class": cp.R.FORWARD_A, "reason": "B_PURE_ADDITION", "tags": []},
                {"sub": "KWDA", "loser": "replmod.esp", "base": "skyrim.esm", "class": cp.R.FORWARD_A, "reason": "ONE_SIDED", "tags": []},
            ],
        }
        with cp.Reader(meta) as reader:
            built = cp.build_record(plan, reader, meta, cp.type_lookup(meta), positions)
        kw_ids = [f.key[1] for t, parts in built["subs"] if t == "KWDA" for f in parts]
        self.assertEqual({0x900, 0x901, 0x902}, set(kw_ids))

        # CE-16: multi-tier vanilla FormID in LVLI handles BOTH Relev addition AND Delev removal ([1, 5] -> [1, 10])
        def lvli_rec(entries):
            subs = [_edid("List1"), sub("LVLD", b"\x00"), sub("LVLF", b"\x00"), sub("LLCT", bytes([len(entries)]))]
            for lvl, form, cnt in entries:
                subs.append(sub("LVLO", struct.pack("<H2xIH2x", lvl, form, cnt)))
            return [group("LVLI", record("LVLI", 0x810, subs))]

        put(self.game / "Data/Skyrim.esm", plugin_bytes(lvli_rec([(1, 0x900, 1), (5, 0x900, 2)])))
        put(self.mo2 / "mods/RelevA/RelevA.esp", plugin_bytes(lvli_rec([(1, 0x900, 1), (10, 0x900, 3)]), masters=["Skyrim.esm"]))
        put(self.mo2 / "mods/WinB/WinB.esp", plugin_bytes(lvli_rec([(1, 0x900, 1), (5, 0x900, 2)]), masters=["Skyrim.esm"]))
        vis_l = modops.plugin_paths(self.mo2, self.game, ["RelevA", "WinB"])
        res_l = cp.run(["Skyrim.esm", "RelevA.esp", "WinB.esp"], vis_l, set(), lambda p: {"Relev", "Delev"} if p == "releva.esp" else set())
        lv_entries = [(e[0][1], e[1], e[2]) for e in res_l["items"][0][1]["entries"]]
        self.assertEqual([(0x900, 1, 1), (0x900, 10, 3)], lv_entries)

    def test_exact_tool_triggers_loot_grass_c1_and_bsa_precedence(self):
        # 1. LOOT reuse: post-sort cache hit (zero redundant rerun) AND inactive plugin byte-change invalidation
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        put(self.game / "Data/Skyrim.esm", plugin_bytes([]))
        put(self.mo2 / "mods/M1/ActiveA.esp", plugin_bytes([], masters=["Skyrim.esm"]))
        put(self.mo2 / "mods/M2/ActiveB.esp", plugin_bytes([], masters=["Skyrim.esm"]))
        put(self.mo2 / "mods/M3/Inactive.esp", plugin_bytes([], masters=["Skyrim.esm"]))
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+M3\n+M2\n+M1\n")
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n*ActiveB.esp\n*ActiveA.esp\nInactive.esp\n")
        modops.write_text(self.ctx.profile_dir / "loadorder.txt", "Skyrim.esm\nActiveB.esp\nActiveA.esp\nInactive.esp\n")
        reused0, state0 = st.loot_reuse(self.ctx)
        self.assertIsNone(reused0)
        # Simulate LOOT sorting ActiveA before ActiveB
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "# Generated by Dragon Break Workshop\n*Skyrim.esm\n*ActiveA.esp\n*ActiveB.esp\nInactive.esp\n")
        modops.write_text(self.ctx.profile_dir / "loadorder.txt", "Skyrim.esm\nActiveA.esp\nActiveB.esp\nInactive.esp\n")
        st.loot_remember(self.ctx, state0, {"status": "PASS", "completion_evidence": "loadorder_sha256_changed"})
        # Already-sorted profile MUST hit loot_reuse with zero redundant run!
        reused_post, _ = st.loot_reuse(self.ctx)
        self.assertIsNotNone(reused_post)
        self.assertEqual("PASS", reused_post["status"])
        # Mutating Inactive.esp MUST invalidate loot_reuse!
        put(self.mo2 / "mods/M3/Inactive.esp", plugin_bytes([group("MISC", record("MISC", 0x800, [_edid("X")]))], masters=["Skyrim.esm"]))
        reused_mut, _ = st.loot_reuse(self.ctx)
        self.assertIsNone(reused_mut)

        # 2. Grass precache: execute=False never calls restore_stale_overrides; <PluginStem>.ini [Grass] changes fingerprint
        grass_cat = {
            "entries": [],
            "grass_generator": {
                "backend": "fasterngio", "worlds": ["all"], "reject": "cpu",
                "placement": "vanilla", "seasons": "auto", "empty_cells": "write", "output_mod": "Grass Cache",
            },
        }
        put(self.ctx.catalogue, json.dumps(grass_cat))
        with mock.patch("modops_worldqa.restore_stale_overrides", side_effect=AssertionError("read-only check mutated disk")):
            res_ro = st.grass_precache(self.ctx, execute=False)
        self.assertEqual("NEEDS_PRECACHE", res_ro["status"])
        cfg = st._grass_config(self.ctx)
        put(self.mo2 / "mods/M1/ActiveA.ini", b"[Grass]\niMinGrassSize=40\n")
        fp1, _, _ = st._grass_inputs(self.ctx, cfg, start=None)
        put(self.mo2 / "mods/M1/ActiveA.ini", b"[Grass]\niMinGrassSize=60\n")
        fp2, _, _ = st._grass_inputs(self.ctx, cfg, start=None)
        self.assertNotEqual(fp1, fp2)
        # Grass Cache modlist publication skips comments/separators inside top generated block and includes Pandora/BodySlide
        live_shaped = (
            "+ModOps - CHT Lstring Repair\n"
            "# Generated by Dragon Break Workshop\n"
            "-13 Generated_separator\n"
            "+ModOps - Face Forward\n"
            "+ModOps - CHT Fill\n"
            "+DynDOLOD Output - E115\n"
            "+Pandora Output\n"
            "+BodySlide Output\n"
            "+OrdinaryMod\n"
        ).encode("utf-8")
        pub_lines = st._grass_insert_modlist(live_shaped).splitlines()
        self.assertEqual(pub_lines.index("+BodySlide Output") + 1, pub_lines.index("+Grass Cache"))
        self.assertLess(pub_lines.index("+Grass Cache"), pub_lines.index("+OrdinaryMod"))
        self.assertEqual("+Grass Cache\n# Owner order\n", st._grass_insert_modlist(b"# Owner order\n"))

        # 3. C1 stale: catches display change & removed DLL without st_ctime false positive
        ultra = next(p for p in json.loads((modops.ROOT / "config/c1-presets.json").read_text(encoding="utf-8"))["presets"] if p["name"] == "ultra")
        dll = put(self.mo2 / "mods/M1/SKSE/Plugins/CommunityShaders.dll", b"cs-v1")
        hw_doc = {"gpu": {"vendor_id": 1, "device_id": 2, "vram_bytes": 32}, "display": {"width": 3840, "height": 2160, "refresh_hz": 120}}
        hw_path = put(self.ctx.profile_dir / "modops-hardware-report.json", json.dumps(hw_doc))
        c1_doc = {
            "status": "PASS", "card": [1, 2, 32], "display": [3840, 2160, 120],
            "render_dlls": st._render_dll_hashes(self.ctx), "winner": {"preset": ultra},
        }
        c1 = put(self.ctx.profile_dir / "modops-c1.json", json.dumps(c1_doc))
        self.assertEqual("", st.c1_stale(self.ctx))
        # Change display resolution -> stale!
        put(hw_path, json.dumps({"gpu": {"vendor_id": 1, "device_id": 2, "vram_bytes": 32}, "display": {"width": 2560, "height": 1440, "refresh_hz": 120}}))
        self.assertIn("display resolution", st.c1_stale(self.ctx))
        put(hw_path, json.dumps({"gpu": {"vendor_id": 1, "device_id": 2, "vram_bytes": 32}, "display": {"width": 3840, "height": 2160, "refresh_hz": 120}}))
        # Remove DLL -> stale!
        dll.unlink()
        self.assertIn("CommunityShaders.dll changed", st.c1_stale(self.ctx))
        # Legacy receipt (no render_dlls) uses mtime only, not ctime
        put(dll, b"cs-v1")
        put(c1, json.dumps({"status": "PASS", "winner": {"preset": ultra}}))
        os.utime(dll, (1000, 1000))
        os.utime(c1, (2000, 2000))
        self.assertEqual("", st.c1_stale(self.ctx))

        # 4. BSA last-slot precedence (runtime_resources), finalscan _vfs_bytes, and _parser_version
        self.assertEqual(4, len(tr._parser_version()))
        put(self.ctx.profile_dir / "Skyrim.ini", b"[General]\nsLanguage=ENGLISH\n[Archive]\nsResourceArchiveList=Shared.bsa, Middle.bsa\n")
        put(self.mo2 / "mods/M1/Shared.bsa", bsa_file({"strings/test_english.strings": strings_file([(1, "FromShared")])}))
        put(self.mo2 / "mods/M1/Middle.bsa", bsa_file({"strings/test_english.strings": strings_file([(1, "FromMiddle")])}))
        put(self.mo2 / "mods/M2/Late.ini", b"[Archive]\nsResourceArchiveList=Shared.bsa\n")
        found, settings = tr.runtime_resources(self.ctx, ["M1", "M2"], ["Late.esp"])
        # Shared.bsa is re-referenced by Late.ini AFTER Middle.bsa, so Shared.bsa must load LAST and win!
        self.assertEqual(["Middle.bsa", "Shared.bsa"], [Path(a["path"]).name for a in settings["loaded_archives"]])
        self.assertEqual(strings_file([(1, "FromShared")]), found["strings/test_english.strings"][-1][1].read_bytes())

        # finalscan._vfs_bytes uses loaded_archives order rather than arbitrary left-pane order
        sc = SimpleNamespace(ctx=self.ctx, enabled=["M1", "M2"], winners={}, runtime=settings)
        self.assertEqual(strings_file([(1, "FromShared")]), fs._vfs_bytes(sc, "strings/test_english.strings"))
        # Fallback mode deduplicates shadowed same-filename BSAs
        put(self.mo2 / "mods/LowBsa/Same.bsa", bsa_file({"interface/only_low.txt": b"stale"}))
        put(self.mo2 / "mods/HighBsa/Same.bsa", bsa_file({"interface/other.txt": b"high"}))
        sc_fb = SimpleNamespace(ctx=self.ctx, enabled=["LowBsa", "HighBsa"], winners={}, runtime={})
        self.assertIsNone(fs._vfs_bytes(sc_fb, "interface/only_low.txt", include_game_bsa=False))
        self.assertEqual(b"high", fs._vfs_bytes(sc_fb, "interface/other.txt", include_game_bsa=False))

        # 5. modops_rules: unloaded orphan .bsa does NOT trigger pgpatcher; pending() tracks ~fact lang and handles absent tool-inputs json
        put(self.mo2 / "mods/M1/Orphan.bsa", bsa_file({"meshes/orphan.nif": b"1"}))
        pg_before = rules.inputs(self.ctx, "pgpatcher")
        self.assertNotIn("orphan.bsa", pg_before)
        put(self.mo2 / "mods/M1/Orphan.bsa", bsa_file({"meshes/orphan.nif": b"2"}))
        self.assertEqual(pg_before, rules.inputs(self.ctx, "pgpatcher"))
        # Once Orphan.esp is active, Orphan.bsa IS loaded and tracked
        put(self.mo2 / "mods/M1/Orphan.esp", plugin_bytes([], masters=["Skyrim.esm"]))
        (self.ctx.profile_dir / "plugins.txt").write_text("*Skyrim.esm\n*ActiveA.esp\n*ActiveB.esp\n*Orphan.esp\n", encoding="utf-8")
        self.assertIn("orphan.bsa", rules.inputs(self.ctx, "pgpatcher"))

        # pending() catches ~fact lang change AND avoids spurious rerun when tool-inputs/final_scan.json is absent
        scan_fp, _ = rules.decide(self.ctx, "final_scan", None, lang="zh")
        put(self.ctx.profile_dir / "modops-finalscan.json", json.dumps({"ok": True, "input_fingerprint": scan_fp}))
        rules.mark(self.ctx)
        self.assertNotIn("final_scan", rules.pending(self.ctx))
        # Deleting tool-inputs/final_scan.json must NOT trigger a spurious rerun when lang matches
        ti_file = self.ctx.mo2 / "modops/tool-inputs/final-scan.json"
        if ti_file.is_file():
            ti_file.unlink()
        self.assertNotIn("final_scan", rules.pending(self.ctx))
        # Switching ctx.lang from zh to en MUST trigger final_scan in pending()
        self.ctx.lang = "en"
        self.assertIn("final_scan", rules.pending(self.ctx))
        self.ctx.lang = "zh"

    def test_audit_installed_masters_never_cascades_generated_output(self):
        """#47 root cause 1: stale generated-output TES4 masters blocked in pass 1 must WARN (regenerate), never strip the generated output."""
        import modops_requirements as req
        entries = [
            {"name": "Waterfalls", "kind": "nexus", "enabled": True, "tier": 1000, "plugins": ["Waterfalls.esp", "Waterfalls - SLaWF.esp"]},
            {"name": "DynDOLOD Output - E115", "kind": "generated", "enabled": True, "tier": 1000, "plugins": ["DynDOLOD.esm", "DynDOLOD.esp"]},
            {"name": "Sky Sync", "kind": "nexus", "enabled": True, "tier": 1000, "requires": ["DynDOLOD Output - E115"]},
        ]
        put(self.ctx.catalogue, json.dumps({"schema": "modops.catalogue.v1", "entries": entries}))
        put(self.mo2 / "mods/Waterfalls/Waterfalls.esp", plugin_bytes([], masters=["Skyrim.esm"]))
        put(self.mo2 / "mods/Waterfalls/Waterfalls - SLaWF.esp", plugin_bytes([], masters=["Skyrim.esm", "Landscape and Water Fixes.esp"]))
        put(self.mo2 / "mods/DynDOLOD Output - E115/DynDOLOD.esm", plugin_bytes([], masters=["Skyrim.esm"]))
        put(self.mo2 / "mods/DynDOLOD Output - E115/DynDOLOD.esp", plugin_bytes([], masters=["Skyrim.esm", "DynDOLOD.esm", "Waterfalls.esp"]))
        put(self.mo2 / "mods/Sky Sync/SKSE/Plugins/SkySync.ini", b"[Main]\n")
        report = {"schema": req.SCHEMA, "parents": [], "summary": {"satisfied": 0, "blocked": 0, "warned": 0}}
        kept = req.audit_installed_masters(self.ctx, entries, report)
        kept_names = {e["name"] for e in kept}
        # Waterfalls is blocked (missing Landscape and Water Fixes.esp), but DynDOLOD Output - E115 and Sky Sync MUST stay in entries!
        self.assertNotIn("Waterfalls", kept_names)
        self.assertIn("DynDOLOD Output - E115", kept_names)
        self.assertIn("Sky Sync", kept_names)
        e115_row = next(r for r in report["parents"] if r["name"] == "DynDOLOD Output - E115")
        self.assertEqual("REVIEW", e115_row["state"])
        self.assertEqual("WARN", e115_row["action"])

    def test_write_profile_preserves_present_lod_and_keeps_cht_fill_active(self):
        """#47 root cause 2: write_profile after face-forward must keep present/enabled LOD outputs active and ordered before CHT Fill / Face Forward."""
        entries = [
            {"name": "Auri", "kind": "nexus", "enabled": True, "tier": 1000, "plugins": ["018Auri.esp"]},
        ]
        put(self.ctx.catalogue, json.dumps({"schema": "modops.catalogue.v1", "entries": entries}))
        put(self.ctx.game / "Data/Skyrim.esm", plugin_bytes([]))
        put(self.mo2 / "mods/Auri/018Auri.esp", plugin_bytes([], masters=["Skyrim.esm"]))
        put(self.mo2 / "mods/DynDOLOD Output - E115/DynDOLOD.esm", plugin_bytes([], masters=["Skyrim.esm"]))
        put(self.mo2 / "mods/DynDOLOD Output - E115/DynDOLOD.esp", plugin_bytes([], masters=["Skyrim.esm", "DynDOLOD.esm", "018Auri.esp"]))
        put(self.mo2 / "mods/DynDOLOD Output - E115/Occlusion.esp", plugin_bytes([], masters=["Skyrim.esm", "DynDOLOD.esm"]))
        put(self.mo2 / "mods/DynDOLOD Output - E115/.modops-autogen.json", json.dumps({"schema": "modops.lod-auto.v1", "tool": "dyndolod"}))
        put(self.mo2 / "mods/ModOps - CHT Fill/ModOps - CHT Fill - 018Auri.esp",
            plugin_bytes([], masters=["Skyrim.esm", "018Auri.esp", "DynDOLOD.esp"]))
        put(self.mo2 / "mods/ModOps - CHT Fill/.modops-cht-fill.json",
            json.dumps({"schema": "modops.cht-fill-receipt.v1", "mod": "ModOps - CHT Fill", "plugins": ["ModOps - CHT Fill - 018Auri.esp"]}))
        put(self.mo2 / "mods/ModOps - Face Forward/ModOps - Face Forward.esp",
            plugin_bytes([], masters=["Skyrim.esm", "018Auri.esp", "DynDOLOD.esp", "ModOps - CHT Fill - 018Auri.esp"]))
        put(self.mo2 / "mods/ModOps - Face Forward/.modops-generate.json",
            json.dumps({"schema": "modops.face-forward-receipt.v1", "mod": "ModOps - Face Forward", "plugins": ["ModOps - Face Forward.esp"]}))
        # Simulate pre-face-forward state: go_lod enabled +DynDOLOD Output - E115, but entries lacked it (e.g. cold install or earlier filter)
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+ModOps - CHT Fill\n+DynDOLOD Output - E115\n+Auri\n")
        modops.write_text(
            self.ctx.profile_dir / "plugins.txt",
            "*Skyrim.esm\n*DynDOLOD.esm\n*018Auri.esp\n*DynDOLOD.esp\n*Occlusion.esp\n*ModOps - CHT Fill - 018Auri.esp\n",
        )
        modops.write_profile(self.ctx, entries, keep_plugin_order=True)
        masters_rep = json.loads((self.ctx.profile_dir / "modops-masters.json").read_text(encoding="utf-8"))
        self.assertEqual([], masters_rep["deactivated"])
        self.assertEqual([], masters_rep["missing_masters"])
        active = modops.active_plugins_list(self.ctx.profile_dir)
        self.assertIn("DynDOLOD.esp", active)
        self.assertIn("ModOps - CHT Fill - 018Auri.esp", active)
        self.assertIn("ModOps - Face Forward.esp", active)
        self.assertLess(active.index("DynDOLOD.esp"), active.index("ModOps - CHT Fill - 018Auri.esp"))
        self.assertLess(active.index("ModOps - CHT Fill - 018Auri.esp"), active.index("ModOps - Face Forward.esp"))

    def test_terrain_dark_custom_realm_and_orphan_underside_nif_pruning(self):
        """#71: dark custom realms allow pitch-black void tiles (still refuse purple); orphan *_underside.nif caps without LOD32 are pruned."""
        import modops_gui_run as gr
        def _run_terrain(world, tile_rgb):
            with tempfile.TemporaryDirectory() as tmp:
                for lvl in (4, 8, 16, 32):
                    put(Path(tmp) / f"textures/terrain/{world}/{world}.{lvl}.0.0.dds", b"d")
                    put(Path(tmp) / f"textures/terrain/{world}/{world}.{lvl}.0.0_n.dds", b"n")
                    put(Path(tmp) / f"meshes/terrain/{world}/{world}.{lvl}.0.0.btr", b"b")
                colours = lambda files, _tc, **_: [(tile_rgb, 40) for _ in files]
                with mock.patch.object(gr, "tile_colours", colours):
                    return gr.check_terrain(tmp, [world], "t")
        # Custom dark quest realm (e.g. GLENMORIL zrevnamirarealm): black void passes, purple still raises!
        self.assertEqual({"zrevnamirarealm": 4}, _run_terrain("zrevnamirarealm", (0, 0, 0)))
        with self.assertRaisesRegex(gr.AutogenError, "TERRAIN_BAD_COLOUR"):
            _run_terrain("zrevnamirarealm", (250, 0, 250))
        # Core vanilla worldspaces still refuse both pitch-black and purple!
        with self.assertRaisesRegex(gr.AutogenError, "TERRAIN_BAD_COLOUR"):
            _run_terrain("Tamriel", (0, 0, 0))
        with self.assertRaisesRegex(gr.AutogenError, "TERRAIN_BAD_COLOUR"):
            _run_terrain("DLC2SolstheimWorld", (0, 0, 0))

        # prune_orphan_underside_nifs removes underside caps missing LOD32 .dds while keeping ones backed by loose files or BSA
        out_dir = self.mo2 / "mods/DynDOLOD Output - E115"
        ok_nif = put(out_dir / "meshes/terrain/tamriel/tamriel_underside.nif", b"NIF\x00Textures\\Terrain\\Tamriel\\Tamriel.32.0.0.dds\x00")
        bsa_nif = put(out_dir / "meshes/terrain/bsaworld/bsaworld_underside.nif", b"NIF\x00Textures\\Terrain\\BsaWorld\\BsaWorld.32.0.0.dds\x00")
        bad_nif = put(out_dir / "meshes/terrain/zghfelixrealm/zghfelixrealm_underside.nif",
                      b"NIF\x00Textures\\Terrain\\zGHFelixRealm\\zGHFelixRealm.32.-3.-3.dds\x00")
        put(self.mo2 / "mods/xLODGen Terrain Output - E113/textures/terrain/tamriel/tamriel.32.0.0.dds", b"dds")
        put(self.ctx.game / "Data/BsaWorld.bsa", bsa_file({"textures/terrain/bsaworld/bsaworld.32.0.0.dds": b"dds"}))
        pruned = lod.prune_orphan_underside_nifs(out_dir, self.ctx)
        self.assertEqual(["meshes/terrain/zghfelixrealm/zghfelixrealm_underside.nif"], pruned)
        self.assertTrue(ok_nif.is_file())
        self.assertTrue(bsa_nif.is_file())
        self.assertFalse(bad_nif.is_file())

    def test_non_utf16_translation_txt_recovery_and_allowlists(self):
        """#79: non-UTF-16-LE *_english.txt recovers clean lower UTF-16 CHT or normalizes to UTF-16 LE BOM; Warden/Glenmoril allowlists valid."""
        # 1. Corrupted UTF-8 BOM winner over clean lower UTF-16 LE BOM CHT provider -> recovers clean UTF-16 LE BOM CHT
        rel = "interface/translations/audio overhaul skyrim_english.txt"
        base_p = put(self.mo2 / "mods/AOS/Interface/Translations/audio overhaul skyrim_english.txt",
                     b"\xff\xfe" + "$AOS_Ambience\tAmbience\r\n$AOS_Magic\tMagic Sounds\r\n".encode("utf-16-le"))
        cht_p = put(self.mo2 / "mods/FastLean/Interface/Translations/audio overhaul skyrim_english.txt",
                    b"\xff\xfe" + "$AOS_Ambience\t環境音效\r\n$AOS_Magic\t魔法音效\r\n".encode("utf-16-le"))
        bad_p = put(self.mo2 / "mods/BadCHT/Interface/Translations/audio overhaul skyrim_english.txt",
                    b"\xef\xbb\xbf" + "$AOS_Ambience\t?\xe5\x95\xa3?\r\n$AOS_Magic\t\xee\x9d\x83??\r\n".encode("utf-8", "ignore"))
        sc = SimpleNamespace(
            parsed=[], game=None,
            providers={rel: [("AOS", base_p), ("FastLean", cht_p), ("BadCHT", bad_p)]},
            winners={rel: ("BadCHT", bad_p)},
        )
        got = tr.translation_source(sc, rel, bad_p)
        self.assertTrue(got.startswith(b"\xff\xfe"))
        self.assertEqual({"$aos_ambience": "環境音效", "$aos_magic": "魔法音效"}, tr._parse_translation_txt_data(got))
        # _resource_fills emits UTF-16 LE BOM overlay even when dictionary changes nothing (raw != source.read_bytes())
        fills = tr._resource_fills(sc, {})
        self.assertTrue(any(r[0] == rel and r[2].startswith(b"\xff\xfe") for r in fills))

        # 2. Standalone UTF-8 BOM *_english.txt (no lower UTF-16 provider) normalizes to valid UTF-16 LE BOM
        rel2 = "interface/translations/solo_english.txt"
        solo_p = put(self.mo2 / "mods/Solo/Interface/Translations/solo_english.txt", b"\xef\xbb\xbf$Solo_Key\tIron Sword\r\n")
        sc2 = SimpleNamespace(parsed=[], game=None, providers={rel2: [("Solo", solo_p)]}, winners={rel2: ("Solo", solo_p)})
        got2 = tr.translation_source(sc2, rel2, solo_p)
        self.assertTrue(got2.startswith(b"\xff\xfe"))
        self.assertEqual({"$solo_key": "Iron Sword"}, tr._parse_translation_txt_data(got2))

        # 3. Allowlist integrity: 8 Warden of the Coast obgate entries + 22 Glenmoril placeholder entries
        tq = json.loads((modops.ROOT / "config/texture-qa-allowlist.json").read_text(encoding="utf-8"))
        warden = [e for e in tq["entries"] if e.get("mod") == "Warden of the Coast 1.7.5"]
        self.assertEqual(8, len(warden))
        fe = json.loads((modops.ROOT / "config/final-english-allowlist.json").read_text(encoding="utf-8"))
        glen = [e for e in fe["entries"] if str(e.get("formid", "")).startswith("glenmoril.esm:")]
        self.assertEqual(22, len(glen))

    def test_carbon_r1_dialog_stall_lod_triggers_pbr_rank_and_patch_layouts(self):
        """#110 Carbon R1 fixes: Z2P-CRIT-02B/2C, Z2P-HIGH-01, Z2P-HIGH-03, Z2P-HIGH-08, Z2P-MED-04."""
        # 1. Z2P-CRIT-02B: _dialog_dlls parses body DLLs and normalizes space-mismatched titles against skse64.log
        skse_log = (
            "plugin BakedGoods.dll (00000001 BakedGoods 01090030) loaded correctly (handle 25)\n"
            "plugin LingeringSubtitleEngineFix.dll (00000001 Lingering 00010000) loaded correctly (handle 26)\n"
            "dispatch message (0) to plugin listeners\n"
            "sending message type 0 to plugin 25\n"
        )
        put(self.ctx.ini / "SKSE/skse64.log", skse_log)
        self.assertEqual(
            ["LingeringSubtitleEngineFix.dll"],
            st._dialog_dlls(self.ctx, "Baked Goods", "LingeringSubtitleEngineFix.dll is already part of Baked Goods, please disable it."),
        )
        self.assertEqual(["BakedGoods.dll"], st._dialog_dlls(self.ctx, "Baked Goods"))

        # 2. Z2P-CRIT-02C: _data_loaded_stall catches unclosed kPostLoad (type 0..7) AND SkyLine.log stalls
        self.assertEqual({"plugin": "BakedGoods.dll", "handle": 25, "message_type": 0}, st._data_loaded_stall(skse_log))
        closed_post = skse_log + "dispatched message.\n"
        self.assertIsNone(st._data_loaded_stall(closed_post))
        self.assertEqual(
            {"plugin": "BakedGoods.dll", "handle": None, "source": "SkyLine.log"},
            st._data_loaded_stall(closed_post, "[warn] main thread busy in: BakedGoods.dll\n"),
        )

        # 3. Z2P-HIGH-01: _loot_seed excludes DynDOLOD/Occlusion; ITM WRLD swap doesn't trigger xLODGen; overwrite seasons ignored
        put(self.ctx.game / "Data/Skyrim.esm", plugin_bytes([]))
        wrld_a = plugin_bytes([group("WRLD", record("WRLD", 0x3C, [sub("EDID", b"Tamriel\x00"), sub("MHDT", b"\x01" * 16)]))], masters=["Skyrim.esm"])
        wrld_b = plugin_bytes([group("WRLD", record("WRLD", 0x3C, [sub("EDID", b"Tamriel\x00")]))], masters=["Skyrim.esm"])
        put(self.mo2 / "mods/M1/ArmorA.esl", wrld_a)
        put(self.mo2 / "mods/M2/ArmorB.esl", wrld_b)
        put(self.mo2 / "mods/LOD/DynDOLOD.esm", plugin_bytes([], masters=["Skyrim.esm"]))
        put(self.mo2 / "mods/LOD/DynDOLOD.esp", plugin_bytes([], masters=["Skyrim.esm", "DynDOLOD.esm"]))
        put(self.mo2 / "mods/LOD/Occlusion.esp", plugin_bytes([], masters=["Skyrim.esm", "DynDOLOD.esm"]))
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+LOD\n+M2\n+M1\n")
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n*DynDOLOD.esm\n*ArmorA.esl\n*ArmorB.esl\n*DynDOLOD.esp\n*Occlusion.esp\n")
        modops.write_text(self.ctx.profile_dir / "loadorder.txt", "Skyrim.esm\nDynDOLOD.esm\nArmorA.esl\nArmorB.esl\nDynDOLOD.esp\nOcclusion.esp\n")
        _, _, _, seeded = st._loot_seed(self.ctx)
        self.assertEqual(["ArmorA.esl", "ArmorB.esl"], seeded)
        xl1 = rules.inputs(self.ctx, "xlodgen")
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n*DynDOLOD.esm\n*ArmorB.esl\n*ArmorA.esl\n*DynDOLOD.esp\n*Occlusion.esp\n")
        xl2 = rules.inputs(self.ctx, "xlodgen")
        self.assertEqual(xl1["~plugin order"], xl2["~plugin order"])
        # overwrite/seasons/serialization.ini (runtime) and mainformswap_win.ini (po3 runtime cache) are excluded from dyndolod
        put(self.mo2 / "overwrite/seasons/serialization.ini", b"[Saves]\nuLoadOrderHash=1\n")
        put(self.mo2 / "overwrite/seasons/mainformswap_win.ini", b"[Forms]\n0x1~Skyrim.esm\n")
        put(self.mo2 / "mods/M1/seasons/rules_win.ini", b"[Forms]\n0x2~Skyrim.esm\n")
        dyn_in = rules.inputs(self.ctx, "dyndolod")
        self.assertNotIn("seasons/serialization.ini", dyn_in)
        self.assertNotIn("seasons/mainformswap_win.ini", dyn_in)
        self.assertIn("seasons/rules_win.ini", dyn_in)

        # 4. Z2P-HIGH-08 + Z2P-MED-04: BSA PBR rank, >600-file .pex promotion, patch_edges modern dirs, FLST/ENCH/AMMO/MISC layouts
        bsa_pbr = self.mo2 / "mods/BSA Pack - PBR"
        put(bsa_pbr / "BSAPack.bsa", bsa_file({"textures/pbr/a.dds": b"x"}))
        self.assertGreater(ms.quality_vfs_rank("BSA Pack - PBR", root=bsa_pbr), 0.45)
        self.assertEqual(0.675, ms.quality_vfs_rank("Clutter - PBR 2K"))
        self.assertEqual(0, ms.quality_vfs_rank("TruePBR"))
        # patch_edges covers PBRNifPatcher / LightPlacer / BaseObjectSwapper / SkyPatcher
        put(self.mo2 / "mods/BaseMod/Base.esp", plugin_bytes([], masters=["Skyrim.esm"]))
        put(self.mo2 / "mods/BaseMod/PBRNifPatcher/rock.json", b"{}")
        put(self.mo2 / "mods/PatchMod/Patch.esp", plugin_bytes([], masters=["Skyrim.esm", "Base.esp"]))
        put(self.mo2 / "mods/PatchMod/PBRNifPatcher/rock.json", b'{"pbr":true}')
        self.assertIn("BaseMod", ms.patch_edges(self.mo2, ["PatchMod", "BaseMod"]).get("PatchMod", []))
        # Conflict patch LAYOUT includes FLST, ENCH, MISC (AMMO stays intentionally unsupported per test_p3_conflict_patch)
        for rtype in ("FLST", "ENCH", "MISC"):
            self.assertIn(rtype, cp.LAYOUT)
            self.assertIn(rtype, cp.ORDER)
        self.assertEqual("formlist", cp.family_of("FLST", "LNAM"))
        self.assertIsNone(cp.family_of("CELL", "LNAM"))

    def test_carbon_r1_shrink_inv_ce_live_1_2_3_grass_faststat_and_cht_cache(self):
        """#113 Carbon R1 fixes: CE-LIVE-1A/1B, CE-LIVE-2, CE-LIVE-3, F-09 grass fast-stat, F-04 CHT per-plugin cache."""
        # 1. CE-LIVE-1A: master-flagged .esl depending on DynDOLOD.esp goes to tail; DynDOLOD.esm stays before non-master Normal.esp
        names = ["Skyrim.esm", "Normal.esp", "LateMaster.esl", "DynDOLOD.esm", "DynDOLOD.esp", "AfterDyn.esl"]
        mflags = {"Skyrim.esm": True, "Normal.esp": False, "LateMaster.esl": True, "DynDOLOD.esm": True, "DynDOLOD.esp": False, "AfterDyn.esl": True}
        masters = {
            "Skyrim.esm": [], "Normal.esp": ["Skyrim.esm"], "LateMaster.esl": ["Skyrim.esm"],
            "DynDOLOD.esm": ["Skyrim.esm"], "DynDOLOD.esp": ["Skyrim.esm", "DynDOLOD.esm"],
            "AfterDyn.esl": ["Skyrim.esm", "DynDOLOD.esp"],
        }
        placed = lod.place_lod_plugins(names, lambda n: mflags[n], masters_of=lambda n: masters[n])
        self.assertLess(placed.index("DynDOLOD.esm"), placed.index("Normal.esp"))
        self.assertLess(placed.index("LateMaster.esl"), placed.index("Normal.esp"))
        self.assertLess(placed.index("DynDOLOD.esp"), placed.index("AfterDyn.esl"))
        self.assertEqual(placed, lod.place_lod_plugins(placed, lambda n: mflags[n], masters_of=lambda n: masters[n]))

        # 2. CE-LIVE-1B: lock_lod_order drops orphan non-master .esp from loadorder.txt while keeping implicit .esm intact
        prof = self.base / "ce1b-prof"
        prof.mkdir()
        (prof / "plugins.txt").write_text("*Skyrim.esm\n*A.esp\n*DynDOLOD.esm\n*DynDOLOD.esp\n", encoding="utf-8")
        (prof / "loadorder.txt").write_text("Skyrim.esm\nGhostOrphan.esp\nA.esp\nDynDOLOD.esp\nDynDOLOD.esm\n", encoding="utf-8")
        lod.lock_lod_order(prof, lambda n: n.lower().endswith(".esm"), lambda p, t: Path(p).write_text(t, encoding="utf-8"))
        pl = [l.lstrip("*") for l in (prof / "plugins.txt").read_text(encoding="utf-8").splitlines() if l.strip()]
        lo = [l.strip() for l in (prof / "loadorder.txt").read_text(encoding="utf-8").splitlines() if l.strip()]
        self.assertEqual(pl, lo)
        self.assertNotIn("GhostOrphan.esp", lo)

        # 3. CE-LIVE-2: identical WRLD stubs + disjoint exterior CELL REFRs do not trigger xlodgen, but conflicting LAND records DO
        def _grup(label, body, gtype=0):
            lbl = label if isinstance(label, bytes) else struct.pack("<I", label)
            return struct.pack("<4sI4sIII", b"GRUP", 24 + len(body), lbl, gtype, 0, 0) + body
        def _ext_esl(cell_fid, child_rec, ofst=b""):
            wb = sub("EDID", b"Tamriel\x00") + (sub("OFST", ofst) if ofst else b"")
            wrld = record("WRLD", 0x3C, [wb])
            cell = record("CELL", cell_fid, [sub("EDID", b"Ext\x00")])
            return plugin_bytes([_grup(b"WRLD", wrld + _grup(0x3C, cell + _grup(cell_fid, child_rec, 6), 1), 0)], masters=["Skyrim.esm"])
        put(self.ctx.game / "Data/Skyrim.esm", plugin_bytes([group("WRLD", record("WRLD", 0x3C, [sub("EDID", b"Tamriel\x00")]))]))
        put(self.mo2 / "mods/M/ArmorA.esl", _ext_esl(0x9001, record("REFR", 0x01000800, [sub("NAME", struct.pack("<I", 1))]), b"\x01\x02\x03\x04"))
        put(self.mo2 / "mods/M/ArmorB.esl", _ext_esl(0x9002, record("REFR", 0x01000801, [sub("NAME", struct.pack("<I", 2))])))
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+M\n")
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n*ArmorA.esl\n*ArmorB.esl\n")
        d1 = rules.digest(rules.inputs(self.ctx, "xlodgen"))
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n*ArmorB.esl\n*ArmorA.esl\n")
        d2 = rules.digest(rules.inputs(self.ctx, "xlodgen"))
        self.assertEqual(d1, d2)
        # Real LAND collision on same FormID MUST still change xlodgen digest on order swap!
        put(self.mo2 / "mods/M/LandA.esp", _ext_esl(0x9001, record("LAND", 0x00009010, [sub("VHGT", b"\x01" * 12)])))
        put(self.mo2 / "mods/M/LandB.esp", _ext_esl(0x9001, record("LAND", 0x00009010, [sub("VHGT", b"\x02" * 12)])))
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n*LandA.esp\n*LandB.esp\n")
        dl1 = rules.digest(rules.inputs(self.ctx, "xlodgen"))
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n*LandB.esp\n*LandA.esp\n")
        dl2 = rules.digest(rules.inputs(self.ctx, "xlodgen"))
        self.assertNotEqual(dl1, dl2)

        # 4. CE-LIVE-3: post-sort ModOps - CHT Fill / DynDOLOD tail plugins never invalidate loot_reuse
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n*ArmorA.esl\n*ArmorB.esl\n")
        modops.write_text(self.ctx.profile_dir / "loadorder.txt", "Skyrim.esm\nArmorA.esl\nArmorB.esl\n")
        r0, s0 = st.loot_reuse(self.ctx)
        self.assertIsNone(r0)
        st.loot_remember(self.ctx, s0, {"status": "PASS", "completion_evidence": "loadorder_sha256_changed"})
        put(self.mo2 / "mods/ModOps - CHT Fill/ModOps - CHT Fill - ArmorA.esp", plugin_bytes([], masters=["Skyrim.esm", "ArmorA.esl"]))
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+ModOps - CHT Fill\n+M\n")
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n*ArmorA.esl\n*ArmorB.esl\n*ModOps - CHT Fill - ArmorA.esp\n")
        modops.write_text(self.ctx.profile_dir / "loadorder.txt", "Skyrim.esm\nArmorA.esl\nArmorB.esl\nModOps - CHT Fill - ArmorA.esp\n")
        r1, _ = st.loot_reuse(self.ctx)
        self.assertIsNotNone(r1)
        self.assertEqual("PASS", r1["status"])
        self.assertIn("*ModOps - CHT Fill - ArmorA.esp", (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8"))

        # 5. F-09: Grass Cache ALREADY_DONE fast-stat skips _grass_files on settled unchanged cache and invalidates on drift
        gc_root = self.mo2 / "mods/Grass Cache"
        put(gc_root / "Grass/Tamrielx0000y0000.cgid", b"\x01\x00\x00\x00A")
        put(gc_root / "Grass/Tamrielx0001y0000.cgid", b"\x01\x00\x00\x00B")
        glog = "1 worldspace(s) with LAND records\nworld Tamriel (0000003C): 2 cell(s) -> out\nwrote 2 file(s), skipped 0, empty 0, failed 0, blades=0\n"
        put(gc_root / ".modops-grass.log", glog)
        gcfg = {
            "backend": "fasterngio", "output_mod": "Grass Cache", "reject": "cpu",
            "placement": "vanilla", "empty_cells": "write", "seasons": "auto", "worlds": ["all"],
        }
        put(self.ctx.catalogue, json.dumps({"entries": [], "grass_generator": gcfg}))
        put(self.mo2 / "overwrite/SKSE/Plugins/GrassControl.ini", "[GrassConfig]\nUse-grass-cache = true\n")
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+Grass Cache\n+M\n")
        fp, _, _ = st._grass_inputs(self.ctx, gcfg, None, "DUE")
        comp = st._grass_completion(gc_root / "Grass", glog, gcfg)
        grec = {"schema": "modops.grass-cache.v1", "status": "COMPLETE", "input_fingerprint": fp, "completeness": comp}
        put(gc_root / ".modops-grass.json", json.dumps(grec))
        (self.mo2 / "modops").mkdir(parents=True, exist_ok=True)
        with mock.patch.object(st, "_GRASS_FAST_MIN", 2):
            res_cold = st.grass_precache(self.ctx, execute=False)
            self.assertEqual("ALREADY_DONE", res_cold["status"])
            future_ns = (gc_root / "Grass").stat().st_mtime_ns + 120_000_000_000
            fail_gf = mock.patch.object(st, "_grass_files", side_effect=AssertionError("fast-stat should skip _grass_files"))
            with mock.patch.object(st.time, "time_ns", return_value=future_ns), fail_gf:
                res_fast = st.grass_precache(self.ctx, execute=False)
                self.assertEqual("ALREADY_DONE", res_fast["status"])
                self.assertEqual(2, res_fast["cgid_count"])
            # Adding an overwrite .cgid invalidates fast-stat immediately
            put(self.mo2 / "overwrite/Grass/Extra.cgid", b"\x01\x00\x00\x00C")
            with mock.patch.object(st.time, "time_ns", return_value=future_ns):
                self.assertEqual("NEEDS_PRECACHE", st.grass_precache(self.ctx, execute=False)["status"])
            (self.mo2 / "overwrite/Grass/Extra.cgid").unlink()

        # 6. F-04: build_cht_fill per-plugin content-addressed cache hits with 0 _fill_one calls even when unrelated strings shift gap indices
        put(self.ctx.profile_dir / "Skyrim.ini", b"[General]\nsLanguage=ENGLISH\n[Archive]\nsResourceArchiveList=\n")
        weap_a = plugin_bytes([group("WEAP", record("WEAP", 0x01000800, [sub("EDID", b"SwA\x00"), sub("FULL", b"Iron Blade\x00")]))], masters=["Skyrim.esm"])
        weap_b = plugin_bytes([group("WEAP", record("WEAP", 0x01000801, [sub("EDID", b"SwB\x00"), sub("FULL", b"Steel Axe\x00")]))], masters=["Skyrim.esm"])
        put(self.mo2 / "mods/ModA/ModA.esp", weap_a)
        put(self.mo2 / "mods/ModB/ModB.esp", weap_b)
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+ModB\n+ModA\n")
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n*ModA.esp\n*ModB.esp\n")
        modops.write_text(self.ctx.profile_dir / "loadorder.txt", "Skyrim.esm\nModA.esp\nModB.esp\n")
        out1 = tr.build_cht_fill(self.ctx, {"Iron Blade": "鐵刃", "Steel Axe": "鋼斧"}, self.base / "fill1/ModOps - CHT Fill.esp")
        self.assertEqual(2, len(out1["files"]))
        # Second build with extra unrelated dictionary entry must hit per-plugin cache for both plugins (0 _fill_one calls!)
        with mock.patch.object(tr, "_fill_one", side_effect=AssertionError("per-plugin cache missed")):
            out2 = tr.build_cht_fill(self.ctx, {"Iron Blade": "鐵刃", "Steel Axe": "鋼斧", "Unrelated Bow": "無關弓"}, self.base / "fill2/ModOps - CHT Fill.esp")
        self.assertEqual(2, len(out2["files"]))
        self.assertEqual(out1["strings"], out2["strings"])
        # Changing ModA's translation invalidates ONLY ModA (1 _fill_one call, ModB stays cached!)
        seen_calls = []
        real_fill_one = tr._fill_one
        def spy_fill_one(plugin, *a, **kw):
            seen_calls.append(plugin["name"])
            return real_fill_one(plugin, *a, **kw)
        with mock.patch.object(tr, "_fill_one", side_effect=spy_fill_one):
            out3 = tr.build_cht_fill(self.ctx, {"Iron Blade": "精鐵長刃", "Steel Axe": "鋼斧"}, self.base / "fill3/ModOps - CHT Fill.esp")
        self.assertEqual(["ModA.esp"], seen_calls)
        self.assertEqual(2, len(out3["files"]))

        # 7. R2-S-HIGH-03: inserting an unrelated early plugin must NOT bust cht-fill-cache for downstream plugins
        put(self.mo2 / "mods/EarlyMod/Early.esl", plugin_bytes([], masters=["Skyrim.esm"]))
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+ModB\n+ModA\n+EarlyMod\n")
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n*Early.esl\n*ModA.esp\n*ModB.esp\n")
        modops.write_text(self.ctx.profile_dir / "loadorder.txt", "Skyrim.esm\nEarly.esl\nModA.esp\nModB.esp\n")
        with mock.patch.object(tr, "_fill_one", side_effect=AssertionError("early insert busted cht-fill-cache")):
            out4 = tr.build_cht_fill(self.ctx, {"Iron Blade": "精鐵長刃", "Steel Axe": "鋼斧"}, self.base / "fill4/ModOps - CHT Fill.esp")
        self.assertEqual(2, len(out4["files"]))

        # 8. R2-S-HIGH-01: LOD_MASTER_HOIST detected + lock_lod_order prunes third-party .esl/.esm orphans while keeping implicit masters
        hoist_probs = lod.placement_problems(placed, lambda n: mflags[n], masters_of=lambda n: masters[n])
        self.assertTrue(any(p.startswith("LOD_MASTER_HOIST:") for p in hoist_probs), hoist_probs)
        prof2 = self.base / "ce2b-prof"
        prof2.mkdir()
        (prof2 / "plugins.txt").write_text("*Skyrim.esm\n*A.esp\n*DynDOLOD.esm\n*DynDOLOD.esp\n", encoding="utf-8")
        (prof2 / "loadorder.txt").write_text(
            "Skyrim.esm\nUpdate.esm\nccBGSSSE001-Fish.esm\nGhostOrphan.esl\nGhostOrphan.esm\nA.esp\nDynDOLOD.esp\nDynDOLOD.esm\n",
            encoding="utf-8",
        )
        lod.lock_lod_order(prof2, lambda n: n.lower().endswith((".esm", ".esl")), lambda p, t: Path(p).write_text(t, encoding="utf-8"))
        lo2 = [l.strip() for l in (prof2 / "loadorder.txt").read_text(encoding="utf-8").splitlines() if l.strip()]
        self.assertNotIn("GhostOrphan.esl", lo2)
        self.assertNotIn("GhostOrphan.esm", lo2)
        self.assertIn("Update.esm", lo2)
        self.assertIn("ccBGSSSE001-Fish.esm", lo2)

        # 9. R2-HIGH-04: LOOT ignores SKSE DLLs not referenced by masterlist.yaml; RACE layout & spells family; ESL overflow shard
        ml_path = self.mo2 / "modops/loot-data/Skyrim Special Edition/masterlist.yaml"
        put(ml_path, "plugins:\n  - name: 'Skyrim.esm'\n    req:\n      - 'skse/plugins/Referenced.dll'\n")
        put(self.mo2 / "mods/ModA/SKSE/Plugins/Unreferenced.dll", b"v1")
        put(self.mo2 / "mods/ModA/SKSE/Plugins/Referenced.dll", b"r1")
        l_in1 = rules.inputs(self.ctx, "loot")
        self.assertNotIn("skse/plugins/unreferenced.dll", l_in1)
        self.assertIn("skse/plugins/referenced.dll", l_in1)
        put(self.mo2 / "mods/ModA/SKSE/Plugins/Unreferenced.dll", b"v2")
        self.assertEqual(l_in1, rules.inputs(self.ctx, "loot"))
        ml_path.unlink()
        self.assertIn("RACE", cp.LAYOUT)
        self.assertIn("RACE", cp.ORDER)
        self.assertEqual("spells", cp.family_of("RACE", "SPLO"))
        self.assertEqual("keywords", cp.family_of("RACE", "KWDA"))

        # 10. #163: CS 2.x tune() sets Disable at Boot.UnifiedWater=True on Vicn/mega-worldspace profiles while leaving vanilla untouched
        put(self.mo2 / "mods/Eng/SKSE/Plugins/EngineFixes.toml", "[Memory]\n")
        put(self.mo2 / "mods/Eng/SKSE/Plugins/SSEDisplayTweaks.ini", "[Render]\nFramerateLimit=60\n")
        cs_p = put(self.mo2 / "mods/CS/SKSE/Plugins/CommunityShaders/SettingsUser.json",
                   json.dumps({"Version": "2-1-2-0", "Upscaling": {}, "Disable at Boot": {"UnifiedWater": False}}))
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+CS\n+Eng\n")
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n*Vigilant.esm\n")
        st.tune(self.ctx, hardware={"gpu": "NVIDIA GeForce RTX 5090", "vram_mib": 32768, "refresh_hz": 240, "vrr": True})
        self.assertIs(True, json.loads(cs_p.read_text(encoding="utf-8"))["Disable at Boot"]["UnifiedWater"])
        # #168.1: second tune() must emit zero bogus True->False / False->True round-trip diffs on UnifiedWater
        t2 = st.tune(self.ctx, hardware={"gpu": "NVIDIA GeForce RTX 5090", "vram_mib": 32768, "refresh_hz": 240, "vrr": True})
        cs_row = next(f for f in t2["files"] if f["path"] == str(cs_p))
        uw_rows = [e for e in cs_row["settings"] if e["section"] == "Disable at Boot" and e["key"] == "UnifiedWater"]
        self.assertEqual([{"section": "Disable at Boot", "key": "UnifiedWater", "old": True, "new": True}], uw_rows)
        self.assertFalse(cs_row["changed"])
        self.assertEqual([], [c for c in t2["changes"] if c.get("key") == "UnifiedWater"])

    def test_w36_9_owner_terms_unarmed_retry_and_inventory_toast_retry(self):
        """#168.2-4: '艾德拉' accepted for Aedra/Aedric, unarmed retries once after settle, inventory waits 3s and retries text_overlap once."""
        import modops_combat_qa as cq
        import modops_owner_terms as ot
        import modops_uiqa as uiqa
        from test_t20_qa import FakeNative, FakeSender
        from test_t8a_combat_qa import Clock, World, rows

        # #168.2: '艾德拉' accepted by both aedra and aedric rules
        rules_ot = ot.load_rules()
        self.assertEqual([], ot.missing_forms("those who call themselves Aedra", "那群自稱艾德拉之輩", rules_ot))
        self.assertEqual([], ot.missing_forms("Aedric artifacts", "艾德拉神器", rules_ot))

        # #168.3 + #172.2: combat_weapon_unarmed settles + retries once, and settle_input tolerates 6.5s BFCO recovery lag
        clock, shots = Clock(), []
        world = World(clock)
        real_req = world.request
        unarmed_n, lag_until = [0], [None]
        def flaky_req(cmd, guard=None, timeout=6.0):
            if cmd == "combat_weapon_unarmed":
                unarmed_n[0] += 1
                if unarmed_n[0] == 1:
                    world.calls.append(cmd)
                    return dict(world.s, ok=True, command=cmd)
            r = real_req(cmd, guard=guard, timeout=timeout)
            if cmd == "combat_weapon_1h" and lag_until[0] is None:
                lag_until[0] = clock.t + 6.5
            if lag_until[0] is not None and clock.t < lag_until[0]:
                r = dict(r, attack_state=1)
            return r
        world.request = flaky_req
        res_c = cq.run_combat(
            world, world, capture=lambda l: shots.append(l) or {"path": l + ".png"},
            health_check=lambda: None, window_state=lambda: {"hung": False}, clock=clock.monotonic, sleep=clock.sleep,
        )
        self.assertEqual(("PASS", "PASS", 2), (rows(res_c)["unarmed"]["status"], rows(res_c)["power_attack"]["status"], unarmed_n[0]))

        # #172.1a: deferred mode closes InventoryMenu (unpausing Skyrim), sleeps 6.0s, and reopens for inventory-recheck
        s1, n1, sleeps1, deferred1 = FakeSender(), FakeNative(), [], []
        s1.native = n1
        uiqa.run_ui_checks(
            s1, n1, lambda l: {"path": f"x/{l}.png"}, judge=lambda *a, **k: {"status": "PASS", "answer": {"choice": "x", "confidence": 0.99}},
            health_check=lambda: False, sleep=sleeps1.append, phase="menus", deferred_checks=deferred1,
        )
        self.assertIn(6.0, sleeps1)
        self.assertGreaterEqual(s1.keys.count("I"), 2)

        # #172.1b: synchronous mode waits 6.0s unpaused and retries inventory once when text_overlap fails both initial shots
        s2, n2, sleeps2, inv_shots = FakeSender(), FakeNative(), [], [0]
        s2.native = n2
        def cap2(l):
            if l == "ui-inventory":
                inv_shots[0] += 1
            return {"path": f"x/{l}-{inv_shots[0]}.png"}
        def judge2(path, prompt, choices, expected, **kw):
            if expected == "screen_ok" and "ui-inventory" in path and path.endswith("-1.png"):
                return {"status": "FAIL", "reason": "VISION_WRONG_CHOICE", "answer": {"choice": "text_overlap", "confidence": 0.95}}
            return {"status": "PASS", "answer": {"choice": expected, "confidence": 0.98}}
        res_u = uiqa.run_ui_checks(s2, n2, cap2, judge=judge2, health_check=lambda: False, sleep=sleeps2.append, phase="menus")
        self.assertEqual("PASS", res_u["status"])
        self.assertEqual(2, inv_shots[0])
        self.assertGreaterEqual(sleeps2.count(6.0), 3)

    def test_w36_21_dialogue_letterbox_clip_hud_repair_and_rtx5090_lux_lighting(self):
        """#215+#218: DialogueMoreNPCInfo letterbox auto-repair, pixel clip/crush gates, and flagship RTX 5090 + Lux CS tuning."""
        import struct
        import zlib
        import modops_mcm as mcm
        import modops_uiqa as uiqa

        def write_png(path, w, h, rgb_fn):
            def chunk(tag, data):
                return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
            rows = bytearray()
            for y in range(h):
                rows.append(0)
                for x in range(w):
                    rows.extend(rgb_fn(x, y))
            raw = (b"\x89PNG\r\n\x1a\n"
                   + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                   + chunk(b"IDAT", zlib.compress(bytes(rows)))
                   + chunk(b"IEND", b""))
            path.write_bytes(raw)
            return path

        # 1. Static HUD/letterbox auto-repair: AlternateConversationCamera bLetterBox=1 + HandtoHand.esp -> iPosY=430, bHandToHand=true
        put(self.mo2 / "mods/ACC/SKSE/Plugins/AlternateConversationCamera.ini", "[Settings]\nbLetterBox=1\nuLetterBoxThickness=175\n")
        put(self.mo2 / "mods/DMNI/SKSE/Plugins/DialogueMoreNPCInfo.ini",
            "[General]\niToggleButton = 34\n[Window]\niPosX = 405\niPosY = 320\niScaleX = 100\niScaleY = 100\n[Mods]\nbHandToHand = false\n")
        put(self.mo2 / "mods/H2H/HandtoHand.esp", plugin_bytes([], masters=["Skyrim.esm"]))
        put(self.mo2 / "mods/BadHUD/MCM/Settings/TrueHUD.ini", "[PlayerWidget]\nfPlayerWidgetX = 1.5\n")
        (self.mo2 / "mods/ModOps - MCM Presets").mkdir(parents=True, exist_ok=True)
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+ModOps - MCM Presets\n+ACC\n+DMNI\n+H2H\n+BadHUD\n")
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n*HandtoHand.esp\n")
        audit = mcm.apply_runtime_settings(self.ctx, cpu_cores=8, ram_gb=32)
        dmni_out = (self.mo2 / "mods/ModOps - MCM Presets/SKSE/Plugins/DialogueMoreNPCInfo.ini").read_text(encoding="utf-8")
        self.assertIn("iPosY=430", dmni_out.replace(" ", ""))
        self.assertIn("bHandToHand=true", dmni_out.replace(" ", ""))
        self.assertTrue(any("TrueHUD.ini" in w for w in audit["hud_coord_warnings"]), audit["hud_coord_warnings"])
        self.assertFalse(any("DialogueMoreNPCInfo.ini" in w for w in audit["hud_coord_warnings"]))

        # 2. Deterministic letterbox-clip pixel gate catches clipped multi-column UI card & ignores 2 background 3D posts
        clipped = write_png(
            self.base / "dlg-clipped.png", 320, 200,
            lambda x, y: (0, 0, 0) if (y < 20 or y >= 180) else (
                (190, 190, 190) if (20 <= y < 75 and (200 <= x <= 235 or 245 <= x <= 300)) else (45, 50, 45)
            ),
        )
        two_posts = write_png(
            self.base / "dlg-posts.png", 320, 200,
            lambda x, y: (0, 0, 0) if (y < 20 or y >= 180) else ((120, 110, 100) if (130 <= y < 180 and 150 <= x <= 210) else (45, 50, 45)),
        )
        clean = write_png(
            self.base / "dlg-clean.png", 320, 200,
            lambda x, y: (0, 0, 0) if (y < 20 or y >= 180) else (
                (190, 190, 190) if (35 <= y < 90 and (200 <= x <= 235 or 245 <= x <= 300)) else (45, 50, 45)
            ),
        )
        v_clip = uiqa.ui_verdict({"path": str(clipped)}, "dialogue", judge=lambda *a, **k: {"status": "PASS"})
        self.assertEqual(("FAIL", "WIDGET_CLIPPED_BY_LETTERBOX"), (v_clip["status"], v_clip["reason"]))
        self.assertFalse(uiqa._letterbox_widget_clip({"path": str(two_posts)}))
        self.assertFalse(uiqa._letterbox_widget_clip({"path": str(clean)}))

        # 3. Deterministic interior shadow-crush gate catches crushed black dungeon & passes lit interior
        dark_int = write_png(self.base / "int-dark.png", 320, 200, lambda x, y: (4, 4, 4))
        lit_int = write_png(self.base / "int-lit.png", 320, 200, lambda x, y: (70, 65, 60))
        mh_dark = uiqa.mod_health_verdict({"path": str(dark_int)}, context="dungeon", judge=lambda *a, **k: {"status": "PASS"})
        self.assertEqual(("FAIL", "INTERIOR_TOO_DARK"), (mh_dark["status"], mh_dark["reason"]))
        self.assertIsNone(uiqa.interior_shadow_crush({"path": str(lit_int)}))

        # 4. RTX 5090 (32 GB VRAM) + CS 2.x + Lux.esp gets flagship ceiling + interior anti-crush lighting with 0 re-tune diff
        put(self.mo2 / "mods/Eng/SKSE/Plugins/EngineFixes.toml", "[Memory]\n")
        put(self.mo2 / "mods/Eng/SKSE/Plugins/SSEDisplayTweaks.ini", "[Render]\nFramerateLimit=60\n")
        cs_p = put(self.mo2 / "mods/CS/SKSE/Plugins/CommunityShaders/SettingsUser.json",
                   json.dumps({"Version": "2-1-2-0", "Upscaling": {}, "Disable at Boot": {}}))
        put(self.mo2 / "mods/Lux/Lux.esp", plugin_bytes([], masters=["Skyrim.esm"]))
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+CS\n+Eng\n+Lux\n")
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n*Lux.esp\n")
        hw5090 = {"gpu": "NVIDIA GeForce RTX 5090", "vram_mib": 32768, "refresh_hz": 240, "vrr": True}
        put(self.ctx.profile_dir / "modops-hardware-report.json", json.dumps({"gpu": {"vram_bytes": 32 << 30}}))
        st.tune(self.ctx, hardware=hw5090)
        cs_d = json.loads(cs_p.read_text(encoding="utf-8"))
        self.assertIs(True, cs_d["Light Limit Fix"]["EnableLocalShadows"])
        self.assertEqual(4, cs_d["Screen Space Shadows"]["SampleCount"])
        self.assertEqual((8, 10, 0), (cs_d["Screen Space GI"]["NumSlices"], cs_d["Screen Space GI"]["NumSteps"], cs_d["Screen Space GI"]["ResolutionMode"]))
        self.assertEqual(0, cs_d["Image Based Lighting"]["DisableInInteriors"])
        self.assertEqual(1.35, cs_d["Screen Space GI"]["GIStrength"])
        self.assertEqual(1.25, cs_d["Linear Lighting"]["ambientMult"])
        t2 = st.tune(self.ctx, hardware=hw5090)
        cs_row = next(f for f in t2["files"] if f["path"] == str(cs_p))
        self.assertFalse(cs_row["changed"])

        # 5. W36.23: PreSSEDisplayTweaks.dll's +3-byte UTF-8 BOM rewrite must not bust rules.inputs() or fastpath.install_digests(),
        # while a real INI value edit must still invalidate both.
        import modops_fastpath as fp
        sdt = put(self.mo2 / "mods/Eng/SKSE/Plugins/SSEDisplayTweaks.ini", b"[Render]\nFramerateLimit=235\n")
        sdt_c = put(self.mo2 / "mods/Eng/SKSE/Plugins/SSEDisplayTweaks_Custom.ini", b"[HAVOK]\nEnabled=true\n")
        in1_loot, in1_fp = rules.inputs(self.ctx, "loot"), fp.install_digests(self.ctx)
        sdt.write_bytes(b"\xef\xbb\xbf[Render]\nFramerateLimit=235\n")
        sdt_c.write_bytes(b"\xef\xbb\xbf[HAVOK]\nEnabled=true\n")
        self.assertEqual(in1_loot, rules.inputs(self.ctx, "loot"))
        self.assertEqual(in1_fp, fp.install_digests(self.ctx))
        sdt.write_bytes(b"\xef\xbb\xbf[Render]\nFramerateLimit=120\n")
        self.assertNotEqual(in1_loot, rules.inputs(self.ctx, "loot"))
        self.assertNotEqual(in1_fp, fp.install_digests(self.ctx))

        # 6. W36.24: Convenient Reading.ini root overlay lifts fBookDistance 87 -> 110.0000, preserves siblings, and cleans up when absent
        put(self.mo2 / "mods/ConvRead/Convenient Reading.ini",
            "[Interface]\nfBookDistance=87.0000\nfNoteDistance=77.0000\n[ConvenientReading]\nbHideBookBG=true\n")
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+ModOps - MCM Presets\n+ConvRead\n")
        mcm.apply_runtime_settings(self.ctx, cpu_cores=8, ram_gb=32)
        cr_out = self.mo2 / "mods/ModOps - MCM Presets/Convenient Reading.ini"
        self.assertTrue(cr_out.is_file())
        cr_txt = cr_out.read_text(encoding="utf-8").replace(" ", "")
        self.assertIn("fBookDistance=110.0000", cr_txt)
        self.assertIn("fNoteDistance=77.0000", cr_txt)
        self.assertIn("bHideBookBG=true", cr_txt)
        self.assertEqual("PASS", mcm.verify_runtime_settings(self.ctx, cpu_cores=8, ram_gb=32)["status"])
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+ModOps - MCM Presets\n")
        mcm.apply_runtime_settings(self.ctx, cpu_cores=8, ram_gb=32)
        self.assertFalse(cr_out.is_file())

    def test_v1102_screen_candidate_quality_hardening_traps_and_positives(self):
        """v1102: screen_candidate_quality blocks 5 live 4000->5000 dry-run trap classes while preserving legitimate positives."""
        import modops_sources as src
        cat3 = "3 Textures: landscape, architecture, clutter"
        existing = [
            {"name": "Vanilla PBR AIO 1.33.1", "enabled": True, "category": cat3},
            {"name": "Tomato's Whiterun PBR", "enabled": True, "category": cat3},
            {"name": "NORDIC UI - Interface Overhaul", "enabled": True, "category": "2 UI, HUD, QoL"},
            {"name": "BFCO - Attack Behavior Framework 3.100.11", "enabled": True, "category": "7 Animation, combat, movement (OAR/BFCO-compatible)"},
            {"name": "Open Animation Replacer", "enabled": True, "category": "7 Animation, combat, movement (OAR/BFCO-compatible)"},
            {"name": "Wyrmstooth 1.20.3", "enabled": True, "category": "9 Quests, new lands, dungeons, followers"},
            {"name": "Unslaad SE", "enabled": True, "category": "9 Quests, new lands, dungeons, followers"},
            {"name": "Project ja-Kha'jay- Khajiit NPC Diversity Overhaul 4.08.1", "enabled": True, "category": "6 NPC and creature appearance, AI, behaviour"},
        ]
        # 1. Visual downgrade traps blocked on 4K or PBR stack, allowed on 1K without PBR
        for nm in ("The FPS Mod", "Insignificant Object Remover", "Shadow Remover", "No Grass", "Skyrim Ultra Performance Downscale"):
            with self.subTest(trap="VISUAL_DOWNGRADE", name=nm):
                self.assertEqual("VISUAL_DOWNGRADE", src.screen_candidate_quality({"name": nm}, existing, texture_tier="4K"))
                self.assertEqual("VISUAL_DOWNGRADE", src.screen_candidate_quality({"name": nm}, [], texture_tier="4K", has_pbr_stack=False))
                self.assertEqual("VISUAL_DOWNGRADE", src.screen_candidate_quality({"name": nm}, [], texture_tier="2K", has_pbr_stack=True))
                self.assertIsNone(src.screen_candidate_quality({"name": nm}, [], texture_tier="1K", has_pbr_stack=False))
        # NGIO and CPU priority optimizer are NOT visual downgrades
        for ok_nm in ("No Grass In Objects NG 2.0.3", "Skyrim Priority SE AE - CPU Performance FPS Optimizer", "Vampires Cast No Shadow"):
            self.assertIsNone(src.screen_candidate_quality({"name": ok_nm}, existing, texture_tier="4K"), ok_nm)

        # 2. Uninstalled major-overhaul retextures/addons omitting "patch" -> ORPHAN_PATCH
        for nm in (
            "Legacy of the Dragonborn Cleaned Textures",
            "LOTD PBR Odds and Ends",
            "SkyTEST - Better sheep",
            "The Men of Winter - Salt and Wind",
            "Project ja-Kha'jay - RDO Addon",
            "Beyond Skyrim - Bruma Cleaned Textures",
            "Beyond Skyrim - Bruma PBR",
            "Bijin Family - Salt and Wind Textures SE",
            "RS Children - Salt and Wind",
        ):
            with self.subTest(trap="ORPHAN_PATCH", name=nm):
                self.assertEqual("ORPHAN_PATCH", src.screen_candidate_quality({"name": nm}, existing, texture_tier="4K"))
        # Positive: addons/retextures for INSTALLED overhauls (Wyrmstooth, Unslaad) and Project ja-Kha'jay + RDO when both installed pass
        for ok_nm in ("Wyrmstooth - PBR", "Unslaad - NPC Overhaul"):
            self.assertIsNone(src.screen_candidate_quality({"name": ok_nm}, existing, texture_tier="4K"), ok_nm)
        with_rdo = [*existing, {"name": "Relationship Dialogue Overhaul - RDO SE Final", "enabled": True}]
        self.assertIsNone(src.screen_candidate_quality({"name": "Project ja-Kha'jay - RDO Addon"}, with_rdo, texture_tier="4K"))

        # 3. Non-PBR landscape/city/architecture overhauls when PBR stack is active -> SHADOWED_BY_PBR
        for nm in ("Pfuscher's mods - AIO", "Riton Solitude", "Ancient AF Windhelm", "Tomato's Wood 4k", "Custom Solitude Architecture Overhaul 4K"):
            with self.subTest(trap="SHADOWED_BY_PBR", name=nm):
                self.assertEqual("SHADOWED_BY_PBR", src.screen_candidate_quality({"name": nm, "category": cat3}, existing, texture_tier="4K"))
        # Positive: real 4K PBR mods pass
        for ok_nm in ("Riton's PBR fort dawnguard", "Ancient AF Windhelm Complex Material and PBR", "Tomato's Solitude Remastered - PBR-CPM 4K"):
            self.assertIsNone(src.screen_candidate_quality({"name": ok_nm, "category": cat3}, existing, texture_tier="4K"), ok_nm)

        # 4. UI/menu replacers conflicting with active Nordic UI -> UI_CONFLICT
        for nm in ("Dark's Menu Replacers", "Dear Diary", "Dear Diary Dark Mode", "Untarnished UI"):
            with self.subTest(trap="UI_CONFLICT", name=nm):
                self.assertEqual("UI_CONFLICT", src.screen_candidate_quality({"name": nm, "category": "2 UI, HUD, QoL"}, existing, texture_tier="4K"))
                self.assertIsNone(src.screen_candidate_quality({"name": nm, "category": "2 UI, HUD, QoL"}, [], texture_tier="4K"))
        # Positive: Nordic UI patches and Dear Diary Keywords pass
        for ok_nm in ("Dear Diary - Nordic UI Patch", "Custom Skills Menu NORDIC UI Patch", "SkyUI Weapons Pack SE_Dear Diary Keywords"):
            self.assertIsNone(src.screen_candidate_quality({"name": ok_nm, "category": "2 UI, HUD, QoL"}, existing, texture_tier="4K"), ok_nm)

        # 5. MCO/ADXP/SkySA/DMCO-only picked file_name when BFCO is active -> INCOMPATIBLE_ANIMATION
        for cand in (
            {"name": "Elden Sword Definitive (MCO | BFCO)", "file_name": "Elden Sword Definitive (MCO - SCAR)"},
            {"name": "MCO | BFCO ER LightGreatswords Complete", "file_name": "MCO LightGreatswords Complete"},
            {"name": "Nioh Spear (MCO | BFCO)", "file_name": "ADXP Nioh Spear"},
            {"name": "For Honor Sword (MCO | BFCO)", "file_name": "For Honor (SkySA)"},
        ):
            with self.subTest(trap="INCOMPATIBLE_ANIMATION", file_name=cand["file_name"]):
                self.assertEqual("INCOMPATIBLE_ANIMATION", src.screen_candidate_quality(cand, existing, texture_tier="4K"))
        # Positive: real BFCO / OAR picked files pass
        for cand in (
            {"name": "Elden Sword Definitive (MCO | BFCO)", "file_name": "Elden Sword Definitive - BFCO Version"},
            {"name": "BFCO - elden rim moveset collection", "file_name": "BFCO elden rim (MCO Annotations)"},
            {"name": "Katana Moveset (MCO | BFCO)", "file_name": "Katana Moveset OAR MCO"},
            {"name": "Elden Sword Definitive (MCO | BFCO)", "file_name": ""},
        ):
            self.assertIsNone(src.screen_candidate_quality(cand, existing, texture_tier="4K"), cand)

        # 6. Adversarial counterexamples: single-word head wildcards, standalone mods, flora/props, Audio Music-UI, Footprints No Grass
        ex_wild = [*existing, {"name": "Skyrim - A Mountainous Experience", "enabled": True}]
        self.assertEqual("ORPHAN_PATCH", src.screen_candidate_quality({"name": "Botox of Skyrim - Patch Hub - NPC Overhaul"}, ex_wild, texture_tier="4K"))
        for ok_cand in (
            {"name": "Rigmor of Bruma"},
            {"name": "Remove Default Outfit - RDO"},
            {"name": "Realistic Water Two SE (RWT)"},
            {"name": "Edmond's SkyTEST - Realistic Animals and Predators - Lite"},
            {"name": "Better Wine Labels - Vanilla and Legacy of the Dragonborn", "file_name": "Vanilla Version"},
            {"name": "Wiseman303's Flora Fixes for Bruma and Wyrmstooth SE", "file_name": "Wiseman303's Flora Fixes for Wyrmstooth"},
            {"name": "EEKs Mountain Flowers SSE", "category": cat3},
            {"name": "My Road Signs are Beautiful", "category": cat3},
            {"name": "Glorious Solitude Door Replacer SE", "category": cat3},
            {"name": "Tomato's Whiterun", "nexus_category": "PBR", "category": cat3},
            {"name": "Phoenix Legacy - Epic Music-UI Overhaul -", "category": "10 Audio, music, immersion", "nexus_category": "Audio"},
            {"name": "Footprints - The Soul Cairn", "file_name": "Footprints - The Soul Cairn - No Grass"},
        ):
            self.assertIsNone(src.screen_candidate_quality(ok_cand, ex_wild, texture_tier="4K"), ok_cand)


if __name__ == "__main__":
    unittest.main()
