package main

import (
	"encoding/json"
	"os"
	"path/filepath"
	"runtime"
	"testing"

	"skyrimmodops/supervisor/internal/buildinfo"
	"skyrimmodops/supervisor/internal/hashx"
)

func v450RC11PackageRoot(t *testing.T) string {
	t.Helper()
	_, file, _, ok := runtime.Caller(0)
	if !ok {
		t.Fatal("runtime.Caller failed")
	}
	return filepath.Clean(filepath.Join(filepath.Dir(file), "..", ".."))
}

func TestV450RC11CommitPathQualificationIsEvidenceBoundReadOnly(t *testing.T) {
	root := v450RC11PackageRoot(t)
	protected := []string{
		filepath.Join(root, "config", "v450-rc10-windows-acceptance-lock.json"),
		filepath.Join(root, "fixtures", "v450-rc10-acceptance", "ModOps-v450-RC10-Windows-Acceptance-Event61.zip"),
	}
	before := make(map[string]string, len(protected))
	for _, p := range protected {
		h, err := hashx.File(p)
		if err != nil {
			t.Fatal(err)
		}
		before[p] = h
	}

	out := t.TempDir()
	if err := cmdV450FormalProfileActivationCommitPathQualify([]string{"--package-root", root, "--out", out}); err != nil {
		t.Fatal(err)
	}

	b, err := os.ReadFile(filepath.Join(out, "formal-profile-activation-commit-path-qualification.json"))
	if err != nil {
		t.Fatal(err)
	}
	var r v450RC11CommitPathQualificationReport
	if err := json.Unmarshal(b, &r); err != nil {
		t.Fatal(err)
	}
	if !r.Passed || r.Version != buildinfo.Version || r.ParentEvent != 61 || !r.ParentAcceptanceLocked || r.ParentScenarioCount != 8 || r.ParentScenariosPassed != 8 || r.ParentRecoveryUsedScenarios != 2 {
		t.Fatalf("unexpected qualification identity: %+v", r)
	}
	if r.CommitExecutionAttempted || r.CommitExecutionAuthorized || r.FormalProfileWriteAttempted || r.ModActivationAttempted || r.RC10RerunAttempted || r.RecoveryRerunAttempted || r.SyntheticCandidateRerunAttempted || r.ModlistRerunAttempted || r.ProductionFormalProfileWriteAuthorized || r.ProductionModActivationAuthorized || r.LootCandidateSortAuthorized || r.LoadOrderApplyAuthorized || r.CloudCallsAuthorized {
		t.Fatalf("write/rerun boundary violated: %+v", r)
	}
	if !r.ProtectedTargetsUnchanged || r.CommitPathQualificationMode != "EVIDENCE_BOUND_READ_ONLY_NO_REEXECUTION" || r.NextGate != "HUMAN_REVIEW_BEFORE_ANY_PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZATION" {
		t.Fatalf("unexpected safety boundary: %+v", r)
	}

	for _, p := range protected {
		after, err := hashx.File(p)
		if err != nil {
			t.Fatal(err)
		}
		if after != before[p] {
			t.Fatalf("qualification mutated protected package evidence %s", p)
		}
	}
}
