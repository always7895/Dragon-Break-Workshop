from __future__ import annotations
import functools, json, os, sys, tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace as _NS
from unittest import mock
from fixture import modops, pn, po, rjson, wjson, md, ae, af, at
import modops_hostlock as hostlock, modops_models as models, modops_sources as src, modops_systemone as systemone, modops_vision as vision, modops_worldqa as wq
_jl = json.loads
_D = lambda ks, *vs: dict(zip(ks.split(), vs))
_TD, _MPD, jl = (tempfile.TemporaryDirectory, mock.patch.dict, json.loads)

class CliTemp(unittest.TestCase):

    def setUp(self):
        tmp = _TD(prefix='dbw-v180-cli-')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = _MPD(os.environ, {k: str(self.root / k) for k in ('LOCALAPPDATA', 'APPDATA', 'USERPROFILE')})
        env.start()
        self.addCleanup(env.stop)

    def put(self, *parts):
        p = self.root.joinpath(*parts)
        md(p.parent)
        p.write_text('@echo off\n', 'utf-8')
        return p

class DecisionLauncherTests(CliTemp):

    def scripts(self, *names):
        for n in names:
            self.put('L', n)
        return [self.root / 'L']

    def test_discover_launchers_finds_known_scripts_and_refuses_links(self):
        roots = self.scripts('Start-Nemotron-Decision-CPU.ps1', 'Start-Mistral5-Nano-Basalt.ps1', 'Start-Piccolo-4B-VL-CPU.ps1', 'Other.ps1')
        found = {x['id']: x for x in models.discover_launchers(roots=roots)}
        by_env = [x for x in models.discover_launchers(env={'MODOPS_LLM_LAUNCHERS': str(self.root / 'none') + os.pathsep + str(self.root / 'L')}) if x['id'] in ('nemotron-decision', 'basalt')]
        with po(models, '_no_link_chain', se=lambda p: Path(p).parent.name != 'L'):
            no_l = models.discover_launchers(roots=roots)
        ae(({'nemotron-decision', 'basalt', 'piccolo-vl'}, (9932, 'systemone', True, True, 0, 'vision_decision'), (9931, 'systemone', True, 0,
            'decision'), (8001, 'openai', 'pi',
            'mistral-5-nano-uncensored'), str(self.root / 'L/Start-Mistral5-Nano-Basalt.ps1'), {'nemotron-decision', 'basalt'}, []), (set(found),
            tuple((found['piccolo-vl'][k] for k in ('port', 'protocol', 'cpu_only', 'ocr', 'vram_mib',
            'role'))), tuple((found['nemotron-decision'][k] for k in ('port', 'protocol', 'cpu_only', 'vram_mib',
            'role'))), tuple((found['basalt'][k] for k in ('port', 'protocol', 'harness',
            'model'))), found['basalt']['script'], {x['id'] for x in by_env}, no_l))
        at(all((x['script'].startswith(str(self.root)) for x in by_env)))
        (link := (self.root / 'J/Start-Nemotron-Decision-CPU.ps1')).parent.mkdir()
        try:
            link.symlink_to(self.root / 'L/Start-Nemotron-Decision-CPU.ps1')
        except OSError:
            return
        ae([], models.discover_launchers(roots=[self.root / 'J']))

    def test_locked_root_is_skipped_and_next_root_still_found(self):
        roots, real = ([self.root / 'X', *self.scripts('Start-Nemotron-Decision-CPU.ps1')], Path.is_file)
        with pn(Path, 'is_file', lambda p: (_ for _ in ()).throw(PermissionError('locked drive')) if p.parent.name == 'X' else real(p)):
            ae(['nemotron-decision'], [x['id'] for x in models.discover_launchers(roots=roots)])

    def test_ready_health_and_cjk_payload_fit(self):
        r = systemone.ensure_decision_server(env={}, launcher_roots=[self.root / 'none'], port_probe=lambda p: True,
            http_get=lambda u: {'status': 'ready'})
        names = [chr(19968 + i) * 65 for i in range(10)]

        def post(u, payload, timeout):
            return {'model': models.NEMOTRON_DECISION_MODEL, 'answers': {'q': {'type': 'choice', 'choice': 'c3', 'confidence': 0.9,
                'probabilities': {k: float(k == 'c3') for k in payload['questions']['q']['criteria']}}}}
        with pn(systemone, 'decide', functools.partial(systemone.decide, http_post=post, port_probe=lambda p: p == 9931)), pn(systemone, '_OFF',
            set()), _MPD(os.environ, {'MODOPS_NO_MODEL_CONFIG': '0', 'LOCALAPPDATA': str(self.root)}):
            ae(((True, False), names[3]), ((r['ok'], r['started']), systemone.ask('same_function', {'mod': '中文模組'}, choices=names)['choice']))

    def test_ensure_decision_server_gates_and_starts(self):
        roots, calls, health = (self.scripts('Start-Nemotron-Decision-CPU.ps1'), [], {'status': 'loading'})
        r1 = systemone.ensure_decision_server(env={'MODOPS_NO_MODEL_CONFIG': '1'}, **(kw := dict(launcher_roots=roots, port_probe=lambda p: True,
            http_get=lambda u: health, starter=lambda c, to: calls.append(c))))
        c1 = list(calls)
        r2 = systemone.ensure_decision_server(env={}, **{**kw, 'launcher_roots': [self.root / 'none']})['reason']
        r3 = systemone.ensure_decision_server(env={}, **kw)['reason']
        kw['starter'] = lambda c, to: health.update(status='ok')
        r4 = systemone.ensure_decision_server(env={}, **kw)
        r5 = systemone.ensure_decision_server(env={'MODOPS_NO_MODEL_CONFIG': '1'}, **kw)['started']
        r6 = systemone.ensure_decision_server(env={}, **{**kw, 'port_probe': lambda p: False})['reason']
        r_p, pc = (self.scripts('Start-Piccolo-4B-VL-CPU.ps1'), [])
        rp = systemone.ensure_decision_server('piccolo-vl', env={}, launcher_roots=r_p, port_probe=lambda p: bool(pc),
            http_get=lambda u: {'status': 'ok'}, starter=lambda c, to: pc.append(c))
        ae(({'ok': False, 'reason': 'AUTO_START_DISABLED'}, [], 'LAUNCHER_NOT_FOUND', 'NOT_HEALTHY_AFTER_START', ['-File',
            str(roots[0] / 'Start-Nemotron-Decision-CPU.ps1'), '-Port', '9931'], {'ok': True, 'url': models.NEMOTRON_DECISION_URL,
            'model': models.NEMOTRON_DECISION_MODEL, 'started': True}, False, 'NOT_HEALTHY_AFTER_START', (True, models.PICCOLO_VL_URL, ['-Port',
            '9932'])), (r1, c1, r2, r3, calls[0][-4:], r4, r5, r6, (rp['ok'], rp['url'], pc[0][-2:])))

