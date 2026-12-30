import contextlib, io, json, tempfile, types, unittest
from pathlib import Path
from unittest import TestCase as TC
from fixture import FakeClock, FakeMO2, put, po, rbytes, rjson, rtxt, wjson, md, ae, ain, at, af
import modops_loggates as lg, modops_newgame as ng, modops_tour as tour, modops_worldqa as wq
_jl, _NS = json.loads, types.SimpleNamespace
_T, _F, _N = lambda *a, **k: True, lambda *a, **k: False, lambda *a, **k: None
def _err(e): raise e

def _at(d, p):
    for k in p.split('.'):
        d = d[int(k)] if isinstance(d, (list, tuple)) else k[:-1] in d if k.endswith('!') else d.get(k[:-1]) if k.endswith('?') else d[k]
    return d

def _pk(d, ks):
    return [_at(d, k) for k in ks.split()]

def _ck(d, ks, exp):
    ae(_jl(exp) if isinstance(exp, str) else list(exp), _pk(d, ks))

class FakeSender:

    def __init__(self, *, pid=4242, on_key=None):
        self.pid, self.keys, self.on_key, self.sent = pid, [], on_key, 0
    guard = _N

    def key(self, name, hold_ms=80, **_kw):
        self.keys.append(name)
        self.sent += 1
        if self.on_key:
            self.on_key(name)

class FakeNative:
    COMMANDS, TOUR = set(wq.NativeQAControl.COMMANDS), wq.NativeQAControl.TOUR

    def __init__(self, states, *, extra_commands=()):
        self.COMMANDS = set(self.COMMANDS) | set(extra_commands)
        self._states, self.started, self.requests, self.restored_calls = list(states), True, [], 0

    def request(self, cmd, **_kw):
        self.requests.append(cmd)
        if cmd == 'state':
            return dict(self._states.pop(0) if len(self._states) > 1 else self._states[0])
        return {'ok': True, 'command': cmd.split()[0]}

    def restore(self, *, alive):
        self.restored_calls += 1
        return {'status': 'VERIFIED' if alive() else 'PROCESS_GONE'}

