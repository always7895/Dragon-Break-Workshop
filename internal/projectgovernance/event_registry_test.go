package projectgovernance

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
)

const (
	registrySchema       = "modops.project-event-registry.v2"
	registryReceiptPath  = "config/project-event-registry-validation-receipt.json"
	registryPath         = "config/project-event-registry.json"
	governanceDocPath    = "docs/PROJECT_GOVERNANCE.md"
	registryTestPath     = "internal/projectgovernance/event_registry_test.go"
	event170ContractPath = "config/event170-allocation-governance-v2-contract.json"
	event170ReceiptPath  = "config/event170-allocation-governance-v2-validation-receipt.json"
	event170WorkflowPath = ".github/workflows/pr-event170-allocation-governance-v2-self-hosted-validation.yml"
)

var (
	lowercaseGitSHA  = regexp.MustCompile(`^[0-9a-f]{40}$`)
	canonicalTrackID = regexp.MustCompile(`^[a-z0-9]+(?:-[a-z0-9]+)*$`)
)

type projectEventRegistry struct {
	SchemaVersion             string               `json:"schema_version"`
	DevelopmentOnly           bool                 `json:"development_only"`
	LatestValidatedEvent      int                  `json:"latest_independently_validated_event"`
	LatestValidatedReceiptSHA string               `json:"latest_independently_validated_receipt_sha"`
	HistoricalEventRange      historicalEventRange `json:"historical_event_range"`
	ActiveAllocations         []eventAllocation    `json:"active_allocations"`
	NextUnallocatedEvent      int                  `json:"next_unallocated_event"`
	AllocationPolicy          allocationPolicy     `json:"allocation_policy"`
	CanonicalRoadmaps         canonicalRoadmaps    `json:"canonical_roadmaps"`
	SafetyBoundary            safetyBoundary       `json:"safety_boundary"`
}

type historicalEventRange struct {
	FirstEvent             int  `json:"first_event"`
	LastEvent              int  `json:"last_event"`
	ReallocationProhibited bool `json:"reallocation_prohibited"`
}

type eventAllocation struct {
	TrackID    string `json:"track_id"`
	FirstEvent int    `json:"first_event"`
	LastEvent  int    `json:"last_event"`
}

type allocationPolicy struct {
	ExactPredecessorReceiptRequired          bool `json:"exact_predecessor_receipt_required"`
	NonOverlappingRangesRequired             bool `json:"non_overlapping_ranges_required"`
	PreallocationWithoutApprovedScopeBlocked bool `json:"preallocation_without_approved_scope_prohibited"`
	DraftUnmergedValidationRequired          bool `json:"draft_unmerged_validation_required"`
	ReceiptHeadRevalidationRequired          bool `json:"receipt_head_independent_revalidation_required"`
}

type canonicalRoadmaps struct {
	RuntimeToolingIssue              int  `json:"runtime_tooling_issue"`
	GapRegisterIssue                 int  `json:"gap_register_issue"`
	RuntimeToolingEventNumbersBooked bool `json:"runtime_tooling_event_numbers_allocated"`
}

type safetyBoundary struct {
	SourcePromotionAuthorized          bool `json:"source_promotion_authorized"`
	ProductionMergeAuthorized          bool `json:"production_merge_authorized"`
	RuntimeActionAuthorized            bool `json:"runtime_action_authorized"`
	GameOrMO2AccessAuthorized          bool `json:"game_or_mo2_access_authorized"`
	FilesystemMutationAuthorized       bool `json:"filesystem_mutation_authorized"`
	InstallationAuthorized             bool `json:"installation_authorized"`
	MODActivationAuthorized            bool `json:"mod_activation_authorized"`
	AutomaticMODDeletionAuthorized     bool `json:"automatic_mod_deletion_authorized"`
	LOOTOrLoadOrderApplyAuthorized     bool `json:"loot_or_load_order_apply_authorized"`
	FormalProfileWriteAuthorized       bool `json:"formal_profile_write_authorized"`
	CloudAutomaticInvocationAuthorized bool `json:"cloud_automatic_invocation_authorized"`
	PublicReleaseAuthorized            bool `json:"public_release_authorized"`
}

type registryValidationReceipt struct {
	SchemaVersion                                string                 `json:"schema_version"`
	DevelopmentOnly                              bool                   `json:"development_only"`
	Status                                       string                 `json:"status"`
	NonSelfValidatingReceipt                     bool                   `json:"non_self_validating_receipt"`
	ImplementationValidationCompletedBeforeBuild bool                   `json:"implementation_validation_completed_before_receipt_creation"`
	ReceiptCommitValidatesItself                 bool                   `json:"receipt_commit_validates_itself"`
	ReceiptHeadRequiresIndependentRevalidation   bool                   `json:"receipt_containing_head_requires_independent_revalidation"`
	ImplementationValidationHead                 string                 `json:"implementation_validation_head"`
	ImplementationTreeSHA                        string                 `json:"implementation_tree_sha"`
	ValidatedEvent168ReceiptSHA                  string                 `json:"validated_event168_receipt_sha"`
	ValidationRun                                registryValidationRun  `json:"validation_run"`
	ValidationLanes                              map[string]string      `json:"validation_lanes"`
	BoundFiles                                   map[string]blobBinding `json:"bound_files"`
	SafetyBoundary                               safetyBoundary         `json:"safety_boundary"`
}

type registryValidationRun struct {
	WorkflowRunID   int64  `json:"workflow_run_id"`
	JobID           int64  `json:"job_id"`
	AllRequiredJobs string `json:"all_required_jobs"`
}

type blobBinding struct {
	GitBlobSHA string `json:"git_blob_sha"`
}

type event170AllocationGovernanceV2Contract struct {
	SchemaVersion                                string                 `json:"schema_version"`
	Event                                        int                    `json:"event"`
	ParentEvent                                  int                    `json:"parent_event"`
	Scope                                        string                 `json:"scope"`
	DevelopmentOnly                              bool                   `json:"development_only"`
	PlanningOnly                                 bool                   `json:"planning_only"`
	ProductionScopeIncluded                      bool                   `json:"production_scope_included"`
	CanonicalPredecessorReceiptSHA               string                 `json:"canonical_predecessor_receipt_sha"`
	CanonicalPredecessorTreeSHA                  string                 `json:"canonical_predecessor_tree_sha"`
	CanonicalPredecessorFunctionalReceiptPath    string                 `json:"canonical_predecessor_functional_receipt_path"`
	CanonicalPredecessorFunctionalReceiptBlobSHA string                 `json:"canonical_predecessor_functional_receipt_blob_sha"`
	Event169AllocationReceiptCommitSHA           string                 `json:"event169_allocation_receipt_commit_sha"`
	Event169AllocationReceiptBlobSHA             string                 `json:"event169_allocation_receipt_blob_sha"`
	Event169AcceptedHardeningReceiptCommitSHA    string                 `json:"event169_accepted_hardening_receipt_commit_sha"`
	Event169AcceptedHardeningReceiptBlobSHA      string                 `json:"event169_accepted_hardening_receipt_blob_sha"`
	RoutingBaseHead                              string                 `json:"routing_base_head"`
	WorkflowGitBlobSHA                           string                 `json:"workflow_git_blob_sha"`
	RegistryPath                                 string                 `json:"registry_path"`
	GovernanceDocumentPath                       string                 `json:"governance_document_path"`
	RegistryTestPath                             string                 `json:"registry_test_path"`
	WorkflowPath                                 string                 `json:"workflow_path"`
	ActiveAllocation                             eventAllocation        `json:"active_allocation"`
	NextUnallocatedEvent                         int                    `json:"next_unallocated_event"`
	StrictUnknownFieldReject                     bool                   `json:"strict_unknown_field_rejection_required"`
	CanonicalInputOrder                          bool                   `json:"canonical_input_order_required"`
	ContiguousRanges                             bool                   `json:"contiguous_ranges_required"`
	FullRepositoryRegression                     bool                   `json:"full_repository_regression_required"`
	GoModVerify                                  bool                   `json:"go_mod_verify_required"`
	GoVet                                        bool                   `json:"go_vet_required"`
	UTF8SecretScan                               bool                   `json:"utf8_secret_scan_required"`
	UTF16SecretScan                              bool                   `json:"utf16_secret_scan_required"`
	ReproducibleWindows                          bool                   `json:"reproducible_windows_runtime_identity_required"`
	ReadOnlyHardware                             bool                   `json:"read_only_hardware_validation_required"`
	SelfHostedCodeQLSARIF                        bool                   `json:"self_hosted_codeql_sarif_required"`
	NonSelfValidatingReceipt                     bool                   `json:"non_self_validating_receipt_required_after_implementation_validation"`
	WindowsRace                                  event170WindowsRace    `json:"windows_race_without_gcc"`
	AllocationActionAuthorized                   bool                   `json:"allocation_action_authorized"`
	BoundFiles                                   map[string]blobBinding `json:"bound_files"`
	SafetyBoundary                               safetyBoundary         `json:"safety_boundary"`
}

