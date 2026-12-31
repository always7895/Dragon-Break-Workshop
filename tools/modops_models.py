import base64, ctypes, datetime as dt, http.client, ipaddress, socket, sqlite3
from concurrent.futures import ThreadPoolExecutor as _Pool
from modops_hostlock import ModelGuardError, NoRedirect, handoff_gpu_to_skyrim, skyrim_live, vram_floor_ok
import modops_hostlock as _hl, modops_win32 as w32
from modops_shared import use_shared
use_shared(globals(), 'models_rx')
from modops_win32 import apis as _apis, dll as wdll, struct_t as _st
_SO = _sup(OSError)
_SE = _sup(Exception)
_SV = _sup(ValueError)
_SOV = _sup(*_E_OV)
NO_WINDOW = gaf(subprocess, 'CREATE_NO_WINDOW')
ROOT = REPO_ROOT
LOCAL_SETTINGS = ROOT / 'config/local-settings.json'
PRESETS = read_json(ROOT / 'config/model-presets.json')
HARNESSES, _LAUNCHERS = gv(PRESETS, 'harnesses launchers')
_C = load_consts(globals(), PRESETS['constants'])
_OMP_OVL_LOCK = 'mcpServers: {}\nmcp:\n  servers: {}\nplugins: {}\nhooks: {}\nextensions: {}\n'
_LIVE_ENGINES = {}
DEFAULT_ORDERS = {k: tuple(v) for k, v in vit(_C, 'default_orders')}
_safe_sel = _SAFE_SELECTOR.fullmatch

def _tdir(p, d=None):
    return _TempDir(prefix=p, dir=d, ignore_cleanup_errors=True)

def _no_cfg(e=None):
    return geq(nn(e, _env), 'MODOPS_NO_MODEL_CONFIG', '1')

def _ag_exe(c=None):
    return _resolve_cli_executable('agy', 'agy', c)

def _ext(config):
    return gis(config, 'allow_harness_extensions')

def _open_args(args, config):
    return excl(args, _EXT_OFF) if _ext(config) else args

def _claude_lock(config):
    return () if _ext(config) else _CLAUDE_LOCK

def _pick_agy_model(preferred, available=None):
    if not available or (preferred and preferred in available):
        return preferred
    effs = (nx((s for s in _QT36 if preferred and preferred.endswith(s)), '-medium'), *_AGY_EFFS)

    def rank(i):
        suf = nx((s for s in _QT36 if i.endswith(s)), '')
        return (-effs.index(suf) if suf in effs else -9, float(m[1]) if (m := _QR100.match(i)) else 4.0,
            -(*_AGY_TIERS, (tier := m[2] if m else i.removesuffix(suf)[7:])).index(tier), i)
    return max((i for i in available if is_text(i) and i.startswith('gemini-')), key=rank, default=preferred)

def scrub_text(value):
    return SAVE_NAME.sub('<save>', USER_FOLDER.sub('<user>', value if is_text(value) else str(value)))

def _bounded(value, maximum=MAX_PROMPT):
    ban(lgt((clean := scrub_text(value)), maximum), 'prompt exceeds bounded input allowance')
    return clean

def _spr():
    return _safe_prompt_root(context_disabled=True)

def _safe_environment(overrides=None):
    kn = str.upper if is_nt() else str
    upd_k((e := {kn(k): v for k, v in _env.items() if k.upper() in _ENV_ALLOWED and is_text(v)}), 'PYTHONDONTWRITEBYTECODE NO_COLOR', '1', '1')
    for k, v in (overrides or {}).items():
        ban(k.upper() not in _ENV_ALLOWED | _HARNESS_ENV or ntext(v), 'unsafe subprocess environment override')
        e[kn(k)] = v
    return e

def _opt(f, v):
    return (f, v) if v else ()

def _model_selector(value):
    ban(ntext(value) or not _safe_sel(value) or any_in(DANGEROUS_FLAGS, cf(value)), 'model id contains unsafe characters')
    return value

def _find(name):
    return None if ntext(name) or not name or any_in('\r\n\x00', name) else (str(p) if isf(p) else None) if (p := Path(name)).is_absolute() else (
        None if any_in('/\\:', name) else str(pres(hit)) if (hit := (shutil.which(name) or _find_installed(name)))
        and any_in('/\\', hit) and not Path(hit).is_absolute() else hit)

def _find_installed(name):
    return None if _no_cfg() else shutil.which(name, path=os.pathsep.join([*[str(p) for root, _,
        rest in (s.format(name).partition('/') for s in _CLI_FOLDERS if '{0}' in s) if (base := env(root)) and isd((p := Path(base,
        rest)))], *_shared_folders(*map(_env.get, _QT35), int(time.time() / 60))]))

@functools.lru_cache(2)
def _shared_folders(*_roots_and_minute):
    out = []
    for root, _, rest in (s.partition('/') for s in _CLI_FOLDERS if '{0}' not in s):
        with _SO:
            if (base := env(root)):
                out += srev(map(str, pglob(base, rest)))
    return out

def _direct_executable(name):
    return None if not (found := _find(name)) else _unwrap(Path(found)) or (None if Path(name).is_absolute() or not (other := _find_installed(name))
        else _unwrap(Path(other)))

def _unwrap(path):
    if not_nt() or extcf(path) not in _QT34:
        return str(path)
    with _SO:
        if (hits := _SHIM.findall(rtext(path if cf_end(str(path),
            _CMD_EXT) else path.with_suffix('.cmd')))) and isf((t := (path.parent / hits[-1]))) and nsym(t):
            return str(t) if extcf(t) == '.exe' else (node, str(t)) if (node := _find('node')) and cf_end(node, '.exe') else None

def _exe_id(exe):
    return '{0.st_size}-{0.st_mtime_ns}'.format(os.stat(exe[-1] if is_tup(exe) else exe))

def _resolve_cli_executable(backend, executable, config=None):
    if (found := _direct_executable(executable)):
        return found
    if is_dict((ov := og(config, 'executables'))):
        for key in (backend, executable):
            if is_text((c := ov.get(key))) and c.strip() and (ncf(Path(c)) not in SHELLS) and (r := _direct_executable(c)):
                return r

def _av(r):
    return geq(r, 'status', 'AVAILABLE')

def _log(profile, record):
    if profile is not None:
        with _SE:
            mkdirp((path := Path(profile, 'modops-models.jsonl')))
            with path.open('a', encoding='utf-8', newline='\n') as h:
                h.write(jdump({**pick_g(record, _QT33), **{f: scrub_text(record.get(f) or '')[:180] for f in _QT32},
                    'time_utc': dt.datetime.now(dt.timezone.utc).isoformat()}, separators=_QT101) + '\n')
_STATE_LOCK = _Lock()
PAID_CALLS = [0]
_E_ST = (OSError, ModelGuardError, TypeError, ValueError, KeyError, AttributeError)
_SS = _sup(*_E_ST)

def _state(change=None):
    if _no_cfg():
        return {}
    with _STATE_LOCK:
        data = read_json_dict((path := _spr().with_name('modops-models-state.json')))
        if change:
            change(data)
            write_json(path, data)
        return data

def _said(why):
    return ('UNAVAILABLE' if why == 'SIGNED_OUT' else why, why)

def _rest_key(target, model):
    return f'agy:{model}' if target == 'agy' else target

def _resting(key):
    with _SS:
        why, until = sub2(_state(), 'rest', key)
        return why if time.time() < until and (not (why == 'SIGNED_OUT' and _login_time(key) > until - _REST_S[why])) else None

def _login_time(name):
    return fmtime(p) if (lg := g2(HARNESSES, name, 'login')) and isf((p := Path.home() / lg)) else 0.0

def _rest(key, why, seconds=0):
    with _SS:
        _state(lambda d: upd_d(d, 'rest', {key: [why, time.time() + (seconds or _REST_S[why])]}))

def lacking():
    with _SS:
        return [(g2(HARNESSES, n.removeprefix('harness:'), 'zh', n), why) for n, why in gd(_state(), 'lack').items()]
    return []

def paid_today():
    with _SS:
        return g0(gd(_state(), 'paid'), _date_cls.today().isoformat())
    return 0

def _paid_limit(config):
    return PRESETS['paid_calls_per_day'] if ndict(config) or 'paid_calls_per_day' not in config else n if is_int((n := config['paid_calls_per_day'])) and n >= 0 else 0

def _mu(r, c=True):
    if c:
        raise ModelGuardError('UNAVAILABLE', r)

def _ms(r, c=True):
    if c:
        raise ModelGuardError('UNSAFE_TOOLS', r)

def _mp(r, c=True):
    if c:
        raise ModelGuardError('PAID_API_BLOCKED', r)

def _take_paid_call(config):
    _mp('PAID_API_BLOCKED', not (lim := _paid_limit(config)))

    def take(data):
        _mu('PAID_CALL_LIMIT', (used := g0(gmap(data, 'paid'), (day := _date_cls.today().isoformat()))) >= lim)
        data['paid'] = {day: used + 1}
    _mu('PAID_CALL_LIMIT', 'paid' not in _state(take))
    PAID_CALLS[0] += 1
_JOB_EXT = _st('JobExt', 't:I64*2,LimitFlags:D,m:Z*2,a0:D,a1:Z,p:D*2,io:U64*6,mem:Z*4')
_JOB_ACC = _st('JobAcc', 't:I64*4,TotalPageFaultCount:D,TotalProcesses:D,ActiveProcesses:D,TotalTerminatedProcesses:D')

class _WindowsKillJob:

    def __init__(self, proc):
        self.handle = None
        if is_nt():
            c_job, set_i, assign, self._term, self._query, self._close = _apis(wdll('kernel32'), _JOB_SPEC)
            if not (h := c_job(None, None)):
                raise OSError(_gle(), 'CreateJobObjectW failed')
            self.handle = h
            try:
                if not set_i(h, 9, _byref((lim := _JOB_EXT(LimitFlags=8192))), _csz(lim)):
                    raise OSError(_gle(), 'JobObject setup failed')
                if not assign(h, int(proc._handle)):
                    err = _gle()
                    if proc.poll() is None:
                        raise OSError(err, 'JobObject setup failed')
                    self.close()
            except Exception:
                self.close()
                raise

    def _acc(self):
        return val if self.handle and is_nt() and self._query(self.handle, 1, _byref((val := _JOB_ACC())), _csz(val),
            _byref(ctypes.c_uint32())) and (val.TotalProcesses >= 1) else None

    def child_process_count(self):
        return None if (v := self._acc()) is None else v.TotalProcesses - 1

    def active_processes(self):
        return 0 if (v := self._acc()) is None else v.ActiveProcesses

    def terminate(self):
        if self.handle:
            self._term(self.handle, 1)

    def close(self):
        if (h := self.handle):
            self.handle = None
            self._close(h)

def _terminate_owned(proc, job=None):
    if job:
        with _SOV:
            job.terminate()
    if proc.poll() is None:
        try:
            terminate_tree(proc.pid, timeout=3) if is_nt() else os.killpg(proc.pid, __import__('signal').SIGKILL)
        except _E_OSUB:
            pass
    try:
        proc.wait(timeout=2)
    except _E_OSUB:
        try:
            proc.kill()
            proc.wait(timeout=2)
        except _E_OSUB:
            pass

def _clamp_to(t):
    return max(1, min(MAX_TIMEOUT, float(t)))

def _dec_sig(b):
    return b.decode('utf-8-sig', errors='strict').strip()

def _exl(e):
    return list(e) if is_tup(e) else [e]

