package projectgovernance

import (
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"sort"
	"strings"
	"testing"
)

const (
	event178V1ContractPath    = "config/event178-mcm-config-adapter-engine-allocation-governance-v1-contract.json"
	event178V1ReceiptPath     = "config/event178-mcm-config-adapter-engine-allocation-governance-v1-validation-receipt.json"
	event178V1WorkflowPath    = ".github/workflows/pr-event178-mcm-config-adapter-engine-allocation-v1-self-hosted-validation.yml"
	event178V1TestPath        = "internal/projectgovernance/event178_mcm_config_adapter_engine_allocation_v1_test.go"
	event178V1PredecessorPath = "config/event177-phase-c-to-phase-d-non-overlap-determination-v1-validation-receipt.json"
	event178V1TrackID         = "event178-mcm-config-adapter-engine-phase-d"
	event178V1Scope           = "DEVELOPMENT_ONLY_EVENT178_MCM_CONFIG_ADAPTER_ENGINE_PHASE_D_MACHINE_ALLOCATION_V1"
)

type event178V1Contract struct {
	SchemaVersion                            string                        `json:"schema_version"`
	Event                                    int                           `json:"event"`
	ParentEvent                              int                           `json:"parent_event"`
	Scope                                    string                        `json:"scope"`
	DevelopmentOnly                          bool                          `json:"development_only"`
	PlanningOnly                             bool                          `json:"planning_only"`
	ModelOnly                                bool                          `json:"model_only"`
	ProductionScopeIncluded                  bool                          `json:"production_scope_included"`
	TrackID                                  string                        `json:"track_id"`
	FirstEvent                               int                           `json:"first_event"`
	LastEvent                                int                           `json:"last_event"`
	NextUnallocatedEvent                     int                           `json:"next_unallocated_event"`
	ScopeApprovedForDevelopmentAllocation    bool                          `json:"scope_approved_for_development_allocation"`
	PhaseDOnly                               bool                          `json:"phase_d_only"`
	ScopeNonOverlapReceiptPath               string                        `json:"scope_non_overlap_receipt_path"`
	PhaseBRealLocalCapabilityEvidenceStatus  string                        `json:"phase_b_real_local_capability_evidence_status"`
	PhaseBRuntimeEvidenceSubstitutionAllowed bool                          `json:"phase_b_runtime_evidence_substitution_allowed"`
	PhaseCRuntimeEvidenceStatus              string                        `json:"phase_c_runtime_evidence_status"`
	PhaseDRuntimeEvidenceDefault             string                        `json:"phase_d_runtime_evidence_default"`
	PhaseDModelScope                         string                        `json:"phase_d_model_scope"`
	PhaseDConsumesRealPhaseBCapability       bool                          `json:"phase_d_consumes_real_phase_b_capability_evidence"`
	PhaseDRuntimeUIOrWriteAuthorityGranted   bool                          `json:"phase_d_runtime_ui_or_write_authority_granted"`
	AdapterLadder                            []string                      `json:"adapter_ladder"`
	RequiredSemantics                        []string                      `json:"required_semantics"`
	ProhibitedActions                        []string                      `json:"prohibited_actions"`
	StrictUnknownFieldRejectionRequired      bool                          `json:"strict_unknown_field_rejection_required"`
	DuplicateKeyRejectionRequired            bool                          `json:"duplicate_key_rejection_required"`
	CanonicalInputOrderRequired              bool                          `json:"canonical_input_order_required"`
	ContiguousRangesRequired                 bool                          `json:"contiguous_ranges_required"`
	FullRepositoryRegressionRequired         bool                          `json:"full_repository_regression_required"`
	GoModVerifyRequired                      bool                          `json:"go_mod_verify_required"`
	GoVetRequired                            bool                          `json:"go_vet_required"`
	UTF8SecretScanRequired                   bool                          `json:"utf8_secret_scan_required"`
	UTF16SecretScanRequired                  bool                          `json:"utf16_secret_scan_required"`
	ReproducibleWindowsRequired              bool                          `json:"reproducible_windows_runtime_identity_required"`
	ReadOnlyHardwareRequired                 bool                          `json:"read_only_hardware_validation_required"`
	SelfHostedCodeQLSARIFRequired            bool                          `json:"self_hosted_codeql_sarif_required"`
	WorkflowPath                             string                        `json:"workflow_path"`
	RegistryPath                             string                        `json:"registry_path"`
	RegistryTestPath                         string                        `json:"registry_test_path"`
	AllocationTestPath                       string                        `json:"allocation_test_path"`
	ReceiptBinding                           event178V1ReceiptBinding      `json:"receipt_binding"`
	PublicReleaseBoundary                    event176PublicReleaseBoundary `json:"public_release_boundary"`
	SafetyBoundary                           event176SafetyBoundary        `json:"safety_boundary"`
}

