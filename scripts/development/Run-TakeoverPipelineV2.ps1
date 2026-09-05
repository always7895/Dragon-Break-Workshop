#Requires -Version 5.1
[CmdletBinding()]
param(
 [Parameter(Mandatory=$true)][string]$ReceiptPath,
 [Parameter(Mandatory=$true)][string]$ImplementationPolicyPath,
 [Parameter(Mandatory=$true)][string]$ReceiptPolicyPath,
 [Parameter(Mandatory=$true)][string]$Repository,
 [string]$GoExecutable = $env:MODOPS_GO_EXECUTABLE,
 [ValidateRange(60,1800)][int]$TimeoutSeconds = 1800
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Set-Location -LiteralPath $Root
. (Join-Path $PSScriptRoot 'Bounded-Native.ps1')
$clock = [Diagnostics.Stopwatch]::StartNew()
function Native([string]$file,[string[]]$arguments,[int]$seconds=120) {
 $remaining = [Math]::Floor($TimeoutSeconds - $clock.Elapsed.TotalSeconds)
 if ($remaining -le 0) { throw 'TAKEOVER_DEADLINE_EXCEEDED' }
 $r = Invoke-BoundedNative -FilePath $file -ArgumentList $arguments -TimeoutSeconds ([Math]::Min($seconds,$remaining)) -MaxOutputBytes 4194304 -WorkingDirectory $Root
 if ($r.Reason -ne 'PASS' -or $r.ExitCode -ne 0 -or -not $r.ProcessTreeClean) {
  # Private, bounded diagnostics are inspectable by an explicit caller catch;
  # never print arbitrary child output or include command arguments in errors.
  $failure = New-Object InvalidOperationException("BOUNDED_COMMAND_FAILED:$($r.Reason)")
  $failure.Data['BoundedNativeResult'] = $r
  throw $failure
 }
 return [string]$r.Stdout
}
function Git([string[]]$arguments) { return (Native 'git' $arguments 30).Trim() }
function Parent([string]$sha) {
 $record = @((Git @('rev-list','--parents','-n','1',$sha)) -split '\s+')
 if ($record.Count -ne 2) { throw 'NOT_SINGLE_PARENT' }
 return $record[1]
}
function Assert-ActiveBoundary($registry,[string]$actualBlob,[string]$canonicalBlob) {
 $expected = @('automatic_mod_deletion_authorized','cloud_automatic_invocation_authorized','config_or_driver_write_authorized','event182_authorized','filesystem_mutation_authorized','formal_profile_write_authorized','game_or_mo2_access_authorized','game_or_mo2_execution_authorized','installation_authorized','loot_or_load_order_apply_authorized','mod_activation_authorized','operational_capacity_consumption_authorized','process_termination_authorized','production_merge_authorized','public_release_authorized','runtime_action_authorized','runtime_capture_authorized','runtime_input_authorized','runtime_launch_authorized','runtime_operational_execution_authorized','save_or_cosave_write_authorized','shader_or_postprocess_injection_authorized','skse_launch_authorized','source_promotion_authorized')
 $properties = @($registry.safety_boundary.PSObject.Properties)
 if ($canonicalBlob -cnotmatch '^[0-9a-f]{40}$' -or $actualBlob -cne $canonicalBlob -or $properties.Count -ne $expected.Count) { throw 'AUTHORITY_BYTES_OR_KEYS_UNBOUND' }
 foreach ($property in $properties) {
  if ($expected -cnotcontains $property.Name -or $property.Value -isnot [bool] -or $property.Value -ne $false) { throw 'AUTHORITY_NOT_EXACT_ALL_FALSE' }
 }
}
function Assert-ReceiptBoundary($receipt) {
 if ($receipt.status -isnot [string] -or $receipt.status -cne 'VALIDATED_DEVELOPMENT_CHRONOLOGY_TIMEOUT_RUNTIME_BLOCKED') { throw 'RECEIPT_STATUS_INVALID' }
 if ($receipt.non_self_validating_receipt -isnot [bool] -or $receipt.non_self_validating_receipt -ne $true -or
     $receipt.development_only -isnot [bool] -or $receipt.development_only -ne $true -or
     $receipt.current_effective_runtime_authority -isnot [string] -or $receipt.current_effective_runtime_authority -cne 'ALL_FALSE') { throw 'RECEIPT_AUTHORITY_INVALID' }
 foreach ($field in @('consumes_event_identity','receipt_commit_validates_itself','final_acceptance','runtime_action_authorized','runtime_capture_authorized','runtime_launch_authorized','event182_authorized','source_promotion_authorized','production_merge_authorized','public_release_authorized')) {
  $value = $receipt.$field
  if ($value -isnot [bool] -or $value -ne $false) { throw 'RECEIPT_BOOLEAN_INVALID' }
 }
}
function Assert-RecordedLane($record,$lane,[string]$implementation) {
 foreach ($field in @('workflow_id','workflow_run_id','run_attempt')) {
  if (($record.$field -isnot [int] -and $record.$field -isnot [long]) -or $record.$field -le 0) { throw 'RECEIPT_LANE_INTEGER_INVALID' }
 }
 foreach ($field in @('workflow','workflow_path','event','exact_head','status','conclusion','job')) {
  if ($record.$field -isnot [string]) { throw 'RECEIPT_LANE_STRING_INVALID' }
 }
 if ($record.workflow_id -ne $lane.workflow_id -or $record.workflow_path -cne $lane.workflow_path -or
     $record.workflow -cne $lane.workflow_name -or $record.event -cne $lane.event -or
     $record.exact_head -cne $implementation -or $record.status -cne 'completed' -or $record.conclusion -cne 'success' -or
     $record.job -cne $lane.jobs[0] -or $record.workflow_run_id -ne $lane.run_id -or $record.run_attempt -ne $lane.run_attempt) { throw 'EXACT_LANE_BINDING_FAILED' }
}
function Assert-RequiredLanePolicy($policy) {
 $required = @(
  @('.github/workflows/ci.yml','CI','test'),
  @('.github/workflows/codeql.yml','CodeQL','analyze'),
  @('.github/workflows/reproducible-build.yml','Reproducible Windows Build','reproducible-build'),
  @('.github/workflows/pr-post-event181-workflow-chronology-and-timeout-hardening-v1-retry2-validation.yml','PR Post-Event181 Workflow Chronology and Timeout Hardening V1 Retry2 Validation','chronology-timeout-hardening')
 )
 if (@($policy.lanes).Count -ne $required.Count) { throw 'REQUIRED_FOUR_LANES_MISSING' }
 foreach ($spec in $required) {
  $lane = @($policy.lanes | Where-Object { $_.workflow_path -ceq $spec[0] })
  if ($lane.Count -ne 1 -or $lane[0].workflow_name -cne $spec[1] -or $lane[0].event -cne 'pull_request' -or
      @($lane[0].jobs).Count -ne 1 -or $lane[0].jobs[0] -cne $spec[2] -or $lane[0].workflow_id -le 0) { throw 'TRUSTED_LANE_IDENTITY_MISMATCH' }
 }
}
function Assert-SelectorEvidence($evidence,$policy) {
 if ($evidence.reason -cne 'DEVELOPMENT_EVIDENCE_PASS' -or $evidence.final_acceptance -isnot [bool] -or $evidence.final_acceptance -ne $false -or
     $evidence.role -cne $policy.role -or $evidence.head -cne $policy.head -or @($evidence.lanes).Count -ne @($policy.lanes).Count) { throw 'SELECTOR_NOT_QUALIFIED' }
 foreach ($lane in $policy.lanes) {
  $observed = @($evidence.lanes | Where-Object { $_.workflow_id -eq $lane.workflow_id })
  if ($observed.Count -ne 1 -or $observed[0].run_id -le 0 -or $observed[0].run_attempt -le 0 -or $observed[0].snapshot_sha256 -cnotmatch '^[0-9a-f]{64}$') { throw 'SELECTOR_LANE_MISMATCH' }
  if (($lane.PSObject.Properties.Name -contains 'run_id') -and $lane.run_id -ne $observed[0].run_id) { throw 'SELECTOR_PIN_MISMATCH' }
  if (($lane.PSObject.Properties.Name -contains 'run_attempt') -and $lane.run_attempt -ne $observed[0].run_attempt) { throw 'SELECTOR_ATTEMPT_MISMATCH' }
 }
}
function Assert-RoutingDelta([string[]]$routeDelta) {
 $expected = "A`t.github/workflows/pr-post-event181-workflow-chronology-and-timeout-hardening-v1-retry2-validation.yml"
 if ($routeDelta.Count -ne 1 -or $routeDelta[0] -cne $expected) { throw 'ROUTING_NOT_EXACT_EXPECTED_WORKFLOW_ONLY' }
}
function StrictJSON([string]$path,[ref]$SnapshotText) {
 $program = @'
import json,pathlib,sys

def pairs(items):
    out={}; seen=set()
    for k,v in items:
        if k.casefold() in seen: raise ValueError('DUPLICATE_JSON_KEY')
        seen.add(k.casefold()); out[k]=v
    return out

def invalid(value): raise ValueError('INVALID_JSON_CONSTANT')
p=pathlib.Path(sys.argv[1])
if p.stat().st_size>1048576: raise ValueError('JSON_SIZE_LIMIT')
value=json.loads(p.read_text(encoding='utf-8-sig'),object_pairs_hook=pairs,parse_constant=invalid)
print(json.dumps(value,ensure_ascii=True,separators=(',',':')))
'@
 $text = Native 'python' @('-B','-c',$program,$path) 30
 if ($null -ne $SnapshotText) { $SnapshotText.Value = $text }
 # PS7.5+ otherwise converts ISO timestamps to DateTime and loses the exact
 # string binding. PS5.1 already preserves strings and has no DateKind option.
 if ((Get-Command ConvertFrom-Json -CommandType Cmdlet).Parameters.ContainsKey('DateKind')) {
  return ($text | ConvertFrom-Json -DateKind String)
 }
 return ($text | ConvertFrom-Json)
}
if ($Repository -notmatch '^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$') { throw 'REPOSITORY_REQUIRED' }
if ((Git @('rev-parse','--show-toplevel')).Replace('\','/') -cne $Root.Replace('\','/')) { throw 'GIT_ROOT_MISMATCH' }
if ((Git @('status','--porcelain','--untracked-files=all')).Length -ne 0) { throw 'WORKTREE_NOT_CLEAN' }
if ($ReceiptPath -cne 'config/post-event181-workflow-chronology-and-timeout-hardening-v1-retry2-validation-receipt.json') { throw 'RECEIPT_PATH_INVALID' }
$registry = StrictJSON (Join-Path $Root 'config/project-event-registry.json')
$receipt = StrictJSON $ReceiptPath
Assert-ReceiptBoundary $receipt
$canonicalReceipt = 'config/post-event181-takeover-pipeline-command-resolution-repair-v1-validation-receipt.json'
$canonicalIntroductions = @((Git @('log','--all','--diff-filter=A','--format=%H','--',$canonicalReceipt)) -split '\s+' | Where-Object { $_ })
if ($canonicalIntroductions.Count -ne 1 -or $receipt.predecessor_receipt_head -cne $canonicalIntroductions[0]) { throw 'CANONICAL_PREDECESSOR_MISMATCH' }
$registryBlob = Git @('hash-object','--','config/project-event-registry.json')
$canonicalRegistryBlob = Git @('rev-parse',"$($canonicalIntroductions[0]):config/project-event-registry.json")
Assert-ActiveBoundary $registry $registryBlob $canonicalRegistryBlob
Write-Host 'CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE'
Write-Host 'RUNTIME_ACTIONS_EXECUTED=false'
Write-Host 'TARGET_OR_TRACE_EXECUTED=false'
$implementationSnapshot = ''
$receiptSnapshot = ''
$implementationPolicy = StrictJSON $ImplementationPolicyPath ([ref]$implementationSnapshot)
$receiptPolicy = StrictJSON $ReceiptPolicyPath ([ref]$receiptSnapshot)
Assert-RequiredLanePolicy $implementationPolicy
Assert-RequiredLanePolicy $receiptPolicy
$introductions = @((Git @('log','--all','--diff-filter=A','--format=%H','--',$ReceiptPath)) -split '\s+' | Where-Object { $_ })
if ($introductions.Count -ne 1) { throw 'RECEIPT_INTRODUCTION_NOT_UNIQUE' }
$receiptHead = $introductions[0]
$head = Git @('rev-parse','HEAD')
if ($head -cne $receiptHead) { throw 'CHECKOUT_NOT_EXACT_RECEIPT_HEAD' }
$implementation = Parent $receiptHead
$route = Parent $implementation
if ($receipt.implementation_validation_head -cne $implementation -or $receipt.routing_head -cne $route -or
    (Parent $route) -cne $receipt.predecessor_receipt_head -or
    $receipt.implementation_tree_git_sha1 -cne (Git @('rev-parse',"$implementation`^{tree}")) -or
    $receipt.non_self_validating_receipt -ne $true -or $receipt.receipt_commit_validates_itself -ne $false) { throw 'RECEIPT_BINDING_INVALID' }
if ((Git @('diff-tree','--no-commit-id','--name-status','-r',$implementation,$receiptHead)) -cne "A`t$ReceiptPath") { throw 'RECEIPT_NOT_ADDITION_ONLY' }
if ((Git @('hash-object','--',$ReceiptPath)) -cne (Git @('rev-parse',"$($receiptHead):$ReceiptPath"))) { throw 'RECEIPT_BYTES_MISMATCH' }
$routeDelta = @((Git @('diff-tree','--no-commit-id','--name-status','-r',$receipt.predecessor_receipt_head,$route)) -split "`n")
Assert-RoutingDelta $routeDelta
if ((Git @('rev-parse',"$($route):.github/workflows")) -cne (Git @('rev-parse',"$($head):.github/workflows"))) { throw 'WORKFLOW_TREE_CHANGED_AFTER_ROUTING' }
if ($implementationPolicy.role -cne 'implementation' -or $receiptPolicy.role -cne 'receipt' -or
    $implementationPolicy.head -cne $implementation -or $receiptPolicy.head -cne $receiptHead) { throw 'POLICY_ROLE_HEAD_MISMATCH' }
foreach ($policy in @($implementationPolicy,$receiptPolicy)) {
 if ($policy.repository -cne $Repository -or $policy.receipt_created_at -cne $receipt.receipt_created_at -or
     $policy.commit_at -cne (Git @('show','-s','--format=%cI',$policy.head))) { throw 'POLICY_GIT_RECEIPT_MISMATCH' }
}
$records = @($receipt.implementation_validation_runs)
if ($records.Count -ne 4 -or @($implementationPolicy.lanes).Count -ne 4 -or @($receiptPolicy.lanes).Count -ne 4) { throw 'REQUIRED_FOUR_LANES_MISSING' }
foreach ($name in @('CI','CodeQL','Reproducible Windows Build')) {
 if (@($records | Where-Object { $_.workflow -ceq $name }).Count -ne 1) { throw 'STANDARD_LANE_MISSING' }
}
foreach ($lane in $implementationPolicy.lanes) {
 $record = @($records | Where-Object { $_.workflow -ceq $lane.workflow_name })
 $receiptLane = @($receiptPolicy.lanes | Where-Object { $_.workflow_id -eq $lane.workflow_id })
 if ($record.Count -ne 1 -or $receiptLane.Count -ne 1 -or $record[0].exact_head -cne $implementation -or
     $record[0].workflow_run_id -ne $lane.run_id -or $lane.run_id -le 0 -or $record[0].event -cne $lane.event -or
     $receiptLane[0].workflow_path -cne $lane.workflow_path -or $receiptLane[0].workflow_name -cne $lane.workflow_name -or
     $receiptLane[0].event -cne $lane.event -or
     (($receiptLane[0].jobs | Sort-Object) -join "`n") -cne (($lane.jobs | Sort-Object) -join "`n")) { throw 'EXACT_LANE_BINDING_FAILED' }
 Assert-RecordedLane $record[0] $lane $implementation
}
Write-Host 'RECEIPT_TOPOLOGY=PASS'
if ([string]::IsNullOrWhiteSpace($GoExecutable)) { $GoExecutable = 'go' }
$go = Resolve-BoundedApplication $GoExecutable
[void](Native 'powershell' @('-NoLogo','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File','scripts/Test-PowerShell-Compatibility-DEV5.ps1') 180)
[void](Native 'python' @('-B','scripts/test_check_public_privacy.py') 120)
[void](Native $go @('mod','verify'))
[void](Native $go @('test','-count=1','-timeout=10m','./...') 900)
[void](Native $go @('vet','./...') 300)
[void](Native 'git' @('diff','--check'))
$temporary = Join-Path ([IO.Path]::GetTempPath()) ('modops-chronology-' + [Guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($temporary)
try {
 $selector = Join-Path $temporary 'workflow-acceptance.exe'
 [void](Native $go @('build','-o',$selector,'./cmd/modops-workflow-acceptance') 180)
 $paths = @($ImplementationPolicyPath,$ReceiptPolicyPath)
 $policies = @($implementationPolicy,$receiptPolicy)
 $snapshots = @($implementationSnapshot,$receiptSnapshot)
 for ($i=0; $i -lt $paths.Count; $i++) {
  # Preserve validated numeric tokens and exact property names; never reserialize
  # a PowerShell projection or reread a mutable original policy file.
  $snapshot = Join-Path $temporary ("policy-$i.json")
  [IO.File]::WriteAllText($snapshot,$snapshots[$i],(New-Object Text.UTF8Encoding($false)))
  $evidence = (Native $selector @('-policy',$snapshot) 150) | ConvertFrom-Json
  Assert-SelectorEvidence $evidence $policies[$i]
 }
} finally { Remove-Item -LiteralPath $temporary -Recurse -Force -ErrorAction Stop }
if ((Git @('status','--porcelain','--untracked-files=all')).Length -ne 0) { throw 'WORKTREE_NOT_CLEAN' }
Write-Host 'RECEIPT_HEAD_INDEPENDENT_REVALIDATION=PASS'
Write-Host 'TAKEOVER_DEVELOPMENT_REVALIDATION=PASS'
Write-Host 'FINAL_ACCEPTANCE=FAIL_BLOCKED_BY_MACHINE_AUTHORITY'
exit 2
