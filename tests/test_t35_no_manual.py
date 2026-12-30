import functools, json, re, shutil, subprocess, tempfile, unittest
from pathlib import Path
from fixture import (FakeClock, FakeLod, FakeMO2, FakeProc, FakeUia, ROOT, click_page,
                     easynpc_launch, make_hooks, put, md, po, wjson, ae, af, ain, at, rjson)
import modops, modops_autogen as ag, modops_build_pipeline as bp, modops_gui_run as gr, modops_newgame as ng, modops_size, modops_uia as uia
_jl = json.loads
TC = unittest.TestCase

def _g(d, ks):
    return [functools.reduce(lambda o, k: o[int(k) if k.isdigit() else k], p.split('.'), d) for p in ks.split()]

def _ar(exc, fn, *a, rx=None, **kw):
    try:
        fn(*a, **kw)
    except exc as e:
        if rx and not re.search(rx, str(e)):
            raise AssertionError(f'{rx!r} not in {e!r}')
        return e
    raise AssertionError(f'{exc} not raised')

class UiaGuardAndGuiToolTests(TC):

    def tool(self, **kw):
        return {**_jl((
            '{"label":"texgen","exe":"T.exe","args":["-sse"],"process":"TexGen64","title_regex":"TexGen",'
            '"setup_steps":[{"op":"check","name":"Tamriel","state":true}],"start_steps":[{"op":"click","name":"Start"}],'
            '"finish_steps":[{"op":"click","name":"Exit"}],"log_path":"log.txt","success_regex":"(?m)^Done$",'
            '"failure_regex":"(?m)^FATAL","timeout_seconds":600,"poll_seconds":5}'
        )), **kw}

    def test_uia_guard_and_gui_runner(self):
        data = uia.SCRIPT.read_bytes()
        at(data.startswith(b'\xef\xbb\xbf') and b'\r\n' not in data and b'Invoke-Expression' not in data
           and b'System.Windows.Automation' in data)
        for bad in _jl('[{"steps":[{"op":"drag","name":"x"}]},{"steps":[{"op":"click"}]},{"steps":[{"op":"wait_window"}]}]'):
            _ar(ValueError, uia.validate_spec, bad)
        uia.validate_spec(_jl('{"process":"TexGen64","steps":[{"op":"wait_window"},{"op":"click","name":"Start"}]}'))
        seen = {}
        sp = _jl('{"process":"P","steps":[{"op":"wait_window"}]}')
        at(uia.UiaPowerShell(runner=lambda cmd, **kw: seen.setdefault('cmd', cmd) and subprocess.CompletedProcess(
            cmd, 0, stdout='noise\n{"ok":true,"steps":[]}\n')).run(sp) == _jl('{"ok":true,"steps":[]}')
           and '-NonInteractive' in seen['cmd']
           and not uia.UiaPowerShell(runner=lambda cmd, **kw: subprocess.CompletedProcess(cmd, 2, stdout='boom')).run(sp)['ok'])
        qs = _jl('[{"queue_running":[],"queue_pending":[]},{"queue_running":[1],"queue_pending":[]},{"queue_running":[],"queue_pending":[1]}]')
        ae(_jl('[true,false,false,true,false]'),
           [gr.comfy_idle(fn)[0] for fn in (*(lambda _u, d=d: d for d in qs), lambda _u: (_ for _ in ()).throw(OSError('refused')), lambda _u: [])])
        clock = FakeClock()
        states = iter(_jl('[{"queue_running":[1]},{"queue_running":[1]},{"queue_running":[]}]'))
        at('empty' in gr.guard(make_hooks(clock, queue=lambda: next(states)), 'dyndolod', idle_wait_seconds=100, poll_seconds=15) and clock.t == 30)
        _ar(gr.AutogenError, gr.guard, make_hooks(FakeClock(), queue={'queue_running': [1]}), 'dyndolod',
            idle_wait_seconds=20, poll_seconds=15, rx='GPU_BUSY')
        _ar(RuntimeError, gr.guard, make_hooks(FakeClock(), lease=lambda _: (_ for _ in ()).throw(RuntimeError('DESKTOP_LEASE_LOST'))), 'x')
        driver = FakeUia()
        hooks = make_hooks(FakeClock(), logs={'log.txt': 'work\nDone\n'}, uia_driver=driver)
        with tempfile.TemporaryDirectory() as folder:
            evp = Path(folder) / 'e.json'
            ae((_jl('["SUCCESS","SUCCESS",["wait_window","check","click"],"Exit",[]]')),
               [gr.run_gui_tool(hooks, self.tool(), evidence_path=evp)['status'], rjson(evp)['status'],
                [s['op'] for s in driver.specs[0]['steps']], driver.specs[1]['steps'][0]['name'], hooks.terminated])
            tc = FakeClock()
            ec = FakeClock()
            for h_err, rx, kw in (
                (make_hooks(FakeClock(), logs={'log.txt': 'FATAL boom\n'}), 'GENERATION_FAILURE', {}),
                (make_hooks(tc, logs={'log.txt': 'still working\n'}), 'GENERATION_TIMEOUT', {'timeout_seconds': 60}),
                (make_hooks(FakeClock(), uia_driver=FakeUia(fail_on='Start')), 'UI_STEP_FAILED', {}),
            ):
                _ar(gr.AutogenError, gr.run_gui_tool, h_err, self.tool(**kw), evidence_path=evp, rx=rx)
                ae([4242], h_err.terminated)
            at(rjson(evp)['status'] == 'FAILED' and tc.t >= 60)
            launched = []
            hg = make_hooks(FakeClock(), queue={'queue_pending': [1]})
            hg.launch = lambda exe, args: launched.append(exe)
            _ar(gr.AutogenError, gr.run_gui_tool, hg, self.tool(), evidence_path=evp, rx='GPU_BUSY')
            ae([], launched)
            _ar(gr.AutogenError, gr.run_gui_tool, make_hooks(ec, logs={'log.txt': 'nothing\n'}, proc=FakeProc(exits_at=5, clock=ec)),
                self.tool(), evidence_path=evp, rx='GENERATION_EXITED')

