import ctypes, csv, secrets, urllib.error, urllib.parse, urllib.request
from contextlib import contextmanager
from ctypes import wintypes
from modops_hardware import memory_status, query_dxgi_vram_usage
from modops_shared import use_shared, wapi
use_shared(globals(), 'hostlock_c')
from modops_win32 import apis as _apis, dll as wdll, struct_t as _st
import modops_win32 as w32
RAM_MIN_BYTES = 64 * 1024 ** 3
VRAM_MIN_MIB = 24 * 1024
COMFY_BUSY_WAIT_S = 6 * 3600
COMFY_BUSY_RETRY_S = 15
LLM_RECLAIM_WAIT_S = 30
# SYNCHRONIZE | MUTEX_MODIFY_STATE for SYSTEM, Administrators, NETWORK SERVICE (CI) and interactive users
class HostLockError(RuntimeError): pass
class HostLockBusy(HostLockError): pass
def _local_p(name): return Path(env("LOCALAPPDATA") or tempfile.gettempdir(), "Skyrim-ModOps/" + name)
def lock_path():
    if (override := env(LOCK_ENV)): return Path(override)
    return Path(gor(_env, "PUBLIC", r"C:\Users\Public"), 'Skyrim-ModOps/host.lock') if is_nt() else _local_p("host.lock")
def basalt_resume_path():  # per user: CI in session 0 must never start the user's Basalt
    return lock_path().with_name("resume-basalt.json") if env(LOCK_ENV) else _local_p("resume-basalt.json")
def vram_handoff_log_path(): return basalt_resume_path().with_name("vram-handoff.json")
V2_SCHEMA = "modops.vram-manifest.v2"
_LC_CACHE = {}
_HEALING = []
_BAT_EXT = (".bat", ".cmd")
def _mm(): return __import__("modops_models")
def _er(eid, rsn): return mk("ok id reason", False, eid, rsn)
def _bad_drv(p): return is_nt() and nfm(_QR100, p.drive)
def _is_v2(rec): return is_dict(rec) and geq(rec, "schema", V2_SCHEMA)
def _live_lock(): return isf(lp := lock_path()) and _dead_record(lp) is False
def _wait(done, dur, step=0.25, clock=None, sleep=None, pre=False):
    ck = clock or time.monotonic
    dl = ck() + float(dur)
    while pre or not done():
        if ck() >= dl: return False
        (sleep or time.sleep)(step)
        if pre and done(): return True
    return True
def _csv_rows(text): return [(r[0], vi(r, 1)) for r in csv.reader(_StringIO(text)) if lge(r, 2) and r[1].isdigit()]
def _lifecycle_cfg():
    if not _LC_CACHE:
        p = read_json_or(REPO_ROOT / "config/model-presets.json", {})
        _LC_CACHE.update(engines=gd(p, "engine_lifecycle"), deny=set(gseq(p, "runner_denylist_cf")),
                         runners=set(gseq(p, "runner_executables_cf")), markers=gd(p, "runner_arg_markers"))
    return _LC_CACHE
def global_vram_free_mib(adapter_luid=None):
    if not (dx := w32.dxgi_adapter_memory_detail(adapter_luid)): return None, False
    ded, shr, lb, lu, nb, nu = gv(dx, "dedicated_mib shared_mib local_budget_mib local_usage_mib nonlocal_budget_mib nonlocal_usage_mib")
    ok = (pdh := w32.pdh_gpu_vram_used_mib(nn(adapter_luid, dx.get("luid")))) is not None
    if dx.get("uma"):
        cap = max(0, mem[0] - 4096) if (mem := w32.global_memory_mib()) else lb
        return max(0, min(ded + shr - pdh, max(0, lb - lu) + max(0, nb - nu), cap) if ok else min(lb + nb, cap)), ok
    return max(0, min(ded - pdh, lb - lu) if ok else lb), ok
def _dxgi_free_mib():
    with suppress(Exception):
        if (dxgi := query_dxgi_vram_usage()) is not None: return dxgi[0] >> 20
    return
def _mutex_open(prefix, path):
    k32 = wdll("kernel32")
    w, r, c = _apis(k32, "WaitForSingleObject:D H D,ReleaseMutex:B H,CloseHandle:B H")
    return _create_mutex(k32, prefix + _h256(cf(path.absolute()).encode()).hexdigest()[:32]), w, r, c
def vram_fence_active(*, marker_path=None, now=None):
    if skyrim_live(): return True
    marker = Path(nn(marker_path, basalt_resume_path()))
    if is_nt():
        with suppress(Exception):
            h, w, r, c = _mutex_open("Global\\DBW-VramFence-", marker)
            try:
                if (rc := w(h, 0)) in _QT3004: r(h)
                elif rc == 258: return True
            finally: c(h)
    if _is_v2(rec := read_json_or(marker) if nsym(marker) else None):
        grace, opid, oct_ = gg(rec, "launch_grace_until_utc owner_pid owner_create_time_100ns")
        if type(grace) in (int, float) and (time.time() if now is None else now) < grace and is_int(opid) and opid > 0:
            return w32.process_create_time_100ns(opid) == oct_ if oct_ is not None else not owner_gone({"pid": opid})
    return False
