import ctypes, csv, secrets
from urllib import error as _ue, parse as _up, request as _ur
from contextlib import contextmanager
from ctypes import wintypes
from modops_hardware import memory_status, query_dxgi_vram_usage
from modops_shared import use_shared, wapi
use_shared(globals(), 'hostlock_c')
from modops_win32 import apis as _apis, dll as wdll, struct_t as _st
import modops_win32 as w32
load_consts(globals(), sub2(read_json(REPO_ROOT / 'config/model-presets.json'), 'constants', 'hostlock_v2'))
_SE = suppress(Exception)

class HostLockError(RuntimeError):
    pass

class HostLockBusy(HostLockError):
    pass

def _local_p(name):
    return Path(env('LOCALAPPDATA') or tempfile.gettempdir(), 'Skyrim-ModOps/' + name)

def lock_path():
    return Path(ov) if (ov := env(LOCK_ENV)) else Path(gor(_env, 'PUBLIC', 'C:\\Users\\Public'),
        'Skyrim-ModOps/host.lock') if is_nt() else _local_p('host.lock')

def basalt_resume_path():
    return lock_path().with_name('resume-basalt.json') if env(LOCK_ENV) else _local_p('resume-basalt.json')

def vram_handoff_log_path():
    return basalt_resume_path().with_name('vram-handoff.json')
_LC_CACHE = {}
_HEALING = []
_FENCE_HELD = set()

def _mm():
    return __import__('modops_models')

def _er(eid, rsn):
    return mk('ok id reason', False, eid, rsn)

def _bad_drv(p):
    return is_nt() and nfm(_QR100, p.drive)

def _safe_abs(p, mm, is_dir=False):
    return p.is_absolute() and (not _bad_drv(p)) and (isd(p) if is_dir else isf(p)) and mm._no_link_chain(p)

def _safe_cwd(cwd, mm):
    return str(cp) if is_text(cwd) and cwd and _safe_abs((cp := Path(cwd)), mm, True) else None

def _safe_env(aenv):
    ban_e = _lifecycle_cfg()['env_ban']
    return {k: v for k, v in (aenv or {}).items() if is_text(k) and is_text(v) and (cf(k) not in ban_e)} or None

def _is_v2(rec):
    return is_dict(rec) and geq(rec, 'schema', V2_SCHEMA)

def _live_lock():
    return isf((lp := lock_path())) and _dead_record(lp) is False

def _eng_spec(eng, eid=None):
    return gmap(_lifecycle_cfg()['engines'], eng.get('engine') or eid or eng.get('id'))

def _wait(done, dur, step=0.25, clock=None, sleep=None, pre=False):
    dl = (ck := (clock or mono))() + float(dur)
    while pre or not done():
        if ck() >= dl:
            return False
        (sleep or time.sleep)(step)
        if pre and done():
            return True
    return True

def _csv_rows(text):
    return [(r[0], vi(r, 1)) for r in csv.reader(_StringIO(text)) if lge(r, 2) and r[1].isdigit()]

def _lifecycle_cfg():
    if not _LC_CACHE:
        upd_k(_LC_CACHE, 'engines markers deny runners env_ban', gd((p := read_json_or(REPO_ROOT / 'config/model-presets.json', {})), 'engine_lifecycle'),
                gd(p, 'runner_arg_markers'), *(set(gseq(p, k)) for k in 'runner_denylist_cf runner_executables_cf env_ban_cf'.split()))
    return _LC_CACHE

def global_vram_free_mib(adapter_luid=None):
    if not (dx := w32.dxgi_adapter_memory_detail(adapter_luid)):
        return (None, False)
    ded, shr, lb, lu, nb, nu = gv(dx, 'dedicated_mib shared_mib local_budget_mib local_usage_mib nonlocal_budget_mib nonlocal_usage_mib')
    ok = (pdh := w32.pdh_gpu_vram_used_mib(nn(adapter_luid, dx.get('luid')))) is not None
    dl = max(0, lb - lu)
    lim = min(dl + max(0, nb - nu), max(0, mem[0] - 4096) if (mem := w32.global_memory_mib()) else lb) if (u := gb(dx, 'uma')) else dl
    return (max(0, min(lim, ded + shr * u - pdh) if ok else lim), ok)

def _dxgi_free_mib():
    with _SE:
        if (dxgi := query_dxgi_vram_usage()) is not None:
            return dxgi[0] >> 20

def _mutex_open(prefix, path):
    w, r, c = _apis((k32 := wdll('kernel32')), 'WaitForSingleObject:D H D,ReleaseMutex:B H,CloseHandle:B H')
    return (_create_mutex(k32, prefix + _h256(cf(os.path.abspath(path)).encode()).hexdigest()[:32]), w, r, c)

def vram_fence_active(*, marker_path=None, now=None):
    if _FENCE_HELD or skyrim_live():
        return True
    marker = Path(nn(marker_path, basalt_resume_path()))
    if is_nt():
        try:
            h, w, r, c = _mutex_open('Global\\DBW-VramFence-', marker)
            try:
                if (rc := w(h, 0)) in _QT3004:
                    r(h)
                elif rc == 258:
                    return True
            finally:
                c(h)
        except HostLockError as exc:
            if 'error 5' in str(exc):
                return True
        except Exception:
            pass
    if _is_v2((rec := (read_json_or(marker) if nsym(marker) else None))):
        grace, opid, oct_ = gg(rec, 'launch_grace_until_utc owner_pid owner_create_time_100ns')
        if type(grace) in _T_IF and nn(now, time.time()) < grace and is_int(opid) and (opid > 0):
            return w32.process_create_time_100ns(opid) == oct_ if oct_ is not None else not owner_gone({'pid': opid})
    return False

