import json, os, unittest
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, modops, put, po, rbytes, rjson, wjson, md, ae, af, at
import modops_done, modops_stability as stability, test_smoke_textures as textures_fixture
from modops_shared import gv, plk, sub2

def _puts(b, m):
    for k, v in m.items():
        put(b / k, v)
_jl = json.loads

def _eq(*a):
    ae(a[:(n := (len(a) // 2))], a[n:])
decisions = lambda ctx, tool: plk(ctx._go_report.get('tools', {}).get(tool, []), 'decision')

class LootReceiptTests(FakeMO2, unittest.TestCase):
    SEED_PLUGINS = '# comment\n*Skyrim.esm\n*Update.esm\n*A.esp\nB.esp\n*C.esl\n'
    SEED_ORDER = 'Skyrim.esm\nUpdate.esm\nA.esp\nB.esp\nC.esl\n'

    def setUp(self):
        super().setUp()
        self.ctx._go_report, self.profile = ({}, self.ctx.profile_dir)
        md(self.profile)
        for n in ('Skyrim.esm', 'Update.esm'):
            put(self.game / 'Data' / n, b'TES4' + n.encode())
        for mod, files in {'Low': {'A.esp': b'low-A', 'B.esp': b'B'}, 'High': {'C.esl': b'C'}}.items():
            self.mp(mod).mkdir()
            for n, d in files.items():
                put(self.mp(mod) / n, d)
        put(self.profile / 'modlist.txt', '+High\n+Low\n')
        self.reset_profile()
        self.data, self.runs, self.root = (self.base / 'loot-data', 0, stability._loot_view_root(self.ctx))
        self.data.mkdir()

    def reset_profile(self):
        _puts(self.profile, {'plugins.txt': self.SEED_PLUGINS, 'loadorder.txt': self.SEED_ORDER})

    def go(self, order='*C.esl\nB.esp\n*A.esp\n'):

        def loot_sort(ctx):
            comm = lambda timeout=None: ((self.root / 'appdata/plugins.txt').write_text(order, 'utf-8') if order else None, ('', ''))[-1]
            with po(stability, 'ensure_loot_data', self.data):
                return stability.loot_sort(ctx, exe=self.base / 'LOOT.exe', runner=lambda c, **k: setattr(self, 'runs', self.runs + 1)
                    or SimpleNamespace(pid=77, returncode=0, communicate=comm))
        return modops.go_loot(self.ctx, loot_sort)

    def test_loot_receipt_caching_invalidation_and_failures(self):
        first = (_0 := self.go)()
        _v1 = self.profile
        sorted_files = [rbytes(_v1 / n) for n in ('plugins.txt', 'loadorder.txt')]
        (_1 := self.reset_profile)()
        second = _0()
        rpath = _v1 / stability.LOOT_RECEIPT
        _eq(1, ['RAN', 'CURRENT'], 'PASS', 'PASS', (receipt := (lambda: rjson(rpath)))()['entries'].popitem()[0], sorted_files, self.runs,
            decisions(self.ctx, 'LOOT'), first['status'], second['status'], second['reused_receipt'],
            [rbytes(_v1 / n) for n in ('plugins.txt', 'loadorder.txt')])
        _1()
        put(self.mp('High/C.esl'), b'regenerated')
        _0()
        _v2 = self.ctx._go_report
        _eq(2, '1 input(s) changed, first: c.esl', self.runs, sub2(sub2(_v2, 'tools', 'LOOT'), -1, 'reason'))
        put(_v1 / 'plugins.txt', self.SEED_PLUGINS.replace('B.esp', '*B.esp'))
        _0()
        put(self.mp('High/New.esp'), b'new')
        _puts(_v1, {'plugins.txt': self.SEED_PLUGINS + 'New.esp\n', 'loadorder.txt': self.SEED_ORDER + 'New.esp\n'})
        _0()
        ae(4, self.runs)
        self.mp('High/New.esp').unlink()
        rpath.unlink(missing_ok=True)
        _1()
        _0()
        _1()
        put(self.game / 'skse64_1_7_104.dll', b'updated SKSE')
        _0()
        ae('1 input(s) changed, first: root/skse64_1_7_104.dll', sub2(sub2(_v2, 'tools', 'LOOT'), -1, 'reason'))
        before = self.runs
        for broken in ('{not json', json.dumps(_jl('{"schema":"other","entries":{}}')),
            json.dumps({'schema': stability.LOOT_RECEIPT_SCHEMA, 'entries': {'x': 1}}), None):
            _1()
            rpath.unlink() if broken is None else rpath.write_text(broken, 'utf-8')
            _0()
        ae(before + 4, self.runs)
        _1()
        data = receipt()
        next(iter(data['entries'].values()))['loadorder_sha256'] = '0' * 64
        wjson(rpath, data)
        _0()
        ae('profile rows differ from the receipted output', sub2(sub2(_v2, 'tools', 'LOOT'), -1, 'reason').split(';')[0])
        rpath.unlink()
        before = self.runs
        _1()
        _eq('FALLBACK', False, _0(order='')['status'], rpath.exists())
        _1()
        _0(order='')
        ae(before + 2, self.runs)

    def test_runtime_logs_and_ini_mtime_vs_content(self):
        put((ini_p := (self.mo2 / 'overwrite/SKSE/Plugins/CompareEquipmentNG.ini')), '[General]\nEnabled=true\n')
        self.go()
        self.reset_profile()
        put(self.game / 'd3dx9_42.log', 'runtime log')
        os.utime(ini_p, ns=((st := ini_p.stat()).st_atime_ns, st.st_mtime_ns + 5000000000))
        self.go()
        _eq(1, ['RAN', 'CURRENT'], self.runs, decisions(self.ctx, 'LOOT'))
        self.reset_profile()
        put(ini_p, '[General]\nEnabled=false\n')
        if (st2 := ini_p.stat()).st_mtime_ns == st.st_mtime_ns + 5000000000:
            os.utime(ini_p, ns=(st2.st_atime_ns, st2.st_mtime_ns + 1000000000))
        self.go()
        _eq(2, '1 input(s) changed, first: skse/plugins/compareequipmentng.ini', self.runs, sub2(sub2(self.ctx._go_report, 'tools', 'LOOT'), -1, 'reason'))

class GeneratorAndOtherSmartToolsTests(FakeMO2, unittest.TestCase):

    def setUp(self):
        super().setUp()
        self.ctx._go_report, self.broken, self.runs = ({}, False, [])
        md(self.ctx.profile_dir)
        put(self.pf('modlist.txt'), '+First\n+Second\n')
        put(self.ctx.catalogue, '{}')
        self.exe = self.base / 'tool.exe'
        put(self.exe, b'tool')
        self.ctx.pandora = self.exe
        self.pandora_out, self.pg_out = (self.mp('Pandora Output'), self.mp('PGPatcher Output'))

    def run_generator(self, ctx, exe, args, label, done_file=None):
        self.runs.append(label)
        if self.broken:
            raise modops.ModopsError('generator died')
        if label == 'Pandora':
            md(self.pandora_out / 'meshes')
            put(self.pandora_out / 'meshes/a.hkx', b'behavior')
        else:
            put(done_file, b'TES4')
            md(self.pg_out / 'textures')
            put(self.pg_out / 'textures/a.dds', b'12345')

    def generate(self, entries, body=None):
        with po(modops, 'find_pgpatcher', self.exe), po(modops, 'run_mo2_generator', se=self.run_generator), po(modops, 'body_receipt_fingerprints',
            {} if body is None else body), po(modops, 'write_profile'):
            return modops.generate(self.ctx, entries)

    def test_pandora_and_pgpatcher_caching(self):
        _0 = self.generate
        p_ent = [self.entry('Pandora Engine')]
        pg_ent = [self.entry('PGPatcher Output', kind='generated'), self.entry('PGPatcher 2.4.0', kind='github', tag='2.4.0')]
        self.broken = True
        self.assertRaises(modops.ModopsError, _0, p_ent)
        af((self.pandora_out / '.modops-generate.json').exists())
        _v0 = self.ctx
        self.broken, self.runs, _v0._go_report = (False, [], {})
        _0(p_ent)
        _0(p_ent)
        _eq(['Pandora'], ['RAN', 'CURRENT'], self.runs, decisions(_v0, 'Pandora'))
        put(self.pandora_out / 'meshes/a.hkx', b'edited')
        _0(p_ent)
        _eq(_jl('["RAN","CURRENT","RAN"]'), 'output files changed', decisions(_v0, 'Pandora'), sub2(sub2(_v0._go_report, 'tools', 'Pandora'), -1, 'reason'))
        (self.pandora_out / 'meshes/a.hkx').unlink()
        _0(p_ent)
        _0(p_ent)
        ae(3, len(self.runs))
        _v0._go_report, self.runs = ({}, [])
        _0(pg_ent, body={'b': '1'})
        _0(pg_ent, body={'b': '1'})
        ae(['PGPatcher'], self.runs)
        self.broken = True
        put(self.exe, b'a newer PGPatcher')
        self.assertRaises(modops.ModopsError, _0, pg_ent, body={'b': '2'})
        self.broken = False
        _v1 = self.pg_out
        ae({'b': '1'}, modops.load_json(_v1 / '.modops-generate.json')['body_inputs'])
        self.runs.pop()
        sub2(_v0._go_report, 'tools', 'PGPatcher').pop()
        _0(pg_ent, body={'b': '2'})
        _eq(2, '1 input(s) changed, first: fact exe_sha256', len(self.runs), sub2(sub2(_v0._go_report, 'tools', 'PGPatcher'), -1, 'reason'))
        for mut in (lambda: (_v1 / 'textures/a.dds').write_bytes(b'1234567'), lambda: (_v1 / 'PGPatcher.esp').write_bytes(b'edited plugin'),
            lambda: (_v1 / 'textures/a.dds').unlink()):
            mut()
            _0(pg_ent, body={'b': '2'})
        _eq(5, _jl('["RAN","CURRENT","RAN","RAN","RAN","RAN"]'), len(self.runs), decisions(_v0, 'PGPatcher'))
        _v0._go_report, self.runs, both = ({}, [], p_ent + pg_ent)
        _0(both, body={'b': '1'})
        self.runs.clear()
        _v0._go_report = {}
        put(self.pf('modlist.txt'), '+First\n+Second\n')
        modops.shutil.rmtree(self.pandora_out)
        modops.shutil.rmtree(_v1)
        _0(both, body={'b': '1'})
        self.pf('modlist.txt').write_text('+ModOps - Face Forward\n+ModOps - CHT Fill\n+ModOps - Conflict Patch\n-ModOps Generated 001_separator\n+DynDOLOD Output - E115\n+TexGen '
            'Output - E114\n+xLODGen Terrain Output - E113\n+Grass Cache\n+First\n+Second\n', 'utf-8')
        _0(both, body={'b': '1'})
        _eq(['Pandora', 'PGPatcher'], ['RAN', 'CURRENT'], ['RAN', 'CURRENT'], self.runs, decisions(_v0, 'Pandora'), decisions(_v0, 'PGPatcher'))
        for rel in ('a.hkx', 'a.nif'):
            put(self.mp('RealThird/meshes') / rel, b'x')
        put(self.pf('modlist.txt'), '+First\n+Second\n+RealThird\n')
        _0(both, body={'b': '1'})
        ae(4, len(self.runs))

    def test_textures_lstring_and_done_report_decisions(self):
        _v0 = self.ctx
        _v0._go_report = {}
        md((folder := self.mp('Mesh Mod/meshes/props')))
        put(folder / 'a.nif', textures_fixture.proper_nif_fixture(b'BSShaderTextureSet\x00textures\\props\\missing.dds\x00'))
        t1 = modops.run_texture_qa(_v0, (ent := [self.entry('Mesh Mod')]))
        t2 = modops.run_texture_qa(_v0, ent)
        ae(((0, 1), True, (1, 0), *gv(t1, 'rows purple_gate'), ['RAN', 'CURRENT']),
            (gv(t1, 'cache_hits cache_misses'), self.pf('modops-textures-cache.json').is_file(), gv(t2, 'cache_hits cache_misses'),
            *gv(t2, 'rows purple_gate'), decisions(_v0, 'textures')))
        old = (folder / 'a.nif').stat()
        put(folder / 'a.nif', textures_fixture.proper_nif_fixture(b'BSShaderTextureSet\x00textures\\props\\other.dds\x00'))
        os.utime(folder / 'a.nif', ns=(old.st_atime_ns, old.st_mtime_ns + 2000000000))
        ae(1, modops.run_texture_qa(_v0, ent)['cache_misses'])
        put(self.pf('modlist.txt'), '+Mod\n')
        self.mp('Mod').mkdir()
        modops.go_lstring_repair(_v0)
        ae(['CURRENT'], decisions(_v0, 'lstring'))
        _v0._go_report = {}
        modops.record_tool(_v0, 'LOOT', 'CURRENT', 'plugins, order, game files and pins unchanged')
        at('CURRENT' == sub2(sub2((shown := modops_done._shown(_v0, _v0._go_report)), 'tool_decisions', 'LOOT'), 0, 'decision')
            and 'LOOT 略過' in modops_done._summary_zh([], modops_done.DONE, {**shown, 'pagefile': {}, 'tier_status': {'1500': 'x'}}))
