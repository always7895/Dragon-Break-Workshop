package retentionplan

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"math"
	"os"
	"path/filepath"
	"reflect"
	"regexp"
	"strings"
	"testing"
)

func deferredReclaimTestHash(label string) string {
	sum := sha256.Sum256([]byte(label))
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func validEvent143ReadinessAndClosureFixture() (PreDeleteDeletionFinalReadinessAdmission, PreDeleteDeletionDevelopmentClosure) {
	readiness := PreDeleteDeletionFinalReadinessAdmission{
		SchemaVersion:                       PreDeleteDeletionFinalReadinessAdmissionSchemaVersion,
		Event:                               EventNumber,
		ParentEvent:                         ParentEventNumber,
		AuthorizationDocumentSHA256:         deferredReclaimTestHash("authorization-document"),
		AuthorizationSHA256:                 deferredReclaimTestHash("authorization"),
		AuthorizationAdmissionSHA256:        deferredReclaimTestHash("authorization-admission"),
		EvidenceDocumentSHA256:              deferredReclaimTestHash("evidence-document"),
		EvidenceSHA256:                      deferredReclaimTestHash("evidence"),
		AdmissionUnix:                       1_800_700_000,
		ObserverID:                          "observer-a",
		LeaseAuthorityID:                    "lease-authority-b",
		ReviewerID:                          "reviewer-c",
		ArtifactCount:                       2,
		FreshWithinAuthorizationWindow:      true,
		CompleteArtifactCoverage:            true,
		ExactAuthorizationBinding:           true,
		IndependentObserverLeaseReviewer:    true,
		AllFinalIdentitiesMatched:           true,
		AllExternalLeaseCASAcquired:         true,
		AllFinalComparesPerformedUnderLease: true,
		PreconditionsCompleteAsEvidence:     true,
		SeparateExecutionGateStillRequired:  true,
		Safety: SafetyBoundary{
			DevelopmentOnly: true,
			PlanningOnly:    true,
		},
		Items: []PreDeleteDeletionFinalReadinessItem{
			{
				ArtifactID:                   "legacy.texture.pack",
				AuthorizationItemSHA256:      deferredReclaimTestHash("authorization-item-legacy"),
				FinalSourceIdentitySHA256:    deferredReclaimTestHash("event144-source-legacy"),
				FinalContentSHA256:           deferredReclaimTestHash("event144-content-legacy"),
				FinalArtifactInputSHA256:     deferredReclaimTestHash("event144-input-legacy"),
				FinalIdentityEvidenceSHA256:  deferredReclaimTestHash("identity-evidence-legacy"),
				LeaseCASEvidenceSHA256:       deferredReclaimTestHash("lease-evidence-legacy"),
				IndependentReviewSHA256:      deferredReclaimTestHash("review-evidence-legacy"),
				LeaseScope:                   PreDeleteDeletionExecutionLeaseScope,
				LeaseGeneration:              1,
				LeaseAcquiredAtUnix:          1_800_699_990,
				LeaseExpiresAtUnix:           1_800_700_010,
				FinalIdentityComparedAtUnix:  1_800_699_995,
				FinalIdentityMatched:         true,
				ExternalLeaseCASAcquired:     true,
				ComparePerformedUnderLease:   true,
				DeletionAuthorized:           false,
				FilesystemMutationAuthorized: false,
			},
			{
				ArtifactID:                   "superseded.patch",
				AuthorizationItemSHA256:      deferredReclaimTestHash("authorization-item-patch"),
				FinalSourceIdentitySHA256:    deferredReclaimTestHash("event144-source-patch"),
				FinalContentSHA256:           deferredReclaimTestHash("event144-content-patch"),
				FinalArtifactInputSHA256:     deferredReclaimTestHash("event144-input-patch"),
				FinalIdentityEvidenceSHA256:  deferredReclaimTestHash("identity-evidence-patch"),
				LeaseCASEvidenceSHA256:       deferredReclaimTestHash("lease-evidence-patch"),
				IndependentReviewSHA256:      deferredReclaimTestHash("review-evidence-patch"),
				LeaseScope:                   PreDeleteDeletionExecutionLeaseScope,
				LeaseGeneration:              2,
				LeaseAcquiredAtUnix:          1_800_699_990,
				LeaseExpiresAtUnix:           1_800_700_010,
				FinalIdentityComparedAtUnix:  1_800_699_996,
				FinalIdentityMatched:         true,
				ExternalLeaseCASAcquired:     true,
				ComparePerformedUnderLease:   true,
				DeletionAuthorized:           false,
				FilesystemMutationAuthorized: false,
			},
		},
	}
	readiness.AdmissionSHA256 = preDeleteDeletionFinalReadinessAdmissionIdentity(readiness)

	closure := PreDeleteDeletionDevelopmentClosure{
		SchemaVersion:                    PreDeleteDeletionDevelopmentClosureSchemaVersion,
		Event:                            EventNumber,
		ParentEvent:                      ParentEventNumber,
		FinalReadinessAdmissionSHA256:    readiness.AdmissionSHA256,
		ArtifactCount:                    readiness.ArtifactCount,
		PreconditionsCompleteAsEvidence:  true,
		FinalIdentityCompareSatisfied:    true,
		ExternalLeaseCASSatisfied:        true,
		ExecutionBlockedByStandingPolicy: true,
		ExplicitPolicyChangeRequired:     true,
		SeparateExecutionGateRequired:    true,
		DevelopmentEvidenceOnly:          true,
		ProposalOnly:                     true,
		ProductionScopeIncluded:          false,
		Safety: SafetyBoundary{
			DevelopmentOnly: true,
			PlanningOnly:    true,
		},
	}
	closure.ClosureSHA256 = preDeleteDeletionDevelopmentClosureIdentity(closure)
	return readiness, closure
}

func deferredReclaimCandidatesFixture() []DeferredReclaimCandidate {
	return []DeferredReclaimCandidate{
		{
			LogicalArtifactID:    "legacy.texture.pack",
			SourceIdentitySHA256: deferredReclaimTestHash("event144-source-legacy"),
			ContentSHA256:        deferredReclaimTestHash("event144-content-legacy"),
			ExpectedReclaimBytes: 4096,
		},
		{
			LogicalArtifactID:    "superseded.patch",
			SourceIdentitySHA256: deferredReclaimTestHash("event144-source-patch"),
			ContentSHA256:        deferredReclaimTestHash("event144-content-patch"),
			ExpectedReclaimBytes: 2048,
		},
	}
}

func TestBuildDeferredReclaimLedgerKeepsCapacityCreditAtZeroBeforeDeletionProof(t *testing.T) {
	readiness, closure := validEvent143ReadinessAndClosureFixture()
	ledger, err := BuildDeferredReclaimLedger(closure, readiness, deferredReclaimCandidatesFixture())
	if err != nil {
		t.Fatalf("BuildDeferredReclaimLedger: %v", err)
	}
	if ledger.SchemaVersion != DeferredReclaimLedgerSchemaVersion || ledger.Event != DeferredReclaimEventNumber || ledger.ParentEvent != DeferredReclaimParentEventNumber {
		t.Fatal("unexpected deferred reclaim ledger identity")
	}
	if ledger.Event143DevelopmentClosureSHA256 != closure.ClosureSHA256 || ledger.ItemCount != 2 || ledger.ExpectedReclaimBytes != 6144 || ledger.PendingReclaimBytes != 6144 {
		t.Fatalf("unexpected reclaim accounting or parent binding: %+v", ledger)
	}
	if ledger.ConfirmedReclaimBytes != 0 || ledger.CapacityCreditBytes != 0 || ledger.DeletionObserved || ledger.CapacityCreditAuthorized {
		t.Fatal("deferred reclaim ledger granted capacity credit before external deletion proof")
	}
	if !ledger.NoCapacityAssumptionBeforeProof || !ledger.ExternalDeletionEvidenceRequired || !ledger.SeparatePostDeleteEvidenceGateRequired || !ledger.DevelopmentEvidenceOnly || !ledger.PlanningOnly || ledger.ProductionScopeIncluded {
		t.Fatal("deferred reclaim ledger governance boundary is incomplete")
	}
	if safetyBoundaryOpened(ledger.Safety) {
		t.Fatal("deferred reclaim ledger widened execution authority")
	}
	for _, item := range ledger.Items {
		if item.Status != DeferredReclaimStatusPendingExternalDeletion || !item.ExternalDeletionNeeded || item.ConfirmedReclaimBytes != 0 || item.CapacityCreditBytes != 0 {
			t.Fatalf("item improperly credited before deletion proof: %+v", item)
		}
	}
	if !validUpperSHA256(ledger.LedgerSHA256) || ledger.LedgerSHA256 != deferredReclaimLedgerIdentity(ledger) {
		t.Fatal("deferred reclaim ledger semantic identity is invalid")
	}
}

func TestBuildDeferredReclaimLedgerIsDeterministicAcrossInputOrder(t *testing.T) {
	readiness, closure := validEvent143ReadinessAndClosureFixture()
	candidates := deferredReclaimCandidatesFixture()
	forward, err := BuildDeferredReclaimLedger(closure, readiness, candidates)
	if err != nil {
		t.Fatalf("forward build: %v", err)
	}
	reverse := []DeferredReclaimCandidate{candidates[1], candidates[0]}
	backward, err := BuildDeferredReclaimLedger(closure, readiness, reverse)
	if err != nil {
		t.Fatalf("reverse build: %v", err)
	}
	if !reflect.DeepEqual(forward, backward) {
		t.Fatalf("deferred reclaim ledger depends on caller order\nforward=%+v\nreverse=%+v", forward, backward)
	}
}

func TestBuildDeferredReclaimLedgerRejectsParentOrCandidateDrift(t *testing.T) {
	readiness, closure := validEvent143ReadinessAndClosureFixture()
	closure.DeletionAuthorized = true
	closure.ClosureSHA256 = preDeleteDeletionDevelopmentClosureIdentity(closure)
	if _, err := BuildDeferredReclaimLedger(closure, readiness, deferredReclaimCandidatesFixture()); err == nil {
		t.Fatal("expected authority drift rejection")
	}

	readiness, closure = validEvent143ReadinessAndClosureFixture()
	readiness.Items[0].FinalContentSHA256 = deferredReclaimTestHash("tampered-parent")
	readiness.AdmissionSHA256 = preDeleteDeletionFinalReadinessAdmissionIdentity(readiness)
	if _, err := BuildDeferredReclaimLedger(closure, readiness, deferredReclaimCandidatesFixture()); err == nil {
		t.Fatal("expected exact Event143 parent binding rejection")
	}

	cases := []struct {
		name       string
		candidates []DeferredReclaimCandidate
	}{
		{
			name: "duplicate logical identity",
			candidates: func() []DeferredReclaimCandidate {
				items := deferredReclaimCandidatesFixture()
				items[1].LogicalArtifactID = items[0].LogicalArtifactID
				return items
			}(),
		},
		{
			name: "unknown logical identity",
			candidates: []DeferredReclaimCandidate{
				{
					LogicalArtifactID:    "invented.artifact",
					SourceIdentitySHA256: deferredReclaimTestHash("source"),
					ContentSHA256:        deferredReclaimTestHash("content"),
					ExpectedReclaimBytes: 1,
				},
				deferredReclaimCandidatesFixture()[1],
			},
		},
		{
			name: "invalid hash",
			candidates: func() []DeferredReclaimCandidate {
				items := deferredReclaimCandidatesFixture()
				items[0].SourceIdentitySHA256 = "BAD"
				return items
			}(),
		},
		{
			name: "zero bytes",
			candidates: func() []DeferredReclaimCandidate {
				items := deferredReclaimCandidatesFixture()
				items[0].ExpectedReclaimBytes = 0
				return items
			}(),
		},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			readiness, closure := validEvent143ReadinessAndClosureFixture()
			if _, err := BuildDeferredReclaimLedger(closure, readiness, tc.candidates); err == nil {
				t.Fatal("expected fail-closed candidate rejection")
			}
		})
	}
}

