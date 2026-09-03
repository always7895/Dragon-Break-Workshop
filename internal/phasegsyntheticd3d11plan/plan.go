package phasegsyntheticd3d11plan

import (
	"errors"
	"reflect"
)

const (
	SchemaVersion = "modops.phase-g-synthetic-d3d11-trace-capability-proof-plan.v1"
	Scope         = "DEVELOPMENT_ONLY_PHASE_G_SYNTHETIC_D3D11_TRACE_CAPABILITY_PROOF_PLAN_V1"
	Status        = "READY_FOR_SYNTHETIC_TARGET_IMPLEMENTATION"

	PriorDecisionStatus              = "INCONCLUSIVE_PARSER_BEHAVIOR_ADMITTED"
	CurrentEffectiveRuntimeAuthority = "ALL_FALSE"
	NextRequiredEvidence             = "SYNTHETIC_D3D11_TARGET_IMPLEMENTATION_AND_OFFLINE_QUALIFICATION"
)

var resultClassifications = []string{
	"READY_FOR_SEPARATE_AUTHORIZATION",
	"BLOCKED_MISSING_SYNTHETIC_TARGET",
	"BLOCKED_IDENTITY_MISMATCH",
	"BLOCKED_TRACE_OUTPUT_CONTRACT_INCOMPLETE",
	"BLOCKED_PRIVACY_BOUNDARY_INCOMPLETE",
	"BLOCKED_CLEANUP_PROOF_INCOMPLETE",
}

type PriorDecision struct {
	Status                              string `json:"status"`
	ParserDiscriminationProven          bool   `json:"parser_discrimination_proven"`
	DX11ArgumentAcceptanceProven        bool   `json:"dx11_argument_acceptance_proven"`
	D3D11CapabilityQualified            bool   `json:"d3d11_capability_qualified"`
	ReadyForSyntheticCapabilityPlan     bool   `json:"ready_for_synthetic_capability_proof_plan"`
	ReadyForSyntheticTraceExecution     bool   `json:"ready_for_synthetic_trace_execution"`
	ReadyForRuntimeMeasurementAuthority bool   `json:"ready_for_runtime_measurement_authorization"`
}

type TargetRequirements struct {
	Kind                          string `json:"kind"`
	ImplementationStatus          string `json:"implementation_status"`
	PurposeBuilt                  bool   `json:"purpose_built"`
	Benign                        bool   `json:"benign"`
	SourceLanguage                string `json:"source_language"`
	PinnedAttestedToolchain       string `json:"pinned_attested_toolchain"`
	ReproducibleBuildRequired     bool   `json:"reproducible_build_required"`
	SourceSHA256Required          bool   `json:"source_sha256_required"`
	BinarySHA256Required          bool   `json:"binary_sha256_required"`
	NoExternalAssets              bool   `json:"no_external_assets"`
	NoNetwork                     bool   `json:"no_network"`
	NoAdministrator               bool   `json:"no_administrator"`
	NoPersistentConfiguration     bool   `json:"no_persistent_configuration"`
	SkyrimOrMO2Prohibited         bool   `json:"skyrim_or_mo2_prohibited"`
	SKSEProhibited                bool   `json:"skse_prohibited"`
	ModProfileProhibited          bool   `json:"mod_profile_prohibited"`
	ProductionLoadOrderProhibited bool   `json:"production_load_order_prohibited"`
	MaxRuntimeMilliseconds        uint64 `json:"max_runtime_milliseconds"`
	MaxRenderedFrames             uint64 `json:"max_rendered_frames"`
}

type ToolRequirements struct {
	ExactAdmittedIdentityRequired       bool `json:"exact_admitted_identity_required"`
	ExecutableSHA256Required            bool `json:"executable_sha256_required"`
	DistributionManifestSHA256Required  bool `json:"distribution_manifest_sha256_required"`
	SignerCertificateSHA256Required     bool `json:"signer_certificate_sha256_required"`
	CLIVersionRequired                  bool `json:"cli_version_required"`
	IdentityRecheckImmediatelyBeforeRun bool `json:"identity_recheck_immediately_before_run"`
	InstallationOrUpdateAuthorized      bool `json:"installation_or_update_authorized"`
}

type TraceRequirements struct {
	Selector                            string   `json:"selector"`
	RequiredArguments                   []string `json:"required_arguments"`
	TargetArgumentRequired              bool     `json:"target_argument_required"`
	PrivateOutputRequired               bool     `json:"private_output_required"`
	FreshEmptyOutputDirectory           bool     `json:"fresh_empty_output_directory"`
	RawTraceExcludedFromRepository      bool     `json:"raw_trace_excluded_from_repository"`
	BoundedDurationRequired             bool     `json:"bounded_duration_required"`
	MaxTraceMilliseconds                uint64   `json:"max_trace_milliseconds"`
	ExpectedOutputExtensions            []string `json:"expected_output_extensions"`
	TraceOutputSHA256Required           bool     `json:"trace_output_sha256_required"`
	SemanticAttestationRequired         bool     `json:"semantic_attestation_required"`
	D3D11APIEventsRequired              bool     `json:"d3d11_api_events_required"`
	DrawCallCountProvenByThisStep       bool     `json:"draw_call_count_proven_by_this_step"`
	ShaderCompileTimingProvenByThisStep bool     `json:"shader_compile_timing_proven_by_this_step"`
}