type event170WindowsRace struct {
	Classification string `json:"classification"`
	TestsExecuted  bool   `json:"tests_executed"`
	PassClaimed    bool   `json:"pass_claimed"`
}

type event170AllocationGovernanceV2Receipt struct {
	SchemaVersion                                          string                  `json:"schema_version"`
	Event                                                  int                     `json:"event"`
	ParentEvent                                            int                     `json:"parent_event"`
	Scope                                                  string                  `json:"scope"`
	DevelopmentOnly                                        bool                    `json:"development_only"`
	PlanningOnly                                           bool                    `json:"planning_only"`
	ProductionScopeIncluded                                bool                    `json:"production_scope_included"`
	Status                                                 string                  `json:"status"`
	NonSelfValidatingReceipt                               bool                    `json:"non_self_validating_receipt"`
	ImplementationValidationCompletedBeforeReceiptCreation bool                    `json:"implementation_validation_completed_before_receipt_creation"`
	ReceiptCommitValidatesItself                           bool                    `json:"receipt_commit_validates_itself"`
	ReceiptHeadRequiresIndependentRevalidation             bool                    `json:"receipt_containing_head_requires_independent_revalidation"`
	ImplementationValidationHead                           string                  `json:"implementation_validation_head"`
	ImplementationTreeSHA                                  string                  `json:"implementation_tree_sha"`
	RoutingBaseHead                                        string                  `json:"routing_base_head"`
	WorkflowTreeSHA                                        string                  `json:"workflow_tree_sha"`
	WorkflowGitBlobSHA                                     string                  `json:"workflow_git_blob_sha"`
	CanonicalPredecessorReceiptSHA                         string                  `json:"canonical_predecessor_receipt_sha"`
	CanonicalPredecessorTreeSHA                            string                  `json:"canonical_predecessor_tree_sha"`
	CanonicalPredecessorFunctionalReceiptBlobSHA           string                  `json:"canonical_predecessor_functional_receipt_blob_sha"`
	Event169AllocationReceiptCommitSHA                     string                  `json:"event169_allocation_receipt_commit_sha"`
	Event169AllocationReceiptBlobSHA                       string                  `json:"event169_allocation_receipt_blob_sha"`
	Event169AcceptedHardeningReceiptCommitSHA              string                  `json:"event169_accepted_hardening_receipt_commit_sha"`
	Event169AcceptedHardeningReceiptBlobSHA                string                  `json:"event169_accepted_hardening_receipt_blob_sha"`
	ValidationRun                                          event170ValidationRun   `json:"implementation_validation_run"`
	ValidationLanes                                        event170ValidationLanes `json:"validation_lanes"`
	BoundFiles                                             map[string]blobBinding  `json:"bound_files"`
	SafetyBoundary                                         safetyBoundary          `json:"safety_boundary"`
}

type event170ValidationRun struct {
	WorkflowRunID                       int64  `json:"workflow_run_id"`
	PullRequestNumber                   int64  `json:"pull_request_number"`
	ExactHeadQualityJobID               int64  `json:"exact_head_quality_job_id"`
	ReproducibleWindowsAndHardwareJobID int64  `json:"reproducible_windows_and_hardware_job_id"`
	CodeQLSelfHostedJobID               int64  `json:"codeql_self_hosted_job_id"`
	AllRequiredJobs                     string `json:"all_required_jobs"`
}

type event170ValidationLanes struct {
	ExactHeadCheckout                           string              `json:"exact_head_checkout"`
	SchemeBIsolation                            string              `json:"scheme_b_isolation"`
	CanonicalEvent169PredecessorBinding         string              `json:"canonical_event169_predecessor_binding"`
	Event169AllocationReceiptContinuity         string              `json:"event169_allocation_receipt_continuity"`
	Event169HardeningReceiptContinuity          string              `json:"event169_hardening_receipt_continuity"`
	CanonicalFormatting                         string              `json:"canonical_formatting"`
	GoModVerify                                 string              `json:"go_mod_verify"`
	FullRepositoryRegressionWithoutReceiptSkips string              `json:"full_repository_regression_without_receipt_test_skips"`
	UTF8SecretScan                              string              `json:"utf8_secret_scan"`
	UTF16SecretScan                             string              `json:"utf16_secret_scan"`
	Event170MachineAllocationSemantics          string              `json:"event170_machine_allocation_semantics"`
	Legacy30005000ScaleContinuity               string              `json:"legacy_3000_5000_scale_continuity"`
	GoVet                                       string              `json:"go_vet"`
	WindowsRace                                 event170WindowsRace `json:"windows_race"`
	ReproducibleWindowsRuntimeIdentity          string              `json:"reproducible_windows_runtime_identity"`
	ReadOnlyHardwareValidation                  string              `json:"read_only_hardware_validation"`
	SelfHostedCodeQLSARIF                       string              `json:"self_hosted_codeql_sarif"`
}

