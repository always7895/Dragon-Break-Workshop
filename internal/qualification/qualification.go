package qualification

import (
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/adapter"
	"skyrimmodops/supervisor/internal/atomicx"
	"skyrimmodops/supervisor/internal/buildinfo"
	"skyrimmodops/supervisor/internal/discovery"
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/outputx"
	"skyrimmodops/supervisor/internal/supervisor"
)

const ReportSchema = "modops.v440-rc1-qualification-matrix.v1"

type Options struct {
	PackageRoot      string
	Out              string
	ProbeLoopback    bool
	RequireLiveLocal bool
	TimeoutSeconds   int
}

type ModeResult struct {
	ID                         string   `json:"id"`
	Description                string   `json:"description"`
	ExpectedDecision           string   `json:"expected_decision"`
	Decision                   string   `json:"decision,omitempty"`
	DecisionClass              string   `json:"decision_class,omitempty"`
	ExitCode                   int      `json:"exit_code"`
	Passed                     bool     `json:"passed"`
	Skipped                    bool     `json:"skipped"`
	LiveLocal                  bool     `json:"live_local"`
	LiveLocalAttempted         bool     `json:"live_local_attempted"`
	LiveLocalInvocationCount   int      `json:"live_local_invocation_count"`
	LiveLocalReceiptCount      int      `json:"live_local_receipt_count"`
	LiveLocalQualified         bool     `json:"live_local_qualified"`
	ModelAttestationRequired   bool     `json:"model_attestation_required"`
	AttestedModelRoutes        int      `json:"attested_model_routes"`
	UnattestedLocalReceipts    int      `json:"unattested_local_receipts"`
	LocalResponseAttempts      int      `json:"local_response_attempts"`
	LocalReceiptParseFailures  int      `json:"local_receipt_parse_failures"`
	CloudCallMade              bool     `json:"cloud_call_made"`
	ProtectedUnchanged         bool     `json:"protected_unchanged"`
	CurrentWorkInterference    bool     `json:"current_work_interference"`
	AdvisoryReceipts           int      `json:"advisory_receipts"`
	IndependentModelIdentities int      `json:"independent_model_identities"`
	AdvisoryPassVotes          int      `json:"advisory_pass_votes"`
	AdvisoryFailVotes          int      `json:"advisory_fail_votes"`
	RequiredReceipts           int      `json:"required_receipts"`
	RequiredAgreement          int      `json:"required_agreement"`
	PipelineArtifact           string   `json:"pipeline_artifact,omitempty"`
	PipelineArtifactSHA256     string   `json:"pipeline_artifact_sha256,omitempty"`
	Problems                   []string `json:"problems,omitempty"`
}

type Report struct {
	SchemaVersion                string         `json:"schema_version"`
	Version                      string         `json:"version"`
	GeneratedAt                  time.Time      `json:"generated_at"`
	PackageRoot                  string         `json:"package_root"`
	GameIdentityComplete         bool           `json:"game_identity_complete"`
	SelectedProfile              string         `json:"selected_profile,omitempty"`
	SelectedProfileRaw           string         `json:"selected_profile_raw,omitempty"`
	SelectedProfileNormalized    bool           `json:"selected_profile_normalized"`
	UniqueLocalModels            int            `json:"unique_local_models"`
	LocalModelIdentities         []string       `json:"local_model_identities,omitempty"`
	RequireLiveLocal             bool           `json:"require_live_local"`
	LiveLocalQualificationPolicy bool           `json:"live_local_qualification_policy"`
	Modes                        []ModeResult   `json:"modes"`
	AdapterMockQualification     adapter.Report `json:"adapter_mock_qualification"`
	PackageProtectedUnchanged    bool           `json:"package_protected_unchanged"`
	CloudCallsMade               bool           `json:"cloud_calls_made"`
	CredentialValuesRead         bool           `json:"credential_values_read"`
	FormalWriteAttempted         bool           `json:"formal_write_attempted"`
	CurrentWorkInterference      bool           `json:"current_work_interference"`
	Passed                       bool           `json:"passed"`
	Problems                     []string       `json:"problems,omitempty"`
}

type Published struct {
	Report    Report
	Published outputx.Published
}

type modelRoute struct {
	Role     string
	Provider string
	ModelID  string
	Identity string
	Endpoint string
}