class InstallOutputTests(FakeMO2, TC):

    def test_replace_empty_and_restore(self):
        snaps = []
        restored = []
        prod_d = self.base / 'produced'
        put(prod_d / 'meshes/a.nif', b'new')
        def snap_fn(ctx, mods=()):
            snaps.append(list(mods))
            return self.base / 'snap'
        def inst(src, name, fp='f'):
            return gr.install_output(self.ctx, snap_fn, restored.append, src, name, schema='s', fingerprint=fp)
        old = self.mp('DynDOLOD Output')
        put(old / 'stale.txt', 'old')
        res = inst(prod_d, 'DynDOLOD Output', 'fp')
        rec = rjson(old / '.modops-autogen.json')
        ae(_jl('[1,false,"fp",true,[["DynDOLOD Output"]],false]'),
           [res['files'], (old / 'stale.txt').exists(), rec['input_fingerprint'],
            'meshes/a.nif' in rec['files'], snaps, self.mp('DynDOLOD Output.modops-old').exists()])
        snaps.clear()
        _ar(gr.AutogenError, inst, md(self.base / 'empty'), 'X', rx='OUTPUT_EMPTY')
        ae([], snaps)
        md(self.mp('TexGen Output'))
        with po(gr.os, 'replace', se=OSError('locked')):
            _ar(OSError, inst, prod_d, 'TexGen Output')
        ae([self.base / 'snap'], restored)

