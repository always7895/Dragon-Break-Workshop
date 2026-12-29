"""Synthetic TEMP-only MO2 test context. Never uses the owner's installation."""
from pathlib import Path
import argparse, ast, compileall, contextlib, ctypes, io, shutil, struct, winreg, zlib
import json, re, threading
import os
import sys
import tempfile
from unittest import mock
import zipfile

class _PureAstCache:
    __slots__ = ("d", "lock")
    def __init__(self): self.d, self.lock = {}, threading.Lock()
_AST_CACHE, _REAL_AST_PARSE = _PureAstCache(), ast.parse
def _cached_ast_parse(source, filename="<unknown>", mode="exec", *, type_comments=False, feature_version=None, **kw):
    if not kw and not type_comments and feature_version is None and mode == "exec" and isinstance(source, (str, bytes)) and len(source) >= 1024:
        key = (type(source), source, filename)
        with _AST_CACHE.lock:
            hit = _AST_CACHE.d.get(key)
        if hit is not None: return hit
        tree = _REAL_AST_PARSE(source, filename, mode)
        with _AST_CACHE.lock:
            if len(_AST_CACHE.d) >= 512: _AST_CACHE.d.clear()
            _AST_CACHE.d[key] = tree
        return tree
    return _REAL_AST_PARSE(source, filename, mode, type_comments=type_comments, feature_version=feature_version, **kw)
ast.parse = _cached_ast_parse

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
CHILD_LIMIT = 180  # seconds for any child process of a test: a busy PC needs 30 s just to start Python
sys.path.insert(0, str(TOOLS))
if not sys.pycache_prefix:  # bytecode outside the tree, for this process and its children; run_parallel sets its own
    sys.pycache_prefix = os.environ["PYTHONPYCACHEPREFIX"] = str(Path(tempfile.gettempdir()) / "dbw-pycache")
    compileall.compile_dir(ROOT / "tools", maxlevels=0, quiet=2)
for _name, _folder in (("MODOPS_LOCAL_SETTINGS", "no-settings.json"), ("MODOPS_BROWSER_DOWNLOADS", "no-downloads"), ("MODOPS_HOST_LOCK", f"dbw-lock-{os.getpid()}/host.lock")):  # children too: never the owner's folders
    os.environ.setdefault(_name, str(Path(tempfile.gettempdir()) / "dbw-none" / _folder))
OWNER_LOCAL, OWNER_HOME = os.environ.get("LOCALAPPDATA"), Path.home()
os.environ.update(USERPROFILE=str(Path(tempfile.gettempdir()) / "dbw-none/home"), LOCALAPPDATA=str(Path(tempfile.gettempdir()) / "dbw-none/local"), APPDATA=str(Path(tempfile.gettempdir()) / "dbw-none/roaming"))
import modops_hardware
modops_hardware.memory_status = lambda: modops_hardware.MEMORY_STATUS(total_phys=64 * 2**30, q0=32 * 2**30)  # before modops_hostlock copies the name
import modops, modops_models, modops_stability, modops_win32  # modops_models copies names of modops_hostlock: load it before any test patches them
_REAL_TCP_PIDS, _REAL_W32_DLL = modops_win32.tcp_listening_pids, modops_win32.dll
def _quiet_tcp_pids(*, loopback_only=False):
    raw = _REAL_TCP_PIDS(loopback_only=loopback_only)
    if _host_open or modops_win32.dll is not _REAL_W32_DLL: return raw
    own = set(_own_processes())
    return {p: keep for p, pids in raw.items() if p not in MODEL_PORTS and (keep := pids & own)}
modops_win32.tcp_listening_pids = _quiet_tcp_pids

class HostProbe(BaseException):
    """A test asked this PC about its programs or GPU, sent it input, or touched files that are not its own: use a fake, or real_host() to test the probe itself."""
QUIET_ANSWERS = {"GetForegroundWindow": 0, "EnumWindows": 1, "GetSystemMetrics": 0, "GetSystemPowerStatus": 0, "EnumDisplaySettingsW": 0, "EnumDisplayDevicesW": 0,
                 "CredReadW": 0, "CreateDXGIFactory1": -2147467259, "CreateDXGIFactory2": -2147467259, "PdhOpenQueryW": -1, "CoCreateInstance": -2147467259}  # no window, display, saved key, GPU or sound device
