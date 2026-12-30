from __future__ import annotations
import argparse, ast, configparser, contextlib, errno, functools, hashlib, importlib, inspect, io, json, os, re
from pathlib import Path
import random, shlex, struct, subprocess, sys, tempfile, tokenize, unicodedata, unittest
from unittest import TestCase as TC, mock
from fixture import CHILD_LIMIT, FakeMO2, ROOT, cached_readonly_ast, modops, ae, af, ain, at, md, pm, pn, po, put, rbytes, rjson, rtxt, wjson
import modops_combat_qa as combat_qa, modops_mcm as mcm, modops_models as models
from modops_shared import atomic_replace_bytes, run_hidden
import modops_stability as st, modops_translate as tr, modops_uiqa as uiqa, modops_vision as vision, modops_worldqa as wq, run_parallel as run_par
from test_t8a_combat_qa import Clock as CombatClock, World as CombatWorld
_jl, _sp = json.loads, struct.pack
def _err(e): raise e
_CHOICES = {'a': 'Choice A', 'b': 'Choice B'}
_OK_ANS = _jl('{"ok":true,"answer":{"choice":"a","confidence":0.95,"reason":"ok"}}')
_QUOTA_ANS = _jl('{"ok":false,"status":"QUOTA_EXHAUSTED","error":"QUOTA_EXHAUSTED"}')

def _at(d, p):
    for k in p.split('.'):
        d = d[int(k)] if isinstance(d, (list, tuple)) else k[:-1] in d if k.endswith('!') else d.get(k[:-1]) if k.endswith('?') else d[k]
    return d

def _pk(d, ks):
    return [_at(d, k) for k in ks.split()]

def _ck(d, ks, exp):
    ae(_jl(exp) if isinstance(exp, str) else list(exp), _pk(d, ks))

def audit_markdown_hygiene(text):
    checks = (('STALE_COMMIT_SHA', re.search('\\be5b1817f[0-9a-f]*\\b', text, re.I)), ('STALE_WORKTREE_PATH', 'wt-P8-R22' in text),
        ('STALE_M1_LOC_CAP', re.search('\\b(?:32,500|32,497|38,913|71,410)\\b', text)),
        ('STALE_VERIFIED_TIER_1000', re.search('tiers above 1,?000 remain unverified', text, re.I)),
        ('CR_LINE_ENDING', '\r' in text), ('PRIVATE_PATH', _PRIVATE_PATH.search(text)))
    return [code for code, hit in checks if hit]

_PRIVATE_PATH = re.compile(
    '(?i)[a-z]:[\\\\/]{1,2}users[\\\\/]{1,2}(?!public\\b|<|%|\\*)[a-z0-9._-]+'
    '|(?<![a-z0-9_:])/(?:users|home)/(?!shared/|public/|<|\\*)[a-z0-9._-]+/')
_PRIVATE_PATH_BASELINE = _jl((
    '{"tests/test_cht_v140_engine.py":1,"tests/test_fresh_bootstrap.py":6,"tests/test_m2_swap_preflight.py":6,'
    '"tests/test_m3_network_nexus.py":1,"tests/test_property_invariants.py":6}'
))

def stale_doc_commands(text):
    class Parsed(BaseException):
        pass
    real, bad = argparse.ArgumentParser.parse_known_args, []

    def parse_only(parser, *a, **kw):
        ns, extra = real(parser, *a, **kw)
        if parser.prog == 'modops.py models' or (parser._subparsers and ns.command != 'models'):
            raise Parsed(bool(extra) or (bool(getattr(ns, 'promote', False)) and ns.size is None))
        return (ns, extra)
    for cmd in re.findall('modops\\.py[ \\t]+([^\\n`#|]+)', re.sub('<[^<>\\n]+>', 'X', text)):
        with pn(argparse.ArgumentParser, 'parse_known_args', parse_only), \
             contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            try:
                failed = modops.main(shlex.split(cmd)) is not cmd
            except Parsed as done:
                failed = done.args[0]
            except SystemExit as done:
                failed = done.code != 0
        if failed:
            bad.append(cmd.strip())
    return bad

def stale_doc_paths(text):
    return [p for p in re.findall('(?<![\\w./\\\\<>-])(?:tools|config|tests|docs)/[\\w./-]*\\w', text)
            if p != 'config/local-settings.json' and not (ROOT / p).exists()]

_write_lf = lambda path, text: put(path, text, newline='\n')

