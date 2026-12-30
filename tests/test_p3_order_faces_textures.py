import hashlib, io, json, os, struct, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock
import fixture, modops, modops_autogen as ag, modops_conflicts as conflicts, modops_vfs_engine as chk
import modops_faceforward as ff, modops_lstring as ls, modops_stability
import modops_vfs_engine as tx, modops_translate as tr, test_smoke_cht_fill_go as _fill
import test_smoke_textures as _tex, test_t25_lean as _lean
from easynpc_fixture import facegeom, make_bsa
from fixture import FakeMO2, put, pm, po, rbytes, rjson, rtxt, wjson, md, ae, af, ain, at
from modops_vfs_engine import PGPATCHER_RERUN_TOKEN, gate_line, pgpatcher_purple_signature, purple_gate, texture_qa
from test_smoke_sort import real_tes4, tes4
from _helpers import U32 as u32, group, plugin_bytes, record, strings_file, sub, sub as tsub, z
from modops_shared import gv, lmap, mk, plk, sub2

def _puts(b, m):
    for k, v in m.items():
        put(b / k, v)
_f0 = tr.FILL_MOD
_f1 = conflicts.load_order_problems
_f2 = modops.write_json
_f3 = modops.generate_cht_fill
_f4 = ff.RECEIPT
_f5 = io.StringIO
_f6 = ff.SCHEMA
_f7 = modops.require_generator_ownership
_f8 = hashlib.sha256
_jl = json.loads

def _jt(s):
    return tuple(_jl(s))

