package qualification

import (
	"bytes"
	"encoding/json"
	"net/http"
	"testing"

	"skyrimmodops/supervisor/internal/discovery"
	"skyrimmodops/supervisor/internal/supervisor"
)

func TestLocalRoutesDeduplicatesIdentityAndUsesChatEndpoint(t *testing.T) {
	inv := discovery.Inventory{
		Models: []discovery.Model{
			{ID: "Qwen3.8", CanonicalID: "qwen3.8", ProviderID: "local-llama-cpp", Endpoint: "http://127.0.0.1:8080/v1/chat/completions"},
			{ID: "Ornith", CanonicalID: "ornith", ProviderID: "local-llama-cpp", Endpoint: "http://127.0.0.1:8080/v1/chat/completions"},
			{ID: "gpt-oss", CanonicalID: "gpt-oss", ProviderID: "local-llama-cpp", Endpoint: "http://127.0.0.1:8080/v1/chat/completions"},
		},
		Routing: discovery.RoutingRecommendation{RoleAssignments: []discovery.RoleAssignment{
			{Role: "SUPERVISOR_PLANNER", ProviderID: "local-llama-cpp", ModelID: "Qwen3.8", ModelIdentity: "qwen3.8"},
			{Role: "EXECUTION_REVIEWER", ProviderID: "local-llama-cpp", ModelID: "Ornith", ModelIdentity: "ornith"},
			{Role: "INDEPENDENT_REVIEWER", ProviderID: "local-llama-cpp", ModelID: "gpt-oss", ModelIdentity: "gpt-oss"},
			{Role: "TRANSLATION_REVIEWER", ProviderID: "local-llama-cpp", ModelID: "Qwen3.8", ModelIdentity: "qwen3.8"},
		}},
	}
	routes := localRoutes(inv)
	if len(routes) != 3 {
		t.Fatalf("got %d routes, want 3", len(routes))
	}
	for _, route := range routes {
		if route.Endpoint != "http://127.0.0.1:8080/v1/chat/completions" {
			t.Fatalf("wrong endpoint: %s", route.Endpoint)
		}
	}
}

func TestMockServerReturnsStrictAgentReceipt(t *testing.T) {
	server := newMockServer("mock-model", false)
	defer server.Close()
	prompt := `{"agent_id":"agent-a","role":"INDEPENDENT_REVIEWER","provider_id":"local-mock"}`
	body, _ := json.Marshal(map[string]any{"messages": []map[string]string{{"role": "user", "content": prompt}}})
	resp, err := http.Post(server.URL, "application/json", bytes.NewReader(body))
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	var envelope struct {
		Choices []struct {
			Message struct {
				Content string `json:"content"`
			} `json:"message"`
		} `json:"choices"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&envelope); err != nil {
		t.Fatal(err)
	}
	if len(envelope.Choices) != 1 {
		t.Fatal("missing choice")
	}
	var receipt supervisor.AgentReceipt
	if err := json.Unmarshal([]byte(envelope.Choices[0].Message.Content), &receipt); err != nil {
		t.Fatal(err)
	}
	if receipt.AgentID != "agent-a" || receipt.ModelID != "mock-model" || receipt.Disposition != supervisor.CouncilPass || !receipt.ReadOnly {
		t.Fatalf("unexpected receipt: %+v", receipt)
	}
}

func TestMockServerParsesSystemIdentityAcrossMessages(t *testing.T) {
	server := newMockServer("fallback-model", false)
	defer server.Close()
	body, _ := json.Marshal(map[string]any{"messages": []map[string]string{
		{"role": "system", "content": `Identity is fixed: agent_id="planner-a", provider_id="local-mock", model_id="model-from-prompt", role="SUPERVISOR_PLANNER".`},
		{"role": "user", "content": `{"job_id":"fixture-job","evidence_refs":["executor-result.json"]}`},
	}})
	resp, err := http.Post(server.URL, "application/json", bytes.NewReader(body))
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	var envelope struct {
		Choices []struct {
			Message struct {
				Content string `json:"content"`
			} `json:"message"`
		} `json:"choices"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&envelope); err != nil {
		t.Fatal(err)
	}
	if len(envelope.Choices) != 1 {
		t.Fatal("missing choice")
	}
	var receipt supervisor.AgentReceipt
	if err := json.Unmarshal([]byte(envelope.Choices[0].Message.Content), &receipt); err != nil {
		t.Fatal(err)
	}
	if receipt.AgentID != "planner-a" || receipt.ProviderID != "local-mock" || receipt.ModelID != "model-from-prompt" || receipt.Role != "SUPERVISOR_PLANNER" {
		t.Fatalf("mock identity projection failed: %+v", receipt)
	}
}

