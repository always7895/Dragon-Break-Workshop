package discovery

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"runtime"
	"sort"
	"strconv"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/adapter"
	"skyrimmodops/supervisor/internal/buildinfo"
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/netx"
)

const (
	defaultMaxModelFiles        = 2048
	defaultMaxFilesPerModelRoot = 10000
	defaultMaxScanDepth         = 7
	defaultProbeTimeoutMillis   = 700
	maxVersionOutput            = 64 * 1024
	maxConfigBytes              = 4 * 1024 * 1024
)

var vdfPathPattern = regexp.MustCompile(`(?i)"path"\s+"([^"]+)"`)

func Discover(opts Options) Inventory {
	opts = normalizeOptions(opts)
	hostname, _ := os.Hostname()
	home, _ := os.UserHomeDir()
	inv := Inventory{
		SchemaVersion: InventorySchema,
		Version:       buildinfo.Version,
		GeneratedAt:   time.Now().UTC(),
		Host: HostInfo{
			OS: runtime.GOOS, Architecture: runtime.GOARCH, Hostname: hostname, UserHome: home,
		},
		DeterministicReady: true,
		CloudCallsMade:     false,
	}
	inv.Game = discoverGameEnvironment(opts, home)
	inv.Providers = discoverProviders(opts, home)
	inv.Endpoints = discoverEndpoints(opts)
	inv.Models = discoverModels(opts, home, inv.Providers, inv.Endpoints)
	if inv.Providers == nil {
		inv.Providers = []Provider{}
	}
	if inv.Endpoints == nil {
		inv.Endpoints = []Endpoint{}
	}
	if inv.Models == nil {
		inv.Models = []Model{}
	}
	mergeEndpointModels(&inv.Providers, inv.Endpoints)
	mergeModelsIntoProviders(&inv.Providers, inv.Models)
	applyAdapterQualification(&inv.Providers, opts.PackageRoot)
	finalizeProviderReadiness(&inv.Providers)
	inv.Routing = BuildRouting(inv.Providers, inv.Models, inv.Endpoints)
	if inv.Game.GameRoot == "" {
		inv.Problems = append(inv.Problems, "Skyrim Special Edition game root was not conclusively detected")
	}
	if inv.Game.MO2Root == "" {
		inv.Problems = append(inv.Problems, "Mod Organizer 2 root was not conclusively detected")
	}
	sortInventory(&inv)
	return inv
}

func normalizeOptions(opts Options) Options {
	if opts.MaxModelFiles <= 0 {
		opts.MaxModelFiles = defaultMaxModelFiles
	}
	if opts.MaxFilesPerModelRoot <= 0 {
		opts.MaxFilesPerModelRoot = defaultMaxFilesPerModelRoot
	}
	if opts.MaxScanDepth <= 0 {
		opts.MaxScanDepth = defaultMaxScanDepth
	}
	if opts.ProbeTimeoutMillis <= 0 {
		opts.ProbeTimeoutMillis = defaultProbeTimeoutMillis
	}
	return opts
}

func discoverGameEnvironment(opts Options, home string) GameEnvironment {
	g := GameEnvironment{Tools: map[string]string{}, Paths: map[string]string{}}
	workspaceCandidates := []PathCandidate{}
	addPathCandidate(&workspaceCandidates, "WORKSPACE_ROOT", os.Getenv("MODOPS_WORKSPACE"), "ENV_MODOPS_WORKSPACE", 100, isDirectory)
	for _, hint := range opts.WorkspaceHints {
		addPathCandidate(&workspaceCandidates, "WORKSPACE_ROOT", hint, "OPTION_WORKSPACE_HINT", 90, isDirectory)
	}
	knownWorkspaces := []string{
		`E:\Modding\Skyrim`, `D:\Modding\Skyrim`, `C:\Modding\Skyrim`,
		filepath.Join(home, "Modding", "Skyrim"),
	}
	for _, path := range knownWorkspaces {
		addPathCandidate(&workspaceCandidates, "WORKSPACE_ROOT", path, "KNOWN_LAYOUT", 50, isDirectory)
	}
	if opts.PackageRoot != "" {
		for _, ancestor := range ancestors(opts.PackageRoot, 6) {
			if fileExists(filepath.Join(ancestor, "MO2", "ModOrganizer.exe")) || dirExists(filepath.Join(ancestor, "MO2")) {
				addPathCandidate(&workspaceCandidates, "WORKSPACE_ROOT", ancestor, "PACKAGE_ANCESTOR", 70, isDirectory)
			}
		}
	}
	g.WorkspaceRoot = selectBestPath(workspaceCandidates)
	g.Candidates = append(g.Candidates, workspaceCandidates...)

	steamRoots := discoverSteamRoots(home)
	g.SteamRoots = append(g.SteamRoots, steamRoots...)
	gameCandidates := []PathCandidate{}
	addPathCandidate(&gameCandidates, "GAME_ROOT", os.Getenv("MODOPS_GAME_ROOT"), "ENV_MODOPS_GAME_ROOT", 100, validSkyrimRoot)
	if g.WorkspaceRoot != "" {
		addPathCandidate(&gameCandidates, "GAME_ROOT", filepath.Join(g.WorkspaceRoot, "Skyrim Special Edition"), "WORKSPACE_SIBLING", 40, validSkyrimRoot)
	}
	for _, steamRoot := range steamRoots {
		addPathCandidate(&gameCandidates, "GAME_ROOT", filepath.Join(steamRoot, "steamapps", "common", "Skyrim Special Edition"), "STEAM_LIBRARY", 90, validSkyrimRoot)
	}
	for _, known := range []string{
		`E:\SteamLibrary\steamapps\common\Skyrim Special Edition`,
		`D:\SteamLibrary\steamapps\common\Skyrim Special Edition`,
		`C:\Program Files (x86)\Steam\steamapps\common\Skyrim Special Edition`,
		`C:\Program Files\Steam\steamapps\common\Skyrim Special Edition`,
	} {
		addPathCandidate(&gameCandidates, "GAME_ROOT", known, "KNOWN_LAYOUT", 60, validSkyrimRoot)
	}
	g.GameRoot = selectBestPath(gameCandidates)
	g.Candidates = append(g.Candidates, gameCandidates...)
	if g.GameRoot != "" {
		g.DataRoot = filepath.Join(g.GameRoot, "Data")
		g.Tools["SkyrimSE.exe"] = existingPath(filepath.Join(g.GameRoot, "SkyrimSE.exe"))
		g.Tools["skse64_loader.exe"] = existingPath(filepath.Join(g.GameRoot, "skse64_loader.exe"))
		g.Paths["game"] = g.GameRoot
		g.Paths["data"] = existingDirectory(filepath.Join(g.GameRoot, "Data"))
	}

	mo2Candidates := []PathCandidate{}
	addPathCandidate(&mo2Candidates, "MO2_ROOT", os.Getenv("MODOPS_MO2_ROOT"), "ENV_MODOPS_MO2_ROOT", 100, validMO2Root)
	if g.WorkspaceRoot != "" {
		addPathCandidate(&mo2Candidates, "MO2_ROOT", filepath.Join(g.WorkspaceRoot, "MO2"), "WORKSPACE_MO2", 95, validMO2Root)
	}
	for _, known := range []string{`E:\Modding\Skyrim\MO2`, `D:\Modding\Skyrim\MO2`, filepath.Join(home, "Modding", "Skyrim", "MO2")} {
		addPathCandidate(&mo2Candidates, "MO2_ROOT", known, "KNOWN_LAYOUT", 60, validMO2Root)
	}
	g.MO2Root = selectBestPath(mo2Candidates)
	g.Candidates = append(g.Candidates, mo2Candidates...)
	if g.MO2Root != "" {
		g.Tools["ModOrganizer.exe"] = existingPath(filepath.Join(g.MO2Root, "ModOrganizer.exe"))
		g.Tools["lootcli.exe"] = firstExisting(
			filepath.Join(g.MO2Root, "loot", "lootcli.exe"),
			filepath.Join(g.MO2Root, "lootcli.exe"),
		)
		g.Tools["libloot.dll"] = firstExisting(
			filepath.Join(g.MO2Root, "loot", "libloot.dll"),
			filepath.Join(g.MO2Root, "loot", "loot.dll"),
		)
		for _, name := range []string{"SSEEdit64.exe", "SSEEdit.exe", "xEdit64.exe", "xEdit.exe"} {
			if p := findBoundedFile(g.MO2Root, name, 5, 5000); p != "" {
				g.Tools[name] = p
			}
		}
		profileRaw, iniInfo := readMO2Profile(filepath.Join(g.MO2Root, "ModOrganizer.ini"))
		if profileRaw == "" {
			profileRaw = strings.TrimSpace(os.Getenv("MODOPS_PROFILE"))
		}
		g.SelectedProfileRaw = profileRaw
		g.SelectedProfile, g.SelectedProfileNormalization = normalizeQSettingsString(profileRaw)
		profilesRoot := filepath.Join(g.MO2Root, "profiles")
		g.Paths["profiles"] = existingDirectory(profilesRoot)
		g.Paths["mods"] = existingDirectory(filepath.Join(g.MO2Root, "mods"))
		g.Paths["downloads"] = existingDirectory(filepath.Join(g.MO2Root, "downloads"))
		g.Paths["overwrite"] = existingDirectory(filepath.Join(g.MO2Root, "overwrite"))
		g.Profiles = listSubdirectories(profilesRoot, 512)
		if g.SelectedProfile == "" && len(g.Profiles) == 1 {
			g.SelectedProfile = g.Profiles[0]
			g.SelectedProfileNormalization = "SINGLE_PROFILE_FALLBACK"
		}
		if g.SelectedProfile != "" {
			candidate := filepath.Join(profilesRoot, g.SelectedProfile)
			if dirExists(candidate) {
				g.ProfileRoot = candidate
				g.Paths["profile"] = candidate
			} else {
				g.Problems = append(g.Problems, "selected MO2 profile was normalized but the profile directory was not found: "+g.SelectedProfile)
			}
		}
		if g.GameRoot == "" && iniInfo["gamepath"] != "" && validSkyrimRoot(iniInfo["gamepath"]) {
			g.GameRoot = iniInfo["gamepath"]
			g.DataRoot = filepath.Join(g.GameRoot, "Data")
		}
	}

	projectCandidates := []PathCandidate{}
	addPathCandidate(&projectCandidates, "PROJECT_ROOT", os.Getenv("MODOPS_PROJECT_ROOT"), "ENV_MODOPS_PROJECT_ROOT", 100, validProjectRoot)
	if g.WorkspaceRoot != "" {
		for _, name := range []string{"Skyrim-CHT-BFCO-Mega-Codex-v3", "Skyrim-ModOps", "ModOps"} {
			addPathCandidate(&projectCandidates, "PROJECT_ROOT", filepath.Join(g.WorkspaceRoot, name), "WORKSPACE_PROJECT", 80, validProjectRoot)
		}
	}
	g.ProjectRoot = selectBestPath(projectCandidates)
	g.Candidates = append(g.Candidates, projectCandidates...)
	dataCandidates := []PathCandidate{}
	addPathCandidate(&dataCandidates, "MODOPS_DATA_ROOT", os.Getenv("MODOPS_DATA_ROOT"), "ENV_MODOPS_DATA_ROOT", 100, isDirectory)
	if g.WorkspaceRoot != "" {
		addPathCandidate(&dataCandidates, "MODOPS_DATA_ROOT", filepath.Join(g.WorkspaceRoot, "ModOpsData"), "WORKSPACE_MODOPS_DATA", 90, isDirectory)
	}
	g.ModOpsDataRoot = selectBestPath(dataCandidates)
	g.Candidates = append(g.Candidates, dataCandidates...)

	g.IdentityComplete = g.GameRoot != "" && g.MO2Root != "" && g.ProfileRoot != "" && g.SelectedProfile != ""
	for key, value := range g.Paths {
		if value == "" {
			delete(g.Paths, key)
		}
	}
	for key, value := range g.Tools {
		if value == "" {
			delete(g.Tools, key)
		}
	}
	markSelectedCandidates(g.Candidates, map[string]string{
		"WORKSPACE_ROOT":   g.WorkspaceRoot,
		"GAME_ROOT":        g.GameRoot,
		"MO2_ROOT":         g.MO2Root,
		"PROJECT_ROOT":     g.ProjectRoot,
		"MODOPS_DATA_ROOT": g.ModOpsDataRoot,
	})
	return g
}

