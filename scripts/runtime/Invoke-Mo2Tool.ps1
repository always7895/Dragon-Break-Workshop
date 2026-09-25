# Runs one configured MO2 executable (a generator such as Pandora or PGPatcher) through MO2 and writes run.json.
# Called by `tools/modops.py generate`. It never focuses or types into any window: it only watches the tool process,
# its log and the standard dialogs that process owns. A dialog that does not match -SuccessDialog kills the tool (exit 3).
# Exit codes: 0 finished, 1 error, 2 the tool never started, 3 unknown dialog, 4 timeout.
param(
  [Parameter(Mandatory = $true)][string]$ProfileName,
  [Parameter(Mandatory = $true)][string]$Executable,
  [Parameter(Mandatory = $true)][string]$ToolImage,
  [Parameter(Mandatory = $true)][string]$Out,
  [string]$Arguments = '',
  [string]$LogPath = '',
  [string]$DonePattern = '',
  [switch]$CloseOnDone,
  [string]$SuccessDialog = '',
  [int]$TimeoutSec = 900,
  [string]$Mo2Root = ''
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'SkyrimQa.ps1')
if ($Mo2Root) { $script:Mo2Root = $Mo2Root }

$image = [IO.Path]::GetFileNameWithoutExtension($ToolImage)
$argLine = '-p "' + $ProfileName + '" run -e "' + $Executable + '"'
if ($Arguments) { $argLine += ' -a "' + ($Arguments -replace '"', '\"') + '"' }
$result = [ordered]@{
  argv = @((Join-Path $script:Mo2Root 'ModOrganizer.exe'), $argLine); exit_code = $null; mo2_exit_code = $null; seconds = 0
  done_seen = $false; dialogs = @(); remaining_processes = @(); timed_out = $false; killed = $false; tool_pid = $null; error = $null
}
$code = 1
$start = Get-Date
$tool = $null
$mo2 = $null

function Write-RunJson {
  $result.seconds = [math]::Round(((Get-Date) - $start).TotalSeconds, 1)
  $dir = Split-Path -Parent $Out
  if ($dir -and -not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
  [IO.File]::WriteAllText($Out, ($result | ConvertTo-Json -Depth 5), (New-Object Text.UTF8Encoding $false))
}

# The tool keeps its log open for writing, so File.ReadAllText (FileShare.Read) fails with a sharing violation.
function Read-SharedText([string]$Path) {
  $stream = New-Object IO.FileStream($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, ([IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete))
  try { $reader = New-Object IO.StreamReader($stream, $true); $reader.ReadToEnd() } finally { $stream.Dispose() }
}

function Test-DoneLine {
  if ($result.done_seen -or -not $DonePattern -or -not $LogPath -or -not (Test-Path -LiteralPath $LogPath)) { return }
  if ((Get-Item -LiteralPath $LogPath).LastWriteTime -lt $start.AddSeconds(-2)) { return }
  if ((Read-SharedText $LogPath) -match $DonePattern) { $result.done_seen = $true; $script:doneAt = Get-Date }
}

function Stop-Tool([string]$Why) {
  if ($tool -and -not $tool.HasExited) {
    Stop-Process -Id $tool.Id -Force -ErrorAction SilentlyContinue
    $result.killed = $true
    [void]$tool.WaitForExit(15000)
  }
  $result.error = $Why
}

try {
  if (@(Get-Process -Name ModOrganizer, SkyrimSE, skse64_loader, $image -ErrorAction SilentlyContinue).Count) {
    throw "MO2, the game or $image is already running"
  }
  $mo2 = Start-Process -FilePath (Join-Path $script:Mo2Root 'ModOrganizer.exe') -ArgumentList $argLine -PassThru
  $deadline = $start.AddSeconds($TimeoutSec)
  $script:doneAt = $null
  while ((Get-Date) -lt $deadline) {
    if (-not $tool) {
      $tool = Get-Process -Name $image -ErrorAction SilentlyContinue | Where-Object { $_.StartTime -ge $start.AddSeconds(-2) } | Select-Object -First 1
      if ($tool) { [void]$tool.Handle; $result.tool_pid = $tool.Id }
      elseif ($mo2.HasExited -and ((Get-Date) - $start).TotalSeconds -gt 30) { $code = 2; throw "$image did not start (MO2 exited with $($mo2.ExitCode))" }
    }
    if ($tool) {
      if ($tool.HasExited) { break }
      if ($CloseOnDone) { Test-DoneLine }
      $found = @(Get-QaDialogs $tool)
      if ($found.Count) {
        $unknown = @($found | Where-Object { -not $SuccessDialog -or $_ -notmatch $SuccessDialog })
        if ($unknown.Count) {
          $result.dialogs += @($found | ForEach-Object { [ordered]@{ text = $_; action = 'unknown' } })
          Stop-Tool 'DIALOG_UNKNOWN'
          $code = 3
          throw 'DIALOG_UNKNOWN'
        }
        [void](Close-QaDialogs $tool)
        $result.dialogs += @($found | ForEach-Object { [ordered]@{ text = $_; action = 'dismissed' } })
      }
      # The done line was logged but the tool stays open with no dialog: ask its window to close, then stop it.
      if ($script:doneAt -and ((Get-Date) - $script:doneAt).TotalSeconds -gt 60) {
        [void]$tool.CloseMainWindow()
        if (-not $tool.WaitForExit(30000)) { Stop-Tool 'closed after the done line' ; $result.error = $null }
        break
      }
    }
    Start-Sleep -Milliseconds 500
  }
  if (-not $tool) { $code = 2; throw "$image did not start within $TimeoutSec s" }
  if (-not $tool.HasExited) {
    $result.timed_out = $true
    Stop-Tool 'TIMEOUT'
    $code = 4
    throw 'TIMEOUT'
  }
  # The tool may write the done line and exit between two polls.
  if ($CloseOnDone) { Test-DoneLine }
  $result.exit_code = $tool.ExitCode
  $code = 0
} catch {
  if (-not $result.error) { $result.error = $_.Exception.Message }
  if ($code -eq 0) { $code = 1 }
} finally {
  if ($mo2) {
    if (-not $mo2.WaitForExit(60000)) { $result.error = "$($result.error) MO2 did not exit".Trim() }
    else { $result.mo2_exit_code = $mo2.ExitCode }
  }
  $result.remaining_processes = @(Get-Process -Name ModOrganizer, $image -ErrorAction SilentlyContinue | ForEach-Object { "$($_.ProcessName):$($_.Id)" })
  Write-RunJson
}
exit $code
