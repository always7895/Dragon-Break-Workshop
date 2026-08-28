package retentionplan

import (
	"bytes"
	"encoding/json"
	"math"
	"os"
	"path/filepath"
	"testing"
)

func event170V3CanonicalRequest(t *testing.T) []byte {
	t.Helper()
	raw, err := os.ReadFile(filepath.Join("..", "..", "config", "event168-runtime-operational-execution-blockade-validation-receipt.json"))
	if err != nil {
		t.Fatal(err)
	}
	candidate, err := BuildRuntimeOperationalExecutionPolicyChangeRequest(raw, 1_800_000_100, 60)
	if err != nil {
		t.Fatal(err)
	}
	admitted, err := AdmitRuntimeOperationalExecutionPolicyChangeRequest(candidate, candidate.RequestUnix)
	if err != nil {
		t.Fatal(err)
	}
	encoded, err := json.Marshal(admitted)
	if err != nil {
		t.Fatal(err)
	}
	return encoded
}

func TestBuildRuntimeOperationalExecutionPolicyChangeReviewAcceptsExactRequestWithoutGrantingAuthority(t *testing.T) {
	review, err := BuildRuntimeOperationalExecutionPolicyChangeReview(event170V3CanonicalRequest(t), 1_800_000_130)
	if err != nil {
		t.Fatal(err)
	}
	if !review.ReviewAdmissibleAsDevelopmentEvidence || !review.RequestWindowOpenAtReview || review.PolicyChangeGrantedByReview || review.RuntimeOperationalExecutionAuthorized || review.RuntimeOperationalExecutionPerformed || review.OperationalCapacityConsumed || review.CapacityUsableForInstallation || review.RuntimeCapacityClaimed || review.ProductionCapacityAuthorized || review.FilesystemObservationPerformedByGate || review.FilesystemMutationAuthorizedByGate || review.RuntimeActionAuthorizedByGate || review.DeletionAuthorizedByGate || safetyBoundaryOpened(review.Safety) {
		t.Fatal("review widened authority")
	}
	if !review.IndependentRuntimeExecutionPolicyDecisionStillNeeded || !review.FreshRuntimeUseAuthorizationStillRequired || !review.IndependentRuntimeUseAuthorizationReviewStillNeeded || !review.SeparateRuntimeOperationalExecutionGateRequired {
		t.Fatal("review removed independent gates")
	}
}

func TestBuildRuntimeOperationalExecutionPolicyChangeReviewRejectsDriftAndNonCanonicalJSON(t *testing.T) {
	raw := event170V3CanonicalRequest(t)
	for _, malformed := range []struct {
		name string
		raw  []byte
	}{
		{"leading whitespace", append([]byte(" "), raw...)}, {"trailing whitespace", append(raw, '\n')}, {"trailing document", append(append([]byte(nil), raw...), []byte(`{"event":170}`)...)},
		{"case drift", bytes.Replace(raw, []byte(`"event"`), []byte(`"Event"`), 1)}, {"nested duplicate", bytes.Replace(raw, []byte(`"safety":{"development_only":true`), []byte(`"safety":{"development_only":true,"development_only":true`), 1)},
		{"unknown field", bytes.Replace(raw, []byte(`"request_sha256"`), []byte(`"unknown_field"`), 1)},
	} {
		if _, err := BuildRuntimeOperationalExecutionPolicyChangeReview(malformed.raw, 1_800_000_130); err == nil {
			t.Fatalf("accepted %s", malformed.name)
		}
	}
	var widened RuntimeOperationalExecutionPolicyChangeRequest
	if err := json.Unmarshal(raw, &widened); err != nil {
		t.Fatal(err)
	}
	widened.BoundedOperationalCapacityBytes = 2
	widened.RequestSHA256 = runtimeOperationalExecutionPolicyChangeRequestIdentity(widened)
	changed, err := json.Marshal(widened)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := BuildRuntimeOperationalExecutionPolicyChangeReview(changed, 1_800_000_130); err == nil {
		t.Fatal("accepted rehashed widened Event169 request")
	}
}

