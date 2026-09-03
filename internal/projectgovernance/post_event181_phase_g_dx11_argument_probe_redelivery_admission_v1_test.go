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
	"skyrimmodops/supervisor/internal/phasegdx11argumentadmission"
)

const (
	pgdxraContract       = "config/post-event181-phase-g-dx11-argument-probe-redelivery-admission-v1-contract.json"
	pgdxraEvidence       = "private-evidence/phase-g/nsight-systems-dx11-argument-probe-redelivery-v1.json"
	pgdxraDocument       = "docs/PHASE_G_DX11_ARGUMENT_PROBE_REDELIVERY_ADMISSION.md"
	pgdxraRegistry       = "config/project-event-registry.json"
	pgdxraWorkflow       = ".github/workflows/pr-post-event181-phase-g-dx11-argument-probe-redelivery-admission-v1-self-hosted-validation.yml"
	pgdxraPredReceipt    = "config/post-event181-phase-g-dx11-argument-acceptance-probe-plan-v1-validation-receipt.json"
	pgdxraPredHead       = "ec1096dc52140b500a58952d7219858c47bd156e"
	pgdxraPredBlob       = "2895e217cbf9142c11046f553e8d7aad1a90ca27"
	pgdxraPredSHA256     = "FEB35158C067A3CD2A7E53F0FBC2DB7B7D237A19D201E8C8C2E852AC4CCA25DC"
	pgdxraPredBytes      = 6266
	pgdxraEvidenceSHA256 = "1E45D7336DCAE690EF252A7A2E9A3DF0E7253764D580BD7A5E33871C7657AFDD"
	pgdxraEvidenceBytes  = 1852
)

var pgdxraContractKeys = strings.Fields("schema_version scope status development_only consumes_event_identity predecessor_receipt_head predecessor_receipt_path predecessor_receipt_git_blob_sha1 predecessor_receipt_sha256 predecessor_receipt_bytes private_evidence_path private_evidence_sha256 private_evidence_bytes private_evidence_excluded_from_public_export observed_result decision external_guidance implementation_paths phase_g_runtime_status current_effective_runtime_authority active_policy_modified runtime_capture_performed synthetic_trace_performed runtime_action_authorized action_performed synthetic_trace_authorized runtime_measurement_authorized event182_authorized mod_activation_authorized loot_load_order_apply_authorized formal_profile_write_authorized production_merge_authorized source_promotion_authorized cloud_automatic_invocation_authorized public_release_authorized receipt_only_child_required receipt_head_revalidation_required validation_requirements public_release_boundary")