class LodAutomationTests(FakeLod, TC):
    SPEC = _jl('{"automation":{"enabled":true,"idle_wait_seconds":0,"worldspaces":["Tamriel","DLC2SolstheimWorld"]}}')

    def snapshot(self, ctx, mods=()):
        return self.base / 'snap'

    def run_lod(self, hooks, **kw):
        return ag.autogen_lod(self.ctx, self.SPEC, hooks, snapshot=self.snapshot, restore=self.restores.append, **kw)

    def test_lod_clears_dyndolod_cache_before_launch(self):
        self.tools_installed()
        cache = Path(self.ctx.tools) / ag.STAGED_TOOL_DIR / 'Edit Scripts/DynDOLOD/Cache'
        put(cache / 'a.refcache', b'x')
        hooks = self.hooks_for_success()
        seen = []
        real = hooks.launch
        hooks.launch = lambda exe, args: seen.append((Path(exe).stem, cache.exists())) or real(exe, args)
        self.run_lod(hooks)
        ae([('DynDOLOD', False)], [x for x in seen if x[0] == 'DynDOLOD'])

    def test_lod_lifecycle_fingerprints_and_ui_flow(self):
        ae('DISABLED', ag.autogen_lod(self.ctx, {'mode': 'owner-run'}, make_hooks(self.clock), snapshot=self.snapshot, restore=None)['status'])
        w_res = self.run_lod(make_hooks(self.clock))
        at(w_res['status'] == 'WAITING_FOR_NEXUS_CLICK' and 'TexGen.exe' in w_res['missing'])
        self.add_mod('DynDOLOD Output - E115', plugin='DynDOLOD.esm')
        ae(_jl('["DynDOLOD Output - E115","TexGen Output",["Medium","High","Medium","Medium"]]'),
           [ag.resolve_output_mod(self.mo2 / 'mods', 'DynDOLOD Output'), ag.resolve_output_mod(self.mo2 / 'mods', 'TexGen Output'),
            [ag.choose_preset(c, r) for c, r in _jl('[[{},8],[{},64],[{"preset":"Medium"},64],[{},null]]')]])
        shutil.rmtree(self.mp('DynDOLOD Output - E115'))
        before = ag.lod_fingerprint(self.ctx)
        self.add_mod('DynDOLOD Output', plugin='DynDOLOD.esm')
        ae(before, ag.lod_fingerprint(self.ctx))
        shutil.rmtree(self.mp('DynDOLOD Output'))
        self.tools_installed()
        h0 = self.hooks_for_success()
        hf = self.hooks_for_success()
        hf.uia = FakeUia(fail_on='Start')
        ae(_jl('["NEEDS_GENERATION",[],"FAILED","FAILED"]'),
           [self.run_lod(h0, execute=False)['status'], h0.started, self.run_lod(hf)['status'], rjson(self.profile / 'modops-lod-auto.json')['status']])
        h1 = self.hooks_for_success()
        r1 = self.run_lod(h1, free_ram_gb=64)
        h2 = self.hooks_for_success()
        ae(_jl('["CURRENT","High",["TexGen.exe","xLODGenx64.exe","DynDOLOD.exe"],"xLODGen Terrain Output","CURRENT",[]]'),
           [r1['status'], r1['preset'], h1.started, rjson(self.profile / 'modops-lod-auto.json')['tools']['xlodgen']['mod'],
            self.run_lod(h2)['status'], h2.started])
        at(all((self.mp(m) / '.modops-autogen.json').is_file() for m in ('TexGen Output', 'xLODGen Terrain Output', 'DynDOLOD Output')))
        self.add_mod('Newmod', plugin='New.esp')
        self.profile_files(modlist='+Newmod\n+Lux\n+DynDOLOD Output\n', plugins='*New.esp\n')
        h3 = self.hooks_for_success()
        flow = ag.ui_steps('dyndolod', 'High', ['Tamriel', 'DLC2SolstheimWorld'])
        steps = flow['setup_steps']
        at(before != ag.lod_fingerprint(self.ctx) and ('CURRENT', 3) == (self.run_lod(h3)['status'], len(h3.started))
           and {('check', 'Tamriel'), ('check', 'DLC2SolstheimWorld')} <= {(s['op'], s['name']) for s in steps})
        ae(_jl((
            '["btnOK","Module Selection",[{"op":"click","id":"ButtonHigh","name":"High","window":"DynDOLOD Wizard","timeout":600}],'
            '"Save and Exit",false,true]'
        )), [*_g(flow, 'setup_steps.0.id setup_steps.0.window start_steps finish_steps.0.name'), bool(steps[1].get('optional')), steps[2]['optional']])
        for tool in ag.build_lod_tools(self.ctx, self.SPEC['automation'], {k: Path('C:/t') / (k + '.exe') for k in ag.LOD_TOOL_ORDER}, Path('C:/w'), 'Medium'):
            ae('-sse', tool['args'][0])
            for arg in tool['args'][1:]:
                self.assertRegex(arg, '^(-[ot]:.+\\\\|-auto(load|exit))$')

class EasyNpcTests(LodAutomationTests):

    def test_disabled_missing_tool_and_run(self):
        spec = {'enabled': True, 'idle_wait_seconds': 0}
        def run(sp, hk):
            return ag.autogen_easynpc(self.ctx, sp, hk, snapshot=self.snapshot, restore=None)['status']
        ae(['DISABLED', 'TOOL_MISSING'], [run({}, make_hooks(self.clock)), run(spec, make_hooks(self.clock))])
        tools = self.mo2 / 'tools/EasyNPC'
        put(tools / 'EasyNPC.exe')
        hooks = make_hooks(self.clock, logs={str(tools / 'EasyNPC.log'): 'Build complete\n'})
        started = []
        fin = easynpc_launch(self.mo2 / 'mods', self.base / 'appdata', hooks, self.clock, '')
        hooks.launch = lambda exe, args: (started.append((exe, list(args))), fin(exe, args))[1]
        ae(_jl('["CURRENT",[],true,false,"CURRENT",1]'),
           [run(spec, hooks), started[0][1], self.mp('EasyNPC Output/NPC Appearances Merged.esp').is_file(),
            self.mp('NPC Merge 2026-11-24').exists(), run(spec, hooks), len(started)])
        self.add_mod('NewNpcMod', plugin='Npc.esp')
        self.profile_files(modlist='+NewNpcMod\n+Lux\n', plugins='*Npc.esp\n')
        run(spec, hooks)
        ae(2, len(started))