def auto_heal_vram_manifest(*, env=None, timeout=45.0):
    if _HEALING or vram_fence_active(): return ok_r(False, "VRAM_FENCE_ACTIVE")
    return ok_r(True, "NO_MANIFEST") if nisf(basalt_resume_path()) else resume_llm_servers(env=env, timeout=timeout)
def _is_allowed_runner(exe, argv=(), cfg=None):
    lc = cfg or _lifecycle_cfg()
    if (ce := cf(pn_of(str(exe)))) in lc["deny"]: return False
    if (m := lc["markers"].get(ce)) is not None: return list(argv[1 : 1 + len(m)]) == m
    return ce in lc["runners"] or stemcf(Path(ce)) in LLM_NAMES
def _restore_budget_ok(eng, idx, *, free_vram=None, pdh_ok=None, avail_phys=None, avail_pf=None, adapter_luid=None):
    pv = gi0(eng, "pre_vram_mib")
    pws = gi0(eng, "pre_ws_ram_mib")
    pcm = gi0(eng, "pre_commit_mib")
    if not (pv or pws or pcm): return True, "OK"
    if pdh_ok is None: free_vram, pdh_ok = global_vram_free_mib(adapter_luid)
    if avail_phys is None and avail_pf is None and (gm := w32.global_memory_mib()): avail_phys, avail_pf = gm
    if idx and pv and not pdh_ok: return False, "SKIPPED_PDH_UNAVAILABLE"
    for pre, av, need, r in ((pv, free_vram, pv + 1024 if idx else max(256, pv - 512), "INSUFFICIENT_VRAM"),
                             (pcm, avail_pf, pcm + (4096 if idx else 2048), "INSUFFICIENT_COMMIT"),
                             (pws, avail_phys, pws + 8192 if idx else int(pws * 0.9), "INSUFFICIENT_RAM")):
        if pre and av is not None and av < need: return False, r
    return True, "OK"
def _spawn_verified_bat(bat_path, *, cwd=None, env=None, spawner=None):
    p = Path(bat_path)
    if not cf_end(str(p), _BAT_EXT) or nisf(p) or _bad_drv(p) or not (mm := _mm())._no_link_chain(p):
        return ok_r(False, "UNSAFE_BAT_LAUNCHER")
    cs = (env or _env).get("COMSPEC") or r"C:\Windows\System32\cmd.exe"
    return ok_r(ok := (spawner or mm._spawn_detached)(f'"{cs}" /d /s /c ""{p}""', cwd=cwd or str(p.parent), env=env, executable=cs) is not None, "OK" if ok else "SPAWN_FAILED")
def _loaded_models(url, lpath):
    try: doc = _mm().call_local_json(url + lpath, timeout=3, _lifecycle_control=True)
    except Exception: return []
    return [n for r in (gl(doc, "models" if "models" in doc else "data") if is_dict(doc) else ()) if is_dict(r) and is_text(n := gor2(r, "name", "id")) and n]
def _call_spec(url, spec, mid=None, timeout=3, quiet=False):
    b = spec.get("body")
    try:
        _mm().call_local_json(url + spec["path"], payload={k: (mid if v == "{model}" else v) for k, v in b.items()} if is_dict(b) else b,
                              method=spec.get("method", "POST"), timeout=timeout, _lifecycle_control=True)
        return 1
    except Exception:
        if quiet: return 0
        raise
def _restore_evicted_engine(eng, timeout=30.0):
    eid = eng.get("id", "unknown")
    url = gs_o(eng, "url").rstrip("/")
    spec = gmap(_lifecycle_cfg()["engines"], eng.get("engine") or eid)
    if not (url and (r_spec := gmap(spec, "reload_spec")).get("path") and (want := list(gseq(eng, "loaded_models")))): return _er(eid, "NO_RELOAD_SPEC")
    for mid in want:
        try: _call_spec(url, r_spec, mid, timeout)
        except Exception as exc: return _er(eid, f"RELOAD_FAILED:{ename(exc)}")
    return _er(eid, "RELOAD_NOT_RESIDENT") if (lp := spec.get("loaded_models_path")) and not _wait(lambda: set(want) <= set(_loaded_models(url, lp)), max(1.0, float(timeout))) else mk("ok id reloaded", True, eid, want)
def _record_handoff(event):
    with suppress(Exception):
        cur = read_json_or(path := vram_handoff_log_path())
        events = list(gl(cur, "events")) if is_dict(cur) else []
        events.append({"at": r3(time.time()), **event})
        write_json(path, {"schema": "modops.vram-handoff.v1", "events": events[-100:]})
def skyrim_live():  # an unreadable process list counts as live: never risk Skyrim's VRAM
    try: return bool(__import__("modops_stability").skyrim_pids())
    except Exception: return True
