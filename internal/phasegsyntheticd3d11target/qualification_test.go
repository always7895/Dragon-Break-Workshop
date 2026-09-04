package phasegsyntheticd3d11target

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

func TestPlanImplementsOnlyTheCompileOnlyTargetBoundary(t *testing.T) {
	plan := Build()
	if !plan.Target.SourceImplemented || plan.Target.TargetExecuted ||
		plan.Target.Kind != "PURPOSE_BUILT_BENIGN_D3D11_TRIANGLE" ||
		plan.Target.ToolchainIdentity != "UCRT64_GCC_16_2_0" ||
		plan.Target.CompilerVersion != "16.2.0" ||
		plan.Target.CompilerTarget != "x86_64-w64-mingw32" ||
		plan.Target.MaxRenderedFrames != 300 || plan.Target.MaxRuntimeMilliseconds != 15_000 {
		t.Fatalf("target boundary drifted: %+v", plan.Target)
	}
	if !plan.OfflineQualification.CompileAndLinkRequired ||
		!plan.OfflineQualification.TwoFreshOutputDirectoriesRequired ||
		!plan.OfflineQualification.ByteIdenticalBinariesRequired ||
		!plan.OfflineQualification.TargetLaunchProhibited ||
		!plan.OfflineQualification.TraceLaunchProhibited ||
		!plan.OfflineQualification.RuntimeCaptureProhibited ||
		!plan.OfflineQualification.NsightInvocationProhibited ||
		plan.OfflineQualification.QualificationPerformedByThisCommit {
		t.Fatalf("offline qualification boundary drifted: %+v", plan.OfflineQualification)
	}
}

func TestPlanKeepsRuntimeAndProductionAuthorityClosed(t *testing.T) {
	plan := Build()
	if plan.Authority.CurrentEffectiveRuntimeAuthority != "ALL_FALSE" ||
		plan.Authority.ActivePolicyModified ||
		plan.Authority.RuntimeActionAuthorized ||
		plan.Authority.TargetExecutionAuthorized ||
		plan.Authority.SyntheticTraceAuthorized ||
		plan.Authority.RuntimeMeasurementAuthorized ||
		plan.Authority.ProcessTerminationAuthorized ||
		plan.Authority.Event182Authorized ||
		plan.Authority.Event182Allocated ||
		plan.Authority.GameOrMO2AccessAuthorized ||
		plan.Authority.SKSELaunchAuthorized ||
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

func TestValidateRejectsTampering(t *testing.T) {
	tests := map[string]func(*Plan){
		"status": func(plan *Plan) {
			plan.Status = "PASS"
		},
		"target executed": func(plan *Plan) {
			plan.Target.TargetExecuted = true
		},
		"trace authorized": func(plan *Plan) {
			plan.Authority.SyntheticTraceAuthorized = true
		},
		"runtime authorized": func(plan *Plan) {
			plan.Authority.RuntimeActionAuthorized = true
		},
		"qualification pre-claimed": func(plan *Plan) {
			plan.OfflineQualification.QualificationPerformedByThisCommit = true
		},
		"remove required import": func(plan *Plan) {
			plan.OfflineQualification.RequiredImports = plan.OfflineQualification.RequiredImports[:len(plan.OfflineQualification.RequiredImports)-1]
		},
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
