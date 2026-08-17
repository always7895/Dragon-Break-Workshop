package main

import (
	"os"
	"path/filepath"
	"testing"

	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/modarchive"
	"skyrimmodops/supervisor/internal/outputx"
)

func TestPermanentQualificationLocalLockBindsExactArtifactBytes(t *testing.T) {
	t.Setenv("LOCALAPPDATA", t.TempDir())
	root := t.TempDir()
	if err := os.WriteFile(filepath.Join(root, "ModOpsSupervisor.exe"), []byte("exe-bytes"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(root, "PACKAGE-MANIFEST.json"), []byte("{\"manifest\":true}\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	artifact := filepath.Join(t.TempDir(), "qualification.zip")
	if err := os.WriteFile(artifact, []byte("qualification-artifact-v1"), 0o600); err != nil {
		t.Fatal(err)
	}
	artifactSHA, err := hashx.File(artifact)
	if err != nil {
		t.Fatal(err)
	}
	q := modarchive.PermanentQualificationReport{
		Passed:                     true,
		ProductionCommandQualified: true,
		Preflight: modarchive.PermanentCandidatePreflightReport{
			MO2Root:       `E:\\Modding\\Skyrim\\MO2`,
			ProfileName:   "Skyrim CHT BFCO",
			ProfileRoot:   `E:\\Modding\\Skyrim\\MO2\\profiles\\Skyrim CHT BFCO`,
			ModsRoot:      `E:\\Modding\\Skyrim\\MO2\\mods`,
			OverwriteRoot: `E:\\Modding\\Skyrim\\MO2\\overwrite`,
		},
	}
	published := outputx.Published{ZIP: artifact, Audit: outputx.Audit{Passed: true, SHA256: artifactSHA}}
	if err := writePermanentQualificationLock(root, published, q); err != nil {
		t.Fatal(err)
	}
	if err := verifyPermanentQualificationLock(root, artifact, q); err != nil {
		t.Fatalf("exact artifact should verify: %v", err)
	}
	if err := os.WriteFile(artifact, []byte("qualification-artifact-tampered"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := verifyPermanentQualificationLock(root, artifact, q); err == nil {
		t.Fatal("tampered qualification artifact unexpectedly matched local lock")
	}
}

func TestPermanentQualificationLocalLockBindsTargetIdentity(t *testing.T) {
	t.Setenv("LOCALAPPDATA", t.TempDir())
	root := t.TempDir()
	if err := os.WriteFile(filepath.Join(root, "ModOpsSupervisor.exe"), []byte("exe-bytes"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(root, "PACKAGE-MANIFEST.json"), []byte("{\"manifest\":true}\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	artifact := filepath.Join(t.TempDir(), "qualification.zip")
	if err := os.WriteFile(artifact, []byte("qualification-artifact-v1"), 0o600); err != nil {
		t.Fatal(err)
	}
	artifactSHA, err := hashx.File(artifact)
	if err != nil {
		t.Fatal(err)
	}
	q := modarchive.PermanentQualificationReport{Passed: true, ProductionCommandQualified: true, Preflight: modarchive.PermanentCandidatePreflightReport{MO2Root: `E:\\MO2`, ProfileName: "P", ProfileRoot: `E:\\MO2\\profiles\\P`, ModsRoot: `E:\\MO2\\mods`, OverwriteRoot: `E:\\MO2\\overwrite`}}
	if err := writePermanentQualificationLock(root, outputx.Published{ZIP: artifact, Audit: outputx.Audit{Passed: true, SHA256: artifactSHA}}, q); err != nil {
		t.Fatal(err)
	}
	tampered := q
	tampered.Preflight.ModsRoot = `E:\\OtherMO2\\mods`
	if err := verifyPermanentQualificationLock(root, artifact, tampered); err == nil {
		t.Fatal("target identity drift unexpectedly matched local qualification lock")
	}
}
