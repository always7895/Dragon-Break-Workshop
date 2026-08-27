package retentionplan

import (
	"encoding/json"
	"reflect"
	"testing"
)

func validOperationalCapacityDevelopmentClosureAdmission(t *testing.T, authorizedAtUnix int64) (OperationalCapacityAuthorizationAdmission, []byte) {
	t.Helper()
	fixture := validOperationalCapacityAuthorizationFixture(t, authorizedAtUnix)
	evidenceRaw := marshalOperationalCapacityAuthorizationEvidence(t, fixture.evidence)
	admission, err := AdmitOperationalCapacityAuthorization(fixture.requestRaw, evidenceRaw, fixture.admissionUnix)
	if err != nil {
		t.Fatalf("AdmitOperationalCapacityAuthorization: %v", err)
	}
	raw, err := json.Marshal(admission)
	if err != nil {
		t.Fatalf("marshal Event150 authorization admission: %v", err)
	}
	return admission, raw
}

func TestBuildOperationalCapacityDevelopmentClosureClosesDevelopmentWithoutOperationalAuthority(t *testing.T) {
	admission, raw := validOperationalCapacityDevelopmentClosureAdmission(t, 1_806_000_000)
	result, err := BuildOperationalCapacityDevelopmentClosure(raw, admission.AdmissionUnix+20)
	if err != nil {
		t.Fatalf("BuildOperationalCapacityDevelopmentClosure: %v", err)
	}
	if result.SchemaVersion != OperationalCapacityDevelopmentClosureSchemaVersion || result.Event != OperationalCapacityDevelopmentClosureEventNumber || result.ParentEvent != OperationalCapacityDevelopmentClosureParentEventNumber {
		t.Fatal("unexpected Event151 development closure identity")
	}
	if result.Event150AuthorizationAdmissionDocumentSHA256 != upperSHA256Bytes(raw) || result.Event150AuthorizationAdmissionSHA256 != admission.AdmissionSHA256 || result.Event149RequestSHA256 != admission.Event149RequestSHA256 || result.Event148AdmissionSHA256 != admission.Event148AdmissionSHA256 || result.AuthorizedOperationalCapacityBytes != admission.AuthorizedOperationalCapacityBytes || result.PlanningSubjectSHA256 != admission.PlanningSubjectSHA256 {
		t.Fatal("Event151 development closure lost exact upstream binding")
	}
	if !result.ExactAuthorizationAdmissionBinding || !result.FullAuthorizedCapacityPreserved || !result.AuthorizationEvidenceAdmissibilityPreserved || !result.OperationalCapacityDevelopmentChainClosed || !result.ExplicitPolicyChangeRequired || !result.SeparateOperationalCapacityUseGateRequired {
		t.Fatal("Event151 development closure lost fail-closed closure semantics")
	}
	if result.OperationalCapacityUseAuthorized || result.CapacityUsableForInstallation || result.RuntimeCapacityClaimed || result.ProductionCapacityAuthorized || result.FilesystemObservationPerformedByGate || result.FilesystemMutationAuthorizedByGate || result.RuntimeActionAuthorizedByGate || result.DeletionAuthorizedByGate {
		t.Fatal("Event151 development closure widened operational authority")
	}
	if !result.DevelopmentEvidenceOnly || !result.PlanningOnly || result.ProductionScopeIncluded || safetyBoundaryOpened(result.Safety) {
		t.Fatal("Event151 development closure lost development-only boundary")
	}
	if !validUpperSHA256(result.ClosureSHA256) || result.ClosureSHA256 != operationalCapacityDevelopmentClosureIdentity(result) {
		t.Fatal("Event151 development closure semantic identity is invalid")
	}
}

func TestBuildOperationalCapacityDevelopmentClosureIsDeterministic(t *testing.T) {
	admission, raw := validOperationalCapacityDevelopmentClosureAdmission(t, 1_806_000_100)
	first, err := BuildOperationalCapacityDevelopmentClosure(raw, admission.AdmissionUnix+20)
	if err != nil {
		t.Fatalf("first closure: %v", err)
	}
	second, err := BuildOperationalCapacityDevelopmentClosure(raw, admission.AdmissionUnix+20)
	if err != nil {
		t.Fatalf("second closure: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("Event151 development closure is not deterministic")
	}
}

func TestBuildOperationalCapacityDevelopmentClosureRejectsSemanticOrCapacityDrift(t *testing.T) {
	admission, _ := validOperationalCapacityDevelopmentClosureAdmission(t, 1_806_000_200)
	cases := []struct {
		name   string
		mutate func(*OperationalCapacityAuthorizationAdmission)
	}{
		{name: "capacity", mutate: func(v *OperationalCapacityAuthorizationAdmission) { v.AuthorizedOperationalCapacityBytes++ }},
		{name: "request-binding", mutate: func(v *OperationalCapacityAuthorizationAdmission) { v.ExactRequestBinding = false }},
		{name: "review", mutate: func(v *OperationalCapacityAuthorizationAdmission) { v.IndependentAuthorizationReview = false }},
		{name: "operational-use", mutate: func(v *OperationalCapacityAuthorizationAdmission) { v.OperationalCapacityUseAuthorizedByGate = true }},
		{name: "installation", mutate: func(v *OperationalCapacityAuthorizationAdmission) { v.CapacityUsableForInstallation = true }},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			candidate := admission
			tc.mutate(&candidate)
			candidate.AdmissionSHA256 = operationalCapacityAuthorizationAdmissionIdentity(candidate)
			raw, err := json.Marshal(candidate)
			if err != nil {
				t.Fatalf("marshal drifted admission: %v", err)
			}
			if _, err := BuildOperationalCapacityDevelopmentClosure(raw, candidate.AdmissionUnix+20); err == nil {
				t.Fatalf("%s Event150 admission drift was accepted", tc.name)
			}
		})
	}
}

func TestBuildOperationalCapacityDevelopmentClosureRejectsUnknownFieldsOrInvalidTime(t *testing.T) {
	admission, raw := validOperationalCapacityDevelopmentClosureAdmission(t, 1_806_000_300)
	var generic map[string]any
	if err := json.Unmarshal(raw, &generic); err != nil {
		t.Fatalf("decode generic Event150 admission: %v", err)
	}
	generic["unexpected_field"] = true
	unknownRaw, err := json.Marshal(generic)
	if err != nil {
		t.Fatalf("marshal unknown-field Event150 admission: %v", err)
	}
	if _, err := BuildOperationalCapacityDevelopmentClosure(unknownRaw, admission.AdmissionUnix+20); err == nil {
		t.Fatal("Event151 accepted Event150 admission with an unknown field")
	}
	if _, err := BuildOperationalCapacityDevelopmentClosure(raw, admission.AdmissionUnix-1); err == nil {
		t.Fatal("Event151 accepted closure time before Event150 admission")
	}
}
