package v450rc10acceptance

import (
	"archive/zip"
	"encoding/json"
	"io"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/hashx"
)

func packageRoot(t *testing.T) string {
	t.Helper()
	_, file, _, ok := runtime.Caller(0)
	if !ok {
		t.Fatal("runtime.Caller failed")
	}
	return filepath.Clean(filepath.Join(filepath.Dir(file), "..", ".."))
}

func copyFile(t *testing.T, src, dst string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(dst), 0o755); err != nil {
		t.Fatal(err)
	}
	in, err := os.Open(src)
	if err != nil {
		t.Fatal(err)
	}
	defer in.Close()
	out, err := os.Create(dst)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := io.Copy(out, in); err != nil {
		out.Close()
		t.Fatal(err)
	}
	if err := out.Close(); err != nil {
		t.Fatal(err)
	}
}

func tempAcceptedRoot(t *testing.T) string {
	t.Helper()
	srcRoot := packageRoot(t)
	root := t.TempDir()
	copyFile(t,
		filepath.Join(srcRoot, "config", "v450-rc10-windows-acceptance-lock.json"),
		filepath.Join(root, "config", "v450-rc10-windows-acceptance-lock.json"))
	copyFile(t,
		filepath.Join(srcRoot, "fixtures", "v450-rc10-acceptance", "ModOps-v450-RC10-Windows-Acceptance-Event61.zip"),
		filepath.Join(root, "fixtures", "v450-rc10-acceptance", "ModOps-v450-RC10-Windows-Acceptance-Event61.zip"))
	return root
}

func loadLock(t *testing.T, root string) Lock {
	t.Helper()
	b, err := os.ReadFile(filepath.Join(root, "config", "v450-rc10-windows-acceptance-lock.json"))
	if err != nil {
		t.Fatal(err)
	}
	var l Lock
	if err := json.Unmarshal(b, &l); err != nil {
		t.Fatal(err)
	}
	return l
}

func writeLock(t *testing.T, root string, l Lock) {
	t.Helper()
	b, err := json.MarshalIndent(l, "", "  ")
	if err != nil {
		t.Fatal(err)
	}
	b = append(b, '\n')
	if err := os.WriteFile(filepath.Join(root, "config", "v450-rc10-windows-acceptance-lock.json"), b, 0o644); err != nil {
		t.Fatal(err)
	}
}

func rewriteEvidence(t *testing.T, root string, rename func(index int, name string) string, mutate func(index int, name string, data []byte) []byte) {
	t.Helper()
	l := loadLock(t, root)
	path := filepath.Join(root, filepath.FromSlash(l.Evidence.RelativePath))
	zr, err := zip.OpenReader(path)
	if err != nil {
		t.Fatal(err)
	}
	type member struct {
		name string
		data []byte
	}
	members := make([]member, 0, len(zr.File))
	for i, f := range zr.File {
		rc, err := f.Open()
		if err != nil {
			zr.Close()
			t.Fatal(err)
		}
		data, err := io.ReadAll(rc)
		rc.Close()
		if err != nil {
			zr.Close()
			t.Fatal(err)
		}
		name := f.Name
		if rename != nil {
			name = rename(i, name)
		}
		if mutate != nil {
			data = mutate(i, name, data)
		}
		members = append(members, member{name: name, data: data})
	}
	zr.Close()
	if err := os.Remove(path); err != nil {
		t.Fatal(err)
	}
	out, err := os.Create(path)
	if err != nil {
		t.Fatal(err)
	}
	zw := zip.NewWriter(out)
	for _, m := range members {
		h := &zip.FileHeader{Name: m.name, Method: zip.Deflate}
		w, err := zw.CreateHeader(h)
		if err != nil {
			zw.Close()
			out.Close()
			t.Fatal(err)
		}
		if _, err := w.Write(m.data); err != nil {
			zw.Close()
			out.Close()
			t.Fatal(err)
		}
	}
	if err := zw.Close(); err != nil {
		out.Close()
		t.Fatal(err)
	}
	if err := out.Close(); err != nil {
		t.Fatal(err)
	}
	info, err := os.Stat(path)
	if err != nil {
		t.Fatal(err)
	}
	h, err := hashx.File(path)
	if err != nil {
		t.Fatal(err)
	}
	l.Evidence.SizeBytes = info.Size()
	l.Evidence.SHA256 = strings.ToUpper(h)
	writeLock(t, root, l)
}