type event169AllocationGovernanceArtifact struct {
	SchemaVersion                 string                 `json:"schema_version"`
	Event                         int                    `json:"event"`
	ParentEvent                   int                    `json:"parent_event"`
	Scope                         string                 `json:"scope"`
	DevelopmentOnly               bool                   `json:"development_only"`
	PlanningOnly                  bool                   `json:"planning_only"`
	ProductionScopeIncluded       bool                   `json:"production_scope_included"`
	Event168ReceiptSHA            string                 `json:"event168_validated_receipt_sha"`
	CanonicalSequencingReceiptSHA string                 `json:"canonical_sequencing_receipt_sha"`
	DescendantHardeningReceiptSHA string                 `json:"descendant_hardening_receipt_sha"`
	RoutingBaseHead               string                 `json:"routing_base_head"`
	WorkflowTreeSHA               string                 `json:"workflow_tree_sha"`
	RegistryPath                  string                 `json:"registry_path"`
	GovernanceDocumentPath        string                 `json:"governance_document_path"`
	RegistryTestPath              string                 `json:"registry_test_path"`
	WorkflowPath                  string                 `json:"workflow_path"`
	ActiveAllocation              eventAllocation        `json:"active_allocation"`
	NextUnallocatedEvent          int                    `json:"next_unallocated_event"`
	StrictUnknownFieldReject      bool                   `json:"strict_unknown_field_rejection_required"`
	CanonicalInputOrder           bool                   `json:"canonical_input_order_required"`
	ContiguousRanges              bool                   `json:"contiguous_ranges_required"`
	FullRepositoryRegression      bool                   `json:"full_repository_regression_required"`
	Event151Through168            bool                   `json:"event151_through_event168_continuity_required"`
	Event166Through168Receipt     bool                   `json:"event166_through_event168_receipt_continuity_required"`
	LegacyScale                   bool                   `json:"legacy_3000_5000_scale_continuity_required"`
	GoVet                         bool                   `json:"go_vet_required"`
	ReproducibleWindows           bool                   `json:"reproducible_windows_runtime_identity_required"`
	ReadOnlyHardware              bool                   `json:"read_only_hardware_validation_required"`
	SelfHostedCodeQLSARIF         bool                   `json:"self_hosted_codeql_sarif_required"`
	NonSelfValidatingReceipt      bool                   `json:"non_self_validating_receipt_required_after_implementation_validation"`
	AllocationActionAuthorized    bool                   `json:"allocation_action_authorized"`
	BoundFiles                    map[string]blobBinding `json:"bound_files"`
	SafetyBoundary                safetyBoundary         `json:"safety_boundary"`
}

type event169AllocationReceipt struct {
	SchemaVersion                                          string                              `json:"schema_version"`
	Event                                                  int                                 `json:"event"`
	ParentEvent                                            int                                 `json:"parent_event"`
	Scope                                                  string                              `json:"scope"`
	DevelopmentOnly                                        bool                                `json:"development_only"`
	PlanningOnly                                           bool                                `json:"planning_only"`
	ProductionScopeIncluded                                bool                                `json:"production_scope_included"`
	Status                                                 string                              `json:"status"`
	NonSelfValidatingReceipt                               bool                                `json:"non_self_validating_receipt"`
	ImplementationValidationCompletedBeforeReceiptCreation bool                                `json:"implementation_validation_completed_before_receipt_creation"`
	ReceiptCommitValidatesItself                           bool                                `json:"receipt_commit_validates_itself"`
	ReceiptHeadRequiresIndependentRevalidation             bool                                `json:"receipt_containing_head_requires_independent_revalidation"`
	ImplementationValidationHead                           string                              `json:"implementation_validation_head"`
	ImplementationTreeSHA                                  string                              `json:"implementation_tree_sha"`
	RoutingBaseHead                                        string                              `json:"routing_base_head"`
	WorkflowTreeSHA                                        string                              `json:"workflow_tree_sha"`
	Event168ReceiptSHA                                     string                              `json:"event168_validated_receipt_sha"`
	CanonicalSequencingReceiptSHA                          string                              `json:"canonical_sequencing_receipt_sha"`
	DescendantHardeningReceiptSHA                          string                              `json:"descendant_hardening_receipt_sha"`
	ImplementationValidationRun                            event169ImplementationValidationRun `json:"implementation_validation_run"`
	ValidationLanes                                        event169ValidationLanes             `json:"validation_lanes"`
	BoundFiles                                             map[string]blobBinding              `json:"bound_files"`
	SafetyBoundary                                         safetyBoundary                      `json:"safety_boundary"`
}

type event169ImplementationValidationRun struct {
	WorkflowRunID                       int64  `json:"workflow_run_id"`
	PullRequestNumber                   int64  `json:"pull_request_number"`
	ExactHeadQualityJobID               int64  `json:"exact_head_quality_job_id"`
	ReproducibleWindowsAndHardwareJobID int64  `json:"reproducible_windows_and_hardware_job_id"`
	CodeQLSelfHostedJobID               int64  `json:"codeql_self_hosted_job_id"`
	AllRequiredJobs                     string `json:"all_required_jobs"`
}

type event169WindowsRace struct {
	Classification string `json:"classification"`
	TestsExecuted  bool   `json:"tests_executed"`
	PassClaimed    bool   `json:"pass_claimed"`
}

type event169ValidationLanes struct {
	ExactHeadCheckout                               string              `json:"exact_head_checkout"`
	SchemeBIsolation                                string              `json:"scheme_b_isolation"`
	CanonicalFormatting                             string              `json:"canonical_formatting"`
	FullRepositoryRegressionWithoutReceiptTestSkips string              `json:"full_repository_regression_without_receipt_test_skips"`
	UTF8SecretScan                                  string              `json:"utf8_secret_scan"`
	UTF16SecretScan                                 string              `json:"utf16_secret_scan"`
	RegistrySemantics                               string              `json:"registry_semantics"`
	Event166ReceiptContinuity                       string              `json:"event166_receipt_descendant_continuity"`
	Event167ReceiptContinuity                       string              `json:"event167_receipt_descendant_continuity"`
	Event168ReceiptContinuity                       string              `json:"event168_receipt_descendant_continuity"`
	Event151Through168Continuity                    string              `json:"event151_through_event168_continuity"`
	Legacy30005000ScaleContinuity                   string              `json:"legacy_3000_5000_scale_continuity"`
	GoVet                                           string              `json:"go_vet"`
	WindowsRace                                     event169WindowsRace `json:"windows_race"`
	ReproducibleWindowsRuntimeIdentity              string              `json:"reproducible_windows_runtime_identity"`
	ReadOnlyHardwareValidation                      string              `json:"read_only_hardware_validation"`
	SelfHostedCodeQLSARIF                           string              `json:"self_hosted_codeql_sarif"`
}

func TestProjectEventRegistryIsCanonicalAndNonOverlapping(t *testing.T) {
	root := repositoryRoot(t)
	var registry projectEventRegistry
	strictJSONFile(t, filepath.Join(root, filepath.FromSlash(registryPath)), &registry)

	if registry.SchemaVersion != registrySchema || !registry.DevelopmentOnly {
		t.Fatal("unexpected event registry schema or authority boundary")
	}
	if registry.LatestValidatedEvent != 169 {
		t.Fatalf("latest independently validated event = %d, want 169", registry.LatestValidatedEvent)
	}
	if !lowercaseGitSHA.MatchString(registry.LatestValidatedReceiptSHA) || registry.LatestValidatedReceiptSHA != "03a8e320dd0030dc713ca25e72d44d87b1b06fe3" {
		t.Fatalf("latest validated receipt identity is invalid or stale: %q", registry.LatestValidatedReceiptSHA)
	}

	historical := registry.HistoricalEventRange
	if historical.FirstEvent != 1 || historical.LastEvent != registry.LatestValidatedEvent || !historical.ReallocationProhibited {
		t.Fatalf("historical range is not closed against reallocation: %+v", historical)
	}
	if len(registry.ActiveAllocations) != 1 {
		t.Fatalf("active allocation count = %d, want exactly one", len(registry.ActiveAllocations))
	}
	if allocation := registry.ActiveAllocations[0]; allocation.TrackID != "event170-runtime-operational-execution-policy-change-review" || allocation.FirstEvent != 170 || allocation.LastEvent != 170 {
		t.Fatalf("unexpected sole Event170 allocation: %+v", allocation)
	}
	if err := validateNextUnallocatedEvent(registry); err != nil {
		t.Fatal(err)
	}

	policy := registry.AllocationPolicy
	if !policy.ExactPredecessorReceiptRequired || !policy.NonOverlappingRangesRequired || !policy.PreallocationWithoutApprovedScopeBlocked || !policy.DraftUnmergedValidationRequired || !policy.ReceiptHeadRevalidationRequired {
		t.Fatalf("allocation policy is incomplete: %+v", policy)
	}
	roadmaps := registry.CanonicalRoadmaps
	if roadmaps.RuntimeToolingIssue != 63 || roadmaps.GapRegisterIssue != 120 || roadmaps.RuntimeToolingEventNumbersBooked {
		t.Fatalf("canonical roadmap references or allocation state drifted: %+v", roadmaps)
	}
	if registry.SafetyBoundary.anyAuthorized() {
		t.Fatal("event registry widened development-only authority")
	}

	if err := validateAllocations(registry.ActiveAllocations, historical.LastEvent); err != nil {
		t.Fatal(err)
	}
}