NEVER = {"SendInput", "keybd_event", "mouse_event", "SetForegroundWindow", "SetCursorPos", "CreateToolhelp32Snapshot"}
os.environ.setdefault("MODOPS_NO_MODEL_CONFIG", "1")  # no test looks for the AIs of this PC by accident
MODEL_PORTS = {int(m) for m in re.findall(r"\b(?:127\.0\.0\.1:|\"?port\"?: *|: )(\d{4,5})\b", (ROOT / "config/model-presets.json").read_text(encoding="utf-8"))} | {9931, 9932, 8095, 11434, 19931}
HOST_PROGRAMS = re.compile(r"(?i)\b(nvidia-smi|tasklist|wmic|schtasks)\b|Get-CimInstance")
_host_open, _asking, _real_processes, _real_symbol = [], threading.local(), modops_stability._toolhelp_processes, ctypes.CDLL.__getattr__

@contextlib.contextmanager
def real_host():
    _host_open.append(1)
    try: yield
    finally: _host_open.pop()

class _Quiet:
    def __init__(self, answer): self.answer = answer
    def __call__(self, *_args): return self.answer

def _symbol(dll, name):
    if _host_open or getattr(_asking, "processes", False) or name not in QUIET_ANSWERS and name not in NEVER: return _real_symbol(dll, name)
    if name in NEVER: raise HostProbe(name)
    return _Quiet(QUIET_ANSWERS[name])

