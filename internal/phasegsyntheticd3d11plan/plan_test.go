package phasegsyntheticd3d11plan

import (
	"encoding/json"
	"reflect"
	"testing"
)

func TestBuildIsDeterministicAndValid(t *testing.T) {
	first := Build()
	second := Build()
	if !reflect.DeepEqual(first, second) {
		t.Fatal("plan construction is not deterministic")
	}
	if err := Validate(first); err != nil {
		t.Fatalf("reviewed plan rejected: %v", err)
	}
	firstJSON, err := json.Marshal(first)
	if err != nil {
		t.Fatal(err)
	}
	secondJSON, err := json.Marshal(second)
	if err != nil {
		t.Fatal(err)
	}
	if string(firstJSON) != string(secondJSON) {
		t.Fatal("serialized plan is not deterministic")
	}
}

func TestPlanKeepsExecutionAndProductionAuthorityClosed(t *testing.T) {
	plan := Build()
	if plan.Authority.CurrentEffectiveRuntimeAuthority != "ALL_FALSE" ||
		plan.Authority.ActivePolicyModified ||
		plan.Authority.TargetImplemented ||
		plan.Authority.TargetExecuted ||
		plan.Authority.TraceExecuted ||
		plan.Authority.RuntimeActionAuthorized ||
		plan.Authority.SyntheticTraceAuthorized ||
		plan.Authority.RuntimeMeasurementAuthorized ||
		plan.Authority.Event182Authorized ||
		plan.Authority.ModActivationAuthorized ||
		plan.Authority.LootApplyAuthorized ||
		plan.Authority.FormalProfileWriteAuthorized ||
		plan.Authority.ProductionMergeAuthorized ||
		plan.Authority.SourcePromotionAuthorized ||
		plan.Authority.CloudAutomaticInvocationAuthorized ||
		plan.Authority.PublicReleaseAuthorized {
		t.Fatalf("plan widened authority: %+v", plan.Authority)
	}
}

func TestPlanRequiresPurposeBuiltTargetAndExactToolIdentity(t *testing.T) {
	plan := Build()
	if plan.Target.ImplementationStatus != "REQUIRED_NOT_IMPLEMENTED" ||
		!plan.Target.PurposeBuilt || !plan.Target.Benign ||
		!plan.Target.SkyrimOrMO2Prohibited || !plan.Target.SKSEProhibited ||
		!plan.Target.ModProfileProhibited || !plan.Target.ProductionLoadOrderProhibited ||
		!plan.Target.ReproducibleBuildRequired || !plan.Target.SourceSHA256Required || !plan.Target.BinarySHA256Required {
		t.Fatalf("target boundary drifted: %+v", plan.Target)
	}
	if !plan.Tool.ExactAdmittedIdentityRequired ||
		!plan.Tool.ExecutableSHA256Required ||
		!plan.Tool.DistributionManifestSHA256Required ||
		!plan.Tool.SignerCertificateSHA256Required ||
		!plan.Tool.IdentityRecheckImmediatelyBeforeRun ||
		plan.Tool.InstallationOrUpdateAuthorized {
		t.Fatalf("tool boundary drifted: %+v", plan.Tool)
	}
}

func TestPlanDoesNotPromoteSyntheticTraceToBudgetEvidence(t *testing.T) {
	plan := Build()
	if !plan.Trace.D3D11APIEventsRequired ||
		plan.Trace.DrawCallCountProvenByThisStep ||
		plan.Trace.ShaderCompileTimingProvenByThisStep ||
		plan.PriorDecision.ParserDiscriminationProven ||
		plan.PriorDecision.DX11ArgumentAcceptanceProven ||
		plan.PriorDecision.D3D11CapabilityQualified {
		t.Fatal("plan promoted evidence beyond the admitted boundary")
	}
}

func TestValidateRejectsTampering(t *testing.T) {
	tests := map[string]func(*Plan){
		"status":             func(plan *Plan) { plan.Status = "PASS" },
		"target implemented": func(plan *Plan) { plan.Authority.TargetImplemented = true },
		"trace authorized":   func(plan *Plan) { plan.Authority.SyntheticTraceAuthorized = true },
		"runtime authorized": func(plan *Plan) { plan.Authority.RuntimeMeasurementAuthorized = true },
		"event182":           func(plan *Plan) { plan.Authority.Event182Authorized = true },
		"remove target": func(plan *Plan) {
			plan.Trace.RequiredArguments = plan.Trace.RequiredArguments[:len(plan.Trace.RequiredArguments)-1]
		},
		"weaken cleanup": func(plan *Plan) { plan.Isolation.CleanupProofRequired = false },
		"remove classification": func(plan *Plan) {
			plan.ResultClassifications = plan.ResultClassifications[:len(plan.ResultClassifications)-1]
		},
	}
	for name, mutate := range tests {
		t.Run(name, func(t *testing.T) {
			plan := Build()
			mutate(&plan)
			if err := Validate(plan); err == nil {
				t.Fatal("tampered plan did not fail closed")
			}
		})
	}
}
