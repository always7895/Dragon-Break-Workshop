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
$Out = Join-Path $OutRoot "ModOps-v440-RC1-Supervisor-Self-Validation-$Stamp"
$Zip = "$Out.zip"
$Exe = Join-Path $Root 'ModOpsSupervisor.exe'
$Plan = Join-Path $Root 'examples\supervisor-self-validation-plan.json'
$Policy = Join-Path $Root 'config\supervisor-policy.json'
& $Exe run --plan $Plan --package-root $Root --policy $Policy --out $Out
$Code = $LASTEXITCODE
if (Test-Path -LiteralPath $Zip -PathType Leaf) { Write-Host "SUPERVISOR_ARTIFACT_ZIP=$Zip" }
elseif ($Code -eq 0) { throw "Supervisor returned PASS but did not publish its deterministic artifact ZIP: $Zip" }
Write-Host 'CLOUD_AUTOMATIC_INVOCATION=false'
Write-Host 'FORMAL_WRITE_ATTEMPTED=false'
if ($Code -eq 0) { Write-Host 'MODOPS_V440_RC1_SUPERVISOR_PIPELINE=PASS' -ForegroundColor Green }
elseif ($Code -eq 10) { Write-Host 'MODOPS_V440_RC1_SUPERVISOR_PIPELINE=FAIL_PENDING_EXCEPTION_ARBITRATION' -ForegroundColor Yellow }
else { Write-Host 'MODOPS_V440_RC1_SUPERVISOR_PIPELINE=FAIL' -ForegroundColor Red }
exit $Code
