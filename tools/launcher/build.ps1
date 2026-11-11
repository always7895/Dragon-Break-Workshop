# PowerShell 5.1, UTF-8 BOM, LF; offline C# 5 WinForms build, no NuGet.
param(
    [string]$OutputFile = "",
    [switch]$NoManifest,
    [switch]$IfStale
)
$ErrorActionPreference = "Stop"
$compiler = "C:/Windows/Microsoft.NET/Framework64/v4.0.30319/csc.exe"
if (-not (Test-Path -LiteralPath $compiler)) { throw "Required .NET C# compiler is missing: $compiler" }
$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot "../.."))
$inputs = @("Program.cs", "UI.cs", "Runtime.cs", "Icon.cs", "AddMods.cs", "Service.cs", "ServiceUI.cs") |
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
if ($IfStale -and (Test-Path -LiteralPath $OutputFile) -and (Test-Path -LiteralPath $icon)) {
    $latest = (Get-Item -LiteralPath $OutputFile).LastWriteTimeUtc
    $sources = @($inputs) + @($manifest, $artwork, $MyInvocation.MyCommand.Path)
    $stale = @($sources | Where-Object {
        (Get-Item -LiteralPath $_).LastWriteTimeUtc -gt $latest
    }).Count -gt 0
    if (-not $stale) { Write-Output "UP_TO_DATE: $OutputFile"; exit 0 }
}
$targetDir = [IO.Path]::GetDirectoryName($OutputFile)
if (-not (Test-Path -LiteralPath $targetDir)) {
    New-Item -ItemType Directory -Path $targetDir -Force | Out-Null
}
if (-not (Test-Path -LiteralPath $bin)) {
    New-Item -ItemType Directory -Path $bin -Force | Out-Null
}
$refs = @("/reference:System.Windows.Forms.dll", "/reference:System.Drawing.dll",
          "/reference:System.Web.Extensions.dll", "/reference:System.Core.dll",
          "/reference:System.Management.dll", "/reference:System.Xml.dll")
# First pass never elevates and never starts go; it only draws a local multi-size ICO.
$helper = Join-Path $bin "dragonbreak-icon-helper.exe"
$helperArgs = @("/nologo", "/target:winexe", "/optimize+",
                "/nowin32manifest", "/out:$helper") + $refs + @($resource) + $inputs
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
$arguments += $inputs
& $compiler @arguments
if ($LASTEXITCODE -ne 0) { throw "C# compiler failed with exit code $LASTEXITCODE" }
if (-not (Test-Path -LiteralPath $OutputFile)) { throw "No DragonBreak.exe output" }
Write-Output ("BUILT: {0} ({1} bytes, icon: {2} bytes, manifest: {3})" -f
    $OutputFile, (Get-Item -LiteralPath $OutputFile).Length,
    (Get-Item -LiteralPath $icon).Length, (-not $NoManifest))
