package retentionplan

import (
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"testing"
)

func TestBuildPreDeleteDeletionDevelopmentClosureClosesExecutionAtStandingPolicy(t *testing.T) {
	fixture := finalReadinessFixture(t, 1_800_600_000)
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
		t.Fatalf("final readiness admission error = %v", err)
	}
	closure, err := BuildPreDeleteDeletionDevelopmentClosure(admission)
	if err != nil {
		t.Fatalf("BuildPreDeleteDeletionDevelopmentClosure() error = %v", err)
	}
	if !closure.PreconditionsCompleteAsEvidence || !closure.FinalIdentityCompareSatisfied || !closure.ExternalLeaseCASSatisfied || !closure.ExecutionBlockedByStandingPolicy || !closure.ExplicitPolicyChangeRequired || !closure.SeparateExecutionGateRequired || !closure.DevelopmentEvidenceOnly || !closure.ProposalOnly {
		t.Fatalf("development closure lost fail-closed prerequisites: %+v", closure)
	}
	if closure.TransactionReadyForExecution || closure.DeletionAuthorized || closure.FilesystemMutationAuthorized || closure.DeletionExecutorIncluded || closure.GameMO2FilesystemAccessAuthorized || closure.ModActivationAuthorized || closure.LOOTExecutionAuthorized || closure.LoadOrderApplyAuthorized || closure.FormalProfileWriteAuthorized || closure.RuntimeActionAuthorized || closure.RuntimeSupervisorExpansionAuthorized || closure.CloudAutomaticInvocationAuthorized || closure.SourcePromotionToMainAuthorized || closure.ProductionMergeAuthorized || closure.PublicSnapshotAuthorized || closure.ProductionScopeIncluded || safetyBoundaryOpened(closure.Safety) {
		t.Fatal("development closure widened execution, production, or publication authority")
	}
	if closure.FinalReadinessAdmissionSHA256 != admission.AdmissionSHA256 || closure.ArtifactCount != admission.ArtifactCount || !validUpperSHA256(closure.ClosureSHA256) || closure.ClosureSHA256 != preDeleteDeletionDevelopmentClosureIdentity(closure) {
		t.Fatal("development closure lost exact admission/evidence binding")
	}
}

func TestBuildPreDeleteDeletionDevelopmentClosureRejectsExecutionReadyOrIncompleteAdmission(t *testing.T) {
	fixture := finalReadinessFixture(t, 1_800_600_100)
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
		t.Fatalf("final readiness admission error = %v", err)
	}

	cases := []struct {
		name   string
		mutate func(*PreDeleteDeletionFinalReadinessAdmission)
	}{
		{name: "execution-ready", mutate: func(v *PreDeleteDeletionFinalReadinessAdmission) { v.TransactionReadyForExecution = true }},
		{name: "missing-preconditions", mutate: func(v *PreDeleteDeletionFinalReadinessAdmission) { v.PreconditionsCompleteAsEvidence = false }},
		{name: "lease-incomplete", mutate: func(v *PreDeleteDeletionFinalReadinessAdmission) { v.AllExternalLeaseCASAcquired = false }},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			candidate := admission
			candidate.Items = append([]PreDeleteDeletionFinalReadinessItem(nil), admission.Items...)
			tc.mutate(&candidate)
			candidate.AdmissionSHA256 = preDeleteDeletionFinalReadinessAdmissionIdentity(candidate)
			if _, err := BuildPreDeleteDeletionDevelopmentClosure(candidate); err == nil {
				t.Fatalf("%s admission was accepted", tc.name)
			}
		})
	}
}

func TestEvent143PreDeleteDevelopmentClosureContractBindsExactDevelopmentFiles(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	contractPath := filepath.Join(root, "config", "event143-predelete-deletion-development-closure-contract.json")
	raw, err := os.ReadFile(contractPath)
	if err != nil {
		t.Fatalf("read development closure contract: %v", err)
	}
	var contract struct {
		SchemaVersion                    string `json:"schema_version"`
		Event                            int    `json:"event"`
		ParentEvent                      int    `json:"parent_event"`
		DevelopmentOnly                  bool   `json:"development_only"`
		PlanningOnly                     bool   `json:"planning_only"`
		ValidatedFinalReadinessRequired  bool   `json:"validated_final_readiness_admission_required"`
		ExecutionBlocked                 bool   `json:"execution_blocked_by_standing_policy"`
		ExplicitPolicyChangeRequired     bool   `json:"explicit_policy_change_required"`
		SeparateExecutionGateRequired    bool   `json:"separate_execution_gate_required"`
		TransactionReadyForExecution     bool   `json:"transaction_ready_for_execution"`
		DeletionAuthorized               bool   `json:"deletion_authorized"`
		FilesystemMutationAuthorized     bool   `json:"filesystem_mutation_authorized"`
		DeletionExecutorIncluded         bool   `json:"deletion_executor_included"`
		ProductionScopeIncluded          bool   `json:"production_scope_included"`
		BoundFiles                       map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
	}
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatalf("decode development closure contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event143-predelete-deletion-development-closure-contract.v1" || contract.Event != EventNumber || contract.ParentEvent != ParentEventNumber || !contract.DevelopmentOnly || !contract.PlanningOnly || !contract.ValidatedFinalReadinessRequired {
		t.Fatalf("unexpected development closure contract identity: %+v", contract)
	}
	if !contract.ExecutionBlocked || !contract.ExplicitPolicyChangeRequired || !contract.SeparateExecutionGateRequired || contract.TransactionReadyForExecution || contract.DeletionAuthorized || contract.FilesystemMutationAuthorized || contract.DeletionExecutorIncluded || contract.ProductionScopeIncluded {
		t.Fatal("development closure contract widened execution or production authority")
	}
	if len(contract.BoundFiles) < 5 {
		t.Fatalf("development closure contract bound-file coverage is incomplete: %d", len(contract.BoundFiles))
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	for relative, binding := range contract.BoundFiles {
		if !sha40.MatchString(binding.GitBlobSHA) || filepath.IsAbs(relative) {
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
