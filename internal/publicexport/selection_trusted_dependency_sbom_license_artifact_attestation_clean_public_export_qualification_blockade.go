package publicexport

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"strings"

	"skyrimmodops/supervisor/internal/releaseattestation"
)

const SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockadeSchemaVersion = "modops.post-event181-clean-public-export-qualification-selection-trusted-dependency-sbom-license-artifact-attestation-blockade.v1"

const SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockadeReason = "NO_EXPLICIT_FRESH_CLEAN_EXPORT_TREE_CREATION_OR_GIT_HISTORY_REMOVAL_OR_PUBLIC_PRIVACY_SCANNER_OR_SECRET_SCAN_OR_BINARY_ARCHIVE_INSPECTION_OR_LOCAL_PATH_ACCOUNT_PROFILE_PRIVATE_HOSTING_IDENTITY_LEAK_CHECK_OR_SBOM_LICENSE_PROVENANCE_VALIDATION_OR_REPRODUCIBLE_BUILD_OR_SIGNING_ATTESTATION_REVIEW_OR_PUBLIC_SNAPSHOT_QUALIFICATION_CREATION_UPLOAD_RELEASE_AUTHORITY"

type SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockadeInputs struct {
	DependencySBOMLicenseArtifactAttestationBlockade releaseattestation.SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade
}

type SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade struct {
	SchemaVersion                                          string `json:"schema_version"`
	DependencySBOMLicenseArtifactAttestationBlockadeSHA256 string `json:"dependency_sbom_license_artifact_attestation_blockade_binding_sha256"`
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
	CleanPublicExportTreeCreationAuthorized                bool   `json:"clean_public_export_tree_creation_authorized"`
	InheritedGitHistoryRemovalAuthorized                   bool   `json:"inherited_git_history_removal_authorized"`
	HistoricalPrivacyScannerInvocationAuthorized           bool   `json:"historical_privacy_scanner_invocation_authorized"`
	PublicExportFilesystemReadAuthorized                   bool   `json:"public_export_filesystem_read_authorized"`
	PublicExportFilesystemWriteAuthorized                  bool   `json:"public_export_filesystem_write_authorized"`
	PublicExportBinaryInspectionAuthorized                 bool   `json:"public_export_binary_inspection_authorized"`
	PublicExportArchiveInspectionAuthorized                bool   `json:"public_export_archive_inspection_authorized"`
	PublicExportUTF8SecretScanAuthorized                   bool   `json:"public_export_utf8_secret_scan_authorized"`
	PublicExportUTF16SecretScanAuthorized                  bool   `json:"public_export_utf16_secret_scan_authorized"`
	LocalAbsolutePathLeakCheckAuthorized                   bool   `json:"local_absolute_path_leak_check_authorized"`
	OSAccountIdentityLeakCheckAuthorized                   bool   `json:"os_account_identity_leak_check_authorized"`
	ProfileIdentityLeakCheckAuthorized                     bool   `json:"profile_identity_leak_check_authorized"`
	PrivateHostingIdentityLeakCheckAuthorized              bool   `json:"private_hosting_identity_leak_check_authorized"`
	DevelopmentRepositoryIdentityLeakCheckAuthorized       bool   `json:"development_repository_identity_leak_check_authorized"`
	DevelopmentCommitIdentityLeakCheckAuthorized           bool   `json:"development_commit_identity_leak_check_authorized"`
	WorkflowJobCheckArtifactIdentityLeakCheckAuthorized    bool   `json:"workflow_job_check_artifact_identity_leak_check_authorized"`
	SBOMLicenseProvenanceValidationAuthorized              bool   `json:"sbom_license_provenance_validation_authorized"`
	ReproducibleBuildValidationAuthorized                  bool   `json:"reproducible_build_validation_authorized"`
	SigningAttestationReviewAuthorized                     bool   `json:"signing_attestation_review_authorized"`
	PublicSnapshotQualificationAuthorized                  bool   `json:"public_snapshot_qualification_authorized"`
	PublicSnapshotCreationAuthorized                       bool   `json:"public_snapshot_creation_authorized"`
	PublicSnapshotAuthorized                               bool   `json:"public_snapshot_authorized"`
	PublicUploadAuthorized                                 bool   `json:"public_upload_authorized"`
	VulnerabilityScannerInvocationAuthorized               bool   `json:"vulnerability_scanner_invocation_authorized"`
	AdvisoryDataIngestionAuthorized                        bool   `json:"advisory_data_ingestion_authorized"`
	DependencyInventoryEnumerationAuthorized               bool   `json:"dependency_inventory_enumeration_authorized"`
	SBOMGenerationAuthorized                               bool   `json:"sbom_generation_authorized"`
	LicenseInventoryAuthorized                             bool   `json:"license_inventory_authorized"`
	ProvenanceInventoryAuthorized                          bool   `json:"provenance_inventory_authorized"`
	ArtifactChecksumCalculationAuthorized                  bool   `json:"artifact_checksum_calculation_authorized"`
	ReproducibleBuildIdentityBindingAuthorized             bool   `json:"reproducible_build_identity_binding_authorized"`
	SigningKeyAccessAuthorized                             bool   `json:"signing_key_access_authorized"`
	ArtifactSigningAuthorized                              bool   `json:"artifact_signing_authorized"`
	AttestationPolicyBuildAuthorized                       bool   `json:"attestation_policy_build_authorized"`
	ReleaseQualificationAuthorized                         bool   `json:"release_qualification_authorized"`
	CoverageBaselineBuildAuthorized                        bool   `json:"coverage_baseline_build_authorized"`
	BranchDeletionAuthorized                               bool   `json:"branch_deletion_authorized"`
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
	ExecutionAuthorityGranted                              bool   `json:"execution_authority_granted"`
	CaptureAuthorityGranted                                bool   `json:"capture_authority_granted"`
	MutationAuthorityGranted                               bool   `json:"mutation_authority_granted"`
	ProductionMergeAuthorized                              bool   `json:"production_merge_authorized"`
	PublicReleaseAuthorized                                bool   `json:"public_release_authorized"`
	SourcePromotionAuthorized                              bool   `json:"source_promotion_authorized"`
	BindingSHA256                                          string `json:"binding_sha256"`
}

func BuildSelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade(inputs SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockadeInputs) (SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade, error) {
	if err := validateDependencySBOMLicenseArtifactAttestationBlockadePrerequisite(inputs.DependencySBOMLicenseArtifactAttestationBlockade); err != nil {
		return SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade{}, fmt.Errorf("selection-trusted dependency-SBOM-license-artifact-attestation blockade prerequisite: %w", err)
	}
	upstream := inputs.DependencySBOMLicenseArtifactAttestationBlockade
	result := SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade{
		SchemaVersion: SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockadeSchemaVersion,
		DependencySBOMLicenseArtifactAttestationBlockadeSHA256: upstream.BindingSHA256,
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
		BlockReason:                                            SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockadeReason,
	}
	result.BindingSHA256 = cleanPublicExportQualificationBlockadeIdentity(result)
	return result, nil
}

func ValidateSelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade(result SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade, inputs SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockadeInputs) error {
	expected, err := BuildSelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade(inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) ||
		result.SchemaVersion != SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockadeSchemaVersion ||
		result.BindingSHA256 == "" || result.BindingSHA256 != cleanPublicExportQualificationBlockadeIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockadeReason ||
		cleanPublicExportQualificationAuthorityOpen(result) {
		return fmt.Errorf("selection-trusted clean-public-export-qualification blockade identity or authority drifted")
	}
	return nil
}

func validateDependencySBOMLicenseArtifactAttestationBlockadePrerequisite(result releaseattestation.SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade) error {
	if result.SchemaVersion != releaseattestation.SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeSchemaVersion ||
		result.BindingSHA256 == "" || result.BindingSHA256 != dependencySBOMLicenseArtifactAttestationBlockadeIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != releaseattestation.SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeReason ||
		result.ManifestEvaluationUnix <= 0 || result.LinkResolutionEvaluationUnix <= 0 {
		return fmt.Errorf("dependency-SBOM-license-artifact-attestation blockade identity drifted")
	}
	value := reflect.ValueOf(result)
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		field := value.Field(index)
		name := typeOf.Field(index).Name
		switch field.Kind() {
		case reflect.String:
			if strings.HasSuffix(name, "SHA256") && !validUpperHex64(field.String()) {
				return fmt.Errorf("dependency-attestation blockade hash drifted: %s", name)
			}
		case reflect.Bool:
			want := name == "DevelopmentOnly" || name == "PlanningOnly" || name == "ReadOnly" || name == "Blocked"
			if field.Bool() != want {
				return fmt.Errorf("dependency-attestation blockade authority drifted: %s", name)
			}
		}
	}
	return nil
}

func cleanPublicExportQualificationAuthorityOpen(result SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade) bool {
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

func dependencySBOMLicenseArtifactAttestationBlockadeIdentity(result releaseattestation.SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func cleanPublicExportQualificationBlockadeIdentity(result SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func validUpperHex64(value string) bool {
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
