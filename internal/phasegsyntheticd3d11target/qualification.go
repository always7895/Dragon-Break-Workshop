package phasegsyntheticd3d11target

import (
	"errors"
	"reflect"
)

const (
	SchemaVersion                    = "modops.phase-g-synthetic-d3d11-target-implementation-offline-qualification.v1"
	Scope                            = "DEVELOPMENT_ONLY_PHASE_G_SYNTHETIC_D3D11_TARGET_IMPLEMENTATION_OFFLINE_QUALIFICATION_V1"
	Status                           = "READY_FOR_COMPILE_ONLY_OFFLINE_QUALIFICATION"
	PriorDecisionStatus              = "READY_FOR_SYNTHETIC_TARGET_IMPLEMENTATION"
	CurrentEffectiveRuntimeAuthority = "ALL_FALSE"
	NextRequiredEvidence             = "COMPILE_ONLY_OFFLINE_QUALIFICATION_VALIDATION_RECEIPT"
)

var resultClassifications = []string{
	"READY_FOR_RECEIPT_AFTER_OFFLINE_QUALIFICATION",
	"BLOCKED_TOOLCHAIN_IDENTITY_MISMATCH",
	"BLOCKED_NONREPRODUCIBLE_BINARY",
	"BLOCKED_MISSING_REQUIRED_IMPORT",
	"BLOCKED_TARGET_EXECUTION_DETECTED",
	"BLOCKED_REPOSITORY_MUTATION",
	"BLOCKED_PRIVACY_BOUNDARY_INCOMPLETE",
}

type PriorDecision struct {
	Status                                       string `json:"status"`
	PlanReceiptIndependentlyRevalidated          bool   `json:"plan_receipt_independently_revalidated"`
	ReadyForTargetImplementation                 bool   `json:"ready_for_target_implementation"`
	ReadyForCompileOnlyOfflineQualification      bool   `json:"ready_for_compile_only_offline_qualification"`
	ReadyForSyntheticTraceExecutionAuthorization bool   `json:"ready_for_synthetic_trace_execution_authorization"`
}

type TargetImplementation struct {
	Kind                        string `json:"kind"`
	SourcePath                  string `json:"source_path"`
	BuildScriptPath             string `json:"build_script_path"`
	OutputFileName              string `json:"output_file_name"`
	SourceLanguage              string `json:"source_language"`
	LanguageStandard            string `json:"language_standard"`
	ToolchainIdentity           string `json:"toolchain_identity"`
	CompilerVersion             string `json:"compiler_version"`
	CompilerTarget              string `json:"compiler_target"`
	GraphicsAPI                 string `json:"graphics_api"`
	WindowSubsystem             string `json:"window_subsystem"`
	EntryPoint                  string `json:"entry_point"`
	SourceImplemented           bool   `json:"source_implemented"`
	TargetExecuted              bool   `json:"target_executed"`
	EmbeddedShaderSource        bool   `json:"embedded_shader_source"`
	ExternalAssetsRequired      bool   `json:"external_assets_required"`
	NetworkRequired             bool   `json:"network_required"`
	AdministratorRequired       bool   `json:"administrator_required"`
	PersistentConfigRequired    bool   `json:"persistent_config_required"`
	SkyrimOrMO2Required         bool   `json:"skyrim_or_mo2_required"`
	SKSERequired                bool   `json:"skse_required"`
	ModProfileRequired          bool   `json:"mod_profile_required"`
	ProductionLoadOrderRequired bool   `json:"production_load_order_required"`
	MaxRenderedFrames           uint64 `json:"max_rendered_frames"`
	MaxRuntimeMilliseconds      uint64 `json:"max_runtime_milliseconds"`
}

type OfflineQualification struct {
	CompileAndLinkRequired             bool     `json:"compile_and_link_required"`
	TwoFreshOutputDirectoriesRequired  bool     `json:"two_fresh_output_directories_required"`
	ByteIdenticalBinariesRequired      bool     `json:"byte_identical_binaries_required"`
	SourceSHA256Required               bool     `json:"source_sha256_required"`
	BuildScriptSHA256Required          bool     `json:"build_script_sha256_required"`
	BinarySHA256Required               bool     `json:"binary_sha256_required"`
	PECOFFTimestampZeroRequired        bool     `json:"pe_coff_timestamp_zero_required"`
	WarningsAsErrorsRequired           bool     `json:"warnings_as_errors_required"`
	RequiredImports                    []string `json:"required_imports"`
	TargetLaunchProhibited             bool     `json:"target_launch_prohibited"`
	TraceLaunchProhibited              bool     `json:"trace_launch_prohibited"`
	RuntimeCaptureProhibited           bool     `json:"runtime_capture_prohibited"`
	NsightInvocationProhibited         bool     `json:"nsight_invocation_prohibited"`
	OutputExcludedFromRepository       bool     `json:"output_excluded_from_repository"`
	RepositoryCleanlinessRequired      bool     `json:"repository_cleanliness_required"`
	QualificationPerformedByThisCommit bool     `json:"qualification_performed_by_this_commit"`
}