func TestProjectEventRegistryOptionalReceiptIntegrity(t *testing.T) {
	root := repositoryRoot(t)
	receiptFile := filepath.Join(root, filepath.FromSlash(registryReceiptPath))
	var receipt registryValidationReceipt
	if err := decodeStrictFile(receiptFile, &receipt); err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return
		}
		t.Fatalf("decode optional registry receipt: %v", err)
	}

	if receipt.SchemaVersion != "modops.project-event-registry-validation-receipt.v1" || !receipt.DevelopmentOnly {
		t.Fatal("unexpected registry receipt identity or authority boundary")
	}
	if receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeBuild || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptHeadRequiresIndependentRevalidation {
		t.Fatal("registry receipt sequencing flags are invalid")
	}
	if !lowercaseGitSHA.MatchString(receipt.ImplementationValidationHead) || !lowercaseGitSHA.MatchString(receipt.ImplementationTreeSHA) || receipt.ValidatedEvent168ReceiptSHA != "da1362f750411e70c9edca2c8df7fadbb1d05157" {
		t.Fatal("registry receipt Git identities are invalid or stale")
	}
	if receipt.ValidationRun.WorkflowRunID <= 0 || receipt.ValidationRun.JobID <= 0 || receipt.ValidationRun.AllRequiredJobs != "PASS" {
		t.Fatalf("registry validation run evidence is incomplete: %+v", receipt.ValidationRun)
	}

	expectedLanes := []string{
		"canonical_gofmt",
		"clean_working_tree",
		"exact_nine_file_delta",
		"full_repository_tests",
		"go_mod_verify",
		"go_vet",
		"registry_semantics",
		"utf16_secret_scan",
		"utf8_secret_scan",
		"workflow_tree_unchanged",
	}
	if len(receipt.ValidationLanes) != len(expectedLanes) {
		t.Fatalf("registry receipt validation lane count = %d, want %d", len(receipt.ValidationLanes), len(expectedLanes))
	}
	for _, lane := range expectedLanes {
		if receipt.ValidationLanes[lane] != "PASS" {
			t.Fatalf("registry receipt lane %q = %q, want PASS", lane, receipt.ValidationLanes[lane])
		}
	}

	expectedFiles := []string{
		registryPath,
		governanceDocPath,
		registryTestPath,
		"config/event166-operational-capacity-runtime-use-preflight-contract.json",
		"config/event167-operational-capacity-runtime-use-commit-contract.json",
		"config/event168-runtime-operational-execution-blockade-contract.json",
		"internal/retentionplan/operational_capacity_runtime_use_preflight_receipt_test.go",
		"internal/retentionplan/operational_capacity_runtime_use_commit_receipt_test.go",
		"internal/retentionplan/runtime_operational_execution_blockade_receipt_test.go",
	}
	if len(receipt.BoundFiles) != len(expectedFiles) {
		t.Fatalf("registry receipt bound-file count = %d, want %d", len(receipt.BoundFiles), len(expectedFiles))
	}
	if _, selfBound := receipt.BoundFiles[registryReceiptPath]; selfBound {
		t.Fatal("registry receipt must not bind itself")
	}

	touching := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", registryReceiptPath))
	if len(touching) != 1 {
		t.Fatalf("registry receipt must have exactly one immutable introduction commit: %v", touching)
	}
	receiptCommit := touching[0]
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptCommit))
	if len(parents) != 2 || parents[0] != receiptCommit || parents[1] != receipt.ImplementationValidationHead {
		t.Fatalf("registry receipt must have exactly the validated implementation parent: %v", parents)
	}
	if tree := gitOutput(t, root, "rev-parse", receipt.ImplementationValidationHead+"^{tree}"); tree != receipt.ImplementationTreeSHA {
		t.Fatalf("implementation tree mismatch: got %s want %s", tree, receipt.ImplementationTreeSHA)
	}
	changed := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", receipt.ImplementationValidationHead, receiptCommit))
	if len(changed) != 1 || changed[0] != registryReceiptPath {
		t.Fatalf("receipt commit must change only %s: %v", registryReceiptPath, changed)
	}
	if receiptBlob := gitOutput(t, root, "rev-parse", receiptCommit+":"+registryReceiptPath); receiptBlob != gitOutput(t, root, "rev-parse", "HEAD:"+registryReceiptPath) {
		t.Fatal("registry receipt bytes changed after immutable introduction")
	}
	if implementationWorkflows := gitOutput(t, root, "rev-parse", receipt.ImplementationValidationHead+":.github/workflows"); implementationWorkflows != gitOutput(t, root, "rev-parse", receiptCommit+":.github/workflows") {
		t.Fatal("registry receipt introduction changed workflow bytes")
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", receipt.ValidatedEvent168ReceiptSHA, receiptCommit)
	gitOutput(t, root, "merge-base", "--is-ancestor", receiptCommit, "HEAD")

	for _, path := range expectedFiles {
		binding, ok := receipt.BoundFiles[path]
		if !ok || !lowercaseGitSHA.MatchString(binding.GitBlobSHA) {
			t.Fatalf("missing or invalid blob binding for %s", path)
		}
		actual := gitOutput(t, root, "rev-parse", fmt.Sprintf("%s:%s", receipt.ImplementationValidationHead, path))
		if actual != binding.GitBlobSHA {
			t.Fatalf("historical blob mismatch for %s: got %s want %s", path, actual, binding.GitBlobSHA)
		}
	}
	if receipt.SafetyBoundary.anyAuthorized() {
		t.Fatal("registry receipt widened development-only authority")
	}
}

