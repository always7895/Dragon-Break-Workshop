"""Rule NXM-1, the known nxm-registration startup box of MO2 (PLAN-S5a-NXM-1 [R7] 2.1-2.6, S5a-2c). Synthetic only: a fake MO2 (a Python process with a ctypes window
of class Qt662QWindowIcon titled `Failed`, then a `Mod Organizer v` main window, and a fake mo_interface.log in a temp root) runs inside a job object of its own that the
Windows PowerShell 5.1 harness has joined, so scripts/runtime/SkyrimQa.ps1 runs its real owned-mode code (Start-QaGame, Stop-QaGame) against it. No MO2, game, Steam or user
data is touched. The harness replaces only two seams after dot-sourcing the library: the process start (Start-QaOwnedMo2Process) and the game candidate.

The live-window cases need the library's sampler to find a real top-level window of a live fake process, a capability no earlier module exercised and that runner21 (NETWORK SERVICE,
session 0) did not have (CI repair 1). A preflight therefore runs first (PreflightTests): when it fails, those cases are skipped visibly and the preflight itself fails under CI or
GITHUB_ACTIONS (a visible skip off CI), with one structured diagnostic. PreflightMismatchTests prove that on forced mismatches (child runs of this module). Test-only environment
knobs: MODOPS_NXM_TEST_FORCE_PREFLIGHT (hidden | other_pid | other_hwnd | lower_title | preamble_skip | preamble_throws | ledger_throws | group_fails | create_fails), MODOPS_NXM_TEST_ONLY_PREFLIGHT, MODOPS_NXM_TEST_PREFLIGHT_SECONDS, MODOPS_NXM_META_CHILD, MODOPS_NXM_TEST_LIBRARY,
MODOPS_NXM_TEST_TMP, MODOPS_REQUIRE_LIVE_WINDOWS (1: a class C runner fails the preflight instead of skipping it), MODOPS_TEST_PREFLIGHT_ENV (service0: the diagnostic's
environment facts are rewritten to the CI fixture's, for the meta tests), MODOPS_NXM_TEST_PIDLOG (a ledger of the helper processes the rig starts)."""
import ast
import atexit
import concurrent.futures
import copy
import ctypes
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from mo2fixture import modops

ROOT = Path(__file__).resolve().parents[1]
# The mutation runner points this at a mutated copy of the library; the tests read and run exactly that file.
LIBRARY = Path(os.environ.get("MODOPS_NXM_TEST_LIBRARY") or ROOT / "scripts" / "runtime" / "SkyrimQa.ps1")
PYTHON = getattr(sys, "_base_executable", sys.executable)  # a venv launcher would start the real interpreter as a child of the one the job holds
BACKSLASH = chr(92)
PS = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"

FAKE = r'''
import os, sys, time, ctypes, subprocess
from ctypes import wintypes
try:
    ctypes.WinDLL("imm32").ImmDisableIME(0)
except Exception:
    pass
o = dict(zip(sys.argv[1::2], sys.argv[2::2]))
role = o.get("--role", "mo2")
try:  # never keep the harness's captured pipes open: a fake that survives a failing test must not hang the test run
    nul = os.open(os.devnull, os.O_RDWR)
    for fd in (0, 1, 2):
        os.dup2(nul, fd)
except OSError:
    pass
u32, k32 = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32")
WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", ctypes.c_void_p),
                ("hIcon", ctypes.c_void_p), ("hCursor", ctypes.c_void_p), ("hbrBackground", ctypes.c_void_p), ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]
u32.DefWindowProcW.restype, u32.DefWindowProcW.argtypes = ctypes.c_ssize_t, [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
u32.CreateWindowExW.restype = wintypes.HWND
u32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                wintypes.HWND, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
u32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
u32.PeekMessageW.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
u32.TranslateMessage.argtypes = u32.DispatchMessageW.argtypes = [ctypes.c_void_p]
u32.DestroyWindow.argtypes = u32.IsWindow.argtypes = [wintypes.HWND]
k32.GetModuleHandleW.restype, k32.GetModuleHandleW.argtypes = ctypes.c_void_p, [wintypes.LPCWSTR]
HINST, classes, protected = k32.GetModuleHandleW(None), set(), set()
T_END = time.time() + float(o.get("--life", 40))

def note(line):
    if "--events" in o:
        with open(o["--events"], "a", encoding="utf-8") as f:
            f.write(role + " " + line + "\n")

def wndproc(hwnd, msg, wp, lp):
    if msg == 0x0010:  # WM_CLOSE
        note("WM_CLOSE %d" % (hwnd or 0))
        if hwnd not in protected:
            u32.DestroyWindow(hwnd)
        return 0
    return u32.DefWindowProcW(hwnd, msg, wp, lp)
WP = WNDPROC(wndproc)

def make(cls, title, owner=None, style=0x10CF0000):  # WS_VISIBLE | WS_OVERLAPPEDWINDOW
    if not cls.startswith("#") and cls not in classes:
        wc = WNDCLASSW()
        wc.lpfnWndProc, wc.hInstance, wc.lpszClassName = WP, HINST, cls
        if not u32.RegisterClassW(ctypes.byref(wc)):
            raise OSError(ctypes.get_last_error(), "RegisterClassW " + cls)
        classes.add(cls)
    h = u32.CreateWindowExW(0, cls, title, style, 120, 160, 300, 100, owner, None, HINST, None)
    if not h:
        raise OSError(ctypes.get_last_error(), "CreateWindowExW " + cls)
    return h

def pump(until):
    msg = ctypes.create_string_buffer(64)
    while not until():
        while u32.PeekMessageW(msg, None, 0, 0, 1):
            u32.TranslateMessage(msg)
            u32.DispatchMessageW(msg)
        time.sleep(0.02)
        if time.time() > T_END:
            os._exit(98)

if role == "child":  # a second process of the job with a window of its own
    h = make("Qt662QWindowIcon" if o["--kind"] == "qt" else "QtOther", "Failed" if o["--kind"] == "qt" else "Other")
    note("WINDOW %d" % h)
    pump(lambda: False)
if role == "game":
    h = make("FakeGame", "Skyrim Special Edition")
    note("WINDOW %d" % h)
    pump(lambda: not u32.IsWindow(h))
    os._exit(0)

if role == "probe":  # the module preflight: one `Failed` window, and what this process itself reports of its session, window station, desktop and window
    import json
    u32.GetProcessWindowStation.restype, u32.GetProcessWindowStation.argtypes = ctypes.c_void_p, []
    u32.GetThreadDesktop.restype, u32.GetThreadDesktop.argtypes = ctypes.c_void_p, [wintypes.DWORD]
    u32.GetUserObjectInformationW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    u32.IsWindowVisible.argtypes = [wintypes.HWND]
    u32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    k32.GetCurrentThreadId.restype = wintypes.DWORD
    def uname(handle):
        if not handle:
            return "error:%d" % ctypes.get_last_error()
        buf, need = ctypes.create_string_buffer(512), wintypes.DWORD(0)
        if not u32.GetUserObjectInformationW(handle, 2, buf, 512, ctypes.byref(need)):  # UOI_NAME
            return "error:%d" % ctypes.get_last_error()
        return buf.raw[:min(need.value, 512)].decode("utf-16-le").rstrip(chr(0))
    sid = wintypes.DWORD(0)
    k32.ProcessIdToSessionId(os.getpid(), ctypes.byref(sid))
    note("ENV " + json.dumps({"pid": os.getpid(), "session": sid.value, "station": uname(u32.GetProcessWindowStation()), "desktop": uname(u32.GetThreadDesktop(k32.GetCurrentThreadId())),
                              "python": sys.version.split()[0]}))  # before the window is made: a probe that cannot make it still reports where it runs
    if o.get("--probe-fail-create") == "yes":
        classes.add("NoSuchClassXyz")  # known to the fake but never registered: CreateWindowExW then fails with ERROR_CANNOT_FIND_WND_CLASS (the seam)
    try:
        h = make("NoSuchClassXyz" if o.get("--probe-fail-create") == "yes" else "Qt662QWindowIcon", o.get("--probe-title", "Failed"), style=(0x00CF0000 if o.get("--probe-hidden") == "yes" else 0x10CF0000))  # visible unless the seam hides it
    except OSError as exc:
        note("MAKE_FAILED %d" % (exc.errno or 0))
        os._exit(3)
    rect = wintypes.RECT()
    u32.GetWindowRect(h, ctypes.byref(rect))
    note("OWN " + json.dumps({"hwnd": h, "is_window": bool(u32.IsWindow(h)), "visible": bool(u32.IsWindowVisible(h)), "rect": [rect.left, rect.top, rect.right, rect.bottom]}))
    note("WINDOW %d" % h)
    pump(lambda: False)

# ---- role mo2: MO2's startup: its log (UTC, CRLF, kept open), the modal box, the main window ----
def stamp(t):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t + 3600.0 * float(o.get("--log-offset-h", 0)))) + ".%03d" % (int(t * 1000) % 1000)
top = o["--root"]
fwd = top.replace("\\", "/")
os.makedirs(os.path.join(top, "logs"), exist_ok=True)
logf = open(os.path.join(top, "logs", "mo_interface.log"), "ab")
def put(t, level, text):
    logf.write(("[%s %s] %s\r\n" % (stamp(t), level, text)).encode("utf-8"))
    logf.flush()
put(time.time(), "I", "starting Mod Organizer version 2.5.2 revision 9c130cbf in " + fwd)
put(time.time(), "W", "'%s/nxmhandler.exe' seems to be missing, an antivirus may have deleted it" % fwd)
event = time.time() + float(o.get("--log-ts", 0))  # the moment MO2 logs the failure; it may be flushed later
def failure():
    if o.get("--log-line") == "no":
        return
    logged = o.get("--log-root", top).replace("\\", "/")  # the root as the log spells it
    put(event, "E", "failed to invoke '%s %s/nxmhandler.exe %s SkyrimSE,Skyrim \"%s/ModOrganizer.exe\"': \u7cfb\u7d71\u627e\u4e0d\u5230\u6307\u5b9a\u7684\u6a94\u6848\u3002 (0x2)"
        % (o.get("--log-verb", "open"), logged, o.get("--log-cmd", "reg"), logged))
    if o.get("--log-extra-e") == "yes":
        put(time.time(), "E", "another error, later")
def box_phase():
    delay = float(o.get("--log-delay", 0))
    if delay <= 0:
        failure()
    if "--child" in o:
        subprocess.Popen([sys.executable, sys.argv[0], "--role", "child", "--kind", o["--child"], "--events", o["--events"], "--life", "30"], creationflags=0x08000000)
        end = time.time() + 15
        while not (os.path.exists(o["--events"]) and "child WINDOW" in open(o["--events"], encoding="utf-8").read()) and time.time() < end:
            time.sleep(0.02)
    kind, cls, title, boxes = o.get("--box", "qt"), o.get("--box-class", "Qt662QWindowIcon"), o.get("--box-title", "Failed"), []
    for _ in range(int(o.get("--boxes", 1)) if kind != "none" else 0):
        if kind == "owned":
            boxes.append(make(cls, title, owner=make(cls, "owner", style=0x00CF0000), style=0x90C80000))  # the owner is not visible; the box is a visible owned popup
        elif kind == "dialog":
            boxes.append(make("#32770", title))
        else:
            boxes.append(make(cls, title))
    if o.get("--box-ignore-close") == "yes":
        protected.update(boxes)
    if o.get("--extra-window") == "yes":
        make("QtOther", "Other")
    if o.get("--hidden") == "yes":
        note("HIDDEN %d" % make("Qt662QWindowIcon", "Failed", style=0x00CF0000))  # no WS_VISIBLE
    if o.get("--titled"):
        note("TITLED %d" % make("Qt662QWindowIcon", o["--titled"]))
    if o.get("--destroyed") == "yes":
        h = make("Qt662QWindowIcon", "Failed", style=0x00CF0000)  # never visible: a visible one could be sampled in the instants before it is destroyed, and then rightly be an entry
        note("DESTROYED %d" % h)
        u32.DestroyWindow(h)
    for h in boxes:
        note("BOX %d" % h)
    t_box, done = time.time(), {"failure": delay <= 0}
    def until():
        if not done["failure"] and time.time() >= t_box + delay:
            failure()
            done["failure"] = True
        if "--exit-after" in o and time.time() >= t_box + float(o["--exit-after"]):
            os._exit(0)
        if "--box-life" in o and time.time() >= t_box + float(o["--box-life"]):  # something else closes the box: a user, MO2 itself
            for h in boxes:
                u32.DestroyWindow(h)
        return not any(u32.IsWindow(h) for h in boxes)
    pump(until)
    if "--second-box-after" in o:
        time.sleep(float(o["--second-box-after"]))
        note("BOX %d" % make(cls, title))
        pump(lambda: False)
box_phase()
time.sleep(float(o.get("--main-delay", 0)))
if o.get("--main", "yes") == "no":
    pump(lambda: False)
main = make("Qt662QWindowIcon", "Skyrim Special Edition \u2013 Mod Organizer v2.5.2")
note("MAIN %d" % main)
if o.get("--main-ignore-close") == "yes":
    protected.add(main)
if "--game-pid-file" in o and o.get("--game-window", "yes") == "yes":
    g = subprocess.Popen([sys.executable, sys.argv[0], "--role", "game", "--events", o["--events"], "--life", "30"], creationflags=0x08000000)
    with open(o["--game-pid-file"], "w") as f:
        f.write(str(g.pid))
if "--late-box" in o:
    time.sleep(float(o["--late-box"]))
    note("BOX %d" % make("Qt662QWindowIcon", "Failed"))
pump(lambda: not u32.IsWindow(main))
os._exit(0)
'''

PREAMBLE = r"""
$ErrorActionPreference = 'Stop'
# The Outsider (below) is not in the job, so nothing else ends it: every way out of this process stops it first. The function and the trap come before anything that can fail (the dot-source, Add-Type, the data read).
function Stop-Outsider { if ($script:Outsider) { try { $script:Outsider.Kill() } catch { } } }
trap { Stop-Outsider; break }
# The group's own ledger (role pid creation-FILETIME of the Outsider and of every fake it starts), always on, in the rig's work folder: a group that hangs is ended through it, never by name, parent or tree.
$script:GroupLedger = '@GROUPLEDGER@'
function Add-Ledger([string]$Role, $Process) {
  $line = "$Role $($Process.Id) $($Process.StartTime.ToFileTimeUtc())`n"
  [IO.File]::AppendAllText($script:GroupLedger, $line)
  if ($env:MODOPS_NXM_TEST_PIDLOG) { [IO.File]::AppendAllText($env:MODOPS_NXM_TEST_PIDLOG, $line) }
}
. '@LIB@'
Add-Type -Namespace ModOpsTest -Name Job -MemberDefinition @'
[DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)] public static extern System.IntPtr CreateJobObjectW(System.IntPtr attributes, string name);
[DllImport("kernel32.dll", SetLastError = true)] public static extern bool AssignProcessToJobObject(System.IntPtr job, System.IntPtr process);
[DllImport("kernel32.dll", SetLastError = true)] private static extern bool IsProcessInJob(System.IntPtr process, System.IntPtr job, out bool result);
[DllImport("kernel32.dll", SetLastError = true)] private static extern bool QueryInformationJobObject(System.IntPtr job, int infoClass, byte[] buffer, uint size, System.IntPtr returned);
// What the process is in BEFORE it joins the rig job (the runner's own job, if there is one): "true" / "false" / "error:<win32>"
public static string InAnyJob(System.IntPtr process) { bool r; if (!IsProcessInJob(process, System.IntPtr.Zero, out r)) { return "error:" + Marshal.GetLastWin32Error(); } return r ? "true" : "false"; }
// JobObjectBasicUIRestrictions (class 4) of the job the calling process belongs to (a NULL handle): "0x<flags>" or "error:<win32>"
public static string UiLimitsOfCallerJob() { byte[] b = new byte[4]; if (!QueryInformationJobObject(System.IntPtr.Zero, 4, b, 4u, System.IntPtr.Zero)) { return "error:" + Marshal.GetLastWin32Error(); } return "0x" + System.BitConverter.ToUInt32(b, 0).ToString("x"); }
'@
$script:Scratch = '@SCRATCH@'; $script:Python = '@PYTHON@'; $script:Fake = '@FAKE@'; $script:PythonName = '@PYNAME@'
$script:FakeInitial = $script:Fake  # a case that clobbers $script:Fake (stop_records does) must not leak it to the next case: Clear-Job restores it, the runner records whether it held at each case start
$script:Data = [IO.File]::ReadAllText('@DATA@', [Text.Encoding]::UTF8) | ConvertFrom-Json
$outsider = New-Object System.Diagnostics.ProcessStartInfo
$outsider.FileName = $script:Python; $outsider.Arguments = '-c "import os, time, ctypes; n = os.open(os.devnull, os.O_RDWR); [os.dup2(n, i) for i in (0, 1, 2)]; ctypes.WinDLL(\"user32\").CreateWindowExW(0, \"STATIC\", \"OutsiderAnchor\", 0x00CF0000, 0, 0, 10, 10, None, None, None, None); time.sleep(240)"'; $outsider.UseShellExecute = $false; $outsider.CreateNoWindow = $true
$script:Outsider = [System.Diagnostics.Process]::Start($outsider)  # started before this process joins the job: not a member of it
Add-Ledger 'outsider' $script:Outsider
if ('@FORCE_SKIP@' -ceq '3') { throw 'forced PREAMBLE failure right after the ledger append' }  # test-only seam: ledger_throws
$jobName = 'Local\ModOpsNxmTest-' + [guid]::NewGuid().ToString('N')
$job = [ModOpsTest.Job]::CreateJobObjectW([IntPtr]::Zero, $jobName)
# CI-FLAKE-1: a Process object that nothing references can be finalized, and that closes the handle it gave out (ERROR_INVALID_HANDLE, "error:6"): the object lives in a script variable for the rig's lifetime.
$script:SelfProcess = [Diagnostics.Process]::GetCurrentProcess()
$selfHandle = $script:SelfProcess.Handle
[GC]::Collect(); [GC]::WaitForPendingFinalizers()  # the collection that used to come only now and then is forced between taking the handle and using it: a dropped Process object fails every run
$script:BeforeJoin = [ordered]@{ in_any_job = [ModOpsTest.Job]::InAnyJob($selfHandle); ui_limits = [ModOpsTest.Job]::UiLimitsOfCallerJob() }  # the runner's own job, if any: measured before the join, never after
$script:AssignProcess = Microsoft.PowerShell.Management\Get-Process -Id $PID  # CI-FLAKE-1: the same defect class as above, kept in a script variable too (a temporary Get-Process object could be finalized, closing the handle before the call)
$assignHandle = $script:AssignProcess.Handle
[GC]::Collect(); [GC]::WaitForPendingFinalizers()  # forced between taking the handle and using it, as above
$assigned = [ModOpsTest.Job]::AssignProcessToJobObject($job, $assignHandle)
if (-not $assigned -or '@FORCE_SKIP@' -ceq '1') { [IO.File]::WriteAllText('@OUT@', '{"__skip__":"this machine does not let the test place its own process in a job object"}'); Stop-Outsider; exit 0 }
$script:QaOwnedJobName = $jobName
Enable-QaOwnedMode ([ordered]@{ job = $jobName; version = '1'; session = ('a' * 32) })
if ('@FORCE_SKIP@' -ceq '2') { throw 'forced PREAMBLE failure after the helper process started' }  # test-only seam: preamble_throws
Initialize-QaNxmNative  # the native type exists before any case runs, whatever a case or a mutant does to the library (Clear-Job needs it after every case)
# The owner's own MO2 or game must never decide a test: the guarded names look empty.
function Get-Process { [CmdletBinding()] param([Parameter(Position = 0)][string[]]$Name, [int[]]$Id)
  if ($Name -and @($Name | Where-Object { $_ -in 'ModOrganizer', 'SkyrimSE', 'skse64_loader' }).Count -eq $Name.Count) { return }
  Microsoft.PowerShell.Management\Get-Process @PSBoundParameters }
$script:StartedWith = $null
# Every post the library tries is logged here before it is made: a cleanup that posts and kills MO2 an instant later would otherwise be seen only if the fake happened to pump its queue in between.
$script:SendLog = New-Object System.Collections.ArrayList
$script:RealSend = ${function:Send-QaNxmClose}
function Send-QaNxmClose($Process, [IntPtr]$Window, [string]$Title, [bool]$Exact) { [void]$script:SendLog.Add(('{0}|{1}|{2}' -f [int64]$Window, $Title, $Exact)); & $script:RealSend $Process $Window $Title $Exact }
function Start-QaOwnedMo2Process([string]$Executable, [string]$Arguments) {
  $script:StartedWith = [ordered]@{ exe = $Executable; args = $Arguments }
  $psi = New-Object System.Diagnostics.ProcessStartInfo
  $psi.FileName = $script:Python; $psi.Arguments = '"' + $script:Fake + '" ' + $script:FakeArgs
  $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
  $started = [System.Diagnostics.Process]::Start($psi)
  Add-Ledger 'fake' $started
  $started
}
function Get-QaOwnedGameCandidate {
  if (-not $script:GamePidFile -or -not [IO.File]::Exists($script:GamePidFile)) { return $null }
  $text = [IO.File]::ReadAllText($script:GamePidFile).Trim()
  if ($text -notmatch '^[0-9]+$') { return $null }
  $p = Microsoft.PowerShell.Management\Get-Process -Id ([int]$text)
  [void](Register-QaOwnedProcess $p 'game')
  return $p
}
function Clear-Job {
  for ($i = 0; $i -lt 30; $i++) {
    $snap = [ModOps.SkyrimQaNxm]::Take($script:QaOwnedJobName, $null)
    $others = @($snap.Pids | Where-Object { $_ -ne [uint32]$PID })
    $mine = @($others | Where-Object { $p = Microsoft.PowerShell.Management\Get-Process -Id $_ -ErrorAction SilentlyContinue; $p -and $p.ProcessName -eq $script:PythonName })
    if (-not $others.Count -and -not @($snap.Windows).Count) { break }
    foreach ($id in $mine) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Milliseconds 100
  }
  $script:QaOwnedIdentities = @{}; $script:QaMo2Process = $null; $script:QaTargetProcess = $null; $script:GamePidFile = $null; $script:Fake = $script:FakeInitial
}
function New-Tmp([string]$Name) { $p = Join-Path $script:Scratch ($Name + '-' + [guid]::NewGuid().ToString('N').Substring(0, 8)); [void](New-Item -ItemType Directory -Path $p); return $p }
# Only complete lines are returned, from a read that shares the file with a writer (the fake appends to it while it is being read) and is retried while the file is busy.
function Read-Events([string]$Path) {
  if (-not [IO.File]::Exists($Path)) { return @() }
  for ($i = 0; $i -lt 40; $i++) {
    try {
      $stream = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite)
      try { $text = (New-Object System.IO.StreamReader($stream, [Text.Encoding]::UTF8)).ReadToEnd() } finally { $stream.Dispose() }
      return @([regex]::Matches($text, '[^\r\n]+(?=\r?\n)') | ForEach-Object { $_.Value })
    } catch { Start-Sleep -Milliseconds 25 }
  }
  return @([IO.File]::ReadAllLines($Path))
}
function Get-BoxJson { if ($null -eq $script:QaNxmBox) { return $null } else { return ($script:QaNxmBox | ConvertTo-Json -Depth 8 -Compress) } }
# One Start-QaGame against the fake MO2: $o.fake = the fake's arguments, $o.timeout, $o.stub (a nxmhandler.exe stub in the root), $o.kind ('' = no kind), $o.id, $o.real
function Invoke-Start($o) {
  $d = New-Tmp 'case'
  $root = Join-Path $d 'root'; [void](New-Item -ItemType Directory -Path $root)
  $real = if ($o.real) { $o.real } else { $r = Join-Path $d 'real'; [void](New-Item -ItemType Directory -Path $r); $r }
  if ($o.stub) { [IO.File]::WriteAllBytes((Join-Path $root 'nxmhandler.exe'), [byte[]]@(0)) }
  if ($o.marker) { [void](New-Item -ItemType Directory -Path (Join-Path $root 'modops')); [IO.File]::WriteAllText((Join-Path $root 'modops\dedicated-instance.json'), '{}') }
  $script:Mo2Root = $root
  $events = Join-Path $d 'events.txt'
  $script:GamePidFile = Join-Path $d 'game.pid'
  $fake = ([string]$o.fake).Replace('@ROOTUPPER@', $root.ToUpperInvariant())
  $script:FakeArgs = ('--root "{0}" --events "{1}" --game-pid-file "{2}" {3}' -f $root, $events, $script:GamePidFile, $fake)
  $kind = if ($o.Contains('kind')) { [string]$o.kind } else { 'dedicated' }
  $a = @{ ProfileName = 'P'; TimeoutSec = [int]$o.timeout }
  if ($kind) { $a.NxmRootKind = $kind; $a.NxmRootId = $(if ($o.id) { [string[]]$o.id } else { [string[]](Get-QaNxmRootId $root) }); $a.NxmRealInstance = $real }
  $script:StartedWith = $null
  $script:SendLog.Clear()
  $res = [ordered]@{ dir = $d; root = $root; real = $real; started = $false; error = $null; game = $null }
  $sw = [Diagnostics.Stopwatch]::StartNew()
  try { $g = Start-QaGame @a; $res.started = $true; $script:Game = $g; $res.game = $g.Id } catch { $res.error = $_.Exception.Message; $script:Game = $null }
  $res.seconds = [Math]::Round($sw.Elapsed.TotalSeconds, 1)
  $res.process_started = ($null -ne $script:StartedWith)
  $res.box_json = Get-BoxJson
  $res.mo2_pid = if ($script:QaMo2Process) { $script:QaMo2Process.Id } else { $null }
  $res.target = if ($script:QaTargetProcess) { $script:QaTargetProcess.Id } else { $null }
  $res.events_path = $events
  $res.events = @(Read-Events $events)
  $res.sends = @($script:SendLog); $script:SendLog.Clear()
  return $res
}
function Invoke-Stop($g, [int]$t = 5) {
  $r = [ordered]@{ error = $null }
  $sw = [Diagnostics.Stopwatch]::StartNew()
  try { $r.left = @(Stop-QaGame $g $t) } catch { $r.error = $_.Exception.Message }
  $r.seconds = [Math]::Round($sw.Elapsed.TotalSeconds, 1)
  $r.game_stop = $script:QaGameStop; $r.game_exit = $script:QaGameExitCode; $r.cleanup_errors = @($script:QaCleanupErrors)
  $r.mo2_exited = if ($script:QaMo2Process) { $script:QaMo2Process.HasExited } else { $null }
  $r.mo2_exit = if ($script:QaMo2Process -and $script:QaMo2Process.HasExited) { $script:QaMo2Process.ExitCode } else { $null }
  $r.box_json = Get-BoxJson
  $r.sends = @($script:SendLog); $script:SendLog.Clear()
  return $r
}
function Wait-Event([string]$Path, [string]$Pattern, [int]$Seconds = 6) {
  $end = [DateTime]::UtcNow.AddSeconds($Seconds)
  while ([DateTime]::UtcNow -lt $end) { if (@(Read-Events $Path | Where-Object { $_ -match $Pattern }).Count -ge 1) { return $true }; Start-Sleep -Milliseconds 100 }
  return $false
}
# The fake game creates its window after its PID file exists: a stop that does not wait for this event races it (the game close then finds no window and is forced)
function Wait-GameWindow([string]$EventsPath) { return (Wait-Event $EventsPath '^game WINDOW ' 30) }
$script:Out = [ordered]@{}
"""

