package retentionplan

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"testing"
)

func TestAdmitPreDeleteDeletionExecutionAuthorizationAcceptsExactExternalEvidenceButKeepsExecutionClosed(t *testing.T) {
	fixture := validDeletionTransactionFixture(t, 1_800_400_000)
	proposal, err := BuildPreDeleteDeletionTransactionProposal(
		fixture.retentionRaw,
		fixture.event134Raw,
		fixture.index,
		fixture.semanticRaw,
		fixture.trustRaw,
		fixture.authorityRegistryRaw,
		fixture.observationResultRaw,
		fixture.observationAuthorizationRaw,
		fixture.observationAdmissionUnix,
		fixture.observedUnix+20,
		30,
	)
	if err != nil {
		t.Fatalf("proposal error = %v", err)
	}
	proposalRaw := marshalDeletionTransactionProposal(t, proposal)
	request, err := BuildPreDeleteDeletionExecutionRequest(
		fixture.retentionRaw,
		fixture.event134Raw,
		fixture.index,
		fixture.semanticRaw,
		fixture.trustRaw,
		fixture.authorityRegistryRaw,
		fixture.observationResultRaw,
		fixture.observationAuthorizationRaw,
		proposalRaw,
		fixture.observationAdmissionUnix,
		fixture.observedUnix+25,
		fixture.observedUnix+26,
		10,
	)
	if err != nil {
		t.Fatalf("request error = %v", err)
	}
	requestRaw := marshalDeletionExecutionRequest(t, request)
	requestAdmission, err := AdmitPreDeleteDeletionExecutionRequest(
		fixture.retentionRaw,
		fixture.event134Raw,
		fixture.index,
		fixture.semanticRaw,
		fixture.trustRaw,
		fixture.authorityRegistryRaw,
		fixture.observationResultRaw,
		fixture.observationAuthorizationRaw,
		proposalRaw,
		requestRaw,
		fixture.observationAdmissionUnix,
		fixture.observedUnix+25,
		fixture.observedUnix+30,
	)
	if err != nil {
		t.Fatalf("request admission error = %v", err)
	}
	authorization := deletionExecutionAuthorizationFixture(requestAdmission, fixture.observedUnix+31, fixture.observedUnix+35)
	authorizationRaw := marshalDeletionExecutionAuthorization(t, authorization)
	admission, err := AdmitPreDeleteDeletionExecutionAuthorization(
		fixture.retentionRaw,
		fixture.event134Raw,
		fixture.index,
		fixture.semanticRaw,
		fixture.trustRaw,
		fixture.authorityRegistryRaw,
		fixture.observationResultRaw,
		fixture.observationAuthorizationRaw,
		proposalRaw,
		requestRaw,
		authorizationRaw,
		fixture.observationAdmissionUnix,
		fixture.observedUnix+25,
		fixture.observedUnix+30,
		fixture.observedUnix+32,
	)
	if err != nil {
		t.Fatalf("AdmitPreDeleteDeletionExecutionAuthorization() error = %v", err)
	}
	if !admission.AuthorizationEvidenceAdmissible || !admission.FreshWithinRequestWindow || !admission.CompleteArtifactCoverage || !admission.ExactRequestBinding || !admission.IndependentAuthorizationReview || !admission.CompareBeforeWriteRequired || !admission.ExternalLeaseCASRequired || !admission.FinalIdentityCompareStillRequired {
		t.Fatalf("execution authorization admission lost required prerequisites: %+v", admission)
	}
	if admission.TransactionReadyForExecution || admission.DeletionAuthorizedByGate || admission.FilesystemMutationAuthorizedByGate || admission.DeletionExecutorIncluded || safetyBoundaryOpened(admission.Safety) {
		t.Fatal("execution authorization admission widened execution or deletion authority")
	}
	if admission.RequestAdmissionSHA256 != requestAdmission.AdmissionSHA256 || admission.AuthorizationDocumentSHA256 != upperSHA256Bytes(authorizationRaw) || admission.AuthorizationSHA256 != authorization.AuthorizationSHA256 || !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != preDeleteDeletionExecutionAuthorizationAdmissionIdentity(admission) {
		t.Fatal("execution authorization admission lost exact byte/evidence binding")
	}
}

