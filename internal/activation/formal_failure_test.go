package activation

import (
	"os"
	"path/filepath"
	"runtime"
	"testing"
)

func rc9SourceRoot(t *testing.T) string {
	t.Helper()
	_, f, _, _ := runtime.Caller(0)
	return filepath.Clean(filepath.Join(filepath.Dir(f), "..", ".."))
}

func TestFormalActivationFailurePolicy(t *testing.T) {
	p, err := loadFormalActivationFailurePolicy(rc9SourceRoot(t))
	if err != nil {
		t.Fatal(err)
	}
	pts := FormalActivationFailurePoints()
	if len(pts) != 8 || len(p.FailurePoints) != 8 || len(p.RecoveryRequiredPoints) != 2 {
		t.Fatalf("unexpected failure matrix: %+v", p)
	}
	if p.RecoveryRequiredPoints[0] != FailFormalProcessInterrupt || p.RecoveryRequiredPoints[1] != FailFormalRollbackInterrupt {
		t.Fatal("recovery point order drift")
	}
	if !p.MandatoryRollback || !p.FormalFailureInjectionAuthorized || !p.FormalRecoveryQualificationAuthorized || p.ProductionModActivationAuthorized {
		t.Fatal("formal failure policy boundary drift")
	}
}

func TestFormalActivationFailureAcceptedRC6CandidateStillValid(t *testing.T) {
	r := readRC6PreflightFixture(t)
	if err := validateAcceptedFormalPreflight(r); err != nil {
		t.Fatal(err)
	}
	if r.ProspectiveMO2WriteSetCount != 15 || r.CandidateModName != "_ModOpsFormalActivationCandidate-025bf2b11297" {
		t.Fatal("RC6 candidate drift")
	}
}

func TestFormalFailureEmergencyCleanupSkipsCompletedRollback(t *testing.T) {
	base := t.TempDir()
	j := formalRecoveryJournal{
		TransactionID:    "ad16d3257be1",
		CandidateModPath: filepath.Join(base, "candidate"),
		FormalTempPath:   filepath.Join(base, "modlist.tmp"),
		BackupPath:       filepath.Join(base, "recovery", "ad16d3257be1-modlist.before.bin"),
	}
	if formalRollbackArtifactsRemain(j) {
		t.Fatal("all rollback artifacts are absent; emergency cleanup must be a no-op")
	}
	if err := emergencyRecoverFormalActivationIfNeeded(j, FormalActivationCanaryPolicy{}); err != nil {
		t.Fatalf("completed rollback must not be recovered twice: %v", err)
	}
}

func TestFormalFailureEmergencyCleanupStillRunsWhenArtifactRemains(t *testing.T) {
	base := t.TempDir()
	backup := filepath.Join(base, "recovery", "ad16d3257be1-modlist.before.bin")
	if err := os.MkdirAll(filepath.Dir(backup), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(backup, []byte("x"), 0o600); err != nil {
		t.Fatal(err)
	}
	j := formalRecoveryJournal{TransactionID: "ad16d3257be1", BackupPath: backup}
	if !formalRollbackArtifactsRemain(j) {
		t.Fatal("backup remains; emergency cleanup must not be suppressed")
	}
	if err := emergencyRecoverFormalActivationIfNeeded(j, FormalActivationCanaryPolicy{}); err == nil {
		t.Fatal("expected recovery validation to run and reject incomplete journal")
	}
}