func discoverProviders(opts Options, home string) []Provider {
	providers := []Provider{{
		ID: "deterministic-core", Name: "Skyrim ModOps Deterministic Core", Class: "DETERMINISTIC", Transport: "BUILTIN",
		Local: true, Available: true, Catalogued: true, Installed: true, Reachable: true, AdapterValidated: true, ExplicitlyEnabled: true, ReadinessState: "ADAPTER_VALIDATED",
		AutomaticInvocation: true,
		Capabilities:        []string{"SUPERVISOR", "EXECUTOR", "AUTOMATED_TEST", "READ_ONLY_REVIEWER", "NO_AI_OPERATION"},
		DiscoverySource:     "BUILTIN",
	}}
	catalog := []providerCatalogEntry{
		{ID: "local-llama-cpp", Name: "llama.cpp", Class: "LOCAL_RUNTIME", Transport: "OPENAI_COMPAT_LOCAL", Local: true, Executables: []string{"llama-server", "llama-server.exe", "llama-cli", "llama-cli.exe", "server.exe", "main.exe"}, VersionArgs: [][]string{{"--version"}, {"-h"}}, Capabilities: []string{"LOCAL_MODEL_HOST", "OPENAI_COMPAT", "MULTI_MODEL_SEQUENTIAL"}},
		{ID: "local-ollama", Name: "Ollama", Class: "LOCAL_RUNTIME", Transport: "OPENAI_COMPAT_LOCAL", Local: true, Executables: []string{"ollama", "ollama.exe"}, VersionArgs: [][]string{{"--version"}}, Capabilities: []string{"LOCAL_MODEL_HOST", "OPENAI_COMPAT"}},
		{ID: "local-lm-studio", Name: "LM Studio", Class: "LOCAL_RUNTIME", Transport: "OPENAI_COMPAT_LOCAL", Local: true, Executables: []string{"lms", "lms.exe"}, VersionArgs: [][]string{{"--version"}}, Capabilities: []string{"LOCAL_MODEL_HOST", "OPENAI_COMPAT"}},
		{ID: "opencode-cli", Name: "OpenCode", Class: "HYBRID_CLI", Transport: "EXTERNAL_CLI_JSON", Local: true, Cloud: true, Executables: []string{"opencode", "opencode.exe", "opencode.cmd"}, VersionArgs: [][]string{{"--version"}, {"version"}}, Capabilities: []string{"MULTI_PROVIDER_ROUTER", "LOCAL_MODELS", "CLOUD_MODELS", "SUBAGENTS"}},
		{ID: "openai-codex-cli", Name: "OpenAI Codex CLI", Class: "CLOUD_CLI", Transport: "EXTERNAL_CLI_JSON", Cloud: true, Executables: []string{"codex", "codex.exe", "codex.cmd"}, VersionArgs: [][]string{{"--version"}, {"version"}}, CredentialEnv: []string{"OPENAI_API_KEY"}, Capabilities: []string{"CLOUD_CODING_AGENT", "EXCEPTION_ARBITRATION"}},
		{ID: "anthropic-claude-code", Name: "Anthropic Claude Code", Class: "CLOUD_CLI", Transport: "EXTERNAL_CLI_JSON", Cloud: true, Executables: []string{"claude", "claude.exe", "claude.cmd"}, VersionArgs: [][]string{{"--version"}, {"version"}}, CredentialEnv: []string{"ANTHROPIC_API_KEY"}, Capabilities: []string{"CLOUD_CODING_AGENT", "READ_ONLY_REVIEWER", "EXCEPTION_ARBITRATION"}},
		{ID: "google-gemini-cli", Name: "Google Gemini CLI", Class: "CLOUD_CLI", Transport: "EXTERNAL_CLI_JSON", Cloud: true, Executables: []string{"gemini", "gemini.exe", "gemini.cmd"}, VersionArgs: [][]string{{"--version"}, {"version"}}, CredentialEnv: []string{"GEMINI_API_KEY", "GOOGLE_API_KEY"}, Capabilities: []string{"CLOUD_CODING_AGENT", "READ_ONLY_REVIEWER", "EXCEPTION_ARBITRATION"}},
		{ID: "google-antigravity-cli", Name: "Google Antigravity CLI", Class: "CLOUD_CLI", Transport: "EXTERNAL_CLI_JSON", Cloud: true, Executables: []string{"antigravity", "antigravity.exe", "antigravity.cmd"}, VersionArgs: [][]string{{"--version"}, {"version"}}, CredentialEnv: []string{"GOOGLE_API_KEY", "GOOGLE_CLOUD_PROJECT", "GOOGLE_APPLICATION_CREDENTIALS"}, Capabilities: []string{"CLOUD_CODING_AGENT", "READ_ONLY_REVIEWER", "EXCEPTION_ARBITRATION"}},
		{ID: "github-copilot-cli", Name: "GitHub Copilot CLI", Class: "CLOUD_CLI", Transport: "EXTERNAL_CLI_JSON", Cloud: true, Executables: []string{"copilot", "copilot.exe", "copilot.cmd", "gh"}, VersionArgs: [][]string{{"--version"}, {"version"}}, CredentialEnv: []string{"GITHUB_TOKEN", "GH_TOKEN"}, Capabilities: []string{"CLOUD_CODING_AGENT", "GITHUB_CONTEXT", "EXCEPTION_ARBITRATION"}},
	}
	for _, entry := range catalog {
		p := Provider{
			ID: entry.ID, Name: entry.Name, Class: entry.Class, Transport: entry.Transport, Local: entry.Local, Cloud: entry.Cloud,
			Catalogued: true, AutomaticInvocation: false, Capabilities: append([]string(nil), entry.Capabilities...), CredentialMaterialRead: false,
		}
		p.Executable = findExecutable(entry.Executables, home)
		if p.Executable != "" {
			p.Available = true
			p.Installed = true
			p.DiscoverySource = "PATH_OR_KNOWN_LOCATION"
			if h, err := hashx.File(p.Executable); err == nil {
				p.ExecutableSHA256 = h
			} else {
				p.Problems = append(p.Problems, "executable SHA-256 failed: "+err.Error())
			}
			p.Version = probeVersion(p.Executable, entry.VersionArgs, opts.ProbeTimeoutMillis)
			if opts.ProbeCLIHelp {
				help := probeVersion(p.Executable, [][]string{{"--help"}, {"help"}}, opts.ProbeTimeoutMillis)
				p.TemplateValidated = help != ""
				if help != "" {
					p.Metadata = map[string]string{"help_probe_sha256": hashx.Bytes([]byte(help))}
				}
			}
		}
		for _, envName := range entry.CredentialEnv {
			if _, ok := os.LookupEnv(envName); ok {
				p.CredentialHints = append(p.CredentialHints, envName+"=PRESENT")
				p.AuthContextPresent = true
			}
		}
		p.ConfigPaths = existingConfigPaths(entry.ID, home)
		providers = append(providers, p)
	}
	providers = append(providers, discoverAPIProviders()...)
	return providers
}

