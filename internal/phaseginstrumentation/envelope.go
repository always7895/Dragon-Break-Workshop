package phaseginstrumentation

import (
	"errors"
	"fmt"
	"regexp"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/effectiveauthority"
)

const (
	SchemaVersion = "modops.post-event181-phase-g-instrumentation-authority-envelope.v1"

	TargetGraphicsAPI = "D3D11"

	SignalDrawCallCount        = "DRAW_CALL_COUNT"
	SignalShaderCompileTime    = "SHADER_COMPILE_DURATION"
	DrawCallEvidenceNonProxy   = "API_EVENT_COUNT_NON_PROXY"
	ShaderTimeEvidenceNonProxy = "DRIVER_OR_RUNTIME_COMPILE_DURATION_NON_PROXY"

	StageNone         = "NONE"
	StageInstallation = "TOOL_INSTALLATION"
	StageMeasurement  = "PHASE_G_RUNTIME_MEASUREMENT"

	StatusCurrentPolicyClosed          = "CURRENT_POLICY_ALL_FALSE"
	StatusToolInstallationRequired     = "TOOL_INSTALLATION_AUTHORIZATION_REQUIRED"
	StatusCapabilityEvidenceIncomplete = "CAPABILITY_EVIDENCE_INCOMPLETE_FAIL_CLOSED"
	StatusReadyForMeasurementGate      = "READY_FOR_SEPARATE_RUNTIME_MEASUREMENT_AUTHORIZATION"
	StatusInstallationEnvelopeActive   = "EXACT_INSTALLATION_POLICY_CEILING_OPEN"
	StatusMeasurementEnvelopeActive    = "EXACT_MEASUREMENT_POLICY_CEILING_OPEN"
)

var (
	opaqueIDPattern = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_.-]{11,127}$`)
	versionPattern  = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._+()-]{0,63}$`)
	shaPattern      = regexp.MustCompile(`^[0-9A-F]{64}$`)
)

// ToolCapability is sanitized capability evidence for one exact graphics
// instrumentation tool. It deliberately carries no local path, account, host,
// repository, run, job, artifact, or installation identity.
type ToolCapability struct {
	Installed                      bool   `json:"installed"`
	ToolID                         string `json:"tool_id"`
	Version                        string `json:"version"`
	ExecutableSHA256               string `json:"executable_sha256"`
	DistributionSHA256             string `json:"distribution_sha256"`
	ProvenanceSHA256               string `json:"provenance_sha256"`
	TargetAPI                      string `json:"target_api"`
	DrawCallCountEvidence          string `json:"draw_call_count_evidence"`
	ShaderCompileDurationEvidence  string `json:"shader_compile_duration_evidence"`
	OutputByteBindingSupported     bool   `json:"output_byte_binding_supported"`
	PrivacyScrubSupported          bool   `json:"privacy_scrub_supported"`
	NoPersistentSystemMutation     bool   `json:"no_persistent_system_mutation"`
	NoConfigOrDriverMutation       bool   `json:"no_config_or_driver_mutation"`
	NoShaderOrPostprocessInjection bool   `json:"no_shader_or_postprocess_injection"`
}

type CapabilityAssessment struct {
	Status                                  string   `json:"status"`
	ReadyForRuntimeMeasurementAuthorization bool     `json:"ready_for_runtime_measurement_authorization"`
	MissingRequirements                     []string `json:"missing_requirements"`
}

type Envelope struct {
	SchemaVersion                     string                      `json:"schema_version"`
	DevelopmentOnly                   bool                        `json:"development_only"`
	PhaseGRuntimeStatus               string                      `json:"phase_g_runtime_status"`
	TargetAPI                         string                      `json:"target_api"`
	RequiredSignals                   []string                    `json:"required_signals"`
	Capability                        CapabilityAssessment        `json:"capability"`
	CurrentPolicyAllFalse             bool                        `json:"current_policy_all_false"`
	CurrentStage                      string                      `json:"current_stage"`
	Status                            string                      `json:"status"`
	InstallationPolicyCeilingOpen     bool                        `json:"installation_policy_ceiling_open"`
	MeasurementPolicyCeilingOpen      bool                        `json:"measurement_policy_ceiling_open"`
	DirectActionAuthorized            bool                        `json:"direct_action_authorized"`
	ActionPerformed                   bool                        `json:"action_performed"`
	Event182Authorized                bool                        `json:"event182_authorized"`
	InstallationBoundary              effectiveauthority.Boundary `json:"installation_boundary"`
	MeasurementBoundary               effectiveauthority.Boundary `json:"measurement_boundary"`
	SeparateFreshAuthorizationNeeded  bool                        `json:"separate_fresh_authorization_needed"`
	SeparateExecutionGateRequired     bool                        `json:"separate_execution_gate_required"`
	SeparateExecutorOrInvokerRequired bool                        `json:"separate_executor_or_invoker_required"`
}

