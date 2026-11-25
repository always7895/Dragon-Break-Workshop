"""P3-T12g: the generated "ModOps - Conflict Patch.esp" (a Bashed Patch style plugin).

For every record that two or more plugins override, `analyse` classifies each lost group with the
pure rules of modops_conflict_rules (tags, rule (a), pure additions) and plans the forwards. `build`
then writes, per record, the winner's record whole as the base of the override and replaces only
the groups that rules forwarded; FormIDs are remapped into the patch's own master list through the
per-subrecord layout table below, and a record that holds a subrecord with an unknown layout is
skipped and reported (fail closed). Leveled lists are written by modops_leveled's builder: its
untagged rules plus tag-driven Relev/Delev.

Nothing here touches the profile; modops.py wires the plugin into go.
"""
import collections
import hashlib
import json
import os
import struct
import zlib
from pathlib import Path

import modops_bashtags as B
import modops_conflict_rules as R
import modops_leveled as lv
from modops_conflicts import (COMPRESSED, PluginError, iter_records, iter_subrecords, read_tes4)

MOD_NAME = "ModOps - Conflict Patch"
OUTPUT_NAME = "ModOps - Conflict Patch.esp"
RECEIPT_NAME = ".modops-generate.json"
RECEIPT_SCHEMA = "modops.conflict-patch-receipt.v1"
VERSION = 1
# One below the engine limit: the patch's own CHT fill masters the part plus all of its masters.
MAX_MASTERS = 253
DELETED = 0x20
LVL_TYPES = (b"LVLI", b"LVLN", b"LVSP")
# Records whose overrides are placed references or navigation: never diffed, never patched.
SKIP_TYPES = {b"REFR", b"ACHR", b"ACRE", b"PGRE", b"PMIS", b"PARW", b"PBAR", b"PBEA", b"PCON",
              b"PFLA", b"PHZD", b"NAVM", b"NAVI", b"LAND", b"TES4"}
# Subrecords that hold text or blobs: never read as FormIDs when comparing groups.
RAW_TAGS = {b"EDID", b"FULL", b"DESC", b"MODL", b"MODT", b"MODC", b"MODS", b"ICON", b"MICO",
            b"VMAD", b"NAM1"}
RAW_CNAM_TYPES = {b"BOOK", b"INFO", b"QUST", b"MESG", b"DIAL"}
NORMALIZE_ARRAYS = True  # KWDA, XCLR and OTFT INAM compare as sets; False reproduces the T12b-0 numbers
SET_TAGS = {b"CNTO", b"COED", b"XCLR", b"KWDA", b"SPLO", b"PKID", b"PRKR", b"PRKZ", b"LVLO", b"SNAM"}