type providerCatalogEntry struct {
	ID            string
	Name          string
	Class         string
	Transport     string
	Local         bool
	Cloud         bool
	Executables   []string
	VersionArgs   [][]string
	CredentialEnv []string
	Capabilities  []string
}

func discoverAPIProviders() []Provider {
	defs := []struct {
		id, name string
		envs     []string
	}{
		{"openai-api", "OpenAI API", []string{"OPENAI_API_KEY"}},
		{"anthropic-api", "Anthropic API", []string{"ANTHROPIC_API_KEY"}},
		{"google-gemini-api", "Google Gemini API", []string{"GEMINI_API_KEY", "GOOGLE_API_KEY"}},
		{"openrouter-api", "OpenRouter API", []string{"OPENROUTER_API_KEY"}},
		{"azure-openai-api", "Azure OpenAI API", []string{"AZURE_OPENAI_API_KEY", "AZURE_OPENAI_ENDPOINT"}},
		{"aws-bedrock", "AWS Bedrock", []string{"AWS_PROFILE", "AWS_ACCESS_KEY_ID"}},
		{"deepseek-api", "DeepSeek API", []string{"DEEPSEEK_API_KEY"}},
		{"mistral-api", "Mistral API", []string{"MISTRAL_API_KEY"}},
		{"xai-api", "xAI API", []string{"XAI_API_KEY"}},
		{"groq-api", "Groq API", []string{"GROQ_API_KEY"}},
		{"cohere-api", "Cohere API", []string{"COHERE_API_KEY"}},
		{"vertex-ai", "Google Vertex AI", []string{"GOOGLE_APPLICATION_CREDENTIALS", "GOOGLE_CLOUD_PROJECT"}},
	}
	out := make([]Provider, 0, len(defs))
	for _, def := range defs {
		p := Provider{ID: def.id, Name: def.name, Class: "CLOUD_API", Transport: "HTTP_API", Cloud: true, Catalogued: true, AutomaticInvocation: false, CredentialMaterialRead: false, Capabilities: []string{"CLOUD_MODEL_API", "EXCEPTION_ARBITRATION"}, DiscoverySource: "ENVIRONMENT_HINTS_ONLY"}
		for _, env := range def.envs {
			if _, ok := os.LookupEnv(env); ok {
				p.Available = true
				p.AuthContextPresent = true
				p.CredentialHints = append(p.CredentialHints, env+"=PRESENT")
			}
		}
		out = append(out, p)
	}
	return out
}

func discoverEndpoints(opts Options) []Endpoint {
	type endpointDef struct {
		id, provider, discoveryURL, inferenceBaseURL, chatURL, nativeURL string
	}
	defs := []endpointDef{
		{"llama-cpp-8080", "local-llama-cpp", "http://127.0.0.1:8080/v1/models", "http://127.0.0.1:8080/v1", "http://127.0.0.1:8080/v1/chat/completions", ""},
		{"llama-cpp-8023", "local-llama-cpp", "http://127.0.0.1:8023/v1/models", "http://127.0.0.1:8023/v1", "http://127.0.0.1:8023/v1/chat/completions", ""},
		{"lm-studio-1234", "local-lm-studio", "http://127.0.0.1:1234/v1/models", "http://127.0.0.1:1234/v1", "http://127.0.0.1:1234/v1/chat/completions", ""},
		{"ollama-openai", "local-ollama", "http://127.0.0.1:11434/v1/models", "http://127.0.0.1:11434/v1", "http://127.0.0.1:11434/v1/chat/completions", "http://127.0.0.1:11434/api/tags"},
	}
	out := make([]Endpoint, 0, len(defs))
	for _, def := range defs {
		e := Endpoint{
			ID: def.id, URL: def.discoveryURL, DiscoveryURL: def.discoveryURL,
			InferenceBaseURL: def.inferenceBaseURL, ChatCompletionsURL: def.chatURL, NativeURL: def.nativeURL,
			Provider: def.provider, Loopback: true, Status: "NOT_PROBED",
		}
		if opts.ProbeLoopback {
			models, status, err := probeModelsEndpoint(def.discoveryURL, opts.ProbeTimeoutMillis)
			e.Status = status
			if err != nil && def.nativeURL != "" {
				models, status, err = probeModelsEndpoint(def.nativeURL, opts.ProbeTimeoutMillis)
				e.Status = status
			}
			if err != nil {
				e.Problems = append(e.Problems, err.Error())
			} else {
				e.Reachable = true
				e.Models = models
			}
		}
		out = append(out, e)
	}
	return out
}

