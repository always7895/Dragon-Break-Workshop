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
	event177V2ContractPath       = "config/event177-unified-runtime-settings-contract-allocation-governance-v2-contract.json"
	event177V2ReceiptPath        = "config/event177-unified-runtime-settings-contract-allocation-governance-v2-validation-receipt.json"
	event177V2WorkflowPath       = ".github/workflows/pr-event177-unified-runtime-settings-contract-allocation-v2-self-hosted-validation.yml"
	event177V2TestPath           = "internal/projectgovernance/event177_unified_runtime_settings_contract_allocation_v2_test.go"
	event177V2PredecessorPath    = "config/event176-allocation-evidence-descendant-hardening-v1-validation-receipt.json"
	event177V2ScopeReceiptPath   = "config/event176-phase-b-to-phase-c-non-overlap-determination-v1-validation-receipt.json"
	event177V2TrackID            = "event177-unified-runtime-settings-contract-phase-c"
	event177V2Scope              = "DEVELOPMENT_ONLY_EVENT177_UNIFIED_RUNTIME_SETTINGS_CONTRACT_PHASE_C_MACHINE_ALLOCATION_V2"
)

type event177V2Contract struct {
	SchemaVersion                                string                        `json:"schema_version"`
	Event                                        int                           `json:"event"`
	ParentEvent                                  int                           `json:"parent_event"`
	Scope                                        string                        `json:"scope"`
	DevelopmentOnly                              bool                          `json:"development_only"`
	PlanningOnly                                 bool                          `json:"planning_only"`
	ProductionScopeIncluded                      bool                          `json:"production_scope_included"`
	TrackID                                      string                        `json:"track_id"`
	FirstEvent                                   int                           `json:"first_event"`
	LastEvent                                    int                           `json:"last_event"`
	NextUnallocatedEvent                         int                           `json:"next_unallocated_event"`
	ScopeApprovedForDevelopmentAllocation        bool                          `json:"scope_approved_for_development_allocation"`
	PhaseCOnly                                   bool                          `json:"phase_c_only"`
	LatestPredecessorHardeningReceiptPath        string                        `json:"latest_predecessor_hardening_receipt_path"`
	LatestPredecessorHardeningReceiptSHA256      string                        `json:"latest_predecessor_hardening_receipt_sha256"`
	ScopeNonOverlapReceiptPath                   string                        `json:"scope_non_overlap_receipt_path"`
	ScopeNonOverlapReceiptSHA256                 string                        `json:"scope_non_overlap_receipt_sha256"`
	PhaseBRealLocalCapabilityEvidenceStatus      string                        `json:"phase_b_real_local_capability_evidence_status"`
	PhaseBLocalProbeRequiredBeforeRuntime        bool                          `json:"phase_b_local_probe_required_before_runtime_qualification"`
	PhaseBRuntimeEvidenceSubstitutionAllowed     bool                          `json:"phase_b_runtime_evidence_substitution_allowed"`
	PhaseCRuntimeEvidenceDefault                 string                        `json:"phase_c_runtime_evidence_default"`
	PhaseCRuntimeOrWriteAuthorityGranted         bool                          `json:"phase_c_runtime_or_write_authority_granted"`
	PhaseCRequiredSemantics                      []string                      `json:"phase_c_required_semantics"`
	LaterRuntimeApplicationRequiresQualification bool                          `json:"later_runtime_application_requires_separate_qualification"`
	StrictUnknownFieldRejectionRequired          bool                          `json:"strict_unknown_field_rejection_required"`
	DuplicateKeyRejectionRequired                bool                          `json:"duplicate_key_rejection_required"`
	CanonicalInputOrderRequired                  bool                          `json:"canonical_input_order_required"`
	ContiguousRangesRequired                     bool                          `json:"contiguous_ranges_required"`
	FullRepositoryRegressionRequired             bool                          `json:"full_repository_regression_required"`
	GoModVerifyRequired                          bool                          `json:"go_mod_verify_required"`
	GoVetRequired                                bool                          `json:"go_vet_required"`
	UTF8SecretScanRequired                       bool                          `json:"utf8_secret_scan_required"`
	UTF16SecretScanRequired                      bool                          `json:"utf16_secret_scan_required"`
	ReproducibleWindowsRequired                  bool                          `json:"reproducible_windows_runtime_identity_required"`
	ReadOnlyHardwareRequired                     bool                          `json:"read_only_hardware_validation_required"`
	SelfHostedCodeQLSARIFRequired                bool                          `json:"self_hosted_codeql_sarif_required"`
	WorkflowPath                                 string                        `json:"workflow_path"`
	RegistryPath                                 string                        `json:"registry_path"`
	RegistryTestPath                             string                        `json:"registry_test_path"`
	AllocationTestPath                           string                        `json:"allocation_test_path"`
	ReceiptBinding                               event177V2ReceiptBinding       `json:"receipt_binding"`
	PublicReleaseBoundary                        event176PublicReleaseBoundary `json:"public_release_boundary"`
	SafetyBoundary                               event176SafetyBoundary        `json:"safety_boundary"`
}

