package retentionplan

import (
	"encoding/json"
	"testing"
)

func event168ValidCommitRaw(t *testing.T) []byte {
	t.Helper()
	in := event167ValidInputs(t)
	commit, err := buildEvent167(in, in.event166PreflightRaw, 1_800_000_077)
	if err != nil {
		t.Fatalf("build Event167 runtime-use commit fixture: %v", err)
	}
	raw, err := json.Marshal(commit)
	if err != nil {
		t.Fatalf("marshal Event167 runtime-use commit fixture: %v", err)
	}
	return raw
}

func TestBuildRuntimeOperationalExecutionBlockadeClosesRuntimeUseAtEvent90Boundary(t *testing.T) {
	commitRaw := event168ValidCommitRaw(t)
	got, err := BuildRuntimeOperationalExecutionBlockade(commitRaw)
	if err != nil {
		t.Fatalf("build Event168 runtime operational execution blockade: %v", err)
	}
	if got.SchemaVersion != RuntimeOperationalExecutionBlockadeSchemaVersion || got.Event != 168 || got.ParentEvent != 167 || got.BoundedOperationalCapacityBytes == 0 {
		t.Fatal("unexpected Event168 blockade identity or accounting")
	}
	if got.Event167RuntimeUseCommitDocumentSHA256 != upperSHA256Bytes(commitRaw) || !validUpperSHA256(got.Event167RuntimeUseCommitSHA256) || !validUpperSHA256(got.PlanningSubjectSHA256) {
		t.Fatal("Event168 blockade did not preserve exact Event167 bindings")
	}
	if !got.UpstreamRuntimeUseCommitRecorded || got.UpstreamAuthorizationFreshnessExtended || !got.StandingEvent90DevelopmentOnlyPolicyApplied || !got.ExplicitRuntimeExecutionPolicyChangeRequired || !got.FreshRuntimeUseAuthorizationRequired || !got.SeparateRuntimeOperationalExecutionGateRequired {
		t.Fatal("Event168 blockade omitted required policy boundary")
	}
	if got.RuntimeOperationalExecutionAuthorized || got.RuntimeOperationalExecutionPerformed || got.OperationalCapacityConsumed || got.CapacityUsableForInstallation || got.RuntimeCapacityClaimed || got.ProductionCapacityAuthorized || got.FilesystemObservationPerformedByGate || got.FilesystemMutationAuthorizedByGate || got.RuntimeActionAuthorizedByGate || got.DeletionAuthorizedByGate || got.ProductionScopeIncluded || safetyBoundaryOpened(got.Safety) {
		t.Fatal("Event168 blockade widened runtime operational authority")
	}
	if !got.DevelopmentEvidenceOnly || !got.PlanningOnly || !validUpperSHA256(got.BlockadeSHA256) || got.BlockadeSHA256 != runtimeOperationalExecutionBlockadeIdentity(got) {
		t.Fatal("Event168 blockade development identity is invalid")
	}

	again, err := BuildRuntimeOperationalExecutionBlockade(commitRaw)
	if err != nil || again.BlockadeSHA256 != got.BlockadeSHA256 {
		t.Fatal("Event168 blockade is not deterministic")
	}
}

func TestBuildRuntimeOperationalExecutionBlockadeRejectsDriftedOrIncompleteCommit(t *testing.T) {
	commitRaw := event168ValidCommitRaw(t)
	var commit OperationalCapacityRuntimeUseCommit
	if err := json.Unmarshal(commitRaw, &commit); err != nil {
		t.Fatal(err)
	}
	commit.BoundedOperationalCapacityBytes++
	commit.CommitSHA256 = operationalCapacityRuntimeUseCommitIdentity(commit)
	driftedRaw, err := json.Marshal(commit)
	if err != nil {
		t.Fatal(err)
	}
	got, err := BuildRuntimeOperationalExecutionBlockade(driftedRaw)
	if err != nil {
		t.Fatalf("self-consistent bounded Event167 commit should remain admissible to the blockade: %v", err)
	}
	if got.BoundedOperationalCapacityBytes != commit.BoundedOperationalCapacityBytes {
		t.Fatal("Event168 blockade did not preserve the admitted Event167 byte count")
	}

	commit.BoundedOperationalCapacityBytes = 0
	commit.CommitSHA256 = operationalCapacityRuntimeUseCommitIdentity(commit)
	zeroRaw, err := json.Marshal(commit)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := BuildRuntimeOperationalExecutionBlockade(zeroRaw); err == nil {
		t.Fatal("accepted Event167 commit with zero bounded capacity")
	}
}

func TestBuildRuntimeOperationalExecutionBlockadeRejectsUnknownFieldsAndAuthorityWidening(t *testing.T) {
	commitRaw := event168ValidCommitRaw(t)
	var object map[string]any
	if err := json.Unmarshal(commitRaw, &object); err != nil {
		t.Fatal(err)
	}
	object["unexpected_field"] = true
	unknownRaw, err := json.Marshal(object)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := BuildRuntimeOperationalExecutionBlockade(unknownRaw); err == nil {
		t.Fatal("accepted Event167 commit with unknown field")
	}

	var commit OperationalCapacityRuntimeUseCommit
	if err := json.Unmarshal(commitRaw, &commit); err != nil {
		t.Fatal(err)
	}
	commit.RuntimeOperationalUseAuthorizedByGate = true
	commit.CommitSHA256 = operationalCapacityRuntimeUseCommitIdentity(commit)
	widenedRaw, err := json.Marshal(commit)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := BuildRuntimeOperationalExecutionBlockade(widenedRaw); err == nil {
		t.Fatal("accepted Event167 commit that widened runtime operational-use authority")
	}
}
