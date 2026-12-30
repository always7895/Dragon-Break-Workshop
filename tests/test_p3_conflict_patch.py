import collections, datetime, hashlib, json, os, struct, tempfile, unittest, zlib
from pathlib import Path
from unittest import TestCase as TC, mock
from fixture import FakeMO2, ROOT, put, pn, po, rbytes, rjson, rtxt, wjson, md, ae, af, ain, at
import fixture, modops, modops_bashtags as bt, modops_conflict_patch as cp
import modops_conflict_rules as R, modops_conflicts as conflicts, modops_faceforward as ff
import modops_leveled as lv, modops_translate as tr
from modops_bashtags import UNKNOWN
from modops_conflicts import iter_records, read_tes4
from _helpers import group, plugin_bytes, record, strings_file, sub, z
_jl, _sp, _upf = json.loads, struct.pack, struct.unpack_from
SKY = 'Skyrim.esm'
BASE_FORM = 2048
EXTRA = 'Extra.esp'
FID = 16779776
_AB = ['A.esp', 'B.esp']
_BA = ['ModB', 'ModA']

def _at(d, p):
    for k in p.split('.'):
        d = d[int(k)] if isinstance(d, (list, tuple)) else k[:-1] in d if k.endswith('!') else d.get(k[:-1]) if k.endswith('?') else d[k]
    return d

def _pk(d, ks):
    return [_at(d, k) for k in ks.split()]

def _ck(d, ks, exp):
    ae(_jl(exp) if isinstance(exp, str) else list(exp), _pk(d, ks))

def lvlo(level, form_id, count=1):
    return sub('LVLO', _sp('<HHIHBB', level, 0, form_id, count, 0, 0))

def lvli(form_id, entries, chance=0, flags=0, lvlg=None, edid='TestList'):
    subs = [sub('EDID', z(edid)), sub('LVLD', bytes([chance])), sub('LVLF', b'\x01'),
            *([sub('LVLG', _sp('<I', lvlg))] if lvlg is not None else [])]
    return record('LVLI', form_id, [*subs, sub('LLCT', bytes([len(entries)])), *(lvlo(*e) for e in entries)], flags=flags)

def plugin(records, masters=()):
    return plugin_bytes([group('LVLI', b''.join(records))], masters=masters)

class Env(FakeMO2):

    def mod(self, name, plugins):
        for file, data in plugins.items():
            put(self.mp(name) / file, data)

    def game_plugin(self, name, data):
        put(self.game / 'Data' / name, data)

    def profile(self, mods_high_first, plugins):
        for fn, body in (('modlist.txt', '# header\n' + ''.join(f'+{m}\n' for m in mods_high_first)),
                         ('plugins.txt', '# header\n' + ''.join(f'*{p}\n' for p in plugins)),
                         ('loadorder.txt', ''.join(f'{p}\n' for p in plugins))):
            put(self.pf(fn), body)

    def plan(self, mods_high_first, plugins):
        self.profile(mods_high_first, plugins)
        visible = conflicts.plugin_paths(self.mo2, self.game, conflicts.ordered_mods(self.ctx.profile_dir))
        order = conflicts.effective_load_order([SKY, *plugins], visible)
        return (lv.analyse(order, visible), order, visible)

    def two_mods(self, base, a_entries, b_entries, a_masters=(SKY,), b_masters=(SKY,), **kw):
        self.game_plugin(SKY, plugin([lvli(BASE_FORM, base)]))
        self.mod('ModA', {'A.esp': plugin([lvli(BASE_FORM, a_entries)], a_masters)})
        self.mod('ModB', {'B.esp': plugin([lvli(BASE_FORM, b_entries, **kw)], b_masters)})

class LeveledListTests(Env, TC):

    def written(self, plan, order, visible):
        data, info = cp.build_plugin([('lvl', r) for r in plan], order, visible)
        put((out := self.base / 'merge.esp'), data)
        cp.validate_plugin(out, info, order, visible)
        return (data, info, lv.read_lists(out)['lists'])

    def test_merge_caps_remapping_semantics_and_fingerprints(self):
        p2 = lambda: self.plan(_BA, _AB)
        p3 = lambda: self.plan(['ModC', *_BA], [*_AB, 'C.esp'])
        ma = lambda m, f, r, ms=(SKY,): self.mod(m, {f: plugin([lvli(BASE_FORM, r)], ms)})
        E = lambda *xs: [(1, x, 1) if isinstance(x, int) else tuple(x) for x in xs]
        sky = E(2304)
        self.two_mods(sky, sky + E((2, 2305, 1)), sky + E((3, 2306, 2)), chance=25)
        res, order, visible = p2()
        _, info, lists = self.written(res['plan'], order, visible)
        rec = lists['skyrim.esm', BASE_FORM]
        ae(((1, 'B.esp', {'A.esp': 1}), [(('skyrim.esm', 2304), 1, 1), (('skyrim.esm', 2305), 2, 1), (('skyrim.esm', 2306), 3, 2)],
            bytes([25]), [SKY]), ((len(res['plan']), res['plan'][0]['winner'], res['plan'][0]['added_by']),
            [tuple(e[:3]) for e in rec['entries']], dict(rec['subs'])[b'LVLD'], info['masters']))
        self.two_mods((sky2 := E(2304, 2305)), E(2304, 2306), sky2 + E(2307))
        ae({2304, 2305, 2306, 2307}, {e[0][1] for e in p2()[0]['plan'][0]['entries']})
        self.two_mods(sky, sky + E((2, 2305, 1)), sky + E((2, 2305, 1)))
        ae(([], []), (p2()[0]['plan'], self.plan(['ModA'], ['A.esp'])[0]['plan']))
        sky250 = [(1, 4096 + i, 1) for i in range(250)]
        self.two_mods(sky250, sky250 + [(1, 8192 + i, 1) for i in range(4)], sky250 + [(1, 12288 + i, 1) for i in range(4)])
        over = p2()[0]
        at((over['plan'], len(over['skipped'])) == ([], 1) and '258 entries' in over['skipped'][0]['reason'])
        self.two_mods(sky250, sky250 + [(1, 8192 + i, 1) for i in range(2)], sky250 + [(1, 12288 + i, 1) for i in range(3)])
        exact, o255, v255 = p2()
        ae((255, 1), (len(exact['plan'][0]['entries']), len(self.written(exact['plan'], o255, v255)[2])))
        self.game_plugin(SKY, plugin([lvli(BASE_FORM, sky)]))
        self.mod('Extra', {EXTRA: plugin([lvli(2560, [])], [SKY])})
        ma('ModA', 'A.esp', E(2304, (4, FID, 3)), [SKY, EXTRA])
        ma('ModB', 'B.esp', E(2304, (2, 2305, 1)))
        rm, orm, vrm = self.plan([*_BA, 'Extra'], [EXTRA, *_AB])
        drm, irm, lrm = self.written(rm['plan'], orm, vrm)
        at(irm['masters'] == [SKY, EXTRA] and _sp('<HHIHBB', 4, 0, FID, 3, 0, 0) in drm[drm.index(b'LVLI'):]
           and (('extra.esp', 2560), 4, 3) in [tuple(e[:3]) for e in lrm['skyrim.esm', BASE_FORM]['entries']])
        comp = record('LVLI', BASE_FORM, [sub('EDID', z('L')), sub('LVLD', b'\x00'), sub('LLCT', b'\x01'), lvlo(1, 2304)], compress=True)
        ma('ModA', 'A.esp', sky + E((2, 2305, 1)))
        self.mod('ModB', {'B.esp': plugin_bytes([group('LVLI', comp)], masters=[SKY])})
        rc_p, oc, vc = p2()
        fl_c, fid_c = _upf('<II', (drc := self.written(rc_p['plan'], oc, vc)[0])[drc.index(b'GRUP') + 24:], 8)
        ae((0, BASE_FORM), (fl_c & 262144, fid_c))
        ma('ModB', 'B.esp', sky, [SKY, 'A.esp'])
        ma('ModC', 'C.esp', sky + E((3, 2306, 1)))
        ae([], p3()[0]['plan'])
        ma('ModB', 'B.esp', sky)
        ain(2305, {e[0][1] for e in p3()[0]['plan'][0]['entries']})
        self.two_mods(sky, E((3, 2304, 1), (2, 2305, 1)), sky + E((2, 2306, 1)))
        at((('skyrim.esm', 2304), 3, 1) not in (rel := [tuple(e[:3]) for e in p2()[0]['plan'][0]['entries']])
           and (('skyrim.esm', 2305), 2, 1) in rel)
        self.two_mods((s5 := E((5, 2304, 1), 2305, 2306)), s5 + E((3, 2307, 1), 2308), s5)
        ents = p2()[0]['plan'][0]['entries']
        ae((_jl('[1,1,1,3,5]'), _jl('[2305,2306,2308]')), ([e[1] for e in ents], [e[0][1] for e in ents[:3]]))
        self.game_plugin(SKY, plugin([lvli(BASE_FORM, sky)]))
        odd = _sp('<HHIHBB', 2, 4660, 2305, 1, 86, 120)
        lv_mod = lambda *ss: self.mod('ModA', {'A.esp': plugin_bytes([group('LVLI', record('LVLI', BASE_FORM,
            [sub('EDID', z('L')), sub('LLCT', b' '), lvlo(1, 2304), *ss]))], masters=[SKY])})
        lv_mod(sub('LVLO', odd))
        ma('ModB', 'B.esp', sky)
        rp, op, vp = p2()
        ain(odd, self.written(rp['plan'], op, vp)[0])
        lv_mod(lvlo(2, 2305), sub('COED', u32(2304, 0, 0)))
        ma('ModB', 'B.esp', sky + E((3, 2306, 1)))
        at((rcoed := p2()[0])['plan'] == [] and 'COED' in rcoed['skipped'][0]['reason'])
        self.mod('ModA', {'A.esp': plugin_bytes([group('LVLN', record('LVLN', 2048, [sub('EDID', z('N')), sub('MODS', bytes(8))]))], masters=[SKY])})
        at(lv.read_lists(self.mp('ModA/A.esp'))['lists']['skyrim.esm', 2048]['problems'])
        self.two_mods(sky, sky + E((2, 2305, 1)), sky + E((3, 2306, 1)))
        _, ofp, vfp = p2()
        fp1 = cp.fingerprint(ofp, vfp)
        vfp['a.esp']['path'].write_bytes(vfp['a.esp']['path'].read_bytes().replace(u32(2305), u32(2307)))
        fp2 = cp.fingerprint(ofp, vfp, cache=(cache := _jl('{"X:/gone.esp":[1,2,"abc"]}')))
        at(fp1 != fp2 and (cp.fingerprint(ofp, vfp, cache=cache), 'X:/gone.esp' in cache, len(cache)) == (fp2, False, 3))
        self.two_mods(sky, sky + E((2, 2305, 1)), sky)
        ma('Gen', 'ModOps - Face Forward.esp', sky + E((4, 2309, 1)))
        ae((1, 'B.esp'), (len((rg := self.plan(['Gen', *_BA], [*_AB, 'ModOps - Face Forward.esp'])[0])['plan']), rg['plan'][0]['winner']))

    def test_generate_idempotence_retire_and_ownership(self):
        _pf, _cx = self.pf, self.ctx
        self.two_mods((sky := [(1, 2304, 1)]), sky + [(2, 2305, 1)], sky + [(3, 2306, 1)])
        self.profile(_BA, _AB)
        folder = self.mp(cp.MOD_NAME)
        target = folder / cp.OUTPUT_NAME

        def rm():
            with pn(modops, 'BASE_MASTERS', (SKY,)):
                return modops.generate_conflict_patch(_cx)
        md(folder)
        put(folder / 'other.esp', b'x')
        with self.assertRaises(modops.ModopsError):
            rm()
        (folder / 'other.esp').unlink()
        folder.rmdir()
        ae(('GENERATED', True, '*' + cp.OUTPUT_NAME, cp.OUTPUT_NAME, '+' + cp.MOD_NAME, []), (rm()['status'], target.is_file(),
            rtxt(_pf('plugins.txt')).splitlines()[-1], rtxt(_pf('loadorder.txt')).splitlines()[-1], rtxt(_pf('modlist.txt')).splitlines()[1],
            conflicts.generator_ownership_problems(self.mo2, conflicts.ordered_mods(_cx.profile_dir))))
        ain(cp.MOD_NAME, conflicts.generator_owners(self.mo2 / 'mods')[cp.OUTPUT_NAME.casefold()])
        before = rbytes(target)
        with po(cp, 'run', se=AssertionError('must not rerun')):
            ae(('CURRENT', before), (rm()['status'], rbytes(target)))
        names = _jl('["ModOps - CHT Fill.esp","ModOps - Face Forward.esp","ModOps - CHT Lstring Repair.esp"]')
        for n in names:
            self.mod(n[:-4], {n: plugin([])})
        put(_pf('plugins.txt'), rtxt(_pf('plugins.txt')) + ''.join(f'*{n}\n' for n in names))
        put(_pf('modlist.txt'), rtxt(_pf('modlist.txt')) + ''.join(f'+{n[:-4]}\n' for n in names))
        with po(cp, 'run', se=AssertionError('must not rerun')):
            ae('CURRENT', rm()['status'])
        self.mod('ModC', {'C.esp': plugin([lvli(BASE_FORM, [(1, 2304, 1), (5, 2307, 1)])], [SKY])})
        self.profile(['ModC', *_BA], [*_AB, 'C.esp'])
        ae(('GENERATED', {2304, 2305, 2306, 2307}), (rm()['status'],
            {e[0][1] for e in lv.read_lists(target)['lists']['skyrim.esm', BASE_FORM]['entries']}))
        put(_cx.catalogue, '{"entries": [], "scale": {"conflict_patch": false}}')
        ae(('DISABLED', False, False), (rm()['status'], folder.exists(), cp.OUTPUT_NAME in rtxt(_pf('plugins.txt'))))
        with po(modops, 'generate_conflict_patch', se=ValueError('boom')):
            ae('FAILED', modops.go_conflict_patch(_cx)['status'])