def auto_heal_vram_manifest(*, env=None, timeout=45.0):
    return ok_r(False, 'VRAM_FENCE_ACTIVE') if _HEALING or vram_fence_active() else ok_r(True,
        'NO_MANIFEST') if nisf(basalt_resume_path()) else resume_llm_servers(env=env, timeout=timeout)

def _is_allowed_runner(exe, argv=(), cfg=None, *, for_resume=False):
    lc = cfg or _lifecycle_cfg()
    return False if (ce := cf(pn_of(str(exe)))) in lc['deny'] else bool(m) and (list(argv[1:1 + len(m)]) == m or (for_resume and ce == 'ollama.exe'
        and (list(argv[1:2]) == ['serve']))) if (m := lc['markers'].get(ce)) is not None else ce in lc['runners'] or stemcf(Path(ce)) in LLM_NAMES

def _restore_budget_ok(eng, idx, *, free_vram=None, pdh_ok=None, avail_phys=None, avail_pf=None, adapter_luid=None, pend=(0, 0, 0)):
    pv, pws, pcm = (gi0(eng, k) for k in _PRE_KS)
    if not (pv or pws or pcm): return (True, 'OK')
    if pdh_ok is None: free_vram, pdh_ok = global_vram_free_mib(adapter_luid)
    if (avail_phys is None or avail_pf is None) and (gm := w32.global_memory_mib()):
        avail_phys = nn(avail_phys, gm[0])
        avail_pf = nn(avail_pf, gm[1])
    if idx and pv and not pdh_ok: return (False, 'SKIPPED_PDH_UNAVAILABLE')
    return next(((False, r) for pre, av, pen, need, r in ((pv, free_vram, pend[0], pv + 1024 if idx else max(256, pv - 512), 'INSUFFICIENT_VRAM'),
        (pcm, avail_pf, pend[2], pcm + (4096 if idx else 2048), 'INSUFFICIENT_COMMIT'),
        (pws, avail_phys, pend[1], pws + 8192 if idx else int(pws * 0.9), 'INSUFFICIENT_RAM'))
        if pre and av is not None and av - pen < need), (True, 'OK'))

def _spawn_verified_bat(bat_path, *, cwd=None, env=None, spawner=None):
    p = Path(bat_path) if isinstance(bat_path, (str, Path)) else Path()
    mm = _mm()

    def ok_b(x):
        return _safe_abs(x, mm) and cf_end((sx := str(x)), _BAT_EXT) and (not any_in(_BAD_CMD_CH, sx))
    res = try_or(lambda: p.resolve(strict=True) if ok_b(p) else None, None, OSError)
    cs_p = Path(_env.get('SystemRoot') or 'C:\\Windows', 'System32/cmd.exe')
    if not (res and ok_b(res) and (not_nt() or _safe_abs(cs_p, mm))):
        return ok_r(False, 'UNSAFE_BAT_LAUNCHER')
    ok = (spawner or mm._spawn_detached)('"{}" /d /s /c ""{}""'.format((cs := str(cs_p)), res), cwd=_safe_cwd(cwd, mm) or str(res.parent),
        env=_safe_env(env), executable=cs) is not None
    return ok_r(ok, 'OK' if ok else 'SPAWN_FAILED')

def _loaded_models(url, lpath):
    try:
        doc = _mm().call_local_json(url + lpath, timeout=3, _lifecycle_control=True)
    except Exception:
        return []
    return [n for r in (as_list(gor2(doc, 'models', 'data')) if is_dict(doc) else ()) if is_dict(r) and is_text((n := gor2(r, 'name', 'id'))) and n]

def _call_spec(url, spec, mid=None, timeout=3, quiet=False):
    if not (url and is_dict(spec) and spec.get('path')):
        return 0
    b = spec.get('body')
    try:
        _mm().call_local_json(url + spec['path'], payload={k: mid if v == '{model}' else v for k, v in b.items()} if is_dict(b) else b,
            method=spec.get('method', 'POST'), timeout=timeout, _lifecycle_control=True)
        return 1
    except Exception:
        if quiet:
            return 0
        raise

def _restore_evicted_engine(eng, timeout=30.0):
    url = gs_o(eng, 'url').rstrip('/')
    spec = _eng_spec(eng, (eid := eng.get('id', 'unknown')))
    if not (url and (r_spec := gmap(spec, 'reload_spec')).get('path') and (want := list(gseq(eng, 'loaded_models')))):
        return _er(eid, 'NO_RELOAD_SPEC')
    dl = mono() + max(1.0, float(timeout))
    for mid in want:
        if skyrim_live():
            return _er(eid, 'RESUME_GATED')
        try:
            _call_spec(url, r_spec, mid, max(1.0, dl - mono()))
        except Exception as exc:
            return _er(eid, f'RELOAD_FAILED:{ename(exc)}')
    return _er(eid, 'RELOAD_NOT_RESIDENT') if (lp := spec.get('loaded_models_path')) and (not _wait(lambda: skyrim_live()
            or set(want) <= set(_loaded_models(url, lp)), max(0.5, dl - mono()))) else _er(eid, 'RESUME_GATED') if skyrim_live() else mk('ok id reloaded',
            True, eid, want)

def _record_handoff(event):
    with _SE:
        cur = read_json_or((path := vram_handoff_log_path()))
        (events := (list(gl(cur, 'events')) if is_dict(cur) else [])).append({'at': r3(time.time()), **event})
        write_json(path, {'schema': 'modops.vram-handoff.v1', 'events': events[-100:]})

def skyrim_live():
    try:
        return bool(__import__('modops_stability').skyrim_pids())
    except Exception:
        return True

def _split_cmdline(cmdline):
    return w32.split_cmdline(cmdline)

def _extract_port(argv):
    return nx((int(val) for i, a in enumerate((argv or ())[1:], 1)
        if (val := (argv[i + 1] if a in _QT2 and lgt(argv, i + 1) else a.partition('=')[2] if a.startswith(_QT1) else None))
        and val.isdigit() and 1024 <= int(val) <= 65535))

