package projectgovernance

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"io"
	"os"
	"path/filepath"
	"reflect"
	"regexp"
	"sort"
	"strings"
	"testing"
)

const (
	event176CapabilityImplementationContractPath = "config/event176-creation-kit-papyrus-capability-attestation-implementation-v1-contract.json"
	event176CapabilityImplementationReceiptPath  = "config/event176-creation-kit-papyrus-capability-attestation-implementation-v1-validation-receipt.json"
)

type event176CapabilityImplementationContract struct {
	SchemaVersion                           string            `json:"schema_version"`
	Event                                   int               `json:"event"`
	ParentEvent                             int               `json:"parent_event"`
	Scope                                   string            `json:"scope"`
	DevelopmentOnly                         bool              `json:"development_only"`
	PhaseBOnly                              bool              `json:"phase_b_only"`
	AttestationStates                       []string          `json:"attestation_states"`
	CanonicalCapabilities                   []string          `json:"canonical_capabilities"`
	CapabilitySubstitutionAllowed           bool              `json:"capability_substitution_allowed"`
	ExactRegistrationBindingRequired        bool              `json:"exact_registration_binding_required"`
	LeastPrivilegeObservedModeRequired      bool              `json:"least_privilege_observed_mode_required"`
	PapyrusCompilerHeaderExactMatchRequired bool              `json:"papyrus_compiler_header_exact_match_required"`
	PapyrusIncludeOrderEvidenceRequired     bool              `json:"papyrus_include_order_evidence_required"`
	PapyrusExternalProbeOnly                bool              `json:"papyrus_external_probe_only"`
	PluginValidationPolicies                []string          `json:"plugin_validation_policies"`
	PluginSourcePreservationRequired        bool              `json:"plugin_source_preservation_required"`
	IsolatedOutputCapabilities              []string          `json:"isolated_output_capabilities"`
	DisposableIsolatedWorkspaceRequired     bool              `json:"disposable_isolated_workspace_required"`
	SourceMutationObservedAllowed           bool              `json:"source_mutation_observed_allowed"`
	GameDataWriteObservedAllowed            bool              `json:"game_data_write_observed_allowed"`
	PromotionRequiredBeforeAnyApply         bool              `json:"promotion_required_before_any_apply"`
	ExternalProbeEvidenceOnly               bool              `json:"external_probe_evidence_only"`
	AttestationGrantsRuntimeAuthority       bool              `json:"attestation_grants_runtime_authority"`
	SupportedToolbarState                   string            `json:"supported_toolbar_state"`
	UnsupportedToolbarState                 string            `json:"unsupported_toolbar_state"`
	UnknownToolbarState                     string            `json:"unknown_toolbar_state"`
	SeparateRuntimeGateRequired             bool              `json:"separate_runtime_gate_required"`
	WorkflowPath                            string            `json:"workflow_path"`
	PredecessorAllocationReceiptPath        string            `json:"predecessor_allocation_receipt_path"`
	BoundFileSHA256                         map[string]string `json:"bound_file_sha256"`
	ReceiptBinding                          struct {
		ReceiptPath                                string `json:"receipt_path"`
		Algorithm                                  string `json:"algorithm"`
		ReceiptMayNotBindItself                    bool   `json:"receipt_may_not_bind_itself"`
		ImplementationBytesBoundToReceiptParent    bool   `json:"implementation_bytes_bound_to_receipt_parent"`
		IndependentReceiptHeadRevalidationRequired bool   `json:"independent_receipt_head_revalidation_required"`
		CommitOrWorkflowIDsPersistedInReceipt      bool   `json:"commit_or_workflow_ids_persisted_in_receipt"`
	} `json:"receipt_binding"`
	PublicReleaseBoundary struct {
		PublicSnapshotAuthorized                           bool   `json:"public_snapshot_authorized"`
		CleanExportWithoutInheritedGitHistoryRequired      bool   `json:"clean_export_without_inherited_git_history_required_before_future_public_snapshot"`
		RequiredPrivacyCheck                               string `json:"required_privacy_check"`
		PrivacyOrSecretFindingFailsClosed                  bool   `json:"privacy_or_secret_finding_fails_closed"`
		DevelopmentRepositoryIdentityAllowedInPublicOutput bool   `json:"development_repository_identity_allowed_in_public_facing_output"`
		DevelopmentCommitIdentityAllowedInPublicOutput     bool   `json:"development_commit_identity_allowed_in_public_facing_output"`
		LocalAbsolutePathAllowedInPublicOutput             bool   `json:"local_absolute_path_allowed_in_public_facing_output"`
		WorkflowJobArtifactIdentityAllowedInPublicOutput   bool   `json:"workflow_job_check_artifact_identity_allowed_in_public_facing_output"`
	} `json:"public_release_boundary"`
	SafetyBoundary struct {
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
	} `json:"safety_boundary"`
}

