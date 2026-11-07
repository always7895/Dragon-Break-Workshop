# Read-only MO2 VFS observer. All paths are explicit; no registry or game-root discovery.
# All output names are exclusive-create. Run only with a bounded owner or an explicit manual wrapper.
param(
  [Parameter(Mandatory = $true)][string]$Out,
  [Parameter(Mandatory = $true)][string]$Paths,
  [Parameter(Mandatory = $true)][string]$GameData
)
$ErrorActionPreference = 'Stop'

function Assert-PlainLocal([string]$Value, [string]$Label) {
  if ($Value -cnotmatch '^[A-Za-z]:[\\/]' -or $Value.Length -gt 240) { throw "$Label must be an explicit local drive path" }
  if ($Value -match '[\x00-\x1F<>:"|?*]' -and $Value.Substring(2) -match '[\x00-\x1F<>:"|?*]') { throw "$Label has an invalid component" }
  $full = [IO.Path]::GetFullPath($Value)
  if (-not [string]::Equals($full.TrimEnd('\', '/'), $Value.TrimEnd('\', '/'), [StringComparison]::OrdinalIgnoreCase)) { throw "$Label has an ambiguous spelling" }
  foreach ($component in ($Value.Substring(3) -split '[\\/]')) {
    if (-not $component -or $component -eq '.' -or $component -eq '..' -or $component -match '[. ]$' -or
        $component -match '~[0-9]' -or $component -match '^(?i:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)') {
      throw "$Label has an unsafe component"
    }
  }
  return $full
}

function Assert-Member([string]$Relative) {
  if (-not $Relative -or $Relative.Length -gt 240 -or $Relative -cnotmatch '^[A-Za-z0-9_.+() -]+([/][A-Za-z0-9_.+() -]+)*$') {
    throw 'invalid VFS member'
  }
  foreach ($component in ($Relative -split '/')) {
    if ($component -eq '.' -or $component -eq '..' -or $component -match '[. ]$' -or
        $component -match '~[0-9]' -or $component -match '^(?i:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)') {
      throw 'unsafe VFS member'
    }
  }
}

function Test-Occupied([string]$Name) {
  try { [void][IO.File]::GetAttributes($Name); return $true }
  catch [IO.FileNotFoundException] { return $false }
  catch [IO.DirectoryNotFoundException] { return $false }
}

function Write-Exclusive([string]$Name, [string]$Value) {
  $raw = (New-Object Text.UTF8Encoding($false, $true)).GetBytes($Value)
  $stream = New-Object IO.FileStream($Name, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
  try { $stream.Write($raw, 0, $raw.Length); $stream.Flush($true) }
  finally { $stream.Dispose() }
}

# Validate every name before the first output file, and refuse an inaccessible
# existing name as occupied rather than accidentally overwriting its content.
$Out = Assert-PlainLocal $Out 'Out'
if ((Test-Occupied $Out) -or (Test-Occupied "$Out.started") -or (Test-Occupied "$Out.error")) {
  throw 'VFS output collision'
}
try {
  $GameData = Assert-PlainLocal $GameData 'GameData'
  if (-not [IO.Directory]::Exists($GameData)) { throw 'GameData is missing' }
  if (([IO.File]::GetAttributes($GameData) -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'GameData is a reparse point' }
  $names = @($Paths -split '\|')
  if ($names.Count -lt 1 -or $names.Count -gt 64) { throw 'invalid VFS member count' }
  $seen = @{}
  foreach ($name in $names) {
    Assert-Member $name
    $fold = $name.ToUpperInvariant()
    if ($seen.ContainsKey($fold)) { throw 'duplicate VFS member' }
    $seen[$fold] = $true
  }
  Write-Exclusive "$Out.started" ([DateTime]::UtcNow.ToString('o'))
  $files = [ordered]@{}
  foreach ($rel in $names) {
    $file = [IO.Path]::Combine($GameData, ($rel -replace '/', '\'))
    $info = New-Object IO.FileInfo($file)
    if ($info.Exists) {
      if (($info.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'VFS member is a reparse point' }
      $hash = [Security.Cryptography.SHA256]::Create()
      $stream = New-Object IO.FileStream($file, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
      try {
        if ($stream.Length -gt 1048576) { throw 'VFS file exceeds one MiB read cap' }
        $bytes = $hash.ComputeHash($stream)
        $size = $stream.Length
      } finally { $stream.Dispose(); $hash.Dispose() }
      $sha = [BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant()
      $text = if ($file -match '\.(ini|txt|json)$') { [IO.File]::ReadAllText($file, (New-Object Text.UTF8Encoding($false, $true))) } else { $null }
      $files[$rel] = [ordered]@{ bytes = $size; sha256 = $sha; text = $text }
    } else { $files[$rel] = [ordered]@{ present = $false } }
  }
  $result = [ordered]@{ schema = 'skyrim.vfs-probe.v2'; utc = [DateTime]::UtcNow.ToString('o'); pid = $PID; data = $GameData; files = $files }
  Write-Exclusive $Out ($result | ConvertTo-Json -Depth 5 -Compress)
} catch {
  try { Write-Exclusive "$Out.error" ($_.Exception.Message) } catch {}
  throw
}