RUNNER = r"""
foreach ($name in @(@NAMES@)) {
  $body = $script:Bodies[$name]
  $script:Out['__fake_at_start__' + $name] = ($script:Fake -ceq $script:FakeInitial)
  try { $script:Out[$name] = & $body }
  catch { $script:Out[$name] = [ordered]@{ thrown = ($_ | Out-String) } }
  finally { Clear-Job }
}
Stop-Outsider
[IO.File]::WriteAllText('@OUT@', ($script:Out | ConvertTo-Json -Depth 12 -Compress), (New-Object Text.UTF8Encoding $false))
"""


# The module preflight (CI repair 1). The live-window cases need the library's own sampler to see a real top-level window of a live fake process; that was never exercised before this
# module, and on runner21 (NETWORK SERVICE, session 0) it did not hold. The preflight starts one probe fake (exactly one visible `Failed` window of the normal Qt class, in the rig's
# owned job) and asks the library's own Get-QaNxmSample (the native Take() on that job, the same visibility filter) for it, filtered like Step-QaNxm: the fake's PID, the exact title.
# It passes only when that window, the one the fake reported, is in the sample. Otherwise it returns one structured diagnostic. @SEAM@ is '' (the real check), 'hidden' (the probe
# window is created without WS_VISIBLE) or 'other_pid' (the check is told another PID): test-only seams of the meta tests; @SECONDS@ bounds the polling.
PREFLIGHT_PS = r"""
$seam = '@SEAM@'; $limit = [double]'@SECONDS@'
if ($seam -eq 'group_fails') { Stop-Outsider; exit 1 }  # test-only: the group ends before it writes a result (a rig-level failure)
Add-Type -Namespace ModOpsTest -Name Diag -MemberDefinition @'
[StructLayout(LayoutKind.Sequential)] public struct Rc { public int L; public int T; public int R; public int B; }
public class WinInfo { public bool Exists; public uint Pid; public bool Visible; public int Left; public int Top; public int Right; public int Bottom; public string Title; public string Class; public long Parent; public bool ParentVisible; public bool ParentIsDesktop; public long Owner; }
[DllImport("kernel32.dll")] private static extern bool ProcessIdToSessionId(uint pid, out uint session);
[DllImport("kernel32.dll")] private static extern uint GetCurrentThreadId();
[DllImport("kernel32.dll", SetLastError = true)] private static extern bool IsProcessInJob(System.IntPtr process, System.IntPtr job, out bool result);
[DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)] private static extern System.IntPtr OpenJobObjectW(uint access, bool inherit, string name);
[DllImport("kernel32.dll", SetLastError = true)] private static extern bool QueryInformationJobObject(System.IntPtr job, int infoClass, byte[] buffer, uint size, System.IntPtr returned);
[DllImport("kernel32.dll")] private static extern bool CloseHandle(System.IntPtr handle);
[DllImport("user32.dll", SetLastError = true)] private static extern System.IntPtr GetProcessWindowStation();
[DllImport("user32.dll", SetLastError = true)] private static extern System.IntPtr GetThreadDesktop(uint threadId);
[DllImport("user32.dll", SetLastError = true)] private static extern bool GetUserObjectInformationW(System.IntPtr obj, int index, byte[] info, uint length, out uint needed);
[DllImport("user32.dll")] private static extern bool IsWindow(System.IntPtr h);
[DllImport("user32.dll")] private static extern bool IsWindowVisible(System.IntPtr h);
[DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(System.IntPtr h, out uint pid);
[DllImport("user32.dll")] private static extern bool GetWindowRect(System.IntPtr h, out Rc r);
[DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int GetWindowTextW(System.IntPtr h, System.Text.StringBuilder s, int n);
[DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int GetClassNameW(System.IntPtr h, System.Text.StringBuilder s, int n);
[DllImport("user32.dll")] private static extern System.IntPtr GetAncestor(System.IntPtr h, uint flags);
[DllImport("user32.dll")] private static extern System.IntPtr GetWindow(System.IntPtr h, uint command);
[DllImport("user32.dll")] private static extern System.IntPtr GetDesktopWindow();
[DllImport("user32.dll")] private static extern int GetSystemMetrics(int index);
public static int Session(uint pid) { uint s; if (!ProcessIdToSessionId(pid, out s)) { return -1; } return (int)s; }
private static string NameOf(System.IntPtr h) {
  if (h == System.IntPtr.Zero) { return "error:" + Marshal.GetLastWin32Error(); }
  byte[] b = new byte[512]; uint need;
  if (!GetUserObjectInformationW(h, 2, b, (uint)b.Length, out need)) { return "error:" + Marshal.GetLastWin32Error(); }
  int n = need > (uint)b.Length ? b.Length : (int)need;
  return System.Text.Encoding.Unicode.GetString(b, 0, n).TrimEnd((char)0);
}
public static string Station() { return NameOf(GetProcessWindowStation()); }
public static string Desktop() { return NameOf(GetThreadDesktop(GetCurrentThreadId())); }
public static WinInfo Window(long hwnd) {
  WinInfo w = new WinInfo(); System.IntPtr h = new System.IntPtr(hwnd);
  w.Exists = IsWindow(h); w.Title = ""; w.Class = "";
  uint pid; GetWindowThreadProcessId(h, out pid); w.Pid = pid;
  w.Visible = IsWindowVisible(h);
  Rc r; if (GetWindowRect(h, out r)) { w.Left = r.L; w.Top = r.T; w.Right = r.R; w.Bottom = r.B; }
  System.Text.StringBuilder t = new System.Text.StringBuilder(256); GetWindowTextW(h, t, 256); w.Title = t.ToString();
  System.Text.StringBuilder c = new System.Text.StringBuilder(256); GetClassNameW(h, c, 256); w.Class = c.ToString();
  System.IntPtr parent = GetAncestor(h, 1u);
  w.Parent = parent.ToInt64(); w.ParentVisible = parent != System.IntPtr.Zero && IsWindowVisible(parent); w.ParentIsDesktop = parent != System.IntPtr.Zero && parent == GetDesktopWindow();
  w.Owner = GetWindow(h, 4u).ToInt64();
  return w;
}
public static int Metric(int index) { return GetSystemMetrics(index); }
public static bool DesktopVisible() { return IsWindowVisible(GetDesktopWindow()); }
// "true" / "false" / "error:<win32>"; an empty job name asks about any job (IsProcessInJob with a NULL job)
public static string InJob(System.IntPtr process, string jobName) {
  System.IntPtr job = System.IntPtr.Zero;
  if (!string.IsNullOrEmpty(jobName)) { job = OpenJobObjectW(0x0004u, false, jobName); if (job == System.IntPtr.Zero) { return "error:open " + Marshal.GetLastWin32Error(); } }
  try { bool r; if (!IsProcessInJob(process, job, out r)) { return "error:" + Marshal.GetLastWin32Error(); } return r ? "true" : "false"; }
  finally { if (job != System.IntPtr.Zero) { CloseHandle(job); } }
}
// JobObjectBasicUIRestrictions (class 4) of the named job; an empty name queries the job the calling process belongs to (a NULL handle). "0x<flags>" or "error:<win32>"
public static string UiLimits(string jobName) {
  System.IntPtr job = System.IntPtr.Zero;
  if (!string.IsNullOrEmpty(jobName)) { job = OpenJobObjectW(0x0004u, false, jobName); if (job == System.IntPtr.Zero) { return "error:open " + Marshal.GetLastWin32Error(); } }
  try { byte[] b = new byte[4]; if (!QueryInformationJobObject(job, 4, b, 4u, System.IntPtr.Zero)) { return "error:" + Marshal.GetLastWin32Error(); } return "0x" + System.BitConverter.ToUInt32(b, 0).ToString("x"); }
  finally { if (job != System.IntPtr.Zero) { CloseHandle(job); } }
}
'@
function Cut($s, [int]$n = 80) { $s = [string]$s; if ($s.Length -gt $n) { return $s.Substring(0, $n) } else { return $s } }
function Summarise($snap) {
  if ($null -eq $snap) { return $null }
  return [ordered]@{ ok = $snap.Ok; stage = $snap.Stage; error = $snap.Error; pids = @($snap.Pids)
    windows = @($snap.Windows | Select-Object -First 40 | ForEach-Object { [ordered]@{ hwnd = $_.Hwnd; pid = $_.Pid; title = (Cut $_.Title 60); class = (Cut $_.Class 60); owner = $_.Owner } }) }
}
$dir = New-Tmp 'preflight'
$events = Join-Path $dir 'events.txt'
$script:FakeArgs = ('--role probe --events "{0}" --life 90 {1}' -f $events, $(if ($seam -eq 'hidden') { '--probe-hidden yes' } elseif ($seam -eq 'create_fails') { '--probe-fail-create yes' } elseif ($seam -eq 'lower_title') { '--probe-title failed' } else { '' }))
$proc = Start-QaOwnedMo2Process 'x' ''
$out = [ordered]@{ ok = $false; reason = $null; seam = $seam; limit_seconds = $limit; polls = 0; seconds = 0.0; fake_pid = $proc.Id; hwnd = $null }
$sw = [Diagnostics.Stopwatch]::StartNew()
$hwnd = [int64]0
$until = [DateTime]::UtcNow.AddSeconds(30)
while ([DateTime]::UtcNow -lt $until -and -not $proc.HasExited -and -not $hwnd) {
  $line = @(Read-Events $events | Where-Object { $_ -match '^probe WINDOW ' })[0]
  if ($line) { $hwnd = [int64]($line -split ' ')[2] } else { Start-Sleep -Milliseconds 50 }
}
$expected = $(if ($seam -eq 'other_pid') { [uint32]($proc.Id + 1) } else { [uint32]$proc.Id })
$expectedHwnd = $(if ($seam -eq 'other_hwnd') { $hwnd + 1 } else { $hwnd })  # the seam makes the check expect another HWND than the one the probe reported
$match = $null; $snap = $null
$deadline = [DateTime]::UtcNow.AddSeconds($limit)
if ($hwnd) {
  do {
    $out.polls++
    $snap = Get-QaNxmSample $script:QaOwnedJobName $null
    if ($snap.Ok) { $match = @($snap.Windows | Where-Object { $_.Pid -eq $expected -and [string]::Equals($_.Title, 'Failed', [StringComparison]::Ordinal) -and $_.Hwnd -eq $expectedHwnd })[0] }
    if ($null -eq $match) { Start-Sleep -Milliseconds 100 }
  } while ($null -eq $match -and [DateTime]::UtcNow -lt $deadline)
}
$out.seconds = [Math]::Round($sw.Elapsed.TotalSeconds, 1)
$out.hwnd = $hwnd
$out.ok = ($null -ne $match)
if (-not $out.ok) {
  $out.reason = $(if (-not $hwnd) { 'the probe fake did not report a window of its own within 30 s (it may have exited)' }
                  elseif ($null -eq $snap -or -not $snap.Ok) { 'the sampler itself failed (stage ' + $snap.Stage + ', win32 error ' + $snap.Error + ')' }
                  else { "the library's sampler did not yield the probe fake's visible Failed window (expected pid $expected, hwnd $hwnd) within $limit s" })
  try {
    $selfProcess = [Diagnostics.Process]::GetCurrentProcess()  # CI-FLAKE-1: kept in a variable until the diagnostic is built, so the handle below cannot be closed by a finalizer ("error:6")
    $self = $selfProcess.Handle
    [GC]::Collect(); [GC]::WaitForPendingFinalizers()  # forced between taking the handle and using it, as in the PREAMBLE
    $reported = $null
    $envLine = @(Read-Events $events | Where-Object { $_ -match '^probe ENV ' })[0]
    if ($envLine) { try { $reported = ($envLine.Substring(10) | ConvertFrom-Json) } catch { $reported = 'unparsable' } }
    $ownLine = @(Read-Events $events | Where-Object { $_ -match '^probe OWN ' })[0]
    $own = $null
    if ($ownLine) { try { $own = ($ownLine.Substring(10) | ConvertFrom-Json) } catch { $own = 'unparsable' } }
    if ($null -eq $snap) { $snap = Get-QaNxmSample $script:QaOwnedJobName $null }  # the fake reported no window: the job is still sampled once
    $w = $(if ($hwnd) { [ModOpsTest.Diag]::Window($hwnd) } else { $null })
    $byPid = Get-QaNxmSample '' ([uint32[]]@([uint32]$proc.Id))
    $out.diagnostic = [ordered]@{
      expected = [ordered]@{ pid = $expected; title = 'Failed'; hwnd = $hwnd; seam = $seam }
      fake = [ordered]@{ pid = $proc.Id; exited = $proc.HasExited; exit_code = $(if ($proc.HasExited) { $proc.ExitCode } else { $null }); session_seen_by_powershell = [ModOpsTest.Diag]::Session([uint32]$proc.Id)
                         self_reported = $reported; own_window = $own; events = @(Read-Events $events | Select-Object -First 12 | ForEach-Object { Cut $_ 240 }) }
      powershell = [ordered]@{ pid = $PID; session = [ModOpsTest.Diag]::Session([uint32]$PID); station = [ModOpsTest.Diag]::Station(); desktop = [ModOpsTest.Diag]::Desktop(); account = [Security.Principal.WindowsIdentity]::GetCurrent().Name }
      window = $(if ($w) { [ordered]@{ hwnd = $hwnd; is_window = $w.Exists; pid = $w.Pid; visible = $w.Visible; rect = @($w.Left, $w.Top, $w.Right, $w.Bottom); title = $w.Title; class = $w.Class
                                       parent = $w.Parent; parent_visible = $w.ParentVisible; parent_is_desktop = $w.ParentIsDesktop; owner = $w.Owner } } else { $null })
      job = [ordered]@{ fake_in_rig_job = [ModOpsTest.Diag]::InJob($proc.Handle, $script:QaOwnedJobName); powershell_in_rig_job = [ModOpsTest.Diag]::InJob($self, $script:QaOwnedJobName); powershell_before_join = $script:BeforeJoin
                        powershell_in_any_job_after_join = [ModOpsTest.Diag]::InJob($self, ''); ui_limits_rig_job = [ModOpsTest.Diag]::UiLimits($script:QaOwnedJobName); ui_limits_nearest_job_after_join = [ModOpsTest.Diag]::UiLimits('') }
      sample = Summarise $snap
      sample_by_pid = Summarise $byPid
      metrics = [ordered]@{ screen_cx = [ModOpsTest.Diag]::Metric(0); screen_cy = [ModOpsTest.Diag]::Metric(1); desktop_window_visible = [ModOpsTest.Diag]::DesktopVisible() }
    }
  } catch { $out.diagnostic = [ordered]@{ error = (Cut $_.Exception.Message 400); type = $_.Exception.GetType().FullName; at = (Cut $_.InvocationInfo.Line 160); script_line = $_.InvocationInfo.ScriptLineNumber } }
}
try { $proc.Kill() } catch { }
$out
"""


def on_ci():
    return bool(os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS"))


META_CHILD = bool(os.environ.get("MODOPS_NXM_META_CHILD"))  # set only by run_child: the child runs of the meta tests


def require_live_windows():
    return os.environ.get("MODOPS_REQUIRE_LIVE_WINDOWS") == "1"


CLASS_C_PREFIX = "class C (CI-s5a-2c-DECISION.md): this runner's window station cannot show windows;"


def c_signature(diag):
    """Class C of CI-s5a-2c-DECISION.md over a preflight diagnostic: the runner's window station cannot show windows. True only when ALL five terms hold; a missing key or a wrong type is False."""
    try:
        ps, fake, win, metrics = diag["powershell"], diag["fake"], diag["window"], diag["metrics"]
        reported = fake["self_reported"]
        t1 = (type(ps["session"]) is int and ps["session"] == 0) or (isinstance(ps["station"], str) and ps["station"] != "WinSta0")
        t2 = all(reported[key] == ps[key] for key in ("session", "station", "desktop"))
        t3 = metrics["desktop_window_visible"] is False
        t4 = win["is_window"] is True and not any("MAKE_FAILED" in str(line) for line in fake["events"])
        t5 = diag["expected"]["pid"] in diag["sample"]["pids"]
    except (KeyError, TypeError):
        return False
    return t1 and t2 and t3 and t4 and t5


def apply_env_seam(pre):
    """Test-only (MODOPS_TEST_PREFLIGHT_ENV=service0): rewrites ONLY the environment facts of the diagnostic to the CI fixture's (session 0, the NETWORK SERVICE window station, the desktop not visible). Inert unless set."""
    if not META_CHILD:  # a stray variable can never forge a class C skip in a real run
        return pre
    if os.environ.get("MODOPS_TEST_PREFLIGHT_ENV") != "service0":
        return pre
    diag = copy.deepcopy(pre.get("diagnostic"))
    if not isinstance(diag, dict):
        return pre
    facts = {"session": 0, "station": "Service-0x0-3e4$", "desktop": "Default"}
    diag["powershell"].update(facts)
    diag["fake"]["self_reported"].update(facts)
    diag["metrics"]["desktop_window_visible"] = False
    diag["env_seam"] = "service0"  # a rewritten diagnostic says so
    return {**pre, "diagnostic": diag}


def bounded_json(value, limit=8192):
    """One compact ASCII JSON object of at most `limit` bytes: long lists and strings are cut (the lists first, to fewer and fewer items) until it fits."""
    def cut(node, items, chars):
        if isinstance(node, dict):
            return {k: cut(v, items, chars) for k, v in node.items()}
        if isinstance(node, list):
            return [cut(v, items, chars) for v in node[:items]]
        if isinstance(node, str) and len(node) > chars:
            return node[:chars] + "..."
        return node
    text = json.dumps(value, separators=(",", ":"))
    for items, chars in ((10**9, 10**9), (40, 240), (20, 160), (10, 120), (5, 80), (2, 60), (0, 40)):
        if len(text) <= limit:
            return text
        text = json.dumps(cut(value, items, chars), separators=(",", ":"))
    if len(text) <= limit:
        return text
    head = text
    while True:  # the last resort: a head of the text, shortened until its own escaping fits too
        out = json.dumps({"truncated": True, "head": head}, separators=(",", ":"))
        if len(out) <= limit:
            return out
        head = head[:max(0, len(head) - max(1, len(out) - limit))]


def preflight_text(pre):
    """The failure or skip text of the preflight: what failed and ONE bounded JSON object (everything is ASCII and on one line, so a CI log keeps it whole)."""
    diagnostic = pre.get("diagnostic") or {"thrown": str(pre.get("thrown"))}  # the stored value is already bounded: used whole
    return (f"the window preflight failed: {pre.get('reason') or 'the preflight body did not finish'}. The live-window cases of this module are skipped because of it. "
            f"preflight diagnostic: {bounded_json(diagnostic)}")


class Results(dict):
    """The harness results. When the window preflight failed, the live-window cases were never run, and every access to one of them is a visible skip that names the preflight."""

    def __init__(self, data, gated=(), why=""):
        super().__init__(data)
        self.gated, self.why = frozenset(gated), why

    def __getitem__(self, key):
        if key in self.gated:
            raise unittest.SkipTest(f"{key}: skipped, the window preflight failed ({self.why}); see test_the_librarys_sampler_finds_the_fake_failed_window")
        return super().__getitem__(key)

    def items(self):
        if self.gated:
            raise unittest.SkipTest(f"skipped, the window preflight failed ({self.why}): the live-window records were not produced")
        return super().items()


def run_preflight(rig):
    seam = os.environ.get("MODOPS_NXM_TEST_FORCE_PREFLIGHT", "")  # test-only, for the meta tests: hidden, other_pid (a forced mismatch), preamble_skip (the job is refused), group_fails (no result), create_fails (no window)
    if seam not in ("", "hidden", "other_pid", "other_hwnd", "lower_title", "preamble_skip", "preamble_throws", "ledger_throws", "group_fails", "create_fails"):
        raise ValueError("MODOPS_NXM_TEST_FORCE_PREFLIGHT: " + seam)
    seconds = float(os.environ.get("MODOPS_NXM_TEST_PREFLIGHT_SECONDS") or 15)
    try:
        pre = rig.run([{"preflight": PREFLIGHT_PS.replace("@SEAM@", seam).replace("@SECONDS@", repr(seconds))}])["preflight"]
    except (AssertionError, ValueError) as exc:  # the rig itself failed (no result written, malformed JSON, the wait): ONE preflight failure with the log tail, not an error in every test
        text = str(exc)
        return {"ok": False, "seam": seam, "reason": "the preflight group did not produce a result", "thrown": text.splitlines()[0] + " | log tail: " + text[-1300:]}  # the header and the tail
    if pre.get("ok") is not True:
        pre = {**pre, "ok": False}
    return apply_env_seam(pre) if not pre["ok"] else pre


def ps_literal(text):
    return str(text).replace("'", "''")


class JobRefused(unittest.SkipTest):
    """The host refused to place the harness process in a job object: the one SkipTest that skips the meta tests."""


GROUP_TIMEOUT = 300  # seconds a PowerShell group may take; a test may lower it


def end_group(proc, ledger):
    """Ends one group of Rig.run that has not finished: kills its root (the Popen handle pins this PID: it is the group's own root), waits for it (30 s at most; a
    TimeoutExpired is the caller's to handle) and ends the helper processes of its ledger, each by exact PID plus creation time through its own handle, never by name, parent
    or tree. Returns the PIDs it ended."""
    if proc.poll() is None:
        proc.kill()
    proc.wait(timeout=30)
    entries = [line.split() for line in ledger.read_text().splitlines() if line.strip()] if ledger.exists() else []
    return [int(e[1]) for e in entries if len(e) == 3 and ours_alive(int(e[1]), int(e[2]), terminate=True)]


class Rig:
    """Runs groups of PowerShell case bodies, each group in a fresh Windows PowerShell 5.1 that joined its own job object, concurrently; returns {case: result}."""

    def __init__(self, work, data):
        self.work, self.data, self.count = Path(work), data, 0  # count: every group of every run() has its own files

    def run(self, groups):
        """groups: a list of {case: body} or ({case: body}, extra environment)."""
        procs = []
        for group in groups:
            n, self.count = self.count, self.count + 1
            bodies, env = group if isinstance(group, tuple) else (group, None)
            out = self.work / f"out-{n}.json"
            datafile = self.work / f"data-{n}.json"
            datafile.write_text(json.dumps(self.data), encoding="utf-8")
            fake = self.work / "nxm_fake_gui.py"
            fake.write_text(FAKE, encoding="utf-8")
            script = PREAMBLE
            for key, value in (("@LIB@", LIBRARY), ("@SCRATCH@", self.work), ("@PYTHON@", PYTHON), ("@FAKE@", fake), ("@PYNAME@", Path(PYTHON).stem), ("@DATA@", datafile), ("@OUT@", out),
                               ("@FORCE_SKIP@", {"preamble_skip": "1", "preamble_throws": "2" if "preflight" in bodies else "0", "ledger_throws": "3" if "preflight" in bodies else "0"}.get(os.environ.get("MODOPS_NXM_TEST_FORCE_PREFLIGHT"), "0")),
                               ("@GROUPLEDGER@", self.work / f"group-{n}.pids")):
                script = script.replace(key, ps_literal(value))
            script += "$script:Bodies = @{}\n"
            for name, body in bodies.items():
                script += f"$script:Bodies['{name}'] = {{\n{body}\n}}\n"
            script += RUNNER.replace("@NAMES@", ", ".join("'" + n + "'" for n in bodies)).replace("@OUT@", ps_literal(out))
            path = self.work / f"group-{n}.ps1"
            path.write_text(script, encoding="utf-8-sig")
            environment = {**os.environ, "MODOPS_NO_MODEL_CONFIG": "1", "MODOPS_LOCAL_SETTINGS": str(self.work / "no-settings.json"), **(env or {})}
            for name in ("MODOPS_TRIAL_QA_JOB", "MODOPS_TRIAL_QA_JOB_VERSION", "MODOPS_TRIAL_QA_SESSION"):
                environment.pop(name, None)
            if "MODOPS_MO2_ROOT" not in (env or {}):
                environment.pop("MODOPS_MO2_ROOT", None)
            log_path = self.work / f"group-{n}.log"
            log = log_path.open("wb")  # a file, not a pipe: no process that outlives its group can ever hold a reader of ours
            procs.append((out, subprocess.Popen([str(PS), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(path)], env=environment,
                                                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT), log, log_path, self.work / f"group-{n}.pids"))
        results, ended = {}, set()
        try:
            for n, (out, proc, log, log_path, ledger) in enumerate(procs):
                try:
                    proc.wait(timeout=GROUP_TIMEOUT)
                except subprocess.TimeoutExpired:
                    terminated = end_group(proc, ledger)
                    ended.add(n)
                    raise AssertionError(f"a PowerShell group did not finish (killed; helper processes ended through its ledger: {terminated})\n" + log_path.read_text("utf-8", errors="replace"))
                finally:
                    log.close()
                ended.add(n)
                if not out.exists():
                    raise AssertionError(f"a PowerShell group wrote no result (exit {proc.returncode})\n" + log_path.read_text("utf-8", errors="replace"))
                doc = json.loads(out.read_text("utf-8"))
                if "__skip__" in doc:
                    raise JobRefused(doc["__skip__"])
                results.update(doc)
        finally:  # F-2c-ci2-2: a timeout, a missing result or a skip in one group must not abandon the groups after it (never waited, their logs open, their work folder stuck in TEMP)
            for n, (out, proc, log, log_path, ledger) in enumerate(procs):
                try:
                    if n not in ended:
                        end_group(proc, ledger)
                except subprocess.TimeoutExpired:
                    print(f"rig cleanup: the root of group {n} (pid {proc.pid}) did not exit within 30 s after the kill", file=sys.stderr)  # the other groups are still ended
                finally:
                    log.close()
        return results


def short_path(path):
    buffer = ctypes.create_unicode_buffer(1024)
    n = ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, 1024)
    return buffer.value if 0 < n < 1024 else None


def identity(path):
    st = os.stat(path)
    return [str(st.st_dev), str(st.st_ino)]  # exactly the format the run contract and the prepare record bind


def junction(link, target, cleanups):
    done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, text=True, errors="replace")
    if done.returncode != 0:
        raise unittest.SkipTest("no junction: " + done.stdout + done.stderr)
    cleanups.append(link)


