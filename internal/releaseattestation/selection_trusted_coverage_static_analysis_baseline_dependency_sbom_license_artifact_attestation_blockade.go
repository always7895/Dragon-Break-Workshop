package releaseattestation

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"strings"

	"skyrimmodops/supervisor/internal/coveragebaseline"
)

const SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeSchemaVersion = "modops.post-event181-dependency-sbom-license-artifact-attestation-selection-trusted-coverage-static-analysis-baseline-blockade.v1"

const SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeReason = "NO_EXPLICIT_FRESH_VULNERABILITY_SCANNER_OR_ADVISORY_DATA_INGESTION_OR_IDENTITY_BINDING_OR_DEPENDENCY_MODULE_TOOL_ACTION_BINARY_ARCHIVE_INVENTORY_OR_LICENSE_CLASSIFICATION_OR_COMPATIBILITY_EVALUATION_OR_SBOM_GENERATION_INGESTION_VERIFICATION_OR_SPDX_OR_CYCLONEDX_GENERATION_OR_PROVENANCE_INVENTORY_OR_ARTIFACT_CHECKSUM_OR_REPRODUCIBLE_BUILD_IDENTITY_OR_RELEASE_BINARY_BINDING_OR_SIGNING_KEY_ACCESS_OR_ARTIFACT_SIGNING_OR_ATTESTATION_POLICY_BUILD_OR_EMISSION_OR_RELEASE_QUALIFICATION_AUTHORITY"

type SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeInputs struct {
	CoverageStaticAnalysisBaselineBlockade coveragebaseline.SelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockade
}

type SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade struct {
	SchemaVersion                                          string `json:"schema_version"`
	CoverageStaticAnalysisBaselineBlockadeBindingSHA256    string `json:"coverage_static_analysis_baseline_blockade_binding_sha256"`
	BranchEvidenceRetentionPlanBlockadeBindingSHA256       string `json:"evidence_bound_retention_plan_blockade_binding_sha256"`
	WorkProductEvidenceIndexBlockadeBindingSHA256          string `json:"work_product_evidence_index_blockade_binding_sha256"`
	OperationalControlPlaneKernelBlockadeBindingSHA256     string `json:"operational_control_plane_kernel_blockade_binding_sha256"`
	ManifestEvaluationUnix                                 int64  `json:"manifest_evaluation_unix"`
	LinkResolutionEvaluationUnix                           int64  `json:"link_resolution_evaluation_unix"`
	DevelopmentOnly                                        bool   `json:"development_only"`
	PlanningOnly                                           bool   `json:"planning_only"`
	ReadOnly                                               bool   `json:"read_only"`
	Blocked                                                bool   `json:"blocked"`
	BlockReason                                            string `json:"block_reason"`
	VulnerabilityScannerInvocationAuthorized               bool   `json:"vulnerability_scanner_invocation_authorized"`
	AdvisoryDataIngestionAuthorized                        bool   `json:"advisory_data_ingestion_authorized"`
	AdvisoryDataIdentityBindingAuthorized                  bool   `json:"advisory_data_identity_binding_authorized"`
	DependencyInventoryEnumerationAuthorized               bool   `json:"dependency_inventory_enumeration_authorized"`
	GoModuleInventoryAuthorized                            bool   `json:"go_module_inventory_authorized"`
	TransitiveDependencyInventoryAuthorized                bool   `json:"transitive_dependency_inventory_authorized"`
	ToolDependencyInventoryAuthorized                      bool   `json:"tool_dependency_inventory_authorized"`
	ActionDependencyInventoryAuthorized                    bool   `json:"action_dependency_inventory_authorized"`
	BundledBinaryInventoryAuthorized                       bool   `json:"bundled_binary_inventory_authorized"`
	ArchiveDependencyInventoryAuthorized                   bool   `json:"archive_dependency_inventory_authorized"`
	LicenseInventoryAuthorized                             bool   `json:"license_inventory_authorized"`
	LicenseClassificationAuthorized                        bool   `json:"license_classification_authorized"`
	LicenseCompatibilityEvaluationAuthorized               bool   `json:"license_compatibility_evaluation_authorized"`
	UnknownComponentAdmissionAuthorized                    bool   `json:"unknown_component_admission_authorized"`
	IncompatibleComponentAdmissionAuthorized               bool   `json:"incompatible_component_admission_authorized"`
	SBOMGenerationAuthorized                               bool   `json:"sbom_generation_authorized"`
	SBOMDocumentIngestionAuthorized                        bool   `json:"sbom_document_ingestion_authorized"`
	SBOMVerificationAuthorized                             bool   `json:"sbom_verification_authorized"`
	SPDXGenerationAuthorized                               bool   `json:"spdx_generation_authorized"`
	CycloneDXGenerationAuthorized                          bool   `json:"cyclonedx_generation_authorized"`
	ProvenanceInventoryAuthorized                          bool   `json:"provenance_inventory_authorized"`
	ArtifactChecksumCalculationAuthorized                  bool   `json:"artifact_checksum_calculation_authorized"`
	ReproducibleBuildIdentityBindingAuthorized             bool   `json:"reproducible_build_identity_binding_authorized"`
	ReleaseBinaryBindingAuthorized                         bool   `json:"release_binary_binding_authorized"`
	SigningKeyAccessAuthorized                             bool   `json:"signing_key_access_authorized"`
	ArtifactSigningAuthorized                              bool   `json:"artifact_signing_authorized"`
	AttestationPolicyBuildAuthorized                       bool   `json:"attestation_policy_build_authorized"`
	AttestationEmissionAuthorized                          bool   `json:"attestation_emission_authorized"`
	ReleaseQualificationAuthorized                         bool   `json:"release_qualification_authorized"`
	CoveragePackageEnumerationAuthorized                   bool   `json:"coverage_package_enumeration_authorized"`
	GoListExecutionAuthorized                              bool   `json:"go_list_execution_authorized"`
	GoListOutputIngestionAuthorized                        bool   `json:"go_list_output_ingestion_authorized"`
	GoTestCoverProfileExecutionAuthorized                  bool   `json:"go_test_coverprofile_execution_authorized"`
	GoToolCoverExecutionAuthorized                         bool   `json:"go_tool_cover_execution_authorized"`
	CoverageCommandExecutionAuthorized                     bool   `json:"coverage_command_execution_authorized"`
	CoverageProfileIngestionAuthorized                     bool   `json:"coverage_profile_ingestion_authorized"`
	CoverageProfileParsingAuthorized                       bool   `json:"coverage_profile_parsing_authorized"`
	PackageInventoryBuildAuthorized                        bool   `json:"package_inventory_build_authorized"`
	PackageClassificationAuthorized                        bool   `json:"package_classification_authorized"`
	CoverageStatementCountingAuthorized                    bool   `json:"coverage_statement_counting_authorized"`
	CoverageSummaryCalculationAuthorized                   bool   `json:"coverage_summary_calculation_authorized"`
	CoverageFloorEvaluationAuthorized                      bool   `json:"coverage_floor_evaluation_authorized"`
	CoverageRegressionEvaluationAuthorized                 bool   `json:"coverage_regression_evaluation_authorized"`
	CommandPackageDelegationAnalysisAuthorized             bool   `json:"command_package_delegation_analysis_authorized"`
	DirectTestClassificationAuthorized                     bool   `json:"direct_test_classification_authorized"`
	StaticAnalyzerInvocationAuthorized                     bool   `json:"static_analyzer_invocation_authorized"`
	StaticAnalyzerOutputIngestionAuthorized                bool   `json:"static_analyzer_output_ingestion_authorized"`
	GoVetInvocationAuthorized                              bool   `json:"go_vet_invocation_authorized"`
	CodeQLInvocationAuthorized                             bool   `json:"codeql_invocation_authorized"`
	AnalyzerToolIdentityBindingAuthorized                  bool   `json:"analyzer_tool_identity_binding_authorized"`
	CoverageBaselineBuildAuthorized                        bool   `json:"coverage_baseline_build_authorized"`
	CoverageBaselineDocumentEmissionAuthorized             bool   `json:"coverage_baseline_document_emission_authorized"`
	CoverageBaselineIdentityClaimAuthorized                bool   `json:"coverage_baseline_identity_claim_authorized"`
	BranchCandidateEvidenceIngestionAuthorized             bool   `json:"branch_candidate_evidence_ingestion_authorized"`
	GitRefEnumerationAuthorized                            bool   `json:"git_ref_enumeration_authorized"`
	GitCommitTreeIdentityReadAuthorized                    bool   `json:"git_commit_tree_identity_read_authorized"`
	DefaultBranchStatusReadAuthorized                      bool   `json:"default_branch_status_read_authorized"`
	PullRequestStatusReadAuthorized                        bool   `json:"pull_request_status_read_authorized"`
	WorkflowStatusReadAuthorized                           bool   `json:"workflow_status_read_authorized"`
	ReceiptIntroductionCountingAuthorized                  bool   `json:"receipt_introduction_counting_authorized"`
	DescendantReceiptDependencyAnalysisAuthorized          bool   `json:"descendant_receipt_dependency_analysis_authorized"`
	ActiveDependentRefAnalysisAuthorized                   bool   `json:"active_dependent_ref_analysis_authorized"`
	UnpushedLocalCommitDetectionAuthorized                 bool   `json:"unpushed_local_commit_detection_authorized"`
	SupersededStatusIngestionAuthorized                    bool   `json:"superseded_status_ingestion_authorized"`
	ExactRefRevalidationAuthorized                         bool   `json:"exact_ref_revalidation_authorized"`
	AncestryRevalidationAuthorized                         bool   `json:"ancestry_revalidation_authorized"`
	ReceiptDependencyRevalidationAuthorized                bool   `json:"receipt_dependency_revalidation_authorized"`
	ExportEvidenceIngestionAuthorized                      bool   `json:"export_evidence_ingestion_authorized"`
	RollbackEvidenceIngestionAuthorized                    bool   `json:"rollback_evidence_ingestion_authorized"`
	BranchRetentionClassificationAuthorized                bool   `json:"branch_retention_classification_authorized"`
	ProtectedEvidenceClassificationAuthorized              bool   `json:"protected_evidence_classification_authorized"`
	ActiveDependencyClassificationAuthorized               bool   `json:"active_dependency_classification_authorized"`
	SupersededRepairClassificationAuthorized               bool   `json:"superseded_repair_classification_authorized"`
	DeletionCandidateClassificationAuthorized              bool   `json:"deletion_candidate_classification_authorized"`
	DeletionReviewEligibilityClaimAuthorized               bool   `json:"deletion_review_eligibility_claim_authorized"`
	BranchRetentionPlanBuildAuthorized                     bool   `json:"branch_retention_plan_build_authorized"`
	BranchRetentionPlanDocumentEmissionAuthorized          bool   `json:"branch_retention_plan_document_emission_authorized"`
	BranchRetentionPlanIdentityClaimAuthorized             bool   `json:"branch_retention_plan_identity_claim_authorized"`
	BranchDeletionAuthorized                               bool   `json:"branch_deletion_authorized"`
	BranchDeletionExecuted                                 bool   `json:"branch_deletion_executed"`
	RetentionInputDocumentIngestionAuthorized              bool   `json:"retention_input_document_ingestion_authorized"`
	WorkProductEvidenceInputDocumentIngestionAuthorized    bool   `json:"work_product_evidence_input_document_ingestion_authorized"`
	WorkProductEvidenceIndexDocumentIngestionAuthorized    bool   `json:"work_product_evidence_index_document_ingestion_authorized"`
	StableControlDocumentReadAuthorized                    bool   `json:"stable_control_document_read_authorized"`
	WorkProductEvidenceIndexRebuildAuthorized              bool   `json:"work_product_evidence_index_rebuild_authorized"`
	ExactWorkProductEvidenceIndexMatchValidationAuthorized bool   `json:"exact_work_product_evidence_index_match_validation_authorized"`
	ArtifactIdentityValidationAuthorized                   bool   `json:"artifact_identity_validation_authorized"`
	WorkProductEvidenceBindingValidationAuthorized         bool   `json:"work_product_evidence_binding_validation_authorized"`
	EvidenceSubjectBindingValidationAuthorized             bool   `json:"evidence_subject_binding_validation_authorized"`
	InstalledStateEvidenceValidationAuthorized             bool   `json:"installed_state_evidence_validation_authorized"`
	ReplacementCoverageEvidenceValidationAuthorized        bool   `json:"replacement_coverage_evidence_validation_authorized"`
	RollbackEvidenceValidationAuthorized                   bool   `json:"rollback_evidence_validation_authorized"`
	ModsetFreezeEvidenceValidationAuthorized               bool   `json:"modset_freeze_evidence_validation_authorized"`
	SemanticEvidenceIngestionAuthorized                    bool   `json:"semantic_evidence_ingestion_authorized"`
	SemanticEvidenceTypingAuthorized                       bool   `json:"semantic_evidence_typing_authorized"`
	RetentionClassificationAuthorized                      bool   `json:"retention_classification_authorized"`
	SafeToDeleteClassificationAuthorized                   bool   `json:"safe_to_delete_classification_authorized"`
	ImmediatePreDeleteRevalidationClassificationAuthorized bool   `json:"immediate_pre_delete_revalidation_classification_authorized"`
	CompleteArtifactAccountingAuthorized                   bool   `json:"complete_artifact_accounting_authorized"`
	RetentionCountsCalculationAuthorized                   bool   `json:"retention_counts_calculation_authorized"`
	RetentionPlanBuildAuthorized                           bool   `json:"retention_plan_build_authorized"`
	RetentionPlanDocumentEmissionAuthorized                bool   `json:"retention_plan_document_emission_authorized"`
	RetentionPlanIdentityClaimAuthorized                   bool   `json:"retention_plan_identity_claim_authorized"`
	RetentionAdmissionBuildAuthorized                      bool   `json:"retention_admission_build_authorized"`
	RetentionAdmissionDocumentEmissionAuthorized           bool   `json:"retention_admission_document_emission_authorized"`
	RetentionAdmissionIdentityClaimAuthorized              bool   `json:"retention_admission_identity_claim_authorized"`
	DeletionAuthorized                                     bool   `json:"deletion_authorized"`
	FilesystemReadsAuthorized                              bool   `json:"filesystem_reads_authorized"`
	FilesystemWritesAuthorized                             bool   `json:"filesystem_writes_authorized"`
	ProviderCallsAuthorized                                bool   `json:"provider_calls_authorized"`
	NetworkCallsAuthorized                                 bool   `json:"network_calls_authorized"`
	GameOrMO2AccessAuthorized                              bool   `json:"game_or_mo2_access_authorized"`
	GameOrMO2ExecutionAuthorized                           bool   `json:"game_or_mo2_execution_authorized"`
	SKSELaunchAuthorized                                   bool   `json:"skse_launch_authorized"`
	RuntimeActionAuthorized                                bool   `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized                               bool   `json:"runtime_capture_authorized"`
	RuntimeInputAuthorized                                 bool   `json:"runtime_input_authorized"`
	RuntimeLaunchAuthorized                                bool   `json:"runtime_launch_authorized"`
	RuntimeOperationalExecutionAuthorized                  bool   `json:"runtime_operational_execution_authorized"`
	FilesystemMutationAuthorized                           bool   `json:"filesystem_mutation_authorized"`
	ConfigOrDriverWriteAuthorized                          bool   `json:"config_or_driver_write_authorized"`
	SaveOrCosaveWriteAuthorized                            bool   `json:"save_or_cosave_write_authorized"`
	InstallationAuthorized                                 bool   `json:"installation_authorized"`
	ModActivationAuthorized                                bool   `json:"mod_activation_authorized"`
	AutomaticModDeletionAuthorized                         bool   `json:"automatic_mod_deletion_authorized"`
	LOOTApplyAuthorized                                    bool   `json:"loot_apply_authorized"`
	LoadOrderApplyAuthorized                               bool   `json:"load_order_apply_authorized"`
	FormalProfileWriteAuthorized                           bool   `json:"formal_profile_write_authorized"`
	OperationalCapacityConsumptionAuthorized               bool   `json:"operational_capacity_consumption_authorized"`
	ProcessTerminationAuthorized                           bool   `json:"process_termination_authorized"`
	ShaderOrPostprocessInjectionAuthorized                 bool   `json:"shader_or_postprocess_injection_authorized"`
	CloudAutomaticInvocationAuthorized                     bool   `json:"cloud_automatic_invocation_authorized"`
	Event182Authorized                                     bool   `json:"event182_authorized"`
	ProductionMergeAuthorized                              bool   `json:"production_merge_authorized"`
	PublicReleaseAuthorized                                bool   `json:"public_release_authorized"`
	SourcePromotionAuthorized                              bool   `json:"source_promotion_authorized"`
	BindingSHA256                                          string `json:"binding_sha256"`
}

func BuildSelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade(inputs SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeInputs) (SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade, error) {
	if err := validateSelectionTrustedCoverageStaticAnalysisBaselineBlockadePrerequisite(inputs.CoverageStaticAnalysisBaselineBlockade); err != nil {
		return SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade{}, fmt.Errorf("selection-trusted coverage-static-analysis-baseline blockade prerequisite: %w", err)
	}
	upstream := inputs.CoverageStaticAnalysisBaselineBlockade
	result := SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade{
		SchemaVersion: SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeSchemaVersion,
		CoverageStaticAnalysisBaselineBlockadeBindingSHA256: upstream.BindingSHA256,
		BranchEvidenceRetentionPlanBlockadeBindingSHA256:    upstream.BranchEvidenceRetentionPlanBlockadeBindingSHA256,
		WorkProductEvidenceIndexBlockadeBindingSHA256:       upstream.WorkProductEvidenceIndexBlockadeBindingSHA256,
		OperationalControlPlaneKernelBlockadeBindingSHA256:  upstream.OperationalControlPlaneKernelBlockadeBindingSHA256,
		ManifestEvaluationUnix:                              upstream.ManifestEvaluationUnix,
		LinkResolutionEvaluationUnix:                        upstream.LinkResolutionEvaluationUnix,
		DevelopmentOnly:                                     true,
		PlanningOnly:                                        true,
		ReadOnly:                                            true,
		Blocked:                                             true,
		BlockReason:                                         SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeReason,
	}
	result.BindingSHA256 = selectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeIdentity(result)
	return result, nil
}

func ValidateSelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade(result SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade, inputs SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeInputs) error {
	expected, err := BuildSelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade(inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) ||
		result.SchemaVersion != SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeSchemaVersion ||
		result.BindingSHA256 == "" ||
		result.BindingSHA256 != selectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeReason ||
		selectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationAuthorityOpen(result) {
		return fmt.Errorf("selection-trusted coverage-static-analysis-baseline dependency-SBOM-license-artifact-attestation blockade identity or authority drifted")
	}
	return nil
}

func validateSelectionTrustedCoverageStaticAnalysisBaselineBlockadePrerequisite(result coveragebaseline.SelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockade) error {
	if result.SchemaVersion != coveragebaseline.SelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockadeSchemaVersion ||
		result.BindingSHA256 == "" ||
		result.BindingSHA256 != dependencySBOMLicenseArtifactAttestationPrerequisiteIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != coveragebaseline.SelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockadeReason ||
		result.ManifestEvaluationUnix <= 0 || result.LinkResolutionEvaluationUnix <= 0 {
		return fmt.Errorf("coverage-static-analysis-baseline blockade identity drifted")
	}
	value := reflect.ValueOf(result)
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		field := value.Field(index)
		name := typeOf.Field(index).Name
		switch field.Kind() {
		case reflect.String:
			if strings.HasSuffix(name, "SHA256") && !selectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationValidUpperHex64(field.String()) {
				return fmt.Errorf("coverage-static-analysis-baseline blockade hash drifted: %s", name)
			}
		case reflect.Bool:
			want := name == "DevelopmentOnly" || name == "PlanningOnly" || name == "ReadOnly" || name == "Blocked"
			if field.Bool() != want {
				return fmt.Errorf("coverage-static-analysis-baseline blockade authority drifted: %s", name)
			}
		}
	}
	return nil
}

func selectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationAuthorityOpen(result SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade) bool {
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

func dependencySBOMLicenseArtifactAttestationPrerequisiteIdentity(result coveragebaseline.SelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func selectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeIdentity(result SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func selectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationValidUpperHex64(value string) bool {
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