def _roots(*paths): return tuple({os.path.normcase(form(p)).rstrip("\\") + "\\" for p in paths if p for form in (os.path.abspath, os.path.realpath)})
OWN_FOLDERS = _roots(tempfile.gettempdir(), sys.pycache_prefix, ROOT.parent / ".scratch")
READ_FOLDERS = OWN_FOLDERS + _roots(ROOT, sys.prefix, sys.base_prefix, os.environ.get("SystemRoot"), os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"))
CHANGES = {"os.remove": 1, "os.rmdir": 1, "os.mkdir": 1, "os.chmod": 1, "os.utime": 1, "os.truncate": 1, "os.rename": 2, "os.link": 2, "shutil.rmtree": 1}

def _outside(path, roots):
    if path is None or isinstance(path, int) or (name := os.path.normcase(os.path.abspath(os.fsdecode(path)))).startswith("\\\\.\\"): return False
    return not (name + "\\").startswith(roots)

def _host_guard(event, args):
    if _host_open: return
    if event == "open": bad = args[0] if (any(c in args[1] for c in "wax+") if args[1] else (args[2] or 0) & (os.O_WRONLY | os.O_RDWR)) and _outside(args[0], OWN_FOLDERS) else None
    elif event in CHANGES: bad = next((p for p in args[:CHANGES[event]] if _outside(p, OWN_FOLDERS)), None)
    elif event in ("os.listdir", "os.scandir"): bad = args[0] if _outside(args[0], READ_FOLDERS) else None
    else: bad = None
    if bad: raise HostProbe(f"{event} outside the test's own folders: {bad}")  # a test once deleted nine archives of the owner
    if event in ("socket.connect", "socket.getaddrinfo") and isinstance(at := args[1] if event == "socket.connect" else args[:2], tuple):  # tests open their own servers on free ports; the ports of the local models belong to the owner
        if (host := at[0].decode() if isinstance(at[0], bytes) else at[0] or "") and not re.match(r"127\.|::1$|localhost$|0\.0\.0\.0$|::$", host): raise HostProbe(f"network: {host}")
        if event == "socket.connect" and at[1] in MODEL_PORTS: raise ConnectionRefusedError(10061, f"no server at port {at[1]} of the quiet PC")
    if event in ("os.startfile", "webbrowser.open", "winreg.CreateKey", "winreg.SetValue", "winreg.DeleteKey", "winreg.DeleteValue"): raise HostProbe(f"{event}: {args[:3]}")
    if event == "subprocess.Popen" and (hit := HOST_PROGRAMS.search(args[1] if isinstance(args[1], str) else " ".join(map(str, args[1])))): raise HostProbe(hit.group())

def _own_processes(*, strict=False):
    """This test's own process tree: the owner's MO2, game and model servers are never seen."""
    _asking.processes = True  # for this thread alone: real_host() would show the owner's MO2 to every other one meanwhile
    try: table = _real_processes(strict=strict)
    finally: _asking.processes = False
    own = {os.getpid()}
    grown = True
    while grown: own |= (grown := {pid for pid, (parent, _) in table.items() if parent in own} - own)
    return table if _host_open else {pid: row for pid, row in table.items() if pid in own}

def _empty_registry(*args, **_kw): raise FileNotFoundError(2, "no such key on the quiet PC", str(args[1]))
sys.addaudithook(_host_guard)
ctypes.CDLL.__getattr__, modops_stability._toolhelp_processes, _real_ps_json = _symbol, _own_processes, modops_stability._ps_json
modops_stability._ps_json = lambda cmd, *, runner=None, **kw: _real_ps_json(cmd, runner=runner, **kw) if runner or _host_open else None
winreg.OpenKey, shutil.disk_usage = _empty_registry, lambda _path: shutil._ntuple_diskusage(2**41, 2**40, 2**40)

_REAL_BUILD_IDENTITY = modops.build_identity
_BUILD_IDENTITY = None

def _cached_build_identity():
    global _BUILD_IDENTITY
    if _BUILD_IDENTITY is None:
        _BUILD_IDENTITY = _REAL_BUILD_IDENTITY()
    return _BUILD_IDENTITY

def _offline_models(*_a, **_k):
    return {"schema": "modops.models.v1", "backends": [], "jobs": {"translate": [], "vision": []}, "billing_guard": "FREE_SUBSCRIPTION_OR_CPU_ONLY", "model_count": 0}

def _synthetic_hw(*_a, **_k):
    return {"free_ram_gb": 32.0, "total_ram_gb": 64.0, "free_vram_gb": [24.0], "gpu": "Synthetic GPU", "disks": {}, "warnings": []}

def _synthetic_plan_hw(*_a, **_k):
    return {"cpu_name": "Synthetic CPU", "cpu_cores": 8, "ram_bytes": 64 * 2**30, "gpu_name": "Synthetic GPU", "vram_bytes": 32 * 2**30, "display_width": 3840, "display_height": 2160, "refresh_hz": 120, "mo2_free_bytes": 99 * 2**30}

def trust_synthetic_tools(test):
    """Accept synthetic tool executables (placeholder bytes) for tests of other behaviour.

    The pin table and .NET checks themselves are covered by test_f4_tool_pins."""
    import modops_toolpins
    for name, value in (("is_pinned", lambda name, sha256: True),
                        ("check_dotnet", lambda name, exe, **_: {"tool": name, "dotnet": "NOT_REQUIRED"})):
        test.enterContext(mock.patch.object(modops_toolpins, name, value))

def put(path, data=b"x", newline=None):
    """Write bytes or UTF-8 text to path, creating its folders; return the path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data) if isinstance(data, (bytes, bytearray)) else path.write_text(data, encoding="utf-8", newline=newline)
    return path

def md(path):
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p

_UNSET = object()

def wjson(path, obj, **kw):
    return put(path, json.dumps(obj, **kw))

def rtxt(path, enc="utf-8"):
    return path.read_text(encoding=enc) if hasattr(path, "read_text") else Path(path).read_text(encoding=enc)

def rbytes(path):
    return path.read_bytes() if hasattr(path, "read_bytes") else Path(path).read_bytes()

def rjson(path, enc="utf-8"):
    return json.loads(rtxt(path, enc))

def po(target, attr, rv=_UNSET, *, se=_UNSET, **kw):
    if rv is not _UNSET:
        kw["return_value"] = rv
    if se is not _UNSET:
        kw["side_effect"] = se
    return mock.patch.object(target, attr, **kw)

def pn(target, attr, new):
    return mock.patch.object(target, attr, new)

def pm(target, rv=_UNSET, *, se=_UNSET, **kw):
    if rv is not _UNSET:
        kw["return_value"] = rv
    if se is not _UNSET:
        kw["side_effect"] = se
    return mock.patch(target, **kw)

def ae(a, b, msg=None):
    if a != b:
        raise AssertionError(f"{a!r} != {b!r}" if msg is None else f"{a!r} != {b!r}: {msg}")

def at(cond, msg=None):
    if not cond:
        raise AssertionError("False is not true" if msg is None else str(msg))

def af(cond, msg=None):
    if cond:
        raise AssertionError(f"{cond!r} is not false" if msg is None else str(msg))

def ain(a, b, msg=None):
    if a not in b:
        raise AssertionError(f"{a!r} not found in {b!r}" if msg is None else f"{a!r} not in {b!r}: {msg}")

def quiet(fn, *a, **kw):
    with contextlib.redirect_stdout(io.StringIO()): return fn(*a, **kw)

def write_png(path, w, h, rgb_fn):
    chunk = lambda tag, data: struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    rows = bytearray()
    for y in range(h):
        rows.append(0)
        for x in range(w): rows.extend(rgb_fn(x, y))
    raw = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(bytes(rows))) + chunk(b"IEND", b"")
    return put(path, raw)

def click_page(rows, output, optional=()):
    import modops_owner_click
    modops_owner_click.write_owner_page(output, required=list(rows), optional_4k=list(optional))
    return output

def zip_file(path, files):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return path

class FakeClock:
    def __init__(self, step=0.1):
        self.t, self.step, self.slept = 0.0, step, []
    def now(self):
        return self.t
    def sleep(self, seconds):
        self.slept.append(seconds)
        self.t += seconds

class FakeProc:
    def __init__(self, pid=4242, exits_at=None, clock=None):
        self.pid, self.exits_at, self.clock = pid, exits_at, clock
    def poll(self):
        return 0 if self.exits_at is not None and self.clock.now() >= self.exits_at else None

class FakeUia:
    def __init__(self, fail_on=None):
        self.specs, self.fail_on = [], fail_on
    def run(self, spec):
        self.specs.append(spec)
        steps = [{"op": s["op"], "name": s.get("name", ""), "ok": self.fail_on is None or s.get("name") != self.fail_on,
                  "error": "element not found: " + str(s.get("name"))} for s in spec["steps"]]
        return {"ok": all(s["ok"] for s in steps), "steps": steps}

def make_hooks(clock, *, logs=None, queue=None, uia_driver=None, proc=None, lease=None):
    import modops_gui_run
    logs, terminated = logs if logs is not None else {}, []
    hooks = modops_gui_run.Hooks(now=clock.now, sleep=clock.sleep,
                                 fetch_json=lambda u: queue() if callable(queue) else (queue or {"queue_running": [], "queue_pending": []}),
                                 lease=lease or (lambda ctx: None), launch=lambda exe, args: proc or FakeProc(clock=clock),
                                 uia=uia_driver or FakeUia(), terminate=terminated.append, read_text=lambda p: logs.get(str(p), ""), pick=lambda exe, what, timeout: None)
    hooks.terminated, hooks.logs = terminated, logs
    return hooks

def easynpc_launch(mods, appdata, hooks, clock, log, masters=("Skyrim.esm",), forms=()):
    """A hooks.launch that logs `log` and leaves a fresh merge folder, as a finished EasyNPC build does."""
    from easynpc_fixture import make_plugin
    def launch(exe, args):
        hooks.logs[str(put(appdata / "Log_20261124_134855_1.txt"))] = log
        make_plugin(mods / "NPC Merge 2026-11-24" / "NPC Appearances Merged.esp", list(masters), forms)
        put(mods / "NPC Merge 2026-11-24" / "build_info.json", "{}")
        return FakeProc(clock=clock)
    return launch

def fake_xedit(data=b"xedit"):
    return lambda ctx: put(Path(ctx.tools) / "xEdit/SSEEdit64.exe", data)

def go_stubs(base, skip=()):
    """Patches for the tool, network and desktop steps of go; enter a test's own patches after these to override one."""
    import modops_mcm, modops_stability
    stubs = {modops.Context: {"validate_live": None},
             modops: {"repair_mod_acls": None, "ensure_7zip": base / "7za.exe", "ensure_skse": None, "ensure_engine_part2": None, "check_skse_sources": [],
                      "acquire": {}, "go_loot": {"status": "SKIPPED"}, "generate": False},
             modops_mcm: {"apply": {"blockers": []}},
             modops_stability: {"capacity": {"over_capacity": False}, "tune": {"status": "PASS"}, "disk_preflight": {"warnings": []}, "skse_scan": {"disabled": []},
                                "loot_sort": {"dirty_plugins": []}, "grass_precache": {"status": "PREGENERATED"},
                                "baseline_status": {"ready": True, "blockers": [], "unverified": []}}}
    return [mock.patch.object(owner, name, return_value=value) for owner, rows in stubs.items() for name, value in rows.items() if name not in skip]

def github_release(repo, sha="ab" * 32):
    name = f"{repo.split('/')[1]}-1.0.zip"
    return {"tag_name": "v1.0", "assets": [{"name": name, "digest": "sha256:" + sha,
                                            "browser_download_url": f"https://github.com/{repo}/releases/download/v1.0/{name}"}]}

def searches(one):  # answers every aliased s<N>:mods(...) search of a batched query with one(its text)
    def query(q, variables=None):
        hits = re.findall(r"(s\d+):(mods\(.*?tags \{ name \} \} \})", q)
        return {a: (one(text, variables) or {}).get("mods") for a, text in hits} if hits else one(q, variables)
    return query
def tier_batch(count=0, auto=0, clicks=0, direct=0, error=None):
    return {"count": count, "auto_direct": auto, "click_count": clicks, "grow_ok": error is None, "grow_error": error, "api_calls": 0,
            "call_budget": "OK", "source_breakdown": {"global_auto_direct": direct}}

class FakeMO2:
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="minimal-smoke-")))
        self.enterContext(mock.patch.dict(os.environ, {
            "MODOPS_LOCAL_SETTINGS": str(self.base / "absent.json"),
            "MODOPS_RULES": str(self.base / "rules.json"),
            "MODOPS_PLUGIN_LIGHT": str(self.base / "absent-plugin-light.json"),
            "MODOPS_BROWSER_DOWNLOADS": str(self.base / "BrowserDownloads"),
            "MODOPS_SKIP_JOB_CHECK": "1",
            "MODOPS_NO_MODEL_CONFIG": "1",
            "MODOPS_DOWNLOAD_CACHE": "off",
            "DBW_NO_OPEN_PAGES": "1",
        }))
        # Synthetic rules (MODOPS_RULES above) are a test seam; go/update refuse them for real
        # runs (require_pinned_rules), tested on its own in test_f4_tool_pins.
        self.enterContext(mock.patch.object(modops, "require_pinned_rules", lambda ctx: None))
        self.enterContext(mock.patch.object(modops, "REPO_PROVENANCE", self.base / "no-provenance.json"))  # the real one costs 0.3 s per read
        # The launch headroom guard reads real RAM/VRAM and may stop LLM servers: tests never do.
        import modops_hostlock
        for name in ("guard_game_launch", "handoff_gpu_to_skyrim"):
            self.enterContext(mock.patch.object(modops_hostlock, name, lambda *_a, **_kw: None))
        # F-07: keyless and isolated from the host's Credential Manager.
        import modops_nexus_api
        self.enterContext(mock.patch.object(modops_nexus_api, "read_credential", lambda **_kw: None))
        trust_synthetic_tools(self)
        # F2: a fake tree carries none of the critical reports (LOOT, SKSE scan, masters, ...), so
        # go-level smoke tests hold the F2 gates open-neutral; test_f2_critical_gates covers them.
        for target, value in (("critical_gate_failures", lambda *a, **k: []),
                              ("critical_outcome", lambda report, outcome: outcome)):
            self.enterContext(mock.patch.object(modops, target, value))
        if not getattr(self, "REAL_HOST_PROBES", False):
            import modops_autodebug, modops_models, modops_stability, modops_vfs_engine
            for tgt, attr, fn in (
                (modops_stability, "hardware_report", _synthetic_hw),
                (modops_stability, "planning_hardware", _synthetic_plan_hw),
                (modops_models, "detect", _offline_models),
                (modops_vfs_engine.time, "sleep", lambda *_a, **_k: None),
                (modops, "build_identity", _cached_build_identity),
                (modops_autodebug, "event_evidence", lambda *_a, **_k: None),
                (os, "fsync", lambda fd: os.fstat(fd) and None),
            ):
                self.enterContext(mock.patch.object(tgt, attr, side_effect=fn))
        self.mo2 = self.base / "MO2"
        self.game = self.base / "Game"
        self.ini = self.base / "MyGames"
        for p in [self.mo2 / "mods", self.mo2 / "profiles", self.mo2 / "downloads",
                  self.game / "Data", self.ini]:
            p.mkdir(parents=True, exist_ok=True)
        (self.mo2 / "ModOrganizer.exe").write_bytes(b"fake MO2")
        (self.game / "SkyrimSE.exe").write_bytes(b"fake game")
        (self.game / "runtime.version").write_text("1.7.104\n", encoding="utf-8")
        (self.game / "skse64_loader.exe").write_bytes(b"fake SKSE")
        (self.game / "skse64_1_7_104.dll").write_bytes(b"fake SKSE")
        self.args = argparse.Namespace(
            mo2=str(self.mo2), game_root=str(self.game), ini_dir=str(self.ini),
            downloads=str(self.mo2 / "downloads"), backup_dir=str(self.base / "backups"),
            tools_dir=str(self.base / "tools"), profile="Smoke", catalog=str(self.base / "catalog.json"),
            dry_run=False, wait_seconds=0, launch_timeout=0, apply=False, no_world_qa=True, world_review=False)
        self.ctx = modops.Context(self.args)
        self.ctx.rules = {}

    def official_font_assets(self, missing=()):
        """Opt-in official BSA layout for go tests unrelated to font availability."""
        from _helpers import bsa_file
        resources = {
            "interface/fontconfig_cn.txt": (
                b'fontlib "Interface\\fonts_cn.swf"\n'
                b'map "$EverywhereFont" = "DFMing-B5 Otf W9" Normal\n'),
            "interface/fonts_cn.swf": b"FWSsynthetic-official-font",
        }
        for name in missing:
            del resources[name]
        path = self.game / "Data" / "Skyrim - Interface.bsa"
        path.write_bytes(bsa_file(resources, compressed=True, embedded=True))
        return path

    def entry(self, name="Example Mod", **kw):
        data = {"name": name, "enabled": True, "priority": 0, "kind": "local",
                "modid": 0, "fileid": None, "archive": "", "version": "1.0", "plugins": []}
        data.update(kw)
        return data

    def catalog(self, entries):
        modops.write_json(self.base / "catalog.json",
                          {"schema": "modops.modlist-catalog.v1", "entries": entries})

    def pf(self, *parts):
        return self.ctx.profile_dir.joinpath(*parts)

    def mp(self, *parts):
        return self.mo2.joinpath("mods", *parts)

    def profile_files(self, **texts):
        """profile_files(modlist="+A\n", plugins="*A.esp\n") writes those .txt files of the Smoke profile."""
        for name, text in texts.items():
            put(self.ctx.profile_dir / f"{name}.txt", text)

    def cli_args(self):
        return ["--profile", "Smoke", "--mo2", str(self.mo2), "--game-root", str(self.game), "--ini-dir", str(self.ini), "--catalog", str(self.base / "catalog.json")]

