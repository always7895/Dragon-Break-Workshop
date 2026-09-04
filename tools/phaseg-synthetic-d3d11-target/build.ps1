[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$OutputDirectory,

    [Parameter(Mandatory = $true)]
    [string]$ToolchainRoot
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$ExpectedCompilerVersion = '16.2.0'
$ExpectedCompilerTarget = 'x86_64-w64-mingw32'
$OutputFileName = 'phaseg-synthetic-d3d11-triangle.exe'
$RequiredImports = @(
    'd3d11.dll',
    'd3dcompiler_47.dll',
    'dxgi.dll',
    'kernel32.dll',
    'user32.dll'
)

function Invoke-CapturedNative {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [Parameter(Mandatory = $true)][string]$Operation
    )

    $captureRoot = if (-not [string]::IsNullOrWhiteSpace($env:RUNNER_TEMP)) {
        $env:RUNNER_TEMP
    }
    else {
        [IO.Path]::GetTempPath()
    }
    $captureID = [Guid]::NewGuid().ToString('N')
    $stdoutPath = Join-Path $captureRoot ("phaseg-native-$captureID.stdout.txt")
    $stderrPath = Join-Path $captureRoot ("phaseg-native-$captureID.stderr.txt")
    $priorPath = $env:Path
    $priorPreference = $ErrorActionPreference
    $nativeDirectory = Split-Path -Parent $FilePath
    try {
        $env:Path = "$nativeDirectory;$priorPath"
        $ErrorActionPreference = 'Continue'
        & $FilePath @Arguments 1> $stdoutPath 2> $stderrPath
        $exitCode = $LASTEXITCODE
        $ErrorActionPreference = $priorPreference

        $stdout = if (Test-Path -LiteralPath $stdoutPath) { [IO.File]::ReadAllText($stdoutPath) } else { '' }
        $stderr = if (Test-Path -LiteralPath $stderrPath) { [IO.File]::ReadAllText($stderrPath) } else { '' }
        foreach ($text in @($stdout, $stderr)) {
            if (-not [string]::IsNullOrWhiteSpace($text)) {
                Write-Host $text.TrimEnd()
            }
        }
        if ($exitCode -ne 0) {
            throw "$Operation failed with exit code $exitCode"
        }
        return [pscustomobject]@{
            ExitCode = $exitCode
            Stdout = $stdout
            Stderr = $stderr
        }
    }
    finally {
        $ErrorActionPreference = $priorPreference
        $env:Path = $priorPath
        Remove-Item -LiteralPath $stdoutPath, $stderrPath -Force -ErrorAction SilentlyContinue
    }
}