func TestAdmitPreDeleteDeletionExecutionAuthorizationRejectsExpiredRevokedSyntheticOrNonIndependentEvidence(t *testing.T) {
	fixture := validDeletionTransactionFixture(t, 1_800_400_100)
	proposal, err := BuildPreDeleteDeletionTransactionProposal(fixture.retentionRaw, fixture.event134Raw, fixture.index, fixture.semanticRaw, fixture.trustRaw, fixture.authorityRegistryRaw, fixture.observationResultRaw, fixture.observationAuthorizationRaw, fixture.observationAdmissionUnix, fixture.observedUnix+20, 30)
	if err != nil {
		t.Fatalf("proposal error = %v", err)
	}
	proposalRaw := marshalDeletionTransactionProposal(t, proposal)
	request, err := BuildPreDeleteDeletionExecutionRequest(fixture.retentionRaw, fixture.event134Raw, fixture.index, fixture.semanticRaw, fixture.trustRaw, fixture.authorityRegistryRaw, fixture.observationResultRaw, fixture.observationAuthorizationRaw, proposalRaw, fixture.observationAdmissionUnix, fixture.observedUnix+25, fixture.observedUnix+26, 10)
	if err != nil {
		t.Fatalf("request error = %v", err)
	}
	requestRaw := marshalDeletionExecutionRequest(t, request)
	requestAdmission, err := AdmitPreDeleteDeletionExecutionRequest(fixture.retentionRaw, fixture.event134Raw, fixture.index, fixture.semanticRaw, fixture.trustRaw, fixture.authorityRegistryRaw, fixture.observationResultRaw, fixture.observationAuthorizationRaw, proposalRaw, requestRaw, fixture.observationAdmissionUnix, fixture.observedUnix+25, fixture.observedUnix+30)
	if err != nil {
		t.Fatalf("request admission error = %v", err)
	}

	base := deletionExecutionAuthorizationFixture(requestAdmission, fixture.observedUnix+31, fixture.observedUnix+35)
	cases := []struct {
		name   string
		mutate func(*PreDeleteDeletionExecutionAuthorization)
		atUnix int64
	}{
		{name: "revoked", mutate: func(v *PreDeleteDeletionExecutionAuthorization) { v.Revoked = true }, atUnix: fixture.observedUnix + 32},
		{name: "synthetic", mutate: func(v *PreDeleteDeletionExecutionAuthorization) { v.Synthetic = true }, atUnix: fixture.observedUnix + 32},
		{name: "non-independent", mutate: func(v *PreDeleteDeletionExecutionAuthorization) { v.ReviewerID = v.AuthorizerID }, atUnix: fixture.observedUnix + 32},
		{name: "expired", mutate: func(v *PreDeleteDeletionExecutionAuthorization) {}, atUnix: fixture.observedUnix + 36},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			candidate := base
			candidate.Items = append([]PreDeleteDeletionExecutionAuthorizationItem(nil), base.Items...)
			tc.mutate(&candidate)
			candidate.AuthorizationSHA256 = preDeleteDeletionExecutionAuthorizationIdentity(candidate)
			if _, err := AdmitPreDeleteDeletionExecutionAuthorization(fixture.retentionRaw, fixture.event134Raw, fixture.index, fixture.semanticRaw, fixture.trustRaw, fixture.authorityRegistryRaw, fixture.observationResultRaw, fixture.observationAuthorizationRaw, proposalRaw, requestRaw, marshalDeletionExecutionAuthorization(t, candidate), fixture.observationAdmissionUnix, fixture.observedUnix+25, fixture.observedUnix+30, tc.atUnix); err == nil {
				t.Fatalf("%s execution authorization evidence was accepted", tc.name)
			}
		})
	}
}

