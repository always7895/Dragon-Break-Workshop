# Runs inside MO2's virtual file system under Windows PowerShell 5.1 (see SkyrimQa.ps1 Invoke-QaVfsProbe).
# Read-only: hashes the effective Data files named in -Paths ('|'-separated, relative to Data) and writes one JSON outside Data.
param([Parameter(Mandatory = $true)][string]$Out, [Parameter(Mandatory = $true)][string]$Paths)
$ErrorActionPreference = 'Stop'
[IO.File]::WriteAllText("$Out.started", [DateTime]::UtcNow.ToString('o'))
try {
  # Get-FileHash is unavailable here because module autoloading fails under usvfs.
  function Get-Sha256([string]$path) {
    $sha = [System.Security.Cryptography.SHA256]::Create(); $fs = [IO.File]::OpenRead($path)
    try { -join ($sha.ComputeHash($fs) | ForEach-Object { $_.ToString('X2') }) } finally { $fs.Dispose(); $sha.Dispose() }
  }
  $game = (Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\WOW6432Node\Bethesda Softworks\Skyrim Special Edition' -ErrorAction SilentlyContinue).'installed path'
  if (-not $game) { throw 'Skyrim Special Edition install path not found in the registry' }
  $data = Join-Path $game 'Data'
  $files = [ordered]@{}
  foreach ($rel in ($Paths -split '\|')) {
    $p = Join-Path $data $rel
    if (Test-Path -LiteralPath $p -PathType Leaf) {
      $files[$rel] = [ordered]@{ bytes = (Get-Item -LiteralPath $p).Length; sha256 = Get-Sha256 $p; text = $(if ($p -match '\.(ini|txt|json)$') { [IO.File]::ReadAllText($p) } else { $null }) }
    } else { $files[$rel] = [ordered]@{ present = $false } }
  }
  $result = [ordered]@{ schema = 'skyrim.vfs-probe.v2'; utc = [DateTime]::UtcNow.ToString('o'); pid = $PID; data = $data; files = $files }
  [IO.File]::WriteAllText($Out, ($result | ConvertTo-Json -Depth 5))
} catch { [IO.File]::WriteAllText("$Out.error", ($_ | Out-String)) }
