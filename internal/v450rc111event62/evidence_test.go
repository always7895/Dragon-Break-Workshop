package v450rc111event62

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

func projectRoot(t *testing.T) string {
	t.Helper()
	_, f, _, ok := runtime.Caller(0)
	if !ok {
		t.Fatal("runtime.Caller failed")
	}
	return filepath.Clean(filepath.Join(filepath.Dir(f), "..", ".."))
}

func mustJSON(t *testing.T, v any) []byte {
	t.Helper()
	b, err := json.MarshalIndent(v, "", "  ")
	if err != nil {
		t.Fatal(err)
	}
	return append(b, '\n')
}

func validQualification() QualificationReport {
	return QualificationReport{
		SchemaVersion:               "modops.v450-formal-activation-commit-path-qualification.v1",
		Version:                     "0.2.0-preview.4.5.0.rc.11.1",
		GeneratedAt:                 "2026-08-17T00:00:00Z",
		Passed:                      true,
		Phase:                       "FORMAL_PROFILE_ACTIVATION_COMMIT_PATH_QUALIFICATION",
		ParentEvent:                 61,
		ParentCandidate:             "0.2.0-preview.4.5.0.rc.10",
		ParentEvidenceSHA256:        "568C1F8469D4339C2C65E4B4B6598A5D31395643AC312BA11022CCE17950DBF1",
		ParentAcceptanceLocked:      true,
		ParentScenarioCount:         8,
		ParentScenariosPassed:       8,
		ParentRecoveryUsedScenarios: 2,
		CommitPathModel:             "ACCEPTED_RC8_ATOMIC_MODLIST_REPLACE_PLUS_RC10_FAILURE_RECOVERY_PROOF",
		CommitPathQualificationMode: "EVIDENCE_BOUND_READ_ONLY_NO_REEXECUTION",
		ProtectedTargetsUnchanged:   true,
		NextGate:                    "HUMAN_REVIEW_BEFORE_ANY_PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZATION",
	}
}

func validAcceptance(qSHA string) Acceptance {
	return Acceptance{
		SchemaVersion:                     "modops.v450-rc11.1-event62-windows-acceptance.v1",
		Candidate:                         "0.2.0-preview.4.5.0.rc.11.1",
		Event:                             62,
		Acceptance:                        "PASS",
		Phase:                             "FORMAL_PROFILE_ACTIVATION_COMMIT_PATH_QUALIFICATION",
		QualificationReportMember:         "formal-profile-activation-commit-path-qualification.json",
		QualificationReportSHA256:         qSHA,
		PackageVerificationPassed:         true,
		PowerShellCompatibilityPassed:     true,
		RC11StaticFailureRegressionPassed: true,
		RC10WindowsParentVerifyPassed:     true,
		CommitPathQualificationPassed:     true,
		CommitPathQualificationMode:       "EVIDENCE_BOUND_READ_ONLY_NO_REEXECUTION",
		ParentEvent:                       61,
		ParentCandidate:                   "0.2.0-preview.4.5.0.rc.10",
		ParentEvidenceSHA256:              "568C1F8469D4339C2C65E4B4B6598A5D31395643AC312BA11022CCE17950DBF1",
		ProtectedTargetsUnchanged:         true,
		GeneratedAt:                       "2026-08-17T00:01:00Z",
		TestExecutorState:                 "WAITING_FOR_V450_POST_RC11_HUMAN_AUTHORIZATION_DECISION",
	}
}

func writeEvidenceZip(t *testing.T, mutateQ func(*QualificationReport), mutateA func(*Acceptance), extra map[string][]byte) string {
	t.Helper()
	q := validQualification()
	if mutateQ != nil {
		mutateQ(&q)
	}
	qb := mustJSON(t, q)
	a := validAcceptance(strings.ToUpper(hashx.Bytes(qb)))
	if mutateA != nil {
		mutateA(&a)
	}
	ab := mustJSON(t, a)
	manifest := Manifest{SchemaVersion: "modops.event62-artifact-manifest.v1", Files: []ManifestEntry{
		{Path: "formal-profile-activation-commit-path-qualification.json", Size: int64(len(qb)), SHA256: strings.ToUpper(hashx.Bytes(qb))},
		{Path: "event62-windows-acceptance.json", Size: int64(len(ab)), SHA256: strings.ToUpper(hashx.Bytes(ab))},
	}}
	mb := mustJSON(t, manifest)

	p := filepath.Join(t.TempDir(), "event62.zip")
	f, err := os.Create(p)
	if err != nil {
		t.Fatal(err)
	}
	zw := zip.NewWriter(f)
	for _, item := range []struct {
		name string
		data []byte
	}{
		{"ARTIFACT-MANIFEST.json", mb},
		{"formal-profile-activation-commit-path-qualification.json", qb},
		{"event62-windows-acceptance.json", ab},
	} {
		w, err := zw.Create(item.name)
		if err != nil {
			t.Fatal(err)
		}
		if _, err := w.Write(item.data); err != nil {
			t.Fatal(err)
		}
	}
	for name, data := range extra {
		w, err := zw.Create(name)
		if err != nil {
			t.Fatal(err)
		}
		if _, err := w.Write(data); err != nil {
			t.Fatal(err)
		}
	}
	if err := zw.Close(); err != nil {
		t.Fatal(err)
	}
	if err := f.Close(); err != nil {
		t.Fatal(err)
	}
	return p
}