func TestAdmitPreDeleteDeletionExecutionAuthorizationRejectsIncompleteOrTamperedRequestCoverage(t *testing.T) {
	fixture := validDeletionTransactionFixture(t, 1_800_400_200)
	proposal, err := BuildPreDeleteDeletionTransactionProposal(fixture.retentionRaw, fixture.event134Raw, fixture.index, fixture.semanticRaw, fixture.trustRaw, fixture.authorityRegistryRaw, fixture.observationResultRaw, fixture.observationAuthorizationRaw, fixture.observationAdmissionUnix, fixture.observedUnix+20, 30)
	if err != nil {
		t.Fatalf("proposal error = %v", err)
	}
	proposalRaw := marshalDeletionTransactionProposal(t, proposal)
	request, err := BuildPreDeleteDeletionExecutionRequest(fixture.retentionRaw, fixture.event134Raw, fixture.index, fixture.semanticRaw, fixture.trustRaw, fixture.authorityRegistryRaw, fixture.observationResultRaw, fixture.observationAuthorizationRaw, proposalRaw, fixture.observationAdmissionUnix, fixture.observedUnix+25, fixture.observedUnix+26, 10)
	if err != nil {
		t.Fatalf("request error = %v", err)
	}
	requestRaw := marshalDeletionExecutionRequest(t, request)
	requestAdmission, err := AdmitPreDeleteDeletionExecutionRequest(fixture.retentionRaw, fixture.event134Raw, fixture.index, fixture.semanticRaw, fixture.trustRaw, fixture.authorityRegistryRaw, fixture.observationResultRaw, fixture.observationAuthorizationRaw, proposalRaw, requestRaw, fixture.observationAdmissionUnix, fixture.observedUnix+25, fixture.observedUnix+30)
	if err != nil {
		t.Fatalf("request admission error = %v", err)
	}
	authorization := deletionExecutionAuthorizationFixture(requestAdmission, fixture.observedUnix+31, fixture.observedUnix+35)
	if len(authorization.Items) == 0 {
		t.Fatal("fixture unexpectedly has no authorization items")
	}

	incomplete := authorization
	incomplete.Items = append([]PreDeleteDeletionExecutionAuthorizationItem(nil), authorization.Items[:len(authorization.Items)-1]...)
	incomplete.ArtifactCount = len(incomplete.Items)
	incomplete.AuthorizationSHA256 = preDeleteDeletionExecutionAuthorizationIdentity(incomplete)
	if _, err := AdmitPreDeleteDeletionExecutionAuthorization(fixture.retentionRaw, fixture.event134Raw, fixture.index, fixture.semanticRaw, fixture.trustRaw, fixture.authorityRegistryRaw, fixture.observationResultRaw, fixture.observationAuthorizationRaw, proposalRaw, requestRaw, marshalDeletionExecutionAuthorization(t, incomplete), fixture.observationAdmissionUnix, fixture.observedUnix+25, fixture.observedUnix+30, fixture.observedUnix+32); err == nil {
		t.Fatal("incomplete authorization coverage was accepted")
	}

	tampered := authorization
	tampered.Items = append([]PreDeleteDeletionExecutionAuthorizationItem(nil), authorization.Items...)
	tampered.Items[0].RequestItemSHA256 = differentUpperSHA256(tampered.Items[0].RequestItemSHA256)
	tampered.AuthorizationSHA256 = preDeleteDeletionExecutionAuthorizationIdentity(tampered)
	if _, err := AdmitPreDeleteDeletionExecutionAuthorization(fixture.retentionRaw, fixture.event134Raw, fixture.index, fixture.semanticRaw, fixture.trustRaw, fixture.authorityRegistryRaw, fixture.observationResultRaw, fixture.observationAuthorizationRaw, proposalRaw, requestRaw, marshalDeletionExecutionAuthorization(t, tampered), fixture.observationAdmissionUnix, fixture.observedUnix+25, fixture.observedUnix+30, fixture.observedUnix+32); err == nil {
		t.Fatal("self-consistent request-item tampering was accepted")
	}
}

