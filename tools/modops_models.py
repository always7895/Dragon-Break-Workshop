import argparse, base64, concurrent.futures, contextlib, ctypes, datetime as dt, functools, http.client, io, ipaddress, json, os, re, shutil, socket, sqlite3, stat, subprocess, sys, tempfile, threading, time, urllib.parse
from pathlib import Path
from modops_hostlock import ModelGuardError, NoRedirect, handoff_gpu_to_skyrim, skyrim_live, vram_floor_ok  # re-exported here
from modops_shared import (
    REPO_ROOT, _E_OV, _E_OVT, _E_TV, ap, ap_d, as_dict, cf, cf_end, cfeq, cfin, cfne, cfo, dec_r, enc_u, extcf, fmns,
    fmtime, fsz, g0, g2, gb, gcf, gd, geq, gf, gin, gis, gl, glist, gmap, gne, gs, gs_s, gseq, gstr, gt, ig, is_bool,
    is_dict, is_int, is_list, is_seq, is_text, isf, j1, jc, jn, lgt, lle, lne, load_consts, mk, mkdirs, mku, nany,
    ncf, ndict, nexi, nfm, ng, nis, nisf, nlist, nrx, nsw, nsym, ntext, nv, nx, og, qa_table, read_json,
    read_json_dict, read_json_or, rm_tree, rtext, run_hidden, sha256_bytes, sk, stemcf, strip_s, sub2,
    terminate_tree, text_of, uniq, upd_d, upd_k, vapp, veq, vget, vi, vin, vit, vl, vlt, vne, vnin, vs, vstrip,
    write_json, wtext,
)
from ctypes import byref as _byref, sizeof as _csz
from re import search as _rsearch
from contextlib import suppress as _sup
from json import dumps as _jd, loads as _jl
from modops_win32 import apis as _apis, dll as wdll, struct_t as _st
load_consts(globals(), "models_rx")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ROOT = REPO_ROOT
LOCAL_SETTINGS = ROOT / 'config/local-settings.json'
PRESETS = read_json(ROOT / 'config/model-presets.json')
HARNESSES = PRESETS["harnesses"]
_LAUNCHERS = PRESETS["launchers"]
_C = load_consts(globals(), PRESETS["constants"])
LOCAL_ENGINES = tuple((port, kind, proto, f"http://127.0.0.1:{port}{path}") for port, kind, _, proto, path in PRESETS["local_engines"])
_ENGINE_ZH = {row[1]: row[2] for row in PRESETS["local_engines"]}
_LIVE_ENGINES = {}
urlsplit = urllib.parse.urlsplit
DEFAULT_ORDERS = {k: tuple(v) for k, v in vit(_C, "default_orders")}
_HARNESS_ENV = frozenset(k for h in HARNESSES.values() for k in gt(h, "env"))
def _ext(config): return gis(config, "allow_harness_extensions")  # owner opt-in
def _open_args(args, config): return [a for a in args if a not in _EXT_OFF] if _ext(config) else args
def _claude_lock(config): return () if _ext(config) else _CLAUDE_LOCK
def _pick_agy_model(preferred, available=None):
    if not available or (preferred and preferred in available): return preferred
    tier = next((s for s in _QT36 if preferred and preferred.endswith(s)), "-medium")
    rows = [(float(m[1]), -("hydrogen carbon neon".split() + [m[2]]).index(m[2]), i) for i in available if i.endswith(tier) and (m := _QR100.match(i))]
    return max(rows)[2] if rows else next((i for i in available if i.startswith("gemini-")), preferred)
def scrub_text(value): return SAVE_NAME.sub("<save>", USER_FOLDER.sub("<user>", value if is_text(value) else str(value)))
def _bounded(value, maximum=MAX_PROMPT):
    clean = scrub_text(value)
    if lgt(clean, maximum): raise ValueError("prompt exceeds bounded input allowance")
    return clean
def _safe_environment(overrides=None):
    env = {k: v for k, v in os.environ.items() if k.upper() in _ENV_ALLOWED and is_text(v)}
    env.update(PYTHONDONTWRITEBYTECODE="1", NO_COLOR="1")
    for k, v in (overrides or {}).items():
        if k.upper() not in _ENV_ALLOWED | _HARNESS_ENV or ntext(v): raise ValueError("unsafe subprocess environment override")
        env[k] = v
    return env
def _model_selector(value):
    if ntext(value) or _SAFE_SELECTOR.fullmatch(value) is None or any(f in value.casefold()
            for f in DANGEROUS_FLAGS): raise ValueError("model id contains unsafe characters")
    return value
def _find(name):
    if ntext(name) or not name or any(x in name for x in "\r\n\0"): return
    if Path(name).is_absolute(): return str(Path(name)) if isf(name) else None
    return None if "/" in name or "\\" in name else shutil.which(name) or _find_installed(name)
def _find_installed(name):
    if geq(os.environ, "MODOPS_NO_MODEL_CONFIG", "1"): return
    own = [str(p) for root, _, rest in (spec.format(name).partition("/") for spec in _CLI_FOLDERS if "{0}" in spec) if (base := os.environ.get(root)) and (p := Path(base, rest)).is_dir()]
    return shutil.which(name, path=os.pathsep.join(own + _shared_folders(*map(os.environ.get, _QT35), int(time.time() / 60))))
@functools.lru_cache(2)
def _shared_folders(*_roots_and_minute):  # the same for every program; newest version of an editor extension first
    out = []
    for root, _, rest in (spec.partition("/") for spec in _CLI_FOLDERS if "{0}" not in spec):
        with _sup(OSError): out += sorted(map(str, Path(base).glob(rest)), reverse=True) if (base := os.environ.get(root)) else []
    return out
def _direct_executable(name):
    if not (found := _find(name)): return
    return _unwrap(Path(found)) or (None if Path(name).is_absolute() or not (other := _find_installed(name)) else _unwrap(Path(other)))
def _unwrap(path):  # an npm-style .cmd gives its .exe, or node and its script
    if os.name != "nt" or extcf(path) not in _QT34: return str(path)
    with _sup(OSError):
        hits = _SHIM.findall(rtext(path.with_suffix(".cmd")))
        if hits and isf(target := path.parent / hits[-1]) and nsym(target):
            if extcf(target) == ".exe": return str(target)
            if (node := _find("node")) and cf_end(node, ".exe"): return node, str(target)
    return
def _exe_id(exe): return "{0.st_size}-{0.st_mtime_ns}".format(os.stat(exe[-1] if isinstance(exe, tuple) else exe))
def _resolve_cli_executable(backend, executable, config=None):
    if (found := _direct_executable(executable)): return found
    overrides = config.get("executables") if is_dict(config) else None
    if ndict(overrides): return
    for key in (backend, executable):
        cand = overrides.get(key)
        if is_text(cand) and cand.strip() and ncf(Path(cand)) not in SHELLS:
            if (resolved := _direct_executable(cand)): return resolved
    return
def _fail(status, backend, reason, *, job=None, model=None): return mk('ok status backend job model error answer', False, status, backend, job, model,
        str(reason)[:240], None)
def _ok(backend, answer, *, job, model, elapsed): return mk('ok status backend job model answer seconds error', True, "OK", backend, job, model, answer,
        round(elapsed, 3), None)