class Skip(Exception):
    """A record or group the patch cannot write safely; `reason` is a short stable code."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


# ---------------------------------------------------------------- layout table
#
# What the writer knows about each subrecord it copies. ("raw", size) holds no FormID (size None:
# any); ("fid", size, offsets): fixed size, FormIDs at those offsets; ("arr", element, offsets): an
# array of fixed elements; ("coed",): owner FormID at 0, second dword a global FormID only when the
# owner is an NPC_ (anything else fails closed). A subrecord that is not listed makes the whole
# record fail closed. Wrye Bash facts for the forwarded ones are in modops_bashtags.FORMID_LAYOUT.

def _raw(size=None):
    return ("raw", size)


def _fid(size=4, offsets=(0,)):
    return ("fid", size, tuple(offsets))


def _arr(element=4, offsets=(0,)):
    return ("arr", element, tuple(offsets))


# Audited against xEdit's TES5 definitions (TES5Edit dev-4.1.5, commit 9058a794, Core/wbDefinitionsTES5.pas
# and wbDefinitionsCommon.pas; facts only). Line numbers are those of that commit. Types are looked up
# one by one: nothing is shared between record types, because the same signature can mean a
# FormID in one type and a string in another (ARMO MODL is an ARMA FormID, a model path elsewhere).
# Sizes are only stated where xEdit states a fixed struct; every _raw entry holds no FormID.
#   ARMO 6271-6306, NPC_ 10659-10890, CELL 6460-6559, OTFT 9771-9774, WRLD 12925-13022,
#   wbFaction (SNAM) common 527-535, wbCellGrid (XCLC) common 494-499, wbOwnership common 1390-1397,
#   wbWorldspaceOBND (NAM0/NAM9) common 731-745, wbOFST common 763-765.
LAYOUT = {
    "CELL": {  # 6460-6559
        "EDID": _raw(), "FULL": _raw(), "DATA": _raw(), "XCLC": _raw(12), "XCLL": _raw(), "TVDT": _raw(),
        "MHDT": _raw(), "LTMP": _fid(), "LNAM": _raw(), "XCLW": _raw(4), "XNAM": _raw(), "XCLR": _arr(),
        "XLCN": _fid(), "XWCN": _raw(), "XWCS": _raw(), "XWCU": _raw(), "XCWT": _fid(),
        "XOWN": _fid(), "XRNK": _raw(4), "XGLB": _fid(), "XILL": _fid(), "XWEM": _raw(),
        "XCCM": _fid(), "XCAS": _fid(), "XEZN": _fid(), "XCMO": _fid(), "XCIM": _fid(),
    },
    "OTFT": {"EDID": _raw(), "INAM": _arr()},  # 9771-9774
    "NPC_": {  # 10659-10890; VMAD, DEST, ATKD, ATKE-less attack data and CSDT sounds are not listed
        "EDID": _raw(), "OBND": _raw(12), "ACBS": _raw(24), "SNAM": _fid(8, (0,)), "INAM": _fid(),
        "VTCK": _fid(), "TPLT": _fid(), "RNAM": _fid(), "SPCT": _raw(4), "SPLO": _fid(), "WNAM": _fid(),
        "ANAM": _fid(), "ATKR": _fid(), "SPOR": _fid(), "OCOR": _fid(), "GWOR": _fid(), "ECOR": _fid(),
        "PRKZ": _raw(4), "PRKR": _fid(8, (0,)), "COCT": _raw(4), "CNTO": _fid(8, (0,)),
        "COED": ("coed",), "AIDT": _raw(20), "PKID": _fid(), "KSIZ": _raw(4), "KWDA": _arr(),
        "CNAM": _fid(), "FULL": _raw(), "SHRT": _raw(), "DATA": _raw(0), "DNAM": _raw(), "PNAM": _fid(),
        "HCLF": _fid(), "ZNAM": _fid(), "GNAM": _fid(), "NAM5": _raw(), "NAM6": _raw(4), "NAM7": _raw(4),
        "NAM8": _raw(4), "CSCR": _fid(), "DOFT": _fid(), "SOFT": _fid(), "DPLT": _fid(), "CRIF": _fid(),
        "FTST": _fid(), "QNAM": _raw(12), "NAM9": _raw(), "NAMA": _raw(16), "TINI": _raw(2),
        "TINC": _raw(4), "TINV": _raw(4), "TIAS": _raw(2),
    },
    "ARMO": {  # 6271-6306; MO2S, MO4S (texture sets) and DEST are not listed
        "EDID": _raw(), "OBND": _raw(12), "FULL": _raw(), "EITM": _fid(), "EAMT": _raw(2),
        "MOD2": _raw(), "MO2T": _raw(), "ICON": _raw(), "MICO": _raw(), "MOD4": _raw(), "MO4T": _raw(),
        "ICO2": _raw(), "MIC2": _raw(), "BOD2": _raw(), "BODT": _raw(), "YNAM": _fid(), "ZNAM": _fid(),
        "BMCT": _raw(), "ETYP": _fid(), "BIDS": _fid(), "BAMT": _fid(), "RNAM": _fid(), "KSIZ": _raw(4),
        "KWDA": _arr(), "DESC": _raw(), "MODL": _fid(), "DATA": _raw(8), "DNAM": _raw(4), "TNAM": _fid(),
    },
    "WRLD": {  # 12925-13022; the cloud model's MODS and OFST are not listed
        "EDID": _raw(), "RNAM": ("wrnam",), "MHDT": _raw(), "FULL": _raw(), "WCTR": _raw(4), "LTMP": _fid(),
        "XEZN": _fid(), "XLCN": _fid(), "WNAM": _fid(), "PNAM": _raw(2), "CNAM": _fid(), "NAM2": _fid(),
        "NAM3": _fid(), "NAM4": _raw(4), "DNAM": _raw(8), "ICON": _raw(), "MODL": _raw(), "MODT": _raw(),
        "MNAM": _raw(), "ONAM": _raw(16), "NAMA": _raw(4), "DATA": _raw(1), "NAM0": _raw(8), "NAM9": _raw(8),
        "ZNAM": _fid(), "NNAM": _raw(), "XNAM": _raw(), "TNAM": _raw(), "UNAM": _raw(), "XWEM": _raw(),
    },
}
# Record layout order (xEdit definition order) for placing a subrecord the winner lacks.
ORDER = {
    "CELL": ("EDID FULL DATA XCLC XCLL TVDT MHDT LTMP LNAM XCLW XNAM XCLR XLCN XWCN XWCS XWCU XCWT XOWN XRNK "
             "XGLB XILL XWEM XCCM XCAS XEZN XCMO XCIM").split(),
    "OTFT": ("EDID INAM").split(),
    "NPC_": ("EDID VMAD OBND ACBS SNAM INAM VTCK TPLT RNAM SPCT SPLO DEST WNAM ANAM ATKR ATKD ATKE SPOR OCOR "
             "GWOR ECOR PRKZ PRKR COCT CNTO COED AIDT PKID KSIZ KWDA CNAM FULL SHRT DATA DNAM PNAM HCLF ZNAM "
             "GNAM NAM5 NAM6 NAM7 NAM8 CSDT CSDI CSDC CSCR DOFT SOFT DPLT CRIF FTST QNAM NAM9 NAMA TINI TINC "
             "TINV TIAS").split(),
    "ARMO": ("EDID VMAD OBND FULL EITM EAMT MOD2 MO2T MO2S ICON MICO MOD4 MO4T MO4S ICO2 MIC2 BOD2 BODT DEST "
             "YNAM ZNAM BMCT ETYP BIDS BAMT RNAM KSIZ KWDA DESC MODL DATA DNAM TNAM").split(),
}


def layout(rtype, sub):
    """Layout spec of a subrecord of a record type, or None when the writer does not know it."""
    return LAYOUT.get(rtype, {}).get(sub)


class F:
    """A FormID in a decoded subrecord: `key` is (origin plugin casefolded, object id) or None (0)."""
    __slots__ = ("key",)

    def __init__(self, key):
        self.key = key

    def __eq__(self, other):
        return isinstance(other, F) and self.key == other.key

    def __hash__(self):
        return hash(self.key)

    def __repr__(self):
        return f"F({self.key})"


def resolve(form_id, masters, own):
    """(origin casefolded, object id) of a plugin-relative FormID; None for 0."""
    if not form_id:
        return None
    index = (form_id >> 24) & 0xff
    if index < len(masters):
        return (masters[index].casefold(), form_id & 0xffffff)
    if index == len(masters):
        return (own.casefold(), form_id & 0xffffff)
    raise Skip(f"FORMID_MASTER_INDEX_{index}")


def decode_sub(rtype, tag, payload, masters, own, owner_type=None):
    """Parts of a subrecord: a list of bytes and F objects. Raises Skip on an unknown layout."""
    if rtype not in LAYOUT:
        raise Skip(f"UNSUPPORTED_TYPE {rtype}")
    spec = layout(rtype, tag)
    if spec is None:
        raise Skip(f"UNKNOWN_LAYOUT {rtype}.{tag}")
    kind = spec[0]
    if kind == "raw":
        if spec[1] is not None and len(payload) != spec[1]:
            raise Skip(f"LAYOUT_SIZE {rtype}.{tag}")
        return [payload]
    if kind == "fid":
        if spec[1] is not None and len(payload) != spec[1]:
            raise Skip(f"LAYOUT_SIZE {rtype}.{tag}")
        return _split(payload, spec[2], masters, own, 0)
    if kind == "arr":
        element, offsets = spec[1], spec[2]
        if len(payload) % element:
            raise Skip(f"LAYOUT_SIZE {rtype}.{tag}")
        parts = []
        for at in range(0, len(payload), element):
            parts.extend(_split(payload[at:at + element], offsets, masters, own, at))
        return parts
    if kind == "wrnam":  # WRLD large references: s16 Y, s16 X, u32 count, then (FormID, s16, s16) entries
        if len(payload) < 8 or struct.unpack_from("<I", payload, 4)[0] != (len(payload) - 8) // 8                 or (len(payload) - 8) % 8:
            raise Skip(f"LAYOUT_SIZE {rtype}.{tag}")
        return _split(payload, tuple(range(8, len(payload), 8)), masters, own, 0)
    if kind == "coed":
        if len(payload) != 12:
            raise Skip(f"LAYOUT_SIZE {rtype}.{tag}")
        owner, rest = struct.unpack_from("<II", payload)
        if not owner:
            if rest:
                raise Skip("COED_OWNER_NOT_NPC")
            return [payload]
        key = resolve(owner, masters, own)
        if owner_type is None or owner_type(key) != "NPC_":
            raise Skip("COED_OWNER_NOT_NPC")
        return [F(key), F(resolve(rest, masters, own)), payload[8:]]
    raise Skip(f"LAYOUT_KIND {kind}")


def _split(payload, offsets, masters, own, _base):
    parts, cursor = [], 0
    for offset in offsets:
        if offset > len(payload) - 4:
            raise Skip("LAYOUT_SIZE")
        if offset > cursor:
            parts.append(payload[cursor:offset])
        parts.append(F(resolve(struct.unpack_from("<I", payload, offset)[0], masters, own)))
        cursor = offset + 4
    if cursor < len(payload):
        parts.append(payload[cursor:])
    return parts


def encode_parts(parts, fid):
    out = []
    for part in parts:
        out.append(part if isinstance(part, bytes) else struct.pack("<I", fid(part.key) if part.key else 0))
    return b"".join(out)


def sub_bytes(tag, payload):
    tag = tag.encode("latin-1") if isinstance(tag, str) else tag
    if len(payload) > 0xffff:
        return b"XXXX" + struct.pack("<HI", 4, len(payload)) + tag + struct.pack("<H", 0) + payload
    return tag + struct.pack("<H", len(payload)) + payload


def origins_of(subs):
    return {p.key[0] for _tag, parts in subs for p in parts if isinstance(p, F) and p.key}


# ---------------------------------------------------------------- reading plugins

def scan_plugin(path, own):
    """{"masters", "flags", "recs": {(origin, object id, type): (pos, end, flags)}} of every record of
    a plugin; the ones whose origin is the plugin itself are its new records."""
    path = Path(path)
    own = own.casefold()
    recs = {}
    with path.open("rb") as f:
        size = path.stat().st_size
        tes4 = read_tes4(f, size)
        masters = tes4["masters"]
        for pos, kind, flags, form_id, end, _dial in iter_records(f, size, tes4["start"]):
            if kind in SKIP_TYPES or not form_id:
                continue
            index = (form_id >> 24) & 0xff
            if index < len(masters):
                origin = masters[index].casefold()
            elif index == len(masters):
                origin = own  # defining record: kept so the base of an override can be read
            else:
                continue
            recs[(origin, form_id & 0xffffff, kind)] = (pos, end, flags)
    return {"masters": masters, "flags": tes4["flags"], "recs": recs}


class Reader:
    """Reads record bodies with a small cache of open files."""

    def __init__(self, meta, cap=48):
        self.meta, self.cap, self.files = meta, cap, collections.OrderedDict()

    def close(self):
        for handle in self.files.values():
            handle.close()
        self.files.clear()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _handle(self, pk):
        handle = self.files.get(pk)
        if handle is None:
            handle = open(self.meta[pk]["path"], "rb")
            self.files[pk] = handle
            while len(self.files) > self.cap:
                self.files.popitem(last=False)[1].close()
        else:
            self.files.move_to_end(pk)
        return handle

    def record(self, pk, rk):
        """{"type", "flags", "header", "subs": [(tag bytes, payload)], "masters", "own"} of one record."""
        meta = self.meta[pk]
        pos, end, flags = meta["recs"][rk]
        handle = self._handle(pk)
        handle.seek(pos)
        header = handle.read(24)
        body = handle.read(end - pos - 24)
        if flags & COMPRESSED:
            body = zlib.decompress(body[4:])
        return {"type": rk[2], "flags": flags, "header": header, "subs": list(iter_subrecords(body)),
                "masters": meta["masters"], "own": meta["name"]}


def _norm_payload(payload, masters, own, tag, rtype):
    """Payload with plugin-relative FormID words rewritten to (origin, object id) markers (equality
    only: this guess is never used to write)."""
    if tag in RAW_TAGS or (tag == b"CNAM" and rtype in RAW_CNAM_TYPES):
        return payload
    n = len(payload) // 4
    if n == 0:
        return payload
    words = struct.unpack_from("<%dI" % n, payload)
    out, changed = [], False
    for w in words:
        idx, obj = (w >> 24) & 0xff, w & 0xffffff
        if obj >= 0x800 and idx <= len(masters):
            origin = masters[idx].casefold() if idx < len(masters) else own.casefold()
            out.append(("F", origin, obj))
            changed = True
        else:
            out.append(w)
    if not changed:
        return payload
    return (tuple(out), payload[n * 4:])


def groups_of(rec):
    """{subrecord name: tuple of (payload, normalised payload)} plus "~FLAGS" for header flags."""
    grp = {}
    for tag, payload in rec["subs"]:
        if tag == b"XCLC":
            payload = payload[:9]  # grid x, y and the land flag byte; the 3 pad bytes are garbage
        if (NORMALIZE_ARRAYS and (tag in (b"KWDA", b"XCLR") or (tag == b"INAM" and rec["type"] == b"OTFT"))
                and not len(payload) % 4):
            # one array subrecord that is a set: element order is not a difference
            payload = b"".join(sorted(payload[i:i + 4] for i in range(0, len(payload), 4)))
        grp.setdefault(tag, []).append((payload, _norm_payload(payload, rec["masters"], rec["own"], tag, rec["type"])))
    for tag in SET_TAGS & set(grp):
        grp[tag].sort(key=lambda pair: pair[0])  # unordered arrays compare as sets
    out = {k.decode("latin-1"): tuple(v) for k, v in grp.items()}
    out[B.HEADER_FLAGS] = ((None, rec["flags"] & ~COMPRESSED & ~0x00008000),)
    return out


def same(a, b):
    """Same subrecord group: equal raw bytes, or equal after FormID normalisation."""
    if a is None or b is None:
        return a is b
    return len(a) == len(b) and all(x[0] == y[0] or x[1] == y[1] for x, y in zip(a, b))


def _view(value):
    return None if value is None else tuple(p[1] for p in value)


# ---------------------------------------------------------------- tags

class FileFacts:
    """File facts for Bash Tag conditions over a virtual Data folder (game Data, then mod folders
    lowest priority first). The index is built on first use."""

    def __init__(self, roots, game_root=None):
        self.roots, self.game_root = [Path(r) for r in roots], (Path(game_root) if game_root else None)
        self.index, self.dirs, self.crc = None, None, {}

    def _build(self):
        index, dirs = {}, collections.defaultdict(dict)
        for root in self.roots:
            base = str(root)
            for cur, _d, files in os.walk(base):
                rel_dir = os.path.relpath(cur, base).replace("\\", "/")
                rel_dir = "" if rel_dir == "." else rel_dir
                for name in files:
                    rel = (rel_dir + "/" + name) if rel_dir else name
                    index[rel.casefold()] = os.path.join(cur, name)
                    dirs[rel_dir.casefold()][name.casefold()] = name
        self.index, self.dirs = index, {k: list(v.values()) for k, v in dirs.items()}

    def files(self, path):
        norm = str(path).replace("\\", "/")
        if norm.startswith("../"):
            return None if self.game_root is None else (self.game_root / norm[3:]).exists()
        if self.index is None:
            self._build()
        return norm.casefold() in self.index

    def list_dir(self, directory):
        directory = str(directory).replace("\\", "/").strip("/")
        if directory.startswith(".."):
            if self.game_root is None:
                return None
            try:
                return [p.name for p in (self.game_root / directory[3:].strip("/")).iterdir() if p.is_file()]
            except OSError:
                return []
        if self.index is None:
            self._build()
        return self.dirs.get(directory.casefold(), [])

    def checksums(self, path):
        norm = str(path).replace("\\", "/")
        if self.index is None:
            self._build()
        real = self.index.get(norm.casefold())
        if real is None:
            return None
        if real not in self.crc:
            crc = 0
            with open(real, "rb") as stream:
                for block in iter(lambda: stream.read(1 << 20), b""):
                    crc = zlib.crc32(block, crc)
            self.crc[real] = crc & 0xffffffff
        return self.crc[real]


class Tagger:
    """Bash Tags per plugin: the masterlist's tags (conditions evaluated against the active set)
    plus the tags written in the plugin's own description. Without a masterlist only the
    description tags count."""

    def __init__(self, order, visible, masterlist=None, facts=None):
        self.order, self.visible, self.masterlist, self.facts = order, visible, masterlist, facts
        self.cache, self.ctx = {}, None

    def _context(self):
        if self.ctx is None:
            from modops_conflicts import is_master_plugin
            visible, facts = self.visible, self.facts

            def is_master(name):
                item = visible.get(str(name).casefold())
                return is_master_plugin(name, item["path"]) if item else None

            def versions(path):
                item = visible.get(str(path).casefold())
                try:
                    return B.description_version(item["path"]) if item else None
                except (OSError, ValueError, zlib.error):
                    return None

            self.ctx = B.ConditionContext(
                active=self.order, files=facts.files if facts else None,
                list_dir=facts.list_dir if facts else None,
                checksums=facts.checksums if facts else None, is_master=is_master, versions=versions)
        return self.ctx

    def tags(self, key):
        key = str(key).casefold()
        if key not in self.cache:
            item = self.visible.get(key)
            names = set()
            if item is not None:
                if self.masterlist is not None:
                    names |= set(B.tags_for(self.masterlist, item["name"], self._context())["add"])
                try:
                    names |= set(B.read_description_tags(item["path"]))
                except (OSError, ValueError, zlib.error):
                    pass
            self.cache[key] = frozenset(names)
        return self.cache[key]


# ---------------------------------------------------------------- analysis

def scan_order(order, visible):
    """Per-plugin scan of the whole load order: {key: {"name", "path", "masters", "recs"}}."""
    meta = {}
    for name in order:
        key = str(name).casefold()
        item = visible.get(key)
        if item is None or key in meta:
            continue
        data = scan_plugin(item["path"], item["name"])
        meta[key] = {"name": item["name"], "path": str(item["path"]), "masters": data["masters"],
                     "recs": data["recs"], "flags": data["flags"]}
    return meta


def analyse(order, visible, generated, tagger, *, meta=None, progress=None):
    """Classify every conflict record and plan its forwards.

    `generated`: casefolded names of generated plugins; they are never holders (a record whose
    last holder is generated is judged on the non-generated holders, as before). `tagger(key)`
    returns the tag names a plugin carries. Returns counts that always sum to the number of conflict
    records, and `plans`: one entry per record that has at least one forwarded row.
    """
    keys = [str(n).casefold() for n in order if str(n).casefold() in visible]
    meta = scan_order(order, visible) if meta is None else meta
    pos = {k: i for i, k in enumerate(keys)}
    by, gen_by = collections.defaultdict(list), collections.defaultdict(list)
    for pk in keys:
        for rk in meta[pk]["recs"]:
            if rk[0] != pk:
                (gen_by if pk in generated else by)[rk].append(pk)
    cand = [rk for rk, v in by.items() if len(v) >= 2]
    masters = {pk: frozenset(m.casefold() for m in meta[pk]["masters"]) for pk in keys}
    final, final_reason = collections.Counter(), collections.Counter()
    row_class, row_reason = collections.Counter(), collections.Counter()
    plans, errors = [], []
    with Reader(meta) as reader:
        for n, rk in enumerate(cand):
            if progress and n % 2000 == 0:
                progress(n, len(cand))
            ov = sorted(by[rk], key=pos.get)
            origin, rtype = rk[0], rk[2].decode()
            if origin not in meta or rk not in meta[origin]["recs"] or origin not in pos:
                final[R.KEPT] += 1
                final_reason[(R.KEPT, "NO_BASE_IN_DEFINING_MASTER")] += 1
                continue
            winner = ov[-1]
            later_gen = [g for g in gen_by.get(rk, []) if pos[g] > pos[winner]]
            if any(all(o in masters[p] for o in ov if o != p) for p in [winner] + later_gen):
                final[R.RESOLVED] += 1
                final_reason[(R.RESOLVED, "WINNER_OR_LATER_PLUGIN_MASTERS_ALL")] += 1
                continue
            try:
                cache = {}

                def grp(pk, cache=cache, rk=rk):
                    if pk not in cache:
                        cache[pk] = groups_of(reader.record(pk, rk))
                    return cache[pk]
                holders = [origin] + ov
                wg = grp(winner)
                wbg = grp(R.base_plugin(winner, holders, masters, pos))
                per_sub = collections.defaultdict(dict)
                saw_equal = False
                bases = {}
                for loser in ov[:-1]:
                    lbase = R.base_plugin(loser, holders, masters, pos)
                    bases[loser] = lbase
                    bg, lg = grp(lbase), grp(loser)
                    tag_set = tagger(loser)
                    for sub in sorted(set(lg) | set(bg)):
                        lv_, bv_ = lg.get(sub), bg.get(sub)
                        if same(lv_, bv_):
                            continue
                        wv_ = wg.get(sub)
                        if same(lv_, wv_):
                            saw_equal = True
                            continue
                        cov = B.tags_covering(rtype, sub, tag_set)
                        pure = False
                        if sub.encode() in SET_TAGS:
                            pure = R.pure_addition({p[1] for p in (lv_ or ())}, {p[1] for p in (bv_ or ())},
                                                   {p[1] for p in (wv_ or ())})
                        per_sub[sub][loser] = {
                            "tagged": bool(cov),
                            "tag_whitelisted": R.whitelisted(rtype, sub, cov) if cov else False,
                            "value": _view(lv_), "pure_add": pure, "cov": tuple(cov)}
                row_classes, forwards = [], []
                for sub, rows in per_sub.items():
                    kind = R.untagged_kind(wg.get(sub), wbg.get(sub), equal=same)
                    out = R.classify_group(rtype, sub, winner, kind, rows, masters, pos,
                                           R.whitelisted(rtype, sub))
                    for loser, (cls, reason) in out.items():
                        row_class[cls] += 1
                        row_reason[(cls, reason)] += 1
                        row_classes.append(cls)
                        if cls in (R.FORWARD_TAGGED, R.FORWARD_A):
                            forwards.append({"sub": sub, "loser": loser, "class": cls, "reason": reason,
                                             "tags": rows[loser]["cov"], "base": bases[loser]})
                if row_classes:
                    top = R.record_class(row_classes)
                    final_reason[(top, "FROM_ROWS")] += 1
                else:
                    top = R.KEPT
                    final_reason[(R.KEPT, "WINNER_EQUAL_ONLY" if saw_equal else "NO_FIELD_DIFF_ITM_OF_BASE")] += 1
                final[top] += 1
                if forwards:
                    plans.append({"rk": rk, "winner": winner, "holders": holders, "later_gen": later_gen,
                                  "forwards": forwards, "class": top})
            except (OSError, ValueError, zlib.error, struct.error, KeyError, PluginError) as exc:
                errors.append(f"{rk}: {type(exc).__name__}: {exc}")
    total = sum(final.values())
    return {"conflict_records": len(cand), "classes": dict(final), "classes_sum": total,
            "invariant_ok": total == len(cand) - len(errors) and not errors,
            "record_reasons": {f"{k[0]}|{k[1]}": v for k, v in final_reason.items()},
            "row_classes": dict(row_class),
            "row_reasons": {f"{k[0]}|{k[1]}": v for k, v in row_reason.items()},
            "plans": plans, "errors": errors, "meta": meta, "positions": pos, "masters": masters}


# ---------------------------------------------------------------- families

# A family is a group of subrecords that are one logical list or value. Only the primary subrecord
# is a forward target; the others (counters) are regenerated.
FAMILIES = {
    "keywords": {"primary": "KWDA", "subs": ("KSIZ", "KWDA"), "bit": 12},
    "inventory": {"primary": "CNTO", "subs": ("COCT", "CNTO", "COED"), "bit": 8},
    "spells": {"primary": "SPLO", "subs": ("SPCT", "SPLO"), "bit": 3},
    "factions": {"primary": "SNAM", "subs": ("SNAM",), "bit": 2},
    "packages": {"primary": "PKID", "subs": ("PKID",), "bit": 5},
    "outfit": {"primary": "INAM", "subs": ("INAM",), "bit": None},
    "regions": {"primary": "XCLR", "subs": ("XCLR",), "bit": None},
}
SINGLE_SUBS = frozenset({"XCIM", "XCAS", "XEZN", "XLCN", "XCMO", "XILL", "XCCM", "LTMP", "XCLL", "OBND"})
DERIVED_SUBS = frozenset({"KSIZ", "COCT", "COED", "SPCT", "LLCT"})


def family_of(rtype, sub):
    """Family name for a primary subrecord of this record type, else None."""
    for name, fam in FAMILIES.items():
        if fam["primary"] != sub:
            continue
        if name == "outfit" and rtype != "OTFT":
            continue
        if name in ("spells", "factions", "packages") and rtype != "NPC_":
            continue
        return name
    return None


def _items(name, dsubs):
    """[(ident, payload)] of a family from decoded subrecords [(tag, parts)]."""
    items = []
    for tag, parts in dsubs:
        if name == "keywords" and tag == "KWDA":
            items.extend((p.key, None) for p in parts if isinstance(p, F))
        elif name == "inventory":
            if tag == "CNTO":
                items.append([parts[0].key, bytes(parts[1]), None])
            elif tag == "COED" and items:
                items[-1][2] = parts
        elif name == "spells" and tag == "SPLO":
            items.append((parts[0].key, None))
        elif name == "factions" and tag == "SNAM":
            items.append((parts[0].key, bytes(parts[1])))
        elif name == "packages" and tag == "PKID":
            items.append((parts[0].key, None))
        elif name in ("outfit", "regions") and tag in ("INAM", "XCLR"):
            items.extend((p.key, None) for p in parts if isinstance(p, F))
    return [tuple(i) if isinstance(i, list) else i for i in items]


def _build_family(name, items):
    """Decoded subrecords [(tag, parts)] for a family's items, counters regenerated."""
    subs = []
    count = struct.pack("<I", len(items))
    if name == "keywords":
        if items:
            subs = [("KSIZ", [count]), ("KWDA", [F(i[0]) for i in items])]
    elif name == "inventory":
        if items:
            subs.append(("COCT", [count]))
        for ident, payload, coed in items:
            subs.append(("CNTO", [F(ident), payload]))
            if coed:
                subs.append(("COED", coed))
    elif name == "spells":
        if items:
            subs.append(("SPCT", [count]))
        subs.extend(("SPLO", [F(i[0])]) for i in items)
    elif name == "factions":
        subs.extend(("SNAM", [F(i[0]), i[1]]) for i in items)
    elif name == "packages":
        subs.extend(("PKID", [F(i[0])]) for i in items)
    elif name in ("outfit", "regions"):
        if items:
            subs = [("INAM" if name == "outfit" else "XCLR", [F(i[0]) for i in items])]
    return subs


