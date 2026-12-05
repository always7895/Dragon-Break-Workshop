"""Sole UAC helper (OD-1 A). Python only reads the registry; the ps1 writes.

Nothing is staged before UAC: the prompt carries only source paths and their SHA-256 pins.
The elevated -EncodedCommand stub seals %SystemRoot%\\Temp\\dbw-<128-bit random> (SYSTEM +
Administrators only), copies and re-hashes the ps1 there and runs only that copy."""
import base64, ctypes, hashlib, json, os, re, shutil, subprocess, sys, time, uuid
from pathlib import Path
from types import SimpleNamespace

ELEVATED_CHECKS = ("vcredist", "dotnet_desktop", "defender_exclusions", "pagefile", "long_paths", "wer")
ALLOWED_ACTIONS, INSTALLERS = frozenset(ELEVATED_CHECKS), ("vcredist", "dotnet_desktop")
STATES = ("COMPLIANT", "MISSING", "NOT_APPLICABLE", "SETTLED", "UNVERIFIED")
TASK_SCHEMA, RESULT_SCHEMA, ROLLBACK_SCHEMA, RECEIPT_SCHEMA = (f"dragonbreak.elevation-{n}.v1" for n in ("task", "result", "rollback", "receipt"))
PAGEFILE_MIN_MB, FLOOR_MB, DISK_RESERVE_MB, MAX_ROOTS, WAIT_S, RESULT_CAP, EXIT_TIMEOUT = 20480, 49152, 16384, 3, 1800, 65536, 1460
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PS1 = Path(__file__).with_name("bootstrap-elevated.ps1")
EXIT_STATUS = {0: "PROVISIONED", 10: "REBOOT_REQUIRED", 22: "DECLINED", EXIT_TIMEOUT: "FAILED_TIMEOUT",
               25: "FAILED_SCRIPT_HASH", 26: "STAGE_COLLISION_REFUSED", 27: "STAGE_ACL_REFUSED"}
VC_KEY = r"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64"
PS_FLAGS = "-NoProfile -NoLogo -NonInteractive -ExecutionPolicy Bypass"
# Runs elevated. Only $-variables and doubled-quote literals are substituted (ps_quote).
STUB = r"""$ErrorActionPreference = 'Stop'
$env:PATH = "$env:SystemRoot\System32;$env:SystemRoot;$env:SystemRoot\System32\WindowsPowerShell\v1.0"
$env:PATHEXT = '.COM;.EXE'
$env:PSModulePath = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\Modules"
$rng = New-Object byte[] 16
[Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($rng)
$dir = Join-Path $env:SystemRoot ('Temp\dbw-' + (($rng | ForEach-Object { $_.ToString('x2') }) -join ''))
if (Test-Path -LiteralPath $dir) { exit 26 }
$sec = New-Object Security.AccessControl.DirectorySecurity
$sec.SetSecurityDescriptorSddlForm('O:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)')
$code = 29
try {
    [void][IO.Directory]::CreateDirectory($dir, $sec)
    $acl = [IO.Directory]::GetAccessControl($dir)
    $sids = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]) | ForEach-Object { $_.IdentityReference.Value } | Sort-Object -Unique) -join ','
    $owner = $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value
    if (-not $acl.AreAccessRulesProtected -or $sids -cne 'S-1-5-18,S-1-5-32-544' -or $owner -cnotmatch '^S-1-5-(18|32-544)$') { $code = 27 } else {
        $ps1 = Join-Path $dir 'bootstrap-elevated.ps1'
        Copy-Item -LiteralPath @SRC@ -Destination $ps1
        if ((Get-FileHash -LiteralPath $ps1 -Algorithm SHA256).Hash.ToLowerInvariant() -cne @SHA@) { $code = 25 } else {
            & $ps1 -TaskFile @TASK@ -TaskSha256 @TASKSHA@ -SealedDir $dir @ROLLBACK@
            $code = $LASTEXITCODE
        }
    }
} catch { $code = 29 }
Remove-Item -LiteralPath $dir -Recurse -Force -ErrorAction SilentlyContinue
exit $code
"""
SAFE_RE = re.compile(r'^[A-Za-z]:\\[^*?%"<>|\r\n]*$')
WER_KEY, DUMPS = r"SOFTWARE\Microsoft\Windows\Windows Error Reporting", r"\LocalDumps\SkyrimSE.exe"
_LATCH = []