func TestEvent176CreationKitPapyrusCapabilityAttestationImplementationV1Contract(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, event176CapabilityImplementationContractPath)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	var contract event176CapabilityImplementationContract
	event176CapabilityDecodeStrictJSON(t, raw, &contract)

	if contract.SchemaVersion != "modops.event176-creation-kit-papyrus-capability-attestation-implementation-contract.v1" || contract.Event != 176 || contract.ParentEvent != 175 || contract.Scope != "DEVELOPMENT_ONLY_EVENT176_CREATION_KIT_PAPYRUS_CAPABILITY_ATTESTATION_PHASE_B_IMPLEMENTATION" || !contract.DevelopmentOnly || !contract.PhaseBOnly {
		t.Fatal("Event176 capability-attestation implementation contract identity is invalid")
	}
	if !reflect.DeepEqual(contract.AttestationStates, []string{"SUPPORTED", "UNSUPPORTED", "UNKNOWN"}) || contract.CapabilitySubstitutionAllowed || !contract.ExactRegistrationBindingRequired || !contract.LeastPrivilegeObservedModeRequired || !contract.PapyrusCompilerHeaderExactMatchRequired || !contract.PapyrusIncludeOrderEvidenceRequired || !contract.PapyrusExternalProbeOnly {
		t.Fatal("Event176 capability-attestation state or Papyrus requirements are widened")
	}
	wantCapabilities := []string{"papyrus_compile", "plugin_load_validate", "plugin_authoring", "quest_dialogue_authoring", "navmesh_authoring", "facegen_generation", "archive_packaging"}
	if !reflect.DeepEqual(contract.CanonicalCapabilities, wantCapabilities) {
		t.Fatalf("canonical capabilities = %#v, want %#v", contract.CanonicalCapabilities, wantCapabilities)
	}
	if !reflect.DeepEqual(contract.PluginValidationPolicies, []string{"NO_SAVE", "DISPOSABLE_COPY"}) || !contract.PluginSourcePreservationRequired {
		t.Fatal("Event176 plugin validation contract is incomplete")
	}
	wantIsolated := []string{"plugin_authoring", "quest_dialogue_authoring", "navmesh_authoring", "facegen_generation", "archive_packaging"}
	if !reflect.DeepEqual(contract.IsolatedOutputCapabilities, wantIsolated) || !contract.DisposableIsolatedWorkspaceRequired || contract.SourceMutationObservedAllowed || contract.GameDataWriteObservedAllowed || !contract.PromotionRequiredBeforeAnyApply || !contract.ExternalProbeEvidenceOnly || contract.AttestationGrantsRuntimeAuthority {
		t.Fatal("Event176 isolated-output or authority boundary is widened")
	}
	if contract.SupportedToolbarState != "READY_FOR_SEPARATE_RUNTIME_GATE" || contract.UnsupportedToolbarState != "BLOCKED_UNSUPPORTED" || contract.UnknownToolbarState != "BLOCKED_UNKNOWN" || !contract.SeparateRuntimeGateRequired {
		t.Fatal("Event176 toolbar state contract is invalid")
	}
	if contract.WorkflowPath != ".github/workflows/pr-event176-creation-kit-papyrus-capability-attestation-implementation-v1-r2-self-hosted-validation.yml" || contract.PredecessorAllocationReceiptPath != "config/event176-creation-kit-papyrus-capability-attestation-allocation-governance-v1-validation-receipt.json" {
		t.Fatal("Event176 implementation lineage paths are invalid")
	}

	wantBoundPaths := []string{
		"internal/localtoolattestation/attestation.go",
		"internal/localtoolattestation/attestation_test.go",
		"internal/projectgovernance/event176_creation_kit_papyrus_capability_attestation_implementation_v1_contract_test.go",
		"internal/projectgovernance/event176_creation_kit_papyrus_capability_attestation_implementation_v1_receipt_test.go",
	}
	if got := event176CapabilitySortedKeys(contract.BoundFileSHA256); !reflect.DeepEqual(got, wantBoundPaths) {
		t.Fatalf("bound file set = %#v, want %#v", got, wantBoundPaths)
	}
	for _, path := range wantBoundPaths {
		want := contract.BoundFileSHA256[path]
		if !event176CapabilityValidSHA256(want) {
			t.Fatalf("bound SHA-256 for %s is invalid", path)
		}
		if got := event176CapabilitySHA256(event176CapabilityReadFile(t, root, path)); got != want {
			t.Fatalf("bound SHA-256 mismatch for %s: got %s want %s", path, got, want)
		}
	}

	if contract.ReceiptBinding.ReceiptPath != event176CapabilityImplementationReceiptPath || contract.ReceiptBinding.Algorithm != "SHA-256" || !contract.ReceiptBinding.ReceiptMayNotBindItself || !contract.ReceiptBinding.ImplementationBytesBoundToReceiptParent || !contract.ReceiptBinding.IndependentReceiptHeadRevalidationRequired || contract.ReceiptBinding.CommitOrWorkflowIDsPersistedInReceipt {
		t.Fatal("Event176 receipt binding policy is invalid")
	}
	if contract.PublicReleaseBoundary.PublicSnapshotAuthorized || !contract.PublicReleaseBoundary.CleanExportWithoutInheritedGitHistoryRequired || contract.PublicReleaseBoundary.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !contract.PublicReleaseBoundary.PrivacyOrSecretFindingFailsClosed || contract.PublicReleaseBoundary.DevelopmentRepositoryIdentityAllowedInPublicOutput || contract.PublicReleaseBoundary.DevelopmentCommitIdentityAllowedInPublicOutput || contract.PublicReleaseBoundary.LocalAbsolutePathAllowedInPublicOutput || contract.PublicReleaseBoundary.WorkflowJobArtifactIdentityAllowedInPublicOutput {
		t.Fatal("Event176 public-release privacy boundary is widened")
	}
	if !event176CapabilitySafetyBoundaryClosed(contract) {
		t.Fatal("Event176 implementation contract opens a forbidden safety authority")
	}
}

