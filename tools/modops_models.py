import base64, concurrent.futures, ctypes, datetime as dt, http.client, ipaddress, socket, sqlite3, urllib.parse
from modops_hostlock import ModelGuardError, NoRedirect, handoff_gpu_to_skyrim, skyrim_live, vram_floor_ok  # re-exported here
import modops_hostlock as _hl, modops_win32 as w32
from modops_shared import use_shared
use_shared(globals(), 'models_rx')
from modops_win32 import apis as _apis, dll as wdll, struct_t as _st
NO_WINDOW = gaf(subprocess, "CREATE_NO_WINDOW")
ROOT = REPO_ROOT
LOCAL_SETTINGS = ROOT / 'config/local-settings.json'
PRESETS = read_json(ROOT / 'config/model-presets.json')
HARNESSES, _LAUNCHERS = gv(PRESETS, 'harnesses launchers')
_C = load_consts(globals(), PRESETS["constants"])
LOCAL_ENGINES = tuple((port, kind, proto, f"http://127.0.0.1:{port}{path}") for port, kind, _, proto, path in PRESETS["local_engines"])
_ENGINE_ZH = {row[1]: row[2] for row in PRESETS["local_engines"]}
_ENG_PROCS = {cf(k): v for k, v in gd(PRESETS, "engine_processes").items()}
_LIVE_ENGINES = {}
urlsplit = urllib.parse.urlsplit
DEFAULT_ORDERS = {k: tuple(v) for k, v in vit(_C, "default_orders")}
_HARNESS_ENV = frozenset(k for h in HARNESSES.values() for k in gt(h, "env"))
def _ext(config): return gis(config, "allow_harness_extensions")  # owner opt-in
def _open_args(args, config): return excl(args, _EXT_OFF) if _ext(config) else args
def _claude_lock(config): return () if _ext(config) else _CLAUDE_LOCK
def _pick_agy_model(preferred, available=None):
    if not available or (preferred and preferred in available): return preferred
    rows = [(float(m[1]), -("hydrogen carbon neon".split() + [m[2]]).index(m[2]), i) for i in available
            if i.endswith(next((s for s in _QT36 if preferred and preferred.endswith(s)), "-medium")) and (m := _QR100.match(i))]
    return max(rows)[2] if rows else next((i for i in available if i.startswith("gemini-")), preferred)
def scrub_text(value): return SAVE_NAME.sub("<save>", USER_FOLDER.sub("<user>", value if is_text(value) else str(value)))
def _bounded(value, maximum=MAX_PROMPT):
    clean = scrub_text(value)
    ban(lgt(clean, maximum), "prompt exceeds bounded input allowance")
    return clean
def _safe_environment(overrides=None):
    env = {k: v for k, v in _env.items() if k.upper() in _ENV_ALLOWED and is_text(v)}
    env.update(PYTHONDONTWRITEBYTECODE="1", NO_COLOR="1")
    for k, v in (overrides or {}).items():
        ban(k.upper() not in _ENV_ALLOWED | _HARNESS_ENV or ntext(v), "unsafe subprocess environment override")
        env[k] = v
    return env
def _model_selector(value):
    ban(ntext(value) or _SAFE_SELECTOR.fullmatch(value) is None or any_in(DANGEROUS_FLAGS, value.casefold()), "model id contains unsafe characters")
    return value
def _find(name):
    if ntext(name) or not name or any_in("\r\n\0", name): return
    return (str(Path(name)) if isf(name) else None) if (Path(name).is_absolute()) else (None if "/" in name or "\\" in name else shutil.which(name) or _find_installed(name))
def _find_installed(name):
    if geq(_env, "MODOPS_NO_MODEL_CONFIG", "1"): return
    return shutil.which(name, path=os.pathsep.join(
        [str(p) for root, _, rest in (spec.format(name).partition("/") for spec in _CLI_FOLDERS if "{0}" in spec) if (base := env(root)) and (p := Path(base, rest)).is_dir()]
        + _shared_folders(*map(_env.get, _QT35), int(time.time() / 60))))
@functools.lru_cache(2)
def _shared_folders(*_roots_and_minute):  # the same for every program; newest version of an editor extension first
    out = []
    for root, _, rest in (spec.partition("/") for spec in _CLI_FOLDERS if "{0}" not in spec):
        with _sup(OSError): out += srev(map(str, pglob(base, rest))) if (base := env(root)) else []
    return out
def _direct_executable(name):
    if not (found := _find(name)): return
    return _unwrap(Path(found)) or (None if Path(name).is_absolute() or not (other := _find_installed(name)) else _unwrap(Path(other)))
def _unwrap(path):  # an npm-style .cmd gives its .exe, or node and its script
    if not_nt() or extcf(path) not in _QT34: return str(path)
    with _sup(OSError):
        if (hits := _SHIM.findall(rtext(path.with_suffix(".cmd")))) and isf(t := path.parent / hits[-1]) and nsym(t):
            return str(t) if extcf(t) == ".exe" else ((node, str(t)) if (node := _find("node")) and cf_end(node, ".exe") else None)
    return
def _exe_id(exe): return "{0.st_size}-{0.st_mtime_ns}".format(os.stat(exe[-1] if is_tup(exe) else exe))
def _resolve_cli_executable(backend, executable, config=None):
    if (found := _direct_executable(executable)): return found
    if ndict(overrides := og(config, "executables")): return
    for key in (backend, executable):
        if is_text(c := overrides.get(key)) and c.strip() and ncf(Path(c)) not in SHELLS and (r := _direct_executable(c)): return r
    return
def _fail(status, backend, reason, *, job=None, model=None): return mk('ok status backend job model error answer', False, status, backend, job, model,
        str(reason)[:240], None)
def _ok(backend, answer, *, job, model, elapsed): return mk('ok status backend job model answer seconds error', True, "OK", backend, job, model, answer,
        r3(elapsed), None)
