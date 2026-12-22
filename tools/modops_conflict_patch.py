"""P3-T12g: the generated "ModOps - Conflict Patch.esp" (a Bashed Patch style plugin)."""
import collections, datetime, hashlib, json, os, struct, zlib
from pathlib import Path
import modops_bashtags as B
import modops_conflict_rules as R
import modops_leveled as lv
from modops_conflicts import (COMPRESSED, PluginError, decompress_record, iter_records, iter_subrecords,
                              pack_grup, pack_record, pack_subrecord, read_tes4, resolve_formid, stat_sha256)
from modops_decision_engine import compact_masters, read_record, tes4_bytes as _tes4_bytes
from modops_shared import read_json
MOD_NAME = "ModOps - Conflict Patch"
OUTPUT_NAME, RECEIPT_SCHEMA = "ModOps - Conflict Patch.esp", "modops.conflict-patch-receipt.v1"
RECEIPT_NAME = ".modops-generate.json"
VERSION, MAX_MASTERS, DELETED = 4, 253, 0x20
LVL_TYPES, PLAYER = (b"LVLI", b"LVLN", b"LVSP"), ("skyrim.esm", 7, b"NPC_")  # any Player override breaks its FaceGen tint
SKIP_TYPES = {b"REFR", b"ACHR", b"ACRE", b"PGRE", b"PMIS", b"PARW", b"PBAR", b"PBEA", b"PCON", b"PFLA", b"PHZD", b"NAVM", b"NAVI", b"LAND", b"TES4"}
RAW_TAGS = {b"EDID", b"FULL", b"DESC", b"MODL", b"MODT", b"MODC", b"MODS", b"ICON", b"MICO", b"VMAD", b"NAM1"}
RAW_CNAM_TYPES = {b"BOOK", b"INFO", b"QUST", b"MESG", b"DIAL"}
NORMALIZE_ARRAYS = True
SET_TAGS = {b"CNTO", b"COED", b"XCLR", b"KWDA", b"SPLO", b"PKID", b"PRKR", b"PRKZ", b"LVLO", b"SNAM"}
class Skip(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason
def _raw(size=None): return ("raw", size)
def _fid(size=4, offsets=(0,)): return ("fid", size, tuple(offsets))
def _arr(element=4, offsets=(0,)): return ("arr", element, tuple(offsets))
def _lstr(): return ("lstr",)
def _sized(table): return ("sized", tuple(sorted((s, tuple(o)) for s, o in table.items())))
_MODEL = {"MODL": _raw(), "MODT": _raw(), "MODS": ("alttex",)}
_ICON = {"ICON": _raw(), "MICO": _raw()}
_DEST = {"DEST": _raw(8), "DSTD": _fid(20, (8, 12)), "DMDL": _raw(), "DMDT": _raw(), "DMDS": ("alttex",), "DSTF": _raw(0)}
_KEYS = {"KSIZ": _raw(4), "KWDA": _arr()}
_EFFECTS = {"EFID": _fid(), "EFIT": _raw(12), "CTDA": ("ctda",), "CIS1": _raw(), "CIS2": _raw()}
_SOUNDS = {"YNAM": _fid(), "ZNAM": _fid()}
_CNTO = {"COCT": _raw(4), "CNTO": _fid(8, (0,)), "COED": ("coed",)}
LAYOUT = {
    "CELL": {"EDID": _raw(), "FULL": _lstr(), "DATA": _raw(), "XCLC": _raw(12), "XCLL": _raw(), "TVDT": _raw(), "MHDT": _raw(), "LTMP": _fid(), "LNAM": _raw(), "XCLW": _raw(4), "XNAM": _raw(), "XCLR": _arr(), "XLCN": _fid(), "XWCN": _raw(), "XWCS": _raw(), "XWCU": _raw(), "XCWT": _fid(), "XOWN": _fid(), "XRNK": _raw(4), "XGLB": _fid(), "XILL": _fid(), "XWEM": _raw(), "XCCM": _fid(), "XCAS": _fid(), "XEZN": _fid(), "XCMO": _fid(), "XCIM": _fid()},
    "OTFT": {"EDID": _raw(), "INAM": _arr()}, "QUST": {"EDID": _raw(), "VMAD": ("vmad",), "DNAM": _raw(12), "QTGL": _fid(), "NEXT": _raw(0), "ANAM": _raw(4), "ALST": _raw(4), "ALID": _raw(), "FNAM": _raw(4), "ALPC": _fid(), "VTCK": _fid(), "ALED": _raw(0)}, "COBJ": {"EDID": _raw(), **_CNTO, "CTDA": ("ctda",), "CIS1": _raw(), "CIS2": _raw(), "CNAM": _fid(), "BNAM": _fid(), "NAM1": _raw(2)},
    "NPC_": {"EDID": _raw(), "VMAD": ("vmad",), "OBND": _raw(12), "ACBS": _raw(24), "SNAM": _fid(8, (0,)), "INAM": _fid(), "VTCK": _fid(), "TPLT": _fid(), "RNAM": _fid(), "SPCT": _raw(4), "SPLO": _fid(), "WNAM": _fid(), "ANAM": _fid(), "ATKR": _fid(), "SPOR": _fid(), "OCOR": _fid(), "GWOR": _fid(), "ECOR": _fid(), "PRKZ": _raw(4), "PRKR": _fid(8, (0,)), **_CNTO, "AIDT": _raw(20), "PKID": _fid(), **_KEYS, "CNAM": _fid(), "FULL": _lstr(), "SHRT": _lstr(), "DATA": _raw(0), "DNAM": _raw(), "PNAM": _fid(), "HCLF": _fid(), "ZNAM": _fid(), "GNAM": _fid(), "NAM5": _raw(), "NAM6": _raw(4), "NAM7": _raw(4), "NAM8": _raw(4), "CSCR": _fid(), "DOFT": _fid(), "SOFT": _fid(), "DPLT": _fid(), "CRIF": _fid(), "FTST": _fid(), "QNAM": _raw(12), "NAM9": _raw(), "NAMA": _raw(16), "TINI": _raw(2), "TINC": _raw(4), "TINV": _raw(4), "TIAS": _raw(2)},
    "ARMO": {"EDID": _raw(), "VMAD": ("vmad",), "OBND": _raw(12), "FULL": _lstr(), "EITM": _fid(), "EAMT": _raw(2), "MOD2": _raw(), "MO2T": _raw(), "MOD4": _raw(), "MO4T": _raw(), "ICO2": _raw(), "MIC2": _raw(), "BOD2": _raw(), "BODT": _raw(), **_ICON, **_SOUNDS, "BMCT": _raw(), "ETYP": _fid(), "BIDS": _fid(), "BAMT": _fid(), "RNAM": _fid(), **_KEYS, "DESC": _lstr(), "MODL": _fid(), "DATA": _raw(8), "DNAM": _raw(4), "TNAM": _fid()},
    "WRLD": {"EDID": _raw(), "RNAM": ("wrnam",), "MHDT": _raw(), "FULL": _lstr(), "WCTR": _raw(4), "LTMP": _fid(), "XEZN": _fid(), "XLCN": _fid(), "WNAM": _fid(), "PNAM": _raw(2), "CNAM": _fid(), "NAM2": _fid(), "NAM3": _fid(), "NAM4": _raw(4), "DNAM": _raw(8), "ICON": _raw(), "MODL": _raw(), "MODT": _raw(), "MNAM": _raw(), "ONAM": _raw(16), "NAMA": _raw(4), "DATA": _raw(1), "NAM0": _raw(8), "NAM9": _raw(8), "ZNAM": _fid(), "NNAM": _raw(), "XNAM": _raw(), "TNAM": _raw(), "UNAM": _raw(), "XWEM": _raw()}, "ACTI": {"EDID": _raw(), "VMAD": ("vmad",), "OBND": _raw(12), "FULL": _lstr(), **_MODEL, **_DEST, **_KEYS, "PNAM": _raw(4), "SNAM": _fid(), "VNAM": _fid(), "WNAM": _fid(), "RNAM": _lstr(), "FNAM": _raw(2), "KNAM": _fid()}, "ALCH": {"EDID": _raw(), "OBND": _raw(12), "FULL": _lstr(), **_KEYS, "DESC": _lstr(), **_MODEL, **_DEST, **_ICON, **_SOUNDS, "ETYP": _fid(), "DATA": _raw(4), "ENIT": _fid(20, (8, 16)), **_EFFECTS}, "BOOK": {"EDID": _raw(), "VMAD": ("vmad",), "OBND": _raw(12), "FULL": _lstr(), **_MODEL, **_ICON, "DESC": _lstr(), **_DEST, **_SOUNDS, **_KEYS, "DATA": ("book",), "INAM": _fid(), "CNAM": _lstr()}, "CONT": {"EDID": _raw(), "VMAD": ("vmad",), "OBND": _raw(12), "FULL": _lstr(), **_MODEL, **_CNTO, **_DEST, "DATA": _raw(5), "SNAM": _fid(), "QNAM": _fid()},
    "SLGM": {"EDID": _raw(), "OBND": _raw(12), "FULL": _lstr(), **_MODEL, **_ICON, **_DEST, **_SOUNDS, **_KEYS, "DATA": _raw(8), "SOUL": _raw(1), "SLCP": _raw(1), "NAM0": _fid()}, "LIGH": {"EDID": _raw(), "VMAD": ("vmad",), "OBND": _raw(12), "FULL": _lstr(), **_MODEL, **_DEST, **_ICON, "DATA": _raw(), "FNAM": _raw(4), "SNAM": _fid(), "LNAM": _fid()}, "LCTN": {"EDID": _raw(), "ACPR": _arr(12, (0, 4)), "LCPR": _arr(12, (0, 4)), "RCPR": _arr(), "ACUN": _arr(12, (0, 4, 8)), "LCUN": _arr(12, (0, 4, 8)), "RCUN": _arr(), "ACSR": _arr(16, (0, 4, 8)), "LCSR": _arr(16, (0, 4, 8)), "RCSR": _arr(), "ACEC": _fid(None, (0,)), "LCEC": _fid(None, (0,)), "RCEC": _fid(None, (0,)), "ACID": _arr(), "LCID": _arr(), "ACEP": _arr(12, (0, 4)), "LCEP": _arr(12, (0, 4)), "FULL": _lstr(), **_KEYS, "PNAM": _fid(), "NAM1": _fid(), "FNAM": _fid(), "MNAM": _fid(), "RNAM": _raw(4), "NAM0": _fid(), "CNAM": _raw(4)}, "INGR": {"EDID": _raw(), "VMAD": ("vmad",), "OBND": _raw(12), "FULL": _lstr(), **_KEYS, **_MODEL, **_ICON, **_DEST, "ETYP": _fid(), **_SOUNDS, "DATA": _raw(8), "ENIT": _raw(8), **_EFFECTS}, "SCRL": {"EDID": _raw(), "OBND": _raw(12), "FULL": _lstr(), **_KEYS, "MDOB": _fid(), "ETYP": _fid(), "DESC": _lstr(), **_MODEL, **_DEST, **_SOUNDS, "DATA": _raw(8), "SPIT": _fid(36, (32,)), **_EFFECTS}, "MGEF": {"EDID": _raw(), "VMAD": ("vmad",), "FULL": _lstr(), "MDOB": _fid(), **_KEYS, "DATA": _fid(152, (8, 24, 32, 36, 72, 76, 92, 96, 100, 108, 116, 120, 124, 128, 132, 136)), "ESCE": _fid(), "SNDD": _arr(8, (4,)), "DNAM": _lstr(), "CTDA": ("ctda",), "CIS1": _raw(), "CIS2": _raw()}, "WEAP": {"EDID": _raw(), "VMAD": ("vmad",), "OBND": _raw(12), "FULL": _lstr(), **_MODEL, **_ICON, "EITM": _fid(), "EAMT": _raw(2), **_DEST, "ETYP": _fid(), "BIDS": _fid(), "BAMT": _fid(), **_SOUNDS, **_KEYS, "DESC": _lstr(), "MOD3": _raw(), "MO3T": _raw(), "MO3S": ("alttex",), "NNAM": _raw(), "INAM": _fid(), "WNAM": _fid(), "SNAM": _fid(), "XNAM": _fid(), "NAM7": _fid(), "TNAM": _fid(), "UNAM": _fid(), "NAM9": _fid(), "NAM8": _fid(), "DATA": _raw(10), "DNAM": _raw(), "CRDT": _sized({24: (16,), 16: (12,)}), "VNAM": _raw(4), "CNAM": _fid()},
}
_O_MODEL, _O_DEST, _O_EFFECTS = "MODL MODT MODS", "DEST DSTD DMDL DMDT DMDS DSTF", "EFID EFIT CTDA CIS1 CIS2"
ORDER = {k: v.split() for k, v in {
    "CELL": "EDID FULL DATA XCLC XCLL TVDT MHDT LTMP LNAM XCLW XNAM XCLR XLCN XWCN XWCS XWCU XCWT XOWN XRNK XGLB XILL XWEM XCCM XCAS XEZN XCMO XCIM", "OTFT": "EDID INAM", "COBJ": "EDID COCT CNTO COED CTDA CIS1 CIS2 CNAM BNAM NAM1",
    "NPC_": "EDID VMAD OBND ACBS SNAM INAM VTCK TPLT RNAM SPCT SPLO DEST WNAM ANAM ATKR ATKD ATKE SPOR OCOR GWOR ECOR PRKZ PRKR COCT CNTO COED AIDT PKID KSIZ KWDA CNAM FULL SHRT DATA DNAM PNAM HCLF ZNAM GNAM NAM5 NAM6 NAM7 NAM8 CSDT CSDI CSDC CSCR DOFT SOFT DPLT CRIF FTST QNAM NAM9 NAMA TINI TINC TINV TIAS",
    "ARMO": "EDID VMAD OBND FULL EITM EAMT MOD2 MO2T MO2S ICON MICO MOD4 MO4T MO4S ICO2 MIC2 BOD2 BODT DEST YNAM ZNAM BMCT ETYP BIDS BAMT RNAM KSIZ KWDA DESC MODL DATA DNAM TNAM",
    "ACTI": f"EDID VMAD OBND FULL {_O_MODEL} {_O_DEST} KSIZ KWDA PNAM SNAM VNAM WNAM RNAM FNAM KNAM", "ALCH": f"EDID OBND FULL KSIZ KWDA DESC {_O_MODEL} {_O_DEST} ICON MICO YNAM ZNAM ETYP DATA ENIT {_O_EFFECTS}", "BOOK": f"EDID VMAD OBND FULL {_O_MODEL} ICON MICO DESC {_O_DEST} YNAM ZNAM KSIZ KWDA DATA INAM CNAM", "CONT": f"EDID VMAD OBND FULL {_O_MODEL} COCT CNTO COED {_O_DEST} DATA SNAM QNAM",
    "SLGM": f"EDID OBND FULL {_O_MODEL} ICON MICO {_O_DEST} YNAM ZNAM KSIZ KWDA DATA SOUL SLCP NAM0", "LCTN": "EDID ACPR LCPR RCPR ACUN LCUN RCUN ACSR LCSR RCSR ACEC LCEC RCEC ACID LCID ACEP LCEP FULL KSIZ KWDA PNAM NAM1 FNAM MNAM RNAM NAM0 CNAM", "INGR": f"EDID VMAD OBND FULL KSIZ KWDA {_O_MODEL} ICON MICO {_O_DEST} ETYP YNAM ZNAM DATA ENIT {_O_EFFECTS}", "LIGH": f"EDID VMAD OBND {_O_MODEL} {_O_DEST} FULL ICON MICO DATA FNAM SNAM LNAM",
    "MGEF": f"EDID VMAD FULL MDOB KSIZ KWDA DATA ESCE SNDD DNAM {_O_EFFECTS[10:]}", "SCRL": f"EDID OBND FULL KSIZ KWDA MDOB ETYP DESC {_O_MODEL} {_O_DEST} YNAM ZNAM DATA SPIT {_O_EFFECTS}", "WEAP": f"EDID VMAD OBND FULL {_O_MODEL} ICON MICO EITM EAMT {_O_DEST} ETYP BIDS BAMT YNAM ZNAM KSIZ KWDA DESC MOD3 MO3T MO3S NNAM INAM WNAM SNAM XNAM NAM7 TNAM UNAM NAM9 NAM8 DATA DNAM CRDT VNAM CNAM",
}.items()}
def layout(rtype, sub): return LAYOUT.get(rtype, {}).get(sub)
class F:
    __slots__ = ("key",)
    def __init__(self, key): self.key = key
    def __eq__(self, other): return isinstance(other, F) and self.key == other.key
    def __hash__(self): return hash(self.key)
    def __repr__(self): return f"F({self.key})"
def resolve(form_id, masters, own):
    try: return resolve_formid(form_id, masters, own)
    except PluginError: raise Skip(f"FORMID_MASTER_INDEX_{(form_id >> 24) & 0xff}")
_CTDA_SPEC = {"rn": (1, 27, 32, 42, 43, 44, 45, 53, 66, 99, 122, 136, 161, 162, 172, 259, 261, 370, 403, 408, 414, 449, 463, 477, 513, 515, 516, 517, 518, 522, 523, 524, 525, 584, 624, 630, 639, 652, 678, 705, 719, 720), "fr": (60, 230), "rf": (180, 258, 603, 650), "nf": (181, 576, 596, 600, 601, 604, 605, 608, 610), "ff": (280, 410, 591, 592, 606), "rr": (577,), "nv": (407,), "fn": (47, 56, 58, 59, 67, 68, 69, 71, 72, 73, 74, 79, 84, 117, 129, 130, 132, 149, 152, 163, 182, 193, 195, 197, 199, 214, 223, 228, 246, 248, 250, 262, 264, 278, 310, 359, 362, 366, 372, 373, 375, 376, 378, 398, 409, 426, 444, 445, 448, 450, 459, 465, 479, 493, 501, 533, 534, 535, 543, 550, 552, 560, 561, 562, 563, 565, 579, 595, 617, 625, 629, 651, 660, 682, 691, 693, 697, 699, 707, 713, 722), "nn": (0, 5, 6, 8, 10, 11, 12, 14, 18, 24, 25, 26, 35, 36, 39, 41, 46, 48, 49, 50, 61, 62, 63, 64, 65, 70, 75, 77, 80, 81, 91, 98, 101, 102, 103, 106, 107, 108, 109, 110, 111, 112, 116, 118, 123, 125, 127, 128, 131, 133, 134, 135, 141, 142, 143, 144, 145, 146, 147, 148, 150, 153, 154, 157, 159, 170, 175, 176, 185, 190, 192, 203, 215, 219, 224, 225, 226, 227, 229, 235, 237, 242, 244, 247, 249, 254, 255, 263, 265, 266, 267, 274, 277, 282, 285, 286, 287, 288, 289, 300, 304, 305, 306, 309, 312, 313, 314, 315, 318, 320, 323, 325, 327, 329, 332, 338, 339, 353, 354, 358, 360, 361, 365, 367, 368, 381, 390, 391, 396, 397, 402, 415, 416, 427, 429, 430, 432, 434, 435, 437, 446, 447, 453, 454, 458, 470, 473, 476, 487, 488, 491, 494, 495, 497, 499, 500, 503, 508, 519, 520, 521, 528, 530, 547, 554, 555, 566, 567, 568, 569, 570, 571, 572, 574, 580, 589, 590, 594, 597, 598, 602, 611, 612, 613, 614, 615, 616, 618, 619, 620, 621, 622, 623, 626, 627, 631, 632, 633, 635, 636, 637, 638, 640, 641, 642, 644, 645, 646, 647, 654, 655, 656, 657, 659, 664, 672, 673, 674, 675, 676, 680, 681, 683, 684, 692, 694, 696, 698, 700, 701, 702, 703, 704, 706, 709, 710, 711, 714, 715, 716, 718, 721, 723, 724, 725, 726, 730, 731, 732, 733, 734, 735, 1024, 1025, 1026, 1027, 1028)}
CTDA_FUNCTIONS = {k: v for v, ks in _CTDA_SPEC.items() for k in ks}
VATS_FORMID_PARAMS = frozenset({0, 1, 2, 3, 9, 10})
def _ctda_offsets(payload, rtype, tag):
    if len(payload) not in (28, 32): raise Skip(f"LAYOUT_SIZE {rtype}.{tag}")
    kind, function = payload[0], struct.unpack_from("<H", payload, 8)[0]
    if (codes := CTDA_FUNCTIONS.get(function)) is None: raise Skip(f"CTDA_FUNCTION_UNKNOWN {function}")
    offsets = [4] if kind & 0x04 else []
    param1 = struct.unpack_from("<i", payload, 12)[0]
    for at, code in ((12, codes[0]), (16, codes[1])):
        if (code == "r" and not kind & 0x0a) or code == "f" or (code == "v" and param1 in VATS_FORMID_PARAMS): offsets.append(at)
    if struct.unpack_from("<I", payload, 20)[0] == 2: offsets.append(24)
    return tuple(sorted(offsets))
def _vmad_scan(raw, rtype="?", tag="VMAD", strict_end=False):
    pos, end, offsets = 0, len(raw), []
    def take(n):
        nonlocal pos
        if n < 0 or pos + n > end: raise Skip(f"LAYOUT_SIZE {rtype}.{tag}")
        pos += n
        return pos - n
    num = lambda fmt: struct.unpack_from(fmt, raw, take(struct.calcsize(fmt)))[0]
    s = lambda: raw[take(num("<H")):pos].decode("latin-1")
    num("<h")
    if (fmt := num("<h")) not in (1, 2): raise Skip(f"LAYOUT_SIZE {rtype}.{tag}")
    scripts = []
    for _ in range(num("<H")):
        name, _fl, count_at, count, props = s(), take(1), pos, num("<H"), {}
        for _ in range(count):
            pname, kind, _fl2, at, alias = s(), num("<B"), take(1), None, None
            if kind == 1: offsets.append((start := take(8)) + (0 if fmt == 1 else 4))
            elif kind == 2: s()
            elif kind in (3, 4, 5): take(1 if kind == 5 else 4)
            elif kind in (11, 12, 13, 14, 15):
                for _ in range(num("<I")):
                    if kind == 11: offsets.append(take(8) + (0 if fmt == 1 else 4))
                    elif kind == 12: s()
                    else: take(1 if kind == 15 else 4)
            elif kind != 0: raise Skip(f"LAYOUT_SIZE {rtype}.{tag}")
            if kind == 1: at, alias = offsets[-1], struct.unpack_from("<h", raw, start + (4 if fmt == 1 else 2))[0]
            props.setdefault(pname.casefold(), (kind, at, alias))
        scripts.append({"name": name, "count_at": count_at, "count": count, "end": pos, "props": props})
    if pos != end: raise Skip("VMAD_NOT_SCRIPTS_ONLY" if strict_end else f"LAYOUT_SIZE {rtype}.{tag}")
    return fmt, scripts, tuple(offsets)
def _vmad_offsets(payload, rtype, tag): return _vmad_scan(payload, rtype, tag)[2]
def vmad_parse(raw, rtype="?", tag="VMAD"): return _vmad_scan(raw, rtype, tag, strict_end=True)[:2]
def _alttex_offsets(payload, rtype, tag):
    pos, offsets = 4, []
    if len(payload) < 4: raise Skip(f"LAYOUT_SIZE {rtype}.{tag}")
    for _ in range(struct.unpack_from("<I", payload)[0]):
        if pos + 4 > len(payload): raise Skip(f"LAYOUT_SIZE {rtype}.{tag}")
        pos += 4 + struct.unpack_from("<I", payload, pos)[0]
        offsets.append(pos)
        pos += 8
    if pos != len(payload): raise Skip(f"LAYOUT_SIZE {rtype}.{tag}")
    return tuple(offsets)
def decode_sub(rtype, tag, payload, masters, own, owner_type=None, strings=None):
    if rtype not in LAYOUT: raise Skip(f"UNSUPPORTED_TYPE {rtype}")
    if (spec := layout(rtype, tag)) is None: raise Skip(f"UNKNOWN_LAYOUT {rtype}.{tag}")
    if (kind := spec[0]) == "lstr": return [payload if strings is None else strings(rtype, tag, payload)]
    if kind == "arr":
        if len(payload) % spec[1]: raise Skip(f"LAYOUT_SIZE {rtype}.{tag}")
        return [p for at in range(0, len(payload), spec[1]) for p in _split(payload[at:at + spec[1]], spec[2], masters, own, at)]
    if kind == "coed":
        if len(payload) != 12: raise Skip(f"LAYOUT_SIZE {rtype}.{tag}")
        owner, rest = struct.unpack_from("<II", payload)
        if not owner:
            if rest: raise Skip("COED_OWNER_NOT_NPC")
            return [payload]
        if owner_type is None or owner_type(key := resolve(owner, masters, own)) != "NPC_": raise Skip("COED_OWNER_NOT_NPC")
        return [F(key), F(resolve(rest, masters, own)), payload[8:]]
    if kind in ("raw", "fid"):
        if spec[1] is not None and len(payload) != spec[1]: raise Skip(f"LAYOUT_SIZE {rtype}.{tag}")
        return [payload] if kind == "raw" else _split(payload, spec[2], masters, own, 0)
    if kind == "sized" and (offs := dict(spec[1]).get(len(payload))) is None: raise Skip(f"LAYOUT_SIZE {rtype}.{tag}")
    elif kind == "book":
        if len(payload) != 16: raise Skip(f"LAYOUT_SIZE {rtype}.{tag}")
        offs = (4,) if payload[0] & 4 else ()
    elif kind in ("vmad", "alttex", "ctda"): offs = {"vmad": _vmad_offsets, "alttex": _alttex_offsets, "ctda": _ctda_offsets}[kind](payload, rtype, tag)
    elif kind == "wrnam":
        if len(payload) < 8 or struct.unpack_from("<I", payload, 4)[0] != (len(payload) - 8) // 8 or (len(payload) - 8) % 8: raise Skip(f"LAYOUT_SIZE {rtype}.{tag}")
        offs = tuple(range(8, len(payload), 8))
    elif kind != "sized": raise Skip(f"LAYOUT_KIND {kind}")
    return _split(payload, offs, masters, own, 0)
def _split(payload, offsets, masters, own, _base):
    parts, cursor = [], 0
    for off in offsets:
        if off > len(payload) - 4: raise Skip("LAYOUT_SIZE")
        if off > cursor: parts.append(payload[cursor:off])
        parts.append(F(resolve(struct.unpack_from("<I", payload, off)[0], masters, own)))
        cursor = off + 4
    if cursor < len(payload): parts.append(payload[cursor:])
    return parts
def encode_parts(parts, fid):
    return b"".join(p if isinstance(p, bytes) else struct.pack("<I", fid(p.key) if p.key else 0) for p in parts)
sub_bytes = pack_subrecord
def encode_master(name):
    try: return name.encode("cp1252") + b"\0"
    except UnicodeEncodeError: return name.encode("utf-8") + b"\0"  # e.g. a Chinese plugin name
def origins_of(subs): return {p.key[0] for _t, parts in subs for p in parts if isinstance(p, F) and p.key}
def scan_plugin(path, own):
    path, own, recs = Path(path), own.casefold(), {}
    with path.open("rb") as f:
        size = path.stat().st_size
        tes4 = read_tes4(f, size)
        masters = tes4["masters"]
        for pos, kind, flags, fid, end, _d in iter_records(f, size, tes4["start"]):
            if kind not in SKIP_TYPES and fid and (idx := (fid >> 24) & 0xff) <= len(masters): recs[((masters[idx].casefold() if idx < len(masters) else own), fid & 0xffffff, kind)] = (pos, end, flags)
    return {"masters": masters, "flags": tes4["flags"], "recs": recs}
class Reader:
    def __init__(self, meta, cap=48): self.meta, self.cap, self.files, self.tables = meta, cap, collections.OrderedDict(), {}
    def __enter__(self): return self
    def __exit__(self, *exc): self.close()
    def close(self):
        for h in self.files.values(): h.close()
        self.files.clear()
    def _handle(self, pk):
        if (h := self.files.get(pk)) is None:
            h = self.files[pk] = open(self.meta[pk]["path"], "rb")
            while len(self.files) > self.cap: self.files.popitem(last=False)[1].close()
        else: self.files.move_to_end(pk)
        return h
    def record(self, pk, rk):
        meta, (pos, end, flags) = self.meta[pk], self.meta[pk]["recs"][rk]
        hdr, body = read_record(self._handle(pk), pos, end, flags)
        return {"type": rk[2], "flags": flags, "header": hdr, "subs": list(iter_subrecords(body)), "masters": meta["masters"], "own": meta["name"], "strings": self.strings(pk)}
    def strings(self, pk):
        if not self.meta[pk].get("flags", 0) & 0x80: return None
        return self.tables.setdefault(pk, StringTables(self.meta[pk]["path"])).resolve
class StringTables:
    def __init__(self, plugin_path): self.plugin, self.tables = Path(plugin_path), {}
    def _find(self, kind):
        ours = [f for f in string_files(self.plugin) if f.suffix.casefold() == "." + kind]
        return next((f for f in ours if f.stem.casefold() == self.plugin.stem.casefold() + "_english"), ours[0] if ours else None)
    def table(self, kind):
        if kind not in self.tables:
            from modops_translate import parse_strings
            if (path := self._find(kind)) is None: raise Skip("LOCALIZED_STRINGS_NOT_FOUND")
            try: self.tables[kind] = parse_strings(path.read_bytes(), kind)
            except (OSError, ValueError, struct.error): raise Skip("LOCALIZED_STRINGS_UNREADABLE")
        return self.tables[kind]
    def resolve(self, rtype, tag, payload):
        from modops_lstring import table_kind
        if len(payload) != 4: raise Skip(f"LOCALIZED_STRING_NOT_AN_ID {rtype}.{tag}")
        if not (sid := struct.unpack("<I", payload)[0]): return b"\0"
        if (text := self.table(table_kind(rtype, tag)).get(sid)) is None: raise Skip(f"LOCALIZED_STRING_MISSING {rtype}.{tag}")
        return text + b"\0"
def _norm_payload(payload, masters, own, tag, rtype):
    if tag in RAW_TAGS or (tag == b"CNAM" and rtype in RAW_CNAM_TYPES) or not (n := len(payload) // 4): return payload
    out, changed = [], False
    for w in struct.unpack_from(f"<{n}I", payload):
        idx, obj = (w >> 24) & 0xff, w & 0xffffff
        if obj >= 0x800 and idx <= len(masters):
            out.append(("F", masters[idx].casefold() if idx < len(masters) else own.casefold(), obj))
            changed = True
        else: out.append(w)
    return (tuple(out), payload[n * 4:]) if changed else payload
def groups_of(rec):
    grp = {}
    for tag, payload in rec["subs"]:
        if tag == b"XCLC": payload = payload[:9]
        if NORMALIZE_ARRAYS and (tag in (b"KWDA", b"XCLR") or (tag == b"INAM" and rec["type"] == b"OTFT")) and not len(payload) % 4: payload = b"".join(sorted(payload[i:i + 4] for i in range(0, len(payload), 4)))
        grp.setdefault(tag, []).append((payload, _norm_payload(payload, rec["masters"], rec["own"], tag, rec["type"])))
    for tag in SET_TAGS & set(grp): grp[tag].sort(key=lambda pair: pair[0])
    out = {k.decode("latin-1"): tuple(v) for k, v in grp.items()}
    out[B.HEADER_FLAGS] = ((None, rec["flags"] & ~COMPRESSED & ~0x00008000),)
    return out
def same(a, b): return (a is b) if (a is None or b is None) else (len(a) == len(b) and all(x[0] == y[0] or x[1] == y[1] for x, y in zip(a, b)))
def _view(value): return None if value is None else tuple(p[1] for p in value)
class FileFacts(B.DataFileResolver):
    def files(self, path): return super().files(path)
    def list_dir(self, directory): return super().list_dir(directory)
    def checksums(self, path): return super().checksums(path)
    def __init__(self, roots, game_root=None):
        super().__init__(roots, game_root)
        self.index = None
    def _build(self):
        super()._build()
        self.index = {k: str(v) for k, v in self._index.items()}
class Tagger:
    def __init__(self, order, visible, masterlist=None, facts=None): self.order, self.visible, self.masterlist, self.facts, self.cache, self.ctx = order, visible, masterlist, facts, {}, None
    def _context(self):
        if self.ctx is None:
            from modops_conflicts import is_master_plugin
            vis, facts = self.visible, self.facts
            def versions(p):
                if not (it := vis.get(str(p).casefold())): return None
                try: return B.description_version(it["path"])
                except (OSError, ValueError, zlib.error): return None
            self.ctx = B.ConditionContext(active=self.order, files=facts.files if facts else None, list_dir=facts.list_dir if facts else None, checksums=facts.checksums if facts else None, is_master=lambda n: is_master_plugin(n, it["path"]) if (it := vis.get(str(n).casefold())) else None, versions=versions)
        return self.ctx
    def tags(self, key):
        if (key := str(key).casefold()) not in self.cache:
            names = set()
            if (it := self.visible.get(key)) is not None:
                if self.masterlist is not None: names |= set(B.tags_for(self.masterlist, it["name"], self._context())["add"])
                try: names |= set(B.read_description_tags(it["path"]))
                except (OSError, ValueError, zlib.error): pass
            self.cache[key] = frozenset(names)
        return self.cache[key]
def scan_order(order, visible):
    meta = {}
    for name in order:
        if (item := visible.get(key := str(name).casefold())) is not None and key not in meta:
            d = scan_plugin(item["path"], item["name"])
            meta[key] = {"name": item["name"], "path": str(item["path"]), "masters": d["masters"], "recs": d["recs"], "flags": d["flags"]}
    return meta
def analyse(order, visible, generated, tagger, *, meta=None, progress=None):
    keys = [str(n).casefold() for n in order if str(n).casefold() in visible]
    meta = scan_order(order, visible) if meta is None else meta
    pos, by, gen_by = {k: i for i, k in enumerate(keys)}, collections.defaultdict(list), collections.defaultdict(list)
    for pk in keys:
        for rk in meta[pk]["recs"]:
            if rk[0] != pk: (gen_by if pk in generated else by)[rk].append(pk)
    cand, masters = [rk for rk, v in by.items() if len(v) >= 2 and rk != PLAYER], {pk: frozenset(m.casefold() for m in meta[pk]["masters"]) for pk in keys}
    final, final_reason, row_class, row_reason, plans, errors, records = collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter(), [], [], []
    with Reader(meta) as reader:
        for n, rk in enumerate(cand):
            if progress and n % 2000 == 0: progress(n, len(cand))
            ov, origin, rtype = sorted(by[rk], key=pos.get), rk[0], rk[2].decode()
            label, later_gen = f"{rtype} {origin}:{rk[1]:06X}", [g for g in gen_by.get(rk, []) if pos[g] > pos[ov[-1]] and not g.startswith("modops - ")]
            if (bad := origin not in meta or rk not in meta[origin]["recs"] or origin not in pos) or any(all(o in masters[p] for o in ov if o != p) for p in [ov[-1]] + later_gen):
                cls, rsn, wn = (R.KEPT, "NO_BASE_IN_DEFINING_MASTER", None) if bad else (R.RESOLVED, "WINNER_OR_LATER_PLUGIN_MASTERS_ALL", meta[ov[-1]]["name"])
                final[cls], final_reason[(cls, rsn)] = final[cls] + 1, final_reason[(cls, rsn)] + 1
                records.append({"label": label, "type": rtype, "class": cls, "forwards": 0, "winner": wn, "reasons": [[cls, rsn, ""]]})
                continue
            winner = ov[-1]
            try:
                cache = {}
                grp = lambda pk, cache=cache, rk=rk: cache.setdefault(pk, groups_of(reader.record(pk, rk)))
                holders, per_sub, saw_equal, bases = [origin] + ov, collections.defaultdict(dict), False, {}
                wg, wbg = grp(winner), grp(R.base_plugin(winner, holders, masters, pos))
                for loser in ov[:-1]:
                    bases[loser] = lbase = R.base_plugin(loser, holders, masters, pos)
                    bg, lg, tag_set = grp(lbase), grp(loser), tagger(loser)
                    for sub in sorted(set(lg) | set(bg)):
                        lv_, bv_, wv_ = lg.get(sub), bg.get(sub), wg.get(sub)
                        if same(lv_, bv_): continue
                        if same(lv_, wv_): saw_equal = True
                        else:
                            cov = B.tags_covering(rtype, sub, tag_set)
                            pure = R.pure_addition({p[1] for p in (lv_ or ())}, {p[1] for p in (bv_ or ())}, {p[1] for p in (wv_ or ())}) if sub.encode() in SET_TAGS else False
                            per_sub[sub][loser] = {"tagged": bool(cov), "tag_whitelisted": R.whitelisted(rtype, sub, cov) if cov else False, "value": _view(lv_), "pure_add": pure, "cov": tuple(cov)}
                row_classes, forwards, row_here = [], [], []
                for sub, rows in per_sub.items():
                    kind = R.untagged_kind(wg.get(sub), wbg.get(sub), equal=same)
                    for loser, (cls, reason) in R.classify_group(rtype, sub, winner, kind, rows, masters, pos, R.whitelisted(rtype, sub)).items():
                        row_class[cls], row_reason[(cls, reason)] = row_class[cls] + 1, row_reason[(cls, reason)] + 1
                        row_classes.append(cls)
                        row_here.append([cls, reason, sub])
                        if cls in (R.FORWARD_TAGGED, R.FORWARD_A): forwards.append({"sub": sub, "loser": loser, "class": cls, "reason": reason, "tags": rows[loser]["cov"], "base": bases[loser]})
                top, empty = (R.record_class(row_classes), "FROM_ROWS") if row_classes else (R.KEPT, "WINNER_EQUAL_ONLY" if saw_equal else "NO_FIELD_DIFF_ITM_OF_BASE")
                final[top], final_reason[(top, empty)] = final[top] + 1, final_reason[(top, empty)] + 1
                if not row_classes: row_here.append([R.KEPT, empty, ""])
                records.append({"label": label, "type": rtype, "class": top, "forwards": len(forwards), "winner": meta[winner]["name"], "reasons": row_here})
                if forwards: plans.append({"rk": rk, "winner": winner, "holders": holders, "later_gen": later_gen, "forwards": forwards, "class": top})
            except (OSError, ValueError, zlib.error, struct.error, KeyError, PluginError) as exc: errors.append(f"{rk}: {type(exc).__name__}: {exc}")
    return {"conflict_records": len(cand), "classes": dict(final), "classes_sum": (total := sum(final.values())), "invariant_ok": total == len(cand) - len(errors) and not errors, "record_reasons": {f"{k[0]}|{k[1]}": v for k, v in final_reason.items()}, "row_classes": dict(row_class), "row_reasons": {f"{k[0]}|{k[1]}": v for k, v in row_reason.items()}, "plans": plans, "records": records, "errors": errors, "meta": meta, "positions": pos, "masters": masters}
FAMILIES = {"keywords": {"primary": "KWDA", "subs": ("KSIZ", "KWDA"), "bit": 12}, "inventory": {"primary": "CNTO", "subs": ("COCT", "CNTO", "COED"), "bit": 8}, "spells": {"primary": "SPLO", "subs": ("SPCT", "SPLO"), "bit": 3}, "factions": {"primary": "SNAM", "subs": ("SNAM",), "bit": 2}, "packages": {"primary": "PKID", "subs": ("PKID",), "bit": 5}, "outfit": {"primary": "INAM", "subs": ("INAM",), "bit": None}, "regions": {"primary": "XCLR", "subs": ("XCLR",), "bit": None}}
SINGLE_SUBS = frozenset({"XCIM", "XCAS", "XEZN", "XLCN", "XCMO", "XILL", "XCCM", "LTMP", "XCLL", "OBND"})
DERIVED_SUBS = frozenset({"KSIZ", "COCT", "COED", "SPCT", "LLCT"})
_MODE_TAGS = {"keywords": ("Keywords", "Keywords", None), "inventory": ("Invent.Add", "Invent.Remove", None), "spells": ("Actors.Spells", "Actors.Spells", None), "packages": ("Actors.AIPackages", "Actors.AIPackages", None), "factions": ("Actors.Factions.Add", "Actors.Factions.Remove", "Actors.Factions.Change"), "outfit": ("Outfits.Add", "Outfits.Remove", None)}
def family_of(rtype, sub):
    for name, fam in FAMILIES.items():
        if fam["primary"] == sub and not (name == "outfit" and rtype != "OTFT") and not (name in ("spells", "factions", "packages") and rtype != "NPC_"): return name
    return None
def forwardable(rtype, sub): return bool(family_of(rtype, sub)) or sub in SINGLE_SUBS
def _items(name, dsubs):
    items = []
    for tag, parts in dsubs:
        if name in ("keywords", "outfit", "regions") and tag in ("KWDA", "INAM", "XCLR"): items.extend((p.key, None) for p in parts if isinstance(p, F))
        elif name == "inventory" and tag == "CNTO": items.append([parts[0].key, bytes(parts[1]), None])
        elif name == "inventory" and tag == "COED" and items: items[-1][2] = parts
        elif name in ("spells", "packages") and tag in ("SPLO", "PKID"): items.append((parts[0].key, None))
        elif name == "factions" and tag == "SNAM": items.append((parts[0].key, bytes(parts[1])))
    return [tuple(i) if isinstance(i, list) else i for i in items]
def _build_family(name, items):
    count = struct.pack("<I", len(items))
    if name in ("keywords", "outfit", "regions"): return ([] if not items else ([("KSIZ", [count])] if name == "keywords" else []) + [({"keywords": "KWDA", "outfit": "INAM", "regions": "XCLR"}[name], [F(i[0]) for i in items])])
    if name == "inventory": return ([("COCT", [count])] if items else []) + [s for ident, payload, coed in items for s in ([("CNTO", [F(ident), payload])] + ([("COED", coed)] if coed else []))]
    if name == "spells": return ([("SPCT", [count])] if items else []) + [("SPLO", [F(i[0])]) for i in items]
    return [("SNAM", [F(i[0]), i[1]]) for i in items] if name == "factions" else [("PKID", [F(i[0])]) for i in items] if name == "packages" else []
def _modes(name, tags):
    if not (spec := _MODE_TAGS.get(name)): return {"merge": False}
    tset = set(tags)
    return {"merge": True, "add": spec[0] in tset, "remove": spec[1] in tset, "change": bool(spec[2] and spec[2] in tset)}
def merge_items(winner_items, base_items, loser_items, *, add, remove, change, ordered):
    base_ids, base_by = {i[0] for i in base_items}, {i[0]: i for i in base_items}
    result = [i for i in winner_items if not (remove and i[0] in base_ids - {i[0] for i in loser_items})]
    if change: result = [{i[0]: i for i in loser_items if i[0] in base_by and i != base_by[i[0]]}.get(i[0], i) for i in result]
    if add:
        have = {i[0] for i in result}
        for at, item in enumerate(loser_items):
            if item[0] not in base_ids and item[0] not in have:
                result.insert(next((hit + 1 for prev in reversed(loser_items[:at]) if (hit := next((j for j, r in enumerate(result) if r[0] == prev[0]), None)) is not None), len(result)) if ordered else len(result), item)
                have.add(item[0])
    return result
def _template_blocks(subs, bit):
    if bit is None: return False
    flags = next((struct.unpack_from("<H", p, 18)[0] for t, p in subs if t == b"ACBS" and len(p) >= 24), None)
    tpl = next((struct.unpack("<I", p)[0] for t, p in subs if t == b"TPLT" and len(p) == 4), 0)
    return bool(tpl and flags is not None and flags & (1 << bit))
def _decode_all(rec, owner_type, tags=None):
    rt = rec["type"].decode()
    return [(t.decode("latin-1"), decode_sub(rt, t.decode("latin-1"), p, rec["masters"], rec["own"], owner_type, rec.get("strings"))) for t, p in rec["subs"] if tags is None or t.decode("latin-1") in tags]
SORTED_ARRAYS = (("*", "KWDA"), ("*", "XCLR"), ("OTFT", "INAM"))
def _semantic(rtype, dsubs):
    return [(t, sorted(p, key=lambda f: f.key or ("", 0)) if (("*", t) in SORTED_ARRAYS or (rtype, t) in SORTED_ARRAYS) and all(isinstance(x, F) for x in p) else list(p)) for t, p in dsubs]
def _place(rtype, dsubs, new):
    if not (order := ORDER.get(rtype)) or new[0][0] not in order: raise Skip("POSITION_UNKNOWN")
    idx = order.index(new[0][0])
    for tag, _p in dsubs:
        if tag not in order: raise Skip("POSITION_UNKNOWN")
    at = next((i for i, (tag, _p) in enumerate(dsubs) if order.index(tag) > idx), len(dsubs))
    return dsubs[:at] + list(new) + dsubs[at:]
def _grup_walk(f, start, end, on_rec, on_grup=None, ctx=None, err_cls=PluginError):
    pos = start
    while pos < end:
        f.seek(pos)
        if len(head := f.read(24)) != 24: raise err_cls(f"truncated header at offset {pos}")
        kind, count = head[:4], struct.unpack_from("<I", head, 4)[0]
        if kind == b"GRUP":
            if on_grup is None or (sub := on_grup(head, ctx)) is not False: _grup_walk(f, pos + 24, pos + count, on_rec, on_grup, sub if on_grup is not None else ctx, err_cls)
            pos += count
        else:
            on_rec(f, pos, head, count, ctx)
            pos += 24 + count
def world_cells(path, own):
    out = {}
    with open(path, "rb") as f:
        tes4 = read_tes4(f, size := os.fstat(f.fileno()).st_size)
        masters = tes4["masters"]
        def on_grup(head, world):
            gt = struct.unpack_from("<I", head, 12)[0]
            if world is None and gt == 0 and head[8:12] == b"WRLD": return None
            if gt == 1: return resolve(struct.unpack_from("<I", head, 8)[0], masters, own)
            return world if (gt in (4, 5) and world is not None) else False
        def on_rec(_f, _p, head, _c, world):
            if head[:4] == b"CELL" and world is not None: out[resolve(struct.unpack_from("<I", head, 12)[0], masters, own)] = world
        _grup_walk(f, tes4["start"], size, on_rec, on_grup)
    return out
class Worlds:
    def __init__(self, meta, positions, reader, owner_type):
        self.meta, self.positions, self.reader, self.owner_type, self.cells, self.built = meta, positions, reader, owner_type, {}, {}
    def cell_world(self, pk, rk):
        if pk not in self.cells: self.cells[pk] = world_cells(self.meta[pk]["path"], self.meta[pk]["name"])
        return self.cells[pk].get(rk[:2])
    def world(self, wkey):
        if wkey not in self.built:
            try: self.built[wkey] = self._build(wkey)
            except Skip as exc: self.built[wkey] = exc
        if isinstance(self.built[wkey], Skip): raise Skip(self.built[wkey].reason)
        return self.built[wkey]
    def _build(self, wkey):
        if not (holders := [pk for pk in self.meta if (rk := (wkey[0], wkey[1], b"WRLD")) in self.meta[pk]["recs"] and not pk.startswith("modops - ")]): raise Skip("WORLD_NOT_FOUND")
        if (rec := self.reader.record(base := max(holders, key=lambda pk: self.positions.get(pk, -1)), rk))["flags"] & DELETED: raise Skip("WORLD_DELETED")
        return {"rk": rk, "type": "WRLD", "header": rec["header"], "flags": rec["flags"], "subs": _decode_all({**rec, "subs": [(t, p) for t, p in rec["subs"] if t != b"OFST"]}, self.owner_type), "applied": [], "notes": [], "winner": base, "unchanged": False, "changed": ["OFST"], "source": base}
def _replace_subs(dsubs, rtype, tags, new):
    if (first := next((i for i, (t, _) in enumerate(dsubs) if t in tags), None)) is not None:
        rest = [s for s in dsubs if s[0] not in tags]
        before = sum(1 for s in dsubs[:first] if s[0] not in tags)
        return rest[:before] + new + rest[before:]
    return _place(rtype, dsubs, new) if new else dsubs
def _rec_item(rk, rtype, rec, subs, applied, notes, winner, unchanged, source, changed, world=None, grid=None):
    return {"rk": rk, "type": rtype, "header": rec["header"], "flags": rec["flags"], "subs": subs, "applied": applied, "notes": notes, "winner": winner, "unchanged": unchanged, "source": source, "changed": changed, "world": world, "grid": grid}
def build_record(plan, reader, meta, owner_type, positions, worlds=None):
    rk, winner, rtype = plan["rk"], plan["winner"], plan["rk"][2].decode()
    gens = [g for g in plan["later_gen"] if not g.startswith("modops - ")]
    base_pk = max(gens, key=positions.get) if gens else winner
    if (wrec := reader.record(base_pk, rk))["flags"] & DELETED: raise Skip("WINNER_DELETED")
    world = grid = None
    if rtype == "CELL":
        if not (data := next((p for t, p in wrec["subs"] if t == b"DATA"), b"")): raise Skip("CELL_WITHOUT_DATA")
        if not data[0] & 1:
            if worlds is None: raise Skip("EXTERIOR_CELL")
            if wrec["flags"] & 0x400: raise Skip("PERSISTENT_WORLD_CELL")  # belongs directly under World Children, not in a block
            if (wkey := worlds.cell_world(base_pk, rk)) is None: raise Skip("EXTERIOR_CELL_WORLD_UNKNOWN")
            if len(xclc := next((p for t, p in wrec["subs"] if t == b"XCLC"), b"")) < 8: raise Skip("EXTERIOR_CELL_WITHOUT_GRID")
            grid, world = struct.unpack_from("<ii", xclc), {"key": wkey, "built": worlds.world(wkey)}
    dsubs = _decode_all(wrec, owner_type)
    original, by_family, by_single, notes, applied, changed = [(t, list(p)) for t, p in dsubs], {}, {}, [], [], set()
    wgroups, ggroups = (groups_of(reader.record(winner, rk)), groups_of(wrec)) if gens else (None, None)
    gen_changed = lambda subs: bool(gens) and any(not same(wgroups.get(s), ggroups.get(s)) for s in subs)
    for fw in plan["forwards"]:
        if fw["loser"] in meta[winner]["masters_set"]: raise Skip("WINNER_MASTERS_LOSER")
        if (name := family_of(rtype, sub := fw["sub"])): by_family.setdefault(name, []).append(fw)
        elif sub in SINGLE_SUBS: by_single.setdefault(sub, []).append(fw)
        elif sub not in DERIVED_SUBS and not sub.startswith("~"): notes.append({"group": f"{rtype}.{sub}", "reason": "UNSUPPORTED_GROUP"})
    for name, fws in by_family.items():
        fam, label = FAMILIES[name], f"{rtype}.{FAMILIES[name]['primary']}"
        if _template_blocks(wrec["subs"], fam["bit"]): notes.append({"group": label, "reason": "TEMPLATED_NPC_TRAIT"})
        elif gen_changed(fam["subs"]): notes.append({"group": label, "reason": "GENERATOR_CHANGED_GROUP"})
        else:
            try:
                current = _items(name, [(t, p) for t, p in dsubs if t in fam["subs"]])
                for fw in sorted(fws, key=lambda x: positions[x["loser"]]):
                    litems = _items(name, _decode_all(reader.record(fw["loser"], rk), owner_type, set(fam["subs"])))
                    modes = {"merge": True, "add": True, "remove": False, "change": False} if fw["reason"] == "B_PURE_ADDITION" else (_modes(name, fw["tags"]) if fw["class"] == R.FORWARD_TAGGED else {"merge": False})
                    current = merge_items(current, _items(name, _decode_all(reader.record(fw["base"], rk), owner_type, set(fam["subs"]))), litems, add=modes["add"], remove=modes["remove"], change=modes["change"], ordered=name == "packages") if modes["merge"] else litems
                    applied.append({"group": label, "loser": fw["loser"], "class": fw["class"], "tags": list(fw["tags"])})
                dsubs = _replace_subs(dsubs, rtype, fam["subs"], _build_family(name, current))
                changed.update(fam["subs"])
            except Skip as exc: notes.append({"group": label, "reason": exc.reason})
    for sub, fws in by_single.items():
        if gen_changed([sub]): notes.append({"group": f"{rtype}.{sub}", "reason": "GENERATOR_CHANGED_GROUP"})
        else:
            try:
                fw = max(fws, key=lambda x: positions[x["loser"]])
                dsubs = _replace_subs(dsubs, rtype, {sub}, _decode_all(reader.record(fw["loser"], rk), owner_type, {sub}))
                applied.append({"group": f"{rtype}.{sub}", "loser": fw["loser"], "class": fw["class"], "tags": list(fw["tags"])})
                changed.add(sub)
            except Skip as exc: notes.append({"group": f"{rtype}.{sub}", "reason": exc.reason})
    return _rec_item(rk, rtype, wrec, dsubs, [] if (unchanged := _semantic(rtype, dsubs) == _semantic(rtype, original)) else applied, notes, winner, unchanged, base_pk, sorted(changed), world, grid)
def record_origins(built):
    origins = {built["rk"][0]} | origins_of(built["subs"])
    return origins | record_origins(built["world"]["built"]) if built.get("world") else origins
def record_data(built, fid):
    body = b"".join(sub_bytes(tag, encode_parts(parts, fid)) for tag, parts in built["subs"])
    form_id = fid(built["rk"][:2])
    return form_id, pack_record(built["header"], body, form_id)
def _lvl_lists(cache, meta, pk): return cache.setdefault(pk, lv.read_lists(meta[pk]["path"]))
LVL_HEAD, LVL_FORWARD_A = (b"EDID", b"OBND", b"LVLD", b"LVLF", b"LVLG"), frozenset({"EDID", "OBND", "LVLD", "LVLF", "LVLG", "LVLO", "MODL", "MODT", "MODC"})
def _lvl_err(rec): return "LEVELED_" + rec["problems"][0].replace(" ", "_").upper()[:40]
def _lvl_check(rec):
    if rec["problems"]: raise Skip(_lvl_err(rec))
    return rec
def _lvl_apply_forward_a(row, record, fws, lists, positions, key, winner_entries):
    groups, changed, ek = {}, False, lambda e: (e[0], e[1], e[2])
    for fw in fws:
        if fw["sub"].startswith("~") or fw["sub"] in ("LLCT", "COED"): continue
        if fw["reason"] == "B_PURE_ADDITION":
            if fw["sub"] != "LVLO": raise Skip("LEVELED_FORWARD_" + fw["sub"])
            lrec, brec = _lvl_check(lists(fw["loser"])[key]), _lvl_check(lists(fw["base"])[key])
            have, base = {ek(e) for e in row["entries"]}, {ek(e) for e in brec["entries"]}
            for e in lrec["entries"]:
                if (k := ek(e)) not in have and k not in base:
                    row["entries"].append(e)
                    have.add(k)
                    changed = True
        elif fw["sub"] not in LVL_FORWARD_A: raise Skip("LEVELED_FORWARD_" + fw["sub"])
        elif fw["sub"] not in groups or positions[fw["loser"]] > positions[groups[fw["sub"]]]: groups[fw["sub"]] = fw["loser"]
    for sub, loser in groups.items():
        lrec, tag = _lvl_check(lists(loser)[key]), sub.encode()
        if tag == b"LVLO":
            keep, entries = {ek(e) for e in winner_entries}, list(lrec["entries"])
            have = {ek(e) for e in entries}
            row["entries"] = entries + [e for e in row["entries"] if ek(e) not in keep and ek(e) not in have]
        else:
            new, subs = next((p for t, p in lrec["subs"] if t == tag), None), [x for x in record["subs"] if x[0] != tag]
            if new is not None: subs.insert(next((i for i, (t, _p) in enumerate(subs) if t in LVL_HEAD and LVL_HEAD.index(t) > LVL_HEAD.index(tag)), len(subs)) if tag in LVL_HEAD else len(subs), (tag, new))
            record["subs"] = subs
            if tag == b"LVLG": record["lvlg"] = lrec["lvlg"] if new is not None else None
        changed = True
    return changed
def leveled_rows(plans, t11, meta, positions):
    rows, skipped, cache, tagged = {r["key"]: r for r in t11["plan"]}, [], {}, 0
    for plan in plans:
        if (rtype := plan["rk"][2]) not in LVL_TYPES: continue
        key = plan["rk"][:2]
        fws = [f for f in plan["forwards"] if f["class"] == R.FORWARD_TAGGED and {"Relev", "Delev"} & set(f["tags"])]
        fws_a = [f for f in plan["forwards"] if f["class"] == R.FORWARD_A]
        if not fws and not fws_a: continue
        winner = plan["winner"]
        try:
            wrec = _lvl_lists(cache, meta, winner)["lists"][key]
            row = {**rows[key], "entries": list(rows[key]["entries"])} if key in rows else {"key": key, "type": rtype.decode(), "winner": meta[winner]["name"], "overriders": [], "added": 0, "added_by": {}, "entries": list(wrec["entries"]), "record": wrec}
            record = {**row["record"], "subs": list(row["record"]["subs"])}
            changed = forced = False
            if fws_a:
                changed |= _lvl_apply_forward_a(row, record, fws_a, lambda pk: _lvl_lists(cache, meta, pk)["lists"], positions, key, _lvl_check(wrec)["entries"])
                forced = True
            for fw in sorted({f["loser"] for f in fws}, key=positions.get):
                mine = [f for f in fws if f["loser"] == fw]
                tags = {t for f in mine for t in f["tags"]}
                lrec, brec = _lvl_check(_lvl_lists(cache, meta, fw)["lists"][key]), _lvl_check(_lvl_lists(cache, meta, mine[0]["base"])["lists"][key])
                _lvl_check(wrec)
                base_by = {e[0]: (e[1], e[2]) for e in brec["entries"]}
                if "Delev" in tags:
                    kept = [e for e in row["entries"] if e[0] not in (set(base_by) - {e[0] for e in lrec["entries"]})]
                    changed, row["entries"] = changed | (len(kept) != len(row["entries"])), kept
                if "Relev" in tags:
                    have = {e[0] for e in row["entries"]}
                    for e in lrec["entries"]:
                        if e[0] not in base_by and e[0] not in have:
                            row["entries"].append(e)
                            have.add(e[0])
                            changed = True
                        elif e[0] in base_by and (e[1], e[2]) != base_by[e[0]]: row["entries"], changed = [(e if x[0] == e[0] else x) for x in row["entries"]], True
                    for tag in (b"LVLD", b"LVLF", b"LVLG"):
                        if (new := next((p for t, p in lrec["subs"] if t == tag), None)) is not None and new != next((p for t, p in brec["subs"] if t == tag), None) and any(t == tag for t, _ in record["subs"]):
                            if tag == b"LVLG": record["lvlg"] = lrec["lvlg"]
                            record["subs"], changed = [(t, new if t == tag else p) for t, p in record["subs"]], True
            if not changed and not forced: continue
            row["entries"].sort(key=lambda e: e[1])
            if len(row["entries"]) > lv.MAX_ENTRIES: raise Skip(f"LEVELED_OVER_{lv.MAX_ENTRIES}_ENTRIES")
            row["record"], row["tag_driven"] = record, changed
            rows[key] = row
            tagged += bool(changed)
        except (Skip, KeyError, PluginError) as exc: skipped.append({"record": f"{rtype.decode()} {key[0]}:{key[1]:06X}", "winner": meta[winner]["name"], "reason": exc.reason if isinstance(exc, Skip) else f"LEVELED_READ {type(exc).__name__}"})
    return list(rows.values()), skipped, tagged
def part_name(number): return OUTPUT_NAME if number == 1 else f"{MOD_NAME} {number}.esp"
def _block_labels(form_id): return (form_id & 0xffffff) % 10, ((form_id & 0xffffff) // 10) % 10
def _grup(label, group_type, inner): return pack_grup(label if isinstance(label, bytes) else struct.pack("<I", label), inner, group_type)
def exterior_labels(grid): return struct.pack("<hh", grid[1] // 32, grid[0] // 32), struct.pack("<hh", grid[1] // 8, grid[0] // 8)
def _origins(kind, item): return record_origins(item) if kind == "rec" else lv.row_origins(item)
def _label(entry): return f"{entry[1]['type']} {(k := entry[1]['rk'] if entry[0] == 'rec' else entry[1]['key'])[0]}:{k[1]:06X}"
def _nested_blocks(pairs, label_fn, t1, t2, sort_blocks=False):
    blocks = {}
    for key, data in pairs:
        b, s = label_fn(key)
        blocks.setdefault(b, {}).setdefault(s, []).append(data)
    ks = sorted(blocks) if sort_blocks else blocks
    return b"".join(_grup(b, t1, b"".join(_grup(s, t2, b"".join(blocks[b][s])) for s in (sorted(blocks[b]) if sort_blocks else blocks[b]))) for b in ks)
def _cell_group(records): return _grup(b"CELL", 0, _nested_blocks(sorted(records), _block_labels, 2, 3, True))
def _world_group(worlds, cells, fid):
    def one(wkey):
        wfid, wdata = record_data(worlds[wkey], fid)
        body = _nested_blocks(sorted(cells.get(wkey, []), key=lambda c: (c[0][1] // 32, c[0][0] // 32, c[0][1], c[0][0])), exterior_labels, 4, 5)
        return wdata + (_grup(struct.pack("<I", wfid), 1, body) if body else b"")
    return _grup(b"WRLD", 0, b"".join(one(w) for w in sorted(worlds)))
def build_plugin(items, order, visible, number=1):
    pos, used, worlds = {str(n).casefold(): i for i, n in enumerate(order)}, set(), {}
    for kind, item in items:
        used |= _origins(kind, item)
        if kind == "rec" and item.get("world"): worlds[item["world"]["key"]] = item["world"]["built"]
    (masters, fid), by_type, cells = compact_masters(used, pos), collections.defaultdict(list), collections.defaultdict(list)
    for kind, item in items:
        if kind == "rec" and item.get("world"): cells[item["world"]["key"]].append((tuple(item["grid"]), record_data(item, fid)[1]))
        else: by_type[item["type"]].append(record_data(item, fid) if kind == "rec" else lv.row_record(item, fid))
    content = b"".join(_cell_group(by_type[rt]) if rt == "CELL" else _grup(rt.encode(), 0, b"".join(d for _f, d in sorted(by_type[rt]))) for rt in sorted(by_type)) + (_world_group(worlds, cells, fid) if worlds else b"")
    tes4 = _tes4_bytes([encode_master(visible[k]["name"]) for k in masters], records := len(items) + len(worlds), description=b"ModOps conflict patch\0")
    keys = sorted((i["rk"] if k == "rec" else i["key"])[:2] for k, i in items) + sorted(b["rk"][:2] for b in worlds.values())
    sources = {i["rk"]: {"plugin": i["source"], "changed": i["changed"]} for k, i in items if k == "rec"}
    sources.update({(w := i["world"]["built"])["rk"]: {"plugin": w["source"], "changed": w["changed"]} for k, i in items if k == "rec" and i.get("world")})
    return tes4 + content, {"name": part_name(number), "records": records, "masters": [visible[k]["name"] for k in masters], "keys": sorted(keys), "sources": sources}
def partition(items, order, visible):
    pos = {str(n).casefold(): i for i, n in enumerate(order)}
    sort_key = lambda e: (pos.get((e[1]["rk"] if e[0] == "rec" else e[1]["key"])[0], 0), (e[1]["rk"] if e[0] == "rec" else e[1]["key"])[1])
    parts, current, used, dropped = [], [], set(), []
    for entry in sorted(items, key=sort_key):
        needs = _origins(*entry)
        if (unknown := [k for k in needs if k not in visible]) or len(needs) > MAX_MASTERS:
            dropped.append({"record": _label(entry), "reason": "UNKNOWN_MASTER " + unknown[0] if unknown else f"MORE_THAN_{MAX_MASTERS}_MASTERS"})
            continue
        if len(used | needs) > MAX_MASTERS:
            parts.append(current)
            current, used = [], set()
        current.append(entry)
        used |= needs
    if current: parts.append(current)
    return parts, dropped
def _walk_plugin(f, start, size, masters, name, owner_type):
    seen = []
    def on_rec(fh, pos, head, count, chain):
        fh.seek(pos)
        seen.append((head[:4], struct.unpack_from("<I", head, 12)[0], fh.read(24 + count), list(chain)))
    _grup_walk(f, start, size, on_rec, lambda head, chain: chain + [(struct.unpack_from("<I", head, 12)[0], head[8:12])], [], ValueError)
    return seen
def _expect_groups(kind, form_id, raw, chain, world_ids):
    if kind == b"WRLD":
        if chain != [(0, b"WRLD")]: raise ValueError("conflict patch: WRLD record outside the WRLD group")
        world_ids.append(form_id)
    elif kind == b"CELL":
        body = raw[24:]
        if next((p for t, p in iter_subrecords(body) if t == b"DATA"), b"\0")[0] & 1:
            b, s = _block_labels(form_id)
            want = [(0, b"CELL"), (2, struct.pack("<I", b)), (3, struct.pack("<I", s))]
        elif len(xclc := next((p for t, p in iter_subrecords(body) if t == b"XCLC"), b"")) >= 8 and world_ids:
            b, s = exterior_labels(struct.unpack_from("<ii", xclc))
            want = [(0, b"WRLD"), (1, struct.pack("<I", world_ids[-1])), (4, b), (5, s)]
        else: raise ValueError("conflict patch: exterior cell without a grid or a world")
        if chain != want: raise ValueError(f"conflict patch: CELL {form_id:08X} is in the wrong group")
    elif chain != [(0, kind)]: raise ValueError(f"conflict patch: {kind.decode()} record in the wrong group")
def validate_plugin(path, expected, order, visible, owner_type=None, meta=None):
    tes4, present = lv.validate_light_header(path := Path(path), expected["records"], order, "conflict patch")
    if [m.casefold() for m in tes4["masters"]] != [m.casefold() for m in expected["masters"]]: raise ValueError("conflict patch masters differ from the plan")
    with path.open("rb") as f: records = _walk_plugin(f, tes4["start"], path.stat().st_size, tes4["masters"], path.name, owner_type)
    index_of = {m.casefold(): i for i, m in enumerate(tes4["masters"])}
    fid = lambda k: (index_of[k[0]] << 24) | k[1]
    keys, world_ids, sources = [], [], (expected.get("sources") if meta is not None else None)
    reader = Reader(meta) if sources else None
    try:
        for kind, form_id, raw, chain in records:
            if struct.unpack_from("<I", raw, 8)[0] & COMPRESSED: raise ValueError("conflict patch record is compressed")
            keys.append((key := resolve(form_id, tes4["masters"], path.name))[:2])
            _expect_groups(kind, form_id, raw, chain, world_ids)
            if kind in LVL_TYPES: continue
            rtype = kind.decode()
            parts = [(t.decode("latin-1"), decode_sub(rtype, t.decode("latin-1"), p, tes4["masters"], path.name, owner_type)) for t, p in iter_subrecords(raw[24:])]
            if b"".join(sub_bytes(t, encode_parts(p, fid)) for t, p in parts) != raw[24:]: raise ValueError(f"conflict patch record {rtype} {form_id:08X} is not byte-identical on re-parse")
            if sources:
                if (src := sources.get(key[:2] + (kind,))) is None: raise ValueError(f"conflict patch record {rtype} {form_id:08X} has no recorded source")
                srec, skip = reader.record(src["plugin"], key[:2] + (kind,)), set(src["changed"])
                other = _decode_all({**srec, "subs": [(t, p) for t, p in srec["subs"] if t != b"OFST"]}, owner_type)
                if [(t, p) for t, p in parts if t not in skip] != [(t, p) for t, p in other if t not in skip]:
                    raise ValueError(f"conflict patch record {rtype} {form_id:08X} differs from its source {src['plugin']} outside the forwarded groups")
    finally:
        if reader: reader.close()
    if len(keys) != expected["records"] or tes4["records"] != expected["records"]: raise ValueError(f"conflict patch record count {len(keys)}/{tes4['records']} differs from the plan ({expected['records']})")
    if sorted(keys) != expected["keys"]: raise ValueError("conflict patch record set differs from the plan")
    if any(k[0] not in present for k in keys): raise ValueError("conflict patch overrides a record of a plugin outside the load order")
    return {"records": len(keys), "masters": tes4["masters"]}
def _own_records(path):
    with open(path, "rb") as f:
        size = os.fstat(f.fileno()).st_size
        tes4 = read_tes4(f, size)
        cnt = len(tes4["masters"])
        for pos, kind, flags, fid, end, _d in iter_records(f, size, tes4["start"]):
            if fid and (fid >> 24) == cnt: yield f, pos, kind, flags, fid & 0xffffff, end
def type_lookup(meta):
    cache = {}
    def owner_type(key):
        if (origin := key[0]) not in cache: cache[origin] = {obj: kind.decode() for _f, _p, kind, _fl, obj, _e in _own_records(item["path"])} if (item := meta.get(origin)) is not None else {}
        return cache[origin].get(key[1])
    return owner_type
VMAD_FIXES_FILE = Path(__file__).resolve().parent.parent / "config" / "vmad-fixes.json"
VMAD_FIXES_SCHEMA = "modops.vmad-fixes.v1"
FIX_APPLIED, FIX_PRESENT, FIX_INACTIVE, FIX_SKIPPED = "APPLIED", "ALREADY_PRESENT", "INACTIVE", "SKIPPED"
FIX_REFUSED_TYPES = frozenset({"INFO", "PACK", "SCEN", "PERK", "TERM"})
def _int_field(value, what):
    try: n = int(value, 16) if isinstance(value, str) else int(value)
    except (TypeError, ValueError): raise ValueError(f"vmad-fixes: {what} is not a number: {value!r}")
    if not 0 < n <= 0xffffff: raise ValueError(f"vmad-fixes: {what} is out of range: {value!r}")
    return n
def _text_field(row, key, what):
    if not isinstance(val := row.get(key), str) or not val or not val.isascii(): raise ValueError(f"vmad-fixes: {what}.{key} must be a non-empty ASCII string")
    return val
def load_vmad_fixes(path=None):
    if not (path := Path(path) if path else VMAD_FIXES_FILE).is_file(): return []
    data = read_json(path)
    if not isinstance(data, dict) or data.get("schema") != VMAD_FIXES_SCHEMA or not isinstance(data.get("fixes"), list): raise ValueError("vmad-fixes: wrong schema")
    out, seen = [], set()
    for row in data["fixes"]:
        if not isinstance(row, dict): raise ValueError("vmad-fixes: a fix is not an object")
        if (fid := _text_field(row, "id", "fix")) in seen: raise ValueError(f"vmad-fixes: duplicate id {fid}")
        seen.add(fid)
        what, rtype = f"fix {fid}", _text_field(row, "type", f"fix {fid}")
        if len(rtype) != 4 or rtype in FIX_REFUSED_TYPES: raise ValueError(f"vmad-fixes: {what} record type {rtype} is not supported")
        if not isinstance(row.get("properties"), list) or not row["properties"]: raise ValueError(f"vmad-fixes: {what} has no properties")
        props, names = [], set()
        for prop in row["properties"]:
            if not isinstance(prop, dict) or prop.get("type") != "Object" or not isinstance(t := prop.get("target"), dict): raise ValueError(f"vmad-fixes: {what} has a property that is not an Object with a target")
            if (name := _text_field(prop, "name", what)).casefold() in names: raise ValueError(f"vmad-fixes: {what} repeats property {name}")
            names.add(name.casefold())
            props.append({"name": name, "type": "Object", "target": {"plugin": _text_field(t, "plugin", f"{what} {name}.target"), "object_id": _int_field(t.get("object_id"), f"{what} {name}.target.object_id"), "type": _text_field(t, "type", f"{what} {name}.target"), "edid": _text_field(t, "edid", f"{what} {name}.target")}})
        out.append({"id": fid, "plugin": _text_field(row, "plugin", what), "type": rtype, "object_id": _int_field(row.get("object_id"), f"{what}.object_id"), "script": _text_field(row, "script", what), "properties": props})
    return out
def vmad_add_object_properties(parts, script, props, rtype="?"):
    raw, marks = bytearray(), {}
    for part in parts:
        if isinstance(part, bytes): raw += part
        else: marks[len(raw)], raw = part.key, raw + b"\0\0\0\0"
    fmt, scripts = vmad_parse(bytes(raw), rtype)
    if len(found := [s for s in scripts if s["name"].casefold() == script.casefold()]) != 1: raise Skip("VMAD_SCRIPT_ABSENT" if not found else "VMAD_SCRIPT_AMBIGUOUS")
    entry, added, present, new, new_marks = found[0], [], [], bytearray(), {}
    for name, key in props:
        if (have := entry["props"].get(name.casefold())) is not None:
            if have[0] == 1 and have[2] == -1 and marks.get(have[1]) == key: present.append(name)
            else: raise Skip(f"VMAD_PROPERTY_EXISTS_DIFFERENT {name}")
            continue
        new += struct.pack("<H", len(data := name.encode("latin-1"))) + data + bytes((1, 1)) + (b"" if fmt == 1 else struct.pack("<Hh", 0, -1))
        new_marks[len(new)] = key
        new += b"\0\0\0\0" + (struct.pack("<hH", -1, 0) if fmt == 1 else b"")
        added.append(name)
    if not added: return parts, added, present
    if entry["count"] + len(added) > 0xffff: raise Skip("VMAD_TOO_MANY_PROPERTIES")
    ins, shift = entry["end"], len(new)
    out = bytes(raw[:entry["count_at"]] + struct.pack("<H", entry["count"] + len(added)) + raw[entry["count_at"] + 2:ins] + bytes(new) + raw[ins:])
    final, rebuilt, cursor = {**{(at if at < ins else at + shift): k for at, k in marks.items()}, **{ins + at: k for at, k in new_marks.items()}}, [], 0
    for at in sorted(final):
        if at > cursor: rebuilt.append(out[cursor:at])
        rebuilt.append(F(final[at]))
        cursor = at + 4
    return (rebuilt + [out[cursor:]] if cursor < len(out) else rebuilt), added, present
def _fix_label(fix): return f"{fix['type']} {fix['plugin'].casefold()}:{fix['object_id']:06X}"
def _fix_holders(rk, positions, meta, generated):
    holders = sorted((k for k in positions if rk in meta[k]["recs"]), key=positions.get)
    if not (real := [h for h in holders if h not in generated]): raise Skip("VMAD_FIX_NO_WINNER")
    winner = real[-1]
    gens = [g for g in holders if g in generated and positions[g] > positions[winner] and not g.startswith("modops - ")]
    return winner, (max(gens, key=positions.get) if gens else winner)
def target_edids(meta, plugin, ids):
    out = {}
    for f, pos, _k, flags, obj, end in _own_records(meta[plugin]["path"]):
        if obj in ids:
            f.seek(pos + 24)
            body = decompress_record(f.read(end - pos - 24)) if flags & COMPRESSED else f.read(end - pos - 24)
            if (edid := next((p.rstrip(b"\0").decode("latin-1") for _t, p in iter_subrecords(body, wanted={b"EDID"})), None)) is not None: out[obj] = edid
    return out
def apply_vmad_fixes(fixes, items, reader, meta, positions, generated, owner_type, edid_of=None):
    rows, skipped = [], []
    for fix in fixes:
        label = _fix_label(fix)
        rows.append(row := {"id": fix["id"], "record": label, "status": FIX_INACTIVE, "reason": "", "added": [], "present": []})
        if (pk := fix["plugin"].casefold()) not in positions:
            row["reason"] = "PLUGIN_NOT_ACTIVE"
            continue
        try:
            if (rk := (pk, fix["object_id"], fix["type"].encode("latin-1"))) == PLAYER or rk not in meta[pk]["recs"]: raise Skip("VMAD_FIX_PLAYER_REFUSED" if rk == PLAYER else "VMAD_FIX_RECORD_ABSENT")
            targets = []
            for prop in fix["properties"]:
                tgt, tk = prop["target"], (prop["target"]["plugin"].casefold(), prop["target"]["object_id"])
                if tk[0] not in positions: raise Skip(f"VMAD_FIX_TARGET_PLUGIN_NOT_ACTIVE {tgt['plugin']}")
                if owner_type(tk) != tgt["type"]: raise Skip(f"VMAD_FIX_TARGET_NOT_FOUND {prop['name']}")
                if ((edid_of(tk) if edid_of else target_edids(meta, tk[0], {tk[1]}).get(tk[1])) or "").casefold() != tgt["edid"].casefold(): raise Skip(f"VMAD_FIX_TARGET_EDID_MISMATCH {prop['name']}")
                targets.append((prop["name"], tk))
            if (item := next((i for k, i in items if k == "rec" and i["rk"] == rk), None)) is None:
                winner, base_pk = _fix_holders(rk, positions, meta, generated)
                if (rec := reader.record(base_pk, rk))["flags"] & DELETED: raise Skip("WINNER_DELETED")
                subs = _decode_all(rec, owner_type)
            else: winner, base_pk, rec, subs = item["winner"], item["source"], None, item["subs"]
            if len(where := [i for i, (t, _p) in enumerate(subs) if t == "VMAD"]) != 1: raise Skip("VMAD_ABSENT" if not where else "VMAD_REPEATED")
            parts, row["added"], row["present"] = vmad_add_object_properties(subs[where[0]][1], fix["script"], targets, fix["type"])
            if not row["added"]:
                row["status"] = FIX_PRESENT
                continue
            subs = [(("VMAD", parts) if idx == where[0] else s) for idx, s in enumerate(subs)]
            if item is None: items.append(("rec", item := _rec_item(rk, fix["type"], rec, subs, [], [], winner, False, base_pk, ["VMAD"])))
            else: item["subs"], item["unchanged"], item["changed"] = subs, False, sorted(set(item["changed"]) | {"VMAD"})
            item["applied"].append({"group": f"{fix['type']}.VMAD", "loser": base_pk, "class": R.VMAD_FIX, "tags": []})
            row["status"] = FIX_APPLIED
        except (Skip, OSError, ValueError, zlib.error, struct.error, PluginError, KeyError) as exc:
            row["status"], row["reason"] = FIX_SKIPPED, exc.reason if isinstance(exc, Skip) else f"READ_ERROR {type(exc).__name__}: {exc}"
            skipped.append({"record": label, "winner": meta[pk]["name"], "reason": f"VMAD_FIX {row['reason']}"})
    return rows, skipped
def run(order, visible, generated, tagger, *, meta=None, progress=None, vmad_fixes=None):
    analysis = analyse(order, visible, generated, tagger, meta=meta, progress=progress)
    meta, positions, owner_type = analysis["meta"], analysis["positions"], type_lookup(analysis["meta"])
    for item in meta.values(): item["masters_set"] = frozenset(m.casefold() for m in item["masters"])
    items, skipped, reasons, applied_rows, notes, no_change = [], [], collections.Counter(), collections.Counter(), [], []
    with Reader(meta) as reader:
        worlds = Worlds(meta, positions, reader, owner_type)
        for plan in analysis["plans"]:
            if plan["rk"][2] in LVL_TYPES: continue
            rtype, lbl = plan["rk"][2].decode(), f"{plan['rk'][2].decode()} {plan['rk'][0]}:{plan['rk'][1]:06X}"
            if rtype not in LAYOUT and not any(forwardable(rtype, f["sub"]) for f in plan["forwards"]):
                reasons[f"NO_WHITELISTED_GROUP:{rtype}"] += 1
                skipped.append({"record": lbl, "winner": meta[plan["winner"]]["name"], "reason": f"NO_WHITELISTED_GROUP:{rtype}", "class": R.KEPT})
                continue
            try: built = build_record(plan, reader, meta, owner_type, positions, worlds)
            except (Skip, OSError, ValueError, zlib.error, struct.error, PluginError, KeyError) as exc:
                rsn = exc.reason if isinstance(exc, Skip) else f"READ_ERROR {type(exc).__name__}: {exc}"
                if isinstance(exc, Skip): reasons[rsn] += 1
                skipped.append({"record": lbl, "winner": meta[plan["winner"]]["name"], "reason": rsn})
                continue
            notes.extend({"record": lbl, **n} for n in built["notes"])
            if built["unchanged"]:
                reasons["NO_CHANGE"] += 1
                no_change.append(lbl)
                continue
            items.append(("rec", built))
            for row in built["applied"]: applied_rows[row["class"]] += 1
        fix_rows, fix_skipped = apply_vmad_fixes(load_vmad_fixes() if vmad_fixes is None else vmad_fixes, items, reader, meta, positions, generated, owner_type)
    skipped.extend(fix_skipped)
    for row in fix_rows:
        if row["status"] == FIX_APPLIED and row["record"] in no_change: reasons["NO_CHANGE"] -= 1
    applied_rows[R.VMAD_FIX] += sum(1 for r in fix_rows if r["status"] == FIX_APPLIED)
    t11 = lv.analyse(order, visible, exclude=(OUTPUT_NAME,))
    lvl, lvl_skipped, lvl_tagged = leveled_rows(analysis["plans"], t11, meta, positions)
    skipped.extend([{"record": s["record"], "winner": s["winner"], "reason": s["reason"]} for s in t11["skipped"]] + lvl_skipped)
    items.extend(("lvl", row) for row in lvl)
    parts, dropped = partition(items, order, visible)
    skipped.extend(dropped)
    return {"analysis": analysis, "items": items, "parts": parts, "skipped": skipped, "skip_reasons": dict(reasons), "no_change": [r for r in no_change if not any(x["status"] == FIX_APPLIED and x["record"] == r for x in fix_rows)], "group_notes": notes, "applied_rows": dict(applied_rows), "vmad_fixes": fix_rows, "leveled": {"t11_records": len(t11["plan"]), "t11_entries": sum(r["added"] for r in t11["plan"]), "records": len(lvl), "tag_driven_records": lvl_tagged, "entries": sum(len(r["entries"]) for r in lvl)}, "t11": t11}
def summarize(result):
    a = result["analysis"]
    by_type, by_class = collections.Counter(i["type"] for _k, i in result["items"]), collections.Counter(r["class"] for k, i in result["items"] if k == "rec" for r in i["applied"])
    reasons = collections.Counter(s["reason"].split(" ")[0] if not s["reason"].startswith("UNKNOWN_LAYOUT") else s["reason"] for s in result["skipped"])
    return {"conflict_records": a["conflict_records"], "classes": a["classes"], "classes_sum": a["classes_sum"], "invariant_ok": a["invariant_ok"], "written": len(result["items"]), "written_by_type": dict(by_type), "forwarded_rows_applied": dict(by_class), "leveled": result["leveled"], "plugins": len(result["parts"]), "skipped": len(result["skipped"]), "skip_reasons": dict(reasons.most_common(40)), "skipped_rows": result["skipped"][:50], "group_notes": collections.Counter(n["reason"] for n in result["group_notes"]).most_common(20), "errors": a["errors"][:20]}
def rules_digest():
    blob = json.dumps({"version": VERSION, "leveled": lv.VERSION, "whitelist": R.WHITELIST_TAGS, "facts": B.TAG_FACTS, "layout": LAYOUT, "order": ORDER, "normalize": NORMALIZE_ARRAYS, "sorted": SORTED_ARRAYS, "families": FAMILIES, "singles": SINGLE_SUBS, "ctda": CTDA_FUNCTIONS, "vats": VATS_FORMID_PARAMS, "lvl_forward_a": LVL_FORWARD_A, "vmad_fixes": load_vmad_fixes()}, sort_keys=True, default=lambda o: sorted(o) if isinstance(o, (set, frozenset)) else str(o))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()
def string_files(plugin_path):
    plugin, stem = Path(plugin_path), Path(plugin_path).stem.casefold() + "_"
    try: return sorted(f for folder in plugin.parent.iterdir() if folder.name.casefold() == "strings" and folder.is_dir() for f in folder.iterdir() if f.stem.casefold().startswith(stem) and f.suffix.casefold() in (".strings", ".dlstrings", ".ilstrings"))
    except OSError: return []
LOD_OUTPUT_PLUGINS, MASTERLIST_STALE_DAYS = frozenset(("dyndolod.esp", "dyndolod.esm", "occlusion.esp")), 180
def lod_input_fingerprint(order, visible, masterlist_sha=None, switch=True, cache=None, exclusions=None, tags=None): return fingerprint(order, visible, masterlist_sha, switch, cache, skip_names=LOD_OUTPUT_PLUGINS, exclusions=exclusions, tags=tags)
def masterlist_pin_info(pin, today=None):
    info = {"commit": pin.get("commit"), "sha256": pin.get("sha256"), "pinned": pin.get("pinned"), "age_days": None, "stale": False}
    try: info["age_days"], info["stale"] = (days := ((today or datetime.date.today()) - datetime.date.fromisoformat(str(pin.get("pinned")))).days), days > MASTERLIST_STALE_DAYS
    except ValueError: pass
    return info
def fingerprint(order, visible, masterlist_sha=None, switch=True, cache=None, skip_names=(), exclusions=None, tags=None):
    rows, used, tag_rows = [], set(), []
    for name in order:
        if (item := visible.get(key := str(name).casefold())) is None or key.startswith("modops - ") or key in skip_names: continue
        used.add(str(item["path"]))
        rows.append([name, stat_sha256(item["path"], cache)])
        if tags is not None: tag_rows.append([key, sorted(tags(key))])
        for table in string_files(item["path"]):
            used.add(str(table))
            rows.append([f"{name}/{table.name}", stat_sha256(table, cache)])
    if cache is not None:
        for stale in [k for k in cache if k not in used]: del cache[stale]
    return hashlib.sha256(json.dumps({"rules": rules_digest(), "masterlist": masterlist_sha, "scale": bool(switch), "plugins": rows, "exclusions": sorted(str(x).casefold() for x in exclusions or ()), "tags": tag_rows}, ensure_ascii=False).encode("utf-8")).hexdigest()
