import modops_bashtags as B
import modops_conflict_rules as R
import modops_leveled as lv, modops_worldfit as worldfit
from modops_conflicts import COMPRESSED, PluginError, decompress_record, iter_records, iter_subrecords, pack_grup, pack_record, pack_subrecord, read_tes4, resolve_formid, stat_sha256
from modops_decision_engine import compact_masters, read_record, tes4_bytes as _tes4_bytes
from modops_shared import use_shared
from modops_win32 import mft_change_time_ns
use_shared(globals(), 'conflict_patch_c')
from modops_conflict_rules import FORWARD_A as _con_FORWARD_A, FORWARD_TAGGED as _con_FORWARD_TAGGED, KEPT as _con_KEPT, VMAD_FIX as _con_VMAD_FIX, whitelisted as _con_whitelisted
from modops_leveled import MAX_ENTRIES as _lev_MAX_ENTRIES, add_entries as _lev_add_entries
MOD_NAME = "ModOps - Conflict Patch"
RECEIPT_NAME = ".modops-generate.json"
LVL_TYPES = _QT23
PLAYER = ('skyrim.esm', 7, b'NPC_')

class Skip(Exception):

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason
_RULES = read_json(REPO_ROOT / 'config/conflict-patch-rules.json')
LAYOUT = {rt: {sub: {'raw': _QT100, 'fid': _QT22, 'arr': _QT21}.get(v, (v,)) if is_text(v) else ('raw', v[1]) if _X149(v, 'raw') else (v[0], v[1], vt(v,
    2)) if _X569(v, _QT20) else ('sized', tuple(((s, tuple(o)) for s, o in v[1]))) for sub, v in subs.items()} for rt, subs in vit(_RULES, 'layout')}
ORDER = {k: v.split() for k, v in vit(_RULES, 'order')}
ATOMS = {k: {g.split()[0]: tuple(g.split()) for g in _X690(v)} for k, v in vit(_RULES, 'one_sided')}

def layout(rtype, sub):
    return g2(LAYOUT, rtype, sub)

class F:
    __slots__ = ('key',)

    def __init__(self, key):
        self.key = key

    def __eq__(self, other):
        return isinstance(other, F) and self.key == other.key

    def __hash__(self):
        return hash(self.key)

    def __repr__(self):
        return f'F({self.key!r})'

def resolve(form_id, masters, own):
    if form_id in _QT101 and (not masters or cfne(masters[0], 'skyrim.esm')):
        return ('skyrim.esm', form_id)
    try:
        return resolve_formid(form_id, masters, own)
    except PluginError:
        raise Skip(f'FORMID_MASTER_INDEX_{form_id >> 24 & 255}')
CTDA_FUNCTIONS = {k: v for v, ks in vit(_RULES, 'ctda') for k in ks}

def _isf(p):
    return isinstance(p, F)

def _sk(c, m):
    ban(c, m, Skip)

def _ls(rtype, tag):
    return 'LAYOUT_SIZE {}.{}'.format(rtype, tag)

def _sub(subs, tag, d=None):
    return nx((p for t, p in subs if t == tag), d)

def _rlbl(rt, rk):
    return '{} {}:{:06X}'.format(rt if is_text(rt) else dec_u(rt), rk[0], rk[1])

def _exc_rsn(exc):
    return exc.reason if isinstance(exc, Skip) else 'READ_ERROR {}: {}'.format(ename(exc), exc)

def _open_lru(handles, pk, path, cap=48):
    if (h := handles.get(pk)) is None:
        h = handles[pk] = open(path, 'rb')
        while lgt(handles, cap):
            try_or(handles.popitem(last=False)[1].close, None, OSError)
    else:
        handles.move_to_end(pk)
    return h

def _ctda_offsets(payload, rtype, tag):
    _sk(len(payload) not in _QT102, _ls(rtype, tag))
    _sk((codes := CTDA_FUNCTIONS.get((function := u16(payload, 8)))) is None, f'CTDA_FUNCTION_UNKNOWN {function}')
    return (*((4,) if (kind := payload[0]) & 4 else ()), *(at for at, c in zip((12, 16), codes) if c == 'f' or (c == 'r' and not kind & 10)
        or (c == 'v' and i32(payload, 12) in VATS_FORMID_PARAMS)), *((24,) if u32(payload, 20) in _QT103 else ()))

def _bits3(b, w, l):
    return w & ~(b & ~l) | l & ~b

def _merge_cell_data(b_d, w_d, l_d, *, water_only=False, force_water=False):
    bv, wv, lb = (u16((x or b'') + b'\x00\x00') for x in (b_d, w_d, l_d))
    return None if water_only and not (force_water and ((lb ^ wv) & 2 or (lb ^ bv) & 2)) else _pk('<H', (wv if water_only else _bits3(bv, wv, lb)) & ~2
        | (lb if force_water else wv) & 2) + (w_d or b'')[2:]

def _merge_ctda_clauses(base, winner, loser):

    def _or(it):
        return it[1] and is_by((b0 := _X372(it))) and b0 and b0[0] & 1

    def _no_or(it):
        return (it[0], [bytes([(b0 := _X372(it))[0] & ~1]) + b0[1:], *it[1][1:]]) if _or(it) else it

    def _cls(seq):
        out = []
        ch = False
        for it in seq:
            if _X149(it, 'CTDA'):
                if not ch:
                    out.append([])
                vapp(out, -1, [it])
                ch = _or(it)
            elif out and _X569(it, _QT7):
                sub2(out, -1, -1).append(it)
        return out

    def ck(cl):
        lg = cl[-1]
        return tuple(((t, tuple((('F', p.key) if _isf(p) else p for p in ps))) for g in (*cl[:-1], [_no_or(lg[0]), *lg[1:]]) for t, ps in g))
    skip = smap(ck, (*(wc := _cls(winner)), *_cls(base)))
    if (ex := [[_no_or((g := c[0])[0]), *g[1:]] for c in _cls(loser) if _X19(c) and ck(c) not in skip]) and wc:
        sub2(wc, -1, -1)[0] = _no_or(sub2(wc, -1, -1)[0])
    return [it for g in (*(g for cl in wc for g in cl), *ex) for it in g]

def _vmad_scan(raw, rtype='?', tag='VMAD', strict_end=False):
    pos = 0
    end = len(raw)
    offsets = []
    msg = _ls(rtype, tag)

    def take(n):
        nonlocal pos
        _sk(n < 0 or pos + n > end, msg)
        pos += n
        return pos - n

    def num(fmt):
        return _upf(fmt, raw, take(struct.calcsize(fmt)))[0]

    def s():
        return dec_l(raw[take(num('<H')):pos])

    def _read_scripts(sfmt):
        out = []
        for _ in range(num('<H')):
            name = s()
            take(1)
            props = {}
            count_at = pos
            for _ in range((count := num('<H'))):
                pname = s()
                _sk((kind := num('<B')) not in (0, 1, 2, *_QT19, *_QT18), msg)
                take(1)
                for _ in range(num('<I') if kind in _QT18 else kind != 0):
                    if (k := kind % 10) == 1:
                        offsets.append((start := take(8)) + (0 if sfmt == 1 else 4))
                    elif k == 2:
                        s()
                    else:
                        take(1 if k == 5 else 4)
                props.setdefault(cf(pname), (kind, offsets[-1], _upf('<h', raw, start + (4 if sfmt == 1 else 2))[0]) if kind == 1 else (kind, None, None))
            ap_d(out, 'name count_at count end props', name, count_at, count, pos, props)
        return out
    ver = num('<h')
    _sk((fmt := num('<h')) not in _QT104, msg)
    scripts = _read_scripts(fmt)
    if pos < end and not strict_end and rtype == 'QUST' and ver >= 5:
        take(1)
        frag_cnt = num('<H')
        s()
        for _ in range(frag_cnt):
            take(9)
            s()
            s()
        if pos < end:
            for _ in range(num('<H')):
                offsets.append(take(8) + (0 if fmt == 1 else 4))
                num('<H')
                _sk((afmt := num('<H')) not in _QT104, msg)
                _read_scripts(afmt)
    _sk(pos != end, 'VMAD_NOT_SCRIPTS_ONLY' if strict_end else msg)
    return (fmt, scripts, tuple(offsets))

def vmad_parse(raw, rtype='?', tag='VMAD'):
    return _vmad_scan(raw, rtype, tag, True)[:2]

def merge_qust_vmad(base_raw, win_raw, lose_raw, *, alst_match=True):
    _sk(not alst_match, 'QUST_ALST_MISMATCH')

    def _sp(raw):
        fmt, sc, _ = _vmad_scan(raw, 'QUST')
        _sk((sub2(sc, -1, 'end') if sc else 6) != len(raw), 'QUST_VMAD_HAS_FRAGMENTS')
        return (fmt, {cfk(it, 'name'): raw[s:it['end']] for s, it in zip((6, *plki(sc, 'end')), sc)})
    (bf, bc), (wf, wc), (lf, lc) = map(_sp, (base_raw, win_raw, lose_raw))
    _sk(not bf == wf == lf, 'QUST_VMAD_FORMAT_MISMATCH')
    return _pk('<hhH', _upf('<h', win_raw)[0], wf, len(wc) + len(ex)) + b''.join((*wc.values(), *ex)) if (ex := [v for k, v in lc.items()
        if k not in {*bc, *wc}]) else win_raw

def _alttex_offsets(payload, rtype, tag):
    pos = 4
    offsets = []
    _sk(_X231(payload), (msg := _ls(rtype, tag)))
    for _ in range(u32(payload)):
        _sk(llt(payload, pos + 4), msg)
        pos += 4 + u32(payload, pos)
        offsets.append(pos)
        pos += 8
    _sk(lne(payload, pos), msg)
    return tuple(offsets)

def decode_sub(rtype, tag, payload, masters, own, owner_type=None, strings=None):
    _sk(rtype not in LAYOUT, f'UNSUPPORTED_TYPE {rtype}')
    _sk((spec := layout(rtype, tag)) is None, 'UNKNOWN_LAYOUT {}.{}'.format(rtype, tag))
    msg = _ls(rtype, tag)
    if (kind := spec[0]) == 'lstr':
        return [payload if strings is None else strings(rtype, tag, payload)]
    if kind == 'arr':
        _sk(len(payload) % (sz := spec[1]), msg)
        return [p for at in range(0, len(payload), sz) for p in _split(payload[at:at + sz], spec[2], masters, own)]
    if kind == 'coed':
        _sk(lne(payload, 12), msg)
        owner, rest = _upf('<II', payload)
        if not owner:
            _sk(rest not in {0, 4294967295}, 'COED_OWNER_NOT_NPC')
            return [payload]
        _sk(owner_type is None or owner_type((key := resolve(owner, masters, own))) != 'NPC_', 'COED_OWNER_NOT_NPC')
        return [F(key), payload[4:]] if rest == 4294967295 else [F(key), F(resolve(rest, masters, own) if rest else None), payload[8:]]
    if kind in _QT17:
        _sk(_X501(spec) and lne(payload, spec[1]), msg)
        return [payload] if kind == 'raw' else _split(payload, spec[2], masters, own)
    return _split(payload, (_sk((offs := _X653(spec).get(len(payload))) is None, msg) or offs) if kind == 'sized'
        else (_sk(lne(payload, 16), msg) or ((4,) if payload[0] & 4 else ())) if kind == 'book'
        else _vmad_scan(payload, rtype, tag)[2] if kind == 'vmad'
        else (_alttex_offsets if kind == 'alttex' else _ctda_offsets)(payload, rtype, tag) if kind in _QT16
        else (_sk(_X601(payload) or lne(payload, 8 + 8 * u32(payload, 4)), msg) or tuple(range(8, len(payload), 8))) if kind == 'wrnam'
        else _sk(1, f'LAYOUT_KIND {kind}'), masters, own)

