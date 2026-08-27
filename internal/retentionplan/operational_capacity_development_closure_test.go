package retentionplan

import (
	"encoding/json"
	"reflect"
	"testing"
)

type operationalCapacityDevelopmentClosureFixture struct {
	applicationRaw []byte
	requestRaw     []byte
	evidenceRaw    []byte
	admission      OperationalCapacityAuthorizationAdmission
	admissionRaw   []byte
}

func validOperationalCapacityDevelopmentClosureFixture(t *testing.T, authorizedAtUnix int64) operationalCapacityDevelopmentClosureFixture {
	t.Helper()
	fixture := validOperationalCapacityAuthorizationFixture(t, authorizedAtUnix)
	evidenceRaw := marshalOperationalCapacityAuthorizationEvidence(t, fixture.evidence)
	admission, err := AdmitOperationalCapacityAuthorization(fixture.applicationRaw, fixture.requestRaw, evidenceRaw, fixture.admissionUnix)
	if err != nil {
		t.Fatalf("AdmitOperationalCapacityAuthorization: %v", err)
	}
	admissionRaw, err := json.Marshal(admission)
	if err != nil {
		t.Fatalf("marshal Event150 authorization admission: %v", err)
	}
	return operationalCapacityDevelopmentClosureFixture{
		applicationRaw: fixture.applicationRaw,
		requestRaw:     fixture.requestRaw,
		evidenceRaw:    evidenceRaw,
		admission:      admission,
		admissionRaw:   admissionRaw,
	}
}

