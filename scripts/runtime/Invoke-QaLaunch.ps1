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
  [string]$PresentMon,
  [string]$PresentMonSha256 = 'b2a706bc6ad475749e3b7e3409263aa1e6906d45bdcf993f6dbc0f660188f1af',
  [switch]$KeepRunning,
  [switch]$NoVision,
  [switch]$KeepLogs,
  [string]$TrialReceipt,
  [string]$TrialAdmission,
  [string]$InitialOwnerUtc,
  [string]$InitialOwnerTickMs,
  [string]$TrialAutomatedInputs,
  [int]$PreauditTimeoutSec
)
$ErrorActionPreference = 'Stop'
# Started from PowerShell 7, the inherited PSModulePath points Windows PowerShell at 7's modules and built-in cmdlets such
# as Get-FileHash fail to load (2026-09-26); keep only Windows PowerShell's own module folders.
if ($PSVersionTable.PSEdition -ne 'Core') {
  $env:PSModulePath = ((@(Join-Path $PSHOME 'Modules') + ($env:PSModulePath -split ';')) | Where-Object { $_ -and $_ -notmatch '\\PowerShell\\(7[^\\]*\\)?Modules' } | Select-Object -Unique) -join ';'
}
# ---- Automated owned mode (S5a-2b): -TrialAutomatedInputs. Only tools/autopilot.py builds it (S5a-4b); a manual or legacy launch never binds it, and
# without it nothing in this script changes. A refusal before the output folder exists is one ASCII line and exit 1 (the closed reasons of
# tools/modops.py QA_REFUSAL_REASONS); Invoke-QaAutomatedLaunch (below) holds the rest of the mode and refuses unless observed_launch is honoured. ----
$script:QaAutoRefusals = @('CONTRACT', 'ARGS', 'IDLE_THRESHOLD', 'MARKER_BINDING', 'DEDICATED', 'DISABLED', 'PATH', 'COVERAGE', 'INPUTS')
function Stop-QaPreRefusal([string]$Reason) {
  if ($script:QaAutoRefusals -cnotcontains $Reason) { $Reason = 'ARGS' }
  'modops-trial-refused-v1 reason=' + $Reason
  exit 1
}
$automated = $PSBoundParameters.ContainsKey('TrialAutomatedInputs')
if (-not $automated -and $PSBoundParameters.ContainsKey('PreauditTimeoutSec')) { throw '-PreauditTimeoutSec is valid only together with -TrialAutomatedInputs' }
$script:QaAutoClock = [Diagnostics.Stopwatch]::StartNew()
$script:QaAutoIdleNeed = 600.0
if ($automated) {
  # ARGS: the closed argv of 2.1 and nothing else (no pilots, frames, scene, keep-running, install report, admission or initial owner stamp). IDLE_THRESHOLD is
  # judged later, in plan order (2.3 step 3), by Invoke-QaAutomatedLaunch.
  $allowedParameters = @('ProfileName', 'OutDir', 'FormalSavesBaseline', 'TrialReceipt', 'TrialAutomatedInputs', 'PreauditTimeoutSec', 'ObserveSec', 'NoVision', 'KeepLogs')
  foreach ($boundName in @($PSBoundParameters.Keys)) { if ($allowedParameters -cnotcontains $boundName) { Stop-QaPreRefusal 'ARGS' } }
  foreach ($requiredName in 'TrialReceipt', 'FormalSavesBaseline', 'PreauditTimeoutSec') { if (-not $PSBoundParameters.ContainsKey($requiredName)) { Stop-QaPreRefusal 'ARGS' } }
  if (-not $NoVision -or -not $KeepLogs -or $PreauditTimeoutSec -lt 1 -or $PreauditTimeoutSec -gt 600 -or $ObserveSec -lt 1 -or $ObserveSec -gt 120 -or
      [string]::IsNullOrWhiteSpace($TrialAutomatedInputs) -or [string]::IsNullOrWhiteSpace($FormalSavesBaseline)) { Stop-QaPreRefusal 'ARGS' }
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
}
# Idle threshold for the pre-launch gate below: qa_pilot's variable and default; anything but a finite number >= 0 stops here
# (review 2026-09-27: NaN compared false with 0 and skipped the gate).
$idleNeed = 600.0
if ($env:MODOPS_QA_IDLE_S -and -not $automated) {
  $parsed = 0.0
  if (-not [double]::TryParse($env:MODOPS_QA_IDLE_S, [Globalization.NumberStyles]::Float, [Globalization.CultureInfo]::InvariantCulture, [ref]$parsed) -or
      [double]::IsNaN($parsed) -or [double]::IsInfinity($parsed) -or $parsed -lt 0) {
    throw "MODOPS_QA_IDLE_S must be a finite number of seconds >= 0, not '$($env:MODOPS_QA_IDLE_S)'"
  }
  $idleNeed = $parsed
}
if (-not $FormalSavesBaseline) { throw 'pass -FormalSavesBaseline or set MODOPS_FORMAL_SAVES_BASELINE: the formal-save check is mandatory' }
. (Join-Path $PSScriptRoot 'SkyrimQa.ps1')
if ($AutoFrames) {
  # The PresentMon binary is a machine path and has no default in this file: -PresentMon, else MODOPS_PRESENTMON, else "presentmon" in
  # config/local-settings.json (untracked). Nothing configured stops here, before the game starts; the SHA256 pin is checked as before.
  if (-not $PresentMon) { $PresentMon = Get-ModOpsSetting 'MODOPS_PRESENTMON' 'presentmon' }
  if (-not $PresentMon) { throw 'PRESENTMON_NOT_CONFIGURED: -AutoFrames needs -PresentMon, MODOPS_PRESENTMON or "presentmon" in config/local-settings.json' }
  if ((Get-FileHash -LiteralPath $PresentMon -Algorithm SHA256).Hash.ToLowerInvariant() -ne $PresentMonSha256.ToLowerInvariant()) { throw 'pinned PresentMon SHA256 mismatch' }
}
# Owned orchestration (tools/trial_qa_native.py): an internal inherited contract that is ABSENT in every legacy launch. With all
# three variables absent nothing below changes this script's behavior. A partial, malformed or unverifiable contract refuses
# here, before the trial binding, the output folder or any game action. It needs -TrialReceipt (never a legacy unbound launch),
# the exact observation shape (no pilots, frames, keep-running or install report; -KeepLogs) and an OutDir named
# trial-launch-<session>. The producer must prove that it is itself a member of the owned job before trial initialization.
if ($automated) {
  # CONTRACT (S5a-2b): the owned-orchestration contract, the output folder name and this producer's membership of the owned job, as one-line refusals.
  # The legacy owned block below then runs unchanged.
  $autoContract = $null
  try {
    $autoContract = Get-QaOwnedContract
    if ($null -eq $autoContract) { throw 'no owned-orchestration contract' }
    if (-not [string]::Equals([IO.Path]::GetFileName(([string]$OutDir).TrimEnd([char[]]@('\', '/'))), ('trial-launch-' + $autoContract.session), [StringComparison]::Ordinal)) { throw 'OutDir is not named trial-launch-<session>' }
    Enable-QaOwnedMode $autoContract
  } catch { $autoContract = $null }
  if ($null -eq $autoContract) { Stop-QaPreRefusal 'CONTRACT' }
}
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
# ---- Automated owned mode (S5a-2b, PLAN-S5a-R4 2.1 to 2.5) ------------------------------------------------------------------------------
# Reachable only through -TrialAutomatedInputs (see the top of this script); only tools/autopilot.py builds that invocation (S5a-4b) and
# Invoke-QaAutomatedLaunch refuses unless the autonomy status honours observed_launch. A step that refuses before the output folder exists prints
# one line and exits 1; a step that fails after it records a closed reason in result.json and ends with evidence-manifest.json and the digest line.
# Helpers only throw or return; the few that end the script (Stop-QaPreRefusal at the top, Complete-QaAuto) are called as statements, never captured.
$script:QaAuto = $null
$script:QaAutoExempt = $null
# The inner budget in seconds (2.5). tests/test_modops_qa_trial.py sums it (1630, at most the 1773 of the stage) and checks the literal waits of
# SkyrimQa.ps1 against it. The seconds of a native call are these numbers.
$script:QaAutoBudget = [ordered]@{ marker_binding = 30; autonomy_status = 30; toolkit_hashing = 30; exemption_reads = 20; quick_checks = 5; formal_precheck = 120; preaudit = 600; prestart_autonomy = 30; prestart_dedicated = 10; prestart_manifest = 120; game_acquisition = 90; observation = 128; stop_game = 145; formal_postcheck = 120; verdict = 120; manifest = 30; sleep = 2 }
$script:QaAutoStageLimit = 1773
$script:QaAutoPostStart = 635
# The closed lists of tools/modops.py (QA_BINDING_REASONS, QA_FORMAL_UNVERIFIED, QA_NOT_STARTED, TF_AUTOMATED_*); pinned by the tests.
$script:QaAutoBindingReasons = @('COVERAGE', 'PATH', 'PREAUDIT_BLOCKED', 'PREAUDIT_DRIFT', 'PREAUDIT_TIMEOUT', 'INPUTS_CHANGED', 'DEDICATED', 'DISABLED', 'SEED_INI', 'OTHER')
$script:QaAutoFormalReasons = @('FILE_LIMIT', 'DEADLINE', 'BASELINE_CHANGED', 'ERROR')
$script:QaAutoFormalPrecheckReasons = @('FILE_LIMIT', 'DEADLINE', 'ERROR')
$script:QaAutoNotStarted = @('OWNER_ACTIVE', 'OWNER_PROCESS_RUNNING', 'STEAM_NOT_RUNNING', 'SESSION_LOCKED', 'TRIAL_BINDING_FAILED', 'FORMAL_PRECHECK_FAILED')
$script:QaAutoKeysEarly = @('skipped_screenshots_unfocused', 'skipped_screenshots_target_unavailable', 'skipped_screenshots_not_ready', 'profile', 'started', 'keep_running', 'dialogs', 'screenshots', 'auto_frames_requested', 'formal_saves_before', 'not_started', 'owner_idle_s', 'finished')
$script:QaAutoKeysEarlyOptional = @('formal_unverified_reason')
$script:QaAutoKeysPrestartOptional = @('profile_lists_sha256', 'trial_binding', 'trial_binding_failure', 'trial_binding_reason')
$script:QaAutoKeysStartedRequired = @('skipped_screenshots_unfocused', 'skipped_screenshots_target_unavailable', 'skipped_screenshots_not_ready', 'profile', 'started', 'keep_running', 'dialogs', 'screenshots', 'auto_frames_requested', 'formal_saves_before', 'profile_lists_sha256', 'trial_binding', 'lifecycle_errors', 'launch_record', 'finished', 'screenshots_skipped', 'stray_save_move')
$script:QaAutoKeysStartedOptional = @('pid', 'creation_filetime', 'exited_after_s', 'exit_code', 'dialog_blocked_s', 'target_capture_error', 'remaining', 'game_stop', 'game_exit_code', 'stray_save_files_moved', 'formal_root_new_files', 'formal_saves_after', 'formal_unverified_reason', 'crash_logs', 'vision', 'verdict', 'remaining_owned', 'remaining_foreign', 'remaining_unknown', 'steam_in_job', 'owner_input_at_s', 'game_parent', 'startup_refusal', 'nxm_box')
# Bounds of the formal-save check (a library or a test may set smaller ones before this line); anything past a bound is unverified, never a pass.
if ($null -eq $script:QaFormalMaxFiles) { $script:QaFormalMaxFiles = 200000 }
if ($null -eq $script:QaFormalSeconds) { $script:QaFormalSeconds = 120 }
# The Steam-family processes in the owned job and the parent of the game process are facts of the running system; a library or a test may define
# them first, the definitions below apply otherwise.
if (-not (Test-Path -LiteralPath Function:\Get-QaSteamInJob)) {
  function Get-QaSteamInJob {
    $found = @()
    foreach ($process in @(Get-Process -Name steam, steamwebhelper, 'steamerrorreporter*', GameOverlayUI -ErrorAction SilentlyContinue)) {
      try { if ((Get-QaProcessProbe $process).Member -eq 1) { $found += "$($process.ProcessName):$($process.Id)" } } catch { $found += "$($process.ProcessName):$($process.Id)" }
      finally { try { $process.Dispose() } catch { } }
    }
    return @($found | Select-Object -First 16)
  }
}
if (-not (Test-Path -LiteralPath Function:\Get-QaGameParent)) {
  function Get-QaGameParent($Process) {
    $self = Get-CimInstance -ClassName Win32_Process -Filter "ProcessId = $([int]$Process.Id)" -ErrorAction Stop
    $parent = Get-CimInstance -ClassName Win32_Process -Filter "ProcessId = $([int]$self.ParentProcessId)" -ErrorAction Stop
    if ($null -eq $parent -or -not $parent.ExecutablePath) { return $null }
    return [ordered]@{ pid = [int]$parent.ProcessId; image = [string]$parent.ExecutablePath }
  }
}
function Test-QaAutoHex($Value) { return ($Value -is [string] -and $Value -cmatch '^[0-9a-f]{64}\z') }
function Test-QaAutoCount($Value, [long]$Max) { return (($Value -is [int] -or $Value -is [long]) -and $Value -ge 0 -and $Value -le $Max) }
function Test-QaAutoPath($Value) { return ($Value -is [string] -and $Value.Length -ge 3 -and $Value.Length -le 1024 -and $Value -match '^[A-Za-z]:[\\/]' -and $Value -notmatch '[\x00-\x1f]') }
function Test-QaAutoKeys($Object, [string[]]$Keys) {
  if ($Object -isnot [pscustomobject]) { return $false }
  $names = [string[]]@($Object.PSObject.Properties | ForEach-Object { $_.Name })
  if ($names.Count -ne $Keys.Count) { return $false }
  foreach ($key in $Keys) { if ($names -cnotcontains $key) { return $false } }
  return $true
}
function Test-QaAutoFileRow($Row) { return ((Test-QaAutoKeys $Row 'path', 'bytes', 'sha256') -and (Test-QaAutoPath $Row.path) -and (Test-QaAutoCount $Row.bytes 16777216) -and (Test-QaAutoHex $Row.sha256)) }
function Test-QaAutoDecimalPair($Value) {
  if ($Value -isnot [array] -or $Value.Count -ne 2) { return $false }
  foreach ($part in $Value) { if ($part -isnot [string] -or $part -cnotmatch '^(0|[1-9][0-9]{0,19})\z') { return $false } }
  return $true
}
function Test-QaAutoSortedUnique([string[]]$Values) {
  for ($i = 1; $i -lt $Values.Count; $i++) { if ([string]::CompareOrdinal($Values[$i - 1], $Values[$i]) -ge 0) { return $false } }
  return $true
}
# $true when no object of the JSON text names a key twice (keys compared after unescaping). ConvertFrom-Json takes the last of two equal keys.
function Test-QaJsonUniqueKeys([string]$Text) {
  $stack = New-Object System.Collections.Stack
  $expectKey = $false
  foreach ($match in [regex]::Matches($Text, '"(?:[^"\\]|\\.)*"|[{}\[\],:]|[^\s"{}\[\],:]+')) {
    $token = $match.Value
    if ($token -ceq '{') { $stack.Push((New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::Ordinal))); $expectKey = $true }
    elseif ($token -ceq '[') { $stack.Push($null); $expectKey = $false }
    elseif ($token -ceq '}' -or $token -ceq ']') { if ($stack.Count -eq 0) { return $false }; [void]$stack.Pop(); $expectKey = $false }
    elseif ($token -ceq ',') { $expectKey = ($stack.Count -gt 0 -and $null -ne $stack.Peek()) }
    elseif ($token -ceq ':') { $expectKey = $false }
    elseif ($token[0] -ceq '"' -and $expectKey -and $stack.Count -gt 0 -and $null -ne $stack.Peek()) {
      if (-not $stack.Peek().Add([regex]::Unescape($token.Substring(1, $token.Length - 2)))) { return $false }
      $expectKey = $false
    }
  }
  return ($stack.Count -eq 0)
}
# The shape of the pinned modops.qa-trial-automated-inputs.v1 (tools/modops.py qa_automated_inputs_problem is the same check): $null, or the name of
# the first part that is wrong. Exact types and key sets; nothing is read from disk.
function Test-QaAutoInputsShape($Doc) {
  if (-not (Test-QaAutoKeys $Doc 'schema', 'plan', 'candidates', 'request', 'facts', 'sources', 'audit', 'dedicated', 'exempt', 'rule_sha256', 'game_data', 'mo2_ini', 'portable_sha256', 'mo2_exe_sha256', 'autonomy')) { return 'KEYS' }
  if (-not (Test-QaTrialString $Doc.schema 'modops.qa-trial-automated-inputs.v1')) { return 'SCHEMA' }
  foreach ($name in 'plan', 'candidates', 'request', 'facts') { if (-not (Test-QaAutoFileRow $Doc.$name)) { return $name.ToUpperInvariant() } }
  $sources = $Doc.sources
  if (-not (Test-QaAutoKeys $sources 'dir', 'listing_sha256', 'files') -or -not (Test-QaAutoPath $sources.dir) -or -not (Test-QaAutoHex $sources.listing_sha256) -or $sources.files -isnot [array] -or $sources.files.Count -gt 256) { return 'SOURCES' }
  $names = @(); $text = New-Object System.Text.StringBuilder
  foreach ($file in $sources.files) {
    if (-not (Test-QaAutoKeys $file 'name', 'bytes', 'sha256') -or $file.name -isnot [string] -or $file.name -cnotmatch '^[0-9a-f]{64}\.json\z' -or -not (Test-QaAutoCount $file.bytes 16777216) -or -not (Test-QaAutoHex $file.sha256)) { return 'SOURCES' }
    $names += $file.name
    [void]$text.Append($file.name + "`t" + [string]$file.bytes + "`t" + $file.sha256 + "`n")
  }
  if (-not (Test-QaAutoSortedUnique ([string[]]$names)) -or (Get-QaTrialSha256 ([Text.Encoding]::ASCII.GetBytes($text.ToString()))) -cne $sources.listing_sha256) { return 'SOURCES' }
  $audit = $Doc.audit
  if (-not (Test-QaAutoKeys $audit 'report_sha256', 'verdict', 'findings', 'human_codes') -or -not (Test-QaAutoHex $audit.report_sha256) -or ('LAUNCHABLE_PASS', 'LAUNCHABLE_INCOMPLETE') -cnotcontains $audit.verdict -or
      $audit.findings -isnot [array] -or $audit.findings.Count -gt 64 -or $audit.human_codes -isnot [array] -or $audit.human_codes.Count -gt 64) { return 'AUDIT' }
  $rows = @()
  foreach ($finding in $audit.findings) {
    if (-not (Test-QaAutoKeys $finding 'code', 'severity') -or $finding.code -isnot [string] -or $finding.code -cnotmatch '^[A-Z][A-Z0-9_]{0,63}\z' -or $finding.severity -isnot [string] -or ('info', 'warn', 'error') -cnotcontains $finding.severity) { return 'AUDIT' }
    $rows += ($finding.code + "`t" + $finding.severity)
  }
  if (-not (Test-QaAutoSortedUnique ([string[]]$rows))) { return 'AUDIT' }
  foreach ($code in $audit.human_codes) { if ($code -isnot [string] -or $code -cnotmatch '^[A-Z][A-Z0-9_]{0,63}\z') { return 'AUDIT' } }
  if (-not (Test-QaAutoSortedUnique ([string[]]@($audit.human_codes)))) { return 'AUDIT' }
  $dedicated = $Doc.dedicated
  if (-not (Test-QaAutoKeys $dedicated 'root', 'root_id', 'marker_sha256', 'program_sha256', 'real_instance') -or -not (Test-QaAutoPath $dedicated.root) -or -not (Test-QaAutoPath $dedicated.real_instance) -or
      -not (Test-QaAutoDecimalPair $dedicated.root_id) -or -not (Test-QaAutoHex $dedicated.marker_sha256) -or -not (Test-QaAutoHex $dedicated.program_sha256)) { return 'DEDICATED' }
  if ($Doc.exempt -isnot [array] -or $Doc.exempt.Count -gt 256) { return 'EXEMPT' }
  $profiles = @()
  foreach ($row in $Doc.exempt) {
    if (-not (Test-QaAutoKeys $row 'profile', 'receipt', 'receipt_sha256', 'dir_id') -or $row.profile -isnot [string] -or -not (Test-QaTrialSafeName $row.profile) -or $row.profile -match '~[0-9]' -or $row.profile.Length -gt 255 -or
        $row.receipt -isnot [string] -or $row.receipt -cnotmatch '^modops/new-installs/[0-9a-f]{12}/receipt\.json\z' -or -not (Test-QaAutoHex $row.receipt_sha256) -or -not (Test-QaAutoDecimalPair $row.dir_id)) { return 'EXEMPT' }
    $profiles += $row.profile
  }
  if (-not (Test-QaAutoSortedUnique ([string[]]$profiles))) { return 'EXEMPT' }
  if (-not (Test-QaAutoHex $Doc.rule_sha256)) { return 'RULE_SHA256' }
  if (-not (Test-QaAutoPath $Doc.game_data)) { return 'GAME_DATA' }
  if (-not (Test-QaAutoKeys $Doc.mo2_ini 'sha256', 'bytes') -or -not (Test-QaAutoHex $Doc.mo2_ini.sha256) -or -not (Test-QaAutoCount $Doc.mo2_ini.bytes 1048576)) { return 'MO2_INI' }
  if (-not (Test-QaAutoHex $Doc.portable_sha256) -or -not (Test-QaAutoHex $Doc.mo2_exe_sha256)) { return 'HASHES' }
  $auto = $Doc.autonomy
  if (-not (Test-QaAutoKeys $auto 'policy_sha256', 'consent_sha256', 'rule_sha256') -or -not (Test-QaAutoHex $auto.policy_sha256) -or -not (Test-QaAutoHex $auto.consent_sha256) -or -not (Test-QaAutoHex $auto.rule_sha256) -or $auto.rule_sha256 -cne $Doc.rule_sha256) { return 'AUTONOMY' }
  return $null
}
# $true when the two spellings are one plain local path, compared the way the other guards do (device key, case-insensitive).
function Test-QaAutoSamePath([string]$A, [string]$B) {
  try { return [string]::Equals((Get-QaTrialDeviceKey (Get-QaTrialFullPath $A 'a compared path') 'a compared path'), (Get-QaTrialDeviceKey (Get-QaTrialFullPath $B 'a compared path') 'a compared path'), [StringComparison]::OrdinalIgnoreCase) }
  catch { return $false }
}
# SHA256 of a plain file by chunks. $null when the clock passes $Seconds. Throws when the file cannot be read.
function Get-QaAutoFileSha256([string]$Path, [Diagnostics.Stopwatch]$Clock, [double]$Seconds) {
  $sha = [Security.Cryptography.SHA256]::Create(); $stream = $null
  try {
    $stream = [IO.FileStream]::new($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, ([IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete))
    $buffer = New-Object byte[] 1048576
    for (;;) {
      if ($Clock.Elapsed.TotalSeconds -gt $Seconds) { return $null }
      $n = $stream.Read($buffer, 0, $buffer.Length)
      if ($n -le 0) { break }
      [void]$sha.TransformBlock($buffer, 0, $n, $null, 0)
    }
    [void]$sha.TransformFinalBlock($buffer, 0, 0)
    return ([BitConverter]::ToString($sha.Hash) -replace '-', '').ToLowerInvariant()
  } finally { if ($stream) { $stream.Dispose() }; $sha.Dispose() }
}
# The (volume serial, file id) of a folder as Python's os.lstat reports them (st_dev, st_ino), in decimal: FILE_ID_INFO of the folder itself, never
# of a link target. $null when the call fails or the file id does not fit 64 bits.
function Get-QaRootIdentity([string]$Path) {
  if (-not ('ModOps.SkyrimQaAutoIdentity' -as [type])) {
    Add-Type -Namespace ModOps -Name SkyrimQaAutoIdentity -MemberDefinition @'
[DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
private static extern System.IntPtr CreateFileW(string name, uint access, uint share, System.IntPtr security, uint disposition, uint flags, System.IntPtr template);
[DllImport("kernel32.dll", SetLastError = true)]
private static extern bool GetFileInformationByHandleEx(System.IntPtr file, int infoClass, byte[] buffer, uint size);
[DllImport("kernel32.dll", SetLastError = true)]
private static extern bool CloseHandle(System.IntPtr handle);
public static string[] Id(string path) {
  System.IntPtr h = CreateFileW(path, 0x80u, 7u, System.IntPtr.Zero, 3u, 0x02200000u, System.IntPtr.Zero);
  if (h == new System.IntPtr(-1)) { return null; }
  try {
    byte[] b = new byte[24];
    if (!GetFileInformationByHandleEx(h, 18, b, 24u)) { return null; }
    if (System.BitConverter.ToUInt64(b, 16) != 0UL) { return null; }
    return new string[] { System.BitConverter.ToUInt64(b, 0).ToString(), System.BitConverter.ToUInt64(b, 8).ToString() };
  } finally { CloseHandle(h); }
}
'@
  }
  return [ModOps.SkyrimQaAutoIdentity]::Id($Path)
}
# One bounded native run for the automated mode. It writes the same <Name>.native.json record as Invoke-QaRecordedNative into $RecordDir (none for
# the calls before the output folder exists) but returns the result instead of throwing on a failed reason, so the caller can name the cause.
function Invoke-QaAutoNative([string]$Name, [string]$FilePath, [string[]]$NativeArgs, [int]$TimeoutSec, [string]$RecordDir) {
  . (Join-Path $PSScriptRoot '..\development\Bounded-Native.ps1')
  $utf8 = $env:PYTHONUTF8; $io = $env:PYTHONIOENCODING
  try {
    $env:PYTHONUTF8 = '1'; $env:PYTHONIOENCODING = 'utf-8'
    $native = Invoke-BoundedNative -FilePath $FilePath -ArgumentList $NativeArgs -TimeoutSeconds $TimeoutSec -MaxOutputBytes 4194304
  } finally { $env:PYTHONUTF8 = $utf8; $env:PYTHONIOENCODING = $io }
  if ($RecordDir) {
    $recordPath = Join-Path $RecordDir "$Name.native.json"
    if (Test-Path -LiteralPath $recordPath) { throw "fresh native record required: $recordPath" }
    [IO.File]::WriteAllText($recordPath, ([ordered]@{ executable = $FilePath; argv = $NativeArgs; timeout_seconds = $TimeoutSec; native_result = $native } | ConvertTo-Json -Depth 12), [Text.UTF8Encoding]::new($false))
  }
  return $native
}
function Test-QaAutoNativeClean($Native) { return ($Native.Reason -cin 'PASS', 'NONZERO_EXIT' -and $Native.RootProcessExited -eq $true -and $Native.ProcessTreeClean -eq $true) }
# The folder of the run that holds the pinned inputs: the one ancestor (at most 8 levels up) carrying the autopilot run marker, which must also hold the
# output folder. $null when there is none, more than one, or the output folder lies elsewhere.
function Find-QaAutoRunDir([string]$InputsFull, [string]$OutFull) {
  $found = @(); $dir = [IO.Path]::GetDirectoryName($InputsFull)
  for ($level = 0; $level -lt 8 -and $dir; $level++) {
    $marker = Join-Path $dir '.modops-autopilot'
    if ([IO.File]::Exists($marker)) {
      try { if ([Text.Encoding]::ASCII.GetString([byte[]](Read-QaTrialFile $marker 64 'run marker')) -ceq "modops.autopilot-run.v1`n") { $found += $dir } } catch { }
    }
    $parent = [IO.Path]::GetDirectoryName($dir)
    if (-not $parent -or $parent -eq $dir) { break }
    $dir = $parent
  }
  if ($found.Count -ne 1 -or -not (Test-QaTrialUnder $OutFull $found[0])) { return $null }
  return $found[0]
}
# ASTRA-1: the pending marker must be bound to this run, the dedicated root and its launch plan, and the plan's session must be this producer's proven
# owned-job session. One bounded read-only call of the shared validator; anything but a clean exit 0 with ok true is $false. No bypass.
function Test-QaAutoMarkerBinding([string]$RunDir, [string]$Session, [string]$Python, [string]$Modops) {
  $json = Join-Path $RunDir ('work\qa-marker-' + [guid]::NewGuid().ToString('N') + '.json')
  try {
    $native = Invoke-QaAutoNative 'marker' $Python @('-B', $Modops, 'autopilot', '--verify-launch-marker', $RunDir, '--session', $Session, '--json', $json) $script:QaAutoBudget.marker_binding $null
    if (-not (Test-QaAutoNativeClean $native) -or $native.Reason -cne 'PASS' -or $native.ExitCode -ne 0) { return $false }
    $doc = ConvertFrom-QaTrialJson (Read-QaTrialFile $json 65536 'marker verdict') 'marker verdict'
    return ((Test-QaAutoKeys $doc 'schema', 'ok', 'mode', 'problem', 'session', 'run') -and (Test-QaTrialString $doc.schema 'modops.autopilot-launch-marker-check.v1') -and $doc.ok -is [bool] -and $doc.ok -and
      $null -eq $doc.problem -and (Test-QaTrialString $doc.mode 'live') -and (Test-QaTrialString $doc.session $Session))
  } catch { return $false }
  finally { try { if (Test-Path -LiteralPath $json) { [IO.File]::Delete($json) } } catch { } }
}
# The authorization check: observed_launch honoured, and the policy, consent and exemption-rule digests equal the frozen ones (ASTRA-8). $null, or a
# reason. The rule digest has no field of the status: it is the key of the policy file whose bytes the status digest binds, and the rule document.
function Test-QaAutoPolicy($Auto, [string]$Python, [string]$Modops, [string]$RunDir) {
  $json = Join-Path $RunDir ('work\qa-autonomy-' + [guid]::NewGuid().ToString('N') + '.json')
  try {
    $native = Invoke-QaAutoNative 'autonomy' $Python @('-B', $Modops, 'autonomy-status', '--json', $json) $script:QaAutoBudget.autonomy_status $null
    if (-not (Test-QaAutoNativeClean $native) -or $native.ExitCode -ne 0) { return 'STATUS_UNAVAILABLE' }
    $status = ConvertFrom-QaTrialJson (Read-QaTrialFile $json 4194304 'autonomy status') 'autonomy status'
    $path = $status.code_paths.observed_launch
    if ($path -isnot [pscustomobject] -or $path.honoured -isnot [bool] -or -not $path.honoured) { return 'NOT_HONOURED' }
    if (-not (Test-QaTrialString $status.policy_sha256 $Auto.doc.autonomy.policy_sha256) -or -not (Test-QaTrialString $status.consent_sha256 $Auto.doc.autonomy.consent_sha256)) { return 'DIGEST_CHANGED' }
    $checkout = Join-Path $PSScriptRoot '..\..'
    $policyBytes = Read-QaTrialFile (Get-QaTrialFullPath (Join-Path $checkout 'config\autonomy-policy.json') 'autonomy policy') 1048576 'autonomy policy'
    $rule = Read-QaTrialFile (Get-QaTrialFullPath (Join-Path $checkout 'docs\development\dedicated-instance-exemption.md') 'exemption rule') 1048576 'exemption rule'
    if ((Get-QaTrialSha256 $policyBytes) -cne $Auto.doc.autonomy.policy_sha256 -or (Get-QaTrialSha256 $rule) -cne $Auto.doc.autonomy.rule_sha256) { return 'DIGEST_CHANGED' }
    $policy = ConvertFrom-QaTrialJson $policyBytes 'autonomy policy'
    if (-not (Test-QaTrialString $policy.observed_launch_exemption_rule_sha256 $Auto.doc.autonomy.rule_sha256)) { return 'DIGEST_CHANGED' }
    return $null
  } catch { return 'STATUS_UNREADABLE' }
  finally { try { if (Test-Path -LiteralPath $json) { [IO.File]::Delete($json) } } catch { } }
}
# The re-enumerated program files of the dedicated instance against the program manifest the launcher froze in the marker: ModOrganizer.exe, top-level
# *.dll and usvfs*, plugins/** (without __pycache__), dlls/ and platforms/, exact membership, sizes and SHA256 (mirror of
# modops.dedicated_program_manifest; at most 4096 files, 16384 entries, 1 GiB and $Seconds). $null, or the reason. A link, a special file, an
# incomplete observation, a passed bound or time limit all refuse (R3 finding 8).
function Test-QaAutoProgramManifest([string]$Root, [string]$MarkerPath, [string]$ProgramSha256, [double]$Seconds) {
  $clock = [Diagnostics.Stopwatch]::StartNew()
  try {
    $marker = ConvertFrom-QaTrialJson (Read-QaTrialFile $MarkerPath 4194304 'dedicated marker') 'dedicated marker'
    $program = $marker.program
    if (-not (Test-QaAutoKeys $program 'files', 'count', 'bytes', 'sha256') -or -not (Test-QaTrialString $program.sha256 $ProgramSha256) -or $program.files -isnot [array]) { return 'MANIFEST_UNREADABLE' }
    $frozen = New-Object 'System.Collections.Generic.Dictionary[string,object]' ([StringComparer]::Ordinal)
    foreach ($row in $program.files) {
      if (-not (Test-QaAutoKeys $row 'path', 'bytes', 'sha256') -or $row.path -isnot [string] -or -not (Test-QaAutoCount $row.bytes 1073741824) -or -not (Test-QaAutoHex $row.sha256) -or $frozen.ContainsKey($row.path)) { return 'MANIFEST_UNREADABLE' }
      $frozen[$row.path] = $row
    }
    $entries = 0; $total = [long]0; $stack = New-Object System.Collections.Stack; $found = New-Object System.Collections.ArrayList
    foreach ($entry in [IO.DirectoryInfo]::new($Root).EnumerateFileSystemInfos()) {
      $entries++
      if ($entries -gt 16384) { return 'MANIFEST_LIMIT' }
      if ($clock.Elapsed.TotalSeconds -gt $Seconds) { return 'MANIFEST_TIMEOUT' }
      $low = $entry.Name.ToLowerInvariant()
      $wanted = ($low -ceq 'modorganizer.exe' -or $low.EndsWith('.dll', [StringComparison]::Ordinal) -or $low.StartsWith('usvfs', [StringComparison]::Ordinal))
      $tree = ($low -ceq 'plugins' -or $low -ceq 'dlls' -or $low -ceq 'platforms')
      if (-not ($wanted -or $tree)) { continue }
      if (([int]$entry.Attributes -band 0x400) -ne 0) { return 'MANIFEST_LINK' }
      if ($entry -is [IO.DirectoryInfo]) { $stack.Push(@($entry.FullName, ($entry.Name + '/'), $low)) }
      elseif ($wanted) { [void]$found.Add(@($entry.Name, $entry.FullName, [long]$entry.Length)) }
      else { return 'MANIFEST_SPECIAL' }
    }
    while ($stack.Count) {
      $item = $stack.Pop()
      foreach ($entry in [IO.DirectoryInfo]::new($item[0]).EnumerateFileSystemInfos()) {
        $entries++
        if ($entries -gt 16384) { return 'MANIFEST_LIMIT' }
        if ($clock.Elapsed.TotalSeconds -gt $Seconds) { return 'MANIFEST_TIMEOUT' }
        if (([int]$entry.Attributes -band 0x400) -ne 0) { return 'MANIFEST_LINK' }
        if ($entry -is [IO.DirectoryInfo]) {
          if (-not ($item[2] -ceq 'plugins' -and $entry.Name.ToLowerInvariant() -ceq '__pycache__')) { $stack.Push(@($entry.FullName, ($item[1] + $entry.Name + '/'), $item[2])) }
        } else { [void]$found.Add(@(($item[1] + $entry.Name), $entry.FullName, [long]$entry.Length)) }
      }
    }
    if ($found.Count -gt 4096) { return 'MANIFEST_LIMIT' }
    $disk = New-Object 'System.Collections.Generic.Dictionary[string,object]' ([StringComparer]::Ordinal)
    foreach ($file in $found) {
      $total += $file[2]
      if ($total -gt 1073741824) { return 'MANIFEST_LIMIT' }
      $hash = Get-QaAutoFileSha256 $file[1] $clock $Seconds
      if ($null -eq $hash) { return 'MANIFEST_TIMEOUT' }
      $disk[$file[0]] = @{ bytes = $file[2]; sha256 = $hash }
    }
    if ($disk.Count -ne $frozen.Count) { return 'MANIFEST_CHANGED' }
    foreach ($rel in $frozen.Keys) {
      if (-not $disk.ContainsKey($rel) -or $disk[$rel].bytes -ne $frozen[$rel].bytes -or $disk[$rel].sha256 -cne $frozen[$rel].sha256) { return 'MANIFEST_CHANGED' }
    }
    if ($clock.Elapsed.TotalSeconds -gt $Seconds) { return 'MANIFEST_TIMEOUT' }
    return $null
  } catch { return 'MANIFEST_UNREADABLE' }
}
# The dedicated assertions (2.3 step 2, again at step 8): the configured MO2 root is the frozen one, still the folder of the frozen identity, and its
# marker, ModOrganizer.ini and portable.txt are the frozen bytes. -Exe adds the SHA256 of ModOrganizer.exe. $null, or the reason. No INI parsing.
function Test-QaAutoDedicated($Auto, [bool]$Exe) {
  try {
    $root = Get-QaTrialFullPath (Get-QaMo2Root) 'MO2 root'
    if (-not (Test-QaAutoSamePath $root $Auto.doc.dedicated.root)) { return 'ROOT' }
    $id = Get-QaRootIdentity $root
    if ($null -eq $id -or $id[0] -cne $Auto.doc.dedicated.root_id[0] -or $id[1] -cne $Auto.doc.dedicated.root_id[1]) { return 'ROOT_ID' }
    if ((Get-QaTrialSha256 (Read-QaTrialFile (Join-Path $root 'modops\dedicated-instance.json') 4194304 'dedicated marker')) -cne $Auto.doc.dedicated.marker_sha256) { return 'MARKER' }
    $ini = Read-QaTrialFile (Join-Path $root 'ModOrganizer.ini') 1048576 'ModOrganizer.ini'
    if ($ini.Length -ne $Auto.doc.mo2_ini.bytes -or (Get-QaTrialSha256 $ini) -cne $Auto.doc.mo2_ini.sha256) { return 'INI' }
    if ((Get-QaTrialSha256 (Read-QaTrialFile (Join-Path $root 'portable.txt') 1048576 'portable.txt')) -cne $Auto.doc.portable_sha256) { return 'PORTABLE' }
    if ($Exe) {
      $hash = Get-QaAutoFileSha256 (Join-Path $root 'ModOrganizer.exe') ([Diagnostics.Stopwatch]::StartNew()) 60
      if ($null -eq $hash -or $hash -cne $Auto.doc.mo2_exe_sha256) { return 'EXE' }
    }
    return $null
  } catch { return 'UNREADABLE' }
}
function Read-QaAutoInputs([string]$Path) {
  $full = Get-QaTrialFullPath $Path 'automated inputs'
  $bytes = Read-QaTrialFile $full 262144 'automated inputs'
  $doc = ConvertFrom-QaTrialJson $bytes 'automated inputs'
  $skip = if ($bytes.Length -ge 3 -and $bytes[0] -eq 0xEF -and $bytes[1] -eq 0xBB -and $bytes[2] -eq 0xBF) { 3 } else { 0 }
  if (-not (Test-QaJsonUniqueKeys ([Text.Encoding]::UTF8.GetString($bytes, $skip, $bytes.Length - $skip)))) { throw 'the automated inputs name a key twice' }
  $problem = Test-QaAutoInputsShape $doc
  if ($problem) { throw "the automated inputs are malformed ($problem)" }
  return [ordered]@{ path = $full; bytes = $bytes.Length; sha256 = (Get-QaTrialSha256 $bytes); doc = $doc }
}
# The pinned plan, candidates, request and facts files and the captured sources folder are still the bytes the inputs name; the inputs file itself too.
function Assert-QaAutoInputsUnchanged($Auto, [string]$Stage) {
  $doc = $Auto.doc
  foreach ($name in 'plan', 'candidates', 'request', 'facts') {
    $bytes = Read-QaTrialFile $doc.$name.path 16777216 "pinned $name"
    if ($bytes.Length -ne $doc.$name.bytes -or (Get-QaTrialSha256 $bytes) -cne $doc.$name.sha256) { throw "the pinned $name changed ${Stage}: $($doc.$name.path)" }
  }
  if ((Get-QaTrialSha256 (Read-QaTrialFile $Auto.path 262144 'automated inputs')) -cne $Auto.sha256) { throw "the automated inputs changed ${Stage}" }
  $dir = $doc.sources.dir
  Assert-QaTrialPlainPath $dir 'pinned sources folder'
  $names = New-Object 'System.Collections.Generic.List[string]'
  foreach ($entry in [IO.Directory]::EnumerateFileSystemEntries($dir)) {
    if ($names.Count -ge 512) { throw "the pinned sources folder holds too many entries ${Stage}" }
    [void]$names.Add([IO.Path]::GetFileName($entry))
  }
  if ($names.Count -ne $doc.sources.files.Count) { throw "the pinned sources folder changed ${Stage}" }
  foreach ($file in $doc.sources.files) {
    if ($names -cnotcontains $file.name) { throw "the pinned sources folder changed ${Stage}: $($file.name)" }
    $bytes = Read-QaTrialFile (Join-Path $dir $file.name) 16777216 'pinned source'
    if ($bytes.Length -ne $file.bytes -or (Get-QaTrialSha256 $bytes) -cne $file.sha256) { throw "a pinned source changed ${Stage}: $($file.name)" }
  }
}
# The owner's own profile names (rules formal_profile and qa_profile), which no exemption may name. $null when the rules cannot be read: nothing is then exempt.
function Get-QaAutoOwnerProfiles {
  try {
    $path = if ($env:MODOPS_RULES) { $env:MODOPS_RULES } else { Join-Path $PSScriptRoot '..\..\config\modops-rules.json' }
    if (-not [IO.File]::Exists($path)) { return , @() }
    $rules = ConvertFrom-QaTrialJson (Read-QaTrialFile $path 1048576 'rules') 'rules'
    $names = @()
    foreach ($key in 'formal_profile', 'qa_profile') {
      $member = @($rules.PSObject.Properties | Where-Object { $_.Name -ceq $key })
      if ($member.Count -eq 1 -and $member[0].Value -is [string] -and $member[0].Value) { $names += $member[0].Value }
    }
    return , $names
  } catch { return $null }
}
# Rule v1 re-verified for one uncovered <profiles>\<name>\saves folder (2.3 step 6): the profile is listed in the frozen exempt list and the receipt it names
# is that file, an automated-policy receipt of this trial profile in this instance, the profile keeps local saves and is neither of the owner's profiles.
# dir_id is not re-derived here (Python did at the dispatch gate). Reads are charged to a 16 MiB per receipt and 64 MiB total limit.
$script:QaAutoExemptBytes = [long]0
function Test-QaAutoExempt([string]$Need, [string]$Mo2, [string]$ProfilesDir) {
  try {
    if ($null -eq $script:QaAuto -or $null -eq $script:QaAutoExempt -or $null -eq $script:QaAutoOwnerProfiles) { return $false }
    if (-not [string]::Equals([IO.Path]::GetFileName($Need), 'saves', [StringComparison]::Ordinal)) { return $false }
    $profileDir = [IO.Path]::GetDirectoryName($Need)
    if (-not [string]::Equals([IO.Path]::GetDirectoryName($profileDir), $ProfilesDir.TrimEnd('\'), [StringComparison]::OrdinalIgnoreCase)) { return $false }
    $name = [IO.Path]::GetFileName($profileDir)
    $row = @($script:QaAutoExempt | Where-Object { [string]::Equals($_.profile, $name, [StringComparison]::Ordinal) })
    if ($row.Count -ne 1 -or -not ($name -cmatch '^(?<trial>.+) -nm-(?<iid>[0-9a-f]{12})\z')) { return $false }
    $trialName = $Matches['trial']; $iid = $Matches['iid']
    if ($row[0].receipt -cne "modops/new-installs/$iid/receipt.json" -or [string]::Equals($name, $ProfileName, [StringComparison]::Ordinal)) { return $false }
    foreach ($owner in $script:QaAutoOwnerProfiles) { if ([string]::Equals($name, $owner, [StringComparison]::OrdinalIgnoreCase)) { return $false } }
    $raw = Read-QaTrialFile (Join-Path $Mo2 "modops\new-installs\$iid\receipt.json") 16777216 'exempt receipt'
    $script:QaAutoExemptBytes += $raw.Length
    if ($script:QaAutoExemptBytes -gt 67108864 -or (Get-QaTrialSha256 $raw) -cne $row[0].receipt_sha256) { return $false }
    $doc = ConvertFrom-QaTrialJson $raw 'exempt receipt'
    return ((Test-QaTrialString $doc.catalogue.qualification 'automated-policy') -and (Test-QaTrialString $doc.review.kind 'automated-policy') -and $doc.review.trial_only -is [bool] -and $doc.review.trial_only -and
      (Test-QaTrialString $doc.profile.name $name) -and (Test-QaTrialString $doc.trial $trialName) -and $doc.target.mo2 -is [string] -and (Test-QaAutoSamePath $doc.target.mo2 $Mo2) -and (Test-QaLocalSaves $profileDir))
  } catch { return $false }
}
# The formal-save check of the automated mode: Test-QaFormalSaves with a file bound and a time limit. A bound or an error is Unverified (a reason of
# QaAutoFormalReasons), never a pass. Added, Removed and Changed are sorted lower-case paths.
function Test-QaFormalSavesBounded([string]$Baseline) {
  $clock = [Diagnostics.Stopwatch]::StartNew(); $unverified = $null
  $base = ConvertFrom-QaTrialJson (Read-QaTrialFile $Baseline 33554432 'formal-save baseline') 'formal-save baseline'
  $expected = @{}
  foreach ($f in @($base.files)) { $expected[([string]$f.path).ToLowerInvariant()] = [string]$f.sha256 }
  $current = @{}
  :roots foreach ($root in @($base.roots)) {
    if (-not [IO.Directory]::Exists($root)) { continue }
    try {
      foreach ($file in [IO.Directory]::EnumerateFiles($root, '*', [IO.SearchOption]::AllDirectories)) {
        if ($current.Count -ge $script:QaFormalMaxFiles) { $unverified = 'FILE_LIMIT'; break roots }
        $hash = Get-QaAutoFileSha256 $file $clock $script:QaFormalSeconds
        if ($null -eq $hash) { $unverified = 'DEADLINE'; break roots }
        $current[$file.ToLowerInvariant()] = $hash
      }
    } catch { $unverified = 'ERROR'; break roots }
  }
  $added = @($current.Keys | Where-Object { -not $expected.ContainsKey($_) } | Sort-Object)
  $removed = @($expected.Keys | Where-Object { -not $current.ContainsKey($_) } | Sort-Object)
  $changed = @($expected.Keys | Where-Object { $current.ContainsKey($_) -and -not [string]::Equals($current[$_], $expected[$_], [StringComparison]::OrdinalIgnoreCase) } | Sort-Object)
  return [pscustomobject]@{ Pass = (-not $unverified -and -not ($added.Count + $removed.Count + $changed.Count)); Current = $current.Count; Added = $added; Removed = $removed; Changed = $changed; Unverified = $unverified }
}
function Save-QaAutoResult {
  $allowed = $script:QaAutoKeysEarly + $script:QaAutoKeysEarlyOptional + $script:QaAutoKeysPrestartOptional + $script:QaAutoKeysStartedRequired + $script:QaAutoKeysStartedOptional
  foreach ($key in $script:QaR.Keys) { if ($allowed -cnotcontains $key) { throw "result.json would carry the unmodelled key $key" } }
  [IO.File]::WriteAllText($script:QaRPath, ($script:QaR | ConvertTo-Json -Depth 12), [Text.UTF8Encoding]::new($false))
}
# evidence-manifest.json (flat: every file of the output folder with size and SHA256) and the digest line, the last thing printed; then the end.
function Complete-QaAuto([int]$Code) {
  if (@(0, 1, 3, 4) -notcontains $Code) { $Code = 1 }
  $files = @(); $dirs = @(); $unreadable = @()
  $clock = [Diagnostics.Stopwatch]::StartNew()
  $listed = New-Object System.Collections.ArrayList
  foreach ($entry in [IO.DirectoryInfo]::new($script:OutDir).EnumerateFileSystemInfos()) {
    if ($listed.Count -ge 512) { $unreadable += '*ENTRY_LIMIT'; break }
    [void]$listed.Add($entry)
  }
  $entries = $listed.ToArray()
  $order = [string[]]@($entries | ForEach-Object { $_.Name })
  [Array]::Sort($order, $entries, [StringComparer]::Ordinal)
  foreach ($entry in $entries) {
    if ($entry -is [IO.DirectoryInfo]) { $dirs += $entry.Name; continue }
    $hash = $null
    try { if ((([int]$entry.Attributes -band 0x400) -eq 0)) { $hash = Get-QaAutoFileSha256 $entry.FullName $clock $script:QaAutoBudget.manifest } } catch { $hash = $null }
    if ($null -eq $hash) { $unreadable += $entry.Name } else { $files += [ordered]@{ name = $entry.Name; bytes = [long]$entry.Length; sha256 = $hash } }
  }
  $manifest = [ordered]@{ schema = 'modops.qa-trial-evidence-manifest.v1'; session = $script:QaAutoSession; exit = $Code; files = $files; dirs = $dirs; unreadable = $unreadable }
  $bytes = [Text.UTF8Encoding]::new($false).GetBytes(($manifest | ConvertTo-Json -Depth 6 -Compress))
  $stream = [IO.File]::Open((Join-Path $script:OutDir 'evidence-manifest.json'), [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
  try { $stream.Write($bytes, 0, $bytes.Length) } finally { $stream.Dispose() }
  'modops-trial-evidence-v1 session=' + $script:QaAutoSession + ' manifest_sha256=' + (Get-QaTrialSha256 $bytes) + ' manifest_bytes=' + $bytes.Length + ' exit=' + $Code
  exit $Code
}
# A not-started result (an early owner refusal, a formal-precheck failure or a pre-start refusal) and the end.
function Stop-QaAutoNotStarted([string]$Reason, [int]$Code) {
  $script:QaR.not_started = $Reason
  $script:QaR.owner_idle_s = [math]::Round($script:QaAutoIdle, 1)
  $script:QaR.finished = (Get-Date).ToUniversalTime().ToString('o')
  Save-QaAutoResult
  Complete-QaAuto $Code
}
# A failure after the output folder and the result exist, before any game call: a closed reason beside the text.
function Stop-QaAutoBinding([string]$Reason, [string]$Text) {
  if ($script:QaAutoBindingReasons -cnotcontains $Reason) { $Reason = 'OTHER' }
  $script:QaR.trial_binding_failure = if ($Text.Length -gt 600) { $Text.Substring(0, 600) } else { $Text }
  $script:QaR.trial_binding_reason = $Reason
  Stop-QaAutoNotStarted 'TRIAL_BINDING_FAILED' 1
}
# A binding failure with its reason: the caller's catch reads $script:QaAutoReason.
function Stop-QaAutoReason([string]$Reason, [string]$Text) { $script:QaAutoReason = $Reason; throw $Text }
# The automated pre-audit (2.3 step 5): the argv autopilot's audit stage uses (never --admission), bounded by -PreauditTimeoutSec, accepted through
# Test-QaTrialAuditLaunchGate and Test-QaTrialSeedIniBinding (ASTRA-9); its findings and human actions must be the audit autopilot recorded. Returns the
# binding (v2) to publish, the audit's profile-file hashes, the nested audit and the gate verdict. A failure names its reason (Stop-QaAutoReason) and throws.
function Invoke-QaAutoPreaudit([System.Collections.IDictionary]$T, $Auto, [string]$Python, [string]$Modops, [string]$ProfileDir) {
  $doc = $Auto.doc
  try {
    Assert-QaTrialProfileSpelling $T.mo2_root $ProfileName
    Assert-QaTrialInputsUnchanged $T 'after the formal-save pre-check' $false
    Assert-QaAutoInputsUnchanged $Auto 'before the pre-audit'
  } catch { Stop-QaAutoReason 'INPUTS_CHANGED' $_.Exception.Message }
  $reportPath = Join-Path $script:OutDir 'trial-preaudit.json'
  $recordPath = Join-Path $script:OutDir 'trial-preaudit.native.json'
  if (Test-Path -LiteralPath $reportPath) { throw "fresh pre-audit report required: $reportPath" }
  $argv = @('-B', $Modops, '--mo2', $T.mo2_root, '--report', $reportPath, 'audit-new-trial', '--plan', $doc.plan.path, '--candidates', $doc.candidates.path,
    '--request', $doc.request.path, '--facts', $doc.facts.path, '--sources', $doc.sources.dir, '--target-mo2', $T.mo2_root, '--receipt', $T.receipt.path,
    '--record-overrides', '--container-layer')
  $native = Invoke-QaAutoNative 'trial-preaudit' $Python $argv $PreauditTimeoutSec $script:OutDir
  if ($native.Reason -ceq 'DEADLINE_EXCEEDED') { Stop-QaAutoReason 'PREAUDIT_TIMEOUT' "the pre-audit passed its $PreauditTimeoutSec s limit; see $recordPath" }
  if (-not (Test-QaAutoNativeClean $native)) { Stop-QaAutoReason 'OTHER' "the pre-audit did not finish cleanly (reason $($native.Reason)); see $recordPath" }
  $reportBytes = Read-QaTrialFile $reportPath 16777216 'pre-audit report'
  $report = ConvertFrom-QaTrialJson $reportBytes 'pre-audit report'
  $gate = Test-QaTrialAuditLaunchGate $report $native.ExitCode
  if ($gate.verdict -cne 'LAUNCHABLE_PASS' -and $gate.verdict -cne 'LAUNCHABLE_INCOMPLETE') { Stop-QaAutoReason 'PREAUDIT_BLOCKED' ('the pre-audit is not launchable: ' + ($gate.blocking -join ', ')) }
  $audit = $report.audit
  $bound = $audit.receipt
  if ($bound -isnot [pscustomobject] -or $bound.path -isnot [string] -or -not [string]::Equals($bound.path, $T.receipt.path, [StringComparison]::OrdinalIgnoreCase) -or
      -not (Test-QaTrialInteger $bound.bytes $T.receipt.bytes) -or -not (Test-QaTrialString $bound.sha256 $T.receipt.sha256) -or -not (Test-QaTrialString $bound.install_id $T.receipt.install_id)) {
    throw 'the audit did not bind this exact receipt (path, bytes, SHA256, installation id)'
  }
  if (-not (Test-QaTrialString (Get-QaTrialReportInput $report $T.receipt.path) $T.receipt.sha256)) { throw 'the pre-audit report inputs do not bind the receipt bytes' }
  if ($audit.profile -isnot [pscustomobject] -or $audit.profile.sha256 -isnot [pscustomobject]) { throw 'the audit holds no profile file hash map' }
  $auditProfile = @{}
  foreach ($property in $audit.profile.sha256.PSObject.Properties) {
    if ($property.Value -isnot [string] -or $property.Value -cnotmatch '^[0-9a-f]{64}$') { throw "the audit profile hash of $($property.Name) is malformed" }
    if ($auditProfile.ContainsKey($property.Name.ToLowerInvariant())) { throw "the audit profile hash map names $($property.Name) twice" }
    $auditProfile[$property.Name.ToLowerInvariant()] = $property.Value
  }
  foreach ($required in 'modlist.txt', 'plugins.txt', 'loadorder.txt') { if (-not $auditProfile.ContainsKey($required)) { throw "the audit profile hash map has no $required" } }
  # What the audit found must be what autopilot recorded when it audited the same receipt (sorted unique code and severity rows, the human codes).
  $rows = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::Ordinal)
  foreach ($row in $report.findings) { [void]$rows.Add($row.code + "`t" + $row.severity) }
  $humans = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::Ordinal)
  foreach ($row in $report.human_actions) { [void]$humans.Add($row.code) }
  $seen = [string[]]@($rows); [Array]::Sort($seen, [StringComparer]::Ordinal)
  $seenHuman = [string[]]@($humans); [Array]::Sort($seenHuman, [StringComparer]::Ordinal)
  $recorded = [string[]]@($doc.audit.findings | ForEach-Object { $_.code + "`t" + $_.severity })
  if ($gate.verdict -cne $doc.audit.verdict -or ($seen -join "`n") -cne ($recorded -join "`n") -or ($seenHuman -join "`n") -cne (([string[]]@($doc.audit.human_codes)) -join "`n")) {
    Stop-QaAutoReason 'PREAUDIT_DRIFT' 'the pre-audit findings differ from the audit autopilot recorded for this receipt'
  }
  $receiptDoc = ConvertFrom-QaTrialJson $T.receipt.raw 'trial receipt'
  $why = Test-QaTrialSeedIniBinding $receiptDoc $audit $ProfileDir
  if ($why) { Stop-QaAutoReason 'SEED_INI' "the seeded Skyrim.ini or SkyrimCustom.ini of the trial profile are not the seeded files ($why)" }
  try {
    Assert-QaTrialInputsUnchanged $T 'after the pre-audit' $true
    Assert-QaAutoInputsUnchanged $Auto 'after the pre-audit'
  } catch { Stop-QaAutoReason 'INPUTS_CHANGED' $_.Exception.Message }
  $receiptProfile = $receiptDoc.profile
  if ($receiptProfile -isnot [pscustomobject] -or $receiptProfile.name -isnot [string] -or $receiptProfile.dir_id -isnot [array] -or $receiptProfile.dir_id.Count -ne 2) { throw 'the receipt holds no profile name and dir_id' }
  foreach ($idPart in $receiptProfile.dir_id) {
    if ($idPart -isnot [int] -and $idPart -isnot [long] -and $idPart -isnot [decimal] -and $idPart -isnot [double]) { throw 'the receipt profile dir_id is not two numbers' }
  }
  if (-not [string]::Equals($receiptProfile.name, $ProfileName, [StringComparison]::Ordinal)) { throw "the receipt's profile is $($receiptProfile.name), not exactly -ProfileName $ProfileName" }
  Assert-QaTrialProfileSpelling $T.mo2_root $ProfileName
  if ($null -ne $receiptDoc.install_id -and -not (Test-QaTrialString $receiptDoc.install_id $T.receipt.install_id)) { throw 'the receipt names another installation id than its folder' }
  $recordBytes = Read-QaTrialFile $recordPath 67108864 'pre-audit native record'
  $binding = [ordered]@{
    schema = 'modops.qa-trial-binding.v2'
    mo2_root = $T.mo2_root
    receipt = [ordered]@{ path = $T.receipt.path; bytes = $T.receipt.bytes; sha256 = $T.receipt.sha256; install_id = $T.receipt.install_id }
    profile = [ordered]@{ name = $receiptProfile.name; dir_id = @($receiptProfile.dir_id) }
    admission = $null
    audit_report = [ordered]@{ path = $reportPath; bytes = $reportBytes.Length; sha256 = (Get-QaTrialSha256 $reportBytes) }
    native_record = [ordered]@{ path = $recordPath; sha256 = (Get-QaTrialSha256 $recordBytes) }
    formal_baseline = [ordered]@{ path = $T.baseline.path; bytes = $T.baseline.bytes; sha256 = $T.baseline.sha256 }
    scenarios = @()
    toolkit = $T.toolkit
    profile_lists_match_audit = $false
    runtime_ready = $false
    accepted = $false
    authorizes_write = $false
    note = 'unsigned local evidence: the hashes bind bytes this script read, not their authenticity; the pre-audit is not a lock, so the trial profile may change between the audit and the launch; the toolkit hashes bind the listed bundled files only, not Python, .NET, the OS or site-packages, and the run is not hermetic'
    automated_inputs = [ordered]@{ path = $Auto.path; sha256 = $Auto.sha256 }
    preaudit = [ordered]@{ verdict = $gate.verdict; blocking_codes = @() }
    exempt = @($doc.exempt | ForEach-Object { [ordered]@{ profile = $_.profile; receipt = $_.receipt; receipt_sha256 = $_.receipt_sha256; dir_id = @($_.dir_id) } })
    rule_sha256 = $doc.rule_sha256
    dedicated = [ordered]@{ root = $doc.dedicated.root; root_id = @($doc.dedicated.root_id); marker_sha256 = $doc.dedicated.marker_sha256; program_sha256 = $doc.dedicated.program_sha256
      portable_sha256 = $doc.portable_sha256; mo2_ini = [ordered]@{ sha256 = $doc.mo2_ini.sha256; bytes = $doc.mo2_ini.bytes }; mo2_exe_sha256 = $doc.mo2_exe_sha256; real_instance = $doc.dedicated.real_instance }
  }
  return [ordered]@{ binding = $binding; audit_profile = $auditProfile; audit = $audit; receipt = $receiptDoc }
}
# The automated launch. Never returns: every path ends in Stop-QaPreRefusal (before the output folder exists) or Complete-QaAuto (after it).
function Invoke-QaAutomatedLaunch {
  $python = if ($env:MODOPS_PYTHON) { $env:MODOPS_PYTHON } else { 'python' }
  $modops = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\tools\modops.py'))
  $contract = Get-QaOwnedContract
  $script:QaAutoSession = $contract.session
  # ---- before the output folder exists: one refusal line each ----
  $runDir = $null
  try { $runDir = Find-QaAutoRunDir (Get-QaTrialFullPath $TrialAutomatedInputs 'automated inputs') (Get-QaTrialFullPath $OutDir 'OutDir') } catch { $runDir = $null }
  if ($null -eq $runDir -or -not (Test-QaAutoMarkerBinding $runDir $script:QaAutoSession $python $modops)) { Stop-QaPreRefusal 'MARKER_BINDING' }
  $auto = $null
  try { $auto = Read-QaAutoInputs $TrialAutomatedInputs } catch { $auto = $null }
  if ($null -eq $auto) { Stop-QaPreRefusal 'INPUTS' }
  $script:QaAuto = $auto
  $script:QaAutoExempt = @($auto.doc.exempt)
  $script:QaAutoOwnerProfiles = Get-QaAutoOwnerProfiles
  if (Test-QaAutoPolicy $auto $python $modops $runDir) { Stop-QaPreRefusal 'DISABLED' }
  if (Test-QaAutoDedicated $auto $true) { Stop-QaPreRefusal 'DEDICATED' }
  $gameData = Get-ModOpsSetting 'MODOPS_GAME_DATA' 'game_data'
  if (-not $gameData -or -not (Test-QaAutoSamePath $gameData $auto.doc.game_data)) { Stop-QaPreRefusal 'INPUTS' }
  # IDLE_THRESHOLD (D10, 2.3 step 3): after the contract, the marker binding, the authorization and the dedicated assertions; the threshold must be given, finite and
  # at least 600 seconds, and this producer enforces it at both idle gates.
  $idleParsed = 0.0
  if (-not $env:MODOPS_QA_IDLE_S -or -not [double]::TryParse($env:MODOPS_QA_IDLE_S, [Globalization.NumberStyles]::Float, [Globalization.CultureInfo]::InvariantCulture, [ref]$idleParsed) -or
      [double]::IsNaN($idleParsed) -or [double]::IsInfinity($idleParsed) -or $idleParsed -lt 600) { Stop-QaPreRefusal 'IDLE_THRESHOLD' }
  $script:QaAutoIdleNeed = $idleParsed
  $trial = $null
  $script:QaTrialPhase = 'PATH'
  $stage = [Diagnostics.Stopwatch]::StartNew()
  try { $trial = Initialize-QaTrialBinding } catch { $trial = $null }
  if ($null -eq $trial) { Stop-QaPreRefusal $(if ($script:QaTrialPhase -ceq 'COVERAGE') { 'COVERAGE' } else { 'PATH' }) }
  if ($stage.Elapsed.TotalSeconds -gt ($script:QaAutoBudget.toolkit_hashing + $script:QaAutoBudget.exemption_reads + $script:QaAutoBudget.quick_checks)) { Stop-QaPreRefusal 'PATH' }
  $script:OutDir = $trial.out_dir
  $script:FormalSavesBaseline = $trial.baseline.path
  $guardOk = $false
  try {
    foreach ($pinned in @($auto.doc.plan.path, $auto.doc.candidates.path, $auto.doc.request.path, $auto.doc.facts.path, $auto.path, $auto.doc.sources.dir)) {
      $full = Get-QaTrialFullPath $pinned 'a pinned input'
      Assert-QaTrialPlainPath $full 'a pinned input'
      if (Test-QaTrialOverlapDev $full $trial.out_dir) { throw "OutDir would hold or lie inside a pinned input: $full" }
    }
    Assert-QaAutoInputsUnchanged $auto 'before the output folder was created'
    $guardOk = $true
  } catch { $guardOk = $false }
  if (-not $guardOk) { Stop-QaPreRefusal 'INPUTS' }
  try { Assert-QaTrialBeforeOutput $trial; $guardOk = $true } catch { $guardOk = $false }
  if (-not $guardOk) { Stop-QaPreRefusal 'PATH' }
  $profileDir = Join-Path $script:Mo2Root "profiles\$ProfileName"
  if (-not (Test-QaLocalSaves $profileDir)) { Stop-QaPreRefusal 'COVERAGE' }
  # ---- the output folder and the result ----
  New-Item -ItemType Directory -Force -Path $script:OutDir | Out-Null
  $script:QaRPath = Join-Path $script:OutDir 'result.json'
  $verdictPath = Join-Path $script:OutDir 'verdict.json'
  $pendingVerdictPath = Join-Path $script:OutDir 'verdict.pending.json'
  $launchRecord = Join-Path $script:OutDir 'launch-identity.json'
  foreach ($existing in @($script:QaRPath, $verdictPath, $launchRecord, "$launchRecord.game.json")) {
    if (Test-Path -LiteralPath $existing) { throw "fresh launch evidence required: $existing" }
  }
  $script:QaR = [ordered]@{ skipped_screenshots_unfocused = 0; skipped_screenshots_target_unavailable = 0; skipped_screenshots_not_ready = 0; profile = $ProfileName
    started = (Get-Date).ToUniversalTime().ToString('o'); keep_running = $false; dialogs = @(); screenshots = @(); auto_frames_requested = $false }
  $mo2 = $trial.mo2_root
  $script:QaAutoIdle = 0.0
  try {
    # 3: the idle gate (D10, 600 s); 4: the formal pre-check, bounded and read-only. A refusal here runs neither the pre-audit nor qa-verdict.
    $script:QaAutoIdle = [double](Get-QaOwnerIdleSeconds)
    $formalBefore = $null
    try { $formalBefore = Test-QaFormalSavesBounded $trial.baseline.path } catch { $formalBefore = [pscustomobject]@{ Pass = $false; Current = 0; Unverified = 'ERROR' } }
    $script:QaR.formal_saves_before = [ordered]@{ pass = [bool]$formalBefore.Pass; count = [int]$formalBefore.Current }
    if (-not $formalBefore.Pass) {
      # A check that could not be completed (a bound, the deadline, an error) is not a proven change: it states its reason, and the reader maps it to FORMAL_SAVE_PROTECTION_FAILED (F-xr-3).
      if ($formalBefore.Unverified) { $script:QaR.formal_unverified_reason = $(if ($script:QaAutoFormalPrecheckReasons -ccontains [string]$formalBefore.Unverified) { [string]$formalBefore.Unverified } else { 'ERROR' }) }
      Stop-QaAutoNotStarted 'FORMAL_PRECHECK_FAILED' 1
    }
    if ($script:QaAutoIdle -lt $script:QaAutoIdleNeed) { Stop-QaAutoNotStarted 'OWNER_ACTIVE' 4 }
    # 5: the pre-audit and the binding
    $script:QaAutoReason = $null
    $prepared = $null
    try { $prepared = Invoke-QaAutoPreaudit $trial $auto $python $modops $profileDir }
    catch { Stop-QaAutoBinding $(if ($script:QaAutoReason) { $script:QaAutoReason } else { 'OTHER' }) $_.Exception.Message }
    $lists = [ordered]@{}
    foreach ($name in 'modlist.txt', 'plugins.txt', 'loadorder.txt', 'archives.txt') {
      $file = Join-Path $profileDir $name
      if (Test-Path -LiteralPath $file) { $lists[$name] = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant() }
    }
    $script:QaR.profile_lists_sha256 = $lists
    try {
      Assert-QaTrialListBinding $lists $prepared.audit_profile $profileDir
      Assert-QaTrialProfileSpelling $trial.mo2_root $ProfileName
      Assert-QaTrialDrivePins
      $prepared.binding.profile_lists_match_audit = $true
      $script:QaR.trial_binding = $prepared.binding
    } catch { Stop-QaAutoBinding 'OTHER' $_.Exception.Message }
    # 8: the last checks before MO2 is started, in order (ASTRA-8, ASTRA-9, R3 finding 8); none of them starts anything
    if (Test-QaAutoPolicy $auto $python $modops $runDir) { Stop-QaAutoBinding 'DISABLED' 'the observed_launch authorization or one of the frozen policy, consent and rule digests changed before the launch' }
    if (Test-QaAutoDedicated $auto $false) { Stop-QaAutoBinding 'DEDICATED' 'the dedicated instance (root identity, marker, portable.txt or ModOrganizer.ini) changed before the launch' }
    if (Test-QaAutoProgramManifest $mo2 (Join-Path $mo2 'modops\dedicated-instance.json') $auto.doc.dedicated.program_sha256 $script:QaAutoBudget.prestart_manifest) {
      Stop-QaAutoBinding 'DEDICATED' 'the program files of the dedicated instance are not the frozen manifest, or could not be observed completely in time'
    }
    $why = Test-QaTrialSeedIniBinding $prepared.receipt $prepared.audit $profileDir
    if ($why) { Stop-QaAutoBinding 'SEED_INI' "the seeded Skyrim.ini or SkyrimCustom.ini changed before the launch ($why)" }
    if ($script:QaAutoClock.Elapsed.TotalSeconds + $script:QaAutoPostStart -gt $script:QaAutoStageLimit) { Stop-QaAutoBinding 'OTHER' 'too little of the stage budget is left for the launch' }
    $script:QaAutoIdle = [double](Get-QaOwnerIdleSeconds)
    if ($script:QaAutoIdle -lt $script:QaAutoIdleNeed) { Stop-QaAutoNotStarted 'OWNER_ACTIVE' 4 }
    if (Test-QaSessionLocked) { Stop-QaAutoNotStarted 'SESSION_LOCKED' 4 }
    if (-not (Test-QaSteamAlive)) { Stop-QaAutoNotStarted 'STEAM_NOT_RUNNING' 4 }
    $busy = $true
    try { $census = Get-QaGuardedCensus; $busy = ($census.Complete -ne $true -or @($census.Processes).Count -gt 0); Remove-QaProcessObjects $census.Processes } catch { $busy = $true }
    if ($busy) { Stop-QaAutoNotStarted 'OWNER_PROCESS_RUNNING' 4 }
  } catch {
    Stop-QaAutoBinding 'OTHER' $_.Exception.Message
  }
  # ---- the observation: the legacy lifecycle without screenshots, pilots, vision or the stray-save move ----
  $result = $script:QaR
  $result.screenshots_skipped = 'NO_VISION_AUTOMATED'
  $result.stray_save_move = 'SKIPPED_AUTOMATED'
  $result.lifecycle_errors = @()
  $result.launch_record = $launchRecord
  $start = Get-Date
  $dialogSince = $null
  $game = $null
  $phase = 'startup'
  Save-QaAutoResult
  try {
    # Rule NXM-1 (PLAN-S5a-NXM-1 R7): armed here and nowhere else in this producer, with the root identity and the real instance the run contract froze (Test-QaAutoDedicated passed above)
    $launched = Start-QaGame -ProfileName $ProfileName -LaunchRecord $launchRecord -NxmRootKind 'dedicated' -NxmRootId ([string[]]@($auto.doc.dedicated.root_id)) -NxmRealInstance ([string]$auto.doc.dedicated.real_instance)
    $game = $launched
    $result.pid = $game.Id
    $result.creation_filetime = [int64]$game.StartTime.ToUniversalTime().ToFileTimeUtc()
    try { $parent = Get-QaGameParent $game; if ($parent) { $result.game_parent = [ordered]@{ pid = [int]$parent.pid; image = [string]$parent.image } } } catch { }
    Save-QaAutoResult
    $phase = 'observation'
    for (;;) {
      Start-Sleep -Seconds 1
      $game.Refresh()
      $elapsed = [int]((Get-Date) - $game.StartTime).TotalSeconds
      if ($game.HasExited) { $result.exited_after_s = $elapsed; $result.exit_code = $game.ExitCode; break }
      if (-not $result.Contains('owner_input_at_s') -and [double](Get-QaOwnerIdleSeconds) -lt $elapsed) { $result.owner_input_at_s = $elapsed }
      $dialogs = Get-QaDialogs $game
      if ($dialogs.Count) {
        $text = $dialogs -join ' || '
        if (-not @($result.dialogs | Where-Object { $_.text -eq $text }).Count) { $result.dialogs += [ordered]@{ at_s = $elapsed; text = $text } }
        [void](Close-QaDialogs $game)
        if ($null -eq $dialogSince) { $dialogSince = Get-Date }
        if (((Get-Date) - $dialogSince).TotalSeconds -ge $DialogLimitSec) { $result.dialog_blocked_s = $elapsed; break }
        continue
      }
      $dialogSince = $null
      if ($elapsed -ge $ObserveSec) { break }
    }
  } catch {
    # Start-QaGame's own refusal because a process appeared after the census above (a race): a closed field, not free text, and nothing was started.
    if ($phase -ceq 'startup' -and $_.Exception.Message -ceq 'MO2 or the game is already running') { $result.startup_refusal = 'OWNER_PROCESS_RUNNING' }
    else { $result.lifecycle_errors += "$phase : $($_.Exception.Message)" }
  } finally {
    $ErrorActionPreference = 'Stop'
    if (-not $game) { $game = $script:QaTargetProcess }
    if ($game -and -not $result.Contains('pid')) {
      try { $result.pid = $game.Id; $result.creation_filetime = [int64]$game.StartTime.ToUniversalTime().ToFileTimeUtc() }
      catch { $result.lifecycle_errors += "identity: $($_.Exception.Message)" }
    }
    $steam = @()
    try { $steam += @(Get-QaSteamInJob) } catch { $steam += 'steam:probe-failed' }
    try {
      $result.remaining = @(Stop-QaGame $game)
      $result.game_stop = $script:QaGameStop; $result.game_exit_code = $script:QaGameExitCode
      $result.lifecycle_errors += @($script:QaCleanupErrors)
      try { $steam += @(Get-QaSteamInJob) } catch { $steam += 'steam:probe-failed' }
      $guarded = Get-QaGuardedRemaining -DedicatedRoot $mo2
      $result.remaining_owned = @($guarded.owned); $result.remaining_foreign = @($guarded.foreign); $result.remaining_unknown = @($guarded.unknown)
    } catch { $result.lifecycle_errors += "cleanup: $($_.Exception.Message)" }
    if ($null -ne $script:QaNxmBox) { $result.nxm_box = $script:QaNxmBox }  # after Stop-QaGame returned or threw, so the cleanup entries are in it; only the armed launch has one
    $result.steam_in_job = @($steam | Select-Object -Unique | Select-Object -First 16)
    $result.stray_save_files_moved = @()
    try {
      $bound = $true
      try { Assert-QaTrialInputsUnchanged $trial 'before the formal postflight' $false }
      catch { $bound = $false; $result.lifecycle_errors += "trial baseline: $($_.Exception.Message)"; $result.formal_unverified_reason = 'BASELINE_CHANGED' }
      if ($bound) {
        $post = Test-QaFormalSavesBounded $trial.baseline.path
        if ($post.Unverified) { $result.formal_unverified_reason = $post.Unverified }
        else {
          Assert-QaTrialInputsUnchanged $trial 'after the formal postflight' $false
          $result.formal_saves_after = [ordered]@{ pass = [bool]$post.Pass; count = [int]$post.Current; added = @($post.Added); removed = @($post.Removed); changed = @($post.Changed) }
          $result.formal_root_new_files = @($post.Added)
        }
      }
    } catch {
      $result.lifecycle_errors += "formal postflight: $($_.Exception.Message)"
      $result.Remove('formal_saves_after'); $result.Remove('formal_root_new_files')
      $result.formal_unverified_reason = if ($_.Exception.Message -like '*changed after the formal postflight*') { 'BASELINE_CHANGED' } else { 'ERROR' }
    }
    $result.finished = (Get-Date).ToUniversalTime().ToString('o')
    try { Save-QaAutoResult } catch { $result.lifecycle_errors += "lifecycle publication: $($_.Exception.Message)" }
  }
  try {
    if ($game -or $result.Contains('pid')) { Start-Sleep -Seconds 2 }  # the game's logs settle; nothing to wait for when it never ran
    $protected = @($mo2, $auto.doc.dedicated.real_instance, $trial.game_root, $auto.doc.game_data, (Join-Path ([Environment]::GetFolderPath('ApplicationData')) 'SkyrimModOps'),
      (Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'SkyrimModOps'), (Join-Path (Join-Path $PSScriptRoot '..\..') 'private-evidence\project-final')) + @($trial.roots)
    $copy = Copy-QaSkseLogsBounded -Destination $script:OutDir -Since $start -ProtectedRoots $protected
    if ($copy.limit) { $result.lifecycle_errors += "SKSE_COPY_LIMIT: $($copy.limit)" }
    $result.crash_logs = @(Get-ChildItem -LiteralPath $script:OutDir -Filter 'crash-*.log' | ForEach-Object Name)
  } catch { $result.lifecycle_errors += "log collection: $($_.Exception.Message)" }
  $result.vision = if ($result.lifecycle_errors.Count -or ($result.Contains('remaining') -and $result.remaining.Count)) { 'LIFECYCLE_INCOMPLETE' } else { 'UNAVAILABLE' }
  $result.finished = (Get-Date).ToUniversalTime().ToString('o')
  Save-QaAutoResult
  if ($result.Contains('startup_refusal')) { Complete-QaAuto 4 }
  # ---- the verdict (qa-verdict, bounded, recorded; its text is not echoed) ----
  $verdictExit = 1; $verdictQualified = $false
  try {
    $verdictRun = Invoke-QaAutoNative 'verdict' $python @('-B', $modops, '--mo2', $script:Mo2Root, 'qa-verdict', '--launch', $script:QaRPath, '--profile', $ProfileName, '--out', $pendingVerdictPath) $script:QaAutoBudget.verdict $script:OutDir
    $verdictExit = $verdictRun.ExitCode
    if (-not (Test-QaAutoNativeClean $verdictRun)) { throw "native verdict did not finish cleanly: $($verdictRun.Reason)" }
    if (-not (Test-Path -LiteralPath $pendingVerdictPath)) { throw 'qa-verdict did not publish a result' }
    $result.verdict = [string](Get-Content -LiteralPath $pendingVerdictPath -Raw -Encoding utf8 | ConvertFrom-Json).status
    if ($result.verdict -ceq 'PASS' -and ($verdictExit -ne 0 -or $result.lifecycle_errors.Count)) { throw 'qa-verdict PASS disagrees with lifecycle/exit evidence' }
    $verdictQualified = $true
  } catch { $result.lifecycle_errors += "verdict: $($_.Exception.Message)"; $result.verdict = 'INVALID'; $verdictExit = 1 }
  Save-QaAutoResult
  if ($verdictQualified) {
    try { Move-Item -LiteralPath $pendingVerdictPath -Destination $verdictPath -ErrorAction Stop }
    catch { $result.lifecycle_errors += "verdict publication: $($_.Exception.Message)"; $result.verdict = 'INVALID'; $verdictExit = 1; Save-QaAutoResult }
  }
  Complete-QaAuto $verdictExit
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
# Comparison key only: device plus the validated suffix of an absolute drive-letter path. Two letters naming one device give one key. IO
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
    'native_admission.py', 'native_archive.py', 'native_intent.py', 'admission_continuation.py', 'font_coverage.py', 'system_one_client.py', 'system_one.py')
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
  if ($null -eq $script:QaAuto -and ((Test-Path -LiteralPath $pendingMarker) -or $null -ne (Get-Item -LiteralPath $pendingMarker -Force -ErrorAction SilentlyContinue))) { throw "a launch-restore marker is pending in $mo2 (AUTOPILOT_LAUNCH_RESTORE_PENDING); only the owner-started recovery clears it; refused" }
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
    if (Test-QaTrialUnderDev $trialSaves $root) { $script:QaTrialPhase = 'COVERAGE'; throw "the formal-save baseline covers the trial's own saves folder ($root); a trial profile must not be a protected formal-save scope" }
  }
  # The exact scope enumerated here, no more: the global Saves folder (present or not), every existing immediate __MO_Saves*
  # folder of My Games and the saves folder of every existing profile except this one. Nothing else is claimed to be covered.
  # Automated mode takes the game's My Games folder from the library seam (a test replaces it); a manual launch asks Windows, as before.
  $myGamesRaw = if ($null -ne $script:QaAuto) { Get-QaMyGamesRoot } else { Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'My Games\Skyrim Special Edition' }
  $myGames = Get-QaTrialFullPath $myGamesRaw 'My Games folder'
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
    # Automated mode only: rule v1 (Test-QaAutoExempt) lets one pipeline-made trial profile of the dedicated instance stay out of the baseline.
    if (-not $covered -and -not (Test-QaAutoExempt $need $mo2 $profilesDir)) { $script:QaTrialPhase = 'COVERAGE'; throw "the formal-save baseline does not cover $need; refusing a trial-bound launch rather than widening the baseline" }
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
  $t.roots = $roots
  $t.game_root = $gameRoot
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
  $files = @(@{ name = 'Skyrim.ini'; prefix = 'SKYRIM_INI' }, @{ name = 'SkyrimCustom.ini'; prefix = 'SKYRIM_CUSTOM_INI' })
  foreach ($file in $files) {
    if (-not $seeds.ContainsKey($file.name)) { return $file.prefix + '_UNSEEDED' }
    $stateMember = & $prop $states $file.name
    if ($null -eq $stateMember -or -not (Test-QaTrialString $stateMember.Value 'SEEDED_UNCHANGED')) { return $file.prefix + '_AUDIT_STATUS' }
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
      foreach ($other in $names) { if ([string]::Equals($other, $file.name, [StringComparison]::OrdinalIgnoreCase)) { return $file.prefix + '_SPELLING' } }
      return $file.prefix + '_MISSING'
    }
    $path = Join-Path $ProfileDir $file.name
    try {
      $attributes = [IO.File]::GetAttributes($path)
      if (($attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0 -or ($attributes -band [IO.FileAttributes]::Directory) -ne 0 -or ([int]$attributes -band 0x441000) -ne 0) { return $file.prefix + '_UNREADABLE' }
      if ((New-Object IO.FileInfo $path).Length -ne $seed.bytes) { return $file.prefix + '_CHANGED' }
      $data = Read-QaTrialFile $path 1048576 $file.name $false
    } catch { return $file.prefix + '_UNREADABLE' }
    if ($data.Length -ne $seed.bytes -or (Get-QaTrialSha256 $data) -cne $seed.sha256) { return $file.prefix + '_CHANGED' }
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
$script:QaLaunchScriptPath = $PSCommandPath
if ($automated) { Invoke-QaAutomatedLaunch; exit 1 }  # never returns; the legacy main flow below is reached only without -TrialAutomatedInputs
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
# The System-One sidecar is xor 1.2, the owner's loopback llama-server; tools/system_one_client.py is the only code that talks to it, and
# qa_pilot.py and qa_vision.py run with the toolkit's Python ($python) like modops.py. MODOPS_SYSTEM_ONE_URL / MODOPS_SYSTEM_ONE_DIR (or
# system_one_url / system_one_dir in the local settings) reach those children through the environment. The sidecar is ready only when
# `system_one_client.py status --require-folder` exits 0 (a System-One folder with a models folder is configured, the server is ready,
# reads images and serves a model inside that folder; nothing is hashed here); otherwise a pilot scenario is skipped (its missing
# pilot.json fails the verdict) and vision stays UNAVAILABLE, as it did when the sidecar's folder was not configured.
$systemOneClient = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\tools\system_one_client.py'))
foreach ($pair in @(@('MODOPS_SYSTEM_ONE_URL', 'system_one_url'), @('MODOPS_SYSTEM_ONE_DIR', 'system_one_dir'))) {
  $setting = Get-ModOpsSetting $pair[0] $pair[1]
  if ($setting) { [Environment]::SetEnvironmentVariable($pair[0], [string]$setting, 'Process') }
}
$systemOneReady = $false
if (($Pilot.Count -gt 0 -or -not $NoVision) -and [IO.File]::Exists($systemOneClient)) {
  try { $systemOneReady = ((Invoke-QaRecordedNative -Name 'system-one-status' -FilePath $python -NativeArgs @('-B', $systemOneClient, 'status', '--require-folder') -TimeoutSec 60).ExitCode -eq 0) }
  catch { $systemOneReady = $false }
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
      if (-not $systemOneReady) { continue }  # a missing pilot.json fails the verdict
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
        # 1800 s is the most Invoke-BoundedNative allows (ValidateRange 1..1800). The pilot binds the sidecar first (it hashes the whole models folder once), then runs
        # its scenario for at most timeout_s (1200 s for t6-stability, 240 to 300 s for the others) and finishes the tick in flight (a CPU request is bounded at 300 s by
        # the client): a t6 run fits when the bind and that tick take under 600 s together. The scenario timeouts were set for a GPU model; they are measured again at runtime.
        $native = Invoke-QaRecordedNative -Name ('pilot-' + $pilotFiles.Count) -FilePath $python -NativeArgs $pilotArgs -TimeoutSec 1800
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
  } elseif ($NoVision -or -not $systemOneReady) {
    $result.vision = 'UNAVAILABLE'
  } elseif (-not $visionShots.Count) {
    $result.vision = 'NO_FRAMES'
  } else {
    $visionJson = Join-Path $OutDir 'vision.json'
    $visionMeta = "$visionJson.meta.json"
    $visionArgs = @('-B',(Join-Path $PSScriptRoot 'qa_vision.py')) + $visionShots + @('--json',$visionJson)
    # The bound is frames x questions x seconds per request on the CPU sidecar: 720 s per frame = 300 s for the first request (the client's own bound; the
    # image is prefilled once) + 7 further requests (4 questions x 2 requests, each forward and reversed) x 60 s with the image cached, plus 900 s to bind
    # the sidecar (it hashes the whole models folder) and to start. Invoke-BoundedNative allows at most 1800 s (ValidateRange 1..1800), so the bound is capped there:
    # it covers one frame in that worst case; how many frames fit at the real CPU speed is unmeasured until the runtime calibration (F-sx1-cpu-calibration), and a run
    # that needs longer ends as vision FAILED (fail closed), never as a guess.
    $visionTimeout = [Math]::Min(1800, 900 + 720 * $visionShots.Count)
    $visionRun = Invoke-QaRecordedNative -Name 'vision' -FilePath $python -NativeArgs $visionArgs -TimeoutSec $visionTimeout
    if ($visionRun.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $visionJson) -or -not (Test-Path -LiteralPath $visionMeta)) { throw 'the xor 1.2 System-One sidecar did not produce a successful vision result' }
    # The answers document (modops.system-one-answers.v1) holds one row per frame hash; the meta file names every image, so each image gets its row by hash.
    $vision = Get-Content -LiteralPath $visionJson -Raw -Encoding utf8 | ConvertFrom-Json
    $visionFrames = @((Get-Content -LiteralPath $visionMeta -Raw -Encoding utf8 | ConvertFrom-Json).frames)
    # Fail closed on anything but a clean join: the meta file must name exactly the screenshots passed, in order, and the document must hold one row per frame hash.
    if ($visionFrames.Count -ne $visionShots.Count) { throw "the System-One meta file names $($visionFrames.Count) frames for $($visionShots.Count) screenshots" }
    for ($visionIndex = 0; $visionIndex -lt $visionShots.Count; $visionIndex++) {
      $visionName = [IO.Path]::GetFileName([string]$visionShots[$visionIndex])
      if (-not [string]::Equals([string]$visionFrames[$visionIndex].image, $visionName, [StringComparison]::Ordinal)) { throw "the System-One meta file names frame $visionIndex as $($visionFrames[$visionIndex].image), not $visionName" }
    }
    $answersByFrame = @{}
    foreach ($row in @($vision.results)) {
      $visionKey = [string]$row.sha256
      if ($answersByFrame.ContainsKey($visionKey)) { throw 'the System-One answers document holds two rows for one frame hash' }
      $answersByFrame[$visionKey] = $row.answers
    }
    $visionRows = @()
    foreach ($frame in $visionFrames) {
      $answers = $answersByFrame[[string]$frame.sha256]
      if ($null -eq $answers) { throw "the xor 1.2 System-One sidecar gave no answers for $($frame.image)" }
      $visionRows += [ordered]@{ image = [string]$frame.image; health_bar = $answers.health_bar.answer; compass = $answers.compass.answer; menu_list = $answers.menu_list.answer; white_textures = $answers.white_textures.answer }
    }
    $result.vision = $visionRows
    $result.white_textures_seen = @($visionRows | Where-Object { $_.white_textures -ne 'no' }).Count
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