class ElevationError(RuntimeError):
    def __init__(self, message, code=20):
        super().__init__(message)
        self.code = code
def _sha256(path):
    with open(path, "rb") as f: return hashlib.file_digest(f, "sha256").hexdigest()
def _ok(v): return "COMPLIANT" if v else "MISSING"
def _fold(p): return os.path.normcase(str(p)).rstrip("\\/")
def _under(c, p): return _fold(c) == _fold(p) or _fold(c).startswith(_fold(p) + os.sep)
def _read_json(path):
    try: return json.loads(path.read_bytes()) if 0 < path.stat().st_size <= RESULT_CAP else None
    except (OSError, ValueError): return None
def _reg(hive, key, name):
    import winreg
    try:
        with winreg.OpenKey(getattr(winreg, f"HKEY_{hive}"), key, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as h: return winreg.QueryValueEx(h, name)[0]
    except OSError: return None

def check_root(path, *, host=None):
    s, host, home = str(path or ""), host or NativeHost(None), os.environ.get("USERPROFILE") or ""
    sys_users = (os.environ.get("SystemDrive") or (os.environ.get("SystemRoot") or r"C:\Windows")[:2]).rstrip("\\/") + r"\Users"
    bad = [os.environ.get(k) for k in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData", "TEMP", "TMP")]
    ok = SAFE_RE.match(s) and len(s) > 3 and os.path.normpath(s) == s and not {".", ".."} & set(s[3:].split("\\"))
    ok = ok and not any(b and (_under(s, b) or _under(b, s)) for b in bad) and not any(h and _under(h, s) for h in (home, os.path.dirname(home), sys_users))
    if not ok or not host.drive_fixed(s) or any(host.is_reparse(p) for p in (Path(s), *Path(s).parents)): raise ElevationError(f"ROOT_REJECTED: {s!r}")
    return s
def pagefile_target(ram_mb, *, floor_mb=FLOOR_MB, minimum=PAGEFILE_MIN_MB):
    up = lambda v: -(-int(v) // 1024) * 1024
    maximum = up(max(minimum, floor_mb - int(ram_mb)))
    return max(4096, up(maximum // 2)), maximum
def pagefile_plan(entries, ram_mb, free_mb, drive="C:"):
    if entries is None: return "UNVERIFIED", None
    rows, (init, top) = [str(e).strip() for e in entries if str(e).strip()], pagefile_target(ram_mb)
    sizes = [[int(v) for v in r.split()[1:3] if v.isdigit()] for r in rows]
    if any(r.startswith("?:") or len(z) < 2 or z == [0, 0] for r, z in zip(rows, sizes)) or sum(z[1] for z in sizes) >= top: return "COMPLIANT", None
    cur = next((z for r, z in zip(rows, sizes) if r[:2].casefold() == drive.casefold()), [0, 0])
    if free_mb + cur[1] - top < DISK_RESERVE_MB: return "SETTLED", None
    return "MISSING", [r for r in rows if r[:2].casefold() != drive.casefold()] + [f"{drive}\\pagefile.sys {max(init, cur[0])} {max(top, cur[1])}"]
def under_test_runner():
    return "unittest" in sys.modules or "pytest" in sys.modules or bool(os.environ.get("PYTEST_CURRENT_TEST"))
def console_interactive():
    """A real console user who can answer UAC; never true under a test runner."""
    return bool(sys.stdin and sys.stdin.isatty()) and not under_test_runner()
def vcredist_registry_ok(): return _reg("LOCAL_MACHINE", VC_KEY, "Installed") == 1
class NativeHost:
    """Read-only probes. vcredist_ok / dotnet_desktop_ok / interactive_hook are injectable;
    .NET Desktop stays UNVERIFIED without a probe (shortcut: add a runtime-folder probe when M2 pins a version)."""
    def __init__(self, bootstrap, *, vcredist_ok=None, dotnet_desktop_ok=None, interactive_hook=None):
        self.b, self.hook = bootstrap, interactive_hook
        self.vc = vcredist_ok or getattr(bootstrap, "vcredist_ok", None) or vcredist_registry_ok
        self.dn = dotnet_desktop_ok or getattr(bootstrap, "dotnet_desktop_ok", None)
    def drive_fixed(self, s): return ctypes.WinDLL("kernel32").GetDriveTypeW(ctypes.c_wchar_p(s[:3])) == 3
    def is_reparse(self, p): return os.path.lexists(p) and bool(getattr(os.lstat(p), "st_file_attributes", 0) & 0x400)
    def interactive(self): return bool(self.hook()) if self.hook else console_interactive()
    def vcredist(self): return _ok(self.vc())
    def dotnet_desktop(self): return _ok(self.dn()) if self.dn else "UNVERIFIED"
    def defender_exclusions(self):
        cmd = "$s = Get-MpComputerStatus -ErrorAction Stop\n'MODE=' + $s.AMRunningMode + '|' + $s.AntivirusEnabled\n(Get-MpPreference).ExclusionPath"
        env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}  # a pwsh parent's PS7 path breaks 5.1 modules
        out = subprocess.run([str(powershell_exe()), "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True, text=True, timeout=90, env=env, creationflags=NO_WINDOW)
        roots = [r for r in (self.b.game_root, self.b.mo2_root, getattr(self.b, "cache_root", None)) if r]
        return exclusion_state([] if out.returncode else out.stdout.split("\n"), roots, _read_json(Path(self.b.project_root) / ".bootstrap" / "elevation-receipt.json"))
    def pagefile_plan(self):
        class MS(ctypes.Structure): _fields_ = [("n", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(f"q{i}", ctypes.c_ulonglong) for i in range(7)]
        ms, k, drive = MS(n=ctypes.sizeof(MS)), ctypes.WinDLL("kernel32"), os.environ.get("SystemDrive") or "C:"
        k.GlobalMemoryStatusEx.argtypes, k.GlobalMemoryStatusEx.restype = [ctypes.POINTER(MS)], ctypes.c_int
        rows = _reg("LOCAL_MACHINE", r"SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management", "PagingFiles")
        if not k.GlobalMemoryStatusEx(ctypes.byref(ms)): return "UNVERIFIED", None
        return pagefile_plan([rows] if isinstance(rows, str) else rows, ms.q0 // 2**20, shutil.disk_usage(drive + "\\").free // 2**20, drive)
    def pagefile(self): return self.pagefile_plan()[0]
    def long_paths(self): return _ok(_reg("LOCAL_MACHINE", r"SYSTEM\CurrentControlSet\Control\FileSystem", "LongPathsEnabled") == 1)
    def wer(self):
        d = [[_reg(h, WER_KEY + DUMPS, n) for n in ("DumpFolder", "DumpType", "DumpCount")] for h in ("CURRENT_USER", "LOCAL_MACHINE")]
        ok = any(f and Path(os.path.expandvars(f)).is_dir() and (t or 0) >= 1 and (c or 0) >= 1 for f, t, c in d)
        return _ok(ok and 1 in (_reg("LOCAL_MACHINE", WER_KEY, "DontShowUI"), _reg("CURRENT_USER", WER_KEY, "DontShowUI")))
def exclusion_state(lines, roots, last_receipt):
    """Unreadable exclusions trust the last receipt for the same roots."""
    head, *rest = [l.strip() for l in lines if l.strip()] or [""]
    if not head.startswith("MODE="): return "UNVERIFIED"
    if head != "MODE=Normal|True": return "NOT_APPLICABLE"
    if not any(l.startswith("N/A") for l in rest): return _ok(all(any(_under(r, e) for e in rest) for r in roots))
    last = last_receipt or {}
    same = sorted(map(_fold, roots)) == sorted(map(_fold, last.get("exclusion_roots") or []))
    step = same and last.get("actions", {}).get("defender_exclusions", {}).get("status")
    return "SETTLED" if step == "BLOCKED_BY_POLICY" else _ok(step in ("APPLIED", "ALREADY_COMPLIANT"))
def probe(bootstrap, host=None):
    host, out = host or NativeHost(bootstrap), {}
    for c in ELEVATED_CHECKS:
        try: out[c] = getattr(host, c)()
        except (OSError, KeyError, ValueError, AttributeError, subprocess.SubprocessError): out[c] = "UNVERIFIED"
    return {c: s if s in STATES else "UNVERIFIED" for c, s in out.items()}
def plan_actions(state): return [c for c in ELEVATED_CHECKS if state.get(c) == "MISSING"]
def prompt_count(plan): return 1 if plan else 0
def apply_plan(state, outcome): return {**state, **{c: outcome[c] for c in plan_actions(state) if outcome.get(c) in ("COMPLIANT", "SETTLED")}}

def build_task(bootstrap, plan, host=None):
    host, b = host or NativeHost(bootstrap), bootstrap
    if not plan or not set(plan) <= ALLOWED_ACTIONS: raise ElevationError("TASK_INVALID")
    r = {k: check_root(getattr(b, k), host=host) for k in ("project_root", "game_root", "mo2_root", "backup_dir")}
    r["cache_root"], installers, run_id = check_root(b.cache_root, host=host) if getattr(b, "cache_root", None) else None, [], uuid.uuid4().hex
    for c in (p for p in INSTALLERS if p in plan):
        pin = b.installers[c]
        path = Path(pin["path"])
        if path.name != pin["filename"] or path.parent != Path(r["project_root"], ".bootstrap", "downloads") or _sha256(path) != pin["sha256"]: raise ElevationError(f"INSTALLER_PIN_MISMATCH: {c}", 21)
        if host.is_reparse(path) or os.stat(path).st_nlink > 1: raise ElevationError(f"INSTALLER_SOURCE_REFUSED: {c}", 21)
        installers.append(dict(check=c, path=str(path), sha256=pin["sha256"], filename=path.name))
    return {"schema": TASK_SCHEMA, "run_id": run_id, "actions": [c for c in ELEVATED_CHECKS if c in plan], **r, "dump_folder": str(Path(r["backup_dir"], "wer-dumps")),
            "installers": installers, "settings_sha256": _sha256(Path(r["project_root"], "config", "local-settings.json")),
            "exclusion_roots": [x for x in (r["game_root"], r["mo2_root"], r["cache_root"]) if x][:MAX_ROOTS],
            "pagefile": host.pagefile_plan()[1] if "pagefile" in plan else None}
def _shell_execute(file, params):
    """Sole runas site; the latch refuses a second prompt (D-2)."""
    if _LATCH: raise ElevationError("second UAC prompt refused in this run", 22)
    _LATCH.append(str(file))
    from ctypes import wintypes as w
    class SEI(ctypes.Structure): _fields_ = [("cb", w.DWORD), ("fMask", w.ULONG), ("hwnd", w.HWND), *((n, w.LPCWSTR) for n in ("verb", "file", "params", "dir")), ("nShow", ctypes.c_int), ("hInst", w.HINSTANCE), ("idl", ctypes.c_void_p), ("cls", w.LPCWSTR), ("hkey", w.HKEY), ("hot", w.DWORD), ("icon", w.HANDLE), ("hProcess", w.HANDLE)]
    info = SEI(cb=ctypes.sizeof(SEI), fMask=0x40, verb="runas", file=str(file), params=params, nShow=0)
    shell, k = ctypes.WinDLL("shell32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    for f, a, r in ((shell.ShellExecuteExW, [ctypes.POINTER(SEI)], w.BOOL), (k.WaitForSingleObject, [w.HANDLE, w.DWORD], w.DWORD), (k.GetExitCodeProcess, [w.HANDLE, ctypes.POINTER(w.DWORD)], w.BOOL), (k.CloseHandle, [w.HANDLE], w.BOOL)): f.argtypes, f.restype = a, r
    if not shell.ShellExecuteExW(ctypes.byref(info)) or not info.hProcess: return 22 if ctypes.get_last_error() == 1223 else 29
    try:
        code = w.DWORD(29)
        if k.WaitForSingleObject(info.hProcess, WAIT_S * 1000) != 0: return EXIT_TIMEOUT
        return code.value if k.GetExitCodeProcess(info.hProcess, ctypes.byref(code)) else 29
    finally: k.CloseHandle(info.hProcess)
def ps_quote(text):
    s = str(text)
    if not SAFE_RE.match(s): raise ElevationError(f"UNSAFE_PATH: {s!r}")
    return "'" + s.replace("'", "''") + "'"
def elevated_args(ps1, ps1_sha, task_path, task_sha, *, rollback=False):
    """powershell.exe arguments: fixed flags plus the sealing stub as UTF-16LE base64 (no -File TOCTOU)."""
    if not all(re.fullmatch(r"[0-9a-f]{64}", h) for h in (ps1_sha, task_sha)): raise ElevationError("HASH_SPEC")
    stub = STUB
    for key, value in (("@SRC@", ps_quote(ps1)), ("@SHA@", f"'{ps1_sha}'"), ("@TASK@", ps_quote(task_path)),
                       ("@TASKSHA@", task_sha), ("@ROLLBACK@", "-Rollback" if rollback else "")):
        stub = stub.replace(key, value)
    return f"{PS_FLAGS} -EncodedCommand {base64.b64encode(stub.encode('utf-16-le')).decode('ascii')}"
def powershell_exe():
    """%SystemRoot%\\System32\\WindowsPowerShell\\v1.0\\powershell.exe from GetSystemDirectoryW, never PATH."""
    buf = ctypes.create_unicode_buffer(260)
    if not ctypes.WinDLL("kernel32").GetSystemDirectoryW(buf, 260): raise ElevationError("SYSTEM_DIRECTORY_UNAVAILABLE")
    return Path(buf.value, "WindowsPowerShell", "v1.0", "powershell.exe")
def launch_elevated(ps1, task_path, task_sha, *, rollback=False):
    return _shell_execute(powershell_exe(), elevated_args(ps1, _sha256(ps1), task_path, task_sha, rollback=rollback))
def install_single(exe): return _shell_execute(Path(exe), "/install /quiet /norestart")
def scan_files(paths, *, scanner=None):
    """D-9 hook: M2 has no scanner outside the ps1, so every binary fails closed."""
    files = {str(p): "CLEAN" if scanner and scanner(Path(p)) == 0 else "NOT_CLEAN" for p in paths}
    return {"status": "CLEAN" if scanner and files and set(files.values()) == {"CLEAN"} else "BINARY_SOURCE_REFUSED_D9", "files": files}
PLATFORM_RE = re.compile(r"(\d+\.\d+\.\d+\.\d+)(?:-(\d+))?", re.ASCII)
def defender_scanner(root, fallback):
    """Twin of ps1 Get-DefenderScanner: newest a.b.c.d[-rev] folder (same file name as fallback), no reparse points; the ps1 runs Test-Signed first."""
    rp = lambda p: NativeHost.is_reparse(None, p)  # CurrentVersion is a junction; a planted junction must not win either
    dirs = [(m, p) for p in (Path(root).iterdir() if Path(root).is_dir() else ()) if (m := PLATFORM_RE.fullmatch(p.name)) and p.is_dir() and not rp(p)]
    exe = max(dirs, key=lambda d: (tuple(map(int, d[0][1].split("."))), int(d[0][2] or 0)))[1] / Path(fallback).name if dirs else Path(fallback)
    return exe if exe.is_file() and not rp(exe) else None
def _finish(bootstrap, receipt):
    path = Path(bootstrap.project_root, ".bootstrap", "elevation-receipt.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    (tmp := path.with_name(f"{path.name}.{os.getpid()}.tmp")).write_text(json.dumps(receipt, indent=2, sort_keys=True), encoding="utf-8")
    return os.replace(tmp, path) or receipt
def run(bootstrap, *, host=None, launcher=None):
    host = host or NativeHost(bootstrap)
    plan = plan_actions(state := probe(bootstrap, host))
    rec = dict(schema=RECEIPT_SCHEMA, run_id=None, created_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), uac_prompts=0, plan=plan, state=state, exit_code=0, actions={}, reboot_reasons=[])
    if not plan or not host.interactive(): return _finish(bootstrap, {**rec, "status": "ELEVATION_REQUIRED_NONINTERACTIVE", "exit_code": 22} if plan else {**rec, "status": "ALREADY_COMPLIANT"})
    try: task = build_task(bootstrap, plan, host)
    except (ElevationError, OSError, KeyError) as e: return _finish(bootstrap, {**rec, "status": "FAILED", "exit_code": getattr(e, "code", 20), "detail": str(e)})
    run_dir, data = Path(task["project_root"], ".bootstrap", "elevate", task["run_id"]), json.dumps(task, indent=2, sort_keys=True).encode()
    run_dir.mkdir(parents=True, exist_ok=True)
    for name, body in (("task.json", data), ("result.json", b""), ("rollback.json", b"")): (run_dir / name).write_bytes(body)
    Path(task["dump_folder"]).mkdir(parents=True, exist_ok=True)
    code = (launcher or launch_elevated)(PS1, run_dir / "task.json", sha := hashlib.sha256(data).hexdigest())
    res = _read_json(run_dir / "result.json") or {}
    res = res if (res.get("schema"), res.get("run_id")) == (RESULT_SCHEMA, task["run_id"]) else {}
    post, actions, reasons = probe(bootstrap, host), {c: dict((res.get("steps") or {}).get(c) or {"status": "NOT_RUN"}) for c in plan}, list(res.get("reboot_reasons") or [])
    for c, step in actions.items():
        if str(step.get("status")).startswith("APPLIED") and post[c] not in ("COMPLIANT", "SETTLED", "NOT_APPLICABLE"): step["status"] = "FAILED_POSTCONDITION"
    status = "FAILED_HOST_POLICY" if code == 20 and res.get("reason") == "CONSTRAINED_LANGUAGE" else EXIT_STATUS.get(code, "FAILED")
    if status == "PROVISIONED": status = "PARTIAL" if any(str(s.get("status")).startswith("FAILED") for s in actions.values()) else "PROVISIONED_RESTART_RECOMMENDED" if reasons else status
    for name in ("task.json", "result.json"): (run_dir / name).unlink(missing_ok=True)
    rec.update(run_id=task["run_id"], uac_prompts=1, status=status, exit_code=code, actions=actions, reboot_reasons=reasons, exclusion_roots=task["exclusion_roots"])
    return _finish(bootstrap, {**rec, "task_sha256": sha, "rollback_file": str(run_dir / "rollback.json"), "ps1_sha256": _sha256(PS1) if PS1.is_file() else None})
def main(argv=None):
    a = sys.argv[1:] if argv is None else list(argv)
    if not a or a[0] not in ("--check-only", "--apply", "--rollback"): return print("usage: --check-only|--apply|--rollback [project]") or 2
    proj = Path(a[1]) if len(a) > 1 else Path(__file__).resolve().parents[1]
    s = json.loads((proj / "config" / "local-settings.json").read_text(encoding="utf-8"))
    b = SimpleNamespace(project_root=str(proj), game_root=s.get("game_root"), mo2_root=s.get("mo2_root"), cache_root=s.get("download_cache_dir"), backup_dir=s.get("backup_dir"), installers={})
    if a[0] == "--rollback":
        rb = Path((_read_json(proj / ".bootstrap" / "elevation-receipt.json") or {}).get("rollback_file") or "")
        return launch_elevated(PS1, rb.with_name("task.json"), _sha256(rb), rollback=True) if rb.is_file() else 20
    print(json.dumps({"state": (state := probe(b)), "plan": (plan := plan_actions(state)), "uac_prompts": prompt_count(plan)}, indent=2))
    return run(b)["exit_code"] if a[0] == "--apply" else 0

if __name__ == "__main__":
    sys.exit(main())