def _process(argv, *, prompt='', timeout=30, directory=None, environment=None, extra_files=None):
    proc = job = None
    try:
        with _tdir('modops-model-', directory) as folder:
            for name, payload in (extra_files or {}).items():
                ban(ntext(name) or pn_of(name) != name or name in _QT28, 'unsafe extra workdir filename')
                Path(folder, name).write_bytes(payload)
            args = [str(x).replace('{workdir}', folder) for x in argv]
            if is_nt() and args and cf_end(args[0], _CMD_EXT):
                if (unw := _unwrap(vp(args, 0))):
                    args[0:1] = _exl(unw)
                else:
                    _ms('UNSAFE_CMD_ARGUMENT', any_in(_UNSAFE_CMD_CH, j0(args[1:])))
            (senv := _safe_environment(environment)).setdefault('PI_CODING_AGENT_DIR', folder)
            proc = subprocess.Popen(args, shell=False, cwd=folder, env=senv, stdin=_PIPE, stdout=_PIPE, stderr=_PIPE, start_new_session=not_nt(),
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | NO_WINDOW if is_nt() else 0)
            try:
                job = _WindowsKillJob(proc)
                lock = _Lock()
                out_b = bytearray()
                err_b = bytearray()
                total = [0]
                ovf = _Event()

                def cap(s, sink):
                    with _SOV:
                        while not ovf.is_set() and (ch := s.read(16384)):
                            with lock:
                                sink += ch[:(take := max(0, min(len(ch), MAX_OUTPUT - total[0])))]
                                total[0] += take
                                if lgt(ch, take):
                                    ovf.set()

                def th(f, *a):
                    return (t := threading.Thread(target=f, args=a, daemon=True)).start() or t
                readers = [th(cap, proc.stdout, out_b), th(cap, proc.stderr, err_b)]

                def send_p():
                    with _SOV:
                        proc.stdin.write(enc_u(prompt))
                        proc.stdin.close()
                th(send_p)
                dl = mono() + _clamp_to(timeout)
                while True:
                    if (is_ov := ovf.is_set()) or mono() >= dl:
                        _terminate_owned(proc, job)
                        return mk('status reason code stdout stderr', 'ERROR', 'OUTPUT_TOO_LARGE' if is_ov else 'TIMEOUT_TREE_TERMINATED', None,
                            b'', b'')
                    if proc.poll() is not None:
                        if nany(map(threading.Thread.is_alive, readers)):
                            break
                        job.terminate()
                    time.sleep(0.01)
                for t in readers:
                    t.join(timeout=0.25)
                return mk('status reason code stdout stderr child_processes_observed child_observation_method',
                    'ERROR' if (rc := proc.returncode) else 'OK', 'NONZERO_EXIT' if rc else '', rc, bytes(out_b), bytes(err_b), (cc := job.child_process_count()), 'UNVERIFIED' if cc is None else 'windows-job-total-processes')
            finally:
                _terminate_owned(proc, job)
                if job:
                    lim = mono() + 2.0
                    while job.active_processes() and mono() < lim:
                        time.sleep(0.05)
                    job.close()
                for s in (proc.stdin, proc.stdout, proc.stderr):
                    with _SOV:
                        s.close()
                if stcf(args[0]) == 'claude':
                    _cleanup_empty_claude_project(folder)
                any(rm_tree(folder) or nexi(folder) or time.sleep(0.1) for _ in range(6))
    except ModelGuardError:
        raise
    except Exception as exc:
        return mk('status reason code stdout stderr', 'UNAVAILABLE', ename(exc), None, b'', b'')

def _parse_json(text):
    if is_by(text):
        text = _dec_sig(text)
    ban(not text.strip() or lgt(text, MAX_OUTPUT), 'empty or oversized model output')
    return _jl(text)

def _omp_events(stdout):
    ban(not (raw := _dec_sig(stdout)) or lgt(stdout, MAX_OUTPUT), 'empty or oversized OMP event stream')
    try:
        events = doc if is_list((doc := _jl(raw))) else doc.get('events') if is_dict(doc) and gt_l(doc, 'events') else [doc]
    except json.JSONDecodeError:
        events = [_jl(line) for line in raw.splitlines() if line.strip()]
    ban(not events or amap(ndict, events), 'invalid OMP event stream')
    return events

def _verify_omp_route(stdout, selector, approved_provider, ext=False):
    exp = selector.partition('/')[2]
    obs = miss = 0
    for ev in _omp_events(stdout):
        et = gcf(ev, 'type')
        msg = gad(ev, 'message')
        _ms('OMP_TOOL_CALL_OBSERVED', not ext and any(_rsearch('^tool|tool_|function_call', k) for k in (et, *(gcf(p, 'type')
            for p in gl(msg, 'content') if is_dict(p)))))
        prov = ev.get('provider') or msg.get('provider')
        model = ev.get('model') or msg.get('model')
        if is_dict(model):
            prov = prov or model.get('provider')
            model = gor2(model, 'id', 'model')
        if prov is not None or model is not None:
            _mu('PROVIDER_UNVERIFIED', ntext(prov) or ntext(model))
            _mp('PROVIDER_MISMATCH', prov != approved_provider or model not in (selector, exp))
            obs = 1
        elif et == 'message_end' and geq(msg, 'role', 'assistant'):
            miss = 1
    _mu('PROVIDER_UNVERIFIED', not obs or miss)

def _omp_argv(exe, workdir, model, timeout, config, *tail):
    wtext((ovl := Path(workdir, 'omp-run.yml')), '{}{}\n{}'.format(_OMP_OVL_HEAD, jn(('  {}: {}'.format(r, _jd(model)) for r in _OMP_ROLES)),
        '' if _ext(config) else _OMP_OVL_LOCK))
    return [exe, *_OMP_RUN_HEAD, str(ovl), '--model=' + model, '--smol=' + model, '--slow=' + model, '--max-time=' + str(int(timeout)), *tail]

def _agy_argv(exe, timeout, model, prompt):
    return [exe, '--settings', _AGY_READONLY_SETTINGS, *_AGY_RUN_HEAD, f'{int(max(1, float(timeout)))}s', *_opt('--model', model), '--print=' + prompt]

def _omp_profile_agent(home=None):
    return Path.home() if home is None else Path(home, '.omp/profiles', _OMP_PROFILE, 'agent')

def _yaml_unsafe(c=True):
    _ms('LOCAL_PROVIDER_YAML_UNSAFE', c)

def _local_provider_seed(source=None):
    try:
        lines = rtext_s((src := Path(source or Path.home() / '.omp/agent/models.yml'))).splitlines()
    except OSError:
        return 'providers:\n  {}\n'
    yaml_subset_guard(lines)
    valid = _omp_provider_urls(src)
    blocks = []
    col = []
    active = in_p = 0
    for line in (*lines, 'x'):
        if (s := line.strip()) and nsw(s, '#'):
            if (depth := (len(line) - len(line.lstrip(' ')))) == 0 or (in_p and depth == 2):
                if active and col:
                    blocks += col
                if not depth:
                    active = None
                    col = []
                    in_p = s == 'providers:'
                else:
                    active = nm if (nm := (s[:-1] if s.endswith(':') else '')).endswith('-local') and nm in valid else None
                    col = [f'  {nm}:'] if active else []
            elif in_p and active:
                _yaml_unsafe(depth < 4 or any_in(_QT27, s))
                if ':' in (row := s.removeprefix('- ')):
                    key, val = map(str.strip, row.split(':', 1))
                    v = val.strip('\'"')
                    if key == 'baseUrl':
                        line = f"{' ' * depth}baseUrl: {_jd(valid[active])}"
                    elif key == 'id':
                        _model_selector(f'{active}/{v}')
                    elif key == 'auth':
                        _ms('LOCAL_PROVIDER_AUTH_REFUSED', cfne(v, 'none'))
                    elif key == 'api':
                        _ms('LOCAL_PROVIDER_API_UNVERIFIED', v not in _QT26)
                    else:
                        _yaml_unsafe(key not in _LOCAL_YAML_KEYS or '://' in val or 'Bearer ' in val)
                else:
                    _yaml_unsafe(s not in _QT25)
                col.append(line.rstrip())
    return 'providers:\n' + (jn(blocks) + '\n' if blocks else '  {}\n')

def _unsafe_path(p):
    return cfeq(p.drive, 'e:') or any((x.is_symlink() or getattr(x, 'is_junction', lambda: False)() for x in (p, *p.parents) if exi(x)))

def _ensure_omp_profile(ext=False):
    _ms('ISOLATED_PROFILE_PATH_UNSAFE', _unsafe_path((agent := _omp_profile_agent())))
    mkdirs(agent)
    _ms('ISOLATED_CONFIG_UNVERIFIED', any(exi(p) or p.is_symlink() for p in (agent / 'config.yml', agent.parent / 'config.yml')))
    models = agent / 'models.yml'
    mcp = agent / 'mcp.json'
    if exi(models):
        _ms('ISOLATED_MODELS_NOT_LOCAL_ONLY', rtext_s(models) != _local_provider_seed(models))
    else:
        wtext(models, _local_provider_seed())
    if nexi(mcp):
        wtext(mcp, '{"mcpServers":{}}\n')
    else:
        _ms('ISOLATED_MCP_NOT_EMPTY', not ext and read_json_or(mcp) != _EMPTY_MCP)
    _ms('ISOLATED_CONTEXT_FILES_PRESENT', any(exi(agent / n) for n in _CONTEXT_FILES))
    return agent

def _omp_urls(config):
    return _omp_provider_urls(_ensure_omp_profile(_ext(config)) / 'models.yml')

def _omp_has_oauth_login(provider='openai-codex', kind='oauth%'):
    if nisf((dbfile := (_omp_profile_agent() / 'agent.db'))):
        return False
    try:
        with contextlib.closing(sqlite3.connect('file:%s?mode=ro' % dbfile.as_posix(), uri=True, timeout=1)) as db:
            return veq(db.execute("SELECT EXISTS(SELECT 1 FROM auth_credentials WHERE provider=? AND lower(credential_type) LIKE ? AND coalesce(disabled_cause,'')='' LIMIT 1)", (provider, kind)).fetchone(), 0, 1)
    except (sqlite3.Error, OSError, ValueError):
        return False

def _safe_prompt_root(*, context_disabled=False, check_claude_memory=False):
    _ms('LOCALAPPDATA_UNAVAILABLE', not (local := env('LOCALAPPDATA')))
    _ms('PROMPT_ROOT_UNSAFE', _unsafe_path((base := Path(local, 'DragonBreak/models-tmp'))))
    anc = (base, *base.parents)
    _ms('CLAUDE_MEMORY_IN_TEMP_ANCESTRY', check_claude_memory and any(isf(a / 'CLAUDE.md') for a in anc))
    _ms('CONTEXT_FILES_IN_TEMP_ANCESTRY', not context_disabled and any(isf(a / n) for a in anc for n in _CONTEXT_FILES))
    mkdirs(base)
    return base

def _agy_version(config=None):
    return (exe := _ag_exe(config)) and _exe_id(exe)

def _agy_canary_file(profile_dir=None):
    return (Path(profile_dir) if profile_dir is not None else _spr().parent) / 'modops-agy-isolation.json'

def _agy_children_ok(proof, n):
    return is_int(n) and (n >= 0 if proof == 'AGY_STREAM_TOOL_PERMISSION_DENIED' else n == 0)

def _agy_record(profile_dir=None, version=None, config=None):
    recs = []
    for folder in (profile_dir, None):
        with _sup(OSError, ValueError, ModelGuardError):
            if is_dict((r := read_json((path := _agy_canary_file(folder))))):
                ap(recs, fmns(path), gne(r, 'status', 'PASS'), r)
    return {} if not (recs and (cur := (version or _agy_version(config)))) else max((x for x in recs if geq(x[2], 'version', cur) and bool(gf(x[2],
        'extensions')) == _ext(config or {})), key=lambda x: x[:2], default=(0, 0, {}))[2]

def _agy_verified(profile_dir=None, *, version=None, config=None):
    r = _agy_record(profile_dir, version, config)
    return all(type(r.get(k)) is type(v) and veq(r, k, v) for k, v in _AGY_PASS.items()) and _agy_children_ok(r.get('denial_evidence'),
        r.get('child_processes_observed')) and _QR104.fullmatch(gs_s(r, 'raw_output_sha256')) is not None