class HimboGrassAndNewGameTests(FakeMO2, TC):
    BODY = {**_jl((
        '{"enabled":true,"merge_missing":true,"trimorphs":true,"tool_mod":"BodySlide Tool",'
        '"source_mods":["CBBE","HIMBO"],"preset":"CBBE Curvy","groups":["CBBE 3BA - Welkynar Hussar"],"output_mod":"BodySlide Output"}'
    )), 'tool_sha256': '0' * 64}

    def test_himbo_grass_newgame_and_go_hooks(self):
        himbo = self.mp('HIMBO/CalienteTools/BodySlide')
        tool = md(self.mp('BodySlide Tool/CalienteTools/BodySlide'))
        put(himbo / 'SliderPresets/HIMBO.xml', "<SliderPresets><Preset name='HIMBO Default'/><Preset name='HIMBO Muscular'/></SliderPresets>")
        put(himbo / 'SliderGroups/HIMBO.xml', "<SliderGroups><Group name='HIMBO - KSA Male Sets'/><Group name='Other'/></SliderGroups>")
        def rh():
            return ag.resolve_himbo(self.ctx, self.BODY, {'preset_preferences': ['HIMBO Default']})
        p0 = _g(rh(), 'status preset source groups')
        out_f = wjson(self.mp('BodySlide Output/.modops-bodyslide-additions.json'), {'preset': 'HIMBO Muscular'})
        p1 = _g(rh(), 'preset source')
        cfg_f = put(tool / 'Config.xml', '<Config><LastPreset>HIMBO Muscular</LastPreset></Config>')
        p2 = _g(rh(), 'preset source')
        cfg_f.unlink()
        out_f.unlink()
        seen = {}
        rcfg = _jl('{"enabled":true,"preset_preferences":["HIMBO Default"],"receipt":".modops-bodyslide-additions-himbo.json"}')
        res_h = ag.run_himbo(self.ctx, self.BODY, rcfg,
                             run_bodyslide=lambda ctx, cfg, **kw: seen.setdefault('cfg', cfg) and _jl('{"status":"GENERATED","added_count":8,"mesh_count":16}'))
        ae(_jl((
            '[["OK","HIMBO Default","documented-default",["HIMBO - KSA Male Sets"]],["HIMBO Muscular","output-metadata"],'
            '["HIMBO Muscular","config"],"GENERATED",[true,"HIMBO Default",".modops-bodyslide-additions-himbo.json"],"CBBE Curvy","DISABLED"]'
        )), [p0, p1, p2, res_h['status'], _g(seen['cfg'], 'merge_missing preset receipt'), self.BODY['preset'],
             ag.run_himbo(self.ctx, self.BODY, {}, run_bodyslide=None)['status']])
        at(bp._body_config(dict(self.BODY, receipt='.modops-bodyslide-additions-himbo.json')) is not None)
        for bad in ('../x.json', 'other.json', '.modops-bodyslide-additions-x.txt'):
            _ar(ValueError, bp._body_config, dict(self.BODY, receipt=bad))
        for f in himbo.rglob('*.xml'):
            f.unlink()
        hcalls = []
        ae(('UNVERIFIED', []), (ag.run_himbo(self.ctx, self.BODY, {'enabled': True}, run_bodyslide=lambda *a, **k: hcalls.append(a))['status'], hcalls))
        md(self.ctx.profile_dir)
        ghooks = make_hooks(FakeClock())
        g1, g2, g3 = [], [], []
        gst = iter(['NEEDS_PRECACHE', 'ALREADY_DONE'])
        def gav(cfg, pc, fp='', h=ghooks):
            return ag.grass_after_verify(self.ctx, cfg, h, grass_precache=pc, fingerprint=fp)
        on = {'grass_precache': True}
        def fail_pc(ctx, execute=False, timeout_seconds=None):
            if execute:
                raise ValueError('FasterNGIO exited 1')
            return {'status': 'NEEDS_PRECACHE'}
        busy = gav({**on, 'grass_idle_wait_seconds': 0}, lambda ctx, execute=False, timeout_seconds=None: g3.append(execute) or {'status': 'NEEDS_PRECACHE'},
                   'fp2', make_hooks(FakeClock(), queue={'queue_running': [1]}))
        ae((('CURRENT', [False]), ('DONE', [(False, None), (True, 777)]), ('FAILED', [False], True),
            _jl('["FAILED","ALREADY_TRIED","FAILED","DISABLED","SKIPPED"]')),
           ((gav(on, lambda ctx, execute=False, timeout_seconds=None: g1.append(execute) or {'status': 'PASS'}, 'a')['status'], g1),
            (gav({**on, 'grass_timeout_seconds': 777}, lambda ctx, execute=False, timeout_seconds=None: g2.append((execute, timeout_seconds))
                 or {'status': next(gst)}, 'fp1')['status'], g2),
            (busy['status'], g3, 'GPU_BUSY' in busy['error']),
            [gav(c, pc, fp)['status'] for c, pc, fp in ((on, fail_pc, 'fp3'), (on, fail_pc, 'fp3'), (on, fail_pc, 'fp4'),
             ({}, None, ''), (on, lambda *a, **k: (_ for _ in ()).throw(RuntimeError('x')), ''))]))
        snaps = []
        def snap_fn(ctx, mods=()):
            snaps.append(mods)
            return self.base / 'snap'
        def ad(spec, **kw):
            return ng.apply_defaults(self.ctx, spec, snapshot=snap_fn, **{'restore': None, **kw})
        r_ng = ad(_jl((
            '{"classic_mcm":[{"name":"Simple Taxes","mode":"defaults"},'
            '{"name":"MCM Recorder profile","mode":"recording","json":{"a":1}}]}'
        )), installed_names=['Lux'])
        ae((0, ['DEFAULTS_INTENDED', 'DEFAULTS_INTENDED'], []), (r_ng['files'], [c['status'] for c in r_ng['classic']], snaps))
        rec_s = _jl('{"classic_mcm":[{"name":"Profile","mode":"recording","json":{"a":1},"target":"McmRecorder/Profile.json"}]}')
        ae(_jl('["WRITTEN",{"a":1},"CURRENT",1]'),
           [ad(rec_s, installed_names=['MCM Recorder 1.0.7'])['status'], rjson(self.mp(ng.DEFAULTS_MOD) / 'McmRecorder/Profile.json'),
            ad(rec_s, installed_names=['MCM Recorder 1.0.7'])['status'], len(snaps)])
        ad(_jl('{"files":{"MCM/Settings/x.ini":{"ini":{"Main":{"bOn":"1"}}},"SKSE/Plugins/StorageUtilData/y.json":{"json":{"k":2}},"z.txt":{"text":"hi"}}}'))
        ain('bOn=1', (self.mp(ng.DEFAULTS_MOD) / 'MCM/Settings/x.ini').read_text())
        for bad in ('../x', '/abs', 'C:/x', 'a/../b'):
            _ar(ng.NewGameError, ng.plan, {'files': {bad: {'text': 'x'}}}, set())
        rest = []
        with po(Path, 'write_bytes', se=OSError('disk')):
            _ar(OSError, ad, _jl('{"files":{"a2.txt":{"text":"x"}}}'), restore=rest.append)
        ae([self.base / 'snap'], rest)
        saves = md(self.base / 'Saves')
        def down():
            return next(s for s in ng.resolve_steps({}, saves_dir=saves) if s.get('key') == 'down')['repeat']
        d0 = down()
        put(saves / 'Save1.ess', b'x')
        self.ctx.dry = True
        dry_r = modops.run_autogen(self.ctx, [])
        self.ctx.dry = False
        with po(ag, 'default_hooks', make_hooks(FakeClock())):
            st_g = ag.grass_after_verify(self.ctx, on, ag.default_hooks(self.ctx),
                                         grass_precache=lambda ctx, execute=False, timeout_seconds=None: {'status': 'PASS'}, fingerprint='')['status']
        ae((0, 1, False, 'CURRENT'), (d0, down(), dry_r, st_g))

