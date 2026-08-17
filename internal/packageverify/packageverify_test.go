package packageverify

import (
	"os"
	"path/filepath"
	"testing"

	"skyrimmodops/supervisor/internal/atomicx"
	"skyrimmodops/supervisor/internal/buildinfo"
	"skyrimmodops/supervisor/internal/hashx"
)

func makePackage(t *testing.T) string {
	t.Helper()
	root := t.TempDir()
	if err := os.WriteFile(filepath.Join(root, "a.txt"), []byte("x"), 0o600); err != nil {
		t.Fatal(err)
	}
	h, _ := hashx.File(filepath.Join(root, "a.txt"))
	m := Manifest{Product: buildinfo.Product, Version: buildinfo.Version, BuildMode: "test", Files: map[string]string{"a.txt": h}}
	if err := atomicx.WriteJSON(filepath.Join(root, ManifestName), m); err != nil {
		t.Fatal(err)
	}
	return root
}

func TestVerifyGenericManifest(t *testing.T) {
	got, err := Verify(makePackage(t))
	if err != nil {
		t.Fatal(err)
	}
	if !got.Passed || got.FilesVerified != 1 {
		t.Fatalf("%+v", got)
	}
}

func TestVerifyRejectsUnmanifestedFile(t *testing.T) {
	root := makePackage(t)
	if err := os.WriteFile(filepath.Join(root, "extra.txt"), []byte("extra"), 0o600); err != nil {
		t.Fatal(err)
	}
	got, err := Verify(root)
	if err != nil {
		t.Fatal(err)
	}
	if got.Passed {
		t.Fatal("unmanifested file accepted")
	}
}

func TestVerifyRejectsCaseCollisionAndReservedPath(t *testing.T) {
	root := t.TempDir()
	m := Manifest{Product: buildinfo.Product, Version: buildinfo.Version, BuildMode: "test", Files: map[string]string{
		"A.txt": "0000000000000000000000000000000000000000000000000000000000000000",
		"a.txt": "0000000000000000000000000000000000000000000000000000000000000000",
		"CON":   "0000000000000000000000000000000000000000000000000000000000000000",
	}}
	if err := atomicx.WriteJSON(filepath.Join(root, ManifestName), m); err != nil {
		t.Fatal(err)
	}
	got, err := Verify(root)
	if err == nil && (got.Passed || len(got.Failures) == 0) {
		t.Fatalf("unsafe manifest accepted: %+v", got)
	}
}

func TestVerifyRejectsFoldedDuplicateManifestKeys(t *testing.T) {
	root := t.TempDir()
	payload := `{"product":"` + buildinfo.Product + `","Product":"evil","version":"` + buildinfo.Version + `","build_mode":"test","files":{"a.txt":"0000000000000000000000000000000000000000000000000000000000000000"}}`
	if err := os.WriteFile(filepath.Join(root, ManifestName), []byte(payload), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := Verify(root); err == nil {
		t.Fatal("folded duplicate manifest key was accepted")
	}
}
