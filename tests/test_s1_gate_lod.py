import contextlib, functools, io, json, shutil, types, unittest
from fixture import FakeLod, FakeMO2, modops, put, pm, pn, po, rbytes, rjson, rtxt, wjson, ae, af, ain, at
import test_action_qa as _aq, test_t22_qa_spot as _t22, test_t37_regress as _t37
import modops_autogen as ag, modops_build_pipeline as bp, modops_uiqa as ui, modops_worldqa as wq
_jl = json.loads
TC = unittest.TestCase
SPEC = _jl('{"automation":{"enabled":true,"idle_wait_seconds":0,"worldspaces":["Tamriel","DLC2SolstheimWorld"]}}')
BASES = ('TexGen Output', 'xLODGen Terrain Output', 'DynDOLOD Output')
SOFT_GROUPS = ('jump_sprint', 'draw_sword', 'light_attacks', 'power_attack', 'block', 'flames')
FP = 'f' * 64

def _g(d, ks):
    return [functools.reduce(lambda o, k: o[int(k) if k.isdigit() else k], p.split('.'), d) for p in ks.split()]

def lod_entries():
    return [_jl('{"name":"Lux","kind":"local","plugins":["Lux.esp"]}'),
            *({'name': b, 'kind': 'generated', 'generated_output': True, 'enabled': True, 'plugins': []} for b in BASES)]

