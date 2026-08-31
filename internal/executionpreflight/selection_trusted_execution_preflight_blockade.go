package executionpreflight

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"strings"

	"skyrimmodops/supervisor/internal/destinationadmission"
)

const SelectionTrustedExecutionPreflightBlockadeSchemaVersion = "modops.post-event181-execution-preflight-selection-trusted-destination-admission-blockade.v1"

const SelectionTrustedExecutionPreflightBlockadeReason = "NO_EXPLICIT_FRESH_EXECUTION_PREFLIGHT_OR_DESTINATION_ADMISSION_DOCUMENT_AUTHORITY"

type SelectionTrustedExecutionPreflightBlockadeInputs struct {
	DestinationAdmissionBlockade destinationadmission.SelectionTrustedDestinationAdmissionBlockade
}

type SelectionTrustedExecutionPreflightBlockade struct {
	SchemaVersion                                   string `json:"schema_version"`
	DestinationAdmissionBlockadeBindingSHA256       string `json:"destination_admission_blockade_binding_sha256"`
	MaterializationPlanBlockadeBindingSHA256        string `json:"materialization_plan_blockade_binding_sha256"`
	LayoutPreflightBlockadeBindingSHA256            string `json:"layout_preflight_blockade_binding_sha256"`
	LayoutResolutionBlockadeBindingSHA256           string `json:"layout_resolution_blockade_binding_sha256"`
	StaticLayoutBlockadeBindingSHA256               string `json:"static_layout_blockade_binding_sha256"`
	PayloadAdmissionBlockadeBindingSHA256           string `json:"payload_admission_blockade_binding_sha256"`
	StagedContentInventoryBindingSHA256             string `json:"staged_content_inventory_blockade_binding_sha256"`
	StagingVerificationBindingSHA256                string `json:"staging_verification_blockade_binding_sha256"`
	QuarantineExtractionBindingSHA256               string `json:"quarantine_extraction_blockade_binding_sha256"`
	QuarantineVerificationBindingSHA256             string `json:"quarantine_verification_blockade_binding_sha256"`
	DownloadExecutionBlockadeBindingSHA256          string `json:"download_execution_blockade_binding_sha256"`
	SelectionTrustedPlanBindingSHA256               string `json:"selection_trusted_plan_binding_sha256"`
	AdaptiveTrustedPlanBindingSHA256                string `json:"adaptive_trusted_plan_binding_sha256"`
	SelectionTrustedManifestBindingSHA256           string `json:"selection_trusted_manifest_binding_sha256"`
	AdaptiveManifestBindingSHA256                   string `json:"adaptive_manifest_binding_sha256"`
	FileSelectionEvidenceTrustBindingSHA256         string `json:"file_selection_evidence_trust_binding_sha256"`
	AcquisitionManifestDocumentSHA256               string `json:"acquisition_manifest_document_sha256"`
	LinkResolutionTrustBindingSHA256                string `json:"link_resolution_trust_binding_sha256"`
	LinkResolutionDocumentSHA256                    string `json:"link_resolution_document_sha256"`
	DownloadPlanDocumentSHA256                      string `json:"download_plan_document_sha256"`
	DownloadPlanSHA256                              string `json:"download_plan_sha256"`
	ManifestEvaluationUnix                          int64  `json:"manifest_evaluation_unix"`
	LinkResolutionEvaluationUnix                    int64  `json:"link_resolution_evaluation_unix"`
	DevelopmentOnly                                 bool   `json:"development_only"`
	PlanningOnly                                    bool   `json:"planning_only"`
	ReadOnly                                        bool   `json:"read_only"`
	Blocked                                         bool   `json:"blocked"`
	BlockReason                                     string `json:"block_reason"`
	ExecutionPreflightAuthorized                    bool   `json:"execution_preflight_authorized"`
	MaterializationPlanDocumentIngestionAuthorized  bool   `json:"materialization_plan_document_ingestion_authorized"`
	DestinationAdmissionDocumentIngestionAuthorized bool   `json:"destination_admission_document_ingestion_authorized"`
	DestinationAdmissionRevalidationAuthorized      bool   `json:"destination_admission_revalidation_authorized"`
	StagingRootTraversalAuthorized                  bool   `json:"staging_root_traversal_authorized"`
	SelectedSourceIdentityReadAuthorized            bool   `json:"selected_source_identity_read_authorized"`
	StagedFileHashingAuthorized                     bool   `json:"staged_file_hashing_authorized"`
	DestinationReadmissionAuthorized                bool   `json:"destination_readmission_authorized"`
	DestinationRootInspectionAuthorized             bool   `json:"destination_root_inspection_authorized"`
	ExecutionPreflightDocumentEmissionAuthorized    bool   `json:"execution_preflight_document_emission_authorized"`
	DestinationAdmissionAuthorized                  bool   `json:"destination_admission_authorized"`
	MaterializationPlanAuthorized                   bool   `json:"materialization_plan_authorized"`
	SourceFilesystemReadsAuthorized                 bool   `json:"source_filesystem_reads_authorized"`
	DestinationFilesystemReadsAuthorized            bool   `json:"destination_filesystem_reads_authorized"`
	FilesystemReadsAuthorized                       bool   `json:"filesystem_reads_authorized"`
	FilesystemWritesAuthorized                      bool   `json:"filesystem_writes_authorized"`
	ProviderCallsAuthorized                         bool   `json:"provider_calls_authorized"`
	DownloadAuthorized                              bool   `json:"download_authorized"`
	ExecutionAuthorized                             bool   `json:"execution_authorized"`
	RuntimeActionAuthorized                         bool   `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized                        bool   `json:"runtime_capture_authorized"`
	RuntimeInputAuthorized                          bool   `json:"runtime_input_authorized"`
	RuntimeLaunchAuthorized                         bool   `json:"runtime_launch_authorized"`
	RuntimeOperationalExecutionAuthorized           bool   `json:"runtime_operational_execution_authorized"`
	GameOrMO2AccessAuthorized                       bool   `json:"game_or_mo2_access_authorized"`
	GameOrMO2ExecutionAuthorized                    bool   `json:"game_or_mo2_execution_authorized"`
	SKSELaunchAuthorized                            bool   `json:"skse_launch_authorized"`
	FilesystemMutationAuthorized                    bool   `json:"filesystem_mutation_authorized"`
	ConfigOrDriverWriteAuthorized                   bool   `json:"config_or_driver_write_authorized"`
	SaveOrCosaveWriteAuthorized                     bool   `json:"save_or_cosave_write_authorized"`
	InstallationAuthorized                          bool   `json:"installation_authorized"`
	ModActivationAuthorized                         bool   `json:"mod_activation_authorized"`
	AutomaticModDeletionAuthorized                  bool   `json:"automatic_mod_deletion_authorized"`
	LOOTApplyAuthorized                             bool   `json:"loot_apply_authorized"`
	LoadOrderApplyAuthorized                        bool   `json:"load_order_apply_authorized"`
	FormalProfileWriteAuthorized                    bool   `json:"formal_profile_write_authorized"`
	CapacityConsumptionAuthorized                   bool   `json:"capacity_consumption_authorized"`
	ProcessTerminationAuthorized                    bool   `json:"process_termination_authorized"`
	ShaderOrPostprocessInjectionAuthorized          bool   `json:"shader_or_postprocess_injection_authorized"`
	CloudAutomaticInvocationAuthorized              bool   `json:"cloud_automatic_invocation_authorized"`
	Event182Authorized                              bool   `json:"event182_authorized"`
	ProductionMergeAuthorized                       bool   `json:"production_merge_authorized"`
	PublicReleaseAuthorized                         bool   `json:"public_release_authorized"`
	SourcePromotionAuthorized                       bool   `json:"source_promotion_authorized"`
	BindingSHA256                                   string `json:"binding_sha256"`
}

func BuildSelectionTrustedExecutionPreflightBlockade(inputs SelectionTrustedExecutionPreflightBlockadeInputs) (SelectionTrustedExecutionPreflightBlockade, error) {
	if err := validateSelectionTrustedDestinationAdmissionBlockadePrerequisite(inputs.DestinationAdmissionBlockade); err != nil {
		return SelectionTrustedExecutionPreflightBlockade{}, fmt.Errorf("selection-trusted destination admission blockade prerequisite: %w", err)
	}
	upstream := inputs.DestinationAdmissionBlockade
	result := SelectionTrustedExecutionPreflightBlockade{
		SchemaVersion: SelectionTrustedExecutionPreflightBlockadeSchemaVersion,
		DestinationAdmissionBlockadeBindingSHA256: upstream.BindingSHA256,
		MaterializationPlanBlockadeBindingSHA256:  upstream.MaterializationPlanBlockadeBindingSHA256,
		LayoutPreflightBlockadeBindingSHA256:      upstream.LayoutPreflightBlockadeBindingSHA256,
		LayoutResolutionBlockadeBindingSHA256:     upstream.LayoutResolutionBlockadeBindingSHA256,
		StaticLayoutBlockadeBindingSHA256:         upstream.StaticLayoutBlockadeBindingSHA256,
		PayloadAdmissionBlockadeBindingSHA256:     upstream.PayloadAdmissionBlockadeBindingSHA256,
		StagedContentInventoryBindingSHA256:       upstream.StagedContentInventoryBindingSHA256,
		StagingVerificationBindingSHA256:          upstream.StagingVerificationBindingSHA256,
		QuarantineExtractionBindingSHA256:         upstream.QuarantineExtractionBindingSHA256,
		QuarantineVerificationBindingSHA256:       upstream.QuarantineVerificationBindingSHA256,
		DownloadExecutionBlockadeBindingSHA256:    upstream.DownloadExecutionBlockadeBindingSHA256,
		SelectionTrustedPlanBindingSHA256:         upstream.SelectionTrustedPlanBindingSHA256,
		AdaptiveTrustedPlanBindingSHA256:          upstream.AdaptiveTrustedPlanBindingSHA256,
		SelectionTrustedManifestBindingSHA256:     upstream.SelectionTrustedManifestBindingSHA256,
		AdaptiveManifestBindingSHA256:             upstream.AdaptiveManifestBindingSHA256,
		FileSelectionEvidenceTrustBindingSHA256:   upstream.FileSelectionEvidenceTrustBindingSHA256,
		AcquisitionManifestDocumentSHA256:         upstream.AcquisitionManifestDocumentSHA256,
		LinkResolutionTrustBindingSHA256:          upstream.LinkResolutionTrustBindingSHA256,
		LinkResolutionDocumentSHA256:              upstream.LinkResolutionDocumentSHA256,
		DownloadPlanDocumentSHA256:                upstream.DownloadPlanDocumentSHA256,
		DownloadPlanSHA256:                        upstream.DownloadPlanSHA256,
		ManifestEvaluationUnix:                    upstream.ManifestEvaluationUnix,
		LinkResolutionEvaluationUnix:              upstream.LinkResolutionEvaluationUnix,
		DevelopmentOnly:                           true,
		PlanningOnly:                              true,
		ReadOnly:                                  true,
		Blocked:                                   true,
		BlockReason:                               SelectionTrustedExecutionPreflightBlockadeReason,
	}
	result.BindingSHA256 = selectionTrustedExecutionPreflightBlockadeIdentity(result)
	return result, nil
}

func ValidateSelectionTrustedExecutionPreflightBlockade(result SelectionTrustedExecutionPreflightBlockade, inputs SelectionTrustedExecutionPreflightBlockadeInputs) error {
	expected, err := BuildSelectionTrustedExecutionPreflightBlockade(inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) || result.SchemaVersion != SelectionTrustedExecutionPreflightBlockadeSchemaVersion ||
		result.BindingSHA256 == "" || result.BindingSHA256 != selectionTrustedExecutionPreflightBlockadeIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != SelectionTrustedExecutionPreflightBlockadeReason || selectionTrustedExecutionPreflightAuthorityOpen(result) {
		return fmt.Errorf("selection-trusted execution preflight blockade identity or authority drifted")
	}
	return nil
}

func validateSelectionTrustedDestinationAdmissionBlockadePrerequisite(result destinationadmission.SelectionTrustedDestinationAdmissionBlockade) error {
	if result.SchemaVersion != destinationadmission.SelectionTrustedDestinationAdmissionBlockadeSchemaVersion ||
		result.BindingSHA256 == "" || result.BindingSHA256 != destinationAdmissionBlockadeIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != destinationadmission.SelectionTrustedDestinationAdmissionBlockadeReason ||
		result.ManifestEvaluationUnix <= 0 || result.LinkResolutionEvaluationUnix <= 0 {
		return fmt.Errorf("destination admission blockade identity drifted")
	}
	value := reflect.ValueOf(result)
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		field := value.Field(index)
		name := typeOf.Field(index).Name
		switch field.Kind() {
		case reflect.String:
			if strings.HasSuffix(name, "SHA256") && !selectionTrustedExecutionPreflightValidUpperHex64(field.String()) {
				return fmt.Errorf("destination admission blockade hash drifted: %s", name)
			}
		case reflect.Bool:
			want := name == "DevelopmentOnly" || name == "PlanningOnly" || name == "ReadOnly" || name == "Blocked"
			if field.Bool() != want {
				return fmt.Errorf("destination admission blockade authority drifted: %s", name)
			}
		}
	}
	return nil
}

func selectionTrustedExecutionPreflightAuthorityOpen(result SelectionTrustedExecutionPreflightBlockade) bool {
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

func destinationAdmissionBlockadeIdentity(result destinationadmission.SelectionTrustedDestinationAdmissionBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func selectionTrustedExecutionPreflightBlockadeIdentity(result SelectionTrustedExecutionPreflightBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func selectionTrustedExecutionPreflightValidUpperHex64(value string) bool {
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