func TestProjectEventRegistryRejectsFailClosedAllocationDrift(t *testing.T) {
	base := []eventAllocation{{TrackID: "event170-runtime-operational-execution-policy-change-review", FirstEvent: 170, LastEvent: 170}}
	cases := []struct {
		name        string
		allocations []eventAllocation
		historical  int
	}{
		{"duplicate exact track", append(append([]eventAllocation{}, base...), eventAllocation{TrackID: base[0].TrackID, FirstEvent: 171, LastEvent: 171}), 169},
		{"trim equivalent track", []eventAllocation{{TrackID: " event170-runtime-operational-execution-policy-change-review", FirstEvent: 170, LastEvent: 170}}, 169},
		{"case equivalent track", []eventAllocation{{TrackID: "Event170-runtime-operational-execution-policy-change-review", FirstEvent: 170, LastEvent: 170}}, 169},
		{"invalid track id", []eventAllocation{{TrackID: "event170_runtime_operational_execution_policy_change_review", FirstEvent: 170, LastEvent: 170}}, 169},
		{"noncanonical input order", []eventAllocation{{TrackID: "event171-follow-up", FirstEvent: 171, LastEvent: 171}, base[0]}, 169},
		{"overlap", append(append([]eventAllocation{}, base...), eventAllocation{TrackID: "event170-overlap", FirstEvent: 170, LastEvent: 171}), 169},
		{"historical reuse", []eventAllocation{{TrackID: "event169-reuse", FirstEvent: 169, LastEvent: 169}}, 169},
		{"noncontiguous gap", append(append([]eventAllocation{}, base...), eventAllocation{TrackID: "event172-gap", FirstEvent: 172, LastEvent: 172}), 169},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			if err := validateAllocations(testCase.allocations, testCase.historical); err == nil {
				t.Fatal("allocation drift was accepted")
			}
		})
	}

	root := repositoryRoot(t)
	var registry projectEventRegistry
	strictJSONFile(t, filepath.Join(root, filepath.FromSlash(registryPath)), &registry)
	registry.NextUnallocatedEvent = 172
	if err := validateNextUnallocatedEvent(registry); err == nil {
		t.Fatal("wrong next-event value was accepted")
	}

	for _, raw := range []string{
		`{"unknown_top_level":true}`,
		`{"historical_event_range":{"unknown_nested":true}}`,
		`{"active_allocations":[{"unknown_nested":true}]}`,
	} {
		var decoded projectEventRegistry
		if err := decodeStrictJSON([]byte(raw), &decoded); err == nil {
			t.Fatalf("unknown field input was accepted: %s", raw)
		}
	}
}

func TestProjectEvent169AllocationGovernanceArtifactsAreStrict(t *testing.T) {
	root := repositoryRoot(t)
	const receiptPath = "config/event169-allocation-governance-validation-receipt.json"
	var receipt event169AllocationReceipt
	strictJSONFile(t, filepath.Join(root, filepath.FromSlash(receiptPath)), &receipt)
	implementationHead := receipt.ImplementationValidationHead
	artifacts := []struct {
		path   string
		schema string
	}{
		{"config/event169-allocation-governance-contract.json", "modops.event169-allocation-governance-contract.v1"},
		{"config/event169-allocation-governance-policy.json", "modops.event169-allocation-governance-policy.v1"},
		{"validation/checkpoints/event169-allocation-governance-v1.json", "modops.event169-allocation-governance-validation-request.v1"},
	}
	for _, artifactSpec := range artifacts {
		t.Run(artifactSpec.path, func(t *testing.T) {
			var artifact event169AllocationGovernanceArtifact
			strictJSONFile(t, filepath.Join(root, filepath.FromSlash(artifactSpec.path)), &artifact)
			if artifact.SchemaVersion != artifactSpec.schema || artifact.Event != 169 || artifact.ParentEvent != 168 || artifact.Scope != "DEVELOPMENT_ONLY_EVENT169_ALLOCATION_GOVERNANCE" || !artifact.DevelopmentOnly || !artifact.PlanningOnly || artifact.ProductionScopeIncluded {
				t.Fatalf("unexpected Event169 artifact identity or authority boundary: %+v", artifact)
			}
			if artifact.Event168ReceiptSHA != "da1362f750411e70c9edca2c8df7fadbb1d05157" || artifact.CanonicalSequencingReceiptSHA != "97d4b4f4a6b9207fa745017eaea62eaa9c5eef99" || artifact.DescendantHardeningReceiptSHA != "208552c3d990b44a04dbeb36c75ca61fa0a0260f" || artifact.RoutingBaseHead != "598a57fe8418a18c3bf006b1668308943fd37df4" || artifact.WorkflowTreeSHA != "5b627f11652604956208943637cbf1835f4758ec" {
				t.Fatal("Event169 artifact receipt or routing binding drifted")
			}
			if artifact.RegistryPath != registryPath || artifact.GovernanceDocumentPath != governanceDocPath || artifact.RegistryTestPath != registryTestPath || artifact.WorkflowPath != ".github/workflows/pr-event169-allocation-governance-self-hosted-validation.yml" {
				t.Fatal("Event169 artifact path binding drifted")
			}
			if artifact.ActiveAllocation.TrackID != "event169-runtime-operational-execution-policy-change-request" || artifact.ActiveAllocation.FirstEvent != 169 || artifact.ActiveAllocation.LastEvent != 169 || artifact.NextUnallocatedEvent != 170 || !artifact.StrictUnknownFieldReject || !artifact.CanonicalInputOrder || !artifact.ContiguousRanges || !artifact.NonSelfValidatingReceipt || artifact.AllocationActionAuthorized || artifact.SafetyBoundary.anyAuthorized() {
				t.Fatal("Event169 artifact allocation or safety boundary drifted")
			}
			if artifactSpec.schema == "modops.event169-allocation-governance-validation-request.v1" && (!artifact.FullRepositoryRegression || !artifact.Event151Through168 || !artifact.Event166Through168Receipt || !artifact.LegacyScale || !artifact.GoVet || !artifact.ReproducibleWindows || !artifact.ReadOnlyHardware || !artifact.SelfHostedCodeQLSARIF) {
				t.Fatal("Event169 validation checkpoint is incomplete")
			}
			expectedBoundFiles := []string{registryPath, governanceDocPath, registryTestPath, artifact.WorkflowPath}
			if len(artifact.BoundFiles) != len(expectedBoundFiles) {
				t.Fatalf("bound file count = %d, want %d", len(artifact.BoundFiles), len(expectedBoundFiles))
			}
			for _, path := range expectedBoundFiles {
				binding, ok := artifact.BoundFiles[path]
				if !ok || !lowercaseGitSHA.MatchString(binding.GitBlobSHA) {
					t.Fatalf("missing bound file %s", path)
				}
				if actual := gitOutput(t, root, "rev-parse", implementationHead+":"+path); actual != binding.GitBlobSHA {
					t.Fatalf("bound blob %s = %s, want %s", path, binding.GitBlobSHA, actual)
				}
			}
			if tree := gitOutput(t, root, "rev-parse", artifact.RoutingBaseHead+":.github/workflows"); tree != artifact.WorkflowTreeSHA || tree != gitOutput(t, root, "rev-parse", implementationHead+":.github/workflows") {
				t.Fatal("workflow tree binding drifted")
			}
		})
	}
}

