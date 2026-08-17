package discovery

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

func TestBuildRoutingLocalPreferredAndNoAIFallback(t *testing.T) {
	providers := []Provider{
		{ID: "deterministic-core", Available: true, Local: true},
		{ID: "local-llama-cpp", Available: true, Local: true},
		{ID: "anthropic-claude-code", Available: true, Cloud: true},
	}
	models := []Model{
		{ID: "Qwen3.8-27B", ProviderID: "local-llama-cpp", Local: true, Available: true},
		{ID: "Ornith-1.0-35B", ProviderID: "local-llama-cpp", Local: true, Available: true},
		{ID: "gpt-oss-20b", ProviderID: "local-llama-cpp", Local: true, Available: true},
	}
	r := BuildRouting(providers, models, nil)
	if r.DefaultMode != "LOCAL_FIRST_OFFLINE" || !r.NoAIIndependent || !r.LocalOnlyIndependent || !r.CloudOptional || r.CloudAutomaticInvocation {
		t.Fatalf("unexpected routing: %+v", r)
	}
	roles := map[string]string{}
	for _, a := range r.RoleAssignments {
		roles[a.Role] = a.ModelID
	}
	if roles["SUPERVISOR_PLANNER"] != "Qwen3.8-27B" {
		t.Fatalf("Qwen not assigned supervisor: %+v", roles)
	}
	if roles["EXECUTION_REVIEWER"] != "Ornith-1.0-35B" {
		t.Fatalf("Ornith not assigned executor reviewer: %+v", roles)
	}
	if roles["INDEPENDENT_REVIEWER"] != "gpt-oss-20b" {
		t.Fatalf("gpt-oss not assigned independent reviewer: %+v", roles)
	}
}

