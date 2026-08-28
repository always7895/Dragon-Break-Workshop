package retentionplan

import (
	"bytes"
	"encoding/json"
	"math"
	"os"
	"path/filepath"
	"testing"
)

func event169CanonicalReceiptRaw(t *testing.T) []byte {
	t.Helper()
	raw, err := os.ReadFile(filepath.Join("..", "..", "config", "event168-runtime-operational-execution-blockade-validation-receipt.json"))
	if err != nil {
		t.Fatal(err)
	}
	return raw
}

func TestBuildRuntimeOperationalExecutionPolicyChangeRequestAcceptsExactBlockadeWithoutGrantingAuthority(t *testing.T) {
	request, err := BuildRuntimeOperationalExecutionPolicyChangeRequest(event169CanonicalReceiptRaw(t), 1_800_000_100, 60)
	if err != nil {
		t.Fatal(err)
	}
	if request.RequestAdmissibleAsDevelopmentEvidence || request.ExpiresUnix-request.RequestUnix != 60 || request.Event168BlockadeDocumentSHA256 != event168CanonicalReceiptSHA256 {
		t.Fatal("builder did not create an unadmitted canonical candidate")
	}
	if request.PolicyChangeGrantedByGate || request.RuntimeOperationalExecutionAuthorized || request.RuntimeOperationalExecutionPerformed || request.OperationalCapacityConsumed || request.CapacityUsableForInstallation || request.RuntimeCapacityClaimed || request.ProductionCapacityAuthorized || request.FilesystemObservationPerformedByGate || request.FilesystemMutationAuthorizedByGate || request.RuntimeActionAuthorizedByGate || request.DeletionAuthorizedByGate || request.ProductionScopeIncluded || safetyBoundaryOpened(request.Safety) {
		t.Fatal("candidate widened authority")
	}
}

func TestBuildRuntimeOperationalExecutionPolicyChangeRequestRejectsByteDifferentCanonicalReceipt(t *testing.T) {
	raw := event169CanonicalReceiptRaw(t)
	mutated := append([]byte(nil), raw...)
	mutated[len(mutated)-2] ^= 1
	if _, err := BuildRuntimeOperationalExecutionPolicyChangeRequest(mutated, 1_800_000_100, 60); err == nil {
		t.Fatal("accepted byte mutation")
	}
	var forged map[string]any
	if err := json.Unmarshal(raw, &forged); err != nil {
		t.Fatal(err)
	}
	forged["status"] = "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION"
	selfConsistent, _ := json.Marshal(forged)
	if _, err := BuildRuntimeOperationalExecutionPolicyChangeRequest(selfConsistent, 1_800_000_100, 60); err == nil {
		t.Fatal("accepted self-consistent rehashed substitute")
	}
	unknown := bytes.Replace(raw, []byte("\n}"), []byte(",\n  \"unknown_field\": true\n}"), 1)
	if _, err := BuildRuntimeOperationalExecutionPolicyChangeRequest(unknown, 1_800_000_100, 60); err == nil {
		t.Fatal("accepted unknown field")
	}
}

func TestEvent169CanonicalReceiptPreflightPermitsBoundFilePathKeys(t *testing.T) {
	if err := preflightEvent169ReceiptJSON(event169CanonicalReceiptRaw(t)); err != nil {
		t.Fatalf("canonical receipt path-key preflight rejected: %v", err)
	}
}

func TestAdmitRuntimeOperationalExecutionPolicyChangeRequestTrustedClockBoundaries(t *testing.T) {
	candidate, err := BuildRuntimeOperationalExecutionPolicyChangeRequest(event169CanonicalReceiptRaw(t), 1_800_000_100, 120)
	if err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		name string
		now  int64
		ok   bool
	}{{"maximum age", candidate.RequestUnix + 30, true}, {"stale plus one", candidate.RequestUnix + 31, false}, {"future skew", candidate.RequestUnix - 5, true}, {"future skew plus one", candidate.RequestUnix - 6, false}, {"expiry", candidate.ExpiresUnix, false}} {
		t.Run(tc.name, func(t *testing.T) {
			got, err := AdmitRuntimeOperationalExecutionPolicyChangeRequest(candidate, tc.now)
			if (err == nil) != tc.ok {
				t.Fatalf("admission=%v err=%v", got, err)
			}
			if tc.ok && !got.RequestAdmissibleAsDevelopmentEvidence {
				t.Fatal("admission did not mark trusted-clock result")
			}
		})
	}
	short, err := BuildRuntimeOperationalExecutionPolicyChangeRequest(event169CanonicalReceiptRaw(t), 1_800_000_100, 20)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := AdmitRuntimeOperationalExecutionPolicyChangeRequest(short, short.ExpiresUnix-1); err != nil {
		t.Fatalf("pre-expiry candidate rejected: %v", err)
	}
}

func TestBuildRuntimeOperationalExecutionPolicyChangeRequestRejectsInvalidWindow(t *testing.T) {
	raw := event169CanonicalReceiptRaw(t)
	for _, tc := range []struct{ request, ttl int64 }{{0, 60}, {1, 0}, {1, 121}, {math.MaxInt64, 1}, {math.MaxInt64 - 60, 120}} {
		if _, err := BuildRuntimeOperationalExecutionPolicyChangeRequest(raw, tc.request, tc.ttl); err == nil {
			t.Fatal("accepted invalid window")
		}
	}
}

func TestAdmitRuntimeOperationalExecutionPolicyChangeRequestRejectsRehashedTamperingAndInt64Edges(t *testing.T) {
	candidate, err := BuildRuntimeOperationalExecutionPolicyChangeRequest(event169CanonicalReceiptRaw(t), 1_800_000_100, 20)
	if err != nil {
		t.Fatal(err)
	}
	tampered := candidate
	tampered.CapacityUsableForInstallation = true
	tampered.RequestSHA256 = runtimeOperationalExecutionPolicyChangeRequestIdentity(tampered)
	if _, err := AdmitRuntimeOperationalExecutionPolicyChangeRequest(tampered, candidate.RequestUnix); err == nil {
		t.Fatal("accepted rehashed authority tampering")
	}
	if _, err := AdmitRuntimeOperationalExecutionPolicyChangeRequest(candidate, int64(^uint64(0)>>1)); err == nil {
		t.Fatal("accepted stale int64 edge")
	}
}
