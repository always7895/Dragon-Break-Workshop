package projectgovernance

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

const (
	event176AllocationHardeningContractPath = "config/event176-allocation-evidence-descendant-hardening-v1-contract.json"
	event176AllocationHardeningReceiptPath  = "config/event176-allocation-evidence-descendant-hardening-v1-validation-receipt.json"
)

type event176AllocationHardeningContract struct {
	SchemaVersion                                      string `json:"schema_version"`
	Event                                              int    `json:"event"`
	SuccessorEvent                                     int    `json:"successor_event"`
	Scope                                              string `json:"scope"`
	DevelopmentOnly                                    bool   `json:"development_only"`
	PlanningOnly                                       bool   `json:"planning_only"`
	ProductionScopeIncluded                            bool   `json:"production_scope_included"`
	PredecessorNonOverlapReceiptPath                   string `json:"predecessor_non_overlap_receipt_path"`
	PredecessorNonOverlapReceiptSHA256                 string `json:"predecessor_non_overlap_receipt_sha256"`
	TargetAllocationReceiptPath                        string `json:"target_allocation_receipt_path"`
	TargetAllocationReceiptSHA256                      string `json:"target_allocation_receipt_sha256"`
	HistoricalBindingsAtReceiptParent                  bool   `json:"historical_contract_bindings_validate_at_receipt_parent_when_receipt_exists"`
	CurrentHeadDescendsFromReceipt                     bool   `json:"current_head_must_descend_from_receipt_introduction"`
	TargetReceiptBytesImmutable                        bool   `json:"target_receipt_bytes_must_remain_immutable"`
	Event176AllocationIdentityExact                    bool   `json:"event176_allocation_identity_must_remain_exact"`
	DescendantAllocationsAllowed                       bool   `json:"descendant_allocations_after_event176_allowed"`
	NextUnallocatedMayAdvance                          bool   `json:"next_unallocated_event_may_advance_beyond_177"`
	HistoricalRegistrySnapshotRequired                 bool   `json:"historical_registry_snapshot_required_on_descendant_head"`
	TestSkipOrReceiptRewriteAllowed                    bool   `json:"test_skip_or_receipt_rewrite_allowed"`
	PhaseBRuntimeEvidenceStatus                        string `json:"phase_b_runtime_evidence_status"`
	RuntimeEvidenceSubstitutionAllowed                 bool   `json:"runtime_evidence_substitution_allowed"`
}

type event176AllocationHardeningReceipt struct {
	SchemaVersion                                          string            `json:"schema_version"`
	Event                                                  int               `json:"event"`
	SuccessorEvent                                         int               `json:"successor_event"`
	Scope                                                  string            `json:"scope"`
	DevelopmentOnly                                        bool              `json:"development_only"`
	Status                                                 string            `json:"status"`
	NonSelfValidatingReceipt                               bool              `json:"non_self_validating_receipt"`
	ImplementationValidationCompletedBeforeReceiptCreation bool              `json:"implementation_validation_completed_before_receipt_creation"`
	ReceiptCommitValidatesItself                           bool              `json:"receipt_commit_validates_itself"`
	ReceiptContainingHeadRequiresIndependentRevalidation   bool              `json:"receipt_containing_head_requires_independent_revalidation"`
	ImplementationFileSHA256                               map[string]string `json:"implementation_file_sha256"`
	ValidationLanes                                        map[string]any    `json:"validation_lanes"`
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
	if receipt.SchemaVersion != "modops.event176-allocation-evidence-descendant-hardening-validation-receipt.v1" || receipt.Event != 176 || receipt.SuccessorEvent != 177 || receipt.Scope != contract.Scope || !receipt.DevelopmentOnly || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceiptCreation || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptContainingHeadRequiresIndependentRevalidation {
		t.Fatal("Event176 hardening receipt sequencing drifted")
	}
	for _, lane := range []string{"exact_head_checkout", "scheme_b_isolation", "canonical_formatting", "go_mod_verify", "full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan", "event176_allocation_evidence_descendant_hardening", "event176_allocation_receipt_bytes_immutable", "legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif"} {
		if receipt.ValidationLanes[lane] != "PASS" {
			t.Fatalf("Event176 hardening receipt lane not PASS: %s", lane)
		}
	}
	if receipt.ValidationLanes["windows_race"] != "DEFERRED_NO_GCC" || receipt.ValidationLanes["windows_race_tests_executed"] != false || receipt.ValidationLanes["windows_race_pass_claimed"] != false || receipt.ValidationLanes["phase_b_real_local_capability_evidence"] != "OUTSTANDING_NOT_SUBSTITUTED" {
		t.Fatal("Event176 hardening evidence classification is untruthful")
	}
}