def _parse_safe_cmdline(cmdline, stem):
    return None if any_in(_BAD_CMD_CH, cmdline) or not (argv := _split_cmdline(cmdline)) or (not allm(is_text, argv)) or any_in(_BAD_CMD_CH,
        j0(argv)) or any((a.startswith('--type=') or a == '--multiprocessing-fork' for a in argv[1:])) or (stemcf((p := vp(argv,
        0))) in _SHELL_STEMS) or (stem in _SHELL_STEMS) or (p.suffix and extcf(p) != '.exe') else (argv, _extract_port(argv))

def _resume_cmdline_engine(eng, timeout=30.0):
    eid = eng.get('id', 'unknown')
    argv, port = gg(eng, 'argv port')
    if skyrim_live():
        return _er(eid, 'RESUME_GATED')
    if nlist(argv) or not argv or (not allm(is_text, argv)) or any_in(_BAD_CMD_CH, j0(argv)) or ((raw := vp(argv, 0)).is_absolute() and _bad_drv(raw)):
        return _er(eid, 'UNSAFE_ENGINE_EXE')
    mm = _mm()
    try:
        if not (exe := (argv[0] if raw.is_absolute() else shutil.which(argv[0], path=gs(_env, 'PATH')) or '')) or nisf(exe):
            raise OSError
        res = (p := Path(exe)).resolve(strict=True)
    except OSError:
        return _er(eid, 'ENGINE_EXE_NOT_FOUND')
    if extcf(res) != '.exe' or stemcf(res) in _SHELL_STEMS or (not _is_allowed_runner(res, (full := [str(res), *argv[1:]]),
            for_resume=True)) or (not _safe_abs(res, mm)) or (not mm._no_link_chain(p)):
        return _er(eid, 'UNSAFE_ENGINE_EXE')

    def pr(ok, v):
        return mk('ok id port ' + ('started' if ok else 'reason'), ok, eid, port, v)

    def ready():
        return False if not (is_int(port) and mm._port_open(port)) else bool(mm.probe_local_models((u := f'http://127.0.0.1:{port}') + '/v1',
                'openai') or try_or(lambda: is_dict(mm.call_local_json(u + (_eng_spec(eng, eid).get('health_path') or '/v1/models'), timeout=2,
                _lifecycle_control=True)), False))
    if ready():
        return pr(True, False)
    already = bool((live := [pid for nm, pid in _csv_rows(_tasklist_csv()) if cfeq(nm, ncf(res))])) and (port is None or mm._port_open(port)
            or any(((ep := _extract_port(_split_cmdline(c))) == port or (ep is None and leq(live, 1)) for c in _llm_cmdlines(live).values())))
    proc = None
    if not already:
        aenv = _safe_env(gd(eng, 'allowlisted_env')) or {}
        if cfeq(eid, 'ollama') and is_int(port) and (port != 11434):
            aenv.setdefault('OLLAMA_HOST', f'127.0.0.1:{port}')
        use_rc = bool((rc := gs_o(eng, 'raw_cmdline')) and (not any_in(_BAD_CMD_CH, rc)) and _RC_AV0_RE.match(rc) and nrx(_RC_BADQ_RE,
                rc) and (rc_av := _split_cmdline(rc)) and (rc_av[1:] == argv[1:]))
        if (proc := mm._spawn_detached(rc if use_rc else full, **{k: v for k, v in mk('cwd env executable', _safe_cwd(gs_o(eng, 'captured_cwd'), mm), aenv,
                str(res) if use_rc else None).items() if v})) is None:
            return _er(eid, 'SPAWN_FAILED')
    if nis(port, int):
        return mk('ok id started', True, eid, not already)
    sl = []
    if not _wait(lambda: sl.append(1) or True if skyrim_live() else ready(), max(1.0, float(timeout)), 0.5):
        return pr(False, 'NOT_HEALTHY_AFTER_START')
    if sl:
        if not already and proc:
            with _SE:
                terminate_tree(proc.pid, timeout=10) if is_nt() and ga(proc, 'pid') else proc.kill()
        return pr(False, 'RESUME_GATED')
    return pr(True, not already)

def _marker_fresh(rec, now, max_age_s):
    return type((at := og(rec, 'stopped_at'))) in _T_IF and now - (max(max_age_s, 604800) if _is_v2(rec) else max_age_s) <= at <= now + 5

