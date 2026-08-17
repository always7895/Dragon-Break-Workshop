package supervisor

import (
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
	"time"

	"skyrimmodops/supervisor/internal/atomicx"
	"skyrimmodops/supervisor/internal/buildinfo"
	"skyrimmodops/supervisor/internal/hashx"
)

func TestPipelinePassAndNoAIInterference(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("test fixture uses POSIX shell")
	}
	root := t.TempDir()
	packageRoot := filepath.Join(root, "package")
	mustMkdir(t, packageRoot)
	protected := filepath.Join(packageRoot, "protected.txt")
	mustWrite(t, protected, []byte("stable\n"), 0o600)
	executor := writeScript(t, packageRoot, "executor.sh", "#!/bin/sh\necho EXECUTOR_OK\n")
	testExe := writeScript(t, packageRoot, "test.sh", "#!/bin/sh\necho TEST_OK\n")
	policyPath := writePolicy(t, packageRoot)
	planPath := filepath.Join(packageRoot, "plan.json")
	plan := basePlan(executor, testExe, protected)
	mustJSON(t, planPath, plan)
	out := filepath.Join(root, "artifact")
	result, err := RunPipeline(planPath, packageRoot, policyPath, out)
	if err != nil {
		t.Fatal(err)
	}
	if result.ExitCode != 0 || !result.Report.Decision.Passed || result.Report.CurrentWorkInterference {
		t.Fatalf("unexpected result: %+v", result.Report.Decision)
	}
	if !result.Report.Council.NoAIFallbackUsed || result.Report.Council.CloudUsed || result.Report.Decision.DecisionClass != "DETERMINISTIC_NO_AI_PASS" {
		t.Fatalf("no-AI mode was not preserved: %+v", result.Report.Council)
	}
	data, _ := os.ReadFile(protected)
	if string(data) != "stable\n" {
		t.Fatal("protected file changed")
	}
}

func TestLocalOpenAICompatibleCouncilPassesSequentially(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("test fixture uses POSIX shell")
	}
	root := t.TempDir()
	packageRoot := filepath.Join(root, "package")
	mustMkdir(t, packageRoot)
	protected := filepath.Join(packageRoot, "protected.txt")
	mustWrite(t, protected, []byte("stable\n"), 0o600)
	executor := writeScript(t, packageRoot, "executor.sh", "#!/bin/sh\necho EXECUTOR_OK\n")
	testExe := writeScript(t, packageRoot, "test.sh", "#!/bin/sh\necho TEST_OK\n")
	var requests int
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/models":
			_ = json.NewEncoder(w).Encode(map[string]any{"data": []any{map[string]any{"id": "ornith-35b", "path": "/models/ornith-35b.gguf", "status": map[string]any{"value": "loaded"}}}})
			return
		case "/v1/models":
			_ = json.NewEncoder(w).Encode(map[string]any{"data": []any{map[string]any{"id": "ornith-35b", "model": "ornith-35b", "path": "/models/ornith-35b.gguf", "status": "loaded", "in_cache": true}}})
			return
		case "/props":
			_ = json.NewEncoder(w).Encode(map[string]any{"model_path": "/models/ornith-35b.gguf", "build_info": "test"})
			return
		}
		requests++
		var req map[string]any
		_ = json.NewDecoder(r.Body).Decode(&req)
		model, _ := req["model"].(string)
		format, _ := req["response_format"].(map[string]any)
		jsonSchema, _ := format["json_schema"].(map[string]any)
		schema, _ := jsonSchema["schema"].(map[string]any)
		props, _ := schema["properties"].(map[string]any)
		constValue := func(name string) string {
			prop, _ := props[name].(map[string]any)
			value, _ := prop["const"].(string)
			return value
		}
		receipt := AgentReceipt{
			SchemaVersion: AgentReceiptSchema, JobID: constValue("job_id"), AgentID: "ornith-reviewer", ProviderID: "local-llama-cpp", ModelID: model,
			Role: "EXECUTION_REVIEWER", ContextSHA256: constValue("context_sha256"), PromptSHA256: constValue("prompt_sha256"), RequestID: constValue("request_id"),
			Disposition: CouncilPass, Summary: "local read-only review passed", Findings: []ReviewFinding{},
			EvidenceRefs: []string{"executor-result.json", "automated-test-results.json"}, ReadOnly: true,
			GeneratedAt: time.Unix(0, 0).UTC(),
		}
		content, _ := json.Marshal(receipt)
		_ = json.NewEncoder(w).Encode(map[string]any{"model": model, "choices": []any{map[string]any{"message": map[string]any{"content": string(content)}}}})
	}))
	defer server.Close()
	policyPath := writePolicy(t, packageRoot)
	plan := basePlan(executor, testExe, protected)
	plan.AgentCouncil = AgentCouncilSpec{
		Mode: "LOCAL_FIRST", DeterministicCoreRequired: true, NoAIFallback: "BUILTIN_DETERMINISTIC",
		LocalAutomaticInvocation: true, CloudAutomaticInvocation: false, MaxParallel: 1, MinimumReceipts: 2, MinimumAgreement: 2,
		Agents: []AgentSpec{{
			ID: "ornith-reviewer", Role: "EXECUTION_REVIEWER", ProviderID: "local-llama-cpp", ModelID: "ornith-35b",
			ProviderClass: "LOCAL", Transport: "LOCAL_OPENAI_COMPAT", Required: false, AutomaticInvocation: true,
			Endpoint: server.URL + "/v1/models", TimeoutSeconds: 10,
		}},
	}
	planPath := filepath.Join(packageRoot, "plan.json")
	mustJSON(t, planPath, plan)
	result, err := RunPipeline(planPath, packageRoot, policyPath, filepath.Join(root, "artifact"))
	if err != nil {
		t.Fatal(err)
	}
	if requests != 1 || result.ExitCode != 0 || result.Report.Council.ReceiptsAvailable != 2 || result.Report.Council.Disposition != CouncilPass || result.Report.Decision.DecisionClass != "LOCAL_MULTI_AGENT_PASS" {
		t.Fatalf("unexpected local council result: requests=%d council=%+v decision=%+v", requests, result.Report.Council, result.Report.Decision)
	}
}

