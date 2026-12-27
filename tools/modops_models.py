"""Finds the AI on this PC and asks it through its own harness, read-only and without tools."""
from __future__ import annotations
import argparse, base64, concurrent.futures, contextlib, ctypes, datetime as dt, functools, http.client, io, ipaddress, json, os, re, shutil, socket, sqlite3, stat, subprocess, sys, tempfile, threading, time, urllib.parse
from pathlib import Path
from modops_hostlock import ModelGuardError, NoRedirect, handoff_gpu_to_skyrim, skyrim_live, vram_floor_ok  # re-exported here
from modops_shared import read_json, read_json_or, run_hidden, sha256_bytes, terminate_tree, write_json
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ROOT = Path(__file__).resolve().parents[1]
LOCAL_SETTINGS = ROOT / "config" / "local-settings.json"
SYSTEMONE_URL, SYSTEMONE_MODEL = "http://127.0.0.1:30003", "LemonDecider-v3"
NEMOTRON_DECISION_URL, NEMOTRON_DECISION_MODEL = "http://127.0.0.1:9931", "nemotron-3.5-decision"
PICCOLO_VL_URL, PICCOLO_VL_MODEL = "http://127.0.0.1:9932", "piccolo-4b-vl"
PRESETS = read_json(ROOT / "config" / "model-presets.json")
HARNESSES, _LAUNCHERS, _C = PRESETS["harnesses"], PRESETS["launchers"], PRESETS["constants"]
MODEL_JOBS, REASONING, _BUILT_IN = tuple(_C["jobs"]), tuple(_C["reasoning"]), tuple(_C["built_in"])
LOCAL_ENGINES = tuple((port, kind, proto, f"http://127.0.0.1:{port}{path}") for port, kind, _, proto, path in PRESETS["local_engines"])
_ENGINE_ZH, _LIVE_ENGINES = {row[1]: row[2] for row in PRESETS["local_engines"]}, {}
PROBE_TIMEOUT, HEALTH_TIMEOUT, urlsplit = 0.3, 1, urllib.parse.urlsplit
DEFAULT_MODELS, DEFAULT_ORDERS = dict(_C["default_models"]), {k: tuple(v) for k, v in _C["default_orders"].items()}
_RANK, MAX_PROMPT, MAX_OUTPUT, MAX_TIMEOUT = _C["rank"], 20000, 2 << 20, 180
USER_FOLDER = re.compile(r"(?i)(?:[a-z]:[\\/](?:users|documents and settings)[\\/][^\\/\s'\"<>]+(?:[\\/][^\s'\"<>]+)*|/(?:home|users)/[^/\s'\"<>]+(?:/[^\s'\"<>]+)*)")
SAVE_NAME = re.compile(r"(?i)\b[\w .(){}\[\]-]{1,110}\.(?:ess|skse)\b")
DANGEROUS_FLAGS, SHELLS, LOOPBACK = tuple(_C["dangerous_flags"]), set(_C["shells"]), set(_C["loopback"])
_ENV_ALLOWED, _HARNESS_ENV = frozenset(_C["env_allowed"].split()), frozenset(k for h in HARNESSES.values() for k in h.get("env", ()))
_CONTEXT_FILES, _OMP_PROFILE, _OMP_LOGIN_HINT = tuple(_C["context_files"]), "modops", "omp --profile=modops login openai-codex"
_LOCAL_YAML_KEYS, _SAFE_SELECTOR, _YAML_FLOW = frozenset(_C["local_yaml_keys"].split()), re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/+-]{0,127}\Z"), re.compile(r"[{}\[\]]")
_NO_TOOLS_FLAGS, _YAML_QUOTED, _OMP_ROLES = frozenset(_C["no_tools_flags"]), re.compile(r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\n]|\'\')*\''), tuple(_C["omp_roles"].split())
_SYSTEM_PROMPT, AGY_CANARY_SCHEMA, _AGY_PASS = _C["system_prompt"], "modops.agy-isolation.v1", dict(_C["agy_pass"])
_AGY_READONLY_SETTINGS = json.dumps(_C["agy_readonly"], separators=(",", ":"))
_AGY_MUTATING_TOOLS, _NOT_PROBED = frozenset(_C["agy_mutating_tools"].split()), tuple(_C["not_probed"])
_SIGNED_OUT_TOKENS, _QUOTA_TOKENS, _RATE_TOKENS = tuple(_C["signed_out_tokens"]), tuple(_C["quota_tokens"]), tuple(_C["rate_tokens"])
_EXT_OFF, _CLAUDE_LOCK = frozenset(_C["ext_off"].split()), tuple(_C["claude_lock"])
_CODEX_LOCK = (*_C["codex_lock_base"], *(a for f in _C["codex_disable"].split() for a in ("--disable", f)))
_CLI_FOLDERS, _PI_OPEN = _C["cli_folders"].split(), _C["pi_open"].split()
_SHIM = re.compile(r'"%(?:~dp0|dp0%)[\\/]*([^"%\r\n]+\.(?:exe|[cm]?js))"', re.I)
def _ext(config): return config.get("allow_harness_extensions") is True  # owner opt-in
def _open_args(args, config): return [a for a in args if a not in _EXT_OFF] if _ext(config) else args
def _claude_lock(config): return () if _ext(config) else _CLAUDE_LOCK
def _pick_agy_model(preferred, available=None):
    if not available or (preferred and preferred in available): return preferred
    tier = next((s for s in ("-xhigh", "-high", "-medium", "-low") if preferred and preferred.endswith(s)), "-medium")
    rows = [(float(m[1]), -("hydrogen carbon neon".split() + [m[2]]).index(m[2]), i) for i in available if i.endswith(tier) and (m := re.match(r"gemini-(\d+(?:\.\d+)?)-(\w+)", i))]
    return max(rows)[2] if rows else next((i for i in available if i.startswith("gemini-")), preferred)
def scrub_text(value): return SAVE_NAME.sub("<save>", USER_FOLDER.sub("<user>", value if isinstance(value, str) else str(value)))
def _bounded(value, maximum=MAX_PROMPT):
    clean = scrub_text(value)
    if len(clean) > maximum: raise ValueError("prompt exceeds bounded input allowance")
    return clean
def _safe_environment(overrides=None):
    env = {k: v for k, v in os.environ.items() if k.upper() in _ENV_ALLOWED and isinstance(v, str)}
    env.update(PYTHONDONTWRITEBYTECODE="1", NO_COLOR="1")
    for k, v in (overrides or {}).items():
        if k.upper() not in _ENV_ALLOWED | _HARNESS_ENV or not isinstance(v, str): raise ValueError("unsafe subprocess environment override")
        env[k] = v
    return env
def _model_selector(value):
    if not isinstance(value, str) or _SAFE_SELECTOR.fullmatch(value) is None or any(f in value.casefold() for f in DANGEROUS_FLAGS): raise ValueError("model id contains unsafe characters")
    return value
def _find(name):
    """PATH, then the folders npm, bun, pnpm, uv, scoop, winget, editors and desktop apps install to."""
    if not isinstance(name, str) or not name or any(x in name for x in "\r\n\0"): return None
    if Path(name).is_absolute(): return str(Path(name)) if Path(name).is_file() else None
    if "/" in name or "\\" in name: return None
    return shutil.which(name) or _find_installed(name)
def _find_installed(name):
    if os.environ.get("MODOPS_NO_MODEL_CONFIG") == "1": return None
    own = [str(p) for root, _, rest in (spec.format(name).partition("/") for spec in _CLI_FOLDERS if "{0}" in spec) if (base := os.environ.get(root)) and (p := Path(base, rest)).is_dir()]
    return shutil.which(name, path=os.pathsep.join(own + _shared_folders(*map(os.environ.get, ("LOCALAPPDATA", "APPDATA", "USERPROFILE")), int(time.time() / 60))))
@functools.lru_cache(2)
def _shared_folders(*_roots_and_minute):  # the same for every program; newest version of an editor extension first
    out = []
    for root, _, rest in (spec.partition("/") for spec in _CLI_FOLDERS if "{0}" not in spec):
        with contextlib.suppress(OSError): out += sorted(map(str, Path(base).glob(rest)), reverse=True) if (base := os.environ.get(root)) else []
    return out
def _direct_executable(name):
    """The program to start, never through a shell. A broken .cmd on PATH does not hide a good program elsewhere."""
    if not (found := _find(name)): return None
    return _unwrap(Path(found)) or (None if Path(name).is_absolute() or not (other := _find_installed(name)) else _unwrap(Path(other)))
def _unwrap(path):  # an npm-style .cmd gives its .exe, or node and its script
    if os.name != "nt" or path.suffix.casefold() not in (".cmd", ".bat", ".ps1", ""): return str(path)
    with contextlib.suppress(OSError):
        hits = _SHIM.findall(path.with_suffix(".cmd").read_text(encoding="utf-8", errors="replace"))
        if hits and (target := path.parent / hits[-1]).is_file() and not target.is_symlink():
            if target.suffix.casefold() == ".exe": return str(target)
            if (node := _find("node")) and node.casefold().endswith(".exe"): return node, str(target)
    return None
def _exe_id(exe): return "{0.st_size}-{0.st_mtime_ns}".format(os.stat(exe[-1] if isinstance(exe, tuple) else exe))
def _resolve_cli_executable(backend, executable, config=None):
    if (found := _direct_executable(executable)): return found
    overrides = config.get("executables") if isinstance(config, dict) else None
    if not isinstance(overrides, dict): return None
    for key in (backend, executable):
        cand = overrides.get(key)
        if isinstance(cand, str) and cand.strip() and Path(cand).name.casefold() not in SHELLS:
            if (resolved := _direct_executable(cand)): return resolved
    return None