func discoverModels(opts Options, home string, providers []Provider, endpoints []Endpoint) []Model {
	var models []Model
	seen := map[string]bool{}
	for _, endpoint := range endpoints {
		for _, id := range endpoint.Models {
			key := strings.ToLower(endpoint.Provider + "|" + id)
			if seen[key] {
				continue
			}
			seen[key] = true
			canonical := canonicalModelIdentity(id)
			models = append(models, Model{
				ID: id, CanonicalID: canonical, DisplayName: id, ProviderID: endpoint.Provider, ProviderIDs: []string{endpoint.Provider},
				Local: true, Endpoint: endpoint.ChatCompletionsURL, Endpoints: []string{endpoint.ChatCompletionsURL},
				Roles: inferRoles(id), Available: endpoint.Reachable, DiscoverySource: "LOOPBACK_ENDPOINT",
				SourceRefs: []ModelSourceRef{{Source: "LOOPBACK_ENDPOINT", ProviderID: endpoint.Provider, RouteID: endpoint.ID, Endpoint: endpoint.ChatCompletionsURL, OriginalID: id}},
			})
		}
	}
	roots := modelRoots(opts.ModelRootHints, home)
	count := 0
	for _, root := range roots {
		if count >= opts.MaxModelFiles || !dirExists(root) {
			continue
		}
		visited := 0
		rootDepth := pathDepth(root)
		_ = filepath.Walk(root, func(path string, info os.FileInfo, err error) error {
			if err != nil || info == nil {
				return nil
			}
			if path == root {
				return nil
			}
			if pathDepth(path)-rootDepth > opts.MaxScanDepth {
				if info.IsDir() {
					return filepath.SkipDir
				}
				return nil
			}
			visited++
			if visited > opts.MaxFilesPerModelRoot {
				return filepath.SkipDir
			}
			if info.IsDir() || count >= opts.MaxModelFiles {
				return nil
			}
			ext := strings.ToLower(filepath.Ext(info.Name()))
			if ext != ".gguf" && ext != ".safetensors" && ext != ".bin" {
				return nil
			}
			name := strings.TrimSuffix(info.Name(), filepath.Ext(info.Name()))
			providerID := "local-model-file"
			key := strings.ToLower(providerID + "|" + path)
			if seen[key] {
				return nil
			}
			seen[key] = true
			model := Model{
				ID: name, CanonicalID: canonicalModelIdentity(name), DisplayName: name, ProviderID: providerID, ProviderIDs: []string{providerID},
				Local: true, Path: path, Paths: []string{path}, SizeBytes: info.Size(), Format: strings.TrimPrefix(ext, "."),
				Roles: inferRoles(name), Available: true, DiscoverySource: "BOUNDED_MODEL_ROOT_SCAN",
				SourceRefs: []ModelSourceRef{{Source: "BOUNDED_MODEL_ROOT_SCAN", ProviderID: providerID, Path: path, OriginalID: name}},
			}
			if opts.HashModelFiles {
				if h, err := hashx.File(path); err == nil {
					model.SHA256 = h
				}
			}
			models = append(models, model)
			count++
			return nil
		})
	}
	models = append(models, discoverOpenCodeModels(home)...)
	return uniqueModels(models)
}

func discoverOpenCodeModels(home string) []Model {
	paths := existingConfigPaths("opencode-cli", home)
	var out []Model
	seen := map[string]bool{}
	for _, path := range paths {
		data, err := os.ReadFile(path)
		if err != nil || len(data) > maxConfigBytes {
			continue
		}
		var root any
		if json.Unmarshal(data, &root) != nil {
			continue
		}
		walkJSONStrings(root, func(key, value string) {
			lk := strings.ToLower(key)
			if lk != "model" && lk != "name" && !strings.Contains(lk, "model") {
				return
			}
			value = strings.TrimSpace(value)
			if len(value) < 3 || len(value) > 200 || strings.ContainsAny(value, "\r\n") {
				return
			}
			if !looksLikeModelID(value) {
				return
			}
			keyID := strings.ToLower(value)
			if seen[keyID] {
				return
			}
			seen[keyID] = true
			out = append(out, Model{
				ID: value, CanonicalID: canonicalModelIdentity(value), DisplayName: value, ProviderID: "opencode-cli", ProviderIDs: []string{"opencode-cli"},
				Local: isLikelyLocalModel(value), Roles: inferRoles(value), Available: true, DiscoverySource: "OPENCODE_CONFIG",
				SourceRefs: []ModelSourceRef{{Source: "OPENCODE_CONFIG", ProviderID: "opencode-cli", ConfigPath: path, OriginalID: value}},
			})
		})
	}
	return out
}

func BuildRouting(providers []Provider, models []Model, endpoints []Endpoint) RoutingRecommendation {
	r := RoutingRecommendation{
		SchemaVersion: RoutingSchema, DefaultMode: "NO_AI_DETERMINISTIC", AvailableModes: []string{"NO_AI_DETERMINISTIC"},
		DeterministicFallback: true, NoAIIndependent: true, CloudAutomaticInvocation: false, MaxParallel: 1,
		QuorumPolicy:    "DIVERSITY_AWARE_MAJORITY",
		RoleAssignments: []RoleAssignment{{Role: "DETERMINISTIC_CORE", ProviderID: "deterministic-core", Priority: 0, Required: true, Mode: "NO_AI"}},
	}
	localModels := []Model{}
	for _, model := range models {
		if model.Local && model.Available {
			localModels = append(localModels, model)
		}
	}
	r.UniqueLocalModels = len(localModels)
	switch {
	case len(localModels) >= 3:
		r.MinimumAdvisoryReceipts = 3
		r.MinimumAdvisoryAgreement = 2
	case len(localModels) == 2:
		r.MinimumAdvisoryReceipts = 2
		r.MinimumAdvisoryAgreement = 2
	case len(localModels) == 1:
		r.MinimumAdvisoryReceipts = 1
		r.MinimumAdvisoryAgreement = 1
	}
	if len(localModels) > 0 {
		r.DefaultMode = "LOCAL_FIRST_OFFLINE"
		r.AvailableModes = append(r.AvailableModes, "LOCAL_ONLY", "LOCAL_FIRST_OFFLINE")
		r.LocalOnlyIndependent = true
		assignLocalRoles(&r, localModels)
		r.Reasons = append(r.Reasons, fmt.Sprintf("%d unique local model identity/identities discovered", len(localModels)))
	} else {
		r.Reasons = append(r.Reasons, "no local model route was proven; deterministic core remains fully operational")
	}
	cloudCount := 0
	for _, p := range providers {
		if p.Cloud && (p.Available || p.Installed || p.AuthContextPresent || p.AdapterValidated || p.ExplicitlyEnabled) {
			cloudCount++
		}
	}
	if cloudCount > 0 {
		r.AvailableModes = append(r.AvailableModes, "HYBRID_EXPLICIT_CLOUD", "CLOUD_EXCEPTION_ARBITRATION")
		r.CloudOptional = true
		r.Reasons = append(r.Reasons, fmt.Sprintf("%d cloud provider interface(s) have installed/auth/adapter context; automatic invocation remains disabled", cloudCount))
	}
	r.AvailableModes = uniqueSorted(r.AvailableModes)
	return r
}

func assignLocalRoles(r *RoutingRecommendation, models []Model) {
	type scored struct {
		model Model
		score int
	}
	roles := []string{"SUPERVISOR_PLANNER", "EXECUTION_REVIEWER", "INDEPENDENT_REVIEWER"}
	used := map[string]bool{}
	for _, role := range roles {
		var candidates []scored
		for _, model := range models {
			candidates = append(candidates, scored{model: model, score: roleScore(model, role)})
		}
		sort.Slice(candidates, func(i, j int) bool {
			if candidates[i].score == candidates[j].score {
				return candidates[i].model.CanonicalID < candidates[j].model.CanonicalID
			}
			return candidates[i].score > candidates[j].score
		})
		var best *scored
		for i := range candidates {
			identity := candidates[i].model.CanonicalID
			if identity == "" {
				identity = canonicalModelIdentity(candidates[i].model.ID)
			}
			if !used[identity] {
				best = &candidates[i]
				break
			}
		}
		if best == nil && len(candidates) > 0 {
			best = &candidates[0]
		}
		if best != nil && best.score > 0 {
			identity := best.model.CanonicalID
			if identity == "" {
				identity = canonicalModelIdentity(best.model.ID)
			}
			used[identity] = true
			r.RoleAssignments = append(r.RoleAssignments, RoleAssignment{
				Role: role, ProviderID: best.model.ProviderID, ModelID: best.model.ID, ModelIdentity: identity,
				Priority: len(r.RoleAssignments), Required: false, Mode: "LOCAL_ADVISORY", Reason: roleReason(best.model, role),
			})
		}
	}
}