def _modes(name, tags):
    tags = set(tags)
    if name == "keywords":
        return {"merge": True, "add": "Keywords" in tags, "remove": "Keywords" in tags, "change": False}
    if name == "inventory":
        return {"merge": True, "add": "Invent.Add" in tags, "remove": "Invent.Remove" in tags, "change": False}
    if name == "spells":
        return {"merge": True, "add": "Actors.Spells" in tags, "remove": "Actors.Spells" in tags, "change": False}
    if name == "packages":
        return {"merge": True, "add": "Actors.AIPackages" in tags, "remove": "Actors.AIPackages" in tags,
                "change": False}
    if name == "factions":
        return {"merge": True, "add": "Actors.Factions.Add" in tags, "remove": "Actors.Factions.Remove" in tags,
                "change": "Actors.Factions.Change" in tags}
    if name == "outfit":
        return {"merge": True, "add": "Outfits.Add" in tags, "remove": "Outfits.Remove" in tags, "change": False}
    return {"merge": False}


def merge_items(winner_items, base_items, loser_items, *, add, remove, change, ordered):
    """Per-entry list merge the way a Bashed Patch does it: entries the loser added (not in its
    base) are added, entries it removed are removed, entries it changed are updated; the winner's
    own entries stay. `ordered` lists (AI packages) insert an added entry after its predecessor."""
    base_ids = {i[0] for i in base_items}
    loser_ids = {i[0] for i in loser_items}
    base_by = {i[0]: i for i in base_items}
    result = list(winner_items)
    if remove:
        gone = base_ids - loser_ids
        result = [i for i in result if i[0] not in gone]
    if change:
        changed = {i[0]: i for i in loser_items if i[0] in base_by and i != base_by[i[0]]}
        result = [changed.get(i[0], i) for i in result]
    if add:
        have = {i[0] for i in result}
        for at, item in enumerate(loser_items):
            if item[0] in base_ids or item[0] in have:
                continue
            slot = len(result)
            if ordered:
                for prev in reversed(loser_items[:at]):
                    hit = next((j for j, r in enumerate(result) if r[0] == prev[0]), None)
                    if hit is not None:
                        slot = hit + 1
                        break
            result.insert(slot, item)
            have.add(item[0])
    return result