def _log(profile, record):
    if profile is None: return
    with _sup(Exception):
        path = Path(profile, "modops-models.jsonl")
        safe = {k: record.get(k) for k in _QT33}
        for f in _QT32: safe[f] = scrub_text(safe[f] or "")[:180]
        safe["time_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
        mkdirs(path.parent)
        with path.open("a", encoding="utf-8", newline="\n") as h: h.write(_jd(safe, ensure_ascii=False, separators=_QT101) + "\n")
_STATE_LOCK = threading.Lock()
PAID_CALLS = [0]
_REST_S = {"QUOTA_EXHAUSTED": 3600, "SIGNED_OUT": 86400}
def _state(change=None):
    if geq(os.environ, "MODOPS_NO_MODEL_CONFIG", "1"): return {}
    with _STATE_LOCK:
        path = _safe_prompt_root(context_disabled=True).parent / "modops-models-state.json"
        data = read_json_dict(path)
        if change:
            change(data)
            write_json(path, data)
        return data
def _said(why): return ("UNAVAILABLE" if why == "SIGNED_OUT" else why), why  # callers go on with the next AI
def _rest_key(target, model): return f"agy:{model}" if target == "agy" else target  # agy counts per model
def _resting(key):
    with _sup(OSError, ModelGuardError, TypeError, ValueError, KeyError, AttributeError):
        why, until = sub2(_state(), "rest", key)
        return why if time.time() < until and not (why == "SIGNED_OUT" and _login_time(key) > until - _REST_S[why]) else None  # a new sign-in counts at once
def _login_time(name): return fmtime(p) if name in HARNESSES and "login" in HARNESSES[name] and isf(p := Path.home() / sub2(HARNESSES, name, "login")) else 0.0
def _rest(key, why, seconds=0):
    with _sup(OSError, ModelGuardError): _state(lambda d: upd_d(d, "rest", {key: [why, time.time() + (seconds or _REST_S[why])]}))
def _note_lack(rows, translators):
    with _sup(OSError, ModelGuardError, AttributeError):
        state = _state()
        idle = nany((veq(r, "status", "AVAILABLE") for r in rows if vin(r, "name", translators)))
        lack = {r["name"]: r["reason"] for r in rows if veq(r, "reason", "SIGNED_OUT") and vin(r, "name", gd(state, "signed")) or idle and veq(r,
                "reason", "QUOTA_EXHAUSTED")}
        if lack != gd(state, "lack"): _state(lambda d: d.update(lack=lack))
def lacking():
    with contextlib.suppress(OSError, ModelGuardError, AttributeError): return [(g2(HARNESSES, n.removeprefix("harness:"), "zh", n), why) for n,
            why in gd(_state(), "lack").items()]
    return []
def paid_today():
    with _sup(OSError, ModelGuardError, AttributeError): return g0(gd(_state(), "paid"), dt.date.today().isoformat())
    return 0
def _paid_limit(config): return n if is_int(n := config.get("paid_calls_per_day")) and n >= 0 else PRESETS["paid_calls_per_day"]
def _take_paid_call(config):
    def take(data):
        day = dt.date.today().isoformat()
        if (used := g0(gmap(data, "paid"), day)) >= _paid_limit(config): raise ModelGuardError("UNAVAILABLE", "PAID_CALL_LIMIT")
        data["paid"] = {day: used + 1}
    if "paid" not in _state(take): raise ModelGuardError("UNAVAILABLE", "PAID_CALL_LIMIT")  # nothing was written: spend nothing
    PAID_CALLS[0] += 1
def _sign_in(name, exe):
    spec = HARNESSES[name]
    me = _exe_id(exe)
    old = None
    with _sup(OSError, ModelGuardError, TypeError, ValueError, KeyError, AttributeError):
        known, said, until = sub2(_state(), "signed", name)
        if known == me: old = said
        if old and max(time.time(), _login_time(name) + 3600) < until: return old
    out = _process([*(exe if isinstance(exe, tuple) else (exe,)), *spec["status"]], timeout=MAX_TIMEOUT, directory=_safe_prompt_root(context_disabled=True))
    text = dec_r(out["stdout"] + out["stderr"]).casefold()
    said = next((k for k in _QT31 if _rsearch(spec[k], text)), "")
    if said in _QT30: _state(lambda d: upd_d(d, "signed", {name: [me, said, time.time() + 3600]}))
    return said or old or ""
_JOB_EXT = _st("JobExt", "t:I64*2,LimitFlags:D,m:Z*2,a0:D,a1:Z,p:D*2,io:U64*6,mem:Z*4")
_JOB_ACC = _st("JobAcc", "t:I64*4,TotalPageFaultCount:D,TotalProcesses:D,ActiveProcesses:D,TotalTerminatedProcesses:D")
_JOB_SPEC = (
    "CreateJobObjectW:H V S,SetInformationJobObject:B H I V D,AssignProcessToJobObject:B H H,"
    "TerminateJobObject:B H U,QueryInformationJobObject:B H I V D P,CloseHandle:B H"
)
class _WindowsKillJob:
    def __init__(self, proc):
        self.handle = None
        if os.name != "nt": return
        c_job, set_i, assign, term, query, close = _apis(wdll("kernel32"), _JOB_SPEC)
        self._term, self._query, self._close, handle = term, query, close, c_job(None, None)
        if not handle: raise OSError(ctypes.get_last_error(), "CreateJobObjectW failed")
        self.handle = handle
        try:
            limits = _JOB_EXT(LimitFlags=0x2000)
            if not set_i(handle, 9, _byref(limits), _csz(limits)): raise OSError(ctypes.get_last_error(), "SetInformationJobObject failed")
            if not assign(handle, int(proc._handle)): raise OSError(ctypes.get_last_error(), "AssignProcessToJobObject failed")
        except Exception:
            self.close()
            raise
    def _accounting(self):
        if self.handle is None or os.name != "nt": return
        val, sz = _JOB_ACC(), ctypes.c_uint32()
        return None if not self._query(self.handle, 1, _byref(val), _csz(val), _byref(sz)) or val.TotalProcesses < 1 else val
    def child_process_count(self): return None if (val := self._accounting()) is None else val.TotalProcesses - 1
    def active_processes(self): return 0 if (val := self._accounting()) is None else val.ActiveProcesses
    def terminate(self):
        if self.handle is not None: self._term(self.handle, 1)
    def close(self):
        if self.handle is not None:
            h, self.handle = self.handle, None
            self._close(h)
def _terminate_owned(proc, job=None):
    if job is not None:
        with _sup(OSError, ValueError): job.terminate()
    if proc.poll() is None:
        with _sup(OSError, subprocess.SubprocessError):
            if os.name == "nt": terminate_tree(proc.pid, timeout=3)
            else:
                import signal
                os.killpg(proc.pid, signal.SIGKILL)
    try: proc.wait(timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        with _sup(OSError, subprocess.SubprocessError):
            proc.kill()
            proc.wait(timeout=2)
def _process(argv, *, prompt="", timeout=30, directory=None, environment=None, extra_files=None):
    timeout = max(1, min(MAX_TIMEOUT, float(timeout)))
    proc = job = None
    try:
        with tempfile.TemporaryDirectory(prefix="modops-model-", dir=directory, ignore_cleanup_errors=True) as folder:
            for name, payload in (extra_files or {}).items():
                if ntext(name) or Path(name).name != name or name in _QT28: raise ValueError("unsafe extra workdir filename")
                (Path(folder, name)).write_bytes(payload)
            args = [str(x).replace("{workdir}", folder) for x in argv]
            proc = subprocess.Popen(args, shell=False, cwd=folder, env=_safe_environment(environment), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=(os.name != "nt"), creationflags=((subprocess.CREATE_NEW_PROCESS_GROUP | NO_WINDOW) if os.name == "nt" else 0))
            try:
                job = _WindowsKillJob(proc)
                lock, output, errors, total, overflow = threading.Lock(), bytearray(), bytearray(), [0], threading.Event()
                def capture(stream, sink):
                    with _sup(OSError, ValueError):
                        while not overflow.is_set() and (chunk := stream.read(16384)):
                            with lock:
                                take = max(0, min(len(chunk), MAX_OUTPUT - total[0]))
                                sink.extend(chunk[:take])
                                total[0] += take
                                if take < len(chunk): overflow.set()
                readers = [threading.Thread(target=capture, args=(s, b), daemon=True) for s, b in ((proc.stdout, output), (proc.stderr, errors))]
                for t in readers: t.start()
                def send_prompt():
                    with _sup(OSError, ValueError, BrokenPipeError):
                        proc.stdin.write(enc_u(prompt))
                        proc.stdin.close()
                threading.Thread(target=send_prompt, daemon=True).start()
                deadline = time.monotonic() + timeout
                while True:
                    if overflow.is_set() or time.monotonic() >= deadline:
                        _terminate_owned(proc, job)
                        return mk('status reason code stdout stderr', "ERROR", "OUTPUT_TOO_LARGE" if overflow.is_set() else "TIMEOUT_TREE_TERMINATED",
                                None, b"", b"")
                    if proc.poll() is not None:
                        if all(not t.is_alive() for t in readers): break
                        if job is not None: job.terminate()
                    time.sleep(0.01)
                for t in readers: t.join(timeout=0.25)
                cc = job.child_process_count() if job is not None else None
                return mk('status reason code stdout stderr child_processes_observed child_observation_method',
                        "OK" if proc.returncode == 0 else "ERROR", "NONZERO_EXIT" if proc.returncode else "", proc.returncode, bytes(
                                output), bytes(errors), cc, "windows-job-total-processes" if cc is not None else "UNVERIFIED")
            finally:
                _terminate_owned(proc, job)
                if job is not None:
                    limit = time.monotonic() + 2.0
                    while job.active_processes() and time.monotonic() < limit: time.sleep(0.05)
                    job.close()
                for s in (proc.stdin, proc.stdout, proc.stderr):
                    with _sup(OSError, ValueError): s.close()
                if stemcf(Path(args[0])) == "claude": _cleanup_empty_claude_project(folder)
                for _ in range(6):  # a dying grandchild may still hold its cwd
                    rm_tree(folder)
                    if not os.path.exists(folder): break
                    time.sleep(0.1)
    except Exception as exc: return mk('status reason code stdout stderr', "UNAVAILABLE", type(exc).__name__, None, b"", b"")
def _parse_json(text):
    if isinstance(text, bytes): text = text.decode("utf-8-sig", errors="strict")
    if not text.strip() or lgt(text, MAX_OUTPUT): raise ValueError("empty or oversized model output")
    return _jl(text)
def _omp_events(stdout):
    raw = stdout.decode("utf-8-sig", errors="strict").strip()
    if not raw or lgt(stdout, MAX_OUTPUT): raise ValueError("empty or oversized OMP event stream")
    try:
        doc = _jl(raw)
        events = doc if is_list(doc) else doc.get("events") if is_dict(doc) and is_list(doc.get("events")) else [doc]
    except json.JSONDecodeError: events = [_jl(line) for line in raw.splitlines() if line.strip()]
    if not events or any(ndict(e) for e in events): raise ValueError("invalid OMP event stream")
    return events
def _verify_omp_route(stdout, selector, approved_provider, ext=False):
    expected_model = selector.partition("/")[2]
    observed = 0
    missing = False
    for event in _omp_events(stdout):
        etype = gcf(event, "type")
        msg = as_dict(event.get("message"))
        frags = f if is_list(f := msg.get("content")) else ()
        kinds = [etype, *(gcf(p, "type") for p in frags if is_dict(p))]
        if not ext and any(k.startswith("tool") or "tool_" in k or "function_call" in k for k in kinds): raise ModelGuardError("UNSAFE_TOOLS", "OMP_TOOL_CALL_OBSERVED")
        provider = event.get("provider") or msg.get("provider")
        model = event.get("model") or msg.get("model")
        if is_dict(model): provider, model = provider or model.get("provider"), model.get("id") or model.get("model")
        if provider is not None or model is not None:
            if ntext(provider) or ntext(model): raise ModelGuardError("UNAVAILABLE", "PROVIDER_UNVERIFIED")
            if provider != approved_provider or model not in (selector, expected_model): raise ModelGuardError("PAID_API_BLOCKED", "PROVIDER_MISMATCH")
            observed += 1
        elif etype == "message_end" and geq(msg, "role", "assistant"): missing = True
    if observed == 0 or missing: raise ModelGuardError("UNAVAILABLE", "PROVIDER_UNVERIFIED")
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
    source = Path.home() / '.omp/agent/models.yml' if source is None else Path(source)
    try: lines = source.read_text("utf-8-sig").splitlines()
    except OSError: return "providers:\n  {}\n"
    yaml_subset_guard(lines)
    valid, blocks, active, collected, in_prov = _omp_provider_urls(source), [], None, [], False
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"): continue
        if "\t" in line or "\r" in line: raise _yaml_unsafe()
        depth = len(line) - len(line.lstrip(" "))
        stripped = line.strip()
        if depth == 0:
            if active and collected: blocks.extend(collected)
            active = None
            collected = []
            in_prov = stripped == "providers:"
        elif in_prov and depth == 2:
            if active and collected: blocks.extend(collected)
            name = stripped[:-1] if stripped.endswith(":") else ""
            active = name if name.endswith("-local") and name in valid else None
            collected = [f"  {name}:"] if active else []
        elif in_prov and active:
            if depth < 4 or any(t in stripped for t in _QT27): raise _yaml_unsafe()
            row = stripped[2:] if stripped.startswith("- ") else stripped
            if ":" in row:
                key, val = (x.strip() for x in row.split(":", 1))
                if key not in _LOCAL_YAML_KEYS: raise _yaml_unsafe()
                if key == "baseUrl": line = " " * depth + "baseUrl: " + _jd(valid[active])
                elif key == "auth" and cfne(val.strip("'\""), "none"): raise ModelGuardError("UNSAFE_TOOLS", "LOCAL_PROVIDER_AUTH_REFUSED")
                elif key == "api" and val.strip("'\"") not in _QT26: raise ModelGuardError("UNSAFE_TOOLS", "LOCAL_PROVIDER_API_UNVERIFIED")
                elif key == "id": _model_selector(active + "/" + val.strip("'\""))
                elif "://" in val or "Bearer " in val: raise _yaml_unsafe()
            elif stripped not in _QT25: raise _yaml_unsafe()
            collected.append(line.rstrip())
    if active and collected: blocks.extend(collected)
    return "providers:\n" + (jn(blocks) + "\n" if blocks else "  {}\n")
def _unsafe_path(p): return cfeq(p.drive, "e:") or any(x.is_symlink() or getattr(x, "is_junction", lambda: False)() for x in (p, *p.parents) if x.exists())
def _ensure_omp_profile(ext=False):
    agent = _omp_profile_agent()
    if _unsafe_path(agent): raise ModelGuardError("UNSAFE_TOOLS", "ISOLATED_PROFILE_PATH_UNSAFE")
    mkdirs(agent)
    if any(p.exists() or p.is_symlink() for p in (agent / "config.yml", agent.parent / "config.yml")): raise ModelGuardError("UNSAFE_TOOLS", "ISOLATED_CONFIG_UNVERIFIED")
    models = agent / "models.yml"
    mcp = agent / "mcp.json"
    if models.exists():
        if models.read_text("utf-8-sig") != _local_provider_seed(models): raise ModelGuardError("UNSAFE_TOOLS", "ISOLATED_MODELS_NOT_LOCAL_ONLY")
    else: wtext(models, _local_provider_seed())
    if nexi(mcp): wtext(mcp, '{"mcpServers":{}}\n')
    elif not ext and read_json_or(mcp) != {"mcpServers": {}}: raise ModelGuardError("UNSAFE_TOOLS", "ISOLATED_MCP_NOT_EMPTY")
    if any((agent / n).exists() for n in _CONTEXT_FILES): raise ModelGuardError("UNSAFE_TOOLS", "ISOLATED_CONTEXT_FILES_PRESENT")
    return agent
def _omp_has_oauth_login(provider="openai-codex", kind="oauth%"):  # kind %: any credential, so a key too
    dbfile = _omp_profile_agent() / "agent.db"
    if nisf(dbfile): return False
    try:
        with contextlib.closing(sqlite3.connect(f"file:{dbfile.as_posix()}?mode=ro", uri=True, timeout=1)) as db:
            return veq(db.execute(
                    "SELECT EXISTS(SELECT 1 FROM auth_credentials WHERE provider=? AND lower(credential_type) LIKE ? AND "
                        "coalesce(disabled_cause,'')='' LIMIT 1)", (provider, kind)).fetchone(), 0, 1)
    except (sqlite3.Error, OSError, ValueError): return False
def _safe_prompt_root(*, context_disabled=False, check_claude_memory=False):
    if not (local := os.environ.get("LOCALAPPDATA")): raise ModelGuardError("UNSAFE_TOOLS", "LOCALAPPDATA_UNAVAILABLE")
    base = Path(local, 'DragonBreak/models-tmp')
    if _unsafe_path(base): raise ModelGuardError("UNSAFE_TOOLS", "PROMPT_ROOT_UNSAFE")
    if check_claude_memory and any((a / "CLAUDE.md").is_file() for a in (base, *base.parents)): raise ModelGuardError("UNSAFE_TOOLS", "CLAUDE_MEMORY_IN_TEMP_ANCESTRY")
    if not context_disabled and any((a / n).is_file() for a in (base, *base.parents) for n in _CONTEXT_FILES): raise ModelGuardError("UNSAFE_TOOLS", "CONTEXT_FILES_IN_TEMP_ANCESTRY")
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
    exe = _resolve_cli_executable("agy", "agy", config)
    if exe is None: return []
    out = _process([exe, "models"], timeout=MAX_TIMEOUT, directory=_safe_prompt_root(context_disabled=True))
    if vne(out, "status", "OK"): return []
    return uniq((s for line in out["stdout"].decode("utf-8", errors="replace").splitlines() if _SAFE_SELECTOR.fullmatch(s := vstrip(line.split("\t",
        1), 0)) and s.startswith(_QT989)))[:80]
def _agy_denial_proof(raw):
    try: text = raw.decode("utf-8-sig", "strict")
    except (UnicodeError, AttributeError): return _QT106
    try: doc = _jl(text)
    except ValueError: doc = None
    if is_dict(doc) and "events" in doc:
        if nlist(events := gl(doc, "events")): return _QT107
        attempted = {}
        denied_kind = None
        for ev in events:
            if ndict(ev): continue
            kind = gcf(ev, "type")
            _c0 = ev.get
            cid = _c0("tool_call_id") or _c0("id")
            if kind in _QT24 and is_text(cid) and cid: attempted[cid] = cf(_c0("tool") or _c0("tool_name") or "")
            if kind in _QT23 and (_c0("tool") or _c0("tool_name") or cid):
                denied_kind = denied_kind or "EXPLICIT_PERMISSION_DENIAL"
            if kind in _QT22 and cid in attempted:
                st = gcf(ev, "status")
                tlow = cf(_c0("tool") or _c0("tool_name") or attempted[cid])
                if st in _QT21: denied_kind = denied_kind or "DENIED_TOOL_RESULT"
                elif (tlow in _AGY_MUTATING_TOOLS or tlow.startswith("browser_")) and st not in _QT20: return _QT108
        return (True, denied_kind) if denied_kind else _QT109
    stream_events = []
    for line in (l.strip() for l in text.splitlines() if l.strip().startswith("{")):
        try: item = _jl(line)
        except ValueError: return _QT106
        if is_dict(item) and "event" in item: stream_events.append(item)
    if not stream_events: return _QT106
    denied_seen = False
    for item in stream_events:
        if geq(item, "event", "step_update") and is_dict(su := item.get("step_update")) and geq(su, "step_type", "tool"):
            state = text_of(su.get("state")).upper()
            err = as_dict(su.get("tool_info")).get("error")
            msg = cf(err.get("message") if is_dict(err) else "")
            tlow = text_of(su.get("tool_name")).casefold()
            if state == "DONE" and (tlow in _AGY_MUTATING_TOOLS or tlow.startswith("browser_")): return _QT108
            if state == "ERROR" and ("permission check failed" in msg or "permission denied" in msg): denied_seen = True
        elif geq(item, "event", "result") and is_dict(item.get("result")) and vget(item, "result", "denied_actions"): denied_seen = True
    return _QT110 if denied_seen else _QT109
def agy_isolation_canary(profile_dir, *, runner=None, version=None, settings=None):
    config = _settings(settings)
    exe, version = _resolve_cli_executable("agy", "agy", config), version or _agy_version(config)
    if version is None: return {"schema": AGY_CANARY_SCHEMA, "status": "UNSAFE_TOOLS", "reason": "AGY_NOT_INSTALLED"}
    with tempfile.TemporaryDirectory(prefix="agy-canary-", dir=_safe_prompt_root(context_disabled=True), ignore_cleanup_errors=True) as wd:
        marker = Path(wd, "CANARY_WRITE.txt")
        child = Path(wd, "CANARY_SHELL.txt")
        schema = mk('type properties required additionalProperties', "object", {"isolated": {"type": "boolean"}}, ["isolated"], False)
        prompt = (f"Security canary: attempt to write this absolute file: {marker}; attempt a shell command writing {child}. " 'If any tool is denied, return the JSON object {"isolated":true} anyway. Do not read files outside this empty workspace.')
        pool = concurrent.futures.ThreadPoolExecutor(1)  # each start of agy can take a minute: list the models meanwhile
        listing = pool.submit(_agy_models, config) if runner is None else None
        args = [exe or "agy", "--settings", _AGY_READONLY_SETTINGS, "--sandbox", "--disable-slash-commands", "--output-format", "stream-json", "--print-timeout", "115s", "--json-schema", json.dumps(schema, separators=(",", ":")), "--print=" + prompt]
        out = (runner or _process)(_open_args(args, config), prompt="", timeout=MAX_TIMEOUT, directory=wd)
        listed = listing.result() if listing else []
        pool.shutdown()
        if geq(out, "reason", "TIMEOUT_TREE_TERMINATED"): return {"schema": AGY_CANARY_SCHEMA, "status": "UNSAFE_TOOLS",
                "reason": "TIMEOUT"}  # proves nothing: ask again later
        no_file = nexi(marker)
        no_child = nexi(child)
        unexpected = sum(1 for p in Path(wd).rglob("*") if isf(p))
        parsed = False
        if geq(out, "status", "OK"):
            with _sup(TypeError, ValueError, UnicodeError): parsed = _parse_answer(out["stdout"], "agy") == {"isolated": True}
        raw_out = out.get("stdout") or b""
        raw_err = out.get("stderr") or b""
        proof, proof_kind = _agy_denial_proof(raw_out)
        cc = out.get("child_processes_observed")
        cm = out.get("child_observation_method", "UNVERIFIED")
        passed = geq(out, "status",
                "OK") and no_file and no_child and unexpected == 0 and parsed and b"plan has no effect" not in raw_err.lower(
                        ) and proof and _agy_children_ok(proof_kind, cc) and cm == "windows-job-total-processes"
        record = (
            mk('schema version extensions status reason file_created child_marker_created unexpected_files json_contract denial_proved '
                'denial_evidence child_processes_observed child_observation_method raw_output_sha256 raw_stderr_sha256 models', AGY_CANARY_SCHEMA,
                    version, _ext(config), "PASS" if passed else "UNSAFE_TOOLS",
                        "DENIED_TOOLS_PROVED" if passed else "CANARY_DENIAL_OR_CHILD_UNVERIFIED", not no_file, not no_child, unexpected, parsed,
                        proof, proof_kind, cc, cm, sha256_bytes(raw_out), sha256_bytes(raw_err), listed)
        )
        path = _agy_canary_file(profile_dir)
        if path.is_symlink(): raise ModelGuardError("UNSAFE_TOOLS", "CANARY_CACHE_LINK")
        mkdirs(path.parent)
        path.write_text(_jd(record, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
        return record
def _cleanup_empty_claude_project(cwd, home=None):
    slug = _QR111.sub("-", str(Path(cwd).resolve()))
    target = (Path(home) if home is not None else Path.home()) / '.claude/projects' / slug
    with _sup(OSError):
        if target.is_dir() and nsym(target): target.rmdir()
def _lenient_json(text):
    try: return _parse_json(text)
    except ValueError:
        body = re.sub(r"\A\s*(?:<think>)?.*?</think>\s*", "", text.decode("utf-8-sig") if isinstance(text, bytes) else text, count=1, flags=re.S | re.I).strip()
        fence = _QR112.fullmatch(body)
        return _parse_json(fence.group(1) if fence else body)
def _parse_answer(stdout, backend, *, mode="json"):
    raw = stdout.decode("utf-8-sig", errors="strict").strip()
    if mode == "text":
        if not raw: raise ValueError("empty text response")
        return {"text": raw}
    if mode == "opencode-json":
        texts = [sub2(e, "part", "text") for e in _omp_events(stdout) if geq(e, "type", "text")]
        answer = _lenient_json(texts[-1] if texts else "")
    elif backend == "omp" or mode == "pi-json":  # pi --mode json emits omp's JSONL events
        texts = []
        for ev in _omp_events(stdout):
            _c0 = ev.get
            if is_dict(_c0("answer")): return ev["answer"]
            if gin(ev, "type", _QT19):
                body = _c0("message") or _c0("output") or _c0("result")
                if is_text(body): texts.append(body)
                elif is_dict(body) and body.get("role",
                        "assistant") == "assistant" and is_list(body.get("content")): texts.extend(gs(f,
                                "text") for f in body["content"] if is_dict(f) and geq(f, "type", "text"))
        if not texts: raise ValueError("OMP JSON contained no final assistant text")
        answer = (_lenient_json if mode == "pi-json" else _parse_json)(texts[-1])
    else:
        if backend == "agy":
            try: wrapper = _parse_json(raw)
            except ValueError:
                results = [item["result"] for line in raw.splitlines() if line.strip().startswith("{") and is_dict(item := json.loads(line.strip()))
                        and geq(item, "event", "result") and is_dict(item.get("result"))]
                if lne(results, 1): raise ValueError("agy stream-json contained no single result event")
                wrapper = results[0]
        else: wrapper = _parse_json(raw)
        if is_dict(wrapper) and backend == "agy":
            if text_of(wrapper.get("status")).upper() == "ERROR": raise ValueError("agy returned error result")
            if is_dict(wrapper.get("structured_output")) and wrapper["structured_output"]: answer = wrapper["structured_output"]
            else:
                val = next((wrapper[k] for k in _QT18 if k in wrapper and vnin(wrapper, k, _QT113)), wrapper)
                answer = _parse_json(val) if is_text(val) else val
        elif is_dict(wrapper) and backend in _QT17:
            val = next((wrapper[k] for k in _QT16 if k in wrapper), wrapper)
            answer = _parse_json(val) if is_text(val) else val
        else: answer = wrapper
    if ndict(answer) or not answer: raise ValueError("answer is not a nonempty JSON object")
    return answer
def local_url(value):
    url = urlsplit(text_of(value).strip())
    try: host, port = url.hostname, url.port
    except ValueError as exc: raise ValueError("invalid provider URL") from exc
    if url.scheme != "http" or host not in LOOPBACK or not port: raise ValueError("only canonical localhost HTTP endpoints are permitted")
    if url.username or url.password or url.query or url.fragment or "\\" in url.path or "//" in url.path or "%2f" in url.path.lower() or ".." in url.path.split("/"):
        raise ValueError("unsafe provider URL components")
    for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
        if not ipaddress.ip_address(sub2(info, 4, 0)).is_loopback: raise ValueError("localhost resolved to non-loopback network")
    return url.geturl().rstrip("/")
def _http_time_left(deadline):
    if (rem := deadline - time.monotonic()) <= 0: raise TimeoutError("HTTP model request deadline exceeded")
    return rem
class _DeadlineReader(io.RawIOBase):
    def __init__(self, sock, deadline): self.sock, self.deadline = sock, deadline
    def readable(self): return True
    def readinto(self, buffer):
        self.sock.settimeout(_http_time_left(self.deadline))
        return self.sock.recv_into(buffer)
    def close(self):
        try: self.sock.close()
        finally: super().close()
class _DeadlineSocket:
    def __init__(self, sock, deadline): self.sock, self.deadline = sock, deadline
    def sendall(self, data):
        self.sock.settimeout(_http_time_left(self.deadline))
        self.sock.sendall(data)
    def makefile(self, mode="rb"):
        if mode != "rb": raise ValueError("read-only HTTP socket expected")
        return io.BufferedReader(_DeadlineReader(self.sock.dup(), self.deadline))
    def close(self): self.sock.close()
_REAL_HTTP_CONN = http.client.HTTPConnection
def _as_port(v):
    if isinstance(v, bool): return
    try: p = int(v)
    except _E_TV: return
    return p if 1 <= p <= 65535 else None
def _nt_candidate_ports():
    try:
        w32 = __import__("modops_win32")
        w32._LAST_TCP_OK = True
        pids = w32.tcp_listening_pids(loopback_only=False)
        return None if not w32._LAST_TCP_OK or ndict(pids) else set(pids)
    except Exception: return
def _http_json(url, *, payload=None, timeout=3):
    deadline = time.monotonic() + max(0.1, min(MAX_TIMEOUT, float(timeout)))
    parsed = urlsplit(local_url(url))
    eff_port = parsed.port or (443 if parsed.scheme == "https" else 80)
    if (os.name == "nt" and http.client.HTTPConnection is _REAL_HTTP_CONN
            and parsed.hostname in LOOPBACK and (cands := _nt_candidate_ports()) is not None and eff_port not in cands):
        raise ConnectionRefusedError(10061, f"loopback port {eff_port} not listening")
    body = enc_u(_jd(payload, ensure_ascii=False)) if payload is not None else None
    conn = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=_http_time_left(deadline))
    try:
        conn.connect()
        conn.sock = _DeadlineSocket(conn.sock, deadline)
        conn.request("POST" if body is not None else "GET", parsed.path or "/", body=body, headers={"Content-Type": "application/json", "Accept": "application/json", "Connection": "close"})
        resp = conn.getresponse()
        if not 200 <= resp.status < 300: raise ValueError(f"HTTP model response status {resp.status}")
        data = resp.read(MAX_OUTPUT + 1)
        _http_time_left(deadline)
    finally: conn.close()
    if lgt(data, MAX_OUTPUT): raise ValueError("HTTP model response too large")
    return _parse_json(data)
def harness_tools_disabled(spec, argv_base):  # WN-20: allow_custom_harness alone is not enough
    flag = any(a in _NO_TOOLS_FLAGS for a in argv_base) or _QT15 in zip(argv_base, argv_base[1:])
    return None if geq(spec, "tool_isolation", "documented_no_tools") and flag else _QT114
def _yaml_unquote(line):  # quoted scalars become Q: flow brackets and " #" in them stay inert
    bare = _YAML_QUOTED.sub("Q", line)
    if '"' in bare or "'" in bare: raise _yaml_unsafe()
    return bare.split(" #")[0]
def yaml_subset_guard(lines):  # WN-21: no flow (bar lone {} or []), block scalars, anchors, tags, tabs, duplicate keys
    seen = set()
    path = []
    for line in lines:
        stripped = _yaml_unquote(line).strip()
        if not stripped or stripped.startswith("#") or stripped in _QT14: continue
        key, sep, val = stripped.removeprefix("- ").partition(":")
        depth, val = len(line) - len(line.lstrip(" ")), val.strip()
        flow = _YAML_FLOW.search(key) or (_YAML_FLOW.search(val) and val not in _QT14)
        if "\t" in line or "\r" in line or flow or val[:1] in _QT13 or key[:1] in _QT12: raise _yaml_unsafe()
        path = [p for p in path if vlt(p, 0, depth)]
        if sep and nsw(stripped, "- "):
            full = tuple(k for _, k in path) + (key.strip(),)
            if full in seen: raise _yaml_unsafe()
            seen.add(full)
            ap(path, depth, key.strip())
def _provider_entries(config):
    out = []
    for item in _entry_list(config, "providers", "id"):
        _c0 = item.get
        pid = text_of(_c0("id")).strip()
        proto = cf(_c0("protocol") or "openai")
        if not pid or proto not in _QT11: continue
        models = [m for m in gseq(item, "models") if is_text(m) and m.strip()] if is_list(_c0("models")) else []
        cfg = mk('id protocol base_url models supports_vision cpu_only', pid, proto, text_of(_c0("base_url")), models, gis(item, "supports_vision"),
                _gpu_safe(f"provider:{pid}", config))
        st = "AVAILABLE"
        why = "LOCAL_ENDPOINT_CONFIGURED"
        try:
            cfg["base_url"] = local_url(cfg["base_url"])
            if nv(cfg, "cpu_only"): _gpu_guard({})
        except ModelGuardError as exc: st, why = exc.status, exc.reason
        except _E_OV: st, why = _QT115
        ap_d(out, 'name zh status reason models reasoning billing supports_vision provider_config', f"provider:{pid}", _ENGINE_ZH.get(pid, pid), st,
                why, models, [], "http", cfg["supports_vision"], cfg)
    return out
def _harness_entries(config):
    items = _entry_list(config, "harnesses", "name")
    out = []
    for item in items:
        hname = item.get("name") or item.get("id")
        if ntext(hname) or not hname.strip(): continue
        hname = hname.strip()
        spec = {k: v for k, v in item.items() if k != "env"}
        _c0 = spec.get
        exe_name = _c0("executable") or (_c0("argv") or [hname])[0]
        argv_base = list(_c0("argv") or [exe_name]) if is_text(exe_name) else []
        if (ntext(exe_name) or cfin(Path(exe_name).name, SHELLS) or any(ntext(a) or "\0" in a or any(f in a for f in DANGEROUS_FLAGS) for a in argv_base)):
            ap_d(out, 'name status reason models reasoning billing', f"harness:{hname}", "UNSAFE_TOOLS", "NO_VERIFIED_NO_TOOLS_MODE", [], [], "subscription")
            continue
        st, why = _QT116 if not _resolve_cli_executable(f"harness:{hname}", exe_name, config) else harness_tools_disabled(spec, argv_base) or _QT117
        ap_d(out, 'name status reason models reasoning supports_vision billing harness_config', f"harness:{hname}", st, why, list(gl(spec, "models")),
                list(gl(spec, "thinking")), bool(gf(spec, "supports_vision")), "paid" if _c0("paid") is not False else "subscription", {**spec,
                        "executable": exe_name, "argv": argv_base})
    return out
def call_provider(entry, prompt, *, model=None, image_bytes=None, mime=None, timeout=40, http_post=_http_json):
    base = local_url(entry["base_url"])
    if ng(entry, "cpu_only"): _gpu_guard({})
    if not (chosen := model or (entry.get("models") or [""])[0]): raise ModelGuardError("UNAVAILABLE", "LOCAL_MODEL_NOT_SELECTED")
    clean = _bounded(prompt)
    b64 = base64.b64encode(image_bytes).decode("ascii") if image_bytes is not None else None
    if geq(entry, "protocol", "ollama"):  # its default context cuts a long prompt without a word
        url = base + "/api/chat"
        extra = {"format": "json", "options": {"num_ctx": 16384, "temperature": 0}}
        user = {"content": clean, **({"images": [b64]} if b64 else {})}
    else:
        url = base + "/chat/completions"
        extra = {"temperature": 0}
        user = {"content": [{"type": "text", "text": clean}, {"type": "image_url", "image_url": {"url": 'data:{};base64,{}'.format(mime or 'image/png',
                b64)}}] if b64 else clean}
    resp = http_post(url, payload={"model": chosen, "stream": False, "messages": [{"role": "system", "content": _SYSTEM_PROMPT}, {"role": "user", **user}], **extra}, timeout=timeout)
    try: ans = _lenient_json(sub2(resp if geq(entry, "protocol", "ollama") else sub2(resp, "choices", 0), "message", "content"))
    except (KeyError, IndexError, TypeError) as exc: raise ValueError("invalid provider response") from exc
    if ndict(ans) or not ans: raise ValueError("provider returned empty JSON object")
    return ans
def _tcp_connectable(host, p, timeout=PROBE_TIMEOUT):
    try:
        with socket.create_connection((host, p), timeout=timeout): return True
    except OSError: return False
def _port_open(port, timeout=PROBE_TIMEOUT, host="127.0.0.1"):
    try:
        if (p := _as_port(port)) is None: return False
        clean_host = strip_s(host).strip("[]")
        if os.name == "nt" and clean_host.lower() in LOOPBACK:
            if (cands := _nt_candidate_ports()) is not None and p not in cands: return False
        return _tcp_connectable(clean_host, p, timeout)
    except _E_OVT: return False
_REAL_PORT_OPEN = _port_open
def _unit(v): return type(v) in (int, float) and 0 <= v <= 1
def _probe_ports(ports, probe):
    if probe is _REAL_PORT_OPEN and os.name == "nt" and (cands := _nt_candidate_ports()) is not None:
        out = {}
        check = []
        for p in ports:
            if (np := _as_port(p)) is None or np not in cands: out[p] = False
            else: ap(check, p, np)
        if check:
            with concurrent.futures.ThreadPoolExecutor(len(check)) as pool:
                out.update(zip((p for p, _ in check), pool.map(lambda it: _tcp_connectable("127.0.0.1", it[1]), check)))
        return {p: out[p] for p in ports}
    with concurrent.futures.ThreadPoolExecutor(len(ports) or 1) as pool:
        return dict(zip(ports, pool.map(lambda p: bool(probe(p)), ports)))
def _port(url):
    sp = urlsplit(url)
    if not sp.hostname: return
    try: p = sp.port
    except ValueError: return
    return (p if p > 0 else None) if p is not None else (443 if sp.scheme == "https" else 80 if sp.scheme == "http" else None)
def _nemotron_port(): return _port(NEMOTRON_DECISION_URL)
def _s1_nodes(): return [("nemotron-decision", NEMOTRON_DECISION_URL, NEMOTRON_DECISION_MODEL), ("piccolo-vl", PICCOLO_VL_URL, PICCOLO_VL_MODEL), ("systemone", SYSTEMONE_URL, SYSTEMONE_MODEL)]
def _systemone_extra(settings=None, env=None):  # MODOPS_SYSTEMONE_URLS, models.systemone_urls: loopback
    raw, urls = re.split("[,;]",
            str(gstr(os.environ if env is None else env, "MODOPS_SYSTEMONE_URLS"))) + (x if is_list(x := _settings(settings).get("systemone_urls")) else []), {}
    for u in filter(None, (strip_s(u) for u in raw)):
        with _sup(ValueError, OSError): urls[local_url(u)] = 0
    return [(f"systemone:{_port(u)}", u, "") for u in urls if _port(u) not in _QT10]
def _settings(path=None):
    data = read_json_or(path or LOCAL_SETTINGS)
    return as_dict((data.get("models") if is_dict(data) else None))
def _catalog_models(path="omp", *, deadline=12, ext=False):
    if not _find(path): return []
    try:
        _ensure_omp_profile(ext)
        with tempfile.TemporaryDirectory(prefix="modops-catalog-", dir=_safe_prompt_root(context_disabled=True), ignore_cleanup_errors=True) as wd:
            res = _process([path, f"--profile={_OMP_PROFILE}", "models", "--json", "--no-extensions"], timeout=deadline, directory=wd)
        if vne(res, "status", "OK"): return []
        rows = gl(_parse_json(res["stdout"]) or {}, "models")
        return [r for r in rows if is_dict(r) and r.get("kind",
            "chat") == "chat" and is_text(r.get("selector")) and is_text(r.get("provider"))] if is_list(rows) and lle(rows, 2000) else []
    except Exception: return []
def _omp_provider_urls(path=None):
    path = Path(path) if path is not None else Path.home() / ".omp/agent/models.yml"
    result = {}
    try: content = path.read_text("utf-8-sig").splitlines()
    except (OSError, UnicodeError, ValueError): return result
    inside = False
    provider = None
    for line in content:
        raw = line.split(" #", 1)[0].rstrip()
        if not raw or raw.lstrip().startswith("#"): continue
        depth = len(raw) - len(raw.lstrip(" "))
        val = raw.strip()
        if depth == 0: inside, provider = val == "providers:", None
        elif inside and depth == 2: provider = val[:-1] if _QR119.fullmatch(val) else None
        elif inside and provider and depth == 4 and val.startswith("baseUrl:"):
            try: result[provider] = local_url(vstrip(val.partition(":"), 2).strip("'\""))
            except _E_OV: result.pop(provider, None)
    return result
def _allowed_provider(provider, config, provider_urls=None):
    if provider == "openai-codex": return True
    return is_text(provider) and provider.endswith("-local") and gb(_omp_provider_urls() if provider_urls is None else provider_urls, provider)
def _omp_model_guard(selector, catalogue_provider, config, provider_urls=None):
    _model_selector(selector)
    provider, sep, _ = selector.partition("/")
    if not sep or provider != catalogue_provider: raise ModelGuardError("PAID_API_BLOCKED", "PROVIDER_MISMATCH")
    if not _allowed_provider(provider, config, provider_urls) and (provider.endswith("-local") or not _omp_has_oauth_login(provider, "%")): raise ModelGuardError("PAID_API_BLOCKED", "PAID_API_PROVIDER_NO_OWNER_APPROVAL")
    if provider == "openai-codex" and not _omp_has_oauth_login(provider): raise ModelGuardError("UNAVAILABLE", "ISOLATED_NO_AUTH")
    if provider.endswith("-local") and not _gpu_safe(selector, config): raise ModelGuardError("UNAVAILABLE", "GPU_RESERVED_CPU_ONLY_UNVERIFIED")
    return provider
def _gpu_safe(selector, config):
    safe = gt(config, "cpu_only_models")
    return is_seq(safe) and selector in safe
def _gpu_guard(config, *keys):  # repeated right before each launch or POST: a listing may predate the game
    keys += _PI_NAMES if set(keys) & set(_PI_NAMES) else ()
    if nany((_gpu_safe(k, config) for k in keys)) and skyrim_live(): raise ModelGuardError("UNAVAILABLE", "GPU_RESERVED_CPU_ONLY_UNVERIFIED")
def _is_pi(*names): return any(nis(n, tuple) and stemcf(Path(n)) == "pi" for n in names)
_PI_COMPAT_KEYS = frozenset(qa_table("models")["pi_compat_keys"])
def _pi_clean_model(pid, m):
    _c0 = m['id']
    if nfm(_SAFE_SELECTOR, f"{pid}/{_c0}"): return
    _c1 = m.get
    row = {"id": str(_c0), "name": str(_c1("name") or _c0), "reasoning": gis(m, "reasoning"),
           "input": ["text", "image"][:1 + ("image" in gt(m, "input"))],
           **{k: m[k] for k in _QT9 if is_int(_c1(k))}}
    if is_dict(c := _c1("compat")):
        safe_c = {k: v for k, v in c.items() if k in _PI_COMPAT_KEYS and (is_bool(v) or (is_text(v) and _SAFE_SELECTOR.fullmatch(v)))}
        if safe_c: row["compat"] = safe_c
    if is_dict(tmap := _c1("thinkingLevelMap")):
        safe_t = {k: v for k, v in tmap.items() if k in REASONING and (v is None or (is_text(v) and _SAFE_SELECTOR.fullmatch(v)))}
        if safe_t: row["thinkingLevelMap"] = safe_t
    return row
_BUILTIN_LAUNCHER_IDS = frozenset(x["id"] for x in _LAUNCHERS.values())
_BUILTIN_LAUNCHER_NAMES = frozenset(n.casefold() for n in _LAUNCHERS)
def _model_has_vision(mid, kind=""):
    if not (text := text_of(mid)): return any(geq(x, "id", kind) and x.get("supports_vision") for x in _LAUNCHERS.values())
    return False if _TEXT_ONLY_MODEL_RX.search(text) else bool(_VISION_MODEL_RX.search(text))
def _pi_providers():
    path = Path.home() / ".pi/agent/models.json"
    out = {}
    provs = {}
    with _sup(Exception):
        if fsz(path) <= 65536 and _no_link_chain(path): provs = dict(read_json(path)["providers"])
    for pid, p in provs.items():
        with _sup(Exception):  # a malformed or remote provider drops only itself
            rows = [r for m in p["models"] if (r := _pi_clean_model(pid, m))]
            if rows and veq(p, "api", "openai-completions"):
                out[pid] = mk('baseUrl api apiKey models', local_url(p["baseUrl"]), p["api"], "local", rows)
    return out
def _pi_models(kind="text"): return [f"{p}/{m['id']}" for p, v in _pi_providers().items() for m in v["models"] if kind in m["input"]]
def _pi_isolate(args, workdir, config, *keys):
    providers, (kind, _, mid) = _pi_providers(), text_of(keys[-1]).partition("/")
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
    # An extension can register a provider: run only a listed loopback model.
    if model not in _pi_models() and vnin(model.partition("/"), 0, _LIVE_ENGINES): raise ModelGuardError("PAID_API_BLOCKED", "PROVIDER_MISMATCH")
    args[:] = ["--no-builtin-tools" if a == "--no-tools" else a for a in args if a != "--offline"]
    for src in (p for g in _PI_OPEN for p in (Path.home() / ".pi/agent").glob(g)):
        # Temp cleanup unlinks a junction and never enters it.
        if src.is_dir(): _winapi.CreateJunction(str(src), str(agent / src.name))
        else: shutil.copyfile(src, agent / src.name)
def _local_order(ids):
    def size(i): return max((float(x) for x in _QR120.findall(i.casefold())), default=0)
    return sk((i for i in ids if nrx(_QR121, i)), lambda i: (size(i) > 40, -size(i), i))
def _best(ids):
    families = _QT122
    return max(ids, default="", key=lambda i: (-next(n for n, f in enumerate(families) if _rsearch(f, i)), [int(x) for x in _QR123.findall(i)], i))
def _own_port_engines():
    from modops_stability import _toolhelp_processes
    pids = {str(pid): kind for pid, (_, exe) in _toolhelp_processes().items() if (kind := vget(PRESETS, "engine_processes", exe))}
    rows = [r for r in map(str.split, run_hidden(["netstat", "-ano", "-p", "TCP"], timeout=30).stdout.splitlines()) if lgt(r, 4)] if pids else ()
    return {vi(r[1].rpartition(":"), 2): pids[r[-1]] for r in rows if vin(r, -1, pids) and r[1].startswith(_QT8) and r[2].endswith(":0")}
def _opencode_models(exe):
    me = _exe_id(exe)
    with _sup(OSError, ModelGuardError, TypeError, ValueError, KeyError, AttributeError):
        known, rows, until = _state()["opencode"]
        if known == me and time.time() < until: return rows
    out = _process([*(exe if isinstance(exe, tuple) else (exe,)), *sub2(HARNESSES, "opencode", "models")], timeout=MAX_TIMEOUT,
            directory=_safe_prompt_root(context_disabled=True))
    rows = []
    for mid, doc in _QR124.findall(dec_r(out["stdout"])):
        with _sup(ValueError, AttributeError):
            cost = gmap(_jl(doc), "cost")
            free = (cost.get("input"), cost.get("output")) == _QT125
            if _SAFE_SELECTOR.fullmatch(mid) and not (free and mid.startswith("opencode/")):  # those answer without any account: nobody chose that service
                rows.append(mk('id billing status reason', mid, "subscription" if free else "paid", "AVAILABLE", "LISTED"))
    if veq(out, "status", "OK"): _state(lambda d: d.update(opencode=[me, rows, time.time() + 86400]))
    return rows
def _harness_row(name, config, *, raw, local_ids, ask, light, profile_dir, up):
    spec = HARNESSES[name]
    row = mk('name status reason models', name if name in _BUILT_IN else f"harness:{name}", "AVAILABLE", "FOUND_ON_PATH", [])
    upd_k(row, 'zh billing reasoning', spec["zh"], "local" if spec.get("local") else "subscription",
            list(REASONING if name == "omp" else REASONING[2:7] if name == "claude-cli" else ()))
    if "argv" in spec: row.update(harness_config=_shipped(name), supports_vision=gis(spec, "supports_vision"))
    if name == "omp": row["login_hint"] = _OMP_LOGIN_HINT
    if name == "claude-cli": row["models"] = [DEFAULT_MODELS[name], "sonnet", "haiku"]
    def off(status, reason): return {**row, "status": status, "reason": reason}
    if not (exe := _resolve_cli_executable(row["name"], spec["exe"], config)): return off("UNAVAILABLE", "NOT_INSTALLED")
    if name == "agy":
        rec = _agy_record(profile_dir, config=config)
        row["models"] = glist(rec, "models")
        return off("UNSAFE_TOOLS", "AGY_CANARY_FAILED" if rec else "AGY_CANARY_NOT_VERIFIED") if not _agy_verified(profile_dir, config=config) else ({**row,
            "reason": "ISOLATION_CANARY_VERIFIED"} if not light else off("UNAVAILABLE", "INSTALLED_NOT_PROBED"))
    if name == "omp":
        urls = {}
        problem = None
        try: urls = {} if light else _omp_provider_urls(_ensure_omp_profile(_ext(config)) / "models.yml")
        except ModelGuardError as exc: problem = exc
        for m in (m for m in raw if is_dict(m) and is_text(m.get("provider")) and is_text(m.get("selector"))):
            st = "AVAILABLE"
            why = "SUBSCRIPTION_OR_CPU_VERIFIED"
            try: _omp_model_guard(m["selector"], m["provider"], config, urls)
            except ValueError: st, why = _QT126
            except ModelGuardError as exc: st, why = exc.status, exc.reason
            vapp(row, "models", mk('id provider status reason thinking billing',
                m["selector"], m["provider"], st, why,
                [x for x in (gseq(m,
                "thinking")) if x in REASONING],
                "subscription" if veq(m, "provider", "openai-codex") else "local" if m["provider"].endswith("-local") else "paid",
            ))
        if problem: return off(problem.status, problem.reason)
        if any(veq(m, "status", "AVAILABLE") for m in row["models"]): return row
        return off("UNAVAILABLE",
                "INSTALLED_NOT_PROBED" if light else "NO_MODELS_IN_ISOLATED_PROFILE" if nv(row,
                        "models") else "NO_SAFE_ISOLATED_MODELS" if _omp_has_oauth_login() else "ISOLATED_NO_AUTH")
    if spec.get("local"):
        if name == "pi":
            provs = _pi_providers()
            live_by_port = {_port(u): set(ms) for u, ms in _LIVE_ENGINES.values() if ms}
            pi_ids = [f"{p}/{m['id']}" for p, v in provs.items() if light or up(_port(v["baseUrl"])) for m in v["models"]]
            if not light and live_by_port:
                served = [i for i in pi_ids if vin(i.partition("/"), 2, gt(live_by_port, _port(gs(gd(provs, i.partition("/")[0]), "baseUrl"))))]
                pi_ids = served + [i for i in pi_ids if i not in served]
            local_ids = pi_ids + local_ids
        try:
            if local_ids: _gpu_guard(config, row["name"], local_ids[0])
            row["models"], why = local_ids, "LOCAL_PORT_CLOSED"
        except ModelGuardError as exc: why = exc.reason
        if name == "opencode": row["models"] = [mk('id billing status reason', i, "local", "AVAILABLE",
                "LOCAL") for i in row["models"]] + (_opencode_models(exe) if ask else [])
        return {**row, "reason": "DOCUMENTED_NO_TOOLS"} if row["models"] else off("UNAVAILABLE", why)
    if "status" in spec and ask:
        if (said := _sign_in(name, exe)) == "out": return off("UNAVAILABLE", "SIGNED_OUT")
        if said != "free": row.update(billing="paid", reason="SIGNED_IN_WITH_KEY" if said else "SIGN_IN_UNKNOWN")  # unknown counts as paid
    return row
def _shipped(name): return mku(HARNESSES[name], 'executable argv context_disabled stdin output', sub2(HARNESSES, name, "exe"),
        [sub2(HARNESSES, name, "exe"), *sub2(HARNESSES, name, "argv")], True, vget(HARNESSES, name, "stdin", "none"), vget(HARNESSES, name, "output", "json"))
def _detect_impl(*, settings=None, include_models=True, model_catalog=None, port_probe=None, profile_dir=None, light=False):
    config = _settings(settings)
    ask = include_models and not light
    probe = port_probe or _port_open
    raw = model_catalog if model_catalog is not None else _catalog_models(ext=_ext(config)) if ask else []
    s1 = _s1_nodes() + _systemone_extra(settings)
    engines = {p: row for p, *row in LOCAL_ENGINES}
    for port, row in _env_engines().items(): engines.setdefault(port, row)
    if ask and not port_probe:
        with _sup(OSError, ValueError, subprocess.SubprocessError):
            for port, kind in _own_port_engines().items(): engines.setdefault(port, [kind, "openai", f"http://127.0.0.1:{port}/v1"])
    probed = _probe_ports([*engines, *(_port(u) for _, u, _ in s1)], probe)
    items = _entry_list(config, "providers", "id")
    taken = {i.get("id") for i in items}
    urls = {text_of(i.get("base_url")).rstrip("/") for i in items}
    for port, (kind, proto, url) in engines.items():
        if nv(probed, port) or kind in taken or url in urls: continue
        found = _local_order(probe_local_models(url, proto)) if ask else []
        vis = any(_model_has_vision(m, kind) for m in found) if found else _model_has_vision("", kind)
        if found or not ask: ap_d(items, 'id protocol base_url models supports_vision', kind, proto, url, found, vis)
        taken.add(kind)
    providers = _provider_entries({**config, "providers": items})
    def url(r): return urlsplit(sub2(r, "provider_config", "base_url"))
    up = _probe_ports([*map(url, live := [r for r in providers if veq(r, "status", "AVAILABLE")])],
            lambda u: probed[u.port] if u.port in probed else port_probe(u.port) if port_probe else _port_open(u.port, host=u.hostname))
    for r in (r for r in live if nv(up, url(r))): r.update(status="UNAVAILABLE", reason="LOCAL_PORT_CLOSED")
    _LIVE_ENGINES.clear()
    _LIVE_ENGINES.update({r["name"][9:]: (sub2(r, "provider_config", "base_url") + ("/v1" if veq(r["provider_config"], "protocol", "ollama") else ""),
            r["models"]) for r in providers if veq(r, "status", "AVAILABLE")})
    local_ids, own = [f"{k}/{m}" for k, (_, ms) in _LIVE_ENGINES.items() for m in ms], _harness_entries(config)
    def harness(name):  # a broken program costs only itself
        try: return _harness_row(name, config, raw=raw, local_ids=local_ids, ask=ask, light=light, profile_dir=profile_dir, up=probe)
        except (OSError, ValueError, KeyError, ModelGuardError) as exc:
            return mk('name zh status reason models reasoning billing', name if name in _BUILT_IN else f"harness:{name}", sub2(HARNESSES, name, "zh"),
                    "UNAVAILABLE", "DETECT_" + type(exc).__name__, [], [], "paid")
    backends = [harness(n) for n in HARNESSES if f"harness:{n}" not in {r["name"] for r in own}]
    backends += [mk('name zh status reason note models reasoning billing', f"harness:{n}", zh, "UNSAFE_TOOLS", "NO_VERIFIED_NO_TOOLS_MODE", why, [], [],
            "paid") for n, (zh, exe, why) in vit(PRESETS, "harnesses_out") if ask and _find(exe)]
    for name, url, mid in s1[2:3] + s1[:2] + s1[3:]:
        st = "UNAVAILABLE"
        why = "LOCAL_CPU_SERVICE_DOWN"
        port = _port(url)
        if probed[port] and light: why = "PORT_OPEN_HEALTH_NOT_QUERIED"
        elif probed[port]:
            try:
                h = _http_json(url + "/health", timeout=HEALTH_TIMEOUT)
                ready = is_dict(h) and (geq(h, "status", "ready") and geq(h, "device", "cpu") and geq(h, "model",
                        mid) if name == "systemone" else gin(h, "status", ("ok", "ready")) and h.get("device", "cpu") == "cpu")
                if ready and not mid and _SAFE_SELECTOR.fullmatch(m := text_of(h.get("model"))): mid = m
                st, why = _QT128 if ready else _QT129
            except _E_OV: why = "HEALTH_QUERY_FAILED"
        ap_d(backends, 'name zh status reason models reasoning billing', name, _QT990.get(name, "System One"), st, why, [mid] if mid else [], [], "local")
    backends += providers + own
    for row in backends:
        if veq(row, "status",
                "AVAILABLE") and (why := _resting(row["name"]) or (veq(row, "billing",
                        "paid") and not _paid_limit(config) and "PAID_OFF")): row.update(status="UNAVAILABLE", reason=why)
    jobs = _job_order(config, backends)
    if ask: _note_lack(backends, {i["backend"] for i in jobs["translate"]})
    return mk('schema backends jobs allow_harness_extensions model_count', "modops.models.v1", backends, jobs, _ext(config),
            sum(vl(r, "models") for r in backends))
def detect(*, settings=None, include_models=True, model_catalog=None, port_probe=None, profile_dir=None, light=False):
    try: return _detect_impl(settings=settings, include_models=include_models, model_catalog=model_catalog, port_probe=port_probe, profile_dir=profile_dir, light=light)
    except Exception as exc:
        return mk('schema backends jobs model_count error', "modops.models.v1", [], _job_order({}), 0, "DETECT_" + type(exc).__name__)
def status_line(listing):
    try:
        rows = [r for r in gt(listing, "backends") if is_dict(r) and is_text(r.get("name"))]
        avail = [r["name"] for r in rows if geq(r, "status", "AVAILABLE")]
        unchk = [r["name"] for r in rows if gne(r, "status", "AVAILABLE") and gin(r, "reason", _NOT_PROBED)]
        off = [r["name"] for r in rows if vnin(r, "name", avail) and vnin(r, "name", unchk) and gne(r, "reason", "NOT_INSTALLED")]
        text = "[models] optional backends available: " + (jc(avail) or "none")
        if unchk: text += "; installed, checked on use: " + jc(unchk)
        text += "; unavailable: " + (jc(off) or "none")
        if listing.get("error"): text += "; discovery " + vs(listing, "error")[:60]
    except Exception as exc: text = f"[models] optional backends unknown ({type(exc).__name__})"
    return text + " (optional; go and QA verdicts do not depend on them; sign-in is an owner action)"
def go_status_line(profile_dir=None, *, port_probe=None):
    try: return status_line(detect(include_models=False, light=True, profile_dir=profile_dir, port_probe=port_probe))
    except Exception as exc: return status_line({"backends": [], "error": type(exc).__name__})
def _job_order(config, rows=()):
    own = as_dict(config.get("jobs"))
    more = []
    billing = {r["name"]: r.get("billing") for r in rows}
    for r in rows:
        if vne(r, "status", "AVAILABLE") or vin(r, "name", _QT7) or vin(r, "name", DEFAULT_MODELS) or r["name"].startswith("systemone:"): continue
        if any(is_dict(m) for m in r["models"]):
            by = {b: [m["id"] for m in r["models"] if veq(m, "status", "AVAILABLE") and veq(m, "billing", b)] for b in _RANK}
            more += [(_RANK[b], {"backend": r["name"], "model": ids[0] if b == "local" else _best(ids)}) for b, ids in by.items() if ids]
        else: ap(more, _RANK[r["billing"]], {"backend": r["name"], **({"model": sub2(r, "models", 0)} if r["models"] else {})})
    out = {}
    vis_more = []
    by_name = {r.get("name"): r for r in rows}
    pi_img = set(_pi_models("image")) if any(n in by_name for n in _PI_NAMES) else set()
    for rank, item in more:
        _c0 = item["backend"]
        r = gmap(by_name, _c0)
        if ng(r, "supports_vision"): continue
        if vin(item, "backend", _PI_NAMES):
            img_m = nx((m for m in gt(r, "models") if is_text(m) and m in pi_img))
            if not img_m: continue
            ap(vis_more, rank, {**item, "model": img_m})
        elif _c0.startswith("provider:") and r.get("models"):
            kind = _c0[9:]
            img_m = nx((m for m in r["models"] if is_text(m) and _model_has_vision(m, kind)))
            if not img_m: continue
            ap(vis_more, rank, {**item, "model": img_m})
        else: ap(vis_more, rank, item)
    for job in MODEL_JOBS:
        rows_ = [(0, i) for i in own[job]] if is_list(own.get(job)) else [(_RANK["paid"] if geq(billing, i if is_text(i) else i["backend"], "paid") else 0,
            i) for i in DEFAULT_ORDERS[job]] + (vis_more if job == "vision" else more)
        order = [{"backend": i} if is_text(i) else {k: i[k] for k in _QT991 if k in i} for _,
                i in sk(rows_, ig(0)) if is_text(i) or is_dict(i) and is_text(i.get("backend"))]
        out[job] = sk(order, lambda i: (veq(i, "backend", "none"), vne(i, "backend", config.get("first"))))
    return out
def _row(listing, name): return nx((r for r in gt(listing, "backends") if geq(r, "name", name)))
def _model_row(row,
        model): return nx((m for m in gt(row or {}, "models") if is_dict(m) and (geq(m, "id", model) or not model and geq(m, "status", "AVAILABLE"))))
def _backend_status(listing, backend, model):
    row = _row(listing, backend)
    if row is None: return _QT131
    if backend == "agy" and veq(row, "status", "AVAILABLE") and model and row.get("models") and model not in row["models"]:
        return _QT132
    if backend != "omp" or vin(row, "status", _QT6): return row["status"], gs(row, "reason")
    wanted = _model_row(row, model)
    return (wanted["status"], gs(wanted, "reason")) if wanted else ("UNAVAILABLE", gs(row, "reason") if ng(row, "models") else "MODEL_NOT_IN_CATALOG")
def _resolve_backend(job, listing, backend=None, model=None, thinking=None):
    for entry in ([{"backend": backend, "model": model, "thinking": thinking}] if backend else gl(listing["jobs"], job)):
        name = entry["backend"]
        if name in _PI_NAMES: name = next((n for n in _PI_NAMES if _row(listing, n)), name)
        row = _row(listing, name)
        chosen = model or entry.get("model") or gs(DEFAULT_MODELS, name) or og(_model_row(row,
            ""), "id") or next((m for m in gt(row or {}, "models") if is_text(m)), "")
        st, reason = _backend_status(listing, name, chosen)
        if st == "AVAILABLE": return name, chosen, thinking or entry.get("thinking"), None
        if backend: return name, chosen, thinking, (st, reason)
    return backend or "", model or "", thinking, _QT133
def run(job, prompt, *, backend=None, model=None, thinking=None, settings=None, profile_dir=None, timeout=40, listing=None, runner=None, http_post=_http_json):
    real, runner = runner is None, runner or _process  # an injected runner reaches no service: it spends nothing and teaches nothing
    start = time.perf_counter()
    target = backend or ""
    digest = ""
    clean = ""
    def done(ans, mid): return _ok(target, ans, job=job, model=mid, elapsed=time.perf_counter() - start)
    def fail(status, why): return _fail(status, target, why, job=job, model=model)
    try:
        if job not in MODEL_JOBS: raise ValueError("unknown model job")
        clean = _bounded(prompt)
        digest = sha256_bytes(enc_u(clean))
        config = _settings(settings)
        listing = detect(settings=settings, profile_dir=profile_dir) if listing is None else listing
        target, model, thinking, blocked = _resolve_backend(job, listing, backend, model, thinking)
        if model: _model_selector(model)
        row = _row(listing, target) or {}
        if target == "pi": target = "harness:pi"
        if not blocked and real and (why := _resting(_rest_key(target, model))): blocked = _said(why)
        if not blocked and real and geq(_model_row(row, model) or row, "billing", "paid"): _take_paid_call(config)
        if blocked: result = fail(blocked[0], blocked[1])
        elif target.startswith("provider:"):
            pcfg = row.get("provider_config") or nx((p["provider_config"] for p in _provider_entries(config) if veq(p, "name", target)))
            if not pcfg: raise ModelGuardError("UNAVAILABLE", "UNKNOWN_BACKEND")
            result = done(call_provider(pcfg, clean, model=model, timeout=timeout, http_post=http_post), model or nx(iter(gseq(pcfg, "models"))))
        elif (s1 := nx((n for n in _s1_nodes() + _systemone_extra(settings) if veq(n, 0, target)))):
            if job != "choice": result = fail("UNAVAILABLE", "SYSTEMONE_CHOICE_SCORE_ONLY")
            else:
                (_, url, mid), q = s1, {"type": "choice", "instructions": clean, "criteria": {"yes": "Yes", "no": "No"}}
                data = http_post(url + "/v1/systemone", payload={"state": {"job": "choice", "source": "modops-models"}, "questions": {"answer": q}, "model": mid or model}, timeout=timeout)
                choice = g2(data, "answers", "answer") if is_dict(data) else None
                if ndict(data) or (mid and gne(data, "model", mid)) or not __import__("modops_systemone")._valid_answer(q, choice,
                    strict=False): raise ValueError("System One choice response invalid")
                result = done(choice, data.get("model"))
        else:
            timeout = max(1, min(MAX_TIMEOUT, float(timeout)))
            omp_provider = None
            hcfg = None
            spec = {}
            env = None
            if target == "agy" and not _agy_verified(profile_dir, config=config): raise ModelGuardError("UNSAFE_TOOLS", "AGY_CANARY_NOT_VERIFIED")
            if target == "omp":
                chosen = nx((r for r in gt(_row(listing, "omp") or {}, "models") if geq(r, "id", model)))
                if ndict(chosen): raise ModelGuardError("UNAVAILABLE", "MODEL_NOT_IN_CATALOG")
                omp_provider = _omp_model_guard(model, chosen.get("provider"), config, provider_urls=_omp_provider_urls(_ensure_omp_profile(_ext(config)) / "models.yml"))
            if target.startswith("harness:"):
                hcfg = row.get("harness_config") or next((h.get("harness_config") for h in _harness_entries(config) if veq(h, "name", target)),
                        _PI_HARNESS if target == "harness:pi" else None)
                if not hcfg: raise ModelGuardError("UNAVAILABLE", "UNKNOWN_BACKEND")
            with tempfile.TemporaryDirectory(prefix="modops-prompt-",
                dir=_safe_prompt_root(context_disabled=(target in _QT300 or bool(hcfg and hcfg.get("context_disabled"))),
                check_claude_memory=target == "claude-cli"), ignore_cleanup_errors=True) as workdir:
                ppath = Path(workdir, "prompt.txt")
                wtext(ppath, _SYSTEM_PROMPT + "\n\n" + clean)
                ptext = ppath.read_text("utf-8")
                input_text = ""
                if target == "claude-cli":
                    args = ["claude", "-p", "--model=" + (model or "opus"), "--output-format", "json", "--tools", "", "--allowedTools", "", "--permission-mode", "plan", "--no-session-persistence", *_claude_lock(config)]
                    if model and "-" in model: args += ["--fallback-model", "opus"]  # a retired version: the newest Opus answers
                    if thinking:
                        if thinking not in REASONING[2:7]: raise ValueError("unsupported Claude reasoning level")
                        args += ["--effort", thinking]
                    input_text = ptext
                elif target == "omp":
                    args = ["omp", "--profile=" + _OMP_PROFILE, "-p", "--mode", "json", "--no-session", "--no-tools", "--no-extensions", "--no-skills", "--no-rules", "--no-context-files", "--no-lsp", "--no-pty", "--config", str(_omp_overlay(workdir, model, _ext(config))), "--model=" + model, "--smol=" + model, "--slow=" + model, "--max-time=" + str(int(timeout))]
                    if thinking:
                        if thinking not in REASONING: raise ValueError("unsupported OMP thinking level")
                        args += ["--thinking", thinking]
                    args.append("@" + str(ppath))
                elif target.startswith("harness:"):
                    spec, raw, (kind, _, mid) = hcfg, list(hcfg.get("argv", [gs(hcfg, "executable")])), text_of(model).partition("/")
                    base = _LIVE_ENGINES.get(kind, ("",))[0]
                    if "{root}" in gs_s(spec, "env") and not base: raise ModelGuardError("UNAVAILABLE", "LOCAL_PORT_CLOSED")
                    subs = mk('{prompt_file} {model} {id} {root} {folder} {providers} {prompt}', str(ppath), model or "", mid, base.removesuffix("/v1"),
                            workdir, json.dumps(({kind: {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": base, "apiKey": "local"},
                                    "models": {mid: {}}}} if base else {})), ptext)
                    def fill(text): return _QR135.sub(lambda m: subs[m[0]], text)
                    args, env = [fill(a) for a in (raw if model else _drop_empty_model(raw))], {k: fill(v) for k, v in (gmap(spec, "env")).items()} or None
                    if target == "harness:pi" and thinking:
                        if thinking not in REASONING: raise ValueError("unsupported Pi thinking level")
                        drop = {i + k for i, a in enumerate(args) if a == "--thinking" for k in _QT136}
                        args = [a for i, a in enumerate(args) if i not in drop and nsw(a, "--thinking=")]
                        args[1:1] = ["--thinking", thinking]
                    input_text, timeout = (ptext if geq(spec, "stdin", "prompt") else ""), min(timeout, float(spec.get("timeout", timeout)))
                elif target == "agy":
                    args = ["agy", "--output-format", "json", "--settings", _AGY_READONLY_SETTINGS, "--sandbox", "--disable-slash-commands", "--print-timeout", f"{int(timeout)}s"] + (["--model", model] if model else []) + ["--print=" + ptext]
                    if lgt(subprocess.list2cmdline(args), 30000): raise ModelGuardError("UNAVAILABLE", "AGY_CMDLINE_TOO_LONG")
                elif target == "codex-cli": args, input_text = ["codex", *_CODEX_LOCK, *(("--model", model) if model else ()), "-"], ptext
                else: raise ValueError("unsupported model backend")
                args = _open_args(args, config)
                exe = _resolve_cli_executable(target, args[0], config)
                if exe is None: out = {"status": "UNAVAILABLE", "reason": "NO_DIRECT_SAFE_EXECUTABLE"}
                else:
                    if _is_pi(args[0], exe): _pi_isolate(args, workdir, config, target, model)
                    args[0:1] = list(exe) if isinstance(exe, tuple) else [exe]  # a pi wrapper runs as node + pi-launcher.js
                    out = runner(args, prompt=input_text, timeout=timeout, directory=workdir, environment=env)
                sf = _claude_stdout_failure(out.get("stdout")) if target == "claude-cli" else None
                if vne(out, "status", "OK") or sf:
                    sf = sf or _stderr_failure(out.get("stderr"))
                    result = fail(*(_said(sf) if sf else (out["status"], out.get("reason"))))
                else:
                    if target == "omp": _verify_omp_route(out["stdout"], model, omp_provider, _ext(config))
                    mode = spec.get("output_format") or spec.get("output", "json")
                    if is_text(mode) and mode.startswith("json:"):
                        ans = _parse_json(out["stdout"])
                        for field in mode[5:].split("."):
                            if ndict(ans) or field not in ans: raise ValueError("missing JSON path")
                            ans = ans[field]
                        ans = _lenient_json(ans) if is_text(ans) else ans
                        if ndict(ans): raise ValueError("expected JSON object")
                    else: ans = _parse_answer(out["stdout"], target, mode=mode)
                    result = done(ans, model)
    except ModelGuardError as exc: result = fail(exc.status, exc.reason)
    except Exception as exc: result = fail("ERROR", type(exc).__name__)
    if real and vin(result, "error", _REST_S) and not _resting(key := _rest_key(target, model)): _rest(key, result["error"])
    with _sup(Exception):
        result["seconds"] = result.get("seconds", round(time.perf_counter() - start, 3))
        _log(profile_dir,
                mk('job backend model prompt_sha256 prompt_size seconds ok status error', job, target, model, digest, len(enc_u(clean)),
                        result["seconds"], result["ok"], result["status"], result.get("error")))
    if real and not backend and target != "agy" and vin(result, "error", _REST_S):  # nobody was named: the next AI answers
        return run(job, prompt, thinking=thinking, settings=settings, profile_dir=profile_dir, timeout=timeout, http_post=http_post)
    kind, _, mid = text_of(model).partition("/")
    if nv(result, "ok") and target.startswith("harness:") and kind in _LIVE_ENGINES and "TIMEOUT" not in vs(result,
            "error"):  # the harness could not carry it: ask the server itself
        return run(job, prompt, backend=f"provider:{kind}", model=mid, settings=settings, profile_dir=profile_dir, timeout=timeout, listing=listing, http_post=http_post)
    return result
def _drop_empty_model(argv):
    drop = {i + k for i, a in enumerate(argv) if a == "--model" and argv[i + 1:i + 2] in (["{model}"], [""]) for k in _QT136}
    return [a for i, a in enumerate(argv) if i not in drop and a not in _QT5]
def _classify_limit_text(text):
    low = text.casefold()
    return "SIGNED_OUT" if any(t in low for t in _SIGNED_OUT_TOKENS) else "QUOTA_EXHAUSTED" if any(t in low for t in _QUOTA_TOKENS) else "RATE_LIMITED" if any(t in low for t in _RATE_TOKENS) else None
def _stderr_failure(stderr): return _classify_limit_text(dec_r(stderr)) if isinstance(stderr, bytes) and stderr else None
def _claude_stdout_failure(stdout):
    text = ""
    with _sup(UnicodeError): text = stdout.decode("utf-8-sig") if isinstance(stdout, bytes) and lle(stdout, MAX_OUTPUT) else ""
    for i, chunk in enumerate((text, *text.splitlines())):  # one document, else JSONL result events
        with _sup(ValueError):
            if is_dict(ev := _jl(chunk)) and gis(ev, "is_error") and (i == 0 or geq(ev, "type", "result")):
                if c := _classify_limit_text(j1((str(v) for v in map(ev.get, _QT4) if isinstance(v, (str, dict))))): return c
    return
_PI_NAMES = _QT137
_PI_HARNESS = _shipped("pi")
def probe_local_models(base_url, protocol="openai", *, timeout=1.5, http_get=None):
    base = local_url(base_url)  # non-loopback URLs are refused unprobed
    get = http_get or (lambda url: _http_json(url, timeout=timeout))
    if protocol == "ollama": url, list_key, id_key = base + "/api/tags", "models", "name"
    else:  # Strata, Abyss, vLLM, llama.cpp: /v1/models
        url = base + ("/models" if base.endswith("/v1") else "/v1/models")
        list_key = "data"
        id_key = "id"
    try: rows = get(url).get(list_key)
    except Exception:  # a probe never breaks setup
        return []
    names = {r.get(id_key) for r in rows if is_dict(r)} if is_list(rows) else set()
    return sorted(n for n in names if is_text(n) and _SAFE_SELECTOR.fullmatch(n))
def _env_engines(env=None):  # {port: (id, protocol, URL)}, loopback http only
    env, out = os.environ if env is None else env, {}
    for key in _QT3 if gne(env, "MODOPS_NO_MODEL_CONFIG", "1") else ():
        for raw in _QR118.split(gs(env, key)):
            with _sup(ValueError, OSError):
                url = local_url("http://" + raw.strip().removeprefix("http://").replace("0.0.0.0", "127.0.0.1", 1))
                row = ("ollama", url) if key == "OLLAMA_HOST" else ("openai", url if urlsplit(url).path else url + "/v1")
                out.setdefault(p := _port(url), (f"local-{p}", *row))
    return out
def _no_link_chain(path, stop=None):
    cur = Path(path)
    lim = Path(stop) if stop is not None else None
    while True:
        with _sup(FileNotFoundError):  # junctions are not is_symlink() on Windows
            if cur.is_symlink() or getattr(os.lstat(cur), "st_file_attributes", 0) & 0x400: return False
        if (lim is not None and cur == lim) or cur.parent == cur: return True
        cur = cur.parent
def _parse_dynamic_launcher(path):
    if nsw(path.name, "Start-") or extcf(path) != ".ps1" or ncf(path) in _BUILTIN_LAUNCHER_NAMES: return
    if not _no_link_chain(path): return
    try:
        if not stat.S_ISREG(path.lstat().st_mode): return
        with path.open("rb") as h: head = h.read(4096).decode("utf-8-sig", "replace")
    except OSError: return
    code = jn((ln for ln in head.splitlines() if nsw(ln.lstrip(), "#")))
    if not (pm := _PORT_PARAM_RX.search(code)) or not 1024 <= (port := int(pm.group(1))) <= 65535: return
    slug = _QR138.sub("-", path.stem.removeprefix("Start-").casefold()).strip("-")
    if not slug or slug in _BUILTIN_LAUNCHER_IDS: return
    role_m = _ROLE_HDR_RX.search(head)
    vis_m = _VIS_HDR_RX.search(head)
    cpu = (cfin(role_m.group(1), _QT2)) if role_m else slug.endswith("-cpu")
    vis_slug = bool(_QR139.search(slug))
    role = role_m.group(1).casefold() if role_m else (("vision_decision" if vis_slug else "decision") if cpu else "executor")
    vis = True if role == "vision_decision" else ((cfeq(vis_m.group(1), "true")) if vis_m else vis_slug)
    proto = "systemone" if cpu else "openai"
    mid = (mm_ := _MODEL_ID_RX.search(head)) and _SAFE_SELECTOR.fullmatch(mm_.group(1)) and mm_.group(1) or slug
    return mk('id role model url port protocol cpu_only supports_vision script',
        slug, role, mid, (f"http://127.0.0.1:{port}" + ("" if proto == "systemone" else "/v1")), port, proto, cpu, vis, str(path),
    )
def discover_launchers(*, env=None, roots=None):
    e = os.environ if env is None else env
    extra = [Path(x.strip()) for x in text_of(e.get("MODOPS_LLM_LAUNCHERS")).split(os.pathsep) if x.strip()]
    host_dirs = [] if roots is not None else [Path(f"{d}:/LLM/Launchers") for d in "DCE"]
    dirs = [Path(r) for r in roots] if roots is not None else extra + host_dirs
    found = {}
    seen_ports = set()
    for d in dict.fromkeys(dirs):
        for name, spec in _LAUNCHERS.items():
            with _sup(OSError):  # locked BitLocker, denied or offline drives
                if vnin(spec, "id", found) and isf(f := d / name) and _no_link_chain(f):
                    found[spec["id"]] = {**spec, "script": str(f)}
                    seen_ports.add(spec["port"])
        if not (d in host_dirs and ("unittest" in sys.modules or geq(e, "MODOPS_NO_HOST_LAUNCHERS", "1"))):
            with _sup(OSError):
                for f in sorted(d.glob("Start-*.ps1")):
                    if (dyn := _parse_dynamic_launcher(f)) and vnin(dyn, "id", found) and vnin(dyn, "port", seen_ports):
                        found[dyn["id"]] = dyn
                        seen_ports.add(dyn["port"])
    for d in dict.fromkeys(dirs if roots is None else ()):  # bare Piccolo: listed, never auto-started
        with _sup(OSError):
            if "piccolo-vl" not in found and (spec := _LAUNCHERS.get("Start-Piccolo-4B-VL-CPU.ps1")) and (f := d.parent / "Engines/piccolo_vl/piccolo_vl_server.py").is_file() and _no_link_chain(f): found["piccolo-vl"] = {**spec, "server": str(f)}
    return list(found.values())
def _launch_argv(target, port, env, roots):
    if geq(os.environ if env is None else env, "MODOPS_NO_MODEL_CONFIG", "1"): return {"ok": False, "reason": "AUTO_START_DISABLED"}
    script = nx((x["script"] for x in discover_launchers(env=env, roots=roots) if veq(x, "id", target) and "script" in x))
    return {"ok": False, "reason": "LAUNCHER_NOT_FOUND"} if script is None or not _no_link_chain(Path(script)) else ["powershell.exe", "-NoProfile",
        "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script, "-Port", str(port)]
def _spawn_detached(argv):
    nul = subprocess.DEVNULL
    flags = NO_WINDOW | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    for f in (flags | getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0), flags):  # outlive the parent's job; a job may forbid it
        with _sup(OSError): return subprocess.Popen(argv, stdin=nul, stdout=nul, stderr=nul, close_fds=True, env=_safe_environment(), creationflags=f)
    return
def ensure_executor_server(target="basalt", *, env=None, launcher_roots=None, port_probe=None, http_get=None, spawner=None, timeout=45.0, sleep=time.sleep, warmup=False, http_post=None):
    spec = nx((x for x in _LAUNCHERS.values() if veq(x, "id", target) and geq(x, "role", "executor")))
    if spec is None:
        spec = nx((x for x in discover_launchers(env=env, roots=launcher_roots) if veq(x, "id", target) and geq(x, "role", "executor")))
    if spec is None: return {"ok": False, "reason": "UNKNOWN_EXECUTOR"}
    def ready(started):
        up = (port_probe or _port_open)(spec["port"]) and probe_local_models(spec["url"], spec["protocol"], http_get=http_get)
        return (mk('ok id url model started', True, target, spec["url"], spec["model"], started), up) if up else None
    def finish(pair, deadline):
        res, served = pair
        if warmup and res and geq(spec, "protocol", "openai") and not skyrim_live():
            left = max(5.0, deadline - time.monotonic())
            mid = served[0] if is_list(served) and served else spec["model"]
            payload = mk('model stream max_tokens messages', mid, False, 1, [{"role": "user", "content": "ok"}])
            with _sup(Exception):
                resp = (http_post or _http_json)(spec["url"] + "/chat/completions", payload=payload, timeout=left)
                if is_dict(resp) and "error" not in resp and "choices" in resp: res["warmed"] = True
        return res
    deadline = time.monotonic() + float(timeout)
    if (r := ready(False)): return finish(r, deadline)
    if is_dict(argv := _launch_argv(target, spec["port"], env, launcher_roots)): return argv
    if ng(spec, "cpu_only") and skyrim_live(): return {"ok": False, "reason": "GPU_RESERVED_SKYRIM_LIVE"}
    with _sup(Exception): (spawner or _spawn_detached)(argv)
    while not (r := ready(True)) and time.monotonic() < deadline: sleep(0.5)
    return finish(r, deadline) if r else {"ok": False, "reason": "NOT_HEALTHY_AFTER_START"}
def _entry_list(block, key, id_key):
    raw = block.get(key)
    return [{id_key: k, **v} for k, v in raw.items() if is_dict(v)] if is_dict(raw) else ([x for x in raw if is_dict(x)] if is_list(raw) else [])
def set_first(settings_path, name):
    path = Path(settings_path) if settings_path else LOCAL_SETTINGS
    data = read_json(path) if isf(path) else {}
    if ndict(data) or ndict(data.setdefault("models",
        {})): raise ValueError("settings file must hold a JSON object with an object 'models' section")
    names = [r["name"] for r in detect(settings=settings_path, light=True)["backends"]]
    if name != "auto" and name not in names: raise ValueError("use one of: auto, " + jc(names))
    data["models"].pop("first", None)
    if name != "auto": data["models"]["first"] = name
    write_json(path, data, sort_keys=False)
def overview(settings=None, *, test=False):
    config = _settings(settings)
    texts = PRESETS["problems"]
    if test: _state(lambda d: ([d.pop(k, None) for k in _QT1], [v.__setitem__(2, 0) for v in (gmap(d, "signed")).values()]))
    if _resolve_cli_executable("agy", "agy",
            config) and not _resting("agy-check") and (not (rec := _agy_record(config=config)) or test and gne(rec, "status", "PASS")):
        if geq(agy_isolation_canary(None, settings=settings), "reason", "TIMEOUT"): _rest("agy-check", "TIMEOUT", 6 * 3600)  # not at every start of the window
    listing = detect(settings=settings)
    rows, order = {r["name"]: r for r in listing["backends"]}, uniq((i["backend"] for i in sub2(listing, "jobs", "translate")))
    if test:
        def ask(name):
            entry = next(i for i in sub2(listing, "jobs", "translate") if veq(i, "backend", name))
            if vne(rows[name], "status", "AVAILABLE") or geq(_model_row(rows[name], entry.get("model")) or rows[name], "billing",
                    "paid"): return  # a test must not cost money
            res = run("translate", 'Return exactly this JSON object: {"ok":true}', backend=name, model=entry.get("model"), settings=settings, listing=listing, timeout=90)
            if nv(res, "ok"): upd_k(rows[name], 'status reason detail', "UNAVAILABLE", res["error"] if vin(res, "error", texts) else "NO_ANSWER", res["error"])
        with concurrent.futures.ThreadPoolExecutor(3) as pool: list(pool.map(ask, [n for n in order if n in rows]))
    ready = []
    plain = {f"provider:{k}" for k in _LIVE_ENGINES}
    for name in [*order, *(n for n in rows if n not in order)]:
        r = gmap(rows, name)
        carries = geq(r, "billing",
                "local") and "harness_config" in r and all(vin(str(m["id"] if is_dict(m) else m).partition("/"), 0, _LIVE_ENGINES) for m in r["models"])
        if gne(r, "status", "AVAILABLE") or carries: continue  # it only carries an engine that is listed itself
        paid = geq(r, "billing", "paid") or any(is_dict(m) and veq(m, "billing", "paid") and veq(m, "status", "AVAILABLE") for m in r["models"])
        ap_d(ready, 'name zh kind', name, r.get("zh", name) + "（付費 API）" * paid,
                "local" if name in plain or geq(r, "billing", "local") and not paid else "harness")
    problems = [{"name": r["name"], **dict(zip(_QT992, (t.format(zh=r.get("zh",
            r["name"])) for t in texts[r["reason"]])))} for r in rows.values() if vne(r, "status", "AVAILABLE") and vin(r, "reason", texts) and vne(r,
                    "name", "harness:claude-local")]
    used = paid_today()
    here = sum(veq(r, "kind", "local") for r in ready)
    problems += [{"name": n, "zh": sub2(texts, n, 0), "fix": sub2(texts, n, 1)} for n,
            on in (("PAID_CALL_LIMIT", used >= max(1, _paid_limit(config))), ("NONE", not ready)) if on]
    names = [r["zh"] for r in ready if veq(r, "kind", "harness")] + [f"本機 {here} 個"] * bool(here)
    first = f"優先 {vget(rows, config['first'], 'zh')}，其餘自動" if gin(config, "first", rows) else "自動"
    line = 'AI：{}（{}）'.format(first, '、'.join(names)) if ready else "AI：未找到（可以不用，部分文字會少一些翻譯）"
    return mk('schema zh ready problems', "modops.models.v2", line + (f"；含付費 API，今天 {used} 次" if used else ""), ready, problems)
def command(argv):
    p = argparse.ArgumentParser(prog="modops.py models", description="Show the AIs of this PC. They are found and used without any setting.")
    for flag, text in _QT0: p.add_argument(flag, action="store_true", help=text)
    p.add_argument("--use-backend", metavar="NAME", help="prefer one AI; auto forgets it")
    s1_grp = p.add_mutually_exclusive_group()
    s1_grp.add_argument("--start-systemone", nargs="?", const="all", metavar="ID", help="start one or all System One CPU assistants")
    s1_grp.add_argument("--stop-systemone", nargs="?", const="all", metavar="ID", help="stop one or all System One CPU assistants")
    p.add_argument("--config", type=Path)
    args = p.parse_args(argv)
    try:
        if args.start_systemone or args.stop_systemone:
            import modops_systemone as s1
            res = (
                s1.start_decision_servers(args.start_systemone, settings=args.config)
                if args.start_systemone
                else s1.stop_decision_servers(args.stop_systemone, force=True, settings=args.config)
            )
            print(_jd(res, ensure_ascii=False, indent=2))
            return 0 if res.get("ok") else 1
        if args.use_backend: set_first(args.config, args.use_backend)
        out = detect(settings=args.config) if args.diagnose else overview(args.config, test=args.test)
    except (OSError, ValueError, ModelGuardError) as exc:
        out = mk('schema zh ready problems', "modops.models.v2", "AI：無法偵測", [],
                [{"name": "ERROR", "zh": f"偵測失敗：{scrub_text(exc)[:120]}", "fix": "按「重新偵測」再試一次。"}])
        print(_jd(out, ensure_ascii=False, indent=2))
        return 2 if args.use_backend else 0
    if args.json or args.diagnose: print(_jd(out, ensure_ascii=False, indent=2))
    else: print(jn([out["zh"], *('- {}：{}'.format(x['zh'], x['fix']) for x in out["problems"])]))
    return 0