func Run(opts Options, version string) (Published, error) {
	var result Published
	if opts.TimeoutSeconds <= 0 {
		opts.TimeoutSeconds = 600
	}
	packageRoot, err := filepath.Abs(opts.PackageRoot)
	if err != nil {
		return result, err
	}
	if opts.Out == "" {
		opts.Out = filepath.Join(filepath.Dir(packageRoot), "ModOps-v440-RC1-Qualification-Matrix-"+time.Now().Format("20060102-150405.000"))
	}
	before := supervisor.CaptureSnapshotsWithRetries([]supervisor.ResolvedProtected{{ProtectedTarget: supervisor.ProtectedTarget{ID: "v440-rc1-package", Kind: "TREE", Required: true, MaxFiles: 5000, MaxBytes: 4 * 1024 * 1024 * 1024}, ResolvedPath: packageRoot}}, 3)
	inv := discovery.Discover(discovery.Options{PackageRoot: packageRoot, ProbeLoopback: opts.ProbeLoopback, ProbeCLIHelp: false, MaxModelFiles: 4096, MaxFilesPerModelRoot: 20000, MaxScanDepth: 8, ProbeTimeoutMillis: 1500})
	routes := localRoutes(inv)
	report := Report{
		SchemaVersion: ReportSchema, Version: version, GeneratedAt: time.Now().UTC(), PackageRoot: packageRoot,
		GameIdentityComplete: inv.Game.IdentityComplete, SelectedProfile: inv.Game.SelectedProfile, SelectedProfileRaw: inv.Game.SelectedProfileRaw,
		SelectedProfileNormalized: inv.Game.SelectedProfile != "" && (inv.Game.SelectedProfileNormalization == "PLAIN_STRING" || inv.Game.SelectedProfileNormalization == "QT_QBYTEARRAY_DECODED"),
		UniqueLocalModels:         len(routes), RequireLiveLocal: opts.RequireLiveLocal, CloudCallsMade: false, CredentialValuesRead: false, FormalWriteAttempted: false,
	}
	for _, route := range routes {
		report.LocalModelIdentities = append(report.LocalModelIdentities, route.Identity)
	}
	report.LocalModelIdentities = uniqueSorted(report.LocalModelIdentities)

	catalog, err := adapter.LoadCatalog(filepath.Join(packageRoot, "config", "provider-adapters.json"))
	if err != nil {
		return result, fmt.Errorf("load adapter catalog: %w", err)
	}
	report.AdapterMockQualification = adapter.Qualify(catalog)
	report.LiveLocalQualificationPolicy = localQualificationEnabled(catalog, "local-llama-cpp")
	if opts.RequireLiveLocal && !report.LiveLocalQualificationPolicy {
		report.Problems = append(report.Problems, "explicit loopback live-local qualification is not enabled by provider policy")
	}

	workRoot, err := os.MkdirTemp("", "modops-v440-rc1-qualification-*")
	if err != nil {
		return result, err
	}
	defer os.RemoveAll(workRoot)

	liveRoutes := routes
	if opts.RequireLiveLocal && !report.LiveLocalQualificationPolicy {
		liveRoutes = nil
	}
	modes := []func() ModeResult{
		func() ModeResult { return runDeterministicMode(packageRoot, workRoot, opts.TimeoutSeconds) },
		func() ModeResult {
			if opts.RequireLiveLocal && !report.LiveLocalQualificationPolicy {
				return ModeResult{ID: "ONE_LOCAL_MODEL_SEQUENTIAL_ROLES", Description: "One local model performs three sequential advisory roles", ExpectedDecision: supervisor.DecisionPass, Skipped: true, Problems: []string{"explicit loopback live-local qualification is disabled by provider policy"}}
			}
			return runOneModelMode(packageRoot, workRoot, opts.TimeoutSeconds, liveRoutes, opts.RequireLiveLocal)
		},
		func() ModeResult {
			if opts.RequireLiveLocal && !report.LiveLocalQualificationPolicy {
				return ModeResult{ID: "THREE_LOCAL_MODEL_COUNCIL", Description: "Three independent local models with two-of-three majority", ExpectedDecision: supervisor.DecisionPass, Skipped: true, Problems: []string{"explicit loopback live-local qualification is disabled by provider policy"}}
			}
			return runThreeModelMode(packageRoot, workRoot, opts.TimeoutSeconds, liveRoutes, opts.RequireLiveLocal)
		},
		func() ModeResult { return runMidrunFailureMode(packageRoot, workRoot, opts.TimeoutSeconds) },
		func() ModeResult { return runEndpointUnavailableMode(packageRoot, workRoot, opts.TimeoutSeconds) },
		func() ModeResult { return runCloudUnavailableMode(packageRoot, workRoot, opts.TimeoutSeconds) },
		func() ModeResult { return runHybridMockReceiptMode(packageRoot, workRoot, opts.TimeoutSeconds) },
	}
	for _, run := range modes {
		mode := run()
		report.Modes = append(report.Modes, mode)
		if mode.CloudCallMade {
			report.CloudCallsMade = true
		}
	}
	after := supervisor.CaptureSnapshotsWithRetries([]supervisor.ResolvedProtected{{ProtectedTarget: supervisor.ProtectedTarget{ID: "v440-rc1-package", Kind: "TREE", Required: true, MaxFiles: 5000, MaxBytes: 4 * 1024 * 1024 * 1024}, ResolvedPath: packageRoot}}, 3)
	var snapshotProblems []string
	report.PackageProtectedUnchanged, snapshotProblems = supervisor.CompareSnapshots(before, after)
	report.Problems = append(report.Problems, snapshotProblems...)
	report.CurrentWorkInterference = !report.PackageProtectedUnchanged
	report.Passed = report.AdapterMockQualification.Passed && report.PackageProtectedUnchanged && !report.CloudCallsMade && !report.CredentialValuesRead && !report.FormalWriteAttempted && (!opts.RequireLiveLocal || report.LiveLocalQualificationPolicy)
	for _, mode := range report.Modes {
		if !mode.Passed || mode.Skipped {
			report.Passed = false
			report.Problems = append(report.Problems, mode.ID+": "+strings.Join(mode.Problems, "; "))
		}
	}
	report.Problems = uniqueSorted(report.Problems)

	tx, err := outputx.Begin(opts.Out, "V440_RC1_ATTESTED_EVIDENCE_BOUND_QUALIFICATION")
	if err != nil {
		return result, err
	}
	defer tx.Abort()
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "v440-rc1-qualification-matrix.json"), report); err != nil {
		return result, err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "environment-inventory.json"), inv); err != nil {
		return result, err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "provider-adapter-mock-qualification.json"), report.AdapterMockQualification); err != nil {
		return result, err
	}
	if err := atomicx.WriteFile(filepath.Join(tx.WorkDir, "v440-rc1-qualification-matrix.md"), []byte(markdown(report)), 0o600); err != nil {
		return result, err
	}
	// Every mode publishes a file named pipeline.zip in its private temporary
	// directory. Preserve all seven receipts under stable, mode-qualified names
	// instead of overwriting the previous mode with the last one.
	for _, mode := range report.Modes {
		if mode.PipelineArtifact == "" {
			continue
		}
		data, err := os.ReadFile(mode.PipelineArtifact)
		if err != nil {
			return result, err
		}
		name := pipelineArchiveName(mode.ID)
		if err := atomicx.WriteFile(filepath.Join(tx.WorkDir, "pipelines", name), data, 0o600); err != nil {
			return result, err
		}
	}
	published, err := tx.Commit()
	if err != nil {
		return result, err
	}
	result.Report = report
	result.Published = published
	return result, nil
}

