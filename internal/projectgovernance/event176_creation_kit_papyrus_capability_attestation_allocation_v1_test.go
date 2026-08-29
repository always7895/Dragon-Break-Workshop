package projectgovernance

import (
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"sort"
	"strings"
	"testing"
)

const (
	event176AllocationContractPath               = "config/event176-creation-kit-papyrus-capability-attestation-allocation-governance-v1-contract.json"
	event176AllocationReceiptPath                = "config/event176-creation-kit-papyrus-capability-attestation-allocation-governance-v1-validation-receipt.json"
	event176AllocationWorkflowPath               = ".github/workflows/pr-event176-creation-kit-papyrus-capability-attestation-allocation-v1-self-hosted-validation.yml"
	event176AllocationTestPath                   = "internal/projectgovernance/event176_creation_kit_papyrus_capability_attestation_allocation_v1_test.go"
	event176PredecessorImplementationReceiptPath = "config/event175-local-tool-registry-toolbar-implementation-v1-validation-receipt.json"
	event176Event175AllocationTestPath           = "internal/projectgovernance/event175_local_tool_registry_toolbar_allocation_v3_test.go"
)

type event176AllocationContract struct {
	SchemaVersion                          string                        `json:"schema_version"`
	Event                                  int                           `json:"event"`
	ParentEvent                            int                           `json:"parent_event"`
	Scope                                  string                        `json:"scope"`
	DevelopmentOnly                        bool                          `json:"development_only"`
	PlanningOnly                           bool                          `json:"planning_only"`
	ProductionScopeIncluded                bool                          `json:"production_scope_included"`
	TrackID                                string                        `json:"track_id"`
	FirstEvent                             int                           `json:"first_event"`
	LastEvent                              int                           `json:"last_event"`
	NextUnallocatedEvent                   int                           `json:"next_unallocated_event"`
	ScopeApprovedForDevelopmentAllocation  bool                          `json:"scope_approved_for_development_allocation"`
	PhaseBOnly                             bool                          `json:"phase_b_only"`
	AttestationStates                      []string                      `json:"attestation_states"`
	CapabilitySubstitutionAllowed          bool                          `json:"capability_substitution_allowed"`
	PapyrusIncludeOrderRequired            bool                          `json:"papyrus_include_order_required"`
	CompilerHeaderIdentityRequired         bool                          `json:"compiler_header_identity_required"`
	PluginValidationNoSaveOrDisposableCopy bool                          `json:"plugin_validation_no_save_or_disposable_copy_required"`
	IsolatedOutputCapabilities             []string                      `json:"isolated_output_capabilities"`
	StrictUnknownFieldRejectionRequired    bool                          `json:"strict_unknown_field_rejection_required"`
	DuplicateKeyRejectionRequired          bool                          `json:"duplicate_key_rejection_required"`
	CanonicalInputOrderRequired            bool                          `json:"canonical_input_order_required"`
	ContiguousRangesRequired               bool                          `json:"contiguous_ranges_required"`
	FullRepositoryRegressionRequired       bool                          `json:"full_repository_regression_required"`
	GoModVerifyRequired                    bool                          `json:"go_mod_verify_required"`
	GoVetRequired                          bool                          `json:"go_vet_required"`
	UTF8SecretScanRequired                 bool                          `json:"utf8_secret_scan_required"`
	UTF16SecretScanRequired                bool                          `json:"utf16_secret_scan_required"`
	ReproducibleWindowsRequired            bool                          `json:"reproducible_windows_runtime_identity_required"`
	ReadOnlyHardwareRequired               bool                          `json:"read_only_hardware_validation_required"`
	SelfHostedCodeQLSARIFRequired          bool                          `json:"self_hosted_codeql_sarif_required"`
	PredecessorReceiptPath                 string                        `json:"predecessor_receipt_path"`
	WorkflowPath                           string                        `json:"workflow_path"`
	RegistryPath                           string                        `json:"registry_path"`
	RegistryTestPath                       string                        `json:"registry_test_path"`
	AllocationTestPath                     string                        `json:"allocation_test_path"`
	BoundFileSHA256                        map[string]string             `json:"bound_file_sha256"`
	ReceiptBinding                         event176ReceiptBinding        `json:"receipt_binding"`
	PublicReleaseBoundary                  event176PublicReleaseBoundary `json:"public_release_boundary"`
	SafetyBoundary                         event176SafetyBoundary        `json:"safety_boundary"`
}