# ---------------------------------------------------------------- building records

def _template_blocks(subs, bit):
    """True when an NPC_ takes this trait from its template (a template flag and a template)."""
    if bit is None:
        return False
    flags, template = None, 0
    for tag, payload in subs:
        if tag == b"ACBS" and len(payload) >= 24:
            flags = struct.unpack_from("<H", payload, 18)[0]
        elif tag == b"TPLT" and len(payload) == 4:
            template = struct.unpack("<I", payload)[0]
    return bool(template and flags is not None and flags & (1 << bit))


def _decode_all(rec, owner_type):
    return [(tag.decode("latin-1"), decode_sub(rec["type"].decode(), tag.decode("latin-1"), payload,
                                               rec["masters"], rec["own"], owner_type))
            for tag, payload in rec["subs"]]


def _decode_all_for(rec, tags, owner_type):
    out = []
    for raw_tag, payload in rec["subs"]:
        name = raw_tag.decode("latin-1")
        if name in tags:
            out.append((name, decode_sub(rec["type"].decode(), name, payload, rec["masters"], rec["own"],
                                         owner_type)))
    return out


SORTED_ARRAYS = (("*", "KWDA"), ("*", "XCLR"), ("OTFT", "INAM"))


def _semantic(rtype, dsubs):
    """Decoded subrecords with set arrays sorted: two records that differ only in the order of a
    keyword, region or outfit array are the same record."""
    out = []
    for tag, parts in dsubs:
        if (("*", tag) in SORTED_ARRAYS or (rtype, tag) in SORTED_ARRAYS) and all(isinstance(p, F) for p in parts):
            parts = sorted(parts, key=lambda f: f.key or ("", 0))
        out.append((tag, list(parts)))
    return out