class FakeEasyNpc(FakeMO2):
    """FakeMO2 with the Lux mod, an EasyNPC tool folder and its log folder."""
    SPEC = {"enabled": True, "idle_wait_seconds": 0}
    MODLIST = "+Lux\n"

    def setUp(self):
        super().setUp()
        self.profile, self.appdata, self.clock, self.starts = self.ctx.profile_dir, self.base / "localappdata" / "EasyNPC", FakeClock(), 0
        self.profile_files(modlist=self.MODLIST)
        put(self.mo2 / "mods/Lux/Lux.esp")
        put(self.mo2 / "tools/EasyNPC-0.9.6/EasyNPC.exe")
        self.appdata.mkdir(parents=True)

    def autogen(self, hooks, **kw):
        import modops_autogen
        return modops_autogen.autogen_easynpc(self.ctx, dict(self.SPEC, local_appdata=str(self.appdata)), hooks,
                                              **{"snapshot": lambda ctx, mods=(): self.base / "snap", "restore": lambda s: None, **kw})

    def run_easynpc(self, log, **plugin):
        hooks = make_hooks(self.clock)
        launch = easynpc_launch(self.mo2 / "mods", self.appdata, hooks, self.clock, log, **plugin)
        def counted(exe, args):
            self.starts += 1
            return launch(exe, args)
        hooks.launch = counted
        return self.autogen(hooks)

