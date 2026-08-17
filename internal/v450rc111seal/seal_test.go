package v450rc111seal

import (
	"archive/zip"
	"encoding/json"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/v450rc111event62"
)

func projectRoot(t *testing.T) string {
	t.Helper()
	_, file, _, ok := runtime.Caller(0)
	if !ok {
		t.Fatal("runtime.Caller failed")
	}
	return filepath.Clean(filepath.Join(filepath.Dir(file), "..", ".."))
}

func writeEvidence(t *testing.T) string {
	t.Helper()
	q := v450rc111event62.QualificationReport{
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
	qb, err := json.MarshalIndent(q, "", "  ")
	if err != nil {
		t.Fatal(err)
	}
	qb = append(qb, '\n')
	qSHA := strings.ToUpper(hashx.Bytes(qb))
	a := v450rc111event62.Acceptance{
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
	ab, err := json.MarshalIndent(a, "", "  ")
	if err != nil {
		t.Fatal(err)
	}
	ab = append(ab, '\n')
	m := v450rc111event62.Manifest{SchemaVersion: "modops.event62-artifact-manifest.v1", Files: []v450rc111event62.ManifestEntry{
		{Path: "formal-profile-activation-commit-path-qualification.json", Size: int64(len(qb)), SHA256: qSHA},
		{Path: "event62-windows-acceptance.json", Size: int64(len(ab)), SHA256: strings.ToUpper(hashx.Bytes(ab))},
	}}
	mb, err := json.MarshalIndent(m, "", "  ")
	if err != nil {
		t.Fatal(err)
	}
	mb = append(mb, '\n')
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
	if err := zw.Close(); err != nil {
		t.Fatal(err)
	}
	if err := f.Close(); err != nil {
		t.Fatal(err)
	}
	return p
}

func TestReviewProducesReadOnlySealProposal(t *testing.T) {
	root := projectRoot(t)
	pending := filepath.Join(root, "config", "v450-rc11.1-windows-acceptance-pending.json")
	before, err := hashx.File(pending)
	if err != nil {
		t.Fatal(err)
	}
	p, err := Review(root, writeEvidence(t), "0.2.0-preview.4.5.0.rc.12.dev.3")
	if err != nil {
		t.Fatal(err)
	}
	if !p.Passed || !p.EvidenceVerified || p.AcceptanceSealed || p.LockCandidateCommitted || !p.LockCandidate.AcceptanceSealed {
		t.Fatalf("unexpected proposal: %+v", p)
	}
	if p.HumanAuthorizationArtifactAccepted || p.ProductionCommitCommandAvailable || p.ProductionAuthorizationGateAuthorized || p.ProductionFormalProfileWriteAuthorized || p.ProductionModActivationAuthorized || p.LootCandidateSortAuthorized || p.LoadOrderApplyAuthorized || p.CloudCallsAuthorized {
		t.Fatalf("proposal crossed authorization boundary: %+v", p)
	}
	after, err := hashx.File(pending)
	if err != nil {
		t.Fatal(err)
	}
	if before != after {
		t.Fatal("seal review mutated pending state")
	}
	if p.LockCandidate.Evidence.SHA256 != p.EvidenceSHA256 || p.LockCandidate.Evidence.SizeBytes != p.EvidenceSizeBytes || p.LockCandidate.Expected.QualificationReportSHA256 != p.QualificationReportSHA256 {
		t.Fatal("lock candidate not bound to exact evidence")
	}
}

func TestReviewRejectsMissingEvidence(t *testing.T) {
	if _, err := Review(projectRoot(t), "", "0.2.0-preview.4.5.0.rc.12.dev.3"); err == nil {
		t.Fatal("missing evidence must fail")
	}
}

func TestSealPolicyRejectsProductionCapability(t *testing.T) {
	root := projectRoot(t)
	data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(PolicyRelativePath)))
	if err != nil {
		t.Fatal(err)
	}
	tmp := t.TempDir()
	if err := os.MkdirAll(filepath.Join(tmp, "config"), 0o755); err != nil {
		t.Fatal(err)
	}
	bad := strings.Replace(string(data), `"production_formal_profile_write_authorized": false`, `"production_formal_profile_write_authorized": true`, 1)
	if err := os.WriteFile(filepath.Join(tmp, filepath.FromSlash(PolicyRelativePath)), []byte(bad), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := LoadPolicy(tmp); err == nil {
		t.Fatal("unsafe seal policy must fail")
	}
}