type event177V2ReceiptBinding struct {
	ReceiptPath                                 string `json:"receipt_path"`
	Algorithm                                   string `json:"algorithm"`
	ReceiptMayNotBindItself                     bool   `json:"receipt_may_not_bind_itself"`
	ImplementationBytesBoundToPreReceiptHead    bool   `json:"implementation_bytes_bound_to_pre_receipt_head"`
	IndependentReceiptHeadRevalidationRequired  bool   `json:"independent_receipt_head_revalidation_required"`
	CommitOrWorkflowIDsPersistedInReceipt       bool   `json:"commit_or_workflow_ids_persisted_in_receipt"`
}

type event177V2Receipt struct {
	SchemaVersion                                          string                        `json:"schema_version"`
	Event                                                  int                           `json:"event"`
	ParentEvent                                            int                           `json:"parent_event"`
	Scope                                                  string                        `json:"scope"`
	DevelopmentOnly                                        bool                          `json:"development_only"`
	PlanningOnly                                           bool                          `json:"planning_only"`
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

func TestEvent177UnifiedRuntimeSettingsContractAllocationV2ContractAndOptionalReceiptIntegrity(t *testing.T) {
	root := repositoryRoot(t)
	contractRaw := event175ReadFile(t, root, event177V2ContractPath)
	event175AssertPublicFacingPrivacyShape(t, contractRaw)
	var contract event177V2Contract
	event175DecodeStrictJSON(t, contractRaw, &contract)

	if contract.SchemaVersion != "modops.event177-unified-runtime-settings-contract-allocation-governance-contract.v2" || contract.Event != 177 || contract.ParentEvent != 176 || contract.Scope != event177V2Scope || !contract.DevelopmentOnly || !contract.PlanningOnly || contract.ProductionScopeIncluded {
		t.Fatal("Event177 V2 contract identity or authority boundary drifted")
	}
	if contract.TrackID != event177V2TrackID || contract.FirstEvent != 177 || contract.LastEvent != 177 || contract.NextUnallocatedEvent != 178 || !contract.ScopeApprovedForDevelopmentAllocation || !contract.PhaseCOnly {
		t.Fatal("Event177 V2 allocation range or phase binding drifted")
	}
	if contract.LatestPredecessorHardeningReceiptPath != event177V2PredecessorPath || !event175ValidSHA256(contract.LatestPredecessorHardeningReceiptSHA256) || event175SHA256(event175ReadFile(t, root, event177V2PredecessorPath)) != contract.LatestPredecessorHardeningReceiptSHA256 {
		t.Fatal("Event177 V2 latest predecessor hardening receipt binding drifted")
	}
	if contract.ScopeNonOverlapReceiptPath != event177V2ScopeReceiptPath || !event175ValidSHA256(contract.ScopeNonOverlapReceiptSHA256) || event175SHA256(event175ReadFile(t, root, event177V2ScopeReceiptPath)) != contract.ScopeNonOverlapReceiptSHA256 {
		t.Fatal("Event177 V2 scope non-overlap receipt binding drifted")
	}
	if contract.PhaseBRealLocalCapabilityEvidenceStatus != "OUTSTANDING_NOT_SUBSTITUTED" || !contract.PhaseBLocalProbeRequiredBeforeRuntime || contract.PhaseBRuntimeEvidenceSubstitutionAllowed || contract.PhaseCRuntimeEvidenceDefault != "RUNTIME_UNKNOWN" || contract.PhaseCRuntimeOrWriteAuthorityGranted || !contract.LaterRuntimeApplicationRequiresQualification {
		t.Fatal("Event177 V2 Phase B/Phase C fail-closed sequencing drifted")
	}
	wantSemantics := []string{
		"typed_ini_toml_json_xml",
		"typed_mcm_visual_input_camera_animation_runtime_settings",
		"dependency_dag_and_ordering",
		"value_ranges_and_constraints",
		"persistence_scope",
		"application_phase",
		"effect_boundary",
		"reversibility",
		"readback_and_persistence_verification",
		"exact_before_after_byte_binding",
		"rollback_contract",
		"post_write_seal_contract",
	}
	if !reflect.DeepEqual(contract.PhaseCRequiredSemantics, wantSemantics) {
		t.Fatal("Event177 V2 Phase C required semantics drifted")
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
			t.Fatalf("Event177 V2 required validation property is false: %s", name)
		}
	}
	if contract.WorkflowPath != event177V2WorkflowPath || contract.RegistryPath != registryPath || contract.RegistryTestPath != registryTestPath || contract.AllocationTestPath != event177V2TestPath {
		t.Fatal("Event177 V2 path binding drifted")
	}
	binding := contract.ReceiptBinding
	if binding.ReceiptPath != event177V2ReceiptPath || binding.Algorithm != "SHA-256" || !binding.ReceiptMayNotBindItself || !binding.ImplementationBytesBoundToPreReceiptHead || !binding.IndependentReceiptHeadRevalidationRequired || binding.CommitOrWorkflowIDsPersistedInReceipt {
		t.Fatal("Event177 V2 receipt binding policy drifted")
	}
	event176RequireClosedPublicBoundary(t, contract.PublicReleaseBoundary)
	event176RequireClosedSafetyBoundary(t, contract.SafetyBoundary)

	for _, raw := range []string{
		`{"unknown":true}`,
		`{"event":177,"event":178}`,
		`{"receipt_binding":{"unknown":true}}`,
	} {
		var decoded event177V2Contract
		if err := decodeStrictJSON([]byte(raw), &decoded); err == nil {
			t.Fatalf("Event177 V2 contract accepted noncanonical JSON: %s", raw)
		}
	}

	predIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event177V2PredecessorPath))
	if len(predIntroductions) != 1 {
		t.Fatalf("Event176 latest hardening receipt introduction is not unique: %v", predIntroductions)
	}
	scopeIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event177V2ScopeReceiptPath))
	if len(scopeIntroductions) != 1 {
		t.Fatalf("Event176 Phase B-to-Phase C scope receipt introduction is not unique: %v", scopeIntroductions)
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", scopeIntroductions[0], predIntroductions[0])

	workflowIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event177V2WorkflowPath))
	if len(workflowIntroductions) != 1 {
		t.Fatalf("Event177 V2 routing workflow introduction is not unique: %v", workflowIntroductions)
	}
	routingCommit := workflowIntroductions[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routingCommit))
	if len(routingParents) != 2 || routingParents[1] != predIntroductions[0] {
		t.Fatal("Event177 V2 routing is not a direct child of the latest Event176 hardening receipt")
	}
	routingDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predIntroductions[0], routingCommit))
	if len(routingDelta) != 1 || routingDelta[0] != event177V2WorkflowPath {
		t.Fatalf("Event177 V2 routing is not workflow-only: %v", routingDelta)
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", routingCommit, "HEAD")

	bindingRef := "HEAD"
	introductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event177V2ReceiptPath))
	if len(introductions) > 1 {
		t.Fatalf("Event177 V2 allocation receipt introductions: %v", introductions)
	}
	if len(introductions) == 1 {
		parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", introductions[0]))
		if len(parents) != 2 {
			t.Fatal("Event177 V2 allocation receipt must have exactly one parent")
		}
		bindingRef = parents[1]
		gitOutput(t, root, "merge-base", "--is-ancestor", introductions[0], "HEAD")
	}

	var historicalRegistry projectEventRegistry
	event175DecodeStrictJSON(t, event176GitFileBytes(t, root, bindingRef, registryPath), &historicalRegistry)
	if historicalRegistry.LatestValidatedEvent != 172 || historicalRegistry.HistoricalEventRange.LastEvent != 172 || len(historicalRegistry.ActiveAllocations) != 5 || historicalRegistry.NextUnallocatedEvent != 178 || historicalRegistry.SafetyBoundary.anyAuthorized() {
		t.Fatal("Event177 V2 historical implementation registry allocation state drifted")
	}
	allocation := historicalRegistry.ActiveAllocations[4]
	if allocation.TrackID != event177V2TrackID || allocation.FirstEvent != 177 || allocation.LastEvent != 177 {
		t.Fatal("Event177 V2 historical registry allocation is not exact")
	}

	var currentRegistry projectEventRegistry
	strictJSONFile(t, filepath.Join(root, filepath.FromSlash(registryPath)), &currentRegistry)
	if currentRegistry.LatestValidatedEvent != 172 || currentRegistry.HistoricalEventRange.LastEvent != 172 || len(currentRegistry.ActiveAllocations) < 5 || currentRegistry.NextUnallocatedEvent < 178 || currentRegistry.SafetyBoundary.anyAuthorized() {
		t.Fatal("Event177 V2 descendant registry continuity drifted")
	}
	currentAllocation := currentRegistry.ActiveAllocations[4]
	if currentAllocation.TrackID != event177V2TrackID || currentAllocation.FirstEvent != 177 || currentAllocation.LastEvent != 177 {
		t.Fatal("Event177 V2 descendant registry lost exact allocation identity")
	}

	receiptFile := filepath.Join(root, filepath.FromSlash(event177V2ReceiptPath))
	receiptRaw, err := os.ReadFile(receiptFile)
	if errors.Is(err, os.ErrNotExist) {
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	event175AssertPublicFacingPrivacyShape(t, receiptRaw)
	var receipt event177V2Receipt
	event175DecodeStrictJSON(t, receiptRaw, &receipt)
	if receipt.SchemaVersion != "modops.event177-unified-runtime-settings-contract-allocation-governance-validation-receipt.v2" || receipt.Event != 177 || receipt.ParentEvent != 176 || receipt.Scope != event177V2Scope || !receipt.DevelopmentOnly || !receipt.PlanningOnly || receipt.ProductionScopeIncluded || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceiptCreation || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptContainingHeadRequiresIndependentRevalidation {
		t.Fatal("Event177 V2 allocation receipt identity or sequencing drifted")
	}
	event176RequireClosedPublicBoundary(t, receipt.PublicReleaseBoundary)
	event176RequireClosedSafetyBoundary(t, receipt.SafetyBoundary)

	wantReceiptPaths := []string{
		event177V2WorkflowPath,
		event177V2PredecessorPath,
		event177V2ScopeReceiptPath,
		registryPath,
		registryTestPath,
		event177V2TestPath,
		event177V2ContractPath,
	}
	sort.Strings(wantReceiptPaths)
	if got := event175SortedKeys(receipt.ImplementationFileSHA256); !reflect.DeepEqual(got, wantReceiptPaths) {
		t.Fatalf("Event177 V2 receipt file set = %#v, want %#v", got, wantReceiptPaths)
	}
	if _, selfBound := receipt.ImplementationFileSHA256[event177V2ReceiptPath]; selfBound {
		t.Fatal("Event177 V2 allocation receipt may not bind itself")
	}
	for _, path := range wantReceiptPaths {
		hash, ok := receipt.ImplementationFileSHA256[path]
		if !ok || !event175ValidSHA256(hash) || event175SHA256(event176GitFileBytes(t, root, bindingRef, path)) != hash {
			t.Fatalf("Event177 V2 implementation byte binding drifted: %s", path)
		}
	}
	for _, lane := range []string{"exact_head_checkout", "scheme_b_isolation", "event176_latest_hardening_receipt_continuity", "event176_non_overlap_receipt_continuity", "canonical_formatting", "go_mod_verify", "full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan", "event177_phase_c_v2_machine_allocation", "legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif"} {
		if receipt.ValidationLanes[lane] != "PASS" {
			t.Fatalf("Event177 V2 receipt lane is not PASS: %s", lane)
		}
	}
	if receipt.ValidationLanes["phase_b_real_local_capability_evidence"] != "OUTSTANDING_NOT_SUBSTITUTED" || receipt.ValidationLanes["phase_c_runtime_evidence"] != "RUNTIME_UNKNOWN" || receipt.ValidationLanes["windows_race"] != "DEFERRED_NO_GCC" || receipt.ValidationLanes["windows_race_tests_executed"] != false || receipt.ValidationLanes["windows_race_pass_claimed"] != false {
		t.Fatal("Event177 V2 evidence classification is untruthful")
	}

	receiptCommit := introductions[0]
	changed := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptCommit))
	if len(changed) != 1 || changed[0] != event177V2ReceiptPath {
		t.Fatalf("Event177 V2 allocation receipt is not receipt-only: %v", changed)
	}
	if event175SHA256(event176GitFileBytes(t, root, receiptCommit, event177V2ReceiptPath)) != event175SHA256(receiptRaw) {
		t.Fatal("Event177 V2 allocation receipt bytes changed after introduction")
	}
}