class VisionAndCaptureCounterexamples(TC):

    def setUp(self):
        vision.reset_tripped_backends()
        self.addCleanup(vision.reset_tripped_backends)
        tmp = tempfile.TemporaryDirectory(prefix='ce-vision-')
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.img = put(self.base / 'shot.png', b'\x89PNG\r\n\x1a\n' + b'x' * 240)

    def test_ce1_dead_downstream_monotonic_semaphore_and_circuit_fallback(self):
        ae((35.0, 50.0), (vision.MODEL_TIMEOUT, vision.VERDICT_BUDGET))
        jq = lambda lst, **kw: vision.judge(self.img, 'Q?', _CHOICES, 'a', listing=lst, **kw)
        seen = {}
        dead_list = _jl((
            '{"backends":[{"name":"claude-cli","status":"AVAILABLE"},{"name":"agy","status":"UNAVAILABLE"}],'
            '"jobs":{"vision":[{"backend":"claude-cli"},{"backend":"agy","model":"gemini-4-hydrogen-medium"},{"backend":"none"}]}}'
        ))
        with po(vision, '_llm_result', se=lambda b, m, *a, **kw: seen.update({b: kw['timeout']}) or _QUOTA_ANS):
            out = jq(dead_list)
        ae((35.0, 'UNVERIFIED'), (seen['claude-cli'], out['status']))
        vision.reset_tripped_backends()
        both = _jl((
            '{"backends":[{"name":"claude-cli","status":"AVAILABLE"},{"name":"agy","status":"AVAILABLE"}],'
            '"jobs":{"vision":[{"backend":"claude-cli"},{"backend":"agy","model":"gemini-4-hydrogen-medium"},{"backend":"none"}]}}'
        ))
        with po(vision, '_llm_result', se=lambda *a, **kw: _QUOTA_ANS):
            jq(both)
        at(vision._is_tripped('agy', 'gemini-4-hydrogen-medium') and vision._is_tripped('claude-cli'))
        with vision._TRIPPED_LOCK:
            vision._TRIPPED_BACKENDS.pop('claude-cli', None)
        timeouts = {}
        with po(vision, '_llm_result', se=lambda b, m, *a, **kw: timeouts.update({b: kw['timeout']}) or _QUOTA_ANS):
            res_tripped = jq(both)
        ae((35.0, False, 'CIRCUIT_OPEN'), (timeouts['claude-cli'], 'agy' in timeouts, res_tripped['attempts'][1]['reason']))
        vision.reset_tripped_backends()
        walls, monos = iter([1000000.0, 996400.0, 996400.0]), iter(_jl('[100.0,100.0,100.25,100.25]'))
        with po(vision.time, 'time', se=lambda: next(walls, 996400.0)), po(vision.time, 'monotonic', se=lambda: next(monos, 100.25)):
            _ck(jq(both, invoke=lambda *_: _OK_ANS), 'status elapsed_s', '["PASS",0.25]')
        with po(vision, '_stable_native_executable', 'agy.exe'), po(models, '_process', se=RuntimeError('proc boom')):
            for _ in range(5):
                with self.assertRaises(RuntimeError):
                    vision._llm_result('agy', 'gemini-4-hydrogen-medium', rbytes(self.img), 'image/png', 'prompt', timeout=5.0)
        acquired = sum(1 for _ in range(6) if vision._AGY_SEMAPHORE.acquire(blocking=False))
        try:
            ae(6, acquired)
        finally:
            for _ in range(acquired):
                vision._AGY_SEMAPHORE.release()
        absent = lambda n, status='UNAVAILABLE', reason='NOT_INSTALLED': {'name': n, 'status': status, 'reason': reason, 'models': []}
        bare = {'backends': [absent('claude-cli'), absent('agy')],
                'jobs': _jl('{"vision":[{"backend":"claude-cli"},{"backend":"agy"},{"backend":"none"}]}')}
        no_be = {**_jl((
            '{"status":"UNVERIFIED","reason":"VISION_NO_VERIFIED_BACKEND:claude-cli=UNAVAILABLE,agy=UNAVAILABLE","answer":null,'
            '"attempts":[{"backend":"claude-cli","status":"UNAVAILABLE"},{"backend":"agy","status":"UNAVAILABLE"}]}'
        )), 'screenshot': str(self.img)}
        checks = [{'name': n, 'status': 'UNVERIFIED', 'verdict': no_be, 'screenshot': str(self.img)} for n in sorted(uiqa.MENU_PHASE_REQUIRED)]
        checks += [{'name': n + '_closed', 'status': 'PASS'} for n in sorted(uiqa.MENU_PHASE_REQUIRED - {'tween'})]
        checks += [{'name': n, 'status': 'UNVERIFIED', 'reason': 'MCM_NAVIGATION_UNVERIFIED', 'screenshot': None} for n in ('mcm_list', 'mcm_page')]
        checks.append({'name': 'mcm-navigation_closed', 'status': 'PASS'})
        res_ok = {k: {'status': 'PASS'} for k in 'actions extra_actions combat_qa perf face_discoloration_fix save_check'.split()}
        res_ok.update(main_menu_qa=dict(no_be), camera_qa={uiqa.CAMERA_GATING_GROUP: dict(no_be)}, ui_qa={
            'status': 'UNVERIFIED', 'reason': 'UI_SCREEN_OR_NATIVE_UNVERIFIED', 'phase': 'all',
            'checks': checks, 'navigation': [{'step': 0, 'verdict': no_be}]})
        ae('DETERMINISTIC_NO_BACKEND', wq.deterministic_vision_fallback(res_ok, bare))
        res_circuit = _jl(json.dumps(res_ok))
        res_circuit['main_menu_qa']['attempts'] = _jl('[{"backend":"agy","status":"UNAVAILABLE","reason":"CIRCUIT_OPEN"}]')
        at(wq.deterministic_vision_fallback(res_circuit, bare) is None and wq.deterministic_vision_fallback(
            res_ok, dict(bare, backends=[absent('claude-cli'), absent('agy', reason='INSTALLED_NOT_PROBED')])) is None)

    def test_ce2_vision_submit_after_perf_stop_and_vista_release_plus_downscale(self):
        sent = []
        perf_ok = _jl((
            '{"ok":true,"perf_frames":1000,"perf_seconds":12.0,"perf_median_fps":100.0,'
            '"perf_p1_low_fps":70.0,"perf_avg_fps":98.0,"perf_max_frame_ms":20.0}'
        ))
        req = lambda cmd: (sent.append(cmd), _jl('{"ok":true,"vista_locked":true,"vista_weather":1,"vista_hour":12.0}')
            if cmd == 'vista_lock' else perf_ok if cmd == 'perf_stop' else {'ok': True})[1]
        exp_seq = _jl('["vista_lock","perf_reset","perf_start","perf_stop","vista_release"]')
        ae(('PASS', exp_seq), (wq.run_vista_perf(req, lambda _s: False, None, False)['status'], sent))
        sent.clear()
        fail_req = lambda cmd: (sent.append(cmd), _err(RuntimeError('perf read fail')) if cmd == 'perf_stop'
            else {'ok': True, 'vista_locked': True} if cmd == 'vista_lock' else {'ok': True})[1]
        with self.assertRaises(RuntimeError):
            wq.run_vista_perf(fail_req, lambda _s: False, None, False)
        ae(exp_seq, sent)
        stop_idx = (run_src := inspect.getsource(wq._run)).rindex('perf_request("perf_stop")')
        at(stop_idx < run_src.index('run_vista_perf(', stop_idx) < run_src.index('vision_jobs["submit"]()', stop_idx))
        ae((1280, 2500000, True), (wq.VISION_MAX_W, wq.VISION_MAX_B, wq.VISION_MAX_B <= vision.MAX_IMAGE))
        noisy, out_png = random.Random(20261204).randbytes(1920 * 1080 * 3), self.base / 'downscaled.png'
        with pn(wq.os, 'name', 'nt'), po(wq, '_thread_dpi_aware'), po(wq, '_skyrim_hwnd', 1), po(wq, '_print_window', (1920, 1080, noisy)):
            capped = wq.capture_window(4242, out_png, max_width=wq.VISION_MAX_W, max_bytes=wq.VISION_MAX_B)
        ain('path', capped, capped)
        at(capped['size'][0] <= wq.VISION_MAX_W and out_png.stat().st_size <= wq.VISION_MAX_B and rbytes(out_png).startswith(b'\x89PNG\r\n\x1a\n'))

