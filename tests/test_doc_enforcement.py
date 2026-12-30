from __future__ import annotations
import ast, inspect, json, os, re, unittest
from unittest import mock
from fixture import ROOT, ae, af, ain, at, po
import fixture, modops_bootstrap as boot, modops_hardware as hw, modops_hostlock as hl
import modops_models as models, modops_owner_click as oc, modops_refocus as refocus, modops_size as size
_jl = json.loads
AGENTS_BUDGET_BYTES = 320
_COMP_NODES = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)

def _read(rel): return (ROOT / rel).read_text('utf-8')
def _rj(rel): return json.loads(_read(rel))

def _arg_names(a):
    return {x.arg for x in (*a.posonlyargs, *a.args, *a.kwonlyargs, *(x for x in (a.vararg, a.kwarg) if x))}

def _target_names(n):
    return [(n.id, n.lineno)] if isinstance(n, ast.Name) else [i for e in n.elts for i in _target_names(e)] if isinstance(n, (ast.Tuple, ast.List)) else _target_names(n.value) if isinstance(n, ast.Starred) else []

def _analyze_scope(body_nodes, bound_init, *, report_dead, fn_name=''):
    bound, assigned, loaded, nlg, dead = set(bound_init), {}, set(), set(), []
    def _sub(nodes, init, rd=False, fn=''):
        cf, cd = _analyze_scope(nodes, init, report_dead=rd, fn_name=fn)
        loaded.update(cf); dead.extend(cd)
    def vt(t, rec=True):
        if isinstance(t, ast.Name):
            bound.add(t.id)
            if rec and not t.id.startswith('_'): assigned.setdefault(t.id, t.lineno)
        elif isinstance(t, (ast.Tuple, ast.List)):
            for e in t.elts: vt(e, rec)
        elif isinstance(t, ast.Starred): vt(t.value, rec)
        elif isinstance(t, ast.Subscript): visit(t.value); visit(t.slice)
        elif isinstance(t, ast.Attribute): visit(t.value)
    def visit(n):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            bound.add(n.name)
            for e in (*n.decorator_list, *n.args.defaults, *(x for x in n.args.kw_defaults if x is not None), n.returns,
                      *(a.annotation for a in (*n.args.posonlyargs, *n.args.args, *n.args.kwonlyargs) if a.annotation)):
                if e is not None: visit(e)
            return _sub(n.body, _arg_names(n.args), True, n.name)
        if isinstance(n, ast.ClassDef):
            bound.add(n.name)
            for e in (*n.decorator_list, *n.bases, *(k.value for k in n.keywords)): visit(e)
            return _sub(n.body, set())
        if isinstance(n, ast.Lambda):
            for d in (*n.args.defaults, *(x for x in n.args.kw_defaults if x is not None)): visit(d)
            return _sub([n.body], _arg_names(n.args))
        if isinstance(n, _COMP_NODES):
            cb, cl = set(), set()
            for idx, g in enumerate(n.generators):
                cf, cd = _analyze_scope([g.iter], cb if idx else set(), report_dead=False)
                (cl if idx else loaded).update(cf); dead.extend(cd)
                cb.update(nm for nm, _ in _target_names(g.target))
                for c in g.ifs:
                    cf, cd = _analyze_scope([c], cb, report_dead=False)
                    cl.update(cf); dead.extend(cd)
            cf, cd = _analyze_scope([n.key, n.value] if isinstance(n, ast.DictComp) else [n.elt], cb, report_dead=False)
            dead.extend(cd); loaded.update((cl | cf) - cb); return
        if isinstance(n, (ast.Global, ast.Nonlocal)): return nlg.update(n.names)
        if isinstance(n, ast.Assign):
            visit(n.value)
            for t in n.targets: vt(t)
            return
        if isinstance(n, ast.AugAssign):
            visit(n.value)
            if isinstance(n.target, ast.Name): loaded.add(n.target.id); bound.add(n.target.id)
            else: vt(n.target, False)
            return
        if isinstance(n, ast.AnnAssign):
            if n.annotation: visit(n.annotation)
            if n.value: visit(n.value); vt(n.target)
            return
        if isinstance(n, ast.NamedExpr): visit(n.value); return vt(n.target, False)
        if isinstance(n, ast.Name):
            (loaded if isinstance(n.ctx, ast.Load) else bound).add(n.id) if isinstance(n.ctx, (ast.Load, ast.Store)) else None
            return
        for c in ast.iter_child_nodes(n): visit(c)
    for s in body_nodes: visit(s)
    if report_dead:
        dead.extend((fn_name, k, ln) for k, ln in sorted(assigned.items(), key=lambda kv: kv[1]) if k not in loaded and k not in nlg)
    return loaded - (bound - nlg), dead