class FakeLod(FakeMO2):
    """FakeMO2 with the Lux mod and scripted TexGen, xLODGen and DynDOLOD runs."""
    def setUp(self):
        super().setUp()
        self.profile, self.clock, self.restores = self.ctx.profile_dir, FakeClock(), []
        self.add_mod("Lux", plugin="Lux.esp")
        self.profile_files(modlist="+Lux\n+DynDOLOD Output\n")
        put(self.ctx.tools / "xlodgen/x/xLODGenx64.exe")
        for name in ("check_terrain", "write_terrain_options"): self.enterContext(mock.patch("modops_autogen." + name, return_value={}))

    def add_mod(self, name, plugin=None, files=()):
        folder = self.mo2 / "mods" / name
        folder.mkdir(parents=True, exist_ok=True)
        for rel, data in (*(((plugin, b"P" * 10),) if plugin else ()), *((rel, b"x") for rel in files)):
            put(folder / rel, data)
        return folder

    def tools_installed(self):
        self.add_mod("DynDOLOD 3 Standalone", files=["DynDOLOD.exe", "TexGen.exe"])

    def hooks_for_success(self, fail_exe=None):
        import modops_autogen as ag
        hooks, started = make_hooks(self.clock), []
        def launch(exe, args):
            exe = Path(exe)
            started.append(exe.name)
            if exe.name != fail_exe:
                put(Path(args[1][3:].rstrip("\\")) / "out.bin", exe.name.encode())
                tool = next(t for t in ("texgen", "xlodgen", "dyndolod") if t in exe.stem.lower())
                hooks.logs[str(exe.parent / ag.DEFAULT_TOOLS[tool]["log"])] = "Done\nLOD generation done.\nTexGen completed successfully\nDynDOLOD plugins generated successfully\n" + "".join(
                    f"LODGen generated object LOD for {w} successfully\n" for w in ag.DEFAULT_WORLDSPACES)
            return FakeProc(clock=self.clock)
        hooks.launch, hooks.started = launch, started
        return hooks

