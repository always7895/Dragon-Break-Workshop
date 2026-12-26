"""Deterministic randomized property-based regression tests mined from git log (W13..W35).

Uses only Python stdlib random (fixed seeds) plus minimal shrinking helpers.
Zero third-party dependencies and zero writes outside temporary directories.
"""
import collections
import json
import os
import random
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
TOOLS = ROOT / "tools"
for _p in (str(TESTS_DIR), str(TOOLS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import fixture
import modops
import modops_add as madd
import modops_conflict_patch as cp
import modops_conflict_rules as cr
import modops_fastpath as fp
import modops_finalscan as fscan
import modops_lod as mlod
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
    return tag + struct.pack("<H", len(payload)) + payload


def _rec(kind, fid, body, flags=0):
    return kind + struct.pack("<IIIII", len(body), flags, fid, 0, 0) + body


def _grup(label, body, gtype=0):
    lb = label if isinstance(label, bytes) else struct.pack("<I", label)
    return b"GRUP" + struct.pack("<I", 24 + len(body)) + lb + struct.pack("<III", gtype, 0, 0) + body


def _tes4(flags=0, masters=(), recs=b""):
    sub = _sub(b"HEDR", struct.pack("<fII", 1.7, 1, 0x800))
    for master in masters:
        mb = master.encode("cp1252") + b"\0"
        sub += _sub(b"MAST", mb) + _sub(b"DATA", struct.pack("<Q", 0))
    return b"TES4" + struct.pack("<IIIII", len(sub), flags, 0, 0, 0) + sub + recs


def _write_bsa_v105(path, files):
    by_dir = collections.OrderedDict()
    for rel, data in sorted(files.items()):
        d, _, fn = rel.replace("/", "\\").lower().rpartition("\\")
        by_dir.setdefault(d, []).append((fn, data))
    fnames = b"".join(fn.encode("ascii") + b"\0" for rows in by_dir.values() for fn, _ in rows)
    blocks = [(d.encode("ascii") + b"\0", rows) for d, rows in by_dir.items()]
    ft_sz = 24 * len(blocks)
    fb_sz = sum(1 + len(d_b) + 16 * len(rows) for d_b, rows in blocks)
    cur_fb, cur_d = 36 + ft_sz, 36 + ft_sz + fb_sz + len(fnames)
    ft, fb, db = bytearray(), bytearray(), bytearray()
    for i, (d_b, rows) in enumerate(blocks):
        ft += struct.pack("<QIIQ", i + 1, len(rows), 0, cur_fb + len(fnames))
        fb += struct.pack("<B", len(d_b)) + d_b
        for j, (_, payload) in enumerate(rows):
            fb += struct.pack("<QII", (i + 1) * 1000 + j + 1, len(payload), cur_d)
            db += payload
            cur_d += len(payload)
        cur_fb += 1 + len(d_b) + 16 * len(rows)
    hdr = struct.pack(
        "<4s8I",
        b"BSA\x00",
        105,
        36,
        0x3,
        len(blocks),
        sum(len(r) for _, r in blocks),
        sum(len(d) for d, _ in blocks),
        len(fnames),
        0,
    )
    Path(path).write_bytes(hdr + bytes(ft) + bytes(fb) + fnames + bytes(db))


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

            visible = {p.name.casefold(): {"path": p, "name": p.name} for p in (p_base, p_l1, p_l2, p_win)}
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
            {"exclude_files": ["Foo.esp"]},
            {"exclude_files": ["Foo.bsa"]},
            {"exclude_files": ["scripts/foo.pex"]},
            {"exclude_files": ["skse/plugins/bad.dll"]},
            {"exclude_files": ["skse/plugins/ok.dll"], "required_files": ["skse/plugins/ok.dll"], "runtime_incompatible_dlls": ["skse/plugins/ok.dll"]},
        ]
        for entry in bad_entries:
            with self.assertRaises(modops.ModopsError, msg=f"accepted bad exclusion: {entry}"):
                modops.normalized_exclusions(entry)
        good = {
            "exclude_files": ["meshes/bad.nif", "skse/plugins/old1597.dll"],
            "runtime_incompatible_dlls": ["skse/plugins/old1597.dll"],
        }
        self.assertEqual(["meshes/bad.nif", "skse/plugins/old1597.dll"], modops.normalized_exclusions(good))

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


if __name__ == "__main__":
    unittest.main()