func TestEvent143DeletionExecutionAuthorizationContractBindsExactDevelopmentFiles(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	contractPath := filepath.Join(root, "config", "event143-predelete-deletion-execution-authorization-contract.json")
	raw, err := os.ReadFile(contractPath)
	if err != nil {
		t.Fatalf("read execution authorization contract: %v", err)
	}
	var contract struct {
		SchemaVersion                      string `json:"schema_version"`
		Event                              int    `json:"event"`
		ParentEvent                        int    `json:"parent_event"`
		DevelopmentOnly                    bool   `json:"development_only"`
		PlanningOnly                       bool   `json:"planning_only"`
		ValidatedExecutionRequestRequired  bool   `json:"validated_execution_request_admission_required"`
		ExactRequestBindingRequired        bool   `json:"exact_request_binding_required"`
		IndependentReviewRequired          bool   `json:"independent_authorization_review_required"`
		FinalIdentityCompareStillRequired  bool   `json:"final_identity_compare_still_required"`
		ExternalLeaseCASRequired           bool   `json:"external_lease_cas_required"`
		TransactionReadyForExecution       bool   `json:"transaction_ready_for_execution"`
		DeletionAuthorizedByGate           bool   `json:"deletion_authorized_by_gate"`
		FilesystemMutationAuthorizedByGate bool   `json:"filesystem_mutation_authorized_by_gate"`
		DeletionExecutorIncluded           bool   `json:"deletion_executor_included"`
		BoundFiles                         map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
	}
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatalf("decode execution authorization contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event143-predelete-deletion-execution-authorization-contract.v1" || contract.Event != EventNumber || contract.ParentEvent != ParentEventNumber || !contract.DevelopmentOnly || !contract.PlanningOnly || !contract.ValidatedExecutionRequestRequired {
		t.Fatalf("unexpected execution authorization contract identity: %+v", contract)
	}
	if !contract.ExactRequestBindingRequired || !contract.IndependentReviewRequired || !contract.FinalIdentityCompareStillRequired || !contract.ExternalLeaseCASRequired || contract.TransactionReadyForExecution || contract.DeletionAuthorizedByGate || contract.FilesystemMutationAuthorizedByGate || contract.DeletionExecutorIncluded {
		t.Fatal("execution authorization contract widened execution or deletion authority")
	}
	if len(contract.BoundFiles) < 6 {
		t.Fatalf("execution authorization contract bound-file coverage is incomplete: %d", len(contract.BoundFiles))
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

func deletionExecutionAuthorizationFixture(requestAdmission PreDeleteDeletionExecutionRequestAdmission, authorizedAtUnix, expiresAtUnix int64) PreDeleteDeletionExecutionAuthorization {
	items := make([]PreDeleteDeletionExecutionAuthorizationItem, 0, len(requestAdmission.Items))
	for index, item := range requestAdmission.Items {
		items = append(items, PreDeleteDeletionExecutionAuthorizationItem{
			ArtifactID:                   item.ArtifactID,
			RequestItemSHA256:            canonicalIdentity(item),
			DecisionEvidenceSHA256:       upperSHA256Bytes([]byte(fmt.Sprintf("execution-decision-%04d", index+1))),
			IndependentReviewSHA256:      upperSHA256Bytes([]byte(fmt.Sprintf("execution-review-%04d", index+1))),
			Scope:                        PreDeleteDeletionExecutionAuthorizationScope,
			CompareBeforeWriteRequired:   true,
			ExternalLeaseCASRequired:     true,
			FinalIdentityCompareRequired: true,
		})
	}
	authorization := PreDeleteDeletionExecutionAuthorization{
		SchemaVersion:                      PreDeleteDeletionExecutionAuthorizationSchemaVersion,
		Event:                              EventNumber,
		ParentEvent:                        ParentEventNumber,
		RequestDocumentSHA256:              requestAdmission.RequestDocumentSHA256,
		RequestSHA256:                      requestAdmission.RequestSHA256,
		RequestAdmissionSHA256:             requestAdmission.AdmissionSHA256,
		AuthorizerID:                       "execution-authorizer-0001",
		ReviewerID:                         "execution-reviewer-0001",
		AuthorizedAtUnix:                   authorizedAtUnix,
		ExpiresAtUnix:                      expiresAtUnix,
		Synthetic:                          false,
		Revoked:                            false,
		ReviewComplete:                     true,
		Items:                              items,
		ArtifactCount:                      len(items),
		CompleteArtifactCoverage:           true,
		ExactRequestBinding:                true,
		CompareBeforeWriteRequired:         true,
		ExternalLeaseCASRequired:           true,
		FinalIdentityCompareStillRequired:  true,
		AuthorizationEvidenceAdmissible:    true,
		TransactionReadyForExecution:       false,
		DeletionAuthorizedByGate:           false,
		FilesystemMutationAuthorizedByGate: false,
		DeletionExecutorIncluded:           false,
		Safety:                             requestAdmission.Safety,
	}
	authorization.AuthorizationSHA256 = preDeleteDeletionExecutionAuthorizationIdentity(authorization)
	return authorization
}

func marshalDeletionExecutionAuthorization(t *testing.T, authorization PreDeleteDeletionExecutionAuthorization) []byte {
	t.Helper()
	raw, err := json.Marshal(authorization)
	if err != nil {
		t.Fatalf("marshal deletion execution authorization: %v", err)
	}
	return raw
}