// RequiredSignals returns a defensive copy of the exact unresolved Phase G
// instrumentation signals.
func RequiredSignals() []string {
	return []string{SignalDrawCallCount, SignalShaderCompileTime}
}

// InstallationBoundary returns the exact least-privilege active-policy mask
// for installing one pinned, verified instrumentation tool into an isolated
// managed workspace. It does not authorize any Game, MO2, SKSE, runtime,
// capture, input, MOD, load-order, production, cloud, or public-release action.
func InstallationBoundary() effectiveauthority.Boundary {
	return effectiveauthority.Boundary{
		FilesystemMutationAuthorized:             true,
		InstallationAuthorized:                   true,
		OperationalCapacityConsumptionAuthorized: true,
	}
}

// MeasurementBoundary returns the exact least-privilege active-policy mask for
// an isolated Phase G runtime measurement. Filesystem mutation is limited by
// the surrounding contract to private capture/evidence output. Installation,
// configuration/driver writes, save writes, shader injection, MOD operations,
// load-order changes, Event182, production, cloud, and release remain closed.
func MeasurementBoundary() effectiveauthority.Boundary {
	return effectiveauthority.Boundary{
		FilesystemMutationAuthorized:             true,
		GameOrMO2AccessAuthorized:                true,
		GameOrMO2ExecutionAuthorized:             true,
		OperationalCapacityConsumptionAuthorized: true,
		ProcessTerminationAuthorized:             true,
		RuntimeActionAuthorized:                  true,
		RuntimeCaptureAuthorized:                 true,
		RuntimeInputAuthorized:                   true,
		RuntimeLaunchAuthorized:                  true,
		RuntimeOperationalExecutionAuthorized:    true,
		SKSELaunchAuthorized:                     true,
	}
}

// ValidateExactBoundary rejects both missing authority and authority widening.
func ValidateExactBoundary(stage string, proposed effectiveauthority.Boundary) error {
	var want effectiveauthority.Boundary
	switch stage {
	case StageInstallation:
		want = InstallationBoundary()
	case StageMeasurement:
		want = MeasurementBoundary()
	default:
		return fmt.Errorf("unknown authority-envelope stage %q", stage)
	}
	if proposed != want {
		return fmt.Errorf("proposed %s authority is not the exact least-privilege boundary", stage)
	}
	return nil
}

// AssessCapability requires exact, privacy-safe, byte-bound, D3D11-specific,
// non-proxy evidence for both draw-call count and shader compilation duration.
func AssessCapability(capability ToolCapability) (CapabilityAssessment, error) {
	if !capability.Installed {
		return CapabilityAssessment{
			Status:              StatusToolInstallationRequired,
			MissingRequirements: []string{"TOOL_NOT_INSTALLED"},
		}, nil
	}
	if !validOpaqueID(capability.ToolID) {
		return CapabilityAssessment{}, errors.New("tool identity is invalid or path-like")
	}
	if !versionPattern.MatchString(capability.Version) {
		return CapabilityAssessment{}, errors.New("tool version identity is invalid")
	}
	for _, identity := range []struct {
		name  string
		value string
	}{
		{name: "distribution", value: capability.DistributionSHA256},
		{name: "executable", value: capability.ExecutableSHA256},
		{name: "provenance", value: capability.ProvenanceSHA256},
	} {
		if !shaPattern.MatchString(identity.value) {
			return CapabilityAssessment{}, fmt.Errorf("%s SHA-256 identity is invalid", identity.name)
		}
	}
	if capability.ExecutableSHA256 == capability.DistributionSHA256 || capability.ExecutableSHA256 == capability.ProvenanceSHA256 || capability.DistributionSHA256 == capability.ProvenanceSHA256 {
		return CapabilityAssessment{}, errors.New("tool byte and provenance identities must be distinct")
	}

	missing := make([]string, 0, 8)
	if capability.TargetAPI != TargetGraphicsAPI {
		missing = append(missing, "D3D11_TARGET_SUPPORT")
	}
	if capability.DrawCallCountEvidence != DrawCallEvidenceNonProxy {
		missing = append(missing, "DRAW_CALL_COUNT_NON_PROXY")
	}
	if capability.ShaderCompileDurationEvidence != ShaderTimeEvidenceNonProxy {
		missing = append(missing, "SHADER_COMPILE_DURATION_NON_PROXY")
	}
	if !capability.OutputByteBindingSupported {
		missing = append(missing, "OUTPUT_BYTE_BINDING")
	}
	if !capability.PrivacyScrubSupported {
		missing = append(missing, "PRIVACY_SCRUB")
	}
	if !capability.NoPersistentSystemMutation {
		missing = append(missing, "NO_PERSISTENT_SYSTEM_MUTATION")
	}
	if !capability.NoConfigOrDriverMutation {
		missing = append(missing, "NO_CONFIG_OR_DRIVER_MUTATION")
	}
	if !capability.NoShaderOrPostprocessInjection {
		missing = append(missing, "NO_SHADER_OR_POSTPROCESS_INJECTION")
	}
	sort.Strings(missing)
	if len(missing) != 0 {
		return CapabilityAssessment{
			Status:              StatusCapabilityEvidenceIncomplete,
			MissingRequirements: missing,
		}, nil
	}
	return CapabilityAssessment{
		Status:                                  StatusReadyForMeasurementGate,
		ReadyForRuntimeMeasurementAuthorization: true,
		MissingRequirements:                     []string{},
	}, nil
}

