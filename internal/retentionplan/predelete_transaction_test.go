package retentionplan

import (
	"crypto/sha1"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"testing"

	"skyrimmodops/supervisor/internal/workproductindex"
)

type deletionTransactionFixture struct {
	retentionRaw                []byte
	event134Raw                 []byte
	index                       workproductindex.IndexDocument
	semanticRaw                 []byte
	trustRaw                    []byte
	authorityRegistryRaw        []byte
	observationResultRaw        []byte
	observationAuthorizationRaw []byte
	observedUnix                int64
	observationAdmissionUnix    int64
}

func TestAdmitPreDeleteDeletionTransactionProposalAcceptsExactEvidenceButKeepsExecutionClosed(t *testing.T) {
	fixture := validDeletionTransactionFixture(t, 1_800_200_000)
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
		t.Fatalf("BuildPreDeleteDeletionTransactionProposal() error = %v", err)
	}
	if len(proposal.Items) == 0 || !proposal.CompleteMatchedObservationAccounting || !proposal.AllIdentitiesMatchedRequired || !proposal.ExactIdentityCompareBeforeWriteRequired || !proposal.ExternalLeaseCASRequired || !proposal.ExternalExecutionAuthorizationRequired {
		t.Fatalf("proposal did not preserve required fail-closed transaction prerequisites: %+v", proposal)
	}
	if proposal.TransactionReadyForExecution || proposal.DeletionAuthorized || proposal.FilesystemMutationAuthorized || proposal.DeletionExecutorIncluded || safetyBoundaryOpened(proposal.Safety) {
		t.Fatal("proposal widened execution or deletion authority")
	}
	proposalRaw := marshalDeletionTransactionProposal(t, proposal)
	admission, err := AdmitPreDeleteDeletionTransactionProposal(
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
	)
	if err != nil {
		t.Fatalf("AdmitPreDeleteDeletionTransactionProposal() error = %v", err)
	}
	if !admission.ProposalAdmissible || !admission.FreshWithinObservationWindow || !admission.CompleteMatchedObservationAccounting || !admission.ExactObservationAndAuthorizationBinding || !admission.AllIdentitiesMatched || !admission.CompareBeforeWriteRequired || !admission.ExternalLeaseCASRequired || !admission.ExternalExecutionAuthorizationRequired {
		t.Fatalf("transaction proposal admission lost required evidence: %+v", admission)
	}
	if admission.TransactionReadyForExecution || admission.DeletionAuthorized || admission.FilesystemMutationAuthorized || admission.DeletionExecutorIncluded || safetyBoundaryOpened(admission.Safety) {
		t.Fatal("transaction proposal admission widened execution or deletion authority")
	}
	if admission.ProposalDocumentSHA256 != upperSHA256Bytes(proposalRaw) || admission.ProposalSHA256 != proposal.ProposalSHA256 || !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != preDeleteDeletionTransactionAdmissionIdentity(admission) {
		t.Fatal("transaction proposal admission lost exact byte/evidence binding")
	}
}