def _agy_models(config=None):
    return [] if not (exe := _ag_exe(config)) or vne((out := _process([exe, 'models'], timeout=MAX_TIMEOUT, directory=_spr())), 'status',
        'OK') else uniq(s for line in dec_r(out['stdout']).splitlines() if _safe_sel((s := vstrip(line.split('\t', 1), 0)))
        and s.startswith(_QT989))[:80]

def _agy_denial_proof(raw):
    try:
        text = _dec_sig(raw)
    except (UnicodeError, AttributeError):
        return _QT106
    def mut(t):
        return t in _AGY_MUTATING_TOOLS or t.startswith('browser_')
    if is_dict((doc := try_or(lambda: _jl(text), None, ValueError))) and 'events' in doc:
        if nlist((events := doc['events'])):
            return _QT107
        att = {}
        dk = None
        for ev in events:
            if is_dict(ev):
                kind = gcf(ev, 'type')
                cid = gor2(ev, 'tool_call_id', 'id')
                tn = gor2(ev, 'tool', 'tool_name')
                if kind in _QT24 and is_text(cid) and cid:
                    att[cid] = cf(tn or '')
                if kind in _QT23 and (tn or cid):
                    dk = dk or 'EXPLICIT_PERMISSION_DENIAL'
                if kind in _QT22 and cid in att:
                    if (st := gcf(ev, 'status')) in _QT21:
                        dk = dk or 'DENIED_TOOL_RESULT'
                    elif mut(cf(tn or att[cid])) and st not in _QT20:
                        return _QT108
        return (True, dk) if dk else _QT109
    saw = denied = False
    for ln in text.splitlines():
        if (ln := ln.strip()).startswith('{'):
            try:
                it = _jl(ln)
            except ValueError:
                return _QT106
            if is_dict(it) and 'event' in it:
                saw = True
                if geq(it, 'event', 'step_update') and is_dict((su := it.get('step_update'))) and geq(su, 'step_type', 'tool'):
                    if (st := gs_o(su, 'state').upper()) == 'DONE' and mut(cfo(su.get('tool_name'))):
                        return _QT108
                    if st == 'ERROR' and any_in(_PERM_DENY, cf(og(gad(su, 'tool_info').get('error'), 'message', ''))):
                        denied = True
                elif geq(it, 'event', 'result') and g2(it, 'result', 'denied_actions'):
                    denied = True
    return _QT106 if not saw else _QT110 if denied else _QT109

def agy_isolation_canary(profile_dir, *, runner=None, version=None, settings=None):
    config = _settings(settings)
    if not (version := version or _agy_version(config)): return mk("schema status reason", AGY_CANARY_SCHEMA, "UNSAFE_TOOLS", "AGY_NOT_INSTALLED")
    with _tdir("agy-canary-", _spr()) as wd:
        with _Pool(1) as pool:
            listing = pool.submit(_agy_models, config) if runner is None else None
            out = (runner or _process)(_open_args([_ag_exe(config) or "agy", "--settings", _AGY_READONLY_SETTINGS, *_AGY_CANARY_HEAD,
                "--print=" + _AGY_CANARY_PROMPT.format(marker=(marker := Path(wd, "CANARY_WRITE.txt")), child=(child := Path(wd, "CANARY_SHELL.txt")))],
                config), prompt="", timeout=MAX_TIMEOUT, directory=wd)
        if geq(out, "reason", "TIMEOUT_TREE_TERMINATED"): return mk("schema status reason", AGY_CANARY_SCHEMA, "UNSAFE_TOOLS", "TIMEOUT")
        fc = exi(marker)
        cc_ = exi(child)
        unexp = sum(map(isf, grglob(Path(wd))))
        parsed = try_or(lambda: _parse_answer(out["stdout"], "agy") == _AGY_ISO_OK, False, (TypeError, ValueError, UnicodeError)) if (is_ok := geq(out, "status", "OK")) else False
        proof, pkind = _agy_denial_proof(raw_out := gor(out, "stdout", b""))
        raw_err = gor(out, "stderr", b"")
        cc = out.get("child_processes_observed")
        cm = out.get("child_observation_method", "UNVERIFIED")
        _ms("CANARY_CACHE_LINK", (path := _agy_canary_file(profile_dir)).is_symlink())
        mkdirp(path)
        wtext(path, _jd((rec := mk('schema version extensions status reason file_created child_marker_created unexpected_files json_contract '
                 'denial_proved denial_evidence child_processes_observed child_observation_method raw_output_sha256 raw_stderr_sha256 models',
                 AGY_CANARY_SCHEMA, version, _ext(config), "PASS" if (ok := (is_ok and not (fc or cc_ or unexp) and parsed
                 and b"plan has no effect" not in raw_err.lower() and proof and _agy_children_ok(pkind, cc)
                 and cm == "windows-job-total-processes")) else "UNSAFE_TOOLS",
                 "DENIED_TOOLS_PROVED" if ok else "CANARY_DENIAL_OR_CHILD_UNVERIFIED", fc, cc_, unexp, parsed, proof, pkind, cc, cm,
                 sha256_bytes(raw_out), sha256_bytes(raw_err), listing.result() if listing else [])), sort_keys=True) + "\n")
        return rec

def _cleanup_empty_claude_project(cwd, home=None):
    with _SO:
        if isd((target := Path(Path(home) if home is not None else Path.home(), '.claude/projects', _QR111.sub('-', str(pres(cwd)))))) and nsym(target):
            target.rmdir()

def _lenient_json(text):
    with _SV:
        if is_dict((obj := _parse_json((raw := dec_s(text) if is_by(text) else text_of(text))))):
            return obj
    body = raw.strip()
    had = False
    while cf(body).startswith('<think'):
        if (nxt := _rsub('\\A<think\\b.*?</think>\\s*', '', body, count=1, flags=re.S | _RI)) == body:
            raise ValueError('REASONING_TRUNCATED')
        body = nxt.strip()
        had = True
    if not had and '</think>' in cf(body):
        body = _rsub('\\A.*?</think>\\s*', '', body, count=1, flags=re.S | _RI).strip()
    with _SV:
        if is_dict((obj := _parse_json(body))):
            return obj
    ban(_rsearch('<think\\b', body, _RI), 'REASONING_TRUNCATED')
    cand = m[1] if (m := _QR112.fullmatch(body)) else body
    for s in (body, cand):
        with _SV:
            return _parse_json(s)
    dec = json.JSONDecoder()
    for i, ch in enumerate(cand):
        if ch == '{':
            with _SV:
                if is_dict((obj := dec.raw_decode(cand, i)[0])):
                    return obj
    return _parse_json(cand)

def _parse_answer(stdout, backend, *, mode='json'):
    raw = _dec_sig(stdout)
    if mode == 'text':
        return chk(raw, 'empty text response') or {'text': raw}
    if mode == 'opencode-json':
        ans = _lenient_json(ts[-1] if (ts := [t for e in _omp_events(stdout) if geq(e, 'type', 'text') and is_text((t := sub2(e, 'part',
            'text')))]) else '')
    elif backend == 'omp' or mode == 'pi-json':
        ts = []
        for ev in _omp_events(stdout):
            if is_dict((a := ev.get('answer'))) and a:
                return a
            if gin(ev, 'type', _QT19):
                if is_text((b := (gor2(ev, 'message', 'output') or ev.get('result')))):
                    ts.append(b)
                elif is_dict(b) and b.get('role', 'assistant') == 'assistant':
                    ts += (gs(f, 'text') for f in gl(b, 'content') if is_dict(f) and geq(f, 'type', 'text'))
        chk(ts, 'OMP JSON contained no final assistant text')
        ans = (_lenient_json if mode == 'pi-json' else _parse_json)(ts[-1])
    else:
        try:
            w = _parse_json(raw)
        except ValueError:
            if backend != 'agy':
                raise
            ban(lne((res := [it['result'] for ln in raw.splitlines() if (s := ln.strip()).startswith('{') and is_dict((it := _jl(s))) and geq(it, 'event',
                'result') and gt_d(it, 'result')]), 1), 'agy stream-json contained no single result event')
            w = res[0]
        if is_dict(w) and backend in ('agy', *_QT17):
            ban(backend == 'agy' and gs_o(w, 'status').upper() == 'ERROR', 'agy returned error result')
            ans = _parse_json(val) if is_text((val := (w['structured_output'] if backend == 'agy' and gt_d(w, 'structured_output') else nx((w[k]
                for k in (_QT18 if backend == 'agy' else _QT16) if k in w and (backend != 'agy' or vnin(w, k, _QT113))), w)))) else val
        else:
            ans = w
    ban(ndict(ans) or not ans, 'answer is not a nonempty JSON object')
    return ans

def local_url(value):
    url = urlsplit(text_of(value).strip())
    try:
        host = url.hostname
        port = url.port
    except ValueError as exc:
        raise ValueError('invalid provider URL') from exc
    ban(url.scheme != 'http' or host not in LOOPBACK or (not port), 'only canonical localhost HTTP endpoints are permitted')
    ban(url.username or url.password or url.query or url.fragment or any_in(('\\', '//'), url.path) or ('%2f' in url.path.lower())
        or ('..' in url.path.split('/')), 'unsafe provider URL components')
    chk(all(ipaddress.ip_address(sub2(info, 4, 0)).is_loopback for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)),
        'localhost resolved to non-loopback network')
    return url.geturl().rstrip('/')

def _http_time_left(dl):
    if (rem := (dl - mono())) <= 0:
        raise TimeoutError('HTTP model request deadline exceeded')
    return rem

class _DeadlineSock(io.RawIOBase):

    def __init__(self, sock, dl):
        self.sock = sock
        self.dl = dl

    def readable(self):
        return True

    def readinto(self, buf):
        self.sock.settimeout(_http_time_left(self.dl))
        return self.sock.recv_into(buf)

    def sendall(self, data):
        self.sock.settimeout(_http_time_left(self.dl))
        return self.sock.sendall(data)

    def makefile(self, mode='rb'):
        ban(mode != 'rb', 'read-only HTTP socket expected')
        return io.BufferedReader(_DeadlineSock(self.sock.dup(), self.dl))

    def close(self):
        try:
            self.sock.close()
        finally:
            super().close()
_REAL_HTTP_CONN = http.client.HTTPConnection

def _as_port(v):
    try:
        return p if not is_bool(v) and 1 <= (p := int(v)) <= 65535 else None
    except _E_TV:
        return

def _nt_candidate_ports():
    try:
        w32._LAST_TCP_OK = True
        return None if ndict((pids := w32.tcp_listening_pids(loopback_only=False))) or not w32._LAST_TCP_OK else set(pids)
    except Exception:
        return

def _http_json(url, *, payload=None, method=None, timeout=3):
    dl = mono() + max(0.1, min(MAX_TIMEOUT, float(timeout)))
    p = urlsplit(local_url(url))
    if is_nt() and http.client.HTTPConnection is _REAL_HTTP_CONN and (p.hostname in LOOPBACK) and ((cs := _nt_candidate_ports()) is not None) and (p.port not in cs):
        raise ConnectionRefusedError(10061, f'loopback port {p.port} not listening')
    body = enc_u(jdump(payload)) if payload is not None else None
    conn = http.client.HTTPConnection(p.hostname, p.port, timeout=_http_time_left(dl))
    try:
        conn.connect()
        conn.sock = _DeadlineSock(conn.sock, dl)
        conn.request(method or ('POST' if body else 'GET'), p.path or '/', body=body, headers=_JSON_HDRS)
        ban(not 200 <= (resp := conn.getresponse()).status < 300, f'HTTP model response status {resp.status}')
        data = resp.read(MAX_OUTPUT + 1)
        _http_time_left(dl)
    finally:
        conn.close()
    ban(lgt(data, MAX_OUTPUT), 'HTTP model response too large')
    return _parse_json(data)

def call_local_json(url, *, payload=None, method=None, timeout=3, _lifecycle_control=False):
    _mu('GPU_RESERVED_SKYRIM_LIVE', not _lifecycle_control and _hl.vram_fence_active())
    return _http_json(url, payload=payload, method=method, timeout=timeout)