func TestLoadContractProjectState(t *testing.T) {
	c, err := LoadContract(projectRoot(t))
	if err != nil {
		t.Fatal(err)
	}
	if c.Event != 62 || c.Candidate != "0.2.0-preview.4.5.0.rc.11.1" || c.ProductionFormalProfileWriteAuthorized {
		t.Fatalf("unexpected contract: %+v", c)
	}
}

func TestVerifyValidEvidenceIsVerifiedButNotSealed(t *testing.T) {
	p := writeEvidenceZip(t, nil, nil, nil)
	r, err := Verify(projectRoot(t), p)
	if err != nil {
		t.Fatal(err)
	}
	if !r.Passed || r.Event != 62 || r.AcceptanceSealed || r.HumanAuthorizationArtifactAccepted || r.ProductionFormalProfileWriteAuthorized || r.ProductionModActivationAuthorized || !r.ProtectedTargetsUnchanged {
		t.Fatalf("unsafe result: %+v", r)
	}
}

func TestVerifyRejectsAcceptanceBeforeQualification(t *testing.T) {
	p := writeEvidenceZip(t, nil, func(a *Acceptance) { a.GeneratedAt = "2026-08-16T23:59:59Z" }, nil)
	if _, err := Verify(projectRoot(t), p); err == nil {
		t.Fatal("expected cross-document timestamp ordering rejection")
	}
}

func TestVerifyRejectsProductionCapabilityGrant(t *testing.T) {
	p := writeEvidenceZip(t, nil, func(a *Acceptance) { a.ProductionFormalProfileWriteAuthorized = true }, nil)
	if _, err := Verify(projectRoot(t), p); err == nil {
		t.Fatal("expected production capability rejection")
	}
}

func TestVerifyRejectsWrongQualificationVersion(t *testing.T) {
	p := writeEvidenceZip(t, func(q *QualificationReport) { q.Version = "0.2.0-preview.4.5.0.rc.12.dev.2" }, nil, nil)
	if _, err := Verify(projectRoot(t), p); err == nil {
		t.Fatal("expected qualification version rejection")
	}
}

func TestVerifyRejectsExtraOrCaseCollidingMember(t *testing.T) {
	p := writeEvidenceZip(t, nil, nil, map[string][]byte{"artifact-manifest.json": []byte("{}")})
	if _, err := Verify(projectRoot(t), p); err == nil {
		t.Fatal("expected exact/case-colliding member rejection")
	}
}

func TestVerifyRejectsUnsafeMember(t *testing.T) {
	p := writeEvidenceZip(t, nil, nil, map[string][]byte{"../escape.json": []byte("{}")})
	if _, err := Verify(projectRoot(t), p); err == nil {
		t.Fatal("expected traversal member rejection")
	}
}

func TestVerifyRejectsUnknownAcceptanceField(t *testing.T) {
	p := writeEvidenceZip(t, nil, nil, nil)
	// Repack the valid bundle with an injected unknown field while preserving
	// payload manifest identity so the strict JSON decoder is what rejects it.
	zr, err := zip.OpenReader(p)
	if err != nil {
		t.Fatal(err)
	}
	files := map[string][]byte{}
	for _, zf := range zr.File {
		rc, err := zf.Open()
		if err != nil {
			t.Fatal(err)
		}
		data, err := io.ReadAll(rc)
		_ = rc.Close()
		if err != nil {
			t.Fatal(err)
		}
		files[zf.Name] = data
	}
	_ = zr.Close()
	ab := files["event62-windows-acceptance.json"]
	ab = []byte(strings.Replace(string(ab), "{", "{\n  \"unexpected\": true,", 1))
	files["event62-windows-acceptance.json"] = ab
	// update manifest to ensure strict JSON schema, not hash drift, is the failure.
	var m Manifest
	if err := json.Unmarshal(files["ARTIFACT-MANIFEST.json"], &m); err != nil {
		t.Fatal(err)
	}
	for i := range m.Files {
		if m.Files[i].Path == "event62-windows-acceptance.json" {
			m.Files[i].Size = int64(len(ab))
			m.Files[i].SHA256 = strings.ToUpper(hashx.Bytes(ab))
		}
	}
	files["ARTIFACT-MANIFEST.json"] = mustJSON(t, m)
	out := filepath.Join(t.TempDir(), "unknown.zip")
	f, err := os.Create(out)
	if err != nil {
		t.Fatal(err)
	}
	zw := zip.NewWriter(f)
	for _, name := range []string{"ARTIFACT-MANIFEST.json", "formal-profile-activation-commit-path-qualification.json", "event62-windows-acceptance.json"} {
		w, err := zw.Create(name)
		if err != nil {
			t.Fatal(err)
		}
		if _, err := w.Write(files[name]); err != nil {
			t.Fatal(err)
		}
	}
	if err := zw.Close(); err != nil {
		t.Fatal(err)
	}
	if err := f.Close(); err != nil {
		t.Fatal(err)
	}
	if _, err := Verify(projectRoot(t), out); err == nil {
		t.Fatal("expected unknown acceptance field rejection")
	}
}
