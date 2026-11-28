# Windows PowerShell 5.1; verified cached dependencies only. No downloads.
param(
    # The cache tools/qa_coc/build.ps1 fills (same default).
    [string] $CacheRoot = (Join-Path $env:LOCALAPPDATA 'DragonBreak\qa_coc_deps'),
    [string] $BuildRoot = ''
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$source = Split-Path -Parent $MyInvocation.MyCommand.Path
$repo = (Resolve-Path (Join-Path $source '../..')).Path
$build = if ($BuildRoot) { $BuildRoot } else { Join-Path $repo '_b-first-run' }
$logPath = Join-Path $repo 'first-run-build.log'
function Assert-File([string]$p) {
    if (-not (Test-Path -LiteralPath $p -PathType Leaf)) { throw "Missing pinned file: $p" }
}
function Assert-Exit([string]$name) {
    if ($LASTEXITCODE -ne 0) { throw "$name failed: $LASTEXITCODE" }
}
function Assert-GitRevision([string]$dir,[string]$revision) {
    if (-not (Test-Path (Join-Path $dir '.git'))) { throw "Missing verified git repository: $dir" }
    $head = (& git -C $dir rev-parse HEAD).Trim()
    Assert-Exit 'git revision'
    if ($head -cne $revision) { throw "Pinned source drift at $dir : $head" }
}
$commonSrc = Join-Path $CacheRoot 'commonlib-src-v16.5.0'
$vcpkgRoot = Join-Path $CacheRoot 'vcpkg-ee12231'
$bundleDir = Join-Path $CacheRoot 'commonlib-prebuilt-v16.5.0/commonlibsse-ng-prebuilt-v16.5.0-all-msvc-cmake'
$installed = Join-Path $CacheRoot 'vcpkg-installed'
Assert-GitRevision $commonSrc '786b514953853a9a75bd8fe990d1e6b977d7809d'
Assert-GitRevision $vcpkgRoot 'ee12231b20c95013c6638d845d04c91559a1d1ff'
Assert-File (Join-Path $bundleDir 'lib/CommonLibSSE.lib')
$bundleZip = Join-Path $CacheRoot 'commonlibsse-ng-prebuilt-v16.5.0-all-msvc-cmake.zip'
Assert-File $bundleZip
$hash = (Get-FileHash -Algorithm SHA256 $bundleZip).Hash.ToLowerInvariant()
if ($hash -cne '8e3aedbd037fa0de9500676fb580544cd9bc7f7df1cad23e4506846c2f2426bb') {
    throw 'Pinned CommonLib bundle SHA256 mismatch'
}
$vswhere = 'C:/Program Files (x86)/Microsoft Visual Studio/Installer/vswhere.exe'
Assert-File $vswhere
$vs = (& $vswhere -version '[17.14,17.15)' -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath | Select-Object -First 1).Trim()
if (-not $vs) { throw 'Pinned MSVC missing' }
$cmake = Join-Path $vs 'Common7/IDE/CommonExtensions/Microsoft/CMake/CMake/bin/cmake.exe'
$ninja = Join-Path $vs 'Common7/IDE/CommonExtensions/Microsoft/CMake/Ninja/ninja.exe'
$vcvars = Join-Path $vs 'VC/Auxiliary/Build/vcvars64.bat'
foreach ($file in @($cmake, $ninja, $vcvars)) { Assert-File $file }
$lines = & "$env:ComSpec" /d /s /c "`"$vcvars`" 10.0.26100.0 -vcvars_ver=14.44.35207 >nul && set"
Assert-Exit 'MSVC environment'
foreach ($line in $lines) {
    if ($line -match '^([^=][^=]*)=(.*)$') {
        [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2], 'Process')
    }
}
$version = (Get-Item (Get-Command cl.exe -ErrorAction Stop).Source).VersionInfo.FileVersion
if ($version -cne '19.44.35228.0' -or $env:VCToolsVersion -cne '14.44.35207') {
    throw "Toolchain drift: $version"
}
$env:VCPKG_ROOT = $vcpkgRoot
$env:VCPKG_DISABLE_METRICS = '1'
New-Item -ItemType Directory -Force -Path $build | Out-Null
$ErrorActionPreference = 'Continue'
& $cmake -S $source -B $build -G Ninja '-DCMAKE_BUILD_TYPE=Release' "-DCMAKE_MAKE_PROGRAM=$ninja" `
    '-DCMAKE_CXX_FLAGS=/DWIN32 /D_WINDOWS /EHsc /Brepro /experimental:deterministic' `
    '-DCMAKE_SHARED_LINKER_FLAGS=/Brepro /INCREMENTAL:NO /DEBUG:NONE /PDBALTPATH:ModOpsFirstRun.pdb' `
    '-DCMAKE_STATIC_LINKER_FLAGS=/Brepro' `
    "-DMODOPS_REPRO_ROOT=$CacheRoot" `
    "-DCMAKE_TOOLCHAIN_FILE=$vcpkgRoot/scripts/buildsystems/vcpkg.cmake" `
    '-DVCPKG_MANIFEST_INSTALL=OFF' `
    "-DVCPKG_INSTALLED_DIR=$installed" `
    '-DVCPKG_TARGET_TRIPLET=x64-windows-static-md' `
    "-DRAPIDCSV_INCLUDE_DIRS=$installed/x64-windows-static-md/include" `
    "-DMODOPS_COMMONLIB_SOURCE=$commonSrc" "-DCOMMONLIB_PREBUILT_DIR=$bundleDir" *>&1 | Out-File -FilePath $logPath -Encoding utf8
Assert-Exit 'CMake configure'
& $cmake --build $build --config Release --parallel 8 *>&1 | Out-File -FilePath $logPath -Append -Encoding utf8
Assert-Exit 'CMake build'
$dll = Join-Path $source 'dist/ModOpsFirstRun.dll'
Assert-File $dll
Write-Output "BUILT_DLL_SHA256=$((Get-FileHash -Algorithm SHA256 $dll).Hash.ToLowerInvariant())"
Write-Output "BUILD_OK"
