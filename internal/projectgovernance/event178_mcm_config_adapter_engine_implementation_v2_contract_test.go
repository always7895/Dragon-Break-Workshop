package projectgovernance

import (
	"encoding/json"
	"reflect"
	"sort"
	"testing"
)

const (
	event178AdapterImplementationV2ContractPath = "config/event178-mcm-config-adapter-engine-implementation-v2-contract.json"
	event178AdapterImplementationV2ReceiptPath  = "config/event178-mcm-config-adapter-engine-implementation-v2-validation-receipt.json"
)

type event178AdapterImplementationV2Contract struct {
	SchemaVersion                                  string            `json:"schema_version"`
	Event                                          int               `json:"event"`
	ParentEvent                                    int               `json:"parent_event"`
	Scope                                          string            `json:"scope"`
	DevelopmentOnly                                bool              `json:"development_only"`
	PlanningOnly                                   bool              `json:"planning_only"`
	ModelOnly                                      bool              `json:"model_only"`
	PhaseDOnly                                     bool              `json:"phase_d_only"`
	AdapterLadder                                  []string          `json:"adapter_ladder"`
	CandidateAssessments                           []string          `json:"candidate_assessments"`
	DecisionDispositions                           []string          `json:"decision_dispositions"`
	CompleteAdapterAccountingRequired              bool              `json:"complete_adapter_accounting_required"`
	ExactIdentityPreconditionsRequired             bool              `json:"exact_identity_preconditions_required"`
	CanonicalAdapterSubjectBindingRequired         bool              `json:"canonical_adapter_subject_binding_required"`
	CanonicalIdentityDerivedFromPhaseCSource       bool              `json:"canonical_identity_derived_from_phase_c_source_required"`
	CallerSuppliedSubjectIdentityAuthoritative     bool              `json:"caller_supplied_subject_identity_authoritative"`
	SharedCandidateSubjectIdentityRequired         bool              `json:"shared_candidate_subject_identity_required"`
	SinglePhaseCSourceRequired                     bool              `json:"single_phase_c_source_required"`
	CanonicalRawPhaseCAdmissionRequired            bool              `json:"canonical_raw_phase_c_admission_required"`
	TypedPhaseCAdmissionBypassAllowed              bool              `json:"typed_phase_c_admission_bypass_allowed"`
	CanonicalPhaseCRawBytesRequired                bool              `json:"canonical_phase_c_raw_bytes_required"`
	CaseFoldEquivalentPhaseCKeyRejectionRequired   bool              `json:"case_fold_equivalent_phase_c_key_rejection_required"`
	MaxRawPhaseCContractBytes                      int               `json:"max_raw_phase_c_contract_bytes"`
	MaxRawPhaseCPlanBytes                          int               `json:"max_raw_phase_c_plan_bytes"`
	DerivedAssessmentEvidenceRequired              bool              `json:"derived_assessment_evidence_required"`
	AssessmentAssertionNotAuthoritative            bool              `json:"assessment_assertion_not_authoritative"`
	AssessmentEvidenceSHA256Required               bool              `json:"assessment_evidence_sha256_required"`
	DeterministicModelProvenanceRequired           bool              `json:"deterministic_model_provenance_required"`
	IndependentReviewClaimed                       bool              `json:"independent_review_claimed"`
	DeterministicReasonCodeRequired                bool              `json:"deterministic_reason_code_required"`
	CapabilityPrerequisiteBindingRequired          bool              `json:"capability_prerequisite_binding_required"`
	PhaseBUnknownCapabilityNonSubstitutionRequired bool              `json:"phase_b_unknown_capability_non_substitution_required"`
	DistinctDeterministicEvidenceInstancesRequired bool              `json:"distinct_deterministic_evidence_instances_required"`
	ObservablePostconditionRequired                bool              `json:"observable_postcondition_required"`
	DeterministicPrecedenceAndFallback             bool              `json:"deterministic_precedence_and_fallback_required"`
	IdempotencyRequired                            bool              `json:"idempotency_required"`
	ReplaySafetyRequired                           bool              `json:"replay_safety_required"`
	RollbackBindingRequired                        bool              `json:"rollback_binding_required"`
	PostWriteSealBindingRequired                   bool              `json:"post_write_seal_binding_required"`
	PhaseCContractAndPlanBindingRequired           bool              `json:"phase_c_contract_and_plan_binding_required"`
	StrictUnknownFieldRejectionRequired            bool              `json:"strict_unknown_field_rejection_required"`
	DuplicateJSONKeyRejectionRequired              bool              `json:"duplicate_json_key_rejection_required"`
	CaseFoldEquivalentKeyRejectionRequired         bool              `json:"case_fold_equivalent_json_key_rejection_required"`
	ExactRequiredJSONKeySetsRequired               bool              `json:"exact_required_json_key_sets_required"`
	MaxRawDecisionBytes                            int               `json:"max_raw_decision_bytes"`
	ReceiptSingleParentRequired                    bool              `json:"receipt_single_parent_required"`
	SeparateValidationJobsRequired                 bool              `json:"separate_validation_jobs_required"`
	CodeQLCleanupAndFinalCleanTreeRequired         bool              `json:"codeql_cleanup_and_final_clean_tree_required"`
	RequiredValidationJobs                         []string          `json:"required_validation_jobs"`
	PhaseBRealLocalCapabilityEvidenceStatus        string            `json:"phase_b_real_local_capability_evidence_status"`
	PhaseBRuntimeEvidenceSubstitutionAllowed       bool              `json:"phase_b_runtime_evidence_substitution_allowed"`
	PhaseCRuntimeEvidenceStatus                    string            `json:"phase_c_runtime_evidence_status"`
	PhaseDRuntimeEvidenceDefault                   string            `json:"phase_d_runtime_evidence_default"`
	PhaseDModelScope                               string            `json:"phase_d_model_scope"`
	SeparateRuntimeGateRequired                    bool              `json:"separate_runtime_gate_required"`
	RuntimeUIOrWriteAuthorityGranted               bool              `json:"runtime_ui_or_write_authority_granted"`
	ProhibitedActions                              []string          `json:"prohibited_actions"`
	WorkflowPath                                   string            `json:"workflow_path"`
	PredecessorAllocationReceiptPath               string            `json:"predecessor_allocation_receipt_path"`
	BoundFileSHA256                                map[string]string `json:"bound_file_sha256"`
	ReceiptBinding                                 struct {
		ReceiptPath                                      string `json:"receipt_path"`
		Algorithm                                        string `json:"algorithm"`
		ReceiptMayNotBindItself                          bool   `json:"receipt_may_not_bind_itself"`
		ReceiptSingleParentRequired                      bool   `json:"receipt_single_parent_required"`
		ImplementationBytesBoundToReceiptParent          bool   `json:"implementation_bytes_bound_to_receipt_parent"`
		IndependentReceiptHeadRevalidationRequired       bool   `json:"independent_receipt_head_revalidation_required"`
		PrivateDevelopmentValidationIdentityBinding      bool   `json:"private_development_validation_identity_binding_required"`
		CommitOrWorkflowIDsPersistedInReceipt            bool   `json:"commit_or_workflow_ids_persisted_in_receipt"`
		ValidationRunAndRequiredJobIDsPersistedInReceipt bool   `json:"validation_run_and_required_job_ids_persisted_in_receipt"`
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

func TestEvent178MCMConfigAdapterEngineImplementationV2Contract(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, event178AdapterImplementationV2ContractPath)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)

	top := event178AssertExactObjectKeys(t, raw, []string{
		"schema_version", "event", "parent_event", "scope", "development_only", "planning_only", "model_only", "phase_d_only",
		"adapter_ladder", "candidate_assessments", "decision_dispositions", "complete_adapter_accounting_required",
		"exact_identity_preconditions_required", "canonical_adapter_subject_binding_required", "canonical_identity_derived_from_phase_c_source_required",
		"caller_supplied_subject_identity_authoritative", "shared_candidate_subject_identity_required", "single_phase_c_source_required",
		"canonical_raw_phase_c_admission_required", "typed_phase_c_admission_bypass_allowed", "canonical_phase_c_raw_bytes_required",
		"case_fold_equivalent_phase_c_key_rejection_required", "max_raw_phase_c_contract_bytes", "max_raw_phase_c_plan_bytes",
		"derived_assessment_evidence_required", "assessment_assertion_not_authoritative", "assessment_evidence_sha256_required",
		"deterministic_model_provenance_required", "independent_review_claimed", "deterministic_reason_code_required",
		"capability_prerequisite_binding_required", "phase_b_unknown_capability_non_substitution_required",
		"distinct_deterministic_evidence_instances_required", "observable_postcondition_required",
		"deterministic_precedence_and_fallback_required", "idempotency_required", "replay_safety_required",
		"rollback_binding_required", "post_write_seal_binding_required", "phase_c_contract_and_plan_binding_required",
		"strict_unknown_field_rejection_required", "duplicate_json_key_rejection_required", "case_fold_equivalent_json_key_rejection_required",
		"exact_required_json_key_sets_required", "max_raw_decision_bytes", "receipt_single_parent_required", "separate_validation_jobs_required",
		"codeql_cleanup_and_final_clean_tree_required", "required_validation_jobs", "phase_b_real_local_capability_evidence_status",
		"phase_b_runtime_evidence_substitution_allowed", "phase_c_runtime_evidence_status", "phase_d_runtime_evidence_default", "phase_d_model_scope",
		"separate_runtime_gate_required", "runtime_ui_or_write_authority_granted", "prohibited_actions", "workflow_path",
		"predecessor_allocation_receipt_path", "bound_file_sha256", "receipt_binding", "public_release_boundary", "safety_boundary",
	})
	event178AssertExactObjectKeys(t, top["receipt_binding"], []string{
		"receipt_path", "algorithm", "receipt_may_not_bind_itself", "receipt_single_parent_required",
		"implementation_bytes_bound_to_receipt_parent", "independent_receipt_head_revalidation_required",
		"private_development_validation_identity_binding_required", "commit_or_workflow_ids_persisted_in_receipt",
		"validation_run_and_required_job_ids_persisted_in_receipt",
	})
	event178AssertExactObjectKeys(t, top["public_release_boundary"], []string{
		"public_snapshot_authorized", "clean_export_without_inherited_git_history_required_before_future_public_snapshot",
		"required_privacy_check", "privacy_or_secret_finding_fails_closed",
		"development_repository_identity_allowed_in_public_facing_output", "development_commit_identity_allowed_in_public_facing_output",
		"local_absolute_path_allowed_in_public_facing_output", "workflow_job_check_artifact_identity_allowed_in_public_facing_output",
	})
	event178AssertExactObjectKeys(t, top["safety_boundary"], []string{
		"source_promotion_authorized", "production_merge_authorized", "runtime_action_authorized",
		"runtime_operational_execution_authorized", "game_or_mo2_execution_authorized", "filesystem_mutation_authorized",
		"installation_authorized", "mod_activation_authorized", "automatic_mod_deletion_authorized",
		"loot_or_load_order_apply_authorized", "formal_profile_write_authorized", "cloud_automatic_invocation_authorized",
		"public_release_authorized",
	})

	var contract event178AdapterImplementationV2Contract
	event176CapabilityDecodeStrictJSON(t, raw, &contract)
	if contract.SchemaVersion != "modops.event178-mcm-config-adapter-engine-implementation-contract.v2" || contract.Event != 178 || contract.ParentEvent != 177 || contract.Scope != "DEVELOPMENT_ONLY_EVENT178_MCM_CONFIG_ADAPTER_ENGINE_PHASE_D_IMPLEMENTATION_V2" || !contract.DevelopmentOnly || !contract.PlanningOnly || !contract.ModelOnly || !contract.PhaseDOnly {
		t.Fatal("Event178 adapter implementation V2 contract identity is invalid")
	}
	if !reflect.DeepEqual(contract.AdapterLadder, []string{"OFFLINE_FILES", "DOCUMENTED_PAPYRUS_MODEVENT_API", "REVIEWED_MCM_PLAYBACK", "STATE_AWARE_UI_AUTOMATION"}) {
		t.Fatal("Event178 adapter ladder drifted")
	}
	if !reflect.DeepEqual(contract.CandidateAssessments, []string{"MODEL_ELIGIBLE", "RUNTIME_UNKNOWN", "AUTOMATION_GAP", "HUMAN_EVIDENCE_REQUIRED"}) || !reflect.DeepEqual(contract.DecisionDispositions, []string{"READY_FOR_SEPARATE_RUNTIME_GATE", "RUNTIME_UNKNOWN", "AUTOMATION_GAP", "HUMAN_EVIDENCE_REQUIRED"}) {
		t.Fatal("Event178 fail-closed decision surface drifted")
	}
	for name, required := range map[string]bool{
		"complete adapter accounting":               contract.CompleteAdapterAccountingRequired,
		"exact identity preconditions":              contract.ExactIdentityPreconditionsRequired,
		"canonical subject binding":                 contract.CanonicalAdapterSubjectBindingRequired,
		"canonical identity derivation":             contract.CanonicalIdentityDerivedFromPhaseCSource,
		"shared candidate subject":                  contract.SharedCandidateSubjectIdentityRequired,
		"single Phase C source":                     contract.SinglePhaseCSourceRequired,
		"canonical raw Phase C admission":           contract.CanonicalRawPhaseCAdmissionRequired,
		"canonical Phase C bytes":                   contract.CanonicalPhaseCRawBytesRequired,
		"case-fold Phase C rejection":               contract.CaseFoldEquivalentPhaseCKeyRejectionRequired,
		"derived assessment evidence":               contract.DerivedAssessmentEvidenceRequired,
		"assessment assertion not authoritative":    contract.AssessmentAssertionNotAuthoritative,
		"assessment evidence SHA-256":               contract.AssessmentEvidenceSHA256Required,
		"deterministic model provenance":            contract.DeterministicModelProvenanceRequired,
		"deterministic reason code":                 contract.DeterministicReasonCodeRequired,
		"capability prerequisite binding":           contract.CapabilityPrerequisiteBindingRequired,
		"Phase B unknown non-substitution":          contract.PhaseBUnknownCapabilityNonSubstitutionRequired,
		"distinct deterministic evidence instances": contract.DistinctDeterministicEvidenceInstancesRequired,
		"observable postcondition":                  contract.ObservablePostconditionRequired,
		"deterministic fallback":                    contract.DeterministicPrecedenceAndFallback,
		"idempotency":                               contract.IdempotencyRequired,
		"replay safety":                             contract.ReplaySafetyRequired,
		"rollback binding":                          contract.RollbackBindingRequired,
		"post-write seal binding":                   contract.PostWriteSealBindingRequired,
		"Phase C contract/plan binding":             contract.PhaseCContractAndPlanBindingRequired,
		"strict unknown fields":                     contract.StrictUnknownFieldRejectionRequired,
		"duplicate JSON keys":                       contract.DuplicateJSONKeyRejectionRequired,
		"case-fold decision key rejection":          contract.CaseFoldEquivalentKeyRejectionRequired,
		"exact required decision key sets":          contract.ExactRequiredJSONKeySetsRequired,
		"single-parent receipt":                     contract.ReceiptSingleParentRequired,
		"separate validation jobs":                  contract.SeparateValidationJobsRequired,
		"CodeQL cleanup/final clean tree":           contract.CodeQLCleanupAndFinalCleanTreeRequired,
		"separate runtime gate":                     contract.SeparateRuntimeGateRequired,
	} {
		if !required {
			t.Fatalf("Event178 required implementation property is false: %s", name)
		}
	}
	if contract.CallerSuppliedSubjectIdentityAuthoritative || contract.TypedPhaseCAdmissionBypassAllowed || contract.IndependentReviewClaimed {
		t.Fatal("Event178 contract permits caller identity, typed predecessor bypass, or unperformed independent review")
	}
	if contract.MaxRawPhaseCContractBytes != 262144 || contract.MaxRawPhaseCPlanBytes != 262144 || contract.MaxRawDecisionBytes != 65536 {
		t.Fatal("Event178 raw admission/decision byte limits drifted")
	}
	if !reflect.DeepEqual(contract.RequiredValidationJobs, []string{"exact_head", "reproducibility_hardware", "codeql_sarif"}) {
		t.Fatal("required validation job separation drifted")
	}
	if contract.PhaseBRealLocalCapabilityEvidenceStatus != "OUTSTANDING_NOT_SUBSTITUTED" || contract.PhaseBRuntimeEvidenceSubstitutionAllowed || contract.PhaseCRuntimeEvidenceStatus != "RUNTIME_UNKNOWN" || contract.PhaseDRuntimeEvidenceDefault != "RUNTIME_UNKNOWN" || contract.PhaseDModelScope != "SYNTHETIC_ISOLATED_ONLY" || contract.RuntimeUIOrWriteAuthorityGranted {
		t.Fatal("Event178 runtime evidence or authority boundary widened")
	}
	if !reflect.DeepEqual(contract.ProhibitedActions, []string{"PAPYRUS_CALL", "MODEVENT_CALL", "DOCUMENTED_API_CALL", "MCM_PLAYBACK", "UI_AUTOMATION", "CONFIG_WRITE"}) {
		t.Fatal("Event178 prohibited action boundary drifted")
	}
	if contract.WorkflowPath != ".github/workflows/pr-event178-mcm-config-adapter-engine-implementation-v2-self-hosted-validation.yml" || contract.PredecessorAllocationReceiptPath != "config/event178-mcm-config-adapter-engine-allocation-governance-v1-validation-receipt.json" {
		t.Fatal("Event178 implementation lineage paths are invalid")
	}
	wantBoundPaths := []string{
		"internal/mcmconfigadapter/engine.go",
		"internal/mcmconfigadapter/engine_test.go",
		"internal/projectgovernance/event178_mcm_config_adapter_engine_implementation_v2_contract_test.go",
		"internal/projectgovernance/event178_mcm_config_adapter_engine_implementation_v2_receipt_test.go",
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
	b := contract.ReceiptBinding
	if b.ReceiptPath != event178AdapterImplementationV2ReceiptPath || b.Algorithm != "SHA-256" || !b.ReceiptMayNotBindItself || !b.ReceiptSingleParentRequired || !b.ImplementationBytesBoundToReceiptParent || !b.IndependentReceiptHeadRevalidationRequired || !b.PrivateDevelopmentValidationIdentityBinding || !b.CommitOrWorkflowIDsPersistedInReceipt || !b.ValidationRunAndRequiredJobIDsPersistedInReceipt {
		t.Fatal("Event178 receipt binding policy does not require private chronology evidence")
	}
	if contract.PublicReleaseBoundary.PublicSnapshotAuthorized || !contract.PublicReleaseBoundary.CleanExportWithoutInheritedGitHistoryRequired || contract.PublicReleaseBoundary.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !contract.PublicReleaseBoundary.PrivacyOrSecretFindingFailsClosed || contract.PublicReleaseBoundary.DevelopmentRepositoryIdentityAllowedInPublicOutput || contract.PublicReleaseBoundary.DevelopmentCommitIdentityAllowedInPublicOutput || contract.PublicReleaseBoundary.LocalAbsolutePathAllowedInPublicOutput || contract.PublicReleaseBoundary.WorkflowJobArtifactIdentityAllowedInPublicOutput {
		t.Fatal("Event178 public-release privacy boundary is widened")
	}
	s := contract.SafetyBoundary
	if s.SourcePromotionAuthorized || s.ProductionMergeAuthorized || s.RuntimeActionAuthorized || s.RuntimeOperationalExecutionAuthorized || s.GameOrMO2ExecutionAuthorized || s.FilesystemMutationAuthorized || s.InstallationAuthorized || s.ModActivationAuthorized || s.AutomaticModDeletionAuthorized || s.LootOrLoadOrderApplyAuthorized || s.FormalProfileWriteAuthorized || s.CloudAutomaticInvocationAuthorized || s.PublicReleaseAuthorized {
		t.Fatal("Event178 implementation contract opens a forbidden safety authority")
	}
}

func event178AssertExactObjectKeys(t *testing.T, raw []byte, want []string) map[string]json.RawMessage {
	t.Helper()
	var object map[string]json.RawMessage
	event176CapabilityDecodeStrictJSON(t, raw, &object)
	got := make([]string, 0, len(object))
	for key := range object {
		got = append(got, key)
	}
	sort.Strings(got)
	wantCopy := append([]string(nil), want...)
	sort.Strings(wantCopy)
	if !reflect.DeepEqual(got, wantCopy) {
		t.Fatalf("exact JSON key set mismatch: got %#v want %#v", got, wantCopy)
	}
	return object
}
