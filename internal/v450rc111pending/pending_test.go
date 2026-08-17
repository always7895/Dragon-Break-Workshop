package v450rc111pending

import (
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

func projectRoot(t *testing.T) string {
	t.Helper()
	_, file, _, ok := runtime.Caller(0)
	if !ok {
		t.Fatal("runtime.Caller failed")
	}
	return filepath.Clean(filepath.Join(filepath.Dir(file), "..", ".."))
}

func TestLoadProjectPendingState(t *testing.T) {
	s, err := Load(projectRoot(t))
	if err != nil {
		t.Fatal(err)
	}
	if s.AcceptanceSealed || s.Status != "PENDING_EVENT62_WINDOWS_ACCEPTANCE" || s.ProductionAuthorizationGateAuthorized || s.ProductionFormalProfileWriteAuthorized {
		t.Fatalf("unsafe pending state: %+v", s)
	}
}

func TestLoadRejectsCapabilityGrant(t *testing.T) {
	root := t.TempDir()
	p := filepath.Join(root, filepath.FromSlash(RelativePath))
	if err := os.MkdirAll(filepath.Dir(p), 0o755); err != nil {
		t.Fatal(err)
	}
	b, err := os.ReadFile(filepath.Join(projectRoot(t), filepath.FromSlash(RelativePath)))
	if err != nil {
		t.Fatal(err)
	}
	bad := strings.Replace(string(b), `"production_formal_profile_write_authorized": false`, `"production_formal_profile_write_authorized": true`, 1)
	if err := os.WriteFile(p, []byte(bad), 0o644); err != nil {
		t.Fatal(err)
	}
	if _, err := Load(root); err == nil {
		t.Fatal("expected capability grant rejection")
	}
}

func TestLoadRejectsUnknownField(t *testing.T) {
	root := t.TempDir()
	p := filepath.Join(root, filepath.FromSlash(RelativePath))
	if err := os.MkdirAll(filepath.Dir(p), 0o755); err != nil {
		t.Fatal(err)
	}
	b, err := os.ReadFile(filepath.Join(projectRoot(t), filepath.FromSlash(RelativePath)))
	if err != nil {
		t.Fatal(err)
	}
	bad := strings.Replace(string(b), "{", "{\n  \"unexpected\": true,", 1)
	if err := os.WriteFile(p, []byte(bad), 0o644); err != nil {
		t.Fatal(err)
	}
	if _, err := Load(root); err == nil {
		t.Fatal("expected strict schema rejection")
	}
}

func TestLoadRejectsPrematureSeal(t *testing.T) {
	root := t.TempDir()
	p := filepath.Join(root, filepath.FromSlash(RelativePath))
	if err := os.MkdirAll(filepath.Dir(p), 0o755); err != nil {
		t.Fatal(err)
	}
	b, err := os.ReadFile(filepath.Join(projectRoot(t), filepath.FromSlash(RelativePath)))
	if err != nil {
		t.Fatal(err)
	}
	bad := strings.Replace(string(b), `"acceptance_sealed": false`, `"acceptance_sealed": true`, 1)
	if err := os.WriteFile(p, []byte(bad), 0o644); err != nil {
		t.Fatal(err)
	}
	if _, err := Load(root); err == nil {
		t.Fatal("expected premature Event 62 seal rejection")
	}
}
