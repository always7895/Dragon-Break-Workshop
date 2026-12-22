# PowerShell 5.1, UTF-8 BOM, LF; offline C# 5 WinForms build, no NuGet.
param(
    [string]$OutputFile = "",
    [switch]$NoManifest,
    [switch]$IfStale,
    [string]$CommitSha = ""
)
$ErrorActionPreference = "Stop"
$compiler = "C:/Windows/Microsoft.NET/Framework64/v4.0.30319/csc.exe"
if (-not (Test-Path -LiteralPath $compiler)) { throw "Required .NET C# compiler is missing: $compiler" }
$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot "../.."))
$inputs = @("Program.cs", "UI.cs", "Runtime.cs", "Icon.cs", "Theme.cs", "Controls.cs", "AddMods.cs", "Service.cs", "ServiceUI.cs", "Bootstrap.cs", "ModelsUI.cs") |
    ForEach-Object { Join-Path $PSScriptRoot $_ }
$manifest = Join-Path $PSScriptRoot "app.manifest"
$artwork = Join-Path $PSScriptRoot "dragonbreak.png"
if (-not (Test-Path -LiteralPath $artwork)) { throw "Approved embedded dragon PNG missing" }
$resource = "/resource:$artwork,DragonBreakMascot"
$defaultOutput = -not $OutputFile
if ($defaultOutput) { $OutputFile = Join-Path $repo "DragonBreak.exe" }
$OutputFile = [IO.Path]::GetFullPath($OutputFile)
$targetDir = [IO.Path]::GetDirectoryName($OutputFile)
# Test/explicit builds are self-contained, including their generated ICO.
$bin = if ($defaultOutput) { Join-Path $PSScriptRoot "bin" } else { Join-Path $targetDir "bin" }
$icon = Join-Path $bin "dragonbreak.ico"
# Releases provide -CommitSha; explicit parameter/environment SHAs must be valid.
# An unpacked source tree or a reduced-PATH test runner can build without Git.
if (-not $CommitSha) { $CommitSha = $env:DRAGONBREAK_COMMIT_SHA }
if ($CommitSha) {
    $CommitSha = $CommitSha.Trim().ToLowerInvariant()
    if ($CommitSha -cnotmatch '^[0-9a-f]{40}$') { throw "CommitSha must be a 40-hex commit SHA." }
} else {
    $CommitSha = "unknown"
    if ((Test-Path -LiteralPath (Join-Path $repo ".git")) -and
        (Get-Command git -ErrorAction SilentlyContinue)) {
        try {
            $gitSha = & git -C $repo rev-parse HEAD 2>$null
            if ($LASTEXITCODE -eq 0 -and @($gitSha).Count -eq 1) {
                $candidate = ([string]$gitSha).Trim().ToLowerInvariant()
                if ($candidate -cmatch '^[0-9a-f]{40}$') { $CommitSha = $candidate }
            }
        } catch { } # Git missing, inaccessible, or failed: this is a dev build.
    }
    if ($CommitSha -eq "unknown") {
        Write-Warning "Build commit SHA unknown (Git unavailable or HEAD unreadable); releases must pass -CommitSha."
    }
}
if (-not (Test-Path -LiteralPath $targetDir)) {
    New-Item -ItemType Directory -Path $targetDir -Force | Out-Null
}
if (-not (Test-Path -LiteralPath $bin)) {
    New-Item -ItemType Directory -Path $bin -Force | Out-Null
}
# Generated outside source control; this is compiled into both build passes.
$buildCommit = Join-Path $bin "BuildCommit.g.cs"
$buildSource = '[assembly: System.Reflection.AssemblyInformationalVersion("' + $CommitSha + '")]' + "`n" +
    'namespace DragonBreak { internal static class BuildInfo { internal const string CommitSha = "' +
    $CommitSha + '"; internal static string DisplayName { get { return "Dragon Break Workshop " + (CommitSha.Length == 40 ? CommitSha.Substring(0, 8) : CommitSha); } } } }' + "`n"