def harness_tools_disabled(spec, argv_base):
    return None if geq(spec, 'tool_isolation', 'documented_no_tools') and (any_in(argv_base, _NO_TOOLS_FLAGS) or _QT15 in zip(argv_base,
        argv_base[1:])) else _QT114

def yaml_subset_guard(lines):
    seen = set()
    path = []
    seq_n = 0
    for line in lines:
        _yaml_unsafe(any_in('\t\r', line) or any_in('"\'', (bare := _YAML_QUOTED.sub('Q', line))))
        if (s := bare.split(' #')[0].strip()) and nsw(s, '#') and s not in _QT14:
            key, sep, val = s[(off := (2 if s.startswith('- ') else 0)):].partition(':')
            depth = len(line) - len((ls := line.lstrip(' ')))
            val = val.strip()
            _yaml_unsafe(_YAML_FLOW.search(key) or (_YAML_FLOW.search(val) and val not in _QT14) or val[:1] in _QT13 or key[:1] in _QT12)
            path = [p for p in path if vlt(p, 0, depth)]
            if off:
                seq_n += 1
                ap(path, depth, f'#{seq_n}')
            if sep:
                rk = ls[off:].partition(':')[0].strip()
                if lgt(rk, 1) and rk[0] == rk[-1] in '"\'':
                    rk = rk[1:-1]
                _yaml_unsafe((full := (*plk(path, 1), rk)) in seen)
                seen |= {full}
                ap(path, depth + off, rk)

def _check_gpu_entry(entry):
    if ng(entry, 'cpu_only'):
        _gpu_guard({})
        _mu('GPU_RESERVED_SKYRIM_LIVE', _hl.vram_fence_active())

def _b_row(name, st, why, ms=(), bill='paid', zh=None, **kw):
    return {**mk('name status reason models reasoning billing', name, st, why, list(ms), [], bill), **({'zh': zh} if zh is not None else {}), **kw}

def _provider_entries(config):
    out = []
    for item in _entry_list(config, 'providers', 'id'):
        if (pid := gstrip(item, 'id')) and (proto := cf(item.get('protocol') or 'openai')) in _QT11:
            cfg = mk('id protocol base_url models supports_vision cpu_only max_tokens enable_thinking', pid, proto, text_of(item.get('base_url')),
                (ms := [m for m in gl(item, 'models') if is_text(m) and m.strip()]), gis(item, 'supports_vision'), _gpu_safe(f'provider:{pid}', config),
                gi0(item, 'max_tokens'), et if is_bool((et := item.get('enable_thinking'))) else None)
            st, why = _QT_P_OK
            try:
                cfg['base_url'] = local_url(cfg['base_url'])
                _check_gpu_entry(cfg)
            except ModelGuardError as exc:
                st = exc.status
                why = exc.reason
            except _E_OV:
                st, why = _QT115
            out.append(_b_row(f'provider:{pid}', st, why, ms, 'http', _ENGINE_ZH.get(pid, pid), supports_vision=cfg['supports_vision'],
                provider_config=cfg))
    return out

def _harness_entries(config):
    out = []

    def nb(p):
        return pn_of(p).rstrip('. ')
    for item in _entry_list(config, 'harnesses', 'name'):
        if is_text((hname := gor2(item, 'name', 'id'))) and (hname := hname.strip()):
            (spec := {**item}).pop('env', None)
            hn = f'harness:{hname}'
            bad = (raw_av := spec.get('argv')) is not None and (nlist(raw_av) or not raw_av or (not allm(is_text, raw_av)))
            se = spec.get('executable')
            argv = list(raw_av or [exe]) if is_text((exe := (None if bad else se or (raw_av[0] if raw_av else hname)))) else []
            if bad or ntext(exe) or cfin(nb(exe), SHELLS) or cfin(nb(argv[0]), SHELLS) or (raw_av and se and cfne(nb(argv[0]),
                nb(exe))) or ('\x00' in j0(argv)) or any((any_in(DANGEROUS_FLAGS, a) for a in argv)):
                out.append(_b_row(hn, *_QT_H_BAD, (), 'subscription', supports_vision=False, harness_config={}))
            else:
                argv[0] = exe
                st, why = _QT116 if not _resolve_cli_executable(hn, exe, config) else harness_tools_disabled(spec, argv) or _QT117
                out.append(_b_row(hn, st, why, gl(spec, 'models'), 'subscription' if gfl(spec, 'paid') else 'paid', reasoning=list(gl(spec, 'thinking')),
                    supports_vision=gb(spec, 'supports_vision'), harness_config={**spec, 'executable': exe, 'argv': argv}))
    return out
_NO_THINK_KW = set()
_CIRCUIT = {}
_LAUNCHER_CACHE = {}
for _c in (_NO_THINK_KW, _CIRCUIT, _LAUNCHER_CACHE):
    register_cache(_c.clear)

def call_provider(entry, prompt, *, model=None, image_bytes=None, mime=None, timeout=40, http_post=_http_json):
    url = local_url(entry['base_url']) + ('/api/chat' if (is_oll := geq(entry, 'protocol', 'ollama')) else '/chat/completions')
    _check_gpu_entry(entry)
    _mu('LOCAL_MODEL_NOT_SELECTED', not (chosen := (model or gor(entry, 'models', [''])[0])))
    clean = _bounded(prompt)
    body = mk('model stream messages', chosen, False, [{'role': 'system', 'content': _SYSTEM_PROMPT}, (um := {'role': 'user', 'content': [
        {'type': 'text', 'text': clean}, {'type': 'image_url', 'image_url': {'url': 'data:{};base64,{}'.format(mime or 'image/png', b64)}}]
        if (b64 := (dec_a(base64.b64encode(image_bytes)) if image_bytes is not None else None)) and (not is_oll) else clean})])
    if is_oll and b64:
        um['images'] = [b64]
    mt = max(2048, gi0(entry, 'max_tokens'))
    tk = 'think' if is_oll else 'chat_template_kwargs'
    body |= {'format': 'json', 'options': {**_OLL_OPT, 'num_predict': mt}} if is_oll else {'temperature': 0, 'max_tokens': mt}
    if url not in _NO_THINK_KW and ((et := entry.get('enable_thinking')) is False or (et is not True and any_in(_THINK_MODEL_TOKENS, cf(chosen)))):
        body[tk] = False if is_oll else _NO_THINK_BODY

    def post():
        return http_post(url, payload=body, timeout=timeout)
    try:
        resp = post()
    except ValueError as exc:
        if tk not in body or not any_in(_BAD_REQ, str(exc)):
            raise
        _check_gpu_entry(entry)
        body.pop(tk, None)
        resp = post()
        _NO_THINK_KW.add(url)
    try:
        content = og((msg := (resp['message'] if is_oll else sub2(resp, 'choices', 0)['message'])), 'content')
    except _E_KTV as exc:
        raise ValueError('invalid provider response') from exc
    has_r = any((og(msg, k) for k in _REAS_KEYS))
    ban(not (is_text(content) and content.strip()) and has_r, 'REASONING_TRUNCATED')
    ban(ntext(content), 'invalid provider response')
    try:
        ans = _lenient_json(content)
    except ValueError:
        ban(has_r and (resp.get('done_reason') if is_oll else og(sub2(resp, 'choices', 0), 'finish_reason')) == 'length', 'REASONING_TRUNCATED')
        raise
    ban(ndict(ans) or not ans, 'provider returned empty JSON object')
    return ans

def _tcp_connectable(host, p, timeout=PROBE_TIMEOUT):
    try:
        with socket.create_connection((host, p), timeout=timeout):
            return True
    except OSError:
        return False

def _port_open(port, timeout=PROBE_TIMEOUT, host='127.0.0.1'):
    try:
        clean_host = strip_s(host).strip('[]')
        return False if (p := _as_port(port)) is None or (is_nt() and clean_host.lower() in LOOPBACK and (cands := _nt_candidate_ports()) is not None
            and p not in cands) else _tcp_connectable(clean_host, p, timeout)
    except _E_OVT:
        return False
_REAL_PORT_OPEN = _port_open

def _unit(v):
    return type(v) in _T_IF and 0 <= v <= 1

def _probe_ports(ports, probe):
    if probe is _REAL_PORT_OPEN and is_nt() and ((cands := _nt_candidate_ports()) is not None):
        pm = {p: np for p in ports if (np := _as_port(p)) in cands}
        live = _probe_ports(pm, lambda p: _tcp_connectable('127.0.0.1', pm[p])) if pm else {}
        return {p: gb(live, p) for p in ports}
    with _Pool(len(ports) or 1) as pool:
        return dict(zip(ports, pool.map(lambda p: bool(probe(p)), ports)))

def _port(url):
    if (sp := urlsplit(url)).hostname:
        with _SV:
            return (p or None) if (p := sp.port) is not None else _SCHEME_PORTS.get(sp.scheme)

def _nemotron_port():
    return _port(NEMOTRON_DECISION_URL)

def _s1_nodes():
    return [('nemotron-decision', NEMOTRON_DECISION_URL, NEMOTRON_DECISION_MODEL), ('piccolo-vl', PICCOLO_VL_URL, PICCOLO_VL_MODEL), ('systemone',
        SYSTEMONE_URL, SYSTEMONE_MODEL)]

def _systemone_extra(settings=None, env=None):
    urls = {}
    for u in filter(None, map(strip_s, _QR118.split(gs_o(nn(env, _env), 'MODOPS_SYSTEMONE_URLS')) + gl(_settings(settings), 'systemone_urls'))):
        with _SOV:
            urls[local_url(u)] = 0
    return [(f'systemone:{_port(u)}', u, '') for u in urls if _port(u) not in _QT10]

def _settings(path=None):
    return as_dict(og(read_json_or(path or LOCAL_SETTINGS), 'models'))

def _catalog_models(path='omp', *, deadline=12, ext=False):
    if not _find(path):
        return []
    try:
        _ensure_omp_profile(ext)
        with _tdir('modops-catalog-', _spr()) as wd:
            res = _process([path, f'--profile={_OMP_PROFILE}', *_OMP_MODELS_ARGS], timeout=deadline, directory=wd)
        if vne(res, 'status', 'OK'):
            return []
        rows = gl(_parse_json(res['stdout']), 'models')
        return [r for r in rows if is_dict(r) and r.get('kind', 'chat') == 'chat' and gt_s(r, 'selector') and gt_s(r, 'provider')] if lle(rows,
            2000) else []
    except Exception:
        return []

def _omp_provider_urls(path=None):
    result = {}
    try:
        ban(any_in('\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029', (txt := rtext_s(Path(path or Path.home() / '.omp/agent/models.yml')).replace('\r\n', '\n'))),
            'NL')
        yaml_subset_guard((lines := txt.split('\n')))
    except (*_E_OUV, ModelGuardError):
        return {}
    inside = seen_p = prov = subk = None
    seen_pr = set()
    bd = 999
    for line in lines:
        if (ls := (raw := line.split(' #', 1)[0].rstrip()).lstrip(' ')) and vne(ls, 0, '#'):
            if (d := (len(raw) - len(ls))) % 2 or d > bd:
                return {}
            bd = 999
            if not d:
                if ls != '---' or seen_p:
                    k0, sep0, rest0 = ls.partition(':')
                    if not sep0 or (rest0 and vne(rest0, 0, ' ')) or nfm(_QR119, k0 + ':') or (k0 == 'providers' and (seen_p or rest0.strip())):
                        return {}
                    if (inside := k0 == 'providers'):
                        seen_p = True
                    prov = subk = None
            elif inside:
                if d == 2:
                    if nfm(_QR119, ls) or (prov := ls[:-1]) in seen_pr:
                        return {}
                    seen_pr |= {prov}
                    subk = None
                elif not prov or ((d > 4 or veq(ls, 0, '-')) and subk in (None, 'baseUrl')):
                    return {}
                else:
                    inner = ls
                    while inner[:2] in ('-', '- '):
                        inner = inner[1:].lstrip(' ')
                    sq = inner != ls
                    if inner:
                        k, sep, rest = inner.partition(':')
                        top4 = d == 4 and not sq
                        if vin(inner, 0, '?!&*') or (not sq and ((d == 4 and nfm(_QR119, k + ':')) or not sep or (rest and vne(rest, 0, ' ')))):
                            return {}
                        if sep and (not rest or veq(rest, 0, ' ') or k[:1] in '\'"'):
                            if not (ks := k.strip(' \'"')) or any_in('\'"\\!&* ', ks):
                                return {}
                            if top4:
                                subk = ks
                            if ks == 'baseUrl':
                                bd = len(raw) - len(inner)
                                try:
                                    if lge((u := rest.strip()), 2) and u[0] == u[-1] in '\'"':
                                        u = u[1:-1]
                                    u = local_url(ban(any_in('\'"\\', u), 'Q') or u)
                                    if top4:
                                        result[prov] = None if prov in result else u
                                except _E_OV:
                                    result[prov] = None
    return {k: v for k, v in result.items() if v}

