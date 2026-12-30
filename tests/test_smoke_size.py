import contextlib, inspect, io, json, subprocess, sys, unittest
from pathlib import Path
from unittest import mock
from fixture import CHILD_LIMIT, FakeMO2, modops, po, put, rbytes, rtxt, md, ae, at
from fixture_ess import make_sse_save
import modops_compact
from modops_size import assign_batch_tiers, assign_tier, commit_go_size, counts, describe_go_resize, future_size_entries, profile_size, selected_size, size_policy, sizes_json, tier_budget_table, validate_tier
from modops_shared import plk, plks, sub2
_f0 = modops.load_json
_f1 = modops.read_catalogue
_f2 = modops.ModopsError

def _jt(s):
    return tuple(_jl(s))
_jl = json.loads

def _eq(*a):
    ae(a[:(n := (len(a) // 2))], a[n:])

class SizeUnitsSmoke(FakeMO2, unittest.TestCase):

    def catalogue(self, rows, **scale):
        value = {'schema': 'modops.modlist-catalog.v1', 'entries': rows, 'scale': {'size': 1000, 'size_unit': 500, 'size_base': 1000, 'size_max': 5000,
            'plugin_budget': _jl('{"soft_full":200,"hard_full":254,"reserve_full":10,"light":3800}'), **scale}}
        self.catalog(rows)
        modops.write_catalogue(self.ctx.catalogue, value)
        return value

    def candidate(self, name, **kw):
        return {'name': name, 'kind': 'nexus', 'modid': kw.pop('modid', 55), 'fileid': kw.pop('fileid', 75), 'version': '1', 'file_name': 'Main',
            'file_version': '1', 'plugins': [], 'light': None, 'category': '2 UI, HUD, QoL', 'requires': kw.pop('requires', []), 'cht': None,
            'runtime_evidence': 'unverified', 'why': 'tier test', **kw}

    def test_default_tier_cascade_and_serialization(self):
        _t0 = self.ctx
        _v0 = self.entry
        val = self.catalogue([_v0('Base', priority=0), _v0('Later', tier=1500, priority=1), _v0('Depends', requires=['Later'], priority=2),
            _v0('Patch', patch_for=['Depends'], priority=3), _v0('Independent', priority=4)])
        ae(['Base', 'Independent'], plk(_f1(_t0), 'name'))
        _t0.size = 1500
        _eq({'Base', 'Later', 'Depends', 'Patch', 'Independent'}, 1500, plks(_f1(_t0), 'name'), selected_size(_t0, _f0(_t0.catalogue)))
        before = list(val['entries'])
        modops.write_catalogue(_t0.catalogue, val)
        _eq(before, '1000', 3800, _f0(_t0.catalogue)['entries'], next(iter(counts(val))), modops.plugin_budget_policy(val)['light'])

    def test_size_policy_cli_and_tier_status(self):
        _t0 = self.catalogue
        for scale in _jl('[{"size":999},{"size":1250},{"size_max":500},{"size_unit":1000},{"size":true},{"size_max":9501}]'):
            with self.subTest(scale=scale), self.assertRaises(_f2):
                size_policy({'scale': dict({'size': 1000}, **scale)})
        policy = size_policy({'scale': {'size': 1000}})
        for value in _jl('[999,1250,10500,true]'):
            with self.subTest(value=value), self.assertRaises(_f2):
                validate_tier(value, policy)
        ae((10000, 10000, 10000), (validate_tier(10000, policy), *(size_policy(_jl('{"scale":{"size":10000,"size_max":10000}}'))[k] for k in ('size',
            'size_max'))))
        _t0([(_0 := self.entry)('A'), _0('B', tier=2000)])
        _v0 = self.ctx.catalogue
        before = rbytes(_v0)
        proc = subprocess.run([sys.executable, '-B', str(Path(__file__).resolve().parents[1] / 'tools/modops.py'), 'plan', '--sizes-json', '--catalog',
            str(_v0)], capture_output=True, text=True, timeout=CHILD_LIMIT)
        ae((0, _jl('{"size":1000,"unit":500,"max":5000,"tiers":{"1000":1,"2000":1},"verified_max":1500,"unverified":[2000]}'), before, 1500),
            (proc.returncode, _jl(proc.stdout), rbytes(_v0), sizes_json(_f0(_v0), 1500)['size']), proc.stderr)
        at({'1500': 'UNVERIFIED'} == sizes_json(_t0([_0('A'), _0('B', tier=1500)], tier_status={'1500': 'UNVERIFIED'}))['status']
            and 'status' not in sizes_json(_t0([_0('A')])))
        for bad in _jl('[{"1500":"PASS"},{"1250":"UNVERIFIED"},{"x":"VERIFIED"},[]]'):
            with self.subTest(bad=bad), self.assertRaises(_f2):
                sizes_json(_t0([_0('A')], tier_status=bad))
        _eq({'1000': 1}, {'1000': 1}, counts((v3 := _t0([_0('Current'), _0('DisabledFuture', tier=1500, enabled=False)]))), sizes_json(v3)['tiers'])

    def test_grow_tiers_batch_and_topological_order(self):
        _s0 = self.entry
        policy = size_policy({'scale': {}})
        _eq(1500, 1500, 2000, 4500, 5000, assign_tier((existing := [_s0(f'E{i:04d}') for i in range(1057)]), [], {'name': 'First'}, {}, policy),
            assign_tier(existing, [_s0(f'N{i}', tier=1500) for i in range(442)], {'name': 'Continue'}, {}, policy),
            assign_tier(existing, [_s0(f'N{i}', tier=1500) for i in range(443)], {'name': 'NextUnit'}, {}, policy),
            assign_tier(existing, [], _jl('{"name":"User","tier":4500}'), {}, policy), assign_tier(existing, [], {'name': 'Batch'}, {'tier': 5000}, policy))
        self.catalogue([_s0('Base', category='2 UI, HUD, QoL')])
        out, adds, _, _ = modops.grow_plan(_f0(self.ctx.catalogue), {'entries': [self.candidate('Candidate')]}, ctx=self.ctx)
        at((1000, 2) == (sub2(adds, 0, 'tier'), len(out['entries'])) and 'tier' not in next((e for e in out['entries'] if e['name'] == 'Base')))
        base = [_s0(f'B{i:04d}') for i in range(1499)]
        for batch in _jt('[{"entries":[{"name":"Child","requires":["Target"]},{"name":"Target"}]},{"entries":[{"name":"Target"},{"name":"Child","requires":["Targe'
            't"]}]}]'):
            assigned = assign_batch_tiers(base, batch, policy)
            _eq(1500, 2000, (m := {r['name']: assigned[i] for i, r in enumerate(batch['entries'])})['Target'], m['Child'])
        with contextlib.redirect_stdout((out_buf := io.StringIO())):
            tiers = assign_batch_tiers([],
                _jl('{"entries":[{"name":"Dependent","requires":["Foundation"],"tier":1500},{"name":"Foundation","tier":2000}]}'), policy)
        at(tiers[0] == 2000 and 'raised tier' in out_buf.getvalue())
        with self.assertRaisesRegex(_f2, 'baseline'):
            assign_batch_tiers([], _jl('{"entries":[{"name":"Foundation","tier":1500}]}'), policy, baseline=[{'name': 'Foundation'}])
        with self.assertRaisesRegex(_f2, 'size-1000 dependency'):
            assign_batch_tiers([_s0('Base', requires=['Foundation'])], _jl('{"entries":[{"name":"Foundation","tier":1500}]}'), policy)
        self.catalogue([_s0('Legacy', category='2 UI, HUD, QoL')])
        _, adds2, _, _ = modops.grow_plan(_f0(self.ctx.catalogue), {'entries': [self.candidate('Child', modid=1000, fileid=2000, requires=['Target'],
            tier=1500), self.candidate('Target', modid=1001, fileid=2001, tier=2000)]}, ctx=self.ctx)
        ae(_jl('{"Child":2000,"Target":2000}'), {r['name']: r['tier'] for r in adds2})

    def test_budgets_and_compact_projection(self):
        _t0 = self.ctx
        large = self.entry('Large', tier=1500, plugins=[f'Full{i}.esp' for i in range(240)], light=False, priority=1)
        t1 = tier_budget_table((data := self.catalogue([self.entry('Small', plugins=[], priority=0), large])), ctx=None, max_size=1000)
        _eq([1000], False, _jl('[1000,1500,2000]'), sub2((t2 := tier_budget_table(data, ctx=None, max_size=2000)), 1, 'full'), plk(t1, 'size'),
            sub2(t1, 0, 'over'), plk(t2, 'size'), sub2(t2, 2, 'full'))
        _t0.command, _t0.size = ('go', 1000)
        self.assertIsInstance(modops.enforce_install_budget(_t0, _f1(_t0)), dict)
        _t0.size = 1500
        with self.assertRaisesRegex(_f2, 'size 1500 plugin budget exceeded: full 245/244'):
            modops.enforce_install_budget(_t0, _f1(_t0))
        _t0.compact = True
        with po(modops_compact, 'budget_compaction_projection', ['Full0.esp']):
            ae(['Full0.esp'], modops.enforce_install_budget(_t0, _f1(_t0))['proven_compaction'])

    def test_profile_write_prune_and_separator_placement(self):
        _t1 = self.mp
        _t0 = self.ctx
        val = self.catalogue([self.entry('Current', category='2 UI, HUD, QoL', priority=0),
            self.entry('Future', category='2 UI, HUD, QoL', tier=1500, priority=1), self.entry('Disabled', enabled=False, category='2 UI, HUD, QoL'),
            self.entry('BadRuntime', tier=1500, supported_runtimes=['1.5.97'], category='2 UI, HUD, QoL')])
        for name in _jl('["Current","Future","Disabled","BadRuntime"]'):
            modops.write_json(_t1(name) / '.modops-install.json', {})
        _t0.command, _t0.size = ('go', 1000)
        ae(['Future'], plk(future_size_entries(_t0, val), 'name'))
        modops.write_profile(_t0, (selected := _f1(_t0)))
        lines = rtxt(self.pf('modlist.txt')).splitlines()
        seps = [i for i, l in enumerate(lines) if '_separator' in l]
        at('+Current' in lines and '-Future' in lines and seps and (lines.index('+Current') < lines.index('-Future') < seps[0]))
        modops.prune(_t0, selected, archives=False)
        at(_t1('Future').exists() and _t1('Current').exists() and (not _t1('Disabled').exists()) and (not _t1('BadRuntime').exists()))

    def test_profile_state_precedence_and_resize_guards(self):
        _t0 = self.ctx
        ae(1000, selected_size(_t0, (cat := self.catalogue([self.entry('Base', priority=0),
            self.entry('Future', tier=1500, priority=1, plugins=['Future.esp'])]))))
        _t0.command, _t0.size = ('go', 1500)
        ae(1500, selected_size(_t0, cat))
        _eq('modops.size.v1', 1500, 1500, _f0((state := commit_go_size(_t0, cat)))['schema'], _f0(state)['size'], profile_size(_t0, size_policy(cat)))
        recorded = rbytes(state)
        for cmd in _jl('["update","conflicts","compat","capacity"]'):
            _t0.command, _t0.size = (cmd, None)
            ae(1500, selected_size(_t0, cat))
            _t0.size = 1000
            with self.subTest(cmd=cmd), self.assertRaisesRegex(_f2, 'use go --size 1000'):
                _f1(_t0)
            ae(recorded, rbytes(state))
        _t0.command, _t0.size = ('go', 1000)
        _eq(1000, 1500, selected_size(_t0, cat), _f0(state)['size'])
        selected = _f1(_t0)
        put(self.pf('plugins.txt'), '*Some.esp\n*Future.esp\n')
        for folder in (self.pf('saves'),):
            with self.subTest(folder=str(folder)):
                md(folder)
                put((f := (folder / 'Newest.ess')), make_sse_save(full=['Some.esp'], light=['Future.esp']))
                vars(_t0).pop('_playthrough', None)
                try:
                    with self.assertRaisesRegex(_f2, 'size 1000 would disable save plugins: future.esp'):
                        describe_go_resize(_t0, cat, selected)
                    _eq(['Future'], 1500, describe_go_resize(_t0, cat, selected, allow_save_loss=True)['disabled'], _f0(state)['size'])
                finally:
                    f.unlink()
        at((src := inspect.getsource(modops.go_profile)).index('write_profile(ctx, go.entries)') < src.index('commit_go_size(ctx,'))
