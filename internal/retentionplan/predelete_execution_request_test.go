package retentionplan

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

func TestAdmitPreDeleteDeletionExecutionRequestAcceptsExactTransactionButKeepsExecutionClosed(t *testing.T) {
	fixture := validDeletionTransactionFixture(t, 1_800_300_000)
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
		t.Fatalf("BuildPreDeleteDeletionExecutionRequest() error = %v", err)
	}
	if len(request.Items) == 0 || request.ArtifactCount != len(request.Items) || !request.CompleteTransactionAccounting || !request.ExactTransactionBindingRequired || !request.ExactIdentityCompareBeforeWriteRequired || !request.ExternalLeaseCASRequired || !request.IndependentExecutionAuthorizationRequired || !request.RequestAdmissibleAsDevelopmentEvidence {
		t.Fatalf("execution request lost required prerequisites: %+v", request)
	}
	if request.TransactionReadyForExecution || request.DeletionAuthorized || request.FilesystemMutationAuthorized || request.DeletionExecutorIncluded || safetyBoundaryOpened(request.Safety) {
		t.Fatal("execution request widened execution or deletion authority")
	}
	requestRaw := marshalDeletionExecutionRequest(t, request)
	admission, err := AdmitPreDeleteDeletionExecutionRequest(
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
		t.Fatalf("AdmitPreDeleteDeletionExecutionRequest() error = %v", err)
	}
	if !admission.RequestAdmissible || !admission.FreshWithinProposalWindow || !admission.CompleteTransactionAccounting || !admission.ExactTransactionBinding || !admission.CompareBeforeWriteRequired || !admission.ExternalLeaseCASRequired || !admission.IndependentExecutionAuthorizationRequired {
		t.Fatalf("execution request admission lost required evidence: %+v", admission)
	}
	if admission.TransactionReadyForExecution || admission.DeletionAuthorized || admission.FilesystemMutationAuthorized || admission.DeletionExecutorIncluded || safetyBoundaryOpened(admission.Safety) {
		t.Fatal("execution request admission widened execution or deletion authority")
	}
	if admission.RequestDocumentSHA256 != upperSHA256Bytes(requestRaw) || admission.RequestSHA256 != request.RequestSHA256 || !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != preDeleteDeletionExecutionRequestAdmissionIdentity(admission) {
		t.Fatal("execution request admission lost exact byte/evidence binding")
	}
}

func TestBuildPreDeleteDeletionExecutionRequestRejectsExpiredProposalWindow(t *testing.T) {
	fixture := validDeletionTransactionFixture(t, 1_800_300_100)
	proposal, err := BuildPreDeleteDeletionTransactionProposal(fixture.retentionRaw, fixture.event134Raw, fixture.index, fixture.semanticRaw, fixture.trustRaw, fixture.authorityRegistryRaw, fixture.observationResultRaw, fixture.observationAuthorizationRaw, fixture.observationAdmissionUnix, fixture.observedUnix+20, 30)
	if err != nil {
		t.Fatalf("proposal error = %v", err)
	}
	proposalRaw := marshalDeletionTransactionProposal(t, proposal)
	if _, err := BuildPreDeleteDeletionExecutionRequest(fixture.retentionRaw, fixture.event134Raw, fixture.index, fixture.semanticRaw, fixture.trustRaw, fixture.authorityRegistryRaw, fixture.observationResultRaw, fixture.observationAuthorizationRaw, proposalRaw, fixture.observationAdmissionUnix, fixture.observedUnix+25, fixture.observedUnix+45, 10); err == nil {
		t.Fatal("execution request extending beyond transaction proposal TTL was accepted")
	}
}