func TestGameDiscoveryUsesExplicitFixture(t *testing.T) {
	root := t.TempDir()
	workspace := filepath.Join(root, "Skyrim")
	mo2 := filepath.Join(workspace, "MO2")
	profile := filepath.Join(mo2, "profiles", "Skyrim CHT BFCO")
	game := filepath.Join(root, "SteamLibrary", "steamapps", "common", "Skyrim Special Edition")
	project := filepath.Join(workspace, "Skyrim-CHT-BFCO-Mega-Codex-v3")
	for _, path := range []string{profile, filepath.Join(game, "Data"), filepath.Join(project, "state"), filepath.Join(workspace, "ModOpsData")} {
		if err := os.MkdirAll(path, 0o755); err != nil {
			t.Fatal(err)
		}
	}
	for _, path := range []string{filepath.Join(mo2, "ModOrganizer.exe"), filepath.Join(game, "SkyrimSE.exe"), filepath.Join(project, "state", "current.json")} {
		if err := os.WriteFile(path, []byte("x"), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.WriteFile(filepath.Join(mo2, "ModOrganizer.ini"), []byte("selected_profile=Skyrim CHT BFCO\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	t.Setenv("MODOPS_WORKSPACE", workspace)
	t.Setenv("MODOPS_GAME_ROOT", game)
	t.Setenv("MODOPS_MO2_ROOT", mo2)
	t.Setenv("MODOPS_PROJECT_ROOT", project)
	t.Setenv("MODOPS_DATA_ROOT", filepath.Join(workspace, "ModOpsData"))
	inv := Discover(Options{ProbeLoopback: false, MaxModelFiles: 1, MaxFilesPerModelRoot: 10})
	if !samePath(inv.Game.GameRoot, game) || !samePath(inv.Game.MO2Root, mo2) || !samePath(inv.Game.ProfileRoot, profile) || !samePath(inv.Game.ProjectRoot, project) {
		t.Fatalf("unexpected environment: %+v", inv.Game)
	}
	if !inv.Game.IdentityComplete || !inv.DeterministicReady || inv.CloudCallsMade {
		t.Fatalf("safety/identity mismatch: %+v", inv)
	}
}

func TestParseModelListOpenAI(t *testing.T) {
	data, _ := json.Marshal(map[string]any{"data": []any{map[string]any{"id": "ornith-35b"}, map[string]any{"id": "qwen3.8-27b"}}})
	models, err := parseModelList(data)
	if err != nil || len(models) != 2 || models[0] != "ornith-35b" || models[1] != "qwen3.8-27b" {
		t.Fatalf("unexpected models: %#v err=%v", models, err)
	}
}

func TestParseModelListOllama(t *testing.T) {
	models, err := parseModelList([]byte(`{"models":[{"name":"qwen3.8:27b","model":"qwen3.8:27b"}]}`))
	if err != nil || len(models) != 1 || models[0] != "qwen3.8:27b" {
		t.Fatalf("unexpected Ollama models: %#v err=%v", models, err)
	}
}

func TestParseModelListRejectsRecursiveLookalike(t *testing.T) {
	if _, err := parseModelList([]byte(`{"meta":{"id":"fake-model"}}`)); err == nil {
		t.Fatal("recursive metadata lookalike must be rejected")
	}
}

func TestParseModelListRejectsDuplicateIdentity(t *testing.T) {
	if _, err := parseModelList([]byte(`{"data":[{"id":"Qwen"},{"id":"qwen"}]}`)); err == nil {
		t.Fatal("case-folded duplicate model identities must be rejected")
	}
}

func TestCouncilTemplateNeverAutoInvokesCloud(t *testing.T) {
	inv := Inventory{Routing: RoutingRecommendation{DefaultMode: "LOCAL_FIRST_OFFLINE", MaxParallel: 1, RoleAssignments: []RoleAssignment{{Role: "EXECUTION_REVIEWER", ProviderID: "local-llama-cpp", ModelID: "ornith-35b"}}}}
	template := BuildCouncilTemplate(inv)
	if template["cloud_automatic_invocation"].(bool) {
		t.Fatalf("template must never auto-invoke cloud models: %#v", template)
	}
}

func TestDiscoverEmitsEmptyArraysInsteadOfNull(t *testing.T) {
	t.Setenv("HOME", t.TempDir())
	inv := Discover(Options{ProbeLoopback: false, MaxModelFiles: 1, MaxFilesPerModelRoot: 1, MaxScanDepth: 1})
	if inv.Providers == nil || inv.Models == nil || inv.Endpoints == nil {
		t.Fatalf("inventory arrays must never be nil: providers=%v models=%v endpoints=%v", inv.Providers == nil, inv.Models == nil, inv.Endpoints == nil)
	}
	b, err := json.Marshal(inv)
	if err != nil {
		t.Fatal(err)
	}
	for _, forbidden := range []string{`"providers":null`, `"models":null`, `"local_endpoints":null`} {
		if bytes.Contains(b, []byte(forbidden)) {
			t.Fatalf("inventory emitted null array: %s", forbidden)
		}
	}
}

func TestNormalizeQSettingsByteArrayProfile(t *testing.T) {
	got, status := normalizeQSettingsString(`@ByteArray(Skyrim CHT BFCO)`)
	if got != "Skyrim CHT BFCO" || status != "QT_QBYTEARRAY_DECODED" {
		t.Fatalf("unexpected normalization: %q %q", got, status)
	}
}

func TestUniqueModelsMergesRoutesByCanonicalIdentity(t *testing.T) {
	models := uniqueModels([]Model{
		{ID: "Qwen3.8-27B-Q4_K_M", ProviderID: "local-llama-cpp", Local: true, Available: true, Endpoint: "http://127.0.0.1:8080/v1/chat/completions", DiscoverySource: "LOOPBACK_ENDPOINT"},
		{ID: "llama.cpp/Qwen3.8-27B-Q4_K_M", ProviderID: "opencode-cli", Local: true, Available: true, DiscoverySource: "OPENCODE_CONFIG"},
		{ID: "Qwen3.8-27B-Q4_K_M", ProviderID: "local-model-file", Local: true, Available: true, Path: `E:\AI\Qwen3.8-27B-Q4_K_M.gguf`, DiscoverySource: "BOUNDED_MODEL_ROOT_SCAN"},
	})
	if len(models) != 1 {
		t.Fatalf("expected one unique identity, got %#v", models)
	}
	if models[0].CanonicalID != "qwen3-8-27b-q4-k-m" || len(models[0].SourceRefs) != 3 {
		t.Fatalf("unexpected merged model: %+v", models[0])
	}
}

func TestBuildRoutingUsesTwoOfThreeDiversityQuorum(t *testing.T) {
	models := []Model{
		{ID: "Qwen3.8-27B", CanonicalID: "qwen3-8-27b", ProviderID: "local-llama-cpp", Local: true, Available: true},
		{ID: "Ornith-1.0-35B", CanonicalID: "ornith-1-0-35b", ProviderID: "local-llama-cpp", Local: true, Available: true},
		{ID: "gpt-oss-20b", CanonicalID: "gpt-oss-20b", ProviderID: "local-llama-cpp", Local: true, Available: true},
	}
	r := BuildRouting(nil, models, nil)
	if r.UniqueLocalModels != 3 || r.MinimumAdvisoryReceipts != 3 || r.MinimumAdvisoryAgreement != 2 || r.QuorumPolicy != "DIVERSITY_AWARE_MAJORITY" {
		t.Fatalf("unexpected quorum: %+v", r)
	}
}

func TestCouncilTemplateLegacyBoundsMatchDiversityQuorum(t *testing.T) {
	inv := Inventory{Providers: []Provider{{ID: "local-llama-cpp", Local: true, Available: true}}, Endpoints: []Endpoint{{ID: "llama", Provider: "local-llama-cpp", Reachable: true, ChatCompletionsURL: "http://127.0.0.1:8080/v1/chat/completions"}}, Routing: RoutingRecommendation{DefaultMode: "LOCAL_FIRST_OFFLINE", MaxParallel: 1, MinimumAdvisoryReceipts: 3, MinimumAdvisoryAgreement: 2, UniqueLocalModels: 3, RoleAssignments: []RoleAssignment{
		{Role: "SUPERVISOR_PLANNER", ProviderID: "local-llama-cpp", ModelID: "qwen", ModelIdentity: "qwen", Mode: "LOCAL_ADVISORY"},
		{Role: "EXECUTION_REVIEWER", ProviderID: "local-llama-cpp", ModelID: "ornith", ModelIdentity: "ornith", Mode: "LOCAL_ADVISORY"},
		{Role: "INDEPENDENT_REVIEWER", ProviderID: "local-llama-cpp", ModelID: "gpt-oss", ModelIdentity: "gpt-oss", Mode: "LOCAL_ADVISORY"},
	}}}
	template := BuildCouncilTemplate(inv)
	if template["minimum_receipts"] != 4 || template["minimum_agreement"] != 3 {
		t.Fatalf("legacy total bounds must include deterministic core plus advisory quorum: %#v", template)
	}
}
