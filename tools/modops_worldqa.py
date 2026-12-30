import ctypes, datetime as dt
from base64 import b64decode as _b64
from contextlib import ExitStack
from ctypes import Union, c_byte, c_ubyte, create_unicode_buffer, memset, string_at
from ctypes.wintypes import DWORD, RECT
from math import hypot as _hypot, isfinite as _isfin, pi as _pi, sqrt as _sqrt
from stat import S_ISLNK, S_ISREG
from statistics import mean as _mean, median as _med, pstdev as _pstdev
from subprocess import TimeoutExpired
from threading import Condition, Lock, Semaphore, Thread
import modops_visits
from modops_shared import use_shared, wapi
use_shared(globals())
from modops_size import SMOKE
from modops_win32 import apis as _apis, dll as wdll
from modops_visits import VISIT_COMMANDS as _vis_VISIT_COMMANDS, run_visit as _vis_run_visit
from modops_conflicts import profile_mods
_WQ = load_consts(globals(), 'worldqa')
AUTOSAVE_OFF = {(s, k): v for s, k, v in _WQ['autosave_off']}
FREEZING = b'VM is freezing...'
THAWING = b'VM is thawing...'
DRIVER_ERRORS = (OSError, ValueError, UnicodeError, TimeoutExpired)
QA_COC_ROOT = pres(__file__).with_name('qa_coc')
QA_COC_SOURCE = QA_COC_ROOT / 'ModOpsQACoc.cpp'
QA_COC_BUILT_DLL = QA_COC_ROOT / 'dist/ModOpsQACoc.dll'
_INPUT_TYPES = None

def _mad(a, b):
    return sum((abs(x - y) for x, y in zip(a, b))) / len(a)

def _uerr(e):
    return {'status': 'UNVERIFIED', 'error': str(e)}

def _sp(d, s='PASS'):
    return geq(d, 'status', s)

def _ns(d, s='PASS'):
    return gne(d, 'status', s)

def _fl(r, **kw):
    return st_r('FAIL', r, **kw)

def _ps(r, **kw):
    return st_r('PASS', r, **kw)

def _all_is(d, ks):
    return all((is_bool(d.get(k[1:])) if k[0] == '?' else d.get(k[1:]) is False if k[0] == '!' else d.get(k) is True for k in ks.split()))

def _win_ok(w):
    return _all_is(w, 'window_found !hung')

def _w(d):
    def s(k, *v):
        upd_k(d, k, *v)
        return v[-1]
    return s

def _os(ok, m):
    if not ok:
        raise OSError(m)

def _tc(fn, *a):
    try:
        return fn(*a)
    except Exception:
        return None

def _t1(e, fn, *a):
    try:
        return fn(*a)
    except e:
        return None

def _to(e, on, fn, *a):
    try:
        return fn(*a)
    except e as exc:
        return on(exc)

def _init(o, j, ks='', *vs):
    o.__dict__ |= mku(_jl(j), ks, *vs)

def _fresh(p, since, read=None, d=None):
    try:
        return (read(p) if read else rtext(p, 'utf-8-sig')) if fmtime(p) >= since else d
    except _E_OV:
        return d

def _thr(fn, name=None):
    t = Thread(target=fn, name=name, daemon=True)
    t.start()
    return t

def _nap(clk, slp, dl, cap):
    slp(_cl(dl - clk(), 0.0, cap))

def _pg(d, ks):
    return {k: d.get(k) for k in ks.split()}

def _fnum(v):
    return is_int(v) or (type(v) is float and _isfin(v))

def _try_or(fn, default=None, exc=_E_OV, on_err=None):
    return try_or(fn, default, exc, on_err=on_err)

def _must(ok, err, cls=None, status=None):
    if not ok:
        raise cls(err) if cls else ActionQAError(err, status) if status else ActionQAError(err)

def _pearson(xs, ys):
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    return sum(((x - mx) * (y - my) for x, y in zip(xs, ys))) / _sqrt(vx * vy) if (vx := sum(((x - mx) ** 2 for x in xs))) >= 1e-08 and (
        vy := sum(((y - my) ** 2 for y in ys))) >= 1e-08 else None

def _qa_step_guard(sender, started, budget_s, focus_wait_s, health_check, window_state, clock, sleep, budget_exc):
    if clock() - started > budget_s:
        raise budget_exc()
    waited = clock()
    while True:
        try:
            sender.guard()
            break
        except Exception as exc:
            if ename(exc) != 'ForegroundLost' or clock() - waited > focus_wait_s:
                raise
            ban(health_check(), 'GAME_HEALTH_FAILED', RuntimeError)
            sleep(0.5)
    ban(health_check(), 'GAME_HEALTH_FAILED', RuntimeError)
    ban(gnf(window_state(), 'hung'), 'GAME_WINDOW_HUNG', RuntimeError)

def run_save_check_cycles(one_check, cycles, *, clock=time.monotonic):
    outcome = None
    records = []
    for number in range(1, max(1, cycles) + 1):
        started = clock()
        ap_d(records, 'cycle status reason timings elapsed_s', number, (_c0 := (outcome := one_check(number)).get)('status'), _c0('reason'),
            _c0('timings'), r2(clock() - started))
        if _ns(outcome):
            break
    return (outcome, records)

def diagnostic_knobs(ctx):
    cycles = (settings := as_dict(ga(ctx, 'local_settings'))).get('save_check_cycles', 1)
    skip = gf(settings, 'skip_ui_menus')
    chk(is_int(cycles) and 1 <= cycles <= SAVE_CHECK_CYCLES_MAX, 'local-settings save_check_cycles must be an integer 1..%s' % SAVE_CHECK_CYCLES_MAX)
    chk(is_bool(skip), 'local-settings skip_ui_menus must be boolean (true or false)')
    return (cycles, skip)

def main_menu_frame_when_rendered(log_lines, capture, *, settle_s, sleep=time.sleep):
    if nany(('event=QA_MAIN_MENU_READY' in line for line in log_lines)):
        return
    sleep(settle_s)
    return capture()

def _sidecars(path):
    return (sfx_p(path, BACKUP_SUFFIX), sfx_p(path, ABSENT_SUFFIX))

def restore_stale(path):
    path = Path(path)
    backup, absent = _sidecars(path)
    return (path.write_bytes(rbytes(backup)), backup.unlink(), True)[-1] if isf(backup) else (unlink_ok(path), absent.unlink(),
        True)[-1] if isf(absent) else False

def restore_stale_overrides(profile_dir):
    return [n for n in PROFILE_INIS + PROFILE_LISTS + _QT100 if restore_stale(Path(profile_dir, n))]

class RestoreFailed(OSError):
    pass

class ProfileFile:

    def __init__(self, path):
        upd_k(self.__dict__, 'path original applied', Path(path), None, False)

    def render(self, text):
        return

    def _restore_or_fail(self, label, unlink=None):
        try:
            if unlink:
                unlink_ok(unlink)
            restore_stale(self.path)
        except OSError as exc:
            raise RestoreFailed(f'{self.path}: {label}: {exc}') from exc

    def __enter__(self):
        self._restore_or_fail('stale override not restored')
        p = self.path
        self.original = rbytes(p) if isf(p) else None
        text = dec_s(self.original) if self.original is not None and type(self).render is not ProfileFile.render else ''
        mkdirp(p)
        backup, absent = _sidecars(p)
        staging = sfx_p(backup, '.tmp')
        try:
            if self.original is None:
                absent.write_bytes(b'')
            else:
                staging.write_bytes(self.original)
                os.replace(staging, backup)
            self.applied = True
            if (rendered := self.render(text)) is not None:
                p.write_bytes(rendered)
        except BaseException:
            self.applied = False
            self._restore_or_fail('rollback failed', staging)
            raise
        return self

    def __exit__(self, *_exc):
        if self.applied:
            self._restore_or_fail('restore failed')
            self.applied = False
        return False

class ProfileIni(ProfileFile):

    def __init__(self, path, settings):
        super().__init__(path)
        self.settings = settings

    def render(self, text):
        from modops_stability import _section_values
        return enc_u(_section_values(text, self.settings))

class QaModList(ProfileFile):

    def __init__(self, path, mods=(COC_MOD,), disable=()):
        super().__init__(path)
        self.mods = tuple(mods)
        self.disable = cfs(disable)

    def render(self, text):
        _must(self.original is not None, f'{self.path}: no modlist to enable the QA mods in', FileNotFoundError)
        nl = '\r\n' if '\r\n' in text else '\n'
        nms = cfs(self.mods)
        lines = ['-' + ln[1:] if ln[:1] == '+' and cfin(ln.strip()[1:], self.disable) else ln for ln in slines(text)
            if not (ln[:1] in _QT1082 and cfin(ln.strip()[1:], nms))]
        if (top := next((i for i, ln in enumerate(lines) if nsw(ln, '#')), len(lines))) and new(lines[top - 1], '\n'):
            lines[top - 1] += nl
        for mod in reversed(self.mods):
            lines.insert(top, '+' + mod + nl)
        return enc_u(j0(lines))

class ConsoleHistory(ProfileFile):

    def _restore_or_fail(self, label, unlink=None):
        backup, absent = _sidecars(self.path)
        if isf(self.path) and (isf(backup) or isf(absent)):
            old, now = (slines(rbytes(p)) if isf(p) else [] for p in (backup, self.path))
            if (new := [ln for ln in now[next((k for k in range(min(len(old), len(now)), -1, -1) if old[len(old) - k:] == now[:k])):]
                if nfm(QA_CONSOLE, ln.strip()) and dec_r(ln.strip()) not in _visit_commands()]):
                backup.write_bytes(b''.join((old + new)[-50:]))
                unlink_ok(absent)
        super()._restore_or_fail(label, unlink)

class SessionSaves:

    def __init__(self, ctx, note):
        upd_k(self.__dict__, 'backups note folders', ga(ctx, 'backup'), note, {'formal': ini_p(ctx, 'Saves'), 'profile': pf(ctx, 'saves')})
    stamp = staticmethod(lambda path: (s.st_size, r2(s.st_mtime)) if isf(path) and (s := path.stat()) else None)

    def look(self):
        return {(label, p.name): stamp for label, folder in self.folders.items() if isd(folder) for p in folder.iterdir() if (stamp := self.stamp(p))}

    def __enter__(self):
        self.before = self.look()

    def __exit__(self, *_exc):
        if _te(_stability().skyrim_pids, True):
            return self.note.update(session_saves={'skipped': 'SKYRIM_RUNNING'})
        done = _jl('{"removed":[],"restored":[],"lost":[]}')
        for key in sorted({*(now := self.look()), *self.before}):
            if gne(now, key, (want := self.before.get(key))):
                target = self.folders[key[0]] / (_c0 := key[1])
                kept = [b for b in pglob(self.backups or '.', 'saves-*/' + key[0]) if want and self.stamp(b / _c0) == want]
                act = (target.unlink if want is None else (lambda k=kept, t=target: (t.parent.mkdir(exist_ok=True),
                    shutil.copy2(k[0] / t.name, t))) if kept else None)
                vapp(done, 'lost' if act is None or _try_or(lambda: act() or True, False) is False else 'removed' if want is None else 'restored', _c0)
        self.note['session_saves'] = done
        if any(done.values()):
            print(f'[saves] 測試存檔已移除 {vl(done, "removed")} 個，原有存檔已還原 {vl(done, "restored")} 個'
                + ('；無法處理：' + '、'.join(done['lost']) if done['lost'] else ''))

def ini_overrides(): return {"Skyrim.ini": {_QT102: "1", _QT103: "0"}, "SkyrimPrefs.ini": AUTOSAVE_OFF}

class QaToolError(Exception):
    pass

def qa_tool(ctx):
    import modops
    try:
        up, cl, d_sha, s_sha = gv(sub2(modops.load_json(ctx.catalogue), 'qa_tools', COC_TOOL), 'upstream_commit commonlib_commit dll_sha256 source_sha256')
        chk(up == QA_COC_UPSTREAM_COMMIT and cl == QA_COC_COMMONLIB_COMMIT and all((is_text(v) and _QR9059.fullmatch(v) for v in (d_sha, s_sha))),
            'invalid local DLL/source SHA256 or source commit pin')
    except _E_OVKTA as exc:
        raise QaToolError('catalogue qa_tools.%s is unusable: %s' % (COC_TOOL, _err(exc))) from exc
    return mkd('commit commonlib_commit dll_sha256 source_sha256', up, cl, d_sha, s_sha)

def ensure_qa_mod(ctx):
    import modops
    _c0 = (tool := qa_tool(ctx))['dll_sha256']
    for path, digest in ((QA_COC_SOURCE, tool['source_sha256']), (QA_COC_BUILT_DLL, _c0)):
        _must(isf(path), f'pinned local QA file is missing: {path}', QaToolError)
        _must(modops.sha256(path) == digest, f'SHA256 mismatch for pinned local QA file: {path}', QaToolError)
    _must((_c1 := (info := _stability().parse_skse_version(QA_COC_BUILT_DLL)).get)('status') == 'HEADER_OK' and _c1('compatible'),
        f'{COC_DLL}: SKSE header does not declare this runtime ({_c1("status")}: {_c1("reason")})', QaToolError)
    dll = (target := mp(ctx, COC_MOD)) / COC_DLL
    if isd(target):
        _must(not (unexpected := [p for p in target.rglob('*') if isf(p) and p != dll]),
            'unexpected file inside owned QA mod: ' + (vs(unexpected, 0) if unexpected else ''), QaToolError)
    if nisf(dll) or modops.sha256(dll) != _c0:
        arb_p(dll, rbytes(QA_COC_BUILT_DLL))
    return mkd('mod commit commonlib_commit sha256 header', COC_MOD, tool['commit'], tool['commonlib_commit'], _c0,
        {**pick_g(info, _QT68), 'runtime_versions': suniq(glist(info, 'runtime_versions'))})

def prepare_plain_launch_qa(ctx):
    import modops
    rels = (COC_DLL, LEGACY_COC_DLL, LEGACY_COC_INI)
    none_res = _jl('{"disabled":[],"snapshot":null,"restore_command":null}')
    _must(ga(ctx, 'game') is not None, 'plain-profile QA safety requires a verified game root', modops.ModopsError)
    if (loose := [str(root / rel) for root in (m2(ctx, 'overwrite'), gm(ctx, 'Data')) for rel in rels if isf(root / rel)]):
        raise modops.ModopsError(f'plain-profile QA files outside owned QA mods: {jc(loose)}; remove or isolate them before launch')
    if nisf((modlist := pf(ctx, 'modlist.txt'))):
        return none_res
    bom = b'\xef\xbb\xbf' if (before := rbytes(modlist)).startswith(b'\xef\xbb\xbf') else b''
    modified = []
    disabled = []
    for line in slines(before[len(bom):]):
        if nsw(line, b'+'):
            modified.append(line)
            continue
        owned = cf_start((name := dec_sr(line[1:].strip())), cf(QA_MOD_PREFIX))
        if (contents := [rel for rel in rels if isf(mp(ctx, name, rel))]) and not owned:
            raise modops.ModopsError(f'QA payload in non-QA mod {name}: {jc(contents)}; refusing to disable a possibly save-critical mod automatically')
        modified.append(b'-' + line[1:] if owned else line)
        if owned:
            disabled.append(name)
    if not disabled:
        return none_res
    snap = modops.snapshot(ctx)
    arb_d(modlist, bom + b''.join(modified))
    pfm('[launch] disabled QA-only mods: {}; snapshot: {}; restore: {}', jc(disabled), snap,
        (command := f'python -B "{Path(modops.__file__)}" restore --snapshot "{snap}"'))
    return {'disabled': disabled, 'snapshot': str(snap), 'restore_command': command}

class ForegroundLost(Exception):

    def __init__(self, message, *, owner_input_at_loss=False):
        super().__init__(message)
        self.owner_input_at_loss = owner_input_at_loss

def _foreground_pid():
    if not_nt() or not (hwnd := (g := _apis(wdll('user32'), 'GetForegroundWindow:H,GetWindowThreadProcessId:D H P'))[0]()):
        return
    g[1](hwnd, _byr((owner := DWORD())))
    return owner.value or None

def _input_types():
    global _INPUT_TYPES
    if _INPUT_TYPES is None:
        KEYBDINPUT = (_st := __import__('modops_win32').struct_t)('KEYBDINPUT', 'wVk:W2,wScan:W2,dwFlags:D,time:D,dwExtraInfo:Z')
        MOUSEINPUT = _st('MOUSEINPUT', 'dx:L,dy:L,mouseData:D,dwFlags:D,time:D,dwExtraInfo:Z')

        class INPUT(_CStruct):

            class _U(Union):
                _fields_ = [('ki', KEYBDINPUT), ('mi', MOUSEINPUT), ('pad', c_byte * 32)]
            _anonymous_ = ('u',)
            _fields_ = [('type', DWORD), ('u', _U)]
        _INPUT_TYPES = (INPUT, KEYBDINPUT, MOUSEINPUT)
    return _INPUT_TYPES

class InputNotSent(OSError):
    pass

def _send_input(inp, msg):
    _must(wdll('user32').SendInput(1, _byr(inp), _csz(inp)) == 1, msg, InputNotSent)

def _send_raw(kind, msg, *args):
    INP, KI, MI = _input_types()
    _send_input(INP(1, ki=KI(*args, 0, 0)) if kind else INP(0, mi=MI(*args, 0, 0)), 'SendInput ' + msg + ' failed')

def _send_scan(code, up):
    _send_raw(1, 'scan code', 0, code & 127, 8 | (code > 127) | (2 if up else 0))

def _send_caps_vk(up):
    _send_raw(1, 'VK_CAPITAL', 20, 58, 2 if up else 0)

def clear_caps_lock(*, sleep=time.sleep, lease=True, get_state=None, send_vk=None, on_emit=None):
    if (not_nt() and (get_state is None or send_vk is None)) or not int((read := (get_state or (lambda: wdll('user32').GetKeyState(20))))()) & 1:
        return False
    if lease:
        require_desktop_lease('worldqa_caps_lock')
    (emit := (send_vk or _send_caps_vk))(False)
    try:
        sleep(0.06)
    finally:
        emit(True)
        if on_emit:
            on_emit()
    sleep(0.04)
    return not int(read()) & 1

def _send_mouse(dx, dy):
    _send_raw(0, 'mouse movement', dx, dy, 0, 1)

def _send_button(name, up):
    _send_raw(0, 'mouse button', 0, 0, 0, sub2({'left': _QT1083, 'right': _QT1084, 'middle': _QT1085}, name, bool(up)))

def _send_wheel_raw(delta):
    _send_raw(0, 'mouse wheel', 0, 0, delta & 4294967295, 2048)

def _te(fn, d=None, on=None):
    return try_or(fn, d, Exception, on_err=on)

def _sl(s):
    return s or time.sleep

def _ck(c):
    return c or time.monotonic

def _no_nuv(e):
    return str(e) != 'NATIVE_STATE_UNVERIFIED'

class InputSender:

    def __init__(self, pid, *, foreground_pid=None, foreground_hwnd=None, main_hwnd=None, last_input=None, send_scan=None, send_mouse=None,
        send_button=None, send_wheel=None, sleep=None, clock=None, epoch=None):
        _init(self, '{"_last_injected_tick":null,"key_events":[],"key_events_dropped":0,"refused":0,"sent":0}',
            'pid _foreground_pid _foreground_hwnd _main_hwnd _strict_hwnd _last_input _send_scan _send_mouse _send_button _send_wheel _sleep _clock _epoch',
            pid, foreground_pid or _foreground_pid, foreground_hwnd or _foreground_hwnd, main_hwnd or _skyrim_hwnd,
            foreground_pid is None or foreground_hwnd is not None or main_hwnd is not None, last_input or _stability()._last_input_tick,
            send_scan or _send_scan, send_mouse or _send_mouse, send_button or _send_button, send_wheel or _send_wheel_raw,
            _sl(sleep), _ck(clock), epoch or time.time)

    def guard(self):
        st = self._strict_hwnd
        if self._foreground_pid() != self.pid or (st and (not (target := self._main_hwnd(self.pid)) or self._foreground_hwnd() != target)):
            self.refused += 1
            raise ForegroundLost(f'foreground is not the main HWND of Skyrim PID {self.pid}',
                owner_input_at_loss=st and (last := self._last_input()) is not None
                and self._last_injected_tick is not None and last != self._last_injected_tick)

    def _mark_sent(self):
        if self._strict_hwnd:
            self._last_injected_tick = self._last_input()

    def _bump(self):
        self.sent += 1
        self._mark_sent()

    def _trace_scan(self, code, up):
        attempted = self._clock()
        result = 'SENT'
        try:
            self._send_scan(code, up)
        except BaseException:
            result = 'ERROR'
            raise
        finally:
            rec = mkd('scan direction result attempted_monotonic_s monotonic_s epoch_s', code, 'up' if up else 'down', result, attempted, self._clock(),
                self._epoch())
            if llt(self.key_events, 1024):
                self.key_events.append(rec)
            else:
                self.key_events_dropped += 1

    def _hold(self, ms):
        while ms > 0:
            self._sleep((step := min(HOLD_SLICE_MS, ms)) / 1000)
            ms -= step
            self.guard()

    def _emit(self, lease, fn, *args):
        require_desktop_lease(lease)
        self.guard()
        fn(*args)
        self._bump()
        if self._strict_hwnd:
            self.guard()

    def _hold_during(self, hold_ms, during, first_cap, deduct=False):
        self._hold((first := min(first_cap, hold_ms) if during else hold_ms))
        if during:
            t0 = self._clock()
            during()
            self._hold(max(0, hold_ms - first - (max(0, int((self._clock() - t0) * 1000)) if deduct else 0)))

    def _press(self, codes, hold_ms, during=None, lead_ms=0, until=None, first_ms=200, btn=False):
        pressed = []
        gd = self.guard
        emit = self._send_button if btn else self._trace_scan
        try:
            for index, code in enumerate(codes):
                require_desktop_lease('worldqa_button_down' if btn else 'worldqa_scan_down')
                gd()
                _must(until is None or self._clock() + (lead_ms / 1000 if index == 0 else 0) < until, 'SPRINT_OBSERVATION_DEADLINE')
                pressed.append(code)
                try:
                    emit(code, False)
                except InputNotSent:
                    pressed.pop()
                    raise
                self._bump()
                if btn or self._strict_hwnd:
                    gd()
                if index == 0 and lead_ms:
                    self._hold(lead_ms)
            self._hold_during(hold_ms, during, first_ms, not btn)
        finally:
            error = None
            for code in reversed(pressed):
                try:
                    emit(code, True)
                    self._mark_sent()
                except BaseException as exc:
                    error = error or exc
            if error:
                raise error

    def key(self, name, hold_ms=80, *, during=None):
        self._press([SCAN[name]], hold_ms, during)

    def chord(self, names, hold_ms, *, during=None):
        self._press([SCAN[n] for n in names], hold_ms, during)

    def sprint(self, sprint_scan, hold_ms, *, during=None, until=None):
        chk(is_int(sprint_scan) and 1 <= sprint_scan < 255 and sprint_scan != SCAN['W'], 'invalid sprint scan code')
        self._press([SCAN['W'], sprint_scan], hold_ms, during, 300, until)

    def retap(self, code, gap_ms=120):
        chk(is_int(code) and 1 <= code < 255, 'invalid scan code')
        require_desktop_lease('worldqa_scan_retap')
        self.guard()
        self._trace_scan(code, True)
        self._mark_sent()
        self._hold(gap_ms)
        self._trace_scan(code, False)
        self._bump()

    def button(self, name, hold_ms=80, *, during=None, first_ms=600):
        self._press([name], hold_ms, during, 0, None, first_ms, True)

    def wheel(self, detents):
        chk(is_int(detents) and -6 <= detents <= 6 and detents != 0, 'bounded nonzero wheel detents required')
        for _ in range(abs(detents)):
            self._emit('worldqa_mouse_wheel', self._send_wheel, -120 if detents < 0 else 120)

    def mouse(self, dx, dy, steps=10):
        for _ in range(steps):
            self._emit('worldqa_mouse', self._send_mouse, dx // steps, dy // steps)
            self._sleep(0.01)

def _type_console_chars(sender, command, sleep, *, guard_each=False):
    fast = callable(ga(type((raw := getattr(sender, '_sender', sender))), '_press'))
    if ga(raw, '_send_scan') is _send_scan:
        sender.guard()
        clear_caps_lock(sleep=sleep, on_emit=ga(raw, '_mark_sent'))
    for i, char in enumerate(command):
        if guard_each:
            sender.guard()
        code = 'Space' if char == ' ' else char.upper()
        sender.key(code, 20) if fast else sender.key(code)
        if lgt(command, i + 1):
            sleep(0.04)
            sender.guard()

def _record_shot(target, key, raw):
    target['screenshots'][key] = (frame := (raw if is_dict(raw) else {'error': 'CAPTURE_UNAVAILABLE'})).get('path')
    if frame.get('error'):
        sdd(target, 'screenshot_errors')[key] = frame['error']
    return frame

def _console_run(body, finish, err_t=_E_OVKT):
    try:
        return body()
    except ActionQAError as exc:
        return finish('REFUSED', str(exc))
    except ForegroundLost as exc:
        return finish('REFUSED_FOREGROUND', 'FOREGROUND_LOST', error=str(exc))
    except err_t as exc:
        return finish('SEND_ERROR', 'CONSOLE_SEND_ERROR', error=_err(exc))

def resend_coc_from_menu(sender, *, menu_frame=None, capture=None, sleep=None):
    pre_sent = sender.sent
    ev = {**_jl('{"command":"coc riverwood","screenshots":{},"console_open_proof":null,"typed_console_proof":null,"news_overlay_checks":{},"keys":0,"command_at":null}'),
        'menu_visual': (mv := menu_stall_visual_proof(menu_frame))}

    def finish(status, reason, **details):
        ev.update(status=status, reason=reason, keys=sender.sent - pre_sent, partial=sender.sent > pre_sent, **details)
        return ev
    if (nm := vne(mv, 'state', 'MAIN_MENU') or capture is None) or nv(mv, 'unobscured'):
        return finish('REFUSED', 'MAIN_MENU_NOT_PROVEN' if nm else 'MAIN_MENU_NEWS_BLOCKING')
    sleep = _sl(sleep)
    gd = sender.guard

    def step_shot(label, wait_s=0, check_news=True):
        if wait_s:
            sleep(wait_s)
        gd()
        frame = _record_shot(ev, label, capture('menu-resend-' + label))
        if check_news:
            ev['news_overlay_checks'][label] = (news := menu_stall_news_overlay_proof(frame))
            if news['matched']:
                raise ActionQAError('MAIN_MENU_NEWS_BLOCKING')
        return frame

    def body():
        orig = step_shot('before', 0, False)
        ready = ev['fresh_menu_visual'] = menu_stall_visual_proof(orig)
        _must(veq(ready, 'state', 'MAIN_MENU') and ready['unobscured'],
            'MAIN_MENU_NOT_PROVEN' if vne(ready, 'state', 'MAIN_MENU') else 'MAIN_MENU_NEWS_BLOCKING')
        gd()
        sender.key('Grave')
        opened = step_shot('open', 0.6)
        ev['console_open_proof'] = (proof := _console_open_proof(orig, opened, step_shot('open-paused', 1.5),
            _jl('{"verified":true,"source":"unobscured_main_menu"}')))
        _must(veq(proof, 'reason', 'OPEN_PROOF'), 'MAIN_MENU_CONSOLE_NOT_PROVEN')
        _type_console_chars(sender, 'coc riverwood', sleep, guard_each=True)
        ev['typed_console_proof'] = (tp := _console_panel_state(orig['image'], opened['image'], step_shot('typed'), True))
        _must(tp['open'], 'MAIN_MENU_CONSOLE_NOT_PROVEN')
        gd()
        sent_at = time.time()
        sender.key('Enter')
        return finish('SENT', 'COC_SUBMITTED', command_at=sent_at)
    return _console_run(body, finish)

def _qa_save_paths(ctx):
    return tuple(((f / (QA_SAVE_NAME + '.ess'), f / (QA_SAVE_NAME + '.skse')) for f in (ini_p(ctx, 'Saves'), pf(ctx, 'saves'))))

def _console_closed_reference_proof(reference, before, sender):
    proof = {**_jl('{"verified":false,"grid_delta":null,"grid_correlation":null,"reason":"CONSOLE_STATE_UNCERTAIN"}'),
        'min_correlation': CONSOLE_CLOSED_MATCH_MIN_CORR, 'source': og(reference, 'source')}
    if ndict(reference):
        return proof
    checks = reference.get('walk_checks')
    required = proof['walk_checks'] = {n: is_dict(checks) and gis(checks, n) for n in CONSOLE_REQUIRED_WALK_CHECKS}
    if (not (gis(reference, 'world_qa_passed') and all(required.values())) or gnin(reference, 'source', _QT1086) or gne(reference, 'pid', ga(sender, 'pid'))
        or nint(reference.get('sent_at_checkpoint')) or vne(reference, 'sent_at_checkpoint', sender.sent)
        or (veq(reference, 'source', 'pre_load_closed') and gnis(reference, 'save_close_verified'))
        or not (_save_check_world_frame((trusted := reference.get('frame'))) and _save_check_world_frame(before))):
        return proof
    try:
        delta = grid_luminance_difference(trusted['image'], before['image'])
        correlation = grid_shape_correlation(trusted['image'], before['image'])
    except _E_VKTA:
        return proof
    upd_k(proof, 'grid_delta grid_correlation verified', delta, correlation, correlation >= CONSOLE_CLOSED_MATCH_MIN_CORR)
    if nv(proof, 'verified') and _postload_console_panel_proof(before)['closed']:
        nw = reference.get('native_world')
        upd_k(proof, 'panel_absent native_world_observed frame_not_black', True, (nwo := callable(nw) and nw() is True),
            (fnb := vge(before['image'], 'mean_luma', CONSOLE_FALLBACK_MIN_LUMA)))
        proof['verified'] = nwo and fnb
    if proof['verified']:
        proof['reason'] = 'CLOSED_WORLD_REFERENCE_MATCH'
    return proof

def _console_open_proof(before, after, paused, world_closed):
    info = {**_jl('{"direction":"unverified","grid_delta":null,"signed_grid_delta":null,"threshold":null,"paused_grid_delta":null,"reason":"CONSOLE_STATE_UNCERTAIN"}'),
        'pause_limit': (plim := r3(3 * CONSOLE_STILL_GRID_NOISE)), 'world_reference': world_closed}
    if ng(world_closed, 'verified'):
        return info
    if not (_save_check_world_frame(before) and _save_check_world_frame(after)):
        return {**info, 'reason': 'CONSOLE_NOT_OPEN'}
    if not _save_check_world_frame(paused):
        return info
    try:
        base, shown = _paired_grids((c0 := before['image']), (c1 := after['image']))
        raw_delta = grid_luminance_difference(c0, c1)
        signed_delta = r3(sum((b - a for a, b in zip(base, shown))) / len(base))
        paused_delta = grid_luminance_difference(c1, paused['image'])
        threshold = r3(_cl(0.12 * c0['mean_luma'], 1.5, 8.0))
    except _E_VKTA:
        return info
    pp = _postload_console_panel_proof(after)
    bot_drop = sum((a - b for a, b in zip(base[96:], shown[96:]))) / 48
    direction = 'darkening' if signed_delta < -threshold else 'brightening' if signed_delta > threshold else 'mixed'
    det = gor(pp, 'panel_detected', direction == 'darkening' and pp.get('bottom_to_top_ratio', 1.0) <= 0.78
        and (pp.get('separator_step', 0.0) >= 3.0 and pp.get('separator_band_ratio', 1.0) <= 0.93
        or (bot_drop >= 12.0 and bot_drop >= 3.0 * max(_mad(base[:64], shown[:64]), 1.0))))
    upd_k(info, 'grid_delta signed_grid_delta paused_grid_delta direction threshold noise_floor reason', raw_delta, signed_delta, paused_delta, direction,
        threshold, CONSOLE_STILL_GRID_NOISE, 'CONSOLE_STATE_UNCERTAIN' if not (paused_delta <= plim or (det
        and _mad(shown[96:], sub2(paused, 'image', 'grid')[96:]) <= plim and paused_delta <= 4.0)) or (raw_delta > threshold
        and (direction == 'brightening' or gne(world_closed, 'source', 'unobscured_main_menu')) and not det)
        else 'CONSOLE_NOT_OPEN' if raw_delta <= threshold else 'OPEN_PROOF')
    return info

def _console_panel_state(before_image, open_image, frame, want_open):
    if (err := None if _save_check_world_frame(frame) else 'FRAME_UNVERIFIED') is None:
        try:
            baseline, opened = _paired_grids(before_image, open_image)
            _, current = _paired_grids(before_image, frame['image'])
            if llt((cells := [i for i, (a, b) in enumerate(zip(baseline, opened)) if abs(a - b) > 3 * CONSOLE_STILL_GRID_NOISE]), 12):
                err = 'INSUFFICIENT_PANEL_CELLS'
            else:
                n = len(cells)
                contrast, open_err, base_err = (sum((abs(x[i] - y[i]) for i in cells)) / n for x, y in ((opened, baseline), (current, opened), (current,
                    baseline)))
        except _E_VKTA:
            err = 'INVALID_FRAME_GRID'
    if err:
        return _jl('{"open":false,"reason":"CONSOLE_STATE_UNCERTAIN"}') if want_open else {**_jl('{"closed":false,"reason":"CONSOLE_LEFT_OPEN"}'),
            'detail': 'CLOSED_FRAME_UNVERIFIED' if err == 'FRAME_UNVERIFIED' else err}
    if want_open:
        return mkd('open reason panel_cells open_error baseline_error panel_contrast', (ok := open_err < base_err and open_err <= contrast * 0.5),
            'OPEN_PROOF' if ok else 'CONSOLE_STATE_UNCERTAIN', n, *map(r3, (open_err, base_err, contrast)))
    return mkd('closed reason panel_cells panel_contrast rebound required_rebound baseline_error open_error',
        (closed := open_err >= (req := max(3 * CONSOLE_STILL_GRID_NOISE, contrast * 0.5)) and base_err < open_err and base_err <= contrast * 0.5),
        'CLOSED_VERIFIED' if closed else 'CONSOLE_LEFT_OPEN', n, *map(r3, (contrast, open_err, req, base_err, open_err)))

def _postload_console_panel_proof(frame):
    verdict = _jl('{"closed":false,"reason":"CONSOLE_LEFT_OPEN","method":"current_frame_panel_region"}')
    if not _save_check_world_frame(frame):
        return {**verdict, 'detail': 'POSTLOAD_FRAME_UNVERIFIED'}
    try:
        cells, _ = _paired_grids(frame['image'], frame['image'])
        upper = sum((rows := [sum(cells[i:i + 16]) / 16 for i in range(0, 144, 16)])[:4]) / 4
        if upper <= 0 or rows[4] <= 0:
            return {**verdict, 'detail': 'INVALID_PANEL_REFERENCE'}
        band_ratio = rows[5] / rows[4]
        lower_ratio = (lower := sum(rows[6:]) / 3) / upper
        lower_range = max(rows[6:]) - min(rows[6:])
        flat_limit = max(2.5, lower * 0.2)
        panel = abs((separator := rows[4] - rows[5])) >= 3.0 and lower_range <= flat_limit and (band_ratio <= 0.72 and lower_ratio <= 0.78
            or (band_ratio <= 0.93 and lower_ratio <= 0.93) or (band_ratio >= 1.3 and lower_ratio >= 1.3))
    except (ValueError, KeyError, TypeError, AttributeError, ZeroDivisionError):
        return {**verdict, 'detail': 'INVALID_PANEL_GRID'}
    return mkd('closed reason method separator_step separator_band_ratio bottom_to_top_ratio bottom_row_range bottom_flat_limit panel_detected',
        not panel, 'CONSOLE_LEFT_OPEN' if panel else 'CLOSED_VERIFIED', 'current_frame_panel_region',
        *map(r3, (separator, band_ratio, lower_ratio, lower_range, flat_limit)), panel)

def _postload_console_proof(frame, pid, read_state, guard, sleep=time.sleep):
    panel = _postload_console_panel_proof(frame)
    if not read_state:
        return panel
    proof = {**_jl('{"closed":false,"reason":"POSTLOAD_NATIVE_STATE_UNVERIFIED","method":"native_world_state"}'), 'panel_diagnostic': panel}

    def poll():
        for attempt in range(16):
            st_p = read_state()
            require_desktop_lease('worldqa_postload_state')
            guard()
            if qa_native_world_observed(st_p, pid):
                return mku(proof, 'native_state closed reason', st_p, True, 'CLOSED_VERIFIED')
            if attempt == 15 or og(st_p, 'menu_blocked') is not True:
                return {**proof, 'native_state': st_p}
            sleep(0.2)
    return _to(_EX1, lambda exc: {**proof, 'error': str(exc)}, poll)
_QA_MODAL_ANCHOR = _b64('CQcEAwIDAwMEBwYEBAMEBAUFBgYEAwQEHgYFAwECAgMFCAo8Ojk6BAQEBQUEBAQFBgUGBAICBAMDBgRENGcDAwMDBAQEAwQGKk9PTk5OTk5OTk5OT05OT05OTk9OTk8qBgUEAztBBD5CLgQFBIEGQkJ4gQUEAwYGBoIEYgIDwEJCgHqBVL2BBQSB/wpDGgYFBAUEAwICAgICAgQEAwIEBAMCAgQGBAQFAgPAgQK5wEJ4gUQj/4IDBAMDBQYFBAQGAQExAQEBAgIDBAQEFwUEBAMCAwQDBAQFAgIBAQECAgICAgMEBAQEBAQDBAYEBAQEAwICAgICAgICAgICAgIDAgIDAwUEAwQGAgICAgICAgICAgICAgICAgICAwQEBAMCAgICAgECAgICAgICAgIDAwICAwQDAgMEISk3OzIiHiI5PCgYLT86MBsfIz89IBgaAAAAAAAAAAAAAAAAAAAAAAAAAhIHAQMGAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAM')
_QA_SAVE_REFUSAL_ANCHOR = _b64('PG2Wqq+xsLCtqqinopyWkpScoKChoaCfnpydnJydm5iXmIR8c2xcODFeiJDC2MKgq7qgubG0jIWWk52go6KgoJ2eoKChn5yam5aSjHRQJCAuSLCWmlLIiYWBMo+4cDhyoHuMnqKioqCeoKKjpJ2VnJmVl3RGHRkZLzys1Jahc6ublIysZHJoWqB9iJugoqKgoKOjpKKUjJiOhmw6HRgUEj02ZHeToIGgr6WkpKSjnJmSlJaZnqOjoaKkoqKbiISKdFQuGxgXFBNBPml5mKZ8mrKqp6ampqSinJaVlpyjpaSop6OhkH50Zj4lGhYWFxQR')

def save_refusal_proof(frame):
    frame = as_dict(frame)
    regions = gad(gad(frame, 'image'), 'qa_menu_regions')

    def nums(vals, n):
        return is_list(vals) and leq(vals, n) and all((_fnum(v) and 0 <= v <= 255 for v in vals))
    if not (available := nums(regions.get('modal'), 384) and nums(regions.get('notification'), 240) and all((_fnum(regions.get(k)) for k in _QT67))):
        regions = {}

    def match(name, anchor):
        return nums((vals := regions.get(name)), len(anchor)) and (r := _pearson(anchor, vals)) is not None and r >= 0.95 and _mad(anchor, vals) <= 6
    known = match('modal', _QA_MODAL_ANCHOR)
    notification = match('notification', _QA_SAVE_REFUSAL_ANCHOR)
    return mkd('blocked modal known_modal cannot_save_notification regions_available screenshot source', (modal := known or (g0(regions,
        'modal_dark_fraction') >= 0.7 and g0(regions, 'modal_light_fraction') >= 0.02 and g0(regions, 'modal_contrast') >= 10)) or notification,
        modal, known, notification, available, frame.get('path'), 'run24_after_enter_regions')

class NativeQAError(RuntimeError):
    pass
_EX2 = (NativeQAError, OSError, ValueError)
_EX1 = (ForegroundLost, NativeQAError, OSError, ValueError)

def _win_fdopen(handle, flags, mode, close_fn):
    import msvcrt
    try:
        fd = msvcrt.open_osfhandle(handle, flags)
    except BaseException:
        close_fn(handle)
        raise
    return os.fdopen(fd, mode)

def _read_native_reply(path):
    if not_nt():
        with path.open('rb') as stream:
            data = stream.read(16385)
    else:
        cf_fn, cl_fn = _apis(wdll('kernel32'), 'CreateFileW:V S D D V D D V,CloseHandle:B V')
        if (handle := cf_fn(str(path), 2147483648, 7, None, 3, 128, None)) == _cvp(-1).value:
            raise win_err()
        with _win_fdopen(handle, os.O_RDONLY | os.O_BINARY, 'rb', lambda h: cl_fn(_cvp(h))) as stream:
            data = stream.read(16385)
    _must(lle(data, 16384), 'NATIVE_REPLY_OVERSIZED', NativeQAError)
    return dec_u(data)

def _native_poll_guard(guard):

    def guarded():
        return guard()
    guarded.native_poll_guard = guarded
    return guarded

class NativeQAControl:
    COMMANDS = _NATIVE_COMMANDS | frozenset(('tpose_check', 'door_walk', 'check_quests'))
    TOUR = _QT66
    IDENT = re.compile('^[A-Za-z0-9_-]+(?:\\.[A-Za-z0-9_-]+)*$')

    def __init__(self, ctx, pid, *, clock=None, sleep=None, launched_at=None):
        _init(self, '{"started":false,"receipts":[],"latencies_s":[],"stage_timings":[],"reply_timeouts":0}',
            'pid launched_at request_path reply_path log_path clock sleep ids',
            pid, launched_at, (rp := ini_p(ctx, 'SKSE', f'ModOpsQACoc-{pid}.request')), rp.with_suffix('.reply'),
            ini_p(ctx, 'SKSE', COC_LOG), _ck(clock), _sl(sleep), set())

    def session_expiry_restore(self):
        return None if self.launched_at is None or not (txt := _fresh(self.log_path, self.launched_at)) else native_session_expiry_restore(txt.splitlines())

    def reply_for(self, ident):
        _must(is_text(ident) and self.IDENT.fullmatch(ident) and '..' not in ident, 'NATIVE_REPLY_ID_INVALID', NativeQAError)
        _no_symlinks((p := sfx_p(self.reply_path, '.' + ident)))
        return p

    def request(self, command, *, guard=None, timeout=NATIVE_REQUEST_TIMEOUT_S):
        start = (clk := self.clock)()
        t = {**_jl('{"preflight_s":null,"write_s":0.0,"first_read_s":null,"reply_read_s":0.0,"reply_observed_s":null,'
            '"guard_total_s":0.0,"guard_calls":0,"guard_samples_s":[],"result":"ERROR"}'), 'command': command, 'started_monotonic_s': start}
        tw = _w(t)
        rp = self.request_path
        try:
            _must(is_text(command) and (command in self.COMMANDS or self.TOUR.fullmatch(command)), 'NATIVE_COMMAND_REFUSED', NativeQAError)
            for path in (rp, self.reply_path):
                _no_symlinks(path)
            _must(self.started or nany(map(exi, (rp, self.reply_path))), 'NATIVE_CHANNEL_ALREADY_EXISTS', NativeQAError)
            self.started = True
            ident = tw('request_id', uuid.uuid4().hex)
            _no_symlinks((reply_path := self.reply_for(ident)))
            _must(nexi(reply_path), 'NATIVE_REPLY_ALREADY_EXISTS', NativeQAError)
            self.ids.add(ident)
            tw('preflight_s', max(0.0, clk() - start))
            next_guard = clk()

            def check_guard(cb):
                nonlocal next_guard
                if cb and clk() >= next_guard:
                    gs = clk()
                    try:
                        cb()
                    finally:
                        t['guard_total_s'] += (el := max(0.0, clk() - gs))
                        vapp(t, 'guard_samples_s', r3(el))
                        t['guard_calls'] += 1
                        next_guard = clk() + 1.0
            check_guard(guard)
            deadline = clk() + timeout
            while True:
                check_guard(guard)
                ws = clk()
                try:
                    if require_desktop_lease('worldqa_native_request') is not None:
                        check_guard(guard)
                    try:
                        atomic_replace_bytes(rp, f'{ident} {command}\n'.encode('ascii'))
                    finally:
                        t['write_s'] += max(0.0, clk() - ws)
                    written_at = clk()
                    break
                except OSError as exc:
                    if ga(exc, 'winerror') not in _QT65:
                        raise
                    if clk() >= deadline:
                        raise NativeQAError('NATIVE_REQUEST_PUBLISH_TIMEOUT') from exc
                    _nap(clk, self.sleep, deadline, 0.015)
            poll_guard = ga(guard, 'native_poll_guard')
            final_read = False
            while True:
                rs = clk()
                if vno(t, 'first_read_s'):
                    tw('first_read_s', max(0.0, rs - written_at))
                try:
                    reply = _jl(_read_native_reply(reply_path))
                except (FileNotFoundError, json.JSONDecodeError):
                    reply = {}
                finally:
                    t['reply_read_s'] += max(0.0, clk() - rs)
                _must(is_dict(reply), 'NATIVE_REPLY_MALFORMED', NativeQAError)
                if (g := reply.get)('request_id') == ident:
                    _must(g('schema') == 'modops.qa-control.v1' and g('pid') == self.pid and g('command') == command.split(' ')[0]
                        and is_bool(g('ok')), 'NATIVE_REPLY_IDENTITY_UNVERIFIED', NativeQAError)
                    self.receipts.append(reply)
                    tw('reply_observed_s result', (ro_ := max(0.0, clk() - written_at)), 'REPLY')
                    self.latencies_s.append(ro_)
                    return reply
                if clk() >= deadline:
                    if not final_read:
                        final_read = True
                        continue
                    self.reply_timeouts += 1
                    tw('result', 'TIMEOUT')
                    raise NativeQAError('NATIVE_REPLY_TIMEOUT')
                if poll_guard and clk() >= next_guard:
                    check_guard(poll_guard)
                    continue
                _nap(clk, self.sleep, deadline, 0.015)
        except _EX2 as exc:
            tw('error', str(exc))
            raise
        finally:
            tw('elapsed_s', r3(max(0.0, clk() - start)))
            for key in _QT64:
                if vok(t, key):
                    t[key] = r3(t[key])
            self.stage_timings.append(t)

    def await_state(self, reply, predicate, *, guard=None, timeout=12, retry_timeouts=False):
        deadline = (clk := self.clock)() + timeout
        while not predicate(reply):
            _must(clk() < deadline, 'NATIVE_STATE_UNVERIFIED', NativeQAError)
            self.sleep(0.1)
            try:
                reply = self.request('state', guard=guard, timeout=_cl(deadline - clk(), 0.05, NATIVE_REQUEST_TIMEOUT_S))
            except NativeQAError as exc:
                if not retry_timeouts or str(exc) not in NATIVE_RERUN_ERRORS:
                    raise
        return reply

    def restore(self, *, alive):
        if not self.started or not alive():
            return {'status': 'NOT_REQUIRED'} if not self.started else _jl('{"status":"PROCESS_GONE","memory_state":"discarded_with_owned_process"}')
        if (expired := self.session_expiry_restore()):
            return {'status': 'VERIFIED', 'source': 'NATIVE_SESSION_EXPIRY_RESTORE', 'evidence': expired}
        try:
            return {'status': 'VERIFIED', 'state': self.await_state(self.request('restore'),
                lambda s: _all_is(s, 'ok restored equipment_restored ?original_protected ?original_tutorials')
                and geq(s, 'protected', s['original_protected']) and geq(s, 'tutorials_disabled', not s['original_tutorials']))}
        except _EX2 as exc:
            return mkd('status source error evidence', 'VERIFIED', 'NATIVE_SESSION_EXPIRY_RESTORE', str(exc),
                expired) if (expired := self.session_expiry_restore()) else _uerr(exc)

    def cleanup(self):
        errors = []
        rp = self.request_path
        replies = lmap(self.reply_for, self.ids)
        for stale in rp.parent.glob('ModOpsQACoc-*.re*'):
            if nsw(stale.name, rp.stem + '.'):
                _t1(_E_OV, stale.unlink)
        for path in (rp, self.reply_path, *replies, *(sfx_p(p, '.tmp') for p in replies)):
            for attempt in range(6):
                try:
                    _no_symlinks(path)
                    if isf(path):
                        chk((rtext(path).split(' ', 1)[0] if path == rp else read_json(path).get('request_id')) in self.ids,
                            'foreign control file preserved')
                    unlink_ok(path)
                except _E_OV as exc:
                    if isinstance(exc, PermissionError) and attempt < 5:
                        self.sleep(0.15)
                    elif errors.append(f'{path}: {exc}') is None:
                        break
                else:
                    break
        return errors

def save_native_state_with_focus_recovery(sender, native, recovery, health_check, stamp):
    try:
        sender.guard()
    except ForegroundLost as lost:
        if recovery is None or lost.owner_input_at_loss:
            raise
        if gnis((restored := recovery.wait(check=health_check, limit_s=FOCUS_RETURN_S, stamp=stamp, phase='save_check',
            owner_input_at_loss=lost.owner_input_at_loss, injected_tick=ga(sender, '_last_injected_tick'))), 'back') or restored.get('failure'):
            raise
        sender.guard()
    return native.request('state', guard=_native_poll_guard(sender.guard))

def qa_native_ready(state, *, allow_combat=False):
    return _all_is(state, 'ok ready protected tutorials_disabled bindings_standard !menu_blocked' + ('' if allow_combat else ' !in_combat'))

def qa_attack_events_live(state):
    return gt_i(state, 'attack_events') and vgt(state, 'attack_events', 0)

def qa_attack_evidence(power, base, state):
    return True if is_int((count := state.get((key := 'power_attack_events' if power else 'attack_events')))) and count > (base.get(key) if gt_i(base,
        key) else 0) else geq(base, 'attack_state', 0) and gt_i(state, 'attack_state') and vgt(state, 'attack_state', 0)

def qa_controls_on(state):
    return all((gnf(state, k) for k in _QT63))

def qa_input_ready(state, *, allow_latched=False):
    attack, age = gg(state, 'attack_state attack_event_age_ms')
    return not (is_int(age) and 0 <= age < ATTACK_EVENT_QUIET_MS) and (attack == 0 or ((allow_latched or qa_attack_events_live(state))
        and is_int(attack) and attack > 0)) and _all_is(state, '!staggered !menu_blocked') and nany((v for k,
        v in state.items() if k.endswith('_menu_open')))

def qa_native_world_observed(state, pid):
    return (is_dict(state) and is_int(pid) and pid > 0 and gt_i(state, 'pid') and veq(state, 'pid', pid)
        and geq(state, 'schema', 'modops.qa-control.v1') and geq(state, 'command', 'state')
        and gt_s(state, 'request_id') and _rfull('[0-9a-f]{32}', state['request_id']) is not None
        and _all_is(state, 'ok ready control_map_present movement_controls_enabled !menu_blocked ?first_person ?third_person')
        and vne(state, 'first_person', state['third_person']))

def qa_native_restored_ready(state):
    return (_all_is(state, 'ok ready restored equipment_restored bindings_standard ?original_protected ?original_tutorials ?protected ?tutorials_disabled !in_combat !menu_blocked')
        and veq(state, 'protected', state['original_protected']) and veq(state, 'tutorials_disabled', nv(state, 'original_tutorials')))

def protect_qa_player(sender, arrival, capture, *, native=None):
    result = _jl('{"status":"REFUSED","command":"prepare","claim":"qa_state_isolation_only"}')
    if not native or not _save_check_world_frame(arrival):
        return {**result, 'reason': 'NATIVE_SETUP_UNAVAILABLE'}

    def prep():
        sender.guard()
        reply = native.request('prepare', guard=(fg := _native_poll_guard(sender.guard)))
        pause = getattr(native, 'sleep', time.sleep)
        boxes = 0
        for _ in range(30):
            if gnis(reply, 'menu_blocked'):
                break
            pause(0.1)
            reply = native.request('state', guard=fg)
        while gis(reply, 'menu_blocked') and boxes < 5:
            boxes += 1
            if capture:
                capture(f'message-box-{boxes}')
            sender.key('Enter')
            pause(1.0)
            reply = native.request('state', guard=fg)
        if boxes:
            print(f'[world] {boxes} 個訊息視窗擋住畫面，已截圖並按掉（message-box-*.png）')
        reply = native.await_state(reply, lambda s: qa_native_ready(s, allow_combat=True) and _all_is(s, 'sword_right left_empty'), guard=fg)
        return mku(result, 'message_boxes status state reason', boxes, 'SENT', reply,
            'NATIVE_PROTECTION_VERIFIED_COMBAT_PENDING' if gis(reply, 'in_combat') else 'NATIVE_STATE_VERIFIED')
    return _to((NativeQAError, ForegroundLost, OSError), lambda exc: {**result, 'reason': 'NATIVE_STATE_UNVERIFIED', 'error': str(exc)}, prep)

def qa_camera_zoom_framed(state):
    if ndict(state) or not _all_is(state, 'zoom_valid zoom_framed_by_qa'):
        return False
    target, current = gg(state, 'zoom_target zoom_current')
    return _fnum(target) and _fnum(current) and target >= CAMERA_FRAME_ZOOM_MIN and abs(current - target) <= CAMERA_ZOOM_SETTLE_EPS

def qa_camera_framed(state):
    return qa_camera_zoom_framed(state) and gis(state,
        'third_person') and _fnum(state.get('pitch')) and (CAMERA_FRAME_PITCH_MIN <= state['pitch'] <= CAMERA_FRAME_PITCH_MAX)

def qa_at_spot(state, *, check_yaw=True):
    return is_dict(state) and all((_fnum(state.get(k)) for k in _QT304)) and (not (_hypot(state['pos_x'] - QA_SPOT['x'],
        state['pos_y'] - QA_SPOT['y']) > QA_SPOT_XY_TOLERANCE or abs(state['pos_z'] - QA_SPOT['z']) > QA_SPOT_Z_TOLERANCE)) and (not check_yaw
        or abs((state['yaw'] - QA_SPOT['yaw'] + _pi) % (2 * _pi) - _pi) <= QA_SPOT_YAW_TOLERANCE)

class ActionQAError(RuntimeError):

    def __init__(self, reason, status='UNVERIFIED'):
        super().__init__(reason)
        self.status = status
_EX0 = (ActionQAError, NativeQAError)

def action_log_baseline(ctx):
    result = {}
    for name in ('skse64.log', COC_LOG, 'OpenAnimationReplacer.log'):
        path = ini_p(ctx, 'SKSE', name)
        try:
            result[name] = data if lle((data := rbytes(path)), 8000000) else None
        except FileNotFoundError:
            result[name] = b''
        except OSError as exc:
            result[name] = {'path': str(path), 'error': str(exc), 'type': ename(exc)}
    return result

def _apply_log_gates(ctx, res, launched_at, finish):
    if not launched_at or gfl(res, 'game_closed'):
        res['log_gates'] = st_r('N/A', 'GAME_CLOSE_UNVERIFIED', blockers=[])
        return
    import modops_loggates
    gates = _to(Exception, lambda exc: _unverified('LOG_GATES_UNVERIFIED', blockers=['LOG_GATES_UNVERIFIED'], error=_err(exc)),
        modops_loggates.evaluate_run, ctx, launched_at)
    _te(lambda: modops_loggates.merge_e4(gates, modops_loggates.evaluate_e4(ctx, launched_at)), None,
        lambda exc: upd_k(gates, 'e4_error e4_unverified', _err(exc), ['E4_ERROR']))
    if (triage := ga(modops_loggates, 'triage_rule_logs')):
        gates['rule_triage'] = _te(lambda: triage(ctx.mo2, ctx.profile_dir, ini_p(ctx, 'SKSE')), None,
            lambda exc: _unverified('RULE_TRIAGE_ERROR', error=_err(exc)))
    res['log_gates'] = gates
    for line in modops_loggates.summary_lines(gates):
        print(line)
    if gates.get('blockers') and _sp(res):
        finish(gates['reason'], status='UNVERIFIED')

def action_runtime_logs(ctx, launched_at, baseline):
    plugins = {ncf(p) for name, enabled in profile_mods(ctx.profile_dir) if enabled for p in mp(ctx, name,
        'SKSE/Plugins').glob('*.dll')} | smap(ncf, gm(ctx, 'Data/SKSE/Plugins').glob('*.dll'))
    result = _jl('{"components":{},"errors":[],"warnings":[],"missing":[],"generators":{"status":"N/A","reason":"generation_phase_evidence"}}')
    required = {'SKSE': 'skse64.log', 'ModOpsQACoc': COC_LOG, **({'OpenAnimationReplacer': 'OpenAnimationReplacer.log'} if 'openanimationreplacer.dll' in plugins else {})}
    if 'OpenAnimationReplacer' not in required:
        result['components']['OpenAnimationReplacer'] = {**st_r('N/A', 'not_enabled'),
            **({'baseline_error': baseline['OpenAnimationReplacer.log']} if gt_d(baseline, 'OpenAnimationReplacer.log') else {})}
    for component, filename in required.items():
        row = {**_jl('{"status":"UNVERIFIED","errors":[],"warnings":[]}'), 'path': str((path := ini_p(ctx, 'SKSE', filename)))}
        rw = _w(row)
        if is_dict((old := baseline.get(filename))):
            rw('baseline_error', old)
        try:
            chk((info := path.stat()).st_mtime >= launched_at and info.st_size <= 8000000,
                'STALE_LOG' if info.st_mtime < launched_at else 'LOG_EXCEEDS_REVIEW_BOUND')
            data = rbytes(path)
            chk(old is not None and ndict(old), 'LOG_BASELINE_UNVERIFIED')
            full_text = dec_sr(data)
            chk(component != 'SKSE' or 'SKSE64 runtime: initialize' in full_text, 'CURRENT_LAUNCH_MARKER_MISSING')
            chk(full_text.strip() and data.startswith(old), 'EMPTY_LOG' if not full_text.strip() else 'ACTION_LOG_CHANGED_SINCE_BASELINE')
            appended = data[len(old):]
            if (boundary := old.rsplit(b'\n', 1)[-1] if old and new(old, b'\n') else b'') and not appended:
                raise ValueError('ACTION_LOG_BASELINE_LINE_INCOMPLETE')
            for line in dec_sr(boundary + appended).splitlines():
                if (sev := vlow(lvl, 1) if (lvl := _QR114.search(line)) else None) in _QT62:
                    vapp(row, 'warnings', line[:500])
                elif sev in _QT61 or (sev is None and _QR115.search(line)):
                    vapp(row, 'errors', line[:500])
            rw('errors warnings', row['errors'][:30], row['warnings'][:30])
            if boundary and b'\n' not in appended and nv(row, 'errors'):
                rw('error', 'ACTION_LOG_BASELINE_LINE_INCOMPLETE')
                vapp(result, 'missing', component)
            else:
                rw('status', 'FAIL' if row['errors'] else 'PASS')
            for k in ('errors', 'warnings'):
                vext(result, k, ({'component': component, 'line': ln} for ln in row[k]))
        except _E_OV as exc:
            rw('error', str(exc))
            vapp(result, 'missing', component)
        result['components'][component] = row
    result['status'] = 'FAIL' if result['errors'] else 'UNVERIFIED' if result['missing'] else 'PASS'
    return result

def classify_exit(code, *, crash=None, hung=False):
    return 'crash' if crash or (code is not None and (code in _QT116 or code >= 3221225472)
        and code != 3221225786) else 'hang' if hung else 'external_close' if code in _QT60 else 'unknown'

class ExitWatch:

    def __init__(self, pid):
        self.k = wdll('kernel32')
        self.handle = _apis(self.k, 'OpenProcess:H D B D')[0](1052672, False, pid)

    def report(self, crash, hung):
        code = DWORD()
        wf, gec = _apis(self.k, 'WaitForSingleObject:D H D,GetExitCodeProcess:B H P')
        vh = self.handle
        val = code.value if (ex := bool(vh) and wf(vh, 0) == 0) and gec(vh, _byr(code)) else None
        stk = not ex and bool(vh) and hung()
        return {'exit_code': val, 'exited': ex, 'classification': classify_exit(val, crash=crash, hung=stk)} if ex or stk or crash or not vh else None

    def close(self):
        if self.handle:
            _apis(self.k, 'CloseHandle:B H')[0](self.handle)
        self.handle = None

def _skyrim_pid_alive(pid, enumerate_pids):
    def fb():
        return pid in enumerate_pids()
    if not_nt():
        return fb()
    try:
        open_p, wait_fn, query_fn, cl_fn = _apis(wdll('kernel32'),
            'OpenProcess:H D B D,WaitForSingleObject:D H D,QueryFullProcessImageNameW:B H D W P,CloseHandle:B H')
        if not (handle := open_p(1052672, False, pid)):
            return fb()
        try:
            return (False if st1 == 0 else fb()) if (st1 := wait_fn(handle, 0)) != 258 else fb() if not query_fn(handle, 0,
                (buf := create_unicode_buffer(32768)), _byr(DWORD(32768))) else False if (st2 := wait_fn(handle, 0)) == 0 else (
                ncf(Path(buf.value)) == 'skyrimse.exe' if st2 == 258 else fb())
        finally:
            cl_fn(handle)
    except _E_AOV:
        return fb()

def _adjust_camera_pitch(target_pitch, read_state, move_mouse, *, tolerance=0.13, limit=32, current=None, err_cls=ActionQAError,
    bad_target='CAMERA_PITCH_TARGET_UNVERIFIED', bad_pitch='CAMERA_PITCH_UNVERIFIED', bad_reset='CAMERA_RESET_UNVERIFIED', check_after=True):
    current = current or read_state()
    _must(_fnum(target_pitch), bad_target, err_cls)
    pixels = 1500
    for _ in range(limit):
        _must(_fnum((val := current.get('pitch'))), bad_pitch, err_cls)
        if abs((err := target_pitch - val)) <= tolerance:
            return current
        move_mouse((step := pixels if err > 0 else -pixels))
        _must(_fnum((new_p := (updated := read_state()).get('pitch'))), bad_pitch, err_cls)
        if abs(target_pitch - new_p) >= abs(err):
            move_mouse(-2 * step)
            _must(not check_after or _fnum((new_p := (updated := read_state()).get('pitch'))), bad_pitch, err_cls)
            if abs(target_pitch - new_p) >= abs(err):
                pixels = max(2, pixels // 2)
        current = updated
    raise err_cls(bad_reset)

def run_action_qa(sender, native, capture, health_check, process_alive, window_state, logs, clock=None, sleep=None, health_and_process=None,
    defer_equipment_restore=False, place_spot=False, pin_camera=False):
    clock = _ck(clock)
    sleep = _sl(sleep)
    calm_seen = []
    atk_v = atk_t = None
    stale = spot_out = z_fr = False
    started = clock()
    end_s = started + ACTION_QA_BUDGET_S
    wh = callable(ga(sender, 'wheel'))

    def _es():
        return g_sec(clock, started)

    def _dl(t):
        return min(end_s, clock() + t)

    def _nt():
        return getattr(native, 'stage_timings', ())

    def _sent():
        return sender.sent - pre_sent

    result = {**_jl('{"status":"UNVERIFIED","claim":"exercised_actions_observed_stability","animation_review":"REVIEW_REQUIRED",'
        '"balance_review":"N/A_QA_PROTECTION","groups":[],"frame_sequence":[],"focus_reruns":[],"native_reruns":[]}'), 'limit_s': ACTION_QA_BUDGET_S}
    row = rw = pending = previous = heavy_t = rname = initial = init_p = None
    latency_start = len(getattr(native, 'latencies_s', ()))
    timeouts_start = gaf(native, 'reply_timeouts')
    stages_start = len(_nt())
    guard_timings = {}

    def _pfc():
        return row.pop('failing_criterion', None)

    def crep(k, v):
        sdd(row, 'camera_report')[k] = v

    def latched(s):
        nonlocal atk_v, atk_t
        if nint((val := s.get('attack_state'))) or val <= 0:
            atk_v = atk_t = None
            return False
        if atk_v != val:
            atk_v = val
            atk_t = clock()
        return clock() - atk_t >= ATTACK_LATCH_S

    def act_ready(s):
        if qa_native_ready(s):
            calm_seen.append(True)
            return True
        return bool(calm_seen) and qa_native_ready(s, allow_combat=True)

    def timed(name, fn):
        t0 = clock()
        try:
            return fn()
        finally:
            el = max(0.0, clock() - t0)
            upd_k((item := guard_timings.setdefault(name, _jl('{"count":0,"total_s":0.0,"max_s":0.0,"samples_s":[]}'))), 'count total_s max_s',
                item['count'] + 1, item['total_s'] + el, max(item['max_s'], el))
            vapp(item, 'samples_s', r3(el))

    def _fg():
        return timed('focus_guard', sender.guard)

    def focus_guard():
        _must(clock() < end_s, 'ACTION_TIME_BUDGET')
        _fg()
    nguard = _native_poll_guard(focus_guard)

    def nr(c, timeout=NATIVE_REQUEST_TIMEOUT_S):
        return native.request(c, guard=nguard, timeout=timeout)

    def heavy_check(strict=False):
        nonlocal heavy_t
        _must(clock() < end_s, 'ACTION_TIME_BUDGET')
        if strict or heavy_t is None or clock() - heavy_t >= 1.0:
            if health_and_process:
                failed, alive = timed('health_and_process', health_and_process)
            else:
                failed = timed('health_check', health_check)
                alive = (not failed or strict) and timed('process_alive', process_alive)
            _must(strict or (not failed and alive), 'GAME_HEALTH_FAILED', status='FAIL')
            _must(gnis((window := timed('window_state', window_state)), 'hung'), 'ACTION_WINDOW_HUNG', status='FAIL')
            if strict:
                _must(_win_ok(window), 'ACTION_RESPONSIVENESS_UNVERIFIED')
                _must(alive and not failed, 'GAME_HEALTH_FAILED', status='FAIL')
            heavy_t = clock()
        _fg()
        return {'process_alive': alive, 'no_new_crash': not failed, 'window': window} if strict else None

    def guard():
        return timed('guard', heavy_check)

    def state(pred=None, until=None, criterion=None, obs=12, retry=False, rg=None, cmd='state'):
        nonlocal stale
        (rg or guard)()
        if is_text(pred):
            p0 = pred
            pred = lambda s: _all_is(s, p0)
        deadline = _dl(obs) if pred else None
        if until is not None:
            deadline = min(deadline, until)
            _must(clock() < deadline, 'ACTION_OBSERVATION_DEADLINE')
        stage_index = len(_nt())
        observed_ids = set()

        def observe(reply):
            nonlocal stale
            latched(reply)
            g = reply.get
            if g('weapon_drawn') is True and not qa_controls_on(reply):
                stale = True
            if row and reply and (not (ident := g('request_id')) or ident not in observed_ids):
                mc_en = g('movement_controls_enabled')
                st_cur = g('stamina_current')
                vapp(row, 'state_samples', mku(pick_g(reply, _ACTION_SAMPLE_FIELDS),
                    't_s movement_controls_disabled stamina_depleted command result', _es(),
                    not mc_en if g('control_map_present') is True and is_bool(mc_en) else None,
                    st_cur <= 0 if g('stamina_valid') is True and _fnum(st_cur) else None, g('command', cmd), 'REPLY'))
                if ident:
                    observed_ids.add(ident)
            return pred(reply) if pred else True
        try:
            try:
                reply = nr(cmd, _cl((deadline or end_s) - clock(), 0.05, NATIVE_REQUEST_TIMEOUT_S))
            except NativeQAError as exc:
                if not retry or str(exc) not in NATIVE_RERUN_ERRORS:
                    raise
                reply = {}
            if pred or not (observe(reply) and act_ready(reply)):
                try:
                    reply = native.await_state(reply, observe if pred else lambda r: observe(r) and act_ready(r), guard=nguard,
                        timeout=max(0, deadline - clock()) if pred else NATIVE_READY_WAIT_S, retry_timeouts=retry or not pred)
                except NativeQAError as exc:
                    if pred or _no_nuv(exc):
                        raise
            if not act_ready(reply):
                if row:
                    rw('failing_criterion', 'native_ready')
                raise ActionQAError('NATIVE_ACTION_STATE_UNVERIFIED')
            return reply
        except _EX0:
            if row:
                row.setdefault('failing_criterion', criterion or ('state_predicate' if pred else 'native_ready'))
            raise
        finally:
            if row:
                for stg in _nt()[stage_index:]:
                    if (g := stg.get)('result') != 'REPLY':
                        vapp(row, 'state_samples', mku(dict.fromkeys(_ACTION_NULL_FIELDS), 't_s request_id command result error',
                            r3(g('started_monotonic_s', clock()) + g('elapsed_s', 0) - started), g('request_id'), g('command'), g('result'), g('error')))
                row['state_samples'].sort(key=ig('t_s'))

    def cstate(pred, t=8, cr=None):
        return state(pred, None, cr, t, True, focus_guard)

    def start_capture(label):
        box = {}
        return (_thr(lambda: box.update(frame=_te(lambda: capture('action-' + label), None, lambda exc: {'error': str(exc)}))), box)

    def get_capture(job):
        thread, box = job
        dl = _dl(3.5)
        while thread.is_alive() and clock() < dl:
            guard()
            thread.join(0.05)
            if thread.is_alive():
                sleep(0.01)
        _must(not thread.is_alive(), 'ACTION_CAPTURE_TIMEOUT')
        _must(_save_check_world_frame((frame := box.get('frame'))) and ng(frame, 'error'), 'ACTION_SCREENSHOT_UNREADABLE')
        return frame

    def join_pending():
        nonlocal pending
        if pending and pending[0].is_alive():
            pending[0].join(3)
        pending = None

    def _act_ok(s):
        return gis(s, 'blocking' if rname == 'block' else 'casting_flames') if rname in ('block',
            'flames') else qa_attack_evidence(rname == 'power_attack', gmap(row, 'attack_base'), s)

    def held():
        nonlocal pending
        is_sprint = rname == 'jump_sprint'
        sprint_end = deadline if is_sprint else None
        active_guard = focus_guard if is_sprint else guard
        active_guard()
        tap_at = clock()
        tap_n = 0

        def active(s):
            nonlocal tap_at, tap_n
            if is_sprint:
                _must(not s or act_ready(s), 'NATIVE_ACTION_STATE_UNVERIFIED')
                _must(not (gis(s, 'sprinting') and clock() > sprint_end), 'SPRINT_OBSERVATION_DEADLINE')
                if (gnis(s, 'sprinting') and callable((retap := ga(sender, 'retap')))
                    and is_int((scan := vget(row['input'], -1, 'sprint_scan') if row['input'] else None)) and gis(s, 'moving_forward')
                    and tap_n < SPRINT_MAX_RETAPS and clock() - tap_at >= SPRINT_RETAP_S and clock() < sprint_end - 0.3):
                    active_guard()
                    retap(scan)
                    tap_at = clock()
                    tap_n += 1
                    rw('sprint_retaps', tap_n)
                return s.get("sprinting") is True
            return _act_ok(s)
        rw('during', state(active, sprint_end, 'sprinting_true' if is_sprint else rname + '_active',
            NATIVE_REQUEST_TIMEOUT_S if rname in ('power_attack', 'block', 'flames') else 12, is_sprint, active_guard))
        if not pending:
            pending = start_capture(rname)

    def level_camera(tol=0.13, current=None):
        return _adjust_camera_pitch(init_p, state, lambda step: (guard(), sender.mouse(0, step, steps=2)), tolerance=tol, current=current,
            check_after=False)

    def loco_ok(flag, dl, current=None):
        dl = min(dl, clock() + SPRINT_OBSERVE_S)

        def enabled(sample):
            _must(act_ready(sample), 'NATIVE_ACTION_STATE_UNVERIFIED')
            return gis(sample, flag) and qa_input_ready(sample, allow_latched=latched(sample))
        if not current or not enabled(current):
            current = state(enabled, dl, flag, 12, False, focus_guard)
        _must(clock() < dl, 'ACTION_OBSERVATION_DEADLINE')
        return current

    def state_or(err_reason, *a):
        try:
            return state(*a)
        except NativeQAError as exc:
            if _no_nuv(exc):
                raise
            raise ActionQAError(err_reason) from exc

    def input_ok(until=None):
        nonlocal spot_out
        out_seen = False

        def is_ready(s):
            nonlocal out_seen
            if not qa_controls_on(s):
                out_seen = True
                return False
            return act_ready(s) and qa_input_ready(s, allow_latched=latched(s))
        rep = state_or('NATIVE_ACTION_STATE_UNVERIFIED', is_ready, until, 'input_ready', NATIVE_CONTROLS_WAIT_S, True)
        if out_seen:
            spot_out = True
            if (wait_s := _cl(until - clock() - 0.5, 0.0, 1.2) if until is not None else 1.2) > 0:
                sleep(wait_s)
        return rep

    def key(name, ms=80, during=False, until=None, ready=True):
        if ready:
            try:
                input_ok(until)
            except ActionQAError as exc:
                if str(exc) == 'ACTION_OBSERVATION_DEADLINE' and name == 'R':
                    raise ActionQAError('WEAPON_TRANSITION_DEADLINE') from exc
                raise
        guard()
        _must(until is None or clock() + ms / 1000 < until, 'WEAPON_TRANSITION_DEADLINE' if name == 'R' else 'ACTION_OBSERVATION_DEADLINE')
        vapp(row, 'input', {'key': name, 'hold_ms': ms})
        sender.key(name, ms, during=held if during else None)

    def toggle_r(want, check, crit=None, until=None, timeout=12, force_retry=False, clr=False):
        nonlocal spot_out
        attempt = 0
        try:
            while True:
                key('R', 80, False, until)
                tries = 3 if force_retry or spot_out else 1
                win = 3.5 if rname == 'flames' else _cl(1 + max(ga(native, 'latencies_s') or [0]), 3.5, NATIVE_REQUEST_TIMEOUT_S)
                try:
                    res_s = state(lambda s: check(s) is want, until, crit, (_cl(until - clock(), 0.5, win) if until is not None else win)
                        if attempt + 1 < tries else timeout)
                    _must(until is None or clock() <= until, 'WEAPON_TRANSITION_DEADLINE')
                    return res_s
                except NativeQAError as exc:
                    attempt += 1
                    if attempt >= tries or _no_nuv(exc) or (until is not None and clock() >= until - 0.5):
                        raise
                    _pfc()
        finally:
            if clr:
                spot_out = False

    def recycle_stance():
        nonlocal stale, spot_out
        had = stale or spot_out
        stale = False
        if had:
            sleep(1.2)
        for want in (False, True) if gis(state(), 'weapon_drawn') else (True,):
            toggle_r(want, lambda s: s.get('weapon_drawn'), None, None, NATIVE_REQUEST_TIMEOUT_S, had)
        stale = spot_out = False

    def button(name, ms, during=True):
        idle = input_ok()
        if stale:
            recycle_stance()
            idle = input_ok()
        if rname in _QT51 and nany(('button' in i for i in row['input'])):
            rw('attack_base', idle)
            _must(geq(idle, 'attack_state', 0) or qa_attack_events_live(idle), 'ATTACK_STATE_STUCK')
        vapp(row, 'input', {'button': name, 'hold_ms': ms})
        guard()
        sender.button(name, ms, during=held if during else None)

    def wait_drawn(cmd='state'):
        try:
            return state('weapon_drawn', end_s, None, 6.0 if cmd == 'draw' else 3.5, False, None, cmd)
        except _EX0:
            _pfc()
            return state()

    def set_drawn(current, drawn, force_retry=False):
        dl = _dl(12)
        pre = None

        def check_w(s):
            _must(act_ready(s), 'NATIVE_ACTION_STATE_UNVERIFIED')
            _must(gis(s, 'sword_right') and (gis(s, 'flames_left') or (drawn and gis(s, 'left_empty'))), 'WEAPON_EQUIPMENT_UNVERIFIED')
            _must(is_bool(s.get('weapon_drawn')), 'WEAPON_DRAW_STATE_UNVERIFIED')
            return s['weapon_drawn']

        def can_toggle(s):
            nonlocal pre
            if check_w(s) is drawn:
                if drawn and nv(row, 'input') and 'predrawn' not in row and not pre:
                    pre = s
                    return True
                raise ActionQAError('WEAPON_TOGGLE_SOURCE_UNVERIFIED')
            return gis(s, 'ready_weapon_input_enabled')
        if not can_toggle(current):
            state(can_toggle, dl, 'ready_weapon_input_enabled')
        if pre:
            ident = pre.get('request_id')
            rw('predrawn', {'t_s': nx((x['t_s'] for x in reversed(row['state_samples']) if ident and geq(x, 'request_id', ident)), _es()),
                'request_id': ident})
            state(lambda s: check_w(s) is True and gis(s, 'ready_weapon_input_enabled'), dl, 'ready_weapon_input_enabled')
            if not can_toggle((current := toggle_r(False, check_w, 'weapon_sheathed_before_draw', dl, 12, force_retry, True))):
                state(can_toggle, dl, 'ready_weapon_input_enabled')
        return toggle_r(drawn, check_w, 'weapon_drawn' if drawn else 'weapon_sheathed', dl, 12, force_retry, True)

    def camera_is(val, first):
        return _all_is(val, 'first_person !third_person' if first else '!first_person third_person')

    def set_camera(current, first):
        criterion = 'first_person_true' if first else 'third_person_true'

        def at_target(s):
            _must(camera_is(s, first) or camera_is(s, not first), 'CAMERA_STATE_UNVERIFIED')
            return camera_is(s, first)
        if not at_target(current):
            at_target((current := input_ok()))
        dl = _dl(12)
        attempts = 0
        while clock() < dl:
            if not at_target(current):
                _must(attempts < 2, 'NATIVE_STATE_UNVERIFIED', NativeQAError)
                try:
                    if not at_target((current := input_ok(dl))):
                        key('F', 80, False, dl, False)
                        attempts += 1
                except ActionQAError as exc:
                    if str(exc) not in _QT59:
                        raise
                    break
            if (rem := dl - clock()) <= 0:
                break
            try:
                reply = state('first_person !third_person' if first else '!first_person third_person', None, criterion, min(5.0, rem),
                    attempts != 1, focus_guard)
                _pfc()
                return reply
            except NativeQAError as exc:
                if str(exc) not in ('NATIVE_STATE_UNVERIFIED', *NATIVE_RERUN_ERRORS) or clock() >= dl:
                    raise
                current = cstate(act_ready, dl - clock(), criterion)
        rw('failing_criterion', criterion)
        raise NativeQAError('NATIVE_STATE_UNVERIFIED')

    def place_at_spot(require_controls=True):
        nonlocal spot_out
        spot_out = False
        for attempt in range(2):
            _fg()
            _must(gis(nr('spot'), 'ok'), 'QA_SPOT_REFUSED')
            out_seen = False
            heights = [None]

            def at_spot_ready(s):
                nonlocal out_seen
                if require_controls and not qa_controls_on(s):
                    out_seen = True
                    return False
                heights.append(s.get('pos_z'))
                return act_ready(s) and qa_at_spot(s) and vok(heights, -2) and abs(heights[-1] - heights[-2]) < 0.5
            try:
                placed = cstate(at_spot_ready, 8, 'at_qa_spot')
                if out_seen:
                    spot_out = True
                    sleep(1.2)
                break
            except NativeQAError as exc:
                if _no_nuv(exc):
                    raise
                if attempt == 0 and out_seen:
                    _pfc()
                    try:
                        input_ok()
                    except ActionQAError as wait_exc:
                        if str(wait_exc) != 'NATIVE_ACTION_STATE_UNVERIFIED':
                            raise
                        rw('failing_criterion', 'at_qa_spot')
                        raise ActionQAError('QA_SPOT_UNVERIFIED') from wait_exc
                    if not spot_out:
                        spot_out = True
                        sleep(1.2)
                    continue
                raise ActionQAError('QA_SPOT_UNVERIFIED') from exc
        _pfc()
        rw('qa_spot', pick_g(placed, _QT58))
        return placed

    def frame_camera():
        nonlocal z_fr
        _fg()
        framed = state_or('CAMERA_FRAME_UNVERIFIED', qa_camera_framed, None, 'camera_framed', 8, True, focus_guard, 'camera_frame')
        _pfc()
        z_fr = True
        rw('camera_frame', pick_k(framed, _QT57))
        return framed

    def clear_view(tag):
        if not (place_spot and pin_camera):
            return
        _fg()
        try:
            reply = nr('camera_los')
        except NativeQAError as exc:
            if (em := str(exc)) not in NATIVE_RERUN_ERRORS:
                raise
            rec = {**_jl('{"attempts":[],"clear":false,"steps":0,"unavailable":true}'), 'error': em}
        else:
            los = pick_g(reply, _QT56)
            rec = mkd('attempts clear steps chosen_yaw', [los], False, 0, los.get('yaw'))
            if gnis(reply, 'los_checked'):
                rec['unavailable'] = True
            else:
                cx, cy = gg(los, 'camera_x camera_y')
                if _fnum(cx) and _fnum(cy) and cx < QA_SPOT['x'] - 650.0 and abs(cy - QA_SPOT['y']) < 80.0:
                    los['foliage_fringe'] = True
                rec['clear'] = _all_is(los, 'los_head_clear los_feet_clear') and not los.get('foliage_fringe')
        sdd(row, 'camera_clear')[tag] = rec
        return rec

    def wheel_steps(step, total):
        for _ in range(total // 6):
            guard()
            sender.wheel(step)
            sleep(0.1)

    def record_trace(limit=None):
        events = getattr(sender, 'key_events', ())[key_trace_start:]
        return [{**ev, 't_s': r3(ev['monotonic_s'] - started)} for ev in (events[-limit:] if limit else events)]

    group_names = _QT55
    regain_focus = ga(sender, 'regain_focus')
    focus_reruns = {}
    native_reruns = {}
    start_at = z_det = pre_sent = key_trace_start = trace_lost = 0
    flames_at = -9.0

    def settle_flames():
        if (w := flames_at + 3.2 - clock()) > 0:
            _nap(clock, sleep, end_s, w)
    try:
        while True:
            try:
                if not initial:
                    initial = state()
                    _must((camera_is(initial, True) or camera_is(initial, False)) and gfl(initial, 'weapon_drawn'),
                        'INITIAL_CAMERA_OR_SHEATH_UNVERIFIED')
                    init_p = initial.get('pitch')
                    previous = get_capture(start_capture('baseline'))
                    vapp(result, 'frame_sequence', previous['path'])
                for name in group_names[start_at:]:
                    rname = name
                    row = {**_jl('{"status":"UNVERIFIED","input":[],"state_samples":[]}'), 'name': name, 'started_s': _es()}
                    rw = _w(row)
                    if name in native_reruns:
                        rw('attempt rerun_reason', 2, sub2(native_reruns, name, 'reason'))
                    vapp(result, 'groups', row)
                    pending = None
                    pre_sent = sender.sent
                    key_trace_start = len(getattr(sender, 'key_events', ()))
                    trace_lost = getattr(sender, 'key_events_dropped', 0)
                    judged = pin_camera and name in CAMERA_JUDGED_GROUPS
                    soft = judged and name != 'third_person'
                    shot_ok = True
                    pitch_stale = False

                    def soft_camera(step, fn, *args, **kw):
                        if not soft:
                            return fn(*args, **kw)
                        try:
                            return fn(*args, **kw)
                        except _EX0 as exc:
                            if (em := str(exc)) not in (CAMERA_ONLY_REASONS if isinstance(exc, ActionQAError) else ('NATIVE_STATE_UNVERIFIED',)):
                                raise
                            _pfc()
                            crep(step, _unverified(em))
                            return

                    def soft_fail(rkey, reason):
                        nonlocal shot_ok
                        if not soft:
                            raise ActionQAError(reason)
                        crep(rkey, _unverified(reason))
                        shot_ok = False
                    if place_spot:
                        if (placed := soft_camera('place_at_spot', place_at_spot)) is None:
                            shot_ok, pitch_stale = _QT120
                        else:
                            init_p = placed.get('pitch')
                    current = cstate(act_ready, 12, 'native_ready') if name == 'third_person' else state()
                    if soft:
                        if (framed := soft_camera('frame_camera', frame_camera)) is None:
                            shot_ok = False
                        else:
                            current = framed
                    if name == 'third_person':
                        current = set_camera(current, False)
                        if place_spot and not qa_at_spot(current):
                            current = placed = place_at_spot()
                            init_p = placed.get('pitch')
                        if pin_camera:
                            frame_camera()
                        if wh:
                            wheel_steps(-6, THIRD_PERSON_ZOOM_DETENTS)
                            current = state()
                            z_det = rw('zoom_out_detents', THIRD_PERSON_ZOOM_DETENTS)
                            if pin_camera:
                                current = frame_camera()
                    elif name == 'jump_sprint':
                        deadline = _dl(SPRINT_OBSERVE_S)
                        loco_ok('jump_input_enabled', deadline, current)
                        jumps = gnum(current, 'jump_events')
                        for row['jump_presses'] in _QT54:
                            key('Space', 150, False, min(end_s, deadline + 0.15), False)
                            land_at = clock() + 1
                            deadline = min(end_s, deadline + 1.15)
                            binding = loco_ok('sprint_input_enabled', deadline)
                            if clock() < land_at:
                                sleep(land_at - clock())
                                binding = loco_ok('sprint_input_enabled', deadline)
                            if gnum(binding, 'jump_events') > jumps:
                                break
                        else:
                            raise ActionQAError('JUMP_NOT_OBSERVED')
                        _must(is_int((sprint_scan := binding.get('sprint_scan'))) and 1 <= sprint_scan < 255
                            and sprint_scan not in gv(SCAN, 'W Space R F'), 'SPRINT_BINDING_UNVERIFIED')
                        guard()
                        _must((sprint_observe_s := deadline - clock()) > 0, 'ACTION_OBSERVATION_DEADLINE')
                        vapp(row, 'input', mkd('forward_scan sprint_scan forward_lead_ms hold_ms observe_limit_ms', SCAN['W'], sprint_scan, 300, 2000,
                            int(1000 * sprint_observe_s)))
                        sender.sprint(sprint_scan, 2000, during=held, until=deadline)
                        heavy_check(1)
                        _must(g2(row, 'during', 'sprinting') is True, 'SPRINT_STATE_UNVERIFIED')
                    elif name == 'draw_sword':
                        current = set_drawn(current, True)
                    elif name in _QT53:
                        if judged:
                            clear_view(name)
                        if _all_is((first_a := state()), 'aim_known !aim_actor') and _fnum(first_a.get('pitch')):
                            rw('aim_mode aim', 'level_clear', first_a)
                        else:
                            row['aim_mode'], dy, prev = _QT119
                            for moves in range(5):
                                if not _fnum((pitch := (cur_a := state()).get('pitch'))):
                                    break
                                if pitch <= -1.1 and _all_is(cur_a, 'aim_known !aim_actor'):
                                    rw('aim', cur_a)
                                    break
                                if moves < 4:
                                    if prev is not None and pitch >= prev:
                                        dy = -dy
                                    prev = pitch
                                    guard()
                                    sender.mouse(0, dy, steps=8)
                            _must('aim' in row, 'AIM_AWAY_FROM_NPCS_UNVERIFIED')
                        _must(gis(current, 'sword_right') and (gis(current, 'left_empty') or (name == 'flames'
                            and (name in focus_reruns or name in native_reruns) and gis(current, 'flames_left'))), 'SWORD_BLOCK_SETUP_UNVERIFIED')
                        if name == 'flames':
                            try:
                                reply = state(cmd='flames')
                                flames_at = clock()
                                refused = gnis(reply, 'flames_left') and gis(reply, 'in_combat')
                            except ActionQAError as exc:
                                if str(exc) != 'NATIVE_ACTION_STATE_UNVERIFIED':
                                    raise
                                refused = True
                                flames_at = clock()
                            if refused:
                                _pfc()
                                state(cmd='combat_quiet')
                                state('!in_combat')
                                state(cmd='flames')
                                flames_at = clock()
                            current = rw('equipment', state('flames_left sword_right'))
                            sleep(0.8 if geq(current, 'last_graph_event', 'SBF_ReadyStart') else 0.4)
                            if gfl((current := state('flames_left sword_right')), 'weapon_drawn') and gfl((current := wait_drawn()), 'weapon_drawn'):
                                stale = False
                                for a in (0, 1):
                                    try:
                                        settle_flames()
                                        current = set_drawn(state(lambda s: geq(s, 'attack_state', 0) and gis(s, 'ready_weapon_input_enabled'),
                                            end_s, 'ready_weapon_input_enabled'), True, True)
                                        break
                                    except NativeQAError as exc:
                                        if a or _no_nuv(exc):
                                            raise
                                        _pfc()
                                        state(cmd='flames')
                                        flames_at = clock()
                                        if gis(wait_drawn(), 'weapon_drawn'):
                                            break
                                sleep(0.5)
                        if name == 'light_attacks':
                            button('left', 80, False)
                            sleep(0.35)
                            button('left', 100)
                        else:
                            btn, ms = _QT121 if name == 'power_attack' else ('right', 1800 if name == 'flames' else 1000)
                            for a in (0, 1):
                                try:
                                    button(btn, ms)
                                    break
                                except NativeQAError as exc:
                                    if a or _no_nuv(exc):
                                        raise
                                    _pfc()
                                    recycle_stance()
                                    sleep(0.35)
                        during = gmap(row, 'during')
                        _must(_act_ok(during), {'block': 'BLOCK', 'flames': 'CAST'}.get(name, 'ATTACK') + '_STATE_UNVERIFIED')
                        if name == 'flames':
                            if _fnum((mp0 := current.get('magicka_current'))) and _fnum((mp1 := during.get('magicka_current'))):
                                _must(mp1 < mp0 or gnum(during, 'spell_cast_events') > gnum(current, 'spell_cast_events'), 'CAST_MAGICKA_UNCHANGED')
                            settle_flames()
                        rw('camera_during', mkd('pitch target_pitch third_person aim_mode', (dp := during.get('pitch')), init_p,
                            during.get('third_person'), row.get('aim_mode')))
                        if geq(row, 'aim_mode', 'level_clear') and not (soft and pitch_stale) and (gnis(during, 'third_person') or not _fnum(dp)
                            or abs(dp - init_p) > 0.35):
                            soft_fail('level_during_action', 'CAMERA_NOT_LEVEL_DURING_ACTION')
                    else:
                        if gfl(current, 'weapon_drawn'):
                            rw('weapon_state_at_start', 'sheathed')
                            sleep(0.6)
                            if gfl((current := wait_drawn('draw')), 'weapon_drawn'):
                                current = set_drawn(current, True, True)
                            sleep(2.0)
                        current = set_drawn(current, False, True)
                        if z_det and wh:
                            wheel_steps(6, z_det)
                            rw('zoom_restored_detents', z_det)
                            z_det = 0
                            current = state()
                        if z_fr:
                            _fg()
                            _must(gis(nr('camera_unframe'), 'ok'), 'CAMERA_UNFRAME_REFUSED')
                            current = cstate('zoom_valid !zoom_framed_by_qa', 8, 'camera_unframed')
                            z_fr = False
                            rw('camera_unframed', _pg(current, 'zoom_target zoom_current'))
                        current = set_camera(current, True)
                        rw('aim_restored', level_camera(0.12))
                    if name != 'sheathe_first_person':
                        if soft and pitch_stale:
                            crep('level', st_r('SKIPPED', 'PITCH_AT_SPOT_UNKNOWN'))
                        elif gnis((level := level_camera(0.13, gor(row, 'during', current))), 'third_person') or abs(level['pitch'] - init_p) > 0.13:
                            soft_fail('level', 'THIRD_PERSON_LEVEL_UNVERIFIED')
                        else:
                            rw('camera_level', {**_pg(level, 'third_person pitch'), 'target_pitch': init_p})
                        if wh:
                            sleep(0.08)
                    if judged and not pending:
                        clear_view(name)
                    if judged and shot_ok:
                        if not pending:
                            if (ensure := soft_camera('camera_framed_at_shot', state, qa_camera_framed, None, criterion="camera_framed_at_shot",
                                obs=6, retry=True, rg=focus_guard)) is None:
                                shot_ok = False
                            else:
                                rw('camera_frame_at_shot', pick_k(ensure, _QT52))
                        elif row.get('during') and not qa_camera_zoom_framed(row['during']):
                            soft_fail('camera_frame_lost_during_action', 'CAMERA_FRAME_LOST_DURING_ACTION')
                    if shot_ok:
                        frame = rw('screenshot', get_capture(pending or start_capture(name)))
                        vapp(result, 'frame_sequence', frame['path'])
                        rw('frame_delta', grid_luminance_difference(previous['image'], frame['image']))
                        previous = frame
                    else:
                        join_pending()
                        crep('shot', st_r('SKIPPED', 'CAMERA_FRAMING_NOT_VERIFIED'))
                    guard()
                    if name in _QT51:
                        rw('attack_state_latched', gne(rw('after', state_or('ATTACK_STATE_STUCK', lambda s: geq(s, 'attack_state', 0) or latched(s)
                            or (qa_attack_events_live(s) and qa_input_ready(s, allow_latched=True)), None, 'attack_state_idle',
                            NATIVE_READY_WAIT_S + ATTACK_LATCH_S, True)), 'attack_state', 0))
                    else:
                        rw('after', state())
                    rw('runtime_logs inputs_sent key_events key_events_dropped', logs(), _sent(), record_trace(),
                        getattr(sender, 'key_events_dropped', 0) - trace_lost)
                    _must((k0 := sub2(row, 'runtime_logs', 'status')) == 'PASS', 'ACTION_RUNTIME_LOGS_' + k0, status=k0)
                    if shot_ok and vle(row, 'frame_delta', 0):
                        soft_fail('frame_delta', 'ACTION_FRAME_UNCHANGED')
                    row.update(heavy_check(1))
                    if name in CAMERA_RECHECK_GROUPS and shot_ok:
                        try:
                            guard()
                            if place_spot and pin_camera:
                                place_at_spot(False)
                                frame_camera()
                                clear_view(name + '-recheck')
                            level_camera(0.12)
                            sleep(0.08)
                            rw('camera_extra_screenshot', get_capture(start_capture(name + '-recheck')))
                        except (ActionQAError, NativeQAError, OSError, ValueError) as extra_exc:
                            rw('camera_extra_error', str(extra_exc))
                    rw('status reason ended_s', 'PASS', 'EXERCISED_OBSERVED_STABILITY', _es())
                upd_k(result, 'equipment_restore completion_safety status reason',
                    {'status': 'DEFERRED_TO_FULL_QA'} if defer_equipment_restore else state('equipment_restored', cmd='equipment_restore'),
                    heavy_check(1), 'PASS', 'EXERCISED_OBSERVED_STABILITY')
                break
            except (ActionQAError, NativeQAError, ForegroundLost, OSError, ValueError, TypeError) as exc:
                em = str(exc)
                rerun = False
                if isinstance(exc, ForegroundLost) and row and rname not in focus_reruns and callable(regain_focus):
                    focus_reruns[rname] = (note := mkd('group reason regained inputs_sent at_s key_events', rname, em,
                        (rerun := bool(_te(regain_focus, False))), _sent(), _es(), record_trace(12)))
                    vapp(result, 'focus_reruns', note)
                elif isinstance(exc, NativeQAError) and em in NATIVE_RERUN_ERRORS and row and rname not in native_reruns and rname in group_names:
                    ss = gseq(row, 'state_samples')
                    attempt = {**pick_g(row, _QT50), **mkd('reason ended_s state_samples last_samples inputs_sent', em, _es(), len(ss), list(ss[-3:]), _sent())}
                    native_reruns[rname] = (note := mkd('group reason first_attempt resync', rname, em, attempt, _jl('{"command":"state","ok":false}')))
                    vapp(result, 'native_reruns', note)
                    try:
                        join_pending()
                        note['resync'] = mkd('command ok request_id at_s', 'state', act_ready((sync := nr('state'))), sync.get('request_id'), _es())
                    except (NativeQAError, ActionQAError, ForegroundLost, OSError, ValueError) as sync_exc:
                        note['resync'] = {'command': 'state', 'ok': False, 'error': str(sync_exc)}
                    rerun = sub2(note, 'resync', 'ok')
                if rerun:
                    join_pending()
                    result['groups'].pop()
                    start_at = group_names.index(rname)
                    continue
                status = exc.status if isinstance(exc, ActionQAError) else 'UNVERIFIED'
                if row:
                    rw('status reason ended_s key_events key_events_dropped', status, em, _es(), record_trace(),
                        getattr(sender, 'key_events_dropped', 0) - trace_lost)
                    for k, v in mkd('failing_criterion inputs_sent process_alive no_new_crash window runtime_logs', em, _sent(),
                        timed('process_alive', process_alive), not timed('health_check', health_check), timed('window_state', window_state), logs()).items():
                        row.setdefault(k, v)
                    if pending and not pending[0].is_alive():
                        row.setdefault('screenshot', (frame := vget(pending, 1, 'frame')))
                        if og(frame, 'path'):
                            vapp(result, 'frame_sequence', frame['path'])
                upd_k(result, 'status reason failed_group', status, em, rname if row else 'setup')
                break
    finally:
        lags = getattr(native, 'latencies_s', ())[latency_start:]
        all_stages = _nt()
        for it in guard_timings.values():
            upd_k(it, 'total_s max_s', r3(it['total_s']), r3(it['max_s']))
        upd_k(result, 'elapsed_s native_latency within_budget', (el := _es()),
            mkd('count max_s p50_s reply_timeouts stages setup_stages guard_components', len(lags), r3(max(lags)) if lags else None,
                r3(_med(lags)) if lags else None, gaf(native, 'reply_timeouts') - timeouts_start, list(all_stages[stages_start:]),
                list(all_stages[:stages_start]), guard_timings), el < ACTION_QA_BUDGET_S)
        if nv(result, 'within_budget'):
            upd_k(result, 'status reason', 'UNVERIFIED', 'ACTION_TIME_BUDGET')
    return result

def visits_due(visual_checks, smoke, screenshots, gated):
    return bool(visual_checks and (not smoke) and screenshots and gated)

def _shot_on_disk(path):
    return is_text(path) and bool(path) and isf(path)

def _no_backend_verdict(verdict):
    if nis(verdict, dict) or _ns(verdict, 'UNVERIFIED') or 'recheck' in verdict or nsw(gs_o(verdict, 'reason'), 'VISION_NO_VERIFIED_BACKEND:'):
        return False
    leaves = []
    stack = [verdict]
    while stack:
        if ndict((item := stack.pop())) or ndict(gmap(item, 'parts')):
            return False
        if 'attempts' in item:
            leaves.append(item)
        stack.extend(gmap(item, 'parts').values())
    return bool(leaves) and all((gs_o(v, 'reason').startswith('VISION_NO_VERIFIED_BACKEND:') and gno(v, 'answer') and is_list(v['attempts'])
        and v['attempts'] and all((is_dict(a) and _sp(a, 'UNAVAILABLE') and ng(a, 'reason') for a in v['attempts'])) for v in leaves))

def _ui_no_backend_ok(ui):
    import modops_uiqa as uq
    if ndict(ui) or gne(ui, 'phase', 'all') or gnin(ui, 'reason', _QT49):
        return False
    nav = [n for n in gseq(ui, 'navigation') if is_dict(n) and gok(n, 'verdict')]
    return (is_list((checks := ui.get('checks'))) and allm(is_dict, checks)
        and all((_no_backend_verdict(n['verdict']) for n in nav))
        and bool((closes := [c for c in checks if gs_s(c, 'name').endswith('_closed')]))
        and nany((_ns(c) or geq(c, 'name', 'cleanup_closed') for c in closes))
        and uq.MENU_PHASE_REQUIRED | uq.MCM_PHASE_REQUIRED <= {c.get('name') for c in checks}
        and all(((_no_backend_verdict(c['verdict']) and _shot_on_disk(c0('screenshot')) if (c0 := c.get)('verdict') is not None
            else any((gt_i(n, 'step') for n in nav)) and c0('name') in uq.MCM_PHASE_REQUIRED and c0('reason') == 'MCM_NAVIGATION_UNVERIFIED')
            for c in checks if new(gs_s(c, 'name'), '_closed') and gnin(c, 'status', _QT1088)
            and not (gin(c, 'name', uq.MENU_OPTIONAL) and gno(c, 'verdict')))))

def deterministic_vision_fallback(res, listing, *, smoke=False):
    import modops_uiqa as uq
    if smoke or ndict(res) or ndict(listing) or listing.get('error'):
        return
    rows = {r.get('name'): r for r in gseq(listing, 'backends') if is_dict(r)}
    order = []
    for entry in gseq(gmap(listing, 'jobs'), 'vision'):
        if (name := og(entry, 'backend', entry)) == 'none':
            break
        order.append(name)

    def st(key):
        return vget(res, key, 'status') if gt_d(res, key) else None
    return ('DETERMINISTIC_NO_BACKEND' if order
        and nany((g2(rows, b, 'status') != 'UNAVAILABLE' or vget(rows, b, 'reason') not in VISION_ABSENT_REASONS for b in order))
        and all((st(k) == 'PASS' for k in _jl('["actions","combat_qa","perf","face_discoloration_fix"]')))
        and st('extra_actions') in _QT1089 and (not res.get('save_check') or st('save_check') == 'PASS')
        and all((_sp(v or {}) or (_no_backend_verdict(v) and _shot_on_disk(v.get('screenshot')))
            for v in (res.get('main_menu_qa'), g2(res, 'camera_qa', uq.CAMERA_GATING_GROUP))))
        and _ui_no_backend_ok(res.get('ui_qa')) else None)

def native_world_sample(native):
    if is_text((reply := _try_or(lambda: native.request('state', timeout=1.0), None, _EX2, lambda exc: 'native ' + str(exc)[:80]))):
        return {'loaded': False, 'reason': reply}
    cell_id, world_id = gg(reply, 'cell_form_id worldspace_form_id')
    if not _all_is(reply, 'ready ?cell_exterior') or nint(cell_id) or not cell_id or nint(world_id):
        return {'loaded': False, 'reason': 'NATIVE_NOT_READY'}
    return {'loaded': True, 'cell': {'formId': f'{cell_id:08X}', 'name': None, 'isExterior': (ext := reply['cell_exterior']),
        **({'worldspaceFormId': f'{world_id:08X}'} if ext else {})}, 'position': {axis: reply.get('pos_' + axis) for axis in _QT48}}

def _console_visit_hop(spec, prefix, sender, capture, sample, tick, alive, crash_probe, clock, **kw):
    return _vis_run_visit(spec, send=lambda b: send_guarded_console_command(sender, spec['command'],
        capture=lambda lbl: capture('%s-%s-%s' % (prefix, spec['key'], lbl)), visit_world_closed={'verified': gis(b, 'loaded')}),
        sample=sample, tick=tick, alive=alive, crash_probe=crash_probe, clock=clock, **kw)

def run_visits_stage(res, evidence, *, sender, capture, wait, sample, alive, crash_probe, finish, mark, since_launch, latest_crash, recover_focus=None,
    clock=time.monotonic, visit_fits=None, coc_retry_s=13.0):
    import modops_visits as vm
    mark('visits_start')

    def safe():
        return _te(sample, None, lambda exc: {'loaded': False, 'reason': 'sampler raised ' + ename(exc)})
    pending = {}
    retries = {}
    frames = {}

    def send_for(command, before):
        pending.clear()
        spec = next((s for s in vm.VISITS if veq(s, 'command', command)))
        world_closed = {'verified': is_dict(before) and gis(before, 'loaded')}

        def once(tag=''):
            return send_guarded_console_command(sender, command, capture=lambda lbl: (frames.setdefault(spec['key'],
                (s := capture(f'visit-{spec["key"]}{tag}-{lbl}'))), s)[1], visit_world_closed=world_closed)
        if is_dict((outcome := once())) and _sp(outcome, 'REFUSED_FOREGROUND') and geq(outcome, 'keys', 0) and recover_focus and recover_focus():
            if visit_fits and not visit_fits(spec):
                return mkd('status reason keys focus_retry', 'REFUSED', vm.BUDGET_REASON, 0, False)
            world_closed['verified'] = is_dict((fresh := safe())) and gis(fresh, 'loaded')
            before = vm.observe(fresh)
            outcome = {**once(), 'focus_retry': True} if world_closed['verified'] else {**outcome, 'focus_retry': True, 'world_after_focus': fresh}
        if is_dict(outcome) and _sp(outcome, 'SENT') and world_closed['verified']:
            upd_k(pending, 'spec at cell once ref', spec, clock(), before.get('cell_form_id'), once, outcome.get('console_reference'))
        return outcome

    def tick(seconds):
        if pending and clock() - pending['at'] >= coc_retry_s:
            row = dict(pending)
            now = vm.observe(safe())
            pending.clear()
            if gis(now, 'loaded') and vok(row, 'cell') and geq(now, 'cell_form_id', row['cell']) and not vm.cell_matches(row['spec'], now):
                ref = row['ref']
                key = sub2(row, 'spec', 'key')
                probe = (_console_panel_state(ref.get('before'), ref.get('open'), capture(f'visit-{key}-retry-probe'), False)
                    if is_dict(ref) else _jl('{"closed":false,"reason":"CONSOLE_STATE_UNCERTAIN"}'))
                retries[key] = {**(pick_in(retry, _QT125) if is_dict((retry := row['once']('-retry')
                    if probe['closed'] else st_r('REFUSED', probe['reason'], keys=0))) else {'status': 'SEND_ERROR'}), 'console_probe': probe}
        return wait(seconds)
    visits, failure, aborted = vm.run_visits(send_for=send_for, sample=safe, tick=tick, alive=alive, crash_probe=crash_probe, clock=clock, fits=visit_fits)
    res['visits'] = {k: {**v, 'coc_retry': retries[k]} if k in retries else v for k, v in visits.items()}
    evidence['visits_stage'] = {'stage_s': r1(since_launch())}
    if not failure and not aborted:
        sub2(res, 'visits', 'whiterun')['lighting'] = vm.lighting_report([frames.get('dungeon')])
        pair = [capture('visit-dungeon-arrival')]
        if wait(SAME_SCENE_GAP_S):
            return True
        dg = sub2(res, 'visits', 'dungeon')
        if _sp((light := _w(dg)('lighting', vm.lighting_report([*pair, capture('visit-dungeon-arrival-2')]))), 'FAIL'):
            upd_k(dg, 'status reason', 'FAIL', light['reason'])
            failure = ('dungeon', light['reason'])
    mark('visits_end')
    if aborted:
        return True
    if failure:
        if (c0 := failure[1]) in _QT47:
            finish(c0, crash=latest_crash())
        else:
            finish(NATIVE_SESSION_BUDGET if c0 == vm.BUDGET_REASON else vm.failure_reason(failure), status='UNVERIFIED')
        return True
    return False

def run_c1_stage(res, evidence, *, cfg, fg, sender, perf_request, capture, wait, sample, alive, crash_probe, budget, finish, mark, latest_crash,
    clock=time.monotonic, native=None):
    import modops_c1
    mark('c1_start')

    def hop(spec):
        return _vis_run_visit(spec, send=lambda _b: {'status': 'SENT'} if gis(native.request('tour ' + spec['command']), 'ok')
            else st_r('REFUSED', 'NATIVE_TOUR_REFUSED'), sample=sample, tick=wait, alive=alive, crash_probe=crash_probe, clock=clock,
            stable_s=2.0) if native and ga(native, 'TOUR') and native.TOUR.fullmatch('tour ' + spec['command']) else _console_visit_hop(
            spec, 'c1', sender, capture, sample, wait, alive, crash_probe, clock)
    res['c1'] = {'fg': fg, 'vistas': (rows := modops_c1.run_stage(cfg['specs'], hop=hop, warmup_s=cfg['warmup_s'], wait=wait, fg=fg,
        vista=lambda: run_vista_perf(perf_request, wait, budget, True))) or []}
    mark('c1_end')
    return True if rows is None else finish('NEW_CRASH_LOG' if crash_probe() else 'PROCESS_EXIT',
        crash=latest_crash()) if crash_probe() or not alive() else False

def _visit_commands():
    return _vis_VISIT_COMMANDS + __import__('modops_c1').COMMANDS

def send_guarded_console_command(sender, command, capture=None, epoch=None, clock=None, sleep=None, closed_world_reference=None,
    visit_world_closed=None):
    visit = visit_world_closed is not None and command in _visit_commands()
    chk(is_text(command) and command and nany((c != ' ' and not ('a' <= c <= 'z' or (visit and '0' <= c <= '9')) for c in command)),
        'QA console command has modifier-required or unsupported characters')
    chk(visit or command in ('save ' + QA_SAVE_NAME, 'load ' + QA_SAVE_NAME), 'only the fixed QA save/load commands are allowed')
    epoch = epoch or time.time
    clock = _ck(clock)
    sleep = _sl(sleep)
    kind = command.split(' ', 1)[0]
    pre_sent = sender.sent
    start = clock()
    phase = 'pre_open'
    outcome = {**_jl('{"status":"REFUSED","reason":"NOT_STARTED","command_at":null,"keys":0,"partial":false,"screenshots":{},"timings":{},'
        '"open_grid_delta":null,"open_signed_grid_delta":null,"console_open_proof":null,"console_close_proof":null,"close_strategy":null,'
        '"enter_attempted":false,"enter_sent":false,"enter_clock":null}'), 'command': command}
    ou = _w(outcome)
    tm = outcome['timings']
    gd = sender.guard

    def snapshot(step):
        began = clock()
        frame = _record_shot(outcome, step, capture('save-check-%s-console-%s' % (kind, step.replace('_', '-'))) if capture else None)
        tm[step + '_capture_s'] = g_sec(clock, began)
        return frame

    def timed_do(tkey, fn, *a):
        t0 = clock()
        fn(*a)
        tm[tkey] = g_sec(clock, t0)

    def settle(tkey, sec):
        timed_do(tkey, lambda: (sleep(sec), gd()))

    def result(status, reason, error=None):
        if error is not None:
            ou('error', error)
        ou('status reason keys partial phase', status, reason, sender.sent - pre_sent, sender.sent > pre_sent, phase)
        tm['total_s'] = g_sec(clock, start)
        return outcome

    def body():
        nonlocal phase
        gd()
        phase = 'proving_closed_world'
        if (menu := save_refusal_proof((orig := snapshot('before'))))['blocked']:
            ou('save_refusal refusal_frame', menu, orig)
            raise ActionQAError('SAVE_REFUSED_BY_GAME' if kind == 'save' else 'QA_MENU_BLOCKING')
        closed = ({'verified': gis(visit_world_closed, 'verified') and _save_check_world_frame(orig),
            'source': 'native_loaded_world', 'reason': 'NATIVE_LOADED_WORLD'} if visit
            else _console_closed_reference_proof(closed_world_reference, orig, sender))
        ou('before_world_proof before_closed_world_proof', closed, closed)
        _must(closed['verified'], 'CONSOLE_STATE_UNCERTAIN')
        phase = 'opening'
        gd()
        timed_do('open_key_s', sender.key, 'Grave')
        settle('open_settle_s', 0.6)
        opened = snapshot('open')
        settle('console_pause_sample_s', 0.8)
        proof = _console_open_proof(orig, opened, (paused := snapshot('open_paused')), closed)
        ou('console_open_proof open_grid_delta open_signed_grid_delta', proof, proof['grid_delta'], proof['signed_grid_delta'])
        _must(veq(proof, 'reason', 'OPEN_PROOF'), proof['reason'])
        ou('console_reference', {'before': (c0 := orig['image']), 'open': (c1 := opened['image'])})
        phase = 'typing'
        timed_do('typing_s', _type_console_chars, sender, command, sleep)
        phase = 'typed_frame'
        gd()
        _must(_save_check_world_frame(snapshot('typed')), 'CONSOLE_TYPED_EVIDENCE_MISSING')
        phase = 'submitting'
        gd()
        ou('command_at enter_clock enter_attempted', epoch(), (sent_at := clock()), True)
        sender.key('Enter')
        ou('enter_sent', True)
        tm['enter_key_s'] = g_sec(clock, sent_at)
        phase = 'after_enter'
        settle('after_enter_settle_s', 1.0)
        entered = snapshot('after_enter')
        if kind == 'save':
            after_proof = ou('after_enter_console_proof', _console_panel_state(c0, c1, entered, True))
            if (refusal := save_refusal_proof(entered))['blocked']:
                ou('save_refusal refusal_frame', refusal, entered)
                raise ActionQAError('SAVE_REFUSED_BY_GAME')
            _must(after_proof['open'], 'CONSOLE_LEFT_OPEN')
            phase = 'closing'
            gd()
            timed_do('close_key_s', sender.key, 'Grave')
            settle('close_settle_s', 0.6)
            v = _console_panel_state(c0, c1, (shut := snapshot('closed')), False)
            if nv(v, 'closed') and 'rebound' in v and vge(v, 'rebound', v['required_rebound']) and vlt(v, 'baseline_error', v['open_error']):
                ou('console_close_first_proof', v)
                settle('close_recheck_settle_s', 1.0)
                v = _console_panel_state(c0, c1, (shut := snapshot('closed_recheck')), False)
            if _save_check_world_frame(shut):
                outcome['console_reference']['closed'] = shut
            ou('console_close_proof close_strategy', v, 'guarded_grave_verified')
            _must(v['closed'], 'CONSOLE_LEFT_OPEN')
            ou('sent_at_verified_close', sender.sent)
        else:
            for n in range(1, 3 if kind == 'load' else 1):
                if nv(_console_panel_state(c0, c1, entered, True), 'open') or _mad(sub2(paused, 'image', 'grid')[:64],
                    sub2(entered, 'image', 'grid')[:64]) > 3 * CONSOLE_STILL_GRID_NOISE:
                    break
                inc(outcome, 'enter_retries')
                gd()
                sender.key('Enter')
                sleep(1.0)
                gd()
                entered = snapshot(ou('final_enter_step', f'after_enter_retry_{n}'))
            ou('close_strategy console_close_proof', 'load_auto_close_verify_after_world', _jl('{"closed":null,"reason":"AWAIT_POSTLOAD"}'))
            if _is_black_frame(entered):
                ou('after_enter_loading_frame', entered)
        return result('SENT', 'COMMAND_SUBMITTED')
    return _console_run(body, result, (OSError, ValueError, KeyError))

def _frame_luma_check(frame, reject_err=False):
    if ndict(frame) or (reject_err and frame.get('error')) or ntext(frame.get('path')) or nv(frame, 'path'):
        return
    image = gmap(frame, 'image')
    try:
        _paired_grids(image, image)
        mean, spread = gv(image, 'mean_luma spread_luma')
        return (mean, spread) if _fnum(mean) and _fnum(spread) else None
    except _E_VKTA:
        return

def _save_check_world_frame(frame):
    return (ms := _frame_luma_check(frame)) is not None and WORLD_BLACK_FLOOR_LUMA <= ms[0] <= 255 and WORLD_BLACK_FLOOR_SPREAD <= ms[1] <= 128

def _await_arrival_world_frame(arrival, capture, wait_fn, *, polls=60, interval=2.0):
    for _ in range(0 if _save_check_world_frame(arrival) else polls):
        if wait_fn(interval):
            return (arrival, True)
        if _save_check_world_frame((arrival := capture('arrival-settle') or arrival)):
            return (arrival, False)
    return (arrival, False)

def _is_black_frame(frame):
    return (ms := _frame_luma_check(frame, True)) is not None and 0 <= ms[0] < WORLD_BLACK_FLOOR_LUMA and 0 <= ms[1] < WORLD_BLACK_FLOOR_SPREAD

def _no_symlinks(path):
    for part in (path, *path.parents):
        _os(nsym(part), 'symlink preserved: %s' % part)

def _reg_file_stat(path):
    _no_symlinks(path)
    _os(S_ISREG((info := path.lstat()).st_mode), f'not a regular file: {path}')
    return info

def _fstamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)

def _copy_evidence(source, directory, expected=None, newer_than=None, settle=None):
    record = {**_jl('{"size":null,"mtime":null,"mtime_ns":null,"source_sha256":null,"copy_sha256":null,"verified":false}'),
        'source': str(source), 'copy': str((target := directory / source.name))}
    ru = _w(record)
    try:
        ru('size mtime mtime_ns', (before := _reg_file_stat(source)).st_size, before.st_mtime, before.st_mtime_ns)
        _os(newer_than is None or before.st_mtime > newer_than, 'source is not newly owned by this save check')
        _os(expected is None or (before.st_size, before.st_mtime_ns) == expected, 'source changed since its stable observation')
        if settle is not None:
            settle(SAVE_CHECK_STABLE_SECONDS)
            _os(_fstamp(before) == _fstamp(_reg_file_stat(source)), 'source changed since its stable observation')
        _no_symlinks(target)
        mkdirs(directory)
        ru('source_sha256', hash_file(source))
        with source.open('rb') as src, target.open('xb') as dst:
            shutil.copyfileobj(src, dst, 1 << 20)
        ru('copy_sha256', hash_file(target))
        _os(_fstamp(before) == _fstamp(_reg_file_stat(source)) and hash_file(source) == record['source_sha256'], 'source changed while copying evidence')
        _os(veq(record, 'source_sha256', record['copy_sha256']), 'evidence SHA-256 mismatch')
        ru('verified', True)
    except _E_OV as exc:
        ru('error', _err(exc))
    return record

def _qa_history_file(path):
    for part in (path, *path.parents):
        if (info := _t1(FileNotFoundError, part.lstat)) is not None and (S_ISLNK(info.st_mode) or gaf(info, 'st_file_attributes') & 1024):
            raise OSError(f'reparse path preserved: {part}')
    if (before := _t1(FileNotFoundError, _reg_file_stat, path)) is None:
        return
    with path.open('rb') as stream:
        data = stream.read()
        after = os.fstat(stream.fileno())
    _os(_fstamp(before) == _fstamp(after), f'QA history changed during observation: {path}')
    return (data, _fstamp(before))

def _qa_history_snapshot(ctx):
    return {path: _qa_history_file(path) for path in dict.fromkeys((ess.parent / kind / (QA_SAVE_NAME + '.json') for ess,
        _ in _qa_save_paths(ctx) for kind in _QT46))}

@_ctxmgr
def _locked_qa_history(path, delete):
    _os(os.name == 'nt', 'Exclusive QA history restoration is Windows-only')
    create, close, info, set_info = _apis(wdll('kernel32'),
        'CreateFileW:H S D D V D D H,CloseHandle:B H,GetFileInformationByHandleEx:B H I V D,SetFileInformationByHandle:B H I V D')

    def open_verified(target, access, share, flags, directory):
        if (h := create(str(target), access, share, None, 3, flags | 2097152, None)) in (None, _cvp(-1).value):
            raise win_err()
        attrs = (DWORD * 2)()
        try:
            checked_win32(info(h, 9, attrs, _csz(attrs)))
            if attrs[0] & 1024 or bool(attrs[0] & 16) != directory:
                raise OSError('Reparse point or unexpected type in QA history path')
        except BaseException:
            close(h)
            raise
        return h
    with ExitStack() as stack:
        for folder in reversed(path.absolute().parents):
            stack.callback(close, open_verified(folder, 129, 3, 33554432, True))
        handle = open_verified(path, 2147483648 | (65536 if delete else 1073741824), 0, 0, False)
        with _win_fdopen(handle, os.O_BINARY | (os.O_RDONLY if delete else os.O_RDWR), 'rb' if delete else 'r+b', close) as stream:
            yield (stream, lambda: checked_win32(set_info(handle, 4, _byr(c_ubyte(1)), 1)))

def _rewrite_qa_history(stream, data):
    stream.seek(0)
    stream.write(data)
    stream.truncate()
    stream.flush()
    os.fsync(stream.fileno())
    stream.seek(0)
    _os(stream.read() == data, 'Could not verify the QA history bytes after writing')

def _restore_qa_history(before, checkpoint, *, game_closed, save_command, run_dir):
    def contents(snap):
        return snap[0] if snap is not None else None
    current = {path: _qa_history_file(path) for path in before}
    if not (changed := [path for path in before if contents(before[path]) != contents(current[path])]):
        return _jl('{"status":"UNCHANGED","paths":[],"preserved":[]}')
    submitted = save_command.get('command_at')
    _os(game_closed is True and gis(save_command, 'enter_sent') and geq(save_command, 'command', 'save ' + QA_SAVE_NAME)
        and _fnum(submitted) and submitted > 0, 'QA history differs without a proven save and game exit')
    _os(all((path in checkpoint and veq(checkpoint, path, current[path]) for path in changed)), 'QA history differs from the owned save checkpoint')
    submitted_ns = round(submitted * 1000000000)
    preserved = []
    for index, path in enumerate(changed, 1):
        _os((seen := current[path]) is not None and seen[1][3] >= submitted_ns,
            '%s: %s' % ('Missing QA history has no observed mutation time' if seen is None else 'Changed QA history predates submission', path))
        _os((copied := _copy_evidence(path, Path(run_dir, 'save-check-history', '%s-%s' % (index, path.parent.name)),
            seen[1][2:]))['verified'] and _qa_history_file(path) == seen, 'Cannot verify preserved QA history: %s' % path)
        preserved.append(copied)
    for path in changed:
        with _locked_qa_history(path, (orig := contents(before[path])) is None) as (stream, delete_exact_file):
            require_desktop_lease('save_check_history_restore')
            _os((info := os.fstat(stream.fileno())).st_nlink == 1 and (stream.read(), _fstamp(info)) == current[path],
                'QA history changed before exclusive restoration: %s' % path)
            if orig is None:
                delete_exact_file()
            else:
                try:
                    _rewrite_qa_history(stream, orig)
                except OSError:
                    _rewrite_qa_history(stream, sub2(current, path, 0))
                    raise
        _os(contents(_qa_history_file(path)) == orig, 'QA history restoration differs: %s' % path)
    return {'status': 'RESTORED', 'paths': lmap(str, changed), 'preserved': preserved}

def dismiss_save_refusal(sender, command, capture, sleep, reference=None):
    ev = _jl('{"closed":false,"screenshots":[],"keys":[],"reason":"DISMISSAL_UNVERIFIED"}')
    if not g2(command, 'save_refusal', 'known_modal'):
        return ev

    def clear_world(frame):
        if nv((menu := save_refusal_proof(frame)), 'regions_available') or menu['blocked'] or not _save_check_world_frame(frame):
            return False
        a, b = _paired_grids(g2(command, 'console_reference', 'before') or g2(command, 'refusal_frame', 'image'), frame['image'])
        idxs = [i for i in range(144) if not (3 <= i // 16 <= 5 and 5 <= i % 16 <= 10) and not (i // 16 == 0 and i % 16 <= 4)]
        return (r := _pearson([a[i] for i in idxs], [b[i] for i in idxs])) is not None and r >= CONSOLE_CLOSED_MATCH_MIN_CORR
    try:

        def shot(label):
            sender.guard()
            vapp(ev, 'screenshots', (frame := capture('save-refusal-' + label)))
            return frame

        def tap_key(k, wait_s):
            sender.guard()
            sender.key(k)
            vapp(ev, 'keys', k)
            sleep(wait_s)
        pair = gmap(command, 'console_reference')
        if command.get('enter_sent'):
            if not g2(command, 'after_enter_console_proof', 'open'):
                return ev
            fresh = ev['console_open_before_escape'] = _console_panel_state(pair['before'], pair['open'], (cur := shot('before-console-close')), True)
            if nv(fresh, 'open') or nv(save_refusal_proof(cur), 'known_modal'):
                return ev
            tap_key('Escape', 0.6)
        frame = shot('before-dismiss')
        closed = ev['console_closed_before_dismissal'] = (_console_panel_state(pair['before'], pair['open'], frame, False)
            if command.get('enter_sent') else {**(c := _console_closed_reference_proof(reference, frame, sender)), 'closed': c['verified']})
        if nv(closed, 'closed'):
            return ev
        if (menu := save_refusal_proof(frame))['known_modal']:
            tap_key('Enter', 1)
        elif menu['blocked']:
            return ev
        for index in range(4):
            if clear_world(shot('closed-%s' % index)):
                sleep(0.5)
                if clear_world((second := shot('closed-confirmed'))):
                    upd_k(ev, 'closed frame reason console_strategy console_diagnostic', True, second, 'MODAL_CLOSED_VERIFIED',
                        'proven_closed_then_only_modal_enter', _postload_console_panel_proof(second))
                    return ev
            sleep(1)
    except (ForegroundLost, OSError, ValueError, KeyError) as exc:
        ev['error'] = _err(exc)
    return ev

def run_save_load_check(ctx, sender, pid, health_check, process_alive, window_state, capture, cpu_seconds, load_frame=None, load_signal=None,
    clock=None, sleep=None, epoch=None, save_timeout=SAVE_CHECK_SAVE_TIMEOUT, load_timeout=SAVE_CHECK_LOAD_TIMEOUT,
    post_seconds=SAVE_CHECK_POST_SECONDS, closed_world_reference=None, run_dir=None, launched_at=None, pre_save_state=None,
    pre_save_restored=False, post_load_state=None, history_checkpoint=None, second_attempt_fits=None):
    clock = _ck(clock)
    sleep = _sl(sleep)
    epoch = epoch or time.time
    load_signal = load_signal or (lambda at: papyrus_activity_signal(ctx, at, coc_at=at))
    if history_checkpoint is not None:
        history_checkpoint.clear()
    result = _jl('{"status":"UNVERIFIED","reason":"NOT_STARTED","save_path":null,"size":0,"timings":{},'
        '"screenshot_after_load":null,"commands":{},"load_signal":null,"cleanup":{"removed":[],"errors":[]}}')
    rs = _w(result)
    cmds = result['commands']
    tms = result['timings']
    cleanup = result['cleanup']
    cu = _w(cleanup)
    cands = _qa_save_paths(ctx)
    paths = [p for pair in cands for p in pair]
    started_at = epoch()

    def _exs(p):
        return exi(p) or p.is_symlink()

    def stop(r, s='FAIL', k=None, v=None):
        rs('status reason', s, r)
        if k:
            rs(k, v)
        return result

    def _dead():
        return health_check() or not process_alive()

    def _send(kind, cap, ref):
        return send_guarded_console_command(sender, kind + ' ' + QA_SAVE_NAME, capture=cap, epoch=epoch, clock=clock, sleep=sleep,
            closed_world_reference=ref)

    def _in_err(pfx, cmd):
        return stop(pfx + '_INPUT_' + (cmd.get('reason') if _sp(cmd, 'REFUSED') else cmd['status']), 'UNVERIFIED')

    def wait_save(deadline, submitted_at, check_health=False):
        fingerprint = candidate = unchanged_since = None
        while True:
            if check_health and _dead():
                return {'status': 'HEALTH_FAILED'}
            for ess, _ in cands:
                if ess.is_symlink():
                    return {'status': 'SYMLINK', 'path': str(ess)}
                if not (info := _t1(FileNotFoundError, ess.stat)) or info.st_size <= 0 or info.st_mtime <= submitted_at:
                    continue
                if (cur := (str(ess), info.st_size, info.st_mtime_ns)) != fingerprint:
                    fingerprint = cur
                    candidate = ess
                    unchanged_since = clock()
                if clock() - unchanged_since >= SAVE_CHECK_STABLE_SECONDS:
                    return mkd('status path size mtime_ns', 'STABLE', str(ess), info.st_size, info.st_mtime_ns)
            if clock() >= deadline:
                return {'status': 'NOT_STABLE' if candidate else 'NOT_WRITTEN', 'path': str(candidate) if candidate else None}
            _nap(clock, sleep, deadline, 0.25)

    def _ws(cmd, ch=True):
        return wait_save(cmd['enter_clock'] + save_timeout, cmd['command_at'], ch)

    if (preexisting := [str(p) for p in paths if _exs(p)]):
        return stop('SAVE_NAME_ALREADY_EXISTS', 'UNVERIFIED', 'existing', preexisting)
    try:
        reference = closed_world_reference
        for attempt in range(2):
            if pre_save_state:
                push(result, 'pre_save_states', (st_pre := pre_save_state()))
                if not (qa_native_restored_ready(st_pre) if pre_save_restored else qa_native_ready(st_pre) and gis(st_pre, 'equipment_restored')):
                    return stop('PRE_SAVE_STATE_UNVERIFIED', 'UNVERIFIED')
            command = cmds['save'] = _send('save', capture if attempt == 0 else lambda lbl: capture('retry-' + lbl), reference)
            push(cmds, 'save_attempts', command)
            if geq(command, 'reason', 'SAVE_REFUSED_BY_GAME'):
                push(result, 'save_refusals', command['save_refusal'])
                if not (not attempt and (command.get('before_closed_world_proof') or _console_closed_reference_proof(reference, command['refusal_frame'],
                    sender)).get('verified')
                    and (not command.get('enter_attempted') or _sp(cu('save_observation', _ws(command)), 'NOT_WRITTEN'))
                    and nany((_exs(p) for p in paths)) and not _dead()
                    and (dismissal := rs('save_refusal_dismissal', dismiss_save_refusal(sender, command, capture, sleep, reference)))['closed']):
                    return stop('SAVE_REFUSED_BY_GAME', 'UNVERIFIED')
                if second_attempt_fits and not second_attempt_fits():
                    return stop(NATIVE_SESSION_BUDGET, 'UNVERIFIED')
                reference = {**(closed_world_reference or {}), 'frame': dismissal['frame'], 'sent_at_checkpoint': sender.sent}
                continue
            if _ns(command, 'SENT'):
                return stop('SAVE_REFUSED_BY_GAME', 'UNVERIFIED') if result.get('save_refusals') else _in_err('SAVE', command)
            break
        save_started = clock()
        if _dead():
            return stop('GAME_HEALTH_FAILED_DURING_SAVE')
        seen = cu('save_observation', _ws(command))
        if (c0 := seen['status']) in _QT45:
            return stop('GAME_HEALTH_FAILED_DURING_SAVE' if c0 == 'HEALTH_FAILED' else 'SAVE_FILE_IS_SYMLINK')
        if c0 != 'STABLE':
            return stop('SAVE_REFUSED_BY_GAME', 'UNVERIFIED') if result.get('save_refusals') else stop(
                'SAVE_NOT_WRITTEN_CONSOLE_TYPED_EVIDENCE_MISSING' if ng(screens, 'typed')
                else 'SAVE_NOT_WRITTEN_CONSOLE_AFTER_ENTER_EVIDENCE_MISSING') if ng((screens := gd(command, 'screenshots')), 'typed') or ng(screens,
                'after_enter') else stop('SAVE_FILE_NOT_STABLE_AFTER_CONSOLE_TYPED' if c0 == 'NOT_STABLE' else 'SAVE_NOT_WRITTEN_AFTER_CONSOLE_TYPED')
        rs('save_path size', seen['path'], seen['size'])
        if history_checkpoint is not None:
            for snap in _QT120:
                sender.guard()
                if not process_alive():
                    return stop('GAME_HEALTH_FAILED_AT_SAVE_CHECKPOINT')
                if not snap:
                    snapshot = _qa_history_snapshot(ctx)
            history_checkpoint.update(snapshot)
        tms['save_s'] = r2(clock() - save_started)
        from modops_newgame import cosave_status
        if 'cosave' not in result:
            rs('cosave', cosave_status(vp(seen, 'path').parent, QA_SAVE_NAME))
        if _ns(result['cosave']):
            return stop(sub2(result, 'cosave', 'reason'))
        if not _save_check_world_frame((before := capture('save-check-before-load'))):
            return stop('PRELOAD_WORLD_FRAME_UNVERIFIED')

        def preload_native_world():
            return _try_or(lambda: qa_native_world_observed(
                result['preload_native_state'] if 'preload_native_state' in result else rs('preload_native_state', post_load_state()), pid),
                False, _EX1, lambda exc: (rs('preload_native_state', {'error': str(exc)}), False)[1]) if post_load_state else False
        sc_ = cmds['save']
        load_reference = mkd('source frame pid sent_at_checkpoint world_qa_passed walk_checks save_close_verified native_world', 'pre_load_closed',
            g2(sc_, 'console_reference', 'closed'), pid, sender.sent, og(closed_world_reference, 'world_qa_passed'),
            og(closed_world_reference, 'walk_checks'), gis(gd(sc_, 'console_close_proof'), 'closed')
            and geq(sc_, 'sent_at_verified_close', sender.sent), preload_native_world)
        if nv(rs('preload_closed_world_proof', _console_closed_reference_proof(load_reference, before, sender)), 'verified'):
            return stop('LOAD_INPUT_CONSOLE_STATE_UNCERTAIN', 'UNVERIFIED')
        upd_k(load_reference, 'frame sent_at_checkpoint', before, sender.sent)
        command = cmds['load'] = _send('load', capture, load_reference)
        if _ns(command, 'SENT'):
            return _in_err('LOAD', command)
        started = clock()
        deadline = started + load_timeout
        samples = rs('loading_samples', [])
        ae_err = g2(command, 'screenshot_errors', (final := command.get('final_enter_step', 'after_enter')))
        ae_path = vget(command, 'screenshots', final)
        ae_frame = command.get('after_enter_loading_frame')
        if gis(command, 'enter_sent') and ((ae_err == 'SCREENSHOT_BLANK' and ae_path is None)
            or (not ae_err and _is_black_frame(ae_frame) and ae_path == ae_frame['path'])):
            ap_d(samples, 't source pid visible path error', 0.0,
                'commands.load.' + ('screenshot_errors.after_enter' if ae_err else 'after_enter_loading_frame'), pid, False,
                None if ae_err else ae_path, ae_err or None)
        loading_seen = bool(samples)
        last_frame_at = float('-inf')
        while clock() < deadline:
            if _dead():
                return stop('GAME_HEALTH_FAILED_DURING_LOAD')
            if (signal := load_signal(command['command_at'])):
                rs('load_signal', {'source': 'papyrus_activity', 'evidence': signal})
                break
            if load_frame and clock() - last_frame_at >= 1.5:
                last_frame_at = clock()
                if not (visible := _save_check_world_frame((frame := load_frame()))) and (geq(frame, 'error', 'SCREENSHOT_BLANK')
                    or ('path' in frame and 'image' in frame)):
                    loading_seen = True
                ap_d(samples, 't visible path error', r2(clock() - started), visible, frame.get('path'), frame.get('error'))
                if loading_seen and visible:
                    rs('load_signal', {'source': 'loading_then_world_frames'})
                    break
            _nap(clock, sleep, deadline, 0.8)
        if vno(result, 'load_signal'):
            return stop('LOAD_WORLD_TIMEOUT')
        tms['reload_s'] = r2(clock() - started)

        def verify_postload(cap_name, res_key, scr_key, proof_key):
            shot = rs(res_key, capture(cap_name))
            if not _save_check_world_frame(shot):
                return _QT126
            proof = _postload_console_proof(shot, pid, post_load_state, sender.guard, sleep)
            command['screenshots'][scr_key] = shot.get('path')
            command['console_close_proof'][proof_key] = proof
            return (shot, None) if proof['closed'] else (None, proof['reason'])
        command['console_close_proof'] = {}
        first, err_reason = verify_postload('save-check-after-load', 'screenshot_after_load', 'post_load_closed', 'after_load')
        if err_reason:
            return stop(err_reason)
        if (first_cpu := cpu_seconds()) is None:
            return stop('POSTLOAD_CPU_UNVERIFIED')

        def post_win():
            if _dead():
                stop('GAME_HEALTH_FAILED_AFTER_LOAD')
            elif _win_ok((w := window_state())):
                return w
            else:
                stop('POSTLOAD_WINDOW_UNRESPONSIVE', 'FAIL', 'window', w)
        post_started = clock()
        while clock() - post_started < post_seconds:
            if not post_win():
                return result
            _nap(clock, sleep, post_started + post_seconds, 2.0)
        if not (window := post_win()):
            return result
        last, err_reason = verify_postload('save-check-post-20s', 'post_load_screenshot', 'post_20s_closed', 'post_20s')
        if err_reason:
            return stop(err_reason)
        last_cpu = cpu_seconds()
        wall = clock() - post_started
        delta = last_cpu - first_cpu if last_cpu is not None else None
        frame_change = _t1(_E_KTV, grid_luminance_difference, first['image'], last['image'])
        tms['post_load_s'] = r2(wall)
        rs('post_load_checks', mkd('frame_grid_delta cpu_delta_s window process_alive', frame_change, delta, window, True))
        return stop('POSTLOAD_WORLD_NOT_STABLE') if (delta is None or wall < post_seconds or delta / wall < WORLD_MIN_IDLE_CPU_PER_WALL
            or frame_change is None or frame_change <= WORLD_MIN_IDLE_FRAME_CHANGE) else stop('SAVE_RELOAD_VERIFIED', 'PASS')
    except (NativeQAError, ForegroundLost) as exc:
        return stop('PRE_SAVE_STATE_UNVERIFIED', 'UNVERIFIED', 'error', str(exc))
    except _E_OVTA as exc:
        return stop('SAVE_CHECK_DRIVER_ERROR', 'FAIL', 'error', _err(exc))
    finally:
        entered = gf((saved := gmap(cmds, 'save')), 'enter_attempted')
        seen = gmap(cleanup, 'save_observation')
        unsettled = missing = False

        def _cerr(m):
            vapp(cleanup, 'errors', m)

        def _szm(i):
            return (i.st_size, i.st_mtime_ns)
        if entered and _ns(seen, 'STABLE'):
            waited_at = clock()
            seen = _try_or(lambda: _ws(saved, False), None, (OSError, ValueError, TypeError), lambda exc: {'status': 'CHECK_ERROR', 'error': _err(exc)})
            cu('settle_wait_s save_observation', r2(clock() - waited_at), seen)
            if _sp(seen, 'STABLE'):
                cleanup['late_save_stable'], result['save_path'], result['size'] = gv(seen, 'path path size')
            else:
                missing = _try_or(lambda: _sp(seen, 'NOT_WRITTEN') and nany((_exs(p) for p in paths)), False)
                unsettled = not missing
                cu('absence_verified', missing)
        failed_load = g2(cmds, 'load', 'enter_attempted') and _ns(result) and _sp(seen, 'STABLE')
        crash_ev = None
        if failed_load:
            run_dir = run_dir or pf(ctx, 'modops-worldqa', _dt_cls.fromtimestamp(started_at).strftime('%Y%m%d-%H%M%S'))
            try:
                chk((run_dir := Path(run_dir)).parent == pf(ctx, 'modops-worldqa'), "crash evidence must stay in this profile's world QA run")
                crash_ev = {**_jl('{"files":[],"errors":[],"crash_log":null}'), 'directory': str((ev_dir := run_dir / 'save-check-crash'))}
                for p_ev in ((ess := vp(seen, 'path')), ess.with_suffix('.skse')):
                    if (is_sk := p_ev.suffix == '.skse') and nexi(p_ev) and nsym(p_ev):
                        crash_ev['missing_cosave'] = str(p_ev)
                        continue
                    vapp(crash_ev, 'files', _copy_evidence(p_ev, ev_dir, None if is_sk else gv(seen, 'size mtime_ns'), started_at, sleep if is_sk else None))
                c_logs = []
                la = nn(launched_at, started_at)
                for c_r in (*([vp(_env, 'MODOPS_CRASH_DIR')] if env('MODOPS_CRASH_DIR') else ()), ini_p(ctx, 'SKSE'), m2(ctx, 'overwrite/SKSE')):
                    try:
                        _no_symlinks(c_r)
                        for p_l in c_r.glob('crash-*.log'):
                            if nsym(p_l) and (inf := _reg_file_stat(p_l)).st_mtime >= la:
                                ap(c_logs, inf.st_mtime_ns, p_l, inf.st_size)
                    except OSError as exc:
                        vapp(crash_ev, 'errors', f'{c_r}: {_err(exc)}')
                if c_logs:
                    mns, p_l, sz_l = max(c_logs, key=ig(0))
                    vapp(crash_ev, 'files', (cp_l := _copy_evidence(p_l, ev_dir, (sz_l, mns))))
                    crash_ev['crash_log'] = cp_l['copy']
                crash_ev['status'] = 'VERIFIED' if nv(crash_ev, 'errors') and all(plki(crash_ev['files'], 'verified')) else 'UNCERTAIN'
            except _E_OVTA as exc:
                crash_ev = {'status': 'UNCERTAIN', 'files': [], 'errors': [_err(exc)]}
            rs('crash_evidence', crash_ev)
            unsettled = unsettled or _ns(crash_ev, 'VERIFIED')
        for path in paths:
            sp = str(path)
            try:
                if failed_load and _exs(path):
                    copied = nx((item for item in crash_ev['files'] if veq(item, 'source', sp)))
                    if _sp(crash_ev, 'VERIFIED') and copied:
                        try:
                            _os(_szm(_reg_file_stat(path)) == gv(copied, 'size mtime_ns') and hash_file(path) == copied['source_sha256'],
                                'source changed before cleanup')
                        except OSError as exc:
                            upd_k(copied, 'verified error', False, _err(exc))
                            crash_ev['status'] = 'UNCERTAIN'
                    if _ns(crash_ev, 'VERIFIED') or not copied:
                        unsettled = True
                        push(cleanup, 'preserved_evidence', sp)
                        continue
                if path.is_symlink():
                    _cerr('symlink preserved: ' + sp)
                elif isf(path):
                    info = path.stat()
                    if unsettled or missing or (entered and cfeq(path.suffix, '.ess') and _sp(seen, 'STABLE') and sp == seen['path']
                        and _szm(info) != gv(seen, 'size mtime_ns')):
                        unsettled, missing = _QT127
                        push(cleanup, 'preserved_unstable', sp)
                    elif info.st_mtime <= started_at:
                        _cerr('older file preserved: ' + sp)
                    else:
                        path.unlink()
                        vapp(cleanup, 'removed', sp)
            except OSError as exc:
                _cerr(f'{sp}: {_err(exc)}')
        if cleanup['errors']:
            cleanup['status'], result['status'], result['reason'] = _QT128
        elif unsettled or missing:
            cu('status prior_status prior_reason', 'UNCERTAIN' if unsettled else 'NOT_CREATED', result['status'], result['reason'])
            rs('status reason', 'UNVERIFIED', 'QA_SAVE_CLEANUP_UNCERTAIN' if unsettled else 'SAVE_REFUSED_BY_GAME' if result.get('save_refusals')
                else 'SAVE_FILE_NOT_CREATED')
        else:
            cu('status', 'VERIFIED' if entered else 'NOT_REQUIRED')
    return result

def parse_crash_log(text):
    sections = []
    for line in text.splitlines():
        if _HEADING.match(line):
            ap(sections, line.strip().rstrip(':').strip(), [])
        elif sections:
            vapp(sections[-1], 1, line)
    sources = {}
    full = {}
    light = {}
    plugins = []
    formids = []
    for name, rows in sections:
        if 'CALL STACK' in (up := name.upper()):
            default = 'S' if 'RECONSTRUCTED' in up else 'P'
            for row in rows:
                if (fr := _FRAME.match(row)) and (mod := _STACK_MODULE.search(fr[2])):
                    if gne(sources, (key := next((k for k in sources if cfeq(k, cf(mod[1]))), mod[1])), 'P'):
                        sources[key] = 'P' if (fr[1] or default) == 'P' else 'S'
        elif up == 'PLUGINS':
            for row in rows:
                if (m := _PLUGIN_LIGHT.match(row)):
                    light[i16(m[1])] = vstrip(m, 2)
                elif (m := _PLUGIN_FULL.match(row)):
                    full[i16(m[1])] = vstrip(m, 2)
    def add_p(name):
        if cfnin(name, cfs(plugins)):
            plugins.append(name)

    def add_f(val, plug):
        if (entry := {'formid': f'{val:08X}', 'plugin': plug}) not in formids:
            formids.append(entry)
        if plug:
            add_p(plug)
    for name, rows in sections:
        if (up := name.upper()) not in _TABLES and 'CALL STACK' not in up:
            for row in rows:
                for raw, plug in _OBJECT_HEADER.findall(row):
                    add_f(i16(raw), plug.strip())
                for plug in _FILE_FIELD.findall(row):
                    add_p(plug.strip())
                for raw in _FORMID.findall(row):
                    add_f((val := i16(raw)), light.get(val >> 12 & 4095) if val >> 24 == 254 else full.get(val >> 24))
    return mkd('stack_modules stack_sources plugins formids', [n for p in ('P', 'S') for n, v in sources.items() if v == p], sources, plugins, formids)

class ModIndex:

    def __init__(self, ctx):
        upd_k(self.__dict__, 'ctx _files order', ctx, {}, ['overwrite', *(n for n, on in profile_mods(ctx.profile_dir) if on)])

    def _listing(self, folder, suffixes):
        return _try_or(lambda: {ncf(p) for p in Path(folder).iterdir() if isf(p) and ncf(p).endswith(suffixes)}, set())

    def winner(self, filename, *, base=False):
        key = cf(filename)
        hits = []
        for mod in self.order:
            if mod not in self._files:
                f = m2(self.ctx, 'overwrite' if mod == 'overwrite' else Path('mods', mod))
                self._files[mod] = (self._listing(f / 'SKSE/Plugins', ('.dll',)), self._listing(f, _QT44))
            dlls, root = self._files[mod]
            if key in (dlls if key.endswith('.dll') else root):
                if not base:
                    return mod
                hits.append(mod)
        ok = [m for m in hits if nrm(_SKIP_CRASH_OWNERS, m)]
        return nx((m for m in ok if not _rsearch('(?<![a-z0-9])(?:cht|traditional chinese)(?![a-z0-9])|繁體|繁中|漢化|中文|^zz\\s*[-_]', m, re.I)),
            ok[0] if ok else None)

    def asset_winner(self, rel):
        norm = (_QR129.sub('', n) if _QR129.match((n := sl(rel))) else _QR131.sub('', n) if _QR130.match(n) else n).lstrip('/')
        if (low := norm.lower()).endswith(_QT43) and nsw(low, 'meshes/'):
            norm = 'meshes/' + norm
        elif low.endswith('.dds') and nsw(low, 'textures/'):
            norm = 'textures/' + norm
        return None if ':' in norm or '..' in sp_s(norm) or cfin(norm, _CORE_CRASH_ASSETS) else nx((mod for mod in self.order
            if nrm(_SKIP_CRASH_OWNERS, mod) and (cand := ((folder := mp(self.ctx, mod).resolve()) / norm).resolve()).is_relative_to(folder)
            and isf(cand)))

def map_crash_to_mods(ctx, text):
    import modops_loggates as lg
    parsed = parse_crash_log(text)
    index = ModIndex(ctx)
    modules = {d: index.winner(d) for d in parsed['stack_modules']}
    plugins = {p: index.winner(p, base=True) for p in parsed['plugins']}
    if (fault := _QR9056.search(text)) and not cfin((fd := vstrip(fault, 1)), _CORE_HOOK_DLLS) and (mod := index.winner(fd)):
        probable = mod
        via = 'fault:' + fd
        source = 'P'
    else:
        probable, via, source = next(((m, 'dll:' + d, sub2(parsed, 'stack_sources', d)) for d, m in modules.items()
            if m and not cfin(d, _CORE_HOOK_DLLS)), _QT42)
        if probable is None:
            probable, via = next(((plugins[e['plugin']], 'formid:%s:%s' % (e['formid'], e['plugin']))
                for e in parsed['formids'] if plugins.get(e['plugin'])),
                next(((m, 'plugin:' + p) for p, m in plugins.items() if m),
                next(((m, 'asset:' + a) for _, a in dict.fromkeys(_CRASH_ASSET_RE.findall(lg._crash_focus(text))) if (m := index.asset_winner(a))), _QT133)))
    return mkd('probable_mod via stack_source modules plugins formids', probable, via, source, modules, plugins, parsed['formids'])

def crash_mod_report(ctx, crash):
    return crash if not crash or 'mapping' in crash else _try_or(lambda: {**crash, 'mapping': map_crash_to_mods(ctx, rtext(vp(crash, 'log')))}, None,
        _E_OV, lambda exc: {**crash, 'mapping': {'error': str(exc), 'probable_mod': None}})

def _line_epoch(raw):
    return _try_or(lambda: _dt_cls.strptime(dec_a(m[1]), '%m/%d/%Y - %I:%M:%S%p').timestamp()) if (m := _PAPYRUS_STAMP.match(raw.lstrip())) else None

class SignalWatch:
    EVENT_CAP = 40

    def __init__(self, ctx, since):
        _init(self, '{"offset":0,"frozen":false,"done":false,"mtime":null,"events":[]}',
            'log since pending', ini_p(ctx, 'Logs/Script/Papyrus.0.log'), since, b'')

    def poll(self):
        try:
            if (st := self.log.stat()).st_mtime < self.since:
                return False
            self.mtime = st.st_mtime
            if st.st_size < self.offset:
                upd_k(self.__dict__, 'offset pending frozen', 0, b'', False)
            with self.log.open('rb') as f:
                f.seek(self.offset)
                data = f.read()
        except OSError:
            return self.done
        self.offset += len(data)
        *lines, self.pending = (self.pending + data).split(b'\n')
        for raw in lines:
            if FREEZING in raw:
                kind = 'freezing'
                self.frozen = True
            elif THAWING in raw:
                kind = 'thawing'
                self.done |= self.frozen
            else:
                continue
            if llt(self.events, self.EVENT_CAP):
                stamp = _line_epoch(raw)
                ap_d(self.events, 't marker line_t line', r1(time.time() - self.since), kind,
                    None if stamp is None else r1(stamp - self.since), dec_r(raw).strip())
        return self.done

    def evidence(self):
        return mkd('log done bytes_read events log_mtime_t', str(self.log), self.done, self.offset, self.events,
            None if self.mtime is None else r1(self.mtime - self.since))

def _coc_datetime(line, ms=False):
    return _t1((ValueError, OverflowError, OSError), _dt_cls.strptime, m.group(1),
        '%Y-%m-%d %H:%M:%S.%f' if ms else '%Y-%m-%d %H:%M:%S') if (m := (_COC_STAMP_MS if ms else _COC_STAMP).match(line)) else None

def native_session_expiry_restore(lines):
    events = [(m[1], m[2], ln.strip()) for ln in lines if (m := _COC_EVENT_TID.search(ln))]
    if (lne((expiry := [i for i, (ev, _, _) in enumerate(events) if ev == 'QA_NATIVE_SESSION_EXPIRED']), 1)
        or plk((before := by_veq(events[:(c0 := expiry[0])], 1, sub2(events, c0, 1))[-2:]), 0) != _jl(
            '["QA_EQUIPMENT_RESTORED_VERIFIED","QA_NATIVE_STATE_RESTORED_VERIFIED"]')
        or any((ev == 'QA_PREPARE_VERIFIED' for ev, _, _ in events[c0 + 1:]))):
        return
    proof = plk(before, 2) + [sub2(events, c0, 2)]
    return proof if all((stamps := [_coc_datetime(ln, True) for ln in proof])) and _tdelta(0) <= stamps[2] - stamps[0] <= _tdelta(seconds=1) else None
NATIVE_OCCLUSION_RECOVERY_S = 4 * (0.8 + 0.5)
NATIVE_RESTORE_S = NATIVE_REQUEST_TIMEOUT_S + NATIVE_STATE_WAIT_S
NATIVE_TAIL_S = NATIVE_RESTORE_S + NATIVE_RESERVE_S
VISION_RESULT_TIMEOUT_S = 360.0

def console_cost_s(command, save=False):
    return CONSOLE_OPEN_S + CONSOLE_PAUSE_S + CONSOLE_ENTER_S + (CONSOLE_CLOSE_S if save else 0.0) + CONSOLE_KEY_GAP_S * (len(command) - 1) + (6 if save else 5) * CAPTURE_TIMEOUT_S

def native_step_cost_s(step):
    import modops_combat_qa as cq, modops_uiqa as uq
    nr = NATIVE_REQUEST_TIMEOUT_S
    cap = CAPTURE_TIMEOUT_S
    fr = WALK_FOREGROUND_RETURN_S
    wp = nr + NATIVE_OCCLUSION_RECOVERY_S + 5 * cap
    visit = max(map(console_cost_s, _vis_VISIT_COMMANDS)) + FOCUS_RETURN_S + modops_visits.ARRIVAL_TIMEOUT_S + modops_visits.STABLE_S + modops_visits.POLL_S + 1.0
    return mk('equipment_restore walk_post perf_yaw vista_perf walk_perf idle save_check menu_close mcm_min visit visits restore reserve',
        nr + NATIVE_STATE_WAIT_S, wp, nr + 2.0, 6 * nr + cap + 2 * cq.PERF_VISTA_SETTLE_S + cq.PERF_VISTA_SECONDS,
        WALK_SECONDS + WALK_MAX_INTERRUPTIONS * fr + 2 * nr + PERF_EXTENSION_MAX_S + wp, IDLE_SECONDS + fr + cap,
        4 * (nr + FOCUS_RETURN_S) + nr + 3.0 + console_cost_s('save ' + QA_SAVE_NAME, True) + min(SAVE_CHECK_SAVE_TIMEOUT, SAVE_CHECK_GATE_SAVE_S)
        + console_cost_s('load ' + QA_SAVE_NAME) + min(SAVE_CHECK_LOAD_TIMEOUT, SAVE_CHECK_GATE_LOAD_S) + LOAD_POLL_OVERSHOOT_S + 3 * cap
        + SAVE_CHECK_POST_SECONDS, 4 * (0.2 + uq.CLOSE_POLLS * 0.25 + (1 + uq.CLOSE_POLLS) * uq.CLOSE_READ_TIMEOUT_S) + uq.CLOSE_READ_TIMEOUT_S,
        NATIVE_MCM_MIN_S, visit, len(modops_visits.VISITS) * visit, NATIVE_RESTORE_S, NATIVE_RESERVE_S)[step]

def native_now():
    return time.time()

class NativeSessionBudget:

    def __init__(self, end, clock=None):
        upd_k(self.__dict__, 'end clock skipped', end, clock or native_now, [])

    def session_left(self, now=None):
        return self.end - (self.clock() if now is None else now)

    def fits(self, step, extra=0.0):
        if (left := self.session_left()) >= (need := native_step_cost_s(step) + extra + NATIVE_TAIL_S):
            return True
        ap_d(self.skipped, 'step left_s need_s', step, r1(left), r1(need))
        return False

    def deadline_before(self, *later):
        return self.end - sum(map(native_step_cost_s, later)) - NATIVE_TAIL_S

def run_vista_perf(request, wait, budget, frame_generation, night=None):
    import modops_combat_qa as qa
    if budget is not None and not budget.fits("vista_perf", native_step_cost_s("walk_post") + native_step_cost_s("idle")): return _unverified("PERF_VISTA_" + NATIVE_SESSION_BUDGET)
    if night is not None and is_dict(dark := request("vista_night")) and gis(dark, "ok") and (wait(qa.PERF_VISTA_SETTLE_S) or night()): return
    locked = request("vista_lock")
    frames = None  # noon again
    try:
        if is_dict(locked) and gis(locked, "vista_locked"):
            if wait(qa.PERF_VISTA_SETTLE_S): return
            request("perf_reset")
            request("perf_start")
            if wait(qa.PERF_VISTA_SECONDS): return
            frames = qa.native_perf(request("perf_stop"))
    finally: request("vista_release")
    return qa.evaluate_vista_perf(frames, locked, frame_generation)

def dwm_flush_hz(*, samples=5, dwm=None, clock=time.perf_counter):
    if nint(samples) or samples < 1 or (not_nt() and dwm is None):
        return
    try:
        if int((fn := nn(dwm, wdll('dwmapi')).DwmFlush)()) != 0:
            return
        t0 = clock()
        for _ in range(samples):
            if int(fn()) != 0:
                return
        return r2(samples / dt_s) if _fnum((dt_s := clock() - t0)) and dt_s > 0.0001 else None
    except _E_OVTA:
        return
_REAL_POPEN = subprocess.Popen

def wake_display_if_standby(hz_fn=None, send_fn=None, *, sleep=time.sleep):

    def hz():
        return _tc(hz_fn or (lambda n: dwm_flush_hz(samples=n)), 6)
    out = {'woken': False, 'before_hz': r2(before) if _fnum((before := hz())) else None}
    if not (_fnum(before) and 0 < before < DWM_THROTTLE_HZ):
        return out
    try:
        (send_fn or (lambda: _send_mouse(0, 0)))()
    except Exception as exc:
        return {**out, 'error': _err(exc)}
    sleep(0.25)
    return {**out, 'woken': True, 'after_hz': r2(after if _fnum((after := hz())) else before)}

def prepare_walk_perf(refresh_hz, combat_dwm_hz, *, perf_request, sender, wait, budget, evidence, dwm_fn=dwm_flush_hz):
    if not _fnum(refresh_hz) or refresh_hz < 90:
        return False
    import modops_combat_qa as qa

    def throttled(v):
        return _fnum(v) and 0 < v < DWM_THROTTLE_HZ

    def awake(v):
        return _fnum(v) and v >= DWM_AWAKE_HZ
    hz0 = hz = dwm_fn()
    if throttled(hz0):
        waited = 0.0
        _try_or(lambda: sender.mouse(0, 0, steps=1), None, (OSError, ValueError, DesktopLeaseError, ForegroundLost))
        while waited + 2.0 <= DWM_WAKE_MAX_S and (budget is None or budget.session_left() >= sum(map(native_step_cost_s, _QT41)) + NATIVE_TAIL_S + 2.5):
            if wait(2.0):
                return True
            waited += 2.0
            if (hz := dwm_fn()) is None or awake(hz):
                break
        evidence['dwm_vblank_recovery'] = mkd('refresh_hz combat_hz before_hz after_hz waited_s', refresh_hz, list(combat_dwm_hz), hz0, hz, r1(waited))
    if awake(hz) and amap(throttled, (*combat_dwm_hz, hz0)):
        med, p1, max_ms = map((qa.native_perf(perf_request('perf_sample')) or {}).get, _QT40)
        if throttled(med) and _fnum(p1) and _fnum(max_ms) and p1 >= med * 0.85 and max_ms <= qa.PERF_HITCH_MAX_MS:
            perf_request('perf_reset')
            evidence['perf_reset_after_dwm_throttle'] = mkd('combat_median_fps combat_p1_low_fps combat_max_frame_ms dwm_hz', med, p1, max_ms, hz)
    return False

def before_native_deadline(deadline, fn, *args, clock=time.time):
    return _unverified('JUDGE_NATIVE_SESSION_DEADLINE') if clock() >= deadline else fn(*args)

def native_session_deadline(lines, launched):
    return native_session_end(lines, launched) - NATIVE_TAIL_S

def native_session_end(lines, launched):
    base = launched
    for line in lines:
        if (found := _COC_EVENT_TID.search(line)) and vin(found, 1, _QT39) and (parsed := _coc_datetime(line, True)):
            if (armed := _t1(OverflowError, parsed.timestamp)) is None:
                break
            if armed >= launched:
                base = armed
                if veq(found, 1, 'QA_CLOCK_POSTER_STARTED'):
                    break
    return base + NATIVE_SESSION_S

def settle_vision_jobs(jobs, deadline, *, clock=time.time, cap_s=VISION_RESULT_TIMEOUT_S):
    out = dict.fromkeys(jobs)
    for last, row in ((False, list(jobs.items())), (True, (late := []))):
        for what, job in row:
            if is_dict(job):
                out[what] = job
                continue
            rem = deadline - clock()
            try:
                out[what] = job.result(timeout=_cl(rem, 0.0, cap_s))
            except TimeoutError:
                job.cancel() if last else ap(late, what, job)
                out[what] = _unverified(('JUDGE_NATIVE_SESSION_DEADLINE:' if rem <= cap_s else 'JUDGE_TimeoutError:') + what)
            except Exception as exc:
                out[what] = _unverified('JUDGE_%s:%s' % (ename(exc), what))
    return out

def coc_command_time(ctx, since):
    return nx((c['at'] for c in reversed(coc_command_rows(ctx, since)) if vok(c, 'at')))

def papyrus_activity_signal(ctx, since, coc_at=None, threshold=25, include_coc_second=False, allow_pending_followup=False):
    if (coc_at := nn(coc_at, coc_command_time(ctx, since))) is None:
        return
    if (raw := _fresh(ini_p(ctx, 'Logs/Script/Papyrus.0.log'), since, rbytes)) is None:
        return
    seconds = [inst for line in raw.splitlines() if (inst := _line_epoch(line)) is not None and (inst > coc_at or (include_coc_second and inst == coc_at))]
    if llt(seconds, threshold if allow_pending_followup else threshold + 1):
        return
    pending = None
    for i, stamp in enumerate(seconds):
        if stamp - coc_at > 120:
            break
        j = i
        while lgt(seconds, j) and seconds[j] - stamp <= 8:
            j += 1
        if j - i >= threshold:
            burst = mkd('signal coc_at burst_at burst_lines followup_at followup_delay verified', 'papyrus_activity', coc_at, stamp, j - i,
                (late := nx((val for val in seconds[j:] if val >= stamp + 20))), None if late is None else r2(late - stamp), False)
            if late is not None:
                return burst
            if allow_pending_followup and pending is None:
                pending = burst
    return pending

def _single_executed_coc(commands):
    return (None if nlist(commands) or lne(commands, 1) or ndict((c := commands[0])) or ntext((line := c.get('line')))
        or not _fnum((at := c.get('at'))) or not (parsed := _coc_datetime(line)) or nrx(_QR135, line)
        else at if _t1((OverflowError, OSError), parsed.timestamp) == at else None)

def _smoke_papyrus_followup(ctx, since, read_state, guard, pid):
    if (command_at := _single_executed_coc(coc_command_rows(ctx, since))) is None or command_at + 1.5 < since:
        return
    if (burst := papyrus_activity_signal(ctx, since, coc_at=command_at, include_coc_second=True, allow_pending_followup=True)) is None or vok(burst, 'followup_at'):
        return burst
    try:
        guard()
        if (started := time.time()) - burst['burst_at'] < 20:
            return
        require_desktop_lease('worldqa_smoke_followup')
        reply = read_state()
        require_desktop_lease('worldqa_smoke_followup')
        guard()
    except _EX1:
        return
    followed = time.time()
    return mku(burst, 'followup_at followup_delay followup_source native_followup_started_at native_followup_state',
        followed, r2(followed - burst['burst_at']), 'native_state', started, reply) if qa_native_world_observed(reply,
        pid) and 0 <= followed - started <= 3 else None

def calibration_sample(ctx, st, pid, launched):
    return {'t': r1(time.time() - launched), 'cpu_s': st._process_cpu_seconds(pid), 'skse_log_bytes': _t1(_E_OV, fsz, ini_p(ctx, 'SKSE/skse64.log'))}

def skse_plugin_loaded(ctx, since, marker):
    out = mkd('loaded line rejected_lines log', False, None, [], str((log := ini_p(ctx, 'SKSE/skse64.log'))))
    if (text := _fresh(log, since)) is None:
        return out
    for line in (text[starts[-1]:] if (starts := [m.start() for m in _QR136.finditer(text)]) else text).splitlines():
        if marker in cf(line):
            if _COC_REJECTED.search(line):
                vapp(out, 'rejected_lines', line.strip())
            elif _QR137.match(line) and 'loaded correctly' in cf(line):
                out['line'] = line.strip()
    out['loaded'] = vok(out, 'line') and nv(out, 'rejected_lines')
    return out

def coc_plugin_evidence(ctx, since):
    return skse_plugin_loaded(ctx, since, 'modopsqacoc.dll')

def _coc_log_lines(ctx, since):
    return _fresh(ini_p(ctx, 'SKSE', COC_LOG), since, d='').splitlines()

def coc_log_tail(ctx, since, lines=12):
    return _coc_log_lines(ctx, since)[-lines:]

def message_box_menu_evidence(ctx, since):
    latest = None
    for line in _coc_log_lines(ctx, since):
        if (ev := _QR138.search(line)):
            latest = {'open': veq(ev, 1, 'OPEN'), 'line': line.strip(), 'source': 'MessageBoxMenu_open_close_event'}
    return latest if latest and latest['open'] else None

def qa_coc_events(ctx, since):
    events = []
    for line in _coc_log_lines(ctx, since):
        if (ev := _QR139.search(line)) and (parsed := _coc_datetime(line)) and (at := _t1(OverflowError, parsed.timestamp)) is not None:
            ap_d(events, 'event at thread_id line', ev[1], at, int(tid[1]) if (tid := _QR140.search(line)) else None, line)
            if lge(events, 256):
                break
    return events

def qa_input_trace(ctx, since):
    lines = [ln for ln in _coc_log_lines(ctx, since) if 'event=QA_INPUT_' in ln or 'event=QA_SPRINT_TRACE' in ln]
    lines.extend(_fresh(ini_p(ctx, 'SKSE/ModOpsQACoc.trace.log'), since, d='').splitlines())
    return {'lines': lines[:520], 'truncated': lgt(lines, 520) or any(('event=QA_INPUT_TRACE_LIMIT_REACHED' in ln
        or 'event=QA_INPUT_TRACE_OVERFLOW' in ln for ln in lines))}

def coc_command_rows(ctx, since):
    return [{'line': ln, 'at': p.timestamp() if (p := _coc_datetime(ln)) is not None else None} for ln in _coc_log_lines(ctx,
        since) if 'event=COC_SUBMITTED' in ln and 'command[coc riverwood]' in cf(ln)]

def _papyrus_marker(ctx, since):
    return _fresh(ini_p(ctx, 'Logs/Script/Papyrus.0.log'), since, lambda p: ((i := p.stat()).st_size, i.st_mtime_ns))
_MENU_STALL_BG = {'grid_size': [16, 9],
    'grid': list(_b64('iX6HycStenSVxca/wrixqJWLdFBqaFhNXnqBipGWnGxZTEZLX1xlV1haXG54jJxhEDZSaXlkaHh2bXuDdI5RXAgLKEN2YHN9gnJuVDlXLUQJBAwXWWZtb0kxRDYlDQgxCAUDAgMTExwZIFx4NwsHAgMDAgICAhkeGhouGwcGAwIAAgMCAQEDEBAaFAUEBAMC'))}
_MENU_STALL_NEWS_OVERLAY = {'grid_size': [16, 9],
    'grid': list(_b64('b2hznZaJZmR2lpWUmJKKfXRvY0xfXVJLV2hqdoaaf1xSS0VJWFVaUlRUVmBmcXhYETJQXmVaXWZlYGhYTl9AMgUJJ0dgVWBna2JgRzpHLj0HAQsPNz8+PS4hKh0UBAIcAQAAAAADAwQEBQ0QBgECAwIAAAAAAAMEBAQIAwEAAQIEAgAAAAAAAgMEAwAAAAAA'))}

def _grid_pair_stats(frame, ref):
    if not _save_check_world_frame(frame):
        return _QT133
    try:
        return (grid_shape_correlation(ref, frame['image']), grid_luminance_difference(ref, frame['image']))
    except _E_VKTA:
        return _QT133

def menu_stall_news_overlay_proof(frame):
    corr, delta = _grid_pair_stats(frame, _MENU_STALL_NEWS_OVERLAY)
    return mkd('matched correlation grid_delta min_correlation max_grid_delta source', corr is not None and corr >= 0.98 and delta <= 3.0, corr,
        delta, 0.98, 3.0, 'pinned_20261116_menu_news_300')

def menu_stall_visual_proof(frame):
    corr, delta = _grid_pair_stats(frame, _MENU_STALL_BG)
    out = mkd('state correlation grid_delta unobscured overlay_blocking source', 'UNKNOWN', corr, delta, False, False, 'pinned_20261116_menu_background')
    if corr is not None and corr >= 0.94:
        upd_k(out, 'state unobscured overlay_blocking', 'MAIN_MENU', delta <= 0.9, delta > 0.9)
    return out

def classify_menu_stall(ctx, since, menu_papyrus, window, frame=None):
    return ('MENU_HUNG' if gis(window, 'hung') else 'UNKNOWN' if gnis(window, 'window_found') or gnf(window, 'hung')
        else 'MAIN_MENU' if veq(menu_stall_visual_proof(frame), 'state', 'MAIN_MENU')
        else 'LOADING_SCREEN' if coc_command_rows(ctx, since) or _papyrus_marker(ctx, since) not in (None, menu_papyrus) else 'UNKNOWN')

def coc_command_failure(ctx, since):
    return nx((ln.strip() for ln in _coc_log_lines(ctx, since) if _COC_FAILURE.search(ln)))

def encode_png(width, height, rgb):
    stride = width * 3

    def chunk(kind, body):
        return _spk('>I', len(body)) + kind + body + _spk('>I', zlib.crc32(kind + body) & 4294967295)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', _spk('>IIBBBBB', width, height, 8, 2, 0, 0, 0)) + chunk(b'IDAT',
        zlib.compress(b''.join((b'\x00' + rgb[y * stride:(y + 1) * stride] for y in range(height))), 3)) + chunk(b'IEND', b'')

def _skyrim_hwnd(pid):
    return _stability()._skyrim_hwnd(pid)

def _foreground_hwnd():
    return _stability()._foreground_hwnd()

def owned_skyrim_window_hung(pid):
    res = _jl('{"source":"IsHungAppWindow","window_found":false,"hung":null}')
    if not_nt():
        return {**res, 'error': 'WINDOWS_ONLY'}
    try:
        return {**res, 'error': 'SKYRIM_HWND_NOT_FOUND'} if not (hwnd := _skyrim_hwnd(pid)) else {**res, 'window_found': True,
            'hung': bool(_apis('user32', 'IsHungAppWindow:B H')[0](hwnd))}
    except _E_OVTA as exc:
        return {**res, 'error': ename(exc)}

def _thread_dpi_aware():
    _t1((AttributeError, OSError), _apis('user32', 'SetThreadDpiAwarenessContext:V V')[0], _cvp(-4))

def _print_window(hwnd):
    Header = __import__('modops_win32').struct_t('Header',
        'size:D,width:L,height:L,planes:W2,bits:W2,compression:D,image_bytes:D,xppm:L,yppm:L,used:D,important:D')

    class Info(_CStruct):
        _fields_ = [('header', Header), ('colors', DWORD * 3)]
    gwr, pw_fn = _apis(wdll('user32'), 'GetWindowRect:B H V,PrintWindow:B H H U')
    _os(gwr(hwnd, _byr((rect := RECT()))), 'window rectangle unavailable')
    size = (width := rect.right - rect.left) * (height := rect.bottom - rect.top) * 4
    _os(width > 0 and height > 0 and size <= 256 * 1024 * 1024, 'invalid or oversized window dimensions')
    mk_dc, select_obj, del_obj, del_dc, mk_dib = _apis(wdll('gdi32'),
        'CreateCompatibleDC:H H,SelectObject:H H H,DeleteObject:B H,DeleteDC:B H,CreateDIBSection:H H V U PV H D')
    dc = mk_dc(None)
    bitmap = old = None
    try:
        bits = _cvp()
        bitmap = mk_dib(dc, _byr(Info(Header(_csz(Header), width, -height, 1, 32, 0, size))), 0, _byr(bits), None, 0)
        _os(dc and bitmap and bits.value, 'no memory DIB')
        old = select_obj(dc, bitmap)
        memset(bits, 0, size)
        _os(pw_fn(hwnd, dc, 2), 'PrintWindow failed')
        bgrx = string_at(bits, size)
    finally:
        if old:
            select_obj(dc, old)
        if bitmap:
            del_obj(bitmap)
        if dc:
            del_dc(dc)
    rgb = bytearray(width * height * 3)
    for c in (0, 1, 2):
        rgb[c::3] = bgrx[2 - c::4]
    return (width, height, bytes(rgb))

def _decimate(width, height, rgb, max_width):
    out_w = -(-width // (step := -(-width // max_width)))
    row_len = width * 3
    sums = [0, 0, 0]
    for k in range((n := step * step)):
        table = bytes(((v + k) // n for v in range(256)))
        if not (dx := k % step * 3):
            rows = b''.join(((row := rgb[(o := min(height - 1, y + k // step) * row_len):o + row_len]) + row[-3:] * (out_w * step - width)
                for y in range(0, height, step)))
        for c in range(3):
            sums[c] += int.from_bytes(rows[dx + c::step * 3].translate(table), 'little')
    out = bytearray(out_w * (out_h := -(-height // step)) * 3)
    for c in range(3):
        out[c::3] = sums[c].to_bytes(out_w * out_h, 'little')
    return (out_w, out_h, bytes(out))

def _rgb_luma(rgb, p):
    return (77 * rgb[p] + 150 * rgb[p + 1] + 29 * rgb[p + 2] + 128) // 256

def frame_metrics(width, height, rgb):
    chk(is_int(width) and is_int(height) and width >= 1 and height >= 1 and leq(rgb, width * height * 3), 'invalid RGB frame for calibration')
    cells = []
    samples = []
    for gy in range(9):
        for gx in range(16):
            cells.append(r2(sum((vals := [_rgb_luma(rgb, (min(height - 1, ((gy * 4 + sy) * 2 + 1) * height // 72) * width + min(width - 1,
                ((gx * 4 + sx) * 2 + 1) * width // 128)) * 3) for sy in range(4) for sx in range(4)])) / 16))
            samples.extend(vals)
    step = 3 * max(1, width * height // 20000)
    return mkd('purple_share mean_luma spread_luma grid_size grid sample_count qa_menu_regions visual_fidelity', round(sum((r > 110 and b > 110
        and g * 2 < min(r, b) for r, g, b in zip(*(rgb[c::step] for c in (0, 1, 2))))) / len(rgb[0::step]), 4),
        r2(_mean(samples)), r2(_pstdev(samples)), [16, 9], cells, len(samples),
        qa_menu_regions(width, height, rgb), visual_fidelity_metrics(width, height, rgb))

def visual_fidelity_metrics(width, height, rgb):
    step = 3 * -(-width // 32)
    ds = _QT38 if width >= 3 else _QT37
    sky = []
    crush = []
    lums = []
    edges = halos = 0
    for y in range(0, height, -(-height // 24)):
        o = y * width * 3
        end = (y * width + max(1, width - 2)) * 3

        def px(d):
            return zip(*(rgb[o + d + c:end + d + c:step] for c in (0, 1, 2)))
        top = y < height // 4
        (sky if top else crush).extend((min(t) >= 250 if top else max(t) <= 2 for t in px(0)))
        l0, l1, l2 = ([0.2126 * r + 0.7152 * g + 0.0722 * b for r, g, b in px(d)] for d in ds)
        lums += l0
        for a, b, c in zip(l0, l1, l2):
            if abs(c - a) >= 24:
                edges += 1
                halos += b > max(a, c) + 18 or b < min(a, c) - 18
    s = sorted(lums)
    ln = len(s)

    def fr4(a, b):
        return round(a / b, 4) if b else 0.0
    p95, p05 = (s[min(ln - 1, int(q * ln))] for q in (0.95, 0.05))
    return mkd('sky_clip_fraction black_crush_fraction dynamic_range_p95_p05 halo_overshoot_ratio warnings',
        (sc := fr4(sum(sky), len(sky))), fr4(sum(crush), len(crush)), (dr := r2(p95 - p05)), (hr := fr4(halos, edges)),
        [w for w, on in (('SKY_WHITE_CLIPPED', sc >= 0.45), ('SEVERE_HALO_RINGING', hr >= 0.35), ('FLAT_DYNAMIC_RANGE', dr < 18.0)) if on])

def qa_menu_regions(width, height, rgb):

    def patch(rect, cols, rows):
        x0, y0, x1, y1 = rect
        return [r2(_mean((_rgb_luma(rgb, (min(height - 1, int((y0 + (y + dy) / rows * (y1 - y0)) * height)) * width + min(width - 1,
            int((x0 + (x + dx) / cols * (x1 - x0)) * width))) * 3) for dy in _QT1091 for dx in _QT1091))) for y in range(rows) for x in range(cols)]
    return mkd('modal notification modal_dark_fraction modal_light_fraction modal_contrast', (modal := patch(_QT36, 24, 16)), patch(_QT305, 40, 6),
        sum((v <= 20 for v in modal)) / len(modal), sum((v >= 50 for v in modal)) / len(modal),
        _mean(patch(_QT35, 24, 2)) - _mean(modal))

def _paired_grids(first, second):
    b = second.get('grid')
    chk(is_list((a := first.get('grid'))) and is_list(b) and leq(a, 144) and leq(b, 144) and allm(_fnum, a + b) and geq(first, 'grid_size', [16, 9])
        and geq(second, 'grid_size', [16, 9]), 'missing or incompatible screenshot luminance grids')
    return (a, b)

def grid_luminance_difference(first, second):
    return r3(_mad(*_paired_grids(first, second)))

def grid_shape_correlation(first, second):
    chk((r := _pearson(*_paired_grids(first, second))) is not None, 'uniform grid cannot prove shape change')
    return round(_cl(r, -1.0, 1.0), 6)

_CAL_SPEC = _jl(
    '{"coc_current_launch":["command_epoch activity_epoch launch_epoch command_source resend_authenticated",'
    '"fresh CocOnLoad.log command agrees with Papyrus coc_at; guarded resend requires >=25-line Papyrus burst and >=20s follow-up"],'
    '"no_second_coc":["idle_log_checked late_command_line unparseable_command_line command_epoch idle_epoch",'
    '"after SENT resend, idle_end CocOnLoad.log shows no second coc riverwood command"],'
    '"coc_after_data_loaded":["command_t data_loaded_t","command at or after this launch\'s data_loaded (-1.5s timestamp precision)"],'
    '"timeline_order":["data_loaded world_signal walk_start walk_end idle_end","data_loaded < signal < walk_start < walk_end < idle_end"],'
    '"papyrus_burst_followup":["burst_lines burst_at followup_at same_second_native_observation followup_source delay_s",'
    '">=25 lines after COC with >=20s follow-up by world_signal"],'
    '"walk_completed":["","DONE, refused=false, actions>0, duration>=5s"],'
    '"foreground_entire_walk":["at_start lost_t excused_pauses unexcused_lost_t pauses_valid",'
    '"Skyrim foreground at walk_start; pauses <= %(WALK_FOREGROUND_RETURN_S)gs (max %(WALK_MAX_INTERRUPTIONS)s)"],'
    '"arrival_visible":["mean_luma spread_luma grid_valid","mean>=%(WORLD_MIN_LUMA)s and spread>=%(WORLD_MIN_SPREAD)s (0-255)"],'
    '"after_walk_visible":["mean_luma spread_luma grid_valid","mean>=%(WORLD_BLACK_FLOOR_LUMA)s and spread>=%(WORLD_BLACK_FLOOR_SPREAD)s (0-255)"],'
    '"final_visible":["mean_luma spread_luma grid_valid","mean>=%(WORLD_BLACK_FLOOR_LUMA)s and spread>=%(WORLD_BLACK_FLOOR_SPREAD)s (0-255)"],'
    '"walk_grid_changed":["mean_absolute_grid_delta relative_delta mean_luma rule",'
    '"grid delta>=%(WORLD_MIN_GRID_CHANGE)s or rel delta>=%(WORLD_MIN_RELATIVE_GRID_CHANGE)s and corr<=%(WORLD_MAX_WALK_SHAPE_CORR)s"],'
    '"walk_shape_changed":["normalized_grid_correlation","normalized 16x9 grid correlation<=%(WORLD_MAX_WALK_SHAPE_CORR)s"],'
    '"idle_frame_changed":["mean_absolute_grid_delta after_walk final","final frame grid must differ from after-walk (>0 raw delta)"],'
    '"idle_cpu_advanced":["cpu_delta_s wall_s cpu_per_wall_s first_sample_t last_sample_t samples",'
    '">=%(WORLD_MIN_IDLE_CPU_PER_WALL)s core s/wall s across idle"],'
    '"idle_window_responsive":["","owned Skyrim window IsHungAppWindow=false at idle_end"],'
    '"process_alive_at_idle_end":["process_alive idle_end","same launched process alive at idle_end"],'
    '"no_new_crash_or_dialog":["","no new crash log and no DLL dialog"]}')

def evaluate_world_calibration(world, archival_replay=False):
    wg = world.get
    ev = gmap(world, 'evidence')
    timeline = glist(ev, 'timeline')
    b0 = (activity := gmap(ev, 'papyrus_activity')).get
    coc = gmap(ev, 'coc_on_load')
    checks = {}

    def ck(name, good, *vs):
        ks, rq = _CAL_SPEC[name]
        checks[name] = {'passed': bool(good), 'actual': mkd(ks, *vs) if ks else vs[0], 'required': rq % globals() if '%' in rq else rq}

    def gn(d, k):
        return float(v) if type((v := d.get(k))) in (int, float) and v == v else None

    def gns(d, ks):
        return (gn(d, k) for k in ks.split())

    def _ok(*xs):
        return None not in xs

    def moment(name):
        return es[0] if leq((es := [gn(e, 't') for e in timeline if is_dict(e) and geq(e, 'event', name)]), 1) else None
    launched = _try_or(lambda: _dt_cls.fromisoformat(ev['launched_at']).timestamp(), None, (KeyError, TypeError, ValueError, OverflowError))
    data_t, signal_t, start_t, end_t, idle_t0, idle_t, settled_t = map(moment,
        _jl('["data_loaded","world_signal","walk_start","walk_end","idle_start","idle_end","menu_settled"]'))
    idle_t0 = nn(idle_t0, end_t)
    if (command := gn(coc, 'command_at')) is None:
        for line in reversed(glist(coc, 'log_tail')):
            if is_text(line) and 'event=COC_SUBMITTED' in line and 'command[coc riverwood]' in cf(line):
                if (parsed := _coc_datetime(line)):
                    command = _t1(OverflowError, parsed.timestamp)
                break
    from_activity = gn(activity, 'coc_at')
    rres = gmap((resend := gmap(ev, 'coc_resend')), 'result')
    resend_sent = _sp(rres, 'SENT')
    auth_resend = (resend_sent and geq(rres, 'command', 'coc riverwood') and geq(rres, 'keys', 15)
        and geq(resend, 'reason', 'STILL_AT_MENU after 120 s') and _ok((manual_t := gn(resend, 't')), settled_t)
        and manual_t - settled_t >= MENU_COC_RESEND_AT - CHECK_EVERY
        and any((is_dict(r) and geq(r, 'screen_state', 'MAIN_MENU') and _win_ok(gmap(r, 'window'))
            and (rt := gn(r, 't')) is not None and abs(rt - manual_t) <= 4 for r in glist(ev, 'menu_stall_samples'))))
    source = 'foreground_guarded_console' if (man_cmd := gn(resend, 'command_at') if auth_resend else None) is not None else COC_LOG
    if man_cmd is not None:
        command = man_cmd
    ck('coc_current_launch', (fresh := gis(ev, 'data_loaded') and gis(coc, 'loaded') and _ok(launched, command, from_activity, signal_t)
        and (source == 'foreground_guarded_console' or abs(command - from_activity) <= 1.5)
        and launched <= command and 0 <= command - launched <= signal_t + 1.5), command, from_activity, launched, source, auth_resend)
    rows = (idle_log := gmap(resend, 'coc_log_at_idle_end')).get('commands')
    idle_at = launched + idle_t if _ok(launched, idle_t) else None
    late_line = unparseable = None
    for r in as_list(rows):
        at, ln = (gn(r, 'at'), r.get('line')) if is_dict(r) else _QT133
        if at is None or ntext(ln):
            unparseable = ln if is_text(ln) else repr(r)
            break
        if _ok(man_cmd, idle_at) and man_cmd + 1.5 < at <= idle_at:
            late_line = ln
            break
    if resend_sent:
        ck('no_second_coc', gis(idle_log, 'checked') and is_list(rows) and _ok(man_cmd, idle_at) and late_line is None is unparseable,
            gis(idle_log, 'checked'), late_line, unparseable, man_cmd, idle_at)
    ck('coc_after_data_loaded', fresh and data_t is not None and command >= launched + data_t - 1.5,
        r2(command - launched) if _ok(launched, command) else None, data_t)
    ck('timeline_order', (chronology := _ok(data_t, signal_t, start_t, end_t, idle_t) and 0 <= data_t < signal_t < start_t < end_t <= idle_t0 < idle_t),
        data_t, signal_t, start_t, end_t, idle_t)
    burst_at, followup, native_started = gns(activity, 'burst_at followup_at native_followup_started_at')
    lines = b0('burst_lines')
    followup_source = b0('followup_source', 'papyrus')
    pid = g2(world, 'startup', 'pid')
    same_second = source == COC_LOG and burst_at == command and qa_native_world_observed(b0('native_state'), pid)
    smoke_native_ok = (followup_source == 'native_state' and gt_i(ev, 'profile_size') and veq(ev, 'profile_size', SMOKE)
        and source == COC_LOG and not resend_sent and _ok(burst_at, command, followup, native_started) and burst_at >= command
        and _single_executed_coc(b0('native_coc_commands_at_idle')) == command and native_started - burst_at >= 20
        and 0 <= followup - native_started <= 3 and qa_native_world_observed(b0('native_followup_state'), pid))
    ck('papyrus_burst_followup', b0('signal') == 'papyrus_activity' and fresh
        and (followup_source == 'papyrus' and {'native_followup_state', 'native_followup_started_at', 'native_coc_commands_at_idle'}.isdisjoint(activity)
            or smoke_native_ok)
        and is_int(lines) and lines >= 25 and _ok(burst_at, followup, launched, signal_t)
        and (burst_at > command or same_second or smoke_native_ok) and followup - burst_at >= 20 and followup <= launched + signal_t + 1.5,
        lines, burst_at, followup, same_second, followup_source, r2(followup - burst_at) if _ok(burst_at, followup) else None)
    ck('walk_completed', _sp((walk := gmap(world, 'walk')), 'DONE') and gfl(walk, 'refused') and is_int(walk.get('actions'))
        and vgt(walk, 'actions', 0) and _ok(start_t, end_t) and end_t - start_t >= 5, pick_g(walk, _QT33))
    events = sorted(((t, e['skyrim']) for e in glist(ev, 'foreground') if is_dict(e) and is_bool(e.get('skyrim')) and (t := gn(e, 't')) is not None))

    def lfg(lim):
        return xs[-1] if (xs := [val for t, val in events if lim is not None and t <= lim]) else None
    lost = [t for t, val in events if _ok(start_t, end_t) and start_t <= t <= end_t and val is False]
    pauses = []
    pauses_ok = (raw_pauses := walk.get('interruptions')) is None or (is_list(raw_pauses) and lle(raw_pauses, WALK_MAX_INTERRUPTIONS))
    for r in as_list(raw_pauses):
        lt, bt = gns(r, 'lost_t back_t') if is_dict(r) else _QT133
        if not _ok(lt, bt) or bt < lt or bt - lt > WALK_FOREGROUND_RETURN_S + 2.0 or gnin(r, 'action', _QT32):
            pauses_ok = False
        else:
            pauses.append([lt, bt])
    unexcused = [t for t in lost if nany((a - 1.5 <= t <= b + 1.5 for a, b in pauses))]
    ck('foreground_entire_walk', (b0_ := lfg(start_t)) is True and not unexcused and pauses_ok and (not lost or lfg(end_t) is True) and chronology,
        b0_, lost, pauses, unexcused, pauses_ok)
    images = {r.get('label'): r.get('image') for r in glist(world, 'screenshots') if is_dict(r) and 'path' in r and gt_d(r, 'image')}

    def visible(label):
        mean, spread = gns((fr := gmap(images, label)), 'mean_luma spread_luma')
        min_m, min_s = (WORLD_MIN_LUMA, WORLD_MIN_SPREAD) if label == 'arrival' else (WORLD_BLACK_FLOOR_LUMA, WORLD_BLACK_FLOOR_SPREAD)
        gv_ = bool(_t1((ValueError, TypeError, AttributeError), _paired_grids, fr, fr))
        ck(label.replace('-', '_') + '_visible', (ok := _ok(mean, spread) and min_m <= mean <= 255 and min_s <= spread <= 128 and gv_),
            mean, spread, gv_)
        return (ok, images.get(label))
    (arrival_ok, im_a), (after_ok, im_w), (final_ok, im_f) = map(visible, _QT31)
    aw_ok = arrival_ok and after_ok
    change, corr = _try_or(lambda: (grid_luminance_difference(im_a, im_w), grid_shape_correlation(im_a, im_w)), _QT133,
        (TypeError, ValueError)) if aw_ok else _QT133
    mean_luma = (gn(im_a, 'mean_luma') + gn(im_w, 'mean_luma')) / 2 if change is not None and aw_ok else None
    rel_delta = change / max(mean_luma, 1.0) if mean_luma is not None else None
    shape_ok = corr is not None and corr <= WORLD_MAX_WALK_SHAPE_CORR
    ck('walk_grid_changed', (abs_ok := change is not None and change >= WORLD_MIN_GRID_CHANGE)
        or (rel_ok := rel_delta is not None and rel_delta >= WORLD_MIN_RELATIVE_GRID_CHANGE and aw_ok and shape_ok),
        change, round(rel_delta, 4) if rel_delta is not None else None, r3(mean_luma) if mean_luma is not None else None,
        'absolute' if abs_ok else 'relative' if rel_ok else None)
    ck('walk_shape_changed', shape_ok, corr)
    ck('idle_frame_changed', (idle_change := _t1((TypeError, ValueError), grid_luminance_difference, im_w, im_f)
        if after_ok and final_ok else None) is not None and idle_change > WORLD_MIN_IDLE_FRAME_CHANGE,
        idle_change, pick_g(im_w, _QT30) if after_ok else None, pick_g(im_f, _QT30) if final_ok else None)
    cal = gmap(ev, 'calibration')
    idles = sorted(((t, c) for s in glist(cal, 'samples') if is_dict(s) and _ok((t := gn(s, 't')), (c := gn(s, 'cpu_s')), idle_t0, idle_t)
        and idle_t0 <= t <= idle_t + 1.5))
    idle_wall = r3(idle_t - idle_t0) if _ok(idle_t, idle_t0) and idle_t > idle_t0 else None
    i0, i1 = (idles[0], idles[-1]) if idles else _QT133
    cpu_delta = r3(i1[1] - i0[1]) if (c1 := len(idles)) >= 2 else None
    cpu_rate = round(cpu_delta / idle_wall, 4) if cpu_delta is not None and idle_wall else None
    ck('idle_cpu_advanced', c1 >= 2 and idle_wall is not None and i0[0] - idle_t0 <= min(20, idle_wall) and abs(i1[0] - idle_t) <= 3
        and all((vgt(b, 0, a[0]) and vge(b, 1, a[1]) for a, b in zip(idles, idles[1:])))
        and cpu_rate is not None and cpu_rate >= WORLD_MIN_IDLE_CPU_PER_WALL, cpu_delta, idle_wall, cpu_rate,
        i0[0] if i0 else None, i1[0] if i1 else None, c1)
    win = gmap(cal, 'window')
    hist_missing = archival_replay and not win
    ck('idle_window_responsive', geq(win, 'source', 'IsHungAppWindow') and _win_ok(win) or hist_missing,
        {**pick_g(win, _QT29), 'historical_replay_exception': hist_missing})
    ck('process_alive_at_idle_end', gis(world, 'process_alive') and idle_t is not None, wg('process_alive'), idle_t)
    ck('no_new_crash_or_dialog', gfl(world, 'crashed') and nany(map(wg, _QT28)), {'crashed': wg('crashed'), **{k: bool(wg(k)) for k in _QT28}})
    return _ps('WORLD_PASS', checks=checks) if not (failed := [name for name, item in checks.items() if nv(item, 'passed')]) else {
        'status': 'PASS_UNATTENDED' if all_in(failed, _QT27) else 'UNVERIFIED', 'reason': 'WORLD_CHECK_' + failed[0].upper(), 'checks': checks}

def capture_window(pid, path, timeout=10, max_width=None, max_bytes=None, advisor_path=None):
    if not_nt():
        return {'error': 'screenshot requires Windows'}
    box = {}
    lock = Lock()
    abandoned = []

    def work():
        png = apng = None
        try:
            _thread_dpi_aware()
            if not (hwnd := _skyrim_hwnd(pid)):
                outcome = {'error': 'no visible Skyrim window'}
            else:
                width, height, rgb = _print_window(hwnd)
                if all((rgb[c::3].count(rgb[c]) == width * height for c in range(3))):
                    outcome = {'error': 'SCREENSHOT_BLANK'}
                else:
                    try:
                        w0 = width
                        h0 = height
                        rgb0 = rgb
                        step = -(-w0 // max_width) if max_width and w0 > max_width else 1
                        mw = max_width
                        while True:
                            if step > 1:
                                width, height, rgb = _decimate(w0, h0, rgb0, mw)
                            image = frame_metrics(width, height, rgb)
                            png = encode_png(width, height, rgb)
                            if not (max_bytes and lgt(png, max_bytes) and w0 > 240 and (mw := -(-w0 // (step + 1))) >= 240):
                                break
                            step += 1
                        if advisor_path is not None and w0 > ADVISOR_MAX_WIDTH:
                            apng = encode_png(*_decimate(w0, h0, rgb0, ADVISOR_MAX_WIDTH))
                    except Exception as exc:
                        outcome = {'error': f'SCREENSHOT_PREPARE_FAILED: {_err(exc)}'}
                    else:
                        outcome = {'error': 'SCREENSHOT_TOO_LARGE', 'bytes': len(png)} if max_bytes and lgt(png, max_bytes) else {'path': str(path),
                            'size': [width, height], 'image': image, **({'advisor_path': str(advisor_path)} if apng else {})}
        except Exception as exc:
            outcome = {'error': f'capture failed: {exc}'}
            png = None
        with lock:
            if not abandoned:
                if 'path' in outcome:
                    mkdirp(Path(path))
                    Path(path).write_bytes(png)
                    if apng:
                        Path(advisor_path).write_bytes(apng)
                box.update(outcome)
    _thr(work).join(timeout)
    with lock:
        if not box:
            abandoned.append(True)
            return {'error': 'capture timed out'}
        return dict(box)

def menu_stall_sample(ctx, st, pid, since, menu_papyrus, run_dir, elapsed, previous_cpu=None):
    window = owned_skyrim_window_hung(pid)
    cpu = st._process_cpu_seconds(pid)
    tail = coc_log_tail(ctx, since, 1)
    picture = capture_window(pid, run_dir / ('menu-stall-%03d.png' % int(elapsed)), timeout=3, max_width=640, max_bytes=1000000)
    return mkd('since_menu_s window cpu_s cpu_delta_s coc_last_line papyrus_changed screen_state menu_visual screenshot', r1(elapsed), window, cpu,
        r3(cpu - previous_cpu) if cpu is not None and previous_cpu is not None else None, tail[-1] if tail else None,
        _papyrus_marker(ctx, since) not in (None, menu_papyrus), classify_menu_stall(ctx, since, menu_papyrus, window, picture),
        menu_stall_visual_proof(picture), picture)
ADVISOR_QUESTIONS = read_json(REPO_ROOT / 'config/advisor-questions.json')

def mark_transient(health):
    for first, second in HEALTH_PAIRS.items():
        if g2(health, first, 'status') == 'FAIL' and g2(health, second, 'status') == 'PASS':
            health[first] = {**health[first], 'status': 'TRANSIENT', 'raw_status': 'FAIL'}
            pfm('[world] TRANSIENT visual defect in {}: {} (absent in {})', first, vget(health, first, 'choice'), second)

def second_look(health, judge, profile_dir):
    for i, (key, row) in enumerate(list(health.items())):
        if _sp(row, 'UNVERIFIED') and geq(row, 'choice', 'error_notification'):
            again = (p := vp(row, 'screenshot')).with_name(p.stem + '-recheck.png')
            if (later := [str(again)] * isf(again) + [v['screenshot'] for v in lvals(health)[i + 1:] if v.get('screenshot')]):
                health[key + '-next'] = __import__('modops_uiqa').mod_health_verdict({'path': later[0]}, context='play_text', judge=judge,
                    profile_dir=profile_dir)

def screen_notices(health):
    rows = [(key, v['status'], t) for key, v in health.items() if geq(v, 'choice', 'error_notification') for t in gseq(v, 'english_text')]
    return (uniq((seen := [t for key, status, t in rows if status == 'FAIL' or any((k != key and __import__('difflib').SequenceMatcher(None, t,
        u).ratio() >= 0.6 for k, _, u in rows))])), uniq((t for _, _, t in rows if t not in seen)))

def judge_face_frames(paths, judge, profile_dir):
    seen = []
    return {**__import__('modops_combat_qa').judge_face(paths, lambda path, *a, **kw: ap(seen, str(path), (v := judge(path, *a, **kw))) or v,
        profile_dir), 'dark_frames': [p for p, v in seen if is_dict(v) and _sp(v, 'FAIL') and g2(v, 'answer', 'choice') == 'dark']}

def visual_blocking_defects(res, *, gate_language=True):
    hits = {}
    crit = {}
    rows = []
    for k, v in gmit(res, 'combat_vision'):
        if k.startswith('face-'):
            if _sp(v, 'FAIL'):
                rows += [('CHARACTER_NECK_SEAM_OR_GREY_FACE', p) for p in gseq(v, 'dark_frames')]
            if og(v, 'native_dark_face'):
                add_s(crit, 'CHARACTER_NECK_SEAM_OR_GREY_FACE', str(gor(v, 'screenshot', k)))
    rows += [(HEALTH_DEFECTS.get(v.get('choice')), k) for k, v in gd(res, 'mod_health').items() if _sp(v, 'FAIL')]
    rows += [(code, c.get('screenshot')) for c in gseq(gmap(res, 'advisor'), 'calls') for q, code in CHARACTER_FLAGS.items()
        if gnum(gmap(c, 'answers'), q) >= ADVISOR_ACT_P]
    for c in gseq(gmap(res, 'ui_qa'), 'checks'):
        if is_dict(c) and _sp(c, 'FAIL') and gin(c, 'reason', ('WIDGET_CLIPPED_BY_LETTERBOX', 'WIDGET_CLIPPED_AT_EDGE')):
            add_s(crit, c['reason'], str(gor2(c, 'screenshot', 'name')))
    for mref in gseq(gmap(res, 'survey'), 'missing_mesh_refs'):
        add_s(crit, 'MISSING_MESH_MARKER', str(mref))
    for code, shot in rows:
        add_s(hits, code, str(shot))
    return [mkd('code repair captures', c, r, sorted(caps)) for c, r in mku(DEFECT_REPAIR,
        'WIDGET_CLIPPED_BY_LETTERBOX WIDGET_CLIPPED_AT_EDGE MISSING_MESH_MARKER', 'dialogue_hud_repair', 'dialogue_hud_repair', 'texture_qa').items()
        if (gate_language or r != 'cht') and (caps := hits.get(c, set()) | crit.get(c, set())) and (c in crit or lge(gt(hits, c), 2))]

def advisor_default(ctx):
    import modops
    if (block := modops.load_json(ctx.catalogue).get('world_qa')) is None:
        return False
    _must(is_dict(block) and is_bool(gf(block, 'advisor')), 'catalogue world_qa must be an object with a boolean advisor', modops.ModopsError)
    return gf(block, 'advisor')

def advisor_wanted(ctx, args, *, nodes_fn=None):
    return False if gaf(args, 'no_world_review') else True if gaf(args, 'world_review') or advisor_default(ctx) else gne(_env, 'MODOPS_NO_MODEL_CONFIG',
        '1') and any((n.get('supports_vision') and n.get('ready') for n in _try_or(nodes_fn or __import__('modops_systemone').discover_systemone_nodes,
        ())))

def studio_root():
    import modops
    return Path(configured) if is_text((configured := env('MODOPS_STUDIO_ROOT')
        or modops.read_local_settings().get('studio_root'))) and configured.strip() else None

def _studio_client():
    if (root := studio_root()) is not None:
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        try:
            if (c := __import__('studio.systemone', fromlist=['SystemOneClient']).SystemOneClient()).state() == 'ready':
                return c
        except Exception:
            pass
    return __import__('modops_systemone').systemone_client(require_vision=True, auto_start=True)

def _parse_answers(answers):
    summary = {}
    for key in _QT26:
        chk((choice := sub2(answers, key, 'choice')) in (probs := sub2(answers, key, 'probabilities')), '%s: chosen key absent' % key)
        summary[key] = {'choice': choice, 'probabilities': {k: round(float(v), 4) for k, v in probs.items()}}
    for key in (*_QT25, *(k for k in CHARACTER_QUESTIONS if k in answers)):
        summary[key] = round(float(sub2(answers, key, 'noul')), 4)
    sc, ac = gv(answers, 'screen action')
    return (summary, veq(ac, 'choice', ENTER_ACTION) and vge(ac['probabilities'], ENTER_ACTION, ADVISOR_ACT_P) and veq(sc, 'choice', 'message_box')
        and vge(sc['probabilities'], 'message_box', ADVISOR_ACT_P))

class LiveAdvisor:

    def __init__(self, client=None, *, clock=time.perf_counter):
        _init(self, '{"_thread":null,"_slot":null,"_down_record":null,"_pending":null,"_inflight":null,'
            '"_stop":false,"_down":false,"_sealed":false,"_issued":0,"_dropped":0,"_actions":0,"_records":[],"_frame_failures":{}}',
            '_client _clock _cv', client, clock, Condition())

    def _open(self):
        return not (self._stop or self._down or self._sealed)

    def _can(self):
        return self._open() and self._issued < ADVISOR_MAX_CALLS

    def start(self):
        self._thread = _thr(self._work, 'LiveAdvisor')

    @property
    def running(self):
        with self._cv:
            return bool(self._thread and self._open())

    def accepting(self):
        with self._cv:
            return self._can()

    def wants_frame(self):
        with self._cv:
            return not self._slot and self._can()

    @property
    def completed(self):
        with self._cv:
            return len(self._records)

    @property
    def in_flight(self):
        with self._cv:
            return bool(self._inflight)

    def _unlink(self, path, scratch, mp):
        for f in filter(None, (path if scratch else None, mp)):
            unlink_ok(Path(f))

    def submit(self, path, state, *, scratch=False, media_path=None):
        with self._cv:
            if not self._can():
                self._unlink(path, scratch, media_path)
                return False
            if self._slot:
                self._dropped += 1
                self._discard_slot()
            self._slot = (str(path), dict(state), time.monotonic(), scratch, str(media_path) if media_path else None)
            self._cv.notify_all()
            return True

    def _discard_slot(self):
        if (s := self._slot):
            self._unlink(s[0], s[3], s[4])
        self._slot = None

    def stop(self):
        with self._cv:
            self._stop = True
            self._pending = None
            self._discard_slot()
            self._cv.notify_all()

    def join(self, timeout):
        if self._thread:
            self._thread.join(timeout)

    def claim_enter(self):
        with self._cv:
            pending = self._pending
            self._pending = None
            if not pending or self._stop or self._sealed or self._actions >= ADVISOR_MAX_ACTIONS:
                return
            record, sent_at = pending
            if time.monotonic() - sent_at > ADVISOR_ACT_MAX_AGE:
                record['action_taken'] = 'STALE_NOT_SENT'
                return
            return record

    def confirm_action(self, record, outcome):
        with self._cv:
            record['action_taken'] = outcome
            if outcome in _QT24:
                self._actions += 1

    def frame_failed(self, reason):
        with self._cv:
            inc(self._frame_failures, reason)

    def _go_down(self, reason):
        with self._cv:
            upd_k(self.__dict__, '_down _pending _down_record', True, None, {'label': 'SYSTEMONE_UNVERIFIED', 'reason': reason})
            self._discard_slot()

    def _work(self):
        try:
            status = (client := self._client or _studio_client()).state()
        except Exception as exc:
            return self._go_down(_err(exc))
        if status != 'ready':
            return self._go_down('System One is ' + str(status))
        cv = self._cv
        while True:
            with cv:
                while not self._slot and not self._stop:
                    cv.wait()
                if self._stop:
                    return
                path, state, sent_at, _, mp = self._slot
                self._slot = None
                self._issued += 1
                self._inflight = {**(base := mkd('t stage controller_signal screenshot', *gg(state, 'seconds_since_launch stage controller_signal'),
                    path)), 'started': time.monotonic()}
            record = mku(base, 'latency_s answers action_taken', None, None, None)
            started = self._clock()
            error = answers = None
            wants_enter = False
            try:
                if not (answers := client.evaluate(state, {**ADVISOR_QUESTIONS, **CHARACTER_QUESTIONS} if gin(state, 'controller_signal',
                    ADVISOR_IN_WORLD) else ADVISOR_QUESTIONS, [mp or path], **{} if self._client else {'timeout': ADVISOR_TIMEOUT_S})):
                    error = 'no verified answer'
            except Exception as exc:
                error = _err(exc)
            finally:
                if mp:
                    unlink_ok(Path(mp))
            record['latency_s'] = r2(self._clock() - started)
            if answers:
                try:
                    record['answers'], wants_enter = _parse_answers(answers)
                except _E_KTV as exc:
                    error = 'unusable answers: ' + _err(exc)
            if error:
                upd_k(record, 'label reason', 'SYSTEMONE_UNVERIFIED', error)
            with cv:
                self._inflight = None
                if self._sealed:
                    return
                self._records.append(record)
                self._pending = (record, sent_at) if wants_enter and gin(state, 'stage', ADVISOR_ENTER_STAGES) and not self._stop else None
                if error and lgt(self._records, 1) and vget(self._records, -2, 'label'):
                    record['reason'] += '; advisor disabled for the rest of the run'
                    self.stop()

    def evidence(self):
        if not self._thread:
            self._go_down('never started: the run ended before the menu settled')
        with self._cv:
            self._sealed = True
            if (inf := self._inflight):
                self._records.append(mku(inf, 'label reason answers action_taken latency_s', 'SYSTEMONE_UNVERIFIED',
                    'no answer before the join timeout', None, None, r2(time.monotonic() - inf.pop('started'))))
                self._inflight = None
            dn = self._down
            calls = [dict(self._down_record)] if dn else copy.deepcopy(self._records)
            lags = [c['latency_s'] for c in calls if gok(c, 'latency_s')]
            return {'calls': calls, 'summary': mku({'warnings': cw} if (cw := [c for k, c in CHARACTER_FLAGS.items()
                if any((g0(gmap(call, 'answers'), k) >= CHARACTER_FLAG_P for call in calls))]) else {},
                'available calls unverified median_latency_s max_latency_s actions_taken frames_dropped frame_failures flagged worker_still_running',
                not dn, 0 if dn else len(calls), 0 if dn else len(has_g(calls, 'label')),
                r2(_med(lags)) if lags else None, max(lags) if lags else None, self._actions, self._dropped, dict(self._frame_failures),
                [mkd('index t stage screenshot reasons', idx, *gv(call, 't stage screenshot'), reasons) for idx,
                    call in enumerate(calls) if (ans := call.get('answers')) and (reasons := [k for k in _QT1092 if vge(ans, k, ADVISOR_FLAG_P)]
                    + (['screen:' + sub2(ans, 'screen', 'choice')] if vin(ans['screen'], 'choice', ADVISOR_FLAG_SCREENS)
                    and vin(call, 'controller_signal', ADVISOR_IN_WORLD) else []))], bool(self._thread and self._thread.is_alive()))}

def advisor_line(world):
    return None if not (advisor := world.get('advisor')) else ('[world] System One advisor unavailable (SYSTEMONE_UNVERIFIED): the stage ran without it'
        if nv((s := advisor['summary']), 'available') else ('[world] System One advisor: %s calls (%s unverified), median %s s, max %s s, %s flagged, '
        '%s Enter taps; advisory only, the controller decides' % (*gv(s, 'calls unverified median_latency_s max_latency_s'), vl(s, 'flagged'), s['actions_taken'])))

def _stability():
    import modops_stability
    return modops_stability
WALK_PLAN = [(n, lambda s, m=m, a=a: getattr(s, m)(*a), c) for n, m, a, c in _WQ['walk_plan']]

def walk_phase(sender, seconds, check, *, stamp=None, on_action=None, recovery=None):
    result = _jl('{"seconds":0.0,"actions":0,"refused":false,"failure":null,"status":"DONE","log":[],"interruptions":[]}')
    rw = _w(result)
    ts = stamp or (lambda: None)
    elapsed = 0.0
    while elapsed < seconds and not (result['refused'] or result['failure']):
        for name, act, cost in WALK_PLAN:
            if elapsed >= seconds:
                break
            entry = {'t': ts(), 'action': name}
            if on_action:
                on_action(name)
            try:
                act(sender)
            except ForegroundLost as loss:
                lost_t = ts()
                if llt(result['interruptions'], WALK_MAX_INTERRUPTIONS):
                    if recovery:
                        back, failure, detail = gv(recovery.wait(check=check, limit_s=WALK_FOREGROUND_RETURN_S, stamp=stamp, phase='walk',
                            owner_input_at_loss=loss.owner_input_at_loss, injected_tick=sender._last_injected_tick), 'back failure event')
                    else:
                        detail = sender._foreground_pid()
                        waited = 0.0
                        failure = None
                        while not (back := sender._foreground_pid() == sender.pid) and waited < WALK_FOREGROUND_RETURN_S:
                            if (failure := check()):
                                break
                            sender._sleep(0.25)
                            waited += 0.25
                    if failure:
                        rw('failure', failure)
                        break
                    if back:
                        vapp(result, 'interruptions', {**detail, 'lost_t': lost_t, 'walk_action': name} if is_dict(detail)
                            else mkd('lost_t back_t action walk_action thief_pid', lost_t, ts(), 'natural', name, detail))
                        vapp(result, 'log', {**entry, 'interrupted': True})
                        continue
                rw('refused', True)
                vapp(result, 'log', {**entry, 'refused': True})
                break
            elapsed += cost
            result['actions'] += 1
            vapp(result, 'log', entry)
            if rw('failure', check()):
                break
    rw('seconds', r1(elapsed))
    if result['refused'] or result['failure']:
        rw('status', 'NOT_FOREGROUND' if result['refused'] else 'FAILED')
    return result

def after_walk_occluded(capture):
    return (ms := _frame_luma_check(capture)) is None or ms[0] < 2 * WORLD_BLACK_FLOOR_LUMA or ms[1] < 2 * WORLD_BLACK_FLOOR_SPREAD

def recover_after_walk_occlusion(sender, first, capture, health_check, settle):
    result = _jl('{"triggered":false,"attempts":0,"frames":[],"recovered":false}')
    if not first:
        return (result, False)
    rw = _w(result)
    captured = [first]
    failed = False
    if rw('triggered', after_walk_occluded(first)):
        first['label'] = 'after-walk-occluded-1'
        for attempt in range(1, 5):
            if health_check():
                failed = True
                break
            try:
                sender.key('S', 800)
                if health_check():
                    failed = True
                    break
                sender.mouse(600, 0)
            except ForegroundLost:
                rw('foreground_lost', True)
                break
            if health_check() or settle(0.5):
                failed = True
                break
            rw('attempts', attempt)
            if not (frame := capture(f'after-walk-recovery-{attempt}')):
                break
            frame['label'] = f'after-walk-occluded-{attempt + 1}'
            captured.append(frame)
            if not after_walk_occluded(frame):
                rw('recovered', True)
                break
        captured[-1]['label'] = 'after-walk'
    rw('frames', [{'label': r.get('label'), 'mean_luma': g2(r, 'image', 'mean_luma'), 'spread_luma': g2(r, 'image', 'spread_luma')}
        for r in captured])
    return (result, failed)

def stall_evidence(ctx, st, pid, since, *, sender=None):
    skse_dir = ini_p(ctx, 'SKSE')
    errors = []
    before = st._process_cpu_seconds(pid)
    time.sleep(10)
    after = st._process_cpu_seconds(pid)
    if (cpu := r2(after - before) if before is not None and after is not None else None) is None:
        errors.append(f'CPU sample unavailable for PID {pid}')
    sender = sender or InputSender(pid)
    sent = broken = False
    dump = skipped = None
    downs = sender.sent
    try:
        sender.guard()
        existing = st._thread_dump_files(ctx)
        sent_at = time.time()
        sender.chord(['LCtrl', 'LShift', 'F12'], 100)
        sent = True
    except ForegroundLost as exc:
        skipped = f'thread dump hotkey {"interrupted" if (broken := sender.sent > downs) else "skipped"}: {exc}'
    if sent or broken:
        deadline = time.monotonic() + DUMP_WAIT
        while dump is None:
            if (new := [p for p in st._thread_dump_files(ctx) - existing if fmtime(p) > sent_at]):
                dump = str(max(new, key=fmtime))
            elif time.monotonic() >= deadline:
                errors.append(f'no new Crash Logger thread dump within {DUMP_WAIT} seconds')
                break
            else:
                _nap(time.monotonic, time.sleep, deadline, 1)
    return mkd('cpu_seconds_in_10s thread_dump_sent thread_dump_interrupted thread_dumps thread_dump_skipped errors minidump skse_tail recent_logs',
        {str(pid): cpu} if cpu is not None else {}, sent, broken, [dump] if dump else [], skipped, errors,
        None if dump else st._write_minidump(ctx, pid), _fresh(skse_dir / 'skse64.log', since, rlines, [])[-4:],
        st._recent_skse_logs(skse_dir, since))

def _base_result():
    return mku(_jl('{"schema":"modops.worldqa.v5","status":"UNVERIFIED","crashed":false,"verified":false,"process_alive":false,"reason":null,'
        '"stage":"loading","evidence":{},"screenshots":[],"crash":null,"startup":{"status":"STARTUP_UNVERIFIED","reason":"NOT_REACHED"},'
        '"profile_restored":false,"game_closed":false,"ime":{"hwnd":null,"pid":null,"before":null,"after":null,"method":null,'
        '"status":"IME_UNVERIFIED","error":"NOT_LAUNCHED"}}'), 'cell mode', SCENARIO_CELL, COC_TOOL)

def await_go_skyrim_close(ctx, st, original_pids, launched_pid=None, *, clock=None, sleep=None, timeout_s=90.0, poll_s=0.5, managed=False):
    import modops
    clock = _ck(clock)
    sleep = _sl(sleep)
    orig = set(original_pids)
    known = {launched_pid} if launched_pid is not None else set()
    late_seen = set()
    errors = []
    polls = 0
    started = clock()
    deadline = started + max(0.0, timeout_s)
    while True:
        left = set(st.skyrim_pids()) - orig
        polls += 1
        if (new_late := left - known - late_seen):
            late_seen |= new_late
            try:
                modops.game_pid_observed(ctx, new_late)
            except modops.ModopsError as exc:
                errors.append('late PID budget violation: %s' % exc)
            if managed:
                errors.append('Unattributed Skyrim PID(s) left running: %s' % sorted(new_late))
            else:
                try:
                    st.stop_owned_skyrim(orig)
                except DRIVER_ERRORS as exc:
                    errors.append('late Skyrim cleanup: ' + _err(exc))
            left = set(st.skyrim_pids()) - orig
            polls += 1
        if not left or clock() >= deadline:
            break
        _nap(clock, sleep, deadline, poll_s)
    return mkd('game_closed remaining_pids late_game_pids polls wait_seconds errors', not left, sorted(left), sorted(late_seen), polls,
        r2(max(0.0, clock() - started)), errors)
MO2_OPEN = 'MO2 正在執行，這次沒有啟動遊戲。請關閉 MO2，再按「重試」。'

def mo2_running():
    if not_nt():
        return False
    from modops_stability import _toolhelp_processes
    return any((cfeq(exe, 'modorganizer.exe') for _, exe in _toolhelp_processes(strict=True).values()))

def _run(ctx, st, res, walk_seconds, idle_seconds, screenshots, run_dir, advisor=None, save_check=False, history_checkpoint=None,
    visual_checks=False, save_check_cycles=1, skip_ui_menus=False, c1=False, tour=None, menu_only=False, focus_only=0, leave_qa=lambda: None,
    new_game=None, unified=False, auto_repair=False):
    import modops, modops_combat_qa as combat_qa
    skyrim_running = modops.skyrim_running
    evidence = res["evidence"]
    sr = _w(res)
    se = _w(evidence)
    pdir = ctx.profile_dir
    spids = st.skyrim_pids
    skse_log = ini_p(ctx, 'SKSE/skse64.log')
    gate_reasons = []
    _m = time.monotonic
    _slp = time.sleep
    _tm = time.time

    def finish(reason, status=None, **extra):
        status = status or ("CRASH" if reason in CRASH_REASONS else "UNVERIFIED")
        if gate_reasons:  # visits ran after a failed gate: a crash outranks it, any other reason ranks below it
            if extra.get("crash"):
                reason = reason if status == "CRASH" else "NEW_CRASH_LOG"
                status = "CRASH"
            sr("secondary_reasons", uniq([*gt(res, "secondary_reasons"), gate_reasons.pop() if status == "CRASH" else reason]))
            if status != "CRASH":
                return True
        if _ns(res["startup"]):
            res["startup"]["reason"] = reason
        res.update(status=status, crashed=status == "CRASH", verified=status == "PASS", reason=reason, **extra)
        return True

    def stop_run(reason, status=None, **extra):
        finish(reason, status, **extra)
    try:
        orig_pids = spids()
    except DRIVER_ERRORS as exc:
        return stop_run("QA_DRIVER_UNVERIFIED", error=_err(exc))
    if orig_pids:
        return stop_run("SKYRIM_ALREADY_RUNNING")
    vram = combat_qa.VramMonitor()
    if visual_checks:
        vram.take_baseline()
    perf_running = managed = prepared = native_restored = visits_failed = gated = idle_loss_handled = False
    base_mtime = baseline["mtime"] + 0.0001 if (baseline := st.latest_crash(ctx)) else _tm()
    command = [str(m2(ctx, "ModOrganizer.exe")), "-p", ctx.profile, "moshortcut://:SKSE"]
    mo2 = owned_game = focus = ime_guard = native = budget = spid = watch = fg_on = signal = walk_action = exit_watch = ng = None
    vision_jobs = {}
    launched = sampled = 0.0
    phase = "launch"
    advised = float("-inf")
    advice_n = 0

    def since():
        return r1(_tm() - launched)

    def pid_alive():
        return spid in spids()

    def cpu_s():
        return st._process_cpu_seconds(spid)

    def win_hung():
        return owned_skyrim_window_hung(spid)

    def crash_now():
        return st.latest_crash(ctx, after=base_mtime)

    def _nr(cmd):
        return native.request(cmd, guard=ng)

    def _rpass():
        return _sp(res)

    def _ncrash():
        return _ns(res, "CRASH")

    def _cll():
        return _coc_log_lines(ctx, launched)

    def _fg_on():
        return __import__("modops_loggates").frame_generation_enabled(ctx, launched)

    def perf_request(cmd):
        return _try_or(lambda: _nr(cmd), None, (NativeQAError, OSError, ValueError, DesktopLeaseError, ForegroundLost),
            lambda exc: (push(evidence, "perf_errors", {"command": cmd, "error": str(exc)}), None)[1]) if native else None

    def _rec_budget():
        if budget and budget.skipped:
            se("native_session_budget", list(budget.skipped))

    def budget_skip(step, extra=0.0, **details):
        if not budget or budget.fits(step, extra):
            return False
        _rec_budget()
        if _rpass() or vno(res, "reason"):
            finish(NATIVE_SESSION_BUDGET, None, **details)
        return True

    def settle_vision():
        if not vision_jobs:
            return
        import modops_uiqa
        pool, deadline = gv(vision_jobs, 'pool deadline')

        def _sv(j):
            return settle_vision_jobs(j, deadline)
        try:
            vision_jobs["submit"]()
            for k, dst in (('camera', 'camera_qa'), ('combat', 'combat_vision')):
                upd_d(res, dst, _sv(vision_jobs[k]))
            if (mj := vision_jobs.pop("menu", None)):
                modops_uiqa.log_english_text("main_menu", sr("main_menu_qa", _sv({"main_menu": mj})["main_menu"]))
            for row, fut in vision_jobs.pop("menu_ui", ()):
                modops_uiqa.apply_ui_verdict(row, _sv({row["name"]: fut})[row["name"]])
            if (hj := vision_jobs.pop("health", None)):
                (health := res.setdefault("mod_health", {})).update(_sv(hj))
                second_look(health, bg_judge, pdir)
                for key, verdict in health.items():
                    modops_uiqa.log_english_text(key, verdict)
                mark_transient(health)
            if is_dict((u := res.get("ui_qa"))) and geq(u, "status", "DEFERRED"):
                modops_uiqa.finalize_ui_result(u, mcm_gating=gt1(vision_jobs, "mcm_gating"))
        finally:
            vision_jobs.clear()
            pool.shutdown(wait=False, cancel_futures=True)

    def vision_gate():
        if not gated:
            return
        import modops_uiqa
        prove()
        reason = None
        smoke_ro = ([mkd('name status reason', 'main_menu.' + str(i.get('part')), *gg(i, 'status reason'))
            for i in glist(gmap(res, 'main_menu_qa'), 'report_only') if _ns(i)]
            + [w for w in glist(gmap(res, 'ui_qa'), 'report_only') if _ns(w)])
        if smoke and smoke_ro:
            sr("smoke_ui_report_only", smoke_ro)
            print("[world] WARNING: report-only smoke UI verdicts: " + jc(('%s=%s' % (w['name'], w['status']) for w in smoke_ro)))
        ui = gmap(res, "ui_qa")
        if (any((_ns(r or {}) for r in (res.get("main_menu_qa"), g2(res, "camera_qa", modops_uiqa.CAMERA_GATING_GROUP))))
            or gnin(ui, "status", _QT124) or geq(ui, "phase", "menus") or gnin(gmap(res, "extra_actions"), "status", _QT124)):
            if (vision_mode := deterministic_vision_fallback(res, getattr(judge_frame, "keywords", {}).get("listing"), smoke=smoke)):
                res.update(vision_mode=vision_mode)
                print("[world] 畫面沒有經過判讀：沒有可用的 AI，這次只確認了量得到的項目")
            else:
                reason = "VISUAL_OR_ACTION_QA_UNVERIFIED"
        if (reason := reason or (None if smoke else combat_qa.world_gate(res))) and reason != res["reason"]:
            if _rpass():
                finish(reason, "UNVERIFIED")
            else:
                first, later = (res["reason"], reason) if _sp(res, "CRASH") else (reason, res["reason"])
                sr('reason secondary_reasons', first, uniq([*([] if later in first else [later]), *gt(res, 'secondary_reasons')]))

    def prove(part=""):
        if not smoke and (carried := _try_or(lambda: carry_proofs(pdir, modops.list_key(ctx), res, part), [], _E_OVTA)):
            print("[world] proven earlier with this list, in doubt today: " + jc(carried))

    def health_job(key, frame, context="world_hud"):
        if vision_jobs and og(frame, "path"):
            sdd(vision_jobs, "health")[key] = vision_jobs["sub"](modops_uiqa.mod_health_verdict, frame, context=context, judge=bg_judge, profile_dir=pdir)

    def mark(event):
        nonlocal signal
        signal = event
        push(evidence, "timeline", {"t": since(), "event": event})

    def check(current_pids=None):
        nonlocal fg_on
        require_desktop_lease("worldqa_observe")
        if spid:
            current_pids = spids() if current_pids is None else current_pids
            if ga(ctx, "_go_launch_budget"):
                try:
                    modops.game_pid_observed(ctx, current_pids - orig_pids)
                except modops.WerCloneObserved as exc:
                    sr("wer_clone", exc.records)
                    return finish("GAME_CRASH_WER_CLONE", wer_clone=exc.records, crash=crash_now())
            if spid not in current_pids:
                return finish("PROCESS_EXIT", crash=crash_now())
        if (dialog := st.skyrim_dll_dialog()):
            btxt = as_str(_te(st.skyrim_dll_dialog_text, ""))
            try:
                dlls = st._dialog_dlls(ctx, dialog, btxt)
            except TypeError:
                dlls = st._dialog_dlls(ctx, dialog)
            return finish("DLL_DIALOG", dlls=dlls, dialog=dialog, dialog_text=btxt)
        if (crash := crash_now()):
            return finish("NEW_CRASH_LOG", crash=crash)
        if spid:
            if (message_box := message_box_menu_evidence(ctx, launched)):
                if "in_game_message_box" not in evidence:
                    frame = _to(DRIVER_ERRORS, lambda exc: {"error": _err(exc)}, capture_window, spid, run_dir / "in-game-message-box.png")
                    upd_k(frame, "label t", "in-game-message-box", since())
                    vapp(res, "screenshots", frame)
                    se("in_game_message_box", {**message_box, "phase": phase, "screenshot": frame})
                return finish("IN_GAME_MESSAGE_BOX")
            main_hwnd = _skyrim_hwnd(spid)
            if (on := bool(main_hwnd and _foreground_pid() == spid and _foreground_hwnd() == main_hwnd)) != fg_on:
                fg_on = on
                entry = {"t": since(), "skyrim": on}
                if not on and callable((info_fn := ga(st, "_foreground_window_info"))) and is_dict((info := _t1(DRIVER_ERRORS, info_fn))):
                    entry["owner"] = pick_g(info, _QT23)
                push(evidence, "foreground", entry)
            if ime_guard:
                sr("ime", _try_or(lambda: ime_guard.ensure(hwnd=main_hwnd), None, _E_OVTA, lambda exc: {
                    **_jl('{"hwnd":null,"before":null,"after":null,"method":null,"status":"IME_UNVERIFIED"}'), 'pid': spid, 'error': _err(exc)}))
        return False

    def fail_if_live(reason, status=None):
        if not check():
            finish(reason, status)

    def retry_ime(ph):
        if not ime_guard or not spid or g2(res, "ime", "status") == "IME_CLOSED":
            return
        try:
            resp = win_hung()
            push(evidence, "ime_responsiveness", {**resp, "phase": ph, "t": since()})
            if _win_ok(resp):
                require_desktop_lease("worldqa_ime_retry")
                sr("ime", ime_guard.ensure(hwnd=_skyrim_hwnd(spid), retry=True, phase=ph))
        except _E_OVTA as exc:
            push(evidence, "ime_retry_errors", {"phase": ph, "error": _err(exc)})

    def sample(label):
        nonlocal sampled
        push(sdd(evidence, 'calibration'), 'samples',
            {**calibration_sample(ctx, st, spid, launched), 'label': label, 'advisor_in_flight': advisor.in_flight if advisor else None})
        sampled = _m()

    def record_coc():
        if geq((activity := gmap(evidence, "papyrus_activity")), "followup_source", "native_state"):
            activity["native_coc_commands_at_idle"] = coc_command_rows(ctx, launched)
        if g2((resend := gmap(evidence, "coc_resend")), "result", "status") != "SENT":
            return
        commands = coc_command_rows(ctx, launched)
        pressed = resend.get("command_at")
        idle_at = launched + sub2(evidence["timeline"], -1, "t")
        late = nx((r["line"] for r in commands if is_num(r["at"]) and is_num(pressed) and pressed + 1.5 < r["at"] <= idle_at))
        resend["coc_log_at_idle_end"] = mkd('checked commands idle_epoch late_line', True, commands, idle_at, late)
        if late:
            resend["late_command_line"] = late

    def finish_papyrus(no_foreground=False):
        require_desktop_lease("worldqa_result")
        decision = evaluate_world_calibration(res)
        upd_k(sdd(evidence, 'calibration'), "checks thresholds", decision["checks"], {k: globals()[v] for k, v in _jl(
            '{"arrival_mean_luma":"WORLD_MIN_LUMA","arrival_spread_luma":"WORLD_MIN_SPREAD","post_arrival_black_mean":"WORLD_BLACK_FLOOR_LUMA",'
            '"post_arrival_black_spread":"WORLD_BLACK_FLOOR_SPREAD","walk_raw_grid_delta":"WORLD_MIN_GRID_CHANGE",'
            '"walk_shape_correlation_max":"WORLD_MAX_WALK_SHAPE_CORR","idle_frame_raw_delta_min_exclusive":"WORLD_MIN_IDLE_FRAME_CHANGE",'
            '"idle_cpu_per_wall_s":"WORLD_MIN_IDLE_CPU_PER_WALL"}').items()})
        c0 = decision["status"]
        evidence["papyrus_activity"]["verified"] = c0 == "PASS"
        return (finish('FULL_QA_NOT_RUN_FOREGROUND_DENIED') if visual_checks else finish('WORLD_CHECK_FOREGROUND_ENTIRE_WALK', 'PASS_UNATTENDED')
            ) if no_foreground else finish(decision['reason'] if c0 != 'PASS' else "FULL_QA_ROWS_NOT_RUN", 'UNVERIFIED') if visual_checks and (
            c0 == 'PASS_UNATTENDED' or (c0 == 'PASS' and 'actions' not in res)) else finish(decision['reason'], c0)

    def wait(seconds, until=None, on_tick=None):
        nonlocal idle_loss_handled
        end = _m() + seconds
        while _m() < end:
            _nap(_m, _slp, end, CHECK_EVERY)
            if check():
                return True
            if phase == "idle" and focus:
                if focus.is_front():
                    idle_loss_handled = False
                elif not idle_loss_handled:
                    idle_loss_handled = True
                    if focus.wait(check=check, limit_s=WALK_FOREGROUND_RETURN_S, stamp=since, phase="idle")["failure"]:
                        return True
            if watch:
                watch.poll()
            if _m() - sampled >= SAMPLE_EVERY:
                sample("wait")
            advise()
            if until and until():
                break
            if on_tick:
                on_tick()
        return False

    def frame_state():
        return mkd('stage seconds_since_launch controller_signal walk_action', phase, since(), signal, walk_action)

    def shot(label, timeout=CAPTURE_TIMEOUT_S, max_w=VISION_MAX_W, max_b=VISION_MAX_B):
        if not screenshots or not spid:
            return
        started = _m()
        out = capture_window(spid, run_dir / (label + ".png"), timeout=timeout, max_width=max_w, max_bytes=max_b,
            advisor_path=run_dir / f's1-{label}.png' if advisor and advisor.accepting() else None)
        upd_k(out, "capture_s label t", r3(_m() - started), label, since())
        vapp(res, "screenshots", out)
        if advisor and "path" in out:
            advisor.submit(out["path"], frame_state(), media_path=out.get("advisor_path"))
        return out

    def advise():
        nonlocal advised, advice_n
        if not advisor or not advisor.running:
            return
        if (now := _m()) - advised >= ADVISOR_EVERY and advisor.wants_frame() and _foreground_pid() == spid:
            advised = now
            advice_n += 1
            out = capture_window(spid, run_dir / ('advisor-%03d.png' % advice_n), max_width=ADVISOR_MAX_WIDTH, max_bytes=ADVISOR_MAX_BYTES)
            advisor.submit(out["path"], frame_state(), scratch=True) if "path" in out else advisor.frame_failed(out["error"])
        if (request := advisor.claim_enter()):
            sent_before = sender.sent
            try:
                sender.key("Enter")
                advisor.confirm_action(request, "ENTER_SENT")
                push(evidence, "advisor_input", {"t": since(), "key": "Enter"})
            except ForegroundLost:
                broken = sender.sent > sent_before
                advisor.confirm_action(request, "ENTER_INTERRUPTED" if broken else "REFUSED_NOT_FOREGROUND")
                if broken:
                    push(evidence, "advisor_input", {"t": since(), "key": "Enter", "interrupted": True})

    def walk_check():
        if not (failure := check()):
            advise()
        return failure

    def _do_restore(exc_t=_EX2):
        return sr("qa_player_restore", _try_or(lambda: native.restore(alive=pid_alive), None, exc_t, _uerr))

    _awake = ExitStack()
    try:
        rp = subprocess.Popen is _REAL_POPEN
        nt_rp = os.name == "nt" and rp
        if nt_rp:
            se("display_wake", wake_display_if_standby())  # fake-clock tests patch Popen
        state = {}
        state["launched"] = time.time()
        launched = state["launched"]
        sampled = _m()
        se('launched_at launched_at_local', _dt_cls.fromtimestamp(launched, dt.timezone.utc).isoformat(),
            _dt_cls.fromtimestamp(launched).astimezone().isoformat())
        if callable((awake_fn := ga(st, "display_awake"))) and hasattr((cm := awake_fn()), "__enter__") and hasattr(cm, "__exit__"):
            se("display_awake", bool(_awake.enter_context(cm)))
        if callable((desk_fn := ga(st, "desktop_isolation_status"))) and is_dict((desk := desk_fn())):
            se("desktop", desk)
        managed = require_desktop_lease("worldqa_launch") is not None
        if nt_rp:
            se("caps_lock_cleared", clear_caps_lock())
        modops.game_launch_claim(ctx)
        if mo2_running():
            return stop_run("MO2_ALREADY_RUNNING", error=MO2_OPEN)
        mo2 = subprocess.Popen(command, cwd=ctx.mo2, env=game_launch_env() | {"DBW_QA": "1",
            **({"DBW_QA_S": vs(tour, "session_s")} if tour else {})})  # MO2/skse64_loader inherit env
        if callable((dg := ga(st, "mo2_dialog_guard"))) and hasattr((cm := dg(mo2)), "__enter__"):
            _awake.enter_context(cm)
        deadline = _m() + 90
        if managed:
            owned_game = st.ManagedSkyrimProcess(mo2, ctx.game)
            while _m() < deadline:
                require_desktop_lease("worldqa_wait_for_game")
                owned_game.observe((current := spids() - orig_pids))
                if current:
                    if current != {owned_game.pid}:
                        se("recovery_required_pids", sorted(current - {owned_game.pid}))
                        return stop_run("SKYRIM_OWNERSHIP_UNVERIFIED")
                    break
                _slp(0.25)
            owned = [owned_game.pid] if owned_game.pid else []
        else:
            while _m() < deadline and not skyrim_running():
                _slp(2)
            owned = sorted(spids() - orig_pids) if skyrim_running() else []
        if not owned:
            return stop_run("GAME_NOT_LAUNCHED", crash=crash_now())
        modops.game_pid_observed(ctx, owned)
        if not (spid := owned[0]):
            return stop_run("QA_DRIVER_UNVERIFIED", error="no new SkyrimSE.exe PID after launch")
        if nt_rp:
            exit_watch = _tc(ExitWatch, spid)

        def _nat():
            nonlocal native
            native = native or NativeQAControl(ctx, spid, launched_at=launched)
        mark("skyrim_started")
        from modops_ime import GameImeGuard
        ime_guard = GameImeGuard(spid)
        if nlist(ga((focus := st.FocusRecovery(spid)), 'events')):
            focus = None
        sr("ime", dict(ime_guard.last))
        watch = SignalWatch(ctx, launched)
        raw_sender = InputSender(spid)
        import modops_refocus
        sender = ui_sender = modops_refocus.RefocusSender(raw_sender, modops_refocus.make_refocus(spid, st, sender=raw_sender,
            events=sr("focus_events", [])))
        ng = _native_poll_guard(ui_sender.guard)
        phase = "main_menu_wait"
        loaded = False
        menu_end = _m() + st.MENU_TIMEOUT
        initial_menu_frame, menu_settled = None, False
        menu_signal = sr("main_menu_signal", {"status": "NOT_SEEN"})
        ui_cap = lambda label, *, max_w=VISION_MAX_W, max_b=VISION_MAX_B: capture_window(
            spid, run_dir / f'{label}.png', timeout=3, max_width=max_w, max_bytes=max_b)

        def capture_menu():
            nonlocal initial_menu_frame, menu_settled
            if not visual_checks or initial_menu_frame:
                return
            frame = main_menu_frame_when_rendered(_cll(),
                lambda: {**capture_window(spid, run_dir / "ui-main-menu.png", timeout=3, max_width=1280, max_bytes=3_000_000),
                    "label": "ui-main-menu", "t": since()}, settle_s=0.0 if menu_settled else MAIN_MENU_SETTLE_S)
            if not frame:
                return
            menu_settled = True
            if og(frame, "path"):
                vapp(res, "screenshots", frame)
                initial_menu_frame = frame
                upd_k(menu_signal, "status settle_s t", "RENDERED_MENU_EVENT_THEN_SETTLE", MAIN_MENU_SETTLE_S, since())
            else:
                upd_k(menu_signal, "status last_error attempts", "CAPTURE_RETRYING", frame.get("error") if is_dict(frame) else "no_path",
                    g0(menu_signal, "attempts") + 1)

        def _stall_check():
            if hasattr(st, "_skse_pre_menu_stall"):
                try:
                    return st._skse_pre_menu_stall(ctx, launched)
                except TypeError:
                    pass
            return fmtime(skse_log) >= launched and st._data_loaded_stall(rtext(skse_log))
        step, every, tick = _QT22 if visual_checks else _QT21
        menu_wait_started = last_skse_change = _m()
        last_skse_mtime = None
        while _m() < menu_end:
            _slp(step)
            tick += 1
            capture_menu()
            if tick % every:
                continue
            if check():
                return
            watch.poll()
            advise()
            if st._data_loaded(ctx, launched):
                loaded = True
                break
            if (now_m := _m()) - menu_wait_started >= 60.0:
                if (skse_m := file_mtime(skse_log)) != last_skse_mtime:
                    last_skse_mtime = skse_m
                    last_skse_change = now_m
                if now_m - last_skse_change >= 60.0 and (early_k := st._try(_stall_check, None, OSError)) and _early_menu_stall_actionable(ctx, early_k):
                    return stop_run("KDATALOADED_STALL", stall=early_k, keys_sent=sender.sent, crash=crash_now())
        if not loaded and (k := st._try(_stall_check, None, OSError)):
            return stop_run("KDATALOADED_STALL", stall=k, keys_sent=sender.sent, crash=crash_now())
        if not loaded:
            return stop_run("MAIN_MENU_TIMEOUT", stall=stall_evidence(ctx, st, spid, launched), crash=crash_now())
        se("data_loaded", True)
        mark("data_loaded")
        if visual_checks and not initial_menu_frame:
            until = _m() + MAIN_MENU_SIGNAL_WAIT_S
            while not initial_menu_frame and _m() < until:
                capture_menu()
                if not initial_menu_frame:
                    _slp(0.1)
            if not initial_menu_frame:
                menu_signal["status"] = "MAIN_MENU_SIGNAL_MISSING"
        upd_d(evidence, "coc_on_load", (coc := coc_plugin_evidence(ctx, launched)))
        if nv(coc, "loaded"):
            sr("process_alive", True)
            return stop_run("COC_PLUGIN_NOT_LOADED")
        mark("coc_plugin_loaded")
        phase = "menu_settle"
        if wait(st.MENU_SETTLE):
            return
        sample("menu")
        mark("menu_settled")
        if menu_only:
            return stop_run("MENU_REACHED")
        retry_ime("menu_settled")
        sr("startup stage", mkd('status reason pid data_loaded settle_seconds', "PASS", "STARTUP_PASS", spid, True, st.MENU_SETTLE), "world")
        if advisor:
            advisor.start()
        phase = "world_wait"
        if (smoke := is_int((prof_size := ga(ctx, "_size_selected"))) and prof_size == SMOKE):
            se("profile_size", prof_size)
        activity = None
        act_check = float("-inf")

        def world_activity():
            nonlocal activity, act_check, native
            if activity:
                return True
            if _m() - act_check >= 1:
                act_check = _m()
                manual_at = resend.get("command_at") if g2((resend := gmap(evidence, "coc_resend")), "result", "status") == "SENT" else None
                if not (observed := papyrus_activity_signal(ctx, launched, coc_at=manual_at)) and manual_at is None:
                    if (observed := papyrus_activity_signal(ctx, launched, include_coc_second=True)):
                        _nat()
                        try:
                            reply = native.request("state", timeout=1.0)
                        except _EX2:
                            return False
                        if not qa_native_world_observed(reply, spid):
                            return False
                        observed["native_state"] = reply
                if not observed and manual_at is None and smoke:
                    _nat()
                    observed = _smoke_papyrus_followup(ctx, launched, lambda: native.request("state", timeout=1.0, guard=ng), sender.guard, spid)
                activity = observed
            return bool(activity)
        menu_start = _m()
        menu_papyrus = _papyrus_marker(ctx, launched)
        menu_cpu = cpu_s() if WORLD_TIMEOUT >= MENU_STALL_SAMPLE_EVERY else None
        next_menu = MENU_STALL_SAMPLE_EVERY
        resend_decided = False
        blocked_why = None

        def menu_tick():
            nonlocal menu_cpu, next_menu, resend_decided, blocked_why
            if (elapsed := _m() - menu_start) < next_menu:
                return
            row = menu_stall_sample(ctx, st, spid, launched, menu_papyrus, run_dir, elapsed, menu_cpu)
            row["t"] = since()
            menu_cpu = row["cpu_s"]
            next_menu += MENU_STALL_SAMPLE_EVERY
            push(evidence, "menu_stall_samples", row)
            if not resend_decided and elapsed >= MENU_COC_RESEND_AT:
                if coc_command_failure(ctx, launched) is None:
                    row["resend_deferred"] = "QA_COC_STILL_ARMED"
                    return
                if any(("event=QA_COMMAND_SET" in ln or "event=COC_SUBMITTED" in ln for ln in _cll())):
                    resend_decided, blocked_why = _QT145
                    return
                resend_decided = True
                if veq(row, "screen_state", "MAIN_MENU"):
                    outcome = resend_coc_from_menu(sender, menu_frame=row["screenshot"], capture=lambda lbl: ui_cap(lbl, max_w=640, max_b=1_000_000))
                    se("coc_resend", mkd('t finished_at reason result', row["t"], since(), "STILL_AT_MENU after 120 s", outcome))
                    if _sp(outcome, "SENT"):
                        evidence["coc_resend"]["command_at"] = outcome["command_at"]
                    else:
                        blocked_why = outcome.get("reason", "MAIN_MENU_NOT_PROVEN")
                else:
                    row["resend_skipped"] = row["screen_state"]
        if wait(WORLD_TIMEOUT, lambda: watch.done or world_activity() or bool(blocked_why), menu_tick):
            return
        if blocked_why:
            se("menu_stall_final", {"t": since(), "screen_state": "MAIN_MENU", "reason": blocked_why})
            return stop_run(blocked_why)
        if (failure_line := None if (watch.done or activity) else coc_command_failure(ctx, launched)):
            evidence["coc_on_load"]["failure_line"] = failure_line
            sr("process_alive", True)
            return stop_run("COC_COMMAND_NOT_DELIVERED")
        if not (watch.done or activity or watch.poll()):
            window = win_hung()
            frame = vget(rows, -1, "screenshot") if (rows := glist(evidence, "menu_stall_samples")) else None
            stage = classify_menu_stall(ctx, launched, menu_papyrus, window, frame)
            visual = menu_stall_visual_proof(frame)
            se("menu_stall_final", mkd('t screen_state menu_visual window', since(), stage, visual, window))
            return stop_run("MAIN_MENU_NEWS_BLOCKING" if stage == "MAIN_MENU" and visual["overlay_blocking"]
                else _jl('{"MENU_HUNG":"MENU_HUNG","LOADING_SCREEN":"LOADING_STALL","MAIN_MENU":"MAIN_MENU_STALL"}').get(stage, "WORLD_TIMEOUT"),
                crash=crash_now())
        act_mode = bool(activity) and not watch.done
        se("world_signal", "papyrus_activity" if act_mode else "papyrus VM freezing/thawing")
        if act_mode:
            se("papyrus_activity", activity)
            evidence["coc_on_load"]["command_at"] = coc_command_time(ctx, launched)
            sr("signal", "papyrus_activity")
        mark("world_signal")
        sample("signal")
        phase = "world_settle"
        cpu_before = cpu_s() if act_mode else None
        if wait(WORLD_SETTLE):
            return
        if act_mode:
            cpu_after = cpu_s()
            upd_k(evidence["papyrus_activity"], "cpu_before cpu_after", cpu_before, cpu_after)
            if cpu_before is None or cpu_after is None or cpu_after <= cpu_before or not pid_alive():
                return stop_run("WORLD_ACTIVITY_CPU_NOT_ADVANCING")
            if not focus or not focus.is_front():
                recovery = (focus.wait(check=check, limit_s=WALK_FOREGROUND_RETURN_S, stamp=since, phase="prewalk",
                    injected_tick=sender._last_injected_tick) if focus
                    else _jl('{"back":false,"failure":null,"event":{"action":"refused","reason":"NO_FOCUS_CONTROLLER"}}'))
                se("foreground_attempt", {"focused": recovery["back"], "event": recovery["event"]})
                if recovery["failure"]:
                    return
                if nv(recovery, "back"):
                    sr("walk", _jl('{"seconds":0.0,"actions":0,"refused":true,"status":"NOT_FOREGROUND","log":[]}'))
                    se("walk_skipped", "owner window retained focus")
                    phase = "idle"
                    if wait(idle_seconds) or check():
                        return
                    sample("final")
                    mark("idle_end")
                    record_coc()
                    sr("process_alive", True)
                    finish_papyrus(True)
                    return
        arrival = shot("arrival", ARRIVAL_CAPTURE_TIMEOUT_S)
        retry_ime("arrival")
        protected_capture = (lambda lbl: shot(lbl, ARRIVAL_CAPTURE_TIMEOUT_S)) if screenshots else (lambda lbl: ui_cap(lbl))
        arrival = arrival or protected_capture("arrival-protection")
        if rp and not _save_check_world_frame(arrival):
            arrival, stopped = _await_arrival_world_frame(arrival, ui_cap, wait)
            if stopped:
                return
            if _save_check_world_frame(arrival) and screenshots and _save_check_world_frame((fresh := shot("arrival", ARRIVAL_CAPTURE_TIMEOUT_S))):
                arrival = fresh
        _nat()
        prepared = True
        if _ns(sr("qa_player_protection", protect_qa_player(ui_sender, arrival, protected_capture, native=native)), "SENT"):
            return fail_if_live("QA_PLAYER_PROTECTION_UNVERIFIED")
        if focus_only:
            sr("focus_qa", focus_qa(native, spid, st, check, focus_only))
            return stop_run(sub2(res, "focus_qa", "reason"))
        from modops_worldqa_startup import await_action_startup_quiet
        last_invalid = {}

        def ready_for_action_qa(reply):
            if not is_dict(reply):
                return False
            if not (ok := (qa_native_ready(reply) and _all_is(reply,
                'control_map_present movement_controls_enabled jump_input_enabled sprint_input_enabled stamina_valid ?first_person ?third_person')
                and vne(reply, 'first_person', reply['third_person']))):
                last_invalid.clear()
                last_invalid.update(pick_g(reply, _QT20))
            return ok

        def _dismiss_startup_menu(n):
            try:
                protected_capture('startup-message-box-%s' % n)
            except ForegroundLost:
                raise
            except Exception:
                pass
            ui_sender.guard()
            ui_sender.key("Enter")
        phase = "action_startup_quiet"
        sr("action_startup_quiet", await_action_startup_quiet(
            read_log_stamp=lambda: (m[1], m[0]) if (m := _papyrus_marker(ctx, launched)) else None,
            probe_state=lambda: _nr("state"), valid_state=ready_for_action_qa, guard=ui_sender.guard,
            health_check=check, passive_focus_return_s=6.0, min_settle_s=4.0, quiet_s=2.0,
            recover_combat=lambda: _nr("combat_quiet"), recover_menu=_dismiss_startup_menu))
        if last_invalid:
            res["action_startup_quiet"]["last_invalid_state"] = dict(last_invalid)
        if _ns(res["action_startup_quiet"]):
            return fail_if_live("ACTION_STARTUP_NOT_QUIET")
        phase = "actions"
        log_baseline = action_log_baseline(ctx)
        if (baseline_errors := {k: v for k, v in log_baseline.items() if is_dict(v)}):
            se("action_log_baseline_errors", baseline_errors)
        mark("actions_start")
        actions = (_jl('{"status":"SKIPPED","reason":"C1_MODE","groups":[]}') if (c1 or tour) and not unified
            else run_action_qa(ui_sender, native, ui_cap, check, pid_alive, win_hung,
                lambda: action_runtime_logs(ctx, launched, log_baseline),
                health_and_process=lambda: (check(spids()), _skyrim_pid_alive(spid, spids)),
                defer_equipment_restore=visual_checks, place_spot=True, pin_camera=True))
        sr("actions", actions)
        mark("actions_end")
        if actions["status"] not in ("PASS", "SKIPPED"):
            return fail_if_live("ACTION_QA_" + actions["reason"])
        if visual_checks:
            import concurrent.futures, modops_actions_extra, modops_models, modops_uiqa, modops_vision
            from modops_uiqa import camera_group_verdict, ui_verdict
            container = []

            def extra_cap(label):
                frame = ui_cap(label)
                if label == "action-activate":  # the container menu stays open for a second frame
                    _slp(SAME_SCENE_GAP_S)
                    container[:] = [("action-activate", frame), ("action-activate-2", ui_cap(label + "-2"))]
                return frame
            sr("extra_actions", modops_actions_extra.run_extra(ui_sender, native, capture=extra_cap, health_check=check, window_state=win_hung))
            if vok(res, "reason") or check():
                return
            sr("face_discoloration_fix", combat_qa.face_fix_check(pdir))
            tune_hz = g2(read_json_or(pf(ctx, "modops-tune.json"), {}), "hardware", "refresh_hz")
            combat_dwm_hz = []
            dwm_probe = _fnum(tune_hz) and tune_hz >= 90
            if smoke:
                sr("combat_qa", _jl('{"status":"SKIPPED_SMOKE","reason":"SMOKE_PROFILE"}'))
            else:
                phase = "combat_qa"
                mark("combat_start")
                if dwm_probe: combat_dwm_hz.append(dwm_flush_hz())
                perf_request("perf_start")
                perf_running = True
                vram.start()
                @contextlib.contextmanager
                def pause_perf():
                    nonlocal perf_running
                    if not perf_running:
                        yield
                        return
                    perf_request("perf_stop")
                    perf_running = False
                    body_err = None
                    try: yield
                    except BaseException as exc:
                        body_err = exc
                        raise
                    finally:  # the native sampler drops the first 0.4 s after a resume
                        try: perf_request("perf_start")
                        except Exception:
                            if body_err is None: raise
                        finally: perf_running = True
                def combat_cap(label):
                    with pause_perf(): return ui_cap(label)
                sr("combat_qa", combat_qa.run_combat(ui_sender, native, capture=combat_cap, health_check=check, window_state=win_hung, perf_pause=pause_perf))
                perf_running = False
                mark("combat_end")
                if vok(res, "reason") or check():
                    return
                perf_request("perf_stop")
                if dwm_probe: combat_dwm_hz.append(dwm_flush_hz())
                evidence["world_run_s_at_combat_end"] = r1(since())
                if since() > AUTOSAVE_TIMER_WARN_S:
                    se("autosave_timer_warning", "world ran past %d s before the walk" % AUTOSAVE_TIMER_WARN_S)
            judge_frame = _part(modops_vision.judge, listing=modops_models.detect(profile_dir=pdir))
            cam_groups = {g.get("name"): g for g in gl(actions, "groups")}
            bg_sem = Semaphore(5)

            def bg_judge(*a, **kw):
                with bg_sem:
                    return judge_frame(*a, **kw)
            smoke_menu_report_only = ("language",) if smoke or getattr(ctx, "lang", "zh") == "en" else ()  # en: an English menu is the goal
            smoke_ui_flags = {"language_gating": not smoke_menu_report_only, "mcm_gating": not smoke}
            vision_pool = concurrent.futures.ThreadPoolExecutor(max_workers=6, thread_name_prefix="vision-judge")
            coc_lines = _cll()
            session_end = native_session_deadline(coc_lines, launched)
            budget = NativeSessionBudget(native_session_end(coc_lines, launched))
            menus_deadline = budget.deadline_before(*MENUS_LATER_STEPS)
            se("native_session_deadline_t native_session_end_t native_menus_deadline_t",
                r1(session_end - launched), r1(budget.end - launched), r1(menus_deadline - launched))
            session_end += VISION_RESULT_TIMEOUT_S  # the game is closed by then: a slow judge costs no session time
            camera_jobs = {}
            combat_jobs = {}
            menu_vision_queue = []
            menu_jobs = []
            ui_base = mkd('capture profile_dir health_check judge', ui_cap, pdir, check, judge_frame)
            tleft = lambda: session_end - _tm()

            def submit(fn, *a, **kw):
                return vision_pool.submit(before_native_deadline, session_end, _part(fn, *a, **kw))

            def submit_menu(row, frame, extra, name, ro):
                ap(menu_jobs, row, vision_pool.submit(modops_uiqa._recheck_verdict, frame, extra,
                    lambda f: ui_verdict(f, name, judge=bg_judge, profile_dir=pdir, report_only=ro), time_left=tleft,
                    deadline_reason='JUDGE_UI_BUDGET_EXCEEDED', first_key='first_verdict', distinct_extra=True, null_model=True,
                    next_page=row.get('next_page_screenshot'), report_only=ro))

            def submit_pending_vision():
                if "vision_jobs_submitted" in evidence:
                    return
                cg = modops_uiqa.CAMERA_GATING_GROUP
                vision_jobs["menu"] = submit(ui_verdict, initial_menu_frame, "main_menu", judge=bg_judge, profile_dir=pdir, report_only=smoke_menu_report_only)
                for item in menu_vision_queue:
                    submit_menu(*item)
                combat_res = gad(res, "combat_qa")
                combat_jobs.update({"tpose-" + lbl: submit(combat_qa.judge_tpose, paths, bg_judge, pdir, lbl) for lbl,
                    paths in combat_qa.tpose_frames(combat_res.get("frames")).items()})
                camera_jobs.update({lbl: vision_pool.submit(camera_group_verdict, gor(cam_groups, lbl, {}), judge=bg_judge, profile_dir=pdir,
                    gating=lbl == cg, time_left=tleft) for lbl in sk(CAMERA_JUDGED_GROUPS, lambda l: l != cg)})
                for i in glist(combat_res, "faces"):
                    s_ = i["subject"]
                    combat_jobs["face-" + s_] = submit(judge_face_frames, i.get("paths") or i["path"], bg_judge, pdir)
                    combat_jobs["facedetail-" + s_] = submit(combat_qa.judge_face_detail, i["path"], bg_judge, pdir)
                for key, frame in container:
                    health_job(key, frame, "container_loot_hover")
                for i in ({"path": g2(gmap(cam_groups, "third_person"), "screenshot", "path")}, *(f for f in gseq(combat_res, "frames") if veq(f, "label", "midswing"))):
                    health_job("text-" + pstem(i["path"] or ""), i, "play_text")
                se("vision_jobs_submitted", len(camera_jobs) + len(combat_jobs) + len(menu_jobs) + 1)
            upd_k(vision_jobs, "pool deadline camera combat menu menu_ui mcm_gating submit sub", vision_pool, session_end,
                camera_jobs, combat_jobs, None, menu_jobs, not smoke, submit_pending_vision, submit)
            sr("ui_qa", {"status": "SKIPPED_DIAGNOSTIC"} if skip_ui_menus else modops_uiqa.run_ui_checks(ui_sender, native,
                phase="menus", deadline_s=menus_deadline - budget.clock(), deferred_checks=menu_vision_queue, **ui_base, **smoke_ui_flags))
            if "CLOSE_UNVERIFIED" in vget(res, "ui_qa", "reason", ""):
                return fail_if_live("UI_MENU_CLOSE_UNVERIFIED")
        if visual_checks or _sp(actions, "SKIPPED"):
            try:
                sr("qa_equipment_restore", {"status": "VERIFIED", "state": native.await_state(_nr("equipment_restore"),
                    lambda s: _all_is(s, "ok equipment_restored"), guard=ng)})
            except _EX2 as exc:
                sr("qa_equipment_restore", _uerr(exc))
                if check():
                    return
                if (expired := getattr(native, "session_expiry_restore", lambda: None)()):
                    res["qa_equipment_restore"]["native_session_expired"] = expired
                    return stop_run("QA_NATIVE_SESSION_EXPIRED")
                return stop_run("QA_PLAYER_RESTORE_UNVERIFIED")
        if budget_skip("walk_perf", native_step_cost_s("idle")):
            return
        mark("walk_start")
        state["phase"] = "walk"
        phase = "walk"
        if visual_checks and not smoke and gt_d(res, "combat_qa") and vget(res, "combat_qa", "groups"):
            if prepare_walk_perf(tune_hz, combat_dwm_hz, perf_request=perf_request, sender=sender, wait=wait, budget=budget, evidence=evidence):
                return
            if PERF_RESUME_SETTLE_S > 0:
                _slp(PERF_RESUME_SETTLE_S * (3 if rp else 1))
            perf_request("perf_start")
            perf_running = True

        def _set_wa(n):
            nonlocal walk_action
            walk_action = n
        walk = walk_phase(sender, walk_seconds, walk_check, stamp=since, on_action=_set_wa, recovery=focus)
        walk_action = None
        mark("walk_end")
        if perf_running:
            seen = combat_qa.native_perf(perf_request("perf_sample")) or {}
            if (extra := min(PERF_EXTENSION_MAX_S, combat_qa.PERF_MIN_SECONDS + 2 - gnum(seen, "seconds"))) > 0:
                se("perf_extension_s", r1(extra))
                spent = 0.0
                while spent < extra:
                    if budget and not budget.fits("perf_yaw", native_step_cost_s("walk_post") + native_step_cost_s("idle")):
                        se("perf_extension_cut_s native_session_budget", r1(spent), list(budget.skipped))
                        break
                    perf_request("yaw_step")
                    if wait((step_s := min(2.0, extra - spent))):
                        return
                    spent += step_s
            perf_final = perf_request("perf_stop")
            perf_running = False
            vram.stop()
            fg = _fg_on()
            sr("perf", combat_qa.evaluate_perf(combat_qa.native_perf(perf_final), vram, active=seen or None, frame_generation=fg,
                vram_total_mib=_tc(lambda: gor(__import__("modops_hardware").select_primary_gpu(
                    __import__("modops_hardware").probe_dxgi_adapters()), "vram_bytes", 0) >> 20)))
            if (vista := run_vista_perf(perf_request, wait, budget, fg, night=lambda: health_job("night", shot("night"), "night_world_hud"))) is None:
                return
            combat_qa.merge_vista(res["perf"], vista)
            mark("perf_end")
        if vision_jobs:
            vision_jobs["submit"]()
        res["walk"] = {k: walk[k] for k in _QT18}
        if walk["failure"]:
            return
        if screenshots:
            recovery, recovery_failed = recover_after_walk_occlusion(sender, shot("after-walk"), shot, walk_check, wait)
            res["walk"]["occlusion_recovery"] = recovery
            if recovery.get("foreground_lost"):
                upd_k(res["walk"], "refused status", True, "NOT_FOREGROUND")
            if recovery_failed:
                return

        def labelled(label):
            return nx((s for s in reversed(res['screenshots']) if geq(s, 'label', label) and s.get('path')))
        health_job("after-walk", labelled("after-walk"))
        mark("idle_start")
        sample("idle_start")
        phase = "idle"
        if wait(idle_seconds):
            return
        final_world_frame = shot("final")
        final_sender_sent = sender.sent
        health_job("final", final_world_frame)
        sample("final")
        mark("idle_end")
        record_coc()
        if act_mode:
            sdd(evidence, 'calibration')["window"] = win_hung()
        if (crash := crash_now()) or not pid_alive():
            return stop_run("NEW_CRASH_LOG", crash=crash) if crash else stop_run("PROCESS_EXIT")
        sr("process_alive", True)
        if act_mode:
            finish_papyrus()
        elif walk["refused"]:
            finish("NOT_FOREGROUND", error="the walk was skipped: the foreground window was not Skyrim")
        else:
            finish("ALIVE" if WORLD_SIGNAL_CALIBRATED else "WORLD_UNCALIBRATED", "PASS" if WORLD_SIGNAL_CALIBRATED else None)
        sc = mkd('sender capture wait sample alive crash_probe finish mark latest_crash', sender, shot, wait,
            lambda: native_world_sample(native), pid_alive, lambda: (crash_now() or {}).get("log"), finish, mark, crash_now)
        if save_check and _rpass() and budget_skip("save_check"):
            sr("save_check", {**gmap(res, "save_check"), "status": "UNVERIFIED", "reason": NATIVE_SESSION_BUDGET})
        if save_check and res["status"] == "PASS":
            phase, res["stage"], load_sample_n = _QT148

            def loading_sample():
                nonlocal load_sample_n
                load_sample_n += 1
                return ui_cap(f"save-check-loading-{load_sample_n:02d}", max_w=640, max_b=1_000_000)

            def read_save_check_state():
                return save_native_state_with_focus_recovery(sender, native, focus, check, since)

            def read_pre_save_state():
                fighting = lambda s: isinstance(s, dict) and s.get("in_combat") is True
                def quiet_combat(first):
                    quiet = res["save_check_combat_quiet"] = {"before": first}
                    try: quiet["reply"] = native.request("combat_quiet", guard=_native_poll_guard(ui_sender.guard))
                    except (NativeQAError, OSError, ValueError) as exc:
                        quiet["error"] = str(exc)
                        return first
                    for _ in range(3):
                        time.sleep(1.0)
                        if not fighting((after := read_save_check_state())): break
                    quiet["after_in_combat"] = after.get("in_combat") if isinstance(after, dict) else None
                    return after
                quieted = fighting(first := read_save_check_state())
                after = quiet_combat(first) if quieted else first
                if quieted and after is first: return first
                if isinstance(after, dict) and after.get("equipment_restored") is not True:
                    eq = res["save_check_equipment_restore"] = {"before_drawn": after.get("weapon_drawn")}
                    try:
                        fg = _native_poll_guard(ui_sender.guard)
                        after = eq["state"] = native.await_state(native.request("equipment_restore", guard=fg),
                                lambda s: s.get("ok") is True and s.get("equipment_restored") is True, guard=fg)
                    except (NativeQAError, OSError, ValueError) as exc:
                        eq.setdefault("error", str(exc))
                        after = read_save_check_state()
                return quiet_combat(after) if fighting(after) and not quieted else after
            checks = (evidence.get("calibration") or {}).get("checks") or {}
            closed_world_reference = mkd('source pid frame sent_at_checkpoint world_qa_passed walk_checks native_world',
                "world_qa_final", spid, final_world_frame, final_sender_sent, _rpass(),
                {k: gmap(checks, k).get("passed") for k in CONSOLE_REQUIRED_WALK_CHECKS},
                lambda: bool(_try_or(lambda: qa_native_world_observed(read_save_check_state(), spid), False, _EX1)))

            def one_save_check(cycle_no=1):
                if cycle_no > 1 and budget and not budget.fits("save_check", CAPTURE_TIMEOUT_S):
                    return _unverified(NATIVE_SESSION_BUDGET, timings={})
                ref = (closed_world_reference if cycle_no == 1
                    else {**closed_world_reference, "frame": shot('save-check-cycle-%s-world' % cycle_no), "sent_at_checkpoint": sender.sent})
                ckpt = history_checkpoint if cycle_no == 1 else ({} if history_checkpoint is not None else None)
                outcome = run_save_load_check(ctx, sender, spid, health_check=check, process_alive=pid_alive, window_state=win_hung,
                    capture=shot, cpu_seconds=cpu_s, load_frame=loading_sample, closed_world_reference=ref, run_dir=run_dir, launched_at=launched,
                    pre_save_state=read_pre_save_state, pre_save_restored=False, post_load_state=read_save_check_state, history_checkpoint=ckpt,
                    second_attempt_fits=None if not budget else (lambda: budget.fits("save_check")))
                if save_check_cycles > 1 and history_checkpoint is not None and ckpt:
                    if ckpt is not history_checkpoint:
                        history_checkpoint.clear()
                        history_checkpoint.update(ckpt)
                    sr("save_check_history_command", g2(outcome, "commands", "save") or {})
                return outcome
            outcome, cycle_records = run_save_check_cycles(one_save_check, save_check_cycles)
            if save_check_cycles > 1:
                sr("save_check_cycles", cycle_records)
            sr("save_check", outcome)
            if _ns(outcome) and _ncrash():
                if veq(outcome, "reason", NATIVE_SESSION_BUDGET):
                    _rec_budget()
                    finish(NATIVE_SESSION_BUDGET)
                else:
                    finish("SAVE_CHECK_" + outcome["reason"])
        if c1 and _rpass():
            import modops_c1
            phase = "c1"
            if run_c1_stage(res, evidence, cfg=modops_c1.load_config(), fg=_fg_on(),
                perf_request=perf_request, budget=budget, native=native if unified else None, **sc):
                return
            if gt_d(res, "c1") and not vget(res, "c1", "fg") and _fg_on():
                res["c1"]["fg"] = True
        if tour and vin(res, "status", _QT14):
            phase = "tour"
            if __import__("modops_tour").run_stage(tour, native=native, view=ui_cap, stability=st, **sc):
                return check()
        if visual_checks and _rpass() and gt_d(res, "ui_qa") and vget(res, "ui_qa", "phase") == "menus":
            if budget_skip("mcm_min", native_step_cost_s("visits") + native_step_cost_s("menu_close")):
                sr("mcm_skipped", _unverified(NATIVE_SESSION_BUDGET))
            else:
                state["phase"] = "mcm_ui"
                phase = "mcm_ui"
                mcm_ui = modops_uiqa.run_ui_checks(ui_sender, native, phase="mcm",
                    deadline_s=budget.deadline_before("visits", "menu_close") - budget.clock(),
                    deferred_checks=(mcm_queue := []), again=[row["name"] for row, fut in menu_jobs
                    if vin(row, "name", (*modops_uiqa.DIRECT, "crafting")) and fut.done() and not fut.exception() and _ns(fut.result())],
                    **ui_base, **smoke_ui_flags)
                for item in mcm_queue:
                    submit_menu(*item)
                sr("ui_qa", modops_uiqa.merge_ui_results(res["ui_qa"], mcm_ui))
                if "CLOSE_UNVERIFIED" in gs(mcm_ui, "reason"):
                    return fail_if_live("UI_MENU_CLOSE_UNVERIFIED")
        health_job("text-after-load", labelled("save-check-after-load"), "play_text")
        if visual_checks:
            prove("combat_qa.")
        if (gated := visual_checks and _rpass()) and not smoke and (gate_reason := combat_qa.world_gate(res)):
            finish(gate_reason, "UNVERIFIED")
        if visits_due(visual_checks, smoke, screenshots, gated):
            phase = "visits"
            if not _rpass():
                gate_reasons.append(res["reason"])
            if run_visits_stage(res, evidence, since_launch=since,
                recover_focus=lambda: bool(focus) and gis((back := focus.wait(check=check, limit_s=FOCUS_RETURN_S, stamp=since, phase="visits")),
                    "back") and not back.get("failure"),
                visit_fits=None if not budget else (lambda _spec: budget.fits("visit")), **sc):
                _rec_budget()
                visits_failed = NATIVE_SESSION_BUDGET not in (res.get("reason"), *res.get("secondary_reasons", ()))
                return
            health_job("visit-whiterun", labelled("visit-dungeon-save-check-coc-console-before"), "city_world_hud")
            for key in _QT17:
                health_job(key, labelled(key.replace("dungeon", "dungeon-arrival")), "dungeon_world_hud")
        if visual_checks and screenshots and not smoke:
            phase = "focus"
            if _sp(sr("focus_qa", focus_qa(native, spid, st, check)), "FAIL"):
                return fail_if_live(sub2(res, "focus_qa", "reason"))
        # Full native restore after the save-check and the MCM pages (T22).
        restored = _do_restore()
        native_restored = True
        if _ns(restored, "VERIFIED"):
            return fail_if_live("QA_PLAYER_RESTORE_UNVERIFIED")
        if new_game and vin(res, "status", _QT14) and pid_alive():
            phase = "main_menu_return"
            mark("main_menu_return_start")

            def menu_ret():
                return return_to_main_menu(ui_sender, native, spid, pid_alive, check, ui_cap,
                    menu_signal=lambda: sum(('event=QA_MENU_OPEN_EVENT' in ln for ln in _cll())))
            mm = sr("main_menu_return", menu_ret())
            mark("main_menu_return_end")
            if _ns(mm):
                return fail_if_live("MAIN_MENU_RETURN_" + str(gor(mm, "reason", "FAILED")))
            phase = "new_game"
            mark("new_game_start")
            k0 = (ng_cfg := as_dict(new_game)).get
            ng_res = sr("new_game_e3", run_new_game_stage(k0("spec") or ng_cfg, spid,
                k0("saves_dir") or __import__("modops_newgame").resolve_saves_dir(ctx), gseq(ng_cfg, "active"), gmap(ng_cfg, "refs"),
                k0("sender") or ui_sender, native, pid_alive, check, k0("read_skse_log") or (lambda: rtext(skse_log)), ui_cap,
                k0("judge"), menu_ret, on_hook=k0("on_hook")))
            mark("new_game_end")
            if _ns(ng_res):
                return fail_if_live("NEW_GAME_" + str(gor2(ng_res, "reason", "status")))
        if unified or new_game:
            sr("single_launch", mkd('schema pid launch_count relaunches in_process_menu_return stages',
                "modops.single-launch.v1", spid, 1, 0, gb(res, "main_menu_return"), keep(_QT16, res)))
        require_desktop_lease("worldqa_complete")
    except DesktopLeaseError as exc:
        finish("DESKTOP_LEASE_LOST", error=str(exc))
    except DRIVER_ERRORS as exc:
        finish("QA_DRIVER_UNVERIFIED", error=_err(exc), crash=crash_now())
    finally:
        if native:
            _nd = (NativeQAError, DesktopLeaseError, OSError, ValueError)
            if prepared and not native_restored:
                _do_restore(_nd)
            if is_list(ga(native, "receipts")):
                se("qa_native_control", list(native.receipts))
            if (prepared and _ncrash() and native.reply_timeouts and pid_alive()
                and _try_or(lambda: native.request("state", timeout=10.0), None, _nd) is None and pid_alive()):
                se("freeze", _t1(DRIVER_ERRORS, stall_evidence, ctx, st, spid, launched))
                finish("GAME_FROZEN", **({"status": "CRASH", "dlls": [culprit[0]], "frozen_mod": culprit[1]}
                    if (culprit := _tc(freeze_culprit, ctx, evidence["freeze"])) else {}))
            if (prepared and _sp(res["qa_player_restore"], "UNVERIFIED") and _ncrash()
                and res["reason"] not in ("IN_GAME_MESSAGE_BOX", "DESKTOP_LEASE_LOST") and not visits_failed):
                if not _rpass() and vnin(res, "reason", (None, NATIVE_SESSION_BUDGET)):
                    sr("secondary_reasons", [*gl(res, "secondary_reasons"), "QA_PLAYER_RESTORE_UNVERIFIED"])
                else:
                    finish("QA_PLAYER_RESTORE_UNVERIFIED")
        if exit_watch:
            sr("process_exit", _tc(exit_watch.report, res.get("crash") or crash_now(), lambda: gis(win_hung(), "hung")))
            _tc(exit_watch.close)
        _tc(vram.stop)
        se("focus_incidents", list(focus.events) if focus else [])
        if advisor:
            advisor.stop()
        if watch:
            se("papyrus", watch.evidence())
        if "coc_on_load" in evidence:
            upd_k(evidence["coc_on_load"], "log_tail qa_events input_trace",
                coc_log_tail(ctx, launched), qa_coc_events(ctx, launched), qa_input_trace(ctx, launched))
        try:
            try:
                if owned_game:
                    owned_game.stop()
                elif mo2 and not managed:
                    st.stop_owned_skyrim(orig_pids)
            except DRIVER_ERRORS as exc:
                se("cleanup_error", 'stop_owned_skyrim: ' + _err(exc))
            finally:
                if owned_game:
                    owned_game.close()
                if mo2 and mo2.poll() is None:
                    mo2.terminate()
                    _try_or(lambda: mo2.wait(timeout=10), None, TimeoutExpired, lambda _: mo2.kill())
            if mo2 and (managed or ga(ctx, "_go_launch_budget")):
                try:
                    gc, pol, ws_, late_p, cerrs, rem_p = gv(await_go_skyrim_close(ctx, st, orig_pids, spid, **({"managed": True} if managed else {})),
                        'game_closed polls wait_seconds late_game_pids errors remaining_pids')
                    sr("game_closed", gc)
                    se("cleanup_wait", {"polls": pol, "seconds": ws_})
                    if late_p:
                        se("late_game_pids", late_p)
                    for err in cerrs:
                        evidence.setdefault("cleanup_error", err)
                    if not gc:
                        if managed:
                            se("recovery_required_pids", rem_p)
                            if _ncrash():
                                finish("QA_CLEANUP_UNVERIFIED")
                        evidence.setdefault("cleanup_error", "Skyrim still running: " + repr(rem_p))
                except DRIVER_ERRORS as exc:
                    sr("game_closed", False)
                    evidence.setdefault("cleanup_error", "game closure unverified: " + ename(exc))
            if native and (errors := native.cleanup()):
                se("native_cleanup_errors", errors)
                if _ncrash():
                    finish("QA_NATIVE_CLEANUP_UNVERIFIED")
        finally:
            leave_qa()
            if (vram_res := _te(lambda: (_hl := __import__("modops_hostlock")).resume_llm_servers(timeout=45)
                if not _hl._under_test() and isf(_hl.basalt_resume_path()) and not _hl.skyrim_live() else None, None,
                lambda exc: {"ok": False, "reason": _err(exc)})) is not None:
                se("vram_handoff_resume", vram_res)
            _try_or(settle_vision, None, Exception, lambda exc: se("vision_settle_error", _err(exc)))
            vision_gate()
            if advisor:
                advisor.join(ADVISOR_JOIN)
                sr("advisor", advisor.evidence())
        if (weak := ([f'{k}={v.get("status")}' for k, v in gmit(res, "combat_vision") if _ns(v)]
            + [r['name'] + '=DRAW_RECOVERED' for r in gseq(gmap(res, "combat_qa"), "groups") if r.get("draw_recovered")])):
            print("[world] WARNING: combat and face checks without a clean PASS: " + jc(weak))
        if visual_checks and native_restored:
            camera_warnings = modops_uiqa.camera_gate(res.get("camera_qa"))[1]
            if not res.get("camera_qa") or amap(_no_backend_verdict, vvals(res, "camera_qa")):
                camera_warnings.insert(0, _unverified("VISION_BACKEND_UNAVAILABLE", group="camera_coverage"))
            if camera_warnings:
                sr("camera_warnings", camera_warnings)
                print("[world] WARNING: report-only camera verdicts: " + jc((f'{w["group"]}={w["status"]}' for w in camera_warnings)))
        _tc(_awake.close)
        if (blocking := visual_blocking_defects(res, gate_language="profile_size" not in evidence and getattr(ctx, "lang", "zh") != "en")):
            sr("blocking_defects", blocking)
            print("[world] visual defects: " + (codes := jc((f'{b["code"]} -> {b["repair"]}' for b in blocking))))
            if _rpass():
                finish("VISUAL_DEFECT_CONFIRMED", error=codes)
        notices, doubted = res["screen_notices"], res["doubted_notices"] = screen_notices(res.get("mod_health") or {})
        if doubted:
            print("[world] 畫面上可能有錯誤訊息，看不清楚：" + " | ".join(doubted))
        if notices:
            print("[world] 遊戲畫面出現錯誤訊息：" + " | ".join(notices))
            if _rpass():
                finish("ERROR_NOTICE_ON_SCREEN", error=" | ".join(notices))
        _apply_log_gates(ctx, res, launched, finish)

def live_world_probe(ctx, *, walk_seconds=WALK_SECONDS, idle_seconds=IDLE_SECONDS, screenshots=True, review=False, advisor_client=None, holder=None,
    save_check=False, visual_checks=False, c1=False, tour=None, menu_only=False, focus_only=0, new_game=None, unified=False, auto_repair=False):
    import modops, modops_audit
    try:
        cycles, skip_menus = diagnostic_knobs(ctx)
    except ValueError as exc:
        return mku(_base_result(), 'reason stage error', 'QA_DIAGNOSTIC_SETTING_INVALID', 'setup', str(exc))
    if (diagnostic := cycles != 1 or skip_menus):
        pfm('[world] DIAGNOSTIC run: save_check_cycles={} skip_ui_menus={}', cycles, skip_menus)
    run_dir = Path((profile := pf(ctx)), 'modops-worldqa', _dt_cls.now().strftime('%Y%m%d-%H%M%S'))
    res = _base_result()
    sr = _w(res)
    ev = res['evidence']

    def _setup_err(r, e):
        sr('reason stage error', r, 'setup', e)
        return res

    def _unv_pass(r):
        if _sp(res):
            sr('status reason verified', 'UNVERIFIED', r, False)

    def _cr():
        sr('crash', crash_mod_report(ctx, res.get('crash')))
    if save_check:
        sr('save_check', _jl('{"status":"UNVERIFIED","reason":"WORLD_QA_NOT_YET_PASS","save_path":null,"size":0,"timings":{},"screenshot_after_load":null}'))
    if holder is not None:
        holder['res'] = res
    sr('evidence_dir', str(run_dir))

    def mo2_look():
        return _try_or(lambda: ('MO2_ALREADY_RUNNING', MO2_OPEN) if mo2_running() else None, None, DRIVER_ERRORS,
            lambda exc: ('QA_DRIVER_UNVERIFIED', _err(exc)))
    if not (mo2_err := mo2_look()):
        modops.game_launch_claim(None)
        mo2_err = mo2_look()
    if mo2_err:
        return _setup_err(*mo2_err)
    restore_stale_overrides(profile)
    sr('state_hash', modops_audit.receipt_state_hash(profile.parents[1], profile.name))

    def _rb(n):
        return rbytes(p) if isf((p := profile / n)) else None
    original_profile = {name: _rb(name) for name in PROFILE_INIS + PROFILE_LISTS}

    def restored():
        return all((_rb(name) == orig and nany((exi(_sidecars(profile / name)[i]) for i in _QT1093)) for name, orig in original_profile.items()))
    try:
        with ExitStack() as stack:

            def leave_qa():
                _cr()
                stack.close()
                sr('profile_restored', _try_or(restored, False))
            try:
                stack.callback(close_empty_terminals, empty_terminals())
                stack.enter_context(SessionSaves(ctx, ev))
                for name, settings in ini_overrides().items():
                    if new_game and name == 'SkyrimPrefs.ini':
                        settings = {**settings, **gd(__import__('modops_newgame').ini_overrides(), 'SkyrimPrefs.ini')}
                    stack.enter_context(ProfileIni(profile / name, settings))
                ev['coc_on_load'] = ensure_qa_mod(ctx)
                for item in (ProfileFile(profile / 'plugins.txt'), ConsoleHistory(ini_p(ctx, 'SkyrimConsoleHistory.txt')),
                    QaModList(profile / 'modlist.txt', [COC_MOD], disable=(LEGACY_COC_MOD,))):
                    stack.enter_context(item)
            except RestoreFailed:
                raise
            except QaToolError as exc:
                _setup_err('QA_TOOL_REFUSED', str(exc))
            except DRIVER_ERRORS as exc:
                _setup_err('QA_DRIVER_UNVERIFIED', _err(exc))
            else:
                try:
                    history = _qa_history_snapshot(ctx) if save_check else None
                except OSError as exc:
                    return _setup_err('QA_SAVE_HISTORY_UNVERIFIED', str(exc))
                observed_history = {}
                launch_before_run = time.time()
                _run(ctx, _stability(), res, walk_seconds=walk_seconds, idle_seconds=idle_seconds, screenshots=screenshots, run_dir=run_dir,
                    advisor=LiveAdvisor(advisor_client) if review and screenshots else None, save_check=save_check,
                    history_checkpoint=observed_history if save_check else None, visual_checks=visual_checks, save_check_cycles=cycles,
                    skip_ui_menus=skip_menus, leave_qa=leave_qa, c1=c1, tour=tour, menu_only=menu_only, focus_only=focus_only,
                    new_game=new_game, unified=unified, auto_repair=auto_repair)
                if history is not None:
                    try:
                        ev['save_history'] = _restore_qa_history(history, observed_history, game_closed=res['game_closed'],
                            save_command=res.get('save_check_history_command') or g2(gd(res, 'save_check'), 'commands', 'save') or {}, run_dir=run_dir)
                    except (DesktopLeaseError, OSError) as exc:
                        ev['save_history'] = _uerr(exc)
                        _unv_pass('QA_SAVE_HISTORY_UNVERIFIED')
                if diagnostic:
                    sr('diagnostic', mk('save_check_cycles skip_ui_menus original_status original_reason',
                        cycles, skip_menus, *gg(res, 'status reason')))
                    _unv_pass('DIAGNOSTIC_RUN')
                if _sp(res, 'CRASH') or gin(res, 'reason', _QT15):
                    import modops_autodebug
                    ts = _dt_cls.fromisoformat(start).timestamp() if (start := ev.get('launched_at')) else launch_before_run
                    rg = res.get
                    s_dll = gor2(stall, 'plugin', 'dll') if is_dict((stall := rg('stall'))) else stall if is_text(stall) and cf_end(stall, '.dll') else None
                    kw = {'crash_mapping': rg('crash')}
                    if (d_dlls := uniq(list(gseq(res, 'dlls')) + ([s_dll] if s_dll else []))):
                        kw['dialog_dlls'] = d_dlls
                    if rg('dialog_text'):
                        kw['dialog_text'] = res['dialog_text']
                    try:
                        sr('triage', modops_autodebug.collect(ctx, ts, **kw))
                    except TypeError:
                        kw.pop('dialog_text', None)
                        sr('triage', modops_autodebug.collect(ctx, ts, **kw))
                    sr('probable_mod', rg('frozen_mod') or sub2(res, 'triage', 'probable_mod'))
    finally:
        sr('profile_restored', res['profile_restored'] or _try_or(restored, False, OSError,
            lambda exc: ev.update(restore_verification_error=str(exc)) or False))
        if g2(ev, 'session_saves', 'lost'):
            _unv_pass('OWNER_SAVE_NOT_RESTORED')
        _cr()
        if g2(res, 'crash', 'log'):
            sr('crash_diagnosis', __import__('modops_loggates').diagnose_crash_log(sub2(res, 'crash', 'log')))
        if (unified or auto_repair) and gne(res, 'stage', 'setup'):
            do_apply = bool(auto_repair) and gnin(res, 'status', _QT14)
            rep = dispatch_auto_repairs(ctx, res, _tour_receipt_for_diag(ctx, tour), do_apply,
                (lambda p: __import__('modops')._tune_with_runtime(ctx, preset=p)) if do_apply else None)
            sr('diagnosis auto_repair', rep['diagnosis'], rep)
    return res

def attempt_chain(result):
    return jc(('{}: {}'.format(a['mode'], a['reason']) for a in gl(result, 'attempts')))

def crash_message(world):
    mod = (mapping := gmap(gmap(world, 'crash'), 'mapping')).get('probable_mod') or world.get('probable_mod')
    parts = ['in-world QA crashed (%s)' % world['reason']]
    if world.get('dlls'):
        parts.append('error dialog names ' + jc(world['dlls']))
    if world.get('dialog_text'):
        parts.append('dialog text: ' + vs(world, 'dialog_text').replace('\n', ' | ')[:300])
    parts.append('probable mod: ' + ('unknown' if not mod or mod == 'unknown' else mod + (' (stack-scan frame)' if geq(mapping, 'stack_source', 'S') else '')))
    return '; '.join(parts) + '; see modops-world.json and modops-worldqa/'

def prune_runs(profile_dir, keep):
    import modops_vfs_engine as _vl
    victims, _ = _vl.qa_run_victims(Path(profile_dir, 'modops-worldqa'), keep)
    for old in victims:
        rm_tree(old)
    return names(victims)
PROVEN = 'modops-world-proven.json'

def judged_rows(res, extra=_QT13, drop_flake=False):
    yield from (('%s.%s' % (k, n), r) for k in _QT12 for n, r in gmit(res, k))
    if drop_flake:
        yield from ((k, res[k]) for k in extra if gt_d(res, k))
    yield from (('ui_qa.' + gs_s(c, 'name'), c) for c in gseq(gmap(res, 'ui_qa'), 'checks'))
    yield from (('combat_qa.' + g['name'], g) for g in gseq(gmap(res, 'combat_qa'), 'groups')
        if not drop_flake or nfm(TOOL_FLAKES, 'COMBAT_QA_COMBAT_ROW_%s_%s' % (g['name'].upper(), g.get('reason'))))
    if not drop_flake:
        yield from ((k, res[k]) for k in extra if gt_d(res, k))

def carry_proofs(profile_dir, key, res, part=''):
    import modops_combat_qa, modops_uiqa
    old = read_json_or((path := Path(profile_dir, PROVEN)), {})
    known = dict(old['rows']) if geq(old, 'list', key) and gt_d(old, 'rows') else {}
    carried = []
    for name, row in judged_rows(res):
        if ndict(row) or nsw(name, part) or geq(row, 'reason', 'PROVEN_EARLIER'):
            continue
        if _sp(row):
            known[name] = time.time()
        elif _sp(row, 'FAIL'):
            known.pop(name, None)
        elif _sp(row, 'UNVERIFIED') and name in known:
            carried.append(name)
            upd_k(row, 'status doubt reason proven_at', 'PASS', row.get('reason') or g2(row, 'verdict', 'reason'), 'PROVEN_EARLIER', known[name])
    write_json(path, {'list': key, 'rows': known})
    if any((n.startswith('ui_qa.') for n in carried)):
        modops_uiqa.finalize_ui_result(res['ui_qa'])
    if any((n.startswith('combat_qa.') for n in carried)):
        modops_combat_qa.add_up(res['combat_qa'])
    return carried

def seen_defects(res):
    return ([n for n, r in judged_rows(res, _QT150, True) if _sp(r, 'FAIL')] + lmap(str, gseq(gmap(res, 'log_gates'), 'blockers'))
        + list(gt(res, 'screen_notices')) + plk(gseq(res, 'blocking_defects'), 'code')
        + ['game_' + c for c in _QT1094 if geq(gmap(res, 'process_exit'), 'classification', c)])

def freeze_culprit(ctx, freeze):
    import modops_autodebug
    owners = modops_autodebug._providers(ctx)
    named = {(dll, owners[dll]) for row in gseq(freeze or {}, 'recent_logs') if _rsearch('(?i)\\[(?:e|error|critical|fatal)\\]', gs_s(row, 'last_line'))
        and (dll := stcf(row['name']) + '.dll') in owners}
    return named.pop() if leq(named, 1) else None

def empty_terminals():
    st = _stability()
    found = set()
    st._enum_windows(lambda u, hwnd: st._hwnd_text(u, hwnd, 'GetClassNameW', 64) == 'CASCADIA_HOSTING_WINDOW_CLASS' and st._hwnd_text(u, hwnd,
        'GetWindowTextW', 64) == 'Terminal' and found.add(hwnd) or None)
    return found

def close_empty_terminals(known):
    if (targets := empty_terminals() - known):
        wt = ctypes.wintypes
        pm = wapi(_stability()._u32(), 'PostMessageW', wt.BOOL, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
        for hwnd in targets:
            pm(hwnd, 16, 0, 0)

def taskbar_front(st, pid, sleep=time.sleep):
    st.require_desktop_lease('focus_test')
    u = st._u32()
    for _ in range(4):
        for flags in _QT153:
            u.keybd_event(18, 0, flags, 0)
        u.SetForegroundWindow(u.FindWindowW('Shell_TrayWnd', None))
        if any((st._window_pid(st._foreground_hwnd()) != pid or sleep(0.05) for _ in range(10))):
            return True
    return False

def focus_qa(native, pid, st, check, cycles=6, away_s=_QT11, back_s=1.5, steal=taskbar_front, sleep=time.sleep):
    moved = 0
    seen = []
    for n in range(cycles):
        if (failure := check()):
            return _unverified('GAME_HEALTH', failure=str(failure), cycle=n)
        took = steal(st, pid)
        sleep(away_s[n % len(away_s)])
        back, why = st._foreground_skyrim(pid, allow_alt=True)
        seen.append([bool(took), bool(back), why])
        sleep(back_s)
        try:
            native.request('state', timeout=12.0)
        except _EX2 as exc:
            return mkd('status reason error cycle', 'FAIL', 'FOCUS_LOSS_FREEZES_THE_GAME', str(exc), n + 1)
        moved += took and back
        if not moved and not back and why and any_in(_QT10, str(why).lower()):
            break
    return mkd('status reason cycles took_and_back', 'PASS', 'FOCUS_LOSS_SURVIVED', moved, seen) if moved else _unverified('FOCUS_NOT_MOVED',
        took_and_back=seen)

def _early_menu_stall_actionable(ctx, stall, *, now_wall=None):
    if ndict(stall) or not ((is_int((m := stall.get('message_type'))) and nis(m, bool) and 0 <= m < 8) or (geq(stall, 'source', 'SkyLine.log') and m != 8)):
        return False
    cs_m = _t1(OSError, fmtime, ini_p(ctx, 'SKSE/CommunityShaders.log'))
    return cs_m is None or (time.time() if now_wall is None else now_wall) - cs_m >= 60.0

def relaunch_reason(res):
    c0 = res.get
    reasons = [str(c0('reason')), *gt(res, 'secondary_reasons')]
    if (tool := ((c0('reason') == 'KDATALOADED_STALL' and c0('keys_sent') == 0 and not (is_dict((s := c0('stall'))) and (gin(s, 'message_type',
        range(0, 8)) or geq(s, 'source', 'SkyLine.log'))) or (c0('status') == 'UNVERIFIED' and allm(TOOL_FLAKES.fullmatch, reasons)))
        and not c0('crash') and c0('game_closed') is True)) and (defects := seen_defects(res)):
        print('[world] 不重試：這次已經看到問題：' + '、'.join(defects[:6]))
    return reasons[0] if tool and not defects else None

def world_qa(ctx, **kwargs):
    import modops
    prune_runs(ctx.profile_dir, modops.KEEP_BACKUPS)
    attempts = []
    aborted = res = None
    probe = {}
    try:
        modops.game_save_backup(ctx)
        attempts.append({'mode': COC_TOOL, **pick_k((res := live_world_probe(ctx, holder=probe, **kwargs)), _QT9)})
        if (budget := ga(ctx, '_go_launch_budget')) and (why := relaunch_reason(res)) and _try_or(lambda: (budget.allow_retry(why, res.get('stall')),
            True)[1], False, modops.ModopsError):
            attempts[-1] = {'mode': COC_TOOL, **res}
            pfm('[world] {}{}: no crash; one relaunch', why, ' at ' + str(vget(res, 'stall', 'plugin')) if res.get('stall') else '')
            res = None
            res = live_world_probe(ctx, holder=(probe := {}), **kwargs)
            attempts.append({'mode': COC_TOOL, **pick_k(res, _QT9)})
            if _sp(res):
                res['retried'] = f'重試後通過（第一次：{why}）'
            print('[world] ' + res.get('retried', '重試後仍未通過：' + vs(res, 'reason')))
    except BaseException as exc:
        aborted = _err(exc)
        raise
    finally:
        (out := nn(res, probe.get('res') or _base_result()))['attempts'] = attempts
        __import__('modops_mcm').note_menus(ctx, ended=True)
        if aborted:
            upd_k(out, 'run_status status aborted', out['status'], 'UNVERIFIED', aborted)
        try:
            mkdirp((path := pf(ctx, 'modops-world.json')))
            wtext(path, jdump(out, indent=1, default=str) + '\n')
            if (run_ref := out.get('evidence_dir')):
                _os((run_dir := Path(run_ref)).parent.resolve() == pf(ctx, 'modops-worldqa').resolve() and _QR9060.fullmatch(run_dir.name)
                    and nsym(run_dir), 'untrusted world-QA run report directory')
                mkdirs(run_dir)
                shutil.copy2(path, run_dir / 'modops-world.json')
        except OSError:
            if not aborted:
                raise
    return out

class _NewGameSenderAdapter:

    def __init__(self, sender):
        self._s = sender
        self.closes = getattr(sender, 'closes', lambda: 0)

    def send(self, pid, key):
        return self._s.send(pid, key) if callable(ga(self._s, 'send')) else self._s.key(_NG_KEY_MAP.get(key.lower(), key.upper()))

def _tour_receipt_for_diag(ctx, tour):
    if ndict(tour) or gt_d(tour, 'stops'):
        return None if ndict(tour) else tour
    import modops_tour as mt
    return {'stops': gad(tour, 'rows'), 'settings': mt.settings(ctx, raw_set) if is_dict((raw_set := tour.get('settings'))) else as_list(raw_set),
        'endurance': mt.endurance(tour['laps']) if lgt(gseq(tour, 'laps'), 1) else gmap(tour, 'endurance')}

def _is_main_menu_state(reply, frame=None, *, menu_opened=False):
    if is_dict(reply):
        menus = set(gseq(reply, 'open_menus'))
        if (_c0 := reply.get)('main_menu_open') is True or 'Main Menu' in menus:
            return True
        if _c0('ready') is True or menus & _TRANSITION_MENUS:
            return False
        if menu_opened and _c0('ready') is False and (not _c0('cell_form_id')) and (not _c0('journal_menu_open')):
            return True
    return frame is not None and veq(menu_stall_visual_proof(frame), 'state', 'MAIN_MENU')

def return_to_main_menu(sender, native, pid, process_alive, health_check, capture=None, sleep=time.sleep, clock=time.monotonic, timeout_s=30.0,
    menu_signal=None):
    started = clock()
    steps = []
    _b0 = steps.append
    method = 'none'

    def out(s, r, m=None, **kw):
        return mkd('status reason method pid relaunched elapsed_s steps', s, r, m or method, pid, False, r2(max(0.0, clock() - started)), steps) | kw

    def dead(p, h):
        return out('FAIL', p) if not process_alive() else out('FAIL', h) if health_check() else None
    if (d := dead('PROCESS_NOT_ALIVE', 'HEALTH_CHECK_FAILED')):
        return d

    def req(c, t=2.0):
        return _try_or(lambda: native.request(c, timeout=t), None, _EX2) if native else None

    def probe():
        return ((rep := req('state')), _tc(capture, 'main-menu-return') if capture and not og(rep, 'main_menu_open') else None)
    rep, frm = probe()
    if _is_main_menu_state(rep, frm):
        return out('PASS', 'ALREADY_AT_MAIN_MENU', 'already')
    if native:
        req('menus_close')
        _b0('menus_close')
        if gaf(native, 'started') and is_dict(rep) and gfl(rep, 'restored'):
            _te(lambda: native.restore(alive=process_alive))
            _b0('native_restore')
    ev0 = menu_signal() if callable(menu_signal) else None
    try:
        if native and 'main_menu' in getattr(native, 'COMMANDS', ()):
            method = 'native_main_menu'
            ans = native.request('main_menu', timeout=3.0)
            _b0('native:main_menu')
            if gnis(ans, 'ok'):
                return out('UNVERIFIED', 'NATIVE_MAIN_MENU_REFUSED')
        else:
            method = 'journal_quit_to_main_menu'

            def tap(k, w):
                if callable(ga(sender, 'guard')):
                    sender.guard()
                sender.key(k) if callable(ga(sender, 'key')) else sender.send(pid, k.lower())
                _b0('key:' + k)
                if w:
                    sleep(w)
            tap('Escape', 0.6)
            jst = req('state') or {}
            if native and gnis(jst, 'journal_menu_open') and 'Journal Menu' not in gseq(jst, 'open_menus'):
                if ga(native, 'TOUR') and native.TOUR.fullmatch('tour menu Journal Menu'):
                    req('tour menu Journal Menu')
                    _b0('tour:Journal Menu')
                    sleep(0.6)
                    jst = req('state') or jst
                elif gfl(jst, 'journal_menu_open'):
                    return out('UNVERIFIED', 'JOURNAL_MENU_NOT_OPEN')
            if (jtab := jst.get('journal_tab')) not in _QT155:
                for _ in range(2 if jtab in _QT156 else 1):
                    tap('Right', 0.2)
            for k, w in [('Down', 0.08)] * 10 + list(_QT8):
                tap(k, w)
            if capture:
                _tc(capture, 'main-menu-confirm')
            tap('Enter', 0.6)
    except _EX1 as exc:
        return out('UNVERIFIED', 'MENU_RETURN_INPUT_ERROR', error=_err(exc))
    deadline = clock() + max(0.5, float(timeout_s))
    while True:
        if (d := dead('PROCESS_EXITED_DURING_MENU_RETURN', 'HEALTH_FAILED_DURING_MENU_RETURN')):
            return d
        opened = ev0 is not None and menu_signal() > ev0
        if _is_main_menu_state(*probe(), menu_opened=opened):
            if opened:
                sleep(1.5)
            return out('PASS', 'MAIN_MENU_REACHED')
        if clock() >= deadline:
            return out('UNVERIFIED', 'MAIN_MENU_RETURN_TIMEOUT')
        _nap(clock, sleep, deadline, 0.25)

def _await_event_or_sleep(seconds, pred, *, sleep, clock, step=0.5):
    dl = clock() + max(0.0, float(seconds))
    while clock() < dl:
        if pred():
            return True
        _nap(clock, sleep, dl, step)
    return bool(pred())

def run_new_game_stage(spec, pid, saves_dir, active, refs, sender, native=None, process_alive=lambda: True, health_check=lambda: False,
    read_skse_log=lambda: '', capture=None, judge=None, return_to_menu=None, sleep=time.sleep, now=time.monotonic, slot=None, on_hook=None):
    import modops_newgame as ng
    spec = as_dict(spec)
    slot = slot or ng.SAVE_SLOT
    c0 = spec.get
    ng_sender = _NewGameSenderAdapter(sender)
    menu_fn = return_to_menu or (lambda: return_to_main_menu(sender, native, pid, process_alive, health_check, capture, sleep, now))
    ev = {**_jl('{"status":"UNVERIFIED","single_launch":true,"relaunches":0,"steps":[],"main_menu_transitions":[]}'), 'pid': pid}
    eu = _w(ev)
    ng._unlink_save_pair((saves := Path(saves_dir)), slot)
    before = ng.snapshot_saves(saves)
    auto_bak = {n: (rbytes(saves / n), (saves / n).stat()) for n in before if n.lower().startswith('autosave')}

    def alive_ok():
        if not process_alive():
            raise RuntimeError('PROCESS_EXITED_IN_NEW_GAME')
        if health_check():
            raise RuntimeError('HEALTH_FAILED_IN_NEW_GAME')

    def nstate():
        alive_ok()
        return _try_or(lambda: native.request('state', timeout=1.5), {}, _EX2) if native else {}

    def world_ok():
        return (r := nstate()) and _all_is(r, 'ready !menu_blocked')

    def _hk(k):
        if callable(on_hook):
            on_hook(k, pid)

    def _await(t, p):
        _await_event_or_sleep(float(t), p, sleep=sleep, clock=now)

    def _land(**kw):
        return ng.prove_landing(ng_sender, pid, saves_dir=saves, active=active, deadline=now() + int(c0('timeout_seconds', 900)), sleep=sleep, now=now,
            slot=slot, markers=tuple(c0('start_location_markers') or ng.START_MARKERS), exact=tuple(gseq(refs or {}, 'start_cells')), **kw)
    try:
        alive_ok()
        _hk('main_menu')
        for step in ng.resolve_steps({'steps': c0('steps') or ng.MENU_STEPS}, saves_dir=saves):
            alive_ok()
            if 'wait' in step and float(step['wait']) >= 20.0 and native:
                _await(step['wait'], lambda: (r := nstate()) and ('RaceSex Menu' in gseq(r, 'open_menus') or gis(r, 'race_menu_open')))
            else:
                ng._exec_steps([step], ng_sender, pid, sleep, on_hook=on_hook)
        _await(c0('ap_start_wait', 30), world_ok)
        from modops_worldqa_startup import _is_msgbox_block
        for _ in range(3):
            if not _is_msgbox_block(nstate()):
                break
            ng_sender.send(pid, 'enter')
            sleep(1.5)
        ng.drive_ap(ng_sender, pid, refs, judge=judge, sleep=sleep, on_hook=on_hook)
        vapp(ev, 'steps', 'ap_driven')
        eu('landing cosave', (first := _land()), (cs := ng.cosave_status(saves, slot)))
        if _ns(first) or _ns(cs):
            eu('status reason', 'FAIL' if 'FAIL' in (first['status'], cs['status']) else 'UNVERIFIED',
                first.get('reason') if _ns(first) else cs.get('reason'))
        else:
            stamp = fmns(saves / (slot + '.ess'))
            vapp(ev, 'main_menu_transitions', (mm := menu_fn()))
            if _ns(mm):
                eu('status reason', 'FAIL' if _sp(mm, 'FAIL') else 'UNVERIFIED', 'RELOAD_MENU_RETURN_' + str(gor(mm, 'reason', 'FAILED')))
            else:
                alive_ok()
                _hk('reload_menu')
                ng.console_load(ng_sender, pid, slot, sleep=sleep)
                _await(c0('load_wait', 45), world_ok)
                _hk('after_load')
                eu('reload reload_cosave autosave cosave_log', _land(newer_than_ns=stamp), ng.cosave_status(saves, slot),
                    ng.prove_autosave(ng_sender, pid, saves, sleep=sleep, slot=slot), ng.cosave_log_gate(read_skse_log()))
                vapp(ev, 'steps', 'in_process_reload_verified')
                sts = [sub2(ev, k, 'status') for k in _jl('["reload","reload_cosave","autosave","cosave_log"]')]
                eu('status reason', (st_ := 'FAIL' if 'FAIL' in sts else 'UNVERIFIED' if 'UNVERIFIED' in sts else 'PASS'),
                    'NEW_GAME_SINGLE_LAUNCH_PASS' if st_ == 'PASS' else 'NEW_GAME_RELOAD_' + st_)
    except Exception as exc:
        eu('status reason error', 'FAIL', 'NEW_GAME_STAGE_ERROR', _err(exc))
    for name in (*(created := ng.new_cycle_saves(before, ng.snapshot_saves(saves), slot)), slot + '.ess'):
        ng._unlink_save_pair(saves, name.rsplit('.', 1)[0])
    for n, (blob, st) in auto_bak.items():
        if nisf((p := saves / n)) or (fsz(p), fmns(p)) != (st.st_size, st.st_mtime_ns):
            p.write_bytes(blob)
            os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
    eu('owner_saves_untouched cycle_saves', (untouched := ng.owner_saves_untouched(before, ng.snapshot_saves(saves), slot)), created)
    if not untouched:
        eu('status reason', 'FAIL', 'OWNER_SAVES_TOUCHED') if _sp(ev) else eu('status', 'FAIL')
    return ev
REPAIR_LEDGER_FILE = 'modops-repair-ledger.json'
REPAIR_LEDGER_SCHEMA = 'modops.repair-ledger.v1'
MAX_REPAIR_RETRIES = 2
MAX_REPAIR_RELAUNCHES = 3

def record_knob_delta(ledger, knob, direction):
    (hist := sdl(ledger['knob_history'], knob)).append(direction)
    if lge(hist, 2) and vne(hist, -1, hist[-2]) and (knob not in ledger['frozen_knobs']):
        vapp(ledger, 'frozen_knobs', knob)
    return knob in ledger['frozen_knobs']

def check_pareto_regression(ledger, metrics):
    reg = [k for k, v in gd(ledger, 'last_metrics').items() if v is True and gfl(metrics, k)]
    ledger['last_metrics'] = dict(metrics)
    return reg

def dispatch_auto_repairs(ctx, res, tour_receipt=None, apply=True, c1_apply=None, gate_metrics=None):
    import modops_autodebug, modops_c1, modops_loggates, modops_tour
    diag = modops_loggates.classify_live_failures(res, tour_receipt=tour_receipt)
    actions = []
    seen = set()
    pdir = ga(ctx, 'profile_dir')
    led_p = pf(ctx, REPAIR_LEDGER_FILE) if pdir else None
    ledger = read_json_or(led_p, {}) if led_p else {}
    if ndict(ledger) or gne(ledger, 'schema', REPAIR_LEDGER_SCHEMA):
        ledger = _jl('{"schema":"modops.repair-ledger.v1","attempts":{},"relaunches":0,"knob_history":{},"frozen_knobs":[],"last_metrics":{}}')
    pareto_reg = check_pareto_regression(ledger, gate_metrics) if is_dict(gate_metrics) else []

    def add_f(fc, tl, act, cu, rsn):
        ap_d(diag['findings'], 'failure_class tool action culprit reason', fc, tl, act, cu, rsn)
    if is_dict((cs := g2(gmap(res, 'log_gates'), 'e4', 'community_shaders'))) and gnin(cs, 'status', _QT7):
        for mod in modops_autodebug.match_dll_mods(ctx, modops_autodebug._cs_incompat_dlls(ctx, 0)):
            add_f('cs_incompatible_dll', None, 'skse_dll_quarantine', mod, 'CS_INCOMPATIBLE_DLL')
    if is_list((fl := res.get('frame_lumas'))) and fl and 'render_flicker' not in res:
        res['render_flicker'] = modops_loggates.gate_render_flicker(fl)
    il = gmap(res, 'interior_luma')
    il_rsn = gs(il, 'reason')
    for cond, fc, tl, act, rsn in (
        (_sp(gmap(res, 'render_flicker'), 'FAIL'), 'render_flicker', None, 'display_tune', 'RENDER_FLICKER'),
        (_sp(il, 'FAIL') and ('CRUSHED' in (il_u := il_rsn.upper()) or 'DARK' in il_u), 'interior_luma', None, 'interior_lighting_lift', il_rsn),
        (gseq(gmap(res, 'facegen_parity'), 'mismatches'), 'facegen_parity', 'easynpc', 'stale_tool', 'FACEGEN_PARITY_MISMATCH'),
    ):
        if cond:
            add_f(fc, tl, act, None, rsn)
    live = apply and not gaf(ctx, 'dry')

    def _mount_ov(mod, rel, raw):
        if not (pdir and isf((ml := pf(ctx, 'modlist.txt')))):
            return False
        try:
            arb_p(mp(ctx, mod, rel), raw)
            ls = rtext_s(ml).splitlines()
            i = next((i for i, l in enumerate(ls) if nsw(l.lstrip(), '#')), len(ls))
            arb_p(ml, enc_u(jn([*ls[:i], '+' + mod, *[l for l in ls[i:] if scf(l.strip().lstrip('+-')) != cf(mod)]]) + '\n'))
            return True
        except OSError:
            return False

    def _quar(m):
        return modops_autodebug.quarantine(ctx, m, modops_autodebug.catalogue_for_quarantine(ctx))
    relaunch_hit = False
    for f in diag['findings']:
        if (akey := (f['tool'] or '', f['action'], f['culprit'] or '')) in seen:
            continue
        seen.add(akey)
        row = {**f, 'executed': False, 'outcome': 'PLANNED'}

        def _set(ok, yes='APPLIED', dt=None, no='QUEUED'):
            upd_k(row, 'executed outcome', (ok := bool(ok)), yes if ok else no)
            if dt is not None:
                row['detail'] = dt
            if ok:
                inc(ledger['attempts'], lkey)
        lkey = '|'.join((f['failure_class'], *akey))
        if live:
            act, tool, culp = gv(f, 'action tool culprit')
            if (blk := ('BUDGET_EXHAUSTED' if g0(ledger['attempts'], lkey) >= MAX_REPAIR_RETRIES
                else 'FROZEN_HYSTERESIS' if act in ledger['frozen_knobs']
                else 'RELAUNCH_BUDGET_EXHAUSTED' if tool and g0(ledger, 'relaunches') >= MAX_REPAIR_RELAUNCHES else '')):
                _set(0, '', None, blk)
            elif act in _QT6 and culp:
                q = _to(Exception, lambda exc: {'status': 'ERROR', 'error': _err(exc)}, _quar, culp)
                _set(_sp(q, 'QUARANTINED'), 'QUARANTINED', q, gor(q, 'status', 'ERROR'))
            elif tool:
                relaunch_hit |= (ok := bool(_tc(modops_tour.stale, ctx, tool)))
                _set(ok, 'STALE_MARKED')
            elif act == 'c1_demote' and callable(c1_apply):
                _set((fb := _tc(modops_c1.demote, pdir, res, c1_apply)), 'DEMOTED', fb)
            elif act == 'spid_rule_hide':
                _set((hid := [str(p) for p in (_tc(modops_loggates.dead_rule_files, ctx.mo2, pdir) or ((),))[0]
                    if _try_or(lambda: os.replace(p, sfx_p(p, '.mohidden')) is None, False, OSError)]), 'APPLIED', hid)
            elif act in _QT_ACT_SYNC:
                got = _tc(_stability().tune if act == 'display_tune' else __import__('modops_mcm').apply_runtime_settings, ctx)
                _set(got is not None and (act != 'interior_lighting_lift' or not ga(ctx, 'mo2') or _mount_ov('ModOps_Lighting_Overrides',
                    'SKSE/Plugins/CommunityShaders/InteriorFloor.json', b'{"interior_only":true,"ambient_floor":0.18}\n')), 'APPLIED', got)
            elif act == 'dialogue_hud_repair' and ga(ctx, 'mo2'):
                _set(_mount_ov('ModOps_HUD_Overrides', 'SKSE/Plugins/DialogueMoreNPCInfo.ini',
                    b'[Window]\nfPosX = 0.04\nfPosY = 0.14\nfScale = 0.85\n'), 'APPLIED', 'ModOps_HUD_Overrides')
            elif act == 'skse_scan':
                qs = lmap(_quar, sorted({d['mod'] for d in gseq(_tc(__import__('modops_vfs_engine').inspect_dlls, ctx) or {}, 'dlls')
                    if d.get('effective') and gin(d, 'status', _QT_BAD_DLL)}))
                _set(plk_geq(qs, 'mod', 'status', 'QUARANTINED'), 'QUARANTINED', qs, 'REFUSED' if qs else 'QUEUED')
            else:
                _set(0)
        actions.append(row)
    if relaunch_hit:
        inc(ledger, 'relaunches')
    if live and led_p and (actions or pareto_reg or is_dict(gate_metrics)):
        try:
            write_json(led_p, ledger, indent=1)
        except OSError:
            pass
    ap_ = sum_p(actions, 'executed')
    rf = sum((vin(a, 'outcome', _QT5) for a in actions))
    return mkd('schema status diagnosis actions applied_count refused_count queued_count pareto_rollback ledger', 'modops.auto-repair.v1',
        'CLEAN' if not actions else 'PLANNED' if not live else 'REPAIRED' if ap_ and not rf else 'PARTIAL', diag, actions, ap_, rf,
        sum((vin(a, 'outcome', _QT4) for a in actions)), pareto_reg, ledger)

class SingleLaunchSession:

    def __init__(self, *, clock=time.monotonic):
        _init(self, '{"state":"INIT","pid":null,"launch_count":0,"observed_pids":[],"transitions":[],"stages":{},"crash_events":[],"fallback_used":false}',
            'clock started', clock, clock())

    def transition(self, to_state, detail=''):
        chk(to_state in SESSION_STATES, f'invalid session state: {to_state}')
        ap_d(self.transitions, 'from to t detail', self.state, to_state, r3(max(0.0, self.clock() - self.started)), detail)
        self.state = to_state

    def record_launch(self, pid):
        self.launch_count += 1
        self.pid = pid
        if pid not in self.observed_pids:
            self.observed_pids.append(pid)

    def assert_same_pid(self, pid):
        _must(self.pid is not None and pid == self.pid, f'PID changed from {self.pid} to {pid} without fallback', RuntimeError)

    def summary(self):
        st_, pid, lc, op, fb, stg, trs, ce = gv(self.__dict__, 'state pid launch_count observed_pids fallback_used stages transitions crash_events')
        return mkd('schema state pid launch_count relaunches observed_pids fallback_used single_launch_verified stages transitions crash_events',
            'modops.single-launch.v1', st_, pid, lc, max(0, lc - 1), list(op), fb, lc == 1 and leq(op, 1), dict(stg), list(trs), list(ce))

_SEV = _jl('{"PASS":0,"UNVERIFIED":1,"FAIL":2,"CRASH":3}')

def _sev_up(d, s, r):
    if _SEV.get(s, 1) > _SEV.get(d.get('status'), 0):
        upd_k(d, 'status reason', s, r)

def _apply_il(dst, il_fr, agg=None):
    if il_fr is not None:
        dst['interior_luma'] = (il := evaluate_interior_luma_stops(il_fr))
        if gnin(il, 'status', _QT1):
            _sev_up(agg or dst, gor(il, 'status', 'UNVERIFIED'), gor(il, 'reason', 'INTERIOR_LUMA_FAIL'))
            if agg:
                upd_k(dst, 'status reason', agg['status'], agg['reason'])

def run_unified_qa_session(ctx, *, boot, world_stage=None, c1_stage=None, tour_stage=None, new_game_stage=None, return_to_menu=None, close=None,
    diagnose=None, repair=None, order='world_first', allow_fallback_relaunch=False, clock=time.monotonic, raise_on_pid_violation=True):
    chk(order in _QT3, 'order must be world_first or new_game_first')
    tr = (sess := SingleLaunchSession(clock=clock)).transition
    stgs = sess.stages
    raw = [('in_world', [(n, f) for n, f in (('world', world_stage), ('c1', c1_stage), ('tour', tour_stage)) if f]),
        ('new_game', [('new_game', new_game_stage)] if new_game_stage else [])]
    groups = [g for g in (raw if order == 'world_first' else reversed(raw)) if g[1]]
    pid = pid_err = None
    crashed = False
    agg = _ps('UNIFIED_QA_PASS')
    au = lambda s, r: _sev_up(agg, s, r)
    why = lambda d, fb='FAILED': str(gor(d or {}, 'reason', fb))
    is_cr = lambda r: is_dict(r) and (_sp(r, 'CRASH') or gin(r, 'reason', _QT2))
    cr_call = lambda fn, *a: _to(Exception, lambda e: st_r('CRASH', ename(e), error=_err(e)), fn, *a)
    cr_msg = lambda gn: ((s := str(gor((e := (sess.crash_events or [{}])[-1]), 'stage', gn))), f'{s.upper()}_{why(e.get("result"), "CRASH")}')

    def note_cr(stg, r):
        nonlocal crashed
        crashed = True
        ap_d(sess.crash_events, 'stage result', stg, r)
        return tr('CRASHED', gs_s(r, 'reason'))

    def check_pid(cand):
        nonlocal pid_err
        try:
            _must(not is_bool(cand) and is_int(cand) and cand > 0, f'PID changed from {pid} to {cand} without fallback', RuntimeError)
            sess.assert_same_pid(cand)
        except RuntimeError as exc:
            if _SEV.get(agg.get('status'), 0) <= _SEV['FAIL']:
                upd_k(agg, 'status reason', 'FAIL', 'SINGLE_PID_VIOLATION')
            if cand is not None and not is_bool(cand) and cand not in sess.observed_pids:
                sess.observed_pids.append(cand)
            if cand and not is_bool(cand) and is_int(cand) and cand != pid and close:
                _tc(close, cand)
            pid_err = exc
        return pid_err is None

    def do_boot(tag='initial'):
        nonlocal pid
        tr('BOOTING', tag)
        c0 = is_dict((b := cr_call(boot)))
        p = None if is_bool((p_ := b.get('pid') if c0 else b)) else p_
        ok = bool(p) and (not c0 or gin(b, 'status', _QT157))
        stgs['boot' if tag == 'initial' else 'boot_fallback'] = b if c0 else ({'status': 'PASS', 'pid': p} if ok else _fl('BOOT_FAILED'))
        if not ok:
            if p and close:
                _tc(close, p)
            return tr('FAILED', 'boot_failed')
        sess.record_launch(p)
        pid = p
        tr('MAIN_MENU', f'pid={p}')
        return p
    try:
        if not do_boot():
            au('FAIL', 'BOOT_FAILED')
        else:
            idx = 0
            while lgt(groups, idx):
                gn, items = groups[idx]
                ok_g = True
                if idx and sess.state != 'MAIN_MENU':
                    tr('RETURNING_TO_MENU', gn)
                    mm = cr_call(return_to_menu, pid) if return_to_menu else _fl('NO_MENU_RETURN_HANDLER')
                    stgs[(mk_ := 'menu_return_' + gn)] = mm = mm if is_dict(mm) else st_r('UNVERIFIED', 'NON_DICT_RESULT')
                    if _ns(mm):
                        note_cr(mk_, mm) if is_cr(mm) else (au('UNVERIFIED', 'MENU_RETURN_' + why(mm)), tr('FAILED', gs_s(mm, 'reason')))
                        ok_g = False
                    elif 'pid' in mm and mm['pid'] is not None and not check_pid(mm['pid']):
                        ok_g = False
                    else:
                        tr('MAIN_MENU', 'in_process_return')
                if ok_g:
                    tr('IN_WORLD' if gn == 'in_world' else 'NEW_GAME', gn)
                    for nm, fn in items:
                        stgs[nm] = row = cr_call(fn, pid)
                        if not is_dict(row):
                            au('UNVERIFIED', f'{nm.upper()}_NON_DICT_RESULT')
                        elif 'pid' in row and row['pid'] is not None and not check_pid(row['pid']):
                            ok_g = False
                            break
                        elif is_cr(row):
                            note_cr(nm, row)
                            ok_g = False
                            break
                        elif gnin(row, 'status', _QT1):
                            au(gor(row, 'status', 'UNVERIFIED'), f'{nm.upper()}_{why(row)}')
                if ok_g:
                    idx += 1
                    continue
                if pid_err is not None:
                    break
                if crashed and allow_fallback_relaunch and sess.launch_count < 2:
                    stg, msg = cr_msg(gn)
                    au('UNVERIFIED', 'FALLBACK_RECOVERED') if (mc := stg.startswith('menu_return_')) else au('CRASH', msg)
                    if lgt(groups, (nxt := idx if mc else idx + 1)):
                        if close and pid:
                            _tc(close, pid)
                        pid = None
                        sess.fallback_used, crashed = _QT127
                        tr('RECOVERED', 'fallback_after_' + gn)
                        if not do_boot('crash_fallback'):
                            au('CRASH', 'FALLBACK_BOOT_FAILED')
                            break
                        idx = nxt
                        continue
                if crashed:
                    au('CRASH', cr_msg(gn)[1])
                break
    finally:
        if pid and close:
            tr('CLOSING', f'pid={pid}')
            stgs['close'] = _to(Exception, lambda e: {'status': 'ERROR', 'error': _err(e)}, close, pid)
        tr('DIAGNOSING', 'post_session')
        merged = {**agg, 'stages': stgs, 'single_launch': sess.summary(), 'interior_luma_stops': list(INTERIOR_LUMA_STOPS)}
        for r in stgs.values():
            for k in (_QT0 if is_dict(r) else ()):
                if k in r:
                    v, cur = r[k], merged.get(k)
                    if is_list(cur) and is_list(v):
                        merged[k] = [*cur, *v]
                    elif k not in merged or (not cur and v) or (is_dict(cur) and is_dict(v) and (
                        _SEV.get(v.get('status'), 0) > _SEV.get(cur.get('status'), 0) or (not any(cur.values()) and any(v.values())))):
                        merged[k] = v
        il_fr = None
        for r in stgs.values():
            if is_dict(r) and is_dict((fr := r.get('interior_frames'))):
                il_fr = {**(il_fr or {}), **fr}
        _apply_il(merged, il_fr, agg)
        trec = _tour_receipt_for_diag(ctx, stgs.get('tour'))
        if diagnose:
            merged['diagnosis'] = diagnose(merged)
        merged['auto_repair'] = repair(ctx, merged, trec) if repair else dispatch_auto_repairs(ctx, merged, trec, False)
        merged.setdefault('diagnosis', sub2(merged, 'auto_repair', 'diagnosis'))
        tr('CRASHED' if crashed or _sp(agg, 'CRASH') else 'FAILED' if _sp(agg, 'FAIL') else 'DONE', agg['reason'])
        merged['single_launch'] = sess.summary()
    if pid_err is not None and raise_on_pid_violation:
        raise pid_err
    return merged

INTERIOR_LUMA_STOPS = ('RiverwoodSleepingGiantInn', 'BleakFallsBarrow01')

def evaluate_interior_luma_stops(frames_by_cell):
    import modops_combat_qa as cqa
    rows = {c: cqa.evaluate_interior_luma(fr) for c, fr in sitems(as_dict(frames_by_cell))}
    blks = [(is_dict(r) and _sp(r, 'FAIL'), f'{c}:{gor(as_dict(r), "reason", "INTERIOR_LUMA_FAIL")}')
        for c, r in rows.items() if not is_dict(r) or _ns(r)]
    miss = [c for c in INTERIOR_LUMA_STOPS if c not in rows]
    fl, top = any(f for f, _ in blks), next((b for f, b in blks if f), blks[0][1] if blks else '')
    st, rsn = (('UNVERIFIED', 'NO_INTERIOR_FRAMES') if not rows else ('FAIL' if fl else 'UNVERIFIED', top.split(':', 1)[1])
        if top else ('UNVERIFIED', 'MISSING_INTERIOR_STOPS') if miss else ('PASS', 'INTERIOR_LUMA_OK'))
    return mk('status reason stops blockers missing_stops', st, rsn, rows, [b for _, b in blks], miss)

def check_facegen_parity(model):
    import modops_faceforward as ff
    bad = ff.facegen_parity(model)
    return mk('status count mismatches', 'FAIL' if bad else 'PASS', len(bad), bad[:50])

def run_go_game_unified(ctx, args=None, entries=None, *, callbacks=None, boot=None, world=None, c1=None, tour=None, new_game=None,
    return_to_menu=None, close=None, allow_fallback_relaunch=False, order='world_first', **kw):
    chk(order in _QT3, 'order must be world_first or new_game_first')
    g = (cb := as_dict(callbacks)).get
    opt = mk('boot world c1 tour new_game return_to_menu close', boot, world, c1, tour, new_game, return_to_menu, close)
    st_ks = 'world c1 tour new_game'.split()
    kw_st = {k: kw.get(k + '_stage') for k in st_ks}
    has_cb = any(map(callable, (*opt.values(), *cb.values(), *kw_st.values())))
    has_cfg = args is not None or entries is not None or callbacks is not None or any(opt[k] is not None for k in st_ks)
    if has_cb or not has_cfg:
        fn = lambda k: next((x for x in (opt[k], kw_st.get(k), g(k + '_stage'), g(k)) if callable(x)), None)
        chk(callable((b_fn := fn('boot'))), 'UNIFIED_QA_BOOT_CALLBACK_REQUIRED')
        res = run_unified_qa_session(ctx, boot=b_fn, **{k + '_stage': fn(k) for k in st_ks},
            **{k: opt.get(k) or kw.get(k) or g(k) for k in 'return_to_menu close diagnose repair'.split()},
            order=order, allow_fallback_relaunch=bool(allow_fallback_relaunch), clock=kw.get('clock', time.monotonic), raise_on_pid_violation=False)
        sl = gmap(res, 'single_launch')
        multi = g0(sl, 'launch_count') > 1 or lgt(gseq(sl, 'observed_pids'), 1)
        if not allow_fallback_relaunch and multi and _SEV.get(res.get('status'), 0) <= _SEV['FAIL']:
            upd_k(res, 'status reason', 'FAIL', 'SINGLE_PID_VIOLATION')
        upd_k(res, 'single_launch_verified unified_session_done',
            bool(sl.get('single_launch_verified')) and not multi and res.get('reason') != 'SINGLE_PID_VIOLATION', True)
    else:
        pick = lambda k, d=None: opt[k] if opt[k] is not None else (cb[k] if k in cb else d)
        raw = world_qa(ctx, review=bool(cb['review']) if 'review' in cb else bool(pick('world', False)),
            save_check=bool(cb['save_check']) if 'save_check' in cb else bool(gaf(args, 'save_check') or gaf(args, '_smoke')),
            visual_checks=bool(cb.get('visual_checks', True)), unified=True, tour=bool(pick('tour', True)),
            auto_repair=bool(cb.get('auto_repair', True)), new_game=pick('new_game'), **({'c1': True} if pick('c1') else {}))
        res = dict(raw) if is_dict(raw) else st_r('UNVERIFIED', 'WORLD_QA_NON_DICT_RESULT')
        _apply_il(res, res.get('interior_frames'))
        bgt = ga(ctx, '_go_launch_budget')
        att = bgt.get('launch_attempts', 1) if is_dict(bgt) else getattr(bgt, 'launch_attempts', 1) if bgt else 1
        pids = bgt.get('game_pids', ()) if is_dict(bgt) else getattr(bgt, 'game_pids', ()) if bgt else ()
        n_pids, att_ok = len(pids) if isinstance(pids, (list, tuple, set, frozenset)) else 0, is_int(att) and not is_bool(att)
        multi = bool(res.get('retried')) or (bool(bgt) and ((att_ok and att > 1) or n_pids > 1))
        if not allow_fallback_relaunch and multi and _SEV.get(res.get('status'), 0) <= _SEV['FAIL']:
            upd_k(res, 'status reason', 'FAIL', 'SINGLE_PID_VIOLATION')
        slv = is_dict(raw) and not multi and res.get('reason') != 'SINGLE_PID_VIOLATION' and (not bgt or (att_ok and att == 1 and n_pids <= 1))
        upd_k(res, 'single_launch_verified unified_session_done', bool(slv and res.get('single_launch_verified', True)), True)
    res['interior_luma_stops'] = list(INTERIOR_LUMA_STOPS)
    if is_dict(ga(ctx, '_go_report')):
        ctx._go_report['unified_session_done'] = True
    return res

def _cl(x, lo, hi):
    return min(hi, max(lo, x))