def _unused_locals(tree): return _analyze_scope(getattr(tree, 'body', [tree]), set(), report_dead=False)[1]

class DocEnforcementTests(unittest.TestCase):
    def test_runtime_hardware_smoke_and_focus_parity(self):
        readme, runtime = _read('README.md'), fixture.modops.RUNTIME
        for rel in _jl('["README.md","docs/CHANGELOG.md","tools/qa_coc/README.md"]'): ain(runtime, _read(rel), rel)
        ae(runtime, _rj('config/first-run-policy.json')['runtime'])
        rows = re.findall(r'(?m)^\| ([^|]+) \| (\d+) GB \| ([^|]+) \| (\d+) GB \|$', readme)
        ae(len(hw.SIZE_LADDER), len(rows))
        for (tier, ram, vram, disk), (lbl, r_s, v_s, d_s) in zip(hw.SIZE_LADDER, rows):
            ae((ram, disk), (int(r_s), int(d_s)), lbl)
            ae((str(tier), f'{vram} GB'), (lbl.strip(), v_s.strip())) if tier else ain('base list', lbl.lower())
        smoke_n = len(size.smoke_names(_rj('config/modlist-catalog.json')))
        ae((0, smoke_n, 3), (size.SMOKE, len(_rj('config/smoke-tier.json')['entries']), refocus.MAX_TRIES))
        at(all(s in readme for s in (f'{smoke_n}-entry base list', f'{smoke_n} 個基本清單', 'three times', '3 次')))

    def test_models_doc_matches_presets_and_rank(self):
        doc, presets = _read('docs/MODELS.md'), _rj('config/model-presets.json')
        ae((_jl('["subscription","local","http","paid"]'), 'claude-cli'),
           (sorted(models._RANK, key=models._RANK.get), (ft := models.DEFAULT_ORDERS['translate'][0])['backend']))
        cap = presets['paid_calls_per_day']
        eng = {r[2] for r in presets['local_engines']}
        at(all(s in doc for s in (f'at most {cap} calls a day', f'每日上限 {cap} 次', 'Claude Opus'))
           and 'opus' in ft['model'].lower() and all(n in eng and n in doc for n in _jl('["Ollama","LM Studio","llama.cpp","vLLM","Jan"]'))
           and all(isinstance(v, list) and len(v) == 3 and v[2] for v in presets['harnesses_out'].values()))

    def test_scale_guide_matches_tier_policy_and_safe_promote(self):
        doc, pol = _read('docs/SCALE-4000-GUIDE.md'), _rj('config/tier-expansion.json')
        at(all(s in doc for s in (f"{max(pol['verified_tiers']):,}", str(pol['max_tier_step']), *(str(t) for t in pol['staged_targets']))))
        for rel in _jl('["README.md","docs/SCALE-4000-GUIDE.md","docs/MODELS.md","AGENTS.md"]'):
            for m in re.finditer(r'tier-expand[^\n`]*--promote[^\n`]*', _read(rel)): ain('--size', m.group(0), f'{rel}: {m.group(0)}')

    def test_launcher_service_local_settings_changelog_and_assets_parity(self):
        readme, prog, svc, su, cl, ui = map(_read, _jl('["README.md","tools/launcher/Program.cs","tools/launcher/Service.cs","tools/modops_selfupdate.py","docs/CHANGELOG.md","tools/launcher/UI.cs"]'))
        ex_doc = _rj('config/local-settings.example.json')
        notes = ex_doc['_notes']
        ae(_jl('{"profile":"ModOps-Main","wait_seconds":900}'), ex_doc['service'])
        at(all(f in readme and f in prog for f in ('--install-service', '--service'))
           and all(t in svc for t in _jl('["\\"request\\"","\\"stop\\"","\\"runner.log\\"","\\"run-\\"","\\".exit\\"","Profile = \\"ModOps-Main\\"","WaitSeconds = 900","DueSeconds = 300"]'))
           and all(t in readme for t in _jl('["five minutes","5 分鐘","Windows Defender","trial-launch","uninstall.cmd"]'))
           and all(t in su for t in ('def defender_hit(', 'def starts(', 'def undo('))
           and all(t in notes[k] for k, t in _jl('[["backup_dir","ModOps-Backups"],["tools_dir","ModOps-Tools"],["downloads_dir","downloads"],["ini_dir","Skyrim Special Edition"],["service.queue","DragonBreak\\\\runner"],["service_autostart","true (default)"]]'))
           and fixture.modops.DOWNLOAD_CACHE_NAME in notes['download_cache_dir'] and 'off' in fixture.modops.CACHE_DISABLED
           and f"Default {_rj('config/model-presets.json')['paid_calls_per_day']}" in notes['models.paid_calls_per_day']
           and all(j in notes['models.jobs'] for j in models.DEFAULT_ORDERS)
           and (ROOT / 'uninstall.cmd').is_file() and (ROOT / 'tools/qa_coc/build.ps1').is_file()
           and 'Add a mod' in cl and '"Add a mod"' in ui)
        self.assertRegex(cl, r'(?m)^## \d+\.\d+\.\d+\b')
        for rel in _jl('["README.md","LICENSE-THIRD-PARTY.md","docs/CHANGELOG.md","docs/MODELS.md","docs/SCALE-4000-GUIDE.md","tools/qa_coc/README.md"]'):
            for tgt in re.findall(r'(?:!?\[[^\]]*\]\(|src=")([^)#"]+)', _read(rel)):
                if not tgt.startswith(('http://', 'https://', 'mailto:')):
                    at((res := (ROOT / rel).parent.joinpath(tgt).resolve()).is_file() and res.stat().st_size > 0, f'{rel} -> {tgt}')

    def test_ci_workflow_steps_agent_budget_and_ast_unused_locals(self):
        agents, ci = _read('AGENTS.md'), _read('.github/workflows/ci.yml')
        at((ROOT / 'AGENTS.md').stat().st_size <= AGENTS_BUDGET_BYTES and 'hash-verified' in agents
           and all(not (ROOT / f).exists() for f in ('.pi', 'GEMINI.md', 'SKILL.md', 'RULES.md'))
           and (pb := re.search(r'(?m)^\s*branches:\s*\[([^\]]+)\]', ci)) is not None and 'develop/**' in pb.group(1) and 'main' in pb.group(1)
           and all(s in ci for s in _jl('["python -B -m py_compile","PYTHONDONTWRITEBYTECODE=\'1\'","run_parallel.py","Invoke-Expression"]')))
        for exp, src in (([('outer', 'x', 2)], 'def outer():\n    x = 123\n    def inner(x): return x\n    return inner(1)\n'),
                         ([], 'def outer():\n    x = 123\n    def inner(): return x\n    return inner()\n'),
                         ([], 'def comp():\n    return [1 for item in range(3)]\n'),
                         ([], 'def aug():\n    x = 1\n    x += 2\n    return x\n'),
                         ([], 'def sub():\n    new = {}\n    new[(h := next((idx for idx in range(3))))] = h\n    return new\n'),
                         ([('f', 'extras', 2)], 'def f():\n    extras = [1, 2]\n    return 1\n')):
            ae(exp, _unused_locals(ast.parse(src)))
        ae(([], {}), (_unused_locals(ast.parse(_read('tests/test_doc_enforcement.py'))),
                      {p.name: h for p in sorted((ROOT / 'tools').glob('*.py')) if (h := _unused_locals(ast.parse(p.read_text('utf-8-sig'))))}))

    def test_twelve_prose_to_code_ci_gates(self):
        readme, changelog, scale_doc, tp = map(_read, _jl('["README.md","docs/CHANGELOG.md","docs/SCALE-4000-GUIDE.md","LICENSE-THIRD-PARTY.md"]'))
        t_txt = {p.name: p.read_text('utf-8-sig') for p in sorted((ROOT / 'tools').glob('*.py'))}
        t_ast = {n: ast.parse(t, n) for n, t in t_txt.items()}
        cs_txt = {p.name: p.read_text('utf-8-sig') for p in sorted((ROOT / 'tools/launcher').glob('*.cs'))}
        bad_nx = re.compile(r'nexusmods\.com/Core/Libs|/download/file\b|generate_download_url|nmm=1', re.I)
        for name, tr in t_ast.items():
            for n in ast.walk(tr):
                if isinstance(n, ast.Constant) and isinstance(n.value, (str, bytes)):
                    v = n.value if isinstance(n.value, str) else n.value.decode('latin-1')
                    self.assertIsNone(bad_nx.search(v), f'{name}:{n.lineno}')
                    if 'download_link.json' in v: ae('modops_nexus_api.py', name)
                elif isinstance(n, ast.Dict):
                    for dk, dv in zip(n.keys, n.values):
                        if isinstance(dk, ast.Constant) and dk.value == 'nmm' and isinstance(dv, ast.Constant) and str(dv.value) == '1':
                            self.fail(f'nmm=1 in {name}:{n.lineno}')
        for cn, ct in cs_txt.items():
            self.assertIsNone(bad_nx.search(ct), cn); self.assertNotIn('download_link.json', ct, cn)
        sr = inspect.signature(hl.stop_llm_servers).parameters.get('spare_refusing')
        gp = next(n for n in ast.walk(t_ast['modops_hostlock.py']) if isinstance(n, ast.FunctionDef) and n.name == 'guard_play')
        ae((inspect.Parameter.KEYWORD_ONLY, 17763, 20, 'modops-nexus-click.html'),
           (sr.kind, hw.MIN_WINDOWS_BUILD, boot.GAME_GIB, oc.OWNER_CLICK_PAGE))
        ok_pc = _jl('{"arm64":false,"build":26100,"ram_gib":64,"on_battery":false,"gpu":{"vram_bytes":17179869184,"vendor_id":4318,"device_id":9860,"description":"RTX"},"display":{"width":2560,"height":1440,"refresh_hz":144},"drives":[{"drive":"D:","free_gib":500,"ssd":true}]}')
        scfg = _rj('config/modlist-catalog.json')['scale']
        at('force-killing' in readme.lower() and sr is not None
           and any(isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id == 'stop_llm_servers'
                   and any(kw.arg == 'spare_refusing' and isinstance(kw.value, ast.Constant) and kw.value.value is True for kw in c.keywords) for c in ast.walk(gp))
           and '%LOCALAPPDATA%\\Programs\\DragonBreak' in changelog and all(t in cs_txt['Service.cs'] for t in ('LocalApplicationData', '"Programs"', '"DragonBreak"'))
           and hw.plan_pc(ok_pc, scale_cfg=scfg)['refuse'] is None
           and 'arm' in str(hw.plan_pc({**ok_pc, 'arm64': True}, scale_cfg=scfg)['refuse'] or '').lower()
           and str(hw.MIN_WINDOWS_BUILD - 1) in str(hw.plan_pc({**ok_pc, 'build': hw.MIN_WINDOWS_BUILD - 1}, scale_cfg=scfg)['refuse'] or '')
           and all(t in readme for t in _jl('["1809","ARM","20 GB","VERIFY_PASS","--dry-run","saves-"]'))
           and all(t in t_txt['modops.py'] for t in _jl('["\\"VERIFY_PASS\\"","def go_dry_run(","saves-","modops-nexus-click.html"]'))
           and all(t in t_txt['modops_models.py'] for t in _jl('["_CLAUDE_LOCK","read-only","mcpServers: {}","def agy_isolation_canary("]'))
           and 'modops-nexus-click' in scale_doc)
        elocks, bcli = {'--no-tools', '--available-tools=', '--pure', '--tools='}, {'claude-cli', 'codex-cli', 'agy', 'omp'}
        for hn, cfg in _rj('config/model-presets.json')['harnesses'].items():
            av = cfg.get('argv')
            if hn in bcli and av is None: continue
            at(isinstance(av, list) and bool(av), hn)
            el = any(isinstance(p := (json.loads(re.sub(r'\{[a-z_]+\}', '{}', ev)) if isinstance(ev, str) else ev), dict) and p.get('tools') == {'*': False}
                     for ev in (cfg.get('env') or {}).values() if not isinstance(ev, str) or ev.lstrip().startswith('{'))
            at(el or any(a in elocks for a in av) or any(av[i:i + 2] == ['--tools', ''] for i in range(len(av) - 1)), hn)
            af(any(av[i] == '--tools' and (i + 1 >= len(av) or av[i + 1] != '') for i in range(len(av)))
               or any(a.startswith(('--tools=', '--available-tools=')) and a.split('=', 1)[1] != '' for a in av), hn)
        tp_low = tp.lower()
        for dep in _rj('tools/qa_coc/vcpkg.json')['dependencies']:
            ain((dep if isinstance(dep, str) else dep['name']).lower(), tp_low)
        at((cm := re.search(r'CommonLibSSE-NG\s+v(\d+\.\d+\.\d+)', _read('tools/qa_coc/CMakeLists.txt'))) is not None
           and 'CommonLibSSE-NG' in tp and cm.group(1) in tp)
        self.assertNotRegex(_read('tools/qa_coc/build.ps1'), r'(?i)SkyrimSE\.exe|skse64_loader\.exe')
        ex_doc = _rj('config/local-settings.example.json')
        ex_notes, srcs = ex_doc['_notes'], list(t_txt.values()) + list(cs_txt.values())
        ae(22, len(ex_notes))
        at(all(any(k == tk or k.startswith(tk + '.') for k in ex_notes) for tk in ex_doc if tk != '_notes'))
        has_tok = lambda s, t: f'"{t}"' in s or f"'{t}'" in s
        for k in ex_notes:
            if k == 'about': continue
            p, _, lf = k.partition('.')
            at(any(has_tok(s, k) or (lf and has_tok(s, p) and has_tok(s, lf)) for s in srcs), k)
        bg, wo = {'windll', 'oledll', 'cdll'}, {'WinDLL', 'OleDLL'}
        bad_abi = lambda nm, sym: sym in bg or (nm != 'modops_win32.py' and sym in wo)
        ae([], [(nm, n.lineno, sym) for nm, tr in t_ast.items() for n in ast.walk(tr) for sym in (
            ([n.attr] if isinstance(n, ast.Attribute) else [n.id] if isinstance(n, ast.Name) else [a.name for a in n.names] if isinstance(n, ast.ImportFrom)
             else [n.args[1].value] if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == 'getattr'
             and len(n.args) >= 2 and isinstance(n.args[1], ast.Constant) and isinstance(n.args[1].value, str) else [])) if bad_abi(nm, sym)])
        ma = {'mo2_root', 'mods_dir', 'profiles_dir', 'profile_dir', 'downloads_dir', 'overwrite_dir'}
        mref = lambda e, t: any((isinstance(s, ast.Name) and (s.id in ma or s.id in t)) or (isinstance(s, ast.Attribute) and s.attr in ma)
                                or (isinstance(s, ast.Constant) and s.value in ma) for s in ast.walk(e))
        def scan(stmts, inh):
            t = set(inh)
            def wt(body):
                for st in body:
                    if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)): continue
                    if isinstance(st, ast.Assign) and mref(st.value, t):
                        t.update(nm for tg in st.targets for nm, _ in _target_names(tg))
                    elif isinstance(st, ast.AnnAssign) and st.value is not None and mref(st.value, t):
                        t.update(nm for nm, _ in _target_names(st.target))
                    for sub in ast.walk(st):
                        if isinstance(sub, ast.NamedExpr) and mref(sub.value, t): t.update(nm for nm, _ in _target_names(sub.target))
                    for ch in ast.iter_child_nodes(st):
                        if isinstance(ch, ast.stmt): wt([ch])
            wt(stmts); wt(stmts)
            hits = []
            for st in stmts:
                if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)): hits.extend(scan(st.body, t - _arg_names(st.args))); continue
                if isinstance(st, ast.ClassDef): hits.extend(scan(st.body, t)); continue
                for n in ast.walk(st):
                    if isinstance(n, ast.Call):
                        fn = n.func
                        ia, in_ = isinstance(fn, ast.Attribute) and fn.attr in ('resolve', 'realpath'), isinstance(fn, ast.Name) and fn.id == 'realpath'
                        if (ia or in_) and any(mref(e, t) for e in [*n.args, *(k.value for k in n.keywords), *([fn.value] if ia else [])]):
                            hits.append(n.lineno)
            return hits
        ae([], [(nm, ln) for nm, tr in t_ast.items() for ln in scan(tr.body, set())])

class NexusHashBehaviorTests(fixture.FakeMO2, unittest.TestCase):
    def test_resolve_nexus_rejects_unverified_archive_and_writes_click_page(self):
        row = self.entry('VerifyHashMod', kind='nexus', modid=9201, fileid=9202, archive='verify-hash.zip', plugins=['VH.esp'])
        (self.ctx.downloads / 'verify-hash.zip').write_bytes(b'tampered-bytes')
        with mock.patch.dict(os.environ, {'DBW_NO_OPEN_PAGES': '1'}), po(fixture.modops, 'nexus_hash_batch', {}), self.assertRaises(fixture.modops.ModopsError):
            fixture.modops.resolve_nexus(self.ctx, [row], wait_seconds=0, write_page=True)
        ae(({}, True), (self.ctx.verified_nexus_md5, (self.ctx.downloads / 'modops-nexus-click.html').is_file()))
