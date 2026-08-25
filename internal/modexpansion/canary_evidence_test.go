package modexpansion

import (
	"strings"
	"testing"
)

func TestCanaryProviderEvidenceRejectsUntrustedOrUnreviewedState(t *testing.T) {
	sha := strings.Repeat("A", 64)
	if err := validateProviderEvidence("untrusted", 900, 500, sha, true, 1000); err == nil || !strings.Contains(err.Error(), "untrusted") {
		t.Fatalf("expected untrusted provider rejection, got %v", err)
	}
	if err := validateProviderEvidence("trusted_primary", 900, 500, sha, false, 1000); err == nil || !strings.Contains(err.Error(), "not reviewed") {
		t.Fatalf("expected unreviewed evidence rejection, got %v", err)
	}
}

func TestCanaryProviderEvidenceRejectsInvalidTimeAndTTL(t *testing.T) {
	sha := strings.Repeat("B", 64)
	if err := validateProviderEvidence("trusted_primary", 1001, 500, sha, true, 1000); err == nil || !strings.Contains(err.Error(), "observed_unix") {
		t.Fatalf("expected future observation rejection, got %v", err)
	}
	if err := validateProviderEvidence("trusted_primary", 900, maxCanaryReviewEvidenceTTLSeconds+1, sha, true, 1000); err == nil || !strings.Contains(err.Error(), "ttl_seconds") {
		t.Fatalf("expected oversized TTL rejection, got %v", err)
	}
}