class FakeBodySlide(FakeMO2):
    """FakeMO2 with a BodySlide tool mod and one SliderSet source mod per GROUPS row; the last group is the one built."""
    TOOL = "BodySlide and Outfit Studio 6.1.0"
    GROUPS = {"CBBE": "CBBE", "3BA": "CBBE Bodies"}

    def setUp(self):
        super().setUp()
        self.slides = lambda mod: self.mo2 / "mods" / mod / "CalienteTools" / "BodySlide"
        self.profile_files(modlist="".join(f"+{mod}\n" for mod in (self.TOOL, *self.GROUPS)))
        exe = put(self.slides(self.TOOL) / "BodySlide.exe", b"pinned-body-fixture")
        put(exe.with_name("Config.xml"), "<Config><TargetGame>-1</TargetGame><GameDataPath></GameDataPath><OutputDataPath></OutputDataPath><GameDataPaths><SkyrimSpecialEdition></SkyrimSpecialEdition></GameDataPaths></Config>")
        for mod, name in self.GROUPS.items():
            for rel, text in ((f"SliderSets/{mod}.osp", "<SliderSet/>"), (f"SliderGroups/{mod}.xml", f'<SliderGroups><Group name="{name}"/></SliderGroups>'), ("ShapeData/shape.nif", "shape v1"),
                              ("SliderPresets/p.xml", '<SliderPresets><Preset name="CBBE Curvy"><Group name="CBBE"/></Preset><Preset name="CBBE Slim"><Group name="CBBE"/></Preset></SliderPresets>')):
                put(self.slides(mod) / rel, text)
        self.config = {"enabled": True, "tool_mod": self.TOOL, "source_mods": list(self.GROUPS), "preset": "CBBE Curvy", "groups": [name], "output_mod": "BodySlide Output",
                       "tool_sha256": modops.sha256(exe), "timeout_seconds": 30}
        self.target = self.mo2 / "mods" / "BodySlide Output"
        for name in ("modops_worldqa.mo2_running", "modops.skyrim_running"):
            self.enterContext(mock.patch(name, return_value=False))