def _allowed_provider(provider, config, provider_urls=None):
    return True if provider == 'openai-codex' else is_text(provider) and provider.endswith('-local') and gb(_omp_provider_urls() if provider_urls is None else provider_urls, provider)

def _omp_model_guard(selector, catalogue_provider, config, provider_urls=None):
    _model_selector(selector)
    provider, sep, _ = selector.partition('/')
    _mp('PROVIDER_MISMATCH', not sep or provider != catalogue_provider)
    _mp('PAID_API_PROVIDER_NO_OWNER_APPROVAL', not _allowed_provider(provider, config, provider_urls) and (provider.endswith('-local')
        or not _omp_has_oauth_login(provider, '%')))
    _mu('ISOLATED_NO_AUTH', provider == 'openai-codex' and not _omp_has_oauth_login(provider))
    _mu('GPU_RESERVED_CPU_ONLY_UNVERIFIED', provider.endswith('-local') and not _gpu_safe(selector, config))
    return provider

def _gpu_safe(selector, config):
    return is_seq((safe := gt(config, 'cpu_only_models'))) and selector in safe

def _gpu_guard(config, *keys):
    keys += _PI_NAMES if set(keys) & set(_PI_NAMES) else ()
    _mu('GPU_RESERVED_CPU_ONLY_UNVERIFIED', nany(_gpu_safe(k, config) for k in keys) and skyrim_live())

def _is_pi(*names):
    return any((nis(n, tuple) and stcf(n) == 'pi' for n in names))
_PI_COMPAT_KEYS = frozenset(qa_table('models')['pi_compat_keys'])

def _model_has_vision(mid, kind=''):
    return any((geq(x, 'id', kind) and x.get('supports_vision') for x in _LAUNCHERS.values())) if not (text := text_of(mid)) else nrx(_TEXT_ONLY_MODEL_RX,
        text) and rx_b(_VISION_MODEL_RX, text)

def _pi_providers():
    out = {}
    provs = {}
    with _SE:
        if fsz((path := (Path.home() / '.pi/agent/models.json'))) <= 65536 and _no_link_chain(path):
            provs = {**read_json(path)['providers']}
    for pid, p in provs.items():
        with _SE:
            rows = []
            for m in p['models']:
                if _safe_sel(f"{pid}/{(_c0 := m['id'])}"):
                    rows.append({**mk('id name reasoning input', str(_c0), str((_c1 := m.get)('name') or _c0), gis(m, 'reasoning'),
                        _TXT_IMG[:1 + ('image' in gt(m, 'input'))]), **{k: m[k] for k in _QT9 if is_int(_c1(k))},
                        **{fk: sc for fk, ks, ex in (('compat', _PI_COMPAT_KEYS, is_bool), ('thinkingLevelMap', REASONING, lambda v: v is None))
                        if (sc := {k: v for k, v in gd(m, fk).items() if k in ks and (ex(v) or (is_text(v) and _safe_sel(v)))})}})
            if rows and veq(p, 'api', 'openai-completions'):
                out[pid] = mk('baseUrl api apiKey models', local_url(p['baseUrl']), p['api'], 'local', rows)
    return out

def _pi_models(kind='text'):
    return [f"{p}/{m['id']}" for p, v in _pi_providers().items() for m in v['models'] if kind in m['input']]

def _pi_isolate(args, workdir, config, *keys):
    providers = _pi_providers()
    kind, _, mid = text_of(keys[-1]).partition('/')
    if kind not in providers and kind in _LIVE_ENGINES:
        providers[kind] = mk('baseUrl api apiKey models', sub2(_LIVE_ENGINES, kind, 0), 'openai-completions', 'local', [mk('id name reasoning input', mid,
            mid, False, ['text'])])
    write_json((agent := Path(workdir, 'pi-agent')) / 'models.json', {'providers': providers})
    args[(at := args.index('-p') + 1 if '-p' in args else 1):at] = ['--agent-dir', str(agent), '--offline']
    if _ext(config):
        import _winapi
        if vnin(keys, -1, _pi_models()) and vnin(keys[-1].partition('/'), 0, _LIVE_ENGINES):
            _mp('PROVIDER_MISMATCH')
        args[:] = ['--no-builtin-tools' if a == '--no-tools' else a for a in args if a != '--offline']
        for src in (p for g in _PI_OPEN for p in (Path.home() / '.pi/agent').glob(g)):
            if not os.path.lexists((dst := (agent / src.name))):
                if isd(src):
                    _winapi.CreateJunction(str(src), str(dst)) if is_nt() else dst.symlink_to(src, target_is_directory=True)
                elif isf(src):
                    shutil.copyfile(src, dst)
    _gpu_guard(config, *keys)

def _local_order(ids):
    return sk((i for i in ids if nrx(_QR121, i)), lambda i: ((s := max(map(float, _QR120.findall(cf(i))), default=0)) > 40, -s, i))

def _best(ids):
    return max(ids, default='', key=lambda i: (-next((n for n, f in enumerate(_QT122) if _rsearch(f, i))), lmap(int, _QR123.findall(i)), i))

def _own_port_engines():
    from modops_stability import _toolhelp_processes
    return {port: pids[p] for port, ps in tbl.items() for p in ps if p in pids} if (pids := {pid: k for pid, (_,
        exe) in _toolhelp_processes().items() if (k := _ENG_PROCS.get(cf(exe)))}) and is_nt() and (tbl := w32.tcp_listening_pids()) and w32._LAST_TCP_OK else {}

def _harness_row(name, config, *, raw, local_ids, ask, light, profile_dir, up):
    row = _b_row(name if name in _BUILT_IN else f'harness:{name}', 'AVAILABLE', 'FOUND_ON_PATH', [DEFAULT_MODELS[name], 'sonnet',
        'haiku'] if name == 'claude-cli' else (), 'local' if (spec := HARNESSES[name]).get('local') else 'subscription', spec['zh'], reasoning=list(REASONING if name == 'omp' else REASONING[2:7] if name == 'claude-cli' else ()))
    if 'argv' in spec:
        upd_k(row, 'harness_config supports_vision', _shipped(name), gis(spec, 'supports_vision'))
    if name == 'omp':
        row['login_hint'] = _OMP_LOGIN_HINT

    def off(st, rsn):
        return {**row, 'status': st, 'reason': rsn}
    if not (exe := _resolve_cli_executable(row['name'], spec['exe'], config)):
        return off('UNAVAILABLE', 'NOT_INSTALLED')

    def run_sp(k):
        return _process([*_exl(exe), *spec[k]], timeout=MAX_TIMEOUT, directory=_spr())
    if name == 'agy':
        row['models'] = glist((rec := _agy_record(profile_dir, None, config)), 'models')
        return off('UNSAFE_TOOLS', 'AGY_CANARY_FAILED' if rec else 'AGY_CANARY_NOT_VERIFIED') if not _agy_verified(profile_dir,
            config=config) else off('UNAVAILABLE', 'INSTALLED_NOT_PROBED') if light else {**row, 'reason': 'ISOLATION_CANARY_VERIFIED'}
    if name == 'omp':
        urls = {}
        problem = None
        if not light:
            try:
                urls = _omp_urls(config)
            except ModelGuardError as exc:
                problem = exc
        ms = row['models']
        for m in raw:
            if is_dict(m) and gt_s(m, 'provider') and gt_s(m, 'selector'):
                sel, prov = gv(m, 'selector provider')
                st, why = _QT_OMP_OK
                try:
                    _omp_model_guard(sel, prov, config, urls)
                except ValueError:
                    st, why = _QT126
                except ModelGuardError as exc:
                    st = exc.status
                    why = exc.reason
                ap_d(ms, 'id provider status reason thinking billing', sel, prov, st, why, keep(gseq(m, 'thinking'), REASONING),
                    'subscription' if prov == 'openai-codex' else 'local' if prov.endswith('-local') else 'paid')
        return off(problem.status, problem.reason) if problem else row if amap(_av, ms) else off('UNAVAILABLE',
            'INSTALLED_NOT_PROBED' if light else 'NO_MODELS_IN_ISOLATED_PROFILE' if not ms else 'NO_SAFE_ISOLATED_MODELS' if _omp_has_oauth_login() else 'ISOLATED_NO_AUTH')
    if spec.get('local'):
        if name == 'pi':
            provs = _pi_providers()
            pi_ids = [f"{p}/{m['id']}" for p, v in provs.items() if light or up(_port(v['baseUrl'])) for m in v['models']]
            if not light and (live_p := {_port(u): set(ms) for u, ms in _LIVE_ENGINES.values() if ms}):
                pi_ids = sk(pi_ids, lambda i: bool((lm := gt(live_p, _port(gs(gd(provs, (p_ := i.partition('/'))[0]), 'baseUrl'))))) and vnin(p_, 2, lm))
            local_ids = pi_ids + local_ids
        ms = row['models'] = []
        why = 'LOCAL_PORT_CLOSED'
        for m in local_ids:
            try:
                _gpu_guard(config, row['name'], m)
                ms.append(m)
            except ModelGuardError as exc:
                why = exc.reason
        if name == 'opencode':
            oc_rows = None
            if ask:
                me = _exe_id(exe)
                with _SS:
                    known, cached, until = _state()['opencode']
                    if known == me and time.time() < until:
                        oc_rows = cached
                if oc_rows is None:
                    oc_rows = []
                    for mid, doc in _QR124.findall(dec_r((out := run_sp('models'))['stdout'])):
                        try:
                            if _safe_sel(mid) and not ((free := gg(gmap(_jl(doc), 'cost'), 'input output') == _QT125) and mid.startswith('opencode/')):
                                ap_d(oc_rows, 'id billing status reason', mid, 'subscription' if free else 'paid', 'AVAILABLE', 'LISTED')
                        except (ValueError, AttributeError):
                            pass
                    if veq(out, 'status', 'OK'):
                        _state(lambda d: d.update(opencode=[me, oc_rows, time.time() + 86400]))
            row['models'] = [mk('id billing status reason', i, 'local', 'AVAILABLE', 'LOCAL') for i in ms] + (oc_rows or [])
        return {**row, 'reason': 'DOCUMENTED_NO_TOOLS'} if row['models'] else off('UNAVAILABLE', why)
    if 'status' in spec and ask:
        me = _exe_id(exe)
        old = said = ''
        with _SS:
            known, s0, until = sub2(_state(), 'signed', name)
            if known == me:
                old = s0
            if old and max(time.time(), _login_time(name) + 3600) < until:
                said = old
        if not said:
            if (said := nx((k for k in _QT31 if _rsearch(spec[k], cf(dec_r((out := run_sp('status'))['stdout'] + out['stderr'])))), '')) in _QT30:
                _state(lambda d: upd_d(d, 'signed', {name: [me, said, time.time() + 3600]}))
            said = said or old
        if said == 'out':
            return off('UNAVAILABLE', 'SIGNED_OUT')
        if said != 'free':
            upd_k(row, 'billing reason', 'paid', 'SIGNED_IN_WITH_KEY' if said else 'SIGN_IN_UNKNOWN')
    return row

