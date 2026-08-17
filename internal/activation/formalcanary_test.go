package activation

import (
	"archive/zip"
	"encoding/json"
	"io"
	"os"
	"path/filepath"
	"runtime"
	"testing"

	"skyrimmodops/supervisor/internal/modarchive"
)

func rc7SourceRoot(t *testing.T) string {
	t.Helper()
	_, f, _, _ := runtime.Caller(0)
	return filepath.Clean(filepath.Join(filepath.Dir(f), "..", ".."))
}

func readRC6PreflightFixture(t *testing.T) FormalActivationPreflightReport {
	t.Helper()
	p := filepath.Join(rc7SourceRoot(t), "fixtures", "v450-rc6-acceptance", "ModOps-v450-RC6-Formal-Profile-Activation-Preflight-20260816-234039.461.zip")
	z, err := zip.OpenReader(p)
	if err != nil {
		t.Fatal(err)
	}
	defer z.Close()
	for _, f := range z.File {
		if f.Name != "formal-profile-activation-preflight.json" {
			continue
		}
		r, err := f.Open()
		if err != nil {
			t.Fatal(err)
		}
		b, err := io.ReadAll(r)
		_ = r.Close()
		if err != nil {
			t.Fatal(err)
		}
		var out FormalActivationPreflightReport
		if err := json.Unmarshal(b, &out); err != nil {
			t.Fatal(err)
		}
		return out
	}
	t.Fatal("RC6 preflight report missing")
	return FormalActivationPreflightReport{}
}

func TestAcceptedRC6FormalPreflightContract(t *testing.T) {
	r := readRC6PreflightFixture(t)
	if err := validateAcceptedFormalPreflight(r); err != nil {
		t.Fatal(err)
	}
	if r.CandidateModName != "_ModOpsFormalActivationCandidate-025bf2b11297" || r.ProspectiveMO2WriteSetCount != 15 {
		t.Fatal("unexpected RC6 candidate identity")
	}
}

func TestFormalCandidateWriteSetMatchesAcceptedRC6(t *testing.T) {
	r := readRC6PreflightFixture(t)
	root := rc7SourceRoot(t)
	stage := t.TempDir()
	prep, err := modarchive.Prepare(filepath.Join(root, "fixtures", "v440", "synthetic-harmless-mod.zip"), filepath.Join(stage, "archive"))
	if err != nil {
		t.Fatal(err)
	}
	dirs, files, err := formalCandidateWriteSet(r.CandidateModPath, ".modops-formal-activation-owner.json", prep.Plan)
	if err != nil {
		t.Fatal(err)
	}
	set := append(append([]string{}, dirs...), files...)
	if !samePathSet(set, r.ProspectiveRepositoryWriteSet) {
		t.Fatalf("repository write-set drift: got %v want %v", set, r.ProspectiveRepositoryWriteSet)
	}
}

func TestRemoveFormalOwnedCandidateMissingMarkerOnlyEmpty(t *testing.T) {
	root := filepath.Join(t.TempDir(), "candidate")
	if err := os.Mkdir(root, 0o700); err != nil {
		t.Fatal(err)
	}
	if err := removeFormalOwnedCandidate(root, "123456abcdef", "Candidate", ".modops-formal-activation-owner.json"); err != nil {
		t.Fatal(err)
	}
	if !absent(root) {
		t.Fatal("empty unowned candidate root not removed")
	}
	root = filepath.Join(t.TempDir(), "candidate")
	if err := os.Mkdir(root, 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(root, "unknown.txt"), []byte("x"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := removeFormalOwnedCandidate(root, "123456abcdef", "Candidate", ".modops-formal-activation-owner.json"); err == nil {
		t.Fatal("nonempty unowned candidate root accepted")
	}
}

func TestFormalRecoveryTxIDValidation(t *testing.T) {
	for _, x := range []string{"", "123", "ABCDEF123456", "zzzzzzzzzzzz", "0123456789abx"} {
		if regexpTxID(x) {
			t.Fatalf("accepted invalid txid %q", x)
		}
	}
	if !regexpTxID("0123456789ab") {
		t.Fatal("valid txid rejected")
	}
}

func TestFormalCanaryTargetLocksMO2ExecutableAndINI(t *testing.T) {
	r := readRC6PreflightFixture(t)
	current := r.CurrentTargetRecheck.BeforeTarget
	current.Version = "0.2.0-preview.4.5.0.rc.8"
	if !sameTargetForFormalCanary(current, r) {
		t.Fatal("accepted exact target identity rejected")
	}
	mutations := []func(*modarchive.TargetPreflightReport){
		func(x *modarchive.TargetPreflightReport) { x.ModOrganizerExe.SHA256 = "00" },
		func(x *modarchive.TargetPreflightReport) { x.ModOrganizerIni.SizeBytes++ },
		func(x *modarchive.TargetPreflightReport) { x.ModOrganizerExe.Path += ".other" },
	}
	for i, mutate := range mutations {
		x := current
		mutate(&x)
		if sameTargetForFormalCanary(x, r) {
			t.Fatalf("target identity mutation %d was accepted", i)
		}
	}
}

func TestValidateFormalCandidatePayloadConsumesWalkRelativePaths(t *testing.T) {
	root := filepath.Join(t.TempDir(), "candidate")
	stage := filepath.Join(t.TempDir(), "stage")
	if err := os.MkdirAll(root, 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(stage, 0o700); err != nil {
		t.Fatal(err)
	}
	plan := modarchive.Plan{Entries: []modarchive.PlanEntry{
		{ArchivePath: "Data/Interface/Test.txt", TargetPath: "Interface/Test.txt", SizeBytes: 3},
		{ArchivePath: "Data/SKSE/Plugins/Test.ini", TargetPath: "SKSE/Plugins/Test.ini", SizeBytes: 4},
	}}
	for _, e := range plan.Entries {
		b := []byte("abc")
		if e.SizeBytes == 4 {
			b = []byte("defg")
		}
		src := filepath.Join(stage, filepath.FromSlash(e.ArchivePath))
		dst := filepath.Join(root, filepath.FromSlash(e.TargetPath))
		if err := os.MkdirAll(filepath.Dir(src), 0o700); err != nil {
			t.Fatal(err)
		}
		if err := os.MkdirAll(filepath.Dir(dst), 0o700); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(src, b, 0o600); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(dst, b, 0o600); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.WriteFile(filepath.Join(root, ".modops-formal-activation-owner.json"), []byte("{}\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := validateFormalCandidatePayload(root, plan, stage); err != nil {
		t.Fatalf("WalkRegularFiles relative-path contract regression: %v", err)
	}
}