func TestProtectedDriftIsHardFailAndNonArbitrable(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("test fixture uses POSIX shell")
	}
	root := t.TempDir()
	packageRoot := filepath.Join(root, "package")
	mustMkdir(t, packageRoot)
	protected := filepath.Join(packageRoot, "protected.txt")
	mustWrite(t, protected, []byte("stable\n"), 0o600)
	executor := writeScript(t, packageRoot, "executor.sh", "#!/bin/sh\nprintf changed > \"$1\"\necho EXECUTOR_OK\n")
	testExe := writeScript(t, packageRoot, "test.sh", "#!/bin/sh\necho TEST_OK\n")
	policyPath := writePolicy(t, packageRoot)
	plan := basePlan(executor, testExe, protected)
	plan.Executor.Arguments = []string{protected}
	planPath := filepath.Join(packageRoot, "plan.json")
	mustJSON(t, planPath, plan)
	result, err := RunPipeline(planPath, packageRoot, policyPath, filepath.Join(root, "artifact"))
	if err != nil {
		t.Fatal(err)
	}
	if result.ExitCode != 1 || !result.Report.Decision.HardFailure || result.Report.Decision.ExceptionArbitrationRequired {
		t.Fatalf("hard drift must not be arbitrable: %+v", result.Report.Decision)
	}
}

