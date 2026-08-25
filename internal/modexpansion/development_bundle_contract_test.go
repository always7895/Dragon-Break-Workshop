package modexpansion

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strings"
	"testing"
)

type developmentBundleContractFile struct {
	GitBlobSHA string `json:"git_blob_sha"`
}

type developmentBundlePublicReleaseBoundary struct {
	PublicSnapshotAuthorized                                    bool   `json:"public_snapshot_authorized"`
	CleanExportWithoutInheritedGitHistoryRequiredBeforeSnapshot bool   `json:"clean_export_without_inherited_git_history_required_before_future_public_snapshot"`
	RequiredPrivacyCheck                                        string `json:"required_privacy_check"`
	PrivacyOrSecretFindingFailsClosed                           bool   `json:"privacy_or_secret_finding_fails_closed"`
}

type developmentBundleContract struct {
	SchemaVersion                                     string                                   `json:"schema_version"`
	Event                                             int                                      `json:"event"`
	ParentEvent                                       int                                      `json:"parent_event"`
	DevelopmentOnly                                   bool                                     `json:"development_only"`
	ProposalOnly                                      bool                                     `json:"proposal_only"`
	ValidatedMasterPressureIntegrationReceiptRequired bool                                     `json:"validated_master_pressure_integration_receipt_required"`
	ValidatedCanaryRollbackCleanupReceiptRequired     bool                                     `json:"validated_canary_rollback_cleanup_receipt_required"`
	ExactPressureBoundPlanIdentityRequired            bool                                     `json:"exact_pressure_bound_plan_identity_required"`
	ExactCanaryReviewBundleIdentityRequired           bool                                     `json:"exact_canary_review_bundle_identity_required"`
	CompleteCanaryReviewBundleRevalidationRequired    bool                                     `json:"complete_canary_review_bundle_revalidation_required"`
	ExactCanaryProposalIdentityRequired               bool                                     `json:"exact_canary_proposal_identity_required"`
	ExactPressureToCanaryBindingRequired              bool                                     `json:"exact_pressure_to_canary_binding_required"`
	ExactReviewBundleToCanaryProposalBindingRequired  bool                                     `json:"exact_review_bundle_to_canary_proposal_binding_required"`
	ExactAddedCandidateCoverageRequired               bool                                     `json:"exact_added_candidate_coverage_required"`
	ExactCandidateIdentityBindingRequired             bool                                     `json:"exact_candidate_identity_binding_required"`
	RollbackAndCleanupCoverageRequired                bool                                     `json:"rollback_and_cleanup_coverage_required"`
	ReviewedTrustedFreshCanaryEvidenceRequired        bool                                     `json:"reviewed_trusted_fresh_canary_evidence_required"`
	RuntimeEvidenceRequiredBeforeFutureExecution      bool                                     `json:"runtime_evidence_required_before_future_execution"`
	RuntimeEvidenceCollectedByThisSubgate             bool                                     `json:"runtime_evidence_collected_by_this_subgate"`
	UpstreamRuntimeQualificationClaimsRejected        bool                                     `json:"upstream_runtime_qualification_claims_rejected"`
	UpstreamExecutionAuthorityRejected                bool                                     `json:"upstream_execution_authority_rejected"`
	StrictRawJSONCLIAdmissionRequired                 bool                                     `json:"strict_raw_json_cli_admission_required"`
	DeterministicInputOrderIndependenceRequired       bool                                     `json:"deterministic_input_order_independence_required"`
	RequiredPackage                                   string                                   `json:"required_package"`
	RequiredCLI                                       string                                   `json:"required_cli"`
	RequiredTests                                     []string                                 `json:"required_tests"`
	PublicReleaseBoundary                             developmentBundlePublicReleaseBoundary   `json:"public_release_boundary"`
	SafetyBoundary                                    map[string]bool                          `json:"safety_boundary"`
	BoundFiles                                        map[string]developmentBundleContractFile `json:"bound_files"`
}