def resume_llm_servers(*, force=False, starter=None, env=None, max_age_s=21600, timeout=None, warmup=False, adapter_luid=None):
    marker = basalt_resume_path()
    if geq((e := nn(env, _env)), 'MODOPS_NO_MODEL_CONFIG', '1') or geq(e, 'MODOPS_AUTO_RESUME_BASALT', '0') or skyrim_live():
        return ok_r(False, 'RESUME_GATED')
    if not force and nexi(marker) and nsym(marker):
        return ok_r(False, 'NO_MARKER')
    _HEALING.append(1)
    try:
        with _guard(marker):
            if marker.is_symlink():
                return ok_r(False, 'RESUME_MARKER_LINK')
            try:
                rec = read_json(marker)
            except _E_OV as exc:
                if not force and isinstance(exc, OSError):
                    return ok_r(False, 'NO_MARKER')
                rec = None
            if not (force or _marker_fresh(rec, time.time(), max_age_s)):
                unlink_ok(marker)
                return ok_r(False, 'NO_MARKER')
            if starter:
                if (result := starter()).get('ok') or geq(result, 'reason', 'LAUNCHER_NOT_FOUND'):
                    unlink_ok(marker)
                return result
            t0 = mono()
            vram_0 = _dxgi_free_mib()
            results = []
            failed = []
            rn = 0
            pd = {}
            pv = {}

            def dec(x, a, b):
                return max(0, x - max(0, a - b)) if a is not None and b is not None else x

            def gm():
                return w32.global_memory_mib() or (None, None)

            def upd_pv(xs):
                return pv.update(((k, v) for k, v in zip(ks, xs) if v is not None))
            mm = _mm()
            to = timeout or 30

            def _start():
                return (mk('ok id port started', True, eid, ep, False) if is_int((ep := g('port'))) and mm._port_open(ep) else {'id': eid,
                        **_spawn_verified_bat(gor2(eng, 'launcher_bat', 'script') or '', cwd=g('captured_cwd'), env=gd(eng,
                        'allowlisted_env'))}) if kind == 'bat' or g('launcher_bat') else mm.ensure_executor_server(eid, **{k: v for k,
                        v in mk('env timeout warmup spawner', env, timeout, warmup or None, (lambda _a: None) if eid == 'basalt'
                        and _basalt_pids(_tasklist_csv()) else None).items() if v is not None}) if kind == 'launcher' else mk('ok id reason',
                        bool((msg := _stop_studio_service(eid, 'start')) and msg.startswith('started')), eid, msg
                        or 'STUDIO_UNCONFIGURED') if kind == 'studio' else _resume_cmdline_engine(eng, to) if kind == 'cmdline' else _er(eid,
                        'UNKNOWN_ENGINE_KIND')
            for eng in gl(rec, 'engines') if is_dict(rec) and (_is_v2(rec) or 'engines' in rec) else [{'id': 'basalt', 'kind': 'launcher'}]:
                eid = (g := eng.get)('id', 'basalt')
                kind = g('kind', 'launcher')
                ks = (w32._luid_pair((luid := (adapter_luid or g('adapter_luid') or og(rec, 'adapter_luid')))), 1, 2)
                pend = [g0(pd, k) for k in ks]
                if (has_p := any((pre := [gi0(eng, k) for k in _PRE_KS]))):
                    fv, pok = global_vram_free_mib(luid)
                    cur = (fv, *gm())
                    pend = [dec(p, pv.get(k), c) for k, p, c in zip(ks, pend, cur)]
                    pd.update(zip(ks, pend))
                    upd_pv(cur)
                if skyrim_live():
                    r = _er(eid, 'RESUME_GATED')
                elif has_p and nv((b := _restore_budget_ok(eng, rn, free_vram=fv, pdh_ok=pok, avail_phys=cur[1], avail_pf=cur[2], adapter_luid=luid,
                        pend=pend)), 0):
                    r = _er(eid, b[1])
                elif geq(eng, 'stop_mode', 'WEIGHTS_EVICTED'):
                    if ng((r := _restore_evicted_engine(eng, to)), 'ok') and gs_o(r,
                        'reason').startswith('RELOAD_FAILED:') and (sr := _start()).get('ok') and (not gfl(sr, 'started')):
                        r = _restore_evicted_engine(eng, to) if g('loaded_models') else sr
                else:
                    r = _start()
                results.append(r)
                if r.get('ok'):
                    rn += 1
                    if has_p:
                        aft = (global_vram_free_mib(luid)[0], *gm())
                        pd.update(zip(ks, (dec(p + pr, c, a) for p, pr, c, a in zip(pend, (0, 0, 0) if gfl(r, 'started') else pre, cur, aft))))
                        upd_pv(aft)
                elif gnin(r, 'reason', _TERMINAL_RESUME):
                    failed.append(eng)
            if not failed:
                unlink_ok(marker)
            elif is_dict(rec) and nsym(marker):
                write_json(marker, {**rec, 'engines': failed}, durable=True)
            out = ok_r(True, 'OK') if not results else results[0] if leq(results, 1) else ok_r(not (bad := nx((r for r in results if ng(r, 'ok')))), og(bad,
                    'reason') or 'OK', engines=results)
            _record_handoff(mk('event ok elapsed_s vram_before_mib vram_after_mib results', 'RESUME_AFTER_GAME', gb(out, 'ok'), g_sec(mono, t0), vram_0,
                    _dxgi_free_mib(), results))
            return out
    finally:
        _HEALING.pop()
restore_gpu_engines = resume_llm_servers

def _try_create(path, purpose, token):
    mkdirp(path)
    try:
        with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY), 'w', encoding='utf-8') as h:
            json.dump(mku(owner_record(), 'purpose token', purpose, token), h)
        return True
    except FileExistsError:
        return False

def _boot_time():
    return time.time() - wapi(wdll('kernel32'), 'GetTickCount64', _cu64)() / 1000.0 if is_nt() else 0.0

def _dead_record(path):
    try:
        mtime = fmtime(path)
    except OSError:
        return False
    return False if is_dict((record := read_json_or(path))) and is_int((start := record.get('start'))) and process_start(record.get('pid')) == start else record if record is None and time.time() - mtime > 5 or mtime < _boot_time() - 2.0 or owner_gone(record) else False
_SecurityAttributes = _st('_SecurityAttributes', 'length:D,descriptor:V,inherit:B')

def _create_mutex(k32, name):
    sd = wintypes.LPVOID()
    create, free = _apis(k32, 'CreateMutexExW:H V S D D,LocalFree:V V')
    chk(_apis(wdll('advapi32'), 'ConvertStringSecurityDescriptorToSecurityDescriptorW:B S D PV V')[0](MUTEX_SDDL, 1, _byr(sd), None),
        f'host lock guard: SDDL error {_gle()}', HostLockError)
    try:
        chk((h := create(_byr(_SecurityAttributes(_csz(_SecurityAttributes), sd, False)), name, 0, MUTEX_ACCESS)),
            f'host lock guard: CreateMutexExW error {_gle()}', HostLockError)
        return h
    finally:
        free(sd)