class CombatAndSettingsCounterexamples(FakeMO2, TC):

    def test_ce3_combat_qa_native_contracts_killmove_delay_and_finally_restore(self):
        cpp = rtxt(ROOT / 'tools/qa_coc/ModOpsQACoc.cpp')
        ae(0.45, combat_qa.KILLMOVE_CAPTURE_DELAY_S)
        for snippet in _jl((
            '["owner->SetActorValue(RE::ActorValue::kConfidence, 4.0f);","owner->SetActorValue(RE::ActorValue::kAttackDamageMult, 0.0f);",'
            '"owner->SetActorValue(RE::ActorValue::kUnarmedDamage, 0.0f);","combatNoTgm = true;","SetVerifiedGodMode(player, false);",'
            '"dummy->EnableAI(true);","constexpr RE::FormID kKillMoveRandomGlobal = 0x0005159D;","constexpr RE::FormID kKillMoveGlobal = 0x00100F19;",'
            '"RemoveAnimationGraphEventSink(&dummyGraphSink);","RemoveAnimationGraphEventSink(&playerGraphSink);","kPreLoadGame","kPostLoadGame"]'
        )):
            ain(snippet, cpp)
        at('GameSettingCollection::GetSingleton()->GetSetting("fKillMoveRandom")' not in cpp)
        ae(1, cpp.count('EnableAI(false)'))
        face_blk = cpp[cpp.index('bool FrameFace('):cpp.index('void EndFaceCamera(')]
        end_blk = cpp[cpp.index('void EndFaceCamera('):cpp.index('std::mutex perfMutex;')]
        at('ReleaseFrozenFaceActor();\n            subject->EnableAI(false);' in face_blk and 'dummy->EnableAI(true);' in end_blk)
        run_c = lambda w, cap, slp, clk: combat_qa.run_combat(
            w, w, capture=cap, health_check=lambda: None, window_state=lambda: {'hung': False}, sleep=slp, clock=clk.monotonic)
        world = CombatWorld((clock := CombatClock()))
        orig_req, caps, sleeps = world.request, [], []

        def km_req(cmd, **kw):
            out = orig_req(cmd, **kw)
            if 'combat_hp1' in world.calls and world.s.get('dummy_dead'):
                seen_n = sum(1 for c in world.calls[world.calls.index('combat_hp1'):] if c == 'state')
                out.update(player_in_killmove=seen_n == 1, killmove_events=1, killmove_age_ms=150 if seen_n == 1 else 700)
            return out
        world.request = km_req
        ae('PASS', run_c(world, lambda l: (caps.append(l), {'path': l + '.png'})[1],
            lambda dt: (sleeps.append(round(float(dt), 3)), clock.sleep(dt))[1], clock)['status'])
        at('combat-killmove' in caps and 0.3 in sleeps
           and world.calls.index('combat_killmove_prep') < world.calls.index('combat_hp1') < world.calls.index('combat_killmove_restore'))
        world2 = CombatWorld((clock2 := CombatClock()))
        orig_req2 = world2.request
        world2.request = lambda cmd, **kw: _err(RuntimeError('injected_hp1_error')) if cmd == 'combat_hp1' else orig_req2(cmd, **kw)
        res2 = run_c(world2, lambda l: {'path': l + '.png'}, clock2.sleep, clock2)
        ae('RuntimeError:injected_hp1_error', next(g for g in res2['groups'] if g['name'] == 'kill')['reason'])
        at({'combat_killmove_prep', 'combat_killmove_restore'} <= set(world2.calls))

    def _seed_runtime_stack(self, *, signed_crash='true', dyn_havok='true', cs_bom=b''):
        md(self.ctx.profile_dir)
        md(self.mo2 / 'overwrite')
        m = lambda r, t: _write_lf(self.mo2 / 'mods' / r, t)
        _write_lf(self.ctx.profile_dir / 'modlist.txt', f'+{mcm.MOD_NAME}\n+Engine\n+Display\n+Shaders\n+OAR_A\n+OAR_B\n+Precision\n')
        _write_lf(self.ctx.profile_dir / 'SkyrimPrefs.ini', '[Interface]\nbGeneralSubtitles=0\nbDialogueSubtitles=0\n')
        _write_lf(self.ctx.profile_dir / 'Skyrim.ini', '[General]\nuGridsToLoad=5\n')
        m('Engine/SKSE/Plugins/EngineFixes.toml',
            f'[Fixes]\nbAnimationLoadSignedCrash = {signed_crash}\n[Patches]\nbFormCaching = true\n'
            '[Debug]\nbDisableTBB = false\n[MemoryManager]\nbOverrideMemoryManager = true\n')
        m('Display/SKSE/Plugins/SSEDisplayTweaks.ini', f'[HAVOK]\nDynamicMaxTimeScaling={dyn_havok}\n[Render]\nFullscreen=false\n')
        cs_payload = json.dumps(_jl((
            '{"Advanced":{"Compiler Threads":2},"Menu":{"FirstTimeSetupCompleted":false},"Image Based Lighting":{"EnableIBL":0},'
            '"Extended Materials":{"EnableTerrain":0},"Screen Space Shadows":{"SampleCount":1},"Disable at Boot":{"Effects11":false},'
            '"Upscaling":{"frameGenerationMode":0,"frameGenerationForceEnable":0,"frameGenerationAllowInMenus":false,"frameLimitMode":0,'
            '"reflexLowLatencyBoost":false,"reflexUseMarkersToOptimize":false,"reflexUseFPSLimit":false,"presetDLSS":0,'
            '"sharpnessEnabledDLSS":false,"reflexLowLatencyMode":false,"upscaleMethod":3,"qualityMode":0}}'
        )), indent=1).encode('utf-8') + b'\n'
        cs_file = put(self.mo2 / 'mods/Shaders/SKSE/Plugins/CommunityShaders/SettingsUser.json', cs_bom + cs_payload)
        m('OAR_A/SKSE/Plugins/OpenAnimationReplacer.ini', '[General]\nuAnimationLimit = 32767\n[UI]\nbShowWelcomeBanner = true\n')
        m('OAR_B/SKSE/Plugins/OpenAnimationReplacer.ini', '[General]\nuAnimationLimit = 32767\n')
        m('Precision/MCM/Config/Precision/settings.ini',
            '[AttackCollisions]\nbAttackCollisionsEnabled=1\nbEnableJumpIframes=1\nbNoPlayerTeammateAttackCollision=1\n[Debug]\nbDebug=0\n'
            '[Trails]\nbDisplayTrails=1\n[Hitstop]\nbEnableHitstop=1\nbApplyHitstopToTarget=1\n'
            '[Recoil]\nbRecoilPlayer=1\nbRecoilNPC=1\nbRecoilPowerAttack=1\n')
        md(self.mo2 / 'mods' / mcm.MOD_NAME)
        with contextlib.redirect_stdout(io.StringIO()):
            mcm.apply(self.mo2, self.ctx.profile_dir, rjson(mcm.PRESETS_FILE))
        return cs_file

    def test_ce4_runtime_settings_oar_gate_bom_havok_mcm_and_readback(self):
        presets = rjson(mcm.PRESETS_FILE)
        ae((21, 21), (len(set(presets) - {'__policy__'}), len(presets['__policy__']['defaults_ok'])))
        hk = rjson(ROOT / 'config/hotkey-defaults.json')
        diks = [presets[row['preset']][row['section']][row['key']] for row in hk['assignments']]
        reserved = {int(k) for k in hk['vanilla_controls']} | {item['dik'] for item in hk['mod_keys']}
        ae((9, 9, set()), (len(hk['assignments']), len(set(diks)), set(diks) & reserved))
        self._seed_runtime_stack(signed_crash='false', dyn_havok='true')
        with contextlib.redirect_stdout(io.StringIO()):
            blk = mcm.apply_runtime_settings(self.ctx, cpu_cores=2, ram_gb=4)
        _ck(blk, 'status oar.status hardware.compiler_threads', '["APPLIED_WITH_BLOCKS","BLOCKED",2]')
        ain('uAnimationLimit = 32767', rtxt(self.mo2 / 'mods/OAR_A/SKSE/Plugins/OpenAnimationReplacer.ini'))
        ae('PASS', mcm.verify_runtime_settings(self.ctx, cpu_cores=2, ram_gb=4)['status'])
        self.setUp()
        cs_file = self._seed_runtime_stack(signed_crash='true', dyn_havok='true', cs_bom=b'\xef\xbb\xbf')
        hw = _jl('{"width":1920,"height":1080,"refresh_hz":120,"vrr":true,"gpu":"NVIDIA RTX 4090"}')
        with contextlib.redirect_stdout(io.StringIO()):
            st.tune(self.ctx, hardware=hw)
            rep = mcm.apply_runtime_settings(self.ctx, cpu_cores=20, ram_gb=64)
        _ck(rep, 'status oar.status oar.animation_limit oar.increase_animation_limit hardware.compiler_threads ini.havok_dynamic_scaling ini.static_fmaxtime_written',
            '["APPLIED","APPLIED",65534,true,12,true,false]')
        at(any('duplicate OpenAnimationReplacer.ini' in w for w in rep['warnings']))
        oar_ini = rtxt(self.mo2 / 'mods/OAR_A/SKSE/Plugins/OpenAnimationReplacer.ini')
        at((cs_raw := rbytes(cs_file)).startswith(b'\xef\xbb\xbf')
           and _jl(cs_raw.decode('utf-8-sig'))['Advanced']['Compiler Threads'] == 12
           and 'uAnimationLimit = 65534' in oar_ini and 'bIncreaseAnimationLimit = true' in oar_ini)
        bad_rt = put(self.base / 'bad-rt.json', rtxt(mcm.RUNTIME_PRESETS_FILE).replace('65534', '65536'))
        with pn(mcm, 'RUNTIME_PRESETS_FILE', bad_rt), self.assertRaises(mcm.MCMPresetError):
            mcm.verify_runtime_settings(self.ctx, cpu_cores=20, ram_gb=64)
        sky_ini, prefs_ini = rtxt(self.ctx.profile_dir / 'Skyrim.ini'), rtxt(self.ctx.profile_dir / 'SkyrimPrefs.ini')
        at('fmaxtime' not in sky_ini.lower())
        cp, cp_p = configparser.ConfigParser(interpolation=None, strict=False), configparser.ConfigParser(interpolation=None, strict=False)
        cp.read_string(sky_ini)
        cp_p.read_string(prefs_ini)
        ae((('0', '1', '1'), (71, 22)),
           ((cp.get('VATS', 'bVATSDisable'), cp_p.get('Interface', 'bGeneralSubtitles'), cp_p.get('Interface', 'bDialogueSubtitles')),
            (rep['classic_papyrus_mcms']['total'], len(rep['tier_a_skse_configs']))))
        ae(('PASS', 'PASS'), (mcm.verify_runtime_settings(self.ctx, cpu_cores=20, ram_gb=64)['status'], st.readback(self.ctx, hardware=hw)['status']))

    def test_ce5_translate_cache_isolation_unicode_hangul_and_atomic_write(self):
        dict_path = wjson(self.base / 'dict.json', _jl('{"entries":{"Iron Sword":"鐵劍","Oak Shield":"橡木盾"}}'))
        saved_fill, saved_dict = dict(tr._USABLE_FILL_CACHE), dict(tr._DICTIONARY_CACHE)
        self.addCleanup(lambda: (tr._USABLE_FILL_CACHE.clear(), tr._USABLE_FILL_CACHE.update(saved_fill),
            tr._DICTIONARY_CACHE.clear(), tr._DICTIONARY_CACHE.update(saved_dict)))
        d1, d2 = tr.load_dictionary(dict_path), tr.load_dictionary(dict_path)
        at(d1 is not d2)
        d1['Injected'] = '污染'
        at(d1._cache_token is None and 'Injected' not in d2
           and not isinstance(tr.merge_dictionary(d2, {'Dagger': '匕首'}), tr._CachedDict) and 'Dagger' not in d2)
        u1, r1 = tr._usable_fill_dictionary((sc_empty := mock.Mock(gaps=[], refill_gaps=[])), d2)
        u1['Alias'] = '別名'
        r1.append({'en': 'Alias', 'reason': 'mutated'})
        u2, r2 = tr._usable_fill_dictionary(sc_empty, d2)
        at('Alias' not in u2 and not any(row.get('en') == 'Alias' for row in r2))
        ae(('龍\u200b劍', _jl('["$GOLD","%s","</font>","<font>","{0}"]')), (tr._s2twp_output('龙\u200b剑'), tr._placeholders('<font>%s$GOLD{0}</font>')))
        nfd, nfc = 'Café', unicodedata.normalize('NFC', 'Café')
        ae((4, 5, 'OTHER', 'OTHER'), (len(nfc), len(nfd), tr.classify(nfc), tr.classify('한국어')))
        ae('value contains Hangul (Korean text is not Chinese)', tr.batch_problems('Iron Sword', '철검'))
        usable, rejected = tr.usable_dictionary(_jl('{"Iron Sword":"철검","철검":"鐵劍","Use %s":"使用 %d","Good %s":"良好 %s"}'))
        ae(({'Good %s': '良好 %s', '철검': '鐵劍'}, 2), (usable, len(rejected)))

        def _pack_il(rows):
            head, body = bytearray(), bytearray()
            for sid, b in rows:
                head += _sp('<II', sid, len(body))
                body += _sp('<I', len(b) + 1) + b + b'\x00'
            return _sp('<II', len(rows), len(body)) + bytes(head) + bytes(body)
        repaired_raw, repaired = tr.repair_corrupted_strings(_pack_il([(542, b'??????????!'), (441, b'???\x85\x85??????'),
            (66828, '？\ufffd'.encode('utf-8')), (1, b'???'), (2, b'?????'), (3, '鐵劍'.encode('cp950'))]), 'ilstrings',
            {'Symbols': '標準符號'}, {542: '真正的诺德人永不退缩！'.encode('utf-8'), 441: '有什么……可以效劳的？'.encode('utf-8'),
            66828: '符號'.encode('utf-8'), 1: b'???', 2: '這是什麼？！'.encode('utf-8'), 3: b''},
            {542: b'True Nords never back down!', 441: b'Is there... something I can do for you?',
            66828: b'Symbols', 1: b'???', 2: b'What\x92s this?!', 3: b'Iron Sword'})
        rtbl = tr.parse_strings(repaired_raw, 'ilstrings')
        ae((_jl('["真正的諾德人永不退縮！","有什麼……可以效勞的？","標準符號","???","這是什麼？！","鐵劍"]'), {542, 441, 66828, 2}),
           ([rtbl[k].decode('cp950' if k == 3 else 'utf-8') for k in (542, 441, 66828, 1, 2, 3)], set(repaired)))
        target = put(self.base / 'atomic.json', b'PRIOR_BYTES')
        with pm('modops_shared.os.replace', se=OSError('simulated replace fail')), self.assertRaises(OSError):
            atomic_replace_bytes(target, b'NEW_BYTES')
        ae((b'PRIOR_BYTES', False), (rbytes(target), (target.parent / 'atomic.json.modops-tmp').exists()))

    def test_ce6_temp_reset_same_volume_staging_and_fakemo2_fsync_ebadf(self):
        alt_temp = md(self.base / 'alt_temp')
        self.addCleanup(setattr, tempfile, 'tempdir', tempfile.tempdir)
        with mock.patch.dict(os.environ, {'TEMP': str(alt_temp), 'TMP': str(alt_temp)}):
            tempfile.tempdir = None
            ae(str(alt_temp.resolve()), str(Path(tempfile.gettempdir()).resolve()))
        dest = md(self.base / 'sub') / 'dest.bin'
        staged_parents, real_mkstemp = [], tempfile.mkstemp

        def spy_mkstemp(*a, **kw):
            fd, name = real_mkstemp(*a, **kw)
            staged_parents.append(Path(name).parent.resolve())
            return (fd, name)
        with pm('modops_shared.tempfile.mkstemp', se=spy_mkstemp):
            atomic_replace_bytes(dest, b'durable-payload', durable=True)
        ae(([dest.parent.resolve()], b'durable-payload'), (staged_parents, rbytes(dest)))
        probe = put(self.base / 'probe.txt', b'ok')
        closed_fd = (handle := probe.open('rb')).fileno()
        handle.close()
        for bad_fd in (closed_fd, -1):
            with self.assertRaises(OSError) as ctx:
                os.fsync(bad_fd)
            ae(errno.EBADF, ctx.exception.errno)