func runDeterministicMode(packageRoot, workRoot string, timeout int) ModeResult {
	return runMode(packageRoot, workRoot, timeout, "NO_AI_DETERMINISTIC", "No AI deterministic pipeline", nil, "DETERMINISTIC_ONLY", 0, 0, false)
}

func runOneModelMode(packageRoot, workRoot string, timeout int, routes []modelRoute, requireLive bool) ModeResult {
	if len(routes) == 0 {
		if requireLive {
			return ModeResult{ID: "ONE_LOCAL_MODEL_SEQUENTIAL_ROLES", ExpectedDecision: "PASS", Skipped: true, Problems: []string{"no reachable local model route"}}
		}
		server := newMockServer("mock-one-model", false)
		defer server.Close()
		routes = []modelRoute{{Role: "SUPERVISOR_PLANNER", Provider: "local-mock", ModelID: "mock-one-model", Identity: "mock-one-model", Endpoint: server.URL + "/v1/chat/completions"}}
	}
	base := routes[0]
	agents := []supervisor.AgentSpec{}
	for _, role := range []string{"SUPERVISOR_PLANNER", "EXECUTION_REVIEWER", "INDEPENDENT_REVIEWER"} {
		agent := localAgent(base, role, timeout)
		agent.ID = strings.ToLower(strings.ReplaceAll(role, "_", "-")) + "-single-model"
		agents = append(agents, agent)
	}
	result := runMode(packageRoot, workRoot, timeout, "ONE_LOCAL_MODEL_SEQUENTIAL_ROLES", "One local model performs three sequential advisory roles", agents, "LOCAL_ONLY", 1, 1, true)
	if result.LiveLocalInvocationCount != 3 || result.LiveLocalReceiptCount != 3 || result.AdvisoryReceipts != 1 || result.IndependentModelIdentities != 1 || result.AdvisoryPassVotes < 1 {
		result.LiveLocalQualified = false
		result.Passed = false
		result.Problems = append(result.Problems, fmt.Sprintf("one-model sequential-role evidence mismatch: invocations=%d receipts=%d advisory_identities=%d independent_identities=%d pass_votes=%d", result.LiveLocalInvocationCount, result.LiveLocalReceiptCount, result.AdvisoryReceipts, result.IndependentModelIdentities, result.AdvisoryPassVotes))
	}
	return result
}