type event176ReceiptBinding struct {
	ReceiptPath                                string `json:"receipt_path"`
	Algorithm                                  string `json:"algorithm"`
	ReceiptMayNotBindItself                    bool   `json:"receipt_may_not_bind_itself"`
	ImplementationBytesBoundToReceiptParent    bool   `json:"implementation_bytes_bound_to_receipt_parent"`
	IndependentReceiptHeadRevalidationRequired bool   `json:"independent_receipt_head_revalidation_required"`
	CommitOrWorkflowIDsPersistedInReceipt      bool   `json:"commit_or_workflow_ids_persisted_in_receipt"`
}

type event176PublicReleaseBoundary struct {
	PublicSnapshotAuthorized                           bool   `json:"public_snapshot_authorized"`
	CleanExportWithoutInheritedGitHistoryRequired      bool   `json:"clean_export_without_inherited_git_history_required_before_future_public_snapshot"`
	RequiredPrivacyCheck                               string `json:"required_privacy_check"`
	PrivacyOrSecretFindingFailsClosed                  bool   `json:"privacy_or_secret_finding_fails_closed"`
	DevelopmentRepositoryIdentityAllowedInPublicOutput bool   `json:"development_repository_identity_allowed_in_public_facing_output"`
	DevelopmentCommitIdentityAllowedInPublicOutput     bool   `json:"development_commit_identity_allowed_in_public_facing_output"`
	LocalAbsolutePathAllowedInPublicOutput             bool   `json:"local_absolute_path_allowed_in_public_facing_output"`
	WorkflowJobArtifactIdentityAllowedInPublicOutput   bool   `json:"workflow_job_check_artifact_identity_allowed_in_public_facing_output"`
}

type event176SafetyBoundary struct {
	SourcePromotionAuthorized             bool `json:"source_promotion_authorized"`
	ProductionMergeAuthorized             bool `json:"production_merge_authorized"`
	RuntimeActionAuthorized               bool `json:"runtime_action_authorized"`
	RuntimeOperationalExecutionAuthorized bool `json:"runtime_operational_execution_authorized"`
	GameOrMO2ExecutionAuthorized          bool `json:"game_or_mo2_execution_authorized"`
	FilesystemMutationAuthorized          bool `json:"filesystem_mutation_authorized"`
	InstallationAuthorized                bool `json:"installation_authorized"`
	ModActivationAuthorized               bool `json:"mod_activation_authorized"`
	AutomaticModDeletionAuthorized        bool `json:"automatic_mod_deletion_authorized"`
	LootOrLoadOrderApplyAuthorized        bool `json:"loot_or_load_order_apply_authorized"`
	FormalProfileWriteAuthorized          bool `json:"formal_profile_write_authorized"`
	CloudAutomaticInvocationAuthorized    bool `json:"cloud_automatic_invocation_authorized"`
	PublicReleaseAuthorized               bool `json:"public_release_authorized"`
}