@contextmanager
def _guard(path):
    if not_nt():
        yield
        return
    h, wait_fn, rel_fn, close_fn = _mutex_open('Global\\DBW-HostLock-', path)
    try:
        if wait_fn(h, 30000) not in _QT3004:
            raise HostLockError('host lock guard busy')
        try:
            yield
        finally:
            rel_fn(h)
    finally:
        close_fn(h)

@contextmanager
def held(purpose, timeout=600, poll=2.0):
    path = lock_path()
    rd = lambda: read_json_or(path) or {}
    if (inh := _env.get(TOKEN_ENV)) and geq(rd(), "token", inh):
        yield inh
        return
    token = secrets.token_hex(16)
    dl = mono() + timeout
    told = False
    while True:
        with _guard(path):
            if _try_create(path, purpose, token): break
            if (dead := _dead_record(path)) is not False:
                try: os.replace(path, grave := sfx_p(path, f".{token}.stale"))
                except OSError: continue
                if _dead_record(grave) == dead: grave.unlink(missing_ok=True)
                else:
                    try: os.rename(grave, path)
                    except OSError: pass
                continue
        rec = read_json_or(path)
        if not told:
            print(f"[hostlock] 等待另一個工作結束：{(rec or {}).get('purpose', '不明')}（最多 {timeout / 60:.0f} 分鐘）", file=sys.stderr, flush=True)
            told = True
        if mono() >= dl: raise HostLockBusy(f"host lock busy: held by {rec} ; {purpose!r} refused")
        time.sleep(poll)
    try: yield token
    finally:
        if rd().get("token") == token:
            for _ in range(10):
                try:
                    path.unlink(missing_ok=True)
                    break
                except PermissionError: time.sleep(0.05)
        if "unittest" not in sys.modules and isf(basalt_resume_path()):
            try: res = resume_llm_servers(timeout=45)
            except Exception as exc: res = ok_r(False, f"{ename(exc)}: {exc}")
            if ng(res, "ok") and gne(res, "reason", "RESUME_GATED"):
                print(f"[hostlock] Basalt not resumed: {res.get('reason')}", file=sys.stderr, flush=True)

def llm_pids_from_tasklist(text):
    return [p for nm, p in _csv_rows(text) if cfin(nm.rsplit('.', 1)[0], LLM_NAMES)]

def _basalt_pids(text):
    return [p for nm, p in _csv_rows(text) if cfin(nm, _QT0)]

def _tasklist_csv():
    if is_nt():
        try:
            from modops_stability import _toolhelp_processes
            return j0(('"{}","{}"\n'.format(exe, pid) for pid, (_, exe) in _toolhelp_processes(strict=True).items()))
        except Exception:
            pass
    return run_hidden('tasklist /FO CSV /NH'.split(), timeout=30).stdout

def _llm_cmdlines(pids):
    from modops_shared import ps_cmdlines
    return ps_cmdlines(pids, timeout=30, runner=run_hidden)

def _subtree_vram_mib(pid, adapter_luid=None):
    vals = w32.pdh_pid_vram_mib((tree := (w32.process_tree_pids(pid) or ({pid: None} if is_int(pid) and pid > 0 else {}))), adapter_luid)
    return (sum((d for d, _ in vals.values())), tree) if w32._LAST_PDH_OK else (None, tree)

def _cpu_only_llm_pids(pids, *, adapter_luid=None, cmds=None):
    cand = {pid for pid, cmd in (_llm_cmdlines(pids) if cmds is None else cmds).items() if CPU_LLM.search(cmd) and nrx(GPU_LAYERS, cmd)}
    return cand if run_hidden is not _REAL[1] or not_nt() else {p for p in cand if (v := _subtree_vram_mib(p, adapter_luid)[0]) is not None and v <= 64}
_REAL_CPU_ONLY_LLM_PIDS = _cpu_only_llm_pids

def _write_v2_manifest(entries, pids=(), vram_before=None, grace_s=60.0):
    marker = basalt_resume_path()
    now = time.time()
    merged = list(entries)
    pids_out = list(pids)
    if is_dict((old := (read_json_or(marker) if nsym(marker) else None))) and _marker_fresh(old, now, 604800 if _is_v2(old) else 21600):

        def ek(x):
            return (x.get('id'), x.get('port'), tuple(gseq(x, 'argv')) if gno(x, 'port') else None)
        if (prior := [e for e in gseq(old, 'engines') if is_dict(e) and gne(e, 'status', 'RESTORED')]):
            merged += [e for e in prior if ek(e) not in smap(ek, merged)]
            pids_out = uniq([*gseq(old, 'pids'), *pids_out])
            vram_before = nn(old.get('vram_before_mib'), vram_before)
    write_json(marker, (doc := mk('schema owner_pid owner_create_time_100ns launch_grace_until_utc stopped_at pids engines vram_before_mib', V2_SCHEMA,
            (me := _getpid()), w32.process_create_time_100ns(me), now + float(grace_s), now, pids_out, merged, vram_before)), durable=True)
    return doc

