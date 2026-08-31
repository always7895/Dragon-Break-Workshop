package externalmasterdependencyfrontier

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"strings"

	"skyrimmodops/supervisor/internal/externalmastersourceverify"
)

const SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeSchemaVersion = "modops.post-event181-external-master-dependency-frontier-selection-trusted-external-master-source-verification-blockade.v1"

const SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeReason = "NO_EXPLICIT_FRESH_EXTERNAL_MASTER_DEPENDENCY_FRONTIER_OR_VERIFICATION_DOCUMENT_INGESTION_OR_STAGING_ROOT_ACCESS_OR_FILESYSTEM_READ_OR_PATH_SYMLINK_INSPECTION_OR_PLUGIN_BYTE_HASHING_OR_TES4_HEADER_PARSING_OR_MASTER_REFERENCE_INVENTORY_OR_DEPENDENCY_GRAPH_CONSTRUCTION_OR_TRANSITIVE_FRONTIER_EMISSION_AUTHORITY"

type SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeInputs struct {
	ExternalMasterSourceVerificationBlockade externalmastersourceverify.SelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockade
}

type SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade struct {
	SchemaVersion                                               string "json:\"schema_version\""
	ExternalMasterSourceVerificationBlockadeBindingSHA256       string "json:\"external_master_source_verification_blockade_binding_sha256\""
	ExternalMasterSourceBindingBlockadeBindingSHA256            string "json:\"external_master_source_binding_blockade_binding_sha256\""
	ExternalMasterRequirementsBlockadeBindingSHA256             string "json:\"external_master_requirements_blockade_binding_sha256\""
	ExternalMasterReviewBlockadeBindingSHA256                   string "json:\"external_master_review_blockade_binding_sha256\""
	PluginDependencySurfaceBlockadeBindingSHA256                string "json:\"plugin_dependency_surface_blockade_binding_sha256\""
	MaterializedRuntimeSurfaceAuditBlockadeBindingSHA256        string "json:\"materialized_runtime_surface_audit_blockade_binding_sha256\""
	SelectionTrustedPlanBindingSHA256                           string "json:\"selection_trusted_plan_binding_sha256\""
	AdaptiveTrustedPlanBindingSHA256                            string "json:\"adaptive_trusted_plan_binding_sha256\""
	SelectionTrustedManifestBindingSHA256                       string "json:\"selection_trusted_manifest_binding_sha256\""
	AdaptiveManifestBindingSHA256                               string "json:\"adaptive_manifest_binding_sha256\""
	FileSelectionEvidenceTrustBindingSHA256                     string "json:\"file_selection_evidence_trust_binding_sha256\""
	LinkResolutionTrustBindingSHA256                            string "json:\"link_resolution_trust_binding_sha256\""
	DownloadPlanDocumentSHA256                                  string "json:\"download_plan_document_sha256\""
	DownloadPlanSHA256                                          string "json:\"download_plan_sha256\""
	ManifestEvaluationUnix                                      int64  "json:\"manifest_evaluation_unix\""
	LinkResolutionEvaluationUnix                                int64  "json:\"link_resolution_evaluation_unix\""
	DevelopmentOnly                                             bool   "json:\"development_only\""
	PlanningOnly                                                bool   "json:\"planning_only\""
	ReadOnly                                                    bool   "json:\"read_only\""
	Blocked                                                     bool   "json:\"blocked\""
	BlockReason                                                 string "json:\"block_reason\""
	ExternalMasterRequirementsAuthorized                        bool   "json:\"external_master_requirements_authorized\""
	ExternalMasterDispositionDocumentIngestionAuthorized        bool   "json:\"external_master_disposition_document_ingestion_authorized\""
	ExternalMasterRequirementBuildAuthorized                    bool   "json:\"external_master_requirement_build_authorized\""
	ExternalMasterRequirementsDocumentEmissionAuthorized        bool   "json:\"external_master_requirements_document_emission_authorized\""
	ExactDispositionCoverageRevalidationAuthorized              bool   "json:\"exact_disposition_coverage_revalidation_authorized\""
	ExternalMasterResolutionAuthorized                          bool   "json:\"external_master_resolution_authorized\""
	ExternalMasterReviewAuthorized                              bool   "json:\"external_master_review_authorized\""
	PluginDependencySurfaceDocumentIngestionAuthorized          bool   "json:\"plugin_dependency_surface_document_ingestion_authorized\""
	ExternalMasterReviewDocumentIngestionAuthorized             bool   "json:\"external_master_review_document_ingestion_authorized\""
	ExternalMasterReviewDecisionValidationAuthorized            bool   "json:\"external_master_review_decision_validation_authorized\""
	ExactExternalMasterCoverageReviewAuthorized                 bool   "json:\"exact_external_master_coverage_review_authorized\""
	ExternalMasterRequirementsDocumentIngestionAuthorized       bool   "json:\"external_master_requirements_document_ingestion_authorized\""
	ExternalMasterSourceReviewDocumentIngestionAuthorized       bool   "json:\"external_master_source_review_document_ingestion_authorized\""
	ExternalMasterSourceReviewDecisionValidationAuthorized      bool   "json:\"external_master_source_review_decision_validation_authorized\""
	ExternalMasterSourceBindingAuthorized                       bool   "json:\"external_master_source_binding_authorized\""
	ExternalMasterSourceBindingBuildAuthorized                  bool   "json:\"external_master_source_binding_build_authorized\""
	ExternalMasterSourceBindingDocumentEmissionAuthorized       bool   "json:\"external_master_source_binding_document_emission_authorized\""
	StagedSourceIdentityClaimAuthorized                         bool   "json:\"staged_source_identity_claim_authorized\""
	StagedSourceBytesVerificationAuthorized                     bool   "json:\"staged_source_bytes_verification_authorized\""
	ExternalMasterSourceBindingDocumentIngestionAuthorized      bool   "json:\"external_master_source_binding_document_ingestion_authorized\""
	ExternalMasterSourceVerificationAuthorized                  bool   "json:\"external_master_source_verification_authorized\""
	StagingRootAccessAuthorized                                 bool   "json:\"staging_root_access_authorized\""
	StagingRootPathResolutionAuthorized                         bool   "json:\"staging_root_path_resolution_authorized\""
	SourcePathAndSymlinkInspectionAuthorized                    bool   "json:\"source_path_and_symlink_inspection_authorized\""
	VerifiedSourceIdentityClaimAuthorized                       bool   "json:\"verified_source_identity_claim_authorized\""
	ExternalMasterSourceVerificationDocumentEmissionAuthorized  bool   "json:\"external_master_source_verification_document_emission_authorized\""
	ExternalMasterSourceVerificationDocumentIngestionAuthorized bool   "json:\"external_master_source_verification_document_ingestion_authorized\""
	ExternalMasterDependencyFrontierAuthorized                  bool   "json:\"external_master_dependency_frontier_authorized\""
	StagedSourceFileIdentityRecheckAuthorized                   bool   "json:\"staged_source_file_identity_recheck_authorized\""
	ExternalMasterPluginByteHashingAuthorized                   bool   "json:\"external_master_plugin_byte_hashing_authorized\""
	TES4HeaderParsingAuthorized                                 bool   "json:\"tes4_header_parsing_authorized\""
	MasterReferenceInventoryAuthorized                          bool   "json:\"master_reference_inventory_authorized\""
	DependencyGraphConstructionAuthorized                       bool   "json:\"dependency_graph_construction_authorized\""
	DependencyCycleValidationAuthorized                         bool   "json:\"dependency_cycle_validation_authorized\""
	TransitiveFrontierDocumentEmissionAuthorized                bool   "json:\"transitive_frontier_document_emission_authorized\""
	ExternalMasterDispositionBuildAuthorized                    bool   "json:\"external_master_disposition_build_authorized\""
	ExternalMasterDispositionDocumentEmissionAuthorized         bool   "json:\"external_master_disposition_document_emission_authorized\""
	PluginDependencySurfaceAuditAuthorized                      bool   "json:\"plugin_dependency_surface_audit_authorized\""
	PluginDependencySurfaceDocumentEmissionAuthorized           bool   "json:\"plugin_dependency_surface_document_emission_authorized\""
	MaterializedRuntimeSurfaceAuditAuthorized                   bool   "json:\"materialized_runtime_surface_audit_authorized\""
	MaterializationVerificationAuthorized                       bool   "json:\"materialization_verification_authorized\""
	MaterializationExecutionAuthorized                          bool   "json:\"materialization_execution_authorized\""
	DestinationAdmissionAuthorized                              bool   "json:\"destination_admission_authorized\""
	MaterializationPlanAuthorized                               bool   "json:\"materialization_plan_authorized\""
	SourceFilesystemReadsAuthorized                             bool   "json:\"source_filesystem_reads_authorized\""
	DestinationFilesystemReadsAuthorized                        bool   "json:\"destination_filesystem_reads_authorized\""
	FilesystemReadsAuthorized                                   bool   "json:\"filesystem_reads_authorized\""
	FilesystemWritesAuthorized                                  bool   "json:\"filesystem_writes_authorized\""
	ProviderCallsAuthorized                                     bool   "json:\"provider_calls_authorized\""
	DownloadAuthorized                                          bool   "json:\"download_authorized\""
	ExecutionAuthorized                                         bool   "json:\"execution_authorized\""
	RuntimeActionAuthorized                                     bool   "json:\"runtime_action_authorized\""
	RuntimeCaptureAuthorized                                    bool   "json:\"runtime_capture_authorized\""
	RuntimeInputAuthorized                                      bool   "json:\"runtime_input_authorized\""
	RuntimeLaunchAuthorized                                     bool   "json:\"runtime_launch_authorized\""
	RuntimeOperationalExecutionAuthorized                       bool   "json:\"runtime_operational_execution_authorized\""
	GameOrMO2AccessAuthorized                                   bool   "json:\"game_or_mo2_access_authorized\""
	GameOrMO2ExecutionAuthorized                                bool   "json:\"game_or_mo2_execution_authorized\""
	SKSELaunchAuthorized                                        bool   "json:\"skse_launch_authorized\""
	FilesystemMutationAuthorized                                bool   "json:\"filesystem_mutation_authorized\""
	ConfigOrDriverWriteAuthorized                               bool   "json:\"config_or_driver_write_authorized\""
	SaveOrCosaveWriteAuthorized                                 bool   "json:\"save_or_cosave_write_authorized\""
	InstallationAuthorized                                      bool   "json:\"installation_authorized\""
	ModActivationAuthorized                                     bool   "json:\"mod_activation_authorized\""
	AutomaticModDeletionAuthorized                              bool   "json:\"automatic_mod_deletion_authorized\""
	LOOTApplyAuthorized                                         bool   "json:\"loot_apply_authorized\""
	LoadOrderApplyAuthorized                                    bool   "json:\"load_order_apply_authorized\""
	FormalProfileWriteAuthorized                                bool   "json:\"formal_profile_write_authorized\""
	CapacityConsumptionAuthorized                               bool   "json:\"capacity_consumption_authorized\""
	ProcessTerminationAuthorized                                bool   "json:\"process_termination_authorized\""
	ShaderOrPostprocessInjectionAuthorized                      bool   "json:\"shader_or_postprocess_injection_authorized\""
	CloudAutomaticInvocationAuthorized                          bool   "json:\"cloud_automatic_invocation_authorized\""
	Event182Authorized                                          bool   "json:\"event182_authorized\""
	ProductionMergeAuthorized                                   bool   "json:\"production_merge_authorized\""
	PublicReleaseAuthorized                                     bool   "json:\"public_release_authorized\""
	SourcePromotionAuthorized                                   bool   "json:\"source_promotion_authorized\""
	BindingSHA256                                               string "json:\"binding_sha256\""
}

func BuildSelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade(inputs SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeInputs) (SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade, error) {
	if err := validateSelectionTrustedExternalMasterSourceVerificationBlockadePrerequisite(inputs.ExternalMasterSourceVerificationBlockade); err != nil {
		return SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade{}, fmt.Errorf("selection-trusted external-master-source-verification blockade prerequisite: %w", err)
	}
	upstream := inputs.ExternalMasterSourceVerificationBlockade
	result := SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade{
		SchemaVersion: SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeSchemaVersion,
		ExternalMasterSourceVerificationBlockadeBindingSHA256: upstream.BindingSHA256,
		ExternalMasterSourceBindingBlockadeBindingSHA256:      upstream.ExternalMasterSourceBindingBlockadeBindingSHA256,
		ExternalMasterRequirementsBlockadeBindingSHA256:       upstream.ExternalMasterRequirementsBlockadeBindingSHA256,
		ExternalMasterReviewBlockadeBindingSHA256:             upstream.ExternalMasterReviewBlockadeBindingSHA256,
		PluginDependencySurfaceBlockadeBindingSHA256:          upstream.PluginDependencySurfaceBlockadeBindingSHA256,
		MaterializedRuntimeSurfaceAuditBlockadeBindingSHA256:  upstream.MaterializedRuntimeSurfaceAuditBlockadeBindingSHA256,
		SelectionTrustedPlanBindingSHA256:                     upstream.SelectionTrustedPlanBindingSHA256,
		AdaptiveTrustedPlanBindingSHA256:                      upstream.AdaptiveTrustedPlanBindingSHA256,
		SelectionTrustedManifestBindingSHA256:                 upstream.SelectionTrustedManifestBindingSHA256,
		AdaptiveManifestBindingSHA256:                         upstream.AdaptiveManifestBindingSHA256,
		FileSelectionEvidenceTrustBindingSHA256:               upstream.FileSelectionEvidenceTrustBindingSHA256,
		LinkResolutionTrustBindingSHA256:                      upstream.LinkResolutionTrustBindingSHA256,
		DownloadPlanDocumentSHA256:                            upstream.DownloadPlanDocumentSHA256,
		DownloadPlanSHA256:                                    upstream.DownloadPlanSHA256,
		ManifestEvaluationUnix:                                upstream.ManifestEvaluationUnix,
		LinkResolutionEvaluationUnix:                          upstream.LinkResolutionEvaluationUnix,
		DevelopmentOnly:                                       true,
		PlanningOnly:                                          true,
		ReadOnly:                                              true,
		Blocked:                                               true,
		BlockReason:                                           SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeReason,
	}
	result.BindingSHA256 = selectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeIdentity(result)
	return result, nil
}

func ValidateSelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade(result SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade, inputs SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeInputs) error {
	expected, err := BuildSelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade(inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) ||
		result.SchemaVersion != SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeSchemaVersion ||
		result.BindingSHA256 == "" ||
		result.BindingSHA256 != selectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeReason ||
		selectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierAuthorityOpen(result) {
		return fmt.Errorf("selection-trusted external-master-source-verification external-master-dependency-frontier blockade identity or authority drifted")
	}
	return nil
}

func validateSelectionTrustedExternalMasterSourceVerificationBlockadePrerequisite(result externalmastersourceverify.SelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockade) error {
	if result.SchemaVersion != externalmastersourceverify.SelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockadeSchemaVersion ||
		result.BindingSHA256 == "" ||
		result.BindingSHA256 != externalMasterSourceVerificationBlockadeIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != externalmastersourceverify.SelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockadeReason ||
		result.ManifestEvaluationUnix <= 0 || result.LinkResolutionEvaluationUnix <= 0 {
		return fmt.Errorf("external-master-source-verification blockade identity drifted")
	}
	value := reflect.ValueOf(result)
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		field := value.Field(index)
		name := typeOf.Field(index).Name
		switch field.Kind() {
		case reflect.String:
			if strings.HasSuffix(name, "SHA256") && !selectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierValidUpperHex64(field.String()) {
				return fmt.Errorf("external-master-source-verification blockade hash drifted: %s", name)
			}
		case reflect.Bool:
			want := name == "DevelopmentOnly" || name == "PlanningOnly" || name == "ReadOnly" || name == "Blocked"
			if field.Bool() != want {
				return fmt.Errorf("external-master-source-verification blockade authority drifted: %s", name)
			}
		}
	}
	return nil
}

func selectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierAuthorityOpen(result SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade) bool {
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

func externalMasterSourceVerificationBlockadeIdentity(result externalmastersourceverify.SelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func selectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeIdentity(result SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func selectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierValidUpperHex64(value string) bool {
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
