# Dot-source library for Skyrim runtime QA sessions launched through MO2.
# Proven on 2026-09-25 (private-evidence/project-final/evidence/claude-oar-canary-01 and claude-t2t3-01).
# Machine paths come from environment variables or config/local-settings.json (see Get-ModOpsSetting).
Add-Type -AssemblyName System.Drawing, System.Windows.Forms

$script:ModOpsSettingsFile = if ($env:MODOPS_LOCAL_SETTINGS) { $env:MODOPS_LOCAL_SETTINGS } else { Join-Path $PSScriptRoot '..\..\config\local-settings.json' }
# The settings file must be a JSON object of strings, the same rule tools/modops.py applies: a file only one side accepts
# would let a launch start that the mandatory Python postflight then refuses (review 2026-09-28). Checked once, here.
$script:ModOpsSettings = @{}
if (Test-Path -LiteralPath $script:ModOpsSettingsFile -PathType Leaf) {
  # UTF-8 only, with or without BOM, as Python reads it: ReadAllText would also take UTF-16 (review 2026-09-28)
  $bytes = [IO.File]::ReadAllBytes($script:ModOpsSettingsFile)
  $skip = if ($bytes.Length -ge 3 -and $bytes[0] -eq 0xEF -and $bytes[1] -eq 0xBB -and $bytes[2] -eq 0xBF) { 3 } else { 0 }
  if ($bytes -contains 0) { throw "$script:ModOpsSettingsFile must be UTF-8 (it holds NUL bytes, as UTF-16 does)" }
  $text = (New-Object System.Text.UTF8Encoding($false, $true)).GetString($bytes, $skip, $bytes.Length - $skip)
  $parsed = $text | ConvertFrom-Json
  if ($parsed -isnot [pscustomobject]) { throw "$script:ModOpsSettingsFile must be a JSON object of strings" }
  foreach ($property in $parsed.PSObject.Properties) {
    if ($property.Value -isnot [string]) { throw "$script:ModOpsSettingsFile must be a JSON object of strings ($($property.Name))" }
    $script:ModOpsSettings[$property.Name] = $property.Value
  }
}
# A machine path: the environment variable, else the key in config/local-settings.json (untracked; see
# local-settings.example.json), else $null.
function Get-ModOpsSetting([string]$Name, [string]$Key) {
  $value = [Environment]::GetEnvironmentVariable($Name)
  if ($value) { return $value }
  if ($script:ModOpsSettings[$Key]) { return $script:ModOpsSettings[$Key] }
  return $null
}
$script:Mo2Root = Get-ModOpsSetting 'MODOPS_MO2_ROOT' 'mo2_root'
# The MO2 root for a function that needs it; loading this library without one stays possible (tests, other helpers).
function Get-QaMo2Root {
  if (-not $script:Mo2Root) { throw "MO2 root not set: MODOPS_MO2_ROOT or mo2_root in $script:ModOpsSettingsFile" }
  $script:Mo2Root
}
$script:ScanCodes = @{ W = 0x11; A = 0x1E; S = 0x1F; D = 0x20; E = 0x12; R = 0x13; Enter = 0x1C; Esc = 0x01; Tab = 0x0F; Space = 0x39; F5 = 0x3F; F9 = 0x43; Tilde = 0x29; Up = 0xC8; Down = 0xD0 }