class ExecutorAutoStartTests(CliTemp):

    def test_ensure_executor_server_ready_spawn_and_gates(self):
        self.put('L', 'Start-Mistral5-Nano-Basalt.ps1')
        roots = [self.root / 'L']
        spawned = []
        listing = _jl('{"data":[{"id":"mistral-5-nano-uncensored"}]}')
        kw = dict(launcher_roots=roots, port_probe=lambda p: p == 8001, http_get=lambda u: listing, spawner=spawned.append, timeout=0,
            sleep=lambda s: None)
        up = _D('ok id url model started', True, 'basalt', 'http://127.0.0.1:8001/v1', 'mistral-5-nano-uncensored', False)
        r_up, r_unk = (models.ensure_executor_server(env={'MODOPS_NO_MODEL_CONFIG': '1'}, **kw), models.ensure_executor_server('nemotron-decision',
            env={}, **kw))
        listing['data'] = []
        r_dis, r_nf, sp0 = (models.ensure_executor_server(env={'MODOPS_NO_MODEL_CONFIG': '1'}, **kw), models.ensure_executor_server(env={}, **{**kw,
            'launcher_roots': [self.root / 'none']}), list(spawned))
        r_nh, polls, sleeps = (models.ensure_executor_server(env={}, **kw), [], [])
        r_ok = models.ensure_executor_server(env={}, **{**kw, 'http_get': lambda u: (polls.append(u),
            {'data': [{'id': 'mistral-5-nano-uncensored'}] if len(polls) > 3 else []})[1], 'timeout': 45, 'sleep': sleeps.append})
        kw['spawner'] = lambda a: listing.update(data=[{'id': 'mistral-5-nano-uncensored'}])
        r_imm = models.ensure_executor_server(env={}, **kw)
        ae((up, jl('{"ok":false,"reason":"UNKNOWN_EXECUTOR"}'), jl('{"ok":false,"reason":"AUTO_START_DISABLED"}'),
            jl('{"ok":false,"reason":"LAUNCHER_NOT_FOUND"}'), [], jl('{"ok":false,"reason":"NOT_HEALTHY_AFTER_START"}'), ['powershell.exe', '-File',
            str(roots[0] / 'Start-Mistral5-Nano-Basalt.ps1'), '-Port', '8001'], ({**up, 'started': True}, [0.5, 0.5]), {**up, 'started': True}), (r_up,
            r_unk, r_dis, r_nf, sp0, r_nh, spawned[0][:1] + spawned[0][-4:], (r_ok, sleeps), r_imm))

    def test_default_spawner_is_detached_and_never_waited(self):
        self.put('L', 'Start-Mistral5-Nano-Basalt.ps1')
        with po(models.subprocess, 'Popen') as popen, po(models, 'run_hidden') as blocking:
            r = models.ensure_executor_server(env={}, launcher_roots=[self.root / 'L'], port_probe=lambda p: False, timeout=0, sleep=lambda s: None)
        blocking.assert_not_called()
        ae(('NOT_HEALTHY_AFTER_START', (models.subprocess.DEVNULL,) * 3 + (True,), ((hid := (models.NO_WINDOW | getattr(models.subprocess,
            'CREATE_NEW_PROCESS_GROUP', 0))), 0)), (r['reason'], ((opts := popen.call_args.kwargs)['stdin'], opts['stdout'], opts['stderr'],
            opts['close_fds']), (opts['creationflags'] & hid, opts['creationflags'] & getattr(models.subprocess, 'DETACHED_PROCESS', 0))))