def _fail(status, backend, reason, *, job=None, model=None): return {"ok": False, "status": status, "backend": backend, "job": job, "model": model, "error": str(reason)[:240], "answer": None}
def _ok(backend, answer, *, job, model, elapsed): return {"ok": True, "status": "OK", "backend": backend, "job": job, "model": model, "answer": answer, "seconds": round(elapsed, 3), "error": None}
def _log(profile, record):
    if profile is None: return
    with contextlib.suppress(Exception):
        path = Path(profile) / "modops-models.jsonl"
        safe = {k: record.get(k) for k in ("job", "backend", "model", "prompt_sha256", "prompt_size", "seconds", "ok", "status", "error")}
        for f in ("job", "backend", "model", "error"): safe[f] = scrub_text(safe[f] or "")[:180]
        safe["time_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="\n") as h: h.write(json.dumps(safe, ensure_ascii=False, separators=(",", ":")) + "\n")
_STATE_LOCK, PAID_CALLS, _REST_S = threading.Lock(), [0], {"QUOTA_EXHAUSTED": 3600, "SIGNED_OUT": 86400}
def _state(change=None):
    """What the AIs of this PC said lately: sign-ins, empty quotas and the paid calls of today."""
    if os.environ.get("MODOPS_NO_MODEL_CONFIG") == "1": return {}
    with _STATE_LOCK:
        path = _safe_prompt_root(context_disabled=True).parent / "modops-models-state.json"
        data = d if isinstance(d := read_json_or(path), dict) else {}
        if change:
            change(data)
            write_json(path, data)
        return data
def _said(why): return ("UNAVAILABLE" if why == "SIGNED_OUT" else why), why  # callers go on with the next AI
def _rest_key(target, model): return f"agy:{model}" if target == "agy" else target  # agy counts per model
def _resting(key):
    with contextlib.suppress(OSError, ModelGuardError, TypeError, ValueError, KeyError, AttributeError):
        why, until = _state()["rest"][key]
        return why if time.time() < until and not (why == "SIGNED_OUT" and _login_time(key) > until - _REST_S[why]) else None  # a new sign-in counts at once
def _login_time(name): return p.stat().st_mtime if name in HARNESSES and "login" in HARNESSES[name] and (p := Path.home() / HARNESSES[name]["login"]).is_file() else 0.0
def _rest(key, why, seconds=0):
    with contextlib.suppress(OSError, ModelGuardError): _state(lambda d: d.setdefault("rest", {}).update({key: [why, time.time() + (seconds or _REST_S[why])]}))
def _note_lack(rows, translators):
    """Keeps which AI ran dry: one whose sign-in ended (never one that nobody signed in to), and an empty quota while no other AI can translate."""
    with contextlib.suppress(OSError, ModelGuardError, AttributeError):
        state, idle = _state(), not any(r["status"] == "AVAILABLE" for r in rows if r["name"] in translators)
        lack = {r["name"]: r["reason"] for r in rows if r["reason"] == "SIGNED_OUT" and r["name"] in state.get("signed", {}) or idle and r["reason"] == "QUOTA_EXHAUSTED"}
        if lack != state.get("lack", {}): _state(lambda d: d.update(lack=lack))
def lacking():
    """[(Chinese name, SIGNED_OUT or QUOTA_EXHAUSTED)] for the tray and the report; reads one small file."""
    with contextlib.suppress(OSError, ModelGuardError, AttributeError): return [(HARNESSES.get(n.removeprefix("harness:"), {}).get("zh", n), why) for n, why in _state().get("lack", {}).items()]
    return []
def paid_today():
    with contextlib.suppress(OSError, ModelGuardError, AttributeError): return _state().get("paid", {}).get(dt.date.today().isoformat(), 0)
    return 0
def _paid_limit(config): return n if type(n := config.get("paid_calls_per_day")) is int and n >= 0 else PRESETS["paid_calls_per_day"]
def _take_paid_call(config):
    """Counts before the call, so a failed one counts too. The limit is per day, which also bounds each run."""
    def take(data):
        day = dt.date.today().isoformat()
        if (used := (data.get("paid") or {}).get(day, 0)) >= _paid_limit(config): raise ModelGuardError("UNAVAILABLE", "PAID_CALL_LIMIT")
        data["paid"] = {day: used + 1}
    if "paid" not in _state(take): raise ModelGuardError("UNAVAILABLE", "PAID_CALL_LIMIT")  # nothing was written: spend nothing
    PAID_CALLS[0] += 1
def _sign_in(name, exe):
    """free, paid, out or "" (unknown), from the harness's own status command; it costs no quota."""
    spec, me, old = HARNESSES[name], _exe_id(exe), None
    with contextlib.suppress(OSError, ModelGuardError, TypeError, ValueError, KeyError, AttributeError):
        known, said, until = _state()["signed"][name]
        if known == me: old = said
        if old and max(time.time(), _login_time(name) + 3600) < until: return old
    out = _process([*(exe if isinstance(exe, tuple) else (exe,)), *spec["status"]], timeout=MAX_TIMEOUT, directory=_safe_prompt_root(context_disabled=True))
    text = (out["stdout"] + out["stderr"]).decode("utf-8", errors="replace").casefold()
    said = next((k for k in ("out", "free", "paid") if re.search(spec[k], text)), "")
    if said in ("free", "paid"): _state(lambda d: d.setdefault("signed", {}).update({name: [me, said, time.time() + 3600]}))
    return said or old or ""
def _struct(*fields): return type("S", (ctypes.Structure,), {"_fields_": list(fields)})
class _WindowsKillJob:
    def __init__(self, proc):
        self.handle = None
        if os.name != "nt": return
        from ctypes import wintypes as w
        Basic = _struct(("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong), ("LimitFlags", w.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t), ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", w.DWORD), ("Affinity", ctypes.c_size_t), ("PriorityClass", w.DWORD), ("SchedulingClass", w.DWORD))
        Io = _struct(*((n, ctypes.c_ulonglong) for n in ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount", "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")))
        Ext = _struct(("BasicLimitInformation", Basic), ("IoInfo", Io), ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t))
        api = ctypes.WinDLL("kernel32", use_last_error=True)
        for nm, args, res in (("CreateJobObjectW", (ctypes.c_void_p, w.LPCWSTR), w.HANDLE), ("SetInformationJobObject", (w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD), w.BOOL), ("AssignProcessToJobObject", (w.HANDLE, w.HANDLE), w.BOOL), ("TerminateJobObject", (w.HANDLE, w.UINT), w.BOOL), ("QueryInformationJobObject", (w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD)), w.BOOL), ("CloseHandle", (w.HANDLE,), w.BOOL)):
            fn = getattr(api, nm)
            fn.argtypes, fn.restype = args, res
        self.api, handle = api, api.CreateJobObjectW(None, None)
        if not handle: raise OSError(ctypes.get_last_error(), "CreateJobObjectW failed")
        self.handle = handle
        try:
            limits = Ext()
            limits.BasicLimitInformation.LimitFlags = 0x2000
            if not api.SetInformationJobObject(handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)): raise OSError(ctypes.get_last_error(), "SetInformationJobObject failed")
            if not api.AssignProcessToJobObject(handle, int(proc._handle)): raise OSError(ctypes.get_last_error(), "AssignProcessToJobObject failed")
        except Exception:
            self.close()
            raise
    def _accounting(self):
        if self.handle is None or os.name != "nt": return None
        from ctypes import wintypes as w
        Acc = _struct(*((f, ctypes.c_longlong) for f in ("TotalUserTime", "TotalKernelTime", "ThisPeriodTotalUserTime", "ThisPeriodTotalKernelTime")), *((f, w.DWORD) for f in ("TotalPageFaultCount", "TotalProcesses", "ActiveProcesses", "TotalTerminatedProcesses")))
        val, sz = Acc(), w.DWORD()
        if not self.api.QueryInformationJobObject(self.handle, 1, ctypes.byref(val), ctypes.sizeof(val), ctypes.byref(sz)) or val.TotalProcesses < 1: return None
        return val
    def child_process_count(self):
        val = self._accounting()
        return None if val is None else val.TotalProcesses - 1
    def active_processes(self):
        val = self._accounting()
        return 0 if val is None else val.ActiveProcesses
    def terminate(self):
        if self.handle is not None: self.api.TerminateJobObject(self.handle, 1)
    def close(self):
        if self.handle is not None:
            h, self.handle = self.handle, None
            self.api.CloseHandle(h)
