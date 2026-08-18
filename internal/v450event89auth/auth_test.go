package v450event89auth

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func repositoryRoot(t *testing.T) string {
	t.Helper()
	return filepath.Clean(filepath.Join("..", ".."))
}

func copyFixture(t *testing.T) string {
	t.Helper()
	src := repositoryRoot(t)
	dst := t.TempDir()
	rels := []string{
		"config/v450-event89-human-authorization-contract.json",
		"config/v450-rc11.1-event62-evidence-contract.json",
		"config/v450-rc11.1-event62-seal-policy.json",
		"config/v450-rc11.1-windows-acceptance-lock.json",
		"fixtures/v450-event88-acceptance/Event88-Acceptance-Receipt.json",
		"fixtures/v450-event89-human-authorization/Event89-Human-Authorization.json",
		"fixtures/v450-rc11.1-event62/ModOps-v450-RC11.1-Windows-Acceptance-Event62.zip",
	}
	for _, rel := range rels {
		b, err := os.ReadFile(filepath.Join(src, filepath.FromSlash(rel)))
		if err != nil {
			t.Fatal(err)
		}
		p := filepath.Join(dst, filepath.FromSlash(rel))
		if err := os.MkdirAll(filepath.Dir(p), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(p, b, 0o600); err != nil {
			t.Fatal(err)
		}
	}
	return dst
}

func TestRepositoryEvent89HumanAuthorizationPasses(t *testing.T) {
	r, err := Verify(repositoryRoot(t))
	if err != nil {
		t.Fatal(err)
	}
	if !r.Passed || !r.SourceAcceptanceLockVerified || !r.Event62AcceptanceSealed || !r.HumanAuthorizationArtifactAccepted {
		t.Fatalf("unexpected Event89 result: %+v", r)
	}
	if r.ProductionCommitCommandAvailable || r.ProductionAuthorizationGateAuthorized || r.ProductionFormalProfileWriteAuthorized || r.ModActivation || r.ProductionModActivationAuthorized || r.LootCandidateSortAuthorized || r.LoadOrderApplyAuthorized || r.CloudAutomaticInvocation || r.ProtectedEnvironmentWriteAttempted || r.GitHubWriteAttempted {
		t.Fatalf("Event89 crossed production boundary: %+v", r)
	}
	if r.NextGate != "REQUIRE_SEPARATE_PRODUCTION_AUTHORIZATION_DECISION_BEFORE_ANY_PRODUCTION_WRITE" {
		t.Fatalf("unexpected next gate: %s", r.NextGate)
	}
}

func TestEvent89RejectsHumanArtifactByteDrift(t *testing.T) {
	root := copyFixture(t)
	p := filepath.Join(root, filepath.FromSlash(ExpectedArtifactRelativePath))
	b, err := os.ReadFile(p)
	if err != nil {
		t.Fatal(err)
	}
	b = append(b, ' ')
	if err := os.WriteFile(p, b, 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := Verify(root); err == nil || !strings.Contains(err.Error(), "SHA-256 mismatch") {
		t.Fatalf("expected artifact SHA mismatch, got %v", err)
	}
}

func TestEvent89RejectsEvent88ReceiptByteDrift(t *testing.T) {
	root := copyFixture(t)
	p := filepath.Join(root, filepath.FromSlash(ExpectedReceiptRelativePath))
	b, err := os.ReadFile(p)
	if err != nil {
		t.Fatal(err)
	}
	b = append(b, ' ')
	if err := os.WriteFile(p, b, 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := Verify(root); err == nil || !strings.Contains(err.Error(), "SHA-256 mismatch") {
		t.Fatalf("expected receipt SHA mismatch, got %v", err)
	}
}

func TestEvent89RejectsContractBindingDrift(t *testing.T) {
	root := copyFixture(t)
	p := filepath.Join(root, filepath.FromSlash(ContractRelativePath))
	b, err := os.ReadFile(p)
	if err != nil {
		t.Fatal(err)
	}
	bad := strings.Replace(string(b), "APPROVE_EVENT89_GATE_REVIEW_ONLY", "APPROVE_EVENT89_PRODUCTION_WRITE", 1)
	if err := os.WriteFile(p, []byte(bad), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := Verify(root); err == nil || !strings.Contains(err.Error(), "contract mismatch") {
		t.Fatalf("expected contract mismatch, got %v", err)
	}
}
