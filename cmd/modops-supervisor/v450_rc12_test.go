package main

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
	"skyrimmodops/supervisor/internal/v450rc111seal"
)

func v450RC12ProjectRoot(t *testing.T) string {
	t.Helper()
	_, file, _, ok := runtime.Caller(0)
	if !ok {
		t.Fatal("runtime.Caller failed")
	}
	return filepath.Clean(filepath.Join(filepath.Dir(file), "..", ".."))
}

func v450RC12ProtectedInputs(root string) []string {
	return []string{
		filepath.Join(root, "config", "v450-rc11.1-windows-acceptance-pending.json"),
		filepath.Join(root, "config", "v450-rc11.1-event62-evidence-contract.json"),
		filepath.Join(root, "config", "v450-rc11.1-event62-seal-policy.json"),
		filepath.Join(root, "config", "v450-rc10-windows-acceptance-lock.json"),
		filepath.Join(root, "config", "v450-rc11-static-failure-lock.json"),
		filepath.Join(root, "fixtures", "v450-rc10-acceptance", "ModOps-v450-RC10-Windows-Acceptance-Event61.zip"),
	}
}

func hashProtected(t *testing.T, paths []string) map[string]string {
	t.Helper()
	out := map[string]string{}
	for _, p := range paths {
		h, err := hashx.File(p)
		if err != nil {
			t.Fatal(err)
		}
		out[p] = h
	}
	return out
}

func assertProtectedUnchanged(t *testing.T, before map[string]string) {
	t.Helper()
	for p, expected := range before {
		after, err := hashx.File(p)
		if err != nil {
			t.Fatal(err)
		}
		if after != expected {
			t.Fatalf("preflight mutated protected input: %s", p)
		}
	}
}