func TestExternalReviewerInconclusiveCreatesProviderNeutralRequest(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("test fixture uses POSIX shell")
	}
	root := t.TempDir()
	packageRoot := filepath.Join(root, "package")
	mustMkdir(t, packageRoot)
	protected := filepath.Join(packageRoot, "protected.txt")
	mustWrite(t, protected, []byte("stable\n"), 0o600)
	executor := writeScript(t, packageRoot, "executor.sh", "#!/bin/sh\necho EXECUTOR_OK\n")
	testExe := writeScript(t, packageRoot, "test.sh", "#!/bin/sh\necho TEST_OK\n")
	reviewer := writeScript(t, packageRoot, "reviewer.sh", "#!/bin/sh\necho '{\"schema_version\":\"modops.readonly-reviewer-receipt.v1\",\"disposition\":\"DEFER_CONTEXT_REQUIRED\",\"summary\":\"ambiguous\",\"findings\":[],\"evidence_refs\":[\"executor-result.json\"],\"requires_exception_arbitration\":true}'\n")
	policyPath := writePolicy(t, packageRoot)
	plan := basePlan(executor, testExe, protected)
	plan.Reviewer.Mode = "EXTERNAL_READ_ONLY_JSON"
	plan.Reviewer.Step = &Step{ID: "reviewer", AccessMode: AccessPackageReadOnly, Executable: reviewer, ExpectedExecutableSHA: mustHash(t, reviewer), WorkingDirectory: packageRoot, TimeoutSeconds: 10, ExpectedExitCodes: []int{0}}
	planPath := filepath.Join(packageRoot, "plan.json")
	mustJSON(t, planPath, plan)
	result, err := RunPipeline(planPath, packageRoot, policyPath, filepath.Join(root, "artifact"))
	if err != nil {
		t.Fatal(err)
	}
	if result.ExitCode != 10 || !result.Report.Decision.ExceptionArbitrationRequired || result.Report.Decision.HardFailure {
		t.Fatalf("expected soft arbitration: %+v", result.Report.Decision)
	}
	if _, err := os.Stat(filepath.Join(result.Published.Directory, "exception-arbitration-request.json")); err != nil {
		t.Fatal(err)
	}

	receiptPath := filepath.Join(root, "receipt.json")
	receipt := ArbitrationReceipt{
		SchemaVersion: ArbitrationReceiptSchema, JobID: plan.JobID,
		PipelineZIPSHA256: result.Published.Audit.SHA256, Decision: DecisionPass,
		Summary: "Claude Code resolved the soft ambiguity", EvidenceRefs: []string{"executor-result.json"},
		Model: "claude-opus", Provider: "anthropic-claude-code", GeneratedAt: result.Report.GeneratedAt,
	}
	mustJSON(t, receiptPath, receipt)
	published, final, err := FinalizeWithArbitration(result.Published.Directory, receiptPath, filepath.Join(root, "final"))
	if err != nil {
		t.Fatal(err)
	}
	if !final.Passed || published.Audit.SHA256 == "" || !strings.Contains(final.DecisionClass, "ANTHROPIC") {
		t.Fatal("provider-neutral soft arbitration did not finalize")
	}
}

func TestResolvePlanRejectsBackgroundCloudInvocation(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("fixture uses POSIX shell")
	}
	root := t.TempDir()
	packageRoot := filepath.Join(root, "package")
	mustMkdir(t, packageRoot)
	protected := filepath.Join(packageRoot, "protected.txt")
	mustWrite(t, protected, []byte("stable"), 0o600)
	executor := writeScript(t, packageRoot, "executor.sh", "#!/bin/sh\nexit 0\n")
	plan := basePlan(executor, executor, protected)
	plan.AgentCouncil.Mode = "LOCAL_FIRST"
	plan.AgentCouncil.CloudAutomaticInvocation = true
	planPath := filepath.Join(packageRoot, "plan.json")
	mustJSON(t, planPath, plan)
	policyPath := writePolicy(t, packageRoot)
	policy, err := LoadPolicy(policyPath)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := ResolvePlan(planPath, packageRoot, filepath.Join(root, "sandbox"), plan, policy); err == nil || !strings.Contains(err.Error(), "HYBRID_EXPLICIT") {
		t.Fatalf("non-explicit cloud invocation was not rejected: %v", err)
	}
}

