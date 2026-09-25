# One observed game launch through MO2: formal-save check, launch, periodic screenshots, error-dialog capture,
# SKSE/plugin log collection and a clean close of the processes it started. Writes result.json into -OutDir.
param(
  [Parameter(Mandatory = $true)][string]$ProfileName,
  [Parameter(Mandatory = $true)][string]$OutDir,
  [int]$ObserveSec = 120,
  [int]$ShotEverySec = 30,
  [string]$FormalSavesBaseline = $env:MODOPS_FORMAL_SAVES_BASELINE,
  [switch]$KeepRunning
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'SkyrimQa.ps1')
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$skse = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'My Games\Skyrim Special Edition\SKSE'
$result = [ordered]@{ profile = $ProfileName; started = (Get-Date).ToUniversalTime().ToString('o'); dialogs = @(); screenshots = @() }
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
    $shot = Save-QaScreen (Join-Path $OutDir ("dialog-{0:D4}s.png" -f $elapsed))
    $result.dialogs += [ordered]@{ at_s = $elapsed; text = ($dialogs -join ' || '); screenshot = $shot }
    [void](Close-QaDialogs $game)
    continue
  }
  if ($elapsed -ge $nextShot) {
    [void](Set-QaForeground $game)
    $result.screenshots += Save-QaScreen (Join-Path $OutDir ("screen-{0:D4}s.png" -f $elapsed))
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
  $post = Test-QaFormalSaves -Baseline $FormalSavesBaseline
  $result.formal_saves_after = [ordered]@{ pass = $post.Pass; count = $post.Current; added = $post.Added; removed = $post.Removed; changed = $post.Changed }
}
$result.finished = (Get-Date).ToUniversalTime().ToString('o')
$result | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $OutDir 'result.json') -Encoding utf8
"exited=$([bool]$result.Contains('exited_after_s')) dialogs=$($result.dialogs.Count) loaded=$(@($result.loaded).Count) rejected=$(@($result.rejected).Count) crash_logs=$($result.crash_logs.Count) formal_after=$(if ($result.Contains('formal_saves_after')) { $result.formal_saves_after.pass } else { 'n/a' })"