func TestBuildPreDeleteDeletionTransactionProposalRejectsMismatchOrExpiredEvidence(t *testing.T) {
	fixture := validDeletionTransactionFixture(t, 1_800_200_100)
	result, err := DecodeStrictJSONBytes[PreDeleteIdentityObservationResult](fixture.observationResultRaw)
	if err != nil {
		t.Fatalf("decode fixture result: %v", err)
	}
	if len(result.Items) == 0 {
		t.Fatal("fixture unexpectedly has no result items")
	}
	result.Items[0].ObservedContentSHA256 = differentUpperSHA256(result.Items[0].ObservedContentSHA256)
	result.Items[0].Status = PreDeleteObservationMismatch
	result.ResultSHA256 = preDeleteObservationResultIdentity(result)
	resultRaw := marshalObservationResult(t, result)
	observationAdmission, err := AdmitPreDeleteIdentityObservationResult(fixture.retentionRaw, fixture.event134Raw, fixture.index, fixture.semanticRaw, fixture.trustRaw, fixture.authorityRegistryRaw, resultRaw, fixture.observationAdmissionUnix)
	if err != nil {
		t.Fatalf("mismatch observation admission error = %v", err)
	}
	authorization := observationAuthorizationFixture(observationAdmission, result, fixture.observationAdmissionUnix)
	authorizationRaw := marshalObservationAuthorization(t, authorization)
	if _, err := BuildPreDeleteDeletionTransactionProposal(fixture.retentionRaw, fixture.event134Raw, fixture.index, fixture.semanticRaw, fixture.trustRaw, fixture.authorityRegistryRaw, resultRaw, authorizationRaw, fixture.observationAdmissionUnix, fixture.observedUnix+20, 30); err == nil {
		t.Fatal("mismatched observation was accepted for a deletion transaction proposal")
	}

	if _, err := BuildPreDeleteDeletionTransactionProposal(fixture.retentionRaw, fixture.event134Raw, fixture.index, fixture.semanticRaw, fixture.trustRaw, fixture.authorityRegistryRaw, fixture.observationResultRaw, fixture.observationAuthorizationRaw, fixture.observationAdmissionUnix, fixture.observedUnix+290, 20); err == nil {
		t.Fatal("proposal extending beyond observation freshness was accepted")
	}
}

func TestAdmitPreDeleteDeletionTransactionProposalRejectsSelfConsistentTamperingOrAuthorityExpansion(t *testing.T) {
	fixture := validDeletionTransactionFixture(t, 1_800_200_200)
	proposal, err := BuildPreDeleteDeletionTransactionProposal(fixture.retentionRaw, fixture.event134Raw, fixture.index, fixture.semanticRaw, fixture.trustRaw, fixture.authorityRegistryRaw, fixture.observationResultRaw, fixture.observationAuthorizationRaw, fixture.observationAdmissionUnix, fixture.observedUnix+20, 30)
	if err != nil {
		t.Fatalf("proposal error = %v", err)
	}
	if len(proposal.Items) == 0 {
		t.Fatal("fixture unexpectedly has no transaction items")
	}

	tampered := proposal
	tampered.Items = append([]PreDeleteDeletionTransactionItem(nil), proposal.Items...)
	tampered.Items[0].ExpectedContentSHA256 = differentUpperSHA256(tampered.Items[0].ExpectedContentSHA256)
	tampered.ProposalSHA256 = preDeleteDeletionTransactionProposalIdentity(tampered)
	if _, err := AdmitPreDeleteDeletionTransactionProposal(fixture.retentionRaw, fixture.event134Raw, fixture.index, fixture.semanticRaw, fixture.trustRaw, fixture.authorityRegistryRaw, fixture.observationResultRaw, fixture.observationAuthorizationRaw, marshalDeletionTransactionProposal(t, tampered), fixture.observationAdmissionUnix, fixture.observedUnix+25); err == nil {
		t.Fatal("self-consistent proposal subject tampering was accepted")
	}

	overbroad := proposal
	overbroad.DeletionAuthorized = true
	overbroad.ProposalSHA256 = preDeleteDeletionTransactionProposalIdentity(overbroad)
	if _, err := AdmitPreDeleteDeletionTransactionProposal(fixture.retentionRaw, fixture.event134Raw, fixture.index, fixture.semanticRaw, fixture.trustRaw, fixture.authorityRegistryRaw, fixture.observationResultRaw, fixture.observationAuthorizationRaw, marshalDeletionTransactionProposal(t, overbroad), fixture.observationAdmissionUnix, fixture.observedUnix+25); err == nil {
		t.Fatal("proposal granting deletion authority was accepted")
	}
}