class MainMenuReturnTests(TC):

    def _rtm(self, states, *, extra=(), alive=_T, health=_F, **kw):
        clk, snd = FakeClock(), FakeSender()
        nat = FakeNative(_jl(states) if isinstance(states, str) else states, extra_commands=extra)
        return (wq.return_to_main_menu(snd, nat, pid=4242, process_alive=alive, health_check=health, sleep=clk.sleep, clock=clk.now, **kw), snd, nat)

    def test_already_at_main_menu_fast_path(self):
        res, _, _ = self._rtm('[{"ok":false,"ready":false,"main_menu_open":true,"open_menus":["Main Menu"]}]')
        _ck(res, 'status reason method pid relaunched', '["PASS","ALREADY_AT_MAIN_MENU","already",4242,false]')

    def test_journal_quit_to_main_menu_in_process_clamps_to_quit_and_never_downs_after_enter(self):
        res, snd, nat = self._rtm((
            '[{"ok":true,"ready":true,"restored":false,"open_menus":[],"cell_form_id":107135},'
            '{"ok":true,"ready":true,"journal_menu_open":true,"open_menus":["Journal Menu"]},'
            '{"ok":true,"ready":true,"open_menus":["Journal Menu","MessageBoxMenu"]},'
            '{"ok":false,"ready":false,"main_menu_open":true,"open_menus":["Main Menu"],"cell_form_id":0}]'
        ), timeout_s=5.0)
        _ck(res, 'status reason method pid relaunched', '["PASS","MAIN_MENU_REACHED","journal_quit_to_main_menu",4242,false]')
        at((['Escape', *['Down'] * 10, 'Enter', 'Down', 'Up', 'Enter', 'Enter'], 1) == (snd.keys, nat.restored_calls) and 'menus_close' in nat.requests)

    def test_native_main_menu_command_path(self):
        res, snd, nat = self._rtm(
            '[{"ok":true,"ready":true,"restored":true,"cell_form_id":107135},{"ok":false,"ready":false,"open_menus":["Main Menu"],"cell_form_id":0}]',
            extra=('main_menu',))
        _ck(res, 'status method relaunched', '["PASS","native_main_menu",false]')
        at(snd.keys == [] and 'main_menu' in nat.requests)

    def test_process_exit_health_fail_and_timeout_fail_closed(self):
        st = '[{"ok":true,"ready":true,"restored":true,"journal_menu_open":true}]'
        a_seq, h_seq = iter((True, True, False)), iter((False, True))
        _ck(self._rtm(st, alive=lambda: next(a_seq, False), timeout_s=2.0)[0], 'status reason', '["FAIL","PROCESS_EXITED_DURING_MENU_RETURN"]')
        _ck(self._rtm(st, health=lambda: next(h_seq, True), timeout_s=2.0)[0], 'status reason', '["FAIL","HEALTH_FAILED_DURING_MENU_RETURN"]')
        _ck(self._rtm(st, timeout_s=0.6)[0], 'status reason', '["UNVERIFIED","MAIN_MENU_RETURN_TIMEOUT"]')

    def test_loading_fader_and_empty_menus_never_falsely_prove_main_menu(self):
        for menus in (['Loading Menu'], ['Fader Menu'], ['RaceSex Menu'], ['Journal Menu'], []):
            af(wq._is_main_menu_state({'ok': False, 'ready': False, 'cell_form_id': 0, 'open_menus': menus}, frame=None), menus)
        vis = {'path': 'mm.png', 'image': {'mean_luma': 60.0, 'spread_luma': 20.0, **wq._MENU_STALL_BG}}
        for st, kw, exp in (
            ('{"ok":false,"ready":false,"open_menus":["Main Menu"]}', {'frame': None}, True),
            ('{"ok":false,"ready":false,"main_menu_open":true}', {'frame': None}, True),
            ('{"ok":false,"ready":false,"open_menus":[]}', {'frame': vis}, True),
            ('{"ok":false,"ready":false,"open_menus":["Loading Menu"]}', {'frame': vis}, False),
            ('{"ok":true,"ready":false,"cell_form_id":0,"open_menus":[]}', {'menu_opened': True}, True),
            ('{"ok":true,"ready":true,"cell_form_id":0,"open_menus":[]}', {'menu_opened': True}, False)):
            ae(exp, bool(wq._is_main_menu_state(_jl(st), **kw)))
        for k in ng.SCANCODES:
            ain(wq._NG_KEY_MAP.get(k, k.upper()), wq.SCAN, k)

class NewGameInProcessStageTests(TC):

    def _mk_save(self, saves, stem):
        put(saves / f'{stem}.ess', b'TESV_SAVEGAME' + b'\x00' * 64)
        put(saves / f'{stem}.skse', b'SKSE' + b'\x00' * 32)

    def test_new_game_stage_runs_ap_and_in_process_reload_with_zero_relaunches(self):
        with tempfile.TemporaryDirectory() as td:
            saves = Path(td)
            owner, old_auto = put(saves / 'OwnerSave.ess', b'OWNER'), put(saves / 'Autosave2_old.ess', b'TESV_OLD_AUTO')
            clk, menu_calls, land_n = FakeClock(), [], [0]
            nat = FakeNative(_jl((
                '[{"ok":true,"ready":false,"open_menus":["RaceSex Menu"]},'
                '{"ok":true,"ready":true,"menu_blocked":false},{"ok":true,"ready":true,"menu_blocked":false}]'
            )))

            def fake_prove(_s, _pid, *, saves_dir, slot, **_kw):
                land_n[0] += 1
                self._mk_save(Path(saves_dir), slot)
                return _jl('{"status":"PASS","reason":"LANDED","location":"Riverwood"}')

            def fake_auto(_s, _pid, saves_dir, **_kw):
                old_auto.unlink(missing_ok=True)
                self._mk_save(Path(saves_dir), 'Autosave1_0001')
                return _jl('{"status":"PASS","reason":"COSAVE_OK","save":"Autosave1_0001"}')
            with po(ng, 'drive_ap'), po(ng, 'console_load'), po(ng, 'prove_landing', se=fake_prove), po(ng, 'prove_autosave', se=fake_auto), \
                 po(ng, 'cosave_log_gate', _jl('{"status":"PASS","problems":[]}')):
                ev = wq.run_new_game_stage({'ap_start_wait': 30, 'load_wait': 45}, pid=4242, saves_dir=saves, active=['Skyrim.esm', ng.AP_PLUGIN],
                    refs=_jl('{"menu":["01000800"],"trigger":["01000801"]}'), sender=FakeSender(), native=nat,
                    return_to_menu=lambda: menu_calls.append('called') or _jl('{"status":"PASS","reason":"MAIN_MENU_REACHED","pid":4242,"relaunched":false}'),
                    sleep=clk.sleep, now=clk.now)
            _ck(ev, 'status single_launch pid relaunches owner_saves_untouched', '["PASS",true,4242,0,true]')
            ae((['called'], 2), (menu_calls, land_n[0]))
            at(sum(clk.slept) < 25.0 and owner.is_file() and old_auto.is_file() and rbytes(old_auto) == b'TESV_OLD_AUTO'
               and not (saves / (ng.SAVE_SLOT + '.ess')).exists())

    def test_new_game_stage_fails_closed_when_reload_menu_return_fails(self):
        with tempfile.TemporaryDirectory() as td:
            clk = FakeClock()
            with po(ng, 'drive_ap'), po(ng, 'prove_landing',
                 se=lambda _s, _p, *, saves_dir, slot, **_k: (self._mk_save(Path(saves_dir), slot), {'status': 'PASS', 'reason': 'LANDED'})[1]):
                ev = wq.run_new_game_stage(_jl('{"steps":[{"key":"enter"}],"ap_start_wait":0}'), pid=4242, saves_dir=Path(td),
                    active=['Skyrim.esm', ng.AP_PLUGIN], refs=_jl('{"menu":["01"],"trigger":["02"]}'), sender=FakeSender(),
                    return_to_menu=lambda: _jl('{"status":"FAIL","reason":"PROCESS_EXITED_DURING_MENU_RETURN"}'), sleep=clk.sleep, now=clk.now)
            _ck(ev, 'status reason', '["FAIL","RELOAD_MENU_RETURN_PROCESS_EXITED_DURING_MENU_RETURN"]')

