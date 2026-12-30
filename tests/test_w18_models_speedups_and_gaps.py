import contextlib, functools, json, os, types, unittest
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, ModelSettings, modops, put, zip_file, pm, pn, po, rjson, wjson, ae, af, ain, at
import modops_audit as audit, modops_bashtags as bashtags, modops_loggates as lg, modops_models as models, modops_ready
import modops_stability as st, modops_uiqa as ui, modops_vision as vision, modops_worldqa as wq
import test_save_load_check as _slc, test_smoke_tune as _tune, test_smoke_worldqa as _wqs
jl = json.loads
TC = unittest.TestCase
NANO, BASALT, GUARD, CHOICES, ANSWER = jl((
    '["local-basalt/mistral-5-nano-uncensored","provider:basalt","GPU_RESERVED_CPU_ONLY_UNVERIFIED",'
    '{"yes":"Yes","no":"No"},{"choice":"yes","confidence":0.95,"reason":"seen"}]'
))
PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 200
CHAT = {'choices': [{'message': {'content': json.dumps(ANSWER)}}]}
PI_OUT = json.dumps({'type': 'message_end', 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': json.dumps(ANSWER)}]}}).encode()

def _g(d, ks):
    return [functools.reduce(lambda o, k: o[int(k) if k.isdigit() else k], p.split('.'), d) for p in ks.split()]

def provider(url='http://127.0.0.1:8001/v1', mid='mistral-5-nano-uncensored', images=('text', 'image'), **kw):
    return {**jl('{"api":"openai-completions","apiKey":"!steal-key","headers":{"X-Secret":"$TOKEN"}}'), 'baseUrl': url,
            'models': [{'id': mid, 'input': list(images), 'headers': {'X': '!cmd'}, 'contextWindow': 8192}], **kw}

PROVIDERS = {
    'local-basalt': provider(), 'local-text': provider(mid='plain', images=('text',)),
    'cloud': provider('https://api.example.com/v1', 'paid', apiKey='$OPENAI_API_KEY'),
    'local-anthropic': provider(api='anthropic-messages'), 'broken': {'models': 3},
}

class ModelCase(ModelSettings, TC):

    def setUp(self):
        super().setUp()
        self.live = False
        self.calls = []
        self.prof = self.root / 'profile'
        self.agent = self.root / 'home/.pi/agent'
        self.enterContext(mock.patch.dict(os.environ, {'USERPROFILE': str(self.root / 'home'), 'HOME': str(self.root / 'home'), 'MODOPS_NO_MODEL_CONFIG': '1'}))
        wjson(self.agent / 'models.json', {'providers': PROVIDERS})
        put(self.agent / 'auth.json', '{"cloud": "sk-secret"}')
        put(self.root / 'frame.png', PNG)
        self.pi = tuple(str(put(self.root / 'bin' / n)) for n in ('node.exe', 'pi-launcher.js'))
        self.found = {'pi': self.pi}
        for name, fn in (
            ('skyrim_live', lambda: self.live), ('_resolve_cli_executable', lambda b, exe, c=None: self.found.get(exe)),
            ('_find', lambda n: None), ('_agy_version', lambda c=None: '2.0'), ('_agy_models', lambda c=None: []),
            ('_process', self.runner), ('_http_json', self.http),
        ):
            self.enterContext(pn(models, name, fn))
        vision.reset_tripped_backends()
        self.addCleanup(vision.reset_tripped_backends)

    def runner(self, args, **kw):
        agent = Path(args[args.index('--agent-dir') + 1])
        self.calls.append((list(args), rjson(agent / 'models.json'), sorted(p.name for p in agent.iterdir())))
        return {'status': 'OK', 'stdout': PI_OUT, 'stderr': b''}

    def http(self, url, *, payload=None, **kw):
        return jl('{"data":[{"id":"mistral-5-nano-uncensored"}]}') if payload is None else (self.calls.append(url) or CHAT)

    def row(self, name, **kw):
        return next(r for r in models.detect(settings=self.cfg, model_catalog=[], port_probe=lambda p: p == 8001, profile_dir=self.prof, **kw)['backends']
                    if r['name'] == name)

    def listing(self, name, model):
        return {'jobs': {'vision': [{'backend': name, 'model': model}]}, 'backends': [{
            'name': name, 'status': 'AVAILABLE', 'reason': 'STALE', 'models': [model],
            'provider_config': {'base_url': 'http://127.0.0.1:8001/v1', 'models': [model],
                                'cpu_only': name in models._settings(self.cfg).get('cpu_only_models', ())}}]}

    def run_job(self, name, model=NANO):
        return models.run('translate', 'hi', backend=name, settings=self.cfg, listing=self.listing(name, model), runner=self.runner, http_post=self.http)

    def judge(self, name, model=NANO):
        return vision.judge(self.root / 'frame.png', 'Q?', CHOICES, 'yes', settings=self.cfg, listing=self.listing(name, model))

class PiIsolation(ModelCase):

    def test_only_sanitised_loopback_providers_reach_pi(self):
        ae([True, 'harness:pi', NANO, ANSWER], _g(self.run_job('pi'), 'ok backend model answer'))
        (args, doc, files), = self.calls
        basalt = doc['providers']['local-basalt']
        at_ = args.index('-p')
        ae(({'local-basalt', 'local-text'}, jl('{"baseUrl":"http://127.0.0.1:8001/v1","api":"openai-completions","apiKey":"local"}'),
            set('id name reasoning input contextWindow'.split()), ['text', 'image']),
           (set(doc['providers']), {k: v for k, v in basalt.items() if k != 'models'}, set(basalt['models'][0]), basalt['models'][0]['input']))
        at(not [b for b in ('!', '$', 'sk-secret', 'headers', 'example.com') if b in json.dumps(doc)]
           and (['models.json'], [*self.pi, '-p'], '--agent-dir', '--offline') == (files, args[:3], args[at_ + 1], args[at_ + 3])
           and not (Path(args[at_ + 2]).is_relative_to(self.root / 'home') or Path(args[at_ + 2]).exists()))

    def test_no_usable_pi_config_gives_no_provider(self):
        for text in ('{', '{"providers": []}', json.dumps({'providers': {'cloud': PROVIDERS['cloud']}})):
            put(self.agent / 'models.json', text)
            ae({}, models._pi_providers())

    def test_bare_pi_is_detected_and_blocked_while_the_game_runs(self):
        ae(['AVAILABLE', 'DOCUMENTED_NO_TOOLS', NANO], _g(self.row('pi'), 'status reason models.0'))
        self.live = True
        for name in ('pi', 'harness:pi'):
            with pn(models, '_find', lambda n: 'pi.exe' if n == 'pi' else None):
                ae((['UNAVAILABLE', GUARD], [False, GUARD], [(name, GUARD)]),
                   (_g(self.row('pi'), 'status reason'), _g(self.run_job(name), 'ok error'),
                    [(a['backend'], a['reason']) for a in self.judge(name)['attempts']]))
        ae([], self.calls)

    def test_vision_unwraps_the_launcher_attaches_the_image_and_refuses_text_models(self):
        for name in ('pi', 'harness:pi'):
            res = self.judge(name)
            args = self.calls.pop()[0]
            ae((['PASS', name, 'yes'], [*self.pi, '-p', '--agent-dir'], True),
               (_g(res, 'status backend answer.choice'), args[:4], args[-1].startswith('@') and args[-1].endswith('frame.png')))
        for bad in jl('["local-text/plain","plain","local-text/plain:high","LOCAL-TEXT/PLAIN",""]'):
            ae((['UNVERIFIED', 'VISION_ATTACHMENT_UNSUPPORTED'], []), (_g(self.judge('pi', bad), 'status attempts.0.reason'), self.calls))

class HarnessExtensions(ModelCase):
    STRICT = {'claude-cli': models._CLAUDE_LOCK[:3], **{k: tuple(v) for k, v in jl((
        '{"omp":["--no-extensions","--no-skills","--no-rules","--no-lsp"],"agy":["--disable-slash-commands"],'
        '"harness:pi":["--no-tools","--no-extensions","--no-mcp","--no-skills","--no-prompt-templates","--no-themes","--offline"],'
        '"harness:mine":["--no-extensions","--no-mcp","--no-skills"]}'
    )).items()}}
    KEPT = {'agy': ('--sandbox', models._AGY_READONLY_SETTINGS), **{k: tuple(v) for k, v in jl((
        '{"claude-cli":["--permission-mode","plan","--no-session-persistence","--tools"],'
        '"omp":["--no-tools","--no-context-files","--no-pty"],'
        '"harness:pi":["--no-session","--no-context-files","--no-approve"],"harness:mine":["--no-tools"]}'
    )).items()}}

    def runner(self, args, **kw):
        if '--agent-dir' in args:
            return super().runner(args, **kw)
        ov = Path(args[args.index('--config') + 1]).read_text('utf-8') if '--config' in args else ''
        self.calls.append((list(args), ov))
        omp_out = (b'{"type":"tool_execution_start"}\n' * ('mcpServers' not in ov)
                   + PI_OUT.replace(b'"role"', b'"provider": "openai-codex", "model": "m", "role"'))
        return {'status': 'OK', 'stderr': b'',
                'stdout': json.dumps({'type': 'result', 'result': json.dumps(ANSWER)}).encode() if 'claude.exe' in args[0]
                else omp_out if ov else json.dumps(ANSWER).encode()}

    def test_only_the_owner_setting_unlocks_every_harness(self):
        self.found.update({n: str(put(self.root / f'bin/{n}.exe')) for n in 'claude omp agy mine'.split()})
        put(self.agent / 'mcp.json', '{"mcpServers": {"x": {"command": "x"}}}')
        put(self.agent / 'settings.json', '{"packages": ["npm:x"]}')
        dirs = 'npm git extensions skills pi-web'.split()
        keep = [put(self.agent / f'{d}/keep.txt') for d in dirs]
        for name in ('_agy_verified', '_omp_has_oauth_login'):
            self.enterContext(po(models, name, True))
        mine = {**jl('{"name":"mine","executable":"mine","tool_isolation":"documented_no_tools","context_disabled":true,"supports_vision":true}'),
                'argv': ['mine', '--no-tools', *self.STRICT['harness:mine']]}
        pi_extra = ['mcp.json', 'settings.json', *dirs]
        for value in (None, False, 'true', 1, True):
            wjson(self.cfg, {'models': {'harnesses': [mine], 'allow_harness_extensions': value}})
            at((value is True) is models.detect(settings=self.cfg, include_models=False, port_probe=lambda p: False)['allow_harness_extensions'])
            for name, flags in self.STRICT.items():
                listing = self.listing(name, (model := {'harness:pi': NANO, 'omp': 'openai-codex/m'}.get(name, 'm')))
                if name == 'omp':
                    put(models._omp_profile_agent() / 'mcp.json', '{"mcpServers": {"x": {}}}' if value is True else '{"mcpServers": {}}')
                    listing['backends'][0]['models'] = [{'id': model, 'provider': 'openai-codex', 'status': 'AVAILABLE', 'reason': ''}]
                if name == 'harness:mine':
                    listing['backends'][0]['harness_config'] = mine
                for call in (lambda: models.run('translate', 'hi', backend=name, model=model, settings=self.cfg, listing=listing, runner=self.runner),
                             lambda: vision.judge(self.root / 'frame.png', 'Q?', CHOICES, 'yes', settings=self.cfg, listing=listing)):
                    with po(models, 'detect', listing):
                        ain(call()['status'], ('OK', 'PASS'))
                        args, *seen = self.calls.pop()
                        at(([] if value is True else list(flags), []) == ([f for f in flags if f in args], [f for f in self.KEPT[name] if f not in args])
                           and not (set(models.DANGEROUS_FLAGS) & set(args)))
                        if name == 'omp':
                            ae(value is not True, 'mcpServers: {}' in seen[0])
                        if name == 'harness:pi':
                            ae(((value is True, {'local-basalt', 'local-text'}), sorted(['models.json'] + pi_extra * (value is True)), []),
                               (('--no-builtin-tools' in args, set(seen[0]['providers'])), seen[1],
                                [b for b in ('!', '$', 'sk-secret') if b in json.dumps(seen[0])]))
        at(all(p.is_file() for p in keep))
        ae(([False, 'PROVIDER_MISMATCH'], 'VISION_ATTACHMENT_UNSUPPORTED'),
           (_g(self.run_job('pi', 'cloud/paid'), 'ok error'), self.judge('pi', 'local-text/plain')['attempts'][0]['reason']))
        self.live = True
        ae((GUARD, GUARD, []), (self.run_job('pi')['error'], self.judge('pi')['attempts'][0]['reason'], self.calls))

class AgyCanary(ModelCase):

    def record(self, folder, mtime, status='PASS', version='2.0', **extra):
        rec = {**models._AGY_PASS, 'status': status, 'version': version, 'child_processes_observed': 0, 'raw_output_sha256': 'a' * 64, **extra}
        os.utime(wjson(models._agy_canary_file(folder), rec), ns=(mtime * 10 ** 9,) * 2)

    def test_newest_record_of_this_version_decides(self):
        af(models._agy_verified(self.prof))
        for own, shared, want in jl((
            '[[[1,"PASS"],[2,"FAIL"],false],[[2,"FAIL"],[1,"PASS"],false],[[2,"PASS"],[1,"FAIL"],true],'
            '[[1,"FAIL"],[2,"PASS"],true],[[5,"PASS"],[5,"FAIL"],false],[[5,"FAIL"],[5,"PASS"],false],'
            '[[1,"PASS"],[9,"FAIL","1.0"],true],[[9,"PASS","1.0"],[8,"PASS","1.0"],false]]'
        )):
            self.record(self.prof, *own)
            self.record(None, *shared)
            ae(want, models._agy_verified(self.prof))
        models._agy_canary_file(self.prof).unlink()
        self.record(None, 3)
        at(models._agy_verified(self.prof))

    def test_a_record_counts_only_for_its_extension_mode(self):
        for own, shared, want in jl((
            '[[[1,"PASS",{}],[1,"PASS",{"extensions":false}],[true,true,false]],[[2,"PASS",{"extensions":true}],[1,"FAIL",{}],[false,false,true]],'
            '[[1,"PASS",{"extensions":true}],[2,"FAIL",{"extensions":true}],[false,false,false]],'
            '[[5,"PASS",{"extensions":true}],[5,"FAIL",{"extensions":true}],[false,false,false]],'
            '[[1,"PASS",{"extensions":false}],[9,"FAIL",{"extensions":true}],[true,true,false]],'
            '[[1,"PASS",{"extensions":true}],[9,"PASS",{"extensions":false}],[true,true,true]]]'
        )):
            self.record(self.prof, *own[:2], **own[2])
            self.record(None, *shared[:2], **shared[2])
            ae(want, [models._agy_verified(self.prof, config=c) for c in (None, {}, {'allow_harness_extensions': True})])

    def test_the_canary_runs_the_flags_of_the_current_mode_and_records_it(self):
        for value in (False, 'true', True):
            wjson(self.cfg, {'models': {'allow_harness_extensions': value}})
            seen = []
            rec = models.agy_isolation_canary(self.prof, runner=lambda args, **kw: seen.extend(args) or {'status': 'ERROR'}, settings=self.cfg)
            ae(((value is True, value is not True, True), rec),
               ((rec['extensions'], '--disable-slash-commands' in seen, '--sandbox' in seen), rjson(models._agy_canary_file(self.prof))))

class BasaltLiveGuard(ModelCase):

    def test_port_8001_is_free_offline_and_reserved_in_game(self):
        ae((['AVAILABLE', ['mistral-5-nano-uncensored']], (True, 'PASS', 2)),
           (_g(self.row(BASALT), 'status models'), (self.run_job(BASALT, 'm')['ok'], self.judge(BASALT, 'm')['status'], len(self.calls))))
        self.live = True
        self.calls.clear()
        ae((['UNAVAILABLE', GUARD], (GUARD, GUARD, [])),
           (_g(self.row(BASALT), 'status reason'), (self.run_job(BASALT, 'm')['error'], self.judge(BASALT, 'm')['attempts'][0]['reason'], self.calls)))
        wjson(self.cfg, {'models': {'cpu_only_models': [BASALT]}})
        ae((['AVAILABLE', 'LOCAL_ENDPOINT_CONFIGURED'], (True, 'PASS', 2)),
           (_g(self.row(BASALT), 'status reason'), (self.run_job(BASALT, 'm')['ok'], self.judge(BASALT, 'm')['status'], len(self.calls))))

class SpeedupsAndGates(FakeMO2, TC):

    def setUp(self):
        super().setUp()
        self.profile = self.ctx.profile_dir
        os.environ.pop('MODOPS_CRASH_DIR', None)
        self.profile_files(modlist='+Core\n')
        self.mp('Core').mkdir()

    def test_run_fingerprint_ignores_window_state_and_mtime_only_changes(self):
        over = put(self.mo2 / 'overwrite/SKSE/Plugins/a.ini', 'x=1')
        text = '[General]\r\ngameName=Skyrim\r\n[Geometry]\r\nw=1\r\n[Widgets]\r\nv=1\r\n[PluginPersistance]\r\np=1\r\n[Settings]\r\ns=1\r\n'
        def fp(data=text):
            put(self.mo2 / 'ModOrganizer.ini', data, newline='')
            return modops.modops_rules.decide(self.ctx, 'install', None)[0]
        at((base := fp()) is not None and base == fp(text.replace('w=1', 'w=2\r\nextra=3').replace('v=1', 'v=9'))
           and all(base != fp(text.replace(o, n)) for o, n in jl('[["gameName=Skyrim","gameName=Other"],["p=1","p=0"],["s=1","s=2"]]'))
           and base == (os.utime(over, (5, 5)), fp())[1] and base != (put(over, 'x=2'), fp())[1])

    def test_data_resolver_maps_every_file_and_skips_linked_folders(self):
        low = self.base / 'low'
        high = self.base / 'high'
        for p in (low / 'Meshes/A.nif', low / 'Shared.esp', high / 'shared.ESP', high / 'SKSE/Plugins/B.dll', high / 'Link/hidden.txt'):
            put(p)
        class Entry:
            def __init__(s, e):
                s.e = e
                s.name = e.name
                s.path = e.path
                s.is_file = e.is_file
            def is_dir(s, *, follow_symlinks=True):
                return s.e.is_dir() and (follow_symlinks or s.name != 'Link')
        real = os.scandir
        @contextlib.contextmanager
        def scandir(folder):
            with real(folder) as it:
                yield [Entry(e) for e in it]
        res = bashtags.DataFileResolver([low, self.base / 'absent', high])
        want = {'meshes/a.nif': low / 'Meshes/A.nif', 'shared.esp': high / 'shared.ESP', 'skse/plugins/b.dll': high / 'SKSE/Plugins/B.dll'}
        with pn(bashtags.os, 'scandir', scandir):
            res._build()
        ae((want, {**want, 'link/hidden.txt': high / 'Link/hidden.txt'}), (res._index, (res._build(), res._index)[1]))

    def test_fomod_without_game_files_is_unmapped(self):
        xml = "<config><requiredInstallFiles><folder source='In' destination=''/></requiredInstallFiles></config>"
        for name, inner, ok in jl('[["Only Pictures","preview.jpg",false],["Real Mod","Meshes/a.nif",true]]'):
            arc = zip_file(self.base / f'{name}.zip', {'fomod/ModuleConfig.xml': xml, f'In/{inner}': b'x'})
            with contextlib.nullcontext() if ok else self.assertRaisesRegex(modops.ModopsError, 'FOMOD_CHOICE_UNMAPPED'):
                modops.install_one(self.ctx, {'name': name, 'kind': 'direct', 'modid': 1, 'fileid': 2}, arc)
            ae(ok, self.mp(name).exists())

    def test_probable_frames_and_thread_dumps(self):
        log = put(self.ini / 'SKSE/crash-1.log', _wqs.crash_log(
            'CALL STACK ([P]robable / [S]tack scan):\n'
            + _wqs.frames(jl('[["P","Cool.dll","+0001234"],["S","Noise.dll","+0000010"],["P","SkyrimSE.exe","+0D2B8D8"],["P","Third.dll","+000AAAA"]]'))
            + '\nRECONSTRUCTED CALL STACK (STACK SCAN):\n' + _wqs.frames([(None, 'Ghost.dll', '+0000020')], tagged=False)))
        ae(([('Cool.dll', 4660), ('SkyrimSE.exe', 13809880), ('Third.dll', 43690)], ['cool.dll+1234', 'third.dll+AAAA'], False,
            {[put(self.ini / f'SKSE/{n}.log') for n in ('freezedump-1', 'threaddump-1')][1]}),
           (lg.parse_crashlogger_log(log)['frames'], (dx := lg.diagnose_crash_log(log))['top_frames'], 'stack_dlls' in dx, st._thread_dump_files(self.ctx)))

    def test_last_clean_verify_survives_failed_reports(self):
        self.ctx._go_launch_budget = types.SimpleNamespace(record=dict, backup=None)
        out = []
        for result in ('FAILED', 'VERIFY_PASS', 'FAILED', 'INCOMPLETE'):
            self.ctx._go_report = {'result': result}
            modops._persist_go_report(self.ctx)
            out.append(modops.load_json(self.profile / 'modops-verify.json').get('last_clean_verify'))
        ae(((None, True, 1), audit._past(out[1])), ((out[0], bool(out[1]), len(set(out[1:]))), audit._last_clean_run(self.ctx)))

    def test_crash_of_a_removed_dll_is_resolved_but_a_game_crash_blocks(self):
        dll = put(self.mp('Core/SKSE/Plugins/Cool.dll'))
        def status(module, listed='Cool.dll'):
            put(self.ini / 'SKSE/crash-1.log',
                f'Unhandled exception "EXCEPTION_ACCESS_VIOLATION" at 0x7FF8AB12 {module}+0012A40\nSKSE PLUGINS:\n\t{listed} v1.0\n')
            return (audit._latest_crash(self.ctx)['status'], [b for b in modops_ready.gate(self.ctx)['blockers'] if b == 'INSTALL_HEALTH'])
        s1 = status('Cool.dll')
        dll.unlink()
        ae((('DIAGNOSED', ['INSTALL_HEALTH']), ('RESOLVED_BY_CHANGE', []), [('DIAGNOSED', ['INSTALL_HEALTH'])] * 2),
           (s1, status('Cool.dll'), [status('SkyrimSE.exe', 'SkyrimSE.exe'), status('Cool.dll', 'Other.dll')]))

    def test_baseline_reads_the_selected_catalogue_version(self):
        wjson(self.ctx.catalogue, jl(
            '{"stability_baseline":[{"name":"Core","version":"1","source_page":"https://example.org/","verification":"VERIFIED","install_kind":"mod"}]}'))
        for sel, inst, want in jl('[[{"version":"2"},"2",["READY","2"]],[{"version":"2"},"1",["VERSION_MISMATCH","2"]],[{},"1",["READY","1"]]]'):
            put(self.mp('Core/meta.ini'), f'[General]\nversion={inst}\n')
            ae(want, _g(st.baseline_status(self.ctx, [{'name': 'Core', **sel}])['items'][0], 'status version'))

    def test_requested_fps_respects_the_frame_generation_cap(self):
        t = _tune.TuneSmoke('test_c1_fg_off_winner_caps_vrr_at_refresh_minus_5_with_nvidia_reflex')
        t.setUp()
        self.addCleanup(t.doCleanups)
        for fg, fps, want in jl('[[1,90,90],[1,200,120],[0,200,200],[0,300,240]]'):
            ae([bool(fg), want], _g(st.tune(t.ctx, fps=fps, vrr='off', dry_run=True, hardware=t.hardware,
                                            preset={'cs': {'Upscaling': {'frameGenerationMode': fg}}}), 'frame_generation framerate_limit'))

class WorldQaGaps(TC):

    def world(self, *extra, camera=None, visits=True):
        t = _wqs.ProbeFlowSmoke('test_a_plugin_counts_as_loaded_only_when_the_log_never_rejects_it')
        t.setUp()
        self.addCleanup(t.doCleanups)
        if not visits:
            return t._visual_run(camera_verdict=lambda g, **kw: camera)
        real = t._visual_run
        t._visual_run = lambda **kw: real(**{**kw, 'extra_patches': [*kw['extra_patches'], *(p() for p in extra)]})
        return t._visits_run(left_after_menus=551.0)[0]

    def test_next_mcm_page_never_hides_english(self):
        def part(st_, ch):
            return {'status': st_, 'reason': 'VISION_EXPECTED' if st_ == 'PASS' else 'VISION_WRONG_CHOICE', 'answer': {'choice': ch, 'confidence': 0.95}}
        def shot(sc, la):
            return {'status': 'FAIL' if 'FAIL' in (sc['status'], la['status']) else 'PASS', 'parts': {'screen': sc, 'language': la}}
        clean = part('PASS', 'all_zh')
        eng = part('FAIL', 'some_english')
        good = part('PASS', 'screen_ok')
        for first, want in ((shot(good, eng), 'FAIL'), (shot(part('FAIL', 'other'), eng), 'FAIL'), (shot(part('FAIL', 'other'), clean), 'PASS')):
            ae((want, want == 'PASS'),
               ((res := ui._recheck_verdict({'path': 'a.png'}, None, lambda f, a=first: a if f['path'] == 'a.png' else shot(good, clean),
                                            next_page='b.png'))['status'], (res.get('recheck') or {}).get('reason') == 'MCM_NEXT_PAGE'))

    def test_save_check_needs_a_real_cosave(self):
        for cosave, want in ((None, ['FAIL', 'COSAVE_MISSING']), (b'', ['FAIL', 'COSAVE_ZERO_BYTES']), (b'cosave', ['PASS', 'SAVE_RELOAD_VERIFIED'])):
            t = _slc.SaveLoadOffline('test_pass_and_console_evidence_timings')
            t.setUp()
            self.addCleanup(t.doCleanups)
            write = t.sender._write_save
            skse = t.ess.with_suffix('.skse')
            def w_save(w=write, s=skse, c=cosave, e=t.ess):
                w()
                s.unlink() if c is None else os.utime(put(s, c), ns=(e.stat().st_mtime_ns,) * 2)
            t.sender._write_save = w_save
            ae((want, want[0] == 'PASS'), (_g(t.run_check(), 'status reason'), any(c.startswith('load') for c in t.sender.commands)))

    def test_missing_vision_backend_is_reported_as_unverified_coverage(self):
        for camera, want in jl((
            '[[{"status":"UNVERIFIED","reason":"VISION_NO_VERIFIED_BACKEND:omp=UNAVAILABLE","answer":null,'
            '"attempts":[{"backend":"omp","status":"UNAVAILABLE"}]},[["UNVERIFIED","VISION_BACKEND_UNAVAILABLE"]]],[{"status":"PASS"},[]]]'
        )):
            ae([tuple(w) for w in want],
               [(r['status'], r['reason']) for r in (self.world(camera=camera, visits=False).get('camera_warnings') or [])
                if r.get('group') == 'camera_coverage'])

    def test_a_crash_during_visits_outranks_the_failed_gate(self):
        def gate():
            return pm('modops_combat_qa.world_gate', 'PERF_MISSING')
        def crash():
            stage = wq.run_visits_stage
            return po(wq, 'run_visits_stage', se=lambda *a, **kw: stage(
                *a, **{**kw, 'crash_probe': lambda: 'crash-1.log', 'latest_crash': lambda: {'log': 'crash-1.log'}}))
        ae((jl('["CRASH","NEW_CRASH_LOG",true,["PERF_MISSING"]]'), jl('["UNVERIFIED","PERF_MISSING",false,"PASS","PASS"]'), True),
           (_g(self.world(gate, crash), 'status reason crashed secondary_reasons'),
            _g((r2 := self.world(gate)), 'status reason crashed visits.whiterun.status visits.dungeon.status'),
            'PERF_MISSING' not in r2.get('secondary_reasons', ())))