func TestProjectEvent169AllocationGovernanceOptionalReceiptIntegrity(t *testing.T) {
	const receiptPath = "config/event169-allocation-governance-validation-receipt.json"
	root := repositoryRoot(t)
	var receipt event169AllocationReceipt
	if err := decodeStrictFile(filepath.Join(root, filepath.FromSlash(receiptPath)), &receipt); err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return
		}
		t.Fatalf("decode optional Event169 receipt: %v", err)
	}
	if err := decodeStrictJSON([]byte(`{"unknown_receipt_field":true}`), &event169AllocationReceipt{}); err == nil {
		t.Fatal("Event169 receipt unknown field was accepted")
	}
	if receipt.SchemaVersion != "modops.event169-allocation-governance-validation-receipt.v1" || receipt.Event != 169 || receipt.ParentEvent != 168 || receipt.Scope != "DEVELOPMENT_ONLY_EVENT169_ALLOCATION_GOVERNANCE" || !receipt.DevelopmentOnly || !receipt.PlanningOnly || receipt.ProductionScopeIncluded || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceiptCreation || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptHeadRequiresIndependentRevalidation {
		t.Fatal("Event169 receipt identity or flags are invalid")
	}
	if !lowercaseGitSHA.MatchString(receipt.ImplementationValidationHead) || !lowercaseGitSHA.MatchString(receipt.ImplementationTreeSHA) || receipt.RoutingBaseHead != "598a57fe8418a18c3bf006b1668308943fd37df4" || receipt.WorkflowTreeSHA != "5b627f11652604956208943637cbf1835f4758ec" || receipt.Event168ReceiptSHA != "da1362f750411e70c9edca2c8df7fadbb1d05157" || receipt.CanonicalSequencingReceiptSHA != "97d4b4f4a6b9207fa745017eaea62eaa9c5eef99" || receipt.DescendantHardeningReceiptSHA != "208552c3d990b44a04dbeb36c75ca61fa0a0260f" {
		t.Fatal("Event169 receipt Git bindings are invalid")
	}
	run := receipt.ImplementationValidationRun
	if run.WorkflowRunID <= 0 || run.PullRequestNumber <= 0 || run.ExactHeadQualityJobID <= 0 || run.ReproducibleWindowsAndHardwareJobID <= 0 || run.CodeQLSelfHostedJobID <= 0 || run.AllRequiredJobs != "PASS" {
		t.Fatal("Event169 receipt implementation run is incomplete")
	}
	lanes := receipt.ValidationLanes
	for _, lane := range []string{lanes.ExactHeadCheckout, lanes.SchemeBIsolation, lanes.CanonicalFormatting, lanes.FullRepositoryRegressionWithoutReceiptTestSkips, lanes.UTF8SecretScan, lanes.UTF16SecretScan, lanes.RegistrySemantics, lanes.Event166ReceiptContinuity, lanes.Event167ReceiptContinuity, lanes.Event168ReceiptContinuity, lanes.Event151Through168Continuity, lanes.Legacy30005000ScaleContinuity, lanes.GoVet, lanes.ReproducibleWindowsRuntimeIdentity, lanes.ReadOnlyHardwareValidation, lanes.SelfHostedCodeQLSARIF} {
		if lane != "PASS" {
			t.Fatal("Event169 receipt validation lane is not PASS")
		}
	}
	if lanes.WindowsRace.Classification != "DEFERRED_NO_GCC" || lanes.WindowsRace.TestsExecuted || lanes.WindowsRace.PassClaimed {
		t.Fatal("Event169 receipt Windows race classification is invalid")
	}
	expectedFiles := []string{registryPath, governanceDocPath, registryTestPath, "config/event169-allocation-governance-contract.json", "config/event169-allocation-governance-policy.json", "validation/checkpoints/event169-allocation-governance-v1.json", ".github/workflows/pr-event169-allocation-governance-self-hosted-validation.yml"}
	if len(receipt.BoundFiles) != len(expectedFiles) {
		t.Fatal("Event169 receipt bound-file cardinality is invalid")
	}
	if _, selfBound := receipt.BoundFiles[receiptPath]; selfBound {
		t.Fatal("Event169 receipt must not bind itself")
	}
	for _, path := range expectedFiles {
		binding, ok := receipt.BoundFiles[path]
		if !ok || !lowercaseGitSHA.MatchString(binding.GitBlobSHA) || binding.GitBlobSHA != gitOutput(t, root, "rev-parse", receipt.ImplementationValidationHead+":"+path) {
			t.Fatalf("Event169 receipt bound blob is invalid: %s", path)
		}
	}
	touching := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", receiptPath))
	if len(touching) != 1 {
		t.Fatal("Event169 receipt must have one immutable introduction")
	}
	receiptCommit := touching[0]
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptCommit))
	if len(parents) != 2 || parents[1] != receipt.ImplementationValidationHead {
		t.Fatal("Event169 receipt parent is not the implementation head")
	}
	implementationParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receipt.ImplementationValidationHead))
	if len(implementationParents) != 2 || implementationParents[1] != receipt.RoutingBaseHead {
		t.Fatal("Event169 implementation parent is not routing head")
	}
	if gitOutput(t, root, "rev-parse", receipt.ImplementationValidationHead+"^{tree}") != receipt.ImplementationTreeSHA {
		t.Fatal("Event169 implementation tree mismatch")
	}
	implementationDelta := nonEmptyLines(gitOutput(t, root, "diff", "--name-only", receipt.RoutingBaseHead+".."+receipt.ImplementationValidationHead))
	if len(implementationDelta) != 6 {
		t.Fatal("Event169 implementation delta cardinality is invalid")
	}
	for _, path := range expectedFiles[:6] {
		if !contains(implementationDelta, path) {
			t.Fatalf("Event169 implementation path missing: %s", path)
		}
	}
	receiptDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", receipt.ImplementationValidationHead, receiptCommit))
	if len(receiptDelta) != 1 || receiptDelta[0] != receiptPath {
		t.Fatal("Event169 receipt must be receipt-only")
	}
	if gitOutput(t, root, "rev-parse", receipt.RoutingBaseHead+":.github/workflows") != receipt.WorkflowTreeSHA || gitOutput(t, root, "rev-parse", receipt.ImplementationValidationHead+":.github/workflows") != receipt.WorkflowTreeSHA || gitOutput(t, root, "rev-parse", receiptCommit+":.github/workflows") != receipt.WorkflowTreeSHA {
		t.Fatal("Event169 receipt workflow tree mismatch")
	}
	for _, ancestor := range []string{receipt.Event168ReceiptSHA, receipt.CanonicalSequencingReceiptSHA, receipt.DescendantHardeningReceiptSHA, receipt.RoutingBaseHead, receipt.ImplementationValidationHead} {
		gitOutput(t, root, "merge-base", "--is-ancestor", ancestor, receiptCommit)
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", receiptCommit, "HEAD")
	if gitOutput(t, root, "rev-parse", "HEAD:"+receiptPath) != gitOutput(t, root, "rev-parse", receiptCommit+":"+receiptPath) {
		t.Fatal("Event169 receipt bytes changed after introduction")
	}
	if receipt.SafetyBoundary.anyAuthorized() {
		t.Fatal("Event169 receipt widened safety authority")
	}
}