class UnifiedSessionStateMachineTests(TC):

    def _ctx(self, td):
        r = Path(td)
        return _NS(mo2=r / 'mo2', profile_dir=md(r / 'mo2/profiles/P'), catalogue=wjson(r / 'cat.json', {'entries': []}),
            ini=r / 'ini', game=r / 'game')

    def _sess(self, ctx, **kw):
        kw.setdefault('return_to_menu', lambda pid: {'status': 'PASS', 'pid': pid})
        kw.setdefault('close', lambda pid: {'status': 'PASS'})
        return wq.run_unified_qa_session(ctx, **kw)

    def test_world_first_and_new_game_first_single_launch_transitions(self):
        with tempfile.TemporaryDirectory() as td:
            ctx = self._ctx(td)
            for order, expected_seq in _jl((
                '[["world_first",["world","c1","tour","menu_return","new_game","close"]],'
                '["new_game_first",["new_game","menu_return","world","c1","tour","close"]]]'
            )):
                with self.subTest(order=order):
                    seq, boots = [], []
                    st = lambda n, **ex: lambda pid: (seq.append(n), {'status': 'PASS', 'pid': pid, **ex})[1]
                    res = self._sess(ctx, order=order, boot=lambda: (boots.append(4242), {'status': 'PASS', 'pid': 4242})[1],
                        world_stage=st('world'), c1_stage=st('c1'), tour_stage=st('tour', stops={}), new_game_stage=st('new_game'),
                        return_to_menu=st('menu_return', relaunched=False), close=st('close'))
                    _ck(res, 'status single_launch.launch_count single_launch.relaunches single_launch.single_launch_verified single_launch.state',
                        '["PASS",1,0,true,"DONE"]')
                    ae((expected_seq, [4242]), (seq, boots))

    def test_pid_change_without_fallback_is_rejected(self):
        (sess := wq.SingleLaunchSession()).record_launch(4242)
        sess.assert_same_pid(4242)
        with self.assertRaisesRegex(RuntimeError, 'PID changed'):
            sess.assert_same_pid(9999)
        with self.assertRaises(ValueError):
            sess.transition('BOGUS')

    def test_crash_no_fallback_vs_bounded_fallback_recovery(self):
        with tempfile.TemporaryDirectory() as td:
            ctx = self._ctx(td)
            crash_w = lambda pid: {'status': 'CRASH', 'reason': 'NEW_CRASH_LOG', 'pid': pid, 'probable_mod': 'BadMod'}
            res1 = self._sess(ctx, boot=lambda: {'status': 'PASS', 'pid': 1001}, world_stage=crash_w,
                new_game_stage=lambda pid: _err(AssertionError('must not run without fallback')), allow_fallback_relaunch=False)
            _ck(res1, 'status single_launch.launch_count single_launch.fallback_used single_launch.state', '["CRASH",1,false,"CRASHED"]')
            ain('crash_attribution', res1['diagnosis']['failure_classes'])
            pids, ran_ng = iter((2001, 2002)), []
            res2 = self._sess(ctx, boot=lambda: {'status': 'PASS', 'pid': next(pids)}, world_stage=lambda pid: {'status': 'PASS', 'pid': pid},
                return_to_menu=lambda pid: {'status': 'FAIL', 'reason': 'PROCESS_EXITED_DURING_MENU_RETURN', 'pid': pid},
                new_game_stage=lambda pid: (ran_ng.append(pid), {'status': 'PASS', 'pid': pid})[1], allow_fallback_relaunch=True)
            _ck(res2, 'status reason single_launch.launch_count single_launch.fallback_used single_launch.single_launch_verified single_launch.state',
                '["UNVERIFIED","FALLBACK_RECOVERED",2,true,false,"DONE"]')
            ae([2002], ran_ng)
            pids3, ran_ng3 = iter((3001, 3002)), []
            res3 = self._sess(ctx, boot=lambda: {'status': 'PASS', 'pid': next(pids3)}, world_stage=crash_w,
                c1_stage=lambda pid: _err(AssertionError('c1 skipped after world crash')),
                new_game_stage=lambda pid: (ran_ng3.append(pid), {'status': 'PASS', 'pid': pid})[1], allow_fallback_relaunch=True)
            _ck(res3, 'status reason single_launch.launch_count single_launch.fallback_used single_launch.state',
                '["CRASH","WORLD_NEW_CRASH_LOG",2,true,"CRASHED"]')
            ae([3002], ran_ng3)