func TestDevelopmentPlanningBundleContractBindings(t *testing.T) {
	root := filepath.Join("..", "..")
	path := filepath.Join(root, "config", "event142-development-planning-bundle-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read development planning bundle contract: %v", err)
	}
	var contract developmentBundleContract
	decoder := json.NewDecoder(strings.NewReader(string(raw)))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(&contract); err != nil {
		t.Fatalf("decode development planning bundle contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event142-development-planning-bundle-contract.v1" || contract.Event != 142 || contract.ParentEvent != 141 {
		t.Fatalf("unexpected development bundle contract identity: %#v", contract)
	}
	if !contract.DevelopmentOnly || !contract.ProposalOnly || !contract.ValidatedMasterPressureIntegrationReceiptRequired || !contract.ValidatedCanaryRollbackCleanupReceiptRequired {
		t.Fatalf("validated development prerequisites drift: %#v", contract)
	}
	if !contract.ExactPressureBoundPlanIdentityRequired || !contract.ExactCanaryReviewBundleIdentityRequired || !contract.CompleteCanaryReviewBundleRevalidationRequired || !contract.ExactCanaryProposalIdentityRequired || !contract.ExactPressureToCanaryBindingRequired || !contract.ExactReviewBundleToCanaryProposalBindingRequired || !contract.ExactAddedCandidateCoverageRequired || !contract.ExactCandidateIdentityBindingRequired || !contract.RollbackAndCleanupCoverageRequired || !contract.ReviewedTrustedFreshCanaryEvidenceRequired {
		t.Fatalf("identity/evidence/coverage requirements are incomplete: %#v", contract)
	}
	if !contract.RuntimeEvidenceRequiredBeforeFutureExecution || contract.RuntimeEvidenceCollectedByThisSubgate || !contract.UpstreamRuntimeQualificationClaimsRejected || !contract.UpstreamExecutionAuthorityRejected {
		t.Fatalf("execution-neutral boundary drift: %#v", contract)
	}
	if !contract.StrictRawJSONCLIAdmissionRequired || !contract.DeterministicInputOrderIndependenceRequired {
		t.Fatalf("strict/deterministic admission requirements are incomplete: %#v", contract)
	}
	if contract.RequiredPackage != "./internal/modexpansion" || contract.RequiredCLI != "./cmd/modops-event142-development-bundle" {
		t.Fatalf("unexpected required package/CLI: %#v", contract)
	}
	if contract.PublicReleaseBoundary.PublicSnapshotAuthorized || !contract.PublicReleaseBoundary.CleanExportWithoutInheritedGitHistoryRequiredBeforeSnapshot || contract.PublicReleaseBoundary.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !contract.PublicReleaseBoundary.PrivacyOrSecretFindingFailsClosed {
		t.Fatalf("public-release privacy boundary drift: %#v", contract.PublicReleaseBoundary)
	}
	for name, value := range contract.SafetyBoundary {
		if value {
			t.Fatalf("safety boundary %q is open", name)
		}
	}

	expectedTests := []string{
		"TestDevelopmentPlanningBundleAcceptsExactValidatedChain",
		"TestDevelopmentPlanningBundleContractBindings",
		"TestDevelopmentPlanningBundleIsDeterministicAcrossCandidateOrder",
		"TestDevelopmentPlanningBundleRejectsCanaryExecutionAuthority",
		"TestDevelopmentPlanningBundleRejectsCanaryPressureBindingDrift",
		"TestDevelopmentPlanningBundleRejectsCanaryProposalIdentityDrift",
		"TestDevelopmentPlanningBundleRejectsCanaryReviewBundleDrift",
		"TestDevelopmentPlanningBundleRejectsCandidateIdentityDrift",
		"TestDevelopmentPlanningBundleRejectsIncompleteRollbackCoverage",
		"TestDevelopmentPlanningBundleRejectsPressurePlanIdentityDrift",
		"TestDevelopmentPlanningBundleRejectsRuntimeEvidenceAlreadyCollected",
	}
	actualTests := append([]string(nil), contract.RequiredTests...)
	sort.Strings(actualTests)
	if !equalDevelopmentBundleStrings(actualTests, expectedTests) {
		t.Fatalf("required test set drift:\nactual=%#v\nexpected=%#v", actualTests, expectedTests)
	}

	expectedFiles := []string{
		"cmd/modops-event142-development-bundle/main.go",
		"config/event142-canary-rollback-cleanup-contract.json",
		"config/event142-canary-rollback-cleanup-validation-receipt.json",
		"config/event142-development-planning-bundle-policy.json",
		"config/event142-master-pressure-integration-contract.json",
		"config/event142-master-pressure-integration-validation-receipt.json",
		"internal/modexpansion/development_bundle.go",
		"internal/modexpansion/development_bundle_contract_test.go",
		"internal/modexpansion/development_bundle_test.go",
	}
	actualFiles := make([]string, 0, len(contract.BoundFiles))
	for file := range contract.BoundFiles {
		actualFiles = append(actualFiles, file)
	}
	sort.Strings(actualFiles)
	if !equalDevelopmentBundleStrings(actualFiles, expectedFiles) {
		t.Fatalf("bound file set drift:\nactual=%#v\nexpected=%#v", actualFiles, expectedFiles)
	}
	for _, file := range expectedFiles {
		if filepath.IsAbs(file) || strings.HasPrefix(filepath.ToSlash(file), "../") {
			t.Fatalf("unsafe contract-bound path %q", file)
		}
		expected := contract.BoundFiles[file].GitBlobSHA
		if !validDevelopmentBundleGitBlobSHA(expected) {
			t.Fatalf("invalid expected Git blob identity for %q", file)
		}
		cmd := exec.Command("git", "hash-object", "--", file)
		cmd.Dir = root
		output, err := cmd.Output()
		if err != nil {
			t.Fatalf("hash contract-bound file %q: %v", file, err)
		}
		actual := strings.TrimSpace(string(output))
		if actual != expected {
			t.Fatalf("contract-bound file identity drift for %q", file)
		}
	}
}

func validDevelopmentBundleGitBlobSHA(value string) bool {
	if len(value) != 40 {
		return false
	}
	for _, r := range value {
		if !((r >= '0' && r <= '9') || (r >= 'a' && r <= 'f')) {
			return false
		}
	}
	return true
}

func equalDevelopmentBundleStrings(left, right []string) bool {
	if len(left) != len(right) {
		return false
	}
	for index := range left {
		if left[index] != right[index] {
			return false
		}
	}
	return true
}