def free_drives():
    used = {chr(c) for c in range(65, 91) if os.path.exists(f"{chr(c)}:\\")}
    return [chr(c) for c in range(90, 67, -1) if chr(c) not in used]


def define_subst(letters, aliased, run=subprocess.run, identity_of=identity):
    """(the letter of a `subst` mapping that is proven ours or None, the letters tried). `subst` refuses a letter that is taken, but its check and its definition are not atomic, so
    the mapping is proven by file identity before it is used. The FIRST mapping whose proof fails ends the search (F-2c-1 d): another worker defined the same letter in the same
    instant and its mapping is the visible one; ours is not deleted (that would delete theirs), no case uses the letter, and trying more letters would only define more mappings
    that nothing deletes."""
    tried = []
    for letter in letters:
        tried.append(letter)
        done = run(["subst", f"{letter}:", str(aliased)], capture_output=True, text=True, errors="replace")
        if done.returncode != 0:
            continue
        try:
            ours = identity_of(Path(letter + ":" + chr(92) + "child")) == identity_of(aliased / "child")
        except OSError:
            ours = False
        return (letter if ours else None), tried
    return None, tried


def cases():
    """The PowerShell bodies of the acquisition, cleanup, recheck and refusal cases, by name."""
    b = {}
    # ------------------------------------------------------------------------------------------------------------ acquisition (2.2-2.4)
    b["happy"] = r"""
$r = Invoke-Start @{ fake = '--log-delay 0.7 --log-ts -0.2'; timeout = 15 }
if ($r.started) { $r.game_window = Wait-GameWindow $r.events_path; $r.stop = Invoke-Stop $script:Game 5 }
$r
"""
    quick = "--main no --exit-after 2.5 "  # the fake leaves the job 2.5 s after its windows exist (however slow it started): an unresolved box ends the start by itself, the job emptying
    for name, extra in {
        "stale_line": "--log-ts -30", "utc_plus8": "--log-offset-h 8", "utc_minus8": "--log-offset-h -8", "no_error_line": "--log-line no", "later_error": "--log-extra-e yes",
        "root_spelling": '--log-root "@ROOTUPPER@"', "other_command": "--log-cmd unreg", "dialog_32770": "--box dialog", "owned_window": "--box owned", "other_window": "--extra-window yes --log-delay 0.7",
        "child_failed_window": "--child qt", "two_boxes": "--boxes 2 --log-delay 0.7",  # the log line comes after the last window exists: no sample can see only the first window of the two with the anchor already written
    }.items():
        b[name] = f"Invoke-Start @{{ fake = '{quick}{extra}'; timeout = 8 }}"
    b["late_flush"] = r"""
$r = Invoke-Start @{ fake = '--log-delay 1.0 --log-ts -0.3'; timeout = 15 }
$r
"""
    b["non_root_pid_only"] = "Invoke-Start @{ fake = '--box none --main no --child qt --life 12'; timeout = 3 }"
    b["second_box_after_action"] = "Invoke-Start @{ fake = '--second-box-after 1.0 --main no --life 12'; timeout = 10 }"
    b["closed_by_someone_else"] = "Invoke-Start @{ fake = '--log-line no --box-life 1.0 --life 30'; timeout = 15 }"
    b["grace_expired"] = "Invoke-Start @{ fake = '--box-ignore-close yes --life 14'; timeout = 9 }"
    b["grace_deadline"] = "$script:QaNxmGraceSeconds = 30; try { Invoke-Start @{ fake = '--box-ignore-close yes --life 14'; timeout = 6 } } finally { $script:QaNxmGraceSeconds = 3.0 }"
    b["job_emptied"] = "Invoke-Start @{ fake = '--log-line no --exit-after 1.2 --main no'; timeout = 9 }"
    b["lone_lowercase"] = "Invoke-Start @{ fake = '--box-title failed --main no --exit-after 2.5'; timeout = 5 }"
    b["lone_padded"] = "Invoke-Start @{ fake = '--box-title \"Failed \" --main no --exit-after 2.5'; timeout = 5 }"
    b["nine_boxes"] = "Invoke-Start @{ fake = '--boxes 9 --log-line no --main no --exit-after 2.5'; timeout = 8 }"
    b["post_throws"] = r"""
function Send-QaNxmClose($Process, [IntPtr]$Window, [string]$Title, [bool]$Exact) { throw 'window_gone: x' }
Invoke-Start @{ fake = '--log-delay 0.7 --log-ts -0.2'; timeout = 10 }
"""
    b["post_wrapped"] = r"""
# the real native PostClose, called through PowerShell: its refusal reaches the rule inside a MethodInvocationException, the token is in the innermost exception
function Send-QaNxmClose($Process, [IntPtr]$Window, [string]$Title, [bool]$Exact) {
  $real = [int64]$script:QaOwnedIdentities[[string]$Process.Id]
  [ModOps.SkyrimQaNxm]::PostClose($Process, $script:QaOwnedJobName, $real, [uint32]($Process.Id + 1), $Window, $Title, $Exact)
}
Invoke-Start @{ fake = '--log-delay 0.7 --log-ts -0.2'; timeout = 10 }
"""
    b["sample_failure"] = r"""
function Get-QaNxmSample([string]$JobName, [uint32[]]$Only) { [pscustomobject]@{ Ok = $false; Error = 5; Stage = 'job'; Pids = @(); Windows = @() } }
Invoke-Start @{ fake = '--box none --main no --life 8'; timeout = 6 }
"""
    b["handler_present"] = "Invoke-Start @{ fake = '--box none --life 4 --main no'; timeout = 2; stub = $true }"
    # ------------------------------------------------------------------------------------------------------------ one evaluation with crafted facts (2.2)
    b["evaluate"] = r"""
$d = New-Tmp 'eval'; $root = Join-Path $d 'root'; $real = Join-Path $d 'real'
[void](New-Item -ItemType Directory -Path (Join-Path $root 'logs')); [void](New-Item -ItemType Directory -Path $real)
$script:Mo2Root = $root
$proc = $script:Outsider  # any Process object: New-QaNxmState reads the creation time registered for it
$script:QaOwnedIdentities = @{ ([string]$proc.Id) = [int64]$proc.StartTime.ToFileTimeUtc() }
$script:QaNxmBox = New-QaNxmBox
$S = New-QaNxmState $proc 'dedicated' $root ([string[]](Get-QaNxmRootId $root)) $real
$logPath = Join-Path $root 'logs\mo_interface.log'
$fwd = $root.Replace('\', '/')
function Stamp($when) { '[' + $when.ToString('yyyy-MM-dd HH:mm:ss.fff', [Globalization.CultureInfo]::InvariantCulture) + ' E] ' }
function Failure($when, $at = $fwd) { (Stamp $when) + "failed to invoke 'open $at/nxmhandler.exe reg SkyrimSE,Skyrim `"$at/ModOrganizer.exe`"': x (0x2)" }
function Window($class = 'Qt662QWindowIcon', $owner = 0) { $script:EvalN++; [pscustomobject]@{ Hwnd = [int64](1000 + $script:EvalN); Pid = [uint32]$proc.Id; Title = 'Failed'; Class = $class; Owner = [int64]$owner } }
$script:EvalN = 0
function Run($log, [double]$seenAfterLine, $win = $null, $wins = $null, $pids = $null) {
  if ($null -eq $log) { if ([IO.File]::Exists($logPath)) { [IO.File]::Delete($logPath) } } else { [IO.File]::WriteAllText($logPath, $log, (New-Object Text.UTF8Encoding $false)) }
  if ($null -eq $win) { $win = Window }
  if ($null -eq $wins) { $wins = @($win) }
  if ($null -eq $pids) { $pids = @([uint32]$proc.Id) }
  $entry = Add-QaNxmEntry $S $win
  $line = Get-QaNxmLastError $log
  $S.seen[[string]$win.Hwnd] = $(if ($line -and $line.when) { $line.when.AddSeconds($seenAfterLine) } else { [DateTime]::UtcNow })
  $ok = Test-QaNxmEvaluate $S $entry $win $wins $pids
  [ordered]@{ ok = [bool]$ok; reason = [string]$entry.reason }
}
$created = $S.created_utc
$out = [ordered]@{}
$out.matched = Run (Failure $created.AddSeconds(1)) 2
$out.skew_inside = Run (Failure $created.AddSeconds(-1.5)) 2
$out.skew_outside = Run (Failure $created.AddSeconds(-2.5)) 2
$out.sighting_late = Run (Failure $created.AddSeconds(1)) 16
$out.sighting_edge = Run (Failure $created.AddSeconds(1)) 14.5
$out.sighting_before = Run (Failure $created.AddSeconds(1)) -1
$out.log_unreadable = Run $null 0
$out.no_error_line = Run ((Stamp $created.AddSeconds(1)).Replace(' E]', ' I]') + 'nothing') 2
$out.later_error = Run ((Failure $created.AddSeconds(1)) + "`r`n" + (Stamp $created.AddSeconds(2)) + 'another') 2
$out.later_info_line = Run ((Failure $created.AddSeconds(1)) + "`r`n" + (Stamp $created.AddSeconds(2)).Replace(' E]', ' I]') + 'info') 2
$out.root_case = Run (Failure $created.AddSeconds(1) $root.ToUpperInvariant().Replace('\', '/')) 2
$out.not_qt = Run (Failure $created.AddSeconds(1)) 2 (Window 'qt662QWindowIcon' 0)
$out.owned = Run (Failure $created.AddSeconds(1)) 2 (Window 'Qt662QWindowIcon' 77)
$out.dialog = Run (Failure $created.AddSeconds(1)) 2 (Window '#32770' 0)
$out.pid_not_in_job = Run (Failure $created.AddSeconds(1)) 2 $null $null @([uint32]($proc.Id + 1))
$out.empty_job = Run (Failure $created.AddSeconds(1)) 2 $null $null @()
$other = [pscustomobject]@{ Hwnd = [int64]9; Pid = [uint32]($proc.Id + 1); Title = 'Other'; Class = 'Qt'; Owner = [int64]0 }
$w = Window
$out.other_window = Run (Failure $created.AddSeconds(1)) 2 $w @($w, $other)
$out.evaluations = $script:QaNxmBox.evaluations
$out
"""
    # ------------------------------------------------------------------------------------------------------------ cleanup (2.5)
    b["cleanup_non_main"] = r"""
$r = Invoke-Start @{ fake = '--box none --main no --titled Other --life 6'; timeout = 2; stub = $true; kind = '' }
$r.titled_seen = Wait-Event $r.events_path '^mo2 TITLED ' 30
$r.stop = Invoke-Stop $null 3
$r
"""
    b["cleanup_pending_box"] = r"""
$r = Invoke-Start @{ fake = '--log-line no --life 30'; timeout = 4 }
$r.stop = Invoke-Stop $null 3
$r.game_pid_file = [IO.File]::Exists((Join-Path $r.dir 'game.pid'))
$r
"""
    b["cleanup_late_box"] = r"""
$r = Invoke-Start @{ fake = '--late-box 1.5 --life 30'; timeout = 15 }
if ($r.started) {
  $deadline = [DateTime]::UtcNow.AddSeconds(8)
  while ([DateTime]::UtcNow -lt $deadline -and @(Read-Events $r.events_path | Where-Object { $_ -match '^mo2 BOX ' }).Count -lt 2) { Start-Sleep -Milliseconds 100 }
  $r.game_window = Wait-GameWindow $r.events_path
  $r.stop = Invoke-Stop $script:Game 5
  $r.events = @(Read-Events $r.events_path)
}
$r
"""
    b["legacy_pending_box"] = r"""
$r = Invoke-Start @{ fake = '--log-line no --life 30 --main no'; timeout = 4; stub = $true; kind = '' }
$r.stop = Invoke-Stop $null 3
$r
"""
    b["legacy_main_close"] = r"""
$r = Invoke-Start @{ fake = '--box none --life 30'; timeout = 15; stub = $true; kind = '' }
if ($r.started) { $r.game_window = Wait-GameWindow $r.events_path; $r.stop = Invoke-Stop $script:Game 5; $r.events = @(Read-Events $r.events_path) }
$r
"""
    # ------------------------------------------------------------------------------------------------------------ the Kill records, driven through Stop-QaGame with a scripted MO2 process (no real process)
    b["stop_records"] = r"""
$script:Plan = @(); $script:Fake = $null
function Assert-QaOwnedControl($Process, [string]$What) { }
function Get-QaOwnedProcessState($Process) { 'OWNED' }
function New-FakeMo2([bool[]]$Plan) {
  $p = [pscustomobject]@{ Exited = $false; Id = 777001; Kills = 0; Waits = (New-Object System.Collections.ArrayList); Plan = $Plan; Call = 0; Closed = 0 }
  $p | Add-Member ScriptProperty HasExited { $this.Exited }
  $p | Add-Member ScriptMethod Kill { $this.Kills++ }
  $p | Add-Member ScriptMethod CloseMainWindow { $this.Closed++; $true }
  $p | Add-Member ScriptMethod WaitForExit { param($ms) [void]$this.Waits.Add($ms); $r = $this.Plan[[Math]::Min($this.Call, $this.Plan.Count - 1)]; $this.Call++; return $r }
  return $p
}
function Win([string]$Title) { [pscustomobject]@{ Hwnd = [int64]5; Pid = [uint32]777001; Title = $Title; Class = 'Qt'; Owner = [int64]0 } }
function Run-Stop([bool[]]$Plan, $Windows, [bool]$Owned = $true, [bool]$PostThrows = $false) {
  $script:QaMo2Process = New-FakeMo2 $Plan
  $script:QaOwnedIdentities = @{ '777001' = 1 }
  $script:QaOwnedMode = $(if ($Owned) { $true } else { $null })
  $script:Windows = @($Windows); $script:Throw = $PostThrows
  function Get-QaNxmSample([string]$JobName, [uint32[]]$Only) { [pscustomobject]@{ Ok = $true; Error = 0; Stage = 'windows'; Pids = @(); Windows = @($script:Windows) } }
  function Send-QaNxmClose($Process, [IntPtr]$Window, [string]$Title, [bool]$Exact) { if ($script:Throw) { throw 'window_title_changed: x' }; $script:Posts++ }
  $script:Posts = 0
  [void](Stop-QaGame $null 1)
  $p = $script:QaMo2Process
  [ordered]@{ errors = @($script:QaCleanupErrors); kills = $p.Kills; waits = @($p.Waits); posts = $script:Posts; closed = $p.Closed }
}
$saved = $script:QaOwnedMode
$out = [ordered]@{}
try {
  $main = 'Skyrim Special Edition - Mod Organizer v2.5.2'
  $out.failed_post = Run-Stop @($false, $true) @((Win $main)) $true $true          # the main window is seen, the post throws, MO2 stays: the Kill record keeps the title
  $out.non_main = Run-Stop @($false, $true) @((Win 'Other')) $true $false          # a non-main window only: no post, and the Kill record names it
  $out.two_main = Run-Stop @($false, $true) @((Win $main), (Win ($main + ' 2'))) $true $false
  $out.no_window = Run-Stop @($false, $true) @() $true $false
  $out.exits_alone = Run-Stop @($true) @((Win $main)) $true $false                  # MO2 leaves within the wait: no Kill, no record
  $out.catch_branch = Run-Stop @($false, $false, $false) @((Win $main)) $true $false # the kill does not take: the catch branch kills again and records it before the Kill
  $out.non_owned = Run-Stop @($false, $true) @() $false $false                      # the non-owned cleanup is the base: no record
  $out.non_owned_catch = Run-Stop @($false, $false, $false) @() $false $false       # the same, through the catch branch (the first Kill does not take): still no record
} finally { $script:QaOwnedMode = $saved }
$out
"""
    # ------------------------------------------------------------------------------------------------------------ the pre-post re-check (2.2 clause 1)
    b["recheck"] = r"""
$r = Invoke-Start @{ fake = '--log-line no --hidden yes --titled "Failed again" --destroyed yes --child qt --life 30 --main no'; timeout = 6 }
$p = $script:QaMo2Process
[void](Wait-Event $r.events_path '^mo2 BOX ' 30)
$ev = @(Read-Events $r.events_path)
function Hwnd([string]$pattern) { $line = @($ev | Where-Object { $_ -match $pattern })[0]; if ($line) { return [IntPtr][int64]($line -split ' ')[2] } return [IntPtr]::Zero }
$box = Hwnd '^mo2 BOX '; $hidden = Hwnd '^mo2 HIDDEN '; $titled = Hwnd '^mo2 TITLED '; $gone = Hwnd '^mo2 DESTROYED '; $child = Hwnd '^child WINDOW '
$posts = { @(Read-Events $r.events_path | Where-Object { $_ -match 'WM_CLOSE' }).Count }
function Try-Close($proc, $h, $title, $exact) { try { Send-QaNxmClose $proc $h $title $exact; return 'posted' } catch { $e = $_.Exception; while ($e.InnerException) { $e = $e.InnerException }; return $e.Message } }
$out = [ordered]@{ started_error = $r.error; process_pid = $p.Id }
$out.gone = Try-Close $p $gone 'Failed' $true
$out.other_process = Try-Close $p $child 'Failed' $true
$out.hidden = Try-Close $p $hidden 'Failed' $true
$out.title = Try-Close $p $titled 'Failed' $true
$out.title_contains = Try-Close $p $titled 'Mod Organizer v' $false
$out.not_a_window = Try-Close $p ([IntPtr]::Zero) 'Failed' $true
$key = [string]$p.Id; $real = $script:QaOwnedIdentities[$key]
$script:QaOwnedIdentities[$key] = $real + 1
$out.creation = Try-Close $p $box 'Failed' $true
$script:QaOwnedIdentities.Remove($key)
$out.unregistered = Try-Close $p $box 'Failed' $true
$script:QaOwnedIdentities[$key] = $real
try { [ModOps.SkyrimQaNxm]::PostClose($p, $script:QaOwnedJobName, [int64]$real, [uint32]($p.Id + 1), $box, 'Failed', $true); $out.pid = 'posted' } catch { $e = $_.Exception; while ($e.InnerException) { $e = $e.InnerException }; $out.pid = $e.Message }
try { [ModOps.SkyrimQaNxm]::PostClose($p, 'Local\ModOpsNxmTest-missing-' + [guid]::NewGuid().ToString('N'), [int64]$real, [uint32]$p.Id, $box, 'Failed', $true); $out.job_missing = 'posted' } catch { $e = $_.Exception; while ($e.InnerException) { $e = $e.InnerException }; $out.job_missing = $e.Message }
$script:QaOwnedIdentities[[string]$script:Outsider.Id] = [int64]$script:Outsider.StartTime.ToFileTimeUtc()
$out.outside_job = Try-Close $script:Outsider $box 'Failed' $true
$out.posts_before_success = & $posts
$out.success = Try-Close $p $box 'Failed' $true
$out.posted = Wait-Event $r.events_path '^mo2 WM_CLOSE ' 20
$out.posts_after_success = & $posts
$p.Kill(); [void]$p.WaitForExit(5000)
$out.exited = Try-Close $p $box 'Failed' $true
$out.events = @(Read-Events $r.events_path)
$out.box_json = Get-BoxJson
$out
"""
    b["read_events_shared"] = r"""
$d = New-Tmp 'shared-read'; $f = Join-Path $d 'events.txt'
[IO.File]::WriteAllText($f, "mo2 A 1`nmo2 B 2`n")
$w = [IO.File]::Open($f, [IO.FileMode]::Append, [IO.FileAccess]::Write, [IO.FileShare]::ReadWrite)  # an open writer, like the fake's note()
try {
  $bytes = [Text.Encoding]::UTF8.GetBytes("mo2 C 3`nmo2 D")  # the last line is not complete yet
  $w.Write($bytes, 0, $bytes.Length); $w.Flush()
  $lines = @(Read-Events $f)
  $second = [IO.File]::Open($f, [IO.FileMode]::Append, [IO.FileAccess]::Write, [IO.FileShare]::ReadWrite); $second.Dispose()  # a writer can still open it: Read-Events holds nothing
} finally { $w.Dispose() }
[ordered]@{ lines = $lines; second_writer_opened = $true }
"""
    return b


def applicability_cases():
    """Calls of Test-QaNxmApplicability / Get-QaNxmHandlerError on the world the test built (no process), by name."""
    names = {
        "good": "ok", "id_by_handle_format": "root_identity_changed", "id_other_folder": "root_identity_changed", "root_junction": "root_not_plain_directory",
        "root_ancestor_junction": "real_instance_not_separated", "real_junction": "real_instance_not_plain_directory", "real_ancestor_junction": "real_instance_not_plain_directory",
        "real_8dot3": "real_instance_path_not_plain", "real_case_variant": "real_instance_not_separated", "real_subst_child": "real_instance_not_separated",
        "real_subst_parent": "real_instance_not_separated", "real_absent": "real_instance_not_plain_directory", "real_unmapped": "real_instance_not_plain_directory",
        "real_file": "real_instance_not_plain_directory", "real_is_root": "real_instance_not_separated", "real_inside_root": "real_instance_not_separated",
        "root_inside_real": "real_instance_not_separated", "handler_present": "nxmhandler_present", "id_malformed": "root_id_malformed", "id_short": "root_id_malformed",
        "root_relative": "root_path_not_plain", "root_8dot3": "root_path_not_plain", "real_empty": "real_instance_path_not_plain", "root_file": "root_not_plain_directory",
    }
    return names


APPLICABILITY_PS = r"""
$w = $script:Data.world
function Try-App($name, $root, $id, $real) {
  $a = Test-QaNxmApplicability 'dedicated' $root ([string[]]$id) $real
  [ordered]@{ ok = [bool]$a.ok; reason = [string]$a.reason; error = $a.error }
}
$out = [ordered]@{}
$out.good = Try-App 'good' $w.root $w.id.root $w.real
Initialize-QaGuardedNative
[uint64]$v = 0; [uint64]$i = 0; [uint32]$at = 0; [uint32]$e = 0
[void][ModOps.SkyrimQaGuarded]::Identity($w.root, [ref]$v, [ref]$i, [ref]$at, [ref]$e)
$out.id_by_handle_format = Try-App 'x' $w.root @([string]$v, [string]$i) $w.real
$out.id_other_folder = Try-App 'x' $w.root $w.id.other $w.real
$out.root_junction = Try-App 'x' $w.jroot $w.id.root $w.real
$out.root_ancestor_junction = Try-App 'x' $w.jholder_root $w.id.holder_root $w.real
$out.real_junction = Try-App 'x' $w.root $w.id.root $w.jreal
$out.real_ancestor_junction = Try-App 'x' $w.root $w.id.root $w.jholder_real
$out.real_8dot3 = if ($w.real_short) { Try-App 'x' $w.root $w.id.root $w.real_short } else { [ordered]@{ ok = $null; reason = $null; error = $null; skipped = $true } }
$out.real_case_variant = Try-App 'x' $w.root $w.id.root $w.root.ToUpperInvariant()
$out.real_subst_child = if ($w.subst) { Try-App 'x' $w.aliased_child $w.id.aliased_child ($w.subst + ':\child') } else { [ordered]@{ ok = $null; reason = $null; error = $null; skipped = $true } }
$out.real_subst_parent = if ($w.subst) { Try-App 'x' $w.aliased_child $w.id.aliased_child ($w.subst + ':\') } else { [ordered]@{ ok = $null; reason = $null; error = $null; skipped = $true } }
$out.real_absent = Try-App 'x' $w.root $w.id.root (Join-Path $w.base 'no-such-folder')
$out.real_unmapped = Try-App 'x' $w.root $w.id.root ($w.unmapped + ':\Modding\MO2')
$out.real_file = Try-App 'x' $w.root $w.id.root $w.file
$out.real_is_root = Try-App 'x' $w.root $w.id.root $w.root
$out.real_inside_root = Try-App 'x' $w.root $w.id.root $w.inside_root
$out.root_inside_real = Try-App 'x' $w.inside_root $w.id.inside_root $w.root
$out.handler_present = Try-App 'x' $w.stub $w.id.stub $w.real
$out.id_malformed = Try-App 'x' $w.root @('x', 'y') $w.real
$out.id_short = Try-App 'x' $w.root @($w.id.root[0]) $w.real
$out.root_relative = Try-App 'x' 'root' $w.id.root $w.real
$out.root_8dot3 = if ($w.root_short) { Try-App 'x' $w.root_short $w.id.root $w.real } else { [ordered]@{ ok = $null; reason = $null; error = $null; skipped = $true } }
$out.real_empty = Try-App 'x' $w.root $w.id.root ''
$out.root_file = Try-App 'x' $w.file $w.id.file $w.real
# MO2's log: the real sample, the bounded tail, and a log that is open for writing
$sample = "[2026-10-10 13:22:21.976 D] command line: 'E:\Modding\Skyrim\MO2-Autopilot\ModOrganizer.exe'`r`n[2026-10-10 13:22:22.053 W] 'E:/Modding/Skyrim/MO2-Autopilot/nxmhandler.exe' seems to be missing, an antivirus may have deleted it`r`n[2026-10-10 13:22:24.734 E] failed to invoke 'open E:/Modding/Skyrim/MO2-Autopilot/nxmhandler.exe reg SkyrimSE,Skyrim `"E:/Modding/Skyrim/MO2-Autopilot/ModOrganizer.exe`"': x (0x2)`r`n[2026-10-10 13:22:25.001 I] later info`r`n"
$last = Get-QaNxmLastError $sample
$creation = [DateTimeOffset]::new(2026, 10, 10, 21, 22, 21, 976, [TimeSpan]::FromHours(8)).UtcDateTime
$log = Join-Path $w.base 'tail.log'
$writer = [IO.File]::Open($log, [IO.FileMode]::Create, [IO.FileAccess]::Write, [IO.FileShare]::ReadWrite)
$filler = [Text.Encoding]::UTF8.GetBytes(("[2026-10-10 13:00:00.000 I] " + ('x' * 40) + [string][char]0x7cfb + "`r`n") * 20000)
$writer.Write($filler, 0, $filler.Length)
$tail = [Text.Encoding]::UTF8.GetBytes([string]$last.line + "`r`n")
$writer.Write($tail, 0, $tail.Length); $writer.Flush()
$text = Read-QaNxmLogTail $log   # read while the writer still holds the file open
$writer.Dispose()
$out.sample = [ordered]@{ when = (Format-QaNxmUtc $last.when); kind = [string]$last.when.Kind; utc_ok = [bool]($last.when -ge $creation.AddSeconds(-2) -and ($creation.AddSeconds(3) - $last.when).TotalSeconds -gt -15)
  size = (Get-Item $log).Length; tail_whole_lines = [bool]($text.StartsWith('[')); tail_bytes_max = [Text.Encoding]::UTF8.GetByteCount($text)
  tail_finds_last_error = [bool]((Get-QaNxmLastError $text).line -ceq $last.line); unreadable_is_null = ($null -eq (Read-QaNxmLogTail (Join-Path $w.base 'missing.log'))) }
# GetFileAttributesW: exists, absent in an existing folder, absent below a missing folder
$out.err_present = Get-QaNxmHandlerError $w.stub
$out.err_absent = Get-QaNxmHandlerError $w.root
$out.err_path_missing = Get-QaNxmHandlerError (Join-Path $w.base 'no-such-folder\deeper')
# errors 3 and 5 (an override of the one function that asks the file system) disable the rule
$out.err_forced = [ordered]@{}
foreach ($code in -1, 3, 5, 32, 2) {
  $script:Forced = $code
  function Get-QaNxmHandlerError([string]$Root) { $script:Forced }
  $out.err_forced["c$code"] = Try-App 'x' $w.root $w.id.root $w.real
  Remove-Item Function:\Get-QaNxmHandlerError
}
# any error inside the check refuses with a reason of the closed list (the producer's reasons are one list; there is no internal-only reason)
function Get-QaNxmHandlerError([string]$Root) { throw 'boom' }
$out.err_throw = Try-App 'x' $w.root $w.id.root $w.real
Remove-Item Function:\Get-QaNxmHandlerError
$out
"""