// BuildEnvelope evaluates only policy and capability eligibility. It never
// launches or installs a tool and never performs runtime work.
func BuildEnvelope(activePolicy effectiveauthority.Boundary, capability ToolCapability) (Envelope, error) {
	assessment, err := AssessCapability(capability)
	if err != nil {
		return Envelope{}, err
	}
	envelope := Envelope{
		SchemaVersion:                     SchemaVersion,
		DevelopmentOnly:                   true,
		PhaseGRuntimeStatus:               "PARTIAL_PASS_FAIL_CLOSED_BUDGET_INSTRUMENTATION_GAP",
		TargetAPI:                         TargetGraphicsAPI,
		RequiredSignals:                   RequiredSignals(),
		Capability:                        assessment,
		CurrentPolicyAllFalse:             effectiveauthority.AllFalse(activePolicy),
		CurrentStage:                      StageNone,
		Status:                            StatusCurrentPolicyClosed,
		InstallationPolicyCeilingOpen:     false,
		MeasurementPolicyCeilingOpen:      false,
		DirectActionAuthorized:            false,
		ActionPerformed:                   false,
		Event182Authorized:                false,
		InstallationBoundary:              InstallationBoundary(),
		MeasurementBoundary:               MeasurementBoundary(),
		SeparateFreshAuthorizationNeeded:  true,
		SeparateExecutionGateRequired:     true,
		SeparateExecutorOrInvokerRequired: true,
	}
	if effectiveauthority.AllFalse(activePolicy) {
		return envelope, nil
	}
	if activePolicy == InstallationBoundary() {
		if capability.Installed {
			return Envelope{}, errors.New("installation envelope cannot remain active for an already installed capability")
		}
		envelope.CurrentPolicyAllFalse = false
		envelope.CurrentStage = StageInstallation
		envelope.Status = StatusInstallationEnvelopeActive
		envelope.InstallationPolicyCeilingOpen = true
		return envelope, nil
	}
	if activePolicy == MeasurementBoundary() {
		if !assessment.ReadyForRuntimeMeasurementAuthorization {
			return Envelope{}, errors.New("measurement envelope requires complete non-proxy capability evidence")
		}
		envelope.CurrentPolicyAllFalse = false
		envelope.CurrentStage = StageMeasurement
		envelope.Status = StatusMeasurementEnvelopeActive
		envelope.MeasurementPolicyCeilingOpen = true
		return envelope, nil
	}
	return Envelope{}, errors.New("active policy is neither closed nor an exact admitted Phase G instrumentation envelope")
}

func validOpaqueID(value string) bool {
	if !opaqueIDPattern.MatchString(value) {
		return false
	}
	lower := strings.ToLower(value)
	for _, forbidden := range []string{"github", "users", "serviceprofiles", "runner", "profile", "installation", ":\\", ":/", "\\", "/"} {
		if strings.Contains(lower, forbidden) {
			return false
		}
	}
	return true
}