class LodChainTests(FakeLod, TC):

    def setUp(self):
        super().setUp()
        self.tools_installed()
        self.profile_files(modlist='+Lux\n', plugins='*Lux.esp\n')
        put(self.profile / '.modops-minimal-profile.json', '{}')
        wjson(self.ctx.catalogue, {'entries': [], 'lod_generation': SPEC})

    def add_output(self, base, fingerprint=FP, *, receipt=True):
        folder = self.add_mod(base, files=['x.bin'])
        if receipt:
            wjson(folder / '.modops-autogen.json', {'schema': 'modops.lod-auto.v1', 'input_fingerprint': fingerprint, 'tool': base.split()[0].lower()})
        return folder

    def run_lod(self, hooks=None, offline=False, fail_exe=None):
        h = hooks or self.hooks_for_success(fail_exe=fail_exe)
        with po(ag, 'default_hooks', h), po(ag, 'ensure_xlodgen', self.ctx.tools / 'xlodgen/x/xLODGenx64.exe',
                                            se=OSError('offline') if offline else None), pm('modops_stability.hardware_report', {'free_ram_gb': 64}):
            return modops.run_lod_chain(self.ctx, [])

    def rm(self, *names, auto=False, quar=False):
        for n in names:
            shutil.rmtree(self.mp(n), ignore_errors=True)
        for on, f in ((auto, 'modops-lod-auto.json'), (quar, 'modops-quarantine.json')):
            if on:
                (self.profile / f).unlink(missing_ok=True)

    def auto_st(self, name='modops-lod-auto.json'):
        return rjson(self.profile / name)['status']

    def pend_ex(self):
        return (self.profile / ag.PENDING_LOD_FILE).exists()

    def outputs_on_disk(self):
        return sorted(p.name for p in (self.mo2 / 'mods').iterdir() if p.name in BASES)

    def modlist(self):
        return rtxt(self.profile / 'modlist.txt')

    def plugins(self):
        return rtxt(self.profile / 'plugins.txt')

    def test_go_hooks_cli_gating_and_command_locks(self):
        with po(ag, 'autogen_lod', se=AssertionError('LOD in go')):
            modops.run_autogen(self.ctx, [])
        fake = types.SimpleNamespace(profile_dir=self.profile, profile='X', mo2=self.mo2)
        for st_, code in _jl('[["CURRENT",0],["DISABLED",0],["PARTIAL_DISABLED",1],["FAILED",1],["WAITING_FOR_NEXUS_CLICK",1]]'):
            with po(modops, 'Context', fake), po(modops, 'require_owned_profile'), po(modops, 'run_lod_command', {'status': st_}) as cmd, \
                    contextlib.redirect_stdout(io.StringIO()):
                ae(code, modops.main(['lod', '--profile', 'X']))
                cmd.assert_called_once_with(fake)
        with po(modops, 'run_lod_chain') as chain, po(modops, 'read_catalogue', []):
            for sky, mo2 in _jl('[[true,false],[false,true]]'):
                with po(modops, 'skyrim_running', sky), pm('modops_worldqa.mo2_running', mo2):
                    self.assertRaises(modops.ModopsError, modops.run_lod_command, self.ctx)
            with po(modops, 'skyrim_running', False), pm('modops_worldqa.mo2_running', False), modops._translate_profile_lock(self.ctx) as held:
                at(held)
                self.assertRaises(modops.ModopsError, modops.run_lod_command, self.ctx)
            chain.assert_not_called()
        with po(modops, 'run_lod_chain', {'status': 'CURRENT'}) as chain, po(modops, 'read_catalogue', ['entries']), \
                po(modops, 'skyrim_running', False), pm('modops_worldqa.mo2_running', False):
            ae({'status': 'CURRENT'}, modops.run_lod_command(self.ctx))
        chain.assert_called_once_with(self.ctx, ['entries'])

    def test_chain_rollbacks_kept_terrain_and_quarantine(self):
        ae(('FAILED', []), (self.run_lod(fail_exe='TexGen.exe')['status'], self.outputs_on_disk()))
        hooks = self.hooks_for_success(fail_exe='DynDOLOD.exe')
        res = self.run_lod(hooks)
        ae(_jl('["FAILED",["TexGen.exe","xLODGenx64.exe","DynDOLOD.exe"],[],["TexGen Output","xLODGen Terrain Output"],false,"+Lux\\n","FAILED",false,true]'),
           [res['status'], hooks.started, self.outputs_on_disk(), sorted(res['rolled_back']), 'enabled' in res, self.modlist(),
            self.auto_st(), self.pend_ex(), 'dyndolod' not in self.plugins().casefold()])
        h_ok = self.hooks_for_success()
        ok = self.run_lod(h_ok)
        pending = rjson(self.profile / ag.PENDING_LOD_FILE)
        sb = sorted(BASES)
        ae(['CURRENT', _jl('["TexGen.exe","xLODGenx64.exe","DynDOLOD.exe"]'), sb, sb, False, '+Lux\n', '*Lux.esp\n', sb, 'CURRENT', True],
           [ok['status'], h_ok.started, self.outputs_on_disk(), sorted(ok['pending']), 'enabled' in ok, self.modlist(), self.plugins(),
            sorted(r['mod'] for r in pending['rows']), self.auto_st('modops-lod-run.json'), ag.lod_chain_state(self.ctx)['complete']])
        at(all(r['kind'] == 'lod' and r['fingerprint'] for r in pending['rows']))
        old = {b: rbytes(self.mp(b) / 'out.bin') for b in BASES}
        self.add_mod('Newmod', plugin='New.esp')
        self.profile_files(modlist='+Newmod\n+Lux\n', plugins='*New.esp\n*Lux.esp\n')
        ae(('FAILED', sb, old),
           (self.run_lod(fail_exe='DynDOLOD.exe')['status'], self.outputs_on_disk(), {b: rbytes(self.mp(b) / 'out.bin') for b in BASES}))

    def test_kept_terrain_and_quarantine(self):
        h_nt = self.hooks_for_success()
        r_nt = self.run_lod(h_nt, offline=True)
        kept = ['DynDOLOD Output', 'TexGen Output']
        ae((_jl('[["TexGen.exe","DynDOLOD.exe"],"CURRENT",false,["DynDOLOD Output","TexGen Output"],0,"CURRENT"]'), True),
           ([h_nt.started, r_nt['status'], 'rolled_back' in r_nt, self.outputs_on_disk(), modops.lod_exit_code(r_nt), self.auto_st()],
            '遠處地形 LOD 維持原狀' in r_nt['reason']))
        self.rm(*kept, auto=True)
        modops.write_profile(self.ctx, lod_entries())
        at(all(b not in self.modlist() for b in BASES))
        for receipt in (False, True):
            self.add_output('xLODGen Terrain Output - E113', fingerprint='old', receipt=receipt)
            r2 = self.run_lod(offline=True)
            ae(_jl('["CURRENT","KEPT",true,0]'),
               [r2['status'], r2['tools']['xlodgen']['status'], ag.lod_chain_state(self.ctx)['complete'], modops.lod_exit_code(r2)])
            self.rm('TexGen Output', 'DynDOLOD Output', 'xLODGen Terrain Output - E113', auto=True)
        ae([], ag.disable_partial_lod_chain(self.ctx))
        self.add_output('TexGen Output', fingerprint='a' * 64)
        self.add_output('xLODGen Terrain Output', receipt=False)
        self.add_output('DynDOLOD Output', receipt=False)
        st_ = ag.lod_chain_state(self.ctx)
        put(self.profile / 'modlist.txt', '+TexGen Output\n+Lux\n')
        ae(_jl('[[false,true],[],false]'),
           [_g(st_, 'mixed complete'), ag.disable_partial_lod_chain(self.ctx), (self.profile / 'modops-quarantine.json').exists()])
        self.rm('xLODGen Terrain Output')
        put(self.mp('DynDOLOD Output/DynDOLOD.esm'), b'P' * 10)
        for m, t_ in (('DynDOLOD Output', 'dyndolod'), ('TexGen Output', 'texgen')):
            wjson(self.mp(m) / '.modops-autogen.json', {'schema': 'modops.lod-auto.v1', 'input_fingerprint': FP, 'tool': t_})
        self.profile_files(modlist='+TexGen Output\n+DynDOLOD Output\n+Lux\n', plugins='*Lux.esp\n*DynDOLOD.esm\n')
        with po(ag, 'autogen_lod', {'status': 'CURRENT'}), pm('modops_vfs_engine.gate'), po(modops, 'repair_active_masters'):
            rp = modops.run_lod_chain(self.ctx, [])
        ae(('PARTIAL_DISABLED', 1, '-TexGen Output\n-DynDOLOD Output\n+Lux\n', '*Lux.esp\n', {'TexGen Output', 'DynDOLOD Output'}),
           (rp['status'], modops.lod_exit_code(rp), self.modlist(), self.plugins(), set(rjson(self.profile / 'modops-quarantine.json'))))
        ents = lod_entries()
        ents[3]['plugins'] = ['DynDOLOD.esm']
        for _ in range(2):
            modops.write_profile(self.ctx, ents)
            at('-TexGen Output' in self.modlist() and '+DynDOLOD Output' not in self.modlist() and 'DynDOLOD.esm' not in self.plugins())

    def test_mixed_killed_pending_lifecycle_and_absent_outputs(self):
        for b, fp_ in zip(BASES, ('a' * 64, 'a' * 64, 'b' * 64)):
            self.add_output(b, fingerprint=fp_)
        put(self.profile / 'modlist.txt', '+TexGen Output\n+xLODGen Terrain Output\n+DynDOLOD Output\n+Lux\n')
        ae([[True, False], []], [_g(ag.lod_chain_state(self.ctx), 'mixed complete'), ag.recover_killed_lod(self.ctx)])
        wjson(self.profile / 'modops-lod-auto.json', {'status': 'RUNNING', 'input_fingerprint': 'a' * 64})
        ae((sorted(BASES), False, 'INTERRUPTED', []),
           (sorted(ag.recover_killed_lod(self.ctx)), '+DynDOLOD Output' in self.modlist(), self.auto_st(), ag.recover_killed_lod(self.ctx)))
        self.rm(quar=True)
        seen = []
        hooks = self.hooks_for_success()
        inner = hooks.launch
        hooks.launch = lambda exe, args: seen.append(self.auto_st()) or inner(exe, args)
        ae(('CURRENT', {'RUNNING'}), (self.run_lod(hooks)['status'], set(seen)))
        rec = self.mp('DynDOLOD Output/.modops-autogen.json')
        wjson(rec, {**rjson(rec), 'input_fingerprint': 'older'})
        h2 = self.hooks_for_success()
        ae(_jl('[true,"CURRENT",[],true]'),
           [ag.lod_chain_state(self.ctx)['mixed'], self.run_lod(h2)['status'], h2.started, ag.lod_chain_state(self.ctx)['complete']])

    def test_pending_lifecycle_and_absent_outputs(self):
        ae('CURRENT', self.run_lod()['status'])
        self.ctx._autogen_fresh = []
        ae(3, len(ag.load_pending_lod(self.ctx)))
        ag.clear_pending_lod(self.ctx)
        h0 = self.hooks_for_success()
        r0 = self.run_lod(h0)
        ae(_jl('[[],"CURRENT",[],false,false]'),
           [[r for r in self.ctx._autogen_fresh if r.get('kind') == 'lod'], r0['status'], h0.started, 'pending' in r0, self.pend_ex()])
        self.ctx._autogen_fresh = [{'mod': b, 'kind': 'lod', 'state_path': '', 'fingerprint': 'x'} for b in BASES]
        self.run_lod()
        af(self.pend_ex())
        self.rm(*BASES, auto=True)
        ae('CURRENT', self.run_lod()['status'])
        self.rm('DynDOLOD Output')
        self.ctx._autogen_fresh = []
        ae(([], False), (ag.load_pending_lod(self.ctx), self.pend_ex()))
        self.rm('TexGen Output', 'xLODGen Terrain Output', auto=True, quar=True)
        ae('CURRENT', self.run_lod()['status'])
        entries = lod_entries()
        self.ctx._autogen_fresh = []
        ae(sorted(BASES), sorted(r['mod'] for r in ag.load_pending_lod(self.ctx)))
        modops.write_profile(self.ctx, entries)
        at(all('+' + b in self.modlist() for b in BASES))
        rolled = modops.rollback_fresh_autogen(self.ctx, {'save_check': {}}, {'status': 'CRASH', 'reason': 'CTD'})
        ae((sorted(BASES), 'ROLLED_BACK', False), (sorted(r['mod'] for r in rolled), self.auto_st(), self.pend_ex()))
        at(all('-' + b in self.modlist() for b in BASES))
        modops.write_profile(self.ctx, entries)
        h_rej = self.hooks_for_success()
        at(all('+' + b not in self.modlist() for b in BASES) and ('REJECTED', []) == (self.run_lod(h_rej)['status'], h_rej.started))
        self.rm(*BASES, quar=True)
        self.add_output('TexGen Output')
        with po(ag, 'autogen_lod', {'status': 'FAILED'}), pm('modops_vfs_engine.gate') as gate, po(modops, 'repair_active_masters') as repair:
            rf = modops.run_lod_chain(self.ctx, [])
        at(rf['partial_chain_disabled'] == ['TexGen Output'] and gate.called and gate.call_args.kwargs.get('fix'))
        repair.assert_called_once_with(self.ctx)
        self.rm('TexGen Output')
        modops.write_profile(self.ctx, _jl((
            '[{"name":"Lux","kind":"local","plugins":["Lux.esp"]},{"name":"DynDOLOD Output - E115","kind":"generated",'
            '"generated_output":true,"enabled":true,"plugins":["DynDOLOD.esm","DynDOLOD.esp","Occlusion.esp"]},'
            '{"name":"TexGen Output - E114","kind":"generated","generated_output":true,"enabled":true,"plugins":[]}]'
        )))
        at('DynDOLOD' not in self.modlist() and 'TexGen' not in self.modlist() and '*Lux.esp' in self.plugins()
           and all(n not in self.plugins() for n in ('DynDOLOD.esm', 'DynDOLOD.esp', 'Occlusion.esp')))

