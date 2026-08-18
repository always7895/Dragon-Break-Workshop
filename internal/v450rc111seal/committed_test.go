package v450rc111seal

import (
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

func committedProjectRoot(t *testing.T) string {
	t.Helper()
	_, file, _, ok := runtime.Caller(0)
	if !ok {
		t.Fatal("runtime.Caller failed")
	}
	return filepath.Clean(filepath.Join(filepath.Dir(file), "..", ".."))
}

func copyCommittedFixture(t *testing.T) string {
	t.Helper()
	srcRoot := committedProjectRoot(t)
	dstRoot := t.TempDir()
	files := []string{
		"config/v450-rc11.1-event62-seal-policy.json",
		"config/v450-rc11.1-event62-evidence-contract.json",
		CommittedLockRelativePath,
		"fixtures/v450-rc11.1-event62/ModOps-v450-RC11.1-Windows-Acceptance-Event62.zip",
	}
	for _, rel := range files {
		src := filepath.Join(srcRoot, filepath.FromSlash(rel))
		dst := filepath.Join(dstRoot, filepath.FromSlash(rel))
		if err := os.MkdirAll(filepath.Dir(dst), 0o755); err != nil {
			t.Fatal(err)
		}
		b, err := os.ReadFile(src)
		if err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(dst, b, 0o600); err != nil {
			t.Fatal(err)
		}
	}
	return dstRoot
}

func TestVerifyCommittedAcceptance(t *testing.T) {
	r, err := VerifyCommitted(committedProjectRoot(t))
	if err != nil {
		t.Fatal(err)
	}
	if !r.Lock.AcceptanceSealed || !r.Evidence.Passed || r.Evidence.AcceptanceSealed {
		t.Fatalf("unexpected committed acceptance: %+v", r)
	}
	if r.Lock.Expected.HumanAuthorizationArtifactAccepted || r.Lock.ProductionAuthorizationGateAuthorized || r.Lock.ProductionFormalProfileWriteAuthorized || r.Lock.ProductionModActivationAuthorized || r.Lock.LootCandidateSortAuthorized || r.Lock.LoadOrderApplyAuthorized || r.Lock.CloudCallsAuthorized {
		t.Fatalf("committed acceptance crossed authorization boundary: %+v", r.Lock)
	}
}

func TestVerifyCommittedRejectsAuthorizationGrant(t *testing.T) {
	root := copyCommittedFixture(t)
	p := filepath.Join(root, filepath.FromSlash(CommittedLockRelativePath))
	b, err := os.ReadFile(p)
	if err != nil {
		t.Fatal(err)
	}
	bad := strings.Replace(string(b), `"production_formal_profile_write_authorized": false`, `"production_formal_profile_write_authorized": true`, 1)
	if bad == string(b) {
		t.Fatal("test mutation did not apply")
	}
	if err := os.WriteFile(p, []byte(bad), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := VerifyCommitted(root); err == nil {
		t.Fatal("committed lock granting production write must fail")
	}
}

func TestVerifyCommittedRejectsEvidenceDrift(t *testing.T) {
	root := copyCommittedFixture(t)
	p := filepath.Join(root, "fixtures", "v450-rc11.1-event62", "ModOps-v450-RC11.1-Windows-Acceptance-Event62.zip")
	f, err := os.OpenFile(p, os.O_APPEND|os.O_WRONLY, 0o600)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := f.Write([]byte{0}); err != nil {
		f.Close()
		t.Fatal(err)
	}
	if err := f.Close(); err != nil {
		t.Fatal(err)
	}
	if _, err := VerifyCommitted(root); err == nil {
		t.Fatal("committed evidence byte drift must fail")
	}
}

func TestVerifyCommittedIfPresentMissing(t *testing.T) {
	if _, ok, err := VerifyCommittedIfPresent(t.TempDir()); err != nil || ok {
		t.Fatalf("missing committed lock should be absent without error: ok=%v err=%v", ok, err)
	}
}