u32 = lambda *values: _sp('<%dI' % len(values), *values)
edid = lambda text: sub('EDID', z(text))
group_of = lambda kind, records: group(kind, b''.join(records))
t12_conflict_patch_plugin = lambda groups, masters=(SKY,): plugin_bytes(groups, masters=masters)

def armo(form_id, name, keywords=(), extra=()):
    subs = [edid(name), sub('OBND', bytes(12))]
    if keywords:
        subs += [sub('KSIZ', u32(len(keywords))), sub('KWDA', u32(*keywords))]
    return record('ARMO', form_id, subs + list(extra))

def npc(form_id, name, items=(), spells=(), packages=(), factions=(), coed=None, template=None, acbs=None):
    subs = [edid(name), sub('ACBS', acbs if acbs is not None else bytes(24))]
    if template:
        subs.append(sub('TPLT', u32(template)))
    subs += [sub('SNAM', _sp('<IB3x', fid, rank)) for fid, rank in factions]
    if spells:
        subs += [sub('SPCT', u32(len(spells))), *(sub('SPLO', u32(s)) for s in spells)]
    subs += [sub('PKID', u32(p)) for p in packages]
    if items:
        subs.append(sub('COCT', u32(len(items))))
        for at_i, (fid, count) in enumerate(items):
            subs.append(sub('CNTO', u32(fid, count)))
            if coed and at_i == len(items) - 1:
                subs.append(sub('COED', u32(coed[0], coed[1], 0)))
    return record('NPC_', form_id, subs)

otft = lambda form_id, name, items: record('OTFT', form_id, [edid(name), sub('INAM', u32(*items))])
cell = lambda form_id, name, interior=True, **fields: record('CELL', form_id,
    [edid(name), sub('DATA', bytes([1 if interior else 0, 0])), *(sub(t, p) for t, p in fields.items())])

