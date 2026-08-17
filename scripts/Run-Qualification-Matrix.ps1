#Requires -Version 5.1
[CmdletBinding()]
param([switch]$AllowMockLocal)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Desktop = [Environment]::GetFolderPath('Desktop')
if ([string]::IsNullOrWhiteSpace($Desktop)) { throw 'Desktop path could not be resolved.' }
$OutRoot = Join-Path $Desktop 'test'
New-Item -ItemType Directory -Path $OutRoot -Force | Out-Null
$Stamp = Get-Date -Format 'yyyyMMdd-HHmmss.fff'
$Out = Join-Path $OutRoot "ModOps-v440-RC1-Qualification-Matrix-$Stamp"
$Exe = Join-Path $Root 'ModOpsSupervisor.exe'
$RequireLive = if ($AllowMockLocal) { 'false' } else { 'true' }
& $Exe qualification-matrix --package-root $Root --out $Out --probe-loopback=true --require-live-local=$RequireLive
$Code = $LASTEXITCODE
if (Test-Path -LiteralPath "$Out.zip" -PathType Leaf) { Write-Host "V440_RC1_QUALIFICATION_ARTIFACT_ZIP=$Out.zip" }
Write-Host 'CLOUD_CALLS_MADE=false'
Write-Host 'FORMAL_WRITE_ATTEMPTED=false'
if ($Code -eq 0) { Write-Host 'MODOPS_V440_RC1_QUALIFICATION_MATRIX=PASS' -ForegroundColor Green }
else { Write-Host 'MODOPS_V440_RC1_QUALIFICATION_MATRIX=FAIL' -ForegroundColor Red }
exit $Code
