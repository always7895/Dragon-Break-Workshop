package projectgovernance

import (
	"context"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
	"time"

	"skyrimmodops/supervisor/internal/procctl"
)

func TestWorkflowChronologyTimeoutSuccessorScope(t *testing.T) {
	root := filepath.Join("..", "..")
	read := func(path string) string {
		t.Helper()
		data, err := os.ReadFile(filepath.Join(root, path))
		if err != nil {
			t.Fatal(err)
		}
		return string(data)
	}
	legacy := read("Run-TakeoverPipeline.ps1")
	if strings.Index(legacy, "throw 'SUPERSEDED_USE_TAKEOVER_V2_EXPLICIT_POLICY'") < 0 || strings.Index(legacy, "throw 'SUPERSEDED_USE_TAKEOVER_V2_EXPLICIT_POLICY'") > strings.Index(legacy, "Set-StrictMode") {
		t.Fatal("legacy entrypoint remains reachable")
	}
	v2 := read("scripts/development/Run-TakeoverPipelineV2.ps1")
	for _, required := range []string{"$ImplementationPolicyPath", "$ReceiptPolicyPath", "REQUIRED_FOUR_LANES_MISSING", "EXACT_LANE_BINDING_FAILED", "Assert-SelectorEvidence", "Assert-RoutingDelta", "ROUTING_NOT_EXACT_EXPECTED_WORKFLOW_ONLY", ".github/workflows/pr-post-event181-workflow-chronology-and-timeout-hardening-v1-retry2-validation.yml", "RECEIPT_HEAD_INDEPENDENT_REVALIDATION=PASS", "FINAL_ACCEPTANCE=FAIL_BLOCKED_BY_MACHINE_AUTHORITY", "Remove-Item -LiteralPath $temporary"} {
		if !strings.Contains(v2, required) {
			t.Fatalf("V2 missing %s", required)
		}
	}
	for _, prohibited := range []string{"run list", "hardwareprofile", "phase_g_dx11_argument_acceptance_probe_v1.ps1", "ModOpsSupervisor.exe", "taskkill"} {
		if strings.Contains(v2, prohibited) {
			t.Fatalf("V2 prohibited action: %s", prohibited)
		}
	}
	helper := read("scripts/development/Bounded-Native.ps1")
	if strings.Contains(helper, "taskkill") || strings.Contains(helper, "Stop-Process") {
		t.Fatal("unowned process termination")
	}
}

