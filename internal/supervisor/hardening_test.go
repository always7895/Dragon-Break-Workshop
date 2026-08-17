package supervisor

import (
	"encoding/json"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
	"time"

	"skyrimmodops/supervisor/internal/hashx"
)

func hardenedTestPolicy() Policy {
	return Policy{
		SchemaVersion: PolicySchema, Version: "test", DefaultMode: "NON_INTERFERING_VALIDATION",
		PipelineNotAutorun: true, LiveWriteProhibited: true, NoAIModeRequired: true,
		CloudExplicitInvocationAllowed: true, LocalAutomaticInvocation: true,
		AllowedCloudProviders:  []string{"openai-codex-cli", "anthropic-claude-code", "google-gemini-cli", "github-copilot-cli"},
		AllowedStepAccessModes: []string{AccessPackageReadOnly, AccessSandboxed, AccessReceiptOnly},
		AllowedArbitrationMode: "EXCEPTION_ONLY_MULTI_PROVIDER", MaxSteps: 32, MaxAgents: 16,
		MaxTimeoutSeconds: 60, MaxCapturedOutputBytesPerStep: 1 << 20, MaxAgentResponseBytes: 1 << 20,
		MaxProtectedFiles: 1000, MaxProtectedBytes: 16 << 20, MaxReceiptBytes: 1 << 20,
		ReceiptOnlyRequiresSHA256: true, AutoProtectPackageRoot: true, SnapshotStableReadRetries: 3,
		RequireObservedModelAttestation: true,
	}
}

func TestResolvePlanAutoProtectsPackageRoot(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("fixture uses POSIX shell")
	}
	root := t.TempDir()
	pkg := filepath.Join(root, "pkg")
	mustMkdir(t, pkg)
	protected := filepath.Join(root, "outside.txt")
	mustWrite(t, protected, []byte("stable"), 0o600)
	exe := writeScript(t, pkg, "ok.sh", "#!/bin/sh\nexit 0\n")
	plan := basePlan(exe, exe, protected)
	planPath := filepath.Join(pkg, "plan.json")
	mustJSON(t, planPath, plan)
	policy := hardenedTestPolicy()
	policy.Version = buildVersionForTest()
	resolved, err := ResolvePlan(planPath, pkg, filepath.Join(root, "sandbox"), plan, policy)
	if err != nil {
		t.Fatal(err)
	}
	var found bool
	for _, target := range resolved.Resolved.Protected {
		if target.ID == "__package_root__" && target.Implicit && target.Kind == "TREE" && samePath(target.ResolvedPath, pkg) {
			found = true
		}
	}
	if !found {
		t.Fatalf("implicit package protection missing: %+v", resolved.Resolved.Protected)
	}
}

func TestReceiptOnlyRequiresExactPinnedHashAtRuntime(t *testing.T) {
	root := t.TempDir()
	path := filepath.Join(root, "receipt.txt")
	if err := os.WriteFile(path, []byte("PASS\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	step := ResolvedStep{Step: Step{
		ID: "receipt", AccessMode: AccessReceiptOnly, ReceiptContract: ReceiptContractOpaquePinned,
		ExpectedReceiptSHA256: hashx.Bytes([]byte("different")), MaxReceiptBytes: 1024,
	}, ResolvedReceiptPath: path}
	result := RunStep(step, "automated-test", root, 1024)
	if result.Passed || !result.HardFailure || !strings.Contains(strings.Join(result.Problems, ";"), "SHA-256 mismatch") {
		t.Fatalf("unpinned receipt was accepted: %+v", result)
	}
}

func TestStructuredStepReceiptPassesAndFailDispositionBlocks(t *testing.T) {
	for _, tc := range []struct {
		name        string
		disposition string
		wantPass    bool
	}{
		{name: "pass", disposition: CouncilPass, wantPass: true},
		{name: "fail", disposition: CouncilFail, wantPass: false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			root := t.TempDir()
			receipt := StepReceipt{
				SchemaVersion: StepReceiptSchema, StepID: "receipt", Disposition: tc.disposition,
				Summary: "bounded receipt", EvidenceRefs: []string{"evidence/result.json"}, ReadOnly: true,
				FormalWriteAttempted: false, GeneratedAt: time.Now().UTC(),
			}
			data, err := json.Marshal(receipt)
			if err != nil {
				t.Fatal(err)
			}
			path := filepath.Join(root, "receipt.json")
			if err := os.WriteFile(path, data, 0o600); err != nil {
				t.Fatal(err)
			}
			step := ResolvedStep{Step: Step{
				ID: "receipt", AccessMode: AccessReceiptOnly, ReceiptContract: ReceiptContractStepV1,
				ExpectedReceiptSHA256: hashx.Bytes(data), MaxReceiptBytes: 4096,
			}, ResolvedReceiptPath: path}
			result := RunStep(step, "automated-test", root, 4096)
			if result.Passed != tc.wantPass || result.ReceiptDisposition != tc.disposition {
				t.Fatalf("unexpected structured receipt result: %+v", result)
			}
			if !tc.wantPass && !result.HardFailure {
				t.Fatal("non-PASS structured receipt must block the deterministic step")
			}
		})
	}
}

func TestObservedIdentityCollapsesAliasesToOneVote(t *testing.T) {
	result := AgentCouncilResult{
		DeterministicCorePresent: true, DeterministicDisposition: CouncilPass,
		ObservedModelAttestationRequired: true,
		Agents: []AgentResult{
			localAttestedVote("a", "alias-a", "model-path:/models/shared.gguf"),
			localAttestedVote("b", "alias-b", "model-path:/models/shared.gguf"),
			localAttestedVote("c", "alias-c", "model-path:/models/shared.gguf"),
		},
	}
	spec := AgentCouncilSpec{Mode: "LOCAL_ONLY", QuorumPolicy: "DIVERSITY_AWARE_MAJORITY", RequireAdvisoryQuorum: true, MinimumAdvisoryReceipts: 3, MinimumAdvisoryAgreement: 2}
	finishCouncil(&result, spec)
	if result.IndependentModelIdentities != 1 || result.AgreementReached || result.Disposition != CouncilDefer {
		t.Fatalf("aliases to one served model were counted as diverse: %+v", result)
	}
}

func localAttestedVote(id, requested, observed string) AgentResult {
	receipt := AgentReceipt{Disposition: CouncilPass}
	return AgentResult{
		ID: id, ProviderID: "local-llama-cpp", ModelID: requested, ModelIdentity: requested,
		ObservedModelIdentity: observed, ModelAttestationQualified: true,
		ProviderClass: "LOCAL", Transport: "LOCAL_OPENAI_COMPAT", Receipt: &receipt,
	}
}

// Avoid making hardening tests depend on generated package metadata.
func buildVersionForTest() string { return "test" }