type event176AllocationReceipt struct {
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

func TestEvent176CreationKitPapyrusCapabilityAttestationAllocationV1ContractAndOptionalReceiptIntegrity(t *testing.T) {
	root := repositoryRoot(t)
	contractRaw := event175ReadFile(t, root, event176AllocationContractPath)
	event175AssertPublicFacingPrivacyShape(t, contractRaw)
	var contract event176AllocationContract
	event175DecodeStrictJSON(t, contractRaw, &contract)

	const scope = "DEVELOPMENT_ONLY_EVENT176_CREATION_KIT_PAPYRUS_CAPABILITY_ATTESTATION_PHASE_B_MACHINE_ALLOCATION"
	const track = "event176-creation-kit-papyrus-capability-attestation-phase-b"
	if contract.SchemaVersion != "modops.event176-creation-kit-papyrus-capability-attestation-allocation-governance-contract.v1" || contract.Event != 176 || contract.ParentEvent != 175 || contract.Scope != scope || !contract.DevelopmentOnly || !contract.PlanningOnly || contract.ProductionScopeIncluded {
		t.Fatal("Event176 allocation contract identity or authority boundary drifted")
	}
	if contract.TrackID != track || contract.FirstEvent != 176 || contract.LastEvent != 176 || contract.NextUnallocatedEvent != 177 || !contract.ScopeApprovedForDevelopmentAllocation || !contract.PhaseBOnly {
		t.Fatal("Event176 allocation range or phase binding drifted")
	}
	if !reflect.DeepEqual(contract.AttestationStates, []string{"SUPPORTED", "UNSUPPORTED", "UNKNOWN"}) || contract.CapabilitySubstitutionAllowed || !contract.PapyrusIncludeOrderRequired || !contract.CompilerHeaderIdentityRequired || !contract.PluginValidationNoSaveOrDisposableCopy {
		t.Fatal("Event176 fail-closed capability-attestation semantics drifted")
	}
	if !reflect.DeepEqual(contract.IsolatedOutputCapabilities, []string{"archive_packaging", "facegen_generation", "navmesh_authoring", "quest_dialogue_authoring"}) {
		t.Fatal("Event176 isolated-output capability set drifted")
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
			t.Fatalf("Event176 required validation property is false: %s", name)
		}
	}
	if contract.PredecessorReceiptPath != event176PredecessorImplementationReceiptPath || contract.WorkflowPath != event176AllocationWorkflowPath || contract.RegistryPath != registryPath || contract.RegistryTestPath != registryTestPath || contract.AllocationTestPath != event176AllocationTestPath {
		t.Fatal("Event176 path binding drifted")
	}

	wantBoundPaths := []string{event176AllocationWorkflowPath, event176PredecessorImplementationReceiptPath, registryPath, event176AllocationTestPath, event176Event175AllocationTestPath}
	sort.Strings(wantBoundPaths)
	if got := event175SortedKeys(contract.BoundFileSHA256); !reflect.DeepEqual(got, wantBoundPaths) {
		t.Fatalf("Event176 bound file set = %#v, want %#v", got, wantBoundPaths)
	}
	contractBindingRef := "HEAD"
	allocationReceiptIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event176AllocationReceiptPath))
	if len(allocationReceiptIntroductions) > 1 {
		t.Fatalf("Event176 allocation receipt introductions: %v", allocationReceiptIntroductions)
	}
	if len(allocationReceiptIntroductions) == 1 {
		receiptParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", allocationReceiptIntroductions[0]))
		if len(receiptParents) != 2 {
			t.Fatal("Event176 allocation receipt must have exactly one parent")
		}
		contractBindingRef = receiptParents[1]
		gitOutput(t, root, "merge-base", "--is-ancestor", allocationReceiptIntroductions[0], "HEAD")
	}
	for _, path := range wantBoundPaths {
		want := contract.BoundFileSHA256[path]
		if !event175ValidSHA256(want) || event175SHA256(event176GitFileBytes(t, root, contractBindingRef, path)) != want {
			t.Fatalf("Event176 historical bound SHA-256 mismatch: %s", path)
		}
	}
	if contract.ReceiptBinding.ReceiptPath != event176AllocationReceiptPath || contract.ReceiptBinding.Algorithm != "SHA-256" || !contract.ReceiptBinding.ReceiptMayNotBindItself || !contract.ReceiptBinding.ImplementationBytesBoundToReceiptParent || !contract.ReceiptBinding.IndependentReceiptHeadRevalidationRequired || contract.ReceiptBinding.CommitOrWorkflowIDsPersistedInReceipt {
		t.Fatal("Event176 receipt binding policy drifted")
	}
	event176RequireClosedPublicBoundary(t, contract.PublicReleaseBoundary)
	event176RequireClosedSafetyBoundary(t, contract.SafetyBoundary)

	predecessorCommits := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event176PredecessorImplementationReceiptPath))
	if len(predecessorCommits) != 1 {
		t.Fatalf("Event175 implementation receipt introduction is not unique: %v", predecessorCommits)
	}
	routingCommits := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event176AllocationWorkflowPath))
	if len(routingCommits) < 2 {
		t.Fatalf("Event176 routing workflow lineage is incomplete: %v", routingCommits)
	}
	routingIntroduction := routingCommits[len(routingCommits)-1]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routingIntroduction))
	if len(routingParents) != 2 || routingParents[1] != predecessorCommits[0] {
		t.Fatal("Event176 original routing is not a direct child of the Event175 implementation receipt")
	}
	routingDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predecessorCommits[0], routingIntroduction))
	if len(routingDelta) != 1 || routingDelta[0] != event176AllocationWorkflowPath {
		t.Fatalf("Event176 original routing is not workflow-only: %v", routingDelta)
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", routingIntroduction, "HEAD")

	var registry projectEventRegistry
	strictJSONFile(t, filepath.Join(root, filepath.FromSlash(registryPath)), &registry)
	if registry.LatestValidatedEvent != 172 || registry.HistoricalEventRange.LastEvent != 172 || len(registry.ActiveAllocations) < 4 || registry.NextUnallocatedEvent < 177 || registry.SafetyBoundary.anyAuthorized() {
		t.Fatal("Event176 registry allocation history drifted")
	}
	allocation := registry.ActiveAllocations[3]
	if allocation.TrackID != track || allocation.FirstEvent != 176 || allocation.LastEvent != 176 {
		t.Fatal("Event176 registry allocation is not exact")
	}

	receiptFile := filepath.Join(root, filepath.FromSlash(event176AllocationReceiptPath))
	receiptRaw, err := os.ReadFile(receiptFile)
	if errors.Is(err, os.ErrNotExist) {
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	event175AssertPublicFacingPrivacyShape(t, receiptRaw)
	var receipt event176AllocationReceipt
	event175DecodeStrictJSON(t, receiptRaw, &receipt)
	if receipt.SchemaVersion != "modops.event176-creation-kit-papyrus-capability-attestation-allocation-governance-validation-receipt.v1" || receipt.Event != 176 || receipt.ParentEvent != 175 || receipt.Scope != scope || !receipt.DevelopmentOnly || !receipt.PlanningOnly || receipt.ProductionScopeIncluded || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceiptCreation || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptContainingHeadRequiresIndependentRevalidation {
		t.Fatal("Event176 allocation receipt identity or sequencing drifted")
	}
	event176RequireClosedPublicBoundary(t, receipt.PublicReleaseBoundary)
	event176RequireClosedSafetyBoundary(t, receipt.SafetyBoundary)

	registryTestSHA256 := event175SHA256(event176GitFileBytes(t, root, "HEAD", registryTestPath))
	if !event175ValidSHA256(registryTestSHA256) {
		t.Fatal("Event176 registry-test SHA-256 is invalid")
	}
	t.Logf("Event176 current registry-test sha256=%s", registryTestSHA256)

	wantReceiptPaths := append([]string(nil), wantBoundPaths...)
	wantReceiptPaths = append(wantReceiptPaths, event176AllocationContractPath, registryTestPath)
	sort.Strings(wantReceiptPaths)
	if got := event175SortedKeys(receipt.ImplementationFileSHA256); !reflect.DeepEqual(got, wantReceiptPaths) {
		t.Fatalf("Event176 receipt file set = %#v, want %#v", got, wantReceiptPaths)
	}
	if _, selfBound := receipt.ImplementationFileSHA256[event176AllocationReceiptPath]; selfBound {
		t.Fatal("Event176 allocation receipt may not bind itself")
	}
	for _, lane := range []string{"exact_head_checkout", "scheme_b_isolation", "event175_implementation_receipt_continuity", "canonical_formatting", "go_mod_verify", "full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan", "event176_phase_b_machine_allocation", "legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif"} {
		if receipt.ValidationLanes[lane] != "PASS" {
			t.Fatalf("Event176 receipt lane is not PASS: %s", lane)
		}
	}
	if receipt.ValidationLanes["windows_race"] != "DEFERRED_NO_GCC" || receipt.ValidationLanes["windows_race_tests_executed"] != false || receipt.ValidationLanes["windows_race_pass_claimed"] != false {
		t.Fatal("Event176 Windows race evidence is untruthful")
	}

	introductions := allocationReceiptIntroductions
	if len(introductions) != 1 {
		t.Fatalf("Event176 allocation receipt introductions: %v", introductions)
	}
	receiptCommit := introductions[0]
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptCommit))
	if len(parents) != 2 {
		t.Fatal("Event176 allocation receipt must have exactly one parent")
	}
	implementationParent := parents[1]
	changed := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", implementationParent, receiptCommit))
	if len(changed) != 1 || changed[0] != event176AllocationReceiptPath {
		t.Fatalf("Event176 allocation receipt is not receipt-only: %v", changed)
	}
	for _, path := range wantReceiptPaths {
		want := receipt.ImplementationFileSHA256[path]
		if !event175ValidSHA256(want) {
			t.Fatalf("Event176 receipt SHA-256 is invalid: %s", path)
		}
		if got := event175SHA256(event176GitFileBytes(t, root, implementationParent, path)); got != want {
			t.Fatalf("Event176 receipt parent binding mismatch: %s", path)
		}
	}
	if gitOutput(t, root, "rev-parse", receiptCommit+":"+event176AllocationReceiptPath) != gitOutput(t, root, "rev-parse", "HEAD:"+event176AllocationReceiptPath) {
		t.Fatal("Event176 allocation receipt bytes changed after introduction")
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", receiptCommit, "HEAD")
}