func TestLegacyV1PlanNormalizesToNoAIMode(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("fixture uses POSIX shell")
	}
	root := t.TempDir()
	packageRoot := filepath.Join(root, "package")
	mustMkdir(t, packageRoot)
	protected := filepath.Join(packageRoot, "protected.txt")
	mustWrite(t, protected, []byte("stable"), 0o600)
	executor := writeScript(t, packageRoot, "executor.sh", "#!/bin/sh\nexit 0\n")
	plan := basePlan(executor, executor, protected)
	plan.SchemaVersion = PlanSchemaV1
	plan.LegacyArbitration = ArbitrationPolicy{Mode: "CODEX_EXCEPTION_ONLY", AutomaticInvocation: false, HardFailuresOverridable: false, Triggers: []string{"REVIEW_INCONCLUSIVE", "POLICY_CONFLICT", "REPEATED_FAILURE"}}
	plan.Arbitration = ArbitrationPolicy{}
	plan.AgentCouncil = AgentCouncilSpec{}
	planPath := filepath.Join(packageRoot, "plan.json")
	mustJSON(t, planPath, plan)
	policy, err := LoadPolicy(writePolicy(t, packageRoot))
	if err != nil {
		t.Fatal(err)
	}
	resolved, err := ResolvePlan(planPath, packageRoot, filepath.Join(root, "sandbox"), plan, policy)
	if err != nil {
		t.Fatal(err)
	}
	if resolved.Plan.SchemaVersion != PlanSchema || resolved.Plan.AgentCouncil.Mode != "DETERMINISTIC_ONLY" || resolved.Plan.Arbitration.Mode != "EXCEPTION_ONLY_MULTI_PROVIDER" {
		t.Fatalf("legacy normalization failed: %+v", resolved.Plan)
	}
}

func basePlan(executor, testExe, protected string) Plan {
	return Plan{
		SchemaVersion: PlanSchema, JobID: "SELFTEST-PIPELINE-001", Mode: "NON_INTERFERING_VALIDATION",
		Protected:    []ProtectedTarget{{ID: "protected", Path: protected, Kind: "FILE", Required: true}},
		Executor:     Step{ID: "executor", AccessMode: AccessPackageReadOnly, Executable: executor, ExpectedExecutableSHA: fileHash(executor), WorkingDirectory: filepath.Dir(executor), TimeoutSeconds: 10, ExpectedExitCodes: []int{0}, RequiredMarkers: []string{"EXECUTOR_OK"}},
		Tests:        []Step{{ID: "test", AccessMode: AccessPackageReadOnly, Executable: testExe, ExpectedExecutableSHA: fileHash(testExe), WorkingDirectory: filepath.Dir(testExe), TimeoutSeconds: 10, ExpectedExitCodes: []int{0}, RequiredMarkers: []string{"TEST_OK"}}},
		Reviewer:     ReviewerSpec{Mode: "BUILTIN_DETERMINISTIC", MaxFindings: 50},
		AgentCouncil: AgentCouncilSpec{Mode: "DETERMINISTIC_ONLY", DeterministicCoreRequired: true, NoAIFallback: "BUILTIN_DETERMINISTIC", MaxParallel: 1, MinimumReceipts: 1, MinimumAgreement: 1},
		Arbitration:  ArbitrationPolicy{Mode: "EXCEPTION_ONLY_MULTI_PROVIDER", AutomaticInvocation: false, HardFailuresOverridable: false, Triggers: []string{"REVIEW_INCONCLUSIVE", "POLICY_CONFLICT", "REPEATED_FAILURE"}, AllowedProviders: []string{"openai-codex-cli", "anthropic-claude-code", "google-gemini-cli", "github-copilot-cli"}},
	}
}

func writePolicy(t *testing.T, root string) string {
	t.Helper()
	path := filepath.Join(root, "policy.json")
	policy := Policy{
		SchemaVersion: PolicySchema, Version: buildinfo.Version, DefaultMode: "NON_INTERFERING_VALIDATION",
		PipelineNotAutorun: true, LiveWriteProhibited: true, CodexAutomaticInvocation: false, CloudAutomaticInvocation: false,
		CloudExplicitInvocationAllowed: true, LocalAutomaticInvocation: false, LocalExplicitInvocationAllowed: true, NoAIModeRequired: true, MaxAgents: 16, MaxAgentResponseBytes: 4 * 1024 * 1024,
		AllowedCloudProviders:  []string{"openai-codex-cli", "anthropic-claude-code", "google-gemini-cli", "github-copilot-cli", "opencode-cli"},
		AllowedStepAccessModes: []string{AccessPackageReadOnly, AccessSandboxed, AccessReceiptOnly},
		AllowedArbitrationMode: "EXCEPTION_ONLY_MULTI_PROVIDER", MaxSteps: 32, MaxTimeoutSeconds: 60,
		MaxCapturedOutputBytesPerStep: 1024 * 1024, MaxProtectedFiles: 1000, MaxProtectedBytes: 16 * 1024 * 1024,
		MaxReceiptBytes: 1024 * 1024, ReceiptOnlyRequiresSHA256: true, AutoProtectPackageRoot: true,
		SnapshotStableReadRetries: 3, RequireObservedModelAttestation: true,
		ForbiddenWorkingRootFragments: []string{"MO2/profiles", "Skyrim Special Edition", "state/current.json", "overwrite"},
	}
	mustJSON(t, path, policy)
	return path
}

