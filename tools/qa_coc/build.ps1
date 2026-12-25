# PowerShell 5.1; deterministic VERIFY-only ModOpsQACoc build (LF, UTF-8 BOM).
# All downloads are pinned and validated; never uses a floating branch or latest.
param(
    # Pinned dependency cache shared with tools/first_run/build-offline.ps1.
    [string] $CacheRoot = (Join-Path $env:LOCALAPPDATA 'DragonBreak\qa_coc_deps'),
    [string] $BuildRoot = ''
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$src = Split-Path -Parent $MyInvocation.MyCommand.Path
New-Item -ItemType Directory -Force -Path $CacheRoot | Out-Null

$commonSha = '786b514953853a9a75bd8fe990d1e6b977d7809d'
$vcpkgSha = 'ee12231b20c95013c6638d845d04c91559a1d1ff'
$bundleSha = '8e3aedbd037fa0de9500676fb580544cd9bc7f7df1cad23e4506846c2f2426bb'

function Assert-Hash([string]$Path, [string]$Wanted) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw "Required pinned file missing: $Path"
    }
    $got = (Get-FileHash -Algorithm SHA256 -LiteralPath $Path).Hash.ToLowerInvariant()
    if ($got -ne $Wanted) { throw "SHA256 mismatch for $Path : $got (expected $Wanted)" }
}
function Assert-Exit([string]$Operation) {
    if ($LASTEXITCODE -ne 0) { throw "$Operation failed (exit $LASTEXITCODE)" }
}
function Get-PinnedRepo([string]$Dir, [string]$Url, [string]$Revision, [string]$Tag) {
    if (-not (Test-Path -LiteralPath (Join-Path $Dir '.git'))) {
        New-Item -ItemType Directory -Force -Path $Dir | Out-Null
        & git -C $Dir init -q; Assert-Exit 'git init'
        & git -C $Dir remote add origin $Url; Assert-Exit 'git remote'
        if ($Tag) {
            & git -C $Dir fetch --depth 1 origin "refs/tags/$Tag"; Assert-Exit 'pinned tag fetch'
        } else {
            & git -C $Dir fetch --depth 1 origin $Revision; Assert-Exit 'pinned commit fetch'
        }
        & git -C $Dir checkout --detach FETCH_HEAD -q; Assert-Exit 'pinned checkout'
    }
    $actual = (& git -C $Dir rev-parse HEAD).Trim()
    Assert-Exit 'pinned HEAD check'
    if ($actual -ne $Revision) { throw "Unexpected source revision: $actual != $Revision" }
    Write-Output "PINNED_SOURCE=$Dir $actual"
}

