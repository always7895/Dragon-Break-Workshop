package modarchive

import (
	"archive/zip"
	"os"
	"path/filepath"
	"testing"
)

func writeZip(t *testing.T, path string, files map[string]string) {
	t.Helper()
	f, err := os.Create(path)
	if err != nil {
		t.Fatal(err)
	}
	zw := zip.NewWriter(f)
	for name, data := range files {
		h := &zip.FileHeader{Name: name, Method: zip.Store}
		w, err := zw.CreateHeader(h)
		if err != nil {
			t.Fatal(err)
		}
		if _, err := w.Write([]byte(data)); err != nil {
			t.Fatal(err)
		}
	}
	if err := zw.Close(); err != nil {
		t.Fatal(err)
	}
	if err := f.Close(); err != nil {
		t.Fatal(err)
	}
}

func fixtureFiles() map[string]string {
	return map[string]string{
		"Data/Interface/a.txt":    "a",
		"Data/SKSE/Plugins/b.ini": "b",
		"Data/meshes/x/c.txt":     "c",
		"Data/textures/x/d.dds":   "d",
	}
}

func TestPrepareAndTransactionRollback(t *testing.T) {
	root := t.TempDir()
	archive := filepath.Join(root, "mod.zip")
	writeZip(t, archive, fixtureFiles())
	prep, err := Prepare(archive, filepath.Join(root, "stage"))
	if err != nil {
		t.Fatal(err)
	}
	if prep.Plan.Layout != "DATA_FOLDER" {
		t.Fatalf("layout=%s", prep.Plan.Layout)
	}
	s, err := CreateSyntheticFormalEnvironment(filepath.Join(root, "sandbox"))
	if err != nil {
		t.Fatal(err)
	}
	r, err := RunTransaction(prep, s, FailNone)
	if err != nil {
		t.Fatalf("err=%v report=%+v", err, r)
	}
	if r.TransactionResult != "PASS_ROLLED_BACK" || !r.ExactWriteSetMatch || !r.FormalProfileUnchanged || !r.ExistingModsUnchanged || !r.OverwriteUnchanged {
		t.Fatalf("report=%+v", r)
	}
}

func TestFailureMatrix(t *testing.T) {
	root := t.TempDir()
	archive := filepath.Join(root, "mod.zip")
	writeZip(t, archive, fixtureFiles())
	prep, err := Prepare(archive, filepath.Join(root, "stage"))
	if err != nil {
		t.Fatal(err)
	}
	r, err := RunFailureMatrix(prep, filepath.Join(root, "matrix"))
	if err != nil {
		t.Fatal(err)
	}
	if !AllFailureMatrixPassed(r) {
		t.Fatalf("matrix=%+v", r)
	}
}

func TestRejectTraversalAndUnicode(t *testing.T) {
	root := t.TempDir()
	cases := []struct {
		name  string
		entry string
	}{
		{"traversal", "../evil.txt"},
		{"unicode", "Data/測試.txt"},
	}
	for _, tc := range cases {
		archive := filepath.Join(root, tc.name+".zip")
		writeZip(t, archive, map[string]string{tc.entry: "x"})
		if _, err := Prepare(archive, filepath.Join(root, "stage-"+tc.name)); err == nil {
			t.Fatalf("expected rejection for %s", tc.entry)
		}
	}
}

func TestRejectFOMOD(t *testing.T) {
	root := t.TempDir()
	archive := filepath.Join(root, "fomod.zip")
	writeZip(t, archive, map[string]string{"fomod/ModuleConfig.xml": "x", "Data/Interface/a.txt": "a"})
	if _, err := Prepare(archive, filepath.Join(root, "stage")); err == nil {
		t.Fatal("expected FOMOD rejection")
	}
}
