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
	"sort"
	"strings"
	"testing"
)

const (
	registrySchema      = "modops.project-event-registry.v2"
	registryReceiptPath = "config/project-event-registry-validation-receipt.json"
	registryPath        = "config/project-event-registry.json"
	governanceDocPath   = "docs/PROJECT_GOVERNANCE.md"
	registryTestPath    = "internal/projectgovernance/event_registry_test.go"
)

var lowercaseGitSHA = regexp.MustCompile(`^[0-9a-f]{40}$`)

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

func TestProjectEventRegistryIsCanonicalAndNonOverlapping(t *testing.T) {
	root := repositoryRoot(t)
	var registry projectEventRegistry
	strictJSONFile(t, filepath.Join(root, filepath.FromSlash(registryPath)), &registry)

	if registry.SchemaVersion != registrySchema || !registry.DevelopmentOnly {
		t.Fatal("unexpected event registry schema or authority boundary")
	}
	if registry.LatestValidatedEvent != 168 {
		t.Fatalf("latest independently validated event = %d, want 168", registry.LatestValidatedEvent)
	}
	if !lowercaseGitSHA.MatchString(registry.LatestValidatedReceiptSHA) || registry.LatestValidatedReceiptSHA != "da1362f750411e70c9edca2c8df7fadbb1d05157" {
		t.Fatalf("latest validated receipt identity is invalid or stale: %q", registry.LatestValidatedReceiptSHA)
	}

	historical := registry.HistoricalEventRange
	if historical.FirstEvent != 1 || historical.LastEvent != registry.LatestValidatedEvent || !historical.ReallocationProhibited {
		t.Fatalf("historical range is not closed against reallocation: %+v", historical)
	}
	if len(registry.ActiveAllocations) != 0 {
		t.Fatalf("event numbers were preallocated without an approved successor scope: %+v", registry.ActiveAllocations)
	}
	if registry.NextUnallocatedEvent != registry.LatestValidatedEvent+1 || registry.NextUnallocatedEvent != 169 {
		t.Fatalf("next unallocated event = %d, want 169", registry.NextUnallocatedEvent)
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

	validateAllocations(t, registry.ActiveAllocations, historical.LastEvent)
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

func validateAllocations(t *testing.T, allocations []eventAllocation, historicalLast int) {
	t.Helper()
	if len(allocations) == 0 {
		return
	}
	copyOf := append([]eventAllocation(nil), allocations...)
	sort.Slice(copyOf, func(i, j int) bool { return copyOf[i].FirstEvent < copyOf[j].FirstEvent })
	seenTracks := make(map[string]struct{}, len(copyOf))
	previousLast := historicalLast
	for _, allocation := range copyOf {
		if strings.TrimSpace(allocation.TrackID) == "" || allocation.FirstEvent <= historicalLast || allocation.LastEvent < allocation.FirstEvent || allocation.FirstEvent <= previousLast {
			t.Fatalf("invalid or overlapping event allocation: %+v", allocation)
		}
		if _, exists := seenTracks[allocation.TrackID]; exists {
			t.Fatalf("duplicate event track %q", allocation.TrackID)
		}
		seenTracks[allocation.TrackID] = struct{}{}
		previousLast = allocation.LastEvent
	}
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
