# Runs one configured MO2 executable (a generator such as Pandora or PGPatcher) through MO2 and writes run.json.
# Called by `tools/modops.py generate`. It never focuses or types into any window: it only watches the tool process,
# its log and the standard dialogs that process owns. A dialog that does not match -SuccessDialog kills the tool (exit 3).
# Exit codes: 0 finished, 1 error, 2 the tool never started, 3 unknown dialog, 4 timeout.
[CmdletBinding(DefaultParameterSetName = 'Generic')]
param(
  [Parameter(ParameterSetName = 'Generic', Mandatory = $true)][string]$ProfileName,
  [Parameter(ParameterSetName = 'Generic', Mandatory = $true)][string]$Executable,
  [Parameter(ParameterSetName = 'Generic', Mandatory = $true)][string]$ToolImage,
  [Parameter(Mandatory = $true)][string]$Out,
  [Parameter(ParameterSetName = 'Generic')][string]$Arguments = '',
  [Parameter(ParameterSetName = 'Generic')][string]$LogPath = '',
  [Parameter(ParameterSetName = 'Generic')][string]$DonePattern = '',
  [Parameter(ParameterSetName = 'Generic')][switch]$CloseOnDone,
  [Parameter(ParameterSetName = 'Generic')][string]$SuccessDialog = '',
  [Parameter(ParameterSetName = 'Generic')][string]$IgnoreDialog = '',
  [Parameter(ParameterSetName = 'Generic')][int]$TimeoutSec = 900,
  [Parameter(ParameterSetName = 'Generic')][string]$Mo2Root = '',
  [Parameter(ParameterSetName = 'QualificationProbe', Mandatory = $true)][string]$InstanceDoc,
  [Parameter(ParameterSetName = 'QualificationProbe', Mandatory = $true)][string]$InstanceDocSha256
)
$ErrorActionPreference = 'Stop'
# QualificationProbe is a CLOSED separate invocation, not a generic MO2
# executable route. No executable, arguments, timeout or target is accepted
# from the invoker, and the producer requires the named owned-job membership.
if ($PSCmdlet.ParameterSetName -eq 'QualificationProbe') {
  . (Join-Path $PSScriptRoot 'SkyrimQa.ps1')
  # The function returns the only permitted success code. Never use a stale
  # native-process LASTEXITCODE from a previous command as proof.
  $qualifiedCode = Invoke-QaQualifiedVfsProbe -InstanceDoc $InstanceDoc -InstanceDocSha256 $InstanceDocSha256 -Out $Out
  if ($qualifiedCode -ne 0) { throw 'QualificationProbe did not provide a verified producer result' }
  exit 0
}
# The library sets $script:Mo2Root from the settings, and in this script that is the same variable as -Mo2Root; keep the
# explicit argument first (review 2026-09-28: it was silently replaced by the configured root).
$explicitMo2Root = $Mo2Root
. (Join-Path $PSScriptRoot 'SkyrimQa.ps1')
if ($explicitMo2Root) { $script:Mo2Root = $explicitMo2Root }
[void](Get-QaMo2Root)  # stop before anything starts when no MO2 root is configured

$image = [IO.Path]::GetFileNameWithoutExtension($ToolImage)
$argLine = '-p "' + $ProfileName + '" run -e "' + $Executable + '"'
if ($Arguments) { $argLine += ' -a "' + ($Arguments -replace '"', '\"') + '"' }
$result = [ordered]@{
  argv = @((Join-Path $script:Mo2Root 'ModOrganizer.exe'), $argLine); exit_code = $null; mo2_exit_code = $null; seconds = 0
  done_seen = $false; dialogs = @(); remaining_processes = @(); timed_out = $false; killed = $false; tool_pid = $null; error = $null
}
$code = 1
$start = Get-Date
$script:logOffset = 0; $script:logHead = $null
if ($LogPath -and (Test-Path -LiteralPath $LogPath)) {
  $script:logOffset = (Get-Item -LiteralPath $LogPath).Length
  $bytes = [IO.File]::ReadAllBytes($LogPath)
  $script:logHead = $bytes[0..([Math]::Min(255, $bytes.Length - 1))]
  if ($bytes.Length -eq 0) { $script:logHead = $null }
}
$tool = $null
$mo2 = $null

function Write-RunJson {
  $result.seconds = [math]::Round(((Get-Date) - $start).TotalSeconds, 1)
  $dir = Split-Path -Parent $Out
  if ($dir -and -not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
  [IO.File]::WriteAllText($Out, ($result | ConvertTo-Json -Depth 5), (New-Object Text.UTF8Encoding $false))
}

# The tool keeps its log open for writing, so File.ReadAllText (FileShare.Read) fails with a sharing violation.
function Read-SharedText([string]$Path, [long]$Offset = 0) {
  $stream = New-Object IO.FileStream($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, ([IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete))
  try {
    # Only read what this run wrote. A tool may append to the old log (skip the old bytes) or recreate it, as PGPatcher does:
    # then the file no longer starts with the old first bytes and is read from the beginning.
    if ($Offset -gt 0 -and $Offset -le $stream.Length -and $script:logHead) {
      $head = New-Object byte[] $script:logHead.Length
      $n = $stream.Read($head, 0, $head.Length)
      if ($n -eq $head.Length -and [Convert]::ToBase64String($head) -eq [Convert]::ToBase64String($script:logHead)) { [void]$stream.Seek($Offset, [IO.SeekOrigin]::Begin) }
      else { [void]$stream.Seek(0, [IO.SeekOrigin]::Begin) }
    }
    $reader = New-Object IO.StreamReader($stream, $true); $reader.ReadToEnd()
  } finally { $stream.Dispose() }
}

function Test-DoneLine {
  if ($result.done_seen -or -not $DonePattern -or -not $LogPath -or -not (Test-Path -LiteralPath $LogPath)) { return }
  if ((Get-Item -LiteralPath $LogPath).LastWriteTime -lt $start.AddSeconds(-2)) { return }
  if ((Read-SharedText $LogPath $script:logOffset) -match $DonePattern) { $result.done_seen = $true; $script:doneAt = Get-Date }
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
  # Rule NXM-1 is armed only by the automated owned launch. Here MO2 would stall on its nxm-registration box in a root without nxmhandler.exe (error 2), so it is not started.
  if ((Get-QaNxmHandlerError $script:Mo2Root) -eq 2) { $code = 2; throw 'NXMHANDLER_ABSENT: nxmhandler.exe is absent from the MO2 root (error 2); MO2 would stall on its nxm-registration box; nothing was started' }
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
      # Progress windows the tool shows while it works (IgnoreDialog) are neither dismissed nor treated as errors.
      $found = @(Get-QaDialogs $tool | Where-Object { -not $IgnoreDialog -or $_ -notmatch $IgnoreDialog })
      if ($found.Count) {
        # After the done line any dialog is the tool's completion notice: dismiss it instead of failing the run.
        $unknown = @($found | Where-Object { -not $result.done_seen -and (-not $SuccessDialog -or $_ -notmatch $SuccessDialog) })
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