func TestBuildOperationalCapacityDevelopmentClosureClosesExactChainWithoutOperationalAuthority(t *testing.T) {
	fixture := validOperationalCapacityDevelopmentClosureFixture(t, 1_806_000_000)
	closureUnix := fixture.admission.AdmissionUnix + 600
	result, err := BuildOperationalCapacityDevelopmentClosure(fixture.applicationRaw, fixture.requestRaw, fixture.evidenceRaw, fixture.admissionRaw, closureUnix)
	if err != nil {
		t.Fatalf("BuildOperationalCapacityDevelopmentClosure: %v", err)
	}
	if result.SchemaVersion != OperationalCapacityDevelopmentClosureSchemaVersion || result.Event != OperationalCapacityDevelopmentClosureEventNumber || result.ParentEvent != OperationalCapacityDevelopmentClosureParentEventNumber {
		t.Fatal("unexpected Event151 development closure identity")
	}
	if result.Event148ApplicationDocumentSHA256 != upperSHA256Bytes(fixture.applicationRaw) ||
		result.Event149RequestDocumentSHA256 != upperSHA256Bytes(fixture.requestRaw) ||
		result.Event150AuthorizationEvidenceDocumentSHA256 != upperSHA256Bytes(fixture.evidenceRaw) ||
		result.Event150AuthorizationAdmissionDocumentSHA256 != upperSHA256Bytes(fixture.admissionRaw) ||
		result.Event150AuthorizationAdmissionSHA256 != fixture.admission.AdmissionSHA256 ||
		result.Event149RequestSHA256 != fixture.admission.Event149RequestSHA256 ||
		result.Event148AdmissionSHA256 != fixture.admission.Event148AdmissionSHA256 ||
		result.AuthorizedOperationalCapacityBytes != fixture.admission.AuthorizedOperationalCapacityBytes ||
		result.PlanningSubjectSHA256 != fixture.admission.PlanningSubjectSHA256 {
		t.Fatal("Event151 development closure lost exact upstream byte or semantic binding")
	}
	if !result.ExactAuthorizationAdmissionBinding || !result.ExactAuthorizationChainReconstructed || !result.FullAuthorizedCapacityPreserved || !result.AuthorizationEvidenceAdmissibilityPreserved || !result.OperationalCapacityDevelopmentChainClosed || result.ExternalAuthorizationFreshnessExtended || !result.FreshOperationalAuthorizationRequiredBeforeUse || !result.ExplicitPolicyChangeRequired || !result.SeparateOperationalCapacityUseGateRequired {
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
	fixture := validOperationalCapacityDevelopmentClosureFixture(t, 1_806_000_100)
	closureUnix := fixture.admission.AdmissionUnix + 20
	first, err := BuildOperationalCapacityDevelopmentClosure(fixture.applicationRaw, fixture.requestRaw, fixture.evidenceRaw, fixture.admissionRaw, closureUnix)
	if err != nil {
		t.Fatalf("first closure: %v", err)
	}
	second, err := BuildOperationalCapacityDevelopmentClosure(fixture.applicationRaw, fixture.requestRaw, fixture.evidenceRaw, fixture.admissionRaw, closureUnix)
	if err != nil {
		t.Fatalf("second closure: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("Event151 development closure is not deterministic")
	}
}

func TestBuildOperationalCapacityDevelopmentClosureRejectsSelfConsistentForgedAdmission(t *testing.T) {
	fixture := validOperationalCapacityDevelopmentClosureFixture(t, 1_806_000_200)
	forged := fixture.admission
	forged.AuthorizedOperationalCapacityBytes++
	forged.Event148AppliedCapacityBytes = forged.AuthorizedOperationalCapacityBytes
	forged.AdmissionSHA256 = operationalCapacityAuthorizationAdmissionIdentity(forged)
	forgedRaw, err := json.Marshal(forged)
	if err != nil {
		t.Fatalf("marshal forged Event150 admission: %v", err)
	}
	if _, err := BuildOperationalCapacityDevelopmentClosure(fixture.applicationRaw, fixture.requestRaw, fixture.evidenceRaw, forgedRaw, forged.AdmissionUnix+20); err == nil {
		t.Fatal("Event151 accepted a self-consistent Event150 admission that did not reconstruct from exact upstream bytes")
	}
}

func TestBuildOperationalCapacityDevelopmentClosureRejectsUpstreamDocumentSubstitution(t *testing.T) {
	first := validOperationalCapacityDevelopmentClosureFixture(t, 1_806_000_300)
	second := validOperationalCapacityDevelopmentClosureFixture(t, 1_806_001_300)
	if _, err := BuildOperationalCapacityDevelopmentClosure(second.applicationRaw, first.requestRaw, first.evidenceRaw, first.admissionRaw, first.admission.AdmissionUnix+20); err == nil {
		t.Fatal("Event151 accepted a substituted Event148 application document")
	}
	if _, err := BuildOperationalCapacityDevelopmentClosure(first.applicationRaw, second.requestRaw, first.evidenceRaw, first.admissionRaw, first.admission.AdmissionUnix+20); err == nil {
		t.Fatal("Event151 accepted a substituted Event149 request document")
	}
	if _, err := BuildOperationalCapacityDevelopmentClosure(first.applicationRaw, first.requestRaw, second.evidenceRaw, first.admissionRaw, first.admission.AdmissionUnix+20); err == nil {
		t.Fatal("Event151 accepted a substituted Event150 authorization-evidence document")
	}
}

func TestBuildOperationalCapacityDevelopmentClosureRejectsUnknownFieldsAuthorityDriftOrInvalidTime(t *testing.T) {
	fixture := validOperationalCapacityDevelopmentClosureFixture(t, 1_806_000_400)
	var generic map[string]any
	if err := json.Unmarshal(fixture.admissionRaw, &generic); err != nil {
		t.Fatalf("decode generic Event150 admission: %v", err)
	}
	generic["unexpected_field"] = true
	unknownRaw, err := json.Marshal(generic)
	if err != nil {
		t.Fatalf("marshal unknown-field Event150 admission: %v", err)
	}
	if _, err := BuildOperationalCapacityDevelopmentClosure(fixture.applicationRaw, fixture.requestRaw, fixture.evidenceRaw, unknownRaw, fixture.admission.AdmissionUnix+20); err == nil {
		t.Fatal("Event151 accepted Event150 admission with an unknown field")
	}

	drifted := fixture.admission
	drifted.OperationalCapacityUseAuthorizedByGate = true
	drifted.AdmissionSHA256 = operationalCapacityAuthorizationAdmissionIdentity(drifted)
	driftedRaw, err := json.Marshal(drifted)
	if err != nil {
		t.Fatalf("marshal authority-drifted Event150 admission: %v", err)
	}
	if _, err := BuildOperationalCapacityDevelopmentClosure(fixture.applicationRaw, fixture.requestRaw, fixture.evidenceRaw, driftedRaw, fixture.admission.AdmissionUnix+20); err == nil {
		t.Fatal("Event151 accepted Event150 admission with operational authority")
	}
	if _, err := BuildOperationalCapacityDevelopmentClosure(fixture.applicationRaw, fixture.requestRaw, fixture.evidenceRaw, fixture.admissionRaw, fixture.admission.AdmissionUnix-1); err == nil {
		t.Fatal("Event151 accepted closure time before Event150 admission")
	}
}
