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

# Starts a configured MO2 executable (for example 'SKSE') on a profile and returns the SkyrimSE process.
function Start-QaGame([string]$ProfileName, [string]$Executable = 'SKSE', [int]$TimeoutSec = 90, [string]$LaunchRecord = '') {
  $script:QaMo2Process = $null
  $script:QaTargetProcess = $null
  if ($LaunchRecord -and ((Test-Path -LiteralPath $LaunchRecord) -or (Test-Path -LiteralPath "$LaunchRecord.game.json"))) { throw 'fresh launch identity record required' }
  if (@(Get-Process -Name ModOrganizer, SkyrimSE, skse64_loader -ErrorAction SilentlyContinue).Count) { throw 'MO2 or the game is already running' }
  $launchArgs = @('-p', "`"$ProfileName`"", 'run', '-e', "`"$Executable`"")
  if ($script:QaOwnedMode) {
    # Owned mode starts MO2 directly (CreateProcess, UseShellExecute=false): no shell broker, so the child inherits this
    # producer's job and the Process object holds the exact created handle. Arguments are the same text Start-Process builds
    # from $launchArgs (its -ArgumentList entries joined by single spaces; the profile and executable are pre-quoted above).
    $mo2Start = New-Object System.Diagnostics.ProcessStartInfo
    $mo2Start.FileName = (Join-Path (Get-QaMo2Root) 'ModOrganizer.exe')
    $mo2Start.Arguments = ($launchArgs -join ' ')
    $mo2Start.UseShellExecute = $false
    $mo2Launched = [System.Diagnostics.Process]::Start($mo2Start)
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
      if ($publicationErrors.Count) { throw ($publicationErrors -join '; ') }
      return $g
    }
    Start-Sleep -Milliseconds 500
  }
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
  try {
    if ($script:QaMo2Process -and -not $script:QaMo2Process.HasExited) {
      if ($script:QaOwnedMode) { Assert-QaOwnedControl $script:QaMo2Process 'owned MO2' }
      try {
        if ($script:QaOwnedMode) { [void](Close-QaOwnedMainWindow $script:QaMo2Process 'owned MO2') }
        else { [void]$script:QaMo2Process.CloseMainWindow() }
      } catch { $script:QaCleanupErrors += "MO2 close: $($_.Exception.Message)" }
      if (-not $script:QaMo2Process.WaitForExit(60000)) {
        if ($script:QaOwnedMode) { Assert-QaOwnedControl $script:QaMo2Process 'owned MO2' }
        $script:QaMo2Process.Kill()
        if (-not $script:QaMo2Process.WaitForExit(10000)) { throw 'owned MO2 did not exit after termination' }
      }
    }
  } catch {
    $script:QaCleanupErrors += "MO2 cleanup: $($_.Exception.Message)"
    try {
      if ($script:QaMo2Process -and -not $script:QaMo2Process.HasExited) {
        if ($script:QaOwnedMode -and (Get-QaOwnedProcessState $script:QaMo2Process) -ne 'OWNED') { throw 'owned MO2 ownership is unproven; it was not stopped' }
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

# Runs Probe-Mo2Vfs.ps1 inside MO2's virtual file system and returns the parsed result.
# Under usvfs PowerShell 7 exits silently and module autoloading fails, so the probe runs in Windows PowerShell 5.1 with .NET hashing.
function Invoke-QaVfsProbe([string]$ProfileName, [string[]]$DataPaths, [string]$OutFile, [int]$TimeoutSec = 150) {
  if (@(Get-Process -Name ModOrganizer, SkyrimSE -ErrorAction SilentlyContinue).Count) { throw 'MO2 or the game is already running' }
  $probe = Join-Path $PSScriptRoot 'Probe-Mo2Vfs.ps1'
  if ("$probe$OutFile$($DataPaths -join '')" -match '\s') { throw 'probe, output and Data paths must not contain spaces' }
  $shell = [IO.Path]::Combine($env:WINDIR, 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe')
  $probeArgs = "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File $probe -Out $OutFile -Paths $($DataPaths -join '|')"
  Start-Process -FilePath (Join-Path (Get-QaMo2Root) 'ModOrganizer.exe') -ArgumentList @('-p', "`"$ProfileName`"", 'run', "`"$shell`"", '-a', "`"$probeArgs`"") | Out-Null
  $deadline = (Get-Date).AddSeconds($TimeoutSec)
  while (-not (Test-Path -LiteralPath $OutFile) -and -not (Test-Path -LiteralPath "$OutFile.error") -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 500 }
  $closeDeadline = (Get-Date).AddSeconds(60)
  while (@(Get-Process -Name ModOrganizer -ErrorAction SilentlyContinue).Count -and (Get-Date) -lt $closeDeadline) { Start-Sleep -Milliseconds 500 }
  if (Test-Path -LiteralPath "$OutFile.error") { throw ("VFS probe failed: " + (Get-Content -LiteralPath "$OutFile.error" -Raw)) }
  if (-not (Test-Path -LiteralPath $OutFile)) { throw 'VFS probe produced no output' }
  Get-Content -LiteralPath $OutFile -Raw | ConvertFrom-Json
}
