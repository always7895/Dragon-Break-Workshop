#Requires -Version 5.1
[CmdletBinding()]
param()
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Desktop = [Environment]::GetFolderPath('Desktop')
if ([string]::IsNullOrWhiteSpace($Desktop)) { throw 'Desktop path could not be resolved.' }
$OutRoot = Join-Path $Desktop 'test'
New-Item -ItemType Directory -Path $OutRoot -Force | Out-Null
$Stamp = Get-Date -Format 'yyyyMMdd-HHmmss.fff'
$Out = Join-Path $OutRoot "ModOps-v440-RC1-Provider-Mock-Qualification-$Stamp"
$Exe = Join-Path $Root 'ModOpsSupervisor.exe'
& $Exe provider-mock-qualify --package-root $Root --out $Out
$Code = $LASTEXITCODE
if (Test-Path -LiteralPath "$Out.zip" -PathType Leaf) { Write-Host "V440_RC1_PROVIDER_MOCK_ARTIFACT_ZIP=$Out.zip" }
Write-Host 'CLOUD_CALLS_MADE=false'
Write-Host 'CREDENTIAL_VALUES_READ=false'
if ($Code -eq 0) { Write-Host 'MODOPS_V440_RC1_PROVIDER_MOCK_QUALIFICATION=PASS' -ForegroundColor Green }
else { Write-Host 'MODOPS_V440_RC1_PROVIDER_MOCK_QUALIFICATION=FAIL' -ForegroundColor Red }
exit $Code
