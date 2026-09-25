# Builds tools\ModelPicker\bin\SkyrimModOpsModelPicker.exe with the C# compiler that ships with Windows (.NET Framework 4.x).
param([string]$OutDir = (Join-Path $PSScriptRoot 'bin'))
$ErrorActionPreference = 'Stop'
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $csc)) { throw "csc.exe not found at $csc (.NET Framework 4.x is part of Windows 10/11)" }
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$exe = Join-Path $OutDir 'SkyrimModOpsModelPicker.exe'
$refs = 'System.dll', 'System.Drawing.dll', 'System.Windows.Forms.dll', 'System.Web.Extensions.dll', 'System.Security.dll'
$args = @('/nologo', '/target:winexe', '/optimize+', '/codepage:65001', "/out:$exe") + ($refs | ForEach-Object { "/reference:$_" }) + @((Join-Path $PSScriptRoot 'ModelPicker.cs'))
& $csc @args
if ($LASTEXITCODE -ne 0) { throw "csc failed with exit $LASTEXITCODE" }
Get-Item -LiteralPath $exe | Select-Object FullName, Length