func TestEvent170AllocationGovernanceV2ContractAndOptionalReceiptIntegrity(t *testing.T) {
	root := repositoryRoot(t)
	var contract event170AllocationGovernanceV2Contract
	strictJSONFile(t, filepath.Join(root, filepath.FromSlash(event170ContractPath)), &contract)

	if contract.SchemaVersion != "modops.event170-allocation-governance-v2-contract.v1" || contract.Event != 170 || contract.ParentEvent != 169 || contract.Scope != "DEVELOPMENT_ONLY_EVENT170_ALLOCATION_GOVERNANCE_V2" || !contract.DevelopmentOnly || !contract.PlanningOnly || contract.ProductionScopeIncluded {
		t.Fatalf("Event170 contract identity or authority boundary drifted: %+v", contract)
	}
	if contract.CanonicalPredecessorReceiptSHA != "03a8e320dd0030dc713ca25e72d44d87b1b06fe3" || contract.CanonicalPredecessorTreeSHA != "720d0a9a114c537e90414ee76f4cad24b58f285b" || contract.CanonicalPredecessorFunctionalReceiptPath != "config/event169-runtime-operational-execution-policy-change-request-validation-receipt.json" || contract.CanonicalPredecessorFunctionalReceiptBlobSHA != "9f30beb9a25d4425b17aec01657e8fc2a19b8913" {
		t.Fatal("Event170 contract canonical predecessor binding drifted")
	}
	if contract.Event169AllocationReceiptCommitSHA != "0cc59dc872e74bb7b87042be7e092019987a79a5" || contract.Event169AllocationReceiptBlobSHA != "35c04701a751bd05b895dbc4c3391da29d351b8b" || contract.Event169AcceptedHardeningReceiptCommitSHA != "766dee7016902986bbf5e048e5e8f6edc2e932b0" || contract.Event169AcceptedHardeningReceiptBlobSHA != "5e0150e787105d2c95786f69aeb588a46a8c8d60" {
		t.Fatal("Event170 contract final Event169 artifact binding drifted")
	}
	if contract.RoutingBaseHead != "9c1bfff6ed14124a98d0724d42705b1a29c503be" || !lowercaseGitSHA.MatchString(contract.WorkflowGitBlobSHA) || contract.RegistryPath != registryPath || contract.GovernanceDocumentPath != governanceDocPath || contract.RegistryTestPath != registryTestPath || contract.WorkflowPath != event170WorkflowPath {
		t.Fatal("Event170 contract route, workflow, or path binding drifted")
	}
	if allocation := contract.ActiveAllocation; allocation.TrackID != "event170-runtime-operational-execution-policy-change-review" || allocation.FirstEvent != 170 || allocation.LastEvent != 170 || contract.NextUnallocatedEvent != 171 {
		t.Fatalf("Event170 contract allocation binding drifted: %+v", allocation)
	}
	if !contract.StrictUnknownFieldReject || !contract.CanonicalInputOrder || !contract.ContiguousRanges || !contract.FullRepositoryRegression || !contract.GoModVerify || !contract.GoVet || !contract.UTF8SecretScan || !contract.UTF16SecretScan || !contract.ReproducibleWindows || !contract.ReadOnlyHardware || !contract.SelfHostedCodeQLSARIF || !contract.NonSelfValidatingReceipt || contract.AllocationActionAuthorized {
		t.Fatal("Event170 contract validation or authority policy drifted")
	}
	if contract.WindowsRace.Classification != "DEFERRED_NO_GCC" || contract.WindowsRace.TestsExecuted || contract.WindowsRace.PassClaimed {
		t.Fatal("Event170 contract Windows race classification drifted")
	}
	if contract.SafetyBoundary.anyAuthorized() {
		t.Fatal("Event170 contract widened development-only authority")
	}

	expectedFiles := []string{registryPath, governanceDocPath, registryTestPath, event170WorkflowPath}
	if len(contract.BoundFiles) != len(expectedFiles) {
		t.Fatalf("Event170 contract bound-file count = %d, want %d", len(contract.BoundFiles), len(expectedFiles))
	}
	for _, path := range expectedFiles {
		binding, ok := contract.BoundFiles[path]
		if !ok || !lowercaseGitSHA.MatchString(binding.GitBlobSHA) {
			t.Fatalf("missing or malformed Event170 bound file: %s", path)
		}
		if actual := gitOutput(t, root, "rev-parse", "3bc90fda2988af6972334b471b73338083f54cc5:"+path); actual != binding.GitBlobSHA {
			t.Fatalf("Event170 bound blob mismatch for %s: got %s want %s", path, actual, binding.GitBlobSHA)
		}
	}
	if contract.WorkflowGitBlobSHA != contract.BoundFiles[event170WorkflowPath].GitBlobSHA {
		t.Fatal("Event170 workflow blob is not bound consistently")
	}
	for _, raw := range []string{
		`{"unknown_contract_field":true}`,
		`{"active_allocation":{"unknown_nested":true}}`,
		`{"bound_files":{"x":{"unknown_nested":true}}}`,
	} {
		var decoded event170AllocationGovernanceV2Contract
		if err := decodeStrictJSON([]byte(raw), &decoded); err == nil {
			t.Fatalf("Event170 contract unknown field was accepted: %s", raw)
		}
	}

	var receipt event170AllocationGovernanceV2Receipt
	if err := decodeStrictFile(filepath.Join(root, filepath.FromSlash(event170ReceiptPath)), &receipt); err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return
		}
		t.Fatalf("decode optional Event170 receipt: %v", err)
	}
	if err := decodeStrictJSON([]byte(`{"unknown_receipt_field":true}`), &event170AllocationGovernanceV2Receipt{}); err == nil {
		t.Fatal("Event170 receipt unknown field was accepted")
	}
	if err := decodeStrictJSON([]byte(`{"validation_lanes":{"windows_race":{"unknown_nested":true}}}`), &event170AllocationGovernanceV2Receipt{}); err == nil {
		t.Fatal("Event170 receipt nested validation-lane unknown field was accepted")
	}
	if receipt.SchemaVersion != "modops.event170-allocation-governance-v2-validation-receipt.v1" || receipt.Event != 170 || receipt.ParentEvent != 169 || receipt.Scope != contract.Scope || !receipt.DevelopmentOnly || !receipt.PlanningOnly || receipt.ProductionScopeIncluded || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceiptCreation || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptHeadRequiresIndependentRevalidation {
		t.Fatal("Event170 receipt identity or sequencing flags are invalid")
	}
	if !lowercaseGitSHA.MatchString(receipt.ImplementationValidationHead) || !lowercaseGitSHA.MatchString(receipt.ImplementationTreeSHA) || !lowercaseGitSHA.MatchString(receipt.WorkflowTreeSHA) || receipt.RoutingBaseHead != contract.RoutingBaseHead || receipt.WorkflowGitBlobSHA != contract.WorkflowGitBlobSHA {
		t.Fatal("Event170 receipt Git bindings are invalid")
	}
	if receipt.CanonicalPredecessorReceiptSHA != contract.CanonicalPredecessorReceiptSHA || receipt.CanonicalPredecessorTreeSHA != contract.CanonicalPredecessorTreeSHA || receipt.CanonicalPredecessorFunctionalReceiptBlobSHA != contract.CanonicalPredecessorFunctionalReceiptBlobSHA || receipt.Event169AllocationReceiptCommitSHA != contract.Event169AllocationReceiptCommitSHA || receipt.Event169AllocationReceiptBlobSHA != contract.Event169AllocationReceiptBlobSHA || receipt.Event169AcceptedHardeningReceiptCommitSHA != contract.Event169AcceptedHardeningReceiptCommitSHA || receipt.Event169AcceptedHardeningReceiptBlobSHA != contract.Event169AcceptedHardeningReceiptBlobSHA {
		t.Fatal("Event170 receipt canonical predecessor or Event169 defense-in-depth binding drifted")
	}
	if receipt.ValidationRun.WorkflowRunID <= 0 || receipt.ValidationRun.PullRequestNumber <= 0 || receipt.ValidationRun.ExactHeadQualityJobID <= 0 || receipt.ValidationRun.ReproducibleWindowsAndHardwareJobID <= 0 || receipt.ValidationRun.CodeQLSelfHostedJobID <= 0 || receipt.ValidationRun.AllRequiredJobs != "PASS" {
		t.Fatal("Event170 receipt validation run is incomplete")
	}
	if receipt.SafetyBoundary.anyAuthorized() {
		t.Fatal("Event170 receipt widened development-only authority")
	}
	lanes := receipt.ValidationLanes
	for _, lane := range []string{lanes.ExactHeadCheckout, lanes.SchemeBIsolation, lanes.CanonicalEvent169PredecessorBinding, lanes.Event169AllocationReceiptContinuity, lanes.Event169HardeningReceiptContinuity, lanes.CanonicalFormatting, lanes.GoModVerify, lanes.FullRepositoryRegressionWithoutReceiptSkips, lanes.UTF8SecretScan, lanes.UTF16SecretScan, lanes.Event170MachineAllocationSemantics, lanes.Legacy30005000ScaleContinuity, lanes.GoVet, lanes.ReproducibleWindowsRuntimeIdentity, lanes.ReadOnlyHardwareValidation, lanes.SelfHostedCodeQLSARIF} {
		if lane != "PASS" {
			t.Fatal("Event170 receipt validation lane is not PASS")
		}
	}
	if lanes.WindowsRace.Classification != "DEFERRED_NO_GCC" || lanes.WindowsRace.TestsExecuted || lanes.WindowsRace.PassClaimed {
		t.Fatal("Event170 receipt Windows race lane is untruthful")
	}
	receiptExpectedFiles := []string{registryPath, governanceDocPath, registryTestPath, event170ContractPath, event170WorkflowPath}
	if len(receipt.BoundFiles) != len(receiptExpectedFiles) {
		t.Fatal("Event170 receipt bound-file cardinality is invalid")
	}
	for _, path := range receiptExpectedFiles {
		binding, ok := receipt.BoundFiles[path]
		if !ok || !lowercaseGitSHA.MatchString(binding.GitBlobSHA) || binding.GitBlobSHA != gitOutput(t, root, "rev-parse", receipt.ImplementationValidationHead+":"+path) {
			t.Fatalf("Event170 receipt bound blob is invalid: %s", path)
		}
	}
	if tree := gitOutput(t, root, "rev-parse", receipt.ImplementationValidationHead+"^{tree}"); tree != receipt.ImplementationTreeSHA {
		t.Fatal("Event170 receipt implementation tree mismatch")
	}
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receipt.ImplementationValidationHead))
	if len(parents) != 2 || parents[1] != receipt.RoutingBaseHead {
		t.Fatal("Event170 receipt implementation parent is not routing head")
	}
	touching := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event170ReceiptPath))
	if len(touching) != 1 {
		t.Fatal("Event170 receipt must have exactly one immutable introduction")
	}
	receiptCommit := touching[0]
	parents = strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptCommit))
	if len(parents) != 2 || parents[1] != receipt.ImplementationValidationHead {
		t.Fatal("Event170 receipt parent is not the implementation head")
	}
	if changed := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", receipt.ImplementationValidationHead, receiptCommit)); len(changed) != 1 || changed[0] != event170ReceiptPath {
		t.Fatal("Event170 receipt must be receipt-only")
	}
	workflowTree := gitOutput(t, root, "rev-parse", receipt.RoutingBaseHead+":.github/workflows")
	if workflowTree != receipt.WorkflowTreeSHA || workflowTree != gitOutput(t, root, "rev-parse", receipt.ImplementationValidationHead+":.github/workflows") || workflowTree != gitOutput(t, root, "rev-parse", receiptCommit+":.github/workflows") {
		t.Fatal("Event170 receipt workflow tree continuity failed")
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", receiptCommit, "HEAD")
	if gitOutput(t, root, "rev-parse", "HEAD:"+event170ReceiptPath) != gitOutput(t, root, "rev-parse", receiptCommit+":"+event170ReceiptPath) {
		t.Fatal("Event170 receipt bytes changed after introduction")
	}
}

