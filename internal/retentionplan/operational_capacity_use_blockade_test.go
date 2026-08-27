package retentionplan

import (
	"encoding/json"
	"testing"
)

func event154ValidAdmissionRaw(t *testing.T) []byte {
	t.Helper()
	closureRaw, requestRaw, evidenceRaw := event153ValidInputs(t)
	admission, err := AdmitOperationalCapacityRenewalAuthorization(closureRaw, requestRaw, evidenceRaw, 1030)
	if err != nil {
		t.Fatalf("build Event153 admission fixture: %v", err)
	}
	raw, err := json.Marshal(admission)
	if err != nil {
		t.Fatalf("marshal Event153 admission fixture: %v", err)
	}
	return raw
}

func TestBuildOperationalCapacityUseBlockadePreservesPlanningEvidenceWithoutOperationalAuthority(t *testing.T) {
	admissionRaw := event154ValidAdmissionRaw(t)
	var admission OperationalCapacityRenewalAuthorizationAdmission
	if err := json.Unmarshal(admissionRaw, &admission); err != nil {
		t.Fatalf("decode Event153 admission fixture: %v", err)
	}
	got, err := BuildOperationalCapacityUseBlockade(admissionRaw)
	if err != nil {
		t.Fatalf("build Event154 use blockade: %v", err)
	}
	if got.SchemaVersion != OperationalCapacityUseBlockadeSchemaVersion || got.Event != 154 || got.ParentEvent != 153 {
		t.Fatal("unexpected Event154 blockade identity")
	}
	if got.Event153AdmissionDocumentSHA256 != upperSHA256Bytes(admissionRaw) ||
		got.Event153AdmissionSHA256 != admission.AdmissionSHA256 ||
		got.PlanningSubjectSHA256 != admission.PlanningSubjectSHA256 ||
		got.AuthorizedOperationalCapacityBytes != admission.AuthorizedOperationalCapacityBytes {
		t.Fatal("Event154 blockade did not preserve the exact Event153 planning evidence")
	}
	if !got.UpstreamAuthorizationEvidenceAdmissible ||
		got.UpstreamAuthorizationFreshnessExtended ||
		!got.ExplicitPolicyChangeStillRequired ||
		!got.FreshOperationalUseAuthorizationRequired ||
		!got.SeparateOperationalCapacityUseGateRequired ||
		!got.DevelopmentEvidenceOnly ||
		!got.PlanningOnly ||
		got.ProductionScopeIncluded {
		t.Fatal("Event154 blockade fail-closed prerequisites are incomplete")
	}
	if got.OperationalCapacityUseAuthorized ||
		got.CapacityUsableForInstallation ||
		got.RuntimeCapacityClaimed ||
		got.ProductionCapacityAuthorized ||
		got.FilesystemObservationPerformedByGate ||
		got.FilesystemMutationAuthorizedByGate ||
		got.RuntimeActionAuthorizedByGate ||
		got.DeletionAuthorizedByGate ||
		safetyBoundaryOpened(got.Safety) {
		t.Fatal("Event154 blockade widened operational authority")
	}
	if !validUpperSHA256(got.BlockadeSHA256) || got.BlockadeSHA256 != operationalCapacityUseBlockadeIdentity(got) {
		t.Fatal("Event154 blockade semantic identity is invalid")
	}
}

func TestBuildOperationalCapacityUseBlockadeIsDeterministic(t *testing.T) {
	admissionRaw := event154ValidAdmissionRaw(t)
	first, err := BuildOperationalCapacityUseBlockade(admissionRaw)
	if err != nil {
		t.Fatalf("first Event154 blockade: %v", err)
	}
	second, err := BuildOperationalCapacityUseBlockade(admissionRaw)
	if err != nil || second != first {
		t.Fatal("Event154 blockade is not deterministic")
	}
}

func TestBuildOperationalCapacityUseBlockadeRejectsUnknownFieldsOrAuthorityWidening(t *testing.T) {
	admissionRaw := event154ValidAdmissionRaw(t)
	var doc map[string]any
	if err := json.Unmarshal(admissionRaw, &doc); err != nil {
		t.Fatalf("decode Event153 admission map: %v", err)
	}
	doc["unexpected_field"] = true
	unknownRaw, err := json.Marshal(doc)
	if err != nil {
		t.Fatalf("marshal unknown-field Event153 admission: %v", err)
	}
	if _, err := BuildOperationalCapacityUseBlockade(unknownRaw); err == nil {
		t.Fatal("accepted Event153 admission with an unknown field")
	}

	var admission OperationalCapacityRenewalAuthorizationAdmission
	if err := json.Unmarshal(admissionRaw, &admission); err != nil {
		t.Fatalf("decode Event153 admission fixture: %v", err)
	}
	admission.OperationalCapacityUseAuthorizedByGate = true
	admission.AdmissionSHA256 = operationalCapacityRenewalAuthorizationAdmissionIdentity(admission)
	widenedRaw, err := json.Marshal(admission)
	if err != nil {
		t.Fatalf("marshal widened Event153 admission: %v", err)
	}
	if _, err := BuildOperationalCapacityUseBlockade(widenedRaw); err == nil {
		t.Fatal("accepted Event153 admission carrying operational-use authority")
	}
}

func TestBuildOperationalCapacityUseBlockadeRejectsIncompleteFailClosedPrerequisites(t *testing.T) {
	admissionRaw := event154ValidAdmissionRaw(t)
	var admission OperationalCapacityRenewalAuthorizationAdmission
	if err := json.Unmarshal(admissionRaw, &admission); err != nil {
		t.Fatalf("decode Event153 admission fixture: %v", err)
	}
	cases := map[string]func(*OperationalCapacityRenewalAuthorizationAdmission){
		"policy-change-not-required": func(a *OperationalCapacityRenewalAuthorizationAdmission) {
			a.ExplicitPolicyChangeStillRequired = false
		},
		"separate-gate-not-required": func(a *OperationalCapacityRenewalAuthorizationAdmission) {
			a.SeparateOperationalCapacityUseGateRequired = false
		},
		"not-development-evidence": func(a *OperationalCapacityRenewalAuthorizationAdmission) {
			a.DevelopmentEvidenceOnly = false
		},
		"not-planning-only": func(a *OperationalCapacityRenewalAuthorizationAdmission) {
			a.PlanningOnly = false
		},
		"zero-capacity": func(a *OperationalCapacityRenewalAuthorizationAdmission) {
			a.AuthorizedOperationalCapacityBytes = 0
		},
	}
	for name, mutate := range cases {
		t.Run(name, func(t *testing.T) {
			candidate := admission
			mutate(&candidate)
			candidate.AdmissionSHA256 = operationalCapacityRenewalAuthorizationAdmissionIdentity(candidate)
			raw, err := json.Marshal(candidate)
			if err != nil {
				t.Fatalf("marshal mutated Event153 admission: %v", err)
			}
			if _, err := BuildOperationalCapacityUseBlockade(raw); err == nil {
				t.Fatal("accepted incomplete Event153 fail-closed prerequisite")
			}
		})
	}
}