class AutoDiagnosisAndRepairTests(FakeMO2, TC):

    def setUp(self):
        super().setUp()
        md(self.ctx.profile_dir)

    def test_all_8_failure_classes_diagnosed_and_repaired_with_baseline_protection(self):
        wjson(self.ctx.catalogue, _jl((
            '{"stability_baseline":[{"name":"Crash Logger 1.27.0"}],"entries":[{"name":"Crash Logger 1.27.0","enabled":true},'
            '{"name":"BadCrashMod","enabled":true},{"name":"PGPatcher Output","enabled":true},{"name":"ModOps - CHT Fill","enabled":true},'
            '{"name":"Pandora Output","enabled":true},{"name":"ModOps - Conflict Patch","enabled":true}]}'
        )))
        put(self.pf('modlist.txt'),
            '+BadCrashMod\n+Crash Logger 1.27.0\n+PGPatcher Output\n+ModOps - CHT Fill\n+Pandora Output\n+ModOps - Conflict Patch\n')
        put(self.pf('plugins.txt'), '*Skyrim.esm\n')
        put(self.ctx.mo2 / 'mods/BadCrashMod/SKSE/Plugins/BadCrash.dll', b'MZ')
        for rel, fpv in _jl((
            '[["PGPatcher Output/.modops-generate.json","fp-pg"],["ModOps - CHT Fill/.modops-cht-fill.json","fp-cht"],'
            '["Pandora Output/.modops-autogen.json","fp-pan"]]'
        )):
            wjson(self.ctx.mo2 / 'mods' / rel, {'fingerprint': fpv})
        gates = lg.merge_e4(_jl((
            '{"status":"PASS","blockers":[],"oar":{"status":"UNVERIFIED","reason":"OAR_LOG_GATE","blocking":true,"error_lines":["[E] OAR bad"]},'
            '"rule_triage":{"dead_inis":["dead_DISTR.ini (SomeMod, 2/2)"]}}'
        )), _jl((
            '{"skse_cosave":{"status":"FAIL","reason":"SKSE_PLUGIN_REJECTED","evidence":["BadCrash.dll incompatible"]},'
            '"engine_fixes_preload":{"status":"PASS"},"community_shaders":{"status":"FAIL","reason":"CS_INIT_OR_COMPILE_ERROR",'
            '"evidence":["[E] True PBR parallax shader compile failed"]},"cs_cht":{"status":"FAIL","reason":"CS_CHT_INIT_ERROR",'
            '"evidence":["atlas failed"]},"trp":{"status":"UNVERIFIED","reason":"TRP_INIT_NOT_CONFIRMED","blocking":true,"evidence":["loaded=False"]},'
            '"papyrus":{"status":"FAIL","reason":"PAPYRUS_STACK_DUMP","evidence":["stack dump"],"unbound_scripts":["orphan_script"]},'
            '"skse_inactive":{"status":"REPORTED","inactive":[{"log":"x.log","line":"remains disabled"}]}}'
        )))
        ain('TRP_INIT_NOT_CONFIRMED', gates['blockers'])
        rep = wq.dispatch_auto_repairs(self.ctx, {**_jl((
            '{"status":"CRASH","reason":"NEW_CRASH_LOG","dlls":["BadCrash.dll"],"probable_mod":"BadCrashMod",'
            '"crash":{"mapping":{"probable_mod":"BadCrashMod","via":"dll:BadCrash.dll"}},'
            '"crash_diagnosis":{"status":"DIAGNOSED","module":"BadCrash.dll","hints":[{"code":"SPELL_MAGIC_EFFECT","hint":"spell"}]},'
            '"blocking_defects":[{"code":"RENDER_ARTIFACT","repair":"texture_qa","captures":["a.png"]},'
            '{"code":"ENGLISH_LEAK","repair":"cht","captures":["b.png"]},{"code":"HUD_OVERLAP","repair":"hud_layout","captures":["c.png"]}],'
            '"screenshots":[{"label":"s1","image":{"purple_share":0.05,"visual_fidelity":{"warnings":["SKY_WHITE_CLIPPED"]}}}],'
            '"ui_qa":{"checks":[{"name":"mcm_open","status":"FAIL","reason":"MCM_FAILED"}]},'
            '"combat_vision":{"tpose-1h":{"status":"FAIL","reason":"TPOSE"}},'
            '"perf":{"status":"FAIL","reason":"PERF_P1_LOW_FPS_BELOW_25"},"focus_qa":{"status":"FAIL","reason":"FOCUS_LOSS_FREEZES_THE_GAME"}}'
        )), 'log_gates': gates}, tour_receipt=_jl((
            '{"settings":[["iMaxDesired:Particles",14000,10000]],"stops":{"whiterun":{"status":"DEFECT",'
            '"defects":["ground_hole","black_face"],"mods":{"ground_hole":["ModX"]}}},"endurance":{"status":"FAIL","bad":["vram"]}}'
        )), apply=True)
        ae(set('skse_dll_failure crash_attribution texture_pbr_error cht_glyph_leak mcm_ini_drift animation_spell_papyrus render_display_config tour_visual_defect'.split()),
           set(rep['diagnosis']['failure_classes']))
        _ck(rjson(self.pf('modops-tool-marks.json')), 'conflict_patch! conflict_patch face_forward', '[true,null,null]')
        at(any(a['culprit'] == 'BadCrashMod' and a['outcome'] == 'QUARANTINED' for a in rep['actions']))
        rep_base = wq.dispatch_auto_repairs(self.ctx, _jl('{"status":"CRASH","reason":"NEW_CRASH_LOG","probable_mod":"Crash Logger 1.27.0"}'), apply=True)
        at(any(a['culprit'] == 'Crash Logger 1.27.0' and a['outcome'] == 'REFUSED' for a in rep_base['actions']))

    def test_tour_judge_en_keeps_broken_glyph_detection_without_flagging_english(self):
        seen_choices = {}
        tour.judge(_jl('{"frames":["a.png"],"facts":{"purple":0,"floating":0,"luma":80,"fps":60,"flicker":0}}'),
            _jl('{"kind":"menu","zh":"選單","en":"Menu"}'),
            lambda _p, _q, ch, _e: (seen_choices.update(ch), _jl('{"status":"PASS","answer":{"choice":"clean"}}'))[1], lang='en')
        at('english_text' in seen_choices and 'mojibake' in seen_choices['english_text'] and 'English words' not in seen_choices['english_text'])

    def test_c1_stage_uses_fast_native_tour_coc_when_native_provided(self):
        nat, clk, res, ev = FakeNative(_jl('[{"ok":true,"ready":true}]')), FakeClock(1.0), {}, {}
        cfg = _jl('{"warmup_s":0,"specs":[{"key":"whiterun","command":"coc whiterunorigin","editor_id":"WhiterunOrigin","form_id":107135,"kind":"exterior","exact":true,"worldspace_form_id":107119}]}')
        sample_seq = iter(_jl((
            '[{"loaded":true,"cell":{"formId":"000014FF","isExterior":true,"worldspaceFormId":"0000003C"}},'
            '{"loaded":true,"cell":{"formId":"0001A27F","isExterior":true,"worldspaceFormId":"0001A26F"}},'
            '{"loaded":true,"cell":{"formId":"0001A27F","isExterior":true,"worldspaceFormId":"0001A26F"}}]'
        )))
        last_cell = _jl('{"loaded":true,"cell":{"formId":"0001A27F","isExterior":true,"worldspaceFormId":"0001A26F"}}')
        perf_ok = _jl('{"ok":true,"vista_locked":true,"perf_frames":100,"perf_seconds":10,"perf_median_fps":60,"perf_p1_low_fps":55,"perf_avg_fps":60,"perf_max_frame_ms":20}')
        with po(wq, '_console_visit_hop', se=AssertionError('must use native tour coc')):
            aborted = wq.run_c1_stage(res, ev, cfg=cfg, fg=False, sender=FakeSender(), native=nat, perf_request=lambda _: perf_ok,
                capture=lambda _l: {'path': 'x.png'}, wait=lambda s: (clk.sleep(s or 0.5), False)[1],
                sample=lambda: next(sample_seq, last_cell), alive=_T, crash_probe=_N, budget=None, finish=_T, mark=_N, latest_crash=_N, clock=clk.now)
        at(not aborted and 'tour coc whiterunorigin' in nat.requests and len(res['c1']['vistas']) == 1)

    def test_mcm_apply_keeps_owner_edits_and_passes_case_insensitive_numeric_readback(self):
        import modops_mcm as mcm
        put(self.pf('modlist.txt'), f'+{mcm.MOD_NAME}\n+Synth\n')
        put(self.ctx.mo2 / 'mods/Synth/MCM/Config/Synth/settings.ini', '[General]\nbOn=0\nfScale=1.0\nsCap=abc\n')
        with contextlib.redirect_stdout(io.StringIO()):
            mcm.apply(self.ctx.mo2, self.ctx.profile_dir, _jl('{"Synth":{"General":{"bOn":1,"fScale":1.5,"sCap":"x"}}}'))
        target = put(self.ctx.mo2 / 'mods' / mcm.MOD_NAME / 'MCM/Settings/Synth.ini', '[general]\nbon=9\nfscale=1.500000\nscap=x\n', newline='\n')
        with contextlib.redirect_stdout(io.StringIO()):
            rep = mcm.apply(self.ctx.mo2, self.ctx.profile_dir, _jl('{"Synth":{"General":{"bOn":2,"fScale":1.5,"sCap":"y"}}}'))
        _ck(rep, 'presets.Synth.outcome presets.Synth.effective_verified blockers presets.Synth.owner_kept', '["APPLIED",true,[],["General.bOn"]]')
        at('bOn=9' in rtxt(target) and 'sCap=y' in rtxt(target))

    def test_runtime_tour_dict_with_list_stops_and_local_saves_resolution(self):
        put(self.pf('SkyrimPrefs.ini'), '[Particles]\niMaxDesired=14000\n')
        put(self.pf('settings.ini'), '[General]\nlocal_saves=true\n')
        ae(self.pf('saves'), ng.resolve_saves_dir(self.ctx))
        runtime_tour = _jl((
            '{"stops":[{"id":"whiterun","kind":"place"}],"rows":{"whiterun":{"status":"DEFECT","defects":["ground_hole"],'
            '"mods":{"ground_hole":["TerrainMod"]}}},"settings":{"iMaxDesired:Particles":10000,'
            '"fMusicUnDuckingSeconds:Audio":0,"uLargeRefLODGridSize:General":null},"laps":[]}'
        ))
        norm = wq._tour_receipt_for_diag(self.ctx, runtime_tour)
        at('tour_visual_defect' in lg.classify_live_failures({}, tour_receipt=runtime_tour)['failure_classes']
           and {'mcm_ini_drift', 'tour_visual_defect'} == set(lg.classify_live_failures({}, tour_receipt=norm)['failure_classes']))

    def test_r2_crit01_and_crit02_single_launch_new_game_and_stall_dispatch(self):
        import modops
        put(self.ctx.mo2 / 'mods/Alternate Perspective' / ng.AP_PLUGIN, b'TES4')
        put(self.pf('modlist.txt'), '+Alternate Perspective\n')
        put(self.pf('plugins.txt'), f'*{ng.AP_PLUGIN}\n')
        self.ctx.catalogue = wjson(self.base / 'catalog.json',
            _jl('{"schema":"modops.modlist-catalog.v1","entries":[],"new_game":{"enabled":true,"timeout_seconds":60}}'))
        self.ctx._go_report = _jl('{"mode":"VERIFY","startup":{"status":"PASS"},"ime":{},"prune":{}}')
        self.ctx._go_launch_budget = _NS(launch_attempts=1, game_pids={4242}, wer_clones=[])
        seen_ng, args = {}, _NS(save_check=False, _smoke=False, advisor=False, no_advisor=True, launch_timeout=60)
        wqa_ok = _jl('{"status":"PASS","reason":"WORLD_PASS","startup":{"status":"PASS"},"profile_restored":true,"game_closed":true,"evidence":{},"attempts":[],"new_game_e3":{"status":"PASS","reason":"E3_OK"}}')
        with po(ng, 'resolve_ap_refs', _jl('{"menu":["01000800"],"trigger":["01000801"]}')), \
             po(modops.modops_worldqa, 'world_qa', se=lambda _c, **kw: (seen_ng.update(arg=kw.get('new_game')), wqa_ok)[1]), po(modops, 'prune'):
            rc = modops.run_one_game_stage(self.ctx, args, [])
        rec = rjson(self.pf('modops-newgame-e3.json'))
        at((0, _jl('{"menu":["01000800"],"trigger":["01000801"]}')) == (rc, seen_ng['arg']['refs'])
           and ng.AP_PLUGIN in seen_ng['arg']['active'] and rec['status'] == 'PASS' and rec.get('input_fingerprint'))
        with po(ng, 'run_ap_cycle', se=AssertionError('must be cached E3 CURRENT')):
            ev2 = modops.go_ap_cycle(self.ctx)
        ae((True, 'PASS'), (rjson(self.pf('modops-newgame-e3.json')).get('cached'), ev2.get('status')))
        for stall in _jl('[{"plugin":"Hang.dll","message_type":0},{"plugin":"Hang.dll","source":"SkyLine.log"}]'):
            at(wq.relaunch_reason({'status': 'UNVERIFIED', 'reason': 'KDATALOADED_STALL', 'keys_sent': 0, 'game_closed': True, 'stall': stall}) is None)
        named = []
        with po(modops.modops_worldqa, 'world_qa', _jl((
            '{"status":"UNVERIFIED","reason":"KDATALOADED_STALL","startup":{"status":"UNVERIFIED"},'
            '"profile_restored":true,"game_closed":true,"evidence":{},"attempts":[]}'
        ))), po(modops, 'name_crash', se=lambda _c, _r, w, _t: named.append((w.get('status'), w.get('reason')))):
            ae((1, [('CRASH', 'KDATALOADED_STALL')]), (modops.run_one_game_stage(self.ctx, args, []), named))
        for st_d, exp in (
            ('{"plugin":"CommunityShaders.dll","handle":51}', False),
            ('{"plugin":"CommunityShaders.dll","handle":51,"message_type":8}', False),
            ('{"plugin":"BakedGoods.dll","handle":25,"message_type":0}', True),
            ('{"plugin":"BakedGoods.dll","source":"SkyLine.log"}', True)):
            ae(exp, bool(wq._early_menu_stall_actionable(self.ctx, _jl(st_d))))
        now_t = put(self.ctx.ini / 'SKSE/CommunityShaders.log', '[Unified Water] Building disk cache...\n').stat().st_mtime
        for dt_s, exp in ((20.0, False), (65.0, True)):
            ae(exp, bool(wq._early_menu_stall_actionable(self.ctx, {'plugin': 'BakedGoods.dll', 'message_type': 0}, now_wall=now_t + dt_s)))