class BasaltResumeTests(unittest.TestCase):

    def setUp(self):
        tmp = _TD(prefix='dbw-v180-resume-')
        self.addCleanup(tmp.cleanup)
        self.h, self.root = (hostlock, Path(tmp.name))
        for p in (_MPD(os.environ, {'MODOPS_HOST_LOCK': str(self.root / 'host.lock')}), po(hostlock, 'skyrim_live', False)):
            res = p.start()
            self.addCleanup(p.stop)
        self.live = res

    def stop(self, listing, cpu=()):
        with po(self.h, '_tasklist_csv', listing), po(self.h, '_cpu_only_llm_pids', set(cpu)), po(self.h, 'terminate_tree') as term:
            return (self.h.stop_llm_servers(), [c.args[0] for c in term.call_args_list])

    def test_stop_writes_marker_and_resume_consumes_it_once(self):
        ae((self.root / 'resume-basalt.json', ([4242], [4242])), ((marker := self.h.basalt_resume_path()),
            self.stop('"basalt.exe","4242"\r\n"llama-server.exe","77"\r\n', cpu=[77])))
        ae(([4242], ([], [])), (rjson(marker)['pids'], self.stop('"llama-server.exe","77"\r\n', cpu=[77])))
        ae([4242], rjson(marker)['pids'])
        calls, starter = ([], lambda: calls.append(1) or jl('{"ok":true,"started":true}'))
        rg, nm = (jl('{"ok":false,"reason":"RESUME_GATED"}'), jl('{"ok":false,"reason":"NO_MARKER"}'))
        for env in jl('[{"MODOPS_AUTO_RESUME_BASALT":"0"},{"MODOPS_NO_MODEL_CONFIG":"1"}]'):
            ae(rg, self.h.resume_llm_servers(env=env, starter=starter))
        self.live.return_value = True
        ae(rg, self.h.resume_llm_servers(env={}, starter=starter, force=True))
        self.live.return_value = False
        ok_s = jl('{"ok":true,"started":true}')
        at(marker.exists() and self.h.resume_llm_servers(env={}, starter=starter) == ok_s and (not marker.exists())
            and ((self.h.resume_llm_servers(env={}, starter=starter), calls) == (nm, [1])))
        wjson(marker, {'stopped_at': time.time() - 7 * 3600, 'pids': [1]})
        at(self.h.resume_llm_servers(env={}, starter=starter) == nm and (not marker.exists()) and ((self.h.resume_llm_servers(env={}, starter=starter,
            force=True), calls) == (ok_s, [1, 1])))
        self.stop('"basalt.exe","5"\r\n')
        with po(self.h, '_tasklist_csv', ''), po(models, 'ensure_executor_server', {'ok': True}) as ens:
            ae({'ok': True}, self.h.resume_llm_servers(env={}))
        ae((('basalt',), {'env': {}}), (ens.call_args.args, ens.call_args.kwargs))

    def test_every_lock_holder_resumes_a_pending_marker_outside_unittest(self):
        with po(self.h, 'resume_llm_servers', se=OSError('no launcher')) as resume, _MPD(sys.modules):
            for marked, ut, want in jl('[[true,true,0],[true,false,1],[false,false,1]]'):
                self.h.basalt_resume_path().write_text('{}', 'utf-8') if marked else self.h.basalt_resume_path().unlink()
                if not ut:
                    sys.modules.pop('unittest', None)
                with self.h.held('modops go'):
                    pass
                ae((want, False), (resume.call_count, (self.root / 'host.lock').exists()))