// Execute only the exact V2 evidence-gate function extracted from its AST, with
// a mock CLI response. Never launch the takeover pipeline, GitHub or hardware.
func TestTakeoverV2BehaviorRejectsMockCLIIdentityAndPartialEvidence(t *testing.T) {
	if runtime.GOOS != "windows" {
		t.Skip("PowerShell 5.1 behavior")
	}
	root, err := filepath.Abs(filepath.Join("..", ".."))
	if err != nil {
		t.Fatal(err)
	}
	script := `
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$tokens=$null; $errors=$null
$ast=[Management.Automation.Language.Parser]::ParseFile((Join-Path $pwd.Path 'scripts/development/Run-TakeoverPipelineV2.ps1'),[ref]$tokens,[ref]$errors)
if ($errors.Count -ne 0) {throw 'PARSE_FAILED'}
foreach ($name in @('Assert-SelectorEvidence','Assert-ActiveBoundary','Assert-ReceiptBoundary','Assert-RequiredLanePolicy','Assert-RecordedLane','Assert-RoutingDelta')) {
 $function=$ast.Find({param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -ceq $name},$true)
 . ([scriptblock]::Create($function.Extent.Text))
}
function Rejected([scriptblock]$action) { $failed=$false;try {& $action} catch {$failed=$true};if(-not $failed){throw 'BAD_BOUNDARY_ACCEPTED'} }
$tab=[char]9
$expectedRoute="A$tab.github/workflows/pr-post-event181-workflow-chronology-and-timeout-hardening-v1-retry2-validation.yml"
Assert-RoutingDelta @($expectedRoute)
Rejected {Assert-RoutingDelta @("A$tab.github/workflows/alternate.yml")}
Rejected {Assert-RoutingDelta @($expectedRoute,"A$tab.github/workflows/extra.yml")}
Rejected {Assert-RoutingDelta @("M$tab.github/workflows/pr-post-event181-workflow-chronology-and-timeout-hardening-v1-retry2-validation.yml")}
Rejected {Assert-RoutingDelta @("A$tab.github/workflows/PR-post-event181-workflow-chronology-and-timeout-hardening-v1-retry2-validation.yml")}
function Registry {return (Get-Content 'config/project-event-registry.json' -Raw | ConvertFrom-Json)}
Assert-ActiveBoundary (Registry) ('a'*40) ('a'*40)
$r=Registry;$r.safety_boundary.PSObject.Properties.Remove('event182_authorized');$r.safety_boundary | Add-Member -NotePropertyName bogus_authorized -NotePropertyValue $false
Rejected {Assert-ActiveBoundary $r ('a'*40) ('a'*40)}
$r=Registry;$r.safety_boundary.event182_authorized='false';Rejected {Assert-ActiveBoundary $r ('a'*40) ('a'*40)}
$r=Registry;$r.safety_boundary.event182_authorized=$true;Rejected {Assert-ActiveBoundary $r ('a'*40) ('a'*40)}
Rejected {Assert-ActiveBoundary (Registry) ('b'*40) ('a'*40)}
function Receipt {return [pscustomobject]@{status='VALIDATED_DEVELOPMENT_CHRONOLOGY_TIMEOUT_RUNTIME_BLOCKED';non_self_validating_receipt=$true;development_only=$true;consumes_event_identity=$false;current_effective_runtime_authority='ALL_FALSE';receipt_commit_validates_itself=$false;final_acceptance=$false;runtime_action_authorized=$false;runtime_capture_authorized=$false;runtime_launch_authorized=$false;event182_authorized=$false;source_promotion_authorized=$false;production_merge_authorized=$false;public_release_authorized=$false}}
Assert-ReceiptBoundary (Receipt)
foreach($field in @('development_only','non_self_validating_receipt','consumes_event_identity','receipt_commit_validates_itself','final_acceptance','runtime_action_authorized','event182_authorized')) {
 $r=Receipt;$r.$field='false';Rejected {Assert-ReceiptBoundary $r}
 $r=Receipt;$r.$field=0;Rejected {Assert-ReceiptBoundary $r}
}
$r=Receipt;$r.current_effective_runtime_authority='HISTORICAL_PASS';Rejected {Assert-ReceiptBoundary $r}
$r=Receipt;$r.status='failed';Rejected {Assert-ReceiptBoundary $r}
$specs=@(@('.github/workflows/ci.yml','CI','test'),@('.github/workflows/codeql.yml','CodeQL','analyze'),@('.github/workflows/reproducible-build.yml','Reproducible Windows Build','reproducible-build'),@('.github/workflows/pr-post-event181-workflow-chronology-and-timeout-hardening-v1-retry2-validation.yml','PR Post-Event181 Workflow Chronology and Timeout Hardening V1 Retry2 Validation','chronology-timeout-hardening'))
$trusted=[pscustomobject]@{lanes=@($specs | ForEach-Object {[pscustomobject]@{workflow_id=7;workflow_path=$_[0];workflow_name=$_[1];event='pull_request';jobs=@($_[2])}})}
Assert-RequiredLanePolicy $trusted
foreach($field in @('workflow_path','workflow_name','event')) {$p=$trusted | ConvertTo-Json -Depth 20 | ConvertFrom-Json;$p.lanes[3].$field='arbitrary';Rejected {Assert-RequiredLanePolicy $p}}
$p=$trusted | ConvertTo-Json -Depth 20 | ConvertFrom-Json;$p.lanes[0].jobs=@('other');Rejected {Assert-RequiredLanePolicy $p}
$lane=[pscustomobject]@{workflow_id=7;workflow_path='.github/workflows/ci.yml';workflow_name='CI';event='pull_request';jobs=@('test');run_id=10;run_attempt=2}
function Record {return [pscustomobject]@{workflow_id=7;workflow_path='.github/workflows/ci.yml';workflow='CI';event='pull_request';job='test';workflow_run_id=10;run_attempt=2;exact_head=('a'*40);status='completed';conclusion='success'}}
Assert-RecordedLane (Record) $lane ('a'*40)
foreach($field in @('workflow_id','workflow_run_id','run_attempt')) {foreach($bad in @('7',7.0,$true,0,-1,$null)) {$r=Record;$r.$field=$bad;Rejected {Assert-RecordedLane $r $lane ('a'*40)}}}
foreach($field in @('workflow','workflow_path','event','exact_head','job','status','conclusion')) {$r=Record;$r.$field='other';Rejected {Assert-RecordedLane $r $lane ('a'*40)};$r=Record;$r.$field=@($r.$field);Rejected {Assert-RecordedLane $r $lane ('a'*40)}}
$policy=[pscustomobject]@{role='receipt';head=('a'*40);lanes=@([pscustomobject]@{workflow_id=7;run_id=10;run_attempt=2})}
function Good {return [pscustomobject]@{reason='DEVELOPMENT_EVIDENCE_PASS';final_acceptance=$false;role='receipt';head=('a'*40);lanes=@([pscustomobject]@{workflow_id=7;run_id=10;run_attempt=2;snapshot_sha256=('b'*64)})}}
Assert-SelectorEvidence (Good) $policy
foreach ($case in @('reason','role','head','lane','pin','attempt','digest','empty','duplicate','runtime')) {
 $e=Good
 switch($case) {
  reason {$e.reason='success'}
  role {$e.role='implementation'}
  head {$e.head=('c'*40)}
  lane {$e.lanes[0].workflow_id=8}
  pin {$e.lanes[0].run_id=9}
  attempt {$e.lanes[0].run_attempt=1}
  digest {$e.lanes[0].snapshot_sha256=''}
  empty {$e.lanes=@()}
  duplicate {$e.lanes=@($e.lanes[0],$e.lanes[0])}
  runtime {$e.final_acceptance=$true}
 }
 $rejected=$false
 try {Assert-SelectorEvidence $e $policy} catch {$rejected=$true}
 if (-not $rejected) {throw "MOCK_CLI_ACCEPTED:$case"}
}
# Legacy invocation must stop before Git, permission inspection, or any child.
try { & (Join-Path $pwd.Path 'Run-TakeoverPipeline.ps1'); throw 'LEGACY_REACHABLE' }
catch {if (-not $_.Exception.Message.Contains('SUPERSEDED_USE_TAKEOVER_V2_EXPLICIT_POLICY')) {throw}}
Write-Output 'V2_MOCK_CLI_AND_LEGACY_DEPRECATION=PASS'
`
	report := procctl.Capture(context.Background(), procctl.CaptureOptions{Executable: "powershell.exe", Arguments: []string{"-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script}, Directory: root, Timeout: 30 * time.Second, StdoutLimit: 4096, StderrLimit: 4096})
	if report.Reason != "PASS" || !report.ProcessTreeClean || !strings.Contains(report.Stdout, "V2_MOCK_CLI_AND_LEGACY_DEPRECATION=PASS") {
		t.Fatalf("mock gate: %+v", report)
	}
}

// Extract the real wrapper, not a rewritten approximation. Failure diagnostics
// remain in memory for an explicit private catch, never in public error text.
func TestTakeoverV2NativeRetainsPrivateBoundedDiagnostics(t *testing.T) {
	if runtime.GOOS != "windows" {
		t.Skip("PowerShell 5.1 behavior")
	}
	root, err := filepath.Abs(filepath.Join("..", ".."))
	if err != nil {
		t.Fatal(err)
	}
	script := `
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$tokens=$null; $errors=$null
$ast=[Management.Automation.Language.Parser]::ParseFile((Join-Path $pwd.Path 'scripts/development/Run-TakeoverPipelineV2.ps1'),[ref]$tokens,[ref]$errors)
if ($errors.Count -ne 0) {throw 'PARSE_FAILED'}
$function=$ast.Find({param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -ceq 'Native'},$true)
. ([scriptblock]::Create($function.Extent.Text))
$Root=$pwd.Path; $TimeoutSeconds=60; $clock=[Diagnostics.Stopwatch]::StartNew()
function Invoke-BoundedNative {
 param($FilePath,$ArgumentList,$TimeoutSeconds,$MaxOutputBytes,$WorkingDirectory)
 if ($MaxOutputBytes -ne 4194304 -or $TimeoutSeconds -gt 30) {throw 'LIMITS_NOT_PRESERVED'}
 return $script:mock
}
foreach ($case in @(@('NONZERO_EXIT',7,$true),@('DEADLINE_EXCEEDED',-1,$true),@('CLEANUP_UNPROVEN',0,$false),@('PASS',0,$false),@('PASS',7,$true),@('STDOUT_INVALID_UTF8',0,$true))) {
 $script:mock=[pscustomobject]@{Reason=$case[0];ExitCode=$case[1];ProcessTreeClean=$case[2];ElapsedMilliseconds=123;Stdout='private-stdout-marker';Stderr='private-stderr-marker';StdoutUTF8Valid=$true;StderrUTF8Valid=$true}
 $caught=$null; $output=@()
 try { $output=@(Native 'private-command-marker' @('private-argument-marker') 30) } catch { $caught=$_ }
 if ($null -eq $caught) {throw 'FAILURE_NOT_THROWN'}
 if ($output.Count -ne 0) {throw 'FAILURE_OUTPUT_LEAKED'}
 $saved=$caught.Exception.Data['BoundedNativeResult']
 if (-not [object]::ReferenceEquals($saved,$script:mock)) {throw 'DIAGNOSTIC_REPORT_LOST'}
 if ($saved.ExitCode -ne $case[1] -or $saved.ElapsedMilliseconds -ne 123 -or $saved.ProcessTreeClean -ne $case[2] -or $saved.Stdout -cne 'private-stdout-marker' -or $saved.Stderr -cne 'private-stderr-marker') {throw 'DIAGNOSTIC_FIELDS_LOST'}
 if ($caught.Exception.Message -cne ('BOUNDED_COMMAND_FAILED:'+$case[0])) {throw 'PUBLIC_REASON_CHANGED'}
 $public=($caught | Out-String)+$caught.Exception.ToString()
 foreach ($marker in @('private-stdout-marker','private-stderr-marker','private-command-marker','private-argument-marker')) {
  if ($public.Contains($marker)) {throw 'PUBLIC_DIAGNOSTIC_LEAK'}
 }
}
$script:mock=[pscustomobject]@{Reason='PASS';ExitCode=0;ProcessTreeClean=$true;ElapsedMilliseconds=1;Stdout='success';Stderr='private-stderr-marker';StdoutUTF8Valid=$true;StderrUTF8Valid=$true}
if ((Native 'synthetic' @() 30) -cne 'success') {throw 'SUCCESS_CONTRACT_CHANGED'}
Write-Output 'V2_NATIVE_PRIVATE_DIAGNOSTICS=PASS'
`
	report := procctl.Capture(context.Background(), procctl.CaptureOptions{Executable: "powershell.exe", Arguments: []string{"-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script}, Directory: root, Timeout: 30 * time.Second, StdoutLimit: 4096, StderrLimit: 4096})
	if report.Reason != "PASS" || !report.ProcessTreeClean || !strings.Contains(report.Stdout, "V2_NATIVE_PRIVATE_DIAGNOSTICS=PASS") {
		t.Fatalf("native diagnostics: %+v", report)
	}
}

// StrictJSON's projection must preserve timestamp strings; the separately saved
// canonical JSON is still the exact selector input, not a PowerShell re-encoding.
func TestTakeoverV2StrictJSONPreservesTimestampStrings(t *testing.T) {
	if runtime.GOOS != "windows" {
		t.Skip("PowerShell 5.1 behavior")
	}
	root, err := filepath.Abs(filepath.Join("..", ".."))
	if err != nil {
		t.Fatal(err)
	}
	script := `
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$tokens=$null; $errors=$null
$ast=[Management.Automation.Language.Parser]::ParseFile((Join-Path $pwd.Path 'scripts/development/Run-TakeoverPipelineV2.ps1'),[ref]$tokens,[ref]$errors)
if ($errors.Count -ne 0) {throw 'PARSE_FAILED'}
$function=$ast.Find({param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -ceq 'StrictJSON'},$true)
. ([scriptblock]::Create($function.Extent.Text))
$script:json='{"receipt_created_at":"2025-01-01T01:00:14.1234567+01:00","commit_at":"2025-01-01T00:00:09Z","workflow_id":9876543210}'
function Native {return $script:json}
$saved=''
$value=StrictJSON 'synthetic-not-read.json' ([ref]$saved)
if ($saved -cne $script:json) {throw 'SELECTOR_SNAPSHOT_CHANGED'}
if ($value.receipt_created_at -isnot [string] -or $value.receipt_created_at -cne '2025-01-01T01:00:14.1234567+01:00' -or
    $value.commit_at -isnot [string] -or $value.commit_at -cne '2025-01-01T00:00:09Z' -or $value.workflow_id -ne 9876543210) {throw 'TIMESTAMP_OR_ID_PROJECTION_CHANGED'}
Write-Output 'V2_STRICT_JSON_TIMESTAMP_STRINGS=PASS'
`
	report := procctl.Capture(context.Background(), procctl.CaptureOptions{Executable: "powershell.exe", Arguments: []string{"-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script}, Directory: root, Timeout: 30 * time.Second, StdoutLimit: 4096, StderrLimit: 4096})
	if report.Reason != "PASS" || !report.ProcessTreeClean || !strings.Contains(report.Stdout, "V2_STRICT_JSON_TIMESTAMP_STRINGS=PASS") {
		t.Fatalf("timestamp projection: %+v", report)
	}
}
