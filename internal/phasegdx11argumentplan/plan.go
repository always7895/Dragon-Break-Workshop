package phasegdx11argumentplan

import (
	"errors"
	"fmt"
	"reflect"
)

const (
	SchemaVersion = "modops.phase-g-dx11-argument-acceptance-probe-plan.v1"
	Scope         = "DEVELOPMENT_ONLY_PHASE_G_DX11_ARGUMENT_ACCEPTANCE_PROBE_PLAN"
	Status        = "READY_FOR_SEPARATE_LOCAL_EVIDENCE_COLLECTION"

	CurrentEffectiveRuntimeAuthority = "ALL_FALSE"
	PriorDecisionStatus              = "TRACE_HELP_QUERY_BEHAVIOR_REVIEW_REQUIRED"
	PriorCapabilityStatus            = "UNKNOWN_QUERY_INCOMPLETE"
	NextEvidence                     = "EXACT_DX11_ARGUMENT_ACCEPTANCE_PROBE_EVIDENCE"
	ScriptRepositoryPath             = "scripts/development/phase_g_dx11_argument_acceptance_probe_v1.ps1"
	EvidenceFileName                 = "Skyrim-ModOps-PhaseG-DX11-ArgumentProbe-v1.json"
)

var (
	positiveArguments = []string{"profile", "--trace=dx11", "--help"}
	controlArguments  = []string{"profile", "--trace=modops-invalid-trace-token", "--help"}
	classifications   = []string{
		"DX11_ARGUMENT_ACCEPTED",
		"FILESYSTEM_SIDE_EFFECT_DETECTED",
		"IDENTITY_CONTINUITY_MISMATCH",
		"INCONCLUSIVE_PARSER_BEHAVIOR",
		"PROBE_FAILED",
	}
)

type PriorDecision struct {
	Status                                  string `json:"status"`
	IdentityContinuity                      bool   `json:"identity_continuity"`
	TraceHelpQueryCompleted                 bool   `json:"trace_help_query_completed"`
	TraceHelpExitCode                       int    `json:"trace_help_exit_code"`
	D3D11CapabilityStatus                   string `json:"d3d11_capability_status"`
	ReadyForExactArgumentAcceptancePlan     bool   `json:"ready_for_exact_argument_acceptance_plan"`
	ReadyForSyntheticTrace                  bool   `json:"ready_for_synthetic_trace"`
	ReadyForRuntimeMeasurementAuthorization bool   `json:"ready_for_runtime_measurement_authorization"`
	NextRequiredEvidence                    string `json:"next_required_evidence"`
}

type CommandSpec struct {
	Purpose                    string   `json:"purpose"`
	Arguments                  []string `json:"arguments"`
	TargetArgumentPresent      bool     `json:"target_argument_present"`
	TargetLaunchRequested      bool     `json:"target_launch_requested"`
	TraceCaptureRequested      bool     `json:"trace_capture_requested"`
	NetworkRequested           bool     `json:"network_requested"`
	AdministratorRequired      bool     `json:"administrator_required"`
	PersistRawOutput           bool     `json:"persist_raw_output"`
	RecordExitCode             bool     `json:"record_exit_code"`
	RecordOutputSHA256         bool     `json:"record_output_sha256"`
	ExactIdentityMatchRequired bool     `json:"exact_identity_match_required"`
}

type IsolationPlan struct {
	DisposableWorkspaceRequired bool `json:"disposable_workspace_required"`
	BeforeManifestRequired      bool `json:"before_manifest_required"`
	AfterManifestRequired       bool `json:"after_manifest_required"`
	NoFileDeltaRequired         bool `json:"no_file_delta_required"`
	RemoveWorkspaceAfterProof   bool `json:"remove_workspace_after_proof"`
	SingleEvidenceOutputAllowed bool `json:"single_evidence_output_allowed"`
}

type PrivacyPlan struct {
	RawCommandOutputProhibited        bool `json:"raw_command_output_prohibited"`
	AbsolutePathsProhibited           bool `json:"absolute_paths_prohibited"`
	OSAccountNamesProhibited          bool `json:"os_account_names_prohibited"`
	HostIdentityProhibited            bool `json:"host_identity_prohibited"`
	DevelopmentIdentityProhibited     bool `json:"development_identity_prohibited"`
	InstallationIdentifiersProhibited bool `json:"installation_identifiers_prohibited"`
	WorkflowIdentifiersProhibited     bool `json:"workflow_identifiers_prohibited"`
	SecretsAndEnvironmentProhibited   bool `json:"secrets_and_environment_prohibited"`
	PrivateEvidenceOnly               bool `json:"private_evidence_only"`
	NetworkTransferAuthorized         bool `json:"network_transfer_authorized"`
}

type AcceptanceRule struct {
	PositiveExitCodeMustBeZero       bool `json:"positive_exit_code_must_be_zero"`
	ControlExitCodeMustBeNonzero     bool `json:"control_exit_code_must_be_nonzero"`
	OutputHashesMustDiffer           bool `json:"output_hashes_must_differ"`
	ExactIdentityContinuityRequired  bool `json:"exact_identity_continuity_required"`
	NoFilesystemDeltaRequired        bool `json:"no_filesystem_delta_required"`
	D3D11CapabilityStillNotQualified bool `json:"d3d11_capability_still_not_qualified"`
	SyntheticTraceStillNotAuthorized bool `json:"synthetic_trace_still_not_authorized"`
	RuntimeMeasurementStillNotReady  bool `json:"runtime_measurement_still_not_ready"`
}

