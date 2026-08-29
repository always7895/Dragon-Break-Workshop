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
	event175ImplementationContractPath = "config/event175-local-tool-registry-toolbar-implementation-v1-contract.json"
	event175ImplementationReceiptPath  = "config/event175-local-tool-registry-toolbar-implementation-v1-validation-receipt.json"
)

type event175ImplementationContract struct {
	SchemaVersion                            string            `json:"schema_version"`
	Event                                    int               `json:"event"`
	ParentEvent                              int               `json:"parent_event"`
	Scope                                    string            `json:"scope"`
	DevelopmentOnly                          bool              `json:"development_only"`
	PhaseAOnly                               bool              `json:"phase_a_only"`
	ToolType                                 string            `json:"tool_type"`
	PrivateDiscoveryPathsNotSerializable     bool              `json:"private_discovery_paths_not_serializable"`
	OpaqueToolAndRootIdentityRequired        bool              `json:"opaque_tool_and_root_identity_required"`
	ExecutableProductVersionRequired         bool              `json:"executable_product_version_required"`
	PEArchitectureRequired                   bool              `json:"pe_architecture_required"`
	SignerMetadataWhenAvailable              bool              `json:"signer_metadata_when_available"`
	SizeSHA256Required                       bool              `json:"size_sha256_required"`
	RuntimeChannelRequired                   bool              `json:"runtime_channel_required"`
	CompilerHeaderIdentityRequired           bool              `json:"compiler_header_identity_required"`
	LaunchModes                              []string          `json:"launch_modes"`
	ToolbarCapabilities                      []string          `json:"toolbar_capabilities"`
	InitialCapabilityState                   string            `json:"initial_capability_state"`
	CapabilitySpecificToolbarActions         bool              `json:"capability_specific_toolbar_actions"`
	LeastPrivilegeModeSelectionRequired      bool              `json:"least_privilege_mode_selection_required"`
	CapabilitySubstitutionAllowed            bool              `json:"capability_substitution_allowed"`
	DriftInvalidatesAffectedCapabilitiesOnly bool              `json:"drift_invalidates_affected_capabilities_only"`
	BoundFileSHA256                          map[string]string `json:"bound_file_sha256"`
	ReceiptBinding                           struct {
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

func TestEvent175LocalToolRegistryToolbarImplementationV1Contract(t *testing.T) {
	root := event175ImplementationRepositoryRoot(t)
	raw := event175ReadFile(t, root, event175ImplementationContractPath)
	event175AssertPublicFacingPrivacyShape(t, raw)
	var contract event175ImplementationContract
	event175DecodeStrictJSON(t, raw, &contract)

	if contract.SchemaVersion != "modops.event175-local-tool-registry-toolbar-implementation-contract.v1" || contract.Event != 175 || contract.ParentEvent != 174 || contract.Scope != "DEVELOPMENT_ONLY_EVENT175_LOCAL_TOOL_REGISTRY_TOOLBAR_PHASE_A_IMPLEMENTATION" || !contract.DevelopmentOnly || !contract.PhaseAOnly || contract.ToolType != "creation_kit_skyrim_se" {
		t.Fatal("Event175 implementation contract identity is invalid")
	}
	if !contract.PrivateDiscoveryPathsNotSerializable || !contract.OpaqueToolAndRootIdentityRequired || !contract.ExecutableProductVersionRequired || !contract.PEArchitectureRequired || !contract.SignerMetadataWhenAvailable || !contract.SizeSHA256Required || !contract.RuntimeChannelRequired || !contract.CompilerHeaderIdentityRequired || !contract.CapabilitySpecificToolbarActions || !contract.LeastPrivilegeModeSelectionRequired || contract.CapabilitySubstitutionAllowed || !contract.DriftInvalidatesAffectedCapabilitiesOnly {
		t.Fatal("Event175 implementation contract requirements are incomplete or widened")
	}
	wantModes := []string{"isolated_workspace", "mo2_vfs", "native"}
	if !reflect.DeepEqual(contract.LaunchModes, wantModes) {
		t.Fatalf("launch modes = %#v, want %#v", contract.LaunchModes, wantModes)
	}
	wantCapabilities := []string{"papyrus_compile", "plugin_load_validate", "plugin_authoring", "quest_dialogue_authoring", "navmesh_authoring", "facegen_generation", "archive_packaging"}
	if !reflect.DeepEqual(contract.ToolbarCapabilities, wantCapabilities) || contract.InitialCapabilityState != "UNATTESTED" {
		t.Fatal("Event175 toolbar capability contract is invalid")
	}

	wantBoundPaths := []string{
		".github/workflows/pr-event175-local-tool-registry-toolbar-implementation-v1-validation.yml",
		"internal/localtoolregistry/registry.go",
		"internal/localtoolregistry/registry_test.go",
		"internal/projectgovernance/event175_local_tool_registry_toolbar_implementation_v1_contract_test.go",
		"internal/projectgovernance/event175_local_tool_registry_toolbar_implementation_v1_receipt_test.go",
	}
	if got := event175SortedKeys(contract.BoundFileSHA256); !reflect.DeepEqual(got, wantBoundPaths) {
		t.Fatalf("bound file set = %#v, want %#v", got, wantBoundPaths)
	}
	for _, path := range wantBoundPaths {
		want := contract.BoundFileSHA256[path]
		if !event175ValidSHA256(want) {
			t.Fatalf("bound SHA-256 for %s is invalid", path)
		}
		if got := event175SHA256(event175ReadFile(t, root, path)); got != want {
			t.Fatalf("bound SHA-256 mismatch for %s: got %s want %s", path, got, want)
		}
	}

	if contract.ReceiptBinding.ReceiptPath != event175ImplementationReceiptPath || contract.ReceiptBinding.Algorithm != "SHA-256" || !contract.ReceiptBinding.ReceiptMayNotBindItself || !contract.ReceiptBinding.ImplementationBytesBoundToReceiptParent || !contract.ReceiptBinding.IndependentReceiptHeadRevalidationRequired || contract.ReceiptBinding.CommitOrWorkflowIDsPersistedInReceipt {
		t.Fatal("Event175 receipt binding policy is invalid")
	}
	if contract.PublicReleaseBoundary.PublicSnapshotAuthorized || !contract.PublicReleaseBoundary.CleanExportWithoutInheritedGitHistoryRequired || contract.PublicReleaseBoundary.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !contract.PublicReleaseBoundary.PrivacyOrSecretFindingFailsClosed || contract.PublicReleaseBoundary.DevelopmentRepositoryIdentityAllowedInPublicOutput || contract.PublicReleaseBoundary.DevelopmentCommitIdentityAllowedInPublicOutput || contract.PublicReleaseBoundary.LocalAbsolutePathAllowedInPublicOutput || contract.PublicReleaseBoundary.WorkflowJobArtifactIdentityAllowedInPublicOutput {
		t.Fatal("Event175 public-release privacy boundary is widened")
	}
	if !event175SafetyBoundaryClosed(contract) {
		t.Fatal("Event175 implementation contract opens a forbidden safety authority")
	}
}

func event175SafetyBoundaryClosed(contract event175ImplementationContract) bool {
	s := contract.SafetyBoundary
	return !s.SourcePromotionAuthorized && !s.ProductionMergeAuthorized && !s.RuntimeActionAuthorized && !s.RuntimeOperationalExecutionAuthorized && !s.GameOrMO2ExecutionAuthorized && !s.FilesystemMutationAuthorized && !s.InstallationAuthorized && !s.ModActivationAuthorized && !s.AutomaticModDeletionAuthorized && !s.LootOrLoadOrderApplyAuthorized && !s.FormalProfileWriteAuthorized && !s.CloudAutomaticInvocationAuthorized && !s.PublicReleaseAuthorized
}

func event175ImplementationRepositoryRoot(t *testing.T) string {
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

func event175ReadFile(t *testing.T, root, path string) []byte {
	t.Helper()
	raw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(path)))
	if err != nil {
		t.Fatalf("read %s: %v", path, err)
	}
	return raw
}

func event175DecodeStrictJSON(t *testing.T, raw []byte, dst any) {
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

func event175SHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func event175ValidSHA256(value string) bool {
	if len(value) != 64 || strings.ToUpper(value) != value {
		return false
	}
	_, err := hex.DecodeString(value)
	return err == nil
}

func event175SortedKeys(values map[string]string) []string {
	keys := make([]string, 0, len(values))
	for key := range values {
		keys = append(keys, key)
	}
	sort.Strings(keys)
	return keys
}

func event175AssertPublicFacingPrivacyShape(t *testing.T, raw []byte) {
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
