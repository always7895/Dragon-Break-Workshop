import argparse, base64, hashlib, json, os, statistics, tempfile, time, unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, modops, pm, pn, po, put, rbytes, rjson, wjson, md, at, ae, af
import modops_worldqa as wq
from modops_shared import gv, mk, plks, sub2
_f0 = wq.CONSOLE_CLOSED_MATCH_MIN_CORR
_MM = mock.Mock
_jl = json.loads

def _jt(s):
    return tuple(_jl(s))

def _eq(*a):
    ae(a[:(n := (len(a) // 2))], a[n:])

def _wf(p, data=b'owner'):
    put(p, data)
    return p

class FakeClock:

    def __init__(self):
        self.now, self.base, self.sleeps, self.on_advance = (0.0, time.time(), [], None)
    monotonic = lambda self: self.now
    epoch = lambda self: self.base + self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds
        if self.on_advance is not None:
            self.on_advance()

class FakeConsole:

    def skse(self):
        return self.ess.with_suffix('.skse')

    def __init__(self, ess, clock, *, make_save=True, lose_at=None):
        self.ess, self.clock, self.make_save, self.lose_at = (ess, clock, make_save, lose_at)
        self.sent, self.pid, self.commands, self.keys, self.buffer = _jt('[0,4242,[],[],[]]')
        self.in_console = self.close_blocked = self.load_keeps_console = self.ready_for_load = self.gray_panel = False
        self.delayed_save_seconds, self.pending_save_at = (0, None)

    def _write_save(self):
        _wf(self.ess, b'save contents' * 4000)
        _wf(self.ess.parent / (wq.QA_SAVE_NAME + '.skse'), b'cosave')
        stamp = self.clock.epoch() + 0.5
        for ext in ('.ess', '.skse'):
            os.utime(self.ess.parent / (wq.QA_SAVE_NAME + ext), (stamp, stamp))

    def finish_pending_save(self):
        if self.pending_save_at is not None and self.clock.now >= self.pending_save_at:
            self.pending_save_at = None
            self._write_save()

    def guard(self):
        if mk('after_open after_save_enter save load', self.in_console, bool(self.commands and self.commands[-1] == 'save ' + wq.QA_SAVE_NAME),
            not self.commands, self.ready_for_load and (not self.in_console)).get(self.lose_at):
            raise wq.ForegroundLost(f'Skyrim focus lost ({self.lose_at})')

    def key(self, name, hold_ms=80):
        self.guard()
        self.sent += 1
        self.keys.append(name)
        if name == 'Grave':
            if not (self.close_blocked and self.in_console and self.commands):
                self.in_console = not self.in_console
        elif name == 'Enter':
            cmd = ''.join(self.buffer)
            self.commands, self.buffer = (self.commands + [cmd], [])
            if cmd == 'load ' + wq.QA_SAVE_NAME and (not self.load_keeps_console):
                self.in_console = False
            if cmd == 'save ' + wq.QA_SAVE_NAME and self.make_save:
                if self.delayed_save_seconds:
                    self.pending_save_at = self.clock.now + self.delayed_save_seconds
                else:
                    self._write_save()
        else:
            self.buffer.append(' ' if name == 'Space' else name.lower())

    def chord(self, names, hold_ms):
        self.guard()
        self.sent += len(names)
        self.buffer.append('_' if names[-1] == 'Minus' else names[-1].upper())

def sample_frame(label, *, console=False, night=False, gray_panel=False):
    cells = [12.5 + i % 16 * 0.5 if night else 35.0 + i % 16 * 2.0 for i in range(144)]
    if label.endswith('console-before-motion') and (not console):
        cells = [v + (4.0 if i % 2 == 0 else 0.0) for i, v in enumerate(cells)]
    if console:
        op = 8.0 if night else 18.0
        cells = [0.5 * v + 20.0 if gray_panel and i >= 80 else max(0.0, v - op) if i >= 80 else v for i, v in enumerate(cells)]
    if label == 'save-check-post-20s':
        cells = [v + 1.0 for v in cells]
    return {'path': f'fake/{label}.png', 'image': mk('mean_luma spread_luma grid_size grid', round(sum(cells) / len(cells), 2), 5.0 if night else 30.0,
        [16, 9], cells)}
_REAL_SAVE_FRAMES = _jl('{"post17":"JyIcJxMTExYTDg4PEhsfHx8dEQ0PCAUGBAUSHA8RGyEaHRQGExkRCAsZLkg0ISUUKSIWDiIlOyUvNTYsIyoxOC0nGRoZFQ4lOS07NBEvJUc3KBUYCwwOKi46OSoYLB4QJiwUF'
    'A4VHhcyHiAdCAwiKCojFRAdJRkbIxctLQ0NHS4xMSUpKi4tHTYqNyshERYj","after17":"JjMhGgoJCw0ICAUGBwwQECwvCgYHBAICAgIIDwYGDRANEwwECQ0LBQYNFycaDxIJGRIMDBcY'
    'IBQZGxsVDxQYHRgSDxMSDAYTHRYcGQYWESYZEgwNBQcJGBYcGxMKFg4HERILCQYOFA4YDQ4NAgUQFBIOCAYMFRIREAoWFQUFDhcVFA8SEhccEhwTGhMOBgkQ","open17":"HhwZHg0MDQ8L'
    'CQcICA4SEhUYDQkJBQQEAgMJDwcIEBMRGA8FCw4LBQYOGiodEhUMHhYODRkaIhUbHh4ZExgcIR4WEhYWEAgXITQhHQkaFSwSDAkJBAUEEhATEw4IEQwEDQQCAgEDBAMFAwMCAAEDBBYDAgEC'
    'BAMDAwIEBAEBAwQEBAMDAwQFAwUEBQQDAQID","typed17":"HxwZHg0MDhALCQcICQ4SExUYDQkKBQQEAgMJDwcIEBMSGA8GCw4LBQYOGiodEhUMHhYODRkaIxUbHh8ZExgcIR4WExYWEAg'
    'XITQhHgkbFSwSDQoJBAUEEhATFA4IEQwEDQQCAgEDBAMFAwMCAAEDBBYDAgECBAMDAwIEBAEBAwQEBAMDAwQFAwUEBQQDAQID","open16":"DRMTDgwQFhQcEhYQFxQeHg0NDQ0LEAwVHhI'
    'TEhUZGBYODhEQCgwYEhkWIRgPIB8fDREPEAgOAh0QAxMUDhIUGwwOEA0JIkgBKSkNFBAVHSQJCQoFBAIBAQEDDAgMEQsOHQECAQEBAgQEBAMDAgMDAhoCAgEBAQIEBAQDBAQCAQIBAgICAgE'
    'CBAUFBAMCAQIC","typed16":"DRMTDgwQFhQcExYRGBQfHg0NDQ0LEAwVHhIUEhYaGBYODhEQCgwZEhkXIhkPIR8gDREPEAgPAh0QAxMUDxIVGwwOEA0JIkgBKSkNFBAVHSQJCQoFBAIBAQ'
    'EDDAgMEQwOHQECAQEBAgQEBAMDAgMDAhoCAgEBAQIEBAQDBAQDAQIBAgICAgECBAUFBAMCAQIC"}')
_QSN = wq.QA_SAVE_NAME

def real_save_frame(label):
    grid = list(base64.b64decode(_REAL_SAVE_FRAMES[label]))
    assert len(grid) == 144, (label, len(grid))
    return {'path': f'offline-real-grid/{label}.png', 'image': mk('grid_size grid mean_luma spread_luma', [16, 9], grid, statistics.mean(grid),
        statistics.pstdev(grid))}

def _mod_grid(frame, fn):
    img = frame['image']
    img['grid'] = [fn(i, v) for i, v in enumerate(img['grid'])]
    img['mean_luma'] = round(sum(img['grid']) / len(img['grid']), 2)
    return frame
water_like_frame = lambda frame: _mod_grid(frame, lambda i, v: v + 4.8 + (3.4 if i // 16 < 4 else -3.4 if i // 16 < 8 else 0.0))
panel_overlay_frame = lambda frame: _mod_grid(frame, lambda i, v: max(0.0, v - 30.0) if i // 16 >= 5 else v)

class SaveLoadOffline(unittest.TestCase):

    def skse(self):
        return self.ess.with_suffix('.skse')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='save-check-')
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.ctx = SimpleNamespace(ini=root / 'MyGames', mo2=root / 'MO2', profile_dir=root / 'MO2/profiles/Smoke')
        self.run_dir = self.ctx.profile_dir / 'modops-worldqa/20261116-120000'
        crash_env = mock.patch.dict(os.environ, {'MODOPS_CRASH_DIR': str(root / 'CrashLogs')})
        self.addCleanup(crash_env.stop)
        crash_env.start()
        self.clock = FakeClock()
        self.ess = self.ctx.profile_dir / 'saves' / (wq.QA_SAVE_NAME + '.ess')
        self.sender = FakeConsole(self.ess, self.clock)
        self.clock.on_advance = self.sender.finish_pending_save
        self.frames, self.night = ([], False)
        self.__dict__.pop('capture', None)

    def capture(self, label):
        self.frames.append(label)
        if label == 'save-check-before-load':
            self.sender.ready_for_load = True
        return sample_frame(label, console=self.sender.in_console, night=self.night, gray_panel=self.sender.gray_panel)

    def _patch_capture(self, fn):
        orig = self.capture
        self.capture = lambda label: fn(label, orig)
        return orig
    closed_world_reference = lambda self: mk('source pid frame sent_at_checkpoint world_qa_passed walk_checks', 'world_qa_final', 4242,
        sample_frame('world-qa-final', night=self.night), self.sender.sent, True, {k: True for k in wq.CONSOLE_REQUIRED_WALK_CHECKS})
    load_crashes = lambda self: 'load ' + wq.QA_SAVE_NAME in self.sender.commands

    def run_check(self, *, signal=True, **kwargs):
        _v0 = self.clock
        for k, v in (('closed_world_reference', self.closed_world_reference()), ('health_check', lambda: False), ('process_alive', lambda: True),
            ('run_dir', self.run_dir), ('launched_at', _v0.base - 60)):
            kwargs.setdefault(k, v)
        return wq.run_save_load_check(self.ctx, self.sender, 4242,
            window_state=lambda: _jl('{"source":"IsHungAppWindow","window_found":true,"hung":false}'), capture=self.capture,
            cpu_seconds=lambda: 100 + _v0.now, load_signal=lambda _at: _jl('{"burst_lines":30,"followup_delay":20}') if signal and _v0.now >= 6 else None,
            clock=_v0.monotonic, sleep=_v0.sleep, epoch=_v0.epoch, save_timeout=8, load_timeout=8, post_seconds=20, **kwargs)

    def _fresh(self, patch=None, setup=None, **kw):
        self.setUp()
        if setup:
            setup()
        if patch:
            self._patch_capture(patch)
        return self.run_check(**kw)

    def test_pass_and_console_evidence_timings(self):
        other = _wf(self.ess.parent / 'MyRealSave.ess', b'untouched')
        ae(('PASS', 'SAVE_RELOAD_VERIFIED', ['save ' + _QSN, 'load ' + _QSN], 'papyrus_activity', b'untouched', 2),
            ((res := self.run_check())['status'], res['reason'], self.sender.commands, sub2(res, 'load_signal', 'source'), rbytes(other),
            len(sub2(res, 'cleanup', 'removed'))), res)
        at(res['size'] > 0 and sub2(res, 'timings', 'save_s') >= 2 and (sub2(res, 'timings', 'post_load_s') >= 20)
            and ('after-load' in sub2(res, 'screenshot_after_load', 'path')) and (not (self.ess.exists() or self.skse().exists() or 'crash_evidence' in res
            or (self.run_dir / 'save-check-crash').exists())))
        for verb in ('save', 'load'):
            ev = sub2(res, 'commands', verb)
            ae(_jt('["SENT","COMMAND_SUBMITTED","darkening"]'), (*gv(ev, 'status reason'), sub2(ev, 'console_open_proof', 'direction')))
            for step in _jl('["before","open","typed","after_enter"]'):
                at(sub2(ev, 'screenshots', step) == f"fake/save-check-{verb}-console-{step.replace('_', '-')}.png" and step + '_capture_s' in ev['timings'])
            at(ev['open_grid_delta'] >= sub2(ev, 'console_open_proof', 'threshold') and ev['open_signed_grid_delta'] < 0
                and (sub2(ev, 'timings', 'open_settle_s') >= 0.6) and (sub2(ev, 'timings', 'after_enter_settle_s') >= 1.0)
                and all((k in ev['timings'] for k in _jt('["open_key_s","enter_key_s","total_s"]')))
                and (sub2(ev, 'timings', 'typing_s') >= 0.04 * (len(verb + ' ' + _QSN) - 1) - 0.001))
            if verb == 'save':
                at(ev['close_strategy'] == 'guarded_grave_verified' and sub2(ev, 'console_close_proof', 'closed') and ('closed' in ev['screenshots'])
                    and ('close_key_s' in ev['timings']) and ('close_settle_s' in ev['timings']))
            else:
                at(ev['close_strategy'] == 'load_auto_close_verify_after_world' and 'close_key_s' not in ev['timings']
                    and sub2(ev, 'console_close_proof', 'after_load')['closed'] and sub2(ev, 'console_close_proof', 'post_20s')['closed'])
        at('save-check-save-console-typed' in self.frames and 'save-check-load-console-after-enter' in self.frames)

    def test_immediate_load_enter_refusal_variants(self):
        for kw in _jt('[{"process_exits":true},{},{"process_exits":true,"copy_fails":true}]'):
            with self.subTest(**kw):
                self.setUp()
                process_exits = kw.get('process_exits', False)
                copy_fails = kw.get('copy_fails', False)
                owner = _wf(self.ess.parent / 'OwnerSave.ess', b'owner save')
                orig_guard = self.sender.guard
                self.sender.guard = lambda: (_ for _ in ()).throw(wq.ForegroundLost('game exited' if process_exits else 'focus lost')) if self.load_crashes() else orig_guard()
                with po(wq.shutil, 'copyfileobj', wraps=wq.shutil.copyfileobj) as copier:
                    if copy_fails:
                        copier.side_effect = OSError('evidence copy failed')
                    res = self.run_check(process_alive=lambda: not (process_exits and self.load_crashes()))
                at((load := sub2(res, 'commands', 'load'))['enter_attempted'] and load['enter_sent']
                    and ((load['status'], res['status'], rbytes(owner)) == ('REFUSED_FOREGROUND', 'UNVERIFIED', b'owner save')))
                if copy_fails:
                    _eq('QA_SAVE_CLEANUP_UNCERTAIN', 'LOAD_INPUT_REFUSED_FOREGROUND', 'UNCERTAIN', [], b'save contents' * 4000, b'cosave', res['reason'],
                        sub2(res, 'cleanup', 'prior_reason'), sub2(res, 'crash_evidence', 'status'), sub2(res, 'cleanup', 'removed'), rbytes(self.ess),
                        self.skse().read_bytes())
                else:
                    _eq('LOAD_INPUT_REFUSED_FOREGROUND', 'VERIFIED', {str(self.ess), str(self.skse())}, res['reason'],
                        sub2(res, 'crash_evidence', 'status'), plks((recs := sub2(res, 'crash_evidence', 'files')), 'source'))
                    at(all((r['verified'] and r['source_sha256'] == r['copy_sha256'] == hashlib.sha256(rbytes(r['copy'])).hexdigest() for r in recs))
                        and (not (self.ess.exists() or self.skse().exists())))

    def test_load_crash_copy_failures_and_evidence_guards(self):
        _t0 = self.skse
        _s1 = self.run_check
        owners = [_wf(self.ess.parent / n, b'owner data') for n in ('MyRealSave.ess', 'MyRealSave.skse', _QSN + '2.ess', _QSN + '.ess.bak',
            _QSN + '.skse.bak', 'ModOpsQA_SaveCheck.ess')] + [_wf(self.ctx.profile_dir / 'save-backups' / (_QSN + '.ess'), b'owner data')]
        for path, delta, data in (logs := [(self.ctx.ini / 'SKSE/crash-old.log', -90, b'previous launch'),
            (self.ctx.ini / 'SKSE/crash-first.log', -40, b'first log'), (self.ctx.mo2 / 'overwrite/SKSE/crash-newest.log', -20, b'newest launch crash')]):
            os.utime(_wf(path, data), (self.clock.base + delta,) * 2)
        ev = (res := _s1(health_check=self.load_crashes))['crash_evidence']
        ae(('FAIL', 'GAME_HEALTH_FAILED_DURING_LOAD', 'VERIFIED', str((directory := (self.run_dir / 'save-check-crash'))), 'VERIFIED',
            {self.ess.name, _t0().name, sub2(logs, -1, 0).name}), (*gv(res, 'status reason'), *gv(ev, 'status directory'), sub2(res, 'cleanup', 'status'),
            {p.name for p in directory.iterdir()}))
        expected = {str(self.ess): b'save contents' * 4000, str(_t0()): b'cosave', str(sub2(logs, -1, 0)): sub2(logs, -1, 2)}
        for r in ev['files']:
            c = expected[r['source']]
            d = hashlib.sha256(expected[r['source']]).hexdigest()
            ae((True, len(c), d, d, c, float, int), (*gv(r, 'verified size source_sha256 copy_sha256'), rbytes(r['copy']), type(r['mtime']),
                type(r['mtime_ns'])))
        at(not self.ess.exists() and (not _t0().exists()) and all((p.read_bytes() == b'owner data' for p in owners))
            and all((p.read_bytes() == data for p, _, data in logs)))
        self.setUp()
        orig_hash = wq.hash_file
        with po(wq, 'hash_file', se=lambda p: '0' * 64 if Path(p).parent.name == 'save-check-crash' and Path(p).suffix == '.skse' else orig_hash(p)):
            r1 = _s1(health_check=self.load_crashes)
        cosave = next((r for r in sub2(r1, 'crash_evidence', 'files') if r['source'].endswith('.skse')))
        ae(('UNVERIFIED', 'QA_SAVE_CLEANUP_UNCERTAIN', 'UNCERTAIN', 'GAME_HEALTH_FAILED_DURING_LOAD', [], b'save contents' * 4000, b'cosave', 'UNCERTAIN'),
            (*gv(r1, 'status reason'), *gv(r1['cleanup'], 'status prior_reason removed'), self.ess.read_bytes(), _t0().read_bytes(),
            sub2(r1, 'crash_evidence', 'status')))
        at(not cosave['verified'] and cosave['source_sha256'] == hashlib.sha256(b'cosave').hexdigest() != cosave['copy_sha256'])
        self.setUp()
        with po(wq.shutil, 'copyfileobj', se=OSError('copy refused')):
            r2 = _s1(health_check=self.load_crashes)
        at((r2['reason'], sub2(r2, 'cleanup', 'removed')) == ('QA_SAVE_CLEANUP_UNCERTAIN', []) and self.ess.exists() and _t0().exists()
            and all((not r['verified'] and 'copy refused' in r['error'] for r in sub2(r2, 'crash_evidence', 'files'))))
        self.setUp()

        def changing_cosave():
            if self.load_crashes():
                c = self.skse()
                put(c, rbytes(c) + b'still writing')
                os.utime(c, (self.clock.epoch() + 0.5,) * 2)
        self.clock.on_advance = changing_cosave
        r3 = _s1(health_check=self.load_crashes)
        cosave_p = _t0()
        at(r3['reason'] == 'QA_SAVE_CLEANUP_UNCERTAIN' and self.ess.exists() and cosave_p.exists()
            and (not (self.run_dir / 'save-check-crash' / cosave_p.name).exists()) and ('stable observation' in next((r for r in sub2(r3, 'crash_evidence',
            'files') if r['source'] == str(cosave_p)))['error']))
        _eq('QA_SAVE_CLEANUP_UNCERTAIN', b'changed after stable observation', False,
            self._fresh(health_check=lambda: (self.ess.write_bytes(b'changed after stable observation'),
            True)[1] if self.load_crashes() else False)['reason'], rbytes(self.ess), (self.run_dir / 'save-check-crash' / self.ess.name).exists())
        self.setUp()
        existing = _wf(self.run_dir / 'save-check-crash' / self.ess.name, b'earlier evidence')
        _eq('QA_SAVE_CLEANUP_UNCERTAIN', b'earlier evidence', True, True, _s1(health_check=self.load_crashes)['reason'], rbytes(existing),
            self.ess.exists(), _t0().exists())
        self.setUp()
        os.utime((old := _wf(self.ctx.ini / 'SKSE/crash-old.log', b'previous launch')), (self.clock.base - 120,) * 2)
        _eq('GAME_HEALTH_FAILED_DURING_LOAD', None, b'previous launch', False, (r6 := _s1(health_check=self.load_crashes))['reason'],
            sub2(r6, 'crash_evidence', 'crash_log'), rbytes(old), (self.run_dir / 'save-check-crash' / old.name).exists())
        self.setUp()
        owner = _wf(self.ctx.ini / 'owner.skse', b'owner co-save')
        probe = self.ctx.ini / 'symlink-probe'
        try:
            probe.symlink_to(owner)
        except OSError as exc:
            self.skipTest(f'symlinks unavailable: {exc}')
        probe.unlink()
        orig_key = self.sender.key
        cosave_s = _t0()
        self.sender.key = lambda name, h=80: (orig_key(name, h), (cosave_s.unlink(), cosave_s.symlink_to(owner)) if name == 'Enter'
            and self.load_crashes() else None)
        r7 = _s1(health_check=self.load_crashes)
        rec7 = next((r for r in sub2(r7, 'crash_evidence', 'files') if r['source'] == str(cosave_s)))
        at(r7['reason'] == 'QA_SAVE_CLEANUP_UNCERTAIN' and cosave_s.is_symlink() and self.ess.exists()
            and (not (self.run_dir / 'save-check-crash' / cosave_s.name).exists()) and (owner.read_bytes() == b'owner co-save') and (not rec7['verified'])
            and (rec7['source_sha256'] is None) and ('symlink preserved' in rec7['error']))

    def test_console_open_night_gray_and_noise_tolerance_cases(self):
        _t0 = self._fresh
        ev1 = sub2((r1 := _t0(lambda l, o: sample_frame('save-check-save-console-before') if l.endswith(('console-open',
            'console-open-paused')) else o(l))), 'commands', 'save')
        ae(_jt('["UNVERIFIED","SAVE_INPUT_CONSOLE_NOT_OPEN","REFUSED","CONSOLE_NOT_OPEN",0.0,1,[],false,false]'),
            (*gv(r1, 'status reason'), *gv(ev1, 'status reason open_grid_delta'), self.sender.sent, self.sender.commands, 'typed' in ev1['screenshots'],
            self.ess.exists()))
        for night, gray in _jl('[[false,false],[true,true]]'):
            r2 = _t0(setup=lambda n=night, g=gray: (setattr(self, 'night', n), setattr(self.sender, 'gray_panel', g),
                setattr(self.sender, 'in_console', True)))
            if night:
                at(sum((a - b for a, b in zip(sub2(sample_frame('c', console=False, night=True), 'image', 'grid'),
                    sub2(sample_frame('o', console=True, night=True, gray_panel=True), 'image', 'grid')))) / 144 < -1.5)
            at((*gv(r2, 'status reason'), sub2((ev2 := sub2(r2, 'commands', 'save')), 'before_world_proof', 'verified'), self.sender.keys,
                self.sender.commands, self.ess.exists()) == _jt('["UNVERIFIED","SAVE_INPUT_CONSOLE_STATE_UNCERTAIN",false,[],[],false]')
                and sub2(ev2, 'before_world_proof', 'grid_delta') > 1.5)
        ev_g = sub2((r_g := _t0(setup=lambda: (setattr(self, 'night', True), setattr(self.sender, 'gray_panel', True)))), 'commands', 'save')
        at((r_g['status'], sub2(ev_g, 'console_open_proof', 'direction'), sub2(ev_g, 'before_world_proof', 'verified'),
            sub2(ev_g, 'console_open_proof', 'reason'), sub2(ev_g, 'console_close_proof',
            'closed')) == _jt('["PASS","brightening",true,"OPEN_PROOF",true]') and ev_g['open_signed_grid_delta'] > 0, r_g)
        p0 = sub2((r0 := _t0()), 'commands', 'save')['before_world_proof']
        ae(('PASS', True, 0.0, 1.0, 'world_qa_final', 'CLOSED_WORLD_REFERENCE_MATCH', False, ['save ' + _QSN, 'load ' + _QSN]),
            (r0['status'], *gv(p0, 'verified grid_delta grid_correlation source reason'), 'before_motion' in sub2(r0, 'commands', 'save')['screenshots'],
            self.sender.commands))
        for delta, proof_key, extra in _jl('[[0.48,"before_world_proof",false],[0.558,"before_closed_world_proof",true]]'):
            with self.subTest(delta=delta):
                res = _t0(lambda l, o, d=delta: ((f := o(l)), f['image'].update(grid=[v + d for v in sub2(f, 'image', 'grid')],
                    mean_luma=sub2(f, 'image', 'mean_luma') + d), f)[0] if l == 'save-check-save-console-before' else o(l))
                at((res['status'], (proof := sub2(res, 'commands', 'save')[proof_key])['verified'], proof['grid_delta']) == ('PASS', True, delta)
                    and proof['grid_correlation'] >= 0.9, res)
                if extra:
                    ae(3, self.sender.keys.count('Grave'))
    _mirror_before_load = lambda self: self._patch_capture(lambda l, o: ((f := o(l)),
        f['image'].__setitem__('grid', [v for r in range(9) for v in reversed(sub2(f, 'image', 'grid')[r * 16:r * 16 + 16])]),
        f)[0] if l == 'save-check-before-load' else o(l))

    def _mirror_before_save(self, native_world):
        ref = self.closed_world_reference()
        g = sub2(ref, 'frame', 'image')['grid']
        sub2(ref, 'frame', 'image')['grid'] = [v for r in range(9) for v in reversed(g[r * 16:r * 16 + 16])]
        if native_world is not None:
            ref['native_world'] = native_world
        return self.run_check(closed_world_reference=ref)

    def test_flowing_river_and_moving_actor_native_world_gates(self):
        p1 = sub2((r1 := self._fresh(lambda l, o: water_like_frame(o(l)) if l == 'save-check-save-console-before' else o(l))), 'commands',
            'save')['before_closed_world_proof']
        at((r1['status'], *gv(p1, 'verified min_correlation reason'), 'max_delta' in p1, self.sender.commands) == ('PASS', True, 0.85,
            'CLOSED_WORLD_REFERENCE_MATCH', False, ['save ' + _QSN, 'load ' + _QSN]) and 0.93 <= p1['grid_correlation'] <= 0.96, p1)
        self.assertAlmostEqual(4.8, p1['grid_delta'], places=3)
        p2 = (r2 := self._fresh(lambda l, o: water_like_frame(o(l)) if l in {'save-check-before-load',
            'save-check-load-console-before'} else o(l)))['preload_closed_world_proof']
        at((r2['status'], p2['verified'], sub2(sub2(r2, 'commands', 'load'), 'before_world_proof', 'verified'),
            self.sender.keys.count('Grave')) == _jt('["PASS",true,true,3]') and 0.93 < p2['grid_correlation'] < 0.96, p2)
        self.assertAlmostEqual(4.8, p2['grid_delta'], places=3)
        p3 = (r3 := self._fresh(setup=self._mirror_before_load,
            post_load_state=_MM(return_value=self.postload_native_state())))['preload_closed_world_proof']
        at(p3['grid_correlation'] < _f0 and p3['verified'] and p3['panel_absent'] and p3['native_world_observed'] and (r3['status'] == 'PASS'), p3)
        self.setUp()
        p4 = sub2((r4 := self._mirror_before_save(lambda: True)), 'commands', 'save')['before_closed_world_proof']
        at(p4['grid_correlation'] < _f0 and p4['verified'] and p4['panel_absent'] and p4['native_world_observed'] and (r4['status'] == 'PASS'), p4)
        for nw in (None, lambda: False):
            with self.subTest(native_world=nw):
                self.setUp()
                ae(_jt('["UNVERIFIED","SAVE_INPUT_CONSOLE_STATE_UNCERTAIN",[],[]]'),
                    ((res := self._mirror_before_save(nw))['status'], res['reason'], self.sender.keys, self.sender.commands))

    def test_panel_absent_near_black_overlay_drift_and_walk_gate_refusals(self):
        self._patch_capture(lambda l, o: ((f := o(l)), f['image'].update(grid=[v * 0.1 for v in sub2(f, 'image', 'grid')],
            mean_luma=round(sum((v * 0.1 for v in sub2(f, 'image', 'grid'))) / 144, 2)), f)[0] if l == 'save-check-save-console-before' else o(l))
        p = sub2((r := self._mirror_before_save(lambda: True)), 'commands', 'save')['before_closed_world_proof']
        at(p['panel_absent'] and p['native_world_observed'] and (not p['frame_not_black']) and (not p['verified'])
            and ((*gv(r, 'status reason'), self.sender.keys) == _jt('["UNVERIFIED","SAVE_INPUT_CONSOLE_STATE_UNCERTAIN",[]]')), p)
        for probe in (_MM(return_value=self.postload_native_state(menu_blocked=True)), None, _MM(side_effect=wq.NativeQAError('no state'))):
            with self.subTest(probe=probe):
                res = self._fresh(setup=self._mirror_before_load, post_load_state=probe)
                ae(('UNVERIFIED', 'LOAD_INPUT_CONSOLE_STATE_UNCERTAIN', False, ['save ' + _QSN], 2),
                    (*gv(res, 'status reason'), sub2(res, 'preload_closed_world_proof', 'native_world_observed'), self.sender.commands,
                    self.sender.keys.count('Grave')))
        ae(_jt('["UNVERIFIED","SAVE_INPUT_CONSOLE_STATE_UNCERTAIN",[],[]]'), ((r1 := self._fresh(lambda l,
            o: panel_overlay_frame(o(l)) if l == 'save-check-save-console-before' else o(l)))['status'], r1['reason'], self.sender.keys,
            self.sender.commands))
        for key in ('before_closed_world_proof', 'before_world_proof'):
            at(not sub2(sub2(r1, 'commands', 'save'), key, 'verified') and sub2(sub2(r1, 'commands', 'save'), key, 'grid_correlation') < _f0
                and (sub2(sub2(r1, 'commands', 'save'), key, 'grid_delta') > 1.5))
        _eq('UNVERIFIED', 'LOAD_INPUT_CONSOLE_STATE_UNCERTAIN', False, ['save ' + _QSN], 2, False,
            (r2 := self._fresh(lambda l, o: (setattr(self.sender, 'sent', self.sender.sent + 1),
            o(l))[1] if l == 'save-check-before-load' else o(l)))['status'], r2['reason'], sub2(r2, 'preload_closed_world_proof', 'verified'),
            self.sender.commands, self.sender.keys.count('Grave'), self.ess.exists())
        p3 = sub2((r3 := self._fresh(lambda l, o: {**o(l), 'image': {**o(l)['image'],
            'grid': [v + (-1.4 if i % 2 else 1.4) for i, v in enumerate(sub2(o(l), 'image', 'grid'))]}} if l == 'save-check-save-console-before' else o(l),
            setup=lambda: setattr(self, 'night', True))), 'commands', 'save')['before_world_proof']
        at(p3['grid_delta'] <= 1.5 and p3['grid_correlation'] < _f0 and ((*gv(r3, 'status reason'),
            self.sender.keys) == _jt('["UNVERIFIED","SAVE_INPUT_CONSOLE_STATE_UNCERTAIN",[]]')))
        for gate in wq.CONSOLE_REQUIRED_WALK_CHECKS:
            with self.subTest(gate=gate):
                ref = self.closed_world_reference()
                ref['walk_checks'][gate] = False
                res = self.run_check(closed_world_reference=ref)
                ae(_jt('["UNVERIFIED","SAVE_INPUT_CONSOLE_STATE_UNCERTAIN",false,[]]'),
                    (*gv(res, 'status reason'), sub2(sub2(res, 'commands', 'save'), 'before_world_proof', 'walk_checks')[gate], self.sender.keys))
        ae(_jt('["UNVERIFIED","SAVE_INPUT_CONSOLE_STATE_UNCERTAIN",[]]'),
            ((r_fail := self.run_check(closed_world_reference=self.closed_world_reference() | {'world_qa_passed': False}))['status'], r_fail['reason'],
            self.sender.keys))
        self.sender.sent += 1
        p_inp = sub2((r_inp := self.run_check(closed_world_reference=self.closed_world_reference())), 'commands', 'save')['before_world_proof']
        ae(_jt('["UNVERIFIED","SAVE_INPUT_CONSOLE_STATE_UNCERTAIN",false,"CONSOLE_STATE_UNCERTAIN",[],[]]'),
            (*gv(r_inp, 'status reason'), *gv(p_inp, 'verified reason'), self.sender.keys, self.sender.commands))
        for kind in _jl('["pid","frame","none"]'):
            with self.subTest(kind=kind):
                self.setUp()
                ref = self.closed_world_reference()
                res = self.run_check(closed_world_reference=None if kind == 'none' else ref | {'pid': 9999} if kind == 'pid' else ref | {'frame': {'error': 'MISSING_WORLD_QA_FINAL'}})
                ae(_jt('["UNVERIFIED","SAVE_INPUT_CONSOLE_STATE_UNCERTAIN",[]]'), (*gv(res, 'status reason'), self.sender.keys))

    def test_preload_animated_noise_close_and_run17_panels(self):
        _0 = self._fresh
        for label, preload_ok in _jl('[["save-check-before-load",false],["save-check-load-console-before",true]]'):
            with self.subTest(label=label):
                res = _0(lambda l, o, target=label: panel_overlay_frame(o(l)) if l == target else o(l))
                pr = sub2(res, 'commands', 'load')['before_world_proof'] if preload_ok else res['preload_closed_world_proof']
                at((*gv(res, 'status reason'), sub2(res, 'preload_closed_world_proof', 'verified'), self.sender.commands, self.sender.keys.count('Grave'),
                    self.ess.exists()) == ('UNVERIFIED', 'LOAD_INPUT_CONSOLE_STATE_UNCERTAIN', preload_ok, ['save ' + _QSN], 2, False) and pr['grid_correlation'] < _f0
                    and (not preload_ok or not pr['verified']))
        r1 = _0(lambda l, o: ((f := o(l)), f['image'].update(grid=[v + (4.0 if i % 2 else 0.0) for i, v in enumerate(sub2(f, 'image', 'grid'))],
            mean_luma=sub2(f, 'image', 'mean_luma') + 2.0), f)[0] if l.endswith('console-open-paused') else o(l))
        at((*gv(r1, 'status reason'), self.sender.keys, self.sender.commands) == _jt('["UNVERIFIED","SAVE_INPUT_CONSOLE_STATE_UNCERTAIN",["Grave"],[]]')
            and sub2(sub2(r1, 'commands', 'save'), 'console_open_proof', 'paused_grid_delta') > 1.44)
        ev = sub2((r2 := _0(setup=lambda: setattr(self, 'night', True))), 'commands', 'save')
        at(r2['status'] == 'PASS' and 2.8 < ev['open_grid_delta'] < 7.3 and (ev['open_grid_delta'] < wq.WORLD_MIN_GRID_CHANGE)
            and (ev['open_signed_grid_delta'] < 0) and (ev['open_grid_delta'] > sub2(ev, 'console_open_proof',
            'threshold') > 3 * wq.CONSOLE_STILL_GRID_NOISE), r2)
        r3 = _0(lambda l, o: ((f := sample_frame('save-check-save-console-before')),
            f['image'].update(grid=[v - 0.48 for v in sub2(f, 'image', 'grid')], mean_luma=sub2(f, 'image', 'mean_luma') - 0.48),
            f)[0] if l.endswith(('console-open', 'console-open-paused')) else o(l))
        at((*gv(r3, 'status reason'), self.sender.keys, self.sender.commands) == _jt('["UNVERIFIED","SAVE_INPUT_CONSOLE_NOT_OPEN",["Grave"],[]]')
            and sub2(r3, 'commands', 'save')['open_grid_delta'] < 1.5)
        ev4 = sub2((r4 := _0(setup=lambda: setattr(self.sender, 'close_blocked', True))), 'commands', 'save')
        at((*gv(r4, 'status reason'), *gv(ev4, 'status reason close_strategy'), sub2(ev4, 'console_close_proof', 'closed'), self.sender.commands,
            self.sender.in_console) == ('UNVERIFIED', 'SAVE_INPUT_CONSOLE_LEFT_OPEN', 'REFUSED', 'CONSOLE_LEFT_OPEN', 'guarded_grave_verified', False,
            ['save ' + _QSN], True) and sub2(ev4, 'screenshots', 'closed') and (not self.ess.exists()) and (not self.skse().exists()))
        ld5 = sub2((r5 := _0()), 'commands', 'load')
        at((r5['status'], ld5['close_strategy'], self.sender.keys.count('Grave'), self.sender.in_console, sub2(ld5, 'console_close_proof', 'after_load')['closed'],
            sub2(ld5, 'console_close_proof', 'post_20s')['closed']) == _jt('["PASS","load_auto_close_verify_after_world",3,false,true,true]')
            and 'close_key_s' not in ld5['timings'] and ('closed' not in ld5['screenshots']))
        ae(_jt('["FAIL","CONSOLE_LEFT_OPEN","SENT",false,3,true,false]'), ((r6 := _0(setup=lambda: setattr(self.sender, 'load_keeps_console',
            True)))['status'], r6['reason'], sub2(r6, 'commands', 'load')['status'],
            sub2(sub2(r6, 'commands', 'load'), 'console_close_proof', 'after_load')['closed'], self.sender.keys.count('Grave'), self.sender.in_console, self.ess.exists()))
        proofs = sub2((r7 := _0(lambda l,
            o: real_save_frame('after17') if l == 'save-check-after-load' else real_save_frame('post17') if l == 'save-check-post-20s' else o(l))),
            'commands', 'load')['console_close_proof']
        at(gv(r7, 'status reason') == ('PASS', 'SAVE_RELOAD_VERIFIED') and sub2(r7, 'post_load_checks', 'frame_grid_delta') > 1 and (not self.ess.exists()), r7)
        for stage in ('after_load', 'post_20s'):
            ae(_jt('[true,"CLOSED_VERIFIED","current_frame_panel_region",false]'),
                (sub2(proofs, stage, 'closed'), sub2(proofs, stage, 'reason'), sub2(proofs, stage, 'method'), sub2(proofs, stage, 'panel_detected')),
                proofs[stage])
        for name in _jl('["open17","typed17","open16","typed16"]'):
            with self.subTest(name=name):
                at(((p := wq._postload_console_panel_proof(real_save_frame(name)))['reason'],
                    *gv(p, 'closed panel_detected')) == _jt('["CONSOLE_LEFT_OPEN",false,true]') and p['separator_band_ratio'] < 0.5
                    and (p['bottom_to_top_ratio'] < 0.3) and (p['separator_step'] > 10), p)

    @staticmethod
    def postload_native_state(**updates):
        return mk('schema pid command request_id ok ready control_map_present movement_controls_enabled menu_blocked first_person third_person',
            'modops.qa-control.v1', 4242, 'state', '1' * 32, True, True, True, True, False, True, False) | updates

    def test_native_postload_and_open_console_blocks_pass(self):
        _t0 = self.postload_native_state
        river = real_save_frame('after17')
        river['image']['grid'] = [row for row in _jt('[55.547,39.782,45.629,36.752,41.999,36.113,31.64,30.074,29.099]') for _ in range(16)]
        at(wq._postload_console_panel_proof(river)['panel_detected'])
        p1 = _MM(side_effect=[_t0(), _t0(request_id='2' * 32)])
        c1 = sub2((r1 := self._fresh(lambda l, o: river if l == 'save-check-after-load' else o(l), post_load_state=p1)), 'commands',
            'load')['console_close_proof']
        ae(_jt('["PASS","SAVE_RELOAD_VERIFIED",2,true,true,true,3]'), (*gv(r1, 'status reason'), p1.call_count,
            sub2(c1, 'after_load', 'panel_diagnostic')['panel_detected'], sub2(c1, 'after_load', 'closed'), sub2(c1, 'post_20s', 'closed'),
            self.sender.keys.count('Grave')))
        c2 = sub2((r2 := self._fresh(post_load_state=_MM(side_effect=[_t0()] + [_t0(request_id='2' * 32, menu_blocked=True)] * 16))), 'commands',
            'load')['console_close_proof']
        ae(_jt('["FAIL","POSTLOAD_NATIVE_STATE_UNVERIFIED",true,false,false,3]'),
            (*gv(r2, 'status reason'), sub2(c2, 'after_load', 'closed'), sub2(c2, 'post_20s', 'closed'),
            sub2(c2, 'post_20s', 'panel_diagnostic')['panel_detected'], self.sender.keys.count('Grave')))
        r3 = self._fresh(post_load_state=(p3 := _MM(return_value=_t0(pid=4243))))
        ae(_jt('["FAIL","POSTLOAD_NATIVE_STATE_UNVERIFIED",3]'), (*gv(r3, 'status reason'), self.sender.keys.count('Grave')))
        p3.assert_called_once_with()
        self.setUp()
        orig_guard = self.sender.guard
        focus_lost = False
        self.sender.guard = lambda: (_ for _ in ()).throw(wq.ForegroundLost('End of native read')) if focus_lost else orig_guard()

        def read_then_lose():
            nonlocal focus_lost
            focus_lost = True
            return self.postload_native_state()
        _eq(_jt('["FAIL","POSTLOAD_NATIVE_STATE_UNVERIFIED","End of native read",false]'), _jt('["FAIL","POSTLOAD_NATIVE_STATE_UNVERIFIED",false]'),
            ((r4 := self.run_check(post_load_state=read_then_lose))['status'], r4['reason'],
            sub2(sub2(r4, 'commands', 'load'), 'console_close_proof', 'after_load')['error'], self.ess.exists()),
            ((r5 := self._fresh(post_load_state=_MM(side_effect=OSError('Native reply unavailable'))))['status'], r5['reason'], self.ess.exists()
            or self.skse().exists()))
        for idx, (label, frame_fn) in enumerate((('save-check-after-load', lambda: real_save_frame('typed16')),
            ('save-check-post-20s', lambda: real_save_frame('open17')), ('save-check-post-20s',
            lambda: sample_frame('save-check-post-20s', console=True)))):
            with self.subTest(idx=idx, label=label):
                self.setUp()
                self._patch_capture(lambda step, o, t=label, fn=frame_fn: fn() if step == t else o(step))
                ld = sub2((res := self.run_check(run_dir=self.run_dir.with_name(f'20261116-12000{idx}'))), 'commands', 'load')['console_close_proof']
                ae(_jt('["FAIL","CONSOLE_LEFT_OPEN",false,"current_frame_panel_region",false]'),
                    (*gv(res, 'status reason'), sub2(ld, (target := ('after_load' if label == 'save-check-after-load' else 'post_20s')), 'closed'),
                    sub2(ld, target, 'method'), self.ess.exists()))
    _cmd = lambda self, cmd: wq.send_guarded_console_command(self.sender, cmd, capture=self.capture, epoch=self.clock.epoch, clock=self.clock.monotonic,
        sleep=self.clock.sleep, closed_world_reference=self.closed_world_reference())

    def test_console_open_frame_focus_loss_whitelist_and_interkey(self):
        _t0 = self._fresh
        _eq(_jt('["UNVERIFIED","SAVE_INPUT_CONSOLE_NOT_OPEN",null,[],1]'), _jt('["UNVERIFIED","SAVE_INPUT_CONSOLE_NOT_OPEN",[],["Grave"]]'),
            ((r1 := _t0(lambda l, o: {k: v for k, v in o(l).items() if k != 'path'} if l.endswith('console-open') else o(l)))['status'], r1['reason'],
            sub2(sub2(r1, 'commands', 'save'), 'screenshots', 'open'), self.sender.commands, self.sender.sent),
            ((r2 := _t0(lambda l, o: {**o(l), 'path': ''} if l.endswith('console-open') else o(l)))['status'], r2['reason'], self.sender.commands,
            self.sender.keys))
        cmd = sub2((r3 := _t0(setup=lambda: setattr(self.sender, 'lose_at', 'after_open'))), 'commands', 'save')
        ae(_jt('["UNVERIFIED","SAVE_INPUT_REFUSED_FOREGROUND","REFUSED_FOREGROUND","opening",1,[],false]'),
            (*gv(r3, 'status reason'), *gv(cmd, 'status phase'), self.sender.sent, self.sender.commands, self.ess.exists()))
        self.setUp()
        with self.assertRaisesRegex(ValueError, 'fixed QA save/load commands'):
            wq.send_guarded_console_command(self.sender, 'coc riverwood', capture=self.capture, epoch=self.clock.epoch, clock=self.clock.monotonic,
                sleep=self.clock.sleep)
        at((self.sender.sent, self.frames, _QSN) == _jt('[0,[],"modopsqasavecheck"]') and _QSN.isascii() and _QSN.isalpha() and _QSN.islower())
        with po(self.sender, 'chord', se=AssertionError('modifier chord forbidden')) as chord:
            res = self.run_check()
        ae(_jt('["PASS",["save modopsqasavecheck","load modopsqasavecheck"]]'), (res['status'], self.sender.commands), res)
        chord.assert_not_called()
        at(self.sender.keys and {'LShift', 'RShift', 'LControl', 'RControl', 'LCtrl', 'RCtrl', 'LAlt', 'RAlt', 'LWin', 'RWin'}.isdisjoint(self.sender.keys)
            and all((k in {'Grave', 'Enter', 'Space'} or (len(k) == 1 and 'A' <= k <= 'Z') for k in self.sender.keys)))
        for bad_cmd in _jl('["save ModOpsQA_SaveCheck","save modopsqa_savecheck","load modopsqasavecheck_","SAVE modopsqasavecheck","load MODOPSQASAVECHECK"]'):
            with self.subTest(command=bad_cmd):
                self.setUp()
                with self.assertRaisesRegex(ValueError, 'modifier-required'):
                    self._cmd(bad_cmd)
                ae(_jt('[0,[],[],[]]'), (self.sender.sent, self.sender.keys, self.sender.commands, self.frames))
        for future in _jl('["modopsqa_SaveCheck","ModOpsqasavecheck","modopsqa_savecheck"]'):
            with self.subTest(future_name=future):
                self.setUp()
                with pn(wq, 'QA_SAVE_NAME', future), self.assertRaisesRegex(ValueError, 'modifier-required'):
                    self._cmd('save ' + wq.QA_SAVE_NAME)
                _eq(0, [], self.sender.sent, self.frames)
        self.setUp()
        ev = self._cmd((c_str := ('save ' + _QSN)))
        _eq('SENT', len(c_str) - 1, [c_str], 0.6, 1.0, ev['status'], len([v for v in self.clock.sleeps if abs(v - 0.04) < 1e-09]), self.sender.commands,
            sub2(ev, 'timings', 'open_settle_s'), sub2(ev, 'timings', 'after_enter_settle_s'))
        c4 = sub2((r4 := _t0(lambda l, o: {'error': 'SCREENSHOT_PREPARE_FAILED'} if l.endswith('console-typed') else o(l))), 'commands', 'save')
        ae(_jt('["UNVERIFIED","SAVE_INPUT_CONSOLE_TYPED_EVIDENCE_MISSING","REFUSED",null,"SCREENSHOT_PREPARE_FAILED",[]]'),
            (*gv(r4, 'status reason'), c4['status'], sub2(c4, 'screenshots', 'typed'), sub2(c4, 'screenshot_errors', 'typed'), self.sender.commands))
        ev5 = sub2((r5 := _t0(lambda l, o: {'error': 'capture timed out'} if l.endswith('console-after-enter') else o(l),
            setup=lambda: setattr(self.sender, 'make_save', False))), 'commands', 'save')
        at((*gv(r5, 'status reason'), *gv(r5['cleanup'], 'prior_reason status'), *gv(ev5, 'status reason'), sub2(ev5, 'screenshots', 'after_enter'),
            sub2(ev5, 'screenshot_errors',
            'after_enter')) == _jt('["UNVERIFIED","SAVE_FILE_NOT_CREATED","SAVE_INPUT_CONSOLE_LEFT_OPEN","NOT_CREATED","REFUSED","CONSOLE_LEFT_OPEN",null,"capture timed out'
            '"]') and sub2(ev5, 'screenshots', 'typed'))

    def test_lost_load_enter_is_retried(self):
        lost = []

        def flaky(name, hold_ms=80):
            return lost.append(self.sender.keys.append('Enter') or setattr(self.sender, 'sent',
                self.sender.sent + 1)) if name == 'Enter' and ''.join(self.sender.buffer) == 'load ' + _QSN and (not lost) else FakeConsole.key(self.sender,
                name, hold_ms)
        self.sender.key = flaky
        ae(('PASS', ['save ' + _QSN, 'load ' + _QSN], 1), ((res := self.run_check())['status'], self.sender.commands,
            sub2(res, 'commands', 'load')['enter_retries']), res)

    def test_lost_load_enter_retry_frame_reaches_visual_reload(self):
        ae = {'path': 'fake/after-enter.png', 'image': mk('mean_luma spread_luma grid_size grid', 0.001, 0.08, [16, 9], [0.0] * 144)}
        dropped = []
        shots = []

        def key(name, hold_ms=80):
            return dropped.append(self.sender.keys.append(name) or setattr(self.sender, 'sent',
                self.sender.sent + 1)) if name == 'Enter' and (not dropped) and ''.join(self.sender.buffer).startswith('load') else FakeConsole.key(self.sender,
                name, hold_ms)
        self.sender.key = key
        self._patch_capture(lambda l, o: (shots.append(l), ae if l.endswith('load-console-after-enter-retry-1') else o(l))[1])
        self.assertEqual(_jt('["PASS",1,"commands.load.after_enter_loading_frame"]'),
            ((r := self.run_check(signal=False, load_frame=lambda: self.capture('save-check-loading-sample')))['status'],
            sub2(r, 'commands', 'load')['enter_retries'], sub2(r, 'loading_samples', 0)['source']), r)
        self.assertEqual(_jt('["fake/save-check-load-console-after-enter.png","fake/after-enter.png","after_enter_retry_1"]'),
            ((sh := sub2(r, 'commands', 'load')['screenshots'])['after_enter'], sh['after_enter_retry_1'], sub2(r, 'commands', 'load')['final_enter_step']))

    def test_delayed_save_timeout_unstable_and_load_gates(self):
        _t1 = self._fresh
        _t0 = self.skse
        _m0 = self.run_check
        _0 = _QSN
        self.sender.close_blocked, self.sender.delayed_save_seconds = (True, 3.0)
        foreign = _wf(self.ess.parent / 'MyRealSave.ess', b'owner data')
        at(((r1 := _m0())['status'], r1['reason'], sub2(r1, 'commands', 'save')['enter_sent'], sub2(r1, 'cleanup', 'status'),
            sub2(r1, 'cleanup', 'save_observation')['status'], sub2(r1, 'cleanup', 'late_save_stable'), set(sub2(r1, 'cleanup', 'removed')),
            foreign.read_bytes()) == ('UNVERIFIED', 'SAVE_INPUT_CONSOLE_LEFT_OPEN', True, 'VERIFIED', 'STABLE', str(self.ess), {str(self.ess), str(_t0())},
            b'owner data') and (not (self.ess.exists() or _t0().exists())))
        self.sender = FakeConsole(self.ess, self.clock)
        self.clock.on_advance = self.sender.finish_pending_save
        ae('PASS', _m0()['status'])
        self.setUp()
        self.sender.delayed_save_seconds = 3.0
        orig = self._patch_capture(lambda l, o: {'error': 'post-Enter capture failed'} if l.endswith('console-after-enter') else o(l))
        ae(_jt('["UNVERIFIED","SAVE_INPUT_CONSOLE_LEFT_OPEN","STABLE","VERIFIED",false]'),
            ((r2 := _m0())['status'], r2['reason'], sub2(r2, 'cleanup', 'save_observation')['status'], sub2(r2, 'cleanup', 'status'), self.ess.exists()
            or _t0().exists()))
        self.sender, self.capture = (FakeConsole(self.ess, self.clock), orig)
        self.clock.on_advance = self.sender.finish_pending_save
        ae('PASS', _m0()['status'])
        for delay, block, lose, use_ini, exp in ((3.0, False, 'after_save_enter', False,
            _jt('["UNVERIFIED","SAVE_INPUT_REFUSED_FOREGROUND","STABLE","VERIFIED"]')),
            (3.0, True, None, True, _jt('["UNVERIFIED","SAVE_INPUT_CONSOLE_LEFT_OPEN","STABLE","VERIFIED"]')),
            (30.0, True, None, False, _jt('["UNVERIFIED","SAVE_FILE_NOT_CREATED","NOT_WRITTEN","NOT_CREATED"]'))):
            self.setUp()
            self.sender.delayed_save_seconds, self.sender.close_blocked, self.sender.lose_at = (delay, block, lose)
            self.sender.ess = (target := (self.ctx.ini / 'Saves' / (_0 + '.ess') if use_ini else self.ess))
            ae((*exp, False), ((rx := _m0())['status'], rx['reason'], sub2(rx, 'cleanup', 'save_observation')['status'], sub2(rx, 'cleanup', 'status'),
                target.exists() or target.with_suffix('.skse').exists()))
            if lose:
                at(sub2(rx, 'commands', 'save')['enter_attempted'] and sub2(rx, 'commands', 'save')['enter_sent']
                    and (sub2(rx, 'cleanup', 'removed') == [str(target), str(target.with_suffix('.skse'))]))
            elif use_ini:
                ae({str(target), str(target.with_suffix('.skse'))}, set(sub2(rx, 'cleanup', 'removed')))
            else:
                ae('SAVE_INPUT_CONSOLE_LEFT_OPEN', sub2(rx, 'cleanup', 'prior_reason'))
        r6 = _t1(setup=lambda: setattr(self.sender, 'delayed_save_seconds', 7.5))
        ae(('UNVERIFIED', 'QA_SAVE_CLEANUP_UNCERTAIN', 'UNCERTAIN', 'NOT_STABLE', False, True, [str(self.ess), str(_t0())], ['save ' + _0], 1),
            (*gv(r6, 'status reason'), sub2(r6, 'cleanup', 'status'), sub2(r6, 'cleanup', 'save_observation')['status'],
            sub2(r6, 'cleanup', 'absence_verified'), self.ess.is_file(), sub2(r6, 'cleanup', 'preserved_unstable'), self.sender.commands,
            self.sender.keys.count('Enter')))
        self.setUp()
        self.sender.make_save, orig_key = (False, self.sender.key)
        self.sender.key = lambda name, hold_ms=80: (orig_key(name, hold_ms), os.utime(_wf(self.ess, b''), (self.clock.base - 5.0,) * 2) if name == 'Enter'
            and self.sender.commands == ['save ' + _0] else None)
        at((((r7 := _m0())['status'], r7['reason'], *gv(r7['cleanup'], 'status errors'), self.ess.exists(), self.ess.stat().st_size,
            sub2(r7, 'cleanup', 'preserved_unstable'), self.sender.keys.count('Enter')) == ('UNVERIFIED', 'QA_SAVE_CLEANUP_UNCERTAIN', 'UNCERTAIN', [],
            True, 0, [str(self.ess)], 1) and self.ess.stat().st_mtime < self.clock.base)
            and (((r8 := _t1(setup=lambda: setattr(self.sender, 'make_save', False)))['status'], r8['reason'],
            *gv(r8['cleanup'], 'status absence_verified'), self.sender.keys.count('Enter'), self.sender.keys.count('Grave') - 1,
            sub2(r8, 'cleanup', 'prior_reason'), sub2(r8, 'cleanup', 'save_observation')['status'], self.sender.commands,
            self.ess.exists()) == ('UNVERIFIED', 'SAVE_FILE_NOT_CREATED', 'NOT_CREATED', True, 1, 1, 'SAVE_NOT_WRITTEN_AFTER_CONSOLE_TYPED', 'NOT_WRITTEN',
            ['save ' + _0], False) and self.clock.monotonic() >= sub2(r8, 'commands', 'save')['enter_clock'] + 8.0))
        ae(_jt('["FAIL","LOAD_WORLD_TIMEOUT",false,false]'), ((r9 := _t1(signal=False))['status'], r9['reason'], self.ess.exists(), _t0().exists()))
        for lose_at, exp in (('save', _jt('["UNVERIFIED","SAVE_INPUT_REFUSED_FOREGROUND",[]]')),
            ('load', ('UNVERIFIED', 'LOAD_INPUT_REFUSED_FOREGROUND', ['save ' + _0]))):
            ae((*exp, False), ((r_l := _t1(setup=lambda l=lose_at: setattr(self.sender, 'lose_at', l)))['status'], r_l['reason'], self.sender.commands,
                self.ess.exists()))
        self.setUp()
        preserved = [_wf(self.ess.parent / n) for n in (_0 + '2.ess', _0 + '.ess.bak', _0 + '.skse.bak', 'ModOpsQA_SaveCheck.ess',
            'ModOpsQA_SaveCheck.skse', 'modops-owner.skse')] + [_wf(self.ctx.ini / 'Saves/Unrelated.ess')]
        at(((r12 := _m0())['status'], set(sub2(r12, 'cleanup', 'removed'))) == ('PASS', {str(self.ess), str(_t0())})
            and all((rbytes(p) == b'owner' for p in preserved)))
        _eq('UNVERIFIED', 'SAVE_NAME_ALREADY_EXISTS', b"owner's existing save", False,
            (r13 := _t1(setup=lambda: _wf(self.ess, b"owner's existing save")))['status'], r13['reason'], rbytes(self.ess), bool(self.sender.commands))
        ae(_jt('["FAIL","POSTLOAD_WORLD_NOT_STABLE",false]'), ((r14 := _t1(lambda l,
            o: sample_frame('save-check-before-load') if l in {'save-check-after-load', 'save-check-post-20s'} else o(l)))['status'], r14['reason'],
            self.ess.exists()))

    def run_visual_reload(self, load_enter_frame, *, poll_error=None):
        self._patch_capture(lambda l,
            o: load_enter_frame if l == 'save-check-load-console-after-enter' else {'error': poll_error} if l == 'save-check-loading-sample'
            and poll_error else o(l))
        return self.run_check(signal=False, load_frame=lambda: self.capture('save-check-loading-sample'))

    def test_visual_reload_and_history_focus_loss(self):
        seen = iter([{'error': 'SCREENSHOT_BLANK'}, sample_frame('save-check-after-load')])
        self.assertEqual(('PASS', 'loading_then_world_frames'), ((r0 := self.run_check(signal=False, load_frame=lambda: next(seen)))['status'],
            sub2(r0, 'load_signal', 'source')), r0)
        self.setUp()
        at((r1 := self.run_visual_reload({'error': 'SCREENSHOT_BLANK'}))['status'] == 'PASS' and 'save-check-loading-sample' in self.frames
            and ('save-check-post-20s' in self.frames) and (sub2(r1, 'timings', 'post_load_s') >= 20), r1)
        self.setUp()
        r2 = self.run_visual_reload((ae := {'path': 'fake/after-enter.png', 'image': mk('mean_luma spread_luma grid_size grid', 0.00112, 0.07943, [16, 9],
            [0.0] * 144)}))
        at((r2['status'], sub2(r2, 'loading_samples', 0), sub2(r2, 'loading_samples', 1)['visible']) == ('PASS',
            mk('t source pid visible path error', 0.0, 'commands.load.after_enter_loading_frame', self.sender.pid, False, ae['path'], None), True)
            and sub2(r2, 'timings', 'post_load_s') >= 20)
        for frame, poll_err, exp in _jl('[[{"path":"fake/incomplete.png","image":{"mean_luma":0.0,"spread_luma":0.0}},null,"visible"],[{"error":"SCREENSHOT_TOO_LARGE"},null,"cmd'
            's"],[{"error":"SCREENSHOT_BLANK"},"SCREENSHOT_BLANK","base"]]'):
            self.setUp()
            self.assertEqual(('FAIL', 'LOAD_WORLD_TIMEOUT'), gv((rx := self.run_visual_reload(frame, poll_error=poll_err)), 'status reason'))
            if exp == 'visible':
                at(all((s['visible'] for s in rx['loading_samples'])))
            elif exp == 'cmds':
                self.assertEqual(['save ' + _QSN, 'load ' + _QSN], self.sender.commands)
        self.setUp()
        orig = _wf((root := (self.ctx.ini / 'Saves')) / 'ConversationHistory' / (_QSN + '.json'), b'owner baseline')
        new = root / 'DialogueHistory' / (_QSN + '.json')
        md(new.parent)
        initial = wq._qa_history_snapshot(self.ctx)
        snap = wq._qa_history_snapshot
        observed = {}

        def lose_after_read(ctx):
            put(orig, b'game history')
            put(new, b'new game history')
            res = snap(ctx)
            self.sender.lose_at = 'after_save_enter'
            return res
        with po(wq, '_qa_history_snapshot', se=lose_after_read):
            result = self.run_check(history_checkpoint=observed)
        at(result['status'] != 'PASS' and observed == {} and sub2(result, 'commands', 'save')['enter_sent'])
        with self.assertRaisesRegex(OSError, 'differs from the owned save checkpoint'):
            wq._restore_qa_history(initial, observed, game_closed=True, save_command=sub2(result, 'commands', 'save'), run_dir=root / 'evidence')
        self.assertEqual((b'game history', b'new game history'), (rbytes(orig), rbytes(new)))

class SaveHistoryOffline(unittest.TestCase):

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ctx = SimpleNamespace(ini=self.root / 'ini', profile_dir=self.root / 'profile')
        self.original, self.created = (_wf(self.ctx.ini / 'Saves/ConversationHistory' / (wq.QA_SAVE_NAME + '.json'), b'[]'),
            self.ctx.profile_dir / 'saves/DialogueHistory' / (wq.QA_SAVE_NAME + '.json'))
        self.unrelated = _wf(self.created.with_name('owner.json'))
        self.command = {'command': 'save ' + wq.QA_SAVE_NAME, 'enter_sent': True, 'command_at': time.time() - 2}
        self.before = wq._qa_history_snapshot(self.ctx)
    restore = lambda self, *, checkpoint=None, **kwargs: wq._restore_qa_history(self.before,
        wq._qa_history_snapshot(self.ctx) if checkpoint is None else checkpoint, run_dir=self.root / 'run',
        **{'game_closed': True, 'save_command': self.command} | kwargs)

    def test_late_and_missing_and_live_history_cases(self):
        at_save = wq._qa_history_snapshot(self.ctx)
        put(self.created, b"another writer's late creation")
        put(self.original, b"another writer's late change")
        with self.assertRaisesRegex(OSError, 'differs from the owned save checkpoint'):
            self.restore(checkpoint=at_save)
        _eq(b"another writer's late creation", b"another writer's late change", rbytes(self.created), rbytes(self.original))
        self.setUp()
        self.original.unlink()
        with self.assertRaisesRegex(OSError, 'no observed mutation time'):
            self.restore()
        af(self.original.exists())
        self.setUp()
        put(self.original, b'external history')
        for opts in ({'game_closed': False}, {'save_command': {**self.command, 'enter_sent': False}},
            {'save_command': {**self.command, 'command_at': time.time() + 1}}):
            with self.subTest(options=opts), self.assertRaises(OSError):
                self.restore(**opts)
            ae(b'external history', rbytes(self.original))

    @unittest.skipUnless(os.name == 'nt', 'native Windows file exclusion')
    def test_windows_history_restore_locking_and_write_failure(self):
        put(self.original, b'updated history')
        put(self.created, b'new history')
        _eq('RESTORED', b'[]', False, b'owner', {b'updated history', b'new history'}, (restored := self.restore())['status'], rbytes(self.original),
            self.created.exists(), rbytes(self.unrelated), {rbytes(c['copy']) for c in restored['preserved']})
        self.setUp()
        put(self.original, b'new bytes')
        other = _wf(self.original.with_name('alternate.json'), b'untouched')
        with wq._locked_qa_history(self.original, delete=False):
            for fn in (lambda: os.replace(other, self.original), lambda: os.rename(self.original.parent, self.original.parent.with_name('moved')),
                lambda: self.original.write_bytes(b'blocked')):
                self.assertRaises(OSError, fn)
        _eq(b'new bytes', b'untouched', rbytes(self.original), rbytes(other))
        self.setUp()
        put(self.original, b'QA run history')
        rewrite = wq._rewrite_qa_history
        writes = []

        def fail_first(stream, data):
            writes.append(data)
            if len(writes) == 1:
                rewrite(stream, b'partially written')
                raise OSError('injected disk failure')
            rewrite(stream, data)
        with po(wq, '_rewrite_qa_history', se=fail_first), self.assertRaisesRegex(OSError, 'injected disk failure'):
            self.restore()
        _eq([b'[]', b'QA run history'], b'QA run history', writes, rbytes(self.original))

class WorldReportCopyOffline(unittest.TestCase):

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='world-report-copy-')
        self.addCleanup(temp.cleanup)
        self.profile = Path(temp.name, 'profiles/Smoke')
        md(self.profile)
        self.ctx = SimpleNamespace(profile_dir=self.profile)
    _result = lambda self, stamp, reason: mk('status reason evidence evidence_dir', 'UNVERIFIED', reason, {'source': 'offline_fixture'},
        str(self.profile / 'modops-worldqa' / stamp))

    def test_every_run_and_abort_preserve_report(self):
        _v0 = self.profile
        _t9 = _v0
        _t8 = _v0
        _t7 = _v0
        _t6 = _v0
        _t5 = _v0
        _t4 = _v0
        _t3 = _v0
        _t2 = _v0
        _t1 = _v0
        _t0 = _v0
        a = self._result('20261116-060942', 'FIRST_RUN_REASON')
        b = self._result('20261116-061942', 'SECOND_RUN_REASON')
        with po(wq, 'prune_runs', []), po(modops, 'game_save_backup'), po(wq, 'live_world_probe', se=[a, b]):
            wq.world_qa(self.ctx)
            orig = rbytes((first := (_v0 / 'modops-worldqa/20261116-060942/modops-world.json')))
            ae('FIRST_RUN_REASON', _jl(orig)['reason'])
            wq.world_qa(self.ctx)
        at((orig, rbytes((second := (_v0 / 'modops-worldqa/20261116-061942/modops-world.json'))), 'SECOND_RUN_REASON') == (rbytes(first),
            rbytes(_v0 / 'modops-world.json'), rjson(second)['reason']) and orig != rbytes(second))
        failure = self._result('20261116-062042', 'BEFORE_ABORT')
        with po(wq, 'prune_runs', []), po(modops, 'game_save_backup'), po(wq, 'live_world_probe', se=lambda _c, *, holder,
            **_k: (holder.__setitem__('res', failure),
            (_ for _ in ()).throw(RuntimeError('simulated offline abort')))), self.assertRaisesRegex(RuntimeError, 'simulated offline abort'):
            wq.world_qa(self.ctx)
        data = rjson((snap := (_v0 / 'modops-worldqa/20261116-062042/modops-world.json')))
        at((_v0 / 'modops-world.json').read_bytes() == snap.read_bytes() and data['status'] == 'UNVERIFIED' and (data['reason'] == 'BEFORE_ABORT')
            and ('RuntimeError: simulated offline abort' in data['aborted']))

class VerifyGateOffline(FakeMO2, unittest.TestCase):

    def setUp(self):
        super().setUp()
        self.ctx._go_launch_budget = modops.GameLaunchBudget()
        self.ctx._go_report = modops._go_verify_record(argparse.Namespace(play=False, no_world_qa=False, save_check=True))
        self.args.no_world_qa = self.args.play = self.args.world_review = self.args.no_world_review = False
        self.args.save_check, self.args.launch_timeout = (True, 180)
        backup = self.ctx.backup / 'fake-save-backup'
        _wf(backup / 'manifest.json', b'{"schema": "modops.minimal-save-backup.v1", "count": 0}')
        self.ctx._go_launch_budget.backup = backup

    def verify(self, save_status):
        seen = []

        def fake_world(ctx, **kwargs):
            seen.append(kwargs)
            modops.game_launch_claim(ctx)
            modops.game_pid_observed(ctx, {4242})
            return mk('status reason startup profile_restored game_closed ime evidence attempts save_check', 'PASS', 'WORLD_PASS',
                _jl('{"status":"PASS","reason":"STARTUP_PASS"}'), True, True, {'status': 'IME_CLOSED'}, {}, [],
                mk('status reason size timings', save_status, 'SAVE_RELOAD_VERIFIED' if save_status == 'PASS' else 'LOAD_WORLD_TIMEOUT', 12300000,
                {'reload_s': 34}))
        with pm('modops_worldqa.world_qa', se=fake_world), pm('modops_worldqa.advisor_wanted', False), po(modops, 'prune') as prune:
            code = modops.run_one_game_stage(self.ctx, self.args, [])
        return (code, seen, prune)

    def test_save_fail_and_pass_gates(self):
        c1, s1, p1 = self.verify('FAIL')
        ae(_jt('[1,true,"VERIFY_UNVERIFIED","FAIL"]'), (c1, sub2(s1, 0, 'save_check'), self.ctx._go_report['result'],
            sub2(self.ctx._go_report, 'save_check', 'status')))
        p1.assert_not_called()
        self.setUp()
        c2, s2, p2 = self.verify('PASS')
        ae(_jt('[0,true,"VERIFY_PASS"]'), (c2, sub2(s2, 0, 'save_check'), self.ctx._go_report['result']))
        p2.assert_called_once()

class GoSaveCheckSettingOffline(FakeMO2, unittest.TestCase):
    ABSENT = object()

    def dry_go(self, setting=ABSENT, *, flags=()):
        if setting is not self.ABSENT:
            wjson(self.base / 'absent.json', {'save_check': setting})
        else:
            (self.base / 'absent.json').unlink(missing_ok=True)
        seen = []
        resolve = modops._go_save_check_enabled
        out = StringIO()
        err = StringIO()
        argv = ['go', '--profile', 'Smoke', '--mo2', str(self.mo2), '--game-root', str(self.game), '--ini-dir', str(self.ini), '--catalog',
            str(self.base / 'catalog.json'), '--dry-run', *flags]
        with po(modops, 'read_catalogue', []), po(modops, 'build_identity', 'offline'), po(modops, '_go_save_check_enabled', se=lambda a,
            s: (seen.append((v := resolve(a, s))), v)[1]), redirect_stdout(out), redirect_stderr(err):
            code = modops.main(argv)
        return (code, seen, out.getvalue(), err.getvalue())

    def test_go_save_check_settings(self):
        for setting, flags, exp_seen, inc, exc in ((True, (), [True], ('[save-check] enabled by local-settings', 'DRY-RUN'), ()),
            (self.ABSENT, (), [False], (), ('[save-check] enabled',)), (False, (), [False], (), ('[save-check] enabled',)),
            (True, ('--no-save-check',), [False], (), ('[save-check] enabled', '[save-check] ignored')),
            (True, ('--no-world-qa',), [False], ('[save-check] ignored outside VERIFY',), ()),
            (True, ('--save-check',), [True], ('[save-check] enabled by --save-check',), ('[save-check] enabled by local-settings',))):
            with self.subTest(setting=setting, flags=flags):
                code, seen, out, err = self.dry_go(setting, flags=flags)
                at((code, seen, err) == (0, exp_seen, '') and all((s in out for s in inc)) and all((s not in out for s in exc)))
                if flags == ('--no-world-qa',):
                    ae(1, out.count('[save-check] ignored outside VERIFY'))
        for bad in _jl('["true",1,null,{}]'):
            with self.subTest(bad_value=bad):
                code, seen, out, err = self.dry_go(bad)
                at(code == 1 and seen == [] and ('local-settings save_check must be boolean' in err) and ('DRY-RUN' not in out))