func TestMockServerReturnsEvidenceBoundReceiptV2(t *testing.T) {
	server := newMockServer("hybrid-loopback-mock", false)
	defer server.Close()
	const (
		contextSHA = "1111111111111111111111111111111111111111111111111111111111111111"
		promptSHA  = "2222222222222222222222222222222222222222222222222222222222222222"
		requestID  = "3333333333333333333333333333333333333333333333333333333333333333"
	)
	body, _ := json.Marshal(map[string]any{"messages": []map[string]string{
		{"role": "system", "content": `Identity is fixed: agent_id="hybrid-reviewer", provider_id="hybrid-loopback-mock", model_id="hybrid-loopback-mock", role="INDEPENDENT_REVIEWER".`},
		{"role": "user", "content": `job_id="V431-RC4-HYBRID" context_sha256="` + contextSHA + `" prompt_sha256="` + promptSHA + `" request_id="` + requestID + `"`},
	}})
	resp, err := http.Post(server.URL+"/v1/chat/completions", "application/json", bytes.NewReader(body))
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	var envelope struct {
		Model   string `json:"model"`
		Choices []struct {
			Message struct {
				Content string `json:"content"`
			} `json:"message"`
		} `json:"choices"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&envelope); err != nil {
		t.Fatal(err)
	}
	if envelope.Model != "hybrid-loopback-mock" || len(envelope.Choices) != 1 {
		t.Fatalf("unexpected envelope: %+v", envelope)
	}
	var receipt supervisor.AgentReceipt
	if err := json.Unmarshal([]byte(envelope.Choices[0].Message.Content), &receipt); err != nil {
		t.Fatal(err)
	}
	if receipt.SchemaVersion != supervisor.AgentReceiptSchema || receipt.JobID != "V431-RC4-HYBRID" || receipt.ContextSHA256 != contextSHA || receipt.PromptSHA256 != promptSHA || receipt.RequestID != requestID {
		t.Fatalf("receipt is not bound to the runtime request: %+v", receipt)
	}
	if receipt.AgentID != "hybrid-reviewer" || receipt.ProviderID != "hybrid-loopback-mock" || receipt.ModelID != "hybrid-loopback-mock" || receipt.Role != "INDEPENDENT_REVIEWER" {
		t.Fatalf("receipt identity mismatch: %+v", receipt)
	}
}

func TestPipelineArchiveNamesAreModeQualified(t *testing.T) {
	ids := []string{
		"NO_AI_DETERMINISTIC",
		"ONE_LOCAL_MODEL_SEQUENTIAL_ROLES",
		"THREE_LOCAL_MODEL_COUNCIL",
		"ONE_LOCAL_MODEL_FAILS_MIDRUN",
		"LOCAL_ENDPOINT_UNAVAILABLE",
		"ALL_CLOUD_PROVIDERS_UNAVAILABLE",
		"EXPLICIT_HYBRID_PROVIDER_MOCK_RECEIPT",
	}
	seen := map[string]bool{}
	for _, id := range ids {
		name := pipelineArchiveName(id)
		if name == "pipeline.zip" || seen[name] {
			t.Fatalf("unsafe or duplicate archive name %q for %s", name, id)
		}
		seen[name] = true
	}
	if len(seen) != len(ids) {
		t.Fatalf("got %d unique names, want %d", len(seen), len(ids))
	}
}
