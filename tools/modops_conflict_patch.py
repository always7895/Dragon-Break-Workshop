import collections, datetime, hashlib, json, os, struct, zlib
from pathlib import Path
import modops_bashtags as B
import modops_conflict_rules as R
import modops_leveled as lv, modops_worldfit as worldfit
from modops_conflicts import (COMPRESSED, PluginError, decompress_record, iter_records, iter_subrecords,
                              pack_grup, pack_record, pack_subrecord, read_tes4, resolve_formid, stat_sha256)
from modops_decision_engine import compact_masters, read_record, tes4_bytes as _tes4_bytes
from modops_shared import (
    StatMemo, _E_TV, ag, ap, ap_d, cf, cf_start, cfeq, cfin, cfk, cfne, extcf, fsz, g0, g2, ga, gd, geq, gl, gne,
    gs, gs_s, gseq, gv, ig, is_dict, is_list, is_text, isd_ns, isf, j0, leq, lge, lgt, llt, lne, load_consts, mkd,
    nany, ncf, ndict, nisf, nlist, nsw, ntext, nv, nx, pmap, push, qa_table, read_json, sk, stemcf, sub2, try_or,
    uniq, vapp, veq, vget, vgt, vin, vit, vl, vne, vnin, vok, vs, vt,
)
from collections import Counter as _Cnt, defaultdict as _dd
from hashlib import sha256 as _sha256
from json import dumps as _jdumps
from os.path import splitext as _pext
from struct import error as _serr, unpack as _upk
from zlib import error as _zerr
from struct import pack as _pk, unpack_from as _upf
load_consts(globals(), "conflict_patch_c")
MOD_NAME = "ModOps - Conflict Patch"
RECEIPT_NAME = ".modops-generate.json"
LVL_TYPES, PLAYER = _QT23, ("skyrim.esm", 7, b"NPC_")  # any Player override breaks its FaceGen tint
class Skip(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason
def _lskip(rt, t): return Skip('LAYOUT_SIZE {}.{}'.format(rt, t))
def _decode_spec(v):
    return ({"raw": _QT100, "fid": _QT22, "arr": _QT21}.get(v, (v,))) if (is_text(v)) else (("raw", v[1]) if veq(v, 0, "raw") else ((v[0], v[1], vt(v, 2)) if vin(v, 0, _QT20) else ("sized", tuple((s, tuple(o)) for s, o in v[1]))))
_RULES = read_json(Path(__file__).resolve().parent.parent / 'config/conflict-patch-rules.json')
LAYOUT = {rt: {sub: _decode_spec(sp) for sub, sp in subs.items()} for rt, subs in vit(_RULES, "layout")}
ORDER = {k: v.split() for k, v in vit(_RULES, "order")}
ATOMS = {k: {g.split()[0]: tuple(g.split()) for g in v.split("|")} for k, v in vit(_RULES, "one_sided")}
def layout(rtype, sub): return g2(LAYOUT, rtype, sub)
class F:
    __slots__ = ("key",)
    def __init__(self, key): self.key = key
    def __eq__(self, other): return isinstance(other, F) and self.key == other.key
    def __hash__(self): return hash(self.key)
    def __repr__(self): return f"F({self.key})"
def resolve(form_id, masters, own):
    if form_id in _QT101 and (not masters or cfne(masters[0], "skyrim.esm")): return ("skyrim.esm", form_id)  # Player / PlayerRef engine constants
    try: return resolve_formid(form_id, masters, own)
    except PluginError: raise Skip(f"FORMID_MASTER_INDEX_{(form_id >> 24) & 0xff}")
CTDA_FUNCTIONS = {k: v for v, ks in vit(_RULES, "ctda") for k in ks}
def _ctda_offsets(payload, rtype, tag):
    if len(payload) not in _QT102: raise _lskip(rtype, tag)
    kind = payload[0]
    function = _upf("<H", payload, 8)[0]
    if (codes := CTDA_FUNCTIONS.get(function)) is None: raise Skip(f"CTDA_FUNCTION_UNKNOWN {function}")
    offsets = [4] if kind & 0x04 else []
    param1 = _upf("<i", payload, 12)[0]
    for at, code in ((12, codes[0]), (16, codes[1])):
        if (code == "r" and not kind & 0x0a) or code == "f" or (code == "v" and param1 in VATS_FORMID_PARAMS): offsets.append(at)
    if vin(_upf("<I", payload, 20), 0, _QT103): offsets.append(24)
    return tuple(sorted(offsets))
def _vmad_scan(raw, rtype="?", tag="VMAD", strict_end=False):
    pos = 0
    end = len(raw)
    offsets = []
    def take(n):
        nonlocal pos
        if n < 0 or pos + n > end: raise _lskip(rtype, tag)
        pos += n
        return pos - n
    def num(fmt): return _upf(fmt, raw, take(struct.calcsize(fmt)))[0]
    def s(): return raw[take(num("<H")):pos].decode("latin-1")
    num("<h")
    if (fmt := num("<h")) not in _QT104: raise _lskip(rtype, tag)
    scripts = []
    for _ in range(num("<H")):
        name, _fl, count_at, count, props = s(), take(1), pos, num("<H"), {}
        for _ in range(count):
            pname, kind, _fl2, at, alias = s(), num("<B"), take(1), None, None
            if kind == 1: offsets.append((start := take(8)) + (0 if fmt == 1 else 4))
            elif kind == 2: s()
            elif kind in _QT19: take(1 if kind == 5 else 4)
            elif kind in _QT18:
                for _ in range(num("<I")):
                    if kind == 11: offsets.append(take(8) + (0 if fmt == 1 else 4))
                    elif kind == 12: s()
                    else: take(1 if kind == 15 else 4)
            elif kind != 0: raise _lskip(rtype, tag)
            if kind == 1: at, alias = offsets[-1], _upf("<h", raw, start + (4 if fmt == 1 else 2))[0]
            props.setdefault(pname.casefold(), (kind, at, alias))
        scripts.append(mkd('name count_at count end props', name, count_at, count, pos, props))
    if pos != end: raise Skip("VMAD_NOT_SCRIPTS_ONLY") if strict_end else _lskip(rtype, tag)
    return fmt, scripts, tuple(offsets)
def _vmad_offsets(payload, rtype, tag): return _vmad_scan(payload, rtype, tag)[2]
def vmad_parse(raw, rtype="?", tag="VMAD"): return _vmad_scan(raw, rtype, tag, strict_end=True)[:2]
def _alttex_offsets(payload, rtype, tag):
    pos = 4
    offsets = []
    if llt(payload, 4): raise _lskip(rtype, tag)
    for _ in range(_upf("<I", payload)[0]):
        if pos + 4 > len(payload): raise _lskip(rtype, tag)
        pos += 4 + _upf("<I", payload, pos)[0]
        offsets.append(pos)
        pos += 8
    if pos != len(payload): raise _lskip(rtype, tag)
    return tuple(offsets)
def decode_sub(rtype, tag, payload, masters, own, owner_type=None, strings=None):
    if rtype not in LAYOUT: raise Skip(f"UNSUPPORTED_TYPE {rtype}")
    if (spec := layout(rtype, tag)) is None: raise Skip('UNKNOWN_LAYOUT {}.{}'.format(rtype, tag))
    if (kind := spec[0]) == "lstr": return [payload if strings is None else strings(rtype, tag, payload)]
    if kind == "arr":
        if len(payload) % spec[1]: raise _lskip(rtype, tag)
        return [p for at in range(0, len(payload), spec[1]) for p in _split(payload[at:at + spec[1]], spec[2], masters, own, at)]
    if kind == "coed":
        if lne(payload, 12): raise _lskip(rtype, tag)
        owner, rest = _upf("<II", payload)
        if not owner:
            if rest: raise Skip("COED_OWNER_NOT_NPC")
            return [payload]
        if owner_type is None or owner_type(key := resolve(owner, masters, own)) != "NPC_": raise Skip("COED_OWNER_NOT_NPC")
        return [F(key), F(resolve(rest, masters, own)), payload[8:]]
    if kind in _QT17:
        if vok(spec, 1) and lne(payload, spec[1]): raise _lskip(rtype, tag)
        return [payload] if kind == "raw" else _split(payload, spec[2], masters, own, 0)
    if kind == "sized" and (offs := dict(spec[1]).get(len(payload))) is None: raise _lskip(rtype, tag)
    elif kind == "book":
        if lne(payload, 16): raise _lskip(rtype, tag)
        offs = (4,) if payload[0] & 4 else ()
    elif kind in _QT16: offs = {"vmad": _vmad_offsets, "alttex": _alttex_offsets, "ctda": _ctda_offsets}[kind](payload, rtype, tag)
    elif kind == "wrnam":
        if llt(payload, 8) or vne(_upf("<I", payload, 4), 0, (len(payload) - 8) // 8) or (len(payload) - 8) % 8: raise _lskip(rtype, tag)
        offs = tuple(range(8, len(payload), 8))
    elif kind != "sized": raise Skip(f"LAYOUT_KIND {kind}")
    return _split(payload, offs, masters, own, 0)
def _split(payload, offsets, masters, own, _base):
    parts = []
    cursor = 0
    for off in offsets:
        if off > len(payload) - 4: raise Skip("LAYOUT_SIZE")
        if off > cursor: parts.append(payload[cursor:off])
        parts.append(F(resolve(_upf("<I", payload, off)[0], masters, own)))
        cursor = off + 4
    if cursor < len(payload): parts.append(payload[cursor:])
    return parts
def encode_parts(parts, fid):
    return b"".join(p if isinstance(p, bytes) else _pk("<I", fid(p.key) if p.key else 0) for p in parts)
def encode_master(name):
    try: return name.encode("cp1252") + b"\0"
    except UnicodeEncodeError: return name.encode() + b"\0"  # e.g. a Chinese plugin name
def origins_of(subs): return {p.key[0] for _t, parts in subs for p in parts if isinstance(p, F) and p.key}
def scan_plugin(path, own):
    path, own, recs, refs = Path(path), own.casefold(), {}, {}
    with path.open("rb") as f:
        size = fsz(path)
        tes4 = read_tes4(f, size)
        masters = tes4["masters"]
        for pos, kind, flags, fid, end, _d in iter_records(f, size, tes4["start"]):
            if kind not in SKIP_TYPES and fid and (idx := (fid >> 24) & 0xff) <= len(masters): recs[((masters[idx].casefold() if idx < len(masters) else own), fid & 0xffffff, kind)] = (pos, end, flags)
            elif kind == b"REFR" and (idx := fid >> 24) < len(masters): refs[masters[idx].casefold(), fid & 0xffffff] = (pos, end, flags)
    return mkd('masters flags recs refs', masters, tes4["flags"], recs, refs)
def _vfs_roots(tagger):
    facts = ga(getattr(tagger, "__self__", tagger), "facts")
    return list(reversed(ga(facts, "data_roots") or ga(facts, "roots") or ()))
def _build_str_idx(folders):
    by_dir = {}
    bsas = {}
    for folder in folders:
        try:
            with os.scandir(folder) as it:
                for e in it:
                    low = ncf(e)
                    if low == "strings" and isd_ns(e):
                        rows = []
                        with os.scandir(e.path) as sit:
                            for sf in sit:
                                ext = _pext(sf.name)[1].casefold()
                                if ext in _QT15 and sf.is_file(follow_symlinks=False):
                                    ap(rows, _pext(sf.name)[0].casefold(), ext, Path(sf.path))
                        if rows: by_dir[folder] = sk(rows, ig(2))
                    elif low.endswith(".bsa") and e.is_file(follow_symlinks=False):
                        push(bsas, low, Path(e.path))
        except OSError: continue
    return by_dir, bsas
class Reader:
    def __init__(self, meta, cap=48, roots=(), tables=None):
        self.meta, self.cap, self.files, self.tables = meta, cap, collections.OrderedDict(), (dict(tables) if tables else {})
        self.roots = uniq((Path(r) for r in roots))
        self.fallback = uniq((Path(m["path"]).parent for m in meta.values()))
        self._str_idx = None
    def __enter__(self): return self
    def __exit__(self, *exc): self.close()
    def close(self):
        for h in self.files.values(): h.close()
        self.files.clear()
    def _handle(self, pk):
        if (h := self.files.get(pk)) is None:
            h = self.files[pk] = open(sub2(self.meta, pk, "path"), "rb")
            while lgt(self.files, self.cap): self.files.popitem(last=False)[1].close()
        else: self.files.move_to_end(pk)
        return h
    def record(self, pk, rk):
        meta, (pos, end, flags) = self.meta[pk], sub2(self.meta[pk], "recs", rk)
        hdr, body = read_record(self._handle(pk), pos, end, flags)
        return mkd('type flags header subs masters own strings', rk[2], flags, hdr, list(iter_subrecords(body)), meta["masters"], meta["name"],
                self.strings(pk))
    def strings(self, pk):
        if not g0(self.meta[pk], "flags") & 0x80: return
        if pk not in self.tables:
            if self._str_idx is None: self._str_idx = _build_str_idx(uniq([*self.roots, *self.fallback]))
            self.tables[pk] = StringTables(sub2(self.meta, pk, "path"), self.roots, self.fallback, index=self._str_idx)
        return self.tables[pk].resolve
class StringTables:
    def __init__(self, plugin_path, roots=(), fallback=(), *, index=None):
        self.plugin, self.roots, self.fallback, self.tables, self._idx = Path(plugin_path), [Path(r) for r in roots], [Path(r) for r in fallback], {}, index
    def _folders(self): return uniq([*self.roots, self.plugin.parent]) if self.roots else uniq([self.plugin.parent, *self.fallback])
    def _find(self, kind):
        stem_u = stemcf(self.plugin) + "_"
        eng = stemcf(self.plugin) + "_english"
        dot_k = "." + kind
        if self._idx is not None:
            by_dir = self._idx[0]
            for folder in self._folders():
                if not (rows := by_dir.get(folder)): continue
                if ours := [p for st, ex, p in rows if ex == dot_k and st.startswith(stem_u)]:
                    return next((p for p in ours if stemcf(p) == eng), ours[0])
            return
        for folder in self._folders():
            if (ours := [f for f in string_files(folder / self.plugin.name) if extcf(f) == dot_k]): return next((f for f in ours if stemcf(f) == eng), ours[0])
        return
    def _from_bsa(self, kind):
        from modops_vfs_engine import bsa_inventory, bsa_member_data
        stem = stemcf(self.plugin)
        want_eng = 'strings/{}_english.{}'.format(stem, kind)
        want_any = f"strings/{stem}_"
        if self._idx is not None:
            bmap = self._idx[1]
            order = {f: i for i, f in enumerate(self._folders())}
            names = (f"{stem}.bsa", f"{stem} - interface.bsa", "skyrim - interface.bsa")
            hits = [(order[p.parent], ni, p) for ni, nm in enumerate(names) for p in bmap.get(nm, ()) if p.parent in order]
            bsas = [p for _, _, p in sorted(hits)]
        else:
            bsas = [p for folder in self._folders() for p in (folder / f"{self.plugin.stem}.bsa", folder / f"{self.plugin.stem} - Interface.bsa", folder / "Skyrim - Interface.bsa") if p.is_file()]
        for bsa in bsas:
            try:
                rows = bsa_inventory(bsa)
                hit = nx((r for r in rows if cfeq(r["name"], want_eng))) or nx((r for r in rows if (n := cfk(r,
                        "name")).startswith(want_any) and n.endswith("." + kind)))
                if hit is not None:
                    with bsa.open("rb") as f: return bsa_member_data(f, hit, fsz(bsa))
            except (OSError, ValueError, _serr): continue
        return
    def table(self, kind):
        if kind not in self.tables:
            from modops_translate import parse_strings
            raw = None
            if (path := self._find(kind)) is not None:
                try: raw = path.read_bytes()
                except OSError: raise Skip("LOCALIZED_STRINGS_UNREADABLE")
            else: raw = self._from_bsa(kind)
            if raw is None: raise Skip("LOCALIZED_STRINGS_NOT_FOUND")
            try: self.tables[kind] = parse_strings(raw, kind)
            except (OSError, ValueError, _serr): raise Skip("LOCALIZED_STRINGS_UNREADABLE")
        return self.tables[kind]
    def resolve(self, rtype, tag, payload):
        from modops_lstring import table_kind
        if lne(payload, 4): raise Skip('LOCALIZED_STRING_NOT_AN_ID {}.{}'.format(rtype, tag))
        if not (sid := _upk("<I", payload)[0]): return b"\0"
        if (text := self.table(table_kind(rtype, tag)).get(sid)) is None: raise Skip('LOCALIZED_STRING_MISSING {}.{}'.format(rtype, tag))
        return text + b"\0"
def _norm_payload(payload, masters, own, tag, rtype):
    if tag in RAW_TAGS or (tag == b"CNAM" and rtype in RAW_CNAM_TYPES) or not (n := len(payload) // 4): return payload
    out = []
    changed = False
    for w in _upf(f"<{n}I", payload):
        idx = (w >> 24) & 0xff
        obj = w & 0xffffff
        if obj >= 0x800 and idx <= len(masters):
            ap(out, "F", masters[idx].casefold() if idx < len(masters) else own.casefold(), obj)
            changed = True
        else: out.append(w)
    return (tuple(out), payload[n * 4:]) if changed else payload
def groups_of(rec):
    grp = {}
    rtype_str = rec["type"].decode("latin-1")
    eff_tags = {"EFID", "EFIT", "CTDA", "CIS1", "CIS2"}
    eff_seq = [] if "EFID" in gd(ATOMS, rtype_str) else None
    for tag, payload in rec["subs"]:
        if tag == b"XCLC": payload = payload[:9]
        tag_str = tag.decode("latin-1")
        norm = None
        if rtype_str in LAYOUT and tag_str in LAYOUT[rtype_str]:
            try:
                dec = decode_sub(rtype_str, tag_str, payload, rec["masters"], rec["own"], strings=rec.get("strings"))
                norm = tuple(("F", p.key) if isinstance(p, F) else p for p in dec)
            except Skip: norm = None
        if norm is None: norm = _norm_payload(payload, rec["masters"], rec["own"], tag, rec["type"])
        if tag in (b"KWDA", b"XCLR") or (tag == b"INAM" and veq(rec, "type", b"OTFT")):
            if isinstance(norm, tuple) and leq(norm, 2) and isinstance(norm[0], tuple) and isinstance(norm[1], bytes): norm = (tuple(sk(norm[0], repr)),
                    norm[1])
            elif isinstance(norm, tuple): norm = tuple(sk(norm, repr))
            elif not len(payload) % 4: payload = b"".join(sorted(payload[i:i + 4] for i in range(0, len(payload), 4)))
        if eff_seq is not None and tag_str in eff_tags: ap(eff_seq, (tag_str, tag_str), (payload, norm))
        else: push(grp, tag, (payload, norm))
    for tag in (SET_TAGS | ({b"LNAM"} if veq(rec, "type", b"FLST") else set())) & set(grp):
        grp[tag].sort(key=lambda pair: repr(pair[1]))
    out = {k.decode("latin-1"): tuple(v) for k, v in grp.items()}
    for head, atom in gd(ATOMS, rtype_str).items():
        if head == "EFID" and eff_seq is not None:
            if eff_seq: out["EFID"] = tuple(x for pair in eff_seq for x in pair)
        elif lgt(atom, 1) and (parts := [((t, t), *out.pop(t)) for t in atom if t in out]): out[head] = sum(parts, ())
    out[B.HEADER_FLAGS] = ((None, rec["flags"] & ~COMPRESSED & ~0x00008000),)
    return out
def same(a, b): return (a is b) if (a is None or b is None) else (leq(a, len(b)) and all(veq(x, 1, y[1]) for x, y in zip(a, b)))
class FileFacts(B.DataFileResolver):
    index = property(ag('_index'))
class RecordingFacts(FileFacts):
    def __init__(self, data_roots, game_root=None):
        super().__init__(data_roots, game_root)
        self.probes = {}
    def files(self, path):
        res = super().files(path)
        self.probes[f"f:{str(path).replace(chr(92), '/').strip('/').casefold()}"] = res
        return res
    def list_dir(self, directory):
        res = super().list_dir(directory)
        self.probes[f"d:{str(directory).replace(chr(92), '/').strip('/').casefold()}"] = sorted(res) if is_list(res) else res
        return res
    def checksums(self, path):
        res = super().checksums(path)
        self.probes[f"c:{str(path).replace(chr(92), '/').strip('/').casefold()}"] = res
        return res
def probes_match(probes, data_roots, game_root=None):
    if ndict(probes): return False
    if not probes: return True
    roots = [Path(r) for r in reversed(data_roots)]
    groot = Path(game_root) if game_root else None
    facts = None
    def _one_file(rel):
        return (None if groot is None else (t if isf(t := groot / rel[3:]) else False)) if (rel.startswith("../")) else (next((p for r in roots if isf(p := r / rel)), False))
    for k, want in probes.items():
        kind, _, arg = k.partition(":")
        if kind == "d":
            if facts is None: facts = FileFacts(data_roots, game_root)
            got = facts.list_dir(arg)
            if (sorted(got) if is_list(got) else got) != want: return False
        elif kind == "f":
            found = _one_file(arg)
            if (None if found is None else bool(found)) != want: return False
        elif kind == "c":
            found = _one_file(arg)
            try: got = B.file_crc32(found) if found else None
            except OSError: return False
            if got != want: return False
        else: return False
    return True
class Tagger:
    def __init__(self, order, visible, masterlist=None, facts=None): self.order, self.visible, self.masterlist, self.facts, self.cache, self.ctx = order, visible, masterlist, facts, {}, None
    def _context(self):
        if self.ctx is None:
            from modops_conflicts import is_master_plugin
            vis = self.visible
            facts = self.facts
            def versions(p):
                if not (it := vis.get(cf(p))): return
                try: return B.description_version(it["path"])
                except (OSError, ValueError, _zerr): return
            self.ctx = B.ConditionContext(active=self.order, files=facts.files if facts else None, list_dir=facts.list_dir if facts else None,
                checksums=facts.checksums if facts else None, is_master=lambda n: is_master_plugin(n,
                it["path"]) if (it := vis.get(cf(n))) else None, versions=versions)
        return self.ctx
    def tags(self, key):
        if (key := cf(key)) not in self.cache:
            names = set()
            if (it := self.visible.get(key)) is not None:
                if self.masterlist is not None: names |= set(B.tags_for(self.masterlist, it["name"], self._context())["add"])
                try: names |= set(B.read_description_tags(it["path"]))
                except (OSError, ValueError, _zerr): pass
            self.cache[key] = frozenset(names)
        return self.cache[key]
def scan_order(order, visible):
    todo = []
    seen = set()
    for name in order:
        if (item := visible.get(key := cf(name))) is not None and key not in seen:
            seen.add(key)
            ap(todo, key, item)
    scanned = pmap(lambda kv: (kv[0], kv[1], scan_plugin(sub2(kv, 1, "path"), sub2(kv, 1, "name"))), todo, threshold=8)
    return {
        key: mkd('name path masters recs refs flags',
            item["name"], vs(item, "path"), d["masters"], d["recs"], d["refs"], d["flags"],
        )
        for key, item, d in scanned
    }
def analyse(order, visible, generated, tagger, *, meta=None):
    keys = [cf(n) for n in order if cf(n) in visible]
    meta = scan_order(order, visible) if meta is None else meta
    pos = {k: i for i, k in enumerate(keys)}
    by = _dd(list)
    gen_by = _dd(list)
    for pk in keys:
        for rk in sub2(meta, pk, "recs"):
            if vne(rk, 0, pk): vapp(gen_by if pk in generated else by, rk, pk)
    cand = [rk for rk, v in by.items() if lge(v, 2) and rk != PLAYER]
    masters = {pk: frozenset(m.casefold() for m in sub2(meta, pk, "masters")) for pk in keys}
    final, row_reason, plans, errors, records = _Cnt(), _Cnt(), [], [], []
    with Reader(meta, roots=_vfs_roots(tagger)) as reader:
        for rk in cand:
            ov = sk(by[rk], pos.get)
            origin = rk[0]
            rtype = rk[2].decode()
            label = '{} {}:{:06X}'.format(rtype, origin, rk[1])
            later_gen = [g for g in gl(gen_by, rk) if vgt(pos, g, pos[ov[-1]]) and nsw(g, "modops - ")]
            if (bad := origin not in meta or rk not in sub2(meta, origin,
                    "recs") or origin not in pos) or any(all(o in masters[p] for o in ov if o != p) for p in [ov[-1]] + later_gen):
                cls, rsn, wn = (R.KEPT, "NO_BASE_IN_DEFINING_MASTER", None) if bad else (R.RESOLVED, "WINNER_OR_LATER_PLUGIN_MASTERS_ALL",
                        sub2(meta, ov[-1], "name"))
                final[cls] += 1
                records.append(mkd('label type class forwards winner reasons', label, rtype, cls, 0, wn, [[cls, rsn, ""]]))
                continue
            winner = ov[-1]
            try:
                cache = {}
                def grp(pk, cache=cache, rk=rk):
                    if (hit := cache.get(pk)) is None: hit = cache[pk] = groups_of(reader.record(pk, rk))
                    return hit
                holders = [origin] + ov
                per_sub = _dd(dict)
                saw_equal = False
                bases = {}
                def base(pk, holders=holders): return R.base_plugin(pk, holders, masters, pos)
                wg = grp(winner)
                wbg = grp(base(winner))
                known = [m for m in ov[:-1] if m in masters[winner]]
                atoms = gd(ATOMS, rtype)
                for loser in (p for p in ov[:-1] if not sub2(sub2(meta, p, "recs"), rk, 2) & DELETED):
                    bases[loser] = lbase = base(loser)
                    bg = grp(lbase)
                    lg = grp(loser)
                    tag_set = tagger(loser)
                    for sub in sorted(set(lg) | set(bg)):
                        lv_ = lg.get(sub)
                        bv_ = bg.get(sub)
                        wv_ = wg.get(sub)
                        if same(lv_, bv_): continue
                        if same(lv_, wv_): saw_equal = True
                        else:
                            cov = B.tags_covering(rtype, sub, tag_set)
                            pure = (
                                R.pure_addition({p[1] for p in (lv_ or ())}, {p[1] for p in (bv_ or ())}, {p[1] for p in (wv_ or ())})
                                if (sub.encode() in SET_TAGS or (rtype == "FLST" and sub == "LNAM")) else False
                            )
                            per_sub[sub][loser] = mkd('tagged tag_whitelisted pure_add cov newer',
                                bool(cov), R.whitelisted(rtype, sub, cov) if cov else False, pure, tuple(cov),
                                any(vgt(pos, m, pos[loser]) and same(grp(m).get(sub), wv_) and not same(wv_,
                                        grp(base(m)).get(sub)) for m in ov[:-1] if m in known or loser in masters[m]),
                            )
                row_classes = []
                forwards = []
                row_here = []
                for sub, rows in per_sub.items():
                    for loser, (cls, reason) in R.classify_group(rtype, sub, winner, R.untagged_kind(wg.get(sub), wbg.get(sub), equal=same), rows,
                            masters, pos, sub in atoms or R.whitelisted(rtype, sub)).items():
                        row_reason[f"{cls}|{reason}"] += 1
                        row_classes.append(cls)
                        row_here.append([cls, reason, sub])
                        if cls in (R.FORWARD_TAGGED,
                                R.FORWARD_A): forwards.append(mkd('sub loser class reason tags base', sub, loser, cls, reason, sub2(rows, loser, "cov"),
                                        bases[loser]))
                top, empty = (R.record_class(row_classes), "FROM_ROWS") if row_classes else (R.KEPT, "WINNER_EQUAL_ONLY" if saw_equal else "NO_FIELD_DIFF_ITM_OF_BASE")
                final[top] += 1
                if not row_classes: row_here.append([R.KEPT, empty, ""])
                records.append(mkd('label type class forwards winner reasons', label, rtype, top, len(forwards), sub2(meta, winner, "name"), row_here))
                if forwards: plans.append(mkd('rk winner holders later_gen forwards class', rk, winner, holders, later_gen, forwards, top))
            except (OSError, ValueError, _zerr, _serr, KeyError, PluginError) as exc: errors.append('{}: {}: {}'.format(rk, type(exc).__name__, exc))
    return mkd('conflict_records classes classes_sum invariant_ok row_reasons plans records errors meta positions masters', len(cand), dict(final),
            total := sum(final.values()), total == len(cand) - len(errors) and not errors, dict(row_reason), plans, records, errors, meta, pos, masters)
PLAYER_OPPOSITE = _QT14  # the enable parent xEdit writes when it undeletes and disables a reference
def _ref_state(f, pos, end, flags, masters, own):
    subs = dict(iter_subrecords(read_record(f, pos, end, flags)[1]))
    parent = subs.get(b"XESP")
    return bool(flags & DISABLED), parent and (resolve(_upf("<I", parent)[0], masters, own), parent[4] & 1), _upf("<3f", subs.get(b"DATA", bytes(12)))
def shown_again(meta, positions, masters, generated):
    holders = _dd(list)
    found = []
    origins = _dd(dict)
    for pk in (k for k in positions if k not in generated):
        for key in sub2(meta, pk, "refs"): vapp(holders, key, pk)
    for key, ov in holders.items():
        flags = [sub2(sub2(meta, p, "refs"), key, 2) for p in ov]
        if llt(ov, 2) or flags[-1] & (DISABLED | DELETED) or vnin(key, 0, positions): continue
        if (at := max((i for i, x in enumerate(flags) if x & DISABLED), default=None)) is None or vin(ov, at, masters[ov[-1]]): continue
        ap(found, key, ov[at], ov[-1], any(m in masters[ov[-1]] or vin(ov, at, masters[m]) for m in ov[at + 1:-1]))
        origins[key[0]][key[1]] = None
    for origin, wanted in origins.items():
        for f, pos, _k, flags, obj, end in _own_records(sub2(meta, origin, "path")):
            if obj in wanted: wanted[obj] = _ref_state(f, pos, end, flags, sub2(meta, origin, "masters"), origin)
    handles = collections.OrderedDict()
    def state(pk, key):
        if pk in handles: handles.move_to_end(pk)
        else:
            if lge(handles, 64): try_or(handles.popitem(last=False)[1].close, None, OSError)
            handles[pk] = open(sub2(meta, pk, "path"), "rb")
        return _ref_state(handles[pk], *sub2(meta[pk], "refs", key), sub2(meta, pk, "masters"), pk)
    rows = []
    left = 0
    try:
        for key, hider, winner, newer in found:
            if (was := sub2(origins, key[0], key[1])) is None or was[0]: continue
            hid = state(hider, key)
            now = state(winner, key)
            if (newer or vnin(hid, 1, (None, PLAYER_OPPOSITE)) or vne(now, 1, was[1])
                    or max(abs(a - b) for a, b in zip(now[2], was[2])) > 1):
                left += 1
            else:
                ap_d(rows, 'reference hidden_by shown_by', '{}:{:06X}'.format(sub2(meta, key[0], 'name'), key[1]), sub2(meta, hider, "name"),
                        sub2(meta, winner, "name"))
    finally:
        for fh in handles.values(): try_or(fh.close, None, OSError)
    return rows, left
def hidden_ini(rows):
    return "[Properties]\n" + j0(("0x{1}~{0}|flags(0x800)\n".format(*r["reference"].rsplit(":", 1)) for r in rows)) if rows else ""
_CF = qa_table("conflict_families")
FAMILIES = {k: {**v, "subs": vt(v, "subs")} for k, v in vit(_CF, "families")}
SINGLE_SUBS = frozenset(_CF["single_subs"])
DERIVED_SUBS = frozenset(_CF["derived_subs"])
_MODE_TAGS = {k: tuple(v) for k, v in vit(_CF, "mode_tags")}
def family_of(rtype, sub):
    for name, fam in FAMILIES.items():
        if (veq(fam, "primary", sub) and not (name == "outfit" and rtype != "OTFT")
                and not (name == "formlist" and rtype != "FLST")
                and not (name == "spells" and rtype not in _QT13)
                and not (name in _QT12 and rtype != "NPC_")):
            return name
    return
def forwardable(rtype, sub): return bool(family_of(rtype, sub)) or sub in SINGLE_SUBS or sub in ATOMS.get(rtype, ())
def _items(name, dsubs):
    items = []
    for tag, parts in dsubs:
        if name in _QT11 and tag in _QT10: items.extend((p.key, None) for p in parts if isinstance(p, F))
        elif name == "inventory" and tag == "CNTO": items.append([parts[0].key, bytes(parts[1]), None])
        elif name == "inventory" and tag == "COED" and items: items[-1][2] = parts
        elif name in _QT9 and tag in _QT8: ap(items, parts[0].key, None)
        elif name == "factions" and tag == "SNAM": ap(items, parts[0].key, bytes(parts[1]))
    return [tuple(i) if is_list(i) else i for i in items]
def _validate_effects(rtype, dsubs):
    if nany((t == "OBND" and leq(p, 1) and isinstance(p[0], bytes) and leq(p[0], 12) for t, p in dsubs)): raise Skip(f"INVALID_EFFECT_GRAMMAR {rtype}:OBND")
    state, count = _QT105  # 0=expect EFID, 1=expect EFIT, 2=after EFIT, 3=after CTDA
    for t, _ in dsubs:
        if t == "EFID":
            if state == 1: raise Skip(f"INVALID_EFFECT_GRAMMAR {rtype}:EFID")
            state, count = 1, count + 1
        elif t == "EFIT":
            if state != 1: raise Skip(f"INVALID_EFFECT_GRAMMAR {rtype}:EFIT")
            state = 2
        elif t == "CTDA":
            if state not in _QT106: raise Skip(f"INVALID_EFFECT_GRAMMAR {rtype}:CTDA")
            state = 3
        elif t in _QT7:
            if state != 3: raise Skip('INVALID_EFFECT_GRAMMAR {}:{}'.format(rtype, t))
    if state == 1 or count < 1: raise Skip(f"INVALID_EFFECT_GRAMMAR {rtype}:EMPTY")
def _build_family(name, items):
    count = _pk("<I", len(items))
    if name in _QT962: return ([] if not items else ([("KSIZ", [count])] if name == "keywords" else []) + [(_QT963[name], [F(i[0]) for i in items])])
    if name == "inventory": return ([("COCT", [count])] if items else []) + [s for ident, payload, coed in items for s in ([("CNTO", [F(ident), payload])] + ([("COED", coed)] if coed else []))]
    if name == "spells": return ([("SPCT", [count])] if items else []) + [("SPLO", [F(i[0])]) for i in items]
    return [("LNAM", [F(i[0])]) for i in items] if name == "formlist" else ([("SNAM", [F(i[0]), i[1]]) for i in items] if name == "factions" else [("PKID",
        [F(i[0])]) for i in items] if name == "packages" else [])
def _modes(name, tags):
    if not (spec := _MODE_TAGS.get(name)): return {"merge": False}
    tset = set(tags)
    return mkd('merge add remove change', True, vin(spec, 0, tset), vin(spec, 1, tset), bool(spec[2] and vin(spec, 2, tset)))
def _ik(item): return (item[0], vt(item, 2) if is_list(item[2]) else item[2]) if lge(item, 3) else item[0]
def merge_items(winner_items, base_items, loser_items, *, add, remove, change, ordered):
    base_ids = {_ik(i) for i in base_items}
    loser_ids = {_ik(i) for i in loser_items}
    base_by = {_ik(i): i for i in base_items}
    result = [i for i in winner_items if not (remove and _ik(i) in base_ids - loser_ids)]
    if change:
        l_chg = {_ik(i): i for i in loser_items if _ik(i) in base_by and i != base_by[_ik(i)]}
        result = [l_chg[k] if (k := _ik(i)) in l_chg and i == base_by[k] else i for i in result]
    if add:
        have = {_ik(i) for i in result}
        for at, item in enumerate(loser_items):
            if (k := _ik(item)) not in base_ids and k not in have:
                if ordered:
                    ins = nx((hit + 1 for prev in reversed(loser_items[:at])
                                if (hit := nx((j for j, r in enumerate(result) if _ik(r) == _ik(prev)))) is not None))
                    if ins is None:
                        ins = next((hit for nxt in loser_items[at + 1:]
                                    if (hit := nx((j for j, r in enumerate(result) if _ik(r) == _ik(nxt)))) is not None),
                                   0 if at == 0 else len(result))
                else:
                    ins = len(result)
                result.insert(ins, item)
                have.add(k)
    return result
def _template_blocks(subs, bit):
    if bit is None: return False
    flags = nx((_upf("<H", p, 18)[0] for t, p in subs if t == b"ACBS" and lge(p, 24)))
    return bool(next((_upk("<I", p)[0] for t, p in subs if t == b"TPLT" and leq(p, 4)), 0) and flags is not None and flags & (1 << bit))
def _decode_all(rec, owner_type, tags=None):
    rt = rec["type"].decode()
    return [(t.decode("latin-1"), decode_sub(rt, t.decode("latin-1"), p, rec["masters"], rec["own"], owner_type, rec.get("strings"))) for t, p in rec["subs"] if tags is None or t.decode("latin-1") in tags]
SORTED_ARRAYS = _QT6
def _semantic(rtype, dsubs):
    return [(t, sk(p, lambda f: f.key or _QT964) if (("*", t) in SORTED_ARRAYS or (rtype, t) in SORTED_ARRAYS) and all(isinstance(x,
            F) for x in p) else list(p)) for t, p in dsubs]
def _place(rtype, dsubs, new):
    if not (order := ORDER.get(rtype)) or sub2(new, 0, 0) not in order: raise Skip("POSITION_UNKNOWN")
    idx = order.index(sub2(new, 0, 0))
    for tag, _p in dsubs:
        if tag not in order: raise Skip("POSITION_UNKNOWN")
    at = next((i for i, (tag, _p) in enumerate(dsubs) if order.index(tag) > idx), len(dsubs))
    return dsubs[:at] + list(new) + dsubs[at:]
def _grup_walk(f, start, end, on_rec, on_grup=None, ctx=None, err_cls=PluginError):
    pos = start
    while pos < end:
        f.seek(pos)
        if lne(head := f.read(24), 24): raise err_cls(f"truncated header at offset {pos}")
        kind = head[:4]
        count = _upf("<I", head, 4)[0]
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
            gt = _upf("<I", head, 12)[0]
            return None if world is None and gt == 0 and head[8:12] == b"WRLD" else (resolve(_upf("<I", head, 8)[0], masters,
                own) if gt == 1 else (world if (gt in _QT108 and world is not None) else False))
        def on_rec(_f, _p, head, _c, world):
            if head[:4] == b"CELL" and world is not None: out[resolve(_upf("<I", head, 12)[0], masters, own)] = world
        _grup_walk(f, tes4["start"], size, on_rec, on_grup)
    return out
class Worlds:
    def __init__(self, meta, positions, reader, owner_type):
        self.meta, self.positions, self.reader, self.owner_type, self.cells, self.built = meta, positions, reader, owner_type, {}, {}
    def cell_world(self, pk, rk):
        if pk not in self.cells: self.cells[pk] = world_cells(sub2(self.meta, pk, "path"), sub2(self.meta, pk, "name"))
        return vget(self.cells, pk, rk[:2])
    def world(self, wkey):
        if wkey not in self.built:
            try: self.built[wkey] = self._build(wkey)
            except Skip as exc: self.built[wkey] = exc
        if isinstance(self.built[wkey], Skip): raise Skip(self.built[wkey].reason)
        return self.built[wkey]
    def _build(self, wkey):
        if not (holders := [pk for pk in self.meta if (rk := (wkey[0], wkey[1], b"WRLD")) in sub2(self.meta, pk, "recs") and nsw(pk,
                "modops - ")]): raise Skip("WORLD_NOT_FOUND")
        if (rec := self.reader.record(base := max(holders, key=lambda pk: self.positions.get(pk, -1)), rk))["flags"] & DELETED: raise Skip("WORLD_DELETED")
        return mkd('rk type header flags subs applied notes winner unchanged changed source', rk, "WRLD", rec["header"], rec["flags"],
                _decode_all({**rec, "subs": [(t, p) for t, p in rec["subs"] if t != b"OFST"]}, self.owner_type), [], [], base, False, ["OFST"], base)
def _replace_subs(dsubs, rtype, tags, new):
    if (first := nx((i for i, (t, _) in enumerate(dsubs) if t in tags))) is not None:
        rest = [s for s in dsubs if vnin(s, 0, tags)]
        before = sum(1 for s in dsubs[:first] if vnin(s, 0, tags))
        return rest[:before] + new + rest[before:]
    return _place(rtype, dsubs, new) if new else dsubs
def _rec_item(rk, rtype, rec, subs, applied, notes, winner, unchanged, source, changed, world=None, grid=None):
    return mkd('rk type header flags subs applied notes winner unchanged source changed world grid', rk, rtype, rec["header"], rec["flags"], subs,
            applied, notes, winner, unchanged, source, changed, world, grid)
def build_record(plan, reader, meta, owner_type, positions, worlds=None):
    rk, winner = gv(plan, 'rk winner')
    rtype = sub2(plan, "rk", 2).decode()
    gens = [g for g in plan["later_gen"] if nsw(g, "modops - ")]
    base_pk = max(gens, key=positions.get) if gens else winner
    if (wrec := reader.record(base_pk, rk))["flags"] & DELETED: raise Skip("WINNER_DELETED")
    world = grid = None
    if rtype == "CELL":
        if not (data := next((p for t, p in wrec["subs"] if t == b"DATA"), b"")): raise Skip("CELL_WITHOUT_DATA")
        if not data[0] & 1:
            if worlds is None: raise Skip("EXTERIOR_CELL")
            if wrec["flags"] & 0x400: raise Skip("PERSISTENT_WORLD_CELL")  # belongs directly under World Children, not in a block
            if (wkey := worlds.cell_world(base_pk, rk)) is None: raise Skip("EXTERIOR_CELL_WORLD_UNKNOWN")
            if llt(xclc := next((p for t, p in wrec["subs"] if t == b"XCLC"), b""), 8): raise Skip("EXTERIOR_CELL_WITHOUT_GRID")
            grid = _upf("<ii", xclc)
            world = {"key": wkey, "built": worlds.world(wkey)}
    dsubs = _decode_all(wrec, owner_type)
    original, by_family, by_single, notes, applied, changed = [(t, list(p)) for t, p in dsubs], {}, {}, [], [], set()
    wgroups, ggroups = (groups_of(reader.record(winner, rk)), groups_of(wrec)) if gens else _QT109
    def gen_changed(subs): return bool(gens) and any(not same(wgroups.get(s), ggroups.get(s)) for s in subs)
    for fw in plan["forwards"]:
        if vin(fw, "loser", sub2(meta, winner, "masters_set")): raise Skip("WINNER_MASTERS_LOSER")
        if (name := family_of(rtype, sub := fw["sub"])): push(by_family, name, fw)
        elif forwardable(rtype, sub): push(by_single, sub, fw)
        elif sub not in DERIVED_SUBS and nsw(sub, "~"): notes.append({"group": f"{rtype}.{sub}", "reason": "UNSUPPORTED_GROUP"})
    for name, fws in by_family.items():
        fam = FAMILIES[name]
        label = f"{rtype}.{sub2(FAMILIES, name, 'primary')}"
        if _template_blocks(wrec["subs"], fam["bit"]): notes.append({"group": label, "reason": "TEMPLATED_NPC_TRAIT"})
        elif gen_changed(fam["subs"]): notes.append({"group": label, "reason": "GENERATOR_CHANGED_GROUP"})
        else:
            try:
                current = _items(name, [(t, p) for t, p in dsubs if t in fam["subs"]])
                for fw in sk(fws, lambda x: (vne(x, "class", R.FORWARD_A), veq(x, "reason", "B_PURE_ADDITION"), positions[x["loser"]])):
                    litems = _items(name, _decode_all(reader.record(fw["loser"], rk), owner_type, set(fam["subs"])))
                    modes = mkd('merge add remove change', True, True, False, False) if veq(fw, "reason",
                            "B_PURE_ADDITION") else (_modes(name, fw["tags"]) if veq(fw, "class", R.FORWARD_TAGGED) else {"merge": False})
                    current = merge_items(current, _items(name, _decode_all(reader.record(fw["base"], rk), owner_type, set(fam["subs"]))), litems, add=modes["add"], remove=modes["remove"], change=modes["change"], ordered=name == "packages") if modes["merge"] else litems
                    applied.append(mkd('group loser class tags', label, fw["loser"], fw["class"], list(fw["tags"])))
                dsubs = _replace_subs(dsubs, rtype, fam["subs"], _build_family(name, current))
                changed.update(fam["subs"])
            except Skip as exc: notes.append({"group": label, "reason": exc.reason})
    for sub, fws in by_single.items():
        if gen_changed([sub]): notes.append({"group": f"{rtype}.{sub}", "reason": "GENERATOR_CHANGED_GROUP"})
        else:
            try:
                fw = max(fws, key=lambda x: positions[x["loser"]])
                new = _decode_all(reader.record(fw["loser"], rk), owner_type, tags := set(g2(ATOMS, rtype, sub, (sub,))))
                if sub == "ACBS":
                    w_acbs = nx((p for t, p in wrec["subs"] if t == b"ACBS"))
                    if not new or not w_acbs or llt(sub2(new[0], 1, 0), 20) or llt(w_acbs, 20) or sub2(new[0], 1,
                            0)[18:20] != w_acbs[18:20]: raise Skip("TEMPLATE_FLAGS_DIFFER")  # they decide which other fields count
                dsubs = _replace_subs(dsubs, rtype, tags, new)
                if rtype in _QT5 and tags & _QT4:
                    _validate_effects(rtype, dsubs)
                applied.append(mkd('group loser class tags', f"{rtype}.{sub}", fw["loser"], fw["class"], list(fw["tags"])))
                changed |= tags
            except Skip as exc: notes.append({"group": f"{rtype}.{sub}", "reason": exc.reason})
    return _rec_item(rk, rtype, wrec, dsubs, [] if (unchanged := _semantic(rtype, dsubs) == _semantic(rtype, original)) else applied, notes, winner, unchanged, base_pk, sorted(changed), world, grid)
def record_origins(built):
    origins = {sub2(built, "rk", 0)} | origins_of(built["subs"]) | (record_origins(built["land"]) if built.get("land") else set())
    return origins | record_origins(sub2(built, "world", "built")) if built.get("world") else origins
def record_data(built, fid):
    body = b"".join(pack_subrecord(tag, encode_parts(parts, fid)) for tag, parts in built["subs"])
    form_id = fid(built["rk"][:2])
    below = _grup(form_id, 6, _grup(form_id, 9, record_data(built["land"], fid)[1])) if built.get("land") else b""
    return form_id, pack_record(built["header"], body, form_id) + below
def add_landscape(taken, items, reader, meta, owner_type, positions, generated, worlds, skipped):
    for key, (pk, pos, end, flags, cell) in taken.items():
        rk = (*cell, b"CELL")
        land = (*key, b"LAND")
        sub2(meta, pk, "recs")[land] = pos, end, flags
        try:
            if (item := nx((i for k, i in items if k == "rec" and veq(i, "rk", rk)))) is None:
                holders = sk((p for p in positions if rk in sub2(meta, p, "recs") and nsw(p, "modops - ")), positions.get)
                winner = [p for p in holders if p not in generated][-1]
                item = build_record(mkd('rk winner later_gen forwards', rk, winner, holders[holders.index(winner) + 1:], []), reader, meta, owner_type,
                        positions, worlds)
                ap(items, "rec", item)
            rec = reader.record(pk, land)
            item.update(land=_rec_item(land, "LAND", rec, _decode_all(rec, owner_type), [], [], pk, False, pk, []), unchanged=False)
            vapp(item, "applied", mkd('group loser class tags', "LAND", pk, R.FORWARD_A, []))
        except Skip as exc: ap_d(skipped, 'record winner reason', 'LAND {}:{:06X}'.format(key[0], key[1]), sub2(meta, pk, "name"), exc.reason)
_LVL_LISTS_MEMO = StatMemo(4096, copy_on_return=True)
_REAL_READ_LISTS = lv.read_lists
def _lvl_lists(cache, meta, pk):
    if (hit := cache.get(pk)) is None:
        p = sub2(meta, pk, "path")
        hit = cache[pk] = _LVL_LISTS_MEMO.get_or_compute(p, lv.read_lists) if lv.read_lists is _REAL_READ_LISTS else lv.read_lists(p)
    return hit
LVL_HEAD = _QT3
LVL_FORWARD_A = _QF110
def _lvl_err(rec): return "LEVELED_" + sub2(rec, "problems", 0).replace(" ", "_").upper()[:40]
def _lvl_check(rec):
    if rec["problems"]: raise Skip(_lvl_err(rec))
    return rec
def _lvl_apply_forward_a(row, record, fws, lists, positions, key, winner_entries):
    groups = {}
    changed = False
    def ek(e): return (e[0], e[1], e[2])
    for fw in fws:
        if fw["sub"].startswith("~") or vin(fw, "sub", _QT2): continue
        if veq(fw, "reason", "B_PURE_ADDITION"):
            if vne(fw, "sub", "LVLO"): raise Skip("LEVELED_FORWARD_" + fw["sub"])
            lrec = _lvl_check(lists(fw["loser"])[key])
            brec = _lvl_check(lists(fw["base"])[key])
            base = {ek(e) for e in brec["entries"]}
            changed |= bool(lv.add_entries(row["entries"], [e for e in lrec["entries"] if ek(e) not in base]))
        elif vnin(fw, "sub", LVL_FORWARD_A): raise Skip("LEVELED_FORWARD_" + fw["sub"])
        elif vnin(fw, "sub", groups) or vgt(positions, fw["loser"], positions[groups[fw["sub"]]]): groups[fw["sub"]] = fw["loser"]
    for sub, loser in groups.items():
        lrec = _lvl_check(lists(loser)[key])
        tag = sub.encode()
        if tag == b"LVLO":
            keep = {ek(e) for e in winner_entries}
            entries = list(lrec["entries"])
            have = {ek(e) for e in entries}
            row["entries"] = entries + [e for e in row["entries"] if ek(e) not in keep and ek(e) not in have]
        else:
            new = nx((p for t, p in lrec["subs"] if t == tag))
            subs = [x for x in record["subs"] if vne(x, 0, tag)]
            if new is not None: subs.insert(next((i for i, (t, _p) in enumerate(subs) if t in LVL_HEAD and LVL_HEAD.index(t) > LVL_HEAD.index(tag)), len(subs)) if tag in LVL_HEAD else len(subs), (tag, new))
            record["subs"] = subs
            if tag == b"LVLG": record["lvlg"] = lrec["lvlg"] if new is not None else None
        changed = True
    return changed
def leveled_rows(plans, t11, meta, positions):
    rows = {r["key"]: r for r in t11["plan"]}
    skipped = []
    cache = {}
    tagged = 0
    for plan in plans:
        if (rtype := sub2(plan, "rk", 2)) not in LVL_TYPES: continue
        key = plan["rk"][:2]
        fws = [f for f in plan["forwards"] if veq(f, "class", R.FORWARD_TAGGED) and {"Relev", "Delev"} & set(f["tags"])]
        fws_a = [f for f in plan["forwards"] if veq(f, "class", R.FORWARD_A)]
        if not fws and not fws_a: continue
        winner = plan["winner"]
        try:
            wrec = sub2(_lvl_lists(cache, meta, winner), "lists", key)
            row = {**rows[key],
                    "entries": list(sub2(rows, key, "entries"))} if key in rows else mkd('key type winner overriders added added_by entries record',
                            key, rtype.decode(), sub2(meta, winner, "name"), [], 0, {}, list(wrec["entries"]), wrec)
            record = {**row["record"], "subs": list(sub2(row, "record", "subs"))}
            changed = forced = False
            if fws_a:
                changed |= _lvl_apply_forward_a(row, record, fws_a, lambda pk: _lvl_lists(cache, meta, pk)["lists"], positions, key, _lvl_check(wrec)["entries"])
                forced = True
            for fw in sk({f["loser"] for f in fws}, positions.get):
                mine = [f for f in fws if veq(f, "loser", fw)]
                tags = {t for f in mine for t in f["tags"]}
                lrec, brec = _lvl_check(sub2(_lvl_lists(cache, meta, fw), "lists", key)), _lvl_check(sub2(_lvl_lists(cache, meta, sub2(mine, 0,
                        "base")), "lists", key))
                _lvl_check(wrec)
                base_by = {e[0]: (e[1], e[2]) for e in brec["entries"]}
                base_lv = {(e[0], e[1]): e[2] for e in brec["entries"]}
                multi = {e[0] for e in brec["entries"] if sum(1 for x in brec["entries"] if veq(x, 0, e[0])) > 1}
                Ctr = _Cnt
                k2 = ig(0, 1)
                k3 = lambda e: tuple(e[:3])
                b_cnt = Ctr(map(k3, brec["entries"]))
                l_cnt = Ctr(map(k3, lrec["entries"]))
                b_lv_cnt = Ctr(map(k2, brec["entries"]))
                l_lv_cnt = Ctr(map(k2, lrec["entries"]))
                if "Delev" in tags:
                    drop_ids = set(base_by) - {e[0] for e in lrec["entries"]}
                    drop_lvs = {k for k in base_lv if vin(k, 0, multi)} - {(e[0], e[1]) for e in lrec["entries"]}
                    kept = [e for e in row["entries"] if vnin(e, 0, drop_ids) and (e[0], e[1]) not in drop_lvs]
                    r_cnt = Ctr(map(k3, kept))
                    r_lv_cnt = Ctr(map(k2, kept))
                    lv_trim = {lk: min(b_lv_cnt[lk] - l_lv_cnt[lk], max(0, r_lv_cnt[lk] - l_lv_cnt[lk])) for lk in b_lv_cnt if 0 < l_lv_cnt[lk] < b_lv_cnt[lk]}
                    trim = {
                        k: min(b_cnt[k] - l_cnt[k], max(0, r_cnt[k] - l_cnt[k]), g0(lv_trim, k[:2]))
                        for k in b_cnt if 0 <= l_cnt[k] < b_cnt[k] and g0(lv_trim, k[:2]) > 0
                    }
                    if any(trim.values()):
                        def _drop_dup(e):
                            t = k3(e)
                            lk = k2(e)
                            if g0(trim, t) > 0 and g0(lv_trim, lk) > 0:
                                trim[t] -= 1
                                lv_trim[lk] -= 1
                                return True
                            return False
                        kept = [e for e in kept if not _drop_dup(e)]
                    changed, row["entries"] = changed | (lne(kept, vl(row, "entries"))), kept
                if "Relev" in tags:
                    add_l = [e for e in lrec["entries"] if (e[0], e[1]) not in base_lv and (vnin(e, 0, base_by) or vin(e, 0, multi))]
                    changed |= bool(lv.add_entries(row["entries"], add_l, key=ig(0, 1)))
                    for e in lrec["entries"]:
                        if (e[0], e[1]) in base_lv and vne(e, 2,
                                base_lv[(e[0], e[1])]): row["entries"], changed = [(e if (x[0], x[1]) == (e[0], e[1]) else x) for x in row["entries"]], True
                        elif vin(e, 0, base_by) and (e[0],
                                e[1]) not in base_lv and sum(1 for x in brec["entries"] if veq(x, 0,
                                        e[0])) == 1: row["entries"], changed = [(e if veq(x, 0, e[0]) else x) for x in row["entries"]], True
                    b_id, l_id, r_id = (Ctr(e[0] for e in es) for es in (brec["entries"], lrec["entries"], row["entries"]))
                    r_cnt = Ctr(map(k3, row["entries"]))
                    l_ex = {k3(e): e for e in lrec["entries"]}
                    for k, ln in l_cnt.items():
                        fid = k[0]
                        if vgt(l_id, fid, b_id[fid]) and not (b_id[fid] and nv(r_id, fid)):
                            add_n = min(ln - b_cnt[k], ln - r_cnt[k], l_id[fid] - max(b_id[fid], r_id[fid]))
                            if add_n > 0:
                                ex = l_ex[k]
                                row["entries"].extend([list(ex) if is_list(ex) else ex for _ in range(add_n)])
                                r_id[fid] += add_n
                                changed = True
                    for tag in _QT1:
                        if (new := nx((p for t, p in lrec["subs"] if t == tag))) is not None and new != nx((p for t,
                                p in brec["subs"] if t == tag)) and any(t == tag for t, _ in record["subs"]):
                            if tag == b"LVLG": record["lvlg"] = lrec["lvlg"]
                            record["subs"], changed = [(t, new if t == tag else p) for t, p in record["subs"]], True
            if not changed and not forced: continue
            row["entries"].sort(key=ig(1))
            if lgt(row["entries"], lv.MAX_ENTRIES): raise Skip(f"LEVELED_OVER_{lv.MAX_ENTRIES}_ENTRIES")
            row["record"], row["tag_driven"] = record, changed
            rows[key] = row
            tagged += bool(changed)
        except (Skip, KeyError, PluginError) as exc: ap_d(skipped, 'record winner reason', '{} {}:{:06X}'.format(rtype.decode(), key[0], key[1]),
                sub2(meta, winner, "name"), exc.reason if isinstance(exc, Skip) else f"LEVELED_READ {type(exc).__name__}")
    return list(rows.values()), skipped, tagged
def part_name(number): return OUTPUT_NAME if number == 1 else '{} {}.esp'.format(MOD_NAME, number)
def _block_labels(form_id): return (form_id & 0xffffff) % 10, ((form_id & 0xffffff) // 10) % 10
def _grup(label, group_type, inner): return pack_grup(label if isinstance(label, bytes) else _pk("<I", label), inner, group_type)
def exterior_labels(grid): return _pk("<hh", grid[1] // 32, grid[0] // 32), _pk("<hh", grid[1] // 8, grid[0] // 8)
def _origins(kind, item): return record_origins(item) if kind == "rec" else lv.row_origins(item)
def _label(entry): return '{} {}:{:06X}'.format(sub2(entry, 1, 'type'), (k := sub2(entry, 1, 'rk') if veq(entry, 0, 'rec') else sub2(entry, 1, 'key'))[0], k[1])
def _nested_blocks(pairs, label_fn, t1, t2, sort_blocks=False):
    blocks = {}
    for key, data in pairs:
        b, s = label_fn(key)
        push(blocks.setdefault(b, {}), s, data)
    ks = sorted(blocks) if sort_blocks else blocks
    return b"".join(_grup(b, t1, b"".join(_grup(s, t2, b"".join(sub2(blocks, b, s))) for s in (sorted(blocks[b]) if sort_blocks else blocks[b]))) for b in ks)
def _cell_group(records): return _grup(b"CELL", 0, _nested_blocks(sorted(records), _block_labels, 2, 3, True))
def _world_group(worlds, cells, fid):
    def one(wkey):
        wfid, wdata = record_data(worlds[wkey], fid)
        body = _nested_blocks(sk(gl(cells, wkey), lambda c: (sub2(c, 0, 1) // 32, sub2(c, 0, 0) // 32, sub2(c, 0, 1), sub2(c, 0, 0))), exterior_labels, 4, 5)
        return wdata + (_grup(_pk("<I", wfid), 1, body) if body else b"")
    return _grup(b"WRLD", 0, b"".join(one(w) for w in sorted(worlds)))
def build_plugin(items, order, visible, number=1):
    pos = {cf(n): i for i, n in enumerate(order)}
    used = set()
    worlds = {}
    for kind, item in items:
        used |= _origins(kind, item)
        if kind == "rec" and item.get("world"): worlds[sub2(item, "world", "key")] = sub2(item, "world", "built")
    (masters, fid), by_type, cells = compact_masters(used, pos), _dd(list), _dd(list)
    for kind, item in items:
        if kind == "rec" and item.get("world"): vapp(cells, sub2(item, "world", "key"), (vt(item, "grid"), record_data(item, fid)[1]))
        else: vapp(by_type, item["type"], record_data(item, fid) if kind == "rec" else lv.row_record(item, fid))
    content = b"".join(_cell_group(by_type[rt]) if rt == "CELL" else _grup(rt.encode(), 0, b"".join(d for _f, d in sorted(by_type[rt]))) for rt in sorted(by_type)) + (_world_group(worlds, cells, fid) if worlds else b"")
    lands = [i["land"] for k, i in items if k == "rec" and i.get("land")]
    tes4 = _tes4_bytes([encode_master(sub2(visible, k, "name")) for k in masters], records := len(items) + len(worlds) + len(lands),
            description=b"ModOps conflict patch\0")
    keys = sorted((i["rk"] if k == "rec" else i["key"])[:2] for k, i in items) + sorted(b["rk"][:2] for b in (*worlds.values(), *lands))
    sources = {i["rk"]: {"plugin": i["source"], "changed": i["changed"]} for i in (*(i for k, i in items if k == "rec"), *lands)}
    sources.update({(w := sub2(i, "world", "built"))["rk"]: {"plugin": w["source"], "changed": w["changed"]} for k,
            i in items if k == "rec" and i.get("world")})
    return tes4 + content, mkd('name records masters keys sources', part_name(number), records, [sub2(visible, k, "name") for k in masters],
            sorted(keys), sources)
def partition(items, order, visible):
    pos = {cf(n): i for i, n in enumerate(order)}
    def sort_key(e): return (g0(pos, (k := (sub2(e, 1, "rk") if veq(e, 0, "rec") else sub2(e, 1, "key")))[0]), k[1], e[0], gs(e[1], "type"))
    parts = []
    current = []
    used = set()
    dropped = []
    for entry in sk(items, sort_key):
        needs = _origins(*entry)
        if (unknown := [k for k in needs if k not in visible]) or lgt(needs, MAX_MASTERS):
            dropped.append({"record": _label(entry), "reason": "UNKNOWN_MASTER " + unknown[0] if unknown else f"MORE_THAN_{MAX_MASTERS}_MASTERS"})
            continue
        if lgt(used | needs, MAX_MASTERS):
            parts.append(current)
            current = []
            used = set()
        current.append(entry)
        used |= needs
    if current: parts.append(current)
    return parts, dropped
def _walk_plugin(f, start, size, masters, name, owner_type):
    seen = []
    def on_rec(fh, pos, head, count, chain):
        fh.seek(pos)
        ap(seen, head[:4], _upf("<I", head, 12)[0], fh.read(24 + count), list(chain))
    _grup_walk(f, start, size, on_rec, lambda head, chain: chain + [(_upf("<I", head, 12)[0], head[8:12])], [], ValueError)
    return seen
def _expect_groups(kind, form_id, raw, chain, world_ids):
    if kind == b"WRLD":
        if chain != [(0, b"WRLD")]: raise ValueError("conflict patch: WRLD record outside the WRLD group")
        world_ids.append(form_id)
    elif kind == b"CELL":
        body = raw[24:]
        if next((p for t, p in iter_subrecords(body) if t == b"DATA"), b"\0")[0] & 1:
            b, s = _block_labels(form_id)
            want = [(0, b"CELL"), (2, _pk("<I", b)), (3, _pk("<I", s))]
        elif lge(xclc := next((p for t, p in iter_subrecords(body) if t == b"XCLC"), b""), 8) and world_ids:
            b, s = exterior_labels(_upf("<ii", xclc))
            want = [(0, b"WRLD"), (1, _pk("<I", world_ids[-1])), (4, b), (5, s)]
        else: raise ValueError("conflict patch: exterior cell without a grid or a world")
        if chain != want: raise ValueError('conflict patch: CELL {:08X} is in the wrong group'.format(form_id))
    elif kind == b"LAND":
        if [g for g, _label_ in chain] != [0, 1, 4, 5, 6, 9] or sub2(chain, 4, 1) != sub2(chain, 5,
                1): raise ValueError('conflict patch: LAND {:08X} is not below its cell'.format(form_id))
    elif chain != [(0, kind)]: raise ValueError(f"conflict patch: {kind.decode()} record in the wrong group")
def validate_plugin(path, expected, order, visible, owner_type=None, meta=None, *, roots=(), tables=None):
    tes4, present = lv.validate_light_header(path := Path(path), expected["records"], order, "conflict patch")
    if [m.casefold() for m in tes4["masters"]] != [m.casefold() for m in expected["masters"]]: raise ValueError("conflict patch masters differ from the plan")
    with path.open("rb") as f: records = _walk_plugin(f, tes4["start"], fsz(path), tes4["masters"], path.name, owner_type)
    index_of = {m.casefold(): i for i, m in enumerate(tes4["masters"])}
    def fid(k): return (index_of[k[0]] << 24) | k[1]
    keys = []
    world_ids = []
    sources = expected.get("sources") if meta is not None else None
    reader = Reader(meta, roots=roots, tables=tables) if sources else None
    try:
        for kind, form_id, raw, chain in records:
            if _upf("<I", raw, 8)[0] & COMPRESSED: raise ValueError("conflict patch record is compressed")
            keys.append((key := resolve(form_id, tes4["masters"], path.name))[:2])
            _expect_groups(kind, form_id, raw, chain, world_ids)
            if kind in LVL_TYPES: continue
            rtype = kind.decode()
            parts = [(t.decode("latin-1"), decode_sub(rtype, t.decode("latin-1"), p, tes4["masters"], path.name, owner_type)) for t, p in iter_subrecords(raw[24:])]
            if b"".join(pack_subrecord(t, encode_parts(p, fid)) for t,
                    p in parts) != raw[24:]: raise ValueError('conflict patch record {} {:08X} is not byte-identical on re-parse'.format(rtype, form_id))
            if sources:
                if (src := sources.get(key[:2] + (kind,))) is None: raise ValueError(f"conflict patch record {rtype} {form_id:08X} has no recorded source")
                srec = reader.record(src["plugin"], key[:2] + (kind,))
                skip = set(src["changed"])
                other = _decode_all({**srec, "subs": [(t, p) for t, p in srec["subs"] if t != b"OFST"]}, owner_type)
                if [(t, p) for t, p in parts if t not in skip] != [(t, p) for t, p in other if t not in skip]:
                    raise ValueError(f"conflict patch record {rtype} {form_id:08X} differs from its source {src['plugin']} outside the forwarded groups")
    finally:
        if reader: reader.close()
    if lne(keys, expected["records"]) or vne(tes4, "records",
            expected["records"]): raise ValueError('conflict patch record count {}/{} differs from the plan ({})'.format(len(keys), tes4['records'],
                    expected['records']))
    if sorted(keys) != expected["keys"]: raise ValueError("conflict patch record set differs from the plan")
    if any(vnin(k, 0, present) for k in keys): raise ValueError("conflict patch overrides a record of a plugin outside the load order")
    return {"records": len(keys), "masters": tes4["masters"]}
def _own_records(path):
    with open(path, "rb") as f:
        size = os.fstat(f.fileno()).st_size
        tes4 = read_tes4(f, size)
        cnt = vl(tes4, "masters")
        for pos, kind, flags, fid, end, _d in iter_records(f, size, tes4["start"]):
            if fid and (fid >> 24) == cnt: yield f, pos, kind, flags, fid & 0xffffff, end
def type_lookup(meta):
    cache = {}
    full = set()
    def owner_type(key):
        if (origin := key[0]) not in cache:
            item = meta.get(origin)
            cache[origin] = {obj: kind.decode() for orig, obj, kind in (gseq(item, "recs")) if orig == origin} if item is not None else {}
        if (hit := vget(cache, origin, key[1])) is None and origin not in full and (item := meta.get(origin)) is not None:
            full.add(origin)
            for _f, _p, kind, _fl, obj, _e in _own_records(item["path"]): cache[origin].setdefault(obj, kind.decode())
            hit = vget(cache, origin, key[1])
        return hit
    return owner_type
VMAD_FIXES_FILE = Path(__file__).resolve().parent.parent / 'config/vmad-fixes.json'
VMAD_FIXES_SCHEMA = "modops.vmad-fixes.v1"
def _int_field(value, what):
    try: n = int(value, 16) if is_text(value) else int(value)
    except _E_TV: raise ValueError('vmad-fixes: {} is not a number: {!r}'.format(what, value))
    if not 0 < n <= 0xffffff: raise ValueError('vmad-fixes: {} is out of range: {!r}'.format(what, value))
    return n
def _text_field(row, key, what):
    if ntext(val := row.get(key)) or not val or not val.isascii(): raise ValueError(f"vmad-fixes: {what}.{key} must be a non-empty ASCII string")
    return val
def load_vmad_fixes(path=None):
    if nisf(path := Path(path) if path else VMAD_FIXES_FILE): return []
    data = read_json(path)
    if ndict(data) or gne(data, "schema", VMAD_FIXES_SCHEMA) or nlist(data.get("fixes")): raise ValueError("vmad-fixes: wrong schema")
    out = []
    seen = set()
    for row in data["fixes"]:
        if ndict(row): raise ValueError("vmad-fixes: a fix is not an object")
        if (fid := _text_field(row, "id", "fix")) in seen: raise ValueError(f"vmad-fixes: duplicate id {fid}")
        seen.add(fid)
        what = f"fix {fid}"
        rtype = _text_field(row, "type", f"fix {fid}")
        if lne(rtype, 4) or rtype in FIX_REFUSED_TYPES: raise ValueError('vmad-fixes: {} record type {} is not supported'.format(what, rtype))
        if nlist(row.get("properties")) or nv(row, "properties"): raise ValueError(f"vmad-fixes: {what} has no properties")
        props = []
        names = set()
        for prop in row["properties"]:
            if ndict(prop) or gne(prop, "type",
                    "Object") or ndict(t := prop.get("target")): raise ValueError(f"vmad-fixes: {what} has a property that is not an Object with a target")
            if cfin(name := _text_field(prop, "name", what), names): raise ValueError('vmad-fixes: {} repeats property {}'.format(what, name))
            names.add(name.casefold())
            ap_d(props, 'name type target', name, "Object",
                    mkd('plugin object_id type edid', _text_field(t, "plugin", '{} {}.target'.format(what, name)),
                            _int_field(t.get("object_id"), '{} {}.target.object_id'.format(what, name)), _text_field(t, "type",
                                    '{} {}.target'.format(what, name)), _text_field(t, "edid", '{} {}.target'.format(what, name))))
        out.append(mkd('id plugin type object_id script properties', fid, _text_field(row, "plugin", what), rtype, _int_field(row.get("object_id"),
                f"{what}.object_id"), _text_field(row, "script", what), props))
    return out
def vmad_add_object_properties(parts, script, props, rtype="?"):
    raw = bytearray()
    marks = {}
    for part in parts:
        if isinstance(part, bytes): raw += part
        else: marks[len(raw)], raw = part.key, raw + b"\0\0\0\0"
    fmt, scripts = vmad_parse(bytes(raw), rtype)
    if lne(found := [s for s in scripts if cfeq(s["name"], script.casefold())], 1): raise Skip("VMAD_SCRIPT_ABSENT" if not found else "VMAD_SCRIPT_AMBIGUOUS")
    entry, added, present, new, new_marks = found[0], [], [], bytearray(), {}
    for name, key in props:
        if (have := vget(entry, "props", name.casefold())) is not None:
            if veq(have, 0, 1) and veq(have, 2, -1) and geq(marks, have[1], key): present.append(name)
            else: raise Skip(f"VMAD_PROPERTY_EXISTS_DIFFERENT {name}")
            continue
        new += _pk("<H", len(data := name.encode("latin-1"))) + data + bytes(_QT111) + (b"" if fmt == 1 else _pk("<Hh", 0, -1))
        new_marks[len(new)] = key
        new += b"\0\0\0\0" + (_pk("<hH", -1, 0) if fmt == 1 else b"")
        added.append(name)
    if not added: return parts, added, present
    if entry["count"] + len(added) > 0xffff: raise Skip("VMAD_TOO_MANY_PROPERTIES")
    ins = entry["end"]
    shift = len(new)
    out = bytes(raw[:entry["count_at"]] + _pk("<H", entry["count"] + len(added)) + raw[entry["count_at"] + 2:ins] + bytes(new) + raw[ins:])
    final = {**{(at if at < ins else at + shift): k for at, k in marks.items()}, **{ins + at: k for at, k in new_marks.items()}}
    rebuilt = []
    cursor = 0
    for at in sorted(final):
        if at > cursor: rebuilt.append(out[cursor:at])
        rebuilt.append(F(final[at]))
        cursor = at + 4
    return (rebuilt + [out[cursor:]] if cursor < len(out) else rebuilt), added, present
def _fix_label(fix): return '{} {}:{:06X}'.format(fix['type'], cfk(fix, 'plugin'), fix['object_id'])
def _fix_holders(rk, positions, meta, generated):
    holders = sk((k for k in positions if rk in sub2(meta, k, "recs")), positions.get)
    if not (real := [h for h in holders if h not in generated]): raise Skip("VMAD_FIX_NO_WINNER")
    winner = real[-1]
    gens = [g for g in holders if g in generated and vgt(positions, g, positions[winner]) and nsw(g, "modops - ")]
    return winner, (max(gens, key=positions.get) if gens else winner)
def target_edids(meta, plugin, ids):
    out = {}
    for f, pos, _k, flags, obj, end in _own_records(sub2(meta, plugin, "path")):
        if obj in ids:
            f.seek(pos + 24)
            body = decompress_record(f.read(end - pos - 24)) if flags & COMPRESSED else f.read(end - pos - 24)
            if (edid := nx((p.rstrip(b"\0").decode("latin-1") for _t, p in iter_subrecords(body, wanted={b"EDID"})))) is not None: out[obj] = edid
    return out
def apply_vmad_fixes(fixes, items, reader, meta, positions, generated, owner_type, edid_of=None):
    rows = []
    skipped = []
    for fix in fixes:
        label = _fix_label(fix)
        rows.append(row := mkd('id record status reason added present', fix["id"], label, FIX_INACTIVE, "", [], []))
        if (pk := cfk(fix, "plugin")) not in positions:
            row["reason"] = "PLUGIN_NOT_ACTIVE"
            continue
        try:
            if (rk := (pk, fix["object_id"], fix["type"].encode("latin-1"))) == PLAYER or rk not in sub2(meta, pk,
                    "recs"): raise Skip("VMAD_FIX_PLAYER_REFUSED" if rk == PLAYER else "VMAD_FIX_RECORD_ABSENT")
            targets = []
            for prop in fix["properties"]:
                tgt = prop["target"]
                tk = (cfk(prop["target"], "plugin"), sub2(prop, "target", "object_id"))
                if vnin(tk, 0, positions): raise Skip(f"VMAD_FIX_TARGET_PLUGIN_NOT_ACTIVE {tgt['plugin']}")
                if owner_type(tk) != tgt["type"]: raise Skip(f"VMAD_FIX_TARGET_NOT_FOUND {prop['name']}")
                if cfne((edid_of(tk) if edid_of else target_edids(meta, tk[0], {tk[1]}).get(tk[1])) or "",
                        cfk(tgt, "edid")): raise Skip(f"VMAD_FIX_TARGET_EDID_MISMATCH {prop['name']}")
                ap(targets, prop["name"], tk)
            if (item := nx((i for k, i in items if k == "rec" and veq(i, "rk", rk)))) is None:
                winner, base_pk = _fix_holders(rk, positions, meta, generated)
                if (rec := reader.record(base_pk, rk))["flags"] & DELETED: raise Skip("WINNER_DELETED")
                subs = _decode_all(rec, owner_type)
            else: winner, base_pk, rec, subs = item["winner"], item["source"], None, item["subs"]
            if lne(where := [i for i, (t, _p) in enumerate(subs) if t == "VMAD"], 1): raise Skip("VMAD_ABSENT" if not where else "VMAD_REPEATED")
            parts, row["added"], row["present"] = vmad_add_object_properties(sub2(subs, where[0], 1), fix["script"], targets, fix["type"])
            if nv(row, "added"):
                row["status"] = FIX_PRESENT
                continue
            subs = [(("VMAD", parts) if idx == where[0] else s) for idx, s in enumerate(subs)]
            if item is None: ap(items, "rec", item := _rec_item(rk, fix["type"], rec, subs, [], [], winner, False, base_pk, ["VMAD"]))
            else: item["subs"], item["unchanged"], item["changed"] = subs, False, sorted(set(item["changed"]) | {"VMAD"})
            vapp(item, "applied", mkd('group loser class tags', f"{fix['type']}.VMAD", base_pk, R.VMAD_FIX, []))
            row["status"] = FIX_APPLIED
        except (Skip, OSError, ValueError, _zerr, _serr, PluginError, KeyError) as exc:
            row["status"], row["reason"] = FIX_SKIPPED, exc.reason if isinstance(exc, Skip) else 'READ_ERROR {}: {}'.format(type(exc).__name__, exc)
            ap_d(skipped, 'record winner reason', label, sub2(meta, pk, "name"), f"VMAD_FIX {row['reason']}")
    return rows, skipped
def run(order, visible, generated, tagger, *, meta=None, vmad_fixes=None):
    analysis = analyse(order, visible, generated, tagger, meta=meta)
    meta, positions = gv(analysis, 'meta positions')
    owner_type = type_lookup(analysis["meta"])
    for item in meta.values(): item["masters_set"] = frozenset(m.casefold() for m in item["masters"])
    items, skipped, reasons, applied_rows, notes, no_change = [], [], _Cnt(), _Cnt(), [], []
    with Reader(meta, roots=_vfs_roots(tagger)) as reader:
        worlds = Worlds(meta, positions, reader, owner_type)
        for plan in analysis["plans"]:
            if sub2(plan, "rk", 2) in LVL_TYPES: continue
            rtype = sub2(plan, "rk", 2).decode()
            lbl = '{} {}:{:06X}'.format(sub2(plan, 'rk', 2).decode(), sub2(plan, 'rk', 0), sub2(plan, 'rk', 1))
            if rtype not in LAYOUT and nany((forwardable(rtype, f["sub"]) for f in plan["forwards"])):
                reasons[f"NO_WHITELISTED_GROUP:{rtype}"] += 1
                skipped.append(mkd('record winner reason class', lbl, sub2(meta, plan["winner"], "name"), f"NO_WHITELISTED_GROUP:{rtype}", R.KEPT))
                continue
            try: built = build_record(plan, reader, meta, owner_type, positions, worlds)
            except (Skip, OSError, ValueError, _zerr, _serr, PluginError, KeyError) as exc:
                rsn = exc.reason if isinstance(exc, Skip) else 'READ_ERROR {}: {}'.format(type(exc).__name__, exc)
                if isinstance(exc, Skip): reasons[rsn] += 1
                ap_d(skipped, 'record winner reason', lbl, sub2(meta, plan["winner"], "name"), rsn)
                continue
            notes.extend({"record": lbl, **n} for n in built["notes"])
            if built["unchanged"]:
                reasons["NO_CHANGE"] += 1
                no_change.append(lbl)
                continue
            ap(items, "rec", built)
            for row in built["applied"]: applied_rows[row["class"]] += 1
        taken, hide, world = worldfit.check(meta, [p for p in positions if p not in generated and nsw(p, "modops - ")], analysis["masters"])
        add_landscape(taken, items, reader, meta, owner_type, positions, generated, worlds, skipped)
        applied_rows[R.FORWARD_A] += len(taken)
        fix_rows, fix_skipped = apply_vmad_fixes(load_vmad_fixes() if vmad_fixes is None else vmad_fixes, items, reader, meta, positions, generated, owner_type)
        str_tables = dict(reader.tables)
    skipped.extend(fix_skipped)
    for row in fix_rows:
        if veq(row, "status", FIX_APPLIED) and vin(row, "record", no_change): reasons["NO_CHANGE"] -= 1
    applied_rows[R.VMAD_FIX] += sum(1 for r in fix_rows if veq(r, "status", FIX_APPLIED))
    t11 = lv.analyse(order, visible, exclude=(OUTPUT_NAME,))
    lvl, lvl_skipped, lvl_tagged = leveled_rows(analysis["plans"], t11, meta, positions)
    skipped.extend([{"record": s["record"], "winner": s["winner"], "reason": s["reason"]} for s in t11["skipped"]] + lvl_skipped)
    items.extend(("lvl", row) for row in lvl)
    parts, dropped = partition(items, order, visible)
    skipped.extend(dropped)
    hidden, shown = shown_again(meta, positions, analysis["masters"], generated)
    return (
        mkd('analysis items parts skipped skip_reasons no_change group_notes world hidden shown_again applied_rows vmad_fixes owner_type '
            'string_tables leveled t11', analysis, items, parts, skipped, dict(reasons), [r for r in no_change if nany((veq(x, "status",
                FIX_APPLIED) and veq(x, "record", r) for x in fix_rows))], notes, world, hidden + hide, shown, dict(applied_rows), fix_rows,
                    owner_type, str_tables, mkd('t11_records t11_entries records tag_driven_records entries', vl(t11, "plan"),
                        sum(r["added"] for r in t11["plan"]), len(lvl), lvl_tagged, sum(vl(r, "entries") for r in lvl)), t11)
    )
def summarize(result):
    a = result["analysis"]
    by_type = _Cnt(i["type"] for _k, i in result["items"])
    by_class = _Cnt(r["class"] for k, i in result["items"] if k == "rec" for r in i["applied"])
    reasons = _Cnt(s["reason"].split(" ")[0] if nsw(s["reason"], "UNKNOWN_LAYOUT") else s["reason"] for s in result["skipped"])
    open_rows = [{why for cls, why, _s in r["reasons"] if cls == R.NEEDS_PATCH} for r in a["records"]]
    return (
        mkd('unpatched world references_hidden_again conflict_records classes classes_sum invariant_ok written written_by_type '
            'forwarded_rows_applied leveled plugins skipped skip_reasons errors',
                {"one_sided": sum("A_GROUP_NOT_WHITELISTED" in w for w in open_rows),
                    "both_changed": sum(bool(w) and "A_GROUP_NOT_WHITELISTED" not in w for w in open_rows), "references_shown_again": g0(result,
                        "shown_again")}, result.get("world"), len(result.get("hidden", ())), a["conflict_records"], a["classes"], a["classes_sum"],
                        a["invariant_ok"], vl(result, "items"), dict(by_type), dict(by_class), result["leveled"], vl(result, "parts"), vl(result,
                        "skipped"), dict(reasons.most_common(40)), a["errors"][:20])
    )
def rules_digest():
    import modops_rules
    blob = _jdumps(
        mkd('version leveled whitelist facts tag_data layout order sorted families singles one_sided ctda vats lvl_forward_a vmad_fixes code',
            VERSION, lv.VERSION, R.WHITELIST_TAGS, B.TAG_FACTS, B._TAG_DATA, LAYOUT, ORDER, SORTED_ARRAYS, FAMILIES, SINGLE_SUBS, ATOMS,
            CTDA_FUNCTIONS, VATS_FORMID_PARAMS, LVL_FORWARD_A, load_vmad_fixes(), modops_rules.code_files(["modops_conflict_patch"]),
        ),
        sort_keys=True, default=lambda o: sorted(o) if isinstance(o, (set, frozenset)) else str(o),
    )
    return _sha256(blob.encode()).hexdigest()
def string_files(plugin_path):
    plugin = Path(plugin_path)
    stem = stemcf(Path(plugin_path)) + "_"
    try: return sorted(f for folder in plugin.parent.iterdir() if cfeq(folder.name,
            "strings") and folder.is_dir() for f in folder.iterdir() if cf_start(f.stem, stem) and cfin(f.suffix, _QT965))
    except OSError: return []
MASTERLIST_STALE_DAYS = 180
def masterlist_pin_info(pin, today=None):
    info = mkd('commit sha256 pinned age_days stale', pin.get("commit"), pin.get("sha256"), pin.get("pinned"), None, False)
    try: info["age_days"], info["stale"] = (days := ((today or datetime.date.today()) - datetime.date.fromisoformat(gs_s(pin,
            "pinned"))).days), days > MASTERLIST_STALE_DAYS
    except ValueError: pass
    return info
def fingerprint(order, visible, masterlist_sha=None, switch=True, cache=None, exclusions=None, tags=None, roots=()):
    rows = []
    _b0 = rows.append
    used = set()
    _b1 = used.add
    tag_rows = []
    excl = {cf(x) for x in exclusions or ()}
    excluded_active = [key for name in order if (key := cf(name)) in excl and key in visible]
    excl_set = set(excluded_active)
    ref_excl = set()
    vfs_roots = uniq((Path(r) for r in roots))
    all_dirs = uniq([*vfs_roots, *(Path(it["path"]).parent for it in visible.values())]) if vfs_roots else []
    str_idx = _build_str_idx(all_dirs) if vfs_roots else None
    for name in order:
        if (item := visible.get(key := cf(name))) is None or key.startswith("modops - ") or key in excl: continue
        p = Path(item["path"])
        _b1(str(p))
        _b0([name, stat_sha256(p, cache)])
        if excl_set:
            try:
                with p.open("rb") as f:
                    for m in read_tes4(f, fsz(p))["masters"]:
                        if (mk := m.casefold()) in excl_set: ref_excl.add(mk)
            except (OSError, ValueError, _serr): pass
        if tags is not None: tag_rows.append([key, sorted(tags(key))])
        if str_idx is not None:
            st = StringTables(p, vfs_roots, index=str_idx)
            found_loose = False
            for kind in _QT0:
                if (tf := st._find(kind)) is not None:
                    found_loose = True
                    _b1(str(tf))
                    _b0(['{}/{}/{}'.format(name, kind, tf.name), stat_sha256(tf, cache)])
            if not found_loose:
                bmap = str_idx[1]
                ord_map = {f: i for i, f in enumerate(st._folders())}
                stem = stemcf(p)
                bnames = (f"{stem}.bsa", f"{stem} - interface.bsa", "skyrim - interface.bsa")
                hits = [(ord_map[bp.parent], ni, bp) for ni, nm in enumerate(bnames)
                        for bp in bmap.get(nm, ()) if bp.parent in ord_map]
                for _, _, bp in sorted(hits)[:1]:
                    _b1(str(bp))
                    _b0([f"{name}/bsa/{bp.name}", stat_sha256(bp, cache)])
        else:
            for table in string_files(p):
                _b1(str(table))
                _b0([f"{name}/{table.name}", stat_sha256(table, cache)])
    excl_stats = [[k, st_m.st_size, st_m.st_mtime_ns] if (st_m := try_or(lambda p=sub2(visible, k, "path"): Path(p).stat(), None, OSError)) else [k, None, None]
                  for k in excluded_active if k in ref_excl]
    if cache is not None:
        for stale in [k for k in cache if k not in used]: del cache[stale]
    blob = {
        "rules": rules_digest(), "masterlist": masterlist_sha, "scale": bool(switch),
        "plugins": rows, "exclusions": sorted(excl),
        **({"excluded_active": excluded_active} if excl_stats else {}),
        "excluded_masters": excl_stats, "tags": tag_rows,
    }
    return _sha256(_jdumps(blob, ensure_ascii=False).encode()).hexdigest()
