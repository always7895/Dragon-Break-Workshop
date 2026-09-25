#Requires -Version 5.1
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Invoke-VerifiedFileRenameTransaction {
 [CmdletBinding()]
 param(
  [Parameter(Mandatory)][string]$SourcePath,
  [Parameter(Mandatory)][string]$DestinationPath,
  [Parameter(Mandatory)][string]$AllowedSourcePath,
  [Parameter(Mandatory)][string]$AllowedDestinationPath,
  [Parameter(Mandatory)][string]$PreimageHash,
  [Parameter(Mandatory)][Int64]$PreimageSize,
  [Parameter(Mandatory)][string]$StatePath,
  [string[]]$ProtectedRoots = @(),
  [scriptblock]$PostRenameAction
 )
 function Full([string]$Path) {
  if ([string]::IsNullOrWhiteSpace($Path) -or -not [IO.Path]::IsPathRooted($Path) -or $Path -match '^[\\/]{2}\?\\' -or $Path -match '(^|[\\/])\.{1,2}([\\/]|$)' -or $Path -match '^[A-Za-z]:[^\\/]') { throw "NONCANONICAL_PATH:$Path" }
  return [IO.Path]::GetFullPath($Path)
 }
 function Assert-PlainPath([string]$Path, [bool]$LeafMayBeAbsent) {
  $itemPath = $Path
  if ($LeafMayBeAbsent) { if (-not (Test-Path -LiteralPath $itemPath)) { $itemPath = [IO.Directory]::GetParent($itemPath).FullName } }
  while ($true) {
   $item = Get-Item -LiteralPath $itemPath -Force -ErrorAction Stop
   $linkType=[string]($item.LinkType)
   $isReparse=(($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0)
   $isLink=($linkType.Length -ne 0)
   if (($isReparse) -or ($isLink)) { throw "REPARSE_OR_LINK_PATH:$itemPath" }
   $parentInfo=[IO.Directory]::GetParent($itemPath)
   if ($null -eq $parentInfo) { break }
   $parent=$parentInfo.FullName
   if ($parent -eq $itemPath) { break }
   $itemPath = $parent
  }
 }
 function Digest([string]$Path) { (Get-FileHash -LiteralPath $Path -Algorithm SHA256 -ErrorAction Stop).Hash.ToLowerInvariant() }
 function Manifest([string]$Root) {
  Assert-PlainPath -Path $Root -LeafMayBeAbsent:$false
  $entries=@(Get-ChildItem -LiteralPath $Root -Recurse -Force -ErrorAction Stop | Sort-Object FullName)
  foreach($entry in $entries) {
   $linkType=[string]($entry.LinkType)
   $isReparse=(($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0)
   if ($isReparse -or $linkType.Length -ne 0) { throw "REPARSE_OR_LINK_PROTECTED_DESCENDANT:$($entry.FullName)" }
  }
  return @($entries | ForEach-Object {
   $relative=$_.FullName.Substring($Root.Length).TrimStart('\')
   if ($_.PSIsContainer) { [ordered]@{ relative=$relative; kind='directory' } }
   else { [ordered]@{ relative=$relative; kind='file'; length=[Int64]$_.Length; sha256=Digest ($_.FullName) } }
  })
 }
 function Same($A,$B) { (($A | ConvertTo-Json -Depth 8 -Compress) -ceq ($B | ConvertTo-Json -Depth 8 -Compress)) }
 function Write-State([string]$Status,[string]$Detail) {
  $state.status=$Status; $state.detail=$Detail; $state.updated_utc=[DateTime]::UtcNow.ToString('o')
  $state | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $stateFull -Encoding UTF8 -NoNewline -ErrorAction Stop
 }
 function Assert-Preimage([string]$Path) {
  if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw 'STALE_OR_MISSING_SOURCE' }
  $item=Get-Item -LiteralPath $Path -Force -ErrorAction Stop
  if ($item.Length -ne $PreimageSize -or (Digest $Path) -ne $PreimageHash.ToLowerInvariant()) { throw 'STALE_PREIMAGE' }
 }
 $sourceFull=Full $SourcePath; $destinationFull=Full $DestinationPath; $allowedSourceFull=Full $AllowedSourcePath; $allowedDestinationFull=Full $AllowedDestinationPath; $stateFull=Full $StatePath
 if ($SourcePath -cne $sourceFull -or $DestinationPath -cne $destinationFull -or $AllowedSourcePath -cne $allowedSourceFull -or $AllowedDestinationPath -cne $allowedDestinationFull -or $StatePath -cne $stateFull) { throw 'ALTERNATE_PATH_REJECTED' }
 if ($sourceFull -cne $allowedSourceFull -or $destinationFull -cne $allowedDestinationFull) { throw 'INTENDED_ALLOWLIST_REJECTED' }
 if ($PreimageHash -notmatch '^[0-9a-fA-F]{64}$' -or $PreimageSize -lt 0) { throw 'INVALID_PREIMAGE_DECLARATION' }
 if ([IO.Path]::GetPathRoot($sourceFull) -cne [IO.Path]::GetPathRoot($destinationFull)) { throw 'CROSS_VOLUME_RENAME_REJECTED' }
 if ($sourceFull -ceq $destinationFull -or (Test-Path -LiteralPath $destinationFull)) { throw 'DESTINATION_COLLISION_OR_IDENTITY' }
 if (Test-Path -LiteralPath $stateFull) { throw 'UNKNOWN_EXISTING_TRANSACTION_STATE' }
 Assert-PlainPath -Path $sourceFull -LeafMayBeAbsent:$false; Assert-PlainPath -Path $destinationFull -LeafMayBeAbsent:$true; Assert-PlainPath -Path ([IO.Directory]::GetParent($stateFull).FullName) -LeafMayBeAbsent:$false
 $lockPath=$stateFull + '.lock'; $lock=$null; $renamed=$false; $rollbackAttempted=$false; $state=$null
 $protectedBefore=[ordered]@{}
 try {
  # DeleteOnClose binds lock cleanup to this exact CreateNew/FileShare.None handle.
  $lock=[IO.FileStream]::new($lockPath,[IO.FileMode]::CreateNew,[IO.FileAccess]::ReadWrite,[IO.FileShare]::None,4096,[IO.FileOptions]::DeleteOnClose)
  foreach($root in @($ProtectedRoots | Sort-Object -Unique)) { $rootFull=Full $root; if ($root -cne $rootFull) { throw 'ALTERNATE_PROTECTED_ROOT_REJECTED' }; $protectedBefore[$rootFull]=Manifest $rootFull }
  $state=[ordered]@{ version=1; status='PREPARED'; source=$sourceFull; destination=$destinationFull; intended_allowlist=@([ordered]@{source=$allowedSourceFull;destination=$allowedDestinationFull}); expected_sha256=$PreimageHash.ToLowerInvariant(); expected_size=$PreimageSize; protected_roots=@($protectedBefore.Keys); created_utc=[DateTime]::UtcNow.ToString('o'); updated_utc=$null; detail=$null }
  Write-State 'PREPARED' 'final preimage pending'
  Assert-Preimage $sourceFull
  if (Test-Path -LiteralPath $destinationFull) { throw 'DESTINATION_COLLISION' }
  Move-Item -LiteralPath $sourceFull -Destination $destinationFull -ErrorAction Stop
  $renamed=$true; Write-State 'RENAMED' 'rename completed; postflight pending'
  Assert-Preimage $destinationFull
  if (Test-Path -LiteralPath $sourceFull) { throw 'SOURCE_REAPPEARED_AFTER_RENAME' }
  if ($null -ne $PostRenameAction) { & $PostRenameAction }
  Assert-Preimage $destinationFull
  foreach($root in $protectedBefore.Keys) { if (-not (Same $protectedBefore[$root] (Manifest $root))) { throw "PROTECTED_ROOT_DRIFT:$root" } }
  Write-State 'COMMITTED' 'exact destination and protected roots verified'
  return [pscustomobject]@{ Status='COMMITTED'; Source=$sourceFull; Destination=$destinationFull; StatePath=$stateFull }
 } catch {
  $original=$_.Exception
  $mustRollback=$renamed
  if (-not $mustRollback -and $null -ne $state) {
   try {
    $sourceExists=Test-Path -LiteralPath $sourceFull -PathType Leaf
    $destinationExists=Test-Path -LiteralPath $destinationFull -PathType Leaf
    if (-not $sourceExists -and $destinationExists) {
     Assert-Preimage $destinationFull
     $mustRollback=$true
    } elseif ($sourceExists -and -not $destinationExists) {
     Write-State 'REJECTED' ('rename did not complete: '+$original.Message)
    } else {
     Write-State 'UNKNOWN' ('ambiguous rename exception state: '+$original.Message)
    }
   } catch {
    try { Write-State 'UNKNOWN' ('unable to reconcile rename exception state: '+$original.Message+'; reconciliation: '+$_.Exception.Message) } catch {}
   }
  }
  if ($mustRollback) {
   $rollbackAttempted=$true
   try {
    if (-not (Test-Path -LiteralPath $destinationFull -PathType Leaf)) { throw 'ROLLBACK_DESTINATION_MISSING' }
    Assert-Preimage $destinationFull
    if (Test-Path -LiteralPath $sourceFull) { throw 'ROLLBACK_SOURCE_ALREADY_EXISTS' }
    Move-Item -LiteralPath $destinationFull -Destination $sourceFull -ErrorAction Stop
    Assert-Preimage $sourceFull
    if (Test-Path -LiteralPath $destinationFull) { throw 'ROLLBACK_DESTINATION_REMAINS' }
    foreach($root in $protectedBefore.Keys) { if (-not (Same $protectedBefore[$root] (Manifest $root))) { throw "ROLLBACK_PROTECTED_ROOT_DRIFT:$root" } }
    Write-State 'ROLLED_BACK' ('post-rename exception: '+$original.Message)
   } catch {
    $rollbackError=$_.Exception
    try { Write-State 'ROLLBACK_FAILED' ('original: '+$original.Message+'; rollback: '+$rollbackError.Message) } catch {}
    throw "RENAME_TRANSACTION_ROLLBACK_FAILED: $($original.Message); $($rollbackError.Message)"
   }
  }
  throw
 } finally {
  if ($null -ne $lock) { $lock.Dispose() }
 }
}
