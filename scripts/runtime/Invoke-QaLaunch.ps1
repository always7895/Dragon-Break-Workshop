# One observed game launch through MO2: formal-save check, launch, periodic screenshots, error-dialog capture, optional
# qa_pilot scenarios while the game runs, SKSE/plugin log collection, a clean close of the processes it started, the
# narrow stray-save move and a deterministic verdict (tools/modops.py qa-verdict). Writes result.json and verdict.json
# into -OutDir and exits with the verdict's exit code (0 PASS, 1 FAIL, 3 NEEDS_HUMAN, 4 DEFER).
param(
  [Parameter(Mandatory = $true)][string]$ProfileName,
  [Parameter(Mandatory = $true)][string]$OutDir,
  [int]$ObserveSec = 120,
  [int]$ShotEverySec = 30,
  [int]$DialogLimitSec = 20,
  [string]$FormalSavesBaseline = $env:MODOPS_FORMAL_SAVES_BASELINE,
  [string[]]$Pilot = @(),
  [string[]]$ExpectLoaded = @(),
  [string]$InstallReport,
  [string]$Frames,
  [string]$Scene,
  [switch]$AutoFrames,
  [string]$FramePilot = 't6-stability.json',
  [ValidateRange(60,900)][int]$FrameSeconds = 180,
  [string]$PresentMon = 'E:\Modding\Skyrim\Tools\PresentMon\PresentMon-2.6.0-x64.exe',
  [string]$PresentMonSha256 = 'b2a706bc6ad475749e3b7e3409263aa1e6906d45bdcf993f6dbc0f660188f1af',
  [switch]$KeepRunning,
  [switch]$NoVision,
  [switch]$KeepLogs,
  [string]$TrialReceipt,
  [string]$TrialAdmission,
  [string]$InitialOwnerUtc,
  [string]$InitialOwnerTickMs
)
$ErrorActionPreference = 'Stop'
# Started from PowerShell 7, the inherited PSModulePath points Windows PowerShell at 7's modules and built-in cmdlets such
# as Get-FileHash fail to load (2026-09-26); keep only Windows PowerShell's own module folders.
if ($PSVersionTable.PSEdition -ne 'Core') {
  $env:PSModulePath = ((@(Join-Path $PSHOME 'Modules') + ($env:PSModulePath -split ';')) | Where-Object { $_ -and $_ -notmatch '\\PowerShell\\(7[^\\]*\\)?Modules' } | Select-Object -Unique) -join ';'
}
# Opt-in trial-bound mode (-TrialReceipt, optionally -TrialAdmission): checked before anything else, so a refused combination
# touches neither the old-mode telemetry nor the output folder. Without either parameter every line below behaves as before.
$trialBound = $PSBoundParameters.ContainsKey('TrialReceipt') -or $PSBoundParameters.ContainsKey('TrialAdmission')
$trialHasAdmission = $PSBoundParameters.ContainsKey('TrialAdmission')
if ($trialHasAdmission -and -not $PSBoundParameters.ContainsKey('TrialReceipt')) { throw '-TrialAdmission is valid only together with -TrialReceipt' }
if ($trialBound -and ($AutoFrames -or $Frames -or $KeepRunning)) { throw 'a trial-bound launch cannot be combined with -AutoFrames, -Frames or -KeepRunning' }
# powershell -File passes an array parameter as one string, so '|' also separates entries (update-cycle uses this).
$Pilot = @($Pilot | ForEach-Object { $_ -split '\|' } | Where-Object { $_ })
$ExpectLoaded = @($ExpectLoaded | ForEach-Object { $_ -split '\|' } | Where-Object { $_ })
# A bare scenario name means scripts/runtime/scenarios; a missing file stops here, before the game starts (on 2026-09-27
# relative names resolved against the caller's directory, and every pilot failed only after a full launch).
$Pilot = @($Pilot | ForEach-Object {
  $candidate = if ([IO.Path]::IsPathRooted($_)) { $_ } elseif (Test-Path -LiteralPath $_ -PathType Leaf) { $_ } else { Join-Path $PSScriptRoot "scenarios\$_" }
  if (-not (Test-Path -LiteralPath $candidate -PathType Leaf)) { throw "pilot scenario not found: $_" }
  (Resolve-Path -LiteralPath $candidate).ProviderPath
})
if ($AutoFrames) {
  if (-not $Scene) { throw '-AutoFrames requires an explicit -Scene provenance label' }
  if ($Frames) { throw '-AutoFrames cannot be combined with manual -Frames' }
  $matchingPilot = @($Pilot | Where-Object { [IO.Path]::GetFileName($_) -eq [IO.Path]::GetFileName($FramePilot) })
  if ($matchingPilot.Count -ne 1) { throw "-AutoFrames requires exactly one -Pilot matching -FramePilot $FramePilot" }
  if ((Get-FileHash -LiteralPath $PresentMon -Algorithm SHA256).Hash.ToLowerInvariant() -ne $PresentMonSha256.ToLowerInvariant()) { throw 'pinned PresentMon SHA256 mismatch' }
}
# Idle threshold for the pre-launch gate below: qa_pilot's variable and default; anything but a finite number >= 0 stops here
# (review 2026-09-27: NaN compared false with 0 and skipped the gate).
$idleNeed = 600.0
if ($env:MODOPS_QA_IDLE_S) {
  $parsed = 0.0
  if (-not [double]::TryParse($env:MODOPS_QA_IDLE_S, [Globalization.NumberStyles]::Float, [Globalization.CultureInfo]::InvariantCulture, [ref]$parsed) -or
      [double]::IsNaN($parsed) -or [double]::IsInfinity($parsed) -or $parsed -lt 0) {
    throw "MODOPS_QA_IDLE_S must be a finite number of seconds >= 0, not '$($env:MODOPS_QA_IDLE_S)'"
  }
  $idleNeed = $parsed
}
if (-not $FormalSavesBaseline) { throw 'pass -FormalSavesBaseline or set MODOPS_FORMAL_SAVES_BASELINE: the formal-save check is mandatory' }
. (Join-Path $PSScriptRoot 'SkyrimQa.ps1')
# Owned orchestration (tools/trial_qa_native.py): an internal inherited contract that is ABSENT in every legacy launch. With all
# three variables absent nothing below changes this script's behavior. A partial, malformed or unverifiable contract refuses
# here, before the trial binding, the output folder or any game action. It needs -TrialReceipt (never a legacy unbound launch),
# the exact observation shape (no pilots, frames, keep-running or install report; -KeepLogs) and an OutDir named
# trial-launch-<session>. The producer must prove that it is itself a member of the owned job before trial initialization.
$ownedContract = Get-QaOwnedContract
if ($null -ne $ownedContract) {
  if (-not $PSBoundParameters.ContainsKey('TrialReceipt')) { throw 'the owned-orchestration contract is valid only for a trial-bound launch (-TrialReceipt); refused' }
  if (-not $KeepLogs) { throw 'an owned-orchestration launch requires -KeepLogs; refused' }
  if ($Pilot.Count -or $ExpectLoaded.Count -or $InstallReport -or $Frames -or $Scene -or $AutoFrames -or $KeepRunning) { throw 'an owned-orchestration launch accepts no pilots, expectations, install report, frames or keep-running; refused' }
  $ownedLeaf = [IO.Path]::GetFileName(([string]$OutDir).TrimEnd([char[]]@('\', '/')))
  if (-not [string]::Equals($ownedLeaf, ('trial-launch-' + $ownedContract.session), [StringComparison]::Ordinal)) { throw 'an owned-orchestration launch needs -OutDir named trial-launch-<session id>; refused' }
  Enable-QaOwnedMode $ownedContract
  "owned-job-membership: producer pid $PID is a member of the owned job (short-lived query handle closed)"
}
# Optional PAIRED initial owner authorization (the launcher's observe-once hand-over, passed by tools/modops.py observe-trial-feedback): presence is the
# parameter being bound, so an empty supplied value is not absence. It is valid only inside the verified owned-orchestration contract above; a partial,
# malformed or contract-less pair refuses here, before the trial binding, the output folder or any game action, and with it absent nothing below changes.
function Get-QaInitialOwnerStamp([string]$Utc, [string]$Tick) {
  if ($Utc -cnotmatch '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z\z') { throw '-InitialOwnerUtc must be exactly yyyy-MM-ddTHH:mm:ss.fffZ; refused' }
  if ($Tick -cnotmatch '^(0|[1-9][0-9]{0,19})\z') { throw '-InitialOwnerTickMs must be an unsigned decimal; refused' }
  $moment = [DateTime]::MinValue
  $styles = [Globalization.DateTimeStyles]::AssumeUniversal -bor [Globalization.DateTimeStyles]::AdjustToUniversal
  if (-not [DateTime]::TryParseExact($Utc, "yyyy-MM-dd'T'HH:mm:ss.fff'Z'", [Globalization.CultureInfo]::InvariantCulture, $styles, [ref]$moment)) { throw '-InitialOwnerUtc is not a real UTC time; refused' }
  $ticks = [uint64]0
  if (-not [uint64]::TryParse($Tick, [Globalization.NumberStyles]::None, [Globalization.CultureInfo]::InvariantCulture, [ref]$ticks)) { throw '-InitialOwnerTickMs does not fit 64 bits; refused' }
  return [pscustomobject]@{ Moment = $moment; Ticks = $ticks }
}
# The freshness check of a pair: both clocks within 300 seconds, neither original value in the future (a clock change or a restart). Called only inside the
# trial-bound try block below, so a refusal is recorded by Stop-QaTrialBinding; never after a game was started.
function Assert-QaInitialOwnerFresh($Stamp) {
  $nowUtc = [DateTime]::UtcNow
  $nowTick = [ModOps.SkyrimQaTrialPaths]::TickCount64()
  if ($Stamp.Moment -gt $nowUtc -or $Stamp.Ticks -gt $nowTick) { throw 'OWNER_AUTHORIZATION_INVALID: the initial owner time or uptime lies in the future (a clock change or a restart); refused before the game starts' }
  if (($nowUtc - $Stamp.Moment).TotalMilliseconds -gt 300000 -or ($nowTick - $Stamp.Ticks) -gt 300000) { throw 'OWNER_AUTHORIZATION_EXPIRED: the initial owner authorization is older than 300 seconds; refused before the game starts' }
}
$ownerStamp = $null
$ownerHasUtc = $PSBoundParameters.ContainsKey('InitialOwnerUtc')
$ownerHasTick = $PSBoundParameters.ContainsKey('InitialOwnerTickMs')
if ($ownerHasUtc -or $ownerHasTick) {
  if ($null -eq $ownedContract) { throw '-InitialOwnerUtc and -InitialOwnerTickMs are valid only with the verified owned-orchestration contract; refused' }
  if (-not ($ownerHasUtc -and $ownerHasTick)) { throw '-InitialOwnerUtc and -InitialOwnerTickMs are given together or not at all; refused' }
  $ownerStamp = Get-QaInitialOwnerStamp $InitialOwnerUtc $InitialOwnerTickMs
}
# A completed, bounded sidecar precedes log parsing or game cleanup. Persist the original argv and full runner result.
function Invoke-QaRecordedNative([string]$Name, [string]$FilePath, [string[]]$NativeArgs, [int]$TimeoutSec) {
  # Import locally: this library's StrictMode must not change the caller's existing PowerShell semantics.
  . (Join-Path $PSScriptRoot '..\development\Bounded-Native.ps1')
  $recordPath = Join-Path $OutDir "$Name.native.json"
  if (Test-Path -LiteralPath $recordPath) { throw "fresh native record required: $recordPath" }
  $utf8 = $env:PYTHONUTF8; $io = $env:PYTHONIOENCODING
  try {
    $env:PYTHONUTF8 = '1'; $env:PYTHONIOENCODING = 'utf-8'
    $native = Invoke-BoundedNative -FilePath $FilePath -ArgumentList $NativeArgs -TimeoutSeconds $TimeoutSec -MaxOutputBytes 4194304
  } finally { $env:PYTHONUTF8 = $utf8; $env:PYTHONIOENCODING = $io }
  [IO.File]::WriteAllText($recordPath,([ordered]@{executable=$FilePath;argv=$NativeArgs;timeout_seconds=$TimeoutSec;native_result=$native}|ConvertTo-Json -Depth 12),[Text.UTF8Encoding]::new($false))
  if ($native.Reason -notin @('PASS','NONZERO_EXIT') -or -not $native.RootProcessExited -or -not $native.ProcessTreeClean) {
    throw "native $Name did not finish cleanly: $($native.Reason)/$($native.ExitCode); see $recordPath"
  }
  return $native
}
# ---- Opt-in trial-bound mode (-TrialReceipt/-TrialAdmission). Nothing below is called without those parameters. ----
# Reads are bounded and refuse reparse-point ancestry; every binding is a hash of bytes the script read itself, never a claim of
# a file. The evidence is unsigned and the pre-audit is not a lock: the profile may still change between audit and launch.
# Drive-letter namespace, trial mode only. The fixed P/Invoke type below is declared by the first trial-mode path check of an
# explicit future invocation, never by loading this script. It holds only the documented kernel32 calls QueryDosDeviceW and
# GetDriveTypeW (Microsoft Learn: QueryDosDevice, GetDriveTypeW) and one bounded 32768-char buffer, with no retries, plus GetTickCount64 (an
# unsigned 64-bit Windows uptime in milliseconds) for the optional initial owner authorization clock.
# Environment.TickCount64 does not exist on .NET Framework 4.x and the 32-bit tick count wraps, so neither is used.
function Initialize-QaTrialNative {
  if (-not ('ModOps.SkyrimQaTrialPaths' -as [type])) {
    Add-Type -Namespace ModOps -Name SkyrimQaTrialPaths -MemberDefinition @'
[DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
private static extern uint QueryDosDeviceW(string lpDeviceName, [Out] char[] lpTargetPath, uint ucchMax);
[DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
private static extern uint GetDriveTypeW(string lpRootPathName);
// The MULTI_SZ mappings of a drive name such as C: (no trailing backslash): the first is the current one, the rest are older.
// Null when the call fails or reports a length outside the buffer.
public static string[] Mappings(string device) {
  char[] buffer = new char[32768];
  uint n = QueryDosDeviceW(device, buffer, (uint)buffer.Length);
  if (n == 0 || n > (uint)buffer.Length) { return null; }
  System.Collections.Generic.List<string> list = new System.Collections.Generic.List<string>();
  int start = 0;
  for (int i = 0; i < (int)n; i++) {
    if (buffer[i] == '\0') {
      if (i == start) { break; }
      list.Add(new string(buffer, start, i - start));
      start = i + 1;
    }
  }
  return list.ToArray();
}
// The root passed here must end with a backslash, as the documentation requires.
public static uint DriveType(string root) { return GetDriveTypeW(root); }
[DllImport("kernel32.dll")]
private static extern ulong GetTickCount64();
// Windows uptime in milliseconds as an unsigned 64-bit value: the clock the launcher and tools/modops.py read for the same authorization.
public static ulong TickCount64() { return GetTickCount64(); }
'@
  }
}
# Observed drive-letter mappings, kept only as drift pins: every later query must return the same device or the check refuses.
$script:QaTrialDrivePins = @{}
# The device a local drive letter names, for the one supported shape only: a FIXED drive whose single current DOS mapping is
# \Device\HarddiskVolume<digits>. SUBST (\??\...), network, removable, unknown and multi-mapped drives refuse; nothing is resolved.
function Get-QaTrialDriveDevice([string]$Letter, [string]$What) {
  Initialize-QaTrialNative
  $drive = $Letter.ToUpperInvariant() + ':'
  $maps = [ModOps.SkyrimQaTrialPaths]::Mappings($drive)
  if ($null -eq $maps -or @($maps).Count -ne 1) { throw "$What is on drive ${drive}, whose DOS device mapping cannot be read or is not exactly one mapping" }
  $device = [string](@($maps)[0])
  if ($device -cnotmatch '^\\Device\\HarddiskVolume[0-9]+\z') { throw "$What is on drive ${drive}, which is not a plain fixed-volume mapping (SUBST, network or unmodelled drive refused): $device" }
  if ([ModOps.SkyrimQaTrialPaths]::DriveType($drive + '\') -ne 3) { throw "$What is on drive ${drive}, which is not a fixed drive" }
  if ($script:QaTrialDrivePins.ContainsKey($drive)) {
    if ($script:QaTrialDrivePins[$drive] -cne $device) { throw "drive ${drive} maps to another device than when it was first checked ($What)" }
  } else { $script:QaTrialDrivePins[$drive] = $device }
  return $device
}
# Comparison key only: device plus the validated suffix of an absolute X:\ path. Two letters naming one device give one key. IO
# always keeps the original filesystem path, never this key.
function Get-QaTrialDeviceKey([string]$Full, [string]$What) {
  return ((Get-QaTrialDriveDevice $Full.Substring(0, 1) $What) + $Full.Substring(2))
}
# Re-queries every pinned drive; a changed mapping refuses.
function Assert-QaTrialDrivePins {
  foreach ($drive in @($script:QaTrialDrivePins.Keys)) { [void](Get-QaTrialDriveDevice $drive.Substring(0, 1) 'a bound path') }
}
# Each component of a normalized absolute path must be plain: no ~digit short-name form, trailing dot or space, stream, device
# name, control or wildcard character.
function Assert-QaTrialComponents([string]$Full, [string]$What) {
  if ($Full.Length -le 3) { return }
  foreach ($part in $Full.Substring(3).Split('\')) {
    if (-not (Test-QaTrialSafeName $part) -or $part -match '~[0-9]') { throw "$What has an ambiguous path component '$part': $Full" }
  }
}
# Normalized local drive path for IO. FullPath alone is not identity, so the spelling written is refused when it hides trailing
# dots or spaces, streams or empty components, and the normalized components and the drive's device mapping are checked too.
function Get-QaTrialFullPath([string]$Path, [string]$What) {
  if ([string]::IsNullOrWhiteSpace($Path)) { throw "$What path is empty" }
  if ($Path.IndexOf([char]0) -ge 0) { throw "$What path holds a NUL character" }
  if ($Path.StartsWith('\\') -or $Path.StartsWith('//')) { throw "$What must be a local drive path, not a UNC or device path: $Path" }
  $parts = @($Path -split '[\\/]')
  for ($i = 0; $i -lt $parts.Count; $i++) {
    $part = $parts[$i]
    if ($part -ceq '.' -or $part -ceq '..') { continue }
    if ($part -eq '') {
      if ($i -gt 0 -and $i -eq $parts.Count - 1) { continue }
      throw "$What has an empty path component: $Path"
    }
    if ($i -eq 0 -and $part -match '^[A-Za-z]:$') { continue }
    if ($part.IndexOf(':') -ge 0 -or $part.EndsWith('.') -or $part.EndsWith(' ')) { throw "$What has an ambiguous path component '$part': $Path" }
  }
  $full = [IO.Path]::GetFullPath($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Path))
  if ($full -notmatch '^[A-Za-z]:\\' -or $full.IndexOf(':', 2) -ge 0) { throw "$What must be a plain local drive path: $Path" }
  if ($full.Length -gt 3) { $full = $full.TrimEnd('\') }
  if ($full.Length -gt 240) { throw "$What is longer than 240 characters: $full" }
  Assert-QaTrialComponents $full $What
  [void](Get-QaTrialDeviceKey $full $What)
  return $full
}
# Equal to or below $Root, separator-aware and case-insensitive.
function Test-QaTrialUnder([string]$Path, [string]$Root) {
  $p = $Path.TrimEnd('\'); $r = $Root.TrimEnd('\')
  return ([string]::Equals($p, $r, [StringComparison]::OrdinalIgnoreCase) -or $p.StartsWith($r + '\', [StringComparison]::OrdinalIgnoreCase))
}
# The same tests on the device keys of two absolute paths, so two drive letters of one device cannot evade them.
function Test-QaTrialUnderDev([string]$Path, [string]$Root) { return (Test-QaTrialUnder (Get-QaTrialDeviceKey $Path 'a compared path') (Get-QaTrialDeviceKey $Root 'a compared path')) }
function Test-QaTrialOverlapDev([string]$A, [string]$B) { return ((Test-QaTrialUnderDev $A $B) -or (Test-QaTrialUnderDev $B $A)) }
# The path and every existing ancestor must be a plain file or folder, not a reparse point. Only a missing path counts as absent;
# metadata that cannot be read refuses.
function Assert-QaTrialPlainPath([string]$Full, [string]$What) {
  $p = $Full
  while ($p) {
    $attributes = $null
    try { $attributes = [IO.File]::GetAttributes($p) }
    catch {
      $inner = $_.Exception
      while ($inner.InnerException) { $inner = $inner.InnerException }
      if ($inner -isnot [IO.FileNotFoundException] -and $inner -isnot [IO.DirectoryNotFoundException]) { throw "$What metadata cannot be read (${p}): $($inner.Message)" }
    }
    if ($null -ne $attributes -and ($attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw "$What is or lies below a reparse point: $p" }
    $parent = [IO.Path]::GetDirectoryName($p)
    if (-not $parent -or $parent -eq $p) { break }
    $p = $parent
  }
}
# One existing file or folder that is not itself a reparse point; unreadable metadata refuses.
function Assert-QaTrialNotLink([string]$Path, [string]$What) {
  try { $attributes = [IO.File]::GetAttributes($Path) }
  catch { throw "$What metadata cannot be read (${Path}): $($_.Exception.Message)" }
  if (($attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw "$What is a reparse point: $Path" }
}
# The profile folder must exist exactly once under profiles\, spelled exactly as -ProfileName: a case-colliding sibling or another
# spelling would let the launch and the audited receipt name different folders. Re-run before the output folder, the audit and
# the binding; not a lock.
function Assert-QaTrialProfileSpelling([string]$Mo2, [string]$Name) {
  if (-not (Test-QaTrialSafeName $Name) -or $Name -match '~[0-9]') { throw "-ProfileName is not a safe plain profile name: $Name" }
  $profilesDir = Join-Path $Mo2 'profiles'
  Assert-QaTrialPlainPath $profilesDir 'profiles folder'
  if (-not [IO.Directory]::Exists($profilesDir)) { throw "the profiles folder does not exist: $profilesDir" }
  $insensitive = 0; $exact = 0
  foreach ($entry in [IO.Directory]::GetFileSystemEntries($profilesDir)) {
    $leaf = [IO.Path]::GetFileName($entry)
    if ([string]::Equals($leaf, $Name, [StringComparison]::OrdinalIgnoreCase)) { $insensitive++ }
    if ([string]::Equals($leaf, $Name, [StringComparison]::Ordinal)) { $exact++ }
  }
  if ($insensitive -ne 1 -or $exact -ne 1) { throw "the profile folder spelling is ambiguous or differs from -ProfileName (case-insensitive matches $insensitive, exact matches ${exact}): $Name" }
  $profileDir = Join-Path $profilesDir $Name
  if (-not [IO.Directory]::Exists($profileDir)) { throw "the profile is not a folder: $profileDir" }
  Assert-QaTrialPlainPath $profileDir 'profile folder'
}
function Read-QaTrialFile([string]$Path, [long]$Limit, [string]$What, [bool]$CheckLinks = $true) {
  if ($CheckLinks) { Assert-QaTrialPlainPath $Path $What }
  if (-not [IO.File]::Exists($Path)) { throw "$What is not a file: $Path" }
  $stream = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
  try {
    if ($stream.Length -gt $Limit) { throw "$What is larger than $Limit bytes: $Path" }
    $buffer = New-Object byte[] ([int]$stream.Length)
    $offset = 0
    while ($offset -lt $buffer.Length) {
      $n = $stream.Read($buffer, $offset, $buffer.Length - $offset)
      if ($n -le 0) { throw "$What changed while it was read: $Path" }
      $offset += $n
    }
    if ($stream.ReadByte() -ne -1) { throw "$What changed while it was read: $Path" }
    return ,$buffer
  } finally { $stream.Dispose() }
}
function Get-QaTrialSha256([byte[]]$Bytes) {
  $sha = [Security.Cryptography.SHA256]::Create()
  try { return ([BitConverter]::ToString($sha.ComputeHash($Bytes)) -replace '-', '').ToLowerInvariant() } finally { $sha.Dispose() }
}
# Strict UTF-8 JSON whose root is an object (a root array would be unrolled by Windows PowerShell).
function ConvertFrom-QaTrialJson([byte[]]$Bytes, [string]$What) {
  $skip = 0
  if ($Bytes.Length -ge 3 -and $Bytes[0] -eq 0xEF -and $Bytes[1] -eq 0xBB -and $Bytes[2] -eq 0xBF) { $skip = 3 }
  try { $text = (New-Object System.Text.UTF8Encoding($false, $true)).GetString($Bytes, $skip, $Bytes.Length - $skip) }
  catch { throw "$What is not valid UTF-8" }
  $trimmed = $text.TrimStart()
  if (-not $trimmed.Length -or $trimmed[0] -ne '{') { throw "$What is not a JSON object" }
  try { $doc = $trimmed | ConvertFrom-Json } catch { throw "$What is not valid JSON: $($_.Exception.Message)" }
  if ($doc -isnot [pscustomobject]) { throw "$What is not a JSON object" }
  return $doc
}
function Test-QaTrialSafeName([string]$Name) {
  if ([string]::IsNullOrEmpty($Name) -or $Name -ne $Name.Trim() -or $Name.EndsWith('.') -or $Name -eq '.' -or $Name -eq '..') { return $false }
  if ($Name -match '[\x00-\x1f\\/:*?"<>|]') { return $false }
  if ($Name -match '^(?i:con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$') { return $false }
  return $true
}
# The bundled code this launch relies on, by bytes only (never imported or executed here): every top-level tools\*.py (so every
# toolkit_sibling module modops.py can load), this script, SkyrimQa.ps1, Bounded-Native.ps1 and the pilot and vision sources.
# At most 64 files, 32 MiB each and 64 MiB together; a required file missing, a link or an aggregate overflow refuses. Keyed by
# the path relative to the checkout, in a stable ordinal order. This binds the known file set, not the authenticity of Python,
# .NET, the OS or site-packages, and does not make the run hermetic.
function Get-QaTrialToolkitHashes([string]$Checkout) {
  $required = @('modops.py', 'nexus_mcp.py', 'semantic_patch.py', 'candidate_sources.py', 'candidate_research.py', 'candidate_review.py', 'trial_localization.py', 'artifact_intake.py',
    'localization_binary.py', 'localization_inline.py', 'localization_inline_intent.py', 'generation_native.py', 'generation_output.py', 'generation_execution.py', 'generation_package.py',
    'native_admission.py', 'native_archive.py', 'native_intent.py', 'admission_continuation.py', 'font_coverage.py')
  $folders = @($Checkout, (Join-Path $Checkout 'tools'), (Join-Path $Checkout 'scripts\runtime'), (Join-Path $Checkout 'scripts\development'))
  foreach ($folder in $folders) {
    if (-not [IO.Directory]::Exists($folder)) { throw "the toolkit folder is missing: $folder" }
    Assert-QaTrialPlainPath $folder 'toolkit folder'
  }
  $toolsDir = Join-Path $Checkout 'tools'
  $found = @{}
  foreach ($file in [IO.Directory]::GetFiles($toolsDir)) {
    $leaf = [IO.Path]::GetFileName($file)
    if ([string]::Equals([IO.Path]::GetExtension($leaf), '.py', [StringComparison]::OrdinalIgnoreCase)) {
      if ($found.ContainsKey($leaf)) { throw "the toolkit folder holds two top-level .py names that differ only in case: tools\$leaf" }
      $found[$leaf] = $leaf
    }
  }
  foreach ($name in $required) {
    if (-not $found.ContainsKey($name)) { throw "the toolkit file tools\$name is missing" }
    if (-not [string]::Equals([string]$found[$name], $name, [StringComparison]::Ordinal)) { throw "the toolkit file tools\$name exists only with another spelling: tools\$($found[$name])" }
  }
  $names = [string[]]@($found.Keys)
  [Array]::Sort($names, [StringComparer]::Ordinal)
  $entries = @()
  foreach ($name in $names) { $entries += @{ rel = "tools/$name"; full = (Join-Path $toolsDir $name) } }
  $entries += @{ rel = 'scripts/runtime/Invoke-QaLaunch.ps1'; full = $script:QaLaunchScriptPath }
  foreach ($runtime in 'SkyrimQa.ps1', 'qa_pilot.py', 'qa_vision.py') { $entries += @{ rel = "scripts/runtime/$runtime"; full = (Join-Path $Checkout "scripts\runtime\$runtime") } }
  $entries += @{ rel = 'scripts/development/Bounded-Native.ps1'; full = (Join-Path $Checkout 'scripts\development\Bounded-Native.ps1') }
  if ($entries.Count -gt 64) { throw "the toolkit holds more than 64 bound files ($($entries.Count))" }
  $out = [ordered]@{}
  $total = 0L
  foreach ($entry in $entries) {
    Assert-QaTrialNotLink $entry.full "toolkit file $($entry.rel)"
    $bytes = Read-QaTrialFile $entry.full 32MB "toolkit file $($entry.rel)" $false
    $total += $bytes.Length
    if ($total -gt 64MB) { throw 'the bound toolkit files exceed 64 MiB together' }
    $out[$entry.rel] = [ordered]@{ path = $entry.full; bytes = $bytes.Length; sha256 = (Get-QaTrialSha256 $bytes) }
  }
  return $out
}
# Every opt-in guard that needs no output folder; throws, creating nothing. Returns the facts the later steps bind. The path
# guards below compare device keys (see Get-QaTrialDeviceKey) and keep the normalized filesystem paths for IO and evidence.
function Initialize-QaTrialBinding {
  Initialize-QaTrialNative
  $t = [ordered]@{}
  $mo2Setting = Get-QaMo2Root
  if ($mo2Setting -notmatch '^[A-Za-z]:[\\/]') { throw 'the configured MO2 root must be an absolute local drive path' }
  $mo2 = Get-QaTrialFullPath $mo2Setting 'MO2 root'
  Assert-QaTrialPlainPath $mo2 'MO2 root'
  if (-not [IO.Directory]::Exists($mo2)) { throw "the configured MO2 root is not a folder: $mo2" }
  $t.mo2_root = $mo2
  # U1 (S5a-0a): a pending launch-restore marker in this MO2 instance refuses a legacy trial-bound launch, before any output folder exists.
  $pendingMarker = Join-Path $mo2 'modops\launch-restore-pending.json'
  if ((Test-Path -LiteralPath $pendingMarker) -or $null -ne (Get-Item -LiteralPath $pendingMarker -Force -ErrorAction SilentlyContinue)) { throw "a launch-restore marker is pending in $mo2 (AUTOPILOT_LAUNCH_RESTORE_PENDING); only the owner-started recovery clears it; refused" }
  $gameData = Get-ModOpsSetting 'MODOPS_GAME_DATA' 'game_data'
  if (-not $gameData -or $gameData -notmatch '^[A-Za-z]:[\\/]') { throw 'trial-bound mode needs the configured MODOPS_GAME_DATA / game_data (an absolute local path) to know the game root' }
  $gameRoot = [IO.Path]::GetDirectoryName((Get-QaTrialFullPath $gameData 'game data setting'))
  if (-not $gameRoot) { throw 'the configured game data folder has no parent to use as the game root' }
  Assert-QaTrialPlainPath $gameRoot 'game root'
  # Profile name: spelled exactly like the one existing plain profile folder of this MO2 instance (no case-insensitive pick).
  Assert-QaTrialProfileSpelling $mo2 $ProfileName
  $profilesDir = Join-Path $mo2 'profiles'
  $trialProfileDir = Join-Path $profilesDir $ProfileName
  # Receipt: exactly <mo2>\modops\new-installs\<12 hex>\receipt.json of this MO2 instance, as audit-new-trial requires.
  $receiptFull = Get-QaTrialFullPath $TrialReceipt 'trial receipt'
  $idDir = [IO.Path]::GetDirectoryName($receiptFull)
  $installId = [IO.Path]::GetFileName($idDir)
  $installsDir = Join-Path $mo2 'modops\new-installs'
  if ([IO.Path]::GetFileName($receiptFull) -cne 'receipt.json' -or $installId -cnotmatch '^[0-9a-f]{12}$' -or -not [string]::Equals([IO.Path]::GetDirectoryName($idDir), $installsDir, [StringComparison]::OrdinalIgnoreCase)) {
    throw "-TrialReceipt must be <MO2 root>\modops\new-installs\<installation id>\receipt.json of the configured MO2 root: $receiptFull"
  }
  $receiptBytes = Read-QaTrialFile $receiptFull 16MB 'trial receipt'
  $t.receipt = [ordered]@{ path = $receiptFull; bytes = $receiptBytes.Length; sha256 = (Get-QaTrialSha256 $receiptBytes); install_id = $installId; raw = $receiptBytes }
  $t.admission = $null
  if ($trialHasAdmission) {
    $admissionFull = Get-QaTrialFullPath $TrialAdmission 'trial admission'
    $admissionBytes = Read-QaTrialFile $admissionFull 16MB 'trial admission'
    $t.admission = [ordered]@{ path = $admissionFull; bytes = $admissionBytes.Length; sha256 = (Get-QaTrialSha256 $admissionBytes) }
  }
  # Formal-save baseline: the exact bytes now, again after the formal pre-check and after the audit. Its roots must be plain,
  # distinct and must cover every save scope that is not this trial; a gap is a refusal, never an automatic baseline change.
  $baselineFull = Get-QaTrialFullPath $FormalSavesBaseline 'formal-save baseline'
  $baselineBytes = Read-QaTrialFile $baselineFull 32MB 'formal-save baseline'
  $t.baseline = [ordered]@{ path = $baselineFull; bytes = $baselineBytes.Length; sha256 = (Get-QaTrialSha256 $baselineBytes) }
  $base = ConvertFrom-QaTrialJson $baselineBytes 'formal-save baseline'
  if ($base.roots -isnot [array] -or -not $base.roots.Count) { throw 'the formal-save baseline lists no roots' }
  $roots = @(); $seenRoots = @{}
  foreach ($rawRoot in $base.roots) {
    if ($rawRoot -isnot [string] -or $rawRoot -notmatch '^[A-Za-z]:\\') { throw "a formal-save baseline root is not an absolute local drive path: $rawRoot" }
    $root = Get-QaTrialFullPath $rawRoot 'formal-save baseline root'
    if (-not [string]::Equals($root, $rawRoot.TrimEnd('\'), [StringComparison]::OrdinalIgnoreCase) -and $rawRoot.Length -gt 3) { throw "a formal-save baseline root is not in its plain normalized spelling: $rawRoot" }
    $rootKey = (Get-QaTrialDeviceKey $root 'formal-save baseline root').ToLowerInvariant()
    if ($seenRoots.ContainsKey($rootKey)) { throw "the formal-save baseline lists a root twice: $root" }
    $seenRoots[$rootKey] = $true
    Assert-QaTrialPlainPath $root 'formal-save baseline root'
    $roots += $root
  }
  $trialSaves = Join-Path $trialProfileDir 'saves'
  foreach ($root in $roots) {
    if (Test-QaTrialUnderDev $trialSaves $root) { throw "the formal-save baseline covers the trial's own saves folder ($root); a trial profile must not be a protected formal-save scope" }
  }
  # The exact scope enumerated here, no more: the global Saves folder (present or not), every existing immediate __MO_Saves*
  # folder of My Games and the saves folder of every existing profile except this one. Nothing else is claimed to be covered.
  $myGames = Get-QaTrialFullPath (Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'My Games\Skyrim Special Edition') 'My Games folder'
  Assert-QaTrialPlainPath $myGames 'My Games folder'
  $required = @((Join-Path $myGames 'Saves'))
  if ([IO.Directory]::Exists($myGames)) {
    foreach ($dir in [IO.Directory]::GetDirectories($myGames)) {
      $leaf = [IO.Path]::GetFileName($dir)
      if (-not $leaf.StartsWith('__mo_saves', [StringComparison]::OrdinalIgnoreCase)) { continue }
      if (-not (Test-QaTrialSafeName $leaf) -or $leaf -match '~[0-9]') { throw "a My Games save folder has an ambiguous spelling: $dir" }
      Assert-QaTrialPlainPath $dir 'My Games save folder'
      $required += $dir
    }
  }
  foreach ($dir in [IO.Directory]::GetDirectories($profilesDir)) {
    $leaf = [IO.Path]::GetFileName($dir)
    if ([string]::Equals($leaf, $ProfileName, [StringComparison]::Ordinal)) { continue }
    if (-not (Test-QaTrialSafeName $leaf) -or $leaf -match '~[0-9]') { throw "a profile folder has an ambiguous spelling: $dir" }
    $saves = Join-Path $dir 'saves'
    if ([IO.Directory]::Exists($saves)) {
      Assert-QaTrialPlainPath $saves 'profile saves folder'
      $required += $saves
    }
  }
  foreach ($need in $required) {
    $covered = $false
    foreach ($root in $roots) { if (Test-QaTrialUnderDev $need $root) { $covered = $true; break } }
    if (-not $covered) { throw "the formal-save baseline does not cover $need; refusing a trial-bound launch rather than widening the baseline" }
  }
  # Scenarios: at most 32, 1 MiB each, no two with the same pilot-<stem> output folder.
  if ($Pilot.Count -gt 32) { throw 'a trial-bound launch accepts at most 32 scenarios' }
  $stems = @{}; $scenarios = @()
  foreach ($scenario in $Pilot) {
    $scenarioFull = Get-QaTrialFullPath $scenario 'pilot scenario'
    $scenarioBytes = Read-QaTrialFile $scenarioFull 1MB 'pilot scenario'
    $stem = [IO.Path]::GetFileNameWithoutExtension($scenarioFull)
    if ($stems.ContainsKey($stem.ToLowerInvariant())) { throw "two pilot scenarios share the output stem $stem; their pilot-<stem> folders would collide" }
    $stems[$stem.ToLowerInvariant()] = $true
    $scenarios += [ordered]@{ path = $scenarioFull; sha256 = (Get-QaTrialSha256 $scenarioBytes); output_stem = $stem }
  }
  $t.scenarios = $scenarios
  # Output folder: absent or empty and plain, with an existing plain parent, and nowhere near protected data or inputs.
  $out = Get-QaTrialFullPath $OutDir 'OutDir'
  Assert-QaTrialPlainPath $out 'OutDir'
  $outParent = [IO.Path]::GetDirectoryName($out)
  if (-not $outParent -or -not [IO.Directory]::Exists($outParent)) { throw "the parent of OutDir must already exist: $out" }
  if ([IO.File]::Exists($out)) { throw "OutDir is a file: $out" }
  if ([IO.Directory]::Exists($out) -and @([IO.Directory]::GetFileSystemEntries($out)).Count) { throw 'launch output directory must be fresh and empty' }
  $checkout = Get-QaTrialFullPath (Join-Path $PSScriptRoot '..\..') 'toolkit checkout'
  $scriptsDir = Get-QaTrialFullPath (Join-Path $PSScriptRoot '..') 'toolkit scripts folder'
  # The complete ancestry of every toolkit root must be plain before any protected-root comparison or output folder is made.
  foreach ($toolkitRoot in @($checkout, $scriptsDir, (Join-Path $checkout 'tools'), (Join-Path $checkout 'scripts\runtime'), (Join-Path $checkout 'scripts\development'))) {
    Assert-QaTrialPlainPath $toolkitRoot 'toolkit folder'
  }
  $guarded = @($mo2, $gameRoot, $myGames, $scriptsDir, (Join-Path $checkout 'tools')) + $roots
  foreach ($tree in $guarded) {
    if (Test-QaTrialOverlapDev $out $tree) { throw "OutDir overlaps protected data or toolkit code ($tree): $out" }
  }
  if (Test-QaTrialUnderDev $checkout $out) { throw "OutDir is, or contains, the checkout root: $out" }
  $inputPaths = @($receiptFull, $baselineFull) + @($scenarios | ForEach-Object { $_.path })
  if ($t.admission) { $inputPaths += $t.admission.path }
  foreach ($inputPath in $inputPaths) {
    if (Test-QaTrialUnderDev $inputPath $out) { throw "OutDir would hold an input file: $inputPath" }
  }
  $t.out_dir = $out
  $t.checkout = $checkout
  $t.toolkit = Get-QaTrialToolkitHashes $checkout
  return $t
}
# Re-reads the bound inputs; any changed byte refuses, and so does a changed drive mapping. -Full adds receipt, admission,
# scenarios and the toolkit set (exact key-set equality: an added or removed file refuses too). Not a lock.
function Assert-QaTrialInputsUnchanged([System.Collections.IDictionary]$T, [string]$Stage, [bool]$Full) {
  Assert-QaTrialDrivePins
  $items = @(@{ label = 'formal-save baseline'; path = $T.baseline.path; limit = 32MB; sha = $T.baseline.sha256 })
  if ($Full) {
    $items += @{ label = 'trial receipt'; path = $T.receipt.path; limit = 16MB; sha = $T.receipt.sha256 }
    if ($T.admission) { $items += @{ label = 'trial admission'; path = $T.admission.path; limit = 16MB; sha = $T.admission.sha256 } }
    foreach ($scenario in $T.scenarios) { $items += @{ label = 'pilot scenario'; path = $scenario.path; limit = 1MB; sha = $scenario.sha256 } }
  }
  foreach ($item in $items) {
    if ((Get-QaTrialSha256 (Read-QaTrialFile $item.path $item.limit $item.label)) -cne $item.sha) { throw "the $($item.label) changed ${Stage}: $($item.path)" }
  }
  if ($Full) {
    $now = Get-QaTrialToolkitHashes $T.checkout
    if ($now.Count -ne $T.toolkit.Count) { throw "the set of bound toolkit files changed ${Stage}" }
    foreach ($key in $T.toolkit.Keys) {
      if (-not $now.Contains($key)) { throw "the toolkit file $key is gone ${Stage}" }
      if ($now[$key].sha256 -cne $T.toolkit[$key].sha256) { throw "the toolkit file $key changed ${Stage}" }
    }
    foreach ($key in $now.Keys) {
      if (-not $T.toolkit.Contains($key)) { throw "the toolkit file $key appeared ${Stage}" }
    }
  }
}
# Exact comparisons for parsed JSON: ConvertFrom-Json values are compared only when they have the expected scalar type, so an
# array, boolean, number or object can never pass through PowerShell's coercing -eq / -cne.
function Test-QaTrialString($Value, [string]$Expected) { return ($Value -is [string] -and [string]::Equals($Value, $Expected, [StringComparison]::Ordinal)) }
# A nonnegative integral JSON number (Int32 or Int64 only: no boolean, float, decimal, string or array) equal to $Expected.
function Test-QaTrialInteger($Value, [long]$Expected) { return (($Value -is [int] -or $Value -is [long]) -and $Value -ge 0 -and [long]$Value -eq $Expected) }
# The value of the one input-map key equal to $Path (case-insensitive, as Windows paths); two matching keys are ambiguous and refuse.
function Get-QaTrialReportInput($Report, [string]$Path) {
  if ($Report.inputs -isnot [pscustomobject]) { return $null }
  $matched = @()
  foreach ($property in $Report.inputs.PSObject.Properties) {
    if ([string]::Equals($property.Name, $Path, [StringComparison]::OrdinalIgnoreCase)) { $matched += , $property }
  }
  if ($matched.Count -gt 1) { throw "the pre-audit report inputs name $Path more than once" }
  if ($matched.Count -eq 0) { return $null }
  $value = $matched[0].Value
  if ($value -isnot [string]) { throw "the pre-audit report input for $Path is not a string" }
  return $value
}
# The bounded, recorded audit-new-trial of the exact receipt (and admission) in this MO2 instance, then every binding check.
# Returns the binding to publish and the audit's profile-file hashes for the list comparison.
function Invoke-QaTrialPreaudit([System.Collections.IDictionary]$T, [string]$Python, [string]$Modops) {
  Assert-QaTrialProfileSpelling $T.mo2_root $ProfileName
  Assert-QaTrialInputsUnchanged $T 'after the formal-save pre-check' $false
  $reportPath = Join-Path $OutDir 'trial-preaudit.json'
  $recordPath = Join-Path $OutDir 'trial-preaudit.native.json'
  if (Test-Path -LiteralPath $reportPath) { throw "fresh pre-audit report required: $reportPath" }
  $auditArgs = @('-B', $Modops, '--mo2', $T.mo2_root, '--report', $reportPath, 'audit-new-trial', '--target-mo2', $T.mo2_root, '--receipt', $T.receipt.path)
  if ($T.admission) { $auditArgs += @('--admission', $T.admission.path) }
  $native = Invoke-QaRecordedNative -Name 'trial-preaudit' -FilePath $Python -NativeArgs $auditArgs -TimeoutSec 900
  if ($native.Reason -ne 'PASS' -or $native.ExitCode -ne 0) { throw "the pre-audit did not exit 0 (reason $($native.Reason), exit $($native.ExitCode)); see $recordPath" }
  $reportBytes = Read-QaTrialFile $reportPath 16MB 'pre-audit report'
  $report = ConvertFrom-QaTrialJson $reportBytes 'pre-audit report'
  if (-not (Test-QaTrialString $report.schema 'modops.stage-report.v1') -or -not (Test-QaTrialString $report.stage 'audit-new-trial') -or -not (Test-QaTrialString $report.status 'PASS')) { throw 'the pre-audit report is not a PASS stage report of audit-new-trial' }
  # The nested audit is a flat property of the report, not the report itself.
  $audit = $report.audit
  if ($audit -isnot [pscustomobject] -or -not (Test-QaTrialString $audit.schema 'modops.new-trial-audit.v1') -or -not (Test-QaTrialString $audit.result 'PASS')) { throw 'the pre-audit report holds no PASS modops.new-trial-audit.v1' }
  foreach ($flag in 'accepted', 'runtime_ready', 'authorizes_write') {
    if ($audit.$flag -isnot [bool] -or $audit.$flag) { throw "the audit's $flag is not false" }
  }
  $bound = $audit.receipt
  if ($bound -isnot [pscustomobject] -or $bound.path -isnot [string] -or -not [string]::Equals($bound.path, $T.receipt.path, [StringComparison]::OrdinalIgnoreCase) -or
      -not (Test-QaTrialInteger $bound.bytes $T.receipt.bytes) -or -not (Test-QaTrialString $bound.sha256 $T.receipt.sha256) -or -not (Test-QaTrialString $bound.install_id $T.receipt.install_id)) {
    throw 'the audit did not bind this exact receipt (path, bytes, SHA256, installation id)'
  }
  if (-not (Test-QaTrialString (Get-QaTrialReportInput $report $T.receipt.path) $T.receipt.sha256)) { throw 'the pre-audit report inputs do not bind the receipt bytes' }
  if ($T.admission) {
    if (-not (Test-QaTrialString (Get-QaTrialReportInput $report $T.admission.path) $T.admission.sha256)) { throw 'the pre-audit report inputs do not bind the admission bytes' }
    if ($audit.generated_loose_intent -isnot [pscustomobject] -or -not (Test-QaTrialString $audit.generated_loose_intent.admission_sha256 $T.admission.sha256)) { throw 'the audit intent digest is not this admission' }
  }
  if ($audit.profile -isnot [pscustomobject] -or $audit.profile.sha256 -isnot [pscustomobject]) { throw 'the audit holds no profile file hash map' }
  $auditProfile = @{}
  foreach ($property in $audit.profile.sha256.PSObject.Properties) {
    if ($property.Value -isnot [string] -or $property.Value -cnotmatch '^[0-9a-f]{64}$') { throw "the audit profile hash of $($property.Name) is malformed" }
    if ($auditProfile.ContainsKey($property.Name.ToLowerInvariant())) { throw "the audit profile hash map names $($property.Name) twice" }
    $auditProfile[$property.Name.ToLowerInvariant()] = $property.Value
  }
  foreach ($required in 'modlist.txt', 'plugins.txt', 'loadorder.txt') {
    if (-not $auditProfile.ContainsKey($required)) { throw "the audit profile hash map has no $required" }
  }
  # Nothing may have changed while the audit ran; only then is the receipt's profile identity taken from its exact bytes.
  Assert-QaTrialInputsUnchanged $T 'after the pre-audit' $true
  $receiptDoc = ConvertFrom-QaTrialJson $T.receipt.raw 'trial receipt'
  $receiptProfile = $receiptDoc.profile
  if ($receiptProfile -isnot [pscustomobject] -or $receiptProfile.name -isnot [string] -or $receiptProfile.dir_id -isnot [array] -or $receiptProfile.dir_id.Count -ne 2) { throw 'the receipt holds no profile name and dir_id' }
  foreach ($idPart in $receiptProfile.dir_id) {
    if ($idPart -isnot [int] -and $idPart -isnot [long] -and $idPart -isnot [decimal] -and $idPart -isnot [double]) { throw 'the receipt profile dir_id is not two numbers' }
  }
  # Exact ordinal spelling: the receipt's profile name, -ProfileName and the one profile folder must be the same string.
  if (-not [string]::Equals($receiptProfile.name, $ProfileName, [StringComparison]::Ordinal)) { throw "the receipt's profile is $($receiptProfile.name), not exactly -ProfileName $ProfileName" }
  Assert-QaTrialProfileSpelling $T.mo2_root $ProfileName
  if ($null -ne $receiptDoc.install_id -and -not (Test-QaTrialString $receiptDoc.install_id $T.receipt.install_id)) { throw 'the receipt names another installation id than its folder' }
  $recordBytes = Read-QaTrialFile $recordPath 64MB 'pre-audit native record'
  $admissionBinding = $null
  if ($T.admission) { $admissionBinding = [ordered]@{ path = $T.admission.path; bytes = $T.admission.bytes; sha256 = $T.admission.sha256 } }
  $scenarioRows = @($T.scenarios | ForEach-Object { [ordered]@{ path = $_.path; sha256 = $_.sha256; output_stem = $_.output_stem } })
  $binding = [ordered]@{
    schema = 'modops.qa-trial-binding.v1'
    mo2_root = $T.mo2_root
    receipt = [ordered]@{ path = $T.receipt.path; bytes = $T.receipt.bytes; sha256 = $T.receipt.sha256; install_id = $T.receipt.install_id }
    profile = [ordered]@{ name = $receiptProfile.name; dir_id = @($receiptProfile.dir_id) }
    admission = $admissionBinding
    audit_report = [ordered]@{ path = $reportPath; bytes = $reportBytes.Length; sha256 = (Get-QaTrialSha256 $reportBytes) }
    native_record = [ordered]@{ path = $recordPath; sha256 = (Get-QaTrialSha256 $recordBytes) }
    formal_baseline = [ordered]@{ path = $T.baseline.path; bytes = $T.baseline.bytes; sha256 = $T.baseline.sha256 }
    scenarios = $scenarioRows
    toolkit = $T.toolkit
    profile_lists_match_audit = $false
    runtime_ready = $false
    accepted = $false
    authorizes_write = $false
    note = 'unsigned local evidence: the hashes bind bytes this script read, not their authenticity; the pre-audit is not a lock, so the trial profile may change between the audit and the launch; the toolkit hashes bind the listed bundled files only, not Python, .NET, the OS or site-packages, and the run is not hermetic'
  }
  return [ordered]@{ binding = $binding; audit_profile = $auditProfile }
}
# The lists this launch is about to test must be the lists the audit passed (archives.txt only when absent in both).
function Assert-QaTrialListBinding([System.Collections.IDictionary]$Lists, [hashtable]$AuditProfile, [string]$ProfileDir) {
  foreach ($name in 'modlist.txt', 'plugins.txt', 'loadorder.txt') {
    if (-not $Lists.Contains($name)) { throw "the profile has no $name to compare with the audit" }
    if (-not $AuditProfile.ContainsKey($name)) { throw "the audit has no $name" }
    if ($Lists[$name] -cne $AuditProfile[$name]) { throw "profile $name differs from the audited bytes" }
  }
  if ($Lists.Contains('archives.txt') -ne $AuditProfile.ContainsKey('archives.txt')) { throw 'archives.txt exists in only one of the profile and the audit' }
  if ($Lists.Contains('archives.txt') -and $Lists['archives.txt'] -cne $AuditProfile['archives.txt']) { throw 'profile archives.txt differs from the audited bytes' }
  if ($AuditProfile.ContainsKey('settings.ini')) {
    $ini = Join-Path $ProfileDir 'settings.ini'
    if (-not (Test-Path -LiteralPath $ini -PathType Leaf)) { throw 'profile settings.ini is gone since the audit' }
    if ((Get-FileHash -LiteralPath $ini -Algorithm SHA256).Hash.ToLowerInvariant() -cne $AuditProfile['settings.ini']) { throw 'profile settings.ini differs from the audited bytes' }
  }
}
# S5a-1 (no caller yet; the automated mode of S5a-2b is the first): the seven audit codes that do not stop the launch of a trial profile
# (AGENTS.md, Autonomy amendment (e)). An exact copy of modops.AUDIT_LAUNCH_PASSABLE; tests/test_modops_audit_gate.py pins the list.
$script:QaAuditLaunchPassable = @(
  'AUDIT_CONTAINERS_NOT_PARSED', 'AUDIT_CONTAINER_ORDER_UNQUALIFIED', 'AUDIT_CONTAINER_PRECEDENCE_UNQUALIFIED', 'AUDIT_RECORDS_NOT_ANALYSED',
  'AUDIT_RECORD_ORDER_UNQUALIFIED', 'AUDIT_RECORD_ORIGIN_GAPS', 'AUDIT_RECORD_SEMANTICS_NOT_ANALYSED'
)
# S5a-1 (no caller yet): the mirror of modops.audit_launch_gate. $Report is the parsed audit-new-trial stage report (a JSON object read with
# ConvertFrom-QaTrialJson) and $Exit its process exit code. Returns [pscustomobject]@{ verdict; blocking } with the verdicts LAUNCHABLE_PASS,
# LAUNCHABLE_INCOMPLETE or BLOCKED and the ordinally sorted blocking codes of the Python function. Exact types and ordinal compares only:
# a value that is not exactly what the audit writes is STRUCTURE, never coerced. Only the seven passable classes, as warn findings with a
# human action each, may be present; info and error findings, escalations and every other code block.
function Test-QaTrialAuditLaunchGate($Report, $Exit) {
  $structure = [pscustomobject]@{ verdict = 'BLOCKED'; blocking = [string[]]@('STRUCTURE') }
  $keys = { param($Object) , [string[]]@($Object.PSObject.Properties | ForEach-Object { $_.Name }) }
  # The one property of exactly this spelling (JSON member names are case-insensitive in PowerShell), or $null when absent, ambiguous or spelled otherwise.
  $prop = {
    param($Object, [string]$Name)
    $found = @($Object.PSObject.Properties | Where-Object { [string]::Equals($_.Name, $Name, [StringComparison]::OrdinalIgnoreCase) })
    if ($found.Count -eq 1 -and [string]::Equals($found[0].Name, $Name, [StringComparison]::Ordinal)) { return $found[0] }
    return $null
  }
  if ($Report -isnot [pscustomobject]) { return $structure }
  $required = 'schema', 'stage', 'status', 'started', 'finished', 'inputs', 'outputs', 'findings', 'human_actions', 'rollback'
  $reportKeys = & $keys $Report
  foreach ($key in $required + 'audit') { if ($reportKeys -cnotcontains $key) { return $structure } }
  foreach ($key in $reportKeys) { if ($required -cnotcontains $key -and $key -cne 'audit') { return $structure } }
  $status = $Report.status
  if (-not (Test-QaTrialString $Report.schema 'modops.stage-report.v1') -or -not (Test-QaTrialString $Report.stage 'audit-new-trial') -or $status -isnot [string]) { return $structure }
  foreach ($key in 'started', 'finished') { if ($Report.$key -isnot [string] -or $Report.$key.Length -eq 0) { return $structure } }
  foreach ($key in 'inputs', 'outputs', 'rollback') { if ($Report.$key -isnot [pscustomobject]) { return $structure } }
  if ($Report.findings -isnot [array] -or $Report.human_actions -isnot [array]) { return $structure }
  $findingKeys = 'code', 'severity', 'subject', 'detail', 'rule'
  $findings = @()
  foreach ($row in $Report.findings) {
    if ($row -isnot [pscustomobject]) { return $structure }
    $rowKeys = & $keys $row
    foreach ($key in $findingKeys) { if ($rowKeys -cnotcontains $key) { return $structure } }
    foreach ($key in $rowKeys) { if ($findingKeys -cnotcontains $key -and $key -cne 'escalate') { return $structure } }
    $escalate = $null
    if ($rowKeys -ccontains 'escalate') { $escalate = $row.escalate }
    if ($row.code -isnot [string] -or $row.code -cnotmatch '^[A-Z][A-Z0-9_]{0,63}\z' -or $row.severity -isnot [string] -or
        ('info', 'warn', 'error') -cnotcontains $row.severity -or $row.subject -isnot [string] -or $row.detail -isnot [string] -or
        ($null -ne $row.rule -and $row.rule -isnot [string]) -or
        ($null -ne $escalate -and ($escalate -isnot [string] -or ('DEFER', 'ROLLBACK_FAILED') -cnotcontains $escalate))) { return $structure }
    $findings += , [pscustomobject]@{ code = $row.code; severity = $row.severity; escalate = $escalate }
  }
  $humans = @()
  foreach ($row in $Report.human_actions) {
    if ($row -isnot [pscustomobject]) { return $structure }
    $rowKeys = & $keys $row
    foreach ($key in 'code', 'text') { if ($rowKeys -cnotcontains $key) { return $structure } }
    foreach ($key in $rowKeys) { if (('code', 'text', 'url') -cnotcontains $key) { return $structure } }
    if ($row.code -isnot [string] -or $row.code -cnotmatch '^[A-Z][A-Z0-9_]{0,63}\z' -or $row.text -isnot [string] -or
        ($rowKeys -ccontains 'url' -and $row.url -isnot [string])) { return $structure }
    $humans += $row.code
  }
  # The status is derived again from the rows, as StageReport.status does.
  $rolledBack = $false; $failed = $false; $deferred = $false
  foreach ($finding in $findings) {
    if ($finding.escalate -ceq 'ROLLBACK_FAILED') { $rolledBack = $true }
    if ($finding.escalate -ceq 'DEFER') { $deferred = $true }
    if ($finding.severity -ceq 'error') { $failed = $true }
  }
  $derived = if ($rolledBack) { 'ROLLBACK_FAILED' } elseif ($failed) { 'FAIL' } elseif ($deferred) { 'DEFER' } elseif ($humans.Count) { 'NEEDS_HUMAN' } else { 'PASS' }
  $expectedExit = switch -CaseSensitive ($derived) { 'PASS' { 0 } 'FAIL' { 1 } 'NEEDS_HUMAN' { 3 } 'DEFER' { 4 } 'ROLLBACK_FAILED' { 5 } }
  if (-not (Test-QaTrialString $status $derived) -or ($Exit -isnot [int] -and $Exit -isnot [long]) -or [long]$Exit -ne $expectedExit) { return $structure }
  $audit = $Report.audit
  if ($audit -isnot [pscustomobject]) { return $structure }
  $schema = & $prop $audit 'schema'
  $result = & $prop $audit 'result'
  if ($null -eq $schema -or -not (Test-QaTrialString $schema.Value 'modops.new-trial-audit.v1') -or $null -eq $result -or -not (Test-QaTrialString $result.Value $status)) { return $structure }
  foreach ($flag in 'accepted', 'runtime_ready', 'authorizes_write') {
    $member = & $prop $audit $flag
    if ($null -eq $member -or $member.Value -isnot [bool] -or $member.Value) { return $structure }
  }
  $blocking = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::Ordinal)
  foreach ($finding in $findings) {
    if ($script:QaAuditLaunchPassable -cnotcontains $finding.code -or $finding.severity -cne 'warn' -or $null -ne $finding.escalate) { [void]$blocking.Add($finding.code) }
  }
  foreach ($code in $humans) { if ($script:QaAuditLaunchPassable -cnotcontains $code) { [void]$blocking.Add($code) } }
  if ($blocking.Count) {
    $sorted = [string[]]@($blocking)
    [Array]::Sort($sorted, [StringComparer]::Ordinal)
    return [pscustomobject]@{ verdict = 'BLOCKED'; blocking = $sorted }
  }
  if ($derived -ceq 'PASS' -and $findings.Count -eq 0 -and $humans.Count -eq 0) { return [pscustomobject]@{ verdict = 'LAUNCHABLE_PASS'; blocking = [string[]]@() } }
  if ($derived -ceq 'NEEDS_HUMAN') {
    $warned = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::Ordinal)
    foreach ($finding in $findings) { [void]$warned.Add($finding.code) }
    $named = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::Ordinal)
    foreach ($code in $humans) { [void]$named.Add($code) }
    if ($named.SetEquals($warned)) { return [pscustomobject]@{ verdict = 'LAUNCHABLE_INCOMPLETE'; blocking = [string[]]@() } }
  }
  return [pscustomobject]@{ verdict = 'BLOCKED'; blocking = [string[]]@('HUMAN_FINDING_MISMATCH') }
}
# S5a-1 (ASTRA-9, no caller yet): the mirror of modops.seed_ini_launch_problem. Skyrim.ini and SkyrimCustom.ini of the trial profile must be
# the files the pinned receipt seeded: seeded by the receipt, SEEDED_UNCHANGED in the audit, and present in $ProfileDir by that exact spelling
# as plain files of exactly the seeded size and SHA256, read now (call it again immediately before Start-QaGame). $Receipt and $Audit are
# parsed JSON objects (the pinned receipt, the nested audit). Returns $null, or the same fixed reason string as the Python function. The audit's
# statuses and gaps never stand in for the files.
function Test-QaTrialSeedIniBinding($Receipt, $Audit, [string]$ProfileDir) {
  $keys = { param($Object) , [string[]]@($Object.PSObject.Properties | ForEach-Object { $_.Name }) }
  $prop = {
    param($Object, [string]$Name)
    $found = @($Object.PSObject.Properties | Where-Object { [string]::Equals($_.Name, $Name, [StringComparison]::OrdinalIgnoreCase) })
    if ($found.Count -eq 1 -and [string]::Equals($found[0].Name, $Name, [StringComparison]::Ordinal)) { return $found[0] }
    return $null
  }
  $seedNames = 'Skyrim.ini', 'SkyrimPrefs.ini', 'SkyrimCustom.ini'
  $seeds = New-Object 'System.Collections.Generic.Dictionary[string,object]' ([StringComparer]::Ordinal)
  $listed = $null
  if ($Receipt -is [pscustomobject]) {
    $profileMember = & $prop $Receipt 'profile'
    if ($null -ne $profileMember -and $profileMember.Value -is [pscustomobject]) {
      $listMember = & $prop $profileMember.Value 'ini_files'
      if ($null -ne $listMember -and $listMember.Value -is [array]) { $listed = $listMember.Value }
    }
  }
  if ($null -eq $listed) { return 'RECEIPT_INVALID' }
  foreach ($entry in $listed) {
    $valid = $entry -is [pscustomobject]
    if ($valid) {
      $entryKeys = & $keys $entry
      $valid = $entryKeys.Count -eq 4
      foreach ($key in 'name', 'source', 'bytes', 'sha256') { if ($entryKeys -cnotcontains $key) { $valid = $false } }
    }
    if ($valid) {
      $valid = $entry.name -is [string] -and ($seedNames -ccontains $entry.name) -and -not $seeds.ContainsKey($entry.name) -and $entry.source -is [string] -and
        ($entry.bytes -is [int] -or $entry.bytes -is [long]) -and $entry.bytes -ge 0 -and $entry.bytes -le 1048576 -and
        $entry.sha256 -is [string] -and $entry.sha256 -cmatch '^[0-9a-f]{64}\z'
    }
    if (-not $valid) { return 'RECEIPT_INVALID' }
    $seeds[$entry.name] = $entry
  }
  $states = $null
  if ($Audit -is [pscustomobject]) {
    $schemaMember = & $prop $Audit 'schema'
    $profileMember = & $prop $Audit 'profile'
    if ($null -ne $schemaMember -and (Test-QaTrialString $schemaMember.Value 'modops.new-trial-audit.v1') -and $null -ne $profileMember -and $profileMember.Value -is [pscustomobject]) {
      $iniMember = & $prop $profileMember.Value 'ini_files'
      if ($null -ne $iniMember -and $iniMember.Value -is [pscustomobject]) { $states = $iniMember.Value }
    }
  }
  if ($null -eq $states) { return 'AUDIT_INVALID' }
  foreach ($state in $states.PSObject.Properties) { if ($state.Value -isnot [string]) { return 'AUDIT_INVALID' } }
  $files = @(@{ name = 'Skyrim.ini'; token = 'SKYRIM_INI' }, @{ name = 'SkyrimCustom.ini'; token = 'SKYRIM_CUSTOM_INI' })
  foreach ($file in $files) {
    if (-not $seeds.ContainsKey($file.name)) { return $file.token + '_UNSEEDED' }
    $stateMember = & $prop $states $file.name
    if ($null -eq $stateMember -or -not (Test-QaTrialString $stateMember.Value 'SEEDED_UNCHANGED')) { return $file.token + '_AUDIT_STATUS' }
  }
  if ($ProfileDir -cnotmatch '^[A-Za-z]:[\\/]') { return 'PROFILE_NOT_PLAIN' }
  try {
    Assert-QaTrialPlainPath $ProfileDir 'profile folder'
    if (-not [IO.Directory]::Exists($ProfileDir) -or ([int][IO.File]::GetAttributes($ProfileDir) -band 0x441000) -ne 0) { return 'PROFILE_NOT_PLAIN' }
    $entries = [IO.Directory]::GetFileSystemEntries($ProfileDir)
  } catch { return 'PROFILE_NOT_PLAIN' }
  if ($entries.Count -gt 1000) { return 'PROFILE_LISTING_LIMIT' }
  $names = @($entries | ForEach-Object { [IO.Path]::GetFileName($_) })
  foreach ($file in $files) {
    $seed = $seeds[$file.name]
    if ($names -cnotcontains $file.name) {
      foreach ($other in $names) { if ([string]::Equals($other, $file.name, [StringComparison]::OrdinalIgnoreCase)) { return $file.token + '_SPELLING' } }
      return $file.token + '_MISSING'
    }
    $path = Join-Path $ProfileDir $file.name
    try {
      $attributes = [IO.File]::GetAttributes($path)
      if (($attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0 -or ($attributes -band [IO.FileAttributes]::Directory) -ne 0 -or ([int]$attributes -band 0x441000) -ne 0) { return $file.token + '_UNREADABLE' }
      if ((New-Object IO.FileInfo $path).Length -ne $seed.bytes) { return $file.token + '_CHANGED' }
      $data = Read-QaTrialFile $path 1048576 $file.name $false
    } catch { return $file.token + '_UNREADABLE' }
    if ($data.Length -ne $seed.bytes -or (Get-QaTrialSha256 $data) -cne $seed.sha256) { return $file.token + '_CHANGED' }
  }
  return $null
}
# A failure after the output folder and result object exist: recorded, then the script ends before any game call.
function Stop-QaTrialBinding([string]$Reason) {
  $result.not_started = 'TRIAL_BINDING_FAILED'
  $result.trial_binding_failure = if ($Reason.Length -gt 600) { $Reason.Substring(0, 600) } else { $Reason }
  $result.finished = (Get-Date).ToUniversalTime().ToString('o')
  try { $result | ConvertTo-Json -Depth 12 | Set-Content -LiteralPath $resultPath -Encoding utf8 }
  catch { Write-Warning "trial binding failure could not be published: $($_.Exception.Message)" }
  "not started: trial binding failed: $($result.trial_binding_failure)"
  exit 1
}
# The last guards before the output folder is created: drive mappings, the one exact profile spelling, a still fresh and plain
# OutDir and the baseline bytes. Throws, creating nothing; not a lock.
function Assert-QaTrialBeforeOutput([System.Collections.IDictionary]$T) {
  Assert-QaTrialDrivePins
  Assert-QaTrialProfileSpelling $T.mo2_root $ProfileName
  Assert-QaTrialPlainPath $T.out_dir 'OutDir'
  if ([IO.File]::Exists($T.out_dir)) { throw "OutDir is a file: $($T.out_dir)" }
  if ([IO.Directory]::Exists($T.out_dir) -and @([IO.Directory]::GetFileSystemEntries($T.out_dir)).Count) { throw 'launch output directory must be fresh and empty' }
  Assert-QaTrialInputsUnchanged $T 'before the output folder was created' $false
}
[void](Get-QaMo2Root)  # a launch without a configured MO2 root stops before anything starts
$script:QaLaunchScriptPath = $PSCommandPath
$trial = $null
if ($trialBound) {
  $trial = Initialize-QaTrialBinding
  $OutDir = $trial.out_dir
  $FormalSavesBaseline = $trial.baseline.path
  Assert-QaTrialBeforeOutput $trial
}
if ((Test-Path -LiteralPath $OutDir) -and @(Get-ChildItem -LiteralPath $OutDir -Force).Count) { throw 'launch output directory must be fresh and empty' }
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$resultPath = Join-Path $OutDir 'result.json'
$verdictPath = Join-Path $OutDir 'verdict.json'
$pendingVerdictPath = Join-Path $OutDir 'verdict.pending.json'
$launchRecord = Join-Path $OutDir 'launch-identity.json'
foreach ($existing in @($resultPath,$verdictPath,$launchRecord,"$launchRecord.game.json")) {
  if (Test-Path -LiteralPath $existing) { throw "fresh launch evidence required: $existing" }
}
$skse = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'My Games\Skyrim Special Edition\SKSE'
$python = if ($env:MODOPS_PYTHON) { $env:MODOPS_PYTHON } else { 'python' }
$modops = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\tools\modops.py'))
# The sidecar's Python; a path that does not exist when nothing is configured, so the checks below fail closed.
$deciderPython = $env:MODOPS_DECIDER_PYTHON
if (-not $deciderPython) {
  $deciderDir = Get-ModOpsSetting 'MODOPS_DECIDER_DIR' 'decider_dir'
  $deciderPython = if ($deciderDir) { Join-Path $deciderDir '.venv\Scripts\python.exe' } else { Join-Path $OutDir 'decider-not-configured' }
}
$profileDir = Join-Path $script:Mo2Root "profiles\$ProfileName"
if (-not (Test-QaLocalSaves $profileDir)) { throw "the QA profile $ProfileName does not use local saves (settings.ini [General] LocalSaves=true); its saves would go where formal saves live" }
$result = [ordered]@{ skipped_screenshots_unfocused = 0; skipped_screenshots_target_unavailable = 0; skipped_screenshots_not_ready = 0; profile = $ProfileName; started = (Get-Date).ToUniversalTime().ToString('o'); keep_running = [bool]$KeepRunning; dialogs = @(); screenshots = @(); auto_frames_requested = [bool]$AutoFrames }
$pre = Test-QaFormalSaves -Baseline $FormalSavesBaseline
$result.formal_saves_before = [ordered]@{ pass = $pre.Pass; count = $pre.Current }
if (-not $pre.Pass) { throw 'formal saves differ from the baseline before launch' }
# Trial-bound mode: recorded, bounded pre-audit before the profile lists are hashed and before any game call.
$trialPre = $null
if ($trialBound) {
  try { $trialPre = Invoke-QaTrialPreaudit $trial $python $modops }
  catch { Stop-QaTrialBinding $_.Exception.Message }
}
# The lists this launch tests; profile-sync later refuses a verdict whose lists no longer match QA's.
$lists = [ordered]@{}
foreach ($name in 'modlist.txt', 'plugins.txt', 'loadorder.txt', 'archives.txt') {
  $file = Join-Path $profileDir $name
  if (Test-Path -LiteralPath $file) { $lists[$name] = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant() }
}
$result.profile_lists_sha256 = $lists
if ($trialBound) {
  try {
    Assert-QaTrialListBinding $lists $trialPre.audit_profile $profileDir
    Assert-QaTrialProfileSpelling $trial.mo2_root $ProfileName
    Assert-QaTrialDrivePins
    # The last check of an initial owner authorization: after the pre-audit, the list, profile and drive checks, and BEFORE the binding is stored and any game
    # call. An expiry is recorded by Stop-QaTrialBinding below (not_started=TRIAL_BINDING_FAILED, exit 1), never thrown unrecorded and never a game call.
    if ($null -ne $ownerStamp) { Assert-QaInitialOwnerFresh $ownerStamp }
    $trialPre.binding.profile_lists_match_audit = $true
    $result.trial_binding = $trialPre.binding
  } catch { Stop-QaTrialBinding $_.Exception.Message }
}
# Pilots need the owner away, so check before the game takes the screen (2026-09-27: a launch opened the game over the
# owner's work, and its first pilot then deferred anyway). Same threshold as qa_pilot; qa-verdict turns this into DEFER.
if ($Pilot.Count -and $idleNeed -gt 0) {
  $idleNow = Get-QaOwnerIdleSeconds
  if ($idleNow -lt $idleNeed) {
    $result.not_started = 'OWNER_ACTIVE'
    $result.owner_idle_s = [math]::Round($idleNow, 1)
    $result.finished = (Get-Date).ToUniversalTime().ToString('o')
    $resultPath = Join-Path $OutDir 'result.json'
    $result | ConvertTo-Json -Depth $(if ($trialBound) { 12 } else { 5 }) | Set-Content -LiteralPath $resultPath -Encoding utf8
    $verdictPath = Join-Path $OutDir 'verdict.json'
    $ErrorActionPreference = 'Continue'
    & $python -B $modops --mo2 $script:Mo2Root qa-verdict --launch $resultPath --profile $ProfileName --out $verdictPath 2>&1 | ForEach-Object { "$_" }
    $verdictExit = $LASTEXITCODE
    "not started: the owner used the PC $($result.owner_idle_s) s ago ($idleNeed s needed)"
    if (-not (Test-Path -LiteralPath $verdictPath)) { exit 1 }
    exit $verdictExit
  }
}
$start = Get-Date
$dialogSince = $null
$unresolvedBlankTail = $false
$game = $null
$pilotFiles = @()
$idleSetting = $env:MODOPS_QA_IDLE_S
$result.lifecycle_errors = @()
$result.launch_record = $launchRecord
$phase = 'startup'
$completed = $false
$result | ConvertTo-Json -Depth 12 | Set-Content -LiteralPath $resultPath -Encoding utf8
try {
$game = Start-QaGame -ProfileName $ProfileName -LaunchRecord $launchRecord
$result.pid = $game.Id
$result.creation_filetime = [int64]$game.StartTime.ToUniversalTime().ToFileTimeUtc()
$result | ConvertTo-Json -Depth 12 | Set-Content -LiteralPath $resultPath -Encoding utf8
$phase = 'observation'
$nextShot = 0
while ($true) {
  Start-Sleep -Seconds 1
  $game.Refresh()
  $elapsed = [int]((Get-Date) - $game.StartTime).TotalSeconds
  if ($game.HasExited) { $result.exited_after_s = $elapsed; $result.exit_code = $game.ExitCode; break }
  $dialogs = Get-QaDialogs $game
  if ($dialogs.Count) {
    $text = $dialogs -join ' || '  # from the window API; no screenshot
    if (-not @($result.dialogs | Where-Object { $_.text -eq $text }).Count) { $result.dialogs += [ordered]@{ at_s = $elapsed; text = $text } }
    [void](Close-QaDialogs $game)
    # A dialog that cannot be closed (a Yes/No box has no OK) blocks the game for good: on 2026-09-27 SKSE's Yes/No box about
    # ScrambledBugs.dll held a launch for an hour. After $DialogLimitSec the launch ends and the verdict fails on the dialog.
    if ($null -eq $dialogSince) { $dialogSince = Get-Date }
    if (((Get-Date) - $dialogSince).TotalSeconds -ge $DialogLimitSec) { $result.dialog_blocked_s = $elapsed; break }
    continue
  }
  $dialogSince = $null
  if ($elapsed -ge $nextShot) {
    # Never pull the game to the front or capture the desktop: shoot only the launched window while it has focus.
    $gameWindow = [IntPtr]$game.MainWindowHandle
    if (Test-QaGameFocused $game $gameWindow) {
      try {
        $result.screenshots += Save-QaScreenBounded (Join-Path $OutDir ("screen-{0:D4}s.png" -f $elapsed)) $game $gameWindow
        $unresolvedBlankTail = $false
      } catch {
        if ($_.Exception.Message -like '*TARGET_CAPTURE_NOT_READY*') { $result.skipped_screenshots_not_ready++; $unresolvedBlankTail = $true }
        else { $result.skipped_screenshots_target_unavailable++; $result.target_capture_error = $_.Exception.Message; break }
      }
    } else { $result.skipped_screenshots_unfocused++ }
    $nextShot += $ShotEverySec
  }
  if ($elapsed -ge $ObserveSec) { break }
}
if ($unresolvedBlankTail -and -not $result.Contains('target_capture_error')) {
  $result.target_capture_error = 'TARGET_CAPTURE_NOT_READY: observation ended with unresolved blank renderer readiness'
}
# Scenarios run while the game is up. qa_pilot takes the foreground only after the owner has been idle (exit 4 otherwise).
# The idle gate is checked before the first scenario only: a scenario's own SendInput keys reset GetLastInputInfo, so a
# second check would always see an active owner. Later scenarios run with MODOPS_QA_IDLE_S=0; their focus guard still stops
# them (FOCUS_LOST) when the owner takes the foreground back.
$phase = 'pilots'
  if (-not $result.Contains('exited_after_s') -and -not $result.Contains('dialog_blocked_s') -and -not $result.Contains('target_capture_error')) {
    $game.Refresh()
    $gameWindow = [IntPtr]$game.MainWindowHandle
    foreach ($scenario in $Pilot) {
      $pilotDir = Join-Path $OutDir ('pilot-' + [IO.Path]::GetFileNameWithoutExtension($scenario))
      $pilotFiles += (Join-Path $pilotDir 'pilot.json')
      if (-not (Test-Path -LiteralPath $deciderPython)) { continue }  # a missing pilot.json fails the verdict
      if ($gameWindow -ne [IntPtr]::Zero) { $result.hwnd = '0x{0:X}' -f $gameWindow.ToInt64() }
      $extraPilotArgs = @()
      if ($AutoFrames -and [IO.Path]::GetFileName($scenario) -eq [IO.Path]::GetFileName($FramePilot)) {
        $scenarioHash = (Get-FileHash -LiteralPath $scenario -Algorithm SHA256).Hash.ToLowerInvariant()
        $frameDir = Join-Path $pilotDir 'frametime'
        if (Test-Path -LiteralPath $frameDir) { throw 'fresh frame evidence required before arming owned cleanup' }
        New-Item -ItemType Directory -Path $frameDir -ErrorAction Stop | Out-Null
        $frameConfigPath = Join-Path $frameDir 'request.json'
        $frameConfig = [ordered]@{powershell=(Join-Path $env:WINDIR 'System32\WindowsPowerShell\v1.0\powershell.exe');collector_script=(Join-Path $PSScriptRoot 'Start-QaFrameCapture.ps1');presentmon=$PresentMon;presentmon_sha256=$PresentMonSha256.ToLowerInvariant();seconds=$FrameSeconds;scene=$Scene;scenario_sha256=$scenarioHash;ready_marker=(Join-Path $frameDir 'ready.json');csv=(Join-Path $frameDir 'frames.csv');receipt=(Join-Path $frameDir 'receipt.json')}
        $frameConfig | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $frameConfigPath -Encoding utf8
        $extraPilotArgs += @('--frame-capture-config',$frameConfigPath)
      }
      $pilotArgs = @('-B',(Join-Path $PSScriptRoot 'qa_pilot.py'),$scenario,'--pid',[string]$game.Id,'--hwnd',('0x{0:X}' -f $gameWindow.ToInt64()),'--creation-filetime',[string]$result.creation_filetime,'--out',$pilotDir) + $extraPilotArgs
      $pilotExit = $null
      try {
        $native = Invoke-QaRecordedNative -Name ('pilot-' + $pilotFiles.Count) -FilePath $deciderPython -NativeArgs $pilotArgs -TimeoutSec 1800
        $pilotExit = $native.ExitCode
        [IO.File]::WriteAllText("$pilotDir.log",($native.Stdout + $native.Stderr),[Text.UTF8Encoding]::new($false))
      } catch {
        $result.lifecycle_errors += "pilot invocation: $($_.Exception.Message)"
        throw
      } finally {
        # Killing a bounded pilot also kills its helper tree, not necessarily its ETW session. Reuse ONLY its fresh
        # ownership handshake for independent, bounded exact-session teardown before closing the game.
        if ($extraPilotArgs.Count) {
          $ownershipPath = Join-Path $frameDir 'receipt.ownership.json'
          if (Test-Path -LiteralPath $ownershipPath) {
            $ownership = Get-Content -LiteralPath $ownershipPath -Raw -Encoding utf8 | ConvertFrom-Json
            $cleanupArgs = @('-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',$frameConfig.collector_script,'-CleanupOwned','-SessionName',[string]$ownership.session_name,'-OwnerToken',[string]$ownership.owner_token,'-OwnershipPath',$ownershipPath)
            $cleaned = Invoke-QaRecordedNative -Name ('session-cleanup-' + $pilotFiles.Count) -FilePath $frameConfig.powershell -NativeArgs $cleanupArgs -TimeoutSec 30
            $proof = $cleaned.Stdout | ConvertFrom-Json
            if ($cleaned.ExitCode -ne 0 -or $proof.status -ne 'PASS' -or $proof.verify_status -ne 4201) { throw 'owned ETW session cleanup is unverified' }
          }
        }
      }
      $pilotSummaryPath = Join-Path $pilotDir 'pilot.json'
      if (Test-Path -LiteralPath $pilotSummaryPath) {
        $pilotSummary = Get-Content -LiteralPath $pilotSummaryPath -Raw -Encoding utf8 | ConvertFrom-Json
        if ($AutoFrames -and [IO.Path]::GetFileName($scenario) -eq [IO.Path]::GetFileName($FramePilot)) {
          if ($pilotSummary.frame_capture.receipt) { $result.auto_frames_receipt = [string]$pilotSummary.frame_capture.receipt }
          $result.auto_frames_pilot_status = [string]$pilotSummary.frame_capture.status
          $result.auto_frames_marker = Join-Path (Split-Path -Parent $pilotSummaryPath) 'frametime\ready.json'
        }
        if ($pilotSummary.result -eq 'TARGET_CAPTURE_FAILED') {
          $result.target_capture_error = if ($pilotSummary.capture_error) { $pilotSummary.capture_error } else { 'qa_pilot target capture failed' }
          break
        }
      }
      if ($pilotExit -eq 4) { break }  # the owner is at the PC: the verdict becomes DEFER
      $env:MODOPS_QA_IDLE_S = '0'  # the owner was away when the first scenario started
      $game.Refresh()
      if ($game.HasExited) { $result.exited_after_s = [int]((Get-Date) - $game.StartTime).TotalSeconds; $result.exit_code = $game.ExitCode; break }
    }
  }
  $completed = $true
} catch {
  $result.lifecycle_errors += "$phase : $($_.Exception.Message)"
} finally {
  $env:MODOPS_QA_IDLE_S = $idleSetting
  $ErrorActionPreference = 'Stop'
  $handoff = $KeepRunning -and $completed -and -not $result.lifecycle_errors.Count
  $result.keep_running = [bool]$handoff
  if (-not $game) { $game = $script:QaTargetProcess }
  if ($game -and -not $result.Contains('pid')) {
    try { $result.pid = $game.Id; $result.creation_filetime = [int64]$game.StartTime.ToUniversalTime().ToFileTimeUtc() }
    catch { $result.lifecycle_errors += "identity: $($_.Exception.Message)" }
  }
  if (-not $handoff) {
    $cleanupVerified = $false
    try {
      $result.remaining = @(Stop-QaGame $game)
      $result.game_stop = $script:QaGameStop; $result.game_exit_code = $script:QaGameExitCode
      $result.lifecycle_errors += @($script:QaCleanupErrors)
      $cleanupVerified = -not $result.remaining.Count -and -not $script:QaCleanupErrors.Count
    } catch { $result.lifecycle_errors += "cleanup: $($_.Exception.Message)" }
    try {
      if ($cleanupVerified) {
        # Trial mode: the stray-save operation reads the baseline by path, so it only runs while the bound baseline bytes still match.
        if ($trialBound) { Assert-QaTrialInputsUnchanged $trial 'before the stray-save move' $false }
        $stray = Move-QaStraySaveFiles -Since $start -Destination (Join-Path $OutDir 'stray-save-files') -QaSaves (Join-Path $profileDir 'saves') -Baseline $FormalSavesBaseline
        $result.stray_save_files_moved = @($stray.moved)
        $result.formal_root_new_files = @($stray.left)
      }
    } catch { $result.lifecycle_errors += "stray-save accounting: $($_.Exception.Message)" }
  }
  # Independent of cleanup/log/stray failures. A live handoff check is not a post-close acceptance proof.
  # Trial mode: the checker reads the baseline by path, so the bound baseline hash is verified before it runs and again after it
  # returns; a changed or unreadable baseline skips or discards the result (no formal_saves_after) and records a lifecycle error.
  # Cleanup above and the independent checks below still ran; formal saves are never rewritten or re-baselined here.
  try {
    $baselineBound = $true
    if ($trialBound) {
      try { Assert-QaTrialInputsUnchanged $trial 'before the formal postflight' $false }
      catch { $baselineBound = $false; $result.lifecycle_errors += "trial baseline: $($_.Exception.Message)" }
    }
    if ($baselineBound) {
      $post = Test-QaFormalSaves -Baseline $FormalSavesBaseline
      if ($trialBound) { Assert-QaTrialInputsUnchanged $trial 'after the formal postflight' $false }
      $proof = [ordered]@{ pass = $post.Pass; count = $post.Current; added = $post.Added; removed = $post.Removed; changed = $post.Changed }
      if ($handoff) { $result.formal_saves_handoff = $proof } else { $result.formal_saves_after = $proof }
    }
  } catch { $result.lifecycle_errors += "formal postflight: $($_.Exception.Message)" }
  $result.finished = (Get-Date).ToUniversalTime().ToString('o')
  try { $result | ConvertTo-Json -Depth 12 | Set-Content -LiteralPath $resultPath -Encoding utf8 }
  catch { $result.lifecycle_errors += "lifecycle publication: $($_.Exception.Message)"; Write-Warning ($result.lifecycle_errors -join '; ') }
}
try {
  Start-Sleep -Seconds 2
  if (Test-Path -LiteralPath $skse) { Get-ChildItem -LiteralPath $skse -File | Where-Object LastWriteTime -gt $start | Copy-Item -Destination $OutDir }
  $result.crash_logs = @(Get-ChildItem -LiteralPath $OutDir -Filter 'crash-*.log' | ForEach-Object Name)
} catch { $result.lifecycle_errors += "log collection: $($_.Exception.Message)" }
# Vision runs only after cleanup, never over an explicit live handoff or a failed lifecycle.
try {
  $visionShots = @($result.screenshots | Where-Object { $_ -match 'screen-(\d+)s\.png$' -and [int]$Matches[1] -ge 20 })
  if ($result.keep_running -or $result.lifecycle_errors.Count -or $result.remaining.Count) {
    $result.vision = 'LIFECYCLE_INCOMPLETE'
  } elseif ($NoVision -or -not (Test-Path -LiteralPath $deciderPython)) {
    $result.vision = 'UNAVAILABLE'
  } elseif (-not $visionShots.Count) {
    $result.vision = 'NO_FRAMES'
  } else {
    $visionJson = Join-Path $OutDir 'vision.json'
    $visionArgs = @('-B',(Join-Path $PSScriptRoot 'qa_vision.py')) + $visionShots + @('--json',$visionJson)
    $visionRun = Invoke-QaRecordedNative -Name 'vision' -FilePath $deciderPython -NativeArgs $visionArgs -TimeoutSec 300
    if ($visionRun.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $visionJson)) { throw 'decider-2b-vision did not produce a successful result' }
    $vision = Get-Content -LiteralPath $visionJson -Raw -Encoding utf8 | ConvertFrom-Json
    $result.vision = @($vision.results | ForEach-Object { [ordered]@{ image = $_.image; health_bar = $_.health_bar.answer; compass = $_.compass.answer; menu_list = $_.menu_list.answer; white_textures = $_.white_textures.answer } })
    $result.white_textures_seen = @($vision.results | Where-Object { $_.white_textures.answer -ne 'no' }).Count
  }
} catch { $result.lifecycle_errors += "vision: $($_.Exception.Message)"; $result.vision = 'FAILED' }
$result.finished = (Get-Date).ToUniversalTime().ToString('o')
$result | ConvertTo-Json -Depth 12 | Set-Content -LiteralPath $resultPath -Encoding utf8
$verdictArgs = @('-B', $modops, '--mo2', $script:Mo2Root, 'qa-verdict', '--launch', $resultPath, '--profile', $ProfileName, '--out', $pendingVerdictPath)
if ($pilotFiles.Count) { $verdictArgs += '--pilot'; $verdictArgs += $pilotFiles }
if ($ExpectLoaded.Count) { $verdictArgs += '--expect-loaded'; $verdictArgs += $ExpectLoaded }
if ($InstallReport) { $verdictArgs += @('--install-report', $InstallReport) }
if ($Frames) { $verdictArgs += @('--frames', $Frames) }
if ($AutoFrames) {
  $verdictArgs += '--auto-frames-requested'
  if ($result.auto_frames_receipt) { $verdictArgs += @('--auto-frames-receipt', [string]$result.auto_frames_receipt) }
}
if ($Scene) { $verdictArgs += @('--scene', $Scene) }
$verdictExit = 1
$verdictQualified = $false
try {
  $verdictRun = Invoke-QaRecordedNative -Name 'verdict' -FilePath $python -NativeArgs $verdictArgs -TimeoutSec 120
  $verdictExit = $verdictRun.ExitCode
  Write-Output ($verdictRun.Stdout + $verdictRun.Stderr)
  if (-not (Test-Path -LiteralPath $pendingVerdictPath)) { throw 'qa-verdict did not publish a result' }
  $result.verdict = (Get-Content -LiteralPath $pendingVerdictPath -Raw -Encoding utf8 | ConvertFrom-Json).status
  if ($result.verdict -eq 'PASS' -and ($verdictExit -ne 0 -or $result.lifecycle_errors.Count)) { throw 'qa-verdict PASS disagrees with lifecycle/exit evidence' }
  $verdictQualified = $true
} catch { $result.lifecycle_errors += "verdict: $($_.Exception.Message)"; $result.verdict = 'INVALID'; $verdictExit = 1 }
$result | ConvertTo-Json -Depth 12 | Set-Content -LiteralPath $resultPath -Encoding utf8
"verdict=$($result.verdict) exited=$([bool]$result.Contains('exited_after_s')) dialogs=$($result.dialogs.Count) crash_logs=$($result.crash_logs.Count) pilots=$($pilotFiles.Count) formal_after=$(if ($result.Contains('formal_saves_after')) { $result.formal_saves_after.pass } else { 'n/a' })"
# Keep every failed-run artifact. Pruning is permitted only after completed, mutually consistent PASS evidence.
if ($result.verdict -eq 'PASS' -and $verdictExit -eq 0 -and -not $result.lifecycle_errors.Count -and -not $KeepLogs) {
  Get-ChildItem -LiteralPath $OutDir -File -Filter '*.log' | Where-Object { $_.Name -ne 'skse64.log' -and $_.Name -notlike 'crash-*' -and $_.Name -notlike 'pilot-*' } | ForEach-Object { [IO.File]::Delete($_.FullName) }
  $stray = Join-Path $OutDir 'stray-save-files'
  if (Test-Path -LiteralPath $stray) { [IO.Directory]::Delete($stray, $true) }
}
# The only authoritative verdict pathname is published last, after native evidence, final result and pruning succeed.
# Any earlier exception leaves the diagnostic pending file, never a consumable verdict.json PASS.
if ($verdictQualified) { Move-Item -LiteralPath $pendingVerdictPath -Destination $verdictPath -ErrorAction Stop }
exit $verdictExit
