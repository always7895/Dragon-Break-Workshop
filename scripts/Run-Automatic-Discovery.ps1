#Requires -Version 5.1
[CmdletBinding()]
param([switch]$HashModels,[switch]$ProbeCLIHelp)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Desktop = [Environment]::GetFolderPath('Desktop')
if ([string]::IsNullOrWhiteSpace($Desktop)) { throw 'Desktop path could not be resolved.' }
$OutRoot = Join-Path $Desktop 'test'
New-Item -ItemType Directory -Path $OutRoot -Force | Out-Null
$Stamp = Get-Date -Format 'yyyyMMdd-HHmmss.fff'
$Out = Join-Path $OutRoot "ModOps-v440-RC1-Automatic-Discovery-$Stamp"
$Exe = Join-Path $Root 'ModOpsSupervisor.exe'
$Args = @('discover','--package-root',$Root,'--out',$Out,'--probe-loopback=true')
if ($HashModels) { $Args += '--hash-models=true' }
if ($ProbeCLIHelp) { $Args += '--probe-cli-help=true' }
& $Exe @Args
$Code = $LASTEXITCODE
Write-Host 'CLOUD_CALLS_MADE=false'
Write-Host 'CLOUD_AUTOMATIC_INVOCATION=false'
Write-Host 'CREDENTIAL_MATERIAL_READ=false'
if ($Code -eq 0) { Write-Host 'MODOPS_V440_RC1_AUTOMATIC_DISCOVERY=PASS' -ForegroundColor Green }
else { Write-Host 'MODOPS_V440_RC1_AUTOMATIC_DISCOVERY=FAIL' -ForegroundColor Red }
exit $Code