def _split_cmdline(cmdline): return w32.split_cmdline(cmdline)
def _extract_port(argv):
    for i, a in enumerate(argv[1:], 1):
        val = argv[i + 1] if a in _QT2 and lgt(argv, i + 1) else (a.partition("=")[2] if a.startswith(_QT1) else None)
        if val and val.isdigit() and 1024 <= int(val) <= 65535: return int(val)
    return
def _parse_safe_cmdline(cmdline, stem):
    if any_in(_BAD_CMD_CH, cmdline) or not (argv := _split_cmdline(cmdline)): return
    if any(ntext(a) or any_in(_BAD_CMD_CH, a) for a in argv): return
    if any(a.startswith("--type=") or a == "--multiprocessing-fork" for a in argv[1:]): return  # skip child helpers
    if stemcf((p := vp(argv, 0))) in _SHELL_STEMS or stem in _SHELL_STEMS: return
    return None if p.suffix and extcf(p) != ".exe" else (argv, _extract_port(argv))
def _resume_cmdline_engine(eng, timeout=30.0):
    eid = eng.get("id", "unknown")
    argv, port = gg(eng, 'argv port')
    if skyrim_live(): return _er(eid, "RESUME_GATED")
    if nlist(argv) or not argv or nall(map(is_text, argv)) or any(any_in(_BAD_CMD_CH, a) for a in argv) or ((raw := vp(argv, 0)).is_absolute() and _bad_drv(raw)): return _er(eid, "UNSAFE_ENGINE_EXE")
    exe = argv[0] if raw.is_absolute() else (shutil.which(argv[0], path=gs(_env, "PATH")) or "")
    models = _mm()
    try:
        if not exe or nisf(exe): raise OSError
        res = (p := Path(exe)).resolve(strict=True)
    except OSError: return _er(eid, "ENGINE_EXE_NOT_FOUND")
    if extcf(res) != ".exe" or stemcf(res) not in (LLM_NAMES - _SHELL_STEMS) or _bad_drv(res) or not models._no_link_chain(p):
        return _er(eid, "UNSAFE_ENGINE_EXE")
    ready = lambda: is_int(port) and models._port_open(port) and bool(models.probe_local_models(f'http://127.0.0.1:{port}/v1', "openai"))
    if ready(): return mk('ok id port started', True, eid, port, False)
    if not (already := bool(live := [pid for nm, pid in _csv_rows(_tasklist_csv()) if cfeq(nm, ncf(res))]) and (port is None or any(_extract_port(_split_cmdline(c)) == port for c in _llm_cmdlines(live).values()))):
        if skyrim_live(): return _er(eid, "RESUME_GATED")
        aenv = dict(gd(eng, "allowlisted_env"))
        if cfeq(eid, "ollama") and is_int(port) and port != 11434: aenv.setdefault("OLLAMA_HOST", f"127.0.0.1:{port}")
        skw = {k: v for k, v in (("cwd", gs_o(eng, "captured_cwd")), ("env", aenv)) if v}
        if skw and (rc := gs_o(eng, "raw_cmdline")): skw["executable"] = str(res)
        if models._spawn_detached(rc if "executable" in skw else [str(res), *argv[1:]], **skw) is None: return _er(eid, "SPAWN_FAILED")
    if nis(port, int): return mk("ok id started", True, eid, not already)
    er_p = lambda r: mk('ok id port reason', False, eid, port, r)
    if not _wait(lambda: skyrim_live() or ready(), max(1.0, float(timeout)), 0.5): return er_p("NOT_HEALTHY_AFTER_START")
    return er_p("RESUME_GATED") if skyrim_live() else mk('ok id port started', True, eid, port, not already)
def _marker_fresh(rec, now, max_age_s):
    at = og(rec, "stopped_at")
    return type(at) in (int, float) and now - (max(max_age_s, 604800) if _is_v2(rec) else max_age_s) <= at <= now + 5
_MISS = object()
def _load_fresh(marker, force, max_age_s):
    rec = read_json_or(marker)
    if force or _marker_fresh(rec, time.time(), max_age_s): return rec
    unlink_ok(marker)
    return _MISS
