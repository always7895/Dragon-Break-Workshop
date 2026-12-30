import modops_bashtags as B
import modops_conflict_rules as R
import modops_leveled as lv, modops_worldfit as worldfit
from modops_conflicts import (COMPRESSED, PluginError, decompress_record, iter_records, iter_subrecords,
                              pack_grup, pack_record, pack_subrecord, read_tes4, resolve_formid, stat_sha256)
from modops_decision_engine import compact_masters, read_record, tes4_bytes as _tes4_bytes
from modops_shared import use_shared
from modops_win32 import mft_change_time_ns
use_shared(globals(), 'conflict_patch_c')
from modops_conflict_rules import (
    FORWARD_A as _con_FORWARD_A, FORWARD_TAGGED as _con_FORWARD_TAGGED, KEPT as _con_KEPT, VMAD_FIX as _con_VMAD_FIX, whitelisted as _con_whitelisted,
)
from modops_leveled import MAX_ENTRIES as _lev_MAX_ENTRIES, add_entries as _lev_add_entries
MOD_NAME = "ModOps - Conflict Patch"
RECEIPT_NAME = ".modops-generate.json"
LVL_TYPES = _QT23
PLAYER = ("skyrim.esm", 7, b"NPC_")  # any Player override breaks its FaceGen tint
class Skip(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason
_RULES = read_json(REPO_ROOT / 'config/conflict-patch-rules.json')
LAYOUT = {rt: {sub: ({"raw": _QT100, "fid": _QT22, "arr": _QT21}.get(v, (v,)) if is_text(v)
          else ("raw", v[1]) if veq(v, 0, "raw") else (v[0], v[1], vt(v, 2)) if vin(v, 0, _QT20)
          else ("sized", tuple((s, tuple(o)) for s, o in v[1]))) for sub, v in subs.items()} for rt, subs in vit(_RULES, "layout")}
ORDER = {k: v.split() for k, v in vit(_RULES, "order")}
ATOMS = {k: {g.split()[0]: tuple(g.split()) for g in v.split("|")} for k, v in vit(_RULES, "one_sided")}
def layout(rtype, sub): return g2(LAYOUT, rtype, sub)
class F:
    __slots__ = ("key",)
    def __init__(self, key): self.key = key
    def __eq__(self, other): return isinstance(other, F) and self.key == other.key
    def __hash__(self): return hash(self.key)
    def __repr__(self): return 'F(%s)' % self.key
def resolve(form_id, masters, own):
    if form_id in _QT101 and (not masters or cfne(masters[0], "skyrim.esm")): return ("skyrim.esm", form_id)  # Player / PlayerRef engine constants
    try: return resolve_formid(form_id, masters, own)
    except PluginError: raise Skip(f"FORMID_MASTER_INDEX_{(form_id >> 24) & 0xff}")
CTDA_FUNCTIONS = {k: v for v, ks in vit(_RULES, "ctda") for k in ks}
def _sk(c, m): ban(c, m, Skip)
def _ctda_offsets(payload, rtype, tag):
    _sk(len(payload) not in _QT102, 'LAYOUT_SIZE {}.{}'.format(rtype, tag))
    kind = payload[0]
    _sk((codes := CTDA_FUNCTIONS.get(function := u16(payload, 8))) is None, f"CTDA_FUNCTION_UNKNOWN {function}")
    offsets = [4] if kind & 0x04 else []
    param1 = i32(payload, 12)
    for at, code in ((12, codes[0]), (16, codes[1])):
        if (code == "r" and not kind & 0x0a) or code == "f" or (code == "v" and param1 in VATS_FORMID_PARAMS): offsets.append(at)
    if vin(_upf("<I", payload, 20), 0, _QT103): offsets.append(24)
    return tuple(sorted(offsets))
def _bits3(b, w, l): return (w & ~(b & ~l)) | (l & ~b)
def _merge_cell_data(b_d, w_d, l_d, *, water_only=False, force_water=False):
    bv, wv, lb = (int.from_bytes((x or b"\0\0").ljust(2, b"\0")[:2], "little") for x in (b_d, w_d, l_d))
    tail = (w_d or b"")[2:]
    if water_only: return _pk("<H", (wv & ~2) | (lb & 2)) + tail if force_water and ((lb ^ wv) & 2 or (lb ^ bv) & 2) else None
    return _pk("<H", (_bits3(bv, wv, lb) & ~2) | ((lb if force_water else wv) & 2)) + tail
def _merge_ctda_clauses(base, winner, loser):
    def _or(it): return bool(it[1] and is_by(b0 := sub2(it, 1, 0)) and b0 and b0[0] & 1)
    def _no_or(it): return (it[0], [bytes([sub2(it, 1, 0)[0] & ~1]) + sub2(it, 1, 0)[1:], *it[1][1:]]) if _or(it) else it
    def _cls(seq):
        out = []
        cur = []
        ch = False
        for it in seq:
            if veq(it, 0, "CTDA"):
                if cur and not ch:
                    out.append(cur)
                    cur = []
                cur.append([it])
                ch = _or(it)
            elif vin(it, 0, ('CIS1', 'CIS2')) and cur: vapp(cur, -1, it)
        return out + ([cur] if cur else [])
    def ck(cl):
        return tuple((t, tuple(('F', p.key) if isinstance(p, F) else p for p in ps)) for g in (*cl[:-1], [_no_or(sub2(cl, -1, 0)), *cl[-1][1:]])
                     for t, ps in g)
    skip = smap(ck, (*(wc := _cls(winner)), *_cls(base)))
    if (ex := [[[_no_or(sub2(c, 0, 0)), *c[0][1:]]] for c in _cls(loser) if leq(c, 1) and ck(c) not in skip]) and wc: wc[-1][-1][0] = _no_or(wc[-1][-1][0])
    return [it for cl in (*wc, *ex) for g in cl for it in g]
def _vmad_scan(raw, rtype="?", tag="VMAD", strict_end=False):
    pos = 0
    end = len(raw)
    offsets = []
    def ls(): return Skip('LAYOUT_SIZE {}.{}'.format(rtype, tag))
    def take(n):
        nonlocal pos
        if n < 0 or pos + n > end: raise ls()
        pos += n
        return pos - n
    def num(fmt): return _upf(fmt, raw, take(struct.calcsize(fmt)))[0]
    def s(): return dec_l(raw[take(num("<H")):pos])
    def _read_scripts(sfmt):
        out = []
        for _ in range(num("<H")):
            name = s()
            take(1)
            props = {}
            count_at = pos
            for _ in range((count := num("<H"))):
                pname = s()
                kind = num("<B")
                take(1)
                at = alias = None
                if kind == 1: offsets.append((start := take(8)) + (0 if sfmt == 1 else 4))
                elif kind == 2: s()
                elif kind in _QT19: take(1 if kind == 5 else 4)
                elif kind in _QT18:
                    for _ in range(num("<I")):
                        if kind == 11: offsets.append(take(8) + (0 if sfmt == 1 else 4))
                        elif kind == 12: s()
                        else: take(1 if kind == 15 else 4)
                elif kind != 0: raise ls()
                if kind == 1:
                    at = offsets[-1]
                    alias = _upf("<h", raw, start + (4 if sfmt == 1 else 2))[0]
                props.setdefault(cf(pname), (kind, at, alias))
            ap_d(out, 'name count_at count end props', name, count_at, count, pos, props)
        return out
    ver = num("<h")
    if (fmt := num("<h")) not in _QT104: raise ls()
    scripts = _read_scripts(fmt)
    if pos < end and not strict_end and rtype == "QUST" and ver >= 5:
        take(1)
        frag_cnt = num("<H")
        s()
        for _ in range(frag_cnt):
            take(9)
            s()
            s()
        if pos < end:
            for _ in range(num("<H")):
                offsets.append(take(8) + (0 if fmt == 1 else 4))
                num("<H")
                if (afmt := num("<H")) not in _QT104: raise ls()
                _read_scripts(afmt)
    if pos != end: raise Skip("VMAD_NOT_SCRIPTS_ONLY") if strict_end else ls()
    return fmt, scripts, tuple(offsets)
def vmad_parse(raw, rtype="?", tag="VMAD"): return _vmad_scan(raw, rtype, tag, True)[:2]
def merge_qust_vmad(base_raw, win_raw, lose_raw, *, alst_match=True):
    _sk(not alst_match, "QUST_ALST_MISMATCH")
    def _sp(raw):
        fmt, sc, _ = _vmad_scan(raw, "QUST", "VMAD", False)
        _sk((sub2(sc, -1, 'end') if sc else 6) != len(raw), "QUST_VMAD_HAS_FRAGMENTS")
        return fmt, {cfk(it, "name"): raw[s:it["end"]] for s, it in zip((6, *(plki(sc, "end"))), sc)}
    (bf, bc), (wf, wc), (lf, lc) = map(_sp, (base_raw, win_raw, lose_raw))
    _sk(not (bf == wf == lf), "QUST_VMAD_FORMAT_MISMATCH")
    return _pk("<hhH", _upf("<h", win_raw)[0], wf, len(wc) + len(ex)) + b"".join((*wc.values(), *ex)) if (ex := [v for k, v in lc.items() if k not in bc
            and k not in wc]) else win_raw
def _alttex_offsets(payload, rtype, tag):
    pos = 4
    offsets = []
    _sk(llt(payload, 4), (msg := 'LAYOUT_SIZE {}.{}'.format(rtype, tag)))
    for _ in range(u32(payload)):
        _sk(llt(payload, pos + 4), msg)
        pos += 4 + u32(payload, pos)
        offsets.append(pos)
        pos += 8
    _sk(lne(payload, pos), msg)
    return tuple(offsets)
def decode_sub(rtype, tag, payload, masters, own, owner_type=None, strings=None):
    _sk(rtype not in LAYOUT, f"UNSUPPORTED_TYPE {rtype}")
    _sk((spec := layout(rtype, tag)) is None, 'UNKNOWN_LAYOUT {}.{}'.format(rtype, tag))
    msg = 'LAYOUT_SIZE {}.{}'.format(rtype, tag)
    if (kind := spec[0]) == "lstr": return [payload if strings is None else strings(rtype, tag, payload)]
    if kind == "arr":
        _sk(len(payload) % spec[1], msg)
        return [p for at in range(0, len(payload), spec[1]) for p in _split(payload[at:at + spec[1]], spec[2], masters, own, at)]
    if kind == "coed":
        _sk(lne(payload, 12), msg)
        owner, rest = _upf("<II", payload)
        if not owner:
            _sk(rest not in {0, 0xFFFFFFFF}, "COED_OWNER_NOT_NPC")
            return [payload]
        _sk(owner_type is None or owner_type(key := resolve(owner, masters, own)) != "NPC_", "COED_OWNER_NOT_NPC")
        return [F(key), payload[4:]] if rest == 0xFFFFFFFF else [F(key), F(None if not rest else resolve(rest, masters, own)), payload[8:]]
    if kind in _QT17:
        _sk(vok(spec, 1) and lne(payload, spec[1]), msg)
        return [payload] if kind == "raw" else _split(payload, spec[2], masters, own, 0)
    if kind == "sized": _sk((offs := dict(spec[1]).get(len(payload))) is None, msg)
    elif kind == "book":
        _sk(lne(payload, 16), msg)
        offs = (4,) if payload[0] & 4 else ()
    elif kind in _QT16: offs = {"vmad": lambda p, r, t: _vmad_scan(p, r, t)[2], "alttex": _alttex_offsets, "ctda": _ctda_offsets}[kind](payload, rtype, tag)
    elif kind == "wrnam":
        _sk(llt(payload, 8) or vne(_upf("<I", payload, 4), 0, (len(payload) - 8) // 8) or (len(payload) - 8) % 8, msg)
        offs = tuple(range(8, len(payload), 8))
    else: raise Skip(f"LAYOUT_KIND {kind}")
    return _split(payload, offs, masters, own, 0)
def _split(payload, offsets, masters, own, _base):
    parts = []
    cursor = 0
    for off in offsets:
        _sk(off > len(payload) - 4, "LAYOUT_SIZE")
        if off > cursor: parts.append(payload[cursor:off])
        parts.append(F(resolve(u32(payload, off), masters, own)))
        cursor = off + 4
    if lgt(payload, cursor): parts.append(payload[cursor:])
    return parts
def encode_parts(parts, fid):
    return b"".join(p if is_by(p) else _pk("<I", fid(p.key) if p.key else 0) for p in parts)
def encode_master(name):
    try: return name.encode("cp1252") + b"\0"
    except UnicodeEncodeError: return enc_u(name) + b"\0"  # e.g. a Chinese plugin name
def origins_of(subs): return {p.key[0] for _t, parts in subs for p in parts if isinstance(p, F) and p.key}
def scan_plugin(path, own):
    path = Path(path)
    own = cf(own)
    recs = {}
    refs = {}
    with path.open("rb") as f:
        tes4 = read_tes4(f, (size := fsz(path)))
        masters = tes4["masters"]
        for pos, kind, flags, fid, end, _d in iter_records(f, size, tes4["start"]):
            if kind not in SKIP_TYPES and fid and lge(masters, idx := (fid >> 24) & 0xff): recs[((cfk(masters, idx) if lgt(masters, idx) else own), fid & 0xffffff, kind)] = (pos, end, flags)
            elif kind == b"REFR" and lgt(masters, idx := fid >> 24): refs[cfk(masters, idx), fid & 0xffffff] = (pos, end, flags)
    return mkd('masters flags recs refs', masters, tes4["flags"], recs, refs)
def _vfs_roots(tagger):
    return list(reversed(ga((facts := ga(getattr(tagger, "__self__", tagger), "facts")), "data_roots") or ga(facts, "roots") or ()))
def _build_str_idx(folders):
    by_dir = {}
    bsas = {}
    for folder in folders:
        try:
            with os.scandir(folder) as it:
                for e in it:
                    if (low := ncf(e)) == "strings" and isd_ns(e):
                        rows = []
                        with os.scandir(e.path) as sit:
                            for sf in sit:
                                if (ext := cfk(_pext(sf.name), 1)) in _QT15 and isf_ns(sf):
                                    ap(rows, cfk(_pext(sf.name), 0), ext, p_ent(sf))
                        if rows: by_dir[folder] = sk(rows, ig(2))
                    elif low.endswith(".bsa") and isf_ns(e):
                        push(bsas, low, p_ent(e))
        except OSError: continue
    return by_dir, bsas
class Reader:
    def __init__(self, meta, cap=48, roots=(), tables=None):
        upd_k(self.__dict__, 'meta cap files tables roots fallback _str_idx', meta, cap, _OD(), dict(tables) if tables else {},
              uniq(map(Path, roots)), uniq((vp(m, "path").parent for m in meta.values())), None)
    def __enter__(self): return self
    def __exit__(self, *exc): self.close()
    def close(self):
        for h in self.files.values(): h.close()
        self.files.clear()
    def record(self, pk, rk):
        meta, (pos, end, flags) = self.meta[pk], sub2(self.meta[pk], "recs", rk)
        if (h := (_v1 := self.files).get(pk)) is None:
            h = _v1[pk] = open(meta["path"], "rb")
            while lgt(_v1, self.cap): _v1.popitem(last=False)[1].close()
        else: _v1.move_to_end(pk)
        hdr, body = read_record(h, pos, end, flags)
        return mkd('type flags header subs masters own strings', rk[2], flags, hdr, list(iter_subrecords(body)), meta["masters"], meta["name"],
                self.strings(pk))
    def strings(self, pk):
        if not g0(self.meta[pk], "flags") & 0x80: return
        if pk not in self.tables:
            if self._str_idx is None: self._str_idx = _build_str_idx(uniq(self.roots + self.fallback))
            self.tables[pk] = StringTables(sub2(self.meta, pk, "path"), self.roots, self.fallback, index=self._str_idx)
        return self.tables[pk].resolve
class StringTables:
    def __init__(self, plugin_path, roots=(), fallback=(), *, index=None):
        upd_k(self.__dict__, 'plugin roots fallback tables _idx', Path(plugin_path), lmap(Path, roots), lmap(Path, fallback), {}, index)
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
            if (ours := [f for f in string_files(folder / self.plugin.name) if extcf(f) == dot_k]): return next((f for f in ours if stemcf(f) == eng),
                    ours[0])
        return
    def table(self, kind):
        if kind not in self.tables:
            from modops_translate import parse_strings
            raw = None
            if (path := self._find(kind)) is not None:
                try: raw = path.read_bytes()
                except OSError: raise Skip("LOCALIZED_STRINGS_UNREADABLE")
            else:
                from modops_vfs_engine import bsa_inventory, bsa_member_data
                want_eng = 'strings/{}_english.{}'.format((stem := stemcf(self.plugin)), kind)
                want_any = 'strings/%s_' % stem
                if self._idx is not None:
                    bmap = self._idx[1]
                    order = {f: i for i, f in enumerate(self._folders())}
                    bsas = [p for _, _, p in sorted([
                        (order[p.parent], ni, p)
                        for ni, nm in enumerate((f"{stem}.bsa", f"{stem} - interface.bsa", "skyrim - interface.bsa"))
                        for p in gt(bmap, nm) if p.parent in order
                    ])]
                else:
                    bsas = [p for folder in self._folders() for p in (
                        folder / f"{self.plugin.stem}.bsa", folder / f"{self.plugin.stem} - Interface.bsa", folder / "Skyrim - Interface.bsa"
                    ) if isf(p)]
                for bsa in bsas:
                    try:
                        rows = bsa_inventory(bsa)
                        hit = (nx((r for r in rows if cfeq(r["name"], want_eng)))
                               or nx((r for r in rows if (n := cfk(r, "name")).startswith(want_any) and n.endswith("." + kind))))
                        if hit is not None:
                            with bsa.open("rb") as f:
                                raw = bsa_member_data(f, hit, fsz(bsa))
                                break
                    except _E_OVS: continue
            _sk(raw is None, "LOCALIZED_STRINGS_NOT_FOUND")
            try: self.tables[kind] = parse_strings(raw, kind)
            except _E_OVS: raise Skip("LOCALIZED_STRINGS_UNREADABLE")
        return self.tables[kind]
    def resolve(self, rtype, tag, payload):
        from modops_lstring import table_kind
        _sk(lne(payload, 4), 'LOCALIZED_STRING_NOT_AN_ID {}.{}'.format(rtype, tag))
        if not (sid := _upk("<I", payload)[0]): return b"\0"
        _sk((text := self.table(table_kind(rtype, tag)).get(sid)) is None, 'LOCALIZED_STRING_MISSING {}.{}'.format(rtype, tag))
        return text + b"\0"
def groups_of(rec):
    grp = {}
    masters, own, rtype = gv(rec, 'masters own type')
    eff_tags = {"EFID", "EFIT", "CTDA", "CIS1", "CIS2"}
    eff_seq = [] if "EFID" in gd(ATOMS, (rtype_str := dec_l(rec["type"]))) else None
    for tag, payload in rec["subs"]:
        if tag == b"XCLC": payload = payload[:9]
        tag_str = dec_l(tag)
        norm = None
        if rtype_str in LAYOUT and tag_str in LAYOUT[rtype_str]:
            try:
                norm = tuple(("F", p.key) if isinstance(p, F) else p for p in decode_sub(
                    rtype_str, tag_str, payload, masters, own, strings=rec.get("strings")))
            except Skip: norm = None
        if norm is None:
            if tag in RAW_TAGS or (tag == b"CNAM" and rtype in RAW_CNAM_TYPES) or not (n := len(payload) // 4): norm = payload
            else:
                out = []
                changed = False
                for w in _upf('<%sI' % n, payload):
                    idx = (w >> 24) & 0xff
                    if (obj := w & 0xffffff) >= 0x800 and lge(masters, idx):
                        ap(out, "F", cfk(masters, idx) if lgt(masters, idx) else cf(own), obj)
                        changed = True
                    else: out.append(w)
                norm = (tuple(out), payload[n * 4:]) if changed else payload
        if tag in _QT4021 or (tag == b"INAM" and veq(rec, "type", b"OTFT")):
            if is_tup(norm) and leq(norm, 2) and is_tup(norm[0]) and is_by(norm[1]): norm = (tuple(sk(norm[0], repr)),
                    norm[1])
            elif is_tup(norm): norm = tuple(sk(norm, repr))
            elif not len(payload) % 4: payload = b"".join(sorted(payload[i:i + 4] for i in range(0, len(payload), 4)))
        if eff_seq is not None and tag_str in eff_tags: ap(eff_seq, (tag_str, tag_str), (payload, norm))
        else: push(grp, tag, (payload, norm))
    for tag in (SET_TAGS | ({b"LNAM"} if veq(rec, "type", b"FLST") else set())) & set(grp):
        grp[tag].sort(key=lambda pair: repr(pair[1]))
    out = {dec_l(k): tuple(v) for k, v in grp.items()}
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
        self.probes[f"f:{cf(str(path).replace(chr(92), '/').strip('/'))}"] = (res := super().files(path))
        return res
    def list_dir(self, directory):
        self.probes[f"d:{cf(str(directory).replace(chr(92),
                '/').strip('/'))}"] = sorted(res) if is_list((res := super().list_dir(directory))) else res
        return res
    def checksums(self, path):
        self.probes[f"c:{cf(str(path).replace(chr(92), '/').strip('/'))}"] = (res := super().checksums(path))
        return res
def probes_match(probes, data_roots, game_root=None):
    if ndict(probes): return False
    if not probes: return True
    roots = lmap(Path, reversed(data_roots))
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
            if (None if (found := _one_file(arg)) is None else bool(found)) != want: return False
        elif kind == "c":
            found = _one_file(arg)
            try: got = B.file_crc32(found) if found else None
            except OSError: return False
            if got != want: return False
        else: return False
    return True
class Tagger:
    def __init__(self, order, visible, masterlist=None, facts=None):
        upd_k(self.__dict__, 'order visible masterlist facts cache ctx', order, visible, masterlist, facts, {}, None)
    def tags(self, key):
        if (key := cf(key)) not in self.cache:
            names = set()
            if (it := self.visible.get(key)) is not None:
                if self.masterlist is not None:
                    if self.ctx is None:
                        from modops_conflicts import is_master_plugin
                        vis = self.visible
                        self.ctx = B.ConditionContext(
                            active=self.order, files=facts.files if (facts := self.facts) else None, list_dir=facts.list_dir if facts else None,
                            checksums=facts.checksums if facts else None,
                            is_master=lambda n: is_master_plugin(n, it2["path"]) if (it2 := vis.get(cf(n))) else None,
                            versions=lambda p: try_or(lambda: B.description_version(it2["path"]), None, _E_OVZ) if (it2 := vis.get(cf(p))) else None,
                        )
                    names |= set(B.tags_for(self.masterlist, it["name"], self.ctx)["add"])
                try: names |= set(B.read_description_tags(it["path"]))
                except _E_OVZ: pass
            self.cache[key] = frozenset(names)
        return self.cache[key]
def scan_order(order, visible):
    todo = []
    seen = set()
    for name in order:
        if (item := visible.get(key := cf(name))) is not None and key not in seen:
            seen.add(key)
            ap(todo, key, item)
    return {
        key: mkd('name path masters recs refs flags',
            item["name"], vs(item, "path"), d["masters"], d["recs"], d["refs"], d["flags"],
        )
        for key, item, d in pmap(lambda kv: (kv[0], kv[1], scan_plugin(sub2(kv, 1, "path"), sub2(kv, 1, "name"))), todo, threshold=8)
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
    masters = {pk: frozenset(map(cf, sub2(meta, pk, "masters"))) for pk in keys}
    final = _Cnt()
    row_reason = _Cnt()
    plans = []
    errors = []
    records = []
    with Reader(meta, roots=_vfs_roots(tagger)) as reader:
        for rk in cand:
            ov = sk(by[rk], pos.get)
            label = '{} {}:{:06X}'.format((rtype := dec_u(rk[2])), (origin := rk[0]), rk[1])
            later_gen = [g for g in gl(gen_by, rk) if vgt(pos, g, pos[ov[-1]]) and nsw(g, "modops - ")]
            if (bad := origin not in meta or rk not in sub2(meta, origin,
                    "recs") or origin not in pos) or any(all(o in masters[p] for o in ov if o != p) for p in [ov[-1]] + later_gen):
                cls, rsn, wn = (_con_KEPT, "NO_BASE_IN_DEFINING_MASTER", None) if bad else (R.RESOLVED, "WINNER_OR_LATER_PLUGIN_MASTERS_ALL",
                        sub2(meta, ov[-1], "name"))
                final[cls] += 1
                ap_d(records, 'label type class forwards winner reasons', label, rtype, cls, 0, wn, [[cls, rsn, ""]])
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
                known = keep(ov[:-1], masters[winner])
                atoms = gd(ATOMS, rtype)
                for loser in (p for p in ov[:-1] if not sub2(sub2(meta, p, "recs"), rk, 2) & DELETED):
                    bases[loser] = lbase = base(loser)
                    bg = grp(lbase)
                    lg = grp(loser)
                    tag_set = tagger(loser)
                    for sub in sorted(set(lg) | set(bg)):
                        wv_ = wg.get(sub)
                        if same((lv_ := lg.get(sub)), (bv_ := bg.get(sub))): continue
                        if same(lv_, wv_): saw_equal = True
                        else:
                            cov = B.tags_covering(rtype, sub, tag_set)
                            pure = (
                                R.pure_addition(plks(lv_ or (), 1), plks(bv_ or (), 1), plks(wv_ or (), 1))
                                if (enc_u(sub) in SET_TAGS or (rtype == "FLST" and sub == "LNAM")) else False
                            )
                            per_sub[sub][loser] = mkd('tagged tag_whitelisted pure_add cov newer',
                                bool(cov), _con_whitelisted(rtype, sub, cov) if cov else False, pure, tuple(cov),
                                any(vgt(pos, m, pos[loser]) and same(grp(m).get(sub), wv_) and not same(wv_,
                                        grp(base(m)).get(sub)) for m in ov[:-1] if m in known or loser in masters[m]),
                            )
                row_classes = []
                forwards = []
                row_here = []
                for sub, rows in per_sub.items():
                    for loser, (cls, reason) in R.classify_group(rtype, sub, winner, R.untagged_kind(wg.get(sub), wbg.get(sub), equal=same), rows,
                            masters, pos, sub in atoms or _con_whitelisted(rtype, sub)).items():
                        row_reason['{}|{}'.format(cls, reason)] += 1
                        row_classes.append(cls)
                        row_here.append([cls, reason, sub])
                        if cls in (_con_FORWARD_TAGGED,
                                _con_FORWARD_A): forwards.append(mkd('sub loser class reason tags base', sub, loser, cls, reason, sub2(rows, loser, "cov"),
                                        bases[loser]))
                top, empty = (R.record_class(row_classes), "FROM_ROWS") if row_classes else (_con_KEPT, "WINNER_EQUAL_ONLY" if saw_equal else "NO_FIELD_DIFF_ITM_OF_BASE")
                final[top] += 1
                if not row_classes: row_here.append([_con_KEPT, empty, ""])
                ap_d(records, 'label type class forwards winner reasons', label, rtype, top, len(forwards), sub2(meta, winner, "name"), row_here)
                if forwards: ap_d(plans, 'rk winner holders later_gen forwards class', rk, winner, holders, later_gen, forwards, top)
            except (OSError, ValueError, _zerr, _serr, KeyError, PluginError) as exc: errors.append('{}: {}: {}'.format(rk, ename(exc), exc))
    return mkd('conflict_records classes classes_sum invariant_ok row_reasons plans records errors meta positions masters', len(cand), dict(final),
            total := sum(final.values()), total == len(cand) - len(errors) and not errors, dict(row_reason), plans, records, errors, meta, pos, masters)
PLAYER_OPPOSITE = _QT14  # the enable parent xEdit writes when it undeletes and disables a reference
def _ref_state(f, pos, end, flags, masters, own):
    subs = dict(iter_subrecords(read_record(f, pos, end, flags)[1]))
    return bool(flags & DISABLED), (parent := subs.get(b"XESP")) and (resolve(u32(parent), masters, own), parent[4] & 1), _upf("<3f", subs.get(b"DATA",
            bytes(12)))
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
    handles = _OD()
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
def forwardable(rtype, sub): return bool(family_of(rtype, sub)) or sub in SINGLE_SUBS or sub in gt(ATOMS, rtype)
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
    def _b(c, k): _sk(c, 'INVALID_EFFECT_GRAMMAR {}:{}'.format(rtype, k))
    obnds = [p for t, p in dsubs if t == "OBND"]
    _b((rtype not in {"SPEL", "ENCH"} and not obnds) or any(not (leq(p, 1) and is_by(p[0]) and leq(p[0], 12)) for p in obnds), "OBND")
    state, count = _QT105  # 0=expect EFID, 1=expect EFIT, 2=after EFIT, 3=after CTDA
    for t, _ in dsubs:
        if t == "EFID":
            _b(state == 1, t)
            state = 1
            count += 1
        elif t == "EFIT":
            _b(state != 1, t)
            state = 2
        elif t == "CTDA":
            _b(state not in _QT106, t)
            state = 3
        elif t in _QT7: _b(state != 3, t)
    _b(state == 1 or count < 1, "EMPTY")
def _ik(item): return (item[0], vt(item, 2) if is_list(item[2]) else item[2]) if lge(item, 3) else item[0]
def merge_items(winner_items, base_items, loser_items, *, add, remove, change, ordered):
    base_ids = smap(_ik, base_items)
    loser_ids = smap(_ik, loser_items)
    base_by = {_ik(i): i for i in base_items}
    result = [i for i in winner_items if not (remove and _ik(i) in base_ids - loser_ids)]
    if change:
        l_chg = {_ik(i): i for i in loser_items if _ik(i) in base_by and i != base_by[_ik(i)]}
        result = [l_chg[k] if (k := _ik(i)) in l_chg and i == base_by[k] else i for i in result]
    if add:
        have = smap(_ik, result)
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
def _decode_all(rec, owner_type, tags=None):
    rt = dec_u(rec["type"])
    return [(t.decode("latin-1"), decode_sub(rt, t.decode("latin-1"), p, rec["masters"], rec["own"], owner_type, rec.get("strings"))) for t, p in rec["subs"] if tags is None or t.decode("latin-1") in tags]
SORTED_ARRAYS = _QT6
def _semantic(rtype, dsubs):
    return [(t, sk(p, lambda f: f.key or _QT964) if (("*", t) in SORTED_ARRAYS or (rtype, t) in SORTED_ARRAYS) and all(isinstance(x,
            F) for x in p) else list(p)) for t, p in dsubs]
def _grup_walk(f, start, end, on_rec, on_grup=None, ctx=None, err_cls=PluginError):
    pos = start
    while pos < end:
        f.seek(pos)
        ban(lne((head := f.read(24)), 24), f'truncated header at offset {pos}', err_cls)
        count = u32(head, 4)
        if head[:4] == b"GRUP":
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
            gt = u32(head, 12)
            return None if world is None and gt == 0 and head[8:12] == b"WRLD" else (resolve(u32(head, 8), masters,
                own) if gt == 1 else (world if (gt in _QT108 and world is not None) else False))
        def on_rec(_f, _p, head, _c, world):
            if head[:4] == b"CELL" and world is not None: out[resolve(u32(head, 12), masters, own)] = world
        _grup_walk(f, tes4["start"], size, on_rec, on_grup)
    return out
class Worlds:
    def __init__(self, meta, positions, reader, owner_type):
        upd_k(self.__dict__, 'meta positions reader owner_type cells built', meta, positions, reader, owner_type, {}, {})
    def world(self, wkey):
        if wkey not in (_v2 := self.built):
            try:
                _sk(not (holders := [pk for pk in self.meta if (rk := (wkey[0], wkey[1], b"WRLD")) in sub2(self.meta, pk, "recs")
                                     and nsw(pk, "modops - ")]), "WORLD_NOT_FOUND")
                _sk((rec := self.reader.record(base := max(holders, key=lambda pk: self.positions.get(pk, -1)), rk))["flags"] & DELETED,
                    "WORLD_DELETED")
                _v2[wkey] = mkd('rk type header flags subs applied notes winner unchanged changed source', rk, "WRLD", rec["header"], rec["flags"],
                                _decode_all({**rec, "subs": [(t, p) for t, p in rec["subs"] if t != b"OFST"]}, self.owner_type),
                                [], [], base, False, ["OFST"], base)
            except Skip as exc: _v2[wkey] = exc
        if isinstance(_v2[wkey], Skip): raise Skip(_v2[wkey].reason)
        return _v2[wkey]
def _replace_subs(dsubs, rtype, tags, new):
    if (first := nx((i for i, (t, _) in enumerate(dsubs) if t in tags))) is not None:
        return (rest := [s for s in dsubs if vnin(s, 0, tags)])[:(before := sum(vnin(s, 0, tags) for s in dsubs[:first]))] + new + rest[before:]
    if not new: return dsubs
    _sk(not (order := ORDER.get(rtype)) or sub2(new, 0, 0) not in order or any(tag not in order for tag, _p in dsubs), "POSITION_UNKNOWN")
    idx = order.index(sub2(new, 0, 0))
    return dsubs[:(at := next((i for i, (tag, _p) in enumerate(dsubs) if order.index(tag) > idx), len(dsubs)))] + list(new) + dsubs[at:]
def _rec_item(rk, rtype, rec, subs, applied, notes, winner, unchanged, source, changed, world=None, grid=None):
    return mkd('rk type header flags subs applied notes winner unchanged source changed world grid', rk, rtype, rec["header"], rec["flags"], subs,
            applied, notes, winner, unchanged, source, changed, world, grid)
def build_record(plan, reader, meta, owner_type, positions, worlds=None):
    rk, winner = gv(plan, 'rk winner')
    rtype = dec_u(rk[2])
    base_pk = max(gens, key=positions.get) if (gens := [g for g in plan["later_gen"] if nsw(g, "modops - ")]) else winner
    def _rr(pk): return reader.record(pk, rk)
    def _sub(r, tg): return nx((p for t, p in r['subs'] if t == tg))
    _sk((wrec := _rr(base_pk))["flags"] & DELETED, "WINNER_DELETED")
    world = grid = None
    if rtype == "CELL":
        _sk(not (data := _sub(wrec, b"DATA") or b""), "CELL_WITHOUT_DATA")
        if not data[0] & 1:
            _sk(worlds is None, "EXTERIOR_CELL")
            _sk(wrec["flags"] & 0x400, "PERSISTENT_WORLD_CELL")
            if base_pk not in worlds.cells:
                worlds.cells[base_pk] = world_cells(sub2(worlds.meta, base_pk, "path"), sub2(worlds.meta, base_pk, "name"))
            _sk((wkey := vget(worlds.cells, base_pk, rk[:2])) is None, "EXTERIOR_CELL_WORLD_UNKNOWN")
            _sk(llt(xclc := _sub(wrec, b"XCLC") or b"", 8), "EXTERIOR_CELL_WITHOUT_GRID")
            grid = _upf("<ii", xclc)
            world = {"key": wkey, "built": worlds.world(wkey)}
    dsubs = _decode_all(wrec, owner_type)
    original = [(t, list(p)) for t, p in dsubs]
    by_family = {}
    by_single = {}
    notes = []
    applied = []
    changed = set()
    def _nt(g, r): return ap_d(notes, 'group reason', g, r)
    wgroups, ggroups = (groups_of(_rr(winner)), groups_of(wrec)) if gens else _QT109
    def gen_changed(subs): return bool(gens) and any(not same(wgroups.get(s), ggroups.get(s)) for s in subs)
    for fw in plan["forwards"]:
        _sk(vin(fw, "loser", sub2(meta, winner, "masters_set")), "WINNER_MASTERS_LOSER")
        if name := family_of(rtype, sub := fw["sub"]): push(by_family, name, fw)
        elif forwardable(rtype, sub): push(by_single, sub, fw)
        elif sub not in DERIVED_SUBS and nsw(sub, "~"): _nt('{}.{}'.format(rtype, sub), "UNSUPPORTED_GROUP")
    for sub, fws in by_single.items():
        lbl = '{}.{}'.format(rtype, sub)
        if gen_changed([sub]): _nt(lbl, "GENERATOR_CHANGED_GROUP")
        else:
            try:
                new = _decode_all(_rr((fw := max(fws, key=lambda x: positions[x["loser"]]))["loser"]), owner_type, tags := set(g2(ATOMS, rtype, sub, (sub,))))
                if sub == "ACBS":
                    w_a = _sub(wrec, b"ACBS")
                    _sk(not new or not w_a or llt(l_a := sub2(new[0], 1, 0), 20) or llt(w_a, 20) or l_a[18:20] != w_a[18:20], "TEMPLATE_FLAGS_DIFFER")
                    if (b_a := _sub(_rr(fw["base"]), b"ACBS")) and min(len(b_a), len(w_a), len(l_a)) >= 24:
                        bf, wf, lf = map(u32, (b_a, w_a, l_a))
                        new = [("ACBS", [_pk("<I", _bits3(bf & ~0x80, wf & ~0x80, lf & ~0x80) | ((lf if 
                                (take_l := (lf & 0x80, l_a[8:14]) != (bf & 0x80, b_a[8:14]) == (wf & 0x80, w_a[8:14])) else wf) & 0x80))
                                + w_a[4:8] + (l_a if take_l else w_a)[8:14] + w_a[14:]])]
                elif rtype == "CELL" and sub == "DATA":
                    cw = "C.Water" in (fwt := fw["tags"])
                    fw_w = cw or (veq(fw, "class", _con_FORWARD_A) and any(veq(w, "loser", fw["loser"]) for k in ("XCWT", "XCLW") for w in gseq(by_single, k)))
                    if (md := _merge_cell_data(_sub(_rr(fw["base"]), b"DATA") or b"\0\0", _sub(wrec, b"DATA") or b"\0\0",
                            sub2(new[0], 1, 0) if new else b"\0\0", water_only=cw and leq(set(fwt), 1), force_water=fw_w)) is None: continue
                    new = [("DATA", [md])]
                elif sub == "CTDA":
                    new = _merge_ctda_clauses(_decode_all(_rr(fw['base']), owner_type, tags), [s for s in dsubs if vin(s, 0, tags)], new)
                cand = _replace_subs(dsubs, rtype, tags, new)
                if rtype in _QT5 and tags & _QT4: _validate_effects(rtype, cand)
                dsubs = cand
                ap_d(applied, 'group loser class tags', lbl, fw["loser"], fw["class"], list(fw["tags"]))
                changed |= tags
            except Skip as exc: _nt(lbl, exc.reason)
    t_fl = nx(u16(p[0], 18) for t, p in dsubs if t == "ACBS" and p and is_by(p[0]) and lge(p[0], 24))
    has_tplt = any(t == "TPLT" and p and (bool(p[0].key and p[0].key[1]) if isinstance(p[0], F) else (u32(p[0]) if is_by(p[0]) and lge(p[0], 4) else 0))
                   for t, p in dsubs)
    for name, fws in by_family.items():
        fsubs, bit = gv((fam := FAMILIES[name]), 'subs bit')
        label = '{}.{}'.format(rtype, fam['primary'])
        if bit is not None and t_fl is not None and t_fl & (1 << bit) and has_tplt:
            _nt(label, "TEMPLATED_NPC_TRAIT")
        elif gen_changed(fsubs): _nt(label, "GENERATOR_CHANGED_GROUP")
        else:
            try:
                current = _items(name, [(t, p) for t, p in dsubs if t in fsubs])
                fset = set(fsubs)
                fam_ap = []
                for fw in sk(fws, lambda x: (vne(x, "class", _con_FORWARD_A), veq(x, "reason", "B_PURE_ADDITION"), positions[x["loser"]])):
                    litems = _items(name, _decode_all(_rr(fw["loser"]), owner_type, fset))
                    if veq(fw, 'reason', 'B_PURE_ADDITION'): add_, rem_, chg_, mrg_ = True, False, False, True
                    elif veq(fw, 'class', _con_FORWARD_TAGGED) and (sp := _MODE_TAGS.get(name)):
                        add_ = sp[0] in (ts_ := set(fw['tags']))
                        rem_ = sp[1] in ts_
                        chg_ = bool(sp[2] and sp[2] in ts_)
                        mrg_ = True
                    else: mrg_ = False
                    current = merge_items(current, _items(name, _decode_all(_rr(fw["base"]), owner_type, fset)), litems,
                                          add=add_, remove=rem_, change=chg_, ordered=name == "packages") if mrg_ else litems
                    ap_d(fam_ap, 'group loser class tags', label, fw["loser"], fw["class"], list(fw["tags"]))
                cnt_b = _pk("<I", len(current))
                dsubs = _replace_subs(dsubs, rtype, fsubs, (
                    ([] if not current else ([('KSIZ', [cnt_b])] if name == 'keywords' else []) + [(_QT963[name], [F(i[0]) for i in current])])
                    if name in _QT962 else
                    ([('COCT', [cnt_b])] if current else []) + [s for ident, pl_, coed in current
                                                                for s in [('CNTO', [F(ident), pl_])] + ([('COED', coed)] if coed else [])]
                    if name == 'inventory' else
                    [('SNAM', [F(i[0]), i[1]]) for i in current] if name == 'factions' else
                    ([('SPCT', [cnt_b])] if name == 'spells' and current else []) + [(tg, [F(i[0])]) for i in current]
                    if (tg := {'spells': 'SPLO', 'formlist': 'LNAM', 'packages': 'PKID'}.get(name)) else []
                ))
                applied.extend(fam_ap)
                changed.update(fsubs)
            except Skip as exc: _nt(label, exc.reason)
    return _rec_item(rk, rtype, wrec, dsubs, [] if (unchanged := _semantic(rtype, dsubs) == _semantic(rtype, original)) else applied, notes, winner, unchanged, base_pk, sorted(changed), world, grid)
def record_origins(built):
    origins = {sub2(built, "rk", 0)} | origins_of(built["subs"]) | (record_origins(built["land"]) if built.get("land") else set())
    return origins | record_origins(sub2(built, "world", "built")) if built.get("world") else origins
def record_data(built, fid):
    body = b"".join(pack_subrecord(tag, encode_parts(parts, fid)) for tag, parts in built["subs"])
    return (form_id := fid(built["rk"][:2])), pack_record(built["header"], body, form_id) + (
        _grup(form_id, 6, _grup(form_id, 9, record_data(built["land"], fid)[1])) if built.get("land") else b"")
def add_landscape(taken, items, reader, meta, owner_type, positions, generated, worlds, skipped):
    for key, (pk, pos, end, flags, cell) in taken.items():
        rk = (*cell, b"CELL")
        sub2(meta, pk, "recs")[(land := (*key, b"LAND"))] = pos, end, flags
        try:
            if (item := nx((i for k, i in items if k == "rec" and veq(i, "rk", rk)))) is None:
                winner = excl((holders := sk((p for p in positions if rk in sub2(meta, p, "recs") and nsw(p, "modops - ")), positions.get)), generated)[-1]
                item = build_record(mkd('rk winner later_gen forwards', rk, winner, holders[holders.index(winner) + 1:], []), reader, meta, owner_type,
                        positions, worlds)
                ap(items, "rec", item)
            upd_k(item, 'land unchanged',
                    _rec_item(land, 'LAND', (rec := reader.record(pk, land)), _decode_all(rec, owner_type), [], [], pk, False, pk, []), False)
            vapp(item, "applied", mkd('group loser class tags', "LAND", pk, _con_FORWARD_A, []))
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
def _lvl_check(rec):
    if rec["problems"]: raise Skip("LEVELED_" + sub2(rec, "problems", 0).replace(" ", "_").upper()[:40])
    return rec
def _lvl_apply_forward_a(row, record, fws, lists, positions, key, winner_entries):
    groups = {}
    changed = False
    ek = lv._entry_key
    for fw in fws:
        if (_l0 := fw['sub']).startswith('~') or vin(fw, 'sub', _QT2): continue
        if veq(fw, "reason", "B_PURE_ADDITION"):
            _sk(_l0 != "LVLO", "LEVELED_FORWARD_" + _l0)
            lrec = _lvl_check(lists(fw["loser"])[key])
            base = smap(ek, _lvl_check(lists(fw["base"])[key])["entries"])
            changed |= bool(_lev_add_entries(row["entries"], [e for e in lrec["entries"] if ek(e) not in base]))
        else:
            _sk(_l0 not in LVL_FORWARD_A, "LEVELED_FORWARD_" + _l0)
            if _l0 not in groups or vgt(positions, fw["loser"], positions[groups[_l0]]): groups[_l0] = fw["loser"]
    for sub, loser in groups.items():
        lrec = _lvl_check(lists(loser)[key])
        if (tag := enc_u(sub)) == b"LVLO":
            keep = smap(ek, winner_entries)
            have = smap(ek, (entries := list(lrec["entries"])))
            row["entries"] = entries + [e for e in row["entries"] if ek(e) not in keep and ek(e) not in have]
        else:
            new = nx((p for t, p in lrec["subs"] if t == tag))
            subs = by_vne(record["subs"], 0, tag)
            if new is not None: subs.insert(next((i for i, (t, _p) in enumerate(subs) if t in LVL_HEAD and LVL_HEAD.index(t) > LVL_HEAD.index(tag)), len(subs)) if tag in LVL_HEAD else len(subs), (tag, new))
            record["subs"] = subs
            if tag == b"LVLG": record["lvlg"] = lrec["lvlg"] if new is not None else None
        changed = True
    return changed
def leveled_rows(plans, t11, meta, positions, *, split_over_255=False):
    rows = by_k(t11["plan"], "key")
    skipped = []
    cache = {}
    tagged = 0
    Ctr = _Cnt
    k2 = ig(0, 1)
    k3 = lv._entry_key
    for plan in plans:
        if (rtype := sub2(plan, "rk", 2)) not in LVL_TYPES: continue
        key = plan["rk"][:2]
        fws_a = by_veq(plan["forwards"], "class", _con_FORWARD_A)
        if not (fws := [f for f in plan["forwards"] if veq(f, "class", _con_FORWARD_TAGGED) and {"Relev",
                "Delev"} & set(f["tags"])]) and not fws_a: continue
        winner = plan["winner"]
        def _ll(pk): return sub2(_lvl_lists(cache, meta, pk), 'lists', key)
        try:
            wrec = _ll(winner)
            record = {**(row := {**rows[key], "entries": list(sub2(rows, key, "entries"))} if key in rows
                   else mkd('key type winner overriders added added_by entries record',
                            key, dec_u(rtype), sub2(meta, winner, "name"), [], 0, {}, list(wrec["entries"]), wrec))["record"], "subs": list(sub2(row,
                                    "record", "subs"))}
            changed = forced = False
            if fws_a:
                changed |= _lvl_apply_forward_a(row, record, fws_a, lambda pk: _lvl_lists(cache, meta, pk)["lists"], positions, key, _lvl_check(wrec)["entries"])
                forced = True
            for fw in sk(plks(fws, "loser"), positions.get):
                mine = by_veq(fws, "loser", fw)
                tags = {t for f in mine for t in f["tags"]}
                lrec = _lvl_check(_ll(fw))
                brec = _lvl_check(_ll(sub2(mine, 0, "base")))
                _lvl_check(wrec)
                be_ = brec["entries"]
                re_ = row["entries"]
                base_by = {e[0]: (e[1], e[2]) for e in be_}
                base_lv = {k2(e): e[2] for e in be_}
                b_id = Ctr(plki(be_, 0))
                multi = {k for k, v in b_id.items() if v > 1}
                b_cnt = Ctr(map(k3, be_))
                l_cnt = Ctr(map(k3, (le_ := lrec["entries"])))
                b_lv_cnt = Ctr(map(k2, be_))
                l_lv_cnt = Ctr(map(k2, le_))
                if "Delev" in tags:
                    drop_ids = set(base_by) - plks(le_, 0)
                    drop_lvs = {k for k in base_lv if vin(k, 0, multi)} - set(map(k2, le_))
                    r_cnt = Ctr(map(k3, (kept := [e for e in re_ if vnin(e, 0, drop_ids) and k2(e) not in drop_lvs])))
                    r_lv_cnt = Ctr(map(k2, kept))
                    lv_trim = {lk: min(b_lv_cnt[lk] - l_lv_cnt[lk], max(0, r_lv_cnt[lk] - l_lv_cnt[lk])) for lk in b_lv_cnt
                            if 0 < l_lv_cnt[lk] < b_lv_cnt[lk]}
                    if (any((trim := {k: min(b_cnt[k] - l_cnt[k], max(0, r_cnt[k] - l_cnt[k]),
                            g0(lv_trim, k[:2])) for k in b_cnt if 0 <= l_cnt[k] < b_cnt[k] and g0(lv_trim, k[:2]) > 0}).values())):
                        kept2 = []
                        for e in kept:
                            t = k3(e)
                            lk = k2(e)
                            if g0(trim, t) > 0 and g0(lv_trim, lk) > 0:
                                trim[t] -= 1
                                lv_trim[lk] -= 1
                            else: kept2.append(e)
                        kept = kept2
                    changed |= lne(kept, len(re_))
                    re_ = row["entries"] = kept
                if "Relev" in tags:
                    changed |= bool(_lev_add_entries(re_, [e for e in le_ if k2(e) not in base_lv and (vnin(e, 0, base_by) or vin(e, 0, multi))], key=k2))
                    for e in le_:
                        if (ek := k2(e)) in base_lv and vne(e, 2, base_lv[ek]):
                            re_ = row["entries"] = [(e if k2(x) == ek else x) for x in re_]
                            changed = True
                        elif vin(e, 0, base_by) and ek not in base_lv and veq(b_id, e[0], 1):
                            re_ = row["entries"] = [(e if veq(x, 0, e[0]) else x) for x in re_]
                            changed = True
                    l_id = Ctr(plki(le_, 0))
                    r_id = Ctr(plki(re_, 0))
                    r_cnt = Ctr(map(k3, re_))
                    l_ex = {k3(e): e for e in le_}
                    for k, ln in l_cnt.items():
                        if vgt(l_id, fid := k[0], b_id[fid]) and not (b_id[fid] and nv(r_id, fid)):
                            if (add_n := min(ln - b_cnt[k], ln - r_cnt[k], l_id[fid] - max(b_id[fid], r_id[fid]))) > 0:
                                ex = l_ex[k]
                                re_.extend(list(ex) if is_list(ex) else ex for _ in range(add_n))
                                r_id[fid] += add_n
                                changed = True
                    for tag in _QT1:
                        if (new := nx((p for t, p in lrec["subs"] if t == tag))) is not None and new != nx((p for t,
                                p in brec["subs"] if t == tag)) and any(t == tag for t, _ in record["subs"]):
                            if tag == b"LVLG": record["lvlg"] = lrec["lvlg"]
                            record["subs"] = [(t, new if t == tag else p) for t, p in record["subs"]]
                            changed = True
            if not changed and not forced: continue
            row["entries"].sort(key=ig(1))
            _sk(not split_over_255 and lgt(row["entries"], _lev_MAX_ENTRIES), ('LEVELED_OVER_%s_ENTRIES' % _lev_MAX_ENTRIES))
            upd_k(row, 'record tag_driven', record, changed)
            rows[key] = row
            tagged += bool(changed)
        except (Skip, KeyError, PluginError) as exc: ap_d(skipped, 'record winner reason', '{} {}:{:06X}'.format(dec_u(rtype), key[0], key[1]),
                sub2(meta, winner, "name"), exc.reason if isinstance(exc, Skip) else f"LEVELED_READ {ename(exc)}")
    return lvals(rows), skipped, tagged
def part_name(number): return OUTPUT_NAME if number == 1 else '{} {}.esp'.format(MOD_NAME, number)
def _block_labels(form_id): return (form_id & 0xffffff) % 10, ((form_id & 0xffffff) // 10) % 10
def _grup(label, group_type, inner): return pack_grup(label if is_by(label) else _pk("<I", label), inner, group_type)
def exterior_labels(grid): return _pk("<hh", grid[1] // 32, grid[0] // 32), _pk("<hh", grid[1] // 8, grid[0] // 8)
def _origins(kind, item): return record_origins(item) if kind == "rec" else lv.row_origins(item)
def _label(entry): return '{} {}:{:06X}'.format(sub2(entry, 1, 'type'), (k := sub2(entry, 1, 'rk') if veq(entry, 0, 'rec') else sub2(entry, 1, 'key'))[0],
        k[1])
def _nested_blocks(pairs, label_fn, t1, t2, sort_blocks=False):
    blocks = {}
    for key, data in pairs:
        b, s = label_fn(key)
        push(sdd(blocks, b), s, data)
    return b"".join(_grup(b, t1, b"".join(_grup(s, t2, b"".join(sub2(blocks, b, s))) for s in (sorted(blocks[b]) if sort_blocks else blocks[b]))) for b
            in (sorted(blocks) if sort_blocks else blocks))
def _cell_group(records): return _grup(b"CELL", 0, _nested_blocks(sorted(records), _block_labels, 2, 3, True))
def build_plugin(items, order, visible, number=1, *, hedr_171=False):
    used = set()
    worlds = {}
    expanded = []
    synth_count = 0
    alloc_fid = iter(range(0x001 if hedr_171 else 0x800, 0x100000)).__next__
    for kind, item in items:
        if kind == "lvl" and lgt(item["entries"], _lev_MAX_ENTRIES):
            prow, ch = lv.split_over_255(item, alloc_fid)
            synth_count += len(ch)
            expanded.extend(("lvl", x) for x in (*ch, prow))
        else:
            synth_count += kind == "lvl" and bool(item.get("synthetic"))
            ap(expanded, kind, item)
    for kind, item in expanded:
        used |= _origins(kind, item)
        if kind == "rec" and item.get("world"): worlds[sub2(item, "world", "key")] = sub2(item, "world", "built")
    masters, fid = compact_masters(used, {cf(n): i for i, n in enumerate(order)})
    by_type = _dd(list)
    cells = _dd(list)
    for kind, item in expanded:
        if kind == "rec" and item.get("world"): vapp(cells, sub2(item, "world", "key"), (vt(item, "grid"), record_data(item, fid)[1]))
        else: vapp(by_type, item["type"], record_data(item, fid) if kind == "rec" else lv.row_record(item, fid, own_idx=len(masters)))
    content = b"".join(_cell_group(by_type[rt]) if rt == "CELL" else _grup(enc_u(rt), 0, b"".join(d for _f, d in sorted(by_type[rt])))
                       for rt in sorted(by_type)) + (_grup(b"WRLD", 0, b"".join(
        wdata + (_grup(_pk("<I", wfid), 1, body) if (body := _nested_blocks(
            sk(gl(cells, wk), lambda c: (sub2(c, 0, 1) // 32, sub2(c, 0, 0) // 32, sub2(c, 0, 1), sub2(c, 0, 0))), exterior_labels, 4, 5)) else b"")
        for wk in sorted(worlds) for wfid, wdata in (record_data(worlds[wk], fid),))) if worlds else b"")
    pname = part_name(number)
    tes4 = _tes4_bytes([encode_master(sub2(visible, k, "name")) for k in masters], records := len(expanded) + len(worlds) + len(
            (lands := [i["land"] for k, i in expanded if k == "rec" and i.get("land")])),
            description=b"ModOps conflict patch\0")
    return tes4 + content, mkd('name records synthetic_records masters keys sources', pname, records, synth_count, [sub2(visible, k, "name") for k in masters],
            sorted([*((cf(pname) if sub2(i, 'key', 0) is None else sub2(i, 'key', 0), sub2(i, 'key', 1)) if k == "lvl"
                      else i["rk"][:2] for k, i in expanded), *(b["rk"][:2] for b in (*worlds.values(), *lands))]),
            {i["rk"]: {"plugin": i["source"], "changed": i["changed"]} for i in (*(i for k, i in expanded if k == "rec"), *lands, *worlds.values())})
def partition(items, order, visible, *, max_masters=MAX_MASTERS, jaccard=False, max_new_records=1800):
    pos = {cf(n): i for i, n in enumerate(order)}
    valid = []
    dropped = []
    bins = []
    max_nn = min(max_new_records, 255)
    for e in sk(items, lambda e: (g0(pos, (k := sub2(e, 1, "rk" if veq(e, 0, "rec") else "key"))[0]), k[1], e[0], gs(e[1], "type"))):
        needs = _origins(*e)
        nn = (vl(e[1], "entries") + 254) // 255 if veq(e, 0, "lvl") and lgt(sub2(e, 1, 'entries'), 255) else 0
        if (unk := excl(needs, visible)) or lgt(needs, max_masters) or nn > max_nn:
            ap_d(dropped, 'record reason', _label(e), "UNKNOWN_MASTER " + unk[0] if unk
                 else ('MORE_THAN_%s_MASTERS' % max_masters) if lgt(needs, max_masters) else ('MORE_THAN_%s_NEW_RECORDS' % max_nn))
        else: ap(valid, e, needs, nn)
    for e, needs, nn in valid:
        if ((bi := (max((i for i, (_, bu, bn) in enumerate(bins) if lle(bu | needs, max_masters) and bn + nn <= max_new_records),
                key=lambda i: len(sub2(bins, i, 1) & needs) / max(1, len(sub2(bins, i, 1) | needs)), default=None) if jaccard else len(bins) - 1 if bins
                and lle(sub2(bins, -1, 1) | needs, max_masters) and sub2(bins, -1, 2) + nn <= max_new_records else None)) is None):
            bins.append([[e], set(needs), nn])
        else:
            vapp(b := bins[bi], 0, e)
            b[1] |= needs
            b[2] += nn
    return plk(bins, 0), dropped
def _walk_plugin(f, start, size, masters, name, owner_type):
    seen = []
    def on_rec(fh, pos, head, count, chain):
        fh.seek(pos)
        ap(seen, head[:4], u32(head, 12), fh.read(24 + count), list(chain))
    _grup_walk(f, start, size, on_rec, lambda head, chain: chain + [(u32(head, 12), head[8:12])], [], ValueError)
    return seen
def validate_plugin(path, expected, order, visible, owner_type=None, meta=None, *, roots=(), tables=None):
    tes4, present = lv.validate_light_header(path := Path(path), (_k0 := expected['records']), order, "conflict patch",
            allow_new_records=(allow_new := bool(g0(expected, "synthetic_records"))))
    ban(cfl(tes4["masters"]) != cfl(expected["masters"]), "conflict patch masters differ from the plan")
    with path.open("rb") as f: records = _walk_plugin(f, tes4["start"], fsz(path), tes4["masters"], path.name, owner_type)
    index_of = {cf(m): i for i, m in enumerate(tes4["masters"])}
    def fid(k): return index_of[k[0]] << 24 | k[1]
    keys = []
    world_ids = []
    reader = Reader(meta, roots=roots, tables=tables) if (sources := expected.get("sources") if meta is not None else None) else None
    try:
        for kind, form_id, raw, chain in records:
            ban(u32(raw, 8) & COMPRESSED, "conflict patch record is compressed")
            keys.append((key := resolve(form_id, tes4["masters"], path.name))[:2])
            if kind == b"WRLD":
                ban(chain != [(0, b"WRLD")], "conflict patch: WRLD record outside the WRLD group")
                world_ids.append(form_id)
            elif kind == b"CELL":
                body = raw[24:]
                if next((p for t, p in iter_subrecords(body) if t == b'DATA'), b'\x00')[0] & 1:
                    b, s = _block_labels(form_id)
                    want = [(0, b"CELL"), (2, _pk("<I", b)), (3, _pk("<I", s))]
                elif lge(xclc := next((p for t, p in iter_subrecords(body) if t == b"XCLC"), b""), 8) and world_ids:
                    b, s = exterior_labels(_upf("<ii", xclc))
                    want = [(0, b"WRLD"), (1, _pk("<I", world_ids[-1])), (4, b), (5, s)]
                else: raise ValueError("conflict patch: exterior cell without a grid or a world")
                ban(chain != want, 'conflict patch: CELL {:08X} is in the wrong group'.format(form_id))
            elif kind == b"LAND":
                ban([g for g, _label_ in chain] != [0, 1, 4, 5, 6, 9] or sub2(chain, 4, 1) != sub2(chain, 5, 1),
                    'conflict patch: LAND {:08X} is not below its cell'.format(form_id))
            else: ban(chain != [(0, kind)], 'conflict patch: %s record in the wrong group' % dec_u(kind))
            if kind in LVL_TYPES: continue
            rtype = dec_u(kind)
            parts = [(dec_l(t), decode_sub(rtype, dec_l(t), p, tes4['masters'], path.name, owner_type)) for t, p in iter_subrecords(raw[24:])]
            ban(b''.join((pack_subrecord(t, encode_parts(p, fid)) for t, p in parts)) != raw[24:],
                    'conflict patch record {} {:08X} is not byte-identical on re-parse'.format(rtype, form_id))
            if sources:
                ban((src := sources.get(key[:2] + (kind,))) is None, 'conflict patch record {} {:08X} has no recorded source'.format(rtype, form_id))
                srec = reader.record(src["plugin"], key[:2] + (kind,))
                skip = set(src["changed"])
                other = _decode_all({**srec, "subs": [(t, p) for t, p in srec["subs"] if t != b"OFST"]}, owner_type)
                ban([(t, p) for t, p in parts if t not in skip] != [(t, p) for t, p in other if t not in skip],
                        'conflict patch record {} {:08X} differs from its source {} outside the forwarded groups'.format(rtype, form_id, src['plugin']))
    finally:
        if reader: reader.close()
    if lne(keys, _k0) or vne(tes4, "records",
            _k0): raise ValueError('conflict patch record count {}/{} differs from the plan ({})'.format(len(keys), tes4['records'],
                    _k0))
    ban(sorted(keys) != expected["keys"], "conflict patch record set differs from the plan")
    own_cf = cf(path.name)
    ban(any(vnin(k, 0, present) and not (allow_new and veq(k, 0, own_cf)) for k in keys),
        "conflict patch overrides a record of a plugin outside the load order")
    return {"records": len(keys), "masters": tes4["masters"]}
def _own_records(path):
    with open(path, "rb") as f:
        tes4 = read_tes4(f, (size := os.fstat(f.fileno()).st_size))
        cnt = vl(tes4, "masters")
        for pos, kind, flags, fid, end, _d in iter_records(f, size, tes4["start"]):
            if fid and (fid >> 24) == cnt: yield f, pos, kind, flags, fid & 0xffffff, end
def type_lookup(meta):
    cache = {}
    full = set()
    def owner_type(key):
        if (origin := key[0]) not in cache:
            item = meta.get(origin)
            cache[origin] = {obj: dec_u(kind) for orig, obj, kind in (gseq(item, "recs")) if orig == origin} if item is not None else {}
        if (hit := vget(cache, origin, key[1])) is None and origin not in full and (item := meta.get(origin)) is not None:
            full.add(origin)
            for _f, _p, kind, _fl, obj, _e in _own_records(item["path"]): cache[origin].setdefault(obj, dec_u(kind))
            hit = vget(cache, origin, key[1])
        return hit
    return owner_type
VMAD_FIXES_FILE = REPO_ROOT / 'config/vmad-fixes.json'
VMAD_FIXES_SCHEMA = "modops.vmad-fixes.v1"
def _int_field(value, what):
    try: n = i16(value) if is_text(value) else int(value)
    except _E_TV: raise ValueError('vmad-fixes: {} is not a number: {!r}'.format(what, value))
    ban(not 0 < n <= 0xffffff, 'vmad-fixes: {} is out of range: {!r}'.format(what, value))
    return n
def load_vmad_fixes(path=None):
    if nisf(path := Path(path) if path else VMAD_FIXES_FILE): return []
    ban(ndict((data := read_json(path))) or gne(data, "schema", VMAD_FIXES_SCHEMA) or nlist(data.get("fixes")), "vmad-fixes: wrong schema")
    out = []
    seen = set()
    def _tf(row, key, what):
        ban(ntext(val := row.get(key)) or not val or not val.isascii(), 'vmad-fixes: {}.{} must be a non-empty ASCII string'.format(what, key))
        return val
    for row in data["fixes"]:
        ban(ndict(row), "vmad-fixes: a fix is not an object")
        ban((fid := _tf(row, "id", "fix")) in seen, f"vmad-fixes: duplicate id {fid}")
        seen.add(fid)
        rtype = _tf(row, "type", (what := f"fix {fid}"))
        ban(lne(rtype, 4) or rtype in FIX_REFUSED_TYPES, 'vmad-fixes: {} record type {} is not supported'.format(what, rtype))
        ban(nlist(row.get("properties")) or nv(row, "properties"), ('vmad-fixes: %s has no properties' % what))
        props = []
        names = set()
        for prop in row["properties"]:
            ban(ndict(prop) or gne(prop, "type", "Object") or ndict(t := prop.get("target")),
                ('vmad-fixes: %s has a property that is not an Object with a target' % what))
            ban(cfin((name := _tf(prop, 'name', what)), names), 'vmad-fixes: {} repeats property {}'.format(what, name))
            names.add(cf(name))
            ap_d(props, 'name type target', name, "Object",
                 mkd('plugin object_id type edid', _tf(t, "plugin", 
                    (tw := '{} {}.target'.format(what, name))), _int_field(t.get("object_id"), f"{tw}.object_id"),
                     _tf(t, "type", tw), _tf(t, "edid", tw)))
        ap_d(out, 'id plugin type object_id script properties', fid, _tf(row, "plugin", what), rtype,
             _int_field(row.get("object_id"), f"{what}.object_id"), _tf(row, "script", what), props)
    return out
def vmad_add_object_properties(parts, script, props, rtype="?"):
    raw = bytearray()
    marks = {}
    for part in parts:
        if is_by(part): raw += part
        else: marks[len(raw)], raw = part.key, raw + b"\0\0\0\0"
    fmt, scripts = vmad_parse(bytes(raw), rtype)
    _sk(lne(found := [s for s in scripts if cfeq(s["name"], cf(script))], 1), "VMAD_SCRIPT_ABSENT" if not found else "VMAD_SCRIPT_AMBIGUOUS")
    entry = found[0]
    added = []
    present = []
    new = bytearray()
    new_marks = {}
    for name, key in props:
        if (have := vget(entry, "props", cf(name))) is not None:
            _sk(not (veq(have, 0, 1) and veq(have, 2, -1) and geq(marks, have[1], key)), f"VMAD_PROPERTY_EXISTS_DIFFERENT {name}")
            present.append(name)
            continue
        new += _pk("<H", len(data := name.encode("latin-1"))) + data + bytes(_QT111) + (b"" if fmt == 1 else _pk("<Hh", 0, -1))
        new_marks[len(new)] = key
        new += b"\0\0\0\0" + (_pk("<hH", -1, 0) if fmt == 1 else b"")
        added.append(name)
    if not added: return parts, added, present
    _sk(entry["count"] + len(added) > 0xffff, "VMAD_TOO_MANY_PROPERTIES")
    shift = len(new)
    out = bytes(raw[:entry["count_at"]] + _pk("<H", entry["count"] + len(added)) + raw[entry["count_at"] + 2:(ins := entry['end'])] + bytes(new) + raw[ins:])
    rebuilt = []
    cursor = 0
    for at in sorted((final := {**{(at if at < ins else at + shift): k for at, k in marks.items()}, **{ins + at: k for at, k in new_marks.items()}})):
        if at > cursor: rebuilt.append(out[cursor:at])
        rebuilt.append(F(final[at]))
        cursor = at + 4
    return (rebuilt + [out[cursor:]] if lgt(out, cursor) else rebuilt), added, present
def target_edids(meta, plugin, ids):
    out = {}
    for f, pos, _k, flags, obj, end in _own_records(sub2(meta, plugin, "path")):
        if obj in ids:
            f.seek(pos + 24)
            if (edid := nx((dec_l(p.rstrip(b"\0")) for _t, p in iter_subrecords(decompress_record(f.read(end - pos - 24)) if flags & COMPRESSED
                    else f.read(end - pos - 24), wanted={b"EDID"})))) is not None: out[obj] = edid
    return out
def apply_vmad_fixes(fixes, items, reader, meta, positions, generated, owner_type, edid_of=None):
    rows = []
    skipped = []
    for fix in fixes:
        rows.append(row := mkd('id record status reason added present', fix["id"], (label := f"{fix['type']} {cfk(fix,
                'plugin')}:{fix['object_id']:06X}"), FIX_INACTIVE, "", [], []))
        if (pk := cfk(fix, "plugin")) not in positions:
            row["reason"] = "PLUGIN_NOT_ACTIVE"
            continue
        try:
            _sk((rk := (pk, fix["object_id"], fix["type"].encode("latin-1"))) == PLAYER or rk not in sub2(meta, pk, "recs"),
                "VMAD_FIX_PLAYER_REFUSED" if rk == PLAYER else "VMAD_FIX_RECORD_ABSENT")
            targets = []
            for prop in fix["properties"]:
                _sk(vnin((tk := (cfk((tgt := prop["target"]), "plugin"), tgt["object_id"])), 0, positions),
                        f"VMAD_FIX_TARGET_PLUGIN_NOT_ACTIVE {tgt['plugin']}")
                _sk(owner_type(tk) != tgt["type"], f"VMAD_FIX_TARGET_NOT_FOUND {prop['name']}")
                _sk(cfne((edid_of(tk) if edid_of else target_edids(meta, tk[0], {tk[1]}).get(tk[1])) or "", cfk(tgt, "edid")),
                    f"VMAD_FIX_TARGET_EDID_MISMATCH {prop['name']}")
                ap(targets, prop["name"], tk)
            if (item := nx((i for k, i in items if k == "rec" and veq(i, "rk", rk)))) is None:
                _sk(not (real := excl((holders := sk((k for k in positions if rk in sub2(meta, k, "recs")), positions.get)), generated)),
                        "VMAD_FIX_NO_WINNER")
                winner = real[-1]
                base_pk = max(gens, key=positions.get) if (gens := [g for g in holders if g in generated and vgt(positions, g, positions[winner])
                          and nsw(g, "modops - ")]) else winner
                _sk((rec := reader.record(base_pk, rk))["flags"] & DELETED, "WINNER_DELETED")
                subs = _decode_all(rec, owner_type)
            else:
                winner = item["winner"]
                base_pk = item["source"]
                rec = None
                subs = item["subs"]
            _sk(lne(where := [i for i, (t, _p) in enumerate(subs) if t == "VMAD"], 1), "VMAD_ABSENT" if not where else "VMAD_REPEATED")
            parts, row["added"], row["present"] = vmad_add_object_properties(sub2(subs, where[0], 1), fix["script"], targets, fix["type"])
            if nv(row, "added"):
                row["status"] = FIX_PRESENT
                continue
            subs = [(("VMAD", parts) if idx == where[0] else s) for idx, s in enumerate(subs)]
            if item is None: ap(items, "rec", item := _rec_item(rk, fix["type"], rec, subs, [], [], winner, False, base_pk, ["VMAD"]))
            else: item["subs"], item["unchanged"], item["changed"] = subs, False, sorted(set(item["changed"]) | {"VMAD"})
            vapp(item, "applied", mkd('group loser class tags', f"{fix['type']}.VMAD", base_pk, _con_VMAD_FIX, []))
            row["status"] = FIX_APPLIED
        except _EL1 as exc:
            upd_k(row, 'status reason', FIX_SKIPPED, exc.reason if isinstance(exc, Skip) else 'READ_ERROR {}: {}'.format(ename(exc), exc))
            ap_d(skipped, 'record winner reason', label, sub2(meta, pk, "name"), f"VMAD_FIX {row['reason']}")
    return rows, skipped
def run(order, visible, generated, tagger, *, meta=None, vmad_fixes=None, split_over_255=False, jaccard=False):
    meta, positions = gv((analysis := analyse(order, visible, generated, tagger, meta=meta)), 'meta positions')
    owner_type = type_lookup(analysis["meta"])
    for item in meta.values(): item["masters_set"] = frozenset(map(cf, item["masters"]))
    items = []
    skipped = []
    reasons = _Cnt()
    applied_rows = _Cnt()
    notes = []
    no_change = []
    with Reader(meta, roots=_vfs_roots(tagger)) as reader:
        worlds = Worlds(meta, positions, reader, owner_type)
        for plan in analysis["plans"]:
            if vin((rk := plan['rk']), 2, LVL_TYPES): continue
            lbl = '{} {}:{:06X}'.format((rtype := dec_u(rk[2])), rk[0], rk[1])
            if rtype not in LAYOUT and nany((forwardable(rtype, f["sub"]) for f in plan["forwards"])):
                reasons[rsn := f"NO_WHITELISTED_GROUP:{rtype}"] += 1
                ap_d(skipped, 'record winner reason class', lbl, sub2(meta, plan["winner"], "name"), rsn, _con_KEPT)
                continue
            try: built = build_record(plan, reader, meta, owner_type, positions, worlds)
            except _EL1 as exc:
                rsn = exc.reason if isinstance(exc, Skip) else 'READ_ERROR {}: {}'.format(ename(exc), exc)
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
        applied_rows[_con_FORWARD_A] += len(taken)
        fix_rows, fix_skipped = apply_vmad_fixes(load_vmad_fixes() if vmad_fixes is None else vmad_fixes, items, reader, meta, positions, generated,
                owner_type)
        str_tables = dict(reader.tables)
    skipped.extend(fix_skipped)
    for row in fix_rows:
        if veq(row, "status", FIX_APPLIED) and vin(row, "record", no_change): reasons["NO_CHANGE"] -= 1
    applied_rows[_con_VMAD_FIX] += sum(veq(r, "status", FIX_APPLIED) for r in fix_rows)
    lvl, lvl_skipped, lvl_tagged = leveled_rows(analysis["plans"], (t11 := lv.analyse(order, visible, exclude=(OUTPUT_NAME,),
            split_over_255=split_over_255)), meta, positions, split_over_255=split_over_255)
    skipped.extend([{"record": s["record"], "winner": s["winner"], "reason": s["reason"]} for s in t11["skipped"]] + lvl_skipped)
    items.extend(("lvl", row) for row in lvl)
    parts, dropped = partition(items, order, visible, max_masters=250 if jaccard else MAX_MASTERS, jaccard=jaccard)
    skipped.extend(dropped)
    hidden, shown = shown_again(meta, positions, analysis["masters"], generated)
    return (
        mkd('analysis items parts skipped skip_reasons no_change group_notes world hidden shown_again applied_rows vmad_fixes owner_type '
            'string_tables leveled t11', analysis, items, parts, skipped, dict(reasons), [r for r in no_change if nany((veq(x, "status",
                FIX_APPLIED) and veq(x, "record", r) for x in fix_rows))], notes, world, hidden + hide, shown, dict(applied_rows), fix_rows,
                    owner_type, str_tables, mkd('t11_records t11_entries records tag_driven_records entries', vl(t11, "plan"),
                        sum_p(t11["plan"], "added"), len(lvl), lvl_tagged, sum(vl(r, "entries") for r in lvl)), t11)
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
                        "shown_again")}, result.get("world"), len(gt(result, "hidden")), a["conflict_records"], a["classes"], a["classes_sum"],
                        a["invariant_ok"], vl(result, "items"), dict(by_type), dict(by_class), result["leveled"], vl(result, "parts"), vl(result,
                        "skipped"), dict(reasons.most_common(40)), a["errors"][:20])
    )
def rules_digest():
    import modops_rules
    return sha256_bytes(enc_u(_jdumps(
        mkd('version leveled whitelist facts tag_data layout order sorted families singles one_sided ctda vats lvl_forward_a vmad_fixes code',
            VERSION, lv.VERSION, R.WHITELIST_TAGS, B.TAG_FACTS, B._TAG_DATA, LAYOUT, ORDER, SORTED_ARRAYS, FAMILIES, SINGLE_SUBS, ATOMS,
            CTDA_FUNCTIONS, VATS_FORMID_PARAMS, LVL_FORWARD_A, load_vmad_fixes(), modops_rules.code_files(["modops_conflict_patch"]),
        ),
        sort_keys=True, default=lambda o: sorted(o) if isinstance(o, _T_SF) else str(o),
    )))
def string_files(plugin_path):
    stem = stcf(plugin_path) + "_"
    try: return sorted(f for folder in Path(plugin_path).parent.iterdir() if cfeq(folder.name,
            "strings") and isd(folder) for f in folder.iterdir() if cf_start(f.stem, stem) and cfin(f.suffix, _QT965))
    except OSError: return []
MASTERLIST_STALE_DAYS = 180
def masterlist_pin_info(pin, today=None):
    info = mkd('commit sha256 pinned age_days stale', pin.get("commit"), pin.get("sha256"), pin.get("pinned"), None, False)
    try: info["age_days"], info["stale"] = (days := ((today or _date_cls.today()) - _date_cls.fromisoformat(gs_s(pin,
            "pinned"))).days), days > MASTERLIST_STALE_DAYS
    except ValueError: pass
    return info
def fingerprint(order, visible, masterlist_sha=None, switch=True, cache=None, exclusions=None, tags=None, roots=()):
    rows = []
    used = set()
    tag_rows = []
    def _add(p, nm):
        used.add(key := str(p))
        if cache is not None:
            chg = mft_change_time_ns(p)
            if is_list(old := cache.get(key)) and lgt(old, 3) and vne(old, 3, chg): cache.pop(key, None)
            sha = stat_sha256(p, cache)
            if is_list(row := cache.get(key)): row[3:4] = [chg]
        else: sha = stat_sha256(p, None)
        ap(rows, [nm, sha])
    excl = smap(cf, exclusions or ())
    excluded_active = [key for name in order if (key := cf(name)) in excl and key in visible]
    excl_set = set(excluded_active)
    ref_excl = set()
    str_idx = _build_str_idx((uniq([*vfs_roots, *(vp(it,
            "path").parent for it in visible.values())]) if vfs_roots else [])) if (vfs_roots := uniq(map(Path, roots))) else None
    for name in order:
        if (item := visible.get(key := cf(name))) is None or key.startswith("modops - ") or key in excl: continue
        _add((p := vp(item, "path")), name)
        if excl_set:
            try:
                with p.open("rb") as f:
                    for m in read_tes4(f, fsz(p))["masters"]:
                        if (mk := cf(m)) in excl_set: ref_excl.add(mk)
            except _E_OVS: pass
        if tags is not None: tag_rows.append([key, sorted(tags(key))])
        if str_idx is not None:
            st = StringTables(p, vfs_roots, index=str_idx)
            found_loose = False
            for kind in _QT0:
                if (tf := st._find(kind)) is not None:
                    found_loose = True
                    _add(tf, '{}/{}/{}'.format(name, kind, tf.name))
            if not found_loose:
                bmap = str_idx[1]
                ord_map = {f: i for i, f in enumerate(st._folders())}
                bnames = (f"{(stem := stemcf(p))}.bsa", f"{stem} - interface.bsa", "skyrim - interface.bsa")
                for _, _, bp in sorted([(ord_map[bp.parent], ni, bp) for ni, nm in enumerate(bnames)
                        for bp in gt(bmap, nm) if bp.parent in ord_map])[:1]: _add(bp, '{}/bsa/{}'.format(name, bp.name))
        else:
            for table in string_files(p): _add(table, '{}/{}'.format(name, table.name))
    excl_stats = [[k, st_m.st_size, st_m.st_mtime_ns] if (st_m := try_or(lambda p=sub2(visible, k, "path"): Path(p).stat(), None, OSError)) else [k, None, None]
                  for k in excluded_active if k in ref_excl]
    if cache is not None:
        for stale in [k for k in cache if k not in used]: del cache[stale]
    return _h256(enc_u(jdump({
        "rules": rules_digest(), "masterlist": masterlist_sha, "scale": bool(switch),
        "plugins": rows, "exclusions": sorted(excl),
        **({"excluded_active": excluded_active} if excl_stats else {}),
        "excluded_masters": excl_stats, "tags": tag_rows,
    }))).hexdigest()
_EL1 = (KeyError, OSError, PluginError, Skip, ValueError, _serr, _zerr)
