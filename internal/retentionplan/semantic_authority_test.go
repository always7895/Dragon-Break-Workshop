package retentionplan

import (
	"encoding/json"
	"sort"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/workproductindex"
)

func TestBuildWithSemanticAuthorityRegistryBindsCompleteAuthorityWithoutCompletingTrust(t *testing.T) {
	retentionRaw, event134Raw, index, semanticRaw, trustRaw := semanticAuthorityInputs(t)
	registry := semanticAuthorityRegistryFixture(t, retentionRaw, event134Raw, index, semanticRaw, trustRaw)
	authorityRaw := marshalSemanticAuthorityRegistry(t, registry)

	admission, err := BuildWithSemanticAuthorityRegistry(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw)
	if err != nil {
		t.Fatalf("BuildWithSemanticAuthorityRegistry() error = %v", err)
	}
	if !admission.CompleteSourceReviewerIdentityCoverage || !admission.ExactRoleKindTrustScope || !admission.AuthorityEvidenceIndependent || !admission.TrustedAuthorityRegistryBound {
		t.Fatalf("semantic authority binding is incomplete: %+v", admission)
	}
	if admission.SemanticEvidenceTrustComplete || admission.CallerSemanticClaimsAuthoritative || admission.StrictAdmissionSafeToDeleteEnabled || admission.DeletionExecutorIncluded {
		t.Fatal("authority-registry binding must not complete semantic trust or enable deletion classification")
	}
	if !admission.ImmediatePreDeleteRevalidation || safetyBoundaryOpened(admission.Safety) {
		t.Fatal("authority-registry binding weakened the standing safety boundary")
	}
	if admission.DerivedPlan.Counts.SafeToDelete != 0 || admission.DerivedPlan.Counts.KeepUntilModsetFreeze != 1 {
		t.Fatalf("unexpected authority-bound derived counts: %+v", admission.DerivedPlan.Counts)
	}
	decision := admission.DerivedPlan.Decisions[0]
	if decision.Disposition != DispositionKeepUntilFreeze || decision.DeletionAuthorized {
		t.Fatalf("authority-bound classification has unsafe decision: %+v", decision)
	}
	if len(decision.Blockers) != 1 || decision.Blockers[0] != BlockSemanticEvidenceTrust {
		t.Fatalf("authority-bound blockers = %#v", decision.Blockers)
	}
	if len(admission.Entries) != 8 || len(admission.Bindings) != 4 {
		t.Fatalf("unexpected authority accounting: entries=%d bindings=%d", len(admission.Entries), len(admission.Bindings))
	}
	if !validUpperSHA256(admission.AuthorityRegistryRawSHA256) || !validUpperSHA256(admission.AuthorityRegistrySHA256) || !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != semanticAuthorityAdmissionIdentity(admission) {
		t.Fatal("semantic authority admission identity is invalid")
	}
}

func TestBuildWithSemanticAuthorityRegistryRejectsCoverageScopeAndRoleDrift(t *testing.T) {
	retentionRaw, event134Raw, index, semanticRaw, trustRaw := semanticAuthorityInputs(t)
	base := semanticAuthorityRegistryFixture(t, retentionRaw, event134Raw, index, semanticRaw, trustRaw)

	missing := base
	missing.Entries = append([]SemanticAuthorityEntry(nil), base.Entries[:len(base.Entries)-1]...)
	if _, err := BuildWithSemanticAuthorityRegistry(retentionRaw, event134Raw, index, semanticRaw, trustRaw, marshalSemanticAuthorityRegistry(t, missing)); err == nil || !strings.Contains(err.Error(), "exact identity coverage") {
		t.Fatalf("missing authority coverage error = %v", err)
	}

	scopeDrift := cloneSemanticAuthorityRegistry(base)
	sourceIndex := firstSemanticAuthorityRoleIndex(t, scopeDrift.Entries, SemanticAuthorityRoleSource)
	scopeDrift.Entries[sourceIndex].AllowedTrustStates = []string{SemanticTrustPrimary, SemanticTrustSecondary}
	if _, err := BuildWithSemanticAuthorityRegistry(retentionRaw, event134Raw, index, semanticRaw, trustRaw, marshalSemanticAuthorityRegistry(t, scopeDrift)); err == nil || !strings.Contains(err.Error(), "role/kind/trust scope") {
		t.Fatalf("authority trust-scope drift error = %v", err)
	}

	roleDrift := cloneSemanticAuthorityRegistry(base)
	reviewerIndex := firstSemanticAuthorityRoleIndex(t, roleDrift.Entries, SemanticAuthorityRoleReviewer)
	roleDrift.Entries[reviewerIndex].Role = SemanticAuthorityRoleSource
	roleDrift.Entries[reviewerIndex].AllowedTrustStates = []string{SemanticTrustPrimary}
	sortSemanticAuthorityEntries(roleDrift.Entries)
	if _, err := BuildWithSemanticAuthorityRegistry(retentionRaw, event134Raw, index, semanticRaw, trustRaw, marshalSemanticAuthorityRegistry(t, roleDrift)); err == nil {
		t.Fatal("authority role drift was accepted")
	}
}

