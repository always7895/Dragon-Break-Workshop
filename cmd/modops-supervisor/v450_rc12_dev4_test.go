package main

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

func TestV450RC12DEV4AuthorizationGateRecognizesCommittedSourceSeal(t *testing.T) {
	root := v450RC12ProjectRoot(t)
	before := hashProtected(t, append(v450RC12ProtectedInputs(root),
		filepath.Join(root, "config", "v450-rc11.1-windows-acceptance-lock.json"),
		filepath.Join(root, "fixtures", "v450-rc11.1-event62", "ModOps-v450-RC11.1-Windows-Acceptance-Event62.zip"),
	))
	out := t.TempDir()
	if err := cmdV450ProductionFormalProfileWriteAuthorizationGatePreflight([]string{"--package-root", root, "--recognize-source-seal", "--out", out}); err != nil {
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
	if !r.PreflightPassed || r.GateStatus != "READY_FOR_HUMAN_AUTHORIZATION_ARTIFACT" || r.RC11_1AcceptanceStatus != "EVENT62_WINDOWS_ACCEPTANCE_SOURCE_SEALED" || !r.RC11_1AcceptanceSealed || !r.SourceAcceptanceLockVerified || r.SourceAcceptanceLockRelativePath != "config/v450-rc11.1-windows-acceptance-lock.json" {
		t.Fatalf("unexpected DEV4 sealed-source gate: %+v", r)
	}
	if !r.Event62EvidenceVerified || r.Event62EvidenceSHA256 != "6458B4D050BD8B32BEED6BF762E6C2F9B9ED404A2F85DAB9D9149E8BFBD76E00" || r.Event62EvidenceSizeBytes != 2111 || r.CommitPathQualificationAcceptanceNeeded || r.ExactEvent62SealNeeded {
		t.Fatalf("DEV4 source seal not bound to exact Event 62 evidence: %+v", r)
	}
	if r.HumanAuthorizationArtifactAccepted || r.ProductionCommitCommandAvailable || r.ProductionFormalProfileWriteAuthorized || r.ProductionModActivationAuthorized || r.LootCandidateSortAuthorized || r.LoadOrderApplyAuthorized || r.CloudCallsAuthorized || r.ProtectedEnvironmentWriteAttempted || r.FormalProfileWriteAttempted || r.ModActivationAttempted {
		t.Fatalf("DEV4 sealed-source recognition crossed authorization/write boundary: %+v", r)
	}
	if r.NextGate != "REQUIRE_SEPARATE_HUMAN_AUTHORIZATION_ARTIFACT_BEFORE_ANY_PRODUCTION_WRITE" {
		t.Fatalf("unexpected DEV4 next gate: %s", r.NextGate)
	}
	assertProtectedUnchanged(t, before)
}

func TestV450RC12DEV4RecognitionRejectsDifferentProvidedEvidence(t *testing.T) {
	root := v450RC12ProjectRoot(t)
	otherEvidence := writeV450RC12Event62Evidence(t)
	if err := cmdV450ProductionFormalProfileWriteAuthorizationGatePreflight([]string{"--package-root", root, "--recognize-source-seal", "--event62-evidence", otherEvidence}); err == nil {
		t.Fatal("DEV4 source-seal recognition must reject valid-but-different Event 62 evidence")
	}
}
