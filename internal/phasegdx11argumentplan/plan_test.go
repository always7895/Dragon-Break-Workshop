package phasegdx11argumentplan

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

	firstBytes, err := json.Marshal(first)
	if err != nil {
		t.Fatal(err)
	}
	secondBytes, err := json.Marshal(second)
	if err != nil {
		t.Fatal(err)
	}
	if string(firstBytes) != string(secondBytes) {
		t.Fatal("serialized plan is not deterministic")
	}
}

func TestPlanPreservesNoTargetNoCaptureBoundary(t *testing.T) {
	plan := Build()
	for _, command := range []CommandSpec{plan.PositiveCommand, plan.NegativeControlCommand} {
		if command.TargetArgumentPresent ||
			command.TargetLaunchRequested ||
			command.TraceCaptureRequested ||
			command.NetworkRequested ||
			command.AdministratorRequired ||
			command.PersistRawOutput ||
			!command.RecordExitCode ||
			!command.RecordOutputSHA256 ||
			!command.ExactIdentityMatchRequired {
			t.Fatalf("command boundary drifted: %+v", command)
		}
	}

	wantPositive := []string{"profile", "--trace=dx11", "--help"}
	if !reflect.DeepEqual(plan.PositiveCommand.Arguments, wantPositive) {
		t.Fatalf("positive arguments drifted: %v", plan.PositiveCommand.Arguments)
	}
	wantControl := []string{"profile", "--trace=modops-invalid-trace-token", "--help"}
	if !reflect.DeepEqual(plan.NegativeControlCommand.Arguments, wantControl) {
		t.Fatalf("negative control arguments drifted: %v", plan.NegativeControlCommand.Arguments)
	}
}

func TestPlanDoesNotPromoteArgumentAcceptanceToCapabilityOrAuthority(t *testing.T) {
	plan := Build()
	if plan.CurrentEffectiveRuntimeAuthority != "ALL_FALSE" ||
		plan.DirectActionAuthorized ||
		plan.ActionPerformed ||
		plan.SyntheticTraceAuthorized ||
		plan.RuntimeMeasurementAuthorized ||
		plan.Event182Authorized {
		t.Fatalf("plan widened authority: %+v", plan)
	}
	if !plan.Acceptance.D3D11CapabilityStillNotQualified ||
		!plan.Acceptance.SyntheticTraceStillNotAuthorized ||
		!plan.Acceptance.RuntimeMeasurementStillNotReady {
		t.Fatal("plan promoted parser acceptance beyond its evidence class")
	}
}

func TestValidateRejectsAnyTamper(t *testing.T) {
	tests := map[string]func(*Plan){
		"status": func(plan *Plan) {
			plan.Status = "PASS"
		},
		"positive argument": func(plan *Plan) {
			plan.PositiveCommand.Arguments[1] = "--trace=dx12"
		},
		"target": func(plan *Plan) {
			plan.PositiveCommand.TargetArgumentPresent = true
		},
		"capture": func(plan *Plan) {
			plan.PositiveCommand.TraceCaptureRequested = true
		},
		"raw output": func(plan *Plan) {
			plan.Privacy.RawCommandOutputProhibited = false
		},
		"filesystem proof": func(plan *Plan) {
			plan.Isolation.NoFileDeltaRequired = false
		},
		"synthetic authority": func(plan *Plan) {
			plan.SyntheticTraceAuthorized = true
		},
		"runtime authority": func(plan *Plan) {
			plan.RuntimeMeasurementAuthorized = true
		},
		"event182": func(plan *Plan) {
			plan.Event182Authorized = true
		},
		"classification removal": func(plan *Plan) {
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
