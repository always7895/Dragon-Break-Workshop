#Requires -Version 5.1
[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$Plan)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Exe = Join-Path $Root 'ModOpsSupervisor.exe'
& $Exe plan-validate --plan $Plan --package-root $Root --policy (Join-Path $Root 'config\supervisor-policy.json')
exit $LASTEXITCODE
