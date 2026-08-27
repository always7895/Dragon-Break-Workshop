package retentionplan

import (
	"encoding/json"
	"math"
	"reflect"
	"testing"
)

type operationalCapacityUseRequestFixture struct {
	application    CapacityApplicationAdmission
	applicationRaw []byte
	requestUnix    int64
	expiresAtUnix  int64
}

func validOperationalCapacityUseRequestFixture(t *testing.T, requestUnix int64) operationalCapacityUseRequestFixture {
	t.Helper()
	applicationFixture := validCapacityApplicationFixture(t, requestUnix-20)
	evidenceRaw := marshalCapacityApplicationEvidence(t, applicationFixture.evidence)
	application, err := AdmitCapacityApplication(applicationFixture.settlementRaw, evidenceRaw, applicationFixture.applicationUnix)
	if err != nil {
		t.Fatalf("AdmitCapacityApplication: %v", err)
	}
	applicationRaw, err := json.Marshal(application)
	if err != nil {
		t.Fatalf("marshal Event148 application admission: %v", err)
	}
	return operationalCapacityUseRequestFixture{
		application:    application,
		applicationRaw: applicationRaw,
		requestUnix:    requestUnix,
		expiresAtUnix:  requestUnix + 30,
	}
}

func TestBuildOperationalCapacityUseRequestPreservesDevelopmentOnlyBoundary(t *testing.T) {
	fixture := validOperationalCapacityUseRequestFixture(t, 1_804_000_000)
	result, err := BuildOperationalCapacityUseRequest(fixture.applicationRaw, fixture.requestUnix, fixture.expiresAtUnix)
	if err != nil {
		t.Fatalf("BuildOperationalCapacityUseRequest: %v", err)
	}
	if result.SchemaVersion != OperationalCapacityUseRequestSchemaVersion || result.Event != OperationalCapacityUseRequestEventNumber || result.ParentEvent != OperationalCapacityUseRequestParentEventNumber {
		t.Fatal("unexpected Event149 operational-capacity request identity")
	}
	if result.Event148AdmissionDocumentSHA256 != upperSHA256Bytes(fixture.applicationRaw) || result.Event148AdmissionSHA256 != fixture.application.AdmissionSHA256 || result.PlanningSubjectSHA256 != fixture.application.PlanningSubjectSHA256 {
		t.Fatal("Event149 operational-capacity request lost exact Event148 binding")
	}
	if result.RequestedOperationalCapacityBytes != fixture.application.DevelopmentPlanningCapacityAppliedBytes || !result.ExactApplicationBinding || !result.FullAppliedCapacityRequested || !result.ExternalOperationalAuthorizationRequired || !result.IndependentOperationalReviewRequired {
		t.Fatal("Event149 operational-capacity request lost bounded request semantics")
	}
	if result.CapacityUsableForInstallation || result.RuntimeCapacityClaimed || result.ProductionCapacityAuthorized || result.FilesystemObservationPerformedByGate || result.FilesystemMutationAuthorizedByGate || result.RuntimeActionAuthorizedByGate || result.DeletionAuthorizedByGate || result.OperationalCapacityUseAuthorizedByGate {
		t.Fatal("Event149 operational-capacity request widened operational authority")
	}
	if !result.DevelopmentEvidenceOnly || !result.PlanningOnly || result.ProductionScopeIncluded || safetyBoundaryOpened(result.Safety) {
		t.Fatal("Event149 operational-capacity request lost development-only boundary")
	}
	if !validUpperSHA256(result.RequestSHA256) || result.RequestSHA256 != operationalCapacityUseRequestIdentity(result) {
		t.Fatal("Event149 operational-capacity request semantic identity is invalid")
	}
}

func TestBuildOperationalCapacityUseRequestIsDeterministic(t *testing.T) {
	fixture := validOperationalCapacityUseRequestFixture(t, 1_804_000_100)
	first, err := BuildOperationalCapacityUseRequest(fixture.applicationRaw, fixture.requestUnix, fixture.expiresAtUnix)
	if err != nil {
		t.Fatalf("first request: %v", err)
	}
	second, err := BuildOperationalCapacityUseRequest(fixture.applicationRaw, fixture.requestUnix, fixture.expiresAtUnix)
	if err != nil {
		t.Fatalf("second request: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("Event149 operational-capacity request is not deterministic")
	}
}

func TestBuildOperationalCapacityUseRequestRejectsApplicationDriftOrAuthority(t *testing.T) {
	fixture := validOperationalCapacityUseRequestFixture(t, 1_804_000_200)
	cases := []struct {
		name   string
		mutate func(*CapacityApplicationAdmission)
	}{
		{name: "installation-capacity", mutate: func(v *CapacityApplicationAdmission) { v.CapacityUsableForInstallation = true }},
		{name: "runtime-capacity", mutate: func(v *CapacityApplicationAdmission) { v.RuntimeCapacityClaimed = true }},
		{name: "credit-drift", mutate: func(v *CapacityApplicationAdmission) { v.DevelopmentPlanningCapacityAppliedBytes++ }},
		{name: "remaining-credit", mutate: func(v *CapacityApplicationAdmission) { v.RemainingUnappliedCapacityCreditBytes = 1 }},
		{name: "separate-gate-cleared", mutate: func(v *CapacityApplicationAdmission) { v.FurtherOperationalCapacityUseRequiresSeparateGate = false }},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			candidate := fixture.application
			tc.mutate(&candidate)
			candidate.AdmissionSHA256 = capacityApplicationAdmissionIdentity(candidate)
			raw, err := json.Marshal(candidate)
			if err != nil {
				t.Fatalf("marshal drifted Event148 application: %v", err)
			}
			if _, err := BuildOperationalCapacityUseRequest(raw, fixture.requestUnix, fixture.expiresAtUnix); err == nil {
				t.Fatalf("%s Event148 application drift was accepted", tc.name)
			}
		})
	}
}

func TestBuildOperationalCapacityUseRequestRejectsInvalidWindowAndUnknownFields(t *testing.T) {
	fixture := validOperationalCapacityUseRequestFixture(t, 1_804_000_300)
	for _, tc := range []struct {
		name      string
		request   int64
		expiresAt int64
	}{
		{name: "zero-request", request: 0, expiresAt: 1},
		{name: "reversed", request: fixture.requestUnix, expiresAt: fixture.requestUnix},
		{name: "too-long", request: fixture.requestUnix, expiresAt: fixture.requestUnix + MaxOperationalCapacityUseRequestTTLSeconds + 1},
		{name: "overflow-risk", request: math.MaxInt64 - MaxOperationalCapacityUseRequestTTLSeconds + 1, expiresAt: math.MaxInt64},
	} {
		t.Run(tc.name, func(t *testing.T) {
			if _, err := BuildOperationalCapacityUseRequest(fixture.applicationRaw, tc.request, tc.expiresAt); err == nil {
				t.Fatalf("%s request window was accepted", tc.name)
			}
		})
	}

	var generic map[string]any
	if err := json.Unmarshal(fixture.applicationRaw, &generic); err != nil {
		t.Fatalf("decode generic Event148 application: %v", err)
	}
	generic["unexpected_field"] = true
	unknownRaw, err := json.Marshal(generic)
	if err != nil {
		t.Fatalf("marshal unknown-field Event148 application: %v", err)
	}
	if _, err := BuildOperationalCapacityUseRequest(unknownRaw, fixture.requestUnix, fixture.expiresAtUnix); err == nil {
		t.Fatal("Event149 accepted Event148 application with an unknown field")
	}
}