def _shipped(name):
    return mku((h := HARNESSES[name]), 'executable argv context_disabled stdin output', (e := h['exe']), [e, *h['argv']], True, h.get('stdin', 'none'),
        h.get('output', 'json'))

def detect(*, settings=None, include_models=True, model_catalog=None, port_probe=None, profile_dir=None, light=False):
    try:
        config = _settings(settings)
        ask = include_models and (not light)
        probe = port_probe or _port_open
        raw = model_catalog if model_catalog is not None else _catalog_models(ext=_ext(config)) if ask else []
        s1 = _s1_nodes() + _systemone_extra(settings)
        engines = {r[0]: r[1:] for r in LOCAL_ENGINES}
        if not _no_cfg():
            for key in _QT3:
                for raw_u in _QR118.split(gs(_env, key)):
                    with _SOV:
                        url = local_url('http://' + raw_u.strip().removeprefix('http://').replace('0.0.0.0', '127.0.0.1', 1))
                        engines.setdefault((p := _port(url)), (f'local-{p}', *(('ollama', url) if key == 'OLLAMA_HOST' else ('openai',
                            url if urlsplit(url).path else url + '/v1'))))
        s1_ports = {p for _, u, _ in s1 if (p := _port(u))}
        if ask and not port_probe:
            try:
                for port, kind in _own_port_engines().items():
                    if port not in s1_ports and (engines.get(port) or ('',))[0] != kind:
                        engines[port] = [kind, 'ollama' if (ol := kind == 'ollama') else 'openai',
                            f'http://127.0.0.1:{port}' + ('/api/v1' if kind == 'lemonade' else '/v1' * (not ol))]
            except _E_OSUBV:
                pass
        probed = _probe_ports([*engines, *s1_ports], probe)
        taken = plks((items := _entry_list(config, 'providers', 'id')), 'id')
        urls = {gs_o(i, 'base_url').rstrip('/') for i in items}
        for port, (kind, proto, url) in engines.items():
            if probed[port] and kind not in taken and url not in urls:
                if (found := _local_order(probe_local_models(url, proto)) if ask else []) or not ask:
                    ap_d(items, 'id protocol base_url models supports_vision', kind, proto, url, found,
                        any(_model_has_vision(m, kind) for m in found or ('',)))
                    taken |= {kind}
        providers = _provider_entries({**config, 'providers': items})
        live = [(r, urlsplit(sub2(r, 'provider_config', 'base_url'))) for r in providers if _av(r)]
        up = _probe_ports(plk(live, 1),
            lambda u: probed[p] if (p := u.port) in probed else port_probe(p) if port_probe else _port_open(p, host=u.hostname))
        for r, u in live:
            if nv(up, u):
                upd_k(r, 'status reason', 'UNAVAILABLE', 'LOCAL_PORT_CLOSED')
        _LIVE_ENGINES.clear()
        _LIVE_ENGINES.update({r['name'][9:]: ((pc := r['provider_config'])['base_url'] + '/v1' * veq(pc, 'protocol', 'ollama'),
            r['models']) for r in providers if _av(r)})
        local_ids = [f'{k}/{m}' for k, (_, ms) in _LIVE_ENGINES.items() for m in ms]
        own = _harness_entries(config)
        own_n = plks(own, 'name')

        def harness(name):
            try:
                return _harness_row(name, config, raw=raw, local_ids=local_ids, ask=ask, light=light, profile_dir=profile_dir, up=probe)
            except _E_ST as exc:
                return _b_row(name if name in _BUILT_IN else f'harness:{name}', 'UNAVAILABLE', 'DETECT_' + ename(exc), (), 'paid', sub2(HARNESSES, name,
                    'zh'))
        backends = [harness(n) for n in HARNESSES if f'harness:{n}' not in own_n] + [_b_row(f'harness:{n}', *_QT_H_BAD, (), 'paid', zh,
            note=why) for n, (zh, exe, why) in vit(PRESETS, 'harnesses_out') if ask and _find(exe)]
        for name, u, mid in s1[2:3] + s1[:2] + s1[3:]:
            st, why = _QT_S1_DOWN
            if probed[_port(u)]:
                if light:
                    why = 'PORT_OPEN_HEALTH_NOT_QUERIED'
                else:
                    try:
                        if (ready := is_dict((h := _http_json(u + '/health', timeout=HEALTH_TIMEOUT))) and (geq(h, 'status', 'ready') and geq(h,
                            'device', 'cpu') and geq(h, 'model', mid) if name == 'systemone' else gin(h, 'status', _QT4045)
                            and h.get('device', 'cpu') == 'cpu')) and not mid and _safe_sel((m := gs_o(h, 'model'))):
                            mid = m
                        st, why = _QT128 if ready else _QT129
                    except _E_OV:
                        why = 'HEALTH_QUERY_FAILED'
            backends.append(_b_row(name, st, why, [mid] if mid else (), 'local', _QT990.get(name, 'System One')))
        backends += providers + own
        for row in backends:
            if _av(row) and (why := (_resting(row['name']) or (veq(row, 'billing', 'paid') and not _paid_limit(config)
                and 'PAID_OFF'))):
                upd_k(row, 'status reason', 'UNAVAILABLE', why)
        jobs = _job_order(config, backends)
        if ask:
            with _SS:
                st_d = _state()
                if (lack := {r['name']: r['reason'] for r in backends if veq(r, 'reason', 'SIGNED_OUT') and vin(r, 'name', gd(st_d, 'signed'))
                    or (not by_vin(lflt(_av, backends), 'name', plks(jobs['translate'], 'backend'))
                    and veq(r, 'reason', 'QUOTA_EXHAUSTED'))}) != gd(st_d, 'lack'):
                    _state(lambda d: d.update(lack=lack))
        return mk('schema backends jobs allow_harness_extensions model_count', 'modops.models.v1', backends, jobs, _ext(config), sum(map(len,
            plki(backends, 'models'))))
    except Exception as exc:
        return mk('schema backends jobs model_count error', 'modops.models.v1', [], _job_order({}), 0, 'DETECT_' + ename(exc))

def status_line(listing):
    try:
        avail = plk_geq((rows := [r for r in gt(listing, 'backends') if is_dict(r) and gt_s(r, 'name')]), 'name', 'status', 'AVAILABLE')
        unchk = [r['name'] for r in rows if not _av(r) and gin(r, 'reason', _NOT_PROBED)]
        text = '[models] optional backends available: ' + (jc(avail)
            or 'none') + ('; installed, checked on use: ' + jc(unchk) if unchk else '') + '; unavailable: ' + (jc(r['name'] for r in rows if vnin(r,
            'name', avail + unchk) and gne(r, 'reason', 'NOT_INSTALLED')) or 'none') + ('; discovery ' + vs(listing,
            'error')[:60] if listing.get('error') else '')
    except Exception as exc:
        text = f'[models] optional backends unknown ({ename(exc)})'
    return text + ' (optional; go and QA verdicts do not depend on them; sign-in is an owner action)'

def go_status_line(profile_dir=None, *, port_probe=None):
    try:
        return status_line(detect(include_models=False, light=True, profile_dir=profile_dir, port_probe=port_probe))
    except Exception as exc:
        return status_line({'backends': [], 'error': ename(exc)})

def _job_order(config, rows=()):
    own = gad(config, 'jobs')
    more = []
    by_name = {gnm(r): r for r in rows}
    for r in rows:
        if _av(r) and (nm := r['name']) not in _QT7 and nm not in DEFAULT_MODELS and nsw(nm, 'systemone:'):
            if amap(is_dict, (ms := r['models'])):
                for b, rk in _RANK.items():
                    if (ids := plk(by_veq(lflt(_av, ms), 'billing', b), 'id')):
                        ap(more, rk, {'backend': nm, 'model': ids[0] if b == 'local' else _best(ids)})
            else:
                ap(more, _RANK[r['billing']], {'backend': nm, **({'model': ms[0]} if ms else {})})
    vis_more = []
    pi_img = set(_pi_models('image') if any_in(_PI_NAMES, by_name) else ())
    for rank, item in more:
        if gb((r := gmap(by_name, (bn := item['backend']))), 'supports_vision'):
            if (ip := bn in _PI_NAMES) or (bn.startswith('provider:') and r.get('models')):
                if (img_m := nx((m for m in gt(r, 'models') if is_text(m) and (m in pi_img if ip else _model_has_vision(m, bn[9:]))))):
                    ap(vis_more, rank, {**item, 'model': img_m})
            else:
                ap(vis_more, rank, item)
    return {job: sk([{'backend': i} if is_text(i) else pick_in(i, _QT991) for _, i in sk([(0, i) for i in own[job]] if gt_l(own, job) else [(_RANK['paid']
        if geq(gmap(by_name, i if is_text(i) else i['backend']), 'billing', 'paid') else 0, i) for i in DEFAULT_ORDERS[job]]
        + (vis_more if job == 'vision' else more), ig(0)) if is_text(i) or (is_dict(i) and gt_s(i, 'backend'))],
        lambda i: (veq(i, 'backend', 'none'), vne(i, 'backend', config.get('first')))) for job in MODEL_JOBS}

def _row(listing, name):
    return nx((r for r in gt(listing, 'backends') if geq(r, 'name', name)))

def _model_row(row, model):
    return nx((m for m in gt(row or {}, 'models') if is_dict(m) and (geq(m, 'id', model) or (not model and _av(m)))))

def _backend_status(listing, backend, model):
    return _QT131 if not (row := _row(listing, backend)) else _QT132 if backend == 'agy' and _av(row) and model and row.get('models') and (model
        not in row['models']) else (row['status'], gs(row, 'reason')) if backend != 'omp' or vin(row, 'status', _QT6) else (wanted['status'],
        gs(wanted, 'reason')) if (wanted := _model_row(row, model)) else ('UNAVAILABLE', gs(row, 'reason') if ng(row, 'models') else 'MODEL_NOT_IN_CATALOG')

def _live_block(target, model):
    return _QT_CIRCUIT if g0(_CIRCUIT, ((canon := ('harness:pi' if target == 'pi' else target)), model
        or '')) > mono() else _said(why) if (why := _resting(_rest_key(canon, model))) else None

