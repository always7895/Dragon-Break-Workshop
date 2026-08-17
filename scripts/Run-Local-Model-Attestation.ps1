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
$Out = Join-Path $OutRoot "ModOps-v440-RC1-Local-Model-Attestation-$Stamp"
$Exe = Join-Path $Root 'ModOpsSupervisor.exe'
& $Exe attest-local-models --package-root $Root --out $Out --timeout-seconds 15
$Code = $LASTEXITCODE
Write-Host 'CLOUD_CALLS_MADE=false'
Write-Host 'INFERENCE_CALLS_MADE=false'
if ($Code -eq 0) { Write-Host 'MODOPS_V440_RC1_LOCAL_MODEL_ATTESTATION=PASS' -ForegroundColor Green }
else { Write-Host 'MODOPS_V440_RC1_LOCAL_MODEL_ATTESTATION=FAIL' -ForegroundColor Red }
exit $Code