if (-not ('ModOps.SkyrimQaNative' -as [type])) {
  Add-Type -Namespace ModOps -Name SkyrimQaNative -MemberDefinition @'
[StructLayout(LayoutKind.Sequential)] public struct KEYBDINPUT { public ushort wVk; public ushort wScan; public uint dwFlags; public uint time; public System.IntPtr dwExtraInfo; }
[StructLayout(LayoutKind.Sequential)] public struct MOUSEINPUT { public int dx; public int dy; public uint mouseData; public uint dwFlags; public uint time; public System.IntPtr dwExtraInfo; }
[StructLayout(LayoutKind.Explicit)] public struct INPUT { [FieldOffset(0)] public uint type; [FieldOffset(8)] public MOUSEINPUT mi; [FieldOffset(8)] public KEYBDINPUT ki; }
[DllImport("user32.dll", SetLastError = true)] public static extern uint SendInput(uint n, INPUT[] inputs, int size);
[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
[DllImport("user32.dll")] public static extern bool SetForegroundWindow(System.IntPtr h);
[DllImport("user32.dll")] public static extern bool ShowWindow(System.IntPtr h, int cmd);
[DllImport("user32.dll")] public static extern System.IntPtr GetForegroundWindow();
[DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte scan, uint flags, System.UIntPtr extra);
public static uint ScanKey(ushort scan, bool up) {
  // DirectInput codes above 0x7F are extended keys: send the base scan code with KEYEVENTF_EXTENDEDKEY.
  bool extended = scan > 0x7F;
  INPUT[] i = new INPUT[1]; i[0].type = 1; i[0].ki.wScan = (ushort)(extended ? scan - 0x80 : scan);
  i[0].ki.dwFlags = 0x0008u | (up ? 0x0002u : 0u) | (extended ? 0x0001u : 0u);
  return SendInput(1, i, Marshal.SizeOf(typeof(INPUT)));
}
public static uint MouseMove(int dx, int dy) {
  INPUT[] i = new INPUT[1]; i[0].type = 0; i[0].mi.dx = dx; i[0].mi.dy = dy; i[0].mi.dwFlags = 0x0001u;
  return SendInput(1, i, Marshal.SizeOf(typeof(INPUT)));
}
'@
}
if (-not ('ModOps.SkyrimQaWindows' -as [type])) {
  Add-Type -Namespace ModOps -Name SkyrimQaWindows -MemberDefinition @'
public delegate bool EnumProc(System.IntPtr h, System.IntPtr l);
[DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, System.IntPtr l);
[DllImport("user32.dll")] public static extern bool EnumChildWindows(System.IntPtr parent, EnumProc cb, System.IntPtr l);
[DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(System.IntPtr h, out uint pid);
[DllImport("user32.dll")] public static extern bool IsWindowVisible(System.IntPtr h);
[DllImport("user32.dll")] public static extern System.IntPtr GetForegroundWindow();
[DllImport("user32.dll")] public static extern bool GetWindowRect(System.IntPtr h, out RECT r);
[StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left; public int Top; public int Right; public int Bottom; }
[DllImport("user32.dll")] public static extern bool PrintWindow(System.IntPtr h, System.IntPtr dc, uint flags);
public static bool WindowDimensions(System.IntPtr h, uint expectedPid, out int w, out int height) {
  uint pid; GetWindowThreadProcessId(h, out pid); RECT r;
  w = 0; height = 0;
  if (!IsWindowVisible(h) || pid != expectedPid || !GetWindowRect(h, out r) || r.Right <= r.Left || r.Bottom <= r.Top) return false;
  w = r.Right - r.Left; height = r.Bottom - r.Top; return true;
}
public static bool CaptureWindow(System.IntPtr h, uint expectedPid, System.IntPtr dst, int w, int height) {
  int actualW, actualH; if (!WindowDimensions(h, expectedPid, out actualW, out actualH) || actualW != w || actualH != height) return false;
  return PrintWindow(h, dst, 2) && WindowDimensions(h, expectedPid, out actualW, out actualH) && actualW == w && actualH == height;
}
[DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(System.IntPtr h, System.Text.StringBuilder s, int n);
[DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetClassName(System.IntPtr h, System.Text.StringBuilder s, int n);
[DllImport("user32.dll")] public static extern System.IntPtr SendMessage(System.IntPtr h, uint msg, System.IntPtr w, System.IntPtr l);
public static string Text(System.IntPtr h) { var b = new System.Text.StringBuilder(1024); GetWindowText(h, b, 1024); return b.ToString(); }
public static string Class(System.IntPtr h) { var b = new System.Text.StringBuilder(256); GetClassName(h, b, 256); return b.ToString(); }
// Visible standard dialogs (#32770) owned by a process: "title|text" per dialog.
public static System.Collections.Generic.List<string> Dialogs(uint pid) {
  var found = new System.Collections.Generic.List<string>();
  EnumWindows((h, l) => {
    uint p; GetWindowThreadProcessId(h, out p);
    if (p == pid && IsWindowVisible(h) && Class(h) == "#32770") {
      var body = new System.Text.StringBuilder();
      EnumChildWindows(h, (c, l2) => { if (Class(c) == "Static") body.Append(Text(c)).Append(' '); return true; }, System.IntPtr.Zero);
      found.Add(Text(h) + "|" + body.ToString().Trim());
    }
    return true;
  }, System.IntPtr.Zero);
  return found;
}
// Presses the default button of each visible dialog owned by pid (WM_COMMAND IDOK).
public static int DismissDialogs(uint pid) {
  int n = 0;
  EnumWindows((h, l) => {
    uint p; GetWindowThreadProcessId(h, out p);
    if (p == pid && IsWindowVisible(h) && Class(h) == "#32770") { SendMessage(h, 0x0111, (System.IntPtr)1, System.IntPtr.Zero); n++; }
    return true;
  }, System.IntPtr.Zero);
  return n;
}
'@
}

# Error dialogs (for example CommonLib "failed to open address library file") shown by the game process.
function Get-QaDialogs($Process) { @([ModOps.SkyrimQaWindows]::Dialogs([uint32]$Process.Id)) }
function Close-QaDialogs($Process) {
  if ($script:QaOwnedMode) { Assert-QaOwnedControl $Process 'game' }  # owned mode: membership and lifetime proven before any window message
  [ModOps.SkyrimQaWindows]::DismissDialogs([uint32]$Process.Id)
}

# Screen capture must use physical pixels: a DPI-unaware process copies only the top-left logical area of a scaled screen.
[void][ModOps.SkyrimQaNative]::SetProcessDPIAware()

function Save-QaScreen([string]$Path, $Process, [IntPtr]$Window, [int]$Width = 1280) {
  $Process.Refresh()
  $owner = [uint32]0
  [void][ModOps.SkyrimQaWindows]::GetWindowThreadProcessId($Window, [ref]$owner)
  if ($Process.HasExited -or $Window -eq [IntPtr]::Zero -or $owner -ne [uint32]$Process.Id -or [ModOps.SkyrimQaWindows]::GetForegroundWindow() -ne $Window) { throw 'TARGET_UNAVAILABLE: screenshot target is not the focused launched process window' }
  $pixelWidth = 0; $pixelHeight = 0
  if (-not [ModOps.SkyrimQaWindows]::WindowDimensions($Window, [uint32]$Process.Id, [ref]$pixelWidth, [ref]$pixelHeight)) { throw 'TARGET_UNAVAILABLE: bound window dimensions are unavailable' }
  $bmp = $null; $g = $null; $small = $null; $dc = [IntPtr]::Zero
  $temporary = "$Path.tmp-$PID"
  try {
    $bmp = [System.Drawing.Bitmap]::new($pixelWidth, $pixelHeight, [System.Drawing.Imaging.PixelFormat]::Format32bppRgb)
    $g = [System.Drawing.Graphics]::FromImage($bmp); $dc = $g.GetHdc()
    try {
      if (-not [ModOps.SkyrimQaWindows]::CaptureWindow($Window, [uint32]$Process.Id, $dc, $pixelWidth, $pixelHeight)) { throw 'TARGET_CAPTURE_FAILED: PrintWindow failed or target changed' }
    } finally { if ($dc -ne [IntPtr]::Zero) { $g.ReleaseHdc($dc); $dc = [IntPtr]::Zero } }
    $Process.Refresh()
    [void][ModOps.SkyrimQaWindows]::GetWindowThreadProcessId($Window, [ref]$owner)
    $actualW = 0; $actualH = 0
    if ($Process.HasExited -or $owner -ne [uint32]$Process.Id -or [ModOps.SkyrimQaWindows]::GetForegroundWindow() -ne $Window -or
        -not [ModOps.SkyrimQaWindows]::WindowDimensions($Window, [uint32]$Process.Id, [ref]$actualW, [ref]$actualH) -or
        $actualW -ne $pixelWidth -or $actualH -ne $pixelHeight) { throw 'TARGET_LOST: launched process/window/focus changed during screenshot' }
    $first = $bmp.GetPixel(0, 0).ToArgb(); $uniform = $true
    for ($y = 0; $y -lt $bmp.Height -and $uniform; $y += [Math]::Max(1, [int]($bmp.Height / 32))) {
      for ($x = 0; $x -lt $bmp.Width; $x += [Math]::Max(1, [int]($bmp.Width / 32))) {
        if ($bmp.GetPixel($x, $y).ToArgb() -ne $first) { $uniform = $false; break }
      }
    }
    if ($uniform) { throw 'TARGET_CAPTURE_NOT_READY: renderer returned a uniform frame' }
    $small = New-Object System.Drawing.Bitmap $bmp, (New-Object System.Drawing.Size $Width, ([int]($Width * $bmp.Height / $bmp.Width)))
    $small.Save($temporary, [System.Drawing.Imaging.ImageFormat]::Png)
  } finally {
    try { if ($small) { $small.Dispose() } }
    finally {
      try { if ($g) { try { if ($dc -ne [IntPtr]::Zero) { $g.ReleaseHdc($dc) } } finally { $g.Dispose() } } }
      finally { if ($bmp) { $bmp.Dispose() } }
    }
  }
  Move-Item -LiteralPath $temporary -Destination $Path -Force
  $Path
}

# Public capture entry: only the capture child belongs to the bounded job, never the observed game.
function Save-QaScreenBounded([string]$Path, $Process, [IntPtr]$Window) {
  if ($script:QaOwnedMode) { Assert-QaOwnedControl $Process 'game' }
  $Process.Refresh()
  $creation = [int64]$Process.StartTime.ToFileTimeUtc()
  $temporary = Join-Path (Split-Path -Parent $Path) ('.capture-' + [guid]::NewGuid().ToString('N') + '.tmp')
  $worker = Join-Path $PSScriptRoot 'Capture-QaWindow.ps1'
  $powershell = Join-Path $PSHOME 'powershell.exe'
  $arguments = @('-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',$worker,
    '-TargetPid',[string]$Process.Id,'-CreationFiletime',[string]$creation,
    '-WindowHex',$Window.ToInt64().ToString('X'),'-OutputPath',$temporary)
  . (Join-Path $PSScriptRoot '..\development\Bounded-Native.ps1')
  try {
    $child = Invoke-BoundedNative -FilePath $powershell -ArgumentList $arguments -TimeoutSeconds 8 -MaxOutputBytes 65536
    $detail = if (Test-Path -LiteralPath ($temporary + '.error')) { [IO.File]::ReadAllText($temporary + '.error') } else { $null }
    $receipt = [ordered]@{argv=$arguments;result=$child;worker_error=$detail;pid=$Process.Id;creation_filetime=$creation.ToString();window=$Window.ToInt64().ToString()}
    [IO.File]::WriteAllText(($Path + '.capture.json'),($receipt|ConvertTo-Json -Depth 8),[Text.UTF8Encoding]::new($false))
    if (-not $child.ProcessTreeClean -or -not $child.RootProcessExited) { throw 'TARGET_CAPTURE_FAILED: capture child cleanup not verified' }
    if ($child.Reason -notin @('PASS','NONZERO_EXIT')) { throw ('TARGET_CAPTURE_FAILED: bounded runner ' + $child.Reason) }
    if ($child.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $temporary -PathType Leaf)) {
      if ($detail -and $child.Reason -eq 'NONZERO_EXIT') { throw $detail }
      throw ('TARGET_CAPTURE_FAILED: bounded capture result ' + $child.Reason + '/' + $child.ExitCode)
    }
    if ($child.Reason -ne 'PASS') { throw ('TARGET_CAPTURE_FAILED: success requires bounded runner PASS, got ' + $child.Reason) }
    $image = New-Object System.Drawing.Bitmap $temporary
    try { if ($image.Width -le 0 -or $image.Height -le 0) { throw 'TARGET_CAPTURE_FAILED: invalid worker image' } }
    finally { $image.Dispose() }
    $Process.Refresh()
    if ($Process.HasExited -or $Process.StartTime.ToFileTimeUtc() -ne $creation -or
        [IntPtr]$Process.MainWindowHandle -ne $Window -or -not (Test-QaGameFocused $Process $Window)) { throw 'TARGET_LOST: launch-bound target changed before capture publication' }
    Move-Item -LiteralPath $temporary -Destination $Path -Force
    return $Path
  } finally {
    if (Test-Path -LiteralPath $temporary) { Remove-Item -LiteralPath $temporary -Force }
    if (Test-Path -LiteralPath ($temporary + '.error')) { Remove-Item -LiteralPath ($temporary + '.error') -Force }
  }
}

# Mean absolute per-channel difference (0-255) sampled on an 8-pixel grid. Idle noise is about 1; walking a few metres is 40+.
function Get-QaImageDifference([string]$A, [string]$B) {
  $x = New-Object System.Drawing.Bitmap $A; $y = New-Object System.Drawing.Bitmap $B
  $sum = 0.0; $n = 0
  for ($j = 0; $j -lt $x.Height; $j += 8) {
    for ($i = 0; $i -lt $x.Width; $i += 8) {
      $p = $x.GetPixel($i, $j); $q = $y.GetPixel($i, $j)
      $sum += [math]::Abs($p.R - $q.R) + [math]::Abs($p.G - $q.G) + [math]::Abs($p.B - $q.B); $n += 3
    }
  }
  $x.Dispose(); $y.Dispose()
  [math]::Round($sum / $n, 2)
}

# A process started in the background cannot take the foreground; an Alt tap lifts that restriction.
function Set-QaForeground($Process) {
  if ($script:QaOwnedMode) { Assert-QaOwnedControl $Process 'game' }  # never focus or send input to an unproven or foreign process
  $Process.Refresh()
  $h = $Process.MainWindowHandle
  $owner = [uint32]0
  if ($Process.HasExited -or $h -eq [IntPtr]::Zero -or -not [ModOps.SkyrimQaWindows]::IsWindowVisible($h)) { return $false }
  [void][ModOps.SkyrimQaWindows]::GetWindowThreadProcessId($h, [ref]$owner)
  if ($owner -ne [uint32]$Process.Id) { return $false }
  [ModOps.SkyrimQaNative]::keybd_event(0x12, 0, 0, [UIntPtr]::Zero)
  [ModOps.SkyrimQaNative]::keybd_event(0x12, 0, 2, [UIntPtr]::Zero)
  [void][ModOps.SkyrimQaNative]::ShowWindow($h, 9)
  [void][ModOps.SkyrimQaNative]::SetForegroundWindow($h)
  Start-Sleep -Milliseconds 400
  $Process.Refresh()
  $owner = [uint32]0
  [void][ModOps.SkyrimQaWindows]::GetWindowThreadProcessId($h, [ref]$owner)
  -not $Process.HasExited -and $owner -eq [uint32]$Process.Id -and [ModOps.SkyrimQaNative]::GetForegroundWindow() -eq $h
}

# Skyrim reads the keyboard through DirectInput, which ignores virtual-key input; send hardware scan codes.
# Input is only ever sent to the game: if another window is in front (the owner may be using the desktop), stop.
function Test-QaGameFocused($Process = $script:QaTargetProcess, [IntPtr]$Window = [IntPtr]::Zero) {
  if (-not $Process) { return $false }
  if ($script:QaOwnedMode -and (Get-QaOwnedProcessState $Process) -ne 'OWNED') { return $false }  # input is gated by ownership too
  $Process.Refresh()
  if ($Window -eq [IntPtr]::Zero) { $Window = [IntPtr]$Process.MainWindowHandle }
  $owner = [uint32]0
  [void][ModOps.SkyrimQaWindows]::GetWindowThreadProcessId($Window, [ref]$owner)
  -not $Process.HasExited -and $owner -eq [uint32]$Process.Id -and [ModOps.SkyrimQaWindows]::GetForegroundWindow() -eq $Window
}
if (-not ('ModOps.SkyrimQaIdle' -as [type])) {
  Add-Type -Namespace ModOps -Name SkyrimQaIdle -MemberDefinition @'
[StructLayout(LayoutKind.Sequential)] public struct LASTINPUTINFO { public uint cbSize; public uint dwTime; }
[DllImport("user32.dll")] public static extern bool GetLastInputInfo(ref LASTINPUTINFO info);
public static double Seconds() {
  LASTINPUTINFO i = new LASTINPUTINFO(); i.cbSize = (uint)Marshal.SizeOf(typeof(LASTINPUTINFO));
  if (!GetLastInputInfo(ref i)) { return 0; }
  return unchecked((uint)System.Environment.TickCount - i.dwTime) / 1000.0;
}
'@
}
# True when the profile keeps its own saves (settings.ini [General] LocalSaves=true). Without it the QA character loads and
# saves in the global Saves folder, where formal saves live (review 2026-09-28).
function Test-QaLocalSaves([string]$ProfileDir) {
  $ini = Join-Path $ProfileDir 'settings.ini'
  if (-not (Test-Path -LiteralPath $ini -PathType Leaf)) { return $false }
  # Every LocalSaves entry under [General] counts: MO2 reads the last one, so a later 'LocalSaves = false' next to an earlier
  # true must not pass (review 2026-09-28).
  $section = ''; $values = @()
  foreach ($line in [IO.File]::ReadAllLines($ini)) {
    $t = $line.Trim()
    if ($t -match '^\[(.+)\]$') { $section = $Matches[1].Trim(); continue }
    $eq = $t.IndexOf('=')
    if ($section -eq 'General' -and $eq -gt 0 -and $t.Substring(0, $eq).Trim() -eq 'LocalSaves') { $values += $t.Substring($eq + 1).Trim() }
  }
  return ($values.Count -gt 0 -and @($values | Where-Object { $_ -ne 'true' }).Count -eq 0)
}

# Seconds since the owner last used keyboard or mouse, read like qa_pilot's idle gate; 0 (present) when it cannot be read.
function Get-QaOwnerIdleSeconds { [ModOps.SkyrimQaIdle]::Seconds() }
function Assert-QaGameFocused { if (-not (Test-QaGameFocused)) { throw 'FOCUS_LOST: Skyrim is not the foreground window; no input sent' } }
function Send-QaKey([string]$Name, [int]$HoldMs = 80) {
  Assert-QaGameFocused
  if (-not $script:ScanCodes.ContainsKey($Name)) { throw "unknown key $Name" }
  $sc = [uint16]$script:ScanCodes[$Name]
  [void][ModOps.SkyrimQaNative]::ScanKey($sc, $false)
  Start-Sleep -Milliseconds $HoldMs
  [void][ModOps.SkyrimQaNative]::ScanKey($sc, $true)
}

# Relative mouse movement (camera turn). Absolute positioning does not move Skyrim's DirectInput cursor.
function Send-QaMouseMove([int]$Dx, [int]$Dy, [int]$Steps = 10) {
  Assert-QaGameFocused
  for ($k = 0; $k -lt $Steps; $k++) { [void][ModOps.SkyrimQaNative]::MouseMove([int]($Dx / $Steps), [int]($Dy / $Steps)); Start-Sleep -Milliseconds 15 }
}

# ---- Owned orchestration mode (opt-in, internal) ----------------------------------------------------------------------------
# tools/trial_qa_native.py creates one fixed named Job Object (CREATE_NEW, kill-on-close, no breakaway), starts
# Invoke-QaLaunch.ps1 inside it and passes MODOPS_TRIAL_QA_JOB, MODOPS_TRIAL_QA_JOB_VERSION and MODOPS_TRIAL_QA_SESSION.
# The producer root is also in an unnamed inner job that allows breakaway; programs MO2 starts with CREATE_BREAKAWAY_FROM_JOB stay in the named job.
# Unless ALL THREE are present and exact, nothing below runs and every function in this file behaves as it always did
# ($script:QaOwnedMode stays $null). The job name is coordination and membership evidence, not authentication: while the
# orchestrator's owning handle exists it excludes other owners of this new path, but it does not exclude a legacy or manual
# launcher, and nothing here claims the name outlives the asynchronous cleanup that follows the last handle close. A new session
# still relies on the existing already-running refusals below; no earlier intent is replayed.
# The only native access is one lazily declared type. Its job calls open the named job with JOB_OBJECT_QUERY only (no assign
# or terminate right), test one process handle and close the job handle inside the same call: this process never holds a job
# handle while it runs, so it cannot keep the job alive after the orchestrator dies.
# Owned processes are retained only after their own handle is proven to be in the job; their PID and creation time are kept,
# and each control or cleanup action re-proves both. A process outside the job is never retained, focused, sent input or
# stopped here; its name may only cause a refusal.
$script:QaOwnedMode = $null
$script:QaOwnedJobName = 'Global\SkyrimModOps-TrialQaObservation-v1'
$script:QaOwnedContractVersion = '1'
$script:QaOwnedIdentities = @{}
function Initialize-QaOwnedJobNative {
  if (-not ('ModOps.SkyrimQaOwnedJob' -as [type])) {
    Add-Type -Namespace ModOps -Name SkyrimQaOwnedJob -MemberDefinition @'
[DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
private static extern System.IntPtr OpenJobObjectW(uint access, bool inherit, string name);
[DllImport("kernel32.dll", SetLastError = true)]
private static extern bool IsProcessInJob(System.IntPtr process, System.IntPtr job, out bool result);
[DllImport("kernel32.dll", SetLastError = true)]
private static extern bool GetProcessTimes(System.IntPtr process, out long creation, out long exit, out long kernel, out long user);
[DllImport("kernel32.dll", SetLastError = true)]
private static extern bool CloseHandle(System.IntPtr handle);
[DllImport("kernel32.dll")]
private static extern System.IntPtr GetCurrentProcess();
[DllImport("kernel32.dll", SetLastError = true)]
private static extern uint GetProcessId(System.IntPtr process);
[DllImport("kernel32.dll", SetLastError = true)]
private static extern uint WaitForSingleObject(System.IntPtr handle, uint milliseconds);
[DllImport("user32.dll")]
private static extern bool IsWindow(System.IntPtr window);
[DllImport("user32.dll")]
private static extern bool IsWindowEnabled(System.IntPtr window);
[DllImport("user32.dll")]
private static extern uint GetWindowThreadProcessId(System.IntPtr window, out uint pid);
[DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
private static extern bool PostMessageW(System.IntPtr window, uint message, System.IntPtr w, System.IntPtr l);
// 1 = the process is in the named job, 0 = it is not, -1 = unknown (error holds the Win32 code). The job handle is opened with
// JOB_OBJECT_QUERY (0x4) only, not inheritable, and closed before this returns.
public static int Membership(System.IntPtr process, string name, out uint error) {
  error = 0;
  System.IntPtr job = OpenJobObjectW(0x0004u, false, name);
  if (job == System.IntPtr.Zero) { error = (uint)Marshal.GetLastWin32Error(); return -1; }
  int result = -1;
  try {
    bool inJob;
    if (IsProcessInJob(process, job, out inJob)) { result = inJob ? 1 : 0; } else { error = (uint)Marshal.GetLastWin32Error(); }
  } finally {
    if (!CloseHandle(job) && result >= 0) { error = (uint)Marshal.GetLastWin32Error(); result = -1; }
  }
  return result;
}
public static int SelfMembership(string name, out uint error) { return Membership(GetCurrentProcess(), name, out error); }
// The process creation FILETIME read through the given handle, or -1 (error holds the Win32 code).
public static long Creation(System.IntPtr process, out uint error) {
  long created, exited, kernel, user;
  error = 0;
  if (!GetProcessTimes(process, out created, out exited, out kernel, out user)) { error = (uint)Marshal.GetLastWin32Error(); return -1; }
  return created;
}
// Refresh the HWND without releasing the retained process handle, then re-prove identity, job membership and liveness.
// Window checks immediately precede WM_CLOSE; they are fail-closed checks, NOT an atomic HWND lifetime lock.
public static bool CloseOwnedMainWindow(System.Diagnostics.Process process, string name, long expectedCreation, uint expectedPid) {
  var handle = process.SafeHandle;
  bool held = false;
  try {
    handle.DangerousAddRef(ref held);
    System.IntPtr retained = handle.DangerousGetHandle();
    process.Refresh();
    System.IntPtr window = process.MainWindowHandle;
    uint error;
    long created = Creation(retained, out error);
    if (created < 0 || created != expectedCreation) throw new System.InvalidOperationException("owned close not sent: retained creation identity is unproven (win32 error " + error + ")");
    uint processId = GetProcessId(retained);
    if (processId == 0) throw new System.InvalidOperationException("owned close not sent: retained PID is unreadable (win32 error " + Marshal.GetLastWin32Error() + ")");
    if (processId != expectedPid) throw new System.InvalidOperationException("owned close not sent: retained PID differs from the registered identity");
    int member = Membership(retained, name, out error);
    if (member != 1) throw new System.InvalidOperationException("owned close not sent: job membership is " + member + " (win32 error " + error + ")");
    uint wait = WaitForSingleObject(retained, 0);
    if (wait != 258u) throw new System.InvalidOperationException("owned close not sent: retained process is not provably live (wait " + wait + (wait == 0xFFFFFFFFu ? ", win32 error " + Marshal.GetLastWin32Error() : "") + ")");
    uint owner;
    if (window == System.IntPtr.Zero || !IsWindow(window) || !IsWindowEnabled(window)) throw new System.InvalidOperationException("owned close not sent: current main window is missing or unavailable");
    if (GetWindowThreadProcessId(window, out owner) == 0 || owner != processId) throw new System.InvalidOperationException("owned close not sent: current main window owner does not match the retained live process");
    if (!PostMessageW(window, 0x0010u, System.IntPtr.Zero, System.IntPtr.Zero)) throw new System.InvalidOperationException("owned close request failed (win32 error " + Marshal.GetLastWin32Error() + ")");
    return true;
  } finally { if (held) handle.DangerousRelease(); }
}
'@
  }
}
# $null when ALL THREE contract variables are absent (a legacy launch); throws when only some are present or any is not exact.
function Get-QaOwnedContract {
  $names = @('MODOPS_TRIAL_QA_JOB', 'MODOPS_TRIAL_QA_JOB_VERSION', 'MODOPS_TRIAL_QA_SESSION')
  $values = @{}
  foreach ($name in $names) { $values[$name] = [Environment]::GetEnvironmentVariable($name) }
  $present = @($names | Where-Object { $null -ne $values[$_] })
  if ($present.Count -eq 0) { return $null }
  if ($present.Count -ne $names.Count) { throw "incomplete owned-orchestration contract (present: $($present -join ', ')); refused" }
  if (-not [string]::Equals([string]$values['MODOPS_TRIAL_QA_JOB'], $script:QaOwnedJobName, [StringComparison]::Ordinal)) { throw 'MODOPS_TRIAL_QA_JOB is not the fixed owned job name; refused' }
  if (-not [string]::Equals([string]$values['MODOPS_TRIAL_QA_JOB_VERSION'], $script:QaOwnedContractVersion, [StringComparison]::Ordinal)) { throw 'MODOPS_TRIAL_QA_JOB_VERSION is not the supported contract version; refused' }
  if ([string]$values['MODOPS_TRIAL_QA_SESSION'] -cnotmatch '^[0-9a-f]{32}\z') { throw 'MODOPS_TRIAL_QA_SESSION is not 32 lowercase hexadecimal characters; refused' }
  return [ordered]@{ job = [string]$values['MODOPS_TRIAL_QA_JOB']; version = [string]$values['MODOPS_TRIAL_QA_JOB_VERSION']; session = [string]$values['MODOPS_TRIAL_QA_SESSION'] }
}
# Proves THIS process is in the owned job (short-lived query handle), then switches the owned branch on. Throws otherwise.
function Enable-QaOwnedMode([System.Collections.IDictionary]$Contract) {
  Initialize-QaOwnedJobNative
  $win32 = [uint32]0
  $member = [ModOps.SkyrimQaOwnedJob]::SelfMembership($script:QaOwnedJobName, [ref]$win32)
  if ($member -ne 1) { throw "this producer is not provably in the owned job (membership $member, win32 error $win32); refused before any trial work" }
  $script:QaOwnedIdentities = @{}
  $script:QaOwnedContract = $Contract
  $script:QaOwnedMode = $true
}
# Opens (and so pins) the OS handle of $Process, proves that exact handle is in the owned job and records PID + creation time.
# Throws without recording anything otherwise. A process is never adopted by name.
function Register-QaOwnedProcess($Process, [string]$Role) {
  Initialize-QaOwnedJobNative
  $handle = $Process.Handle  # while a handle is held its PID cannot be reused
  $win32 = [uint32]0
  $member = [ModOps.SkyrimQaOwnedJob]::Membership($handle, $script:QaOwnedJobName, [ref]$win32)
  if ($member -ne 1) { throw "$Role process $($Process.Id) is not provably in the owned job (membership $member, win32 error $win32); not retained" }
  $created = [ModOps.SkyrimQaOwnedJob]::Creation($handle, [ref]$win32)
  if ($created -lt 0) { throw "$Role process $($Process.Id) has no readable creation time (win32 error $win32); not retained" }
  $script:QaOwnedIdentities[[string]$Process.Id] = [int64]$created
  return [int64]$created
}
# 'OWNED' (registered, same creation time, still in the job), 'EXITED', or 'UNPROVEN: <why>'. Never throws.
function Get-QaOwnedProcessState($Process) {
  if (-not $Process) { return 'UNPROVEN: no process is retained' }
  try {
    if ($Process.HasExited) { return 'EXITED' }
    $key = [string]$Process.Id
    if (-not $script:QaOwnedIdentities.ContainsKey($key)) { return "UNPROVEN: process $key was never proven to be in the owned job" }
    Initialize-QaOwnedJobNative
    $handle = $Process.Handle
    $win32 = [uint32]0
    $created = [ModOps.SkyrimQaOwnedJob]::Creation($handle, [ref]$win32)
    if ($created -ne $script:QaOwnedIdentities[$key]) {
      if ($Process.HasExited) { return 'EXITED' }
      return "UNPROVEN: process $key creation time differs from the retained identity"
    }
    $member = [ModOps.SkyrimQaOwnedJob]::Membership($handle, $script:QaOwnedJobName, [ref]$win32)
    if ($member -eq 1 -and -not $Process.HasExited) { return 'OWNED' }
    if ($Process.HasExited) { return 'EXITED' }
    return "UNPROVEN: process $key membership is $member (win32 error $win32)"
  } catch { return 'UNPROVEN: ' + $_.Exception.Message }
}
# Throws unless $Process is proven owned; an already exited retained process passes (the caller's own HasExited handling applies).
function Assert-QaOwnedControl($Process, [string]$What) {
  $state = Get-QaOwnedProcessState $Process
  if ($state -ne 'OWNED' -and $state -ne 'EXITED') { throw "$What was not touched: $state" }
}
# Only the registered live process's freshly obtained, PID-verified main window may receive an owned close request.
# Failures throw into Stop-QaGame's existing cleanup-error capture; forced cleanup still uses the retained process only.
function Close-QaOwnedMainWindow($Process, [string]$What) {
  if (-not $script:QaOwnedMode -or -not $Process) { throw "$What close was not sent: no owned process is retained" }
  $key = [string]$Process.Id
  if (-not $script:QaOwnedIdentities.ContainsKey($key)) { throw "$What close was not sent: process $key was never registered as owned" }
  Initialize-QaOwnedJobNative
  return [ModOps.SkyrimQaOwnedJob]::CloseOwnedMainWindow($Process, $script:QaOwnedJobName, [int64]$script:QaOwnedIdentities[$key], [uint32]$Process.Id)
}
# The one SkyrimSE process that is a member of the owned job, or $null while none exists yet. A SkyrimSE outside the job (or one
# whose membership cannot be proven) refuses the launch; it is never retained, and its handle is released here. More than one
# owned candidate is ambiguous and refuses.
function Get-QaOwnedGameCandidate {
  Initialize-QaOwnedJobNative
  $owned = @(); $other = @()
  foreach ($candidate in @(Get-Process -Name SkyrimSE -ErrorAction SilentlyContinue)) {
    $member = -1
    try {
      $win32 = [uint32]0
      $member = [ModOps.SkyrimQaOwnedJob]::Membership($candidate.Handle, $script:QaOwnedJobName, [ref]$win32)
    } catch { $member = -1 }
    if ($member -eq 1) { $owned += $candidate } else { $other += [string]$candidate.Id; $candidate.Dispose() }
  }
  if ($other.Count) {
    foreach ($member in $owned) { $member.Dispose() }
    throw "SkyrimSE process(es) outside the owned job (or unprovable): $($other -join ', '); none was retained or touched; launch refused"
  }
  if ($owned.Count -gt 1) {
    $ids = @($owned | ForEach-Object { [string]$_.Id })
    foreach ($member in $owned) { $member.Dispose() }
    throw "more than one SkyrimSE process is in the owned job ($($ids -join ', ')); ambiguous, none retained"
  }
  if ($owned.Count -eq 1) {
    try { [void](Register-QaOwnedProcess $owned[0] 'game') } catch { $owned[0].Dispose(); throw }
    return $owned[0]
  }
  return $null
}

# ---- Process-start lineage of the game (FIX-RT-1; Table F row F3) --------------------------------------------------------------------------
# F3 needs the game's parent to be skse64_loader.exe. MO2 starts the SKSE loader, the loader starts SkyrimSE.exe and exits within moments, so a lookup made after
# Start-QaGame returned (a 500 ms name poll, then a CIM query) finds no parent. The owned job (J1) already reports every process that joins it, in creation order, whether
# or not the process lives on: a JOB_OBJECT_MSG_NEW_PROCESS packet to the completion port associated with the job. Start-QaLineage associates one port with J1 BEFORE MO2 is
# started; a background thread reads the packets and opens each new process at once (PROCESS_QUERY_LIMITED_INFORMATION): full image path first (a process takes it with it
# when it exits; its times, its creator and its job membership stay readable through a held handle), then creation FILETIME, the creator's PID (the process's own
# InheritedFromUniqueProcessId) and a membership test of that exact handle. The handle is kept to the end, so no PID can be reused meanwhile. Nothing needs administrator
# rights: the job is the caller's own, and the port is a plain kernel object. Measured on real nested jobs (the orchestrator's J1 and J2): the packets reach J1's port also for
# children that MO2's spawn() starts with CREATE_BREAKAWAY_FROM_JOB, and the association itself reports every process already in the job.
# Loss is detectable, not assumed away: the packets received must equal the processes already active in the job at the association plus the growth of its TotalProcesses
# counter since, and only a SETTLED observation says so: the counter read twice with the same TotalProcesses (no process joined in between) around a received count equal to it.
# A failed reading is kept as a nonzero counter error, growth between the readings starts another round, and the deadline passing without a settled observation publishes
# settled=false (Settle). A baseline taken while a process joined or left, an unreadable process, a queue read error and more members than the bound all stay in the
# published record as they are (or refuse the arm), never as a quiet success. At the end the worker closes its own port; a handle captured after Dispose is closed by its
# capture, and a worker that does not stop within the wait is reported by Close-QaLineage (a lifecycle error of the producer) and kept in a latch that Start-QaLineage consults. A
# thread that was made and never started owns nothing: the port is released by Dispose itself, with no join, and Arm surfaces the exception of Begin.
# This file only collects facts. tools/modops.py (tf_game_lineage) binds game, loader and job from the published record and holds F3 on anything less.
# The producer root keeps no job handle: the job is opened by name with SET_ATTRIBUTES and QUERY only for the association (and with QUERY for each later counter read and
# membership test) and closed inside the same call, so it cannot keep J1 alive after the orchestrator dies. The completion port belongs to the job from then on and cannot be
# released. A job has one port and the orchestrator sets none, so a port that is already associated makes the arm fail, and the launch is refused before MO2 starts.
$script:QaLineage = $null
$script:QaLineageLeft = $null      # the watcher whose shutdown was incomplete or threw, until its worker has left and its port is closed (Close-QaLineage sets it, Get-QaLineageLeftover clears it)
$script:QaLineageMax = 128         # members kept (a handle each); more is recorded as overflow, never silently dropped (tools/modops.py QA_LINEAGE_MAX pins it)
$script:QaLineageWaitMs = 1000     # bound of the final wait for the queue to catch up with the job's counter
function Initialize-QaLineageNative {
  if (-not ('ModOps.SkyrimQaLineage' -as [type])) {
    Add-Type -Namespace ModOps -Name SkyrimQaLineage -MemberDefinition @'
[DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
private static extern System.IntPtr OpenJobObjectW(uint access, bool inherit, string name);
[DllImport("kernel32.dll", SetLastError = true)]
private static extern bool SetInformationJobObject(System.IntPtr job, int infoClass, System.IntPtr info, uint size);
[DllImport("kernel32.dll", SetLastError = true)]
private static extern bool QueryInformationJobObject(System.IntPtr job, int infoClass, byte[] info, uint size, System.IntPtr returned);
[DllImport("kernel32.dll", SetLastError = true)]
private static extern System.IntPtr CreateIoCompletionPort(System.IntPtr file, System.IntPtr existing, System.UIntPtr key, uint threads);
[DllImport("kernel32.dll", SetLastError = true)]
private static extern bool GetQueuedCompletionStatus(System.IntPtr port, out uint bytes, out System.IntPtr key, out System.IntPtr overlapped, uint milliseconds);
[DllImport("kernel32.dll", SetLastError = true)]
private static extern bool CloseHandle(System.IntPtr handle);
[DllImport("kernel32.dll", SetLastError = true)]
private static extern System.IntPtr OpenProcess(uint access, bool inherit, uint pid);
[DllImport("kernel32.dll", SetLastError = true)]
private static extern bool GetProcessTimes(System.IntPtr process, out long creation, out long exit, out long kernel, out long user);
[DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
private static extern bool QueryFullProcessImageNameW(System.IntPtr process, uint flags, System.Text.StringBuilder name, ref uint size);
[DllImport("kernel32.dll", SetLastError = true)]
private static extern bool IsProcessInJob(System.IntPtr process, System.IntPtr job, out bool result);
[DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
private static extern uint QueryDosDeviceW(string device, System.Text.StringBuilder target, uint max);
[DllImport("psapi.dll", CharSet = CharSet.Unicode, SetLastError = true)]
private static extern uint GetProcessImageFileNameW(System.IntPtr process, System.Text.StringBuilder name, uint size);
[DllImport("ntdll.dll")]
private static extern int NtQueryInformationProcess(System.IntPtr process, int infoClass, byte[] info, uint size, out uint returned);
private const uint JobQuery = 0x0004u, JobSetAttributes = 0x0002u, ProcessQueryLimited = 0x1000u;
private const int AccountingClass = 1, AssociatePortClass = 7;
private const uint MsgActiveZero = 4u, MsgNewProcess = 6u, MsgExitProcess = 7u, MsgAbnormalExit = 8u;
private static readonly System.IntPtr PortKey = new System.IntPtr(0x514C3031);
// One process that joined the job: Error is 0 when every field was read, else the first failing Win32 error (an NTSTATUS has bit 31 set).
public sealed class Member {
  public long Seq; public uint Pid; public long Created; public uint ParentPid; public string Image; public int InJob; public uint Error;
  internal System.IntPtr Handle;
}
// What Snapshot publishes. Settled is true only for a successful settled observation (see Settle); anything else is an unsettled state that the consumer refuses.
public sealed class Snap {
  public int Received; public int Expected; public int Ignored; public bool Overflow; public bool Settled; public uint PortError; public uint Error; public Member[] Members;
}
// One reading of the job's TotalProcesses counter (Ok false: the read failed, Error is its Win32 error), and one observation of the watcher (the packets counted, the members, the
// flags), taken under one lock so that the counts and the members belong together.
public sealed class Counter { public bool Ok; public uint Total; public uint Error; }
public sealed class Observed { public int Received; public int Ignored; public bool Overflow; public uint PortError; public Member[] Members; }
private const uint ErrorUnknownRead = 0xFFFFFFFCu;
// The settled observation: the counter is read, the watcher is observed, and only a received count equal to the counter's growth that a SECOND successful reading confirms
// (the same TotalProcesses, so no process joined in between) is Settled. Every other end is unsettled and says why: a failed reading ends the wait at once with its (never
// zero) error kept; growth seen by the confirming reading starts another round with what the job counts now; the deadline passing without a settled observation publishes
// Settled false with the last counts, whatever the earlier readings were. There is no way to leave this loop with Settled true except through the confirmed comparison.
public static Snap Settle(System.Func<Counter> read, System.Func<Observed> observe, uint baseline, uint present, int waitMs) {
  System.Diagnostics.Stopwatch clock = System.Diagnostics.Stopwatch.StartNew();
  for (;;) {
    Counter first = read();
    Observed seen = observe();
    if (!first.Ok) { return Finish(seen, 0, false, first.Error == 0 ? ErrorUnknownRead : first.Error); }
    int expected = (int)(first.Total - baseline + present);
    if (seen.Received == expected) {
      Counter again = read();
      if (!again.Ok) { return Finish(seen, expected, false, again.Error == 0 ? ErrorUnknownRead : again.Error); }
      if (again.Total == first.Total) { return Finish(seen, expected, true, 0u); }
      expected = (int)(again.Total - baseline + present);
    }
    if (clock.ElapsedMilliseconds >= waitMs) { return Finish(seen, expected, false, 0u); }
    System.Threading.Thread.Sleep(5);
  }
}
private static Snap Finish(Observed seen, int expected, bool settled, uint error) {
  Snap snap = new Snap();
  snap.Received = seen.Received; snap.Ignored = seen.Ignored; snap.Overflow = seen.Overflow; snap.PortError = seen.PortError; snap.Members = seen.Members;
  snap.Expected = expected; snap.Settled = settled; snap.Error = error;
  return snap;
}
// The job's TotalProcesses (offset 36) and ActiveProcesses (offset 40) counters of JOBOBJECT_BASIC_ACCOUNTING_INFORMATION, through a short-lived QUERY handle closed before
// this returns.
private static bool Total(string jobName, out uint total, out uint active, out uint error) {
  total = 0; active = 0; error = 0;
  System.IntPtr job = OpenJobObjectW(JobQuery, false, jobName);
  if (job == System.IntPtr.Zero) { error = (uint)Marshal.GetLastWin32Error(); return false; }
  try {
    byte[] buffer = new byte[48];
    if (!QueryInformationJobObject(job, AccountingClass, buffer, 48u, System.IntPtr.Zero)) { error = (uint)Marshal.GetLastWin32Error(); return false; }
    total = System.BitConverter.ToUInt32(buffer, 36);
    active = System.BitConverter.ToUInt32(buffer, 40);
    return true;
  } finally { CloseHandle(job); }
}
// \Device\HarddiskVolumeN -> "X:" for the drive letters of this machine, read once (the NT form of an image path has no drive letter).
private static System.Collections.Generic.Dictionary<string, string> volumes;
private static readonly object volumeGate = new object();
private static System.Collections.Generic.Dictionary<string, string> Volumes() {
  lock (volumeGate) {
    if (volumes == null) {
      System.Collections.Generic.Dictionary<string, string> map = new System.Collections.Generic.Dictionary<string, string>(System.StringComparer.OrdinalIgnoreCase);
      for (char letter = 'A'; letter <= 'Z'; letter++) {
        System.Text.StringBuilder target = new System.Text.StringBuilder(1024);
        if (QueryDosDeviceW(letter + ":", target, 1024u) == 0) { continue; }
        string device = target.ToString();
        if (device.StartsWith("\\Device\\", System.StringComparison.OrdinalIgnoreCase) && !map.ContainsKey(device)) { map[device] = letter + ":"; }
      }
      volumes = map;
    }
    return volumes;
  }
}
// The full image path of a process handle with a drive letter, or null (error holds the Win32 code). While the process lives the Win32 query answers. Once it has exited that
// query fails (error 31) although the handle stays valid; the image file object stays too, so its NT path is read and given back its drive letter (measured on a held handle).
public static string ImageOf(System.IntPtr process, out uint error) {
  error = 0;
  System.Text.StringBuilder name = new System.Text.StringBuilder(1024);
  uint size = 1024u;
  if (QueryFullProcessImageNameW(process, 0u, name, ref size)) { return name.ToString(0, (int)size); }
  error = (uint)Marshal.GetLastWin32Error();
  if (error == 0) { error = 1; }
  System.Text.StringBuilder nt = new System.Text.StringBuilder(1024);
  uint length = GetProcessImageFileNameW(process, nt, 1024u);
  if (length == 0 || length >= 1024u) { return null; }
  string path = nt.ToString(0, (int)length);
  foreach (System.Collections.Generic.KeyValuePair<string, string> volume in Volumes()) {
    if (path.Length > volume.Key.Length && path.StartsWith(volume.Key + "\\", System.StringComparison.OrdinalIgnoreCase)) { error = 0; return volume.Value + path.Substring(volume.Key.Length); }
  }
  return null;
}
// 1 = the process handle is in the named job, 0 = it is not, -1 = unknown.
private static int MemberOf(System.IntPtr process, string jobName) {
  System.IntPtr job = OpenJobObjectW(JobQuery, false, jobName);
  if (job == System.IntPtr.Zero) { return -1; }
  try {
    bool inJob;
    return IsProcessInJob(process, job, out inJob) ? (inJob ? 1 : 0) : -1;
  } finally { CloseHandle(job); }
}
// Test seam, null in production: a test sets it to fail Begin at a named stage ("before-start": the worker thread is made and not started; "after-start": it runs). The watcher is passed
// so that the test can look at what the failure left.
public static System.Action<Watcher, string> Fault;
public static Watcher Arm(string jobName, int max) {
  if (System.IntPtr.Size != 8) { throw new System.InvalidOperationException("lineage arm: this is not a 64-bit process"); }
  Watcher w = new Watcher(jobName, max);
  // A failed Begin releases what it made, and the exception that reaches the caller is Begin's own, never one that the disposal throws.
  try { w.Begin(); } catch { try { w.Dispose(); } catch { } throw; }
  return w;
}
public sealed class Watcher : System.IDisposable {
  private readonly string jobName; private readonly int max; private readonly object gate = new object();
  private readonly System.Collections.Generic.List<Member> members = new System.Collections.Generic.List<Member>();
  private System.IntPtr port = System.IntPtr.Zero; private System.Threading.Thread thread; private volatile bool stop; private bool disposed;
  private volatile bool started;  // set only after thread.Start() returned: before that no worker owns the port, and a thread that was made is not a thread that runs
  private uint baseline; private uint present; private int received; private int ignored; private bool overflow; private uint portError;
  // How the shutdown ended. The worker owns the port and, once the watcher is disposed, closes whatever handle it still holds when it leaves; Dispose waits JoinMs for it and
  // says so when the wait ran out (ShutdownIncomplete), which the producer records as a lifecycle error, never as success.
  public int JoinMs = 2000; public volatile bool ShutdownIncomplete; public volatile bool PortClosed; public int LateClosed;
  // Test seam, null in production: a test sets CaptureGate to hold a capture after its process was opened (CaptureEntered is set when one is held), to dispose the watcher then.
  public System.Threading.ManualResetEventSlim CaptureGate; public System.Threading.ManualResetEventSlim CaptureEntered;
  public bool Started { get { return started; } }
  public bool WorkerRunning { get { System.Threading.Thread worker = thread; return worker != null && worker.IsAlive; } }
  public int HeldHandles { get { lock (gate) { int n = 0; foreach (Member held in members) { if (held.Handle != System.IntPtr.Zero) { n++; } } return n; } } }
  internal Watcher(string name, int limit) { jobName = name; max = limit; }
  internal void Begin() {
    System.IntPtr job = OpenJobObjectW(JobQuery | JobSetAttributes, false, jobName);
    if (job == System.IntPtr.Zero) { throw new System.InvalidOperationException("lineage arm: the owned job could not be opened (win32 error " + Marshal.GetLastWin32Error() + ")"); }
    System.IntPtr info = System.IntPtr.Zero;
    try {
      uint before, beforeActive, after, afterActive, error;
      // The job must be quiet before the association: a process that starts or ends while it is made would leave the baseline ambiguous (a process of this producer that has just
      // finished, a console host on its way out). Four equal readings 25 ms apart, within 3 s, or the launch is refused.
      uint lastTotal = 0, lastActive = 0; int stable = 0;
      System.Diagnostics.Stopwatch quiet = System.Diagnostics.Stopwatch.StartNew();
      for (;;) {
        if (!Total(jobName, out before, out beforeActive, out error)) { throw new System.InvalidOperationException("lineage arm: the job counter could not be read (win32 error " + error + ")"); }
        if (before == lastTotal && beforeActive == lastActive) { stable++; } else { stable = 0; lastTotal = before; lastActive = beforeActive; }
        if (stable >= 4) { break; }
        if (quiet.ElapsedMilliseconds > 3000) { throw new System.InvalidOperationException("lineage arm: the owned job did not become quiet"); }
        System.Threading.Thread.Sleep(25);
      }
      port = CreateIoCompletionPort(new System.IntPtr(-1), System.IntPtr.Zero, System.UIntPtr.Zero, 1u);
      if (port == System.IntPtr.Zero) { throw new System.InvalidOperationException("lineage arm: the completion port could not be created (win32 error " + Marshal.GetLastWin32Error() + ")"); }
      if (!Total(jobName, out before, out beforeActive, out error)) { throw new System.InvalidOperationException("lineage arm: the job counter could not be read (win32 error " + error + ")"); }
      info = Marshal.AllocHGlobal(16);
      Marshal.WriteIntPtr(info, 0, PortKey);
      Marshal.WriteIntPtr(info, 8, port);
      if (!SetInformationJobObject(job, AssociatePortClass, info, 16u)) { throw new System.InvalidOperationException("lineage arm: the completion port could not be associated with the owned job (win32 error " + Marshal.GetLastWin32Error() + ")"); }
      if (!Total(jobName, out after, out afterActive, out error)) { throw new System.InvalidOperationException("lineage arm: the job counter could not be read after the association (win32 error " + error + ")"); }
      // A process that joined or left between the two readings is counted by one reading and may or may not have a packet: the baseline is then ambiguous.
      if (before != after || beforeActive != afterActive) { throw new System.InvalidOperationException("lineage arm: the owned job changed while the port was being associated"); }
      // The association itself reports every process that is already in the job (measured), so those packets are expected beside the ones for processes that join later.
      baseline = after; present = afterActive;
    } finally {
      if (info != System.IntPtr.Zero) { Marshal.FreeHGlobal(info); }
      CloseHandle(job);
    }
    thread = new System.Threading.Thread(Run);
    thread.IsBackground = true;
    thread.Priority = System.Threading.ThreadPriority.AboveNormal;  // a short-lived process is opened at once, also while the game is starting and the machine is busy
    thread.Name = "ModOps.Lineage";
    System.Action<Watcher, string> fault = Fault;
    if (fault != null) { fault(this, "before-start"); }
    thread.Start();
    started = true;
    if (fault != null) { fault(this, "after-start"); }
  }
  private void Run() {
    try {
      while (!stop) {
        uint message; System.IntPtr key; System.IntPtr overlapped;
        if (!GetQueuedCompletionStatus(port, out message, out key, out overlapped, 25u)) {
          uint error = (uint)Marshal.GetLastWin32Error();
          if (overlapped == System.IntPtr.Zero && error == 258u) { continue; }
          lock (gate) { if (portError == 0) { portError = error == 0 ? 0xFFFFFFFDu : error; } }
          break;
        }
        if (key != PortKey) { lock (gate) { ignored++; } continue; }
        if (message == MsgNewProcess) { Capture((uint)overlapped.ToInt64()); }
        else if (message != MsgActiveZero && message != MsgExitProcess && message != MsgAbnormalExit) { lock (gate) { ignored++; } }
      }
    } catch {
      lock (gate) { if (portError == 0) { portError = 0xFFFFFFFEu; } }
    } finally {
      Release();
    }
  }
  // The worker's exit path: the port is closed by the thread that used it (a handle closed under a thread that may still wait on it could be reused by another object). The handles
  // of the list are Dispose's; a capture that finishes after Dispose closes its own (see Capture), so none is left open by a worker that outlives the wait.
  private void Release() {
    System.IntPtr released;
    lock (gate) { released = port; port = System.IntPtr.Zero; }
    if (released != System.IntPtr.Zero) { CloseHandle(released); PortClosed = true; }
  }
  private void CloseMemberHandles() {
    lock (gate) {
      foreach (Member held in members) { if (held.Handle != System.IntPtr.Zero) { CloseHandle(held.Handle); held.Handle = System.IntPtr.Zero; } }
    }
  }
  // The process is opened at once; a process that is gone by now stays a member with its Error. The packet is counted only when its member is in the list (or the bound is
  // reached and the overflow is flagged), so a reader that sees the counts equal also sees every member.
  private void Capture(uint pid) {
    Member m = new Member();
    m.Pid = pid; m.Created = -1; m.InJob = -1; m.Image = null;
    lock (gate) { if (members.Count >= max) { received++; overflow = true; return; } }
    System.IntPtr handle = OpenProcess(ProcessQueryLimited, false, pid);
    if (handle == System.IntPtr.Zero) { m.Error = (uint)Marshal.GetLastWin32Error(); if (m.Error == 0) { m.Error = 1; } }
    else {
      m.Handle = handle;
      // The image path is the fact a process takes away first when it exits (measured: the held handle stays valid, its times, creator and job membership stay readable, the Win32
      // image query fails with error 31), so it is read first, with the NT-path fallback of ImageOf for a process that is already gone.
      uint imageError;
      m.Image = ImageOf(handle, out imageError);
      if (m.Image == null) { m.Error = imageError; }
      long created, exited, kernel, user;
      if (GetProcessTimes(handle, out created, out exited, out kernel, out user)) { m.Created = created; } else if (m.Error == 0) { m.Error = (uint)Marshal.GetLastWin32Error(); }
      byte[] basic = new byte[48];
      uint returned;
      int status = NtQueryInformationProcess(handle, 0, basic, 48u, out returned);
      if (status == 0 && returned >= 48u) { m.ParentPid = (uint)System.BitConverter.ToInt64(basic, 40); } else if (m.Error == 0) { m.Error = (uint)status | 0x80000000u; }
      m.InJob = MemberOf(handle, jobName);
    }
    System.Threading.ManualResetEventSlim hold = CaptureGate;
    if (hold != null) { System.Threading.ManualResetEventSlim entered = CaptureEntered; if (entered != null) { entered.Set(); } hold.Wait(10000); }
    // The handle goes into the list only while the watcher is not disposed: Dispose closes the handles of the list once, and a capture that finishes after that closes its own.
    bool late;
    lock (gate) {
      late = disposed;
      if (!late) { received++; m.Seq = received; members.Add(m); }
    }
    if (late) {
      if (m.Handle != System.IntPtr.Zero) { CloseHandle(m.Handle); m.Handle = System.IntPtr.Zero; }
      System.Threading.Interlocked.Increment(ref LateClosed);
    }
  }
  // One observation of the watcher: the counts and the members of one moment.
  private Observed Observe() {
    lock (gate) {
      Observed seen = new Observed();
      seen.Received = received; seen.Ignored = ignored; seen.Overflow = overflow; seen.PortError = portError; seen.Members = members.ToArray();
      return seen;
    }
  }
  private Counter ReadCounter() {
    Counter reading = new Counter();
    uint total, active, error;
    reading.Ok = Total(jobName, out total, out active, out error);
    reading.Total = total; reading.Error = error;
    return reading;
  }
  // The facts so far, settled against the job's counter within waitMs or published as unsettled (see Settle).
  public Snap Snapshot(int waitMs) {
    return Settle(ReadCounter, Observe, baseline, present, waitMs);
  }
  public void Dispose() {
    lock (gate) { if (disposed) { return; } disposed = true; }
    stop = true;
    try {
      System.Threading.Thread worker = thread;
      if (started && worker != null) {
        // A worker that runs owns the port and closes it when it leaves. A join that ran out of time or threw leaves the shutdown incomplete: the worker's state is not known.
        bool joined = false;
        try { joined = worker.Join(JoinMs); } finally { if (!joined) { ShutdownIncomplete = true; } }
      }
      else { Release(); }  // no worker ever ran (Begin failed, also after the thread was made but before it started): nothing to join, and the port is released here
    } finally { CloseMemberHandles(); }
  }
}
'@
  }
}
# Arms the lineage watcher on the owned job. Owned mode only; throws (and keeps nothing) when it cannot, and the caller then starts no process.
function Start-QaLineage {
  if (-not $script:QaOwnedMode) { throw 'process-start lineage needs owned mode' }
  $left = Close-QaLineage
  if ($left) { throw $left }  # a watcher left over from before did not shut down cleanly: nothing new is armed beside it
  $left = Get-QaLineageLeftover
  if ($left) { throw $left }  # also when Close-QaLineage was called before and has already told it: the latch below keeps the watcher until it is gone
  Initialize-QaLineageNative
  $script:QaLineage = [ModOps.SkyrimQaLineage]::Arm($script:QaOwnedJobName, [int]$script:QaLineageMax)
}
# The published record (tools/modops.py QA_LINEAGE_*): the facts of every process that joined the owned job since Start-QaLineage, in the order the job reported them.
# $null when nothing was armed. It carries no verdict; tf_game_lineage decides.
function Get-QaGameLineage {
  if ($null -eq $script:QaLineage) { return $null }
  $snap = $script:QaLineage.Snapshot([int]$script:QaLineageWaitMs)
  $members = @()
  foreach ($member in @($snap.Members)) {
    $members += [ordered]@{
      seq = [int64]$member.Seq; pid = [int64]$member.Pid
      creation_filetime = $(if ([int64]$member.Created -gt 0) { [int64]$member.Created } else { $null })
      parent_pid = $(if ([int64]$member.ParentPid -gt 0) { [int64]$member.ParentPid } else { $null })
      image = $(if ([string]$member.Image) { [string]$member.Image } else { $null })
      in_job = [int]$member.InJob; error = [int64]$member.Error }
  }
  return [ordered]@{ source = 'JOB_NEW_PROCESS'
    events = [ordered]@{ received = [int]$snap.Received; expected = [int]$snap.Expected; ignored = [int]$snap.Ignored; overflow = [bool]$snap.Overflow; settled = [bool]$snap.Settled
      port_error = [int64]$snap.PortError; counter_error = [int64]$snap.Error }
    members = $members }
}
# Releases the watcher. Returns $null, or the text of a lifecycle error when the shutdown was not complete (the worker did not stop within the wait, or Dispose threw): the
# caller records it, so an incomplete shutdown is never a quiet success. Such a watcher is not forgotten: it stays in $script:QaLineageLeft (the latch) until Get-QaLineageLeftover
# finds its worker gone and its port closed, and Start-QaLineage arms nothing before that.
function Close-QaLineage {
  $watcher = $script:QaLineage
  $script:QaLineage = $null
  if ($null -eq $watcher) { return $null }
  try { $watcher.Dispose() } catch { $script:QaLineageLeft = $watcher; return "lineage watcher: shutdown failed ($($_.Exception.Message))" }
  if ($watcher.ShutdownIncomplete) { $script:QaLineageLeft = $watcher; return 'lineage watcher: its worker did not stop within the shutdown wait; it closes its own port and handles when it leaves' }
  return $null
}
# The latch of Close-QaLineage: $null when nothing is left, otherwise the text of the refusal while the worker of that watcher still runs or its port is not closed. The latch is
# cleared only when both are established (the worker has left and its port is closed), and a refusal does not clear it, so a second Start-QaLineage refuses as the first did.
function Get-QaLineageLeftover {
  $left = $script:QaLineageLeft
  if ($null -eq $left) { return $null }
  if ($left.WorkerRunning) { return 'lineage watcher: the worker of an earlier watcher is still running; nothing new is armed beside it' }
  if (-not $left.PortClosed) { return 'lineage watcher: the completion port of an earlier watcher is not closed; nothing new is armed beside it' }
  $script:QaLineageLeft = $null
  return $null
}

# The one place owned mode starts MO2: CreateProcess directly (UseShellExecute=false, no shell broker), so the child inherits this producer's job and the Process
# object holds the exact created handle. A seam only: tests replace it with a synthetic GUI process after dot-sourcing; every NXM-1 check is made on the real root
# path before and after it.
function Start-QaOwnedMo2Process([string]$Executable, [string]$Arguments) {
  $mo2Start = New-Object System.Diagnostics.ProcessStartInfo
  $mo2Start.FileName = $Executable
  $mo2Start.Arguments = $Arguments
  $mo2Start.UseShellExecute = $false
  return [System.Diagnostics.Process]::Start($mo2Start)
}
# ---- Rule NXM-1: MO2's known nxm-registration startup box (PLAN-S5a-NXM-1 [R7] 2.1-2.5) -------------------------------------------------
# MO2 2.5.2 runs `<root>\nxmhandler.exe reg ...` at every start. In a root without that file (the dedicated instance and every QS2 clone,
# by design) the call fails and MO2 shows a modal Qt message box titled `Failed` before its main window. The rule closes that one box once,
# with one WM_CLOSE to the exact HWND, when EVERY clause of 2.2 holds at one sample; anything else is NXM_BOX_UNRESOLVED. It is armed only
# by owned mode AND an explicit root kind: no kind is ever inferred from a path, an environment variable or $script:QaOwnedMode.
# The kinds and their bound inputs (-NxmRootKind, -NxmRootId, -NxmRealInstance of Start-QaGame):
#   dedicated  : Invoke-QaAutomatedLaunch, after Test-QaAutoDedicated passed (the run contract's root_id and dedicated.real_instance)
#   qs2_clone  : Measure-Qs2Launch.ps1 (the prepare record's clone_root_id and its recorded real_instance)
# -NxmRootId is the root folder's identity exactly as Python's os.stat gives it: [str(st_dev), str(st_ino)] = the FILE_ID_INFO volume serial and
# the low 64 bits of the file id (the 24 bytes of GetFileInformationByHandleEx class 18, upper id bytes zero), as decimal strings.
$script:QaNxmKinds = @('dedicated', 'qs2_clone')
$script:QaNxmGraceSeconds = 3.0      # after the one WM_CLOSE the same HWND may stay visible this long
$script:QaNxmSightingSeconds = 15.0  # the box's first sighting lies at most this long after the log line
$script:QaNxmSkewSeconds = 2.0       # the log line may precede the MO2 process creation by this much
$script:QaNxmMaxEntries = 8
$script:QaNxmLogBytes = 1048576
# The closed reasons an nxm_box entry may carry; tools/modops.py QA_NXM_REASONS is pinned equal (and nxmhandler_error_<N> is the one pattern besides).
$script:QaNxmReasons = @('not_evaluated', 'matched', 'second_box', 'grace_expired', 'cleanup_pending', 'evaluation_error', 'root_path_not_plain', 'real_instance_path_not_plain',
  'root_id_malformed', 'root_not_plain_directory', 'root_identity_changed', 'real_instance_not_plain_directory', 'real_instance_not_separated', 'nxmhandler_present',
  'class_not_qt', 'owned_window', 'pid_not_in_job', 'other_window_present', 'log_unreadable', 'no_error_line', 'latest_error_is_not_nxmhandler', 'line_older_than_creation',
  'first_sighting_outside_window', 'process_creation_changed', 'process_pid_changed', 'process_not_live', 'process_not_in_job', 'window_gone', 'window_pid_changed',
  'window_not_visible', 'window_title_changed', 'post_failed')
$script:QaNxmBox = $null     # the nxm_box record of the last Start-QaGame given a kind: { evaluations; entries[<= 8]; action_count }
$script:QaNxmState = $null
$script:QaNxmKind = ''
function Initialize-QaNxmNative {
  if (-not ('ModOps.SkyrimQaNxm' -as [type])) {
    Add-Type -Namespace ModOps -Name SkyrimQaNxm -MemberDefinition @'
public delegate bool EnumProc(System.IntPtr h, System.IntPtr l);
[DllImport("user32.dll", SetLastError = true)] private static extern bool EnumWindows(EnumProc callback, System.IntPtr l);
[DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(System.IntPtr h, out uint pid);
[DllImport("user32.dll")] private static extern bool IsWindowVisible(System.IntPtr h);
[DllImport("user32.dll")] private static extern bool IsWindow(System.IntPtr h);
[DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)] private static extern int GetWindowTextW(System.IntPtr h, System.Text.StringBuilder s, int n);
[DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)] private static extern int GetClassNameW(System.IntPtr h, System.Text.StringBuilder s, int n);
[DllImport("user32.dll")] private static extern System.IntPtr GetWindow(System.IntPtr h, uint command);
[DllImport("user32.dll", SetLastError = true)] private static extern bool PostMessageW(System.IntPtr h, uint message, System.IntPtr w, System.IntPtr l);
[DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)] private static extern uint GetFileAttributesW(string path);
[DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)] private static extern System.IntPtr OpenJobObjectW(uint access, bool inherit, string name);
[DllImport("kernel32.dll", SetLastError = true)] private static extern bool QueryInformationJobObject(System.IntPtr job, int infoClass, byte[] buffer, uint size, System.IntPtr returned);
[DllImport("kernel32.dll", SetLastError = true)] private static extern bool IsProcessInJob(System.IntPtr process, System.IntPtr job, out bool result);
[DllImport("kernel32.dll", SetLastError = true)] private static extern bool GetProcessTimes(System.IntPtr process, out long creation, out long exit, out long kernel, out long user);
[DllImport("kernel32.dll", SetLastError = true)] private static extern uint GetProcessId(System.IntPtr process);
[DllImport("kernel32.dll", SetLastError = true)] private static extern bool CloseHandle(System.IntPtr handle);
[DllImport("kernel32.dll")] private static extern void SetLastError(uint error);
[DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)] private static extern System.IntPtr CreateFileW(string name, uint access, uint share, System.IntPtr security, uint disposition, uint flags, System.IntPtr template);
[DllImport("kernel32.dll", SetLastError = true)] private static extern bool GetFileInformationByHandleEx(System.IntPtr file, int infoClass, byte[] buffer, uint size);
public class Win { public long Hwnd; public uint Pid; public string Title; public string Class; public long Owner; }
public class Snap { public bool Ok; public uint Error; public string Stage; public uint[] Pids; public Win[] Windows; }
private static string TextOf(System.IntPtr h) { System.Text.StringBuilder b = new System.Text.StringBuilder(512); GetWindowTextW(h, b, 512); return b.ToString(); }
// -1 = GetFileAttributesW found the path; otherwise the Win32 error of INVALID_FILE_ATTRIBUTES (2 = ERROR_FILE_NOT_FOUND alone proves the file absent).
public static int HandlerError(string path) {
  uint attributes = GetFileAttributesW(path);
  if (attributes != 0xFFFFFFFFu) { return -1; }
  return Marshal.GetLastWin32Error();
}
// The identity of a folder as Python's os.stat gives it: FILE_ID_INFO (class 18), the 64-bit volume serial and the low 64 bits of the file id
// (the upper 64 bits must be zero). The last path component is not followed through a reparse point. 1 = read, 0 = not read (error holds the code).
public static int RootId(string path, out string volume, out string index, out uint error) {
  volume = null; index = null; error = 0;
  System.IntPtr file = CreateFileW(path, 0x80u, 7u, System.IntPtr.Zero, 3u, 0x02200000u, System.IntPtr.Zero);
  if (file == new System.IntPtr(-1)) { error = (uint)Marshal.GetLastWin32Error(); return 0; }
  try {
    byte[] b = new byte[24];
    if (!GetFileInformationByHandleEx(file, 18, b, 24u)) { error = (uint)Marshal.GetLastWin32Error(); return 0; }
    if (System.BitConverter.ToUInt64(b, 16) != 0UL) { return 0; }
    volume = System.BitConverter.ToUInt64(b, 0).ToString(); index = System.BitConverter.ToUInt64(b, 8).ToString();
    return 1;
  } finally { CloseHandle(file); }
}
// One sample: the processes of the named job (or, with an empty name, exactly `only`) and every visible top-level window of those processes.
// Ok = false when the job could not be listed (more than 256 processes included) or the enumeration failed or was cut (Stage names the step).
public static Snap Take(string jobName, uint[] only) {
  Snap s = new Snap(); s.Ok = false; s.Error = 0; s.Stage = "job"; s.Pids = new uint[0]; s.Windows = new Win[0];
  if (!string.IsNullOrEmpty(jobName)) {
    System.IntPtr job = OpenJobObjectW(0x0004u, false, jobName);
    if (job == System.IntPtr.Zero) { s.Error = (uint)Marshal.GetLastWin32Error(); return s; }
    try {
      byte[] buffer = new byte[8 + System.IntPtr.Size * 256];
      if (!QueryInformationJobObject(job, 3, buffer, (uint)buffer.Length, System.IntPtr.Zero)) { s.Error = (uint)Marshal.GetLastWin32Error(); return s; }
      uint assigned = System.BitConverter.ToUInt32(buffer, 0), listed = System.BitConverter.ToUInt32(buffer, 4);
      if (listed != assigned || listed > 256u) { s.Error = 234u; return s; }
      uint[] ids = new uint[listed];
      for (int i = 0; i < (int)listed; i++) { ids[i] = System.IntPtr.Size == 8 ? (uint)System.BitConverter.ToUInt64(buffer, 8 + i * 8) : System.BitConverter.ToUInt32(buffer, 8 + i * 4); }
      s.Pids = ids;
    } finally { CloseHandle(job); }
  } else { s.Pids = only == null ? new uint[0] : only; }
  s.Stage = "windows";
  System.Collections.Generic.List<Win> found = new System.Collections.Generic.List<Win>();
  bool failed = false;
  uint[] wanted = s.Pids;
  EnumProc callback = delegate(System.IntPtr h, System.IntPtr l) {
    try {
      uint pid;
      if (GetWindowThreadProcessId(h, out pid) == 0u) { return true; }
      if (System.Array.IndexOf(wanted, pid) < 0 || !IsWindowVisible(h)) { return true; }
      if (found.Count >= 256) { failed = true; return false; }
      System.Text.StringBuilder cls = new System.Text.StringBuilder(256);
      GetClassNameW(h, cls, 256);
      string clsName = cls.ToString();
      Win w = new Win(); w.Hwnd = h.ToInt64(); w.Pid = pid; w.Title = TextOf(h); w.Class = clsName; w.Owner = GetWindow(h, 4u).ToInt64();
      found.Add(w);
      return true;
    } catch (System.Exception) { failed = true; return false; }
  };
  SetLastError(0);
  bool listedAll = EnumWindows(callback, System.IntPtr.Zero);
  uint win32Err = (uint)Marshal.GetLastWin32Error();
  if (failed || !listedAll) { s.Error = failed ? 1u : (win32Err != 0 ? win32Err : 1u); return s; }
  GC.KeepAlive(callback);
  s.Windows = found.ToArray(); s.Ok = true;
  return s;
}
// Posts exactly one WM_CLOSE to `window`, after every fact of the plan's clause 1 was proven again on the retained process handle (the exact handle this
// producer created): its creation FILETIME is the recorded one, its PID the registered one, it is alive and a member of the named job; and the window is
// alive, visible, owned by that PID and still carries the expected title (exact, or containing it). Each failure throws "<reason>: <text>" with a reason of
// QaNxmReasons and nothing is posted. The checks and the post are not atomic: the window may still change between them.
public static void PostClose(System.Diagnostics.Process process, string jobName, long expectedCreation, uint expectedPid, System.IntPtr window, string title, bool exact) {
  var handle = process.SafeHandle;
  bool held = false;
  try {
    handle.DangerousAddRef(ref held);
    System.IntPtr retained = handle.DangerousGetHandle();
    long created, exited, kernel, user;
    if (!GetProcessTimes(retained, out created, out exited, out kernel, out user) || created != expectedCreation) { throw new System.InvalidOperationException("process_creation_changed: the retained process creation time is not the recorded one"); }
    uint processId = GetProcessId(retained);
    if (processId == 0u || processId != expectedPid) { throw new System.InvalidOperationException("process_pid_changed: the retained process is not the registered one"); }
    if (process.HasExited) { throw new System.InvalidOperationException("process_not_live: the retained process has exited"); }
    System.IntPtr job = OpenJobObjectW(0x0004u, false, jobName);
    if (job == System.IntPtr.Zero) { throw new System.InvalidOperationException("process_not_in_job: the job could not be opened (win32 error " + Marshal.GetLastWin32Error() + ")"); }
    try {
      bool inJob;
      if (!IsProcessInJob(retained, job, out inJob) || !inJob) { throw new System.InvalidOperationException("process_not_in_job: the retained process is not provably in the job"); }
    } finally { CloseHandle(job); }
    if (!IsWindow(window)) { throw new System.InvalidOperationException("window_gone: the window no longer exists"); }
    uint owner;
    if (GetWindowThreadProcessId(window, out owner) == 0u || owner != expectedPid) { throw new System.InvalidOperationException("window_pid_changed: the window is not owned by the registered process"); }
    if (!IsWindowVisible(window)) { throw new System.InvalidOperationException("window_not_visible: the window is not visible"); }
    string actual = TextOf(window);
    bool same = exact ? string.Equals(actual, title, System.StringComparison.Ordinal) : actual.IndexOf(title, System.StringComparison.Ordinal) >= 0;
    if (!same) { throw new System.InvalidOperationException("window_title_changed: the window title is no longer the expected one"); }
    if (!PostMessageW(window, 0x0010u, System.IntPtr.Zero, System.IntPtr.Zero)) { throw new System.InvalidOperationException("post_failed: PostMessageW returned 0 (win32 error " + Marshal.GetLastWin32Error() + ")"); }
  } finally { if (held) handle.DangerousRelease(); }
}
'@
  }
}
# -1 when <Root>\nxmhandler.exe exists; else the Win32 error of GetFileAttributesW (2 = it is provably absent; 3 and 5 prove nothing).
function Get-QaNxmHandlerError([string]$Root) {
  Initialize-QaNxmNative
  return [int][ModOps.SkyrimQaNxm]::HandlerError([IO.Path]::Combine($Root, 'nxmhandler.exe'))
}
# The folder's identity in Python's os.stat format: @(volume, index) as decimal strings, or $null when it cannot be read.
function Get-QaNxmRootId([string]$Path) {
  Initialize-QaNxmNative
  [string]$volume = $null; [string]$index = $null; [uint32]$win32 = 0
  if ([ModOps.SkyrimQaNxm]::RootId($Path, [ref]$volume, [ref]$index, [ref]$win32) -ne 1) { return $null }
  return , @($volume, $index)
}
function New-QaNxmBox { [ordered]@{ evaluations = 0; entries = @(); action_count = 0 } }
# 2.1: whether the rule applies to this start. { ok; reason; error; root } (reason: one of QaNxmReasons; `matched` when ok): every check is made on the bound inputs, any error refuses and no catch makes a
# path "exists", "plain" or "separated". The order is the plan's: the paths, the root (a plain folder of the bound identity), the real instance (it must exist as
# a plain folder with a readable identity, and be separate from the root by the library's own Test-QaPathSeparated), then nxmhandler.exe provably absent.
function Test-QaNxmApplicability([string]$Kind, [string]$Root, [string[]]$RootId, [string]$Real) {
  $r = [ordered]@{ ok = $false; reason = 'evaluation_error'; error = $null; root = $null }
  try {
    Initialize-QaGuardedNative
    $full = Get-QaPlainFullPath $Root
    if ($null -eq $full) { $r.reason = 'root_path_not_plain'; return $r }
    $r.root = $full
    $realFull = Get-QaPlainFullPath $Real
    if ($null -eq $realFull) { $r.reason = 'real_instance_path_not_plain'; return $r }
    if (@($RootId).Count -ne 2 -or $RootId[0] -cnotmatch '^(0|[1-9][0-9]{0,19})\z' -or $RootId[1] -cnotmatch '^(0|[1-9][0-9]{0,19})\z') { $r.reason = 'root_id_malformed'; return $r }
    [uint64]$volume = 0; [uint64]$index = 0; [uint32]$attributes = 0; [uint32]$win32 = 0
    $state = [ModOps.SkyrimQaGuarded]::Identity($full, [ref]$volume, [ref]$index, [ref]$attributes, [ref]$win32)
    if ($state -ne 1 -or ($attributes -band 0x10) -eq 0 -or ($attributes -band 0x400) -ne 0 -or ($volume -eq 0 -and $index -eq 0)) { $r.reason = 'root_not_plain_directory'; return $r }
    $id = Get-QaNxmRootId $full
    if ($null -eq $id -or $id[0] -cne $RootId[0] -or $id[1] -cne $RootId[1]) { $r.reason = 'root_identity_changed'; return $r }
    $state = [ModOps.SkyrimQaGuarded]::Identity($realFull, [ref]$volume, [ref]$index, [ref]$attributes, [ref]$win32)
    if ($state -ne 1 -or ($attributes -band 0x10) -eq 0 -or ($attributes -band 0x400) -ne 0 -or ($volume -eq 0 -and $index -eq 0)) { $r.reason = 'real_instance_not_plain_directory'; return $r }
    $chain = Get-QaPathAncestry $realFull
    if ($null -eq $chain -or $chain.Count -eq 0 -or -not [string]::Equals($chain[$chain.Count - 1].Path, $realFull, [StringComparison]::OrdinalIgnoreCase)) { $r.reason = 'real_instance_not_plain_directory'; return $r }
    if (-not (Test-QaPathSeparated $full $realFull)) { $r.reason = 'real_instance_not_separated'; return $r }
    $code = Get-QaNxmHandlerError $full
    $r.error = if ($code -eq -1) { $null } else { $code }
    if ($code -ne 2) { $r.reason = if ($code -eq -1) { 'nxmhandler_present' } else { "nxmhandler_error_$code" }; return $r }
    $r.ok = $true; $r.reason = 'matched'
    return $r
  } catch { $r.ok = $false; $r.reason = 'evaluation_error'; return $r }
}
# MO2's log tail: the last 1 MiB of <root>\logs\mo_interface.log, read with shared access (MO2 keeps it open for writing) and decoded as UTF-8 (a bad byte
# becomes U+FFFD and cannot touch the ASCII compared); a cut head is a partial line and is dropped. $null when it cannot be read.
function Read-QaNxmLogTail([string]$Path) {
  try {
    $stream = New-Object IO.FileStream($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, ([IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete))
    try {
      $size = $stream.Length
      $take = [int][Math]::Min($size, [long]$script:QaNxmLogBytes)
      [void]$stream.Seek($size - $take, [IO.SeekOrigin]::Begin)
      $buffer = New-Object byte[] $take
      $done = 0
      while ($done -lt $take) { $n = $stream.Read($buffer, $done, $take - $done); if ($n -le 0) { break }; $done += $n }
    } finally { $stream.Dispose() }
    $text = (New-Object System.Text.UTF8Encoding($false, $false)).GetString($buffer, 0, $done)
    if ($size -gt $take) { $cut = $text.IndexOf("`n"); $text = if ($cut -ge 0) { $text.Substring($cut + 1) } else { '' } }
    return $text
  } catch { return $null }
}
# The last E-level line of MO2's log as { when (UTC DateTime or $null); message; line }, or $null. MO2 writes `[2026-10-10 13:22:24.734 E] message` in UTC.
function Get-QaNxmLastError([string]$Text) {
  $last = $null
  foreach ($line in @($Text -split "\r?\n")) {
    $m = [regex]::Match($line, '^\[([0-9]{4})-([0-9]{2})-([0-9]{2}) ([0-9]{2}):([0-9]{2}):([0-9]{2})\.([0-9]{3}) ([A-Z])\] (.*)$')
    if (-not $m.Success -or $m.Groups[8].Value -cne 'E') { continue }
    $when = $null
    try { $when = New-Object DateTime ([int]$m.Groups[1].Value), ([int]$m.Groups[2].Value), ([int]$m.Groups[3].Value), ([int]$m.Groups[4].Value), ([int]$m.Groups[5].Value), ([int]$m.Groups[6].Value), ([int]$m.Groups[7].Value), ([DateTimeKind]::Utc) } catch { $when = $null }
    $last = [pscustomobject]@{ when = $when; message = $m.Groups[9].Value; line = $line }
  }
  return $last
}
function Format-QaNxmUtc($When) { if ($null -eq $When) { $null } else { ([DateTime]$When).ToUniversalTime().ToString('yyyy-MM-dd\THH:mm:ss.fff\Z', [Globalization.CultureInfo]::InvariantCulture) } }
# The reason a failed post carries: the token before the first colon of the innermost exception text ("<reason>: <text>"), else post_failed.
function Get-QaNxmReasonToken($ErrorRecord) {
  $e = $ErrorRecord.Exception
  while ($null -ne $e.InnerException) { $e = $e.InnerException }
  $token = ([string]$e.Message -split ':', 2)[0]
  if ($script:QaNxmReasons -ccontains $token) { return $token }
  return 'post_failed'
}
# State of one start: the retained MO2 process object, its registered creation FILETIME and the bound inputs.
function New-QaNxmState($Process, [string]$Kind, [string]$Root, [string[]]$RootId, [string]$Real) {
  $created = [int64]$script:QaOwnedIdentities[[string]$Process.Id]
  [ordered]@{ process = $Process; pid = [uint32]$Process.Id; created = $created; created_utc = [DateTime]::FromFileTimeUtc($created); kind = $Kind; root = $Root; root_id = @($RootId); real = $Real
    by = @{}; seen = @{}; acted = $null; acted_clock = $null; clock = [Diagnostics.Stopwatch]::StartNew() }
}
function New-QaNxmEntry($S, $Win) {
  [ordered]@{ seen_at_s = [Math]::Round($S.clock.Elapsed.TotalSeconds, 1); hwnd = [int64]$Win.Hwnd; pid = [int64]$Win.Pid; title = [string]$Win.Title; class = [string]$Win.Class; owner_hwnd = [int64]$Win.Owner
    applicability = [ordered]@{ root_kind = $S.kind; nxmhandler_error = $null }
    log = [ordered]@{ root_string = $null; line_sha256 = $null; line_utc = $null; creation_utc = $null }
    action = 'none'; reason = 'not_evaluated' }
}
function Add-QaNxmEntry($S, $Win) {
  $entry = New-QaNxmEntry $S $Win
  $script:QaNxmBox.entries = @($script:QaNxmBox.entries) + @($entry)
  $S.by[[string]$Win.Hwnd] = $entry
  return $entry
}
# 2.2: one evaluation of a `Failed` window of the MO2 root process against every clause at this sample. Records what it compared; $true only if all hold.
function Test-QaNxmEvaluate($S, $Entry, $Win, $Wins, $Pids) {
  $script:QaNxmBox.evaluations = [int]$script:QaNxmBox.evaluations + 1
  try {
    $app = Test-QaNxmApplicability $S.kind $S.root $S.root_id $S.real
    $Entry.applicability.nxmhandler_error = $app.error
    $rootString = ([string]$S.root).Replace('\', '/')
    $text = Read-QaNxmLogTail ([IO.Path]::Combine([string]$S.root, 'logs\mo_interface.log'))
    $last = if ($null -ne $text) { Get-QaNxmLastError $text } else { $null }
    $Entry.log.root_string = $rootString
    $Entry.log.creation_utc = Format-QaNxmUtc $S.created_utc
    if ($null -ne $last) {
      $Entry.log.line_sha256 = [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes([string]$last.line))).Replace('-', '').ToLowerInvariant()
      $Entry.log.line_utc = Format-QaNxmUtc $last.when
    }
    $needle = "failed to invoke 'open $rootString/nxmhandler.exe reg "
    $why = $null
    if (-not $app.ok) { $why = $app.reason }
    elseif (-not ([string]$Win.Class).StartsWith('Qt', [StringComparison]::Ordinal)) { $why = 'class_not_qt' }
    elseif ($Win.Owner -ne 0) { $why = 'owned_window' }
    elseif (@($Pids) -notcontains [uint32]$S.pid) { $why = 'pid_not_in_job' }
    elseif (@($Wins).Count -ne 1) { $why = 'other_window_present' }
    elseif ($null -eq $text) { $why = 'log_unreadable' }
    elseif ($null -eq $last) { $why = 'no_error_line' }
    elseif (([string]$last.message).IndexOf($needle, [StringComparison]::Ordinal) -lt 0) { $why = 'latest_error_is_not_nxmhandler' }
    elseif ($null -eq $last.when -or $last.when -lt $S.created_utc.AddSeconds(-$script:QaNxmSkewSeconds)) { $why = 'line_older_than_creation' }
    else {
      $after = ($S.seen[[string]$Win.Hwnd] - $last.when).TotalSeconds
      if ($after -lt 0 -or $after -gt $script:QaNxmSightingSeconds) { $why = 'first_sighting_outside_window' } else { $why = 'matched' }
    }
    $Entry.reason = $why
    return ($why -ceq 'matched')
  } catch { $Entry.reason = 'evaluation_error'; return $false }
}
# The one window message of the rule, and of the owned MO2 cleanup: WM_CLOSE to this HWND after the retained MO2 process and the window were proven again.
# Throws "<reason>: <text>"; nothing is posted then.
function Send-QaNxmClose($Process, [IntPtr]$Window, [string]$Title, [bool]$Exact) {
  if (-not $script:QaOwnedMode -or -not $Process) { throw 'post_failed: no owned process is retained' }
  $key = [string]$Process.Id
  if (-not $script:QaOwnedIdentities.ContainsKey($key)) { throw 'process_pid_changed: the process was never registered as owned' }
  Initialize-QaNxmNative
  [ModOps.SkyrimQaNxm]::PostClose($Process, $script:QaOwnedJobName, [int64]$script:QaOwnedIdentities[$key], [uint32]$Process.Id, $Window, $Title, $Exact)
}
function Stop-QaNxm([string]$Why) {
  throw "NXM_BOX_UNRESOLVED: $Why"
}
# The one place the rule samples the owned job (an empty name: exactly the processes in -Only) and the visible windows of those processes. A seam: tests replace it.
function Get-QaNxmSample([string]$JobName, [uint32[]]$Only) {
  Initialize-QaNxmNative
  return [ModOps.SkyrimQaNxm]::Take($JobName, $Only)
}
# The end of the acquisition (the game appeared, the job emptied or the deadline passed): an entry nothing resolved, or an acted box still visible, is unresolved.
function Assert-QaNxmResolved($S, [string]$Why) {
  foreach ($entry in @($script:QaNxmBox.entries)) { if ($entry.action -ceq 'none') { Stop-QaNxm "$Why; a Failed window (hwnd $($entry.hwnd)) was never resolved ($($entry.reason))" } }
  if ($null -ne $S.acted) {
    $snap = Get-QaNxmSample '' ([uint32[]]@([uint32]$S.pid))
    if (-not $snap.Ok) { Stop-QaNxm "$Why; the windows of the MO2 process could not be enumerated (win32 error $($snap.Error))" }
    if (@($snap.Windows | Where-Object { $_.Hwnd -eq $S.acted }).Count) {
      $S.by[[string]$S.acted].reason = 'grace_expired'
      Stop-QaNxm "$Why; the Failed window is still visible after the WM_CLOSE"
    }
  }
}
# 2.2-2.3, once per sample of the owned acquisition loop: records every `Failed` window of the MO2 root process and, until the one action, evaluates it. Throws
# NXM_BOX_UNRESOLVED for a second box, a box that stays after the grace period, a post that fails and a job that emptied around an unresolved box.
function Step-QaNxm($S) {
  $snap = Get-QaNxmSample $script:QaOwnedJobName $null
  if (-not $snap.Ok) { Stop-QaNxm "the $($snap.Stage) of the owned job could not be sampled (win32 error $($snap.Error))" }
  $pids = @($snap.Pids)
  $wins = @($snap.Windows)
  $boxes = @($wins | Where-Object { $_.Pid -eq $S.pid -and [string]::Equals($_.Title, 'Failed', [StringComparison]::Ordinal) })
  foreach ($box in $boxes) {
    $key = [string]$box.Hwnd
    if ($S.by.ContainsKey($key)) { continue }
    if (@($script:QaNxmBox.entries).Count -ge $script:QaNxmMaxEntries) { Stop-QaNxm 'more Failed windows than the record holds' }
    $S.seen[$key] = [DateTime]::UtcNow
    $entry = Add-QaNxmEntry $S $box
    if ($null -ne $S.acted) { $entry.reason = 'second_box'; Stop-QaNxm 'a second Failed window appeared after the one action' }
  }
  if ($null -ne $S.acted) {
    if (@($boxes | Where-Object { $_.Hwnd -eq $S.acted }).Count -and $S.acted_clock.Elapsed.TotalSeconds -ge $script:QaNxmGraceSeconds) {
      $S.by[[string]$S.acted].reason = 'grace_expired'
      Stop-QaNxm 'the Failed window is still visible after the grace period'
    }
  } else {
    foreach ($box in $boxes) {
      $entry = $S.by[[string]$box.Hwnd]
      if (-not (Test-QaNxmEvaluate $S $entry $box $wins $pids)) { continue }
      try { Send-QaNxmClose $S.process ([IntPtr]$box.Hwnd) 'Failed' $true }
      catch { $entry.reason = Get-QaNxmReasonToken $_; Stop-QaNxm "the one WM_CLOSE was not sent ($($entry.reason))" }
      $entry.action = 'WM_CLOSE'
      $script:QaNxmBox.action_count = 1
      $S.acted = $box.Hwnd
      $S.acted_clock = [Diagnostics.Stopwatch]::StartNew()
      break
    }
  }
  if (($pids -notcontains $S.pid -or $S.process.HasExited) -and @($script:QaNxmBox.entries | Where-Object { $_.action -ceq 'none' }).Count) { Assert-QaNxmResolved $S 'the MO2 process left the job' }
}
# 2.5: the owned MO2 cleanup. Posts WM_CLOSE only to the one visible `Mod Organizer v` main window of the root PID (re-proven by Send-QaNxmClose) and never to
# any other window; a visible `Failed` window of the root PID makes it post nothing and the caller kill MO2 at once (MO2 would go on and start the game after a
# failed launch). Adds no wait, sleep or polling of any form. { sent; failed_visible; title } (title: the observed window title or 'no window'). The observed title
# is also kept in $script:QaMo2Observed BEFORE any post is tried, so that a post that throws, a non-main window and a doubled main window still give the Kill record the
# title that was seen: the main window's, else the first visible window of the root PID, else 'no window'.
$script:QaMo2Observed = 'no window'
function Close-QaOwnedMo2Window($Process) {
  if (-not $script:QaOwnedMode -or -not $Process) { throw 'owned MO2 close was not sent: no owned process is retained' }
  if (-not $script:QaOwnedIdentities.ContainsKey([string]$Process.Id)) { throw "owned MO2 close was not sent: process $($Process.Id) was never registered as owned" }
  $result = [ordered]@{ sent = $false; failed_visible = $false; title = 'no window' }
  $snap = Get-QaNxmSample '' ([uint32[]]@([uint32]$Process.Id))
  if (-not $snap.Ok) { throw "owned MO2 close was not sent: its windows could not be enumerated (win32 error $($snap.Error))" }
  $failed = @($snap.Windows | Where-Object { [string]::Equals($_.Title, 'Failed', [StringComparison]::Ordinal) })
  $main = @($snap.Windows | Where-Object { $_.Title.IndexOf('Mod Organizer v', [StringComparison]::Ordinal) -ge 0 })
  $all = @($snap.Windows)
  $script:QaMo2Observed = if ($failed.Count) { 'Failed' } elseif ($main.Count) { [string]$main[0].Title } elseif ($all.Count) { [string]$all[0].Title } else { 'no window' }
  if ($failed.Count) {
    $result.failed_visible = $true; $result.title = 'Failed'
    if ($script:QaNxmKind -and $null -ne $script:QaNxmBox -and $null -ne $script:QaNxmState) {
      foreach ($window in $failed) {
        $key = [string]$window.Hwnd
        if ($script:QaNxmState.by.ContainsKey($key)) { if ($script:QaNxmState.by[$key].action -ceq 'WM_CLOSE') { $script:QaNxmState.by[$key].reason = 'cleanup_pending' } }
        elseif (@($script:QaNxmBox.entries).Count -lt $script:QaNxmMaxEntries) { $entry = Add-QaNxmEntry $script:QaNxmState $window; $entry.reason = 'cleanup_pending' }
      }
    } else { $script:QaCleanupErrors += "MO2 'Failed' window at cleanup; MO2 killed" }
    return $result
  }
  if ($main.Count -eq 1) {
    $result.title = [string]$main[0].Title
    Send-QaNxmClose $Process ([IntPtr]$main[0].Hwnd) 'Mod Organizer v' $false
    $result.sent = $true
  }
  return $result
}

# Starts a configured MO2 executable (for example 'SKSE') on a profile and returns the SkyrimSE process.
# Rule NXM-1 (see above) is armed only by owned mode AND an explicit -NxmRootKind ('dedicated' or 'qs2_clone'), together with the bound inputs the kind needs:
# -NxmRootId (the root folder's identity in Python's os.stat format, @([string]st_dev, [string]st_ino)) and -NxmRealInstance (the owner's real MO2 folder from
# a bound source, never from a setting or an environment variable). Without a kind the rule never applies; and then, as for a kind without owned mode, this
# function refuses before any process starts when nxmhandler.exe is provably absent from the root (error 2): MO2 would stall on its registration box there.
# $script:QaNxmBox holds the record on the success and on every throw path once a kind was given.
function Start-QaGame([string]$ProfileName, [string]$Executable = 'SKSE', [int]$TimeoutSec = 90, [string]$LaunchRecord = '', [string]$NxmRootKind = '', [string[]]$NxmRootId = @(), [string]$NxmRealInstance = '') {
  $script:QaMo2Process = $null
  $script:QaTargetProcess = $null
  $script:QaNxmBox = $null
  $script:QaNxmState = $null
  $script:QaNxmKind = ''
  if ($LaunchRecord -and ((Test-Path -LiteralPath $LaunchRecord) -or (Test-Path -LiteralPath "$LaunchRecord.game.json"))) { throw 'fresh launch identity record required' }
  if (@(Get-Process -Name ModOrganizer, SkyrimSE, skse64_loader -ErrorAction SilentlyContinue).Count) { throw 'MO2 or the game is already running' }
  if ($NxmRootKind -cne '' -and $script:QaNxmKinds -cnotcontains $NxmRootKind) { throw "NXM-1 root kind '$NxmRootKind' is not dedicated or qs2_clone; refused before any process started" }
  if ($NxmRootKind -cne '' -and -not $script:QaOwnedMode) { throw 'NXM-1 root kind given without owned mode; refused before any process started' }
  if ($NxmRootKind -ceq '') {
    $unarmed = Get-QaNxmHandlerError (Get-QaMo2Root)
    if ($unarmed -eq 2) { throw 'NXM-1 is not armed (no root kind) and nxmhandler.exe is absent from the MO2 root (error 2): MO2 would stall on its registration box; refused before any process started' }
  } else {
    $script:QaNxmKind = $NxmRootKind
    $script:QaNxmBox = New-QaNxmBox
    $nxmApplicable = Test-QaNxmApplicability $NxmRootKind (Get-QaMo2Root) $NxmRootId $NxmRealInstance
    if (-not $nxmApplicable.ok) { throw "NXM-1 does not apply ($($nxmApplicable.reason)); refused before any process started" }
  }
  $launchArgs = @('-p', "`"$ProfileName`"", 'run', '-e', "`"$Executable`"")
  if ($script:QaOwnedMode) {
    # Owned mode starts MO2 directly (CreateProcess, UseShellExecute=false): no shell broker, so the child inherits this
    # producer's job and the Process object holds the exact created handle. Arguments are the same text Start-Process builds
    # from $launchArgs (its -ArgumentList entries joined by single spaces; the profile and executable are pre-quoted above).
    $mo2Launched = Start-QaOwnedMo2Process (Join-Path (Get-QaMo2Root) 'ModOrganizer.exe') ($launchArgs -join ' ')
    if (-not $mo2Launched) { throw 'MO2 did not start (no process object returned)' }
    # Retained only once that exact handle is proven in the owned job. If it is not, the process this call itself just created
    # (never one found by name) is ended through that handle, the failure is reported and nothing is retained.
    try { [void](Register-QaOwnedProcess $mo2Launched 'MO2') }
    catch {
      $mo2Why = $_.Exception.Message
      try { if (-not $mo2Launched.HasExited) { $mo2Launched.Kill() } } catch { $mo2Why += "; ending the process this call created also failed: $($_.Exception.Message)" }
      $mo2Launched.Dispose()
      throw $mo2Why
    }
  } else {
    $mo2Launched = Start-Process -FilePath (Join-Path (Get-QaMo2Root) 'ModOrganizer.exe') -ArgumentList $launchArgs -PassThru
  }
  $script:QaMo2Process = $mo2Launched
  # Preserve this exact launch object/identity for owned cleanup even when Skyrim never appears.
  [void]$script:QaMo2Process.Handle
  if ($script:QaNxmKind) { $script:QaNxmState = New-QaNxmState $script:QaMo2Process $script:QaNxmKind $nxmApplicable.root $NxmRootId $NxmRealInstance }
  $publicationErrors = @()
  if ($LaunchRecord) {
    try {
      $identity = [ordered]@{pid=$script:QaMo2Process.Id;creation_filetime=$script:QaMo2Process.StartTime.ToFileTimeUtc().ToString();executable=(Join-Path (Get-QaMo2Root) 'ModOrganizer.exe');profile=$ProfileName;argv=$launchArgs}
      [IO.File]::WriteAllText($LaunchRecord,($identity|ConvertTo-Json -Compress),[Text.UTF8Encoding]::new($false))
    } catch { $publicationErrors += "MO2 identity publication: $($_.Exception.Message)" }
  }
  # A record-write error does not cancel MO2's independent launch. Retain its game within the same bounded
  # acquisition window before propagating the error, so the caller's finally can close both owned objects.
  $deadline = (Get-Date).AddSeconds($TimeoutSec)
  while ((Get-Date) -lt $deadline) {
    if ($script:QaNxmState) { Step-QaNxm $script:QaNxmState }  # rule NXM-1 (armed only by owned mode and a kind): one sample, inside this same deadline
    # Owned mode never takes the first process named SkyrimSE: only a candidate proven to be in the owned job is returned.
    $g = if ($script:QaOwnedMode) { Get-QaOwnedGameCandidate } else { Get-Process -Name SkyrimSE -ErrorAction SilentlyContinue | Select-Object -First 1 }
    if ($g) {
      # MO2 starts the game, so this Process object has no handle of its own; opening one now keeps ExitCode readable after
      # the exit (2026-09-27: every real launch recorded game_exit_code null, and qa-roundtrip rejected it).
      $script:QaTargetProcess = $g  # retained even if identity publication throws before returning
      [void]$g.Handle
      if ($LaunchRecord) {
        try {
          $identity = [ordered]@{pid=$g.Id;creation_filetime=$g.StartTime.ToFileTimeUtc().ToString();executable=$g.MainModule.FileName;profile=$ProfileName;mo2_pid=$script:QaMo2Process.Id;mo2_creation_filetime=$script:QaMo2Process.StartTime.ToFileTimeUtc().ToString()}
          [IO.File]::WriteAllText("$LaunchRecord.game.json",($identity|ConvertTo-Json -Compress),[Text.UTF8Encoding]::new($false))
        } catch { $publicationErrors += "game identity publication: $($_.Exception.Message)" }
      }
      if ($script:QaNxmState) { Assert-QaNxmResolved $script:QaNxmState 'the game appeared' }
      if ($publicationErrors.Count) { throw ($publicationErrors -join '; ') }
      return $g
    }
    Start-Sleep -Milliseconds 500
  }
  if ($script:QaNxmState) { Assert-QaNxmResolved $script:QaNxmState 'the deadline passed' }
  throw ("SkyrimSE did not start within $TimeoutSec s; " + ($publicationErrors -join '; '))
}

# Closes the recorded game through its window, then waits for MO2 to exit on its own.
# How the last Stop-QaGame ended the game: 'exited' (already gone, or gone although the close request failed), 'closed'
# (the close request was accepted and the game then left on its own) or 'forced'; and its exit code when known.
# A save round-trip (qa-roundtrip) counts only 'closed' with exit code 0 as a clean exit.
$script:QaGameStop = $null
$script:QaGameExitCode = $null
function Stop-QaGame($Process, [int]$TimeoutSec = 45) {
  $script:QaGameStop = 'exited'
  $script:QaGameExitCode = $null
  $script:QaCleanupErrors = @()
  try {
    if ($Process -and -not $Process.HasExited) {
      if ($script:QaOwnedMode) { Assert-QaOwnedControl $Process 'owned game' }  # membership and lifetime before any close request
      $sent = $false
      try {
        if ($script:QaOwnedMode) { $sent = Close-QaOwnedMainWindow $Process 'owned game' }
        else { $sent = [bool]$Process.CloseMainWindow() }
      } catch { $script:QaCleanupErrors += "game close: $($_.Exception.Message)" }
      if ($Process.WaitForExit($TimeoutSec * 1000)) {
        $script:QaGameStop = if ($sent) { 'closed' } else { 'exited' }
      } else {
        if ($script:QaOwnedMode) { Assert-QaOwnedControl $Process 'owned game' }
        $script:QaGameStop = 'forced'
        $Process.Kill()  # the retained launch object, never a process adopted from a name/PID census
        if (-not $Process.WaitForExit(10000)) { throw 'owned game did not exit after termination' }
      }
    }
    if ($Process -and $Process.HasExited) { $script:QaGameExitCode = $Process.ExitCode }
  } catch {
    $script:QaCleanupErrors += "game cleanup: $($_.Exception.Message)"
    try {
      if ($Process -and -not $Process.HasExited) {
        if ($script:QaOwnedMode -and (Get-QaOwnedProcessState $Process) -ne 'OWNED') { $script:QaGameStop = 'untouched'; throw 'owned game ownership is unproven; it was not stopped' }
        $script:QaGameStop = 'forced'; $Process.Kill()
        if (-not $Process.WaitForExit(10000)) { throw 'owned game force cleanup is unverified' }
      }
      if ($Process -and $Process.HasExited) { $script:QaGameExitCode = $Process.ExitCode }
    } catch { $script:QaCleanupErrors += "game force cleanup: $($_.Exception.Message)" }
  }
  # Startup failures may have no game object, but still own the MO2 process returned by Start-Process.
  $script:QaMo2Observed = 'no window'; $mo2FailedVisible = $false
  try {
    if ($script:QaMo2Process -and -not $script:QaMo2Process.HasExited) {
      if ($script:QaOwnedMode) { Assert-QaOwnedControl $script:QaMo2Process 'owned MO2' }
      try {
        if ($script:QaOwnedMode) { $mo2Closed = Close-QaOwnedMo2Window $script:QaMo2Process; $mo2FailedVisible = $mo2Closed.failed_visible }
        else { [void]$script:QaMo2Process.CloseMainWindow() }
      } catch { $script:QaCleanupErrors += "MO2 close: $($_.Exception.Message)" }
      if ($mo2FailedVisible -or -not $script:QaMo2Process.WaitForExit(60000)) {
        if ($script:QaOwnedMode) { Assert-QaOwnedControl $script:QaMo2Process 'owned MO2' }
        if ($script:QaOwnedMode) { $script:QaCleanupErrors += "MO2 killed (window: $script:QaMo2Observed)" }
        $script:QaMo2Process.Kill()
        if (-not $script:QaMo2Process.WaitForExit(10000)) { throw 'owned MO2 did not exit after termination' }
      }
    }
  } catch {
    $script:QaCleanupErrors += "MO2 cleanup: $($_.Exception.Message)"
    try {
      if ($script:QaMo2Process -and -not $script:QaMo2Process.HasExited) {
        if ($script:QaOwnedMode -and (Get-QaOwnedProcessState $script:QaMo2Process) -ne 'OWNED') { throw 'owned MO2 ownership is unproven; it was not stopped' }
        if ($script:QaOwnedMode) { $script:QaCleanupErrors += "MO2 killed (window: $script:QaMo2Observed)" }
        $script:QaMo2Process.Kill()
        if (-not $script:QaMo2Process.WaitForExit(10000)) { throw 'owned MO2 force cleanup is unverified' }
      }
    } catch { $script:QaCleanupErrors += "MO2 force cleanup: $($_.Exception.Message)" }
  }
  # Diagnostic only: unowned processes are reported, never adopted for cleanup.
  @(Get-Process -Name SkyrimSE, ModOrganizer, skse64_loader -ErrorAction SilentlyContinue | ForEach-Object { "$($_.ProcessName):$($_.Id)" })
}

# Re-hashes every file under the formal save roots and compares with the baseline JSON (roots, count, files[path, sha256]).
function Test-QaFormalSaves([string]$Baseline = $env:MODOPS_FORMAL_SAVES_BASELINE) {
  if (-not $Baseline) { throw 'pass -Baseline or set MODOPS_FORMAL_SAVES_BASELINE' }
  # UTF-8 as tools/modops.py formal-baseline writes it; Windows PowerShell 5.1 would read the ANSI code page (review 2026-09-28)
  $base = Get-Content -LiteralPath $Baseline -Raw -Encoding UTF8 | ConvertFrom-Json
  $expected = @{}; foreach ($f in $base.files) { $expected[$f.path.ToLowerInvariant()] = $f.sha256 }
  $current = @{}
  foreach ($root in $base.roots) {
    if (Test-Path -LiteralPath $root) {
      Get-ChildItem -LiteralPath $root -File -Recurse -Force | ForEach-Object { $current[$_.FullName.ToLowerInvariant()] = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash }
    }
  }
  $added = @($current.Keys | Where-Object { -not $expected.ContainsKey($_) })
  $removed = @($expected.Keys | Where-Object { -not $current.ContainsKey($_) })
  $changed = @($expected.Keys | Where-Object { $current.ContainsKey($_) -and $current[$_] -ne $expected[$_] })
  New-Object PSObject -Property ([ordered]@{ Pass = (-not ($added.Count + $removed.Count + $changed.Count)); Current = $current.Count; Added = $added; Removed = $removed; Changed = $changed })
}

# Some SKSE plugins (po3 Dialogue History, ConversationHistory) ignore MO2's local saves and write a JSON per QA save into
# the global Saves folder, a formal save root. `tools/modops.py stray-saves` moves only files created after -Since whose
# names contain the stem of a save the run wrote into the QA profile's saves folder (-QaSaves). Any other new file is left
# in place and reported, because the owner may be playing. Returns the parsed result: moved and left paths.
function Move-QaStraySaveFiles([datetime]$Since, [string]$Destination, [string]$QaSaves, [string]$Baseline = $env:MODOPS_FORMAL_SAVES_BASELINE) {
  if (-not $Baseline) { throw 'pass -Baseline or set MODOPS_FORMAL_SAVES_BASELINE' }
  if (-not $QaSaves) { throw "pass -QaSaves, the QA profile's saves folder" }
  $python = if ($env:MODOPS_PYTHON) { $env:MODOPS_PYTHON } else { 'python' }
  $modops = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\tools\modops.py'))
  New-Item -ItemType Directory -Force -Path $Destination | Out-Null
  $json = Join-Path $Destination 'stray-saves.json'
  $sinceText = (([DateTimeOffset]$Since).ToUnixTimeMilliseconds() / 1000).ToString([Globalization.CultureInfo]::InvariantCulture)
  & $python -B $modops --mo2 (Get-QaMo2Root) stray-saves --baseline $Baseline --qa-saves $QaSaves --since $sinceText --dest $Destination --json $json --apply | Out-Null
  if (-not (Test-Path -LiteralPath $json)) { throw "stray-saves failed (exit $LASTEXITCODE)" }
  Get-Content -LiteralPath $json -Raw -Encoding utf8 | ConvertFrom-Json
}

# This parser is the manual-mode counterpart of modops.tm_game_data_parse_ini:
# [General] gamePath once, strict UTF-8, Qt doubled-backslash escapes only.
# No registry, Steam, environment or guessed game directory is consulted.
function Get-QaStrictGameData([string]$Root) {
  $ini = Join-Path $Root 'ModOrganizer.ini'
  $bytes = [IO.File]::ReadAllBytes($ini)
  if ($bytes -contains 0) { throw 'ambiguous gamePath INI (NUL)' }
  $skip = if ($bytes.Length -ge 3 -and $bytes[0] -eq 239 -and $bytes[1] -eq 187 -and $bytes[2] -eq 191) { 3 } else { 0 }
  $text = (New-Object Text.UTF8Encoding($false, $true)).GetString($bytes, $skip, $bytes.Length - $skip)
  if ($text.Replace("`r`n", '').Contains("`r")) { throw 'ambiguous gamePath INI (line endings)' }
  $section = 'General'; $found = @()
  foreach ($line in ($text.Replace("`r`n", "`n") -split "`n")) {
    $item = $line.Trim(' ', "`t")
    if (-not $item -or $item.StartsWith(';')) { continue }
    if ($item -match '^\[([^\]]*)\]$') { $section = $Matches[1]; continue }
    $eq = $item.IndexOf('=')
    if ($eq -ge 0 -and $item.Substring(0, $eq).Trim(' ', "`t").Equals('gamePath', [StringComparison]::OrdinalIgnoreCase)) {
      $found += , @($section, $item.Substring(0, $eq).Trim(' ', "`t"), $item.Substring($eq + 1).Trim(' ', "`t"))
    }
  }
  if ($found.Count -ne 1 -or $found[0][0] -cne 'General' -or $found[0][1] -cne 'gamePath') { throw 'gamePath absent, repeated or misplaced' }
  $raw = [string]$found[0][2]
  if ($raw -cmatch '^@ByteArray\((.*)\)$') { $raw = $Matches[1] }
  elseif ($raw.StartsWith('@')) { throw 'unsupported gamePath Qt value' }
  $expanded = New-Object Text.StringBuilder
  for ($i = 0; $i -lt $raw.Length; $i++) {
    if ($raw[$i] -eq [char]92) {
      if ($i + 1 -ge $raw.Length -or $raw[$i + 1] -ne [char]92) { throw 'unsupported gamePath escape' }
      [void]$expanded.Append([char]92); $i++
    } else { [void]$expanded.Append($raw[$i]) }
  }
  $game = $expanded.ToString().Replace('/', '\')
  if ($game.Length -gt 200 -or $game -cnotmatch '^[A-Za-z]:\\' -or $game -match '[\x00-\x1F\x7F<>"|?*]') { throw 'unsafe gamePath' }
  $parts = @($game.Substring(3).TrimEnd('\') -split '\\')
  if (-not $parts.Count -or @($parts | Where-Object {
    -not $_ -or $_ -eq '.' -or $_ -eq '..' -or $_ -match '[. ]$' -or $_ -match '~[0-9]' -or $_ -match '^(?i:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)'
  }).Count) { throw 'unsafe gamePath component' }
  return (Join-Path $game.TrimEnd('\') 'Data')
}

function Test-QaVfsOccupied([string]$Path) {
  try { [void][IO.File]::GetAttributes($Path); return $true }
  catch [IO.FileNotFoundException] { return $false }
  catch [IO.DirectoryNotFoundException] { return $false }
}

# Legacy/manual VFS route: NXM-1 remains unarmed; a missing or unreadable
# handler prevents launch. GameData is obtained from the strict MO2 INI.
function Invoke-QaVfsProbe([string]$ProfileName, [string[]]$DataPaths, [string]$OutFile, [int]$TimeoutSec = 150) {
  if (@(Get-Process -Name ModOrganizer, SkyrimSE, skse64_loader -ErrorAction SilentlyContinue).Count) { throw 'MO2 or the game is already running' }
  $handler = Get-QaNxmHandlerError (Get-QaMo2Root)
  if ($handler -eq 2) { throw 'NXM-1 is not armed (no root kind) and nxmhandler.exe is absent from the MO2 root (error 2): MO2 would stall on its registration box; refused before any process started' }
  if ($handler -ne -1) { throw "NXM handler state is unproven ($handler); nothing started" }
  $data = Get-QaStrictGameData (Get-QaMo2Root)
  foreach ($name in @($OutFile, "$OutFile.started", "$OutFile.error")) {
    if (Test-QaVfsOccupied $name) { throw 'VFS output already exists; nothing started' }
  }
  $normalizedPaths = @()
  foreach ($p in $DataPaths) {
    $norm = $p -replace '\\', '/'
    if (-not $norm -or $norm.Length -gt 240 -or $norm -cnotmatch '^[A-Za-z0-9_.+() -]+([/][A-Za-z0-9_.+() -]+)*$') {
      throw 'invalid VFS member'
    }
    foreach ($component in ($norm -split '/')) {
      if ($component -eq '.' -or $component -eq '..' -or $component -match '[. ]$' -or
          $component -match '~[0-9]' -or $component -match '^(?i:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)') {
        throw 'unsafe VFS member'
      }
    }
    $normalizedPaths += $norm
  }
  $probe = Join-Path $PSScriptRoot 'Probe-Mo2Vfs.ps1'
  $shell = [IO.Path]::Combine($env:WINDIR, 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe')
  $probeArgs = '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + $probe + '" -Out "' +
    $OutFile + '" -Paths "' + ($normalizedPaths -join '|') + '" -GameData "' + $data + '"'
  $moArgs = @('-p', "`"$ProfileName`"", 'run', "`"$shell`"", '-a', "`"$($probeArgs -replace '"','\"')`"")
  Start-Process -FilePath (Join-Path (Get-QaMo2Root) 'ModOrganizer.exe') -ArgumentList $moArgs | Out-Null
  $deadline = (Get-Date).AddSeconds($TimeoutSec)
  while (-not (Test-Path -LiteralPath $OutFile) -and -not (Test-Path -LiteralPath "$OutFile.error") -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 500 }
  $closeDeadline = (Get-Date).AddSeconds(60)
  while (@(Get-Process -Name ModOrganizer -ErrorAction SilentlyContinue).Count -and (Get-Date) -lt $closeDeadline) { Start-Sleep -Milliseconds 500 }
  if (Test-Path -LiteralPath "$OutFile.error") { throw ("VFS probe failed: " + (Get-Content -LiteralPath "$OutFile.error" -Raw)) }
  if (-not (Test-Path -LiteralPath $OutFile)) { throw 'VFS probe produced no output' }
  $actual = Get-Content -LiteralPath $OutFile -Raw | ConvertFrom-Json
  if (-not [string]::Equals([string]$actual.data, $data, [StringComparison]::OrdinalIgnoreCase)) { throw 'VFS returned a different GameData' }
  return $actual
}

# The closed, owned, VFS-only S5a producer. The parent holds four input pins,
# an immutable entry receipt and a CREATE_NEW kill-on-close job for this call.
# This function never starts Skyrim, SKSE, any arbitrary tool or a generic MO2
# command. Without ALL owned-contract variables there is no process creation.
function Convert-QaVfsWindowsArgs([string[]]$Items) {
  $result = @()
  foreach ($arg in $Items) {
    $quoted = (-not $arg -or $arg.IndexOf(' ') -ge 0 -or $arg.IndexOf("`t") -ge 0)
    $s = New-Object Text.StringBuilder
    if ($quoted) { [void]$s.Append('"') }
    $slashes = 0
    foreach ($c in $arg.ToCharArray()) {
      if ($c -eq [char]92) { $slashes++; continue }
      if ($c -eq [char]34) {
        [void]$s.Append(('\' * ($slashes * 2 + 1))); [void]$s.Append($c); $slashes = 0; continue
      }
      if ($slashes) { [void]$s.Append(('\' * $slashes)); $slashes = 0 }
      [void]$s.Append($c)
    }
    if ($slashes) { [void]$s.Append(('\' * ($slashes * $(if ($quoted) { 2 } else { 1 })))) }
    if ($quoted) { [void]$s.Append('"') }
    $result += $s.ToString()
  }
  return [string]::Join(' ', [string[]]$result)
}

function Invoke-QaQualifiedVfsProbe([string]$InstanceDoc, [string]$InstanceDocSha256, [string]$Out) {
  if ($InstanceDocSha256 -cnotmatch '^[0-9a-f]{64}$') { throw 'qualification input SHA256 is malformed' }
  $contract = Get-QaOwnedContract
  if ($null -eq $contract) { throw 'QualificationProbe requires the complete owned-job contract' }
  $docPath = Get-QaPlainFullPath $InstanceDoc
  if (-not $docPath) { throw 'QualificationProbe instance path is not plain' }
  $raw = [IO.File]::ReadAllBytes($docPath)
  if ($raw.Length -gt 262144 -or $raw.Length -eq 0) { throw 'QualificationProbe instance document exceeds the bound' }
  $hash = [Security.Cryptography.SHA256]::Create()
  try { $found = [BitConverter]::ToString($hash.ComputeHash($raw)).Replace('-','').ToLowerInvariant() }
  finally { $hash.Dispose() }
  if ($found -cne $InstanceDocSha256) { throw 'QualificationProbe instance document SHA256 differs from the pinned bytes' }
  if ($raw -contains 0) { throw 'QualificationProbe instance document is not strict UTF-8' }
  $document = (New-Object Text.UTF8Encoding($false,$true)).GetString($raw) | ConvertFrom-Json
  if ($document.schema -cne 'modops.mo2-instance.v1' -or -not $document.instance -or -not $document.profile -or
      -not $document.roots -or -not $document.bindings) { throw 'QualificationProbe instance document is malformed' }
  $root = Get-QaPlainFullPath ([string]$document.instance.root)
  $real = Get-QaPlainFullPath ([string]$document.real_mo2_root)
  $evidence = Get-QaPlainFullPath ([string]$document.roots.evidence)
  $output = Get-QaPlainFullPath $Out
  if (-not $root -or -not $real -or -not $evidence -or -not $output) { throw 'QualificationProbe roots or output are not plain' }
  $fixedOut = Join-Path $evidence 'vfs-producer.json'
  if (-not [string]::Equals($output, $fixedOut, [StringComparison]::OrdinalIgnoreCase)) {
    throw 'QualificationProbe output must be exactly the bound evidence/vfs-producer.json'
  }
  $name = [string]$document.profile.name
  if ($name -cnotmatch '^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$') { throw 'QualificationProbe profile name is unsafe' }
  $rootId = [string[]]@($document.instance.root_id)
  if ($rootId.Count -ne 2) { throw 'QualificationProbe root identity is not bound' }
  $data = Get-QaStrictGameData $root
  $expectedData = Join-Path ([string]$document.game_root) 'Data'
  if (-not [string]::Equals($data, $expectedData, [StringComparison]::OrdinalIgnoreCase)) { throw 'QualificationProbe gamePath drift' }
  $sentinel = Join-Path $data 'S5aProbe\sentinel.txt'
  if (Test-QaVfsOccupied $sentinel) { throw 'QualificationProbe sentinel is physically present or unreadable' }
  $vfs = Join-Path $evidence 'vfs.json'
  foreach ($member in @($output, $vfs, "$vfs.started", "$vfs.error")) {
    if (Test-QaVfsOccupied $member) { throw 'QualificationProbe output collision' }
  }
  # NXM-1 applicability is proven before any job member is dispatched.
  $app = Test-QaNxmApplicability 'dedicated' $root $rootId $real
  if (-not $app.ok -or $app.error -ne 2) { throw "QualificationProbe NXM-1 preflight refused: $($app.reason)" }
  if (@(Get-Process -Name ModOrganizer, SkyrimSE, skse64_loader -ErrorAction SilentlyContinue).Count) {
    throw 'QualificationProbe owner/game process is active'
  }
  Enable-QaOwnedMode $contract
  $script:Mo2Root = $root
  $script:QaNxmKind = 'dedicated'
  $script:QaNxmBox = New-QaNxmBox
  $script:QaNxmState = $null
  $shell = Join-Path $env:WINDIR 'System32\WindowsPowerShell\v1.0\powershell.exe'
  $probe = Join-Path $PSScriptRoot 'Probe-Mo2Vfs.ps1'
  $probeArgv = [string[]]@($shell, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File',
    $probe, '-Out', $vfs, '-Paths', 'S5aProbe/sentinel.txt', '-GameData', $data)
  $innerArgv = Convert-QaVfsWindowsArgs ([string[]]$probeArgv[1..($probeArgv.Count - 1)])
  $mo2Exe = Join-Path $root 'ModOrganizer.exe'
  $mo2Argv = @($mo2Exe, '-p', $name, 'run', $shell, '-a', $innerArgv)
  # The final -a item is Windows list2cmdline, not shell interpolation.
  $line = '-p "' + $name + '" run "' + $shell + '" -a "' + ($innerArgv.Replace('"','\"')) + '"'
  $mo2 = $null
  $probeProcess = $null
  $lineage = $null
  $clean = $false
  $errorTexts = @()
  $dispatched = $false
  try {
    Start-QaLineage
    # NXM-1 must still be exactly in the provably absent state immediately
    # before MO2 creation, not only at the initial applicability preflight.
    if ((Get-QaNxmHandlerError $root) -ne 2) { throw 'QualificationProbe NXM handler changed before process creation' }
    $rechecked = Test-QaNxmApplicability 'dedicated' $root $rootId $real
    if (-not $rechecked.ok -or $rechecked.error -ne 2) { throw 'QualificationProbe NXM root/handler drift before creation' }
    $mo2 = Start-QaOwnedMo2Process $mo2Exe $line
    $dispatched = $true
    if (-not $mo2) { throw 'QualificationProbe MO2 creation returned no retained handle' }
    try { [void](Register-QaOwnedProcess $mo2 'MO2') }
    catch {
      if (-not $mo2.HasExited) { $mo2.Kill(); [void]$mo2.WaitForExit(3000) }
      throw
    }
    $script:QaNxmState = New-QaNxmState $mo2 'dedicated' $root $rootId $real
    $clock = [Diagnostics.Stopwatch]::StartNew()
    while ($clock.Elapsed.TotalSeconds -lt 125) {
      Step-QaNxm $script:QaNxmState
      # A probe can exit before the poll. Never infer an exit code from the
      # mere existence of vfs.json; that is NOT a process-exit proof.
      if (-not $probeProcess) {
        $lineage = Get-QaGameLineage
        $matches = @($lineage.members | Where-Object {
          [string]::Equals([string]$_.image, $shell, [StringComparison]::OrdinalIgnoreCase)
        })
        if ($matches.Count -gt 1) { throw 'QualificationProbe launched multiple PowerShell processes' }
        if ($matches.Count -eq 1) {
          $candidate = Get-Process -Id ([int]$matches[0].pid) -ErrorAction SilentlyContinue
          if ($candidate) {
            [void](Register-QaOwnedProcess $candidate 'VFS probe')
            $probeProcess = $candidate
          }
        }
      }
      if (Test-QaVfsOccupied "$vfs.error") { throw 'QualificationProbe produced an error sidecar' }
      if (Test-QaVfsOccupied $vfs) { break }
      if ($mo2.HasExited) { throw 'QualificationProbe MO2 exited before the probe result' }
      if (@(Get-Process -Name SkyrimSE, skse64_loader -ErrorAction SilentlyContinue).Count) { throw 'QualificationProbe unexpectedly started the game' }
      Start-Sleep -Milliseconds 200
    }
    if (-not (Test-QaVfsOccupied $vfs)) { throw 'QualificationProbe timed out without a VFS result' }
    Assert-QaNxmResolved $script:QaNxmState 'VFS result appeared'
    if (-not $probeProcess) { throw 'QualificationProbe process handle was not retained before exit' }
    if (-not $probeProcess.WaitForExit(10000) -or $probeProcess.ExitCode -ne 0) { throw 'QualificationProbe child did not exit cleanly' }
    $result = [IO.File]::ReadAllText($vfs, (New-Object Text.UTF8Encoding($false,$true))) | ConvertFrom-Json
    if ($result.schema -cne 'skyrim.vfs-probe.v2' -or [int]$result.pid -ne [int]$probeProcess.Id -or
        -not [string]::Equals([string]$result.data, $data, [StringComparison]::OrdinalIgnoreCase) -or
        -not $result.files.'S5aProbe/sentinel.txt') { throw 'QualificationProbe VFS result does not match the pinned process/Data' }
    $clean = $true
  } catch {
    $errorTexts += $_.Exception.Message
  } finally {
    if ($mo2) {
      try {
        if (-not $mo2.HasExited) {
          $closing = Close-QaOwnedMo2Window $mo2
          if ($closing.failed_visible -or -not $mo2.WaitForExit(5000)) {
            Assert-QaOwnedControl $mo2 'qualified MO2'
            $mo2.Kill()
            [void]$mo2.WaitForExit(3000)
            $errorTexts += 'MO2 required forceful cleanup'
          }
        }
      } catch { $errorTexts += "MO2 cleanup is unproven: $($_.Exception.Message)" }
    }
    try { $lineage = Get-QaGameLineage } catch { $errorTexts += 'lineage observation failed' }
    $left = Close-QaLineage
    if ($left) { $errorTexts += $left }
  }
  if (-not $dispatched -or -not $clean -or $errorTexts.Count -or -not $mo2 -or -not $mo2.HasExited -or $mo2.ExitCode -ne 0) {
    throw ('QualificationProbe HARD_STOP after dispatch: ' + ($errorTexts -join '; '))
  }
  if (-not $lineage -or -not $lineage.events.settled -or $lineage.events.overflow -or
      @($lineage.members | Where-Object { $_.in_job -ne 1 }).Count) {
    throw 'QualificationProbe process lineage unproven'
  }
  $hasher = [Security.Cryptography.SHA256]::Create()
  try {
    $fsMo2 = [IO.File]::OpenRead($mo2Exe)
    try { $mo2Sha = [BitConverter]::ToString($hasher.ComputeHash($fsMo2)).Replace('-','').ToLowerInvariant() }
    finally { $fsMo2.Dispose() }
    $fsProbe = [IO.File]::OpenRead($shell)
    try { $probeSha = [BitConverter]::ToString($hasher.ComputeHash($fsProbe)).Replace('-','').ToLowerInvariant() }
    finally { $fsProbe.Dispose() }
  } finally {
    $hasher.Dispose()
  }
  # The parent verifies every hash and the physical sentinel independently,
  # then creates the schema-bound VFS receipt. This report is not qualification.
  $report = [ordered]@{
    schema = 'modops.s5a-vfs-producer.v1'; status = 'OBSERVED_UNVERIFIED'
    instance_doc_sha256 = $InstanceDocSha256; root_id = $rootId; game_data = $data
    probe_argv = @($probeArgv); mo2_argv = @($mo2Argv); mo2_pid = [int]$mo2.Id
    mo2_creation_filetime = $mo2.StartTime.ToFileTimeUtc().ToString()
    mo2_image_sha256 = $mo2Sha
    mo2_exit_code = [int]$mo2.ExitCode; probe_pid = [int]$probeProcess.Id
    probe_creation_filetime = $probeProcess.StartTime.ToFileTimeUtc().ToString()
    probe_image_sha256 = $probeSha
    probe_exit_code = [int]$probeProcess.ExitCode; nxm_handler_error = 2
    nxm_box = $script:QaNxmBox; lineage = $lineage
  }
  $bytes = (New-Object Text.UTF8Encoding($false,$true)).GetBytes(($report | ConvertTo-Json -Depth 30 -Compress))
  $stream = New-Object IO.FileStream($output, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
  try { $stream.Write($bytes,0,$bytes.Length); $stream.Flush($true) }
  finally { $stream.Dispose() }
  return 0
}

# ---- Read-only process, session and log helpers for the automated observed launch (S5a-2a) ------------------------------------
# Library only: nothing in the toolkit calls these functions yet (the automated mode of Invoke-QaLaunch.ps1 does, in S5a-2b), and
# nothing above changes. They only read. A process is opened with PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE (the smaller
# limited right alone for an image path), a job object with JOB_OBJECT_QUERY, a path with no access right at all, and every handle
# is closed before its native call returns. Each decision is a pure function over facts that a function of its own supplies
# (Get-QaGuardedCensus, Get-QaProcessProbe, Get-QaSteamFacts, Get-QaSessionState, Get-QaMyGamesRoot), so a test replaces the facts
# after dot-sourcing and never needs a real foreign process.
function Initialize-QaGuardedNative {
  if (-not ('ModOps.SkyrimQaGuarded' -as [type])) {
    Add-Type -Namespace ModOps -Name SkyrimQaGuarded -MemberDefinition @'
[DllImport("kernel32.dll", SetLastError = true)]
private static extern System.IntPtr OpenProcess(uint access, bool inherit, uint pid);
[DllImport("kernel32.dll", SetLastError = true)]
private static extern bool CloseHandle(System.IntPtr handle);
[DllImport("kernel32.dll", SetLastError = true)]
private static extern uint WaitForSingleObject(System.IntPtr handle, uint milliseconds);
[DllImport("kernel32.dll", SetLastError = true)]
private static extern bool GetProcessTimes(System.IntPtr process, out long creation, out long exit, out long kernel, out long user);
[DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
private static extern bool QueryFullProcessImageNameW(System.IntPtr process, uint flags, System.Text.StringBuilder name, ref uint size);
[DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
private static extern System.IntPtr OpenJobObjectW(uint access, bool inherit, string name);
[DllImport("kernel32.dll", SetLastError = true)]
private static extern bool IsProcessInJob(System.IntPtr process, System.IntPtr job, out bool result);
[DllImport("kernel32.dll", SetLastError = true)]
private static extern bool ProcessIdToSessionId(uint pid, out uint session);
[DllImport("kernel32.dll")]
private static extern uint GetCurrentProcessId();
[DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
private static extern System.IntPtr CreateFileW(string name, uint access, uint share, System.IntPtr security, uint disposition, uint flags, System.IntPtr template);
[DllImport("kernel32.dll", SetLastError = true)]
private static extern bool GetFileInformationByHandle(System.IntPtr file, out ByHandleFileInformation info);
[DllImport("user32.dll", SetLastError = true)]
private static extern System.IntPtr OpenInputDesktop(uint flags, bool inherit, uint access);
[DllImport("user32.dll", SetLastError = true)]
private static extern bool CloseDesktop(System.IntPtr desktop);
[DllImport("wtsapi32.dll", SetLastError = true)]
private static extern bool WTSQuerySessionInformationW(System.IntPtr server, uint session, int infoClass, out System.IntPtr buffer, out uint bytes);
[DllImport("wtsapi32.dll")]
private static extern void WTSFreeMemory(System.IntPtr memory);
[StructLayout(LayoutKind.Sequential)]
public struct ByHandleFileInformation {
  public uint Attributes; public uint CreateLow; public uint CreateHigh; public uint AccessLow; public uint AccessHigh; public uint WriteLow; public uint WriteHigh;
  public uint Volume; public uint SizeHigh; public uint SizeLow; public uint Links; public uint IndexHigh; public uint IndexLow;
}
private static string ImageOf(System.IntPtr process) {
  System.Text.StringBuilder name = new System.Text.StringBuilder(32768);
  uint size = 32768u;
  return QueryFullProcessImageNameW(process, 0u, name, ref size) ? name.ToString() : null;
}
// The full image path of a process (PROCESS_QUERY_LIMITED_INFORMATION only), or null when it cannot be read.
public static string ImagePath(uint pid) {
  System.IntPtr process = OpenProcess(0x1000u, false, pid);
  if (process == System.IntPtr.Zero) { return null; }
  try { return ImageOf(process); } finally { CloseHandle(process); }
}
// Where one census process stands against the named job: 1 = in it, 0 = not in it, -1 = the process could not be opened or queried
// (error holds the Win32 code, 5 = access denied), -2 = it ended before the query (ERROR_INVALID_PARAMETER, a signalled wait, a
// creation time that is no longer the census process's, or an exit while the query ran), -3 = the job could not be opened or queried
// (error holds the Win32 code; never a statement about the process). expectedCreation is the census process's creation FILETIME, or
// -1 when unknown. The process handle is not inheritable and the job handle is opened with JOB_OBJECT_QUERY only.
public static int Probe(uint pid, string jobName, long expectedCreation, out uint error) {
  error = 0;
  System.IntPtr process = OpenProcess(0x1000u | 0x100000u, false, pid);
  if (process == System.IntPtr.Zero) {
    error = (uint)Marshal.GetLastWin32Error();
    return error == 87u ? -2 : -1;
  }
  try {
    uint wait = WaitForSingleObject(process, 0u);
    if (wait == 0u) { return -2; }
    if (wait != 258u) { error = (uint)Marshal.GetLastWin32Error(); return -1; }
    if (expectedCreation >= 0) {
      long created, exited, kernel, user;
      if (!GetProcessTimes(process, out created, out exited, out kernel, out user)) { error = (uint)Marshal.GetLastWin32Error(); return -1; }
      if (created != expectedCreation) { return -2; }
    }
    System.IntPtr job = OpenJobObjectW(0x0004u, false, jobName);
    if (job == System.IntPtr.Zero) { error = (uint)Marshal.GetLastWin32Error(); return -3; }
    int result = -3;
    try {
      bool inJob;
      if (IsProcessInJob(process, job, out inJob)) { result = inJob ? 1 : 0; } else { error = (uint)Marshal.GetLastWin32Error(); }
    } finally {
      if (!CloseHandle(job) && result >= 0) { error = (uint)Marshal.GetLastWin32Error(); result = -3; }
    }
    if (result >= 0 && WaitForSingleObject(process, 0u) == 0u) { return -2; }
    return result;
  } finally { CloseHandle(process); }
}
// The registered Steam process: null when it cannot be opened or has ended, else { image path or "", "1" in this session / "0" }.
public static string[] SteamProcess(uint pid) {
  System.IntPtr process = OpenProcess(0x1000u | 0x100000u, false, pid);
  if (process == System.IntPtr.Zero) { return null; }
  try {
    if (WaitForSingleObject(process, 0u) != 258u) { return null; }
    string image = ImageOf(process);
    uint theirs = 0, mine = 0;
    bool same = ProcessIdToSessionId(pid, out theirs) && ProcessIdToSessionId(GetCurrentProcessId(), out mine) && theirs == mine;
    return new string[] { image == null ? "" : image, same ? "1" : "0" };
  } finally { CloseHandle(process); }
}
// The identity of one path without following a reparse point at its last component (no access right requested):
// 1 = read (volume serial and file index, attributes), 0 = the path does not exist, -1 = any other error (error holds the Win32 code).
public static int Identity(string path, out ulong volume, out ulong index, out uint attributes, out uint error) {
  volume = 0; index = 0; attributes = 0; error = 0;
  System.IntPtr file = CreateFileW(path, 0x80u, 7u, System.IntPtr.Zero, 3u, 0x02200000u, System.IntPtr.Zero);
  if (file == new System.IntPtr(-1)) {
    error = (uint)Marshal.GetLastWin32Error();
    return (error == 2u || error == 3u || error == 267u) ? 0 : -1;
  }
  try {
    ByHandleFileInformation info;
    if (!GetFileInformationByHandle(file, out info)) { error = (uint)Marshal.GetLastWin32Error(); return -1; }
    volume = info.Volume; index = ((ulong)info.IndexHigh << 32) | info.IndexLow; attributes = info.Attributes;
    return 1;
  } finally { CloseHandle(file); }
}
// The raw facts of this session's lock state: whether the input desktop can be opened, this process's session id and the
// WTSSessionInfoEx answer (class 25, 20 to 4096 bytes), or null with error set when a call failed.
public static byte[] SessionBlob(out bool reachable, out uint session, out uint error) {
  reachable = false; session = 0; error = 0;
  System.IntPtr desktop = OpenInputDesktop(0u, false, 0x100u);
  reachable = desktop != System.IntPtr.Zero;
  if (reachable) { CloseDesktop(desktop); }
  if (!ProcessIdToSessionId(GetCurrentProcessId(), out session)) { error = (uint)Marshal.GetLastWin32Error(); return null; }
  System.IntPtr buffer; uint bytes;
  if (!WTSQuerySessionInformationW(System.IntPtr.Zero, session, 25, out buffer, out bytes)) { error = (uint)Marshal.GetLastWin32Error(); return null; }
  try {
    if (buffer == System.IntPtr.Zero || bytes < 20u || bytes > 4096u) { error = 13u; return null; }
    byte[] blob = new byte[bytes];
    Marshal.Copy(buffer, blob, 0, (int)bytes);
    return blob;
  } finally { WTSFreeMemory(buffer); }
}
'@
  }
}

# ---- Containment: the PS mirror of modops.dedicated_overlap, as a test of separation ----------------------------------------------
# A full path the comparison can trust: a plain local drive path of at most 240 characters, no stream, device, UNC or wildcard form,
# no empty middle component, no component with a trailing dot or space, no 8.3 spelling (~digit). $null for anything else.
function Get-QaPlainFullPath([string]$Path) {
  try {
    if ([string]::IsNullOrEmpty($Path) -or $Path -notmatch '^[A-Za-z]:[\\/]' -or $Path -match '[\x00-\x1f<>"|?*]' -or $Path.IndexOf(':', 2) -ge 0) { return $null }
    $parts = @($Path.Substring(2) -split '[\\/]')
    for ($i = 1; $i -lt $parts.Count; $i++) {
      $part = $parts[$i]
      if ($part -eq '') { if ($i -eq $parts.Count - 1) { continue } else { return $null } }
      if ($part -ceq '.' -or $part -ceq '..') { continue }
      if ($part.EndsWith('.') -or $part.EndsWith(' ') -or $part -match '~[0-9]') { return $null }
    }
    $full = [IO.Path]::GetFullPath($Path)
    if ($full -notmatch '^[A-Za-z]:\\' -or $full.IndexOf(':', 2) -ge 0) { return $null }
    if ($full.Length -gt 3) { $full = $full.TrimEnd('\') }
    if ($full.Length -gt 240 -or $full -match '~[0-9]') { return $null }
    return $full
  } catch { return $null }
}
# The existing nodes of a normalized path from its drive root down, each with its file identity; an absent tail is supported.
# $null (not an empty list) when the ancestry cannot be proven plain: a reparse point, junction or other link, a node without an
# identity, or any query error.
function Get-QaPathAncestry([string]$Full) {
  Initialize-QaGuardedNative
  $nodes = New-Object System.Collections.ArrayList
  $parts = @($Full -split '\\')
  $current = $parts[0] + '\'
  for ($i = 0; $i -lt $parts.Count; $i++) {
    if ($i -gt 0) {
      if ($parts[$i] -eq '') { continue }
      $current = if ($current.EndsWith('\')) { $current + $parts[$i] } else { $current + '\' + $parts[$i] }
    }
    [uint64]$volume = 0; [uint64]$index = 0; [uint32]$attributes = 0; [uint32]$win32 = 0
    $state = [ModOps.SkyrimQaGuarded]::Identity($current, [ref]$volume, [ref]$index, [ref]$attributes, [ref]$win32)
    if ($state -eq 0) { break }
    if ($state -ne 1 -or ($attributes -band 0x400) -ne 0 -or ($volume -eq 0 -and $index -eq 0)) { return $null }
    [void]$nodes.Add([pscustomobject]@{ Path = $current; Id = ('{0}:{1}' -f $volume, $index) })
  }
  return , @($nodes.ToArray())
}
# True only when the two paths are provably separate: neither is, contains or lies inside the other, by whole path components
# (never a string prefix) and by file identity over the complete existing ancestry of both. A link, junction or alias anywhere in
# either ancestry, an unreadable identity, an ambiguous spelling and every error count as NOT separated (fail closed).
function Test-QaPathSeparated([string]$A, [string]$B) {
  try {
    $pa = Get-QaPlainFullPath $A; $pb = Get-QaPlainFullPath $B
    if ($null -eq $pa -or $null -eq $pb) { return $false }
    $ca = @($pa -split '\\' | Where-Object { $_ -ne '' }); $cb = @($pb -split '\\' | Where-Object { $_ -ne '' })
    $shared = [Math]::Min($ca.Count, $cb.Count)
    $prefix = $true
    for ($i = 0; $i -lt $shared; $i++) { if (-not [string]::Equals($ca[$i], $cb[$i], [StringComparison]::OrdinalIgnoreCase)) { $prefix = $false; break } }
    if ($prefix) { return $false }
    $chainA = Get-QaPathAncestry $pa; $chainB = Get-QaPathAncestry $pb
    if ($null -eq $chainA -or $null -eq $chainB) { return $false }
    $idsA = @($chainA | ForEach-Object { $_.Id }); $idsB = @($chainB | ForEach-Object { $_.Id })
    if ($chainB.Count) {
      $last = $chainB[$chainB.Count - 1]
      if ([string]::Equals($last.Path, $pb, [StringComparison]::OrdinalIgnoreCase) -and ($idsA -contains $last.Id)) { return $false }
    }
    if ($chainA.Count) {
      $last = $chainA[$chainA.Count - 1]
      if ([string]::Equals($last.Path, $pa, [StringComparison]::OrdinalIgnoreCase) -and ($idsB -contains $last.Id)) { return $false }
    }
    return $true
  } catch { return $false }
}

# ---- Guarded-process census and its classes (PROD-8) --------------------------------------------------------------------------------
# Image-name patterns of the guarded tools: the pin test keeps them equal to modops.GUARDED_TOOLS + autopilot.MO2_HELPER_NAMES +
# autopilot.CENSUS_EXTRA, which tools/autopilot.py guarded_census matches the same way (case-insensitive wildcards on the image name).
$script:QaGuardedPatterns = @('ModOrganizer.exe', 'SkyrimSE.exe', 'skse64_loader.exe', 'Pandora Behaviour Engine+.exe', 'PGPatcher.exe', 'SSEEdit*.exe',
  'DynDOLOD*.exe', 'TexGen*.exe', 'usvfs_proxy_x64.exe', 'usvfs_proxy_x86.exe', 'nxmhandler.exe', 'lootcli.exe')
$script:QaGuardedMaxProcesses = 256
function Remove-QaProcessObjects($Processes) {
  foreach ($process in @($Processes)) { if ($process -is [IDisposable]) { try { $process.Dispose() } catch { } } }
}
# The facts seam of the census: { Complete; Processes } with the live Process objects whose image name matches a guarded pattern.
# An enumeration that fails is incomplete, and the caller must treat it as "a guarded process may be running".
function Get-QaGuardedCensus {
  $complete = $true; $all = @()
  try { $all = @(Get-Process -ErrorAction Stop) } catch { $complete = $false }
  $hits = @()
  foreach ($process in $all) {
    $hit = $false
    try {
      $image = [string]$process.ProcessName + '.exe'
      foreach ($pattern in $script:QaGuardedPatterns) { if ($image -like $pattern) { $hit = $true; break } }
    } catch { $complete = $false }
    if ($hit) { $hits += $process } else { Remove-QaProcessObjects $process }
  }
  [pscustomobject]@{ Complete = $complete; Processes = $hits }
}
# The facts seam of one census process: { Member; Error; Image } from the native Probe (see its comment for the codes), opened by the
# census object's own Id (never by a PID parsed from a string) and bound to its creation time when that can be read. Image is read
# only after an access-denied open.
function Get-QaProcessProbe($Process, [string]$JobName = $script:QaOwnedJobName) {
  Initialize-QaGuardedNative
  $created = [int64]-1
  try { $created = [int64]$Process.StartTime.ToFileTimeUtc() } catch { $created = [int64]-1 }
  [uint32]$win32 = 0
  $member = [ModOps.SkyrimQaGuarded]::Probe([uint32]$Process.Id, $JobName, $created, [ref]$win32)
  $image = $null
  if ($member -eq -1 -and $win32 -eq 5) { $image = [ModOps.SkyrimQaGuarded]::ImagePath([uint32]$Process.Id) }
  [pscustomobject]@{ Member = [int]$member; Error = [uint32]$win32; Image = $image }
}
# 'owned' (in the job), 'foreign' (opened and not in it), 'exited' (gone before the query), or 'unknown'. Access denied on the
# process counts as foreign only when its image path is provably outside the dedicated root; inside, unreadable or unprovable it is
# unknown, and so is every other error, a job that could not be queried and any malformed probe.
function Get-QaProbeClass($Probe, [string]$DedicatedRoot) {
  if ($null -eq $Probe -or $Probe.Member -isnot [int]) { return 'unknown' }
  if ($Probe.Member -eq 1) { return 'owned' }
  if ($Probe.Member -eq 0) { return 'foreign' }
  if ($Probe.Member -eq -2) { return 'exited' }
  if ($Probe.Member -eq -1 -and $Probe.Error -eq 5 -and $Probe.Image -is [string] -and $Probe.Image -and (Test-QaPathSeparated $Probe.Image $DedicatedRoot)) { return 'foreign' }
  return 'unknown'
}
# The guarded processes still running, classified from the census's own Process objects: { owned; foreign; unknown } of "name:pid".
# A process that ended before its query counts as gone once ONE bounded re-census no longer lists its PID; a PID still listed, or a
# re-census that is incomplete, makes it unknown. An incomplete census, a failed census and more than 256 matches are unknown too
# ('census:incomplete', 'census:failed', 'census:limit'). The caller decides what unknown means (the plan: HARD_STOP, never DEFER).
function Get-QaGuardedRemaining([Parameter(Mandatory = $true)][string]$DedicatedRoot) {
  $owned = @(); $foreign = @(); $unknown = @(); $exited = @()
  $census = $null; $again = $null
  try {
    try { $census = Get-QaGuardedCensus } catch { $unknown += 'census:failed' }
    if ($census) {
      $list = @($census.Processes)
      if ($census.Complete -ne $true) { $unknown += 'census:incomplete' }
      if ($list.Count -gt $script:QaGuardedMaxProcesses) { $unknown += 'census:limit'; $list = @($list[0..($script:QaGuardedMaxProcesses - 1)]) }
      foreach ($process in $list) {
        $id = -1; $label = 'process:?'
        try { $id = [int]$process.Id; $label = "$($process.ProcessName):$id" } catch { }
        $class = 'unknown'
        try { $class = Get-QaProbeClass (Get-QaProcessProbe $process) $DedicatedRoot } catch { $class = 'unknown' }
        if ($class -eq 'owned') { $owned += $label }
        elseif ($class -eq 'foreign') { $foreign += $label }
        elseif ($class -eq 'exited' -and $id -ge 0) { $exited += [pscustomobject]@{ Id = $id; Label = $label } }
        else { $unknown += $label }
      }
    }
    if ($exited.Count) {
      try { $again = Get-QaGuardedCensus } catch { $again = $null }
      $listed = @{}
      $againComplete = $false
      if ($again) {
        $againComplete = ($again.Complete -eq $true)
        foreach ($process in @($again.Processes)) { try { $listed[[int]$process.Id] = $true } catch { $againComplete = $false } }
      }
      if (-not $againComplete) { $unknown += 'census:incomplete' }
      foreach ($gone in $exited) { if (-not $againComplete -or $listed.ContainsKey($gone.Id)) { $unknown += $gone.Label } }
    }
  } finally {
    if ($census) { Remove-QaProcessObjects $census.Processes }
    if ($again) { Remove-QaProcessObjects $again.Processes }
  }
  [ordered]@{ owned = @($owned | Sort-Object -Unique); foreign = @($foreign | Sort-Object -Unique); unknown = @($unknown | Sort-Object -Unique) }
}

# ---- Steam and session mirrors (the PS mirrors of tools/autopilot.py steam_alive and session_locked) --------------------------------
# One registry value of the current user (a seam, replaced by tests; $null when it is absent).
function Get-QaSteamRegistryValue([string]$Key, [string]$Name) { [Microsoft.Win32.Registry]::GetValue("HKEY_CURRENT_USER\$Key", $Name, $null) }
# The raw facts of "Steam is alive", like autopilot.steam_facts: a dictionary with pid, alive, image, steam_exe and same_session.
# Throws when the registry has no usable pid or SteamExe (Test-QaSteamAlive turns every throw into "not alive").
function Get-QaSteamFacts {
  $steamPid = Get-QaSteamRegistryValue 'Software\Valve\Steam\ActiveProcess' 'pid'
  $exe = Get-QaSteamRegistryValue 'Software\Valve\Steam' 'SteamExe'
  if ($steamPid -isnot [int]) { throw 'no registered Steam process id' }
  if ($exe -isnot [string]) { throw 'no registered Steam executable' }
  if ($steamPid -eq 0) { return @{ pid = 0 } }
  if ($steamPid -lt 0) { return @{ pid = $steamPid; alive = $false } }
  Initialize-QaGuardedNative
  $process = [ModOps.SkyrimQaGuarded]::SteamProcess([uint32]$steamPid)
  if ($null -eq $process) { return @{ pid = $steamPid; alive = $false } }
  @{ pid = $steamPid; alive = $true; image = $(if ($process[0]) { [string]$process[0] } else { $null }); steam_exe = $exe; same_session = ($process[1] -ceq '1') }
}
# The comparison key of a Steam executable path (autopilot's normcase(normpath(...))): a plain drive path only, slashes unified,
# dot segments resolved, case folded. $null for any other form (stricter than Python, never more permissive).
function ConvertTo-QaComparablePath([string]$Text) {
  try {
    if ([string]::IsNullOrEmpty($Text) -or $Text -notmatch '^[A-Za-z]:[\\/]') { return $null }
    $path = $Text.Replace('/', '\')
    if ($path -match '[\x00-\x1f<>"|?*]' -or $path.IndexOf(':', 2) -ge 0) { return $null }
    foreach ($part in @($path.Substring(2) -split '\\')) {
      if ($part -ne '' -and $part -cne '.' -and $part -cne '..' -and ($part.EndsWith('.') -or $part.EndsWith(' '))) { return $null }
    }
    return [IO.Path]::GetFullPath($path).ToLowerInvariant()
  } catch { return $null }
}
# True only when the registered Steam process is alive, is the registered steam.exe and runs in this session. -Facts is a script
# block returning the facts dictionary (the seam; default Get-QaSteamFacts). Any error, any missing or mistyped fact means "not alive".
function Test-QaSteamAlive([scriptblock]$Facts = $null) {
  try {
    $f = if ($Facts) { & $Facts } else { Get-QaSteamFacts }
    if ($f -isnot [System.Collections.IDictionary]) { return $false }
    $steamPid = $f['pid']
    if ($steamPid -isnot [int] -or $steamPid -le 0) { return $false }
    if ($f['alive'] -isnot [bool] -or $f['alive'] -ne $true -or $f['same_session'] -isnot [bool] -or $f['same_session'] -ne $true) { return $false }
    $image = $f['image']; $exe = $f['steam_exe']
    if ($image -isnot [string] -or $exe -isnot [string] -or -not $image -or -not $exe) { return $false }
    $a = ConvertTo-QaComparablePath $image; $b = ConvertTo-QaComparablePath $exe
    if ($null -eq $a -or $null -eq $b) { return $false }
    return ($a -ceq $b -and [IO.Path]::GetFileName($a) -ceq 'steam.exe')
  } catch { return $false }
}
# SessionFlags of a WTSINFOEXW answer for this session, like autopilot.wts_info_ex. x64 layout: Level (DWORD) at 0, 4 bytes of padding,
# then the WTSINFOEX_LEVEL1_W union at 8: SessionId at 8, SessionState at 12, SessionFlags at 16 (1 unlocked, 0 locked, 0xFFFFFFFF
# unknown). Throws on anything shorter than 20 bytes, another level or another session id.
function Get-QaWtsSessionFlags([byte[]]$Blob, [uint32]$Session) {
  if ($null -eq $Blob -or $Blob.Length -lt 20) { throw 'short WTS answer' }
  if ([BitConverter]::ToUInt32($Blob, 0) -ne 1) { throw 'unexpected WTS level' }
  if ([BitConverter]::ToUInt32($Blob, 8) -ne $Session) { throw 'WTS answer is for another session' }
  return [int64][BitConverter]::ToUInt32($Blob, 16)
}
# The facts seam of the session: @(input desktop reachable, SessionFlags) of this session, like autopilot.session_state. Throws when a
# call fails or the answer is malformed.
function Get-QaSessionState {
  Initialize-QaGuardedNative
  [bool]$reachable = $false; [uint32]$session = 0; [uint32]$win32 = 0
  $blob = [ModOps.SkyrimQaGuarded]::SessionBlob([ref]$reachable, [ref]$session, [ref]$win32)
  if ($null -eq $blob) { throw "WTS query failed (win32 error $win32)" }
  return , @($reachable, (Get-QaWtsSessionFlags $blob $session))
}
# True when the interactive session is locked or cannot be proven unlocked; any error counts as locked. Unlocked only when the input
# desktop is reachable (exactly $true) AND the flags are an integer equal to 1 (WTS_SESSIONSTATE_UNLOCK). -State is a script block
# returning @(reachable, flags) (the seam; default Get-QaSessionState).
function Test-QaSessionLocked([scriptblock]$State = $null) {
  try {
    $s = if ($State) { & $State } else { Get-QaSessionState }
    if ($s -isnot [array] -or $s.Count -ne 2) { return $true }
    $reachable = $s[0]; $flags = $s[1]
    $integer = ($flags -is [int] -or $flags -is [long] -or $flags -is [uint32] -or $flags -is [uint64])
    return (-not ($reachable -is [bool] -and $reachable -eq $true -and $integer -and $flags -eq 1))
  } catch { return $true }
}

# ---- My Games and the bounded SKSE log copy (PROD-17) ------------------------------------------------------------------------------
# The game's own folder under the user's My Games (Skyrim.ini, SkyrimCustom.ini, Saves and SKSE live below it): a seam, replaced by
# tests. It is the folder Invoke-QaLaunch.ps1 already uses, not the My Games parent.
function Get-QaMyGamesRoot { Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'My Games\Skyrim Special Edition' }
$script:QaSkseCopyMaxFiles = 256
$script:QaSkseCopyMaxFileBytes = 16MB
$script:QaSkseCopyMaxTotalBytes = 64MB
$script:QaSkseCopyMaxName = 64
$script:QaSkseCopyMaxEntries = 4096
$script:QaSkseCopyMaxRecords = 256
$script:QaSkseCopySeconds = 30
# Files the producer itself writes into its output folder (compared case-insensitively); *.native.json, *.capture.json and
# evidence-manifest.json are reserved as well. A caller may pass more names.
$script:QaProducerOwnedNames = @('result.json', 'verdict.json', 'verdict.pending.json', 'launch-identity.json', 'launch-identity.json.game.json',
  'trial-preaudit.json', 'vision.json', 'stray-saves.json', 'evidence-manifest.json')
# A log name the copy accepts: 1 to 64 characters, letters, digits and . _ - + ( ) and inner spaces, starting with a letter or digit
# and not ending in a dot or space, no 8.3 spelling (~digit) and no reserved device name.
function Test-QaSkseLogName([string]$Name) {
  if ([string]::IsNullOrEmpty($Name) -or $Name.Length -gt $script:QaSkseCopyMaxName) { return $false }
  if ($Name -cnotmatch '^[A-Za-z0-9](?:[A-Za-z0-9._ +()-]*[A-Za-z0-9_+()-])?\z') { return $false }
  if ($Name -match '~[0-9]' -or $Name -match '^(?i:con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?\z') { return $false }
  return $true
}
function Test-QaProducerOwnedName([string]$Name, [string[]]$Extra = @()) {
  foreach ($owned in @($script:QaProducerOwnedNames) + @($Extra)) { if ($owned -and [string]::Equals($Name, $owned, [StringComparison]::OrdinalIgnoreCase)) { return $true } }
  return ($Name.EndsWith('.native.json', [StringComparison]::OrdinalIgnoreCase) -or $Name.EndsWith('.capture.json', [StringComparison]::OrdinalIgnoreCase))
}
# One bounded copy of $Expected bytes (the length already checked against the limits) to a fresh temporary file: 'OK', or 'CHANGED'
# (the source delivered more or fewer bytes than expected), 'DEADLINE' or 'UNREADABLE'. The temporary file is created new (never an
# existing file) and removed on every result but 'OK'.
function Copy-QaBoundedStream([string]$SourcePath, [string]$TempPath, [int64]$Expected, $Clock, [int]$Seconds) {
  $in = $null; $out = $null; $status = 'UNREADABLE'; $created = $false
  try {
    $in = [IO.FileStream]::new($SourcePath, [IO.FileMode]::Open, [IO.FileAccess]::Read, ([IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete))
    $out = [IO.FileStream]::new($TempPath, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
    $created = $true
    $buffer = New-Object byte[] 65536
    $copied = [int64]0
    $status = 'OK'
    while ($true) {
      if ($Clock.Elapsed.TotalSeconds -gt $Seconds) { $status = 'DEADLINE'; break }
      $n = $in.Read($buffer, 0, $buffer.Length)
      if ($n -le 0) { break }
      $copied += $n
      if ($copied -gt $Expected) { $status = 'CHANGED'; break }
      $out.Write($buffer, 0, $n)
    }
    if ($status -eq 'OK') {
      if ($copied -ne $Expected) { $status = 'CHANGED' } else { $out.Flush() }
    }
  } catch { $status = 'UNREADABLE' }
  finally {
    if ($out) { try { $out.Dispose() } catch { } }
    if ($in) { try { $in.Dispose() } catch { } }
    if ($created -and $status -ne 'OK') { try { [IO.File]::Delete($TempPath) } catch { } }
  }
  return $status
}
# True only when the destination is provably separate from the source, from the whole My Games folder (its Saves folder is a formal
# save root) and from every protected root the caller names (see Test-QaPathSeparated).
function Test-QaCopyScope([string]$SourceFull, [string]$DestinationFull, [string[]]$ProtectedRoots) {
  if (-not (Test-QaPathSeparated $SourceFull $DestinationFull)) { return $false }
  if (-not (Test-QaPathSeparated $DestinationFull (Get-QaMyGamesRoot))) { return $false }
  foreach ($root in @($ProtectedRoots)) { if (-not (Test-QaPathSeparated $DestinationFull $root)) { return $false } }
  return $true
}
# Copies the SKSE and plugin logs written after $Since from the game's SKSE folder (default: <Get-QaMyGamesRoot>\SKSE, not
# recursive) into the existing folder $Destination. At most 256 files, 16 MiB each and 64 MiB in total are copied. Skipped and recorded:
# a name of more than 64 characters or with unsafe characters (NAME); a name equal (case-insensitively) to a producer-owned file or
# matching *.native.json, *.capture.json or evidence-manifest.json (RESERVED; -ProducerOwned adds names); a link or cloud placeholder
# (NOT_PLAIN_FILE); an oversized file (TOO_LARGE); a file that changes while it is read (CHANGED) or cannot be read (UNREADABLE); a name
# that already exists in $Destination, as a file or a folder (EXISTS: nothing is ever overwritten). A reached limit stops the copy and
# is recorded in 'limit' (FILE_LIMIT, TOTAL_LIMIT, DEADLINE after 30 s, SOURCE_UNREADABLE, and ENTRY_LIMIT: more than 4096 entries
# in the source copy nothing). Every copy goes to a new temporary name and is published by a move that cannot replace a file, after
# the separation was proven again. Throws when the destination is missing, or not provably separate from the source, from the
# whole My Games folder and from every folder in -ProtectedRoots (the caller's list of folders that must never receive output).
# Returns { copied = @({ name; bytes }); skipped = @({ name; reason }); skipped_more; older; bytes; limit; source_present }.
function Copy-QaSkseLogsBounded([string]$Source, [Parameter(Mandatory = $true)][string]$Destination, [Parameter(Mandatory = $true)][datetime]$Since, [string[]]$ProducerOwned = @(), [string[]]$ProtectedRoots = @()) {
  if (-not $Source) { $Source = Join-Path (Get-QaMyGamesRoot) 'SKSE' }
  $record = [ordered]@{ copied = @(); skipped = @(); skipped_more = 0; older = 0; bytes = [int64]0; limit = $null; source_present = $false }
  $sourceFull = Get-QaPlainFullPath $Source
  $destinationFull = Get-QaPlainFullPath $Destination
  if ($null -eq $sourceFull -or $null -eq $destinationFull) { throw 'SKSE log copy refused: the source or the destination is not a plain local drive path' }
  if (-not [IO.Directory]::Exists($destinationFull)) { throw 'SKSE log copy refused: the destination folder does not exist' }
  if (-not (Test-QaCopyScope $sourceFull $destinationFull $ProtectedRoots)) { throw 'SKSE log copy refused: the destination is not provably separate from the source, My Games and the protected folders' }
  if (-not [IO.Directory]::Exists($sourceFull)) { return $record }
  $record.source_present = $true
  $clock = [Diagnostics.Stopwatch]::StartNew()
  $cut = $Since.ToUniversalTime()
  $entries = New-Object System.Collections.ArrayList
  try {
    foreach ($entry in [IO.DirectoryInfo]::new($sourceFull).EnumerateFileSystemInfos()) {
      if ($entries.Count -ge $script:QaSkseCopyMaxEntries) { $record.limit = 'ENTRY_LIMIT'; return $record }
      if ($clock.Elapsed.TotalSeconds -gt $script:QaSkseCopySeconds) { $record.limit = 'DEADLINE'; return $record }
      [void]$entries.Add($entry)
    }
  } catch { $record.limit = 'SOURCE_UNREADABLE'; return $record }
  $names = New-Object 'string[]' $entries.Count
  for ($i = 0; $i -lt $entries.Count; $i++) { $names[$i] = $entries[$i].Name }
  $order = New-Object 'int[]' $entries.Count
  for ($i = 0; $i -lt $order.Length; $i++) { $order[$i] = $i }
  [Array]::Sort($names, $order, [StringComparer]::OrdinalIgnoreCase)
  $skip = {
    param([string]$Name, [string]$Reason)
    if ($record.skipped.Count -lt $script:QaSkseCopyMaxRecords) { $record.skipped += [ordered]@{ name = $Name; reason = $Reason } } else { $record.skipped_more++ }
  }
  foreach ($position in $order) {
    $info = $entries[$position]
    $name = $info.Name
    if ($info -is [IO.DirectoryInfo]) { continue }
    if ($clock.Elapsed.TotalSeconds -gt $script:QaSkseCopySeconds) { $record.limit = 'DEADLINE'; break }
    if (-not (Test-QaSkseLogName $name)) { & $skip $name 'NAME'; continue }
    if (Test-QaProducerOwnedName $name $ProducerOwned) { & $skip $name 'RESERVED'; continue }
    if ((([int]$info.Attributes) -band (0x400 -bor 0x1000 -bor 0x40000 -bor 0x400000)) -ne 0) { & $skip $name 'NOT_PLAIN_FILE'; continue }
    if ($info.LastWriteTimeUtc -le $cut) { $record.older++; continue }
    $length = [int64]$info.Length
    if ($length -gt $script:QaSkseCopyMaxFileBytes) { & $skip $name 'TOO_LARGE'; continue }
    if ($record.copied.Count -ge $script:QaSkseCopyMaxFiles) { & $skip $name 'FILE_LIMIT'; $record.limit = 'FILE_LIMIT'; break }
    if ($record.bytes + $length -gt $script:QaSkseCopyMaxTotalBytes) { & $skip $name 'TOTAL_LIMIT'; $record.limit = 'TOTAL_LIMIT'; break }
    $final = Join-Path $destinationFull $name
    if ([IO.File]::Exists($final) -or [IO.Directory]::Exists($final)) { & $skip $name 'EXISTS'; continue }
    $temp = Join-Path $destinationFull ('.skse-copy-' + [guid]::NewGuid().ToString('N') + '.tmp')
    $status = Copy-QaBoundedStream $info.FullName $temp $length $clock $script:QaSkseCopySeconds
    if ($status -ne 'OK') {
      & $skip $name $status
      if ($status -eq 'DEADLINE') { $record.limit = 'DEADLINE'; break }
      continue
    }
    $published = $false
    try {
      if (Test-QaCopyScope $sourceFull $destinationFull $ProtectedRoots) { [IO.File]::Move($temp, $final); $published = $true }
    } catch { $published = $false }
    if (-not $published) {
      try { if ([IO.File]::Exists($temp)) { [IO.File]::Delete($temp) } } catch { }
      & $skip $name $(if ([IO.File]::Exists($final) -or [IO.Directory]::Exists($final)) { 'EXISTS' } else { 'UNREADABLE' })
      continue
    }
    try { [IO.File]::SetLastWriteTimeUtc($final, $info.LastWriteTimeUtc) } catch { }
    $record.copied += [ordered]@{ name = $name; bytes = $length }
    $record.bytes += $length
  }
  return $record
}