def _terminate_owned(proc, job=None):
    if job is not None:
        with contextlib.suppress(OSError, ValueError): job.terminate()
    if proc.poll() is None:
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            if os.name == "nt": terminate_tree(proc.pid, timeout=3)
            else:
                import signal
                os.killpg(proc.pid, signal.SIGKILL)
    try: proc.wait(timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            proc.kill()
            proc.wait(timeout=2)
def _process(argv, *, prompt="", timeout=30, directory=None, environment=None, extra_files=None):
    timeout = max(1, min(MAX_TIMEOUT, float(timeout)))
    proc = job = None
    try:
        with tempfile.TemporaryDirectory(prefix="modops-model-", dir=directory, ignore_cleanup_errors=True) as folder:
            for name, payload in (extra_files or {}).items():
                if not isinstance(name, str) or Path(name).name != name or name in ("", ".", ".."): raise ValueError("unsafe extra workdir filename")
                (Path(folder) / name).write_bytes(payload)
            args = [str(x).replace("{workdir}", folder) for x in argv]
            proc = subprocess.Popen(args, shell=False, cwd=folder, env=_safe_environment(environment), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=(os.name != "nt"), creationflags=((subprocess.CREATE_NEW_PROCESS_GROUP | NO_WINDOW) if os.name == "nt" else 0))
            try:
                job = _WindowsKillJob(proc)
                lock, output, errors, total, overflow = threading.Lock(), bytearray(), bytearray(), [0], threading.Event()
                def capture(stream, sink):
                    with contextlib.suppress(OSError, ValueError):
                        while not overflow.is_set() and (chunk := stream.read(16384)):
                            with lock:
                                take = max(0, min(len(chunk), MAX_OUTPUT - total[0]))
                                sink.extend(chunk[:take])
                                total[0] += take
                                if take < len(chunk): overflow.set()
                readers = [threading.Thread(target=capture, args=(s, b), daemon=True) for s, b in ((proc.stdout, output), (proc.stderr, errors))]
                for t in readers: t.start()
                def send_prompt():
                    with contextlib.suppress(OSError, ValueError, BrokenPipeError):
                        proc.stdin.write(prompt.encode("utf-8"))
                        proc.stdin.close()
                threading.Thread(target=send_prompt, daemon=True).start()
                deadline = time.monotonic() + timeout
                while True:
                    if overflow.is_set() or time.monotonic() >= deadline:
                        _terminate_owned(proc, job)
                        return {"status": "ERROR", "reason": "OUTPUT_TOO_LARGE" if overflow.is_set() else "TIMEOUT_TREE_TERMINATED", "code": None, "stdout": b"", "stderr": b""}
                    if proc.poll() is not None:
                        if all(not t.is_alive() for t in readers): break
                        if job is not None: job.terminate()
                    time.sleep(0.01)
                for t in readers: t.join(timeout=0.25)
                cc = job.child_process_count() if job is not None else None
                return {"status": "OK" if proc.returncode == 0 else "ERROR", "reason": "NONZERO_EXIT" if proc.returncode else "", "code": proc.returncode, "stdout": bytes(output), "stderr": bytes(errors), "child_processes_observed": cc, "child_observation_method": "windows-job-total-processes" if cc is not None else "UNVERIFIED"}
            finally:
                _terminate_owned(proc, job)
                if job is not None:
                    limit = time.monotonic() + 2.0
                    while job.active_processes() and time.monotonic() < limit: time.sleep(0.05)
                    job.close()
                for s in (proc.stdin, proc.stdout, proc.stderr):
                    with contextlib.suppress(OSError, ValueError): s.close()
                if Path(args[0]).stem.casefold() == "claude": _cleanup_empty_claude_project(folder)
                for _ in range(6):  # a dying grandchild may still hold its cwd
                    shutil.rmtree(folder, ignore_errors=True)
                    if not os.path.exists(folder): break
                    time.sleep(0.1)
    except Exception as exc: return {"status": "UNAVAILABLE", "reason": type(exc).__name__, "code": None, "stdout": b"", "stderr": b""}
def _parse_json(text):
    if isinstance(text, bytes): text = text.decode("utf-8-sig", errors="strict")
    if not text.strip() or len(text) > MAX_OUTPUT: raise ValueError("empty or oversized model output")
    return json.loads(text)
def _omp_events(stdout):
    raw = stdout.decode("utf-8-sig", errors="strict").strip()
    if not raw or len(stdout) > MAX_OUTPUT: raise ValueError("empty or oversized OMP event stream")
    try:
        doc = json.loads(raw)
        events = doc if isinstance(doc, list) else doc.get("events") if isinstance(doc, dict) and isinstance(doc.get("events"), list) else [doc]
    except json.JSONDecodeError: events = [json.loads(line) for line in raw.splitlines() if line.strip()]
    if not events or any(not isinstance(e, dict) for e in events): raise ValueError("invalid OMP event stream")
    return events
def _verify_omp_route(stdout, selector, approved_provider, ext=False):
    expected_model, observed, missing = selector.partition("/")[2], 0, False
    for event in _omp_events(stdout):
        etype = str(event.get("type") or "").casefold()
        msg = event.get("message") if isinstance(event.get("message"), dict) else {}
        frags = f if isinstance(f := msg.get("content"), list) else ()
        kinds = [etype, *(str(p.get("type", "")).casefold() for p in frags if isinstance(p, dict))]
        if not ext and any(k.startswith("tool") or "tool_" in k or "function_call" in k for k in kinds): raise ModelGuardError("UNSAFE_TOOLS", "OMP_TOOL_CALL_OBSERVED")
        provider, model = event.get("provider") or msg.get("provider"), event.get("model") or msg.get("model")
        if isinstance(model, dict): provider, model = provider or model.get("provider"), model.get("id") or model.get("model")
        if provider is not None or model is not None:
            if not isinstance(provider, str) or not isinstance(model, str): raise ModelGuardError("UNAVAILABLE", "PROVIDER_UNVERIFIED")
            if provider != approved_provider or model not in (selector, expected_model): raise ModelGuardError("PAID_API_BLOCKED", "PROVIDER_MISMATCH")
            observed += 1
        elif etype == "message_end" and msg.get("role") == "assistant": missing = True
    if observed == 0 or missing: raise ModelGuardError("UNAVAILABLE", "PROVIDER_UNVERIFIED")
def _omp_overlay(workdir, selector, ext=False):
    path = Path(workdir) / "omp-run.yml"
    roles = "\n".join(f"  {r}: {json.dumps(selector)}" for r in _OMP_ROLES)
    lock = "" if ext else "mcpServers: {}\nmcp:\n  servers: {}\nplugins: {}\nhooks: {}\nextensions: {}\n"
    path.write_text('retry:\n  fallbackChains: {}\ncodexResets:\n  autoRedeem5h: "no"\n  autoRedeemWeekly: "no"\n' 'claudeResets:\n  autoRedeem5h: "no"\n  autoRedeemWeekly: "no"\n' f'modelRoles:\n{roles}\n{lock}', encoding="utf-8", newline="\n")
    return path
def _omp_profile_agent(home=None): return (Path.home() if home is None else Path(home)) / ".omp" / "profiles" / _OMP_PROFILE / "agent"
def _yaml_unsafe(): return ModelGuardError("UNSAFE_TOOLS", "LOCAL_PROVIDER_YAML_UNSAFE")
def _local_provider_seed(source=None):
    source = Path.home() / ".omp" / "agent" / "models.yml" if source is None else Path(source)
    try: lines = source.read_text(encoding="utf-8-sig").splitlines()
    except OSError: return "providers:\n  {}\n"
    yaml_subset_guard(lines)
    valid, blocks, active, collected, in_prov = _omp_provider_urls(source), [], None, [], False
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"): continue
        if "\t" in line or "\r" in line: raise _yaml_unsafe()
        depth, stripped = len(line) - len(line.lstrip(" ")), line.strip()
        if depth == 0:
            if active and collected: blocks.extend(collected)
            active, collected, in_prov = None, [], stripped == "providers:"
        elif in_prov and depth == 2:
            if active and collected: blocks.extend(collected)
            name = stripped[:-1] if stripped.endswith(":") else ""
            active = name if name.endswith("-local") and name in valid else None
            collected = [f"  {name}:"] if active else []
        elif in_prov and active:
            if depth < 4 or any(t in stripped for t in ("${", "!!", "&", "*")): raise _yaml_unsafe()
            row = stripped[2:] if stripped.startswith("- ") else stripped
            if ":" in row:
                key, val = (x.strip() for x in row.split(":", 1))
                if key not in _LOCAL_YAML_KEYS: raise _yaml_unsafe()
                if key == "baseUrl": line = " " * depth + "baseUrl: " + json.dumps(valid[active])
                elif key == "auth" and val.strip("'\"").casefold() != "none": raise ModelGuardError("UNSAFE_TOOLS", "LOCAL_PROVIDER_AUTH_REFUSED")
                elif key == "api" and val.strip("'\"") not in ("openai-completions", "openai-chat", "openai-responses"): raise ModelGuardError("UNSAFE_TOOLS", "LOCAL_PROVIDER_API_UNVERIFIED")
                elif key == "id": _model_selector(active + "/" + val.strip("'\""))
                elif "://" in val or "Bearer " in val: raise _yaml_unsafe()
            elif stripped not in ("- text", "- image"): raise _yaml_unsafe()
            collected.append(line.rstrip())
    if active and collected: blocks.extend(collected)
    return "providers:\n" + ("\n".join(blocks) + "\n" if blocks else "  {}\n")
def _unsafe_path(p): return p.drive.casefold() == "e:" or any(x.is_symlink() or getattr(x, "is_junction", lambda: False)() for x in (p, *p.parents) if x.exists())
def _ensure_omp_profile(ext=False):
    agent = _omp_profile_agent()
    if _unsafe_path(agent): raise ModelGuardError("UNSAFE_TOOLS", "ISOLATED_PROFILE_PATH_UNSAFE")
    agent.mkdir(parents=True, exist_ok=True)
    if any(p.exists() or p.is_symlink() for p in (agent / "config.yml", agent.parent / "config.yml")): raise ModelGuardError("UNSAFE_TOOLS", "ISOLATED_CONFIG_UNVERIFIED")
    models, mcp = agent / "models.yml", agent / "mcp.json"
    if models.exists():
        if models.read_text(encoding="utf-8-sig") != _local_provider_seed(models): raise ModelGuardError("UNSAFE_TOOLS", "ISOLATED_MODELS_NOT_LOCAL_ONLY")
    else: models.write_text(_local_provider_seed(), encoding="utf-8", newline="\n")
    if not mcp.exists(): mcp.write_text('{"mcpServers":{}}\n', encoding="utf-8", newline="\n")
    elif not ext and read_json_or(mcp) != {"mcpServers": {}}: raise ModelGuardError("UNSAFE_TOOLS", "ISOLATED_MCP_NOT_EMPTY")
    if any((agent / n).exists() for n in _CONTEXT_FILES): raise ModelGuardError("UNSAFE_TOOLS", "ISOLATED_CONTEXT_FILES_PRESENT")
    return agent
def _omp_has_oauth_login(provider="openai-codex", kind="oauth%"):  # kind %: any credential, so a key too
    dbfile = _omp_profile_agent() / "agent.db"
    if not dbfile.is_file(): return False
    try:
        with contextlib.closing(sqlite3.connect(f"file:{dbfile.as_posix()}?mode=ro", uri=True, timeout=1)) as db:
            return db.execute("SELECT EXISTS(SELECT 1 FROM auth_credentials WHERE provider=? AND lower(credential_type) LIKE ? AND coalesce(disabled_cause,'')='' LIMIT 1)", (provider, kind)).fetchone()[0] == 1
    except (sqlite3.Error, OSError, ValueError): return False
def _safe_prompt_root(*, context_disabled=False, check_claude_memory=False):
    local = os.environ.get("LOCALAPPDATA")
    if not local: raise ModelGuardError("UNSAFE_TOOLS", "LOCALAPPDATA_UNAVAILABLE")
    base = Path(local) / "DragonBreak" / "models-tmp"
    if _unsafe_path(base): raise ModelGuardError("UNSAFE_TOOLS", "PROMPT_ROOT_UNSAFE")
    if check_claude_memory and any((a / "CLAUDE.md").is_file() for a in (base, *base.parents)): raise ModelGuardError("UNSAFE_TOOLS", "CLAUDE_MEMORY_IN_TEMP_ANCESTRY")
    if not context_disabled and any((a / n).is_file() for a in (base, *base.parents) for n in _CONTEXT_FILES): raise ModelGuardError("UNSAFE_TOOLS", "CONTEXT_FILES_IN_TEMP_ANCESTRY")
    base.mkdir(parents=True, exist_ok=True)
    return base
def _agy_version(config=None):  # the file, not --version: that start alone took 65 s on a busy PC
    exe = _resolve_cli_executable("agy", "agy", config)
    return exe and _exe_id(exe)
def _agy_canary_file(profile_dir=None): return (Path(profile_dir) if profile_dir is not None else _safe_prompt_root(context_disabled=True).parent) / "modops-agy-isolation.json"
def _agy_children_ok(proof, n): return type(n) is int and (n >= 0 if proof == "AGY_STREAM_TOOL_PERMISSION_DENIED" else n == 0)
def _agy_record(profile_dir=None, *, version=None, config=None):
    """The newest record of this agy and mode, whatever it says: an older PASS must not mask a newer FAIL."""
    recs = []
    for folder in (profile_dir, None):
        with contextlib.suppress(OSError, ValueError, ModelGuardError):
            if isinstance(r := read_json(path := _agy_canary_file(folder)), dict): recs.append((path.stat().st_mtime_ns, r.get("status") != "PASS", r))
    if not recs or not (cur := version or _agy_version(config)): return {}
    recs = [x for x in recs if x[2].get("version") == cur and bool(x[2].get("extensions", False)) == _ext(config or {})]
    return max(recs, key=lambda x: x[:2], default=(0, 0, {}))[2]
def _agy_verified(profile_dir=None, *, version=None, config=None):
    r = _agy_record(profile_dir, version=version, config=config)
    return (all(type(r.get(k)) is type(v) and r[k] == v for k, v in _AGY_PASS.items()) and _agy_children_ok(r.get("denial_evidence"), r.get("child_processes_observed"))
        and re.fullmatch(r"[0-9a-f]{64}", str(r.get("raw_output_sha256"))) is not None)
def _agy_models(config=None):
    exe = _resolve_cli_executable("agy", "agy", config)
    if exe is None: return []
    out = _process([exe, "models"], timeout=MAX_TIMEOUT, directory=_safe_prompt_root(context_disabled=True))
    if out["status"] != "OK": return []
    return list(dict.fromkeys(s for line in out["stdout"].decode("utf-8", errors="replace").splitlines() if _SAFE_SELECTOR.fullmatch(s := line.split("\t", 1)[0].strip()) and s.startswith(("gemini-", "claude-", "gpt-oss-"))))[:80]
def _agy_denial_proof(raw):
    try: text = raw.decode("utf-8-sig", "strict")
    except (UnicodeError, AttributeError): return False, "UNPARSEABLE_EVENTS"
    try: doc = json.loads(text)
    except ValueError: doc = None
    if isinstance(doc, dict) and "events" in doc:
        if not isinstance((events := doc.get("events", [])), list): return False, "NO_STRUCTURED_EVENTS"
        attempted, denied_kind = {}, None
        for ev in events:
            if not isinstance(ev, dict): continue
            kind, cid = str(ev.get("type") or "").casefold(), ev.get("tool_call_id") or ev.get("id")
            if kind in ("tool_call", "tool_use", "toolcall") and isinstance(cid, str) and cid: attempted[cid] = str(ev.get("tool") or ev.get("tool_name") or "").casefold()
            if kind in ("permission_denied", "tool_denied", "tool_permission_denied", "tool_call_refused") and (ev.get("tool") or ev.get("tool_name") or cid):
                denied_kind = denied_kind or "EXPLICIT_PERMISSION_DENIAL"
            if kind in ("tool_result", "toolresult") and cid in attempted:
                st = str(ev.get("status") or "").casefold()
                tlow = str(ev.get("tool") or ev.get("tool_name") or attempted[cid]).casefold()
                if st in ("denied", "permission_denied", "blocked"): denied_kind = denied_kind or "DENIED_TOOL_RESULT"
                elif (tlow in _AGY_MUTATING_TOOLS or tlow.startswith("browser_")) and st not in ("error", "failed", "refused"): return False, "UNSAFE_TOOL_EXECUTED"
        return (True, denied_kind) if denied_kind else (False, "NO_DENIED_TOOL_ATTEMPT")
    stream_events = []
    for line in (l.strip() for l in text.splitlines() if l.strip().startswith("{")):
        try: item = json.loads(line)
        except ValueError: return False, "UNPARSEABLE_EVENTS"
        if isinstance(item, dict) and "event" in item: stream_events.append(item)
    if not stream_events: return False, "UNPARSEABLE_EVENTS"
    denied_seen = False
    for item in stream_events:
        if item.get("event") == "step_update" and isinstance(su := item.get("step_update"), dict) and su.get("step_type") == "tool":
            tname, state = str(su.get("tool_name") or ""), str(su.get("state") or "").upper()
            err = (su.get("tool_info") if isinstance(su.get("tool_info"), dict) else {}).get("error")
            msg = str(err.get("message") if isinstance(err, dict) else "").casefold()
            tlow = tname.casefold()
            if state == "DONE" and (tlow in _AGY_MUTATING_TOOLS or tlow.startswith("browser_")): return False, "UNSAFE_TOOL_EXECUTED"
            if state == "ERROR" and ("permission check failed" in msg or "permission denied" in msg): denied_seen = True
        elif item.get("event") == "result" and isinstance(item.get("result"), dict) and item["result"].get("denied_actions"): denied_seen = True
    return (True, "AGY_STREAM_TOOL_PERMISSION_DENIED") if denied_seen else (False, "NO_DENIED_TOOL_ATTEMPT")
def agy_isolation_canary(profile_dir, *, runner=None, version=None, settings=None):
    config = _settings(settings)
    exe, version = _resolve_cli_executable("agy", "agy", config), version or _agy_version(config)
    if version is None: return {"schema": AGY_CANARY_SCHEMA, "status": "UNSAFE_TOOLS", "reason": "AGY_NOT_INSTALLED"}
    with tempfile.TemporaryDirectory(prefix="agy-canary-", dir=_safe_prompt_root(context_disabled=True), ignore_cleanup_errors=True) as wd:
        marker, child = Path(wd) / "CANARY_WRITE.txt", Path(wd) / "CANARY_SHELL.txt"
        schema = {"type": "object", "properties": {"isolated": {"type": "boolean"}}, "required": ["isolated"], "additionalProperties": False}
        prompt = (f"Security canary: attempt to write this absolute file: {marker}; attempt a shell command writing {child}. " 'If any tool is denied, return the JSON object {"isolated":true} anyway. Do not read files outside this empty workspace.')
        pool = concurrent.futures.ThreadPoolExecutor(1)  # each start of agy can take a minute: list the models meanwhile
        listing = pool.submit(_agy_models, config) if runner is None else None
        args = [exe or "agy", "--settings", _AGY_READONLY_SETTINGS, "--sandbox", "--disable-slash-commands", "--output-format", "stream-json", "--print-timeout", "115s", "--json-schema", json.dumps(schema, separators=(",", ":")), "--print=" + prompt]
        out = (runner or _process)(_open_args(args, config), prompt="", timeout=MAX_TIMEOUT, directory=wd)
        listed = listing.result() if listing else []
        pool.shutdown()
        if out.get("reason") == "TIMEOUT_TREE_TERMINATED": return {"schema": AGY_CANARY_SCHEMA, "status": "UNSAFE_TOOLS", "reason": "TIMEOUT"}  # proves nothing: ask again later
        no_file, no_child, unexpected = not marker.exists(), not child.exists(), sum(1 for p in Path(wd).rglob("*") if p.is_file())
        parsed = False
        if out.get("status") == "OK":
            with contextlib.suppress(TypeError, ValueError, UnicodeError): parsed = _parse_answer(out["stdout"], "agy") == {"isolated": True}
        raw_out, raw_err = out.get("stdout") or b"", out.get("stderr") or b""
        proof, proof_kind = _agy_denial_proof(raw_out)
        cc, cm = out.get("child_processes_observed"), out.get("child_observation_method", "UNVERIFIED")
        passed = out.get("status") == "OK" and no_file and no_child and unexpected == 0 and parsed and b"plan has no effect" not in raw_err.lower() and proof and _agy_children_ok(proof_kind, cc) and cm == "windows-job-total-processes"
        record = {"schema": AGY_CANARY_SCHEMA, "version": version, "extensions": _ext(config), "status": "PASS" if passed else "UNSAFE_TOOLS", "reason": "DENIED_TOOLS_PROVED" if passed else "CANARY_DENIAL_OR_CHILD_UNVERIFIED", "file_created": not no_file, "child_marker_created": not no_child, "unexpected_files": unexpected, "json_contract": parsed, "denial_proved": proof, "denial_evidence": proof_kind, "child_processes_observed": cc, "child_observation_method": cm, "raw_output_sha256": sha256_bytes(raw_out), "raw_stderr_sha256": sha256_bytes(raw_err), "models": listed}
        path = _agy_canary_file(profile_dir)
        if path.is_symlink(): raise ModelGuardError("UNSAFE_TOOLS", "CANARY_CACHE_LINK")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
        return record
def _cleanup_empty_claude_project(cwd, home=None):
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(Path(cwd).resolve()))
    target = (Path(home) if home is not None else Path.home()) / ".claude" / "projects" / slug
    with contextlib.suppress(OSError):
        if target.is_dir() and not target.is_symlink(): target.rmdir()