class CatalogueAndSubsetTests(FakeMO2, TC):

    def test_catalogue_invariants_and_subset_assembly(self):
        cat = rjson(ROOT / 'config/modlist-catalog.json')
        rules = rjson(ROOT / 'config/modops-rules.json')
        entries = {e['name']: e for e in cat['entries']}
        found = {}
        for name, plugins in rules['fomod_plugins'].items():
            e = entries[name]
            at((e['plugins'], e['kind']) == (plugins, 'nexus'))
            found[e['modid'], e['fileid']] = len(plugins)
        exp_f = {(m, f): c for m, f, c in _jl((
            '[[114169,695720,11],[113002,810478,1],[82410,532991,1],[72981,592438,2],[78477,528102,2],'
            '[88024,478165,1],[83457,530410,2],[85141,502275,2],[76261,364142,1]]'
        ))}
        ae((exp_f, 23), (found, sum(found.values())))
        for name, ids in _jl('[["DynDOLOD 3 Standalone Alpha-221.1",[68518,841042]],["DynDOLOD Resources SE Alpha-60",[52897,840833]]]'):
            ae(['nexus', *ids], _g(entries[name], 'kind modid fileid'))
        rows = [entries[n] for n in [*rules['fomod_plugins'], 'DynDOLOD 3 Standalone Alpha-221.1', 'DynDOLOD Resources SE Alpha-60']]
        html = click_page(rows, self.base / 'click.html').read_text('utf-8')
        blk = cat['lod_generation']
        chk_ids = _jl('[[114169,695720],[113002,810478],[68518,841042],[52897,840833],[82410,532991],[76261,364142]]')
        at(all(modops_size.selected_entry(r, cat, 1000) for r in rows[-2:])
           and all(f'{m}' in html and f'{f}' in html for m, f in chk_ids)
           and blk['mode'] == 'automated' and blk['automation']['enabled'] and 'Nexus-only' in blk['automation']['acquisition']
           and cat['easynpc_generation']['enabled'] and cat['build_pipeline']['himbo']['enabled'] and cat['new_game']['enabled']
           and entries['EasyNPC Output']['generation_policy']['mode'] == 'automated'
           and all('nexusmods.com' not in (t := (ROOT / 'tools' / fn).read_text('utf-8')) and 'nexus_link' not in t
                   for fn in ('modops_autogen.py', 'modops_gui_run.py', 'modops_newgame.py', 'modops_uia.py')))
        src = self.base / 'fomod-src'
        target = md(self.base / 'out')
        for fld, plug in _jl('[["A","Hub - Moon and Star.esp"],["B","Hub - Wyrmstooth.esp"],["C","Hub - Unwanted.esp"]]'):
            put(src / fld / plug, b'x')
        put(src / 'fomod/ModuleConfig.xml', (
            "<config><installSteps><installStep name='Patches'><optionalFileGroups><group name='Followers' type='SelectAny'><plugins>"
            "<plugin name='Moon'><files><folder source='A' destination=''/></files></plugin>"
            "<plugin name='Wyrm'><files><folder source='B' destination=''/></files></plugin>"
            "<plugin name='Other'><files><folder source='C' destination=''/></files></plugin>"
            "</plugins></group></optionalFileGroups></installStep></installSteps></config>"
        ))
        def ent(n):
            return self.entry(n, kind='nexus', modid=1, fileid=2)
        fp_r = _jl('{"fomod_plugins":{"Hub Patches":["hub - moon and star.esp","Hub - Wyrmstooth.esp"]}}')
        ans = modops.assemble_fomod(src, target, fp_r, ent('Hub Patches'))
        psrc = self.base / 'plain-src'
        pout = md(self.base / 'plain-out')
        for plug in _jl('["Env - Lux Patch.esp","Env - Lux Orbis Patch.esp","Env - 3DNPCs Patch.esp"]'):
            put(psrc / 'Data' / plug, b'x')
        put(psrc / 'Data/readme.txt', 'r')
        modops.assemble_fomod(psrc, pout, _jl('{"fomod_plugins":{"Env":["Env - Lux Patch.esp"]}}'), ent('Env'))
        ra = _jl('{"fomod_plugins":{"A":["a.esp"]}}')
        ae(({'Hub - Moon and Star.esp', 'Hub - Wyrmstooth.esp'}, 2, {'fomod_plugins': ['a.esp']}, {}, {'Env - Lux Patch.esp', 'readme.txt'}),
           ({p.name for p in target.iterdir()}, len(ans), modops.install_rule_inputs(ra, ent('A')),
            modops.install_rule_inputs(ra, ent('B')), {p.name for p in pout.iterdir()}))
