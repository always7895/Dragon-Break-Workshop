package projectgovernance

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"sort"
	"strings"
	"testing"
)

const (
	event176AllocationHardeningContractPath = "config/event176-allocation-evidence-descendant-hardening-v1-contract.json"
	event176AllocationHardeningReceiptPath  = "config/event176-allocation-evidence-descendant-hardening-v1-validation-receipt.json"
	event176AllocationHardeningWorkflowPath = ".github/workflows/pr-event176-allocation-evidence-descendant-hardening-v1-self-hosted-validation.yml"
)

type event176AllocationHardeningContract struct {
	SchemaVersion                      string                        `json:"schema_version"`
	Event                              int                           `json:"event"`
	SuccessorEvent                     int                           `json:"successor_event"`
	Scope                              string                        `json:"scope"`
	DevelopmentOnly                    bool                          `json:"development_only"`
	PlanningOnly                       bool                          `json:"planning_only"`
	ProductionScopeIncluded            bool                          `json:"production_scope_included"`
	PredecessorNonOverlapReceiptPath   string                        `json:"predecessor_non_overlap_receipt_path"`
	PredecessorNonOverlapReceiptSHA256 string                        `json:"predecessor_non_overlap_receipt_sha256"`
	TargetAllocationReceiptPath        string                        `json:"target_allocation_receipt_path"`
	TargetAllocationReceiptSHA256      string                        `json:"target_allocation_receipt_sha256"`
	HistoricalBindingsAtReceiptParent  bool                          `json:"historical_contract_bindings_validate_at_receipt_parent_when_receipt_exists"`
	CurrentHeadDescendsFromReceipt     bool                          `json:"current_head_must_descend_from_receipt_introduction"`
	TargetReceiptBytesImmutable        bool                          `json:"target_receipt_bytes_must_remain_immutable"`
	Event176AllocationIdentityExact    bool                          `json:"event176_allocation_identity_must_remain_exact"`
	DescendantAllocationsAllowed       bool                          `json:"descendant_allocations_after_event176_allowed"`
	NextUnallocatedMayAdvance          bool                          `json:"next_unallocated_event_may_advance_beyond_177"`
	HistoricalRegistrySnapshotRequired bool                          `json:"historical_registry_snapshot_required_on_descendant_head"`
	TestSkipOrReceiptRewriteAllowed    bool                          `json:"test_skip_or_receipt_rewrite_allowed"`
	PhaseBRuntimeEvidenceStatus        string                        `json:"phase_b_runtime_evidence_status"`
	RuntimeEvidenceSubstitutionAllowed bool                          `json:"runtime_evidence_substitution_allowed"`
	PublicReleaseBoundary              event176PublicReleaseBoundary `json:"public_release_boundary"`
	SafetyBoundary                     event176SafetyBoundary        `json:"safety_boundary"`
}