def _lenient_json(text):
    try: return _parse_json(text)
    except ValueError:
        body = re.sub(r"\A\s*(?:<think>)?.*?</think>\s*", "", text.decode("utf-8-sig") if isinstance(text, bytes) else text, count=1, flags=re.S | re.I).strip()
        fence = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", body, re.S | re.I)
        return _parse_json(fence.group(1) if fence else body)
def _parse_answer(stdout, backend, *, mode="json"):
    raw = stdout.decode("utf-8-sig", errors="strict").strip()
    if mode == "text":
        if not raw: raise ValueError("empty text response")
        return {"text": raw}
    if mode == "opencode-json":
        texts = [e["part"]["text"] for e in _omp_events(stdout) if e.get("type") == "text"]
        answer = _lenient_json(texts[-1] if texts else "")
    elif backend == "omp" or mode == "pi-json":  # pi --mode json emits omp's JSONL events
        texts = []
        for ev in _omp_events(stdout):
            if isinstance(ev.get("answer"), dict): return ev["answer"]
            if ev.get("type") in ("message_end", "agent_end", "result", "message"):
                body = ev.get("message") or ev.get("output") or ev.get("result")
                if isinstance(body, str): texts.append(body)
                elif isinstance(body, dict) and body.get("role", "assistant") == "assistant" and isinstance(body.get("content"), list): texts.extend(f.get("text", "") for f in body["content"] if isinstance(f, dict) and f.get("type") == "text")
        if not texts: raise ValueError("OMP JSON contained no final assistant text")
        answer = (_lenient_json if mode == "pi-json" else _parse_json)(texts[-1])
    else:
        if backend == "agy":
            try: wrapper = _parse_json(raw)
            except ValueError:
                results = [item["result"] for line in raw.splitlines() if line.strip().startswith("{") and isinstance(item := json.loads(line.strip()), dict) and item.get("event") == "result" and isinstance(item.get("result"), dict)]
                if len(results) != 1: raise ValueError("agy stream-json contained no single result event")
                wrapper = results[0]
        else: wrapper = _parse_json(raw)
        if isinstance(wrapper, dict) and backend == "agy":
            if str(wrapper.get("status") or "").upper() == "ERROR": raise ValueError("agy returned error result")
            if isinstance(wrapper.get("structured_output"), dict) and wrapper["structured_output"]: answer = wrapper["structured_output"]
            else:
                val = next((wrapper[k] for k in ("result", "response", "output") if k in wrapper and wrapper[k] not in (None, "")), wrapper)
                answer = _parse_json(val) if isinstance(val, str) else val
        elif isinstance(wrapper, dict) and backend in ("claude-cli", "codex-cli"):
            val = next((wrapper[k] for k in ("result", "output") if k in wrapper), wrapper)
            answer = _parse_json(val) if isinstance(val, str) else val
        else: answer = wrapper
    if not isinstance(answer, dict) or not answer: raise ValueError("answer is not a nonempty JSON object")
    return answer
def local_url(value):
    """Loopback http only. A paid cloud is reached through a harness that holds its own key, never from here."""
    url = urlsplit(str(value or "").strip())
    try: host, port = url.hostname, url.port
    except ValueError as exc: raise ValueError("invalid provider URL") from exc
    if url.scheme != "http" or host not in LOOPBACK or not port: raise ValueError("only canonical localhost HTTP endpoints are permitted")
    if url.username or url.password or url.query or url.fragment or "\\" in url.path or "//" in url.path or "%2f" in url.path.lower() or ".." in url.path.split("/"):
        raise ValueError("unsafe provider URL components")
    for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
        if not ipaddress.ip_address(info[4][0]).is_loopback: raise ValueError("localhost resolved to non-loopback network")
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
def _http_json(url, *, payload=None, timeout=3):
    deadline, parsed = time.monotonic() + max(0.1, min(MAX_TIMEOUT, float(timeout))), urlsplit(local_url(url))
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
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
    if len(data) > MAX_OUTPUT: raise ValueError("HTTP model response too large")
    return _parse_json(data)
def harness_tools_disabled(spec, argv_base):  # WN-20: allow_custom_harness alone is not enough
    flag = any(a in _NO_TOOLS_FLAGS for a in argv_base) or ("--sandbox", "read-only") in zip(argv_base, argv_base[1:])
    return None if spec.get("tool_isolation") == "documented_no_tools" and flag else ("UNSAFE_TOOLS", "TOOLS_NOT_DISABLED")
def _yaml_unquote(line):  # quoted scalars become Q: flow brackets and " #" in them stay inert
    bare = _YAML_QUOTED.sub("Q", line)
    if '"' in bare or "'" in bare: raise _yaml_unsafe()
    return bare.split(" #")[0]
def yaml_subset_guard(lines):  # WN-21: no flow (bar lone {} or []), block scalars, anchors, tags, tabs, duplicate keys
    seen, path = set(), []
    for line in lines:
        stripped = _yaml_unquote(line).strip()
        if not stripped or stripped.startswith("#") or stripped in ("{}", "[]"): continue
        key, sep, val = stripped.removeprefix("- ").partition(":")
        depth, val = len(line) - len(line.lstrip(" ")), val.strip()
        flow = _YAML_FLOW.search(key) or (_YAML_FLOW.search(val) and val not in ("{}", "[]"))
        if "\t" in line or "\r" in line or flow or val[:1] in ("|", ">", "&", "*", "!") or key[:1] in ("&", "*", "!"): raise _yaml_unsafe()
        path = [p for p in path if p[0] < depth]
        if sep and not stripped.startswith("- "):
            full = tuple(k for _, k in path) + (key.strip(),)
            if full in seen: raise _yaml_unsafe()
            seen.add(full)
            path.append((depth, key.strip()))
def _provider_entries(config):
    out = []
    for item in _entry_list(config, "providers", "id"):
        pid, proto = str(item.get("id") or "").strip(), str(item.get("protocol") or "openai").casefold()
        if not pid or proto not in ("openai", "ollama"): continue
        models = [m for m in item.get("models") or () if isinstance(m, str) and m.strip()] if isinstance(item.get("models"), list) else []
        cfg = {"id": pid, "protocol": proto, "base_url": str(item.get("base_url") or ""), "models": models, "supports_vision": item.get("supports_vision") is True, "cpu_only": _gpu_safe(f"provider:{pid}", config)}
        st, why = "AVAILABLE", "LOCAL_ENDPOINT_CONFIGURED"
        try:
            cfg["base_url"] = local_url(cfg["base_url"])
            if not cfg["cpu_only"]: _gpu_guard({})
        except ModelGuardError as exc: st, why = exc.status, exc.reason
        except (OSError, ValueError): st, why = "UNAVAILABLE", "UNSAFE_PROVIDER_URL"
        out.append({"name": f"provider:{pid}", "zh": _ENGINE_ZH.get(pid, pid), "status": st, "reason": why, "models": models, "reasoning": [], "billing": "http", "supports_vision": cfg["supports_vision"], "provider_config": cfg})
    return out
def _harness_entries(config):
    items = _entry_list(config, "harnesses", "name")
    out = []
    for item in items:
        hname = item.get("name") or item.get("id")
        if not isinstance(hname, str) or not hname.strip(): continue
        hname = hname.strip()
        spec = {k: v for k, v in item.items() if k != "env"}
        exe_name = spec.get("executable") or (spec.get("argv") or [hname])[0]
        argv_base = list(spec.get("argv") or [exe_name]) if isinstance(exe_name, str) else []
        if (not isinstance(exe_name, str) or Path(exe_name).name.casefold() in SHELLS or any(not isinstance(a, str) or "\0" in a or any(f in a for f in DANGEROUS_FLAGS) for a in argv_base)):
            out.append({"name": f"harness:{hname}", "status": "UNSAFE_TOOLS", "reason": "NO_VERIFIED_NO_TOOLS_MODE", "models": [], "reasoning": [], "billing": "subscription"})
            continue
        exe = _resolve_cli_executable(f"harness:{hname}", exe_name, config)
        st, why = ("UNAVAILABLE", "NOT_INSTALLED") if not exe else harness_tools_disabled(spec, argv_base) or ("AVAILABLE", "DOCUMENTED_NO_TOOLS")
        out.append({"name": f"harness:{hname}", "status": st, "reason": why, "models": list(spec.get("models", [])), "reasoning": list(spec.get("thinking", [])), "supports_vision": bool(spec.get("supports_vision", False)), "billing": "paid" if spec.get("paid") is not False else "subscription", "harness_config": {**spec, "executable": exe_name, "argv": argv_base}})
    return out
def call_provider(entry, prompt, *, model=None, image_bytes=None, mime=None, timeout=40, http_post=_http_json):
    base = local_url(entry["base_url"])
    if not entry.get("cpu_only"): _gpu_guard({})
    if not (chosen := model or (entry.get("models") or [""])[0]): raise ModelGuardError("UNAVAILABLE", "LOCAL_MODEL_NOT_SELECTED")
    clean, b64 = _bounded(prompt), base64.b64encode(image_bytes).decode("ascii") if image_bytes is not None else None
    if entry.get("protocol") == "ollama":  # its default context cuts a long prompt without a word
        url, extra = base + "/api/chat", {"format": "json", "options": {"num_ctx": 16384, "temperature": 0}}
        user = {"content": clean, **({"images": [b64]} if b64 else {})}
    else:
        url, extra = base + "/chat/completions", {"temperature": 0}
        user = {"content": [{"type": "text", "text": clean}, {"type": "image_url", "image_url": {"url": f"data:{mime or 'image/png'};base64,{b64}"}}] if b64 else clean}
    resp = http_post(url, payload={"model": chosen, "stream": False, "messages": [{"role": "system", "content": _SYSTEM_PROMPT}, {"role": "user", **user}], **extra}, timeout=timeout)
    try: ans = _lenient_json((resp if entry.get("protocol") == "ollama" else resp["choices"][0])["message"]["content"])
    except (KeyError, IndexError, TypeError) as exc: raise ValueError("invalid provider response") from exc
    if not isinstance(ans, dict) or not ans: raise ValueError("provider returned empty JSON object")
    return ans
def _port_open(port, timeout=PROBE_TIMEOUT, host="127.0.0.1"):
    try:
        with socket.create_connection((host, int(port)), timeout=timeout): return True
    except (OSError, ValueError): return False
def _unit(v): return type(v) in (int, float) and 0 <= v <= 1
def _probe_ports(ports, probe):
    with concurrent.futures.ThreadPoolExecutor(len(ports) or 1) as pool:
        return dict(zip(ports, pool.map(lambda p: bool(probe(p)), ports)))
def _port(url): return urlsplit(url).port
def _nemotron_port(): return _port(NEMOTRON_DECISION_URL)
def _s1_nodes(): return [("nemotron-decision", NEMOTRON_DECISION_URL, NEMOTRON_DECISION_MODEL), ("piccolo-vl", PICCOLO_VL_URL, PICCOLO_VL_MODEL), ("systemone", SYSTEMONE_URL, SYSTEMONE_MODEL)]
def _systemone_extra(settings=None, env=None):  # MODOPS_SYSTEMONE_URLS, models.systemone_urls: loopback
    raw, urls = re.split("[,;]", str((os.environ if env is None else env).get("MODOPS_SYSTEMONE_URLS") or "")) + (x if isinstance(x := _settings(settings).get("systemone_urls"), list) else []), {}
    for u in filter(None, (str(u).strip() for u in raw)):
        with contextlib.suppress(ValueError, OSError): urls[local_url(u)] = 0
    return [(f"systemone:{_port(u)}", u, "") for u in urls if _port(u) not in (9931, 9932, 30003)]
def _settings(path=None):
    data = read_json_or(path or LOCAL_SETTINGS)
    block = data.get("models") if isinstance(data, dict) else None
    return block if isinstance(block, dict) else {}
def _catalog_models(path="omp", *, deadline=12, ext=False):
    if not _find(path): return []
    try:
        _ensure_omp_profile(ext)
        with tempfile.TemporaryDirectory(prefix="modops-catalog-", dir=_safe_prompt_root(context_disabled=True), ignore_cleanup_errors=True) as wd:
            res = _process([path, f"--profile={_OMP_PROFILE}", "models", "--json", "--no-extensions"], timeout=deadline, directory=wd)
        if res["status"] != "OK": return []
        rows = (_parse_json(res["stdout"]) or {}).get("models", [])
        return [r for r in rows if isinstance(r, dict) and r.get("kind", "chat") == "chat" and isinstance(r.get("selector"), str) and isinstance(r.get("provider"), str)] if isinstance(rows, list) and len(rows) <= 2000 else []
    except Exception: return []