func TestBuildWithSemanticAuthorityRegistryRejectsStaleRevokedSyntheticAndEvidenceReuse(t *testing.T) {
	retentionRaw, event134Raw, index, semanticRaw, trustRaw := semanticAuthorityInputs(t)
	base := semanticAuthorityRegistryFixture(t, retentionRaw, event134Raw, index, semanticRaw, trustRaw)

	cases := []struct {
		name      string
		wantError string
		mutate    func(*SemanticAuthorityRegistry)
	}{
		{
			name:      "stale",
			wantError: "stale or has invalid bounded TTL",
			mutate: func(registry *SemanticAuthorityRegistry) {
				registry.Entries[0].ObservedAtUnix = registry.EvaluationUnix - MaxSemanticAuthorityTTLSeconds - 1
				registry.Entries[0].TTLSeconds = MaxSemanticAuthorityTTLSeconds
			},
		},
		{
			name:      "revoked",
			wantError: "incomplete, revoked, or synthetic",
			mutate:    func(registry *SemanticAuthorityRegistry) { registry.Entries[0].Revoked = true },
		},
		{
			name:      "synthetic",
			wantError: "incomplete, revoked, or synthetic",
			mutate:    func(registry *SemanticAuthorityRegistry) { registry.Entries[0].Synthetic = true },
		},
		{
			name:      "fact_evidence_reuse",
			wantError: "reuses semantic fact/source/review evidence",
			mutate: func(registry *SemanticAuthorityRegistry) {
				trustAdmission, err := BuildWithTrustedSemanticEvidence(retentionRaw, event134Raw, index, semanticRaw, trustRaw)
				if err != nil {
					t.Fatalf("build trust admission: %v", err)
				}
				registry.Entries[0].AuthorityEvidenceSHA256 = trustAdmission.Assertions[0].EvidenceSHA256
			},
		},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			registry := cloneSemanticAuthorityRegistry(base)
			tc.mutate(&registry)
			_, err := BuildWithSemanticAuthorityRegistry(retentionRaw, event134Raw, index, semanticRaw, trustRaw, marshalSemanticAuthorityRegistry(t, registry))
			if err == nil || !strings.Contains(err.Error(), tc.wantError) {
				t.Fatalf("error = %v", err)
			}
		})
	}
}

func TestBuildWithSemanticAuthorityRegistryPreservesCanonicalIdentityAcrossEntryPermutation(t *testing.T) {
	retentionRaw, event134Raw, index, semanticRaw, trustRaw := semanticAuthorityInputs(t)
	firstRegistry := semanticAuthorityRegistryFixture(t, retentionRaw, event134Raw, index, semanticRaw, trustRaw)
	secondRegistry := cloneSemanticAuthorityRegistry(firstRegistry)
	for left, right := 0, len(secondRegistry.Entries)-1; left < right; left, right = left+1, right-1 {
		secondRegistry.Entries[left], secondRegistry.Entries[right] = secondRegistry.Entries[right], secondRegistry.Entries[left]
	}

	first, err := BuildWithSemanticAuthorityRegistry(retentionRaw, event134Raw, index, semanticRaw, trustRaw, marshalSemanticAuthorityRegistry(t, firstRegistry))
	if err != nil {
		t.Fatalf("first authority admission error = %v", err)
	}
	second, err := BuildWithSemanticAuthorityRegistry(retentionRaw, event134Raw, index, semanticRaw, trustRaw, marshalSemanticAuthorityRegistry(t, secondRegistry))
	if err != nil {
		t.Fatalf("second authority admission error = %v", err)
	}
	if first.AuthorityRegistrySHA256 != second.AuthorityRegistrySHA256 || first.DerivedPlan.PlanSHA256 != second.DerivedPlan.PlanSHA256 {
		t.Fatal("authority registry entry permutation changed canonical semantics")
	}
	if first.AuthorityRegistryRawSHA256 == second.AuthorityRegistryRawSHA256 || first.AdmissionSHA256 == second.AdmissionSHA256 {
		t.Fatal("authority registry exact raw byte binding did not capture entry-order drift")
	}
}

func TestBuildWithSemanticAuthorityRegistryRejectsNonCanonicalJSONAndTrustAdmissionDrift(t *testing.T) {
	retentionRaw, event134Raw, index, semanticRaw, trustRaw := semanticAuthorityInputs(t)
	registry := semanticAuthorityRegistryFixture(t, retentionRaw, event134Raw, index, semanticRaw, trustRaw)

	drift := cloneSemanticAuthorityRegistry(registry)
	drift.SemanticTrustAdmissionSHA256 = strings.Repeat("0", 64)
	if _, err := BuildWithSemanticAuthorityRegistry(retentionRaw, event134Raw, index, semanticRaw, trustRaw, marshalSemanticAuthorityRegistry(t, drift)); err == nil || !strings.Contains(err.Error(), "does not bind exact semantic trust admission") {
		t.Fatalf("semantic trust admission drift error = %v", err)
	}

	raw := marshalSemanticAuthorityRegistry(t, registry)
	raw = []byte(strings.Replace(string(raw), `"schema_version"`, `"Schema_version"`, 1))
	if _, err := BuildWithSemanticAuthorityRegistry(retentionRaw, event134Raw, index, semanticRaw, trustRaw, raw); err == nil || !strings.Contains(err.Error(), "canonical lowercase snake_case") {
		t.Fatalf("noncanonical authority registry error = %v", err)
	}
}