class FakeRenewal(FakeMO2):
    """FakeMO2 with an active OldMod and a downloaded NewMod archive to renew it with."""
    def setUp(self):
        super().setUp()
        from _helpers import group, plugin_bytes
        self.prof, self.state, esp = self.ctx.profile_dir, self.base / "state", plugin_bytes([group("DIAL", b"")])
        (self.prof / "saves").mkdir(parents=True)
        self.profile_files(modlist="+OldMod\n", plugins="*Skyrim.esm\n*OldMod.esp\n", loadorder="Skyrim.esm\nOldMod.esp\n")
        put(self.mo2 / "mods/OldMod/OldMod.esp", esp)
        self.catalog([self.entry("OldMod", kind="nexus", category="Animation", modid=1111, fileid=2222, plugins=["OldMod.esp"], priority=1)])
        self.sha = modops.sha256(zip_file(self.mo2 / "downloads/NewMod-1.0.zip", {"NewMod.esp": esp}))
        for name in ("modops_worldqa.mo2_running", "modops.skyrim_running"):
            self.enterContext(mock.patch(name, return_value=False))

    def renew(self, spec, execute=True, **kw):
        import modops_size
        return modops_size.execute_renewal(self.ctx, spec, execute=execute, **{"save_mode": "clean_save", "state_dir": self.state, "snap_root": self.base / "snaps", **kw})