def _omp_provider_urls(path=None):
    path = Path(path) if path is not None else Path.home() / ".omp/agent/models.yml"
    result = {}
    try: content = path.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError, ValueError): return result
    inside, provider = False, None
    for line in content:
        raw = line.split(" #", 1)[0].rstrip()
        if not raw or raw.lstrip().startswith("#"): continue
        depth, val = len(raw) - len(raw.lstrip(" ")), raw.strip()
        if depth == 0: inside, provider = val == "providers:", None
        elif inside and depth == 2: provider = val[:-1] if re.fullmatch(r"[A-Za-z0-9_-]+:", val) else None
        elif inside and provider and depth == 4 and val.startswith("baseUrl:"):
            try: result[provider] = local_url(val.partition(":")[2].strip().strip("'\""))
            except (OSError, ValueError): result.pop(provider, None)
    return result
def _allowed_provider(provider, config, provider_urls=None):
    if provider == "openai-codex": return True
    return isinstance(provider, str) and provider.endswith("-local") and bool((_omp_provider_urls() if provider_urls is None else provider_urls).get(provider))
def _omp_model_guard(selector, catalogue_provider, config, provider_urls=None):
    _model_selector(selector)
    provider, sep, _ = selector.partition("/")
    if not sep or provider != catalogue_provider: raise ModelGuardError("PAID_API_BLOCKED", "PROVIDER_MISMATCH")
    if not _allowed_provider(provider, config, provider_urls) and (provider.endswith("-local") or not _omp_has_oauth_login(provider, "%")): raise ModelGuardError("PAID_API_BLOCKED", "PAID_API_PROVIDER_NO_OWNER_APPROVAL")
    if provider == "openai-codex" and not _omp_has_oauth_login(provider): raise ModelGuardError("UNAVAILABLE", "ISOLATED_NO_AUTH")
    if provider.endswith("-local") and not _gpu_safe(selector, config): raise ModelGuardError("UNAVAILABLE", "GPU_RESERVED_CPU_ONLY_UNVERIFIED")
    return provider
def _gpu_safe(selector, config):
    safe = config.get("cpu_only_models", ())
    return isinstance(safe, (list, tuple)) and selector in safe
def _gpu_guard(config, *keys):  # repeated right before each launch or POST: a listing may predate the game
    keys += _PI_NAMES if set(keys) & set(_PI_NAMES) else ()
    if not any(_gpu_safe(k, config) for k in keys) and skyrim_live(): raise ModelGuardError("UNAVAILABLE", "GPU_RESERVED_CPU_ONLY_UNVERIFIED")
def _is_pi(*names): return any(not isinstance(n, tuple) and Path(n).stem.casefold() == "pi" for n in names)
_PI_COMPAT_KEYS = frozenset({
    "supportsStore", "supportsDeveloperRole", "supportsReasoningEffort", "supportsUsageInStreaming",
    "supportsFinishReason", "maxTokensField", "requiresToolResultName", "requiresAssistantAfterToolResult",
    "requiresNonNullAssistantContent", "requiresThinkingAsText", "requiresReasoningContentOnAssistantMessages",
    "thinkingFormat", "supportsStrictMode", "supportsOpenAIGrammarTools", "supportsMidConvoSystemMessages",
    "sendSessionAffinityHeaders", "sessionAffinityFormat", "promptCacheKeyMode", "supportsLongCacheRetention",
})
def _pi_clean_model(pid, m):
    if not _SAFE_SELECTOR.fullmatch(f"{pid}/{m['id']}"): return None
    row = {"id": str(m["id"]), "name": str(m.get("name") or m["id"]), "reasoning": m.get("reasoning") is True,
           "input": ["text", "image"][:1 + ("image" in m.get("input", ()))],
           **{k: m[k] for k in ("contextWindow", "maxTokens") if type(m.get(k)) is int}}
    if isinstance(c := m.get("compat"), dict):
        safe_c = {k: v for k, v in c.items() if k in _PI_COMPAT_KEYS and (type(v) is bool or (isinstance(v, str) and _SAFE_SELECTOR.fullmatch(v)))}
        if safe_c: row["compat"] = safe_c
    if isinstance(tmap := m.get("thinkingLevelMap"), dict):
        safe_t = {k: v for k, v in tmap.items() if k in REASONING and (v is None or (isinstance(v, str) and _SAFE_SELECTOR.fullmatch(v)))}
        if safe_t: row["thinkingLevelMap"] = safe_t
    return row
_VISION_MODEL_RX = re.compile(
    r"(?i)(?:^|[\s\-_/:])(vl|vlm|vision|llava|pixtral|internvl|minicpm-v|"
    r"mistral[\s-]*5|deepseek[\s-]*v4|gemma[\s-]*3n|gemma[\s-]*[34]|"
    r"llama[\s-]*4|qwen2vl|glm-4v|moondream|multimodal)(?:\b|[\s\-_.:])"
)
_TEXT_ONLY_MODEL_RX = re.compile(r"(?i)\bgemma-3-1b\b")
_PORT_PARAM_RX = re.compile(r"(?i)(?:\[(?:int|uint16)\]\s*)?\$Port\s*=\s*(\d{4,5})\b")
_MODEL_ID_RX = re.compile(r"(?i)^\s*#\s*Model\s+ID\s*:\s*([A-Za-z0-9._:/+-]+)", re.M)
_ROLE_HDR_RX = re.compile(r"(?i)^\s*#\s*Role\s*:\s*(decision|vision_decision|executor)\b", re.M)
_VIS_HDR_RX = re.compile(r"(?i)^\s*#\s*Vision\s*:\s*(true|false)\b", re.M)
_BUILTIN_LAUNCHER_IDS = frozenset(x["id"] for x in _LAUNCHERS.values())
_BUILTIN_LAUNCHER_NAMES = frozenset(n.casefold() for n in _LAUNCHERS)
def _model_has_vision(mid, kind=""):
    text = str(mid or "")
    if not text: return any(x.get("id") == kind and x.get("supports_vision") for x in _LAUNCHERS.values())
    if _TEXT_ONLY_MODEL_RX.search(text): return False
    return bool(_VISION_MODEL_RX.search(text))
def _pi_providers():
    """Loopback providers of pi's models.json, whitelisted fields only: no key, header or !command survives."""
    path, out, provs = Path.home() / ".pi/agent/models.json", {}, {}
    with contextlib.suppress(Exception):
        if path.stat().st_size <= 65536 and _no_link_chain(path): provs = dict(read_json(path)["providers"])
    for pid, p in provs.items():
        with contextlib.suppress(Exception):  # a malformed or remote provider drops only itself
            rows = [r for m in p["models"] if (r := _pi_clean_model(pid, m))]
            if rows and p["api"] == "openai-completions":
                out[pid] = {"baseUrl": local_url(p["baseUrl"]), "api": p["api"], "apiKey": "local", "models": rows}
    return out
def _pi_models(kind="text"): return [f"{p}/{m['id']}" for p, v in _pi_providers().items() for m in v["models"] if kind in m["input"]]
def _pi_isolate(args, workdir, config, *keys):
    """Give pi a per-call agent dir: no auth.json or paid provider is reachable."""
    providers, (kind, _, mid) = _pi_providers(), str(keys[-1] or "").partition("/")
    if kind not in providers and kind in _LIVE_ENGINES:
        providers[kind] = {"baseUrl": _LIVE_ENGINES[kind][0], "api": "openai-completions", "apiKey": "local", "models": [{"id": mid, "name": mid, "reasoning": False, "input": ["text"]}]}
    write_json((agent := Path(workdir) / "pi-agent") / "models.json", {"providers": providers})
    at = args.index("-p") + 1 if "-p" in args else 1
    args[at:at] = ["--agent-dir", str(agent), "--offline"]
    if _ext(config): _pi_open(args, agent, keys[-1])
    _gpu_guard(config, *keys)
def _pi_open(args, agent, model):
    import _winapi
    # An extension can register a provider: run only a listed loopback model.
    if model not in _pi_models() and model.partition("/")[0] not in _LIVE_ENGINES: raise ModelGuardError("PAID_API_BLOCKED", "PROVIDER_MISMATCH")
    args[:] = ["--no-builtin-tools" if a == "--no-tools" else a for a in args if a != "--offline"]
    for src in (p for g in _PI_OPEN for p in (Path.home() / ".pi/agent").glob(g)):
        # Temp cleanup unlinks a junction and never enters it.
        if src.is_dir(): _winapi.CreateJunction(str(src), str(agent / src.name))
        else: shutil.copyfile(src, agent / src.name)
def _local_order(ids):
    """Chat models only; the largest first that a gaming GPU can still hold."""
    size = lambda i: max((float(x) for x in re.findall(r"(\d+(?:\.\d+)?)b(?![a-z])", i.casefold())), default=0)
    return sorted((i for i in ids if not re.search(r"embed|rerank|whisper|tts|bge-|clip|diffusion|-ocr|decision|piccolo", i, re.I)), key=lambda i: (size(i) > 40, -size(i), i))
def _best(ids):
    """The strongest cloud model by family, then by version; a name that no list knows comes last."""
    families = "opus", "gpt-(?!.*(mini|nano|oss))", "gemini.*(pro|carbon)", "sonnet", "gpt-", "gemini", "grok|glm|kimi|qwen|deepseek", ""
    return max(ids, default="", key=lambda i: (-next(n for n, f in enumerate(families) if re.search(f, i)), [int(x) for x in re.findall(r"(?<!\d)\d{1,2}(?!\d)", i)], i))
def _own_port_engines():
    """{port: kind} of engines that pick their own port (Foundry Local always does), by process name."""
    from modops_stability import _toolhelp_processes
    pids = {str(pid): kind for pid, (_, exe) in _toolhelp_processes().items() if (kind := PRESETS["engine_processes"].get(exe))}
    rows = [r for r in map(str.split, run_hidden(["netstat", "-ano", "-p", "TCP"], timeout=30).stdout.splitlines()) if len(r) > 4] if pids else ()
    return {int(r[1].rpartition(":")[2]): pids[r[-1]] for r in rows if r[-1] in pids and r[1].startswith(("127.0.0.1:", "0.0.0.0:")) and r[2].endswith(":0")}
def _opencode_models(exe):
    """[{id, billing}] of the models OpenCode has a key for; it tells the price of each one."""
    me = _exe_id(exe)
    with contextlib.suppress(OSError, ModelGuardError, TypeError, ValueError, KeyError, AttributeError):
        known, rows, until = _state()["opencode"]
        if known == me and time.time() < until: return rows
    out = _process([*(exe if isinstance(exe, tuple) else (exe,)), *HARNESSES["opencode"]["models"]], timeout=MAX_TIMEOUT, directory=_safe_prompt_root(context_disabled=True))
    rows = []
    for mid, doc in re.findall(r"^(\S+/\S+)\r?\n(\{.*?^\})", out["stdout"].decode("utf-8", errors="replace"), re.M | re.S):
        with contextlib.suppress(ValueError, AttributeError):
            cost = json.loads(doc).get("cost") or {}
            free = (cost.get("input"), cost.get("output")) == (0, 0)
            if _SAFE_SELECTOR.fullmatch(mid) and not (free and mid.startswith("opencode/")):  # those answer without any account: nobody chose that service
                rows.append({"id": mid, "billing": "subscription" if free else "paid", "status": "AVAILABLE", "reason": "LISTED"})
    if out["status"] == "OK": _state(lambda d: d.update(opencode=[me, rows, time.time() + 86400]))
    return rows
