package regression

import (
	"archive/zip"
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

func TestRC20LiveCouncilLockShape(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	if err := VerifyRC20WindowsLiveCouncilFailure(root); err != nil {
		t.Fatal(err)
	}
}

func TestRC20QualificationFixtureContainsSevenModePipelines(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	data, err := os.ReadFile(filepath.Join(root, "fixtures", "rc20", "windows-live-council-regression-lock.json"))
	if err != nil {
		t.Fatal(err)
	}
	var lock rc20LiveCouncilLock
	if err := json.Unmarshal(data, &lock); err != nil {
		t.Fatal(err)
	}
	var name string
	for _, a := range lock.Artifacts {
		if a.Kind == "QUALIFICATION_MATRIX" {
			name = a.Filename
		}
	}
	zr, err := zip.OpenReader(filepath.Join(root, "fixtures", "rc20", name))
	if err != nil {
		t.Fatal(err)
	}
	defer zr.Close()
	count := 0
	for _, f := range zr.File {
		if filepath.ToSlash(filepath.Dir(f.Name)) == "pipelines" {
			count++
		}
	}
	if count != 7 {
		t.Fatalf("got %d pipeline fixtures, want 7", count)
	}
}