func event176CapabilitySafetyBoundaryClosed(contract event176CapabilityImplementationContract) bool {
	s := contract.SafetyBoundary
	return !s.SourcePromotionAuthorized && !s.ProductionMergeAuthorized && !s.RuntimeActionAuthorized && !s.RuntimeOperationalExecutionAuthorized && !s.GameOrMO2ExecutionAuthorized && !s.FilesystemMutationAuthorized && !s.InstallationAuthorized && !s.ModActivationAuthorized && !s.AutomaticModDeletionAuthorized && !s.LootOrLoadOrderApplyAuthorized && !s.FormalProfileWriteAuthorized && !s.CloudAutomaticInvocationAuthorized && !s.PublicReleaseAuthorized
}

func event176CapabilityImplementationRepositoryRoot(t *testing.T) string {
	t.Helper()
	dir, err := os.Getwd()
	if err != nil {
		t.Fatal(err)
	}
	for {
		if _, err := os.Stat(filepath.Join(dir, "go.mod")); err == nil {
			return dir
		}
		parent := filepath.Dir(dir)
		if parent == dir {
			t.Fatal("repository root not found")
		}
		dir = parent
	}
}

func event176CapabilityReadFile(t *testing.T, root, path string) []byte {
	t.Helper()
	raw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(path)))
	if err != nil {
		t.Fatalf("read %s: %v", path, err)
	}
	return raw
}

func event176CapabilityDecodeStrictJSON(t *testing.T, raw []byte, dst any) {
	t.Helper()
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(dst); err != nil {
		t.Fatalf("strict JSON decode failed: %v", err)
	}
	var trailing any
	if err := decoder.Decode(&trailing); err != io.EOF {
		t.Fatalf("JSON contains trailing or malformed data: %v", err)
	}
}

func event176CapabilitySHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func event176CapabilityValidSHA256(value string) bool {
	if len(value) != 64 || strings.ToUpper(value) != value {
		return false
	}
	_, err := hex.DecodeString(value)
	return err == nil
}

func event176CapabilitySortedKeys(values map[string]string) []string {
	keys := make([]string, 0, len(values))
	for key := range values {
		keys = append(keys, key)
	}
	sort.Strings(keys)
	return keys
}

func event176CapabilityAssertPublicFacingPrivacyShape(t *testing.T, raw []byte) {
	t.Helper()
	text := string(raw)
	for _, forbidden := range []string{`"workflow_run_id":`, `"job_id":`, `"check_suite_id":`, `"artifact_id":`, "github.com/", "api.github.com/"} {
		if strings.Contains(strings.ToLower(text), strings.ToLower(forbidden)) {
			t.Fatalf("public-facing governance evidence contains forbidden development identity marker %q", forbidden)
		}
	}
	if regexp.MustCompile(`(?i)\b[0-9a-f]{40}\b`).MatchString(text) {
		t.Fatal("public-facing governance evidence contains a project-internal commit/head-like SHA")
	}
	if regexp.MustCompile(`(?i)([a-z]:\\\\|/users/|/home/)`).MatchString(text) {
		t.Fatal("public-facing governance evidence contains an absolute local path shape")
	}
}