# The calls that need the world's environment redirected before the library loads (the real instance never comes from there).
REDIRECT_PS = r"""
$w = $script:Data.world
$out = [ordered]@{}
$out.env = [ordered]@{ MODOPS_MO2_ROOT = $env:MODOPS_MO2_ROOT; MODOPS_LOCAL_SETTINGS = $env:MODOPS_LOCAL_SETTINGS; mo2_root = $script:Mo2Root; settings = @($script:ModOpsSettings.Keys) }
# the redirected settings name the root itself as the "real" instance and a disjoint folder as the MO2 root: the explicit parameter alone decides
$bad = Test-QaNxmApplicability 'dedicated' $w.root ([string[]]$w.id.root) $w.root
$good = Test-QaNxmApplicability 'dedicated' $w.root ([string[]]$w.id.root) $w.real
$out.explicit_overlap = [ordered]@{ ok = [bool]$bad.ok; reason = [string]$bad.reason }
$out.explicit_separate = [ordered]@{ ok = [bool]$good.ok; reason = [string]$good.reason }
$out
"""


def refusal_cases():
    b = {}
    # Start-QaGame, owned, no kind, a root without nxmhandler.exe: refuses before the process seam is reached
    b["unarmed_owned"] = r"""
$r = Invoke-Start @{ fake = '--life 3'; timeout = 3; kind = '' }
$r
"""
    b["unarmed_non_owned"] = r"""
$saved = $script:QaOwnedMode; $script:QaOwnedMode = $null
$script:Starts = 0
function Start-Process { $script:Starts++ }
try { $r = Invoke-Start @{ fake = '--life 3'; timeout = 3; kind = '' } } finally { $script:QaOwnedMode = $saved; Remove-Item Function:\Start-Process }
$r.start_process_calls = $script:Starts
$r
"""
    b["kind_without_owned_mode"] = r"""
$saved = $script:QaOwnedMode; $script:QaOwnedMode = $null
$script:Starts = 0
function Start-Process { $script:Starts++ }
try { $r = Invoke-Start @{ fake = '--life 3'; timeout = 3; stub = $true } } finally { $script:QaOwnedMode = $saved; Remove-Item Function:\Start-Process }
$r.start_process_calls = $script:Starts
$r
"""
    b["bad_kind"] = "Invoke-Start @{ fake = '--life 3'; timeout = 3; kind = 'qs0a_copy' }"
    b["kind_clone_unmarked"] = "Invoke-Start @{ fake = '--box none --main no --life 4'; timeout = 2; kind = 'qs2_clone' }"
    b["vfs_probe"] = r"""
$d = New-Tmp 'probe'; $root = Join-Path $d 'root'; [void](New-Item -ItemType Directory -Path $root)
$script:Mo2Root = $root
$script:Starts = 0
function Start-Process { $script:Starts++ }
$out = [ordered]@{}
try { [void](Invoke-QaVfsProbe 'P' @('C:\x') (Join-Path $d 'out.json') 1); $out.error = $null } catch { $out.error = $_.Exception.Message }
$out.start_process_calls = $script:Starts
Remove-Item Function:\Start-Process
$out
"""
    return b


# ---------------------------------------------------------------------------------------------------------------------- the shared run
_STATE = {}


def build_world(base, cleanups):
    base.mkdir()
    root, real, other = base / "modops-root-instance", base / "real-instance-dir", base / "other"
    stub, holder, aliased = base / "stub-root", base / "holder_t", base / "aliased"
    for folder in (root, real, other, stub, holder / "root2", holder / "real2", aliased / "child", root / "inner"):
        folder.mkdir(parents=True)
    (stub / "nxmhandler.exe").write_bytes(b"\0")
    file = base / "notadir.txt"
    file.write_bytes(b"x")
    junction(base / "jroot", root, cleanups)
    junction(base / "jreal", real, cleanups)
    junction(base / "jholder", holder, cleanups)
    letters = free_drives()
    random.SystemRandom().shuffle(letters)  # not from the top: the other test modules that substitute a drive take theirs from the top, and two starts in the same instant would pick the same letter
    subst, _ = define_subst(letters, aliased)
    if subst:
        cleanups.append(("subst", subst))
    used = {chr(c) for c in range(65, 91) if os.path.exists(f"{chr(c)}:\\")} | ({subst} if subst else set())
    unmapped = next((chr(c) for c in range(69, 91) if chr(c) not in used), "E")  # from the bottom: the substituted drive of another worker's test takes its letter from the top
    long_root, long_real = short_path(root), short_path(real)
    ids = {"root": identity(root), "other": identity(other), "stub": identity(stub), "file": identity(file), "inside_root": identity(root / "inner"),
           "holder_root": identity(holder / "root2"), "aliased_child": identity(aliased / "child")}
    return {"base": str(base), "root": str(root), "real": str(real), "other": str(other), "stub": str(stub), "file": str(file), "inside_root": str(root / "inner"),
            "jroot": str(base / "jroot"), "jreal": str(base / "jreal"), "jholder_root": str(base / "jholder" / "root2"), "jholder_real": str(base / "jholder" / "real2"),
            "aliased_child": str(aliased / "child"), "subst": subst, "unmapped": unmapped, "id": ids,
            "real_short": long_real if long_real and "~" in long_real else None, "root_short": long_root if long_root and "~" in long_root else None}


class DefineSubstTests(unittest.TestCase):
    """F-2c-1 (d): the drive search of build_world ends at the first mapping whose identity proof fails."""

    @staticmethod
    def runner(refused=()):
        calls = []

        def run(argv, **kwargs):
            calls.append(argv[1])
            return mock.Mock(returncode=1 if argv[1][0] in refused else 0)
        return run, calls

    def test_the_search_stops_after_the_first_failed_proof(self):
        run, calls = self.runner()
        same = lambda path: ["1", "1"]
        self.assertEqual(define_subst(["X", "Y", "Z"], Path("aliased"), run, same), ("X", ["X"]), "the first mapping that is proven ours is the answer")
        run, calls = self.runner(refused=("X",))
        self.assertEqual(define_subst(["X", "Y", "Z"], Path("aliased"), run, same), ("Y", ["X", "Y"]), "a letter that `subst` refuses is skipped")
        run, calls = self.runner()
        other = lambda path: ["1", str(hash(str(path)))]  # the visible mapping is another worker's: the two folders have different identities
        self.assertEqual(define_subst(["X", "Y", "Z"], Path("aliased"), run, other), (None, ["X"]))
        self.assertEqual(calls, ["X:"], "only one mapping was defined: no letter after the failed proof")
        run, calls = self.runner()

        def unreadable(path):
            raise OSError("not mapped")
        self.assertEqual(define_subst(["X", "Y"], Path("aliased"), run, unreadable), (None, ["X"]))
        self.assertEqual(calls, ["X:"])
        run, calls = self.runner(refused=("X", "Y", "Z"))
        self.assertEqual(define_subst(["X", "Y", "Z"], Path("aliased"), run, same), (None, ["X", "Y", "Z"]))
        self.assertEqual(define_subst([], Path("aliased"), run, same), (None, []))


def release(cleanups):
    for item in cleanups:
        if isinstance(item, tuple):
            subprocess.run(["subst", f"{item[1]}:", "/d"], capture_output=True)
        else:
            try:
                os.rmdir(item)
            except OSError:
                pass


# The live-window cases: each needs the library's sampler to find a real top-level window of a live fake process. They run only when the window preflight passed.
GROUPS = [
    ["happy", "stale_line", "utc_plus8", "other_window"],
    ["late_flush", "cleanup_late_box", "utc_minus8", "dialog_32770", "no_error_line", "lone_lowercase"],
    ["recheck", "grace_expired", "later_error", "owned_window", "job_emptied", "non_root_pid_only", "nine_boxes"],
    ["legacy_pending_box", "legacy_main_close", "cleanup_pending_box", "root_spelling", "other_command", "grace_deadline", "post_wrapped"],
    ["second_box_after_action", "child_failed_window", "two_boxes", "cleanup_non_main", "closed_by_someone_else", "post_throws", "lone_padded"],
]
LIVE = [name for names in GROUPS for name in names]
# The cases that need no real window (a scripted MO2 process, crafted facts, a stubbed sampler, a refusal before any process starts): they run whatever the preflight says.
SCRIPTED = ["stop_records", "handler_present", "evaluate", "sample_failure", "read_events_shared"]


def results():
    """Everything the PowerShell harness produced, computed once for the module (a failure is kept and raised again, never recomputed)."""
    if "results" not in _STATE and "error" not in _STATE:
        try:
            _STATE["results"] = run_everything()
        except BaseException as exc:  # noqa: BLE001 - a SkipTest or a failure of the rig itself: the same for every test
            _STATE["error"] = exc
    if "error" in _STATE:
        raise _STATE["error"]
    return _STATE["results"]


def run_everything():
    work = Path(tempfile.mkdtemp(prefix="nxm", dir=os.environ.get("MODOPS_NXM_TEST_TMP"))).resolve()
    _STATE["work"] = work
    _STATE["cleanups"] = []
    rig = Rig(work, {})
    pre = run_preflight(rig)  # first, alone: the live-window groups run only if the library's sampler can see a live fake's window
    _STATE["preflight"] = pre
    gated = () if pre["ok"] else LIVE
    why = str(pre.get("reason"))[:200]
    if os.environ.get("MODOPS_NXM_TEST_ONLY_PREFLIGHT"):  # test-only: the meta tests' child runs need nothing but the preflight
        return Results({"preflight": pre}, gated=LIVE if gated else (), why=why)
    world = build_world(work / "world", _STATE["cleanups"])
    _STATE["world"] = world
    rig.data = {"world": world}
    every, refusals = cases(), refusal_cases()
    refusals["unarmed_owned_marked"] = "Invoke-Start @{ fake = '--life 3'; timeout = 3; kind = ''; marker = $true }"
    pool = {**every, **refusals}
    assert set(LIVE) | set(SCRIPTED) | set(refusals) == set(pool), set(pool) ^ (set(LIVE) | set(SCRIPTED) | set(refusals))
    redirect_settings = work / "redirect-settings.json"
    redirect_settings.write_text(json.dumps({"mo2_root": world["other"], "real_instance": world["root"], "default_mo2": world["root"]}), encoding="utf-8")
    groups = [{n: pool[n] for n in names} for names in GROUPS] if pre["ok"] else []
    groups.append({n: pool[n] for n in SCRIPTED})
    groups.append(dict(refusals))
    groups.append({"applicability": APPLICABILITY_PS})
    groups.append(({"redirect": REDIRECT_PS}, {"MODOPS_MO2_ROOT": world["other"], "MODOPS_LOCAL_SETTINGS": str(redirect_settings)}))
    return Results({**rig.run(groups), "preflight": pre}, gated=gated, why=why)


def tearDownModule():
    if _STATE.get("work"):
        release(_STATE["cleanups"])
        shutil.rmtree(_STATE["work"], ignore_errors=True)
        _STATE["work"] = None


atexit.register(tearDownModule)  # a killed run must not leave substituted drives or denied files behind


def box_of(res):
    return None if res.get("box_json") is None else json.loads(res["box_json"])


def closes(res, role="mo2"):
    return [line for line in res["events"] if line.startswith(role + " WM_CLOSE ")]


def event_hwnds(res, tag, role="mo2"):
    return [int(line.split()[2]) for line in res["events"] if line.startswith(f"{role} {tag} ")]


@unittest.skipUnless(os.name == "nt", "Windows PowerShell")
class PreflightTests(unittest.TestCase):
    """The one precondition of every live-window case: the library's own sampler (Get-QaNxmSample, the native Take() on the rig's owned job, visible top-level windows of the job's
    processes) finds the one `Failed` window of a live probe fake, filtered like Step-QaNxm (the fake's PID, the exact title) and equal to the HWND the fake reported."""

    def test_the_librarys_sampler_finds_the_fake_failed_window(self):
        try:
            pre = results()["preflight"]
        except unittest.SkipTest as skip:  # the whole module is skipped (the machine refused the job object): under CI that must not turn the run green
            if on_ci():
                self.fail(f"the module was skipped under CI, so the window preflight could not run: {skip}")  # a refused job assignment is one loud failure too
            raise
        if pre["ok"]:
            self.assertEqual(pre["seam"], "", "a forced mismatch must never pass the preflight")
            self.assertGreaterEqual(pre["polls"], 1)
            self.assertTrue(pre["hwnd"], "the probe fake reported its window")
            return
        text = preflight_text(pre)
        if on_ci() and c_signature(pre.get("diagnostic")) and not require_live_windows():
            self.skipTest(f"{CLASS_C_PREFIX} {text}")  # class C: a non-interactive window station can never show a window; the diagnostic stays in the log
        if on_ci():
            self.fail(text)  # one loud failure instead of one per live-window case
        self.skipTest(text)

    @unittest.skipIf(META_CHILD, "a child run does not run the meta class, so it cannot be probed")
    def test_the_meta_tests_skip_only_on_a_host_refusal(self):
        results()  # a refused job object skips this too (PreflightTests' own failure above is the loud one)
        probe, saved = "test_the_diagnostic_text_is_bounded_whatever_the_probe_reports", _STATE.pop("error", None)
        def outcome(error):
            result = unittest.TestResult()
            if error is not None:
                _STATE["error"] = error
            try:
                PreflightMismatchTests(probe).run(result)
            finally:
                _STATE.pop("error", None)
            return len(result.skipped), len(result.errors) + len(result.failures), result.testsRun
        try:
            self.assertEqual(outcome(None), (0, 0, 1), "on a host that allows the job object the meta tests run")
            self.assertEqual(outcome(JobRefused("the job was refused")), (1, 0, 1), "a host refusal skips them")
            self.assertEqual(outcome(unittest.SkipTest("a junction could not be made")), (0, 0, 1), "any other module skip does not skip them")
            self.assertEqual(outcome(RuntimeError("anything else")), (0, 1, 1), "nothing else skips them")
        finally:
            if saved is not None:
                _STATE["error"] = saved

    def test_the_event_reader_shares_the_file_with_the_fake_that_writes_it(self):
        out = results()["read_events_shared"]
        self.assertEqual(out["lines"], ["mo2 A 1", "mo2 B 2", "mo2 C 3"], "complete lines only, read while a writer holds the file open")
        self.assertIs(out["second_writer_opened"], True)

    def test_every_scripted_case_starts_with_the_fake_the_preamble_set(self):
        # stop_records sets $script:Fake to $null; SCRIPTED keeps it first, so every case after it in the group would start `python ""` instead of the fake MO2 unless Clear-Job restores the value
        self.assertEqual(SCRIPTED[0], "stop_records")
        self.assertTrue({"handler_present", "evaluate", "sample_failure"} <= set(SCRIPTED[1:]))
        for name in SCRIPTED:
            with self.subTest(name):
                self.assertIs(results()["__fake_at_start__" + name], True, f"{name} started with another $script:Fake than the PREAMBLE's")


CI_DIAGNOSTIC = json.loads(r'''{"expected":{"pid":28888,"title":"Failed","hwnd":1900666,"seam":""},"fake":{"pid":28888,"exited":false,"exit_code":null,"session_seen_by_powershell":0,"self_reported":{"pid":28888,"session":0,"station":"Service-0x0-3e4$","desktop":"Default","python":"3.13.15"},"own_window":{"hwnd":1900666,"is_window":true,"visible":false,"rect":[120,160,420,260]},"events":["probe ENV {\"pid\": 28888, \"session\": 0, \"station\": \"Service-0x0-3e4$\", \"desktop\": \"Default\", \"python\": \"3.13.15\"}","probe OWN {\"hwnd\": 1900666, \"is_window\": true, \"visible\": false, \"rect\": [120, 160, 420, 260]}","probe WINDOW 1900666"]},"powershell":{"pid":27968,"session":0,"station":"Service-0x0-3e4$","desktop":"Default","account":"NT AUTHORITY\\NETWORK SERVICE"},"window":{"hwnd":1900666,"is_window":true,"pid":28888,"visible":false,"rect":[120,160,420,260],"title":"Failed","class":"Qt662QWindowIcon","parent":65594,"parent_visible":false,"parent_is_desktop":true,"owner":0},"job":{"fake_in_rig_job":"true","powershell_in_rig_job":"true","powershell_before_join":{"in_any_job":"false","ui_limits":"error:5"},"powershell_in_any_job_after_join":"true","ui_limits_rig_job":"0x0","ui_limits_nearest_job_after_join":"0x0"},"sample":{"ok":true,"stage":"windows","error":0,"pids":[27968,28888,28948],"windows":[]},"sample_by_pid":{"ok":true,"stage":"windows","error":0,"pids":[28888],"windows":[]},"metrics":{"screen_cx":1024,"screen_cy":768,"desktop_window_visible":false}}''')  # preflight-diagnostic-38169936674.json, byte-copied from the log of the failed runner21 run (private-evidence/ is absent in CI)


class PreflightUnitTests(unittest.TestCase):
    """c_signature, the environment seam and the text, on the real CI diagnostic and on variations of it (no process is started)."""

    def flipped(self, change):
        diag = copy.deepcopy(CI_DIAGNOSTIC)
        change(diag)
        return diag

    def test_a_pid_with_another_creation_time_is_not_ours(self):
        created = process_creation(os.getpid())
        self.assertTrue(created)
        self.assertTrue(ours_alive(os.getpid(), created), "this process with its own creation time is ours and alive")
        for wrong in (created + 1, created - 1, 0):
            self.assertFalse(ours_alive(os.getpid(), wrong), "the same PID with another creation time is a reused PID: not ours")
        sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            when = process_creation(sleeper.pid)
            self.assertFalse(ours_alive(sleeper.pid, when + 1, terminate=True), "a mismatched creation time is never terminated")
            self.assertIsNone(sleeper.poll())
            self.assertTrue(ours_alive(sleeper.pid, when, terminate=True), "an exact match is terminated through its own handle")
            sleeper.wait(timeout=10)
        finally:
            if sleeper.poll() is None:
                sleeper.kill()

    def test_the_module_ends_processes_only_through_ledgers(self):
        source = Path(__file__).read_text(encoding="utf-8")
        self.assertFalse(("task" + "kill") in source, "no process is ended by name, by parent PID or as a tree")  # (not assertNotIn: its message would embed the whole source)
        self.assertFalse(('"/' + 'T"') in source)

    def test_the_real_runner21_diagnostic_is_class_c(self):
        self.assertIs(c_signature(CI_DIAGNOSTIC), True)

    def test_each_of_the_five_terms_alone_makes_it_not_class_c(self):
        def local_station(d):  # term 1: session 1 on WinSta0 (the fake agrees, so only term 1 fails)
            for who in (d["powershell"], d["fake"]["self_reported"]):
                who.update(session=1, station="WinSta0")
        cases = {
            "1 interactive session and station": local_station,
            "2 the fake reports another session": lambda d: d["fake"]["self_reported"].update(session=1),
            "2 the fake reports another station": lambda d: d["fake"]["self_reported"].update(station="WinSta0"),
            "2 the fake reports another desktop": lambda d: d["fake"]["self_reported"].update(desktop="Winlogon"),
            "3 the desktop window is visible": lambda d: d["metrics"].update(desktop_window_visible=True),
            "3 the desktop visibility is not a bool": lambda d: d["metrics"].update(desktop_window_visible="false"),
            "3 the desktop visibility is missing": lambda d: d["metrics"].pop("desktop_window_visible"),
            "4 the window is not a window": lambda d: d["window"].update(is_window=False),
            "4 the probe could not create its window": lambda d: d["fake"]["events"].append("probe MAKE_FAILED 1407"),
            "5 the fake is not in the sampled job": lambda d: d["sample"].update(pids=[1, 2]),
            "5 the sample has no pid list": lambda d: d["sample"].pop("pids"),
            "a missing section": lambda d: d.pop("window"),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.assertIs(c_signature(self.flipped(change)), False)
        self.assertIs(c_signature(None), False)
        self.assertIs(c_signature({}), False)

    def test_the_local_forced_run_shape_is_not_class_c(self):
        local = self.flipped(lambda d: (d["powershell"].update(session=1, station="WinSta0"), d["fake"]["self_reported"].update(session=1, station="WinSta0"), d["metrics"].update(desktop_window_visible=True)))
        self.assertIs(c_signature(local), False)

    def test_the_environment_seam_is_inert_unless_it_is_set(self):
        local = {"ok": False, "diagnostic": self.flipped(lambda d: (d["powershell"].update(session=1, station="WinSta0"), d["metrics"].update(desktop_window_visible=True)))}
        here = sys.modules[__name__]
        with mock.patch.dict(os.environ), mock.patch.object(here, "META_CHILD", True):
            os.environ.pop("MODOPS_TEST_PREFLIGHT_ENV", None)
            self.assertIs(apply_env_seam(local), local, "unset: the very same object")
            os.environ["MODOPS_TEST_PREFLIGHT_ENV"] = "other"
            self.assertIs(apply_env_seam(local), local, "any other value: the same object")
            os.environ["MODOPS_TEST_PREFLIGHT_ENV"] = "service0"
            changed = apply_env_seam(local)
            with mock.patch.object(here, "META_CHILD", False):
                self.assertIs(apply_env_seam(local), local, "set, but not in a meta child run: the very same object")
        self.assertEqual(changed["diagnostic"]["env_seam"], "service0")
        self.assertEqual(changed["diagnostic"]["powershell"]["station"], "Service-0x0-3e4$")
        self.assertEqual(local["diagnostic"]["powershell"]["station"], "WinSta0", "the input is not modified")
        before, after = copy.deepcopy(local["diagnostic"]), changed["diagnostic"]  # only the environment facts differ
        for who in ("powershell", "fake"):
            for key in ("session", "station", "desktop"):
                (before["powershell"] if who == "powershell" else before["fake"]["self_reported"]).pop(key, None)
                (after["powershell"] if who == "powershell" else after["fake"]["self_reported"]).pop(key, None)
        before["metrics"].pop("desktop_window_visible"), after["metrics"].pop("desktop_window_visible")
        after.pop("env_seam")
        self.assertEqual(before, after)

    def test_the_text_uses_the_stored_log_tail_whole(self):
        thrown = "HEADER" + "x" * 1400 + "TAILMARK"
        text = preflight_text({"reason": "the preflight group did not produce a result", "thrown": thrown})
        self.assertIn("TAILMARK", text)
        self.assertIn("HEADER", text)


PREFLIGHT_TEST = "test_the_librarys_sampler_finds_the_fake_failed_window"
# the tests a forced-mismatch child run selects: the preflight and a spread of live-window tests (plain, subTests, a whole class, the enumerating one)
CHILD_TESTS = ["test_modops_nxm_box.PreflightTests.test_the_librarys_sampler_finds_the_fake_failed_window",
               "test_modops_nxm_box.AcquisitionTests.test_the_matching_box_is_closed_once_and_the_main_window_after_it_is_not_a_second_box",
               "test_modops_nxm_box.AcquisitionTests.test_every_clause_that_fails_leaves_the_box_unresolved_and_posts_nothing",
               "test_modops_nxm_box.AcquisitionTests.test_the_record_stays_within_its_bounds_and_the_closed_reasons",
               "test_modops_nxm_box.CleanupTests.test_a_non_main_window_of_mo2_is_never_sent_a_message",
               "test_modops_nxm_box.PrePostRecheckTests"]
LIVE_CHILD_METHODS = ["test_the_matching_box_is_closed_once_and_the_main_window_after_it_is_not_a_second_box", "test_every_clause_that_fails_leaves_the_box_unresolved_and_posts_nothing",
                      "test_the_record_stays_within_its_bounds_and_the_closed_reasons", "test_a_non_main_window_of_mo2_is_never_sent_a_message",
                      "test_each_fact_of_clause_one_refuses_on_its_own_and_nothing_is_posted"]
CHILD_ENV_OWN = ("CI", "GITHUB_ACTIONS", "MODOPS_NXM_TEST_FORCE_PREFLIGHT", "MODOPS_NXM_TEST_ONLY_PREFLIGHT", "MODOPS_NXM_TEST_PREFLIGHT_SECONDS", "MODOPS_REQUIRE_LIVE_WINDOWS",
                 "MODOPS_TEST_PREFLIGHT_ENV", "MODOPS_NXM_TEST_PIDLOG")
STATUS_LINE = re.compile(r"^\s*(\w+) \(([\w.]+)\)(?: \[(.*)\])? \.\.\. ?(.*)$", re.M)
_CHILDREN = {}
_PIDLOGS = {}

# (seam, CI set, variant): the variant "" is a plain forced child that also demands live windows (so it behaves the same on a class C runner); "service0" rewrites the diagnostic's
# environment facts to the CI fixture's and does not demand them (the class C skip); "service0+require" does demand them
FORCED = [("hidden", True, ""), ("other_pid", False, ""), ("preamble_skip", True, ""), ("preamble_skip", False, ""), ("group_fails", True, ""), ("create_fails", True, ""),
          ("other_hwnd", True, ""), ("lower_title", True, ""), ("hidden", True, "service0"), ("hidden", True, "service0+require"), ("create_fails", True, "service0"), ("preamble_throws", True, ""), ("ledger_throws", True, "")]


def run_child(seam, ci, variant=""):
    """(exit code, transcript) of this module's preflight and live tests run in a child interpreter whose probe is forced to a mismatch (the seam), with CI set or not."""
    handle, pidlog = tempfile.mkstemp(prefix="nxmpids", suffix=".txt", dir=_STATE.get("work"))  # inside the module's work folder: tearDownModule removes it
    os.close(handle)
    _PIDLOGS[(seam, ci, variant)] = pidlog
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("CLAUDE", "ANTHROPIC")) and k not in CHILD_ENV_OWN}
    env.update(MODOPS_NO_MODEL_CONFIG="1", MODOPS_NXM_META_CHILD="1", MODOPS_NXM_TEST_FORCE_PREFLIGHT=seam, MODOPS_NXM_TEST_ONLY_PREFLIGHT="1", MODOPS_NXM_TEST_PREFLIGHT_SECONDS="2", MODOPS_NXM_TEST_PIDLOG=pidlog)
    if variant != "service0":
        env["MODOPS_REQUIRE_LIVE_WINDOWS"] = "1"
    if variant.startswith("service0"):
        env["MODOPS_TEST_PREFLIGHT_ENV"] = "service0"
    if ci:
        env["CI"] = "1"
    done = subprocess.run([sys.executable, "-B", "-m", "unittest", "-v", *CHILD_TESTS], cwd=Path(__file__).resolve().parent, env=env, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, errors="replace", timeout=300)
    return done.returncode, done.stdout.replace("\r\n", "\n") + done.stderr.replace("\r\n", "\n")


