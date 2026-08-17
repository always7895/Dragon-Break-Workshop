#Requires -Version 5.1
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$PackageRoot,

    [string]$OutputDirectory = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Get-FullPath([string]$Path) {
    return [IO.Path]::GetFullPath($Path).TrimEnd([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar)
}

function Assert-OutsidePackage([string]$Package, [string]$Output) {
    $root = (Get-FullPath $Package).ToLowerInvariant()
    $out = (Get-FullPath $Output).ToLowerInvariant()
    if ($out -eq $root -or $out.StartsWith($root + [IO.Path]::DirectorySeparatorChar)) {
        throw 'Event 62 evidence output must be outside the RC11.1 package root.'
    }
}

function Invoke-Supervisor([string[]]$Arguments, [string]$RequiredMarker) {
    $lines = @(& $script:Supervisor @Arguments 2>&1 | ForEach-Object { $_.ToString() })
    $exitCode = $LASTEXITCODE
    $text = ($lines -join "`n")
    if ($exitCode -ne 0) {
        throw "Supervisor command failed exit=$exitCode args=$($Arguments -join ' ')`n$text"
    }
    if (-not $text.Contains($RequiredMarker)) {
        throw "Supervisor command missing marker '$RequiredMarker': $($Arguments -join ' ')"
    }
    return $text
}

function Write-Utf8NoBomJson([string]$Path, [object]$Value) {
    $json = $Value | ConvertTo-Json -Depth 12
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [IO.File]::WriteAllText($Path, $json + "`n", $utf8)
}

$PackageRoot = Get-FullPath $PackageRoot
if (-not (Test-Path -LiteralPath $PackageRoot -PathType Container)) {
    throw "RC11.1 package root not found: $PackageRoot"
}
$script:Supervisor = Join-Path $PackageRoot 'ModOpsSupervisor.exe'
if (-not (Test-Path -LiteralPath $script:Supervisor -PathType Leaf)) {
    throw "RC11.1 supervisor executable missing: $script:Supervisor"
}

if ([string]::IsNullOrWhiteSpace($OutputDirectory)) {
    $stamp = [DateTime]::UtcNow.ToString('yyyyMMdd-HHmmss')
    $OutputDirectory = Join-Path (Get-Location).Path "ModOps-v450-RC11.1-Event62-$stamp"
}
$OutputDirectory = Get-FullPath $OutputDirectory
Assert-OutsidePackage $PackageRoot $OutputDirectory
New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null

$work = Join-Path $OutputDirectory 'work'
if (Test-Path -LiteralPath $work) { Remove-Item -LiteralPath $work -Recurse -Force }
New-Item -ItemType Directory -Path $work -Force | Out-Null

$version = (& $script:Supervisor version 2>&1 | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $version -ne '0.2.0-preview.4.5.0.rc.11.1') {
    throw "RC11.1 version identity mismatch: $version"
}

Write-Host '=== Event 62 / RC11.1 Windows acceptance evidence ===' -ForegroundColor Cyan
Write-Host "PACKAGE_ROOT=$PackageRoot"
Write-Host "OUTPUT_DIRECTORY=$OutputDirectory"
Write-Host 'MODE=EVIDENCE_BOUND_READ_ONLY_NO_REEXECUTION'

[void](Invoke-Supervisor @('package-verify', '--root', $PackageRoot) 'PACKAGE_VERIFY=PASS')
$packageVerificationPassed = $true

$compat = Join-Path $PackageRoot 'scripts\Test-PowerShell-Compatibility.ps1'
if (-not (Test-Path -LiteralPath $compat -PathType Leaf)) { throw 'PowerShell compatibility script missing.' }
$compatLines = @(& $compat *>&1 | ForEach-Object { $_.ToString() })
$compatText = ($compatLines -join "`n")
if (-not $compatText.Contains('POWERSHELL_COMPATIBILITY_SELFTEST=PASS')) {
    throw "RC11.1 PowerShell compatibility failed.`n$compatText"
}
$powerShellCompatibilityPassed = $true

[void](Invoke-Supervisor @('v450-rc11-static-failure-regression-verify', '--root', $PackageRoot) 'V450_RC11_STATIC_FAILURE_REGRESSION=PASS')
$rc11StaticFailureRegressionPassed = $true

[void](Invoke-Supervisor @('v450-rc10-windows-parent-verify', '--root', $PackageRoot) 'V450_RC10_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS')
$rc10WindowsParentVerifyPassed = $true

[void](Invoke-Supervisor @('v450-formal-profile-activation-commit-path-qualify', '--package-root', $PackageRoot, '--out', $work) 'MODOPS_V450_RC11_1_FORMAL_PROFILE_ACTIVATION_COMMIT_PATH_QUALIFICATION=PASS')
$qualificationPath = Join-Path $work 'formal-profile-activation-commit-path-qualification.json'
if (-not (Test-Path -LiteralPath $qualificationPath -PathType Leaf)) {
    throw 'RC11.1 qualification artifact missing.'
}
$commitPathQualificationPassed = $true

$qualification = Get-Content -LiteralPath $qualificationPath -Raw -Encoding UTF8 | ConvertFrom-Json
if ($qualification.schema_version -ne 'modops.v450-formal-activation-commit-path-qualification.v1' -or
    $qualification.version -ne '0.2.0-preview.4.5.0.rc.11.1' -or
    -not $qualification.passed -or
    $qualification.phase -ne 'FORMAL_PROFILE_ACTIVATION_COMMIT_PATH_QUALIFICATION' -or
    $qualification.parent_event -ne 61 -or
    $qualification.parent_candidate -ne '0.2.0-preview.4.5.0.rc.10' -or
    $qualification.parent_evidence_sha256 -ne '568C1F8469D4339C2C65E4B4B6598A5D31395643AC312BA11022CCE17950DBF1' -or
    $qualification.parent_scenario_count -ne 8 -or $qualification.parent_scenarios_passed -ne 8 -or $qualification.parent_recovery_used_scenarios -ne 2 -or
    $qualification.commit_path_qualification_mode -ne 'EVIDENCE_BOUND_READ_ONLY_NO_REEXECUTION' -or
    -not $qualification.protected_targets_unchanged -or
    $qualification.commit_execution_attempted -or $qualification.commit_execution_authorized -or
    $qualification.formal_profile_write_attempted -or $qualification.mod_activation_attempted -or
    $qualification.rc10_rerun_attempted -or $qualification.recovery_rerun_attempted -or
    $qualification.synthetic_candidate_rerun_attempted -or $qualification.modlist_rerun_attempted -or
    $qualification.production_formal_profile_write_authorized -or $qualification.production_mod_activation_authorized -or
    $qualification.loot_candidate_sort_authorized -or $qualification.load_order_apply_authorized -or $qualification.cloud_calls_authorized) {
    throw 'RC11.1 qualification artifact boundary/identity mismatch.'
}

$qHash = (Get-FileHash -LiteralPath $qualificationPath -Algorithm SHA256).Hash.ToUpperInvariant()
$acceptancePath = Join-Path $work 'event62-windows-acceptance.json'
$acceptance = [ordered]@{
    schema_version = 'modops.v450-rc11.1-event62-windows-acceptance.v1'
    candidate = '0.2.0-preview.4.5.0.rc.11.1'
    event = 62
    acceptance = 'PASS'
    phase = 'FORMAL_PROFILE_ACTIVATION_COMMIT_PATH_QUALIFICATION'
    qualification_report_member = 'formal-profile-activation-commit-path-qualification.json'
    qualification_report_sha256 = $qHash
    package_verification_passed = $packageVerificationPassed
    powershell_compatibility_passed = $powerShellCompatibilityPassed
    rc11_static_failure_regression_passed = $rc11StaticFailureRegressionPassed
    rc10_windows_parent_verify_passed = $rc10WindowsParentVerifyPassed
    commit_path_qualification_passed = $commitPathQualificationPassed
    commit_path_qualification_mode = 'EVIDENCE_BOUND_READ_ONLY_NO_REEXECUTION'
    parent_event = 61
    parent_candidate = '0.2.0-preview.4.5.0.rc.10'
    parent_evidence_sha256 = '568C1F8469D4339C2C65E4B4B6598A5D31395643AC312BA11022CCE17950DBF1'
    protected_targets_unchanged = $true
    rc10_rerun_attempted = $false
    recovery_rerun_attempted = $false
    synthetic_candidate_rerun_attempted = $false
    modlist_rerun_attempted = $false
    production_formal_profile_write_authorized = $false
    production_mod_activation_authorized = $false
    loot_candidate_sort_authorized = $false
    load_order_apply_authorized = $false
    cloud_calls_authorized = $false
    generated_at = [DateTime]::UtcNow.ToString('o')
    test_executor_state = 'WAITING_FOR_V450_POST_RC11_HUMAN_AUTHORIZATION_DECISION'
}
Write-Utf8NoBomJson $acceptancePath $acceptance

$acceptanceHash = (Get-FileHash -LiteralPath $acceptancePath -Algorithm SHA256).Hash.ToUpperInvariant()
$qSize = (Get-Item -LiteralPath $qualificationPath).Length
$aSize = (Get-Item -LiteralPath $acceptancePath).Length
$manifestPath = Join-Path $work 'ARTIFACT-MANIFEST.json'
$manifest = [ordered]@{
    schema_version = 'modops.event62-artifact-manifest.v1'
    files = @(
        [ordered]@{ path = 'formal-profile-activation-commit-path-qualification.json'; size_bytes = $qSize; sha256 = $qHash },
        [ordered]@{ path = 'event62-windows-acceptance.json'; size_bytes = $aSize; sha256 = $acceptanceHash }
    )
}
Write-Utf8NoBomJson $manifestPath $manifest

$bundlePath = Join-Path $OutputDirectory 'ModOps-v450-RC11.1-Windows-Acceptance-Event62.zip'
if (Test-Path -LiteralPath $bundlePath) { Remove-Item -LiteralPath $bundlePath -Force }
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [IO.Compression.ZipFile]::Open($bundlePath, [IO.Compression.ZipArchiveMode]::Create)
try {
    [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $manifestPath, 'ARTIFACT-MANIFEST.json', [IO.Compression.CompressionLevel]::Optimal)
    [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $qualificationPath, 'formal-profile-activation-commit-path-qualification.json', [IO.Compression.CompressionLevel]::Optimal)
    [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $acceptancePath, 'event62-windows-acceptance.json', [IO.Compression.CompressionLevel]::Optimal)
}
finally {
    $zip.Dispose()
}

$readZip = [IO.Compression.ZipFile]::OpenRead($bundlePath)
try {
    $names = @($readZip.Entries | ForEach-Object { $_.FullName } | Sort-Object)
    $expectedNames = @('ARTIFACT-MANIFEST.json', 'event62-windows-acceptance.json', 'formal-profile-activation-commit-path-qualification.json')
    $differences = @(Compare-Object -ReferenceObject $expectedNames -DifferenceObject $names)
    if ($names.Count -ne 3 -or $differences.Count -ne 0) {
        throw "Event 62 ZIP member-set mismatch: $($names -join ', ')"
    }
}
finally {
    $readZip.Dispose()
}

# Re-verify the exact RC11.1 package after all qualification activity. This catches
# accidental package mutation or an added/removed/unmanifested file.
[void](Invoke-Supervisor @('package-verify', '--root', $PackageRoot) 'PACKAGE_VERIFY=PASS')

$bundle = Get-Item -LiteralPath $bundlePath
$bundleHash = (Get-FileHash -LiteralPath $bundlePath -Algorithm SHA256).Hash.ToUpperInvariant()
$summary = @(
    'EVENT62_WINDOWS_ACCEPTANCE_EVIDENCE=PASS',
    'CANDIDATE=0.2.0-preview.4.5.0.rc.11.1',
    'EVENT=62',
    'QUALIFICATION_MODE=EVIDENCE_BOUND_READ_ONLY_NO_REEXECUTION',
    "EVIDENCE_PATH=$bundlePath",
    "EVIDENCE_SIZE_BYTES=$($bundle.Length)",
    "EVIDENCE_SHA256=$bundleHash",
    "QUALIFICATION_REPORT_SHA256=$qHash",
    'V450_RC11_1_EVENT62_ACCEPTANCE_SEALED=false',
    'HUMAN_AUTHORIZATION_ARTIFACT_ACCEPTED=false',
    'PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false',
    'PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false',
    'LOOT_CANDIDATE_SORT_AUTHORIZED=false',
    'LOAD_ORDER_APPLY_AUTHORIZED=false',
    'CLOUD_AUTOMATIC_INVOCATION=false',
    'TEST_EXECUTOR_STATE=WAITING_FOR_V450_POST_RC11_HUMAN_AUTHORIZATION_DECISION'
)
$summaryPath = Join-Path $OutputDirectory 'Event62-Evidence-Summary.txt'
$utf8 = New-Object System.Text.UTF8Encoding($true)
[IO.File]::WriteAllText($summaryPath, ($summary -join "`r`n") + "`r`n", $utf8)
$summary | ForEach-Object { Write-Host $_ -ForegroundColor Green }
