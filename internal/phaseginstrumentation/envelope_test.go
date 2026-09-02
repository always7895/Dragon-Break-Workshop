package phaseginstrumentation

import (
	"reflect"
	"testing"

	"skyrimmodops/supervisor/internal/effectiveauthority"
)

func TestPhaseGInstrumentationAuthorityEnvelopeCurrentPolicyClosesAllAction(t *testing.T) {
	envelope, err := BuildEnvelope(effectiveauthority.Boundary{}, ToolCapability{})
	if err != nil {
		t.Fatal(err)
	}
	if envelope.Status != StatusCurrentPolicyClosed || !envelope.CurrentPolicyAllFalse || envelope.CurrentStage != StageNone {
		t.Fatalf("unexpected closed-policy envelope: %+v", envelope)
	}
	if envelope.InstallationPolicyCeilingOpen || envelope.MeasurementPolicyCeilingOpen || envelope.DirectActionAuthorized || envelope.ActionPerformed || envelope.Event182Authorized {
		t.Fatal("all-false policy authorized an action")
	}
	if !reflect.DeepEqual(envelope.RequiredSignals, []string{SignalDrawCallCount, SignalShaderCompileTime}) {
		t.Fatal("required signal set drifted")
	}
}

func TestPhaseGInstrumentationAuthorityEnvelopeExactInstallationBoundary(t *testing.T) {
	boundary := InstallationBoundary()
	if err := ValidateExactBoundary(StageInstallation, boundary); err != nil {
		t.Fatal(err)
	}
	if !boundary.InstallationAuthorized || !boundary.FilesystemMutationAuthorized || !boundary.OperationalCapacityConsumptionAuthorized {
		t.Fatal("installation boundary is incomplete")
	}
	if boundary.GameOrMO2AccessAuthorized || boundary.GameOrMO2ExecutionAuthorized || boundary.RuntimeActionAuthorized || boundary.RuntimeCaptureAuthorized || boundary.RuntimeInputAuthorized || boundary.RuntimeLaunchAuthorized || boundary.RuntimeOperationalExecutionAuthorized || boundary.SKSELaunchAuthorized || boundary.ProcessTerminationAuthorized {
		t.Fatal("installation boundary widened into runtime authority")
	}
	if boundary.ModActivationAuthorized || boundary.LootOrLoadOrderApplyAuthorized || boundary.ConfigOrDriverWriteAuthorized || boundary.SaveOrCosaveWriteAuthorized || boundary.ShaderOrPostprocessInjectionAuthorized || boundary.Event182Authorized || boundary.FormalProfileWriteAuthorized || boundary.ProductionMergeAuthorized || boundary.PublicReleaseAuthorized || boundary.SourcePromotionAuthorized || boundary.CloudAutomaticInvocationAuthorized {
		t.Fatal("installation boundary opened a prohibited action")
	}
	envelope, err := BuildEnvelope(boundary, ToolCapability{})
	if err != nil {
		t.Fatal(err)
	}
	if envelope.Status != StatusInstallationEnvelopeActive || !envelope.InstallationPolicyCeilingOpen || envelope.MeasurementPolicyCeilingOpen || envelope.DirectActionAuthorized || envelope.ActionPerformed {
		t.Fatal("exact installation envelope classification drifted")
	}
}

func TestPhaseGInstrumentationAuthorityEnvelopeExactMeasurementBoundary(t *testing.T) {
	boundary := MeasurementBoundary()
	if err := ValidateExactBoundary(StageMeasurement, boundary); err != nil {
		t.Fatal(err)
	}
	for name, open := range map[string]bool{
		"filesystem":          boundary.FilesystemMutationAuthorized,
		"game_access":         boundary.GameOrMO2AccessAuthorized,
		"game_execution":      boundary.GameOrMO2ExecutionAuthorized,
		"capacity":            boundary.OperationalCapacityConsumptionAuthorized,
		"termination":         boundary.ProcessTerminationAuthorized,
		"runtime_action":      boundary.RuntimeActionAuthorized,
		"runtime_capture":     boundary.RuntimeCaptureAuthorized,
		"runtime_input":       boundary.RuntimeInputAuthorized,
		"runtime_launch":      boundary.RuntimeLaunchAuthorized,
		"runtime_operational": boundary.RuntimeOperationalExecutionAuthorized,
		"skse_launch":         boundary.SKSELaunchAuthorized,
	} {
		if !open {
			t.Fatalf("measurement boundary is missing %s", name)
		}
	}
	if boundary.InstallationAuthorized || boundary.ConfigOrDriverWriteAuthorized || boundary.SaveOrCosaveWriteAuthorized || boundary.ShaderOrPostprocessInjectionAuthorized || boundary.ModActivationAuthorized || boundary.AutomaticModDeletionAuthorized || boundary.LootOrLoadOrderApplyAuthorized || boundary.Event182Authorized || boundary.FormalProfileWriteAuthorized || boundary.ProductionMergeAuthorized || boundary.PublicReleaseAuthorized || boundary.SourcePromotionAuthorized || boundary.CloudAutomaticInvocationAuthorized {
		t.Fatal("measurement boundary opened a prohibited action")
	}
	envelope, err := BuildEnvelope(boundary, completeCapability())
	if err != nil {
		t.Fatal(err)
	}
	if envelope.Status != StatusMeasurementEnvelopeActive || !envelope.MeasurementPolicyCeilingOpen || envelope.InstallationPolicyCeilingOpen || envelope.DirectActionAuthorized || envelope.ActionPerformed || envelope.Event182Authorized {
		t.Fatal("exact measurement envelope classification drifted")
	}
}

