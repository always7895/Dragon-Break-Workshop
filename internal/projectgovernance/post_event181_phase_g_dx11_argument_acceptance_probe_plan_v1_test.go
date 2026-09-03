package projectgovernance

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"regexp"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/effectiveauthority"
	"skyrimmodops/supervisor/internal/phasegdx11argumentplan"
)

const (
	pgdxapContract     = "config/post-event181-phase-g-dx11-argument-acceptance-probe-plan-v1-contract.json"
	pgdxapDocument     = "docs/PHASE_G_DX11_ARGUMENT_ACCEPTANCE_PROBE_PLAN.md"
	pgdxapRegistry     = "config/project-event-registry.json"
	pgdxapWorkflow     = ".github/workflows/pr-post-event181-phase-g-dx11-argument-acceptance-probe-plan-v1-retry1-self-hosted-validation.yml"
	pgdxapScript       = "scripts/development/phase_g_dx11_argument_acceptance_probe_v1.ps1"
	pgdxapPredReceipt  = "config/post-event181-phase-g-d3d11-help-query-admission-v1-validation-receipt.json"
	pgdxapPredHead     = "8dcfd01c9c2537d286cad086c5fa54090fa470e8"
	pgdxapPredBlob     = "cd79fe25128bc408ff7fb6da3aa2e2df2d63ef0a"
	pgdxapPredSHA256   = "4242FB5ADE7A730BB26CA07C61DD507DA571FD45CCB878E8DCF93417E936CE2D"
	pgdxapPredBytes    = 5841
	pgdxapScriptSHA256 = "4E590D71A6E6EA316BD80F3D0299E2C67002575E03CFB01139CC9FE8FD0A1285"
	pgdxapScriptBytes  = 19045
)

type pgdxapContractShape struct {
	SchemaVersion                 string `json:"schema_version"`
	Scope                         string `json:"scope"`
	Status                        string `json:"status"`
	DevelopmentOnly               bool   `json:"development_only"`
	ConsumesEventIdentity         bool   `json:"consumes_event_identity"`
	PredecessorReceiptHead        string `json:"predecessor_receipt_head"`
	PredecessorReceiptPath        string `json:"predecessor_receipt_path"`
	PredecessorReceiptGitBlobSHA1 string `json:"predecessor_receipt_git_blob_sha1"`
	PredecessorReceiptSHA256      string `json:"predecessor_receipt_sha256"`
	PredecessorReceiptBytes       int    `json:"predecessor_receipt_bytes"`
	CommandPair                   struct {
		PositiveArguments          []string `json:"positive_arguments"`
		NegativeControlArguments   []string `json:"negative_control_arguments"`
		TargetArgumentPresent      bool     `json:"target_argument_present"`
		TargetLaunchRequested      bool     `json:"target_launch_requested"`
		TraceCaptureRequested      bool     `json:"trace_capture_requested"`
		NetworkRequested           bool     `json:"network_requested"`
		AdministratorRequired      bool     `json:"administrator_required"`
		PersistRawOutput           bool     `json:"persist_raw_output"`
		RecordExitCodes            bool     `json:"record_exit_codes"`
		RecordOutputSHA256         bool     `json:"record_output_sha256"`
		ExactIdentityMatchRequired bool     `json:"exact_identity_match_required"`
	} `json:"command_pair"`
	ScriptPath                         string          `json:"script_path"`
	ScriptSHA256                       string          `json:"script_sha256"`
	ScriptBytes                        int             `json:"script_bytes"`
	ScriptASCIIOnly                    bool            `json:"script_ascii_only"`
	ScriptExecutesDuringValidation     bool            `json:"script_executes_during_repository_validation"`
	ImplementationPaths                []string        `json:"implementation_paths"`
	PhaseGRuntimeStatus                string          `json:"phase_g_runtime_status"`
	CurrentEffectiveRuntimeAuthority   string          `json:"current_effective_runtime_authority"`
	ActivePolicyModified               bool            `json:"active_policy_modified"`
	LocalProbeExecuted                 bool            `json:"local_probe_executed"`
	RuntimeCapturePerformed            bool            `json:"runtime_capture_performed"`
	SyntheticTracePerformed            bool            `json:"synthetic_trace_performed"`
	RuntimeActionAuthorized            bool            `json:"runtime_action_authorized"`
	Event182Authorized                 bool            `json:"event182_authorized"`
	ModActivationAuthorized            bool            `json:"mod_activation_authorized"`
	LootLoadOrderApplyAuthorized       bool            `json:"loot_load_order_apply_authorized"`
	FormalProfileWriteAuthorized       bool            `json:"formal_profile_write_authorized"`
	ProductionMergeAuthorized          bool            `json:"production_merge_authorized"`
	SourcePromotionAuthorized          bool            `json:"source_promotion_authorized"`
	CloudAutomaticInvocationAuthorized bool            `json:"cloud_automatic_invocation_authorized"`
	PublicReleaseAuthorized            bool            `json:"public_release_authorized"`
	ReceiptOnlyChildRequired           bool            `json:"receipt_only_child_required"`
	ReceiptHeadRevalidationRequired    bool            `json:"receipt_head_revalidation_required"`
	ValidationRequirements             map[string]bool `json:"validation_requirements"`
	PublicReleaseBoundary              map[string]any  `json:"public_release_boundary"`
}

