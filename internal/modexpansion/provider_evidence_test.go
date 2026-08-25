package modexpansion

import (
	"crypto/sha256"
	"encoding/hex"
	"reflect"
	"strings"
	"testing"
)

func TestReplacementProviderEvidenceAcceptsCompleteReviewedEvidence(t *testing.T) {
	bundle := testReplacementProviderEvidenceBundle(t)
	if err := ValidateReplacementProviderEvidenceBundle(bundle); err != nil {
		t.Fatalf("ValidateReplacementProviderEvidenceBundle() error = %v", err)
	}
	if bundle.ReusableUntilUnix != 2200 {
		t.Fatalf("reusable_until_unix = %d, want 2200", bundle.ReusableUntilUnix)
	}
}

func TestReplacementProviderEvidenceRejectsStaleEvidence(t *testing.T) {
	bundle := testReplacementProviderEvidenceBundle(t)
	bundle.Assertions[0].ObservedUnix = 100
	bundle.Assertions[0].TTLSeconds = 100
	bundle.BundleSHA256 = replacementProviderEvidenceIdentity(bundle)
	if err := ValidateReplacementProviderEvidenceBundle(bundle); err == nil || !strings.Contains(err.Error(), "stale") {
		t.Fatalf("expected stale evidence failure, got %v", err)
	}
}

func TestReplacementProviderEvidenceRejectsUnknownOrRevokedTrust(t *testing.T) {
	for _, state := range []string{"unknown", "revoked"} {
		t.Run(state, func(t *testing.T) {
			bundle := testReplacementProviderEvidenceBundle(t)
			setProviderAssertionState(t, &bundle, "trust", "primary.source", state)
			if _, err := CanonicalizeReplacementProviderEvidenceBundle(bundle); err == nil || !strings.Contains(err.Error(), "unknown, untrusted, or revoked") {
				t.Fatalf("expected trust failure, got %v", err)
			}
		})
	}
}

func TestReplacementProviderEvidenceRejectsHiddenProvider(t *testing.T) {
	bundle := testReplacementProviderEvidenceBundle(t)
	setProviderAssertionState(t, &bundle, "visibility", "primary.source", "hidden")
	if _, err := CanonicalizeReplacementProviderEvidenceBundle(bundle); err == nil || !strings.Contains(err.Error(), "hidden, removed, or unknown") {
		t.Fatalf("expected hidden provider failure, got %v", err)
	}
}

func TestReplacementProviderEvidenceRejectsUnsupportedProvider(t *testing.T) {
	bundle := testReplacementProviderEvidenceBundle(t)
	setProviderAssertionState(t, &bundle, "support", "primary.source", "unsupported")
	if _, err := CanonicalizeReplacementProviderEvidenceBundle(bundle); err == nil || !strings.Contains(err.Error(), "unsupported or unknown") {
		t.Fatalf("expected unsupported provider failure, got %v", err)
	}
}

func TestReplacementProviderEvidenceRejectsUnstableReleaseChannel(t *testing.T) {
	bundle := testReplacementProviderEvidenceBundle(t)
	setProviderAssertionState(t, &bundle, "release_channel", "primary.source", "prerelease")
	if _, err := CanonicalizeReplacementProviderEvidenceBundle(bundle); err == nil || !strings.Contains(err.Error(), "not stable") {
		t.Fatalf("expected unstable release channel failure, got %v", err)
	}
}

func TestReplacementProviderEvidenceRejectsInsufficientProvenance(t *testing.T) {
	bundle := testReplacementProviderEvidenceBundle(t)
	setProviderAssertionState(t, &bundle, "provenance", "primary.source", "claim_only")
	if _, err := CanonicalizeReplacementProviderEvidenceBundle(bundle); err == nil || !strings.Contains(err.Error(), "insufficiently proven") {
		t.Fatalf("expected provenance failure, got %v", err)
	}
}

func TestReplacementProviderEvidenceRejectsMissingDimension(t *testing.T) {
	bundle := testReplacementProviderEvidenceBundle(t)
	filtered := bundle.Assertions[:0]
	for _, assertion := range bundle.Assertions {
		if assertion.Dimension != "maintenance" {
			filtered = append(filtered, assertion)
		}
	}
	bundle.Assertions = filtered
	bundle.BundleSHA256 = ""
	if _, err := CanonicalizeReplacementProviderEvidenceBundle(bundle); err == nil || !strings.Contains(err.Error(), "missing required dimension") {
		t.Fatalf("expected missing dimension failure, got %v", err)
	}
}

func TestReplacementProviderEvidenceRejectsSourceWithoutTrustEvidence(t *testing.T) {
	bundle := testReplacementProviderEvidenceBundle(t)
	bundle.Assertions = append(bundle.Assertions, ReplacementProviderAssertion{
		Dimension:            "support",
		SourceID:             "secondary.source",
		State:                "supported",
		ObservedUnix:         1000,
		TTLSeconds:           1200,
		EvidenceSHA256:       testProviderSHA("secondary-support"),
		ReviewEvidenceSHA256: testProviderSHA("secondary-support-review"),
	})
	bundle.BundleSHA256 = ""
	if _, err := CanonicalizeReplacementProviderEvidenceBundle(bundle); err == nil || !strings.Contains(err.Error(), "lacks exact trust evidence") {
		t.Fatalf("expected source trust coverage failure, got %v", err)
	}
}