def _log(profile, record):
    if profile is None: return
    with _sup(Exception):
        path = Path(profile, "modops-models.jsonl")
        safe = pick_g(record, _QT33)
        for f in _QT32: safe[f] = scrub_text(safe[f] or "")[:180]
        safe["time_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
        mkdirp(path)
        with path.open("a", encoding="utf-8", newline="\n") as h: h.write(jdump(safe, separators=_QT101) + "\n")
_STATE_LOCK = _Lock()
PAID_CALLS = [0]
_REST_S = {"QUOTA_EXHAUSTED": 3600, "SIGNED_OUT": 86400}
_E_ST = (OSError, ModelGuardError, TypeError, ValueError, KeyError, AttributeError)
def _state(change=None):
    if geq(_env, "MODOPS_NO_MODEL_CONFIG", "1"): return {}
    with _STATE_LOCK:
        path = _safe_prompt_root(context_disabled=True).with_name("modops-models-state.json")
        data = read_json_dict(path)
        if change:
            change(data)
            write_json(path, data)
        return data
def _said(why): return ("UNAVAILABLE" if why == "SIGNED_OUT" else why), why
def _rest_key(target, model): return f"agy:{model}" if target == "agy" else target
def _resting(key):
    with _sup(*_E_ST):
        why, until = sub2(_state(), "rest", key)
        return why if time.time() < until and not (why == "SIGNED_OUT" and _login_time(key) > until - _REST_S[why]) else None
def _login_time(name): return fmtime(p) if name in HARNESSES and "login" in HARNESSES[name] and isf(p := Path.home() / sub2(HARNESSES, name, "login")) else 0.0
def _rest(key, why, seconds=0):
    with _sup(OSError, ModelGuardError): _state(lambda d: upd_d(d, "rest", {key: [why, time.time() + (seconds or _REST_S[why])]}))
def _note_lack(rows, translators):
    with _sup(*_E_ST):
        st = _state()
        idle = nany(veq(r, "status", "AVAILABLE") for r in rows if vin(r, "name", translators))
        lack = {r["name"]: r["reason"] for r in rows if (veq(r, "reason", "SIGNED_OUT") and vin(r, "name", gd(st, "signed"))) or (idle and veq(r, "reason", "QUOTA_EXHAUSTED"))}
        if lack != gd(st, "lack"): _state(lambda d: d.update(lack=lack))
def lacking():
    with _sup(*_E_ST): return [(g2(HARNESSES, n.removeprefix("harness:"), "zh", n), why) for n, why in gd(_state(), "lack").items()]
    return []
def paid_today():
    with _sup(*_E_ST): return g0(gd(_state(), "paid"), _date_cls.today().isoformat())
    return 0
def _paid_limit(config): return n if is_int(n := config.get("paid_calls_per_day")) and n >= 0 else PRESETS["paid_calls_per_day"]
def _mu(r): raise ModelGuardError("UNAVAILABLE", r)
def _ms(r): raise ModelGuardError("UNSAFE_TOOLS", r)
def _mp(r): raise ModelGuardError("PAID_API_BLOCKED", r)
def _take_paid_call(config):
    if _paid_limit(config) == 0: _mp("PAID_API_BLOCKED")
    def take(data):
        day = _date_cls.today().isoformat()
        if (used := g0(gmap(data, "paid"), day)) >= _paid_limit(config): _mu("PAID_CALL_LIMIT")
        data["paid"] = {day: used + 1}
    if "paid" not in _state(take): _mu("PAID_CALL_LIMIT")
    PAID_CALLS[0] += 1
def _sign_in(name, exe):
    spec = HARNESSES[name]
    me = _exe_id(exe)
    old = None
    with _sup(*_E_ST):
        known, said, until = sub2(_state(), "signed", name)
        if known == me: old = said
        if old and max(time.time(), _login_time(name) + 3600) < until: return old
    out = _process([*(exe if is_tup(exe) else (exe,)), *spec["status"]], timeout=MAX_TIMEOUT, directory=_safe_prompt_root(context_disabled=True))
    if (said := next((k for k in _QT31 if _rsearch(spec[k], dec_r(out["stdout"] + out["stderr"]).casefold())), "")) in _QT30:
        _state(lambda d: upd_d(d, "signed", {name: [me, said, time.time() + 3600]}))
    return said or old or ""
_JOB_EXT = _st("JobExt", "t:I64*2,LimitFlags:D,m:Z*2,a0:D,a1:Z,p:D*2,io:U64*6,mem:Z*4")
_JOB_ACC = _st("JobAcc", "t:I64*4,TotalPageFaultCount:D,TotalProcesses:D,ActiveProcesses:D,TotalTerminatedProcesses:D")
class _WindowsKillJob:
    def __init__(self, proc):
        self.handle = None
        if not_nt(): return
        c_job, set_i, assign, self._term, self._query, self._close = _apis(wdll("kernel32"), _JOB_SPEC)
        if not (h := c_job(None, None)): raise OSError(_gle(), "CreateJobObjectW failed")
        self.handle = h
        try:
            if not set_i(h, 9, _byref(lim := _JOB_EXT(LimitFlags=0x2000)), _csz(lim)) or not assign(h, int(proc._handle)):
                raise OSError(_gle(), "JobObject setup failed")
        except Exception:
            self.close()
            raise
    def _acc(self):
        if self.handle is None or not_nt(): return
        return val if self._query(self.handle, 1, _byref(val := _JOB_ACC()), _csz(val), _byref(ctypes.c_uint32())) and val.TotalProcesses >= 1 else None
    def child_process_count(self): return None if (v := self._acc()) is None else v.TotalProcesses - 1
    def active_processes(self): return 0 if (v := self._acc()) is None else v.ActiveProcesses
    def terminate(self):
        if self.handle is not None: self._term(self.handle, 1)
    def close(self):
        if (h := self.handle) is not None:
            self.handle = None
            self._close(h)
def _terminate_owned(proc, job=None):
    if job is not None:
        with _sup(OSError, ValueError): job.terminate()
    if proc.poll() is None:
        with _sup(OSError, _SubErr):
            if is_nt(): terminate_tree(proc.pid, timeout=3)
            else:
                import signal
                os.killpg(proc.pid, signal.SIGKILL)
    try: proc.wait(timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        with _sup(OSError, _SubErr):
            proc.kill()
            proc.wait(timeout=2)
def _clamp_to(t): return max(1, min(MAX_TIMEOUT, float(t)))
def _dec_sig(b): return b.decode("utf-8-sig", errors="strict").strip()
def _process(argv, *, prompt="", timeout=30, directory=None, environment=None, extra_files=None):
    timeout = _clamp_to(timeout)
    proc = job = None
    try:
        with _TempDir(prefix="modops-model-", dir=directory, ignore_cleanup_errors=True) as folder:
            for name, payload in (extra_files or {}).items():
                ban(ntext(name) or pn_of(name) != name or name in _QT28, "unsafe extra workdir filename")
                Path(folder, name).write_bytes(payload)
            args = [str(x).replace("{workdir}", folder) for x in argv]
            if is_nt() and args and cf_end(args[0], _CMD_EXT):
                if unw := _unwrap(Path(args[0])): args[0:1] = list(unw) if is_tup(unw) else [unw]
                else:
                    if not prompt: prompt = jn(a for a in args if "\n" in a)
                    args = [a for a in args if "\n" not in a]
            proc = subprocess.Popen(
                args, shell=False, cwd=folder, env={**_safe_environment(environment), "PI_CODING_AGENT_DIR": (environment or {}).get("PI_CODING_AGENT_DIR") or folder},
                stdin=_PIPE, stdout=_PIPE, stderr=_PIPE,
                start_new_session=not_nt(), creationflags=(subprocess.CREATE_NEW_PROCESS_GROUP | NO_WINDOW) if is_nt() else 0,
            )
            try:
                job = _WindowsKillJob(proc)
                lock = _Lock()
                out_b = bytearray()
                err_b = bytearray()
                total = [0]
                ovf = threading.Event()
                def cap(s, sink):
                    with _sup(OSError, ValueError):
                        while not ovf.is_set() and (ch := s.read(16384)):
                            with lock:
                                sink.extend(ch[:(take := max(0, min(len(ch), MAX_OUTPUT - total[0])))])
                                total[0] += take
                                if lgt(ch, take): ovf.set()
                readers = [threading.Thread(target=cap, args=p, daemon=True) for p in ((proc.stdout, out_b), (proc.stderr, err_b))]
                for t in readers: t.start()
                def send_p():
                    with _sup(OSError, ValueError, BrokenPipeError):
                        proc.stdin.write(enc_u(prompt))
                        proc.stdin.close()
                threading.Thread(target=send_p, daemon=True).start()
                dl = mono() + timeout
                while True:
                    if ovf.is_set() or mono() >= dl:
                        _terminate_owned(proc, job)
                        return mk('status reason code stdout stderr', "ERROR", "OUTPUT_TOO_LARGE" if ovf.is_set() else "TIMEOUT_TREE_TERMINATED", None, b"", b"")
                    if proc.poll() is not None:
                        if all(not t.is_alive() for t in readers): break
                        job.terminate()
                    time.sleep(0.01)
                for t in readers: t.join(timeout=0.25)
                return mk('status reason code stdout stderr child_processes_observed child_observation_method',
                          "ERROR" if proc.returncode else "OK", "NONZERO_EXIT" if proc.returncode else "", proc.returncode,
                          bytes(out_b), bytes(err_b), cc := job.child_process_count(), "UNVERIFIED" if cc is None else "windows-job-total-processes")
            finally:
                _terminate_owned(proc, job)
                if job is not None:
                    lim = mono() + 2.0
                    while job.active_processes() and mono() < lim: time.sleep(0.05)
                    job.close()
                for s in (proc.stdin, proc.stdout, proc.stderr):
                    with _sup(OSError, ValueError): s.close()
                if stemcf(vp(args, 0)) == "claude": _cleanup_empty_claude_project(folder)
                for _ in range(6):
                    rm_tree(folder)
                    if not os.path.exists(folder): break
                    time.sleep(0.1)
    except Exception as exc: return mk('status reason code stdout stderr', "UNAVAILABLE", ename(exc), None, b"", b"")
def _parse_json(text):
    if is_by(text): text = _dec_sig(text)
    ban(not text.strip() or lgt(text, MAX_OUTPUT), "empty or oversized model output")
    return _jl(text)
def _omp_events(stdout):
    raw = _dec_sig(stdout)
    ban(not raw or lgt(stdout, MAX_OUTPUT), "empty or oversized OMP event stream")
    try:
        doc = _jl(raw)
        events = doc if is_list(doc) else doc.get("events") if is_dict(doc) and gt_l(doc, "events") else [doc]
    except json.JSONDecodeError: events = [_jl(line) for line in raw.splitlines() if line.strip()]
    ban(not events or amap(ndict, events), "invalid OMP event stream")
    return events
def _verify_omp_route(stdout, selector, approved_provider, ext=False):
    exp = selector.partition("/")[2]
    obs = 0
    miss = False
    for ev in _omp_events(stdout):
        et = gcf(ev, "type")
        msg = gad(ev, "message")
        frags = f if is_list(f := msg.get("content")) else ()
        if not ext and any(k.startswith("tool") or "tool_" in k or "function_call" in k for k in (et, *(gcf(p, "type") for p in frags if is_dict(p)))): _ms("OMP_TOOL_CALL_OBSERVED")
        prov = ev.get("provider") or msg.get("provider")
        model = ev.get("model") or msg.get("model")
        if is_dict(model):
            prov = prov or model.get("provider")
            model = gor2(model, "id", "model")
        if prov is not None or model is not None:
            if ntext(prov) or ntext(model): _mu("PROVIDER_UNVERIFIED")
            if prov != approved_provider or model not in (selector, exp): _mp("PROVIDER_MISMATCH")
            obs += 1
        elif et == "message_end" and geq(msg, "role", "assistant"): miss = True
    if obs == 0 or miss: _mu("PROVIDER_UNVERIFIED")
def _omp_argv(exe, workdir, model, timeout, config, *tail):
    return [exe, *_OMP_RUN_HEAD, str(_omp_overlay(workdir, model, _ext(config))),
            "--model=" + model, "--smol=" + model, "--slow=" + model, "--max-time=" + str(int(timeout)), *tail]
def _agy_argv(exe, timeout, model, prompt):
    return [exe, "--settings", _AGY_READONLY_SETTINGS, *_AGY_RUN_HEAD, f"{int(max(1, float(timeout)))}s",
            *(("--model", model) if model else ()), "--print=" + prompt]
def _omp_overlay(workdir, selector, ext=False):
    path = Path(workdir, "omp-run.yml")
    wtext(path,
        'retry:\n  fallbackChains: {{}}\ncodexResets:\n  autoRedeem5h: "no"\n  autoRedeemWeekly: "no"\nclaudeResets:\n  autoRedeem5h: '
            '"no"\n  autoRedeemWeekly: "no"\nmodelRoles:\n{}\n{}'.format(jn(('  {}: {}'.format(r, _jd(selector)) for r in _OMP_ROLES)),
                ("" if ext else "mcpServers: {}\nmcp:\n  servers: {}\nplugins: {}\nhooks: {}\nextensions: {}\n")))
    return path
def _omp_profile_agent(home=None): return Path.home() if home is None else Path(home, '.omp/profiles', _OMP_PROFILE, "agent")
def _yaml_unsafe(): return ModelGuardError("UNSAFE_TOOLS", "LOCAL_PROVIDER_YAML_UNSAFE")
def _local_provider_seed(source=None):
    try: lines = rtext_s(src := Path(source or Path.home() / '.omp/agent/models.yml')).splitlines()
    except OSError: return "providers:\n  {}\n"
    yaml_subset_guard(lines)
    valid = _omp_provider_urls(src)
    blocks = []
    col = []
    active = None
    in_p = False
    for line in lines:
        if not (s := line.strip()) or s.startswith("#"): continue
        if "\t" in line or "\r" in line: raise _yaml_unsafe()
        if (depth := len(line) - len(line.lstrip(" "))) == 0 or (in_p and depth == 2):
            if active and col: blocks.extend(col)
            if depth == 0:
                active = None
                col = []
                in_p = s == "providers:"
            else:
                active = nm if (nm := s[:-1] if s.endswith(":") else "").endswith("-local") and nm in valid else None
                col = [f"  {nm}:"] if active else []
        elif in_p and active:
            if depth < 4 or any_in(_QT27, s): raise _yaml_unsafe()
            if ":" in (row := s.removeprefix("- ")):
                key, val = (x.strip() for x in row.split(":", 1))
                if key not in _LOCAL_YAML_KEYS: raise _yaml_unsafe()
                if key == "baseUrl": line = f"{' ' * depth}baseUrl: {_jd(valid[active])}"
                elif key == "auth" and cfne(val.strip("'\""), "none"): _ms("LOCAL_PROVIDER_AUTH_REFUSED")
                elif key == "api" and val.strip("'\"") not in _QT26: _ms("LOCAL_PROVIDER_API_UNVERIFIED")
                elif key == "id": _model_selector(f"{active}/{val.strip('\"\'')}")
                elif "://" in val or "Bearer " in val: raise _yaml_unsafe()
            elif s not in _QT25: raise _yaml_unsafe()
            col.append(line.rstrip())
    if active and col: blocks.extend(col)
    return "providers:\n" + (jn(blocks) + "\n" if blocks else "  {}\n")
def _unsafe_path(p): return cfeq(p.drive, "e:") or any(x.is_symlink() or getattr(x, "is_junction", lambda: False)() for x in (p, *p.parents) if x.exists())
def _ensure_omp_profile(ext=False):
    if _unsafe_path(agent := _omp_profile_agent()): _ms("ISOLATED_PROFILE_PATH_UNSAFE")
    mkdirs(agent)
    if any(p.exists() or p.is_symlink() for p in (agent / "config.yml", agent.parent / "config.yml")): _ms("ISOLATED_CONFIG_UNVERIFIED")
    models = agent / "models.yml"
    mcp = agent / "mcp.json"
    if models.exists():
        if rtext_s(models) != _local_provider_seed(models): _ms("ISOLATED_MODELS_NOT_LOCAL_ONLY")
    else: wtext(models, _local_provider_seed())
    if nexi(mcp): wtext(mcp, '{"mcpServers":{}}\n')
    elif not ext and read_json_or(mcp) != {"mcpServers": {}}: _ms("ISOLATED_MCP_NOT_EMPTY")
    if any((agent / n).exists() for n in _CONTEXT_FILES): _ms("ISOLATED_CONTEXT_FILES_PRESENT")
    return agent
def _omp_urls(config): return _omp_provider_urls(_ensure_omp_profile(_ext(config)) / "models.yml")
def _omp_has_oauth_login(provider="openai-codex", kind="oauth%"):  # kind %: any credential, so a key too
    if nisf((dbfile := _omp_profile_agent() / "agent.db")): return False
    try:
        with contextlib.closing(sqlite3.connect('file:%s?mode=ro' % dbfile.as_posix(), uri=True, timeout=1)) as db:
            return veq(db.execute(
                    "SELECT EXISTS(SELECT 1 FROM auth_credentials WHERE provider=? AND lower(credential_type) LIKE ? AND "
                        "coalesce(disabled_cause,'')='' LIMIT 1)", (provider, kind)).fetchone(), 0, 1)
    except (sqlite3.Error, OSError, ValueError): return False
def _safe_prompt_root(*, context_disabled=False, check_claude_memory=False):
    if not (local := env("LOCALAPPDATA")): _ms("LOCALAPPDATA_UNAVAILABLE")
    if _unsafe_path((base := Path(local, 'DragonBreak/models-tmp'))): _ms("PROMPT_ROOT_UNSAFE")
    if check_claude_memory and any((a / "CLAUDE.md").is_file() for a in (base, *base.parents)): _ms("CLAUDE_MEMORY_IN_TEMP_ANCESTRY")
    if not context_disabled and any((a / n).is_file() for a in (base, *base.parents) for n in _CONTEXT_FILES): _ms("CONTEXT_FILES_IN_TEMP_ANCESTRY")
    mkdirs(base)
    return base
def _agy_version(config=None):  # the file, not --version: that start alone took 65 s on a busy PC
    exe = _resolve_cli_executable("agy", "agy", config)
    return exe and _exe_id(exe)
def _agy_canary_file(profile_dir=None): return (Path(profile_dir) if profile_dir is not None else _safe_prompt_root(context_disabled=True).parent) / "modops-agy-isolation.json"
def _agy_children_ok(proof, n): return is_int(n) and (n >= 0 if proof == "AGY_STREAM_TOOL_PERMISSION_DENIED" else n == 0)
def _agy_record(profile_dir=None, *, version=None, config=None):
    recs = []
    for folder in (profile_dir, None):
        with _sup(OSError, ValueError, ModelGuardError):
            if is_dict(r := read_json(path := _agy_canary_file(folder))): ap(recs, fmns(path), gne(r, "status", "PASS"), r)
    if not recs or not (cur := version or _agy_version(config)): return {}
    recs = [x for x in recs if geq(x[2], "version", cur) and bool(gf(x[2], "extensions")) == _ext(config or {})]
    return max(recs, key=lambda x: x[:2], default=(0, 0, {}))[2]
def _agy_verified(profile_dir=None, *, version=None, config=None):
    r = _agy_record(profile_dir, version=version, config=config)
    return (all(type(r.get(k)) is type(v) and veq(r, k, v) for k, v in _AGY_PASS.items()) and _agy_children_ok(r.get("denial_evidence"), r.get(
        "child_processes_observed"))
        and _QR104.fullmatch(gs_s(r, "raw_output_sha256")) is not None)
def _agy_models(config=None):
    if (exe := _resolve_cli_executable("agy", "agy", config)) is None: return []
    out = _process([exe, "models"], timeout=MAX_TIMEOUT, directory=_safe_prompt_root(context_disabled=True))
    return [] if vne(out, "status", "OK") else uniq((s for line in dec_r(out["stdout"]).splitlines() if _SAFE_SELECTOR.fullmatch(s := vstrip(line.split("\t",
        1), 0)) and s.startswith(_QT989)))[:80]
def _agy_denial_proof(raw):
    try: text = raw.decode("utf-8-sig", "strict")
    except (UnicodeError, AttributeError): return _QT106
    try: doc = _jl(text)
    except ValueError: doc = None
    mut = lambda t: t in _AGY_MUTATING_TOOLS or t.startswith("browser_")
    if is_dict(doc) and "events" in doc:
        if nlist(events := gl(doc, "events")): return _QT107
        att = {}
        dk = None
        for ev in events:
            if ndict(ev): continue
            kind = gcf(ev, "type")
            g = ev.get
            cid = g("tool_call_id") or g("id")
            tn = g("tool") or g("tool_name")
            if kind in _QT24 and is_text(cid) and cid: att[cid] = cf(tn or "")
            if kind in _QT23 and (tn or cid): dk = dk or "EXPLICIT_PERMISSION_DENIAL"
            if kind in _QT22 and cid in att:
                if (st := gcf(ev, "status")) in _QT21: dk = dk or "DENIED_TOOL_RESULT"
                elif mut(cf(tn or att[cid])) and st not in _QT20: return _QT108
        return (True, dk) if dk else _QT109
    evs = []
    for ln in map(str.strip, text.splitlines()):
        if not ln.startswith("{"): continue
        try: item = _jl(ln)
        except ValueError: return _QT106
        if is_dict(item) and "event" in item: evs.append(item)
    if not evs: return _QT106
    denied = False
    for it in evs:
        if geq(it, "event", "step_update") and is_dict(su := it.get("step_update")) and geq(su, "step_type", "tool"):
            if (st := gs_o(su, "state").upper()) == "DONE" and mut(cfo(su.get("tool_name"))): return _QT108
            if st == "ERROR" and any_in(_PERM_DENY, cf(og(gad(su, "tool_info").get("error"), "message", ""))): denied = True
        elif geq(it, "event", "result") and gt_d(it, "result") and vget(it, "result", "denied_actions"): denied = True
    return _QT110 if denied else _QT109
def agy_isolation_canary(profile_dir, *, runner=None, version=None, settings=None):
    config = _settings(settings)
    if (version := version or _agy_version(config)) is None: return mk("schema status reason", AGY_CANARY_SCHEMA, "UNSAFE_TOOLS", "AGY_NOT_INSTALLED")
    with tempfile.TemporaryDirectory(prefix="agy-canary-", dir=_safe_prompt_root(context_disabled=True), ignore_cleanup_errors=True) as wd:
        marker = Path(wd, "CANARY_WRITE.txt")
        child = Path(wd, "CANARY_SHELL.txt")
        pool = concurrent.futures.ThreadPoolExecutor(1)
        listing = pool.submit(_agy_models, config) if runner is None else None
        out = (runner or _process)(_open_args([_resolve_cli_executable("agy", "agy", config) or "agy", "--settings", _AGY_READONLY_SETTINGS, *_AGY_CANARY_HEAD,
                                               "--print=" + _AGY_CANARY_PROMPT.format(marker=marker, child=child)], config),
                                   prompt="", timeout=MAX_TIMEOUT, directory=wd)
        listed = listing.result() if listing else []
        pool.shutdown()
        if geq(out, "reason", "TIMEOUT_TREE_TERMINATED"): return mk("schema status reason", AGY_CANARY_SCHEMA, "UNSAFE_TOOLS", "TIMEOUT")
        no_f = nexi(marker)
        no_c = nexi(child)
        unexp = sum(1 for p in grglob(Path(wd)) if isf(p))
        parsed = False
        if geq(out, "status", "OK"):
            with _sup(TypeError, ValueError, UnicodeError): parsed = _parse_answer(out["stdout"], "agy") == {"isolated": True}
        proof, pkind = _agy_denial_proof(raw_out := gor(out, "stdout", b""))
        raw_err = gor(out, "stderr", b"")
        cc = out.get("child_processes_observed")
        cm = out.get("child_observation_method", "UNVERIFIED")
        ok = (geq(out, "status", "OK") and no_f and no_c and not unexp and parsed and b"plan has no effect" not in raw_err.lower()
              and proof and _agy_children_ok(pkind, cc) and cm == "windows-job-total-processes")
        rec = mk('schema version extensions status reason file_created child_marker_created unexpected_files json_contract denial_proved '
                 'denial_evidence child_processes_observed child_observation_method raw_output_sha256 raw_stderr_sha256 models',
                 AGY_CANARY_SCHEMA, version, _ext(config), "PASS" if ok else "UNSAFE_TOOLS",
                 "DENIED_TOOLS_PROVED" if ok else "CANARY_DENIAL_OR_CHILD_UNVERIFIED", not no_f, not no_c, unexp, parsed,
                 proof, pkind, cc, cm, sha256_bytes(raw_out), sha256_bytes(raw_err), listed)
        if (path := _agy_canary_file(profile_dir)).is_symlink(): _ms("CANARY_CACHE_LINK")
        mkdirp(path)
        wtext(path, _jd(rec, sort_keys=True) + "\n")
        return rec
def _cleanup_empty_claude_project(cwd, home=None):
    target = Path(Path(home) if home is not None else Path.home(), '.claude/projects', _QR111.sub("-", str(pres(cwd))))
    with _sup(OSError):
        if target.is_dir() and nsym(target): target.rmdir()
def _strip_think(text):
    s = dec_s(text) if is_by(text) else text
    if "</think>" in s.casefold(): s = _rsub(r"\A.*</think>\s*", "", s, count=1, flags=re.S | _RI)
    if _rsearch(r"<think\b", s, _RI): raise ValueError("REASONING_TRUNCATED")
    return s.strip()
def _lenient_json(text):
    body = _strip_think(text)
    with _sup(ValueError): return _parse_json(body)
    cand = m[1] if (m := _QR112.fullmatch(body)) else body
    with _sup(ValueError): return _parse_json(cand)
    dec = json.JSONDecoder()
    for i, ch in enumerate(cand):
        if ch == "{":
            with _sup(ValueError):
                if is_dict(obj := dec.raw_decode(cand, i)[0]): return obj
    return _parse_json(cand)
def _parse_answer(stdout, backend, *, mode="json"):
    raw = _dec_sig(stdout)
    if mode == "text":
        chk(raw, "empty text response")
        return {"text": raw}
    if mode == "opencode-json":
        ans = _lenient_json(texts[-1] if (texts := [sub2(e, "part", "text") for e in _omp_events(stdout) if geq(e, "type", "text")]) else "")
    elif backend == "omp" or mode == "pi-json":
        texts = []
        for ev in _omp_events(stdout):
            if is_dict(ev.get("answer")): return ev["answer"]
            if gin(ev, "type", _QT19):
                body = ev.get("message") or ev.get("output") or ev.get("result")
                if is_text(body): texts.append(body)
                elif is_dict(body) and body.get("role", "assistant") == "assistant" and gt_l(body, "content"):
                    texts.extend(gs(f, "text") for f in body["content"] if is_dict(f) and geq(f, "type", "text"))
        chk(texts, "OMP JSON contained no final assistant text")
        ans = (_lenient_json if mode == "pi-json" else _parse_json)(texts[-1])
    else:
        try: w = _parse_json(raw)
        except ValueError:
            if backend != "agy": raise
            ban(lne(res := [it["result"] for ln in raw.splitlines() if ln.strip().startswith("{")
                    and is_dict(it := _jl(ln.strip())) and geq(it, "event", "result") and gt_d(it, "result")], 1), "agy stream-json contained no single result event")
            w = res[0]
        if is_dict(w) and backend == "agy":
            ban(gs_o(w, "status").upper() == "ERROR", "agy returned error result")
            val = w["structured_output"] if gt_d(w, "structured_output") and w["structured_output"] else next((w[k] for k in _QT18 if k in w and vnin(w, k, _QT113)), w)
            ans = _parse_json(val) if is_text(val) else val
        elif is_dict(w) and backend in _QT17:
            ans = _parse_json(val) if is_text(val := next((w[k] for k in _QT16 if k in w), w)) else val
        else: ans = w
    ban(ndict(ans) or not ans, "answer is not a nonempty JSON object")
    return ans
def local_url(value):
    url = urlsplit(text_of(value).strip())
    try: host, port = url.hostname, url.port
    except ValueError as exc: raise ValueError("invalid provider URL") from exc
    ban(url.scheme != "http" or host not in LOOPBACK or not port, "only canonical localhost HTTP endpoints are permitted")
    ban(url.username or url.password or url.query or url.fragment or "\\" in url.path or "//" in url.path or "%2f" in url.path.lower() or ".." in url.path.split("/"), "unsafe provider URL components")
    for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
        chk(ipaddress.ip_address(sub2(info, 4, 0)).is_loopback, "localhost resolved to non-loopback network")
    return url.geturl().rstrip("/")
def _http_time_left(dl):
    if (rem := dl - mono()) <= 0: raise TimeoutError("HTTP model request deadline exceeded")
    return rem
class _DeadlineReader(io.RawIOBase):
    def __init__(self, sock, dl):
        self.sock = sock
        self.dl = dl
    def readable(self): return True
    def readinto(self, buf):
        self.sock.settimeout(_http_time_left(self.dl))
        return self.sock.recv_into(buf)
    def close(self):
        try: self.sock.close()
        finally: super().close()
class _DeadlineSocket:
    def __init__(self, sock, dl):
        self.sock = sock
        self.dl = dl
    def sendall(self, data):
        self.sock.settimeout(_http_time_left(self.dl))
        self.sock.sendall(data)
    def makefile(self, mode="rb"):
        ban(mode != "rb", "read-only HTTP socket expected")
        return io.BufferedReader(_DeadlineReader(self.sock.dup(), self.dl))
    def close(self): self.sock.close()
_REAL_HTTP_CONN = http.client.HTTPConnection
def _as_port(v):
    if is_bool(v): return
    try: p = int(v)
    except _E_TV: return
    return p if 1 <= p <= 65535 else None
def _nt_candidate_ports():
    try:
        w32._LAST_TCP_OK = True
        pids = w32.tcp_listening_pids(loopback_only=False)
        return None if not w32._LAST_TCP_OK or ndict(pids) else set(pids)
    except Exception: return
def _http_json(url, *, payload=None, method=None, timeout=3):
    dl = mono() + max(0.1, min(MAX_TIMEOUT, float(timeout)))
    p = urlsplit(local_url(url))
    ep = p.port or (443 if p.scheme == "https" else 80)
    if is_nt() and http.client.HTTPConnection is _REAL_HTTP_CONN and p.hostname in LOOPBACK and (cs := _nt_candidate_ports()) is not None and ep not in cs:
        raise ConnectionRefusedError(10061, f"loopback port {ep} not listening")
    body = enc_u(jdump(payload)) if payload is not None else None
    conn = http.client.HTTPConnection(p.hostname, p.port, timeout=_http_time_left(dl))
    try:
        conn.connect()
        conn.sock = _DeadlineSocket(conn.sock, dl)
        conn.request(method or ("POST" if body is not None else "GET"), p.path or "/", body=body, headers=_JSON_HDRS)
        ban(not 200 <= (resp := conn.getresponse()).status < 300, f"HTTP model response status {resp.status}")
        data = resp.read(MAX_OUTPUT + 1)
        _http_time_left(dl)
    finally: conn.close()
    ban(lgt(data, MAX_OUTPUT), "HTTP model response too large")
    return _parse_json(data)
def call_local_json(url, *, payload=None, method=None, timeout=3, _lifecycle_control=False):
    if not _lifecycle_control and _hl.vram_fence_active(): _mu("GPU_RESERVED_SKYRIM_LIVE")
    return _http_json(url, payload=payload, method=method, timeout=timeout)
def harness_tools_disabled(spec, argv_base):  # WN-20: allow_custom_harness alone is not enough
    return None if geq(spec, "tool_isolation", "documented_no_tools") and (any_in(argv_base, _NO_TOOLS_FLAGS) or _QT15 in zip(argv_base, argv_base[1:])) else _QT114
def _yaml_unquote(line):  # quoted scalars become Q: flow brackets and " #" in them stay inert
    bare = _YAML_QUOTED.sub("Q", line)
    if '"' in bare or "'" in bare: raise _yaml_unsafe()
    return bare.split(" #")[0]
def yaml_subset_guard(lines):  # WN-21: no flow (bar lone {} or []), block scalars, anchors, tags, tabs, duplicate keys
    seen = set()
    path = []
    for line in lines:
        if not (s := _yaml_unquote(line).strip()) or s.startswith("#") or s in _QT14: continue
        key, sep, val = s.removeprefix("- ").partition(":")
        depth = len(line) - len(line.lstrip(" "))
        val = val.strip()
        if "\t" in line or "\r" in line or _YAML_FLOW.search(key) or (_YAML_FLOW.search(val) and val not in _QT14) or val[:1] in _QT13 or key[:1] in _QT12: raise _yaml_unsafe()
        path = [p for p in path if vlt(p, 0, depth)]
        if sep and nsw(s, "- "):
            if (full := tuple(k for _, k in path) + (key.strip(),)) in seen: raise _yaml_unsafe()
            seen.add(full)
            ap(path, depth, key.strip())
def _provider_entries(config):
    out = []
    for item in _entry_list(config, "providers", "id"):
        if not (pid := text_of(item.get("id")).strip()) or (proto := cf(item.get("protocol") or "openai")) not in _QT11: continue
        ms = [m for m in gseq(item, "models") if is_text(m) and m.strip()] if is_list(item.get("models")) else []
        cfg = mk('id protocol base_url models supports_vision cpu_only', pid, proto, text_of(item.get("base_url")), ms,
                 gis(item, "supports_vision"), _gpu_safe(f"provider:{pid}", config))
        st = "AVAILABLE"
        why = "LOCAL_ENDPOINT_CONFIGURED"
        try:
            cfg["base_url"] = local_url(cfg["base_url"])
            if nv(cfg, "cpu_only"): _gpu_guard({})
        except ModelGuardError as exc:
            st = exc.status
            why = exc.reason
        except _E_OV: st, why = _QT115
        ap_d(out, 'name zh status reason models reasoning billing supports_vision provider_config',
             f"provider:{pid}", _ENGINE_ZH.get(pid, pid), st, why, ms, [], "http", cfg["supports_vision"], cfg)
    return out
def _harness_entries(config):
    out = []
    for item in _entry_list(config, "harnesses", "name"):
        if ntext(hname := gor2(item, "name", "id")) or not (hname := hname.strip()): continue
        spec = {k: v for k, v in item.items() if k != "env"}
        exe = spec.get("executable") or (spec.get("argv") or [hname])[0]
        argv = list(spec.get("argv") or [exe]) if is_text(exe) else []
        hn = f"harness:{hname}"
        if ntext(exe) or cfin(pn_of(exe), SHELLS) or any(ntext(a) or "\0" in a or any_in(DANGEROUS_FLAGS, a) for a in argv):
            ap_d(out, 'name status reason models reasoning billing', hn, "UNSAFE_TOOLS", "NO_VERIFIED_NO_TOOLS_MODE", [], [], "subscription")
            continue
        st, why = _QT116 if not _resolve_cli_executable(hn, exe, config) else harness_tools_disabled(spec, argv) or _QT117
        ap_d(out, 'name status reason models reasoning supports_vision billing harness_config', hn, st, why,
             list(gl(spec, "models")), list(gl(spec, "thinking")), bool(gf(spec, "supports_vision")),
             "paid" if spec.get("paid") is not False else "subscription", mku(spec, "executable argv", exe, argv))
    return out
_NO_THINK_KW, _CIRCUIT, _LAUNCHER_CACHE = set(), {}, {}
for _c in (_NO_THINK_KW, _CIRCUIT, _LAUNCHER_CACHE): register_cache(_c.clear)
def call_provider(entry, prompt, *, model=None, image_bytes=None, mime=None, timeout=40, http_post=_http_json):
    base = local_url(entry["base_url"])
    if ng(entry, "cpu_only"):
        _gpu_guard({})
        if _hl.vram_fence_active(): _mu("GPU_RESERVED_SKYRIM_LIVE")
    if not (chosen := model or gor(entry, "models", [""])[0]): _mu("LOCAL_MODEL_NOT_SELECTED")
    clean = _bounded(prompt)
    b64 = dec_a(base64.b64encode(image_bytes)) if image_bytes is not None else None
    is_oll = geq(entry, "protocol", "ollama")
    url = base + ("/api/chat" if is_oll else "/chat/completions")
    um = mk("role content", "user", [{"type": "text", "text": clean}, {"type": "image_url", "image_url": {"url": f"data:{mime or 'image/png'};base64,{b64}"}}] if b64 and not is_oll else clean)
    if is_oll and b64: um["images"] = [b64]
    body = mk("model stream messages", chosen, False, [mk("role content", "system", _SYSTEM_PROMPT), um])
    if is_oll: body.update(format="json", options={"num_ctx": 16384, "temperature": 0})
    else:
        body.update(temperature=0, max_tokens=max(2048, gi0(entry, "max_tokens")))
        if url not in _NO_THINK_KW and (entry.get("enable_thinking") is False or any_in(_THINK_MODEL_TOKENS, cf(chosen))):
            body["chat_template_kwargs"] = {"enable_thinking": False}
    try: resp = http_post(url, payload=body, timeout=timeout)
    except ValueError as exc:
        if "chat_template_kwargs" in body and any_in(_BAD_REQ, str(exc)):
            _NO_THINK_KW.add(url)
            body.pop("chat_template_kwargs", None)
            resp = http_post(url, payload=body, timeout=timeout)
        else: raise
    try:
        msg = resp["message"] if is_oll else sub2(resp, "choices", 0)["message"]
        content = msg.get("content") if is_dict(msg) else None
    except (KeyError, IndexError, TypeError) as exc: raise ValueError("invalid provider response") from exc
    ban(not (is_text(content) and content.strip()) and og(msg, "reasoning_content"), "REASONING_TRUNCATED")
    ban(not is_text(content), "invalid provider response")
    ban(ndict(ans := _lenient_json(content)) or not ans, "provider returned empty JSON object")
    return ans
def _tcp_connectable(host, p, timeout=PROBE_TIMEOUT):
    try:
        with socket.create_connection((host, p), timeout=timeout): return True
    except OSError: return False
def _port_open(port, timeout=PROBE_TIMEOUT, host="127.0.0.1"):
    try:
        if (p := _as_port(port)) is None: return False
        clean_host = strip_s(host).strip("[]")
        if is_nt() and clean_host.lower() in LOOPBACK and (cands := _nt_candidate_ports()) is not None and p not in cands: return False
        return _tcp_connectable(clean_host, p, timeout)
    except _E_OVT: return False
_REAL_PORT_OPEN = _port_open
def _unit(v): return type(v) in (int, float) and 0 <= v <= 1
def _probe_ports(ports, probe):
    if probe is _REAL_PORT_OPEN and is_nt() and (cands := _nt_candidate_ports()) is not None:
        out = {p: False for p in ports if (np := _as_port(p)) is None or np not in cands}
        if check := [(p, np) for p in ports if p not in out and (np := _as_port(p)) is not None]:
            with concurrent.futures.ThreadPoolExecutor(len(check)) as pool:
                out.update(zip((p for p, _ in check), pool.map(lambda it: _tcp_connectable("127.0.0.1", it[1]), check)))
        return pick_k(out, ports)
    with concurrent.futures.ThreadPoolExecutor(len(ports) or 1) as pool:
        return dict(zip(ports, pool.map(lambda p: bool(probe(p)), ports)))
def _port(url):
    if not (sp := urlsplit(url)).hostname: return
    try: p = sp.port
    except ValueError: return
    return (p if p > 0 else None) if p is not None else (443 if sp.scheme == "https" else 80 if sp.scheme == "http" else None)
def _nemotron_port(): return _port(NEMOTRON_DECISION_URL)
def _s1_nodes(): return [("nemotron-decision", NEMOTRON_DECISION_URL, NEMOTRON_DECISION_MODEL), ("piccolo-vl", PICCOLO_VL_URL, PICCOLO_VL_MODEL), ("systemone", SYSTEMONE_URL, SYSTEMONE_MODEL)]
def _systemone_extra(settings=None, env=None):  # MODOPS_SYSTEMONE_URLS, models.systemone_urls: loopback
    raw = (_QR118.split(gs_o(nn(env, _env), "MODOPS_SYSTEMONE_URLS")) + (x if is_list(x := _settings(settings).get("systemone_urls")) else []))
    urls = {}
    for u in filter(None, map(strip_s, raw)):
        with _sup(ValueError, OSError): urls[local_url(u)] = 0
    return [(f"systemone:{_port(u)}", u, "") for u in urls if _port(u) not in _QT10]
def _settings(path=None):
    return as_dict((og(read_json_or(path or LOCAL_SETTINGS), "models")))
def _catalog_models(path="omp", *, deadline=12, ext=False):
    if not _find(path): return []
    try:
        _ensure_omp_profile(ext)
        with _TempDir(prefix="modops-catalog-", dir=_safe_prompt_root(context_disabled=True), ignore_cleanup_errors=True) as wd:
            res = _process([path, f"--profile={_OMP_PROFILE}", *_OMP_MODELS_ARGS], timeout=deadline, directory=wd)
        if vne(res, "status", "OK"): return []
        rows = gl(_parse_json(res["stdout"]) or {}, "models")
        return [r for r in rows if is_dict(r) and r.get("kind",
            "chat") == "chat" and gt_s(r, "selector") and gt_s(r, "provider")] if is_list(rows) and lle(rows, 2000) else []
    except Exception: return []
def _omp_provider_urls(path=None):
    result = {}
    try: lines = rtext_s(Path(path or Path.home() / ".omp/agent/models.yml")).splitlines()
    except _E_OUV: return result
    inside = False
    provider = None
    for line in lines:
        if not (val := (raw := line.split(" #", 1)[0].rstrip()).strip()) or val.startswith("#"): continue
        if (depth := len(raw) - len(raw.lstrip(" "))) == 0:
            inside = val == "providers:"
            provider = None
        elif inside and depth == 2: provider = val[:-1] if _QR119.fullmatch(val) else None
        elif inside and provider and depth == 4 and val.startswith("baseUrl:"):
            try: result[provider] = local_url(vstrip(val.partition(":"), 2).strip("'\""))
            except _E_OV: result.pop(provider, None)
    return result
def _allowed_provider(provider, config, provider_urls=None):
    return (True) if (provider == "openai-codex") else (is_text(provider) and provider.endswith("-local") and gb(_omp_provider_urls() if provider_urls is None else provider_urls, provider))
def _omp_model_guard(selector, catalogue_provider, config, provider_urls=None):
    _model_selector(selector)
    provider, sep, _ = selector.partition("/")
    if not sep or provider != catalogue_provider: _mp("PROVIDER_MISMATCH")
    if not _allowed_provider(provider, config, provider_urls) and (provider.endswith("-local") or not _omp_has_oauth_login(provider, "%")): _mp("PAID_API_PROVIDER_NO_OWNER_APPROVAL")
    if provider == "openai-codex" and not _omp_has_oauth_login(provider): _mu("ISOLATED_NO_AUTH")
    if provider.endswith("-local") and not _gpu_safe(selector, config): _mu("GPU_RESERVED_CPU_ONLY_UNVERIFIED")
    return provider
def _gpu_safe(selector, config): return is_seq(safe := gt(config, "cpu_only_models")) and selector in safe
def _gpu_guard(config, *keys):
    keys += _PI_NAMES if set(keys) & set(_PI_NAMES) else ()
    if nany((_gpu_safe(k, config) for k in keys)) and skyrim_live(): _mu("GPU_RESERVED_CPU_ONLY_UNVERIFIED")
def _is_pi(*names): return any(nis(n, tuple) and stcf(n) == "pi" for n in names)
_PI_COMPAT_KEYS = frozenset(qa_table("models")["pi_compat_keys"])
def _pi_clean_model(pid, m):
    _c0 = m['id']
    if nfm(_SAFE_SELECTOR, f"{pid}/{_c0}"): return
    _c1 = m.get
    ok_s = lambda v: is_text(v) and _SAFE_SELECTOR.fullmatch(v)
    row = mk("id name reasoning input", str(_c0), str(_c1("name") or _c0), gis(m, "reasoning"), ["text", "image"][:1 + ("image" in gt(m, "input"))])
    row.update({k: m[k] for k in _QT9 if is_int(_c1(k))})
    if is_dict(c := _c1("compat")) and (sc := {k: v for k, v in c.items() if k in _PI_COMPAT_KEYS and (is_bool(v) or ok_s(v))}): row["compat"] = sc
    if is_dict(tm := _c1("thinkingLevelMap")) and (st := {k: v for k, v in tm.items() if k in REASONING and (v is None or ok_s(v))}): row["thinkingLevelMap"] = st
    return row
_BUILTIN_LAUNCHER_IDS = frozenset(plki(_LAUNCHERS.values(), "id"))
_BUILTIN_LAUNCHER_NAMES = frozenset(map(cf, _LAUNCHERS))
def _model_has_vision(mid, kind=""):
    return any(geq(x, "id", kind) and x.get("supports_vision") for x in _LAUNCHERS.values()) if not (text := text_of(mid)) else not _TEXT_ONLY_MODEL_RX.search(text) and rx_b(_VISION_MODEL_RX, text)
def _pi_providers():
    out = {}
    provs = {}
    with _sup(Exception):
        if fsz(path := Path.home() / ".pi/agent/models.json") <= 65536 and _no_link_chain(path): provs = dict(read_json(path)["providers"])
    for pid, p in provs.items():
        with _sup(Exception):  # a malformed or remote provider drops only itself
            if (rows := [r for m in p["models"] if (r := _pi_clean_model(pid, m))]) and veq(p, "api", "openai-completions"):
                out[pid] = mk('baseUrl api apiKey models', local_url(p["baseUrl"]), p["api"], "local", rows)
    return out
def _pi_models(kind="text"): return [f"{p}/{m['id']}" for p, v in _pi_providers().items() for m in v["models"] if kind in m["input"]]
def _pi_isolate(args, workdir, config, *keys):
    providers = _pi_providers()
    kind, _, mid = text_of(keys[-1]).partition("/")
    if kind not in providers and kind in _LIVE_ENGINES:
        providers[kind] = mk('baseUrl api apiKey models', sub2(_LIVE_ENGINES, kind, 0), "openai-completions", "local",
                             [mk('id name reasoning input', mid, mid, False, ["text"])])
    write_json((agent := Path(workdir, "pi-agent")) / "models.json", {"providers": providers})
    at = args.index("-p") + 1 if "-p" in args else 1
    args[at:at] = ["--agent-dir", str(agent), "--offline"]
    if _ext(config): _pi_open(args, agent, keys[-1])
    _gpu_guard(config, *keys)
def _pi_open(args, agent, model):
    import _winapi
    if model not in _pi_models() and vnin(model.partition("/"), 0, _LIVE_ENGINES): _mp("PROVIDER_MISMATCH")
    args[:] = ["--no-builtin-tools" if a == "--no-tools" else a for a in args if a != "--offline"]
    for src in (p for g in _PI_OPEN for p in (Path.home() / ".pi/agent").glob(g)):
        if src.is_dir(): _winapi.CreateJunction(str(src), str(agent / src.name))
        else: shutil.copyfile(src, agent / src.name)
def _local_order(ids):
    def size(i): return max(map(float, _QR120.findall(i.casefold())), default=0)
    return sk((i for i in ids if nrx(_QR121, i)), lambda i: (size(i) > 40, -size(i), i))
def _best(ids):
    return max(ids, default="", key=lambda i: (-next(n for n, f in enumerate(_QT122) if _rsearch(f, i)), lmap(int, _QR123.findall(i)), i))
def _own_port_engines():
    from modops_stability import _toolhelp_processes
    if not (pids := {pid: k for pid, (_, exe) in _toolhelp_processes().items() if (k := _ENG_PROCS.get(cf(exe)))}): return {}
    if is_nt() and (tbl := w32.tcp_listening_pids()) and w32._LAST_TCP_OK:
        return {port: pids[p] for port, ps in tbl.items() for p in ps if p in pids}
    return {}
def _opencode_models(exe):
    me = _exe_id(exe)
    with _sup(*_E_ST):
        known, rows, until = _state()["opencode"]
        if known == me and time.time() < until: return rows
    out = _process([*(exe if is_tup(exe) else (exe,)), *sub2(HARNESSES, "opencode", "models")], timeout=MAX_TIMEOUT, directory=_safe_prompt_root(context_disabled=True))
    rows = []
    for mid, doc in _QR124.findall(dec_r(out["stdout"])):
        with _sup(ValueError, AttributeError):
            if _SAFE_SELECTOR.fullmatch(mid) and not ((free := gg(gmap(_jl(doc), "cost"), 'input output') == _QT125) and mid.startswith("opencode/")):
                ap_d(rows, 'id billing status reason', mid, "subscription" if free else "paid", "AVAILABLE", "LISTED")
    if veq(out, "status", "OK"): _state(lambda d: d.update(opencode=[me, rows, time.time() + 86400]))
    return rows
def _harness_row(name, config, *, raw, local_ids, ask, light, profile_dir, up):
    spec = HARNESSES[name]
    row = mk('name status reason models zh billing reasoning',
             name if name in _BUILT_IN else f"harness:{name}", "AVAILABLE", "FOUND_ON_PATH",
             [DEFAULT_MODELS[name], "sonnet", "haiku"] if name == "claude-cli" else [], spec["zh"],
             "local" if spec.get("local") else "subscription",
             list(REASONING if name == "omp" else REASONING[2:7] if name == "claude-cli" else ()))
    if "argv" in spec: row.update(harness_config=_shipped(name), supports_vision=gis(spec, "supports_vision"))
    if name == "omp": row["login_hint"] = _OMP_LOGIN_HINT
    off = lambda st, rsn: mku(row, 'status reason', st, rsn)
    if not (exe := _resolve_cli_executable(row["name"], spec["exe"], config)): return off("UNAVAILABLE", "NOT_INSTALLED")
    if name == "agy":
        rec = _agy_record(profile_dir, config=config)
        row["models"] = glist(rec, "models")
        if not _agy_verified(profile_dir, config=config): return off("UNSAFE_TOOLS", "AGY_CANARY_FAILED" if rec else "AGY_CANARY_NOT_VERIFIED")
        return off("UNAVAILABLE", "INSTALLED_NOT_PROBED") if light else {**row, "reason": "ISOLATION_CANARY_VERIFIED"}
    if name == "omp":
        urls = {}
        problem = None
        try: urls = {} if light else _omp_urls(config)
        except ModelGuardError as exc: problem = exc
        for m in raw:
            if not (is_dict(m) and gt_s(m, "provider") and gt_s(m, "selector")): continue
            st = "AVAILABLE"
            why = "SUBSCRIPTION_OR_CPU_VERIFIED"
            try: _omp_model_guard(m["selector"], m["provider"], config, urls)
            except ValueError: st, why = _QT126
            except ModelGuardError as exc: st, why = exc.status, exc.reason
            prov = m["provider"]
            vapp(row, "models", mk('id provider status reason thinking billing', m["selector"], prov, st, why, keep(gseq(m, "thinking"), REASONING),
                                   "subscription" if prov == "openai-codex" else "local" if prov.endswith("-local") else "paid"))
        if problem: return off(problem.status, problem.reason)
        if any(veq(m, "status", "AVAILABLE") for m in row["models"]): return row
        return off("UNAVAILABLE", "INSTALLED_NOT_PROBED" if light else "NO_MODELS_IN_ISOLATED_PROFILE" if nv(row, "models")
                   else "NO_SAFE_ISOLATED_MODELS" if _omp_has_oauth_login() else "ISOLATED_NO_AUTH")
    if spec.get("local"):
        if name == "pi":
            provs = _pi_providers()
            pi_ids = [f"{p}/{m['id']}" for p, v in provs.items() if light or up(_port(v["baseUrl"])) for m in v["models"]]
            if not light and (live_p := {_port(u): set(ms) for u, ms in _LIVE_ENGINES.values() if ms}):
                pi_ids = (served := [i for i in pi_ids if vin(i.partition("/"), 2, gt(live_p, _port(gs(gd(provs, i.partition("/")[0]), "baseUrl"))))]) + excl(pi_ids, served)
            local_ids = pi_ids + local_ids
        try:
            if local_ids: _gpu_guard(config, row["name"], local_ids[0])
            row["models"] = local_ids
            why = "LOCAL_PORT_CLOSED"
        except ModelGuardError as exc: why = exc.reason
        if name == "opencode":
            row["models"] = [mk('id billing status reason', i, "local", "AVAILABLE", "LOCAL") for i in row["models"]] + (_opencode_models(exe) if ask else [])
        return {**row, "reason": "DOCUMENTED_NO_TOOLS"} if row["models"] else off("UNAVAILABLE", why)
    if "status" in spec and ask:
        if (said := _sign_in(name, exe)) == "out": return off("UNAVAILABLE", "SIGNED_OUT")
        if said != "free": row.update(billing="paid", reason="SIGNED_IN_WITH_KEY" if said else "SIGN_IN_UNKNOWN")
    return row
def _shipped(name): return mku(HARNESSES[name], 'executable argv context_disabled stdin output', sub2(HARNESSES, name, "exe"),
        [sub2(HARNESSES, name, "exe"), *sub2(HARNESSES, name, "argv")], True, vget(HARNESSES, name, "stdin", "none"), vget(HARNESSES, name, "output", "json"))
def _detect_impl(*, settings=None, include_models=True, model_catalog=None, port_probe=None, profile_dir=None, light=False):
    config = _settings(settings)
    ask = include_models and not light
    probe = port_probe or _port_open
    raw = model_catalog if model_catalog is not None else (_catalog_models(ext=_ext(config)) if ask else [])
    s1 = _s1_nodes() + _systemone_extra(settings)
    engines = {p: row for p, *row in LOCAL_ENGINES}
    for port, row in _env_engines().items(): engines.setdefault(port, row)
    if ask and not port_probe:
        with _sup(OSError, ValueError, _SubErr):
            for port, kind in _own_port_engines().items():
                if sub2(engines, port, 0) != kind:
                    engines[port] = [kind, "ollama" if kind == "ollama" else "openai", f"http://127.0.0.1:{port}" + ("" if kind == "ollama" else "/v1")]
    probed = _probe_ports([*engines, *(_port(u) for _, u, _ in s1)], probe)
    items = _entry_list(config, "providers", "id")
    taken = plks(items, "id")
    urls = {gs_o(i, "base_url").rstrip("/") for i in items}
    for port, (kind, proto, url) in engines.items():
        if nv(probed, port) or kind in taken or url in urls: continue
        if (found := _local_order(probe_local_models(url, proto)) if ask else []) or not ask:
            ap_d(items, 'id protocol base_url models supports_vision', kind, proto, url, found,
                 any(_model_has_vision(m, kind) for m in found) if found else _model_has_vision("", kind))
        taken.add(kind)
    providers = _provider_entries({**config, "providers": items})
    url_of = lambda r: urlsplit(sub2(r, "provider_config", "base_url"))
    up = _probe_ports([*map(url_of, live := by_veq(providers, "status", "AVAILABLE"))],
                      lambda u: probed[u.port] if u.port in probed else (port_probe(u.port) if port_probe else _port_open(u.port, host=u.hostname)))
    for r in live:
        if nv(up, url_of(r)): r.update(status="UNAVAILABLE", reason="LOCAL_PORT_CLOSED")
    _LIVE_ENGINES.clear()
    _LIVE_ENGINES.update({r["name"][9:]: (sub2(r, "provider_config", "base_url") + ("/v1" if veq(r["provider_config"], "protocol", "ollama") else ""), r["models"])
                          for r in providers if veq(r, "status", "AVAILABLE")})
    local_ids = [f"{k}/{m}" for k, (_, ms) in _LIVE_ENGINES.items() for m in ms]
    own = _harness_entries(config)
    def harness(name):
        try: return _harness_row(name, config, raw=raw, local_ids=local_ids, ask=ask, light=light, profile_dir=profile_dir, up=probe)
        except (OSError, ValueError, KeyError, ModelGuardError) as exc:
            return mk('name zh status reason models reasoning billing', name if name in _BUILT_IN else f"harness:{name}", sub2(HARNESSES, name, "zh"),
                      "UNAVAILABLE", "DETECT_" + ename(exc), [], [], "paid")
    own_n = plks(own, "name")
    backends = ([harness(n) for n in HARNESSES if f"harness:{n}" not in own_n]
                + [mk('name zh status reason note models reasoning billing', f"harness:{n}", zh, "UNSAFE_TOOLS", "NO_VERIFIED_NO_TOOLS_MODE", why, [], [], "paid")
                   for n, (zh, exe, why) in vit(PRESETS, "harnesses_out") if ask and _find(exe)])
    for name, u, mid in s1[2:3] + s1[:2] + s1[3:]:
        st = "UNAVAILABLE"
        why = "LOCAL_CPU_SERVICE_DOWN"
        if probed[port := _port(u)] and light: why = "PORT_OPEN_HEALTH_NOT_QUERIED"
        elif probed[port]:
            try:
                h = _http_json(u + "/health", timeout=HEALTH_TIMEOUT)
                ready = is_dict(h) and (geq(h, "status", "ready") and geq(h, "device", "cpu") and geq(h, "model", mid)
                                        if name == "systemone" else gin(h, "status", _QT4045) and h.get("device", "cpu") == "cpu")
                if ready and not mid and _SAFE_SELECTOR.fullmatch(m := gs_o(h, "model")): mid = m
                st, why = _QT128 if ready else _QT129
            except _E_OV: why = "HEALTH_QUERY_FAILED"
        ap_d(backends, 'name zh status reason models reasoning billing', name, _QT990.get(name, "System One"), st, why, [mid] if mid else [], [], "local")
    backends += providers + own
    for row in backends:
        if veq(row, "status", "AVAILABLE") and (why := _resting(row["name"]) or (veq(row, "billing", "paid") and not _paid_limit(config) and "PAID_OFF")):
            row.update(status="UNAVAILABLE", reason=why)
    jobs = _job_order(config, backends)
    if ask: _note_lack(backends, plks(jobs["translate"], "backend"))
    return mk('schema backends jobs allow_harness_extensions model_count', "modops.models.v1", backends, jobs, _ext(config), sum(vl(r, "models") for r in backends))
def detect(*, settings=None, include_models=True, model_catalog=None, port_probe=None, profile_dir=None, light=False):
    try: return _detect_impl(settings=settings, include_models=include_models, model_catalog=model_catalog, port_probe=port_probe, profile_dir=profile_dir, light=light)
    except Exception as exc:
        return mk('schema backends jobs model_count error', "modops.models.v1", [], _job_order({}), 0, "DETECT_" + ename(exc))
def status_line(listing):
    try:
        rows = [r for r in gt(listing, "backends") if is_dict(r) and gt_s(r, "name")]
        avail = plk_geq(rows, "name", "status", "AVAILABLE")
        unchk = [r["name"] for r in rows if gne(r, "status", "AVAILABLE") and gin(r, "reason", _NOT_PROBED)]
        off = [r["name"] for r in rows if vnin(r, "name", avail) and vnin(r, "name", unchk) and gne(r, "reason", "NOT_INSTALLED")]
        text = ("[models] optional backends available: " + (jc(avail) or "none")
                + ("; installed, checked on use: " + jc(unchk) if unchk else "")
                + "; unavailable: " + (jc(off) or "none")
                + ("; discovery " + vs(listing, "error")[:60] if listing.get("error") else ""))
    except Exception as exc: text = f'[models] optional backends unknown ({ename(exc)})'
    return text + " (optional; go and QA verdicts do not depend on them; sign-in is an owner action)"
def go_status_line(profile_dir=None, *, port_probe=None):
    try: return status_line(detect(include_models=False, light=True, profile_dir=profile_dir, port_probe=port_probe))
    except Exception as exc: return status_line({"backends": [], "error": ename(exc)})
def _job_order(config, rows=()):
    own = gad(config, "jobs")
    more = []
    billing = {r["name"]: r.get("billing") for r in rows}
    for r in rows:
        if vne(r, "status", "AVAILABLE") or (nm := r["name"]) in _QT7 or nm in DEFAULT_MODELS or nm.startswith("systemone:"): continue
        if amap(is_dict, ms := r['models']):
            for b in _RANK:
                if ids := [m["id"] for m in ms if veq(m, "status", "AVAILABLE") and veq(m, "billing", b)]:
                    ap(more, _RANK[b], {"backend": nm, "model": ids[0] if b == "local" else _best(ids)})
        else: ap(more, _RANK[r["billing"]], {"backend": nm, **({"model": ms[0]} if ms else {})})
    vis_more = []
    by_name = {gnm(r): r for r in rows}
    pi_img = set(_pi_models("image")) if any_in(_PI_NAMES, by_name) else set()
    for rank, item in more:
        if ng(r := gmap(by_name, bn := item["backend"]), "supports_vision"): continue
        if bn in _PI_NAMES or (bn.startswith("provider:") and r.get("models")):
            pred = (lambda m: m in pi_img) if bn in _PI_NAMES else (lambda m, k=bn[9:]: _model_has_vision(m, k))
            if not (img_m := nx(m for m in gt(r, "models") if is_text(m) and pred(m))): continue
            ap(vis_more, rank, {**item, "model": img_m})
        else: ap(vis_more, rank, item)
    out = {}
    for job in MODEL_JOBS:
        rows_ = [(0, i) for i in own[job]] if gt_l(own, job) else [
            (_RANK["paid"] if geq(billing, i if is_text(i) else i["backend"], "paid") else 0, i) for i in DEFAULT_ORDERS[job]
        ] + (vis_more if job == "vision" else more)
        order = [{"backend": i} if is_text(i) else pick_in(i, _QT991) for _, i in sk(rows_, ig(0)) if is_text(i) or (is_dict(i) and gt_s(i, "backend"))]
        out[job] = sk(order, lambda i: (veq(i, "backend", "none"), vne(i, "backend", config.get("first"))))
    return out
def _row(listing, name): return nx((r for r in gt(listing, "backends") if geq(r, "name", name)))
def _model_row(row,
        model): return nx((m for m in gt(row or {}, "models") if is_dict(m) and (geq(m, "id", model) or not model and geq(m, "status", "AVAILABLE"))))
def _backend_status(listing, backend, model):
    if (row := _row(listing, backend)) is None: return _QT131
    if backend == "agy" and veq(row, "status", "AVAILABLE") and model and row.get("models") and model not in row["models"]:
        return _QT132
    if backend != "omp" or vin(row, "status", _QT6): return row["status"], gs(row, "reason")
    wanted = _model_row(row, model)
    return (wanted["status"], gs(wanted, "reason")) if wanted else ("UNAVAILABLE", gs(row, "reason") if ng(row, "models") else "MODEL_NOT_IN_CATALOG")
def _resolve_backend(job, listing, backend=None, model=None, thinking=None):
    for entry in ([{"backend": backend, "model": model, "thinking": thinking}] if backend else gl(listing["jobs"], job)):
        if (name := entry["backend"]) in _PI_NAMES: name = next((n for n in _PI_NAMES if _row(listing, n)), name)
        row = _row(listing, name)
        chosen = model or entry.get("model") or gs(DEFAULT_MODELS, name) or og(_model_row(row, ""), "id") or next(filter(is_text, gt(row or {}, "models")), "")
        if name == "agy" and not model and row and row.get("models"): chosen = _pick_agy_model(chosen, row["models"])
        st, reason = _backend_status(listing, name, chosen)
        if st == "AVAILABLE": return name, chosen, thinking or entry.get("thinking"), None
        if backend: return name, chosen, thinking, (st, reason)
    return backend or "", model or "", thinking, _QT133
def run(job, prompt, *, backend=None, model=None, thinking=None, settings=None, profile_dir=None, timeout=40,
        listing=None, runner=None, http_post=_http_json, deadline_monotonic=None):
    real = runner is None
    runner = runner or _process
    start = time.perf_counter()
    target = backend or ""
    digest = clean = ""
    config = {}
    el = lambda: time.perf_counter() - start
    done = lambda ans, mid: _ok(target, ans, job=job, model=mid, elapsed=el())
    fail = lambda status, why: _fail(status, target, why, job=job, model=model)
    try:
        ban(job not in MODEL_JOBS, "unknown model job")
        if deadline_monotonic is not None:
            if (rem_dl := deadline_monotonic - mono()) <= 0: return {**fail("ERROR", "TIMEOUT"), "seconds": r3(el())}
            timeout = min(float(timeout), rem_dl)
        clean = _bounded(prompt)
        config = _settings(settings)
        digest = sha256_bytes(enc_u(clean))
        listing = detect(settings=settings, profile_dir=profile_dir) if listing is None else listing
        target, model, thinking, blocked = _resolve_backend(job, listing, backend, model, thinking)
        if model: _model_selector(model)
        row = _row(listing, target) or {}
        if target == "pi": target = "harness:pi"
        if not blocked and real:
            if _CIRCUIT.get((target, model or ""), 0) > mono(): blocked = ("UNAVAILABLE", "CIRCUIT_OPEN")
            elif why := _resting(_rest_key(target, model)): blocked = _said(why)
            elif geq(_model_row(row, model) or row, "billing", "paid"): _take_paid_call(config)
        if blocked: result = fail(*blocked)
        elif target.startswith("provider:"):
            if not (pcfg := row.get("provider_config") or nx(p["provider_config"] for p in _provider_entries(config) if veq(p, "name", target))):
                _mu("UNKNOWN_BACKEND")
            result = done(call_provider(pcfg, clean, model=model, timeout=timeout, http_post=http_post), model or nx(iter(gseq(pcfg, "models"))))
        elif s1 := nx(n for n in _s1_nodes() + _systemone_extra(settings) if veq(n, 0, target)):
            if job != "choice": result = fail("UNAVAILABLE", "SYSTEMONE_CHOICE_SCORE_ONLY")
            else:
                q = mk("type instructions criteria", "choice", clean, _S1_CHOICE_CRIT)
                data = http_post(s1[1] + "/v1/systemone", payload=mk("state questions model", _S1_CHOICE_STATE, {"answer": q}, s1[2] or model), timeout=timeout)
                choice = g2(data, "answers", "answer") if is_dict(data) else None
                ban(ndict(data) or (s1[2] and gne(data, "model", s1[2]))
                    or not __import__("modops_systemone")._valid_answer(q, choice, strict=False), "System One choice response invalid")
                result = done(choice, data.get("model"))
        else:
            timeout = _clamp_to(timeout)
            omp_provider = hcfg = env = None
            if target == "agy" and not _agy_verified(profile_dir, config=config): _ms("AGY_CANARY_NOT_VERIFIED")
            if target == "omp":
                if ndict(chosen := nx(r for r in gt(_row(listing, "omp") or {}, "models") if geq(r, "id", model))): _mu("MODEL_NOT_IN_CATALOG")
                omp_provider = _omp_model_guard(model, chosen.get("provider"), config, provider_urls=_omp_urls(config))
            if target.startswith("harness:"):
                hcfg = row.get("harness_config") or nx(h.get("harness_config") for h in _harness_entries(config) if veq(h, "name", target)) or (_PI_HARNESS if target == "harness:pi" else None)
                if not hcfg: _mu("UNKNOWN_BACKEND")
            with _TempDir(prefix="modops-prompt-", dir=_safe_prompt_root(context_disabled=target in _QT300 or bool(hcfg and hcfg.get("context_disabled")),
                          check_claude_memory=target == "claude-cli"), ignore_cleanup_errors=True) as workdir:
                wtext(ppath := Path(workdir, "prompt.txt"), ptext := _SYSTEM_PROMPT + "\n\n" + clean)
                input_text = ""
                if target == "claude-cli":
                    ban(bool(thinking) and thinking not in REASONING[2:7], "unsupported Claude reasoning level")
                    args = ["claude", "-p", "--model=" + (model or "opus"), *_CLAUDE_RUN_HEAD, *_claude_lock(config),
                            *(("--fallback-model", "opus") if model and "-" in model else ()), *(("--effort", thinking) if thinking else ())]
                    input_text = ptext
                elif target == "omp":
                    ban(bool(thinking) and thinking not in REASONING, "unsupported OMP thinking level")
                    args = _omp_argv("omp", workdir, model, timeout, config, *(("--thinking", thinking) if thinking else ()), "@" + str(ppath))
                elif target.startswith("harness:"):
                    raw = list(hcfg.get("argv", [gs(hcfg, "executable")]))
                    kind, _, mid = text_of(model).partition("/")
                    base = _LIVE_ENGINES.get(kind, ("",))[0]
                    if "{root}" in gs_s(hcfg, "env") and not base: _mu("LOCAL_PORT_CLOSED")
                    subs = mk('{prompt_file} {model} {id} {root} {folder} {providers} {prompt}', str(ppath), model or "", mid, base.removesuffix("/v1"), workdir,
                              _jd({kind: {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": base, "apiKey": "local"}, "models": {mid: {}}}} if base else {}), ptext)
                    fill = lambda t: _QR135.sub(lambda m: subs[m[0]], t)
                    args = lmap(fill, raw if model else _drop_empty_model(raw))
                    env = {k: fill(v) for k, v in gmit(hcfg, "env")} or None
                    if target == "harness:pi" and thinking:
                        ban(thinking not in REASONING, "unsupported Pi thinking level")
                        drop = {i + k for i, a in enumerate(args) if a == "--thinking" for k in _QT136}
                        args = [args[0], "--thinking", thinking, *(a for i, a in enumerate(args[1:], 1) if i not in drop and nsw(a, "--thinking="))]
                    input_text = ptext if geq(hcfg, "stdin", "prompt") else ""
                    timeout = min(timeout, float(hcfg.get("timeout", timeout)))
                elif target == "agy":
                    if lgt(subprocess.list2cmdline(args := _agy_argv("agy", timeout, model, ptext)), 30000): _mu("AGY_CMDLINE_TOO_LONG")
                elif target == "codex-cli":
                    args = ["codex", *_CODEX_LOCK, *(("--model", model) if model else ()), "-"]
                    input_text = ptext
                else: raise ValueError("unsupported model backend")
                args = _open_args(args, config)
                if (exe := _resolve_cli_executable(target, args[0], config)) is None: out = st_r("UNAVAILABLE", "NO_DIRECT_SAFE_EXECUTABLE")
                else:
                    if _is_pi(args[0], exe): _pi_isolate(args, workdir, config, target, model)
                    args[0:1] = list(exe) if is_tup(exe) else [exe]
                    out = runner(args, prompt=input_text, timeout=timeout, directory=workdir, environment=env)
                sf = _claude_stdout_failure(out.get("stdout")) if target == "claude-cli" else None
                if vne(out, "status", "OK") or sf:
                    result = fail(*(_said(sf) if (sf := sf or _stderr_failure(out.get("stderr"))) else (out["status"], out.get("reason"))))
                else:
                    if target == "omp": _verify_omp_route(out["stdout"], model, omp_provider, _ext(config))
                    if is_text(mode := (hcfg or {}).get("output_format") or (hcfg or {}).get("output", "json")) and mode.startswith("json:"):
                        ans = _parse_json(out["stdout"])
                        for field in mode[5:].split("."):
                            ban(ndict(ans) or field not in ans, "missing JSON path")
                            ans = ans[field]
                        ban(ndict(ans := _lenient_json(ans) if is_text(ans) else ans), "expected JSON object")
                    else: ans = _parse_answer(out["stdout"], target, mode=mode)
                    result = done(ans, model)
    except ModelGuardError as exc: result = fail(exc.status, exc.reason)
    except Exception as exc: result = fail("ERROR", ename(exc))
    if real and vin(result, "error", _REST_S) and not _resting(key := _rest_key(target, model)): _rest(key, result["error"])
    elif real and veq(result, "error", "RATE_LIMITED"): _CIRCUIT[(target, model or "")] = mono() + 30.0
    with _sup(Exception):
        result["seconds"] = result.get("seconds", r3(el()))
        _log(profile_dir, mk('job backend model prompt_sha256 prompt_size seconds ok status error',
                             job, target, model, digest, len(enc_u(clean)), result["seconds"], result["ok"], result["status"], result.get("error")))
    rkw = mk("settings profile_dir timeout http_post deadline_monotonic", settings, profile_dir, timeout, http_post, deadline_monotonic)
    if real and not backend and vin(result, "error", _REST_S): return run(job, prompt, thinking=thinking, **rkw)
    if nv(result, "ok") and target.startswith("harness:") and "TIMEOUT" not in vs(result, "error"):
        kind, _, mid = text_of(model).partition("/")
        if kind in _LIVE_ENGINES: return run(job, prompt, backend=f"provider:{kind}", model=mid, listing=listing, **rkw)
        if is_dict(pi_p := _pi_providers().get(kind)) and pi_p.get("baseUrl"):
            with _sup(Exception):
                return _ok(f"provider:{kind}", call_provider(mk("id protocol base_url models cpu_only", kind, "openai", pi_p["baseUrl"], [mid] if mid else [],
                           _gpu_safe(f"provider:{kind}", config)), clean, model=mid, timeout=timeout, http_post=http_post), job=job, model=mid, elapsed=el())
    return result
def _drop_empty_model(argv):
    drop = {i + k for i, a in enumerate(argv) if a == "--model" and argv[i + 1:i + 2] in (['{model}'], ['']) for k in _QT136}
    return [a for i, a in enumerate(argv) if i not in drop and a not in _QT5]
def _classify_limit_text(text):
    low = text.casefold()
    return "SIGNED_OUT" if any_in(_SIGNED_OUT_TOKENS, low) else "QUOTA_EXHAUSTED" if any_in(_QUOTA_TOKENS, low) else "RATE_LIMITED" if any_in(_RATE_TOKENS, low) else None
def _stderr_failure(stderr): return _classify_limit_text(dec_r(stderr)) if is_by(stderr) and stderr else None
def _claude_stdout_failure(stdout):
    text = ""
    with _sup(UnicodeError): text = dec_s(stdout) if is_by(stdout) and lle(stdout, MAX_OUTPUT) else ""
    for i, chunk in enumerate((text, *text.splitlines())):
        with _sup(ValueError):
            if is_dict(ev := _jl(chunk)) and gis(ev, "is_error") and (i == 0 or geq(ev, "type", "result")) and (
                    c := _classify_limit_text(j1(str(v) for v in map(ev.get, _QT4) if isinstance(v, (str, dict))))): return c
    return
_PI_NAMES = _QT137
_PI_HARNESS = _shipped("pi")
def probe_local_models(base_url, protocol="openai", *, timeout=1.5, http_get=None):
    base = local_url(base_url)  # non-loopback URLs are refused unprobed
    get = http_get or (lambda url: _http_json(url, timeout=timeout))
    url, lk, ik = (base + "/api/tags", "models", "name") if protocol == "ollama" else (base + ("/models" if base.endswith("/v1") else "/v1/models"), "data", "id")
    try: rows = get(url).get(lk)
    except Exception: return []
    return sorted({n for r in rows if is_dict(r) and is_text(n := r.get(ik)) and _SAFE_SELECTOR.fullmatch(n)} if is_list(rows) else ())
def _env_engines(env=None):  # {port: (id, protocol, URL)}, loopback http only
    out = {}
    for key in _QT3 if gne(e := nn(env, _env), "MODOPS_NO_MODEL_CONFIG", "1") else ():
        for raw in _QR118.split(gs(e, key)):
            with _sup(ValueError, OSError):
                url = local_url("http://" + raw.strip().removeprefix("http://").replace("0.0.0.0", "127.0.0.1", 1))
                out.setdefault(p := _port(url), (f"local-{p}", *(("ollama", url) if key == "OLLAMA_HOST" else ("openai", url if urlsplit(url).path else url + "/v1"))))
    return out
def _no_link_chain(path, stop=None):
    cur = Path(path)
    lim = Path(stop) if stop is not None else None
    while True:
        with _sup(FileNotFoundError):  # junctions are not is_symlink() on Windows
            if cur.is_symlink() or gaf(os.lstat(cur), "st_file_attributes") & 0x400: return False
        if (lim is not None and cur == lim) or cur.parent == cur: return True
        cur = cur.parent
def _parse_dynamic_launcher(path):
    if nsw(path.name, "Start-") or extcf(path) != ".ps1" or ncf(path) in _BUILTIN_LAUNCHER_NAMES or not _no_link_chain(path): return
    try:
        if not stat.S_ISREG(path.lstat().st_mode): return
        with path.open("rb") as h: head = dec_sr(h.read(4096))
    except OSError: return
    if not (pm := _PORT_PARAM_RX.search(jn(ln for ln in head.splitlines() if nsw(ln.lstrip(), "#")))) or not 1024 <= (port := int(pm[1])) <= 65535: return
    if not (slug := _QR138.sub("-", path.stem.removeprefix("Start-").casefold()).strip("-")) or slug in _BUILTIN_LAUNCHER_IDS: return
    cpu = cfin(rm[1], _QT2) if (rm := _ROLE_HDR_RX.search(head)) else slug.endswith("-cpu")
    vs = rx_b(_QR139, slug)
    role = rm[1].casefold() if rm else (("vision_decision" if vs else "decision") if cpu else "executor")
    return mk('id role model url port protocol cpu_only supports_vision script', slug, role,
              (mm_ := _MODEL_ID_RX.search(head)) and _SAFE_SELECTOR.fullmatch(mm_[1]) and mm_[1] or slug,
              f"http://127.0.0.1:{port}" + ("" if cpu else "/v1"), port, "systemone" if cpu else "openai", cpu,
              True if role == "vision_decision" else (cfeq(vm[1], "true") if (vm := _VIS_HDR_RX.search(head)) else vs), str(path))
def discover_launchers(*, env=None, roots=None):
    e = nn(env, _env)
    if ckey := (gs_o(e, "MODOPS_LLM_LAUNCHERS"), int(mono() // 5)) if roots is None and env is None and "unittest" not in sys.modules else None:
        if ckey in _LAUNCHER_CACHE: return [dict(x) for x in _LAUNCHER_CACHE[ckey]]
    host_dirs = [] if roots is not None else [Path(f"{d}:/LLM/Launchers") for d in "DCE"]
    found = {}
    ports = set()
    skip_dyn = "unittest" in sys.modules or geq(e, "MODOPS_NO_HOST_LAUNCHERS", "1")
    for d in uniq(lmap(Path, roots) if roots is not None else [Path(x.strip()) for x in gs_o(e, "MODOPS_LLM_LAUNCHERS").split(os.pathsep) if x.strip()] + host_dirs):
        for name, spec in _LAUNCHERS.items():
            with _sup(OSError):
                if vnin(spec, "id", found) and isf(f := d / name) and _no_link_chain(f):
                    found[spec["id"]] = {**spec, "script": str(f)}
                    ports.add(spec["port"])
        if not (d in host_dirs and skip_dyn):
            with _sup(OSError):
                for f in sorted(d.glob("Start-*.ps1")):
                    if (dyn := _parse_dynamic_launcher(f)) and vnin(dyn, "id", found) and vnin(dyn, "port", ports):
                        found[dyn["id"]] = dyn
                        ports.add(dyn["port"])
        if roots is None and "piccolo-vl" not in found:
            with _sup(OSError):
                if (spec := _LAUNCHERS.get("Start-Piccolo-4B-VL-CPU.ps1")) and isf(f := d.parent / "Engines/piccolo_vl/piccolo_vl_server.py") and _no_link_chain(f):
                    found["piccolo-vl"] = {**spec, "server": str(f)}
    out = lvals(found)
    if ckey is not None:
        _LAUNCHER_CACHE.clear()
        _LAUNCHER_CACHE[ckey] = tuple(dict(x) for x in out)
    return out
def _launch_argv(target, port, env, roots):
    if geq(nn(env, _env), "MODOPS_NO_MODEL_CONFIG", "1"): return ok_r(False, "AUTO_START_DISABLED")
    script = nx((x["script"] for x in discover_launchers(env=env, roots=roots) if veq(x, "id", target) and "script" in x))
    return ok_r(False, "LAUNCHER_NOT_FOUND") if script is None or not _no_link_chain(Path(script)) else [*_PS_FILE_HEAD, script, "-Port", str(port)]
def _spawn_detached(argv, *, cwd=None, env=None, executable=None):
    n = subprocess.DEVNULL
    flags = NO_WINDOW | gaf(subprocess, "CREATE_NEW_PROCESS_GROUP")
    ce = _safe_environment()
    if is_dict(env): ce.update({k: str(v) for k, v in env.items() if is_text(k) and v is not None})
    kw = mk("stdin stdout stderr close_fds env", n, n, n, True, ce)
    if cwd is not None: kw["cwd"] = str(cwd)
    if executable is not None: kw["executable"] = str(executable)
    for f in (flags | gaf(subprocess, "CREATE_BREAKAWAY_FROM_JOB"), flags):  # outlive the parent's job; a job may forbid it
        with _sup(OSError): return subprocess.Popen(argv, creationflags=f, **kw)
    return
def ensure_executor_server(target="basalt", *, env=None, launcher_roots=None, port_probe=None, http_get=None, spawner=None,
                           timeout=45.0, sleep=time.sleep, warmup=False, http_post=None):
    if not (spawner or port_probe or http_get):
        with _sup(Exception): _hl.auto_heal_vram_manifest(env=env, timeout=timeout)
    match = lambda seq: nx(x for x in seq if veq(x, "id", target) and geq(x, "role", "executor"))
    if (spec := match(_LAUNCHERS.values()) or match(discover_launchers(env=env, roots=launcher_roots))) is None: return ok_r(False, "UNKNOWN_EXECUTOR")
    def ready(started):
        if not (up := (port_probe or _port_open)(spec["port"]) and probe_local_models(spec["url"], spec["protocol"], http_get=http_get)): return
        res = mk('ok id url model started', True, target, spec["url"], spec["model"], started)
        if warmup and geq(spec, "protocol", "openai") and not skyrim_live():
            with _sup(Exception):
                if is_dict(resp := (http_post or _http_json)(spec["url"] + "/chat/completions",
                        payload=mk('model stream max_tokens messages', up[0] if is_list(up) else spec["model"], False, 1, _WARMUP_MSGS),
                        timeout=max(5.0, dl - time.monotonic()))) and "error" not in resp and "choices" in resp: res["warmed"] = True
        return res
    dl = time.monotonic() + float(timeout)
    if (r := ready(False)): return r
    if is_dict(argv := _launch_argv(target, spec["port"], env, launcher_roots)): return argv
    if ng(spec, "cpu_only") and skyrim_live(): return ok_r(False, "GPU_RESERVED_SKYRIM_LIVE")
    with _sup(Exception): (spawner or _spawn_detached)(argv)
    while not (r := ready(True)) and time.monotonic() < dl: sleep(0.5)
    return r or ok_r(False, "NOT_HEALTHY_AFTER_START")
def _entry_list(block, key, id_key):
    raw = block.get(key)
    return [{id_key: k, **v} for k, v in raw.items() if is_dict(v)] if is_dict(raw) else (lflt(is_dict, raw) if is_list(raw) else [])
def set_first(settings_path, name):
    path = Path(settings_path) if settings_path else LOCAL_SETTINGS
    data = read_json(path) if isf(path) else {}
    ban(ndict(data) or ndict(sdd(data, "models")), "settings file must hold a JSON object with an object 'models' section")
    if name != "auto": ban(name not in (names := plk(detect(settings=settings_path, light=True)["backends"], "name")), "use one of: auto, " + jc(names))
    data["models"].pop("first", None)
    if name != "auto": data["models"]["first"] = name
    write_json(path, data, sort_keys=False)
def overview(settings=None, *, test=False):
    config = _settings(settings)
    texts = PRESETS["problems"]
    if test: _state(lambda d: ([d.pop(k, None) for k in _QT1], [v.__setitem__(2, 0) for v in gmap(d, "signed").values()]))
    if _resolve_cli_executable("agy", "agy", config) and not _resting("agy-check") and (not (rec := _agy_record(config=config)) or (test and gne(rec, "status", "PASS"))):
        if geq(agy_isolation_canary(None, settings=settings), "reason", "TIMEOUT"): _rest("agy-check", "TIMEOUT", 6 * 3600)
    listing = detect(settings=settings)
    rows = by_k(listing["backends"], "name")
    tr_jobs = sub2(listing, "jobs", "translate")
    order = uniq(plki(tr_jobs, "backend"))
    if test:
        def ask(name):
            m = next(i for i in tr_jobs if veq(i, "backend", name)).get("model")
            r = rows[name]
            if vne(r, "status", "AVAILABLE") or geq(_model_row(r, m) or r, "billing", "paid"): return
            res = run("translate", 'Return exactly this JSON object: {"ok":true}', backend=name, model=m,
                      settings=settings, listing=listing, timeout=90)
            if nv(res, "ok"): upd_k(r, 'status reason detail', "UNAVAILABLE", res["error"] if vin(res, "error", texts) else "NO_ANSWER", res["error"])
        with concurrent.futures.ThreadPoolExecutor(3) as pool: list(pool.map(ask, keep(order, rows)))
    ready = []
    for name in uniq([*order, *rows]):
        r = gmap(rows, name)
        if gne(r, "status", "AVAILABLE") or (geq(r, "billing", "local") and "harness_config" in r
                and all(vin(str(m["id"] if is_dict(m) else m).partition("/"), 0, _LIVE_ENGINES) for m in r["models"])): continue
        paid = geq(r, "billing", "paid") or any(is_dict(m) and veq(m, "billing", "paid") and veq(m, "status", "AVAILABLE") for m in r["models"])
        ap_d(ready, 'name zh kind', name, r.get("zh", name) + "（付費 API）" * paid,
             "local" if name.startswith("provider:") and name[9:] in _LIVE_ENGINES or (geq(r, "billing", "local") and not paid) else "harness")
    used = paid_today()
    problems = ([mk("name zh fix", r["name"], *(t.format(zh=r.get("zh", r["name"])) for t in texts[r["reason"]]))
                 for r in rows.values() if vne(r, "status", "AVAILABLE") and vin(r, "reason", texts) and vne(r, "name", "harness:claude-local")]
                + [mk("name zh fix", n, *texts[n]) for n, on in (("PAID_CALL_LIMIT", used >= max(1, _paid_limit(config))), ("NONE", not ready)) if on])
    here = cnt_veq(ready, "kind", "local")
    line = (f"AI：{f'優先 {vget(rows, config["first"], "zh")}，其餘自動' if gin(config, 'first', rows) else '自動'}"
            f"（{'、'.join(plk_veq(ready, 'zh', 'kind', 'harness') + [f'本機 {here} 個'] * bool(here))}）"
            if ready else "AI：未找到（可以不用，部分文字會少一些翻譯）")
    return mk('schema zh ready problems', "modops.models.v2", line + (f"；含付費 API，今天 {used} 次" if used else ""), ready, problems)
def command(argv):
    p = argparse.ArgumentParser(prog="modops.py models", description="Show the AIs of this PC. They are found and used without any setting.")
    for flag, text in _QT0: p.add_argument(flag, action="store_true", help=text)
    add_cli_args(p, sub2(qa_table("cli"), "standalone", "models"))
    args = p.parse_args(argv)
    try:
        if args.start_systemone or args.stop_systemone:
            s1 = __import__("modops_systemone")
            res = s1.start_decision_servers(args.start_systemone, settings=args.config) if args.start_systemone else s1.stop_decision_servers(args.stop_systemone, force=True, settings=args.config)
            print(jdump(res, indent=2))
            return 0 if res.get("ok") else 1
        if args.use_backend: set_first(args.config, args.use_backend)
        out = detect(settings=args.config) if args.diagnose else overview(args.config, test=args.test)
    except (OSError, ValueError, ModelGuardError) as exc:
        print(jdump(mk('schema zh ready problems', "modops.models.v2", "AI：無法偵測", [],
                       [mk("name zh fix", "ERROR", f"偵測失敗：{scrub_text(exc)[:120]}", "按「重新偵測」再試一次。")]), indent=2))
        return 2 if args.use_backend else 0
    print(jdump(out, indent=2) if (args.json or args.diagnose) else jn([out["zh"], *(f"- {x['zh']}：{x['fix']}" for x in out["problems"])]))
    return 0