func TestVerifyPackageLocalRC10Acceptance(t *testing.T) {
	r, m, err := Verify(packageRoot(t))
	if err != nil {
		t.Fatal(err)
	}
	if !r.Passed || r.Event != 61 || r.AcceptedCandidate != "0.2.0-preview.4.5.0.rc.10" || r.ScenarioCount != 8 || r.ScenariosPassed != 8 || r.RecoveryUsedScenarios != 2 || !r.ProtectedTargetsUnchanged || !r.CommitPathQualificationAuthorized || r.ProductionFormalProfileWriteAuthorized || r.ProductionModActivationAuthorized {
		t.Fatalf("unexpected result: %+v", r)
	}
	if !m.Passed || !m.AllExpectedFailuresRolledBack || !m.AllProtectedTargetsUnchanged {
		t.Fatalf("unexpected matrix: %+v", m)
	}
}

func TestVerifyRejectsEvidenceByteDrift(t *testing.T) {
	root := tempAcceptedRoot(t)
	l := loadLock(t, root)
	path := filepath.Join(root, filepath.FromSlash(l.Evidence.RelativePath))
	f, err := os.OpenFile(path, os.O_APPEND|os.O_WRONLY, 0)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := f.Write([]byte("tamper")); err != nil {
		f.Close()
		t.Fatal(err)
	}
	f.Close()
	if _, _, err := Verify(root); err == nil || !strings.Contains(err.Error(), "evidence size mismatch") {
		t.Fatalf("expected evidence size mismatch, got %v", err)
	}
}

func TestVerifyRejectsCapabilityBoundaryDrift(t *testing.T) {
	root := tempAcceptedRoot(t)
	l := loadLock(t, root)
	l.ProductionFormalProfileWriteAuthorized = true
	writeLock(t, root, l)
	if _, _, err := Verify(root); err == nil || !strings.Contains(err.Error(), "capability boundary mismatch") {
		t.Fatalf("expected capability boundary mismatch, got %v", err)
	}
}

func TestVerifyRejectsUnsafeEvidenceMember(t *testing.T) {
	root := tempAcceptedRoot(t)
	rewriteEvidence(t, root, func(index int, name string) string {
		if index == 0 {
			return "../escape.json"
		}
		return name
	}, nil)
	if _, _, err := Verify(root); err == nil || !strings.Contains(err.Error(), "unsafe RC10 evidence member") {
		t.Fatalf("expected unsafe member rejection, got %v", err)
	}
}

func TestVerifyRejectsCaseFoldDuplicateEvidenceMember(t *testing.T) {
	root := tempAcceptedRoot(t)
	rewriteEvidence(t, root, func(index int, name string) string {
		if index == 1 {
			return "artifact-manifest.json"
		}
		return name
	}, nil)
	if _, _, err := Verify(root); err == nil || !strings.Contains(err.Error(), "duplicate RC10 evidence member") {
		t.Fatalf("expected duplicate member rejection, got %v", err)
	}
}

func TestVerifyRejectsAcceptedMatrixSemanticDrift(t *testing.T) {
	root := tempAcceptedRoot(t)
	rewriteEvidence(t, root, nil, func(_ int, name string, data []byte) []byte {
		if name != "formal-profile-activation-failure-matrix.json" {
			return data
		}
		var m map[string]any
		if err := json.Unmarshal(data, &m); err != nil {
			t.Fatal(err)
		}
		m["production_formal_profile_write_authorized"] = true
		b, err := json.MarshalIndent(m, "", "  ")
		if err != nil {
			t.Fatal(err)
		}
		return append(b, '\n')
	})
	if _, _, err := Verify(root); err == nil || !strings.Contains(err.Error(), "production boundary mismatch") {
		t.Fatalf("expected production boundary mismatch, got %v", err)
	}
}
