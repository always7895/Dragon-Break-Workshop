package projectgovernance

import (
	"reflect"
	"testing"
)

const (
	event177SettingsImplementationContractPath = "config/event177-unified-runtime-settings-contract-implementation-v1-contract.json"
	event177SettingsImplementationReceiptPath  = "config/event177-unified-runtime-settings-contract-implementation-v1-validation-receipt.json"
)

type event177SettingsImplementationContract struct {
	SchemaVersion                       string            `json:"schema_version"`
	Event                               int               `json:"event"`
	ParentEvent                         int               `json:"parent_event"`
	Scope                               string            `json:"scope"`
	DevelopmentOnly                     bool              `json:"development_only"`
	PlanningOnly                        bool              `json:"planning_only"`
	PhaseCOnly                          bool              `json:"phase_c_only"`
	SupportedFormats                    []string          `json:"supported_formats"`
	SupportedDomains                    []string          `json:"supported_domains"`
	SupportedValueTypes                 []string          `json:"supported_value_types"`
	DependencyDAGRequired               bool              `json:"dependency_dag_required"`
	CanonicalOrderingRequired           bool              `json:"canonical_ordering_required"`
	ContiguousSettingOrderRequired      bool              `json:"contiguous_setting_order_required"`
	ValueRangeConstraintsRequired       bool              `json:"value_range_constraints_required"`
	ReversibilityRequired               bool              `json:"reversibility_required"`
	ReadbackRequired                    bool              `json:"readback_required"`
	ExactBeforeAfterByteBindingRequired bool              `json:"exact_before_after_byte_binding_required"`
	RollbackBindsExactBeforeBytes        bool              `json:"rollback_binds_exact_before_bytes"`
	PostWriteSealRequired               bool              `json:"post_write_seal_required"`
	StrictUnknownFieldRejectionRequired bool              `json:"strict_unknown_field_rejection_required"`
	DuplicateJSONKeyRejectionRequired   bool              `json:"duplicate_json_key_rejection_required"`
	RuntimeEvidenceDefault              string            `json:"runtime_evidence_default"`
	RuntimeEvidenceSubstitutionAllowed  bool              `json:"runtime_evidence_substitution_allowed"`
	PhaseBRealLocalEvidenceStatus        string            `json:"phase_b_real_local_evidence_status"`
	SeparateRuntimeGateRequired         bool              `json:"separate_runtime_gate_required"`
	RuntimeOrWriteAuthorityGranted      bool              `json:"runtime_or_write_authority_granted"`
	WorkflowPath                        string            `json:"workflow_path"`
	PredecessorAllocationReceiptPath    string            `json:"predecessor_allocation_receipt_path"`
	BoundFileSHA256                     map[string]string `json:"bound_file_sha256"`
	ReceiptBinding                      struct {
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

func TestEvent177UnifiedRuntimeSettingsContractImplementationV1Contract(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, event177SettingsImplementationContractPath)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	var contract event177SettingsImplementationContract
	event176CapabilityDecodeStrictJSON(t, raw, &contract)

	if contract.SchemaVersion != "modops.event177-unified-runtime-settings-contract-implementation-contract.v1" || contract.Event != 177 || contract.ParentEvent != 176 || contract.Scope != "DEVELOPMENT_ONLY_EVENT177_UNIFIED_RUNTIME_SETTINGS_CONTRACT_PHASE_C_IMPLEMENTATION" || !contract.DevelopmentOnly || !contract.PlanningOnly || !contract.PhaseCOnly {
		t.Fatal("Event177 settings implementation contract identity is invalid")
	}
	if !reflect.DeepEqual(contract.SupportedFormats, []string{"INI", "TOML", "JSON", "XML", "MCM"}) || !reflect.DeepEqual(contract.SupportedDomains, []string{"MCM", "VISUAL", "INPUT", "CAMERA", "ANIMATION", "RUNTIME"}) || !reflect.DeepEqual(contract.SupportedValueTypes, []string{"BOOL", "INT", "FLOAT", "STRING", "ENUM"}) {
		t.Fatal("Event177 typed schema surface drifted")
	}
	for name, required := range map[string]bool{
		"dependency DAG":             contract.DependencyDAGRequired,
		"canonical ordering":         contract.CanonicalOrderingRequired,
		"contiguous setting order":   contract.ContiguousSettingOrderRequired,
		"range constraints":          contract.ValueRangeConstraintsRequired,
		"reversibility":              contract.ReversibilityRequired,
		"readback":                   contract.ReadbackRequired,
		"before/after byte binding":  contract.ExactBeforeAfterByteBindingRequired,
		"rollback":                   contract.RollbackBindsExactBeforeBytes,
		"post-write seal":            contract.PostWriteSealRequired,
		"strict unknown fields":      contract.StrictUnknownFieldRejectionRequired,
		"duplicate JSON keys":        contract.DuplicateJSONKeyRejectionRequired,
		"separate runtime gate":      contract.SeparateRuntimeGateRequired,
	} {
		if !required {
			t.Fatalf("Event177 required contract property is false: %s", name)
		}
	}
	if contract.RuntimeEvidenceDefault != "RUNTIME_UNKNOWN" || contract.RuntimeEvidenceSubstitutionAllowed || contract.PhaseBRealLocalEvidenceStatus != "OUTSTANDING_NOT_SUBSTITUTED" || contract.RuntimeOrWriteAuthorityGranted {
		t.Fatal("Event177 runtime-evidence or authority boundary widened")
	}
	if contract.WorkflowPath != ".github/workflows/pr-event177-unified-runtime-settings-contract-implementation-v1-self-hosted-validation.yml" || contract.PredecessorAllocationReceiptPath != "config/event177-unified-runtime-settings-contract-allocation-governance-v2-validation-receipt.json" {
		t.Fatal("Event177 implementation lineage paths are invalid")
	}
	wantBoundPaths := []string{
		"internal/projectgovernance/event177_unified_runtime_settings_contract_implementation_v1_contract_test.go",
		"internal/projectgovernance/event177_unified_runtime_settings_contract_implementation_v1_receipt_test.go",
		"internal/runtimesettingscontract/contract.go",
		"internal/runtimesettingscontract/contract_test.go",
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
	if contract.ReceiptBinding.ReceiptPath != event177SettingsImplementationReceiptPath || contract.ReceiptBinding.Algorithm != "SHA-256" || !contract.ReceiptBinding.ReceiptMayNotBindItself || !contract.ReceiptBinding.ImplementationBytesBoundToReceiptParent || !contract.ReceiptBinding.IndependentReceiptHeadRevalidationRequired || contract.ReceiptBinding.CommitOrWorkflowIDsPersistedInReceipt {
		t.Fatal("Event177 receipt binding policy is invalid")
	}
	if contract.PublicReleaseBoundary.PublicSnapshotAuthorized || !contract.PublicReleaseBoundary.CleanExportWithoutInheritedGitHistoryRequired || contract.PublicReleaseBoundary.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !contract.PublicReleaseBoundary.PrivacyOrSecretFindingFailsClosed || contract.PublicReleaseBoundary.DevelopmentRepositoryIdentityAllowedInPublicOutput || contract.PublicReleaseBoundary.DevelopmentCommitIdentityAllowedInPublicOutput || contract.PublicReleaseBoundary.LocalAbsolutePathAllowedInPublicOutput || contract.PublicReleaseBoundary.WorkflowJobArtifactIdentityAllowedInPublicOutput {
		t.Fatal("Event177 public-release privacy boundary is widened")
	}
	s := contract.SafetyBoundary
	if s.SourcePromotionAuthorized || s.ProductionMergeAuthorized || s.RuntimeActionAuthorized || s.RuntimeOperationalExecutionAuthorized || s.GameOrMO2ExecutionAuthorized || s.FilesystemMutationAuthorized || s.InstallationAuthorized || s.ModActivationAuthorized || s.AutomaticModDeletionAuthorized || s.LootOrLoadOrderApplyAuthorized || s.FormalProfileWriteAuthorized || s.CloudAutomaticInvocationAuthorized || s.PublicReleaseAuthorized {
		t.Fatal("Event177 implementation contract opens a forbidden safety authority")
	}
}