class MultiSystemOneTests(CliTemp):
    Q = jl('{"pick":{"type":"choice","instructions":"Pick","criteria":{"a":"A","b":"B"}}}')
    ACT = jl('{"action":{"type":"choice","instructions":"Next?","criteria":{"none":"N","wait":"W"}},"render_defect":{"type":"noul","instructions":"Defect?"}}')

    def fake(self, live, answers, sent):

        def post(url, *, payload, timeout):
            port = int(url.split(':')[2].split('/')[0])
            sent.append((port, payload))
            return {'model': {9931: models.NEMOTRON_DECISION_MODEL, 9932: models.PICCOLO_VL_MODEL}.get(port, 'x'), 'answers': answers[port]}
        return dict(port_probe=lambda p: p in live, http_post=post)

    @staticmethod
    def choice(p_a, key='pick'):
        return {key: _D('type choice probabilities confidence', 'choice', 'a' if p_a >= 0.5 else 'b', {'a': p_a, 'b': round(1 - p_a, 6)}, max(p_a,
            1 - p_a))}

    def test_failover_and_standalone(self):
        r1 = systemone.decide({}, self.Q, auto_start=False, **self.fake({9932}, {9932: self.choice(0.9)}, (sent := [])))
        s1 = [p for p, _ in sent]
        sent.clear()
        systemone.decide({}, self.Q, media=['shot.png'], auto_start=False, **self.fake({9931, 9932}, {9932: self.choice(0.95)}, sent))
        s2, m2 = ([p for p, _ in sent], sent[0][1]['media'])
        sent.clear()
        r_vl = systemone.decide({}, self.Q, media=['/img.png'], auto_start=False, env={'MODOPS_SYSTEMONE_URLS': 'http://127.0.0.1:7002'},
            http_get=lambda u: _jl('{"status":"ok","model":"custom-vl","ocr":true}'), **self.fake({7002}, {7002: self.choice(0.9)}, sent))
        ae(((True, models.PICCOLO_VL_MODEL, [9932]), ([9932], ['shot.png']), _jl('{"ok":false,"reason":"LOCAL_CPU_SERVICE_DOWN","answers":{}}'),
            'LAUNCHER_NOT_FOUND', (True, [7002], ['/img.png'])), ((r1['ok'], r1['model'], s1), (s2, m2), systemone.decide({}, self.Q, auto_start=False,
            **self.fake(set(), {}, sent)), systemone.decide({}, self.Q, env={}, launcher_roots=[self.root / 'none'],
            port_probe=lambda p: False)['reason'], (r_vl['ok'], [p for p, _ in sent], sent[0][1]['media'])))

    def test_discovery_extra_urls_run_and_client_arbitration(self):
        health = {9932: jl('{"status":"ok","model":"piccolo-4b-vl","device":"cpu","ocr":true}'),
            7001: jl('{"status":"ready","model":"qwen-vl","device":"cuda"}')}
        nodes = systemone.discover_systemone_nodes(env={'MODOPS_SYSTEMONE_URLS': 'http://127.0.0.1:7001; https://example.com:1,http://localhost:9931'},
            port_probe=lambda p: p in health, http_get=lambda u: health[int(u.split(':')[2].split('/')[0])])
        good = {'model': models.PICCOLO_VL_MODEL, 'answers': jl('{"answer":{"type":"choice","choice":"yes","probabilities":{"yes":0.9,"no":0.1}}}')}
        r = models.run('choice', 'yes?', backend='piccolo-vl', settings=self.root / 'none.json', http_post=lambda u, payload, timeout: good,
            listing={'backends': [{'name': 'piccolo-vl', 'status': 'AVAILABLE', 'reason': 'LOCAL_CPU_READY', 'models': [models.PICCOLO_VL_MODEL]}],
            'jobs': {}})
        sent, answers = ([], {9932: {**self.choice(0.7, 'action'), 'render_defect': {'type': 'noul', 'noul': 0.1}},
            9931: {'action': _D('type choice probabilities confidence', 'choice', 'wait', {'none': 0.1, 'wait': 0.9}, 0.9)}})
        answers[9932]['action'].update(choice='none', probabilities={'none': 0.7, 'wait': 0.3})
        got = (cl := systemone.systemone_client(**self.fake({9931, 9932}, answers, sent))).evaluate({'stage': 'walk'}, self.ACT, ['shot.png'])
        s_both, has_va = ([p for p, _ in sent], 'vision_action' in sent[1][1]['state'])
        sent.clear()
        alone = systemone.systemone_client(**self.fake({9932}, answers, sent)).evaluate({}, self.ACT, ['shot.png'])
        pic = nodes[1]
        ext = nodes[3]
        ae((_jl('["nemotron-decision","piccolo-vl","systemone","systemone:7001"]'), (True, True, True, True), (True, False, False), (True, 'yes',
            models.PICCOLO_VL_MODEL), 'ready', ([9932, 9931], 'wait', 0.6, models.NEMOTRON_DECISION_MODEL, True), ([9932], 'none'), ('down',
            {})), ([n['id'] for n in nodes], (pic['reachable'], pic['ocr'], pic['supports_vision'], pic['ready']), (ext['supports_vision'],
            ext['cpu_only'], ext['ready']), (r['ok'], r['answer']['choice'], r['model']), cl.state(), (s_both, got['action']['choice'],
            round(got['action']['probabilities']['wait'], 6), got['action']['arbiter_model'], has_va), ([p for p, _ in sent],
            alone['action']['choice']), (systemone.systemone_client(port_probe=lambda p: False).state(),
            systemone.systemone_client(port_probe=lambda p: False).evaluate({}, self.ACT, ['s.png']))))

    def test_systemone_client_two_stage_live_advisor_gate(self):
        crit = list(wq.ADVISOR_QUESTIONS['screen']['criteria'])

        def scr(c, p):
            return _D('type choice probabilities confidence', 'choice', c, {k: p if k == c else round((1 - p) / (len(crit) - 1), 6) for k in crit}, p)
        rest = {**jl('{"render_defect":{"type":"noul","noul":0.1},"error_text":{"type":"noul","noul":0.7}}'),
            'action': _D('type choice probabilities confidence', 'choice', wq.ENTER_ACTION, {'none': 0.2, 'wait': 0.2, wq.ENTER_ACTION: 0.6}, 0.6)}
        nem = {'action': _D('type choice probabilities confidence', 'choice', wq.ENTER_ACTION, {'none': 0.05, 'wait': 0.05, wq.ENTER_ACTION: 0.9}, 0.9)}

        def run(c, p, sig):
            sent = []

            def post(u, *, payload, timeout):
                port = int(u.split(':')[2].split('/')[0])
                sent.append((port, set(payload['questions'])))
                return {'model': 'm', 'answers': nem if port == 9931 else {'screen': scr(c, p)} if set(payload['questions']) == {'screen'} else rest}
            return (systemone.systemone_client(port_probe=lambda q: q in (9931, 9932), http_post=post).evaluate({'controller_signal': sig},
                wq.ADVISOR_QUESTIONS, ['s1-x.png']), sent)
        for c, p, sig, act in jl('[["in_world",0.92,"walk_start","none"],["loading_screen",0.90,"menu_settled","wait"]]'):
            got, sent = run(c, p, sig)
            ae((([(9932, {'screen'})], act, 0.0, 0.0, 1.0), (act, False)), ((sent, got['action']['choice'], got['render_defect']['noul'],
                got['error_text']['noul'], got['action']['probabilities'][act]), (wq._parse_answers(got)[0]['action']['choice'],
                wq._parse_answers(got)[1])))
        for c, p, sig in jl('[["in_world",0.92,"world_signal"],["message_box",0.91,"walk_start"],["black_or_frozen",0.88,"idle_end"],["in_world",0.72,"walk_start"]]'):
            got, sent = run(c, p, sig)
            ae(([(9932, {'screen'}), (9932, {'render_defect', 'error_text', 'action'}), (9931, {'action'})], (c, 0.7, 'm')), (sent,
                (got['screen']['choice'], got['error_text']['noul'], got['action']['arbiter_model'])), (c, sig))
        ae(({}, {}), (systemone.systemone_client(port_probe=lambda q: q == 9932, http_post=lambda u, *, payload, timeout: {'model': 'm',
            'answers': {'screen': scr('message_box', 0.9)} if set(payload['questions']) == {'screen'} else {}}).evaluate({}, wq.ADVISOR_QUESTIONS,
            ['s.png']), systemone.systemone_client(port_probe=lambda q: q == 9932, http_post=lambda u, *, payload, timeout: {'model': 'm',
            'answers': {}}).evaluate({}, wq.ADVISOR_QUESTIONS, ['s.png'])))
        seen, cl = ([], type('C', (), {'state': lambda s: 'ready', 'evaluate': lambda s, st, q, m: seen.append(m) or {}})())
        with _TD() as d:
            full, small, late = (Path(d) / n for n in ('walk.png', 's1-walk.png', 's1-late.png'))
            for f in (full, small, late):
                f.write_bytes(b'png')
            (adv := wq.LiveAdvisor(cl)).start()
            at(adv.submit(full, {'stage': 'walk'}, media_path=small))
            for _ in range(200):
                if adv.completed:
                    break
                time.sleep(0.01)
            adv.stop()
            adv.join(5)
            ae((([[str(small)]], False, True, False, False), str(full)), ((seen, small.exists(), full.exists(), adv.submit(full, {}, media_path=late),
                late.exists()), adv.evidence()['calls'][0]['screenshot']))

    def test_vision_timeout_defaults_and_caps(self):
        tos = []

        def fk(live, answers):

            def post(u, *, payload, timeout):
                tos.append((int(u.split(':')[2].split('/')[0]), timeout))
                return {'model': 'm', 'answers': answers[tos[-1][0]]}
            return dict(port_probe=lambda p: p in live, http_post=post)
        for kw, want in jl('[[{"media":["shot.png"]},75.0],[{"media":["shot.png"],"timeout":9.5},9.5],[{"media":["shot.png"],"timeout":15.0},15.0],[{},15.0]]'):
            tos.clear()
            systemone.decide({}, self.Q, auto_start=False, **kw, **fk({9931, 9932}, {9931: self.choice(0.9), 9932: self.choice(0.9)}))
            ae([want], [t for _, t in tos], kw)
        for dev, want in (('cuda', []), ('cpu', [(7002, 75.0)])):
            tos.clear()
            systemone.decide({}, self.Q, media=['shot.png'], auto_start=False, env={'MODOPS_SYSTEMONE_URLS': 'http://127.0.0.1:7002'},
                http_get=lambda u, d=dev: {'status': 'ok', 'model': 'x-vl', 'device': d}, **fk({7002}, {7002: self.choice(0.9)}))
            ae(want, tos, dev)
        ans = {9932: {**self.choice(0.6, 'action'), 'render_defect': {'type': 'noul', 'noul': 0.1}}, 9931: self.choice(0.9, 'action')}
        for p in (9931, 9932):
            ans[p]['action'].update(choice='none', probabilities={'none': 0.6, 'wait': 0.4})
        for kw, want in (({'timeout': 12.0}, [(9932, 12.0), (9931, 12.0)]), ({'timeout': 25.0}, [(9932, 25.0), (9931, 15.0)]), ({}, [(9932, 75.0),
            (9931, 15.0)])):
            tos.clear()
            systemone.systemone_client(**kw, **fk({9931, 9932}, ans)).evaluate({}, self.ACT, ['shot.png'])
            ae(want, tos, kw)
        (img := (self.root / 'shot.png')).write_bytes(b'\x89PNG\r\n\x1a\n' + b'\x00' * 120)
        real, tos[:] = (systemone.systemone_client, [])
        with pn(systemone, 'systemone_client', lambda **k: real(**k, **fk({9932}, {9932: {'answer': _D('type choice probabilities confidence',
            'choice', 'a', {'a': 0.9, 'b': 0.1}, 0.9)}}))):
            vision.judge(img, 'Q?', {'a': 'A', 'b': 'B'}, 'a',
                listing=jl('{"backends":[{"name":"piccolo-vl","status":"AVAILABLE"}],"jobs":{"vision":["piccolo-vl"]}}'), timeout=21.0)
        at(len(tos) == 1 and 0 < tos[0][1] <= 21.0 and (tos[0][1] != 75.0), tos)

    def test_vision_auto_starts_only_an_installed_stopped_piccolo(self):
        (img := (self.root / 'shot.png')).write_bytes(b'\x89PNG\r\n\x1a\n' + b'\x00' * 120)
        self.addCleanup(vision.reset_tripped_backends)
        inst = _jl('[{"id":"piccolo-vl","script":"x.ps1"}]')
        down = 'LOCAL_CPU_SERVICE_DOWN'
        for reason, found, env, starts in ((down, inst, '0', 1), ('NOT_INSTALLED', inst, '0', 0), (down, [], '0', 0), (down, inst, '1', 0)):
            vision.reset_tripped_backends()
            lst = {'backends': [{'name': 'piccolo-vl', 'status': 'UNAVAILABLE', 'reason': reason}], 'jobs': {'vision': ['piccolo-vl']}}
            with self.subTest(reason=reason, found=found, env=env), _MPD(os.environ, {'MODOPS_NO_MODEL_CONFIG': env}), po(models, 'discover_launchers',
                found), po(systemone, 'systemone_client') as cl:
                cl.return_value.state.return_value = 'down'
                runs = [vision.judge(img, 'Q?', {'a': 'A', 'b': 'B'}, 'a', listing=lst)['attempts'] for _ in range(2)]
                ae(([True] * starts, jl('{"backend":"piccolo-vl","status":"UNAVAILABLE"}')), ([c.kwargs['auto_start'] for c in cl.call_args_list],
                    runs[1][0]))

