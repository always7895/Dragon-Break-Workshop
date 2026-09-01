package qualification

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"strings"

	"skyrimmodops/supervisor/internal/progressiveqa"
)

const SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockadeSchemaVersion = "modops.post-event181-scene-residency-bounded-solver-selection-trusted-typed-evidence-blockade.v1"

const SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockadeReason = "NO_EXPLICIT_SCENE_RESIDENCY_EVIDENCE_OR_BOUNDED_SOLVER_OR_BUDGET_OR_REPAIR_OR_CANDIDATE_ACCOUNTING_OR_FEASIBILITY_OR_OPTIMALITY_OR_PRESSURE_PLAN_OR_CANARY_OR_RUNTIME_AUTHORITY"

type SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockadeInputs struct {
	TypedEvidenceTrustFreshnessBlockade progressiveqa.SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade
}

type SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade struct {
	SchemaVersion                                     string `json:"schema_version"`
	TypedEvidenceTrustFreshnessBlockadeSHA256         string `json:"typed_evidence_trust_freshness_blockade_binding_sha256"`
	ReplacementSetFeatureOntologyBlockadeSHA256       string `json:"replacement_set_feature_ontology_blockade_binding_sha256"`
	CleanPublicExportQualificationBlockadeSHA256      string `json:"clean_public_export_qualification_blockade_binding_sha256"`
	DependencySBOMLicenseArtifactAttestationSHA256    string `json:"dependency_sbom_license_artifact_attestation_blockade_binding_sha256"`
	CoverageStaticAnalysisBaselineBlockadeSHA256      string `json:"coverage_static_analysis_baseline_blockade_binding_sha256"`
	BranchEvidenceRetentionPlanBlockadeSHA256         string `json:"evidence_bound_retention_plan_blockade_binding_sha256"`
	WorkProductEvidenceIndexBlockadeSHA256            string `json:"work_product_evidence_index_blockade_binding_sha256"`
	OperationalControlPlaneKernelBlockadeSHA256       string `json:"operational_control_plane_kernel_blockade_binding_sha256"`
	ManifestEvaluationUnix                            int64  `json:"manifest_evaluation_unix"`
	LinkResolutionEvaluationUnix                      int64  `json:"link_resolution_evaluation_unix"`
	DevelopmentOnly                                   bool   `json:"development_only"`
	PlanningOnly                                      bool   `json:"planning_only"`
	ReadOnly                                          bool   `json:"read_only"`
	Blocked                                           bool   `json:"blocked"`
	BlockReason                                       string `json:"block_reason"`
	HistoricalBoundedSolverInvocationAuthorized       bool   `json:"historical_bounded_solver_invocation_authorized"`
	HistoricalDownstreamCanaryInvocationAuthorized    bool   `json:"historical_downstream_canary_invocation_authorized"`
	SceneResidencyEvidenceIngestionAuthorized         bool   `json:"scene_residency_evidence_ingestion_authorized"`
	SceneResidencyEvidenceConstructionAuthorized      bool   `json:"scene_residency_evidence_construction_authorized"`
	ShaderOrVisualResourceEvidenceIngestionAuthorized bool   `json:"shader_or_visual_resource_evidence_ingestion_authorized"`
	SolverExecutionAuthorized                         bool   `json:"solver_execution_authorized"`
	SolverBudgetConfigurationAuthorized               bool   `json:"solver_budget_configuration_authorized"`
	SolverBudgetEvaluationAuthorized                  bool   `json:"solver_budget_evaluation_authorized"`
	SolverBudgetExhaustionPassAuthorized              bool   `json:"solver_budget_exhaustion_pass_authorized"`
	RepairOrExclusionDecisionAuthorized               bool   `json:"repair_or_exclusion_decision_authorized"`
	CandidateAccountingDecisionAuthorized             bool   `json:"candidate_accounting_decision_authorized"`
	FeasibleSolutionClaimAuthorized                   bool   `json:"feasible_solution_claim_authorized"`
	SearchCompletionClaimAuthorized                   bool   `json:"search_completion_claim_authorized"`
	GlobalOptimalityClaimAuthorized                   bool   `json:"global_optimality_claim_authorized"`
	RuntimeQualificationClaimAuthorized               bool   `json:"runtime_qualification_claim_authorized"`
	SyntheticQualificationClaimAuthorized             bool   `json:"synthetic_qualification_claim_authorized"`
	PressurePlanAdmissionAuthorized                   bool   `json:"pressure_plan_admission_authorized"`
	DownstreamCanaryAdmissionAuthorized               bool   `json:"downstream_canary_admission_authorized"`
	TypedEvidenceIngestionAuthorized                  bool   `json:"typed_evidence_ingestion_authorized"`
	TrustPolicyConstructionAuthorized                 bool   `json:"trust_policy_construction_authorized"`
	EvidenceAttestationConstructionAuthorized         bool   `json:"evidence_attestation_construction_authorized"`
	IndependentReviewDecisionAuthorized               bool   `json:"independent_review_decision_authorized"`
	EvidenceFreshnessEvaluationAuthorized             bool   `json:"evidence_freshness_evaluation_authorized"`
	ProgressiveQAEvaluationAuthorized                 bool   `json:"progressive_qa_evaluation_authorized"`
	FilesystemReadsAuthorized                         bool   `json:"filesystem_reads_authorized"`
	FilesystemWritesAuthorized                        bool   `json:"filesystem_writes_authorized"`
	ProviderCallsAuthorized                           bool   `json:"provider_calls_authorized"`
	NetworkCallsAuthorized                            bool   `json:"network_calls_authorized"`
	GameOrMO2AccessAuthorized                         bool   `json:"game_or_mo2_access_authorized"`
	GameOrMO2ExecutionAuthorized                      bool   `json:"game_or_mo2_execution_authorized"`
	SKSELaunchAuthorized                              bool   `json:"skse_launch_authorized"`
	RuntimeActionAuthorized                           bool   `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized                          bool   `json:"runtime_capture_authorized"`
	RuntimeInputAuthorized                            bool   `json:"runtime_input_authorized"`
	RuntimeLaunchAuthorized                           bool   `json:"runtime_launch_authorized"`
	RuntimeOperationalExecutionAuthorized             bool   `json:"runtime_operational_execution_authorized"`
	FilesystemMutationAuthorized                      bool   `json:"filesystem_mutation_authorized"`
	ConfigOrDriverWriteAuthorized                     bool   `json:"config_or_driver_write_authorized"`
	SaveOrCosaveWriteAuthorized                       bool   `json:"save_or_cosave_write_authorized"`
	InstallationAuthorized                            bool   `json:"installation_authorized"`
	ModActivationAuthorized                           bool   `json:"mod_activation_authorized"`
	AutomaticModDeletionAuthorized                    bool   `json:"automatic_mod_deletion_authorized"`
	LOOTApplyAuthorized                               bool   `json:"loot_apply_authorized"`
	LoadOrderApplyAuthorized                          bool   `json:"load_order_apply_authorized"`
	FormalProfileWriteAuthorized                      bool   `json:"formal_profile_write_authorized"`
	OperationalCapacityConsumptionAuthorized          bool   `json:"operational_capacity_consumption_authorized"`
	ProcessTerminationAuthorized                      bool   `json:"process_termination_authorized"`
	ShaderOrPostprocessInjectionAuthorized            bool   `json:"shader_or_postprocess_injection_authorized"`
	CloudAutomaticInvocationAuthorized                bool   `json:"cloud_automatic_invocation_authorized"`
	PublicSnapshotAuthorized                          bool   `json:"public_snapshot_authorized"`
	PublicUploadAuthorized                            bool   `json:"public_upload_authorized"`
	Event182Authorized                                bool   `json:"event182_authorized"`
	ExecutionAuthorityGranted                         bool   `json:"execution_authority_granted"`
	CaptureAuthorityGranted                           bool   `json:"capture_authority_granted"`
	MutationAuthorityGranted                          bool   `json:"mutation_authority_granted"`
	ProductionMergeAuthorized                         bool   `json:"production_merge_authorized"`
	PublicReleaseAuthorized                           bool   `json:"public_release_authorized"`
	SourcePromotionAuthorized                         bool   `json:"source_promotion_authorized"`
	BindingSHA256                                     string `json:"binding_sha256"`
}

func BuildSelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade(inputs SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockadeInputs) (SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade, error) {
	if err := validateTypedEvidenceTrustFreshnessBlockadePrerequisite(inputs.TypedEvidenceTrustFreshnessBlockade); err != nil {
		return SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade{}, fmt.Errorf("selection-trusted typed-evidence blockade prerequisite: %w", err)
	}
	upstream := inputs.TypedEvidenceTrustFreshnessBlockade
	result := SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade{
		SchemaVersion: SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockadeSchemaVersion,
		TypedEvidenceTrustFreshnessBlockadeSHA256:      upstream.BindingSHA256,
		ReplacementSetFeatureOntologyBlockadeSHA256:    upstream.ReplacementSetFeatureOntologyBlockadeSHA256,
		CleanPublicExportQualificationBlockadeSHA256:   upstream.CleanPublicExportQualificationBlockadeSHA256,
		DependencySBOMLicenseArtifactAttestationSHA256: upstream.DependencySBOMLicenseArtifactAttestationBlockadeSHA256,
		CoverageStaticAnalysisBaselineBlockadeSHA256:   upstream.CoverageStaticAnalysisBaselineBlockadeBindingSHA256,
		BranchEvidenceRetentionPlanBlockadeSHA256:      upstream.BranchEvidenceRetentionPlanBlockadeBindingSHA256,
		WorkProductEvidenceIndexBlockadeSHA256:         upstream.WorkProductEvidenceIndexBlockadeBindingSHA256,
		OperationalControlPlaneKernelBlockadeSHA256:    upstream.OperationalControlPlaneKernelBlockadeBindingSHA256,
		ManifestEvaluationUnix:                         upstream.ManifestEvaluationUnix,
		LinkResolutionEvaluationUnix:                   upstream.LinkResolutionEvaluationUnix,
		DevelopmentOnly:                                true,
		PlanningOnly:                                   true,
		ReadOnly:                                       true,
		Blocked:                                        true,
		BlockReason:                                    SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockadeReason,
	}
	result.BindingSHA256 = sceneResidencyBoundedSolverBlockadeIdentity(result)
	return result, nil
}

func ValidateSelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade(result SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade, inputs SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockadeInputs) error {
	expected, err := BuildSelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade(inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) ||
		result.SchemaVersion != SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockadeSchemaVersion ||
		result.BindingSHA256 == "" || result.BindingSHA256 != sceneResidencyBoundedSolverBlockadeIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockadeReason ||
		sceneResidencyBoundedSolverAuthorityOpen(result) {
		return fmt.Errorf("selection-trusted scene-residency bounded-solver blockade identity or authority drifted")
	}
	return nil
}

func validateTypedEvidenceTrustFreshnessBlockadePrerequisite(result progressiveqa.SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade) error {
	if result.SchemaVersion != progressiveqa.SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockadeSchemaVersion ||
		result.BindingSHA256 == "" || result.BindingSHA256 != sceneResidencyBoundedSolverUpstreamIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != progressiveqa.SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockadeReason ||
		result.ManifestEvaluationUnix <= 0 || result.LinkResolutionEvaluationUnix <= 0 {
		return fmt.Errorf("typed-evidence-trust-freshness blockade identity drifted")
	}
	value := reflect.ValueOf(result)
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		field := value.Field(index)
		name := typeOf.Field(index).Name
		switch field.Kind() {
		case reflect.String:
			if strings.HasSuffix(name, "SHA256") && !sceneResidencyBoundedSolverValidUpperHex64(field.String()) {
				return fmt.Errorf("typed-evidence-trust-freshness blockade hash drifted: %s", name)
			}
		case reflect.Bool:
			want := name == "DevelopmentOnly" || name == "PlanningOnly" || name == "ReadOnly" || name == "Blocked"
			if field.Bool() != want {
				return fmt.Errorf("typed-evidence-trust-freshness blockade authority drifted: %s", name)
			}
		}
	}
	return nil
}

func sceneResidencyBoundedSolverAuthorityOpen(result SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade) bool {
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

func sceneResidencyBoundedSolverUpstreamIdentity(result progressiveqa.SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func sceneResidencyBoundedSolverBlockadeIdentity(result SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade) string {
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