def resume_llm_servers(*, force=False, starter=None, env=None, max_age_s=6 * 3600, timeout=None, warmup=False, adapter_luid=None):
    marker = basalt_resume_path()
    if geq(e := nn(env, _env), "MODOPS_NO_MODEL_CONFIG", "1") or geq(e, "MODOPS_AUTO_RESUME_BASALT", "0") or skyrim_live(): return ok_r(False, "RESUME_GATED")
    if marker.is_symlink(): return ok_r(False, "RESUME_MARKER_LINK")
    if _load_fresh(marker, force, max_age_s) is _MISS: return ok_r(False, "NO_MARKER")
    if starter:
        if (result := starter()).get("ok") or geq(result, "reason", "LAUNCHER_NOT_FOUND"): unlink_ok(marker)
        return result
    _HEALING.append(1)
    try:
        with _guard(marker):
            if (rec := _load_fresh(marker, force, max_age_s)) is _MISS: return ok_r(False, "NO_MARKER")
            t0 = mono()
            vram_0 = _dxgi_free_mib()
            results = []
            failed = []
            opts = {k: v for k, v in mk("env timeout warmup", env, timeout, warmup or None).items() if v is not None}
            for idx, eng in enumerate((is_dict(rec) and gl(rec, "engines")) or [{"id": "basalt", "kind": "launcher"}]):
                eid, kind = eng.get("id", "basalt"), eng.get("kind", "launcher")
                if skyrim_live(): r = _er(eid, "RESUME_GATED")
                elif not (b := _restore_budget_ok(eng, idx, adapter_luid=adapter_luid))[0]: r = _er(eid, b[1])
                elif geq(eng, "stop_mode", "WEIGHTS_EVICTED"): r = _restore_evicted_engine(eng, timeout=timeout or 30)
                elif kind == "bat" or eng.get("launcher_bat"):
                    r = {"id": eid, **_spawn_verified_bat(gor2(eng, "launcher_bat", "script") or "", cwd=eng.get("captured_cwd"), env=gd(eng, "allowlisted_env") or None)}
                elif kind == "launcher":
                    r = _mm().ensure_executor_server(eid, **opts, **({"spawner": lambda _a: None} if eid == "basalt" and _basalt_pids(_tasklist_csv()) else {}))
                elif kind == "studio":
                    r = mk("ok id reason", bool((msg := _stop_studio_service(eid, "start")) and msg.startswith("started")), eid, msg or "STUDIO_UNCONFIGURED")
                else: r = _resume_cmdline_engine(eng, timeout=timeout or 30) if kind == "cmdline" else _er(eid, "UNKNOWN_ENGINE_KIND")
                results.append(r)
                if ng(r, "ok") and gnin(r, "reason", _TERMINAL_RESUME): failed.append(eng)
            if not failed: unlink_ok(marker)
            elif is_dict(rec): write_json(marker, {**rec, "engines": failed}, durable=True)
            out = results[0] if leq(results, 1) else mk("ok engines reason", all(r.get("ok") for r in results), results, nx(r.get("reason") for r in results if ng(r, "ok")) or "OK")
            _record_handoff(mk('event ok elapsed_s vram_before_mib vram_after_mib results', "RESUME_AFTER_GAME", gb(out, "ok"), g_sec(mono, t0), vram_0, _dxgi_free_mib(), results))
            return out
    finally: _HEALING.pop()
restore_gpu_engines = resume_llm_servers
def _try_create(path, purpose, token):
    mkdirp(path)
    try:
        with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY), "w", encoding="utf-8") as h:
            json.dump(mku(owner_record(), 'purpose token', purpose, token), h)
        return True
    except FileExistsError: return False
def _boot_time():
    return time.time() - wapi(wdll("kernel32"), "GetTickCount64", ctypes.c_uint64)() / 1000.0 if is_nt() else 0.0
def _dead_record(path):
    try: mtime = fmtime(path)
    except OSError: return False
    record = read_json_or(path)  # a lock older than this boot is dead even if another account reused its PID
    if is_dict(record) and is_int(start := record.get("start")) and process_start(record.get("pid")) == start: return False  # alive, whatever the clock says
    return record if (record is None and time.time() - mtime > 5) or mtime < _boot_time() - 2.0 or owner_gone(record) else False
_SecurityAttributes = _st("_SecurityAttributes", "length:D,descriptor:V,inherit:B")
def _create_mutex(k32, name):
    sd = wintypes.LPVOID()
    create, free = _apis(k32, "CreateMutexExW:H V S D D,LocalFree:V V")
    if not _apis(wdll("advapi32"), "ConvertStringSecurityDescriptorToSecurityDescriptorW:B S D PV V")[0](MUTEX_SDDL, 1, _byr(sd), None):
        raise HostLockError(f"host lock guard: SDDL error {_gle()}")
    try:
        if not (h := create(_byr(_SecurityAttributes(ctypes.sizeof(_SecurityAttributes), sd, False)), name, 0, MUTEX_ACCESS)):
            raise HostLockError(f"host lock guard: CreateMutexExW error {_gle()}")
        return h
    finally: free(sd)
@contextmanager
def _guard(path):
    if not_nt():
        yield
        return
    h, wait_fn, rel_fn, close_fn = _mutex_open("Global\\DBW-HostLock-", path)
    try:
        if wait_fn(h, 30_000) not in _QT3004: raise HostLockError("host lock guard busy")
        try: yield
        finally: rel_fn(h)
    finally: close_fn(h)