class FakeCuration(FakeMO2):
    """FakeMO2 with one catalogue row, one Nexus category slot and SOURCES as the pinned GitHub mods."""
    SOURCES = []
    PAGE = 6

    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True)
        self.catalog([self.entry("BaseMod", modid=10, fileid=100)])
        self.slots = put(self.base / "slots.json", json.dumps({"schema": "modops.renewal-slots.v1", "slots": [], "exclude_patterns": [],
                                                               "tier_expansion_categories": [{"nexus_category": "Alpha", "category": "Core", "quota": 1}]}))
        self.gsrc = put(self.base / "global.json", json.dumps({"schema": "modops.global-sources.v1", "curated_entries": [
            {"kind": "github", "platform": "github", "repo": "auth/" + row["name"], "category": "Core", "plugins": [], **row} for row in self.SOURCES]}))
        self.queries, self.next_id = [], 5000

    def query(self, q, _v=None):
        self.queries.append(q)
        nodes = [{"modId": self.next_id + i, "name": f"Nx {self.next_id + i}", "summary": "SE", "version": "1.0"} for i in range(self.PAGE)]
        self.next_id += self.PAGE
        return {"mods": {"nodes": nodes}}

class ModelSettings:
    """A temporary local-settings.json holding DOC, with no API key in the environment."""
    DOC = {"models": {}}

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="dbw-models-")))
        self.cfg = put(self.root / "local-settings.json", json.dumps(self.DOC))
        self.enterContext(mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.root / "local"), **dict.fromkeys(("APPDATA", "USERPROFILE", "PROGRAMFILES"), str(self.root / "home"))}))
        for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "MODOPS_ALLOW_PAID_API"):
            os.environ.pop(name, None)

    def doc(self):
        return json.loads(self.cfg.read_text(encoding="utf-8"))