if (-not (Test-Path -LiteralPath $buildCommit) -or
    [IO.File]::ReadAllText($buildCommit) -cne $buildSource) {
    [IO.File]::WriteAllText($buildCommit, $buildSource, (New-Object System.Text.UTF8Encoding($false)))
}
if ($IfStale -and (Test-Path -LiteralPath $OutputFile) -and (Test-Path -LiteralPath $icon)) {
    $latest = (Get-Item -LiteralPath $OutputFile).LastWriteTimeUtc
    $sources = @($inputs) + @($manifest, $artwork, $MyInvocation.MyCommand.Path, $buildCommit)
    $stale = @($sources | Where-Object {
        (Get-Item -LiteralPath $_).LastWriteTimeUtc -gt $latest
    }).Count -gt 0
    if (-not $stale) { Write-Output "UP_TO_DATE: $OutputFile"; exit 0 }
}
$refs = @("/reference:System.Windows.Forms.dll", "/reference:System.Drawing.dll",
          "/reference:System.IO.Compression.dll", "/reference:System.IO.Compression.FileSystem.dll",
          "/reference:System.Web.Extensions.dll", "/reference:System.Core.dll",
          "/reference:System.Management.dll", "/reference:System.Xml.dll")
# First pass never elevates and never starts go; it only draws a local multi-size ICO.
$helper = Join-Path $bin "dragonbreak-icon-helper.exe"
$helperArgs = @("/nologo", "/target:winexe", "/optimize+",
                "/nowin32manifest", "/out:$helper") + $refs + @($resource) + $inputs + @($buildCommit)
& $compiler @helperArgs
if ($LASTEXITCODE -ne 0) { throw "Icon helper compilation failed: $LASTEXITCODE" }
try {
    $arguments = '--write-icon "' + $icon + '"'
    $process = Start-Process -FilePath $helper -ArgumentList $arguments -PassThru -Wait -NoNewWindow
    if ($process.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $icon)) {
        throw "Dragon mascot icon generation failed: $($process.ExitCode)"
    }
    $bytes = [IO.File]::ReadAllBytes($icon)
    if ($bytes.Length -lt 200 -or $bytes[0] -ne 0 -or $bytes[2] -ne 1 -or
        $bytes[4] -ne 6) { throw "Invalid six-size generated icon" }
}
finally {
    if (Test-Path -LiteralPath $helper) { Remove-Item -LiteralPath $helper -Force }
}
$arguments = @("/nologo", "/target:winexe", "/optimize+", "/platform:anycpu",
               "/out:$OutputFile", "/win32icon:$icon") + $refs + @($resource)
if ($NoManifest) { $arguments += "/nowin32manifest" }
else { $arguments += "/win32manifest:$manifest" }
$arguments += $inputs + @($buildCommit)
# Windows cannot overwrite a running exe (the auto-verify service) but can rename it.
$stalePattern = '^' + [regex]::Escape([IO.Path]::GetFileName($OutputFile)) + '(\.\d{17})?\.old$'
$removeOld = {
    Get-ChildItem -LiteralPath $targetDir -File | Where-Object { $_.Name -match $stalePattern } |
        Remove-Item -Force -ErrorAction SilentlyContinue # still running: a later build removes it
}
& $removeOld
$old = $null
if (Test-Path -LiteralPath $OutputFile) {
    $old = "$OutputFile.old"
    if (Test-Path -LiteralPath $old) { $old = "$OutputFile.$(Get-Date -Format 'yyyyMMddHHmmssfff').old" }
    Move-Item -LiteralPath $OutputFile -Destination $old
}
$built = $false
try {
    & $compiler @arguments
    if ($LASTEXITCODE -ne 0) { throw "C# compiler failed with exit code $LASTEXITCODE" }
    if (-not (Test-Path -LiteralPath $OutputFile)) { throw "No DragonBreak.exe output" }
    $built = $true
}
finally {
    if (-not $built -and $old) { Move-Item -LiteralPath $old -Destination $OutputFile -Force }
}
& $removeOld
Write-Output ("BUILT: {0} ({1} bytes, icon: {2} bytes, manifest: {3})" -f
    $OutputFile, (Get-Item -LiteralPath $OutputFile).Length,
    (Get-Item -LiteralPath $icon).Length, (-not $NoManifest))