func TestPostEvent181PhaseGDX11ArgumentProbeRedeliveryAdmissionV1(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	contractBytes := pgdxraRead(t, root, pgdxraContract)
	contract, err := strictRepairObject(contractBytes, pgdxraContractKeys)
	if err != nil {
		t.Fatal(err)
	}

	if strictRepairString(contract, "schema_version") != "modops.post-event181-phase-g-dx11-argument-probe-redelivery-admission-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_PHASE_G_DX11_ARGUMENT_PROBE_REDELIVERY_ADMISSION_V1" ||
		strictRepairString(contract, "status") != phasegdx11argumentadmission.DecisionStatus ||
		!strictRepairBool(contract, "development_only") ||
		strictRepairBool(contract, "consumes_event_identity") {
		t.Fatal("DX11 argument-probe redelivery contract identity drifted")
	}

	if strictRepairString(contract, "predecessor_receipt_head") != pgdxraPredHead ||
		strictRepairString(contract, "predecessor_receipt_path") != pgdxraPredReceipt ||
		strictRepairString(contract, "predecessor_receipt_git_blob_sha1") != pgdxraPredBlob ||
		strictRepairString(contract, "predecessor_receipt_sha256") != pgdxraPredSHA256 ||
		strictRepairString(contract, "private_evidence_path") != pgdxraEvidence ||
		strictRepairString(contract, "private_evidence_sha256") != pgdxraEvidenceSHA256 ||
		strictRepairString(contract, "phase_g_runtime_status") != "PARTIAL_PASS_FAIL_CLOSED_BUDGET_INSTRUMENTATION_GAP" ||
		strictRepairString(contract, "current_effective_runtime_authority") != "ALL_FALSE" {
		t.Fatal("DX11 argument-probe redelivery predecessor, evidence, or status binding drifted")
	}

	var raw struct {
		PredecessorReceiptBytes                 int  `json:"predecessor_receipt_bytes"`
		PrivateEvidenceBytes                    int  `json:"private_evidence_bytes"`
		PrivateEvidenceExcludedFromPublicExport bool `json:"private_evidence_excluded_from_public_export"`
		ObservedResult                          struct {
			Status                   string `json:"status"`
			IdentityContinuity       bool   `json:"identity_continuity"`
			PositiveExitCode         int    `json:"positive_exit_code"`
			NegativeControlExitCode  int    `json:"negative_control_exit_code"`
			OutputHashesEqual        bool   `json:"output_hashes_equal"`
			OutputBytesEqual         bool   `json:"output_bytes_equal"`
			OutputLinesEqual         bool   `json:"output_lines_equal"`
			NoFilesystemDelta        bool   `json:"no_filesystem_delta"`
			WorkspaceRemoved         bool   `json:"workspace_removed"`
			DX11ArgumentAccepted     bool   `json:"dx11_argument_accepted"`
			D3D11CapabilityQualified bool   `json:"d3d11_capability_qualified"`
		} `json:"observed_result"`
		Decision struct {
			Status                                            string `json:"status"`
			HelpPathDidNotDistinguishReviewedAndInvalidTokens bool   `json:"help_path_did_not_distinguish_reviewed_and_invalid_tokens"`
			NegativeCapabilityConclusionAllowed               bool   `json:"negative_capability_conclusion_allowed"`
			RepeatSameHelpProbeRecommended                    bool   `json:"repeat_same_help_probe_recommended"`
			ParserDiscriminationProven                        bool   `json:"parser_discrimination_proven"`
			DX11ArgumentAcceptanceProven                      bool   `json:"dx11_argument_acceptance_proven"`
			D3D11CapabilityQualified                          bool   `json:"d3d11_capability_qualified"`
			ReadyForSyntheticCapabilityProofPlan              bool   `json:"ready_for_synthetic_capability_proof_plan"`
			ReadyForSyntheticTraceExecution                   bool   `json:"ready_for_synthetic_trace_execution"`
			ReadyForRuntimeMeasurementAuthorization           bool   `json:"ready_for_runtime_measurement_authorization"`
			CurrentEffectiveRuntimeAuthority                  string `json:"current_effective_runtime_authority"`
			RuntimeActionAuthorized                           bool   `json:"runtime_action_authorized"`
			ActionPerformed                                   bool   `json:"action_performed"`
			NextRequiredEvidence                              string `json:"next_required_evidence"`
		} `json:"decision"`
		ExternalGuidance struct {
			SourceClass                      string `json:"source_class"`
			ArchiveRelease                   string `json:"archive_release"`
			ArchiveURL                       string `json:"archive_url"`
			Claim                            string `json:"claim"`
			ByteBound                        bool   `json:"byte_bound"`
			AcceptanceRole                   string `json:"acceptance_role"`
			ExactLocalBinaryCapabilityProven bool   `json:"exact_local_binary_capability_proven"`
		} `json:"external_guidance"`
		ImplementationPaths    []string        `json:"implementation_paths"`
		ValidationRequirements map[string]bool `json:"validation_requirements"`
		PublicReleaseBoundary  map[string]any  `json:"public_release_boundary"`
	}
	if err := json.Unmarshal(contractBytes, &raw); err != nil {
		t.Fatal(err)
	}

	if raw.PredecessorReceiptBytes != pgdxraPredBytes ||
		raw.PrivateEvidenceBytes != pgdxraEvidenceBytes ||
		!raw.PrivateEvidenceExcludedFromPublicExport {
		t.Fatal("DX11 argument-probe redelivery byte or public-export binding drifted")
	}

	if raw.ObservedResult.Status != phasegdx11argumentadmission.EvidenceStatus ||
		!raw.ObservedResult.IdentityContinuity ||
		raw.ObservedResult.PositiveExitCode != 1 ||
		raw.ObservedResult.NegativeControlExitCode != 1 ||
		!raw.ObservedResult.OutputHashesEqual ||
		!raw.ObservedResult.OutputBytesEqual ||
		!raw.ObservedResult.OutputLinesEqual ||
		!raw.ObservedResult.NoFilesystemDelta ||
		!raw.ObservedResult.WorkspaceRemoved ||
		raw.ObservedResult.DX11ArgumentAccepted ||
		raw.ObservedResult.D3D11CapabilityQualified {
		t.Fatal("observed inconclusive parser result drifted")
	}

	if raw.Decision.Status != phasegdx11argumentadmission.DecisionStatus ||
		!raw.Decision.HelpPathDidNotDistinguishReviewedAndInvalidTokens ||
		raw.Decision.NegativeCapabilityConclusionAllowed ||
		raw.Decision.RepeatSameHelpProbeRecommended ||
		raw.Decision.ParserDiscriminationProven ||
		raw.Decision.DX11ArgumentAcceptanceProven ||
		raw.Decision.D3D11CapabilityQualified ||
		!raw.Decision.ReadyForSyntheticCapabilityProofPlan ||
		raw.Decision.ReadyForSyntheticTraceExecution ||
		raw.Decision.ReadyForRuntimeMeasurementAuthorization ||
		raw.Decision.CurrentEffectiveRuntimeAuthority != "ALL_FALSE" ||
		raw.Decision.RuntimeActionAuthorized ||
		raw.Decision.ActionPerformed ||
		raw.Decision.NextRequiredEvidence != phasegdx11argumentadmission.NextDevelopmentCheckpoint {
		t.Fatal("redelivery admission decision drifted")
	}

	if raw.ExternalGuidance.SourceClass != "OFFICIAL_VENDOR_ARCHIVE" ||
		raw.ExternalGuidance.ArchiveRelease != "2026.1" ||
		raw.ExternalGuidance.ArchiveURL != "https://archive.docs.nvidia.com/nsight-systems/2026.1/UserGuide/index.html" ||
		raw.ExternalGuidance.Claim != "DX11_IS_LISTED_AS_AN_NSYS_PROFILE_TRACE_SELECTOR" ||
		raw.ExternalGuidance.ByteBound ||
		raw.ExternalGuidance.AcceptanceRole != "PLANNING_GUIDANCE_ONLY" ||
		raw.ExternalGuidance.ExactLocalBinaryCapabilityProven {
		t.Fatal("external planning-guidance boundary drifted")
	}

	wantPaths := []string{
		"cmd/modops-phase-g-dx11-argument-probe-admission/main.go",
		"config/post-event181-phase-g-dx11-argument-probe-redelivery-admission-v1-contract.json",
		"docs/PHASE_G_DX11_ARGUMENT_PROBE_REDELIVERY_ADMISSION.md",
		"internal/phasegdx11argumentadmission/admission.go",
		"internal/phasegdx11argumentadmission/admission_test.go",
		"internal/projectgovernance/post_event181_phase_g_dx11_argument_probe_redelivery_admission_v1_test.go",
		"private-evidence/phase-g/nsight-systems-dx11-argument-probe-redelivery-v1.json",
	}
	if !reflect.DeepEqual(raw.ImplementationPaths, wantPaths) {
		t.Fatalf("implementation paths drifted: got %v want %v", raw.ImplementationPaths, wantPaths)
	}
	if len(raw.ValidationRequirements) != 26 {
		t.Fatalf("validation requirement cardinality = %d, want 26", len(raw.ValidationRequirements))
	}
	for key, required := range raw.ValidationRequirements {
		if !required {
			t.Fatalf("validation requirement disabled: %s", key)
		}
	}

	for _, key := range []string{
		"active_policy_modified",
		"runtime_capture_performed",
		"synthetic_trace_performed",
		"runtime_action_authorized",
		"action_performed",
		"synthetic_trace_authorized",
		"runtime_measurement_authorized",
		"event182_authorized",
		"mod_activation_authorized",
		"loot_load_order_apply_authorized",
		"formal_profile_write_authorized",
		"production_merge_authorized",
		"source_promotion_authorized",
		"cloud_automatic_invocation_authorized",
		"public_release_authorized",
	} {
		if strictRepairBool(contract, key) {
			t.Fatalf("contract widened prohibited authority or claimed an action: %s", key)
		}
	}
	for _, key := range []string{"receipt_only_child_required", "receipt_head_revalidation_required"} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("required sequencing control disabled: %s", key)
		}
	}

	evidence := pgdxraRead(t, root, pgdxraEvidence)
	if len(evidence) != pgdxraEvidenceBytes {
		t.Fatalf("private evidence bytes = %d, want %d", len(evidence), pgdxraEvidenceBytes)
	}
	evidenceDigest := sha256.Sum256(evidence)
	if strings.ToUpper(hex.EncodeToString(evidenceDigest[:])) != pgdxraEvidenceSHA256 {
		t.Fatal("private DX11 argument-probe evidence SHA-256 drifted")
	}
	decision, err := phasegdx11argumentadmission.AdmitBytes(evidence)
	if err != nil {
		t.Fatalf("private DX11 argument-probe evidence was not admitted: %v", err)
	}
	if decision.Status != phasegdx11argumentadmission.DecisionStatus ||
		!decision.IdentityContinuity ||
		decision.ParserDiscriminationProven ||
		decision.DX11ArgumentAcceptanceProven ||
		decision.D3D11CapabilityQualified ||
		!decision.ReadyForSyntheticCapabilityProofPlan ||
		decision.ReadyForSyntheticTraceExecution ||
		decision.ReadyForRuntimeMeasurementAuthorization ||
		decision.CurrentEffectiveRuntimeAuthority != "ALL_FALSE" ||
		decision.RuntimeActionAuthorized ||
		decision.ActionPerformed ||
		decision.NextRequiredEvidence != phasegdx11argumentadmission.NextDevelopmentCheckpoint {
		t.Fatalf("private evidence decision drifted: %+v", decision)
	}

	privatePattern := regexp.MustCompile(`(?i)([a-z]:\\|/home/|/users/|github\.com/|serviceprofiles|networkservice|begin [a-z ]*private key|api[_-]?key\s*[:=]|password\s*[:=]|token\s*[:=])`)
	if privatePattern.Match(evidence) {
		t.Fatal("private evidence contains a prohibited path, account, hosting, or secret pattern")
	}

	predReceipt := pgdxraRead(t, root, pgdxraPredReceipt)
	if len(predReceipt) != pgdxraPredBytes {
		t.Fatalf("predecessor receipt bytes = %d, want %d", len(predReceipt), pgdxraPredBytes)
	}
	predDigest := sha256.Sum256(predReceipt)
	if strings.ToUpper(hex.EncodeToString(predDigest[:])) != pgdxraPredSHA256 {
		t.Fatal("predecessor receipt SHA-256 drifted")
	}
	var predIdentity struct {
		SchemaVersion string `json:"schema_version"`
		Scope         string `json:"scope"`
	}
	if err := json.Unmarshal(predReceipt, &predIdentity); err != nil {
		t.Fatal(err)
	}
	if predIdentity.SchemaVersion != "modops.post-event181-phase-g-dx11-argument-acceptance-probe-plan-validation-receipt.v1" ||
		predIdentity.Scope != "DEVELOPMENT_ONLY_POST_EVENT181_PHASE_G_DX11_ARGUMENT_ACCEPTANCE_PROBE_PLAN_V1" {
		t.Fatal("predecessor receipt identity drifted")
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
	if err := json.Unmarshal(pgdxraRead(t, root, pgdxraRegistry), &registry); err != nil {
		t.Fatal(err)
	}
	activeBoundary, err := effectiveauthority.DecodeStrict(registry.SafetyBoundary)
	if err != nil || !effectiveauthority.AllFalse(activeBoundary) {
		t.Fatalf("active registry authority is not exact all-false: %v", err)
	}
	if registry.Event182.Allocated || registry.Event182.Authorized || registry.Event182.Executed || registry.Event182.ImpliedNextEvent {
		t.Fatal("Event182 must remain unallocated and unauthorized")
	}

	documentation := string(pgdxraRead(t, root, pgdxraDocument))
	for _, marker := range []string{
		"INCONCLUSIVE_PARSER_BEHAVIOR",
		"planning guidance only",
		"synthetic D3D11 trace-capability proof plan",
		"Current effective runtime authority remains all false.",
		"scripts/check_public_privacy.py",
	} {
		if !strings.Contains(documentation, marker) {
			t.Fatalf("documentation missing marker %q", marker)
		}
	}
	publicPrivatePattern := regexp.MustCompile(`(?i)([a-z]:\\|/home/|/users/|github\.com/|serviceprofiles|networkservice|begin [a-z ]*private key|api[_-]?key\s*[:=]|password\s*[:=]|token\s*[:=])`)
	if publicPrivatePattern.MatchString(documentation) {
		t.Fatal("public-safe documentation contains a prohibited path, account, hosting, or secret pattern")
	}

	workflow := string(pgdxraRead(t, root, pgdxraWorkflow))
	for _, marker := range []string{
		"upload: never",
		"go test -race -count=1 ./...",
		"CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE",
		"SYNTHETIC_TRACE_EXECUTION_AUTHORIZED=false",
	} {
		if !strings.Contains(workflow, marker) {
			t.Fatalf("validation workflow missing marker %q", marker)
		}
	}

	for _, key := range []string{
		"clean_export_without_inherited_git_history_required_before_future_public_snapshot",
		"private_evidence_directory_excluded_from_public_snapshot",
		"privacy_or_secret_finding_fails_closed",
	} {
		value, ok := raw.PublicReleaseBoundary[key].(bool)
		if !ok || !value {
			t.Fatalf("public release boundary requirement disabled: %s", key)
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
		value, ok := raw.PublicReleaseBoundary[key].(bool)
		if !ok || value {
			t.Fatalf("public release boundary widened: %s", key)
		}
	}
	if raw.PublicReleaseBoundary["required_privacy_check"] != "scripts/check_public_privacy.py" {
		t.Fatal("public privacy-check identity drifted")
	}
}

func pgdxraRead(t *testing.T, root, path string) []byte {
	t.Helper()
	data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(path)))
	if err != nil {
		t.Fatalf("read %s: %v", path, err)
	}
	return data
}