$vswhere = 'C:/Program Files (x86)/Microsoft Visual Studio/Installer/vswhere.exe'
if (-not (Test-Path $vswhere)) { throw 'Visual Studio Build Tools vswhere missing' }
$vs = (& $vswhere -version '[17.14,17.15)' -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath | Select-Object -First 1).Trim()
if (-not $vs) { throw 'Visual Studio Build Tools not found' }
$cmake = Join-Path $vs 'Common7/IDE/CommonExtensions/Microsoft/CMake/CMake/bin/cmake.exe'
$ninja = Join-Path $vs 'Common7/IDE/CommonExtensions/Microsoft/CMake/Ninja/ninja.exe'
$vcvars = Join-Path $vs 'VC/Auxiliary/Build/vcvars64.bat'
$vcpkgBinary = Join-Path $vs 'VC/vcpkg/vcpkg.exe'
foreach ($path in @($cmake,$ninja,$vcvars,$vcpkgBinary)) {
    if (-not (Test-Path $path)) { throw "Required free Build Tools component missing: $path" }
}
# Import the MSVC + Windows SDK environment into this PowerShell session.
$lines = & "$env:ComSpec" /d /s /c "`"$vcvars`" 10.0.26100.0 -vcvars_ver=14.44.35207 >nul && set"
Assert-Exit 'MSVC environment'
foreach ($line in $lines) {
    if ($line -match '^([^=][^=]*)=(.*)$') {
        [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2], 'Process')
    }
}
Write-Output "COMPILER=$((Get-Command cl.exe -ErrorAction Stop).Source)"
$compilerVersion = (Get-Item (Get-Command cl.exe -ErrorAction Stop).Source).VersionInfo.FileVersion
if ($compilerVersion -cne '19.44.35228.0' -or $env:VCToolsVersion -cne '14.44.35207') {
    throw "Pinned MSVC version mismatch: $compilerVersion / $env:VCToolsVersion"
}
$cmakeOutput = @(& $cmake --version)
Assert-Exit 'CMake version check'
$cmakeVersion = $cmakeOutput[0].Trim()
if ($cmakeVersion -cne 'cmake version 3.31.6-msvc6') { throw "Pinned CMake version mismatch: $cmakeVersion" }
$ninjaVersion = (& $ninja --version).Trim()
Assert-Exit 'Ninja version check'
if ($ninjaVersion -cne '1.12.1') { throw "Pinned Ninja version mismatch: $ninjaVersion" }
if ($env:WindowsSDKVersion.TrimEnd('\') -cne '10.0.26100.0') { throw 'Pinned Windows SDK version mismatch' }
Write-Output "TOOLCHAIN=$compilerVersion / $cmakeVersion / Ninja $ninjaVersion / SDK $env:WindowsSDKVersion"
# Ambient compiler/linker flags must not silently change the recorded build.
foreach ($flagEnv in @('CL', '_CL_', 'LINK', '_LINK_')) {
    [Environment]::SetEnvironmentVariable($flagEnv, $null, 'Process')
}

$commonSrc = Join-Path $CacheRoot 'commonlib-src-v16.5.0'
Get-PinnedRepo $commonSrc 'https://github.com/alandtse/CommonLibSSE-NG.git' $commonSha 'v16.5.0'
$vcpkgRoot = Join-Path $CacheRoot 'vcpkg-ee12231'
Get-PinnedRepo $vcpkgRoot 'https://github.com/microsoft/vcpkg.git' $vcpkgSha ''
$env:VCPKG_ROOT = $vcpkgRoot
$env:VCPKG_DISABLE_METRICS = '1'
$manifest = Get-Content -LiteralPath (Join-Path $src 'vcpkg.json') -Raw | ConvertFrom-Json
if ($manifest.'builtin-baseline' -cne $vcpkgSha) { throw 'Pinned vcpkg baseline mismatch' }

$bundleFile = Join-Path $CacheRoot 'commonlibsse-ng-prebuilt-v16.5.0-all-msvc-cmake.zip'
$bundleUrl = 'https://github.com/alandtse/CommonLibSSE-NG/releases/download/v16.5.0/commonlibsse-ng-prebuilt-v16.5.0-all-msvc-cmake.zip'
if (-not (Test-Path $bundleFile)) {
    Invoke-WebRequest -UseBasicParsing -Uri $bundleUrl -OutFile $bundleFile -TimeoutSec 600
}
Assert-Hash $bundleFile $bundleSha
$bundleDir = Join-Path $CacheRoot 'commonlib-prebuilt-v16.5.0/commonlibsse-ng-prebuilt-v16.5.0-all-msvc-cmake'
if (-not (Test-Path (Join-Path $bundleDir 'lib/CommonLibSSE.lib'))) {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::ExtractToDirectory($bundleFile, (Join-Path $CacheRoot 'commonlib-prebuilt-v16.5.0'))
}
if (-not (Test-Path (Join-Path $bundleDir 'TOOLSET_VERSION.txt'))) {
    throw 'Pinned CommonLib prebuilt is incomplete'
}
Write-Output "BUNDLE_SHA256=$bundleSha"
Write-Output "BUNDLE_TOOLSET=$((Get-Content (Join-Path $bundleDir 'TOOLSET_VERSION.txt') -Raw).Trim())"

$binary = Join-Path $vcpkgRoot 'vcpkg.exe'
if (-not (Test-Path $binary)) { Copy-Item $vcpkgBinary $binary }
$installed = Join-Path $CacheRoot 'vcpkg-installed'
$triplet = 'x64-windows-static-md'
$vcpkgLog = Join-Path $CacheRoot 'vcpkg-install.log'
& $binary install --triplet $triplet --disable-metrics "--x-manifest-root=$src" "--x-install-root=$installed" | Tee-Object -FilePath $vcpkgLog | Select-Object -Last 25
Assert-Exit 'pinned vcpkg install'

$build = if ($BuildRoot) { $BuildRoot } else { Join-Path $CacheRoot 'build-msvc-repro' }
New-Item -ItemType Directory -Force -Path $build | Out-Null
$configLog = Join-Path $CacheRoot 'configure.log'
$buildLog = Join-Path $CacheRoot 'build.log'
# Windows PowerShell 5.1 maps native stderr to ErrorRecord: use exit codes,
# not Stop-on-stderr, to classify CMake's ordinary progress/status messages.
# CMake applies /pathmap to source, generated code and dependency roots.
$originalErrorAction = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
& $cmake -S $src -B $build -G Ninja '-DCMAKE_BUILD_TYPE=Release' "-DCMAKE_MAKE_PROGRAM=$ninja" `
    '-DCMAKE_CXX_FLAGS=/DWIN32 /D_WINDOWS /EHsc /Brepro /experimental:deterministic' `
    '-DCMAKE_SHARED_LINKER_FLAGS=/Brepro /INCREMENTAL:NO /DEBUG:NONE /PDBALTPATH:ModOpsQACoc.pdb' `
    '-DCMAKE_STATIC_LINKER_FLAGS=/Brepro' `
    "-DMODOPS_REPRO_ROOT=$CacheRoot" `
    "-DCMAKE_TOOLCHAIN_FILE=$vcpkgRoot/scripts/buildsystems/vcpkg.cmake" `
    '-DVCPKG_MANIFEST_INSTALL=OFF' `
    "-DVCPKG_INSTALLED_DIR=$installed" `
    "-DVCPKG_TARGET_TRIPLET=$triplet" `
    "-DRAPIDCSV_INCLUDE_DIRS=$installed/$triplet/include" `
    "-DMODOPS_COMMONLIB_SOURCE=$commonSrc" "-DCOMMONLIB_PREBUILT_DIR=$bundleDir" *> $configLog
$configureExit = $LASTEXITCODE
Get-Content $configLog -Tail 30
if ($configureExit -ne 0) { throw "CMake configure failed ($configureExit); see $configLog" }

& $cmake --build $build --config Release --parallel 8 *> $buildLog
$buildExit = $LASTEXITCODE
Get-Content $buildLog -Tail 40
if ($buildExit -ne 0) { throw "CMake build failed ($buildExit); see $buildLog" }

$dll = Join-Path $src 'dist/ModOpsQACoc.dll'
if (-not (Test-Path $dll)) { throw 'ModOpsQACoc.dll not produced' }
$hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $dll).Hash.ToLowerInvariant()
Write-Output "DLL=$dll"
Write-Output "DLL_SHA256=$hash"
Write-Output "BUILD_OK"