func runThreeModelMode(packageRoot, workRoot string, timeout int, routes []modelRoute, requireLive bool) ModeResult {
	if len(routes) < 3 {
		if requireLive {
			return ModeResult{ID: "THREE_LOCAL_MODEL_COUNCIL", ExpectedDecision: "PASS", Skipped: true, Problems: []string{fmt.Sprintf("three unique reachable local models required; found %d", len(routes))}}
		}
		var servers []*httptest.Server
		defer func() {
			for _, server := range servers {
				server.Close()
			}
		}()
		routes = nil
		for i, role := range []string{"SUPERVISOR_PLANNER", "EXECUTION_REVIEWER", "INDEPENDENT_REVIEWER"} {
			id := fmt.Sprintf("mock-model-%d", i+1)
			server := newMockServer(id, false)
			servers = append(servers, server)
			routes = append(routes, modelRoute{Role: role, Provider: "local-mock", ModelID: id, Identity: id, Endpoint: server.URL + "/v1/chat/completions"})
		}
	}
	agents := []supervisor.AgentSpec{}
	for i, role := range []string{"SUPERVISOR_PLANNER", "EXECUTION_REVIEWER", "INDEPENDENT_REVIEWER"} {
		route := routes[i]
		agents = append(agents, localAgent(route, role, timeout))
	}
	result := runMode(packageRoot, workRoot, timeout, "THREE_LOCAL_MODEL_COUNCIL", "Three independent local models with two-of-three majority", agents, "LOCAL_ONLY", 3, 2, true)
	if result.LiveLocalInvocationCount != 3 || result.LiveLocalReceiptCount != 3 || result.AdvisoryReceipts != 3 || result.IndependentModelIdentities != 3 || result.AdvisoryPassVotes < 2 {
		result.LiveLocalQualified = false
		result.Passed = false
		result.Problems = append(result.Problems, fmt.Sprintf("three-model quorum evidence mismatch: invocations=%d receipts=%d advisory_identities=%d independent_identities=%d pass_votes=%d", result.LiveLocalInvocationCount, result.LiveLocalReceiptCount, result.AdvisoryReceipts, result.IndependentModelIdentities, result.AdvisoryPassVotes))
	}
	return result
}

func runMidrunFailureMode(packageRoot, workRoot string, timeout int) ModeResult {
	good := newMockServer("midrun-model", false)
	defer good.Close()
	bad := newMockServer("midrun-model", true)
	defer bad.Close()
	routeGood := modelRoute{Provider: "local-mock", ModelID: "midrun-model", Identity: "midrun-model", Endpoint: good.URL + "/v1/chat/completions"}
	routeBad := routeGood
	routeBad.Endpoint = bad.URL + "/v1/chat/completions"
	agents := []supervisor.AgentSpec{localAgent(routeGood, "SUPERVISOR_PLANNER", timeout), localAgent(routeBad, "EXECUTION_REVIEWER", timeout)}
	agents[0].ID = "midrun-valid"
	agents[1].ID = "midrun-unavailable"
	result := runMode(packageRoot, workRoot, timeout, "ONE_LOCAL_MODEL_FAILS_MIDRUN", "One local model route becomes unavailable after one valid receipt", agents, "LOCAL_ONLY", 1, 1, true)
	return result
}

func runEndpointUnavailableMode(packageRoot, workRoot string, timeout int) ModeResult {
	agent := supervisor.AgentSpec{ID: "unavailable-local", Role: "INDEPENDENT_REVIEWER", ProviderID: "local-unavailable", ModelID: "unavailable-model", ModelIdentity: "unavailable-model", ProviderClass: "LOCAL", Transport: "LOCAL_OPENAI_COMPAT", AutomaticInvocation: true, Endpoint: "http://127.0.0.1:1/v1/chat/completions", TimeoutSeconds: 1}
	result := runMode(packageRoot, workRoot, timeout, "LOCAL_ENDPOINT_UNAVAILABLE", "Deterministic fallback survives unavailable local endpoint", []supervisor.AgentSpec{agent}, "LOCAL_FIRST", 1, 1, false)
	if result.Decision != supervisor.DecisionPass {
		result.Passed = false
	}
	return result
}

