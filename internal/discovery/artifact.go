package discovery

import (
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/atomicx"
	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/outputx"
)

type PublishedDiscovery struct {
	Inventory Inventory
	Published outputx.Published
}

func Publish(inv Inventory, out string) (PublishedDiscovery, error) {
	var result PublishedDiscovery
	tx, err := outputx.Begin(out, "AUTOMATIC_GAME_MODEL_PROVIDER_DISCOVERY")
	if err != nil {
		return result, err
	}
	defer tx.Abort()
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "environment-inventory.json"), inv); err != nil {
		return result, err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "game-paths.json"), inv.Game); err != nil {
		return result, err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "provider-inventory.json"), inv.Providers); err != nil {
		return result, err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "model-inventory.json"), inv.Models); err != nil {
		return result, err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "local-endpoints.json"), inv.Endpoints); err != nil {
		return result, err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "routing-recommendation.json"), inv.Routing); err != nil {
		return result, err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "auto-generated-agent-council.json"), BuildCouncilTemplate(inv)); err != nil {
		return result, err
	}
	if err := atomicx.WriteFile(filepath.Join(tx.WorkDir, "discovery-report.md"), []byte(markdown(inv)), 0o600); err != nil {
		return result, err
	}
	published, err := tx.Commit()
	if err != nil {
		return result, err
	}
	result.Inventory = inv
	result.Published = published
	return result, nil
}

func BuildCouncilTemplate(inv Inventory) map[string]any {
	providerByID := map[string]Provider{}
	for _, provider := range inv.Providers {
		providerByID[provider.ID] = provider
	}
	endpointByProvider := map[string]Endpoint{}
	for _, endpoint := range inv.Endpoints {
		if endpoint.Reachable && endpoint.Loopback {
			if _, exists := endpointByProvider[endpoint.Provider]; !exists {
				endpointByProvider[endpoint.Provider] = endpoint
			}
		}
	}
	agents := []map[string]any{
		{
			"id": "deterministic-core", "role": "DETERMINISTIC_CORE", "provider_id": "deterministic-core",
			"provider_class": "DETERMINISTIC", "transport": "BUILTIN_DETERMINISTIC", "required": true,
			"automatic_invocation": false, "read_only": true,
		},
	}
	localAutomatic := false
	seenModels := map[string]bool{}
	for _, assignment := range inv.Routing.RoleAssignments {
		if assignment.ProviderID == "deterministic-core" || assignment.ModelID == "" {
			continue
		}
		identity := assignment.ModelIdentity
		if identity == "" {
			identity = sanitizeID(assignment.ModelID)
		}
		if seenModels[strings.ToLower(identity)] {
			continue
		}
		seenModels[strings.ToLower(identity)] = true
		provider := providerByID[assignment.ProviderID]
		endpoint := endpointByProvider[assignment.ProviderID]
		transport := "RECEIPT_ONLY"
		auto := false
		providerClass := "LOCAL"
		endpointURL := ""
		if provider.Cloud && !provider.Local {
			providerClass = "CLOUD"
		}
		if endpoint.Reachable && endpoint.ChatCompletionsURL != "" && !provider.Cloud {
			transport = "LOCAL_OPENAI_COMPAT"
			auto = true
			localAutomatic = true
			endpointURL = endpoint.ChatCompletionsURL
		} else if assignment.ProviderID == "opencode-cli" {
			transport = "EXTERNAL_CLI_JSON"
			providerClass = "HYBRID"
		}
		agents = append(agents, map[string]any{
			"id":                   assignment.Role + "-" + sanitizeID(assignment.ModelID),
			"role":                 assignment.Role,
			"provider_id":          assignment.ProviderID,
			"model_id":             assignment.ModelID,
			"model_identity":       identity,
			"provider_class":       providerClass,
			"transport":            transport,
			"endpoint":             endpointURL,
			"required":             false,
			"automatic_invocation": auto,
			"read_only":            true,
		})
	}
	cloudInterfaces := []map[string]any{}
	for _, provider := range inv.Providers {
		if !provider.Cloud {
			continue
		}
		cloudInterfaces = append(cloudInterfaces, map[string]any{
			"provider_id": provider.ID, "name": provider.Name, "available": provider.Available,
			"readiness_state": provider.ReadinessState, "installed": provider.Installed,
			"auth_context_present": provider.AuthContextPresent, "adapter_validated": provider.AdapterValidated,
			"transport": provider.Transport, "automatic_invocation": false,
			"executable": provider.Executable, "version": provider.Version,
		})
	}
	localAdvisoryAvailable := len(seenModels) > 0 && inv.Routing.MinimumAdvisoryReceipts > 0
	totalReceipts := 1
	totalAgreement := 1
	if localAdvisoryAvailable {
		// Legacy totals include the deterministic core plus the explicit local
		// advisory quorum. Background invocation remains disabled; these totals
		// apply only after a user explicitly launches an advisory-enabled plan.
		totalReceipts += inv.Routing.MinimumAdvisoryReceipts
		totalAgreement += inv.Routing.MinimumAdvisoryAgreement
	}
	return map[string]any{
		"schema_version": "modops.agent-council.v2",
		"mode": func() string {
			if localAutomatic {
				return "LOCAL_FIRST"
			}
			if localAdvisoryAvailable {
				return "LOCAL_EXPLICIT"
			}
			return "DETERMINISTIC_ONLY"
		}(),
		"deterministic_core_required": true,
		"no_ai_fallback":              "BUILTIN_DETERMINISTIC",
		"local_automatic_invocation":  localAutomatic,
		"cloud_automatic_invocation":  false,
		"max_parallel":                1,
		"quorum_policy":               "DIVERSITY_AWARE_MAJORITY",
		"minimum_receipts":            totalReceipts,
		"minimum_agreement":           totalAgreement,
		"minimum_advisory_receipts":   inv.Routing.MinimumAdvisoryReceipts,
		"minimum_advisory_agreement":  inv.Routing.MinimumAdvisoryAgreement,
		"unique_local_models":         inv.Routing.UniqueLocalModels,
		"agents":                      agents,
		"cloud_provider_interfaces":   cloudInterfaces,
		"notes": []string{
			"Generated discovery output. Local loopback agents may run only after a user explicitly launches a pipeline plan.",
			"Three independent local model identities require all three receipts and a two-of-three majority.",
			"Repeated roles from one model identity count as one advisory vote.",
			"Cloud interfaces are detected but never invoked automatically; explicit hybrid plans and pinned adapters are required.",
			"The deterministic core remains independently operational when no AI or no network is available.",
			"AI receipts are advisory and cannot override deterministic hard failures or authorize formal writes.",
		},
	}
}