def _split(payload, offsets, masters, own, _base=0):
    parts = []
    cursor = 0
    for off in offsets:
        _sk(off > len(payload) - 4, 'LAYOUT_SIZE')
        if off > cursor:
            parts.append(payload[cursor:off])
        parts.append(F(resolve(u32(payload, off), masters, own)))
        cursor = off + 4
    if lgt(payload, cursor):
        parts.append(payload[cursor:])
    return parts

def encode_parts(parts, fid):
    return b''.join((p if is_by(p) else _pk('<I', fid(p.key) if p.key else 0) for p in parts))

def encode_master(name):
    try:
        return _X503(name) + b'\x00'
    except UnicodeEncodeError:
        return enc_u(name) + b'\x00'

def origins_of(subs):
    return {p.key[0] for _t, parts in subs for p in parts if _isf(p) and p.key}

_SCAN_MEMO = StatMemo(8192, copy_on_return=True)
_SCAN_LOADED = set()
_SCAN_DIRTY = [False]
register_cache(lambda: (_SCAN_LOADED.clear(), _SCAN_DIRTY.__setitem__(0, False)))

def scan_plugin(path, own):
    own_cf = cf(own)
    def _build(p):
        _SCAN_DIRTY[0] = True
        recs = {}
        refs = {}
        with _X74(Path(p)) as f:
            ms = (tes4 := read_tes4(f, (sz := fsz(p))))['masters']
            for pos, kind, flags, fid, end, _d in iter_records(f, sz, tes4['start']):
                if fid and lge(ms, (idx := fid >> 24)):
                    if kind not in SKIP_TYPES: recs[cfk(ms, idx) if lgt(ms, idx) else own_cf, fid & 16777215, kind] = (pos, end, flags)
                    elif kind == b'REFR' and lgt(ms, idx): refs[cfk(ms, idx), fid & 16777215] = (pos, end, flags)
        return mkd('masters flags recs refs', ms, tes4['flags'], recs, refs)
    return _SCAN_MEMO.get_or_compute(Path(path), _build, extra_key=(1, own_cf))

def _vfs_roots(tagger):
    return list(reversed(ga((facts := ga(getattr(tagger, '__self__', tagger), 'facts')), 'data_roots') or ga(facts, 'roots') or ()))

def _build_str_idx(folders):
    by_dir = {}
    bsas = {}
    for folder in folders:
        try:
            with os.scandir(folder) as it:
                for e in it:
                    if (low := ncf(e)) == 'strings' and isd_ns(e):
                        with os.scandir(e.path) as sit:
                            if (rows := [(_X84(sp), ext, p_ent(sf)) for sf in sit if (ext := _X466(sp := _pext(sf.name))) in _QT15 and isf_ns(sf)]):
                                by_dir[folder] = sk(rows, ig(2))
                    elif _X698(low) and isf_ns(e):
                        push(bsas, low, p_ent(e))
        except OSError:
            continue
    return (by_dir, bsas)

class Reader:

    def __init__(self, meta, cap=48, roots=(), tables=None):
        upd_k(self.__dict__, 'meta cap files tables roots fallback _str_idx', meta, cap, _OD(), {**tables} if tables else {}, uniq(map(Path, roots)), uniq((_X319(m).parent for m in meta.values())), None)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        for h in self.files.values():
            h.close()
        self.files.clear()

    def record(self, pk, rk):
        pos, end, flags = sub2((meta := self.meta[pk]), 'recs', rk)
        hdr, body = read_record(_open_lru(self.files, pk, meta['path'], self.cap), pos, end, flags)
        return mkd('type flags header subs masters own strings', rk[2], flags, hdr, list(iter_subrecords(body)), meta['masters'], meta['name'],
            self.strings(pk))

    def strings(self, pk):
        if not _X422(self.meta[pk]) & 128:
            return
        if pk not in (ts := self.tables):
            if self._str_idx is None:
                self._str_idx = _build_str_idx(uniq(self.roots + self.fallback))
            ts[pk] = StringTables(sub2(self.meta, pk, 'path'), self.roots, self.fallback, index=self._str_idx)
        return ts[pk].resolve

class StringTables:

    def __init__(self, plugin_path, roots=(), fallback=(), *, index=None):
        upd_k(self.__dict__, 'plugin roots fallback tables _idx', Path(plugin_path), lmap(Path, roots), lmap(Path, fallback), {}, index)

    def _folders(self):
        p = self.plugin.parent
        return uniq([*r, p] if (r := self.roots) else [p, *self.fallback])

    def _find(self, kind):
        eng = (stem := stemcf(self.plugin)) + '_english'
        dot_k = '.' + kind
        for folder in self._folders():
            if (ours := [p for st, ex, p in gt(self._idx[0], folder) if ex == dot_k and st.startswith(stem + '_')] if self._idx is not None else [f
                for f in string_files(folder / self.plugin.name) if extcf(f) == dot_k]):
                return next((p for p in ours if stemcf(p) == eng), ours[0])
        return

    def _bsas(self):
        st = self.plugin.stem
        if self._idx is not None:
            order = {f: i for i, f in enumerate(self._folders())}
            stem = cf(st)
            return [p for _, _, p in sorted((order[p.parent], ni, p) for ni, nm in enumerate((f'{stem}.bsa', f'{stem} - interface.bsa',
                'skyrim - interface.bsa')) for p in gt(self._idx[1], nm) if p.parent in order)]
        return [p for folder in self._folders() for p in (folder / f'{st}.bsa', folder / f'{st} - Interface.bsa',
            folder / 'Skyrim - Interface.bsa') if isf(p)]

    def table(self, kind):
        if kind not in (ts := self.tables):
            from modops_translate import parse_strings
            raw = None
            if (path := self._find(kind)) is not None:
                try:
                    raw = rbytes(path)
                except OSError:
                    raise Skip('LOCALIZED_STRINGS_UNREADABLE')
            else:
                from modops_vfs_engine import bsa_inventory, bsa_member_data
                want_any = 'strings/%s_' % stemcf(self.plugin)
                for bsa in self._bsas():
                    try:
                        rows = bsa_inventory(bsa)
                        if (hit := nx(r for r in rows if cfeq(r['name'], f'{want_any}english.{kind}')) or nx(r for r in rows if (n := cfk(r,
                            'name')).startswith(want_any) and n.endswith('.' + kind))) is not None:
                            with _X74(bsa) as f:
                                raw = bsa_member_data(f, hit, fsz(bsa))
                                break
                    except _E_OVS:
                        continue
            _sk(raw is None, 'LOCALIZED_STRINGS_NOT_FOUND')
            try:
                ts[kind] = parse_strings(raw, kind)
            except _E_OVS:
                raise Skip('LOCALIZED_STRINGS_UNREADABLE')
        return ts[kind]

    def resolve(self, rtype, tag, payload):
        from modops_lstring import table_kind
        _sk(lne(payload, 4), 'LOCALIZED_STRING_NOT_AN_ID {}.{}'.format(rtype, tag))
        if not (sid := _upk('<I', payload)[0]):
            return b'\x00'
        _sk((text := self.table(table_kind(rtype, tag)).get(sid)) is None, 'LOCALIZED_STRING_MISSING {}.{}'.format(rtype, tag))
        return text + b'\x00'