func TestReplacementProviderEvidenceRejectsUnresolvedDisagreement(t *testing.T) {
	bundle := testReplacementProviderEvidenceBundle(t)
	bundle.Assertions = append(bundle.Assertions,
		ReplacementProviderAssertion{
			Dimension:            "trust",
			SourceID:             "secondary.source",
			State:                "trusted_secondary",
			ObservedUnix:         1000,
			TTLSeconds:           1200,
			EvidenceSHA256:       testProviderSHA("secondary-trust"),
			ReviewEvidenceSHA256: testProviderSHA("secondary-trust-review"),
		},
		ReplacementProviderAssertion{
			Dimension:            "maintenance",
			SourceID:             "secondary.source",
			State:                "maintained",
			ObservedUnix:         1000,
			TTLSeconds:           1200,
			EvidenceSHA256:       testProviderSHA("secondary-maintenance"),
			ReviewEvidenceSHA256: testProviderSHA("secondary-maintenance-review"),
		},
	)
	bundle.Disagreements = []ReplacementProviderDisagreement{{
		Dimension:            "maintenance",
		SourceIDs:            []string{"primary.source", "secondary.source"},
		EvidenceSHA256:       testProviderSHA("maintenance-disagreement"),
		ReviewEvidenceSHA256: testProviderSHA("maintenance-disagreement-review"),
	}}
	bundle.BundleSHA256 = ""
	if _, err := CanonicalizeReplacementProviderEvidenceBundle(bundle); err == nil || !strings.Contains(err.Error(), "unresolved disagreement") {
		t.Fatalf("expected unresolved disagreement failure, got %v", err)
	}
}

func TestReplacementProviderEvidenceRejectsReuseWindowDrift(t *testing.T) {
	bundle := testReplacementProviderEvidenceBundle(t)
	bundle.ReusableUntilUnix++
	bundle.BundleSHA256 = replacementProviderEvidenceIdentity(bundle)
	if err := ValidateReplacementProviderEvidenceBundle(bundle); err == nil || !strings.Contains(err.Error(), "reuse window drift") {
		t.Fatalf("expected reuse window drift failure, got %v", err)
	}
}

func TestReplacementProviderEvidenceIsDeterministicAcrossInputOrder(t *testing.T) {
	want := testReplacementProviderEvidenceBundle(t)
	input := want
	input.BundleSHA256 = ""
	input.ReusableUntilUnix = 0
	input.Assertions = append([]ReplacementProviderAssertion(nil), want.Assertions...)
	for left, right := 0, len(input.Assertions)-1; left < right; left, right = left+1, right-1 {
		input.Assertions[left], input.Assertions[right] = input.Assertions[right], input.Assertions[left]
	}
	got, err := CanonicalizeReplacementProviderEvidenceBundle(input)
	if err != nil {
		t.Fatalf("CanonicalizeReplacementProviderEvidenceBundle() error = %v", err)
	}
	if got.BundleSHA256 != want.BundleSHA256 {
		t.Fatalf("bundle identity changed across input order: got %s want %s", got.BundleSHA256, want.BundleSHA256)
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("canonical provider evidence changed across input order")
	}
}

func testReplacementProviderEvidenceBundle(t *testing.T) ReplacementProviderEvidenceBundle {
	t.Helper()
	bundle := ReplacementProviderEvidenceBundle{
		SchemaVersion:           ReplacementProviderEvidenceSchemaVersion,
		CandidateID:             "replacement.candidate",
		CandidateIdentitySHA256: testProviderSHA("replacement-candidate"),
		EvaluationUnix:          1100,
		Assertions: []ReplacementProviderAssertion{
			providerAssertion("maintenance", "maintained"),
			providerAssertion("provenance", "origin_verified"),
			providerAssertion("release_channel", "stable"),
			providerAssertion("support", "supported"),
			providerAssertion("trust", "trusted_primary"),
			providerAssertion("visibility", "visible"),
		},
		ProposalOnly: true,
	}
	canonical, err := CanonicalizeReplacementProviderEvidenceBundle(bundle)
	if err != nil {
		t.Fatalf("canonical provider evidence: %v", err)
	}
	return canonical
}

func providerAssertion(dimension, state string) ReplacementProviderAssertion {
	return ReplacementProviderAssertion{
		Dimension:            dimension,
		SourceID:             "primary.source",
		State:                state,
		ObservedUnix:         1000,
		TTLSeconds:           1200,
		EvidenceSHA256:       testProviderSHA(dimension + "-evidence"),
		ReviewEvidenceSHA256: testProviderSHA(dimension + "-review"),
	}
}

func setProviderAssertionState(t *testing.T, bundle *ReplacementProviderEvidenceBundle, dimension, sourceID, state string) {
	t.Helper()
	for index := range bundle.Assertions {
		if bundle.Assertions[index].Dimension == dimension && bundle.Assertions[index].SourceID == sourceID {
			bundle.Assertions[index].State = state
			bundle.BundleSHA256 = ""
			bundle.ReusableUntilUnix = 0
			return
		}
	}
	t.Fatalf("assertion %s/%s not found", dimension, sourceID)
}

func testProviderSHA(label string) string {
	sum := sha256.Sum256([]byte(label))
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