function Get-RootToken {
    param([Parameter(Mandatory = $true)][string]$Root)

    $bytes = [Text.Encoding]::UTF8.GetBytes(([IO.Path]::GetFullPath($Root).TrimEnd([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar)).ToLowerInvariant())
    $sha256 = [Security.Cryptography.SHA256]::Create()
    try {
        return ([BitConverter]::ToString($sha256.ComputeHash($bytes))).Replace('-', '').ToUpperInvariant()
    }
    finally {
        $sha256.Dispose()
    }
}

function Resolve-PinnedCompiler {
    param([Parameter(Mandatory = $true)][string]$RequestedToolchainRoot)

    if ([string]::IsNullOrWhiteSpace($RequestedToolchainRoot)) {
        throw 'BLOCKED_SERVICE_VISIBLE_TOOLCHAIN_ROOT_REQUIRED'
    }
    $root = [IO.Path]::GetFullPath($RequestedToolchainRoot)
    if (-not (Test-Path -LiteralPath $root -PathType Container)) {
        throw 'BLOCKED_SERVICE_VISIBLE_TOOLCHAIN_ROOT_REQUIRED'
    }
    $resolved = Join-Path $root 'bin\gcc.exe'
    $gxx = Join-Path $root 'bin\g++.exe'
    if (-not (Test-Path -LiteralPath $resolved -PathType Leaf) -or -not (Test-Path -LiteralPath $gxx -PathType Leaf)) {
        throw 'BLOCKED_SERVICE_VISIBLE_TOOLCHAIN_ROOT_REQUIRED'
    }
    if ($resolved -notmatch '(?i)[\\/]ucrt64[\\/]bin[\\/]gcc\.exe$') {
        throw 'BLOCKED_SERVICE_VISIBLE_TOOLCHAIN_ROOT_REQUIRED'
    }

    $priorPath = $env:Path
    $priorPreference = $ErrorActionPreference
    try {
        $env:Path = "$(Split-Path -Parent $resolved);$priorPath"
        $ErrorActionPreference = 'Continue'
        $versionOutput = (& $resolved -dumpfullversion 2>&1 | Out-String).Trim()
        $versionExit = $LASTEXITCODE
        $targetOutput = (& $resolved -dumpmachine 2>&1 | Out-String).Trim()
        $targetExit = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $priorPreference
        $env:Path = $priorPath
    }
    if ($versionExit -ne 0 -or $targetExit -ne 0 -or
        $versionOutput -ne $ExpectedCompilerVersion -or
        $targetOutput -ne $ExpectedCompilerTarget) {
        throw "Pinned compiler UCRT64_GCC_16_2_0 was not found with version $ExpectedCompilerVersion and target $ExpectedCompilerTarget"
    }
    return $resolved
}

function Get-GitBlobSHA1 {
    param([byte[]]$Bytes)

    $header = [Text.Encoding]::ASCII.GetBytes("blob $($Bytes.Length)`0")
    [byte[]]$payload = New-Object byte[] ($header.Length + $Bytes.Length)
    [Array]::Copy($header, 0, $payload, 0, $header.Length)
    [Array]::Copy($Bytes, 0, $payload, $header.Length, $Bytes.Length)
    $sha1 = [Security.Cryptography.SHA1]::Create()
    try {
        return ([BitConverter]::ToString($sha1.ComputeHash($payload))).Replace('-', '').ToLowerInvariant()
    }
    finally {
        $sha1.Dispose()
    }
}

$scriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$sourcePath = Join-Path $scriptRoot 'triangle.c'
if (-not (Test-Path -LiteralPath $sourcePath -PathType Leaf)) {
    throw 'Synthetic D3D11 target source is missing'
}

if (Test-Path -LiteralPath $OutputDirectory) {
    if (@(Get-ChildItem -LiteralPath $OutputDirectory -Force).Count -ne 0) {
        throw 'Output directory must be fresh and empty'
    }
}
else {
    New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null
}
$outputRoot = (Resolve-Path -LiteralPath $OutputDirectory).Path
$outputPath = Join-Path $outputRoot $OutputFileName
$toolchainRootResolved = [IO.Path]::GetFullPath($ToolchainRoot)
$compiler = Resolve-PinnedCompiler -RequestedToolchainRoot $toolchainRootResolved
$compilerDirectory = Split-Path -Parent $compiler
$gxxPath = Join-Path $compilerDirectory 'g++.exe'
$objdump = Join-Path $compilerDirectory 'objdump.exe'
if (-not (Test-Path -LiteralPath $objdump -PathType Leaf)) {
    throw 'Pinned toolchain objdump.exe is missing'
}

$normalizedSourceRoot = $scriptRoot.Replace('\', '/')
$arguments = @(
    '-std=c17',
    '-Os',
    '-Wall',
    '-Wextra',
    '-Werror',
    '-D_WIN32_WINNT=0x0601',
    '-DWINVER=0x0601',
    '-ffunction-sections',
    '-fdata-sections',
    '-fno-ident',
    "-ffile-prefix-map=$normalizedSourceRoot=.",
    "-fmacro-prefix-map=$normalizedSourceRoot=.",
    '-Wl,--gc-sections',
    '-Wl,--no-insert-timestamp',
    '-Wl,--nxcompat',
    '-Wl,--dynamicbase',
    '-Wl,--high-entropy-va',
    '-static-libgcc',
    '-municode',
    '-UUNICODE',
    '-U_UNICODE',
    '-mwindows',
    '-s',
    '-o',
    $outputPath,
    $sourcePath,
    '-ld3d11',
    '-ld3dcompiler',
    '-ldxgi',
    '-luuid',
    '-luser32',
    '-lkernel32'
)

$null = Invoke-CapturedNative -FilePath $compiler -Arguments $arguments -Operation 'Pinned compiler'
if (-not (Test-Path -LiteralPath $outputPath -PathType Leaf)) {
    throw 'Compiler did not produce the expected PE executable'
}

$binaryBytes = [IO.File]::ReadAllBytes($outputPath)
if ($binaryBytes.Length -lt 512) {
    throw 'Compiled target is unexpectedly small'
}
if ($binaryBytes[0] -ne 0x4D -or $binaryBytes[1] -ne 0x5A) {
    throw 'Compiled target does not have an MZ header'
}
$peOffset = [BitConverter]::ToInt32($binaryBytes, 0x3C)
if ($peOffset -lt 0 -or ($peOffset + 12) -gt $binaryBytes.Length) {
    throw 'Compiled target has an invalid PE header offset'
}
if ($binaryBytes[$peOffset] -ne 0x50 -or $binaryBytes[$peOffset + 1] -ne 0x45 -or
    $binaryBytes[$peOffset + 2] -ne 0x00 -or $binaryBytes[$peOffset + 3] -ne 0x00) {
    throw 'Compiled target does not have a PE signature'
}
$peTimestamp = [BitConverter]::ToUInt32($binaryBytes, $peOffset + 8)
if ($peTimestamp -ne 0) {
    throw "PE/COFF timestamp is not zero: $peTimestamp"
}

$objdumpResult = Invoke-CapturedNative -FilePath $objdump -Arguments @('-p', $outputPath) -Operation 'objdump'
$objdumpOutput = $objdumpResult.Stdout + $objdumpResult.Stderr
$imports = @(
    [regex]::Matches($objdumpOutput, '(?im)^\s*DLL Name:\s*([^\r\n]+?)\s*$') |
        ForEach-Object { $_.Groups[1].Value.Trim().ToLowerInvariant() } |
        Sort-Object -Unique
)
foreach ($requiredImport in $RequiredImports) {
    if ($imports -notcontains $requiredImport.ToLowerInvariant()) {
        throw "Compiled target is missing required import $requiredImport"
    }
}

$sourceBytes = [IO.File]::ReadAllBytes($sourcePath)
$scriptBytes = [IO.File]::ReadAllBytes($MyInvocation.MyCommand.Path)
$manifest = [ordered]@{
    schema_version = 'modops.phase-g-synthetic-d3d11-target-compile-only-manifest.v1'
    compile_only = $true
    target_executed = $false
    trace_invoked = $false
    runtime_capture_performed = $false
    compiler_identity = 'UCRT64_GCC_16_2_0'
    compiler_version = $ExpectedCompilerVersion
    compiler_target = $ExpectedCompilerTarget
    toolchain_root_sha256 = Get-RootToken -Root $toolchainRootResolved
    gcc_sha256 = (Get-FileHash -Algorithm SHA256 -LiteralPath $compiler).Hash
    gxx_sha256 = (Get-FileHash -Algorithm SHA256 -LiteralPath $gxxPath).Hash
    source_git_blob_sha1 = Get-GitBlobSHA1 -Bytes $sourceBytes
    source_sha256 = (Get-FileHash -Algorithm SHA256 -LiteralPath $sourcePath).Hash
    source_bytes = $sourceBytes.Length
    build_script_git_blob_sha1 = Get-GitBlobSHA1 -Bytes $scriptBytes
    build_script_sha256 = (Get-FileHash -Algorithm SHA256 -LiteralPath $MyInvocation.MyCommand.Path).Hash
    build_script_bytes = $scriptBytes.Length
    binary_sha256 = (Get-FileHash -Algorithm SHA256 -LiteralPath $outputPath).Hash
    binary_bytes = $binaryBytes.Length
    pe_coff_timestamp = $peTimestamp
    required_imports = @($RequiredImports)
    observed_imports = @($imports)
    output_file_name = $OutputFileName
}

$manifest | ConvertTo-Json -Depth 5 -Compress