type Plan struct {
	SchemaVersion                    string         `json:"schema_version"`
	Scope                            string         `json:"scope"`
	Status                           string         `json:"status"`
	PriorDecision                    PriorDecision  `json:"prior_decision"`
	PositiveCommand                  CommandSpec    `json:"positive_command"`
	NegativeControlCommand           CommandSpec    `json:"negative_control_command"`
	Isolation                        IsolationPlan  `json:"isolation"`
	Privacy                          PrivacyPlan    `json:"privacy"`
	Acceptance                       AcceptanceRule `json:"acceptance"`
	ResultClassifications            []string       `json:"result_classifications"`
	ScriptRepositoryPath             string         `json:"script_repository_path"`
	EvidenceFileName                 string         `json:"evidence_file_name"`
	CurrentEffectiveRuntimeAuthority string         `json:"current_effective_runtime_authority"`
	DirectActionAuthorized           bool           `json:"direct_action_authorized"`
	ActionPerformed                  bool           `json:"action_performed"`
	SyntheticTraceAuthorized         bool           `json:"synthetic_trace_authorized"`
	RuntimeMeasurementAuthorized     bool           `json:"runtime_measurement_authorized"`
	Event182Authorized               bool           `json:"event182_authorized"`
	NextRequiredEvidence             string         `json:"next_required_evidence"`
}

func Build() Plan {
	return Plan{
		SchemaVersion: SchemaVersion,
		Scope:         Scope,
		Status:        Status,
		PriorDecision: PriorDecision{
			Status:                                  PriorDecisionStatus,
			IdentityContinuity:                      true,
			TraceHelpQueryCompleted:                 false,
			TraceHelpExitCode:                       1,
			D3D11CapabilityStatus:                   PriorCapabilityStatus,
			ReadyForExactArgumentAcceptancePlan:     true,
			ReadyForSyntheticTrace:                  false,
			ReadyForRuntimeMeasurementAuthorization: false,
			NextRequiredEvidence:                    "EXACT_DX11_ARGUMENT_ACCEPTANCE_PROBE_PLAN",
		},
		PositiveCommand:        command("DX11_CANDIDATE", positiveArguments),
		NegativeControlCommand: command("INVALID_TRACE_TOKEN_CONTROL", controlArguments),
		Isolation: IsolationPlan{
			DisposableWorkspaceRequired: true,
			BeforeManifestRequired:      true,
			AfterManifestRequired:       true,
			NoFileDeltaRequired:         true,
			RemoveWorkspaceAfterProof:   true,
			SingleEvidenceOutputAllowed: true,
		},
		Privacy: PrivacyPlan{
			RawCommandOutputProhibited:        true,
			AbsolutePathsProhibited:           true,
			OSAccountNamesProhibited:          true,
			HostIdentityProhibited:            true,
			DevelopmentIdentityProhibited:     true,
			InstallationIdentifiersProhibited: true,
			WorkflowIdentifiersProhibited:     true,
			SecretsAndEnvironmentProhibited:   true,
			PrivateEvidenceOnly:               true,
			NetworkTransferAuthorized:         false,
		},
		Acceptance: AcceptanceRule{
			PositiveExitCodeMustBeZero:       true,
			ControlExitCodeMustBeNonzero:     true,
			OutputHashesMustDiffer:           true,
			ExactIdentityContinuityRequired:  true,
			NoFilesystemDeltaRequired:        true,
			D3D11CapabilityStillNotQualified: true,
			SyntheticTraceStillNotAuthorized: true,
			RuntimeMeasurementStillNotReady:  true,
		},
		ResultClassifications:            append([]string(nil), classifications...),
		ScriptRepositoryPath:             ScriptRepositoryPath,
		EvidenceFileName:                 EvidenceFileName,
		CurrentEffectiveRuntimeAuthority: CurrentEffectiveRuntimeAuthority,
		DirectActionAuthorized:           false,
		ActionPerformed:                  false,
		SyntheticTraceAuthorized:         false,
		RuntimeMeasurementAuthorized:     false,
		Event182Authorized:               false,
		NextRequiredEvidence:             NextEvidence,
	}
}

func Validate(plan Plan) error {
	expected := Build()
	if !reflect.DeepEqual(plan, expected) {
		return errors.New("DX11 argument-acceptance probe plan differs from the exact reviewed plan")
	}
	if len(plan.PositiveCommand.Arguments) != 3 || len(plan.NegativeControlCommand.Arguments) != 3 {
		return fmt.Errorf("command argument cardinality drifted")
	}
	return nil
}

func command(purpose string, arguments []string) CommandSpec {
	return CommandSpec{
		Purpose:                    purpose,
		Arguments:                  append([]string(nil), arguments...),
		TargetArgumentPresent:      false,
		TargetLaunchRequested:      false,
		TraceCaptureRequested:      false,
		NetworkRequested:           false,
		AdministratorRequired:      false,
		PersistRawOutput:           false,
		RecordExitCode:             true,
		RecordOutputSHA256:         true,
		ExactIdentityMatchRequired: true,
	}
}