def _eq(*a):
    ae(a[:(n := (len(a) // 2))], a[n:])
NPC = 2048
RACE = 256
HEAD_DEFAULT = 528
_FP = ff.PLUGIN
_FM = ff.MOD
HEAD_HAIR = 529
OUT = 'NPC Appearances Merged.esp'
acbs = lambda traits=False: bytes(18) + bytes([1 if traits else 0]) + bytes(5)
tint = lambda plugin, form: 'textures\\actors\\character\\facegendata\\facetint\\%s\\%08x.dds' % (plugin, form)
race_record = lambda: [(b'EDID', b'R\x00'), (b'NAM0', b''), (b'MNAM', b''), (b'HEAD', u32(HEAD_DEFAULT)), (b'FNAM', b''), (b'HEAD', u32(HEAD_DEFAULT))]

def npc(face_ftst=768, parts=(HEAD_HAIR,), edid='Tester', traits=False, template=False):
    subs = [(b'EDID', edid.encode() + b'\x00'), (b'ACBS', acbs(traits=traits)), (b'RNAM', u32(RACE))] + ([(b'TPLT', u32(2304))] if template else [])
    return subs + [(b'PNAM', u32(p)) for p in parts] + [(b'FTST', u32(face_ftst)), (b'NAM9', struct.pack('<2f', 0.5, 0.25)), (b'TINI', b'\x02\x00')]

def write_plugin(path, masters, groups, flags=0):
    gs = [group(l, [record(l, f, [sub(t, p) for t, p in s]) for f, s in rs.items()]) for l, rs in groups.items()]
    put(path, plugin_bytes(gs, masters, flags=flags, enc='latin-1'))

class Base(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix='t4_')
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.mods, self.game, self.out = (self.base / 'mods', self.base / 'Data', self.base / 'out')
        self.out.mkdir()
        self.skyrim = {NPC: npc()}
        self.write_game()
        self.names, self.order = _jt('[["Skyrim.esm"],[]]')

    def write_game(self):
        write_plugin(self.game / 'Skyrim.esm', [], {b'RACE': {RACE: race_record()},
            b'HDPT': {HEAD_DEFAULT: [(b'PNAM', u32(0))], HEAD_HAIR: [(b'PNAM', u32(1))]}, b'NPC_': self.skyrim})
        make_bsa(self.game / 'Skyrim - Meshes0.bsa', [facegeom('skyrim.esm', NPC), tint('skyrim.esm', NPC)])

    def output(self, subs, bsa=()):
        write_plugin(self.out / OUT, ['Skyrim.esm'], {b'NPC_': {NPC: subs}})
        if bsa:
            make_bsa(self.out / 'NPC Appearances Merged.bsa', list(bsa))

    def mod(self, name, plugin, subs, bsa=(), loose=()):
        write_plugin(self.mods / name / plugin, ['Skyrim.esm'], {b'NPC_': {NPC: subs}})
        if bsa:
            make_bsa(self.mods / name / (Path(plugin).stem + '.bsa'), list(bsa))
        for rel in loose:
            t = self.mods / name / rel
            put(t, b'x')
        self.order.append(name)
        self.names.append(plugin)
    assess = lambda self, names=None: chk.assess_output(self.out, '', context=mk('mods_dir mods_lowest_first game_data plugin_names output_mod', self.mods,
        self.order, self.game, list(names if names is not None else self.names), 'EasyNPC Output'))

class FaceModelTests(Base):

    def test_a_merged_copy_of_a_part_is_that_part_and_an_odd_npc_leaves_the_plugin(self):
        part = lambda name: [(b'EDID', name + b'\x00'), (b'MODL', b'hair.nif\x00'), (b'PNAM', u32(3))]
        ours = lambda *forms: tuple((16777216 | f for f in forms))
        self.skyrim = {NPC: npc(), NPC + 1: npc(edid='Odd')}
        self.write_game()
        write_plugin(self.mods / 'Faces/Faces.esp', ['Skyrim.esm'], {b'HDPT': {16779344: part(b'HairAsh')},
            b'NPC_': {n: npc(1911, ours(2128)) for n in (NPC, NPC + 1)}})
        for rel in (f(form) for form in (NPC, NPC + 1) for f in (lambda x: facegeom('skyrim.esm', x), lambda x: tint('skyrim.esm', x))):
            fixture.put(self.mods / 'Faces' / rel.replace('\\', '/'), b'x')
        write_plugin(self.out / OUT, ['Skyrim.esm'], {b'HDPT': {16779520: part(b'hairash'), 16779521: part(b'Beard')},
            b'NPC_': {NPC: npc(1911, ours(2304)), NPC + 1: npc(1911, ours(2304, 2305))}})
        with redirect_stdout(_f5()):
            v = chk.assess_and_trim(self.out, '', mk('mods_dir mods_lowest_first game_data plugin_names output_mod', self.mods, ['Faces'], self.game,
                ['Skyrim.esm', 'Faces.esp'], 'EasyNPC Output'))
        _eq((True, ['skyrim.esm:00000801'], {'match': 1}, [('skyrim.esm', '00000800')]), {'skyrim.esm:%06x' % HEAD_DEFAULT},
            (*gv(v, 'complete left_out'), sub2(v, 'face_coverage', 'on'), list(chk.npc_records(self.out / OUT))),
            {k for k in chk.HeadTables({'skyrim.esm': self.game / 'Skyrim.esm'}).race_defaults('skyrim.esm:%06x' % RACE, False)})

    def test_face_model_and_head_tables(self):
        _v0 = self.output
        _v0(npc(parts=(HEAD_HAIR, HEAD_DEFAULT)))
        _eq({'match': 1}, [], (c1 := self.assess()['face_coverage'])['on'], c1['head_candidates'])
        _v0(npc(parts=(530,)))
        at((c2 := self.assess()['face_coverage'])['on'] == {'mismatch': 1} and plk(c2['head_candidates'], 'edid') == ['Tester'] and (c2['tint_only'] == 0)
            and ('PNAM' in sub2(c2, 'head_candidates', 0)['fields']))
        _v0(npc() + [(b'TINI', b'\t\x00')])
        _eq(1, 0, (c3 := self.assess()['face_coverage'])['tint_only'], len(c3['head_candidates']))
        _v0(npc(face_ftst=1911))
        at((v := chk.assess_output(self.out, ''))['complete'] and 'face_coverage' not in v)
        self.skyrim = {NPC: npc(traits=True, template=True)}
        self.write_game()
        _v0(npc(face_ftst=1911, traits=True, template=True))
        _eq({'templated': 1}, False, (c4 := self.assess()['face_coverage'])['on'], c4['regression'])
        write_plugin(self.game / 'Dawnguard.esm', ['Skyrim.esm'], {b'RACE': {RACE: [(b'EDID', b'R\x00'), (b'NAM0', b''), (b'MNAM', b''),
            (b'HEAD', u32(HEAD_HAIR))]}})
        plugins = {'skyrim.esm': self.game / 'Skyrim.esm', 'dawnguard.esm': self.game / 'Dawnguard.esm'}
        for first in ('skyrim.esm', 'dawnguard.esm'):
            (tables := chk.HeadTables(plugins, ['skyrim.esm', 'dawnguard.esm']))._load(first)
            tables._load('dawnguard.esm' if first == 'skyrim.esm' else 'skyrim.esm')
            ae(['skyrim.esm:000211'], tables.race_defaults('skyrim.esm:000100', False), first)

class EngineModelTests(Base):

    def _case(self, setup):
        self.setUp()
        setup()
        return self.assess()

    def test_engine_provider_archive_and_regression_cases(self):
        _0 = self.output
        fg = facegeom('skyrim.esm', NPC)
        ft = tint('skyrim.esm', NPC)
        for setup, check in ((lambda: (self.mod('Faces', 'Faces.esp', npc(face_ftst=1911),
            loose=['meshes/actors/character/facegendata/facegeom/faces.esp/00000800.nif',
            'textures/actors/character/facegendata/facetint/faces.esp/00000800.dds']), _0(npc()), self.names.append(OUT)),
            lambda v: ae(_jt('[{"match":1},{"mismatch":1}]'), gv(v['face_coverage'], 'on off'))),
            (lambda: (self.mod('Faces', 'Faces.esp', npc(face_ftst=1911), bsa=[fg, ft]), _0(npc(face_ftst=1911)), self.names.append(OUT)),
            lambda v: ae(_jt('[{"match":1},{"match":1}]'), gv(v['face_coverage'], 'on off'))),
            (lambda: (self.mod('A', 'A.esp', npc(face_ftst=1793), bsa=[fg, ft]), self.mod('B', 'B.esp', npc(face_ftst=1794), bsa=[fg, ft]),
            _0(npc(face_ftst=1793)), setattr(self, 'names', ['Skyrim.esm', 'B.esp', 'A.esp', OUT])),
            lambda v: ae({'match': 1}, sub2(v, 'face_coverage', 'on'))), (lambda: (_0(npc(face_ftst=1911), [fg, ft]), self.names.append(OUT)),
            lambda v: at(v['complete'] and sub2(v, 'face_coverage', 'on') == {'match': 1})),
            (lambda: (_0(npc(face_ftst=1911)), self.names.append(OUT)), lambda v: at(not v['complete']
            and sub2(v, 'problems', 0).startswith('FACE_COVERAGE_REGRESSION') and (gv(v['face_coverage'],
            'on off') == _jt('[{"mismatch":1},{"match":1}]')))), (lambda: (self.mod('Faces', 'Faces.esp', npc(face_ftst=1911)), _0(npc(face_ftst=1911)),
            self.names.append(OUT)), lambda v: at(v['complete'] and _jt('[1,1,false]') == (sub2(v, 'face_coverage', 'on')['mismatch'],
            sub2(v, 'face_coverage', 'off')['mismatch'], sub2(v, 'face_coverage', 'regression')))),
            (lambda: (_0(npc()), self.mod('Late', 'Late.esp', npc(face_ftst=1365)), setattr(self, 'names', ['Skyrim.esm', OUT, 'Late.esp'])),
            lambda v: ae(1, sub2(v, 'face_coverage', 'overridden_later'))), (lambda: (make_bsa(self.game / 'Skyrim - Meshes0.bsa', [fg]), _0(npc())),
            lambda v: ae({'geom_no_tint': 1}, sub2(v, 'face_coverage', 'on'))), (lambda: (self.mod('Faces', 'Faces.esp', npc(face_ftst=1911),
            loose=['meshes/actors/character/facegendata/facegeom/skyrim.esm/00000800.nif',
            'textures/actors/character/facegendata/facetint/skyrim.esm/00000800.dds']), _0(npc(face_ftst=1365), [fg, ft]), self.names.append(OUT)),
            lambda v: ae({'mismatch': 1}, sub2(v, 'face_coverage', 'on')))):
            check(self._case(setup))
        self.setUp()
        write_plugin(self.game / 'Dawnguard.esm', ['Skyrim.esm'], {b'NPC_': {NPC: npc(face_ftst=1911)}})
        _0(npc(face_ftst=1911))
        ae({'match': 1}, sub2(self.assess(['Skyrim.esm', 'Dawnguard.esm', OUT]), 'face_coverage', 'on'))
        self.setUp()
        write_plugin(self.mods / 'Patch/Patch.esp', ['Skyrim.esm', OUT], {b'NPC_': {NPC: npc(face_ftst=1911)}})
        self.order.append('Patch')
        _0(npc())
        _eq({'mismatch': 1}, {'match': 1}, (c_off := self.assess(['Skyrim.esm', OUT, 'Patch.esp'])['face_coverage'])['on'], c_off['off'])

class FaceForwardTests(Base):
    subs = lambda self, parts, extra=(): [(b'EDID', b'Vamp\x00'), (b'ACBS', acbs()),
        (b'RNAM', u32(RACE))] + [(b'PNAM', u32(p)) for p in parts] + [(b'FTST', u32(768)), (b'NAM9', struct.pack('<2f', 0.1, 0.2)),
        (b'TINI', b'\x05\x00')] + list(extra)

    def setUp(self):
        super().setUp()
        write_plugin(self.mods / 'Patch/Patch.esp', ['Skyrim.esm', 'Gone.esp'], {b'NPC_': {NPC: self.subs([16779264], [(b'SPLO', u32(33556480))])}})
        write_plugin(self.mods / 'Fill/Fill.esp', _jl('["Skyrim.esm","Gone.esp","Patch.esp"]'),
            {b'NPC_': {NPC: self.subs([16779264], [(b'SPLO', u32(50333696)), (b'FULL', '吸血鬼'.encode() + b'\x00')])}})
        self.order, self.names, self.state = (['Patch', 'Fill'], _jl('["Skyrim.esm","Patch.esp","Fill.esp"]'), self.base / 'state.json')

    def load_order(self):
        _puts(self.base, {'modlist.txt': ''.join((f'+{m}\n' for m in reversed(self.order))), 'plugins.txt': ''.join((f'*{n}\n' for n in self.names))})
        return mk('mods_dir mods_lowest_first game_data plugin_names', self.mods, self.order, self.game, self.names)

    def test_detect_copy_rerun_and_canonical_order(self):
        _t0 = self.load_order
        ae([(('skyrim.esm', '00000800'), 'fill.esp', 'skyrim.esm')], [(k, w, s) for k, w, s, _ in ff.detect(ff._load_order(_t0()))])
        _eq('GENERATED', ['skyrim.esm:00000800'], (res := ff.run(_t0(), self.base, self.state))['status'], res['npcs'])
        _v0 = self.mods
        folder = _v0 / _FM
        at(struct.unpack_from('<I', (data := (plugin := (_v0 / _FM / _FP)).read_bytes()), 8)[0] & 512 and ff.owned(folder)
            and (ff.read_tes4(io.BytesIO(data), len(data))['masters'] == _jl('["Skyrim.esm","Gone.esp","Patch.esp","Fill.esp"]')))
        mine = sub2(ff._raw_npcs(plugin, {('skyrim.esm', '00000800')}), ('skyrim.esm', '00000800'), 1)
        at((keep := (lambda subs: [(t, p) for t, p in subs if t not in ff.FACE_TAGS]))(sub2(ff._raw_npcs(_v0 / 'Fill/Fill.esp',
            {('skyrim.esm', '00000800')}), ('skyrim.esm', '00000800'), 1)) == keep(mine) and (b'FULL', b'\xe5\x90\xb8\xe8\xa1\x80\xe9\xac\xbc\x00') in mine
            and ([p for t, p in sub2(chk.npc_records(plugin), ('skyrim.esm', '00000800'), 'face') if t == b'PNAM'] == [b'skyrim.esm:%06x' % HEAD_HAIR])
            and (_f8(data).hexdigest() == sub2(rjson(folder / _f4), 'files', _FP)))
        ae('CURRENT', ff.run(_t0(), self.base, self.state)['status'])
        put(_v0 / 'Patch/Patch.esp', (_v0 / 'Patch/Patch.esp').read_bytes() + b'\x00')
        at('CURRENT' != ff.run(_t0(), self.base, self.state)['status'])
        d = bytearray(rbytes((fill := (_v0 / 'Fill/Fill.esp'))))
        b4 = fill.stat().st_mtime_ns
        d[-1] ^= 1
        put(fill, bytes(d))
        os.utime(fill, ns=(b4 + 10 ** 9, b4 + 10 ** 9))
        at('CURRENT' != ff.run(_t0(), self.base, self.state)['status'])

    def test_registration_localized_order_cleanup_foreign_and_disabled(self):
        _m0 = ff.run
        _t0 = self.base
        _0 = self.load_order
        self.names = self.names + ['ModOps - CHT Fill - Fill.esp']
        _v1 = self.state
        ae('GENERATED', _m0(_0(), _t0, _v1)['status'])
        _v0 = self.mods
        built = (_v0 / _FM / _FP).stat().st_mtime_ns
        self.names = self.names + [_FP, 'Synthesis.esp']
        _eq('CURRENT', built, _m0(_0(), _t0, _v1)['status'], (_v0 / _FM / _FP).stat().st_mtime_ns)
        write_plugin(_v0 / 'Fill/Fill.esp', _jl('["Skyrim.esm","Gone.esp","Patch.esp"]'),
            {b'NPC_': {NPC: self.subs([16779264], [(b'SPLO', u32(50333696)), (b'ZNAM', u32(1)), (b'NAM5', b'AA'), (b'CRIF', b'BBBB')])}})
        _m0(_0(), _t0, _v1)
        subs = sub2(ff._raw_npcs(_v0 / _FM / _FP, {('skyrim.esm', '00000800')}), ('skyrim.esm', '00000800'), 1)
        at([b'EDID', b'ACBS', b'RNAM', b'PNAM', b'SPLO', b'ZNAM', b'NAM5', b'CRIF', b'FTST', b'NAM9', b'TINI'] == [t for t, _ in subs]
            and (_m0(_0(), _t0, _v1, enabled=False)['status'] == 'DISABLED' and (not (_v0 / _FM).exists())))
        _m0(_0(), _t0, _v1)
        for p, m in _jl('[["Patch",["Skyrim.esm"]],["Fill",["Skyrim.esm","Patch.esp"]]]'):
            write_plugin(_v0 / p / (p + '.esp'), m, {b'NPC_': {NPC: self.subs([HEAD_HAIR])}})
        ae(_jt('["NONE_FLAGGED",[],false]'), ((r_none := _m0(_0(), _t0, _v1))['status'], r_none['npcs'], (_v0 / _FM).exists()))
        write_plugin(_v0 / 'Fill/Fill.esp', _jl('["Skyrim.esm","Gone.esp","Patch.esp"]'), {b'NPC_': {NPC: self.subs([16779264])}}, flags=128)
        _eq('UNFIXABLE', [('skyrim.esm:00000800', 'LOCALIZED_WINNER')], False, (r_loc := _m0(_0(), _t0, _v1))['status'], lmap(tuple, r_loc['unfixed']),
            (_v0 / _FM).exists())
        md(_v0 / _FM)
        put(_v0 / _FM / 'owner.txt', 'mine')
        _eq('FOREIGN_FOLDER', True, _m0(_0(), _t0, _v1)['status'], (_v0 / _FM / 'owner.txt').is_file())

class FaceForwardProfileTests(FakeMO2, unittest.TestCase):

    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        light = bytearray(real_tes4())
        struct.pack_into('<I', light, 8, 512)
        for mod, fn, data, receipt in ((_f0, 'AA-Fill.esp', bytes(light), {'schema': 'modops.cht-fill-receipt.v1', 'mod': _f0, 'plugins': ['AA-Fill.esp']}),
            (ff.MOD, 'AA-Forward.esp', tes4(['AA-Fill.esp']), {'schema': _f6, 'mod': ff.MOD, 'plugins': ['AA-Forward.esp']}),
            ('Provider', 'ZZ-Base.esp', real_tes4(), None)):
            d = self.mp(mod)
            d.mkdir()
            put(d / fn, data)
            if receipt:
                _f2(d / ('.modops-cht-fill.json' if mod == _f0 else _f4), receipt)
        self.entries = [self.entry('Provider', plugins=['ZZ-Base.esp'])]
        self.rows('modlist.txt', ['+' + _f0, '+Provider'])
        self.rows('plugins.txt', ['*ZZ-Base.esp', '*AA-Fill.esp'])
        self.rows('loadorder.txt', ['ZZ-Base.esp', 'AA-Fill.esp'])
    rows = lambda self, name, lines: self.pf(name).write_text('\n'.join(lines) + '\n', 'utf-8')

    def test_profile_ordering_disabled_and_failed_run(self):
        _t0 = self.pf
        modops.write_profile(self.ctx, self.entries)
        mods = rtxt(_t0('modlist.txt')).splitlines()
        active = [r[1:] for r in rtxt(_t0('plugins.txt')).splitlines() if r.startswith('*')]
        at('+' + _FM in mods and active == _jl('["ZZ-Base.esp","AA-Fill.esp","AA-Forward.esp"]'))
        self.rows('modlist.txt', ['-' + _FM, '+' + _f0, '+Provider'])
        modops.write_profile(self.ctx, self.entries)
        at('-' + _FM in _t0('modlist.txt').read_text('utf-8').splitlines() and '*AA-Forward.esp' not in _t0('plugins.txt').read_text('utf-8').splitlines())
        self.rows('plugins.txt', ['*ZZ-Base.esp', '*' + _FP, '*AA-Fill.esp'])
        orig = ff.run
        ff.run = lambda *a, **kw: (_ for _ in ()).throw(RuntimeError('simulated'))
        try:
            at(modops.go_face_forward(self.ctx, self.entries) is None)
        finally:
            ff.run = orig
        ae(['*ZZ-Base.esp', _FP, '*AA-Fill.esp'], rtxt(_t0('plugins.txt')).splitlines())

    def test_current_status_repairs_only_out_of_order_profile(self):
        _t0 = self.ctx
        _1 = modops.go_face_forward
        folder = self.mp(_FM)
        _v0 = self.entries
        modops.write_profile(_t0, _v0)
        with po(ff, 'run', (current := _jl('{"status":"CURRENT","changed":false,"npcs":["skyrim.esm:00000800"]}'))), po(modops, 'write_profile',
            wraps=modops.write_profile) as wp:
            _eq('CURRENT', 0, _1(_t0, _v0)['status'], wp.call_count)
        (folder / 'AA-Forward.esp').unlink()
        put(folder / _FP, tes4(['AA-Fill.esp']))
        _f2(folder / _f4, {'schema': _f6, 'mod': _FM, 'plugins': [_FP]})
        (_0 := self.rows)('modlist.txt', ['+' + _f0, '+' + _FM, '+Provider'])
        _0('plugins.txt', ['*ZZ-Base.esp', '*' + _FP, '*AA-Fill.esp'])
        _0('loadorder.txt', ['ZZ-Base.esp', _FP, 'AA-Fill.esp'])
        with po(ff, 'run', current), po(modops, 'write_profile', wraps=modops.write_profile) as wp:
            at((('CURRENT', 1) == (_1(_t0, _v0)['status'], wp.call_count) and wp.call_args.kwargs.get('keep_plugin_order'))
                and (mods := rtxt(self.pf('modlist.txt')).splitlines()).index('+' + _FM) < mods.index('+' + _f0))
            for fn, star in _jl('[["plugins.txt","*"],["loadorder.txt",""]]'):
                rows = rtxt(self.pf(fn)).splitlines()
                at(rows.index(star + 'AA-Fill.esp') < rows.index(star + _FP))
            wp.reset_mock()
            _1(_t0, _v0)
            ae(0, wp.call_count)
            _0('modlist.txt', ['-' + _FM, '+' + _FM, '+' + _f0, '+Provider'])
            _1(_t0, _v0)
            ae(0, wp.call_count)
            wp.reset_mock()
            _1(_t0, _v0)
            ae(0, wp.call_count)
            put(folder / _FP, tes4(['ZZ-Base.esp']))
            _f2(_t0.catalogue, {'entries': []})
            self.mp('Extra').mkdir()
            put(self.mp('Extra') / 'ZZ-Extra.esp', real_tes4())
            entries_extra = _v0 + [self.entry('Extra', plugins=['ZZ-Extra.esp'])]
            _0('modlist.txt', ['+' + _FM, '+Extra', '+Provider'])
            _0('plugins.txt', ['*ZZ-Base.esp', '*' + _FP, '*ZZ-Extra.esp'])
            _0('loadorder.txt', ['ZZ-Base.esp', _FP, 'ZZ-Extra.esp'])
            _1(_t0, entries_extra)
            ae(1, wp.call_count)
            wp.reset_mock()
            _1(_t0, entries_extra)
            ae(0, wp.call_count)
            _f2(folder / _f4, {'schema': _f6, 'mod': _FM, 'plugins': ['  ']})
            _0('plugins.txt', ['*ZZ-Base.esp', '*' + _FP, '*ZZ-Extra.esp'])
            _0('loadorder.txt', ['ZZ-Base.esp', _FP, 'ZZ-Extra.esp'])
            _1(_t0, entries_extra)
            ae(1, wp.call_count)
            for fn, star in _jl('[["plugins.txt","*"],["loadorder.txt",""]]'):
                rows = rtxt(self.pf(fn)).splitlines()
                ae([star + 'ZZ-Base.esp', star + 'ZZ-Extra.esp', star + _FP], rows[-3:])
            wp.reset_mock()
            _1(_t0, entries_extra)
            ae(0, wp.call_count)
            put(folder / _FP, tes4(['AA-Fill.esp']))
            _0('modlist.txt', ['+' + _f0, '+' + _FM, '+Provider'])
            _0('plugins.txt', ['*ZZ-Base.esp', '*' + _FP, '*AA-Fill.esp'])
            _0('loadorder.txt', ['ZZ-Base.esp', _FP, 'AA-Fill.esp'])
            _1(_t0, _v0)
            _eq(1, ['*ZZ-Base.esp', '*AA-Fill.esp', '*' + _FP], wp.call_count, rtxt(self.pf('plugins.txt')).splitlines()[-3:])

class FillViewTests(_fill.ChtFillGoSmoke):

    def test_fill_then_face_forward_then_fill_keeps_the_fill(self):
        _t0 = self.ctx
        first = _f3(_t0)
        (folder := (self.mo2 / 'mods' / _FM)).mkdir()
        put(folder / _FP, plugin_bytes([group('WEAP', record('WEAP', 2048, [tsub('FULL', b'Iron Sword\x00')]))],
            masters=('A.esp', sub2(first, 'plugins', 0))))
        _f2(folder / _f4, {'schema': _f6, 'mod': _FM, 'plugins': [_FP]})
        profile = _t0.profile_dir
        for fn, line, prepend in (('modlist.txt', '+' + _FM, True), ('plugins.txt', '*' + _FP, False), ('loadorder.txt', _FP, False)):
            txt = (profile / fn).read_text('utf-8-sig')
            put(profile / fn, line + '\n' + txt if prepend else txt.rstrip('\n') + '\n' + line + '\n')
        self.set_dictionary(_jl('{"Iron Sword":"鐵劍","Steel Sword":"鋼劍","Extra":"額外"}'))
        put(self.mo2 / 'mods/A/A.esp', plugin_bytes([group('WEAP', record('WEAP', 2048, [tsub('FULL', b'Iron Sword\x00')]) + record('WEAP', 2049,
            [tsub('FULL', b'Extra\x00')]))]))
        second = _f3(_t0)
        third = _f3(_t0)
        mods = rtxt(profile / 'modlist.txt').splitlines()
        for fn in ('plugins.txt', 'loadorder.txt'):
            rows = [r.lstrip('*') for r in rtxt(profile / fn).splitlines()]
            at(all((rows.index(pl) < rows.index(_FP) for pl in second['plugins'])), fn)
        at(not second.get('cached') and third['cached'] and (mods.index('+' + _FM) < mods.index('+' + _f0))
            and ('*' + _FP in rtxt(profile / 'plugins.txt')) and (_FP not in sub2(self.receipt(), 'inputs', 'active_plugins'))
            and (modops.repair_active_masters(_t0) == []))

    def test_fill_tail_order_with_header_face_forward_and_synthesis(self):
        _t0 = self.ctx
        first = _f3(_t0)
        (folder := (self.mo2 / 'mods' / _FM)).mkdir()
        put(folder / _FP, plugin_bytes([group('WEAP', record('WEAP', 2048, [tsub('FULL', b'Iron Sword\x00')]))],
            masters=('A.esp', sub2(first, 'plugins', 0))))
        _f2(folder / _f4, {'schema': _f6, 'mod': _FM, 'plugins': [_FP]})
        profile = _t0.profile_dir
        sep = next((p.name for p in (self.mo2 / 'mods').glob('自動產生*_separator')))

        def scramble(fill_plugins):
            self.profile(f'\n# Generated by Dragon Break Workshop\n+{_f0}\n+{_FM}\n+{_FM}\n-{sep}\n+B\n+A\n',
                '\n'.join(['*A.esp', '*B.esp', '*' + _FP, *('*' + p for p in fill_plugins)]) + '\n')
            put(profile / 'loadorder.txt', '\n'.join(['A.esp', 'B.esp', _FP, *fill_plugins]) + '\n')

        def assert_order(fill_plugins):
            mods = rtxt(profile / 'modlist.txt').splitlines()
            _eq(['', '# Generated by Dragon Break Workshop', '+' + _FM, '+' + _f0], 1, mods[:4], mods.count('+' + _FM))
            for fn in ('plugins.txt', 'loadorder.txt'):
                ff_pos = (rows := [r.lstrip('*') for r in rtxt(profile / fn).splitlines() if r.strip()]).index(_FP)
                at(all((rows.index(pl) < ff_pos for pl in fill_plugins)), fn)
            ae([], modops.repair_active_masters(self.ctx))
        scramble(first['plugins'])
        at((cached := _f3(_t0))['cached'])
        assert_order(cached['plugins'])
        self.set_dictionary(_jl('{"Iron Sword":"鐵劍","Steel Sword":"鋼劍","Extra":"額外"}'))
        put(self.mo2 / 'mods/A/A.esp', plugin_bytes([group('WEAP', record('WEAP', 2048, [tsub('FULL', b'Iron Sword\x00')]) + record('WEAP', 2049,
            [tsub('FULL', b'Extra\x00')]))]))
        scramble(cached['plugins'])
        af((rebuilt := _f3(_t0))['cached'])
        assert_order(rebuilt['plugins'])
        _f2(folder / _f4, {'schema': _f6, 'mod': _FM, 'plugins': ['  ']})
        scramble(rebuilt['plugins'])
        at((fallback := _f3(_t0))['cached'])
        assert_order(fallback['plugins'])
for _name in unittest.TestLoader().getTestCaseNames(_fill.ChtFillGoSmoke):
    setattr(FillViewTests, _name, None)

class ContextAndTextureTests(unittest.TestCase):

    def test_context_and_facegeom_not_loaded(self):
        with tempfile.TemporaryDirectory(prefix='t4c_') as raw:
            base = Path(raw)

            class Ctx:
                profile_dir = base / 'profile'
                mo2 = base / 'MO2'
                game = base / 'Game'
            at(ag._face_context(Ctx, 'EasyNPC Output') is None)
            Ctx.profile_dir.mkdir()
            _puts(Ctx.profile_dir, {'modlist.txt': '+High\n+Low\n-Off\n', 'plugins.txt': '*Skyrim.esm\nOff.esp\n*Mod.esp\n'})
            ae((['Low', 'High'], ['Skyrim.esm', 'Mod.esp'], Ctx.game / 'Data', 'EasyNPC Output'),
                ((ctx := ag._face_context(Ctx, 'EasyNPC Output'))['mods_lowest_first'], *gv(ctx, 'plugin_names game_data output_mod')))
        with tempfile.TemporaryDirectory(prefix='t4t_') as raw:
            fmt = 'meshes/actors/character/facegendata/facegeom/faces.esp/%08x.nif'
            write_plugin((mod := Path(raw)) / 'Faces.esp', ['Skyrim.esm'], {b'NPC_': {16779264: npc(), 2304: npc()}})
            ae(_jt('[null,"FACEGEN_NOT_LOADED",null,null]'), (tx._facegen_not_loaded(fmt % 2048, mod, (memo := {})),
                tx._facegen_not_loaded(fmt % 2304, mod, memo), tx._facegen_not_loaded('meshes/armor/x.nif', mod, memo),
                tx._facegen_not_loaded('meshes/actors/character/facegendata/facegeom/missing.esp/00000800.nif', mod, memo)))
ESM = 1
ESL = 512
LOCALIZED = 128

def plugin(groups=(), masters=(), flags=0):
    data = bytearray(plugin_bytes(list(groups), masters=masters))
    struct.pack_into('<I', data, 8, flags)
    return bytes(data)
avif = lambda fid, text: group('AVIF', record('AVIF', fid, [tsub('FULL', z(text))]))

class Env(FakeMO2):

    def mod(self, name, files):
        for rel, data in files.items():
            p = self.mp(name) / rel
            put(p, data if isinstance(data, bytes) else data.encode())

    def profile(self, mods_high_first, plugins, active=True):
        md(self.ctx.profile_dir)
        put(self.pf('modlist.txt'), '# header\n' + ''.join((f'+{m}\n' for m in mods_high_first)))
        put(self.pf('plugins.txt'), '# header\n' + ''.join((f"{('*' if active else '')}{p}\n" for p in plugins)))
        put(self.pf('loadorder.txt'), ''.join((f'{p}\n' for p in plugins)))
    visible = lambda self: conflicts.plugin_paths(self.mo2, self.game, conflicts.ordered_mods(self.ctx.profile_dir))

class EffectiveOrder(Env, unittest.TestCase):

    def test_effective_order_fallback_and_sort_plugins(self):
        self.mod('Adamant', {'Adamant.esp': plugin()})
        self.mod('USSEP', {'unofficial skyrim special edition patch.esp': plugin(flags=ESM)})
        self.mod('Pack', {'Light.esl': plugin(flags=ESL), 'Late.esm': plugin()})
        self.profile(_jl('["Pack","USSEP","Adamant"]'), _jl('["Adamant.esp","unofficial skyrim special edition patch.esp","Late.esm","Light.esl"]'))
        ae(_jl('["unofficial skyrim special edition patch.esp","Late.esm","Light.esl","Adamant.esp"]'),
            conflicts.effective_load_order(conflicts.read_plugin_list(self.pf('plugins.txt'), active_only=True), self.visible()))
        at((conflicts.is_master_plugin('X.ESM') and (not conflicts.is_master_plugin('X.esp', self.base / 'missing.esp')))
            and (order := modops.sort_plugins(self.ctx, [self.entry('Adamant', plugins=['Adamant.esp'], priority=1),
            self.entry('USSEP', plugins=['unofficial skyrim special edition patch.esp'], priority=2)],
            ['Adamant', 'USSEP'])).index('unofficial skyrim special edition patch.esp') < order.index('Adamant.esp'))

class WinnerResolution(Env, unittest.TestCase):

    def setUp(self):
        super().setUp()
        self.mod('Adamant', {'Adamant.esp': plugin([avif(1114, 'Destruction')], ['Skyrim.esm'])})
        self.mod('USSEP', {'unofficial skyrim special edition patch.esp': plugin([avif(1114, '毀滅系法術')], ['Skyrim.esm'], flags=ESM)})
        self.profile(['USSEP', 'Adamant'], ['Adamant.esp', 'unofficial skyrim special edition patch.esp'])

    def test_winner_resolution_fill_and_unlisted_gap(self):
        sc = tr.scan_profile(self.ctx)
        ae(_jt('[["unofficial skyrim special edition patch.esp","Adamant.esp"],["Destruction"],"Adamant.esp"]'),
            ([p['name'] for p in sc.parsed if p['name'] != 'Skyrim.esm'], plk(sc.gaps, 'text'), sub2(sc.parsed, sub2(sc.gaps, 0, 'parsed'), 'name')))
        wjson((hand := (self.base / 'hand.json')), {'entries': {'Destruction': '毀滅系法術'}})
        ae(_jt('[1,1,0]'), (sub2((res := tr.cht_pipeline(self.ctx, self.base / 'o2', hand)), 'coverage', 'before')['EN'], sub2(res, 'fill', 'records'),
            sub2(res, 'coverage', 'after')['EN']))
        self.mod('Adamant', {'Adamant.esp': plugin([avif(1114, 'Zzzz Unlisted Skill')], ['Skyrim.esm'])})
        self.mod('USSEP', {'unofficial skyrim special edition patch.esp': plugin([avif(1114, '未列出')], ['Skyrim.esm'], flags=ESM)})
        ae(['Zzzz Unlisted Skill'], plk(tr.scan_profile(self.ctx).gaps, 'text'))

class LoadOrderValidator(Env, unittest.TestCase):

    def setUp(self):
        super().setUp()
        for m, kw in (_jt('["A",{"masters":["B.esp"]}]'), ('B', {}), ('M', {'flags': ESM})):
            self.mod(m, {f'{m}.esp': plugin(**kw)})

    def problems(self, order):
        self.profile(_jl('["M","B","A"]'), order)
        return _f1(self.ctx.profile_dir, self.visible())

    def test_validator_cases(self):
        ae([], self.problems(_jl('["M.esp","B.esp","A.esp"]')))
        at((len((p_m := self.problems(_jl('["B.esp","M.esp","A.esp"]')))) == 1 and 'M.esp is master-flagged but listed after non-master B.esp' in p_m[0])
            and ['A.esp loads before its master B.esp in the effective load order'] == self.problems(_jl('["M.esp","A.esp","B.esp"]')))
        self.profile(_jl('["M","B","A"]'), ['B.esp', 'M.esp'], active=False)
        ae([], _f1(self.ctx.profile_dir, self.visible()))
        self.profile(_jl('["M","B","A"]'), _jl('["B.esp","M.esp","A.esp"]'))
        with self.assertRaises(modops.ModopsError) as caught:
            modops.require_valid_load_order(self.ctx)
        at('invalid load order' in str(caught.exception) and (not rjson(self.pf('modops-load-order.json'))['valid']))
        self.profile(_jl('["M","B","A"]'), _jl('["M.esp","B.esp","A.esp"]'))
        modops.require_valid_load_order(self.ctx)

class LstringHeaderFlags(Env, unittest.TestCase):
    flags_of = lambda self, data: struct.unpack_from('<I', data, 8)[0]

    def test_repair_keeps_esm_and_esl(self):
        self.mod('CHT Pack', {'X.esp': plugin([avif(2048, 'Hello')], flags=ESM | ESL | LOCALIZED)})
        _eq(['all_inline_localized'], ESM | ESL, plk((r1 := ls.find_defects(self.mo2, ['CHT Pack'])), 'class'),
            self.flags_of(ls.repair_row(self.mo2, ['CHT Pack'], r1[0])['X.esp']))
        self.mod('CHT Pack', {'X.esp': plugin([group('AVIF', record('AVIF', 2048, [tsub('FULL', b'Hello\x00')]) + record('AVIF', 2049,
            [tsub('FULL', b'\x05\x00\x00\x00')]))], flags=ESM | ESL | LOCALIZED), 'Strings/X_english.STRINGS': strings_file([(5, 'Existing')])})
        _eq(['inline_in_localized'], ESM | ESL | LOCALIZED, plk((r2 := ls.find_defects(self.mo2, ['CHT Pack'])), 'class'),
            self.flags_of(ls.repair_row(self.mo2, ['CHT Pack'], r2[0])['X.esp']))

class GeneratorOwnership(Env, unittest.TestCase):
    NAME = 'NPC Appearances Merged.esp'

    def easynpc(self, data=None):
        data = data or plugin([avif(2304, 'Fresh')], ['Skyrim.esm'])
        self.mod('EasyNPC Output', {self.NAME: data, '.modops-autogen.json': json.dumps({'schema': 'modops.easynpc-auto.v1',
            'files': {self.NAME: _f8(data).hexdigest()}})})
    stale = lambda self: self.mod('zz - Stale CHT Overlay', {self.NAME: plugin([avif(2304, 'Old')], ['Skyrim.esm'])})

    def test_generator_ownership_and_stale_hiding(self):
        _t0 = self.ctx
        _v0 = self.NAME
        self.mod('zz - Stale CHT Overlay', {_v0: plugin([avif(2048, 'Hello')], flags=LOCALIZED)})
        ae([], ls.find_defects(self.mo2, ['zz - Stale CHT Overlay']))
        self.easynpc()
        self.mod('zz - Stale CHT Overlay', {_v0: (bad := plugin([avif(2048, 'Hello')], flags=LOCALIZED)), 'Other.esp': bad})
        ae(['Other.esp'], plk(ls.find_defects(self.mo2, ['EasyNPC Output', 'zz - Stale CHT Overlay']), 'plugin'))
        self.stale()
        wjson((hand := (self.base / 'hand.json')), _jl('{"entries":{"Fresh":"新鮮","Old":"舊的"}}'))
        self.profile(['zz - Stale CHT Overlay', 'EasyNPC Output'], [_v0])
        _eq(0, {'generator_output_not_owned': 1}, sub2((sr := tr.cht_pipeline(_t0, self.base / 'o1', hand)), 'fill', 'records'),
            sub2(sr, 'fill', 'skipped')['by_reason'])
        self.profile(['EasyNPC Output', 'zz - Stale CHT Overlay'], [_v0])
        ae(1, sub2(tr.cht_pipeline(_t0, self.base / 'o2', hand), 'fill', 'records'))
        self.profile(['zz - Stale CHT Overlay', 'EasyNPC Output'], [_v0])
        with self.assertRaises(modops.ModopsError) as c1:
            _f7(_t0)
        ain('not by its generator', str(c1.exception))
        rows = modops.hide_stale_generator_copies(_t0)
        _eq([('zz - Stale CHT Overlay', _v0)], False, True, [gv(r, 'mod plugin') for r in rows],
            ((stale_dir := self.mp('zz - Stale CHT Overlay')) / _v0).exists(), (stale_dir / (_v0 + '.mohidden')).is_file())
        _f7(_t0)
        ae([], modops.hide_stale_generator_copies(_t0))
        put(self.mp('EasyNPC Output') / _v0, b'tampered')
        self.profile(['EasyNPC Output'], [_v0])
        with self.assertRaises(modops.ModopsError) as c2:
            _f7(_t0)
        ain('differs from its receipt', str(c2.exception))

class HoistingFirstGoAndDynDolod(Env, unittest.TestCase):
    NAME = 'NPC Appearances Merged.esp'

    def test_hoisting_implicit_and_sort_invisible(self):
        _t1 = self.ctx
        _t0 = self.profile
        self.mod('A', {'A.esp': plugin()})
        self.mod('M', {'M.esp': plugin(masters=['A.esp'], flags=ESM)})
        self.mod('B', {'B.esp': plugin()})
        _t0(_jl('["B","M","A"]'), _jl('["A.esp","B.esp","M.esp"]'))
        _eq({'a.esp'}, _jl('["A.esp","M.esp","B.esp"]'), conflicts.hoisted_plugins(_jl('["A.esp","B.esp","M.esp"]'), (vis := self.visible())),
            conflicts.effective_load_order(_jl('["A.esp","B.esp","M.esp"]'), vis))
        _t0(_jl('["B","M","A"]'), _jl('["A.esp","M.esp","B.esp"]'))
        ae([], _f1(_t1.profile_dir, vis))
        _t0(['M', 'A'], ['M.esp', 'A.esp'])
        ae(['M.esp loads before its master A.esp in the effective load order'], _f1(_t1.profile_dir, self.visible()))
        at((order := modops.sort_plugins(_t1, [self.entry(n, plugins=[f'{n}.esp']) for n in _jt('["B","A","M"]')],
            _jl('["B","A","M"]'))).index('A.esp') < order.index('M.esp') < order.index('B.esp'))
        _t0(_jl('["B","A","M"]'), order)
        ae([], _f1(_t1.profile_dir, self.visible()))
        _t0(['B'], ['B.esp', 'Missing.esm'])
        _eq([], _jl('["Skyrim.esm","HearthFires.esm","Dragonborn.esm","ccFish.esm","ccCurios.esm","Embers XD.esm"]'), _f1(_t1.profile_dir, self.visible()),
            conflicts.effective_load_order(_jl('["Dragonborn.esm","Embers XD.esm","HearthFires.esm","ccCurios.esm","Skyrim.esm","ccFish.esm"]'), {},
            implicit=_jl('["Skyrim.esm","Update.esm","Dawnguard.esm","HearthFires.esm","Dragonborn.esm","ccFish.esm","ccCurios.esm"]')))

    def test_first_go_sequence_and_dyndolod_ownership(self):
        _t0 = self.mod
        stale = plugin([avif(2304, 'Old')], ['Skyrim.esm'], flags=ESL)
        fresh = plugin([avif(2304, 'Fresh')], ['Skyrim.esm', 'Inigo.esp'])
        _t0('zz - Stale CHT Overlay', {self.NAME: stale})
        _t0('EasyNPC Output', {self.NAME: fresh, '.modops-autogen.json': json.dumps({'files': {self.NAME: _f8(fresh).hexdigest()}})})
        _t0('Inigo', {'Inigo.esp': plugin(masters=['Skyrim.esm'])})
        self.profile((mods := _jl('["zz - Stale CHT Overlay","EasyNPC Output","Inigo"]')), [self.NAME, 'Inigo.esp'])
        ae([], _f1(self.ctx.profile_dir, self.visible()))
        modops.hide_stale_generator_copies(self.ctx)
        ae(1, len(_f1(self.ctx.profile_dir, self.visible())))
        at((order := modops.sort_plugins(self.ctx, [self.entry(m, plugins=[]) for m in reversed(mods)], mods)).index('Inigo.esp') < order.index(self.NAME))
        self.profile(mods, order)
        modops.require_valid_load_order(self.ctx)
        _f7(self.ctx)
        self.setUp()
        _t0('DynDOLOD Output - E115', {'DynDOLOD.esp': (out := plugin([avif(2304, 'Fresh')], ['Skyrim.esm'])), 'Other.esp': out})
        _t0('zz - FastLean', {'DynDOLOD.esp': plugin([avif(2304, 'Old')], ['Skyrim.esm'])})
        ae({'dyndolod.esp'}, set(conflicts.generator_owners(self.mo2 / 'mods')))
        self.profile(['zz - FastLean', 'DynDOLOD Output - E115'], ['DynDOLOD.esp'])
        ae([('zz - FastLean', 'DynDOLOD.esp')], [gv(r, 'mod plugin') for r in modops.hide_stale_generator_copies(self.ctx)])
        _f7(self.ctx)
        wjson((hand := (self.base / 'hand.json')), {'entries': {'Fresh': '新鮮'}})
        self.profile(['DynDOLOD Output - E115'], ['DynDOLOD.esp'])
        ae(1, sub2(tr.cht_pipeline(self.ctx, self.base / 'o', hand), 'fill', 'records'))
        self.setUp()
        _t0('My Generated', {'PGPatcher.esp': plugin(), 'Plain.esp': plugin()})
        _eq({}, {'pgpatcher.esp'}, conflicts.generator_owners(self.mo2 / 'mods'),
            set(conflicts.generator_owners(self.mo2 / 'mods', generated=['My Generated'])))
ALLOWLIST = Path(__file__).resolve().parents[1] / 'config/texture-qa-allowlist.json'
report = lambda rows, status='COMPLETE': {'status': status, 'rows': rows}
purple = lambda mod, mesh='meshes/a.nif': {'severity': 'PURPLE', 'mod': mod, 'mesh': mesh}

class AllowlistData(unittest.TestCase):

    def test_allowlist_entries_rows_and_triaged_mods(self):
        allowed = tx._allowed_texture_references()
        _eq(len(rjson(ALLOWLIST)['entries']), 6, len(allowed), sum((1 for k in allowed if k[0] == 'emissive gemstones 1.0 - subtle')))
        at(len(allowed) > 150 and all((len(r) > 20 for r in allowed.values()))
            and (_jt('["photo mode 3.0.4 1.7.99+","meshes/photomode/fullscreen01.nif","textures/screenshots/screenshot_0.dds"]') in allowed))
        mods = {k[0] for k in allowed}
        at(all((m in mods for m in _jt('["sleepwalking into a nightmare - new daedric prince quest 1.0.9","memorable bounties - witcher inspired quests 1.0.4","lux","azurite we'
            'athers iii"]'))) and (not any(('pgpatcher' in m for m in mods))))

class AllowlistScan(_tex.TextureSmoke):
    LUX_MESH = 'meshes/dlc02/clutter/dlc2darkelflantern01love.nif'

    def test_allowlist_mod_scoped_scan(self):
        res = texture_qa(self.ctx,
            [self.add('Lux', mesh=self.LUX_MESH,
            raw=b'BSShaderTextureSet\x00textures\\effects\\glowsoft01_enbl.dds\x00textures\\effects\\other_n.dds\x00')])
        gate = purple_gate((res2 := texture_qa(self.ctx, [self.add('Some Other Mod', mesh=self.LUX_MESH,
            raw=b'BSShaderTextureSet\x00textures\\effects\\glowsoft01_enbl.dds\x00')])))
        ae(_jt('[1,0,"PASS",1,"FAIL",1]'), (*gv(res, 'allowed_count purple_count'), purple_gate(res)['status'], res2['purple_count'],
            *gv(gate, 'status purple_outside_allowlist')), (res, res2))

class GateTests(unittest.TestCase):

    def test_gate_statuses_and_evidence(self):
        gate = purple_gate(report((rows := [purple('PGPatcher Output'), purple('A'), purple('A', 'meshes/b.nif'), _jl('{"severity":"DEGRADED","mod":"A"}'),
            _jl('{"severity":"UNREACHABLE","mod":"B"}')])))
        partial = purple_gate(report(rows, 'PARTIAL_TIME_LIMIT'))
        line = gate_line(gate)
        base = {**report([]), 'archive_unverified': _jl('[{"path":"x.ba2","reason":"BA2_UNVERIFIED"}]')}
        ae(_jt('["PASS","FAIL",3,1,"UNVERIFIED","UNVERIFIED","UNVERIFIED","UNVERIFIED","PASS"]'),
            (purple_gate(report([]))['status'], *gv(gate, 'status purple_outside_allowlist pgpatcher_purple'), partial['status'],
            purple_gate(None)['status'], purple_gate(base)['status'],
            purple_gate(report(_jl('[{"severity":"UNVERIFIED","mod":"A","reason":"ARCHIVE_OR_PATH_UNVERIFIED"}]')))['status'],
            purple_gate(report([_jl('{"severity":"DEGRADED","mod":"A"}'), {'severity': 'UNVERABLE' if False else 'UNREACHABLE', 'mod': 'A'}]))['status']))
        at('GATE purple outside allowlist 3 FAIL' in line and 'PGPatcher Output 1' in line and ('UNVERIFIED' in gate_line(partial)))

class RunTextureQa(FakeMO2, unittest.TestCase):

    def setUp(self):
        super().setUp()
        md(self.ctx.profile_dir)

    def run_with(self, value):
        out = _f5()
        with pm('modops_vfs_engine.texture_qa', value), redirect_stdout(out):
            return (modops.run_texture_qa(self.ctx, []), out.getvalue())

    def test_go_prints_gate_persists_and_handles_errors(self):
        _, text = self.run_with(mk('schema status purple_count degraded_count unreachable_count scanned_meshes rows', 'modops.textures.v2', 'COMPLETE', 1,
            0, 0, 1, [purple('PGPatcher Output')]))
        saved = rjson(self.pf('modops-textures.json'))
        res, text2 = self.run_with(_jl('{"schema":"modops.textures.v2","status":"COMPLETE","purple_count":0,"degraded_count":3,"unreachable_count":9,"scanned_meshes":1,"rows":['
            ']}'))
        at(('GATE purple outside allowlist 1 FAIL' in text and 'GATE purple outside allowlist 0 PASS' in text2)
            and _jt('["FAIL",1,1,"PASS"]') == (*gv(saved, 'purple_gate purple_outside_allowlist purple_pgpatcher'), res['purple_gate']))
        with pm('modops_vfs_engine.texture_qa', se=OSError('x')), redirect_stdout(_f5()):
            ae('UNVERIFIED', modops.run_texture_qa(self.ctx, [])['purple_gate'])

class CatalogueAndOrder(unittest.TestCase):

    def test_catalogue_exclusions_and_pgpatcher_priority(self):
        from modops_sort import pgpatcher_priority
        entries = _jl((Path(__file__).resolve().parents[1] / 'config/modlist-catalog.json').read_text('utf-8'))['entries']
        allowed = tx._allowed_texture_references()
        mods = {k[0] for k in allowed}
        cozy = next((e for e in entries if e['name'] == 'Cozy Campfires 1.0'))
        kagouti = next((e for e in entries if e['name'].startswith('Kagoutis and Guars- Mihail')))
        mead = next((e for e in entries if e['name'].startswith("Xocco3's Mead")))
        v68 = next((e for e in entries if e['name'].startswith('V68 T0 - Torch Permanent')))
        key = next((k for k in allowed if k[0].startswith('get on with it')))
        got = pgpatcher_priority(_jl('["ModOps - CHT Fill","ModOps - CHT Lstring Repair","A","B","DynDOLOD Output - E115","Mid","EasyNPC Output","Z","PGPatcher Output"]'))
        _eq(8, 8, {'meshes/actors/character/facegendata/facegeom/dawnguard.esm/000093a1.nif',
            'textures/actors/character/facegendata/facetint/dawnguard.esm/000093a1.dds',
            'textures/actors/character/facegendata/facetint/dawnguard.esm/000093a1.tga'}, ['meshes/clutter/common/torchpermanent01.nif'],
            _jl('["ModOps - CHT Fill","ModOps - CHT Lstring Repair","DynDOLOD Output - E115","EasyNPC Output","PGPatcher Output","A","B","Mid","Z"]'),
            ['A', 'B'], got,
            _jl('["TexGen Output - E114","xLODGen Terrain Output - E113","PGPatcher Output","Alpha","EasyNPC Output Backup","DynDOLOD Output Old"]'),
            len(cozy['exclude_files']), len(modops.normalized_exclusions(cozy)), set(modops.normalized_exclusions(kagouti)),
            modops.normalized_exclusions(v68), got, pgpatcher_priority(['A', 'B']), pgpatcher_priority(got),
            pgpatcher_priority(_jl('["Alpha","EasyNPC Output Backup","TexGen Output - E114","xLODGen Terrain Output - E113","DynDOLOD Output Old","PGPatcher Output"]')))
        at('cozy campfires 1.0' not in mods and (not any(('torch permanent' in m for m in mods))) and (mead['enabled'] is False)
            and (mead['keep_installed'] is True) and (mead.get('disabled_reason') or mead['exclude_reason'])
            and (not any((k[0].startswith('xocco3') for k in allowed))) and allowed[key].startswith('unverified, vanilla placement'))

class LocalExclusionAndProfile(FakeMO2, unittest.TestCase):

    def test_local_exclude_files_and_non_local(self):
        for p in ((broken := ((mod := self.mp('Local Torch')) / 'meshes/torch.nif')), (kept := (mod / 'meshes/off.nif')),
            (nexus := self.mp('Nexus Mod/meshes')) / 'a.nif'):
            put(p, b'nif')
        entry = _jl('{"name":"Local Torch","kind":"local","enabled":true,"exclude_files":["meshes/torch.nif"]}')
        with po(modops, 'snapshot') as snap:
            _eq(1, [], len(modops.hide_excluded_local_files(self.ctx, [entry])), modops.hide_excluded_local_files(self.ctx, [entry]))
            snap.assert_called_once()
            ae([broken], snap.call_args.kwargs['mod_files'])
        at(not broken.exists() and rbytes(mod / 'meshes/torch.nif.mohidden') == b'nif' and kept.is_file())
        _eq([], True, modops.hide_excluded_local_files(self.ctx, _jl('[{"name":"Nexus Mod","kind":"nexus","exclude_files":["meshes/a.nif"]}]')),
            (nexus / 'a.nif').is_file())

    def test_write_profile_puts_pgpatcher_output_above_ordinary_mods(self):
        entries = []
        for i, n in enumerate(_jl('["Alpha","Beta","DynDOLOD Output - E115","PGPatcher Output","Gamma"]')):
            md(self.mp(n))
            entries.append(self.entry(n, priority=i, kind='generated' if 'Output' in n else 'local'))
        modops.write_profile(self.ctx, entries)
        at((rows := [l[1:].strip() for l in self.pf('modlist.txt').read_text('utf-8-sig').splitlines() if l[:1] in '+-']).index('DynDOLOD Output - E115') < rows.index('PGPatcher Output'))
        for other in _jl('["Alpha","Beta","Gamma"]'):
            at(rows.index('PGPatcher Output') < rows.index(other))

class LocalHidden(FakeMO2, unittest.TestCase):

    def test_existing_mohidden(self):
        md((folder := self.mp('Local Torch/meshes')))
        row = _jl('{"name":"Local Torch","kind":"local","enabled":true,"exclude_files":["meshes/torch.nif"]}')
        _puts(folder, {'torch.nif': b'new', 'torch.nif.mohidden': b'old'})
        out = _f5()
        with po(modops, 'snapshot') as snap, redirect_stdout(out):
            hidden = modops.hide_excluded_local_files(self.ctx, [row])
        _eq([str(folder / 'torch.nif')], {folder / 'torch.nif', folder / 'torch.nif.mohidden'}, b'new', hidden, set(snap.call_args.kwargs['mod_files']),
            rbytes(folder / 'torch.nif.mohidden'))
        at(not (folder / 'torch.nif').exists() and 'snapshotted, then replaced' in out.getvalue())

class PgpatcherRerunAndLean(_lean.LeanBase, unittest.TestCase):

    def test_signature_and_lean_safety(self):
        with tempfile.TemporaryDirectory() as tmp:
            wjson((p := Path(tmp, 'modops-textures.json')), {'status': 'COMPLETE',
                'rows': [purple('PGPatcher Output', 'meshes/B.nif'), purple('PGPatcher Output', 'meshes/a.nif'), purple('Other')]})
            old = _f8(b'meshes/a.nif\nmeshes/b.nif').hexdigest()
            new = _f8(('meshes/a.nif\nmeshes/b.nif\n' + PGPATCHER_RERUN_TOKEN).encode()).hexdigest()
            at((sig := pgpatcher_purple_signature(tmp)) == new and sig != old)
            wjson(p, {'status': 'COMPLETE', 'rows': [purple('Other')]})
            at(pgpatcher_purple_signature(tmp) is None)
        files = [(mods := (self.mo2 / 'mods')) / 'Has Mesh/meshes/a.nif', mods / 'Has Mesh/textures/a.dds', mods / 'Unlisted Mod/textures/b.dds',
            mods / 'Unlisted Mod/textures/b_n.dds']
        for f in files:
            _lean.touch(f, age=400 * _lean.DAY)
        self.lean()
        data = rjson(self.ctx.profile_dir / 'modops-lean.json')
        at(all((f.is_file() for f in files)) and (not any(('mods' in i['path'].replace('\\', '/').split('/') for i in data['removed']))))
GIB = 2 ** 30

class TextureTierGo(FakeMO2, unittest.TestCase):

    def setUp(self):
        super().setUp()
        md(self.ctx.profile_dir)
        self.entries = [self.entry('Tex Mod', kind='nexus', modid=7, fileid=300, archive='old.7z',
            variants=_jl('{"1K":100,"2K":{"fileid":200,"archive":"two.7z"},"4K":{"fileid":300,"archive":"four.7z"}}')), self.entry('Plain Mod')]
        self.catalog(self.entries)
        self.raw = rbytes(self.base / 'catalog.json')
    facts = lambda self, vram_gib, height: {'vram_bytes': None if vram_gib is None else vram_gib * GIB, 'display_height': height}

    def run_tier(self, hardware):
        rows = modops.read_catalogue(self.ctx)
        out = _f5()
        with po(modops_stability, 'planning_hardware', hardware), redirect_stdout(out):
            modops.go_texture_tier(self.ctx, rows)
        return (rows, out.getvalue())

    def installed(self, fileid):
        f = self.mp('Tex Mod')
        md(f)
        wjson(f / '.modops-install.json', {'fileid': fileid})

    def marked(self):
        self.entries[0]['reinstall'] = '2026-11-25-4k-unpin'
        self.catalog(self.entries)

    def bare_folder(self, meta_fileid=None):
        f = self.mp('Tex Mod')
        md(f)
        put(f / 'textures.dds', b'x')
        if meta_fileid is not None:
            put(f / 'meta.ini', f'[General]\nmodid=7\nfileid={meta_fileid}\n')

    def test_tier_selection_unknown_error_and_stale(self):
        for vram, h, fid, arch, needle in _jl('[[32,2160,300,null,"texture tier 4K"],[12,2160,200,"two.7z","texture tier 2K"],[32,1080,200,"two.7z","texture tier 2K"]]'):
            self.setUp()
            rows, out = self.run_tier(self.facts(vram, h))
            at((tex := next((r for r in rows if r['name'] == 'Tex Mod')))['fileid'] == fid and needle in out and (arch is None or tex['archive'] == arch))
        ae(rbytes(self.base / 'catalog.json'), self.raw)
        before = modops.read_catalogue(self.ctx)
        rows_u, out_u = self.run_tier(self.facts(None, None))
        at((rows_u, self.ctx._texture_tier) == (before, None) and 'unknown' in out_u)
        out_err = _f5()
        with po(modops_stability, 'planning_hardware', se=RuntimeError('boom')), redirect_stdout(out_err):
            tier = modops.go_texture_tier(self.ctx, modops.read_catalogue(self.ctx))
        at((tier, self.ctx._texture_tier) == (None, None) and 'unavailable' in out_err.getvalue())
        self.catalog(self.entries + [self.entry('Stale Mod', kind='nexus', modid=8, fileid=999, variants=_jl('{"2K":200,"4K":300}'))])
        rows_s, out_s = self.run_tier(self.facts(32, 2160))
        at((next((r for r in rows_s if r['name'] == 'Stale Mod'))['fileid'], self.ctx._texture_stale) == _jt('[999,["Stale Mod"]]')
            and '1 stale_variant_map' in out_s)

    def test_install_decisions_optional_4k_and_reinstall_markers(self):
        _m0 = self.run_tier
        _m0(self.facts(12, 1080))
        ae(200, (tex := next((r for r in modops.read_catalogue(self.ctx) if r['name'] == 'Tex Mod')))['fileid'])
        md((folder := self.mp('Tex Mod')))
        wjson(folder / '.modops-install.json', {'fileid': 300, 'install_rule_inputs': modops.install_rule_inputs(self.ctx.rules, tex)})
        with po(modops, 'missing_payload', False), po(modops, '_install_transform_wrong', False), po(modops, '_excluded_payload_reappeared',
            False), po(modops, 'flattened_install', False):
            at(modops.requires_install(self.ctx, tex))
            tex['fileid'] = 300
            wjson(folder / '.modops-install.json', {'fileid': 300, 'install_rule_inputs': modops.install_rule_inputs(self.ctx.rules, tex)})
            af(modops.requires_install(self.ctx, tex))
        self.setUp()
        self.installed(200)
        with po(modops, 'resolve_nexus', {}) as probe:
            rows, _ = _m0(self.facts(32, 2160))
        ae((200, 'two.7z', 0, True, [('Tex Mod', 300)]), ((t_keep := next((r for r in rows if r['name'] == 'Tex Mod')))['fileid'], t_keep['archive'],
            *gv(probe.call_args.kwargs, 'wait_seconds inventory_only'), [gv(o, 'name fileid') for o in self.ctx._texture_optional]))
        fixture.click_page([t_keep], (page := (self.base / 'click.html')), optional=self.ctx._texture_optional)
        at('<h3>畫質升級' in (pt := rtxt(page)) and 'file_id=300' in pt)
        self.setUp()
        self.installed(200)
        with po(modops, 'resolve_nexus', {'Tex Mod': self.base / 'a.7z'}):
            rows_up, _ = _m0(self.facts(32, 2160))
        _eq(300, [], next((r for r in rows_up if r['name'] == 'Tex Mod'))['fileid'], self.ctx._texture_optional)
        self.setUp()
        self.installed(200)
        with po(modops, 'resolve_nexus', se=modops.ModopsError('x')):
            ae(200, next((r for r in _m0(self.facts(32, 2160))[0] if r['name'] == 'Tex Mod'))['fileid'])
        self.ctx.verified_nexus_md5 = {'Other': 'abc'}
        with po(modops, 'resolve_nexus', se=lambda ctx, *a, **k: (setattr(ctx, 'verified_nexus_md5', {}), {})[1]):
            _m0(self.facts(32, 2160))
        ae({'Other': 'abc'}, self.ctx.verified_nexus_md5)
        self.setUp()
        with po(modops, 'resolve_nexus') as probe2:
            rows_cold, _ = _m0(self.facts(32, 2160))
        _eq(300, [], next((r for r in rows_cold if r['name'] == 'Tex Mod'))['fileid'], self.ctx._texture_optional)
        probe2.assert_not_called()
        for setup_fn, nexus_ret, exp_fid, has_reinstall, exp_opt in ((lambda: self.bare_folder(200), {}, 200, False, [300]),
            (lambda: self.bare_folder(), {}, None, False, [300]), (lambda: self.bare_folder(), {'Tex Mod': self.base / 'a.7z'}, 300, True, []),
            (lambda: self.installed(200), {}, 200, False, [300]), (lambda: self.installed(999), {}, None, False, [300])):
            with self.subTest(exp_fid=exp_fid, has_reinstall=has_reinstall, exp_opt=exp_opt):
                self.setUp()
                self.marked()
                setup_fn()
                with po(modops, 'resolve_nexus', nexus_ret):
                    rows_m, _ = _m0(self.facts(32, 2160))
                tm = next((r for r in rows_m if r['name'] == 'Tex Mod'))
                if exp_fid is not None:
                    ae(exp_fid, tm['fileid'])
                _eq(has_reinstall, exp_opt, 'reinstall' in tm, plk(self.ctx._texture_optional, 'fileid'))
                if setup_fn.__code__.co_consts == (None,) and (not nexus_ret):
                    with po(modops, 'missing_payload', False), po(modops, '_install_transform_wrong', False), po(modops, '_excluded_payload_reappeared',
                        False), po(modops, 'flattened_install', False):
                        af(modops.requires_install(self.ctx, tm))