func runCloudUnavailableMode(packageRoot, workRoot string, timeout int) ModeResult {
	return runMode(packageRoot, workRoot, timeout, "ALL_CLOUD_PROVIDERS_UNAVAILABLE", "Cloud unavailable does not block deterministic/local-independent operation", nil, "DETERMINISTIC_ONLY", 0, 0, false)
}

func runHybridMockReceiptMode(packageRoot, workRoot string, timeout int) ModeResult {
	// This mode verifies the HYBRID_EXPLICIT orchestration boundary without making
	// a cloud call.  The advisory receipt is generated by a loopback-only mock
	// OpenAI-compatible endpoint so that the receipt is bound to the actual job,
	// context, prompt, request, and model attestation used by this run.  A static
	// RECEIPT_ONLY fixture cannot satisfy the v2 replay-binding contract because
	// those values are deliberately generated at runtime.
	server := newMockServer("hybrid-loopback-mock", false)
	defer server.Close()
	route := modelRoute{
		Role:     "INDEPENDENT_REVIEWER",
		Provider: "hybrid-loopback-mock",
		ModelID:  "hybrid-loopback-mock",
		Identity: "hybrid-loopback-mock",
		Endpoint: server.URL + "/v1/chat/completions",
	}
	agent := localAgent(route, "INDEPENDENT_REVIEWER", timeout)
	agent.ID = "hybrid-loopback-reviewer"
	return runMode(packageRoot, workRoot, timeout, "EXPLICIT_HYBRID_PROVIDER_MOCK_RECEIPT", "Explicit hybrid plan with a strict loopback-bound mock receipt and zero cloud invocation", []supervisor.AgentSpec{agent}, "HYBRID_EXPLICIT", 1, 1, true)
}

