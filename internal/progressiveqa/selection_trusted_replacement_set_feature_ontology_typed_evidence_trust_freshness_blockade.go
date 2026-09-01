package progressiveqa

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"strings"

	"skyrimmodops/supervisor/internal/modexpansion"
)

const SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockadeSchemaVersion = "modops.post-event181-typed-evidence-trust-freshness-selection-trusted-replacement-set-feature-ontology-blockade.v1"

const SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockadeReason = "NO_EXPLICIT_FRESH_TYPED_EVIDENCE_OR_TRUST_POLICY_OR_ATTESTATION_OR_INDEPENDENT_REVIEW_OR_FRESHNESS_OR_REUSE_OR_RUNTIME_AUTHORIZATION_OR_PROGRESSIVE_QA_EVALUATION_AUTHORITY"

type SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockadeInputs struct {
	ReplacementSetFeatureOntologyBlockade modexpansion.SelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockade
}

type SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade struct {
	SchemaVersion                                                      string `json:"schema_version"`
	ReplacementSetFeatureOntologyBlockadeSHA256                        string `json:"replacement_set_feature_ontology_blockade_binding_sha256"`
	CleanPublicExportQualificationBlockadeSHA256                       string `json:"clean_public_export_qualification_blockade_binding_sha256"`
	DependencySBOMLicenseArtifactAttestationBlockadeSHA256             string `json:"dependency_sbom_license_artifact_attestation_blockade_binding_sha256"`
	CoverageStaticAnalysisBaselineBlockadeBindingSHA256                string `json:"coverage_static_analysis_baseline_blockade_binding_sha256"`
	BranchEvidenceRetentionPlanBlockadeBindingSHA256                   string `json:"evidence_bound_retention_plan_blockade_binding_sha256"`
	WorkProductEvidenceIndexBlockadeBindingSHA256                      string `json:"work_product_evidence_index_blockade_binding_sha256"`
	OperationalControlPlaneKernelBlockadeBindingSHA256                 string `json:"operational_control_plane_kernel_blockade_binding_sha256"`
	ManifestEvaluationUnix                                             int64  `json:"manifest_evaluation_unix"`
	LinkResolutionEvaluationUnix                                       int64  `json:"link_resolution_evaluation_unix"`
	DevelopmentOnly                                                    bool   `json:"development_only"`
	PlanningOnly                                                       bool   `json:"planning_only"`
	ReadOnly                                                           bool   `json:"read_only"`
	Blocked                                                            bool   `json:"blocked"`
	BlockReason                                                        string `json:"block_reason"`
	HistoricalProgressiveQATrustPolicySealInvocationAuthorized         bool   `json:"historical_progressive_qa_trust_policy_seal_invocation_authorized"`
	HistoricalProgressiveQAEvidenceAttestationSealInvocationAuthorized bool   `json:"historical_progressive_qa_evidence_attestation_seal_invocation_authorized"`
	HistoricalProgressiveQATrustedEvaluationInvocationAuthorized       bool   `json:"historical_progressive_qa_trusted_evaluation_invocation_authorized"`
	TypedEvidenceIngestionAuthorized                                   bool   `json:"typed_evidence_ingestion_authorized"`
	EvidenceBytesBindingAuthorized                                     bool   `json:"evidence_bytes_binding_authorized"`
	TrustPolicyConstructionAuthorized                                  bool   `json:"trust_policy_construction_authorized"`
	TrustRootUseAuthorized                                             bool   `json:"trust_root_use_authorized"`
	TrustedProducerAllowlistUseAuthorized                              bool   `json:"trusted_producer_allowlist_use_authorized"`
	TrustedReviewerAllowlistUseAuthorized                              bool   `json:"trusted_reviewer_allowlist_use_authorized"`
	EvidenceAttestationConstructionAuthorized                          bool   `json:"evidence_attestation_construction_authorized"`
	IndependentReviewDecisionAuthorized                                bool   `json:"independent_review_decision_authorized"`
	EvidenceClassLaneEvaluationAuthorized                              bool   `json:"evidence_class_lane_evaluation_authorized"`
	SubjectFreshnessEvaluationAuthorized                               bool   `json:"subject_freshness_evaluation_authorized"`
	ReuseIntervalEvaluationAuthorized                                  bool   `json:"reuse_interval_evaluation_authorized"`
	RuntimeAuthorizationIdentityBindingAuthorized                      bool   `json:"runtime_authorization_identity_binding_authorized"`
	RehashedEvidenceAdmissionAuthorized                                bool   `json:"rehashed_evidence_admission_authorized"`
	RuntimeUnknownPassAuthorized                                       bool   `json:"runtime_unknown_pass_authorized"`
	SyntheticRuntimePassAuthorized                                     bool   `json:"synthetic_runtime_pass_authorized"`
	ProgressiveQAEvaluationAuthorized                                  bool   `json:"progressive_qa_evaluation_authorized"`
	DurablePassAdmissionAuthorized                                     bool   `json:"durable_pass_admission_authorized"`
	FeatureOntologyConstructionAuthorized                              bool   `json:"feature_ontology_construction_authorized"`
	BaselineSetGraphConstructionAuthorized                             bool   `json:"baseline_set_graph_construction_authorized"`
	ReplacementSetGraphConstructionAuthorized                          bool   `json:"replacement_set_graph_construction_authorized"`
	OntologyReviewEvidenceIngestionAuthorized                          bool   `json:"ontology_review_evidence_ingestion_authorized"`
	ReplacementReviewEvidenceIngestionAuthorized                       bool   `json:"replacement_review_evidence_ingestion_authorized"`
	OntologyAndGraphIdentityBindingAuthorized                          bool   `json:"ontology_and_graph_identity_binding_authorized"`
	ReplacementMigrationDecisionAuthorized                             bool   `json:"replacement_migration_decision_authorized"`
	ReplacementProviderDecisionAuthorized                              bool   `json:"replacement_provider_decision_authorized"`
	CleanPublicExportTreeCreationAuthorized                            bool   `json:"clean_public_export_tree_creation_authorized"`
	PublicSnapshotAuthorized                                           bool   `json:"public_snapshot_authorized"`
	PublicUploadAuthorized                                             bool   `json:"public_upload_authorized"`
	FilesystemReadsAuthorized                                          bool   `json:"filesystem_reads_authorized"`
	FilesystemWritesAuthorized                                         bool   `json:"filesystem_writes_authorized"`
	ProviderCallsAuthorized                                            bool   `json:"provider_calls_authorized"`
	NetworkCallsAuthorized                                             bool   `json:"network_calls_authorized"`
	GameOrMO2AccessAuthorized                                          bool   `json:"game_or_mo2_access_authorized"`
	GameOrMO2ExecutionAuthorized                                       bool   `json:"game_or_mo2_execution_authorized"`
	SKSELaunchAuthorized                                               bool   `json:"skse_launch_authorized"`
	RuntimeActionAuthorized                                            bool   `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized                                           bool   `json:"runtime_capture_authorized"`
	RuntimeInputAuthorized                                             bool   `json:"runtime_input_authorized"`
	RuntimeLaunchAuthorized                                            bool   `json:"runtime_launch_authorized"`
	RuntimeOperationalExecutionAuthorized                              bool   `json:"runtime_operational_execution_authorized"`
	FilesystemMutationAuthorized                                       bool   `json:"filesystem_mutation_authorized"`
	ConfigOrDriverWriteAuthorized                                      bool   `json:"config_or_driver_write_authorized"`
	SaveOrCosaveWriteAuthorized                                        bool   `json:"save_or_cosave_write_authorized"`
	InstallationAuthorized                                             bool   `json:"installation_authorized"`
	ModActivationAuthorized                                            bool   `json:"mod_activation_authorized"`
	AutomaticModDeletionAuthorized                                     bool   `json:"automatic_mod_deletion_authorized"`
	LOOTApplyAuthorized                                                bool   `json:"loot_apply_authorized"`
	LoadOrderApplyAuthorized                                           bool   `json:"load_order_apply_authorized"`
	FormalProfileWriteAuthorized                                       bool   `json:"formal_profile_write_authorized"`
	OperationalCapacityConsumptionAuthorized                           bool   `json:"operational_capacity_consumption_authorized"`
	ProcessTerminationAuthorized                                       bool   `json:"process_termination_authorized"`
	ShaderOrPostprocessInjectionAuthorized                             bool   `json:"shader_or_postprocess_injection_authorized"`
	CloudAutomaticInvocationAuthorized                                 bool   `json:"cloud_automatic_invocation_authorized"`
	Event182Authorized                                                 bool   `json:"event182_authorized"`
	ExecutionAuthorityGranted                                          bool   `json:"execution_authority_granted"`
	CaptureAuthorityGranted                                            bool   `json:"capture_authority_granted"`
	MutationAuthorityGranted                                           bool   `json:"mutation_authority_granted"`
	ProductionMergeAuthorized                                          bool   `json:"production_merge_authorized"`
	PublicReleaseAuthorized                                            bool   `json:"public_release_authorized"`
	SourcePromotionAuthorized                                          bool   `json:"source_promotion_authorized"`
	BindingSHA256                                                      string `json:"binding_sha256"`
}

func BuildSelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade(inputs SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockadeInputs) (SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade, error) {
	if err := validateReplacementSetFeatureOntologyBlockadePrerequisite(inputs.ReplacementSetFeatureOntologyBlockade); err != nil {
		return SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade{}, fmt.Errorf("selection-trusted replacement-set-feature-ontology blockade prerequisite: %w", err)
	}
	upstream := inputs.ReplacementSetFeatureOntologyBlockade
	result := SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade{
		SchemaVersion: SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockadeSchemaVersion,
		ReplacementSetFeatureOntologyBlockadeSHA256:            upstream.BindingSHA256,
		CleanPublicExportQualificationBlockadeSHA256:           upstream.CleanPublicExportQualificationBlockadeSHA256,
		DependencySBOMLicenseArtifactAttestationBlockadeSHA256: upstream.DependencySBOMLicenseArtifactAttestationBlockadeSHA256,
		CoverageStaticAnalysisBaselineBlockadeBindingSHA256:    upstream.CoverageStaticAnalysisBaselineBlockadeBindingSHA256,
		BranchEvidenceRetentionPlanBlockadeBindingSHA256:       upstream.BranchEvidenceRetentionPlanBlockadeBindingSHA256,
		WorkProductEvidenceIndexBlockadeBindingSHA256:          upstream.WorkProductEvidenceIndexBlockadeBindingSHA256,
		OperationalControlPlaneKernelBlockadeBindingSHA256:     upstream.OperationalControlPlaneKernelBlockadeBindingSHA256,
		ManifestEvaluationUnix:                                 upstream.ManifestEvaluationUnix,
		LinkResolutionEvaluationUnix:                           upstream.LinkResolutionEvaluationUnix,
		DevelopmentOnly:                                        true,
		PlanningOnly:                                           true,
		ReadOnly:                                               true,
		Blocked:                                                true,
		BlockReason:                                            SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockadeReason,
	}
	result.BindingSHA256 = typedEvidenceTrustFreshnessBlockadeIdentity(result)
	return result, nil
}

func ValidateSelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade(result SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade, inputs SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockadeInputs) error {
	expected, err := BuildSelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade(inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) ||
		result.SchemaVersion != SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockadeSchemaVersion ||
		result.BindingSHA256 == "" || result.BindingSHA256 != typedEvidenceTrustFreshnessBlockadeIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockadeReason ||
		typedEvidenceTrustFreshnessAuthorityOpen(result) {
		return fmt.Errorf("selection-trusted typed-evidence-trust-freshness blockade identity or authority drifted")
	}
	return nil
}

func validateReplacementSetFeatureOntologyBlockadePrerequisite(result modexpansion.SelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockade) error {
	if result.SchemaVersion != modexpansion.SelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockadeSchemaVersion ||
		result.BindingSHA256 == "" || result.BindingSHA256 != typedEvidenceTrustFreshnessUpstreamIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != modexpansion.SelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockadeReason ||
		result.ManifestEvaluationUnix <= 0 || result.LinkResolutionEvaluationUnix <= 0 {
		return fmt.Errorf("replacement-set-feature-ontology blockade identity drifted")
	}
	value := reflect.ValueOf(result)
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		field := value.Field(index)
		name := typeOf.Field(index).Name
		switch field.Kind() {
		case reflect.String:
			if strings.HasSuffix(name, "SHA256") && !typedEvidenceTrustFreshnessValidUpperHex64(field.String()) {
				return fmt.Errorf("replacement-set-feature-ontology blockade hash drifted: %s", name)
			}
		case reflect.Bool:
			want := name == "DevelopmentOnly" || name == "PlanningOnly" || name == "ReadOnly" || name == "Blocked"
			if field.Bool() != want {
				return fmt.Errorf("replacement-set-feature-ontology blockade authority drifted: %s", name)
			}
		}
	}
	return nil
}

func typedEvidenceTrustFreshnessAuthorityOpen(result SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade) bool {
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

func typedEvidenceTrustFreshnessUpstreamIdentity(result modexpansion.SelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func typedEvidenceTrustFreshnessBlockadeIdentity(result SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func typedEvidenceTrustFreshnessValidUpperHex64(value string) bool {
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