def _place(rtype, dsubs, new):
    """Insert decoded subrecords `new` where the xEdit definition order puts them."""
    order = ORDER.get(rtype)
    first = new[0][0]
    if not order or first not in order:
        raise Skip("POSITION_UNKNOWN")
    index = order.index(first)
    at = len(dsubs)
    for i, (tag, _p) in enumerate(dsubs):
        if tag not in order:
            raise Skip("POSITION_UNKNOWN")
        if order.index(tag) > index:
            at = i
            break
    return dsubs[:at] + list(new) + dsubs[at:]


def world_cells(path, own):
    """{(origin, object id): world (origin, object id)} for every cell a plugin keeps inside a
    worldspace's children group (types 1, 4, 5). Only group and record headers are read."""
    out = {}
    with open(path, "rb") as f:
        size = os.fstat(f.fileno()).st_size
        tes4 = read_tes4(f, size)
        masters = tes4["masters"]

        def walk(pos, end, world):
            while pos < end:
                f.seek(pos)
                head = f.read(24)
                if len(head) != 24:
                    raise PluginError(f"truncated header at offset {pos}")
                kind, count = head[:4], struct.unpack_from("<I", head, 4)[0]
                if kind == b"GRUP":
                    group_type = struct.unpack_from("<I", head, 12)[0]
                    if group_type == 1:
                        walk(pos + 24, pos + count, resolve(struct.unpack_from("<I", head, 8)[0], masters, own))
                    elif group_type in (4, 5) and world is not None:
                        walk(pos + 24, pos + count, world)
                    pos += count
                else:
                    if kind == b"CELL" and world is not None:
                        key = resolve(struct.unpack_from("<I", head, 12)[0], masters, own)
                        out[key] = world
                    pos += 24 + count

        pos = tes4["start"]
        while pos < size:
            f.seek(pos)
            head = f.read(24)
            count = struct.unpack_from("<I", head, 4)[0]
            if head[:4] == b"GRUP":
                if head[8:12] == b"WRLD" and struct.unpack_from("<I", head, 12)[0] == 0:
                    walk(pos + 24, pos + count, None)
                pos += count
            else:
                pos += 24 + count
    return out


class Worlds:
    """Parent worldspaces of exterior cells: which world a cell is in, and the WRLD record the patch
    carries for it (a whole copy of the last holder, generated plugins included, never forwarded)."""

    def __init__(self, meta, positions, reader, owner_type):
        self.meta, self.positions, self.reader, self.owner_type = meta, positions, reader, owner_type
        self.cells, self.built = {}, {}

    def cell_world(self, pk, rk):
        if pk not in self.cells:
            self.cells[pk] = world_cells(self.meta[pk]["path"], self.meta[pk]["name"])
        return self.cells[pk].get(rk[:2])

    def world(self, wkey):
        if wkey not in self.built:
            try:
                self.built[wkey] = self._build(wkey)
            except Skip as exc:
                self.built[wkey] = exc
        if isinstance(self.built[wkey], Skip):
            raise Skip(self.built[wkey].reason)
        return self.built[wkey]

    def _build(self, wkey):
        rk = (wkey[0], wkey[1], b"WRLD")
        holders = [pk for pk in self.meta if rk in self.meta[pk]["recs"] and not pk.startswith("modops - ")]
        if not holders:
            raise Skip("WORLD_NOT_FOUND")
        base = max(holders, key=lambda pk: self.positions.get(pk, -1))
        rec = self.reader.record(base, rk)
        if rec["flags"] & DELETED:
            raise Skip("WORLD_DELETED")
        if self.meta[base]["flags"] & 0x80 and any(t == b"FULL" for t, _ in rec["subs"]):
            raise Skip("LOCALIZED_WINNER")
        # OFST (cell offsets of the whole worldspace) cannot hold for a patch that carries a few cells
        rec = {**rec, "subs": [(t, p) for t, p in rec["subs"] if t != b"OFST"]}
        dsubs = _decode_all(rec, self.owner_type)
        return {"rk": rk, "type": "WRLD", "header": rec["header"], "flags": rec["flags"], "subs": dsubs,
                "applied": [], "notes": [], "winner": base, "unchanged": False, "changed": ["OFST"],
                "source": base}


def build_record(plan, reader, meta, owner_type, positions, worlds=None):
    """One conflict record's override: {"rk", "type", "header", "flags", "subs", "applied", "notes"}.

    The base of the override is the winner's record, or the last generated plugin's record when a
    generator (DynDOLOD, Occlusion, EasyNPC, PGPatcher) loads after the winner; a group the generator
    changed relative to the winner is never forwarded. Raises Skip for a record that cannot be written
    (unknown layout, deleted or localized winner, unknown world). Groups that cannot be applied are
    listed in "notes" and the rest of the record is still written.
    """
    rk, winner = plan["rk"], plan["winner"]
    rtype = rk[2].decode()
    gens = [g for g in plan["later_gen"] if not g.startswith("modops - ")]
    base_pk = max(gens, key=positions.get) if gens else winner
    wrec = reader.record(base_pk, rk)
    if wrec["flags"] & DELETED:
        raise Skip("WINNER_DELETED")
    if meta[base_pk]["flags"] & 0x80 and any(t in (b"FULL", b"DESC", b"SHRT") for t, _ in wrec["subs"]):
        raise Skip("LOCALIZED_WINNER")  # string ids would be read from the patch's own (absent) tables
    world = grid = None
    if rtype == "CELL":
        data = next((p for t, p in wrec["subs"] if t == b"DATA"), b"")
        if not data:
            raise Skip("CELL_WITHOUT_DATA")
        if not data[0] & 1:
            if worlds is None:
                raise Skip("EXTERIOR_CELL")
            wkey = worlds.cell_world(base_pk, rk)
            if wkey is None:
                raise Skip("EXTERIOR_CELL_WORLD_UNKNOWN")
            xclc = next((p for t, p in wrec["subs"] if t == b"XCLC"), b"")
            if len(xclc) < 8:
                raise Skip("EXTERIOR_CELL_WITHOUT_GRID")
            grid = struct.unpack_from("<ii", xclc)
            world = {"key": wkey, "built": worlds.world(wkey)}
    dsubs = _decode_all(wrec, owner_type)
    original = [(t, list(p)) for t, p in dsubs]
    wgroups = ggroups = None
    if gens:
        wgroups, ggroups = groups_of(reader.record(winner, rk)), groups_of(wrec)
    by_family, by_single, notes, applied, changed = {}, {}, [], [], set()

    def generator_changed(subs):
        return bool(gens) and any(not same(wgroups.get(s), ggroups.get(s)) for s in subs)

    for fw in plan["forwards"]:
        sub = fw["sub"]
        if fw["loser"] in meta[winner]["masters_set"]:
            raise Skip("WINNER_MASTERS_LOSER")  # never forwarded; defensive
        name = family_of(rtype, sub)
        if name:
            by_family.setdefault(name, []).append(fw)
        elif sub in SINGLE_SUBS:
            by_single.setdefault(sub, []).append(fw)
        elif sub in DERIVED_SUBS or sub.startswith("~"):
            continue
        else:
            notes.append({"group": f"{rtype}.{sub}", "reason": "UNSUPPORTED_GROUP"})
    for name, fws in by_family.items():
        fam = FAMILIES[name]
        label = f"{rtype}.{fam['primary']}"
        if _template_blocks(wrec["subs"], fam["bit"]):
            notes.append({"group": label, "reason": "TEMPLATED_NPC_TRAIT"})
            continue
        if generator_changed(fam["subs"]):
            notes.append({"group": label, "reason": "GENERATOR_CHANGED_GROUP"})
            continue
        try:
            present = [t for t, _ in dsubs if t in fam["subs"]]
            current = _items(name, [(t, p) for t, p in dsubs if t in fam["subs"]])
            for fw in sorted(fws, key=lambda x: positions[x["loser"]]):
                lrec = reader.record(fw["loser"], rk)
                loser_items = _items(name, _decode_all_for(lrec, set(fam["subs"]), owner_type))
                modes = _modes(name, fw["tags"]) if fw["class"] == R.FORWARD_TAGGED else {"merge": False}
                if fw["reason"] == "B_PURE_ADDITION":
                    modes = {"merge": True, "add": True, "remove": False, "change": False}
                if modes["merge"]:
                    base_items = _items(name, _decode_all_for(reader.record(fw["base"], rk),
                                                              set(fam["subs"]), owner_type))
                    current = merge_items(current, base_items, loser_items, add=modes["add"],
                                          remove=modes["remove"], change=modes["change"],
                                          ordered=name == "packages")
                else:
                    current = loser_items
                applied.append({"group": label, "loser": fw["loser"], "class": fw["class"],
                                "tags": list(fw["tags"])})
            built = _build_family(name, current)
            if present:
                first = next(i for i, (t, _) in enumerate(dsubs) if t in fam["subs"])
                rest = [s for s in dsubs if s[0] not in fam["subs"]]
                before = sum(1 for s in dsubs[:first] if s[0] not in fam["subs"])
                dsubs = rest[:before] + built + rest[before:]
            elif built:
                dsubs = _place(rtype, dsubs, built)
            changed.update(fam["subs"])
        except Skip as exc:
            notes.append({"group": label, "reason": exc.reason})
    for sub, fws in by_single.items():
        label = f"{rtype}.{sub}"
        if generator_changed([sub]):
            notes.append({"group": label, "reason": "GENERATOR_CHANGED_GROUP"})
            continue
        try:
            fw = max(fws, key=lambda x: positions[x["loser"]])
            new = _decode_all_for(reader.record(fw["loser"], rk), {sub}, owner_type)
            present = [i for i, (t, _) in enumerate(dsubs) if t == sub]
            if present:
                at = present[0]
                dsubs = [s for s in dsubs if s[0] != sub]
                dsubs[at:at] = new
            elif new:
                dsubs = _place(rtype, dsubs, new)
            applied.append({"group": label, "loser": fw["loser"], "class": fw["class"], "tags": list(fw["tags"])})
            changed.add(sub)
        except Skip as exc:
            notes.append({"group": label, "reason": exc.reason})
    unchanged = _semantic(rtype, dsubs) == _semantic(rtype, original)
    return {"rk": rk, "type": rtype, "header": wrec["header"], "flags": wrec["flags"], "subs": dsubs,
            "applied": [] if unchanged else applied, "notes": notes, "winner": winner,
            "unchanged": unchanged, "source": base_pk, "changed": sorted(changed), "world": world,
            "grid": grid}


