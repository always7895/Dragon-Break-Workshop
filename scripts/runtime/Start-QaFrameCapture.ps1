[CmdletBinding(DefaultParameterSetName='Capture')]
param(
  [Parameter(Mandatory=$true,ParameterSetName='Capture')][string]$PresentMon,
  [Parameter(Mandatory=$true,ParameterSetName='Capture')][string]$PresentMonSha256,
  [Parameter(Mandatory=$true,ParameterSetName='Capture')][int]$TargetPid,
  [Parameter(Mandatory=$true,ParameterSetName='Capture')][string]$TargetHwnd,
  [Parameter(Mandatory=$true,ParameterSetName='Capture')][string]$CreationFiletime,
  [Parameter(Mandatory=$true,ParameterSetName='Capture')][ValidateRange(60,900)][int]$Seconds,
  [Parameter(Mandatory=$true,ParameterSetName='Capture')][string]$OutputCsv,
  [Parameter(Mandatory=$true,ParameterSetName='Capture')][string]$Receipt,
  [Parameter(Mandatory=$true,ParameterSetName='Capture')][string]$ReadyMarker,
  [Parameter(Mandatory=$true,ParameterSetName='Capture')][string]$Scene,
  [Parameter(Mandatory=$true,ParameterSetName='Capture')][string]$ScenarioHash,
  [Parameter(Mandatory=$true)][ValidatePattern('^ModOps-[0-9a-f]{32}$')][string]$SessionName,
  [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{32}$')][string]$OwnerToken,
  [Parameter(Mandatory=$true)][string]$OwnershipPath,
  [Parameter(Mandatory=$true,ParameterSetName='Cleanup')][switch]$CleanupOwned)
$ErrorActionPreference = 'Stop'
if ($PSVersionTable.PSEdition -ne 'Core') {
  $env:PSModulePath = ((@(Join-Path $PSHOME 'Modules') + ($env:PSModulePath -split ';')) | Where-Object { $_ -and $_ -notmatch '\\PowerShell\\(7[^\\]*\\)?Modules' } | Select-Object -Unique) -join ';'
}
Add-Type -TypeDefinition @'
using System; using System.Runtime.InteropServices;
public static class QaFrameEtw {
 [StructLayout(LayoutKind.Sequential)] struct Wnode {
  public uint BufferSize, ProviderId; public ulong HistoricalContext; public long TimeStamp;
  public Guid Guid; public uint ClientContext, Flags;
 }
 [StructLayout(LayoutKind.Sequential)] struct Properties {
  public Wnode Wnode; public uint BufferSize, MinimumBuffers, MaximumBuffers, MaximumFileSize,
   LogFileMode, FlushTimer, EnableFlags, AgeLimit, NumberOfBuffers, FreeBuffers, EventsLost,
   BuffersWritten, LogBuffersLost, RealTimeBuffersLost;
  public IntPtr LoggerThreadId; public uint LogFileNameOffset, LoggerNameOffset;
 }
 [DllImport("advapi32.dll", CharSet=CharSet.Unicode, EntryPoint="ControlTraceW")]
 static extern uint ControlTrace(ulong handle, string name, IntPtr properties, uint code);
 public static uint Control(string name, uint code) {
  int size=Marshal.SizeOf(typeof(Properties)); int total=size+(name.Length+1)*2+2048;
  IntPtr memory=Marshal.AllocHGlobal(total);
  try {
   Marshal.Copy(new byte[total],0,memory,total);
   Properties p=new Properties(); p.Wnode.BufferSize=(uint)total; p.Wnode.Flags=0x20000;
   p.LoggerNameOffset=(uint)size; p.LogFileNameOffset=(uint)(size+(name.Length+1)*2);
   Marshal.StructureToPtr(p,memory,false);
   return ControlTrace(0,name,memory,code);
  } finally { Marshal.FreeHGlobal(memory); }
 }
}
'@
# This mode has no children. Its owner bounds the process lifetime, including native ControlTrace calls.
if ($CleanupOwned) {
  $cleanup = [ordered]@{status='INVALID';session_name=$SessionName;owner_token=$OwnerToken;query_status=$null;stop_status=$null;verify_status=$null;error=$null}
  try {
    $ownership = Get-Content -LiteralPath $OwnershipPath -Raw -Encoding utf8 | ConvertFrom-Json
    if ($ownership.session_name -cne $SessionName -or $ownership.owner_token -cne $OwnerToken -or
        $ownership.initial_query_status -ne 4201 -or $ownership.schema -cne 'modops.etw-ownership.v1') { throw 'ETW_OWNERSHIP_NOT_PROVEN' }
    $cleanup.query_status = [QaFrameEtw]::Control($SessionName,0)
    if ($cleanup.query_status -eq 0) {
      $cleanup.stop_status = [QaFrameEtw]::Control($SessionName,1)
      if ($cleanup.stop_status -ne 0 -and $cleanup.stop_status -ne 4201) { throw 'ETW_EXACT_STOP_FAILED' }
    } elseif ($cleanup.query_status -ne 4201) { throw 'ETW_EXACT_QUERY_FAILED' }
    $cleanup.verify_status = [QaFrameEtw]::Control($SessionName,0)
    if ($cleanup.verify_status -ne 4201) { throw 'ETW_ABSENCE_NOT_VERIFIED' }
    $cleanup.status = 'PASS'
  } catch { $cleanup.error = $_.Exception.Message }
  $cleanup | ConvertTo-Json -Compress
  if ($cleanup.status -ne 'PASS') { exit 1 }; exit 0
}
$script:StartedUtc = [DateTime]::UtcNow.ToString('o')
$session = $SessionName
$temporary = $OutputCsv + '.' + [guid]::NewGuid().ToString('N') + '.tmp.csv'
$argv = @('--process_id',[string]$TargetPid,'--session_name',$session,'--timed',[string]$Seconds,
  '--terminate_after_timed','--terminate_on_proc_exit','--no_console_stats','--output_file',$temporary,'--v1_metrics')
$native = $null; $errorText = $null; $toolHash = $null; $target = $null; $ready=$null; $readyHash=$null
$ownership = $null; $cleanupNative=$null; $cleanup=$null; $intervalStart=$null; $intervalEnd=$null; $game=$null
try {
  $pm = (Resolve-Path -LiteralPath $PresentMon -ErrorAction Stop).ProviderPath
  $toolHash = (Get-FileHash -LiteralPath $pm -Algorithm SHA256).Hash.ToLowerInvariant()
  if ($toolHash -ne $PresentMonSha256.ToLowerInvariant()) { throw 'PRESENTMON_HASH_MISMATCH' }
  if ((Test-Path -LiteralPath $OutputCsv) -or (Test-Path -LiteralPath $Receipt) -or (Test-Path -LiteralPath $OwnershipPath)) { throw 'FRAME_CAPTURE_OUTPUT_NOT_FRESH' }
  Add-Type -TypeDefinition @'
using System; using System.Runtime.InteropServices;
public static class QaFrameWindow { [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid); }
'@ -ErrorAction SilentlyContinue
  $ready = Get-Content -LiteralPath $ReadyMarker -Raw -Encoding utf8 | ConvertFrom-Json
  if (-not $ready.usable_frame -or $ready.confidence -lt $ready.confidence_threshold -or
      $ready.scenario_sha256 -ne $ScenarioHash -or [int]$ready.target.pid -ne $TargetPid -or
      [string]$ready.target.creation_filetime -ne $CreationFiletime -or [string]$ready.target.hwnd -ne $TargetHwnd) { throw 'FRAME_CAPTURE_READY_MARKER_INVALID' }
  $readyHash = (Get-FileHash -LiteralPath $ReadyMarker -Algorithm SHA256).Hash.ToLowerInvariant()
  $game = [Diagnostics.Process]::GetProcessById($TargetPid)
  [void]$game.Handle # retain the exact process lifetime, not a later PID lookup
  $hwnd = [IntPtr]([Convert]::ToInt64($TargetHwnd,16))
  $target = [ordered]@{pid=$TargetPid;hwnd=$TargetHwnd;creation_filetime=$CreationFiletime}
  $game.Refresh(); $owner=[uint32]0; [void][QaFrameWindow]::GetWindowThreadProcessId($hwnd,[ref]$owner)
  if ($game.HasExited -or $game.StartTime.ToUniversalTime().ToFileTimeUtc().ToString() -ne $CreationFiletime -or
      [IntPtr]$game.MainWindowHandle -ne $hwnd -or $owner -ne [uint32]$TargetPid) { throw 'FRAME_CAPTURE_TARGET_IDENTITY_MISMATCH' }
  . (Join-Path $PSScriptRoot '..\development\Bounded-Native.ps1')
  $initial = [QaFrameEtw]::Control($session,0)
  if ($initial -ne 4201) { throw "ETW_SESSION_NOT_FRESH:$initial" } # never stop a pre-existing collision
  $ownership = [ordered]@{schema='modops.etw-ownership.v1';session_name=$session;owner_token=$OwnerToken;initial_query_status=$initial;target=$target}
  $stream = [IO.File]::Open($OwnershipPath,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::Read)
  try { $bytes=[Text.Encoding]::UTF8.GetBytes(($ownership | ConvertTo-Json -Depth 4)); $stream.Write($bytes,0,$bytes.Length) } finally { $stream.Dispose() }
  $intervalStart = [double][Diagnostics.Stopwatch]::GetTimestamp() / [Diagnostics.Stopwatch]::Frequency
  try {
    $native = Invoke-BoundedNative -FilePath $pm -ArgumentList $argv -TimeoutSeconds ($Seconds + 120) -MaxOutputBytes 1048576 -WorkingDirectory (Split-Path -Parent $pm)
  } finally { $intervalEnd = [double][Diagnostics.Stopwatch]::GetTimestamp() / [Diagnostics.Stopwatch]::Frequency }
  $game.Refresh(); $owner=[uint32]0; [void][QaFrameWindow]::GetWindowThreadProcessId($hwnd,[ref]$owner)
  if ($game.HasExited -or $game.StartTime.ToUniversalTime().ToFileTimeUtc().ToString() -ne $CreationFiletime -or
      [IntPtr]$game.MainWindowHandle -ne $hwnd -or $owner -ne [uint32]$TargetPid) { throw 'FRAME_CAPTURE_TARGET_LIFETIME_CHANGED' }
  if ($native.Reason -ne 'PASS' -or $native.ExitCode -ne 0 -or -not $native.RootProcessExited -or -not $native.ProcessTreeClean -or
      -not (Test-Path -LiteralPath $temporary -PathType Leaf)) { throw "FRAME_CAPTURE_RUNNER_NOT_PASS:$($native.Reason)/$($native.ExitCode)" }
  Move-Item -LiteralPath $temporary -Destination $OutputCsv
} catch { $errorText = $_.Exception.Message }
finally {
  if ($ownership -and (Test-Path -LiteralPath $OwnershipPath -PathType Leaf)) {
    try {
      $ps = Join-Path $env:WINDIR 'System32\WindowsPowerShell\v1.0\powershell.exe'
      $cleanupArgs = @('-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',$PSCommandPath,'-CleanupOwned','-SessionName',$session,'-OwnerToken',$OwnerToken,'-OwnershipPath',$OwnershipPath)
      $cleanupNative = Invoke-BoundedNative -FilePath $ps -ArgumentList $cleanupArgs -TimeoutSeconds 15 -MaxOutputBytes 1048576
      if ($cleanupNative.Reason -ne 'PASS' -or $cleanupNative.ExitCode -ne 0 -or -not $cleanupNative.RootProcessExited -or -not $cleanupNative.ProcessTreeClean) { throw 'ETW_CLEANUP_RUNNER_NOT_PASS' }
      $cleanup = $cleanupNative.Stdout | ConvertFrom-Json
      if ($cleanup.status -ne 'PASS' -or $cleanup.verify_status -ne 4201) { throw 'ETW_ABSENCE_NOT_VERIFIED' }
    } catch { if (-not $errorText) { $errorText=$_.Exception.Message } }
  }
  $csvHash = if (Test-Path -LiteralPath $OutputCsv -PathType Leaf) { (Get-FileHash -LiteralPath $OutputCsv -Algorithm SHA256).Hash.ToLowerInvariant() } else { $null }
  $record = [ordered]@{schema='modops.presentmon-capture.v1';status=if (-not $errorText -and $native -and $native.Reason -eq 'PASS' -and $native.ExitCode -eq 0 -and $native.RootProcessExited -and $native.ProcessTreeClean -and $csvHash -and $cleanup -and $cleanup.status -eq 'PASS') {'PASS'} else {'INVALID'}
    argv=$argv;session_name=$session;seconds=$Seconds;scene=$Scene;scene_basis='scenario/operator provenance; not independently classified';scenario_sha256=$ScenarioHash
    target=$target;ready_marker_path=$ReadyMarker;ready_marker_sha256=$readyHash;ready_marker=$ready
    tool_path=$PresentMon;tool_sha256=$toolHash;csv_path=$OutputCsv;csv_sha256=$csvHash;native_result=$native;error=$errorText
    capture_interval=[ordered]@{clock='windows-qpc-seconds';start_qpc_s=$intervalStart;end_qpc_s=$intervalEnd}
    ownership=$ownership;ownership_path=$OwnershipPath;session_cleanup=$cleanup;cleanup_native_result=$cleanupNative
    started_utc=$script:StartedUtc;finished_utc=[DateTime]::UtcNow.ToString('o')}
  [IO.File]::WriteAllText($Receipt,($record | ConvertTo-Json -Depth 12),[Text.UTF8Encoding]::new($false))
  if ($game) { $game.Dispose() }
  if (Test-Path -LiteralPath $temporary) { Remove-Item -LiteralPath $temporary -Force }
}
if ($errorText) { Write-Error $errorText; exit 1 }
exit 0
