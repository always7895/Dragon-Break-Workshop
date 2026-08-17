package supervisor

import (
	"encoding/hex"
	"errors"
	"fmt"
	"net"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/buildinfo"
	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
)

const maxPlanBytes = 4 * 1024 * 1024

var (
	jobIDPattern       = regexp.MustCompile(`^[A-Z0-9][A-Z0-9._-]{2,127}$`)
	safeIDPattern      = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._-]{1,127}$`)
	envNamePattern     = regexp.MustCompile(`^[A-Za-z_][A-Za-z0-9_]{0,63}$`)
	variableRefPattern = regexp.MustCompile(`\$\{([A-Za-z_][A-Za-z0-9_]{0,63})\}`)
)

func LoadPolicy(path string) (Policy, error) {
	var p Policy
	data, err := jsonx.ReadFileBytes(path, maxPlanBytes)
	if err != nil {
		return p, err
	}
	if err := jsonx.DecodeOneUnique(data, &p, true, true); err != nil {
		return p, err
	}
	if p.SchemaVersion != PolicySchema || p.Version != buildinfo.Version {
		return p, errors.New("supervisor policy identity mismatch")
	}
	if p.DefaultMode != "NON_INTERFERING_VALIDATION" || !p.PipelineNotAutorun || !p.LiveWriteProhibited || !p.NoAIModeRequired {
		return p, errors.New("supervisor policy safety mode mismatch")
	}
	if p.CodexAutomaticInvocation || p.CloudAutomaticInvocation || p.LocalAutomaticInvocation {
		return p, errors.New("background automatic AI invocation must remain disabled")
	}
	if !p.LocalExplicitInvocationAllowed {
		return p, errors.New("explicit local qualification invocation must remain available")
	}
	if p.AllowedArbitrationMode != "EXCEPTION_ONLY_MULTI_PROVIDER" {
		return p, errors.New("exception arbitration policy must be provider-neutral and exception-only")
	}
	if p.MaxSteps < 1 || p.MaxSteps > 64 || p.MaxAgents < 1 || p.MaxAgents > 32 || p.MaxTimeoutSeconds < 1 || p.MaxCapturedOutputBytesPerStep < 1024 || p.MaxAgentResponseBytes < 1024 || p.MaxReceiptBytes < 1024 {
		return p, errors.New("supervisor policy bounds are invalid")
	}
	if !p.ReceiptOnlyRequiresSHA256 || !p.AutoProtectPackageRoot || p.SnapshotStableReadRetries < 2 || p.SnapshotStableReadRetries > 8 || !p.RequireObservedModelAttestation {
		return p, errors.New("supervisor policy hardening contract mismatch")
	}
	allowed := map[string]bool{}
	for _, m := range p.AllowedStepAccessModes {
		allowed[strings.ToUpper(strings.TrimSpace(m))] = true
	}
	for _, required := range []string{AccessPackageReadOnly, AccessSandboxed, AccessReceiptOnly} {
		if !allowed[required] {
			return p, fmt.Errorf("supervisor policy access mode missing: %s", required)
		}
	}
	for _, provider := range p.AllowedCloudProviders {
		if !safeIDPattern.MatchString(provider) {
			return p, fmt.Errorf("invalid allowed cloud provider id: %q", provider)
		}
	}
	return p, nil
}

func LoadPlan(path string) (Plan, []byte, error) {
	var p Plan
	data, err := jsonx.ReadFileBytes(path, maxPlanBytes)
	if err != nil {
		return p, nil, err
	}
	if err := jsonx.DecodeOneUnique(data, &p, true, true); err != nil {
		return p, nil, err
	}
	return p, data, nil
}

func normalizePlan(p Plan) (Plan, error) {
	if p.SchemaVersion != PlanSchema && p.SchemaVersion != PlanSchemaV2 && p.SchemaVersion != PlanSchemaV1 {
		return p, errors.New("supervisor plan schema mismatch")
	}
	legacy := p.SchemaVersion == PlanSchemaV1
	p.SchemaVersion = PlanSchema
	if strings.TrimSpace(p.Arbitration.Mode) == "" && strings.TrimSpace(p.LegacyArbitration.Mode) != "" {
		p.Arbitration = p.LegacyArbitration
	}
	if strings.EqualFold(p.Arbitration.Mode, "CODEX_EXCEPTION_ONLY") {
		p.Arbitration.Mode = "EXCEPTION_ONLY_MULTI_PROVIDER"
		if len(p.Arbitration.AllowedProviders) == 0 {
			p.Arbitration.AllowedProviders = []string{"openai-codex-cli"}
		}
	}
	if strings.TrimSpace(p.AgentCouncil.Mode) == "" {
		p.AgentCouncil = AgentCouncilSpec{
			Mode:                      "DETERMINISTIC_ONLY",
			DeterministicCoreRequired: true,
			NoAIFallback:              "BUILTIN_DETERMINISTIC",
			MaxParallel:               1,
			MinimumReceipts:           1,
			MinimumAgreement:          1,
		}
	}
	if p.AgentCouncil.NoAIFallback == "" {
		p.AgentCouncil.NoAIFallback = "BUILTIN_DETERMINISTIC"
	}
	if p.AgentCouncil.MaxParallel <= 0 {
		p.AgentCouncil.MaxParallel = 1
	}
	if p.AgentCouncil.MinimumReceipts < 0 || p.AgentCouncil.MinimumAgreement < 0 || p.AgentCouncil.MinimumAdvisoryReceipts < 0 || p.AgentCouncil.MinimumAdvisoryAgreement < 0 {
		return p, errors.New("agent council receipt/agreement bounds cannot be negative")
	}
	if strings.TrimSpace(p.AgentCouncil.QuorumPolicy) == "" {
		p.AgentCouncil.QuorumPolicy = "DIVERSITY_AWARE_MAJORITY"
	}
	if p.AgentCouncil.MinimumReceipts == 0 && p.AgentCouncil.DeterministicCoreRequired {
		p.AgentCouncil.MinimumReceipts = 1
	}
	if p.AgentCouncil.MinimumAgreement == 0 && p.AgentCouncil.DeterministicCoreRequired {
		p.AgentCouncil.MinimumAgreement = 1
	}
	if legacy {
		p.LegacyArbitration = ArbitrationPolicy{}
	}
	return p, nil
}

func ResolvePlan(planPath, packageRoot, sandboxRoot string, p Plan, policy Policy) (ResolvedPlan, error) {
	var out ResolvedPlan
	planAbs, _, err := filex.RequireRegular(planPath)
	if err != nil {
		return out, err
	}
	packageAbs, _, err := filex.RequireDirectory(packageRoot)
	if err != nil {
		return out, err
	}
	sandboxAbs, err := filepath.Abs(sandboxRoot)
	if err != nil {
		return out, err
	}
	if err := filex.EnsureNoSymlinkComponents(sandboxAbs); err != nil {
		return out, err
	}
	p, err = normalizePlan(p)
	if err != nil {
		return out, err
	}
	if !jobIDPattern.MatchString(p.JobID) {
		return out, errors.New("job_id must be uppercase-safe and 3..128 characters")
	}
	if p.Mode != "NON_INTERFERING_VALIDATION" && p.Mode != "STAGING_ONLY" && p.Mode != "HYBRID_EXPLICIT" {
		return out, errors.New("plan mode must be NON_INTERFERING_VALIDATION, STAGING_ONLY, or HYBRID_EXPLICIT")
	}
	stepCount := len(p.Tests) + 1
	for _, agent := range p.AgentCouncil.Agents {
		if agent.Step != nil {
			stepCount++
		}
	}
	if stepCount > policy.MaxSteps {
		return out, errors.New("plan exceeds maximum step count")
	}
	if err := validateArbitration(p.Arbitration, policy); err != nil {
		return out, err
	}
	vars, err := resolveVariables(p.Variables, map[string]string{
		"PACKAGE_ROOT": packageAbs,
		"PLAN_DIR":     filepath.Dir(planAbs),
		"SANDBOX_ROOT": sandboxAbs,
	})
	if err != nil {
		return out, err
	}
	out = ResolvedPlan{Plan: p, PlanPath: planAbs, PackageRoot: packageAbs, SandboxRoot: sandboxAbs}
	ids := map[string]bool{}
	for _, target := range p.Protected {
		if target.ID == "" || ids[strings.ToLower(target.ID)] {
			return out, fmt.Errorf("duplicate or empty protected target id: %q", target.ID)
		}
		ids[strings.ToLower(target.ID)] = true
		resolved, err := resolvePath(expand(target.Path, vars), filepath.Dir(planAbs))
		if err != nil {
			return out, fmt.Errorf("protected target %s: %w", target.ID, err)
		}
		kind := strings.ToUpper(target.Kind)
		if kind != "FILE" && kind != "TREE" {
			return out, fmt.Errorf("protected target %s kind must be FILE or TREE", target.ID)
		}
		target.Kind = kind
		if target.MaxFiles <= 0 {
			target.MaxFiles = policy.MaxProtectedFiles
		}
		if target.MaxBytes <= 0 {
			target.MaxBytes = policy.MaxProtectedBytes
		}
		if target.MaxFiles > policy.MaxProtectedFiles || target.MaxBytes > policy.MaxProtectedBytes {
			return out, fmt.Errorf("protected target %s exceeds policy bounds", target.ID)
		}
		out.Resolved.Protected = append(out.Resolved.Protected, ResolvedProtected{ProtectedTarget: target, ResolvedPath: resolved})
	}
	if policy.AutoProtectPackageRoot && !protectedTreeCovers(out.Resolved.Protected, packageAbs) {
		out.Resolved.Protected = append(out.Resolved.Protected, ResolvedProtected{
			ProtectedTarget: ProtectedTarget{
				ID: "__package_root__", Path: packageAbs, Kind: "TREE", Required: true,
				MaxFiles: policy.MaxProtectedFiles, MaxBytes: policy.MaxProtectedBytes,
			},
			ResolvedPath: packageAbs, Implicit: true, Purpose: "AUTO_PROTECT_PACKAGE_ROOT",
		})
	}
	if !isWithin(planAbs, packageAbs) && !protectedFileCovers(out.Resolved.Protected, planAbs) {
		out.Resolved.Protected = append(out.Resolved.Protected, ResolvedProtected{
			ProtectedTarget: ProtectedTarget{
				ID: "__plan_file__", Path: planAbs, Kind: "FILE", Required: true,
				MaxFiles: 1, MaxBytes: minInt64(policy.MaxProtectedBytes, maxPlanBytes),
			},
			ResolvedPath: planAbs, Implicit: true, Purpose: "AUTO_PROTECT_PLAN_FILE",
		})
	}
	if len(out.Resolved.Protected) == 0 {
		return out, errors.New("at least one protected target is required")
	}
	out.Resolved.Executor, err = resolveStep(p.Executor, "executor", vars, packageAbs, sandboxAbs, policy)
	if err != nil {
		return out, err
	}
	for i, step := range p.Tests {
		resolved, err := resolveStep(step, fmt.Sprintf("automated test %d", i+1), vars, packageAbs, sandboxAbs, policy)
		if err != nil {
			return out, err
		}
		out.Resolved.Tests = append(out.Resolved.Tests, resolved)
	}
	if p.Reviewer.Mode != "BUILTIN_DETERMINISTIC" && p.Reviewer.Mode != "EXTERNAL_READ_ONLY_JSON" {
		return out, errors.New("reviewer mode must be BUILTIN_DETERMINISTIC or EXTERNAL_READ_ONLY_JSON")
	}
	if p.Reviewer.MaxFindings <= 0 {
		p.Reviewer.MaxFindings = 100
		out.Plan.Reviewer.MaxFindings = 100
	}
	if p.Reviewer.Mode == "EXTERNAL_READ_ONLY_JSON" {
		if p.Reviewer.Step == nil {
			return out, errors.New("external reviewer step is required")
		}
		resolved, err := resolveStep(*p.Reviewer.Step, "read-only reviewer", vars, packageAbs, sandboxAbs, policy)
		if err != nil {
			return out, err
		}
		out.Resolved.Reviewer = &resolved
	} else if p.Reviewer.Step != nil {
		return out, errors.New("builtin reviewer must not define a process step")
	}
	for _, evidencePath := range p.Reviewer.RequiredEvidence {
		resolved, err := resolvePath(expand(evidencePath, vars), sandboxAbs)
		if err != nil {
			return out, fmt.Errorf("reviewer evidence path: %w", err)
		}
		if !isWithin(resolved, sandboxAbs) && !isWithin(resolved, packageAbs) {
			return out, fmt.Errorf("reviewer evidence path must remain under package or sandbox root: %s", resolved)
		}
	}
	if err := resolveAgentCouncil(&out, vars, policy); err != nil {
		return out, err
	}
	return out, nil
}

func validateArbitration(a ArbitrationPolicy, policy Policy) error {
	if a.Mode != "EXCEPTION_ONLY_MULTI_PROVIDER" || a.AutomaticInvocation || a.HardFailuresOverridable {
		return errors.New("exception arbitration must be manual, provider-neutral, and unable to override hard failures")
	}
	triggerSet := map[string]bool{}
	for _, trigger := range a.Triggers {
		triggerSet[trigger] = true
	}
	for _, required := range []string{"REVIEW_INCONCLUSIVE", "POLICY_CONFLICT", "REPEATED_FAILURE"} {
		if !triggerSet[required] {
			return fmt.Errorf("exception arbitration trigger missing: %s", required)
		}
	}
	allowedPolicy := map[string]bool{}
	for _, provider := range policy.AllowedCloudProviders {
		allowedPolicy[strings.ToLower(provider)] = true
	}
	for _, provider := range a.AllowedProviders {
		if !safeIDPattern.MatchString(provider) || !allowedPolicy[strings.ToLower(provider)] {
			return fmt.Errorf("exception arbitration provider is not allowed by package policy: %s", provider)
		}
	}
	return nil
}

func resolveAgentCouncil(out *ResolvedPlan, vars map[string]string, policy Policy) error {
	c := out.Plan.AgentCouncil
	c.Mode = strings.ToUpper(strings.TrimSpace(c.Mode))
	allowedModes := map[string]bool{"DISABLED": true, "DETERMINISTIC_ONLY": true, "LOCAL_ONLY": true, "LOCAL_FIRST": true, "HYBRID_EXPLICIT": true}
	if !allowedModes[c.Mode] {
		return fmt.Errorf("unsupported agent council mode: %s", c.Mode)
	}
	if c.QuorumPolicy != "DIVERSITY_AWARE_MAJORITY" && c.QuorumPolicy != "LEGACY_TOTAL" {
		return fmt.Errorf("unsupported agent council quorum policy: %s", c.QuorumPolicy)
	}
	if !c.DeterministicCoreRequired || c.NoAIFallback != "BUILTIN_DETERMINISTIC" || !policy.NoAIModeRequired {
		return errors.New("agent council must preserve the deterministic no-AI fallback")
	}
	if c.MaxParallel != 1 {
		return errors.New("RC21 uses bounded sequential council execution; max_parallel must be 1")
	}
	if len(c.Agents) > policy.MaxAgents {
		return errors.New("agent council exceeds policy max_agents")
	}
	if c.CloudAutomaticInvocation && c.Mode != "HYBRID_EXPLICIT" {
		return errors.New("cloud agent invocation requires an explicitly launched HYBRID_EXPLICIT plan")
	}
	if c.CloudAutomaticInvocation && !policy.CloudExplicitInvocationAllowed {
		return errors.New("package policy forbids explicit cloud invocation")
	}
	if c.LocalAutomaticInvocation && !policy.LocalExplicitInvocationAllowed {
		return errors.New("package policy forbids local model invocation")
	}
	if c.RequireAdvisoryQuorum {
		if c.Mode != "LOCAL_ONLY" && c.Mode != "LOCAL_FIRST" && c.Mode != "HYBRID_EXPLICIT" {
			return errors.New("required advisory quorum is only valid for an advisory council mode")
		}
		if c.MinimumAdvisoryReceipts <= 0 || c.MinimumAdvisoryAgreement <= 0 {
			return errors.New("required advisory quorum must define positive advisory receipt and agreement bounds")
		}
	}
	if c.InventoryPath != "" {
		path, err := resolvePath(expand(c.InventoryPath, vars), out.PackageRoot)
		if err != nil {
			return fmt.Errorf("agent council inventory path: %w", err)
		}
		if !isWithin(path, out.PackageRoot) && !isWithin(path, out.SandboxRoot) {
			return errors.New("agent council inventory must remain under package or sandbox root")
		}
		c.InventoryPath = path
	}
	seen := map[string]bool{}
	cloudAllowed := map[string]bool{}
	for _, id := range policy.AllowedCloudProviders {
		cloudAllowed[strings.ToLower(id)] = true
	}
	for i, agent := range c.Agents {
		if !safeIDPattern.MatchString(agent.ID) || seen[strings.ToLower(agent.ID)] {
			return fmt.Errorf("invalid or duplicate agent id: %q", agent.ID)
		}
		seen[strings.ToLower(agent.ID)] = true
		agent.Role = strings.ToUpper(strings.TrimSpace(agent.Role))
		agent.ProviderClass = strings.ToUpper(strings.TrimSpace(agent.ProviderClass))
		agent.Transport = strings.ToUpper(strings.TrimSpace(agent.Transport))
		if agent.Role == "" || agent.ProviderID == "" {
			return fmt.Errorf("agent %s role and provider_id are required", agent.ID)
		}
		if agent.TimeoutSeconds <= 0 {
			agent.TimeoutSeconds = minInt(policy.MaxTimeoutSeconds, 600)
		}
		if agent.TimeoutSeconds > policy.MaxTimeoutSeconds {
			return fmt.Errorf("agent %s timeout exceeds policy", agent.ID)
		}
		resolved := ResolvedAgentSpec{AgentSpec: agent}
		if agent.PromptPath != "" {
			path, err := resolvePath(expand(agent.PromptPath, vars), out.PackageRoot)
			if err != nil {
				return err
			}
			if !isWithin(path, out.PackageRoot) && !isWithin(path, out.SandboxRoot) {
				return fmt.Errorf("agent %s prompt path must remain under package or sandbox root", agent.ID)
			}
			resolved.ResolvedPromptPath = path
		}
		if agent.ReceiptPath != "" {
			path, err := resolvePath(expand(agent.ReceiptPath, vars), out.SandboxRoot)
			if err != nil {
				return err
			}
			if !isWithin(path, out.PackageRoot) && !isWithin(path, out.SandboxRoot) {
				return fmt.Errorf("agent %s receipt path must remain under package or sandbox root", agent.ID)
			}
			resolved.ResolvedReceiptPath = path
		}
		switch agent.Transport {
		case "BUILTIN_DETERMINISTIC":
			if agent.ProviderClass != "DETERMINISTIC" || agent.AutomaticInvocation || agent.Step != nil || agent.Endpoint != "" {
				return fmt.Errorf("agent %s deterministic transport contract mismatch", agent.ID)
			}
		case "RECEIPT_ONLY":
			if resolved.ResolvedReceiptPath == "" || agent.AutomaticInvocation || agent.Step != nil {
				return fmt.Errorf("agent %s receipt-only transport requires one receipt and no invocation", agent.ID)
			}
			if !validSHA256(agent.ExpectedReceiptSHA256) {
				return fmt.Errorf("agent %s receipt-only transport requires an exact expected_receipt_sha256", agent.ID)
			}
			if agent.MaxReceiptBytes <= 0 {
				agent.MaxReceiptBytes = policy.MaxReceiptBytes
			}
			if agent.MaxReceiptBytes > policy.MaxReceiptBytes {
				return fmt.Errorf("agent %s receipt byte bound exceeds policy", agent.ID)
			}
			stable, err := hashx.FileStable(resolved.ResolvedReceiptPath, policy.SnapshotStableReadRetries)
			if err != nil {
				return fmt.Errorf("agent %s receipt: %w", agent.ID, err)
			}
			if stable.Size > agent.MaxReceiptBytes {
				return fmt.Errorf("agent %s receipt exceeds byte bound", agent.ID)
			}
			if !strings.EqualFold(stable.SHA256, agent.ExpectedReceiptSHA256) {
				return fmt.Errorf("agent %s receipt SHA-256 mismatch", agent.ID)
			}
			resolved.AgentSpec = agent
		case "LOCAL_OPENAI_COMPAT":
			if agent.ProviderClass != "LOCAL" || agent.ModelID == "" || !isLoopbackEndpoint(agent.Endpoint) || agent.Step != nil {
				return fmt.Errorf("agent %s local OpenAI-compatible transport contract mismatch", agent.ID)
			}
			if agent.AutomaticInvocation && (!c.LocalAutomaticInvocation || !policy.LocalExplicitInvocationAllowed) {
				return fmt.Errorf("agent %s local automatic invocation is not enabled", agent.ID)
			}
		case "EXTERNAL_CLI_JSON":
			if agent.Step == nil {
				return fmt.Errorf("agent %s external CLI transport requires a pinned step", agent.ID)
			}
			step, err := resolveStep(*agent.Step, "agent "+agent.ID, vars, out.PackageRoot, out.SandboxRoot, policy)
			if err != nil {
				return err
			}
			resolved.ResolvedStep = &step
			if agent.ProviderClass == "CLOUD" || agent.ProviderClass == "HYBRID" {
				if !cloudAllowed[strings.ToLower(agent.ProviderID)] {
					return fmt.Errorf("agent %s cloud provider is not allowlisted", agent.ID)
				}
				if agent.AutomaticInvocation && (!c.CloudAutomaticInvocation || c.Mode != "HYBRID_EXPLICIT" || !policy.CloudExplicitInvocationAllowed) {
					return fmt.Errorf("agent %s cloud invocation requires explicit hybrid opt-in", agent.ID)
				}
			} else if agent.AutomaticInvocation && (!c.LocalAutomaticInvocation || !policy.LocalExplicitInvocationAllowed) {
				return fmt.Errorf("agent %s local CLI invocation is not enabled", agent.ID)
			}
		default:
			return fmt.Errorf("agent %s unsupported transport: %s", agent.ID, agent.Transport)
		}
		for _, ref := range agent.EvidenceRefs {
			if strings.TrimSpace(ref) == "" || strings.Contains(ref, "..") || filepath.IsAbs(ref) {
				return fmt.Errorf("agent %s invalid evidence ref: %s", agent.ID, ref)
			}
		}
		out.Resolved.Agents = append(out.Resolved.Agents, resolved)
		out.Plan.AgentCouncil.Agents[i] = agent
	}
	if c.MinimumReceipts > len(c.Agents)+1 || c.MinimumAgreement > len(c.Agents)+1 {
		return errors.New("agent council minimum receipts/agreement exceeds possible receipts")
	}
	if c.QuorumPolicy == "DIVERSITY_AWARE_MAJORITY" {
		identities := map[string]bool{}
		for _, agent := range c.Agents {
			if agent.ProviderClass == "DETERMINISTIC" {
				continue
			}
			identity := agent.ModelIdentity
			if identity == "" {
				identity = canonicalAgentModelIdentity(agent.ProviderID, agent.ModelID)
			}
			if identity != "" {
				identities[identity] = true
			}
		}
		n := len(identities)
		requiredReceipts, requiredAgreement := diversityQuorum(n)
		if c.MinimumAdvisoryReceipts < requiredReceipts {
			c.MinimumAdvisoryReceipts = requiredReceipts
		}
		if c.MinimumAdvisoryAgreement < requiredAgreement {
			c.MinimumAdvisoryAgreement = requiredAgreement
		}
		if c.MinimumAdvisoryReceipts > n || c.MinimumAdvisoryAgreement > n {
			return fmt.Errorf("agent council advisory quorum exceeds unique model identities: receipts=%d agreement=%d identities=%d", c.MinimumAdvisoryReceipts, c.MinimumAdvisoryAgreement, n)
		}
	}
	out.Plan.AgentCouncil = c
	return nil
}

func canonicalAgentModelIdentity(providerID, modelID string) string {
	value := strings.ToLower(strings.TrimSpace(modelID))
	if value == "" {
		return ""
	}
	if idx := strings.LastIndex(value, "/"); idx >= 0 {
		value = value[idx+1:]
	}
	var b strings.Builder
	lastDash := false
	for _, r := range value {
		if (r >= 'a' && r <= 'z') || (r >= '0' && r <= '9') {
			b.WriteRune(r)
			lastDash = false
		} else if !lastDash {
			b.WriteByte('-')
			lastDash = true
		}
	}
	identity := strings.Trim(b.String(), "-")
	if identity == "" {
		identity = strings.ToLower(strings.TrimSpace(providerID))
	}
	return identity
}

func diversityQuorum(uniqueIdentities int) (int, int) {
	switch {
	case uniqueIdentities >= 3:
		return uniqueIdentities, uniqueIdentities/2 + 1
	case uniqueIdentities == 2:
		return 2, 2
	case uniqueIdentities == 1:
		return 1, 1
	default:
		return 0, 0
	}
}

func resolveStep(step Step, label string, vars map[string]string, packageRoot, sandboxRoot string, policy Policy) (ResolvedStep, error) {
	var out ResolvedStep
	if step.ID == "" {
		return out, fmt.Errorf("%s id is required", label)
	}
	if step.TimeoutSeconds <= 0 || step.TimeoutSeconds > policy.MaxTimeoutSeconds {
		return out, fmt.Errorf("%s timeout is outside policy bounds", label)
	}
	if len(step.ExpectedExitCodes) == 0 {
		return out, fmt.Errorf("%s expected_exit_codes is required", label)
	}
	access := strings.ToUpper(step.AccessMode)
	allowed := false
	for _, m := range policy.AllowedStepAccessModes {
		if access == strings.ToUpper(m) {
			allowed = true
			break
		}
	}
	if !allowed {
		return out, fmt.Errorf("%s access mode is not allowed: %s", label, access)
	}
	step.AccessMode = access
	out.Step = step
	if access == AccessReceiptOnly {
		if strings.TrimSpace(step.ReceiptPath) == "" || strings.TrimSpace(step.Executable) != "" {
			return out, fmt.Errorf("%s receipt-only step requires receipt_path and no executable", label)
		}
		path, err := resolvePath(expand(step.ReceiptPath, vars), sandboxRoot)
		if err != nil {
			return out, err
		}
		if !isWithin(path, sandboxRoot) && !isWithin(path, packageRoot) {
			return out, fmt.Errorf("%s receipt path must remain under package or sandbox root", label)
		}
		if step.ReceiptContract == "" {
			step.ReceiptContract = ReceiptContractOpaquePinned
		}
		if step.ReceiptContract != ReceiptContractOpaquePinned && step.ReceiptContract != ReceiptContractStepV1 {
			return out, fmt.Errorf("%s unsupported receipt contract: %s", label, step.ReceiptContract)
		}
		if policy.ReceiptOnlyRequiresSHA256 && !validSHA256(step.ExpectedReceiptSHA256) {
			return out, fmt.Errorf("%s receipt-only step requires an exact expected_receipt_sha256", label)
		}
		if step.MaxReceiptBytes <= 0 {
			step.MaxReceiptBytes = policy.MaxReceiptBytes
		}
		if step.MaxReceiptBytes > policy.MaxReceiptBytes {
			return out, fmt.Errorf("%s receipt byte bound exceeds policy", label)
		}
		abs, info, err := filex.RequireRegular(path)
		if err != nil {
			return out, fmt.Errorf("%s receipt: %w", label, err)
		}
		if info.Size() > step.MaxReceiptBytes {
			return out, fmt.Errorf("%s receipt exceeds byte bound", label)
		}
		stable, err := hashx.FileStable(abs, policy.SnapshotStableReadRetries)
		if err != nil {
			return out, err
		}
		if !strings.EqualFold(stable.SHA256, step.ExpectedReceiptSHA256) {
			return out, fmt.Errorf("%s receipt SHA-256 mismatch", label)
		}
		out.Step = step
		out.ResolvedReceiptPath = abs
		return out, nil
	}
	if strings.TrimSpace(step.Executable) == "" || !validSHA256(step.ExpectedExecutableSHA) {
		return out, fmt.Errorf("%s executable and pinned SHA-256 are required", label)
	}
	exe, err := resolvePath(expand(step.Executable, vars), packageRoot)
	if err != nil {
		return out, err
	}
	if _, _, err := filex.RequireRegular(exe); err != nil {
		return out, fmt.Errorf("%s executable: %w", label, err)
	}
	stableExecutable, err := hashx.FileStable(exe, policy.SnapshotStableReadRetries)
	if err != nil {
		return out, err
	}
	if !strings.EqualFold(stableExecutable.SHA256, step.ExpectedExecutableSHA) {
		return out, fmt.Errorf("%s executable SHA-256 mismatch", label)
	}
	wdRaw := expand(step.WorkingDirectory, vars)
	if strings.TrimSpace(wdRaw) == "" {
		if access == AccessPackageReadOnly {
			wdRaw = packageRoot
		} else {
			wdRaw = sandboxRoot
		}
	}
	wd, err := resolvePath(wdRaw, sandboxRoot)
	if err != nil {
		return out, err
	}
	if access == AccessPackageReadOnly {
		if !isWithin(exe, packageRoot) || !isWithin(wd, packageRoot) {
			return out, fmt.Errorf("%s PACKAGE_READ_ONLY step must stay under package root", label)
		}
		verifiedWD, _, dirErr := filex.RequireDirectory(wd)
		if dirErr != nil || !samePath(verifiedWD, wd) {
			if dirErr == nil {
				dirErr = fmt.Errorf("working directory identity changed: %s", verifiedWD)
			}
			return out, fmt.Errorf("%s PACKAGE_READ_ONLY working directory: %w", label, dirErr)
		}
	} else if access == AccessSandboxed {
		if !isWithin(wd, sandboxRoot) {
			return out, fmt.Errorf("%s SANDBOXED_PROCESS working directory must stay under sandbox root", label)
		}
		for _, fragment := range policy.ForbiddenWorkingRootFragments {
			if strings.Contains(strings.ToLower(filepath.Clean(wd)), strings.ToLower(filepath.Clean(fragment))) {
				return out, fmt.Errorf("%s working directory intersects a forbidden live root fragment", label)
			}
		}
	}
	resolvedArgs := make([]string, len(step.Arguments))
	for i, arg := range step.Arguments {
		arg = expand(arg, vars)
		if strings.Contains(arg, "${") {
			return out, fmt.Errorf("%s contains an unresolved variable in argument %d", label, i+1)
		}
		if strings.ContainsRune(arg, '\x00') {
			return out, fmt.Errorf("%s contains a NUL argument", label)
		}
		resolvedArgs[i] = arg
	}
	step.Arguments = resolvedArgs
	resolvedEnv := map[string]string{}
	envCaseSeen := map[string]string{}
	for k, value := range step.Environment {
		if !envNamePattern.MatchString(k) {
			return out, fmt.Errorf("%s invalid environment variable name: %s", label, k)
		}
		caseKey := strings.ToUpper(k)
		if prior, exists := envCaseSeen[caseKey]; exists {
			return out, fmt.Errorf("%s contains case-colliding environment variables: %s and %s", label, prior, k)
		}
		envCaseSeen[caseKey] = k
		if sensitiveEnvironmentName(k) {
			return out, fmt.Errorf("%s credential-bearing environment variable is prohibited: %s", label, k)
		}
		if !allowedExplicitEnvironmentName(k) {
			return out, fmt.Errorf("%s environment variable is outside the explicit allowlist: %s", label, k)
		}
		resolvedValue := expand(value, vars)
		if strings.Contains(resolvedValue, "${") || strings.ContainsRune(resolvedValue, '\x00') || len(resolvedValue) > 32768 {
			return out, fmt.Errorf("%s environment variable %s has an invalid or unresolved value", label, k)
		}
		resolvedEnv[k] = resolvedValue
	}
	step.Environment = resolvedEnv
	out.Step = step
	out.ResolvedExecutable = exe
	out.ResolvedWorkingDirectory = wd
	return out, nil
}

func resolvePath(raw, base string) (string, error) {
	raw = strings.TrimSpace(raw)
	if raw == "" {
		return "", errors.New("path is empty")
	}
	if strings.Contains(raw, "${") || strings.ContainsRune(raw, '\x00') {
		return "", errors.New("path contains an unresolved variable or NUL")
	}
	if !filepath.IsAbs(raw) {
		raw = filepath.Join(base, raw)
	}
	abs, err := filepath.Abs(raw)
	if err != nil {
		return "", err
	}
	if err := filex.EnsureNoSymlinkComponents(abs); err != nil {
		return "", err
	}
	return filepath.Clean(abs), nil
}

func resolveVariables(custom, base map[string]string) (map[string]string, error) {
	if len(custom) > 64 {
		return nil, errors.New("plan defines too many variables")
	}
	resolved := make(map[string]string, len(base)+len(custom))
	for key, value := range base {
		resolved[key] = value
	}
	state := map[string]uint8{}
	var resolve func(string) (string, error)
	resolve = func(key string) (string, error) {
		if value, ok := resolved[key]; ok {
			return value, nil
		}
		raw, ok := custom[key]
		if !ok {
			return "", fmt.Errorf("undefined plan variable: %s", key)
		}
		if state[key] == 1 {
			return "", fmt.Errorf("cyclic plan variable reference: %s", key)
		}
		state[key] = 1
		var replaceErr error
		value := variableRefPattern.ReplaceAllStringFunc(raw, func(token string) string {
			if replaceErr != nil {
				return ""
			}
			match := variableRefPattern.FindStringSubmatch(token)
			if len(match) != 2 {
				replaceErr = fmt.Errorf("invalid plan variable reference: %s", token)
				return ""
			}
			part, err := resolve(match[1])
			if err != nil {
				replaceErr = err
				return ""
			}
			return part
		})
		if replaceErr != nil {
			state[key] = 0
			return "", replaceErr
		}
		if strings.Contains(value, "${") {
			state[key] = 0
			return "", fmt.Errorf("unresolved plan variable reference in %s", key)
		}
		if strings.ContainsRune(value, '\x00') || len(value) > 32768 {
			state[key] = 0
			return "", fmt.Errorf("plan variable %s has an invalid value", key)
		}
		state[key] = 2
		resolved[key] = value
		return value, nil
	}
	keys := make([]string, 0, len(custom))
	for key := range custom {
		if !envNamePattern.MatchString(key) {
			return nil, fmt.Errorf("invalid variable name: %q", key)
		}
		if _, reserved := base[key]; reserved {
			return nil, fmt.Errorf("plan variable cannot override reserved name: %s", key)
		}
		keys = append(keys, key)
	}
	sort.Strings(keys)
	for _, key := range keys {
		if _, err := resolve(key); err != nil {
			return nil, err
		}
	}
	return resolved, nil
}

func expand(value string, vars map[string]string) string {
	out := value
	keys := make([]string, 0, len(vars))
	for k := range vars {
		keys = append(keys, k)
	}
	sort.Slice(keys, func(i, j int) bool { return len(keys[i]) > len(keys[j]) })
	for _, k := range keys {
		out = strings.ReplaceAll(out, "${"+k+"}", vars[k])
	}
	return out
}

func allowedExplicitEnvironmentName(name string) bool {
	upper := strings.ToUpper(strings.TrimSpace(name))
	if strings.HasPrefix(upper, "MODOPS_") {
		return true
	}
	switch upper {
	case "NO_COLOR", "LANG", "LC_ALL", "TZ":
		return true
	default:
		return false
	}
}

func sensitiveEnvironmentName(name string) bool {
	upper := strings.ToUpper(strings.TrimSpace(name))
	for _, safe := range []string{"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "HOME", "USERPROFILE", "LANG", "LC_ALL", "NO_COLOR", "TERM"} {
		if upper == safe {
			return false
		}
	}
	for _, marker := range []string{"API_KEY", "APIKEY", "TOKEN", "SECRET", "PASSWORD", "PASSWD", "CREDENTIAL", "AUTHORIZATION", "AUTH_TOKEN", "COOKIE", "SESSION"} {
		if strings.Contains(upper, marker) {
			return true
		}
	}
	return false
}

func protectedTreeCovers(targets []ResolvedProtected, path string) bool {
	for _, target := range targets {
		if target.Kind == "TREE" && samePath(target.ResolvedPath, path) {
			return true
		}
	}
	return false
}

func protectedFileCovers(targets []ResolvedProtected, path string) bool {
	for _, target := range targets {
		if target.Kind == "FILE" && samePath(target.ResolvedPath, path) {
			return true
		}
		if target.Kind == "TREE" && isWithin(path, target.ResolvedPath) {
			return true
		}
	}
	return false
}

func samePath(a, b string) bool {
	aa, errA := filepath.Abs(a)
	bb, errB := filepath.Abs(b)
	if errA != nil || errB != nil {
		return false
	}
	return strings.EqualFold(filepath.Clean(aa), filepath.Clean(bb))
}

func isWithin(path, root string) bool {
	p, err1 := filepath.Abs(path)
	r, err2 := filepath.Abs(root)
	if err1 != nil || err2 != nil {
		return false
	}
	rel, err := filepath.Rel(r, p)
	if err != nil {
		return false
	}
	return rel == "." || (rel != ".." && !strings.HasPrefix(rel, ".."+string(os.PathSeparator)))
}

func isLoopbackEndpoint(raw string) bool {
	u, err := url.Parse(strings.TrimSpace(raw))
	if err != nil || (u.Scheme != "http" && u.Scheme != "https") || u.Hostname() == "" || u.User != nil {
		return false
	}
	if strings.EqualFold(u.Hostname(), "localhost") {
		return true
	}
	ip := net.ParseIP(u.Hostname())
	return ip != nil && ip.IsLoopback()
}

func validSHA256(value string) bool {
	if len(value) != 64 {
		return false
	}
	_, err := hex.DecodeString(value)
	return err == nil
}

func minInt64(a, b int64) int64 {
	if a < b {
		return a
	}
	return b
}

func minInt(a, b int) int {
	if a < b {
		return a
	}
	return b
}