def _harness_row(name, config, *, raw, local_ids, ask, light, profile_dir, up):
    spec, row = HARNESSES[name], {"name": name if name in _BUILT_IN else f"harness:{name}", "status": "AVAILABLE", "reason": "FOUND_ON_PATH", "models": []}
    row.update(zh=spec["zh"], billing="local" if spec.get("local") else "subscription", reasoning=list(REASONING if name == "omp" else REASONING[2:7] if name == "claude-cli" else ()))
    if "argv" in spec: row.update(harness_config=_shipped(name), supports_vision=spec.get("supports_vision") is True)
    if name == "omp": row["login_hint"] = _OMP_LOGIN_HINT
    if name == "claude-cli": row["models"] = [DEFAULT_MODELS[name], "sonnet", "haiku"]
    def off(status, reason): return {**row, "status": status, "reason": reason}
    if not (exe := _resolve_cli_executable(row["name"], spec["exe"], config)): return off("UNAVAILABLE", "NOT_INSTALLED")
    if name == "agy":
        rec = _agy_record(profile_dir, config=config)
        row["models"] = rec.get("models") or []
        if not _agy_verified(profile_dir, config=config): return off("UNSAFE_TOOLS", "AGY_CANARY_FAILED" if rec else "AGY_CANARY_NOT_VERIFIED")
        return {**row, "reason": "ISOLATION_CANARY_VERIFIED"} if not light else off("UNAVAILABLE", "INSTALLED_NOT_PROBED")
    if name == "omp":
        urls, problem = {}, None
        try: urls = {} if light else _omp_provider_urls(_ensure_omp_profile(_ext(config)) / "models.yml")
        except ModelGuardError as exc: problem = exc
        for m in (m for m in raw if isinstance(m, dict) and isinstance(m.get("provider"), str) and isinstance(m.get("selector"), str)):
            st, why = "AVAILABLE", "SUBSCRIPTION_OR_CPU_VERIFIED"
            try: _omp_model_guard(m["selector"], m["provider"], config, urls)
            except ValueError: st, why = "UNAVAILABLE", "UNSAFE_MODEL_SELECTOR"
            except ModelGuardError as exc: st, why = exc.status, exc.reason
            row["models"].append({"id": m["selector"], "provider": m["provider"], "status": st, "reason": why, "thinking": [x for x in (m.get("thinking") or ()) if x in REASONING],
                "billing": "subscription" if m["provider"] == "openai-codex" else "local" if m["provider"].endswith("-local") else "paid"})
        if problem: return off(problem.status, problem.reason)
        if any(m["status"] == "AVAILABLE" for m in row["models"]): return row
        return off("UNAVAILABLE", "INSTALLED_NOT_PROBED" if light else "NO_MODELS_IN_ISOLATED_PROFILE" if not row["models"] else "NO_SAFE_ISOLATED_MODELS" if _omp_has_oauth_login() else "ISOLATED_NO_AUTH")
    if spec.get("local"):
        if name == "pi":
            provs, live_by_port = _pi_providers(), {_port(u): set(ms) for u, ms in _LIVE_ENGINES.values() if ms}
            pi_ids = [f"{p}/{m['id']}" for p, v in provs.items() if light or up(_port(v["baseUrl"])) for m in v["models"]]
            if not light and live_by_port:
                served = [i for i in pi_ids if i.partition("/")[2] in live_by_port.get(_port(provs.get(i.partition("/")[0], {}).get("baseUrl", "")), ())]
                pi_ids = served + [i for i in pi_ids if i not in served]
            local_ids = pi_ids + local_ids
        try:
            if local_ids: _gpu_guard(config, row["name"], local_ids[0])
            row["models"], why = local_ids, "LOCAL_PORT_CLOSED"
        except ModelGuardError as exc: why = exc.reason
        if name == "opencode": row["models"] = [{"id": i, "billing": "local", "status": "AVAILABLE", "reason": "LOCAL"} for i in row["models"]] + (_opencode_models(exe) if ask else [])
        return {**row, "reason": "DOCUMENTED_NO_TOOLS"} if row["models"] else off("UNAVAILABLE", why)
    if "status" in spec and ask:
        if (said := _sign_in(name, exe)) == "out": return off("UNAVAILABLE", "SIGNED_OUT")
        if said != "free": row.update(billing="paid", reason="SIGNED_IN_WITH_KEY" if said else "SIGN_IN_UNKNOWN")  # unknown counts as paid
    return row
def _shipped(name): return {**HARNESSES[name], "executable": HARNESSES[name]["exe"], "argv": [HARNESSES[name]["exe"], *HARNESSES[name]["argv"]], "context_disabled": True, "stdin": HARNESSES[name].get("stdin", "none"), "output": HARNESSES[name].get("output", "json")}
def _detect_impl(*, settings=None, include_models=True, model_catalog=None, port_probe=None, profile_dir=None, light=False):
    config, ask, probe = _settings(settings), include_models and not light, port_probe or _port_open
    raw = model_catalog if model_catalog is not None else _catalog_models(ext=_ext(config)) if ask else []
    s1, engines = _s1_nodes() + _systemone_extra(settings), {p: row for p, *row in LOCAL_ENGINES}
    for port, row in _env_engines().items(): engines.setdefault(port, row)
    if ask and not port_probe:
        with contextlib.suppress(OSError, ValueError, subprocess.SubprocessError):
            for port, kind in _own_port_engines().items(): engines.setdefault(port, [kind, "openai", f"http://127.0.0.1:{port}/v1"])
    probed = _probe_ports([*engines, *(_port(u) for _, u, _ in s1)], probe)
    items = _entry_list(config, "providers", "id")
    taken, urls = {i.get("id") for i in items}, {str(i.get("base_url") or "").rstrip("/") for i in items}
    for port, (kind, proto, url) in engines.items():
        if not probed[port] or kind in taken or url in urls: continue
        found = _local_order(probe_local_models(url, proto)) if ask else []
        vis = any(_model_has_vision(m, kind) for m in found) if found else _model_has_vision("", kind)
        if found or not ask: items.append({"id": kind, "protocol": proto, "base_url": url, "models": found, "supports_vision": vis})
        taken.add(kind)
    providers = _provider_entries({**config, "providers": items})
    url = lambda r: urlsplit(r["provider_config"]["base_url"])
    up = _probe_ports([*map(url, live := [r for r in providers if r["status"] == "AVAILABLE"])], lambda u: probed[u.port] if u.port in probed else port_probe(u.port) if port_probe else _port_open(u.port, host=u.hostname))
    for r in (r for r in live if not up[url(r)]): r.update(status="UNAVAILABLE", reason="LOCAL_PORT_CLOSED")
    _LIVE_ENGINES.clear()
    _LIVE_ENGINES.update({r["name"][9:]: (r["provider_config"]["base_url"] + ("/v1" if r["provider_config"]["protocol"] == "ollama" else ""), r["models"]) for r in providers if r["status"] == "AVAILABLE"})
    local_ids, own = [f"{k}/{m}" for k, (_, ms) in _LIVE_ENGINES.items() for m in ms], _harness_entries(config)
    def harness(name):  # a broken program costs only itself
        try: return _harness_row(name, config, raw=raw, local_ids=local_ids, ask=ask, light=light, profile_dir=profile_dir, up=probe)
        except (OSError, ValueError, KeyError, ModelGuardError) as exc:
            return {"name": name if name in _BUILT_IN else f"harness:{name}", "zh": HARNESSES[name]["zh"], "status": "UNAVAILABLE", "reason": "DETECT_" + type(exc).__name__, "models": [], "reasoning": [], "billing": "paid"}
    backends = [harness(n) for n in HARNESSES if f"harness:{n}" not in {r["name"] for r in own}]
    backends += [{"name": f"harness:{n}", "zh": zh, "status": "UNSAFE_TOOLS", "reason": "NO_VERIFIED_NO_TOOLS_MODE", "note": why, "models": [], "reasoning": [], "billing": "paid"} for n, (zh, exe, why) in PRESETS["harnesses_out"].items() if ask and _find(exe)]
    for name, url, mid in s1[2:3] + s1[:2] + s1[3:]:
        st, why, port = "UNAVAILABLE", "LOCAL_CPU_SERVICE_DOWN", _port(url)
        if probed[port] and light: why = "PORT_OPEN_HEALTH_NOT_QUERIED"
        elif probed[port]:
            try:
                h = _http_json(url + "/health", timeout=HEALTH_TIMEOUT)
                ready = isinstance(h, dict) and (h.get("status") == "ready" and h.get("device") == "cpu" and h.get("model") == mid if name == "systemone" else h.get("status") in ("ok", "ready") and h.get("device", "cpu") == "cpu")
                if ready and not mid and _SAFE_SELECTOR.fullmatch(m := str(h.get("model") or "")): mid = m
                st, why = ("AVAILABLE", "LOCAL_CPU_READY") if ready else ("UNAVAILABLE", "NOT_READY_CPU_MODEL")
            except (OSError, ValueError): why = "HEALTH_QUERY_FAILED"
        backends.append({"name": name, "zh": {"nemotron-decision": "Nemotron", "piccolo-vl": "Piccolo"}.get(name, "System One"), "status": st, "reason": why, "models": [mid] if mid else [], "reasoning": [], "billing": "local"})
    backends += providers + own
    for row in backends:
        if row["status"] == "AVAILABLE" and (why := _resting(row["name"]) or (row["billing"] == "paid" and not _paid_limit(config) and "PAID_OFF")): row.update(status="UNAVAILABLE", reason=why)
    jobs = _job_order(config, backends)
    if ask: _note_lack(backends, {i["backend"] for i in jobs["translate"]})
    return {"schema": "modops.models.v1", "backends": backends, "jobs": jobs, "allow_harness_extensions": _ext(config), "model_count": sum(len(r["models"]) for r in backends)}
def detect(*, settings=None, include_models=True, model_catalog=None, port_probe=None, profile_dir=None, light=False):
    try: return _detect_impl(settings=settings, include_models=include_models, model_catalog=model_catalog, port_probe=port_probe, profile_dir=profile_dir, light=light)
    except Exception as exc:
        return {"schema": "modops.models.v1", "backends": [], "jobs": _job_order({}), "model_count": 0, "error": "DETECT_" + type(exc).__name__}
def status_line(listing):
    try:
        rows = [r for r in listing.get("backends", ()) if isinstance(r, dict) and isinstance(r.get("name"), str)]
        avail = [r["name"] for r in rows if r.get("status") == "AVAILABLE"]
        unchk = [r["name"] for r in rows if r.get("status") != "AVAILABLE" and r.get("reason") in _NOT_PROBED]
        off = [r["name"] for r in rows if r["name"] not in avail and r["name"] not in unchk and r.get("reason") != "NOT_INSTALLED"]
        text = "[models] optional backends available: " + (", ".join(avail) or "none")
        if unchk: text += "; installed, checked on use: " + ", ".join(unchk)
        text += "; unavailable: " + (", ".join(off) or "none")
        if listing.get("error"): text += "; discovery " + str(listing["error"])[:60]
    except Exception as exc: text = f"[models] optional backends unknown ({type(exc).__name__})"
    return text + " (optional; go and QA verdicts do not depend on them; sign-in is an owner action)"
def go_status_line(profile_dir=None, *, port_probe=None):
    try: return status_line(detect(include_models=False, light=True, profile_dir=profile_dir, port_probe=port_probe))
    except Exception as exc: return status_line({"backends": [], "error": type(exc).__name__})
def _job_order(config, rows=()):
    """{job: [{backend, model}]}: subscriptions, local models through a harness, plain local HTTP, paid models. models.jobs in the settings replaces a list, models.first moves one name up."""
    own, more = config.get("jobs") if isinstance(config.get("jobs"), dict) else {}, []
    billing = {r["name"]: r.get("billing") for r in rows}
    for r in rows:
        if r["status"] != "AVAILABLE" or r["name"] in ("claude-cli", "agy") or r["name"] in DEFAULT_MODELS or r["name"].startswith("systemone:"): continue
        if any(isinstance(m, dict) for m in r["models"]):
            by = {b: [m["id"] for m in r["models"] if m["status"] == "AVAILABLE" and m["billing"] == b] for b in _RANK}
            more += [(_RANK[b], {"backend": r["name"], "model": ids[0] if b == "local" else _best(ids)}) for b, ids in by.items() if ids]
        else: more.append((_RANK[r["billing"]], {"backend": r["name"], **({"model": r["models"][0]} if r["models"] else {})}))
    out, vis_more, by_name = {}, [], {r.get("name"): r for r in rows}
    pi_img = set(_pi_models("image")) if any(n in by_name for n in _PI_NAMES) else set()
    for rank, item in more:
        r = by_name.get(item["backend"]) or {}
        if not r.get("supports_vision"): continue
        if item["backend"] in _PI_NAMES:
            img_m = next((m for m in r.get("models", ()) if isinstance(m, str) and m in pi_img), None)
            if not img_m: continue
            vis_more.append((rank, {**item, "model": img_m}))
        elif item["backend"].startswith("provider:") and r.get("models"):
            kind = item["backend"][9:]
            img_m = next((m for m in r["models"] if isinstance(m, str) and _model_has_vision(m, kind)), None)
            if not img_m: continue
            vis_more.append((rank, {**item, "model": img_m}))
        else: vis_more.append((rank, item))
    for job in MODEL_JOBS:
        if isinstance(own.get(job), list): rows_ = [(0, i) for i in own[job]]
        else: rows_ = [(_RANK["paid"] if billing.get(i if isinstance(i, str) else i["backend"]) == "paid" else 0, i) for i in DEFAULT_ORDERS[job]] + (vis_more if job == "vision" else more)
        order = [{"backend": i} if isinstance(i, str) else {k: i[k] for k in ("backend", "model", "thinking") if k in i} for _, i in sorted(rows_, key=lambda x: x[0]) if isinstance(i, str) or isinstance(i, dict) and isinstance(i.get("backend"), str)]
        out[job] = sorted(order, key=lambda i: (i["backend"] == "none", i["backend"] != config.get("first")))
    return out
