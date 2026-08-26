package retentionplan

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"testing"
)

func TestAdmitPreDeleteDeletionFinalReadinessAcceptsExactEvidenceButKeepsExecutionClosed(t *testing.T) {
	fixture := finalReadinessFixture(t, 1_800_500_000)
	admission, err := AdmitPreDeleteDeletionFinalReadiness(
		fixture.base.retentionRaw,
		fixture.base.event134Raw,
		fixture.base.index,
		fixture.base.semanticRaw,
		fixture.base.trustRaw,
		fixture.base.authorityRegistryRaw,
		fixture.base.observationResultRaw,
		fixture.base.observationAuthorizationRaw,
		fixture.proposalRaw,
		fixture.requestRaw,
		fixture.authorizationRaw,
		marshalDeletionFinalReadinessEvidence(t, fixture.readiness),
		fixture.base.observationAdmissionUnix,
		fixture.transactionAdmissionUnix,
		fixture.requestAdmissionUnix,
		fixture.authorizationAdmissionUnix,
		fixture.readinessAdmissionUnix,
	)
	if err != nil {
		t.Fatalf("AdmitPreDeleteDeletionFinalReadiness() error = %v", err)
	}
	if !admission.FreshWithinAuthorizationWindow || !admission.CompleteArtifactCoverage || !admission.ExactAuthorizationBinding || !admission.IndependentObserverLeaseReviewer || !admission.AllFinalIdentitiesMatched || !admission.AllExternalLeaseCASAcquired || !admission.AllFinalComparesPerformedUnderLease || !admission.PreconditionsCompleteAsEvidence || !admission.SeparateExecutionGateStillRequired {
		t.Fatalf("final readiness admission lost required prerequisites: %+v", admission)
	}
	if admission.TransactionReadyForExecution || admission.DeletionAuthorizedByGate || admission.FilesystemMutationAuthorizedByGate || admission.DeletionExecutorIncluded || safetyBoundaryOpened(admission.Safety) {
		t.Fatal("final readiness admission widened execution or deletion authority")
	}
	if admission.AuthorizationAdmissionSHA256 != fixture.authorizationAdmission.AdmissionSHA256 || admission.EvidenceDocumentSHA256 != upperSHA256Bytes(marshalDeletionFinalReadinessEvidence(t, fixture.readiness)) || admission.EvidenceSHA256 != fixture.readiness.EvidenceSHA256 || !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != preDeleteDeletionFinalReadinessAdmissionIdentity(admission) {
		t.Fatal("final readiness admission lost exact byte/evidence binding")
	}
}

func TestAdmitPreDeleteDeletionFinalReadinessRejectsIdentityDriftOrMissingLeaseCAS(t *testing.T) {
	fixture := finalReadinessFixture(t, 1_800_500_100)
	cases := []struct {
		name   string
		mutate func(*PreDeleteDeletionFinalReadinessEvidence)
	}{
		{
			name: "identity-drift",
			mutate: func(v *PreDeleteDeletionFinalReadinessEvidence) {
				v.Items[0].FinalContentSHA256 = differentUpperSHA256(v.Items[0].FinalContentSHA256)
			},
		},
		{
			name: "lease-cas-missing",
			mutate: func(v *PreDeleteDeletionFinalReadinessEvidence) {
				v.Items[0].ExternalLeaseCASAcquired = false
			},
		},
		{
			name: "compare-before-lease",
			mutate: func(v *PreDeleteDeletionFinalReadinessEvidence) {
				v.Items[0].FinalIdentityComparedAtUnix = v.Items[0].LeaseAcquiredAtUnix - 1
			},
		},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			candidate := fixture.readiness
			candidate.Items = append([]PreDeleteDeletionFinalReadinessItem(nil), fixture.readiness.Items...)
			tc.mutate(&candidate)
			candidate.EvidenceSHA256 = preDeleteDeletionFinalReadinessEvidenceIdentity(candidate)
			if _, err := AdmitPreDeleteDeletionFinalReadiness(
				fixture.base.retentionRaw,
				fixture.base.event134Raw,
				fixture.base.index,
				fixture.base.semanticRaw,
				fixture.base.trustRaw,
				fixture.base.authorityRegistryRaw,
				fixture.base.observationResultRaw,
				fixture.base.observationAuthorizationRaw,
				fixture.proposalRaw,
				fixture.requestRaw,
				fixture.authorizationRaw,
				marshalDeletionFinalReadinessEvidence(t, candidate),
				fixture.base.observationAdmissionUnix,
				fixture.transactionAdmissionUnix,
				fixture.requestAdmissionUnix,
				fixture.authorizationAdmissionUnix,
				fixture.readinessAdmissionUnix,
			); err == nil {
				t.Fatalf("%s readiness evidence was accepted", tc.name)
			}
		})
	}
}