class BodyslideCameraAndActionGateTests(FakeMO2, TC):

    def run_pinned(self, bridge_factory, fault='none'):
        orig = wq.run_action_qa
        with pn(wq, 'run_action_qa', lambda *a, **k: orig(*a, place_spot=True, pin_camera=True, **k)):
            return _aq.ActionQAOffline().run_actions(fault, bridge_factory=bridge_factory)

    def test_bodyslide_camera_action_and_native_gates(self):
        ev = self.mo2 / 'modops/bodyslide-merge-failed.json'
        bp._write_body_failure_evidence(self.ctx, {'output_mod': 'BS', 'preset': 'P'}, 'X', 'd')
        at(ev.is_file())
        bp._clear_body_failure_evidence(self.ctx)
        af(ev.exists())
        bp._clear_body_failure_evidence(self.ctx)
        def vd(**ov):
            return {**{n: {'status': 'PASS'} for n in wq.CAMERA_JUDGED_GROUPS}, **ov}
        blk, warn = ui.camera_gate(vd(draw_sword=_jl('{"status":"FAIL","reason":"VISION_WRONG_CHOICE"}'),
                                      block=_jl('{"status":"UNVERIFIED","reason":"VISION_LOW_CONFIDENCE"}')))
        ae(([], {'draw_sword', 'block'}, (['third_person'], []), (['third_person'], []), ['third_person'], ['third_person']),
           (blk, {w['group'] for w in warn}, ui.camera_gate(vd(third_person={'status': 'FAIL'})),
            ui.camera_gate(vd(third_person={'status': 'UNVERIFIED'})), ui.camera_gate({})[0], ui.camera_gate(None)[0]))
        asked = []
        def judge(path, prompt, choices, expected, **kw):
            asked.append((prompt, expected))
            return {'status': 'PASS', 'backend': 'x', 'answer': {'choice': expected, 'confidence': 0.95}}
        at((ui.camera_verdict({'path': 'a.png'}, judge=judge, gating=True)['status'], len(asked)) == ('PASS', 1)
           and 'rendered, opaque and present' in asked[0][0] and 'head to' not in asked[0][0])
        asked.clear()
        ae(('PASS', 2), (ui.camera_verdict({'path': 'a.png'}, judge=judge)['status'], len(asked)))
        asked.clear()
        ui.camera_group_verdict({'screenshot': {'path': 'a.png'}}, judge=judge, gating=True)
        ae(['present'], [x[1] for x in asked])
        class _B(_t37.ZoomBridge):
            def __init__(s, clock, mode='', **kw):
                super().__init__(clock, **kw)
                s.mode = mode
                s.spots = 0
            def request(s, cmd, **kw):
                if s.mode == 'los' and cmd == 'camera_los':
                    raise wq.NativeQAError('NATIVE_REPLY_TIMEOUT')
                s.spots += cmd == 'spot'
                if s.mode == 'refuse':
                    s.refuse_frame = s.spots >= 2
                elif s.mode == 'drift' and cmd == 'spot':
                    s.drift = s.spots >= 2
                    if s.drift:
                        s.state.update(pos_x=17000.0, pos_y=-46000.0, pos_z=-100.0, yaw=0.0)
                rep = super().request(cmd, **kw)
                if s.mode == 'tilt' and s.spots >= 2 and (rep.get('attack_state') or rep.get('blocking') or rep.get('casting_flames')):
                    return dict(rep, pitch=1.2)
                return rep
        def pin(mode='', fault='none', **kw):
            return self.run_pinned(lambda c: _B(c, mode, **kw) if mode else _t37.ZoomBridge(c, **kw), fault=fault)
        def grp(r, n):
            return next(g for g in r['groups'] if g['name'] == n)
        res, _, br = pin('refuse')
        ae(('PASS', 0), (res['status'], br.calls.count('yaw_step')))
        for n in SOFT_GROUPS:
            row = grp(res, n)
            ae(_jl('["PASS","CAMERA_FRAME_UNVERIFIED","SKIPPED",false]'),
               [*_g(row, 'status camera_report.frame_camera.reason camera_report.shot.status'), 'screenshot' in row])
        at(grp(res, 'jump_sprint')['during']['sprinting'] and grp(res, 'draw_sword')['after']['weapon_drawn']
           and grp(res, 'light_attacks')['during']['attack_state'] > 0 and grp(res, 'block')['during']['blocking']
           and grp(res, 'flames')['during']['casting_flames']
           and 'screenshot' in grp(res, 'third_person') and 'camera_report' not in grp(res, 'third_person'))
        b_v, w_v = ui.camera_gate({g['name']: ui.camera_group_verdict(g, judge=judge, gating=g['name'] == ui.CAMERA_GATING_GROUP)
                                   for g in res['groups'] if g['name'] in wq.CAMERA_JUDGED_GROUPS})
        r_drift = pin('drift', drift=False)[0]
        r_tilt = pin('tilt')[0]
        r_tp = pin(refuse_frame=True)[0]
        ae((([], set(SOFT_GROUPS)), _jl('["UNVERIFIED","QA_SPOT_UNVERIFIED","sheathe_first_person"]'),
            _jl('["UNVERIFIED","CAMERA_FRAME_UNVERIFIED","third_person"]')),
           ((b_v, {w['group'] for w in w_v}), _g(r_drift, 'status reason failed_group'), _g(r_tp, 'status reason failed_group')))
        for n in SOFT_GROUPS:
            ae(_jl('["PASS","QA_SPOT_UNVERIFIED","SKIPPED","SKIPPED"]'),
               _g(grp(r_drift, n), 'status camera_report.place_at_spot.reason camera_report.level.status camera_report.shot.status'))
        at(r_tilt['status'] == 'PASS' and 'camera_report' not in grp(r_tilt, 'third_person'))
        for n in ('light_attacks', 'power_attack', 'block', 'flames'):
            ae(_jl('["CAMERA_NOT_LEVEL_DURING_ACTION","SKIPPED"]'),
               _g(grp(r_tilt, n), 'camera_report.level_during_action.reason camera_report.shot.status'))
        for fault, rsn, gname in _jl((
            '[["unconfirmed_attack","ATTACK_STATE_UNVERIFIED","light_attacks"],["unconfirmed_block","BLOCK_STATE_UNVERIFIED","block"],'
            '["unconfirmed_cast","CAST_STATE_UNVERIFIED","flames"],["unconfirmed_sprint",null,"jump_sprint"]]'
        )):
            r_f = pin('refuse', fault=fault)[0]
            ae(['UNVERIFIED', gname], _g(r_f, 'status failed_group'))
            if rsn:
                ain(r_f['reason'], (rsn, 'NATIVE_STATE_UNVERIFIED'))
        r_los = pin('los')[0]
        r_ok, _, br_ok = pin()
        r_sp = _t22.SpotActionTests().run_with_spot(drift=True)[0]
        ae(_jl('[["PASS",true,false],["PASS",0,false],["UNVERIFIED","QA_SPOT_UNVERIFIED"]]'),
           [[r_los['status'], *_g(grp(r_los, 'light_attacks'), 'camera_clear.light_attacks.unavailable camera_clear.light_attacks.clear')],
            [r_ok['status'], br_ok.calls.count('yaw_step'), hasattr(wq, 'CAMERA_CLEAR_MAX_STEPS')], _g(r_sp, 'status reason')])