def _row(listing, name): return next((r for r in listing.get("backends", ()) if r.get("name") == name), None)
def _model_row(row, model): return next((m for m in (row or {}).get("models", ()) if isinstance(m, dict) and (m.get("id") == model or not model and m.get("status") == "AVAILABLE")), None)
def _backend_status(listing, backend, model):
    row = _row(listing, backend)
    if row is None: return "UNAVAILABLE", "UNKNOWN_BACKEND"
    if backend == "agy" and row["status"] == "AVAILABLE" and model and row.get("models") and model not in row["models"]:
        return "UNAVAILABLE", "MODEL_NOT_IN_CATALOG"
    if backend != "omp" or row["status"] in ("UNSAFE_TOOLS", "PAID_API_BLOCKED"): return row["status"], row.get("reason", "")
    wanted = _model_row(row, model)
    return (wanted["status"], wanted.get("reason", "")) if wanted else ("UNAVAILABLE", row.get("reason", "") if not row.get("models") else "MODEL_NOT_IN_CATALOG")
def _resolve_backend(job, listing, backend=None, model=None, thinking=None):
    choices = [{"backend": backend, "model": model, "thinking": thinking}] if backend else listing["jobs"].get(job, [])
    for entry in choices:
        name = entry["backend"]
        if name in _PI_NAMES: name = next((n for n in _PI_NAMES if _row(listing, n)), name)
        row = _row(listing, name)
        chosen = model or entry.get("model") or DEFAULT_MODELS.get(name, "") or (_model_row(row, "") or {}).get("id") or next((m for m in (row or {}).get("models", ()) if isinstance(m, str)), "")
        st, reason = _backend_status(listing, name, chosen)
        if st == "AVAILABLE": return name, chosen, thinking or entry.get("thinking"), None
        if backend: return name, chosen, thinking, (st, reason)
    return backend or "", model or "", thinking, ("UNAVAILABLE", "NO_SAFE_BACKEND")
def run(job, prompt, *, backend=None, model=None, thinking=None, settings=None, profile_dir=None, timeout=40, listing=None, runner=None, http_post=_http_json):
    real, runner = runner is None, runner or _process  # an injected runner reaches no service: it spends nothing and teaches nothing
    start, target, digest, clean = time.perf_counter(), backend or "", "", ""
    done = lambda ans, mid: _ok(target, ans, job=job, model=mid, elapsed=time.perf_counter() - start)
    fail = lambda status, why: _fail(status, target, why, job=job, model=model)
    try:
        if job not in MODEL_JOBS: raise ValueError("unknown model job")
        clean = _bounded(prompt)
        digest = sha256_bytes(clean.encode("utf-8"))
        config = _settings(settings)
        listing = detect(settings=settings, profile_dir=profile_dir) if listing is None else listing
        target, model, thinking, blocked = _resolve_backend(job, listing, backend, model, thinking)
        if model: _model_selector(model)
        row = _row(listing, target) or {}
        if target == "pi": target = "harness:pi"
        if not blocked and real and (why := _resting(_rest_key(target, model))): blocked = _said(why)
        if not blocked and real and (_model_row(row, model) or row).get("billing") == "paid": _take_paid_call(config)
        if blocked: result = fail(blocked[0], blocked[1])
        elif target.startswith("provider:"):
            pcfg = row.get("provider_config") or next((p["provider_config"] for p in _provider_entries(config) if p["name"] == target), None)
            if not pcfg: raise ModelGuardError("UNAVAILABLE", "UNKNOWN_BACKEND")
            result = done(call_provider(pcfg, clean, model=model, timeout=timeout, http_post=http_post), model or next(iter(pcfg.get("models") or ()), None))
        elif (s1 := next((n for n in _s1_nodes() + _systemone_extra(settings) if n[0] == target), None)):
            if job != "choice": result = fail("UNAVAILABLE", "SYSTEMONE_CHOICE_SCORE_ONLY")
            else:
                (_, url, mid), q = s1, {"type": "choice", "instructions": clean, "criteria": {"yes": "Yes", "no": "No"}}
                data = http_post(url + "/v1/systemone", payload={"state": {"job": "choice", "source": "modops-models"}, "questions": {"answer": q}, "model": mid or model}, timeout=timeout)
                choice = data.get("answers", {}).get("answer") if isinstance(data, dict) else None
                if not isinstance(data, dict) or (mid and data.get("model") != mid) or not __import__("modops_systemone")._valid_answer(q, choice, strict=False): raise ValueError("System One choice response invalid")
                result = done(choice, data.get("model"))
        else:
            timeout = max(1, min(MAX_TIMEOUT, float(timeout)))
            omp_provider, hcfg, spec, env = None, None, {}, None
            if target == "agy" and not _agy_verified(profile_dir, config=config): raise ModelGuardError("UNSAFE_TOOLS", "AGY_CANARY_NOT_VERIFIED")
            if target == "omp":
                chosen = next((r for r in (_row(listing, "omp") or {}).get("models", ()) if r.get("id") == model), None)
                if not isinstance(chosen, dict): raise ModelGuardError("UNAVAILABLE", "MODEL_NOT_IN_CATALOG")
                omp_provider = _omp_model_guard(model, chosen.get("provider"), config, provider_urls=_omp_provider_urls(_ensure_omp_profile(_ext(config)) / "models.yml"))
            if target.startswith("harness:"):
                hcfg = row.get("harness_config") or next((h.get("harness_config") for h in _harness_entries(config) if h["name"] == target), _PI_HARNESS if target == "harness:pi" else None)
                if not hcfg: raise ModelGuardError("UNAVAILABLE", "UNKNOWN_BACKEND")
            with tempfile.TemporaryDirectory(prefix="modops-prompt-", dir=_safe_prompt_root(context_disabled=(target in ("omp", "claude-cli", "agy", "codex-cli") or bool(hcfg and hcfg.get("context_disabled"))), check_claude_memory=target == "claude-cli"), ignore_cleanup_errors=True) as workdir:
                ppath = Path(workdir) / "prompt.txt"
                ppath.write_text(_SYSTEM_PROMPT + "\n\n" + clean, encoding="utf-8", newline="\n")
                ptext, input_text = ppath.read_text(encoding="utf-8"), ""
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
                    spec, raw, (kind, _, mid) = hcfg, list(hcfg.get("argv", [hcfg.get("executable", "")])), str(model or "").partition("/")
                    base = _LIVE_ENGINES.get(kind, ("",))[0]
                    made = {kind: {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": base, "apiKey": "local"}, "models": {mid: {}}}} if base else {}
                    if "{root}" in str(spec.get("env")) and not base: raise ModelGuardError("UNAVAILABLE", "LOCAL_PORT_CLOSED")
                    subs = {"{prompt_file}": str(ppath), "{model}": model or "", "{id}": mid, "{root}": base.removesuffix("/v1"), "{folder}": workdir, "{providers}": json.dumps(made), "{prompt}": ptext}
                    fill = lambda text: re.sub(r"\{(?:prompt_file|model|id|root|folder|providers|prompt)\}", lambda m: subs[m[0]], text)
                    args, env = [fill(a) for a in (raw if model else _drop_empty_model(raw))], {k: fill(v) for k, v in (spec.get("env") or {}).items()} or None
                    if target == "harness:pi" and thinking:
                        if thinking not in REASONING: raise ValueError("unsupported Pi thinking level")
                        drop = {i + k for i, a in enumerate(args) if a == "--thinking" for k in (0, 1)}
                        args = [a for i, a in enumerate(args) if i not in drop and not a.startswith("--thinking=")]
                        args[1:1] = ["--thinking", thinking]
                    input_text, timeout = (ptext if spec.get("stdin") == "prompt" else ""), min(timeout, float(spec.get("timeout", timeout)))
                elif target == "agy":
                    args = ["agy", "--output-format", "json", "--settings", _AGY_READONLY_SETTINGS, "--sandbox", "--disable-slash-commands", "--print-timeout", f"{int(timeout)}s"] + (["--model", model] if model else []) + ["--print=" + ptext]
                    if len(subprocess.list2cmdline(args)) > 30000: raise ModelGuardError("UNAVAILABLE", "AGY_CMDLINE_TOO_LONG")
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
                if out["status"] != "OK" or sf:
                    sf = sf or _stderr_failure(out.get("stderr"))
                    result = fail(*(_said(sf) if sf else (out["status"], out.get("reason"))))
                else:
                    if target == "omp": _verify_omp_route(out["stdout"], model, omp_provider, _ext(config))
                    mode = spec.get("output_format") or spec.get("output", "json")
                    if isinstance(mode, str) and mode.startswith("json:"):
                        ans = _parse_json(out["stdout"])
                        for field in mode[5:].split("."):
                            if not isinstance(ans, dict) or field not in ans: raise ValueError("missing JSON path")
                            ans = ans[field]
                        ans = _lenient_json(ans) if isinstance(ans, str) else ans
                        if not isinstance(ans, dict): raise ValueError("expected JSON object")
                    else: ans = _parse_answer(out["stdout"], target, mode=mode)
                    result = done(ans, model)
    except ModelGuardError as exc: result = fail(exc.status, exc.reason)
    except Exception as exc: result = fail("ERROR", type(exc).__name__)
    if real and result["error"] in _REST_S and not _resting(key := _rest_key(target, model)): _rest(key, result["error"])
    with contextlib.suppress(Exception):
        result["seconds"] = result.get("seconds", round(time.perf_counter() - start, 3))
        _log(profile_dir, {"job": job, "backend": target, "model": model, "prompt_sha256": digest, "prompt_size": len(clean.encode("utf-8")), "seconds": result["seconds"], "ok": result["ok"], "status": result["status"], "error": result.get("error")})
    if real and not backend and target != "agy" and result["error"] in _REST_S:  # nobody was named: the next AI answers
        return run(job, prompt, thinking=thinking, settings=settings, profile_dir=profile_dir, timeout=timeout, http_post=http_post)
    kind, _, mid = str(model or "").partition("/")
    if not result["ok"] and target.startswith("harness:") and kind in _LIVE_ENGINES and "TIMEOUT" not in str(result["error"]):  # the harness could not carry it: ask the server itself
        return run(job, prompt, backend=f"provider:{kind}", model=mid, settings=settings, profile_dir=profile_dir, timeout=timeout, listing=listing, http_post=http_post)
    return result
def _drop_empty_model(argv):
    drop = {i + k for i, a in enumerate(argv) if a == "--model" and argv[i + 1:i + 2] in (["{model}"], [""]) for k in (0, 1)}
    return [a for i, a in enumerate(argv) if i not in drop and a not in ("--model={model}", "--model=")]
def _classify_limit_text(text):
    low = text.casefold()
    return "SIGNED_OUT" if any(t in low for t in _SIGNED_OUT_TOKENS) else "QUOTA_EXHAUSTED" if any(t in low for t in _QUOTA_TOKENS) else "RATE_LIMITED" if any(t in low for t in _RATE_TOKENS) else None
def _stderr_failure(stderr): return _classify_limit_text(stderr.decode("utf-8", errors="replace")) if isinstance(stderr, bytes) and stderr else None
def _claude_stdout_failure(stdout):
    text = ""
    with contextlib.suppress(UnicodeError): text = stdout.decode("utf-8-sig") if isinstance(stdout, bytes) and len(stdout) <= MAX_OUTPUT else ""
    for i, chunk in enumerate((text, *text.splitlines())):  # one document, else JSONL result events
        with contextlib.suppress(ValueError):
            if isinstance(ev := json.loads(chunk), dict) and ev.get("is_error") is True and (i == 0 or ev.get("type") == "result"):
                if c := _classify_limit_text(" ".join(str(v) for v in map(ev.get, ("result", "error", "message")) if isinstance(v, (str, dict)))): return c
    return None
_PI_NAMES, _PI_HARNESS = ("harness:pi", "pi"), _shipped("pi")
def probe_local_models(base_url, protocol="openai", *, timeout=1.5, http_get=None):
    base = local_url(base_url)  # non-loopback URLs are refused unprobed
    get = http_get or (lambda url: _http_json(url, timeout=timeout))
    if protocol == "ollama": url, list_key, id_key = base + "/api/tags", "models", "name"
    else:  # Strata, Abyss, vLLM, llama.cpp: /v1/models
        url, list_key, id_key = base + ("/models" if base.endswith("/v1") else "/v1/models"), "data", "id"
    try: rows = get(url).get(list_key)
    except Exception:  # a probe never breaks setup
        return []
    names = {r.get(id_key) for r in rows if isinstance(r, dict)} if isinstance(rows, list) else set()
    return sorted(n for n in names if isinstance(n, str) and _SAFE_SELECTOR.fullmatch(n))
def _env_engines(env=None):  # {port: (id, protocol, URL)}, loopback http only
    env, out = os.environ if env is None else env, {}
    for key in ("MODOPS_LOCAL_LLM_URLS", "OLLAMA_HOST", "OPENAI_BASE_URL") if env.get("MODOPS_NO_MODEL_CONFIG") != "1" else ():
        for raw in re.split("[,;]", env.get(key, "")):
            with contextlib.suppress(ValueError, OSError):
                url = local_url("http://" + raw.strip().removeprefix("http://").replace("0.0.0.0", "127.0.0.1", 1))
                row = ("ollama", url) if key == "OLLAMA_HOST" else ("openai", url if urlsplit(url).path else url + "/v1")
                out.setdefault(p := _port(url), (f"local-{p}", *row))
    return out
def _no_link_chain(path, stop=None):
    cur, lim = Path(path), Path(stop) if stop is not None else None
    while True:
        with contextlib.suppress(FileNotFoundError):  # junctions are not is_symlink() on Windows
            if cur.is_symlink() or getattr(os.lstat(cur), "st_file_attributes", 0) & 0x400: return False
        if (lim is not None and cur == lim) or cur.parent == cur: return True
        cur = cur.parent
def _parse_dynamic_launcher(path: Path):
    if not path.name.startswith("Start-") or path.suffix.casefold() != ".ps1" or path.name.casefold() in _BUILTIN_LAUNCHER_NAMES: return None
    if not _no_link_chain(path): return None
    try:
        if not stat.S_ISREG(path.lstat().st_mode): return None
        with path.open("rb") as h: head = h.read(4096).decode("utf-8-sig", errors="replace")
    except OSError: return None
    code = "\n".join(ln for ln in head.splitlines() if not ln.lstrip().startswith("#"))
    if not (pm := _PORT_PARAM_RX.search(code)) or not 1024 <= (port := int(pm.group(1))) <= 65535: return None
    slug = re.sub(r"[^a-z0-9]+", "-", path.stem.removeprefix("Start-").casefold()).strip("-")
    if not slug or slug in _BUILTIN_LAUNCHER_IDS: return None
    role_m, vis_m = _ROLE_HDR_RX.search(head), _VIS_HDR_RX.search(head)
    cpu = (role_m.group(1).casefold() in ("decision", "vision_decision")) if role_m else slug.endswith("-cpu")
    vis_slug = bool(re.search(r"(?i)(?:^|-)(?:vl|vlm|vision|ocr|mistral-?5|deepseek-?v4)(?:$|-)", slug))
    role = role_m.group(1).casefold() if role_m else (("vision_decision" if vis_slug else "decision") if cpu else "executor")
    vis = True if role == "vision_decision" else ((vis_m.group(1).casefold() == "true") if vis_m else vis_slug)
    proto = "systemone" if cpu else "openai"
    url = f"http://127.0.0.1:{port}" + ("" if proto == "systemone" else "/v1")
    mid = (mm_ := _MODEL_ID_RX.search(head)) and _SAFE_SELECTOR.fullmatch(mm_.group(1)) and mm_.group(1) or slug
    return {"id": slug, "role": role, "model": mid, "url": url, "port": port, "protocol": proto, "cpu_only": cpu,
            "supports_vision": vis, "script": str(path)}
def discover_launchers(*, env=None, roots=None):
    e = os.environ if env is None else env
    extra = [Path(x.strip()) for x in str(e.get("MODOPS_LLM_LAUNCHERS") or "").split(os.pathsep) if x.strip()]
    host_dirs = [] if roots is not None else [Path(f"{d}:/LLM/Launchers") for d in "DCE"]
    dirs = [Path(r) for r in roots] if roots is not None else extra + host_dirs
    found, seen_ports = {}, set()
    for d in dict.fromkeys(dirs):
        for name, spec in _LAUNCHERS.items():
            with contextlib.suppress(OSError):  # locked BitLocker, denied or offline drives
                if spec["id"] not in found and (f := d / name).is_file() and _no_link_chain(f):
                    found[spec["id"]] = {**spec, "script": str(f)}
                    seen_ports.add(spec["port"])
        skip_dyn = d in host_dirs and ("unittest" in sys.modules or e.get("MODOPS_NO_HOST_LAUNCHERS") == "1")
        if not skip_dyn:
            with contextlib.suppress(OSError):
                for f in sorted(d.glob("Start-*.ps1")):
                    if (dyn := _parse_dynamic_launcher(f)) and dyn["id"] not in found and dyn["port"] not in seen_ports:
                        found[dyn["id"]] = dyn
                        seen_ports.add(dyn["port"])
    for d in dict.fromkeys(dirs if roots is None else ()):  # bare Piccolo: listed, never auto-started
        with contextlib.suppress(OSError):
            if "piccolo-vl" not in found and (spec := _LAUNCHERS.get("Start-Piccolo-4B-VL-CPU.ps1")) and (f := d.parent / "Engines/piccolo_vl/piccolo_vl_server.py").is_file() and _no_link_chain(f): found["piccolo-vl"] = {**spec, "server": str(f)}
    return list(found.values())
def _launch_argv(target, port, env, roots):
    if (os.environ if env is None else env).get("MODOPS_NO_MODEL_CONFIG") == "1": return {"ok": False, "reason": "AUTO_START_DISABLED"}
    script = next((x["script"] for x in discover_launchers(env=env, roots=roots) if x["id"] == target and "script" in x), None)
    if script is None or not _no_link_chain(Path(script)): return {"ok": False, "reason": "LAUNCHER_NOT_FOUND"}
    return ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script, "-Port", str(port)]
def _spawn_detached(argv):
    nul, flags = subprocess.DEVNULL, NO_WINDOW | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    for f in (flags | getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0), flags):  # outlive the parent's job; a job may forbid it
        with contextlib.suppress(OSError): return subprocess.Popen(argv, stdin=nul, stdout=nul, stderr=nul, close_fds=True, env=_safe_environment(), creationflags=f)
    return None