class SecurityRegressionTests(unittest.TestCase):

    def test_r1_security_and_resilience_regressions(self):
        with _TD(prefix='dbw-r1-429-') as d:
            base = Path(d)
            cat_p = wjson(base / 'cat.json', {'schema': 'modops.catalog.v1', 'entries': [_D('name kind modid fileid tier plugins enabled', f'Base{i}',
                'nexus', i + 1, i + 10, 1000, [], True) for i in range(1500)]})
            sl_p = wjson(base / 'slots.json', _jl((
                '{"schema":"modops.renewal-slots.v1","slots":[],"exclude_patterns":[],"tier_expansion_categ'
                'ories":[{"category":"Core","nexus_category":"Bug Fixes","quota":1}]}'
            )))
            ctx = _NS(catalogue=cat_p, mo2=base / 'mo2', profile_dir=base / 'prof', downloads=base / 'dl', download_cache=base / 'dlc', game=None,
                rules={})
            calls = [0]

            def q429(q, _v=None):
                calls[0] += 1
                if calls[0] == 1:
                    return _jl('{"mods":{"nodes":[{"modId":5001,"name":"CachedMod","summary":"SE","version":"1.0"}]}}')
                raise modops.ModopsError('Nexus metadata API rate limited (Retry-After 3600s); resume later with --cache')
            rep = src.curate_to_tier(ctx, 2500, step_budget=2, max_calls_per_wave=10, click_output=base / 'click.html', apply=True,
                cache_dir=base / 'cache', global_first=False, slots_path=sl_p, query_fn=q429)
            sh_p = base / 'cache/curate-auto-shared.cache.json'
            at('rate limited' in (rep.get('rate_limited') or '').lower() and (not rep['all_grow_ok']) and sh_p.is_file()
                and ('5001' in rjson(sh_p)['mods']))