func TestEvent143DeletionTransactionContractBindsExactDevelopmentFiles(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	contractPath := filepath.Join(root, "config", "event143-predelete-deletion-transaction-contract.json")
	raw, err := os.ReadFile(contractPath)
	if err != nil {
		t.Fatalf("read transaction contract: %v", err)
	}
	var contract struct {
		SchemaVersion                           string `json:"schema_version"`
		Event                                   int    `json:"event"`
		ParentEvent                             int    `json:"parent_event"`
		DevelopmentOnly                        bool   `json:"development_only"`
		PlanningOnly                           bool   `json:"planning_only"`
		AllIdentitiesMatchedRequired           bool   `json:"all_identities_matched_required"`
		CompareBeforeWriteRequired              bool   `json:"exact_identity_compare_before_write_required"`
		ExternalLeaseCASRequired               bool   `json:"external_lease_cas_required"`
		ExternalExecutionAuthorizationRequired bool   `json:"external_execution_authorization_required"`
		TransactionReadyForExecution           bool   `json:"transaction_ready_for_execution"`
		DeletionAuthorized                     bool   `json:"deletion_authorized"`
		FilesystemMutationAuthorized           bool   `json:"filesystem_mutation_authorized_by_gate"`
		DeletionExecutorIncluded               bool   `json:"deletion_executor_included"`
		BoundFiles                              map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
	}
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatalf("decode transaction contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event143-predelete-deletion-transaction-contract.v1" || contract.Event != EventNumber || contract.ParentEvent != ParentEventNumber || !contract.DevelopmentOnly || !contract.PlanningOnly {
		t.Fatalf("unexpected transaction contract identity: %+v", contract)
	}
	if !contract.AllIdentitiesMatchedRequired || !contract.CompareBeforeWriteRequired || !contract.ExternalLeaseCASRequired || !contract.ExternalExecutionAuthorizationRequired || contract.TransactionReadyForExecution || contract.DeletionAuthorized || contract.FilesystemMutationAuthorized || contract.DeletionExecutorIncluded {
		t.Fatal("transaction contract widened execution or deletion authority")
	}
	if len(contract.BoundFiles) < 5 {
		t.Fatalf("transaction contract bound-file coverage is incomplete: %d", len(contract.BoundFiles))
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

func validDeletionTransactionFixture(t *testing.T, observedUnix int64) deletionTransactionFixture {
	t.Helper()
	retentionRaw, event134Raw, index, semanticRaw, trustRaw := semanticAuthorityInputs(t)
	registry := semanticAuthorityRegistryFixture(t, retentionRaw, event134Raw, index, semanticRaw, trustRaw)
	authorityRegistryRaw := marshalSemanticAuthorityRegistry(t, registry)
	request, err := BuildPreDeleteIdentityRevalidationRequest(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRegistryRaw)
	if err != nil {
		t.Fatalf("request error = %v", err)
	}
	result := exactObservationResultFixture(request, observedUnix)
	observationResultRaw := marshalObservationResult(t, result)
	observationAdmissionUnix := observedUnix + 10
	observationAdmission, err := AdmitPreDeleteIdentityObservationResult(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRegistryRaw, observationResultRaw, observationAdmissionUnix)
	if err != nil {
		t.Fatalf("observation admission error = %v", err)
	}
	authorization := observationAuthorizationFixture(observationAdmission, result, observationAdmissionUnix)
	observationAuthorizationRaw := marshalObservationAuthorization(t, authorization)
	if _, err := AdmitPreDeleteObservationAuthorization(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRegistryRaw, observationResultRaw, observationAuthorizationRaw, observationAdmissionUnix); err != nil {
		t.Fatalf("authorization admission error = %v", err)
	}
	return deletionTransactionFixture{
		retentionRaw:                retentionRaw,
		event134Raw:                 event134Raw,
		index:                       index,
		semanticRaw:                 semanticRaw,
		trustRaw:                    trustRaw,
		authorityRegistryRaw:        authorityRegistryRaw,
		observationResultRaw:        observationResultRaw,
		observationAuthorizationRaw: observationAuthorizationRaw,
		observedUnix:                observedUnix,
		observationAdmissionUnix:    observationAdmissionUnix,
	}
}

func marshalDeletionTransactionProposal(t *testing.T, proposal PreDeleteDeletionTransactionProposal) []byte {
	t.Helper()
	raw, err := json.Marshal(proposal)
	if err != nil {
		t.Fatalf("marshal deletion transaction proposal: %v", err)
	}
	return raw
}

func gitBlobSHA1(data []byte) string {
	h := sha1.New()
	_, _ = fmt.Fprintf(h, "blob %d\x00", len(data))
	_, _ = h.Write(data)
	return hex.EncodeToString(h.Sum(nil))
}