type IsolationRequirements struct {
	DisposableWorkspaceRequired    bool `json:"disposable_workspace_required"`
	BeforeManifestRequired         bool `json:"before_manifest_required"`
	AfterManifestRequired          bool `json:"after_manifest_required"`
	OnlyDeclaredOutputDeltaAllowed bool `json:"only_declared_output_delta_allowed"`
	NoDriverOrConfigMutation       bool `json:"no_driver_or_config_mutation"`
	NoShaderInjection              bool `json:"no_shader_injection"`
	NoSaveOrCosaveWrite            bool `json:"no_save_or_cosave_write"`
	CleanupRequired                bool `json:"cleanup_required"`
	CleanupProofRequired           bool `json:"cleanup_proof_required"`
	ProcessTerminationMayBeNeeded  bool `json:"process_termination_may_be_needed"`
	ProcessTerminationAuthorized   bool `json:"process_termination_authorized"`
}

type EvidenceRequirements struct {
	TargetSourceAndBinaryBindings bool `json:"target_source_and_binary_bindings"`
	ToolIdentityBinding           bool `json:"tool_identity_binding"`
	ExactArgumentsBinding         bool `json:"exact_arguments_binding"`
	StartAndEndTimestamps         bool `json:"start_and_end_timestamps"`
	ExitCodes                     bool `json:"exit_codes"`
	TraceOutputManifest           bool `json:"trace_output_manifest"`
	D3D11EventCount               bool `json:"d3d11_event_count"`
	NoMutationAttestation         bool `json:"no_mutation_attestation"`
	CleanupAttestation            bool `json:"cleanup_attestation"`
	PrivacyScrub                  bool `json:"privacy_scrub"`
	ExactEvidenceByteBinding      bool `json:"exact_evidence_byte_binding"`
}

type PrivacyRequirements struct {
	AbsolutePathsProhibited           bool `json:"absolute_paths_prohibited"`
	OSAccountNamesProhibited          bool `json:"os_account_names_prohibited"`
	HostIdentityProhibited            bool `json:"host_identity_prohibited"`
	DevelopmentIdentityProhibited     bool `json:"development_identity_prohibited"`
	InstallationIdentifiersProhibited bool `json:"installation_identifiers_prohibited"`
	WorkflowIdentifiersProhibited     bool `json:"workflow_identifiers_prohibited"`
	SecretsAndEnvironmentProhibited   bool `json:"secrets_and_environment_prohibited"`
	RawTracePrivateOnly               bool `json:"raw_trace_private_only"`
	NetworkTransferAuthorized         bool `json:"network_transfer_authorized"`
}

type Authority struct {
	CurrentEffectiveRuntimeAuthority   string `json:"current_effective_runtime_authority"`
	ActivePolicyModified               bool   `json:"active_policy_modified"`
	TargetImplemented                  bool   `json:"target_implemented"`
	TargetExecuted                     bool   `json:"target_executed"`
	TraceExecuted                      bool   `json:"trace_executed"`
	RuntimeActionAuthorized            bool   `json:"runtime_action_authorized"`
	SyntheticTraceAuthorized           bool   `json:"synthetic_trace_authorized"`
	RuntimeMeasurementAuthorized       bool   `json:"runtime_measurement_authorized"`
	Event182Authorized                 bool   `json:"event182_authorized"`
	ModActivationAuthorized            bool   `json:"mod_activation_authorized"`
	LootApplyAuthorized                bool   `json:"loot_apply_authorized"`
	FormalProfileWriteAuthorized       bool   `json:"formal_profile_write_authorized"`
	ProductionMergeAuthorized          bool   `json:"production_merge_authorized"`
	SourcePromotionAuthorized          bool   `json:"source_promotion_authorized"`
	CloudAutomaticInvocationAuthorized bool   `json:"cloud_automatic_invocation_authorized"`
	PublicReleaseAuthorized            bool   `json:"public_release_authorized"`
}

type Plan struct {
	SchemaVersion         string                `json:"schema_version"`
	Scope                 string                `json:"scope"`
	Status                string                `json:"status"`
	PriorDecision         PriorDecision         `json:"prior_decision"`
	Target                TargetRequirements    `json:"target"`
	Tool                  ToolRequirements      `json:"tool"`
	Trace                 TraceRequirements     `json:"trace"`
	Isolation             IsolationRequirements `json:"isolation"`
	Evidence              EvidenceRequirements  `json:"evidence"`
	Privacy               PrivacyRequirements   `json:"privacy"`
	ResultClassifications []string              `json:"result_classifications"`
	Authority             Authority             `json:"authority"`
	NextRequiredEvidence  string                `json:"next_required_evidence"`
}