def record_origins(built):
    origins = {built["rk"][0]} | origins_of(built["subs"])
    if built.get("world"):
        origins |= record_origins(built["world"]["built"])
    return origins


def record_data(built, fid):
    """(FormID, record bytes) of a built override: the base's header minus the compressed flag."""
    body = b"".join(sub_bytes(tag, encode_parts(parts, fid)) for tag, parts in built["subs"])
    header = built["header"]
    flags = struct.unpack_from("<I", header, 8)[0] & ~COMPRESSED
    form_id = fid(built["rk"][:2])
    return form_id, (header[0:4] + struct.pack("<II", len(body), flags) + struct.pack("<I", form_id)
                     + header[16:24] + body)


# ---------------------------------------------------------------- leveled lists

def _lvl_lists(cache, meta, pk):
    if pk not in cache:
        cache[pk] = lv.read_lists(meta[pk]["path"])
    return cache[pk]


def leveled_rows(plans, t11, meta, positions):
    """Rows for leveled lists: T11's untagged rows plus tag-driven Relev/Delev.

    Returns (rows, skipped, tagged) where `tagged` counts the rows the tags changed.
    """
    rows = {r["key"]: r for r in t11["plan"]}
    skipped, cache, tagged = [], {}, 0
    for plan in plans:
        rtype = plan["rk"][2]
        if rtype not in LVL_TYPES:
            continue
        key = plan["rk"][:2]
        fws = [f for f in plan["forwards"] if f["class"] == R.FORWARD_TAGGED
               and {"Relev", "Delev"} & set(f["tags"])]
        if not fws:
            continue
        winner = plan["winner"]
        try:
            wrec = _lvl_lists(cache, meta, winner)["lists"][key]
            row = rows.get(key)
            if row is None:
                row = {"key": key, "type": rtype.decode(), "winner": meta[winner]["name"],
                       "overriders": [], "added": 0, "added_by": {}, "entries": list(wrec["entries"]),
                       "record": wrec}
            else:
                row = dict(row)
                row["entries"] = list(row["entries"])
            record = dict(row["record"])
            record["subs"] = list(record["subs"])
            changed = False
            for fw in sorted({f["loser"] for f in fws}, key=positions.get):
                mine = [f for f in fws if f["loser"] == fw]
                tags = {t for f in mine for t in f["tags"]}
                lrec = _lvl_lists(cache, meta, fw)["lists"][key]
                brec = _lvl_lists(cache, meta, mine[0]["base"])["lists"][key]
                bad = next((r["problems"][0] for r in (wrec, lrec, brec) if r["problems"]), None)
                if bad:
                    raise Skip("LEVELED_" + bad.replace(" ", "_").upper()[:40])
                base_refs = {e[0] for e in brec["entries"]}
                loser_refs = {e[0] for e in lrec["entries"]}
                base_by = {e[0]: (e[1], e[2]) for e in brec["entries"]}
                if "Delev" in tags:
                    gone = base_refs - loser_refs
                    kept = [e for e in row["entries"] if e[0] not in gone]
                    changed |= len(kept) != len(row["entries"])
                    row["entries"] = kept
                if "Relev" in tags:
                    have = {e[0] for e in row["entries"]}
                    for e in lrec["entries"]:
                        if e[0] not in base_by and e[0] not in have:
                            row["entries"].append(e)
                            have.add(e[0])
                            changed = True
                        elif e[0] in base_by and (e[1], e[2]) != base_by[e[0]]:
                            row["entries"] = [(e if x[0] == e[0] else x) for x in row["entries"]]
                            changed = True
                    for tag in (b"LVLD", b"LVLF", b"LVLG"):
                        new = next((p for t, p in lrec["subs"] if t == tag), None)
                        old = next((p for t, p in brec["subs"] if t == tag), None)
                        if new is not None and new != old and any(t == tag for t, _ in record["subs"]):
                            if tag == b"LVLG":
                                record["lvlg"] = lrec["lvlg"]
                            record["subs"] = [(t, new if t == tag else p) for t, p in record["subs"]]
                            changed = True
            if not changed:
                continue
            row["entries"].sort(key=lambda e: e[1])
            if len(row["entries"]) > lv.MAX_ENTRIES:
                raise Skip(f"LEVELED_OVER_{lv.MAX_ENTRIES}_ENTRIES")
            row["record"] = record
            row["tag_driven"] = True
            rows[key] = row
            tagged += 1
        except Skip as exc:
            skipped.append({"record": f"{rtype.decode()} {key[0]}:{key[1]:06X}", "winner": meta[winner]["name"],
                            "reason": exc.reason})
        except (KeyError, PluginError) as exc:
            skipped.append({"record": f"{rtype.decode()} {key[0]}:{key[1]:06X}", "winner": meta[winner]["name"],
                            "reason": f"LEVELED_READ {type(exc).__name__}"})
    return list(rows.values()), skipped, tagged


# ---------------------------------------------------------------- the plugin

def part_name(number):
    return OUTPUT_NAME if number == 1 else f"{MOD_NAME} {number}.esp"