func roleScore(m Model, role string) int {
	name := strings.ToLower(m.ID + " " + m.DisplayName)
	score := 1
	switch role {
	case "SUPERVISOR_PLANNER":
		if strings.Contains(name, "qwen") {
			score += 20
		}
		if strings.Contains(name, "coder") {
			score += 8
		}
	case "EXECUTION_REVIEWER":
		if strings.Contains(name, "ornith") {
			score += 25
		}
		if strings.Contains(name, "qwen") {
			score += 8
		}
	case "INDEPENDENT_REVIEWER":
		if strings.Contains(name, "gpt-oss") || strings.Contains(name, "gptoss") {
			score += 25
		}
		if strings.Contains(name, "ornith") {
			score += 8
		}
	case "TRANSLATION_REVIEWER":
		if strings.Contains(name, "qwen") {
			score += 20
		}
		if strings.Contains(name, "chinese") || strings.Contains(name, "zh") {
			score += 4
		}
	}
	return score
}

func roleReason(m Model, role string) string {
	return fmt.Sprintf("automatic local-first assignment for %s based on model identity %s", role, m.ID)
}

func inferRoles(name string) []string {
	lower := strings.ToLower(name)
	roles := []string{"READ_ONLY_ADVISOR"}
	if strings.Contains(lower, "qwen") {
		roles = append(roles, "SUPERVISOR_PLANNER", "TRANSLATION_REVIEWER")
	}
	if strings.Contains(lower, "ornith") {
		roles = append(roles, "EXECUTION_REVIEWER", "LOG_ANALYST")
	}
	if strings.Contains(lower, "gpt-oss") || strings.Contains(lower, "gptoss") {
		roles = append(roles, "INDEPENDENT_REVIEWER")
	}
	if strings.Contains(lower, "coder") || strings.Contains(lower, "code") {
		roles = append(roles, "CODE_REVIEWER")
	}
	return uniqueSorted(roles)
}

func probeModelsEndpoint(rawURL string, timeoutMillis int) ([]string, string, error) {
	u, err := url.Parse(rawURL)
	if err != nil {
		return nil, "INVALID_URL", err
	}
	if !isLoopbackHost(u.Hostname()) {
		return nil, "PROHIBITED_NON_LOOPBACK", errors.New("provider discovery may probe loopback endpoints only")
	}
	ctx, cancel := context.WithTimeout(context.Background(), time.Duration(timeoutMillis)*time.Millisecond)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, rawURL, nil)
	if err != nil {
		return nil, "REQUEST_FAILED", err
	}
	client := netx.NewLoopbackClient(time.Duration(timeoutMillis) * time.Millisecond)
	resp, err := client.Do(req)
	if err != nil {
		return nil, "UNREACHABLE", err
	}
	defer resp.Body.Close()
	data, err := io.ReadAll(io.LimitReader(resp.Body, 2*1024*1024))
	if err != nil {
		return nil, "READ_FAILED", err
	}
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return nil, "HTTP_" + strconv.Itoa(resp.StatusCode), fmt.Errorf("HTTP status %d", resp.StatusCode)
	}
	models, err := parseModelList(data)
	if err != nil {
		return nil, "INVALID_MODEL_CATALOG", err
	}
	return models, "REACHABLE", nil
}

// parseModelList accepts only documented model-catalog envelopes. It does not
// recursively harvest arbitrary fields named id/name/model because doing so can
// manufacture false model identities from metadata, error objects, or echoed
// request payloads. Supported shapes are OpenAI/llama.cpp {"data":[{"id":...}]},
// Ollama {"models":[{"name":...,"model":...}]}, and a bounded bare array of
// OpenAI-style entries for compatibility with small local routers.
func parseModelList(data []byte) ([]string, error) {
	if len(bytes.TrimSpace(data)) == 0 {
		return nil, errors.New("model catalog response is empty")
	}
	var raw any
	if err := jsonx.DecodeOneUnique(data, &raw, false, true); err != nil {
		return nil, fmt.Errorf("decode model catalog: %w", err)
	}

	var values []string
	switch root := raw.(type) {
	case map[string]any:
		if dataValue, ok := root["data"]; ok {
			items, ok := dataValue.([]any)
			if !ok {
				return nil, errors.New("model catalog data field is not an array")
			}
			for i, item := range items {
				entry, ok := item.(map[string]any)
				if !ok {
					return nil, fmt.Errorf("model catalog data[%d] is not an object", i)
				}
				id, ok := entry["id"].(string)
				if !ok || !looksLikeModelID(strings.TrimSpace(id)) {
					return nil, fmt.Errorf("model catalog data[%d] has no valid id", i)
				}
				values = append(values, strings.TrimSpace(id))
			}
		} else if modelsValue, ok := root["models"]; ok {
			items, ok := modelsValue.([]any)
			if !ok {
				return nil, errors.New("model catalog models field is not an array")
			}
			for i, item := range items {
				entry, ok := item.(map[string]any)
				if !ok {
					return nil, fmt.Errorf("model catalog models[%d] is not an object", i)
				}
				name, _ := entry["name"].(string)
				model, _ := entry["model"].(string)
				name = strings.TrimSpace(name)
				model = strings.TrimSpace(model)
				if name != "" && model != "" && !strings.EqualFold(name, model) && canonicalModelIdentity(name) != canonicalModelIdentity(model) {
					return nil, fmt.Errorf("model catalog models[%d] has conflicting name and model identities", i)
				}
				id := name
				if id == "" {
					id = model
				}
				if !looksLikeModelID(id) {
					return nil, fmt.Errorf("model catalog models[%d] has no valid name/model", i)
				}
				values = append(values, id)
			}
		} else {
			return nil, errors.New("model catalog has no supported data or models array")
		}
	case []any:
		for i, item := range root {
			entry, ok := item.(map[string]any)
			if !ok {
				return nil, fmt.Errorf("model catalog entry[%d] is not an object", i)
			}
			id, ok := entry["id"].(string)
			if !ok || !looksLikeModelID(strings.TrimSpace(id)) {
				return nil, fmt.Errorf("model catalog entry[%d] has no valid id", i)
			}
			values = append(values, strings.TrimSpace(id))
		}
	default:
		return nil, errors.New("model catalog root is not an object or array")
	}

	seen := map[string]string{}
	out := make([]string, 0, len(values))
	for _, value := range values {
		key := strings.ToLower(value)
		if prior, exists := seen[key]; exists {
			return nil, fmt.Errorf("model catalog contains duplicate identity %q and %q", prior, value)
		}
		seen[key] = value
		out = append(out, value)
	}
	sort.Slice(out, func(i, j int) bool { return strings.ToLower(out[i]) < strings.ToLower(out[j]) })
	return out, nil
}

func walkJSONStrings(value any, visit func(key, value string)) {
	var walk func(any)
	walk = func(v any) {
		switch typed := v.(type) {
		case map[string]any:
			for key, child := range typed {
				if s, ok := child.(string); ok {
					visit(key, s)
				}
				walk(child)
			}
		case []any:
			for _, child := range typed {
				walk(child)
			}
		}
	}
	walk(value)
}