type Authority struct {
	CurrentEffectiveRuntimeAuthority   string `json:"current_effective_runtime_authority"`
	ActivePolicyModified               bool   `json:"active_policy_modified"`
	RuntimeActionAuthorized            bool   `json:"runtime_action_authorized"`
	TargetExecutionAuthorized          bool   `json:"target_execution_authorized"`
	SyntheticTraceAuthorized           bool   `json:"synthetic_trace_authorized"`
	RuntimeMeasurementAuthorized       bool   `json:"runtime_measurement_authorized"`
	ProcessTerminationAuthorized       bool   `json:"process_termination_authorized"`
	Event182Authorized                 bool   `json:"event182_authorized"`
	Event182Allocated                  bool   `json:"event182_allocated"`
	GameOrMO2AccessAuthorized          bool   `json:"game_or_mo2_access_authorized"`
	SKSELaunchAuthorized               bool   `json:"skse_launch_authorized"`
	ModActivationAuthorized            bool   `json:"mod_activation_authorized"`
	LootApplyAuthorized                bool   `json:"loot_apply_authorized"`
	FormalProfileWriteAuthorized       bool   `json:"formal_profile_write_authorized"`
	ProductionMergeAuthorized          bool   `json:"production_merge_authorized"`
	SourcePromotionAuthorized          bool   `json:"source_promotion_authorized"`
	CloudAutomaticInvocationAuthorized bool   `json:"cloud_automatic_invocation_authorized"`
	PublicReleaseAuthorized            bool   `json:"public_release_authorized"`
}

type Plan struct {
	SchemaVersion         string               `json:"schema_version"`
	Scope                 string               `json:"scope"`
	Status                string               `json:"status"`
	PriorDecision         PriorDecision        `json:"prior_decision"`
	Target                TargetImplementation `json:"target"`
	OfflineQualification  OfflineQualification `json:"offline_qualification"`
	ResultClassifications []string             `json:"result_classifications"`
	Authority             Authority            `json:"authority"`
	NextRequiredEvidence  string               `json:"next_required_evidence"`
}

func Build() Plan {
	return Plan{
		SchemaVersion: SchemaVersion,
		Scope:         Scope,
		Status:        Status,
		PriorDecision: PriorDecision{
			Status:                                       PriorDecisionStatus,
			PlanReceiptIndependentlyRevalidated:          true,
			ReadyForTargetImplementation:                 true,
			ReadyForCompileOnlyOfflineQualification:      true,
			ReadyForSyntheticTraceExecutionAuthorization: false,
		},
		Target: TargetImplementation{
			Kind:                        "PURPOSE_BUILT_BENIGN_D3D11_TRIANGLE",
			SourcePath:                  "tools/phaseg-synthetic-d3d11-target/triangle.c",
			BuildScriptPath:             "tools/phaseg-synthetic-d3d11-target/build.ps1",
			OutputFileName:              "phaseg-synthetic-d3d11-triangle.exe",
			SourceLanguage:              "C",
			LanguageStandard:            "C17",
			ToolchainIdentity:           "UCRT64_GCC_16_2_0",
			CompilerVersion:             "16.2.0",
			CompilerTarget:              "x86_64-w64-mingw32",
			GraphicsAPI:                 "D3D11",
			WindowSubsystem:             "WINDOWS_GUI",
			EntryPoint:                  "wWinMain",
			SourceImplemented:           true,
			TargetExecuted:              false,
			EmbeddedShaderSource:        true,
			ExternalAssetsRequired:      false,
			NetworkRequired:             false,
			AdministratorRequired:       false,
			PersistentConfigRequired:    false,
			SkyrimOrMO2Required:         false,
			SKSERequired:                false,
			ModProfileRequired:          false,
			ProductionLoadOrderRequired: false,
			MaxRenderedFrames:           300,
			MaxRuntimeMilliseconds:      15_000,
		},
		OfflineQualification: OfflineQualification{
			CompileAndLinkRequired:             true,
			TwoFreshOutputDirectoriesRequired:  true,
			ByteIdenticalBinariesRequired:      true,
			SourceSHA256Required:               true,
			BuildScriptSHA256Required:          true,
			BinarySHA256Required:               true,
			PECOFFTimestampZeroRequired:        true,
			WarningsAsErrorsRequired:           true,
			RequiredImports:                    []string{"d3d11.dll", "d3dcompiler_47.dll", "dxgi.dll", "kernel32.dll", "user32.dll"},
			TargetLaunchProhibited:             true,
			TraceLaunchProhibited:              true,
			RuntimeCaptureProhibited:           true,
			NsightInvocationProhibited:         true,
			OutputExcludedFromRepository:       true,
			RepositoryCleanlinessRequired:      true,
			QualificationPerformedByThisCommit: false,
		},
		ResultClassifications: append([]string(nil), resultClassifications...),
		Authority: Authority{
			CurrentEffectiveRuntimeAuthority:   CurrentEffectiveRuntimeAuthority,
			ActivePolicyModified:               false,
			RuntimeActionAuthorized:            false,
			TargetExecutionAuthorized:          false,
			SyntheticTraceAuthorized:           false,
			RuntimeMeasurementAuthorized:       false,
			ProcessTerminationAuthorized:       false,
			Event182Authorized:                 false,
			Event182Allocated:                  false,
			GameOrMO2AccessAuthorized:          false,
			SKSELaunchAuthorized:               false,
			ModActivationAuthorized:            false,
			LootApplyAuthorized:                false,
			FormalProfileWriteAuthorized:       false,
			ProductionMergeAuthorized:          false,
			SourcePromotionAuthorized:          false,
			CloudAutomaticInvocationAuthorized: false,
			PublicReleaseAuthorized:            false,
		},
		NextRequiredEvidence: NextRequiredEvidence,
	}
}

func Validate(plan Plan) error {
	expected := Build()
	if !reflect.DeepEqual(plan, expected) {
		return errors.New("synthetic D3D11 target implementation and offline-qualification plan differs from the exact reviewed plan")
	}
	return nil
}
