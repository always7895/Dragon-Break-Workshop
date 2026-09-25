# One observed game launch through MO2: formal-save check, launch, periodic screenshots, error-dialog capture,
# SKSE/plugin log collection and a clean close of the processes it started. Writes result.json into -OutDir.
param(
  [Parameter(Mandatory = $true)][string]$ProfileName,
  [Parameter(Mandatory = $true)][string]$OutDir,
  [int]$ObserveSec = 120,
  [int]$ShotEverySec = 30,
  [string]$FormalSavesBaseline = $env:MODOPS_FORMAL_SAVES_BASELINE,
  [switch]$KeepRunning,
  [switch]$NoVision
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'SkyrimQa.ps1')
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$skse = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'My Games\Skyrim Special Edition\SKSE'
$result = [ordered]@{ skipped_screenshots_unfocused = 0; profile = $ProfileName; started = (Get-Date).ToUniversalTime().ToString('o'); dialogs = @(); screenshots = @() }
if ($FormalSavesBaseline) {
  $pre = Test-QaFormalSaves -Baseline $FormalSavesBaseline
  $result.formal_saves_before = [ordered]@{ pass = $pre.Pass; count = $pre.Current }
  if (-not $pre.Pass) { throw 'formal saves differ from the baseline before launch' }
}
$start = Get-Date
$game = Start-QaGame -ProfileName $ProfileName
$result.pid = $game.Id
$nextShot = 0
while ($true) {
  Start-Sleep -Seconds 1
  $game.Refresh()
  $elapsed = [int]((Get-Date) - $game.StartTime).TotalSeconds
  if ($game.HasExited) { $result.exited_after_s = $elapsed; $result.exit_code = $game.ExitCode; break }
  $dialogs = Get-QaDialogs $game
  if ($dialogs.Count) {
    $result.dialogs += [ordered]@{ at_s = $elapsed; text = ($dialogs -join ' || ') }  # text comes from the window API; no screenshot
    [void](Close-QaDialogs $game)
    continue
  }
  if ($elapsed -ge $nextShot) {
    # Never pull the game to the front or capture the desktop: shoot only while the game already has focus.
    if (Test-QaGameFocused) { $result.screenshots += Save-QaScreen (Join-Path $OutDir ("screen-{0:D4}s.png" -f $elapsed)) } else { $result.skipped_screenshots_unfocused++ }
    $nextShot += $ShotEverySec
  }
  if ($elapsed -ge $ObserveSec) { break }
}
if (-not $KeepRunning) { $result.remaining = @(Stop-QaGame $game) }
Start-Sleep -Seconds 2
Get-ChildItem -LiteralPath $skse -File | Where-Object LastWriteTime -gt $start | Copy-Item -Destination $OutDir
$log = Join-Path $OutDir 'skse64.log'
if (Test-Path -LiteralPath $log) {
  $result.loaded = @(Select-String -LiteralPath $log -Pattern '^plugin (.+?) \(.*loaded correctly' | ForEach-Object { $_.Matches[0].Groups[1].Value })
  $result.rejected = @(Select-String -LiteralPath $log -Pattern '^plugin (.+?) \(.*\) (disabled|must be recompiled|couldn''t load).*' | ForEach-Object { $_.Line })
}
$result.crash_logs = @(Get-ChildItem -LiteralPath $OutDir -Filter 'crash-*.log' | ForEach-Object Name)
if ($FormalSavesBaseline -and -not $KeepRunning) {
  $result.stray_save_files_moved = @(Move-QaStraySaveFiles -Since $start -Destination (Join-Path $OutDir 'stray-save-files') -Baseline $FormalSavesBaseline)
  $post = Test-QaFormalSaves -Baseline $FormalSavesBaseline
  $result.formal_saves_after = [ordered]@{ pass = $post.Pass; count = $post.Current; added = $post.Added; removed = $post.Removed; changed = $post.Changed }
}
# Visual verdicts from the System-One sidecar decider-2b-vision (run after the game closes, so it never competes for VRAM).
$deciderPython = if ($env:MODOPS_DECIDER_PYTHON) { $env:MODOPS_DECIDER_PYTHON } else { 'D:\AI\system-one\decider-2b-vision\.venv\Scripts\python.exe' }
# Frames from the first 20 s show the black startup screen and only add UNSURE noise.
$visionShots = @($result.screenshots | Where-Object { $_ -match 'screen-(\d+)s\.png$' -and [int]$Matches[1] -ge 20 })
if (-not $NoVision -and $visionShots.Count -and (Test-Path -LiteralPath $deciderPython)) {
  $visionJson = Join-Path $OutDir 'vision.json'
  $ErrorActionPreference = 'Continue'  # PowerShell 5.1 turns native stderr (model-loading progress) into errors
  & $deciderPython -B (Join-Path $PSScriptRoot 'qa_vision.py') $visionShots --json $visionJson 2>&1 | Out-Null
  $ErrorActionPreference = 'Stop'
  if (Test-Path -LiteralPath $visionJson) {
    $vision = Get-Content -LiteralPath $visionJson -Raw -Encoding utf8 | ConvertFrom-Json
    $result.vision = @($vision.results | ForEach-Object { [ordered]@{ image = $_.image; health_bar = $_.health_bar.answer; compass = $_.compass.answer; menu_list = $_.menu_list.answer; white_textures = $_.white_textures.answer } })
    # UNSURE fails closed: the caller treats it like "yes" until a human or a later frame settles it.
    $result.white_textures_seen = @($vision.results | Where-Object { $_.white_textures.answer -ne 'no' }).Count
  } else { $result.vision = 'decider-2b-vision failed' }
}
$result.finished = (Get-Date).ToUniversalTime().ToString('o')
$result | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $OutDir 'result.json') -Encoding utf8
"exited=$([bool]$result.Contains('exited_after_s')) dialogs=$($result.dialogs.Count) loaded=$(@($result.loaded).Count) rejected=$(@($result.rejected).Count) crash_logs=$($result.crash_logs.Count) white_textures_seen=$(if ($result.Contains('white_textures_seen')) { $result.white_textures_seen } else { 'n/a' }) formal_after=$(if ($result.Contains('formal_saves_after')) { $result.formal_saves_after.pass } else { 'n/a' })"
