# On-demand scan only; no remediation, no raw path-bearing output in the JSON result.
param([Parameter(Mandatory=$true)][string]$Path)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$result = [ordered]@{
  exit_code = -1; reason = 'START_FAILED'; root_exited = $false; tree_clean = $false
  post_exit = 'NOT_STARTED'; signature_before = $null; signature_after = $null
  threats = @(); stdout_sha256 = $null; stdout_utf8_valid = $false
}
function Read-DefenderSignature {
  try {
    $version = (Get-MpComputerStatus -ErrorAction Stop).AntivirusSignatureVersion
    if ($version -and ([string]$version).Length -le 100) { return [string]$version }
  } catch { }
  return $null
}
try {
  . (Join-Path $PSScriptRoot 'Bounded-Native.ps1')
  $absolute = [IO.Path]::GetFullPath($Path)
  $application = Join-Path $env:ProgramFiles 'Windows Defender\MpCmdRun.exe'
  $result.signature_before = Read-DefenderSignature
  $scan = Invoke-BoundedNative -FilePath $application -ArgumentList @('-Scan', '-ScanType', '3', '-File', $absolute, '-DisableRemediation') -TimeoutSeconds 900 -MaxOutputBytes 1048576 -WorkingDirectory ([IO.Path]::GetDirectoryName($absolute))
  $result.signature_after = Read-DefenderSignature
  $result.exit_code = $scan.ExitCode
  $result.reason = $scan.Reason
  $result.root_exited = $scan.RootProcessExited
  $result.tree_clean = $scan.ProcessTreeClean
  $result.post_exit = $scan.PostExitAccounting
  $result.stdout_utf8_valid = $scan.StdoutUTF8Valid
  # Bounded-Native prioritizes stdout's UTF-8 failure. Never let that hide an
  # independently invalid stderr stream from the Python mapping.
  if (-not $scan.StderrUTF8Valid -and $scan.Reason -in @('PASS', 'STDOUT_INVALID_UTF8')) {
    $result.reason = 'STDERR_INVALID_UTF8'
  }
  if ($scan.StdoutUTF8Valid) {
    $hasher = [Security.Cryptography.SHA256]::Create()
    try {
      $result.stdout_sha256 = ([BitConverter]::ToString($hasher.ComputeHash([Text.Encoding]::UTF8.GetBytes($scan.Stdout)))).Replace('-', '').ToLowerInvariant()
    } finally { $hasher.Dispose() }
    $names = @()
    foreach ($line in ($scan.Stdout -split "`r?`n")) {
      if ($line -match '^Threat\s*:\s*(.+)$') {
        $name = $Matches[1].Trim()
        if ($name.Length -gt 200) { $name = $name.Substring(0, 200) }
        if ($name.Length -gt 0) { $names += $name }
        if ($names.Count -ge 20) { break }
      }
    }
    $result.threats = @($names)
  }
} catch {
  # No exception message: it may contain an account or archive path.
  $result.reason = 'WRAPPER_FAILED'
}
$result | ConvertTo-Json -Compress -Depth 4