func TestBuildDeferredReclaimLedgerRejectsByteAccountingOverflow(t *testing.T) {
	readiness, closure := validEvent143ReadinessAndClosureFixture()
	candidates := deferredReclaimCandidatesFixture()
	candidates[0].ExpectedReclaimBytes = math.MaxUint64
	candidates[1].ExpectedReclaimBytes = 1
	if _, err := BuildDeferredReclaimLedger(closure, readiness, candidates); err == nil {
		t.Fatal("expected overflow rejection")
	}
}

func TestEvent144DeferredReclaimContractBindsExactDevelopmentFiles(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	contractPath := filepath.Join(root, "config", "event144-deferred-reclaim-contract.json")
	raw, err := os.ReadFile(contractPath)
	if err != nil {
		t.Fatalf("read deferred reclaim contract: %v", err)
	}
	var contract struct {
		SchemaVersion                              string `json:"schema_version"`
		Event                                      int    `json:"event"`
		ParentEvent                                int    `json:"parent_event"`
		DevelopmentOnly                            bool   `json:"development_only"`
		PlanningOnly                               bool   `json:"planning_only"`
		ValidatedEvent143ClosureReceiptRequired    bool   `json:"validated_event143_development_closure_receipt_required"`
		ExactEvent143FinalReadinessBindingRequired bool   `json:"exact_event143_final_readiness_binding_required"`
		MaxItems                                   int    `json:"max_items"`
		NoCapacityAssumptionBeforeProof            bool   `json:"no_capacity_assumption_before_proof"`
		ExternalDeletionEvidenceRequired           bool   `json:"external_deletion_evidence_required"`
		SeparatePostDeleteEvidenceGateRequired     bool   `json:"separate_post_delete_evidence_gate_required"`
		DeletionObservedByGate                     bool   `json:"deletion_observed_by_gate"`
		CapacityCreditAuthorizedByGate             bool   `json:"capacity_credit_authorized_by_gate"`
		ProductionScopeIncluded                    bool   `json:"production_scope_included"`
		BoundFiles                                 map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
	}
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatalf("decode deferred reclaim contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event144-deferred-reclaim-contract.v1" || contract.Event != DeferredReclaimEventNumber || contract.ParentEvent != DeferredReclaimParentEventNumber || !contract.DevelopmentOnly || !contract.PlanningOnly || !contract.ValidatedEvent143ClosureReceiptRequired || !contract.ExactEvent143FinalReadinessBindingRequired || contract.MaxItems != MaxDeferredReclaimItems {
		t.Fatalf("unexpected deferred reclaim contract identity: %+v", contract)
	}
	if !contract.NoCapacityAssumptionBeforeProof || !contract.ExternalDeletionEvidenceRequired || !contract.SeparatePostDeleteEvidenceGateRequired || contract.DeletionObservedByGate || contract.CapacityCreditAuthorizedByGate || contract.ProductionScopeIncluded {
		t.Fatal("deferred reclaim contract widened capacity or execution authority")
	}
	if len(contract.BoundFiles) < 7 {
		t.Fatalf("deferred reclaim contract bound-file coverage is incomplete: %d", len(contract.BoundFiles))
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	for relative, binding := range contract.BoundFiles {
		clean := filepath.ToSlash(relative)
		if !sha40.MatchString(binding.GitBlobSHA) || filepath.IsAbs(relative) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") {
			t.Fatalf("unsafe or invalid bound file identity: %s", relative)
		}
		data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(relative)))
		if err != nil {
			t.Fatalf("read bound file %s: %v", relative, err)
		}
		if actual := gitBlobSHA1(data); actual != binding.GitBlobSHA {
			t.Fatalf("bound blob mismatch for %s: got %s want %s", relative, actual, binding.GitBlobSHA)
		}
	}
}
