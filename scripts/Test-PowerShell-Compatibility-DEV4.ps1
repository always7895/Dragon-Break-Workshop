#Requires -Version 5.1
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Write-Host '=== Skyrim ModOps TW v4.5.0 RC12 DEV4 PowerShell 5.1 Self-Test ===' -ForegroundColor Cyan

$policy = Get-Content -LiteralPath (Join-Path $Root 'config\supervisor-policy.json') -Raw -Encoding UTF8 | ConvertFrom-Json
if ($policy.version -ne '0.2.0-preview.4.5.0.rc.12.dev.4' -or $policy.schema_version -ne 'modops.supervisor-policy.v4' -or -not $policy.pipeline_not_autorun -or -not $policy.live_write_prohibited -or -not $policy.no_ai_mode_required -or $policy.codex_automatic_invocation -or $policy.cloud_automatic_invocation -or $policy.local_automatic_invocation -or -not $policy.local_explicit_invocation_allowed) {
    throw 'DEV4 supervisor policy identity/boundary mismatch.'
}

$legacyPath = Join-Path $PSScriptRoot 'Test-PowerShell-Compatibility.ps1'
$legacy = Get-Content -LiteralPath $legacyPath -Raw -Encoding UTF8
if (-not $legacy.Contains("0.2.0-preview.4.5.0.rc.12.dev.3")) { throw 'DEV3 compatibility baseline literal missing.' }
$legacy = $legacy.Replace('0.2.0-preview.4.5.0.rc.12.dev.3', '0.2.0-preview.4.5.0.rc.12.dev.4')
$legacy = $legacy.Replace('RC12 DEV3 PowerShell 5.1 Self-Test', 'RC12 DEV4 PowerShell 5.1 Self-Test')
$legacy = $legacy.Replace('Test-PowerShell-Compatibility.ps1', 'Test-PowerShell-Compatibility-DEV4.ps1')
$legacy = $legacy.Replace('$Root = Split-Path -Parent $PSScriptRoot', '$Root = $env:MODOPS_DEV4_COMPAT_ROOT')

$priorRoot = $env:MODOPS_DEV4_COMPAT_ROOT
try {
    $env:MODOPS_DEV4_COMPAT_ROOT = $Root
    $block = [ScriptBlock]::Create($legacy)
    & $block
}
finally {
    $env:MODOPS_DEV4_COMPAT_ROOT = $priorRoot
}

$dev4Contracts = @{
    'Run-v450-RC12-DEV4-Authorization-Gate-Preflight.cmd' = @(
        'v450-production-formal-profile-write-authorization-gate-preflight',
        '--recognize-source-seal',
        'MODOPS_V450_RC12_DEV4_PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZATION_GATE_PREFLIGHT=PASS_READY_FOR_HUMAN_AUTHORIZATION_ARTIFACT'
    )
    'Start-Here-v450-RC12-DEV4.cmd' = @(
        'Run-v450-RC12-DEV4-Authorization-Gate-Preflight.cmd',
        'V450_RC12_DEV4_GATE_STATUS=READY_FOR_HUMAN_AUTHORIZATION_ARTIFACT',
        'EVENT62_SOURCE_ACCEPTANCE_LOCK_VERIFIED=true',
        'V450_RC11_1_EVENT62_ACCEPTANCE_SEALED=true',
        'HUMAN_AUTHORIZATION_ARTIFACT_ACCEPTED=false',
        'PRODUCTION_COMMIT_COMMAND_AVAILABLE=false',
        'PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false',
        'MOD_ACTIVATION=false',
        'PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false',
        'LOOT_CANDIDATE_SORT_AUTHORIZED=false',
        'LOAD_ORDER_APPLY_AUTHORIZED=false',
        'CLOUD_AUTOMATIC_INVOCATION=false'
    )
}
foreach ($name in $dev4Contracts.Keys) {
    $path = Join-Path $Root $name
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "DEV4 launcher missing: $name" }
    $cmd = Get-Content -LiteralPath $path -Raw -Encoding ASCII
    foreach ($marker in $dev4Contracts[$name]) {
        if (-not $cmd.Contains($marker)) { throw "$name marker missing: $marker" }
    }
    if (-not $cmd.Contains('%~dp0.') -or -not $cmd.Contains('set "RC=%ERRORLEVEL%"')) {
        throw "$name root/errorlevel contract missing"
    }
}

Write-Host 'RC12 DEV4 PowerShell 5.1 compatibility: PASS' -ForegroundColor Green