def run(job, prompt, *, backend=None, model=None, thinking=None, settings=None, profile_dir=None, timeout=40, listing=None, runner=None,
    http_post=_http_json, deadline_monotonic=None):
    real = runner is None
    rkw = mk('settings profile_dir timeout runner http_post deadline_monotonic', settings, profile_dir, timeout, runner, http_post, deadline_monotonic)
    start = time.perf_counter()
    target = backend or ''
    digest = clean = ''
    blocked = can_fb = None
    req_model = model
    req_thinking = thinking

    def done(ans, mid):
        return mk('ok status backend job model answer seconds error', True, 'OK', target, job, mid, ans, r3(time.perf_counter() - start), None)

    def fail(status, why):
        return mk('ok status backend job model error answer', False, status, target, job, model, str(why)[:240], None)

    def _cap_dl():
        if deadline_monotonic is None:
            return float(timeout)
        if (rem := (deadline_monotonic - mono())) <= 0:
            raise ModelGuardError('ERROR', 'TIMEOUT')
        return min(float(timeout), rem)

    def _pick(lst):
        first_blk = None
        for entry in [{'backend': backend}] if backend else gl(gd(lst, 'jobs'), job):
            if (name := entry['backend']) in _PI_NAMES:
                name = nx((n for n in _PI_NAMES if _row(lst, n)), name)
            r0 = _row(lst, name)
            ch = req_model or entry.get('model') or gs(DEFAULT_MODELS, name) or og(_model_row(r0, ''), 'id') or nx(filter(is_text, gt(r0 or {}, 'models')),
                '')
            if name == 'agy' and not req_model and og(r0, 'models'):
                ch = _pick_agy_model(ch, r0['models'])
            st, rsn = _backend_status(lst, name, ch)
            if st == 'AVAILABLE':
                it = (name, ch, req_thinking or entry.get('thinking'))
                if real and not backend and (lb := _live_block(name, ch)):
                    first_blk = first_blk or (*it, lb)
                else:
                    return ((*it, None), 0)
            elif backend:
                return ((name, ch, req_thinking, (st, rsn)), 0)
        return (None, first_blk)
    try:
        ban(job not in MODEL_JOBS, 'unknown model job')
        timeout = _cap_dl()
        clean = _bounded(prompt)
        config = _settings(settings)
        digest = sha256_bytes(enc_u(clean))
        target, model, thinking, blocked = (p := _pick((listing := detect(settings=settings, profile_dir=profile_dir)
            if listing is None else listing)))[0] or p[1] or (backend or '', model or '', thinking, _QT133)
        if model:
            _model_selector(model)
        row = _row(listing, target) or {}
        if target == 'pi':
            target = 'harness:pi'
        if not blocked and real:
            if (lb := _live_block(target, model)):
                blocked = lb
            elif geq(_model_row(row, model) or row, 'billing', 'paid'):
                _take_paid_call(config)
        is_h = target.startswith('harness:')
        if blocked:
            result = fail(*blocked)
        elif target.startswith('provider:'):
            _mu('UNKNOWN_BACKEND', not (pcfg := (row.get('provider_config') or nx((p['provider_config'] for p in _provider_entries(config)
                if veq(p, 'name', target))))))
            result = done(call_provider(pcfg, clean, model=model, timeout=_cap_dl(), http_post=http_post), model or nx(iter(gseq(pcfg, 'models'))))
        elif (s1 := nx((n for n in _s1_nodes() + _systemone_extra(settings) if veq(n, 0, target)))):
            if job != 'choice':
                result = fail('UNAVAILABLE', 'SYSTEMONE_CHOICE_SCORE_ONLY')
            else:
                ban(ndict((data := http_post(s1[1] + '/v1/systemone', payload=mk('state questions model', _S1_CHOICE_STATE,
                    {'answer': (q := mk('type instructions criteria', 'choice', clean, _S1_CHOICE_CRIT))}, (s1m := s1[2]) or model),
                    timeout=_cap_dl()))) or (s1m and gne(data, 'model', s1m)) or not __import__('modops_systemone')._valid_answer(q,
                    (choice := g2(data, 'answers', 'answer')), strict=False), 'System One choice response invalid')
                result = done(choice, data.get('model'))
        else:
            timeout = _clamp_to(timeout)
            hcfg = env = None
            _ms('AGY_CANARY_NOT_VERIFIED', target == 'agy' and not _agy_verified(profile_dir, config=config))
            if target == 'omp':
                _mu('MODEL_NOT_IN_CATALOG', ndict((chosen := model and _model_row(row, model))))
                omp_provider = _omp_model_guard(model, chosen.get('provider'), config, _omp_urls(config))
            _mu('UNKNOWN_BACKEND', is_h and not (hcfg := (row.get('harness_config') or nx(h.get('harness_config') for h in _harness_entries(config)
                if veq(h, 'name', target)) or (_PI_HARNESS if target == 'harness:pi' else None))))
            with _tdir('modops-prompt-', _safe_prompt_root(context_disabled=target in _QT300 or og(hcfg, 'context_disabled'),
                check_claude_memory=target == 'claude-cli')) as workdir:
                wtext((ppath := Path(workdir, 'prompt.txt')), (ptext := _SYSTEM_PROMPT + '\n\n' + clean))
                ban(thinking and target in ('claude-cli', 'omp', 'harness:pi') and thinking not in (REASONING[2:7] if target == 'claude-cli'
                    else REASONING), f'unsupported {target} reasoning level')
                if target == 'claude-cli':
                    args = ['claude', '-p', '--model=' + (model or 'opus'), *_CLAUDE_RUN_HEAD, *_claude_lock(config), *(_CLAUDE_FB if model
                        and '-' in model else ()), *_opt('--effort', thinking)]
                elif target == 'omp':
                    args = _omp_argv('omp', workdir, model, timeout, config, *_opt('--thinking', thinking), '@' + str(ppath))
                elif is_h:
                    raw = gl(hcfg, 'argv') or [gs(hcfg, 'executable')]
                    kind, mid = s_m.split('/', 1) if '/' in (s_m := text_of(model)) else ('', s_m)
                    _mu('INVALID_MODEL_SELECTOR', mid.startswith('-'))
                    base = _LIVE_ENGINES.get(kind, ('',))[0] or g2((pr := _row(listing, f'provider:{kind}') or {}), 'provider_config',
                        'base_url') or gs(pr, 'base_url')
                    _mu('LOCAL_PORT_CLOSED', not base and ('{root}' in (tb := j1(raw) + ' ' + gs_s(hcfg, 'env')) or ('{providers}' in tb
                        and kind in _ENGINE_ZH)))
                    subs = mk('{prompt_file} {model} {id} {root} {folder} {providers} {prompt}', str(ppath), model or '', mid, base.removesuffix('/v1'),
                        workdir, _jd({kind: mk('npm options models', '@ai-sdk/openai-compatible', {'baseURL': base, 'apiKey': 'local'},
                        {mid: {}})} if base else {}), ptext)

                    def fill(t):
                        return _QR135.sub(lambda m: subs[m[0]], t)
                    args = lmap(fill, raw if model else _drop_empty_model(raw))
                    env = {k: fill(v) for k, v in gmit(hcfg, 'env')} or None
                    if target == 'harness:pi' and thinking:
                        args = [args[0], '--thinking', thinking, *(a for i, a in enumerate(args[1:], 1) if a != '--thinking' and nsw(a, '--thinking=')
                            and vne(args, i - 1, '--thinking'))]
                    timeout = min(timeout, float(hcfg.get('timeout', timeout)))
                elif target == 'agy':
                    _mu('AGY_CMDLINE_TOO_LONG', lgt(_l2c((args := _agy_argv('agy', timeout, model, ptext))), 30000))
                elif target == 'codex-cli':
                    args = ['codex', *_CODEX_LOCK, *_opt('--model', model), '-']
                else:
                    raise ValueError('unsupported model backend')
                args = _open_args(args, config)
                if not (exe := _resolve_cli_executable(target, args[0], config)):
                    can_fb = target == 'harness:pi'
                    out = st_r('UNAVAILABLE', 'NO_DIRECT_SAFE_EXECUTABLE')
                else:
                    if _is_pi(args[0], exe):
                        _pi_isolate(args, workdir, config, target, model)
                    args[0:1] = _exl(exe)
                    _mu('CMDLINE_TOO_LONG', is_nt() and lgt(_l2c(args), 30000))
                    can_fb = True
                    out = (runner or _process)(args, prompt=ptext if target in ('claude-cli', 'codex-cli') or geq(hcfg or {}, 'stdin', 'prompt') else '',
                        timeout=_cap_dl(), directory=workdir, environment=env)
                if (sf := _claude_stdout_failure(out.get('stdout')) if target == 'claude-cli' else None) or vne(out, 'status', 'OK'):
                    result = fail(*(_said(sf) if (sf := (sf or _stderr_failure(out.get('stderr')))) else (out['status'], out.get('reason'))))
                else:
                    so = out['stdout']
                    if target == 'omp':
                        _verify_omp_route(so, model, omp_provider, _ext(config))
                    if is_text((mode := (gor2(hcfg or {}, 'output_format', 'output') or 'json'))) and mode.startswith('json:'):
                        ans = _parse_json(so)
                        for field in mode[5:].split('.'):
                            ban(ndict(ans) or field not in ans, 'missing JSON path')
                            ans = ans[field]
                        ban(ndict((ans := _lenient_json(ans) if is_text(ans) else ans)), 'expected JSON object')
                    else:
                        ans = _parse_answer(so, target, mode=mode)
                    result = done(ans, model)
    except ModelGuardError as exc:
        result = fail(exc.status, exc.reason)
    except Exception as exc:
        result = fail('ERROR', ename(exc))
    if real and (err := result.get('error')):
        if err in _REST_S and not _resting((key := _rest_key(target, model))):
            _rest(key, err)
        elif err == 'RATE_LIMITED':
            _CIRCUIT[target, model or ''] = mono() + 30.0
    with _SE:
        result.setdefault('seconds', r3(time.perf_counter() - start))
        _log(profile_dir, mk('job backend model prompt_sha256 prompt_size seconds ok status error', job, target, model, digest, len(enc_u(clean)),
            *gv(result, 'seconds ok status'), result.get('error')))
    if real and not (backend or blocked) and vin(result, 'error', _REST_S) and _resting(_rest_key(target,
        model)) and (nx_l := nx((l for c in (listing, None) if _pick((l := c or detect(settings=settings, profile_dir=profile_dir)))[0]))):
        return run(job, prompt, model=req_model, thinking=req_thinking, listing=nx_l, **rkw)
    if can_fb and nv(result, 'ok') and is_h and 'TIMEOUT' not in vs(result, 'error'):
        kind, _, mid = text_of(model).partition('/')
        pk = f'provider:{kind}'

        def fb_run(l):
            return run(job, prompt, backend=pk, model=mid, listing=l, **rkw)
        if (kind in _LIVE_ENGINES and (fb := fb_run(listing)).get('ok')) or ((bu := og(_pi_providers().get(kind), 'baseUrl'))
            and (fb := fb_run({**listing, 'backends': [_b_row(pk, 'AVAILABLE', 'PI_FALLBACK', (ms := [mid] if mid else []), 'http',
            provider_config=mk('id protocol base_url models cpu_only', kind, 'openai', bu, ms, _gpu_safe(pk, config))),
            *by_vne(gt(listing, 'backends'), 'name', pk)]})).get('ok')):
            return fb
    return result

def _drop_empty_model(argv):
    drop = {i + k for i, a in enumerate(argv) if a == '--model' and argv[i + 1:i + 2] in _EMPTY_M for k in _QT136}
    return [a for i, a in enumerate(argv) if i not in drop and a not in _QT5]

def _classify_limit_text(text):
    return 'SIGNED_OUT' if any_in(_SIGNED_OUT_TOKENS, (low := cf(text))) else 'QUOTA_EXHAUSTED' if any_in(_QUOTA_TOKENS,
        low) else 'RATE_LIMITED' if any_in(_RATE_TOKENS, low) else None

def _stderr_failure(stderr):
    return _classify_limit_text(dec_r(stderr)) if is_by(stderr) and stderr else None

def _claude_stdout_failure(stdout):
    text = ''
    try:
        text = dec_s(stdout) if is_by(stdout) and lle(stdout, MAX_OUTPUT) else ''
    except UnicodeError:
        pass
    for i, chunk in enumerate((text, *text.splitlines())):
        with _SV:
            if is_dict((ev := _jl(chunk))) and gis(ev, 'is_error') and (not i or geq(ev, 'type',
                'result')) and (c := _classify_limit_text(j1((str(v) for v in map(ev.get, _QT4) if isinstance(v, (str, dict)))))):
                return c
_PI_NAMES = _QT137
_PI_HARNESS = _shipped('pi')

def probe_local_models(base_url, protocol='openai', *, timeout=1.5, http_get=None):
    base = local_url(base_url)
    url, lk, ik = (base + '/api/tags', 'models', 'name') if protocol == 'ollama' else (base + ('/models' if base.endswith('/v1') else '/v1/models'),
        'data', 'id')
    try:
        rows = (http_get or (lambda u: _http_json(u, timeout=timeout)))(url).get(lk)
    except Exception:
        return []
    return sorted({n for r in rows if is_text((n := og(r, ik))) and _safe_sel(n)} if is_list(rows) else ())