func TestAdmitPreDeleteDeletionFinalReadinessRejectsSyntheticRevokedNonIndependentOrExpiredEvidence(t *testing.T) {
	fixture := finalReadinessFixture(t, 1_800_500_200)
	cases := []struct {
		name          string
		mutate        func(*PreDeleteDeletionFinalReadinessEvidence)
		admissionUnix int64
	}{
		{name: "synthetic", mutate: func(v *PreDeleteDeletionFinalReadinessEvidence) { v.Synthetic = true }, admissionUnix: fixture.readinessAdmissionUnix},
		{name: "revoked", mutate: func(v *PreDeleteDeletionFinalReadinessEvidence) { v.Revoked = true }, admissionUnix: fixture.readinessAdmissionUnix},
		{name: "non-independent", mutate: func(v *PreDeleteDeletionFinalReadinessEvidence) { v.ReviewerID = v.ObserverID }, admissionUnix: fixture.readinessAdmissionUnix},
		{name: "expired", mutate: func(v *PreDeleteDeletionFinalReadinessEvidence) {}, admissionUnix: fixture.readiness.ExpiresAtUnix + 1},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			candidate := fixture.readiness
			candidate.Items = append([]PreDeleteDeletionFinalReadinessItem(nil), fixture.readiness.Items...)
			tc.mutate(&candidate)
			candidate.EvidenceSHA256 = preDeleteDeletionFinalReadinessEvidenceIdentity(candidate)
			if _, err := AdmitPreDeleteDeletionFinalReadiness(
				fixture.base.retentionRaw,
				fixture.base.event134Raw,
				fixture.base.index,
				fixture.base.semanticRaw,
				fixture.base.trustRaw,
				fixture.base.authorityRegistryRaw,
				fixture.base.observationResultRaw,
				fixture.base.observationAuthorizationRaw,
				fixture.proposalRaw,
				fixture.requestRaw,
				fixture.authorizationRaw,
				marshalDeletionFinalReadinessEvidence(t, candidate),
				fixture.base.observationAdmissionUnix,
				fixture.transactionAdmissionUnix,
				fixture.requestAdmissionUnix,
				fixture.authorizationAdmissionUnix,
				tc.admissionUnix,
			); err == nil {
				t.Fatalf("%s readiness evidence was accepted", tc.name)
			}
		})
	}
}