func markdown(inv Inventory) string {
	var b strings.Builder
	fmt.Fprintf(&b, "# Skyrim ModOps TW %s — Automatic Environment Discovery\n\n", inv.Version)
	fmt.Fprintf(&b, "```text\nDETERMINISTIC_READY=%v\nNO_AI_INDEPENDENT=%v\nLOCAL_ONLY_INDEPENDENT=%v\nCLOUD_OPTIONAL=%v\nCLOUD_AUTOMATIC_INVOCATION=%v\nCLOUD_CALLS_MADE=%v\n```\n\n",
		inv.DeterministicReady, inv.Routing.NoAIIndependent, inv.Routing.LocalOnlyIndependent,
		inv.Routing.CloudOptional, inv.Routing.CloudAutomaticInvocation, inv.CloudCallsMade)
	b.WriteString("## Game and tool paths\n\n")
	for _, pair := range [][2]string{
		{"Workspace", inv.Game.WorkspaceRoot}, {"Skyrim", inv.Game.GameRoot}, {"Data", inv.Game.DataRoot},
		{"MO2", inv.Game.MO2Root}, {"Profile", inv.Game.ProfileRoot}, {"Project", inv.Game.ProjectRoot}, {"ModOpsData", inv.Game.ModOpsDataRoot},
	} {
		fmt.Fprintf(&b, "- %s: `%s`\n", pair[0], pair[1])
	}
	if len(inv.Game.Tools) > 0 {
		keys := make([]string, 0, len(inv.Game.Tools))
		for key := range inv.Game.Tools {
			keys = append(keys, key)
		}
		sort.Strings(keys)
		for _, key := range keys {
			fmt.Fprintf(&b, "- Tool %s: `%s`\n", key, inv.Game.Tools[key])
		}
	}
	b.WriteString("\n## Providers\n\n")
	for _, p := range inv.Providers {
		fmt.Fprintf(&b, "- **%s** (`%s`): available=%v, local=%v, cloud=%v, transport=%s, automatic=%v\n", p.Name, p.ID, p.Available, p.Local, p.Cloud, p.Transport, p.AutomaticInvocation)
	}
	b.WriteString("\n## Models\n\n")
	if len(inv.Models) == 0 {
		b.WriteString("No model was conclusively discovered. Deterministic mode remains available.\n")
	}
	for _, m := range inv.Models {
		fmt.Fprintf(&b, "- `%s` via `%s`: local=%v, available=%v, roles=%s\n", m.ID, m.ProviderID, m.Local, m.Available, strings.Join(m.Roles, ", "))
	}
	b.WriteString("\n## Recommended routing\n\n")
	fmt.Fprintf(&b, "Default mode: `%s`\n\n", inv.Routing.DefaultMode)
	for _, a := range inv.Routing.RoleAssignments {
		fmt.Fprintf(&b, "- %s → %s / %s (%s)\n", a.Role, a.ProviderID, a.ModelID, a.Mode)
	}
	b.WriteString("\n## Safety\n\n- Discovery probes loopback endpoints only.\n- Credential values are never read or emitted.\n- Cloud interfaces are detected but never invoked automatically.\n- No AI is required for deterministic execution.\n- No MO2, Skyrim, Profile, current.json, Checkpoint, Baseline, or model file is modified.\n")
	if len(inv.Problems) > 0 {
		b.WriteString("\n## Problems / unresolved paths\n\n")
		for _, problem := range inv.Problems {
			fmt.Fprintf(&b, "- %s\n", problem)
		}
	}
	return b.String()
}

func sanitizeID(value string) string {
	value = strings.ToLower(strings.TrimSpace(value))
	var b strings.Builder
	for _, r := range value {
		if (r >= 'a' && r <= 'z') || (r >= '0' && r <= '9') || r == '-' || r == '_' {
			b.WriteRune(r)
		} else {
			b.WriteByte('-')
		}
	}
	out := strings.Trim(b.String(), "-")
	if out == "" {
		return "model"
	}
	if len(out) > 64 {
		out = out[:64]
	}
	return out
}

func LoadInventory(path string) (Inventory, error) {
	var inv Inventory
	data, err := os.ReadFile(path)
	if err != nil {
		return inv, err
	}
	if err := jsonx.DecodeOneUnique(data, &inv, true, true); err != nil {
		return inv, err
	}
	if inv.SchemaVersion != InventorySchema {
		return inv, fmt.Errorf("inventory schema mismatch")
	}
	return inv, nil
}
