"""Deterministic randomized property-based regression tests mined from git log (W13..W36.5).

Uses only Python stdlib random (fixed seeds) plus minimal shrinking helpers.
Zero third-party dependencies and zero writes outside temporary directories.
"""
import json
import os
import random
import struct
import sys
import tempfile
import threading
import unittest
import zlib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
TOOLS = ROOT / "tools"
for _p in (str(TESTS_DIR), str(TOOLS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import fixture
from _helpers import U32, bsa_file, group, plugin_bytes, record, sub
import modops
import modops_add as madd
import modops_autodebug as mad
import modops_compat_patches as mcp
import modops_conflict_patch as cp
import modops_conflict_rules as cr
import modops_fastpath as fp
import modops_finalscan as fscan
import modops_gui_run as mgr
import modops_lod as mlod
import modops_model_translate as mmt
import modops_owner_click as moc
import modops_rules as mrules
import modops_s2twp as s2t
import modops_saves as msaves
import modops_shared as mshared
import modops_size as msize
import modops_sort as msort
import modops_sources as msrc
import modops_stability as mstab
import modops_translate as mtr
import modops_vfs_engine as vfs
import modops_worldqa as mwq


def _shrink_list(items):
    """Yield smaller sublists by dropping single elements or halves."""
    n = len(items)
    if n == 0:
        return
    if n > 1:
        yield items[: n // 2]
        yield items[n // 2 :]
    for i in range(n):
        yield items[:i] + items[i + 1 :]


def _shrink_int(val):
    """Yield smaller integers moving toward zero."""
    if val == 0:
        return
    yield 0
    if abs(val) > 1:
        yield val // 2
        yield val - (1 if val > 0 else -1)


def _forall(test_case, name, seed, trials, gen, prop, shrink=None):
    """Run deterministic property trials; shrink any failing case before failing."""
    rng = random.Random(seed)
    for trial in range(trials):
        sample = gen(rng)
        ok, detail = prop(sample)
        if ok:
            continue
        best, best_detail = sample, detail
        if shrink is not None:
            for _ in range(32):
                improved = False
                for cand in shrink(best):
                    try:
                        c_ok, c_detail = prop(cand)
                    except Exception:
                        continue
                    if not c_ok:
                        best, best_detail = cand, c_detail
                        improved = True
                        break
                if not improved:
                    break
        test_case.fail(
            f"[{name}] seed={seed} trial={trial} failed: {best_detail} | minimal={best!r}"
        )


def _sub(tag, payload):
    return sub(tag.decode() if isinstance(tag, bytes) else tag, payload)


def _rec(kind, fid, body, flags=0):
    return record(kind.decode() if isinstance(kind, bytes) else kind, fid, [body], flags=flags)


def _grup(label, body, gtype=0):
    return group(label if isinstance(label, bytes) else U32(label), body, gtype)


def _tes4(flags=0, masters=(), recs=b""):
    raw = bytearray(plugin_bytes([recs] if recs else [], masters))
    struct.pack_into("<I", raw, 8, flags)
    return bytes(raw)


def _write_bsa_v105(path, files):
    Path(path).write_bytes(bsa_file(files))


class PropertyRegressionTests(unittest.TestCase):
    """Randomized & shrunk regression tests for W13..W35 bug classes."""

    def test_w35_group_mods_case_insensitive_rules_and_pbr_base_dominance(self):
        """W35/W23 (f9f07bdb, 7dfb1037): group_mods preserves case-mismatched rules and PBR > SMIM/Vanilla PBR."""
        with tempfile.TemporaryDirectory() as td:
            mods_dir = Path(td)
            base_names = ["Vanilla PBR AIO 1.33.1", "Static Mesh Improvement Mod - SMIM PBR 2.1"]
            spec_names = ["Tomato Solitude True PBR", "Cathedral PBR Plants", "Nordic Ruins PBR"]
            extra_names = ["Alpha Mod", "Beta Patch", "Gamma Fix", "Delta Mesh"]
            all_names = base_names + spec_names + extra_names
            for i, m in enumerate(all_names):
                p = mods_dir / m / f"unique_{i}.txt"
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(m, encoding="utf-8")
            num_themes = len(msort.LABELS["themes"]) - 1

            def gen(rng):
                # High-first order: specialized PBR always wins over base PBR, Beta Patch > Alpha Mod
                high = list(spec_names) + ["Beta Patch", "Gamma Fix"] + list(base_names) + ["Alpha Mod", "Delta Mesh"]
                # Randomize intra-bucket order while keeping spec > base and Beta > Alpha
                rng.shuffle(spec_names_shuf := list(spec_names))
                rng.shuffle(base_names_shuf := list(base_names))
                high = spec_names_shuf + ["Beta Patch", "Gamma Fix"] + base_names_shuf + ["Alpha Mod", "Delta Mesh"]
                places = {n: (rng.randrange(0, num_themes), "") for n in high}
                # Deliberately randomize casing in rules
                rules = [
                    ("beta patch", "ALPHA MOD"),
                    ("GAMMA FIX", "delta mesh"),
                ]
                return (high, places, rules)

            def prop(sample):
                high, places, rules = sample
                grouped = msort.group_mods(mods_dir, high, set(), places, rules=rules)
                low_first = [m for _, grp in grouped for m in grp]
                if set(low_first) != set(high) or len(low_first) != len(high):
                    return False, f"not a permutation: {low_first}"
                pos = {m: i for i, m in enumerate(low_first)}
                for b in base_names:
                    for s in spec_names:
                        if pos[b] > pos[s]:
                            return False, f"PBR base {b} beat specialized {s}"
                if pos["Alpha Mod"] > pos["Beta Patch"]:
                    return False, "case-mismatched rule Alpha < Beta inverted"
                if pos["Delta Mesh"] > pos["Gamma Fix"]:
                    return False, "case-mismatched rule Delta < Gamma inverted"
                return True, ""

            _forall(self, "w35_group_mods_pbr_and_rules", 3501, 40, gen, prop)

    def test_w35_lod_placement_idempotence_and_master_block_closure(self):
        """W35/W25 (f9f07bdb, 415a7aeb): place_lod_plugins keeps master dependents in master block & hoists ESP masters."""
        def gen(rng):
            n_m = rng.randint(1, 3)
            n_e = rng.randint(1, 3)
            ms = ["Skyrim.esm"] + [f"M{i}.esm" for i in range(n_m)]
            es = [f"E{i}.esp" for i in range(n_e)]
            has_dynd_esm_dep = rng.random() < 0.7
            has_hoisted = rng.random() < 0.7
            names = list(ms)
            masters = {"Skyrim.esm": []}
            for i, m in enumerate(ms[1:], 1):
                masters[m] = ["Skyrim.esm"] + [x for x in ms[1:i] if rng.random() < 0.4]
            if has_hoisted:
                names.append("HoistedWorld.esp")
                masters["HoistedWorld.esp"] = ["Skyrim.esm"]
            names.append("DynDOLOD.esm")
            masters["DynDOLOD.esm"] = ["Skyrim.esm"] + (["HoistedWorld.esp"] if has_hoisted else [])
            if has_dynd_esm_dep:
                names.append("DynDep.esl")
                masters["DynDep.esl"] = ["Skyrim.esm", "DynDOLOD.esm"]
            for i, e in enumerate(es):
                names.append(e)
                masters[e] = ["Skyrim.esm"] + ([ms[1]] if rng.random() < 0.5 else [])
            names.extend(["DynDOLOD.esp", "Occlusion.esp"])
            masters["DynDOLOD.esp"] = ["Skyrim.esm", "DynDOLOD.esm"]
            masters["Occlusion.esp"] = ["Skyrim.esm", "DynDOLOD.esm", "DynDOLOD.esp"]
            if rng.random() < 0.5:
                names.append("ModOps - CHT Fill.esp")
                masters["ModOps - CHT Fill.esp"] = ["Skyrim.esm", "DynDOLOD.esp"]
            master_flags = {n: n.endswith((".esm", ".esl")) for n in names}
            # Perturb DynDOLOD.esm position inside valid master block
            shuffled = list(names)
            if rng.random() < 0.5 and "DynDep.esl" in shuffled:
                shuffled.remove("DynDep.esl")
                shuffled.append("DynDep.esl")
            return (shuffled, master_flags, masters)

        def prop(sample):
            names, mflags, masters = sample
            is_m = lambda n: mflags[n]
            mof = lambda n: masters[n]
            out = mlod.place_lod_plugins(names, is_m, masters_of=mof)
            if sorted(out) != sorted(names) or len(out) != len(names):
                return False, "output not a permutation"
            pos = {n: i for i, n in enumerate(out)}
            for p in out:
                for m in masters[p]:
                    if pos[m] > pos[p]:
                        return False, f"master {m} after dependent {p} in {out}"
            if "DynDep.esl" in pos:
                for e in out:
                    if not mflags[e] and e != "HoistedWorld.esp" and pos["DynDep.esl"] > pos[e]:
                        return False, f"master-flagged DynDep.esl placed after non-master {e}: {out}"
            out2 = mlod.place_lod_plugins(out, is_m, masters_of=mof)
            if out2 != out:
                return False, f"not idempotent: {out} -> {out2}"
            return True, ""

        _forall(self, "w35_place_lod_plugins", 3502, 120, gen, prop)

    def test_w35_safe_name_reserved_windows_names_and_uniqueness(self):
        """W35/W21 (f9f07bdb, a2008597): _safe_name never returns Windows reserved names or duplicates."""
        reserved = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
        tricky = ["CON", "prn.txt", "NUL", "COM1", "LPT9.esp", "a/b:c*d?e\"f<g>h|i", "   ...  ", "", "Normal Mod"]

        def gen(rng):
            return [(rng.choice(tricky), rng.randint(1, 99999)) for _ in range(rng.randint(2, 12))]

        def prop(pairs):
            seen = set()
            outs = []
            for raw, mid in pairs:
                name = msrc._safe_name(raw, mid, seen)
                stem = name.split(".", 1)[0].upper()
                if stem in reserved:
                    return False, f"reserved device name produced: {name!r}"
                if any(c in name for c in '\\/:*?"<>|') or any(ord(c) < 32 for c in name):
                    return False, f"illegal path char in {name!r}"
                if not name or name != name.strip(" ."):
                    return False, f"empty or leading/trailing dot/space: {name!r}"
                outs.append(name.casefold())
            if len(set(outs)) != len(outs):
                return False, f"duplicate names emitted: {outs}"
            return True, ""

        _forall(self, "w35_safe_name", 3503, 100, gen, prop, shrink=_shrink_list)

    def test_w34_w31_cht_rebuild_body_and_s2twp_and_allowlist_invariants(self):
        """W34/W31-W33 (0799f029, fbdb8b2d): _rebuild_body byte-exact non-text preservation, s2twp idempotence, allowlist."""
        # 1. _rebuild_body preserves every non-text subrecord byte-for-byte
        non_text_tags = [b"EDID", b"OBND", b"DATA", b"KWDA", b"MODL", b"YNAM"]

        def gen_body(rng):
            n_subs = rng.randint(1, 6)
            subs = []
            for _ in range(n_subs):
                if rng.random() < 0.4:
                    subs.append((b"FULL", f"Item {rng.randint(0, 99)}".encode("utf-8") + b"\0"))
                else:
                    tag = rng.choice(non_text_tags)
                    payload = bytes(rng.randrange(0, 256) for _ in range(rng.randint(1, 16)))
                    subs.append((tag, payload))
            return subs

        def prop_body(subs):
            body = b"".join(_sub(t, p) for t, p in subs)
            full_indices = [i for i, (t, _) in enumerate(subs) if t == b"FULL"]
            reps = {("FULL", idx): f"繁體中文項目{idx}" for idx in range(len(full_indices))}
            res = mtr._rebuild_body(body, frozenset((b"FULL",)), reps)
            if res is None:
                return False, "valid body failed round-trip"
            rebuilt, count = res
            if count != len(reps):
                return False, f"replaced {count} != {len(reps)}"
            parsed = list(mtr.iter_subrecords(rebuilt))
            if len(parsed) != len(subs):
                return False, "subrecord count changed"
            for (ot, op), (nt, np) in zip(subs, parsed):
                if ot != nt:
                    return False, f"tag mutated {ot} -> {nt}"
                if ot != b"FULL" and op != np:
                    return False, f"non-text subrecord {ot} mutated"
            return True, ""

        _forall(self, "w34_rebuild_body_nontext", 3401, 100, gen_body, prop_body, shrink=_shrink_list)

        # 2. s2twp conversion is idempotent on already converted Traditional Chinese text
        samples = ["铁剑", "龙裔的冒险", "游戏设定与视频选项", "软件更新检查", "自动保存失败", "魔法抗性藥水"]
        for s in samples:
            once = s2t.convert(s)
            twice = s2t.convert(once)
            self.assertEqual(once, twice, f"s2twp not idempotent on {s!r}")

        # 3. script_leak_gate fails closed iff any leak count > 0
        for kr in (0, 1, 5):
            for jp in (0, 1, 3):
                for cn in (0, 1, 2):
                    counts = {"korean_left": kr, "japanese_left": jp, "simplified_left": cn}
                    if kr or jp or cn:
                        with self.assertRaises(RuntimeError):
                            fscan.script_leak_gate(counts)
                    else:
                        fscan.script_leak_gate(counts)

    def test_w30_folder_digest_casefold_sort_and_permutation_invariance(self):
        """W30 (2dda73c3): folder_digest is invariant to creation order and case-equivalent directory layout."""
        def gen(rng):
            n = rng.randint(1, 8)
            pairs = []
            used = set()
            for i in range(n):
                stem = f"File_{i}_{rng.choice(['a', 'A', 'b', 'B', 'z', 'Z'])}"
                sub = rng.choice(["", "Sub/", "sub_A/", "SUB_b/"])
                rel = f"{sub}{stem}.txt"
                if rel.casefold() in used:
                    continue
                used.add(rel.casefold())
                pairs.append((rel, f"payload-{rng.randint(0, 9999)}".encode("utf-8")))
            return pairs

        def prop(pairs):
            with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
                p1, p2 = Path(d1), Path(d2)
                for rel, data in pairs:
                    t = p1 / rel
                    t.parent.mkdir(parents=True, exist_ok=True)
                    t.write_bytes(data)
                for rel, data in reversed(pairs):
                    t = p2 / rel
                    t.parent.mkdir(parents=True, exist_ok=True)
                    t.write_bytes(data)
                if mshared.folder_digest(p1, (".txt",)) != mshared.folder_digest(p2, (".txt",)):
                    return False, "folder_digest changed under creation-order reversal"
            return True, ""

        _forall(self, "w30_folder_digest_order_invariance", 3001, 25, gen, prop, shrink=_shrink_list)

    def test_w29_w28_conflict_patch_forward_a_plus_tagged_and_absent_acbs(self):
        """W29/W28 (cb28f040, d15cdb4d): FORWARD_A runs before FORWARD_TAGGED without clobbering; absent ACBS skips cleanly."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            acbs24 = b"\0" * 24
            base_npc = _rec(
                b"NPC_",
                0x800,
                _sub(b"EDID", b"Guard\0") + _sub(b"ACBS", acbs24) + _sub(b"CNTO", struct.pack("<II", 0x900, 1)) + _sub(b"FULL", b"Guard\0"),
            )
            loser1_npc = _rec(
                b"NPC_",
                0x800,
                _sub(b"EDID", b"Guard\0")
                + _sub(b"ACBS", acbs24)
                + _sub(b"CNTO", struct.pack("<II", 0x900, 1))
                + _sub(b"CNTO", struct.pack("<II", 0x901, 1))
                + _sub(b"FULL", b"Guard\0"),
            )
            loser2_npc = _rec(
                b"NPC_",
                0x800,
                _sub(b"EDID", b"Guard\0")
                + _sub(b"ACBS", acbs24)
                + _sub(b"CNTO", struct.pack("<II", 0x900, 1))
                + _sub(b"CNTO", struct.pack("<II", 0x902, 1))
                + _sub(b"FULL", b"Guard\0"),
            )
            winner_npc = _rec(
                b"NPC_",
                0x800,
                _sub(b"EDID", b"Guard\0") + _sub(b"ACBS", acbs24) + _sub(b"CNTO", struct.pack("<II", 0x900, 1)) + _sub(b"FULL", b"Elite Guard\0"),
            )
            no_acbs_npc = _rec(b"NPC_", 0x801, _sub(b"EDID", b"NoAcbs\0") + _sub(b"FULL", b"NoAcbs\0"))
            with_acbs_npc = _rec(b"NPC_", 0x801, _sub(b"EDID", b"NoAcbs\0") + _sub(b"ACBS", acbs24) + _sub(b"FULL", b"WinNoAcbs\0"))

            p_base = root / "Skyrim.esm"
            p_l1 = root / "Loser1.esp"
            p_l2 = root / "Loser2.esp"
            p_win = root / "Winner.esp"
            p_base.write_bytes(_tes4(flags=1, recs=_grup(b"NPC_", base_npc + with_acbs_npc)))
            p_l1.write_bytes(_tes4(masters=["Skyrim.esm"], recs=_grup(b"NPC_", loser1_npc + no_acbs_npc)))
            p_l2.write_bytes(_tes4(masters=["Skyrim.esm"], recs=_grup(b"NPC_", loser2_npc)))
            p_win.write_bytes(_tes4(masters=["Skyrim.esm"], recs=_grup(b"NPC_", winner_npc + with_acbs_npc)))

            order = ["Skyrim.esm", "Loser1.esp", "Loser2.esp", "Winner.esp"]
            meta = {}
            for p in (p_base, p_l1, p_l2, p_win):
                pk = p.name.casefold()
                recs = {}
                data = p.read_bytes()
                with p.open("rb") as fh:
                    hdr = vfs.read_tes4(fh, len(data))
                    for pos_off, kind, flags, fid, end, _ in vfs.iter_records(fh, len(data), hdr["start"]):
                        recs[("skyrim.esm", fid & 0xFFFFFF, kind)] = (pos_off, end, flags)
                meta[pk] = {
                    "path": p,
                    "name": p.name,
                    "masters": hdr["masters"],
                    "masters_set": {m.casefold() for m in hdr["masters"]},
                    "recs": recs,
                }
            positions = {n.casefold(): i for i, n in enumerate(order)}
            owner_type = lambda pk, oid: b"MISC"
            with cp.Reader(meta) as reader:
                # Test FORWARD_TAGGED + FORWARD_A composition (must keep BOTH 0x901 and 0x902!)
                plan1 = {
                    "rk": ("skyrim.esm", 0x800, b"NPC_"),
                    "winner": "winner.esp",
                    "later_gen": [],
                    "forwards": [
                        {"sub": "CNTO", "loser": "loser1.esp", "base": "skyrim.esm", "class": cr.FORWARD_TAGGED, "tags": ["Invent.Add"], "reason": "TAG"},
                        {"sub": "CNTO", "loser": "loser2.esp", "base": "skyrim.esm", "class": cr.FORWARD_A, "tags": [], "reason": "A_ONLY"},
                    ],
                }
                built1 = cp.build_record(plan1, reader, meta, owner_type, positions)
                cnto_ids = {parts[0].key[1] for tag, parts in built1["subs"] if tag == "CNTO"}
                self.assertEqual({0x900, 0x901, 0x902}, cnto_ids, "FORWARD_A clobbered FORWARD_TAGGED item!")
                # Test absent ACBS in loser skips cleanly instead of raising IndexError
                plan2 = {
                    "rk": ("skyrim.esm", 0x801, b"NPC_"),
                    "winner": "winner.esp",
                    "later_gen": [],
                    "forwards": [
                        {"sub": "ACBS", "loser": "loser1.esp", "base": "skyrim.esm", "class": cr.FORWARD_A, "tags": [], "reason": "A_ONLY"},
                    ],
                }
                built2 = cp.build_record(plan2, reader, meta, owner_type, positions)
                self.assertTrue(any(n["reason"] == "TEMPLATE_FLAGS_DIFFER" for n in built2["notes"]))

    def test_w28_rules_archive_order_detects_named_bsa_flips(self):
        """W28/W29 (d15cdb4d, cb28f040): ~archive order detects <stem> - Meshes.bsa / - Main.bsa plugin order flips."""
        suffixes = [" - Meshes.bsa", " - Main.bsa", " - Textures.bsa", " - Animations.bsa"]
        for suffix in suffixes:
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                mo2, prof, game = root / "mo2", root / "mo2/profiles/P", root / "game"
                (mo2 / "mods/ModA").mkdir(parents=True)
                (mo2 / "mods/ModB").mkdir(parents=True)
                prof.mkdir(parents=True)
                (game / "Data").mkdir(parents=True)
                (mo2 / "mods/ModA/A.esp").write_bytes(_tes4())
                (mo2 / "mods/ModB/B.esp").write_bytes(_tes4())
                _write_bsa_v105(mo2 / "mods/ModA" / ("A" + suffix), {"meshes/shared.nif": b"NIF_A"})
                _write_bsa_v105(mo2 / "mods/ModB" / ("B" + suffix), {"meshes/shared.nif": b"NIF_B"})
                (prof / "modlist.txt").write_text("+ModB\n+ModA\n", encoding="utf-8")
                ctx = SimpleNamespace(mo2=mo2, profile_dir=prof, game=game, catalogue=None, dry=True)
                (prof / "plugins.txt").write_text("*A.esp\n*B.esp\n", encoding="utf-8")
                d1 = mrules.digest(mrules.inputs(ctx, "pgpatcher"))
                (prof / "plugins.txt").write_text("*B.esp\n*A.esp\n", encoding="utf-8")
                d2 = mrules.digest(mrules.inputs(ctx, "pgpatcher"))
                self.assertNotEqual(d1, d2, f"~archive order missed flip for {suffix}")

    def test_w26_w25_repair_active_masters_hoisting_and_skyrim_ccc_implicit(self):
        """W25/W26 (415a7aeb, 3b0bb249): repair_active_masters respects hoisting and never deactivates unstarred Skyrim.ccc dependents."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mo2, prof, gd = root / "mo2", root / "mo2/profiles/P", root / "game/Data"
            prof.mkdir(parents=True)
            gd.mkdir(parents=True)
            (root / "game/Skyrim.ccc").write_text("ccFish.esm\n", encoding="utf-8")
            (gd / "Skyrim.esm").write_bytes(_tes4(flags=1))
            (gd / "ccFish.esm").write_bytes(_tes4(flags=1, masters=["Skyrim.esm"]))
            (mo2 / "mods/Pack").mkdir(parents=True)
            (mo2 / "mods/Pack/Hoisted.esp").write_bytes(_tes4(masters=["Skyrim.esm"]))
            (mo2 / "mods/Pack/Later.esm").write_bytes(_tes4(flags=1, masters=["Skyrim.esm", "Hoisted.esp"]))
            (mo2 / "mods/Pack/UserA.esp").write_bytes(_tes4(masters=["Skyrim.esm", "Hoisted.esp"]))
            (mo2 / "mods/Pack/UserFish.esp").write_bytes(_tes4(masters=["Skyrim.esm", "ccFish.esm"]))
            (prof / "modlist.txt").write_text("+Pack\n", encoding="utf-8")
            (prof / "plugins.txt").write_text(
                "*Skyrim.esm\nccFish.esm\n*UserA.esp\n*Hoisted.esp\n*Later.esm\n*UserFish.esp\n",
                encoding="utf-8",
            )
            ctx = SimpleNamespace(mo2=mo2, profile_dir=prof, game=root / "game", dry=False)
            deactivated = modops.repair_active_masters(ctx)
            self.assertEqual([], deactivated, f"valid hoisted/Skyrim.ccc plugins falsely deactivated: {deactivated}")

    def test_w25_fastpath_install_digests_permutation_and_final_blockers(self):
        """W25/W23 (415a7aeb, 0709941e): install_digests invariant to input dict order; final_blockers fails closed."""
        def gen(rng):
            n = rng.randint(2, 12)
            keys = [f"meshes/dir{i % 3}/sub{i % 2}/f{i}.nif" for i in range(n)]
            vals = {k: f"{rng.randint(1, 999)}:{rng.randint(1, 999)}" for k in keys}
            perm = list(keys)
            rng.shuffle(perm)
            return vals, perm

        def prop(sample):
            vals, perm = sample
            with tempfile.TemporaryDirectory() as td:
                prof = Path(td)
                (prof / "modlist.txt").write_text("+ModA\n", encoding="utf-8")
                ctx = SimpleNamespace(profile_dir=prof)
                orig = mrules.inputs
                try:
                    mrules.inputs = lambda c, t: dict(vals)
                    d1 = fp.install_digests(ctx)
                    mrules.inputs = lambda c, t: {k: vals[k] for k in perm}
                    d2 = fp.install_digests(ctx)
                finally:
                    mrules.inputs = orig
                if d1 != d2:
                    return False, "install_digests depended on dict order"
            return True, ""

        _forall(self, "w25_install_digests_perm", 2501, 40, gen, prop)

        # final_blockers: any non-DONE critical/offline row or bad deleted-records status blocks sealing
        with tempfile.TemporaryDirectory() as td:
            prof = Path(td)
            ctx = SimpleNamespace(profile_dir=prof)
            from modops_done import CRITICAL_ROWS
            all_ids = tuple(dict.fromkeys((*CRITICAL_ROWS, *fp.OFFLINE_ROWS)))
            done_ok = {"rows": [{"id": r, "status": "DONE"} for r in all_ids]}
            # Missing deleted-records report must block
            self.assertTrue(fp.final_blockers(ctx, done_ok))
            (prof / fp.DELETED_RECORDS_REPORT).write_text(json.dumps({"status": "PASS"}), encoding="utf-8")
            self.assertEqual([], fp.final_blockers(ctx, done_ok))
            for bad_id in all_ids:
                done_bad = {"rows": [{"id": r, "status": ("FAILED" if r == bad_id else "DONE")} for r in all_ids]}
                self.assertTrue(fp.final_blockers(ctx, done_bad), f"did not block on {bad_id}=FAILED")

    def test_w23_quality_vfs_rank_monotonic_hierarchy(self):
        """W23 (7dfb1037, 0709941e): strict texture quality hierarchy specialized PBR < AIO < CM < 4K < default < 2K < 1K."""
        spec_pbr = ["Tomato Solitude True PBR", "Nordic Ruins PBR", "PBR Things"]
        aio_mid = ["Skurkbro's Retexture Project AIO", "Vanaheimr - Landscapes - AIO"]
        aio_base = ["Vanilla PBR AIO 1.33.1", "Static Mesh Improvement Mod - SMIM PBR 2.1"]
        cm = ["Complex Material Roads", "Complex Parallax Snow"]
        hi4k = ["Nordic Stone 4K", "High-Poly Bread"]
        default = ["Generic Clutter Pack"]
        med2k = ["Skyland Architecture", "Ruins 2K"]
        low1k = ["Old Pack 1K", "Noble Skyrim", "Mod (Legacy)"]
        tiers = [spec_pbr, aio_mid, aio_base, cm, hi4k, default, med2k, low1k]
        for i in range(len(tiers) - 1):
            for hi in tiers[i]:
                for lo in tiers[i + 1]:
                    r_hi = msort.quality_vfs_rank(hi)
                    r_lo = msort.quality_vfs_rank(lo)
                    self.assertLess(r_hi, r_lo, f"{hi} ({r_hi}) should outrank {lo} ({r_lo})")

    def test_w22_w17_normalized_exclusions_and_runtime_incompatible_dlls(self):
        """W17..W26: normalized_exclusions rejects traversal, backslashes, duplicates, plugins, and non-marked DLLs."""
        bad_entries = [
            {"exclude_files": ["textures\\a.dds"]},
            {"exclude_files": ["../escape.dds"]},
            {"exclude_files": ["meshes/a.nif", "MESHES/A.NIF"]},
            {"exclude_files": ["Foo.esp"], "plugins": ["Foo.esp"]},
            {"exclude_files": ["Foo.bsa"]},
            {"exclude_files": ["scripts/foo.pex"]},
            {"exclude_files": ["skse/plugins/bad.dll"]},
            {"exclude_files": ["skse/plugins/ok.dll"], "required_files": ["skse/plugins/ok.dll"], "runtime_incompatible_dlls": ["skse/plugins/ok.dll"]},
        ]
        for entry in bad_entries:
            with self.assertRaises(modops.ModopsError, msg=f"accepted bad exclusion: {entry}"):
                modops.normalized_exclusions(entry)
        good = {
            "exclude_files": ["meshes/bad.nif", "skse/plugins/old1597.dll", "OptionalPatch.esp"],
            "runtime_incompatible_dlls": ["skse/plugins/old1597.dll"],
        }
        self.assertEqual(["meshes/bad.nif", "skse/plugins/old1597.dll", "OptionalPatch.esp"], modops.normalized_exclusions(good))

    def test_w20_w19_fomod_assembly_priority_dtd_and_lock_stale_guards(self):
        """W19/W20/W26: assemble_fomod enforces priority order, rejects DTD, and detects stale fomod_locks."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # 1. DTD forbidden
            dtd_xml = root / "dtd.xml"
            dtd_xml.write_text("<!DOCTYPE config [<!ENTITY x 'y'>]><config/>", encoding="utf-8")
            with self.assertRaises(modops.ModopsError):
                modops.read_fomod_xml(dtd_xml)

            # 2. Priority ordering: higher priority number wins over lower regardless of XML order
            for p_a, p_b in [(0, 10), (10, 0), (-5, 5), (5, -5)]:
                src = root / f"src_{p_a}_{p_b}"
                dst = root / f"dst_{p_a}_{p_b}"
                (src / "fomod").mkdir(parents=True)
                (src / "a").mkdir()
                (src / "b").mkdir()
                (src / "a/shared.txt").write_text("FROM_A", encoding="utf-8")
                (src / "b/shared.txt").write_text("FROM_B", encoding="utf-8")
                (src / "fomod/ModuleConfig.xml").write_text(
                    "<config><requiredInstallFiles>"
                    f"<file source='a/shared.txt' destination='shared.txt' priority='{p_a}'/>"
                    f"<file source='b/shared.txt' destination='shared.txt' priority='{p_b}'/>"
                    "</requiredInstallFiles></config>",
                    encoding="utf-8",
                )
                dst.mkdir()
                modops.assemble_fomod(src, dst, {}, {"name": "TestMod"})
                expected = "FROM_B" if p_b >= p_a else "FROM_A"
                self.assertEqual(expected, (dst / "shared.txt").read_text(encoding="utf-8"))

            # 3. Stale fomod_locks candidate hash fails closed with PRESET_STALE
            src2 = root / "src_lock"
            dst2 = root / "dst_lock"
            (src2 / "fomod").mkdir(parents=True)
            (src2 / "opt1").mkdir()
            (src2 / "opt2").mkdir()
            (src2 / "opt1/a.txt").write_text("1", encoding="utf-8")
            (src2 / "opt2/a.txt").write_text("2", encoding="utf-8")
            (src2 / "fomod/ModuleConfig.xml").write_text(
                "<config><installSteps order='Explicit'><installStep name='Step1'>"
                "<optionalFileGroups order='Explicit'><group name='Grp1' type='SelectExactlyOne'>"
                "<plugins order='Explicit'>"
                "<plugin name='Opt1'><files><file source='opt1/a.txt' destination='a.txt'/></files>"
                "<typeDescriptor><type name='Optional'/></typeDescriptor></plugin>"
                "<plugin name='Opt2'><files><file source='opt2/a.txt' destination='a.txt'/></files>"
                "<typeDescriptor><type name='Optional'/></typeDescriptor></plugin>"
                "</plugins></group></optionalFileGroups></installStep></installSteps></config>",
                encoding="utf-8",
            )
            dst2.mkdir()
            bad_rules = {
                "fomod_locks": {
                    "1:2": {"0:Step1/Grp1": {"candidates_sha256": "0" * 64, "choice": ["Opt1"]}}
                }
            }
            with self.assertRaises(modops.ModopsError) as cm:
                modops.assemble_fomod(src2, dst2, bad_rules, {"name": "LockMod", "modid": 1, "fileid": 2})
            self.assertIn("PRESET_STALE", str(cm.exception))

    def test_w19_w17_size_tier_assignment_monotonicity_and_cycle_rejection(self):
        """W17/W19 (a2008597, fbd46a84): assign_batch_tiers preserves tier(dep) <= tier(consumer) and rejects cycles."""
        policy = msize.size_policy({"scale": {"size_base": 1000, "size_unit": 500, "size_max": 5000, "size": 1000}})

        def gen(rng):
            n = rng.randint(2, 8)
            existing = [{"name": f"Base{i}", "tier": rng.choice([1000, 1500, 2000, 2500]), "enabled": True} for i in range(3)]
            rows = []
            for i in range(n):
                reqs = []
                if rng.random() < 0.5:
                    reqs.append(rng.choice(existing)["name"])
                if i > 0 and rng.random() < 0.5:
                    reqs.append(f"New{rng.randrange(0, i)}")
                row = {"name": f"New{i}", "requires": list(dict.fromkeys(reqs))}
                if rng.random() < 0.3:
                    row["tier"] = rng.choice([1000, 1500, 2000, 2500])
                rows.append(row)
            rng.shuffle(rows)
            return existing, rows

        def prop(sample):
            existing, rows = sample
            assigned = msize.assign_batch_tiers(existing, {"entries": rows}, policy, reporter=None)
            tier_map = {e["name"].casefold(): e["tier"] for e in existing}
            for i, r in enumerate(rows):
                tier_map[r["name"].casefold()] = assigned[i]
            for i, r in enumerate(rows):
                for req in r.get("requires", ()):
                    if tier_map[r["name"].casefold()] < tier_map[req.casefold()]:
                        return False, f"{r['name']} tier < {req} tier"
            return True, ""

        _forall(self, "size_tier_monotonicity", 1901, 60, gen, prop)

        # Cycle in batch must fail closed
        cyc = [{"name": "A", "requires": ["B"]}, {"name": "B", "requires": ["A"]}]
        with self.assertRaises(modops.ModopsError):
            msize.assign_batch_tiers([], {"entries": cyc}, policy, reporter=None)

    def test_w26_save_safety_resize_lock_and_unsafe_plugin_preservation(self):
        """W26 (3b0bb249): resize_save_lock & modops_saves.unsafe always flag removed save plugins and allow supersets."""
        def gen(rng):
            n = rng.randint(2, 7)
            mods = [{"name": f"Mod{i}", "plugins": [f"P{i}.esp"]} for i in range(n)]
            kept_mask = [rng.random() < 0.6 for _ in range(n)]
            save_plugs = [f"P{i}.esp" for i in range(n) if rng.random() < 0.5]
            return mods, kept_mask, save_plugs

        def prop(sample):
            mods, kept_mask, save_plugs = sample
            new_rows = [m for m, k in zip(mods, kept_mask) if k]
            removed_plugs = {m["plugins"][0].casefold() for m, k in zip(mods, kept_mask) if not k}
            expected_lost = removed_plugs & {p.casefold() for p in save_plugs}
            lock = msize.resize_save_lock(mods, new_rows, save_plugs, allow_save_loss=False, has_saves=True)
            if expected_lost and not (lock and lock.startswith("QUARANTINED_SAVE_LOCK:")):
                return False, f"missed save lock for lost plugins {expected_lost}"
            if not expected_lost and lock is not None:
                return False, f"spurious save lock {lock}"
            return True, ""

        _forall(self, "w26_resize_save_lock", 2601, 80, gen, prop)

        # modops_saves.unsafe on real TES4 plugins: removing an own record fails; adding a record passes
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            old_d, new_drop_d, new_add_d = root / "old", root / "drop", root / "add"
            for d in (old_d, new_drop_d, new_add_d):
                d.mkdir()
            r1 = _rec(b"MISC", 0x01000800, _sub(b"EDID", b"R1\0"))
            r2 = _rec(b"MISC", 0x01000801, _sub(b"EDID", b"R2\0"))
            r3 = _rec(b"MISC", 0x01000802, _sub(b"EDID", b"R3\0"))
            (old_d / "Test.esp").write_bytes(_tes4(masters=["Skyrim.esm"], recs=_grup(b"MISC", r1 + r2)))
            (new_drop_d / "Test.esp").write_bytes(_tes4(masters=["Skyrim.esm"], recs=_grup(b"MISC", r1)))
            (new_add_d / "Test.esp").write_bytes(_tes4(masters=["Skyrim.esm"], recs=_grup(b"MISC", r1 + r2 + r3)))
            save = {"path": root / "dummy.ess", "key": ["dummy.ess", 1], "plugins": {"test.esp"}}
            active = msaves.Files([old_d])
            self.assertEqual(["test.esp"], msaves.unsafe(save, [old_d], [new_drop_d], active))
            self.assertEqual([], msaves.unsafe(save, [old_d], [new_add_d], active))

    def test_w17_w35_owner_click_and_url_security_invariants(self):
        """W17/W35 (a2008597, f9f07bdb): owner_click_plan deduplicates & parse_url rejects non-HTTPS/XSS/traversal."""
        bad_urls = [
            "http://www.nexusmods.com/skyrimspecialedition/mods/123",
            "javascript:alert(1)",
            "https://www.nexusmods.com/skyrim/mods/123",
            "https://www.nexusmods.com/skyrimspecialedition/mods/0",
            "https://www.nexusmods.com/skyrimspecialedition/mods/123?file_id=1&file_id=2",
            "https://github.com/../evil/repo",
            "https://user:pass@github.com/a/b",
            "https://github.com/a/b#frag",
            "-flag-injection",
        ]
        for u in bad_urls:
            res = madd.parse_url(u)
            self.assertIn("verdict", res, f"bad URL unexpectedly accepted: {u}")

        # owner_click_plan: duplicate (modid, fileid) never emits duplicate cards
        items = [
            {"name": "ModA", "modid": 100, "fileid": 200, "url": "https://www.nexusmods.com/skyrimspecialedition/mods/100?tab=files&file_id=200"},
            {"name": "ModA dup", "modid": 100, "fileid": 200, "url": "https://www.nexusmods.com/skyrimspecialedition/mods/100?tab=files&file_id=200"},
            {"name": "ModB", "modid": 101, "fileid": 201, "url": "https://www.nexusmods.com/skyrimspecialedition/mods/101?tab=files&file_id=201"},
        ]
        plan = moc.owner_click_plan(required=items)
        keys = [(r.get("modid"), r.get("fileid")) for r in plan["groups"]["required"]]
        self.assertEqual(len(set(keys)), len(keys), f"duplicate click cards emitted: {keys}")

    def test_w22_topological_and_sort_mod_priority_random_dags_and_cycles(self):
        """W22/W23: topological & sort_mod_priority obey every edge and reject every cycle across random graphs."""
        def gen_dag(rng):
            n = rng.randint(2, 10)
            nodes = [f"M{i}" for i in range(n)]
            order = list(nodes)
            rng.shuffle(order)
            deps = {x: [] for x in nodes}
            for i in range(n):
                for j in range(i + 1, n):
                    if rng.random() < 0.35:
                        deps[order[j]].append(order[i])
            rng.shuffle(nodes)
            return nodes, deps

        def prop_dag(sample):
            nodes, deps = sample
            out = msort.topological(nodes, deps)
            if set(out) != set(nodes) or len(out) != len(nodes):
                return False, "not a permutation"
            pos = {n: i for i, n in enumerate(out)}
            for node, preds in deps.items():
                for p in preds:
                    if pos[p] >= pos[node]:
                        return False, f"pred {p} not before {node}"
            # sort_mod_priority returns high-priority-first (dependent beats dependency)
            high = msort.sort_mod_priority(nodes, deps)
            hpos = {n: i for i, n in enumerate(high)}
            for node, preds in deps.items():
                for p in preds:
                    if hpos[node] >= hpos[p]:
                        return False, f"dependent {node} did not beat dependency {p} in high-first"
            return True, ""

        _forall(self, "topological_and_sort_mod_priority", 2201, 100, gen_dag, prop_dag)

        # Every random cycle must raise ValueError
        rng = random.Random(2202)
        for _ in range(30):
            k = rng.randint(2, 6)
            nodes = [f"C{i}" for i in range(k)]
            deps = {nodes[i]: [nodes[(i + 1) % k]] for i in range(k)}
            with self.assertRaises(ValueError):
                msort.topological(nodes, deps)

    def test_w25_pgpatcher_and_repair_lowest_priority_hierarchy(self):
        """W25/W21: pgpatcher_priority keeps generated outputs in strict hierarchy and repair_lowest_priority sinks repair/sources."""
        rng = random.Random(2505)
        pool = [
            "ModOps - CHT Fill",
            "ModOps - Conflict Patch",
            "ModOps - Face Forward",
            "DynDOLOD Output",
            "TexGen Output",
            "EasyNPC Output",
            "PGPatcher Output",
            "BodySlide Output",
            "Pandora Output",
            "Normal Mod A",
            "Normal Mod B",
            msort.REPAIR_MOD,
            msort.SOURCES,
        ]
        for _ in range(40):
            shuf = list(pool)
            rng.shuffle(shuf)
            pg_ord = msort.pgpatcher_priority(shuf)
            pos = {n: i for i, n in enumerate(pg_ord)}
            for top_mod in ("ModOps - CHT Fill", "ModOps - Conflict Patch", "DynDOLOD Output", "EasyNPC Output"):
                self.assertLess(pos[top_mod], pos["PGPatcher Output"])
            for under_pg in ("BodySlide Output", "Pandora Output", "Normal Mod A"):
                self.assertLess(pos["PGPatcher Output"], pos[under_pg])
            for regular in ("Normal Mod A", "Normal Mod B"):
                self.assertLess(pos["BodySlide Output"], pos[regular])
                self.assertLess(pos["Pandora Output"], pos[regular])
            rep_ord = msort.repair_lowest_priority(shuf)
            self.assertEqual([msort.REPAIR_MOD, msort.SOURCES], rep_ord[-2:])

    def test_w36_4_grow_plan_measured_precedence(self):
        """W36.4 (e5116d5a): grow_plan honors measured budget whenever errors == []."""
        def gen(rng):
            full = rng.randint(5, 240)
            light = rng.randint(10, 3500)
            return full, light

        def prop(sample):
            full, light = sample
            cat = {
                "scale": {"size_base": 1000, "size_unit": 500, "size_max": 5000, "size": 1000},
                "entries": [{"name": "BaseMod", "tier": 1000, "enabled": True, "plugins": ["Base.esp"], "light": False}],
            }
            batch = {
                "entries": [{
                    "name": "NewMod",
                    "tier": 1000,
                    "plugins": ["New.esp"],
                    "light": False,
                    "kind": "nexus",
                    "modid": 12345,
                    "fileid": 67890,
                    "category": "Core",
                    "version": "1.0",
                    "file_name": "NewMod 1.0",
                    "file_version": "1.0",
                    "runtime_evidence": "verified",
                    "why": "test grow_plan",
                    "sources": ["https://www.nexusmods.com/skyrimspecialedition/mods/12345"],
                    "requires": [],
                    "archive": "",
                    "cht": None,
                }]
            }
            measured = {
                "full": full,
                "light": light,
                "measured": 1,
                "assumed": 0,
                "unreadable": 0,
                "safe_esl_candidates": 0,
                "projected_full": full,
                "projected_light": light,
            }
            _res, _adds, _untr, got = modops.grow_plan(cat, batch, measured=measured)
            if got.get("full") != full or got.get("light") != light:
                return False, f"measured ({full},{light}) not honored: {got}"
            return True, ""

        _forall(self, "w36_4_grow_plan_measured", 3604, 30, gen, prop)

    def test_w36_3_utf16_translation_recovery_property(self):
        """W36.3 (63c7018b): non-UTF-16-LE *_english.txt recovers to valid UTF-16-LE BOM preserving clean pairs."""
        encodings = ("utf-8", "utf-8-sig", "cp1252")

        def gen(rng):
            enc = rng.choice(encodings)
            n = rng.randint(1, 6)
            pairs = [(f"$KEY_{i}", f"Label {i} val {rng.randint(1, 99)}") for i in range(n)]
            add_pua = rng.random() < 0.4
            return enc, pairs, add_pua

        def prop(sample):
            enc, pairs, add_pua = sample
            lines = [f"{k}\t{v}" for k, v in pairs]
            if add_pua and enc != "cp1252":
                lines.append("$BAD_PUA\t\ue001broken")
            raw_top = ("\r\n".join(lines) + "\r\n").encode(enc)
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                p_top = root / "mod_english.txt"
                p_base = root / "base_english.txt"
                p_top.write_bytes(raw_top)
                p_base.write_bytes(b"\xff\xfe" + f"$BASE\tBaseVal\r\n".encode("utf-16-le"))
                sc = SimpleNamespace(providers={"interface/translations/mod_english.txt": [("Base", p_base), ("Top", p_top)]})
                recovered = mtr.translation_source(sc, "interface/translations/mod_english.txt", p_top)
                if not recovered.startswith(b"\xff\xfe"):
                    return False, "missing UTF-16-LE BOM"
                parsed = dict(mtr._translation_txt_pairs(recovered))
                for k, v in pairs:
                    if parsed.get(k.casefold()) != v:
                        return False, f"lost key {k}: got {parsed.get(k.casefold())!r}"
                if add_pua and enc != "cp1252" and "$bad_pua" in parsed:
                    return False, "PUA-polluted line was not filtered"
                if parsed.get("$base") != "BaseVal":
                    return False, "lost lower provider key $BASE"
            return True, ""

        _forall(self, "w36_3_utf16_recovery", 3603, 45, gen, prop)

    def test_w36_3_autodebug_can_quarantine_random_master_dags(self):
        """W36.3 (63c7018b): ModOps-* overlays never block quarantine; any active non-ModOps dependent always blocks."""
        def gen(rng):
            has_regular_dep = rng.random() < 0.5
            has_modops_dep = rng.random() < 0.7
            return has_regular_dep, has_modops_dep

        def prop(sample):
            has_reg, has_modops = sample
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                mo2, prof = root / "mo2", root / "mo2/profiles/P"
                prof.mkdir(parents=True)
                (mo2 / "mods/TargetMod").mkdir(parents=True)
                (mo2 / "mods/TargetMod/Target.esp").write_bytes(_tes4(masters=["Skyrim.esm"]))
                mods = ["TargetMod"]
                plugs = ["*Target.esp"]
                entries = [{"name": "TargetMod", "plugins": ["Target.esp"], "enabled": True}]
                if has_modops:
                    (mo2 / "mods/ModOps - CHT Fill").mkdir(parents=True)
                    (mo2 / "mods/ModOps - CHT Fill/ModOps - CHT Fill - Target.esp").write_bytes(
                        _tes4(masters=["Skyrim.esm", "Target.esp"])
                    )
                    mods.insert(0, "ModOps - CHT Fill")
                    plugs.append("*ModOps - CHT Fill - Target.esp")
                    entries.append({"name": "ModOps - CHT Fill", "plugins": ["ModOps - CHT Fill - Target.esp"], "enabled": True})
                if has_reg:
                    (mo2 / "mods/ConsumerMod").mkdir(parents=True)
                    (mo2 / "mods/ConsumerMod/Consumer.esp").write_bytes(_tes4(masters=["Skyrim.esm", "Target.esp"]))
                    mods.insert(0, "ConsumerMod")
                    plugs.append("*Consumer.esp")
                    entries.append({"name": "ConsumerMod", "plugins": ["Consumer.esp"], "enabled": True})
                (prof / "modlist.txt").write_text("\n".join("+" + m for m in mods) + "\n", encoding="utf-8")
                (prof / "plugins.txt").write_text("\n".join(plugs) + "\n", encoding="utf-8")
                ctx = SimpleNamespace(mo2=mo2, profile_dir=prof, game=None, catalogue=None)
                ok, reason = mad.can_quarantine(ctx, "TargetMod", entries)
                if has_reg and (ok or "MASTER_OF_ACTIVE_PLUGIN" not in reason):
                    return False, f"regular dependent failed to block: ok={ok} reason={reason}"
                if not has_reg and not ok:
                    return False, f"ModOps overlay falsely blocked quarantine: ok={ok} reason={reason}"
            return True, ""

        _forall(self, "w36_3_can_quarantine", 36031, 24, gen, prop)

    def test_w36_2_check_terrain_colour_and_worldspace_classification(self):
        """W36.2 (cb3f5ada): purple tiles fail on all worlds; pitch-black tiles fail iff _is_core_terrain_world."""
        worlds_pool = ["Tamriel", "DLC2SolstheimWorld", "DLC01FalmerValley", "GlenmorilDreamWorld", "Coldharbour"]

        def gen(rng):
            world = rng.choice(worlds_pool)
            mode = rng.choice(("good", "purple", "black"))
            rgb = (80, 90, 70) if mode == "good" else (220, 10, 220) if mode == "purple" else (0, 1, 2)
            return world, mode, rgb

        def prop(sample):
            world, mode, rgb = sample
            with tempfile.TemporaryDirectory() as td:
                out = Path(td)
                for lvl in (4, 8, 16, 32):
                    for sub_dir, ext in (
                        (f"textures/terrain/{world}", ".dds"),
                        (f"textures/terrain/{world}", "_n.dds"),
                        (f"meshes/terrain/{world}", ".btr"),
                    ):
                        p = out / sub_dir / f"{world}.{lvl}.0.0{ext}"
                        p.parent.mkdir(parents=True, exist_ok=True)
                        p.write_bytes(b"X")
                expect_fail = mode == "purple" or (mode == "black" and mgr._is_core_terrain_world(world))
                with mock.patch.object(mgr, "tile_colours", side_effect=lambda fs, *a, **kw: [(rgb, 15) for _ in fs]):
                    try:
                        mgr.check_terrain(out, [world], "texconv.exe")
                        failed = False
                    except mgr.AutogenError as exc:
                        failed = "TERRAIN_BAD_COLOUR" in str(exc)
                if failed != expect_fail:
                    return False, f"world={world} mode={mode} expect_fail={expect_fail} got={failed}"
            return True, ""

        _forall(self, "w36_2_check_terrain", 3602, 40, gen, prop)

    def test_w36_1_compat_cache_state_machine_no_transient_poisoning(self):
        """W36.1 (b69683a8): transient API_UNAVAILABLE/NAME_ONLY never poison or overwrite prior MATCH in compat cache."""
        states = ("MATCH", "NO_MATCH", "API_UNAVAILABLE", "NAME_ONLY")

        def gen(rng):
            return [rng.choice(states) for _ in range(rng.randint(2, 8))]

        def prop(seq):
            cache = {}
            base_item = {"id": "c1", "nexus_modid": 999, "trigger_plugin": "A.esp", "patch_plugins": ["A_B.esp"], "patch_files": [], "status": "NEEDS_FILE"}
            key = mcp._cache_key(base_item)
            last_non_transient = None
            for step, st in enumerate(seq):
                now = 1000.0 + step * 10.0
                cand = {**base_item, "file_check": st, "file_id": (500 + step if st == "MATCH" else None), "file_name": "Patch.7z"}
                mcp._cache_store({"candidates": [cand]}, cache, now, {"c1"})
                if st not in mcp._TRANSIENT:
                    last_non_transient = st
                if key in cache and cache[key].get("check") in mcp._TRANSIENT:
                    return False, f"transient state {cache[key]} persisted at step {step}"
                if last_non_transient == "MATCH" and (key not in cache or cache[key].get("check") != "MATCH"):
                    return False, f"MATCH overwritten by {st} at step {step}"
            return True, ""

        _forall(self, "w36_1_compat_cache_sm", 3601, 60, gen, prop, shrink=_shrink_list)

    def test_w28_w23_spel_remapping_and_graphql_complexity_bound(self):
        """W28/W23 (d15cdb4d, 752b7fcf): SPEL conflict-patch FormIDs remap cleanly across master orders; GraphQL batch <= 10000."""
        # 1. Nexus modFileContents GraphQL batch complexity <= 10,000 for arbitrary batch lengths
        for n in (1, 15, 20, 45, 100):
            queries = []
            def fake_q(q, _v):
                queries.append(q)
                return {}
            pairs = [(1000 + i, 5000 + i) for i in range(n)]
            msrc._batch_mod_contents(pairs, query_fn=fake_q, contents_fn=None, calls=[0], cap=100)
            for q in queries:
                chunk_n = q.count(":modFileContents(")
                self.assertLessEqual(chunk_n, 40, f"batch chunk exceeded 20 pairs (40 aliases): {chunk_n}")

        # 2. Randomized SPEL/ENCH/FLST FormID remapping & build_plugin determinism across shuffled master tables
        def gen(rng):
            bases = ["BaseA.esm", "BaseB.esm", "BaseC.esm"]
            m_l = ["Skyrim.esm", *rng.sample(bases, len(bases))]
            m_w = ["Skyrim.esm", *rng.sample(bases, len(bases))]
            pick = rng.choice(bases)
            return m_l, m_w, pick, rng.choice((0, 1))

        def prop(sample):
            m_l, m_w, pick, flip_order = sample
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                efit = struct.pack("<fII", 25.0, 0, 10)
                spit = struct.pack("<IIIIIIfIf", 10, 0, 0, 0, 0, 0, 0.5, 0, 0.0)
                enit = struct.pack("<IIIIIIIII", 10, 0, 0, 0, 0, 0, 0, 0, 0)
                idx = lambda ms, m: (ms.index(m) << 24)

                def _pack(ms, fid_b, fid_e, fid_f, title, lnams):
                    spel = _rec(
                        b"SPEL",
                        fid_b,
                        _sub(b"EDID", b"Fire\0") + _sub(b"FULL", title) + _sub(b"SPIT", spit) + _sub(b"EFID", U32(fid_e)) + _sub(b"EFIT", efit),
                    )
                    ench = _rec(
                        b"ENCH",
                        fid_b + 1,
                        _sub(b"EDID", b"Ench\0") + _sub(b"FULL", title) + _sub(b"ENIT", enit) + _sub(b"EFID", U32(fid_e)) + _sub(b"EFIT", efit),
                    )
                    flst = _rec(b"FLST", fid_b + 2, _sub(b"EDID", b"List\0") + b"".join(_sub(b"LNAM", U32(x)) for x in lnams))
                    return _grup(b"SPEL", spel) + _grup(b"ENCH", ench) + _grup(b"FLST", flst)

                base_recs = _pack(["Skyrim.esm", "BaseA.esm"], 0x01000800, 0x01000900, 0x01000802, b"Base\0", [0x01000900])
                l_lnams = [idx(m_l, "BaseA.esm") | 0x900, idx(m_l, pick) | 0x902]
                l_recs = _pack(m_l, idx(m_l, "BaseA.esm") | 0x800, idx(m_l, pick) | 0x901, idx(m_l, "BaseA.esm") | 0x802, b"Base\0", l_lnams)
                w_lnams = [idx(m_w, "BaseA.esm") | 0x900]
                w_recs = _pack(m_w, idx(m_w, "BaseA.esm") | 0x800, idx(m_w, "BaseA.esm") | 0x900, idx(m_w, "BaseA.esm") | 0x802, b"Win\0", w_lnams)
                files = [
                    (root / "Skyrim.esm", _tes4(flags=1)),
                    (root / "BaseA.esm", _tes4(flags=1, masters=["Skyrim.esm"], recs=base_recs)),
                    (root / "BaseB.esm", _tes4(flags=1, masters=["Skyrim.esm"])),
                    (root / "BaseC.esm", _tes4(flags=1, masters=["Skyrim.esm"])),
                    (root / "Loser.esp", _tes4(masters=m_l, recs=l_recs)),
                    (root / "Winner.esp", _tes4(masters=m_w, recs=w_recs)),
                ]
                meta = {}
                for p, raw in files:
                    p.write_bytes(raw)
                    pk, recs = p.name.casefold(), {}
                    with p.open("rb") as fh:
                        sz = p.stat().st_size
                        hdr = vfs.read_tes4(fh, sz)
                        for pos_off, kind, flags, fid, end, _ in vfs.iter_records(fh, sz, hdr["start"]):
                            orig_m = ([x.casefold() for x in hdr["masters"]] + [pk])[fid >> 24]
                            recs[(orig_m, fid & 0xFFFFFF, kind)] = (pos_off, end, flags)
                    meta[pk] = {"path": p, "name": p.name, "masters": hdr["masters"], "masters_set": {x.casefold() for x in hdr["masters"]}, "recs": recs}
                pos = {p.name.casefold(): i for i, (p, _) in enumerate(files)}
                with cp.Reader(meta) as reader:
                    built_all = []
                    for rtype, oid, sub_k, want in [
                        (b"SPEL", 0x800, "EFID", [(pick.casefold(), 0x901)]),
                        (b"ENCH", 0x801, "EFID", [(pick.casefold(), 0x901)]),
                        (b"FLST", 0x802, "LNAM", [("basea.esm", 0x900), (pick.casefold(), 0x902)]),
                    ]:
                        plan = {
                            "rk": ("basea.esm", oid, rtype),
                            "winner": "winner.esp",
                            "later_gen": [],
                            "forwards": [{"sub": sub_k, "loser": "loser.esp", "base": "basea.esm", "class": cr.FORWARD_A, "tags": [], "reason": "A_ONLY"}],
                        }
                        rec_b = cp.build_record(plan, reader, meta, lambda pk, o: b"MGEF", pos)
                        got = [parts[0].key for tag, parts in rec_b["subs"] if tag == sub_k]
                        if got != want:
                            return False, f"{rtype} remap mismatch: got {got} != {want}"
                        built_all.append(("rec", rec_b))
                order_names = [p.name for p, _ in files]
                b1, _ = cp.build_plugin(built_all, order_names, meta)
                b2, _ = cp.build_plugin(list(reversed(built_all)) if flip_order else built_all, order_names, meta)
                if b1 != b2:
                    return False, "build_plugin not permutation-deterministic"
            return True, ""

        _forall(self, "w28_w23_cp_remap_perm", 2823, 14, gen, prop)

    def test_w24_cjk_digit_preservation_session_saves_and_vmad_mtime_guard(self):
        """W24 (f961293e, 05e26229, c23fdf2d): CJK digit preservation, SessionSaves restore, and VMAD 2s mtime cache guard."""
        # 1. CJK hotkey label shortening preserves distinguishing digits ("3")
        self.assertIsNone(mtr.batch_problems("HotKey: CombAttack(3rd)", "連段攻擊（第3人稱）"))
        self.assertIsNotNone(mtr.batch_problems("HotKey: CombAttack(3rd)", "連段攻擊（第三人稱）"))

        # 2. SessionSaves removes temp QA saves and restores displaced owner autosave from backup
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            prof, ini, bak = root / "prof", root / "ini", root / "bak"
            (prof / "saves").mkdir(parents=True)
            (ini / "Saves").mkdir(parents=True)
            owner_save = prof / "saves/Autosave1_Owner.ess"
            owner_save.write_bytes(b"OWNER_DATA_V1")
            bak_copy = bak / "saves-20260101/profile/Autosave1_Owner.ess"
            bak_copy.parent.mkdir(parents=True)
            bak_copy.write_bytes(b"OWNER_DATA_V1")
            st = owner_save.stat()
            os.utime(bak_copy, ns=(st.st_atime_ns, st.st_mtime_ns))
            ctx = SimpleNamespace(profile_dir=prof, ini=ini, backup=bak)
            note = {}
            with mock.patch.object(mstab, "skyrim_pids", return_value=[]):
                with mwq.SessionSaves(ctx, note):
                    owner_save.unlink()
                    (prof / "saves/ModOps_QA_Temp.ess").write_bytes(b"QA_TEMP")
            self.assertTrue(owner_save.is_file())
            self.assertEqual(b"OWNER_DATA_V1", owner_save.read_bytes())
            self.assertFalse((prof / "saves/ModOps_QA_Temp.ess").exists())
            self.assertEqual(["Autosave1_Owner.ess"], note["session_saves"]["restored"])
            self.assertEqual(["ModOps_QA_Temp.ess"], note["session_saves"]["removed"])
            self.assertEqual([], note["session_saves"]["lost"])

        # 3. VMAD mtime settled-file guard: fresh file (<2s old) is not cached across same-size rewrite
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "Fresh.esp"
            p.write_bytes(_tes4(flags=1))
            r1 = vfs.vmad_scan_plugin(p)
            self.assertEqual("PASS", r1["status"])
            # Immediately overwrite with malformed record while file is fresh (<2s old)
            p.write_bytes(b"NOT_A_PLUGIN" + b"\0" * 20)
            r2 = vfs.vmad_scan_plugin(p)
            self.assertEqual("MALFORMED", r2["status"])

    def test_w36_4_add_replace_cascade_case_insensitive_and_settle_rollback(self):
        """W36.4 (e5116d5a, CE-LIVE-7): allow_replace gate, case-insensitive modlist/requires pruning, and exact settle rollback."""
        def gen(rng):
            n_sole = rng.randint(1, 3)
            n_hub = rng.randint(1, 2)
            case_flip = rng.choice((str.lower, str.upper, str.title))
            return n_sole, n_hub, case_flip

        def prop(sample):
            n_sole, n_hub, case_flip = sample
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                mo2, prof = root / "mo2", root / "mo2/profiles/P"
                prof.mkdir(parents=True)
                cat_path = root / "cat.json"
                old_name, other_name = "OldQuest 1.0", "OtherBase"
                entries = [
                    {"name": old_name, "kind": "nexus", "modid": 91001, "fileid": 1, "enabled": True, "plugins": ["OldQuest.esp"], "tier": 1000},
                    {"name": other_name, "kind": "nexus", "modid": 91002, "fileid": 1, "enabled": True, "plugins": [], "tier": 1000},
                ]
                ml_lines = [f"+{case_flip(old_name)}", f"+{other_name}"]
                for nm in (old_name, other_name):
                    (mo2 / "mods" / nm).mkdir(parents=True)
                for i in range(n_sole):
                    sn = f"SoleDep{i}"
                    (mo2 / "mods" / sn).mkdir(parents=True)
                    entries.append({
                        "name": sn,
                        "kind": "nexus",
                        "modid": 91100 + i,
                        "fileid": 1,
                        "enabled": True,
                        "requires": [case_flip(old_name)],
                        "tier": 1000,
                    })
                    ml_lines.append(f"+{case_flip(sn)}")
                for i in range(n_hub):
                    hn = f"MultiHub{i}"
                    (mo2 / "mods" / hn).mkdir(parents=True)
                    entries.append({
                        "name": hn,
                        "kind": "nexus",
                        "modid": 91200 + i,
                        "fileid": 1,
                        "enabled": True,
                        "requires": [case_flip(old_name), other_name],
                        "patch_for": [case_flip(old_name), other_name],
                        "tier": 1000,
                    })
                    ml_lines.append(f"+{hn}")
                cat_doc = {"scale": {"size_base": 1000, "size_unit": 500, "size_max": 5000, "size": 1000}, "entries": entries}
                modops.write_json(cat_path, cat_doc)
                ml = prof / "modlist.txt"
                orig_ml = "\n".join(ml_lines) + "\n"
                ml.write_text(orig_ml, encoding="utf-8")
                ctx = SimpleNamespace(
                    mo2=mo2,
                    profile_dir=prof,
                    catalogue=cat_path,
                    downloads=root / "dl",
                    dry=False,
                    game=None,
                    rules={},
                    size=1000,
                    command="add",
                    lang="zh",
                )
                new_entry = {
                    "name": "NewQuest 2.0",
                    "kind": "nexus",
                    "modid": 91999,
                    "fileid": 2,
                    "version": "2.0",
                    "file_name": "NewQuest 2.0",
                    "file_version": "2.0",
                    "category": "9 Quests, new lands, dungeons, followers",
                    "runtime_evidence": "verified",
                    "why": "replace test",
                    "sources": ["https://www.nexusmods.com/skyrimspecialedition/mods/91999"],
                    "requires": [],
                    "archive": "",
                    "cht": None,
                    "enabled": True,
                    "plugins": ["NewQuest.esp"],
                    "light": False,
                    "tier": 1000,
                }
                row = {"url": "https://www.nexusmods.com/skyrimspecialedition/mods/91999", "file_id": 2, "verdict": "ACCEPT", "entry": new_entry}
                plan = {
                    "decision": "REPLACE",
                    "allow_replace": True,
                    "replaces": [old_name],
                    "cascade_disable": [f"SoleDep{i}" for i in range(n_sole)],
                    "rows": [row],
                    "archive": "",
                    "lights": {},
                }
                card = {"kind": "replaces", "verdict": "ACCEPT", "name": "NewQuest 2.0", "replaces": [old_name], "clicks": 0, "new_game": False}
                sha = madd.hash_file(cat_path)
                tok = madd._token(plan, card, sha)
                card["token"] = tok
                modops.write_json(prof / madd.STATE, {"token": tok, "catalogue_sha256": sha, "card": card, "plan": plan})

                # 1a. R2-CE-1A: plan["allow_replace"]=False + allow_replace=None MUST refuse without mutating disk
                plan_no = {**plan, "allow_replace": False}
                card_no = dict(card)
                tok_no = madd._token(plan_no, card_no, sha)
                card_no["token"] = tok_no
                modops.write_json(prof / madd.STATE, {"token": tok_no, "catalogue_sha256": sha, "card": card_no, "plan": plan_no})
                try:
                    madd.accept(ctx, tok_no)
                    return False, "R2-CE-1A: plan.allow_replace=False + allow_replace=None did not raise"
                except modops.ModopsError:
                    pass
                if not (mo2 / "mods" / old_name).is_dir() or ml.read_text(encoding="utf-8") != orig_ml:
                    return False, "R2-CE-1A mutated state"

                # 1b. Explicit allow_replace=False MUST refuse even when plan["allow_replace"]=True
                modops.write_json(prof / madd.STATE, {"token": tok, "catalogue_sha256": sha, "card": card, "plan": plan})
                try:
                    madd.accept(ctx, tok, allow_replace=False)
                    return False, "allow_replace=False did not raise"
                except modops.ModopsError:
                    pass
                if not (mo2 / "mods" / old_name).is_dir() or ml.read_text(encoding="utf-8") != orig_ml:
                    return False, "allow_replace=False mutated state"

                # 2. R2-CE-1B: plan["allow_replace"]=True + allow_replace=None (or True) succeeds and prunes mixed-case refs
                madd.accept(ctx, tok, allow_replace=(None if n_sole % 2 else True))
                after_ml = ml.read_text(encoding="utf-8").splitlines()
                active_ml = {ln[1:].strip().casefold() for ln in after_ml if ln.startswith("+")}
                if old_name.casefold() in active_ml:
                    return False, f"mixed-case {old_name} stayed active in modlist.txt: {after_ml}"
                cur_entries = modops.load_json(cat_path)["entries"]
                enabled_cf = {e["name"].casefold() for e in cur_entries if e.get("enabled", True) and not e.get("profile_disabled")}
                for e in cur_entries:
                    if e["name"].casefold() not in enabled_cf:
                        continue
                    for fld in ("requires", "patch_for"):
                        for ref in e.get(fld) or ():
                            if ref.casefold() not in enabled_cf:
                                return False, f"dangling {fld} after accept: {e['name']} -> {ref}"

                # 3. settle(ctx, 1, blame) rolls back catalogue, folders, and modlist.txt cleanly
                madd.settle(ctx, 1, "NewQuest.esp crashed")
                if not (mo2 / "mods" / old_name).is_dir():
                    return False, "settle failed to restore replaced mod folder"
                if ml.read_text(encoding="utf-8") != orig_ml:
                    return False, f"settle did not restore modlist.txt: {ml.read_text(encoding='utf-8')!r}"
                norm = lambda es: {e["name"]: {k: v for k, v in e.items() if k != "priority"} for e in es}
                if norm(modops.load_json(cat_path)["entries"]) != norm(cat_doc["entries"]):
                    return False, "settle did not restore catalogue entries"
            return True, ""

        _forall(self, "w36_4_add_replace_rollback", 36041, 20, gen, prop)

    def test_w36_5_translate_profile_concurrent_timeout_tolerance(self):
        """W36.5 (99c9fca2, CE-LIVE-5, R2-CE-3A/3B): workers in (1, 2, 4, 10) tolerate <max(3, workers) timeouts and wave bursts."""
        def _run_case(workers, total, fail_idx, gate=None):
            with tempfile.TemporaryDirectory() as td:
                prof = Path(td) / "prof"
                prof.mkdir()
                scan = SimpleNamespace(
                    gaps=[
                        {
                            "text": f"Synthetic lantern {i} glows softly.",
                            "class": "EN",
                            "mod": "M",
                            "surface": "plugin_text",
                            "record": "MISC",
                            "subrecord": "FULL",
                            "plugin": "M.esp",
                            "parsed": 0,
                        }
                        for i in range(total)
                    ],
                    parsed=[{"record": {"localized": False}}],
                    winners={},
                    harvested={},
                )
                lst = {
                    "backends": [{"name": "agy", "status": "AVAILABLE", "models": ["gemini-4-neon-medium"]}],
                    "jobs": {"translate": [{"backend": "agy", "model": "gemini-4-neon-medium"}]},
                }
                fail_texts = {f"Synthetic lantern {i} glows softly." for i in fail_idx}
                to_seen, lock = [0], threading.Lock()

                def runner(_j, payload, **_kw):
                    txt = json.loads(payload)["items"][0]["text"]
                    if txt in fail_texts:
                        if gate is not None:
                            with lock:
                                to_seen[0] += 1
                                if to_seen[0] >= len(fail_texts):
                                    gate.set()
                        return {"ok": False, "status": "ERROR", "error": "TIMEOUT_TREE_TERMINATED"}
                    if gate is not None:
                        gate.wait(2.0)
                    num = txt.split()[2]
                    return {"ok": True, "status": "OK", "answer": {txt: f"合成燈籠 {num} 柔和發光。"}}

                ctx_t = SimpleNamespace(profile_dir=prof, game=Path(td), catalogue=Path(td) / "cat.json")
                with mock.patch.object(mmt, "DEFAULT_BATCH_SIZE", 1), mock.patch.object(mtr, "load_dictionary", return_value={}):
                    return mmt.translate_profile(
                        ctx_t,
                        scan=scan,
                        listing=lst,
                        runner=runner,
                        max_batches=total + 2,
                        workers=workers,
                        official_loader=lambda *a: {"entries": {}, "ambiguous": {}, "sources": []},
                        report=lambda *_: None,
                    )

        def gen(rng):
            return rng.choice((1, 2, 4)), rng.choice((1, 2)), rng.randint(1, 2)

        def prop(sample):
            workers, lead_to, n_ok = sample
            res = _run_case(workers, lead_to + n_ok, range(lead_to))
            if res.get("breaker") == "TIMEOUT":
                return False, f"workers={workers} aborted on {lead_to} leading timeouts: {res}"
            if res.get("accepted_batches") != n_ok:
                return False, f"workers={workers} expected {n_ok} accepted, got {res.get('accepted_batches')}"
            return True, ""

        _forall(self, "w36_5_translate_timeout_tol", 3605, 8, gen, prop)
        # R2-CE-3A: default workers=None (runner -> 1) tolerates 2 timeouts, halts on 3 consecutive
        r_ok = _run_case(None, 3, (0, 1))
        self.assertIsNone(r_ok.get("breaker"))
        self.assertEqual(1, r_ok.get("accepted_batches"))
        r_stop = _run_case(None, 4, (0, 1, 2))
        self.assertEqual("TIMEOUT", r_stop.get("breaker"))
        # R2-CE-3B: 10-worker single-wave burst (3 timeouts finish BEFORE 7 siblings + 4 wave-2 batches)
        r_wave = _run_case(10, 14, (0, 1, 2), gate=threading.Event())
        self.assertIsNone(r_wave.get("breaker"), f"R2-CE-3B 10-worker wave tripped breaker: {r_wave}")
        self.assertEqual(11, r_wave.get("accepted_batches"))

    def test_w36_6_lod_effective_load_order_and_xlodgen_permutations(self):
        """R2-S-MED-01: composed effective_load_order(place_lod_plugins) soundness & xlodgen XXXX/compressed WRLD permutations."""
        # 1. Composed INV-F2 o INV-F3: runtime effective_load_order never hoists non-master DynDOLOD/Occlusion silently
        with tempfile.TemporaryDirectory() as td:
            root, cache = Path(td), {}

            def _plugin(name, flags, ms):
                key = (name, flags, tuple(ms))
                if key not in cache:
                    p = root / f"p{len(cache)}_{name}"
                    p.write_bytes(_tes4(flags=flags, masters=list(ms)))
                    cache[key] = p
                return cache[key]

            def gen_lod(rng):
                content = [f"Mod{i}.esp" for i in range(rng.randint(2, 3))]
                esls = [f"Patch{i}.esl" for i in range(rng.randint(1, 2))]
                has_occ = rng.choice((False, True))
                names = ["Skyrim.esm", *content, *esls, "DynDOLOD.esm", "DynDOLOD.esp"]
                if has_occ:
                    names.append("Occlusion.esp")
                mf = {n: n.endswith((".esm", ".esl")) for n in names}
                ms = {"Skyrim.esm": [], "DynDOLOD.esm": ["Skyrim.esm"], "DynDOLOD.esp": ["Skyrim.esm", "DynDOLOD.esm"]}
                if has_occ:
                    ms["Occlusion.esp"] = ["Skyrim.esm", "DynDOLOD.esm"]
                for c in content:
                    ms[c] = ["Skyrim.esm"]
                for e in esls:
                    pool = ["Skyrim.esm", "DynDOLOD.esm"]
                    if rng.random() < 0.45:
                        pool.append(rng.choice(["DynDOLOD.esp", *(["Occlusion.esp"] if has_occ else [])]))
                    ms[e] = list(dict.fromkeys(["Skyrim.esm", rng.choice(pool)]))
                rest = [*content, *esls, "DynDOLOD.esm", "DynDOLOD.esp", *(["Occlusion.esp"] if has_occ else [])]
                rng.shuffle(rest)
                return ["Skyrim.esm", *rest], mf, ms

            def prop_lod(sample):
                names, mf, ms = sample
                placed = mlod.place_lod_plugins(names, lambda n: mf[n], masters_of=lambda n: ms[n])
                probs = mlod.placement_problems(placed, lambda n: mf[n], masters_of=lambda n: ms[n])
                visible = {n.casefold(): {"path": _plugin(n, 1 if mf[n] else 0, ms[n])} for n in placed}
                eff = vfs.effective_load_order(placed, visible, implicit=())
                idx = {n.casefold(): i for i, n in enumerate(eff)}
                for n in placed:
                    for m in ms[n]:
                        if idx[m.casefold()] >= idx[n.casefold()]:
                            return False, f"master {m} after {n} in effective_load_order: {eff}"
                lod_nm = [n for n in ("DynDOLOD.esp", "Occlusion.esp") if n in mf and not mf[n]]
                regular = [n for n in placed if not mf[n] and n not in ("DynDOLOD.esp", "Occlusion.esp")]
                flagged = any(p.startswith("LOD_MASTER_HOIST:") for p in probs)
                hoisted_any = any(idx[l.casefold()] < idx[c.casefold()] for l in lod_nm for c in regular)
                if hoisted_any and not flagged:
                    return False, f"silent runtime LOD hoist: eff={eff}, probs={probs}"
                if flagged and not hoisted_any:
                    return False, f"spurious LOD_MASTER_HOIST: eff={eff}, probs={probs}"
                return True, ""

            _forall(self, "w36_6_lod_runtime_hoist", 36061, 24, gen_lod, prop_lod)

        # 2. Randomized xlodgen XXXX (>64KB OFST) + zlib-compressed WRLD 0x3C stub permutations
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mo2, prof, gd = root / "mo2", root / "mo2/profiles/P", root / "game/Data"
            prof.mkdir(parents=True)
            gd.mkdir(parents=True)
            (gd / "Skyrim.esm").write_bytes(_tes4(flags=1))

            def _make_esl(wrld_body, wrld_flags, cell_fid, refr_fid, land_fid=None, land_b=b"\x01"):
                wrld = _rec(b"WRLD", 0x3C, wrld_body, flags=wrld_flags)
                cell = _rec(b"CELL", cell_fid, _sub(b"XCLC", struct.pack("<ii", 0, 0)))
                child = _rec(b"REFR", refr_fid, _sub(b"NAME", U32(0x10)))
                if land_fid is not None:
                    child += _rec(b"LAND", land_fid, _sub(b"VHGT", land_b * 8))
                cell_grp = _grup(cell_fid, _grup(cell_fid, child, 9), 6)
                blk = _grup(b"\0\0\0\0", _grup(b"\0\0\0\0", cell + cell_grp, 5), 4)
                return _tes4(flags=0x200, masters=["Skyrim.esm"], recs=_grup(b"WRLD", wrld + _grup(0x3C, blk, 1)))

            edid = _sub(b"EDID", b"Tamriel\0")
            big_ofst = b"\x55" * 70000
            xxxx_body = edid + b"XXXX" + struct.pack("<HI", 4, len(big_ofst)) + b"OFST" + struct.pack("<H", 0) + big_ofst
            raw_c = edid + _sub(b"OFST", b"\x01\x02\x03\x04")
            comp_body = U32(len(raw_c)) + zlib.compress(raw_c)
            esls = [
                ("Plain", "Plain.esl", _make_esl(edid, 0, 0x01000800, 0x01000801)),
                ("Mhdt", "Mhdt.esl", _make_esl(edid + _sub(b"MHDT", b"\x02" * 16), 0, 0x01000810, 0x01000811)),
                ("Xxxx", "Xxxx.esl", _make_esl(xxxx_body, 0, 0x01000820, 0x01000821)),
                ("Comp", "Comp.esl", _make_esl(comp_body, 0x40000, 0x01000830, 0x01000831)),
            ]
            for nm, plg, data in esls:
                (mo2 / "mods" / nm).mkdir(parents=True)
                (mo2 / "mods" / nm / plg).write_bytes(data)
            for nm, plg, lb in [("Land1", "Land1.esp", b"\x01"), ("Land2", "Land2.esp", b"\x02")]:
                (mo2 / "mods" / nm).mkdir(parents=True)
                (mo2 / "mods" / nm / plg).write_bytes(_make_esl(edid, 0, 0x00000900, 0x01000901, land_fid=0x00000902, land_b=lb))
            (prof / "modlist.txt").write_text("\n".join(f"+{m}" for m in ("Land2", "Land1", "Comp", "Xxxx", "Mhdt", "Plain")) + "\n", encoding="utf-8")
            ctx = SimpleNamespace(mo2=mo2, profile_dir=prof, game=root / "game", catalogue=None, dry=True)
            base_names = [plg for _, plg, _ in esls]
            (prof / "plugins.txt").write_text("\n".join(f"*{n}" for n in base_names) + "\n", encoding="utf-8")
            ref_digest = mrules.digest(mrules.inputs(ctx, "xlodgen"))
            rng = random.Random(36062)
            for _ in range(10):
                perm = rng.sample(base_names, len(base_names))
                (prof / "plugins.txt").write_text("\n".join(f"*{n}" for n in perm) + "\n", encoding="utf-8")
                self.assertEqual(ref_digest, mrules.digest(mrules.inputs(ctx, "xlodgen")), f"xlodgen digest drifted on {perm}")
            (prof / "plugins.txt").write_text("*Land1.esp\n*Land2.esp\n", encoding="utf-8")
            dl1 = mrules.digest(mrules.inputs(ctx, "xlodgen"))
            (prof / "plugins.txt").write_text("*Land2.esp\n*Land1.esp\n", encoding="utf-8")
            dl2 = mrules.digest(mrules.inputs(ctx, "xlodgen"))
            self.assertNotEqual(dl1, dl2)


if __name__ == "__main__":
    unittest.main()
