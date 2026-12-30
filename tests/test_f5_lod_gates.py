import contextlib, inspect, json, struct, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import fixture
import test_t35_no_manual as _t35
from fixture import FakeMO2, modops, po, put, rjson, rtxt, wjson, md, ae, at
import modops_autogen as ag, modops_vfs_engine as vfs_cm, modops_gui_run as gr
import modops_lod as lod, modops_mcm, modops_vfs_engine as rc, modops_stability as stability
from modops_shared import gv
_f0 = lod.place_lod_plugins
_f1 = modops.lod_grass_failure
_f2 = gr.AutogenError
_f3 = lod.placement_problems

def _jt(s):
    return tuple(_jl(s))
_jl = json.loads

def _eq(*a):
    ae(a[:(n := (len(a) // 2))], a[n:])
TEXGEN_TAIL = (Path(__file__).resolve().parent / 'fixtures/a1-texgen-log-tail.txt').read_text('utf-8')
MASTERS = {'skyrim.esm', 'update.esm', 'dyndolod.esm', 'a.esm', 'b.esm'}
is_master = lambda name: name.casefold() in MASTERS

class ExitingProc:

    def __init__(self, code):
        self.pid, self.code = (4243, code)

    def poll(self):
        return self.code

    def wait(self, timeout=None):
        return self.code

class LodToolsPlacementAndReportTests(unittest.TestCase):
    LIVE_LIKE = _jl('["Skyrim.esm","Update.esm","A.esm","DynDOLOD.esm","B.esm","X.esp","Occlusion.esp","Y.esp","DynDOLOD.esp","Z.esp","ModOps - Conflict Patch.es'
        'p","ModOps - CHT Fill - X.esp","ModOps - Face Forward.esp"]')
    WANT = _jl('["Skyrim.esm","Update.esm","A.esm","B.esm","DynDOLOD.esm","X.esp","Y.esp","Z.esp","DynDOLOD.esp","Occlusion.esp","ModOps - Conflict Patch.es'
        'p","ModOps - CHT Fill - X.esp","ModOps - Face Forward.esp"]')

    def test_switches_logs_exit_codes_and_placement(self):
        _t0 = self.assertRaisesRegex
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            tools = {t['key']: t for t in ag.build_lod_tools(mock.Mock(), _jl('{"idle_wait_seconds":0,"worldspaces":["Tamriel","DLC2SolstheimWorld"]}'),
                {k: root / 'tools' / (k + '.exe') for k in ag.LOD_TOOL_ORDER}, root / 'work', 'High')}
            ev_path = root / 'evidence.json'

            def run_tool(tool, log_text, proc=None):
                launched = []
                hooks = _t35.make_hooks(_t35.FakeClock(), logs={tool['log_path']: log_text}, proc=proc)
                inner = hooks.launch
                hooks.launch = lambda exe, args: launched.append(args) or inner(exe, args)
                gr.run_gui_tool(hooks, {k: v for k, v in dict(tool, setup_steps=[], start_steps=[], finish_steps=[],
                    timeout_seconds=60).items() if k != 'completion_dialog'}, evidence_path=ev_path)
                return launched
            ev = lambda: rjson(ev_path)
            for t in tools.values():
                gr.check_switches(t)
            with _t0(_f2, 'UNSUPPORTED_SWITCH: texgen: -tes5'):
                run_tool(dict(tools['texgen'], args=tools['texgen']['args'] + ['-tes5']), TEXGEN_TAIL)
            ae('FAILED', ev()['status'])
            for arg in _jl('["-o:C:\\\\Out","-o:\\"C:\\\\Out\\\\\\"","-tes5","-p:C:\\\\plugins"]'):
                self.assertRaises(_f2, gr.check_switches, {'label': 'x', 'args': [arg], 'allowed_switches': ag.LOD_SWITCHES})
            _eq(1, 'SUCCESS', len(run_tool(tools['texgen'], TEXGEN_TAIL)), ev()['status'])
            with _t0(_f2, 'LOG_ERROR: texgen: .*LODGen process error'):
                run_tool(tools['texgen'], TEXGEN_TAIL + '[02:33] LODGen process error, exit code 3\n')
            ae('FAILED', ev()['status'])
            done = 'DynDOLOD plugins generated successfully\nLODGen generated object LOD for Tamriel successfully\n'
            with _t0(_f2, 'LOG_INCOMPLETE: dyndolod: .*DLC2SolstheimWorld'):
                run_tool(tools['dyndolod'], done)
            run_tool(tools['dyndolod'], done + 'LODGen generated object LOD for DLC2SolstheimWorld successfully\n')
            ae('SUCCESS', ev()['status'])
            with _t0(_f2, 'LOG_ERROR: dyndolod: .*Occlusion.esp is not the last'):
                run_tool(tools['dyndolod'], '<Error: Occlusion.esp is not the last plugin or could not be added>\n' + done)
            with _t0(_f2, 'TOOL_EXIT_CODE: texgen: 1'):
                run_tool(tools['texgen'], TEXGEN_TAIL, proc=ExitingProc(1))
            ae(1, ev()['exit_code'])
            run_tool(tools['texgen'], TEXGEN_TAIL, proc=ExitingProc(0))
            _eq('SUCCESS', self.WANT, {'LOD_ORDER: DynDOLOD.esm at 4, expected 5', 'LOD_ORDER: Occlusion.esp at 7, expected 10'}, [], [], ['X.esp'],
                ev()['status'], _f0(self.LIVE_LIKE, is_master), set(_f3(self.LIVE_LIKE, is_master)), _f3(self.WANT, is_master),
                _f3(self.WANT + ['Synthesis.esp'], is_master, tail=['synthesis.esp']), _f0(['X.esp'], is_master))
            at(_f3(self.WANT + ['Late.esp'], is_master))
            _eq((wnt := _jl('["Skyrim.esm","DynDOLOD.esm","A.esp","Late.esp","DynDOLOD.esp","Occlusion.esp","ModOps - CHT Fill - Dyn.esp","ModOps - Conflict Patc'
                'h.esp"]')), [], _f0((nms := _jl('["Skyrim.esm","DynDOLOD.esm","A.esp","DynDOLOD.esp","Occlusion.esp","ModOps - CHT Fill - Dyn.esp","Late.esp","ModOps - Conflict Patch.esp"]')), is_master), _f3(wnt, is_master))
            for cs in (nms, wnt):
                at((pl := _f0(cs, is_master)).index('DynDOLOD.esp') < pl.index('ModOps - CHT Fill - Dyn.esp')
                    and pl.index('Occlusion.esp') < pl.index('ModOps - Conflict Patch.esp'))
            ae(_jl('["Skyrim.esm","A.esp","Inactive.esp","DynDOLOD.esp","Occlusion.esp","ModOps - CHT Fill - Dyn.esp","Synthesis.esp"]'),
                _f0(_jl('["Skyrim.esm","A.esp","DynDOLOD.esp","ModOps - CHT Fill - Dyn.esp","Inactive.esp","Synthesis.esp","Occlusion.esp"]'), is_master,
                tail=['synthesis.esp']))
            p_dep = _f0(_jl('["Skyrim.esm","Needs.esp","DynDOLOD.esp","Occlusion.esp","After.esp"]'), is_master,
                masters_of=(m_fn := (lambda n: _jl('{"needs.esp":["Occlusion.esp"],"after.esp":["Needs.esp"]}').get(n.casefold(), []))))
            _eq(_jl('["Skyrim.esm","DynDOLOD.esp","Occlusion.esp","Needs.esp","After.esp"]'), [], p_dep, _f3(p_dep, is_master, masters_of=m_fn))
            at((m6 := _f0(_jl('["Skyrim.esm","M6.esp","DynDOLOD.esm","DynDOLOD.esp"]'), is_master,
                masters_of=lambda n: ['DynDOLOD.esm'] if n == 'M6.esp' else [])).index('DynDOLOD.esm') < m6.index('M6.esp')
                and 'masters_of' in inspect.getsource(modops.lock_lod_order) and ('masters_of' in inspect.getsource(modops.go_lod_gate))
                and ('place_lod_plugins' in inspect.getsource(modops.write_profile)))
            (prof := (root / 'prof')).mkdir()
            put(prof / 'plugins.txt',
                '\n'.join(_jl('["*Skyrim.esm","*DynDOLOD.esm","*A.esp","*DynDOLOD.esp","*Occlusion.esp","*ModOps - CHT Fill - Dyn.esp","Inactive.esp","*Late.esp","'
                '*ModOps - Conflict Patch.esp"]')) + '\n')
            lod.lock_lod_order(prof, is_master, lambda p, t: Path(p).write_text(t, 'utf-8'))
            ae(_jl('["*Skyrim.esm","*DynDOLOD.esm","*A.esp","Inactive.esp","*Late.esp","*DynDOLOD.esp","*Occlusion.esp","*ModOps - CHT Fill - Dyn.esp","'
                '*ModOps - Conflict Patch.esp"]'), rtxt(prof / 'plugins.txt').splitlines())
            put(prof / 'plugins.txt', '\n'.join(['# Generated by Dragon Break Workshop',
                *(('' if n == 'Y.esp' else '*') + n for n in self.LIVE_LIKE)]) + '\n')
            put(prof / 'loadorder.txt', '\n'.join(self.LIVE_LIKE) + '\n')
            written = []
            _eq(['plugins.txt', 'loadorder.txt'], ['# Generated by Dragon Break Workshop', *(('' if n == 'Y.esp' else '*') + n for n in self.WANT)],
                self.WANT, [], 2, lod.lock_lod_order(prof, is_master, (wfn := (lambda p, t: written.append(Path(p).name)
                or Path(p).write_text(t, 'utf-8')))), rtxt(prof / 'plugins.txt').splitlines(), rtxt(prof / 'loadorder.txt').splitlines(),
                lod.lock_lod_order(prof, is_master, wfn), len(written))

    def test_post_lod_report_and_go_tail(self):
        with tempfile.TemporaryDirectory() as folder:
            ctx = SimpleNamespace(profile_dir=(root := Path(folder)) / 'profile', mo2=root / 'mo2', game=root / 'game')
            ctx.profile_dir.mkdir()
            put(ctx.profile_dir / 'plugins.txt', ''.join((f'*{n}\n' for n in self.WANT if n.casefold() not in {'skyrim.esm', 'update.esm'})))
            wjson(ctx.profile_dir / 'modops-lod-auto.json', _jl('{"status":"CURRENT","input_fingerprint":"fp"}'))
            base_refs = _jl('{"status":"REPORT","spec_count":300000,"total":1800000,"plugins":13,"missing":[],"unreadable":[]}')
            seen = {}
            ae(_jt('["PASS",["Skyrim.esm","Update.esm","ccBGSSSE001-Fish.esm"],11,3,{"DynDOLOD.esm":3,"DynDOLOD.esp":7,"Occlusion.esp":8},["REFS_OVER_LI'
                'MIT: 800000 >= 800000"],"PASS",["PLUGIN_BUDGET: full 255/254, light 0/4096"]]'), ((res := (rep_fn := (lambda *, now='fp', counts=None, refs=None, light=(): lod.post_lod_report(ctx, {'counts': counts or _jl('{"full":9,"light":2}'), 'issues': []}, implicit=_jl('["Skyrim.esm","Update.esm","ccBGSSSE001-Fish.esm"]'), is_master=is_master, is_light=lambda n: n in light, fingerprint_now=now, count_refs=lambda mo2, prof, data, implicit=(): seen.setdefault('implicit', list(implicit)) and dict(base_refs, **refs or {}))))(light={'ccBGSSSE001-Fish.esm'}))['status'], seen['implicit'], *gv(res['plugins'], 'full light'), res['lod_plugins'], rep_fn(refs={'spec_count': rc.FAIL_THRESHOLD})['problems'], rep_fn(refs={'spec_count': rc.FAIL_THRESHOLD - 1})['status'], rep_fn(counts=_jl('{"full":252,"light":0}'))['problems']))
            at(('PLUGIN_BUDGET: full 12/254, light 4097/4096' in rep_fn(counts=_jl('{"full":10,"light":4096}'), light={'ccBGSSSE001-Fish.esm'})['problems']
                and rep_fn(refs={'missing': ['Gone.esp']})['problems'][0].startswith('REFS_UNVERIFIED'))
                and ((drift := rep_fn(now='changed'))['status'] == 'FAIL' and any((p.startswith('ORDER_DRIFT') for p in drift['problems']))))
            wjson(ctx.profile_dir / 'modops-lod-auto.json', {'status': 'FAILED'})
            at(any((p.startswith('ORDER_UNVERIFIED') for p in rep_fn()['problems'])))
            put(ctx.profile_dir / 'plugins.txt', '*A.esp\n')
            ae(_jt('[["Skyrim.esm","A.esp"],"GRASS_FAILED","GRASS_NOT_READY","GRASS_SKIPPED",null]'),
                (rc.count_refs(ctx.mo2, ctx.profile_dir, None, implicit=['Skyrim.esm', 'a.esp'])['missing'],
                _f1(None, _jl('{"status":"ALREADY_TRIED","previous":"FAILED"}')), _f1(None, _jl('{"status":"ALREADY_TRIED","previous":"DONE"}')),
                _f1(None, _jl('{"status":"SKIPPED","error":"x"}')), _f1(None, _jl('{"status":"SKIPPED","reason":"SKIPPED"}'))))
            hooks = _t35.make_hooks(_t35.FakeClock())
            calls = []
            (c0 := SimpleNamespace(profile_dir=root / 'gprof')).profile_dir.mkdir()
            ae('GRASS_SKIPPED', _f1(None, ag.grass_after_verify(c0, {'grass_precache': True}, hooks, grass_precache=lambda *a,
                **k: (_ for _ in ()).throw(RuntimeError('x')), fingerprint='')))
            wjson(c0.profile_dir / 'modops-grass-auto.json', _jl('{"status":"DONE","fingerprint":"fp"}'))
            ae(_jt('["DONE","NEEDS_CONSUMER_CONFIG",[false,true],null]'), ((r_ok := ag.grass_after_verify(c0, {'grass_precache': True}, hooks,
                grass_precache=lambda c, execute=False, timeout_seconds=None: calls.append(execute)
                or {'status': 'PASS' if execute else 'NEEDS_CONSUMER_CONFIG'}, fingerprint='fp'))['status'], r_ok['retry_of_done'], calls, _f1(None, r_ok)))
            failing = lambda c, execute=False, timeout_seconds=None: (_ for _ in ()).throw(ValueError('FasterNGIO exited 1')) if execute else {'status': 'NEEDS_PRECACHE'}
            wjson(c0.profile_dir / 'modops-grass-auto.json', _jl('{"status":"DONE","fingerprint":"fp"}'))
            _eq('FAILED', 'GRASS_FAILED', _jl('{"status":"ALREADY_TRIED","previous":"FAILED"}'),
                (failed := ag.grass_after_verify(c0, {'grass_precache': True}, hooks, grass_precache=failing, fingerprint='fp'))['status'],
                _f1(None, failed), ag.grass_after_verify(c0, {'grass_precache': True}, hooks, grass_precache=failing, fingerprint='fp'))
        for result, current, opened in _jl('[[{"status":"CURRENT"},true,[]],[{"status":"DISABLED"},false,[]],[{"status":"FAILED","error":"x"},false,["LOD_FAILED"]],[{"status":"SKIP'
            'PED","error":"boom"},false,["LOD_SKIPPED"]]]'):
            go = SimpleNamespace(ctx=SimpleNamespace(), entries=[], open=[], retexture=False, lod=False)
            with po(modops, 'run_lod_chain', result), po(ag, 'lod_chain_state', {'present': []}), po(modops, 'enable_lod_outputs', False), po(modops,
                'lock_lod_order'):
                modops.go_lod(go)
            _eq(current, opened, go.lod, go.open)

def _plugin(masters=(), master_flag=False):
    body = b'HEDR' + struct.pack('<HfII', 12, 1.71, 0, 2048) + b''.join((b'MAST' + struct.pack('<H',
        len(m) + 1) + m.encode('ascii') + b'\x00DATA' + struct.pack('<H', 8) + bytes(8) for m in masters))
    return struct.pack('<4sIIIIHH', b'TES4', len(body), 1 if master_flag else 0, 0, 0, 44, 0) + body

class LootThenLockGo(FakeMO2, unittest.TestCase):
    PLUGINS = {'Base.esm': _plugin(master_flag=True), 'DynDOLOD.esm': _plugin(master_flag=True), 'Plain.esp': _plugin(),
        'DynDOLOD.esp': _plugin(['DynDOLOD.esm']), 'Occlusion.esp': _plugin(['DynDOLOD.esm']),
        'ModOps - CHT Fill - Dyn.esp': _plugin(['Base.esm', 'DynDOLOD.esp']), 'Late.esp': _plugin(),
        'ModOps - Conflict Patch.esp': _plugin(['Base.esm', 'Occlusion.esp'])}
    LOOT_ORDER = _jl('["Base.esm","DynDOLOD.esm","Plain.esp","DynDOLOD.esp","Occlusion.esp","ModOps - CHT Fill - Dyn.esp","Late.esp","ModOps - Conflict Patch.esp"'
        ']')
    WANT = _jl('["Base.esm","DynDOLOD.esm","Plain.esp","Late.esp","DynDOLOD.esp","Occlusion.esp","ModOps - CHT Fill - Dyn.esp","ModOps - Conflict Patch.esp"'
        ']')

    def write_order(self, names):
        put(self.pf('plugins.txt'), ''.join((f'*{n}\n' for n in names)))
        put(self.pf('loadorder.txt'), ''.join((f'{n}\n' for n in names)))

    def order(self):
        return [r.lstrip('*') for r in self.pf('plugins.txt').read_text('utf-8-sig').splitlines() if r.strip() and (not r.startswith('#'))]

    def test_loot_order_is_locked_before_validator_and_at_all_call_sites(self):
        md(self.ctx.profile_dir)
        mods = []
        for name, data in self.PLUGINS.items():
            self.mp('Mod ' + name).mkdir()
            (self.mp('Mod ' + name) / name).write_bytes(data)
            mods.append('+Mod ' + name)
        put(self.pf('modlist.txt'), '\n'.join(reversed(mods)) + '\n')
        self.write_order(self.WANT)
        modops.write_json(self.ctx.catalogue, _jl('{"schema":"modops.modlist-catalog.v1","entries":[]}'))
        self.args.soak_minutes, self.args.qa_save = (1, None)
        seen = {}
        validated = []
        real_lock = modops.lock_lod_order
        real_val = modops.require_valid_load_order
        with contextlib.ExitStack() as stack:
            for p in (po(modops, 'run_mo2_generator', se=AssertionError('gen')), po(modops, 'download_verified', se=AssertionError('dl')),
                po(modops, 'build_identity', 'fixture'), po(modops.Context, 'validate_live'), po(modops, 'require_owned_profile'),
                po(modops, 'require_job_breakaway'), po(modops, 'repair_mod_acls'), po(modops, 'ensure_7zip', self.base / '7za.exe'),
                po(modops, 'ensure_skse'), po(modops, 'ensure_engine_part2'), po(modops, 'check_skse_sources', []), po(modops, 'acquire', {}),
                po(modops, 'generate', False), po(modops, 'localize'), po(modops, 'go_cht_fill', {}), po(modops, 'go_conflict_patch'),
                po(modops, 'repair_active_masters', []), po(modops, 'run_one_game_stage', 0), po(modops, 'prune'),
                po(modops_mcm, 'apply', {'blockers': []}), po(vfs_cm, 'compat', {}), po(vfs_cm, 'compat_summary', 'compat'),
                po(stability, 'hardware_report', {}), po(stability, 'disk_preflight', {'warnings': []}),
                po(stability, 'capacity', {'over_capacity': False}), po(stability, 'tune', {}), po(stability, 'skse_scan', {}),
                po(stability, 'grass_precache', {'status': 'SKIPPED'}), po(stability, 'baseline_status',
                _jl('{"ready":true,"blockers":[],"unverified":[]}')), po(modops, 'go_loot', se=lambda ctx, s: self.write_order(self.LOOT_ORDER)
                or {'status': 'PASS'}), po(modops, 'lock_lod_order', se=lambda ctx: (seen.setdefault('before', self.order()), (res := real_lock(ctx)),
                seen.setdefault('after', self.order()), res)[1]), po(modops, 'require_valid_load_order', se=lambda ctx: validated.append(self.order())
                or real_val(ctx))):
                stack.enter_context(p)
            ae(0, modops.run_go(self.args))
        ae((self.LOOT_ORDER, self.WANT, self.WANT), (*gv(seen, 'before after'), self.order()))
        at(validated and all((o.index('DynDOLOD.esp') < o.index('ModOps - CHT Fill - Dyn.esp')
            and o.index('Occlusion.esp') < o.index('ModOps - Conflict Patch.esp') for o in validated)))
