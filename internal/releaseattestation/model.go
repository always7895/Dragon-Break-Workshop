package releaseattestation

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"regexp"
	"sort"
	"strconv"
	"strings"
)

const (
	ContractSchema  = "modops.post-event181-dependency-sbom-license-artifact-attestation-blockade-contract.v1"
	InventorySchema = "modops.post-event181-dependency-sbom-license-artifact-attestation-blockade-inventory.v1"
	ReceiptSchema   = "modops.post-event181-dependency-sbom-license-artifact-attestation-blockade-validation-receipt.v1"
	Scope           = "DEVELOPMENT_ONLY_POST_EVENT181_DEPENDENCY_SBOM_LICENSE_ARTIFACT_ATTESTATION_BLOCKADE_V1"
	ReleaseBlocked  = "RELEASE_BLOCKED"
	MaxRawBytes     = 8 << 20
)

type VulnerabilityGate struct {
	Status                   string `json:"status"`
	ScannerName              string `json:"scanner_name"`
	ScannerVersion           string `json:"scanner_version"`
	ScannerBinarySHA256      string `json:"scanner_binary_sha256"`
	AdvisoryDatabaseIdentity string `json:"advisory_database_identity"`
	ScanExecuted             bool   `json:"scan_executed"`
	PassClaimed              bool   `json:"pass_claimed"`
}

type GoModulePolicy struct {
	Toolchain             string `json:"toolchain"`
	ModuleInventorySource string `json:"module_inventory_source"`
	ThirdPartyModuleCount int    `json:"third_party_module_count"`
	GoSumPresent          bool   `json:"go_sum_present"`
}

type LegacyEvidence struct {
	Path   string `json:"path"`
	SHA256 string `json:"sha256"`
	Status string `json:"status"`
}

type ArtifactBuild struct {
	ArtifactID string `json:"artifact_id"`
	Package    string `json:"package"`
	GOOS       string `json:"goos"`
	GOARCH     string `json:"goarch"`
	CGOEnabled string `json:"cgo_enabled"`
	BuildFlags string `json:"build_flags"`
	SHA256     string `json:"sha256"`
}

type ArtifactPolicy struct {
	ReproducibleBuildRequired bool            `json:"reproducible_build_required"`
	Builds                    []ArtifactBuild `json:"builds"`
	SigningPolicyStatus       string          `json:"signing_policy_status"`
	SigningPolicyReviewed     bool            `json:"signing_policy_reviewed"`
	SignatureGenerated        bool            `json:"signature_generated"`
	AttestationGenerated      bool            `json:"attestation_generated"`
	ReleaseAuthorityGranted   bool            `json:"release_authority_granted"`
}