func semanticAuthorityInputs(t *testing.T) ([]byte, []byte, workproductindex.IndexDocument, []byte, []byte) {
	t.Helper()
	event134Raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	retentionRaw := marshalRetentionFixture(t, input)
	semanticBundle := semanticEvidenceFixture(input.EvaluationUnix)
	semanticRaw := marshalSemanticBundle(t, semanticBundle)
	trustRaw := marshalSemanticTrustFixture(t, retentionRaw, event134Raw, index, semanticRaw, semanticBundle)
	return retentionRaw, event134Raw, index, semanticRaw, trustRaw
}

func semanticAuthorityRegistryFixture(t *testing.T, retentionRaw, event134Raw []byte, index workproductindex.IndexDocument, semanticRaw, trustRaw []byte) SemanticAuthorityRegistry {
	t.Helper()
	trustAdmission, err := BuildWithTrustedSemanticEvidence(retentionRaw, event134Raw, index, semanticRaw, trustRaw)
	if err != nil {
		t.Fatalf("build trust admission for authority fixture: %v", err)
	}

	type fixtureScope struct {
		role        string
		kinds       map[string]struct{}
		trustStates map[string]struct{}
	}
	scopes := make(map[string]*fixtureScope, len(trustAdmission.Assertions)*2)
	add := func(id, role, kind, trustState string) {
		key := semanticAuthorityKey(id, role)
		scope := scopes[key]
		if scope == nil {
			scope = &fixtureScope{role: role, kinds: map[string]struct{}{}, trustStates: map[string]struct{}{}}
			scopes[key] = scope
		}
		scope.kinds[kind] = struct{}{}
		if role == SemanticAuthorityRoleSource {
			scope.trustStates[trustState] = struct{}{}
		}
	}
	for _, assertion := range trustAdmission.Assertions {
		add(assertion.SourceID, SemanticAuthorityRoleSource, assertion.Kind, assertion.TrustState)
		add(assertion.ReviewerID, SemanticAuthorityRoleReviewer, assertion.Kind, "")
	}

	entries := make([]SemanticAuthorityEntry, 0, len(scopes))
	for key, scope := range scopes {
		parts := strings.SplitN(key, "\x00", 2)
		if len(parts) != 2 {
			t.Fatalf("invalid fixture authority key %q", key)
		}
		kinds := mapKeysSorted(scope.kinds)
		trustStates := mapKeysSorted(scope.trustStates)
		entries = append(entries, SemanticAuthorityEntry{
			AuthorityID:             parts[1],
			Role:                    scope.role,
			AllowedSemanticKinds:    kinds,
			AllowedTrustStates:      trustStates,
			AuthorityEvidenceSHA256: canonicalIdentity([]string{"authority", scope.role, parts[1]}),
			ObservedAtUnix:          trustAdmission.DerivedPlan.EvaluationUnix - 15,
			TTLSeconds:              3600,
			ReviewComplete:          true,
		})
	}
	sortSemanticAuthorityEntries(entries)
	return SemanticAuthorityRegistry{
		SchemaVersion:                SemanticAuthorityRegistrySchemaVersion,
		EvaluationUnix:               trustAdmission.DerivedPlan.EvaluationUnix,
		SemanticTrustAdmissionSHA256: trustAdmission.AdmissionSHA256,
		Entries:                      entries,
	}
}

func mapKeysSorted(values map[string]struct{}) []string {
	keys := make([]string, 0, len(values))
	for value := range values {
		keys = append(keys, value)
	}
	sort.Strings(keys)
	return keys
}

func cloneSemanticAuthorityRegistry(registry SemanticAuthorityRegistry) SemanticAuthorityRegistry {
	copy := registry
	copy.Entries = append([]SemanticAuthorityEntry(nil), registry.Entries...)
	for index := range copy.Entries {
		copy.Entries[index].AllowedSemanticKinds = append([]string(nil), copy.Entries[index].AllowedSemanticKinds...)
		copy.Entries[index].AllowedTrustStates = append([]string(nil), copy.Entries[index].AllowedTrustStates...)
	}
	return copy
}

func firstSemanticAuthorityRoleIndex(t *testing.T, entries []SemanticAuthorityEntry, role string) int {
	t.Helper()
	for index, entry := range entries {
		if entry.Role == role {
			return index
		}
	}
	t.Fatalf("fixture contains no authority role %q", role)
	return -1
}

func marshalSemanticAuthorityRegistry(t *testing.T, registry SemanticAuthorityRegistry) []byte {
	t.Helper()
	raw, err := json.Marshal(registry)
	if err != nil {
		t.Fatalf("marshal semantic authority registry: %v", err)
	}
	return raw
}