def cell_group(records):
    blocks = {}
    for fid, data in records:
        blocks.setdefault((fid & 16777215) % 10, {}).setdefault((fid & 16777215) // 10 % 10, []).append(data)
    return group('CELL', b''.join(group(u32(b), b''.join(group(u32(s), b''.join(d), 3) for s, d in sorted(subs.items())), 2)
        for b, subs in sorted(blocks.items())))

class T12ConflictPatchEnv(Env):

    def setUp(self):
        super().setUp()
        self.tags = {}

    def execute(self, mods_high_first, plugins, tags=None, generated=()):
        self.profile(mods_high_first, plugins)
        vis = conflicts.plugin_paths(self.mo2, self.game, conflicts.ordered_mods(self.ctx.profile_dir))
        order = conflicts.effective_load_order([SKY, *plugins], vis)
        wanted = {k.casefold(): frozenset(v) for k, v in (tags or {}).items()}
        return (cp.run(order, vis, {g.casefold() for g in generated}, lambda k: wanted.get(k, frozenset())), order, vis)

    def written(self, result, order, visible, number=0):
        data, info = cp.build_plugin(result['parts'][number], order, visible, number + 1)
        put((path := self.base / info['name']), data)
        cp.validate_plugin(path, info, order, visible, cp.type_lookup(result['analysis']['meta']), result['analysis']['meta'])
        return (path, info, data)

    def read_back(self, path):
        found = cp.scan_plugin(path, path.name)
        meta = {'p': {'name': path.name, 'path': str(path), 'masters': found['masters'], 'recs': found['recs']}}
        owner = cp.type_lookup({'skyrim.esm': {'path': str(self.game / 'Data' / SKY)}})
        with cp.Reader(meta) as reader:
            return {rk: [(t.decode(), cp.decode_sub(rk[2].decode(), t.decode(), p, rec['masters'], path.name, owner))
                for t, p in rec['subs']] for rk in found['recs'] for rec in [reader.record('p', rk)]}

    @staticmethod
    def keys(subs, tag):
        return [p.key for t, parts in subs if t == tag for p in parts if isinstance(p, cp.F)]

    @staticmethod
    def raw(subs, tag):
        return [b''.join(p if isinstance(p, bytes) else b'?' for p in parts) for t, parts in subs if t == tag]

    def three(self, game, a, b, tags, a_masters=(SKY,), b_masters=(SKY,), extra=False):
        self.game_plugin(SKY, t12_conflict_patch_plugin(game, masters=()))
        self.mod('ModA', {'A.esp': t12_conflict_patch_plugin(a, a_masters)})
        self.mod('ModB', {'B.esp': t12_conflict_patch_plugin(b, b_masters)})
        if extra:
            self.mod('ModX', {EXTRA: t12_conflict_patch_plugin([], (SKY,))})
            return self.execute([*_BA, 'ModX'], [EXTRA, *_AB], tags)
        return self.execute(_BA, _AB, tags)

    def sky_key(self, obj):
        return ('skyrim.esm', obj)

    def back(self, res, o, v, rk):
        return self.read_back(self.written(res, o, v)[0])[rk]

ag = lambda *r: [group_of('ARMO', list(r))]
ng = lambda *r: [group_of('NPC_', list(r))]

class Forwarding(T12ConflictPatchEnv, TC):

    def test_forwarding_generated_remapping_validation_and_localized(self):
        tp = t12_conflict_patch_plugin
        ab = lambda ks, n='Base', ex=(): ag(armo(2048, n, ks, ex))
        sk = lambda *ks: [self.sky_key(k) for k in ks]
        ak, kw_a = ('skyrim.esm', 2048, b'ARMO'), {'a.esp': {'Keywords'}}
        t3 = lambda a, b, c, t=kw_a, n='Winner', ex=(): self.three(ab(a), ab(b), ab(c, n, ex), t)
        res, order, vis = t3([2304], [2304, 2305], [2304])
        path, info, _ = self.written(res, order, vis)
        ks, rw = self.keys, self.raw
        subs = self.read_back(path)[ak]
        ae(({'FORWARD_TAGGED': 1}, sk(2304, 2305), [u32(2)], [z('Winner')], [SKY]), (res['analysis']['classes'],
            ks(subs, 'KWDA'), rw(subs, 'KSIZ'), rw(subs, 'EDID'), info['masters']))
        res2, o2, v2 = t3([2304], [2304, 2305], [2304], {}, 'Base')
        an = res2['analysis']
        recs = an['records']
        at((an['classes'], [r for r in an['row_reasons'] if 'FORWARD_A' in r][0].split('|')[1], len(recs),
            dict(collections.Counter(r['class'] for r in recs)), [r['label'] for r in recs], recs[0]['forwards']) == ({'FORWARD_A': 1},
            'SINGLE_LOSER', an['conflict_records'] - len(an['errors']), an['classes'], ['ARMO skyrim.esm:000800'], len(an['plans'][0]['forwards']))
           and (res2['no_change'] == [] or all(l in {r['label'] for r in recs} for l in res2['no_change']))
           and ks(self.back(res2, o2, v2, ak), 'KWDA') == sk(2304, 2305))
        res_p, o_p, v_p = self.three(ng(npc(2064, 'N', spells=[2304])), ng(npc(2064, 'N', spells=[2304, 2305])),
                                     ng(npc(2064, 'N', spells=[2304, 2306])), {})
        subs_p = self.back(res_p, o_p, v_p, ('skyrim.esm', 2064, b'NPC_'))
        at('FORWARD_A|B_PURE_ADDITION' in res_p['analysis']['row_reasons']
           and (ks(subs_p, 'SPLO'), rw(subs_p, 'SPCT')) == (sk(2304, 2306, 2305), [u32(3)]))
        full = lambda t: [sub('FULL', z(t))]
        refr = lambda t: [group_of('REFR', [record('REFR', 2304, [edid(t)])])]
        res_b = t3([2304], [2305], [2306], {}, 'Base')[0]
        res_n = self.three(ab([], 'Base', full('Old')), ab([], 'Base', full('New')), ab([], 'Base', full('Old')), {})[0]
        res_r = self.three(refr('Base'), refr('A'), refr('B'), kw_a)[0]
        res_u = t3([2304], [2304, 2305], [2304], ex=[sub('ZZZZ', b'\x01\x02\x03\x04')])[0]
        ae(_jl('[[[],{"NEEDS_PATCH":1}],[[],true],[0,[]],[[],"UNKNOWN_LAYOUT ARMO.ZZZZ",1]]'), [
            _pk(res_b, 'items analysis.classes'), [res_n['items'], 'KEPT|NAMES_TEXT_WITHOUT_TAG' in res_n['analysis']['row_reasons']],
            _pk(res_r, 'analysis.conflict_records items'), _pk(res_u, 'items skipped.0.reason') + [res_u['skip_reasons']['UNKNOWN_LAYOUT ARMO.ZZZZ']]])
        self.game_plugin(SKY, tp(ab([2304]), masters=()))
        self.mod('ModA', {'A.esp': tp(ab([2304, 2305]))})
        self.mod('ModB', {'B.esp': tp(ab([2304], 'Winner'), (SKY, 'A.esp'))})
        _ck(self.execute(_BA, _AB, kw_a)[0], 'analysis.plans items analysis.classes', '[[],[],{"RESOLVED":1}]')
        self.mod('ModB', {'B.esp': tp(ab([2304, 2306]))})
        self.mod('ModC', {'C.esp': tp(ab([2304], 'Winner'), (SKY, 'A.esp'))})
        r2, o2, v2 = self.execute(['ModC', *_BA], [*_AB, 'C.esp'], {'a.esp': {'Keywords'}, 'b.esp': {'Keywords'}})
        at('KEPT|WINNER_MASTERS_LOSER' in r2['analysis']['row_reasons']
           and {'b.esp'} == {f['loser'] for p in r2['analysis']['plans'] for f in p['forwards']}
           and ks(self.back(r2, o2, v2, ak), 'KWDA') == sk(2304, 2306))
        self.game_plugin(SKY, tp(ab([2304]), masters=()))
        self.mod('ModA', {'A.esp': tp(ab([2304, 2305]))})
        self.mod('ModB', {'B.esp': tp(ab([2304], 'Winner'))})
        self.mod('ModG', {'Gen.esp': tp(ab([2304], 'Gen'))})
        r1g, o1g, v1g = self.execute(['ModG', *_BA], [*_AB, 'Gen.esp'], kw_a, generated=['Gen.esp'])
        subsg = self.back(r1g, o1g, v1g, ak)
        ae(([z('Gen')], sk(2304, 2305), 'gen.esp'), (rw(subsg, 'EDID'), ks(subsg, 'KWDA'), _at(r1g, 'items.0.1.source')))
        fill_name = 'ModOps - CHT Fill - ModOps - Conflict Patch.esp'
        self.mod('Fill', {fill_name: tp(ab([2304], 'Winner'), (SKY, *_AB))})
        plain = self.execute(_BA, _AB, kw_a)[0]
        wf, o2g, v2g = self.execute(['Fill', *_BA], [*_AB, fill_name], kw_a, generated=[fill_name])
        ae((plain['analysis']['classes'], sk(2304, 2305)), (wf['analysis']['classes'], ks(self.back(wf, o2g, v2g, ak), 'KWDA')))
        self.mod('ModG', {'Gen.esp': tp(ab([2304, 2309], 'Gen'))})
        _ck(self.execute(['ModG', *_BA], [*_AB, 'Gen.esp'], kw_a, generated=['Gen.esp'])[0],
            'items group_notes.0.reason', '[[],"GENERATOR_CHANGED_GROUP"]')
        self.mod('ModG', {'NPC Appearances Merged.esp': tp(ab([2304], 'Gen1'))})
        self.profile(['ModG'], ['NPC Appearances Merged.esp'])
        vis = conflicts.plugin_paths(self.mo2, self.game, ['ModG'])
        order = conflicts.effective_load_order([SKY, 'NPC Appearances Merged.esp'], vis)
        before = cp.fingerprint(order, vis, 'm', True)
        p = vis['npc appearances merged.esp']['path']
        put(p, rbytes(p).replace(b'Gen1', b'Gen2'))
        at(before != cp.fingerprint(order, vis, 'm', True))
        arma = lambda fid: [sub('MODL', u32(fid))]
        self.game_plugin(SKY, tp(ab([2304], 'Base', arma(2305)), masters=()))
        for m, f, a, ms in (('ModO', 'Other.esp', [], (SKY,)), ('ModX', EXTRA, [], (SKY,)),
                            ('ModA', 'A.esp', ab([2304, 2306], 'Base', arma(2305)), (SKY,)),
                            ('ModB', 'B.esp', ab([2304], 'Winner', arma(33556992)), (SKY, 'Other.esp', EXTRA))):
            self.mod(m, {f: tp(a, ms)})
        resm, orderm, vism = self.execute(_jl('["ModB","ModA","ModX","ModO"]'), ['Other.esp', EXTRA, *_AB], kw_a)
        pathm, infom, datam = self.written(resm, orderm, vism)
        payload = _sp('<hhI', 3, -4, 2) + _sp('<Ihh', 16779777, 1, 2) + _sp('<Ihh', 2304, 3, 4)
        parts = cp.decode_sub('WRLD', 'RNAM', payload, [SKY, EXTRA], 'W.esp')
        at((infom['masters'], ks(self.read_back(pathm)[ak], 'MODL')) == ([SKY, EXTRA], [('extra.esp', 2560)])
           and _sp('<4sHI', b'MODL', 4, FID) in datam
           and ([p.key for p in parts if isinstance(p, cp.F)],
                cp.encode_parts(parts, lambda k: {'skyrim.esm': 0, 'extra.esp': 1}[k[0]] << 24 | k[1])) == ([('extra.esp', 2561),
                ('skyrim.esm', 2304)], payload))
        with self.assertRaises(cp.Skip):
            cp.decode_sub('WRLD', 'RNAM', _sp('<hhI', 3, -4, 5) + bytes(8), [SKY], 'W.esp')
        first, old = cp.rules_digest(), cp.SINGLE_SUBS
        cp.SINGLE_SUBS = frozenset()
        try:
            at(first != cp.rules_digest())
        finally:
            cp.SINGLE_SUBS = old
        ae(first, cp.rules_digest())
        r_val, o_val, v_val = t3([2304], [2304, 2305], [2304])
        p_val, i_val, d_val = self.written(r_val, o_val, v_val)
        put(p_val, d_val.replace(z('Winner'), z('Wonner')))
        with self.assertRaises(ValueError):
            cp.validate_plugin(p_val, i_val, o_val, v_val, cp.type_lookup(r_val['analysis']['meta']), r_val['analysis']['meta'])
        ae(([], []), (t3([2304, 2305], [2305, 2304], [2304, 2305])[0]['items'], t3([2304], [2304, 2305], [2305, 2304])[0]['items']))
        subs_m = self.back(*t3([2304, 2305], [2304, 2306], [2304, 2305, 2307]), ak)
        ae((sk(2304, 2307, 2306), [u32(3)]), (ks(subs_m, 'KWDA'), rw(subs_m, 'KSIZ')))
        self.setUp()
        self.game_plugin(SKY, tp(ab([2304]), masters=()))
        self.mod('ModA', {'A.esp': tp(ab([2304, 2305]))})
        self.mod('ModB', {'B.esp': plugin_bytes(ab([2304], 'Winner', [sub('FULL', u32(4660))]), masters=[SKY], localized=True)})
        _ck(self.execute(_BA, _AB, kw_a)[0], 'items skipped.0.reason', '[[],"LOCALIZED_STRINGS_NOT_FOUND"]')

class ListsAndCells(T12ConflictPatchEnv, TC):
    FIELDS = tuple('XCLL LTMP XCIM XCCM XLCN XCAS XEZN XCMO XILL XCLR'.split())
    TAGS = set('C.Light C.ImageSpace C.Climate C.Location C.Acoustic C.Encounter C.Music C.LockList C.Regions'.split())

    def base_fields(self):
        return {'XCLL': bytes(92), **{k: u32(2304 + i) for i, k in enumerate(self.FIELDS[1:])}}

    def world_plugin(self, cells):
        wrld = record('WRLD', 60, [edid('Tamriel'), sub('DATA', b'\x00')])
        blocks = {}
        for (x, y), data in cells:
            blocks.setdefault((y // 32, x // 32), {}).setdefault((y // 8, x // 8), []).append(data)
        return [group('WRLD', wrld + group(u32(60), b''.join(group(_sp('<hh', by, bx), b''.join(group(_sp('<hh', sy, sx),
            b''.join(d), 5) for (sy, sx), d in subs.items()), 4) for (by, bx), subs in blocks.items()), 1))]

    def exterior(self, grid, **fields):
        base, xclc = self.base_fields(), sub('XCLC', _sp('<iiI', grid[0], grid[1], 0))
        mk = lambda n, f: (grid, record('CELL', 2066, [edid(n), sub('DATA', bytes(2)), xclc, *(sub(k, v) for k, v in f.items())]))
        return (self.world_plugin([mk('C', base)]), self.world_plugin([mk('C', dict(base, **fields))]), self.world_plugin([mk('W', base)]))

    def test_lists_leveled_and_cells(self):
        sk, ks, rw = lambda *xs: [self.sky_key(k) for k in xs], self.keys, self.raw
        nk, ia = ('skyrim.esm', 2064, b'NPC_'), {'a.esp': {'Invent.Add'}}
        I = lambda *xs: [(x, 1) if isinstance(x, int) else x for x in xs]
        N = lambda **k: ng(npc(2064, 'N', **k))
        s1 = self.back(*self.three(N(items=I(2304, 2305)), N(items=I(2304, (2306, 4))),
            N(items=I(2304, 2305, (2307, 2))), {'a.esp': {'Invent.Add', 'Invent.Remove'}}), nk)
        s2 = self.back(*self.three(N(items=I(2304, 2305)), N(items=I(2304, (2306, 4))), N(items=I(2304, 2305)), ia), nk)
        s3 = self.back(*self.three(ng(npc(2064, 'N', items=I(2304)), npc(2080, 'Owner')), N(items=I(2304, 2306)),
            N(items=I(2304, 2307), coed=(2080, 0)), ia), nk)
        coed = [p for t, p in s3 if t == 'COED']
        r4 = self.three([group_of('NPC_', [npc(2064, 'N', items=I(2304))]), group_of('FACT', [record('FACT', 2081, [edid('F')])])],
            N(items=I(2304, 2306)), N(items=I(2304, 2307), coed=(2081, 3)), ia)[0]
        ae(((sk(2304, 2307, 2306), [u32(3)], [1, 2, 4]), sk(2304, 2305, 2306), (1, self.sky_key(2080), None), [[], 'COED_OWNER_NOT_NPC']),
           ((ks(s1, 'CNTO'), rw(s1, 'COCT'), [struct.unpack('<I', p[1])[0] for t, p in s1 if t == 'CNTO']),
            ks(s2, 'CNTO'), (len(coed), coed[0][0].key, coed[0][1].key), _pk(r4, 'items skipped.0.reason')))
        s5 = self.back(*self.three(N(spells=[2304], packages=[2320], factions=[(2336, 0)]),
            N(spells=[2304, 2305], packages=[2320, 2321], factions=[(2336, 0), (2337, 2)]),
            N(spells=[2304, 2306], packages=[2320, 2322], factions=[(2336, 0), (2338, 1)]),
            {'a.esp': {'Actors.Spells', 'Actors.AIPackages', 'Actors.Factions.Add'}}), nk)
        fac = [(p[0].key, p[1]) for t, p in s5 if t == 'SNAM']
        struct.pack_into('<H', (acbs := bytearray(24)), 18, 1 << 8)
        r6 = self.three(N(items=I(2304)), N(items=I(2304, 2306)), N(items=I(2304), template=2096, acbs=bytes(acbs)), ia)[0]
        og = lambda xs: [group_of('OTFT', [otft(2112, 'O', xs)])]
        s7 = self.back(*self.three(og([2304]), og([2304, 2305]), og([2304, 2306]), {'a.esp': {'Outfits.Add'}}), ('skyrim.esm', 2112, b'OTFT'))
        ae((sk(2304, 2306, 2305), [u32(3)], sk(2320, 2321, 2322), sk(2336, 2338, 2337), 2, [[], 'TEMPLATED_NPC_TRAIT'], sk(2304, 2306, 2305)),
           (ks(s5, 'SPLO'), rw(s5, 'SPCT'), ks(s5, 'PKID'), [f[0] for f in fac], struct.unpack('<B3x', fac[2][1])[0],
            _pk(r6, 'items group_notes.0.reason'), ks(s7, 'INAM')))
        lp = lambda rows, ms=(SKY,): plugin([lvli(2048, _jl(rows) if isinstance(rows, str) else rows)], ms)
        self.game_plugin(SKY, lp((sky := _jl('[[1,2304,1],[1,2305,1]]')), ()))
        self.mod('ModA', {'A.esp': lp('[[1,2304,1]]')})
        self.mod('ModB', {'B.esp': lp(sky + [[2, 2306, 1]])})
        rl1, ol1, vl1 = self.execute(_BA, _AB, {'a.esp': {'Delev'}})
        ae(({2304, 2306}, {2304, 2306}), ({e[0][1] for e in _at(rl1, 'items.0.1.entries')},
            {e[0][1] for e in lv.read_lists(self.written(rl1, ol1, vl1)[0])['lists']['skyrim.esm', 2048]['entries']}))
        self.mod('ModA', {'A.esp': lp('[[3,2304,1],[1,2305,1]]')})
        ae([], self.execute(_BA, _AB, {})[0]['items'])
        rl2 = self.execute(_BA, _AB, {'a.esp': {'Relev'}})[0]
        entries = {e[0][1]: e[1] for e in _at(rl2, 'items.0.1.entries')}
        ae((3, [2, 3]), (entries[2304], sorted(v for k, v in entries.items() if k in (2306, 2304))))
        self.game_plugin(SKY, lp('[[1,2304,1]]', ()))
        self.mod('ModA', {'A.esp': lp('[[1,2304,1],[2,2305,1]]')})
        self.mod('ModB', {'B.esp': lp('[[1,2304,1],[3,2306,1]]')})
        rl3, ol3, vl3 = self.execute(_BA, _AB, {})
        _ck(rl3, 'leveled items.0.1.type', '[{"t11_records":1,"t11_entries":1,"records":1,"tag_driven_records":0,"entries":3},"LVLI"]')
        self.written(rl3, ol3, vl3)
        base, cid = self.base_fields(), 2066
        cg = lambda n, f, intr=True: [cell_group([(cid, cell(cid, n, intr, **f))])]
        changed = {'XCLL': bytes([7]) * 40, 'LTMP': u32(FID), 'XCLR': u32(2328, 2329),
                   **{k: u32(2321 + i) for i, k in enumerate('XCIM XCCM XLCN XCAS XEZN XCMO XILL'.split())}}
        rc1, oc1, vc1 = self.three(cg('C', base), cg('C', changed), cg('Winner', base), {'a.esp': self.TAGS}, a_masters=(SKY, EXTRA), extra=True)
        pathc, infoc, datac = self.written(rc1, oc1, vc1)
        subsc = self.read_back(pathc)['skyrim.esm', cid, b'CELL']
        top = datac[datac.index(b'GRUP'):]
        at((len(rc1['items']), infoc['masters'], rw(subsc, 'XCLL'), ks(subsc, 'LTMP'), ks(subsc, 'XCLR'),
            rw(subsc, 'EDID'), top[8:12], _upf('<II', top, 32)[::-1], _upf('<II', top, 56)[::-1])
           == (1, [SKY, EXTRA], [bytes([7]) * 40], [('extra.esp', 2560)], sk(2328, 2329), [z('Winner')], b'CELL', (2, 6), (3, 6))
           and all(ks(subsc, tag) == [self.sky_key(2321 + i)] for i, tag in enumerate('XCIM XCCM XLCN XCAS XEZN XCMO XILL'.split())))
        _ck(self.three(cg('C', base, False), cg('C', dict(base, XCIM=u32(2321)), False), cg('W', base, False), {'a.esp': self.TAGS})[0],
            'items skipped.0.reason', '[[],"EXTERIOR_CELL_WORLD_UNKNOWN"]')
        r_ex, o_ex, v_ex = self.three(*self.exterior((-5, 39), XCIM=u32(2321)), {'a.esp': {'C.ImageSpace'}})
        p_ex, i_ex, _ = self.written(r_ex, o_ex, v_ex)
        got = self.read_back(p_ex)
        with open(p_ex, 'rb') as f:
            tes4 = read_tes4(f, p_ex.stat().st_size)
            seen = {k: ch for k, _fid, _raw, ch in cp._walk_plugin(f, tes4['start'], p_ex.stat().st_size, tes4['masters'], p_ex.name, None)}
        at((len(r_ex['items']), i_ex['records'], ks(got['skyrim.esm', cid, b'CELL'], 'XCIM'), ('skyrim.esm', 60, b'WRLD') in got,
            i_ex['sources']['skyrim.esm', 60, b'WRLD']['plugin'], seen[b'CELL']) == (1, 2, sk(2321), True, 'b.esp', [(0, b'WRLD'), (1, u32(60)),
            (4, _sp('<hh', 1, -1)), (5, _sp('<hh', 4, -1))])
           and all(cp.exterior_labels(tuple(g)) == tuple(_sp('<hh', *x) for x in exp)
                   for g, exp in _jl('[[[7,7],[[0,0],[0,0]]],[[7,39],[[1,0],[4,0]]],[[-1,-1],[[-1,-1],[-1,-1]]]]')))
        have = {k: base[k] for k in ('XCLL', 'XCIM')}
        t_ins = [t for t, _ in self.back(*self.three(cg('C', have), cg('C', dict(have, XCCM=u32(2322))), cg('W', have),
            {'a.esp': {'C.Climate'}}), ('skyrim.esm', cid, b'CELL'))]
        t_fam = [t for t, _ in self.back(*self.three(N(), N(spells=[2304]), N(items=[(2320, 1)]), {'a.esp': {'Actors.Spells'}}), nk)]
        a_flag = record('CELL', cid, [edid('C'), sub('DATA', bytes([33, 0])), *(sub(k, v) for k, v in base.items())])
        ae((_jl('["EDID","DATA","XCLL","XCCM","XCIM"]'), _jl('["EDID","ACBS","SPCT","SPLO","COCT","CNTO"]'), []), (t_ins, t_fam,
            self.three(cg('C', base), [cell_group([(cid, a_flag)])], cg('C', base), {'a.esp': self.TAGS | {'C.Water'}})[0]['items']))

class MigrationFingerprintPluginRenewal(T12ConflictPatchEnv, TC):

    def _old_mod(self, owned=True):
        folder, prof = self.mp(lv.MOD_NAME), self.ctx.profile_dir
        md(folder)
        put(folder / lv.OUTPUT_NAME, b'old')
        if owned:
            wjson(folder / lv.RECEIPT_NAME, {'schema': lv.RECEIPT_SCHEMA, 'mod': lv.MOD_NAME, 'fingerprint': 'x',
                'plugins': [lv.OUTPUT_NAME], 'files': {}})
        for n, row in (('modlist.txt', '+' + lv.MOD_NAME), ('plugins.txt', '*' + lv.OUTPUT_NAME), ('loadorder.txt', lv.OUTPUT_NAME)):
            put(prof / n, rtxt(prof / n) + row + '\n')
        put(prof / 'modops-leveled-hashes.json', '{}')
        return folder

    def test_migration_fingerprint_partition_and_tags(self):
        sky = [(1, 2304, 1)]
        self.two_mods(sky, sky + [(2, 2305, 1)], sky + [(3, 2306, 1)])
        self.profile(_BA, _AB)
        folder, prof = self._old_mod(), self.ctx.profile_dir
        run_patch = lambda: pn(modops, 'BASE_MASTERS', (SKY,))
        with run_patch():
            ae(('GENERATED', False), (modops.generate_conflict_patch(self.ctx)['status'], folder.exists()))
        snaps = [p for p in self.ctx.backup.iterdir() if p.name.startswith('snapshot-')]
        at(all('Leveled List Merge' not in rtxt(prof / n) and 'Conflict Patch' in rtxt(prof / n)
               for n in ('modlist.txt', 'plugins.txt', 'loadorder.txt'))
           and not (prof / 'modops-leveled-hashes.json').exists() and len(snaps) == 1
           and any(r['root'] == 'mods' and r['rel'] == lv.MOD_NAME for r in rjson(snaps[0] / 'manifest.json')['records'])
           and (self.mo2 / 'mods' / cp.MOD_NAME / cp.OUTPUT_NAME).is_file())
        with run_patch():
            ae('CURRENT', modops.generate_conflict_patch(self.ctx)['status'])
        at(cp.MOD_NAME in conflicts.generator_owners(self.mo2 / 'mods')[cp.OUTPUT_NAME.casefold()]
           and all(cp.part_name(n).casefold() in conflicts.GENERATOR_PLUGIN_NAMES for n in (2, 9, 32))
           and conflicts.generator_ownership_problems(self.mo2, conflicts.ordered_mods(prof)) == [])
        with po(modops, 'generate_conflict_patch', se=ValueError('boom')):
            ae('FAILED', modops.go_conflict_patch(self.ctx)['status'])
        at(cp.OUTPUT_NAME in (pt := rtxt(prof / 'plugins.txt')) and '*' + cp.OUTPUT_NAME not in pt)
        self.setUp()
        self.two_mods(sky, sky + [(2, 2305, 1)], sky + [(3, 2306, 1)])
        self.profile(_BA, _AB)
        f2 = self._old_mod(owned=False)
        with run_patch():
            modops.generate_conflict_patch(self.ctx)
        at((f2 / lv.OUTPUT_NAME).is_file())
        self.setUp()
        self.two_mods(sky, sky + [(2, 2305, 1)], sky)
        self.profile(_BA, _AB)
        visible = conflicts.plugin_paths(self.mo2, self.game, conflicts.ordered_mods(self.ctx.profile_dir))
        order = conflicts.effective_load_order([SKY, *_AB], visible)
        base = cp.fingerprint(order, visible, 'm1', True)
        p = visible['a.esp']['path']
        orig = rbytes(p)
        at(base == cp.fingerprint(order, visible, 'm1', True, cache={}) and base != cp.fingerprint(order, visible, 'm2', True)
           and base != cp.fingerprint(order, visible, 'm1', False) and base != cp.fingerprint(order[:-1], visible, 'm1', True))
        put(p, orig.replace(u32(2305), u32(2307)))
        at(base != cp.fingerprint(order, visible, 'm1', True))
        put(p, orig)
        self.mod('Gen', {'ModOps - CHT Fill - X.esp': plugin([])})
        vis = conflicts.plugin_paths(self.mo2, self.game, ['Gen', *_BA])
        ae((base, base), (cp.fingerprint(order, visible, 'm1', True), cp.fingerprint([*order, 'ModOps - CHT Fill - X.esp'], vis, 'm1', True)))
        first, old = cp.rules_digest(), bt.TAG_FACTS['Keywords']['phase1']
        bt.TAG_FACTS['Keywords']['phase1'] = 'CHANGED'
        try:
            at(first != cp.rules_digest())
        finally:
            bt.TAG_FACTS['Keywords']['phase1'] = old
        vis_p = {f'p{i}.esp': {'name': f'P{i}.esp', 'path': Path('x')} for i in range(300)}
        parts, dropped = cp.partition([('rec', {'rk': (f'p{i}.esp', 2048, b'ARMO'), 'type': 'ARMO', 'header': bytes(24), 'flags': 0,
            'subs': [('EDID', [b'x\x00'])], 'applied': [], 'notes': [], 'winner': 'w'}) for i in range(300)],
            [f'P{i}.esp' for i in range(300)], vis_p)
        ae(([253, 47], [], 'ModOps - Conflict Patch.esp', 'ModOps - Conflict Patch 2.esp'),
           ([len(p) for p in parts], dropped, cp.part_name(1), cp.part_name(2)))
        res, o, v = self.three(ag(armo(2048, 'Base', [2304])), ag(armo(2048, 'Base', [2304, 2305])), ag(armo(2048, 'Base', [2304])), {})
        path, info, data = self.written(res, o, v)
        ae(512, _upf('<I', data, 8)[0] & 512)
        for bad_info in ({**info, 'records': 2}, {**info, 'masters': [SKY, EXTRA]}):
            with self.assertRaises(ValueError):
                cp.validate_plugin(path, bad_info, o, v)
        d2 = bytearray(rbytes(path))
        d2[d2.index(b'KSIZ') + 6] ^= 255
        put(path, bytes(d2))
        cp.validate_plugin(path, info, o, v)
        struct.pack_into('<H', (d3 := bytearray(rbytes(path))), d3.index(b'KWDA') + 4, 7)
        put(path, bytes(d3))
        with self.assertRaises((ValueError, cp.Skip)):
            cp.validate_plugin(path, info, o, v)
        ml = bt.Masterlist(bt.parse_yaml('plugins:\n  - name: A.esp\n    tag:\n      - Keywords\n'), 'sha')
        self.profile(_BA, _AB)
        vis2 = conflicts.plugin_paths(self.mo2, self.game, conflicts.ordered_mods(self.ctx.profile_dir))
        ord2 = conflicts.effective_load_order([SKY, *_AB], vis2)
        tagger = cp.Tagger(ord2, vis2, ml, None)
        ae(({'Keywords'}, set(), {'FORWARD_TAGGED': 1}), (set(tagger.tags('a.esp')), set(tagger.tags('b.esp')),
            cp.run(ord2, vis2, set(), tagger.tags)['analysis']['classes']))

    def test_renewal_noop_updates_tags_cleanup_and_chain(self):
        _mp, _cx, tp = self.mp, self.ctx, t12_conflict_patch_plugin
        text, sha = ['plugins:\n  - name: A.esp\n    tag:\n      - Keywords\n'], ['sha-1']
        self.game_plugin(SKY, tp(ag(armo(2048, 'Base', [2304])), masters=()))
        self.mod('ModA', {'A.esp': tp(ag(armo(2048, 'Base', [2304, 2305])))})
        self.mod('ModB', {'B.esp': tp(ag(armo(2048, 'Winner', [2304])))})
        self.profile(_BA, _AB)
        put(_cx.tools / 'loot-data/games/Skyrim Special Edition/masterlist.yaml', text[0])
        output = _mp(cp.MOD_NAME)

        def go(expected=True):
            with pn(modops, 'BASE_MASTERS', (SKY,)), po(bt, 'load_masterlist', se=lambda _p, _s: bt.Masterlist(bt.parse_yaml(text[0]), sha[0])), \
                 po(cp, 'run', wraps=cp.run) as run:
                res = modops.generate_conflict_patch(_cx)
            ae(1 if expected else 0, run.call_count, res)
            return res
        pair = lambda: (go(), go(False))
        ae('GENERATED', go()['status'])
        again = go(False)
        at('age_days' in (receipt := rjson(output / cp.RECEIPT_NAME))['masterlist'] and 'age_days' in receipt['summary']['masterlist']
           and (again['status'], again['masterlist']) == ('CURRENT', receipt['masterlist']))
        self.mod('ModC', {'C.esp': tp(ag(armo(2049, 'Other', [2304])))})
        for mods, pls in _jl('[[["ModC","ModB","ModA"],["A.esp","B.esp","C.esp"]],[["ModB","ModA"],["A.esp","B.esp"]],[["ModC","ModB","ModA"],["A.esp","B.esp","C.esp"]]]'):
            (self.profile(mods, pls), pair())
        b_ns = (path := _mp('ModB/B.esp')).stat().st_mtime_ns
        put(path, rbytes(path).replace(b'Winner', b'Winnes'))
        if path.stat().st_mtime_ns == b_ns:
            os.utime(path, ns=(path.stat().st_atime_ns, b_ns + 1000000000))
        pair()
        put(path, tp(ag(armo(2048, 'Winner2', [2304, 2306]))))
        pair()
        os.utime(path, ns=((st := path.stat()).st_atime_ns, st.st_mtime_ns + 5000000000))
        go(False)
        ae(st.st_mtime_ns + 5000000000, rjson(self.pf('modops-conflict-patch-hashes.json'))[str(path)][1])
        with pn(cp, 'VERSION', cp.VERSION + 1000):
            go()
        pair()
        with po(cp, 'load_vmad_fixes', [_jl((
            '{"id":"t","plugin":"Nope.esp","type":"NPC_","object_id":1,"script":"S","properties":[{"nam'
            'e":"P","type":"Object","target":{"plugin":"Nope.esp","object_id":2,"type":"ARMO","edid":"E"}}]}'
        ))]):
            go()
        go()
        sha[0] = 'sha-2'
        pair()
        with pn(conflicts, 'GENERATOR_PLUGIN_NAMES', frozenset(conflicts.GENERATOR_PLUGIN_NAMES | {'b.esp'})):
            pair()
        go()
        text[0] = 'plugins:\n  - name: A.esp\n    tag:\n      - Keywords\n  - name: B.esp\n    tag:\n      - Names\n'
        pair()
        mods = conflicts.ordered_mods(_cx.profile_dir)
        vis = conflicts.plugin_paths(self.mo2, self.game, mods)
        md((fill := _mp(tr.FILL_MOD)))
        put(fill / 'ModOps - CHT Fill.esp', b'fill')
        like = {'mods_dir': self.mo2 / 'mods', 'mods_lowest_first': [*mods, tr.FILL_MOD],
                'plugin_names': [SKY, *_AB, 'ModOps - CHT Fill.esp', cp.OUTPUT_NAME]}
        chain = lambda: (tr.conflict_patch_inputs(vis, [SKY, *_AB, cp.OUTPUT_NAME]), ff.fingerprint(like, self.mo2, _cx.profile_dir))
        ca = chain()
        go(False)
        ae(ca, chain())
        put(_mp('ModB/B.esp'), tp(ag(armo(2048, 'Winner', [2304, 2306]))))
        go()
        at(ca[0] != (cc := chain())[0] and ca[1] == cc[1])
        put(output / cp.part_name(2), b'stale')
        go()
        af((output / cp.part_name(2)).exists())
        self.mod('ModA', {'A.esp': tp(ag(armo(2048, 'Base', [2304])))})
        at(go()['status'] == 'EMPTY' and not (output / cp.OUTPUT_NAME).exists() and cp.OUTPUT_NAME not in rtxt(self.pf('plugins.txt')))
        go(False)
        ae(((315, True), None), (tuple(_pk(cp.masterlist_pin_info(_jl('{"commit":"c","sha256":"s","pinned":"2026-01-01"}'),
            today=datetime.date(2026, 11, 12)), 'age_days stale')), cp.masterlist_pin_info({})['age_days']))

def fp(size, offsets, fid):
    data = bytearray(size)
    for o in offsets:
        struct.pack_into('<I', data, o, fid)
    return bytes(data)

lenstr = lambda text, width='<H': _sp(width, len(text)) + text
vmad = lambda fid, of=2: _sp('<hhH', 5, of, 1) + lenstr(b'S') + b'\x00' + _sp('<H', 1) + lenstr(b'P') + bytes([1, 1]) + (
    _sp('<HhI', 0, -1, fid) if of == 2 else _sp('<IhH', fid, -1, 0))
alttex = lambda fid: _sp('<II', 1, 3) + b'abc' + _sp('<Ii', fid, 0)

def ctda(fid, function=1, kind=0, comp=0, run_on=0, ref=0, size=32):
    (d := bytearray(32))[0] = kind
    struct.pack_into('<IHxxIIIII', d, 4, comp, function, fid, 0, run_on, ref, 0)
    return bytes(d[:size])

_BODY_SPEC = _jl((
    '{"ACTI":["!v","SNAM","KNAM","!m","!d"],'
    '"ALCH":["!s","ETYP",["DATA",4],["ENIT",20,[8,16]],"!e","!c","!d"],'
    '"BOOK":["!b","INAM","!s","!d"],'
    '"CONT":[["DATA",5],"SNAM","QNAM","!d"],'
    '"COBJ":["CNAM","BNAM","!c"],'
    '"INGR":["!s","ETYP",["DATA",8],["ENIT",8],"!e","!d"],'
    '"LIGH":[["DATA",48],["FNAM",4],"SNAM","LNAM","!d"],'
    '"MGEF":["MDOB",["DATA",152,[8,24,32,36,72,76,92,96,100,108,116,120,124,128,132,136]],"ESCE",["SNDD",16,[4,12]]],'
    '"SCRL":["MDOB","ETYP",["DATA",8],["SPIT",36,[32]],"!s","!e","!d"],'
    '"SLGM":[["DATA",8],["SOUL",1],["SLCP",1],"NAM0","!s","!d"],'
    '"WEAP":["!v","EITM",["EAMT",2],"ETYP","BIDS","BAMT","!m3","INAM","WNAM","SNAM","XNAM","NAM7","TNAM","UNAM","NAM9","NAM8",'
    '["DATA",10],["DNAM",100],["CRDT",24,[16]],["VNAM",4],"CNAM","!s","!d"],'
    '"LCTN":[["ACPR",12,[0,4]],["LCPR",12,[0,4]],"RCPR",["ACUN",12,[0,4,8]],["LCUN",12,[0,4,8]],"RCUN",'
    '["ACSR",16,[0,4,8]],["LCSR",16,[0,4,8]],"RCSR",["ACEC",12,[0]],["LCEC",8,[0]],"RCEC","ACID","LCID",'
    '["ACEP",12,[0,4]],["LCEP",12,[0,4]],"PNAM","NAM1","FNAM","MNAM","NAM0",["RNAM",4],["CNAM",4]]}'
))

def body(rtype, fid):
    mac = {'!d': [('DEST', bytes(8), 0), ('DSTD', fp(20, (8, 12), fid), 2)],
           '!s': [('YNAM', u32(fid), 1), ('ZNAM', u32(fid), 1)],
           '!e': [('EFID', u32(fid), 1), ('EFIT', bytes(12), 0)],
           '!v': [('VMAD', vmad(fid), 1)], '!m': [('MODS', alttex(fid), 1)], '!m3': [('MO3S', alttex(fid), 1)],
           '!c': [('CTDA', ctda(fid), 1)], '!b': [('DATA', bytes([4, 0, 0, 0]) + u32(fid) + bytes(8), 1)]}
    out = []
    for it in _BODY_SPEC[rtype]:
        if isinstance(it, str):
            out.extend(mac[it]) if it in mac else out.append((it, u32(fid), 1))
        elif len(it) == 2:
            out.append((it[0], bytes(it[1]), 0))
        else:
            out.append((it[0], fp(it[1], it[2], fid), len(it[2])))
    return out

def make(rtype, form_id, name, parts, forward):
    subs = [edid(name)] + [sub(tag, payload) for tag, payload, _n in parts]
    if forward[0] == 'obnd':
        subs.append(sub('OBND', _sp('<6h', *forward[1])))
    elif forward[0] == 'kwda':
        subs += [sub('KSIZ', u32(len(forward[1]))), sub('KWDA', u32(*forward[1]))]
    else:
        subs += [sub('COCT', u32(len(forward[1])))] + [sub('CNTO', u32(item, 1)) for item in forward[1]]
    return record(rtype, form_id, subs)

FORWARD = {k: (v[0], tuple(v[1])) for k, v in _jl((
    '{"ACTI":["obnd",[]],"BOOK":["obnd",[]],"INGR":["obnd",[]],"LIGH":["obnd",[]],"SLGM":["obnd",[]],'
    '"ALCH":["kwda",["Keywords"]],"SCRL":["kwda",["Keywords"]],"WEAP":["kwda",["Keywords"]],"MGEF":["kwda",["Keywords"]],'
    '"LCTN":["kwda",["Keywords"]],"CONT":["cnto",["Invent.Add"]],"COBJ":["cnto",["Invent.Add"]]}'
)).items()}

class Layouts(T12ConflictPatchEnv, TC):

    def test_every_new_type_is_forwarded_and_its_formids_are_remapped(self):
        for rtype, (kind, tags) in sorted(FORWARD.items()):
            with self.subTest(rtype=rtype):
                self.setUp()
                base_f = _jl('{"obnd":["obnd",[0,0,0,0,0,0]],"kwda":["kwda",[2304]],"cnto":["cnto",[2304]]}')[kind]
                win_f = ('cnto', [FID]) if kind == 'cnto' else base_f
                plain, rich = body(rtype, 2304), body(rtype, FID)
                mod_f = _jl('{"obnd":["obnd",[1,2,3,4,5,6]],"kwda":["kwda",[2304,2305]],"cnto":["cnto",[2304,2305]]}')[kind]
                res, order, visible = self.three([group_of(rtype, [make(rtype, 2048, 'Base', plain, base_f)])],
                    [group_of(rtype, [make(rtype, 2048, 'Base', plain, mod_f)])],
                    [group_of(rtype, [make(rtype, 2048, 'Winner', rich, win_f)])],
                    {'a.esp': set(tags)} if tags else {}, b_masters=(SKY, EXTRA), extra=True)
                ae([], res['skipped'], rtype)
                path, info, _ = self.written(res, order, visible)
                ae([SKY, EXTRA], info['masters'])
                subs = self.read_back(path)['skyrim.esm', 2048, rtype.encode()]
                for tag, _p, count in rich:
                    if count:
                        ae([('extra.esp', 2560)] * count, self.keys(subs, tag), f'{rtype}.{tag}')
                ae([z('Winner')], self.raw(subs, 'EDID'))
                if kind == 'obnd':
                    ae([_sp('<6h', 1, 2, 3, 4, 5, 6)], self.raw(subs, 'OBND'))
                elif kind == 'kwda':
                    ae(([self.sky_key(2304), self.sky_key(2305)], [u32(2)]), (self.keys(subs, 'KWDA'), self.raw(subs, 'KSIZ')))
                else:
                    ae(([('extra.esp', 2560), self.sky_key(2305)], [u32(2)]), (self.keys(subs, 'CNTO'), self.raw(subs, 'COCT')))

    def test_insert_position_unsupported_counter_and_deferred_groups(self):
        plain = body('ALCH', 2304)
        res, order, vis = self.three([group_of('ALCH', [record('ALCH', 2048, [edid('B')] + [sub(t, p) for t, p, _ in plain])])],
            [group_of('ALCH', [make('ALCH', 2048, 'B', plain, ('kwda', [2304]))])],
            [group_of('ALCH', [record('ALCH', 2048, [edid('W'), sub('OBND', bytes(12)), sub('FULL', z('Name'))] + [sub(t, p) for t, p, _ in plain])])],
            {'a.esp': {'Keywords'}})
        at((tags := [t for t, _ in self.back(res, order, vis, ('skyrim.esm', 2048, b'ALCH'))]).index('FULL') < tags.index('KSIZ')
           and tags.index('KWDA') < tags.index('DEST'))
        self.setUp()
        ammo = lambda c, w: [group_of('AMMO', [record('AMMO', 2048, [edid('B'), sub('KSIZ', u32(c)), sub('KWDA', u32(*w))])])]
        ae('UNSUPPORTED_TYPE AMMO', self.three(ammo(1, [2304]), ammo(2, [2304, 2305]), ammo(1, [2304]), {})[0]['skipped'][0]['reason'])
        self.setUp()
        _ck(self.three(ammo(1, [2304]), ammo(2, [2304]), ammo(1, [2304]), {})[0], 'skipped.0.reason skipped.0.class',
            '["NO_WHITELISTED_GROUP:AMMO","KEPT"]')
        self.setUp()
        base, loser = ([('DATA', _sp('<IfH', n, 1.0, 5), 0)] for n in (10, 99))
        wg = lambda p: [group_of('WEAP', [make('WEAP', 2048, 'B', p, ('obnd', (0,) * 6))])]
        r_d = self.three(wg(base), wg(loser), wg(base), {'a.esp': {'Stats'}})[0]
        ae((loser[0][1], []), (b''.join(dict(r_d['items'][0][1]['subs'])['DATA']), r_d['skipped']))

class SubrecordKinds(TC):
    MASTERS = [SKY, EXTRA]
    decode = lambda self, rtype, tag, payload, **kw: cp.decode_sub(rtype, tag, payload, self.MASTERS, 'P.esp', **kw)
    keys = lambda self, parts: [p.key for p in parts if isinstance(p, cp.F)]

    def test_vmad_ctda_alttex_book_crdt_lstring_and_orders(self):
        dk = lambda r, t, p, **kw: self.keys(self.decode(r, t, p, **kw))
        EX = ('extra.esp', 2560)
        ae(([EX], [EX]), (dk('NPC_', 'VMAD', vmad(FID)), dk('NPC_', 'VMAD', vmad(FID, 1))))
        for of in (1, 2):
            ae(vmad(FID, of), cp.encode_parts(self.decode('ARMO', 'VMAD', vmad(FID, of)),
                lambda k: 1 << 24 | k[1] if k[0] == 'extra.esp' else k[1]))
        props = [(2, lenstr(b'text')), (3, _sp('<i', 7)), (4, _sp('<f', 1.5)), (5, b'\x01'),
                 (11, u32(2) + _sp('<HhI', 0, -1, FID) * 2), (12, u32(1) + lenstr(b'x')),
                 (13, u32(2) + bytes(8)), (14, u32(1) + bytes(4)), (15, u32(3) + bytes(3)), (0, b'')]
        ae([EX] * 2, dk('CONT', 'VMAD', _sp('<hhH', 5, 2, 1) + lenstr(b'S') + b'\x00' + _sp('<H', len(props))
            + b''.join(lenstr(b'p') + bytes([k, 1]) + v for k, v in props)))
        for bad in (vmad(FID) + b'\x00', vmad(FID)[:-1], _sp('<hhH', 5, 3, 0)):
            with self.assertRaises(cp.Skip):
                self.decode('NPC_', 'VMAD', bad)
        ae(('rn', [EX], [], [], [EX] * 3, [EX]), (cp.CTDA_FUNCTIONS[1], dk('COBJ', 'CTDA', ctda(FID)), dk('COBJ', 'CTDA', ctda(FID, kind=2)),
            dk('COBJ', 'CTDA', ctda(FID, kind=8)), dk('COBJ', 'CTDA', ctda(FID, kind=4, comp=FID, run_on=2, ref=FID)),
            dk('COBJ', 'CTDA', ctda(FID, size=28))))
        ae((cpay := ctda(FID, kind=4, comp=FID, run_on=2, ref=FID)), cp.encode_parts(self.decode('MGEF', 'CTDA', cpay), lambda k: FID))
        for bad_c in (ctda(FID, function=9999), ctda(FID)[:30]):
            with self.assertRaises(cp.Skip):
                self.decode('COBJ', 'CTDA', bad_c)
        base_v = bytearray(ctda(0, function=next(i for i, c in cp.CTDA_FUNCTIONS.items() if 'v' in c)))
        struct.pack_into('<Ii', base_v, 16, FID, 0)
        for p1, want in ((0, [EX]), (5, [])):
            struct.pack_into('<i', base_v, 12, p1)
            ae(want, dk('COBJ', 'CTDA', bytes(base_v)))
        bflag = lambda v: bytes([v, 0, 0, 0]) + u32(FID) + bytes(8)
        ae(([EX], [EX], [], [EX], [EX]), (dk('WEAP', 'MO3S', alttex(FID)), dk('BOOK', 'DATA', bflag(4)), dk('BOOK', 'DATA', bflag(1)),
            dk('WEAP', 'CRDT', fp(24, (16,), FID)), dk('WEAP', 'CRDT', fp(16, (12,), FID))))
        for rt, tg, pay in (('WEAP', 'MO3S', alttex(FID) + b'\x00'), ('WEAP', 'CRDT', bytes(20))):
            with self.assertRaises(cp.Skip):
                self.decode(rt, tg, pay)
        seen = []
        ae(([b'Name\x00'], [b'Text\x00'], [('WEAP', 'FULL', u32(5))]), (self.decode('WEAP', 'FULL', b'Name\x00'),
            self.decode('WEAP', 'FULL', u32(5), strings=lambda r, t, p: seen.append((r, t, p)) or b'Text\x00'), seen))
        for rt in FORWARD:
            ae([], [t for t in cp.LAYOUT[rt] if t not in cp.ORDER[rt]], rt)

class Localized(T12ConflictPatchEnv, TC):
    armo_loc = lambda self, n, ids: plugin_bytes(ag(armo(2048, n, [2304], [sub('FULL', u32(ids[0])), sub('DESC', u32(ids[1]))])),
        masters=[SKY], localized=True)
    tables = lambda self, full=((1, 'Iron Name'),), desc=((2, 'Long text'),): {'Strings/B_english.STRINGS': strings_file(list(full)),
        'Strings/B_english.DLSTRINGS': strings_file(list(desc), 'dlstrings')}

    def setup_world(self, winner_files):
        self.game_plugin(SKY, t12_conflict_patch_plugin(ag(armo(2048, 'Base', [2304])), masters=()))
        self.mod('ModA', {'A.esp': t12_conflict_patch_plugin(ag(armo(2048, 'Base', [2304, 2305])))})
        self.mod('ModB', winner_files)

    def test_localized_winner_empty_id_missing_and_generator_base(self):
        kw, ak = {'a.esp': {'Keywords'}}, ('skyrim.esm', 2048, b'ARMO')
        self.setup_world({'B.esp': self.armo_loc('Winner', (1, 2)), **self.tables()})
        res, order, vis = self.execute(_BA, _AB, kw)
        ae([], res['skipped'])
        p1 = self.written(res, order, vis)[0]
        af(cp.scan_plugin(p1, p1.name)['flags'] & 128)
        s1 = self.read_back(p1)[ak]
        ae(([z('Iron Name')], [z('Long text')], [self.sky_key(2304), self.sky_key(2305)]),
           (self.raw(s1, 'FULL'), self.raw(s1, 'DESC'), self.keys(s1, 'KWDA')))
        self.setup_world({'B.esp': self.armo_loc('Winner', (0, 2)), **self.tables()})
        ae([b'\x00'], self.raw(self.back(*self.execute(_BA, _AB, kw), ak), 'FULL'))
        self.setUp()
        self.setup_world({'B.esp': self.armo_loc('Winner', (1, 2))})
        ae('LOCALIZED_STRINGS_NOT_FOUND', _at(self.execute(_BA, _AB, kw)[0], 'skipped.0.reason'))
        self.setup_world({'B.esp': self.armo_loc('Winner', (1, 2)), **self.tables(full=((7, 'Other'),))})
        ae('LOCALIZED_STRING_MISSING ARMO.FULL', _at(self.execute(_BA, _AB, kw)[0], 'skipped.0.reason'))
        self.setUp()
        self.setup_world({'B.esp': t12_conflict_patch_plugin(ag(armo(2048, 'Winner', [2304])))})
        self.mod('ModG', {'Gen.esp': plugin_bytes(ag(armo(2048, 'Gen', [2304], [sub('FULL', u32(3))])), masters=[SKY], localized=True),
            'Strings/Gen_english.STRINGS': strings_file([(3, 'Generated Name')])})
        rg, og, vg = self.execute(['ModG', *_BA], [*_AB, 'Gen.esp'], kw, generated=['Gen.esp'])
        sg = self.back(rg, og, vg, ak)
        ae(([], [z('Generated Name')], [self.sky_key(2304), self.sky_key(2305)]), (rg['skipped'], self.raw(sg, 'FULL'), self.keys(sg, 'KWDA')))

    def test_english_fallback_and_fingerprint(self):
        md((folder := self.mp('ModB')) / 'Strings')
        put((pp := folder / 'B.esp'), b'')
        for fn, val in (('Strings/B_chinese.STRINGS', 'Chinese'), ('Strings/B_english.STRINGS', 'English')):
            put(folder / fn, strings_file([(1, val)]))
            ae(val.encode(), cp.StringTables(pp).table('strings')[1])
        with self.assertRaises(cp.Skip):
            cp.StringTables(pp).table('ilstrings')
        self.setUp()
        self.setup_world({'B.esp': self.armo_loc('Winner', (1, 2)), **self.tables()})
        self.profile(_BA, _AB)
        vis = conflicts.plugin_paths(self.mo2, self.game, _BA)
        order = conflicts.effective_load_order([SKY, *_AB], vis)
        before = cp.fingerprint(order, vis, 'm', True)
        put(self.mp('ModB/Strings/B_english.STRINGS'), strings_file([(1, 'Iron Nome')]))
        at(before != cp.fingerprint(order, vis, 'm', True))

class LeveledRuleA(T12ConflictPatchEnv, TC):
    lvl = staticmethod(lambda form_id, entries, lvlf=1, llct=None, edid_text='L', chance=0: record('LVLI', form_id,
        [edid(edid_text), sub('LVLD', bytes([chance])), sub('LVLF', bytes([lvlf])),
         sub('LLCT', bytes([len(entries) if llct is None else llct]))] + [lvlo(*e) for e in entries]))

    def run_case(self, game, loser, winner):
        self.game_plugin(SKY, plugin_bytes([group_of('LVLI', [game])], masters=()))
        self.mod('ModA', {'A.esp': plugin_bytes([group_of('LVLI', [loser])], masters=[SKY])})
        self.mod('ModB', {'B.esp': plugin_bytes([group_of('LVLI', [winner])], masters=[SKY])})
        res, order, vis = self.execute(_BA, _AB, {})
        path = self.written(res, order, vis)[0]
        return (res, lv.read_lists(path)['lists']['skyrim.esm', 2048])

    def test_leveled_rule_a_and_unsupported_group(self):
        sky1, sky2 = _jl('[[[1,2304,1]],[[1,2304,1],[5,2305,1]]]')
        r1, rec1 = self.run_case(self.lvl(2048, sky1, lvlf=0), self.lvl(2048, sky1, lvlf=3), self.lvl(2048, sky1, lvlf=0, edid_text='Winner'))
        ae((b'\x03', b'Winner\x00', 1), (dict(rec1['subs'])[b'LVLF'], dict(rec1['subs'])[b'EDID'], r1['leveled']['records']))
        self.setUp()
        r2, rec2 = self.run_case(self.lvl(2048, sky2), self.lvl(2048, _jl('[[3,2304,1],[5,2305,1]]')), self.lvl(2048, sky2))
        ae(([3, 5], 2, 1), ([e[1] for e in rec2['entries']], len(rec2['entries']), r2['leveled']['tag_driven_records']))
        self.setUp()
        r3, rec3 = self.run_case(self.lvl(2048, sky2), self.lvl(2048, sky2, llct=9), self.lvl(2048, sky2))
        ae((sky2, 0), ([[e[1], e[0][1], e[2]] for e in rec3['entries']], r3['leveled']['tag_driven_records']))
        self.setUp()
        _, rec4 = self.run_case(self.lvl(2048, sky1), record('LVLI', 2048,
            [edid('L'), sub('LVLD', bytes(1)), sub('LLCT', bytes([1])), lvlo(1, 2304, 1)]), self.lvl(2048, sky1))
        at(b'LVLF' not in dict(rec4['subs']))
        with self.assertRaises(cp.Skip):
            cp._lvl_apply_forward_a({'entries': []}, {'subs': []}, _jl(
                '[{"sub":"COCT","loser":"a","reason":"SINGLE_LOSER"},{"sub":"XYZ","loser":"a","reason":"SINGLE_LOSER"}]'),
                lambda pk: {}, {'a': 0}, None, [])

class Versioning(TC):

    def test_version_and_digest_cover_the_new_tables(self):
        at(cp.VERSION >= 2)
        first = cp.rules_digest()
        for tbl, k, val in ((cp.CTDA_FUNCTIONS, 1, 'nn'), (cp.LAYOUT['WEAP'], 'CRDT', ('raw', None))):
            old, tbl[k] = tbl[k], val
            try:
                at(first != cp.rules_digest())
            finally:
                tbl[k] = old
            ae(first, cp.rules_digest())

PATCH_MOD = 'ModOps - Conflict Patch'
PATCH_PLUGIN = 'ModOps - Conflict Patch.esp'
weap = lambda form_id, text: record('WEAP', form_id, [sub('EDID', z(f'Id{form_id & 16777215:X}')), sub('FULL', z(text))])
t12_final_winner_plugin = lambda *records, masters=(): plugin_bytes([group('WEAP', b''.join(records))], masters=masters)

class ConflictPatchFinalWinnerTests(FakeMO2, TC):

    def setUp(self):
        super().setUp()
        self.root = self.base / 'root'
        md(self.root / 'config')
        wjson(self.root / 'config/cht-dictionary.json', _jl('{"entries":{"Iron Sword":"鐵劍","Steel Sword":"鋼劍"}}'), ensure_ascii=False)
        (p := pn(modops, 'ROOT', self.root)).start()
        self.addCleanup(p.stop)
        self.ctx.profile_dir.mkdir()
        self.output = self.mp(tr.FILL_MOD)
        self.write('A', 'A.esp', t12_final_winner_plugin(weap(2048, 'Iron Sword'), weap(2049, 'Steel Sword')))
        self.write('B', 'B.esp', t12_final_winner_plugin(weap(2048, 'Steel Sword')))
        self.write(PATCH_MOD, PATCH_PLUGIN, t12_final_winner_plugin(weap(2048, 'Iron Sword'), masters=['A.esp']))
        modops.write_json(self.mp(PATCH_MOD) / '.modops-generate.json', {'schema': 'modops.conflict-patch-receipt.v1', 'mod': PATCH_MOD})
        self.profile(f'+{PATCH_MOD}\n+B\n+A\n', f'*A.esp\n*B.esp\n*{PATCH_PLUGIN}\n')

    def profile(self, mods, plugins):
        for fn, body in (('modlist.txt', mods), ('plugins.txt', plugins), ('loadorder.txt', plugins.replace('*', ''))):
            put(self.pf(fn), body)

    def write(self, mod, name, data):
        put(self.mp(mod) / name, data)

    def texts(self, path):
        return {(t[1], t[3]): t[5].rstrip(b'\x00').decode() for t in tr.read_plugin_text(Path(path))['texts']}

    def fills(self, dictionary=None, scan=None):
        return tr.build_cht_fill(self.ctx, {'Iron Sword': '鐵劍', 'Steel Sword': '鋼劍'} if dictionary is None else dictionary,
            self.base / 'out' / tr.FILL_NAME, scan=scan or tr.scan_profile(self.ctx))

    def test_skip_set_fill_order_and_fingerprints(self):
        _cx, _m2, wp = self.ctx, self.mo2, t12_final_winner_plugin
        by_src = lambda b: {r['source']: self.texts(r['path']) for r in b['files']}
        b1 = by_src(self.fills())
        ae(({(2049, 'FULL'): '鋼劍'}, {(2048, 'FULL'): '鐵劍'}, {(2048, 'FULL'): '鋼劍'}, {('a.esp', 2048)}),
           (b1['A.esp'], b1[PATCH_PLUGIN], b1['B.esp'], tr.scan_profile(_cx).patch_skip))
        scan = tr.scan_profile(_cx)
        scan.refill_gaps = [{**next(g for g in scan.gaps if g['plugin'] == PATCH_PLUGIN), 'plugin': 'A.esp',
            'parsed': next(i for i, p in enumerate(scan.parsed) if p['name'] == 'A.esp')}]
        b_ref = self.fills(scan=scan)
        bs_ref = by_src(b_ref)
        at((2048, 'FULL') not in bs_ref['A.esp'] and b_ref['skipped']['conflict_patch_wins'] == 1 and bs_ref[PATCH_PLUGIN] == {(2048, 'FULL'): '鐵劍'})
        self.profile('+B\n+A\n', '*A.esp\n*B.esp\n')
        by_no = by_src(self.fills())
        at(by_no['A.esp'] == {(2048, 'FULL'): '鐵劍', (2049, 'FULL'): '鋼劍'} and PATCH_PLUGIN not in by_no)
        self.write('Late', 'Late.esp', wp(weap(2048, 'Iron Sword'), masters=['A.esp']))
        self.profile(f'+Late\n+{PATCH_MOD}\n+B\n+A\n', f'*A.esp\n*B.esp\n*{PATCH_PLUGIN}\n*Late.esp\n')
        ae(set(), tr.scan_profile(_cx).patch_skip)
        self.write('Z', 'Z.esp', wp(weap(2304, 'Iron Sword')))
        self.profile(f'+Z\n+{PATCH_MOD}\n+B\n+A\n', f'*A.esp\n*B.esp\n*{PATCH_PLUGIN}\n*Z.esp\n')
        ae(['A.esp', 'B.esp', 'Z.esp', PATCH_PLUGIN], [r['source'] for r in self.fills()['files']])
        self.profile(f'+{PATCH_MOD}\n+B\n+A\n', f'*A.esp\n*B.esp\n*{PATCH_PLUGIN}\n')
        first = modops.generate_cht_fill(_cx)
        rows = [r.lstrip('*') for r in rtxt(self.pf('plugins.txt')).splitlines()]
        rec = rjson(self.output / '.modops-cht-fill.json')['inputs']['conflict_patch']
        ae((PATCH_PLUGIN, 'ModOps - CHT Fill - ModOps - Conflict Patch.esp', [PATCH_PLUGIN], 1, True),
           (tr.plugin_header(self.output / first['plugins'][-1])['masters'][-1], first['plugins'][-1],
            [n for n, _ in rec['plugins']], rec['records'], modops.generate_cht_fill(_cx)['cached']))
        at(rows.index(PATCH_PLUGIN) < rows.index(first['plugins'][0]) and rows[-len(first['plugins']):] == first['plugins'])
        self.write(PATCH_MOD, PATCH_PLUGIN, wp(weap(2048, 'Iron Sword'), weap(2049, 'Steel Sword'), masters=['A.esp']))
        sec = modops.generate_cht_fill(_cx)
        chg = rjson(self.output / '.modops-cht-fill.json')['inputs']['conflict_patch']
        at(not sec['cached'] and chg['records'] == 2 and rec['skip_sha256'] != chg['skip_sha256'] and rec['plugins'] != chg['plugins']
           and sec['plugins'] == ['ModOps - CHT Fill - B.esp', 'ModOps - CHT Fill - ModOps - Conflict Patch.esp'] and first['plugins'] != sec['plugins'])
        self.write(PATCH_MOD, PATCH_PLUGIN, wp(weap(2048, 'Iron Swore'), masters=['A.esp']))
        af(modops.generate_cht_fill(_cx)['cached'])
        self.profile('+B\n+A\n', '*A.esp\n*B.esp\n')
        modops.generate_cht_fill(_cx)
        ae({'plugins': [], 'records': 0, 'skip_sha256': tr.conflict_patch_digest(set())},
           rjson(self.output / '.modops-cht-fill.json')['inputs']['conflict_patch'])
        self.write('A', 'A.esp', wp(weap(2048, 'Zorkblade of Quux'), weap(2049, 'Steel Sword')))
        self.write(PATCH_MOD, PATCH_PLUGIN, wp(weap(2048, 'Zorkblade of Quux'), masters=['A.esp']))
        self.write('ATr', 'A.esp', wp(weap(2048, '佐克刃之奎'), weap(2049, '鋼劍')))
        self.profile(f'+{PATCH_MOD}\n+B\n+A\n+ATr\n', f'*A.esp\n*B.esp\n*{PATCH_PLUGIN}\n')
        ae({(2048, 'FULL'): '佐克刃之奎'}, by_src(self.fills(dictionary={})).get(PATCH_PLUGIN))
        self.write(PATCH_MOD, '.modops-generate.json', b'{}')
        self.write("Someone's mod", PATCH_PLUGIN, wp(weap(2048, 'Iron Sword'), masters=['A.esp']))
        self.profile("+Someone's mod\n+B\n+A\n", f'*A.esp\n*B.esp\n*{PATCH_PLUGIN}\n')
        ae(set(), tr.scan_profile(_cx).patch_skip)
        rows_fn = lambda fn: [r.lstrip('*') for r in rtxt(self.pf(fn)).splitlines()]
        fa, fb = 'ModOps - CHT Fill - A.esp', 'ModOps - CHT Fill - B.esp'
        for initial, expected in (
            (['A.esp', 'B.esp', fa, fb, ff.PLUGIN], ['A.esp', 'B.esp', PATCH_PLUGIN, fa, fb, ff.PLUGIN]),
            (['A.esp', fa, 'B.esp', 'C.esp', fb, ff.PLUGIN], ['A.esp', fa, 'B.esp', 'C.esp', PATCH_PLUGIN, fb, ff.PLUGIN]),
            (['A.esp', 'B.esp'], ['A.esp', 'B.esp', PATCH_PLUGIN]),
            (['A.esp', PATCH_PLUGIN, fa], ['A.esp', PATCH_PLUGIN, fa])):
            self.profile('+B\n+A\n', ''.join(f'*{n}\n' for n in initial))
            modops._conflict_patch_rows(_cx, [PATCH_PLUGIN])
            ae((expected, expected), (rows_fn('plugins.txt'), rows_fn('loadorder.txt')))
        for names in (['A.esp', fa, PATCH_PLUGIN], ['A.esp', PATCH_PLUGIN, fa]):
            self.write(PATCH_MOD, PATCH_PLUGIN, wp(weap(2048, 'Iron Sword'), masters=['A.esp']))
            like = {'plugin_names': names, 'mods_lowest_first': ['A', PATCH_MOD], 'game_data': None}
            self.profile(f'+{PATCH_MOD}\n+A\n', ''.join(f'*{n}\n' for n in names))
            before = ff.fingerprint(like, _m2, _cx.profile_dir)
            self.write(PATCH_MOD, PATCH_PLUGIN, plugin_bytes([group('NPC_', npc(2048, 'Face'))], masters=['A.esp']))
            at(before != ff.fingerprint(like, _m2, _cx.profile_dir))
        like_np = _jl('{"plugin_names":["A.esp","ModOps - CHT Fill - A.esp","Late.esp"],"mods_lowest_first":["A","Late"],"game_data":null}')
        self.profile('+Late\n+A\n', ''.join(f'*{n}\n' for n in like_np['plugin_names']))
        b_np = ff.fingerprint(like_np, _m2, _cx.profile_dir)
        self.write('Late', 'Late.esp', wp(weap(2304, 'x')))
        ae(b_np, ff.fingerprint(like_np, _m2, _cx.profile_dir))

    def test_patch_won_parent_borrowed_not_reasserted(self):
        world = record('WRLD', 2048, [sub('FULL', z('World'))])
        cell_r = record('CELL', 2049, [sub('FULL', z('Room'))])
        self.write('A', 'A.esp', plugin_bytes([group('WRLD', world + group(u32(2048), cell_r, 1))]))
        self.write('X', 'X.esp', plugin_bytes([group('WRLD', world + group(u32(2048), cell_r + group(u32(2049),
            group(u32(2049), record('REFR', 16779267, [sub('FULL', z('Marker'))]), 8), 6), 1))], masters=['A.esp']))
        self.write(PATCH_MOD, PATCH_PLUGIN, plugin_bytes([group('WRLD', world)], masters=['A.esp']))
        modops.write_json(self.mp(PATCH_MOD) / '.modops-generate.json', {'schema': 'modops.conflict-patch-receipt.v1', 'mod': PATCH_MOD})
        self.profile(f'+{PATCH_MOD}\n+X\n+A\n', f'*A.esp\n*X.esp\n*{PATCH_PLUGIN}\n')

        def kinds(p):
            with open(p, 'rb') as f:
                sz = p.stat().st_size
                return {(k.decode(), fid & 16777215) for _p, k, _f, fid, _e, _d in iter_records(f, sz, read_tes4(f, sz)['start']) if fid}

        def run(dictionary):
            built = self.fills(dictionary=dictionary)
            after = tr.scan_profile(self.ctx, extra=[(Path(r['path']).name, r['path']) for r in built['files']])
            return (built, {r['source']: Path(r['path']) for r in built['files']}, Path(after.record_winners['a.esp', 2048]).name)
        built, by_src, winner = run({'Marker': '標記'})
        ae((['X.esp'], True, tr.FILL_NAME), ([r['source'] for r in built['files']], ('WRLD', 2048) in kinds(by_src['X.esp']), winner))
        built, by_src, winner = run({'Marker': '標記', 'World': '世界'})
        ae((['X.esp', PATCH_PLUGIN], {('WRLD', 2048)}, by_src[PATCH_PLUGIN].name, '世界'),
           ([r['source'] for r in built['files']], kinds(by_src[PATCH_PLUGIN]), winner, self.texts(by_src['X.esp']).get((2048, 'FULL'))))
        self.write('X', 'X.esp', t12_final_winner_plugin(weap(2304, 'Marker')))
        ae(['X.esp'], [r['source'] for r in self.fills(dictionary={'Marker': '標記'})['files']])

    def test_conflict_patch_rows_preserves_modlist_position_and_state(self):
        P, PP = PATCH_MOD, PATCH_PLUGIN
        for initial, expected, plugins in _jl((
            '[[["# header","+A","+P","+B"],["# header","+A","+P","+B"],true],'
            '[["# header","+A","-P","+B"],["# header","+A","-P","+B"],true],'
            '[["# header","+A","+P","+B","-P"],["# header","+A","+P","+B"],true],'
            '[["# comment","+A","+B"],["# comment","+P","+A","+B"],true],'
            '[["# header","+A","+P","+B"],["# header","+A","+B"],false]]'
        )):
            exp = [s.replace('P', P) for s in expected]
            self.profile('\n'.join(s.replace('P', P) for s in initial) + '\n', f'*A.esp\n*{PP}\n')
            modops._conflict_patch_rows(self.ctx, [PP] if plugins else [])
            ae(exp, rtxt(self.pf('modlist.txt')).splitlines())
            pt, lo = rtxt(self.pf('plugins.txt')).splitlines(), rtxt(self.pf('loadorder.txt')).splitlines()
            if plugins and f'+{P}' in exp:
                at(f'*{PP}' in pt and PP in lo)
            else:
                af(any(PP in r for r in pt + lo))

POS = _jl('{"base":0,"a":1,"b":2,"c":3,"d":4}')
HOLDERS = _jl('["base","a","b","c","d"]')
masters = lambda **kw: {k: frozenset(v) for k, v in kw.items()}

class BaseDefinition(TC):

    def test_base_and_untagged_kind(self):
        m = masters(a={'base'}, b={'base', 'a'}, c={'base'}, d={'base', 'a', 'c'})
        ae(('c', 'a', 'base', 'a', 'base'), (R.base_plugin('d', HOLDERS, m, POS), R.base_plugin('b', HOLDERS, m, POS),
            R.base_plugin('c', HOLDERS, m, POS), R.base_plugin('c', HOLDERS, masters(c={'base', 'a', 'd'}), POS),
            R.base_plugin('c', HOLDERS, masters(c=set()), POS)))
        for a, b, kw, exp in (((1,), (1,), {}, 'A'), ((2,), (1,), {}, 'B'), (None, None, {}, 'A'),
                              (None, (1,), {}, 'B'), (1, 2, {'equal': lambda x, y: True}, 'A')):
            ae(exp, R.untagged_kind(a, b, **kw))

class RuleA(TC):

    def test_resolve_a_cases(self):
        for name, losers, m, want in _jl((
            '[["winner_masters",["b"],{"d":["base","b"]},null],'
            '["skipped_no_block",["a","b"],{"d":["base","b"]},["a","SINGLE_LOSER"]],'
            '["last",["b","c"],{"d":["base"]},["c","LAST_IN_LOAD_ORDER"]],'
            '["mastering_loser",["b","c"],{"d":["base"],"c":["base","b"]},["c","LAST_IN_LOAD_ORDER"]]]'
        )):
            with self.subTest(name=name):
                ae(tuple(want) if want else (None, 'SINGLE_LOSER'), R.resolve_a('d', losers, masters(**m), POS))

class GroupClassification(TC):
    ROW_TAG = {'tagged': True, 'tag_whitelisted': True}
    ROW_PLAIN = {'tagged': False, 'pure_add': False}

    def classify(self, sub, kind, rows, m=None, rtype='NPC_', **kw):
        return R.classify_group(rtype, sub, 'd', kind, rows, m or masters(d={'base'}), POS, **kw)

    def test_classification_rules(self):
        row = {'tagged': False, 'pure_add': True}
        out = self.classify('KWDA', 'A', {'b': dict(self.ROW_PLAIN), 'c': dict(self.ROW_PLAIN)}, masters(d={'base'}), rtype='ARMO')
        ae(((R.FORWARD_A, 'LAST_IN_LOAD_ORDER'), (R.KEPT, 'SUPERSEDED_BY_OTHER_LOSER')), (out['c'], out['b']))
        rmap = {'tag': self.ROW_TAG, 'plain': self.ROW_PLAIN, 'add': row, 'def': {'tagged': True, 'tag_whitelisted': False}}
        for sub_k, kind, rname, m_arg, rtype, kw, cls_n, reason in _jl((
            '[["KWDA","A","tag",["base","b"],"ARMO",{},"KEPT","WINNER_MASTERS_LOSER"],'
            '["KWDA","B","tag",null,"ARMO",{},"FORWARD_TAGGED","TAG"],'
            '["DNAM","B","def",null,"NPC_",{},"NEEDS_PATCH","TAG_GROUP_DEFERRED"],'
            '["DNAM","A","plain",null,"NPC_",{},"NEEDS_PATCH","A_GROUP_NOT_WHITELISTED"],'
            '["KWDA","B","add",null,"ARMO",{},"FORWARD_A","B_PURE_ADDITION"],'
            '["DATA","B","add",null,"ARMO",{"group_whitelisted":true},"NEEDS_PATCH","B_BOTH_CHANGED"],'
            '["KWDA","B","plain",null,"ARMO",{},"NEEDS_PATCH","B_BOTH_CHANGED"],'
            '["VMAD","A","plain",null,"NPC_",{"group_whitelisted":true},"NEEDS_PATCH","VMAD_REPORT_ONLY"],'
            '["FULL","A","plain",null,"NPC_",{"group_whitelisted":true},"KEPT","NAMES_TEXT_WITHOUT_TAG"],'
            '["DESC","A","plain",null,"NPC_",{"group_whitelisted":true},"KEPT","NAMES_TEXT_WITHOUT_TAG"]]'
        )):
            ae((getattr(R, cls_n), reason), self.classify(sub_k, kind, {'b': dict(rmap[rname])},
                masters(d=m_arg) if m_arg else None, rtype=rtype, **kw)['b'])

    def test_whitelist_and_partial_tag_invariants(self):
        for rtype, sub, exp in _jl((
            '[["ARMO","KWDA",true],["CELL","XCLR",true],["CELL","XCCM",true],["CELL","XCLL",true],["CEL'
            'L","LTMP",true],["CELL","DATA",false],["CELL","XCLW",false],["CELL","XCWT",false],["NPC_",'
            '"DNAM",false],["NPC_","~FLAGS",false]]'
        )):
            ae(exp, R.whitelisted(rtype, sub), (rtype, sub))
        at(not R.whitelisted('CELL', 'XCCM', ['Keywords']) and 'C.Water' not in R.WHITELIST_TAGS and 'C.Light' in R.WHITELIST_TAGS)
        for tag in R.WHITELIST_TAGS:
            ain(bt.TAG_FACTS[tag]['phase1'], ('SAFE', 'SAFE_IF'), tag)
            if bt.TAG_FACTS[tag]['partial_subrecord']:
                whole = R.PARTIAL_TAG_WHOLE_SUBRECORDS[tag]
                for types, subs in bt.TAG_COVERAGE[tag]:
                    for rtype in types:
                        for sub in subs:
                            ae(sub in whole, R.whitelisted(rtype, sub, [tag]), (tag, rtype, sub))
        allowed = {('CELL', n) for names in R.PARTIAL_TAG_WHOLE_SUBRECORDS.values() for n in names}
        seen = 0
        for tag, rows in bt.TAG_COVERAGE.items():
            if not bt.TAG_FACTS[tag]['partial_subrecord']:
                continue
            for types, subs in rows:
                at(types is not None and subs is not None, tag)
                for rtype in types:
                    for sub in subs:
                        seen += 1
                        ae((rtype, sub) in allowed, R.whitelisted(rtype, sub), (tag, rtype, sub))
        at(seen > 100)

    def test_deletion_pure_addition_and_record_class(self):
        ae((R.FORWARD_A, R.FORWARD_TAGGED, R.NEEDS_PATCH, R.KEPT), (R.record_class([R.KEPT, R.FORWARD_A]),
            R.record_class([R.FORWARD_A, R.FORWARD_TAGGED]), R.record_class([R.KEPT, R.NEEDS_PATCH, R.FORWARD_TAGGED]), R.record_class([])))
        at(R.pure_addition({1, 2}, {1}, {1}) and not R.pure_addition({1, 2}, {1}, {1, 2})
           and not R.pure_addition({2}, {1}, {1}) and not R.pure_addition({1}, {1}, {1}))

class CleaningReaders(TC):

    def test_file_crc32(self):
        with tempfile.TemporaryDirectory() as tmp:
            put((p := Path(tmp) / 'x.bin'), b'hello world' * 1000)
            ae(zlib.crc32(b'hello world' * 1000) & 4294967295, bt.file_crc32(p))

FIXTURE = (
    "# header comment\nprelude:\n  common:\n"
    "    - &patchProvided {type: say, content: 'A patch for {0} is available: {1}'}\n"
    "    - &alreadyInX {type: error, content: 'Delete. Already included in {0}.'}\n"
    "bash_tags: [Delev, Relev, Names]\nplugins:\n  - name: 'Base.esm'\n    tag:\n"
    "      - Delev\n      - -Names\n      - {name: Stats, condition: 'active(\"Extra.esp\")'}\n"
    "      - {name: Text, condition: 'version(\"Extra.esp\", >=, \"9.0\")'}\n"
    "  - name: 'Mod A.esp'\n    tag: [ Relev, Names ]\n    req: [ 'Base.esm' ]\n"
    "    inc: [{name: 'Mod B.esp', display: '[Mod B](https://www.nexusmods.com/skyrimspecialedition/mods/4242/)'}]\n"
    "    after: [ 'Base.esm' ]\n    msg:\n      - <<: *patchProvided\n"
    "        subs: ['Mod A', '[Mod A - Mod B Patch](https://www.nexusmods.com/skyrimspecialedition/mods/777/)']\n"
    "        condition: 'active(\"Mod B.esp\") and not active(\"Mod A - Mod B Patch.esp\")'\n      - *alreadyInX\n"
    "  - name: 'Mod C(Fix)?\\.esp'\n    tag: [ Invent.Add ]\n    msg:\n      - type: warn\n"
    "        content: 'a long message\n          that continues on the next line'\n"
    "        condition: 'file(\"SKSE/Plugins/c.dll\")'\n  - name: 'Mod C.esp'\n    tag: [ -Invent.Add, Keywords ]\n"
)

def tes4_with_snam(text, localized=False):
    desc = b'SNAM' + _sp('<H', len(text) + 1) + text.encode() + b'\x00'
    body = b'HEDR' + _sp('<H', 12) + _sp('<fII', 1.71, 0, 2048) + desc
    return b'TES4' + _sp('<IIIII', len(body), 128 if localized else 0, 0, 0, 0) + body

class YamlSubset(TC):

    def setUp(self):
        self.ml = bt.Masterlist(bt.parse_yaml(FIXTURE))

    def test_plugins_tags_messages_and_metadata(self):
        ae((['Delev', 'Relev', 'Names'], _jl('["Base.esm","Mod A.esp","Mod C(Fix)?\\\\.esp","Mod C.esp"]'), _jl('[false,false,true,false]')),
           (self.ml.bash_tags, [p.name for p in self.ml.plugins], [p.regex for p in self.ml.plugins]))
        tags = {t.name: t for t in self.ml.plugins[0].tags}
        at(tags['Names'].remove and not tags['Delev'].remove
           and ('active("Extra.esp")', ['Relev', 'Names']) == (tags['Stats'].condition, [t.name for t in self.ml.plugins[1].tags]))
        first, second = (a := self.ml.plugins[1]).messages
        urls = bt.message_urls(first.text)
        ae(_jl((
            '["say","error","Delete. Already included in {0}.",'
            '"A patch for Mod A is available: [Mod A - Mod B Patch](https://www.nexusmods.com/skyrimspecialedition/mods/777/)",'
            '1,777,"skyrimspecialedition","Base.esm","Base.esm","Mod B.esp","a long message that continues on the next line"]'
        )), [first.kind, second.kind, second.text, first.text, len(urls), urls[0]['nexus_mod_id'], urls[0]['nexus_game'],
             a.req[0]['name'], a.after[0]['name'], a.inc[0]['name'], self.ml.plugins[2].messages[0].content])
        ain('nexusmods.com', a.inc[0]['display'])

    def test_matching_tags_for(self):
        names = lambda n: [e.name for e in self.ml.entries_for(n)]
        ae(_jl('[["Mod C(Fix)?\\\\.esp","Mod C.esp"],["Mod C(Fix)?\\\\.esp"],[],["Base.esm"]]'),
           [names(n) for n in ('mod c.esp', 'Mod CFix.esp', 'Mod CFix.esp.bak', 'BASE.ESM')])
        got = bt.tags_for(self.ml, 'Mod C.esp', bt.ConditionContext(active=['Extra.esp'], files=lambda _p: False))
        on = bt.tags_for(self.ml, 'Base.esm', bt.ConditionContext(active=['Extra.esp']))
        off = bt.tags_for(self.ml, 'Base.esm', bt.ConditionContext(active=[]))
        ae((({'Keywords'}, {'Invent.Add'}), ({'Delev', 'Stats'}, {'Names'}, {'Text'}), {'Delev'}),
           ((got['add'], got['remove']), (on['add'], on['remove'], on['unknown']), off['add']))
        at('Stats' not in off['unknown'])
        got2 = bt.tags_for(bt.Masterlist(bt.parse_yaml(
            "plugins:\n  - name: 'O.esp'\n    tag:\n      - Names\n      - Text\n"
            "      - name: -Names\n        condition: 'version(\"X.esp\", >=, \"9\")'\n")), 'O.esp', bt.ConditionContext(active=[]))
        ae(({'Text'}, {'Names'}, set()), (got2['add'], got2['unknown'], got2['remove']))

    def test_flow_mapping_and_errors(self):
        ae(_jl('{"a":{"x":1,"y":"two","z":["p","q"]},"b":true,"c":[1,null]}'),
           bt.parse_yaml("a: { x: 1, y: 'two', z: [ 'p', q ] }\nb: true\nc:\n  - 1\n  - ~\n"))
        for bad in ('a: |\n  text\n', "a: 'open\n"):
            with self.assertRaises(bt.MasterlistError):
                bt.parse_yaml(bad)

class Conditions(TC):

    def ctx(self, **kw):
        return bt.ConditionContext(active=kw.pop('active', ['A.esp', 'B.esp', 'ccXYZ001.esl']), **kw)

    def test_boolean_regex_and_unknown_logic(self):
        c = self.ctx()
        for expr, exp in _jl((
            '[["active(\\"a.esp\\")",true],["not active(\\"zz.esp\\")",true],'
            '["active(\\"zz.esp\\") or active(\\"b.esp\\") and active(\\"a.esp\\")",true],'
            '["(active(\\"zz.esp\\") or active(\\"b.esp\\")) and active(\\"zz.esp\\")",false],["",true],[null,true],'
            '["active(\\"cc[A-Z]{3}\\\\d{3}\\\\.es[lm]\\")",true],["many_active(\\"[AB]\\\\.esp\\")",true],'
            '["many_active(\\"ccXYZ.*\\")",false],["file(\\"x.dll\\")","U"],["frobnicate(\\"x\\")","U"],'
            '["active(\\"a.esp\\" and","U"],["checksum(\\"a.esp\\", ABCD1234)","U"],["is_master(\\"a.esp\\")","U"],'
            '["file(\\"x.dll\\") and active(\\"zz.esp\\")",false],["file(\\"x.dll\\") or active(\\"a.esp\\")",true],'
            '["file(\\"x.dll\\") and active(\\"a.esp\\")","U"],["not file(\\"x.dll\\")","U"]]'
        )):
            self.assertIs(bt.evaluate(expr, c), UNKNOWN if exp == 'U' else exp, expr)
        af(UNKNOWN)

    def test_file_version_checksum_master_and_listing(self):
        c1 = self.ctx(files=lambda p: p.casefold() in {'skse/plugins/a.dll', '../skse64_loader.exe'})
        c2 = self.ctx(files=lambda _p: True, versions=lambda _p: '4.3.1', checksums=lambda _p: 2882343476,
            is_master=lambda n: n == 'A.esp', product_versions=lambda _p: '1.6.1130.0')
        c3 = self.ctx(files=lambda _p: None, list_dir=lambda d: ['Bashed Patch, 0.esp', 'x.esp'] if d == '' else None)
        for c, rows in ((c1, _jl((
            '[["file(\\"SKSE/Plugins/A.dll\\")",true],["readable(\\"../skse64_loader.exe\\")",true],["file(\\"nope.dll\\")",false],'
            '["file(\\"A.esp\\")",true],["version(\\"nope.esp\\", >=, \\"1.0\\")",false],["version(\\"nope.esp\\", <, \\"1.0\\")",true]]'
        ))), (c2, _jl((
            '[["version(\\"A.esp\\", >=, \\"4.3\\")",true],["version(\\"A.esp\\", <, \\"4.3.1\\")",false],'
            '["version(\\"A.esp\\", ==, \\"4.3.1\\")",true],["checksum(\\"A.esp\\", ABCD1234)",true],["checksum(\\"A.esp\\", 11111111)",false],'
            '["is_master(\\"A.esp\\")",true],["is_master(\\"B.esp\\")",false],["product_version(\\"../SkyrimSE.exe\\", >=, \\"1.6.640.0\\")",true]]'
        ))), (c3, _jl((
            '[["file(\\"Bashed Patch.*\\\\.esp\\")",true],["file(\\"Other.*\\\\.esp\\")",false],'
            '["file(\\"sub/Other.*\\\\.esp\\")","U"],["many(\\"[a-z]\\\\.esp|Bashed.*\\")",true]]'
        )))):
            for expr, exp in rows:
                self.assertIs(bt.evaluate(expr, c), UNKNOWN if exp == 'U' else exp, expr)
        for a, b, exp in _jl('[["1.10","1.9",1],["4.3.1","4.3.1",0],["4.3","4.3.0",0],["4.3.1","4.3",1],["1.0a","1.0",-1],["2","10",-1]]'):
            ae(exp, bt.compare_versions(a, b))

class DescriptionTags(TC):

    def test_markers_and_tes4_snam(self):
        ae((['Names', 'Stats', 'Delev'], []), (bt.parse_bash_tags('x {{BASH:Names, Stats}} y {{bash:Delev,Names}}'), bt.parse_bash_tags('no tags')))
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'a.esp'
            for fn, txt, exp in ((bt.read_description_tags, 'Patch for X. {{BASH:Invent.Add,Relev}}', ['Invent.Add', 'Relev']),
                                 (bt.read_description_tags, 'plain description', []),
                                 (bt.description_version, 'A mod.\r\n\r\nVersion: 4.3.8a\r\nRequires 1.6', '4.3.8a'),
                                 (bt.description_version, 'no number here {{BASH:Names}}', None)):
                put(p, tes4_with_snam(txt))
                ae(exp, fn(p))
            put(p, b'NOPE' + b'\x00' * 40)
            with self.assertRaises(ValueError):
                bt.read_description_tags(p)

class Coverage(TC):

    def test_tags_covering_and_corrected_entries(self):
        cover = bt.tags_covering
        ae(['Actors.Spells'], cover(b'NPC_', b'SPLO', ['Actors.Spells', 'Names', 'Relev']))
        ae(['C.RecordFlags'], cover('CELL', bt.HEADER_FLAGS, ['C.RecordFlags']))
        ae([], cover('NPC_', 'VMAD', list(bt.TAG_COVERAGE)))
        for rt, sub_k, tags, exp in _jl((
            '[["LVLI","LVLO",["Relev","Delev","Keywords"],["Relev","Delev"]],["WEAP","FULL",["Names"],["Names"]],'
            '["WEAP","KWDA",["Names","NoMerge","Unknown.Tag"],[]],["CELL","XCLL",["C.Light","C.Water"],["C.Light"]],'
            '["NPC_","SNAM",["Actors.Factions"],["Actors.Factions.Add","Actors.Factions.Change","Actors.Factions.Remove"]],'
            '["NPC_","SNAM",["Factions"],["Actors.Factions.Add","Actors.Factions.Change","Actors.Factions.Remove"]],'
            '["CONT","CNTO",["Invent"],["Invent.Add","Invent.Remove"]],["NPC_","PRKR",["Actors.Perks.Add"],["NPC.Perks.Add"]],'
            '["CELL","XCLC",["C.GridFlags"],["C.ForceHideLand"]],["FACT","XNAM",["Relations"],["Relations.Add","Relations.Change"]],'
            '["CELL","XCLL",["C.SkyLighting"],[]],["CELL","DATA",["C.SkyLighting"],["C.SkyLighting"]],["CELL","DATA",["C.RecordFlags"],[]],'
            '["CELL","DATA",["C.Owner","C.Climate","C.Water","C.MiscFlags"],["C.Owner","C.Climate","C.Water","C.MiscFlags"]],'
            '["CELL","LNAM",["C.Light"],[]],["CELL","LTMP",["C.Light"],["C.Light"]],["SNDR","GNAM",["Sound"],["Sound"]],'
            '["MUSC","SNAM",["Sound"],[]],["COBJ","DATA",["Stats"],[]],["WEAP","DATA",["Stats"],["Stats"]],'
            '["COBJ","CNTO",["Invent.Add"],["Invent.Add"]],["OTFT","INAM",["Invent.Add","Outfits.Add"],["Outfits.Add"]],'
            '["NPC_","SOFT",["NPC.DefaultOutfit"],[]]]'
        )):
            ae(exp, cover(rt, sub_k, tags), (rt, sub_k, tags))
        for sub_k in 'CTDA CNAM SNAM FNAM'.split():
            ae([], cover('SNDR', sub_k, ['Sound']), sub_k)
        for tag in 'Scripts NPC.Eyes NPC.Hair R.Eyes R.Head NpcFacesForceFullImport'.split():
            at(tag not in bt.TAG_COVERAGE)

    def test_partial_facts_phase1_and_layout(self):
        partial = {t for t, f in bt.TAG_FACTS.items() if f['partial_subrecord']}
        for tag in _jl((
            '["Stats","Sound","Graphics","EffectStats","EnchantmentStats","Actors.ACBS","Actors.AIData",'
            '"Actors.Stats","C.Owner","C.Climate","C.Water","C.SkyLighting","C.MiscFlags","C.ForceHideLand",'
            '"R.Stats","R.Skills","R.Body-Size-F","R.Body-Size-M","R.Voice-F","R.Voice-M"]'
        )):
            ain(tag, partial, tag)
        for tag in _jl('["C.RecordFlags","Actors.RecordFlags","Keywords","ObjectBounds","C.Light","C.Regions","C.ImageSpace","Outfits.Add"]'):
            self.assertNotIn(tag, partial, tag)
        ae(set(bt.TAG_COVERAGE), set(bt.TAG_FACTS))
        for tag, facts in bt.TAG_FACTS.items():
            at(facts['merge'] in ('attr', 'entries', 'cell') and facts['phase1'] in (None, 'SAFE', 'SAFE_IF', 'UNSAFE')
               and isinstance(facts['partial_subrecord'], bool) and facts['note'] and facts['src'], tag)
            if facts['phase1'] == 'SAFE':
                af(facts['partial_subrecord'], tag)
                for types, subs in bt.TAG_COVERAGE[tag]:
                    for sub_k in subs:
                        at(any(k in bt.FORMID_LAYOUT for k in [(t, sub_k) for t in sorted(types or [])] + [('*', sub_k)]), (tag, sub_k))
        for alias, targets in bt.TAG_ALIASES.items():
            at(all(t in bt.TAG_COVERAGE for t in targets), alias)
        ae((set(_jl((
            '["Keywords","C.ImageSpace","C.Acoustic","C.Encounter","C.Location","C.Music","C.LockList","C.Regions",'
            '"C.Water","C.Climate","C.Light","Invent.Add","Invent.Remove","Actors.Spells","Actors.AIPackages",'
            '"Factions","Outfits","Relev","Delev","ObjectBounds"]'
        ))), {t for tags in bt.PHASE1_TAGS.values() for t in tags}, 'UNSAFE', 'SAFE'),
           (set(bt.PHASE1_TAGS), {t for t, f in bt.TAG_FACTS.items() if f['phase1']},
            bt.TAG_FACTS['C.Water']['phase1'], bt.TAG_FACTS['Keywords']['phase1']))
        lay = bt.FORMID_LAYOUT
        ae(((4,), 12, (0,), (4,), (), ()), (lay['LVLI', 'LVLO']['fids'], lay['LVLI', 'LVLO']['size'], lay['NPC_', 'SNAM']['fids'],
            lay['*', 'COED']['conditional_fids'], lay['*', 'OBND']['fids'], lay['CELL', 'XCLL']['fids']))
        for key, item in lay.items():
            at(item['src'] and all(off % 4 == 0 for off in item['fids']), key)
            if 'element' in item:
                ae(4, item['element'], key)

class LoadAndResolver(TC):

    def test_pin_and_data_file_resolver(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = (root := Path(tmp)) / 'masterlist.yaml'
            p.write_text(FIXTURE, encoding='utf-8', newline='\n')
            ae(4, len(bt.load_masterlist(p, hashlib.sha256(rbytes(p)).hexdigest()).plugins))
            with self.assertRaises(bt.MasterlistError):
                bt.load_masterlist(p, '0' * 64)
            put(root / 'mod/SKSE/Plugins/A.DLL', b'abc')
            put(root / 'mod/B.esp', b'x')
            put(root / 'game/skse64_loader.exe', b'x')
            res = bt.DataFileResolver([root / 'mod'], root / 'game')
            c = bt.ConditionContext(files=res.files, list_dir=res.list_dir, checksums=res.checksums)
            for expr, exp in _jl((
                '[["file(\\"skse/plugins/a.dll\\")",true],["file(\\"../skse64_loader.exe\\")",true],'
                '["file(\\"SKSE/Plugins/([^\\\\.]+\\\\.dll)\\")",true],["file(\\"missing.dll\\")",false],'
                '["checksum(\\"SKSE/Plugins/A.dll\\", 352441C2)",true]]'
            )):
                self.assertIs(bt.evaluate(expr, c), exp, expr)