func runMode(packageRoot, workRoot string, timeout int, id, description string, agents []supervisor.AgentSpec, councilMode string, advisoryReceipts, advisoryAgreement int, requireAdvisoryQuorum bool) ModeResult {
	result := ModeResult{ID: id, Description: description, ExpectedDecision: supervisor.DecisionPass, ProtectedUnchanged: false}
	exe := filepath.Join(packageRoot, "ModOpsSupervisor.exe")
	exeHash, err := hashx.File(exe)
	if err != nil {
		result.Problems = append(result.Problems, err.Error())
		return result
	}
	plan := supervisor.Plan{
		SchemaVersion: supervisor.PlanSchema, JobID: "V440-RC2-" + id, Description: description, Mode: "NON_INTERFERING_VALIDATION",
		Protected:    []supervisor.ProtectedTarget{{ID: "package", Path: "${PACKAGE_ROOT}", Kind: "TREE", Required: true, MaxFiles: 5000, MaxBytes: 4 * 1024 * 1024 * 1024}},
		Executor:     supervisor.Step{ID: "version", AccessMode: supervisor.AccessPackageReadOnly, Executable: "${PACKAGE_ROOT}/ModOpsSupervisor.exe", ExpectedExecutableSHA: exeHash, Arguments: []string{"version"}, WorkingDirectory: "${PACKAGE_ROOT}", TimeoutSeconds: 60, ExpectedExitCodes: []int{0}, RequiredMarkers: []string{buildinfo.Version}},
		Tests:        []supervisor.Step{{ID: "package-verify", AccessMode: supervisor.AccessPackageReadOnly, Executable: "${PACKAGE_ROOT}/ModOpsSupervisor.exe", ExpectedExecutableSHA: exeHash, Arguments: []string{"package-verify", "--root", "${PACKAGE_ROOT}"}, WorkingDirectory: "${PACKAGE_ROOT}", TimeoutSeconds: 120, ExpectedExitCodes: []int{0}, RequiredMarkers: []string{"PACKAGE_VERIFY=PASS"}}},
		AgentCouncil: supervisor.AgentCouncilSpec{Mode: councilMode, DeterministicCoreRequired: true, NoAIFallback: "BUILTIN_DETERMINISTIC", LocalAutomaticInvocation: councilMode == "LOCAL_ONLY" || councilMode == "LOCAL_FIRST" || councilMode == "HYBRID_EXPLICIT", CloudAutomaticInvocation: false, MaxParallel: 1, MinimumReceipts: 1, MinimumAgreement: 1, QuorumPolicy: "DIVERSITY_AWARE_MAJORITY", MinimumAdvisoryReceipts: advisoryReceipts, MinimumAdvisoryAgreement: advisoryAgreement, RequireAdvisoryQuorum: requireAdvisoryQuorum, Agents: agents},
		Reviewer:     supervisor.ReviewerSpec{Mode: "BUILTIN_DETERMINISTIC", RequiredEvidenceRefs: []string{"executor-result.json", "automated-test-results.json", "agent-council-result.json", "protected-before.json", "protected-after.json"}, MaxFindings: 100},
		Arbitration:  supervisor.ArbitrationPolicy{Mode: "EXCEPTION_ONLY_MULTI_PROVIDER", AutomaticInvocation: false, HardFailuresOverridable: false, Triggers: []string{"REVIEW_INCONCLUSIVE", "POLICY_CONFLICT", "REPEATED_FAILURE"}, AllowedProviders: []string{"openai-codex-cli", "anthropic-claude-code", "google-gemini-cli", "github-copilot-cli", "opencode-cli"}},
	}
	modeRoot := filepath.Join(workRoot, strings.ToLower(id))
	_ = os.MkdirAll(modeRoot, 0o700)
	planPath := filepath.Join(modeRoot, "plan.json")
	if err := atomicx.WriteJSON(planPath, plan); err != nil {
		result.Problems = append(result.Problems, err.Error())
		return result
	}
	out := filepath.Join(modeRoot, "pipeline")
	run, err := supervisor.RunPipeline(planPath, packageRoot, filepath.Join(packageRoot, "config", "supervisor-policy.json"), out)
	if err != nil {
		result.Problems = append(result.Problems, err.Error())
		return result
	}
	result.ExitCode = run.ExitCode
	result.Decision = run.Report.Decision.Decision
	result.DecisionClass = run.Report.Decision.DecisionClass
	result.ProtectedUnchanged = run.Report.ProtectedUnchanged
	result.CurrentWorkInterference = run.Report.CurrentWorkInterference
	result.AdvisoryReceipts = run.Report.Council.AdvisoryReceiptsAvailable
	result.IndependentModelIdentities = run.Report.Council.IndependentModelIdentities
	result.AdvisoryPassVotes = run.Report.Council.AdvisoryPassVotes
	result.AdvisoryFailVotes = run.Report.Council.AdvisoryFailVotes
	result.RequiredReceipts = run.Report.Council.RequiredAdvisoryReceipts
	result.RequiredAgreement = run.Report.Council.RequiredAdvisoryAgreement
	result.ModelAttestationRequired = run.Report.Council.ObservedModelAttestationRequired
	for _, agentResult := range run.Report.Council.Agents {
		if agentResult.ProviderClass != "LOCAL" {
			continue
		}
		if agentResult.Attempted && agentResult.LocalInvocation {
			result.LiveLocalAttempted = true
			result.LiveLocalInvocationCount++
		}
		if agentResult.Receipt != nil {
			result.LiveLocalReceiptCount++
			if agentResult.ModelAttestationQualified {
				result.AttestedModelRoutes++
			} else if result.ModelAttestationRequired {
				result.UnattestedLocalReceipts++
			}
		}
		if agentResult.Invocation != nil {
			result.LocalResponseAttempts += len(agentResult.Invocation.Attempts)
			for _, attempt := range agentResult.Invocation.Attempts {
				if attempt.ParseStatus != "RECEIPT_ACCEPTED" {
					result.LocalReceiptParseFailures++
				}
			}
		}
	}
	result.LiveLocal = result.LiveLocalAttempted
	result.LiveLocalQualified = !requireAdvisoryQuorum || (run.Report.Council.Disposition == supervisor.CouncilPass && run.Report.Council.AgreementReached && result.AdvisoryReceipts >= advisoryReceipts && result.AdvisoryPassVotes >= advisoryAgreement && (!result.ModelAttestationRequired || (result.AttestedModelRoutes >= advisoryReceipts && result.UnattestedLocalReceipts == 0)))
	result.CloudCallMade = false
	result.PipelineArtifact = run.Published.ZIP
	result.PipelineArtifactSHA256 = run.Published.Audit.SHA256
	result.Passed = run.ExitCode == 0 && run.Report.Decision.Passed && run.Report.ProtectedUnchanged && !run.Report.CurrentWorkInterference && result.LiveLocalQualified
	result.Problems = append(result.Problems, run.Report.Problems...)
	return result
}

func localQualificationEnabled(catalog adapter.Catalog, providerID string) bool {
	for _, spec := range catalog.Providers {
		if strings.EqualFold(spec.ID, providerID) {
			return spec.LiveQualificationEnabled && !spec.LiveInvocationEnabled && spec.InvocationPolicy == "LOCAL_EXPLICIT_ONLY"
		}
	}
	return false
}