type SafetyBoundary struct {
	AutomaticModDeletionAuthorized           bool `json:"automatic_mod_deletion_authorized"`
	CloudAutomaticInvocationAuthorized       bool `json:"cloud_automatic_invocation_authorized"`
	ConfigOrDriverWriteAuthorized            bool `json:"config_or_driver_write_authorized"`
	Event182Authorized                       bool `json:"event182_authorized"`
	FilesystemMutationAuthorized             bool `json:"filesystem_mutation_authorized"`
	FormalProfileWriteAuthorized             bool `json:"formal_profile_write_authorized"`
	GameOrMO2AccessAuthorized                bool `json:"game_or_mo2_access_authorized"`
	GameOrMO2ExecutionAuthorized             bool `json:"game_or_mo2_execution_authorized"`
	InstallationAuthorized                   bool `json:"installation_authorized"`
	LootOrLoadOrderApplyAuthorized           bool `json:"loot_or_load_order_apply_authorized"`
	ModActivationAuthorized                  bool `json:"mod_activation_authorized"`
	OperationalCapacityConsumptionAuthorized bool `json:"operational_capacity_consumption_authorized"`
	ProcessTerminationAuthorized             bool `json:"process_termination_authorized"`
	ProductionMergeAuthorized                bool `json:"production_merge_authorized"`
	PublicReleaseAuthorized                  bool `json:"public_release_authorized"`
	RuntimeActionAuthorized                  bool `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized                 bool `json:"runtime_capture_authorized"`
	RuntimeInputAuthorized                   bool `json:"runtime_input_authorized"`
	RuntimeLaunchAuthorized                  bool `json:"runtime_launch_authorized"`
	RuntimeOperationalExecutionAuthorized    bool `json:"runtime_operational_execution_authorized"`
	SaveOrCosaveWriteAuthorized              bool `json:"save_or_cosave_write_authorized"`
	ShaderOrPostprocessInjectionAuthorized   bool `json:"shader_or_postprocess_injection_authorized"`
	SKSELaunchAuthorized                     bool `json:"skse_launch_authorized"`
	SourcePromotionAuthorized                bool `json:"source_promotion_authorized"`
}

type PublicReleaseBoundary struct {
	CleanExportWithoutInheritedGitHistoryRequiredBeforeFuturePublicSnapshot bool   `json:"clean_export_without_inherited_git_history_required_before_future_public_snapshot"`
	DevelopmentCommitIdentityAllowedInPublicFacingOutput                    bool   `json:"development_commit_identity_allowed_in_public_facing_output"`
	DevelopmentRepositoryIdentityAllowedInPublicFacingOutput                bool   `json:"development_repository_identity_allowed_in_public_facing_output"`
	LocalAbsolutePathAllowedInPublicFacingOutput                            bool   `json:"local_absolute_path_allowed_in_public_facing_output"`
	PrivacyOrSecretFindingFailsClosed                                       bool   `json:"privacy_or_secret_finding_fails_closed"`
	PublicSnapshotAuthorized                                                bool   `json:"public_snapshot_authorized"`
	RequiredPrivacyCheck                                                    string `json:"required_privacy_check"`
	WorkflowJobCheckArtifactIdentityAllowedInPublicFacingOutput             bool   `json:"workflow_job_check_artifact_identity_allowed_in_public_facing_output"`
}

type Contract struct {
	SchemaVersion                              string                `json:"schema_version"`
	Scope                                      string                `json:"scope"`
	DevelopmentOnly                            bool                  `json:"development_only"`
	PlanningOnly                               bool                  `json:"planning_only"`
	ReadOnly                                   bool                  `json:"read_only"`
	ConsumesEventIdentity                      bool                  `json:"consumes_event_identity"`
	CanonicalGapRegisterIssue                  int                   `json:"canonical_gap_register_issue"`
	GapItem                                    string                `json:"gap_item"`
	Status                                     string                `json:"status"`
	ReleaseQualificationBlocked                bool                  `json:"release_qualification_blocked"`
	UnknownOrIncompatibleComponentsFailClosed  bool                  `json:"unknown_or_incompatible_components_fail_closed"`
	VulnerabilityGate                          VulnerabilityGate     `json:"vulnerability_gate"`
	GoModulePolicy                             GoModulePolicy        `json:"go_module_policy"`
	InventoryPath                              string                `json:"inventory_path"`
	SBOMPath                                   string                `json:"sbom_path"`
	LegacyEvidence                             []LegacyEvidence      `json:"legacy_evidence"`
	ArtifactPolicy                             ArtifactPolicy        `json:"artifact_policy"`
	DuplicateKeyRejectionRequired              bool                  `json:"duplicate_key_rejection_required"`
	StrictUnknownFieldRejectionRequired        bool                  `json:"strict_unknown_field_rejection_required"`
	ExactContractTopLevelFieldsRequired        bool                  `json:"exact_contract_top_level_fields_required"`
	ExactInventoryFieldsRequired               bool                  `json:"exact_inventory_fields_required"`
	ExactSPDXFieldsRequired                    bool                  `json:"exact_spdx_fields_required"`
	ExactReceiptTopLevelFieldsRequired         bool                  `json:"exact_receipt_top_level_fields_required"`
	ExactValidationLanesRequired               bool                  `json:"exact_validation_lanes_required"`
	ExactSafetyBoundaryRequired                bool                  `json:"exact_safety_boundary_required"`
	FullRepositoryRegressionRequired           bool                  `json:"full_repository_regression_required"`
	GoModVerifyRequired                        bool                  `json:"go_mod_verify_required"`
	GoVetRequired                              bool                  `json:"go_vet_required"`
	UTF8SecretScanRequired                     bool                  `json:"utf8_secret_scan_required"`
	UTF16SecretScanRequired                    bool                  `json:"utf16_secret_scan_required"`
	ReproducibleWindowsRuntimeIdentityRequired bool                  `json:"reproducible_windows_runtime_identity_required"`
	ReadOnlyHardwareValidationRequired         bool                  `json:"read_only_hardware_validation_required"`
	SelfHostedCodeQLSARIFRequired              bool                  `json:"self_hosted_codeql_sarif_required"`
	ReceiptOnlyChildRequired                   bool                  `json:"receipt_only_child_required"`
	ReceiptHeadRevalidationRequired            bool                  `json:"receipt_head_revalidation_required"`
	OperationalCapacityConsumptionAuthorized   bool                  `json:"operational_capacity_consumption_authorized"`
	GameOrMO2AccessAuthorized                  bool                  `json:"game_or_mo2_access_authorized"`
	ExecutionAuthorityGranted                  bool                  `json:"execution_authority_granted"`
	CaptureAuthorityGranted                    bool                  `json:"capture_authority_granted"`
	MutationAuthorityGranted                   bool                  `json:"mutation_authority_granted"`
	Event182Authorized                         bool                  `json:"event182_authorized"`
	ProductionMergeAuthorized                  bool                  `json:"production_merge_authorized"`
	PublicReleaseAuthorized                    bool                  `json:"public_release_authorized"`
	SourcePromotionAuthorized                  bool                  `json:"source_promotion_authorized"`
	PredecessorReceiptPath                     string                `json:"predecessor_receipt_path"`
	PredecessorReceiptSHA256                   string                `json:"predecessor_receipt_sha256"`
	WorkflowPath                               string                `json:"workflow_path"`
	CommandPath                                string                `json:"command_path"`
	SourcePath                                 string                `json:"source_path"`
	UnitTestPath                               string                `json:"unit_test_path"`
	GovernanceTestPath                         string                `json:"governance_test_path"`
	BoundFileSHA256                            map[string]string     `json:"bound_file_sha256"`
	SafetyBoundary                             SafetyBoundary        `json:"safety_boundary"`
	PublicReleaseBoundary                      PublicReleaseBoundary `json:"public_release_boundary"`
}

type GoModule struct {
	Path            string `json:"path"`
	Version         string `json:"version"`
	Main            bool   `json:"main"`
	Direct          bool   `json:"direct"`
	LicenseStatus   string `json:"license_status"`
	LicenseSPDX     string `json:"license_spdx"`
	LicenseEvidence string `json:"license_evidence"`
}

type ActionDependency struct {
	Repository           string `json:"repository"`
	Ref                  string `json:"ref"`
	LicensePath          string `json:"license_path"`
	LicenseBlobSHA       string `json:"license_blob_sha"`
	LicenseContentSHA256 string `json:"license_content_sha256"`
	LicenseSPDX          string `json:"license_spdx"`
	WorkflowCount        int    `json:"workflow_count"`
	UsageCount           int    `json:"usage_count"`
}

type ArchiveDependency struct {
	Path             string `json:"path"`
	Size             int64  `json:"size"`
	SHA256           string `json:"sha256"`
	LicenseStatus    string `json:"license_status"`
	ProvenanceStatus string `json:"provenance_status"`
	ReleaseEligible  bool   `json:"release_eligible"`
}

type Inventory struct {
	SchemaVersion             string              `json:"schema_version"`
	Scope                     string              `json:"scope"`
	Status                    string              `json:"status"`
	SourcePredecessorReceipt  string              `json:"source_predecessor_receipt"`
	GoModules                 []GoModule          `json:"go_modules"`
	Actions                   []ActionDependency  `json:"actions"`
	Archives                  []ArchiveDependency `json:"archives"`
	TrackedArchiveCount       int                 `json:"tracked_archive_count"`
	UniqueArchiveContentCount int                 `json:"unique_archive_content_count"`
	UnknownLicenseCount       int                 `json:"unknown_license_count"`
	UnknownProvenanceCount    int                 `json:"unknown_provenance_count"`
	ReleaseEligible           bool                `json:"release_eligible"`
}

type SPDXCreationInfo struct {
	Created  string   `json:"created"`
	Creators []string `json:"creators"`
}

type SPDXChecksum struct {
	Algorithm     string `json:"algorithm"`
	ChecksumValue string `json:"checksumValue"`
}

type SPDXPackage struct {
	Name             string `json:"name"`
	SPDXID           string `json:"SPDXID"`
	VersionInfo      string `json:"versionInfo"`
	DownloadLocation string `json:"downloadLocation"`
	FilesAnalyzed    bool   `json:"filesAnalyzed"`
	LicenseConcluded string `json:"licenseConcluded"`
	LicenseDeclared  string `json:"licenseDeclared"`
	CopyrightText    string `json:"copyrightText"`
}

type SPDXFile struct {
	FileName         string         `json:"fileName"`
	SPDXID           string         `json:"SPDXID"`
	Checksums        []SPDXChecksum `json:"checksums"`
	LicenseConcluded string         `json:"licenseConcluded"`
	CopyrightText    string         `json:"copyrightText"`
}

type SPDXRelationship struct {
	SPDXElementID      string `json:"spdxElementId"`
	RelationshipType   string `json:"relationshipType"`
	RelatedSPDXElement string `json:"relatedSpdxElement"`
}

type SPDXDocument struct {
	SPDXVersion       string             `json:"spdxVersion"`
	DataLicense       string             `json:"dataLicense"`
	SPDXID            string             `json:"SPDXID"`
	Name              string             `json:"name"`
	DocumentNamespace string             `json:"documentNamespace"`
	CreationInfo      SPDXCreationInfo   `json:"creationInfo"`
	DocumentDescribes []string           `json:"documentDescribes"`
	Packages          []SPDXPackage      `json:"packages"`
	Files             []SPDXFile         `json:"files"`
	Relationships     []SPDXRelationship `json:"relationships"`
}

type ValidationLanes struct {
	CanonicalFormatting                               string `json:"canonical_formatting"`
	CleanTree                                         string `json:"clean_tree"`
	CodeQLSARIF                                       string `json:"codeql_sarif"`
	DeterministicActionInventory                      string `json:"deterministic_action_inventory"`
	DeterministicArchiveInventory                     string `json:"deterministic_archive_inventory"`
	DeterministicGoModuleInventory                    string `json:"deterministic_go_module_inventory"`
	DuplicateKeyRejection                             string `json:"duplicate_key_rejection"`
	Event182Authorized                                bool   `json:"event182_authorized"`
	ExactContractTopLevelFields                       string `json:"exact_contract_top_level_fields"`
	ExactHeadCheckout                                 string `json:"exact_head_checkout"`
	ExactInventoryFields                              string `json:"exact_inventory_fields"`
	ExactReceiptTopLevelFields                        string `json:"exact_receipt_top_level_fields"`
	ExactSafetyBoundary                               string `json:"exact_safety_boundary"`
	ExactSPDXFields                                   string `json:"exact_spdx_fields"`
	ExactValidationLanes                              string `json:"exact_validation_lanes"`
	FullRepositoryRegressionWithoutReceiptTestSkips   string `json:"full_repository_regression_without_receipt_test_skips"`
	GameOrMO2AccessAuthorized                         bool   `json:"game_or_mo2_access_authorized"`
	GoModVerify                                       string `json:"go_mod_verify"`
	GoVet                                             string `json:"go_vet"`
	Legacy30005000ScaleContinuity                     string `json:"legacy_3000_5000_scale_continuity"`
	OperationalCapacityConsumptionAuthorized          bool   `json:"operational_capacity_consumption_authorized"`
	PredecessorReceiptContinuity                      string `json:"predecessor_receipt_continuity"`
	ProductionMergeAuthorized                         bool   `json:"production_merge_authorized"`
	PublicReleaseAuthorized                           bool   `json:"public_release_authorized"`
	ReadOnlyHardwareValidation                        string `json:"read_only_hardware_validation"`
	ReleaseQualificationStatus                        string `json:"release_qualification_status"`
	ReproducibleWindowsRuntimeIdentity                string `json:"reproducible_windows_runtime_identity"`
	RuntimeExecutionCaptureOrMutationAuthorityGranted bool   `json:"runtime_execution_capture_or_mutation_authority_granted"`
	SchemeBIsolation                                  string `json:"scheme_b_isolation"`
	SigningAndAttestationPolicyStatus                 string `json:"signing_and_attestation_policy_status"`
	SourcePromotionAuthorized                         bool   `json:"source_promotion_authorized"`
	StrictUnknownFieldRejection                       string `json:"strict_unknown_field_rejection"`
	UnknownLicenseOrProvenanceFailsClosed             string `json:"unknown_license_or_provenance_fails_closed"`
	UTF16SecretScan                                   string `json:"utf16_secret_scan"`
	UTF8SecretScan                                    string `json:"utf8_secret_scan"`
	VulnerabilityScannerStatus                        string `json:"vulnerability_scanner_status"`
	WindowsRace                                       string `json:"windows_race"`
	WindowsRacePassClaimed                            bool   `json:"windows_race_pass_claimed"`
	WindowsRaceTestsExecuted                          bool   `json:"windows_race_tests_executed"`
}

type Receipt struct {
	SchemaVersion                                          string                `json:"schema_version"`
	Scope                                                  string                `json:"scope"`
	DevelopmentOnly                                        bool                  `json:"development_only"`
	Status                                                 string                `json:"status"`
	NonSelfValidatingReceipt                               bool                  `json:"non_self_validating_receipt"`
	ImplementationValidationCompletedBeforeReceiptCreation bool                  `json:"implementation_validation_completed_before_receipt_creation"`
	ReceiptCommitValidatesItself                           bool                  `json:"receipt_commit_validates_itself"`
	ReceiptContainingHeadRequiresIndependentRevalidation   bool                  `json:"receipt_containing_head_requires_independent_revalidation"`
	ConsumesEventIdentity                                  bool                  `json:"consumes_event_identity"`
	Event182Authorized                                     bool                  `json:"event182_authorized"`
	OperationalCapacityConsumptionAuthorized               bool                  `json:"operational_capacity_consumption_authorized"`
	GameOrMO2AccessAuthorized                              bool                  `json:"game_or_mo2_access_authorized"`
	ExecutionAuthorityGranted                              bool                  `json:"execution_authority_granted"`
	CaptureAuthorityGranted                                bool                  `json:"capture_authority_granted"`
	MutationAuthorityGranted                               bool                  `json:"mutation_authority_granted"`
	ProductionMergeAuthorized                              bool                  `json:"production_merge_authorized"`
	PublicReleaseAuthorized                                bool                  `json:"public_release_authorized"`
	SourcePromotionAuthorized                              bool                  `json:"source_promotion_authorized"`
	PredecessorReceiptSHA256                               string                `json:"predecessor_receipt_sha256"`
	ImplementationFileSHA256                               map[string]string     `json:"implementation_file_sha256"`
	ValidationLanes                                        ValidationLanes       `json:"validation_lanes"`
	SafetyBoundary                                         SafetyBoundary        `json:"safety_boundary"`
	PublicReleaseBoundary                                  PublicReleaseBoundary `json:"public_release_boundary"`
}

func DecodeContract(raw []byte) (Contract, error) {
	var value Contract
	if err := decodeExact(raw, &value); err != nil {
		return Contract{}, err
	}
	return value, ValidateContract(value)
}

func DecodeInventory(raw []byte) (Inventory, error) {
	var value Inventory
	if err := decodeExact(raw, &value); err != nil {
		return Inventory{}, err
	}
	return value, ValidateInventory(value)
}

func DecodeSPDX(raw []byte) (SPDXDocument, error) {
	var value SPDXDocument
	if err := decodeExact(raw, &value); err != nil {
		return SPDXDocument{}, err
	}
	return value, ValidateSPDX(value)
}

func DecodeReceipt(raw []byte) (Receipt, error) {
	var value Receipt
	if err := decodeExact(raw, &value); err != nil {
		return Receipt{}, err
	}
	if value.SchemaVersion != ReceiptSchema || value.Scope != Scope || !value.DevelopmentOnly || value.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !value.NonSelfValidatingReceipt || !value.ImplementationValidationCompletedBeforeReceiptCreation || value.ReceiptCommitValidatesItself || !value.ReceiptContainingHeadRequiresIndependentRevalidation {
		return Receipt{}, errors.New("receipt identity or Scheme B semantics drifted")
	}
	if value.ConsumesEventIdentity || value.Event182Authorized || value.OperationalCapacityConsumptionAuthorized || value.GameOrMO2AccessAuthorized || value.ExecutionAuthorityGranted || value.CaptureAuthorityGranted || value.MutationAuthorityGranted || value.ProductionMergeAuthorized || value.PublicReleaseAuthorized || value.SourcePromotionAuthorized || value.SafetyBoundary != (SafetyBoundary{}) {
		return Receipt{}, errors.New("receipt widened authority")
	}
	if value.PredecessorReceiptSHA256 != "1D162B88AAB7AA8911FFD9038F66FE4334799933DFCD24B25334CA1EF52C5628" || len(value.ImplementationFileSHA256) != 7 {
		return Receipt{}, errors.New("receipt predecessor or implementation binding drifted")
	}
	for _, sum := range value.ImplementationFileSHA256 {
		if !validSHA256(sum) {
			return Receipt{}, errors.New("receipt contains an invalid implementation hash")
		}
	}
	l := value.ValidationLanes
	passes := []string{l.CanonicalFormatting, l.CleanTree, l.CodeQLSARIF, l.DeterministicActionInventory, l.DeterministicArchiveInventory, l.DeterministicGoModuleInventory, l.DuplicateKeyRejection, l.ExactContractTopLevelFields, l.ExactHeadCheckout, l.ExactInventoryFields, l.ExactReceiptTopLevelFields, l.ExactSafetyBoundary, l.ExactSPDXFields, l.ExactValidationLanes, l.FullRepositoryRegressionWithoutReceiptTestSkips, l.GoModVerify, l.GoVet, l.Legacy30005000ScaleContinuity, l.PredecessorReceiptContinuity, l.ReadOnlyHardwareValidation, l.ReproducibleWindowsRuntimeIdentity, l.SchemeBIsolation, l.StrictUnknownFieldRejection, l.UnknownLicenseOrProvenanceFailsClosed, l.UTF16SecretScan, l.UTF8SecretScan}
	for _, result := range passes {
		if result != "PASS" {
			return Receipt{}, errors.New("receipt contains a non-PASS required validation lane")
		}
	}
	if l.Event182Authorized || l.GameOrMO2AccessAuthorized || l.OperationalCapacityConsumptionAuthorized || l.ProductionMergeAuthorized || l.PublicReleaseAuthorized || l.RuntimeExecutionCaptureOrMutationAuthorityGranted || l.SourcePromotionAuthorized || l.ReleaseQualificationStatus != ReleaseBlocked || l.SigningAndAttestationPolicyStatus != "REVIEW_REQUIRED_RELEASE_BLOCKED" || l.VulnerabilityScannerStatus != "NOT_CONFIGURED_RELEASE_BLOCKED" {
		return Receipt{}, errors.New("receipt validation lanes widened release or runtime authority")
	}
	if (l.WindowsRace == "DEFERRED_NO_GCC" && (l.WindowsRacePassClaimed || l.WindowsRaceTestsExecuted)) || (l.WindowsRace == "PASS" && (!l.WindowsRacePassClaimed || !l.WindowsRaceTestsExecuted)) || (l.WindowsRace != "PASS" && l.WindowsRace != "DEFERRED_NO_GCC") {
		return Receipt{}, errors.New("receipt race classification is false or unknown")
	}
	if !validPublicReleaseBoundary(value.PublicReleaseBoundary) {
		return Receipt{}, errors.New("receipt public release boundary drifted")
	}
	return value, nil
}

func ValidateContract(c Contract) error {
	if c.SchemaVersion != ContractSchema || c.Scope != Scope || !c.DevelopmentOnly || !c.PlanningOnly || !c.ReadOnly || c.ConsumesEventIdentity {
		return errors.New("contract identity or development-only boundary drifted")
	}
	if c.CanonicalGapRegisterIssue != 120 || c.GapItem != "DEPENDENCY_SBOM_LICENSE_ARTIFACT_ATTESTATION" || c.Status != ReleaseBlocked || !c.ReleaseQualificationBlocked || !c.UnknownOrIncompatibleComponentsFailClosed {
		return errors.New("release-blockade identity drifted")
	}
	vg := c.VulnerabilityGate
	if vg.Status != "NOT_CONFIGURED_RELEASE_BLOCKED" || vg.ScannerName != "" || vg.ScannerVersion != "" || vg.ScannerBinarySHA256 != "" || vg.AdvisoryDatabaseIdentity != "" || vg.ScanExecuted || vg.PassClaimed {
		return errors.New("vulnerability gate fabricated a configured scanner or PASS")
	}
	if c.GoModulePolicy.Toolchain != "go1.26.5" || c.GoModulePolicy.ModuleInventorySource != "go.mod_and_go_list_m_all" || c.GoModulePolicy.ThirdPartyModuleCount != 0 || c.GoModulePolicy.GoSumPresent {
		return errors.New("Go module policy drifted")
	}
	if c.InventoryPath != "config/post-event181-dependency-sbom-license-artifact-attestation-blockade-v1-inventory.json" || c.SBOMPath != "config/post-event181-dependency-sbom-license-artifact-attestation-blockade-v1-sbom.spdx.json" {
		return errors.New("inventory or SBOM path drifted")
	}
	if len(c.LegacyEvidence) != 3 || !strictLegacyEvidence(c.LegacyEvidence) {
		return errors.New("legacy evidence bindings drifted")
	}
	if !c.ArtifactPolicy.ReproducibleBuildRequired || c.ArtifactPolicy.SigningPolicyStatus != "REVIEW_REQUIRED_RELEASE_BLOCKED" || c.ArtifactPolicy.SigningPolicyReviewed || c.ArtifactPolicy.SignatureGenerated || c.ArtifactPolicy.AttestationGenerated || c.ArtifactPolicy.ReleaseAuthorityGranted || len(c.ArtifactPolicy.Builds) != 3 {
		return errors.New("artifact signing or attestation boundary drifted")
	}
	for i, b := range c.ArtifactPolicy.Builds {
		if i > 0 && c.ArtifactPolicy.Builds[i-1].ArtifactID >= b.ArtifactID || b.GOOS != "windows" || b.GOARCH != "amd64" || b.CGOEnabled != "0" || b.BuildFlags != "-mod=readonly -trimpath -buildvcs=false -ldflags=-s -w -buildid=" || !validSHA256(b.SHA256) || !strings.HasPrefix(b.Package, "./cmd/") {
			return errors.New("artifact build identity is incomplete or non-canonical")
		}
	}
	if !(c.DuplicateKeyRejectionRequired && c.StrictUnknownFieldRejectionRequired && c.ExactContractTopLevelFieldsRequired && c.ExactInventoryFieldsRequired && c.ExactSPDXFieldsRequired && c.ExactReceiptTopLevelFieldsRequired && c.ExactValidationLanesRequired && c.ExactSafetyBoundaryRequired && c.FullRepositoryRegressionRequired && c.GoModVerifyRequired && c.GoVetRequired && c.UTF8SecretScanRequired && c.UTF16SecretScanRequired && c.ReproducibleWindowsRuntimeIdentityRequired && c.ReadOnlyHardwareValidationRequired && c.SelfHostedCodeQLSARIFRequired && c.ReceiptOnlyChildRequired && c.ReceiptHeadRevalidationRequired) {
		return errors.New("required validation invariant disabled")
	}
	if c.OperationalCapacityConsumptionAuthorized || c.GameOrMO2AccessAuthorized || c.ExecutionAuthorityGranted || c.CaptureAuthorityGranted || c.MutationAuthorityGranted || c.Event182Authorized || c.ProductionMergeAuthorized || c.PublicReleaseAuthorized || c.SourcePromotionAuthorized || c.SafetyBoundary != (SafetyBoundary{}) {
		return errors.New("contract widened authority")
	}
	if !validPublicReleaseBoundary(c.PublicReleaseBoundary) {
		return errors.New("public release boundary drifted")
	}
	if c.PredecessorReceiptPath != "config/post-event181-coverage-static-analysis-baseline-v1-validation-receipt.json" || c.PredecessorReceiptSHA256 != "1D162B88AAB7AA8911FFD9038F66FE4334799933DFCD24B25334CA1EF52C5628" || c.WorkflowPath == "" || c.CommandPath == "" || c.SourcePath == "" || c.UnitTestPath == "" || c.GovernanceTestPath == "" || len(c.BoundFileSHA256) != 7 {
		return errors.New("predecessor or file binding metadata drifted")
	}
	for path, sum := range c.BoundFileSHA256 {
		if path == "" || !validSHA256(sum) {
			return errors.New("invalid bound file identity")
		}
	}
	return nil
}

func ValidateInventory(v Inventory) error {
	if v.SchemaVersion != InventorySchema || v.Scope != Scope || v.Status != ReleaseBlocked || v.SourcePredecessorReceipt != "cd25a355f9269d8e10cc61537cf723255bd6d464" || v.ReleaseEligible {
		return errors.New("inventory identity or release blockade drifted")
	}
	if len(v.GoModules) != 1 || v.GoModules[0] != (GoModule{Path: "skyrimmodops/supervisor", Version: "", Main: true, Direct: true, LicenseStatus: "UNKNOWN_NO_ROOT_LICENSE", LicenseSPDX: "NOASSERTION", LicenseEvidence: ""}) {
		return errors.New("Go module inventory drifted")
	}
	if len(v.Actions) != 3 {
		return errors.New("Action inventory cardinality drifted")
	}
	for i, a := range v.Actions {
		if i > 0 && v.Actions[i-1].Repository >= a.Repository || !regexp.MustCompile(`^[0-9a-f]{40}$`).MatchString(a.Ref) || !regexp.MustCompile(`^[0-9a-f]{40}$`).MatchString(a.LicenseBlobSHA) || !validSHA256(a.LicenseContentSHA256) || a.LicensePath != "LICENSE" || a.LicenseSPDX != "MIT" || a.WorkflowCount < 1 || a.UsageCount < a.WorkflowCount {
			return errors.New("Action dependency inventory is incomplete or non-canonical")
		}
	}
	if len(v.Archives) != 35 || v.TrackedArchiveCount != len(v.Archives) || v.UniqueArchiveContentCount != 32 || v.UnknownLicenseCount != 36 || v.UnknownProvenanceCount != 35 {
		return errors.New("archive or unknown-component summary drifted")
	}
	seenHash := map[string]bool{}
	for i, a := range v.Archives {
		if i > 0 && v.Archives[i-1].Path >= a.Path || !strings.HasSuffix(strings.ToLower(a.Path), ".zip") || a.Size < 1 || !validSHA256(a.SHA256) || a.LicenseStatus != "UNKNOWN" || a.ProvenanceStatus != "LEGACY_FIXTURE_NOT_RELEASE_QUALIFIED" || a.ReleaseEligible {
			return errors.New("archive inventory is incomplete or non-canonical")
		}
		seenHash[a.SHA256] = true
	}
	if len(seenHash) != v.UniqueArchiveContentCount {
		return errors.New("unique archive summary does not match inventory")
	}
	return nil
}

func ValidateSPDX(v SPDXDocument) error {
	if v.SPDXVersion != "SPDX-2.3" || v.DataLicense != "CC0-1.0" || v.SPDXID != "SPDXRef-DOCUMENT" || v.Name != "Skyrim-ModOps post-Event181 release blockade inventory" || v.DocumentNamespace != "https://github.com/always7895/Skyrim-ModOps/spdx/post-event181-release-blockade-v1" {
		return errors.New("SPDX document identity drifted")
	}
	if v.CreationInfo.Created != "2026-08-30T00:00:00Z" || len(v.CreationInfo.Creators) != 1 || v.CreationInfo.Creators[0] != "Tool: Skyrim-ModOps deterministic release blockade verifier" || len(v.DocumentDescribes) != 1 || v.DocumentDescribes[0] != "SPDXRef-Package-Skyrim-ModOps" {
		return errors.New("SPDX creation metadata drifted")
	}
	if len(v.Packages) != 4 || len(v.Files) != 35 || len(v.Relationships) != 39 {
		return errors.New("SPDX inventory cardinality drifted")
	}
	for i, p := range v.Packages {
		if i > 0 && v.Packages[i-1].SPDXID >= p.SPDXID || p.SPDXID == "" || p.Name == "" || p.DownloadLocation == "" || p.FilesAnalyzed || p.LicenseConcluded == "" || p.LicenseDeclared == "" || p.CopyrightText == "" {
			return errors.New("SPDX package inventory is non-canonical")
		}
		if p.SPDXID == "SPDXRef-Package-Skyrim-ModOps" {
			if p.LicenseConcluded != "NOASSERTION" || p.LicenseDeclared != "NOASSERTION" {
				return errors.New("SPDX fabricated a project license")
			}
		} else if p.LicenseConcluded != "MIT" || p.LicenseDeclared != "MIT" {
			return errors.New("SPDX Action license proof drifted")
		}
	}
	for i, f := range v.Files {
		if i > 0 && v.Files[i-1].FileName >= f.FileName || len(f.Checksums) != 1 || f.Checksums[0].Algorithm != "SHA256" || !validSHA256(f.Checksums[0].ChecksumValue) || f.LicenseConcluded != "NOASSERTION" || f.CopyrightText != "NOASSERTION" {
			return errors.New("SPDX file inventory is incomplete or non-canonical")
		}
	}
	wantRelations := map[string]bool{
		"SPDXRef-DOCUMENT|DESCRIBES|SPDXRef-Package-Skyrim-ModOps":                 true,
		"SPDXRef-Package-Skyrim-ModOps|DEPENDS_ON|SPDXRef-Package-Action-Checkout": true,
		"SPDXRef-Package-Skyrim-ModOps|DEPENDS_ON|SPDXRef-Package-Action-CodeQL":   true,
		"SPDXRef-Package-Skyrim-ModOps|DEPENDS_ON|SPDXRef-Package-Action-Setup-Go": true,
	}
	for _, f := range v.Files {
		wantRelations["SPDXRef-DOCUMENT|CONTAINS|"+f.SPDXID] = true
	}
	for _, relationship := range v.Relationships {
		key := relationship.SPDXElementID + "|" + relationship.RelationshipType + "|" + relationship.RelatedSPDXElement
		if !wantRelations[key] {
			return errors.New("SPDX relationship inventory drifted")
		}
		delete(wantRelations, key)
	}
	if len(wantRelations) != 0 {
		return errors.New("SPDX relationship inventory is incomplete")
	}
	return nil
}

func Verify(root string, contract Contract, inventory Inventory, sbom SPDXDocument) error {
	if err := verifyBoundFiles(root, contract.BoundFileSHA256); err != nil {
		return err
	}
	if err := verifyGoModules(root, inventory.GoModules); err != nil {
		return err
	}
	if err := verifyActions(root, inventory.Actions); err != nil {
		return err
	}
	if err := verifyArchives(root, inventory.Archives); err != nil {
		return err
	}
	if err := verifySPDXInventory(inventory, sbom); err != nil {
		return err
	}
	return verifyArtifactBuilds(root, contract.ArtifactPolicy.Builds)
}

func verifyBoundFiles(root string, want map[string]string) error {
	for path, expected := range want {
		raw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(path)))
		if err != nil {
			return fmt.Errorf("read bound file %s: %w", path, err)
		}
		if hashBytes(raw) != expected {
			return fmt.Errorf("bound file hash drifted: %s", path)
		}
	}
	return nil
}

func verifyGoModules(root string, want []GoModule) error {
	for _, name := range []string{"LICENSE", "LICENSE.txt", "LICENSE.md", "LICENCE", "LICENCE.txt", "LICENCE.md", "COPYING", "COPYING.txt"} {
		if _, err := os.Stat(filepath.Join(root, name)); err == nil {
			return fmt.Errorf("root license evidence appeared and requires inventory review: %s", name)
		} else if !os.IsNotExist(err) {
			return err
		}
	}
	raw, err := os.ReadFile(filepath.Join(root, "go.mod"))
	if err != nil {
		return err
	}
	module := ""
	for _, line := range strings.Split(string(raw), "\n") {
		fields := strings.Fields(line)
		if len(fields) == 0 {
			continue
		}
		if fields[0] == "module" && len(fields) == 2 {
			module = fields[1]
		}
		if fields[0] == "require" {
			return errors.New("third-party Go module requirement appeared")
		}
	}
	if len(want) != 1 || module != want[0].Path {
		return errors.New("go.mod module identity drifted")
	}
	if _, err := os.Stat(filepath.Join(root, "go.sum")); err == nil || !os.IsNotExist(err) {
		return errors.New("go.sum presence drifted")
	}
	cmd := exec.Command("go", "list", "-m", "-json", "all")
	cmd.Dir = root
	output, err := cmd.Output()
	if err != nil {
		return fmt.Errorf("go list -m -json all: %w", err)
	}
	dec := json.NewDecoder(bytes.NewReader(output))
	count := 0
	for {
		var item struct {
			Path string `json:"Path"`
			Main bool   `json:"Main"`
		}
		err := dec.Decode(&item)
		if errors.Is(err, io.EOF) {
			break
		}
		if err != nil || item.Path != module || !item.Main {
			return errors.New("live Go module inventory drifted")
		}
		count++
	}
	if count != 1 {
		return errors.New("live Go module cardinality drifted")
	}
	return nil
}

type actionUsage struct {
	workflows map[string]bool
	count     int
}

var actionPattern = regexp.MustCompile(`(?m)^\s*-?\s*uses:\s*([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)(?:/[A-Za-z0-9_.-]+)?@([0-9a-f]{40})\s*$`)

func verifyActions(root string, want []ActionDependency) error {
	actual := map[string]*actionUsage{}
	workflowRoot := filepath.Join(root, ".github", "workflows")
	err := filepath.WalkDir(workflowRoot, func(path string, d fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if d.IsDir() || (filepath.Ext(path) != ".yml" && filepath.Ext(path) != ".yaml") {
			return nil
		}
		raw, err := os.ReadFile(path)
		if err != nil {
			return err
		}
		rel, _ := filepath.Rel(root, path)
		rel = filepath.ToSlash(rel)
		for _, match := range actionPattern.FindAllStringSubmatch(string(raw), -1) {
			key := match[1] + "@" + match[2]
			u := actual[key]
			if u == nil {
				u = &actionUsage{workflows: map[string]bool{}}
				actual[key] = u
			}
			u.count++
			u.workflows[rel] = true
		}
		return nil
	})
	if err != nil {
		return err
	}
	if len(actual) != len(want) {
		return fmt.Errorf("Action dependency cardinality drifted: got %d want %d", len(actual), len(want))
	}
	for _, expected := range want {
		u := actual[expected.Repository+"@"+expected.Ref]
		if u == nil || u.count != expected.UsageCount || len(u.workflows) != expected.WorkflowCount {
			return fmt.Errorf("Action usage drifted: %s@%s", expected.Repository, expected.Ref)
		}
	}
	return nil
}

func verifyArchives(root string, want []ArchiveDependency) error {
	cmd := exec.Command("git", "ls-files", "-z")
	cmd.Dir = root
	raw, err := cmd.Output()
	if err != nil {
		return err
	}
	actual := []ArchiveDependency{}
	for _, path := range strings.Split(string(raw), "\x00") {
		if path == "" || !strings.HasSuffix(strings.ToLower(path), ".zip") {
			continue
		}
		data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(path)))
		if err != nil {
			return err
		}
		actual = append(actual, ArchiveDependency{Path: path, Size: int64(len(data)), SHA256: hashBytes(data), LicenseStatus: "UNKNOWN", ProvenanceStatus: "LEGACY_FIXTURE_NOT_RELEASE_QUALIFIED", ReleaseEligible: false})
	}
	sort.Slice(actual, func(i, j int) bool { return actual[i].Path < actual[j].Path })
	if !reflect.DeepEqual(actual, want) {
		return errors.New("tracked ZIP inventory drifted")
	}
	return nil
}

func verifySPDXInventory(inventory Inventory, sbom SPDXDocument) error {
	actions := map[string]ActionDependency{}
	for _, a := range inventory.Actions {
		actions[a.Repository] = a
	}
	for _, p := range sbom.Packages {
		if p.SPDXID == "SPDXRef-Package-Skyrim-ModOps" {
			if p.LicenseDeclared != "NOASSERTION" || p.LicenseConcluded != "NOASSERTION" {
				return errors.New("SPDX fabricated a project license")
			}
			continue
		}
		repository := strings.TrimPrefix(p.Name, "GitHub Action ")
		a, ok := actions[repository]
		if !ok || p.VersionInfo != a.Ref || p.LicenseDeclared != a.LicenseSPDX || p.LicenseConcluded != a.LicenseSPDX {
			return fmt.Errorf("SPDX Action package drifted: %s", p.Name)
		}
	}
	for i, f := range sbom.Files {
		if f.FileName != inventory.Archives[i].Path || f.Checksums[0].ChecksumValue != inventory.Archives[i].SHA256 {
			return errors.New("SPDX archive binding drifted")
		}
	}
	return nil
}

func verifyArtifactBuilds(root string, builds []ArtifactBuild) error {
	temp, err := os.MkdirTemp("", "modops-release-blockade-")
	if err != nil {
		return err
	}
	defer os.RemoveAll(temp)
	for _, build := range builds {
		var first string
		for iteration := 0; iteration < 2; iteration++ {
			output := filepath.Join(temp, strconv.Itoa(iteration), build.ArtifactID)
			if err := os.MkdirAll(filepath.Dir(output), 0o755); err != nil {
				return err
			}
			cmd := exec.Command("go", "build", "-mod=readonly", "-trimpath", "-buildvcs=false", "-ldflags=-s -w -buildid=", "-o", output, build.Package)
			cmd.Dir = root
			cmd.Env = append(os.Environ(), "CGO_ENABLED=0", "GOOS=windows", "GOARCH=amd64", "GOTOOLCHAIN=local")
			if outputBytes, err := cmd.CombinedOutput(); err != nil {
				return fmt.Errorf("build %s: %w: %s", build.ArtifactID, err, outputBytes)
			}
			raw, err := os.ReadFile(output)
			if err != nil {
				return err
			}
			got := hashBytes(raw)
			if got != build.SHA256 {
				return fmt.Errorf("artifact checksum drifted: %s", build.ArtifactID)
			}
			if iteration == 0 {
				first = got
			} else if got != first {
				return fmt.Errorf("artifact is not reproducible: %s", build.ArtifactID)
			}
		}
	}
	return nil
}

func strictLegacyEvidence(v []LegacyEvidence) bool {
	want := []LegacyEvidence{
		{Path: "NOTICE.md", SHA256: "BF75EE5E476FAACFEB76DC0F35D3F1DA443F8ACDA64E7802870E2BA85D90DB47", Status: "LEGACY_NOTICE_NOT_PROJECT_LICENSE"},
		{Path: "PROVENANCE.json", SHA256: "102774FB442392BF8C5E31DD2CBCD10C21F0078ECEFC52222ACB60320DF65398", Status: "STALE_EVENT62_NOT_RELEASE_QUALIFYING"},
		{Path: "SBOM.spdx.json", SHA256: "CBF82EB79F22D7B5085A82F80BD327CF49FB55392C7A15A99C93772EC15969AF", Status: "STALE_EVENT62_NOT_RELEASE_QUALIFYING"},
	}
	return reflect.DeepEqual(v, want)
}

func validPublicReleaseBoundary(p PublicReleaseBoundary) bool {
	return p.CleanExportWithoutInheritedGitHistoryRequiredBeforeFuturePublicSnapshot &&
		!p.DevelopmentCommitIdentityAllowedInPublicFacingOutput &&
		!p.DevelopmentRepositoryIdentityAllowedInPublicFacingOutput &&
		!p.LocalAbsolutePathAllowedInPublicFacingOutput &&
		p.PrivacyOrSecretFindingFailsClosed &&
		!p.PublicSnapshotAuthorized &&
		p.RequiredPrivacyCheck == "scripts/check_public_privacy.py" &&
		!p.WorkflowJobCheckArtifactIdentityAllowedInPublicFacingOutput
}

func decodeExact(raw []byte, out any) error {
	if len(raw) == 0 || len(raw) > MaxRawBytes {
		return fmt.Errorf("JSON size %d is outside 1..%d", len(raw), MaxRawBytes)
	}
	if err := rejectDuplicateOrFoldedKeys(raw); err != nil {
		return err
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	if err := dec.Decode(out); err != nil {
		return err
	}
	if err := requireEOF(dec); err != nil {
		return err
	}
	var generic any
	shapeDecoder := json.NewDecoder(bytes.NewReader(raw))
	shapeDecoder.UseNumber()
	if err := shapeDecoder.Decode(&generic); err != nil {
		return err
	}
	typ := reflect.TypeOf(out)
	if typ.Kind() != reflect.Pointer {
		return errors.New("decode target is not a pointer")
	}
	return assertExactShape(generic, typ.Elem(), "$")
}

func assertExactShape(value any, typ reflect.Type, path string) error {
	for typ.Kind() == reflect.Pointer {
		typ = typ.Elem()
	}
	switch typ.Kind() {
	case reflect.Struct:
		object, ok := value.(map[string]any)
		if !ok {
			return fmt.Errorf("%s is not an object", path)
		}
		expected := map[string]reflect.Type{}
		for i := 0; i < typ.NumField(); i++ {
			field := typ.Field(i)
			name := strings.Split(field.Tag.Get("json"), ",")[0]
			if name != "" && name != "-" {
				expected[name] = field.Type
			}
		}
		if len(object) != len(expected) {
			return fmt.Errorf("%s key cardinality mismatch", path)
		}
		for name, fieldType := range expected {
			child, ok := object[name]
			if !ok {
				return fmt.Errorf("%s missing exact key %q", path, name)
			}
			if err := assertExactShape(child, fieldType, path+"."+name); err != nil {
				return err
			}
		}
	case reflect.Slice, reflect.Array:
		array, ok := value.([]any)
		if !ok {
			return fmt.Errorf("%s is not an array", path)
		}
		for i, child := range array {
			if err := assertExactShape(child, typ.Elem(), fmt.Sprintf("%s[%d]", path, i)); err != nil {
				return err
			}
		}
	case reflect.Map:
		object, ok := value.(map[string]any)
		if !ok {
			return fmt.Errorf("%s is not an object", path)
		}
		for key, child := range object {
			if err := assertExactShape(child, typ.Elem(), path+"."+key); err != nil {
				return err
			}
		}
	}
	return nil
}

func requireEOF(dec *json.Decoder) error {
	var extra any
	if err := dec.Decode(&extra); !errors.Is(err, io.EOF) {
		return errors.New("trailing JSON value")
	}
	return nil
}

func rejectDuplicateOrFoldedKeys(raw []byte) error {
	dec := json.NewDecoder(bytes.NewReader(raw))
	var walk func() error
	walk = func() error {
		tok, err := dec.Token()
		if err != nil {
			return err
		}
		delim, ok := tok.(json.Delim)
		if !ok {
			return nil
		}
		switch delim {
		case '{':
			seen := map[string]string{}
			for dec.More() {
				keyToken, err := dec.Token()
				if err != nil {
					return err
				}
				key, ok := keyToken.(string)
				if !ok {
					return errors.New("object key is not a string")
				}
				folded := strings.ToLower(key)
				if prior, ok := seen[folded]; ok {
					return fmt.Errorf("duplicate or case-fold-equivalent JSON key %q conflicts with %q", key, prior)
				}
				seen[folded] = key
				if err := walk(); err != nil {
					return err
				}
			}
			_, err = dec.Token()
			return err
		case '[':
			for dec.More() {
				if err := walk(); err != nil {
					return err
				}
			}
			_, err = dec.Token()
			return err
		default:
			return fmt.Errorf("unexpected delimiter %q", delim)
		}
	}
	if err := walk(); err != nil {
		return err
	}
	return requireEOF(dec)
}

func validSHA256(value string) bool {
	if len(value) != 64 || strings.ToUpper(value) != value {
		return false
	}
	_, err := hex.DecodeString(value)
	return err == nil
}

func hashBytes(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
