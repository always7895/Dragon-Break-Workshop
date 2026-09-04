Set-StrictMode -Version Latest

function Get-PhaseGSha256 {
    param([Parameter(Mandatory = $true)][string]$Path)
    return (Get-FileHash -Algorithm SHA256 -LiteralPath $Path).Hash.ToUpperInvariant()
}

function Get-PhaseGRootToken {
    param([Parameter(Mandatory = $true)][string]$Root)
    $bytes = [Text.Encoding]::UTF8.GetBytes(([IO.Path]::GetFullPath($Root).TrimEnd([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar)).ToLowerInvariant())
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($sha.ComputeHash($bytes))).Replace('-', '').ToUpperInvariant() }
    finally { $sha.Dispose() }
}

function Get-PhaseGAttestationDirectories {
    param([Parameter(Mandatory = $true)][string]$Root)
    $directories = New-Object 'System.Collections.Generic.List[string]'
    $rootFull = [IO.Path]::GetFullPath($Root)
    $parent = Split-Path -Parent $rootFull
    if (-not [string]::IsNullOrWhiteSpace($parent)) {
        $directories.Add((Join-Path $parent 'evidence'))
        $grandParent = Split-Path -Parent $parent
        if (-not [string]::IsNullOrWhiteSpace($grandParent)) {
            $directories.Add((Join-Path $grandParent 'evidence'))
        }
    }
    return @($directories | Select-Object -Unique)
}

function Test-PhaseGToolchainCandidate {
    param(
        [Parameter(Mandatory = $true)][string]$Id,
        [string]$Root
    )
    $record = [ordered]@{
        Id = $Id
        Root = $Root
        Exists = $false
        GccExists = $false
        GxxExists = $false
        Version = ''
        Target = ''
        GccSha256 = ''
        GxxSha256 = ''
        ExpectedManifestSha256 = ''
        InstalledManifestSha256 = ''
        RootSha256 = ''
        Valid = $false
        RejectReason = ''
    }
    if ([string]::IsNullOrWhiteSpace($Root)) {
        $record.RejectReason = 'UNRESOLVED'
        return [pscustomobject]$record
    }
    $rootFull = [IO.Path]::GetFullPath($Root)
    $record.Root = $rootFull
    $record.RootSha256 = Get-PhaseGRootToken -Root $rootFull
    if (-not [IO.Directory]::Exists($rootFull)) {
        $record.RejectReason = 'ROOT_NOT_FOUND'
        return [pscustomobject]$record
    }
    $record.Exists = $true
    $gcc = Join-Path $rootFull 'bin\gcc.exe'
    $gxx = Join-Path $rootFull 'bin\g++.exe'
    $record.GccExists = [IO.File]::Exists($gcc)
    $record.GxxExists = [IO.File]::Exists($gxx)
    if (-not $record.GccExists -or -not $record.GxxExists) {
        $record.RejectReason = 'COMPILER_EXECUTABLE_MISSING'
        return [pscustomobject]$record
    }
    $priorPath = $env:Path
    $priorPreference = $ErrorActionPreference
    try {
        $env:Path = "$(Join-Path $rootFull 'bin');$priorPath"
        $ErrorActionPreference = 'Continue'
        $version = (& $gcc -dumpfullversion 2>&1 | Out-String).Trim()
        $versionExit = $LASTEXITCODE
        $target = (& $gcc -dumpmachine 2>&1 | Out-String).Trim()
        $targetExit = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $priorPreference
        $env:Path = $priorPath
    }
    if ($versionExit -ne 0 -or $targetExit -ne 0) {
        $record.RejectReason = 'COMPILER_IDENTITY_COMMAND_FAILED'
        return [pscustomobject]$record
    }
    $record.Version = $version
    $record.Target = $target
    $record.GccSha256 = Get-PhaseGSha256 -Path $gcc
    $record.GxxSha256 = Get-PhaseGSha256 -Path $gxx
    if ($record.Version -ne '16.2.0') {
        $record.RejectReason = 'VERSION_MISMATCH'
        return [pscustomobject]$record
    }
    if ($record.Target -ne 'x86_64-w64-mingw32') {
        $record.RejectReason = 'TARGET_MISMATCH'
        return [pscustomobject]$record
    }
    $manifestPairFound = $false
    foreach ($evidenceDir in Get-PhaseGAttestationDirectories -Root $rootFull) {
        $expected = Join-Path $evidenceDir 'expected-attestation-paths.txt'
        $installed = Join-Path $evidenceDir 'installed-byte-manifest.txt'
        if ([IO.File]::Exists($expected) -and [IO.File]::Exists($installed)) {
            $record.ExpectedManifestSha256 = Get-PhaseGSha256 -Path $expected
            $record.InstalledManifestSha256 = Get-PhaseGSha256 -Path $installed
            $manifestPairFound = $true
            break
        }
    }
    if (-not $manifestPairFound) {
        $record.RejectReason = 'ATTESTATION_MANIFEST_MISSING'
        return [pscustomobject]$record
    }
    if ($record.ExpectedManifestSha256 -ne $env:EXPECTED_TOOLCHAIN_MANIFEST_SHA256) {
        $record.RejectReason = 'EXPECTED_ATTESTATION_MANIFEST_HASH_MISMATCH'
        return [pscustomobject]$record
    }
    if ($record.InstalledManifestSha256 -ne $env:INSTALLED_TOOLCHAIN_MANIFEST_SHA256) {
        $record.RejectReason = 'INSTALLED_BYTE_MANIFEST_HASH_MISMATCH'
        return [pscustomobject]$record
    }
    $record.Valid = $true
    $record.RejectReason = ''
    return [pscustomobject]$record
}

function Resolve-PhaseGServiceToolchainRoot {
    $candidateInputs = @(
        [pscustomobject]@{ Id = 'PROGRAM_DATA_FRESH_CANONICAL'; Root = (Join-Path $env:ProgramData 'Skyrim-ModOps\toolchains\ucrt64-gcc-16.2.0\ucrt64') }
    )
    $seen = @{}
    $results = New-Object 'System.Collections.Generic.List[object]'
    foreach ($input in $candidateInputs) {
        $key = if ([string]::IsNullOrWhiteSpace($input.Root)) { $input.Id } else { [IO.Path]::GetFullPath($input.Root).ToLowerInvariant() }
        if ($seen.ContainsKey($key)) { continue }
        $seen[$key] = $true
        $results.Add((Test-PhaseGToolchainCandidate -Id $input.Id -Root $input.Root))
    }
    foreach ($result in $results) {
        $reason = if ([string]::IsNullOrWhiteSpace($result.RejectReason)) { 'VALID' } else { $result.RejectReason }
        Write-Host ("TOOLCHAIN_CANDIDATE id={0} exists={1} gcc={2} gxx={3} version={4} target={5} valid={6} reason={7}" -f $result.Id, $result.Exists, $result.GccExists, $result.GxxExists, $result.Version, $result.Target, $result.Valid, $reason)
    }
    $valid = @($results | Where-Object { $_.Valid })
    if ($valid.Count -ne 1) {
        Write-Host ("SERVICE_VISIBLE_TOOLCHAIN_VALID_ROOT_COUNT=$($valid.Count)")
        throw 'BLOCKED_SERVICE_VISIBLE_TOOLCHAIN_ROOT_REQUIRED'
    }
    return $valid[0]
}