func contains(values []string, target string) bool {
	for _, value := range values {
		if value == target {
			return true
		}
	}
	return false
}

func validateAllocations(allocations []eventAllocation, historicalLast int) error {
	if len(allocations) == 0 {
		return errors.New("at least one active allocation is required")
	}
	seenTracks := make(map[string]struct{}, len(allocations))
	previousLast := historicalLast
	for _, allocation := range allocations {
		if allocation.TrackID != strings.TrimSpace(allocation.TrackID) || !canonicalTrackID.MatchString(allocation.TrackID) {
			return fmt.Errorf("invalid canonical event track %q", allocation.TrackID)
		}
		if allocation.FirstEvent <= historicalLast || allocation.LastEvent < allocation.FirstEvent || allocation.FirstEvent != previousLast+1 {
			return fmt.Errorf("noncanonical, historical, overlapping, or noncontiguous allocation: %+v", allocation)
		}
		if _, exists := seenTracks[allocation.TrackID]; exists {
			return fmt.Errorf("duplicate event track %q", allocation.TrackID)
		}
		seenTracks[allocation.TrackID] = struct{}{}
		previousLast = allocation.LastEvent
	}
	return nil
}

func validateNextUnallocatedEvent(registry projectEventRegistry) error {
	if len(registry.ActiveAllocations) == 0 {
		return errors.New("next unallocated event requires an active allocation")
	}
	if next := registry.ActiveAllocations[len(registry.ActiveAllocations)-1].LastEvent + 1; registry.NextUnallocatedEvent != next {
		return fmt.Errorf("next unallocated event = %d, want %d", registry.NextUnallocatedEvent, next)
	}
	return nil
}

func (boundary safetyBoundary) anyAuthorized() bool {
	return boundary.SourcePromotionAuthorized || boundary.ProductionMergeAuthorized || boundary.RuntimeActionAuthorized || boundary.GameOrMO2AccessAuthorized || boundary.FilesystemMutationAuthorized || boundary.InstallationAuthorized || boundary.MODActivationAuthorized || boundary.AutomaticMODDeletionAuthorized || boundary.LOOTOrLoadOrderApplyAuthorized || boundary.FormalProfileWriteAuthorized || boundary.CloudAutomaticInvocationAuthorized || boundary.PublicReleaseAuthorized
}

func repositoryRoot(t *testing.T) string {
	t.Helper()
	root, err := filepath.Abs(filepath.Join("..", ".."))
	if err != nil {
		t.Fatalf("resolve repository root: %v", err)
	}
	return root
}

func strictJSONFile(t *testing.T, path string, destination any) {
	t.Helper()
	if err := decodeStrictFile(path, destination); err != nil {
		t.Fatalf("decode %s: %v", path, err)
	}
}

func decodeStrictFile(path string, destination any) error {
	raw, err := os.ReadFile(path)
	if err != nil {
		return err
	}
	return decodeStrictJSON(raw, destination)
}

func decodeStrictJSON(raw []byte, destination any) error {
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(destination); err != nil {
		return err
	}
	var trailing any
	if err := decoder.Decode(&trailing); err != io.EOF {
		return fmt.Errorf("trailing JSON content: %w", err)
	}
	return nil
}

func gitOutput(t *testing.T, root string, arguments ...string) string {
	t.Helper()
	commandArguments := append([]string{"-C", root}, arguments...)
	output, err := exec.Command("git", commandArguments...).CombinedOutput()
	if err != nil {
		t.Fatalf("git %s failed: %v\n%s", strings.Join(arguments, " "), err, output)
	}
	return strings.TrimSpace(string(output))
}

func nonEmptyLines(value string) []string {
	var lines []string
	for _, line := range strings.Split(strings.ReplaceAll(value, "\r\n", "\n"), "\n") {
		if trimmed := strings.TrimSpace(line); trimmed != "" {
			lines = append(lines, filepath.ToSlash(trimmed))
		}
	}
	return lines
}