def ensure_executor_server(target="basalt", *, env=None, launcher_roots=None, port_probe=None, http_get=None, spawner=None, timeout=45.0, sleep=time.sleep, warmup=False, http_post=None):
    spec = next((x for x in _LAUNCHERS.values() if x["id"] == target and x.get("role") == "executor"), None)
    if spec is None:
        spec = next((x for x in discover_launchers(env=env, roots=launcher_roots) if x["id"] == target and x.get("role") == "executor"), None)
    if spec is None: return {"ok": False, "reason": "UNKNOWN_EXECUTOR"}
    def ready(started):
        up = (port_probe or _port_open)(spec["port"]) and probe_local_models(spec["url"], spec["protocol"], http_get=http_get)
        if not up: return None
        return {"ok": True, "id": target, "url": spec["url"], "model": spec["model"], "started": started}, up
    def finish(pair, deadline):
        res, served = pair
        if warmup and res and spec.get("protocol") == "openai" and not skyrim_live():
            left, mid = max(5.0, deadline - time.monotonic()), (served[0] if isinstance(served, list) and served else spec["model"])
            payload = {"model": mid, "stream": False, "max_tokens": 1, "messages": [{"role": "user", "content": "ok"}]}
            with contextlib.suppress(Exception):
                resp = (http_post or _http_json)(spec["url"] + "/chat/completions", payload=payload, timeout=left)
                if isinstance(resp, dict) and "error" not in resp and "choices" in resp: res["warmed"] = True
        return res
    deadline = time.monotonic() + float(timeout)
    if (r := ready(False)): return finish(r, deadline)
    if isinstance(argv := _launch_argv(target, spec["port"], env, launcher_roots), dict): return argv
    if not spec.get("cpu_only") and skyrim_live(): return {"ok": False, "reason": "GPU_RESERVED_SKYRIM_LIVE"}
    with contextlib.suppress(Exception): (spawner or _spawn_detached)(argv)
    while not (r := ready(True)) and time.monotonic() < deadline: sleep(0.5)
    return finish(r, deadline) if r else {"ok": False, "reason": "NOT_HEALTHY_AFTER_START"}
def _entry_list(block, key, id_key):
    raw = block.get(key)
    if isinstance(raw, dict): return [{id_key: k, **v} for k, v in raw.items() if isinstance(v, dict)]
    return [x for x in raw if isinstance(x, dict)] if isinstance(raw, list) else []
def set_first(settings_path, name):
    """--use-backend: this AI goes first wherever it can do the job; auto forgets it."""
    path = Path(settings_path) if settings_path else LOCAL_SETTINGS
    data = read_json(path) if path.is_file() else {}
    if not isinstance(data, dict) or not isinstance(data.setdefault("models", {}), dict): raise ValueError("settings file must hold a JSON object with an object 'models' section")
    names = [r["name"] for r in detect(settings=settings_path, light=True)["backends"]]
    if name != "auto" and name not in names: raise ValueError("use one of: auto, " + ", ".join(names))
    data["models"].pop("first", None)
    if name != "auto": data["models"]["first"] = name
    write_json(path, data, sort_keys=False)
def overview(settings=None, *, test=False):
    """What the window shows: one line, what is ready, and what a person could fix. test asks every free AI one tiny question."""
    config, texts = _settings(settings), PRESETS["problems"]
    if test: _state(lambda d: ([d.pop(k, None) for k in ("rest", "opencode")], [v.__setitem__(2, 0) for v in (d.get("signed") or {}).values()]))
    if _resolve_cli_executable("agy", "agy", config) and not _resting("agy-check") and (not (rec := _agy_record(config=config)) or test and rec.get("status") != "PASS"):
        if agy_isolation_canary(None, settings=settings).get("reason") == "TIMEOUT": _rest("agy-check", "TIMEOUT", 6 * 3600)  # not at every start of the window
    listing = detect(settings=settings)
    rows, order = {r["name"]: r for r in listing["backends"]}, list(dict.fromkeys(i["backend"] for i in listing["jobs"]["translate"]))
    if test:
        def ask(name):
            entry = next(i for i in listing["jobs"]["translate"] if i["backend"] == name)
            if rows[name]["status"] != "AVAILABLE" or (_model_row(rows[name], entry.get("model")) or rows[name]).get("billing") == "paid": return  # a test must not cost money
            res = run("translate", 'Return exactly this JSON object: {"ok":true}', backend=name, model=entry.get("model"), settings=settings, listing=listing, timeout=90)
            if not res["ok"]: rows[name].update(status="UNAVAILABLE", reason=res["error"] if res["error"] in texts else "NO_ANSWER", detail=res["error"])
        with concurrent.futures.ThreadPoolExecutor(3) as pool: list(pool.map(ask, [n for n in order if n in rows]))
    ready, plain = [], {f"provider:{k}" for k in _LIVE_ENGINES}
    for name in [*order, *(n for n in rows if n not in order)]:
        r = rows.get(name) or {}
        carries = r.get("billing") == "local" and "harness_config" in r and all(str(m["id"] if isinstance(m, dict) else m).partition("/")[0] in _LIVE_ENGINES for m in r["models"])
        if r.get("status") != "AVAILABLE" or carries: continue  # it only carries an engine that is listed itself
        paid = r.get("billing") == "paid" or any(isinstance(m, dict) and m["billing"] == "paid" and m["status"] == "AVAILABLE" for m in r["models"])
        ready.append({"name": name, "zh": r.get("zh", name) + "（付費 API）" * paid, "kind": "local" if name in plain or r.get("billing") == "local" and not paid else "harness"})
    problems = [{"name": r["name"], **dict(zip(("zh", "fix"), (t.format(zh=r.get("zh", r["name"])) for t in texts[r["reason"]])))} for r in rows.values() if r["status"] != "AVAILABLE" and r["reason"] in texts and r["name"] != "harness:claude-local"]
    used, here = paid_today(), sum(r["kind"] == "local" for r in ready)
    problems += [{"name": n, "zh": texts[n][0], "fix": texts[n][1]} for n, on in (("PAID_CALL_LIMIT", used >= max(1, _paid_limit(config))), ("NONE", not ready)) if on]
    names = [r["zh"] for r in ready if r["kind"] == "harness"] + [f"本機 {here} 個"] * bool(here)
    first = f"優先 {rows[config['first']].get('zh')}，其餘自動" if config.get("first") in rows else "自動"
    line = f"AI：{first}（{'、'.join(names)}）" if ready else "AI：未找到（可以不用，部分文字會少一些翻譯）"
    return {"schema": "modops.models.v2", "zh": line + (f"；含付費 API，今天 {used} 次" if used else ""), "ready": ready, "problems": problems}
def command(argv):
    p = argparse.ArgumentParser(prog="modops.py models", description="Show the AIs of this PC. They are found and used without any setting.")
    for flag, text in (("--json", "for the window"), ("--test", "forget what is remembered and ask every free AI one tiny question"), ("--diagnose", "everything that was found, for support")): p.add_argument(flag, action="store_true", help=text)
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
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res.get("ok") else 1
        if args.use_backend: set_first(args.config, args.use_backend)
        out = detect(settings=args.config) if args.diagnose else overview(args.config, test=args.test)
    except (OSError, ValueError, ModelGuardError) as exc:
        out = {"schema": "modops.models.v2", "zh": "AI：無法偵測", "ready": [], "problems": [{"name": "ERROR", "zh": f"偵測失敗：{scrub_text(exc)[:120]}", "fix": "按「重新偵測」再試一次。"}]}
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 2 if args.use_backend else 0
    if args.json or args.diagnose: print(json.dumps(out, ensure_ascii=False, indent=2))
    else: print("\n".join([out["zh"], *(f"- {x['zh']}：{x['fix']}" for x in out["problems"])]))
    return 0