func TestEvent143DeletionFinalReadinessContractBindsExactDevelopmentFiles(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	contractPath := filepath.Join(root, "config", "event143-predelete-deletion-final-readiness-contract.json")
	raw, err := os.ReadFile(contractPath)
	if err != nil {
		t.Fatalf("read final readiness contract: %v", err)
	}
	var contract struct {
		SchemaVersion                      string `json:"schema_version"`
		Event                              int    `json:"event"`
		ParentEvent                        int    `json:"parent_event"`
		DevelopmentOnly                    bool   `json:"development_only"`
		PlanningOnly                       bool   `json:"planning_only"`
		ValidatedAuthorizationRequired     bool   `json:"validated_execution_authorization_admission_required"`
		FinalIdentityCompareRequired       bool   `json:"final_identity_compare_required"`
		ExternalLeaseCASRequired           bool   `json:"external_lease_cas_required"`
		ComparePerformedUnderLeaseRequired bool   `json:"compare_performed_under_lease_required"`
		TransactionReadyForExecution       bool   `json:"transaction_ready_for_execution"`
		DeletionAuthorizedByGate           bool   `json:"deletion_authorized_by_gate"`
		FilesystemMutationAuthorizedByGate bool   `json:"filesystem_mutation_authorized_by_gate"`
		DeletionExecutorIncluded           bool   `json:"deletion_executor_included"`
		SeparateExecutionGateRequired      bool   `json:"separate_execution_gate_still_required"`
		BoundFiles                         map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
	}
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatalf("decode final readiness contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event143-predelete-deletion-final-readiness-contract.v1" || contract.Event != EventNumber || contract.ParentEvent != ParentEventNumber || !contract.DevelopmentOnly || !contract.PlanningOnly || !contract.ValidatedAuthorizationRequired {
		t.Fatalf("unexpected final readiness contract identity: %+v", contract)
	}
	if !contract.FinalIdentityCompareRequired || !contract.ExternalLeaseCASRequired || !contract.ComparePerformedUnderLeaseRequired || contract.TransactionReadyForExecution || contract.DeletionAuthorizedByGate || contract.FilesystemMutationAuthorizedByGate || contract.DeletionExecutorIncluded || !contract.SeparateExecutionGateRequired {
		t.Fatal("final readiness contract widened execution or deletion authority")
	}
	if len(contract.BoundFiles) < 6 {
		t.Fatalf("final readiness contract bound-file coverage is incomplete: %d", len(contract.BoundFiles))
	}
	for relative, binding := range contract.BoundFiles {
		if binding.GitBlobSHA == "" {
			t.Fatalf("empty Git blob binding: %s", relative)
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

type deletionFinalReadinessFixture struct {
	base                       deletionTransactionFixture
	proposalRaw                []byte
	requestRaw                 []byte
	authorizationRaw           []byte
	authorizationAdmission     PreDeleteDeletionExecutionAuthorizationAdmission
	readiness                  PreDeleteDeletionFinalReadinessEvidence
	transactionAdmissionUnix   int64
	requestAdmissionUnix       int64
	authorizationAdmissionUnix int64
	readinessAdmissionUnix     int64
}

func finalReadinessFixture(t *testing.T, observedUnix int64) deletionFinalReadinessFixture {
	t.Helper()
	base := validDeletionTransactionFixture(t, observedUnix)
	transactionAdmissionUnix := base.observedUnix + 25
	requestAdmissionUnix := base.observedUnix + 30
	authorizationAdmissionUnix := base.observedUnix + 32
	readinessAdmissionUnix := base.observedUnix + 34

	proposal, err := BuildPreDeleteDeletionTransactionProposal(base.retentionRaw, base.event134Raw, base.index, base.semanticRaw, base.trustRaw, base.authorityRegistryRaw, base.observationResultRaw, base.observationAuthorizationRaw, base.observationAdmissionUnix, base.observedUnix+20, 30)
	if err != nil {
		t.Fatalf("proposal error = %v", err)
	}
	proposalRaw := marshalDeletionTransactionProposal(t, proposal)
	request, err := BuildPreDeleteDeletionExecutionRequest(base.retentionRaw, base.event134Raw, base.index, base.semanticRaw, base.trustRaw, base.authorityRegistryRaw, base.observationResultRaw, base.observationAuthorizationRaw, proposalRaw, base.observationAdmissionUnix, transactionAdmissionUnix, base.observedUnix+26, 10)
	if err != nil {
		t.Fatalf("request error = %v", err)
	}
	requestRaw := marshalDeletionExecutionRequest(t, request)
	requestAdmission, err := AdmitPreDeleteDeletionExecutionRequest(base.retentionRaw, base.event134Raw, base.index, base.semanticRaw, base.trustRaw, base.authorityRegistryRaw, base.observationResultRaw, base.observationAuthorizationRaw, proposalRaw, requestRaw, base.observationAdmissionUnix, transactionAdmissionUnix, requestAdmissionUnix)
	if err != nil {
		t.Fatalf("request admission error = %v", err)
	}
	authorization := deletionExecutionAuthorizationFixture(requestAdmission, base.observedUnix+31, base.observedUnix+36)
	authorizationRaw := marshalDeletionExecutionAuthorization(t, authorization)
	authorizationAdmission, err := AdmitPreDeleteDeletionExecutionAuthorization(base.retentionRaw, base.event134Raw, base.index, base.semanticRaw, base.trustRaw, base.authorityRegistryRaw, base.observationResultRaw, base.observationAuthorizationRaw, proposalRaw, requestRaw, authorizationRaw, base.observationAdmissionUnix, transactionAdmissionUnix, requestAdmissionUnix, authorizationAdmissionUnix)
	if err != nil {
		t.Fatalf("authorization admission error = %v", err)
	}

	items := make([]PreDeleteDeletionFinalReadinessItem, 0, len(request.Items))
	for index, requestItem := range request.Items {
		items = append(items, PreDeleteDeletionFinalReadinessItem{
			ArtifactID:                   requestItem.ArtifactID,
			AuthorizationItemSHA256:      canonicalIdentity(authorizationAdmission.Items[index]),
			FinalSourceIdentitySHA256:    requestItem.ExpectedSourceIdentitySHA256,
			FinalContentSHA256:           requestItem.ExpectedContentSHA256,
			FinalArtifactInputSHA256:     requestItem.ExpectedArtifactInputSHA256,
			FinalIdentityEvidenceSHA256:  upperSHA256Bytes([]byte(fmt.Sprintf("final-identity-evidence-%04d", index+1))),
			LeaseCASEvidenceSHA256:       upperSHA256Bytes([]byte(fmt.Sprintf("lease-cas-evidence-%04d", index+1))),
			IndependentReviewSHA256:      upperSHA256Bytes([]byte(fmt.Sprintf("final-readiness-review-%04d", index+1))),
			LeaseScope:                   PreDeleteDeletionExecutionLeaseScope,
			LeaseGeneration:              uint64(index + 1),
			LeaseAcquiredAtUnix:          base.observedUnix + 32,
			LeaseExpiresAtUnix:           base.observedUnix + 36,
			FinalIdentityComparedAtUnix:  base.observedUnix + 33,
			FinalIdentityMatched:         true,
			ExternalLeaseCASAcquired:     true,
			ComparePerformedUnderLease:   true,
			DeletionAuthorized:           false,
			FilesystemMutationAuthorized: false,
		})
	}
	readiness := PreDeleteDeletionFinalReadinessEvidence{
		SchemaVersion:                       PreDeleteDeletionFinalReadinessEvidenceSchemaVersion,
		Event:                               EventNumber,
		ParentEvent:                         ParentEventNumber,
		AuthorizationDocumentSHA256:         authorizationAdmission.AuthorizationDocumentSHA256,
		AuthorizationSHA256:                 authorizationAdmission.AuthorizationSHA256,
		AuthorizationAdmissionSHA256:        authorizationAdmission.AdmissionSHA256,
		ObserverID:                          "final-observer-0001",
		LeaseAuthorityID:                    "lease-authority-0001",
		ReviewerID:                          "final-reviewer-0001",
		ObservedAtUnix:                      base.observedUnix + 33,
		ExpiresAtUnix:                       base.observedUnix + 35,
		Synthetic:                           false,
		Revoked:                             false,
		ReviewComplete:                      true,
		Items:                               items,
		ArtifactCount:                       len(items),
		CompleteArtifactCoverage:            true,
		ExactAuthorizationBinding:           true,
		AllFinalIdentitiesMatched:           true,
		AllExternalLeaseCASAcquired:         true,
		AllFinalComparesPerformedUnderLease: true,
		PreconditionsCompleteAsEvidence:     true,
		TransactionReadyForExecution:        false,
		DeletionAuthorizedByGate:            false,
		FilesystemMutationAuthorizedByGate:  false,
		DeletionExecutorIncluded:            false,
		SeparateExecutionGateStillRequired:  true,
		Safety:                              authorizationAdmission.Safety,
	}
	readiness.EvidenceSHA256 = preDeleteDeletionFinalReadinessEvidenceIdentity(readiness)
	return deletionFinalReadinessFixture{
		base:                       base,
		proposalRaw:                proposalRaw,
		requestRaw:                 requestRaw,
		authorizationRaw:           authorizationRaw,
		authorizationAdmission:     authorizationAdmission,
		readiness:                  readiness,
		transactionAdmissionUnix:   transactionAdmissionUnix,
		requestAdmissionUnix:       requestAdmissionUnix,
		authorizationAdmissionUnix: authorizationAdmissionUnix,
		readinessAdmissionUnix:     readinessAdmissionUnix,
	}
}

func marshalDeletionFinalReadinessEvidence(t *testing.T, value PreDeleteDeletionFinalReadinessEvidence) []byte {
	t.Helper()
	raw, err := json.Marshal(value)
	if err != nil {
		t.Fatalf("marshal final readiness evidence: %v", err)
	}
	return raw
}