@contextmanager
def held(purpose, timeout=600, poll=2.0):
    path = lock_path()
    rd = lambda: read_json_or(path) or {}
    if (inh := _env.get(TOKEN_ENV)) and geq(rd(), "token", inh):
        yield inh
        return
    token = secrets.token_hex(16)
    dl = time.monotonic() + timeout
    told = False
    while True:
        with _guard(path):
            if _try_create(path, purpose, token): break
            if (dead := _dead_record(path)) is not False:
                try: os.replace(path, grave := path.with_name(f"{path.name}.{token}.stale"))
                except OSError: continue
                if _dead_record(grave) == dead: grave.unlink(missing_ok=True)
                else:
                    with suppress(OSError): os.rename(grave, path)
                continue
        rec = read_json_or(path)
        if not told:
            print(f"[hostlock] 等待另一個工作結束：{(rec or {}).get('purpose', '不明')}（最多 {timeout / 60:.0f} 分鐘）", file=sys.stderr, flush=True)
            told = True
        if time.monotonic() >= dl: raise HostLockBusy(f"host lock busy: held by {rec} ; {purpose!r} refused")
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
def llm_pids_from_tasklist(text): return [p for nm, p in _csv_rows(text) if cfin(nm.rsplit(".", 1)[0], LLM_NAMES)]
def _basalt_pids(text): return [p for nm, p in _csv_rows(text) if cfin(nm, _QT0)]
def _tasklist_csv():
    if is_nt():
        try:
            from modops_stability import _toolhelp_processes
            return j0(('"{}","{}"\n'.format(exe, pid) for pid, (_, exe) in _toolhelp_processes(strict=True).items()))
        except Exception: pass
    return run_hidden(["tasklist", "/FO", "CSV", "/NH"], timeout=30).stdout
def _llm_cmdlines(pids):
    from modops_shared import ps_cmdlines
    return ps_cmdlines(pids, timeout=30, runner=run_hidden)
def _subtree_vram_mib(pid, adapter_luid=None):
    tree = w32.process_tree_pids(pid) or ({pid: None} if is_int(pid) and pid > 0 else {})
    return (sum(d for d, _ in w32.pdh_pid_vram_mib(tree, adapter_luid).values()), tree) if w32._LAST_PDH_OK else (None, tree)
def _cpu_only_llm_pids(pids, *, adapter_luid=None, cmds=None):  # 0-VRAM CPU System One servers among pids
    cand = {pid for pid, cmd in (_llm_cmdlines(pids) if cmds is None else cmds).items() if CPU_LLM.search(cmd) and nrx(GPU_LAYERS, cmd)}
    return cand if (run_hidden is not _REAL[1] or not_nt()) else {p for p in cand if (v := _subtree_vram_mib(p, adapter_luid)[0]) is not None and v <= 64}
_REAL_CPU_ONLY_LLM_PIDS = _cpu_only_llm_pids
def _write_v2_manifest(entries, *, pids=(), vram_before=None, grace_s=60.0):
    marker = basalt_resume_path()
    now = time.time()
    merged = list(entries)
    if is_dict(old := read_json_or(marker) if nsym(marker) else None) and _marker_fresh(old, now, 21600):
        merged += [e for e in gseq(old, "engines") if is_dict(e) and gne(e, "status", "RESTORED") and gg(e, "id port") not in {gg(x, "id port") for x in merged}]
    write_json(marker, doc := mk("schema owner_pid owner_create_time_100ns launch_grace_until_utc stopped_at pids engines vram_before_mib",
               V2_SCHEMA, me := _getpid(), w32.process_create_time_100ns(me), now + float(grace_s), now, list(pids), merged, vram_before), durable=True)
    return doc