func event176GitFileBytes(t *testing.T, root, commit, path string) []byte {
	t.Helper()
	output, err := exec.Command("git", "-C", root, "show", commit+":"+path).Output()
	if err != nil {
		t.Fatalf("read historical %s: %v", path, err)
	}
	return output
}

func event176RequireClosedPublicBoundary(t *testing.T, boundary event176PublicReleaseBoundary) {
	t.Helper()
	if boundary.PublicSnapshotAuthorized || !boundary.CleanExportWithoutInheritedGitHistoryRequired || boundary.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !boundary.PrivacyOrSecretFindingFailsClosed || boundary.DevelopmentRepositoryIdentityAllowedInPublicOutput || boundary.DevelopmentCommitIdentityAllowedInPublicOutput || boundary.LocalAbsolutePathAllowedInPublicOutput || boundary.WorkflowJobArtifactIdentityAllowedInPublicOutput {
		t.Fatal("Event176 public-release privacy boundary is widened")
	}
}

func event176RequireClosedSafetyBoundary(t *testing.T, safety event176SafetyBoundary) {
	t.Helper()
	if safety.SourcePromotionAuthorized || safety.ProductionMergeAuthorized || safety.RuntimeActionAuthorized || safety.RuntimeOperationalExecutionAuthorized || safety.GameOrMO2ExecutionAuthorized || safety.FilesystemMutationAuthorized || safety.InstallationAuthorized || safety.ModActivationAuthorized || safety.AutomaticModDeletionAuthorized || safety.LootOrLoadOrderApplyAuthorized || safety.FormalProfileWriteAuthorized || safety.CloudAutomaticInvocationAuthorized || safety.PublicReleaseAuthorized {
		t.Fatal("Event176 safety boundary is widened")
	}
}
