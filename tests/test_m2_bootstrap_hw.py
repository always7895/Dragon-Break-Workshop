import ast, base64, contextlib, ctypes, hashlib, json, os, random, re, shutil, subprocess, sys
import tempfile, threading, time, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import CHILD_LIMIT, ROOT, TOOLS, pn, po, put, rbytes, rjson, rtxt, wjson, md, ae, af, ain, at
import fixture
import modops_audio as au, modops_elevate as el, modops_hardware as hw
from modops_shared import gv, lmap, mk, sub2

def _puts(b, m):
    for k, v in m.items():
        put(b / k, v)
_f0 = el.ElevationError
_f1 = el.exclusion_state
_f2 = el.console_interactive
_f3 = re.compile
_f4 = hw.select_primary_gpu
_f5 = au.probe_default_audio_format
_f6 = el.NativeHost
_f7 = el.ELEVATED_CHECKS
_f8 = el.check_root
_f9 = el.build_task
_f10 = hw.probe_hdr_display
_f11 = el.pagefile_plan
_f12 = hw.ccd_row
_f13 = hashlib.sha256
_f14 = el.elevated_args
_f15 = el.pagefile_target
_f16 = hw.auto_hdr_policy
_f17 = hw.read_autohdr
_f18 = hw.query_dxgi_vram_usage

def _bx(s):

    def f(x):
        if isinstance(x, str):
            return x[2:].encode('latin-1') if x.startswith('\x01B') else x
        if isinstance(x, list):
            return tuple(map(f, x[1:])) if x and x[0] == '\x01T' else [*map(f, x)]
        return {k: f(v) for k, v in x.items()} if isinstance(x, dict) else x
    return f(_jl(s))
_PD = mock.patch.dict
_jd = json.dumps
_MP = mock.patch
_jl = json.loads

def _jt(s):
    return tuple(_jl(s))