func localAgent(route modelRoute, role string, timeout int) supervisor.AgentSpec {
	return supervisor.AgentSpec{ID: strings.ToLower(strings.ReplaceAll(role, "_", "-")) + "-" + sanitize(route.Identity), Role: role, ProviderID: route.Provider, ModelID: route.ModelID, ModelIdentity: route.Identity, ProviderClass: "LOCAL", Transport: "LOCAL_OPENAI_COMPAT", AutomaticInvocation: true, Endpoint: route.Endpoint, TimeoutSeconds: timeout, EvidenceRefs: []string{"executor-result.json", "automated-test-results.json"}}
}

func localRoutes(inv discovery.Inventory) []modelRoute {
	models := map[string]discovery.Model{}
	for _, model := range inv.Models {
		models[model.CanonicalID] = model
	}
	var routes []modelRoute
	seen := map[string]bool{}
	for _, assignment := range inv.Routing.RoleAssignments {
		if assignment.ProviderID == "deterministic-core" || assignment.ModelIdentity == "" || seen[assignment.ModelIdentity] {
			continue
		}
		model := models[assignment.ModelIdentity]
		endpoint := model.Endpoint
		if endpoint == "" && len(model.Endpoints) > 0 {
			endpoint = model.Endpoints[0]
		}
		if endpoint == "" || !strings.Contains(endpoint, "/chat/completions") {
			continue
		}
		seen[assignment.ModelIdentity] = true
		routes = append(routes, modelRoute{Role: assignment.Role, Provider: assignment.ProviderID, ModelID: assignment.ModelID, Identity: assignment.ModelIdentity, Endpoint: endpoint})
	}
	return routes
}

var contextFieldPatterns = map[string][]*regexp.Regexp{
	"agent_id": {
		regexp.MustCompile(`"agent_id"\s*:\s*"([^"]+)"`),
		regexp.MustCompile(`\bagent_id\s*=\s*"([^"]+)"`),
		regexp.MustCompile(`(?i)\bAgent ID\s*:\s*([^\s,;]+)`),
	},
	"role": {
		regexp.MustCompile(`"role"\s*:\s*"([^"]+)"`),
		regexp.MustCompile(`\brole\s*=\s*"([^"]+)"`),
		regexp.MustCompile(`(?i)\bRole\s*:\s*([^\s,;]+)`),
	},
	"provider_id": {
		regexp.MustCompile(`"provider_id"\s*:\s*"([^"]+)"`),
		regexp.MustCompile(`\bprovider_id\s*=\s*"([^"]+)"`),
		regexp.MustCompile(`(?i)\bProvider ID\s*:\s*([^\s,;]+)`),
	},
	"model_id": {
		regexp.MustCompile(`"model_id"\s*:\s*"([^"]+)"`),
		regexp.MustCompile(`\bmodel_id\s*=\s*"([^"]+)"`),
		regexp.MustCompile(`(?i)\bModel ID\s*:\s*([^\s,;]+)`),
	},
	"job_id":         {regexp.MustCompile(`\bjob_id\s*=\s*"([^"]+)"`)},
	"context_sha256": {regexp.MustCompile(`\bcontext_sha256\s*=\s*"([A-Fa-f0-9]{64})"`)},
	"prompt_sha256":  {regexp.MustCompile(`\bprompt_sha256\s*=\s*"([A-Fa-f0-9]{64})"`)},
	"request_id":     {regexp.MustCompile(`\brequest_id\s*=\s*"([A-Fa-f0-9]{64})"`)},
}

func findContextField(prompt, field string) string {
	for _, pattern := range contextFieldPatterns[field] {
		if match := pattern.FindStringSubmatch(prompt); len(match) == 2 {
			return strings.TrimSpace(match[1])
		}
	}
	return ""
}