def handoff_all_gpu_engines(engines, *, adapter_luid=None, grace_s=60.0, timeout_s=8.0, clock=mono, sleep=time.sleep):
    lc = _lifecycle_cfg()

    def vfree():
        return global_vram_free_mib(adapter_luid)[0]
    ct_of = w32.process_create_time_100ns
    vram_0 = vfree()
    rec = []
    stopped = []
    pp_map = w32._toolhelp_ppid_map() if engines else {}

    def save(g=grace_s):
        return _write_v2_manifest(rec, stopped, vram_0, g)

    def _rb(msg, rollback=False):
        if rec:
            save(0)
            if rollback:
                with _SE:
                    resume_llm_servers(force=True)
        raise HostLockError(msg)
    for eng in engines:
        eid = (g := eng.get)('engine') or g('id') or 'unknown'
        pid, port = gg(eng, 'pid port')
        spec = _eng_spec(eng, eid)
        url = (g('url') or (f'http://127.0.0.1:{port}' if port else '')).rstrip('/')
        vr, tree = _subtree_vram_mib(pid, adapter_luid) if (live := (is_int(pid) and pid > 0)) else (None, {})
        ws, cm = map(sum, zip(*ms)) if (ms := [m for p in tree or [pid] * live if (m := w32.process_memory_mib(p))]) else (0, 0)
        row = mk('id engine url port pre_vram_mib pre_ws_ram_mib pre_commit_mib', g('id') or eid, eid, url, port, nn(vr, gi0(eng, 'pre_vram_mib')),
                ws or gi0(eng, 'pre_ws_ram_mib'), cm or gi0(eng, 'pre_commit_mib'))
        if url and (us := gmap(spec, 'unload_spec')).get('path') and (lp := spec.get('loaded_models_path')) and (loaded := (g('loaded_models')
                or _loaded_models(url, lp))):
            for mid in loaded:
                _call_spec(url, us, mid, 3, True)
            if not _loaded_models(url, lp) and (not live or (av := _subtree_vram_mib(pid, adapter_luid)[0]) is None or av <= 64):
                rec.append(mku(row, 'kind stop_mode loaded_models', 'evict', 'WEIGHTS_EVICTED', list(loaded)))
                save()
                continue
        if not live:
            continue
        orig_ct = (info := (w32.process_cmdline_and_times(pid) or {})).get('create_time_100ns') or tree.get(pid) or ct_of(pid)
        tmap = {**tree, pid: orig_ct}
        cwd, aenv = w32.win32_proc_cwd_env(pid, gseq(spec, 'env_allowlist'))
        av_r = info.get('argv') or g('argv') or []

        def av_of(p):
            return av_r if p == pid else gseq(w32.process_cmdline_and_times(p) or {}, 'argv')
        bat = g('launcher_bat') or ((pp := w32.parent_pid_verified(pid)) and nx((a for a in av_of(pp) if cf_end(a, _BAT_EXT) and isf(a))))
        pre_av = {tp: av_of(tp) for tp in tmap}

        def ok_run(tp, ta):
            return _is_allowed_runner(ta[0] if ta else pp_map.get(tp, (0, ''))[1] or g('exe', ''), ta, lc)
        if pid in (ok_tmap := {tp: tct for tp, tct in tmap.items() if ok_run(tp, pre_av[tp])}) and (_call_spec(url, gmap(spec, 'shutdown_spec'), None, 3,
                True) or w32.send_tree_wm_close(ok_tmap) or w32.send_ctrl_break(pid)) and (not _wait(lambda: ct_of(pid) != orig_ct, timeout_s, 0.25, clock,
                sleep)):
            w32.send_ctrl_break(pid)
        for tp, tct in reversed(({**lt, **tmap} if orig_ct is not None and (lt := w32.process_tree_pids(pid)) and ((lt.get(pid) or ct_of(pid)) == orig_ct)
                else tmap).items()):
            if not ok_run(tp, (ta := (pre_av.get(tp) or av_of(tp)))):
                rc = w32.probe_terminate_access(tp, tct) if not ta else ''
            elif (rc := w32.terminate_and_wait(tp, tct, 10000)) in ('TERMINATED', 'GONE'):
                stopped.append(tp)
            if rc == 'ACCESS_DENIED':
                _rb('ELEVATED_LLM_VRAM_LOCKED', True)
        if (cur_ct := ct_of(pid)) is not None and orig_ct in (None, cur_ct):
            _rb('VRAM_HANDOFF_INCOMPLETE')
        rec.append(mku(row, 'kind stop_mode exe_path raw_cmdline argv captured_cwd allowlisted_env launcher_bat', 'bat' if bat else 'cmdline',
                'PROCESS_STOPPED', av_r[0] if av_r else g('exe', ''), info.get('cmdline') or g('raw_cmdline', ''), av_r, cwd or g('captured_cwd'),
                aenv or gmap(eng, 'allowlisted_env'), bat))
        save()
    if rec and vram_0 is not None and ((need := sum_p(rec, 'pre_vram_mib')) > 0) and (not _wait(lambda: (c := vfree()) is None or c >= vram_0 + max(1,
            need // 2), timeout_s, 0.25, clock, sleep)):
        _rb('VRAM_HANDOFF_INCOMPLETE')
    return mk('ok engines stopped_pids', True, rec, stopped)
_REAL = (terminate_tree, run_hidden, subprocess.run)

def _under_test():
    return 'unittest' in sys.modules and (terminate_tree, run_hidden, subprocess.run) == _REAL

def _engine_records(listing, stopped, cmdlines):
    by_stem = {}
    out = []
    want = set(stopped)
    for nm, pid in _csv_rows(listing):
        if pid in want:
            push(by_stem, cfk(nm.rsplit('.', 1), 0), (nm, pid))
    for stem, pairs in by_stem.items():
        exe0 = sub2(pairs, 0, 0)
        if stem in ('basalt', 'abyss'):
            ap_d(out, 'id kind exe pids', stem, 'launcher' if stem == 'basalt' else 'studio', exe0, plk(pairs, 1))
        else:
            seen = set()
            for _, p in pairs:
                if p in cmdlines and (parsed := _parse_safe_cmdline(cmdlines[p], stem)) and ((key := (parsed[1], vt(parsed, 0))) not in seen):
                    seen.add(key)
                    ap_d(out, 'id kind exe pids argv port', stem, 'cmdline', exe0, [p], *parsed)
    return out

def stop_llm_servers(*, spare_refusing=False):
    if _under_test():
        return []
    listing = _tasklist_csv()
    vram_0 = _dxgi_free_mib()
    pids = llm_pids_from_tasklist(listing)
    cmds = _llm_cmdlines(pids) if (is_r := (_cpu_only_llm_pids is _REAL_CPU_ONLY_LLM_PIDS)) else {}
    keep = _cpu_only_llm_pids(pids, cmds=cmds) if is_r else _cpu_only_llm_pids(pids)
    if (abyss := {p for nm, p in _csv_rows(listing) if cfeq(nm.rsplit('.', 1)[0], 'abyss')}):
        if nsw(stop_abyss() or 'stopped', 'stopped') and spare_refusing:
            keep |= abyss
        remaining = llm_pids_from_tasklist(_tasklist_csv())
    else:
        remaining = pids
    if spare_refusing:
        keep |= set(remaining) - ({p for e in _engine_records(listing, remaining, cmds) for p in e['pids']} | set(_basalt_pids(listing)))
    for pid in excl(remaining, keep):
        terminate_tree(pid, timeout=30)
    if (engines := _engine_records(listing, (stopped := excl(pids, keep)), cmds)):
        _write_v2_manifest(engines, excl(_basalt_pids(listing), keep) or stopped, vram_0)
    return stopped

def _ram(field):
    chk((status := memory_status()), 'cannot read RAM: GlobalMemoryStatusEx failed', HostLockError)
    return getattr(status, field)

def free_ram_bytes():
    return _ram('q0')

def _vram_mib(field, index):
    if (dxgi := query_dxgi_vram_usage()) is not None:
        return dxgi[index] >> 20
    try:
        return max(map(int, run_hidden(['nvidia-smi', '--query-gpu=memory.' + field, '--format=csv,noheader,nounits'], timeout=30,
            check=True).stdout.split()))
    except _E_OSUBV as exc:
        raise HostLockError(f'cannot read VRAM via DXGI or nvidia-smi: {exc}') from None

def free_vram_mib():
    return _vram_mib('free', 0)

def launch_floor(ram=None, vram=None):
    return (min(RAM_MIN_BYTES, (_ram('total_phys') if ram is None else ram) // 2), min(VRAM_MIN_MIB, (_vram_mib('total',
        1) if vram is None else vram) * 3 // 4))

def hold(processes, disk, growing=False):
    import modops_hardware as hw, modops_stability as st

    def pids(exe):
        return [pid for pid, (_, name) in processes.items() if cfeq(name, exe)]
    return _QT102 if pids('skyrimse.exe') else _QT103 if pids('modorganizer.exe') else _QT104 if (cur_s := hw.session_of(_getpid())) is not None and any((hw.session_of(p) == cur_s
            for p in pids('logonui.exe'))) else _QT105 if hw.on_battery() else _QT106 if (last := st._last_input_tick()) is not None and (st._tick_ms() - last) % 4294967296 < IDLE_S * 1000 or hw.gamepad_used() else _QT107 if hw.screen_taken() else _QT108 if _live_lock() else _QT109 if growing else ('DISK_SHORT',
            free >> 30) if (free := shutil.disk_usage(disk).free) < MIN_FREE else _QT110 if free_vram_mib() >= launch_floor()[1] or (servers := {pid for pid,
            (_, name) in processes.items() if vin(cf(name).rsplit('.', 1), 0, LLM_NAMES)}) - _cpu_only_llm_pids(servers) else _QT111

def _stop_studio_service(service, action='stop'):
    if _under_test():
        return
    if not ((root := gs_o((st := (read_json_or(Path(env('MODOPS_LOCAL_SETTINGS') or REPO_ROOT / 'config/local-settings.json')) or {})),
        'studio_root').strip()) and (py := gs_o(st, 'studio_python').strip())):
        return
    try:
        rc = run_hidden([py, '-X', 'utf8', '-m', 'studio.services', action, service], cwd=root, text=False, timeout=120).returncode
    except _E_OSUB as exc:
        return '{} {} failed: {}'.format(service, action, exc)
    return f"{('stopped' if action == 'stop' else 'started')} {service}" if rc == 0 else '{} {} exit {}'.format(service, action, rc)

def stop_comfy():
    return _stop_studio_service('comfy')

def stop_abyss():
    return _stop_studio_service('abyss')

def guard_game_launch():
    stopped = stop_llm_servers()
    need_ram, need_vram = launch_floor()
    ram = vram = comfy = None
    def short(): return ram < need_ram or vram < need_vram
    def refresh():
        nonlocal ram, vram
        ram = free_ram_bytes()
        vram = free_vram_mib()
        return not short()
    refresh()
    if stopped and short() and LLM_RECLAIM_WAIT_S: _wait(refresh, LLM_RECLAIM_WAIT_S, 2, pre=True)
    if vram < need_vram:
        comfy = stop_comfy()
        for attempt in range(COMFY_BUSY_WAIT_S // COMFY_BUSY_RETRY_S):
            if nsw(comfy or '', 'comfy stop exit'): break
            if not attempt: print(f'[hostlock] 顯示卡正由 ComfyUI 生產使用，每 {COMFY_BUSY_RETRY_S} 秒再試一次（最多 {COMFY_BUSY_WAIT_S // 3600} 小時）', flush=True)
            time.sleep(COMFY_BUSY_RETRY_S)
            comfy = stop_comfy()
        if comfy and nsw(comfy, 'comfy stop exit'): _wait(lambda: refresh() or vram >= need_vram, 30, 2, pre=True)
    rec = read_json_or((mp := basalt_resume_path())) or {} if stopped else {}
    if short():
        if stopped and rec: write_json(mp, {**rec, 'launch_grace_until_utc': 0}, durable=True)
        if comfy == 'stopped comfy': _stop_studio_service('comfy', 'start')
        raise HostLockError(f'game launch refused: free RAM {ram / GIB:.1f} GB (need {need_ram / GIB:.0f}), free VRAM {vram / 1024:.1f} GB (need {need_vram / 1024:.0f}); stopped LLM pids {stopped}' + (f'; {comfy}' if comfy else ''))
    if stopped or comfy:
        _record_handoff(mk('event stopped_pids engines vram_before_mib vram_after_mib reclaimed_vram_mib free_ram_gb comfy', 'YIELD_TO_GAME', stopped,
            plk_g(gseq(rec, 'engines'), 'id'), (v0 := og(rec, 'vram_before_mib')), vram, vram - v0 if is_int(v0) else None, r2(ram / GIB), comfy))

def comfy_online():
    try:
        return bool(_loopback_json('http://127.0.0.1:8188/system_stats'))
    except (OSError, ValueError, ModelGuardError):
        return False

def guard_play(poll=15):
    busy = True
    comfy = False
    while skyrim_live():
        if _live_lock() and str(og(read_json_or(lock_path()), "purpose")).startswith("modops go"): return 0
        if busy:
            comfy |= comfy_online()
            stop_llm_servers(spare_refusing=True)
            with suppress(ModelGuardError, OSError, ValueError): handoff_gpu_to_skyrim(11434)
            busy = (stop_comfy() or "").startswith("comfy stop exit")
            kept = set(llm_pids_from_tasklist(listing := _tasklist_csv()))
            kept -= _cpu_only_llm_pids(kept)
            write_json(lock_path().with_name("gpu-kept.json"), {"at": time.time(), "names": sorted({nm for nm, p in _csv_rows(listing) if p in kept})})
        time.sleep(poll)
    resume_llm_servers(max_age_s=604800, force=True)
    if comfy and not busy: _stop_studio_service("comfy", "start")
    return 0

class ModelGuardError(Exception):

    def __init__(self, status, reason):
        self.status = status
        self.reason = reason
        super().__init__(reason)

class NoRedirect(_ur.HTTPRedirectHandler):

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise _ue.HTTPError(req.full_url, code, 'REDIRECT_REFUSED', headers, fp)

def _loopback_json(url, payload=None):
    if _up.urlsplit(url).hostname != '127.0.0.1':
        raise ModelGuardError('UNAVAILABLE', 'LOCAL_URL_NOT_LOOPBACK')
    with _ur.build_opener(_ur.ProxyHandler({}), NoRedirect).open(_ur.Request(url, data=None if payload is None else enc_u(_jd(payload)),
        headers=mk('Content-Type Accept Connection', 'application/json', 'application/json', 'close')), timeout=PROBE_TIMEOUT_S) as resp:
        return _jl(resp.read(1048576))

def evict_ollama(port, resident, *, http_post=None):
    if http_post is None and _under_test():
        return
    for name in resident:
        (http_post or _loopback_json)(f'http://127.0.0.1:{int(port)}/api/generate', {'model': name, 'keep_alive': 0})

def vram_floor_ok(free, total, stage_min):
    return free >= stage_min + max(2147483648, int(0.15 * total))

def handoff_gpu_to_skyrim(port, *, vram_usage=None, stage_min=0, http_get=None, http_post=None, timeout_s=HANDOFF_TIMEOUT_S, clock=mono,
    sleep=time.sleep):
    chk(5.0 <= timeout_s <= 8.0, 'HANDOFF_TIMEOUT_OUT_OF_RANGE')

    def listed():
        try:
            return plk(gl((http_get or _loopback_json)(f'http://127.0.0.1:{int(port)}/api/ps'), 'models'), 'name')
        except OSError as exc:
            if isinstance((r := getattr(exc, 'reason', exc)), ConnectionRefusedError) or (isinstance(exc, _ue.URLError) and isinstance(r, TimeoutError)):
                return []
            raise
        except _E_VKTA as exc:
            raise ModelGuardError('GPU_LEASE_REFUSED', 'OLLAMA_PS_MALFORMED') from exc
    if (resident := listed()):
        evict_ollama(port, resident, http_post=http_post)
        if not _wait(lambda: not listed() and ((v := (vram_usage or query_dxgi_vram_usage)()) is None or vram_floor_ok(*v, stage_min)), timeout_s,
            HANDOFF_POLL_S, clock, sleep):
            raise ModelGuardError('GPU_LEASE_REFUSED', 'OLLAMA_EVICT_TIMEOUT')
    return mk('ok status evicted', True, 'GPU_HANDED_OFF', resident)

def _main(argv):
    sub = (parser := argparse.ArgumentParser(description='Run a command while holding the host lock.')).add_subparsers(dest='cmd', required=True)
    for k in 'play handoff-gpu restore-gpu'.split():
        sub.add_parser(k)
    add_cli_args(sub.add_parser('run'), sub2(qa_table('cli'), 'standalone', 'hostlock_run'))
    if (c := (args := parser.parse_args(argv)).cmd) == 'play':
        return guard_play()
    if c != 'run':
        print(jdump((res := ({'ok': True, 'stopped': stop_llm_servers()} if c == 'handoff-gpu' else restore_gpu_engines()))))
        return int(ng(res, 'ok'))
    cmd[0] = shutil.which((cmd := args.command[args.command[:1] == ['--']:])[0]) or cmd[0]
    nw = gaf(subprocess, 'CREATE_NO_WINDOW')
    try:
        with held(args.purpose, timeout=args.timeout) as token:
            return subprocess.run(cmd, env={**_env, TOKEN_ENV: token}, creationflags=nw).returncode
    except HostLockError as exc:
        if args.beside and isinstance(exc, HostLockBusy):
            while skyrim_live():
                time.sleep(15)
            return subprocess.run(cmd, creationflags=nw).returncode
        pfm('[hostlock] {}', exc, file=sys.stderr)
        return 3
if __name__ == '__main__':
    raise SystemExit(_main(sys.argv[1:]))
