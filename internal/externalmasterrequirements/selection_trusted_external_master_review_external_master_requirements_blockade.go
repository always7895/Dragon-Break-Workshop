package externalmasterrequirements

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"strings"

	"skyrimmodops/supervisor/internal/externalmasterreview"
)

const SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeSchemaVersion = "modops.post-event181-external-master-requirements-selection-trusted-external-master-review-blockade.v1"

const SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeReason = "NO_EXPLICIT_FRESH_EXTERNAL_MASTER_REQUIREMENTS_OR_EXTERNAL_MASTER_DISPOSITION_DOCUMENT_INGESTION_OR_REQUIREMENT_BUILD_AUTHORITY"

type SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeInputs struct {
	ExternalMasterReviewBlockade externalmasterreview.SelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockade
}

type SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade struct {
	SchemaVersion                                        string "json:\"schema_version\""
	ExternalMasterReviewBlockadeBindingSHA256            string "json:\"external_master_review_blockade_binding_sha256\""
	PluginDependencySurfaceBlockadeBindingSHA256         string "json:\"plugin_dependency_surface_blockade_binding_sha256\""
	MaterializedRuntimeSurfaceAuditBlockadeBindingSHA256 string "json:\"materialized_runtime_surface_audit_blockade_binding_sha256\""
	SelectionTrustedPlanBindingSHA256                    string "json:\"selection_trusted_plan_binding_sha256\""
	AdaptiveTrustedPlanBindingSHA256                     string "json:\"adaptive_trusted_plan_binding_sha256\""
	SelectionTrustedManifestBindingSHA256                string "json:\"selection_trusted_manifest_binding_sha256\""
	AdaptiveManifestBindingSHA256                        string "json:\"adaptive_manifest_binding_sha256\""
	FileSelectionEvidenceTrustBindingSHA256              string "json:\"file_selection_evidence_trust_binding_sha256\""
	LinkResolutionTrustBindingSHA256                     string "json:\"link_resolution_trust_binding_sha256\""
	DownloadPlanDocumentSHA256                           string "json:\"download_plan_document_sha256\""
	DownloadPlanSHA256                                   string "json:\"download_plan_sha256\""
	ManifestEvaluationUnix                               int64  "json:\"manifest_evaluation_unix\""
	LinkResolutionEvaluationUnix                         int64  "json:\"link_resolution_evaluation_unix\""
	DevelopmentOnly                                      bool   "json:\"development_only\""
	PlanningOnly                                         bool   "json:\"planning_only\""
	ReadOnly                                             bool   "json:\"read_only\""
	Blocked                                              bool   "json:\"blocked\""
	BlockReason                                          string "json:\"block_reason\""
	ExternalMasterRequirementsAuthorized                 bool   "json:\"external_master_requirements_authorized\""
	ExternalMasterDispositionDocumentIngestionAuthorized bool   "json:\"external_master_disposition_document_ingestion_authorized\""
	ExternalMasterRequirementBuildAuthorized             bool   "json:\"external_master_requirement_build_authorized\""
	ExternalMasterRequirementsDocumentEmissionAuthorized bool   "json:\"external_master_requirements_document_emission_authorized\""
	ExactDispositionCoverageRevalidationAuthorized       bool   "json:\"exact_disposition_coverage_revalidation_authorized\""
	ExternalMasterResolutionAuthorized                   bool   "json:\"external_master_resolution_authorized\""
	ExternalMasterReviewAuthorized                       bool   "json:\"external_master_review_authorized\""
	PluginDependencySurfaceDocumentIngestionAuthorized   bool   "json:\"plugin_dependency_surface_document_ingestion_authorized\""
	ExternalMasterReviewDocumentIngestionAuthorized      bool   "json:\"external_master_review_document_ingestion_authorized\""
	ExternalMasterReviewDecisionValidationAuthorized     bool   "json:\"external_master_review_decision_validation_authorized\""
	ExactExternalMasterCoverageReviewAuthorized          bool   "json:\"exact_external_master_coverage_review_authorized\""
	ExternalMasterDispositionBuildAuthorized             bool   "json:\"external_master_disposition_build_authorized\""
	ExternalMasterDispositionDocumentEmissionAuthorized  bool   "json:\"external_master_disposition_document_emission_authorized\""
	PluginDependencySurfaceAuditAuthorized               bool   "json:\"plugin_dependency_surface_audit_authorized\""
	PluginDependencySurfaceDocumentEmissionAuthorized    bool   "json:\"plugin_dependency_surface_document_emission_authorized\""
	MaterializedRuntimeSurfaceAuditAuthorized            bool   "json:\"materialized_runtime_surface_audit_authorized\""
	MaterializationVerificationAuthorized                bool   "json:\"materialization_verification_authorized\""
	MaterializationExecutionAuthorized                   bool   "json:\"materialization_execution_authorized\""
	DestinationAdmissionAuthorized                       bool   "json:\"destination_admission_authorized\""
	MaterializationPlanAuthorized                        bool   "json:\"materialization_plan_authorized\""
	SourceFilesystemReadsAuthorized                      bool   "json:\"source_filesystem_reads_authorized\""
	DestinationFilesystemReadsAuthorized                 bool   "json:\"destination_filesystem_reads_authorized\""
	FilesystemReadsAuthorized                            bool   "json:\"filesystem_reads_authorized\""
	FilesystemWritesAuthorized                           bool   "json:\"filesystem_writes_authorized\""
	ProviderCallsAuthorized                              bool   "json:\"provider_calls_authorized\""
	DownloadAuthorized                                   bool   "json:\"download_authorized\""
	ExecutionAuthorized                                  bool   "json:\"execution_authorized\""
	RuntimeActionAuthorized                              bool   "json:\"runtime_action_authorized\""
	RuntimeCaptureAuthorized                             bool   "json:\"runtime_capture_authorized\""
	RuntimeInputAuthorized                               bool   "json:\"runtime_input_authorized\""
	RuntimeLaunchAuthorized                              bool   "json:\"runtime_launch_authorized\""
	RuntimeOperationalExecutionAuthorized                bool   "json:\"runtime_operational_execution_authorized\""
	GameOrMO2AccessAuthorized                            bool   "json:\"game_or_mo2_access_authorized\""
	GameOrMO2ExecutionAuthorized                         bool   "json:\"game_or_mo2_execution_authorized\""
	SKSELaunchAuthorized                                 bool   "json:\"skse_launch_authorized\""
	FilesystemMutationAuthorized                         bool   "json:\"filesystem_mutation_authorized\""
	ConfigOrDriverWriteAuthorized                        bool   "json:\"config_or_driver_write_authorized\""
	SaveOrCosaveWriteAuthorized                          bool   "json:\"save_or_cosave_write_authorized\""
	InstallationAuthorized                               bool   "json:\"installation_authorized\""
	ModActivationAuthorized                              bool   "json:\"mod_activation_authorized\""
	AutomaticModDeletionAuthorized                       bool   "json:\"automatic_mod_deletion_authorized\""
	LOOTApplyAuthorized                                  bool   "json:\"loot_apply_authorized\""
	LoadOrderApplyAuthorized                             bool   "json:\"load_order_apply_authorized\""
	FormalProfileWriteAuthorized                         bool   "json:\"formal_profile_write_authorized\""
	CapacityConsumptionAuthorized                        bool   "json:\"capacity_consumption_authorized\""
	ProcessTerminationAuthorized                         bool   "json:\"process_termination_authorized\""
	ShaderOrPostprocessInjectionAuthorized               bool   "json:\"shader_or_postprocess_injection_authorized\""
	CloudAutomaticInvocationAuthorized                   bool   "json:\"cloud_automatic_invocation_authorized\""
	Event182Authorized                                   bool   "json:\"event182_authorized\""
	ProductionMergeAuthorized                            bool   "json:\"production_merge_authorized\""
	PublicReleaseAuthorized                              bool   "json:\"public_release_authorized\""
	SourcePromotionAuthorized                            bool   "json:\"source_promotion_authorized\""
	BindingSHA256                                        string "json:\"binding_sha256\""
}

func BuildSelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade(inputs SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeInputs) (SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade, error) {
	if err := validateSelectionTrustedExternalMasterReviewBlockadePrerequisite(inputs.ExternalMasterReviewBlockade); err != nil {
		return SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade{}, fmt.Errorf("selection-trusted external-master-review blockade prerequisite: %w", err)
	}
	upstream := inputs.ExternalMasterReviewBlockade
	result := SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade{
		SchemaVersion: SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeSchemaVersion,
		ExternalMasterReviewBlockadeBindingSHA256:            upstream.BindingSHA256,
		PluginDependencySurfaceBlockadeBindingSHA256:         upstream.PluginDependencySurfaceBlockadeBindingSHA256,
		MaterializedRuntimeSurfaceAuditBlockadeBindingSHA256: upstream.MaterializedRuntimeSurfaceAuditBlockadeBindingSHA256,
		SelectionTrustedPlanBindingSHA256:                    upstream.SelectionTrustedPlanBindingSHA256,
		AdaptiveTrustedPlanBindingSHA256:                     upstream.AdaptiveTrustedPlanBindingSHA256,
		SelectionTrustedManifestBindingSHA256:                upstream.SelectionTrustedManifestBindingSHA256,
		AdaptiveManifestBindingSHA256:                        upstream.AdaptiveManifestBindingSHA256,
		FileSelectionEvidenceTrustBindingSHA256:              upstream.FileSelectionEvidenceTrustBindingSHA256,
		LinkResolutionTrustBindingSHA256:                     upstream.LinkResolutionTrustBindingSHA256,
		DownloadPlanDocumentSHA256:                           upstream.DownloadPlanDocumentSHA256,
		DownloadPlanSHA256:                                   upstream.DownloadPlanSHA256,
		ManifestEvaluationUnix:                               upstream.ManifestEvaluationUnix,
		LinkResolutionEvaluationUnix:                         upstream.LinkResolutionEvaluationUnix,
		DevelopmentOnly:                                      true,
		PlanningOnly:                                         true,
		ReadOnly:                                             true,
		Blocked:                                              true,
		BlockReason:                                          SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeReason,
	}
	result.BindingSHA256 = selectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeIdentity(result)
	return result, nil
}

func ValidateSelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade(result SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade, inputs SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeInputs) error {
	expected, err := BuildSelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade(inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) ||
		result.SchemaVersion != SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeSchemaVersion ||
		result.BindingSHA256 == "" ||
		result.BindingSHA256 != selectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeReason ||
		selectionTrustedExternalMasterReviewExternalMasterRequirementsAuthorityOpen(result) {
		return fmt.Errorf("selection-trusted external-master-review external-master-requirements blockade identity or authority drifted")
	}
	return nil
}

func validateSelectionTrustedExternalMasterReviewBlockadePrerequisite(result externalmasterreview.SelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockade) error {
	if result.SchemaVersion != externalmasterreview.SelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockadeSchemaVersion ||
		result.BindingSHA256 == "" ||
		result.BindingSHA256 != externalMasterReviewBlockadeIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != externalmasterreview.SelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockadeReason ||
		result.ManifestEvaluationUnix <= 0 || result.LinkResolutionEvaluationUnix <= 0 {
		return fmt.Errorf("external-master-review blockade identity drifted")
	}
	value := reflect.ValueOf(result)
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		field := value.Field(index)
		name := typeOf.Field(index).Name
		switch field.Kind() {
		case reflect.String:
			if strings.HasSuffix(name, "SHA256") && !selectionTrustedExternalMasterReviewExternalMasterRequirementsValidUpperHex64(field.String()) {
				return fmt.Errorf("external-master-review blockade hash drifted: %s", name)
			}
		case reflect.Bool:
			want := name == "DevelopmentOnly" || name == "PlanningOnly" || name == "ReadOnly" || name == "Blocked"
			if field.Bool() != want {
				return fmt.Errorf("external-master-review blockade authority drifted: %s", name)
			}
		}
	}
	return nil
}

func selectionTrustedExternalMasterReviewExternalMasterRequirementsAuthorityOpen(result SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade) bool {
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

func externalMasterReviewBlockadeIdentity(result externalmasterreview.SelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func selectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeIdentity(result SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func selectionTrustedExternalMasterReviewExternalMasterRequirementsValidUpperHex64(value string) bool {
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
