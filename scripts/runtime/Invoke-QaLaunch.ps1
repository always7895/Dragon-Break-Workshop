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
  [switch]$KeepLogs
)
$ErrorActionPreference = 'Stop'
# Started from PowerShell 7, the inherited PSModulePath points Windows PowerShell at 7's modules and built-in cmdlets such
# as Get-FileHash fail to load (2026-09-26); keep only Windows PowerShell's own module folders.
if ($PSVersionTable.PSEdition -ne 'Core') {
  $env:PSModulePath = ((@(Join-Path $PSHOME 'Modules') + ($env:PSModulePath -split ';')) | Where-Object { $_ -and $_ -notmatch '\\PowerShell\\(7[^\\]*\\)?Modules' } | Select-Object -Unique) -join ';'
}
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
[void](Get-QaMo2Root)  # a launch without a configured MO2 root stops before anything starts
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
# The lists this launch tests; profile-sync later refuses a verdict whose lists no longer match QA's.
$lists = [ordered]@{}
foreach ($name in 'modlist.txt', 'plugins.txt', 'loadorder.txt', 'archives.txt') {
  $file = Join-Path $profileDir $name
  if (Test-Path -LiteralPath $file) { $lists[$name] = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant() }
}
$result.profile_lists_sha256 = $lists
# Pilots need the owner away, so check before the game takes the screen (2026-09-27: a launch opened the game over the
# owner's work, and its first pilot then deferred anyway). Same threshold as qa_pilot; qa-verdict turns this into DEFER.
if ($Pilot.Count -and $idleNeed -gt 0) {
  $idleNow = Get-QaOwnerIdleSeconds
  if ($idleNow -lt $idleNeed) {
    $result.not_started = 'OWNER_ACTIVE'
    $result.owner_idle_s = [math]::Round($idleNow, 1)
    $result.finished = (Get-Date).ToUniversalTime().ToString('o')
    $resultPath = Join-Path $OutDir 'result.json'
    $result | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $resultPath -Encoding utf8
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
        $stray = Move-QaStraySaveFiles -Since $start -Destination (Join-Path $OutDir 'stray-save-files') -QaSaves (Join-Path $profileDir 'saves') -Baseline $FormalSavesBaseline
        $result.stray_save_files_moved = @($stray.moved)
        $result.formal_root_new_files = @($stray.left)
      }
    } catch { $result.lifecycle_errors += "stray-save accounting: $($_.Exception.Message)" }
  }
  # Independent of cleanup/log/stray failures. A live handoff check is not a post-close acceptance proof.
  try {
    $post = Test-QaFormalSaves -Baseline $FormalSavesBaseline
    $proof = [ordered]@{ pass = $post.Pass; count = $post.Current; added = $post.Added; removed = $post.Removed; changed = $post.Changed }
    if ($handoff) { $result.formal_saves_handoff = $proof } else { $result.formal_saves_after = $proof }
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