def groups_of(rec):
    grp = {}
    masters, own, rtype = gv(rec, 'masters own type')
    eff_seq = [] if 'EFID' in gd(ATOMS, (rtype_str := dec_l(rtype))) else None
    for tag, payload in rec['subs']:
        if tag == b'XCLC':
            payload = payload[:9]
        tag_str = dec_l(tag)
        norm = None
        if layout(rtype_str, tag_str):
            try:
                norm = tuple((('F', p.key) if _isf(p) else p for p in decode_sub(rtype_str, tag_str, payload, masters, own,
                    strings=rec.get('strings'))))
            except Skip:
                norm = None
        if norm is None:
            if tag in RAW_TAGS or (tag == b'CNAM' and rtype in RAW_CNAM_TYPES) or not (n := len(payload) // 4):
                norm = payload
            else:
                out = []
                changed = False
                for w in _upf('<%sI' % n, payload):
                    if (obj := w & 16777215) >= 2048 and lge(masters, (idx := w >> 24)):
                        ap(out, 'F', cfk(masters, idx) if lgt(masters, idx) else cf(own), obj)
                        changed = True
                    else:
                        out.append(w)
                norm = (tuple(out), payload[n * 4:]) if changed else payload
        if tag in _QT4021 or (tag == b'INAM' and rtype == b'OTFT'):
            if is_tup(norm):
                norm = (tuple(sk(norm[0], repr)), norm[1]) if _X286(norm) and is_tup(norm[0]) and is_by(norm[1]) else tuple(sk(norm, repr))
            elif not len(payload) % 4:
                payload = b''.join(sorted((payload[i:i + 4] for i in range(0, len(payload), 4))))
        if eff_seq is not None and tag_str in 'EFID EFIT CTDA CIS1 CIS2'.split():
            ap(eff_seq, (tag_str, tag_str), (payload, norm))
        else:
            push(grp, tag, (payload, norm))
    out = {dec_l(k): tuple(sk(v, lambda pair: repr(pair[1])) if k in SET_TAGS or (rtype == b'FLST' and k == b'LNAM') else v)
        for k, v in grp.items()}
    for head, atom in gd(ATOMS, rtype_str).items():
        if head == 'EFID' and eff_seq is not None:
            if eff_seq:
                out['EFID'] = tuple((x for pair in eff_seq for x in pair))
        elif _X145(atom) and (parts := [((t, t), *out.pop(t)) for t in atom if t in out]):
            out[head] = sum(parts, ())
    out[B.HEADER_FLAGS] = ((None, rec['flags'] & ~COMPRESSED & ~32768),)
    return out

def same(a, b):
    return a is b if a is None or b is None else leq(a, len(b)) and all((_X607(x, y[1]) for x, y in zip(a, b)))

class FileFacts(B.DataFileResolver):
    index = property(ag('_index'))

class RecordingFacts(FileFacts):

    def __init__(self, data_roots, game_root=None):
        super().__init__(data_roots, game_root)
        self.probes = {}

    def _rec(self, pfx, arg, res, norm=False):
        self.probes[f"{pfx}:{cf(_X730(sl(str(arg))))}"] = sorted(res) if norm and is_list(res) else res
        return res

    def files(self, path):
        return self._rec('f', path, super().files(path))

    def list_dir(self, directory):
        return self._rec('d', directory, super().list_dir(directory), True)

    def checksums(self, path):
        return self._rec('c', path, super().checksums(path))

def probes_match(probes, data_roots, game_root=None):
    if ndict(probes) or not probes:
        return is_dict(probes)
    roots = lmap(Path, reversed(data_roots))
    groot = Path(game_root) if game_root else None
    facts = None

    def _one_file(rel):
        return (None if groot is None else t if isf((t := groot / rel[3:])) else False) if _X728(rel) else nx((p for r in roots if isf((p := r / rel))), False)
    for k, want in probes.items():
        kind, _, arg = _X1(k)
        if kind == 'd':
            facts = facts or FileFacts(data_roots, game_root)
            got = sorted(g) if is_list((g := facts.list_dir(arg))) else g
        elif kind == 'f':
            got = None if (f := _one_file(arg)) is None else bool(f)
        elif kind == 'c':
            try:
                got = B.file_crc32(f) if (f := _one_file(arg)) else None
            except OSError:
                return False
        else:
            return False
        if got != want:
            return False
    return True

class Tagger:

    def __init__(self, order, visible, masterlist=None, facts=None):
        upd_k(self.__dict__, 'order visible masterlist facts cache ctx', order, visible, masterlist, facts, {}, None)

    def tags(self, key):
        if (key := cf(key)) not in (ca := self.cache):
            names = set()
            if (it := self.visible.get(key)) is not None:
                if self.masterlist is not None:
                    if self.ctx is None:
                        from modops_conflicts import is_master_plugin
                        vis = self.visible
                        self.ctx = B.ConditionContext(active=self.order, files=ga((f := self.facts), 'files'), list_dir=ga(f, 'list_dir'),
                            checksums=ga(f, 'checksums'), is_master=lambda n: is_master_plugin(n, it2['path']) if (it2 := vis.get(cf(n))) else None,
                            versions=lambda p: try_or(lambda: B.description_version(it2['path']), None, _E_OVZ) if (it2 := vis.get(cf(p))) else None)
                    names |= set(B.tags_for(self.masterlist, it['name'], self.ctx)['add'])
                try:
                    names |= set(B.read_description_tags(it['path']))
                except _E_OVZ:
                    pass
            ca[key] = frozenset(names)
        return ca[key]

def scan_order(order, visible, *, cache_dir=None):
    cfile = Path(cache_dir, 'cp-scan.marshal') if cache_dir else nx((r / 'modops/cache/cp-scan.marshal' for it in visible.values()
        if ncf((p := _X319(it)).parent.parent) == 'mods' and (isd((r := p.parent.parent.parent) / 'modops') or isd(r / 'profiles'))))
    if cfile and (sk_ := str(cfile)) not in _SCAN_LOADED:
        _SCAN_LOADED.add(sk_)
        if isf(cfile) and is_dict((raw := try_or(lambda: _mloads(rbytes(cfile)), None, (*_E_OVT, EOFError)))): _SCAN_MEMO.update(raw)
    _SCAN_DIRTY[0] = False
    out = {k: mkd('name path masters recs refs flags', it['name'], vs(it, 'path'), *gv(d, 'masters recs refs flags')) for k, it,
        d in pmap(lambda kv: (kv[0], kv[1], scan_plugin(sub2(kv, 1, 'path'), sub2(kv, 1, 'name'))), [(k, visible[k]) for k in uniq(map(cf, order))
        if k in visible], threshold=8)}
    if cfile and _SCAN_DIRTY[0]:
        _SCAN_DIRTY[0] = False
        try_or(lambda: arb_p(cfile, _mdumps(_SCAN_MEMO.copy())), None, _E_OVT)
    return out

def analyse(order, visible, generated, tagger, *, meta=None):
    keys = keep(map(cf, order), visible)
    meta = scan_order(order, visible) if meta is None else meta
    pos = {k: i for i, k in enumerate(keys)}
    by = _dd(list)
    gen_by = _dd(list)
    for pk in keys:
        for rk in sub2(meta, pk, 'recs'):
            if _X70(rk, pk):
                vapp(gen_by if pk in generated else by, rk, pk)
    cand = [rk for rk, v in by.items() if _X99(v) and rk != PLAYER]
    masters = {pk: frozenset(map(cf, sub2(meta, pk, 'masters'))) for pk in keys}
    final = _Cnt()
    row_reason = _Cnt()
    plans = []
    errors = []
    records = []
    with Reader(meta, roots=_vfs_roots(tagger)) as reader:
        for rk in cand:
            winner = (ov := sk(by[rk], pos.get))[-1]
            label = _rlbl((rtype := vdec(rk, 2)), rk)
            later_gen = [g for g in gl(gen_by, rk) if vgt(pos, g, pos[winner]) and _X304(g)]
            if (bad := (origin := rk[0]) not in meta or rk not in sub2(meta, origin, 'recs')
                or origin not in pos) or any((all((o in masters[p] for o in ov if o != p)) for p in [winner, *later_gen])):
                cls, rsn, wn = (_con_KEPT, 'NO_BASE_IN_DEFINING_MASTER', None) if bad else (R.RESOLVED, 'WINNER_OR_LATER_PLUGIN_MASTERS_ALL',
                    sub2(meta, winner, 'name'))
                final[cls] += 1
                ap_d(records, 'label type class forwards winner reasons', label, rtype, cls, 0, wn, [[cls, rsn, '']])
                continue
            try:
                cache = {}

                def grp(pk):
                    if (hit := cache.get(pk)) is None:
                        hit = cache[pk] = groups_of(reader.record(pk, rk))
                    return hit
                holders = [origin] + ov
                per_sub = _dd(dict)
                saw_equal = False
                bases = {}

                def base(pk):
                    return R.base_plugin(pk, holders, masters, pos)
                wg = grp(winner)
                wbg = grp(base(winner))
                known = keep((losers := ov[:-1]), masters[winner])
                atoms = gd(ATOMS, rtype)
                for loser in losers:
                    if not sub2(sub2(meta, loser, 'recs'), rk, 2) & DELETED:
                        bases[loser] = lbase = base(loser)
                        bg = grp(lbase)
                        lg = grp(loser)
                        tag_set = tagger(loser)
                        for sub in sorted(set(lg) | set(bg)):
                            if not same((lv_ := lg.get(sub)), (bv_ := bg.get(sub))):
                                if same(lv_, (wv_ := wg.get(sub))):
                                    saw_equal = True
                                else:
                                    per_sub[sub][loser] = mkd('tagged tag_whitelisted pure_add cov newer', bool((cov := B.tags_covering(rtype, sub, tag_set))), _con_whitelisted(rtype, sub,
                                        cov) if cov else False, R.pure_addition(plks(lv_ or (), 1), plks(bv_ or (), 1), plks(wv_ or (),
                                        1)) if enc_u(sub) in SET_TAGS or (rtype == 'FLST' and sub == 'LNAM') else False, tuple(cov), any((vgt(pos, m,
                                        pos[loser]) and same(grp(m).get(sub), wv_) and (not same(wv_, grp(base(m)).get(sub))) for m in losers
                                        if m in known or loser in masters[m])))
                forwards = []
                row_here = []
                for sub, rows in per_sub.items():
                    for loser, (cls, reason) in R.classify_group(rtype, sub, winner, R.untagged_kind(wg.get(sub), wbg.get(sub), equal=same), rows,
                        masters, pos, sub in atoms or _con_whitelisted(rtype, sub)).items():
                        row_reason[f'{cls}|{reason}'] += 1
                        row_here.append([cls, reason, sub])
                        if cls in (_con_FORWARD_TAGGED, _con_FORWARD_A):
                            ap_d(forwards, 'sub loser class reason tags base', sub, loser, cls, reason, sub2(rows, loser, 'cov'), bases[loser])
                top = R.record_class(_X522(row_here)) if row_here else (row_here.append([_con_KEPT,
                    'WINNER_EQUAL_ONLY' if saw_equal else 'NO_FIELD_DIFF_ITM_OF_BASE', '']) or _con_KEPT)
                final[top] += 1
                ap_d(records, 'label type class forwards winner reasons', label, rtype, top, len(forwards), sub2(meta, winner, 'name'), row_here)
                if forwards:
                    ap_d(plans, 'rk winner holders later_gen forwards class', rk, winner, holders, later_gen, forwards, top)
            except (OSError, ValueError, _zerr, _serr, KeyError, PluginError) as exc:
                errors.append('{}: {}: {}'.format(rk, ename(exc), exc))
    return mkd('conflict_records classes classes_sum invariant_ok row_reasons plans records errors meta positions masters', len(cand), {**final},
        (total := sum(final.values())), total == len(cand) - len(errors) and (not errors), {**row_reason}, plans, records, errors, meta, pos, masters)
PLAYER_OPPOSITE = _QT14

def _ref_state(f, pos, end, flags, masters, own):
    return (bool(flags & DISABLED), (parent := (subs := dict(iter_subrecords(read_record(f, pos, end, flags)[1]))).get(b'XESP')) and (resolve(u32(parent),
        masters, own), parent[4] & 1), _upf('<3f', subs.get(b'DATA', bytes(12))))

def shown_again(meta, positions, masters, generated):
    holders = _dd(list)
    found = []
    origins = _dd(dict)

    def _m(p, f='name'):
        return sub2(meta, p, f)
    for pk in excl(positions, generated):
        for key in _m(pk, 'refs'):
            vapp(holders, key, pk)
    for key, ov in holders.items():
        if _X99(ov) and _X569(key, positions) and not (flags := [sub2(_m(p, 'refs'), key, 2) for p in ov])[-1] & (DISABLED | DELETED):
            if (at := max((i for i, x in enumerate(flags) if x & DISABLED), default=None)) is not None and vnin(ov, at, masters[(w := ov[-1])]):
                ap(found, key, ov[at], w, any((m in masters[w] or vin(ov, at, masters[m]) for m in ov[at + 1:-1])))
                origins[key[0]][key[1]] = None
    for origin, wanted in origins.items():
        for f, pos, _k, flags, obj, end in _own_records(_m(origin, 'path')):
            if obj in wanted:
                wanted[obj] = _ref_state(f, pos, end, flags, _m(origin, 'masters'), origin)
    handles = _OD()
    rows = []
    left = 0
    try:
        for key, hider, winner, newer in found:
            if (was := sub2(origins, key[0], key[1])) is not None and _X341(was):
                hid, now = (_ref_state(_open_lru(handles, pk, _m(pk, 'path'), 64), *_m(pk, 'refs')[key], _m(pk, 'masters'), pk)
                    for pk in (hider, winner))
                if newer or _X172(hid, (None, PLAYER_OPPOSITE)) or _X443(now, was[1]) or max(abs(a - b) for a, b in zip(now[2], was[2])) > 1:
                    left += 1
                else:
                    ap_d(rows, 'reference hidden_by shown_by', '{}:{:06X}'.format(_m(key[0]), key[1]), _m(hider), _m(winner))
    finally:
        for fh in handles.values():
            try_or(fh.close, None, OSError)
    return (rows, left)

def hidden_ini(rows):
    return '[Properties]\n' + j0(('0x{1}~{0}|flags(0x800)\n'.format(*r['reference'].rsplit(':', 1)) for r in rows)) if rows else ''
_CF = qa_table('conflict_families')
FAMILIES = {k: {**v, 'subs': vt(v, 'subs')} for k, v in vit(_CF, 'families')}
SINGLE_SUBS = vfzs(_CF, 'single_subs')
DERIVED_SUBS = vfzs(_CF, 'derived_subs')
_MODE_TAGS = {k: tuple(v) for k, v in vit(_CF, 'mode_tags')}
_FAM_RT = _jl('{"outfit":["OTFT"],"formlist":["FLST"],"spells":["NPC_","RACE"],"factions":["NPC_"],"packages":["NPC_"]}')

def family_of(rtype, sub):
    return nx(name for name, fam in FAMILIES.items() if veq(fam, 'primary', sub) and (name not in _FAM_RT or rtype in _FAM_RT[name]))

def forwardable(rtype, sub):
    return bool(family_of(rtype, sub)) or sub in SINGLE_SUBS or sub in gt(ATOMS, rtype)

def _items(name, dsubs):
    items = []
    for tag, parts in dsubs:
        if name in _QT11 and tag in _QT10:
            items += ((p.key, None) for p in parts if _isf(p))
        elif name == 'inventory':
            if tag == 'CNTO':
                items.append([parts[0].key, bytes(parts[1]), None])
            elif tag == 'COED' and items:
                items[-1][2] = parts
        elif name in _QT9 and tag in _QT8:
            ap(items, parts[0].key, None)
        elif name == 'factions' and tag == 'SNAM':
            ap(items, parts[0].key, bytes(parts[1]))
    return lmap(tuple, items)

_EFF_ST = _jl('{"EFID":[[0,2,3],1],"EFIT":[[1],2],"CTDA":[[2,3],3],"CIS1":[[3],3],"CIS2":[[3],3]}')

def _validate_effects(rtype, dsubs):

    def _b(c, k):
        _sk(c, 'INVALID_EFFECT_GRAMMAR {}:{}'.format(rtype, k))
    obnds = plk_veq(dsubs, 1, 0, 'OBND')
    _b(rtype not in {'SPEL', 'ENCH'} and (not obnds) or any((not (_X19(p) and is_by(p[0]) and _X542(p[0])) for p in obnds)), 'OBND')
    st = 0
    for t, _ in dsubs:
        if (tr := _EFF_ST.get(t)):
            _b(st not in tr[0], t)
            st = tr[1]
    _b(st < 2, 'EMPTY')

def _ik(item):
    return (item[0], vt(item, 2) if is_list(item[2]) else item[2]) if _X462(item) else item[0]

def merge_items(winner_items, base_items, loser_items, *, add, remove, change, ordered):
    base_by = {_ik(i): i for i in base_items}
    drop = set(base_by) - smap(_ik, loser_items) if remove else ()
    result = [i for i in winner_items if _ik(i) not in drop]
    if change:
        l_chg = {k: i for i in loser_items if (k := _ik(i)) in base_by and i != base_by[k]}
        result = [l_chg[k] if (k := _ik(i)) in l_chg and i == base_by[k] else i for i in result]
    if add:
        def _idx(seq, off=0):
            return nx((j + off for x in seq for j, r in enumerate(result) if _ik(r) == _ik(x)))
        have = smap(_ik, result)
        for at, item in enumerate(loser_items):
            if (k := _ik(item)) not in base_by and k not in have:
                result.insert((i if (i := _idx(reversed(loser_items[:at]), 1)) is not None else i if (i := _idx(loser_items[at + 1:])) is not None
                    else 0 if not at else len(result)) if ordered else len(result), item)
                have |= {k}
    return result

def _decode_all(rec, owner_type, tags=None):
    rt = vdec(rec, 'type')
    return [(ts, decode_sub(rt, ts, p, rec['masters'], rec['own'], owner_type, rec.get('strings'))) for t, p in rec['subs']
        for ts in (dec_l(t),) if tags is None or ts in tags]
SORTED_ARRAYS = _QT6

def _semantic(rtype, dsubs):
    return [(t, sk(p, lambda f: f.key or _QT964) if (('*', t) in SORTED_ARRAYS or (rtype, t) in SORTED_ARRAYS) and allm(_isf, p)
        else list(p)) for t, p in dsubs]

def _grup_walk(f, start, end, on_rec, on_grup=None, ctx=None, err_cls=PluginError):
    pos = start
    while pos < end:
        f.seek(pos)
        ban(lne((head := f.read(24)), 24), f'truncated header at offset {pos}', err_cls)
        count = u32(head, 4)
        if head[:4] == b'GRUP':
            if on_grup is None or (sub := on_grup(head, ctx)) is not False:
                _grup_walk(f, pos + 24, pos + count, on_rec, on_grup, sub if on_grup is not None else ctx, err_cls)
            pos += count
        else:
            on_rec(f, pos, head, count, ctx)
            pos += 24 + count

def world_cells(path, own):
    out = {}
    with open(path, 'rb') as f:
        masters = (tes4 := read_tes4(f, (size := os.fstat(f.fileno()).st_size)))['masters']

        def on_grup(head, world):
            return None if (gt := u32(head, 12)) == 0 and world is None and (head[8:12] == b'WRLD') else resolve(_X508(head), masters,
                own) if gt == 1 else world if gt in _QT108 and world is not None else False

        def on_rec(_f, _p, head, _c, world):
            if head[:4] == b'CELL' and world is not None:
                out[resolve(u32(head, 12), masters, own)] = world
        _grup_walk(f, tes4['start'], size, on_rec, on_grup)
    return out

class Worlds:

    def __init__(self, meta, positions, reader, owner_type):
        upd_k(self.__dict__, 'meta positions reader owner_type cells built', meta, positions, reader, owner_type, {}, {})

    def world(self, wkey):
        if wkey not in (_v2 := self.built):
            try:
                _sk(not (holders := [pk for pk in self.meta if (rk := (wkey[0], wkey[1], b'WRLD')) in sub2(self.meta, pk, 'recs') and _X304(pk)]), 'WORLD_NOT_FOUND')
                _sk((rec := self.reader.record((base := max(holders, key=lambda pk: self.positions.get(pk, -1))), rk))['flags'] & DELETED, 'WORLD_DELETED')
                _v2[wkey] = mkd('rk type header flags subs applied notes winner unchanged changed source', rk, 'WRLD', rec['header'], rec['flags'],
                    _decode_all({**rec, 'subs': _X599(rec['subs'], b'OFST')}, self.owner_type), [], [], base, False, ['OFST'], base)
            except Skip as exc:
                _v2[wkey] = exc
        if isinstance((hit := _v2[wkey]), Skip):
            raise Skip(hit.reason)
        return hit

def _replace_subs(dsubs, rtype, tags, new):
    if (first := nx((i for i, (t, _) in enumerate(dsubs) if t in tags))) is not None:
        return (rest := [s for s in dsubs if _X524(s, tags)])[:(before := sum((_X524(s, tags) for s in dsubs[:first])))] + new + rest[before:]
    if not new:
        return dsubs
    _sk(not (order := ORDER.get(rtype)) or _X300(new) not in order or not all_in(_X395(dsubs), order), 'POSITION_UNKNOWN')
    idx = order.index(_X300(new))
    return dsubs[:(at := next((i for i, (tag, _p) in enumerate(dsubs) if order.index(tag) > idx), len(dsubs)))] + list(new) + dsubs[at:]

def _rec_item(rk, rtype, rec, subs, applied, notes, winner, unchanged, source, changed, world=None, grid=None):
    return mkd('rk type header flags subs applied notes winner unchanged source changed world grid', rk, rtype, rec['header'], rec['flags'], subs, applied,
        notes, winner, unchanged, source, changed, world, grid)

def _find_rec(items, rk):
    return nx(i for k, i in items if k == 'rec' and veq(i, 'rk', rk))
_CNT_TAG = _jl('{"keywords":"KSIZ","inventory":"COCT","spells":"SPCT"}')
_ONE_TAG = _jl('{"spells":"SPLO","formlist":"LNAM","packages":"PKID"}')

def build_record(plan, reader, meta, owner_type, positions, worlds=None):
    rk, winner = gv(plan, 'rk winner')
    rtype = vdec(rk, 2)
    base_pk = max(gens, key=positions.get) if (gens := [g for g in plan['later_gen'] if _X304(g)]) else winner

    def _rr(pk):
        return reader.record(pk, rk)
    _sk((wrec := _rr(base_pk))['flags'] & DELETED, 'WINNER_DELETED')
    ws = wrec['subs']
    world = grid = None
    if rtype == 'CELL':
        _sk(not (data := _sub(ws, b'DATA', b'')), 'CELL_WITHOUT_DATA')
        if not data[0] & 1:
            _sk(worlds is None, 'EXTERIOR_CELL')
            _sk(wrec['flags'] & 1024, 'PERSISTENT_WORLD_CELL')
            if base_pk not in (wc := worlds.cells):
                wc[base_pk] = world_cells(sub2(worlds.meta, base_pk, 'path'), sub2(worlds.meta, base_pk, 'name'))
            _sk((wkey := vget(wc, base_pk, rk[:2])) is None, 'EXTERIOR_CELL_WORLD_UNKNOWN')
            _sk(_X601(xclc := _sub(ws, b'XCLC', b'')), 'EXTERIOR_CELL_WITHOUT_GRID')
            grid = _upf('<ii', xclc)
            world = {'key': wkey, 'built': worlds.world(wkey)}
    dsubs = _decode_all({**wrec, 'subs': _X599(ws, b'OFST')} if rtype == 'WRLD' else wrec, owner_type)
    orig = _semantic(rtype, dsubs)
    by_family = {}
    by_single = {}
    notes = []
    applied = []
    changed = {'OFST'} if rtype == 'WRLD' and any((t == b'OFST' for t, _ in ws)) else set()

    def _nt(g, r):
        ap_d(notes, 'group reason', g, r)

    def _ap(dst, g, fw):
        ap_d(dst, 'group loser class tags', g, fw['loser'], fw['class'], vlist(fw, 'tags'))
    wgroups, ggroups = (groups_of(_rr(winner)), groups_of(wrec)) if gens else _QT109

    def gen_changed(subs):
        return gens and any((not same(wgroups.get(s), ggroups.get(s)) for s in subs))
    for fw in plan['forwards']:
        _sk(vin(fw, 'loser', sub2(meta, winner, 'masters_set')), 'WINNER_MASTERS_LOSER')
        if (name := family_of(rtype, (sub := fw['sub']))):
            push(by_family, name, fw)
        elif forwardable(rtype, sub):
            push(by_single, sub, fw)
        elif sub not in DERIVED_SUBS and nsw(sub, '~'):
            _nt(f'{rtype}.{sub}', 'UNSUPPORTED_GROUP')
    for sub, fws in by_single.items():
        lbl = f'{rtype}.{sub}'
        if gen_changed([sub]):
            _nt(lbl, 'GENERATOR_CHANGED_GROUP')
        else:
            try:
                new = _decode_all(_rr((fw := max(fws, key=lambda x: positions[x['loser']]))['loser']), owner_type, (tags := set(g2(ATOMS, rtype, sub,
                    (sub,)))))
                if sub == 'ACBS':
                    w_a = _sub(ws, b'ACBS')
                    _sk(not (new and w_a) or llt((l_a := _X372(new[0])), 20) or llt(w_a, 20) or l_a[18:20] != w_a[18:20], 'TEMPLATE_FLAGS_DIFFER')
                    if (b_a := _sub(_rr(fw['base'])['subs'], b'ACBS')) and min(len(b_a), len(w_a), len(l_a)) >= 24:
                        bf, wf, lf = map(u32, (b_a, w_a, l_a))
                        new = [('ACBS', [_pk('<I', _bits3(bf & ~128, wf & ~128, lf & ~128) | (lf if (take_l := ((lf & 128, l_a[8:14]) != (bf & 128,
                            b_a[8:14]) == (wf & 128, w_a[8:14]))) else wf) & 128) + w_a[4:8] + (l_a if take_l else w_a)[8:14] + w_a[14:]])]
                elif rtype == 'CELL' and sub == 'DATA':
                    if (md := _merge_cell_data(_sub(_rr(fw['base'])['subs'], b'DATA', b'\x00\x00'), _sub(ws, b'DATA', b'\x00\x00'), _X372(new[0]) if new else b'\x00\x00', water_only=(cw := 'C.Water' in (fwt := fw['tags'])) and _X19(set(fwt)),
                        force_water=cw or (veq(fw, 'class', _con_FORWARD_A)
                        and any((veq(w, 'loser', fw['loser']) for k in ('XCWT', 'XCLW') for w in gseq(by_single, k)))))) is None:
                        continue
                    new = [('DATA', [md])]
                elif sub == 'CTDA':
                    new = _merge_ctda_clauses(_decode_all(_rr(fw['base']), owner_type, tags), by_vin(dsubs, 0, tags), new)
                cand = _replace_subs(dsubs, rtype, tags, new)
                if rtype in _QT5 and tags & _QT4:
                    _validate_effects(rtype, cand)
                dsubs = cand
                _ap(applied, lbl, fw)
                changed |= tags
            except Skip as exc:
                _nt(lbl, exc.reason)
    t_fl = nx((u16(p0, 18) for t, p in dsubs if t == 'ACBS' and p and is_by((p0 := p[0])) and lge(p0, 24)))
    has_tplt = any((t == 'TPLT' and p and (bool(p0.key and p0.key[1]) if _isf((p0 := p[0])) else u32(p0) if is_by(p0) and _X606(p0) else 0) for t, p in dsubs))
    for name, fws in by_family.items():
        fsubs, bit = gv((fam := FAMILIES[name]), 'subs bit')
        label = '{}.{}'.format(rtype, fam['primary'])
        if bit is not None and t_fl is not None and t_fl & 1 << bit and has_tplt:
            _nt(label, 'TEMPLATED_NPC_TRAIT')
        elif gen_changed(fsubs):
            _nt(label, 'GENERATOR_CHANGED_GROUP')
        else:
            try:
                current = _items(name, by_vin(dsubs, 0, fsubs))
                fset = set(fsubs)
                fam_ap = []
                for fw in sk(fws, lambda x: (vne(x, 'class', _con_FORWARD_A), veq(x, 'reason', 'B_PURE_ADDITION'), positions[x['loser']])):
                    litems = _items(name, _decode_all(_rr(fw['loser']), owner_type, fset))
                    mrg = (True, False, False) if veq(fw, 'reason', 'B_PURE_ADDITION') else (_X569(sp, ts_ := set(fw['tags'])), _X620(sp, ts_),
                        bool(sp[2] and vin(sp, 2, ts_))) if veq(fw, 'class', _con_FORWARD_TAGGED) and (sp := _MODE_TAGS.get(name)) else None
                    current = merge_items(current, _items(name, _decode_all(_rr(fw['base']), owner_type, fset)), litems, add=mrg[0], remove=mrg[1],
                        change=mrg[2], ordered=name == 'packages') if mrg else litems
                    _ap(fam_ap, label, fw)
                dsubs = _replace_subs(dsubs, rtype, fsubs, [] if not current else ([(ct, [_pk('<I', len(current))])] if (ct := _CNT_TAG.get(name))
                    else []) + ([(_QT963[name], [F(i[0]) for i in current])] if name in _QT962 else [s for a, b, c in current for s in [('CNTO', [F(a),
                    b])] + ([('COED', c)] if c else [])] if name == 'inventory' else [('SNAM', [F(i[0]), i[1]]) for i in current] if name == 'factions'
                    else [(tg, [F(i[0])]) for i in current] if (tg := _ONE_TAG.get(name)) else []))
                applied += fam_ap
                changed.update(fsubs)
            except Skip as exc:
                _nt(label, exc.reason)
    return _rec_item(rk, rtype, wrec, dsubs, [] if (unchanged := (_semantic(rtype, dsubs) == orig)) else applied, notes, winner,
        unchanged, base_pk, sorted(changed), world, grid)

def record_origins(built):
    return ({sub2(built, 'rk', 0)} | origins_of(built['subs']) | (record_origins(built['land']) if built.get('land') else set())
        | (record_origins(sub2(built, 'world', 'built')) if built.get('world') else set()))

def record_data(built, fid):
    return ((form_id := fid(built['rk'][:2])), pack_record(built['header'], b''.join((pack_subrecord(tag, encode_parts(parts, fid))
        for tag, parts in built['subs'])), form_id) + (_grup(form_id, 6, _grup(form_id, 9, record_data(built['land'], fid)[1]))
        if built.get('land') else b''))

def add_landscape(taken, items, reader, meta, owner_type, positions, generated, worlds, skipped):
    for key, (pk, pos, end, flags, cell) in taken.items():
        rk = (*cell, b'CELL')
        sub2(meta, pk, 'recs')[(land := (*key, b'LAND'))] = (pos, end, flags)
        try:
            if (item := _find_rec(items, rk)) is None:
                ap(items, 'rec', (item := build_record(mkd('rk winner later_gen forwards', rk, (winner := excl((holders := sk((p for p in positions
                    if rk in sub2(meta, p, 'recs') and _X304(p)), positions.get)), generated)[-1]),
                    holders[holders.index(winner) + 1:], []), reader, meta, owner_type, positions, worlds)))
            upd_k(item, 'land unchanged', _rec_item(land, 'LAND', (rec := reader.record(pk, land)), _decode_all(rec, owner_type), [], [], pk, False, pk,
                []))
            vapp(item, 'applied', mkd('group loser class tags', 'LAND', pk, _con_FORWARD_A, []))
        except Skip as exc:
            ap_d(skipped, 'record winner reason', _rlbl('LAND', key), sub2(meta, pk, 'name'), exc.reason)
_LVL_LISTS_MEMO = StatMemo(4096, copy_on_return=True)
_REAL_READ_LISTS = lv.read_lists

def _lvl_lists(cache, meta, pk):
    if (hit := cache.get(pk)) is None:
        p = sub2(meta, pk, 'path')
        hit = cache[pk] = _LVL_LISTS_MEMO.get_or_compute(p, lv.read_lists) if lv.read_lists is _REAL_READ_LISTS else lv.read_lists(p)
    return hit
LVL_HEAD = _QT3
LVL_FORWARD_A = _QF110

def _lvl_check(rec):
    if rec['problems']:
        raise Skip('LEVELED_' + sub2(rec, 'problems', 0).replace(' ', '_').upper()[:40])
    return rec

def _lvl_apply_forward_a(row, record, fws, lists, positions, key, winner_entries):
    groups = {}
    changed = False
    ek = lv._entry_key
    for fw in fws:
        if not ((_l0 := fw['sub']).startswith('~') or _l0 in _QT2):
            if veq(fw, 'reason', 'B_PURE_ADDITION'):
                _sk(_l0 != 'LVLO', 'LEVELED_FORWARD_' + _l0)
                lrec = _lvl_check(lists(fw['loser'])[key])
                base = smap(ek, _lvl_check(lists(fw['base'])[key])['entries'])
                changed |= bool(_lev_add_entries(row['entries'], [e for e in lrec['entries'] if ek(e) not in base]))
            else:
                _sk(_l0 not in LVL_FORWARD_A, 'LEVELED_FORWARD_' + _l0)
                if _l0 not in groups or vgt(positions, fw['loser'], positions[groups[_l0]]):
                    groups[_l0] = fw['loser']
    for sub, loser in groups.items():
        lrec = _lvl_check(lists(loser)[key])
        if (tag := enc_u(sub)) == b'LVLO':
            keep = smap(ek, winner_entries)
            have = smap(ek, (entries := vlist(lrec, 'entries')))
            row['entries'] = entries + [e for e in row['entries'] if ek(e) not in keep | have]
        else:
            new = _sub(lrec['subs'], tag)
            subs = _X599(record['subs'], tag)
            if new is not None:
                subs.insert(next((i for i, (t, _p) in enumerate(subs) if t in LVL_HEAD and LVL_HEAD.index(t) > LVL_HEAD.index(tag)),
                    len(subs)) if tag in LVL_HEAD else len(subs), (tag, new))
            record['subs'] = subs
            if tag == b'LVLG':
                record['lvlg'] = lrec['lvlg'] if new is not None else None
        changed = True
    return changed

def leveled_rows(plans, t11, meta, positions, *, split_over_255=False):
    rows = by_k(t11['plan'], 'key')
    skipped = []
    cache = {}
    tagged = 0
    k0 = ig(0)
    k2 = _X112(0)
    k3 = lv._entry_key

    def cm(f, xs):
        return _Cnt(map(f, xs))
    for plan in plans:
        if (rtype := sub2(plan, 'rk', 2)) in LVL_TYPES:
            key = plan['rk'][:2]
            fws_a = by_veq(plan['forwards'], 'class', _con_FORWARD_A)
            if (fws := [f for f in plan['forwards'] if veq(f, 'class', _con_FORWARD_TAGGED) and {'Relev', 'Delev'} & set(f['tags'])]) or fws_a:
                winner = plan['winner']

                def _ll(pk):
                    return sub2(_lvl_lists(cache, meta, pk), 'lists', key)
                try:
                    wrec = _ll(winner)
                    record = {**(row := ({**rows[key], 'entries': list(sub2(rows, key,
                        'entries'))} if key in rows else mkd('key type winner overriders added added_by entries record', key, dec_u(rtype), sub2(meta, winner, 'name'), [], 0, {}, vlist(wrec, 'entries'), wrec)))['record'], 'subs': list(sub2(row, 'record', 'subs'))}
                    changed = False
                    if fws_a:
                        changed |= _lvl_apply_forward_a(row, record, fws_a, lambda pk: _lvl_lists(cache, meta, pk)['lists'], positions, key,
                            _lvl_check(wrec)['entries'])
                    for fw in sk(plks(fws, 'loser'), positions.get):
                        mine = by_veq(fws, 'loser', fw)
                        tags = {t for f in mine for t in f['tags']}
                        lrec = _lvl_check(_ll(fw))
                        _lvl_check(wrec)
                        be_ = (brec := _lvl_check(_ll(sub2(mine, 0, 'base'))))['entries']
                        le_ = lrec['entries']
                        re_ = row['entries']
                        base_lv = {k2(e): e[2] for e in be_}
                        b_id = cm(k0, be_)
                        multi = {k for k, v in b_id.items() if v > 1}
                        b_cnt = cm(k3, be_)
                        l_cnt = cm(k3, le_)
                        b_lv_cnt = cm(k2, be_)
                        l_lv_cnt = cm(k2, le_)
                        if 'Delev' in tags:
                            drop_ids = set(b_id) - plks(le_, 0)
                            drop_lvs = {k for k in base_lv if _X569(k, multi)} - smap(k2, le_)
                            r_cnt = cm(k3, (kept := [e for e in re_ if _X524(e, drop_ids) and k2(e) not in drop_lvs]))
                            r_lv_cnt = cm(k2, kept)
                            lv_trim = {lk: min(b_lv_cnt[lk] - l_lv_cnt[lk], max(0,
                                r_lv_cnt[lk] - l_lv_cnt[lk])) for lk in b_lv_cnt if 0 < l_lv_cnt[lk] < b_lv_cnt[lk]}
                            if any((trim := {k: min(b_cnt[k] - l_cnt[k], max(0, r_cnt[k] - l_cnt[k]), g0(lv_trim,
                                k[:2])) for k in b_cnt if 0 <= l_cnt[k] < b_cnt[k] and g0(lv_trim, k[:2]) > 0}).values()):
                                kept2 = []
                                for e in kept:
                                    if g0(trim, (t := k3(e))) > 0 and g0(lv_trim, (lk := k2(e))) > 0:
                                        trim[t] -= 1
                                        lv_trim[lk] -= 1
                                    else:
                                        kept2.append(e)
                                kept = kept2
                            changed |= lne(kept, len(re_))
                            re_ = kept
                        if 'Relev' in tags:
                            changed |= bool(_lev_add_entries(re_, [e for e in le_ if k2(e) not in base_lv and (_X524(e, b_id) or _X569(e, multi))],
                                key=k2))
                            for e in le_:
                                if ((ek := k2(e)) in base_lv and _X444(e, base_lv[ek])) or (ek not in base_lv and veq(b_id, e[0], 1)):
                                    re_ = [e if (k2(x) == ek if ek in base_lv else _X149(x, e[0])) else x for x in re_]
                                    changed = True
                            l_id = cm(k0, le_)
                            r_id = cm(k0, re_)
                            r_cnt = cm(k3, re_)
                            l_ex = {k3(e): e for e in le_}
                            for k, ln in l_cnt.items():
                                if vgt(l_id, (fid := k[0]), b_id[fid]) and not (b_id[fid] and nv(r_id, fid)):
                                    if (add_n := min(ln - b_cnt[k], ln - r_cnt[k], l_id[fid] - max(b_id[fid], r_id[fid]))) > 0:
                                        ex = l_ex[k]
                                        re_ += (list(ex) if is_list(ex) else ex for _ in range(add_n))
                                        r_id[fid] += add_n
                                        changed = True
                            for tag in _QT1:
                                if (new := _sub(lrec['subs'], tag)) is not None and new != _sub(brec['subs'], tag) and tag in _X395(record['subs']):
                                    if tag == b'LVLG':
                                        record['lvlg'] = lrec['lvlg']
                                    record['subs'] = [(t, new if t == tag else p) for t, p in record['subs']]
                                    changed = True
                        row['entries'] = re_
                    if changed or fws_a:
                        row['entries'].sort(key=_X112())
                        _sk(not split_over_255 and lgt(row['entries'], _lev_MAX_ENTRIES), 'LEVELED_OVER_%s_ENTRIES' % _lev_MAX_ENTRIES)
                        upd_k(row, 'record tag_driven', record, changed)
                        rows[key] = row
                        tagged += changed
                except (Skip, KeyError, PluginError) as exc:
                    ap_d(skipped, 'record winner reason', _rlbl(rtype, key), sub2(meta, winner, 'name'),
                        exc.reason if isinstance(exc, Skip) else f'LEVELED_READ {ename(exc)}')
    return (lvals(rows), skipped, tagged)

def part_name(number):
    return OUTPUT_NAME if number == 1 else '{} {}.esp'.format(MOD_NAME, number)

def _block_labels(form_id):
    return ((form_id & 16777215) % 10, (form_id & 16777215) // 10 % 10)

def _grup(label, group_type, inner):
    return pack_grup(label if is_by(label) else _pk('<I', label), inner, group_type)

def exterior_labels(grid):
    return (_pk('<hh', grid[1] // 32, grid[0] // 32), _pk('<hh', grid[1] // 8, grid[0] // 8))

def _origins(kind, item):
    return record_origins(item) if kind == 'rec' else lv.row_origins(item)

def _nested_blocks(pairs, label_fn, t1, t2, sort_blocks=False):
    blocks = {}
    for key, data in pairs:
        b, s = label_fn(key)
        push(sdd(blocks, b), s, data)
    return b''.join((_grup(b, t1, b''.join((_grup(s, t2, b''.join(sub2(blocks, b,
        s))) for s in (sorted(blocks[b]) if sort_blocks else blocks[b])))) for b in (sorted(blocks) if sort_blocks else blocks)))

def _cell_group(records):
    return _grup(b'CELL', 0, _nested_blocks(sorted(records), _block_labels, 2, 3, True))

def build_plugin(items, order, visible, number=1, *, hedr_171=False):
    used = set()
    expanded = []
    synth_count = 0
    taken_f = {sub2(i, 'key', 1) for k, i in items if k == 'lvl' and gb(i, 'synthetic')}
    alloc_fid = (x for x in range(1 if hedr_171 else 2048, 1048576) if x not in taken_f).__next__
    for kind, item in items:
        if kind == 'lvl' and lgt(item['entries'], _lev_MAX_ENTRIES):
            prow, ch = lv.split_over_255(item, alloc_fid)
            synth_count += len(ch)
            expanded += (('lvl', x) for x in (*ch, prow))
        else:
            synth_count += kind == 'lvl' and gb(item, 'synthetic')
            ap(expanded, kind, item)
    def _isw(k, i): return k == 'rec' and veq(i, 'type', 'WRLD')
    worlds = {i['rk'][:2]: i for k, i in expanded if _isw(k, i)}
    for kind, item in expanded:
        if kind == 'rec' and (w := item.get('world')):
            worlds.setdefault(w['key'], w['built'])
            used |= ({sub2(item, 'rk', 0)} | origins_of(item['subs']) | (record_origins(item['land']) if item.get('land') else set()))
        elif not _isw(kind, item):
            used |= _origins(kind, item)
    for witem in worlds.values():
        used |= record_origins(witem)
    part_names = cfm(part_name(j) for j in range(1, number))
    masters, fid = compact_masters(used, {**{k: len(order) + i for i, k in enumerate(part_names, 1)}, **{cf(n): i for i, n in enumerate(order)}})
    by_type = _dd(list)
    cells = _dd(list)
    non_wrld = []
    for kind, item in expanded:
        if kind == 'rec' and (w := item.get('world')):
            vapp(cells, w['key'], (vt(item, 'grid'), record_data(item, fid)[1]))
            ap(non_wrld, kind, item)
        elif not _isw(kind, item):
            vapp(by_type, item['type'], record_data(item, fid) if kind == 'rec' else lv.row_record(item, fid, own_idx=len(masters)))
            ap(non_wrld, kind, item)
    lands = plk(has_g((recs := plk_veq(non_wrld, 1, 0, 'rec')), 'land'), 'land')
    return (_tes4_bytes(lmap(encode_master, (mnames := [sub2(visible, k, 'name') if k in visible else part_names[k] for k in masters])),
        (records := len(non_wrld) + len(worlds) + len(lands)), description=b'ModOps conflict patch\x00')
        + b''.join((_cell_group(by_type[rt]) if rt == 'CELL' else _grup(enc_u(rt), 0, b''.join(plki(sorted(by_type[rt]), 1)))
        for rt in sorted(by_type))) + (_grup(b'WRLD', 0, b''.join((wdata + (_grup(_pk('<I', wfid), 1, body) if (body := _nested_blocks(sk(gl(cells, wk),
        lambda c: ((g := c[0])[1] // 32, g[0] // 32, g[1], g[0])), exterior_labels, 4, 5)) else b'') for wk in sorted(worlds) for wfid,
        wdata in (record_data(worlds[wk], fid),)))) if worlds else b''),
        mkd('name records synthetic_records masters keys sources', (pname := part_name(number)), records, synth_count, mnames,
        sorted([*((nn((ik := i['key'])[0], cf(pname)), ik[1]) if k == 'lvl' else i['rk'][:2] for k, i in non_wrld),
        *(b['rk'][:2] for b in (*worlds.values(), *lands))]),
        {i['rk']: {'plugin': i['source'], 'changed': i['changed']} for i in (*recs, *lands, *worlds.values())}))

def partition(items, order, visible, *, max_masters=MAX_MASTERS, jaccard=False, max_new_records=1800):
    pos = {cf(n): i for i, n in enumerate(order)}
    valid = []
    over_lvls = []
    dropped = []
    bins = []
    bin_fid = {}
    max_nn = min(max_new_records, 255)
    cap = min(240, max(1, max_masters - 2))
    def _fits(i, m, nn_): return lle(sub2(bins, i, 1) | m, max_masters) and sub2(bins, i, 2) + nn_ <= max_new_records
    def _drop(t, k, r): ap_d(dropped, 'record reason', '{} {}:{:06X}'.format(t, *k[:2]), r)
    def _key(e): return sub2(e, 1, 'rk' if _X149(e, 'rec') else 'key')
    def _em(e):
        c = e[3]
        return {o for o in (_X300(e), c and is_tup(c[0]) and _X300(c), c and is_tup(c[1]) and _X372(c)) if o}
    def _put(bi, item, m, nn_):
        if bi is None or bi >= len(bins): bins.append([[item], set(m), nn_])
        else:
            b = bins[bi]
            vapp(b, 0, item)
            b[1] |= m
            b[2] += nn_
    for e in sk(items, lambda e: (g0(pos, (k := _key(e))[0]), k[1], e[0], gs(e[1], 'type'))):
        needs = _origins(*e)
        nn_ = (n + 254) // 255 if _X149(e, 'lvl') and (n := vl(e[1], 'entries')) > 255 else 0
        if not (unk := excl(needs, visible)) and _X149(e, 'lvl') and lgt(needs, max_masters): over_lvls.append(e[1])
        elif unk or (over_m := lgt(needs, max_masters)) or nn_ > max_nn:
            _drop(sub2(e, 1, 'type'), _key(e),
                'UNKNOWN_MASTER ' + unk[0] if unk else 'MORE_THAN_%s_MASTERS' % max_masters if over_m else 'MORE_THAN_%s_NEW_RECORDS' % max_nn)
        else: ap(valid, e, needs, nn_)
    for e, needs, nn_ in valid:
        _put(max((i for i in range(len(bins)) if _fits(i, needs, nn_)), key=lambda i: len((u := sub2(bins, i, 1)) & needs) / max(1, len(u | needs)),
            default=None) if jaccard else len(bins) - 1 if bins and _fits(-1, needs, nn_) else None, e, needs, nn_)
    for row in over_lvls:
        so = dict(gl((rec := row['record']), 'subs'))
        lvlf = (so.get(b'LVLF') or b'\x00')[0] & 15
        chunks = []
        if not (lvlf & 5):
            by_lv = _dd(list)
            for ent in row['entries']: push(by_lv, ent[1], ent)
            chunks = [(le, tm) for _, le in sitems(by_lv) if lle(le, _lev_MAX_ENTRIES) and lle((tm := set().union(*map(_em, le))), cap)]
            if lne(chunks, len(by_lv)): chunks = None
        else:
            for ent in sk(row['entries'], lambda e: (e[1], _X300(e) or '')):
                if lgt((em := _em(ent)), cap):
                    chunks = None
                    break
                if (t := nx((c for c in chunks if llt(c[0], _lev_MAX_ENTRIES) and lle(c[1] | em, cap)))) is None: ap(chunks, [ent], em)
                else: vapp(t, 0, ent) or vupd(t, 1, em)
        if not chunks or lgt(chunks, min(_lev_MAX_ENTRIES, max_masters - 1 - bool(rec.get('lvlg') and _X70(rec['lvlg'], sub2(row, 'key', 0))))):
            _drop(row['type'], row['key'], 'MORE_THAN_%s_MASTERS' % max_masters)
            continue
        ws = [1] * len(chunks)
        if (lvlf & 5) == 1 and _X145(chunks):
            sc = min(1.0, 255 / (tot := sum((cs := lmap(len, _X522(chunks))))))
            ws = [max(1, int(n * sc)) for n in cs]
            while sum(ws) > 255: ws[ws.index(max(ws))] -= 1
            if tot > 255:
                for i in sk(range(len(ws)), lambda i: cs[i] * sc - ws[i], rev=True)[:255 - sum(ws)]: ws[i] += 1
        tail = [*([(b'OBND', so[b'OBND'])] if b'OBND' in so else ()), (b'LVLD', b'\x00'), (b'LVLF', bytes([lvlf]))]
        ed0 = so.get(b'EDID', b'ModOpsSplit').rstrip(b'\x00')
        root_e = []
        max_bi = -1
        for ci, (c_ent, c_m) in enumerate(chunks):
            bi = nx((i for i in range(len(bins)) if _fits(i, c_m, 1)), len(bins))
            bin_fid[bi] = (cf_ := bin_fid.get(bi, 2048)) + 1
            _put(bi, ('lvl', {**row, 'key': (None, cf_), 'entries': sk(c_ent, _X112()), 'synthetic': True,
                'record': mk('header lvlg subs', enc_u(row['type']) + _pk('<QIIHH', 0, cf_, 0, 44, 0), None,
                [(b'EDID', b'%s_M%d\x00' % (ed0, ci)), *tail])}), c_m, 1)
            max_bi = max(max_bi, bi)
            root_e += [((cf(part_name(bi + 1)), cf_), 1 if (lvlf & 4) else max(1, min(plk(c_ent, 1))), 1, None, (0, 0, 0))] * ws[ci]
        root_e.sort(key=_X112())
        rr = {**row, 'entries': root_e, 'record': {**rec, 'subs': [(t, bytes([p[0] & 15]) if t == b'LVLF' and p else p) for t, p in gl(rec, 'subs')]}}
        rm = _origins('lvl', rr)
        _put(nx((i for i in range(max_bi + 1, len(bins)) if _fits(i, rm, 0))), ('lvl', rr), rm, 0)
    return (_X522(bins), dropped)

def _walk_plugin(f, start, size, masters, name, owner_type):
    seen = []

    def on_rec(fh, pos, head, count, chain):
        fh.seek(pos)
        ap(seen, head[:4], u32(head, 12), fh.read(24 + count), list(chain))
    _grup_walk(f, start, size, on_rec, lambda head, chain: chain + [(u32(head, 12), head[8:12])], [], ValueError)
    return seen

def validate_plugin(path, expected, order, visible, owner_type=None, meta=None, *, roots=(), tables=None):
    def _b(c, m): ban(c, 'conflict patch' + m)
    pn = (path := Path(path)).name
    tes4, present = lv.validate_light_header(path, (_k0 := expected['records']), [*order, *(m for m in expected['masters'] if cfnin(m, cfs(order)) and m.startswith(MOD_NAME) and not cfeq(m, pn))], 'conflict patch',
        allow_new_records=(allow_new := bool(g0(expected, 'synthetic_records'))))
    _b(cfl((tm := tes4['masters'])) != cfl(expected['masters']), ' masters differ from the plan')
    with _X74(path) as f:
        records = _walk_plugin(f, tes4['start'], fsz(path), tm, pn, owner_type)
    index_of = {cf(m): i for i, m in enumerate(tm)}

    def fid(k):
        return index_of[k[0]] << 24 | k[1]
    keys = []
    world_ids = []
    reader = Reader(meta, roots=roots, tables=tables) if (sources := (expected.get('sources') if meta is not None else None)) else None
    try:
        for kind, form_id, raw, chain in records:
            _b(_X508(raw) & COMPRESSED, ' record is compressed')
            keys.append((key := resolve(form_id, tm, pn))[:2])
            body = raw[24:]
            if kind == b'WRLD':
                _b(chain != [(0, b'WRLD')], ': WRLD record outside the WRLD group')
                world_ids.append(form_id)
            elif kind == b'CELL':
                if _sub((subs := list(iter_subrecords(body))), b'DATA', b'\x00')[0] & 1:
                    b, s = _block_labels(form_id)
                    want = [(0, b'CELL'), (2, _pk('<I', b)), (3, _pk('<I', s))]
                elif _X608(xclc := _sub(subs, b'XCLC', b'')) and world_ids:
                    b, s = exterior_labels(_upf('<ii', xclc))
                    want = [(0, b'WRLD'), (1, _pk('<I', world_ids[-1])), (4, b), (5, s)]
                else:
                    _b(True, ': exterior cell without a grid or a world')
                _b(chain != want, f': CELL {form_id:08X} is in the wrong group')
            elif kind == b'LAND':
                _b(_X522(chain) != _jl('[0,1,4,5,6,9]') or sub2(chain, 4, 1) != sub2(chain, 5, 1),
                    f': LAND {form_id:08X} is not below its cell')
            else:
                _b(chain != [(0, kind)], ': %s record in the wrong group' % dec_u(kind))
            if kind not in LVL_TYPES:
                rtype = dec_u(kind)
                parts = [(ts, decode_sub(rtype, ts, p, tm, pn, owner_type)) for t, p in iter_subrecords(body) for ts in (dec_l(t),)]
                _b(b''.join(pack_subrecord(t, encode_parts(p, fid)) for t, p in parts) != body,
                    ' record {} {:08X} is not byte-identical on re-parse'.format(rtype, form_id))
                if sources:
                    _b((src := sources.get((rk := (*key[:2], kind)))) is None, ' record {} {:08X} has no recorded source'.format(rtype, form_id))
                    srec = reader.record(src['plugin'], rk)
                    skip = set(src['changed'])
                    _b([x for x in parts if _X524(x, skip)] != [x for x in _decode_all({**srec,
                        'subs': _X599(srec['subs'], b'OFST')}, owner_type) if _X524(x, skip)],
                        ' record {} {:08X} differs from its source {} outside the forwarded groups'.format(rtype, form_id, src['plugin']))
    finally:
        if reader:
            reader.close()
    _b(lne(keys, _k0) or vne(tes4, 'records', _k0), ' record count {}/{} differs from the plan ({})'.format(len(keys), tes4['records'], _k0))
    _b(sorted(keys) != expected['keys'], ' record set differs from the plan')
    _b(any(_X524(k, present) and not (allow_new and _X149(k, cf(pn))) for k in keys),
        ' overrides a record of a plugin outside the load order')
    return {'records': len(keys), 'masters': tm}

def _own_records(path):
    with open(path, 'rb') as f:
        cnt = _X311(tes4 := read_tes4(f, (size := os.fstat(f.fileno()).st_size)))
        yield from ((f, pos, kind, flags, fid & 16777215, end) for pos, kind, flags, fid, end, _d in iter_records(f, size, tes4['start'])
            if fid and fid >> 24 == cnt)

def type_lookup(meta):
    cache = {}
    full = set()

    def owner_type(key):
        if (origin := key[0]) not in cache:
            item = meta.get(origin)
            cache[origin] = {obj: dec_u(kind) for orig, obj, kind in gseq(item, 'recs') if orig == origin} if item is not None else {}
        if (hit := vget(cache, origin, key[1])) is None and origin not in full and ((item := meta.get(origin)) is not None):
            full.add(origin)
            for _f, _p, kind, _fl, obj, _e in _own_records(item['path']):
                cache[origin].setdefault(obj, dec_u(kind))
            hit = vget(cache, origin, key[1])
        return hit
    return owner_type
VMAD_FIXES_FILE = REPO_ROOT / 'config/vmad-fixes.json'
VMAD_FIXES_SCHEMA = 'modops.vmad-fixes.v1'

def _int_field(value, what):
    try:
        n = i16(value) if is_text(value) else int(value)
    except _E_TV:
        raise ValueError('vmad-fixes: {} is not a number: {!r}'.format(what, value))
    ban(not 0 < n <= 16777215, 'vmad-fixes: {} is out of range: {!r}'.format(what, value))
    return n

def load_vmad_fixes(path=None):
    if nisf((path := (Path(path) if path else VMAD_FIXES_FILE))):
        return []
    ban(ndict((data := read_json(path))) or _X504(data, VMAD_FIXES_SCHEMA) or nlist(data.get('fixes')), 'vmad-fixes: wrong schema')
    out = []
    seen = set()

    def _tf(row, key, what):
        ban(ntext((val := row.get(key))) or not (val and val.isascii()), 'vmad-fixes: {}.{} must be a non-empty ASCII string'.format(what, key))
        return val
    for row in data['fixes']:
        ban(ndict(row), 'vmad-fixes: a fix is not an object')
        ban((fid := _tf(row, 'id', 'fix')) in seen, f'vmad-fixes: duplicate id {fid}')
        seen |= {fid}
        rtype = _tf(row, 'type', (what := f'fix {fid}'))
        ban(lne(rtype, 4) or rtype in FIX_REFUSED_TYPES, 'vmad-fixes: {} record type {} is not supported'.format(what, rtype))
        ban(not (is_list((rp := row.get('properties'))) and rp), 'vmad-fixes: %s has no properties' % what)
        props = []
        names = set()
        for prop in rp:
            ban(ndict(prop) or gne(prop, 'type', 'Object') or ndict((t := prop.get('target'))),
                'vmad-fixes: %s has a property that is not an Object with a target' % what)
            ban((cn := cf((name := _tf(prop, 'name', what)))) in names, 'vmad-fixes: {} repeats property {}'.format(what, name))
            names |= {cn}
            ap_d(props, 'name type target', name, 'Object', mkd('plugin object_id type edid', _tf(t, 'plugin', (tw := '{} {}.target'.format(what, name))),
                _int_field(t.get('object_id'), f'{tw}.object_id'), _tf(t, 'type', tw), _tf(t, 'edid', tw)))
        ap_d(out, 'id plugin type object_id script properties', fid, _tf(row, 'plugin', what), rtype, _int_field(row.get('object_id'),
            f'{what}.object_id'), _tf(row, 'script', what), props)
    return out

def vmad_add_object_properties(parts, script, props, rtype='?'):
    raw = bytearray()
    marks = {}
    for part in parts:
        if is_by(part):
            raw += part
        else:
            marks[len(raw)] = part.key
            raw += b'\x00\x00\x00\x00'
    fmt, scripts = vmad_parse(bytes(raw), rtype)
    _sk(_X92(found := [s for s in scripts if cfeq(s['name'], cf(script))]), 'VMAD_SCRIPT_ABSENT' if not found else 'VMAD_SCRIPT_AMBIGUOUS')
    entry = found[0]
    added = []
    present = []
    new = bytearray()
    new_marks = {}
    for name, key in props:
        if (have := vget(entry, 'props', cf(name))) is not None:
            _sk(not (_X633(have) and veq(have, 2, -1) and geq(marks, have[1], key)), f'VMAD_PROPERTY_EXISTS_DIFFERENT {name}')
            present.append(name)
        else:
            new += _pk('<H', len((data := name.encode('latin-1')))) + data + bytes(_QT111) + (b'' if fmt == 1 else _pk('<Hh', 0, -1))
            new_marks[len(new)] = key
            new += b'\x00\x00\x00\x00' + (_pk('<hH', -1, 0) if fmt == 1 else b'')
            added.append(name)
    if not added:
        return (parts, added, present)
    _sk((nc := entry['count'] + len(added)) > 65535, 'VMAD_TOO_MANY_PROPERTIES')
    out = bytes(raw[:(ca := entry['count_at'])] + _pk('<H', nc) + raw[ca + 2:(ins := entry['end'])] + new + raw[ins:])
    rebuilt = []
    cursor = 0
    for at in sorted((final := {**{at if at < ins else at + len(new): k for at, k in marks.items()}, **{ins + at: k for at, k in new_marks.items()}})):
        if at > cursor:
            rebuilt.append(out[cursor:at])
        rebuilt.append(F(final[at]))
        cursor = at + 4
    return (rebuilt + [out[cursor:]] if lgt(out, cursor) else rebuilt, added, present)

def target_edids(meta, plugin, ids):
    out = {}
    for f, pos, _k, flags, obj, end in _own_records(sub2(meta, plugin, 'path')):
        if obj in ids:
            f.seek(pos + 24)
            raw = f.read(end - pos - 24)
            if (edid := nx((dec_l(p.rstrip(b'\x00')) for _t, p in iter_subrecords(decompress_record(raw) if flags & COMPRESSED else raw,
                wanted={b'EDID'})))) is not None:
                out[obj] = edid
    return out

def apply_vmad_fixes(fixes, items, reader, meta, positions, generated, owner_type, edid_of=None):
    rows = []
    skipped = []
    for fix in fixes:
        ft = fix['type']
        rows.append((row := mkd('id record status reason added present', fix['id'],
            (label := f"{ft} {_X223(fix)}:{fix['object_id']:06X}"), FIX_INACTIVE, '', [], [])))
        if (pk := _X223(fix)) not in positions:
            row['reason'] = 'PLUGIN_NOT_ACTIVE'
        else:
            try:
                _sk((rk := (pk, fix['object_id'], ft.encode('latin-1'))) == PLAYER or rk not in sub2(meta, pk, 'recs'),
                    'VMAD_FIX_PLAYER_REFUSED' if rk == PLAYER else 'VMAD_FIX_RECORD_ABSENT')
                targets = []
                for prop in fix['properties']:
                    _sk(_X524(tk := (_X223(tgt := prop['target']), tgt['object_id']), positions),
                        f"VMAD_FIX_TARGET_PLUGIN_NOT_ACTIVE {tgt['plugin']}")
                    _sk(owner_type(tk) != tgt['type'], f"VMAD_FIX_TARGET_NOT_FOUND {(pn := prop['name'])}")
                    _sk(cfne((edid_of(tk) if edid_of else target_edids(meta, tk[0], {tk[1]}).get(tk[1])) or '', cfk(tgt, 'edid')),
                        f'VMAD_FIX_TARGET_EDID_MISMATCH {pn}')
                    ap(targets, pn, tk)
                if (item := _find_rec(items, rk)) is None:
                    _sk(not (real := excl((holders := sk((k for k in positions if rk in sub2(meta, k, 'recs')), positions.get)), generated)),
                        'VMAD_FIX_NO_WINNER')
                    winner = real[-1]
                    _sk((rec := reader.record((base_pk := max(gens, key=positions.get) if (gens := [g for g in holders if g in generated
                        and vgt(positions, g, positions[winner]) and _X304(g)]) else winner), rk))['flags'] & DELETED, 'WINNER_DELETED')
                    subs = _decode_all(rec, owner_type)
                else:
                    base_pk = item['source']
                    rec = None
                    subs = item['subs']
                _sk(_X92(where := [i for i, (t, _p) in enumerate(subs) if t == 'VMAD']), 'VMAD_ABSENT' if not where else 'VMAD_REPEATED')
                parts, row['added'], row['present'] = vmad_add_object_properties(sub2(subs, (wi := where[0]), 1), fix['script'], targets, ft)
                if nv(row, 'added'):
                    row['status'] = FIX_PRESENT
                else:
                    subs = [('VMAD', parts) if idx == wi else s for idx, s in enumerate(subs)]
                    if item is None:
                        ap(items, 'rec', (item := _rec_item(rk, ft, rec, subs, [], [], winner, False, base_pk, ['VMAD'])))
                    else:
                        upd_k(item, 'subs unchanged changed', subs, False, sorted(set(item['changed']) | {'VMAD'}))
                    vapp(item, 'applied', mkd('group loser class tags', f'{ft}.VMAD', base_pk, _con_VMAD_FIX, []))
                    row['status'] = FIX_APPLIED
            except _EL1 as exc:
                upd_k(row, 'status reason', FIX_SKIPPED, _exc_rsn(exc))
                ap_d(skipped, 'record winner reason', label, sub2(meta, pk, 'name'), f"VMAD_FIX {row['reason']}")
    return (rows, skipped)

def run(order, visible, generated, tagger, *, meta=None, vmad_fixes=None, split_over_255=True, jaccard=False):
    meta, positions = gv((analysis := analyse(order, visible, generated, tagger, meta=meta)), 'meta positions')
    owner_type = type_lookup(meta)
    for item in meta.values():
        item['masters_set'] = frozenset(map(cf, item['masters']))
    items = []
    skipped = []
    reasons = _Cnt()
    applied_rows = _Cnt()
    notes = []
    no_change = []
    with Reader(meta, roots=_vfs_roots(tagger)) as reader:
        worlds = Worlds(meta, positions, reader, owner_type)
        for plan in analysis['plans']:
            if vnin((rk := plan['rk']), 2, LVL_TYPES):
                lbl = _rlbl((rtype := vdec(rk, 2)), rk)
                if rtype not in LAYOUT and nany(forwardable(rtype, f['sub']) for f in plan['forwards']):
                    reasons[(rsn := f'NO_WHITELISTED_GROUP:{rtype}')] += 1
                    ap_d(skipped, 'record winner reason class', lbl, sub2(meta, plan['winner'], 'name'), rsn, _con_KEPT)
                    continue
                try:
                    built = build_record(plan, reader, meta, owner_type, positions, worlds)
                except _EL1 as exc:
                    rsn = _exc_rsn(exc)
                    if isinstance(exc, Skip):
                        reasons[rsn] += 1
                    ap_d(skipped, 'record winner reason', lbl, sub2(meta, plan['winner'], 'name'), rsn)
                    continue
                notes += ({'record': lbl, **n} for n in built['notes'])
                if built['unchanged']:
                    reasons['NO_CHANGE'] += 1
                    no_change.append(lbl)
                else:
                    ap(items, 'rec', built)
                    applied_rows.update(plki(built['applied'], 'class'))
        taken, hide, world = worldfit.check(meta, [p for p in positions if p not in generated and _X304(p)], analysis['masters'])
        add_landscape(taken, items, reader, meta, owner_type, positions, generated, worlds, skipped)
        applied_rows[_con_FORWARD_A] += len(taken)
        fix_rows, fix_skipped = apply_vmad_fixes(load_vmad_fixes() if vmad_fixes is None else vmad_fixes, items, reader, meta, positions, generated,
            owner_type)
    applied_fix = plk_veq(fix_rows, 'record', 'status', FIX_APPLIED)
    if (dec := sum(r in no_change for r in applied_fix)):
        reasons['NO_CHANGE'] -= dec
    applied_rows[_con_VMAD_FIX] += len(applied_fix)
    lvl, lvl_skipped, lvl_tagged = leveled_rows(analysis['plans'], (t11 := lv.analyse(order, visible, exclude=(OUTPUT_NAME,),
        split_over_255=split_over_255)), meta, positions, split_over_255=split_over_255)
    items += (('lvl', row) for row in lvl)
    if (fwd_w := {i['rk'][:2]: i for k, i in items if k == 'rec' and veq(i, 'type', 'WRLD')}):
        for k, i in items:
            if k == 'rec' and (w := i.get('world')) and vin(w, 'key', fwd_w):
                i['world'] = {**w, 'built': fwd_w[w['key']]}
    parts, dropped = partition(items, order, visible, max_masters=250 if jaccard else MAX_MASTERS, jaccard=jaccard)
    skipped += fix_skipped + [pick_k(s, _jl('["record","winner","reason"]')) for s in t11['skipped']] + lvl_skipped + dropped
    hidden, shown = shown_again(meta, positions, analysis['masters'], generated)
    return mkd('analysis items parts skipped skip_reasons no_change group_notes world hidden shown_again applied_rows vmad_fixes owner_type string_tables leveled t11', analysis, items, parts, skipped, {**reasons}, excl(no_change, applied_fix), notes, world, hidden + hide, shown, {**applied_rows}, fix_rows, owner_type, {**reader.tables}, mkd('t11_records t11_entries records tag_driven_records entries', vl(t11, 'plan'), sum_p(t11['plan'], 'added'), len(lvl), lvl_tagged, sum((vl(r, 'entries') for r in lvl))), t11)

def summarize(result):
    a, it = gv(result, 'analysis items')
    open_rows = [{why for cls, why, _s in r['reasons'] if cls == R.NEEDS_PATCH} for r in a['records']]
    return mkd('unpatched world references_hidden_again conflict_records classes classes_sum invariant_ok written written_by_type forwarded_rows_applied leveled plugins skipped skip_reasons errors', {'one_sided': sum(('A_GROUP_NOT_WHITELISTED' in w for w in open_rows)), 'both_changed': sum((bool(w) and 'A_GROUP_NOT_WHITELISTED' not in w for w in open_rows)), 'references_shown_again': g0(result, 'shown_again')}, result.get('world'), len(gt(result, 'hidden')), *gv(a, 'conflict_records classes classes_sum invariant_ok'), len(it), {**_Cnt((i['type'] for _k, i in it))}, {**_Cnt((r['class'] for k, i in it if k == 'rec' for r in i['applied']))}, result['leveled'], vl(result, 'parts'), vl(result, 'skipped'), dict(_Cnt((r.split(' ')[0] if nsw((r := s['reason']), 'UNKNOWN_LAYOUT') else r for s in result['skipped'])).most_common(40)), a['errors'][:20])

def rules_digest():
    import modops_rules
    return sha256_bytes(enc_u(_jdumps(mkd('version leveled whitelist facts tag_data layout order sorted families singles one_sided ctda vats lvl_forward_a vmad_fixes code', VERSION, lv.VERSION, R.WHITELIST_TAGS, B.TAG_FACTS, B._TAG_DATA, LAYOUT, ORDER, SORTED_ARRAYS, FAMILIES, SINGLE_SUBS, ATOMS, CTDA_FUNCTIONS, VATS_FORMID_PARAMS, LVL_FORWARD_A, load_vmad_fixes(), modops_rules.code_files(['modops_conflict_patch'])), sort_keys=True, default=lambda o: sorted(o) if isinstance(o, _T_SF) else str(o))))

def string_files(plugin_path):
    stem = stcf(plugin_path) + '_'
    try:
        return sorted((f for folder in Path(plugin_path).parent.iterdir() if cfeq(folder.name, 'strings')
            and isd(folder) for f in folder.iterdir() if cf_start(f.stem, stem) and cfin(f.suffix, _QT965)))
    except OSError:
        return []
MASTERLIST_STALE_DAYS = 180

def masterlist_pin_info(pin, today=None):
    info = mkd('commit sha256 pinned age_days stale', pin.get('commit'), _X20(pin), pin.get('pinned'), None, False)
    try:
        upd_k(info, 'age_days stale', (days := ((today or _date_cls.today()) - _date_cls.fromisoformat(gs_s(pin, 'pinned'))).days),
            days > MASTERLIST_STALE_DAYS)
    except ValueError:
        pass
    return info

def fingerprint(order, visible, masterlist_sha=None, switch=True, cache=None, exclusions=None, tags=None, roots=()):
    rows = []
    used = set()
    tag_rows = []

    def _add(p, nm):
        used.add((key := str(p)))
        if cache is not None:
            chg = mft_change_time_ns(p)
            if is_list((old := cache.get(key))) and _X471(old) and vne(old, 3, chg):
                cache.pop(key, None)
        ap(rows, [nm, stat_sha256(p, cache)])
        if cache is not None and is_list((row := cache.get(key))):
            row[3:4] = [chg]
    ex = smap(cf, exclusions or ())
    excl_set = set((excluded_active := [key for name in order if (key := cf(name)) in ex and key in visible]))
    ref_excl = set()
    str_idx = _build_str_idx(uniq([*vfs_roots, *(_X319(it).parent for it in visible.values())])) if (vfs_roots := uniq(map(Path,
        roots))) else None
    for name in order:
        if (item := visible.get((key := cf(name)))) is not None and _X304(key) and key not in ex:
            _add((p := _X319(item)), name)
            if excl_set:
                try:
                    with _X74(p) as f:
                        ref_excl |= cfs(read_tes4(f, fsz(p))['masters']) & excl_set
                except _E_OVS:
                    pass
            if tags is not None:
                tag_rows.append([key, sorted(tags(key))])
            if str_idx is not None:
                st = StringTables(p, vfs_roots, index=str_idx)
                if not [_add(tf, '{}/{}/{}'.format(name, k, tf.name)) for k in _QT0 if (tf := st._find(k)) is not None]:
                    for bp in st._bsas()[:1]:
                        _add(bp, '{}/bsa/{}'.format(name, bp.name))
            else:
                for table in string_files(p):
                    _add(table, '{}/{}'.format(name, table.name))
    if cache is not None:
        for stale in excl(cache, used):
            del cache[stale]
    return _h256(enc_u(jdump({'rules': rules_digest(), 'masterlist': masterlist_sha, 'scale': bool(switch), 'plugins': rows, 'exclusions': sorted(ex),
        **({'excluded_active': excluded_active} if (excl_stats := [[k, st_m.st_size, st_m.st_mtime_ns] if (st_m := try_or(_X319(visible[k]).stat,
        None, OSError)) else [k, None, None] for k in excluded_active if k in ref_excl]) else {}), 'excluded_masters': excl_stats,
        'tags': tag_rows}))).hexdigest()
_EL1 = (KeyError, OSError, PluginError, Skip, ValueError, _serr, _zerr)