func TestPhaseGInstrumentationAuthorityEnvelopeRejectsMissingAndWidenedAuthority(t *testing.T) {
	missing := MeasurementBoundary()
	missing.RuntimeCaptureAuthorized = false
	if err := ValidateExactBoundary(StageMeasurement, missing); err == nil {
		t.Fatal("missing measurement authority did not fail closed")
	}
	widened := MeasurementBoundary()
	widened.ModActivationAuthorized = true
	if err := ValidateExactBoundary(StageMeasurement, widened); err == nil {
		t.Fatal("widened measurement authority did not fail closed")
	}
	installWidened := InstallationBoundary()
	installWidened.GameOrMO2AccessAuthorized = true
	if err := ValidateExactBoundary(StageInstallation, installWidened); err == nil {
		t.Fatal("widened installation authority did not fail closed")
	}
	if err := ValidateExactBoundary("UNKNOWN", effectiveauthority.Boundary{}); err == nil {
		t.Fatal("unknown stage did not fail closed")
	}
	if _, err := BuildEnvelope(widened, completeCapability()); err == nil {
		t.Fatal("unrecognized active policy did not fail closed")
	}
}

func TestPhaseGInstrumentationCapabilityRequiresBothNonProxySignals(t *testing.T) {
	capability := completeCapability()
	capability.ShaderCompileDurationEvidence = "CACHE_WARMUP_DELTA_PROXY"
	assessment, err := AssessCapability(capability)
	if err != nil {
		t.Fatal(err)
	}
	if assessment.ReadyForRuntimeMeasurementAuthorization || assessment.Status != StatusCapabilityEvidenceIncomplete {
		t.Fatal("proxy shader timing was accepted")
	}
	if !contains(assessment.MissingRequirements, "SHADER_COMPILE_DURATION_NON_PROXY") {
		t.Fatal("missing non-proxy shader timing was not reported")
	}
	if _, err := BuildEnvelope(MeasurementBoundary(), capability); err == nil {
		t.Fatal("measurement authority accepted incomplete capability evidence")
	}

	capability = completeCapability()
	capability.TargetAPI = "D3D12"
	assessment, err = AssessCapability(capability)
	if err != nil {
		t.Fatal(err)
	}
	if assessment.ReadyForRuntimeMeasurementAuthorization || !contains(assessment.MissingRequirements, "D3D11_TARGET_SUPPORT") {
		t.Fatal("D3D12-only capability was accepted for D3D11")
	}
}

func TestPhaseGInstrumentationCapabilityCompleteAndDeterministic(t *testing.T) {
	capability := completeCapability()
	first, err := AssessCapability(capability)
	if err != nil {
		t.Fatal(err)
	}
	second, err := AssessCapability(capability)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) || !first.ReadyForRuntimeMeasurementAuthorization || first.Status != StatusReadyForMeasurementGate || len(first.MissingRequirements) != 0 {
		t.Fatalf("complete capability did not classify deterministically: %+v %+v", first, second)
	}
}

func TestPhaseGInstrumentationCapabilityRejectsMalformedIdentity(t *testing.T) {
	capability := completeCapability()
	capability.ToolID = `C:\private\tool.exe`
	if _, err := AssessCapability(capability); err == nil {
		t.Fatal("path-like tool identity was accepted")
	}
	capability = completeCapability()
	capability.ExecutableSHA256 = capability.DistributionSHA256
	if _, err := AssessCapability(capability); err == nil {
		t.Fatal("reused byte identity was accepted")
	}
}

func completeCapability() ToolCapability {
	return ToolCapability{
		Installed:                      true,
		ToolID:                         "graphics-instrumentation-tool-v1",
		Version:                        "1.2.3",
		ExecutableSHA256:               repeatHex("A"),
		DistributionSHA256:             repeatHex("B"),
		ProvenanceSHA256:               repeatHex("C"),
		TargetAPI:                      TargetGraphicsAPI,
		DrawCallCountEvidence:          DrawCallEvidenceNonProxy,
		ShaderCompileDurationEvidence:  ShaderTimeEvidenceNonProxy,
		OutputByteBindingSupported:     true,
		PrivacyScrubSupported:          true,
		NoPersistentSystemMutation:     true,
		NoConfigOrDriverMutation:       true,
		NoShaderOrPostprocessInjection: true,
	}
}

func repeatHex(value string) string {
	out := ""
	for len(out) < 64 {
		out += value
	}
	return out
}

func contains(values []string, want string) bool {
	for _, value := range values {
		if value == want {
			return true
		}
	}
	return false
}
