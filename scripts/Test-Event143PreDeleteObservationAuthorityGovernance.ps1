[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$RepositoryRoot,
    [Parameter(Mandatory = $true)][string]$RoutingSHA
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$root = (Resolve-Path -LiteralPath $RepositoryRoot -ErrorAction Stop).Path
$receiptRelativePath = 'config/event143-predelete-observation-authority-validation-receipt.json'
$validatorRelativePath = '.github/workflows/pr-event143-predelete-observation-authority-self-hosted-validation.yml'
$workflowDirectory = Join-Path $root '.github\workflows'

function Assert-Gate {
    param(
        [Parameter(Mandatory = $true)][bool]$Condition,
        [Parameter(Mandatory = $true)][string]$Message
    )
    if (-not $Condition) {
        throw "EVENT143_PREDELETE_OBSERVATION_AUTHORITY_GOVERNANCE_INVALID: $Message"
    }
}

function Invoke-GitGate {
    param(
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [switch]$AllowFailure
    )
    $output = & git -C $root @Arguments 2>&1
    $exitCode = $LASTEXITCODE
    if (-not $AllowFailure -and $exitCode -ne 0) {
        throw "git $($Arguments -join ' ') failed ($exitCode):`n$($output -join "`n")"
    }
    return [pscustomobject]@{
        ExitCode = $exitCode
        Output = @($output)
        Text = (@($output) -join "`n").Trim()
    }
}

function Resolve-SafeRepositoryFile {
    param([Parameter(Mandatory = $true)][string]$RelativePath)

    Assert-Gate -Condition (-not [System.IO.Path]::IsPathRooted($RelativePath)) -Message "absolute path is forbidden: $RelativePath"
    $parts = $RelativePath -split '[\\/]'
    Assert-Gate -Condition ($parts.Count -gt 0) -Message "empty path: $RelativePath"
    Assert-Gate -Condition (-not ($parts -contains '..' -or $parts -contains '.' -or $parts -contains '')) -Message "unsafe relative path: $RelativePath"

    $rootFull = [System.IO.Path]::GetFullPath($root).TrimEnd('\', '/')
    $candidate = [System.IO.Path]::GetFullPath((Join-Path $rootFull $RelativePath))
    $prefix = $rootFull + [System.IO.Path]::DirectorySeparatorChar
    Assert-Gate -Condition ($candidate.StartsWith($prefix, [System.StringComparison]::OrdinalIgnoreCase)) -Message "path escapes repository: $RelativePath"

    $cursor = $rootFull
    foreach ($part in $parts) {
        $cursor = Join-Path $cursor $part
        if (Test-Path -LiteralPath $cursor) {
            $item = Get-Item -LiteralPath $cursor -Force
            Assert-Gate -Condition (($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -eq 0) -Message "reparse/symlink path is forbidden: $RelativePath"
        }
    }
    Assert-Gate -Condition (Test-Path -LiteralPath $candidate -PathType Leaf) -Message "required file is missing: $RelativePath"
    return $candidate
}

function Get-GitBlob {
    param([Parameter(Mandatory = $true)][string]$RelativePath)
    [void](Resolve-SafeRepositoryFile -RelativePath $RelativePath)
    $blob = (Invoke-GitGate -Arguments @('hash-object', '--', $RelativePath)).Text
    Assert-Gate -Condition ($blob -match '^[0-9a-f]{40}$') -Message "invalid Git blob identity: $RelativePath"
    return $blob
}

Assert-Gate -Condition ($RoutingSHA -match '^[0-9a-f]{40}$') -Message 'invalid routing SHA'
Assert-Gate -Condition (Test-Path -LiteralPath $workflowDirectory -PathType Container) -Message 'workflow directory is missing'
$workflowDirectoryItem = Get-Item -LiteralPath $workflowDirectory -Force
Assert-Gate -Condition (($workflowDirectoryItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -eq 0) -Message 'workflow directory may not be a reparse point'
$nestedWorkflowDirectories = @(Get-ChildItem -LiteralPath $workflowDirectory -Force -Directory)
Assert-Gate -Condition ($nestedWorkflowDirectories.Count -eq 0) -Message 'nested workflow directories are forbidden'

$expectedWorkflowBlobs = [ordered]@{
    'ci.yml' = 'cd767a045ca0219db8e49b74fbe41455b26ea438'
    'codeql.yml' = 'e227be5e890abc4c3b0e199fbc8ec7c62a46db43'
    'event141-adaptive-5000-lifecycle.yml' = '8e33db0707e0771b2cc985eeacaf664183345c41'
    'reproducible-build.yml' = '8be55ad7ebc9212dcd37d9471cbd9adc9b689155'
}
$validatorName = [System.IO.Path]::GetFileName($validatorRelativePath)
$expectedWorkflowNames = @($expectedWorkflowBlobs.Keys) + @($validatorName)
$actualWorkflowFiles = @(Get-ChildItem -LiteralPath $workflowDirectory -Force -File)
$actualWorkflowNames = @($actualWorkflowFiles | ForEach-Object { $_.Name } | Sort-Object)
Assert-Gate -Condition ($actualWorkflowNames.Count -eq 5) -Message "workflow allowlist must contain exactly five files: [$($actualWorkflowNames -join ', ')]"
foreach ($name in $expectedWorkflowNames) {
    Assert-Gate -Condition ($actualWorkflowNames -contains $name) -Message "missing Scheme-B workflow: $name"
}
foreach ($name in $actualWorkflowNames) {
    Assert-Gate -Condition ($expectedWorkflowNames -contains $name) -Message "unexpected Scheme-B workflow: $name"
}
foreach ($file in $actualWorkflowFiles) {
    Assert-Gate -Condition (($file.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -eq 0) -Message "workflow reparse/symlink is forbidden: $($file.Name)"
}
foreach ($entry in $expectedWorkflowBlobs.GetEnumerator()) {
    $actualBlob = Get-GitBlob -RelativePath ('.github/workflows/' + $entry.Key)
    Assert-Gate -Condition ($actualBlob -eq [string]$entry.Value) -Message "manual-only compatibility workflow drift: $($entry.Key)"
}

$contractPath = Resolve-SafeRepositoryFile -RelativePath 'config/event143-predelete-observation-authority-contract.json'
$contract = ([System.IO.File]::ReadAllText($contractPath, [System.Text.Encoding]::UTF8) | ConvertFrom-Json)
$validatorBlob = Get-GitBlob -RelativePath $validatorRelativePath
$contractValidatorProperty = $contract.bound_files.PSObject.Properties[$validatorRelativePath]
Assert-Gate -Condition ($null -ne $contractValidatorProperty) -Message 'validator is absent from Contract bound_files'
Assert-Gate -Condition ($validatorBlob -eq [string]$contractValidatorProperty.Value.git_blob_sha) -Message 'validator blob disagrees with Contract'
Assert-Gate -Condition ([bool]$contract.scheme_b_routing_isolation_required) -Message 'Contract does not require Scheme B'
Assert-Gate -Condition ([int]$contract.exact_workflow_allowlist_size -eq 5) -Message 'Contract workflow cardinality is not five'
Assert-Gate -Condition ([int]$contract.dedicated_automatic_validator_count -eq 1) -Message 'Contract dedicated-validator cardinality mismatch'
Assert-Gate -Condition ([int]$contract.protected_manual_only_compatibility_workflow_count -eq 4) -Message 'Contract manual-only workflow cardinality mismatch'
Assert-Gate -Condition ([bool]$contract.routing_head_workflow_tree_equality_required) -Message 'Contract lacks workflow-tree equality requirement'
Assert-Gate -Condition ([bool]$contract.validation_head_routing_base_ancestry_required) -Message 'Contract lacks routing-base ancestry requirement'
Assert-Gate -Condition ([bool]$contract.explicit_receipt_structure_validation_required) -Message 'Contract lacks explicit receipt validation requirement'

$routingObject = Invoke-GitGate -Arguments @('cat-file', '-e', "${RoutingSHA}^{commit}") -AllowFailure
Assert-Gate -Condition ($routingObject.ExitCode -eq 0) -Message 'routing-base commit is unavailable in checkout'
$headWorkflowTree = (Invoke-GitGate -Arguments @('rev-parse', 'HEAD:.github/workflows')).Text
$routingWorkflowTree = (Invoke-GitGate -Arguments @('rev-parse', "${RoutingSHA}:.github/workflows")).Text
Assert-Gate -Condition ($headWorkflowTree -eq $routingWorkflowTree) -Message "routing/head workflow trees differ: head=$headWorkflowTree routing=$routingWorkflowTree"
$routingAncestor = Invoke-GitGate -Arguments @('merge-base', '--is-ancestor', $RoutingSHA, 'HEAD') -AllowFailure
Assert-Gate -Condition ($routingAncestor.ExitCode -eq 0) -Message 'validation head is not descended from routing base'
Write-Host 'EVENT143_PREDELETE_OBSERVATION_AUTHORITY_SCHEME_B=PASS'

$receiptPath = Join-Path $root $receiptRelativePath
if (-not (Test-Path -LiteralPath $receiptPath -PathType Leaf)) {
    Write-Host 'EVENT143_PREDELETE_OBSERVATION_AUTHORITY_RECEIPT=ABSENT_IMPLEMENTATION_STATE'
    exit 0
}
$receiptItem = Get-Item -LiteralPath $receiptPath -Force
Assert-Gate -Condition (($receiptItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -eq 0) -Message 'receipt may not be a reparse point'
$receipt = ([System.IO.File]::ReadAllText($receiptPath, [System.Text.Encoding]::UTF8) | ConvertFrom-Json)

Assert-Gate -Condition ($receipt.schema_version -eq 'modops.event143-predelete-observation-authority-validation-receipt.v1') -Message 'unexpected receipt schema'
Assert-Gate -Condition ([int]$receipt.event -eq 143 -and [int]$receipt.parent_event -eq 142) -Message 'receipt event identity mismatch'
Assert-Gate -Condition ($receipt.scope -eq 'OBSERVATION_AUTHORIZATION_PROVENANCE_ADMISSION_ONLY') -Message 'unexpected receipt scope'
Assert-Gate -Condition ([bool]$receipt.development_only -and [bool]$receipt.planning_only) -Message 'receipt must remain development/planning only'
Assert-Gate -Condition (-not [bool]$receipt.production_scope_included) -Message 'receipt includes production scope'
Assert-Gate -Condition ($receipt.status -eq 'VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION') -Message 'unexpected receipt status'
Assert-Gate -Condition ([bool]$receipt.non_self_validating_receipt) -Message 'receipt must be non-self-validating'
Assert-Gate -Condition ([bool]$receipt.implementation_validation_completed_before_receipt_creation) -Message 'implementation validation must precede receipt'
Assert-Gate -Condition (-not [bool]$receipt.receipt_commit_validates_itself) -Message 'receipt may not validate itself'
Assert-Gate -Condition ([bool]$receipt.receipt_containing_head_requires_independent_revalidation) -Message 'receipt head must require independent revalidation'

$currentHead = (Invoke-GitGate -Arguments @('rev-parse', 'HEAD')).Text
$parentLine = (Invoke-GitGate -Arguments @('rev-list', '--parents', '-n', '1', 'HEAD')).Text
$parentParts = @($parentLine -split '\s+' | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
Assert-Gate -Condition ($parentParts.Count -eq 2) -Message 'receipt commit must have exactly one parent'
$implementationHead = [string]$receipt.implementation_validation_head
Assert-Gate -Condition ($implementationHead -match '^[0-9a-f]{40}$') -Message 'invalid implementation head identity'
Assert-Gate -Condition ($parentParts[0] -eq $currentHead -and $parentParts[1] -eq $implementationHead) -Message 'receipt parent is not the validated implementation head'
$implementationTree = (Invoke-GitGate -Arguments @('rev-parse', "${implementationHead}^{tree}")).Text
Assert-Gate -Condition ($implementationTree -eq [string]$receipt.implementation_tree_sha) -Message 'implementation tree identity mismatch'
$changedFiles = @((Invoke-GitGate -Arguments @('diff-tree', '--no-commit-id', '--name-only', '-r', $implementationHead, $currentHead)).Output | ForEach-Object { ([string]$_).Trim().Replace('\', '/') } | Where-Object { -not [string]::IsNullOrWhiteSpace($_) } | Sort-Object -Unique)
Assert-Gate -Condition ($changedFiles.Count -eq 1 -and $changedFiles[0] -eq $receiptRelativePath) -Message "receipt commit must change only the receipt path: [$($changedFiles -join ', ')]"
Assert-Gate -Condition ([string]$receipt.routing_base_head -eq $RoutingSHA) -Message 'receipt routing-base identity mismatch'
Assert-Gate -Condition ([string]$receipt.workflow_tree_sha -eq $headWorkflowTree) -Message 'receipt workflow-tree identity mismatch'

$run = $receipt.implementation_validation_run
Assert-Gate -Condition ([int64]$run.workflow_run_id -gt 0) -Message 'receipt workflow-run identity is missing'
Assert-Gate -Condition ([int]$run.pull_request_number -gt 0) -Message 'receipt implementation PR identity is missing'
Assert-Gate -Condition ([int64]$run.exact_head_quality_job_id -gt 0) -Message 'receipt exact-head job identity is missing'
Assert-Gate -Condition ([int64]$run.reproducible_windows_and_hardware_job_id -gt 0) -Message 'receipt reproducibility job identity is missing'
Assert-Gate -Condition ([int64]$run.codeql_self_hosted_job_id -gt 0) -Message 'receipt CodeQL job identity is missing'
Assert-Gate -Condition ($run.all_required_jobs -eq 'PASS') -Message 'receipt does not record all implementation jobs as PASS'

$isolation = $receipt.scheme_b_routing_isolation
Assert-Gate -Condition ([int]$isolation.workflow_allowlist_count -eq 5) -Message 'receipt workflow allowlist cardinality mismatch'
Assert-Gate -Condition ([int]$isolation.automatic_pull_request_workflow_count -eq 1) -Message 'receipt pull-request workflow cardinality mismatch'
Assert-Gate -Condition ([int]$isolation.automatic_push_workflow_count -eq 0) -Message 'receipt automatic push count must be zero'
Assert-Gate -Condition ([int]$isolation.automatic_schedule_workflow_count -eq 0) -Message 'receipt automatic schedule count must be zero'
Assert-Gate -Condition ([int]$isolation.automatic_pull_request_target_workflow_count -eq 0) -Message 'receipt pull_request_target count must be zero'
Assert-Gate -Condition ([bool]$isolation.routing_base_and_validation_head_workflow_bytes_equal) -Message 'receipt lacks workflow equality evidence'
Assert-Gate -Condition ([bool]$isolation.validation_head_anchored_to_routing_base) -Message 'receipt lacks routing ancestry evidence'
Assert-Gate -Condition ($isolation.dedicated_self_hosted_validator.path -eq $validatorRelativePath) -Message 'receipt validator path mismatch'
Assert-Gate -Condition ($isolation.dedicated_self_hosted_validator.git_blob_sha -eq $validatorBlob) -Message 'receipt validator blob mismatch'
$manualProperties = @($isolation.manual_only_compatibility_workflows.PSObject.Properties)
Assert-Gate -Condition ($manualProperties.Count -eq 4) -Message 'receipt manual-only workflow cardinality mismatch'
foreach ($property in $manualProperties) {
    Assert-Gate -Condition ($expectedWorkflowBlobs.Contains([string]$property.Name)) -Message "receipt contains unexpected manual-only workflow: $($property.Name)"
    Assert-Gate -Condition ([string]$expectedWorkflowBlobs[[string]$property.Name] -eq [string]$property.Value) -Message "receipt manual-only workflow blob mismatch: $($property.Name)"
}

$boundProperties = @($receipt.bound_files.PSObject.Properties)
Assert-Gate -Condition ($boundProperties.Count -ge 8) -Message 'receipt bound-file coverage is incomplete'
Assert-Gate -Condition (-not ($boundProperties.Name -contains $receiptRelativePath)) -Message 'receipt may not bind itself'
foreach ($property in $boundProperties) {
    $relative = ([string]$property.Name).Replace('\', '/')
    $expectedBlob = [string]$property.Value.git_blob_sha
    Assert-Gate -Condition ($expectedBlob -match '^[0-9a-f]{40}$') -Message "invalid receipt bound blob: $relative"
    $actualBlob = Get-GitBlob -RelativePath $relative
    Assert-Gate -Condition ($actualBlob -eq $expectedBlob) -Message "receipt bound blob mismatch: $relative"
}

$lanes = $receipt.validation_lanes
Assert-Gate -Condition ($lanes.windows_race -eq 'DEFERRED_NO_GCC') -Message 'receipt Windows race must be DEFERRED_NO_GCC'
Assert-Gate -Condition (-not [bool]$lanes.windows_race_tests_executed) -Message 'receipt falsely records executed Windows race tests'
Assert-Gate -Condition (-not [bool]$lanes.windows_race_pass_claimed) -Message 'receipt falsely claims Windows race PASS'
foreach ($property in $lanes.PSObject.Properties) {
    if ($property.Name -in @('windows_race', 'windows_race_tests_executed', 'windows_race_pass_claimed')) {
        continue
    }
    Assert-Gate -Condition ([string]$property.Value -eq 'PASS') -Message "receipt validation lane is not PASS: $($property.Name)"
}
foreach ($property in $receipt.safety_boundary.PSObject.Properties) {
    Assert-Gate -Condition (-not [bool]$property.Value) -Message "receipt opens safety boundary: $($property.Name)"
}
Assert-Gate -Condition (-not [bool]$receipt.public_release_boundary.public_snapshot_authorized) -Message 'receipt authorizes public snapshot'
Assert-Gate -Condition ([bool]$receipt.public_release_boundary.clean_export_without_inherited_git_history_required) -Message 'receipt omits clean-export requirement'
Assert-Gate -Condition ([bool]$receipt.public_release_boundary.privacy_or_secret_finding_fails_closed) -Message 'receipt privacy findings do not fail closed'
Assert-Gate -Condition ($receipt.public_release_boundary.required_privacy_check -eq 'scripts/check_public_privacy.py') -Message 'receipt privacy-check path mismatch'
Write-Host 'EVENT143_PREDELETE_OBSERVATION_AUTHORITY_RECEIPT=PASS'