func writeV450RC12Event62Evidence(t *testing.T) string {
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

func TestV450RC12AuthorizationGatePreflightBlocksUntilEvent62(t *testing.T) {
	root := v450RC12ProjectRoot(t)
	before := hashProtected(t, v450RC12ProtectedInputs(root))
	out := t.TempDir()
	if err := cmdV450ProductionFormalProfileWriteAuthorizationGatePreflight([]string{"--package-root", root, "--out", out}); err != nil {
		t.Fatal(err)
	}
	b, err := os.ReadFile(filepath.Join(out, "production-formal-profile-write-authorization-gate-preflight.json"))
	if err != nil {
		t.Fatal(err)
	}
	var r v450RC12AuthorizationGatePreflightReport
	if err := json.Unmarshal(b, &r); err != nil {
		t.Fatal(err)
	}
	if !r.PreflightPassed || r.GateStatus != "BLOCKED_PENDING_EVENT62" || r.RC11_1ExpectedEvent != 62 || r.RC11_1AcceptanceSealed || r.Event62EvidenceVerified || !r.CommitPathQualificationAcceptanceNeeded || !r.ExactEvent62SealNeeded {
		t.Fatalf("unexpected gate status: %+v", r)
	}
	if r.HumanAuthorizationArtifactAccepted || r.ProductionCommitCommandAvailable || r.ProductionFormalProfileWriteAuthorized || r.ProductionModActivationAuthorized || r.LootCandidateSortAuthorized || r.LoadOrderApplyAuthorized || r.CloudCallsAuthorized || r.ProtectedEnvironmentWriteAttempted || r.FormalProfileWriteAttempted || r.ModActivationAttempted {
		t.Fatalf("authorization/write boundary violated: %+v", r)
	}
	assertProtectedUnchanged(t, before)
}

func TestV450RC12Event62EvidenceVerifyDoesNotSealOrAuthorize(t *testing.T) {
	root := v450RC12ProjectRoot(t)
	before := hashProtected(t, v450RC12ProtectedInputs(root))
	evidence := writeV450RC12Event62Evidence(t)
	out := t.TempDir()
	if err := cmdV450RC111Event62AcceptanceEvidenceVerify([]string{"--package-root", root, "--evidence", evidence, "--out", out}); err != nil {
		t.Fatal(err)
	}
	b, err := os.ReadFile(filepath.Join(out, "rc11.1-event62-acceptance-evidence-verification.json"))
	if err != nil {
		t.Fatal(err)
	}
	var r v450rc111event62.Result
	if err := json.Unmarshal(b, &r); err != nil {
		t.Fatal(err)
	}
	if !r.Passed || r.AcceptanceSealed || r.HumanAuthorizationArtifactAccepted || r.ProductionFormalProfileWriteAuthorized || r.ProductionModActivationAuthorized {
		t.Fatalf("unsafe Event 62 verification result: %+v", r)
	}
	assertProtectedUnchanged(t, before)
}

func TestV450RC12GateWithVerifiedEvidenceStillRequiresExactSeal(t *testing.T) {
	root := v450RC12ProjectRoot(t)
	evidence := writeV450RC12Event62Evidence(t)
	out := t.TempDir()
	if err := cmdV450ProductionFormalProfileWriteAuthorizationGatePreflight([]string{"--package-root", root, "--event62-evidence", evidence, "--out", out}); err != nil {
		t.Fatal(err)
	}
	b, err := os.ReadFile(filepath.Join(out, "production-formal-profile-write-authorization-gate-preflight.json"))
	if err != nil {
		t.Fatal(err)
	}
	var r v450RC12AuthorizationGatePreflightReport
	if err := json.Unmarshal(b, &r); err != nil {
		t.Fatal(err)
	}
	if r.GateStatus != "READY_FOR_EXACT_EVENT62_SEAL_REVIEW" || !r.Event62EvidenceVerified || r.Event62EvidenceSHA256 == "" || r.Event62EvidenceSizeBytes <= 0 || r.RC11_1AcceptanceSealed || !r.ExactEvent62SealNeeded {
		t.Fatalf("unexpected verified-evidence gate: %+v", r)
	}
	if r.HumanAuthorizationArtifactAccepted || r.ProductionCommitCommandAvailable || r.ProductionFormalProfileWriteAuthorized || r.ProductionModActivationAuthorized {
		t.Fatalf("verified evidence crossed authorization boundary: %+v", r)
	}
}

func TestV450RC12Event62SealReviewProducesProposalWithoutSealing(t *testing.T) {
	root := v450RC12ProjectRoot(t)
	before := hashProtected(t, v450RC12ProtectedInputs(root))
	evidence := writeV450RC12Event62Evidence(t)
	out := t.TempDir()
	if err := cmdV450RC111Event62AcceptanceSealReview([]string{"--package-root", root, "--evidence", evidence, "--out", out}); err != nil {
		t.Fatal(err)
	}
	b, err := os.ReadFile(filepath.Join(out, "event62-acceptance-seal-proposal.json"))
	if err != nil {
		t.Fatal(err)
	}
	var r v450rc111seal.Proposal
	if err := json.Unmarshal(b, &r); err != nil {
		t.Fatal(err)
	}
	if !r.Passed || !r.EvidenceVerified || r.AcceptanceSealed || r.LockCandidateCommitted || !r.LockCandidate.AcceptanceSealed {
		t.Fatalf("unexpected Event 62 seal proposal: %+v", r)
	}
	if r.HumanAuthorizationArtifactAccepted || r.ProductionCommitCommandAvailable || r.ProductionAuthorizationGateAuthorized || r.ProductionFormalProfileWriteAuthorized || r.ProductionModActivationAuthorized || r.LootCandidateSortAuthorized || r.LoadOrderApplyAuthorized || r.CloudCallsAuthorized {
		t.Fatalf("seal proposal crossed authorization boundary: %+v", r)
	}
	if _, err := os.Stat(filepath.Join(out, "v450-rc11.1-windows-acceptance-lock.proposed.json")); err != nil {
		t.Fatal(err)
	}
	assertProtectedUnchanged(t, before)
}

func TestV450RC12Event62SealReviewRejectsDirectSealFlag(t *testing.T) {
	root := v450RC12ProjectRoot(t)
	evidence := writeV450RC12Event62Evidence(t)
	if err := cmdV450RC111Event62AcceptanceSealReview([]string{"--package-root", root, "--evidence", evidence, "--seal"}); err == nil {
		t.Fatal("DEV3 seal review must not expose a direct seal flag")
	}
}

func TestV450RC12AuthorizationGatePreflightRejectsApprovalFlag(t *testing.T) {
	root := v450RC12ProjectRoot(t)
	if err := cmdV450ProductionFormalProfileWriteAuthorizationGatePreflight([]string{"--package-root", root, "--approve"}); err == nil {
		t.Fatal("authorization preflight must not accept an approval flag")
	}
}

func TestRC12SourceDisablesRC10FailureInjectionRerun(t *testing.T) {
	root := v450RC12ProjectRoot(t)
	b, err := os.ReadFile(filepath.Join(root, "cmd", "modops-supervisor", "main.go"))
	if err != nil {
		t.Fatal(err)
	}
	text := string(b)
	want := `case "v450-formal-profile-activation-failure-injection":
		err = errors.New("RC10 Formal Profile Activation Failure-Injection rerun is disabled after Event 61 acceptance")`
	if !strings.Contains(text, want) {
		t.Fatal("RC12 must hard-disable the RC10 failure-injection rerun at command dispatch")
	}
}