type event178V1ReceiptBinding struct {
	ReceiptPath                                string `json:"receipt_path"`
	Algorithm                                  string `json:"algorithm"`
	ReceiptMayNotBindItself                    bool   `json:"receipt_may_not_bind_itself"`
	ImplementationBytesBoundToPreReceiptHead   bool   `json:"implementation_bytes_bound_to_pre_receipt_head"`
	IndependentReceiptHeadRevalidationRequired bool   `json:"independent_receipt_head_revalidation_required"`
	CommitOrWorkflowIDsPersistedInReceipt      bool   `json:"commit_or_workflow_ids_persisted_in_receipt"`
}

type event178V1Receipt struct {
	SchemaVersion                                          string                        `json:"schema_version"`
	Event                                                  int                           `json:"event"`
	ParentEvent                                            int                           `json:"parent_event"`
	Scope                                                  string                        `json:"scope"`
	DevelopmentOnly                                        bool                          `json:"development_only"`
	PlanningOnly                                           bool                          `json:"planning_only"`
	ModelOnly                                              bool                          `json:"model_only"`
	ProductionScopeIncluded                                bool                          `json:"production_scope_included"`
	Status                                                 string                        `json:"status"`
	NonSelfValidatingReceipt                               bool                          `json:"non_self_validating_receipt"`
	ImplementationValidationCompletedBeforeReceiptCreation bool                          `json:"implementation_validation_completed_before_receipt_creation"`
	ReceiptCommitValidatesItself                           bool                          `json:"receipt_commit_validates_itself"`
	ReceiptContainingHeadRequiresIndependentRevalidation   bool                          `json:"receipt_containing_head_requires_independent_revalidation"`
	ImplementationFileSHA256                               map[string]string             `json:"implementation_file_sha256"`
	ValidationLanes                                        map[string]any                `json:"validation_lanes"`
	PublicReleaseBoundary                                  event176PublicReleaseBoundary `json:"public_release_boundary"`
	SafetyBoundary                                         event176SafetyBoundary        `json:"safety_boundary"`
}