def _eq(*a):
    ae(a[:(n := (len(a) // 2))], a[n:])
LANE = ROOT.parent
PS1 = TOOLS / 'bootstrap-elevated.ps1'
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)

class FakeHost:

    def __init__(self, **states):
        self.states = {c: 'COMPLIANT' for c in _f7} | states
        self.reparse, self.fixed, self.tty = (set(), True, True)

    def __getattr__(self, name):
        if name in _f7:
            return lambda: self.states[name]
        raise AttributeError(name)

    def drive_fixed(self, s):
        return self.fixed

    def is_reparse(self, p):
        return str(p) in self.reparse

    def interactive(self):
        return self.tty

    def pagefile_plan(self):
        return (self.states['pagefile'], ['C:\\pagefile.sys 16384 32768'])

class Win11Host(_f6):

    def __init__(self, bootstrap, extra=None):
        super().__init__(bootstrap)
        self.extra, self.tty = ({} if extra is None else extra, True)

    def __getattribute__(self, name):
        if name in _f7 and name != 'defender_exclusions':
            extra = object.__getattribute__(self, 'extra')
            return lambda: extra.get(name, 'COMPLIANT')
        return object.__getattribute__(self, name)

    def interactive(self):
        return self.tty

def defender_pick_cases(case, pick):
    import _winapi
    case.plat, case.fallback = plat, fallback = (case.root / 'Platform', case.root / 'Windows Defender/MpCmdRun.exe')
    for name in _jl('["4.18.9.0","4.18.26090.9-0","4.18.26100.4-0","4.18.26100.4-1","4.18.26100.4-evil","4.18.30000.1.1"]'):
        md(plat / name)
        put(plat / name / 'MpCmdRun.exe', b'MZ')
    for link in ('4.18.99999.1-9', 'CurrentVersion'):
        _winapi.CreateJunction(str(plat / '4.18.26100.4-evil'), str(plat / link))
    fallback.parent.mkdir()
    put(fallback, b'MZ')
    for want in _jl('["4.18.26100.4-1","4.18.26100.4-0","4.18.26090.9-0","4.18.9.0"]'):
        case.assertEqual([str(plat / want / 'MpCmdRun.exe')], pick(), want)
        shutil.rmtree(plat / want)
    case.assertEqual([str(fallback)], pick())
    case.fallback = case.root / 'missing.exe'
    case.assertEqual([], pick())

class PsSession:
    LOOP = '$n = 0\nwhile ((Test-Path -LiteralPath $env:DBW_PS) -and (Get-Process -Id $env:DBW_PARENT -ErrorAction SilentlyContinue)) {\n    $f = "$env:DBW_PS\\$n.ps1"\n    if (-not (Test-Path -LiteralPath $f)) { Start-Sleep -Milliseconds 20; continue }\n    $global:LASTEXITCODE = 0\n    $out = @(try { & $f 2>&1 } catch { "THROWN $_" }) + "$LASTEXITCODE"\n    [IO.File]::WriteAllLines("$f.tmp", [string[]]$out)\n    [IO.File]::Move("$f.tmp", "$f.out")\n    $n++\n}'
    folder = None
    calls = 0

    @classmethod
    def run(cls, text, **env):
        if cls.folder is None:
            cls.folder, cls.calls = (Path(tempfile.mkdtemp(prefix='dbw-ps-')), 0)
            unittest.addModuleCleanup(cls.close)
            cls.proc = subprocess.Popen(['powershell.exe', '-NoLogo', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-Command', cls.LOOP],
                stdin=subprocess.DEVNULL, creationflags=NO_WINDOW, env={**os.environ, 'DBW_PS': str(cls.folder), 'DBW_PARENT': str(os.getpid())})
        script = cls.folder / f'{cls.calls}.ps1'
        end = time.monotonic() + CHILD_LIMIT
        cls.calls += 1
        (new := script.with_suffix('.new')).write_text(''.join(("$env:%s = '%s'\n" % (k, v.replace("'", "''")) for k, v in env.items())) + text + '\n',
            encoding='utf-8-sig')
        os.replace(new, script)
        while not (out := Path(f'{script}.out')).is_file() and cls.proc.poll() is None and (time.monotonic() < end):
            time.sleep(0.02)
        while True:
            try:
                lines = [line.strip() for line in out.read_text('utf-8').splitlines() if line.strip()]
            except PermissionError:
                if time.monotonic() >= end:
                    raise
                time.sleep(0.05)
            else:
                return (int(lines[-1]), lines[:-1])

    @classmethod
    def close(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)
        cls.folder = cls.proc.wait(CHILD_LIMIT) and None

class ScratchCase(unittest.TestCase):

    @staticmethod
    def _clean_scratch():
        with contextlib.suppress(OSError):
            (LANE / '.scratch').rmdir()

    def setUp(self):
        el._LATCH.clear()
        md(LANE / '.scratch')
        self.root = Path(tempfile.mkdtemp(dir=LANE / '.scratch'))
        self.addCleanup(self._clean_scratch)
        self.addCleanup(shutil.rmtree, self.root, True)
        self.addCleanup(el._LATCH.clear)
        for d in _jl('["proj/config","game","mo2","backup","proj/.bootstrap/downloads"]'):
            md(self.root / d)
        r = {k: str(self.root / v) for k,
            v in _bx('["\\u0001T",["\\u0001T","game_root","game"],["\\u0001T","mo2_root","mo2"],["\\u0001T","backup_dir","backup"]]')}
        wjson(self.root / 'proj/config/local-settings.json', r)
        self.b = SimpleNamespace(project_root=str(self.root / 'proj'), cache_root=None, installers={}, **r)

    def receipt(self):
        return rjson(self.root / 'proj/.bootstrap/elevation-receipt.json')

class PlanProperties(unittest.TestCase):

    def test_single_prompt_and_idempotence(self):
        rng = random.Random(20261204)
        for combo in (tuple((rng.choice(el.STATES) for _ in _f7)) for _ in range(20000)):
            state = dict(zip(_f7, combo))
            at(([c for c in _f7 if state[c] == 'MISSING'], 1 if (plan := el.plan_actions(state)) else 0) == (plan, el.prompt_count(plan))
                and set(plan) <= el.ALLOWED_ACTIONS)
            ae([], el.plan_actions({**state, **{c: rng.choice(('COMPLIANT', 'SETTLED')) for c in plan}}))

    def test_pagefile_target_formula(self):
        for ram in range(2048, 262145, 1024):
            init, top = _f15(ram)
            at(init % 1024 == 0 and top % 1024 == 0, ram)
            at(4096 <= init <= top and top >= 20480 and (ram + top >= 49152), ram)
        _eq((20480, 40960), (16384, 32768), (10240, 20480), _f15(8192), _f15(16384), _f15(65536))

    def test_pagefile_plan_never_shrinks_and_keeps_other_drives(self):
        rng = random.Random(20261204)
        for _ in range(250):
            ram = rng.randrange(4096, 65536, 1024)
            cur = [rng.randrange(1024, 8192), rng.randrange(8192, 16384)]
            state, rows = _f11([(other := f'E:\\pagefile.sys {rng.randrange(1024, 4096)} 4096'), f'C:\\pagefile.sys {cur[0]} {cur[1]}'], ram, 10 ** 6)
            if state == 'COMPLIANT':
                at(4096 + cur[1] >= _f15(ram)[1])
                continue
            _eq('MISSING', other, state, rows[0])
            at((new := lmap(int, rows[1].split()[1:]))[0] >= cur[0] and new[1] >= cur[1] and (new[0] <= new[1]))

    def test_pagefile_plan_states(self):
        _eq(('UNVERIFIED', None), 'COMPLIANT', 'COMPLIANT', 'SETTLED', 'MISSING', _f11(None, 16384, 10 ** 6), _f11(['?:\\pagefile.sys'], 8192, 0)[0],
            _f11(['C:\\pagefile.sys 0 0'], 8192, 0)[0], _f11(['C:\\pagefile.sys 1024 2048'], 8192, 20000)[0], _f11([], 8192, 10 ** 6)[0])

class RootContainment(ScratchCase):

    def test_bad_roots_rejected_before_any_prompt(self):
        host = FakeHost()
        for path in ['relative\\x', '\\\\server\\share\\x', '\\\\?\\C:\\x', 'C:\\', 'C:\\Program Files\\x', 'C:\\ProgramData\\x',
            os.environ.get('TEMP', 'C:\\Windows\\Temp') + '\\x', 'C:\\Users', os.environ['USERPROFILE'], 'C:\\a*b', 'C:\\%TEMP%\\x', 'C:\\a\\..\\b',
            'C:\\a\\', '', None]:
            with self.assertRaises(_f0, msg=path) as cm:
                _f8(path, host=host)
            ae(20, cm.exception.code)
        _v0 = self.b.game_root
        ae(_v0, _f8(_v0, host=host))
        host.reparse.add(str(Path(_v0).parent))
        self.assertRaises(_f0, _f8, _v0, host=host)
        host.reparse.clear()
        host.fixed = False
        self.assertRaises(_f0, _f8, _v0, host=host)
        with _MP.dict(os.environ, {'USERPROFILE': 'C:\\Windows\\ServiceProfiles\\NetworkService'}):
            with self.assertRaises(_f0) as cm:
                _f8('C:\\Users', host=host)
            ae(20, cm.exception.code)

    def test_native_host_accepts_lane_scratch(self):
        ae(self.b.mo2_root, _f8(self.b.mo2_root))

    def test_installer_pin_mismatch_is_exit_21_with_zero_launches(self):
        put((exe := (self.root / 'proj/.bootstrap/downloads/vc_redist.x64.exe')), b'MZ installer')
        good = _f13(rbytes(exe)).hexdigest()
        calls = []
        for sha, name in ((good[:-1] + ('0' if good[-1] != '0' else '1'), exe.name), (good, 'other.exe')):
            self.b.installers = {'vcredist': {'path': str(exe), 'sha256': sha, 'filename': name}}
            _eq('FAILED', 21, (rec := el.run(self.b, host=FakeHost(vcredist='MISSING'), launcher=lambda *a: calls.append(a)))['status'], rec['exit_code'])
        ae([], calls)
        self.b.installers = {'vcredist': {'path': str(exe), 'sha256': good, 'filename': exe.name}}
        task = _f9(self.b, ['vcredist', 'pagefile'], FakeHost())
        at([mk('check path sha256 filename', 'vcredist', str(exe), good, exe.name)] == task['installers'] and (not {'stage_dir', 'stage_root'} & set(task)))

class RunFlow(ScratchCase):

    def test_compliant_or_unattended_never_prompts(self):
        calls = []
        rec = el.run(self.b, host=FakeHost(pagefile='SETTLED', wer='NOT_APPLICABLE'), launcher=lambda *a: calls.append(a))
        ae(('ALREADY_COMPLIANT', 0), gv(rec, 'status uac_prompts'))
        host = FakeHost(long_paths='MISSING')
        host.tty = False
        rec = el.run(self.b, host=host, launcher=lambda *a: calls.append(a))
        _eq(_jt('["ELEVATION_REQUIRED_NONINTERACTIVE",0,22]'), [], 'ELEVATION_REQUIRED_NONINTERACTIVE', gv(rec, 'status uac_prompts exit_code'), calls,
            self.receipt()['status'])

    def launch_with(self, host, steps, code=0, run_id=None, after=None):

        def launcher(ps1, task_path, sha):
            ae(_f13(rbytes(Path(task_path))).hexdigest(), sha)
            task = rjson(Path(task_path))
            res = mk('schema run_id steps reboot_reasons', el.RESULT_SCHEMA, run_id or task['run_id'], steps, [])
            Path(task_path).with_name('result.json').write_text(_jd(res), 'utf-8')
            host.states.update(after or {})
            return code
        return el.run(self.b, host=host, launcher=launcher)

    def test_spoofed_applied_without_postcondition_is_downgraded(self):
        _eq('APPLIED', 'FAILED_POSTCONDITION', ('PARTIAL', 1), sub2((rec := self.launch_with(FakeHost(long_paths='MISSING', wer='MISSING'),
            _jl('{"long_paths":{"status":"APPLIED"},"wer":{"status":"APPLIED"}}'), after={'long_paths': 'COMPLIANT'})), 'actions', 'long_paths')['status'],
            sub2(rec, 'actions', 'wer')['status'], gv(rec, 'status uac_prompts'))
        run_dir = Path(rec['rollback_file']).parent
        ae(['rollback.json'], sorted((p.name for p in run_dir.iterdir())))

    def test_result_from_another_run_is_ignored_and_declined_maps(self):
        ae(_jt('["NOT_RUN","DECLINED","REBOOT_REQUIRED","FAILED_TIMEOUT"]'), (sub2(self.launch_with(FakeHost(long_paths='MISSING'),
            {'long_paths': {'status': 'APPLIED'}}, run_id='0' * 32), 'actions', 'long_paths')['status'],
            self.launch_with(FakeHost(wer='MISSING'), {}, code=22)['status'], self.launch_with(FakeHost(wer='MISSING'), {}, code=10)['status'],
            self.launch_with(FakeHost(wer='MISSING'), {}, code=el.EXIT_TIMEOUT)['status']))

    def test_second_prompt_refused_by_latch(self):
        el._LATCH.append('first')
        with self.assertRaises(_f0) as cm:
            el._shell_execute(Path('C:\\x\\vc_redist.x64.exe'), '/install /quiet /norestart')
        ae(22, cm.exception.code)

    def test_unpinned_installers_are_skipped_not_fatal(self):
        seen = []
        host = FakeHost(directx='MISSING', long_paths='MISSING')

        def launcher(ps1, task_path, sha):
            task = rjson(Path(task_path))
            seen.append(gv(task, 'actions installers'))
            res = {'schema': el.RESULT_SCHEMA, 'run_id': task['run_id'], 'steps': {'long_paths': {'status': 'APPLIED'}}}
            Path(task_path).with_name('result.json').write_text(_jd(res), 'utf-8')
            host.states['long_paths'] = 'COMPLIANT'
            return 0
        rec = el.run(self.b, host=host, launcher=launcher)
        _eq(_bx('[["\\u0001T",["long_paths"],[]]]'), _jt('["PARTIAL",1,"OWNER_PIN_REQUIRED","APPLIED"]'), 'COMPLIANT', seen,
            (*gv(rec, 'status uac_prompts'), sub2(rec, 'actions', 'directx')['status'], sub2(rec, 'actions', 'long_paths')['status']),
            sub2(rec, 'state', 'long_paths'))
        calls = []
        rec = el.run(self.b, host=FakeHost(vcredist='MISSING', directx='MISSING'), launcher=lambda *a: calls.append(a))
        _eq(_jt('["OWNER_PIN_REQUIRED",21,0,[]]'), _jl('{"vcredist":{"status":"OWNER_PIN_REQUIRED"},"directx":{"status":"OWNER_PIN_REQUIRED"}}'),
            (*gv(rec, 'status exit_code uac_prompts'), calls), rec['actions'])
        with self.assertRaises(KeyError):
            _f9(self.b, ['vcredist'], FakeHost())

    def test_unreadable_defender_trusts_this_runs_result(self):

        def defender(stdout):
            return pn(el.subprocess, 'run', lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout, ''))

        def launcher(ps1, task_path, sha):
            task = rjson(Path(task_path))
            res = {'schema': el.RESULT_SCHEMA, 'run_id': task['run_id'], 'steps': {c: {'status': 'APPLIED'} for c in task['actions']}}
            Path(task_path).with_name('result.json').write_text(_jd(res), 'utf-8')
            host.extra.update({c: 'COMPLIANT' for c in task['actions'] if c != 'defender_exclusions'})
            return 0
        _v0 = self.b
        host = Win11Host(_v0)
        with defender('MODE=Normal|True\nN/A: Must be an administrator to view exclusions\n'):
            ae(_jt('["PROVISIONED","APPLIED","COMPLIANT",null]'), ((rec1 := el.run(_v0, host=host, launcher=launcher))['status'],
                sub2(rec1, 'actions', 'defender_exclusions')['status'], sub2(rec1, 'state', 'defender_exclusions'), host._pending_receipt))
            _eq(('ALREADY_COMPLIANT', 0, rec1['rollback_file'], 'APPLIED'), ('ALREADY_COMPLIANT', 0, *gv(rec1, 'rollback_file exclusion_roots'), 'APPLIED'),
                ((rec2 := el.run(_v0, host=host, launcher=launcher))['status'], *gv(rec2, 'uac_prompts rollback_file'),
                sub2(rec2, 'actions', 'defender_exclusions')['status']), ((rec3 := el.run(_v0, host=host, launcher=launcher))['status'],
                *gv(rec3, 'uac_prompts rollback_file exclusion_roots'), sub2(rec3, 'actions', 'defender_exclusions')['status']))
        (self.root / 'proj/.bootstrap/elevation-receipt.json').unlink()
        with defender('MODE=Normal|True\nC:\\Elsewhere\n'):
            rec = el.run(_v0, host=Win11Host(_v0), launcher=launcher)
        ae(_jt('["PARTIAL","FAILED_POSTCONDITION","MISSING"]'), (rec['status'], sub2(rec, 'actions', 'defender_exclusions')['status'],
            sub2(rec, 'state', 'defender_exclusions')))

    def test_win11_defender_and_rollback_survive_early_returns_and_partial_followup(self):
        extra = {'directx': 'MISSING'}
        prompts = []
        outcome = [0]
        _v0 = self.b
        host = Win11Host(_v0, extra)

        def launcher(ps1, task_path, sha):
            task = rjson(Path(task_path))
            prompts.append(task['actions'])
            code = outcome[0]
            if code in {0, 10, 21, 23, 24}:
                Path(task_path).with_name('rollback.json').write_text('{"schema":"dragonbreak.elevation-rollback.v1"}', 'utf-8')
            steps = {c: {'status': 'APPLIED'} for c in task['actions']} if code in {0, 10} else {}
            Path(task_path).with_name('result.json').write_text(_jd({'schema': el.RESULT_SCHEMA, 'run_id': task['run_id'], 'steps': steps}), 'utf-8')
            if code in {0, 10}:
                extra.update({c: 'COMPLIANT' for c in task['actions'] if c != 'defender_exclusions'})
            return code
        with pn(el.subprocess, 'run', lambda *a, **k: subprocess.CompletedProcess(a, 0, 'MODE=Normal|True\nN/A\n', '')):
            ae(_jt('["PARTIAL","APPLIED","OWNER_PIN_REQUIRED"]'), ((r1 := el.run(_v0, host=host, launcher=launcher))['status'],
                sub2(r1, 'actions', 'defender_exclusions')['status'], sub2(r1, 'actions', 'directx')['status']))
            _eq('OWNER_PIN_REQUIRED', r1['rollback_file'], 'APPLIED', (r_unpinned := el.run(_v0, host=host, launcher=launcher))['status'],
                r_unpinned['rollback_file'], sub2(r_unpinned, 'actions', 'defender_exclusions')['status'])
            host.tty = False
            _eq('ELEVATION_REQUIRED_NONINTERACTIVE', r1['rollback_file'], 'APPLIED', (r_nonint := el.run(_v0, host=host, launcher=launcher))['status'],
                r_nonint['rollback_file'], sub2(r_nonint, 'actions', 'defender_exclusions')['status'])
            host.tty = True
            put((exe := (self.root / 'proj/.bootstrap/downloads/directx.exe')), b'MZ')
            _v0.installers = {'directx': {'path': str(exe), 'sha256': _f13(b'MZ').hexdigest(), 'filename': exe.name}}
            for fail_code in _jl('[22,21,23,24]'):
                outcome[0] = fail_code
                ae((r1['rollback_file'], 'APPLIED'), ((rf := el.run(_v0, host=host, launcher=launcher))['rollback_file'],
                    sub2(rf, 'actions', 'defender_exclusions')['status']), fail_code)
            outcome[0] = 0
            _eq('PROVISIONED', 'COMPLIANT', 'APPLIED', r1['rollback_file'], ['defender_exclusions'], ['directx'],
                (r2 := el.run(_v0, host=host, launcher=launcher))['status'], sub2(r2, 'state', 'defender_exclusions'),
                sub2(r2, 'actions', 'defender_exclusions')['status'], r2['rollback_file'], prompts[0], prompts[-1])
            ae(('ALREADY_COMPLIANT', 0, r1['rollback_file']), ((r3 := el.run(_v0, host=host, launcher=launcher))['status'],
                *gv(r3, 'uac_prompts rollback_file')))

    def test_corrupt_receipt_never_crashes_or_carries_rootless_defender(self):
        na = ['MODE=Normal|True', 'N/A: Must be an administrator to view exclusions']
        _v0 = self.b
        for bad in _jt('[[],"corrupt",{"exclusion_roots":123,"actions":{"defender_exclusions":{"status":"APPLIED"}}},{"exclusion_roots":[123],"actions":{"defend'
            'er_exclusions":{"status":"APPLIED"}}},{"exclusion_roots":null,"actions":{"defender_exclusions":{"status":"APPLIED"}}},{"exclusion_roots"'
            ':[],"actions":{"defender_exclusions":{"status":"APPLIED"}}}]'):
            ae('MISSING', _f1(na, [_v0.game_root, _v0.mo2_root], bad), bad)
            af('defender_exclusions' in el._carry_prior(_jl('{"status":"ALREADY_COMPLIANT","actions":{}}'), bad)['actions'], bad)
        rp = self.root / 'proj/.bootstrap/elevation-receipt.json'
        for raw_bad in (b'[]', b'{"exclusion_roots": 123, "actions": {"defender_exclusions": {"status": "APPLIED"}}, "rollback_file": ""}'):
            put(rp, raw_bad)
            with pn(el.subprocess, 'run', lambda *a, **k: subprocess.CompletedProcess(a, 0, 'MODE=Normal|True\nN/A\n', '')):
                host = FakeHost(long_paths='COMPLIANT')
                host.tty = False
                host.defender_exclusions = _f6(_v0).defender_exclusions
                ae('MISSING', el.probe(_v0, host=host)['defender_exclusions'])
                at('rollback_file' not in (rec := el.run(_v0, host=host, launcher=lambda *a: 22)) and 'exclusion_roots' not in rec
                    and ('defender_exclusions' not in rec['actions']))

class DefenderAndScan(unittest.TestCase):

    def test_exclusion_state(self):
        roots = ['E:\\Game', 'E:\\MO2']
        _eq(_jt('["COMPLIANT","MISSING","NOT_APPLICABLE","UNVERIFIED"]'), _jt('["COMPLIANT","SETTLED","MISSING","MISSING"]'),
            (_f1(_jl('["MODE=Normal|True","E:\\\\Game","E:\\\\"]'), roots, None), _f1(['MODE=Normal|True', 'E:\\Game'], roots, None),
            _f1(['MODE=Passive|True'], roots, None), _f1([], roots, None)), (_f1((na := ['MODE=Normal|True',
            'N/A: Must be an administrator to view exclusions']), roots, (last := (lambda s,
            r=roots: {'exclusion_roots': r, 'actions': {'defender_exclusions': {'status': s}}}))('APPLIED')), _f1(na, roots, last('BLOCKED_BY_POLICY')),
            _f1(na, roots, last('APPLIED', ['E:\\Other'])), _f1(na, roots, None)))

class StaticScope(unittest.TestCase):
    BANS = _f3('Invoke-Expression|\\biex\\b|ScriptBlock\\]::Create|Add-Type|-EncodedCommand|Restart-Computer|Stop-Computer|\\bshutdown(\\.exe)?\\b|-Exclusio'
        'n(Process|Extension|IpAddress)|Disable(RealtimeMonitoring|BehaviorMonitoring|IOAVProtection|ScriptScanning|IntrusionPreventionSystem|Archive'
        'Scanning)', re.I)
    KEYS = {'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Session Manager\\Memory Management', 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\FileSystem',
        'HKLM:\\SOFTWARE\\Microsoft\\Windows\\Windows Error Reporting',
        'HKLM:\\SOFTWARE\\Microsoft\\Windows\\Windows Error Reporting\\LocalDumps\\SkyrimSE.exe',
        'HKLM:\\SOFTWARE\\WOW6432Node\\Bethesda Softworks\\Skyrim Special Edition'}
    GLOBAL = _f3('winreg\\.(SetValue|SetValueEx|CreateKey|CreateKeyEx|DeleteKey|DeleteKeyEx|DeleteValue)\\b|Set-MpPreference|Add-MpPreference|MpCmdRun|New-Loc'
        'alUser|\\bnet\\s+(user|localgroup)\\b|\\breg(\\.exe)?\\s+(add|delete|import)\\b|CreateSubKey|DeleteSubKey|Registry\\.SetValue|(Set|New|Remov'
        'e)-ItemProperty|LongPathsEnabled|\\bfsutil(\\.exe)?[\\"\',\\s]+(behavior[\\"\',\\s]+set|8dot3name[\\"\',\\s]+(set|strip))\\b|\\bpowercfg(\\.'
        'exe)?[\\"\',\\s]+[/-](setactive|duplicatescheme|delete)\\b', re.I)
    EXEMPT = mk('modops_selfupdate.py bootstrap-elevated.ps1 modops_elevate.py modops_bootstrap.py modops_hardware.py', _f3('MpCmdRun'),
        _f3('\\b(Set|New|Remove)-ItemProperty\\b|\\bAdd-MpPreference\\b|MpCmdRun|LongPathsEnabled|\\bfsutil(\\.exe)?[\\"\',\\s]+(behavior[\\"\',\\s]+set|8dot3name[\\"\',\\s]+(set|strip))\\b', re.I), _f3('LongPathsEnabled'), _f3('LongPathsEnabled|winreg\\.(CreateKeyEx|SetValueEx)\\b'), _f3('winreg\\.(CreateKeyEx|SetValueEx|DeleteValue)\\b|\\bfsutil(\\.exe)?[\\"\',\\s]+(behavior[\\"\',\\s]+set|8dot3name[\\"\',\\s]+(set|strip))\\b'
        '|\\bpowercfg(\\.exe)?[\\"\',\\s]+[/-](setactive|duplicatescheme|delete)\\b', re.I))

    def test_helper_scope(self):
        text = (raw := rbytes(PS1)).decode('utf-8-sig')
        lines = text.splitlines()
        at((raw.startswith(b'\xef\xbb\xbf') and b'\r' not in raw and (b';' not in raw))
            and [] == [n for n, l in enumerate(lines, 1) if self.BANS.search(l)] and (set(re.findall('HK[A-Z]{2,4}:\\\\[^\'\\"\\n]+', text)) <= self.KEYS))
        for l in lines:
            if re.search('(?i)\\b(Set|New|Remove)-ItemProperty\\b', l):
                self.assertRegex(l, '-LiteralPath \\$Key(Memory|FileSystem|Wer|WerDumps|Bethesda)\\b')
            if re.search('(?i)\\b(Add|Remove)-MpPreference\\b', l):
                self.assertRegex(l, '(?i)-(ExclusionPath|ControlledFolderAccessAllowedApplications) \\$')
        first = min((n for n, l in enumerate(lines) if re.search('(?i)\\b(Set|New)-ItemProperty\\b|\\bAdd-MpPreference\\b|\\bStart-Process\\b', l)))
        at(max((n for n, l in enumerate(lines) if '$ValidateOnly' in l and 'exit' in l)) < first)
        files = sorted(TOOLS.glob('*.py')) + [PS1]
        strip = lambda p, l: self.EXEMPT[p.name].sub('', l) if p.name in self.EXEMPT else l
        _eq([], ['modops_elevate.py'], [f'{p.name}:{n}' for p in files for n, l in enumerate(p.read_text('utf-8-sig').splitlines(),
            1) if self.GLOBAL.search(strip(p, l))], [p.name for p in sorted(TOOLS.glob('*.py')) if '"runas"' in rtxt(p)])
        self.assertNotRegex(rtxt(TOOLS / 'modops_bootstrap.py'), 'winreg\\.(Create|Set|Delete)')
        hw_tree = ast.parse(rtxt(TOOLS / 'modops_hardware.py'))
        is_w = lambda c: isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and isinstance(c.func.value,
            ast.Name) and (c.func.value.id == 'winreg') and (c.func.attr in {'CreateKeyEx', 'SetValueEx', 'DeleteValue'})
        inside = {id(c) for f in ast.walk(hw_tree) if isinstance(f, ast.FunctionDef) and f.name == '_reg_write' for c in ast.walk(f)}
        at(inside)
        _eq([], {hw.OS_REGISTRY[k][:3] for k in _jt('["game_mode","game_dvr","mpo"]')},
            [c.lineno for c in ast.walk(hw_tree) if is_w(c) and id(c) not in inside], hw.OS_REG_WRITABLE)

@unittest.skipUnless(os.name == 'nt' and shutil.which('powershell.exe'), 'Windows PowerShell 5.1 only')
class Ps1ValidateOnly(ScratchCase):

    def ps1(self, task, sha=None):
        run_dir = self.root / 'proj/.bootstrap/elevate' / task['run_id']
        md(run_dir)
        data = _jd(task).encode()
        _puts(run_dir, {'task.json': data, 'result.json': b''})
        code, _ = PsSession.run('& $env:PS1 -TaskFile $env:T -TaskSha256 $env:H -ValidateOnly\nexit $LASTEXITCODE', PS1=str(PS1),
            T=str(run_dir / 'task.json'), H=sha or _f13(data).hexdigest())
        res = _jl((run_dir / 'result.json').read_text('utf-8-sig') or '{}')
        return (code, res.get('reason'))

    def test_validation_vectors_exit_20_before_mutation(self):
        _s0 = self.ps1
        ae((0, 'VALIDATED'), _s0((task := _f9(self.b, ['long_paths', 'wer'], FakeHost()))))
        for left in _jl('["downloads","profiles","tools"]'):
            (self.root / 'mo2' / left).mkdir()
        ae((0, 'VALIDATED'), _s0(task))
        put(self.root / 'game/SkyrimSE.exe', b'MZ')
        _eq((20, 'GAME_VERSION'), (20, 'HASH_MISMATCH'), (20, 'TASK_KEYS'), (20, 'TASK_ACTIONS'), (20, 'UNSAFE_ROOT'), (20, 'TASK_KEYS'), _s0(task),
            _s0(task, sha='0' * 64), _s0({**task, 'extra': 1}), _s0({**task, 'actions': ['wer', 'long_paths']}),
            _s0({**task, 'game_root': os.environ['ProgramFiles'] + '\\Skyrim'}), _s0({**task, 'stage_dir': str(self.root)}))

    def test_cache_check_survives_strict_mode_without_download_cache_dir(self):
        ae(2, len((lines := [l for l in PS1.read_text('utf-8-sig').splitlines() if l.lstrip().startswith(('$CfgCache =', '$CacheOk ='))])))
        for name in ('DBW-Cache', 'other'):
            (self.root / name).mkdir()
            put(self.root / name / 'dbw-cache-index.json', '{}')
        body = _jl('["Set-StrictMode -Version 2.0","$ErrorActionPreference = \'Stop\'","$Settings = $env:S | ConvertFrom-Json","$Task = [pscustomobject]@{ c'
            'ache_root = $env:C }"]') + lines + ['[string][bool]$CacheOk']

        def ok(settings, cache):
            code, out = PsSession.run('\n'.join(body), S=_jd(settings), C=str(self.root / cache))
            ae((0, 1), (code, len(out)), out)
            return out[0]
        ae(_jt('["True","False","True"]'), (ok({'game_root': 'g'}, 'DBW-Cache'), ok({'game_root': 'g'}, 'other'),
            ok({'download_cache_dir': str(self.root / 'other')}, 'other')))
PS_HELPER = '$ErrorActionPreference = \'Stop\'\n$env:PSModulePath = Join-Path $env:SystemRoot \'System32\\WindowsPowerShell\\v1.0\\Modules\'\n$e = $null\n$t = $null\n$ast = [Management.Automation.Language.Parser]::ParseFile($env:DBW_PS1, [ref]$t, [ref]$e)\n$defs = $ast.FindAll({ param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] -or ($n -is [Management.Automation.Language.AssignmentStatementAst] -and @(\'$MsSigners\', \'$MsRoots\') -contains $n.Left.Extent.Text) }, $false)\n. ([scriptblock]::Create((@($defs) | ForEach-Object { $_.Extent.Text }) -join "`n"))\n'

class ElevatedStub(unittest.TestCase):
    SRC = 'C:\\proj\\m2\\tools\\bootstrap-elevated.ps1'
    TASK = 'C:\\proj\\.bootstrap\\elevate\\r1\\task.json'

    def stub(self, src=SRC, **kw):
        args = _f14(src, 'a' * 64, self.TASK, 'b' * 64, **kw)
        head, _, blob = args.rpartition(' ')
        ae('-NoProfile -NoLogo -NonInteractive -ExecutionPolicy Bypass -EncodedCommand', head)
        return base64.b64decode(blob).decode('utf-16-le')

    def test_stub_seals_hashes_then_runs_only_the_copy(self):
        s = self.stub()
        for need in ('[Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($rng)', "$dir = Join-Path $env:SystemRoot ('Temp\\dbw-' +",
            'if (Test-Path -LiteralPath $dir) { exit 26 }', "SetSecurityDescriptorSddlForm('O:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)')",
            '[IO.Directory]::CreateDirectory($dir, $sec)', "$sids -cne 'S-1-5-18,S-1-5-32-544'", '{ $code = 27 }',
            "Copy-Item -LiteralPath 'C:\\proj\\m2\\tools\\bootstrap-elevated.ps1' -Destination $ps1", "-cne '" + 'a' * 64 + "') { $code = 25 }",
            "& $ps1 -TaskFile 'C:\\proj\\.bootstrap\\elevate\\r1\\task.json' -TaskSha256 " + 'b' * 64 + ' -SealedDir $dir', "$env:PATHEXT = '.COM;.EXE'",
            '$env:PATH = "$env:SystemRoot\\System32;', 'Remove-Item -LiteralPath $dir -Recurse -Force'):
            ain(need, s)
        for banned in _jl('["ProgramData",";;;BU",";;;CO",";;;WD",";;;AU","-File ","-Rollback","Invoke-Expression"]'):
            af(banned in s)
        self.assertNotRegex(s, '@[A-Z]+@')
        at(s.index('exit 26') < s.index('CreateDirectory') and s.index('$code = 27') < s.index('Copy-Item') and (s.index('$code = 25') < s.index('& $ps1'))
            and ('-SealedDir $dir -Rollback' in self.stub(rollback=True)))

    def test_quoting_and_input_validation(self):
        ain("-LiteralPath 'C:\\it''s\\x.ps1'", self.stub(src="C:\\it's\\x.ps1"))
        for bad in _jl('["C:\\\\a\\"b\\\\x.ps1","relative\\\\x.ps1","C:\\\\a\\r\\nb.ps1","C:\\\\%TEMP%\\\\x.ps1"]'):
            self.assertRaises(_f0, _f14, bad, 'a' * 64, self.TASK, 'b' * 64)
        for sha in ('A' * 64, 'z' * 64, 'a' * 63, 'a' * 64 + '; x'):
            self.assertRaises(_f0, _f14, self.SRC, sha, self.TASK, 'b' * 64)
            self.assertRaises(_f0, _f14, self.SRC, 'a' * 64, self.TASK, sha)

    @unittest.skipUnless(os.name == 'nt', 'Windows only')
    def test_launch_uses_system32_powershell_and_fresh_ps1_hash(self):
        exe = el.powershell_exe()
        calls = []
        at(exe.is_file())
        ae(_jt('["system32","windowspowershell","v1.0","powershell.exe"]'), tuple((x.casefold() for x in exe.parts[-4:])))
        with pn(el, '_shell_execute', lambda f, p: calls.append((f, p)) or 0):
            ae(0, el.launch_elevated(el.PS1, Path(self.TASK), 'b' * 64))
        at(exe == sub2(calls, 0, 0) and _f13(rbytes(el.PS1)).hexdigest() in base64.b64decode(sub2(calls, 0, 1).split()[-1]).decode('utf-16-le'))

class Probes(ScratchCase):

    def test_injected_probes_and_system_files(self):
        _eq('COMPLIANT', True, (h := _f6(self.b, vcredist_ok=lambda: True, interactive_hook=lambda: True)).vcredist(), h.interactive())
        (self.root / 'System32').mkdir()
        with _MP.dict(os.environ, {'SystemRoot': str(self.root)}):
            _eq('MISSING', 'MISSING', h.directx(), h.media_pack())
            for n in (*el.DIRECTX_FILES, 'mfplat.dll'):
                put(self.root / 'System32' / n, b'x')
            _eq('COMPLIANT', 'COMPLIANT', h.directx(), h.media_pack())
        at(el.vcredist_registry_ok is _f6(self.b).vc)
        self.assertIsInstance(el.vcredist_registry_ok(), bool)

    def test_test_runner_is_never_interactive(self):
        at(el.under_test_runner() and (not _f2()))
        host = FakeHost(vcredist='MISSING')
        calls = []
        host.interactive = _f6(self.b).interactive
        ae(_jt('["ELEVATION_REQUIRED_NONINTERACTIVE",22,[]]'), ((rec := el.run(self.b, host=host, launcher=lambda *a: calls.append(a)))['status'],
            rec['exit_code'], calls))
        with _MP.dict(sys.modules), _MP.dict(os.environ):
            for name in ('unittest', 'pytest'):
                sys.modules.pop(name, None)
            os.environ.pop('PYTEST_CURRENT_TEST', None)
            af(el.under_test_runner())
            os.environ['PYTEST_CURRENT_TEST'] = 'x'
            at(el.under_test_runner())

    @unittest.skipUnless(os.name == 'nt', 'Windows window stations only')
    def test_console_interactive_needs_visible_station_and_no_unattended_flags(self):

        def station(visible):

            def info(handle, index, buf, size, need):
                buf[2] = visible
                return 1
            return SimpleNamespace(GetProcessWindowStation=lambda: 7, GetUserObjectInformationW=info)
        tty = SimpleNamespace(isatty=lambda: True)
        clean = {k: v for k, v in os.environ.items() if k.upper() not in {'CI', 'GITHUB_ACTIONS', 'DBW_UNATTENDED'}}
        with po(el, 'under_test_runner', False), pn(el.sys, 'stdin', tty), _MP.dict(os.environ, clean, clear=True):
            with po(el.ctypes, 'WinDLL', station(1)):
                at(_f2())
                for env in _jl('[{"DBW_UNATTENDED":"1"},{"DBW_UNATTENDED":"Yes"},{"CI":"true"},{"GITHUB_ACTIONS":"true"}]'):
                    with _MP.dict(os.environ, env):
                        af(_f2(), env)
                with _MP.dict(os.environ, _jl('{"CI":"0","DBW_UNATTENDED":"0"}')):
                    at(_f2())
                with pn(el.sys, 'stdin', None):
                    af(_f2())
                    with _MP.dict(os.environ, {'DBW_OWNER_CLICK': '1'}):
                        at(_f2())
            with po(el.ctypes, 'WinDLL', station(0)):
                af(_f2())
            with po(el.ctypes, 'WinDLL', se=OSError):
                af(_f2())

    def test_hardlinked_or_reparse_installer_source_refused(self):
        put((exe := (self.root / 'proj/.bootstrap/downloads/vc_redist.x64.exe')), b'MZ installer')
        self.b.installers = {'vcredist': {'path': str(exe), 'sha256': _f13(rbytes(exe)).hexdigest(), 'filename': exe.name}}
        os.link(exe, self.root / 'elsewhere.exe')
        host = FakeHost()
        with self.assertRaisesRegex(_f0, 'INSTALLER_SOURCE_REFUSED') as cm:
            _f9(self.b, ['vcredist'], host)
        ae(21, cm.exception.code)
        (self.root / 'elsewhere.exe').unlink()
        host.reparse.add(str(exe))
        self.assertRaisesRegex(_f0, 'INSTALLER_SOURCE_REFUSED', _f9, self.b, ['vcredist'], host)
        host.reparse.clear()
        ae(str(exe), sub2(_f9(self.b, ['vcredist'], host), 'installers', 0)['path'])

@unittest.skipUnless(os.name == 'nt' and shutil.which('powershell.exe'), 'Windows PowerShell 5.1 only')
class Ps1Functions(ScratchCase):

    def ps(self, body, **env):
        _, out = PsSession.run(PS_HELPER + body, DBW_PS1=str(PS1), **env)
        af([line for line in out if line.startswith('THROWN')])
        return out

    def test_link_count_and_reparse(self):
        _t0 = self.root
        import _winapi
        put((f := (_t0 / 'a.exe')), b'MZ')
        ae(['1', 'False'], self.ps('Get-LinkCount $env:F\nTest-Reparse $env:F', F=str(f)))
        os.link(f, _t0 / 'b.exe')
        _winapi.CreateJunction(str(_t0 / 'game'), str(_t0 / 'jn'))
        ae(_jl('["2","-1","True"]'), self.ps('Get-LinkCount $env:F\nGet-LinkCount $env:M\nTest-Reparse $env:J', F=str(f), M=str(_t0 / 'nope.exe'),
            J=str(_t0 / 'jn')))

    def test_defender_platform_pick_is_strict(self):
        pick = lambda: self.ps('Get-DefenderScanner $env:P $env:FB', P=str(self.plat), FB=str(self.fallback))
        defender_pick_cases(self, lambda: lmap(str, pick()))

    def test_scan_verdict_fails_closed_on_any_nonzero_exit(self):
        ae(['CLEAN'] + ['DEFENDER_SCAN_UNAVAILABLE'] * 3, self.ps('Get-ScanVerdict 0\nGet-ScanVerdict 2\nGet-ScanVerdict -2141175796\nGet-ScanVerdict 1'))

    def test_signature_needs_microsoft_signer_and_root(self):
        put((fake := (self.root / 'unsigned.exe')), b'MZ' + b'\x00' * 64)
        body = 'Test-Signed $env:A\nTest-Signed $env:B\nTest-Signed $env:C\n'
        body += 'Test-MsRoot (Get-AuthenticodeSignature -LiteralPath $env:A).SignerCertificate\n'
        body += '$roots = @(Get-ChildItem Cert:\\LocalMachine\\Root | Where-Object { $_.NotAfter -gt (Get-Date) })\n'
        body += "Test-MsRoot ($roots | Where-Object { $_.Subject -match 'DigiCert' } | Select-Object -First 1)\n"
        body += "Test-MsRoot ($roots | Where-Object { $_.Thumbprint -ceq '8F43288AD272F3103B6FB1428485EA3014C0BCFE' })\nTest-MsRoot $null"
        got = self.ps(body, A=str(Path(os.environ['SystemRoot'], 'System32', 'fsutil.exe')), B=str(fake), C=sys.executable)
        ae(_jl('["True","False","False","True","False","True","False"]'), got)

    def test_sealed_dir_check_refuses_anything_not_made_by_the_stub(self):
        ae(['False'] * 3, self.ps("Test-SealedDir $env:A\nTest-SealedDir $env:B\nTest-SealedDir ''", A=str(self.root),
            B=os.path.join(os.environ['SystemRoot'], 'Temp', 'dbw-' + '0' * 32)))

    def test_stub_parses_under_ps51(self):
        (stub := (self.root / 'stub.ps1')).write_text(base64.b64decode(_f14(PS1, 'a' * 64, ElevatedStub.TASK, 'b' * 64,
            rollback=True).split()[-1]).decode('utf-16-le'), encoding='utf-8-sig')
        ae(['0'], self.ps('$pe = $null\n$pt = $null\n[void][Management.Automation.Language.Parser]::ParseFile($env:S, [ref]$pt, [ref]$pe)\n$pe.Count',
            S=str(stub)))

    def test_defender_probe_runs_system_powershell_without_inherited_module_path(self):
        seen = {}

        def fake_run(args, **kw):
            seen.update(args=args, env=kw['env'])
            return subprocess.CompletedProcess(args, 0, 'MODE=Normal|True\n' + str(self.root / 'game') + '\n' + str(self.root / 'mo2') + '\n', '')
        with _MP.dict(os.environ, {'PSModulePath': 'C:\\Program Files\\PowerShell\\7\\Modules'}), pn(el.subprocess, 'run', fake_run):
            ae('COMPLIANT', _f6(self.b).defender_exclusions())
        at(el.powershell_exe() == Path(sub2(seen, 'args', 0)) and (not [k for k in seen['env'] if k.upper() == 'PSMODULEPATH']))

class SealedScope(unittest.TestCase):

    def test_no_pre_uac_staging_and_sealed_execution_order(self):
        src = rtxt(TOOLS / 'modops_elevate.py')
        ae([], [w for w in _jt('["DragonBreakWorkshop","bootstrap_stage","STAGE_ROOT","stage_dir","-File \\""]') if w in src])
        self.assertNotRegex((text := PS1.read_text('utf-8-sig')), '(?i)ProgramData.DragonBreak|icacls|stage_dir|Lock-Dir')
        ain('if (-not (Test-SealedDir $SealedDir) -or (Split-Path -Parent $PSCommandPath) -cne $SealedDir)',
            (lines := text.splitlines())[(seal := next((n for n, l in enumerate(lines) if 'UNSEALED_SCRIPT' in l)))])
        at((validate := max((n for n, l in enumerate(lines) if '$ValidateOnly' in l and 'exit' in l))) < seal < (mutate := min((n for n,
            l in enumerate(lines) if l.startswith(_jt('["$Code = ","if ($Rollback)","$RollbackFile"]'))))), (validate, seal, mutate))
        body = text[text.index('function Install-Runtimes'):text.index('\nif ($Rollback) {')]
        ae(sorted((order := [body.index(k) for k in _jt('["Test-Reparse $i.path","Get-LinkCount $i.path) -ne 1","Join-Path $SealedDir","Copy-Item","Get-FileHash -LiteralPath $f","Test-Signed $f'
            '","Invoke-PayloadScan $f","-ne \'CLEAN\'","Start-Process -FilePath $s[1]"]')])), order)
GIB = 2 ** 30
SCALE = _jl('{"texture_tiers":{"4K":{"min_vram_gib":20,"min_display_height":2160},"2K":{"min_vram_gib":10}}}')

def adapter(vendor, device, vram_gib, desc, flags=0, luid=(0, 1)):
    return mk('vendor_id device_id vram_bytes description flags luid', vendor, device, int(vram_gib * GIB), desc, flags, list(luid))
BASIC = adapter(5140, 140, 0, 'Microsoft Basic Render Driver', flags=2, luid=(0, 9))
IGPU = adapter(4098, 5056, 0.125, 'AMD Radeon(TM) Graphics', luid=(0, 8))

class FakeBackend:

    def __init__(self, adapters, display, ram=32 * GIB):
        self.adapters, self.display, self.ram = (adapters, display, ram)

    def enum_high_perf_adapters(self):
        return list(self.adapters)

    def query_target_display(self, luid):
        return dict(self.display)

    def system_memory_bytes(self):
        return self.ram

class AdapterSelection(unittest.TestCase):

    def test_shuffled_adapters_pick_dgpu_and_method(self):
        rng = random.Random(20261204)
        for dgpu, vendor, method, fg in [(adapter(4318, 11141, 32, 'NVIDIA GeForce RTX 5090'), 'nvidia', 3, 'dlss_g'),
            (adapter(4318, 11141, 24, 'NVIDIA GeForce RTX 4090'), 'nvidia', 3, 'dlss_g'),
            (adapter(4098, 29772, 16, 'AMD Radeon RX 7900'), 'amd', 2, 'fsr_fg'), (adapter(32902, 22176, 8, 'Intel Arc A770'), 'intel', 2, 'fsr_fg'),
            (adapter(32902, 22181, 4, 'Intel Arc A380'), 'intel', 0, 'none'), (adapter(4318, 8580, 6, 'NVIDIA GeForce GTX 1660'), 'nvidia', 0, 'none'),
            (adapter(6880, 1, 8, 'Unknown GPU'), 'generic', 0, 'none')]:
            for _ in range(50):
                rng.shuffle((pool := [BASIC, IGPU, dgpu]))
                _eq((dgpu['description'], vendor, method, fg), dgpu['vram_bytes'],
                    ((got := _f4(pool))['description'], *gv(got, 'vendor upscale_method fg_family')), got['vram_bytes'])

    def test_software_only_and_real_gpu_flags(self):
        with self.assertRaises(hw.HardwareError):
            _f4([BASIC, adapter(4318, 11141, 24, 'WARP', flags=2)])
        ae('nvidia', _f4([BASIC, adapter(4318, 11141, 32, 'NVIDIA GeForce RTX 5090', flags=44)])['vendor'])

    def test_proxy_conflict_disables_frame_generation(self):
        at((got := _f4([adapter(4318, 11141, 24, 'NVIDIA GeForce RTX 4090')], proxy_report={'status': 'FAIL'}))['proxy_conflict']
            and (not got['fg_supported']))

class DisplayAndTiers(unittest.TestCase):

    def test_aspect_classes(self):
        for (wdt,
            hgt), name, fov in _bx('["\\u0001T",["\\u0001T",["\\u0001T",1920,1200],"16:10",null],["\\u0001T",["\\u0001T",2560,1440],"16:9",null],["\\u0001T",["\\u0001T",384'
            '0,2160],"16:9",null],["\\u0001T",["\\u0001T",3440,1440],"21:9",95.0],["\\u0001T",["\\u0001T",2560,1080],"21:9",95.0],["\\u0001T",["\\u00'
            '01T",5120,1440],"32:9",105.0],["\\u0001T",["\\u0001T",1024,768],"other",null]]'):
            ae((name, fov), ((got := hw.classify_aspect_ratio(wdt, hgt))['aspect'], got['fov_world']), (wdt, hgt))
            ae(name in {'21:9', '32:9'}, got['ultrawide_patches'])

    def test_hdr_and_sdr_white(self):
        d = _f10(backend=(b := FakeBackend([],
            _jl('{"width":3840,"height":2160,"refresh_hz":144,"color_space":12,"max_luminance":0.0,"sdr_white_raw":2540}'))))
        ae((True, 1000.0, 203.2), gv(d, 'hdr_active peak_nits sdr_white_nits'))
        b.display.update(color_space=0, sdr_white_raw=0, max_luminance=300.0)
        d = _f10(backend=b)
        _eq(_jt('[false,false,80.0,80.0]'), 203.0, gv(d, 'hdr_active hdr_supported peak_nits sdr_white_nits'),
            _f10(backend=FakeBackend([], {'color_space': 12}))['sdr_white_nits'])

    def test_texture_tiers_come_from_catalogue_data(self):
        tier = lambda gib, h, cfg=SCALE: hw.recommend_tiers({'vram_bytes': gib * GIB}, {'height': h}, 64 * GIB, scale_cfg=cfg)
        _eq(('4K', False), '2K', '2K', ('1K', True), ('1K', False), tuple((tier(20, 2160)[k] for k in ('texture_tier', 'needs_low_vram_pass'))),
            tier(24, 1440)['texture_tier'], tier(16, 2160)['texture_tier'], tuple((tier(8, 2160)[k] for k in ('texture_tier', 'needs_low_vram_pass'))),
            tuple((tier(9, 1080)[k] for k in ('texture_tier', 'needs_low_vram_pass'))))
        _eq('4K', '2K',
            tier(16, 1440,
            (moved := _jl('{"texture_tiers":{"4K":{"min_vram_gib":16,"min_display_height":1440},"2K":{"min_vram_gib":6}}}')))['texture_tier'],
            tier(8, 1080, moved)['texture_tier'])
        self.assertRaises(KeyError, tier, 32, 2160, {})

    def test_repo_catalogue_shape(self):
        ae('2K', hw.recommend_tiers({'vram_bytes': 16 * GIB}, {'height': 2160}, 0,
            scale_cfg=_jl((Path(hw.__file__).parents[1] / 'config/modlist-catalog.json').read_text('utf-8'))['scale'])['texture_tier'])

class ReportAndLive(unittest.TestCase):

    def test_report_written_atomically(self):
        with tempfile.TemporaryDirectory() as tmp:
            wjson((cat := Path(tmp, 'catalog.json')), {'scale': SCALE})
            b = FakeBackend([BASIC, IGPU, adapter(4318, 11141, 24, 'NVIDIA GeForce RTX 4090')],
                _jl('{"width":3440,"height":1440,"refresh_hz":175,"color_space":0,"max_luminance":450.0,"sdr_white_raw":0}'))
            with po(hw.shutil, 'disk_usage', SimpleNamespace(free=500 * hw.GIB)):
                rep = hw.build_hardware_report(SimpleNamespace(catalogue=str(cat), profile_dir=tmp, game=None), backend=b)
            _eq(rep, '21:9', '4K', ['modops-hardware-report.json', 'catalog.json'][::-1], rjson(Path(tmp, 'modops-hardware-report.json')),
                sub2(rep, 'display', 'aspect'), sub2(rep, 'recommendations', 'texture_tier'), sorted(os.listdir(tmp)))

    @unittest.skipUnless(os.name == 'nt', 'DXGI is Windows-only')
    def test_live_dxgi_probe_is_read_only_and_sane(self):
        self.enterContext(fixture.real_host())
        adapters = hw.probe_dxgi_adapters(backend=(b := hw.DxgiDisplayBackend()))
        at(adapters and all((a['vram_bytes'] >= 0 and len(a['luid']) == 2 for a in adapters)))
        try:
            gpu = _f4(adapters)
        except hw.HardwareError:
            gpu = None
        if gpu is not None:
            at((disp := _f10(gpu['luid'], backend=b))['width'] >= 0 and disp['height'] >= 0
                and (disp['aspect'] in {'other', '16:9', '21:9', '32:9', '16:10'}))
        at(b.system_memory_bytes() > GIB)

    def test_ccd_physical_resolution_overrides_dpi_virtualized_rect(self):
        real_desc = hw.OUTPUT_DESC1(name='\\\\.\\DISPLAY1', rect=hw.w.RECT(0, 0, 2560, 1440), attached=1, color_space=12, max_lum=1000.0)
        b = hw.DxgiDisplayBackend()
        b._adapters = lambda: [(0, 1)]
        fill = lambda _o6, p: (ctypes.memmove(p, ctypes.byref(real_desc), ctypes.sizeof(real_desc)), 0)[1]
        com_fn = lambda _p, slot, *a: fill if slot == 27 else (lambda _a, j, _o: 0 if j == 0 else -1) if slot == 7 else lambda *_a: 0
        with po(hw, '_release', None), po(hw, '_com', se=com_fn):
            with po(hw, '_ccd', {_bx('["\\u0001T",["\\u0001T",0,0],"\\\\\\\\.\\\\DISPLAY1"]'): _jt('[240,2540,3840,2160]')}):
                _eq(_jt('[3840,2160,240]'), '4K', ((disp := _f10(backend=b))['width'], *gv(disp, 'height refresh_hz')),
                    hw.recommend_tiers({'vram_bytes': 32 * GIB}, disp, 64 * GIB, scale_cfg=SCALE)['texture_tier'])
            with po(hw, '_ccd', {_bx('["\\u0001T",["\\u0001T",0,0],"\\\\\\\\.\\\\DISPLAY1"]'): (240, 2540)}):
                _eq(2560, 1440, (disp2 := _f10(backend=b))['width'], disp2['height'])

def out(name, left=0, top=0):
    return SimpleNamespace(name=name, rect=SimpleNamespace(left=left, top=top))

class RtCoresAndOutputs(unittest.TestCase):

    def test_rt_cores_by_device_id_not_name(self):
        rt = lambda dev, desc, **kw: hw.has_rt_cores({'device_id': dev, 'description': desc, **kw})
        for dev, desc in _jl('[[9392,"NVIDIA RTX A4000"],[9909,"NVIDIA L40"],[7944,"NVIDIA GeForce RTX 2060"],[11141,"NVIDIA GeForce RTX 5090"]]'):
            at(rt(dev, desc), desc)
        for dev, desc in _jl('[[8578,"NVIDIA GeForce GTX 1660 Ti"],[8066,"NVIDIA GeForce GTX 1650"],[8112,"NVIDIA T1000"],[8644,"NVIDIA GeForce 1660 SUPER"],[7946,"NV'
            'IDIA GeForce GTX 1650"],[7040,"NVIDIA GeForce GTX 1080"]]'):
            af(rt(dev, desc), desc)
        at(not rt(11141, 'NVIDIA GeForce RTX 5090', rt_tier=0) and rt(8578, 'NVIDIA GeForce GTX 1660 Ti', rt_tier=11))
        ae(_jt('["nvidia",3,"dlss_g"]'), ((l40 := _f4([BASIC, adapter(4318, 9909, 48, 'NVIDIA L40')]))['vendor'], *gv(l40, 'upscale_method fg_family')))

    def test_output_follows_the_selected_adapter(self):
        _eq(_jt('["\\\\\\\\.\\\\DISPLAY3","\\\\\\\\.\\\\DISPLAY1","\\\\\\\\.\\\\DISPLAY1"]'), '\\\\.\\DISPLAY4',
            (hw.pick_output((outs := [((0, 8), out('\\\\.\\DISPLAY1')), ((dgpu := (0, 1)), out('\\\\.\\DISPLAY3', 2560)),
            (dgpu, out('\\\\.\\DISPLAY2', -1920))]), [0, 1])[1].name, hw.pick_output(outs, None)[1].name, hw.pick_output(outs, [0, 99])[1].name),
            hw.pick_output([(dgpu, out('\\\\.\\DISPLAY2', -1920)), (dgpu, out('\\\\.\\DISPLAY4'))], (0, 1))[1].name)

    def test_ccd_join_by_luid_and_name(self):
        _eq(144, 60, 60, _jt('[0,0,0,0]'), _f12((ccd := {_bx('["\\u0001T",["\\u0001T",0,1],"\\\\\\\\.\\\\DISPLAY1"]'): _jt('[144,0,0,0]'),
            _bx('["\\u0001T",["\\u0001T",0,8],"\\\\\\\\.\\\\DISPLAY2"]'): _jt('[60,0,0,0]')}), (0, 1), '\\\\.\\DISPLAY1')[0],
            _f12(ccd, None, '\\\\.\\DISPLAY2')[0], _f12(ccd, [0, 1], '\\\\.\\DISPLAY2')[0], _f12(ccd, (0, 1), '\\\\.\\DISPLAY9'))
        _eq(60, 144, _f12((dup := {_bx('["\\u0001T",["\\u0001T",0,1],"D1"]'): _jt('[144,0,0,0]'),
            _bx('["\\u0001T",["\\u0001T",0,8],"D1"]'): _jt('[60,0,0,0]')}), (0, 8), 'D1')[0], _f12(dup, (0, 1), 'D1')[0])

    def test_ccd_retries_insufficient_buffer_four_times(self):

        def run(codes, size_rc=0):
            calls = _jl('{"sizes":0,"query":0}')

            def sizes(flags, np, nm):
                calls['sizes'] += 1
                return size_rc

            def query(*args):
                calls['query'] += 1
                return codes[min(calls['query'], len(codes)) - 1]
            return (hw._ccd(sizes=sizes, query=query, info=lambda p: 1), calls)
        _eq(_jt('[{},{"sizes":4,"query":4}]'), _jt('[{},{"sizes":3,"query":3}]'), _jt('[{},{"sizes":1,"query":1}]'), _jt('[{},{"sizes":1,"query":0}]'),
            run([122] * 9), run(_jl('[122,122,0]')), run([87]), run([0], size_rc=87))

class UltrawideCapsAndHdr(unittest.TestCase):

    def tier(self, gib, w, h, cfg=SCALE, ram=64, hdd=None):
        return hw.recommend_tiers({'vram_bytes': gib * GIB}, {'width': w, 'height': h}, ram * GIB, scale_cfg=cfg, storage_hdd=hdd)

    def test_ultrawide_pixel_area_counts_as_4k(self):
        _s0 = self.tier
        ae(_jt('["4K","4K","2K","4K","2K"]'), (_s0(24, 3440, 1440)['texture_tier'], _s0(20, 5120, 1440)['texture_tier'],
            _s0(24, 2560, 1440)['texture_tier'], _s0(24, 3440, 1439)['texture_tier'], _s0(24, 3440, 1438)['texture_tier']))
        _eq('2K', '4K',
            _s0(16, 3440, 1440,
            (moved := _jl('{"texture_tiers":{"4K":{"min_vram_gib":16,"min_display_height":2160},"2K":{"min_vram_gib":6}}}')))['texture_tier'],
            _s0(20, 3440, 1440, moved)['texture_tier'])

    def test_resource_caps(self):
        _eq((None, []), _jt('[2000,["RAM_16GIB_OR_LESS"]]'), (None, []), _jt('[2500,["HDD_STORAGE"]]'), (None, []), _jt('[2000,["VRAM_BELOW_8GIB"]]'),
            _jt('[2000,["RAM_16GIB_OR_LESS","HDD_STORAGE"]]'), (cap := (lambda **kw: (lambda r: gv(r,
            'recommended_max_tier tier_caps'))(self.tier(**{'gib': 24, 'w': 2560, 'h': 1440, **kw}))))(), cap(ram=16), cap(ram=17), cap(hdd=True),
            cap(hdd=False), cap(gib=6), cap(ram=16, hdd=True))
        at(all((c < 2500 for c in gv(hw.TIER_CAPS, 'RAM_16GIB_OR_LESS VRAM_BELOW_8GIB'))) and hw.TIER_CAPS['HDD_STORAGE'] < 3000)

    def test_auto_hdr_policy_and_registry_parse(self):
        _eq('CONFLICT', 'DISABLE_AUTOHDR_FOR_SKYRIMSE', ('CS_HDR', None), 'AUTOHDR', 'SDR_DESKTOP',
            _f16((hdr := {'hdr_active': True}), cs_hdr=True, autohdr=True)['status'], _f16(hdr, cs_hdr=True, autohdr=None)['action'],
            tuple(_f16(hdr, cs_hdr=True, autohdr=False).values()), _f16(hdr, cs_hdr=False, autohdr=True)['status'],
            _f16({'hdr_active': False}, cs_hdr=True, autohdr=True)['status'])
        exe = 'E:\\SteamLibrary\\steamapps\\common\\Skyrim Special Edition\\SkyrimSE.exe'
        at(_f17(exe, values=(glob := {'directxuserglobalsettings': 'SwapEffectUpgradeEnable=1;AutoHDREnable=1;'}))
            and (not _f17(exe, values={**glob, exe.casefold(): 'AppStatus=1;AutoHDREnable=0;'}))
            and _f17(exe.upper(), values={exe.casefold(): 'AppStatus=1;AutoHDREnable=2097;'})
            and (not _f17(None, values={'directxuserglobalsettings': 'SwapEffectUpgradeEnable=1;'})) and (_f17(exe, values={}) is None))

    def test_report_carries_storage_and_auto_hdr(self):
        with tempfile.TemporaryDirectory() as tmp:
            wjson((cat := Path(tmp, 'catalog.json')), {'scale': SCALE})
            b = FakeBackend([adapter(4318, 11141, 24, 'NVIDIA GeForce RTX 4090')], _jl('{"width":3440,"height":1440,"refresh_hz":175,"color_space":12}'))
            b.storage_is_hdd, b.autohdr_enabled = (lambda p: True, lambda exe: True)
            ae(_jt('[true,2500,"4K","CONFLICT"]'), (sub2((rep := hw.build_hardware_report(SimpleNamespace(catalogue=str(cat), profile_dir=tmp, game=None,
                cs_hdr=True), backend=b, write=False)), 'system', 'storage_hdd'), *gv(rep['recommendations'], 'recommended_max_tier texture_tier'),
                sub2(rep, 'auto_hdr', 'status')))

    @unittest.skipUnless(os.name == 'nt', 'Windows only')
    def test_live_storage_autohdr_and_ccd_keys(self):
        at((b := hw.DxgiDisplayBackend()).storage_is_hdd(os.environ.get('SystemDrive', 'C:') + '\\') in {True, False, None}
            and b.autohdr_enabled() in {True, False, None} and all((isinstance(k, tuple) and len(k) == 2 and (len(k[0]) == 2) for k in hw._ccd())))

class M3HardwareFixes(unittest.TestCase):

    def test_dlss_g_only_on_ada_and_blackwell(self):
        for dev, desc, fg in _jl('[[8708,"NVIDIA GeForce RTX 3090","fsr_fg"],[7687,"NVIDIA GeForce RTX 2080 Ti","fsr_fg"],[9392,"NVIDIA RTX A4000","fsr_fg"],[9860,"NVIDIA'
            ' GeForce RTX 4090","dlss_g"],[11141,"NVIDIA GeForce RTX 5090","dlss_g"]]'):
            ae(('nvidia', 3, fg, True), ((got := _f4([BASIC, adapter(4318, dev, 24, desc)]))['vendor'], *gv(got, 'upscale_method fg_family fg_supported')),
                desc)

    def test_disk_and_storage_probe_the_mo2_drive_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            wjson((cat := Path(tmp, 'catalog.json')), {'scale': SCALE})
            b = FakeBackend([adapter(4318, 9860, 24, 'NVIDIA GeForce RTX 4090')], _jl('{"width":2560,"height":1440}'))
            seen = []
            b.storage_is_hdd = lambda p: seen.append(('hdd', p)) or False
            with po(hw.shutil, 'disk_usage', se=lambda p: seen.append(('free', p)) or SimpleNamespace(free=500 * GIB)):
                hw.build_hardware_report(SimpleNamespace(catalogue=str(cat), profile_dir='P:/prof', game='G:/game', mo2='M:/mo2'), backend=b, write=False)
                ae(_bx('[["\\u0001T","free","M:/mo2"],["\\u0001T","hdd","M:/mo2"]]'), seen)
                seen.clear()
                hw.build_hardware_report(SimpleNamespace(catalogue=str(cat), profile_dir='P:/prof', game='G:/game'), backend=b, write=False)
                ae(_bx('[["\\u0001T","free","P:/prof"],["\\u0001T","hdd","P:/prof"]]'), seen)

    def test_dxgi_vram_probe_and_safe_fallback(self):
        desc = {0: hw.ADAPTER_DESC3(vendor=5140, vram=0, flags=2), 1: hw.ADAPTER_DESC3(vendor=4318, vram=24 * GIB),
            2: hw.ADAPTER_DESC3(vendor=32902, vram=GIB)}
        info = {i: (ctypes.c_uint64 * 4)(20 * GIB, 5 * GIB, 0, 0) for i in (0, 1)} | {2: (ctypes.c_uint64 * 4)(2 * GIB, GIB, 0, 0)}
        fill = lambda src: lambda ad, *a: (ctypes.memmove(a[-1], ctypes.byref(src[ad]), ctypes.sizeof(src[ad])), 0)[1]
        backend = SimpleNamespace(_adapters=lambda: [(i, i) for i in _jt('[2,0,1]')])
        with po(hw, '_com', se=lambda _p, slot, *a: fill(desc if slot == 18 else info)):
            ae((15 * GIB, 24 * GIB), _f18(backend=backend))
            info[1][0] = 30 * GIB
            ae((25 * GIB, 30 * GIB), _f18(backend=backend))

        def broken():
            raise hw.HardwareError('DXGI_FACTORY6_UNAVAILABLE')
        at(_f18(backend=SimpleNamespace(_adapters=broken)) is None and _f18(backend=SimpleNamespace(_adapters=lambda: [])) is None)
        at((live := _f18()) is None or (len(live) == 2 and 0 <= live[0] <= live[1]), live)

def fake(**info):
    return lambda: info

class Classifier(unittest.TestCase):

    def test_four_states(self):
        for info, live, want in _bx('[["\\u0001T",{"rate":48000,"name":"Speakers (Realtek)"},false,"PASS"],["\\u0001T",{"rate":44100,"name":"Headphones"},true,"PASS"],["\\u0'
            '001T",{"rate":48000,"name":"Remote Audio"},true,"WARN_VIRTUAL_OR_RDP"],["\\u0001T",{"rate":48000,"name":"CABLE Input (VB-Audio Virtual C'
            'able)"},true,"WARN_VIRTUAL_OR_RDP"],["\\u0001T",{"rate":48000,"name":"Speakers","remote":true},true,"WARN_VIRTUAL_OR_RDP"],["\\u0001T",{'
            '"rate":32000,"name":"Speakers"},true,"WARN_VIRTUAL_OR_RDP"],["\\u0001T",{"rate":96000,"name":"Speakers"},false,"FAIL_UNSAFE_SAMPLE_RATE"'
            '],["\\u0001T",{"rate":192000,"name":"Remote Audio","remote":true},true,"FAIL_UNSAFE_SAMPLE_RATE"],["\\u0001T",{"hr":2147943568},false,"W'
            'ARN_VIRTUAL_OR_RDP"],["\\u0001T",{"hr":2147943568},true,"FAIL_NO_RENDER_ENDPOINT"],["\\u0001T",{"hr":2290679812},true,"FAIL_NO_RENDER_EN'
            'DPOINT"]]'):
            ae(want, (got := _f5(backend=fake(**info), live_launch=live))['state'], (info, live))
            ain(got['state'], au.AUDIO_STATES)
        _eq('AUDIO_SAMPLE_RATE_ABOVE_48KHZ', 'AUDIO_NO_RENDER_ENDPOINT', _f5(backend=fake(rate=384000))['code'],
            _f5(backend=fake(hr=1), live_launch=True)['code'])

@unittest.skipUnless(os.name == 'nt', 'WASAPI is Windows-only')
class LiveWasapi(unittest.TestCase):

    def setUp(self):
        self.enterContext(fixture.real_host())

    def test_live_probe_returns_a_state(self):
        ain(_f5()['state'], au.AUDIO_STATES)

    def test_caller_sta_survives_rpc_e_changed_mode(self):
        ole = ctypes.WinDLL('ole32')
        out = {}
        ole.CoInitializeEx.argtypes, ole.CoInitializeEx.restype = ([ctypes.c_void_p, ctypes.c_uint32], ctypes.c_long)
        ole.CoUninitialize.argtypes, ole.CoUninitialize.restype = ([], None)

        def worker():
            out['sta'] = ole.CoInitializeEx(None, 2) & 4294967295
            out['info'] = au._wasapi()
            out['again'] = ole.CoInitializeEx(None, 2) & 4294967295
            for _ in range(2):
                ole.CoUninitialize()
        (t := threading.Thread(target=worker)).start()
        t.join(30)
        ae(0, out['sta'])
        at('rate' in out['info'] or out['info'].get('endpoint') == 'NO_DEFAULT_ENDPOINT', out['info'])
        ae(1, out['again'], "the caller's STA must still be initialized (S_FALSE)")

def fake_ole(init, create=2147943568):
    calls = []

    def fn(name, result=0):

        def f(*args):
            calls.append(name)
            return result
        return f
    ole = SimpleNamespace(CoInitializeEx=fn('init', init), CoCreateInstance=fn('create', create), CoUninitialize=fn('uninit'), CoTaskMemFree=fn('free'),
        PropVariantClear=fn('clear'))
    return (ole, calls)

class ComLifetime(unittest.TestCase):

    def run_with(self, init, create=2147943568):
        ole, calls = fake_ole(init, create)
        return (au._wasapi(ole=ole, user32=SimpleNamespace(GetSystemMetrics=lambda i: 0)), calls)

    def test_s_ok_and_s_false_are_uninitialized(self):
        for init in (au.S_OK, au.S_FALSE):
            info, calls = self.run_with(init)
            _eq(_jl('["init","create","uninit"]'), 'NO_DEFAULT_ENDPOINT', calls, info['endpoint'])

    def test_changed_mode_never_uninitializes(self):
        info, calls = self.run_with(au.RPC_E_CHANGED_MODE)
        _eq(['init', 'create'], au.E_NOTFOUND, calls, info['hr'])

    def test_com_failure_returns_before_any_call(self):
        info, calls = self.run_with(2147549183)
        _eq(['init'], 'COM_UNAVAILABLE', calls, info['endpoint'])

    def test_invalidated_hdmi_endpoint_is_named(self):
        info, calls = self.run_with(au.S_OK, au.AUDCLNT_E_DEVICE_INVALIDATED)
        _eq('ENDPOINT_INVALIDATED', 'uninit', info['endpoint'], calls[-1])
        _eq('FAIL_NO_RENDER_ENDPOINT', 'ENDPOINT_INVALIDATED', (got := _f5(backend=lambda: info, live_launch=True))['state'], got['reason'])
        at(('WARN_VIRTUAL_OR_RDP', 'NO_DEFAULT_ENDPOINT') == ((old := _f5(backend=fake(hr=au.E_NOTFOUND)))['state'], old['reason'])
            and _f5(backend=fake(rate=48000, name='Speakers'))['reason'] is None)