def _no_link_chain(path, stop=None):
    cur = Path(path)
    lim = Path(stop) if stop is not None else None
    while True:
        try:
            if cur.is_symlink() or gaf(os.lstat(cur), 'st_file_attributes') & 1024:
                return False
        except FileNotFoundError:
            pass
        if cur in (lim, cur.parent):
            return True
        cur = cur.parent

def discover_launchers(*, env=None, roots=None):
    e = nn(env, _env)
    if (ckey := ((gs_o(e, 'MODOPS_LLM_LAUNCHERS'), int(mono() // 5)) if roots is None and env is None and 'unittest' not in sys.modules else None)) and ckey in _LAUNCHER_CACHE:
        return lmap(dict, _LAUNCHER_CACHE[ckey])
    host_dirs = [] if roots is not None else [Path(f'{d}:/LLM/Launchers') for d in 'DCE']
    found = {}
    ports = set()
    for d in uniq(lmap(Path, roots) if roots is not None else [Path(x.strip()) for x in gs_o(e,
        'MODOPS_LLM_LAUNCHERS').split(os.pathsep) if x.strip()] + host_dirs):
        for name, spec in _LAUNCHERS.items():
            with _SO:
                if vnin(spec, 'id', found) and isf((f := d / name)) and _no_link_chain(f):
                    found[spec['id']] = {**spec, 'script': str(f)}
                    ports |= {spec['port']}
        if not (d in host_dirs and ('unittest' in sys.modules or geq(e, 'MODOPS_NO_HOST_LAUNCHERS', '1'))):
            with _SO:
                for f in sorted(d.glob('Start-*.ps1')):
                    if f.name.startswith('Start-') and ncf(f) not in _BUILTIN_LAUNCHER_NAMES and _no_link_chain(f) and stat.S_ISREG(f.lstat().st_mode):
                        with f.open('rb') as h:
                            head = dec_sr(h.read(4096))
                        if (pm := _PORT_PARAM_RX.search(jn(ln for ln in head.splitlines() if nsw(ln.lstrip(),
                            '#')))) and 1024 <= (port := int(pm[1])) <= 65535 and port not in ports and (slug := _QR138.sub('-',
                            cf(f.stem.removeprefix('Start-'))).strip('-')) and slug not in _BUILTIN_LAUNCHER_IDS and slug not in found:
                            cpu = cfin(rm[1], _QT2) if (rm := _ROLE_HDR_RX.search(head)) else slug.endswith('-cpu')
                            vs = rx_b(_QR139, slug)
                            found[slug] = mk('id role model url port protocol cpu_only supports_vision script', slug,
                                (role := (cf(rm[1]) if rm else ('vision_decision' if vs else 'decision') if cpu else 'executor')),
                                (mm_ := _MODEL_ID_RX.search(head)) and _safe_sel(mm_[1]) and mm_[1] or slug,
                                f'http://127.0.0.1:{port}' + ('' if cpu else '/v1'), port, 'systemone' if cpu else 'openai', cpu,
                                role == 'vision_decision' or (cfeq(vm[1], 'true') if (vm := _VIS_HDR_RX.search(head)) else vs), str(f))
                            ports |= {port}
        if roots is None and 'piccolo-vl' not in found:
            with _SO:
                if (spec := _LAUNCHERS.get('Start-Piccolo-4B-VL-CPU.ps1')) and isf((f := d.parent / 'Engines/piccolo_vl/piccolo_vl_server.py')) and _no_link_chain(f):
                    found['piccolo-vl'] = {**spec, 'server': str(f)}
    out = lvals(found)
    if ckey:
        _LAUNCHER_CACHE.clear()
        _LAUNCHER_CACHE[ckey] = m_tup(dict, out)
    return out

def _launch_argv(target, port, env, roots):
    return ok_r(False, 'AUTO_START_DISABLED') if _no_cfg(env) else ok_r(False, 'LAUNCHER_NOT_FOUND') if not ((script := nx(x['script']
        for x in discover_launchers(env=env, roots=roots) if veq(x, 'id', target) and 'script' in x)) and _no_link_chain(Path(script))) else [*_PS_FILE_HEAD, script, '-Port', str(port)]

def _spawn_detached(argv, *, cwd=None, env=None, executable=None):
    flags = NO_WINDOW | gaf(subprocess, 'CREATE_NEW_PROCESS_GROUP')
    for f in (flags | gaf(subprocess, 'CREATE_BREAKAWAY_FROM_JOB'), flags):
        with _SO:
            return subprocess.Popen(argv, creationflags=f, **mk('stdin stdout stderr close_fds env', _DEVNULL, _DEVNULL, _DEVNULL, True,
                {**_safe_environment(), **{k: str(v) for k, v in as_dict(env).items() if is_text(k) and v is not None}}),
                **({'cwd': str(cwd)} if cwd is not None else {}), **({'executable': str(executable)} if executable is not None else {}))

def ensure_executor_server(target='basalt', *, env=None, launcher_roots=None, port_probe=None, http_get=None, spawner=None, timeout=45.0, sleep=time.sleep,
    warmup=False, http_post=None):
    if not (spawner or port_probe or http_get):
        with _SE:
            _hl.auto_heal_vram_manifest(env=env, timeout=timeout)

    def match(seq):
        return nx((x for x in seq if veq(x, 'id', target) and geq(x, 'role', 'executor')))
    if not (spec := (match(_LAUNCHERS.values()) or match(discover_launchers(env=env, roots=launcher_roots)))):
        return ok_r(False, 'UNKNOWN_EXECUTOR')

    def ready(started):
        if not (up := ((port_probe or _port_open)(spec['port']) and probe_local_models((su := spec['url']), spec['protocol'], http_get=http_get))):
            return
        res = mk('ok id url model started', True, target, su, spec['model'], started)
        if warmup and geq(spec, 'protocol', 'openai') and not (skyrim_live() or _hl.vram_fence_active()):
            with _SE:
                if is_dict((resp := (http_post or _http_json)(su + '/chat/completions', payload=mk('model stream max_tokens messages',
                    up[0] if is_list(up) else spec['model'], False, 1, _WARMUP_MSGS), timeout=max(5.0,
                    dl - mono())))) and 'error' not in resp and 'choices' in resp:
                    res['warmed'] = True
        return res
    dl = mono() + float(timeout)
    if (r := ready(False)) or is_dict((argv := _launch_argv(target, spec['port'], env, launcher_roots))) or (ng(spec, 'cpu_only')
            and (skyrim_live() or _hl.vram_fence_active())):
        return r or (argv if is_dict(argv) else ok_r(False, 'GPU_RESERVED_SKYRIM_LIVE'))
    with _SE:
        (spawner or _spawn_detached)(argv)
    while not (r := ready(True)) and mono() < dl:
        sleep(0.5)
    return r or ok_r(False, 'NOT_HEALTHY_AFTER_START')

def _entry_list(block, key, id_key):
    return [{id_key: k, **v} for k, v in raw.items() if is_dict(v)] if is_dict((raw := block.get(key))) else lflt(is_dict, raw) if is_list(raw) else []

def set_first(settings_path, name):
    ban(ndict((data := read_json(path) if isf((path := (Path(settings_path) if settings_path else LOCAL_SETTINGS))) else {}))
        or ndict(sdd(data, 'models')), "settings file must hold a JSON object with an object 'models' section")
    if name == 'auto':
        data['models'].pop('first', None)
    else:
        ban(name not in (names := plk(detect(settings=settings_path, light=True)['backends'], 'name')), 'use one of: auto, ' + jc(names))
        data['models']['first'] = name
    write_json(path, data, sort_keys=False)

def overview(settings=None, *, test=False):
    config = _settings(settings)
    texts = PRESETS['problems']
    if test:
        _state(lambda d: ([d.pop(k, None) for k in _QT1], [v.__setitem__(2, 0) for v in gmap(d, 'signed').values()]))
    if _ag_exe(config) and not _resting('agy-check') and (not (rec := _agy_record(None, None, config)) or (test and gne(rec, 'status', 'PASS'))):
        if geq(agy_isolation_canary(None, settings=settings), 'reason', 'TIMEOUT'):
            _rest('agy-check', 'TIMEOUT', 21600)
    rows = by_k((listing := detect(settings=settings))['backends'], 'name')
    order = uniq(plki((tr_jobs := sub2(listing, 'jobs', 'translate')), 'backend'))
    if test:

        def ask(name):
            m = nx((i for i in tr_jobs if veq(i, 'backend', name))).get('model')
            if _av((r := rows[name])) and gne(_model_row(r, m) or r, 'billing', 'paid') and nv((res := run('translate',
                'Return exactly this JSON object: {"ok":true}', backend=name, model=m, settings=settings, listing=listing, timeout=90)), 'ok'):
                upd_k(r, 'status reason detail', 'UNAVAILABLE', res['error'] if vin(res, 'error', texts) else 'NO_ANSWER', res['error'])
        with _Pool(3) as pool:
            list(pool.map(ask, keep(order, rows)))
    ready = [mk('name zh kind', name, r.get('zh', name) + '（付費 API）' * (paid := (geq(r, 'billing', 'paid') or any((is_dict(m)
        and veq(m, 'billing', 'paid') and _av(m) for m in r['models'])))), 'local' if name.startswith('provider:')
        and name[9:] in _LIVE_ENGINES or (geq(r, 'billing', 'local') and not paid) else 'harness') for name in uniq([*order, *rows])
        if _av((r := gmap(rows, name))) and not (geq(r, 'billing', 'local') and 'harness_config' in r
        and all((vin(str(m['id'] if is_dict(m) else m).partition('/'), 0, _LIVE_ENGINES) for m in r['models'])))]
    used = paid_today()
    return mk('schema zh ready problems', 'modops.models.v2', ('AI：{}（{}）'.format(f"優先 {vget(rows, config['first'], 'zh')}，其餘自動"
        if gin(config, 'first', rows) else '自動', '、'.join(plk_veq(ready, 'zh', 'kind', 'harness') + [f'本機 {(here := cnt_veq(ready, "kind", "local"))} 個']
        * bool(here))) if ready else 'AI：未找到（可以不用，部分文字會少一些翻譯）') + (f'；含付費 API，今天 {used} 次' if used else ''), ready,
        [mk('name zh fix', (nm := r['name']), *(t.format(zh=r.get('zh', nm)) for t in texts[r['reason']])) for r in rows.values()
        if not _av(r) and vin(r, 'reason', texts) and vne(r, 'name', 'harness:claude-local')]
        + [mk('name zh fix', n, *texts[n]) for n, on in (('PAID_CALL_LIMIT', used >= max(1, _paid_limit(config))), ('NONE', not ready)) if on])

def command(argv):
    p = argparse.ArgumentParser(prog='modops.py models', description='Show the AIs of this PC. They are found and used without any setting.')
    for flag, text in _QT0:
        p.add_argument(flag, action='store_true', help=text)
    add_cli_args(p, sub2(qa_table('cli'), 'standalone', 'models'))
    cfg = (args := p.parse_args(argv)).config
    try:
        if args.start_systemone or args.stop_systemone:
            s1 = __import__('modops_systemone')
            print(jdump((res := (s1.start_decision_servers(args.start_systemone,
                settings=cfg) if args.start_systemone else s1.stop_decision_servers(args.stop_systemone, force=True, settings=cfg))), indent=2))
            return int(ng(res, 'ok'))
        if args.use_backend:
            set_first(cfg, args.use_backend)
        out = detect(settings=cfg) if args.diagnose else overview(cfg, test=args.test)
    except (OSError, ValueError, ModelGuardError) as exc:
        print(jdump(mk('schema zh ready problems', 'modops.models.v2', 'AI：無法偵測', [], [mk('name zh fix', 'ERROR', f'偵測失敗：{scrub_text(exc)[:120]}',
            '按「重新偵測」再試一次。')]), indent=2))
        return 2 if args.use_backend else 0
    print(jdump(out, indent=2) if args.json or args.diagnose else jn([out['zh'], *('- {}：{}'.format(x['zh'], x['fix']) for x in out['problems'])]))
    return 0