func Build() Plan {
	return Plan{
		SchemaVersion: SchemaVersion,
		Scope:         Scope,
		Status:        Status,
		PriorDecision: PriorDecision{
			Status:                              PriorDecisionStatus,
			ParserDiscriminationProven:          false,
			DX11ArgumentAcceptanceProven:        false,
			D3D11CapabilityQualified:            false,
			ReadyForSyntheticCapabilityPlan:     true,
			ReadyForSyntheticTraceExecution:     false,
			ReadyForRuntimeMeasurementAuthority: false,
		},
		Target: TargetRequirements{
			Kind:                          "PURPOSE_BUILT_BENIGN_D3D11_TRIANGLE",
			ImplementationStatus:          "REQUIRED_NOT_IMPLEMENTED",
			PurposeBuilt:                  true,
			Benign:                        true,
			SourceLanguage:                "C",
			PinnedAttestedToolchain:       "UCRT64_GCC_16_2_0",
			ReproducibleBuildRequired:     true,
			SourceSHA256Required:          true,
			BinarySHA256Required:          true,
			NoExternalAssets:              true,
			NoNetwork:                     true,
			NoAdministrator:               true,
			NoPersistentConfiguration:     true,
			SkyrimOrMO2Prohibited:         true,
			SKSEProhibited:                true,
			ModProfileProhibited:          true,
			ProductionLoadOrderProhibited: true,
			MaxRuntimeMilliseconds:        15_000,
			MaxRenderedFrames:             300,
		},
		Tool: ToolRequirements{
			ExactAdmittedIdentityRequired:       true,
			ExecutableSHA256Required:            true,
			DistributionManifestSHA256Required:  true,
			SignerCertificateSHA256Required:     true,
			CLIVersionRequired:                  true,
			IdentityRecheckImmediatelyBeforeRun: true,
			InstallationOrUpdateAuthorized:      false,
		},
		Trace: TraceRequirements{
			Selector:                            "dx11",
			RequiredArguments:                   []string{"profile", "--trace=dx11", "--output=<PRIVATE_OUTPUT_STEM>", "--force-overwrite=false", "--duration=15", "--kill=none", "--wait=all", "--", "<SYNTHETIC_TARGET>"},
			TargetArgumentRequired:              true,
			PrivateOutputRequired:               true,
			FreshEmptyOutputDirectory:           true,
			RawTraceExcludedFromRepository:      true,
			BoundedDurationRequired:             true,
			MaxTraceMilliseconds:                15_000,
			ExpectedOutputExtensions:            []string{".nsys-rep"},
			TraceOutputSHA256Required:           true,
			SemanticAttestationRequired:         true,
			D3D11APIEventsRequired:              true,
			DrawCallCountProvenByThisStep:       false,
			ShaderCompileTimingProvenByThisStep: false,
		},
		Isolation: IsolationRequirements{
			DisposableWorkspaceRequired:    true,
			BeforeManifestRequired:         true,
			AfterManifestRequired:          true,
			OnlyDeclaredOutputDeltaAllowed: true,
			NoDriverOrConfigMutation:       true,
			NoShaderInjection:              true,
			NoSaveOrCosaveWrite:            true,
			CleanupRequired:                true,
			CleanupProofRequired:           true,
			ProcessTerminationMayBeNeeded:  true,
			ProcessTerminationAuthorized:   false,
		},
		Evidence: EvidenceRequirements{
			TargetSourceAndBinaryBindings: true,
			ToolIdentityBinding:           true,
			ExactArgumentsBinding:         true,
			StartAndEndTimestamps:         true,
			ExitCodes:                     true,
			TraceOutputManifest:           true,
			D3D11EventCount:               true,
			NoMutationAttestation:         true,
			CleanupAttestation:            true,
			PrivacyScrub:                  true,
			ExactEvidenceByteBinding:      true,
		},
		Privacy: PrivacyRequirements{
			AbsolutePathsProhibited:           true,
			OSAccountNamesProhibited:          true,
			HostIdentityProhibited:            true,
			DevelopmentIdentityProhibited:     true,
			InstallationIdentifiersProhibited: true,
			WorkflowIdentifiersProhibited:     true,
			SecretsAndEnvironmentProhibited:   true,
			RawTracePrivateOnly:               true,
			NetworkTransferAuthorized:         false,
		},
		ResultClassifications: append([]string(nil), resultClassifications...),
		Authority: Authority{
			CurrentEffectiveRuntimeAuthority:   CurrentEffectiveRuntimeAuthority,
			ActivePolicyModified:               false,
			TargetImplemented:                  false,
			TargetExecuted:                     false,
			TraceExecuted:                      false,
			RuntimeActionAuthorized:            false,
			SyntheticTraceAuthorized:           false,
			RuntimeMeasurementAuthorized:       false,
			Event182Authorized:                 false,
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
		return errors.New("synthetic D3D11 capability-proof plan differs from the exact reviewed plan")
	}
	return nil
}