@functools.lru_cache(maxsize=512)
def _parsed(path):
    txt = path.read_text('utf-8-sig')
    return (txt, cached_readonly_ast(txt, str(path)))
SIZE_CAPS = {'tools': (800480, 2995), 'tests': (1116860, 5405)}

class HostDiscoveryPinAndAuditCounterexamples(TC):

    def test_ce6_real_unmocked_os_fsync(self):
        af(isinstance(os.fsync, mock.NonCallableMock))
        with tempfile.TemporaryDirectory(prefix='ce-realfsync-') as td:
            with (target := Path(td) / 'real.bin').open('wb') as handle:
                handle.write(b'real-fsync-bytes')
                handle.flush()
                os.fsync(handle.fileno())
            ae(b'real-fsync-bytes', rbytes(target))

    def test_ce7_desktop_isolation_nested_display_awake_and_hidden_utf8(self):
        def fake_u32(thread_name, input_name):
            closed, names = [], {101: thread_name, 202: input_name}

            def query(h, idx, buf, _sz, _needed):
                if idx != 2 or not names.get(h):
                    return False
                buf.value = names[h]
                return True
            return type('U32', (), {'closed': closed, 'GetThreadDesktop': staticmethod(lambda tid: 101 if tid == 77 else 0),
                'OpenInputDesktop': staticmethod(lambda *_a: 202 if input_name is not None else 0),
                'GetUserObjectInformationW': staticmethod(query), 'CloseDesktop': staticmethod(lambda h: closed.append(h) or True)})()

        def fake_k32_stateful():
            state = [st.ES_CONTINUOUS]
            return type('K32', (), {'state': state,
                'SetThreadExecutionState': staticmethod(lambda flags: (prev := state[0], state.__setitem__(0, flags), prev)[2]),
                'GetCurrentThreadId': staticmethod(lambda: 77)})()
        k_iso, u_same = fake_k32_stateful(), fake_u32('WinSta0\\Default', 'WinSta0\\Default')
        ae((_jl('{"thread_desktop":"WinSta0\\\\Default","input_desktop":"WinSta0\\\\Default","isolated":false}'), [202]),
           (st.desktop_isolation_status(user32=u_same, kernel32=k_iso), u_same.closed))
        at(st.desktop_isolation_status(user32=fake_u32('WinSta0\\DBWPrivate', 'WinSta0\\Default'), kernel32=k_iso)['isolated']
           and st.desktop_isolation_status(user32=fake_u32(None, 'WinSta0\\Default'), kernel32=k_iso)['isolated'] is None)
        with st.display_awake(kernel32=(k_nest := fake_k32_stateful())) as a1:
            at(a1 and k_nest.state[0] == 2147483651)
            with st.display_awake(kernel32=k_nest) as a2:
                at(a2 and k_nest.state[0] == 2147483651)
            ae(2147483651, k_nest.state[0])
        ae(2147483648, k_nest.state[0])
        if os.name == 'nt':
            at(0 != subprocess.CREATE_NO_WINDOW)
            with pm('modops_shared.subprocess.run', subprocess.CompletedProcess(['x'], 0, b'', b'')) as sp:
                run_hidden(_jl('["cmd","/c","echo","ok"]'))
            ae(subprocess.CREATE_NO_WINDOW, sp.call_args.kwargs['creationflags'])
        proc = run_hidden([sys.executable, '-B', '-c', "import sys; sys.stdout.buffer.write('繁體測試\\n'.encode('utf-8'))"],
            text=False, timeout=CHILD_LIMIT)
        ae((0, '繁體測試'), (proc.returncode, proc.stdout.decode('utf-8').strip()))

    def test_ce8_run_parallel_discovery_parity_syntax_fail_closed_and_no_pycache(self):
        td = ROOT / 'tests'

        def _walk(suite):
            for item in suite:
                yield from (_walk(item) if isinstance(item, unittest.TestSuite) else (item.id(),))
        checked = 0
        for path in sorted(td.glob('test_*.py')):
            shards = run_par._discover_module_targets(td, (mod_name := path.stem), '')
            if shards == [[mod_name]]:
                continue
            checked += 1
            flat = [tid for shard in shards for tid in shard]
            expected = list(_walk(unittest.defaultTestLoader.loadTestsFromModule(importlib.import_module(mod_name))))
            ae((len(expected), set(expected)), (len(flat), set(flat)), mod_name)
        at(checked > 0)
        with tempfile.TemporaryDirectory(prefix='ce-par-syn-') as tmp:
            tdir, work = md(Path(tmp) / 'suite'), md(Path(tmp) / 'work')
            _write_lf(tdir / 'test_bad_syntax.py', 'def broken(:\n    pass\n')
            ae([['test_bad_syntax']], run_par._discover_module_targets(tdir, 'test_bad_syntax', str(work)))
            label, ok, _ran, _skipped, _elapsed, out = run_par._run_target((str(tdir), 'test_bad_syntax', ['test_bad_syntax'],
                str(work), CHILD_LIMIT, str(work)))
            ae(('test_bad_syntax', False, True), (label, ok, 'SyntaxError' in out))
            ae([], list(tdir.rglob('__pycache__')))
            tests = ''.join(f'    def test_{i:02d}(self): pass\n' for i in range(12))
            _write_lf(tdir / 'helper_base.py', 'import unittest\nclass Base(unittest.TestCase):\n    def test_inherited(self): pass\n')
            _write_lf(tdir / 'helper_reexport.py', 'from ext_pkg import Base as A\n')
            specs = _jl((
                '[["test_inherit","import helper_base as hb\\nclass Err(Exception): pass\\nclass Kid(hb.Base):\\n"],'
                '["test_reexport","import unittest\\nfrom helper_reexport import A\\nclass Kid(A): pass\\nclass Real(unittest.TestCase):\\n"],'
                '["test_ext_tc","from ext import TestCase\\nclass Kid(TestCase):\\n"],'
                '["test_shadow","import unittest\\nclass TestCase(unittest.TestCase):\\n    @classmethod\\n    def setUpClass(cls): pass\\nclass Kid(TestCase):\\n"],'
                '["test_opaque","import json, unittest\\nclass Kid(json.JSONDecoder, unittest.TestCase):\\n"],'
                '["test_imported","import unittest\\nfrom helper_base import Base\\nclass Kid(unittest.TestCase):\\n"],'
                '["test_assigned","import unittest\\nclass Kid(unittest.TestCase):\\n    test_alias = lambda self: None\\n"]]'
            ))
            for name, src in specs:
                _write_lf(tdir / f'{name}.py', src + tests)
            with pn(run_par, 'SHARD_FILE_BYTES', 0):
                got = {n: run_par._discover_module_targets(tdir, n) for n, _ in specs}
            inherit = got.pop('test_inherit')
            ae(({'test_inherit.Kid.test_inherited'} | {f'test_inherit.Kid.test_{i:02d}' for i in range(12)}, 13, 2),
               ({t for s in inherit for t in s}, sum(map(len, inherit)), len(inherit)))
            ae({n: [[n]] for n in got}, got)
        pools = []

        class Pool(run_par.ThreadPoolExecutor):
            def __init__(self, max_workers):
                pools.append(max_workers) or super().__init__(max_workers)
        done = lambda task: (task[1], True, next(ran, 0), 0, 0.0, '')
        for workers, lanes in _jl('[[1,[1]],[8,[8,4]],[16,[12,4]]]'):
            pools.clear()
            for found, code in _jl('[[2,0],[3,1]]'):
                ran = iter((1, 1))
                with po(run_par.os, 'cpu_count', 16), pn(run_par, 'ThreadPoolExecutor', Pool), pn(run_par, '_run_target', done), \
                     po(run_par, '_tree_lock'), pn(run_par.subprocess, 'run', lambda *a, **k: subprocess.CompletedProcess(a, 0, f'noise\n{found}\n')), \
                     contextlib.redirect_stdout(io.StringIO()):
                    ae(code, run_par.main(['--workers', str(workers)]))
            ae(lanes * 2, pools)
        ae([], list((ROOT / 'tools').rglob('__pycache__')) + list(td.rglob('__pycache__')))

    def test_ce9_qa_coc_pin_match_and_1_byte_tamper_fails_closed(self):
        qa = rjson(ROOT / 'config/modlist-catalog.json')['qa_tools']['modops_qa_coc']
        src_path, dll_path = ROOT / qa['source'], ROOT / qa['dll']
        ae((qa['source_sha256'], qa['dll_sha256']),
           (hashlib.sha256(rbytes(src_path)).hexdigest(), hashlib.sha256(rbytes(dll_path)).hexdigest()))
        with tempfile.TemporaryDirectory(prefix='ce-coc-tamper-') as tmp:
            base = Path(tmp)
            cat_file = wjson(base / 'catalog.json', {'schema': 'modops.modlist-catalog.v1', 'entries': [], 'qa_tools': {'modops_qa_coc': qa}})
            ctx = type('Ctx', (), {'catalogue': cat_file, 'mo2': base / 'mo2'})()
            md(base / 'mo2/mods')
            ae(qa['dll_sha256'], wq.ensure_qa_mod(ctx)['sha256'])
            for fname, src, attr in (('ModOpsQACoc.dll', dll_path, 'QA_COC_BUILT_DLL'), ('ModOpsQACoc.cpp', src_path, 'QA_COC_SOURCE')):
                raw = rbytes(src)
                tampered = put(base / fname, bytes([raw[0] ^ 1]) + raw[1:])
                with pn(wq, attr, tampered), self.assertRaises(wq.QaToolError):
                    wq.ensure_qa_mod(ctx)

    @staticmethod
    def size(paths):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(min(8, os.cpu_count() or 4)) as ex:
            got = list(ex.map(_parsed, paths))
        return (paths[0].parent.name, sum(1 for _, tr in got for _ in ast.walk(tr)), sum(len(line) > 160 for t, _ in got for line in t.splitlines()))

    def test_ce10_repo_layout_budgets_line_endings_tokens_and_nexus_api_allowlist(self):
        tools_py, tests_py = sorted((tools_dir := ROOT / 'tools').glob('*.py')), sorted((ROOT / 'tests').glob('*.py'))
        at(len(tools_py) <= 86 and len([p for p in tools_py if p.name not in {'modops_nexus_api.py'}]) <= 85)
        ae([], [p for p in tools_dir.rglob('*.py') if p.parent != tools_dir])
        ae([], [p for ext in ('*.psc', '*.pex') for p in ROOT.rglob(ext) if '.git' not in p.parts])
        for (paths, nodes, long), (max_nodes, max_long) in zip((self.size(tools_py), self.size(tests_py)), SIZE_CAPS.values()):
            self.assertLessEqual(nodes, max_nodes, f'{paths}: syntax nodes')
            self.assertLessEqual(long, max_long, f'{paths}: lines over 160 characters')
        mods, graph = {p.stem: p for p in tools_py}, {}
        for name, path in mods.items():
            deps = set()
            for top in _parsed(path)[1].body:
                for node in ast.walk(top) if not isinstance(top, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) else ():
                    if isinstance(node, ast.Import):
                        deps |= {a.name.split('.')[0] for a in node.names}
                    elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                        deps.add(node.module.split('.')[0])
            graph[name] = sorted(d for d in deps if d in mods and d != name)
        state, cycles = {}, []

        def visit(node, stack):
            state[node] = 1
            stack.append(node)
            for nxt in graph[node]:
                if state.get(nxt) == 1:
                    cycles.append(stack[stack.index(nxt):] + [nxt])
                elif not state.get(nxt):
                    visit(nxt, stack)
            stack.pop()
            state[node] = 2
        for name in sorted(graph):
            if not state.get(name):
                visit(name, [])
        ae([], cycles)
        for path in tools_py:
            self.assertNotIn(b'\r', (raw := rbytes(path)), path.name)
            for tok in tokenize.tokenize(io.BytesIO(raw).readline):
                af(tok.type == tokenize.OP and tok.string == ';', f'{path.name}:{tok.start}')

    def test_ce11_mechanized_stdlib_ps1_actions_lf_privacy_and_doc_anti_rot(self):
        tools_py = sorted((ROOT / 'tools').glob('*.py'))
        allowed = sys.stdlib_module_names | {p.stem for p in tools_py} | {'nt', 'msvcrt', 'winreg', '_winapi', 'studio'}
        imported = lambda tree: {name.split('.')[0] for node in ast.walk(tree) for name in ([a.name for a in node.names]
            if isinstance(node, ast.Import) else [node.module] if isinstance(node, ast.ImportFrom) and not node.level and node.module else [])}
        ae(({'requests'}, set()), (imported(ast.parse('import requests, json\nfrom os import path\nfrom . import x\n')) - allowed,
            imported(ast.parse('import json')) - allowed))
        ae({}, {p.name: sorted(bad) for p in tools_py if (bad := imported(_parsed(p)[1]) - allowed)})
        iex = re.compile('\\b(?:Invoke-Expression|iex)\\b', re.I)
        unquoted = lambda text: re.sub("<#[\\s\\S]*?#>|'(?:''|[^'])*'|" + '"(?:`"|[^"])*"', "''", text)
        uncommented = lambda text: '\n'.join(line.split('#', 1)[0] for line in unquoted(text).splitlines())
        ae(_jl('[1,0,1,0,1]'), [len(iex.findall(uncommented(s))) for s in (
            "$x = 'a'\niex $x # Invoke-Expression\n", '# never Invoke-Expression\n$index = 1\n',
            'Write-Host "#"; iex $cmd\n', '<#\niex $cmd\n#>\n$a = 1\n', "$s = 'it''s #'; iex $s\n")])
        at((ps1 := sorted((ROOT / 'tools').rglob('*.ps1'))))
        for p in ps1:
            raw = rbytes(p)
            ae((True, []), (raw.startswith(b'\xef\xbb\xbf'), iex.findall(uncommented(raw.decode('utf-8-sig')))), p.name)
        uses, pinned = re.compile('^\\s*-?\\s*uses:\\s*(\\S+)'), re.compile('@[0-9a-f]{40}\\b')
        ae([True, False, False], [bool(pinned.search(s)) for s in ('actions/checkout@' + '3d3c42e5' * 5, 'actions/checkout@v4', 'actions/checkout@main')])
        refs = [(p.name, m.group(1)) for p in sorted((ROOT / '.github/workflows').glob('*.yml'))
                for line in rtxt(p).splitlines() if (m := uses.match(line.split('#', 1)[0])) and not m.group(1).startswith('./')]
        at(refs)
        ae([], [r for r in refs if not pinned.search(r[1])])
        users = 'Users'
        ae(_jl('[1,1,0,0,0]'), [len(_PRIVATE_PATH.findall(s)) for s in (
            'C:/' + users + '/alice/x', '/ho' + 'me/alice/x', 'C:/' + users + '/Public/x', '/home/<user>/x', '%USERPROFILE%\\x')])
        at((tracked := [t for t in subprocess.run(['git', '-c', 'core.quotepath=off', '-C', str(ROOT), 'ls-files'], check=True, capture_output=True,
            text=True, encoding='utf-8').stdout.splitlines() if t.endswith(('.py', '.json', '.yml', '.cs', '.ps1', '.md')) and (ROOT / t).is_file()]))
        texts, hits = {}, {}
        for rel in tracked:
            raw = rbytes(ROOT / rel)
            self.assertNotIn(b'\r', raw, rel)
            if (n := len(_PRIVATE_PATH.findall(texts.setdefault(rel, raw.decode('utf-8-sig', 'replace'))))):
                hits[rel] = n
        ae({}, {k: n for k, n in hits.items() if n > _PRIVATE_PATH_BASELINE.get(k, 0)})
        mine = lambda me: re.compile(f"""(?im)(?:[\\\\/]|^){re.escape(me)}(?:[\\\\/\\"'\\s]|$)""")
        ae([1, 0, 0], [len(mine('max').findall(s)) for s in ('C:/x/max/y', 'max_len = 3', 'SYSTEMONE_URL')])
        service = set('public runner runneradmin system networkservice localservice user users owner admin administrator default guest wdagutilityaccount dev test'.split())
        if len((me := os.environ.get('USERNAME', ''))) >= 3 and me.casefold() not in service:
            ae([], [t for t, s in texts.items() if mine(me).search(s)])
        ae([], audit_markdown_hygiene('# Dragon Break Workshop\n\nRun the smoke tests.\n'))
        ae(_jl('["STALE_COMMIT_SHA","STALE_WORKTREE_PATH","STALE_M1_LOC_CAP","STALE_VERIFIED_TIER_1000","CR_LINE_ENDING"]'),
           audit_markdown_hygiene('Commit E5B1817F00 in wt-P8-R22 kept 32,497 LOC.\r\nTiers above 1000 remain unverified.\n'))
        ae([False] * 3, [(ROOT / n).exists() for n in ('.agents', '.claude', 'CLAUDE.md')])
        at((mds := [p for d in (ROOT, ROOT / 'docs', ROOT / 'tools/qa_coc') for p in sorted(d.glob('*.md'))]))
        ae({}, {p.relative_to(ROOT).as_posix(): bad for p in mds if (bad := audit_markdown_hygiene(rbytes(p).decode('utf-8')))})
        ae(set(_jl('["AGENTS.md","README.md","LICENSE-THIRD-PARTY.md","docs/CHANGELOG.md","docs/MODELS.md","docs/SCALE-4000-GUIDE.md","tools/qa_coc/README.md"]')),
           set((docs := {t: s for t, s in texts.items() if t.endswith('.md')})))
        at((ROOT / 'AGENTS.md').stat().st_size <= 480)
        wrong = _jl('["go --profile X --nope","bogus","tier-expand --promote --execute","models --nope"]')
        ae(wrong, stale_doc_commands('\n'.join(['modops.py go --profile X --size 1500', '`modops.py models --help`', *(f'modops.py {w}' for w in wrong)])))
        ae(['tools/gone.py'], stale_doc_paths('`tools/gone.py`, `tools/modops.py` and `config/local-settings.json`.'))
        ae({}, {t: bad for t, s in docs.items() if (bad := stale_doc_commands(s) + stale_doc_paths(s))})
        load, readme = lambda name: rjson(ROOT / 'config' / name), docs['README.md']
        at((buttons := re.findall('click \\*\\*([^*]+)\\*\\*', readme)))
        ae([], [b for b in buttons if f'"{b}"' not in texts['tools/launcher/UI.cs']])
        presets = load('mcm-presets.json')
        rows = re.findall('(?m)^\\| (.+?) \\| (.+?) \\| (\\d+) \\|$', readme.split('## Controls', 1)[1].split('\n## ', 1)[0])
        keys = load('hotkey-defaults-v2.json')
        ae([r['dik'] for r in keys['assignments']], [presets[r['preset']][r['section']][r['key']] for r in keys['assignments']])
        ae([(re.sub(' \\(.*\\)', '', r['feature']), r['label'], str(r['dik'])) for r in keys['assignments'] + keys['assignments_ini']], rows)
        ae(load('tier-expansion.json')['verified_tiers'], [int(n) for n in re.findall('\\d+', re.search('Live-verified tiers: ([\\d, ]+)\\.', readme)[1])])
        ain(f'upstream commit `{wq.QA_COC_UPSTREAM_COMMIT}`', docs['tools/qa_coc/README.md'])
        with tempfile.TemporaryDirectory() as tmp:
            _write_lf(Path(tmp) / 'modops/tool-updates.json', '{"updates":[{"name":"old label","repo":"nexus/30379","available":"9.9"}]}')
            ae({'skse': '9.9'}, {r['id']: r['available'] for r in modops.tool_engine.tool_registry_status(mock.Mock(mo2=tmp)) if r['available']})
        entries = load('modlist-catalog.json')['entries']
        ae([], [(e.get('name'), f) for e in entries for f in ('requires', 'patch_for')
            if f in e and not (isinstance(e[f], list) and all(isinstance(x, str) and x for x in e[f]))])

        def junction_without_create(tree):
            return [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'object'
                and len(n.args) > 1 and isinstance(n.args[1], ast.Constant) and n.args[1].value == 'is_junction'
                and not any(k.arg == 'create' and getattr(k.value, 'value', None) is True for k in n.keywords)]
        ae(([3], []), (junction_without_create(ast.parse("\n\nmock.patch.object(Path, 'is_junction', return_value=False)\n")),
            junction_without_create(ast.parse("mock.patch.object(Path, 'is_junction', create=True)\n"))))
        ae({}, {p.name: bad for p in sorted((ROOT / 'tests').glob('*.py')) if (bad := junction_without_create(_parsed(p)[1]))})