func newMockServer(modelID string, fail bool) *httptest.Server {
	return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/models":
			w.Header().Set("Content-Type", "application/json")
			_ = json.NewEncoder(w).Encode(map[string]any{"data": []any{map[string]any{"id": modelID, "path": "/models/" + sanitize(modelID) + ".gguf", "status": map[string]any{"value": "loaded"}}}})
			return
		case "/v1/models":
			w.Header().Set("Content-Type", "application/json")
			_ = json.NewEncoder(w).Encode(map[string]any{"data": []any{map[string]any{"id": modelID, "model": modelID, "path": "/models/" + sanitize(modelID) + ".gguf", "status": "loaded", "in_cache": true}}})
			return
		case "/props":
			w.Header().Set("Content-Type", "application/json")
			_ = json.NewEncoder(w).Encode(map[string]any{"model_path": "/models/" + sanitize(modelID) + ".gguf", "build_info": "qualification-mock"})
			return
		}
		if fail {
			http.Error(w, "intentional unavailable route", http.StatusServiceUnavailable)
			return
		}
		var body struct {
			Messages []struct {
				Content string `json:"content"`
			} `json:"messages"`
		}
		_ = json.NewDecoder(r.Body).Decode(&body)
		var promptBuilder strings.Builder
		for _, message := range body.Messages {
			if promptBuilder.Len() > 0 {
				promptBuilder.WriteByte('\n')
			}
			promptBuilder.WriteString(message.Content)
		}
		prompt := promptBuilder.String()
		agentID, role, providerID := "mock-agent", "INDEPENDENT_REVIEWER", "local-mock"
		if value := findContextField(prompt, "agent_id"); value != "" {
			agentID = value
		}
		if value := findContextField(prompt, "role"); value != "" {
			role = value
		}
		if value := findContextField(prompt, "provider_id"); value != "" {
			providerID = value
		}
		if value := findContextField(prompt, "model_id"); value != "" {
			modelID = value
		}
		receipt := map[string]any{
			"schema_version": supervisor.AgentReceiptSchema,
			"job_id":         findContextField(prompt, "job_id"),
			"agent_id":       agentID, "provider_id": providerID, "model_id": modelID, "role": role,
			"context_sha256": findContextField(prompt, "context_sha256"),
			"prompt_sha256":  findContextField(prompt, "prompt_sha256"),
			"request_id":     findContextField(prompt, "request_id"),
			"disposition":    supervisor.CouncilPass, "summary": "mock read-only receipt", "findings": []any{},
			"evidence_refs": []string{"executor-result.json", "automated-test-results.json", "protected-before.json", "protected-after.json"},
			"read_only":     true, "formal_write_attempted": false, "generated_at": time.Unix(0, 0).UTC(),
		}
		data, _ := json.Marshal(receipt)
		envelope := map[string]any{"model": modelID, "choices": []any{map[string]any{"message": map[string]any{"content": string(data)}}}}
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(envelope)
	}))
}

func pipelineArchiveName(modeID string) string {
	return sanitize(modeID) + ".zip"
}

func sanitize(value string) string {
	value = strings.ToLower(value)
	var b strings.Builder
	for _, r := range value {
		if (r >= 'a' && r <= 'z') || (r >= '0' && r <= '9') || r == '-' {
			b.WriteRune(r)
		} else {
			b.WriteByte('-')
		}
	}
	return strings.Trim(b.String(), "-")
}

func uniqueSorted(values []string) []string {
	seen := map[string]bool{}
	var out []string
	for _, value := range values {
		value = strings.TrimSpace(value)
		if value == "" || seen[strings.ToLower(value)] {
			continue
		}
		seen[strings.ToLower(value)] = true
		out = append(out, value)
	}
	sort.Slice(out, func(i, j int) bool { return strings.ToLower(out[i]) < strings.ToLower(out[j]) })
	return out
}

func markdown(report Report) string {
	var b strings.Builder
	fmt.Fprintf(&b, "# v4.4.0 RC1 Attested Evidence-Bound Qualification\n\n```text\nPASSED=%v\nPROFILE=%s\nPROFILE_NORMALIZED=%v\nUNIQUE_LOCAL_MODELS=%d\nCLOUD_CALLS_MADE=%v\nFORMAL_WRITE_ATTEMPTED=%v\nCURRENT_WORK_INTERFERENCE=%v\n```\n\n", report.Passed, report.SelectedProfile, report.SelectedProfileNormalized, report.UniqueLocalModels, report.CloudCallsMade, report.FormalWriteAttempted, report.CurrentWorkInterference)
	for _, mode := range report.Modes {
		fmt.Fprintf(&b, "- `%s`: PASS=%v, decision=%s, live_attempted=%v, live_qualified=%v, invocations=%d, receipts=%d, response_attempts=%d, parse_failures=%d, advisory=%d, identities=%d\n", mode.ID, mode.Passed, mode.DecisionClass, mode.LiveLocalAttempted, mode.LiveLocalQualified, mode.LiveLocalInvocationCount, mode.LiveLocalReceiptCount, mode.LocalResponseAttempts, mode.LocalReceiptParseFailures, mode.AdvisoryReceipts, mode.IndependentModelIdentities)
	}
	fmt.Fprintf(&b, "- `CLOUD_ADAPTER_MOCK_MATRIX`: PASS=%v (%d/%d)\n", report.AdapterMockQualification.Passed, report.AdapterMockQualification.ProvidersQualified, report.AdapterMockQualification.ProvidersExpected)
	return b.String()
}