func writeScript(t *testing.T, root, name, content string) string {
	t.Helper()
	path := filepath.Join(root, name)
	mustWrite(t, path, []byte(content), 0o700)
	return path
}

func mustWrite(t *testing.T, path string, data []byte, mode os.FileMode) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, data, mode); err != nil {
		t.Fatal(err)
	}
}

func mustMkdir(t *testing.T, path string) {
	t.Helper()
	if err := os.MkdirAll(path, 0o700); err != nil {
		t.Fatal(err)
	}
}

func mustJSON(t *testing.T, path string, value any) {
	t.Helper()
	data, err := json.MarshalIndent(value, "", "  ")
	if err != nil {
		t.Fatal(err)
	}
	data = append(data, '\n')
	if err := atomicx.WriteFile(path, data, 0o600); err != nil {
		t.Fatal(err)
	}
}

func mustHash(t *testing.T, path string) string {
	t.Helper()
	h, err := hashx.File(path)
	if err != nil {
		t.Fatal(err)
	}
	return h
}

func fileHash(path string) string {
	h, _ := hashx.File(path)
	return h
}

var _ = fmt.Sprintf

func TestRunPipelineRejectsArtifactOutputInsidePackageRoot(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("fixture uses POSIX shell")
	}
	root := t.TempDir()
	packageRoot := filepath.Join(root, "package")
	mustMkdir(t, packageRoot)
	protected := filepath.Join(packageRoot, "protected.txt")
	mustWrite(t, protected, []byte("stable\n"), 0o600)
	executor := writeScript(t, packageRoot, "executor.sh", "#!/bin/sh\necho EXECUTOR_OK\n")
	testExe := writeScript(t, packageRoot, "test.sh", "#!/bin/sh\necho TEST_OK\n")
	policyPath := writePolicy(t, packageRoot)
	planPath := filepath.Join(packageRoot, "plan.json")
	mustJSON(t, planPath, basePlan(executor, testExe, protected))
	out := filepath.Join(packageRoot, "artifact")
	if _, err := RunPipeline(planPath, packageRoot, policyPath, out); err == nil || !strings.Contains(err.Error(), "outside the immutable package root") {
		t.Fatalf("package-overlapping artifact output was not rejected: %v", err)
	}
	if _, err := os.Stat(out); !os.IsNotExist(err) {
		t.Fatalf("rejected artifact output was created: %v", err)
	}
}

func TestRunPipelineRejectsArtifactOutputInsideDeclaredProtectedTree(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("fixture uses POSIX shell")
	}
	root := t.TempDir()
	packageRoot := filepath.Join(root, "package")
	protectedRoot := filepath.Join(root, "formal-state")
	mustMkdir(t, packageRoot)
	mustMkdir(t, protectedRoot)
	mustWrite(t, filepath.Join(protectedRoot, "state.txt"), []byte("stable\n"), 0o600)
	executor := writeScript(t, packageRoot, "executor.sh", "#!/bin/sh\necho EXECUTOR_OK\n")
	testExe := writeScript(t, packageRoot, "test.sh", "#!/bin/sh\necho TEST_OK\n")
	policyPath := writePolicy(t, packageRoot)
	plan := basePlan(executor, testExe, filepath.Join(protectedRoot, "state.txt"))
	plan.Protected = []ProtectedTarget{{ID: "formal-tree", Path: protectedRoot, Kind: "TREE", Required: true}}
	planPath := filepath.Join(packageRoot, "plan.json")
	mustJSON(t, planPath, plan)
	out := filepath.Join(protectedRoot, "artifact")
	if _, err := RunPipeline(planPath, packageRoot, policyPath, out); err == nil || !strings.Contains(err.Error(), "overlaps protected target formal-tree") {
		t.Fatalf("protected-tree artifact output was not rejected: %v", err)
	}
}