func TestBuildRuntimeOperationalExecutionPolicyChangeReviewEnforcesAdmittedWindowAndInt64Edges(t *testing.T) {
	raw := event170V3CanonicalRequest(t)
	for _, reviewUnix := range []int64{1_800_000_099, 1_800_000_160, math.MaxInt64} {
		if _, err := BuildRuntimeOperationalExecutionPolicyChangeReview(raw, reviewUnix); err == nil {
			t.Fatalf("accepted closed or overflow-adjacent review time %d", reviewUnix)
		}
	}
	blockade, err := os.ReadFile(filepath.Join("..", "..", "config", "event168-runtime-operational-execution-blockade-validation-receipt.json"))
	if err != nil {
		t.Fatal(err)
	}
	if _, err := BuildRuntimeOperationalExecutionPolicyChangeRequest(blockade, math.MaxInt64-60, 120); err == nil {
		t.Fatal("accepted signed-overflow request construction")
	}
	candidate, err := BuildRuntimeOperationalExecutionPolicyChangeRequest(blockade, 1_800_000_100, 60)
	if err != nil {
		t.Fatal(err)
	}
	unadmitted, err := json.Marshal(candidate)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := BuildRuntimeOperationalExecutionPolicyChangeReview(unadmitted, candidate.RequestUnix); err == nil {
		t.Fatal("review accepted a builder candidate before trusted-clock admission")
	}
}

func TestBuildRuntimeOperationalExecutionPolicyChangeReviewRejectsRehashedEvent169EvidenceAndAdmissionDrift(t *testing.T) {
	raw := event170V3CanonicalRequest(t)
	var request RuntimeOperationalExecutionPolicyChangeRequest
	if err := json.Unmarshal(raw, &request); err != nil {
		t.Fatal(err)
	}
	for _, mutate := range []struct {
		name  string
		apply func(*RuntimeOperationalExecutionPolicyChangeRequest)
	}{
		{"event168 document", func(v *RuntimeOperationalExecutionPolicyChangeRequest) {
			v.Event168BlockadeDocumentSHA256 = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
		}},
		{"event168 blockade", func(v *RuntimeOperationalExecutionPolicyChangeRequest) {
			v.Event168BlockadeSHA256 = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
		}},
		{"planning subject", func(v *RuntimeOperationalExecutionPolicyChangeRequest) {
			v.PlanningSubjectSHA256 = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
		}},
		{"scope", func(v *RuntimeOperationalExecutionPolicyChangeRequest) { v.RequestedPolicyScope = "WIDENED" }},
		{"authority", func(v *RuntimeOperationalExecutionPolicyChangeRequest) {
			v.RuntimeOperationalExecutionAuthorized = true
		}},
		{"safety", func(v *RuntimeOperationalExecutionPolicyChangeRequest) { v.Safety.FilesystemWriteAuthorized = true }},
	} {
		t.Run(mutate.name, func(t *testing.T) {
			changed := request
			mutate.apply(&changed)
			changed.RequestSHA256 = runtimeOperationalExecutionPolicyChangeRequestIdentity(changed)
			encoded, err := json.Marshal(changed)
			if err != nil {
				t.Fatal(err)
			}
			if _, err := BuildRuntimeOperationalExecutionPolicyChangeReview(encoded, request.RequestUnix); err == nil {
				t.Fatal("accepted rehashed Event169 drift")
			}
		})
	}
	blockade, err := os.ReadFile(filepath.Join("..", "..", "config", "event168-runtime-operational-execution-blockade-validation-receipt.json"))
	if err != nil {
		t.Fatal(err)
	}
	candidate, err := BuildRuntimeOperationalExecutionPolicyChangeRequest(blockade, 1_800_000_100, 60)
	if err != nil {
		t.Fatal(err)
	}
	for _, observed := range []int64{candidate.RequestUnix - RuntimeOperationalExecutionPolicyChangeRequestMaxFutureClockSkewSeconds - 1, candidate.RequestUnix + RuntimeOperationalExecutionPolicyChangeRequestMaxAdmissionAgeSeconds + 1, candidate.ExpiresUnix} {
		if _, err := AdmitRuntimeOperationalExecutionPolicyChangeRequest(candidate, observed); err == nil {
			t.Fatalf("trusted-clock admission accepted stale, future, or expired candidate at %d", observed)
		}
	}
}
