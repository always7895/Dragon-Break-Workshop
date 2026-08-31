package transitivemasterrequirements

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"strings"

	"skyrimmodops/supervisor/internal/transitivemasterreview"
)

const SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeSchemaVersion = "modops.post-event181-transitive-master-requirements-selection-trusted-transitive-master-review-blockade.v1"

const SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeReason = "NO_EXPLICIT_FRESH_TRANSITIVE_MASTER_REQUIREMENTS_OR_TRANSITIVE_MASTER_DISPOSITION_DOCUMENT_INGESTION_OR_REQUIREMENT_PARTITION_OR_EXACT_DISPOSITION_COVERAGE_REVALIDATION_OR_REQUIREMENT_LIMIT_VALIDATION_OR_ADMISSIBILITY_CALCULATION_OR_REQUIREMENTS_BUILD_OR_EMISSION_AUTHORITY"

type SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeInputs struct {
	TransitiveMasterReviewBlockade transitivemasterreview.SelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockade
}

type SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade struct {
	SchemaVersion                                                  string `json:"schema_version"`
	TransitiveMasterReviewBlockadeBindingSHA256                    string `json:"transitive_master_review_blockade_binding_sha256"`
	ExternalMasterDependencyFrontierBlockadeBindingSHA256          string `json:"external_master_dependency_frontier_blockade_binding_sha256"`
	ExternalMasterSourceVerificationBlockadeBindingSHA256          string `json:"external_master_source_verification_blockade_binding_sha256"`
	ExternalMasterSourceBindingBlockadeBindingSHA256               string `json:"external_master_source_binding_blockade_binding_sha256"`
	ExternalMasterRequirementsBlockadeBindingSHA256                string `json:"external_master_requirements_blockade_binding_sha256"`
	ExternalMasterReviewBlockadeBindingSHA256                      string `json:"external_master_review_blockade_binding_sha256"`
	PluginDependencySurfaceBlockadeBindingSHA256                   string `json:"plugin_dependency_surface_blockade_binding_sha256"`
	MaterializedRuntimeSurfaceAuditBlockadeBindingSHA256           string `json:"materialized_runtime_surface_audit_blockade_binding_sha256"`
	SelectionTrustedPlanBindingSHA256                              string `json:"selection_trusted_plan_binding_sha256"`
	AdaptiveTrustedPlanBindingSHA256                               string `json:"adaptive_trusted_plan_binding_sha256"`
	SelectionTrustedManifestBindingSHA256                          string `json:"selection_trusted_manifest_binding_sha256"`
	AdaptiveManifestBindingSHA256                                  string `json:"adaptive_manifest_binding_sha256"`
	FileSelectionEvidenceTrustBindingSHA256                        string `json:"file_selection_evidence_trust_binding_sha256"`
	LinkResolutionTrustBindingSHA256                               string `json:"link_resolution_trust_binding_sha256"`
	DownloadPlanDocumentSHA256                                     string `json:"download_plan_document_sha256"`
	DownloadPlanSHA256                                             string `json:"download_plan_sha256"`
	ManifestEvaluationUnix                                         int64  `json:"manifest_evaluation_unix"`
	LinkResolutionEvaluationUnix                                   int64  `json:"link_resolution_evaluation_unix"`
	DevelopmentOnly                                                bool   `json:"development_only"`
	PlanningOnly                                                   bool   `json:"planning_only"`
	ReadOnly                                                       bool   `json:"read_only"`
	Blocked                                                        bool   `json:"blocked"`
	BlockReason                                                    string `json:"block_reason"`
	TransitiveMasterRequirementsAuthorized                         bool   `json:"transitive_master_requirements_authorized"`
	TransitiveMasterDispositionDocumentIngestionAuthorized         bool   `json:"transitive_master_disposition_document_ingestion_authorized"`
	TransitiveMasterRequirementPartitionAuthorized                 bool   `json:"transitive_master_requirement_partition_authorized"`
	ExactTransitiveMasterDispositionCoverageRevalidationAuthorized bool   `json:"exact_transitive_master_disposition_coverage_revalidation_authorized"`
	TransitiveMasterRequirementLimitValidationAuthorized           bool   `json:"transitive_master_requirement_limit_validation_authorized"`
	DependencySetAdmissibilityCalculationAuthorized                bool   `json:"dependency_set_admissibility_calculation_authorized"`
	TransitiveMasterRequirementsBuildAuthorized                    bool   `json:"transitive_master_requirements_build_authorized"`
	TransitiveMasterRequirementsDocumentEmissionAuthorized         bool   `json:"transitive_master_requirements_document_emission_authorized"`
	ExternalMasterResolutionAuthorized                             bool   `json:"external_master_resolution_authorized"`
	FilesystemReadsAuthorized                                      bool   `json:"filesystem_reads_authorized"`
	FilesystemWritesAuthorized                                     bool   `json:"filesystem_writes_authorized"`
	ProviderCallsAuthorized                                        bool   `json:"provider_calls_authorized"`
	NetworkCallsAuthorized                                         bool   `json:"network_calls_authorized"`
	GameOrMO2AccessAuthorized                                      bool   `json:"game_or_mo2_access_authorized"`
	GameOrMO2ExecutionAuthorized                                   bool   `json:"game_or_mo2_execution_authorized"`
	SKSELaunchAuthorized                                           bool   `json:"skse_launch_authorized"`
	RuntimeActionAuthorized                                        bool   `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized                                       bool   `json:"runtime_capture_authorized"`
	RuntimeInputAuthorized                                         bool   `json:"runtime_input_authorized"`
	RuntimeLaunchAuthorized                                        bool   `json:"runtime_launch_authorized"`
	RuntimeOperationalExecutionAuthorized                          bool   `json:"runtime_operational_execution_authorized"`
	FilesystemMutationAuthorized                                   bool   `json:"filesystem_mutation_authorized"`
	ConfigOrDriverWriteAuthorized                                  bool   `json:"config_or_driver_write_authorized"`
	SaveOrCosaveWriteAuthorized                                    bool   `json:"save_or_cosave_write_authorized"`
	InstallationAuthorized                                         bool   `json:"installation_authorized"`
	ModActivationAuthorized                                        bool   `json:"mod_activation_authorized"`
	AutomaticModDeletionAuthorized                                 bool   `json:"automatic_mod_deletion_authorized"`
	LOOTApplyAuthorized                                            bool   `json:"loot_apply_authorized"`
	LoadOrderApplyAuthorized                                       bool   `json:"load_order_apply_authorized"`
	FormalProfileWriteAuthorized                                   bool   `json:"formal_profile_write_authorized"`
	CapacityConsumptionAuthorized                                  bool   `json:"capacity_consumption_authorized"`
	ProcessTerminationAuthorized                                   bool   `json:"process_termination_authorized"`
	ShaderOrPostprocessInjectionAuthorized                         bool   `json:"shader_or_postprocess_injection_authorized"`
	CloudAutomaticInvocationAuthorized                             bool   `json:"cloud_automatic_invocation_authorized"`
	Event182Authorized                                             bool   `json:"event182_authorized"`
	ProductionMergeAuthorized                                      bool   `json:"production_merge_authorized"`
	PublicReleaseAuthorized                                        bool   `json:"public_release_authorized"`
	SourcePromotionAuthorized                                      bool   `json:"source_promotion_authorized"`
	BindingSHA256                                                  string `json:"binding_sha256"`
}

func BuildSelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade(inputs SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeInputs) (SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade, error) {
	if err := validateSelectionTrustedTransitiveMasterReviewBlockadePrerequisite(inputs.TransitiveMasterReviewBlockade); err != nil {
		return SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade{}, fmt.Errorf("selection-trusted transitive-master-review blockade prerequisite: %w", err)
	}
	upstream := inputs.TransitiveMasterReviewBlockade
	result := SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade{
		SchemaVersion: SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeSchemaVersion,
		TransitiveMasterReviewBlockadeBindingSHA256:           upstream.BindingSHA256,
		ExternalMasterDependencyFrontierBlockadeBindingSHA256: upstream.ExternalMasterDependencyFrontierBlockadeBindingSHA256,
		ExternalMasterSourceVerificationBlockadeBindingSHA256: upstream.ExternalMasterSourceVerificationBlockadeBindingSHA256,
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
		BlockReason:                                           SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeReason,
	}
	result.BindingSHA256 = selectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeIdentity(result)
	return result, nil
}

func ValidateSelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade(result SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade, inputs SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeInputs) error {
	expected, err := BuildSelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade(inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) ||
		result.SchemaVersion != SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeSchemaVersion ||
		result.BindingSHA256 == "" ||
		result.BindingSHA256 != selectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeReason ||
		selectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsAuthorityOpen(result) {
		return fmt.Errorf("selection-trusted transitive-master-review transitive-master-requirements blockade identity or authority drifted")
	}
	return nil
}

func validateSelectionTrustedTransitiveMasterReviewBlockadePrerequisite(result transitivemasterreview.SelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockade) error {
	if result.SchemaVersion != transitivemasterreview.SelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockadeSchemaVersion ||
		result.BindingSHA256 == "" ||
		result.BindingSHA256 != transitiveMasterRequirementsTransitiveMasterReviewPrerequisiteIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != transitivemasterreview.SelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockadeReason ||
		result.ManifestEvaluationUnix <= 0 || result.LinkResolutionEvaluationUnix <= 0 {
		return fmt.Errorf("transitive-master-review blockade identity drifted")
	}
	value := reflect.ValueOf(result)
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		field := value.Field(index)
		name := typeOf.Field(index).Name
		switch field.Kind() {
		case reflect.String:
			if strings.HasSuffix(name, "SHA256") && !selectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsValidUpperHex64(field.String()) {
				return fmt.Errorf("transitive-master-review blockade hash drifted: %s", name)
			}
		case reflect.Bool:
			want := name == "DevelopmentOnly" || name == "PlanningOnly" || name == "ReadOnly" || name == "Blocked"
			if field.Bool() != want {
				return fmt.Errorf("transitive-master-review blockade authority drifted: %s", name)
			}
		}
	}
	return nil
}

func selectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsAuthorityOpen(result SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade) bool {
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

func transitiveMasterRequirementsTransitiveMasterReviewPrerequisiteIdentity(result transitivemasterreview.SelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func selectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeIdentity(result SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func selectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsValidUpperHex64(value string) bool {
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