func TestAdmitPreDeleteDeletionExecutionRequestRejectsSelfConsistentTamperingOrAuthorityExpansion(t *testing.T) {
	fixture := validDeletionTransactionFixture(t, 1_800_300_200)
	proposal, err := BuildPreDeleteDeletionTransactionProposal(fixture.retentionRaw, fixture.event134Raw, fixture.index, fixture.semanticRaw, fixture.trustRaw, fixture.authorityRegistryRaw, fixture.observationResultRaw, fixture.observationAuthorizationRaw, fixture.observationAdmissionUnix, fixture.observedUnix+20, 30)
	if err != nil {
		t.Fatalf("proposal error = %v", err)
	}
	proposalRaw := marshalDeletionTransactionProposal(t, proposal)
	request, err := BuildPreDeleteDeletionExecutionRequest(fixture.retentionRaw, fixture.event134Raw, fixture.index, fixture.semanticRaw, fixture.trustRaw, fixture.authorityRegistryRaw, fixture.observationResultRaw, fixture.observationAuthorizationRaw, proposalRaw, fixture.observationAdmissionUnix, fixture.observedUnix+25, fixture.observedUnix+26, 10)
	if err != nil {
		t.Fatalf("request error = %v", err)
	}
	if len(request.Items) == 0 {
		t.Fatal("fixture unexpectedly has no execution-request items")
	}

	tampered := request
	tampered.Items = append([]PreDeleteDeletionExecutionRequestItem(nil), request.Items...)
	tampered.Items[0].ExpectedContentSHA256 = differentUpperSHA256(tampered.Items[0].ExpectedContentSHA256)
	tampered.RequestSHA256 = preDeleteDeletionExecutionRequestIdentity(tampered)
	if _, err := AdmitPreDeleteDeletionExecutionRequest(fixture.retentionRaw, fixture.event134Raw, fixture.index, fixture.semanticRaw, fixture.trustRaw, fixture.authorityRegistryRaw, fixture.observationResultRaw, fixture.observationAuthorizationRaw, proposalRaw, marshalDeletionExecutionRequest(t, tampered), fixture.observationAdmissionUnix, fixture.observedUnix+25, fixture.observedUnix+30); err == nil {
		t.Fatal("self-consistent execution-request subject tampering was accepted")
	}

	overbroad := request
	overbroad.DeletionAuthorized = true
	overbroad.RequestSHA256 = preDeleteDeletionExecutionRequestIdentity(overbroad)
	if _, err := AdmitPreDeleteDeletionExecutionRequest(fixture.retentionRaw, fixture.event134Raw, fixture.index, fixture.semanticRaw, fixture.trustRaw, fixture.authorityRegistryRaw, fixture.observationResultRaw, fixture.observationAuthorizationRaw, proposalRaw, marshalDeletionExecutionRequest(t, overbroad), fixture.observationAdmissionUnix, fixture.observedUnix+25, fixture.observedUnix+30); err == nil {
		t.Fatal("execution request granting deletion authority was accepted")
	}
}

func TestEvent143DeletionExecutionRequestContractBindsExactDevelopmentFiles(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	contractPath := filepath.Join(root, "config", "event143-predelete-deletion-execution-request-contract.json")
	raw, err := os.ReadFile(contractPath)
	if err != nil {
		t.Fatalf("read execution request contract: %v", err)
	}
	var contract struct {
		SchemaVersion                             string `json:"schema_version"`
		Event                                     int    `json:"event"`
		ParentEvent                               int    `json:"parent_event"`
		DevelopmentOnly                           bool   `json:"development_only"`
		PlanningOnly                              bool   `json:"planning_only"`
		ValidatedDeletionTransactionRequired      bool   `json:"validated_deletion_transaction_admission_required"`
		ExactTransactionBindingRequired           bool   `json:"exact_transaction_binding_required"`
		CompareBeforeWriteRequired                bool   `json:"exact_identity_compare_before_write_required"`
		ExternalLeaseCASRequired                  bool   `json:"external_lease_cas_required"`
		IndependentExecutionAuthorizationRequired bool   `json:"independent_execution_authorization_required"`
		TransactionReadyForExecution              bool   `json:"transaction_ready_for_execution"`
		DeletionAuthorized                        bool   `json:"deletion_authorized"`
		FilesystemMutationAuthorized              bool   `json:"filesystem_mutation_authorized_by_gate"`
		DeletionExecutorIncluded                  bool   `json:"deletion_executor_included"`
		BoundFiles                                map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
	}
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatalf("decode execution request contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event143-predelete-deletion-execution-request-contract.v1" || contract.Event != EventNumber || contract.ParentEvent != ParentEventNumber || !contract.DevelopmentOnly || !contract.PlanningOnly || !contract.ValidatedDeletionTransactionRequired {
		t.Fatalf("unexpected execution request contract identity: %+v", contract)
	}
	if !contract.ExactTransactionBindingRequired || !contract.CompareBeforeWriteRequired || !contract.ExternalLeaseCASRequired || !contract.IndependentExecutionAuthorizationRequired || contract.TransactionReadyForExecution || contract.DeletionAuthorized || contract.FilesystemMutationAuthorized || contract.DeletionExecutorIncluded {
		t.Fatal("execution request contract widened execution or deletion authority")
	}
	if len(contract.BoundFiles) < 5 {
		t.Fatalf("execution request contract bound-file coverage is incomplete: %d", len(contract.BoundFiles))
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

func marshalDeletionExecutionRequest(t *testing.T, request PreDeleteDeletionExecutionRequest) []byte {
	t.Helper()
	raw, err := json.Marshal(request)
	if err != nil {
		t.Fatalf("marshal deletion execution request: %v", err)
	}
	return raw
}