func TestPostEvent181PhaseGDX11ArgumentAcceptanceProbePlanV1(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	var contract pgdxapContractShape
	pgdxapReadJSON(t, root, pgdxapContract, &contract)

	if contract.SchemaVersion != "modops.post-event181-phase-g-dx11-argument-acceptance-probe-plan-contract.v1" ||
		contract.Scope != "DEVELOPMENT_ONLY_POST_EVENT181_PHASE_G_DX11_ARGUMENT_ACCEPTANCE_PROBE_PLAN_V1" ||
		contract.Status != phasegdx11argumentplan.Status ||
		!contract.DevelopmentOnly ||
		contract.ConsumesEventIdentity {
		t.Fatal("DX11 argument-plan contract identity drifted")
	}
	if contract.PredecessorReceiptHead != pgdxapPredHead ||
		contract.PredecessorReceiptPath != pgdxapPredReceipt ||
		contract.PredecessorReceiptGitBlobSHA1 != pgdxapPredBlob ||
		contract.PredecessorReceiptSHA256 != pgdxapPredSHA256 ||
		contract.PredecessorReceiptBytes != pgdxapPredBytes {
		t.Fatal("predecessor binding drifted")
	}

	wantPositive := []string{"profile", "--trace=dx11", "--help"}
	wantControl := []string{"profile", "--trace=modops-invalid-trace-token", "--help"}
	if !reflect.DeepEqual(contract.CommandPair.PositiveArguments, wantPositive) ||
		!reflect.DeepEqual(contract.CommandPair.NegativeControlArguments, wantControl) ||
		contract.CommandPair.TargetArgumentPresent ||
		contract.CommandPair.TargetLaunchRequested ||
		contract.CommandPair.TraceCaptureRequested ||
		contract.CommandPair.NetworkRequested ||
		contract.CommandPair.AdministratorRequired ||
		contract.CommandPair.PersistRawOutput ||
		!contract.CommandPair.RecordExitCodes ||
		!contract.CommandPair.RecordOutputSHA256 ||
		!contract.CommandPair.ExactIdentityMatchRequired {
		t.Fatal("command-pair boundary drifted")
	}

	wantPaths := []string{
		"cmd/modops-phase-g-dx11-argument-acceptance-plan/main.go",
		pgdxapContract,
		pgdxapDocument,
		"internal/phasegdx11argumentplan/plan.go",
		"internal/phasegdx11argumentplan/plan_test.go",
		"internal/projectgovernance/post_event181_phase_g_dx11_argument_acceptance_probe_plan_v1_test.go",
		pgdxapScript,
	}
	if !reflect.DeepEqual(contract.ImplementationPaths, wantPaths) {
		t.Fatalf("implementation paths drifted: %v", contract.ImplementationPaths)
	}
	if contract.ScriptPath != pgdxapScript ||
		contract.ScriptSHA256 != pgdxapScriptSHA256 ||
		contract.ScriptBytes != pgdxapScriptBytes ||
		!contract.ScriptASCIIOnly ||
		contract.ScriptExecutesDuringValidation {
		t.Fatal("script binding or non-execution boundary drifted")
	}
	if contract.PhaseGRuntimeStatus != "PARTIAL_PASS_FAIL_CLOSED_BUDGET_INSTRUMENTATION_GAP" ||
		contract.CurrentEffectiveRuntimeAuthority != "ALL_FALSE" ||
		contract.ActivePolicyModified ||
		contract.LocalProbeExecuted ||
		contract.RuntimeCapturePerformed ||
		contract.SyntheticTracePerformed ||
		contract.RuntimeActionAuthorized ||
		contract.Event182Authorized ||
		contract.ModActivationAuthorized ||
		contract.LootLoadOrderApplyAuthorized ||
		contract.FormalProfileWriteAuthorized ||
		contract.ProductionMergeAuthorized ||
		contract.SourcePromotionAuthorized ||
		contract.CloudAutomaticInvocationAuthorized ||
		contract.PublicReleaseAuthorized ||
		!contract.ReceiptOnlyChildRequired ||
		!contract.ReceiptHeadRevalidationRequired {
		t.Fatal("closed authority or receipt sequencing drifted")
	}
	if len(contract.ValidationRequirements) != 24 {
		t.Fatalf("validation requirement count = %d, want 24", len(contract.ValidationRequirements))
	}
	for key, required := range contract.ValidationRequirements {
		if !required {
			t.Fatalf("validation requirement disabled: %s", key)
		}
	}
	for _, key := range []string{
		"clean_export_without_inherited_git_history_required_before_future_public_snapshot",
		"development_only_script_review_required_before_public_export",
		"private_evidence_directory_excluded_from_public_snapshot",
		"privacy_or_secret_finding_fails_closed",
	} {
		if value, ok := contract.PublicReleaseBoundary[key].(bool); !ok || !value {
			t.Fatalf("public-release requirement disabled: %s", key)
		}
	}
	for _, key := range []string{
		"development_commit_identity_allowed_in_public_facing_output",
		"development_repository_identity_allowed_in_public_facing_output",
		"local_absolute_path_allowed_in_public_facing_output",
		"installation_identity_allowed_in_public_facing_output",
		"public_snapshot_authorized",
		"workflow_job_check_artifact_identity_allowed_in_public_facing_output",
	} {
		if value, ok := contract.PublicReleaseBoundary[key].(bool); !ok || value {
			t.Fatalf("public-release boundary widened: %s", key)
		}
	}
	if contract.PublicReleaseBoundary["required_privacy_check"] != "scripts/check_public_privacy.py" {
		t.Fatal("privacy-check identity drifted")
	}

	plan := phasegdx11argumentplan.Build()
	if err := phasegdx11argumentplan.Validate(plan); err != nil {
		t.Fatalf("reviewed plan rejected: %v", err)
	}
	if plan.CurrentEffectiveRuntimeAuthority != "ALL_FALSE" ||
		plan.DirectActionAuthorized ||
		plan.ActionPerformed ||
		plan.SyntheticTraceAuthorized ||
		plan.RuntimeMeasurementAuthorized ||
		plan.Event182Authorized {
		t.Fatal("deterministic plan widened authority")
	}

	script := pgdxapRead(t, root, pgdxapScript)
	if len(script) != pgdxapScriptBytes {
		t.Fatalf("script bytes = %d, want %d", len(script), pgdxapScriptBytes)
	}
	digest := sha256.Sum256(script)
	if strings.ToUpper(hex.EncodeToString(digest[:])) != pgdxapScriptSHA256 {
		t.Fatal("script SHA-256 drifted")
	}
	for index, value := range script {
		if value > 127 {
			t.Fatalf("script is not ASCII-only at byte %d", index)
		}
	}
	scriptText := string(script)
	for _, marker := range []string{
		"$positiveArguments = @('profile', '--trace=dx11', '--help')",
		"$controlArguments = @('profile', '--trace=modops-invalid-trace-token', '--help')",
		"Raw command output is never persisted.",
		"trace_capture_requested                  = $false",
		"synthetic_trace_authorized               = $false",
		"runtime_measurement_authorized            = $false",
		"event182_authorized                      = $false",
	} {
		if !strings.Contains(scriptText, marker) {
			t.Fatalf("script missing marker %q", marker)
		}
	}
	for _, prohibited := range []string{"Start-Process", "Invoke-WebRequest", "Invoke-RestMethod", "bitsadmin", "curl.exe", "SkyrimSE.exe", "ModOrganizer.exe", "skse64_loader.exe"} {
		if strings.Contains(scriptText, prohibited) {
			t.Fatalf("script contains prohibited marker %q", prohibited)
		}
	}

	var registry struct {
		SafetyBoundary json.RawMessage `json:"safety_boundary"`
		Event182       struct {
			Allocated        bool `json:"allocated"`
			Authorized       bool `json:"authorized"`
			Executed         bool `json:"executed"`
			ImpliedNextEvent bool `json:"implied_next_event"`
		} `json:"event182"`
	}
	pgdxapReadJSON(t, root, pgdxapRegistry, &registry)
	active, err := effectiveauthority.DecodeStrict(registry.SafetyBoundary)
	if err != nil || !effectiveauthority.AllFalse(active) {
		t.Fatalf("active registry authority is not exact all-false: %v", err)
	}
	if registry.Event182.Allocated || registry.Event182.Authorized || registry.Event182.Executed || registry.Event182.ImpliedNextEvent {
		t.Fatal("Event182 must remain unallocated and unauthorized")
	}

	pred := pgdxapRead(t, root, pgdxapPredReceipt)
	if len(pred) != pgdxapPredBytes {
		t.Fatalf("predecessor bytes = %d, want %d", len(pred), pgdxapPredBytes)
	}
	predDigest := sha256.Sum256(pred)
	if strings.ToUpper(hex.EncodeToString(predDigest[:])) != pgdxapPredSHA256 {
		t.Fatal("predecessor receipt SHA-256 drifted")
	}
	var predIdentity struct {
		SchemaVersion string `json:"schema_version"`
		Scope         string `json:"scope"`
	}
	if err := json.Unmarshal(pred, &predIdentity); err != nil {
		t.Fatal(err)
	}
	if predIdentity.SchemaVersion != "modops.post-event181-phase-g-d3d11-help-query-admission-validation-receipt.v1" ||
		predIdentity.Scope != "DEVELOPMENT_ONLY_POST_EVENT181_PHASE_G_D3D11_HELP_QUERY_ADMISSION_V1" {
		t.Fatal("predecessor receipt identity drifted")
	}

	documentation := string(pgdxapRead(t, root, pgdxapDocument))
	for _, marker := range []string{"`profile --trace=dx11 --help`", "`DX11_ARGUMENT_ACCEPTED`", "`READY_FOR_SEPARATE_LOCAL_EVIDENCE_COLLECTION`", "`scripts/check_public_privacy.py`"} {
		if !strings.Contains(documentation, marker) {
			t.Fatalf("documentation missing marker %q", marker)
		}
	}
	privatePattern := regexp.MustCompile(`(?i)([a-z]:\\|/home/|/users/|github\.com/|serviceprofiles|networkservice|begin [a-z ]*private key|api[_-]?key\s*[:=]|password\s*[:=])`)
	if privatePattern.MatchString(documentation) {
		t.Fatal("public-safe documentation contains prohibited private data")
	}

	workflow := string(pgdxapRead(t, root, pgdxapWorkflow))
	for _, marker := range []string{"upload: never", "go test -race -count=1 ./...", "SCRIPT_EXECUTED_DURING_VALIDATION=false", "Parser]::ParseFile", pgdxapScriptSHA256} {
		if !strings.Contains(workflow, marker) {
			t.Fatalf("workflow missing marker %q", marker)
		}
	}
}

func pgdxapRead(t *testing.T, root, path string) []byte {
	t.Helper()
	data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(path)))
	if err != nil {
		t.Fatalf("read %s: %v", path, err)
	}
	return data
}

func pgdxapReadJSON(t *testing.T, root, path string, value any) {
	t.Helper()
	if err := json.Unmarshal(pgdxapRead(t, root, path), value); err != nil {
		t.Fatalf("decode %s: %v", path, err)
	}
}