func discoverSteamRoots(home string) []string {
	seen := map[string]bool{}
	var roots []string
	add := func(path string) {
		path = cleanExistingDir(path)
		if path == "" {
			return
		}
		key := strings.ToLower(path)
		if !seen[key] {
			seen[key] = true
			roots = append(roots, path)
		}
	}
	for _, path := range []string{
		os.Getenv("STEAM_ROOT"),
		`C:\Program Files (x86)\Steam`, `C:\Program Files\Steam`, `D:\Steam`, `E:\Steam`, `D:\SteamLibrary`, `E:\SteamLibrary`,
		filepath.Join(home, ".steam", "steam"), filepath.Join(home, ".local", "share", "Steam"),
	} {
		add(path)
	}
	seed := append([]string(nil), roots...)
	for _, root := range seed {
		data, err := os.ReadFile(filepath.Join(root, "steamapps", "libraryfolders.vdf"))
		if err != nil || len(data) > maxConfigBytes {
			continue
		}
		for _, match := range vdfPathPattern.FindAllSubmatch(data, -1) {
			if len(match) == 2 {
				path := strings.ReplaceAll(string(match[1]), `\\`, `\`)
				add(path)
			}
		}
	}
	sort.Strings(roots)
	return roots
}

func readMO2Profile(path string) (string, map[string]string) {
	out := map[string]string{}
	f, err := os.Open(path)
	if err != nil {
		return "", out
	}
	defer f.Close()
	s := bufio.NewScanner(io.LimitReader(f, maxConfigBytes))
	for s.Scan() {
		line := strings.TrimSpace(s.Text())
		if line == "" || strings.HasPrefix(line, ";") || strings.HasPrefix(line, "#") || strings.HasPrefix(line, "[") {
			continue
		}
		parts := strings.SplitN(line, "=", 2)
		if len(parts) != 2 {
			continue
		}
		key := strings.ToLower(strings.TrimSpace(parts[0]))
		value := strings.TrimSpace(parts[1])
		value = strings.Trim(value, `"`)
		out[key] = value
	}
	for _, key := range []string{"selected_profile", "selectedprofile", "profile"} {
		if out[key] != "" {
			return out[key], out
		}
	}
	return "", out
}

func normalizeQSettingsString(raw string) (string, string) {
	raw = strings.TrimSpace(strings.Trim(raw, `"`))
	if raw == "" {
		return "", "EMPTY"
	}
	const prefix = "@ByteArray("
	if !strings.HasPrefix(raw, prefix) || !strings.HasSuffix(raw, ")") {
		return raw, "PLAIN_STRING"
	}
	inner := raw[len(prefix) : len(raw)-1]
	var out strings.Builder
	for i := 0; i < len(inner); i++ {
		if inner[i] != '\\' {
			out.WriteByte(inner[i])
			continue
		}
		if i+1 >= len(inner) {
			return "", "INVALID_QBYTEARRAY_ESCAPE"
		}
		i++
		switch inner[i] {
		case '\\', '(', ')':
			out.WriteByte(inner[i])
		case 'n':
			out.WriteByte('\n')
		case 'r':
			out.WriteByte('\r')
		case 't':
			out.WriteByte('\t')
		case 'x':
			if i+2 >= len(inner) {
				return "", "INVALID_QBYTEARRAY_HEX_ESCAPE"
			}
			v, err := strconv.ParseUint(inner[i+1:i+3], 16, 8)
			if err != nil {
				return "", "INVALID_QBYTEARRAY_HEX_ESCAPE"
			}
			out.WriteByte(byte(v))
			i += 2
		default:
			// QSettings may escape punctuation with one backslash. Preserve the escaped byte.
			out.WriteByte(inner[i])
		}
	}
	value := strings.TrimSpace(out.String())
	if value == "" || strings.ContainsAny(value, "\x00\r\n") {
		return "", "INVALID_QBYTEARRAY_VALUE"
	}
	return value, "QT_QBYTEARRAY_DECODED"
}

func modelRoots(hints []string, home string) []string {
	roots := []string{}
	if raw := os.Getenv("MODOPS_MODEL_ROOTS"); raw != "" {
		roots = append(roots, filepath.SplitList(raw)...)
	}
	roots = append(roots, hints...)
	roots = append(roots,
		`E:\AI`, `D:\AI`, `E:\Models`, `D:\Models`, `D:\llama.cpp`, `E:\llama.cpp`,
		filepath.Join(home, ".cache", "huggingface", "hub"),
		filepath.Join(home, ".cache", "llama.cpp"),
		filepath.Join(home, ".lmstudio", "models"),
		filepath.Join(home, ".ollama", "models"),
		filepath.Join(home, "AppData", "Local", "LM-Studio", "models"),
	)
	seen := map[string]bool{}
	var out []string
	for _, root := range roots {
		if strings.TrimSpace(root) == "" {
			continue
		}
		abs, err := filepath.Abs(os.ExpandEnv(root))
		if err != nil {
			continue
		}
		key := strings.ToLower(filepath.Clean(abs))
		if !seen[key] {
			seen[key] = true
			out = append(out, filepath.Clean(abs))
		}
	}
	return out
}

func findExecutable(names []string, home string) string {
	for _, name := range names {
		if path, err := exec.LookPath(name); err == nil {
			if abs, err := filepath.Abs(path); err == nil {
				return abs
			}
			return path
		}
	}
	knownRoots := []string{
		`C:\Program Files`, `C:\Program Files (x86)`,
		filepath.Join(home, "AppData", "Local", "Programs"),
		filepath.Join(home, "AppData", "Roaming", "npm"),
		`D:\llama.cpp`, `E:\llama.cpp`, `D:\AI`, `E:\AI`,
	}
	for _, root := range knownRoots {
		if !dirExists(root) {
			continue
		}
		for _, name := range names {
			if path := findBoundedFile(root, name, 4, 3000); path != "" {
				return path
			}
		}
	}
	return ""
}

func probeVersion(executable string, argSets [][]string, timeoutMillis int) string {
	for _, args := range argSets {
		ctx, cancel := context.WithTimeout(context.Background(), time.Duration(timeoutMillis)*time.Millisecond)
		cmd := exec.CommandContext(ctx, executable, args...)
		var buf bytes.Buffer
		cmd.Stdout = &limitWriter{w: &buf, n: maxVersionOutput}
		cmd.Stderr = &limitWriter{w: &buf, n: maxVersionOutput}
		err := cmd.Run()
		cancel()
		text := strings.TrimSpace(buf.String())
		if text != "" && (err == nil || len(text) > 0) {
			if len(text) > 4096 {
				text = text[:4096]
			}
			return text
		}
	}
	return ""
}

type limitWriter struct {
	w io.Writer
	n int64
}

func (l *limitWriter) Write(p []byte) (int, error) {
	original := len(p)
	if l.n <= 0 {
		return original, nil
	}
	if int64(len(p)) > l.n {
		p = p[:l.n]
	}
	n, err := l.w.Write(p)
	l.n -= int64(n)
	return original, err
}

func existingConfigPaths(providerID, home string) []string {
	var candidates []string
	switch providerID {
	case "opencode-cli":
		candidates = []string{
			filepath.Join(home, ".config", "opencode", "opencode.json"),
			filepath.Join(home, ".config", "opencode", "config.json"),
			filepath.Join(home, "AppData", "Roaming", "opencode", "config.json"),
			filepath.Join(home, "AppData", "Roaming", "opencode", "opencode.json"),
		}
	case "openai-codex-cli":
		candidates = []string{filepath.Join(home, ".codex", "config.toml"), filepath.Join(home, ".codex", "auth.json")}
	case "anthropic-claude-code":
		candidates = []string{filepath.Join(home, ".claude", "settings.json"), filepath.Join(home, ".claude.json")}
	case "google-gemini-cli":
		candidates = []string{filepath.Join(home, ".gemini", "settings.json"), filepath.Join(home, ".config", "gemini", "settings.json")}
	case "google-antigravity-cli":
		candidates = []string{filepath.Join(home, ".antigravity", "settings.json"), filepath.Join(home, ".config", "antigravity", "settings.json")}
	case "github-copilot-cli":
		candidates = []string{filepath.Join(home, ".config", "github-copilot"), filepath.Join(home, ".config", "gh", "hosts.yml")}
	}
	var out []string
	for _, path := range candidates {
		if fileExists(path) || dirExists(path) {
			out = append(out, path)
		}
	}
	return out
}

func mergeEndpointModels(providers *[]Provider, endpoints []Endpoint) {
	for i := range *providers {
		p := &(*providers)[i]
		for _, e := range endpoints {
			if e.Provider == p.ID && e.Reachable {
				p.Available = true
				p.Reachable = true
				if p.Endpoint == "" {
					p.Endpoint = e.ChatCompletionsURL
					p.DiscoveryURL = e.DiscoveryURL
					p.InferenceBaseURL = e.InferenceBaseURL
					p.ChatCompletionsURL = e.ChatCompletionsURL
				}
				p.Models = append(p.Models, e.Models...)
			}
		}
		p.Models = uniqueSorted(p.Models)
	}
}

func applyAdapterQualification(providers *[]Provider, packageRoot string) {
	if strings.TrimSpace(packageRoot) == "" {
		return
	}
	catalog, err := adapter.LoadCatalog(filepath.Join(packageRoot, "config", "provider-adapters.json"))
	if err != nil {
		return
	}
	report := adapter.Qualify(catalog)
	qualified := map[string]bool{}
	for _, result := range report.Results {
		if result.Passed {
			qualified[strings.ToLower(result.ProviderID)] = true
		}
	}
	for i := range *providers {
		p := &(*providers)[i]
		if qualified[strings.ToLower(p.ID)] {
			p.AdapterValidated = true
		}
	}
}

func finalizeProviderReadiness(providers *[]Provider) {
	for i := range *providers {
		p := &(*providers)[i]
		if !p.Catalogued {
			p.Catalogued = true
		}
		p.AdapterValidated = p.AdapterValidated || p.TemplateValidated || p.Transport == "BUILTIN" || p.Transport == "DISCOVERY_ONLY"
		switch {
		case p.ExplicitlyEnabled && p.AdapterValidated:
			p.ReadinessState = "EXPLICITLY_ENABLED"
		case p.AdapterValidated:
			p.ReadinessState = "ADAPTER_VALIDATED"
		case p.AuthContextPresent:
			p.ReadinessState = "AUTH_CONTEXT_PRESENT"
		case p.Reachable:
			p.ReadinessState = "REACHABLE"
		case p.Installed:
			p.ReadinessState = "INSTALLED"
		default:
			p.ReadinessState = "CATALOGUED"
		}
		p.Available = p.Available || p.Installed || p.Reachable || p.AuthContextPresent
	}
}

func mergeModelsIntoProviders(providers *[]Provider, models []Model) {
	for i := range *providers {
		p := &(*providers)[i]
		for _, m := range models {
			if m.ProviderID == p.ID || containsFold(m.ProviderIDs, p.ID) {
				p.Models = append(p.Models, m.ID)
			}
		}
		p.Models = uniqueSorted(p.Models)
	}
	// Ensure a generic model-file provider exists when GGUF/safetensors were found.
	var modelFiles []string
	for _, m := range models {
		if m.ProviderID == "local-model-file" {
			modelFiles = append(modelFiles, m.ID)
		}
	}
	if len(modelFiles) > 0 {
		*providers = append(*providers, Provider{ID: "local-model-file", Name: "Local Model Files", Class: "LOCAL_MODEL_STORAGE", Transport: "DISCOVERY_ONLY", Local: true, Available: true, Catalogued: true, Installed: true, AdapterValidated: true, ReadinessState: "ADAPTER_VALIDATED", Models: uniqueSorted(modelFiles), AutomaticInvocation: false, CredentialMaterialRead: false, Capabilities: []string{"MODEL_STORAGE", "OFFLINE_MODELS"}, DiscoverySource: "BOUNDED_MODEL_ROOT_SCAN"})
	}
}

func sortInventory(inv *Inventory) {
	sort.Slice(inv.Providers, func(i, j int) bool { return inv.Providers[i].ID < inv.Providers[j].ID })
	sort.Slice(inv.Models, func(i, j int) bool {
		if inv.Models[i].CanonicalID == inv.Models[j].CanonicalID {
			return strings.ToLower(inv.Models[i].ID) < strings.ToLower(inv.Models[j].ID)
		}
		return inv.Models[i].CanonicalID < inv.Models[j].CanonicalID
	})
	sort.Slice(inv.Endpoints, func(i, j int) bool { return inv.Endpoints[i].ID < inv.Endpoints[j].ID })
	sort.Slice(inv.Game.Candidates, func(i, j int) bool {
		if inv.Game.Candidates[i].Kind == inv.Game.Candidates[j].Kind {
			return inv.Game.Candidates[i].Score > inv.Game.Candidates[j].Score
		}
		return inv.Game.Candidates[i].Kind < inv.Game.Candidates[j].Kind
	})
	inv.Problems = uniqueSorted(inv.Problems)
}

func addPathCandidate(dst *[]PathCandidate, kind, path, source string, score int, validate func(string) bool) {
	path = strings.TrimSpace(os.ExpandEnv(path))
	if path == "" {
		return
	}
	abs, err := filepath.Abs(path)
	if err != nil {
		return
	}
	abs = filepath.Clean(abs)
	exists := fileExists(abs) || dirExists(abs)
	validated := validate(abs)
	reason := "candidate"
	if validated {
		reason = "validated"
	} else if !exists {
		reason = "not found"
	} else {
		reason = "present but identity incomplete"
	}
	*dst = append(*dst, PathCandidate{Kind: kind, Path: abs, Source: source, Score: score, Exists: exists, Validated: validated, Reason: reason})
}

func selectBestPath(candidates []PathCandidate) string {
	bestScore := -1
	best := ""
	for _, c := range candidates {
		if !c.Validated {
			continue
		}
		if c.Score > bestScore || (c.Score == bestScore && strings.ToLower(c.Path) < strings.ToLower(best)) {
			bestScore, best = c.Score, c.Path
		}
	}
	return best
}

func markSelectedCandidates(candidates []PathCandidate, selected map[string]string) {
	for i := range candidates {
		if selected[candidates[i].Kind] != "" && samePath(candidates[i].Path, selected[candidates[i].Kind]) {
			candidates[i].Selected = true
		}
	}
}

func validSkyrimRoot(path string) bool {
	return fileExists(filepath.Join(path, "SkyrimSE.exe")) && dirExists(filepath.Join(path, "Data"))
}
func validMO2Root(path string) bool {
	return fileExists(filepath.Join(path, "ModOrganizer.exe")) && dirExists(filepath.Join(path, "profiles"))
}
func validProjectRoot(path string) bool {
	return fileExists(filepath.Join(path, "state", "current.json")) || fileExists(filepath.Join(path, "LOCKED_MANIFEST.csv"))
}
func isDirectory(path string) bool { return dirExists(path) }
func fileExists(path string) bool {
	info, err := os.Stat(path)
	return err == nil && info.Mode().IsRegular()
}
func dirExists(path string) bool { info, err := os.Stat(path); return err == nil && info.IsDir() }
func existingPath(path string) string {
	if fileExists(path) {
		if abs, err := filepath.Abs(path); err == nil {
			return abs
		}
	}
	return ""
}
func existingDirectory(path string) string {
	if dirExists(path) {
		if abs, err := filepath.Abs(path); err == nil {
			return abs
		}
	}
	return ""
}
func firstExisting(paths ...string) string {
	for _, p := range paths {
		if q := existingPath(p); q != "" {
			return q
		}
	}
	return ""
}
func cleanExistingDir(path string) string {
	if !dirExists(path) {
		return ""
	}
	abs, err := filepath.Abs(path)
	if err != nil {
		return ""
	}
	return filepath.Clean(abs)
}
func samePath(a, b string) bool {
	aa, _ := filepath.Abs(a)
	bb, _ := filepath.Abs(b)
	return strings.EqualFold(filepath.Clean(aa), filepath.Clean(bb))
}
func pathDepth(path string) int {
	clean := filepath.Clean(path)
	return len(strings.FieldsFunc(clean, func(r rune) bool { return r == '/' || r == '\\' }))
}
func ancestors(path string, max int) []string {
	abs, _ := filepath.Abs(path)
	var out []string
	for i := 0; i < max && abs != ""; i++ {
		out = append(out, abs)
		next := filepath.Dir(abs)
		if next == abs {
			break
		}
		abs = next
	}
	return out
}

func listSubdirectories(root string, max int) []string {
	entries, err := os.ReadDir(root)
	if err != nil {
		return nil
	}
	var out []string
	for _, e := range entries {
		if e.IsDir() {
			out = append(out, e.Name())
			if len(out) >= max {
				break
			}
		}
	}
	sort.Strings(out)
	return out
}

func findBoundedFile(root, base string, maxDepth, maxVisited int) string {
	if !dirExists(root) {
		return ""
	}
	visited := 0
	rootDepth := pathDepth(root)
	found := ""
	_ = filepath.Walk(root, func(path string, info os.FileInfo, err error) error {
		if err != nil || info == nil || found != "" {
			return nil
		}
		visited++
		if visited > maxVisited {
			return filepath.SkipDir
		}
		if pathDepth(path)-rootDepth > maxDepth {
			if info.IsDir() {
				return filepath.SkipDir
			}
			return nil
		}
		if !info.IsDir() && strings.EqualFold(info.Name(), base) {
			found = path
		}
		return nil
	})
	return found
}

func looksLikeModelID(value string) bool {
	lower := strings.ToLower(value)
	if strings.Contains(lower, "http://") || strings.Contains(lower, "https://") || strings.ContainsAny(value, "\r\n\t") {
		return false
	}
	markers := []string{"qwen", "ornith", "gpt", "llama", "mistral", "gemma", "deepseek", "claude", "gemini", "codex", "phi", "model"}
	for _, marker := range markers {
		if strings.Contains(lower, marker) {
			return true
		}
	}
	return strings.Contains(value, "/") || strings.Contains(lower, "-instruct") || strings.Contains(lower, "-coder")
}
func isLikelyLocalModel(value string) bool {
	lower := strings.ToLower(value)
	return strings.Contains(lower, "llama.cpp") || strings.Contains(lower, "local") || strings.Contains(lower, "ornith") || strings.Contains(lower, "qwen") || strings.Contains(lower, "gpt-oss")
}
func isLoopbackHost(host string) bool {
	if strings.EqualFold(host, "localhost") {
		return true
	}
	ip := net.ParseIP(host)
	return ip != nil && ip.IsLoopback()
}
func containsFold(values []string, want string) bool {
	for _, value := range values {
		if strings.EqualFold(value, want) {
			return true
		}
	}
	return false
}

func uniqueSorted(values []string) []string {
	seen := map[string]bool{}
	var out []string
	for _, v := range values {
		v = strings.TrimSpace(v)
		if v == "" {
			continue
		}
		key := strings.ToLower(v)
		if !seen[key] {
			seen[key] = true
			out = append(out, v)
		}
	}
	sort.Slice(out, func(i, j int) bool { return strings.ToLower(out[i]) < strings.ToLower(out[j]) })
	return out
}
func canonicalModelIdentity(value string) string {
	value = strings.TrimSpace(value)
	if value == "" {
		return ""
	}
	ext := strings.ToLower(filepath.Ext(value))
	if ext == ".gguf" || ext == ".safetensors" || ext == ".bin" {
		value = strings.TrimSuffix(value, filepath.Ext(value))
	}
	if idx := strings.LastIndex(value, "/"); idx >= 0 {
		prefix := strings.ToLower(strings.TrimSpace(value[:idx]))
		if strings.Contains(prefix, "llama") || strings.Contains(prefix, "local") || strings.Contains(prefix, "openai") || strings.Contains(prefix, "provider") {
			value = value[idx+1:]
		}
	}
	value = strings.ToLower(value)
	var b strings.Builder
	lastDash := false
	for _, r := range value {
		if (r >= 'a' && r <= 'z') || (r >= '0' && r <= '9') {
			b.WriteRune(r)
			lastDash = false
			continue
		}
		if !lastDash {
			b.WriteByte('-')
			lastDash = true
		}
	}
	return strings.Trim(b.String(), "-")
}

func uniqueModels(models []Model) []Model {
	byID := map[string]*Model{}
	order := []string{}
	for _, model := range models {
		identity := model.CanonicalID
		if identity == "" {
			identity = canonicalModelIdentity(model.ID)
		}
		if identity == "" {
			continue
		}
		model.CanonicalID = identity
		if model.ProviderID != "" {
			model.ProviderIDs = append(model.ProviderIDs, model.ProviderID)
		}
		if model.Path != "" {
			model.Paths = append(model.Paths, model.Path)
		}
		if model.Endpoint != "" {
			model.Endpoints = append(model.Endpoints, model.Endpoint)
		}
		if len(model.SourceRefs) == 0 {
			model.SourceRefs = append(model.SourceRefs, ModelSourceRef{Source: model.DiscoverySource, ProviderID: model.ProviderID, Endpoint: model.Endpoint, Path: model.Path, OriginalID: model.ID})
		}
		existing := byID[identity]
		if existing == nil {
			copy := model
			copy.ProviderIDs = uniqueSorted(copy.ProviderIDs)
			copy.Paths = uniqueSorted(copy.Paths)
			copy.Endpoints = uniqueSorted(copy.Endpoints)
			copy.Roles = uniqueSorted(copy.Roles)
			copy.SourceRefs = uniqueModelSourceRefs(copy.SourceRefs)
			byID[identity] = &copy
			order = append(order, identity)
			continue
		}
		existing.Available = existing.Available || model.Available
		existing.Local = existing.Local || model.Local
		existing.ProviderIDs = uniqueSorted(append(existing.ProviderIDs, model.ProviderIDs...))
		existing.Paths = uniqueSorted(append(existing.Paths, model.Paths...))
		existing.Endpoints = uniqueSorted(append(existing.Endpoints, model.Endpoints...))
		existing.Roles = uniqueSorted(append(existing.Roles, model.Roles...))
		existing.SourceRefs = uniqueModelSourceRefs(append(existing.SourceRefs, model.SourceRefs...))
		if existing.Endpoint == "" && model.Endpoint != "" {
			existing.Endpoint = model.Endpoint
		}
		if existing.Path == "" && model.Path != "" {
			existing.Path = model.Path
		}
		if existing.ProviderID == "local-model-file" && model.ProviderID != "" && model.ProviderID != "local-model-file" {
			existing.ProviderID = model.ProviderID
		}
		if existing.ID == "" || (model.Endpoint != "" && existing.Endpoint == model.Endpoint) {
			existing.ID = model.ID
			existing.DisplayName = model.DisplayName
		}
		if existing.SizeBytes == 0 && model.SizeBytes > 0 {
			existing.SizeBytes = model.SizeBytes
		}
		if existing.SHA256 == "" && model.SHA256 != "" {
			existing.SHA256 = model.SHA256
		}
		if existing.Format == "" && model.Format != "" {
			existing.Format = model.Format
		}
	}
	sort.Strings(order)
	out := make([]Model, 0, len(order))
	for _, identity := range order {
		model := *byID[identity]
		model.ProviderIDs = uniqueSorted(model.ProviderIDs)
		model.Paths = uniqueSorted(model.Paths)
		model.Endpoints = uniqueSorted(model.Endpoints)
		model.SourceRefs = uniqueModelSourceRefs(model.SourceRefs)
		out = append(out, model)
	}
	return out
}

func uniqueModelSourceRefs(refs []ModelSourceRef) []ModelSourceRef {
	seen := map[string]bool{}
	out := make([]ModelSourceRef, 0, len(refs))
	for _, ref := range refs {
		key := strings.ToLower(strings.Join([]string{ref.Source, ref.ProviderID, ref.RouteID, ref.Endpoint, ref.Path, ref.ConfigPath, ref.OriginalID}, "|"))
		if seen[key] {
			continue
		}
		seen[key] = true
		out = append(out, ref)
	}
	sort.Slice(out, func(i, j int) bool {
		ai := strings.ToLower(out[i].Source + "|" + out[i].ProviderID + "|" + out[i].OriginalID + "|" + out[i].Endpoint + "|" + out[i].Path)
		aj := strings.ToLower(out[j].Source + "|" + out[j].ProviderID + "|" + out[j].OriginalID + "|" + out[j].Endpoint + "|" + out[j].Path)
		return ai < aj
	})
	return out
}