def handoff_all_gpu_engines(engines, *, adapter_luid=None, grace_s=60.0, timeout_s=8.0, clock=time.monotonic, sleep=time.sleep):
    lc = _lifecycle_cfg()
    fv = lambda: global_vram_free_mib(adapter_luid)[0]
    sv = lambda p: _subtree_vram_mib(p, adapter_luid)
    vram_0 = fv()
    rec = []
    stopped = []
    pp_map = w32._toolhelp_ppid_map() if engines else {}
    pct = w32.process_cmdline_and_times
    save = lambda: _write_v2_manifest(rec, pids=stopped, vram_before=vram_0, grace_s=grace_s)
    for eng in engines:
        g = eng.get
        ename_id = g("engine") or g("id") or "unknown"
        pid = g("pid")
        port = g("port")
        spec = gmap(lc["engines"], ename_id)
        url = (g("url") or (f"http://127.0.0.1:{port}" if port else "")).rstrip("/")
        live = is_int(pid) and pid > 0
        vr, tree = sv(pid) if live else (None, {})
        ws, cm = map(sum, zip(*ms)) if (ms := [m for p in tree or [pid] * live if (m := w32.process_memory_mib(p))]) else (0, 0)
        row = mk("id engine url port pre_vram_mib pre_ws_ram_mib pre_commit_mib", g("id") or ename_id, ename_id, url, port,
                 nn(vr, gi0(eng, "pre_vram_mib")), ws or gi0(eng, "pre_ws_ram_mib"), cm or gi0(eng, "pre_commit_mib"))
        if (us := gmap(spec, "unload_spec")).get("path") and url and (lp := spec.get("loaded_models_path")) and (loaded := g("loaded_models") or _loaded_models(url, lp)):
            for mid in loaded: _call_spec(url, us, mid, quiet=True)
            if not _loaded_models(url, lp) and ((av := sv(pid)[0] if live else 0) is None or av <= 64):
                rec.append(mku(row, "kind stop_mode loaded_models", "evict", "WEIGHTS_EVICTED", list(loaded)))
                continue
        if not live: continue
        if w32.send_tree_wm_close(tree or [pid]) or w32.send_ctrl_break(pid) or ((sd := gmap(spec, "shutdown_spec")).get("path") and url and _call_spec(url, sd, quiet=True)):
            _wait(lambda: w32.process_create_time_100ns(pid) is None, timeout_s, 0.25, clock, sleep)
        info = pct(pid) or {}
        cwd, aenv = w32.win32_proc_cwd_env(pid, gseq(spec, "env_allowlist"))
        bat = g("launcher_bat") or ((pp := w32.parent_pid_verified(pid)) and nx(a for a in gseq(pct(pp) or {}, "argv") if cf_end(a, _BAT_EXT) and isf(a)))
        av_r = info.get("argv") or g("argv") or []
        for tp, tct in reversed((w32.process_tree_pids(pid) or tree).items()):
            ta = av_r if tp == pid else gseq(pct(tp) or {}, "argv")
            if not _is_allowed_runner(ta[0] if ta else pp_map.get(tp, (0, ""))[1] or g("exe", ""), ta, lc): continue
            if (rc := w32.terminate_and_wait(tp, tct, 10000)) == "ACCESS_DENIED":
                if rec:
                    save()
                    with suppress(Exception): resume_llm_servers(force=True)
                raise HostLockError("ELEVATED_LLM_VRAM_LOCKED")
            if rc in ("TERMINATED", "GONE"): stopped.append(tp)
        rec.append(mku(row, "kind stop_mode exe_path raw_cmdline argv captured_cwd allowlisted_env launcher_bat",
                       "bat" if bat else "cmdline", "PROCESS_STOPPED", av_r[0] if av_r else g("exe", ""),
                       info.get("cmdline") or g("raw_cmdline", ""), av_r, cwd, aenv, bat))
    if rec:
        save()
        if vram_0 is not None and (need := sum_p(rec, "pre_vram_mib")) > 0 and not _wait(
                lambda: (c := fv()) is None or c >= vram_0 + max(1, need // 2), timeout_s, 0.25, clock, sleep):
            raise HostLockError("VRAM_HANDOFF_INCOMPLETE")
    return mk("ok engines stopped_pids", True, rec, stopped)
_REAL = (terminate_tree, run_hidden, subprocess.run)
def _under_test(): return "unittest" in sys.modules and (terminate_tree, run_hidden, subprocess.run) == _REAL  # a test that replaces none of them never stops a real program
def _engine_records(listing, stopped, cmdlines):
    by_stem = {}
    out = []
    want = set(stopped)
    for nm, pid in _csv_rows(listing):
        if pid in want: push(by_stem, cfk(nm.rsplit(".", 1), 0), (nm, pid))
    for stem, pairs in by_stem.items():
        if stem in ("basalt", "abyss"): ap_d(out, 'id kind exe pids', stem, "launcher" if stem == "basalt" else "studio", sub2(pairs, 0, 0), [p for _, p in pairs])
        else:
            seen = set()
            for _, p in pairs:
                if p in cmdlines and (parsed := _parse_safe_cmdline(cmdlines[p], stem)) and (key := (stem, parsed[1], vt(parsed, 0))) not in seen:
                    seen.add(key)
                    ap_d(out, 'id kind exe pids argv port', stem, "cmdline", sub2(pairs, 0, 0), [p], parsed[0], parsed[1])
    return out
def stop_llm_servers(*, spare_refusing=False):
    if _under_test(): return []
    listing = _tasklist_csv()
    vram_0 = _dxgi_free_mib()
    pids = llm_pids_from_tasklist(listing)
    is_r = _cpu_only_llm_pids is _REAL_CPU_ONLY_LLM_PIDS
    cmds = _llm_cmdlines(pids) if is_r else {}
    keep = _cpu_only_llm_pids(pids, cmds=cmds) if is_r else _cpu_only_llm_pids(pids)
    if abyss := {p for nm, p in _csv_rows(listing) if cfeq(nm.rsplit(".", 1)[0], "abyss")}:
        if nsw(stop_abyss() or "stopped", "stopped") and spare_refusing: keep |= abyss
        remaining = llm_pids_from_tasklist(_tasklist_csv())
    else: remaining = pids
    if spare_refusing:
        keep |= {*remaining} - ({p for e in _engine_records(listing, remaining, cmds) for p in e["pids"]} | {*_basalt_pids(listing)})
    for pid in remaining:
        if pid not in keep: terminate_tree(pid, timeout=30)
    if engines := _engine_records(listing, stopped := excl(pids, keep), cmds):
        _write_v2_manifest(engines, pids=excl(_basalt_pids(listing), keep) or stopped, vram_before=vram_0)
    return stopped
def _ram(field):
    chk(status := memory_status(), "cannot read RAM: GlobalMemoryStatusEx failed", HostLockError)
    return getattr(status, field)
def free_ram_bytes(): return _ram("q0")  # ullAvailPhys
def _vram_mib(field, index):
    if (dxgi := query_dxgi_vram_usage()) is not None: return dxgi[index] >> 20
    try: return max(map(int, run_hidden(["nvidia-smi", "--query-gpu=memory." + field, "--format=csv,noheader,nounits"], timeout=30, check=True).stdout.split()))
    except _E_OSUBV as exc: raise HostLockError(f"cannot read VRAM via DXGI or nvidia-smi: {exc}") from None
def free_vram_mib(): return _vram_mib("free", 0)
def launch_floor(ram=None, vram=None):  # what must be free: 64/24 GB, or the share of a smaller PC a launch can really get
    return min(RAM_MIN_BYTES, (_ram("total_phys") if ram is None else ram) // 2), min(VRAM_MIN_MIB, (_vram_mib("total", 1) if vram is None else vram) * 3 // 4)
IDLE_S = 600
MIN_FREE = 20 << 30
def hold(processes, disk, growing=False):
    import modops_hardware as hw, modops_stability as st
    if (pids := lambda exe: [pid for pid, (_, name) in processes.items() if cfeq(name, exe)])("skyrimse.exe"): return _QT102
    if pids("modorganizer.exe"): return _QT103
    if (cur_s := hw.session_of(_getpid())) is not None and any(hw.session_of(p) == cur_s for p in pids("logonui.exe")): return _QT104
    if hw.on_battery(): return _QT105
    if (last := st._last_input_tick()) is not None and (st._tick_ms() - last) % (1 << 32) < IDLE_S * 1000 or hw.gamepad_used(): return _QT106
    if hw.screen_taken(): return _QT107
    if _live_lock(): return _QT108
    if growing: return _QT109
    if (free := shutil.disk_usage(disk).free) < MIN_FREE: return "DISK_SHORT", free >> 30
    if free_vram_mib() >= launch_floor()[1]: return _QT110
    servers = {pid for pid, (_, name) in processes.items() if vin(name.casefold().rsplit(".", 1), 0, LLM_NAMES)}
    return _QT110 if servers - _cpu_only_llm_pids(servers) else _QT111  # go stops AI servers on the GPU itself
def _stop_studio_service(service, action="stop"):
    if _under_test(): return
    st = read_json_or(Path(env("MODOPS_LOCAL_SETTINGS") or REPO_ROOT / 'config/local-settings.json')) or {}
    if not ((root := gs_o(st, "studio_root").strip()) and (py := gs_o(st, "studio_python").strip())): return
    try: rc = run_hidden([py, "-X", "utf8", "-m", "studio.services", action, service], cwd=root, text=False, timeout=120).returncode
    except _E_OSUB as exc: return f"{service} {action} failed: {exc}"
    return f"{'stopped' if action == 'stop' else 'started'} {service}" if rc == 0 else f"{service} {action} exit {rc}"
def stop_comfy(): return _stop_studio_service("comfy")
def stop_abyss(): return _stop_studio_service("abyss")
def guard_game_launch():
    stopped = stop_llm_servers()
    need_ram, need_vram = launch_floor()
    ram = free_ram_bytes()
    vram = free_vram_mib()
    comfy = None
    def refresh():
        nonlocal ram, vram
        ram = free_ram_bytes()
        vram = free_vram_mib()
        return ram >= need_ram and vram >= need_vram
    short = lambda: ram < need_ram or vram < need_vram
    if stopped and short() and LLM_RECLAIM_WAIT_S: _wait(refresh, LLM_RECLAIM_WAIT_S, 2, pre=True)
    if vram < need_vram:
        comfy = stop_comfy()
        for attempt in range(COMFY_BUSY_WAIT_S // COMFY_BUSY_RETRY_S):
            if nsw(comfy or "", "comfy stop exit"): break
            if not attempt: print(f'[hostlock] 顯示卡正由 ComfyUI 生產使用，每 {COMFY_BUSY_RETRY_S} 秒再試一次（最多 {COMFY_BUSY_WAIT_S // 3600} 小時）', flush=True)
            time.sleep(COMFY_BUSY_RETRY_S)
            comfy = stop_comfy()
        if comfy and nsw(comfy, "comfy stop exit"): _wait(lambda: (refresh() or vram >= need_vram), 30, 2, pre=True)
    if short():
        raise HostLockError(f'game launch refused: free RAM {ram / GIB:.1f} GB (need {need_ram / GIB:.0f}), free VRAM {vram / 1024:.1f} GB (need {need_vram / 1024:.0f}); stopped LLM pids {stopped}' + (f"; {comfy}" if comfy else ""))
    if stopped or comfy:
        rec = (read_json_or(basalt_resume_path()) or {}) if stopped else {}
        v0 = og(rec, "vram_before_mib")
        _record_handoff(mk('event stopped_pids engines vram_before_mib vram_after_mib reclaimed_vram_mib free_ram_gb comfy', "YIELD_TO_GAME", stopped,
                           plk_g(gseq(rec, "engines"), "id") if is_dict(rec) else [], v0, vram, (vram - v0) if is_int(v0) else None, r2(ram / GIB), comfy))
def comfy_online():
    try: return bool(_loopback_json("http://127.0.0.1:8188/system_stats"))
    except (OSError, ValueError, ModelGuardError): return False
def guard_play(poll=15):
    busy = True
    comfy = False
    while skyrim_live():
        if _live_lock() and str(og(read_json_or(lock_path()), "purpose")).startswith("modops go"): return 0
        if busy:
            comfy = comfy or comfy_online()
            stop_llm_servers(spare_refusing=True)
            with suppress(ModelGuardError, OSError, ValueError): handoff_gpu_to_skyrim(11434)
            busy = (stop_comfy() or "").startswith("comfy stop exit")
            kept = {*llm_pids_from_tasklist(listing := _tasklist_csv())}
            kept -= _cpu_only_llm_pids(kept)
            write_json(lock_path().with_name("gpu-kept.json"), {"at": time.time(), "names": sorted({nm for nm, p in _csv_rows(listing) if p in kept})})
        time.sleep(poll)
    resume_llm_servers(max_age_s=7 * 86400)
    if comfy and not busy: _stop_studio_service("comfy", "start")
    return 0
GIB = 1 << 30
PROBE_TIMEOUT_S = 0.8
class ModelGuardError(Exception):
    def __init__(self, status, reason):
        self.status = status
        self.reason = reason
        super().__init__(reason)
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl): raise urllib.error.HTTPError(req.full_url, code, "REDIRECT_REFUSED", headers, fp)
def _loopback_json(url, payload=None):
    if urllib.parse.urlsplit(url).hostname != "127.0.0.1": raise ModelGuardError("UNAVAILABLE", "LOCAL_URL_NOT_LOOPBACK")
    with urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect).open(
            urllib.request.Request(url, data=None if payload is None else enc_u(json.dumps(payload)),
                                   headers={"Content-Type": "application/json", "Accept": "application/json", "Connection": "close"}),
            timeout=PROBE_TIMEOUT_S) as resp:
        return json.loads(resp.read(1 << 20))
def evict_ollama(port, resident, *, http_post=None):
    if http_post is None and _under_test(): return
    for name in resident: (http_post or _loopback_json)(f'http://127.0.0.1:{int(port)}/api/generate', {"model": name, "keep_alive": 0})
def vram_floor_ok(free, total, stage_min): return free >= stage_min + max(2 * GIB, int(0.15 * total))
def handoff_gpu_to_skyrim(port, *, vram_usage=None, stage_min=0, http_get=None, http_post=None, timeout_s=HANDOFF_TIMEOUT_S, clock=time.monotonic, sleep=time.sleep):
    chk(5.0 <= timeout_s <= 8.0, "HANDOFF_TIMEOUT_OUT_OF_RANGE")
    def listed():
        try: return plk(gl((http_get or _loopback_json)(f'http://127.0.0.1:{int(port)}/api/ps'), "models"), "name")
        except OSError as exc:
            if isinstance(r := getattr(exc, "reason", exc), ConnectionRefusedError) or (isinstance(exc, urllib.error.URLError) and isinstance(r, TimeoutError)): return []
            raise
        except _E_VKTA as exc: raise ModelGuardError("GPU_LEASE_REFUSED", "OLLAMA_PS_MALFORMED") from exc
    if not (resident := listed()): return mk("ok status evicted", True, "GPU_HANDED_OFF", [])
    evict_ollama(port, resident, http_post=http_post)
    if _wait(lambda: not listed() and ((v := (vram_usage or query_dxgi_vram_usage)()) is None or vram_floor_ok(*v, stage_min)), timeout_s, HANDOFF_POLL_S, clock, sleep):
        return mk("ok status evicted", True, "GPU_HANDED_OFF", resident)
    raise ModelGuardError("GPU_LEASE_REFUSED", "OLLAMA_EVICT_TIMEOUT")
def _main(argv):
    parser = argparse.ArgumentParser(description="Run a command while holding the host lock.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    for k in "play handoff-gpu restore-gpu".split(): sub.add_parser(k)
    add_cli_args(sub.add_parser("run"), sub2(qa_table("cli"), "standalone", "hostlock_run"))
    if (args := parser.parse_args(argv)).cmd == "play": return guard_play()
    if args.cmd in ("handoff-gpu", "restore-gpu"):
        print(jdump(res := mk("ok stopped", True, stop_llm_servers()) if args.cmd == "handoff-gpu" else restore_gpu_engines()))
        return 0 if res.get("ok") else 1
    cmd = args.command[1:] if args.command[:1] == ["--"] else args.command
    cmd[0] = shutil.which(cmd[0]) or cmd[0]
    nw = gaf(subprocess, "CREATE_NO_WINDOW")
    try:
        with held(args.purpose, timeout=args.timeout) as token:
            return subprocess.run(cmd, env={**_env, TOKEN_ENV: token}, creationflags=nw).returncode
    except HostLockError as exc:
        if args.beside and isinstance(exc, HostLockBusy):
            while skyrim_live(): time.sleep(15)
            return subprocess.run(cmd, creationflags=nw).returncode
        pfm('[hostlock] {}', exc, file=sys.stderr)
        return 3
if __name__ == "__main__": raise SystemExit(_main(sys.argv[1:]))