type event176AllocationHardeningReceipt struct {
	SchemaVersion                                          string                        `json:"schema_version"`
	Event                                                  int                           `json:"event"`
	SuccessorEvent                                         int                           `json:"successor_event"`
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

func TestEvent176AllocationEvidenceDescendantHardeningV1ContractAndOptionalReceiptIntegrity(t *testing.T) {
	root := repositoryRoot(t)
	contractRaw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(event176AllocationHardeningContractPath)))
	if err != nil {
		t.Fatal(err)
	}
	event175AssertPublicFacingPrivacyShape(t, contractRaw)
	var contract event176AllocationHardeningContract
	if err := json.Unmarshal(contractRaw, &contract); err != nil {
		t.Fatal(err)
	}
	if contract.SchemaVersion != "modops.event176-allocation-evidence-descendant-hardening-contract.v1" || contract.Event != 176 || contract.SuccessorEvent != 177 || contract.Scope != "DEVELOPMENT_ONLY_EVENT176_ALLOCATION_EVIDENCE_DESCENDANT_HARDENING" || !contract.DevelopmentOnly || !contract.PlanningOnly || contract.ProductionScopeIncluded {
		t.Fatal("Event176 allocation hardening contract identity drifted")
	}
	if !contract.HistoricalBindingsAtReceiptParent || !contract.CurrentHeadDescendsFromReceipt || !contract.TargetReceiptBytesImmutable || !contract.Event176AllocationIdentityExact || !contract.DescendantAllocationsAllowed || !contract.NextUnallocatedMayAdvance || contract.HistoricalRegistrySnapshotRequired || contract.TestSkipOrReceiptRewriteAllowed {
		t.Fatal("Event176 allocation descendant-hardening semantics drifted")
	}
	if contract.PhaseBRuntimeEvidenceStatus != "OUTSTANDING_NOT_SUBSTITUTED" || contract.RuntimeEvidenceSubstitutionAllowed {
		t.Fatal("Event176 hardening substituted unavailable runtime evidence")
	}
	event176RequireClosedPublicBoundary(t, contract.PublicReleaseBoundary)
	event176RequireClosedSafetyBoundary(t, contract.SafetyBoundary)
	for path, want := range map[string]string{
		contract.PredecessorNonOverlapReceiptPath: contract.PredecessorNonOverlapReceiptSHA256,
		contract.TargetAllocationReceiptPath:      contract.TargetAllocationReceiptSHA256,
	} {
		raw, readErr := os.ReadFile(filepath.Join(root, filepath.FromSlash(path)))
		if readErr != nil {
			t.Fatal(readErr)
		}
		sum := sha256.Sum256(raw)
		if strings.ToUpper(hex.EncodeToString(sum[:])) != want {
			t.Fatalf("Event176 hardening bound receipt bytes drifted: %s", path)
		}
	}

	hardenedRaw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(event176AllocationTestPath)))
	if err != nil {
		t.Fatal(err)
	}
	text := string(hardenedRaw)
	for _, marker := range []string{`contractBindingRef := "HEAD"`, `contractBindingRef = receiptParents[1]`, `event176GitFileBytes(t, root, contractBindingRef, path)`, `len(registry.ActiveAllocations) < 4`, `registry.NextUnallocatedEvent < 177`} {
		if !strings.Contains(text, marker) {
			t.Fatalf("Event176 hardened test missing marker %q", marker)
		}
	}
	if strings.Contains(text, `len(registry.ActiveAllocations) != 4 || registry.NextUnallocatedEvent != 177`) {
		t.Fatal("Event176 hardened test retained exact descendant snapshot blocker")
	}

	receiptRaw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(event176AllocationHardeningReceiptPath)))
	if errors.Is(err, os.ErrNotExist) {
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	event175AssertPublicFacingPrivacyShape(t, receiptRaw)
	var receipt event176AllocationHardeningReceipt
	if err := json.Unmarshal(receiptRaw, &receipt); err != nil {
		t.Fatal(err)
	}
	if receipt.SchemaVersion != "modops.event176-allocation-evidence-descendant-hardening-validation-receipt.v1" || receipt.Event != 176 || receipt.SuccessorEvent != 177 || receipt.Scope != contract.Scope || !receipt.DevelopmentOnly || !receipt.PlanningOnly || receipt.ProductionScopeIncluded || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceiptCreation || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptContainingHeadRequiresIndependentRevalidation {
		t.Fatal("Event176 hardening receipt sequencing drifted")
	}
	event176RequireClosedPublicBoundary(t, receipt.PublicReleaseBoundary)
	event176RequireClosedSafetyBoundary(t, receipt.SafetyBoundary)

	wantReceiptPaths := []string{
		event176AllocationHardeningWorkflowPath,
		"config/event176-phase-b-to-phase-c-non-overlap-determination-v1-validation-receipt.json",
		event176AllocationReceiptPath,
		event176AllocationTestPath,
		event176AllocationHardeningContractPath,
		"internal/projectgovernance/event176_allocation_evidence_descendant_hardening_v1_test.go",
	}
	sort.Strings(wantReceiptPaths)
	if got := event175SortedKeys(receipt.ImplementationFileSHA256); !reflect.DeepEqual(got, wantReceiptPaths) {
		t.Fatalf("Event176 hardening receipt file set = %#v, want %#v", got, wantReceiptPaths)
	}
	if _, selfBound := receipt.ImplementationFileSHA256[event176AllocationHardeningReceiptPath]; selfBound {
		t.Fatal("Event176 hardening receipt may not bind itself")
	}
	for _, lane := range []string{"exact_head_checkout", "scheme_b_isolation", "canonical_formatting", "go_mod_verify", "full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan", "event176_allocation_evidence_descendant_hardening", "event176_allocation_receipt_bytes_immutable", "legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif"} {
		if receipt.ValidationLanes[lane] != "PASS" {
			t.Fatalf("Event176 hardening receipt lane not PASS: %s", lane)
		}
	}
	if receipt.ValidationLanes["windows_race"] != "DEFERRED_NO_GCC" || receipt.ValidationLanes["windows_race_tests_executed"] != false || receipt.ValidationLanes["windows_race_pass_claimed"] != false || receipt.ValidationLanes["phase_b_real_local_capability_evidence"] != "OUTSTANDING_NOT_SUBSTITUTED" {
		t.Fatal("Event176 hardening evidence classification is untruthful")
	}

	introductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event176AllocationHardeningReceiptPath))
	if len(introductions) != 1 {
		t.Fatalf("Event176 hardening receipt introductions: %v", introductions)
	}
	receiptCommit := introductions[0]
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptCommit))
	if len(parents) != 2 {
		t.Fatal("Event176 hardening receipt must have exactly one parent")
	}
	implementationParent := parents[1]
	changed := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", implementationParent, receiptCommit))
	if len(changed) != 1 || changed[0] != event176AllocationHardeningReceiptPath {
		t.Fatalf("Event176 hardening receipt is not receipt-only: %v", changed)
	}
	for _, path := range wantReceiptPaths {
		want := receipt.ImplementationFileSHA256[path]
		if !event175ValidSHA256(want) || event175SHA256(event176GitFileBytes(t, root, implementationParent, path)) != want {
			t.Fatalf("Event176 hardening receipt parent binding mismatch: %s", path)
		}
	}
	if gitOutput(t, root, "rev-parse", receiptCommit+":"+event176AllocationHardeningReceiptPath) != gitOutput(t, root, "rev-parse", "HEAD:"+event176AllocationHardeningReceiptPath) {
		t.Fatal("Event176 hardening receipt bytes changed after introduction")
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", receiptCommit, "HEAD")
}