def forced_child(seam, ci, variant=""):
    """The child runs of FORCED, started together the first time one is asked for (they only start a PowerShell and a probe each)."""
    if not _CHILDREN:
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            _CHILDREN.update(zip(FORCED, pool.map(lambda key: run_child(*key), FORCED)))
    if (seam, ci, variant) not in _CHILDREN:
        _CHILDREN[(seam, ci, variant)] = run_child(seam, ci, variant)
    return _CHILDREN[(seam, ci, variant)]


def _kernel32():
    k = ctypes.windll.kernel32
    k.OpenProcess.restype, k.OpenProcess.argtypes = ctypes.c_void_p, [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    k.GetProcessTimes.argtypes = [ctypes.c_void_p] + [ctypes.POINTER(ctypes.c_ulonglong)] * 4
    k.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    k.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    return k


def process_creation(pid):
    """The creation FILETIME of `pid`, or None when it cannot be opened."""
    k = _kernel32()
    handle = k.OpenProcess(0x1000, 0, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    try:
        created, exited, kernel, user = (ctypes.c_ulonglong(0) for _ in range(4))
        return created.value if k.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(exited), ctypes.byref(kernel), ctypes.byref(user)) else None
    finally:
        k.CloseHandle(handle)


def ours_alive(pid, filetime, terminate=False):
    """True only when `pid` is a live process created at exactly `filetime` (a reused PID, an exited process or an access error is "not ours"). With `terminate` it ends that process through
    the very handle it just checked, never a tree and never another process."""
    k = _kernel32()
    handle = k.OpenProcess(0x1001, 0, pid)  # PROCESS_TERMINATE | PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    try:
        created, exited, kernel, user = (ctypes.c_ulonglong(0) for _ in range(4))
        if not k.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(exited), ctypes.byref(kernel), ctypes.byref(user)):
            return False
        if created.value != filetime:
            return False
        code = ctypes.c_ulong(0)
        alive = bool(k.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259  # STILL_ACTIVE
        if alive and terminate:
            k.TerminateProcess(handle, 1)
        return alive
    finally:
        k.CloseHandle(handle)


def outcomes(transcript):
    """{test method: [(subTest name or None, status)]} from a unittest -v transcript; the status is what follows the dots ('' on the line of a test whose subTests carry the result)."""
    found = {}
    for m in STATUS_LINE.finditer(transcript):
        found.setdefault(m.group(1), []).append((m.group(3), m.group(4).strip()))
    return found


def skip_reason(status):
    return ast.literal_eval(status[len("skipped "):])


def diagnostic_of(seam, ci):
    """(the parsed object, its text) of the one JSON object of the preflight diagnostic in a child's transcript: in the failure text on CI, in the skip reason off CI."""
    code, transcript = forced_child(seam, ci)
    if ci:
        texts = re.findall(r"^AssertionError: (.*)$", transcript, re.M)
    else:
        texts = [skip_reason(status) for _, status in outcomes(transcript)[PREFLIGHT_TEST] if status.startswith("skipped ")]
    assert len(texts) == 1, (seam, ci, code, transcript[-3000:])
    head, _, body = texts[0].partition("preflight diagnostic: ")
    assert body, texts[0]
    return json.loads(body), body


@unittest.skipIf(META_CHILD, "a child run of the meta tests does not run them again")
@unittest.skipUnless(os.name == "nt", "Windows PowerShell")
class PreflightMismatchTests(unittest.TestCase):
    """The preflight's own behaviour, on forced mismatches: child runs of this module whose probe window is hidden (on CI) or looked for under another PID (off CI)."""

    def setUp(self):
        try:
            results()
        except JobRefused as skip:  # the host refuses the job object: the one loud failure is PreflightTests'; the forced child runs could not run their groups either
            self.skipTest(f"the host refused the job object, so the forced child runs are not run: {skip}")
        except unittest.SkipTest:
            pass  # any other module skip (a junction that cannot be made, say) does not concern the children, which build no world

    def test_a_forced_mismatch_on_ci_fails_the_preflight_once(self):
        code, transcript = forced_child("hidden", True)
        self.assertEqual([status for _, status in outcomes(transcript)[PREFLIGHT_TEST]], ["FAIL"], transcript[-3000:])
        self.assertNotEqual(code, 0)
        self.assertEqual(len(re.findall(r"^FAIL: ", transcript, re.M)), 1, "one loud failure, not one per live-window case")
        self.assertEqual(len(re.findall(r"^ERROR: ", transcript, re.M)), 0)

    def test_a_forced_mismatch_off_ci_is_a_visible_skip_with_the_diagnostic(self):
        code, transcript = forced_child("other_pid", False)
        seen = outcomes(transcript)[PREFLIGHT_TEST]
        self.assertEqual(len(seen), 1, transcript[-3000:])
        self.assertTrue(seen[0][1].startswith("skipped "), seen)
        self.assertIn("preflight diagnostic: {", skip_reason(seen[0][1]))
        self.assertEqual(code, 0, transcript[-3000:])

    def test_a_forced_mismatch_skips_the_dependent_cases_instead_of_running_them(self):
        for seam, ci in (("hidden", True), ("other_pid", False)):
            with self.subTest(f"{seam}, CI {'set' if ci else 'unset'}"):
                _, transcript = forced_child(seam, ci)
                seen = outcomes(transcript)
                self.assertEqual(sorted(m for m in seen if m != PREFLIGHT_TEST), sorted(LIVE_CHILD_METHODS), transcript[-3000:])
                for method in LIVE_CHILD_METHODS:
                    statuses = [status for _, status in seen[method] if status]
                    self.assertTrue(statuses, f"{method}: no result line")
                    for status in statuses:
                        self.assertTrue(status.startswith("skipped "), f"{method}: {status}")
                        self.assertIn("the window preflight failed", skip_reason(status), f"{method}: the skip names the preflight")

    def test_the_diagnostic_is_one_bounded_json_object_with_every_field(self):
        for seam, ci in (("hidden", True), ("other_pid", False)):
            with self.subTest(f"{seam}, CI {'set' if ci else 'unset'}"):
                diag, body = diagnostic_of(seam, ci)
                self.assertLessEqual(len(body), 8192)
                self.assertEqual(set(diag), {"expected", "fake", "powershell", "window", "job", "sample", "sample_by_pid", "metrics"})
                for who in (diag["fake"]["self_reported"], diag["powershell"]):  # session id, window station and desktop of both processes
                    self.assertIsInstance(who["session"], int)
                    self.assertTrue(isinstance(who["station"], str) and who["station"])
                    self.assertTrue(isinstance(who["desktop"], str) and who["desktop"])
                self.assertIsInstance(diag["fake"]["session_seen_by_powershell"], int)
                window = diag["window"]  # the fake's HWND, from the library side
                self.assertEqual(set(window), {"hwnd", "is_window", "pid", "visible", "rect", "title", "class", "parent", "parent_visible", "parent_is_desktop", "owner"})
                self.assertEqual(len(window["rect"]), 4)
                self.assertEqual(window["hwnd"], diag["expected"]["hwnd"])
                self.assertEqual(set(diag["job"]), {"fake_in_rig_job", "powershell_in_rig_job", "powershell_before_join", "powershell_in_any_job_after_join", "ui_limits_rig_job", "ui_limits_nearest_job_after_join"})
                before = diag["job"]["powershell_before_join"]  # the runner's own job, measured before the rig job was joined
                self.assertEqual(set(before), {"in_any_job", "ui_limits"})
                self.assertRegex(before["in_any_job"], r"^(true|false|error:[0-9]+)$")
                self.assertNotEqual(before["in_any_job"], "error:6", "CI-FLAKE-1: error:6 is ERROR_INVALID_HANDLE, the handle of a finalized Process object; the rig keeps that object alive")
                self.assertRegex(before["ui_limits"], r"^(0x[0-9a-f]+|error:[0-9]+)$")
                self.assertEqual(diag["job"]["powershell_in_rig_job"], "true", "after the join it is in the rig job")
                self.assertEqual(set(diag["fake"]), {"pid", "exited", "exit_code", "session_seen_by_powershell", "self_reported", "own_window", "events"})
                self.assertEqual(set(diag["sample"]), {"ok", "stage", "error", "pids", "windows"})
                self.assertEqual(set(diag["metrics"]), {"screen_cx", "screen_cy", "desktop_window_visible"})
                self.assertEqual(diag["expected"]["seam"], seam)
                self.assertEqual(diag["expected"]["pid"], diag["fake"]["pid"] + (1 if seam == "other_pid" else 0))
                if seam == "hidden":
                    self.assertIs(window["visible"], False, "the seam created the window without WS_VISIBLE")
                    self.assertIs(diag["fake"]["own_window"]["visible"], False)

    def test_a_refused_job_assignment_under_ci_fails_the_preflight_instead_of_skipping_the_module(self):
        code, transcript = forced_child("preamble_skip", True)
        self.assertEqual([status for _, status in outcomes(transcript)[PREFLIGHT_TEST]], ["FAIL"], transcript[-3000:])
        self.assertIn("the module was skipped under CI", transcript)
        self.assertIn("place its own process in a job object", transcript)
        self.assertEqual(len(re.findall(r"^FAIL: ", transcript, re.M)), 1, "one loud failure")
        self.assertEqual(len(re.findall(r"^ERROR: ", transcript, re.M)), 0)
        self.assertNotEqual(code, 0)
        code, transcript = forced_child("preamble_skip", False)  # off CI the module skip stands
        seen = outcomes(transcript)[PREFLIGHT_TEST]
        self.assertTrue(len(seen) == 1 and seen[0][1].startswith("skipped "), seen)
        self.assertEqual(code, 0, transcript[-3000:])

    def test_a_preflight_group_that_writes_no_result_is_one_failure_and_the_cases_skip(self):
        code, transcript = forced_child("group_fails", True)
        self.assertEqual([status for _, status in outcomes(transcript)[PREFLIGHT_TEST]], ["FAIL"], transcript[-3000:])
        self.assertIn("the preflight group did not produce a result", transcript)
        self.assertTrue(any("a PowerShell group wrote no result (exit 1)" in text for text in re.findall(r"^AssertionError: (.*)$", transcript, re.M)), "the header of the rig's message is in the CI text")
        self.assertEqual(len(re.findall(r"^FAIL: ", transcript, re.M)), 1, "one loud failure, not one per test")
        self.assertEqual(len(re.findall(r"^ERROR: ", transcript, re.M)), 0)
        self.assertNotEqual(code, 0)
        seen = outcomes(transcript)
        for method in LIVE_CHILD_METHODS:
            statuses = [status for _, status in seen[method] if status]
            self.assertTrue(statuses and all(status.startswith("skipped ") for status in statuses), f"{method}: {statuses}")

    def test_a_probe_that_cannot_create_its_window_still_reports_where_it_runs_and_the_error(self):
        diag, body = diagnostic_of("create_fails", True)
        self.assertLessEqual(len(body), 8192)
        reported = diag["fake"]["self_reported"]  # noted before the window is made
        self.assertIsInstance(reported["session"], int)
        self.assertTrue(isinstance(reported["station"], str) and reported["station"])
        self.assertTrue(isinstance(reported["desktop"], str) and reported["desktop"])
        self.assertTrue(any(line.startswith("probe MAKE_FAILED ") for line in diag["fake"]["events"]), diag["fake"]["events"])
        self.assertIsNone(diag["window"])
        self.assertIsNone(diag["fake"]["own_window"])
        self.assertIs(diag["fake"]["exited"], True)
        self.assertIsInstance(diag["sample"]["ok"], bool, "the job is sampled once although the fake reported no window")

    def test_a_class_c_runner_skips_the_preflight_visibly_and_the_cases_with_it(self):
        code, transcript = forced_child("hidden", True, "service0")
        seen = outcomes(transcript)[PREFLIGHT_TEST]
        self.assertTrue(len(seen) == 1 and seen[0][1].startswith("skipped "), transcript[-3000:])
        reason = skip_reason(seen[0][1])
        self.assertTrue(reason.startswith(CLASS_C_PREFIX), reason[:200])
        body = reason.partition("preflight diagnostic: ")[2]
        self.assertTrue(body.startswith("{"))
        diag = json.loads(body)
        self.assertTrue(c_signature(diag))
        self.assertEqual(diag["powershell"]["station"], "Service-0x0-3e4$")
        self.assertEqual(code, 0, transcript[-3000:])
        self.assertEqual(len(re.findall(r"^(FAIL|ERROR): ", transcript, re.M)), 0)
        for method in LIVE_CHILD_METHODS:
            statuses = [status for _, status in outcomes(transcript)[method] if status]
            self.assertTrue(statuses and all(status.startswith("skipped ") for status in statuses), f"{method}: {statuses}")

    def test_the_opt_in_restores_the_strict_failure_on_a_class_c_runner(self):
        code, transcript = forced_child("hidden", True, "service0+require")
        self.assertEqual([status for _, status in outcomes(transcript)[PREFLIGHT_TEST]], ["FAIL"], transcript[-3000:])
        self.assertEqual(len(re.findall(r"^FAIL: ", transcript, re.M)), 1)
        self.assertNotEqual(code, 0)

    def test_a_mismatch_that_is_not_class_c_fails_on_a_class_c_runner_without_the_opt_in(self):
        code, transcript = forced_child("create_fails", True, "service0")  # the environment facts of runner21, but the probe cannot create its window: term 4 fails
        self.assertEqual([status for _, status in outcomes(transcript)[PREFLIGHT_TEST]], ["FAIL"], transcript[-3000:])
        self.assertEqual(len(re.findall(r"^FAIL: ", transcript, re.M)), 1)
        self.assertNotEqual(code, 0)
        texts = re.findall(r"^AssertionError: (.*)$", transcript, re.M)
        self.assertEqual(len(texts), 1)
        self.assertFalse(texts[0].startswith(CLASS_C_PREFIX))
        self.assertFalse(c_signature(json.loads(texts[0].partition("preflight diagnostic: ")[2])))

    def test_a_preamble_that_throws_after_the_helper_started_is_one_failure(self):
        # the second throws right after the ledger append, before anything else ran; the marker is what each throw says, ASCII and not localised
        for seam, marker in (("preamble_throws", "forced PREAMBLE failure after the helper process started"), ("ledger_throws", "forced PREAMBLE failure right after the ledger append")):
            with self.subTest(seam):
                code, transcript = forced_child(seam, True)
                self.assertEqual([status for _, status in outcomes(transcript)[PREFLIGHT_TEST]], ["FAIL"], transcript[-3000:])
                self.assertEqual(len(re.findall(r"^FAIL: ", transcript, re.M)), 1)
                self.assertNotEqual(code, 0)
                # F-2c-ci2-1: not "is not recognized": Windows PowerShell 5.1 localises that text (zh-TW hosts print another sentence), so it never matched there. The error record's
                # FullyQualifiedErrorId carries the exception type, which is not localised.
                self.assertNotIn("CommandNotFoundException", transcript, "the trap's Stop-Outsider exists wherever the error happens")
                self.assertIn(marker, transcript, "the group's log tail with the PowerShell error record is in the failure text, so the check above read the real error output")

    def test_a_group_that_hangs_is_ended_through_its_ledger_and_leaves_nothing_alive(self):
        work = Path(tempfile.mkdtemp(prefix="nxmhang", dir=_STATE.get("work")))
        body = "$d = New-Tmp 'hang'; $script:FakeArgs = ('--role probe --events \"{0}\" --life 90' -f (Join-Path $d 'e.txt'))\n$null = Start-QaOwnedMo2Process 'x' ''\nStart-Sleep -Seconds 300\n"
        entries = []
        try:
            with mock.patch.object(sys.modules[__name__], "GROUP_TIMEOUT", 20):
                with self.assertRaises(AssertionError) as caught:
                    Rig(work, {}).run([{"hang": body}])
            self.assertIn("did not finish", str(caught.exception))
            entries = [line.split() for line in (work / "group-0.pids").read_text().splitlines() if line.strip()]
            self.assertEqual({entry[0] for entry in entries}, {"outsider", "fake"})
            deadline = time.time() + 10
            alive = [entry for entry in entries if ours_alive(int(entry[1]), int(entry[2]))]
            while alive and time.time() < deadline:
                time.sleep(0.2)
                alive = [entry for entry in alive if ours_alive(int(entry[1]), int(entry[2]))]
            self.assertEqual(alive, [], "the hung group's fake and helper process are ended")
            self.assertRegex(str(caught.exception), r"ended through its ledger: \[\d+, \d+\]|ended through its ledger: \[\d+\]")
        finally:
            for entry in entries:
                ours_alive(int(entry[1]), int(entry[2]), terminate=True)
            shutil.rmtree(work, ignore_errors=True)

    def test_a_timeout_in_one_group_ends_the_other_groups_of_the_run_too(self):
        """F-2c-ci2-2: the groups of one run() start together and are waited for one after the other; the first group that timed out used to abandon the rest (never waited, their
        logs open, their helper processes alive, their work folder stuck in TEMP). The timeout stays a failure; every group is killed, waited for and ended through its ledger."""
        work = Path(tempfile.mkdtemp(prefix="nxmhang2", dir=_STATE.get("work")))
        body = "$d = New-Tmp 'hang'; $script:FakeArgs = ('--role probe --events \"{0}\" --life 90' -f (Join-Path $d 'e.txt'))\n$null = Start-QaOwnedMo2Process 'x' ''\nStart-Sleep -Seconds 120\n"
        launched, entries, real_popen = [], [], subprocess.Popen

        def recording(cmd, *args, **kwargs):
            proc = real_popen(cmd, *args, **kwargs)
            launched.append((proc, kwargs.get("stdout")))
            return proc
        try:
            with mock.patch.object(sys.modules[__name__], "GROUP_TIMEOUT", 25), mock.patch.object(subprocess, "Popen", recording):
                with self.assertRaises(AssertionError) as caught:
                    Rig(work, {}).run([{"hang_a": body}, {"hang_b": body}])
            self.assertIn("did not finish", str(caught.exception), "the timeout is still a failure")
            self.assertEqual(len(launched), 2, "both groups were started")
            for proc, log in launched:
                self.assertIsNotNone(proc.poll(), "the root of every group is killed and waited for, none is abandoned")
                self.assertTrue(log.closed, "the log of every group is closed")
            for n in (0, 1):
                group = [line.split() for line in (work / f"group-{n}.pids").read_text().splitlines() if line.strip()]
                self.assertIn("outsider", {entry[0] for entry in group}, f"group {n} had started its helper process")
                entries += group
            deadline = time.time() + 10
            alive = [entry for entry in entries if ours_alive(int(entry[1]), int(entry[2]))]
            while alive and time.time() < deadline:
                time.sleep(0.2)
                alive = [entry for entry in alive if ours_alive(int(entry[1]), int(entry[2]))]
            self.assertEqual(alive, [], "the helper processes of both groups are ended")
            deadline = time.time() + 10
            while True:  # a killed process can hold its files for a moment more; nothing may hold them for long
                try:
                    shutil.rmtree(work)
                    break
                except PermissionError:
                    if time.time() > deadline:
                        raise
                    time.sleep(0.2)
        finally:
            for proc, _ in launched:
                if proc.poll() is None:
                    proc.kill()
            for ledger in (work / "group-0.pids", work / "group-1.pids"):  # whatever failed above, nothing of this test outlives it
                for line in (ledger.read_text().splitlines() if ledger.exists() else []):
                    entry = line.split()
                    if len(entry) == 3:
                        ours_alive(int(entry[1]), int(entry[2]), terminate=True)
            shutil.rmtree(work, ignore_errors=True)

    def test_a_wrong_hwnd_or_a_wrongly_cased_title_is_a_mismatch(self):
        for seam in ("other_hwnd", "lower_title"):
            with self.subTest(seam):
                code, transcript = forced_child(seam, True)
                self.assertEqual([status for _, status in outcomes(transcript)[PREFLIGHT_TEST]], ["FAIL"], transcript[-3000:])
                self.assertNotEqual(code, 0)
                texts = re.findall(r"^AssertionError: (.*)$", transcript, re.M)
                self.assertEqual(len(texts), 1)
                self.assertEqual(json.loads(texts[0].partition("preflight diagnostic: ")[2])["expected"]["seam"], seam)

    def test_no_fake_or_helper_process_outlives_a_forced_child_run(self):
        forced_child("hidden", True)
        owners = {}
        for key, path in _PIDLOGS.items():
            entries = [line.split() for line in Path(path).read_text().splitlines() if line.strip()]
            self.assertTrue(all(len(entry) == 3 for entry in entries), f"{key}: every ledger line is role, pid and creation time: {entries}")
            self.assertTrue(Path(path).resolve().is_relative_to(Path(_STATE["work"]).resolve()), f"{key}: the ledger is inside the module's work folder, which tearDownModule removes")
            self.assertTrue(any(entry[0] == "outsider" for entry in entries), f"{key}: the helper process the rig starts first is in the ledger")
            if key[0] not in ("preamble_skip", "group_fails", "preamble_throws", "ledger_throws"):
                self.assertTrue(any(entry[0] == "fake" for entry in entries), f"{key}: the probe is in the ledger")
            owners.update({(int(pid), int(filetime)): key for _, pid, filetime in entries})
        leaked, terminated = [], []
        try:
            deadline = time.time() + 10
            alive = {owner for owner in owners if ours_alive(*owner)}
            while alive and time.time() < deadline:
                time.sleep(0.2)
                alive = {owner for owner in alive if ours_alive(*owner)}
            leaked = sorted((pid, owners[(pid, filetime)]) for pid, filetime in alive)
        finally:  # only an exact PID plus creation time is ended, through its own handle, and what was ended is reported below
            for owner in owners:
                if ours_alive(*owner, terminate=True):
                    terminated.append(owner[0])
        self.assertEqual(leaked, [], f"processes a finished child run left behind (terminated now: {terminated})")

    def test_the_diagnostic_text_is_bounded_whatever_the_probe_reports(self):
        big = {"fake": {"events": ["x" * 500] * 100}, "sample": {"windows": [{"title": "t" * 300, "hwnd": i} for i in range(500)]}, "tail": "y" * 20000}
        text = bounded_json(big)
        self.assertLessEqual(len(text), 8192)
        self.assertEqual(set(json.loads(text)), {"fake", "sample", "tail"}, "cutting lists and strings keeps the shape")
        wide = {f"k{i}": i for i in range(5000)}  # nothing to cut: the last resort is a head of the text, still one valid and bounded JSON object
        last = bounded_json(wide)
        self.assertLessEqual(len(last), 8192)
        self.assertTrue(json.loads(last)["truncated"])
        self.assertLessEqual(len(preflight_text({"reason": "r", "diagnostic": big}).split("preflight diagnostic: ", 1)[1]), 8192)
        cjk = chr(0x7a97)  # a non-ASCII window title and account: the text stays ASCII and its BYTES stay within the bound
        foreign = {"sample": {"windows": [{"title": cjk * 5000, "hwnd": 1}]}, "powershell": {"account": cjk * 3 + chr(92) + cjk * 3}}
        for value in (foreign, {cjk + str(i): i for i in range(5000)}):
            text = bounded_json(value)
            self.assertTrue(text.isascii(), "the diagnostic is ASCII whatever the probe reports")
            self.assertLessEqual(len(text.encode()), 8192)
            json.loads(text)
        self.assertTrue(preflight_text({"reason": "r", "diagnostic": foreign}).isascii())


@unittest.skipUnless(os.name == "nt", "Windows PowerShell")
class AcquisitionTests(unittest.TestCase):
    """2.2-2.4 against a fake MO2 in a job: the real owned acquisition loop of Start-QaGame."""

    def test_the_matching_box_is_closed_once_and_the_main_window_after_it_is_not_a_second_box(self):
        res = results()["happy"]
        self.assertTrue(res["started"], res["error"])
        box, root = box_of(res), res["root"]
        self.assertEqual((box["action_count"], len(box["entries"])), (1, 1))
        self.assertGreaterEqual(box["evaluations"], 1)
        entry = box["entries"][0]
        self.assertEqual((entry["action"], entry["reason"], entry["title"], entry["class"], entry["owner_hwnd"]), ("WM_CLOSE", "matched", "Failed", "Qt662QWindowIcon", 0))
        self.assertEqual(entry["applicability"], {"root_kind": "dedicated", "nxmhandler_error": 2})
        self.assertEqual(entry["log"]["root_string"], root.replace("\\", "/"))
        self.assertRegex(entry["log"]["line_sha256"], r"^[0-9a-f]{64}$")
        self.assertRegex(entry["log"]["line_utc"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$")
        self.assertRegex(entry["log"]["creation_utc"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$")
        self.assertEqual(modops.TF_RESULT_AUTOMATED_TYPES["nxm_box"](box), True, "the record is accepted by the S5a-2b reader's closed schema")
        self.assertEqual(closes(res), [f"mo2 WM_CLOSE {entry['hwnd']}"], "exactly one message, to the box")
        self.assertEqual(event_hwnds(res, "BOX"), [entry["hwnd"]])
        self.assertEqual(len(event_hwnds(res, "MAIN")), 1, "MO2 reached its main window after the WM_CLOSE")
        self.assertEqual(entry["pid"], res["mo2_pid"])
        self.assertTrue(res["game_window"], "the stop waited for the fake game's window before it closed the game")

    def test_a_log_line_flushed_after_the_window_still_matches(self):
        res = results()["late_flush"]
        self.assertTrue(res["started"], res["error"])
        box = box_of(res)
        self.assertGreaterEqual(box["evaluations"], 2, "the window was evaluated again while the line was not flushed")
        self.assertEqual([(e["action"], e["reason"]) for e in box["entries"]], [("WM_CLOSE", "matched")])
        self.assertEqual(len(closes(res)), 1)

    REFUSALS = {
        "stale_line": "line_older_than_creation", "utc_plus8": "first_sighting_outside_window", "utc_minus8": "line_older_than_creation", "no_error_line": "no_error_line",
        "later_error": "latest_error_is_not_nxmhandler", "root_spelling": "latest_error_is_not_nxmhandler", "other_command": "latest_error_is_not_nxmhandler",
        "dialog_32770": "class_not_qt", "owned_window": "owned_window", "other_window": "other_window_present", "child_failed_window": "other_window_present",
        "two_boxes": "other_window_present",
    }

    def test_every_clause_that_fails_leaves_the_box_unresolved_and_posts_nothing(self):
        for name, reason in self.REFUSALS.items():
            with self.subTest(name):
                res = results()[name]
                self.assertFalse(res["started"])
                self.assertTrue(str(res["error"]).startswith("NXM_BOX_UNRESOLVED"), res["error"])
                box = box_of(res)
                self.assertEqual(box["action_count"], 0)
                self.assertGreaterEqual(len(box["entries"]), 1)
                self.assertEqual({e["action"] for e in box["entries"]}, {"none"})
                self.assertEqual({e["reason"] for e in box["entries"] if e["title"] == "Failed"}, {reason}, box["entries"])
                self.assertEqual([line for line in res["events"] if "WM_CLOSE" in line], [], "no message was posted to any window")
                self.assertTrue(modops.TF_RESULT_AUTOMATED_TYPES["nxm_box"](box))
                self.assertTrue(modops.qa_nxm_unresolved({"lifecycle_errors": [], "nxm_box": box}))

    def test_the_real_sample_line_is_read_as_utc(self):
        # the real MO2 2.5.2 start of QS0a attempt 2 (13:22 UTC log, a 21:22 +08:00 start): the library's parser returns the stamp as a UTC DateTime of Kind Utc, which is
        # what the creation-minus-skew comparison needs; the end-to-end refusal of a log written in local time is utc_plus8 / utc_minus8 above
        out = results()["applicability"]["sample"]
        self.assertEqual((out["when"], out["kind"]), ("2026-10-10T13:22:24.734Z", "Utc"))
        self.assertTrue(out["utc_ok"])

    def test_the_log_is_read_as_utf8_from_its_last_mebibyte(self):
        out = results()["applicability"]["sample"]
        self.assertTrue(out["tail_whole_lines"])
        self.assertLessEqual(out["tail_bytes_max"], 1 << 20)
        self.assertGreater(out["tail_bytes_max"], (1 << 20) - 200, "the whole mebibyte is read, minus the partial first line")
        self.assertTrue(out["tail_finds_last_error"])

    EVALUATIONS = {
        "matched": (True, "matched"), "skew_inside": (True, "matched"), "skew_outside": (False, "line_older_than_creation"),
        "sighting_late": (False, "first_sighting_outside_window"), "sighting_edge": (True, "matched"), "sighting_before": (False, "first_sighting_outside_window"),
        "log_unreadable": (False, "log_unreadable"), "no_error_line": (False, "no_error_line"), "later_error": (False, "latest_error_is_not_nxmhandler"),
        "later_info_line": (True, "matched"), "root_case": (False, "latest_error_is_not_nxmhandler"), "not_qt": (False, "class_not_qt"), "owned": (False, "owned_window"),
        "dialog": (False, "class_not_qt"), "pid_not_in_job": (False, "pid_not_in_job"), "empty_job": (False, "pid_not_in_job"), "other_window": (False, "other_window_present"),
    }

    def test_each_clause_of_one_evaluation_on_crafted_facts(self):
        out = results()["evaluate"]
        for name, (ok, reason) in self.EVALUATIONS.items():
            with self.subTest(name):
                self.assertEqual((out[name]["ok"], out[name]["reason"]), (ok, reason))
        self.assertEqual(out["evaluations"], len(self.EVALUATIONS), "every call is one evaluation in the record")

    def test_a_failed_window_of_another_process_in_the_job_is_never_acted_on(self):
        res = results()["non_root_pid_only"]
        self.assertTrue(str(res["error"]).startswith("SkyrimSE did not start"), res["error"])
        box = box_of(res)
        self.assertEqual((box["evaluations"], box["entries"], box["action_count"]), (0, [], 0))
        self.assertEqual([line for line in res["events"] if "WM_CLOSE" in line], [])
        self.assertEqual(len(event_hwnds(res, "WINDOW", "child")), 1, "the child's Failed window existed")
        child = results()["child_failed_window"]
        self.assertEqual(len(box_of(child)["entries"]), 1, "the root's own box only")
        self.assertNotIn(event_hwnds(child, "WINDOW", "child")[0], [e["hwnd"] for e in box_of(child)["entries"]])

    def test_only_exact_failed_windows_of_the_root_process_become_entries(self):
        recheck = results()["recheck"]
        entries = box_of(recheck)["entries"]
        box_hwnd = event_hwnds(recheck, "BOX")[0]
        self.assertEqual([e["hwnd"] for e in entries], [box_hwnd], "the hidden `Failed`, the `Failed again`, the destroyed one and the child's `Failed` are no entries")
        for name, title in (("lone_lowercase", "failed"), ("lone_padded", "Failed ")):
            with self.subTest(name):
                res = results()[name]
                self.assertTrue(str(res["error"]).startswith("SkyrimSE did not start"), res["error"])
                self.assertEqual((box_of(res)["evaluations"], box_of(res)["entries"]), (0, []), f"a lone window titled {title!r} is not the known box")
                self.assertEqual([line for line in res["events"] if "WM_CLOSE" in line], [])
                self.assertEqual(len(event_hwnds(res, "BOX")), 1, "the window existed")

    def test_a_sampling_failure_of_the_owned_job_stops_the_start_as_an_unresolved_box(self):
        res = results()["sample_failure"]
        self.assertFalse(res["started"])
        self.assertTrue(str(res["error"]).startswith("NXM_BOX_UNRESOLVED: the job of the owned job could not be sampled (win32 error 5)"), res["error"])
        self.assertTrue(res["process_started"], "MO2 was started (the box is a stage of its start)")

    def test_a_post_that_throws_is_never_recorded_as_an_action(self):
        res = results()["post_throws"]
        self.assertFalse(res["started"])
        self.assertTrue(str(res["error"]).startswith("NXM_BOX_UNRESOLVED: the one WM_CLOSE was not sent (window_gone)"), res["error"])
        box = box_of(res)
        self.assertEqual((box["action_count"], [(e["action"], e["reason"]) for e in box["entries"]]), (0, [("none", "window_gone")]))
        self.assertEqual([line for line in res["events"] if "WM_CLOSE" in line], [], "nothing was posted")

    def test_a_wrapped_post_failure_keeps_its_reason_token(self):
        res = results()["post_wrapped"]
        self.assertFalse(res["started"])
        self.assertTrue(str(res["error"]).startswith("NXM_BOX_UNRESOLVED: the one WM_CLOSE was not sent (process_pid_changed)"), res["error"])
        box = box_of(res)
        self.assertEqual((box["action_count"], [(e["action"], e["reason"]) for e in box["entries"]]), (0, [("none", "process_pid_changed")]), "the token of the innermost exception, not post_failed")
        self.assertEqual([line for line in res["events"] if "WM_CLOSE" in line], [])
        self.assertTrue(modops.TF_RESULT_AUTOMATED_TYPES["nxm_box"](box))

    def test_the_ninth_failed_window_stops_the_start_and_the_record_holds_eight(self):
        res = results()["nine_boxes"]
        self.assertTrue(str(res["error"]).startswith("NXM_BOX_UNRESOLVED: more Failed windows than the record holds"), res["error"])
        box = box_of(res)
        self.assertEqual(len(box["entries"]), 8)
        self.assertTrue(modops.TF_RESULT_AUTOMATED_TYPES["nxm_box"](box))

    def test_a_second_failed_window_after_the_action_is_never_acted_on(self):
        res = results()["second_box_after_action"]
        self.assertTrue(str(res["error"]).startswith("NXM_BOX_UNRESOLVED"), res["error"])
        box = box_of(res)
        self.assertEqual(box["action_count"], 1)
        self.assertEqual([(e["action"], e["reason"]) for e in box["entries"]], [("WM_CLOSE", "matched"), ("none", "second_box")])
        self.assertEqual(len(closes(res)), 1, "only the first box was ever closed")
        self.assertEqual(len({e["hwnd"] for e in box["entries"]}), 2)
        self.assertTrue(modops.qa_nxm_unresolved({"lifecycle_errors": [], "nxm_box": box}))

    def test_the_grace_period_is_three_seconds_and_then_the_box_is_unresolved(self):
        res = results()["grace_expired"]
        self.assertTrue(str(res["error"]).startswith("NXM_BOX_UNRESOLVED"), res["error"])
        entry = box_of(res)["entries"][0]
        self.assertEqual((entry["action"], entry["reason"]), ("WM_CLOSE", "grace_expired"))
        self.assertEqual(len(closes(res)), 1)
        self.assertGreaterEqual(res["seconds"], 3.0)
        self.assertLess(res["seconds"], 8.5, "it stopped at the grace period, not at the deadline")
        self.assertTrue(modops.qa_nxm_unresolved({"lifecycle_errors": [], "nxm_box": box_of(res)}))

    def test_an_acted_box_still_visible_at_the_deadline_is_unresolved(self):
        res = results()["grace_deadline"]
        self.assertTrue(str(res["error"]).startswith("NXM_BOX_UNRESOLVED"), res["error"])
        self.assertIn("the deadline passed", res["error"])
        entry = box_of(res)["entries"][0]
        self.assertEqual((entry["action"], entry["reason"]), ("WM_CLOSE", "grace_expired"))

    def test_a_game_that_appears_over_an_unresolved_box_is_unresolved_and_stays_owned(self):
        res = results()["closed_by_someone_else"]
        self.assertFalse(res["started"])
        self.assertTrue(str(res["error"]).startswith("NXM_BOX_UNRESOLVED: the game appeared"), res["error"])
        self.assertEqual([(e["action"], e["reason"]) for e in box_of(res)["entries"]], [("none", "no_error_line")])
        self.assertIsNotNone(res["target"], "the game process stays retained for the caller's cleanup although Start-QaGame threw")
        self.assertEqual([line for line in res["events"] if "WM_CLOSE" in line], [])

    def test_the_job_emptying_around_an_unresolved_box_is_labelled_not_a_timeout(self):
        res = results()["job_emptied"]
        self.assertTrue(str(res["error"]).startswith("NXM_BOX_UNRESOLVED"), res["error"])
        self.assertIn("left the job", res["error"])
        self.assertLess(res["seconds"], 8)
        self.assertEqual([e["action"] for e in box_of(res)["entries"]], ["none"])

    def test_the_rule_is_refused_before_anything_starts_in_a_root_that_has_nxmhandler(self):
        res = results()["handler_present"]
        self.assertFalse(res["process_started"])
        self.assertIn("NXM-1 does not apply (nxmhandler_present)", res["error"])
        self.assertEqual(box_of(res), {"evaluations": 0, "entries": [], "action_count": 0}, "the record also exists on a throw before the start")

    def test_the_record_stays_within_its_bounds_and_the_closed_reasons(self):
        for name, res in results().items():
            if isinstance(res, dict) and res.get("box_json"):
                with self.subTest(name):
                    self.assertTrue(modops.TF_RESULT_AUTOMATED_TYPES["nxm_box"](box_of(res)), res["box_json"])


@unittest.skipUnless(os.name == "nt", "Windows PowerShell")
class CleanupTests(unittest.TestCase):
    """2.5: the owned MO2 cleanup never dismisses a box, never posts to a non-main window, keeps its waits and records every Kill."""

    def test_the_owned_game_close_still_posts_to_the_game_and_records_closed(self):
        self.assertTrue(results()["happy"]["game_window"], "the fake game's window event was seen before the stop")
        stop = results()["happy"]["stop"]
        self.assertEqual((stop["game_stop"], stop["game_exit"]), ("closed", 0))
        self.assertEqual(len(closes({"events": stop_events(results()["happy"])}, "game")), 1)

    def test_mo2_that_exits_on_its_own_within_the_wait_is_not_killed(self):
        res = results()["happy"]
        stop = res["stop"]
        self.assertEqual((stop["error"], stop["cleanup_errors"], stop["mo2_exited"], stop["mo2_exit"]), (None, [], True, 0))
        main = event_hwnds(res, "MAIN")
        self.assertEqual(closes({"events": stop_events(res)}), [f"mo2 WM_CLOSE {box_of(res)['entries'][0]['hwnd']}", f"mo2 WM_CLOSE {main[0]}"], "the box once, then the main window")
        self.assertEqual((sent(res["sends"]), sent(stop["sends"])), ([["Failed", "True"]], [["Mod Organizer v", "False"]]), "one post to the box at the start, one to the main window at the cleanup")

    def test_a_legacy_owned_launch_posts_only_to_the_main_window_and_has_no_record(self):
        res = results()["legacy_main_close"]
        self.assertTrue(res["started"], res["error"])
        self.assertTrue(res["game_window"], "the fake game's window event was seen before the stop")
        self.assertIsNone(res["box_json"], "no nxm_box exists for a launch without a kind")
        stop = res["stop"]
        self.assertEqual((stop["error"], stop["cleanup_errors"], stop["mo2_exit"], stop["game_stop"]), (None, [], 0, "closed"))
        main = event_hwnds(res, "MAIN")
        self.assertEqual(closes({"events": stop_events(res)}), [f"mo2 WM_CLOSE {main[0]}"])
        self.assertEqual((sent(res["sends"]), sent(stop["sends"])), ([], [["Mod Organizer v", "False"]]), "the legacy start posts nothing; the cleanup posts to the main window only")
        self.assertIsNone(stop["box_json"])

    def test_a_legacy_owned_launch_with_a_pending_box_kills_without_a_post_and_with_the_fixed_error(self):
        res = results()["legacy_pending_box"]
        self.assertTrue(str(res["error"]).startswith("SkyrimSE did not start"), res["error"])
        self.assertIsNone(res["box_json"])
        stop = res["stop"]
        self.assertEqual(stop["cleanup_errors"], ["MO2 'Failed' window at cleanup; MO2 killed", "MO2 killed (window: Failed)"])
        self.assertIsNone(stop["box_json"])
        self.assertTrue(stop["mo2_exited"], f"MO2 had exited after the cleanup: {stop}")
        self.assertLess(stop["seconds"], 8, "killed at once, without the 60 s wait")
        self.assertEqual([line for line in stop_events(res) if "WM_CLOSE" in line], [])
        self.assertEqual((res["sends"], stop["sends"]), ([], []), "no post was even tried (a post an instant before the Kill would not reach the fake)")

    def test_cleanup_with_a_pending_box_kills_at_once_posts_nothing_and_keeps_the_entry_unresolved(self):
        res = results()["cleanup_pending_box"]
        self.assertTrue(str(res["error"]).startswith("NXM_BOX_UNRESOLVED"), res["error"])
        stop = res["stop"]
        self.assertEqual(stop["cleanup_errors"], ["MO2 killed (window: Failed)"])
        self.assertTrue(stop["mo2_exited"], f"MO2 had exited after the cleanup: {stop}")
        self.assertLess(stop["seconds"], 8)
        self.assertEqual([line for line in stop_events(res) if "WM_CLOSE" in line], [], "no message to any window")
        self.assertEqual((res["sends"], stop["sends"]), ([], []), "no post was even tried (a post an instant before the Kill would not reach the fake)")
        self.assertEqual([e["action"] for e in box_of(stop)["entries"]], ["none"])
        self.assertEqual(stop["game_stop"], "exited", "no game was handed to Stop-QaGame")
        events = stop_events(res)
        self.assertFalse(res["game_pid_file"], "no SkyrimSE ever appeared: this fake would have started its game had the box been closed")
        self.assertEqual([line for line in events if line.startswith(("game ", "mo2 MAIN"))], [])

    def test_a_box_that_appears_after_the_start_becomes_an_unresolved_entry_at_cleanup(self):
        res = results()["cleanup_late_box"]
        self.assertTrue(res["started"], res["error"])
        self.assertTrue(res["game_window"], "the fake game's window event was seen before the stop")
        stop = res["stop"]
        entries = box_of(stop)["entries"]
        self.assertEqual([(e["action"], e["reason"]) for e in entries], [("WM_CLOSE", "matched"), ("none", "cleanup_pending")])
        self.assertEqual(box_of(stop)["action_count"], 1)
        self.assertEqual(stop["cleanup_errors"], ["MO2 killed (window: Failed)"])
        self.assertEqual((stop["game_stop"], stop["game_exit"]), ("closed", 0), "the game close is untouched by the MO2 rule")
        self.assertEqual(closes({"events": stop_events(res)}), [f"mo2 WM_CLOSE {entries[0]['hwnd']}"], "only the first box was ever closed; cleanup posted nothing")
        self.assertEqual((sent(res["sends"]), stop["sends"]), ([["Failed", "True"]], []), "one post at the start; none at the cleanup, where a Failed window is visible")
        self.assertTrue(modops.TF_RESULT_AUTOMATED_TYPES["nxm_box"](box_of(stop)))
        self.assertTrue(modops.qa_nxm_unresolved({"lifecycle_errors": [], "nxm_box": box_of(stop)}))

    def test_a_non_main_window_of_mo2_is_never_sent_a_message(self):
        res = results()["cleanup_non_main"]
        self.assertTrue(str(res["error"]).startswith("SkyrimSE did not start"), res["error"])
        self.assertIs(res.get("titled_seen"), True, "the visible `Other` window existed before the stop, so 'no message was sent to it' is about a window that was there (F-2c-1 f)")
        stop = res["stop"]
        self.assertEqual(stop["cleanup_errors"], [], "no close failed, no kill: MO2 left on its own within the wait")
        self.assertEqual([line for line in stop_events(res) if "WM_CLOSE" in line], [], "the visible `Other` window got no message")
        self.assertEqual((res["sends"], stop["sends"]), ([], []), "no post was even tried at it")
        self.assertEqual((stop["mo2_exited"], stop["mo2_exit"]), (True, 98))

    MAIN = "Skyrim Special Edition - Mod Organizer v2.5.2"

    def test_the_kill_records_through_stop_qagame_with_a_scripted_mo2(self):
        out = results()["stop_records"]
        # a window was seen but the post threw: the Kill record keeps the title that was seen
        self.assertEqual(out["failed_post"], {"errors": ["MO2 close: window_title_changed: x", f"MO2 killed (window: {self.MAIN})"], "kills": 1, "waits": [60000, 10000], "posts": 0, "closed": 0})
        # only a non-main window: no post, and the record names it
        self.assertEqual(out["non_main"], {"errors": ["MO2 killed (window: Other)"], "kills": 1, "waits": [60000, 10000], "posts": 0, "closed": 0})
        # two main windows: no post (exactly one is required), the first one's title is recorded
        self.assertEqual(out["two_main"], {"errors": [f"MO2 killed (window: {self.MAIN})"], "kills": 1, "waits": [60000, 10000], "posts": 0, "closed": 0})
        self.assertEqual(out["no_window"], {"errors": ["MO2 killed (window: no window)"], "kills": 1, "waits": [60000, 10000], "posts": 0, "closed": 0})
        # MO2 leaves within the wait: the main window got its one message, no Kill, no record
        self.assertEqual(out["exits_alone"], {"errors": [], "kills": 0, "waits": [60000], "posts": 1, "closed": 0})
        # the first Kill does not take: the catch branch kills again, and records it BEFORE the Kill and its wait (which throws)
        self.assertEqual(out["catch_branch"], {"errors": [f"MO2 killed (window: {self.MAIN})", "MO2 cleanup: owned MO2 did not exit after termination", f"MO2 killed (window: {self.MAIN})",
                                                         "MO2 force cleanup: owned MO2 force cleanup is unverified"], "kills": 2, "waits": [60000, 10000, 10000], "posts": 1, "closed": 0})
        # the non-owned cleanup is the base: CloseMainWindow, the same waits, and no Kill record at all
        self.assertEqual(out["non_owned"], {"errors": [], "kills": 1, "waits": [60000, 10000], "posts": 0, "closed": 1})
        self.assertEqual(out["non_owned_catch"], {"errors": ["MO2 cleanup: owned MO2 did not exit after termination", "MO2 force cleanup: owned MO2 force cleanup is unverified"],
                                                  "kills": 2, "waits": [60000, 10000, 10000], "posts": 0, "closed": 1}, "the catch branch of the non-owned cleanup writes no Kill record either")


def sent(entries):
    """[title, exact] of every post the library tried (the log holds hwnd|title|exact)."""
    return [e.split("|")[1:] for e in entries]


def read_events(path):
    return Path(path).read_text("utf-8").splitlines() if Path(path).exists() else []


def stop_events(res):
    """Every event of the case, read after the harness finished: the cleanup's messages included."""
    return read_events(res["events_path"])


@unittest.skipUnless(os.name == "nt", "Windows PowerShell")
class ApplicabilityTests(unittest.TestCase):
    """2.1: the explicit gate. Every check is made on the bound inputs and refuses at the step that actually meets the problem."""

    def test_the_bound_identity_is_pythons_os_stat_pair_and_no_other_source(self):
        app = results()["applicability"]
        self.assertEqual(app["good"], {"ok": True, "reason": "matched", "error": 2})
        self.assertEqual(app["id_other_folder"]["reason"], "root_identity_changed", "the id of another folder is refused")
        self.assertEqual(app["id_by_handle_format"]["reason"], "root_identity_changed", "the 32-bit BY_HANDLE volume serial of the same folder is not the bound format")
        self.assertEqual(len(_STATE["world"]["id"]["root"]), 2)
        self.assertTrue(all(re.fullmatch(r"0|[1-9][0-9]{0,19}", part) for part in _STATE["world"]["id"]["root"]))

    def test_each_refusal_comes_from_the_step_that_actually_meets_the_problem(self):
        app = results()["applicability"]
        expected = {
            "root_junction": "root_not_plain_directory",  # the root-plain lstat
            "real_junction": "real_instance_not_plain_directory",  # the existence requirement
            "real_ancestor_junction": "real_instance_not_plain_directory",  # the existence requirement's ancestry (Get-QaPathAncestry must be non-null)
            "root_ancestor_junction": "real_instance_not_separated",  # Get-QaPathAncestry inside Test-QaPathSeparated
            "real_8dot3": "real_instance_path_not_plain",  # Get-QaPlainFullPath
            "real_case_variant": "real_instance_not_separated", "real_subst_child": "real_instance_not_separated", "real_subst_parent": "real_instance_not_separated",
            "real_absent": "real_instance_not_plain_directory", "real_unmapped": "real_instance_not_plain_directory", "real_file": "real_instance_not_plain_directory",
            "real_is_root": "real_instance_not_separated", "real_inside_root": "real_instance_not_separated", "root_inside_real": "real_instance_not_separated",
            "handler_present": "nxmhandler_present", "id_malformed": "root_id_malformed", "id_short": "root_id_malformed", "root_relative": "root_path_not_plain",
            "root_8dot3": "root_path_not_plain", "real_empty": "real_instance_path_not_plain", "root_file": "root_not_plain_directory",
        }
        for name, reason in expected.items():
            with self.subTest(name):
                if app[name].get("skipped"):
                    self.unavailable_alias(name)
                self.assertEqual((app[name]["ok"], app[name]["reason"]), (False, reason))

    ALIASES = {"real_8dot3": "8.3 name generation is off on the temp volume", "root_8dot3": "8.3 name generation is off on the temp volume",
               "real_subst_child": "no drive letter could be substituted", "real_subst_parent": "no drive letter could be substituted"}

    def unavailable_alias(self, name):
        """An alias the machine cannot build is a visible skip with its reason; on CI (runner21) the missing precondition is a failure, never a pass."""
        if os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS"):
            self.fail(f"{name}: the precondition is missing on CI ({self.ALIASES[name]})")
        self.skipTest(f"{name}: {self.ALIASES[name]}")

    def test_the_real_instance_exists_as_a_plain_folder_before_it_can_count_as_separate(self):
        app = results()["applicability"]
        for name in ("real_absent", "real_unmapped", "real_file", "real_junction", "real_ancestor_junction"):
            self.assertEqual(app[name]["reason"], "real_instance_not_plain_directory", name)
            self.assertNotEqual(app[name]["reason"], "matched")

    def test_the_get_file_attributes_error_must_be_exactly_two(self):
        app = results()["applicability"]
        self.assertEqual((app["err_present"], app["err_absent"], app["err_path_missing"]), (-1, 2, 3))
        forced = app["err_forced"]
        self.assertEqual({k: (v["ok"], v["reason"], v["error"]) for k, v in forced.items()},
                         {"c-1": (False, "nxmhandler_present", None), "c3": (False, "nxmhandler_error_3", 3), "c5": (False, "nxmhandler_error_5", 5),
                          "c32": (False, "nxmhandler_error_32", 32), "c2": (True, "matched", 2)})
        self.assertEqual((app["err_throw"]["ok"], app["err_throw"]["reason"]), (False, "evaluation_error"), "any error inside the check refuses, with a reason of the closed list")

    def test_a_redirected_mo2_root_or_settings_file_never_changes_the_bound_real_instance(self):
        out = results()["redirect"]
        world = _STATE["world"]
        self.assertEqual(out["env"]["MODOPS_MO2_ROOT"], world["other"])
        self.assertEqual(out["env"]["mo2_root"], world["other"], "the redirect was effective in the library")
        self.assertIn("real_instance", out["env"]["settings"])
        self.assertEqual(out["explicit_overlap"], {"ok": False, "reason": "real_instance_not_separated"}, "the explicit real instance decides, not the redirected settings")
        self.assertEqual(out["explicit_separate"], {"ok": True, "reason": "matched"})

    def test_the_log_is_the_real_utc_sample_and_a_bounded_shared_read(self):
        sample = results()["applicability"]["sample"]
        self.assertEqual((sample["when"], sample["kind"]), ("2026-10-10T13:22:24.734Z", "Utc"))
        self.assertGreater(sample["size"], 1 << 20)
        self.assertTrue(sample["tail_whole_lines"] and sample["tail_finds_last_error"] and sample["unreadable_is_null"])
        self.assertLessEqual(sample["tail_bytes_max"], 1 << 20)
        self.assertTrue(sample["utc_ok"])


@unittest.skipUnless(os.name == "nt", "Windows PowerShell")
class PrePostRecheckTests(unittest.TestCase):
    """2.3: all of clause 1 is proven again on the retained handle immediately before the one PostMessageW; each fact has its own refusal."""

    def test_each_fact_of_clause_one_refuses_on_its_own_and_nothing_is_posted(self):
        out = results()["recheck"]
        self.assertTrue(str(out["started_error"]).startswith("NXM_BOX_UNRESOLVED"), out["started_error"])
        expected = {"gone": "window_gone", "not_a_window": "window_gone", "other_process": "window_pid_changed", "hidden": "window_not_visible", "title": "window_title_changed",
                    "title_contains": "window_title_changed", "creation": "process_creation_changed", "unregistered": "process_pid_changed", "pid": "process_pid_changed",
                    "job_missing": "process_not_in_job", "outside_job": "process_not_in_job", "exited": "process_not_live"}
        for name, reason in expected.items():
            with self.subTest(name):
                self.assertTrue(out[name].startswith(reason + ":"), out[name])
        self.assertEqual(out["posts_before_success"], 0, "not one message was posted by any refused attempt")
        self.assertEqual(out["success"], "posted")
        self.assertTrue(out["posted"], "the fake saw the one WM_CLOSE (events: %s)" % out["events"])
        self.assertEqual(out["posts_after_success"], 1)
        self.assertEqual(len([e for e in out["events"] if "WM_CLOSE" in e]), 1)


@unittest.skipUnless(os.name == "nt", "Windows PowerShell")
class UnarmedRefusalTests(unittest.TestCase):
    """3: the rule is armed only by owned mode and an explicit kind; otherwise every starter refuses a root without nxmhandler.exe before any process starts."""

    def test_start_qagame_without_a_kind_refuses_in_the_owned_and_the_non_owned_branch(self):
        for name in ("unarmed_owned", "unarmed_owned_marked", "unarmed_non_owned"):
            with self.subTest(name):
                res = results()[name]
                self.assertFalse(res["started"])
                self.assertTrue(res["error"].startswith("NXM-1 is not armed (no root kind)"), res["error"])
                self.assertFalse(res["process_started"], "no process was started")
                self.assertIsNone(res["box_json"])
        self.assertEqual(results()["unarmed_non_owned"]["start_process_calls"], 0)

    def test_a_kind_without_owned_mode_refuses_whatever_the_root(self):
        res = results()["kind_without_owned_mode"]
        self.assertTrue(res["error"].startswith("NXM-1 root kind given without owned mode"), res["error"])
        self.assertEqual((res["process_started"], res["start_process_calls"]), (False, 0))
        self.assertIsNone(res["box_json"])

    def test_an_unknown_kind_and_the_accepted_second_kind(self):
        self.assertTrue(results()["bad_kind"]["error"].startswith("NXM-1 root kind 'qs0a_copy' is not dedicated or qs2_clone"))
        self.assertFalse(results()["bad_kind"]["process_started"])
        clone = results()["kind_clone_unmarked"]
        self.assertTrue(clone["process_started"], clone["error"])
        self.assertTrue(clone["error"].startswith("SkyrimSE did not start"), clone["error"])

    def test_the_vfs_probe_refuses_before_it_starts_anything(self):
        out = results()["vfs_probe"]
        self.assertTrue(out["error"].startswith("NXM-1 is not armed (no root kind)"), out["error"])
        self.assertEqual(out["start_process_calls"], 0)

    def test_invoke_mo2tool_refuses_a_root_without_nxmhandler_and_starts_nothing(self):
        script = ROOT / "scripts" / "runtime" / "Invoke-Mo2Tool.ps1"
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp).resolve().resolve()
            for name, stub in (("unmarked clone", False), ("dedicated root", False), ("root with the file", True)):
                root = tmp / name.replace(" ", "-")
                root.mkdir()
                if name == "dedicated root":
                    (root / "modops").mkdir()
                    (root / "modops" / "dedicated-instance.json").write_text("{}", encoding="utf-8")
                if stub:
                    (root / "nxmhandler.exe").write_bytes(b"\0")
                out = tmp / (root.name + ".json")
                # The real script runs through a wrapper that first defines the same Get-Process override as the rig: the owner's own MO2 or game never decides this test.
                wrapper = tmp / (root.name + ".ps1")
                wrapper.write_text("function Get-Process { [CmdletBinding()] param([Parameter(Position = 0)][string[]]$Name, [int[]]$Id)\n"
                                   "  if ($Name -and @($Name | Where-Object { $_ -in 'ModOrganizer', 'SkyrimSE', 'skse64_loader', 'x' }).Count -eq $Name.Count) { return }\n"
                                   "  Microsoft.PowerShell.Management" + BACKSLASH + "Get-Process @PSBoundParameters }\n"
                                   f"& '{script}' -Mo2Root '{root}' -ProfileName P -Executable X -ToolImage x.exe -Out '{out}' -TimeoutSec 5\nexit $LASTEXITCODE\n", encoding="utf-8-sig")
                done = subprocess.run([str(PS), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(wrapper)], capture_output=True, text=True,
                                      errors="replace", timeout=120, env=dict(os.environ, MODOPS_LOCAL_SETTINGS=str(tmp / "none.json"), MODOPS_NO_MODEL_CONFIG="1"))
                run = json.loads(out.read_bytes().decode("utf-8-sig"))
                with self.subTest(name):
                    if stub:
                        self.assertNotIn("NXMHANDLER_ABSENT", str(run["error"]), "the refusal does not fire where the file exists")
                    else:
                        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                        self.assertTrue(str(run["error"]).startswith("NXMHANDLER_ABSENT"), run["error"])
                        self.assertIsNone(run["tool_pid"])
                        self.assertEqual(run["remaining_processes"], [])

    def test_run_mo2_tool_refuses_before_it_runs_the_script(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp).resolve()
            gen = {"timeout_s": 5}
            for stub in (False, True):
                root = tmp / ("with" if stub else "without")
                root.mkdir()
                if stub:
                    (root / "nxmhandler.exe").write_bytes(b"\0")
                with mock.patch.object(modops.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")) as run:
                    got = modops.run_mo2_tool(root, "P", "X", None, None, gen, "x.exe", tmp / "run.json")
                with self.subTest(stub=stub):
                    if stub:
                        run.assert_called_once()
                    else:
                        run.assert_not_called()
                        self.assertIsNone(got["script_exit"])
                        self.assertTrue(got["error"].startswith("NXMHANDLER_ABSENT"), got)

    def test_nxmhandler_error_is_exactly_two_for_an_absent_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp).resolve()
            self.assertEqual(modops.nxmhandler_error(tmp), 2)
            self.assertEqual(modops.nxmhandler_error(tmp / "missing"), 3)
            (tmp / "nxmhandler.exe").write_bytes(b"\0")
            self.assertIsNone(modops.nxmhandler_error(tmp))

    def test_convert_qa_vfs_windows_args_matches_list2cmdline(self):
        """V-2: Convert-QaVfsWindowsArgs matches subprocess.list2cmdline for spaces and quotes."""
        skyrim_qa = ROOT / "scripts" / "runtime" / "SkyrimQa.ps1"
        test_argv = ["program.exe", "first arg", 'quote"inside', 'slash\\', 'trailing slash\\', 'complex \\"quoted\\" argument', '']
        ps_code = f"""
$ErrorActionPreference = 'Stop'
. '{skyrim_qa}'
$items = @('program.exe', 'first arg', 'quote"inside', 'slash\\', 'trailing slash\\', 'complex \\"quoted\\" argument', '')
$converted = Convert-QaVfsWindowsArgs $items
[IO.File]::WriteAllText($args[0], $converted, (New-Object Text.UTF8Encoding($false)))
"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp).resolve()
            ps_script = tmp / "test_args.ps1"
            out_file = tmp / "out.txt"
            ps_script.write_text(ps_code, encoding="utf-8-sig")
            done = subprocess.run([str(PS), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(ps_script), str(out_file)],
                                  capture_output=True, text=True, errors="replace", timeout=60)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            got = out_file.read_text(encoding="utf-8-sig").strip("\r\n")
            expected = subprocess.list2cmdline(test_argv)
            self.assertEqual(got, expected, "VFS_ARGV: Windows command-line escaping contract changed")

    def test_qualification_probe_parameter_set_unarmed_and_owned(self):
        """U-5: Invoke-Mo2Tool QualificationProbe parameter set behaves as closed probe in both unarmed and owned modes."""
        tool_script = ROOT / "scripts" / "runtime" / "Invoke-Mo2Tool.ps1"
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp).resolve()
            doc_file = tmp / "doc.json"
            doc_file.write_text("{}", encoding="utf-8")
            doc_sha = hashlib.sha256(b"{}").hexdigest()
            out_file = tmp / "out.json"

            # 1. Unarmed mode: must refuse because owned-job contract is missing
            done = subprocess.run([str(PS), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                  "-File", str(tool_script),
                                  "-InstanceDoc", str(doc_file), "-InstanceDocSha256", doc_sha,
                                  "-Out", str(out_file)],
                                  capture_output=True, text=True, errors="replace", timeout=60,
                                  env=dict(os.environ, MODOPS_LOCAL_SETTINGS=str(tmp / "none.json"), MODOPS_NO_MODEL_CONFIG="1"))
            self.assertNotEqual(done.returncode, 0)
            self.assertIn("QualificationProbe requires the complete owned-job contract", done.stderr + done.stdout)
            self.assertFalse(out_file.exists())

            # 2. Owned mode: contract present, enters Invoke-QaQualifiedVfsProbe (refuses malformed doc, not contract)
            owned_env = dict(os.environ,
                             MODOPS_LOCAL_SETTINGS=str(tmp / "none.json"),
                             MODOPS_NO_MODEL_CONFIG="1",
                             MODOPS_TRIAL_QA_JOB="Global\\SkyrimModOps-TrialQaObservation-v1",
                             MODOPS_TRIAL_QA_JOB_VERSION="1",
                             MODOPS_TRIAL_QA_SESSION="a" * 32)
            done_owned = subprocess.run([str(PS), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                         "-File", str(tool_script),
                                         "-InstanceDoc", str(doc_file), "-InstanceDocSha256", doc_sha,
                                         "-Out", str(out_file)],
                                         capture_output=True, text=True, errors="replace", timeout=60,
                                         env=owned_env)
            self.assertNotEqual(done_owned.returncode, 0)
            self.assertNotIn("QualificationProbe requires the complete owned-job contract", done_owned.stderr + done_owned.stdout)
            self.assertIn("QualificationProbe instance document is malformed", done_owned.stderr + done_owned.stdout)
            self.assertFalse(out_file.exists())

    def test_qualified_probe_handler_values_assert_zero_process(self):
        """U-5 / T-1: Invoke-QaQualifiedVfsProbe uses real Test-QaNxmApplicability and fakes only Get-QaNxmHandlerError.
        Handler -1, absent, 3, 5, exception assert 0 process starts; handler 2 positive control reaches owned start."""
        skyrim_qa = ROOT / "scripts" / "runtime" / "SkyrimQa.ps1"
        from tools import modops
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp).resolve()
            for h_val in (-1, "absent", 3, 5, "exception", 2):
                with self.subTest(handler=h_val):
                    doc_path = tmp / f"doc_{h_val}.json"
                    instance_root = tmp / f"inst_{h_val}"
                    instance_root.mkdir(parents=True, exist_ok=True)
                    (instance_root / "ModOrganizer.exe").write_bytes(b"exe")
                    real_instance = tmp / f"real_{h_val}"
                    real_instance.mkdir(parents=True, exist_ok=True)
                    evidence_dir = tmp / f"ev_{h_val}"
                    evidence_dir.mkdir(parents=True, exist_ok=True)
                    game_dir = tmp / f"game_{h_val}"
                    (game_dir / "Data").mkdir(parents=True, exist_ok=True)

                    root_id = modops.dedicated_root_id(instance_root)

                    doc_content = json.dumps({
                        "schema": "modops.mo2-instance.v1",
                        "instance": {"root": str(instance_root), "root_id": root_id},
                        "real_mo2_root": str(real_instance),
                        "profile": {"name": "Default"},
                        "game_root": str(game_dir),
                        "roots": {"evidence": str(evidence_dir)},
                        "bindings": {"synthetic": True}
                    })
                    doc_path.write_text(doc_content, encoding="utf-8")
                    doc_sha = hashlib.sha256(doc_content.encode("utf-8")).hexdigest()
                    out_path = evidence_dir / "vfs-producer.json"

                    ps_code = f"""
$ErrorActionPreference = 'Stop'
. '{skyrim_qa}'
$script:QaOwnedMode = $true
$script:QaOwnedJobName = 'Global\\FakeJob'
$script:QaOwnedContractVersion = '1'
function Get-QaOwnedContract {{
    return [ordered]@{{ version = '1'; name = 'Global\\FakeJob'; session = 'FakeSession' }}
}}
function Enable-QaOwnedMode($c) {{
    $script:QaOwnedMode = $true
}}
function Start-QaLineage {{
}}
function Get-QaStrictGameData($r) {{
    return (Join-Path '{str(game_dir.resolve()).replace(chr(92), "\\")}' 'Data')
}}
function Test-QaVfsOccupied($p) {{
    return $false
}}
$global:StartProcessCalls = 0
function Start-Process {{
    $global:StartProcessCalls++
    throw 'Start-Process should never be called'
}}
function Start-QaOwnedMo2Process($exe, $line) {{
    $global:StartProcessCalls++
    throw 'reached_owned_start'
}}
function Get-QaNxmHandlerError($r) {{
    if ('{h_val}' -eq 'exception') {{ throw 'simulated handler observation failure' }}
    if ('{h_val}' -eq 'absent') {{ return $null }}
    return [int]('{h_val}')
}}
try {{
    Invoke-QaQualifiedVfsProbe -InstanceDoc '{doc_path}' -InstanceDocSha256 '{doc_sha}' -Out '{out_path}'
    $exitCode = 0
}} catch {{
    $exitCode = 1
    $errMsg = $_.Exception.Message
}}
[IO.File]::WriteAllText('{tmp / f"res_{h_val}.json"}', (ConvertTo-Json -Compress @{{ exitCode = $exitCode; calls = $global:StartProcessCalls; err = $errMsg }}))
"""
                    runner = tmp / f"runner_{h_val}.ps1"
                    runner.write_text(ps_code, encoding="utf-8-sig")
                    done = subprocess.run([str(PS), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(runner)],
                                          capture_output=True, text=True, errors="replace", timeout=60)
                    res_file = tmp / f"res_{h_val}.json"
                    self.assertTrue(res_file.exists(), done.stdout + done.stderr)
                    res = json.loads(res_file.read_text(encoding="utf-8"))
                    if h_val == 2:
                        self.assertEqual(res["exitCode"], 1)
                        self.assertEqual(res["calls"], 1, "VFS_NXM_PREFLIGHT: Handler 2 positive control must reach Start-QaOwnedMo2Process")
                        self.assertIn("reached_owned_start", res["err"])
                    else:
                        self.assertEqual(res["exitCode"], 1)
                        self.assertEqual(res["calls"], 0, f"Expected 0 process starts for handler {h_val}")
                        self.assertIn("QualificationProbe NXM-1 preflight refused", res["err"])
                    self.assertFalse(out_path.exists())

    def test_owned_contract_positive_reaches_start(self):
        """Y-4: a proven owned job + handler error 2 must reach the single
        synthetic owned-start seam, never a genuine MO2 process."""
        skyrim_qa = ROOT / "scripts" / "runtime" / "SkyrimQa.ps1"
        from tools import modops
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp).resolve()
            for h_val in (2,):
                with self.subTest(handler=h_val):
                    doc_path = tmp / f"doc_{h_val}.json"
                    instance_root = tmp / f"inst_{h_val}"
                    instance_root.mkdir(parents=True, exist_ok=True)
                    (instance_root / "ModOrganizer.exe").write_bytes(b"exe")
                    real_instance = tmp / f"real_{h_val}"
                    real_instance.mkdir(parents=True, exist_ok=True)
                    evidence_dir = tmp / f"ev_{h_val}"
                    evidence_dir.mkdir(parents=True, exist_ok=True)
                    game_dir = tmp / f"game_{h_val}"
                    (game_dir / "Data").mkdir(parents=True, exist_ok=True)

                    root_id = modops.dedicated_root_id(instance_root)

                    doc_content = json.dumps({
                        "schema": "modops.mo2-instance.v1",
                        "instance": {"root": str(instance_root), "root_id": root_id},
                        "real_mo2_root": str(real_instance),
                        "profile": {"name": "Default"},
                        "game_root": str(game_dir),
                        "roots": {"evidence": str(evidence_dir)},
                        "bindings": {"synthetic": True}
                    })
                    doc_path.write_text(doc_content, encoding="utf-8")
                    doc_sha = hashlib.sha256(doc_content.encode("utf-8")).hexdigest()
                    out_path = evidence_dir / "vfs-producer.json"

                    ps_code = f"""
$ErrorActionPreference = 'Stop'
. '{skyrim_qa}'
$script:QaOwnedMode = $true
$script:QaOwnedJobName = 'Global\\FakeJob'
$script:QaOwnedContractVersion = '1'
function Get-QaOwnedContract {{
    return [ordered]@{{ version = '1'; name = 'Global\\FakeJob'; session = 'FakeSession' }}
}}
function Enable-QaOwnedMode($c) {{
    $script:QaOwnedMode = $true
}}
function Start-QaLineage {{
}}
function Get-QaStrictGameData($r) {{
    return (Join-Path '{str(game_dir.resolve()).replace(chr(92), "\\")}' 'Data')
}}
function Test-QaVfsOccupied($p) {{
    return $false
}}
$global:StartProcessCalls = 0
function Start-Process {{
    $global:StartProcessCalls++
    throw 'Start-Process should never be called'
}}
function Start-QaOwnedMo2Process($exe, $line) {{
    $global:StartProcessCalls++
    throw 'reached_owned_start'
}}
function Get-QaNxmHandlerError($r) {{
    if ('{h_val}' -eq 'exception') {{ throw 'simulated handler observation failure' }}
    if ('{h_val}' -eq 'absent') {{ return $null }}
    return [int]('{h_val}')
}}
try {{
    Invoke-QaQualifiedVfsProbe -InstanceDoc '{doc_path}' -InstanceDocSha256 '{doc_sha}' -Out '{out_path}'
    $exitCode = 0
}} catch {{
    $exitCode = 1
    $errMsg = $_.Exception.Message
}}
[IO.File]::WriteAllText('{tmp / f"res_{h_val}.json"}', (ConvertTo-Json -Compress @{{ exitCode = $exitCode; calls = $global:StartProcessCalls; err = $errMsg }}))
"""
                    runner = tmp / f"runner_{h_val}.ps1"
                    runner.write_text(ps_code, encoding="utf-8-sig")
                    done = subprocess.run([str(PS), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(runner)],
                                          capture_output=True, text=True, errors="replace", timeout=60)
                    res_file = tmp / f"res_{h_val}.json"
                    self.assertTrue(res_file.exists(), done.stdout + done.stderr)
                    res = json.loads(res_file.read_text(encoding="utf-8"))
                    if h_val == 2:
                        self.assertEqual(res["exitCode"], 1)
                        self.assertEqual(res["calls"], 1, "OWNED_JOB_CONTRACT: Handler 2 positive control must reach Start-QaOwnedMo2Process")
                        self.assertIn("reached_owned_start", res["err"])
                    else:
                        self.assertEqual(res["exitCode"], 1)
                        self.assertEqual(res["calls"], 0, f"Expected 0 process starts for handler {h_val}")
                        self.assertIn("QualificationProbe NXM-1 preflight refused", res["err"])
                    self.assertFalse(out_path.exists())


    def test_owned_contract_missing_refuses_without_start(self):
        """Y-2: a syntactically well-formed, bound synthetic instance document
        without the owned-job contract refuses before any child or output."""
        skyrim_qa = ROOT / "scripts" / "runtime" / "SkyrimQa.ps1"
        from tools import modops
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp).resolve()
            for h_val in ("owned_missing",):
                with self.subTest(handler=h_val):
                    doc_path = tmp / f"doc_{h_val}.json"
                    instance_root = tmp / f"inst_{h_val}"
                    instance_root.mkdir(parents=True, exist_ok=True)
                    (instance_root / "ModOrganizer.exe").write_bytes(b"exe")
                    real_instance = tmp / f"real_{h_val}"
                    real_instance.mkdir(parents=True, exist_ok=True)
                    evidence_dir = tmp / f"ev_{h_val}"
                    evidence_dir.mkdir(parents=True, exist_ok=True)
                    game_dir = tmp / f"game_{h_val}"
                    (game_dir / "Data").mkdir(parents=True, exist_ok=True)

                    root_id = modops.dedicated_root_id(instance_root)

                    doc_content = json.dumps({
                        "schema": "modops.mo2-instance.v1",
                        "instance": {"root": str(instance_root), "root_id": root_id},
                        "real_mo2_root": str(real_instance),
                        "profile": {"name": "Default"},
                        "game_root": str(game_dir),
                        "roots": {"evidence": str(evidence_dir)},
                        "bindings": {"synthetic": True}
                    })
                    doc_path.write_text(doc_content, encoding="utf-8")
                    doc_sha = hashlib.sha256(doc_content.encode("utf-8")).hexdigest()
                    out_path = evidence_dir / "vfs-producer.json"

                    ps_code = f"""
$ErrorActionPreference = 'Stop'
. '{skyrim_qa}'
$script:QaOwnedMode = $true
$script:QaOwnedJobName = 'Global\\FakeJob'
$script:QaOwnedContractVersion = '1'
function Get-QaOwnedContract {{
    return $null
}}
function Enable-QaOwnedMode($c) {{
    $script:QaOwnedMode = $true
}}
function Start-QaLineage {{
}}
function Get-QaStrictGameData($r) {{
    return (Join-Path '{str(game_dir.resolve()).replace(chr(92), "\\")}' 'Data')
}}
function Test-QaVfsOccupied($p) {{
    return $false
}}
$global:StartProcessCalls = 0
function Start-Process {{
    $global:StartProcessCalls++
    throw 'Start-Process should never be called'
}}
function Start-QaOwnedMo2Process($exe, $line) {{
    $global:StartProcessCalls++
    throw 'reached_owned_start'
}}
function Get-QaNxmHandlerError($r) {{
    if ('{h_val}' -eq 'exception') {{ throw 'simulated handler observation failure' }}
    if ('{h_val}' -eq 'absent') {{ return $null }}
    return [int]('2')
}}
try {{
    Invoke-QaQualifiedVfsProbe -InstanceDoc '{doc_path}' -InstanceDocSha256 '{doc_sha}' -Out '{out_path}'
    $exitCode = 0
}} catch {{
    $exitCode = 1
    $errMsg = $_.Exception.Message
}}
[IO.File]::WriteAllText('{tmp / f"res_{h_val}.json"}', (ConvertTo-Json -Compress @{{ exitCode = $exitCode; calls = $global:StartProcessCalls; err = $errMsg }}))
"""
                    runner = tmp / f"runner_{h_val}.ps1"
                    runner.write_text(ps_code, encoding="utf-8-sig")
                    done = subprocess.run([str(PS), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(runner)],
                                          capture_output=True, text=True, errors="replace", timeout=60)
                    res_file = tmp / f"res_{h_val}.json"
                    self.assertTrue(res_file.exists(), done.stdout + done.stderr)
                    res = json.loads(res_file.read_text(encoding="utf-8"))
                    self.assertEqual(res["exitCode"], 1)
                    self.assertEqual(res["calls"], 0,
                                     f"OWNED_JOB_CONTRACT: Expected 0 process starts for handler {h_val}")
                    self.assertIn("QualificationProbe requires the complete owned-job contract", res["err"])
                    self.assertFalse(out_path.exists())


    def test_probe_mo2_vfs_missing_gamedata_and_existing_outputs(self):
        """U-5 / W-2: Probe-Mo2Vfs.ps1 fails on missing GameData or pre-existing Out, .started, .error,
        and writes Out.error for post-collision validation failures."""
        probe_script = ROOT / "scripts" / "runtime" / "Probe-Mo2Vfs.ps1"
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp).resolve()
            game_data = tmp / "GameData"
            game_data.mkdir()
            out_file = tmp / "probe_out.json"

            # Case 1: Missing GameData writes Out.error and throws
            done = subprocess.run([str(PS), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                  "-File", str(probe_script),
                                  "-Out", str(out_file), "-Paths", "file.txt",
                                  "-GameData", str(tmp / "NonExistentData")],
                                  capture_output=True, text=True, errors="replace", timeout=60)
            self.assertNotEqual(done.returncode, 0, "VFS_GAMEDATA_MISSING: non-directory GameData was accepted")
            self.assertIn("GameData is missing", done.stderr + done.stdout)
            err_file = tmp / "probe_out.json.error"
            self.assertTrue(err_file.exists(), "VFS_ERROR_SIDECAR: missing GameData error sidecar")
            self.assertIn("GameData is missing", err_file.read_text(encoding="utf-8"))
            err_file.unlink()

            # Case 1b: Validation failure on unsafe VFS member writes Out.error and throws
            done = subprocess.run([str(PS), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                  "-File", str(probe_script),
                                  "-Out", str(out_file), "-Paths", "unsafe~1/bad.txt",
                                  "-GameData", str(game_data)],
                                  capture_output=True, text=True, errors="replace", timeout=60)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn("invalid VFS member", done.stderr + done.stdout)
            self.assertTrue(err_file.exists(), "VFS_ERROR_SIDECAR: invalid-member error sidecar missing")
            self.assertIn("invalid VFS member", err_file.read_text(encoding="utf-8"))
            err_file.unlink()

            # Case 2: Pre-existing Out file
            out_file.write_text("{}", encoding="utf-8")
            done = subprocess.run([str(PS), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                  "-File", str(probe_script),
                                  "-Out", str(out_file), "-Paths", "file.txt",
                                  "-GameData", str(game_data)],
                                  capture_output=True, text=True, errors="replace", timeout=60)
            self.assertNotEqual(done.returncode, 0, "VFS_OUTPUT_COLLISION: occupied output unexpectedly accepted")
            self.assertIn("VFS output collision", done.stderr + done.stdout)
            self.assertEqual(out_file.read_bytes(), b"{}", "VFS_OUTPUT_COLLISION: foreign Out bytes overwritten")
            out_file.unlink()

            # Case 3: Pre-existing Out.started file
            started_file = tmp / "probe_out.json.started"
            started_file.write_text("{}", encoding="utf-8")
            done = subprocess.run([str(PS), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                  "-File", str(probe_script),
                                  "-Out", str(out_file), "-Paths", "file.txt",
                                  "-GameData", str(game_data)],
                                  capture_output=True, text=True, errors="replace", timeout=60)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn("VFS output collision", done.stderr + done.stdout)
            started_file.unlink()

            # Case 4: Pre-existing Out.error file
            error_file = tmp / "probe_out.json.error"
            error_file.write_text("{}", encoding="utf-8")
            done = subprocess.run([str(PS), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                  "-File", str(probe_script),
                                  "-Out", str(out_file), "-Paths", "file.txt",
                                  "-GameData", str(game_data)],
                                  capture_output=True, text=True, errors="replace", timeout=60)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn("VFS output collision", done.stderr + done.stdout)
            error_file.unlink()

    def test_invoke_qa_vfs_probe_normalizes_data_paths(self):
        """W-2: Invoke-QaVfsProbe normalizes backslashes to forward slashes before Start-Process,
        and throws on invalid/unsafe members before starting any process."""
        skyrim_qa = ROOT / "scripts" / "runtime" / "SkyrimQa.ps1"
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp).resolve()
            mo2_root = tmp / "mo2"
            mo2_root.mkdir()
            (mo2_root / "ModOrganizer.ini").write_text("[General]\ngamePath=C:/FakeGame/Data\n", encoding="utf-8")
            out_file = tmp / "out.json"

            # 1. Backslash path is normalized to forward slash in argv to Start-Process
            ps_code = f"""
$ErrorActionPreference = 'Stop'
. '{skyrim_qa}'
function Get-QaMo2Root {{ return '{str(mo2_root).replace(chr(92), "\\")}' }}
function Get-QaNxmHandlerError($r) {{ return -1 }}
function Get-QaStrictGameData($r) {{ return 'C:\\FakeGame\\Data' }}
function Test-QaVfsOccupied($p) {{ return $false }}
$global:MoArgsSeen = $null
function Start-Process {{
    param([string]$FilePath, [string[]]$ArgumentList)
    $global:MoArgsSeen = $ArgumentList
    throw 'captured_args'
}}
try {{
    Invoke-QaVfsProbe -ProfileName 'Default' -DataPaths @('SKSE\\Plugins\\x.ini') -OutFile '{str(out_file).replace(chr(92), "\\")}'
}} catch {{
    $err = $_.Exception.Message
}}
[IO.File]::WriteAllText('{tmp / "res_norm.json"}', (ConvertTo-Json -Compress @{{ err = $err; args = $global:MoArgsSeen }}))
"""
            runner = tmp / "run_norm.ps1"
            runner.write_text(ps_code, encoding="utf-8-sig")
            done = subprocess.run([str(PS), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(runner)],
                                  capture_output=True, text=True, errors="replace", timeout=60)
            res = json.loads((tmp / "res_norm.json").read_text(encoding="utf-8"))
            self.assertEqual(res["err"], "captured_args")
            args_flat = " ".join(str(a) for a in res["args"])
            self.assertIn("SKSE/Plugins/x.ini", args_flat,
                          "VFS_DATA_PATH: normalized VFS member absent from actual launch argv")
            self.assertNotIn("SKSE\\Plugins\\x.ini", args_flat,
                             "VFS_DATA_PATH: raw backslashes crossed the launch boundary")

            # 2. Unsafe member throws before Start-Process
            ps_code_bad = f"""
$ErrorActionPreference = 'Stop'
. '{skyrim_qa}'
function Get-QaMo2Root {{ return '{str(mo2_root).replace(chr(92), "\\")}' }}
function Get-QaNxmHandlerError($r) {{ return -1 }}
function Get-QaStrictGameData($r) {{ return 'C:\\FakeGame\\Data' }}
function Test-QaVfsOccupied($p) {{ return $false }}
function Start-Process {{ throw 'Start-Process must not be called' }}
try {{
    Invoke-QaVfsProbe -ProfileName 'Default' -DataPaths @('../unsafe/x.ini') -OutFile '{str(out_file).replace(chr(92), "\\")}'
}} catch {{
    $err = $_.Exception.Message
}}
[IO.File]::WriteAllText('{tmp / "res_bad.json"}', (ConvertTo-Json -Compress @{{ err = $err }}))
"""
            runner_bad = tmp / "run_bad.ps1"
            runner_bad.write_text(ps_code_bad, encoding="utf-8-sig")
            done = subprocess.run([str(PS), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(runner_bad)],
                                  capture_output=True, text=True, errors="replace", timeout=60)
            res_bad = json.loads((tmp / "res_bad.json").read_text(encoding="utf-8"))
            self.assertIn("unsafe VFS member", res_bad["err"])


def started_result(**edits):
    """The smallest result.json the automated reader takes as the started variant (a startup refusal beside the record under test)."""
    result = {"skipped_screenshots_unfocused": 0, "skipped_screenshots_target_unavailable": 0, "skipped_screenshots_not_ready": 0, "profile": "Trial", "started": "2026-10-11T00:00:00Z",
              "keep_running": False, "dialogs": [], "screenshots": [], "auto_frames_requested": False, "formal_saves_before": {"pass": True, "count": 0},
              "profile_lists_sha256": {name: "0" * 64 for name in ("modlist.txt", "plugins.txt", "loadorder.txt")}, "trial_binding": {}, "lifecycle_errors": [], "launch_record": "C:\\run\\launch-identity.json", "finished": "2026-10-11T00:01:00Z",
              "screenshots_skipped": "NO_VISION_AUTOMATED", "stray_save_move": "SKIPPED_AUTOMATED"}
    result.update(edits)
    return result


def good_entry(**edits):
    entry = {"seen_at_s": 3.0, "hwnd": 470420968, "pid": 35412, "title": "Failed", "class": "Qt671QWindowIcon", "owner_hwnd": 0,
             "applicability": {"root_kind": "dedicated", "nxmhandler_error": 2},
             "log": {"root_string": "E:/Modding/Skyrim/MO2-Autopilot", "line_sha256": "6b5e8ea5cc3661a42fc2bfbec6bc693c5f26d96fad59606c2b1478fb4375e540",
                     "line_utc": "2026-10-11T05:17:05.944Z", "creation_utc": "2026-10-11T05:17:03.256Z"},
            "action": "WM_CLOSE", "reason": "matched"}
    entry.update(edits)
    return entry


def good_box(*entries, **edits):
    entries = list(entries) or [good_entry()]
    box = {"evaluations": 1, "entries": entries, "action_count": sum(e["action"] == "WM_CLOSE" for e in entries)}
    box.update(edits)
    return box


class ReaderTests(unittest.TestCase):
    """The S5a-2b reader's closed schema takes the record with exact types and bounds and refuses anything malformed; the shared type table still does not model the key."""

    def check(self, box):
        return modops.tf_result_automated_check(started_result(nxm_box=box))

    def test_the_real_attempt_two_record_is_accepted(self):
        self.assertEqual(self.check(good_box()), modops.QA_VARIANTS[3])
        self.assertEqual(self.check({"evaluations": 0, "entries": [], "action_count": 0}), modops.QA_VARIANTS[3])
        none_entry = good_entry(action="none", reason="class_not_qt", applicability={"root_kind": "dedicated", "nxmhandler_error": None},
                                log={"root_string": None, "line_sha256": None, "line_utc": None, "creation_utc": None})
        self.assertEqual(self.check(good_box(none_entry)), modops.QA_VARIANTS[3])

    def test_the_shared_type_table_and_a_result_without_the_key_are_unchanged(self):
        self.assertEqual(modops.tf_result_automated_check(started_result()), modops.QA_VARIANTS[3])
        self.assertIn("nxm_box", modops.TF_AUTOMATED_STARTED_OPTIONAL)
        self.assertNotIn("nxm_box", modops.TF_RESULT_TYPES)

    def test_an_acted_entry_must_satisfy_the_match_clauses_the_reader_can_see(self):
        e = good_entry
        log = e()["log"]
        bad = {
            "acted on a #32770 dialog": good_box(e(**{"class": "#32770"})), "acted on a lower-case qt class": good_box(e(**{"class": "qt662QWindowIcon"})),
            "acted on an owned window": good_box(e(owner_hwnd=5)),
            "acted on a line 2.001 s before the creation": good_box(e(log=dict(log, line_utc="2026-10-11T05:17:01.255Z"))),
            "acted on a line an hour before the creation": good_box(e(log=dict(log, line_utc="2026-10-11T04:00:00.000Z"))),
            "acted with an impossible date": good_box(e(log=dict(log, line_utc="2026-13-40T05:17:05.944Z"))),
        }
        for name, box in bad.items():
            with self.subTest(name):
                with self.assertRaises(modops.ModopsError):
                    self.check(box)
        self.assertEqual(self.check(good_box(e(log=dict(log, line_utc="2026-10-11T05:17:01.256Z")))), modops.QA_VARIANTS[3], "exactly the skew before the creation is inside")
        none = e(action="none", reason="class_not_qt", **{"class": "Other"}, owner_hwnd=7)
        self.assertEqual(self.check(good_box(none)), modops.QA_VARIANTS[3], "an entry nothing acted on may carry any class and owner: they are the reason it was refused")

    def test_every_stamp_that_is_set_is_a_real_date_and_a_line_needs_its_creation(self):
        """F-2c-1 (a): for EVERY entry, an acted one or not, each stamp that is set must parse, and a log line is judged against a creation that must then be there."""
        log = good_entry()["log"]
        none = lambda **edits: good_box(good_entry(action="none", reason="class_not_qt", log=dict(log, **edits)))
        for name, box in {"a line with an impossible date": none(line_utc="2026-13-40T05:17:05.944Z"), "a creation with an impossible date": none(creation_utc="2026-02-31T05:17:03.256Z"),
                          "a line without its creation": none(creation_utc=None), "a line with an impossible hour": none(line_utc="2026-10-11T25:17:05.944Z")}.items():
            with self.subTest(name):
                with self.assertRaises(modops.ModopsError) as caught:
                    self.check(box)
                self.assertEqual(caught.exception.code, "TRIALFEEDBACK_RESULT_INVALID")
        for name, box in {"both stamps real": none(), "a creation without a line": none(line_utc=None), "no stamp at all": none(line_utc=None, creation_utc=None),
                          "a line before the creation that nothing acted on": none(line_utc="2026-10-11T04:00:00.000Z")}.items():
            with self.subTest(name):
                self.assertEqual(self.check(box), modops.QA_VARIANTS[3])

    def test_the_handles_and_the_evaluations_are_bounded(self):
        e = good_entry
        top = (1 << 64) - 1
        self.assertEqual(self.check(good_box(e(hwnd=top))), modops.QA_VARIANTS[3])
        self.assertEqual(self.check(good_box(e(action="none", reason="class_not_qt", owner_hwnd=top))), modops.QA_VARIANTS[3])
        for name, box in {"hwnd over 64 bits": good_box(e(hwnd=top + 1)), "owner_hwnd over 64 bits": good_box(e(action="none", reason="class_not_qt", owner_hwnd=top + 1)),
                          "an action with zero evaluations": good_box(evaluations=0)}.items():
            with self.subTest(name):
                with self.assertRaises(modops.ModopsError):
                    self.check(box)
        self.assertEqual(self.check(good_box(e(action="none", reason="class_not_qt"), evaluations=0)), modops.QA_VARIANTS[3], "no action: zero evaluations is the empty record's own shape")

    def test_nxm_box_beside_a_startup_refusal_is_malformed(self):
        # MO2 was started and armed, so the record contradicts an owner-process refusal (R7 would be a clean DEFER); the refusal alone stays valid
        self.assertEqual(modops.tf_result_automated_check(started_result(startup_refusal="OWNER_PROCESS_RUNNING")), modops.QA_VARIANTS[3])
        for name, box in {"a resolved record": good_box(), "an unresolved record": good_box(good_entry(action="none", reason="class_not_qt"))}.items():
            with self.subTest(name):
                with self.assertRaises(modops.ModopsError) as caught:
                    modops.tf_result_automated_check(started_result(startup_refusal="OWNER_PROCESS_RUNNING", nxm_box=box))
                self.assertEqual(caught.exception.code, "TRIALFEEDBACK_RESULT_INVALID")

    def test_every_malformed_record_refuses(self):
        e = good_entry
        bad = {
            "not an object": [], "extra key": dict(good_box(), extra=1), "missing key": {"evaluations": 1, "entries": []},
            "evaluations bool": good_box(evaluations=True), "evaluations float": good_box(evaluations=1.0), "evaluations negative": good_box(evaluations=-1),
            "evaluations too many": good_box(evaluations=100001), "entries not a list": good_box(entries=()),
            "nine entries": good_box(*[e(hwnd=100 + n, action="none", reason="class_not_qt") for n in range(9)]),
            "action_count too big": good_box(action_count=2), "action_count lies": good_box(action_count=0),
            "action_count bool": good_box(action_count=True), "two actions": good_box(e(), e(hwnd=2), action_count=2),
            "duplicate hwnd": good_box(e(action="none", reason="class_not_qt"), e(action="none", reason="class_not_qt")),
            "entry extra key": good_box(dict(e(), extra=1)), "entry missing key": good_box({k: v for k, v in e().items() if k != "reason"}),
            "title is not Failed": good_box(e(title="failed")), "title padded": good_box(e(title="Failed ")), "empty class": good_box(e(**{"class": ""})),
            "hwnd zero": good_box(e(hwnd=0)), "hwnd bool": good_box(e(hwnd=True)), "hwnd float": good_box(e(hwnd=1.5)), "hwnd string": good_box(e(hwnd="1")),
            "pid zero": good_box(e(pid=0)), "pid too big": good_box(e(pid=1 << 32)), "owner negative": good_box(e(owner_hwnd=-1)),
            "seen nan": good_box(e(seen_at_s=float("nan"))), "seen inf": good_box(e(seen_at_s=float("inf"))), "seen negative": good_box(e(seen_at_s=-1)),
            "seen bool": good_box(e(seen_at_s=True)), "kind not dedicated": good_box(e(applicability={"root_kind": "qs2_clone", "nxmhandler_error": 2})),
            "kind unknown": good_box(e(applicability={"root_kind": "other", "nxmhandler_error": 2})),
            "applicability extra": good_box(e(applicability={"root_kind": "dedicated", "nxmhandler_error": 2, "x": 1})),
            "error not int": good_box(e(applicability={"root_kind": "dedicated", "nxmhandler_error": "2"})), "error bool": good_box(e(applicability={"root_kind": "dedicated", "nxmhandler_error": True})),
            "error negative": good_box(e(applicability={"root_kind": "dedicated", "nxmhandler_error": -1})),
            "action unknown": good_box(e(action="click"), action_count=0), "reason free text": good_box(e(action="none", reason="because"), action_count=0),
            "reason not str": good_box(e(action="none", reason=None), action_count=0), "reason pattern bad": good_box(e(action="none", reason="nxmhandler_error_x"), action_count=0),
            "log extra": good_box(e(log=dict(e()["log"], x=1))), "line_sha256 short": good_box(e(log=dict(e()["log"], line_sha256="ab"))),
            "line_sha256 upper": good_box(e(log=dict(e()["log"], line_sha256="A" * 64))), "line_utc local": good_box(e(log=dict(e()["log"], line_utc="2026-10-11 05:17:05"))),
            "creation_utc offset": good_box(e(log=dict(e()["log"], creation_utc="2026-10-11T05:17:03.256+08:00"))),
            "root_string empty": good_box(e(log=dict(e()["log"], root_string=""))), "root_string number": good_box(e(log=dict(e()["log"], root_string=5))),
            "acted without the file proven absent": good_box(e(applicability={"root_kind": "dedicated", "nxmhandler_error": None})),
            "acted without a log line": good_box(e(log={"root_string": None, "line_sha256": None, "line_utc": None, "creation_utc": None})),
            "acted with another reason": good_box(e(reason="class_not_qt")), "none that claims matched": good_box(e(action="none", reason="matched"), action_count=0),
            "none that claims grace_expired": good_box(e(action="none", reason="grace_expired"), action_count=0),
        }
        for name, box in bad.items():
            with self.subTest(name):
                with self.assertRaises(modops.ModopsError) as caught:
                    self.check(box)
                self.assertIn(caught.exception.code, ("TRIALFEEDBACK_RESULT_INVALID",), name)

    def test_the_reasons_and_bounds_are_the_producers(self):
        for reason in modops.QA_NXM_REASONS:
            action = "WM_CLOSE" if reason in ("matched", "grace_expired") else "none"
            self.assertTrue(modops.TF_RESULT_AUTOMATED_TYPES["nxm_box"](good_box(good_entry(action=action, reason=reason))), reason)
        for code in (3, 5, 32, 2):
            none = good_entry(action="none", reason=f"nxmhandler_error_{code}", applicability={"root_kind": "dedicated", "nxmhandler_error": code})
            self.assertTrue(modops.TF_RESULT_AUTOMATED_TYPES["nxm_box"](good_box(none)))
        eight = [good_entry(hwnd=100 + n, action="none", reason="class_not_qt") for n in range(8)]
        self.assertTrue(modops.TF_RESULT_AUTOMATED_TYPES["nxm_box"](good_box(*eight)))

    def test_what_counts_as_unresolved(self):
        none = good_entry(action="none", reason="class_not_qt")
        cases = [
            ({"lifecycle_errors": [], "nxm_box": good_box()}, False), ({"lifecycle_errors": []}, False),
            ({"lifecycle_errors": [], "nxm_box": good_box(none)}, True), ({"lifecycle_errors": [], "nxm_box": good_box(good_entry(reason="grace_expired"))}, True),
            ({"lifecycle_errors": [], "nxm_box": good_box(good_entry(reason="cleanup_pending"))}, True),
            ({"lifecycle_errors": ["startup : NXM_BOX_UNRESOLVED: the deadline passed"]}, True), ({"lifecycle_errors": ["NXM_BOX_UNRESOLVED: x"]}, True),
            ({"lifecycle_errors": ["observation : NXM_BOX_UNRESOLVED"]}, True),
            ({"lifecycle_errors": ["startup : NXM-1 does not apply (nxmhandler_present)"]}, False), ({"lifecycle_errors": ["cleanup: NXM_BOX_UNRESOLVED"]}, False),
            ({"lifecycle_errors": ["startup : xNXM_BOX_UNRESOLVED"]}, False),
        ]
        for result, want in cases:
            self.assertIs(modops.qa_nxm_unresolved(result), want, result)


def ps_function(text, name):
    match = re.search(r"^function " + re.escape(name) + r"\b.*?\n(?=^function |^\$script:|^if \(|^# )", text, re.S | re.M)
    assert match, name
    return match.group(0)


class TextPinTests(unittest.TestCase):
    """The pins that tie the library's literals to the plan and to tools/modops.py, and keep the untouched code untouched."""

    @classmethod
    def setUpClass(cls):
        cls.raw = LIBRARY.read_bytes()
        cls.text = cls.raw.decode("utf-8-sig")

    @staticmethod
    def sha(text):
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def test_the_owned_game_close_is_byte_for_byte_the_base(self):
        # SkyrimQa.ps1 at ae4ae20d: the region of Stop-QaGame up to the MO2 cleanup, the PowerShell function it calls and the C# method behind it
        region = self.text[self.text.index("function Stop-QaGame"):self.text.index("  # Startup failures may have no game object")]
        self.assertEqual(self.sha(region), "6383e2ed7fc8b64986432e367ca8e2d1befaead3acce99962e0b6cb5355f2e91")
        self.assertIn("if ($script:QaOwnedMode) { $sent = Close-QaOwnedMainWindow $Process 'owned game' }", region)
        function = self.text[self.text.index("function Close-QaOwnedMainWindow"):self.text.index("# The one SkyrimSE process that is a member of the owned job")]
        self.assertEqual(self.sha(function), "ecb21b910ecba9c1630377ff8f5cf0cc44b940782c775b86586ce831ec010129")
        method = self.text[self.text.index("public static bool CloseOwnedMainWindow"):self.text.index("'@\n  }\n}\n# $null when ALL THREE")]
        self.assertEqual(self.sha(method), "9d4c6006da2596c59471ab2eb4daf4156fab5079f6ea936119abad0fd793bb53")
        self.assertEqual(len(re.findall(r"Close-QaOwnedMainWindow \$", self.text)), 1, "the old helper has exactly one caller left: the game")

    def test_the_mo2_call_site_uses_the_mo2_only_helper_and_the_waits_are_the_pinned_ones(self):
        stop = self.text[self.text.index("function Stop-QaGame"):self.text.index("# Re-hashes every file under the formal save roots")]
        self.assertIn("$mo2Closed = Close-QaOwnedMo2Window $script:QaMo2Process", stop)
        self.assertIn("if ($mo2FailedVisible -or -not $script:QaMo2Process.WaitForExit(60000)) {", stop, "the immediate kill reuses the existing post-wait branch")
        self.assertEqual((stop.count("WaitForExit(10000)"), stop.count("WaitForExit(60000)")), (4, 1))
        self.assertEqual(stop.count(".Kill()"), 4)
        self.assertEqual(stop.count('if ($script:QaOwnedMode) { $script:QaCleanupErrors += "MO2 killed (window: $script:QaMo2Observed)" }'), 2, "both MO2 kills are recorded, in owned mode only")
        self.assertEqual(stop.count("MO2 killed"), 2)

    def test_the_new_mo2_cleanup_code_adds_no_wait_sleep_or_polling(self):
        helper = ps_function(self.text, "Close-QaOwnedMo2Window") + ps_function(self.text, "Send-QaNxmClose") + ps_function(self.text, "Get-QaNxmSample")
        native = (self.text[self.text.index("public static Snap Take("):self.text.index("// Posts exactly one WM_CLOSE")]
                  + self.text[self.text.index("public static void PostClose"):self.text.index("'@\n  }\n}\n# -1 when")])  # F-2c-1 b: the sampling seam and the native Take as well
        self.assertIn("Take(", helper)
        self.assertIn("EnumWindows", native)
        for piece in (helper, native):
            for word in ("Sleep", "WaitFor", "Wait-", " -Wait", "Start-Job", "Register-", "Timer", "DoEvents", "Threading"):
                self.assertNotIn(word, piece, word)

    def test_the_kind_is_never_inferred_and_the_real_instance_has_no_other_source(self):
        start = ps_function(self.text, "Start-QaGame")
        self.assertNotIn("$NxmRootKind =", start.replace("[string]$NxmRootKind = ''", ""), "the parameter is never assigned")
        self.assertNotIn("$env:", start)
        self.assertNotIn("Get-ModOpsSetting", start)
        section = self.text[self.text.index("# ---- Rule NXM-1"):self.text.index("# Starts a configured MO2 executable")]
        for forbidden in ("Get-ModOpsSetting", "MODOPS_", "$env:", "ModOpsSettings", "$script:Mo2Root", "Get-QaMo2Root", "local_setting", "DEFAULT_MO2"):
            self.assertNotIn(forbidden, section, forbidden)
        self.assertNotIn("QaNxmKind =", section.replace("$script:QaNxmKind = ''", ""), "nothing in the rule assigns a kind: only Start-QaGame's own parameter sets it")

    def test_the_reasons_are_the_closed_list_of_the_reader(self):
        listed = re.search(r"\$script:QaNxmReasons = @\((.*?)\)\n", self.text, re.S)[1]
        self.assertEqual(re.findall(r"'([a-z_0-9]+)'", listed), list(modops.QA_NXM_REASONS))
        section = self.text[self.text.index("# ---- Rule NXM-1"):self.text.index("# Starts a configured MO2 executable")]
        used = set(re.findall(r"reason = '([a-z_0-9]+)'", section)) | set(re.findall(r"\$why = '([a-z_0-9]+)'", section))
        self.assertLessEqual(used, set(modops.QA_NXM_REASONS), "every reason the producer writes is in the reader's list, without exemption")
        self.assertNotIn("applicability_error", section)
        self.assertEqual(section.count("::Take("), 1, "the rule samples the job through one seam, Get-QaNxmSample")
        skew = re.search(r"\$script:QaNxmSkewSeconds = ([0-9.]+)", section)[1]
        self.assertEqual(float(skew), modops.QA_NXM_SKEW_SECONDS, "the reader's skew is the library's")
        self.assertEqual(set(re.findall(r"throw new System.InvalidOperationException\(\"([a-z_]+):", self.text)) - set(modops.QA_NXM_REASONS), set())

    def test_the_automated_launch_arms_the_rule_and_records_it_after_the_stop(self):
        launch = (ROOT / "scripts" / "runtime" / "Invoke-QaLaunch.ps1").read_text("utf-8-sig")
        self.assertEqual(launch.count("-NxmRootKind"), 1)
        self.assertIn("-NxmRootKind 'dedicated' -NxmRootId ([string[]]@($auto.doc.dedicated.root_id)) -NxmRealInstance ([string]$auto.doc.dedicated.real_instance)", launch)
        self.assertEqual(launch.count("$game = Start-QaGame -ProfileName $ProfileName -LaunchRecord $launchRecord\n"), 1, "the legacy launch gets no kind")
        call, record, stop = launch.index("$launched = Start-QaGame"), launch.index("$result.nxm_box = $script:QaNxmBox"), launch.index("$result.remaining = @(Stop-QaGame $game)")
        self.assertLess(launch.index("if (Test-QaAutoDedicated $auto $false)"), call)
        self.assertLess(stop, record)
        self.assertEqual(launch.count("nxm_box"), 2, "the key list and the one assignment: nowhere else in the producer")

    def test_the_library_keeps_its_bom_lf_and_no_invoke_expression(self):
        self.assertEqual(self.raw[:3], b"\xef\xbb\xbf")
        self.assertNotIn(b"\r", self.raw)
        self.assertIsNone(re.search(r"(?i)Invoke-Expression|\biex\b", self.text))
        for rel in ("scripts/runtime/Invoke-QaLaunch.ps1", "scripts/runtime/Invoke-Mo2Tool.ps1"):
            data = (ROOT / rel).read_bytes()
            self.assertEqual(data[:3], b"\xef\xbb\xbf", rel)
            self.assertNotIn(b"\r", data, rel)
        done = subprocess.run([str(PS), "-NoProfile", "-NonInteractive", "-Command",
                               "$e = $null; $t = $null; [void][Management.Automation.Language.Parser]::ParseFile('" + str(LIBRARY).replace("'", "''") + "', [ref]$t, [ref]$e); @($e).Count"],
                              capture_output=True, text=True, errors="replace", timeout=120)
        self.assertEqual(done.stdout.strip(), "0", done.stdout + done.stderr)


@unittest.skipUnless(os.name == "nt", "Windows PowerShell")
class RnxRowTests(unittest.TestCase):
    """The closed row of the autopilot: RUNTIME_ROWS holds RNX, its code is a runtime code and a summary code, and the launcher mirrors it."""

    def test_the_row_and_its_code(self):
        ap = modops.toolkit_sibling("autopilot")
        self.assertEqual(ap.RUNTIME_ROWS["RNX"], ("HARD_STOP", "RUNTIME_MO2_STARTUP_DIALOG", 1))
        self.assertIn("RUNTIME_MO2_STARTUP_DIALOG", ap.RUNTIME_CODES)
        self.assertIn("RUNTIME_MO2_STARTUP_DIALOG", ap.SUMMARY_CODES)
        self.assertNotIn("RUNTIME_MO2_STARTUP_DIALOG", ap.RUNTIME_DEFER_CODES)
        self.assertNotIn("RNX", {row for row in ap.RUNTIME_ROWS if ap.runtime_row(row)["clean"]})
        self.assertEqual(list(ap.RUNTIME_ROWS).index("RNX"), list(ap.RUNTIME_ROWS).index("R5b") + 1)
        self.assertLess(list(ap.RUNTIME_ROWS).index("RNX"), list(ap.RUNTIME_ROWS).index("R7"))
        launcher = (ROOT / "tools" / "Launcher" / "AutopilotRun.cs").read_text("utf-8")
        self.assertIn('"RUNTIME_MO2_STARTUP_DIALOG"', launcher)
        stop = ap.runtime_stop("RNX")
        self.assertEqual((stop.terminal, stop.code, stop.exit_code), ("HARD_STOP", "RUNTIME_MO2_STARTUP_DIALOG", 1))


if __name__ == "__main__":
    unittest.main()
