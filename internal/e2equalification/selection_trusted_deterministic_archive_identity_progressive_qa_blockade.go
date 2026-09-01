package e2equalification

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"strings"

	"skyrimmodops/supervisor/internal/modarchive"
)

const SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockadeSchemaVersion = "modops.post-event181-progressive-qa-selection-trusted-deterministic-archive-identity-blockade.v1"

const SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockadeReason = "NO_EXPLICIT_PROGRESSIVE_QA_EVIDENCE_OR_RUNTIME_SIGNAL_OR_LANE_EVALUATION_OR_DURABLE_PASS_OR_ESCALATION_OR_AUTOMATED_RUNTIME_PASS_AUTHORITY"

type SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockadeInputs struct {
	DeterministicArchiveIdentityBlockade modarchive.SelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockade
}

type SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade struct {
	SchemaVersion                                            string `json:"schema_version"`
	DeterministicArchiveIdentityBlockadeSHA256               string `json:"deterministic_archive_identity_blockade_binding_sha256"`
	SceneResidencyBoundedSolverBlockadeSHA256                string `json:"scene_residency_bounded_solver_blockade_binding_sha256"`
	TypedEvidenceTrustFreshnessBlockadeSHA256                string `json:"typed_evidence_trust_freshness_blockade_binding_sha256"`
	ReplacementSetFeatureOntologyBlockadeSHA256              string `json:"replacement_set_feature_ontology_blockade_binding_sha256"`
	CleanPublicExportQualificationBlockadeSHA256             string `json:"clean_public_export_qualification_blockade_binding_sha256"`
	DependencySBOMLicenseArtifactAttestationSHA256           string `json:"dependency_sbom_license_artifact_attestation_blockade_binding_sha256"`
	CoverageStaticAnalysisBaselineBlockadeSHA256             string `json:"coverage_static_analysis_baseline_blockade_binding_sha256"`
	BranchEvidenceRetentionPlanBlockadeSHA256                string `json:"evidence_bound_retention_plan_blockade_binding_sha256"`
	WorkProductEvidenceIndexBlockadeSHA256                   string `json:"work_product_evidence_index_blockade_binding_sha256"`
	OperationalControlPlaneKernelBlockadeSHA256              string `json:"operational_control_plane_kernel_blockade_binding_sha256"`
	ManifestEvaluationUnix                                   int64  `json:"manifest_evaluation_unix"`
	LinkResolutionEvaluationUnix                             int64  `json:"link_resolution_evaluation_unix"`
	DevelopmentOnly                                          bool   `json:"development_only"`
	PlanningOnly                                             bool   `json:"planning_only"`
	ReadOnly                                                 bool   `json:"read_only"`
	Blocked                                                  bool   `json:"blocked"`
	BlockReason                                              string `json:"block_reason"`
	HistoricalProgressiveQARuntimeSignalInvocationAuthorized bool   `json:"historical_progressive_qa_runtime_signal_invocation_authorized"`
	ProgressiveQAEvidenceIngestionAuthorized                 bool   `json:"progressive_qa_evidence_ingestion_authorized"`
	ProgressiveQALaneEvaluationAuthorized                    bool   `json:"progressive_qa_lane_evaluation_authorized"`
	RuntimeSignalIngestionAuthorized                         bool   `json:"runtime_signal_ingestion_authorized"`
	RuntimeSignalIdentityEvaluationAuthorized                bool   `json:"runtime_signal_identity_evaluation_authorized"`
	IndependentRuntimeSignalQuorumDecisionAuthorized         bool   `json:"independent_runtime_signal_quorum_decision_authorized"`
	StaticPassSubstitutionAuthorized                         bool   `json:"static_pass_substitution_authorized"`
	RuntimeUnknownPassAuthorized                             bool   `json:"runtime_unknown_pass_authorized"`
	AutomationGapPassAuthorized                              bool   `json:"automation_gap_pass_authorized"`
	DurablePassAdmissionAuthorized                           bool   `json:"durable_pass_admission_authorized"`
	DurablePassReuseAuthorized                               bool   `json:"durable_pass_reuse_authorized"`
	DurablePassExpiryEvaluationAuthorized                    bool   `json:"durable_pass_expiry_evaluation_authorized"`
	FutureDatedEvidenceAdmissionAuthorized                   bool   `json:"future_dated_evidence_admission_authorized"`
	EscalationDecisionAuthorized                             bool   `json:"escalation_decision_authorized"`
	AutomatedRuntimePassAuthorized                           bool   `json:"automated_runtime_pass_authorized"`
	HistoricalArchiveContentIdentityInvocationAuthorized     bool   `json:"historical_archive_content_identity_invocation_authorized"`
	ArchiveFileReadAuthorized                                bool   `json:"archive_file_read_authorized"`
	ArchiveMetadataReadAuthorized                            bool   `json:"archive_metadata_read_authorized"`
	ArchiveSHA256ComputationAuthorized                       bool   `json:"archive_sha256_computation_authorized"`
	ArchiveFilenameCanonicalizationAuthorized                bool   `json:"archive_filename_canonicalization_authorized"`
	ArchiveSizeValidationAuthorized                          bool   `json:"archive_size_validation_authorized"`
	StableArchiveIdentityDecisionAuthorized                  bool   `json:"stable_archive_identity_decision_authorized"`
	CrossPackageContentIdentityComparisonAuthorized          bool   `json:"cross_package_content_identity_comparison_authorized"`
	ArchiveContentLockDecisionAuthorized                     bool   `json:"archive_content_lock_decision_authorized"`
	ArchiveAdmissionAuthorized                               bool   `json:"archive_admission_authorized"`
	ArchiveExtractionAuthorized                              bool   `json:"archive_extraction_authorized"`
	ArchiveTransactionAuthorized                             bool   `json:"archive_transaction_authorized"`
	HistoricalBoundedSolverInvocationAuthorized              bool   `json:"historical_bounded_solver_invocation_authorized"`
	HistoricalDownstreamCanaryInvocationAuthorized           bool   `json:"historical_downstream_canary_invocation_authorized"`
	SceneResidencyEvidenceIngestionAuthorized                bool   `json:"scene_residency_evidence_ingestion_authorized"`
	SceneResidencyEvidenceConstructionAuthorized             bool   `json:"scene_residency_evidence_construction_authorized"`
	ShaderOrVisualResourceEvidenceIngestionAuthorized        bool   `json:"shader_or_visual_resource_evidence_ingestion_authorized"`
	SolverExecutionAuthorized                                bool   `json:"solver_execution_authorized"`
	SolverBudgetConfigurationAuthorized                      bool   `json:"solver_budget_configuration_authorized"`
	SolverBudgetEvaluationAuthorized                         bool   `json:"solver_budget_evaluation_authorized"`
	SolverBudgetExhaustionPassAuthorized                     bool   `json:"solver_budget_exhaustion_pass_authorized"`
	RepairOrExclusionDecisionAuthorized                      bool   `json:"repair_or_exclusion_decision_authorized"`
	CandidateAccountingDecisionAuthorized                    bool   `json:"candidate_accounting_decision_authorized"`
	FeasibleSolutionClaimAuthorized                          bool   `json:"feasible_solution_claim_authorized"`
	SearchCompletionClaimAuthorized                          bool   `json:"search_completion_claim_authorized"`
	GlobalOptimalityClaimAuthorized                          bool   `json:"global_optimality_claim_authorized"`
	RuntimeQualificationClaimAuthorized                      bool   `json:"runtime_qualification_claim_authorized"`
	SyntheticQualificationClaimAuthorized                    bool   `json:"synthetic_qualification_claim_authorized"`
	PressurePlanAdmissionAuthorized                          bool   `json:"pressure_plan_admission_authorized"`
	DownstreamCanaryAdmissionAuthorized                      bool   `json:"downstream_canary_admission_authorized"`
	TypedEvidenceIngestionAuthorized                         bool   `json:"typed_evidence_ingestion_authorized"`
	TrustPolicyConstructionAuthorized                        bool   `json:"trust_policy_construction_authorized"`
	EvidenceAttestationConstructionAuthorized                bool   `json:"evidence_attestation_construction_authorized"`
	IndependentReviewDecisionAuthorized                      bool   `json:"independent_review_decision_authorized"`
	EvidenceFreshnessEvaluationAuthorized                    bool   `json:"evidence_freshness_evaluation_authorized"`
	ProgressiveQAEvaluationAuthorized                        bool   `json:"progressive_qa_evaluation_authorized"`
	FilesystemReadsAuthorized                                bool   `json:"filesystem_reads_authorized"`
	FilesystemWritesAuthorized                               bool   `json:"filesystem_writes_authorized"`
	ProviderCallsAuthorized                                  bool   `json:"provider_calls_authorized"`
	NetworkCallsAuthorized                                   bool   `json:"network_calls_authorized"`
	GameOrMO2AccessAuthorized                                bool   `json:"game_or_mo2_access_authorized"`
	GameOrMO2ExecutionAuthorized                             bool   `json:"game_or_mo2_execution_authorized"`
	SKSELaunchAuthorized                                     bool   `json:"skse_launch_authorized"`
	RuntimeActionAuthorized                                  bool   `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized                                 bool   `json:"runtime_capture_authorized"`
	RuntimeInputAuthorized                                   bool   `json:"runtime_input_authorized"`
	RuntimeLaunchAuthorized                                  bool   `json:"runtime_launch_authorized"`
	RuntimeOperationalExecutionAuthorized                    bool   `json:"runtime_operational_execution_authorized"`
	FilesystemMutationAuthorized                             bool   `json:"filesystem_mutation_authorized"`
	ConfigOrDriverWriteAuthorized                            bool   `json:"config_or_driver_write_authorized"`
	SaveOrCosaveWriteAuthorized                              bool   `json:"save_or_cosave_write_authorized"`
	InstallationAuthorized                                   bool   `json:"installation_authorized"`
	ModActivationAuthorized                                  bool   `json:"mod_activation_authorized"`
	AutomaticModDeletionAuthorized                           bool   `json:"automatic_mod_deletion_authorized"`
	LOOTApplyAuthorized                                      bool   `json:"loot_apply_authorized"`
	LoadOrderApplyAuthorized                                 bool   `json:"load_order_apply_authorized"`
	FormalProfileWriteAuthorized                             bool   `json:"formal_profile_write_authorized"`
	OperationalCapacityConsumptionAuthorized                 bool   `json:"operational_capacity_consumption_authorized"`
	ProcessTerminationAuthorized                             bool   `json:"process_termination_authorized"`
	ShaderOrPostprocessInjectionAuthorized                   bool   `json:"shader_or_postprocess_injection_authorized"`
	CloudAutomaticInvocationAuthorized                       bool   `json:"cloud_automatic_invocation_authorized"`
	PublicSnapshotAuthorized                                 bool   `json:"public_snapshot_authorized"`
	PublicUploadAuthorized                                   bool   `json:"public_upload_authorized"`
	Event182Authorized                                       bool   `json:"event182_authorized"`
	ExecutionAuthorityGranted                                bool   `json:"execution_authority_granted"`
	CaptureAuthorityGranted                                  bool   `json:"capture_authority_granted"`
	MutationAuthorityGranted                                 bool   `json:"mutation_authority_granted"`
	ProductionMergeAuthorized                                bool   `json:"production_merge_authorized"`
	PublicReleaseAuthorized                                  bool   `json:"public_release_authorized"`
	SourcePromotionAuthorized                                bool   `json:"source_promotion_authorized"`
	BindingSHA256                                            string `json:"binding_sha256"`
}

func BuildSelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade(inputs SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockadeInputs) (SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade, error) {
	if err := validateDeterministicArchiveIdentityBlockadePrerequisite(inputs.DeterministicArchiveIdentityBlockade); err != nil {
		return SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade{}, fmt.Errorf("selection-trusted deterministic-archive-identity blockade prerequisite: %w", err)
	}
	upstream := inputs.DeterministicArchiveIdentityBlockade
	result := SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade{
		SchemaVersion: SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockadeSchemaVersion,
		DeterministicArchiveIdentityBlockadeSHA256:     upstream.BindingSHA256,
		SceneResidencyBoundedSolverBlockadeSHA256:      upstream.SceneResidencyBoundedSolverBlockadeSHA256,
		TypedEvidenceTrustFreshnessBlockadeSHA256:      upstream.TypedEvidenceTrustFreshnessBlockadeSHA256,
		ReplacementSetFeatureOntologyBlockadeSHA256:    upstream.ReplacementSetFeatureOntologyBlockadeSHA256,
		CleanPublicExportQualificationBlockadeSHA256:   upstream.CleanPublicExportQualificationBlockadeSHA256,
		DependencySBOMLicenseArtifactAttestationSHA256: upstream.DependencySBOMLicenseArtifactAttestationSHA256,
		CoverageStaticAnalysisBaselineBlockadeSHA256:   upstream.CoverageStaticAnalysisBaselineBlockadeSHA256,
		BranchEvidenceRetentionPlanBlockadeSHA256:      upstream.BranchEvidenceRetentionPlanBlockadeSHA256,
		WorkProductEvidenceIndexBlockadeSHA256:         upstream.WorkProductEvidenceIndexBlockadeSHA256,
		OperationalControlPlaneKernelBlockadeSHA256:    upstream.OperationalControlPlaneKernelBlockadeSHA256,
		ManifestEvaluationUnix:                         upstream.ManifestEvaluationUnix,
		LinkResolutionEvaluationUnix:                   upstream.LinkResolutionEvaluationUnix,
		DevelopmentOnly:                                true,
		PlanningOnly:                                   true,
		ReadOnly:                                       true,
		Blocked:                                        true,
		BlockReason:                                    SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockadeReason,
	}
	result.BindingSHA256 = sceneResidencyBoundedSolverBlockadeIdentity(result)
	return result, nil
}

func ValidateSelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade(result SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade, inputs SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockadeInputs) error {
	expected, err := BuildSelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade(inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) ||
		result.SchemaVersion != SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockadeSchemaVersion ||
		result.BindingSHA256 == "" || result.BindingSHA256 != sceneResidencyBoundedSolverBlockadeIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockadeReason ||
		sceneResidencyBoundedSolverAuthorityOpen(result) {
		return fmt.Errorf("selection-trusted deterministic-archive-identity blockade identity or authority drifted")
	}
	return nil
}

func validateDeterministicArchiveIdentityBlockadePrerequisite(result modarchive.SelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockade) error {
	if result.SchemaVersion != modarchive.SelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockadeSchemaVersion ||
		result.BindingSHA256 == "" || result.BindingSHA256 != sceneResidencyBoundedSolverUpstreamIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != modarchive.SelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockadeReason ||
		result.ManifestEvaluationUnix <= 0 || result.LinkResolutionEvaluationUnix <= 0 {
		return fmt.Errorf("deterministic-archive-identity blockade identity drifted")
	}
	value := reflect.ValueOf(result)
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		field := value.Field(index)
		name := typeOf.Field(index).Name
		switch field.Kind() {
		case reflect.String:
			if strings.HasSuffix(name, "SHA256") && !sceneResidencyBoundedSolverValidUpperHex64(field.String()) {
				return fmt.Errorf("deterministic-archive-identity blockade hash drifted: %s", name)
			}
		case reflect.Bool:
			want := name == "DevelopmentOnly" || name == "PlanningOnly" || name == "ReadOnly" || name == "Blocked"
			if field.Bool() != want {
				return fmt.Errorf("deterministic-archive-identity blockade authority drifted: %s", name)
			}
		}
	}
	return nil
}

func sceneResidencyBoundedSolverAuthorityOpen(result SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade) bool {
	value := reflect.ValueOf(result)
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		if value.Field(index).Kind() != reflect.Bool {
			continue
		}
		name := typeOf.Field(index).Name
		if name != "DevelopmentOnly" && name != "PlanningOnly" && name != "ReadOnly" && name != "Blocked" && value.Field(index).Bool() {
			return true
		}
	}
	return false
}

func sceneResidencyBoundedSolverUpstreamIdentity(result modarchive.SelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func sceneResidencyBoundedSolverBlockadeIdentity(result SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func sceneResidencyBoundedSolverValidUpperHex64(value string) bool {
	if len(value) != 64 {
		return false
	}
	for _, character := range value {
		if !((character >= '0' && character <= '9') || (character >= 'A' && character <= 'F')) {
			return false
		}
	}
	return true
}