def _block_labels(form_id):
    obj = form_id & 0xffffff
    return obj % 10, (obj // 10) % 10


def _grup(label, group_type, inner):
    label = label if isinstance(label, bytes) else struct.pack("<I", label)
    return b"GRUP" + struct.pack("<I", 24 + len(inner)) + label + struct.pack("<IHHHH", group_type, 0, 0, 0, 0) + inner


def _cell_group(records):
    """Top-level CELL group: interior blocks by FormID digits, sub-blocks, then the records."""
    blocks = {}
    for form_id, data in sorted(records):
        block, sub = _block_labels(form_id)
        blocks.setdefault(block, {}).setdefault(sub, []).append(data)
    inner = b""
    for block in sorted(blocks):
        sub_blocks = b"".join(_grup(sub, 3, b"".join(blocks[block][sub])) for sub in sorted(blocks[block]))
        inner += _grup(block, 2, sub_blocks)
    return _grup(b"CELL", 0, inner)


def exterior_labels(grid):
    """(block label, sub-block label) of an exterior cell at grid (x, y): int16 pairs packed Y then X,
    floor(grid / 32) and floor(grid / 8) (checked against Skyrim.esm's Tamriel groups)."""
    x, y = grid
    return struct.pack("<hh", y // 32, x // 32), struct.pack("<hh", y // 8, x // 8)


def _world_group(worlds, cells, fid):
    """Top-level WRLD group: each world record, then its children group (1) holding the exterior
    cells in block (4) and sub-block (5) groups."""
    inner = b""
    for wkey in sorted(worlds):
        wfid, wdata = record_data(worlds[wkey], fid)
        blocks = {}
        for grid, data in sorted(cells.get(wkey, []), key=lambda c: (c[0][1] // 32, c[0][0] // 32, c[0][1], c[0][0])):
            block, sub = exterior_labels(grid)
            blocks.setdefault(block, {}).setdefault(sub, []).append(data)
        body = b""
        for block in blocks:
            body += _grup(block, 4, b"".join(_grup(sub, 5, b"".join(blocks[block][sub])) for sub in blocks[block]))
        inner += wdata + (_grup(struct.pack("<I", wfid), 1, body) if body else b"")
    return _grup(b"WRLD", 0, inner)


def _origins(kind, item):
    return record_origins(item) if kind == "rec" else lv.row_origins(item)


def build_plugin(items, order, visible, number=1):
    """Bytes of one patch plugin for `items` (built overrides and leveled rows) plus its info."""
    from modops_translate import _tes4_bytes
    position = {str(n).casefold(): i for i, n in enumerate(order)}
    used, worlds = set(), {}
    for kind, item in items:
        used |= _origins(kind, item)
        if kind == "rec" and item.get("world"):
            worlds[item["world"]["key"]] = item["world"]["built"]
    masters = sorted(used, key=lambda k: position.get(k, 0))
    index = {k: i for i, k in enumerate(masters)}

    def fid(key):
        return (index[key[0]] << 24) | key[1] if key else 0

    by_type, cells = collections.defaultdict(list), collections.defaultdict(list)
    for kind, item in items:
        if kind == "rec" and item.get("world"):
            cells[item["world"]["key"]].append((tuple(item["grid"]), record_data(item, fid)[1]))
        elif kind == "rec":
            by_type[item["type"]].append(record_data(item, fid))
        else:
            by_type[item["type"]].append(lv.row_record(item, fid))
    content = b""
    for rtype in sorted(by_type):
        if rtype == "CELL":
            content += _cell_group(by_type[rtype])
        else:
            content += _grup(rtype.encode(), 0, b"".join(d for _f, d in sorted(by_type[rtype])))
    if worlds:
        content += _world_group(worlds, cells, fid)
    raw = [visible[k]["name"].encode("cp1252") + b"\0" for k in masters]
    records = len(items) + len(worlds)
    tes4 = _tes4_bytes(raw, records, description=b"ModOps conflict patch\0")
    keys = sorted((item["rk"] if kind == "rec" else item["key"])[:2] for kind, item in items)
    keys += sorted(b["rk"][:2] for b in worlds.values())
    sources = {}
    for kind, item in items:
        if kind == "rec":
            sources[item["rk"]] = {"plugin": item["source"], "changed": item["changed"]}
            if item.get("world"):
                w = item["world"]["built"]
                sources[w["rk"]] = {"plugin": w["source"], "changed": w["changed"]}
    return tes4 + content, {"name": part_name(number), "records": records,
                            "masters": [visible[k]["name"] for k in masters], "keys": sorted(keys),
                            "sources": sources}


def partition(items, order, visible):
    """Split items into plugins of at most MAX_MASTERS masters, in load-order sequence. An exterior
    cell carries its world's origins, so a part always holds the worldspace record it needs."""
    position = {str(n).casefold(): i for i, n in enumerate(order)}

    def sort_key(entry):
        kind, item = entry
        key = item["rk"][:2] if kind == "rec" else item["key"]
        return (position.get(key[0], 0), key[1])

    parts, current, used = [], [], set()
    dropped = []
    for entry in sorted(items, key=sort_key):
        needs = _origins(*entry)
        unknown = [k for k in needs if k not in visible]
        if unknown:
            dropped.append({"record": _label(entry), "reason": "UNKNOWN_MASTER " + unknown[0]})
            continue
        if len(needs) > MAX_MASTERS:
            dropped.append({"record": _label(entry), "reason": f"MORE_THAN_{MAX_MASTERS}_MASTERS"})
            continue
        if len(used | needs) > MAX_MASTERS:
            parts.append(current)
            current, used = [], set()
        current.append(entry)
        used |= needs
    if current:
        parts.append(current)
    return parts, dropped


def _label(entry):
    kind, item = entry
    key = item["rk"] if kind == "rec" else item["key"]
    return f"{item['type']} {key[0]}:{key[1]:06X}"


def _walk_plugin(f, start, size, masters, name, owner_type):
    """Yield (rtype bytes, key, raw record, parents) for every record, checking each group label:
    interior blocks by FormID digits, exterior blocks by the XCLC grid, children groups by the
    WRLD record before them."""
    seen = []

    def walk(pos, end, chain, world):
        while pos < end:
            f.seek(pos)
            head = f.read(24)
            if len(head) != 24:
                raise ValueError(f"conflict patch: truncated header at offset {pos}")
            kind, count = head[:4], struct.unpack_from("<I", head, 4)[0]
            if kind == b"GRUP":
                label, group_type = head[8:12], struct.unpack_from("<I", head, 12)[0]
                walk(pos + 24, pos + count, chain + [(group_type, label)], world)
                pos += count
                continue
            f.seek(pos)
            raw = f.read(24 + count)
            form_id = struct.unpack_from("<I", head, 12)[0]
            seen.append((kind, form_id, raw, list(chain)))
            pos += 24 + count

    walk(start, size, [], None)
    return seen


def _expect_groups(kind, form_id, raw, chain, world_ids):
    if kind == b"WRLD":
        if chain != [(0, b"WRLD")]:
            raise ValueError("conflict patch: WRLD record outside the WRLD group")
        world_ids.append(form_id)
        return
    if kind == b"CELL":
        body = raw[24:]
        data = next((p for t, p in iter_subrecords(body) if t == b"DATA"), b"\0")
        if data[0] & 1:
            block, sub = _block_labels(form_id)
            want = [(0, b"CELL"), (2, struct.pack("<I", block)), (3, struct.pack("<I", sub))]
        else:
            xclc = next((p for t, p in iter_subrecords(body) if t == b"XCLC"), b"")
            if len(xclc) < 8 or not world_ids:
                raise ValueError("conflict patch: exterior cell without a grid or a world")
            grid = struct.unpack_from("<ii", xclc)
            block, sub = exterior_labels(grid)
            want = [(0, b"WRLD"), (1, struct.pack("<I", world_ids[-1])), (4, block), (5, sub)]
        if chain != want:
            raise ValueError(f"conflict patch: CELL {form_id:08X} is in the wrong group")
        return
    if chain != [(0, kind)]:
        raise ValueError(f"conflict patch: {kind.decode()} record in the wrong group")


def validate_plugin(path, expected, order, visible, owner_type=None, meta=None):
    """Re-parse a written plugin with the toolkit's parser. Record count, masters, the group
    hierarchy and every record must be exact: each record is decoded through the layout table and
    encoded again (byte-identical), and with `meta` every subrecord the patch did not forward must
    resolve to the same FormIDs as in the plugin the record was copied from."""
    from modops_stability import eligibility, scan_formids
    path = Path(path)
    with path.open("rb") as f:
        size = path.stat().st_size
        tes4 = read_tes4(f, size)
        present = {str(n).casefold() for n in order}
        bad = [m for m in tes4["masters"] if m.casefold() not in present]
        if bad:
            raise ValueError("conflict patch masters not in the load order: " + ", ".join(bad))
        if [m.casefold() for m in tes4["masters"]] != [m.casefold() for m in expected["masters"]]:
            raise ValueError("conflict patch masters differ from the plan")
        records = _walk_plugin(f, tes4["start"], size, tes4["masters"], path.name, owner_type)
    index_of = {m.casefold(): i for i, m in enumerate(tes4["masters"])}

    def fid(key):
        return (index_of[key[0]] << 24) | key[1]

    keys, world_ids = [], []
    sources = expected.get("sources") if meta is not None else None
    reader = Reader(meta) if sources else None
    try:
        for kind, form_id, raw, chain in records:
            flags = struct.unpack_from("<I", raw, 8)[0]
            key = resolve(form_id, tes4["masters"], path.name)
            keys.append(key[:2])
            if flags & COMPRESSED:
                raise ValueError("conflict patch record is compressed")
            _expect_groups(kind, form_id, raw, chain, world_ids)
            if kind in LVL_TYPES:
                continue
            rtype = kind.decode()
            parts = [(t.decode("latin-1"), decode_sub(rtype, t.decode("latin-1"), p, tes4["masters"],
                                                      path.name, owner_type))
                     for t, p in iter_subrecords(raw[24:])]
            again = b"".join(sub_bytes(t, encode_parts(p, fid)) for t, p in parts)
            if again != raw[24:]:
                raise ValueError(f"conflict patch record {rtype} {form_id:08X} is not byte-identical on re-parse")
            if sources:
                src = sources.get(key[:2] + (kind,))
                if src is None:
                    raise ValueError(f"conflict patch record {rtype} {form_id:08X} has no recorded source")
                srec = reader.record(src["plugin"], key[:2] + (kind,))
                other = _decode_all({**srec, "subs": [(t, p) for t, p in srec["subs"] if t != b"OFST"]}, owner_type)
                skip = set(src["changed"])
                mine = [(t, p) for t, p in parts if t not in skip]
                theirs = [(t, p) for t, p in other if t not in skip]
                if mine != theirs:
                    raise ValueError(f"conflict patch record {rtype} {form_id:08X} differs from its source "
                                     f"{src['plugin']} outside the forwarded groups")
    finally:
        if reader:
            reader.close()
    if len(keys) != expected["records"] or tes4["records"] != expected["records"]:
        raise ValueError(f"conflict patch record count {len(keys)}/{tes4['records']} differs from the plan "
                         f"({expected['records']})")
    if sorted(keys) != expected["keys"]:
        raise ValueError("conflict patch record set differs from the plan")
    if not tes4["flags"] & 0x200:
        raise ValueError("conflict patch plugin is not ESL-flagged")
    info = scan_formids(path)
    ok, reason = eligibility({**info, "flags": 0})
    if not ok or info["new_records"]:
        raise ValueError("conflict patch plugin is not light-eligible: " + reason)
    if any(k[0] not in present for k in keys):
        raise ValueError("conflict patch overrides a record of a plugin outside the load order")
    return {"records": len(keys), "masters": tes4["masters"]}


def type_lookup(meta):
    """owner_type(key): record type of a record in its defining plugin, read lazily and cached."""
    cache = {}

    def owner_type(key):
        origin = key[0]
        if origin not in cache:
            table = {}
            item = meta.get(origin)
            if item is not None:
                with open(item["path"], "rb") as f:
                    size = os.path.getsize(item["path"])
                    tes4 = read_tes4(f, size)
                    count = len(tes4["masters"])
                    for _pos, kind, _flags, form_id, _end, _dial in iter_records(f, size, tes4["start"]):
                        if form_id and (form_id >> 24) == count:
                            table[form_id & 0xffffff] = kind.decode()
            cache[origin] = table
        return cache[origin].get(key[1])
    return owner_type


def run(order, visible, generated, tagger, *, meta=None, progress=None):
    """Analyse, build and partition. Returns the plan: parts [(items)], skipped, counts, T11 summary."""
    analysis = analyse(order, visible, generated, tagger, meta=meta, progress=progress)
    meta, positions = analysis["meta"], analysis["positions"]
    for pk, item in meta.items():
        item["masters_set"] = frozenset(m.casefold() for m in item["masters"])
    owner_type = type_lookup(meta)
    items, skipped, reasons, applied_rows, notes = [], [], collections.Counter(), collections.Counter(), []
    with Reader(meta) as reader:
        worlds = Worlds(meta, positions, reader, owner_type)
        for plan in analysis["plans"]:
            if plan["rk"][2] in LVL_TYPES:
                continue
            rtype = plan["rk"][2].decode()
            try:
                built = build_record(plan, reader, meta, owner_type, positions, worlds)
            except Skip as exc:
                reasons[exc.reason] += 1
                skipped.append({"record": f"{rtype} {plan['rk'][0]}:{plan['rk'][1]:06X}",
                                "winner": meta[plan["winner"]]["name"], "reason": exc.reason})
                continue
            except (OSError, ValueError, zlib.error, struct.error, PluginError, KeyError) as exc:
                skipped.append({"record": f"{rtype} {plan['rk'][0]}:{plan['rk'][1]:06X}",
                                "winner": meta[plan["winner"]]["name"],
                                "reason": f"READ_ERROR {type(exc).__name__}: {exc}"})
                continue
            notes.extend({"record": f"{rtype} {plan['rk'][0]}:{plan['rk'][1]:06X}", **n} for n in built["notes"])
            if built["unchanged"]:
                reasons["NO_CHANGE"] += 1
                continue
            items.append(("rec", built))
            for row in built["applied"]:
                applied_rows[row["class"]] += 1
    t11 = lv.analyse(order, visible, exclude=(OUTPUT_NAME,))
    lvl, lvl_skipped, lvl_tagged = leveled_rows(analysis["plans"], t11, meta, positions)
    skipped.extend({"record": s["record"], "winner": s["winner"], "reason": s["reason"]} for s in t11["skipped"])
    skipped.extend(lvl_skipped)
    items.extend(("lvl", row) for row in lvl)
    parts, dropped = partition(items, order, visible)
    skipped.extend(dropped)
    return {"analysis": analysis, "items": items, "parts": parts, "skipped": skipped,
            "skip_reasons": dict(reasons), "group_notes": notes, "applied_rows": dict(applied_rows),
            "leveled": {"t11_records": len(t11["plan"]),
                        "t11_entries": sum(r["added"] for r in t11["plan"]),
                        "records": len(lvl), "tag_driven_records": lvl_tagged,
                        "entries": sum(len(r["entries"]) for r in lvl)},
            "t11": t11}


def summarize(result):
    """Small JSON-able report of a run()."""
    analysis = result["analysis"]
    by_type = collections.Counter(i["type"] for _k, i in result["items"])
    by_class = collections.Counter()
    for kind, item in result["items"]:
        if kind == "rec":
            for row in item["applied"]:
                by_class[row["class"]] += 1
    reasons = collections.Counter(s["reason"].split(" ")[0] if not s["reason"].startswith("UNKNOWN_LAYOUT")
                                  else s["reason"] for s in result["skipped"])
    return {"conflict_records": analysis["conflict_records"], "classes": analysis["classes"],
            "classes_sum": analysis["classes_sum"], "invariant_ok": analysis["invariant_ok"],
            "written": len(result["items"]), "written_by_type": dict(by_type),
            "forwarded_rows_applied": dict(by_class), "leveled": result["leveled"],
            "plugins": len(result["parts"]), "skipped": len(result["skipped"]),
            "skip_reasons": dict(reasons.most_common(40)), "skipped_rows": result["skipped"][:50],
            "group_notes": collections.Counter(n["reason"] for n in result["group_notes"]).most_common(20),
            "errors": analysis["errors"][:20]}


# ---------------------------------------------------------------- fingerprint

def rules_digest():
    blob = json.dumps({"version": VERSION, "leveled": lv.VERSION, "whitelist": R.WHITELIST_TAGS,
                       "facts": B.TAG_FACTS, "layout": LAYOUT, "order": ORDER,
                       "normalize": NORMALIZE_ARRAYS, "sorted": SORTED_ARRAYS, "families": FAMILIES,
                       "singles": SINGLE_SUBS},
                      sort_keys=True, default=lambda o: sorted(o) if isinstance(o, (set, frozenset)) else str(o))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


# Plugins the LOD tools generate. The patch takes them as bases, so a patch rebuilt only because of
# them must not stale LOD again (E2): lod_input_fingerprint leaves them out.
LOD_OUTPUT_PLUGINS = frozenset(("dyndolod.esp", "dyndolod.esm", "occlusion.esp"))


def lod_input_fingerprint(order, visible, masterlist_sha=None, switch=True, cache=None):
    """fingerprint() without the LOD output plugins (DynDOLOD.esp, Occlusion.esp, ...)."""
    return fingerprint(order, visible, masterlist_sha, switch, cache, skip_names=LOD_OUTPUT_PLUGINS)


def fingerprint(order, visible, masterlist_sha=None, switch=True, cache=None, skip_names=()):
    """Digest of everything the patch depends on: the masterlist sha256, the active plugins with
    their sha256 (`cache` maps path -> [size, mtime_ns, sha256]), the rules and TAG_FACTS version
    and the scale switch. Every "ModOps - *" output is excluded (the patch's own fill, Face Forward,
    the lstring repair), so a rebuild of those never changes it."""
    rows, used = [], set()
    for name in order:
        key = str(name).casefold()
        item = visible.get(key)
        if item is None or key.startswith("modops - ") or key in skip_names:
            continue
        used.add(str(item["path"]))
        rows.append([name, lv._plugin_sha(item["path"], cache)])
    if cache is not None:
        for stale in [k for k in cache if k not in used]:
            del cache[stale]
    blob = json.dumps({"rules": rules_digest(), "masterlist": masterlist_sha, "scale": bool(switch),
                       "plugins": rows}, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()