func TestEvent178MCMConfigAdapterEngineAllocationV1ContractAndOptionalReceiptIntegrity(t *testing.T) {
	root := repositoryRoot(t)
	contractRaw := event175ReadFile(t, root, event178V1ContractPath)
	event175AssertPublicFacingPrivacyShape(t, contractRaw)
	var contract event178V1Contract
	event175DecodeStrictJSON(t, contractRaw, &contract)

	if contract.SchemaVersion != "modops.event178-mcm-config-adapter-engine-allocation-governance-contract.v1" || contract.Event != 178 || contract.ParentEvent != 177 || contract.Scope != event178V1Scope || !contract.DevelopmentOnly || !contract.PlanningOnly || !contract.ModelOnly || contract.ProductionScopeIncluded {
		t.Fatal("Event178 V1 contract identity or authority boundary drifted")
	}
	if contract.TrackID != event178V1TrackID || contract.FirstEvent != 178 || contract.LastEvent != 178 || contract.NextUnallocatedEvent != 179 || !contract.ScopeApprovedForDevelopmentAllocation || !contract.PhaseDOnly {
		t.Fatal("Event178 V1 allocation range or phase binding drifted")
	}
	if contract.ScopeNonOverlapReceiptPath != event178V1PredecessorPath || contract.PhaseBRealLocalCapabilityEvidenceStatus != "OUTSTANDING_NOT_SUBSTITUTED" || contract.PhaseBRuntimeEvidenceSubstitutionAllowed || contract.PhaseCRuntimeEvidenceStatus != "RUNTIME_UNKNOWN" || contract.PhaseDRuntimeEvidenceDefault != "RUNTIME_UNKNOWN" || contract.PhaseDModelScope != "SYNTHETIC_ISOLATED_ONLY" || contract.PhaseDConsumesRealPhaseBCapability || contract.PhaseDRuntimeUIOrWriteAuthorityGranted {
		t.Fatal("Event178 V1 evidence or authority sequencing drifted")
	}
	wantLadder := []string{"OFFLINE_FILES", "DOCUMENTED_PAPYRUS_MODEVENT_API", "REVIEWED_MCM_PLAYBACK", "STATE_AWARE_UI_AUTOMATION"}
	if !reflect.DeepEqual(contract.AdapterLadder, wantLadder) {
		t.Fatal("Event178 V1 adapter ladder drifted")
	}
	wantSemantics := []string{"adapter_classification", "deterministic_precedence_and_fallback", "exact_mod_plugin_script_menu_runtime_identity_preconditions", "observable_postcondition_required", "idempotency_and_replay_rules", "fail_closed_runtime_unknown", "fail_closed_automation_gap"}
	if !reflect.DeepEqual(contract.RequiredSemantics, wantSemantics) {
		t.Fatal("Event178 V1 required semantics drifted")
	}
	wantProhibited := []string{"PAPYRUS_CALL", "MODEVENT_CALL", "DOCUMENTED_API_CALL", "MCM_PLAYBACK", "UI_AUTOMATION", "CONFIG_WRITE"}
	if !reflect.DeepEqual(contract.ProhibitedActions, wantProhibited) {
		t.Fatal("Event178 V1 prohibited actions drifted")
	}
	for name, required := range map[string]bool{
		"strict unknown fields": contract.StrictUnknownFieldRejectionRequired,
		"duplicate keys":        contract.DuplicateKeyRejectionRequired,
		"canonical input order": contract.CanonicalInputOrderRequired,
		"contiguous ranges":     contract.ContiguousRangesRequired,
		"full regressions":      contract.FullRepositoryRegressionRequired,
		"go mod verify":         contract.GoModVerifyRequired,
		"go vet":                contract.GoVetRequired,
		"UTF-8 secret scan":     contract.UTF8SecretScanRequired,
		"UTF-16 secret scan":    contract.UTF16SecretScanRequired,
		"reproducible Windows":  contract.ReproducibleWindowsRequired,
		"read-only hardware":    contract.ReadOnlyHardwareRequired,
		"CodeQL SARIF":          contract.SelfHostedCodeQLSARIFRequired,
	} {
		if !required {
			t.Fatalf("Event178 V1 required validation property is false: %s", name)
		}
	}
	if contract.WorkflowPath != event178V1WorkflowPath || contract.RegistryPath != registryPath || contract.RegistryTestPath != registryTestPath || contract.AllocationTestPath != event178V1TestPath {
		t.Fatal("Event178 V1 path binding drifted")
	}
	binding := contract.ReceiptBinding
	if binding.ReceiptPath != event178V1ReceiptPath || binding.Algorithm != "SHA-256" || !binding.ReceiptMayNotBindItself || !binding.ImplementationBytesBoundToPreReceiptHead || !binding.IndependentReceiptHeadRevalidationRequired || binding.CommitOrWorkflowIDsPersistedInReceipt {
		t.Fatal("Event178 V1 receipt binding policy drifted")
	}
	event176RequireClosedPublicBoundary(t, contract.PublicReleaseBoundary)
	event176RequireClosedSafetyBoundary(t, contract.SafetyBoundary)

	for _, raw := range []string{`{"unknown":true}`, `{"event":178,"event":179}`, `{"receipt_binding":{"unknown":true}}`} {
		var decoded event178V1Contract
		if err := decodeStrictJSON([]byte(raw), &decoded); err == nil {
			t.Fatalf("Event178 V1 contract accepted noncanonical JSON: %s", raw)
		}
	}

	predIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event178V1PredecessorPath))
	if len(predIntroductions) != 1 {
		t.Fatalf("Event177 determination receipt introduction is not unique: %v", predIntroductions)
	}
	workflowIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event178V1WorkflowPath))
	if len(workflowIntroductions) != 1 {
		t.Fatalf("Event178 V1 routing workflow introduction is not unique: %v", workflowIntroductions)
	}
	routingCommit := workflowIntroductions[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routingCommit))
	if len(routingParents) != 2 || routingParents[1] != predIntroductions[0] {
		t.Fatal("Event178 V1 routing is not a direct child of the Event177 determination receipt")
	}
	routingDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predIntroductions[0], routingCommit))
	if len(routingDelta) != 1 || routingDelta[0] != event178V1WorkflowPath {
		t.Fatalf("Event178 V1 routing is not workflow-only: %v", routingDelta)
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", routingCommit, "HEAD")

	bindingRef := "HEAD"
	introductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event178V1ReceiptPath))
	if len(introductions) > 1 {
		t.Fatalf("Event178 V1 allocation receipt introductions: %v", introductions)
	}
	if len(introductions) == 1 {
		parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", introductions[0]))
		if len(parents) != 2 {
			t.Fatal("Event178 V1 allocation receipt must have exactly one parent")
		}
		bindingRef = parents[1]
		gitOutput(t, root, "merge-base", "--is-ancestor", introductions[0], "HEAD")
	}

	var historicalRegistry projectEventRegistry
	event175DecodeStrictJSON(t, event176GitFileBytes(t, root, bindingRef, registryPath), &historicalRegistry)
	if historicalRegistry.LatestValidatedEvent != 172 || historicalRegistry.HistoricalEventRange.LastEvent != 172 || len(historicalRegistry.ActiveAllocations) != 6 || historicalRegistry.NextUnallocatedEvent != 179 || historicalRegistry.SafetyBoundary.anyAuthorized() {
		t.Fatal("Event178 V1 historical implementation registry allocation state drifted")
	}
	allocation := historicalRegistry.ActiveAllocations[5]
	if allocation.TrackID != event178V1TrackID || allocation.FirstEvent != 178 || allocation.LastEvent != 178 {
		t.Fatal("Event178 V1 historical registry allocation is not exact")
	}

	var currentRegistry projectEventRegistry
	strictJSONFile(t, filepath.Join(root, filepath.FromSlash(registryPath)), &currentRegistry)
	if currentRegistry.LatestValidatedEvent != 172 || currentRegistry.HistoricalEventRange.LastEvent != 172 || len(currentRegistry.ActiveAllocations) < 6 || currentRegistry.NextUnallocatedEvent < 179 || currentRegistry.SafetyBoundary.anyAuthorized() {
		t.Fatal("Event178 V1 descendant registry continuity drifted")
	}
	currentAllocation := currentRegistry.ActiveAllocations[5]
	if currentAllocation.TrackID != event178V1TrackID || currentAllocation.FirstEvent != 178 || currentAllocation.LastEvent != 178 {
		t.Fatal("Event178 V1 descendant registry lost exact allocation identity")
	}

	receiptFile := filepath.Join(root, filepath.FromSlash(event178V1ReceiptPath))
	receiptRaw, err := os.ReadFile(receiptFile)
	if errors.Is(err, os.ErrNotExist) {
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	event175AssertPublicFacingPrivacyShape(t, receiptRaw)
	var receipt event178V1Receipt
	event175DecodeStrictJSON(t, receiptRaw, &receipt)
	if receipt.SchemaVersion != "modops.event178-mcm-config-adapter-engine-allocation-governance-validation-receipt.v1" || receipt.Event != 178 || receipt.ParentEvent != 177 || receipt.Scope != event178V1Scope || !receipt.DevelopmentOnly || !receipt.PlanningOnly || !receipt.ModelOnly || receipt.ProductionScopeIncluded || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceiptCreation || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptContainingHeadRequiresIndependentRevalidation {
		t.Fatal("Event178 V1 allocation receipt identity or sequencing drifted")
	}
	event176RequireClosedPublicBoundary(t, receipt.PublicReleaseBoundary)
	event176RequireClosedSafetyBoundary(t, receipt.SafetyBoundary)

	wantReceiptPaths := []string{event178V1WorkflowPath, event178V1PredecessorPath, registryPath, registryTestPath, event178V1TestPath, event178V1ContractPath}
	sort.Strings(wantReceiptPaths)
	if got := event175SortedKeys(receipt.ImplementationFileSHA256); !reflect.DeepEqual(got, wantReceiptPaths) {
		t.Fatalf("Event178 V1 receipt file set = %#v, want %#v", got, wantReceiptPaths)
	}
	if _, selfBound := receipt.ImplementationFileSHA256[event178V1ReceiptPath]; selfBound {
		t.Fatal("Event178 V1 allocation receipt may not bind itself")
	}
	for _, path := range wantReceiptPaths {
		hash, ok := receipt.ImplementationFileSHA256[path]
		if !ok || !event175ValidSHA256(hash) || event175SHA256(event176GitFileBytes(t, root, bindingRef, path)) != hash {
			t.Fatalf("Event178 V1 implementation byte binding drifted: %s", path)
		}
	}
	for _, lane := range []string{"exact_head_checkout", "scheme_b_isolation", "event177_phase_c_to_phase_d_non_overlap_receipt_continuity", "canonical_formatting", "go_mod_verify", "full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan", "event178_phase_d_v1_machine_allocation", "legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif"} {
		if receipt.ValidationLanes[lane] != "PASS" {
			t.Fatalf("Event178 V1 receipt lane is not PASS: %s", lane)
		}
	}
	if receipt.ValidationLanes["phase_b_real_local_capability_evidence"] != "OUTSTANDING_NOT_SUBSTITUTED" || receipt.ValidationLanes["phase_c_runtime_evidence"] != "RUNTIME_UNKNOWN" || receipt.ValidationLanes["phase_d_runtime_evidence"] != "RUNTIME_UNKNOWN" || receipt.ValidationLanes["phase_d_model_scope"] != "SYNTHETIC_ISOLATED_ONLY" || receipt.ValidationLanes["runtime_ui_or_write_authority_granted"] != false || receipt.ValidationLanes["windows_race"] != "DEFERRED_NO_GCC" || receipt.ValidationLanes["windows_race_tests_executed"] != false || receipt.ValidationLanes["windows_race_pass_claimed"] != false {
		t.Fatal("Event178 V1 evidence classification is untruthful")
	}

	receiptCommit := introductions[0]
	changed := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptCommit))
	if len(changed) != 1 || changed[0] != event178V1ReceiptPath {
		t.Fatalf("Event178 V1 allocation receipt is not receipt-only: %v", changed)
	}
	if event175SHA256(event176GitFileBytes(t, root, receiptCommit, event178V1ReceiptPath)) != event175SHA256(receiptRaw) {
		t.Fatal("Event178 V1 allocation receipt bytes changed after introduction")
	}
}
